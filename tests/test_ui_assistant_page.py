"""Task F1: the AI assistant page (Qt, offscreen).

The page is driven through its real widgets: type, send, pump the event
loop until the worker thread's signal arrives, then read the transcript.
The assistant service is the real one with a fake AI layer underneath, so
the prompt and the model call are real; only the provider is replaced.
"""
from __future__ import annotations

import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.projects import file_access  # noqa: E402
from app.projects.assistant import AssistantMessage  # noqa: E402
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.assistant_page import AssistantPage  # noqa: E402
from app.ui.background import reset_all  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


class _Model:
    model_id = "deepseek-chat"
    enabled = True


class _FakeAI:
    """AIService stand-in: records calls, returns a fixed reply."""

    def __init__(self):
        self.calls = []
        self.reply = "入口是 main.py。"
        self.error = None

    def available_models(self):
        return [_Model()]

    def provider_state(self, provider_id):
        return "available"

    def chat(self, prompt, *, model=None, max_tokens=64, temperature=None,
             request_options=None):
        self.calls.append({"prompt": prompt, "model": model,
                           "max_tokens": max_tokens})
        if self.error is not None:
            return {"success": False, "error": self.error}
        return {"success": True, "text": self.reply, "model": model or
                "deepseek-chat", "provider": "deepseek", "transport": "http"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _rearm():
    reset_all()
    yield
    reset_all()


@pytest.fixture()
def page(app, session_factory, tmp_path):
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text("x = 1\n", encoding="utf-8")
    ai = _FakeAI()
    services = AppServices(session_factory=session_factory,
                           settings=Settings(), ai_service=ai, environ={})
    widget = AssistantPage(services)
    widget.services = services
    widget.fake_ai = ai
    a = services.add_project(str(tmp_path / "alpha"), name="Alpha")
    b = services.add_project(str(tmp_path / "beta"), name="Beta")
    widget.refresh_projects()
    yield widget
    widget.close()


@pytest.fixture()
def dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *args, **kwargs: shown.append(args[1:])))
    return shown


def _pump(app, predicate, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _send(page, app, text):
    page.input.setPlainText(text)
    page.btn_send.click()
    return _pump(app, lambda: page.btn_send.isEnabled() and
                 page._task is None)


def _select(page, index):
    page.project_box.setCurrentIndex(index)
    QApplication.processEvents()


def test_navigation_has_the_assistant_page(app, session_factory):
    services = AppServices(session_factory=session_factory,
                           settings=Settings(), ai_service=_FakeAI(),
                           environ={})
    window = MainWindow(services=services)
    try:
        assert any(type(p).__name__ == "AssistantPage"
                   for p in window.pages)
        labels = [window.nav.item(i).text() for i in range(window.nav.count())]
        assert any("AI 助手" in label for label in labels)
    finally:
        window.close()


def test_send_shows_answer_and_footer(page, app):
    _select(page, 0)
    assert _send(page, app, "入口在哪？")
    text = page.transcript.toPlainText()
    assert "【用户】" in text and "入口在哪？" in text
    assert "【助手】" in text and "入口是 main.py。" in text
    assert "模型 deepseek-chat" in text and "上下文" in text
    assert page.fake_ai.calls and "<current_question>" in \
        page.fake_ai.calls[0]["prompt"]
    assert page.fake_ai.calls[0]["max_tokens"] == 2048


def test_second_question_carries_the_first_turn(page, app):
    _select(page, 0)
    assert _send(page, app, "第一问")
    assert _send(page, app, "第二问")
    second = page.fake_ai.calls[-1]["prompt"]
    assert "<conversation_history>" in second
    assert "第一问" in second and "入口是 main.py。" in second
    assert len(page.turns) == 2


def test_error_shows_chinese_message_and_keeps_question(page, app, dialogs):
    _select(page, 0)
    page.fake_ai.error = "no_api_key"
    assert _send(page, app, "会不会失败？")
    assert dialogs, "a warning dialog was expected"
    message = dialogs[0][1]
    assert "API Key" in message and "no_api_key" in message
    assert page.input.toPlainText() == "会不会失败？"
    assert page.turns == []
    assert page.btn_send.isEnabled() is True


def test_blank_question_never_calls_the_model(page, app):
    _select(page, 0)
    page.input.setPlainText("   ")
    page.btn_send.click()
    app.processEvents()
    assert page.fake_ai.calls == []
    assert "请输入问题" in page.hint.text()


def test_new_session_clears_transcript_and_history(page, app):
    _select(page, 0)
    assert _send(page, app, "问一")
    page.btn_new.click()
    app.processEvents()
    assert page.transcript.toPlainText() == ""
    assert page.turns == []
    page.input.setPlainText("问二")
    page.btn_send.click()
    assert _pump(app, lambda: page._task is None and page.btn_send.isEnabled())
    assert "<conversation_history>" not in page.fake_ai.calls[-1]["prompt"]


def test_switching_project_clears_history_and_uses_that_project(page, app,
                                                               session_factory):
    _select(page, 0)
    first_id = page._project_id
    assert _send(page, app, "alpha 的问题")
    assert page.turns
    _select(page, 1)
    assert page._project_id != first_id
    assert page.turns == [] and page.transcript.toPlainText() == ""
    assert _send(page, app, "beta 的问题")
    prompt = page.fake_ai.calls[-1]["prompt"]
    assert "<conversation_history>" not in prompt
    assert "alpha 的问题" not in prompt
    import json
    opening = "\n<project_context>\n"
    start = prompt.index(opening) + len(opening)
    end = prompt.index("\n</project_context>", start)
    context = json.loads(prompt[start:end])
    assert context["project"]["project_id"] == page._project_id


def test_refresh_keeps_the_selected_project(page, app):
    _select(page, 1)
    chosen = page._project_id
    page.refresh_projects()
    assert page._project_id == chosen
    assert page.turns == []


def test_without_projects_sending_does_nothing(app, session_factory):
    services = AppServices(session_factory=session_factory,
                           settings=Settings(), ai_service=_FakeAI(),
                           environ={})
    widget = AssistantPage(services)
    try:
        widget.input.setPlainText("问")
        widget.btn_send.click()
        app.processEvents()
        assert "没有可选项目" in widget.hint.text()
    finally:
        widget.close()


# ----------------------------------------------------------------------
# Task F2: attachment entry points
# ----------------------------------------------------------------------
def test_attachments_are_sent_with_the_question(page, app):
    _select(page, 0)
    page.files_edit.setText(" main.py , ./main.py")
    page.keywords_edit.setText("x")
    assert _send(page, app, "x 在哪？")
    prompt = page.fake_ai.calls[-1]["prompt"]
    assert "<file_excerpts>" in prompt
    excerpt = prompt[prompt.index("\n<file_excerpts>\n"):
                     prompt.index("\n</file_excerpts>")]
    # The same file twice is one attachment: one JSON record carries it.
    records = [json.loads(line) for line in excerpt.splitlines()
               if line.startswith("{")]
    assert len(records) == 1
    assert records[0]["path"] == "main.py"
    assert "x = 1" in prompt
    text = page.transcript.toPlainText()
    assert "附加文件 1 个" in text
    if file_access._descriptor_enumeration_supported():
        assert "搜索 1 组 / 命中 1 处" in text
    else:
        # The keyword search is refused (no verified walk on this host):
        # the excerpt is still attached, the refusal is reported, and no
        # "1 组" stands in for a search that never ran.
        assert "搜索 0 组" not in text
        assert "project_root_unavailable" in page.materials_hint.text()
    assert "附加文件 1 个" in page.hint.text()


def test_without_attachments_the_prompt_is_unchanged(page, app):
    _select(page, 0)
    assert _send(page, app, "入口在哪？")
    prompt = page.fake_ai.calls[-1]["prompt"]
    assert "<file_excerpts>" not in prompt
    assert "<search_results>" not in prompt


def test_failed_attachment_is_reported_and_the_answer_still_shows(page, app):
    _select(page, 0)
    page.files_edit.setText("missing.py")
    assert _send(page, app, "看看")
    assert page.fake_ai.calls, "the question was still sent"
    assert "入口是 main.py。" in page.transcript.toPlainText()
    hint = page.materials_hint.text()
    assert "missing.py" in hint and "path_not_found" in hint


def test_paths_outside_the_project_are_refused_in_the_prompt(page, app):
    _select(page, 0)
    page.files_edit.setText("../beta/main.py")
    assert _send(page, app, "看看")
    prompt = page.fake_ai.calls[-1]["prompt"]
    assert "<file_excerpts>" not in prompt
    assert "path_outside_project" in page.materials_hint.text()


def test_absolute_attachment_path_is_refused_before_sending(page, app):
    _select(page, 0)
    page.files_edit.setText("C:/Windows/win.ini")
    page.input.setPlainText("看看")
    page.btn_send.click()
    app.processEvents()
    assert page.fake_ai.calls == []
    assert "附加文件路径无效" in page.hint.text()


def test_new_session_clears_attachments(page, app):
    _select(page, 0)
    page.files_edit.setText("main.py")
    page.keywords_edit.setText("x")
    assert _send(page, app, "x 在哪？")
    page.btn_new.click()
    app.processEvents()
    assert page.files_edit.text() == "" and page.keywords_edit.text() == ""
    assert _send(page, app, "再问")
    assert "<file_excerpts>" not in page.fake_ai.calls[-1]["prompt"]
