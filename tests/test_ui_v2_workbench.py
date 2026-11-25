"""UI V2: the three-column workbench, offscreen (Qt, no display needed).

What is pinned here:

* the layout — navigation, the current page and the always-visible
  assistant, side by side; the assistant is *not* part of the middle stack;
* the navigation — the assistant row focuses the right panel and leaves
  the workspace alone; the eleven GUI-1 rows and the six placeholders stay;
* the shared project state — a project chosen on any page is the project
  every page shows, in both directions, including the Projects table;
* the session rule — an ordinary refresh never resets the assistant's
  conversation; a real project switch does.
"""
from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QListWidget,
    QMessageBox,
    QSplitter,
    QStackedWidget,
)

from app.core.config import Settings  # noqa: E402
from app.ui.analysis_page import AnalysisPage  # noqa: E402
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.assistant_page import AssistantPage  # noqa: E402
from app.ui.changes_page import ChangesPage  # noqa: E402
from app.ui.commands_page import CommandsPage  # noqa: E402
from app.ui.background import reset_all  # noqa: E402
from app.ui.context_page import ContextPage  # noqa: E402
from app.ui.main_window import NAV_ITEMS, PLACEHOLDER_TEXT, MainWindow  # noqa: E402
from app.ui.models_page import ModelsPage  # noqa: E402
from app.ui.project_state import ProjectState  # noqa: E402
from app.ui.projects_page import ProjectsPage  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402
from app.ui.understanding_page import UnderstandingPage  # noqa: E402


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
    def __init__(self):
        self.manager = _FakeManager()
        self.calls = []

    def provider_state(self, provider_id):
        return "available"

    def available_models(self):
        return [_Model()]

    def check_provider(self, provider_id):
        return {"ok": True, "models": ["deepseek-chat"],
                "transport": "http", "elapsed": 0.1}

    def chat(self, prompt, **_kwargs):
        self.calls.append(prompt)
        return {"success": True, "text": "回答。", "model": "deepseek-chat",
                "provider": "deepseek", "transport": "http"}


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
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.Yes))
    return shown


@pytest.fixture()
def services(session_factory):
    return AppServices(session_factory=session_factory, settings=Settings(),
                       ai_service=_FakeAI(), environ={})


@pytest.fixture()
def project_dirs(tmp_path):
    for name in ("alpha", "beta", "gamma"):
        path = tmp_path / name
        path.mkdir()
        (path / "main.py").write_text("x = 1\n", encoding="utf-8")
    return tmp_path


@pytest.fixture()
def projects(services, project_dirs):
    return [services.add_project(str(project_dirs / name), name=name.title())
            for name in ("alpha", "beta")]


@pytest.fixture()
def window(app, services, projects):
    """A window over a database that already holds alpha and beta."""
    widget = MainWindow(services)
    widget.show()
    app.processEvents()
    try:
        yield widget
    finally:
        # No pumping here: the next test re-arms the background first, and
        # a queued late result must not run against widgets of this test.
        widget.close()


@pytest.fixture()
def empty_window(app, services):
    """A window built before any project exists — the empty workbench.

    The state settles its one selection in its own constructor, so a window
    built after ``projects`` already knows alpha and beta. The tests that
    pin the empty-list start therefore cannot share ``window`` and build
    theirs over the untouched database instead.
    """
    widget = MainWindow(services)
    widget.show()
    app.processEvents()
    try:
        yield widget
    finally:
        widget.close()


def _pump(app, predicate, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _page(window, cls):
    return next(page for page in window.pages if isinstance(page, cls))


def _ids(page) -> list:
    box = page.project_box
    return [box.itemData(index) for index in range(box.count())]


# ----------------------------------------------------------------------
# ProjectState on its own
# ----------------------------------------------------------------------
def test_state_keeps_the_selection_on_reload(services, projects):
    state = ProjectState(services)
    assert state.reload() == projects[0].id  # first project by default
    state.select(projects[1].id)
    assert state.reload() == projects[1].id
    assert state.reason == "select"


def test_state_emits_only_on_a_real_change(services, projects):
    state = ProjectState(services)
    state.reload()
    seen = []
    state.changed.connect(seen.append)
    state.select(projects[0].id)          # already current
    state.select(None)                    # ignored
    state.select(9999)                    # not listed: ignored
    state.reload()                        # same list, same project
    assert seen == []
    state.select(projects[1].id)
    assert seen == [projects[1].id]


def test_state_falls_back_when_the_project_is_gone(services, projects):
    state = ProjectState(services)

    class _View:
        def __init__(self, source, listed):
            self._source, self._listed = source, listed

        def list_projects(self):
            return list(self._listed)

    state._services = _View(services, projects)
    state.reload()
    state.select(projects[1].id)
    state._services = _View(services, [projects[0]])
    assert state.reload() == projects[0].id
    assert state.reason == "fallback"


def test_state_reports_a_read_failure_instead_of_raising():
    class _Broken:
        def list_projects(self):
            raise RuntimeError("database is locked")

    state = ProjectState(_Broken())
    assert state.reload() is None
    assert "读取项目列表失败" in state.error
    assert state.projects == []


def test_state_refresh_selects_a_project_added_through_the_dialog(
        services, project_dirs):
    state = ProjectState(services)
    state.reload()
    record = services.add_project(str(project_dirs / "gamma"))
    state.note_added(record.id)
    assert state.refresh() == record.id
    assert state.reason == "add"


# ----------------------------------------------------------------------
# Layout
# ----------------------------------------------------------------------
def test_workbench_has_navigation_workspace_and_assistant_side_by_side(
        window):
    splitter = window.centralWidget().findChild(QSplitter)
    assert splitter is not None and splitter.orientation() == Qt.Horizontal
    nav, work, assistant = (splitter.widget(0), splitter.widget(1),
                            splitter.widget(2))
    assert nav is window.nav
    assert work is window.work_area
    assert assistant is window.assistant_panel
    assert splitter.count() == 3
    assert splitter.isCollapsible(2) is False
    # The assistant is in the right column, not in the middle stack.
    assert assistant.isAncestorOf(_page(window, AssistantPage))
    assert _page(window, AssistantPage) not in [
        window.work_area.widget(index)
        for index in range(window.work_area.count())]


def test_gui1_pages_and_placeholders_are_kept(window):
    nav = window.findChild(QListWidget)
    stack = window.findChild(QStackedWidget)
    # F3-D appends the code-analysis page, F4-A the code-changes page,
    # F4-B3-01 the commands page: 14 rows, the GUI-1 11 first.
    assert nav.count() == len(NAV_ITEMS) == 14
    assert stack is window.work_area
    # GUI-1 page order and indexes are kept: the assistant still owns
    # index 3 of ``window.pages`` and its former workspace slot; the new
    # page is appended after GUI-1's pages.
    assert [type(page) for page in window.pages] == [
        ProjectsPage, ContextPage, UnderstandingPage, AssistantPage,
        ModelsPage, AnalysisPage, ChangesPage, CommandsPage]
    assert window.pages[3] is window.assistant
    assert stack.count() == 9              # + the placeholder, + analysis,
                                           # + changes, + commands
    assert [window._nav_indexes[row] for row in range(14)] == [
        0, 1, 2, 3, 4, 5, 5, 5, 5, 5, 5, 6, 7, 8]
    labels = [nav.item(row).text() for row in range(nav.count())]
    assert all("后续功能" in labels[row] for row in range(5, 11))
    assert labels[11] == "代码分析 Code Analysis"
    assert labels[12] == "代码修改 Code Changes"
    assert labels[13] == "命令执行 Commands"
    assert "代码分析" in PLACEHOLDER_TEXT
    assert "代码修改" in PLACEHOLDER_TEXT
    assert "命令执行" in PLACEHOLDER_TEXT

    nav.setCurrentRow(5)
    placeholder = stack.currentWidget()
    assert placeholder.text() == PLACEHOLDER_TEXT


def test_every_page_uses_the_one_shared_state(window):
    for page in window.pages:
        assert page._state is window.state


# ----------------------------------------------------------------------
# Navigation
# ----------------------------------------------------------------------
def test_navigation_switches_the_middle_workspace(window):
    expected = {0: window.pages[0], 1: window.pages[1],
                2: window.pages[2], 4: window.pages[4],
                11: window.pages[5]}          # 代码分析 (F3-D)
    for row, page in expected.items():
        window.nav.setCurrentRow(row)
        assert window.work_area.currentWidget() is page, f"row {row}"


def test_assistant_navigation_focuses_the_panel_without_switching(window):
    app = QApplication.instance()
    window.nav.setCurrentRow(1)
    middle = window.work_area.currentWidget()
    assert middle is window.pages[1]

    window.nav.setCurrentRow(3)            # “AI 助手 Assistant”
    assert window.work_area.currentWidget() is middle
    assert window.assistant_panel.isVisible()
    assert window.assistant.input.hasFocus() or not window.isActiveWindow()


def test_assistant_panel_stays_visible_on_every_page(window):
    for row in (0, 1, 2, 4, 7, 11):
        window.nav.setCurrentRow(row)
        assert window.assistant_panel.isVisible(), f"row {row}"
        assert window.assistant.isVisible(), f"row {row}"


# ----------------------------------------------------------------------
# Shared project state, both directions
# ----------------------------------------------------------------------
def test_a_project_chosen_on_context_is_the_project_everywhere(
        window, projects):
    window.nav.setCurrentRow(1)
    context = _page(window, ContextPage)
    understanding = _page(window, UnderstandingPage)
    assistant = _page(window, AssistantPage)

    context.project_box.setCurrentIndex(
        context.project_box.findData(projects[0].id))
    QApplication.processEvents()
    context.project_box.setCurrentIndex(
        context.project_box.findData(projects[1].id))
    QApplication.processEvents()

    assert window.state.current_id == projects[1].id
    assert understanding.project_box.currentData() == projects[1].id
    assert assistant.project_box.currentData() == projects[1].id


def test_a_project_selected_in_the_projects_table_is_the_project_everywhere(
        window, projects):
    window.nav.setCurrentRow(0)
    projects_page = _page(window, ProjectsPage)
    row = projects_page._row_for(projects[1].id)
    projects_page.table.selectRow(row)
    QApplication.processEvents()

    assert window.state.current_id == projects[1].id
    for page in (_page(window, ContextPage), _page(window, UnderstandingPage),
                 _page(window, AssistantPage)):
        assert page.project_box.currentData() == projects[1].id


def test_the_projects_table_follows_a_project_chosen_elsewhere(
        window, projects):
    projects_page = _page(window, ProjectsPage)
    row = projects_page._row_for(projects[0].id)
    projects_page.table.selectRow(row)
    QApplication.processEvents()

    understanding = _page(window, UnderstandingPage)
    understanding.project_box.setCurrentIndex(
        understanding.project_box.findData(projects[1].id))
    QApplication.processEvents()
    assert projects_page._selected_id() == projects[1].id


def test_navigation_brings_a_new_project_into_every_page(
        empty_window, services, project_dirs):
    """GUI-1 behaviour kept: a project added elsewhere shows up on switching."""
    window = empty_window
    assert _ids(_page(window, ContextPage)) == []
    record = services.add_project(str(project_dirs / "gamma"))
    window.state.reload()
    assert window.state.error == ""                 # the read succeeded
    assert _ids(_page(window, ContextPage)) == [record.id]
    assert _ids(_page(window, UnderstandingPage)) == [record.id]
    assert _ids(_page(window, AssistantPage)) == [record.id]
    assert _page(window, ContextPage).project_box.currentData() == record.id
    assert window.state.reason == "fallback"


def test_navigation_reloads_the_shared_state(window):
    seen = []
    original = window.state.reload

    def reload(**kwargs):
        seen.append(True)
        return original(**kwargs)

    window.state.reload = reload
    window.nav.setCurrentRow(1)
    assert seen


# ----------------------------------------------------------------------
# The assistant session
# ----------------------------------------------------------------------
def _ask(page, app, question):
    page.input.setPlainText(question)
    page.btn_send.click()
    # Settle first (a refusal returns before any task exists), then wait for
    # the worker's result: ``_task`` is not None while the turn is pending.
    _pump(app, lambda: page._task is not None, timeout=2.0)
    return _pump(app, lambda: page._task is None)


def test_an_ordinary_refresh_never_resets_the_session(window, projects,
                                                       dialogs):
    app = QApplication.instance()
    assistant = _page(window, AssistantPage)
    assistant.project_box.setCurrentIndex(
        assistant.project_box.findData(projects[0].id))
    app.processEvents()
    assert _ask(assistant, app, "入口在哪？")
    assert assistant.turns

    # Navigation reloads the shared list; nothing about it is a switch.
    window.nav.setCurrentRow(0)
    window.nav.setCurrentRow(1)
    window.state.reload()
    assistant.refresh_projects()
    QApplication.processEvents()

    assert len(assistant.turns) == 1
    assert "入口在哪？" in assistant.transcript.toPlainText()
    assert assistant.project_box.currentData() == projects[0].id


def test_a_real_project_switch_starts_a_new_session(window, projects,
                                                    dialogs):
    app = QApplication.instance()
    assistant = _page(window, AssistantPage)
    assistant.project_box.setCurrentIndex(
        assistant.project_box.findData(projects[0].id))
    app.processEvents()
    assert _ask(assistant, app, "入口在哪？")
    assert assistant.turns

    understanding = _page(window, UnderstandingPage)
    understanding.project_box.setCurrentIndex(
        understanding.project_box.findData(projects[1].id))
    app.processEvents()

    assert assistant.turns == []
    assert assistant.transcript.toPlainText() == ""
    assert assistant.project_box.currentData() == projects[1].id


def test_a_switch_made_in_the_assistant_reaches_the_other_pages(
        window, projects):
    app = QApplication.instance()
    assistant = _page(window, AssistantPage)
    assistant.project_box.setCurrentIndex(
        assistant.project_box.findData(projects[1].id))
    app.processEvents()
    assert window.state.current_id == projects[1].id
    assert (_page(window, ContextPage).project_box.currentData()
            == projects[1].id)


def test_the_automatic_first_project_does_not_reset_the_session(
        empty_window, services, project_dirs, dialogs):
    """The pick filled in when the list was empty is a load, not a switch."""
    app = QApplication.instance()
    window = empty_window
    assistant = _page(window, AssistantPage)
    assert _ids(assistant) == []
    assistant.input.setPlainText("项目还没有，先问一句")
    assistant.btn_send.click()
    assert "没有可选项目" in assistant.hint.text()   # no project: refused
    # A transcript written later by hand stands in for a session that
    # predates the first project.
    _prefill_turn(assistant)

    record = services.add_project(str(project_dirs / "gamma"))
    window.state.reload()
    QApplication.processEvents()

    assert assistant.project_box.currentData() == record.id
    assert len(assistant.turns) == 1
    assert "早先的问题" in assistant.transcript.toPlainText()


def _prefill_turn(assistant) -> None:
    from app.projects.assistant import AssistantTurn

    assistant._turns = [AssistantTurn(
        project_id=0, question="早先的问题", answer="早先的回答",
        model="deepseek-chat", provider="deepseek", transport="http",
        elapsed_ms=1, context_chars=0, prompt_chars=0, knowledge_entries=0,
        history_turns=0, completeness="complete")]
    assistant._render()


# ----------------------------------------------------------------------
# Theme and stand-alone pages
# ----------------------------------------------------------------------
def test_theme_applies_a_dark_stylesheet(app):
    apply_theme(app)
    sheet = app.styleSheet()
    assert "QListWidget#Navigation" in sheet
    assert "#14161a" in sheet.lower()        # the window surface
    assert "AssistantPanel" in sheet


def test_pages_built_alone_still_work_with_a_private_state(services,
                                                          projects):
    """No window, no injected state: each page owns its list and selection."""
    for page in (ContextPage(services), UnderstandingPage(services),
                 AssistantPage(services), ProjectsPage(services),
                 AnalysisPage(services)):
        try:
            assert isinstance(page._state, ProjectState)
        finally:
            page.close()
    page = ContextPage(services)
    try:
        assert _ids(page) == [projects[0].id, projects[1].id]
        assert page.project_box.currentData() == projects[0].id
    finally:
        page.close()
