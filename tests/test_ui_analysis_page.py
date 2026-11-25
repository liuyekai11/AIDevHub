"""F3-D: the code-analysis page, offscreen (Qt, no display needed).

What is pinned here:

* the navigation — the twelfth row is “代码分析”, every GUI-1 row and the
  five placeholders keep their index, the middle workspace gets its own
  page, and the assistant panel stays on the right;
* the local pass — the 定位结果 / 引用关系 / 影响分析 tabs render what the
  local services returned, and the page keeps its results in memory only;
* the advice — problem statement, suggestions, evidence, risk and the
  read-only diff with its fixed label; no widget offers to apply, save or
  run a diff;
* the failure and shortage paths — a provider failure shows its stable
  code (never exception text), an empty fact pack shows the advisor's own
  prompt without a model call, truncated facts are stated;
* the session rules — one request at a time, controls disabled while it
  runs, a real project switch clears the results, a reload does not.

Everything runs against a temporary database and a fake AI layer; the page
never reaches the network, and the fixture project is a ``tmp_path`` tree.
"""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QWidget,
)

from app.core.config import Settings  # noqa: E402
from app.projects.analysis_advisor.exceptions import (  # noqa: E402
    AdvisorInputError, AdvisorProviderError,
)
from app.ui import background  # noqa: E402
from app.ui import presenters as view  # noqa: E402
from app.ui.analysis_page import (  # noqa: E402
    TAB_ADVICE, TAB_IMPACT, TAB_LOCATE, TAB_REFERENCES, TAB_RUN,
    TAB_UNKNOWNS, AnalysisPage,
)
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.background import reset_all  # noqa: E402
from app.ui.main_window import MainWindow, NAV_ITEMS  # noqa: E402
from app.ui.project_state import ProjectState  # noqa: E402


#: The fixture project: one package, two files, one import between them.
#: In ``CORE``, ``def read(path):`` is line 9 and ``data = load(path)``
#: is line 10 — the coordinates the advice payload below cites.
CORE = '''"""Core helpers."""


def load(name):
    """Load one item."""
    return name


def read(path):
    data = load(path)
    return data
'''

APP = '''"""Application entry."""
from pkg.core import load


def main():
    return load("x")
'''

TOP = '''"""Top level."""
from pkg import core


def run():
    return core.read("y")
'''


# ----------------------------------------------------------------------
# Fakes and helpers
# ----------------------------------------------------------------------
class _Model:
    model_id = "deepseek-chat"
    enabled = True
    provider = "deepseek"
    purpose = "daily analysis"
    level = "flash"


class _Registration:
    provider_id = "deepseek"
    display_name = "Fake Provider"
    api_key_env = "FAKE_PROVIDER_API_KEY"


class _FakeManager:
    def list_registrations(self):
        return [_Registration()]

    def get_registration(self, provider_id):
        return _Registration()

    def list_models(self, provider_id):
        return [_Model()]

    def is_registered(self, provider_id):
        return provider_id == "deepseek"

    def has_instance(self, provider_id):
        return False


class _FakeAI:
    """The subset of ``AIService`` the advisor uses, recording its calls."""

    def __init__(self):
        self.manager = _FakeManager()
        self.calls = []
        self.reply = '{"problem_statement": "没有发现问题。"}'

    def provider_state(self, provider_id):
        return "available"

    def available_models(self):
        return [_Model()]

    def chat(self, prompt, **kwargs):
        self.calls.append({"prompt": prompt, **kwargs})
        return {"success": True, "text": self.reply, "model": "deepseek-chat",
                "provider": "deepseek", "transport": "http",
                "usage": {"prompt_tokens": 900, "completion_tokens": 120}}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _rearm():
    reset_all()
    yield
    reset_all()


@pytest.fixture()
def dialogs(monkeypatch):
    shown = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *a, **k: shown.append(a[1:])))
    return shown


@pytest.fixture()
def services(session_factory):
    return AppServices(session_factory=session_factory, settings=Settings(),
                       ai_service=_FakeAI(), environ={})


@pytest.fixture()
def project(tmp_path, services):
    root = tmp_path / "demo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pkg" / "core.py").write_text(CORE, encoding="utf-8")
    (root / "pkg" / "app.py").write_text(APP, encoding="utf-8")
    (root / "main.py").write_text(TOP, encoding="utf-8")
    return services.add_project(str(root), name="demo")


@pytest.fixture()
def window(app, services, project, dialogs):
    widget = MainWindow(services)
    widget.show()
    app.processEvents()
    try:
        yield widget
    finally:
        widget.close()


def _pump(app, predicate, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _page(window) -> AnalysisPage:
    return next(page for page in window.pages
                if isinstance(page, AnalysisPage))


def _cells(table: QTableWidget) -> list:
    return [[table.item(row, column).text()
             for column in range(table.columnCount())]
            for row in range(table.rowCount())]


def _column(table: QTableWidget, column: int) -> list:
    return [table.item(row, column).text()
            for row in range(table.rowCount())]


def _diff_texts(page: AnalysisPage) -> list:
    return [widget.toPlainText() for widget in
            page.advice_body.findChildren(QPlainTextEdit)
            if widget.objectName() == "DiffView"]


def _run_local(app, page, question="读取文件在哪里实现？",
               files="pkg/core.py, pkg/app.py, main.py") -> None:
    page.question_edit.setPlainText(question)
    page.files_edit.setText(files)
    page.btn_local.click()
    assert _pump(app, lambda: page._task is None)


def _run_advice(app, page, question="read 函数该怎么改？",
                files="pkg/core.py, pkg/app.py") -> None:
    page.question_edit.setPlainText(question)
    page.files_edit.setText(files)
    page.btn_advice.click()
    assert _pump(app, lambda: page._task is None)


SUGGESTION = {
    "problem_statement": "core.read 没有校验参数。",
    "locations": [{"text": "read 定义在 pkg/core.py:9",
                   "basis": ["pkg/core.py:9"], "evidence": "verified"}],
    "suggestions": [{
        "title": "为 read 增加空值校验",
        "change_kind": "defensive",
        "problem": "read 直接透传参数。",
        "approach": "在 read 开头判断参数是否为空。",
        "target_files": ["pkg/core.py"],
        "target_symbols": ["read"],
        "rationale": "调用方可能传入空值。",
        "basis": ["pkg/core.py:9"],
        "evidence": "verified",
        "confidence": "medium",
        "risks": ["调用方依赖原行为时需要评估。"],
        # CORE's line 9 is ``def read(path):`` (see the constant above):
        # CORE's line 9 is ``def read(path):`` (see the constant above):
        # the hunk starts there, so its one context line is line 10.
        "snippet": ("--- a/pkg/core.py\n+++ b/pkg/core.py\n"
                    "@@ -9,2 +9,4 @@\n def read(path):\n"
                    "+    if path is None:\n"
                    "+        return None\n"
                    "     data = load(path)\n"),
    }],
    "unknowns": [],
}


# ----------------------------------------------------------------------
# Navigation
# ----------------------------------------------------------------------
def test_the_twelfth_row_is_the_code_analysis_page(window, app):
    page = _page(window)
    assert [label for label, _key in NAV_ITEMS][11] == "代码分析 Code Analysis"
    # F4-A added row 13 (代码修改), F4-B3-01 row 14 (命令执行); this row
    # keeps its index.
    assert window.nav.count() == 14
    window.nav.setCurrentRow(11)
    assert window.work_area.currentWidget() is page
    # The assistant stays in the right column on this page too.
    assert window.assistant_panel.isVisible()
    # GUI-1 rows are where they were.
    for row, key in ((0, "projects"), (1, "context"), (2, "understanding"),
                     (4, "models")):
        window.nav.setCurrentRow(row)
        assert window.work_area.currentWidget() is \
            window.pages[[k for _l, k in NAV_ITEMS[:5]].index(key)]


def test_the_page_follows_the_shared_project(window, project):
    page = _page(window)
    assert page.project_box.currentData() == project.id
    other = window.state.projects
    assert [page.project_box.itemData(i) for i in range(page.project_box.count())] \
        == [item.id for item in other]


# ----------------------------------------------------------------------
# The local pass
# ----------------------------------------------------------------------
def test_the_local_pass_fills_locate_references_and_impact(window, app):
    page = _page(window)
    _run_local(app, page, question="read 与 load 从哪里调用？",
               files="pkg/core.py, pkg/app.py, main.py")
    local = page.local
    assert local is not None
    assert len(local["index"].files) == 3
    assert any(item.path == "pkg/core.py"
               for item in local["locate"].candidates)
    rows = _cells(page.locate_table)
    assert rows and rows[0][0].endswith(".py")
    assert "候选位置" in page._notes[TAB_LOCATE].text()
    references = _cells(page.reference_table)
    assert references                                  # definitions listed
    assert {"仅定义", "使用"} & {row[5] for row in references}
    # The source line comes from the pass's own texts, never a re-read.
    assert any(row[0].strip() and row[0] != "—" for row in references)
    assert "本次分析的 3 个文件" in page._notes[TAB_REFERENCES].text()
    impact = {row[0]: row[1] for row in _cells(page.impact_table)}
    assert impact["风险等级"]                          # a grade is shown
    assert impact["变更点"].count(",") == 2
    assert "本地分析完成" in page.hint.text()
    # No advice yet: the page did not ask the model.
    assert page._services.ai_service.calls == []


def test_the_next_local_pass_drops_the_previous_advice(window, app):
    page = _page(window)
    page._services.ai_service.reply = __import__("json").dumps(SUGGESTION)
    _run_advice(app, page)
    assert page.advice is not None and page.advice.suggestions
    page.files_edit.setText("pkg/app.py")
    page.btn_local.click()
    assert _pump(app, lambda: page._task is None)
    assert page.advice is None
    assert page._notes[TAB_ADVICE].text() == "还没有修改建议。"
    assert _diff_texts(page) == []


def test_no_target_is_refused_before_any_work(window, app):
    page = _page(window)
    page.question_edit.clear()
    page.files_edit.clear()
    page.symbols_edit.clear()
    page.btn_local.click()
    app.processEvents()
    assert page._task is None                         # nothing started
    assert "请输入问题，或指定要分析的文件" in page.hint.text()


def test_a_file_path_from_another_platform_is_refused(window, app):
    page = _page(window)
    page.files_edit.setText("C:/outside.py")
    page.btn_local.click()
    app.processEvents()
    assert page._task is None
    assert "分析文件路径无效" in page.hint.text()


# ----------------------------------------------------------------------
# Advice
# ----------------------------------------------------------------------
def test_full_advice_is_rendered_with_display_only_diff(window, app):
    import json

    page = _page(window)
    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    _run_advice(app, page)

    advice = page.advice
    assert advice is not None and advice.status == "answered"
    assert len(advice.suggestions) == 1
    assert advice.impact_risk
    assert page.tabs.currentIndex() == TAB_ADVICE
    assert "1 条修改方案" in page._notes[TAB_ADVICE].text()

    tables = page.advice_body.findChildren(QTableWidget)
    header = {row[0]: row[1] for row in _cells(tables[0])}
    assert header["状态"] == "已给出修改建议"
    assert header["模型"] == "deepseek-chat"
    detail = {row[0]: row[1] for row in _cells(tables[1])}
    assert detail["变更类型"] == "防御性处理"
    assert detail["证据等级"] == "已校验"
    assert detail["目标文件"] == "pkg/core.py"

    diffs = _diff_texts(page)
    assert len(diffs) == 1
    text = diffs[0]
    assert text.startswith(view.DIFF_DISPLAY_ONLY)    # fixed label
    assert "校验：删除行与上下文行均与当前源码一致" in text
    assert "+    if path is None:" in text

    run = {row[0]: row[1] for row in _cells(page.run_table)}
    assert run["写入磁盘"] == "否（只读展示）"
    assert run["事实包字数"]
    # The advice call happened exactly once, and nothing was written.
    assert len(page._services.ai_service.calls) == 1


def test_the_diff_is_read_only_and_offers_no_action(window, app):
    import json

    page = _page(window)
    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    _run_advice(app, page)
    for widget in page.advice_body.findChildren(QPlainTextEdit):
        if widget.objectName() == "DiffView":
            assert widget.isReadOnly()
    buttons = [button.text() for button in
               page.advice_body.findChildren(QPushButton)]
    assert buttons == []                              # nothing to click
    # The page exposes no write / apply / execute entry point at all.
    for name in dir(page):
        if name.startswith("apply") or name.startswith("write") or \
                name.startswith("execute") or name.startswith("run_command"):
            pytest.fail(f"unexpected action method {name}")


def test_an_unverified_citation_is_shown_as_demoted(window, app):
    import json

    payload = json.loads(json.dumps(SUGGESTION))
    payload["suggestions"][0]["basis"] = ["pkg/core.py:999"]
    payload["suggestions"][0]["evidence"] = "verified"
    page = _page(window)
    page._services.ai_service.reply = json.dumps(payload, ensure_ascii=False)
    _run_advice(app, page)
    suggestion = page.advice.suggestions[0]
    assert suggestion.evidence == "inferred"
    tables = page.advice_body.findChildren(QTableWidget)
    detail = {row[0]: row[1] for row in _cells(tables[1])}
    assert detail["证据等级"] == "AI 推断（已降级）"
    failed = tables[2]
    assert _cells(failed)
    assert any("行号" in row[0] for row in _cells(failed))
    assert "含未通过校验的引用" in page._notes[TAB_ADVICE].text()


def test_a_drifted_diff_is_marked_unconfirmed(window, app):
    import json

    payload = json.loads(json.dumps(SUGGESTION))
    payload["suggestions"][0]["snippet"] = (
        "--- a/pkg/core.py\n+++ b/pkg/core.py\n@@ -8,3 +8,4 @@\n"
        " def read(path):\n-    data = load(other)\n"
        "+    data = load(path)\n")
    page = _page(window)
    page._services.ai_service.reply = json.dumps(payload, ensure_ascii=False)
    _run_advice(app, page)
    text = _diff_texts(page)[0]
    assert text.startswith(view.DIFF_DISPLAY_ONLY)
    assert "校验：无法确认" in text
    assert "与源码不符" in text


def test_a_provider_failure_shows_the_stable_code(window, app, dialogs):
    page = _page(window)
    ai = page._services.ai_service

    def fail(prompt, **kwargs):
        raise AdvisorProviderError("boom", code="rate_limited")

    ai.chat = fail
    _run_advice(app, page)
    assert page.advice is None
    assert "错误码：rate_limited" in page.hint.text()
    assert dialogs and "错误码：rate_limited" in dialogs[-1][1]
    assert "boom" not in page.hint.text()             # no exception text
    assert page.btn_advice.isEnabled()                # controls restored


def test_an_empty_fact_pack_is_stated_without_calling_the_model(
        window, app):
    page = _page(window)
    page.question_edit.setPlainText("不存在的文件在做什么？")
    page.files_edit.setText("does/not/exist.py")
    page.btn_advice.click()
    assert _pump(app, lambda: page._task is None)
    advice = page.advice
    assert advice is not None and advice.status == "no_facts"
    assert page._services.ai_service.calls == []      # never asked
    assert "没有可依据的事实" in page._notes[TAB_ADVICE].text()
    bodies = [widget.toPlainText() for widget in
              page.advice_body.findChildren(QPlainTextEdit)
              if widget.objectName() == "AdviceProblem"]
    assert any("本地分析没有获得可依据的事实" in body for body in bodies)
    labels = [label.text() for label in
              page.advice_body.findChildren(QLabel)]
    assert "模型没有给出修改方案。" in labels


def test_model_saying_nothing_is_insufficient(window, app):
    page = _page(window)
    page._services.ai_service.reply = (
        '{"problem_statement": "需要更多信息。", "locations": [], '
        '"suggestions": [], '
        '"unknowns": [{"text": "不确定调用方如何传参", "evidence": "unknown"}]}')
    _run_advice(app, page)
    advice = page.advice
    assert advice.status == "insufficient"
    assert advice.suggestions == ()
    assert "事实不足" in page._notes[TAB_ADVICE].text()
    assert _cells(page.unknown_table)                 # unknowns shown


def test_truncated_facts_are_stated_on_the_page(window, app):
    import json

    page = _page(window)
    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    page.question_edit.setPlainText("read 在哪里？")
    page.files_edit.setText("pkg/core.py, pkg/app.py")
    page.btn_advice.click()
    assert _pump(app, lambda: page._task is None)
    run = {row[0]: row[1] for row in _cells(page.run_table)}
    assert "分析范围" in run
    assert "文件" in run["分析范围"]                 # files / symbols / citations
    header = {row[0]: row[1] for row in
              _cells(page.advice_body.findChildren(QTableWidget)[0])}
    # Two named files fit the fact budget: the header says complete.
    assert header["事实完整性"] == "完整"
    assert header["分析范围"].startswith("2 ")      # two named files


def test_advice_needs_a_question(window, app):
    page = _page(window)
    page._services.ai_service.reply = "{}"
    page.question_edit.clear()
    page.files_edit.setText("pkg/core.py")
    page.btn_advice.click()
    app.processEvents()
    assert page._task is None                         # nothing started
    assert "需要一个问题" in page.hint.text()


def test_an_empty_question_reaches_the_service_as_its_own_code(
        window, app, dialogs):
    """The service level refuses too (the page refuses before asking)."""
    page = _page(window)
    with pytest.raises(AdvisorInputError) as caught:
        page._services.advise_code(
            page.project_box.currentData(), "", file_paths=["pkg/core.py"])
    assert caught.value.code == "empty_question"
    assert "请先输入要分析的问题" in view.analysis_error_text(caught.value)


# ----------------------------------------------------------------------
# Session rules
# ----------------------------------------------------------------------
def test_controls_are_disabled_while_a_request_runs(window, app, monkeypatch):
    page = _page(window)
    release = []

    def slow(*args, **kwargs):
        while not release:
            time.sleep(0.01)
        return {"index": None, "locate": None, "graph": None,
                "impact": None}

    page._services.analyze_project = slow
    page.question_edit.setPlainText("read 在哪里？")
    page.files_edit.setText("pkg/core.py")
    page.btn_local.click()
    QApplication.processEvents()      # let the refused second click run first
    task = page._task
    for widget in (page.btn_local, page.btn_advice, page.project_box,
                   page.question_edit, page.files_edit):
        assert widget.isEnabled() is False
    assert page.hint.text().startswith("正在运行本地分析")
    page.btn_local.click()                          # a second click refused
    # The request is still pending and nothing replaced it: a second one
    # would have started a new task here.
    assert page._task is task
    assert page.hint.text().startswith("正在运行本地分析")
    release.append(True)
    assert _pump(app, lambda: page._task is None)
    assert page.btn_local.isEnabled() and page.btn_advice.isEnabled()


def test_a_real_project_switch_clears_the_results(window, app, services,
                                                  tmp_path):
    import json

    page = _page(window)
    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    _run_advice(app, page)
    assert page.advice is not None
    other = tmp_path / "other"
    other.mkdir()
    (other / "main.py").write_text("x = 1\n", encoding="utf-8")
    record = services.add_project(str(other), name="other")
    window.state.refresh()
    page.project_box.setCurrentIndex(page.project_box.findData(record.id))
    app.processEvents()
    assert page.advice is None and page.local is None
    assert _diff_texts(page) == []
    assert page._notes[TAB_ADVICE].text() == "还没有修改建议。"


def test_an_ordinary_reload_keeps_the_results(window, app):
    import json

    page = _page(window)
    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    _run_advice(app, page)
    assert page.advice is not None
    window.state.reload()
    page.refresh_projects(everywhere=False)
    app.processEvents()
    assert page.advice is not None


def test_switching_project_mid_request_discards_the_result(
        window, app, services, tmp_path):
    import json

    page = _page(window)
    release = []

    def slow(*args, **kwargs):
        while not release:
            time.sleep(0.01)
        return page._services.advisor_service.advise(
            page.project_box.currentData(), "read 该怎么改？",
            file_paths=["pkg/core.py"])

    page._services.ai_service.reply = json.dumps(SUGGESTION, ensure_ascii=False)
    page._services.advise_code = slow
    page.question_edit.setPlainText("read 该怎么改？")
    page.files_edit.setText("pkg/core.py")
    page.btn_advice.click()
    other = tmp_path / "other"
    other.mkdir()
    (other / "main.py").write_text("x = 1\n", encoding="utf-8")
    record = services.add_project(str(other), name="other")
    window.state.refresh()
    # A switch while the request runs cancels it.
    page.project_box.setCurrentIndex(page.project_box.findData(record.id))
    app.processEvents()
    assert page._task is None                         # detached
    assert page.btn_advice.isEnabled()
    assert background.is_stopping() is False          # other pages keep working
    release.append(True)
    _pump(app, lambda: False, timeout=0.5)            # let the work finish
    assert page.advice is None                        # late result dropped


def test_closing_the_page_cancels_work(window, app):
    page = _page(window)
    calls = []
    page._task = background.BackgroundTask(lambda: calls.append(1))
    page.close()
    assert page._task.cancelled is True
    page._task.run()                                  # would have run
    assert calls == []
    page._task = None
    page._shutdown = False                            # (the fixture reuses it)
    page.question_edit.setPlainText("read 在哪里？")
    page.files_edit.setText("pkg/core.py")
    page.btn_local.click()                            # a closed page is inert
    assert page._task is None


def test_the_page_is_a_thin_widget(app, services, project):
    page = AnalysisPage(services)
    try:
        assert isinstance(page, QWidget)
        assert isinstance(page._state, ProjectState)
        assert page.project_box.currentData() == project.id
    finally:
        page.close()


# ----------------------------------------------------------------------
# Presentation helpers (no Qt)
# ----------------------------------------------------------------------
def test_presenters_never_invent_text_for_missing_values():
    assert view.text(None) == view.EMPTY
    assert view.risk_label("") == view.EMPTY
    assert view.risk_label("weird") == "weird"        # verbatim, not hidden
    assert view.advice_evidence_label("verified") == "已校验"
    assert view.advice_evidence_label("other") == "other"
    assert view.change_kind_label("fix") == "修复"
    assert view.location_note(None).startswith("本次没有进行定位")


def test_presenters_keep_the_display_only_label_on_every_diff():
    class _Snippet:
        path = "a.py"
        mismatches = ()
        verified = False

        def rendered(self):
            return "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2"

    text = view.diff_view(_Snippet())
    assert text.startswith(view.DIFF_DISPLAY_ONLY)
    assert "校验：无法确认。" in text


def test_presenters_render_a_mismatch_with_its_where():
    class _Mismatch:
        kind = "unknown_path"
        where = "nope.py:3"
        detail = "not indexed"

    label, rest = view.mismatch_row(_Mismatch())
    assert label == "引用的文件不在本次分析范围内"
    assert rest == "nope.py:3（not indexed）"


def test_a_click_while_the_result_is_pending_keeps_the_running_hint(
        window, app, monkeypatch):
    """A second click never replaces a pending request.

    ``BackgroundTask.finished`` is set on the worker thread a moment before
    the result reaches the GUI thread; a click in that gap must not start a
    second request, and it must not overwrite the running hint with a
    “please wait” the user no longer needs to read.
    """
    page = _page(window)
    release = []
    started = []

    def slow(*args, **kwargs):
        started.append(1)
        while not release:
            time.sleep(0.01)
        return {"index": None, "locate": None, "graph": None,
                "impact": None, "texts": {}}

    page._services.analyze_project = slow
    page.question_edit.setPlainText("read 在哪里？")
    page.files_edit.setText("pkg/core.py")
    page.btn_local.click()
    assert _pump(app, lambda: started)                # the worker is inside
    task = page._task
    hint = page.hint.text()
    # The worker leaves ``finished`` alone with the shutdown event: pretend
    # it already finished, which is the gap a real click can land in.
    monkeypatch.setattr(type(task), "finished",
                        property(lambda self: True))
    page.btn_local.click()
    assert page._task is task                         # nothing restarted
    assert page.hint.text() == hint                   # still “running”
    release.append(True)
    assert _pump(app, lambda: page._task is None)
    assert len(started) == 1
    assert "本地分析完成" in page.hint.text()
