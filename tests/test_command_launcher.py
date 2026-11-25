"""The launcher after the B2-B switch (Task F4-B2-B §5.1, §5.4-5, D4).

Evidence in three groups:

* **host-independent**: the gate is build switch *and* host probe, an
  unsupported host refuses before any factory is consulted (injection
  cannot smuggle a process in), an injected factory runs only when the
  gate is open, and a timeout / cancel ends through the group kill rather
  than a lone ``kill``. These run everywhere, including the developer's
  Windows host, and start no process there.
* **POSIX-only**: a real ``git --version`` through the production
  launcher and a real child signalled by ``kill_process_group``. Skipped
  on Windows, where they are recorded as "not verified" (D4).
* **real timeout**: never run as a real process. The 30-second child
  only shows the elapsed-time contract, and it still runs on POSIX only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading

import pytest

from app.projects.command_runs import launcher as launcher_mod
from app.projects.command_runs.launcher import (
    REAL_LAUNCH_ENABLED, LaunchUnavailable, Launcher, RawResult,
    make_posix_factory,
)
from app.projects.command_runs.models import (
    RUN_CANCELLED, RUN_DONE, RUN_FAILED, RUN_TIMEOUT,
)

IS_WINDOWS = os.name == "nt"
POSIX_ONLY = pytest.mark.skipif(IS_WINDOWS, reason="POSIX-only smoke (D4)")


class RecordingProcess:
    """A fake process: records kills, ends when told or on a short timer."""

    def __init__(self, *, exit_after: float = 0.0) -> None:
        self.stdout = None
        self.stderr = None
        self.pid = os.getpid()
        self.kills = 0
        self.waits = 0
        self._exit_after = exit_after
        self._started = __import__("time").monotonic()

    def poll(self):
        import time
        return 0 if time.monotonic() - self._started >= self._exit_after \
            else None

    def wait(self, timeout=None):
        self.waits += 1
        return 0

    def kill(self):
        self.kills += 1


# ======================================================================
# The gate (§5.4-5) — runs on every host, starts no process
# ======================================================================
def test_the_build_switch_is_open_in_b2_b():
    assert REAL_LAUNCH_ENABLED is True


def test_the_gate_is_build_switch_and_host_probe(monkeypatch):
    monkeypatch.setattr(launcher_mod, "REAL_LAUNCH_ENABLED", True)
    monkeypatch.setattr(launcher_mod, "host_supports_launch", lambda: True)
    launcher_mod.reset_probe_cache()
    assert launcher_mod.launch_supported() is True
    monkeypatch.setattr(launcher_mod, "host_supports_launch", lambda: False)
    launcher_mod.reset_probe_cache()
    assert launcher_mod.launch_supported() is False
    monkeypatch.setattr(launcher_mod, "REAL_LAUNCH_ENABLED", False)
    monkeypatch.setattr(launcher_mod, "host_supports_launch", lambda: True)
    launcher_mod.reset_probe_cache()
    assert launcher_mod.launch_supported() is False
    launcher_mod.reset_probe_cache()


def test_windows_still_fails_the_host_probe():
    if not IS_WINDOWS:
        pytest.skip("Windows probe")
    assert launcher_mod.host_supports_launch() is False


def test_windows_creates_no_process_through_the_default_launcher():
    """§5.4-5: on Windows the gate refuses and no factory is consulted."""
    if not IS_WINDOWS:
        pytest.skip("Windows refusal path")
    calls = []

    def factory(*args, **kwargs):            # would create a process
        calls.append(args)
        return RecordingProcess()

    launcher = Launcher(process_factory=factory)
    assert launcher.launch_supported() is False
    with pytest.raises(LaunchUnavailable) as raised:
        launcher.launch(executable="git", argv=["--version"], cwd=".",
                        env={}, timeout_seconds=5,
                        cancel_event=threading.Event())
    assert raised.value.code == "command_launch_unavailable"
    assert calls == []


def test_an_unsupported_host_refuses_even_with_a_factory():
    """Injection cannot bypass the gate: not even on a POSIX host."""
    calls = []
    launcher = Launcher(process_factory=lambda *a, **k: calls.append(a),
                        supported=lambda: False)
    with pytest.raises(LaunchUnavailable):
        launcher.launch(executable="git", argv=["--version"], cwd=".",
                        env={}, timeout_seconds=5,
                        cancel_event=threading.Event())
    assert calls == []


def test_an_injected_factory_is_used_only_when_supported():
    calls = []

    def factory(args, **kwargs):
        calls.append((args, kwargs))
        return RecordingProcess()

    launcher = Launcher(process_factory=factory, supported=lambda: True)
    handle = launcher.launch(executable="/bin/git", argv=["--version"],
                             cwd=".", env={"X": "1"}, timeout_seconds=5,
                             cancel_event=threading.Event())
    result = handle.wait()
    assert result.status == RUN_DONE
    assert calls[0][0] == ["/bin/git", "--version"]
    assert calls[0][1]["shell"] is False
    assert calls[0][1]["stdin"] is subprocess.DEVNULL


def test_the_posix_factory_refuses_on_windows():
    if not IS_WINDOWS:
        pytest.skip("Windows guard")
    with pytest.raises(LaunchUnavailable):
        make_posix_factory()(["git", "--version"])


def test_the_only_process_creation_site_is_this_module():
    """Architecture: no Popen / os.system outside the launcher.

    Scans the whole ``app`` tree (the rule is repository-wide).
    ``launcher.py`` is the one allowed process-creation site and must
    contain no ``shell=True`` / ``os.system``. ``git_analyzer.py`` is a
    pre-existing, tracked F2 module that runs a whitelisted ``git``
    through ``subprocess.run(shell=False)``; it is outside this phase's
    scope (listed as a known item in ``F4_B2_REPORT.md``) and is checked
    only for ``shell=True`` here — it is not to be refactored in B2.
    """
    package = os.path.dirname(os.path.abspath(launcher_mod.__file__))
    app_root = os.path.dirname(os.path.dirname(package))
    pre_existing = {os.path.join(app_root, "projects", "git_analyzer.py")}
    offenders = []
    for folder, dirs, files in os.walk(app_root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8") as stream:
                text = stream.read()
            if "shell=True" in text or "os.system(" in text:
                offenders.append(path)
                continue
            if path == launcher_mod.__file__ or path in pre_existing:
                continue
            if "subprocess.Popen(" in text or "subprocess.run(" in text:
                offenders.append(path)
    assert offenders == []


# ======================================================================
# Timeout / cancel end through the group kill (no real process)
# ======================================================================
def test_a_timeout_calls_the_configured_group_kill():
    process = RecordingProcess(exit_after=3600)
    killed = []
    from app.projects.command_runs.launcher import _GuardedHandle
    handle = _GuardedHandle(process, timeout_seconds=0.05,
                            cancel_event=threading.Event(),
                            on_force_kill=lambda p: killed.append(p),
                            poll_seconds=0.005)
    result = handle.wait()
    assert result.status == RUN_TIMEOUT
    assert killed == [process]
    assert process.kills == 0                # the group kill replaced kill


def test_a_cancel_calls_the_configured_group_kill():
    process = RecordingProcess(exit_after=3600)
    cancel = threading.Event()
    killed = []
    from app.projects.command_runs.launcher import _GuardedHandle
    handle = _GuardedHandle(process, timeout_seconds=60,
                            cancel_event=cancel,
                            on_force_kill=lambda p: killed.append(p),
                            poll_seconds=0.005)
    threading.Timer(0.02, cancel.set).start()
    result = handle.wait()
    assert result.status == RUN_CANCELLED
    assert killed == [process]


def test_without_a_group_kill_the_default_stays_process_kill():
    process = RecordingProcess(exit_after=3600)
    from app.projects.command_runs.launcher import _GuardedHandle
    handle = _GuardedHandle(process, timeout_seconds=0.05,
                            cancel_event=threading.Event(),
                            poll_seconds=0.005)
    assert handle.wait().status == RUN_TIMEOUT
    assert process.kills == 1


# ======================================================================
# POSIX real launches (skipped on Windows; D4 records them unverified)
# ======================================================================
@pytest.mark.skipif(IS_WINDOWS or not launcher_mod.launch_supported(),
                    reason="POSIX-only smoke (D4)")
def test_a_real_git_version_through_the_production_launcher():
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not installed")
    result = Launcher().launch(
        executable=git, argv=["--version"], cwd=os.getcwd(),
        env={"PATH": os.environ.get("PATH", ""), "GIT_TERMINAL_PROMPT": "0"},
        timeout_seconds=30, cancel_event=threading.Event()).wait()
    assert result.status == RUN_DONE, result
    assert result.exit_code == 0
    assert result.stdout_tail.startswith("git version")


@pytest.mark.skipif(IS_WINDOWS or not launcher_mod.launch_supported(),
                    reason="POSIX-only smoke (D4)")
def test_a_real_run_is_killed_on_timeout():
    if not os.path.exists("/bin/sh"):
        pytest.skip("no /bin/sh")
    result = Launcher().launch(
        executable="/bin/sh", argv=["-c", "sleep 30"], cwd=os.getcwd(),
        env={"PATH": os.environ.get("PATH", "")},
        timeout_seconds=0.5, cancel_event=threading.Event()).wait()
    assert result.status == RUN_TIMEOUT
    assert result.elapsed_ms < 5000


def test_an_unsupported_posix_host_refuses_without_a_factory(monkeypatch):
    """When the gate is shut, the production launcher refuses first."""
    if IS_WINDOWS:
        pytest.skip("POSIX factory path")
    monkeypatch.setattr(launcher_mod, "host_supports_launch", lambda: False)
    launcher = Launcher(supported=lambda: True)
    with pytest.raises(LaunchUnavailable):
        launcher.launch(executable="/bin/true", argv=[], cwd=".",
                        env={}, timeout_seconds=5,
                        cancel_event=threading.Event())


def test_raw_result_fields_are_stable():
    """Guard: the record vocabulary the service maps from."""
    result = RawResult(status=RUN_FAILED, code="x")
    assert (result.exit_code, result.elapsed_ms, result.stdout_tail) \
        == (None, 0, "")
