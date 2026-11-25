"""B3-02-A-T self-check: seed real plans, prove the page shows them.

Headless (``offscreen``) mirror of the manual window: the same production
startup as ``app/main.py``, the same ``MainWindow()``, the same seed
module. Prints one PASS/FAIL line per claim and saves a screenshot of the
page — evidence that the seeded plans are what the reviewer will see.

Run: ``.venv/Scripts/python.exe scripts/task_f4_b3_02_t_seed_check.py``
"""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import f4_b3_02_t_seed as seed_mod  # noqa: E402

COLUMNS = ("命令", "状态", "风险", "工作目录", "来源", "说明")
STATE_LABELS = {"draft": "草稿", "pending_confirm": "待确认",
                "authorized": "已授权", "refused": "已拒绝"}


def _pump(app, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)


def main() -> int:
    from app.core.config import get_settings
    from app.core.logging_config import setup_logging
    from app.database import init_db

    settings = get_settings()
    setup_logging()
    app = QApplication.instance() or QApplication(sys.argv)
    from app.ui.theme import apply_theme

    apply_theme(app)
    init_db()
    print("database:", settings.database_path)

    from app.ui.commands_page import CommandsPage
    from app.ui.main_window import MainWindow

    failures = []

    def step(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            failures.append(name)

    window = MainWindow()
    window.show()
    _pump(app)
    from app.ui.main_window import NAV_ITEMS

    row = next(index for index, (_label, key) in enumerate(NAV_ITEMS)
               if key == "commands")
    window.nav.setCurrentRow(row)
    _pump(app)
    page = window.work_area.currentWidget()
    step("the commands page is open", isinstance(page, CommandsPage),
         f"row={row}")

    result = seed_mod.seed_counted(window)
    _pump(app)
    step("seeding reported no error", result.error is None, result.error or "")
    for note in result.notes:
        print("   ", note)
    step("nothing was started", result.start_calls == 0,
         f"start_run={result.start_calls}")
    step("no process factory was reached", result.popen_calls == 0,
         f"Popen={result.popen_calls}")

    table = page.plans_table
    step("the table has exactly the four seeded rows",
         table.rowCount() == len(result.seeds),
         f"rows={table.rowCount()}")
    step("the columns are 命令/状态/风险/工作目录/来源/说明",
         [table.horizontalHeaderItem(i).text()
          for i in range(table.columnCount())] == list(COLUMNS))

    service = page.command_service
    by_id = {str(plan.plan_id): plan for plan in page._plans}
    for item in result.seeds:
        cells = None
        for index in range(table.rowCount()):
            if str(table.item(index, 0).data(Qt.ItemDataRole.UserRole)) == str(item.plan_id):
                cells = [table.item(index, c).text()
                         for c in range(table.columnCount())]
                break
        step(f"{item.name} is in the table", cells is not None,
             "" if cells is None else cells[0])
        if cells is None:
            continue
        step(f"{item.name} shows {STATE_LABELS[item.state]}",
             cells[1] == STATE_LABELS[item.state], cells[1])
        # The terminal row's 说明 is the refusal reason by B3-02-A design,
        # so the marker is read back from the plan itself there.
        note = service.plan(item.plan_id).request.reason
        step(f"{item.name} carries the review marker",
             note.startswith(seed_mod.MARKER) and cells[5] == note
             if item.state != "refused" else
             note.startswith(seed_mod.MARKER), f"{cells[5][:40]} | {note[:40]}")
        step(f"{item.name} still reads {item.state} from the service",
             service.plan(item.plan_id).state == item.state)
        step(f"{item.name} is in the page's own list",
             str(item.plan_id) in by_id)

    # Buttons at seed time, before the reviewer touches anything.
    wanted = {"草稿计划": {"confirm": True, "authorize": False,
                           "refuse": True},
              "待确认计划": {"confirm": False, "authorize": True,
                             "refuse": True},
              "已授权计划": {"confirm": False, "authorize": False,
                             "refuse": False},
              "已拒绝计划": {"confirm": False, "authorize": False,
                             "refuse": False}}
    for item in result.seeds:
        index = next(i for i in range(table.rowCount())
                     if str(table.item(i, 0).data(Qt.ItemDataRole.UserRole)) == item.plan_id)
        table.selectRow(index)
        _pump(app, 0.3)
        actual = {action: button.isEnabled()
                  for action, button in page.action_buttons.items()}
        step(f"{item.name} enables {wanted[item.name]}",
             actual == wanted[item.name], str(actual))

    page.plans_table.selectRow(0)
    _pump(app, 0.3)
    step("the plan note is shown for the selection",
         seed_mod.MARKER in page.plan_label.text(), page.plan_label.text()[:40])
    step("still nothing started", result.start_calls == 0)

    target = os.path.join(ROOT, "docs", "reports",
                          "f4_b3_02t_seeded_plans.png")
    window.nav.setCurrentRow(row)
    _pump(app, 0.3)
    step("screenshot saved", window.grab().save(target), target)

    window.close()
    print(f"\n{len(failures)} failure(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
