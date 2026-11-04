"""Application entry point for AI Dev Hub."""
from __future__ import annotations

import sys
import logging
from .core.config import get_settings
from .core.logging_config import setup_logging
from .database import init_db
from .ui.main_window import MainWindow

from PySide6.QtWidgets import QApplication


def main():
    settings = get_settings()
    logger = setup_logging()

    logger.info("Starting %s", settings.app_name)

    # Initialize database
    try:
        init_db()
        logger.info("Database initialized at %s", settings.database_path)
    except Exception as e:
        logger.exception("Database initialization failed: %s", e)

    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    logger.info("Main window shown")

    try:
        ret = app.exec()
        logger.info("Application exited with code %s", ret)
        sys.exit(ret)
    except Exception as e:
        logger.exception("Application runtime error: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
