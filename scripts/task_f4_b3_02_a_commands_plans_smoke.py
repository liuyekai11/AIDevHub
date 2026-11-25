"""F4-B3-02-A acceptance: act on plans in the real window, launch nothing.

Read-only against the production wiring: the window, the pages and the
``AppServices`` assembly are the real ones. The command layer's process
creation points are replaced by recorders first, so the run shows exactly
how many launches the page caused (the expected answer on every host of
this task: zero).

Steps: open the command page, create one allowed plan and one refused
plan on the window's own service, confirm the allowed one, authorize it,
refuse a second one, and check the table after each action. The dialog is
driven by a scripted subclass that says OK — the real modal dialog is not
shown in a headless run.

Run with ``QT_QPA_PLATFORM=offscreen``. Output: one PASS/FAIL line per
step and a page screenshot to ``docs/reports/``.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.projects.command_runs import launcher as launcher_mod  # noqa: E402
from app.projects.command_runs.models import (  # noqa: E402
    ORIGIN_AI, ORIGIN_USER, CommandRequest,
)
from app.projects.command_runs.service import CommandRunService  # noqa: E402
from app.ui.commands_page import CommandsPage, ConfirmPlanDialog  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402

CREATED: list = []
STARTS: list = []


def _no_popen(*args, **kwargs):
    CREATED.append(args)
    raise AssertionError("a process factory was reached")


def _pump(app, predicate, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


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

    service = page.command_service
    print("gate:", page.gate)

    # The dialog says OK without a modal loop; the page builds it itself.
    class _OkDialog(ConfirmPlanDialog):
        def exec(self):
            self.accept()
            return self.result()

    CommandsPage._dialog_cls = _OkDialog

    def select(plan_id):
        page.refresh_plans()
        app.processEvents()
        row = next((index for index, plan in enumerate(page._plans)
                    if plan.plan_id == plan_id), None)
        if row is not None:
            page.plans_table.selectRow(row)
            app.processEvents()
        return row

    def act(action):
        page.action_buttons[action].click()
        return _pump(app, lambda: page._task is None)

    def row_of(plan_id):
        page.refresh_plans()
        app.processEvents()
        for index, plan in enumerate(page._plans):
            if plan.plan_id == plan_id:
                return [page.plans_table.item(index, column).text()
                        for column in range(page.plans_table.columnCount())]
        return None

    good = service.create_plan(CommandRequest(
        program="git", args=("status", "--short"), origin=ORIGIN_USER,
        project_id=1, cwd=".", reason="查看工作区改动"))
    bad = service.create_plan(CommandRequest(
        program="python", args=("-c", "print(1)"), origin=ORIGIN_AI,
        project_id=1, reason="模型提议"))
    page.refresh_plans()
    app.processEvents()
    rows = page.plans_table.rowCount()
    step("both plans are listed (open + refused)", rows == 2, f"rows={rows}")
    step("the refused plan is shown as 已拒绝",
         row_of(bad.plan_id)[1] == "已拒绝")
    step("its note is the refusal reason",
         row_of(bad.plan_id)[5] == "模型提议的命令被拒绝", row_of(bad.plan_id)[5])

    select(bad.plan_id)
    step("a refused plan offers no action",
         all(not button.isEnabled()
             for button in page.action_buttons.values()))

    select(good.plan_id)
    buttons = {action: button.isEnabled()
               for action, button in page.action_buttons.items()}
    print("draft buttons:", buttons)
    step("a draft offers confirm and refuse", buttons == {
        "confirm": True, "authorize": False, "refuse": True})
    step("the plan facts are shown",
         "草稿" in page.plan_label.text()
         and "风险：中" in page.plan_label.text()
         and "来源：用户" in page.plan_label.text()
         and "查看工作区改动" in page.plan_label.text())

    step("confirm completed", act("confirm"))
    step("the plan is now 待确认",
         service.plan(good.plan_id).state == "pending_confirm")
    step("the table says 待确认", row_of(good.plan_id)[1] == "待确认")
    step("the hint says 已确认", "已确认" in page.hint.text(),
         page.hint.text()[:80])

    step("authorize completed", act("authorize"))
    step("the plan is now 已授权",
         service.plan(good.plan_id).state == "authorized")
    step("the table says 已授权", row_of(good.plan_id)[1] == "已授权")
    step("an authorized plan offers no action",
         all(not button.isEnabled()
             for button in page.action_buttons.values()))

    extra = service.create_plan(CommandRequest(
        program="git", args=("status", "--short"), origin=ORIGIN_USER,
        project_id=1, cwd=".", reason="再建一条"))
    select(extra.plan_id)
    step("refuse completed", act("refuse"))
    step("the plan is now 已拒绝",
         service.plan(extra.plan_id).state == "refused")

    step("start button is disabled", not page.btn_start.isEnabled())
    page.btn_start.click()
    app.processEvents()
    step("the service's start_run was never called", STARTS == [])
    step("no process factory was reached", CREATED == [])

    target = os.path.join(ROOT, "docs", "reports",
                          "f4_b3_02a_commands_plans.png")
    from app.ui.theme import apply_theme

    apply_theme(app)
    window.nav.setCurrentRow(13)
    app.processEvents()
    ok = window.grab().save(target)
    step("screenshot saved", ok, target)

    window.close()
    print(f"\n{len(failures)} failure(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
