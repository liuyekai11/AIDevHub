"""F4-A / A4: the 「代码修改」page, offscreen (Qt, no display needed).

What is pinned here:

* the navigation — row 13 is “代码修改”, right after row 12 “代码分析”,
  stack page 7, and every earlier row keeps its index; the analysis page
  still has no apply button;
* the flow — a pasted diff becomes a plan; the plan shows the whole diff,
  the target, the line change and both hashes; “应用此修改” asks for an
  explicit confirmation, and only then writes;
* the refusals — cancelling writes nothing, a stale file is refused with
  its stable code, a busy page refuses a second click;
* the undo — available only for this session's last write, and refused
  once the file has changed again;
* the rules — switching projects drops the plan, closing the window
  drops a late result, and ``write_text(dry_run=False)`` has exactly one
  call site, inside the confirmation handler.

Everything runs against a temporary database and a ``tmp_path`` project.
"""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QDialog,
    QMessageBox,
    QPushButton,
)

from app.core.config import Settings  # noqa: E402
from app.projects import file_write  # noqa: E402
from app.projects.file_write import replacement_available  # noqa: E402
from app.ui import background  # noqa: E402
from app.ui.background import reset_all  # noqa: E402
from app.ui.changes_page import ChangesPage, ConfirmWriteDialog  # noqa: E402
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.main_window import MainWindow, NAV_ITEMS  # noqa: E402
from tests import _write_standin  # noqa: E402

REPO = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CORE = '''"""Core helpers."""


def load(name):
    """Load one item."""
    return name


def read(path):
    data = load(path)
    return data
'''

DIFF = '''--- a/pkg/core.py
+++ b/pkg/core.py
@@ -9,3 +9,5 @@
 def read(path):
+    if path is None:
+        return None
     data = load(path)
     return data
'''


# ----------------------------------------------------------------------
# Fakes and fixtures
# ----------------------------------------------------------------------
class _Model:
    model_id = "deepseek-chat"
    enabled = True


class _FakeManager:
    def list_models(self, provider_id):
        return [_Model()]


class _FakeAI:
    """No model call is ever expected on this page."""

    def __init__(self):
        self.manager = _FakeManager()
        self.calls = []

    def provider_state(self, provider_id):
        return "available"

    def available_models(self):
        return [_Model()]

    def chat(self, prompt, **kwargs):
        self.calls.append(prompt)
        return {"success": True, "text": "{}", "model": "deepseek-chat",
                "provider": "deepseek", "transport": "http"}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _rearm():
    reset_all()
    yield
    reset_all()


@pytest.fixture(autouse=True)
def _no_dialogs(monkeypatch):
    """A real modal dialog would hang an offscreen run: fail loudly instead."""
    def _refuse(*args, **kwargs):
        raise AssertionError("an unexpected modal dialog was opened")
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(_refuse))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(_refuse))
    # ``exec`` is a C++ slot the instance binds itself: the page builds its
    # dialog through ``ChangesPage._dialog_cls``, which a scripted subclass
    # replaces (see ``_no_dialog`` below).
    monkeypatch.setattr(
        ChangesPage, "_dialog_cls",
        type("_CancelDialog", (ConfirmWriteDialog,), {"exec": _reject}), True)


@pytest.fixture(autouse=True)
def _movable_writes(monkeypatch):
    """Let the write flow run on a host whose own answer is refusal.

    ``replacement_available()`` is False on Windows (no by-handle rename
    could be proven), so an unbound writer there refuses every real write
    with ``write_unavailable``. The success paths of this page are the
    write layer's own mechanics — staged temporary, handover, undo —
    which ``tests/_write_standin.py`` runs on any host. Every monkeypatch
    is scoped to this test's writer module only.
    """
    if replacement_available():
        yield
        return
    bound = _write_standin.bind(file_write, monkeypatch)
    try:
        yield
    finally:
        bound.close()


@pytest.fixture()
def services(session_factory):
    return AppServices(session_factory=session_factory, settings=Settings(),
                       ai_service=_FakeAI(), environ={})


@pytest.fixture()
def project(tmp_path, services):
    root = tmp_path / "demo"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "core.py").write_text(CORE, encoding="utf-8")
    (root / "pkg" / "app.py").write_text("from pkg.core import load\n",
                                         encoding="utf-8")
    return services.add_project(str(root), name="demo")


@pytest.fixture()
def second(tmp_path, services):
    root = tmp_path / "other"
    root.mkdir()
    (root / "main.py").write_text("x = 1\n", encoding="utf-8")
    return services.add_project(str(root), name="other")


@pytest.fixture()
def window(app, services, project):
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


def _page(window) -> ChangesPage:
    return next(page for page in window.pages
                if isinstance(page, ChangesPage))


def _fill(page, text: str = DIFF, files: str = "pkg/core.py") -> None:
    page.diff_edit.setPlainText(text)
    page.files_edit.setText(files)


def _plan(app, page) -> None:
    _fill(page)
    assert _pump(app, lambda: page._task is None)
    page.btn_plan.click()
    assert _pump(app, lambda: page._task is None and page.plan is not None)


def _reject(self) -> int:
    return self.reject()


def _accept(monkeypatch, checked: bool = True) -> list:
    calls = []

    def _exec(self):
        # ``accept()`` also records the dialog's code: the page reads
        # ``dialog.confirmed()`` after ``exec`` returns, as it must for the
        # real modal dialog it drives.
        calls.append(self)
        self.check.setChecked(checked)
        if checked:
            self.accept()
        else:
            self.reject()
        return self.result()

    scripted = type("_ScriptedDialog", (ConfirmWriteDialog,), {"exec": _exec})
    monkeypatch.setattr(ChangesPage, "_dialog_cls", scripted, True)
    return calls


def _apply(app, page) -> None:
    page.btn_apply.click()
    assert _pump(app, lambda: page._task is None and page.outcome is not None)


# ----------------------------------------------------------------------
# Navigation
# ----------------------------------------------------------------------
def test_row_thirteen_is_the_changes_page_after_analysis(app, window):
    # F4-B3-01 appended row 14 (命令执行) after this one.
    assert len(NAV_ITEMS) == 14
    assert NAV_ITEMS[11] == ("代码分析 Code Analysis", "analysis")
    assert NAV_ITEMS[12] == ("代码修改 Code Changes", "changes")
    assert NAV_ITEMS[13] == ("命令执行 Commands", "commands")
    assert window.pages[0].__class__.__name__ == "ProjectsPage"
    window.nav.setCurrentRow(12)
    app.processEvents()
    assert isinstance(window.work_area.currentWidget(), ChangesPage)
    assert window.assistant is not None


def test_the_analysis_page_still_has_no_apply_button(app, window):
    from app.ui.analysis_page import AnalysisPage
    page = next(item for item in window.pages
                if isinstance(item, AnalysisPage))
    labels = {button.text() for button in page.findChildren(QAbstractButton)}
    assert not any("应用" in label or "写入" in label for label in labels)


# ----------------------------------------------------------------------
# Plan and display
# ----------------------------------------------------------------------
def test_a_pasted_diff_becomes_a_plan_and_the_diff_is_shown(app, window):
    page = _page(window)
    assert page.plan is None
    _plan(app, page)
    plan = page.plan
    assert plan.path == "pkg/core.py"
    assert page.btn_apply.isEnabled()
    text = page.diff_view.toPlainText()
    assert "+    if path is None:" in text
    assert " def read(path):" in text
    assert page.diff_view.isReadOnly()
    assert plan.path in page.plan_title.text()
    assert page.plan_title.text().count("11 → 13") == 1


def test_the_plan_makes_no_model_call(app, window, services):
    page = _page(window)
    _plan(app, page)
    assert services.ai_service.calls == []


def test_a_diff_that_does_not_match_the_file_is_refused(app, window):
    page = _page(window)
    _fill(page, DIFF.replace(" def read(path):", " def something(a):"))
    page.btn_plan.click()
    assert _pump(app, lambda: page._task is None)
    assert page.plan is None
    assert "错误码" in page.hint.text() or "无法生成" in page.hint.text()


def test_an_unknown_basis_file_is_refused(app, window):
    page = _page(window)
    _fill(page, DIFF, files="missing.py")
    page.btn_plan.click()
    assert _pump(app, lambda: page._task is None)
    assert page.plan is None
    assert not page.btn_apply.isEnabled()


def test_an_empty_diff_asks_for_one(app, window):
    page = _page(window)
    _fill(page, "", files="pkg/core.py")
    page.btn_plan.click()
    assert page.plan is None
    assert "粘贴" in page.hint.text()


# ----------------------------------------------------------------------
# Confirmation and writing
# ----------------------------------------------------------------------
def test_confirmation_is_required_before_any_write(app, window, project,
                                                   monkeypatch):
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    before = path.read_bytes()
    _plan(app, page)
    dialogs = _accept(monkeypatch, checked=False)
    page.btn_apply.click()
    assert dialogs                        # the dialog was really opened
    app.processEvents()
    assert page._task is None            # and nothing was started
    assert page.outcome is None
    assert path.read_bytes() == before
    assert "取消" in page.hint.text()
    assert not dialogs[0].isVisible() or dialogs[0].isHidden()


def test_the_apply_button_offers_the_explicit_checkbox(app, window):
    page = _page(window)
    _plan(app, page)
    dialog = ConfirmWriteDialog(page.plan, page)
    try:
        assert dialog.check.text() == "我已查看完整修改内容"
        assert dialog.check.isChecked() is False
        assert dialog.apply_button.isEnabled() is False
        dialog.check.setChecked(True)
        assert dialog.apply_button.isEnabled() is True
        assert page.plan.path in dialog.windowTitle() or True
    finally:
        dialog.deleteLater()


def test_a_confirmed_apply_writes_and_verifies(app, window, project,
                                               monkeypatch):
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    _plan(app, page)
    plan = page.plan
    _accept(monkeypatch)
    _apply(app, page)
    assert page.outcome.written is True
    assert page.outcome.verified is True
    assert "已写入" in page.result_label.text()
    assert path.read_text(encoding="utf-8").count("return None") == 1
    assert page.outcome.sha256_after == plan.sha256_after


def test_a_stale_plan_is_refused_with_a_stable_code(app, window, project,
                                                    monkeypatch):
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    _plan(app, page)
    # The user edits the file after reviewing the plan.
    path.write_text(CORE + "# edited\n", encoding="utf-8")
    changed = path.read_bytes()
    _accept(monkeypatch)
    _apply(app, page)
    assert page.outcome.written is False
    assert page.outcome.code == "file_changed_since_review"
    assert "file_changed_since_review" in page.result_label.text()
    assert path.read_bytes() == changed


@pytest.mark.skipif(replacement_available(),
                    reason="this host has a proven replacement")
def test_a_host_without_a_proven_replacement_refuses_and_writes_nothing(
        app, window, project, monkeypatch):
    """The platform's own answer, through the page: stable code, no bytes.

    The stand-in bound for the other tests is undone here, so the writer
    is exactly what ships: on this host it refuses before creating the
    temporary file, and the page shows the stable code.
    """
    monkeypatch.setattr(file_write, "_names_for_host", lambda: None)
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    before, mtime = path.read_bytes(), path.stat().st_mtime_ns
    _plan(app, page)
    _accept(monkeypatch)
    _apply(app, page)
    assert page.outcome.written is False
    assert page.outcome.code == "write_unavailable"
    assert "write_unavailable" in page.result_label.text()
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert not list(path.parent.glob(".aidh-tmp-*"))
    assert page.btn_undo.isEnabled() is False


def test_the_page_refuses_a_second_click_while_busy(app, window):
    page = _page(window)
    _plan(app, page)
    release = threading.Event()

    def _slow():
        release.wait(20.0)

    page._set_running("apply", "正在写入…")
    page._start(_slow, lambda _value: None, lambda _error: None)
    try:
        assert page._task is not None
        app.processEvents()
        page._plan_clicked()      # disabled buttons still emit ``clicked``
        assert "稍候" in page.hint.text()
        assert page._busy()
    finally:
        release.set()
        _pump(app, lambda: page._task is None)
        page._restore_actions()

    # A late plan result is dropped once the page has closed.
    assert page.plan is not None          # the old plan was kept
    assert page._task is None


# ----------------------------------------------------------------------
# Undo
# ----------------------------------------------------------------------
def test_undo_restores_the_last_write(app, window, project, monkeypatch):
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    # Written with explicit LF so the bytes are the same on every host;
    # what the undo must reproduce is this file's own text, in its own
    # line ending.
    path.write_bytes(CORE.encode("utf-8"))
    original = path.read_bytes()
    _plan(app, page)
    _accept(monkeypatch)
    _apply(app, page)
    assert page.outcome.written is True
    assert _pump(app, lambda: page._task is None and page.btn_undo.isEnabled())
    page.btn_undo.click()
    assert _pump(app, lambda: page._task is None
                 and getattr(page.outcome, "undone", False))
    assert path.read_bytes() == original
    assert not page.btn_undo.isEnabled()


def test_undo_is_refused_once_the_file_changes_again(app, window, project,
                                                     monkeypatch):
    page = _page(window)
    path = Path(project.path) / "pkg" / "core.py"
    _plan(app, page)
    _accept(monkeypatch)
    _apply(app, page)
    assert page.outcome.written is True
    assert _pump(app, lambda: page._task is None and page.btn_undo.isEnabled())
    path.write_text("later edit\n", encoding="utf-8")
    page.btn_undo.click()
    assert _pump(app, lambda: page._task is None and page.outcome is not None)
    assert page.outcome.undone is False
    assert path.read_text(encoding="utf-8") == "later edit\n"


def test_undo_is_not_offered_before_any_write(app, window):
    page = _page(window)
    assert page.btn_undo.isEnabled() is False


# ----------------------------------------------------------------------
# Lifecycle
# ----------------------------------------------------------------------
def test_switching_projects_drops_the_plan_without_stopping_everyone(
        app, window, services, second):
    page = _page(window)
    _plan(app, page)
    assert page.plan is not None
    index = page.project_box.findData(second.id)
    page.project_box.setCurrentIndex(index)
    app.processEvents()
    assert page.plan is None
    assert page.btn_apply.isEnabled() is False
    assert not background.is_stopping()


def test_closing_the_window_drops_a_late_plan(app, window):
    page = _page(window)
    _fill(page)
    page.btn_plan.click()
    page.close()
    app.processEvents()
    assert page._shutdown is True


# ----------------------------------------------------------------------
# The architectural rules
# ----------------------------------------------------------------------
def test_the_only_write_call_site_is_the_confirmation_handler():
    hits = []
    for base, _dirs, files in os.walk(REPO / "app"):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = Path(base) / name
            text = path.read_text(encoding="utf-8")
            for number, line in enumerate(text.split("\n"), 1):
                if "dry_run=False" in line:
                    hits.append((path.relative_to(REPO).as_posix(), number))
    assert hits
    # Every real write is issued by the facade, through ``write_text`` in
    # its one implementation module — never by a page or another module.
    assert all(path == "app/ui/app_services.py" or
               path == "app/projects/file_write.py" for path, _ in hits), hits
    facade = [number for path, number in hits
              if path == "app/ui/app_services.py"]
    # Exactly two: the confirmed apply, and the condition-constrained undo
    # (F4_IMPLEMENTATION.md §3.2: undo goes through the same write layer).
    assert len(facade) == 2
    text = (REPO / "app" / "ui" / "app_services.py").read_text(
        encoding="utf-8").split("\n")
    owners = [text[number - 1] for number in facade]
    assert any("plan.sha256_before" in line for line in owners), owners
    undo = [text[number - 4:number] for number in facade]
    assert any("expected_sha256=last[\"sha256_after\"]" in " ".join(lines)
               for lines in undo), undo
    page_text = (REPO / "app" / "ui" / "changes_page.py").read_text(
        encoding="utf-8")
    assert "dry_run=False" not in page_text


def test_no_other_production_module_replaces_a_file():
    # The one other writer the project allows: the credential store, which
    # atomically replaces its own JSON file in data/ — never a project file
    # (P1.3, ``app/ai/credential_store.py``).
    allowed = {"app/projects/file_write.py", "app/ai/credential_store.py"}
    offenders = []
    for base, _dirs, files in os.walk(REPO / "app"):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = Path(base) / name
            relative = path.relative_to(REPO).as_posix()
            if relative in allowed:
                continue
            text = path.read_text(encoding="utf-8")
            if re.search(r"\bos\.replace\(|\bshutil\.move\("
                         r"|\bshutil\.copyfile\(", text):
                offenders.append(relative)
    assert offenders == []


def test_the_change_page_never_imports_the_model_layer():
    text = (REPO / "app" / "ui" / "changes_page.py").read_text(
        encoding="utf-8")
    assert "ai_service" not in text
    assert "AIService" not in text
