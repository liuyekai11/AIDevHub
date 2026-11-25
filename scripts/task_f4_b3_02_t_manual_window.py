"""B3-02-A-T: the real window with four review plans already seeded.

This is the launcher for the human acceptance of B3-02-A. It mirrors
``app/main.py`` exactly — same settings, logging, ``QApplication``, theme,
``init_db``, ``MainWindow()`` — and then seeds the command page through
the window's own service (see ``f4_b3_02_t_seed.py``) before the event
loop starts. No command is started; every process factory is watched for
the whole session (seeding and the reviewer's clicks) and the count is
printed when the window closes.

Start it **without** ``QT_QPA_PLATFORM=offscreen``::

    .venv/Scripts/python.exe scripts/task_f4_b3_02_t_manual_window.py

Leave the Commands page (or come back to it with 刷新) to see the plans.
Closing the window is also the cleanup: plans live in memory only.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import f4_b3_02_t_seed as seed_mod  # noqa: E402


def main() -> int:
    from app.core.config import get_settings
    from app.core.logging_config import setup_logging

    settings = get_settings()
    logger = setup_logging()
    logger.info("Starting %s (B3-02-A-T review window)", settings.app_name)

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

    # One spy for the whole session: seeding now, the reviewer's clicks in
    # the event loop below. Both counts must stay at zero.
    spy = seed_mod._Spy().__enter__()
    result = seed_mod.seed(window)
    result.start_calls = spy.starts
    result.popen_calls = spy.popens
    app.processEvents()

    print("=" * 68)
    print("B3-02-A 人工验收：已通过服务 API 种入以下计划（均未执行）")
    print("=" * 68)
    if result.error:
        print("种入失败：", result.error)
    for note in result.notes:
        print("  ", note)
    for item in result.seeds:
        print(f"\n  {item.name}  [{item.state}]")
        print(f"    命令：{item.command}")
        print(f"    预期：{item.expectation}")
    print(f"\n  种入期间 start_run 调用：{spy.starts}  "
          f"进程工厂触达：{spy.popens}")
    print("=" * 68)
    print("关闭本窗口即清理全部计划（计划只存在于本会话内存中）。")
    print("=" * 68)

    window.show()
    try:
        ret = app.exec()
    finally:
        window.close()
        spy.__exit__(None, None, None)
        print(f"\n窗口已关闭。整个会话内 start_run 累计调用：{spy.starts}")
        print(f"整个会话内进程工厂触达：{spy.popens}")
        print("计划只存在于本会话内存中，已随进程结束全部清除；"
              "没有运行，因此 run_history.json 未被写入。")
    return ret


if __name__ == "__main__":
    raise SystemExit(main())
