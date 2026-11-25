"""Application entry point for AI Dev Hub."""
from __future__ import annotations

import sys
import logging

from .core.config import get_settings
from .core.logging_config import setup_logging
from .database import init_db


STARTUP_ERROR_TITLE = "数据库初始化失败"
STARTUP_ERROR_TEXT = "数据库初始化失败，应用无法启动。请查看日志获取详细错误信息。"


def show_startup_error():
    """Show the database-initialization-failure dialog.

    Must only be called after a ``QApplication`` has been created — ``main``
    creates it before ``init_db`` so this dialog is always safe to show. The
    dialog text is deliberately generic: the exception detail only goes to the
    log, so database paths and other internals are not shown in the UI.
    """
    from PySide6.QtWidgets import QMessageBox

    QMessageBox.critical(None, STARTUP_ERROR_TITLE, STARTUP_ERROR_TEXT)


def main() -> int:
    settings = get_settings()
    logger = setup_logging()

    logger.info("Starting %s", settings.app_name)

    from PySide6.QtWidgets import QApplication

    # Qt widgets — including the startup error dialog — require a
    # QApplication to exist before they can be shown, so create it before
    # anything that can fail during startup. Exactly one is created here.
    app = QApplication(sys.argv)

    # UI V2: one dark, minimal stylesheet for the whole workbench. Applied
    # before anything is shown so no widget is ever painted with the
    # platform's default light palette.
    try:
        from .ui.theme import apply_theme

        apply_theme(app)
    except ImportError:
        # PySide6 is not installed: the database error dialog below reports
        # that, exactly as before — the theme is cosmetic.
        pass
    except Exception:
        # A broken stylesheet must not stop the application from starting.
        logger.exception("Could not apply the UI theme")

    # Initialize database. A failure here means the schema could not be
    # brought up to date, so the main window must not be created: it would
    # run against an incomplete or incompatible database.
    try:
        init_db()
        logger.info("Database initialized at %s", settings.database_path)
    except Exception:
        logger.exception("Database initialization failed; aborting startup")
        try:
            show_startup_error()
        except Exception:
            logger.exception("Could not display the startup error dialog")
        return 1

    from .ui.main_window import MainWindow

    # The window builds the application's AppServices itself (see
    # app/ui/app_services.py), so main stays a plain startup sequence.
    window = MainWindow()
    window.show()
    logger.info("Main window shown")

    try:
        ret = app.exec()
        logger.info("Application exited with code %s", ret)
        return ret
    except Exception as e:
        logger.exception("Application runtime error: %s", e)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
