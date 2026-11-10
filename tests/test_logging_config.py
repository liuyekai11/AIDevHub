"""Fix-2: application logging reaches ``logs/ai_dev_hub.log`` from everywhere.

A logger only reaches a handler through its parent chain, so these tests
check the real configuration built by ``setup_logging`` (writing to a
temporary log file, never the production one):

* ``app.*`` module loggers and the ``AI Dev Hub`` logger all write the file;
* every record is written exactly once;
* repeated initialisation does not stack handlers;
* the rotating file handler keeps the historical location, size and format;
* third-party DEBUG never reaches the file;
* the DeepSeek usage record produced by the provider lands in the file.
"""
from __future__ import annotations

import logging
import types
from logging.handlers import RotatingFileHandler
from unittest.mock import MagicMock, patch

import pytest

from app.ai import deepseek_provider
from app.core import logging_config
from app.core.logging_config import setup_logging

OWNED = "_ai_dev_hub_owned"


@pytest.fixture()
def log_file(tmp_path, monkeypatch):
    """Point ``setup_logging`` at a temporary log file; restore afterwards."""
    path = tmp_path / "logs" / "ai_dev_hub_test.log"
    path.parent.mkdir()
    settings = types.SimpleNamespace(
        logs_path=path, app_name=logging_config.APP_LOGGER_NAME)
    monkeypatch.setattr(logging_config, "get_settings", lambda: settings)

    root = logging.getLogger()
    app_logger = logging.getLogger(logging_config.APP_LOGGER_NAME)
    saved = {
        "root_level": root.level,
        "app_level": app_logger.level,
        "app_propagate": app_logger.propagate,
        "package_level": logging.getLogger(
            logging_config.APP_PACKAGE).level,
        "root_owned": [h for h in root.handlers
                       if getattr(h, OWNED, False)],
        "root_foreign": [h for h in root.handlers
                         if not getattr(h, OWNED, False)],
        "app_handlers": list(app_logger.handlers),
        "package_handlers": list(
            logging.getLogger(logging_config.APP_PACKAGE).handlers),
        "package_propagate": logging.getLogger(
            logging_config.APP_PACKAGE).propagate,
    }
    try:
        yield path
    finally:
        # Remove what this module installed and restore the saved state so
        # one test cannot influence another.
        package = logging.getLogger(logging_config.APP_PACKAGE)
        owned = []
        for owner in (root, app_logger, package):
            for handler in [h for h in list(owner.handlers)
                            if getattr(h, OWNED, False)]:
                owner.removeHandler(handler)
                if handler not in owned:
                    owned.append(handler)
        for handler in owned:
            handler.close()
        for handler in saved["root_owned"]:
            root.addHandler(handler)
        for handler in saved["root_foreign"]:
            if handler not in root.handlers:
                root.addHandler(handler)
        for handler in saved["app_handlers"]:
            if handler not in app_logger.handlers:
                app_logger.addHandler(handler)
        for handler in saved["package_handlers"]:
            if handler not in package.handlers:
                package.addHandler(handler)
        root.setLevel(saved["root_level"])
        app_logger.setLevel(saved["app_level"])
        app_logger.propagate = saved["app_propagate"]
        package.setLevel(saved["package_level"])
        package.propagate = saved["package_propagate"]


def _lines(path):
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def _app_logger():
    return logging.getLogger(logging_config.APP_LOGGER_NAME)


def _owned(logger):
    return [h for h in logger.handlers if getattr(h, OWNED, False)]


# --- Requirements 1-4: every application logger writes the file --------------
@pytest.mark.parametrize("name,level,message", [
    ("app.ai.deepseek_provider", logging.INFO, "usage-probe-info"),
    ("app.projects.understanding.service", logging.WARNING, "warn-probe"),
    ("app.ui.test", logging.INFO, "ui-probe-info"),
    ("AI Dev Hub", logging.INFO, "startup-probe-info"),
])
def test_application_loggers_write_to_the_file(log_file, name, level, message):
    setup_logging()

    logging.getLogger(name).log(level, message)

    text = log_file.read_text(encoding="utf-8")
    assert message in text
    assert f"[{logging.getLevelName(level)}] {name}: {message}" in text


def test_app_package_debug_is_enabled_and_written(log_file):
    setup_logging()

    assert logging.getLogger("app.ui.test").isEnabledFor(logging.DEBUG)
    logging.getLogger("app.ui.test").debug("app-debug-probe")

    assert "app-debug-probe" in log_file.read_text(encoding="utf-8")


def test_third_party_debug_never_reaches_the_file(log_file):
    setup_logging()
    library = logging.getLogger("urllib3.connectionpool")

    # A library only ever reaches the root, which keeps the default level
    # and none of the application handlers.
    assert _owned(logging.getLogger()) == []
    assert not library.isEnabledFor(logging.INFO)
    library.setLevel(logging.DEBUG)
    try:
        library.debug("third-party-debug-probe")
    finally:
        library.setLevel(logging.NOTSET)

    assert "third-party-debug-probe" not in log_file.read_text(
        encoding="utf-8")


# --- Requirement 5: no duplicate records ------------------------------------
def test_each_record_is_written_exactly_once(log_file):
    setup_logging()

    logging.getLogger("app.ai.deepseek_provider").info("single-probe")
    _app_logger().info("single-probe-app")

    lines = _lines(log_file)
    module_lines = [line for line in lines
                    if "single-probe" in line and "single-probe-app" not in line]
    assert len(module_lines) == 1
    assert len([line for line in lines if "single-probe-app" in line]) == 1


def test_only_the_expected_loggers_own_handlers(log_file):
    setup_logging()
    package = logging.getLogger(logging_config.APP_PACKAGE)

    assert _owned(logging.getLogger()) == []
    assert len(_owned(_app_logger())) == 2      # one file + one console
    assert _owned(_app_logger()) == _owned(package)   # the same instances
    # Neither application logger propagates, so a record is written once.
    assert _app_logger().propagate is False
    assert package.propagate is False
    # The file has exactly one writer.
    for logger in (_app_logger(), package):
        assert sum(isinstance(h, RotatingFileHandler)
                   for h in logger.handlers) == 1


# --- Requirement 6: repeated initialisation does not stack handlers ----------
def test_repeated_setup_does_not_stack_handlers(log_file):
    for _ in range(3):
        setup_logging()

    package = logging.getLogger(logging_config.APP_PACKAGE)
    assert len(_owned(_app_logger())) == 2
    assert _owned(package) == _owned(_app_logger())
    assert _owned(logging.getLogger()) == []

    logging.getLogger("app.ui.test").info("after-restart-info")
    logging.getLogger("app.ui.test").warning("after-restart-warning")
    lines = _lines(log_file)
    assert len([line for line in lines
                if "after-restart-info" in line]) == 1
    assert len([line for line in lines
                if "after-restart-warning" in line]) == 1


def test_repeated_setup_with_a_new_path_replaces_the_file_handler(
        log_file, tmp_path, monkeypatch):
    setup_logging()
    second = tmp_path / "second.log"
    monkeypatch.setattr(logging_config, "get_settings",
                        lambda: types.SimpleNamespace(
                            logs_path=second,
                            app_name=logging_config.APP_LOGGER_NAME))

    setup_logging()

    package = logging.getLogger(logging_config.APP_PACKAGE)
    for logger in (_app_logger(), package):
        file_handlers = [h for h in logger.handlers
                         if isinstance(h, RotatingFileHandler)]
        assert len(file_handlers) == 1
        assert file_handlers[0].baseFilename == str(second.resolve())

    logging.getLogger("app.ui.test").info("goes-to-second")
    assert "goes-to-second" in second.read_text(encoding="utf-8")
    assert "goes-to-second" not in log_file.read_text(encoding="utf-8")


def test_foreign_handlers_are_left_alone(log_file):
    """A handler someone else installed must not be removed or duplicated."""
    root = logging.getLogger()

    class _Foreign(logging.Handler):
        def emit(self, record):
            pass

    foreign = _Foreign()
    root.addHandler(foreign)
    try:
        setup_logging()
        setup_logging()
        assert root.handlers.count(foreign) == 1
    finally:
        root.removeHandler(foreign)


# --- Requirement 7: rotation configuration is unchanged ----------------------
def test_rotating_file_handler_keeps_the_historical_settings(log_file):
    setup_logging()

    file_handler = next(h for h in _app_logger().handlers
                        if isinstance(h, RotatingFileHandler))
    assert file_handler.baseFilename == str(log_file.resolve())
    assert file_handler.maxBytes == 10 * 1024 * 1024
    assert file_handler.backupCount == 3
    assert file_handler.encoding.lower() == "utf-8"
    assert file_handler.formatter._fmt == (
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    rollover = MagicMock(side_effect=file_handler.doRollover)
    with patch.object(file_handler, "shouldRollover", return_value=True), \
            patch.object(file_handler, "doRollover", rollover):
        file_handler.emit(logging.LogRecord(
            "app.ui.test", logging.INFO, __file__, 1, "rotate-probe", (), None))
    rollover.assert_called_once()


# --- Requirement 8: the DeepSeek usage line lands in the real log file -------
def test_deepseek_usage_record_is_written_to_the_file(log_file):
    setup_logging()
    secret = "sk-fix2-should-never-be-logged"
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "choices": [{"message": {"role": "assistant",
                                 "content": '{"ok": true}'},
                     "finish_reason": "length"}],
        # Reasoning below the Fix-3 exhaustion threshold: a genuine
        # mid-answer cut, so the record carries the plain ``truncated``.
        "usage": {"prompt_tokens": 2937, "completion_tokens": 8000,
                  "completion_tokens_details": {"reasoning_tokens": 2000}}}
    with patch.object(deepseek_provider.importlib, "import_module",
                      side_effect=ModuleNotFoundError("openai")):
        provider = deepseek_provider.DeepSeekProvider(api_key=secret)
    with patch.object(deepseek_provider.requests, "post",
                      return_value=response):
        result = provider.chat("deepseek-flash", "PROMPT-BODY",
                               max_tokens=8000, temperature=0.2)
    assert result["error"] == "truncated"

    text = log_file.read_text(encoding="utf-8")
    usage = [line for line in text.splitlines()
             if "DeepSeek chat usage:" in line]
    assert len(usage) == 1
    for part in ("model=deepseek-flash", "finish_reason=length",
                 "success=False", "max_tokens=8000", "prompt_tokens=2937",
                 "completion_tokens=8000", "reasoning_tokens=2000",
                 "transport=http", "http_status=200",
                 "error=truncated"):
        assert part in usage[0]
    assert "PROMPT-BODY" not in text
    assert secret not in text
