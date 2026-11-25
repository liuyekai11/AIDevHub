"""The production wiring of the execution layer (Task F4-B2-B).

Until this module every piece of the executor existed and was proven in
isolation, and the application built none of it: a :class:`~.service.
CommandRunService` created by the GUI got ``UnprovenIdentity`` plus the
default launcher, and so *every* plan stopped at ``command_identity_
unproven`` before a run — correct, but nothing could ever run. This module
is the one place the production collaborators are chosen, so the gate
keeps exactly two outcomes:

* where the host can be proven (POSIX, see
  :func:`~.launcher.launch_supported`): :class:`~.identity_default.
  SystemIdentity` proves the executable and the working directory, and
  the default launcher runs the command;
* everywhere else (Windows in this phase): :class:`LauncherProbe` refuses
  on the **launch** gate — a stable ``command_launch_unavailable`` naming
  the real reason — instead of letting the user reach the end of the
  confirm/authorize flow only to be told "the executable cannot be
  proven". It refuses at authorization *and*, should a plan be authorized
  despite it, at start. It never proves anything it cannot prove.

What this module deliberately does **not** do: it does not loosen
identity checking on Windows. A real Windows launch stays refused
(decision 6); the probe only changes *which stable code* says so.

Data lives beside the application config as two files: the run history
(:class:`~.history.RunHistoryStore`) and nothing else. Plans themselves
stay in memory — they are a session intent, not a record.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

from .identity import (
    CODE_CHECK_UNAVAILABLE, CODE_IDENTITY_UNPROVEN, STATE_PROVEN,
    STATE_UNPROVEN, IdentityReport,
)
from .identity_default import SystemIdentity
from .launcher import Launcher, host_supports_launch, launch_supported

logger = logging.getLogger(__name__)

#: The stable reason a host that cannot launch reports, in words a user
#: can act on. Kept beside the code so a test can assert the pairing.
WINDOWS_UNSUPPORTED_NOTE = (
    "real command execution is not enabled on this host: a Windows child "
    "process cannot be terminated as a whole tree here, so the launch is "
    "refused by design")


class LauncherProbe:
    """Refuse at the launch gate when this host may not run a command.

    Implements :class:`~.identity.IdentityChecker` without proving
    anything: :meth:`inspect` reports ``unproven`` with
    :data:`~.identity.CODE_IDENTITY_UNPROVEN`, and the service's launch
    gate then answers ``command_launch_unavailable`` with
    :data:`WINDOWS_UNSUPPORTED_NOTE`. ``strict_identity`` is ``False`` so
    an inspection is recorded, not enforced — the enforcement is the
    launcher's, which is where the real decision lives.
    """

    strict_identity = False

    def __init__(self, *, reason: str = WINDOWS_UNSUPPORTED_NOTE) -> None:
        self.reason = reason

    def resolve_executable(self, key: str,
                           project_root: Optional[str]) -> Optional[str]:
        return None

    def inspect(self, executable: str, *, project_root: str,
                cwd: str) -> IdentityReport:
        return IdentityReport(
            executable=executable or "", cwd=cwd or "",
            executable_state=STATE_UNPROVEN, cwd_state=STATE_UNPROVEN,
            codes=(CODE_CHECK_UNAVAILABLE,),
            notes=(self.reason,))


def describe_gate() -> dict:
    """What this build/host will do, for the status page and the report."""
    host = host_supports_launch()
    return {
        "build_enabled": True,
        "host_supports_launch": host,
        "launch_supported": launch_supported(),
        "identity": "SystemIdentity" if host else "LauncherProbe",
        "reason": "" if launch_supported() else WINDOWS_UNSUPPORTED_NOTE,
    }


def build_service(*,
                  project_root_for,
                  data_dir: Optional[str] = None,
                  history: Optional[object] = None):
    """A :class:`CommandRunService` wired with the production collaborators.

    ``data_dir`` holds ``run_history.json``; when it is ``None`` the
    service keeps history in memory only (tests, headless scripts).
    Imported lazily so this module can be read without the service.
    """
    from .history import RunHistoryStore
    from .service import CommandRunService

    if launch_supported():
        identity: object = SystemIdentity()
    else:
        identity = LauncherProbe()
    sink = history
    if sink is None and data_dir:
        sink = RunHistoryStore(os.path.join(data_dir, "run_history.json"))
    service = CommandRunService(
        project_root_for=project_root_for,
        identity=identity,
        launcher=Launcher(),
        history=sink)
    logger.info(
        "command_run_service_built: launch_supported=%s identity=%s "
        "history=%s", launch_supported(),
        type(identity).__name__,
        type(sink).__name__ if sink is not None else "none")
    return service


__all__ = [
    "LauncherProbe", "WINDOWS_UNSUPPORTED_NOTE", "build_service",
    "describe_gate",
]
