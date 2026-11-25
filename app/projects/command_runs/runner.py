"""The executor's policy layer: environment, marking, outcome mapping.

Task F4-B2-A. :class:`~.service.CommandRunService` owns state and the
lock; :mod:`.launcher` owns the (disabled) process; this module owns the
*decisions* that sit between them and can be tested without either:

* **the environment** a child would receive — an explicit allow-list of
  inherited names, every secret-shaped name dropped, and the mandatory
  quiet-mode values forced on top (``GIT_TERMINAL_PROMPT=0``,
  ``GIT_PAGER=cat``, ``NO_COLOR=1``) so a read-only git call can neither
  stop and ask a question on a pipe nobody reads nor start a pager;
  ``GIT_DIR``/``GIT_WORK_TREE`` are dropped so the run cannot be steered
  at another repository, and ``PYTHONPATH``/``LD_PRELOAD`` so an inherited
  value cannot inject code;
* **the code-execution marker** — ``python_pytest`` runs the project's own
  code (``conftest.py``, plugins, every imported module) and is *not* a
  read-only command (decision 9); the marker is data here, and B3 renders
  it. It does not change the gate: pytest plans are proven like any other;
* **the stable codes** of the guard chain (decision D3 / §2.14) and the
  mapping from a :class:`~.launcher.RawResult` to the
  :class:`~.models.RunOutcome` the service records.

Guards themselves are applied by the service inside its lock (it is the
only holder of plans and snapshots); the predicates that read "what does
this identity report say" live here so both sides agree on one rule.
"""
from __future__ import annotations

from typing import Dict, Iterable, Mapping, Optional, Sequence, Tuple

from .identity import (
    CODE_CWD_UNPROVEN, CODE_EXECUTABLE_CHANGED, CODE_IDENTITY_UNPROVEN,
    STATE_CHANGED, STATE_PROVEN, IdentityReport,
)
from .identity_default import CODE_GIT_CONFIG_UNSAFE
from .launcher import RawResult
from .models import RUN_CANCELLED, RUN_DONE, RUN_FAILED, RUN_TIMEOUT, RunOutcome

# ----------------------------------------------------------------------
# Stable codes of the execution layer (§2.14)
# ----------------------------------------------------------------------
CODE_LAUNCH_UNAVAILABLE = "command_launch_unavailable"
CODE_EXECUTABLE_CHANGED_RUN = CODE_EXECUTABLE_CHANGED
CODE_CWD_UNPROVEN_RUN = CODE_CWD_UNPROVEN
CODE_PROCESS_FAILED = "command_process_failed"
CODE_PLAN_SUPERSEDED = "command_plan_superseded"
CODE_START_CANCELLED = "command_start_cancelled"

#: Every code this layer may raise or record, for the GUI's message map.
EXECUTION_CODES: Tuple[str, ...] = (
    CODE_LAUNCH_UNAVAILABLE, CODE_EXECUTABLE_CHANGED_RUN,
    CODE_CWD_UNPROVEN_RUN, CODE_PROCESS_FAILED, CODE_GIT_CONFIG_UNSAFE,
    CODE_PLAN_SUPERSEDED, CODE_START_CANCELLED, CODE_IDENTITY_UNPROVEN)

# ----------------------------------------------------------------------
# Program classification (decision 9)
# ----------------------------------------------------------------------
#: pytest executes the project's own code; it must never be labelled
#: read-only. A constant rather than a catalog field: the catalog is
#: B1-frozen (decision 11) and this is display policy.
PYTEST_IS_CODE_EXECUTION = True

#: The programs that run project code even though their arguments are
#: fixed and come from the catalog.
CODE_EXECUTION_PROGRAMS: Tuple[str, ...] = ("python_pytest",)


def is_code_execution(program: str) -> bool:
    """Whether ``program`` executes project code (``pytest`` today)."""
    return str(program) in CODE_EXECUTION_PROGRAMS


def risk_label(program: str, read_only: bool = True) -> str:
    """The label the GUI should use for a program.

    ``read_only`` is the caller's claim about the *command*; a code
    execution program overrides it, so a pytest plan can never be shown
    as "read-only" whatever a caller passes.
    """
    if is_code_execution(program) or not read_only:
        return "code_execution"
    return "read_only"


# ----------------------------------------------------------------------
# Environment (§2.12 / R9)
# ----------------------------------------------------------------------
#: Inherited names a child may keep. Deliberately small: what git, the
#: Python interpreter and a shell-free C runtime need on this platform.
INHERITED_ENV_NAMES: Tuple[str, ...] = (
    "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
    "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "HOMEDRIVE",
    "HOMEPATH", "USERNAME", "USER", "APPDATA", "LOCALAPPDATA",
    "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "LANG", "LC_ALL", "LC_CTYPE", "TERM", "COLUMNS", "LINES",
    "GIT_EXEC_PATH", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_GLOBAL",
)

#: Names never inherited, even if they are in the list above or a caller
#: tries to add them: they redirect what a program loads or where it works.
FORBIDDEN_ENV_NAMES: Tuple[str, ...] = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_COUNT", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
    "PYTHONUSERBASE", "LD_PRELOAD", "LD_LIBRARY_PATH", "DYLD_INSERT_LIBRARIES",
    "DYLD_LIBRARY_PATH", "COMSPEC_OVERRIDE", "IFS", "ENV", "BASH_ENV",
)

#: Values forced after inheritance and after the request's own pairs, so
#: neither can switch them off.
FORCED_ENVIRONMENT: Dict[str, str] = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_PAGER": "cat",
    "PAGER": "cat",
    "NO_COLOR": "1",
    "PYTHONIOENCODING": "utf-8",
    "PYTHONDONTWRITEBYTECODE": "1",
    "LC_ALL": "C.UTF-8",
    "LANG": "C.UTF-8",
}

#: Name fragments that mark a variable as secret material (R9).
SECRET_NAME_FRAGMENTS: Tuple[str, ...] = (
    "KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH",
    "API", "PROXY", "SSH", "SDK", "COOKIE", "SESSION")


def is_secret_name(name: str) -> bool:
    upper = str(name).upper()
    return any(fragment in upper for fragment in SECRET_NAME_FRAGMENTS)


def build_environment(inherited: Optional[Mapping[str, str]] = None,
                      request_pairs: Sequence[Tuple[str, str]] = ()
                      ) -> Dict[str, str]:
    """The environment a child would receive: allow-list + forced values.

    ``inherited`` defaults to ``os.environ``. Only :data:`INHERITED_ENV_NAMES`
    are copied, a secret-shaped name is never copied whatever the list
    says, then the request's own (already whitelisted) pairs are applied,
    and :data:`FORCED_ENVIRONMENT` wins over both. The result carries no
    value this function did not either receive from the allow-list or set.
    """
    if inherited is None:
        import os
        inherited = os.environ
    env: Dict[str, str] = {}
    for name in INHERITED_ENV_NAMES:
        if name in FORBIDDEN_ENV_NAMES or is_secret_name(name):
            continue
        value = inherited.get(name)
        if value is not None:
            env[name] = str(value)
    for name, value in request_pairs:
        upper = str(name).upper()
        if upper in FORBIDDEN_ENV_NAMES or is_secret_name(upper):
            continue
        if upper not in INHERITED_ENV_NAMES:
            continue
        env[upper] = str(value)
    for name, value in FORCED_ENVIRONMENT.items():
        env[name] = value
    return env


def environment_names(env: Mapping[str, str]) -> Tuple[str, ...]:
    """Sorted names only — what a log line or confirmation shows."""
    return tuple(sorted(env))


def environment_refusal(env: Mapping[str, str]) -> Tuple[str, ...]:
    """Any forbidden or secret-shaped name present (for tests / audit)."""
    return tuple(sorted(name for name in env
                        if name in FORBIDDEN_ENV_NAMES or is_secret_name(name)))


# ----------------------------------------------------------------------
# Guard predicates (one rule, read by both service and tests)
# ----------------------------------------------------------------------
def authorization_refusal(report: IdentityReport) -> str:
    """Why an unproven target blocks authorization, or ``""``.

    Order matters for the user-visible code: an executable that cannot be
    proven is the primary reason; an unprovable directory second.
    """
    if report.executable_state != STATE_PROVEN:
        return CODE_IDENTITY_UNPROVEN
    if report.cwd_state != STATE_PROVEN:
        return CODE_CWD_UNPROVEN
    return ""


def execution_refusal(fresh: IdentityReport, snapshot: IdentityReport,
                      config_reasons: Sequence[str]) -> Tuple[str, str]:
    """The first guard that fails before a launch, with its reason.

    Checked in the order of §2.4's table: identity (changed or unproven),
    then git configuration. ``("", "")`` means every guard passed.
    """
    if fresh.executable_state == STATE_CHANGED:
        return CODE_EXECUTABLE_CHANGED, "the executable changed since it was authorized"
    if fresh.executable_state != STATE_PROVEN:
        return CODE_IDENTITY_UNPROVEN, "the executable cannot be proven"
    before = snapshot.executable_identity
    after = fresh.executable_identity
    if before is None or after is None:
        return CODE_IDENTITY_UNPROVEN, "no executable identity was recorded"
    if (before.path, before.device, before.inode, before.size, before.sha256) \
            != (after.path, after.device, after.inode, after.size,
                after.sha256):
        return CODE_EXECUTABLE_CHANGED, \
            "the executable changed since it was authorized"
    if fresh.cwd_state != STATE_PROVEN:
        return CODE_CWD_UNPROVEN, "the working directory cannot be proven"
    if config_reasons:
        return CODE_GIT_CONFIG_UNSAFE, \
            "git configuration may run another program: " + ", ".join(
                config_reasons[:3])
    return "", ""


# ----------------------------------------------------------------------
# Outcome
# ----------------------------------------------------------------------
def to_outcome(result: RawResult, *, message: str = "") -> RunOutcome:
    """The record vocabulary for one launch result.

    A non-zero exit of a completed run stays ``done`` (the command ran;
    its exit code says how it went, exactly as B1's ``succeeded``
    property assumes). Failures of the *launcher* keep their own status.
    """
    status = result.status if result.status in (
        RUN_DONE, RUN_TIMEOUT, RUN_CANCELLED, RUN_FAILED) else RUN_FAILED
    tail_limit = 4096
    return RunOutcome(
        status=status, exit_code=result.exit_code,
        stdout_tail=(result.stdout_tail or "")[-tail_limit:],
        stderr_tail=(result.stderr_tail or "")[-tail_limit:],
        stdout_truncated=bool(result.stdout_truncated),
        stderr_truncated=bool(result.stderr_truncated),
        elapsed_ms=max(0, int(result.elapsed_ms or 0)),
        code=(result.code or CODE_PROCESS_FAILED) if status == RUN_FAILED
        else (result.code or ""),
        message=(message or result.message or ""))


def failure_outcome(code: str, message: str,
                    *, status: str = RUN_FAILED) -> RunOutcome:
    """A :class:`~.models.RunOutcome` for a guard or launch failure."""
    return RunOutcome(status=status, code=code, message=message)


__all__ = [
    "CODE_CWD_UNPROVEN_RUN", "CODE_EXECUTABLE_CHANGED_RUN",
    "CODE_EXECUTION_PROGRAMS", "CODE_LAUNCH_UNAVAILABLE",
    "CODE_PLAN_SUPERSEDED", "CODE_PROCESS_FAILED", "CODE_START_CANCELLED",
    "EXECUTION_CODES", "FORBIDDEN_ENV_NAMES", "FORCED_ENVIRONMENT",
    "INHERITED_ENV_NAMES", "PYTEST_IS_CODE_EXECUTION",
    "SECRET_NAME_FRAGMENTS", "authorization_refusal", "build_environment",
    "environment_names", "environment_refusal", "execution_refusal",
    "failure_outcome", "is_code_execution", "is_secret_name", "risk_label",
    "to_outcome",
]
