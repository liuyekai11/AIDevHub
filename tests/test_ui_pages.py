"""GUI-1: page behaviour tests (Qt, ``offscreen`` platform).

These tests drive the real pages against a temporary database and a fake AI
layer. They pin the promises of this stage:

* the navigation switches pages and unimplemented sections stay placeholders;
* a background task reports its exception instead of crashing the process;
* every page is usable with no API key configured;
* a scan and an AI understanding render their results into the widgets.

Widgets are only ever touched on the GUI thread: each test pumps the Qt event
loop until the page's background task has delivered its signal.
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
    QListWidget,
    QMessageBox,
    QStackedWidget,
    QTableWidget,
)

from app.core.config import Settings  # noqa: E402
from app.ai.credential_store import ProviderCredentialStore  # noqa: E402
from app.projects.adapter_base import TechStack  # noqa: E402
from app.projects.understanding.models import (  # noqa: E402
    EvidenceItem,
    ModuleSummary,
    ProjectUnderstandingResult,
)
from app.projects.understanding.exceptions import (  # noqa: E402
    UnderstandingProviderError,
)
from app.ui import background  # noqa: E402
from app.ui import presenters as view  # noqa: E402
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.background import BackgroundTask  # noqa: E402
from app.ui.analysis_page import AnalysisPage  # noqa: E402
from app.ui.assistant_page import AssistantPage  # noqa: E402
from app.ui.changes_page import ChangesPage  # noqa: E402
from app.ui.commands_page import CommandsPage  # noqa: E402
from app.ui.context_page import ContextPage  # noqa: E402
from app.ui.main_window import (  # noqa: E402
    NAV_ITEMS,
    PLACEHOLDER_TEXT,
    MainWindow,
)
from app.ui.models_page import ModelsPage  # noqa: E402
from app.ui.projects_page import ProjectsPage  # noqa: E402
from app.ui.understanding_page import UnderstandingPage  # noqa: E402


# ----------------------------------------------------------------------
# Fixtures and helpers
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _rearm_background():
    """A test that closes a window must not stop later tasks."""
    background.reset_all()
    yield
    background.reset_all()


@pytest.fixture()
def fake_services(monkeypatch, session_factory):
    """Isolated AppServices whose AI calls are faked per test."""
    import app.ui.app_services as module

    def build(*args, **kwargs):
        kwargs.setdefault("session_factory", session_factory)
        kwargs.setdefault("settings", Settings())
        return AppServices(*args, **kwargs)

    monkeypatch.setattr(module, "AppServices", build)
    monkeypatch.setattr("app.ui.main_window.AppServices", build)

    ai = _FakeAI()
    services = AppServices(session_factory=session_factory,
                           settings=Settings(), ai_service=ai, environ=_Env())
    return services, ai


class _Env:
    """Injectable environment mapping for :class:`AppServices`."""

    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, name, default=None):
        return self.data.get(name, default)


def _pump(app, predicate, timeout: float = 15.0) -> bool:
    """Run the event loop until ``predicate()`` is true or time runs out."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _silence_dialogs(monkeypatch) -> list:
    """Record modal dialogs instead of blocking on them."""
    calls = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *args, **kwargs: calls.append(args[1:])))
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.Yes))
    return calls


def _cells(table: QTableWidget) -> list:
    return [[table.item(row, column).text()
             for column in range(table.columnCount())]
            for row in range(table.rowCount())]


def _kv(table: QTableWidget) -> dict:
    return {table.item(row, 0).text(): table.item(row, 1).text()
            for row in range(table.rowCount())}


# ----------------------------------------------------------------------
# Fake AI layer (no network, no API key)
# ----------------------------------------------------------------------
class _FakeState:
    def __init__(self, value: str):
        self.value = value


class _Registration:
    def __init__(self, provider_id: str):
        self.provider_id = provider_id
        self.display_name = "Fake Provider"
        self.api_key_env = "FAKE_PROVIDER_API_KEY"


class _Model:
    def __init__(self, model_id: str):
        self.model_id = model_id
        self.provider = "deepseek"
        self.purpose = "daily analysis"
        self.level = "flash"
        self.enabled = True


class _FakeManager:
    def __init__(self):
        self._registration = _Registration("deepseek")
        self._models = [_Model("deepseek-flash")]

    def list_registrations(self):
        return [self._registration]

    def get_registration(self, provider_id):
        return self._registration

    def list_models(self, provider_id):
        return list(self._models)

    def is_registered(self, provider_id):
        return provider_id == "deepseek"

    def has_instance(self, provider_id):
        return False


class _FakeAI:
    """The subset of ``AIService`` the pages use."""

    def __init__(self):
        self.manager = _FakeManager()
        self.check_result = {"ok": True, "models": ["deepseek-chat"],
                             "transport": "http", "elapsed": 0.5}

    def provider_state(self, provider_id):
        return _FakeState("available")

    def available_models(self):
        return list(self.manager._models)

    def check_provider(self, provider_id):
        return dict(self.check_result)


class _FakeReader:
    """Stands in for ``ProjectContextReader`` on the Context page."""

    def __init__(self, result):
        self.result = result

    def read(self, project_id, **kwargs):
        return self.result


class _FakeRead:
    def __init__(self):
        from types import SimpleNamespace

        self.project_id = 1
        self.completeness = "partial"
        self.status = "read"
        self.missing_sources = ("git",)
        self.sources = {"project": "read", "git": "not_collected"}
        self.warnings = ("read: git snapshot has not been collected",)
        self.read_at = None
        self.context = SimpleNamespace(
            knowledge_completeness="complete",
            to_json=lambda indent=None: '{"project": {"project_id": 1}}')


def _result(project_id: int = 1) -> ProjectUnderstandingResult:
    return ProjectUnderstandingResult(
        project_id=project_id,
        project_name="demo",
        overview="A small demo service.",
        technical_stack_analysis=[EvidenceItem(
            text="Uses FastAPI.", evidence="detected",
            basis=("pyproject.toml",))],
        core_modules=[ModuleSummary(name="app", roles=("entry",))],
        context_completeness="complete",
        knowledge_completeness="partial",
        model_info={"model": "deepseek-flash", "provider": "deepseek",
                    "transport": "http", "prompt_version": "1.0",
                    "prompt_tokens": 900, "completion_tokens": 200,
                    "options": {"temperature": 0.2,
                                "budget": {"max_chars": 120000}}},
    )


# ----------------------------------------------------------------------
# AppServices wiring
# ----------------------------------------------------------------------
def test_app_services_without_api_key_is_a_normal_state(
        session_factory, tmp_path, monkeypatch):
    # The manager reads the real environment and Settings() loads the
    # developer's .env since python-dotenv 1.2 (override=False does not stop
    # it). This test is about the "no key" state, so Settings is replaced by
    # a plain object and the env var is removed for the test's duration.
    # Real credentials are never read by the suite.
    from types import SimpleNamespace

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    services = AppServices(
        session_factory=session_factory,
        settings=SimpleNamespace(default_model="deepseek-flash"),
        environ={},
        credential_store=ProviderCredentialStore.under(tmp_path))
    assert services.api_key_configured("deepseek") is False
    assert services.list_projects() == []
    assert "deepseek" in services.provider_ids()


# ----------------------------------------------------------------------
# Background task
# ----------------------------------------------------------------------
def test_background_task_returns_value(app):
    seen = {}
    task = BackgroundTask(lambda: 41 + 1)
    task.signals.completed.connect(lambda value: seen.setdefault("v", value))
    task.run()
    app.processEvents()
    assert seen == {"v": 42}


def test_background_task_reports_exception_as_value(app):
    seen = {}
    error = UnderstandingProviderError("boom", code="rate_limited")

    def work():
        raise error

    task = BackgroundTask(work)
    task.signals.completed.connect(lambda value: seen.setdefault("v", value))
    task.signals.failed.connect(lambda value: seen.setdefault("e", value))
    task.run()
    app.processEvents()
    assert seen == {"e": error}


def test_cancelled_background_task_never_runs_its_work():
    called = []
    task = BackgroundTask(lambda: called.append(1))
    task.cancel()
    task.run()
    assert called == []


# ----------------------------------------------------------------------
# Main window navigation
# ----------------------------------------------------------------------
def test_main_window_builds_five_pages_and_one_placeholder(app, fake_services):
    services, _ai = fake_services
    window = MainWindow(services)
    try:
        nav = window.findChild(QListWidget)
        stack = window.findChild(QStackedWidget)
        # F3-D appends the code-analysis page after the GUI-1 rows; F4-A
        # appends the code-changes page after it; F4-B3-01 appends the
        # commands page after that.
        assert nav.count() == len(NAV_ITEMS) == 14
        assert len(window.pages) == 8
        assert isinstance(window.pages[0], ProjectsPage)
        assert isinstance(window.pages[1], ContextPage)
        assert isinstance(window.pages[2], UnderstandingPage)
        assert isinstance(window.pages[3], AssistantPage)
        assert isinstance(window.pages[4], ModelsPage)
        assert isinstance(window.pages[5], AnalysisPage)
        assert isinstance(window.pages[6], ChangesPage)
        assert isinstance(window.pages[7], CommandsPage)
        assert stack.count() == 9  # eight pages + one shared placeholder

        labels = [nav.item(row).text() for row in range(nav.count())]
        assert all("后续功能" in labels[row] for row in range(5, 11))
        assert labels[11] == "代码分析 Code Analysis"
        assert labels[12] == "代码修改 Code Changes"
        assert labels[13] == "命令执行 Commands"

        # Switching rows switches pages. UI V2 keeps the three-column layout
        # but the assistant is a permanent right panel, so its row (3) only
        # focuses it and leaves the workspace where it was.
        expected = [0, 1, 2, 2, 4, 5, 5, 5, 5, 5, 5, 6, 7, 8]
        for row, index in enumerate(expected):
            nav.setCurrentRow(row)
            assert stack.currentIndex() == index, f"row {row}"

        nav.setCurrentRow(5)
        placeholder = stack.currentWidget()
        assert isinstance(placeholder, QLabel)
        assert placeholder.text() == PLACEHOLDER_TEXT
    finally:
        window.close()
        app.processEvents()


def test_close_cancels_background_work(app, fake_services):
    services, _ai = fake_services
    window = MainWindow(services)
    window.close()
    app.processEvents()
    assert background.is_stopping() is True


# ----------------------------------------------------------------------
# Fix-1: project list refresh on navigation
# ----------------------------------------------------------------------
def _combo_ids(page) -> list:
    box = page.project_box
    return [box.itemData(index) for index in range(box.count())]


def test_navigation_refreshes_project_lists_after_add(app, fake_services,
                                                      project_dir):
    """A project added on Projects appears without restarting the app."""
    services, _ai = fake_services
    window = MainWindow(services)
    try:
        context_page = window.pages[1]
        understanding_page = window.pages[2]
        assert _combo_ids(context_page) == []
        assert _combo_ids(understanding_page) == []

        record = services.add_project(str(project_dir))
        assert _combo_ids(context_page) == []  # nothing refreshes implicitly

        window.nav.setCurrentRow(1)  # Context
        assert _combo_ids(context_page) == [record.id]
        assert context_page.project_box.currentData() == record.id

        window.nav.setCurrentRow(2)  # Understanding
        assert _combo_ids(understanding_page) == [record.id]
        assert understanding_page.project_box.currentData() == record.id
    finally:
        window.close()
        app.processEvents()


def test_navigation_refresh_keeps_the_selected_project(app, fake_services,
                                                       tmp_path):
    services, _ai = fake_services
    first = services.add_project(str(_project(tmp_path, "a")))
    second = services.add_project(str(_project(tmp_path, "b")))
    window = MainWindow(services)
    try:
        page = window.pages[1]
        window.nav.setCurrentRow(1)
        assert _combo_ids(page) == [first.id, second.id]
        page.project_box.setCurrentIndex(page.project_box.findData(second.id))

        window.nav.setCurrentRow(3)            # AI Assistant: right panel
        assert window.work_area.currentWidget() is page
        assert page.project_box.currentData() == second.id
    finally:
        window.close()
        app.processEvents()


def test_refresh_falls_back_when_selected_project_is_gone(app, fake_services,
                                                          tmp_path):
    services, _ai = fake_services
    first = services.add_project(str(_project(tmp_path, "a")))
    second = services.add_project(str(_project(tmp_path, "b")))
    page = ContextPage(services)
    try:
        page.project_box.setCurrentIndex(page.project_box.findData(second.id))
        assert page.project_box.currentData() == second.id
        # Simulate the selected project no longer being listed. UI V2 moved
        # the project list into the shared state a page holds.
        page._state._services = _ServicesView(services, [first])
        page.refresh_projects()
        assert _combo_ids(page) == [first.id]
        assert page.project_box.currentData() == first.id
    finally:
        page.close()


def test_refresh_with_read_failure_does_not_raise(app, fake_services):
    services, _ai = fake_services
    page = UnderstandingPage(services)

    class _Broken:
        def list_projects(self):
            raise RuntimeError("database is locked")

    try:
        page._state._services = _Broken()
        page.refresh_projects()
        assert page.project_box.count() == 0
        assert "读取项目列表失败" in page.hint.text()
    finally:
        page.close()


def test_navigation_refresh_failure_does_not_break_switching(
        app, fake_services):
    services, _ai = fake_services
    window = MainWindow(services)
    try:
        page = window.pages[1]

        def broken():
            raise RuntimeError("boom")

        page.refresh_projects = broken
        window.nav.setCurrentRow(4)
        window.nav.setCurrentRow(1)
        assert window.work_area.currentWidget() is page
    finally:
        window.close()
        app.processEvents()


def _project(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


class _ServicesView:
    """AppServices stand-in whose project list is fixed."""

    def __init__(self, services, projects):
        self._projects = list(projects)

    def list_projects(self):
        return list(self._projects)


# ----------------------------------------------------------------------
# Projects page
# ----------------------------------------------------------------------
def test_projects_page_lists_registered_projects(app, fake_services,
                                                 project_dir):
    services, _ai = fake_services
    record = services.add_project(str(project_dir))
    page = ProjectsPage(services)
    try:
        rows = _cells(page.table)
        assert rows and rows[0][0] == str(record.id)
        assert rows[0][1] == record.name
        page.table.selectRow(0)
        app.processEvents()
        assert str(record.id) in page.hint.text()
    finally:
        page.close()


def test_projects_page_scan_shows_result_and_records(app, fake_services,
                                                     project_dir):
    services, _ai = fake_services
    record = services.add_project(str(project_dir))
    services.scan_project(record.id)
    page = ProjectsPage(services)
    try:
        page.table.selectRow(0)
        page._show_scans(record.id)
        runs = services.list_scan_runs(record.id)
        assert runs
        rows = _cells(page.scan_table)
        assert rows[0][0] == str(runs[0].id)
        assert rows[0][1] == runs[0].status
    finally:
        page.close()


def test_projects_page_scan_end_to_end(app, fake_services, project_dir):
    """The real Service call on a background thread fills the scan table."""
    services, _ai = fake_services
    (project_dir / "main.py").write_text("print('hello')\n", encoding="utf-8")
    services.add_project(str(project_dir))
    page = ProjectsPage(services)
    try:
        page.refresh(report=False)
        page.table.selectRow(0)
        page._scan_clicked()
        assert _pump(app, lambda: page.scan_table.rowCount() > 0)
        rows = _cells(page.scan_table)
        assert rows[0][1] == "completed"
        assert "扫描完成" in page.hint.text()
        assert page.btn_scan.isEnabled()
    finally:
        page.close()


def test_projects_page_background_failure_is_reported_not_raised(
        app, fake_services, project_dir, monkeypatch):
    services, _ai = fake_services
    services.add_project(str(project_dir))
    page = ProjectsPage(services)
    dialogs = _silence_dialogs(monkeypatch)

    def broken(project_id):
        raise UnderstandingProviderError("down", code="timeout")

    monkeypatch.setattr(services, "scan_project", broken)
    try:
        page.refresh(report=False)
        page.table.selectRow(0)
        page._scan_clicked()
        assert _pump(app, lambda: dialogs)
        assert "timeout" in dialogs[0][1]
        assert page.btn_scan.isEnabled() is True
        assert page._task is None
    finally:
        page.close()


def test_projects_page_detail_tables_show_stored_data(app, fake_services,
                                                      project_dir):
    services, _ai = fake_services
    record = services.add_project(str(project_dir))
    services.context_service.save_profile(
        record.id,
        detected_stack=TechStack.serialise([TechStack(
            kind="python", name="Python", evidence=["pyproject.toml"],
            confidence=1.0, language="Python")]))
    page = ProjectsPage(services)
    try:
        page.table.selectRow(0)
        app.processEvents()
        assert _cells(page.stack_table)[0][0] == "python"
        assert set(_kv(page.git_table).values()) == {view.EMPTY}
    finally:
        page.close()


# ----------------------------------------------------------------------
# Context page
# ----------------------------------------------------------------------
def test_context_page_shows_summary_warnings_and_json(app, fake_services):
    services, _ai = fake_services
    services.reader = _FakeReader(_FakeRead())
    page = ContextPage(services)
    try:
        page.project_box.addItem("1 · demo", 1)
        page._load_clicked()
        pairs = _kv(page.status_table)
        assert pairs["完整度"] == "partial"
        assert pairs["缺失来源"] == "git"
        assert '"project_id": 1' in page.json_view.toPlainText()
        assert "警告" in page.hint.text()
    finally:
        page.close()


def test_context_page_without_projects_does_not_raise(app, fake_services):
    services, _ai = fake_services
    page = ContextPage(services)
    try:
        assert page.project_box.count() == 0
        page._load_clicked()
        assert "没有可加载的项目" in page.hint.text()
    finally:
        page.close()


# ----------------------------------------------------------------------
# Understanding page
# ----------------------------------------------------------------------
def _seed_project(services, project_dir):
    return services.add_project(str(project_dir))


def test_understanding_page_renders_result(app, fake_services, project_dir):
    services, _ai = fake_services
    record = _seed_project(services, project_dir)
    calls = []

    def understand(project_id, *, model=None):
        calls.append((project_id, model))
        return _result(project_id)

    services.understand = understand
    page = UnderstandingPage(services)
    try:
        assert page.project_box.count() == 1
        assert page.model_box.currentData() is None
        page._run_clicked()
        assert _pump(app, lambda: page.btn_run.isEnabled() and calls)
        assert calls == [(record.id, None)]
        assert page.overview.toPlainText() == "A small demo service."
        assert _cells(page.section_tables["technical_stack_analysis"]) == [
            ["Uses FastAPI.", "已检测", "pyproject.toml"]]
        assert _cells(page.section_tables["core_modules"])[0][:3] == [
            "app", "entry", "AI 推断"]
        summary = _kv(page.info_table)
        assert summary["项目"] == "demo"
        model = _kv(page.model_table)
        assert model["模型"] == "deepseek-flash"
        assert model["输入 tokens"] == "900"
    finally:
        page.close()


def test_understanding_page_reports_error_code(app, fake_services,
                                               project_dir, monkeypatch):
    services, _ai = fake_services
    _seed_project(services, project_dir)
    dialogs = _silence_dialogs(monkeypatch)

    def fail(project_id, *, model=None):
        raise UnderstandingProviderError("nope", code="unauthorized")

    services.understand = fail
    page = UnderstandingPage(services)
    try:
        page._run_clicked()
        assert _pump(app, lambda: dialogs)
        assert "unauthorized" in dialogs[0][1]
        assert page.btn_run.isEnabled() is True
    finally:
        page.close()


def test_understanding_page_without_projects_does_not_call(app,
                                                           fake_services):
    services, _ai = fake_services
    calls = []
    services.understand = lambda *args, **kwargs: calls.append(1)
    page = UnderstandingPage(services)
    try:
        page._run_clicked()
        assert calls == []
        assert "没有可理解的项目" in page.hint.text()
    finally:
        page.close()


# ----------------------------------------------------------------------
# Models page
# ----------------------------------------------------------------------
def test_models_page_shows_status_models_and_hides_the_key(app, fake_services):
    services, _ai = fake_services
    services._environ = _Env({"FAKE_PROVIDER_API_KEY": "sk-never-shown"})
    page = ModelsPage(services)
    try:
        assert "deepseek" in page.default_label.text()
        assert "sk-never-shown" not in page.key_label.text()
        assert "已配置（值不显示）" in page.key_label.text()
        assert _cells(page.provider_table)[0][:3] == [
            "deepseek", "Fake Provider", "available"]
        models = _cells(page.model_table)
        assert models[0][0] == "deepseek-flash"
        assert models[0][-1] == "是"
    finally:
        page.close()


def test_models_page_without_api_key_still_works(app, fake_services):
    services, _ai = fake_services
    page = ModelsPage(services)
    try:
        assert "未配置" in page.key_label.text()
        assert page.provider_table.rowCount() == 1
    finally:
        page.close()


def test_models_page_connectivity_check_renders_rows(app, fake_services):
    services, ai = fake_services
    ai.check_result = {"ok": False, "error": "no_api_key"}
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        rows = _cells(page.connection_table)
        assert rows[0] == ["deepseek 连通性", "失败"]
        assert ["错误码", "no_api_key"] in rows
    finally:
        page.close()


def test_models_page_connectivity_failure_is_reported(app, fake_services,
                                                      monkeypatch):
    services, ai = fake_services
    dialogs = _silence_dialogs(monkeypatch)

    def broken(provider_id):
        raise RuntimeError("socket exploded")

    ai.check_provider = broken
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert _pump(app, lambda: dialogs)
        assert dialogs
        assert page.btn_check.isEnabled() is True
    finally:
        page.close()


# ----------------------------------------------------------------------
# Models page: saving an API key in the app (P1.3)
# ----------------------------------------------------------------------
def _key_services(session_factory, tmp_path, environ=None):
    """Real AppServices + real manager, only the store's file is isolated."""
    from types import SimpleNamespace

    from app.ai.provider_manager import (
        ProviderManager, ProviderRegistration,
    )
    from tests.test_credential_store import _Provider

    store = ProviderCredentialStore.under(tmp_path)
    manager = ProviderManager(
        settings=SimpleNamespace(deepseek_base_url="https://api.deepseek.com",
                                 default_model="deepseek-flash"),
        environ=dict(environ or {}))
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=_Provider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))

    class _AI:
        def __init__(self):
            self.manager = manager

        def provider_state(self, provider_id):
            return manager.get_state(provider_id)

        def available_models(self):
            return manager.list_models("deepseek")

        def check_provider(self, provider_id):
            return {"ok": False, "error": "no_api_key"}

    return AppServices(
        session_factory=session_factory,
        settings=SimpleNamespace(default_model="deepseek-flash"),
        ai_service=_AI(), environ=dict(environ or {}),
        credential_store=store), manager, store


def test_models_page_saves_a_key_and_the_page_reports_it_saved(
        app, session_factory, tmp_path):
    services, manager, store = _key_services(session_factory, tmp_path)
    page = ModelsPage(services)
    try:
        assert "未配置" in page.key_label.text()
        assert page.btn_save_key.isEnabled() is True
        assert page.btn_clear_key.isEnabled() is False
        assert "尚未配置" in page.key_hint.text()
        page.key_edit.setText("sk-ui-test-0123456789")
        page._save_key_clicked()
        assert store.has_key("deepseek") is True
        assert page.key_edit.text() == ""           # value not kept
        assert "已配置（值不显示）" in page.key_label.text()
        assert page.btn_clear_key.isEnabled() is True
        assert "本应用保存的 Key" in page.key_hint.text()
        assert "已保存" in page.hint.text()
        # Hot reload happened through the real manager.
        assert manager.has_instance("deepseek") is False
        assert manager.get_instance("deepseek").api_key \
            == "sk-ui-test-0123456789"
    finally:
        page.close()


def test_models_page_save_rejects_a_bad_key_without_storing_it(
        app, session_factory, tmp_path):
    services, _manager, store = _key_services(session_factory, tmp_path)
    page = ModelsPage(services)
    try:
        page.key_edit.setText("sk has a space")
        page._save_key_clicked()
        assert store.stored_keys() == {}
        assert "失败" in page.hint.text()
        assert "key_has_whitespace" in page.hint.text()
        assert "sk has a space" not in page.hint.text()
        assert page.key_edit.text() == ""
    finally:
        page.close()


def test_models_page_password_field_does_not_echo(
        app, session_factory, tmp_path):
    from PySide6.QtWidgets import QLineEdit

    services, _manager, _store = _key_services(session_factory, tmp_path)
    page = ModelsPage(services)
    try:
        assert page.key_edit.echoMode() == QLineEdit.Password
    finally:
        page.close()


@pytest.mark.parametrize("blank", ["", " ", "    ", "\t", "\n", " \t \n\t "],
                         ids=["empty", "one-space", "spaces", "tab",
                              "newline", "mixed"])
def test_models_page_treats_a_blank_environment_as_not_configured(
        app, session_factory, tmp_path, blank):
    services, manager, _store = _key_services(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": blank})
    page = ModelsPage(services)
    try:
        assert "未配置" in page.key_label.text()
        assert "尚未配置" in page.key_hint.text()
        assert page.btn_clear_key.isEnabled() is False
        assert manager.get_state("deepseek").value == "not_configured"
    finally:
        page.close()


@pytest.mark.parametrize("blank", ["", " ", "    ", "\t", "\n", " \t \n\t "],
                         ids=["empty", "one-space", "spaces", "tab",
                              "newline", "mixed"])
def test_models_page_uses_the_saved_key_behind_a_blank_environment(
        app, session_factory, tmp_path, blank):
    services, manager, store = _key_services(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": blank})
    store.save("deepseek", "sk-ui-blank-0123456789")
    page = ModelsPage(services)
    try:
        assert "已配置（值不显示）" in page.key_label.text()
        assert "本应用保存的 Key" in page.key_hint.text()
        assert "环境变量" not in page.key_hint.text()
        assert page.btn_clear_key.isEnabled() is True
        assert services.api_key_source("deepseek") == "saved"
        assert manager.get_instance("deepseek").api_key \
            == "sk-ui-blank-0123456789"
    finally:
        page.close()


@pytest.mark.parametrize("blank", ["", " ", "\t", " \t \n"])
def test_a_check_behind_a_blank_environment_names_the_saved_key(
        app, session_factory, tmp_path, blank):
    services, manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": True, "transport": "http"}],
        environ={"DEEPSEEK_API_KEY": blank})
    store.save("deepseek", "sk-ui-blank-0123456789")
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert _table_rows(page)["本次使用的 Key 来源"] == "本应用已保存"
        assert services.api_key_source("deepseek") == "saved"
        assert manager.get_instance("deepseek").api_key \
            == "sk-ui-blank-0123456789"
        assert "sk-ui-blank" not in page.hint.text()
    finally:
        page.close()


def test_models_page_shows_environment_key_has_priority(
        app, session_factory, tmp_path):
    services, _manager, _store = _key_services(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": "sk-env-0123456789"})
    page = ModelsPage(services)
    try:
        assert "已配置（值不显示）" in page.key_label.text()
        assert "环境变量" in page.key_hint.text()
        assert "sk-env-0123456789" not in page.key_hint.text()
        assert page.btn_clear_key.isEnabled() is False
    finally:
        page.close()


def test_models_page_clear_saved_key(app, session_factory, tmp_path,
                                     monkeypatch):
    asked = []
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: (
            asked.append(args), QMessageBox.Yes)[1]))
    services, _manager, store = _key_services(session_factory, tmp_path)
    store.save("deepseek", "sk-ui-test-0123456789")
    page = ModelsPage(services)
    try:
        assert page.btn_clear_key.isEnabled() is True
        page._clear_key_clicked()
        assert asked                          # asked for confirmation
        assert store.has_key("deepseek") is False
        assert "未配置" in page.key_label.text()
        assert "已清除" in page.hint.text()
        assert page.btn_clear_key.isEnabled() is False
    finally:
        page.close()


def test_models_page_clear_declined_keeps_the_key(
        app, session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *args, **kwargs: QMessageBox.No))
    services, _manager, store = _key_services(session_factory, tmp_path)
    store.save("deepseek", "sk-ui-test-0123456789")
    page = ModelsPage(services)
    try:
        page._clear_key_clicked()
        assert store.has_key("deepseek") is True
        assert page.btn_clear_key.isEnabled() is True
    finally:
        page.close()


def test_models_page_saving_switch_off_disables_the_controls(
        app, session_factory, tmp_path):
    services, _manager, _store = _key_services(
        session_factory, tmp_path, {"AI_SAVE_API_KEY": "0"})
    page = ModelsPage(services)
    try:
        assert page.key_edit.isEnabled() is False
        assert page.btn_save_key.isEnabled() is False
        assert page.btn_clear_key.isEnabled() is False
        assert "AI_SAVE_API_KEY" in page.key_hint.text()
    finally:
        page.close()



# ----------------------------------------------------------------------
# Models page: connectivity check and the key source (P1.3-B)
# ----------------------------------------------------------------------
class _ProbeAI:
    """A real-manager stand-in whose probe answers from a scripted list.

    The manager itself is the one ``_key_services`` built, so the source
    question is answered by real resolution (env > saved > none).
    """

    def __init__(self, manager, answers):
        self.manager = manager
        self.answers = list(answers)
        self.asked = []

    def provider_state(self, provider_id):
        return self.manager.get_state(provider_id)

    def available_models(self):
        return self.manager.list_models("deepseek")

    def check_provider(self, provider_id):
        self.asked.append(provider_id)
        answer = self.answers.pop(0) if self.answers else {"ok": True}
        if isinstance(answer, BaseException):
            # What the real manager does first: it needs an instance.
            self.manager.get_instance(provider_id)
            raise answer
        return self.manager._stamp_key_source(provider_id, dict(answer))


def _probe_services(session_factory, tmp_path, answers, environ=None):
    from app.core.exceptions import ProviderError

    services, manager, store = _key_services(session_factory, tmp_path,
                                             environ)
    services.ai_service = _ProbeAI(manager, answers)
    return services, manager, store, ProviderError


def _table_rows(page):
    return {row[0]: row[1] for row in _cells(page.connection_table)}


def test_a_check_names_the_saved_key_source(app, session_factory, tmp_path):
    services, _manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": True, "transport": "http",
                                     "models": ["deepseek-chat"]}])
    store.save("deepseek", "sk-ui-check-0123456789")
    page = ModelsPage(services)
    try:
        assert "本应用保存的 Key" in page.key_hint.text()
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert _table_rows(page)["本次使用的 Key 来源"] == "本应用已保存"
        assert "连通性检查完成" in page.hint.text()
        assert "本应用已保存" in page.hint.text()
        assert "sk-ui-check" not in page.hint.text()
        assert "sk-ui-check" not in page.key_hint.text()
    finally:
        page.close()


def test_a_check_names_the_environment_source_and_it_wins(
        app, session_factory, tmp_path):
    services, manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": False, "error": "unauthorized",
                                     "transport": "http"}],
        environ={"DEEPSEEK_API_KEY": "sk-env-check-0123456789"})
    store.save("deepseek", "sk-ui-check-0123456789")
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        rows = _table_rows(page)
        assert rows["本次使用的 Key 来源"] == "环境变量（优先级最高）"
        assert rows["错误码"] == "unauthorized"
        # The source the row names is the one the manager would resolve.
        assert services.api_key_source("deepseek") == "env"
        assert manager.get_instance("deepseek").api_key \
            == "sk-env-check-0123456789"
        assert "sk-env-check" not in page.hint.text()
    finally:
        page.close()


def test_a_provider_that_cannot_be_built_is_reported_as_a_failed_row(
        app, session_factory, tmp_path):
    from app.core.exceptions import ProviderError

    services, _manager, _store, _err = _probe_services(
        session_factory, tmp_path, [ProviderError("provider is not usable")])
    page = ModelsPage(services)
    try:
        assert "未配置" in page.key_label.text()
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        rows = _table_rows(page)
        assert rows["deepseek 连通性"] == "失败"
        assert rows["错误码"] == "not_configured"
        assert rows["本次使用的 Key 来源"] == "未配置"
        assert "未使用 API Key" in page.hint.text()
        assert "is not usable" not in page.hint.text()
    finally:
        page.close()


def test_a_failed_check_never_touches_the_saved_key(
        app, session_factory, tmp_path):
    services, manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": False, "error": "server_error",
                                     "transport": "http"}])
    store.save("deepseek", "sk-ui-check-0123456789")
    path = store.path
    before = path.read_bytes()
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert store.has_key("deepseek") is True
        assert path.read_bytes() == before
        assert services.api_key_source("deepseek") == "saved"
        assert "已配置（值不显示）" in page.key_label.text()
        assert page.btn_clear_key.isEnabled() is True
        # The same saved key is what the next use resolves again.
        assert manager.get_instance("deepseek").api_key \
            == "sk-ui-check-0123456789"
    finally:
        page.close()


def test_the_key_controls_are_frozen_while_a_check_runs(
        app, session_factory, tmp_path):
    import threading

    release = threading.Event()
    services, _manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": True}])
    store.save("deepseek", "sk-ui-check-0123456789")
    original = services.ai_service.check_provider

    def slow(provider_id):
        release.wait(20.0)
        return original(provider_id)

    services.ai_service.check_provider = slow
    page = ModelsPage(services)
    try:
        page._check_clicked()
        assert page.btn_check.isEnabled() is False
        assert page.btn_refresh.isEnabled() is False
        assert page.provider_combo.isEnabled() is False
        assert page.key_edit.isEnabled() is False
        assert page.btn_save_key.isEnabled() is False
        assert page.btn_clear_key.isEnabled() is False
        # A second click is refused without starting a second probe.
        page._check_clicked()
        assert "正在执行" in page.hint.text()
    finally:
        release.set()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert page.btn_save_key.isEnabled() is True
        assert page.btn_clear_key.isEnabled() is True
        assert len(services.ai_service.asked) == 1
        page.close()


def test_a_save_suggests_the_check_and_names_the_source_that_will_be_used(
        app, session_factory, tmp_path):
    services, _manager, _store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": True}])
    page = ModelsPage(services)
    try:
        page.key_edit.setText("sk-ui-check-0123456789")
        page._save_key_clicked()
        assert "检查连通性" in page.hint.text()
        assert "本应用已保存" in page.hint.text()
        assert "sk-ui-check" not in page.hint.text()

        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert _table_rows(page)["本次使用的 Key 来源"] == "本应用已保存"
    finally:
        page.close()


def test_after_a_save_the_probe_uses_and_reports_the_saved_key(
        app, session_factory, tmp_path):
    """Hot reload and the displayed source agree, end to end."""
    from app.ai.credential_store import effective_api_key

    services, manager, store, _err = _probe_services(
        session_factory, tmp_path, [{"ok": True}])

    def probe(provider_id):
        # Exactly what a real provider is built with.
        manager._seen = effective_api_key(
            provider_id, manager._environ, "DEEPSEEK_API_KEY",
            manager.credential_store,
            allow_saved=manager.allow_saved_credentials)
        return {"ok": True}

    services.ai_service.check_provider = probe
    page = ModelsPage(services)
    try:
        assert services.api_key_source("deepseek") == "none"
        page.key_edit.setText("sk-ui-check-0123456789")
        page._save_key_clicked()
        page._check_clicked()
        assert _pump(app, lambda: page.btn_check.isEnabled()
                     and page.connection_table.rowCount() > 0)
        assert manager._seen == "sk-ui-check-0123456789"
        assert _table_rows(page)["本次使用的 Key 来源"] == "本应用已保存"
        assert page.key_label.text().count("已配置（值不显示）") == 1
        assert store.has_key("deepseek") is True
    finally:
        page.close()
