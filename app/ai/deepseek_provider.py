"""DeepSeek provider with SDK-first transport and safe HTTP fallback."""
from __future__ import annotations

import errno
import importlib
import logging
import time
from collections.abc import Mapping
from typing import Any, Dict, Optional, Tuple

import requests
import requests.exceptions as requests_exceptions
import urllib3.exceptions as urllib3_exceptions

from .base_provider import BaseProvider

logger = logging.getLogger(__name__)

#: Request parameters this provider forwards from ``request_options``.
#: Anything else a caller passes stays out of the payload, so a typo can
#: never change the request silently.
_SUPPORTED_REQUEST_OPTIONS = ("thinking", "reasoning_effort")

#: A ``finish_reason == "length"`` answer whose completion budget was at
#: least this much reasoning is reported as ``reasoning_exhausted`` rather
#: than a plain ``truncated``: the user has no answer because the model
#: thought, not because the answer needed more room. Measured reasoning
#: shares were 95.5% (default mode) and 83.1% (reasoning_effort=low).
_REASONING_SHARE_THRESHOLD = 0.75

#: How deep ``_safe_reason`` digs into nested exceptions for an errno.
_REASON_DEPTH = 3

#: errno values that mean "refused" and "reset" on either platform. The
#: ``errno`` module names differ per OS (Windows: 10061/10054/10053,
#: POSIX: 111/104/103), so both the named constants and the raw POSIX
#: values are listed: a log produced on one platform must classify the
#: same way as on the other.
_ERRNO_REFUSED = frozenset({errno.ECONNREFUSED, 111, 10061})
_ERRNO_RESET = frozenset({errno.ECONNRESET, errno.ECONNABORTED,
                          104, 103, 10054, 10053})


def _errno_of(error: BaseException | None, depth: int = 0) -> Optional[int]:
    """The errno of an exception chain, or ``None``.

    Looks at the exception itself, its positional ``args`` and the
    well-known nesting attributes (``original_error`` / ``_reason`` /
    ``reason``), never at any message text.
    """
    if depth > _REASON_DEPTH or error is None:
        return None
    if isinstance(error, OSError) and isinstance(error.errno, int):
        return error.errno
    for arg in getattr(error, "args", ()) or ():
        if isinstance(arg, OSError) and isinstance(arg.errno, int):
            return arg.errno
        # requests wraps urllib3's MaxRetryError as args[0].
        if isinstance(arg, BaseException):
            found = _errno_of(arg, depth + 1)
            if found is not None:
                return found
    for attr in ("original_error", "_reason", "reason"):
        inner = getattr(error, attr, None)
        if isinstance(inner, BaseException):
            found = _errno_of(inner, depth + 1)
            if found is not None:
                return found
    # urllib3 raises its wrapper ``from e`` (connectionpool: NewConnectionError
    # from OSError), so the live errno sits on ``__cause__`` — the exception's
    # own text only carries a formatted copy.
    for attr in ("__cause__", "__context__"):
        inner = getattr(error, attr, None)
        if isinstance(inner, BaseException):
            found = _errno_of(inner, depth + 1)
            if found is not None:
                return found
    return None


class DeepSeekProvider(BaseProvider):
    provider_name = "deepseek"
    supported_models = ["deepseek-flash", "deepseek-v4-pro"]

    def __init__(self, api_key: str | None, base_url: str | None = None,
                 timeout: float = 60.0, thinking_enabled: bool = False):
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)
        self.thinking_enabled = bool(thinking_enabled)
        self.client = None
        self._sdk_available = False
        if not api_key:
            return
        try:
            openai_module = importlib.import_module("openai")
            client_class = getattr(openai_module, "OpenAI", None)
            if client_class is None:
                logger.info("DeepSeek SDK transport unavailable: unsupported SDK interface")
                return
            self.client = client_class(api_key=api_key,
                                       base_url=base_url or "https://api.deepseek.com",
                                       timeout=timeout)
            self._sdk_available = True
        except ModuleNotFoundError:
            logger.info("DeepSeek SDK transport unavailable: SDK not installed")
        except Exception:
            # Never log exception values: third-party errors can contain request details.
            logger.warning("DeepSeek SDK transport initialization failed")

    @staticmethod
    def _field(value: Any, name: str, default: Any = None) -> Any:
        """Read from mappings, SDK objects, or Pydantic models."""
        if value is None:
            return default
        if isinstance(value, Mapping):
            return value.get(name, default)
        return getattr(value, name, default)

    @staticmethod
    def _to_dict(value: Any) -> Dict[str, Any]:
        """Convert mapping/SDK/Pydantic data to a plain dictionary."""
        if value is None:
            return {}
        if isinstance(value, Mapping):
            return dict(value)
        for method_name in ("model_dump", "dict", "to_dict"):
            method = getattr(value, method_name, None)
            if callable(method):
                try:
                    dumped = method()
                except (TypeError, ValueError):
                    continue
                if isinstance(dumped, Mapping):
                    return dict(dumped)
        data = getattr(value, "__dict__", None)
        if isinstance(data, Mapping):
            return {k: v for k, v in data.items() if not k.startswith("_")}
        return {}

    @classmethod
    def _extract_response(cls, response: Any) -> tuple[list[Any], Dict[str, Any]]:
        choices = cls._field(response, "choices", []) or []
        if not isinstance(choices, (list, tuple)):
            choices = []
        return list(choices), cls._to_dict(cls._field(response, "usage", None))

    @classmethod
    def _extract_model_ids(cls, response: Any) -> list[str]:
        models = cls._field(response, "data", None)
        if models is None:
            models = cls._field(response, "models", response)
        if not isinstance(models, (list, tuple)):
            return []
        return [model_id for model in models
                if isinstance((model_id := cls._field(model, "id", None)), str)
                and model_id]

    def _new_chat_result(self, model: str, transport: str) -> Dict[str, Any]:
        return {"success": False, "provider": self.provider_name, "model": model,
                "text": None, "thinking": None, "usage": {}, "elapsed": None,
                "error": None, "http_status": None, "finish_reason": None,
                "transport": transport}

    def _parse_chat_response(self, response: Any, model: str, elapsed: float,
                             transport: str, http_status: int | None = None,
                             max_tokens: int | None = None,
                             thinking_mode: str = "default") -> Dict[str, Any]:
        result = self._new_chat_result(model, transport)
        result["elapsed"] = elapsed
        result["http_status"] = http_status
        choices, result["usage"] = self._extract_response(response)
        if not choices:
            result["error"] = "invalid_response"
            self._log_usage(result, max_tokens, thinking_mode)
            return result
        choice = choices[0]
        message = self._field(choice, "message", None)
        finish_reason = self._field(choice, "finish_reason", None)
        content = self._field(message, "content", "") or ""
        reasoning = self._field(message, "reasoning_content", None)
        result["finish_reason"] = finish_reason
        result["text"] = str(content).strip()
        if self.thinking_enabled and reasoning is not None:
            result["thinking"] = str(reasoning)
        if finish_reason == "length":
            result["error"] = self._length_error(result["usage"])
        elif finish_reason in {"content_filter", "content_filtered"}:
            result["error"] = "content_filtered"
        elif not result["text"]:
            result["error"] = "empty_content"
        else:
            result["success"] = True
        self._log_usage(result, max_tokens, thinking_mode)
        return result

    @staticmethod
    def _reasoning_share(usage: Any) -> Optional[float]:
        """Share of the completion budget spent on reasoning, or ``None``.

        ``None`` means "cannot tell" — some responses carry no reasoning
        statistics at all, and the caller must then fall back to a plain
        ``truncated`` classification rather than guess. Only integers are
        accepted, so a string or float from a different gateway is treated
        the same as a missing value.
        """
        if not isinstance(usage, Mapping):
            return None
        completion = usage.get("completion_tokens")
        details = usage.get("completion_tokens_details")
        reasoning = (details.get("reasoning_tokens")
                     if isinstance(details, Mapping) else None)
        if (not isinstance(completion, int) or isinstance(completion, bool)
                or not isinstance(reasoning, int) or isinstance(reasoning, bool)
                or completion <= 0):
            return None
        return reasoning / completion

    @classmethod
    def _length_error(cls, usage: Any) -> str:
        """Classify a ``finish_reason == "length"`` answer."""
        share = cls._reasoning_share(usage)
        if share is not None and share >= _REASONING_SHARE_THRESHOLD:
            return "reasoning_exhausted"
        return "truncated"

    @staticmethod
    def _log_usage(result: Dict[str, Any], max_tokens: int | None,
                   thinking_mode: str = "default") -> None:
        """Log token usage metadata only — never prompt, answer or key.

        Fields the API did not return are logged as ``None`` rather than a
        guessed value, so the log always says what was actually measured.
        ``thinking`` records the mode this request asked for; ``error`` the
        classification the caller will receive.
        """
        usage = result.get("usage") if isinstance(result.get("usage"),
                                                  dict) else {}
        details = usage.get("completion_tokens_details")
        reasoning = details.get("reasoning_tokens") \
            if isinstance(details, dict) else None
        logger.info(
            "DeepSeek chat usage: model=%s finish_reason=%s success=%s "
            "max_tokens=%s prompt_tokens=%s completion_tokens=%s "
            "reasoning_tokens=%s transport=%s http_status=%s thinking=%s "
            "error=%s",
            result.get("model"), result.get("finish_reason"),
            result.get("success"), max_tokens, usage.get("prompt_tokens"),
            usage.get("completion_tokens"), reasoning,
            result.get("transport"), result.get("http_status"),
            thinking_mode, result.get("error"))

    @staticmethod
    def _http_error(status_code: int) -> str:
        if status_code in {401, 403}:
            return "unauthorized"
        if status_code == 429:
            return "rate_limited"
        if status_code >= 500:
            return "server_error"
        return "request_failed"

    @classmethod
    def _sdk_error(cls, error: Exception) -> str:
        """Classify SDK errors without exposing the underlying exception text."""
        name = type(error).__name__.lower()
        status_code = cls._field(error, "status_code", None)
        if isinstance(status_code, int):
            return cls._http_error(status_code)
        if "timeout" in name:
            return "timeout"
        if "authentication" in name or "permission" in name:
            return "unauthorized"
        if "ratelimit" in name or "rate_limit" in name:
            return "rate_limited"
        if "connection" in name:
            return "connection_failed"
        if "server" in name:
            return "server_error"
        return "request_failed"

    # -- Connection classification ---------------------------------------
    # The class checks run most-specific-first because the exception
    # hierarchy overlaps: requests' ConnectTimeout is BOTH a
    # ConnectionError and a Timeout, and urllib3's NewConnectionError
    # subclasses ConnectTimeoutError. A plain
    # isinstance(e, requests.exceptions.ConnectionError) check would
    # swallow connect timeouts, and checking ConnectTimeoutError before
    # NewConnectionError would swallow DNS failures. Do not reorder
    # casually.

    @staticmethod
    def _safe_reason(error: BaseException) -> str:
        """A structured summary: exception class name plus errno only.

        Fix-4: never the exception's message text. A ``requests``/
        ``urllib3`` message can quote the request URL with its query
        string (``?api_key=...``), proxy credentials
        (``http://user:password@proxy/``) or header snippets, and no
        substring filter can be proven complete against all of those
        shapes. The class name is fixed by the library, and the errno
        is an integer taken from the exception chain — neither can
        carry caller data, and together they still distinguish DNS
        failures (``-2``), refusals (``111``), resets (``104``) and
        timeouts.
        """
        name = type(error).__name__
        errno = _errno_of(error)
        if errno is not None:
            return f"{name}(errno={errno})"
        return name

    @classmethod
    def _connection_error(cls, error: BaseException) -> Tuple[str, str]:
        """Map a ``requests``/``urllib3`` exception to an error code.

        Returns ``(code, safe_reason)``. The code is one of
        ``connect_timeout``, ``read_timeout``, ``dns_resolution_failed``,
        ``connection_refused``, ``connection_reset``, ``proxy_error``,
        ``tls_error`` or the fallback ``connection_failed``; ``safe_reason``
        is a structured class name + errno summary for the log only.
        """
        # requests-level: specific subclasses first (see note above).
        if isinstance(error, requests_exceptions.ConnectTimeout):
            return "connect_timeout", cls._safe_reason(error)
        if isinstance(error, requests_exceptions.ReadTimeout):
            return "read_timeout", cls._safe_reason(error)
        if isinstance(error, requests_exceptions.Timeout):
            # A bare Timeout does not say which phase timed out; keep the
            # historical, phase-agnostic code rather than guess.
            return "timeout", cls._safe_reason(error)
        if isinstance(error, requests_exceptions.SSLError):
            return "tls_error", cls._safe_reason(error)
        if isinstance(error, requests_exceptions.ProxyError):
            return "proxy_error", cls._safe_reason(error)

        # A plain requests ConnectionError wraps urllib3's MaxRetryError;
        # the underlying reason distinguishes DNS, refusal, reset, TLS,
        # proxy.
        reason: BaseException = error
        if isinstance(error, requests_exceptions.ConnectionError) and error.args:
            inner = error.args[0]
            if isinstance(inner, BaseException):
                reason = inner
                wrapped = getattr(inner, "reason", None)
                if isinstance(wrapped, BaseException):
                    reason = wrapped

        if isinstance(reason, urllib3_exceptions.NameResolutionError):
            return "dns_resolution_failed", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.SSLError):
            return "tls_error", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.ProxyError):
            return "proxy_error", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.ReadTimeoutError):
            return "read_timeout", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.NewConnectionError):
            # Refusal vs reset from the errno only, never the message.
            errno = _errno_of(reason)
            if errno in _ERRNO_REFUSED:
                return "connection_refused", cls._safe_reason(error)
            if errno in _ERRNO_RESET:
                return "connection_reset", cls._safe_reason(error)
            return "connection_failed", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.ConnectTimeoutError):
            return "connect_timeout", cls._safe_reason(error)
        if isinstance(reason, urllib3_exceptions.ProtocolError):
            if _errno_of(reason) in _ERRNO_RESET:
                return "connection_reset", cls._safe_reason(error)
            return "connection_failed", cls._safe_reason(error)
        return "connection_failed", cls._safe_reason(error)

    def test_connection(self) -> Dict[str, Any]:
        transport = "sdk" if self.client is not None and self._sdk_available else "http"
        result: Dict[str, Any] = {"ok": False, "models": [], "error": None,
                                  "elapsed": None, "transport": transport,
                                  "http_status": None}
        if not self.api_key:
            result["error"] = "no_api_key"
            return result
        started = time.monotonic()
        if transport == "sdk":
            try:
                response = self.client.models.list()
                result["models"] = self._extract_model_ids(response)
                result["ok"] = True
            except Exception as error:
                logger.warning("DeepSeek SDK connection test failed")
                result["error"] = self._sdk_error(error)
            result["elapsed"] = time.monotonic() - started
            return result
        try:
            response = requests.get((self.base_url or "https://api.deepseek.com").rstrip("/")
                                    + "/models",
                                    headers={"Authorization": f"Bearer {self.api_key}"},
                                    timeout=self.timeout)
            result["elapsed"] = time.monotonic() - started
            result["http_status"] = response.status_code
            if response.status_code == 200:
                result["models"] = self._extract_model_ids(response.json())
                result["ok"] = True
            else:
                result["error"] = self._http_error(response.status_code)
        except requests_exceptions.RequestException as error:
            code, reason = self._connection_error(error)
            logger.warning("DeepSeek HTTP connection test failed: %s (%s)",
                           code, reason)
            result["elapsed"] = time.monotonic() - started
            result["error"] = code
        except Exception:
            logger.warning("DeepSeek HTTP connection test failed")
            result["elapsed"] = time.monotonic() - started
            result["error"] = "request_failed"
        return result

    def chat(self, model: str, prompt: str, max_tokens: int = 64,
             temperature: float | None = None,
             request_options: Optional[Dict[str, Any]] = None
             ) -> Dict[str, Any]:
        transport = "sdk" if self.client is not None and self._sdk_available else "http"
        result = self._new_chat_result(model, transport)
        if not self.api_key:
            result["error"] = "no_api_key"
            return result
        payload: Dict[str, Any] = {"model": model,
                                   "messages": [{"role": "user", "content": prompt}],
                                   "max_tokens": max_tokens}
        if temperature is not None:
            payload["temperature"] = float(temperature)
        options = request_options if isinstance(request_options, Mapping) else {}
        for name in _SUPPORTED_REQUEST_OPTIONS:
            if name in options and options[name] is not None:
                payload[name] = options[name]
        thinking_mode = self._thinking_mode(payload)
        started = time.monotonic()
        if transport == "sdk":
            # Exactly one SDK request; failure never triggers an HTTP replay.
            try:
                response = self.client.chat.completions.create(**payload)
                return self._parse_chat_response(response, model,
                                                 time.monotonic() - started,
                                                 transport,
                                                 max_tokens=max_tokens,
                                                 thinking_mode=thinking_mode)
            except Exception as error:
                logger.warning("DeepSeek SDK chat request failed")
                result["elapsed"] = time.monotonic() - started
                result["error"] = self._sdk_error(error)
            return result
        try:
            response = requests.post((self.base_url or "https://api.deepseek.com").rstrip("/")
                                     + "/chat/completions",
                                     headers={"Authorization": f"Bearer {self.api_key}",
                                              "Content-Type": "application/json"},
                                     json=payload, timeout=self.timeout)
            elapsed = time.monotonic() - started
            if response.status_code == 200:
                return self._parse_chat_response(response.json(), model,
                                                 elapsed, transport,
                                                 response.status_code,
                                                 max_tokens=max_tokens,
                                                 thinking_mode=thinking_mode)
            result["elapsed"] = elapsed
            result["http_status"] = response.status_code
            result["error"] = self._http_error(response.status_code)
        except requests_exceptions.RequestException as error:
            code, reason = self._connection_error(error)
            logger.warning("DeepSeek HTTP chat request failed: %s (%s)",
                           code, reason)
            result["elapsed"] = time.monotonic() - started
            result["error"] = code
        except Exception:
            logger.warning("DeepSeek HTTP chat request failed")
            result["elapsed"] = time.monotonic() - started
            result["error"] = "request_failed"
        return result

    @staticmethod
    def _thinking_mode(payload: Mapping[str, Any]) -> str:
        """The reasoning mode this request asked for, for the usage log.

        ``enabled``/``disabled`` when an explicit ``thinking`` object was
        sent, ``effort:<value>`` for a bare ``reasoning_effort``, and
        ``default`` when neither was passed (the model's own default,
        thinking on for DeepSeek chat models).
        """
        thinking = payload.get("thinking")
        if isinstance(thinking, Mapping):
            mode = thinking.get("type")
            if isinstance(mode, str) and mode:
                return mode.lower()
            return "enabled"
        effort = payload.get("reasoning_effort")
        if isinstance(effort, str) and effort:
            return f"effort:{effort.lower()}"
        return "default"