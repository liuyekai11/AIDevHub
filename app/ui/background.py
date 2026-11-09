"""Background execution for the GUI (GUI-1).

Long operations (scanning, Git analysis, stack detection, an AI call) must
not run on the Qt event loop. :class:`BackgroundTask` wraps one callable in a
``QRunnable`` and reports back on the GUI thread through a ``QObject``
carrying two signals.

Guarantees:

* ``run`` is guarded by a lock, so a task the thread pool started right
  before the window closed can never touch the window's widgets after
  :meth:`BackgroundTask.cancel` — it returns without calling the callable.
* ``cancel`` is set below the *window*, not per task: closing the window
  cancels everything it started, including tasks queued in the pool.
* The result signal carries either the callable's return value or the
  original exception; the page decides how to present it. Nothing is
  swallowed, so an exception in the background never kills the process —
  it arrives as a value.
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRunnable, Signal

logger = logging.getLogger(__name__)

#: Set when the window closes; every task started from it observes it.
_SHUTDOWN = threading.Event()


def stop_all() -> None:
    """Cancel every background task of the closing window."""
    _SHUTDOWN.set()


def reset_all() -> None:
    """Re-arm background work (used by tests and by a re-opened window)."""
    _SHUTDOWN.clear()


def is_stopping() -> bool:
    return _SHUTDOWN.is_set()


class TaskSignals(QObject):
    """Signals emitted from a worker thread; Qt delivers them queued."""

    completed = Signal(object)
    failed = Signal(object)


class BackgroundTask(QRunnable):
    """Run ``work()`` in the thread pool and report its outcome."""

    def __init__(self, work: Callable[[], Any], *,
                 cancel_event: Optional[threading.Event] = None) -> None:
        super().__init__()
        self.signals = TaskSignals()
        self._work = work
        self._cancel = cancel_event or _SHUTDOWN
        self._lock = threading.Lock()
        self._finished = False

    def cancel(self) -> None:
        """Prevent the callable from starting (or stop a late start)."""
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def finished(self) -> bool:
        return self._finished

    def run(self) -> None:  # noqa: D401 - QRunnable entry point
        with self._lock:
            if self._cancel.is_set():
                return
            self._finished = True
            try:
                outcome = self._work()
            except Exception as error:  # noqa: BLE001 - reported, not raised
                if self._cancel.is_set():
                    return
                logger.warning("Background task failed: %s",
                               type(error).__name__)
                self.signals.failed.emit(error)
                return
        if not self._cancel.is_set():
            self.signals.completed.emit(outcome)


__all__ = ["BackgroundTask", "TaskSignals", "is_stopping", "reset_all",
           "stop_all"]
