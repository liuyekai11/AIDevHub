"""DeepSeek provider with SDK-first transport and safe HTTP fallback."""
from __future__ import annotations

import importlib
import logging
import time
from collections.abc import Mapping
from typing import Any, Dict

import requests

from .base_provider import BaseProvider

logger = logging.getLogger(__name__)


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
                             max_tokens: int | None = None) -> Dict[str, Any]:
        result = self._new_chat_result(model, transport)
        result["elapsed"] = elapsed
        result["http_status"] = http_status
        choices, result["usage"] = self._extract_response(response)
        if not choices:
            result["error"] = "invalid_response"
            self._log_usage(result, max_tokens)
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
            result["error"] = "truncated"
        elif finish_reason in {"content_filter", "content_filtered"}:
            result["error"] = "content_filtered"
        elif not result["text"]:
            result["error"] = "empty_content"
        else:
            result["success"] = True
        self._log_usage(result, max_tokens)
        return result

    @staticmethod
    def _log_usage(result: Dict[str, Any], max_tokens: int | None) -> None:
        """Log token usage metadata only — never prompt, answer or key.

        Fields the API did not return are logged as ``None`` rather than a
        guessed value, so the log always says what was actually measured.
        """
        usage = result.get("usage") if isinstance(result.get("usage"),
                                                  dict) else {}
        details = usage.get("completion_tokens_details")
        reasoning = details.get("reasoning_tokens") \
            if isinstance(details, dict) else None
        logger.info(
            "DeepSeek chat usage: model=%s finish_reason=%s success=%s "
            "max_tokens=%s prompt_tokens=%s completion_tokens=%s "
            "reasoning_tokens=%s transport=%s http_status=%s",
            result.get("model"), result.get("finish_reason"),
            result.get("success"), max_tokens, usage.get("prompt_tokens"),
            usage.get("completion_tokens"), reasoning,
            result.get("transport"), result.get("http_status"))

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
        except requests.Timeout:
            result["elapsed"] = time.monotonic() - started
            result["error"] = "timeout"
        except requests.ConnectionError:
            result["elapsed"] = time.monotonic() - started
            result["error"] = "connection_failed"
        except Exception:
            logger.warning("DeepSeek HTTP connection test failed")
            result["elapsed"] = time.monotonic() - started
            result["error"] = "request_failed"
        return result

    def chat(self, model: str, prompt: str, max_tokens: int = 64,
             temperature: float | None = None) -> Dict[str, Any]:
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
        started = time.monotonic()
        if transport == "sdk":
            # Exactly one SDK request; failure never triggers an HTTP replay.
            try:
                response = self.client.chat.completions.create(**payload)
                return self._parse_chat_response(response, model,
                                                 time.monotonic() - started,
                                                 transport,
                                                 max_tokens=max_tokens)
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
                                                 max_tokens=max_tokens)
            result["elapsed"] = elapsed
            result["http_status"] = response.status_code
            result["error"] = self._http_error(response.status_code)
        except requests.Timeout:
            result["elapsed"] = time.monotonic() - started
            result["error"] = "timeout"
        except requests.ConnectionError:
            result["elapsed"] = time.monotonic() - started
            result["error"] = "connection_failed"
        except Exception:
            logger.warning("DeepSeek HTTP chat request failed")
            result["elapsed"] = time.monotonic() - started
            result["error"] = "request_failed"
        return result