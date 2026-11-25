"""F4-B3-01 acceptance: open the real command page and prove nothing starts.

Read-only against the production wiring: the window, the pages and the
``AppServices`` assembly are the real ones. The command layer's process
creation points are replaced by recorders first, so the run shows exactly
how many launches the page caused (the expected answer on every host of
this task: zero).

Run with ``QT_QPA_PLATFORM=offscreen``. Output: one PASS/FAIL line per
step, the gate as read, and a page screenshot to ``docs/reports/``.
"""
from __future__ import annotations

import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.projects.command_runs import launcher as launcher_mod  # noqa: E402
from app.projects.command_runs.service import CommandRunService  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

CREATED: list = []
STARTS: list = []


def _no_popen(*args, **kwargs):
    CREATED.append(args)
    raise AssertionError("a process factory was reached")


def main() -> int:
    launcher_mod.subprocess.Popen = _no_popen
    subprocess.Popen = _no_popen
    CommandRunService.start_run = lambda self, plan_id: STARTS.append(plan_id)

    app = QApplication.instance() or QApplication([])
    failures = []

    def step(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            failures.append(name)

    window = MainWindow()
    window.show()
    app.processEvents()

    window.nav.setCurrentRow(13)
    app.processEvents()
    page = window.work_area.currentWidget()
    step("row 14 opens the command page", type(page).__name__ == "CommandsPage")

    gate = page.gate
    print("gate:", gate)
    step("page read command_gate()", gate.get("identity") is not None)
    step("gate says launch is not allowed here",
         gate.get("launch_supported") is False)
    step("banner names the reason",
         str(gate.get("reason", "")) in page.banner.text(),
         page.banner.text().replace("\n", " | ")[:160])

    rows = {page.gate_table.item(r, 0).text(): page.gate_table.item(r, 1).text()
            for r in range(page.gate_table.rowCount())}
    print("gate table:", rows)
    step("gate table has the five facts", len(rows) == 5)
    step("执行能力 = 不可执行", rows.get("执行能力") == "不可执行")

    def facts_visible(label):
        table = page.gate_table
        viewport = table.viewport().height()
        cut = [row for row in range(table.rowCount())
               if table.visualItemRect(table.item(row, 1)).bottom() > viewport]
        step(f"all five fact rows visible ({label})",
             table.rowCount() == 5 and not cut,
             f"height={table.height()} viewport={viewport} cut={cut}")

    facts_visible("initial")

    start_buttons = [b for b in page.findChildren(type(page.btn_start))
                     if b.text() == "开始执行"]
    step("start button is disabled", all(not b.isEnabled()
                                         for b in start_buttons))

    before = page._services.peek_command_service()
    page.btn_start.click()
    app.processEvents()
    page.btn_refresh.click()
    app.processEvents()
    facts_visible("after 刷新")
    after = page._services.peek_command_service()
    step("no second command service was built", before is after)
    step("the service's start_run was never called", STARTS == [])
    step("no process factory was reached", CREATED == [])

    window.state.reload()
    app.processEvents()
    print("projects in the list:", page.project_box.count())

    target = os.path.join(ROOT, "docs", "reports",
                          "f4_b3_01_commands_page.png")
    from app.ui.theme import apply_theme

    apply_theme(app)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    window.nav.setCurrentRow(13)
    app.processEvents()
    ok = window.grab().save(target)
    step("screenshot saved (initial)", ok, target)

    target_after = os.path.join(ROOT, "docs", "reports",
                                "f4_b3_01_commands_page_after_refresh.png")
    page.btn_refresh.click()
    app.processEvents()
    ok = page.gate_table.grab().save(target_after)
    step("screenshot saved (after 刷新)", ok, target_after)

    window.close()
    print(f"\n{len(failures)} failure(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
