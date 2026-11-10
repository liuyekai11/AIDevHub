"""Tests for the GUI startup flow in ``app.main``.

Nothing here opens a real window, touches the production database, or needs
PySide6 to be installed: ``init_db``, ``MainWindow`` and the Qt widgets are
all replaced with recording doubles.

Every double appends to one shared ``events`` list, so the tests can assert
the *order* of startup steps — in particular that the ``QApplication`` exists
before any ``QMessageBox`` is shown.
"""
from __future__ import annotations

import logging
import sys
import types

import pytest

from app import main as app_main


class _FakeApplication:
    def __init__(self, argv, events, exit_code=0, runtime_error=None):
        self.argv = argv
        self.events = events
        self.exit_code = exit_code
        self.runtime_error = runtime_error
        self.executed = False
        events.append("QApplication")

    def exec(self):
        self.executed = True
        self.events.append("exec")
        if self.runtime_error is not None:
            raise self.runtime_error
        return self.exit_code


class _FakeWindow:
    def __init__(self, events):
        self.events = events
        self.shown = False
        events.append("MainWindow")

    def show(self):
        self.shown = True
        self.events.append("show")


class _FakeWidgets:
    """Fake ``PySide6.QtWidgets`` module recording what was used."""

    def __init__(self, events):
        self.events = events
        self.dialogs = []
        self.application = None
        self.dialog_error = None
        self.init_db_error = None

        def application(argv):
            self.application = _FakeApplication(
                argv, events, runtime_error=self.app_runtime_error)
            return self.application

        def critical(parent, title, text):
            self.dialogs.append((parent, title, text))
            self.events.append("QMessageBox")
            if self.dialog_error is not None:
                raise self.dialog_error

        self.QApplication = application
        self.QMessageBox = types.SimpleNamespace(critical=critical)
        self.app_runtime_error = None


@pytest.fixture()
def startup(monkeypatch):
    """Patch ``app.main``'s Qt, window and database dependencies."""
    events = []
    widgets = _FakeWidgets(events)

    def init_db():
        events.append("init_db")
        if widgets.init_db_error is not None:
            raise widgets.init_db_error

    window_module = types.ModuleType("app.ui.main_window")
    window_module.MainWindow = lambda: _FakeWindow(events)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", widgets)
    monkeypatch.setitem(sys.modules, "app.ui.main_window", window_module)
    monkeypatch.setattr(app_main, "init_db", init_db)

    return types.SimpleNamespace(events=events, widgets=widgets)


@pytest.fixture()
def app_logger(monkeypatch):
    """Route ``setup_logging()`` to a fresh logger with a recording handler."""
    logger = logging.getLogger("ai-dev-hub-test-main")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    root = logging.getLogger()
    root_level = root.level
    records = []

    class _Collect(logging.Handler):
        def emit(self, record):
            records.append(record)

    handler = _Collect()
    logger.addHandler(handler)
    # app.main binds the function with ``from ... import setup_logging``,
    # so the name has to be patched there rather than on the source module.
    monkeypatch.setattr(app_main, "setup_logging", lambda: logger)
    # The application's own DEBUG level normally comes from setup_logging;
    # with it patched out, enable it here so app.main's messages are emitted.
    root.setLevel(logging.DEBUG)
    try:
        yield records
    finally:
        logger.removeHandler(handler)
        root.setLevel(root_level)


def _logged_failures(records):
    return [r for r in records
            if "Database initialization failed" in r.getMessage()]


# --- Test A: database initialised successfully -----------------------------

def test_successful_startup_runs_the_normal_sequence(startup, app_logger):
    assert app_main.main() == 0

    assert startup.events == [
        "QApplication", "init_db", "MainWindow", "show", "exec"]
    assert startup.widgets.dialogs == []


def test_successful_startup_creates_exactly_one_application(startup,
                                                            app_logger):
    app_main.main()

    assert startup.events.count("QApplication") == 1


def test_successful_startup_returns_the_application_exit_code(startup,
                                                              app_logger):
    startup.widgets.QApplication = lambda argv: _FakeApplication(
        argv, startup.events, exit_code=3)

    assert app_main.main() == 3


# --- Test B: database initialisation fails ---------------------------------

def test_failed_init_db_shows_dialog_after_application_exists(
        startup, app_logger):
    startup.widgets.init_db_error = RuntimeError(
        "migration failed: schema mismatch")

    assert app_main.main() == 1

    # QApplication first, then init_db, then the dialog — and nothing else.
    assert startup.events == ["QApplication", "init_db", "QMessageBox"]
    assert "MainWindow" not in startup.events
    assert "show" not in startup.events
    assert not startup.widgets.application.executed


def test_failed_init_db_dialog_text_is_generic(startup, app_logger):
    startup.widgets.init_db_error = RuntimeError("migration failed at "
                                                 "D:/secret/ai_dev_hub.db")

    app_main.main()

    assert startup.widgets.dialogs == [
        (None, app_main.STARTUP_ERROR_TITLE, app_main.STARTUP_ERROR_TEXT)]
    text = startup.widgets.dialogs[0][2]
    assert "migration failed" not in text
    assert "ai_dev_hub.db" not in text
    assert "D:/secret" not in text


def test_failed_init_db_logs_full_stack_trace(startup, app_logger):
    startup.widgets.init_db_error = RuntimeError("schema mismatch")

    assert app_main.main() == 1

    failures = _logged_failures(app_logger)
    assert failures, "the failure must be logged"
    assert failures[0].levelno == logging.ERROR
    assert failures[0].exc_info is not None, "full stack trace required"


def test_failed_init_db_never_constructs_the_window(startup, app_logger,
                                                    monkeypatch):
    constructed = []

    class ExplodingWindow:
        def __init__(self):
            constructed.append(self)
            raise AssertionError("MainWindow must not be created")

    monkeypatch.setattr(sys.modules["app.ui.main_window"], "MainWindow",
                        ExplodingWindow)
    startup.widgets.init_db_error = ValueError("boom")

    assert app_main.main() == 1
    assert constructed == []


# --- Test C: the error dialog itself fails ---------------------------------

def test_dialog_failure_is_logged_and_still_returns_one(startup, app_logger):
    startup.widgets.init_db_error = ValueError("boom")
    startup.widgets.dialog_error = RuntimeError("no display available")

    assert app_main.main() == 1

    assert startup.events == ["QApplication", "init_db", "QMessageBox"]
    assert "MainWindow" not in startup.events
    assert not startup.widgets.application.executed

    # The original failure and the dialog failure are both logged with
    # their stack traces.
    assert len(_logged_failures(app_logger)) == 1
    dialog_failures = [r for r in app_logger
                       if "Could not display the startup error dialog"
                       in r.getMessage()]
    assert len(dialog_failures) == 1
    assert dialog_failures[0].levelno == logging.ERROR
    assert dialog_failures[0].exc_info is not None


# --- Test D: runtime behaviour is unchanged --------------------------------

def test_runtime_error_returns_one(startup, app_logger):
    startup.widgets.app_runtime_error = RuntimeError("event loop crashed")

    assert app_main.main() == 1
    assert startup.events == [
        "QApplication", "init_db", "MainWindow", "show", "exec"]
    assert startup.widgets.dialogs == []


def test_show_startup_error_shows_the_generic_message(monkeypatch, startup):
    app_main.show_startup_error()

    assert startup.widgets.dialogs == [
        (None, app_main.STARTUP_ERROR_TITLE, app_main.STARTUP_ERROR_TEXT)]
