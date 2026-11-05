"""Regression tests for DeepSeek SDK initialization and HTTP fallback."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import requests

from app.ai import deepseek_provider
from app.ai.deepseek_provider import DeepSeekProvider


def _http_chat_response(text="fallback answer"):
    response = MagicMock(status_code=200)
    response.json.return_value = {
        "choices": [
            {
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"total_tokens": 3},
    }
    return response


def test_missing_openai_sdk_uses_http_chat_fallback():
    with patch.object(
        deepseek_provider.importlib, "import_module",
        side_effect=ModuleNotFoundError("openai"),
    ), patch.object(
        deepseek_provider.requests, "post",
        return_value=_http_chat_response(),
    ) as post:
        provider = DeepSeekProvider(api_key="test-key")
        result = provider.chat("deepseek-flash", "hello")

    assert provider.client is None
    assert provider._sdk_available is False
    assert result["success"] is True
    assert result["transport"] == "http"
    assert result["text"] == "fallback answer"
    post.assert_called_once()


def test_sdk_client_initialization_error_uses_http_chat_fallback():
    sdk_module = SimpleNamespace(
        OpenAI=MagicMock(side_effect=TypeError("unsupported httpx argument"))
    )
    with patch.object(
        deepseek_provider.importlib, "import_module",
        return_value=sdk_module,
    ), patch.object(
        deepseek_provider.requests, "post",
        return_value=_http_chat_response("initialized through HTTP"),
    ) as post:
        provider = DeepSeekProvider(api_key="test-key")
        result = provider.chat("deepseek-flash", "hello")

    assert provider.client is None
    assert provider._sdk_available is False
    assert result["success"] is True
    assert result["transport"] == "http"
    assert result["text"] == "initialized through HTTP"
    sdk_module.OpenAI.assert_called_once()
    post.assert_called_once()


def test_sdk_without_openai_client_class_uses_http_chat_fallback():
    with patch.object(
        deepseek_provider.importlib, "import_module",
        return_value=SimpleNamespace(),
    ), patch.object(
        deepseek_provider.requests, "post",
        return_value=_http_chat_response(),
    ) as post:
        provider = DeepSeekProvider(api_key="test-key")
        result = provider.chat("deepseek-flash", "hello")

    assert result["success"] is True
    assert result["transport"] == "http"
    post.assert_called_once()


def test_sdk_initialization_error_uses_http_connection_check():
    with patch.object(
        deepseek_provider.importlib, "import_module",
        side_effect=ModuleNotFoundError("openai"),
    ), patch.object(
        deepseek_provider.requests, "get",
    ) as get:
        response = MagicMock(status_code=200)
        response.json.return_value = {
            "data": [{"id": "deepseek-flash"}, {"id": "deepseek-v4-pro"}]
        }
        get.return_value = response

        provider = DeepSeekProvider(
            api_key="test-key",
            base_url="https://example.invalid/v1/",
            timeout=12,
        )
        result = provider.test_connection()

    assert result["ok"] is True
    assert result["transport"] == "http"
    assert result["models"] == ["deepseek-flash", "deepseek-v4-pro"]
    get.assert_called_once_with(
        "https://example.invalid/v1/models",
        headers={"Authorization": "Bearer test-key"},
        timeout=12,
    )


def test_http_connection_fallback_classifies_timeout():
    with patch.object(
        deepseek_provider.importlib, "import_module",
        side_effect=ModuleNotFoundError("openai"),
    ), patch.object(
        deepseek_provider.requests, "get",
        side_effect=requests.Timeout(),
    ) as get:
        provider = DeepSeekProvider(api_key="test-key")
        result = provider.test_connection()

    assert result["ok"] is False
    assert result["error"] == "timeout"
    assert result["transport"] == "http"
    get.assert_called_once()
