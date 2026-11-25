"""The single place a process is created (B2-A skeleton, B2-B wiring).

Task F4-B2-A/B. This module exists so that *exactly one* file in the
project mentions process creation, and so that every other module (the
runner, the service, the tests) talks to a launcher — never to
``subprocess`` directly. In B2-B the module is wired end to end, but a
process is still created **only** when both gates of
:func:`launch_supported` open:

* :data:`REAL_LAUNCH_ENABLED` is ``True`` (B2-B flipped it after the
  phase was approved), **and**
* :func:`host_supports_launch` answers ``True`` — POSIX with a new
  session, ``os.killpg`` and ``start_new_session``. The Windows path
  still returns ``False`` unconditionally at the probe level: a child's
  whole tree cannot be terminated there without ``taskkill /T /F``
  (refused by decision 6), so Windows keeps refusing and creates no
  process.

When the gates open, the default launcher builds the POSIX factory
(:func:`make_posix_factory`) and a timeout or a cancel terminates the
child's whole process group through :func:`kill_process_group`. When
they do not, :meth:`Launcher.launch` raises :class:`LaunchUnavailable`
before any factory is consulted; a process can also be injected
(``process_factory=``), which is how the tests exercise the watchdog, the
stream readers and the cancellation logic without the OS.

Environment policy lives in :mod:`.runner`; this module receives an
already-built environment and passes it through unchanged.

The run machinery has always been unit-tested here against a fake
process: a wait loop in 50 ms steps, a shared cancel event, two reader
threads (so a full pipe cannot deadlock the child), a per-stream cap with
a kept tail, and a timeout that asks the handle to terminate. B2-B added
the production factory, the group kill it uses on timeout and cancel, and
the gate flip above.
"""
from __future__ import annotations

import os
import subprocess            # the POSIX factory and its DEVNULL/PIPE flags
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol, Sequence

from .models import (
    MAX_STREAM_BYTES, MAX_STREAM_TAIL_BYTES, RUN_CANCELLED, RUN_DONE,
    RUN_FAILED, RUN_TIMEOUT,
)

#: B2-B: the build half of the gate is open. A process is still created
#: only on a host :func:`host_supports_launch` can prove (POSIX); Windows
#: continues to refuse before any factory is consulted.
REAL_LAUNCH_ENABLED = True

#: How often the wait loop looks at cancellation, the timeout and exit.
POLL_SECONDS = 0.05

#: Kept for the deterministic tests: the wait loop calls this many
#: iterations at most between two observable states.
STREAM_CHUNK_BYTES = 65536


# ----------------------------------------------------------------------
# Results and handles
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RawResult:
    """What one launch produced, before it becomes a ``RunOutcome``."""

    status: str
    exit_code: Optional[int] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    elapsed_ms: int = 0
    code: str = ""
    message: str = ""


class LaunchUnavailable(Exception):
    """This host does not (or this build does not) run processes."""

    def __init__(self, message: str = "real execution is unavailable",
                 *, code: str = "command_launch_unavailable") -> None:
        super().__init__(message)
        self.code = code


class LauncherHandle(Protocol):
    """One in-flight execution, as the launcher sees it."""

    def wait(self) -> RawResult:
        """Block until the process ends, times out or is cancelled."""
        ...

    def cancel(self) -> None:
        """Ask the wait loop to end the process early."""
        ...

    def poll(self) -> Optional[int]:
        """The exit code when the process has ended, else ``None``."""
        ...


class ProcessHandle(Protocol):
    """The subset of ``subprocess.Popen`` a real handle would wrap."""

    stdout: object
    stderr: object

    def poll(self) -> Optional[int]: ...

    def wait(self, timeout: Optional[float] = None) -> int: ...

    def kill(self) -> None: ...


ProcessFactory = Callable[..., ProcessHandle]


def launch_supported() -> bool:
    """Whether this build/host may create a real process.

    Two independent gates, both must open:

    * :func:`host_supports_launch` — what the operating system can prove
      (POSIX: a new session/process group; Windows: never, in this phase);
    * :data:`REAL_LAUNCH_ENABLED` — the build-phase switch, ``True`` from
      B2-B on; the host probe still decides which hosts may launch.

    The answer is cached after the first call; a probe is read-only.
    """
    global _SUPPORTED
    if _SUPPORTED is None:
        _SUPPORTED = bool(REAL_LAUNCH_ENABLED and host_supports_launch())
    return _SUPPORTED


_SUPPORTED: Optional[bool] = None


def host_supports_launch() -> bool:
    """The host half of the gate (see :func:`launch_supported`)."""
    if os.name == "nt":
        # Windows: a child's whole tree cannot be terminated without
        # ``taskkill /T /F`` (refused by decision) and the identity of an
        # app-execution-alias candidate cannot be proven. Refusal is the
        # design, not a gap.
        return False
    return _posix_launch_supported()


def _posix_launch_supported() -> bool:
    if not hasattr(os, "posix_spawn") or not hasattr(os, "killpg"):
        return False
    try:
        import inspect
        source = inspect.signature(subprocess.Popen).parameters
    except (TypeError, ValueError):          # pragma: no cover - exotic
        return False
    return "start_new_session" in source


def reset_probe_cache() -> None:
    """Forget the cached probe (tests only; the probe is read-only)."""
    global _SUPPORTED
    _SUPPORTED = None


# ----------------------------------------------------------------------
# Output capture
# ----------------------------------------------------------------------
class _Tail:
    """A bounded capture: count everything, keep only the last N bytes."""

    def __init__(self, limit: int = MAX_STREAM_TAIL_BYTES) -> None:
        self._limit = int(limit)
        self._buffer = bytearray()
        self.total = 0

    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        self.total += len(chunk)
        self._buffer.extend(chunk)
        if len(self._buffer) > self._limit:
            del self._buffer[:-self._limit]

    @property
    def truncated(self) -> bool:
        return self.total > MAX_STREAM_BYTES

    def text(self) -> str:
        return bytes(self._buffer).decode("utf-8", "replace")


def _read_stream(stream, tail: _Tail, stop: threading.Event) -> None:
    """Drain one pipe into ``tail`` until EOF or the cap is reached.

    The reader stops *reading* once more than ``MAX_STREAM_BYTES`` arrived
    — the process is not signalled; it finishes (or is timed out) on its
    own, and the result is marked truncated.
    """
    if stream is None:
        return
    try:
        while not stop.is_set():
            chunk = stream.read(STREAM_CHUNK_BYTES)
            if not chunk:
                return
            tail.feed(chunk)
            if tail.total > MAX_STREAM_BYTES:
                return
    except (OSError, ValueError):
        return
    finally:
        stop.set()          # one reader ending is enough to stop the other


# ----------------------------------------------------------------------
# The handle over an injected process
# ----------------------------------------------------------------------
class _GuardedHandle:
    """Run one injected process under the timeout/cancel/capture rules.

    Constructed with the process already created (the factory's job), so
    this class itself contains no process creation: it polls, reads,
    kills on timeout and reaps via ``wait``.
    """

    def __init__(self, process: ProcessHandle, *,
                 timeout_seconds: float,
                 cancel_event: threading.Event,
                 on_start: Optional[Callable[[], None]] = None,
                 on_force_kill: Optional[Callable[[object], None]] = None,
                 poll_seconds: float = POLL_SECONDS) -> None:
        self._process = process
        self._timeout = max(0.0, float(timeout_seconds))
        self._cancel = cancel_event
        self._poll_seconds = max(0.001, float(poll_seconds))
        self._on_force_kill = on_force_kill or (lambda proc: proc.kill())
        self._result: Optional[RawResult] = None
        self._stdout = _Tail()
        self._stderr = _Tail()
        self._readers: List[threading.Thread] = []
        self._cancelled_once = False
        if on_start is not None:
            on_start()

    # -- reading -------------------------------------------------------
    def _start_readers(self) -> threading.Event:
        stop = threading.Event()
        for stream, tail in ((getattr(self._process, "stdout", None),
                              self._stdout),
                             (getattr(self._process, "stderr", None),
                              self._stderr)):
            if stream is None:
                continue
            thread = threading.Thread(
                target=_read_stream, args=(stream, tail, stop),
                name="command-stream-reader", daemon=True)
            thread.start()
            self._readers.append(thread)
        return stop

    def _join_readers(self, limit: float = 1.0) -> None:
        deadline = time.monotonic() + limit
        for thread in self._readers:
            thread.join(max(0.0, deadline - time.monotonic()))

    # -- protocol ------------------------------------------------------
    def poll(self) -> Optional[int]:
        return self._process.poll()

    def cancel(self) -> None:
        self._cancelled_once = True
        self._cancel.set()

    def wait(self) -> RawResult:
        if self._result is not None:
            return self._result
        started = time.monotonic()
        stop = self._start_readers()
        status = RUN_DONE
        exit_code: Optional[int] = None
        message = ""
        try:
            deadline = started + self._timeout
            while True:
                code = self._process.poll()
                if code is not None:
                    exit_code = int(code)
                    break
                if self._cancel.is_set():
                    status = RUN_CANCELLED
                    message = "the run was cancelled"
                    break
                if time.monotonic() >= deadline:
                    status = RUN_TIMEOUT
                    message = "the run exceeded its timeout"
                    break
                time.sleep(self._poll_seconds)
            if status in (RUN_CANCELLED, RUN_TIMEOUT):
                self._on_force_kill(self._process)
                exit_code = self._reap()
        except (OSError, ValueError) as error:
            status = RUN_FAILED
            message = f"the process failed: {type(error).__name__}"
            exit_code = self._reap()
        finally:
            stop.set()
            self._join_readers()
        elapsed = int((time.monotonic() - started) * 1000)
        self._result = RawResult(
            status=status, exit_code=exit_code,
            stdout_tail=self._stdout.text(), stderr_tail=self._stderr.text(),
            stdout_truncated=self._stdout.truncated,
            stderr_truncated=self._stderr.truncated,
            elapsed_ms=elapsed, message=message)
        return self._result

    def _reap(self) -> Optional[int]:
        try:
            return int(self._process.wait(timeout=5))
        except (OSError, ValueError, TypeError):
            return None
        except Exception:                    # subprocess.TimeoutExpired
            try:
                self._process.kill()
                return int(self._process.wait(timeout=5))
            except Exception:                # noqa: BLE001 - reaped later
                return None


# ----------------------------------------------------------------------
# The launcher
# ----------------------------------------------------------------------
class Launcher:
    """Launch one process, or refuse and say why.

    A process enters this module in exactly one of two ways:

    * the **default** production path, taken only when
      :func:`launch_supported` is ``True``: the POSIX factory from
      :func:`make_posix_factory` creates the child in its own session,
      and a timeout or cancel terminates that whole group through
      :func:`kill_process_group`;
    * an **injected** factory (``process_factory=``), used by tests and
      by the stand-ins to exercise the watchdog, the readers and the
      cancellation without the OS.

    When :func:`launch_supported` is ``False`` :meth:`launch` refuses
    before either path is consulted, so an injected factory can never
    smuggle a process onto an unsupported host.
    """

    def __init__(self, *, process_factory: Optional[ProcessFactory] = None,
                 supported: Optional[Callable[[], bool]] = None
                 ) -> None:
        self._injected = process_factory
        self._supported = supported or launch_supported

    def launch_supported(self) -> bool:
        return bool(self._supported())

    def build_argv(self, executable: str,
                   argv: Sequence[str]) -> List[str]:
        """The exact argument vector: the program first, then its own."""
        return [str(executable)] + [str(item) for item in argv]

    def _factory_for(self):
        """The factory and whether a kill must cover its process group."""
        if self._injected is not None:
            return self._injected, False
        if _posix_launch_supported():
            return make_posix_factory(), True
        return None, False

    def launch(self, *, executable: str, argv: Sequence[str], cwd: str,
               env: Dict[str, str], timeout_seconds: float,
               cancel_event: threading.Event,
               ) -> _GuardedHandle:
        """Start one process and return its handle.

        Raises :class:`LaunchUnavailable` when this host may not launch
        (the gate is checked first, whatever factory was configured) or
        when no factory can be built for this host.
        """
        if not self.launch_supported():
            raise LaunchUnavailable(
                "real process execution is unavailable on this host")
        factory, group_kill = self._factory_for()
        if factory is None:
            raise LaunchUnavailable(
                "no process factory is configured", code="command_process_failed")
        process = factory(
            self.build_argv(executable, argv), cwd=cwd, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, shell=False)
        return _GuardedHandle(
            process, timeout_seconds=timeout_seconds,
            cancel_event=cancel_event,
            on_force_kill=kill_process_group if group_kill else None)


def make_posix_factory(*, session: bool = True) -> ProcessFactory:
    """The production factory: a child in a new session (its own group).

    ``start_new_session=True`` makes the child a process-group leader, so
    :func:`kill_process_group` can signal everything it started.
    Constructed only on a host :func:`_posix_launch_supported` accepted;
    no ``shell`` and no ``os.system`` — the argv list is passed through
    exactly as built.

    ``session=False`` exists for the host probe (B2-B smoke): it makes the
    same process *without* the session guarantee, so the smoke can show
    the raw gate matters, not merely the switch. It is never passed by
    the production path.
    """
    def factory(args, **kwargs):
        if os.name == "nt":                      # pragma: no cover
            raise LaunchUnavailable("POSIX factory on Windows")
        if session:
            kwargs.setdefault("start_new_session", True)
        kwargs.setdefault("close_fds", True)
        return subprocess.Popen(args, **kwargs)
    return factory


def kill_process_group(process: ProcessHandle) -> None:
    """Terminate a POSIX child's whole group; fall back to the child.

    Uses the process group created by ``start_new_session=True``. On a
    host without it (or after the group is gone) this degrades to
    ``Popen.kill()`` and the record says only the child was signalled —
    never that a tree was terminated. Never calls ``taskkill``.
    """
    if os.name == "nt":                          # pragma: no cover
        process.kill()
        return
    pid = getattr(process, "pid", None)
    if pid and hasattr(os, "killpg"):
        try:
            os.killpg(os.getpgid(pid), 9)
            return
        except (OSError, ProcessLookupError):
            pass
    try:
        process.kill()
    except OSError:                              # pragma: no cover
        pass


__all__ = [
    "LaunchUnavailable", "Launcher", "LauncherHandle", "POLL_SECONDS",
    "ProcessFactory", "ProcessHandle", "REAL_LAUNCH_ENABLED", "RawResult",
    "STREAM_CHUNK_BYTES", "host_supports_launch", "kill_process_group",
    "launch_supported", "make_posix_factory", "reset_probe_cache",
]
