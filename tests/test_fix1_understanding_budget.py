"""Fix-1: provider token-usage logging and the understanding output budget.

The usage log must carry only metadata — never the prompt, the answer or the
key — and must report ``None`` for anything the API did not return instead of
inventing a value.
"""
from __future__ import annotations

import logging
import types
from unittest.mock import MagicMock, patch

import pytest

from app.ai import deepseek_provider
from app.ai.deepseek_provider import DeepSeekProvider
from app.projects.understanding.exceptions import UnderstandingProviderError
from app.projects.understanding.service import (
    DEFAULT_MAX_TOKENS,
    ProjectUnderstandingService,
    UnderstandingOptions,
)

SECRET = "sk-fix1-should-never-be-logged"


def _response(finish_reason="stop", content='{"ok": true}',
              usage=None) -> dict:
    return {"choices": [{"index": 0,
                         "message": {"role": "assistant", "content": content},
                         "finish_reason": finish_reason}],
            "usage": usage if usage is not None else {}}


def _http_provider():
    with patch.object(deepseek_provider.importlib, "import_module",
                      side_effect=ModuleNotFoundError("openai")):
        return DeepSeekProvider(api_key=SECRET)


def _chat(response: dict, *, prompt="PROMPT-BODY", max_tokens=8000):
    provider = _http_provider()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = response
    with patch.object(deepseek_provider.requests, "post",
                      return_value=mock_response):
        result = provider.chat("deepseek-flash", prompt,
                               max_tokens=max_tokens, temperature=0.2)
    return result


def _usage_lines(caplog) -> list:
    return [record.getMessage() for record in caplog.records
            if "DeepSeek chat usage:" in record.getMessage()]


def test_usage_log_reports_all_metadata(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    usage = {"prompt_tokens": 2937, "completion_tokens": 7826,
             "completion_tokens_details": {"reasoning_tokens": 5579}}
    result = _chat(_response(usage=usage), max_tokens=8000)
    assert result["success"] is True

    lines = _usage_lines(caplog)
    assert len(lines) == 1
    line = lines[0]
    for part in ("model=deepseek-flash", "finish_reason=stop",
                 "success=True", "max_tokens=8000", "prompt_tokens=2937",
                 "completion_tokens=7826", "reasoning_tokens=5579",
                 "transport=http", "http_status=200"):
        assert part in line


def test_usage_log_marks_truncation(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    # Reasoning below the exhaustion threshold: a genuine mid-answer cut.
    usage = {"prompt_tokens": 10, "completion_tokens": 8000,
             "completion_tokens_details": {"reasoning_tokens": 2000}}
    result = _chat(_response(finish_reason="length", content="partial",
                             usage=usage))
    assert result["error"] == "truncated"
    line = _usage_lines(caplog)[0]
    assert "finish_reason=length" in line
    assert "success=False" in line
    assert "reasoning_tokens=2000" in line


def test_usage_log_marks_reasoning_exhaustion(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    # Fix-3 measured 95.5% and 83.1% reasoning share on failed runs; a
    # share at or above the threshold is reported as reasoning_exhausted.
    usage = {"prompt_tokens": 10, "completion_tokens": 8000,
             "completion_tokens_details": {"reasoning_tokens": 7900}}
    result = _chat(_response(finish_reason="length", content="partial",
                             usage=usage))
    assert result["error"] == "reasoning_exhausted"
    line = _usage_lines(caplog)[0]
    assert "error=reasoning_exhausted" in line
    assert "reasoning_tokens=7900" in line


def test_usage_log_does_not_invent_missing_fields(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    _chat(_response(usage={"prompt_tokens": 5}))
    line = _usage_lines(caplog)[0]
    assert "prompt_tokens=5" in line
    assert "completion_tokens=None" in line
    assert "reasoning_tokens=None" in line


def test_usage_log_never_contains_prompt_answer_or_key(caplog):
    caplog.set_level(logging.DEBUG)
    answer = '{"ok": true, "text": "ANSWER-MARKER"}'
    result = _chat(_response(content=answer), prompt="PROMPT-MARKER",
                   max_tokens=8000)
    assert result["success"] is True
    everything = "\n".join(record.getMessage() for record in caplog.records)
    assert "PROMPT-MARKER" not in everything
    assert "ANSWER-MARKER" not in everything
    assert SECRET not in everything
    assert everything.count("DeepSeek chat usage:") == 1


def test_usage_logged_for_unusable_response(caplog):
    caplog.set_level(logging.INFO, logger=deepseek_provider.__name__)
    result = _chat({"choices": [], "usage": {"prompt_tokens": 3}})
    assert result["error"] == "invalid_response"
    line = _usage_lines(caplog)[0]
    assert "prompt_tokens=3" in line
    assert "finish_reason=None" in line


def test_understanding_default_budget_is_8000():
    assert DEFAULT_MAX_TOKENS == 8000
    assert UnderstandingOptions().max_tokens == 8000


class _AI:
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


def test_understanding_passes_the_budget_to_the_ai_service():
    ai = _AI({"success": False, "error": "truncated"})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())
    with pytest.raises(UnderstandingProviderError) as info:
        service.understand(1)
    assert info.value.code == "truncated"
    assert ai.calls == [{"model": None, "max_tokens": 8000,
                         "temperature": 0.2,
                         "request_options": {"thinking": {"type": "disabled"}}}]


def test_understanding_still_accepts_an_explicit_budget():
    ai = _AI({"success": False, "error": "truncated"})
    service = ProjectUnderstandingService(ai_service=ai, reader=_Reader())
    with pytest.raises(UnderstandingProviderError):
        service.understand(1, max_tokens=1234)
    assert ai.calls[0]["max_tokens"] == 1234
