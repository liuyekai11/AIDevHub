"""Fix-3: thinking mode for understanding, reason/connection diagnostics.

The experiment behind this file (measured, not assumed):

* with thinking on, two runs hit ``finish_reason=length`` with 7638/8000 and
  6647/8000 completion tokens spent on reasoning;
* with ``thinking: {"type": "disabled"}`` the same prompt finished with
  ``finish_reason=stop`` in 16.9s using 3207 completion tokens.

These tests pin the implementation of that decision: only the understanding
call disables thinking, a reasoning-dominated ``length`` is reported as
``reasoning_exhausted``, and connection failures are classified from the
real ``requests``/``urllib3`` exception hierarchy.
"""
from __future__ import annotations

import errno
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
import requests.exceptions as requests_exceptions
import urllib3.exceptions as urllib3_exceptions

from app.ai import deepseek_provider
from app.ai.ai_service import AIService
from app.ai.base_provider import BaseProvider
from app.ai.deepseek_provider import DeepSeekProvider
from app.ai.model_registry import ModelInfo, ModelRegistry
from app.ai.provider_manager import ProviderManager, ProviderRegistration
from app.projects.understanding.exceptions import UnderstandingProviderError
from app.projects.understanding.service import (
    DEFAULT_REQUEST_OPTIONS,
    ProjectUnderstandingService,
    UnderstandingOptions,
)
from app.ui import presenters

SECRET = "sk-fix3-should-never-be-logged"


# ----------------------------------------------------------------------
# Doubles
# ----------------------------------------------------------------------
class RecordingAI:
    """Stand-in for AIService that records every understanding call."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, prompt, *, model=None, max_tokens=64, temperature=None,
             request_options=None):
        self.calls.append({"model": model, "max_tokens": max_tokens,
                           "temperature": temperature,
                           "request_options": request_options})
        return dict(self.reply)


class _Reader:
    def read(self, project_id, *, budget=None):
        import types
        return types.SimpleNamespace(
            project_id=project_id, completeness="partial",
            missing_sources=(), sources={}, warnings=[], read_at=None,
            context=types.SimpleNamespace(
                to_json=lambda: "{}", size=lambda: 2,
                schema_version="1.0", knowledge_completeness="complete",
                project=types.SimpleNamespace(name="demo"),
                technical_stack=[], structure=types.SimpleNamespace(
                    manifest_files=[], entry_files=[], available=False),
                git=types.SimpleNamespace(present=False), knowledge=[]))


class EchoProvider(BaseProvider):
    """Minimal provider for AIService plumbing tests."""

    provider_name = "echo"
    supported_models = ["echo-1"]
    last_instance = None

    def __init__(self, api_key=None, base_url=None, timeout=60.0, **kwargs):
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)
        self.calls = []
        EchoProvider.last_instance = self

    def test_connection(self):
        return {"ok": True}

    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        # The envelope AIService forwards: one dict, never spread.
        self.calls.append({"model": model, "prompt": prompt,
                           "max_tokens": max_tokens,
                           "temperature": temperature,
                           "extras": request_options})
        return {"success": True, "text": "{}", "usage": {}}


ECHO_SETTINGS = SimpleNamespace(default_model="echo-1",
                                deepseek_base_url="https://api.deepseek.com")


def _manager():
    registry = ModelRegistry()
    registry._models.clear()
    registry.register(ModelInfo("echo-1", provider="echo", purpose="test"))
    manager = ProviderManager(settings=ECHO_SETTINGS,
                              environ={"ECHO_API_KEY": "k"},
                              model_registry=registry)
    manager.register(ProviderRegistration(
        provider_id="echo", provider_class=EchoProvider,
        display_name="Echo", api_key_env="ECHO_API_KEY"))
    return manager


# ----------------------------------------------------------------------
# P0-A: thinking is disabled for understanding only
# ----------------------------------------------------------------------
def test_understanding_requests_thinking_disabled():
    ai = RecordingAI({"success": True, "text": _minimal_json()})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())

    service.understand(1)

    assert ai.calls[0]["request_options"] == {"thinking": {"type": "disabled"}}


def test_default_request_options_constant_is_the_thinking_switch():
    assert DEFAULT_REQUEST_OPTIONS == {"thinking": {"type": "disabled"}}


def test_options_default_copies_the_module_constant():
    options = UnderstandingOptions()
    assert options.request_options == DEFAULT_REQUEST_OPTIONS
    # A fresh dict per instance: mutating one options object must not
    # change the module-level default.
    options.request_options["thinking"]["type"] = "enabled"
    assert DEFAULT_REQUEST_OPTIONS == {"thinking": {"type": "disabled"}}


def test_caller_can_override_the_request_options():
    ai = RecordingAI({"success": True, "text": _minimal_json()})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())

    service.understand(1, request_options={"reasoning_effort": "low"})

    assert ai.calls[0]["request_options"] == {"reasoning_effort": "low"}


def test_empty_request_options_fall_back_to_the_provider_default():
    ai = RecordingAI({"success": True, "text": _minimal_json()})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())

    service.understand(1, request_options={})

    assert ai.calls[0]["request_options"] == {}


def test_options_serialise_only_whitelisted_request_options():
    options = UnderstandingOptions(
        request_options={"thinking": {"type": "disabled"},
                         "internal_flag": True})

    data = options.to_dict()

    assert data["request_options"] == {"thinking": {"type": "disabled"}}


def test_other_ai_calls_carry_no_request_options():
    service = AIService(manager=_manager())

    service.chat("hello", model="echo-1", max_tokens=8)

    assert _echo_calls(service)[0]["extras"] is None


def _echo_calls(service):
    return EchoProvider.last_instance.calls


def test_request_options_reach_the_provider():
    service = AIService(manager=_manager())

    service.chat("hello", model="echo-1", max_tokens=8,
                 request_options={"thinking": {"type": "disabled"}})

    assert _echo_calls(service)[0]["extras"] == {
        "thinking": {"type": "disabled"}}


def test_aiservice_does_not_mutate_the_caller_options():
    service = AIService(manager=_manager())
    options = {"thinking": {"type": "disabled"}}

    service.chat("hello", model="echo-1", request_options=options)

    assert options == {"thinking": {"type": "disabled"}}


# ----------------------------------------------------------------------
# P0-A: the DeepSeek payload carries only known options
# ----------------------------------------------------------------------
def _http_provider():
    with patch.object(deepseek_provider.importlib, "import_module",
                      side_effect=ModuleNotFoundError("openai")):
        return DeepSeekProvider(api_key=SECRET)


def _ok_response(finish_reason="stop", content='{"ok": true}', usage=None):
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": content},
                     "finish_reason": finish_reason}],
        "usage": usage or {"prompt_tokens": 10, "completion_tokens": 20}}
    return response


def _chat_and_capture_payload(provider, request_options=None):
    captured = {}

    def post(url, headers=None, json=None, timeout=None):
        captured.update(json)
        return _ok_response()

    with patch.object(deepseek_provider.requests, "post",
                      side_effect=post):
        result = provider.chat("deepseek-flash", "PROMPT", max_tokens=8000,
                               request_options=request_options)
    return captured, result


def test_thinking_option_is_sent_in_the_payload():
    payload, result = _chat_and_capture_payload(
        _http_provider(),
        request_options={"thinking": {"type": "disabled"}})

    assert payload["thinking"] == {"type": "disabled"}
    assert result["success"] is True


def test_reasoning_effort_option_is_sent_in_the_payload():
    payload, _ = _chat_and_capture_payload(
        _http_provider(), request_options={"reasoning_effort": "low"})

    assert payload["reasoning_effort"] == "low"


def test_unknown_request_options_never_reach_the_payload():
    payload, _ = _chat_and_capture_payload(
        _http_provider(),
        request_options={"thinking": {"type": "disabled"},
                         "api_key": "sk-smuggled"})

    assert "api_key" not in payload
    assert "sk-smuggled" not in repr(payload)


def test_no_options_means_no_thinking_key():
    payload, _ = _chat_and_capture_payload(_http_provider())

    assert "thinking" not in payload
    assert "reasoning_effort" not in payload


def test_log_records_the_thinking_mode(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)

    _chat_and_capture_payload(_http_provider(),
                              request_options={"thinking": {"type": "disabled"}})
    _chat_and_capture_payload(_http_provider())

    lines = [r.getMessage() for r in caplog.records
             if "DeepSeek chat usage:" in r.getMessage()]
    assert "thinking=disabled" in lines[0]
    assert "thinking=default" in lines[1]


# ----------------------------------------------------------------------
# P0-B: reasoning_exhausted classification
# ----------------------------------------------------------------------
def _chat_http(finish_reason, usage, content='{"ok": true}'):
    provider = _http_provider()
    with patch.object(deepseek_provider.requests, "post",
                      return_value=_ok_response(finish_reason, content, usage)):
        return provider.chat("deepseek-flash", "PROMPT", max_tokens=8000)


def _usage(completion, reasoning=None, details=True):
    usage = {"prompt_tokens": 2983, "completion_tokens": completion}
    if reasoning is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    elif not details:
        usage.pop("completion_tokens_details", None)
    return usage


def test_reasoning_dominated_length_is_reasoning_exhausted():
    # The measured default-mode run: 7638 of 8000 tokens on reasoning.
    result = _chat_http("length", _usage(8000, 7638))

    assert result["error"] == "reasoning_exhausted"
    assert result["success"] is False


def test_reasoning_share_exactly_at_the_threshold_is_exhausted():
    result = _chat_http("length", _usage(8000, 6000))

    assert result["error"] == "reasoning_exhausted"


def test_reasoning_share_below_the_threshold_stays_truncated():
    result = _chat_http("length", _usage(8000, 5999))

    assert result["error"] == "truncated"


def test_missing_reasoning_details_fall_back_to_truncated():
    # A provider that reports only completion tokens must not be guessed at.
    result = _chat_http("length", {"prompt_tokens": 10,
                                   "completion_tokens": 8000})

    assert result["error"] == "truncated"


def test_non_integer_reasoning_tokens_fall_back_to_truncated():
    usage = {"completion_tokens": 8000,
             "completion_tokens_details": {"reasoning_tokens": "7638"}}

    assert _chat_http("length", usage)["error"] == "truncated"


def test_zero_completion_tokens_fall_back_to_truncated():
    assert _chat_http("length", _usage(0, 0))["error"] == "truncated"


def test_stop_response_stays_success_with_reasoning_reported():
    result = _chat_http("stop", _usage(500, 100))

    assert result["success"] is True
    assert result["error"] is None


def test_length_error_is_logged_with_its_classification(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)

    _chat_http("length", _usage(8000, 7638))

    line = [r.getMessage() for r in caplog.records
            if "DeepSeek chat usage:" in r.getMessage()][0]
    for part in ("finish_reason=length", "reasoning_tokens=7638",
                 "error=reasoning_exhausted"):
        assert part in line


def test_understanding_maps_reasoning_exhausted_to_its_own_code():
    ai = RecordingAI({"success": False, "error": "reasoning_exhausted"})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())

    with pytest.raises(UnderstandingProviderError) as info:
        service.understand(1)

    assert info.value.code == "reasoning_exhausted"
    assert "reasoning" in str(info.value)


# ----------------------------------------------------------------------
# P1: connection classification over the real exception hierarchy
# ----------------------------------------------------------------------
def _wrapped(reason):
    return requests_exceptions.ConnectionError(
        urllib3_exceptions.MaxRetryError(None, "/chat", reason=reason))


def _new_connection_error(cause: BaseException) -> BaseException:
    """Build a NewConnectionError the way urllib3 does: ``from e``.

    urllib3's connection module catches the raw OSError and raises the
    wrapper with it as ``__cause__``; the errno is only readable from
    that chain, never from the wrapper's message.
    """
    try:
        raise cause
    except OSError as e:
        try:
            raise urllib3_exceptions.NewConnectionError(
                None, f"Failed to establish a new connection: {e}") from e
        except urllib3_exceptions.NewConnectionError as wrapped:
            return wrapped


CONNECTION_CASES = [
    # requests-level classes
    (requests_exceptions.ConnectTimeout("t"), "connect_timeout"),
    (requests_exceptions.ReadTimeout("t"), "read_timeout"),
    (requests_exceptions.Timeout("t"), "timeout"),
    (requests_exceptions.SSLError("t"), "tls_error"),
    (requests_exceptions.ProxyError("t"), "proxy_error"),
    # urllib3 reasons wrapped by a plain requests ConnectionError. The
    # refused/reset split comes from the errno carried by ``__cause__``
    # (the way urllib3's connection module raises NewConnectionError), so
    # the message text is irrelevant and never read.
    (_wrapped(urllib3_exceptions.NameResolutionError(
        "api.deepseek.com", "dns", "Name or service not known")),
     "dns_resolution_failed"),
    (_wrapped(_new_connection_error(
        ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"))),
     "connection_refused"),
    (_wrapped(_new_connection_error(
        ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"))),
     "connection_reset"),
    (_wrapped(_new_connection_error(OSError(1, "something unexpected"))),
     "connection_failed"),
    (_wrapped(urllib3_exceptions.NewConnectionError(
        None, "no errno at all")), "connection_failed"),
    (_wrapped(urllib3_exceptions.ConnectTimeoutError(
        None, "connect timeout")), "connect_timeout"),
    (_wrapped(urllib3_exceptions.ReadTimeoutError(
        None, "u", "read timeout")), "read_timeout"),
    (_wrapped(urllib3_exceptions.ProtocolError(
        "u", ConnectionResetError(errno.ECONNRESET, "reset"))),
     "connection_reset"),
    (_wrapped(urllib3_exceptions.ProtocolError(
        "u", OSError(1, "aborted without a reset errno"))),
     "connection_failed"),
    (_wrapped(urllib3_exceptions.SSLError("tls")), "tls_error"),
    (_wrapped(urllib3_exceptions.ProxyError("proxy", "bad")), "proxy_error"),
    (_wrapped(urllib3_exceptions.ProxyError(
        "proxy", ConnectionRefusedError(errno.ECONNREFUSED, "refused"))),
     "proxy_error"),
    # bare requests ConnectionError: no inner reason
    (requests_exceptions.ConnectionError("plain"), "connection_failed"),
    # an unrelated exception never classifies as a connection error
    (RuntimeError("boom"), "connection_failed"),
]


@pytest.mark.parametrize("error,expected", CONNECTION_CASES,
                         ids=[type(e).__name__ for e, _ in CONNECTION_CASES])
def test_connection_error_classification(error, expected):
    code, reason = DeepSeekProvider._connection_error(error)

    assert code == expected
    assert type(error).__name__ in reason


def test_connect_timeout_is_not_swallowed_by_connection_error():
    # ConnectTimeout is a ConnectionError subclass; the classifier must
    # still report the specific phase.
    error = requests_exceptions.ConnectTimeout("x")

    assert isinstance(error, requests_exceptions.ConnectionError)
    assert DeepSeekProvider._connection_error(error)[0] == "connect_timeout"


def test_dns_failure_is_not_swallowed_by_connect_timeout_error():
    # NameResolutionError subclasses ConnectTimeoutError in urllib3 2.x.
    inner = urllib3_exceptions.NameResolutionError("h", "dns", "nxd")

    assert isinstance(inner, urllib3_exceptions.ConnectTimeoutError)
    assert DeepSeekProvider._connection_error(_wrapped(inner))[0] == \
        "dns_resolution_failed"


def test_http_connection_failure_uses_the_specific_code(caplog):
    caplog.set_level(logging.WARNING)
    provider = _http_provider()
    inner = _new_connection_error(
        ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"))

    with patch.object(deepseek_provider.requests, "post",
                      side_effect=_wrapped(inner)):
        result = provider.chat("deepseek-flash", "PROMPT")

    assert result["error"] == "connection_refused"
    assert any("connection_refused" in r.getMessage() for r in caplog.records)


def test_connection_check_classifies_like_chat():
    provider = _http_provider()

    with patch.object(deepseek_provider.requests, "get",
                      side_effect=requests_exceptions.ConnectTimeout("t")):
        result = provider.test_connection()

    assert result["ok"] is False
    assert result["error"] == "connect_timeout"


def test_exception_summary_never_carries_the_authorization_header(caplog):
    caplog.set_level(logging.WARNING)
    provider = _http_provider()
    leaky = requests_exceptions.ConnectionError(
        "HTTPConnectionPool: Max retries exceeded\n"
        f"headers={{'Authorization': 'Bearer {SECRET}'}}")

    with patch.object(deepseek_provider.requests, "post",
                      side_effect=leaky):
        result = provider.chat("deepseek-flash", "PROMPT")

    assert result["error"] == "connection_failed"
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert SECRET not in logged
    assert "Bearer" not in logged


def test_exception_summary_is_bounded():
    error = requests_exceptions.ConnectionError("x" * 1000)

    _, reason = DeepSeekProvider._connection_error(error)

    assert len(reason) < 200


# ----------------------------------------------------------------------
# GUI text
# ----------------------------------------------------------------------
NEW_CODES = ["reasoning_exhausted", "connect_timeout", "read_timeout",
             "dns_resolution_failed", "connection_refused", "connection_reset",
             "proxy_error", "tls_error"]


@pytest.mark.parametrize("code", NEW_CODES)
def test_every_new_error_code_has_a_label_and_advice(code):
    assert code in presenters.ERROR_LABELS
    assert code in presenters.ERROR_ADVICE

    label = presenters.error_label(code)

    assert presenters.ERROR_LABELS[code] in label
    assert "建议" in label
    assert label.endswith(f"（错误码：{code}）")


def test_existing_codes_gain_advice_without_losing_the_format():
    label = presenters.error_label("truncated")

    assert label.startswith("模型回答被截断")
    assert "建议" in label
    assert label.endswith("（错误码：truncated）")


def test_unknown_code_keeps_the_bare_format():
    label = presenters.error_label("definitely_not_a_code")

    assert "建议" not in label
    assert label.endswith("（错误码：definitely_not_a_code）")


def test_understanding_error_text_shows_the_advice():
    error = UnderstandingProviderError(
        "the model spent its output budget on reasoning",
        code="reasoning_exhausted")

    text = presenters.error_text(error)

    assert "推理耗尽了输出预算" in text
    assert "建议" in text
    assert text.endswith("（错误码：reasoning_exhausted）")


def test_model_info_shows_the_thinking_mode():
    import types
    result = types.SimpleNamespace(model_info={
        "model": "deepseek-flash", "provider": "deepseek",
        "transport": "http",
        "options": {"temperature": 0.2,
                    "request_options": {"thinking": {"type": "disabled"}}}})

    rows = dict(presenters.model_info_rows(result))

    assert rows["推理模式"] == "disabled"


def test_model_info_defaults_to_default_thinking_mode():
    import types
    result = types.SimpleNamespace(model_info={"options": {}})

    rows = dict(presenters.model_info_rows(result))

    assert rows["推理模式"] == "默认"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _minimal_json():
    return ('{"overview": "demo", "technical_stack_analysis": [], '
            '"architecture": [], "core_modules": [], "dependencies": [], '
            '"project_status": [], "risks": [], "recommendations": []}')
