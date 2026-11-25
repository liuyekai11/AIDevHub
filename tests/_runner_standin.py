"""Stand-ins for the execution layer's two collaborators (Task F4-B2-A).

B2-A ships no process creation, so the execution paths are proven against
these fakes: a launcher that records what it was asked to run and answers
with a scripted result (or timeout/cancel), and an identity checker whose
verdict — and git configuration audit — a test sets directly.

The launcher is a real implementation of the same method
:class:`app.projects.command_runs.service.CommandRunService` calls
(``launch_supported`` and ``launch``); the service receives it through its
``launcher=`` parameter, which is the only seam a test needs.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from app.projects.command_runs.identity import (
    STATE_PROVEN, STATE_UNPROVEN, FileIdentity, IdentityReport,
)
from app.projects.command_runs.launcher import RawResult
from app.projects.command_runs.models import RUN_DONE

#: Where the stand-in says the executable lives.
FAKE_EXECUTABLE = r"D:\work\demo\.venv\Scripts\python.exe"


def proven_report(executable: str = "git", cwd: str = ".",
                  *, device: int = 1, inode: int = 2, size: int = 3,
                  sha256: str = "a" * 64) -> IdentityReport:
    return IdentityReport(
        executable=executable, cwd=cwd, executable_state=STATE_PROVEN,
        cwd_state=STATE_PROVEN,
        executable_identity=FileIdentity(path=executable, device=device,
                                         inode=inode, size=size,
                                         sha256=sha256))


def unproven_report(executable: str = "git", cwd: str = ".",
                    code: str = "command_identity_unproven") -> IdentityReport:
    return IdentityReport(
        executable=executable, cwd=cwd, executable_state=STATE_UNPROVEN,
        cwd_state=STATE_PROVEN, codes=(code,))


# ----------------------------------------------------------------------
# Identity
# ----------------------------------------------------------------------
class FakeIdentity:
    """An identity checker whose answers a test controls.

    ``strict_identity`` is a class attribute like the real checker's;
    a test may turn it off on the instance to model B1's behaviour.

    * :meth:`inspect` answers ``current`` (default: proven) unless a
      per-call script (``script``) or a one-shot change (``change_to``)
      says otherwise;
    * :meth:`inspect_sequence` hands out reports in order, then repeats
      the last one;
    * ``config_reasons`` is what the git configuration audit answers;
      setting ``config_raises`` makes the audit raise instead.
    """

    strict_identity = True

    def __init__(self, *, current: Optional[IdentityReport] = None,
                 config_reasons: Sequence[str] = (),
                 resolves: Optional[Dict[str, Optional[str]]] = None,
                 config_raises: bool = False) -> None:
        self.current = current or proven_report()
        self.config_reasons = tuple(config_reasons)
        self.config_raises = config_raises
        self._resolves = dict(resolves or {})
        self._sequence: List[IdentityReport] = []
        self.inspect_calls: List[Tuple[str, str, str]] = []
        self.config_calls: List[Optional[str]] = []

    # -- configuration -------------------------------------------------
    def set_current(self, report: IdentityReport) -> None:
        self.current = report

    def inspect_sequence(self, *reports: IdentityReport) -> None:
        self._sequence = list(reports)

    def with_config(self, *reasons: str) -> "FakeIdentity":
        self.config_reasons = tuple(reasons)
        return self

    # -- interface -----------------------------------------------------
    def resolve_executable(self, key: str,
                           project_root: Optional[str]) -> Optional[str]:
        return self._resolves.get(key, FAKE_EXECUTABLE)

    def inspect(self, executable: str, *, project_root: str,
                cwd: str) -> IdentityReport:
        self.inspect_calls.append((executable, project_root, cwd))
        if self._sequence:
            report = self._sequence.pop(0) if len(self._sequence) > 1 \
                else self._sequence[0]
        else:
            report = self.current
        return IdentityReport(
            executable=executable or report.executable,
            cwd=cwd or report.cwd,
            executable_state=report.executable_state,
            cwd_state=report.cwd_state,
            executable_identity=report.executable_identity,
            codes=report.codes, notes=report.notes)

    def git_config_unsafe(self, project_root: Optional[str]
                          ) -> Tuple[str, ...]:
        self.config_calls.append(project_root)
        if self.config_raises:
            raise RuntimeError("config read failed")
        return self.config_reasons


# ----------------------------------------------------------------------
# Launcher
# ----------------------------------------------------------------------
class FakeHandle:
    """One in-flight fake run: waits, observes cancellation, answers.

    ``polled`` records every ``poll()`` call so a test can tell that the
    service reached the launcher rather than a guard.
    """

    def __init__(self, result: RawResult, *,
                 wait_seconds: float = 0.0,
                 cancel_event: Optional[threading.Event] = None,
                 on_cancel: Optional[RawResult] = None,
                 raises: Optional[BaseException] = None) -> None:
        self._result = result
        self._wait_seconds = max(0.0, float(wait_seconds))
        self._cancel_event = cancel_event
        self._on_cancel = on_cancel
        self._raises = raises
        self.cancelled = False
        self.polled = 0

    def wait(self) -> RawResult:
        if self._raises is not None:
            raise self._raises
        deadline = time.monotonic() + self._wait_seconds
        while time.monotonic() < deadline:
            if self._cancel_event is not None and self._cancel_event.is_set():
                self.cancelled = True
                if self._on_cancel is not None:
                    return self._on_cancel
            time.sleep(0.001)
        if self._cancel_event is not None and self._cancel_event.is_set():
            self.cancelled = True
            if self._on_cancel is not None:
                return self._on_cancel
        return self._result

    def cancel(self) -> None:
        self.cancelled = True
        if self._cancel_event is not None:
            self._cancel_event.set()

    def poll(self) -> Optional[int]:
        self.polled += 1
        return self._result.exit_code


class FakeLauncher:
    """A launcher that records calls and answers with scripted results.

    ``supported`` is what :meth:`launch_supported` answers (``True`` by
    default so the stand-in exercises the full start path). ``result`` is
    what :meth:`launch` returns; ``raises`` makes it raise instead;
    ``on_launch`` is a hook the test may use (e.g. to cancel from another
    thread once the run is in flight).
    """

    def __init__(self, *, supported: bool = True,
                 result: Optional[RawResult] = None,
                 raises: Optional[BaseException] = None,
                 wait_seconds: float = 0.0,
                 on_cancel: Optional[RawResult] = None,
                 on_launch: Optional[Callable[["FakeLauncher"], None]] = None,
                 ) -> None:
        self.supported = supported
        self.result = result or RawResult(status=RUN_DONE, exit_code=0,
                                          stdout_tail="ok")
        self.raises = raises
        self.wait_seconds = wait_seconds
        self.on_cancel = on_cancel
        self.on_launch = on_launch
        self.calls: List[dict] = []
        self.handles: List[FakeHandle] = []
        self.support_calls = 0

    def launch_supported(self) -> bool:
        self.support_calls += 1
        return self.supported

    def launch(self, *, executable: str, argv: Sequence[str], cwd: str,
               env: Dict[str, str], timeout_seconds: float,
               cancel_event: threading.Event) -> FakeHandle:
        record = {
            "executable": executable, "argv": tuple(argv), "cwd": cwd,
            "env": dict(env), "timeout_seconds": timeout_seconds,
            "cancel_event": cancel_event,
        }
        self.calls.append(record)
        if self.raises is not None:
            raise self.raises
        handle = FakeHandle(
            self.result, wait_seconds=self.wait_seconds,
            cancel_event=cancel_event, on_cancel=self.on_cancel)
        self.handles.append(handle)
        if self.on_launch is not None:
            self.on_launch(self)
        return handle


__all__ = [
    "FAKE_EXECUTABLE", "FakeHandle", "FakeIdentity", "FakeLauncher",
    "proven_report", "unproven_report",
]
