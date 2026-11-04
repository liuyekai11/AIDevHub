import pytest
from unittest.mock import patch, MagicMock

from app.ai.deepseek_provider import DeepSeekProvider


def _make_choice(content=None, reasoning=None, finish="stop"):
    msg = {"role": "assistant", "content": content or "",}
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    return {"index": 0, "message": msg, "finish_reason": finish}


def test_content_parsing_prefers_content():
    prov = DeepSeekProvider(api_key="key", thinking_enabled=False)
    # mock HTTP response
    j = {"choices": [_make_choice(content="hello world", reasoning="think")], "usage": {"prompt_tokens": 1}}
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock()
        mock_r.status_code = 200
        mock_r.json.return_value = j
        mock_post.return_value = mock_r

        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["success"] is True
        assert res["text"] == "hello world"
        assert res.get("thinking") is None


def test_reasoning_separated_when_enabled():
    prov = DeepSeekProvider(api_key="key", thinking_enabled=True)
    j = {"choices": [_make_choice(content="", reasoning="I am thinking", finish="stop")], "usage": {}}
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock(); mock_r.status_code = 200; mock_r.json.return_value = j; mock_post.return_value = mock_r
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["success"] is False
        assert res["text"] == ""
        assert res["thinking"] == "I am thinking"


def test_finish_reason_length_truncation_marks_truncated():
    prov = DeepSeekProvider(api_key="key")
    j = {"choices": [_make_choice(content="partial", finish="length")], "usage": {}}
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock(); mock_r.status_code = 200; mock_r.json.return_value = j; mock_post.return_value = mock_r
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["success"] is False
        assert res["error"] == "truncated"


def test_http_401_unauthorized():
    prov = DeepSeekProvider(api_key="key")
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock(); mock_r.status_code = 401; mock_post.return_value = mock_r
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["success"] is False
        assert res["error"] == "unauthorized"


def test_http_429_rate_limited():
    prov = DeepSeekProvider(api_key="key")
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock(); mock_r.status_code = 429; mock_post.return_value = mock_r
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["error"] == "rate_limited"


def test_timeout_results_in_timeout_error():
    prov = DeepSeekProvider(api_key="key")
    with patch("app.ai.deepseek_provider.requests.post", side_effect=__import__("requests").Timeout):
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["error"] == "timeout"


def test_no_api_key_returns_no_api_key_error():
    prov = DeepSeekProvider(api_key=None)
    res = prov.chat(model="deepseek-flash", prompt="p")
    assert res["error"] == "no_api_key"


def test_sdk_init_failure_uses_http_fallback():
    # Simulate SDK available flag False but HTTP works
    prov = DeepSeekProvider(api_key="key")
    prov.client = None
    prov._sdk_available = False
    j = {"choices": [_make_choice(content="ok")], "usage": {}}
    with patch("app.ai.deepseek_provider.requests.post") as mock_post:
        mock_r = MagicMock(); mock_r.status_code = 200; mock_r.json.return_value = j; mock_post.return_value = mock_r
        res = prov.chat(model="deepseek-flash", prompt="p")
        assert res["success"] is True
        assert res["text"] == "ok"
