"""Value types of the command-run layer (Task F4-B1).

Frozen dataclasses with ``to_dict()``, like the analysis and modification
layers: no ORM, no provider types, no process handles. This module is
data only — it performs no I/O and imports nothing that does.

Vocabulary
----------

* :class:`CommandSpec` — what would actually run: the resolved program's
  absolute name, its argument tuple, the project-relative working
  directory, the environment **names** (never values), the timeout. Its
  :attr:`CommandSpec.spec_hash` is what an authorization is bound to.
* :class:`CommandRequest` — what someone asks for, before the catalog can
  say whether it is allowed: a program key, raw arguments, a working
  directory and where the request came from.
* :class:`ValidationReport` — the local verdict on one
  :class:`CommandRequest`, computed by pure functions.
* :class:`CommandPlan` — the thing a user confirms and (in a later task) a
  runner executes. It starts ``draft``, only :class:`~.service` moves it.
* :class:`RunOutcome` / :class:`RunRecord` — the result vocabulary of a
  later executor, defined now so its interface is fixed (B1 runs nothing).

Risk grading is local: a catalog entry fixes a floor, validation may only
raise it. An AI-originated request can never grade above
:data:`RISK_MAX_AI` — the cap is applied after validation and the report
records when it was applied.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

#: Version of the value types and the rules they carry.
COMMAND_RUN_VERSION = "1.0"

# ----------------------------------------------------------------------
# Risk grades
# ----------------------------------------------------------------------
RISK_LOW = "low"
RISK_MEDIUM = "medium"
RISK_HIGH = "high"
RISK_GRADES: Tuple[str, ...] = (RISK_LOW, RISK_MEDIUM, RISK_HIGH)
_RISK_ORDER = {RISK_LOW: 0, RISK_MEDIUM: 1, RISK_HIGH: 2}

#: The highest grade an AI-originated request may carry. ``high`` is
#: reachable only by a request the user started themselves.
RISK_MAX_AI = RISK_MEDIUM


def risk_rank(grade: str) -> int:
    """Ordering of a grade; an unknown grade sorts as ``high`` (fail safe)."""
    return _RISK_ORDER.get(str(grade), _RISK_ORDER[RISK_HIGH])


def raise_risk(current: str, proposed: str) -> str:
    """The higher of two grades — risk can be raised, never lowered."""
    return current if risk_rank(current) >= risk_rank(proposed) else proposed


def cap_risk(grade: str, ceiling: str) -> str:
    """``grade``, lowered to ``ceiling`` when it is above it."""
    return grade if risk_rank(grade) <= risk_rank(ceiling) else ceiling


# ----------------------------------------------------------------------
# Origins, states, timeout
# ----------------------------------------------------------------------
ORIGIN_AI = "ai"
ORIGIN_USER = "user"
ORIGINS: Tuple[str, ...] = (ORIGIN_AI, ORIGIN_USER)

STATE_DRAFT = "draft"
STATE_PENDING_CONFIRM = "pending_confirm"
STATE_AUTHORIZED = "authorized"
STATE_RUNNING = "running"
STATE_FINISHED = "finished"
STATE_TIMEOUT = "timeout"
STATE_CANCELLED = "cancelled"
STATE_FAILED = "failed"
STATE_REFUSED = "refused"
STATE_EXPIRED = "expired"
STATES: Tuple[str, ...] = (
    STATE_DRAFT, STATE_PENDING_CONFIRM, STATE_AUTHORIZED, STATE_RUNNING,
    STATE_FINISHED, STATE_TIMEOUT, STATE_CANCELLED, STATE_FAILED,
    STATE_REFUSED, STATE_EXPIRED)

#: The states a plan can never leave.
TERMINAL_STATES: Tuple[str, ...] = (
    STATE_FINISHED, STATE_TIMEOUT, STATE_CANCELLED, STATE_FAILED,
    STATE_REFUSED, STATE_EXPIRED)

#: The complete transition table, enforced by :class:`~.service`. A
#: transition that is not listed is refused (``invalid_transition``).
TRANSITIONS: Mapping[str, Tuple[str, ...]] = {
    # The only path a plan takes towards confirmation.
    STATE_DRAFT: (STATE_PENDING_CONFIRM, STATE_REFUSED, STATE_EXPIRED),
    # Confirm (by the user, in the GUI) or have it voided.
    STATE_PENDING_CONFIRM: (STATE_AUTHORIZED, STATE_REFUSED,
                            STATE_EXPIRED),
    # A launch happens now or never; a failed launch is terminal. An
    # authorized plan can also be voided (a project switch, a newer plan).
    STATE_AUTHORIZED: (STATE_RUNNING, STATE_FAILED, STATE_EXPIRED),
    STATE_RUNNING: (STATE_FINISHED, STATE_TIMEOUT, STATE_CANCELLED,
                    STATE_FAILED),
    # Anything else is a terminal state with no way out.
}

DEFAULT_TIMEOUT_SECONDS = 30
MIN_TIMEOUT_SECONDS = 5
MAX_TIMEOUT_SECONDS = 120

# ----------------------------------------------------------------------
# Stable error / refusal codes
# ----------------------------------------------------------------------
CODE_COMMAND_NOT_ALLOWED = "command_not_allowed"
CODE_ARG_NOT_ALLOWED = "command_arg_not_allowed"
CODE_ARG_INJECTION = "command_arg_injection"
CODE_BAD_ARGS = "command_bad_args"
CODE_BAD_CWD = "command_bad_cwd"
CODE_CWD_ESCAPE = "command_cwd_escape"
CODE_BAD_TIMEOUT = "command_bad_timeout"
CODE_BAD_ENV = "command_bad_env"
CODE_AI_PROPOSAL_REFUSED = "command_ai_proposal_refused"
CODE_AI_CAP_RAISED = "command_ai_risk_conflict"
CODE_PROGRAM_UNKNOWN = "command_program_unknown"
CODE_PROPOSAL_INVALID = "command_proposal_invalid"
CODE_PLAN_INVALID_TRANSITION = "command_plan_invalid_transition"
CODE_PLAN_ALREADY_RUN = "command_plan_already_run"
CODE_PLAN_STALE = "command_plan_stale"
CODE_PLAN_NOT_CONFIRMABLE = "command_plan_not_confirmable"
CODE_RUNNER_BOUNDARY = "command_runner_not_implemented"
CODE_COMMAND_BUSY = "command_busy"
CODE_EXECUTABLE_UNKNOWN = "command_executable_unknown"

REFUSAL_CODES: Tuple[str, ...] = (
    CODE_COMMAND_NOT_ALLOWED, CODE_ARG_NOT_ALLOWED, CODE_ARG_INJECTION,
    CODE_BAD_ARGS, CODE_BAD_CWD, CODE_CWD_ESCAPE, CODE_BAD_TIMEOUT,
    CODE_BAD_ENV, CODE_AI_PROPOSAL_REFUSED, CODE_AI_CAP_RAISED,
    CODE_PROGRAM_UNKNOWN, CODE_PROPOSAL_INVALID, CODE_PLAN_INVALID_TRANSITION,
    CODE_PLAN_ALREADY_RUN, CODE_PLAN_STALE, CODE_PLAN_NOT_CONFIRMABLE,
    CODE_RUNNER_BOUNDARY, CODE_COMMAND_BUSY, CODE_EXECUTABLE_UNKNOWN)

STATE_CODES: Tuple[str, ...] = REFUSAL_CODES

# ----------------------------------------------------------------------
# Run outcomes (the later executor's vocabulary, fixed here)
# ----------------------------------------------------------------------
RUN_DONE = "done"
RUN_TIMEOUT = "timeout"
RUN_CANCELLED = "cancelled"
RUN_FAILED = "failed"
RUN_STATUSES: Tuple[str, ...] = (RUN_DONE, RUN_TIMEOUT, RUN_CANCELLED,
                                 RUN_FAILED)

#: How much of each stream a record may keep.
MAX_STREAM_BYTES = 1024 * 1024
MAX_STREAM_TAIL_BYTES = 4096
MAX_RECORDS_KEPT = 20


def max_timeout_for(floor: int = MIN_TIMEOUT_SECONDS) -> int:
    """The highest timeout a caller may ask for (never below ``floor``)."""
    return max(int(floor), MAX_TIMEOUT_SECONDS)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat(timespec="seconds") if value else None


# ----------------------------------------------------------------------
# CommandSpec
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class CommandSpec:
    """The command exactly as it would be started, as data.

    ``program`` is the catalog key; ``executable`` is the absolute program
    that key resolved to (this layer never resolves one itself — it checks
    the shape and copies it); ``argv`` are the program's own arguments,
    element by element, never a string. ``env`` maps variable names to
    literal values — the values are what a *user* would see in a terminal
    anyway, never an inherited secret.
    """

    program: str
    executable: str
    argv: Tuple[str, ...]
    cwd: str
    env: Tuple[Tuple[str, str], ...]
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    def __post_init__(self) -> None:
        for name in ("program", "executable", "cwd"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"CommandSpec.{name} must be a non-empty str")
        if not isinstance(self.argv, tuple) or not all(
                isinstance(item, str) for item in self.argv):
            raise TypeError("CommandSpec.argv must be a tuple of str")
        if not isinstance(self.env, tuple) or not all(
                isinstance(item, tuple) and len(item) == 2
                and all(isinstance(part, str) for part in item)
                for item in self.env):
            raise TypeError("CommandSpec.env must be a tuple of (name, value)")
        if isinstance(self.timeout_seconds, bool) or not isinstance(
                self.timeout_seconds, int):
            raise TypeError("CommandSpec.timeout_seconds must be an int")

    @property
    def env_names(self) -> Tuple[str, ...]:
        """The variable names only — what a confirmation shows."""
        return tuple(name for name, _value in self.env)

    @property
    def spec_hash(self) -> str:
        """A hash of exactly what would run; authorizations bind to it."""
        payload = {
            "version": COMMAND_RUN_VERSION,
            "program": self.program,
            "executable": self.executable,
            "argv": list(self.argv),
            "cwd": self.cwd,
            "env": [list(item) for item in self.env],
            "timeout": self.timeout_seconds,
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "program": self.program,
            "executable": self.executable,
            "argv": list(self.argv),
            "cwd": self.cwd,
            "env_names": list(self.env_names),
            "timeout_seconds": self.timeout_seconds,
            "spec_hash": self.spec_hash,
        }


# ----------------------------------------------------------------------
# CommandRequest
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class CommandRequest:
    """What is asked for, before validation says whether it is allowed.

    ``args`` is the **program's** argument list (``program`` is named
    separately). An AI-originated request never carries a timeout or an
    environment of its own: the catalog and the environment whitelist
    decide those.
    """

    program: str
    args: Tuple[str, ...] = ()
    cwd: str = "."
    origin: str = ORIGIN_USER
    timeout_seconds: Optional[int] = None
    env: Tuple[Tuple[str, str], ...] = ()
    project_id: Optional[int] = None
    reason: str = ""
    basis: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.program, str) or not self.program:
            raise TypeError("CommandRequest.program must be a non-empty str")
        if not isinstance(self.args, tuple) or not all(
                isinstance(item, str) for item in self.args):
            raise TypeError("CommandRequest.args must be a tuple of str")
        if not isinstance(self.cwd, str):
            raise TypeError("CommandRequest.cwd must be a str")
        if self.origin not in ORIGINS:
            raise TypeError(f"CommandRequest.origin must be one of {ORIGINS}")
        if self.timeout_seconds is not None and (
                isinstance(self.timeout_seconds, bool)
                or not isinstance(self.timeout_seconds, int)):
            raise TypeError("CommandRequest.timeout_seconds must be an int "
                            "or None")
        if not isinstance(self.env, tuple) or not all(
                isinstance(item, tuple) and len(item) == 2
                and all(isinstance(part, str) for part in item)
                for item in self.env):
            raise TypeError(
                "CommandRequest.env must be a tuple of (name, value)")
        for name in ("reason",):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"CommandRequest.{name} must be a str")
        if not isinstance(self.basis, tuple) or not all(
                isinstance(item, str) for item in self.basis):
            raise TypeError("CommandRequest.basis must be a tuple of str")

    @property
    def from_ai(self) -> bool:
        return self.origin == ORIGIN_AI

    def to_dict(self) -> Dict[str, Any]:
        return {
            "program": self.program,
            "args": list(self.args),
            "cwd": self.cwd,
            "origin": self.origin,
            "timeout_seconds": self.timeout_seconds,
            "env_names": [name for name, _value in self.env],
            "project_id": self.project_id,
            "reason": self.reason,
            "basis": list(self.basis),
        }


# ----------------------------------------------------------------------
# ValidationReport
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ValidationReport:
    """The local verdict on one request: allowed or not, and why.

    ``codes`` is empty exactly when the request is allowed. ``risk`` is the
    final grade after the local floor and every raise; ``risk_ceiling``
    records the cap applied to an AI-originated request (``None`` when no
    cap applied). ``notes`` carries non-refusing remarks only.
    """

    allowed: bool
    risk: str
    codes: Tuple[str, ...] = ()
    notes: Tuple[str, ...] = ()
    risk_ceiling: Optional[str] = None
    spec: Optional[CommandSpec] = None

    def __post_init__(self) -> None:
        if self.risk not in RISK_GRADES:
            raise TypeError(f"ValidationReport.risk must be one of "
                            f"{RISK_GRADES}")
        if self.risk_ceiling is not None and self.risk_ceiling not in \
                RISK_GRADES:
            raise TypeError("ValidationReport.risk_ceiling must be a grade "
                            "or None")
        if self.allowed and self.codes:
            raise TypeError("an allowed report carries no refusal codes")
        if self.allowed and self.spec is None:
            raise TypeError("an allowed report carries the validated spec")

    @property
    def primary_code(self) -> str:
        """The first refusal code, or ``""`` for an allowed request."""
        return self.codes[0] if self.codes else ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "risk": self.risk,
            "codes": list(self.codes),
            "notes": list(self.notes),
            "risk_ceiling": self.risk_ceiling,
            "spec": self.spec.to_dict() if self.spec is not None else None,
        }


# ----------------------------------------------------------------------
# CommandPlan
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class CommandPlan:
    """One command request plus its local verdict, moving through states.

    Instances are immutable: every transition (in :class:`~.service`)
    produces a new instance with the same ``plan_id`` and a new ``version``
    — a consumer holding an older version is holding a stale plan.
    ``state`` only changes through :class:`~.service.CommandRunService`.
    """

    plan_id: str
    project_id: Optional[int]
    request: CommandRequest
    report: ValidationReport
    state: str = STATE_DRAFT
    version: int = 1
    #: Ids of every plan that superseded this one (argument edits).
    supersedes: Tuple[str, ...] = ()
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    reason: str = ""
    code: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not self.plan_id:
            raise TypeError("CommandPlan.plan_id must be a non-empty str")
        if not isinstance(self.request, CommandRequest):
            raise TypeError("CommandPlan.request must be a CommandRequest")
        if not isinstance(self.report, ValidationReport):
            raise TypeError("CommandPlan.report must be a ValidationReport")
        if self.state not in STATES:
            raise TypeError(f"CommandPlan.state must be one of {STATES}")
        if isinstance(self.version, bool) or not isinstance(self.version,
                                                           int) \
                or self.version < 1:
            raise TypeError("CommandPlan.version must be a positive int")
        if not isinstance(self.supersedes, tuple) or not all(
                isinstance(item, str) for item in self.supersedes):
            raise TypeError("CommandPlan.supersedes must be a tuple of str")

    @property
    def spec(self) -> Optional[CommandSpec]:
        return self.report.spec

    @property
    def risk(self) -> str:
        return self.report.risk

    @property
    def risk_ceiling(self) -> Optional[str]:
        return self.report.risk_ceiling

    @property
    def allowed(self) -> bool:
        return self.report.allowed

    @property
    def is_terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    @property
    def spec_hash(self) -> Optional[str]:
        """The hash an authorization is bound to (``None`` when refused)."""
        spec = self.spec
        return spec.spec_hash if spec is not None else None

    def with_state(self, state: str, *, reason: str = "",
                   code: str = "") -> "CommandPlan":
        """A new instance in ``state`` — the caller checks the table."""
        return CommandPlan(
            plan_id=self.plan_id, project_id=self.project_id,
            request=self.request, report=self.report, state=state,
            version=self.version + 1, supersedes=self.supersedes,
            created_at=self.created_at,
            updated_at=self.updated_at, reason=reason or self.reason,
            code=code)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "project_id": self.project_id,
            "request": self.request.to_dict(),
            "report": self.report.to_dict(),
            "state": self.state,
            "version": self.version,
            "supersedes": list(self.supersedes),
            "spec_hash": self.spec_hash,
            "reason": self.reason,
            "code": self.code,
            "created_at": _iso(self.created_at),
            "updated_at": _iso(self.updated_at),
        }


# ----------------------------------------------------------------------
# RunOutcome / RunRecord (fixed now; produced by the later executor)
# ----------------------------------------------------------------------
def _stream_text(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", "replace")
    return str(raw)


@dataclass(frozen=True)
class RunOutcome:
    """What one execution produced. The later executor fills this."""

    status: str
    exit_code: Optional[int] = None
    stdout_tail: str = ""
    stderr_tail: str = ""
    stdout_truncated: bool = False
    stderr_truncated: bool = False
    elapsed_ms: int = 0
    code: str = ""
    message: str = ""

    def __post_init__(self) -> None:
        if self.status not in RUN_STATUSES:
            raise TypeError(f"RunOutcome.status must be one of "
                            f"{RUN_STATUSES}")
        if self.exit_code is not None and (
                isinstance(self.exit_code, bool)
                or not isinstance(self.exit_code, int)):
            raise TypeError("RunOutcome.exit_code must be an int or None")
        for name in ("stdout_tail", "stderr_tail", "code", "message"):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"RunOutcome.{name} must be a str")

    @property
    def succeeded(self) -> bool:
        return self.status == RUN_DONE and self.exit_code == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "exit_code": self.exit_code,
            "stdout_tail": self.stdout_tail,
            "stderr_tail": self.stderr_tail,
            "stdout_truncated": self.stdout_truncated,
            "stderr_truncated": self.stderr_truncated,
            "elapsed_ms": self.elapsed_ms,
            "code": self.code,
            "message": self.message,
        }


@dataclass(frozen=True)
class RunRecord:
    """One finished execution in this session's in-memory history.

    Built from a plan that reached ``running``; the text fields hold at
    most a tail of each stream, never the whole output.
    """

    plan_id: str
    spec_hash: str
    program: str
    argv: Tuple[str, ...]
    cwd: str
    origin: str
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    outcome: RunOutcome = field(default_factory=lambda: RunOutcome(
        status=RUN_FAILED))

    def __post_init__(self) -> None:
        if not isinstance(self.outcome, RunOutcome):
            raise TypeError("RunRecord.outcome must be a RunOutcome")
        if self.origin not in ORIGINS:
            raise TypeError(f"RunRecord.origin must be one of {ORIGINS}")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "spec_hash": self.spec_hash,
            "program": self.program,
            "argv": list(self.argv),
            "cwd": self.cwd,
            "origin": self.origin,
            "started_at": _iso(self.started_at),
            "finished_at": _iso(self.finished_at),
            "outcome": self.outcome.to_dict(),
        }


def summarise_output(outcome: RunOutcome, *, limit: int = 4000
                     ) -> str:
    """A bounded, display-oriented summary of one outcome.

    This is what a later task may hand to the AI on an **explicit** user
    action: status, exit code and the tail of each stream, length-capped.
    """
    head = f"status={outcome.status} exit={outcome.exit_code}"
    if outcome.code:
        head += f" code={outcome.code}"
    parts = [head]
    if outcome.stdout_tail:
        parts.append("stdout:\n" + outcome.stdout_tail)
    if outcome.stderr_tail:
        parts.append("stderr:\n" + outcome.stderr_tail)
    text = "\n".join(parts)
    return text[:max(0, int(limit))]


def merge_env_pairs(pairs: Sequence[Tuple[str, str]]) -> Tuple[
        Tuple[str, str], ...]:
    """Environment pairs with later duplicates replacing earlier ones."""
    merged: Dict[str, str] = {}
    order = []
    for name, value in pairs:
        key = str(name)
        if key not in merged:
            order.append(key)
        merged[key] = str(value)
    return tuple((key, merged[key]) for key in order)


__all__ = [
    "CODE_AI_CAP_RAISED", "CODE_AI_PROPOSAL_REFUSED", "CODE_ARG_INJECTION",
    "CODE_ARG_NOT_ALLOWED", "CODE_BAD_ARGS", "CODE_BAD_CWD", "CODE_BAD_ENV",
    "CODE_BAD_TIMEOUT", "CODE_COMMAND_BUSY", "CODE_COMMAND_NOT_ALLOWED",
    "CODE_CWD_ESCAPE", "CODE_EXECUTABLE_UNKNOWN", "CODE_PLAN_ALREADY_RUN",
    "CODE_PLAN_INVALID_TRANSITION",
    "CODE_PLAN_NOT_CONFIRMABLE", "CODE_PLAN_STALE", "CODE_PROGRAM_UNKNOWN",
    "CODE_PROPOSAL_INVALID", "CODE_RUNNER_BOUNDARY", "COMMAND_RUN_VERSION",
    "CommandPlan", "CommandRequest", "CommandSpec", "DEFAULT_TIMEOUT_SECONDS",
    "MAX_RECORDS_KEPT", "MAX_STREAM_BYTES", "MAX_STREAM_TAIL_BYTES",
    "MAX_TIMEOUT_SECONDS", "MIN_TIMEOUT_SECONDS", "ORIGIN_AI", "ORIGIN_USER",
    "ORIGINS", "REFUSAL_CODES", "RISK_GRADES", "RISK_HIGH", "RISK_LOW",
    "RISK_MAX_AI", "RISK_MEDIUM", "RUN_CANCELLED", "RUN_DONE", "RUN_FAILED",
    "RUN_STATUSES", "RUN_TIMEOUT", "RunOutcome", "RunRecord", "STATES",
    "STATE_AUTHORIZED", "STATE_CANCELLED", "STATE_CODES", "STATE_DRAFT",
    "STATE_EXPIRED", "STATE_FAILED", "STATE_FINISHED", "STATE_PENDING_CONFIRM",
    "STATE_REFUSED", "STATE_RUNNING", "STATE_TIMEOUT", "TERMINAL_STATES",
    "TRANSITIONS", "ValidationReport", "cap_risk", "max_timeout_for",
    "merge_env_pairs", "raise_risk", "risk_rank", "summarise_output",
]
