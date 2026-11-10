"""Application logging: one file, one console stream, no duplicates.

Every module uses ``logging.getLogger(__name__)``, which gives names such as
``app.ai.deepseek_provider`` or ``app.ui.understanding_page``; ``app.main``
writes to the ``AI Dev Hub`` logger. Neither name is an ancestor of the
other, so the two application loggers share one set of handlers::

    app.ai.deepseek_provider ──▶ app ──────────────┐
                                                   ├─ [file + console]
    app.main ──────────────▶ AI Dev Hub ───────────┘

Both loggers have ``propagate = False``: a record is written exactly once
by the shared handlers and never travels on to the root logger.

Level policy (keeps third-party DEBUG out of the log):

* ``app`` and ``AI Dev Hub`` loggers: ``DEBUG`` — the whole application is
  diagnostic;
* root logger: ``WARNING`` — the Python default — and **no handlers from
  this module**. A library such as ``urllib3`` or ``sqlalchemy`` can only
  reach the root, so its INFO/DEBUG noise never enters the file, and the
  file has exactly one writer (one RotatingFileHandler instance).

``setup_logging`` is idempotent: it detaches every handler it installed
from both loggers, closes each instance once, and installs a fresh set.
Handlers installed by someone else are left alone, and no closed handler
ever stays attached to a logger.
"""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import get_settings

#: Name of the logger ``app.main`` writes startup messages to.
APP_LOGGER_NAME = "AI Dev Hub"
#: Root of every package-internal logger (``app.ai.*``, ``app.ui.*``, ...).
APP_PACKAGE = "app"

#: Hidden marker attribute identifying handlers installed by this module.
_OWNED = "_ai_dev_hub_owned"


def setup_logging() -> logging.Logger:
    """Configure application logging once per process; returns the app logger.

    Callers keep using the returned logger (``app.main`` does), while any
    module logger under ``app`` writes through the ``app`` logger. Both
    share the same handler instances, so the log file keeps exactly one
    rotating file handler no matter how often this is called.
    """
    settings = get_settings()
    root = logging.getLogger()
    app_logger = logging.getLogger(APP_LOGGER_NAME)
    app_package = logging.getLogger(APP_PACKAGE)

    # Detach every handler this module installed from each logger that
    # holds it, then close each instance exactly once. The same instance
    # may be attached to both application loggers; removing it from one
    # must not leave a closed copy on the other.
    previous: list[logging.Handler] = []
    for owner in (app_logger, app_package, root):
        for handler in [h for h in list(owner.handlers)
                        if getattr(h, _OWNED, False)]:
            owner.removeHandler(handler)
            if handler not in previous:
                previous.append(handler)
    for handler in previous:
        handler.close()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    file_handler = RotatingFileHandler(
        Path(settings.logs_path), maxBytes=10 * 1024 * 1024,
        backupCount=3, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    handlers = (file_handler, console)

    # The two application loggers share these handler instances: whichever
    # logger a record starts from, it is written once, and only one
    # RotatingFileHandler manages the file. propagate is off so nothing
    # also travels to the root.
    for logger in (app_logger, app_package):
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        for handler in handlers:
            setattr(handler, _OWNED, True)
            logger.addHandler(handler)

    # Third-party loggers only ever reach the root. It keeps the Python
    # default WARNING level and none of our handlers: library INFO/DEBUG
    # never enters the application file.
    root.setLevel(logging.WARNING)

    return app_logger
