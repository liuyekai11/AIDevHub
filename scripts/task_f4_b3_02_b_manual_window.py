"""F4-B3-02-B: the run loop in the real window on this host.

This is the human-acceptance launcher for B3-02-B. It mirrors
``app/main.py`` exactly — settings, logging, ``QApplication``, theme,
``init_db``, ``MainWindow()`` — then opens the Commands page and seeds one
authorized plan through the window's own service. Nothing is started by
the script; the reviewer's clicks are the test.

On Windows the execution gate is closed by design (the launch cannot be
proven to end the whole process tree), so what the reviewer sees is the
*safe* half of the run loop:

* 开始执行 stays disabled, and the banner says why;
* forcing the click path still never reaches ``start_run``;
* even the service's own ``start_run`` answers ``command_launch_unavailable``
  and the plan stays ``authorized``.

The launcher prints the gate, the plan's state before and after, and the
session's ``start_run`` / ``Popen`` counts when the window closes. The
full run loop (progress, output, cancel, timeout, history) is exercised by
``task_f4_b3_02_b_commands_run_smoke.py`` with a scripted launcher and by
``tests/test_ui_commands_page.py``; no real process is created here.

Start it **without** ``QT_QPA_PLATFORM=offscreen``::

    .venv/Scripts/python.exe scripts/task_f4_b3_02_b_manual_window.py
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from f4_b3_02_t_seed import _Spy  # noqa: E402

MARKER = "【B3-02-B 验收】"


def _seed_authorized(window, spy):
    """One authorized, side-effect-free plan through the service's API."""
    from app.projects.command_runs.models import CommandRequest, ORIGIN_USER

    service = window.services.command_service
    project = window.services.list_projects()[0] if \
        window.services.list_projects() else None
    if project is None:
        raise SystemExit("请先在「项目」页注册一个项目，再运行本验收脚本。")
    plan_id = service.create_plan(CommandRequest(
        program="git", args=("status", "--short"), origin=ORIGIN_USER,
        project_id=project.id,
        cwd=".", reason=MARKER + "开始执行（本机不可执行）")).plan_id
    service.confirm(plan_id)
    service.authorize(plan_id)
    from app.ui.commands_page import CommandsPage

    page = next((item for item in window.pages
                 if isinstance(item, CommandsPage)), None)
    if page is None:
        raise SystemExit("找不到「命令执行」页面。")
    page.command_service
    page.refresh_all()
    row = next(i for i, item in enumerate(page._plans)
               if item.plan_id == plan_id)
    page.plans_table.selectRow(row)
    return service, page, plan_id


def main() -> int:
    from app.core.config import get_settings
    from app.core.logging_config import setup_logging

    settings = get_settings()
    logger = setup_logging()
    logger.info("Starting %s (B3-02-B review window)", settings.app_name)

    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)

    from app.ui.theme import apply_theme

    apply_theme(app)

    from app.database import init_db

    init_db()

    from app.ui.main_window import NAV_ITEMS, MainWindow

    window = MainWindow()
    row = next(index for index, (_label, key) in enumerate(NAV_ITEMS)
               if key == "commands")
    window.nav.setCurrentRow(row)
    app.processEvents()

    spy = _Spy().__enter__()
    try:
        service, page, plan_id = _seed_authorized(window, spy)
    except BaseException:
        window.close()
        spy.__exit__(None, None, None)
        raise
    app.processEvents()

    gate = page.gate or {}
    before = service.plan(plan_id).state

    # The service's own answer on this host: the page is not the guard.
    refusal = ""
    try:
        service.start_run(plan_id)
    except Exception as error:          # noqa: BLE001 - printed, not raised
        refusal = getattr(error, "code", "") or type(error).__name__
    after = service.plan(plan_id).state
    page.refresh_all()
    app.processEvents()

    print("=" * 68)
    print("B3-02-B 人工验收：命令运行闭环（本机安全门控关闭时的行为）")
    print("=" * 68)
    print(f"  本机执行门控 launch_supported = {gate.get('launch_supported')}")
    print(f"  门控原因：{gate.get('reason') or '（无）'}")
    print(f"  已种入一条已授权计划：git status --short  [{before}]")
    print(f"  按钮状态：开始执行={page.btn_start.isEnabled()}  "
          f"取消运行={page.btn_cancel.isEnabled()}")
    print(f"  强制调用 service.start_run 的结果：{refusal or '（未拒绝）'}")
    print(f"  调用后计划状态：{after}")
    print(f"  服务 start_run 累计调用：{spy.starts}（被拒绝的那一次不含进程）")
    print(f"  进程工厂触达：{spy.popens}")
    print("=" * 68)
    print("预期：开始执行禁用；点击路径显示「本机不执行真实命令」；"
          "计划保持已授权。")
    print("关闭本窗口即清理（计划只在内存中）。")
    print("=" * 68)

    window.show()
    # Offscreen smoke only: auto-close after a few seconds so CI-style
    # runs terminate. The human run leaves this unset.
    seconds = os.environ.get("AIDEVEHUB_SMOKE_EXIT_SECONDS", "").strip()
    if seconds:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(int(float(seconds) * 1000), window.close)
    try:
        ret = app.exec()
    finally:
        window.close()
        spy.__exit__(None, None, None)
        print(f"\n窗口已关闭。整个会话内 start_run 累计调用：{spy.starts}")
        print(f"整个会话内进程工厂触达：{spy.popens}")
        print("计划只存在于本会话内存中，已随进程结束全部清除。")
    return ret


if __name__ == "__main__":
    raise SystemExit(main())
