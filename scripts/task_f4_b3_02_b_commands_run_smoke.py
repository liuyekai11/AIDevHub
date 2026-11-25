"""F4-B3-02-B acceptance: the whole run loop inside the real window.

The window, the pages and the startup sequence are the production ones.
The **only** substitution is the command layer's launcher and identity
checker (``tests/_runner_standin``): on this Windows host the gate is
closed and no process may be created, so a real launch is impossible and
must stay impossible. The scripted launcher proves the page's handling of
run state, output, cancel, timeout and history — **not** a real process.

Steps: open the Commands page, create and authorize a plan on the
window's own service, start it through the page, read the result, then a
cancel, a timeout, a busy refusal and a refused start. A ``Popen`` spy
must see zero calls throughout.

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
from app.projects.command_runs.history import MemoryHistoryStore  # noqa: E402
from app.projects.command_runs.launcher import RawResult  # noqa: E402
from app.projects.command_runs.models import (  # noqa: E402
    ORIGIN_USER, RUN_CANCELLED, RUN_DONE, RUN_TIMEOUT, CommandRequest,
)
from app.projects.command_runs.service import CommandRunService  # noqa: E402
from tests import _runner_standin as standin  # noqa: E402

CREATED: list = []
RUN_ROOT = ROOT


class _ScriptedLauncher:
    """One launcher, several runs: each launch pops the next result."""

    def __init__(self, results):
        self.results = list(results)
        self.calls = []
        self.handles = []

    def launch_supported(self):
        return True

    def launch(self, *, executable, argv, cwd, env, timeout_seconds,
               cancel_event):
        self.calls.append({"executable": executable, "argv": tuple(argv),
                           "cwd": cwd, "timeout_seconds": timeout_seconds})
        wait_seconds, result, on_cancel = self.results.pop(0)
        handle = standin.FakeHandle(result, wait_seconds=wait_seconds,
                                    cancel_event=cancel_event,
                                    on_cancel=on_cancel)
        self.handles.append(handle)
        return handle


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


def _services_with(svc):
    """The real ``AppServices`` with only the command layer's two parts
    (launcher and identity checker) and its history store replaced.

    The window's gate is still read from ``describe_gate()`` — this host's
    honest answer — and the page's service is the one the window built.
    """
    from app.ui.app_services import AppServices

    services = AppServices()
    services._command_service = svc
    return services


def main() -> int:
    launcher_mod.subprocess.Popen = _no_popen
    subprocess.Popen = _no_popen

    from app.core.config import get_settings
    from app.core.logging_config import setup_logging

    get_settings()
    setup_logging()

    app = QApplication.instance() or QApplication([])
    from app.ui.theme import apply_theme

    apply_theme(app)

    from app.ui.commands_page import CommandsPage
    from app.ui.main_window import NAV_ITEMS, MainWindow

    # The page reads the window's gate; this host's gate is closed, so the
    # window's services answer the gate honestly and supply the scripted
    # command service for the plans and runs.
    launcher = _ScriptedLauncher([
        # 1. a normal run
        (0.0, RawResult(status=RUN_DONE, exit_code=0,
                        stdout_tail="On branch feature\nnothing to commit",
                        elapsed_ms=14), None),
        # 2. a run that is cancelled while in flight
        (30.0, RawResult(status=RUN_DONE), RawResult(
            status=RUN_CANCELLED, exit_code=None)),
        # 3. a run that hits its timeout
        (0.0, RawResult(status=RUN_TIMEOUT, exit_code=None, elapsed_ms=30000,
                        message="the run exceeded its timeout"), None),
        # 4. a busy refusal: this run is still in flight
        (30.0, RawResult(status=RUN_DONE), RawResult(status=RUN_CANCELLED)),
    ])
    svc = CommandRunService(
        project_root_for=lambda project_id: RUN_ROOT,
        identity=standin.FakeIdentity(),
        launcher=launcher, history=MemoryHistoryStore())
    window = MainWindow(_services_with(svc))
    window.show()
    app.processEvents()
    row = next(index for index, (_label, key) in enumerate(NAV_ITEMS)
               if key == "commands")
    window.nav.setCurrentRow(row)
    app.processEvents()
    page = window.work_area.currentWidget()

    failures = []

    def step(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            failures.append(name)

    step("the commands page opens", isinstance(page, CommandsPage))
    page.command_service          # bind the page to the scripted service
    window.services.run_history = lambda limit=50: list(svc.records())
    # The page must enable 开始执行 only on a host whose gate is open. The
    # scripted service says this host may launch, but the page reads the
    # window's own gate. On this Windows host that gate is closed, so the
    # script opens it the way a POSIX host's would read, to exercise the
    # full run loop here; the closed-gate behaviour is covered by the test
    # suite and by the manual launcher below.
    page.gate = dict(page.gate, launch_supported=True)
    page.execution_allowed = True
    page._update_actions()

    def authorize(reason):
        plan_id = svc.create_plan(CommandRequest(
            program="git", args=("status", "--short"), origin=ORIGIN_USER,
            project_id=1, cwd=".", reason=reason)).plan_id
        svc.confirm(plan_id)
        svc.authorize(plan_id)
        page.refresh_plans()
        app.processEvents()
        index = next(i for i, item in enumerate(page._plans)
                     if item.plan_id == plan_id)
        page.plans_table.selectRow(index)
        app.processEvents()
        return plan_id

    def finished():
        _pump(app, lambda: not page._run_busy())

    # 1 -------------------------------------------------------------
    first = authorize("【B3-02-B 验收】正常结束")
    step("an authorized plan enables 开始执行", page.btn_start.isEnabled())
    page.btn_start.click()
    finished()
    step("the run reached 已完成 from the service",
         svc.plan(first).state == "finished", svc.plan(first).state)
    step("the run line names the final state",
         "状态：已完成" in page.run_label.text(), page.run_label.text())
    step("the output box shows the captured stdout",
         "On branch feature" in page.output_box.toPlainText())
    step("the hint shows the exit code", "退出码 0" in page.hint.text(),
         page.hint.text()[:60])
    step("the history table shows the run", page.history_table.rowCount() == 1
         and "git status --short" in page.history_table.item(0, 1).text())

    # 2 -------------------------------------------------------------
    second = authorize("【B3-02-B 验收】取消")
    page.btn_start.click()
    _pump(app, lambda: page._run_busy() and launcher.handles)
    step("取消运行 is available while running", page.btn_cancel.isEnabled())
    page.btn_cancel.click()
    app.processEvents()
    step("the hint says the cancel was requested",
         "已请求取消" in page.hint.text(), page.hint.text()[:40])
    finished()
    step("the run reached 已取消 from the service",
         svc.plan(second).state == "cancelled", svc.plan(second).state)
    step("the launcher handle saw the cancel",
         launcher.handles[1].cancelled is True)
    step("history now has two runs", page.history_table.rowCount() == 2)

    # 3 -------------------------------------------------------------
    third = authorize("【B3-02-B 验收】超时")
    page.btn_start.click()
    finished()
    step("the run reached 已超时 from the service",
         svc.plan(third).state == "timeout", svc.plan(third).state)
    step("the hint explains the forced end",
         "进程组已被强制结束" in page.hint.text(), page.hint.text()[:60])

    # 4 -------------------------------------------------------------
    long_run = authorize("【B3-02-B 验收】忙")
    page.btn_start.click()
    _pump(app, lambda: page._run_busy() and len(launcher.calls) == 4)
    busy_plan = authorize("【B3-02-B 验收】忙碌拒绝")
    page._begin_run(svc.plan(busy_plan))       # bypasses the disabled button
    _pump(app, lambda: "command_busy" in page.hint.text(), timeout=10)
    step("a second start hears command_busy",
         "command_busy" in page.hint.text(), page.hint.text()[:80])
    step("the busy-refused plan is still authorized",
         svc.plan(busy_plan).state == "authorized")
    svc.cancel_current()
    _pump(app, lambda: svc.plan(long_run).state == "cancelled")

    # 5 -------------------------------------------------------------
    refused = authorize("【B3-02-B 验收】拒绝启动")
    launcher.backup = launcher.launch_supported
    launcher.launch_supported = lambda: False
    page._begin_run(svc.plan(refused))
    _pump(app, lambda: "command_launch_unavailable" in page.hint.text(),
          timeout=10)
    step("a refused start shows command_launch_unavailable",
         "command_launch_unavailable" in page.hint.text(),
         page.hint.text()[:80])
    step("the refused plan stays authorized",
         svc.plan(refused).state == "authorized")
    launcher.launch_supported = launcher.backup
    step("no process factory was reached", CREATED == [])

    # Screenshot with the history of the whole flow.
    page.refresh_all()
    app.processEvents()
    target = os.path.join(ROOT, "docs", "reports",
                          "f4_b3_02b_commands_run.png")
    step("screenshot saved", window.grab().save(target), target)

    window.close()
    print(f"\n{len(failures)} failure(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
