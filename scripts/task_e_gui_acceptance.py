"""Task E acceptance: drive the real GUI against the production database.

Read-only on the real project; the only writes go through the page's own
buttons (knowledge add / edit / delete for a *registered* project) and the
temporary entry created here is deleted again before the script ends.

Run with ``QT_QPA_PLATFORM=offscreen`` so it works without a visible desktop;
the widgets, signals and Services are the real ones the app uses.
"""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from app.ui.app_services import AppServices  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

TITLE = "Task E 验收临时条目（脚本删除）"
EDITED = "Task E 验收临时条目（已编辑）"


def pump(app, predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def titles(page):
    return [page.knowledge_table.item(row, 2).text()
            for row in range(page.knowledge_table.rowCount())]


def main() -> int:
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    QMessageBox.warning = staticmethod(
        lambda *a, **k: print("WARNING DIALOG:", a[1:]))

    window = MainWindow()
    window.show()
    app.processEvents()
    page = [p for p in window.pages if type(p).__name__ == "ProjectsPage"][0]
    services: AppServices = page._services

    projects = services.list_projects()
    if not projects:
        print("no registered projects; nothing to accept")
        return 2
    target = projects[0]
    summary = {"project": f"{target.id} · {target.name}", "steps": []}

    def step(name, ok, detail=""):
        summary["steps"].append({"step": name, "ok": bool(ok),
                                 "detail": detail})
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")

    # ---- navigation ----
    window.nav.setCurrentRow(1)
    window.nav.setCurrentRow(0)
    app.processEvents()
    step("navigate projects page", window.work_area.currentWidget() is page)

    # ---- select project ----
    for row in range(page.table.rowCount()):
        if page.table.item(row, 0).text() == str(target.id):
            page.table.selectRow(row)
            break
    app.processEvents()
    step("select project", str(target.id) in page.hint.text(), page.hint.text())

    # ---- profile tab ----
    tabs = [page.detail.tabText(i) for i in range(page.detail.count())]
    step("five detail tabs", tabs == ["技术栈", "Git", "扫描记录",
                                      "项目资料", "项目知识"], str(tabs))
    page.detail.setCurrentIndex(tabs.index("项目资料"))
    app.processEvents()
    profile_rows = page.profile_table.rowCount()
    step("profile tab renders", profile_rows > 0 and
         "已加载" in page.profile_hint.text(),
         f"{profile_rows} rows; JSON {len(page.profile_json.toPlainText())} chars")
    page.btn_reload.click()
    app.processEvents()
    step("profile reload", page.profile_table.rowCount() == profile_rows)

    # ---- knowledge: project switch isolation (before writing) ----
    page.detail.setCurrentIndex(tabs.index("项目知识"))
    before = len(services.list_knowledge(target.id))
    step("knowledge tab loads", page.knowledge_table.rowCount() == before,
         page.knowledge_hint.text())
    if len(projects) > 1:
        other = projects[1]
        for row in range(page.table.rowCount()):
            if page.table.item(row, 0).text() == str(other.id):
                page.table.selectRow(row)
                break
        app.processEvents()
        other_titles = titles(page)
        step("switch project shows that project's knowledge",
             len(other_titles) == len(services.list_knowledge(other.id)),
             f"{len(other_titles)} rows for project {other.id}")
        for row in range(page.table.rowCount()):
            if page.table.item(row, 0).text() == str(target.id):
                page.table.selectRow(row)
                break
        app.processEvents()

    # ---- knowledge: add ----
    page._knowledge_new_clicked()
    page.knowledge_type.setCurrentText("note")
    page.knowledge_title.setText(TITLE)
    page.knowledge_content.setPlainText("acceptance probe, deleted at the end")
    page._knowledge_save_clicked()
    app.processEvents()
    stored = [e for e in services.list_knowledge(target.id) if e.title == TITLE]
    step("add knowledge", len(stored) == 1 and TITLE in titles(page),
         f"id {stored[0].id if stored else '?'}")
    entry_id = stored[0].id if stored else None

    # ---- knowledge: edit ----
    if entry_id is not None:
        page.knowledge_title.setText(EDITED)
        page._knowledge_save_clicked()
        app.processEvents()
        reloaded = services.list_knowledge(target.id)
        edited = [e for e in reloaded if e.id == entry_id]
        step("edit knowledge", bool(edited) and edited[0].title == EDITED
             and len(reloaded) == before + 1, EDITED)

    # ---- knowledge reaches the AI context ----
    if entry_id is not None:
        context = services.read_context(target.id).context
        found = [e for e in context.knowledge if e.id == entry_id]
        step("knowledge reaches AI context", len(found) == 1 and
             EDITED in context.to_json(), f"{len(context.knowledge)} entries")

    # ---- knowledge: delete ----
    if entry_id is not None:
        for row in range(page.knowledge_table.rowCount()):
            if page.knowledge_table.item(row, 0).text() == str(entry_id):
                page.knowledge_table.selectRow(row)
                break
        app.processEvents()
        page._knowledge_delete_clicked()
        app.processEvents()
        remaining = [e for e in services.list_knowledge(target.id)
                     if e.id == entry_id]
        step("delete knowledge", not remaining and len(
            services.list_knowledge(target.id)) == before,
            "row removed")

    window.close()
    app.processEvents()
    failed = [s for s in summary["steps"] if not s["ok"]]
    print(f"\n{len(summary['steps']) - len(failed)}/"
          f"{len(summary['steps'])} steps passed for {summary['project']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
