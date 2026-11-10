"""Fix-4: exception-log sanitising — no sensitive text reaches the logs.

Fix-3's review found that ``_safe_reason`` clipped the exception message
but still logged it, so a proxy error quoting ``http://user:password@…``
or a request URL carrying ``?api_key=…`` put the secret in the log file.
The replacement records only structured fields (class name, errno), which
cannot contain caller data.

Every test here asserts on **what the logger actually emitted**, captured
through pytest's ``caplog`` — not on the sanitiser's return value alone.
A helper that returns a clean string but is never used on the real path
would pass a return-value test and still leak.
"""
from __future__ import annotations

import errno
import logging
from unittest.mock import MagicMock, patch

import pytest
import requests.exceptions as requests_exceptions
import urllib3.exceptions as urllib3_exceptions

from app.ai import deepseek_provider
from app.ai.deepseek_provider import DeepSeekProvider, _errno_of

SECRET = "sk-fix4-should-never-be-logged"
PROXY_CREDENTIAL = "p4ssw0rd-in-url"

#: Every string that must never appear in a log line or result.
FORBIDDEN = (
    SECRET,
    PROXY_CREDENTIAL,
    "Bearer",
    "Authorization",
    "authorization",
    "api_key",
    "token=",
    "user:password",
)


def _http_provider():
    with patch.object(deepseek_provider.importlib, "import_module",
                      side_effect=ModuleNotFoundError("openai")):
        return DeepSeekProvider(api_key=SECRET)


def _asset(text: str) -> None:
    """Assert no forbidden fragment appears in ``text``."""
    for fragment in FORBIDDEN:
        assert fragment not in text, f"leaked {fragment!r} in: {text!r}"


def _logged(caplog) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)


def _chat_with(error: BaseException):
    """Run a real ``chat()`` whose HTTP call raises ``error``."""
    provider = _http_provider()
    with patch.object(deepseek_provider.requests, "post", side_effect=error):
        return provider.chat("deepseek-flash", "PROMPT-BODY", max_tokens=8)


def _connection_test_with(error: BaseException):
    provider = _http_provider()
    with patch.object(deepseek_provider.requests, "get", side_effect=error):
        return provider.test_connection()


# ----------------------------------------------------------------------
# 1. The named attack shapes from the Fix-4 brief
# ----------------------------------------------------------------------
@pytest.mark.parametrize("error", [
    # proxy credentials in the URL
    requests_exceptions.ProxyError(
        "HTTPConnectionPool(host='10.0.0.1', port=8080): Max retries "
        f"exceeded with url: http://svc:{PROXY_CREDENTIAL}@proxy.local/"
        " (Caused by ProxyError('Unable to connect to proxy'))"),
    # API key and token as query parameters
    requests_exceptions.ConnectionError(
        "Max retries exceeded with url: "
        f"/chat/completions?api_key={SECRET}&token={PROXY_CREDENTIAL}"),
    # Authorization header echoed by a gateway
    requests_exceptions.ConnectionError(
        f"headers={{'Authorization': 'Bearer {SECRET}'}}"),
    # same header in different case
    requests_exceptions.ConnectionError(
        f"AUTHORIZATION: Bearer {SECRET}"),
    # multi-line text
    requests_exceptions.ConnectionError(
        f"first line\nAuthorization: Bearer {SECRET}\n"
        f"url: https://api.example.com/?api_key={SECRET}"),
    # over-long text with a secret at the end, past any clipping window
    requests_exceptions.ConnectionError(
        "x" * 5000 + f"?api_key={SECRET}"),
    # everything at once
    requests_exceptions.ReadTimeout(
        f"http://user:password@proxy.local:8080/?api_key={SECRET}"
        f"&token={PROXY_CREDENTIAL} Authorization: Bearer {SECRET}"),
], ids=["proxy-credentials", "query-params", "bearer", "uppercase",
        "multiline", "overlong", "combined"])
def test_chat_never_logs_sensitive_exception_text(error, caplog):
    caplog.set_level(logging.DEBUG)

    result = _chat_with(error)

    assert result["success"] is False
    assert result["error"] in {
        "proxy_error", "connection_failed", "read_timeout"}
    _asset(_logged(caplog))


def test_connection_check_never_logs_sensitive_exception_text(caplog):
    caplog.set_level(logging.DEBUG)
    error = requests_exceptions.ProxyError(
        f"http://svc:{PROXY_CREDENTIAL}@proxy.local/?api_key={SECRET}")

    result = _connection_test_with(error)

    assert result["ok"] is False
    assert result["error"] == "proxy_error"
    _asset(_logged(caplog))


# ----------------------------------------------------------------------
# 2. The summary itself is structured only
# ----------------------------------------------------------------------
def test_safe_reason_is_class_name_plus_errno():
    error = requests_exceptions.ConnectionError(
        f"url: https://api.example.com/?api_key={SECRET}")
    reason = DeepSeekProvider._safe_reason(error)

    assert reason == "ConnectionError"


def test_safe_reason_reports_a_real_errno():
    error = requests_exceptions.ConnectionError(
        urllib3_exceptions.MaxRetryError(
            None, "/chat",
            reason=urllib3_exceptions.NameResolutionError(
                "api.deepseek.com", "dns",
                ConnectionRefusedError(errno.ECONNREFUSED, "refused"))))

    assert DeepSeekProvider._safe_reason(error) == \
        f"ConnectionError(errno={errno.ECONNREFUSED})"


def test_safe_reason_never_reads_the_message_even_when_named_safely():
    # A message that *looks* harmless must still not be echoed: the rule
    # is "structured fields only", not "filter known secrets".
    error = requests_exceptions.ConnectionError("totally harmless text")
    reason = DeepSeekProvider._safe_reason(error)

    assert "harmless" not in reason


@pytest.mark.parametrize("error", [
    requests_exceptions.ConnectTimeout("t"),
    requests_exceptions.ReadTimeout("t"),
    requests_exceptions.ProxyError("t"),
    requests_exceptions.SSLError("t"),
    RuntimeError("boom"),
])
def test_safe_reason_is_bounded_and_text_free(error):
    reason = DeepSeekProvider._safe_reason(error)

    assert reason == type(error).__name__


# ----------------------------------------------------------------------
# 3. Classification still works from structured data only
# ----------------------------------------------------------------------
def _new_connection_error(cause: BaseException) -> BaseException:
    try:
        raise cause
    except OSError as e:
        try:
            raise urllib3_exceptions.NewConnectionError(
                None, f"Failed to establish a new connection: {e}") from e
        except urllib3_exceptions.NewConnectionError as wrapped:
            return wrapped


@pytest.mark.parametrize("cause,expected", [
    (ConnectionRefusedError(errno.ECONNREFUSED, "x"), "connection_refused"),
    (ConnectionResetError(errno.ECONNRESET, "x"), "connection_reset"),
    (OSError(1, "x"), "connection_failed"),
], ids=["refused", "reset", "unknown"])
def test_refused_and_reset_come_from_errno_not_message(cause, expected):
    wrapped = requests_exceptions.ConnectionError(
        urllib3_exceptions.MaxRetryError(None, "/chat",
                                        reason=_new_connection_error(cause)))
    code, reason = DeepSeekProvider._connection_error(wrapped)

    assert code == expected
    # Structured only: class name, plus the errno when one is present.
    assert reason == f"ConnectionError(errno={cause.errno})"


def test_message_text_cannot_force_a_classification():
    # The old implementation matched the words "refused"/"reset" in the
    # message. Text alone must no longer decide the code.
    inner = urllib3_exceptions.NewConnectionError(
        None, "Connection refused and Connection reset by peer")
    wrapped = requests_exceptions.ConnectionError(
        urllib3_exceptions.MaxRetryError(None, "/chat", reason=inner))

    assert DeepSeekProvider._connection_error(wrapped)[0] == \
        "connection_failed"


def test_errno_lookup_is_bounded():
    error = requests_exceptions.ConnectionError("x")
    error.__cause__ = error          # a cycle must not recurse forever
    try:
        assert _errno_of(error) is None
    finally:
        error.__cause__ = None


# ----------------------------------------------------------------------
# 4. The end-to-end log record is still useful
# ----------------------------------------------------------------------
@pytest.fixture()
def real_log_file(tmp_path, monkeypatch):
    """A fresh log file through the production ``setup_logging`` path.

    Uses the same module-level settings lookup the app uses, then tears
    every installed handler down so the next test starts clean.
    """
    import types

    from app.core import logging_config

    path = tmp_path / "logs" / "fix4.log"
    path.parent.mkdir()
    settings = types.SimpleNamespace(logs_path=path,
                                     app_name=logging_config.APP_LOGGER_NAME)
    monkeypatch.setattr(logging_config, "get_settings",
                        lambda: settings)
    root = logging.getLogger()
    before = list(root.handlers)
    logging_config.setup_logging()
    try:
        yield path
    finally:
        for handler in [h for h in root.handlers if h not in before]:
            root.removeHandler(handler)
            handler.close()
def test_failure_log_keeps_the_code_and_structured_reason(caplog):
    caplog.set_level(logging.WARNING, logger=deepseek_provider.__name__)
    error = requests_exceptions.ConnectTimeout(
        f"https://api.example.com/?api_key={SECRET}")

    _chat_with(error)

    line = [r.getMessage() for r in caplog.records
            if "HTTP chat request failed" in r.getMessage()][0]
    assert "connect_timeout" in line
    assert "ConnectTimeout" in line
    _asset(line)


def test_success_log_still_carries_usage_metadata(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    provider = _http_provider()
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "choices": [{"message": {"content": '{"ok": true}'},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 22}}

    with patch.object(deepseek_provider.requests, "post",
                      return_value=response):
        provider.chat("deepseek-flash", "PROMPT", max_tokens=8)

    line = [r.getMessage() for r in caplog.records
            if "DeepSeek chat usage" in r.getMessage()][0]
    assert "prompt_tokens=11" in line
    assert "completion_tokens=22" in line


def test_real_log_file_receives_no_exception_text(real_log_file):
    """The file handler writes the same sanitised record."""
    error = requests_exceptions.ProxyError(
        f"http://svc:{PROXY_CREDENTIAL}@proxy.local/?api_key={SECRET}")

    _chat_with(error)
    for handler in logging.getLogger().handlers:
        handler.flush()

    text = real_log_file.read_text(encoding="utf-8")
    _asset(text)
    assert "proxy_error" in text


# ----------------------------------------------------------------------
# 5. Nothing else on the AI path logs raw exception text
# ----------------------------------------------------------------------
def test_provider_source_never_stringifies_exceptions():
    """A source guard: no ``str(error)`` may reappear in the provider.

    Fix-3's leak came from exactly one line; this pins the rule so a later
    edit cannot quietly restore it.
    """
    import inspect

    source = inspect.getsource(deepseek_provider)

    for pattern in ("str(error)", "str(exc", "exc_info", "logger.exception"):
        assert pattern not in source, f"{pattern!r} reappeared"


def test_provider_package_has_no_exc_info_logging():
    """Broader guard over the whole AI package."""
    from pathlib import Path

    import app.ai as package

    root = Path(package.__file__).parent
    for path in root.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "exc_info=True" not in source, f"{path.name} logs tracebacks"
        assert "logger.exception(" not in source, \
            f"{path.name} logs tracebacks"
