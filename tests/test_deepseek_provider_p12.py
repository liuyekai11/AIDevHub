from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests

from app.ai.deepseek_provider import DeepSeekProvider


def _provider(*, thinking=False):
    provider = DeepSeekProvider(api_key="test-key", thinking_enabled=thinking)
    provider.client = None
    provider._sdk_available = False
    return provider


def _sdk_provider(response=None, side_effect=None, *, thinking=False):
    provider = _provider(thinking=thinking)
    provider.client = MagicMock()
    provider._sdk_available = True
    provider.client.chat.completions.create.return_value = response
    provider.client.chat.completions.create.side_effect = side_effect
    return provider


def test_sdk_object_response_parsing():
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="answer"),
                                 finish_reason="stop")],
        usage=SimpleNamespace(prompt_tokens=2, completion_tokens=3, total_tokens=5),
    )
    result = _sdk_provider(response).chat("deepseek-flash", "hello")
    assert result["success"] is True
    assert result["text"] == "answer"
    assert result["finish_reason"] == "stop"
    assert result["transport"] == "sdk"


def test_sdk_dict_response_parsing():
    response = {"choices": [{"message": {"content": "dict answer"},
                              "finish_reason": "stop"}],
                "usage": {"total_tokens": 4}}
    result = _sdk_provider(response).chat("deepseek-flash", "hello")
    assert result["success"] is True
    assert result["text"] == "dict answer"


def test_sdk_usage_pydantic_style_object_parsing():
    class Usage:
        def model_dump(self):
            return {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9}

    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok"),
                                 finish_reason="stop")], usage=Usage())
    result = _sdk_provider(response).chat("deepseek-flash", "hello")
    assert result["usage"] == {"prompt_tokens": 7, "completion_tokens": 2,
                               "total_tokens": 9}


def test_sdk_reasoning_is_separate_from_text():
    response = SimpleNamespace(
        choices=[SimpleNamespace(
            message=SimpleNamespace(content="final", reasoning_content="private thought"),
            finish_reason="stop")], usage={})
    result = _sdk_provider(response, thinking=True).chat("deepseek-flash", "hello")
    assert result["text"] == "final"
    assert result["thinking"] == "private thought"


def test_sdk_initialization_failure_uses_http_fallback():
    provider = _provider()
    response = MagicMock(status_code=200)
    response.json.return_value = {"choices": [{"message": {"content": "http"},
                                                "finish_reason": "stop"}]}
    with patch("app.ai.deepseek_provider.requests.post", return_value=response) as post:
        result = provider.chat("deepseek-flash", "hello")
    assert result["success"] is True
    assert result["transport"] == "http"
    post.assert_called_once()


def test_sdk_timeout_does_not_replay_over_http():
    provider = _sdk_provider(side_effect=requests.Timeout())
    with patch("app.ai.deepseek_provider.requests.post") as post:
        result = provider.chat("deepseek-flash", "hello")
    assert result["error"] == "timeout"
    post.assert_not_called()
    provider.client.chat.completions.create.assert_called_once()


def test_sdk_exception_does_not_try_legacy_or_http():
    provider = _sdk_provider(side_effect=RuntimeError("internal detail"))
    provider.client.ChatCompletion = MagicMock()
    with patch("app.ai.deepseek_provider.requests.post") as post:
        result = provider.chat("deepseek-flash", "hello")
    assert result["error"] == "request_failed"
    provider.client.ChatCompletion.create.assert_not_called()
    post.assert_not_called()


def test_connection_parses_sdk_model_objects():
    provider = _provider()
    provider.client = MagicMock()
    provider._sdk_available = True
    provider.client.models.list.return_value = SimpleNamespace(
        data=[SimpleNamespace(id="deepseek-flash"),
              SimpleNamespace(id="deepseek-v4-pro")])
    result = provider.test_connection()
    assert result["ok"] is True
    assert result["models"] == ["deepseek-flash", "deepseek-v4-pro"]
    assert result["transport"] == "sdk"


def test_http_server_error_is_classified():
    provider = _provider()
    with patch("app.ai.deepseek_provider.requests.post",
               return_value=MagicMock(status_code=503)):
        result = provider.chat("deepseek-flash", "hello")
    assert result["error"] == "server_error"


def test_http_connection_error_is_classified():
    provider = _provider()
    with patch("app.ai.deepseek_provider.requests.post",
               side_effect=requests.ConnectionError()):
        result = provider.chat("deepseek-flash", "hello")
    assert result["error"] == "connection_failed"