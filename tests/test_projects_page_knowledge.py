"""Task E: the Projects page's 项目资料 / 项目知识 tabs (Qt, offscreen).

Drives the real widgets against the real (temporary) database and the real
:class:`ProjectContextReader`, so each test is a GUI-level round trip:
click → Service → database → table. Nothing here bypasses the page.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.projects_page import ProjectsPage  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def page(app, session_factory):
    services = AppServices(session_factory=session_factory,
                           settings=Settings(), environ={})
    widget = ProjectsPage(services)
    widget.services = services
    try:
        yield widget
    finally:
        widget.close()


@pytest.fixture()
def two_projects(page, tmp_path):
    services = page.services
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text("x = 1\n",
                                                 encoding="utf-8")
    a = services.add_project(str(tmp_path / "alpha"), name="Alpha")
    b = services.add_project(str(tmp_path / "beta"), name="Beta")
    page.refresh(report=False)
    return a, b


@pytest.fixture()
def accept_dialogs(monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.Yes))
    warnings = []
    monkeypatch.setattr(
        QMessageBox, "warning",
        staticmethod(lambda *args, **kwargs: warnings.append(args[1:])))
    return warnings


def _select(page, project_id: int) -> None:
    for row in range(page.table.rowCount()):
        if page.table.item(row, 0).text() == str(project_id):
            page.table.selectRow(row)
            QApplication.processEvents()
            return
    raise AssertionError(f"project {project_id} not listed")


def _titles(page):
    return [page.knowledge_table.item(row, 2).text()
            for row in range(page.knowledge_table.rowCount())]


def _fill(page, kind: str, title: str, content: str) -> None:
    page.knowledge_type.setCurrentText(kind)
    page.knowledge_title.setText(title)
    page.knowledge_content.setPlainText(content)


# ----------------------------------------------------------------------
# Knowledge round trip
# ----------------------------------------------------------------------
def test_knowledge_add_edit_delete_round_trip(page, two_projects,
                                              accept_dialogs):
    a, _ = two_projects
    _select(page, a.id)

    # Add
    page._knowledge_new_clicked()
    _fill(page, "architecture", "Layers", "UI -> service -> db")
    page._knowledge_save_clicked()
    assert _titles(page) == ["Layers"]
    stored = page.services.list_knowledge(a.id)
    assert len(stored) == 1
    entry_id = stored[0].id
    assert stored[0].knowledge_type == "architecture"
    assert stored[0].content == "UI -> service -> db"
    assert page.knowledge_id.text() == str(entry_id)

    # Edit (the saved row is selected, so the editor is in edit mode)
    page.knowledge_title.setText("Layers v2")
    page.knowledge_content.setPlainText("UI -> service -> repository -> db")
    page._knowledge_save_clicked()
    assert _titles(page) == ["Layers v2"]
    edited = page.services.list_knowledge(a.id)
    assert len(edited) == 1 and edited[0].id == entry_id
    assert edited[0].content == "UI -> service -> repository -> db"

    # Delete
    page.knowledge_table.selectRow(0)
    QApplication.processEvents()
    page._knowledge_delete_clicked()
    assert _titles(page) == []
    assert page.services.list_knowledge(a.id) == []


def test_knowledge_add_with_a_free_typed_type(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "team-rule", "Rule", "no tabs")
    page._knowledge_save_clicked()
    stored = page.services.list_knowledge(a.id)
    assert stored[0].knowledge_type == "team-rule"


def test_knowledge_isolation_when_switching_projects(page, two_projects):
    a, b = two_projects
    for project, title in ((a, "Only A"), (b, "Only B")):
        _select(page, project.id)
        page._knowledge_new_clicked()
        _fill(page, "note", title, "x")
        page._knowledge_save_clicked()

    _select(page, a.id)
    assert _titles(page) == ["Only A"]
    _select(page, b.id)
    assert _titles(page) == ["Only B"]


def test_reload_discards_unsaved_edits(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "note", "Kept", "original")
    page._knowledge_save_clicked()

    page.knowledge_title.setText("not saved")
    page.knowledge_content.setPlainText("not saved")
    page.btn_knowledge_reload.click()
    QApplication.processEvents()
    assert _titles(page) == ["Kept"]
    assert page.services.list_knowledge(a.id)[0].content == "original"
    assert page.knowledge_title.text() == ""
    assert page.knowledge_id.text() == "—"


def test_blank_title_is_refused_without_writing(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "note", "   ", "content")
    page._knowledge_save_clicked()
    assert page.services.list_knowledge(a.id) == []
    assert "不能为空" in page.knowledge_hint.text()


def test_duplicate_type_and_title_is_refused(page, two_projects,
                                             accept_dialogs):
    """P1.4-A: one entry per (project, type, title) is enforced at save."""
    a, _ = two_projects
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "note", "Domain", "first")
    page._knowledge_save_clicked()
    assert [entry.title for entry in page.services.list_knowledge(a.id)] == [
        "Domain"]

    page._knowledge_new_clicked()
    _fill(page, "note", "Domain", "second")
    page._knowledge_save_clicked()
    entries = page.services.list_knowledge(a.id)
    assert [entry.title for entry in entries] == ["Domain"]
    assert entries[0].content == "first"
    assert accept_dialogs, "a warning dialog was expected"


def test_duplicate_title_with_a_different_type_is_allowed(page, two_projects,
                                                          accept_dialogs):
    a, _ = two_projects
    _select(page, a.id)
    for kind in ("note", "module"):
        page._knowledge_new_clicked()
        _fill(page, kind, "Domain", kind)
        page._knowledge_save_clicked()
    assert [entry.title for entry in page.services.list_knowledge(a.id)] == [
        "Domain", "Domain"]


def test_delete_cancelled_keeps_the_entry(page, two_projects, monkeypatch):
    a, _ = two_projects
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.No))
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "note", "Stay", "x")
    page._knowledge_save_clicked()
    page.knowledge_table.selectRow(0)
    QApplication.processEvents()
    page._knowledge_delete_clicked()
    assert _titles(page) == ["Stay"]


def test_knowledge_reaches_the_reader_after_saving(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    page._knowledge_new_clicked()
    _fill(page, "business", "Domain", "orders roll up to projects")
    page._knowledge_save_clicked()
    read = page.services.read_context(a.id)
    assert [entry.title for entry in read.context.knowledge] == ["Domain"]
    assert "orders roll up to projects" in read.context.to_json()


def test_save_failure_is_reported_not_raised(page, two_projects,
                                             accept_dialogs, monkeypatch):
    a, _ = two_projects
    _select(page, a.id)

    def broken(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(page.services, "add_knowledge", broken)
    page._knowledge_new_clicked()
    _fill(page, "note", "T", "c")
    page._knowledge_save_clicked()
    assert accept_dialogs, "a warning dialog was expected"
    assert _titles(page) == []


# ----------------------------------------------------------------------
# Profile tab
# ----------------------------------------------------------------------
def test_profile_tab_shows_scan_owned_columns_read_only(page, two_projects):
    a, _ = two_projects
    page.services.scan_project(a.id)
    _select(page, a.id)
    page.detail.setCurrentWidget(page.profile_table.parent())
    page._show_profile(a.id)

    values = {page.profile_table.item(row, 0).text():
              page.profile_table.item(row, 1).text()
              for row in range(page.profile_table.rowCount())}
    assert values["扫描概要来源"] == "扫描项目"
    assert values["技术栈来源"] == "检测技术栈"
    assert values["扫描文件数"] != "—"
    assert page.profile_json.isReadOnly() is True
    assert '"structure_summary"' in page.profile_json.toPlainText()
    assert "项目资料已加载" in page.profile_hint.text()


def test_profile_tab_without_profile_says_so(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    page._show_profile(a.id)
    assert "尚无资料" in page.profile_hint.text()
    assert page.profile_table.rowCount() == 0


def test_tab_switch_reloads_that_tabs_data(page, two_projects):
    a, _ = two_projects
    _select(page, a.id)
    # Written behind the page's back; switching to the tab must read again.
    page.services.add_knowledge(a.id, "note", "Later", "x")
    tabs = [page.detail.tabText(i) for i in range(page.detail.count())]
    page.detail.setCurrentIndex(tabs.index("项目知识"))
    QApplication.processEvents()
    assert _titles(page) == ["Later"]
