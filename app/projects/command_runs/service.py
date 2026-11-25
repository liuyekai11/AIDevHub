"""Command plans, their states and the single-use authorization gate.

The service is the **only** place a :class:`~.models.CommandPlan` changes
state. It never creates a process itself: :meth:`start_run` performs the
``authorized → running`` transition under its lock, takes the ``_starting``
reservation, then calls the injected launcher **outside** the lock and
records what came back. B2-A shipped the launcher refusing on every host;
B2-B opens the build half of the gate (:data:`REAL_LAUNCH_ENABLED`), so on
a host the probe proves (POSIX) ``start_run`` runs a real process, and on
Windows — where whole-tree termination cannot be proven — it still answers
``command_launch_unavailable`` and leaves the plan ``authorized``: the
executor exists, this host may not run it. B1 behaviour is kept
wherever it was observable:

* without a real identity checker (the default ``UnprovenIdentity``) or a
  launcher, :meth:`start_run` is still a clean refusal except that the
  plan stays ``authorized`` — no slot taken, no record written;
* B1's four ``start_run`` tests are the only ones rewritten (the contract
  changed from ``(plan, RunOutcome)`` to ``(finished_plan, RunRecord)``
  or a :class:`~.exceptions.PlanStateError`), and the constants B1
  documented are still exported.

What this module builds is the gate the executor stands behind:

* a plan is created ``draft`` with a full validation report;
* :meth:`confirm` accepts only ``draft → pending_confirm`` and only for an
  **allowed** report. A refused draft (an illegal proposal) can never be
  confirmed, so no sequence of calls walks a refusal to ``authorized``;
* :meth:`authorize` is the user's explicit act. It accepts only
  ``pending_confirm``, re-validates the request, and refuses when the
  recomputed spec hash differs from the plan's (the request was changed
  behind our back). It does **not** check the target's file-system
  identity — :mod:`~.identity` answers "unproven" in this version, and the
  plan records that state instead of pretending the check passed;
* editing arguments never mutates a plan: :meth:`edit_args` replaces the
  old plan object (same id, version + 1, state ``expired``) with a new
  ``draft`` that has a new ``plan_id`` and ``supersedes`` the old one. An
  old object handed back to the service is refused with
  ``command_plan_stale``;
* :meth:`start_run` accepts only ``authorized`` and is the single entry
  point the executor uses. It performs the ``authorized → running``
  transition atomically under the same lock, so the single-use guarantee
  is the lock's, not a flag's;
* :meth:`authorize` photographs the target's identity (when the checker
  can prove one) and is the user's explicit act; :meth:`start_run`
  re-verifies that photograph before it launches anything, and a target
  that changed is refused rather than run;
* authorizing one plan atomically expires the previously authorized one:
  the authorization is the *current* intent, and a stale intent must not
  be startable later by someone who forgot it was there.

One service, one lock: an :class:`threading.RLock` guards the transitions,
so an executor's background thread, the GUI thread and a test can call
concurrently without racing. Stored plans are replaced only by a newer
version of *the same* plan; a plan's id never returns to an open state.

State policy: a **refused** validation report is stored with state
``refused`` straight away (a refused request has nothing to confirm), and
those plans are still listed by :meth:`refused_plans` so the GUI can show
why. An **allowed** AI proposal is stored ``draft`` like any other and
waits for the user. ``draft``, ``pending_confirm`` and ``authorized`` are
the open states; a transition into a terminal state automatically drops
the plan from the open list, and a transition out of it back into an open
state is refused.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .exceptions import ArgumentError, PlanStateError
from .identity import (
    CODE_EXECUTABLE_CHANGED, CODE_IDENTITY_UNPROVEN, IdentityChecker,
    IdentityReport, UnprovenIdentity,
)
from .launcher import LaunchUnavailable, Launcher
from .models import (
    CODE_COMMAND_BUSY, CODE_PLAN_ALREADY_RUN, CODE_PLAN_INVALID_TRANSITION,
    CODE_PLAN_NOT_CONFIRMABLE, CODE_PLAN_STALE, CODE_RUNNER_BOUNDARY,
    MAX_RECORDS_KEPT, ORIGIN_AI, ORIGIN_USER, RUN_CANCELLED, RUN_FAILED,
    CommandPlan, CommandRequest, CommandSpec, RunOutcome, RunRecord,
    STATE_AUTHORIZED, STATE_CANCELLED, STATE_DRAFT, STATE_EXPIRED,
    STATE_FAILED, STATE_FINISHED, STATE_PENDING_CONFIRM, STATE_REFUSED,
    STATE_RUNNING, STATE_TIMEOUT, TRANSITIONS,
)
from .prompt import parse_proposal
from .runner import (
    CODE_CWD_UNPROVEN_RUN, CODE_EXECUTABLE_CHANGED_RUN,
    CODE_GIT_CONFIG_UNSAFE, CODE_LAUNCH_UNAVAILABLE, CODE_PLAN_SUPERSEDED,
    CODE_PROCESS_FAILED, CODE_START_CANCELLED, authorization_refusal,
    build_environment, execution_refusal, to_outcome,
)
from .validate import validate_request

logger = logging.getLogger(__name__)

#: How long a plan may stay in ``_starting`` before a watchdog warning is
#: logged. Not a recovery mechanism (a hard-killed thread cannot be
#: recovered); the number only has to exceed a legitimate launch.
STARTING_WATCHDOG_SECONDS = 300.0

#: Who may say "yes" to the confirmation step: the person at the keyboard.
CONFIRMERS: Tuple[str, ...] = (ORIGIN_USER,)

#: The states in which a plan is still open (can be acted on).
OPEN_STATES: Tuple[str, ...] = (STATE_DRAFT, STATE_PENDING_CONFIRM,
                                STATE_AUTHORIZED)

#: How long a plan may stay open before it expires, in minutes.
OPEN_MINUTES = 30


#: The last reading :func:`_now` handed out. The host clock is coarse
#: (one Windows tick is ~15.6 ms) and can read *backwards* between two
#: calls microseconds apart, which would let a record finish before it
#: started. Ordering is fixed at the source (a reading never precedes the
#: previous one), not by making the tests tolerant of a reversed clock.
_last_reading = datetime.min


def _now() -> datetime:
    global _last_reading
    reading = datetime.now()
    if reading < _last_reading:
        reading = _last_reading
    _last_reading = reading
    return reading


#: How a refusal's ``terminal_reason`` maps to the state it leaves the plan
#: in; ``_move`` checks the transition table, so the table stays the
#: authority on what may follow what.
_TERMINAL_FOR: Dict[str, str] = {
    "the request changed since it was shown": STATE_EXPIRED,
    "the target could not be re-verified": STATE_EXPIRED,
    "the executable changed since it was authorized": STATE_FAILED,
    "the working directory can no longer be proven": STATE_FAILED,
    "git configuration is unsafe": STATE_FAILED,
}


def _absolute_cwd(root: Optional[str], cwd: str) -> str:
    """The project-relative ``cwd`` as the absolute path a child gets."""
    import os
    base = str(root or os.getcwd())
    parts = str(cwd or ".").replace("\\", "/").split("/")
    path = base
    for part in parts:
        if part in ("", "."):
            continue
        path = os.path.join(path, part)
    return path


def _failed_result(code: str, message: str,
                   started: float) -> "Any":
    """A ``RawResult`` for a launch that never produced one."""
    from .launcher import RawResult
    return RawResult(status=RUN_FAILED, code=code, message=message,
                     elapsed_ms=int((time.monotonic() - started) * 1000))


class CommandRunService:
    """Own the plans of one window: build, confirm, authorize, start."""

    def __init__(self, *,
                 project_root_for: Optional[Callable[[int], Optional[str]]]
                 = None,
                 identity: Optional[IdentityChecker] = None,
                 launcher: Optional[Launcher] = None,
                 history: Optional[object] = None,
                 open_minutes: int = OPEN_MINUTES,
                 watchdog_seconds: float = STARTING_WATCHDOG_SECONDS) -> None:
        if project_root_for is not None and not callable(project_root_for):
            raise ArgumentError("project_root_for must be callable or None")
        self._root_for = project_root_for
        self._identity: IdentityChecker = identity or UnprovenIdentity()
        #: The launcher ``start_run`` asks; the default refuses on every
        #: host the probe cannot prove (Windows, always in this phase).
        self._launcher: Launcher = launcher or Launcher()
        #: An optional sink with ``append(record)`` (e.g.
        #: :class:`~.history.RunHistoryStore`); ``finish_run`` calls it
        #: after the state is final. ``None`` keeps the session-only list.
        self._history = history
        self._open_minutes = max(1, int(open_minutes))
        self._watchdog_seconds = max(0.0, float(watchdog_seconds))
        self._lock = threading.RLock()
        #: Every plan ever stored, by id (terminal ones included).
        self._plans: Dict[str, CommandPlan] = {}
        #: The single plan an executor may start next, if one is authorized.
        self._authorized: Optional[str] = None
        #: The plan whose execution is in flight (``running``).
        self._running: Optional[str] = None
        #: The plan between its atomic move to ``running`` and the launch
        #: returning; occupies the single slot like ``_running`` does.
        self._starting: Optional[str] = None
        #: When ``_starting`` was set (monotonic), for the watchdog only.
        self._starting_since: Optional[float] = None
        #: plan_id → the identity photographed at authorization.
        self._snapshots: Dict[str, IdentityReport] = {}
        #: The project root each snapshot was taken against.
        self._snapshot_roots: Dict[str, str] = {}
        #: Set to ask the in-flight launch to end (cancel / stop_all).
        self._cancel_event = threading.Event()
        #: In-memory session history, newest last, bounded.
        self._records: List[RunRecord] = []

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def create_plan(self, request: CommandRequest) -> CommandPlan:
        """Validate ``request`` and store the plan it produced.

        An allowed request starts ``draft``; a refused one is stored in
        the terminal ``refused`` state with its refusal codes — there is
        nothing to confirm about it.
        """
        if not isinstance(request, CommandRequest):
            raise ArgumentError("request must be a CommandRequest")
        if isinstance(request.project_id, bool) or not isinstance(
                request.project_id, int):
            raise ArgumentError("request.project_id is required")
        root = self._project_root(request.project_id)
        with self._lock:
            report = validate_request(request, project_root=root,
                                      executable=None)
            created = _now()
            state = STATE_DRAFT if report.allowed else STATE_REFUSED
            plan = CommandPlan(
                plan_id=uuid.uuid4().hex, project_id=request.project_id,
                request=request, report=report, state=state, version=1,
                created_at=created, updated_at=created,
                code="" if report.allowed else report.primary_code)
            self._plans[plan.plan_id] = plan
            logger.info(
                "command_plan_created: plan=%s project=%s program=%s "
                "origin=%s allowed=%s state=%s risk=%s codes=%s",
                plan.plan_id, plan.project_id, request.program,
                request.origin, report.allowed, state, report.risk,
                ",".join(report.codes) or "-")
            return plan

    def propose(self, project_id: int, question: str, *,
                text: Optional[str] = None) -> List[CommandPlan]:
        """Turn one model answer into plans awaiting the user.

        Each proposed command is validated here exactly like a user
        request. A legal read-only git proposal becomes a ``draft`` plan
        that only the user can confirm and authorize (nothing runs on the
        model's say-so); a proposal that breaks the grammar — a python
        command, an unlisted subcommand or option, an injection attempt —
        becomes a terminal ``refused`` plan carrying the reason. With
        ``text=None`` the model is not called (this layer has no AI
        dependency) and an empty list comes back. A malformed answer
        raises :class:`~.exceptions.ProposalFormatError`.
        """
        if isinstance(project_id, bool) or not isinstance(project_id, int):
            raise ArgumentError("project_id must be an int")
        if not isinstance(question, str):
            raise ArgumentError("question must be a str")
        if text is None:
            return []
        parsed = parse_proposal(text, project_id=project_id)
        plans = []
        for request in parsed.commands:
            plans.append(self.create_plan(CommandRequest(
                program=request.program, args=request.args,
                cwd=request.cwd, origin=ORIGIN_AI, project_id=project_id,
                reason=request.reason, basis=request.basis)))
        logger.info("command_proposals_parsed: project=%s count=%d "
                    "note_chars=%d", project_id, len(plans),
                    len(parsed.note))
        return plans

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------
    def confirm(self, plan_id: str, *, confirmed_by: str = ORIGIN_USER
                ) -> CommandPlan:
        """``draft → pending_confirm``: ready to be authorized.

        ``confirmed_by`` names who may authorize next; :data:`CONFIRMERS`
        fixes it for this version. This is **not** the user's confirmation
        of execution — that is :meth:`authorize`.
        """
        if confirmed_by not in CONFIRMERS:
            raise PlanStateError("only the user may confirm a plan",
                                 code=CODE_PLAN_NOT_CONFIRMABLE)
        with self._lock:
            plan = self._current(plan_id)
            if not plan.allowed:
                raise PlanStateError(
                    "a refused plan cannot be made pending confirmation",
                    code=CODE_PLAN_NOT_CONFIRMABLE)
            self._check_open_age(plan)
            return self._move(plan, STATE_PENDING_CONFIRM,
                              reason="ready for the user's authorization")

    def authorize(self, plan_id: str, *,
                  expected_hash: Optional[str] = None) -> CommandPlan:
        """``pending_confirm → authorized``: the user's explicit act.

        Re-validates the request. When the recomputed spec hash differs
        from the plan's — or from ``expected_hash`` when the GUI passes
        what it displayed — the plan is expired, and the caller is told
        so with ``command_plan_stale``.

        With an identity checker that can prove a target
        (:attr:`strict_identity`), the target is inspected here and an
        unproven executable or directory **refuses** the authorization:
        the plan is not moved, not deleted and stays open — the user's
        proposal is preserved, and the same plan may be authorized again
        once the target can be proven (D2). The proven identity is stored
        as the snapshot ``start_run`` re-verifies.

        A successful authorization atomically expires the plan authorized
        before it (``command_plan_superseded``): the current intent is the
        only startable one.
        """
        with self._lock:
            plan = self._current(plan_id)
            if plan.state == STATE_DRAFT:
                raise PlanStateError("a plan must be confirmed before it "
                                     "can be authorized",
                                     code=CODE_PLAN_NOT_CONFIRMABLE)
            if plan.state != STATE_PENDING_CONFIRM:
                self._refuse(plan, "authorize from state %r is not allowed"
                             % plan.state, CODE_PLAN_INVALID_TRANSITION)
            self._check_open_age(plan)
            if not plan.allowed or plan.spec is None:
                self._refuse(plan, "a refused plan cannot be authorized",
                             CODE_PLAN_STALE)
            root = self._project_root(plan.project_id)
            fresh = validate_request(plan.request, project_root=root,
                                     executable=None)
            current_hash = plan.spec_hash
            changed = (not fresh.allowed or fresh.spec is None
                       or fresh.spec.spec_hash != current_hash
                       or (expected_hash is not None
                           and expected_hash != current_hash))
            if changed:
                self._move(plan, STATE_EXPIRED,
                           reason="the request changed since it was shown",
                           code=CODE_PLAN_STALE)
                logger.warning("command_authorize_refused: plan=%s code=%s",
                               plan_id, CODE_PLAN_STALE)
                raise PlanStateError(
                    "the plan no longer matches what was shown; build a new "
                    "one", code=CODE_PLAN_STALE)
            spec = plan.spec
            snapshot: Optional[IdentityReport] = None
            if spec is not None and self._strict_identity():
                snapshot = self._identity.inspect(
                    spec.executable, project_root=root or "", cwd=spec.cwd)
                refusal = authorization_refusal(snapshot)
                if refusal:
                    # D2: refuse, keep the proposal exactly where it is.
                    logger.warning(
                        "command_authorize_refused: plan=%s code=%s state=%s",
                        plan_id, refusal, plan.state)
                    raise PlanStateError(
                        "the target's identity cannot be proven; the plan is "
                        "kept and can be authorized once it can be",
                        code=refusal)
            target = self._move(plan, STATE_AUTHORIZED,
                                reason="authorized by the user")
            self._expire_previous_authorization(target.plan_id)
            self._authorized = target.plan_id
            if snapshot is not None:
                self._snapshots[target.plan_id] = snapshot
                self._snapshot_roots[target.plan_id] = root or ""
            logger.info("command_authorized: plan=%s project=%s program=%s "
                        "risk=%s proven=%s", target.plan_id, target.project_id,
                        target.request.program, target.risk,
                        None if snapshot is None else snapshot.proven)
            return target

    def refuse(self, plan_id: str, *, reason: str = "") -> CommandPlan:
        """``draft|pending_confirm|authorized → refused`` (a "no")."""
        with self._lock:
            plan = self._current(plan_id)
            target = self._move(plan, STATE_REFUSED,
                                reason=reason or "refused by the user",
                                code=CODE_PLAN_NOT_CONFIRMABLE)
            self._clear_markers(plan.plan_id)
            return target

    def expire(self, plan_id: str, *, reason: str = "") -> CommandPlan:
        """Void an open plan (project switch, edited args, a new plan)."""
        with self._lock:
            plan = self._current(plan_id)
            target = self._move(plan, STATE_EXPIRED,
                                reason=reason or "superseded")
            self._clear_markers(plan.plan_id)
            return target

    def edit_args(self, plan_id: str, new_args: Sequence[str], *,
                  cwd: Optional[str] = None,
                  timeout_seconds: Optional[int] = None) -> CommandPlan:
        """A new ``draft`` for the same request with edited arguments.

        The old plan is expired first, then a new plan with a new id is
        built from the edited request and validated afresh — never the
        other way round, so the old plan can never be authorized after the
        user has changed what would run.
        """
        if isinstance(new_args, str):
            raise ArgumentError("new_args must be a sequence, not a string")
        new_args = tuple(new_args)
        with self._lock:
            plan = self._current(plan_id)
            if plan.state not in (STATE_DRAFT, STATE_PENDING_CONFIRM):
                self._refuse(plan, "arguments can only be edited before the "
                                  "plan is authorized", CODE_PLAN_STALE)
            old_request = plan.request
            self.expire(plan_id, reason="arguments were edited")
            edited_plan = self.create_plan(CommandRequest(
                program=old_request.program, args=new_args,
                cwd=old_request.cwd if cwd is None else cwd,
                origin=old_request.origin,
                timeout_seconds=(old_request.timeout_seconds
                                 if timeout_seconds is None
                                 else timeout_seconds),
                env=old_request.env, project_id=old_request.project_id,
                reason=old_request.reason, basis=old_request.basis))
            if edited_plan.plan_id != plan_id:
                stored = CommandPlan(
                    plan_id=edited_plan.plan_id,
                    project_id=edited_plan.project_id,
                    request=edited_plan.request, report=edited_plan.report,
                    state=edited_plan.state, version=edited_plan.version,
                    supersedes=(plan_id,), created_at=edited_plan.created_at,
                    updated_at=edited_plan.updated_at,
                    reason=edited_plan.reason, code=edited_plan.code)
                self._plans[stored.plan_id] = stored
                edited_plan = stored
            logger.info("command_plan_edited: old=%s new=%s", plan_id,
                        edited_plan.plan_id)
            return edited_plan

    # ------------------------------------------------------------------
    # The gate
    # ------------------------------------------------------------------
    def start_run(self, plan_id: str) -> Tuple[CommandPlan, RunRecord]:
        """Run one authorized plan exactly once, or refuse and say why.

        Returns ``(finished_plan, record)`` when the plan was started and
        its run ended (by completion, timeout or cancellation), or raises
        :class:`~.exceptions.PlanStateError` carrying a stable code when
        it was not started. The four refusal kinds that leave the plan
        usable are ``command_busy`` (the single slot is taken),
        ``command_launch_unavailable`` (this host may not launch) and the
        state refusals; the guard failures that make the plan unstartable
        move it to a terminal state first (§2.4 of the design).

        Two short locked sections and a launch between them: the atomic
        ``authorized → running`` plus the ``_starting`` reservation
        happen under the lock (so sixteen concurrent callers yield one
        start and fifteen ``command_busy``), the process is created
        outside it (so the GUI never waits on fork/exec), and a ``finally``
        section always closes the operation — a launch that raises becomes
        a ``failed`` record, never a stuck ``running`` plan.
        """
        cancel_event = threading.Event()
        # ``_starting`` is the reservation: it is taken in the same locked
        # instant that decides the transition, and released only *after*
        # ``running`` is cleared in the same ``finish_run`` pass. So the
        # single slot is never free while a run of this plan is in flight
        # — not for a caller in ``start_run``, and not for one arriving
        # between ``_starting`` and the run's own finish, which is the
        # gap that used to be misread as "already started".
        refusal: Optional[PlanStateError] = None
        with self._lock:
            plan = self._current(plan_id)
            # The slot first: a second start of any plan — this one
            # included — is ``command_busy``, so sixteen concurrent
            # callers see one start and fifteen refusals of one kind.
            if self._running is not None or self._starting is not None:
                refusal = PlanStateError("another command is already running",
                                         code=CODE_COMMAND_BUSY)
            elif plan.state != STATE_AUTHORIZED:
                refusal = self._plan_state_refusal(plan)
            elif plan.spec is None:
                refusal = PlanStateError("the plan has no command to start",
                                         code=CODE_PLAN_STALE)
            elif not self._launcher.launch_supported():
                # Refusal, not a state change: the plan stays usable and
                # the call says why nothing ran (decision 6). Asked before
                # the guards so an unstartable plan hears its own reason.
                logger.warning(
                    "command_start_unavailable: plan=%s code=%s",
                    plan_id, CODE_LAUNCH_UNAVAILABLE)
                refusal = PlanStateError(
                    "real process execution is not available on this host "
                    "(it cannot be proven safe here)",
                    code=CODE_LAUNCH_UNAVAILABLE)
            else:
                spec = plan.spec
                root = self._project_root(plan.project_id)
                guard = self._check_spec_unchanged(plan, root)
                if guard is None:
                    guard = self._check_target_before_start(
                        plan, spec, root)
                if guard is not None:
                    terminal_reason, message, code = guard
                    self._refuse(plan, message, code,
                                 terminal_reason=terminal_reason)
                    refusal = PlanStateError(message, code=code)
            if refusal is None:
                moved = self._move(plan, STATE_RUNNING,
                                   reason="the user started the run")
                self._starting = moved.plan_id
                self._starting_since = time.monotonic()
                self._authorized = None
                self._cancel_event.clear()
                self._cancel_event = cancel_event
                started_at = moved.updated_at
                executable, argv = spec.executable, spec.argv
                cwd_abs = _absolute_cwd(root, spec.cwd)
                env = build_environment(request_pairs=spec.env)
                timeout = float(spec.timeout_seconds)
                project_root = root or ""
        if refusal is not None:
            raise refusal

        started = time.monotonic()
        try:
            handle = self._launcher.launch(
                executable=executable, argv=argv, cwd=cwd_abs, env=env,
                timeout_seconds=timeout, cancel_event=cancel_event)
            raw = handle.wait()
        except LaunchUnavailable as error:
            raw = _failed_result(CODE_LAUNCH_UNAVAILABLE, str(error), started)
        except Exception as error:                       # noqa: BLE001
            # Whatever the launcher or the process layer threw, the run
            # ends here and is recorded — never left ``running``.
            logger.exception("command_launch_failed: plan=%s", plan_id)
            raw = _failed_result(CODE_PROCESS_FAILED,
                                 f"the process layer failed: "
                                 f"{type(error).__name__}", started)
        finally:
            with self._lock:
                self._starting = None
                self._starting_since = None
            logger.debug("command_starting_guard_cleared: plan=%s", plan_id)

        with self._lock:
            finished, record = self.finish_run(
                plan_id, to_outcome(raw), started_at=started_at)
        logger.info("command_run_completed: plan=%s status=%s exit=%s "
                    "elapsed_ms=%s", plan_id, record.outcome.status,
                    record.outcome.exit_code, record.outcome.elapsed_ms)
        return finished, record

    def finish_run(self, plan_id: str, outcome: RunOutcome, *,
                   started_at: Optional[datetime] = None
                   ) -> Tuple[CommandPlan, RunRecord]:
        """``running →`` a terminal state, plus one history record.

        The executor calls this when a run ends; tests call it too.
        ``done`` → ``finished``, ``timeout`` → ``timeout``,
        ``cancelled`` → ``cancelled``, anything else → ``failed``.

        ``started_at`` is optional and defaults to "now", exactly B1's
        behaviour, so B1's call shape ``(plan_id, outcome)`` is unchanged;
        the executor passes the moment the plan moved to ``running`` so a
        record shows the real span (D1).
        """
        if not isinstance(outcome, RunOutcome):
            raise ArgumentError("outcome must be a RunOutcome")
        target_state = {
            "done": STATE_FINISHED, "timeout": STATE_TIMEOUT,
            "cancelled": STATE_CANCELLED}.get(outcome.status, STATE_FAILED)
        with self._lock:
            plan = self._current(plan_id)
            if plan.state != STATE_RUNNING:
                raise PlanStateError("only a running plan can finish",
                                     code=CODE_PLAN_INVALID_TRANSITION)
            spec = plan.spec
            finished = self._move(plan, target_state,
                                  reason=f"run ended: {outcome.status}",
                                  code=outcome.code)
            # The slot is released in the same pass that records the
            # terminal state: ``_starting`` goes first, then ``_running``,
            # and both under one lock, so no caller can observe a plan
            # that already ran while its slot still reads taken.
            self._starting = None
            self._starting_since = None
            self._running = None
            record = RunRecord(
                plan_id=plan.plan_id, spec_hash=spec.spec_hash,
                program=spec.program, argv=spec.argv, cwd=spec.cwd,
                origin=plan.request.origin,
                started_at=started_at if started_at is not None else _now(),
                finished_at=_now(), outcome=outcome)
            self._records.append(record)
            if len(self._records) > MAX_RECORDS_KEPT:
                del self._records[:-MAX_RECORDS_KEPT]
            history = self._history
            logger.info("command_run_finished: plan=%s status=%s exit=%s",
                        plan.plan_id, outcome.status, outcome.exit_code)
        if history is not None:
            # Outside the lock and after the state is final: a slow or
            # broken history file can neither block a caller nor change
            # what the run was. ``append`` never raises.
            try:
                history.append(record)
            except Exception:                        # noqa: BLE001
                logger.exception("command_history_append_failed: plan=%s",
                                 record.plan_id)
        return finished, record

    # ------------------------------------------------------------------
    # Execution control (the launcher's cancel source)
    # ------------------------------------------------------------------
    def cancel_current(self) -> bool:
        """Ask the in-flight run (if any) to end; ``True`` if one was."""
        with self._lock:
            event = self._cancel_event
        event.set()
        if self._running is not None or self._starting is not None:
            logger.info("command_cancel_requested")
            return True
        return False

    def stop_all(self) -> None:
        """Cancel whatever runs — the window is closing.

        The launch thread's own ``finally`` still records the terminal
        state; this method never touches the plan itself, so the record is
        written exactly once, by the thread that owns the run.
        """
        self.cancel_current()
        logger.info("command_stop_all")

    def starting_plan(self) -> Optional[CommandPlan]:
        """The plan in its launch window (between ``running`` and finish)."""
        with self._lock:
            return (self._plans.get(self._starting)
                    if self._starting else None)

    def starting_seconds(self) -> Optional[float]:
        """How long ``_starting`` has been held (``None`` when free)."""
        with self._lock:
            if self._starting_since is None:
                return None
            return time.monotonic() - self._starting_since

    def snapshot_for(self, plan_id: str) -> Optional[IdentityReport]:
        """The identity photographed at authorization (read-only view)."""
        with self._lock:
            return self._snapshots.get(plan_id)

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    def plan(self, plan_id: str) -> Optional[CommandPlan]:
        with self._lock:
            return self._plans.get(plan_id)

    def open_plans(self) -> Tuple[CommandPlan, ...]:
        """Draft, pending-confirmation and authorized plans, oldest first."""
        with self._lock:
            return tuple(plan for plan in self._plans.values()
                         if plan.state in OPEN_STATES)

    def refused_plans(self) -> Tuple[CommandPlan, ...]:
        with self._lock:
            return tuple(plan for plan in self._plans.values()
                         if plan.state == STATE_REFUSED)

    def authorized_plan(self) -> Optional[CommandPlan]:
        with self._lock:
            return (self._plans.get(self._authorized)
                    if self._authorized else None)

    def running_plan(self) -> Optional[CommandPlan]:
        with self._lock:
            return (self._plans.get(self._running)
                    if self._running else None)

    def records(self) -> Tuple[RunRecord, ...]:
        with self._lock:
            return tuple(self._records)

    def forget_project(self, project_id: int) -> Tuple[CommandPlan, ...]:
        """Expire every open plan of a project (a project switch)."""
        with self._lock:
            expired = []
            for plan in self.open_plans():
                if plan.project_id == project_id:
                    expired.append(self._move(
                        plan, STATE_EXPIRED,
                        reason="the project selection changed"))
                    self._clear_markers(plan.plan_id)
            return tuple(expired)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _project_root(self, project_id: Optional[int]) -> Optional[str]:
        if self._root_for is None or project_id is None:
            return None
        try:
            root = self._root_for(project_id)
        except Exception:  # noqa: BLE001 - no root means no candidates
            logger.exception("project_root_for failed for project %s",
                             project_id)
            return None
        return str(root) if root else None

    def _current(self, plan_id: str) -> CommandPlan:
        plan = self._plans.get(plan_id) if isinstance(plan_id, str) else None
        if plan is None:
            raise PlanStateError("unknown plan", code=CODE_PLAN_STALE)
        return plan

    def _check_open_age(self, plan: CommandPlan) -> None:
        """An open plan older than the window is expired, then refused."""
        stamp = plan.updated_at or plan.created_at
        if stamp is None:
            return
        if _now() - stamp > timedelta(minutes=self._open_minutes):
            self._move(plan, STATE_EXPIRED,
                       reason="the plan stayed open too long",
                       code=CODE_PLAN_STALE)
            self._clear_markers(plan.plan_id)
            raise PlanStateError("the plan has expired", code=CODE_PLAN_STALE)

    def _move(self, plan: CommandPlan, state: str, *, reason: str = "",
              code: str = "") -> CommandPlan:
        allowed = TRANSITIONS.get(plan.state, ())
        if state not in allowed:
            raise PlanStateError(
                f"{plan.state!r} → {state!r} is not an allowed transition",
                code=CODE_PLAN_INVALID_TRANSITION)
        moved = plan.with_state(state, reason=reason, code=code)
        self._plans[moved.plan_id] = moved
        return moved

    def _clear_markers(self, plan_id: str) -> None:
        if self._authorized == plan_id:
            self._authorized = None
        # The snapshot belongs to the authorization; it must not survive
        # the plan it photographs (no leak into a later authorization).
        self._snapshots.pop(plan_id, None)
        self._snapshot_roots.pop(plan_id, None)

    def _refuse(self, plan: CommandPlan, message: str, code: str,
                *, terminal_reason: str = "") -> None:
        """Record where a refusal leaves the plan, then raise it.

        A refusal never silently changes an open plan's state except
        where the plan has become unusable (``terminal_reason`` given:
        the plan is moved there first, e.g. ``expired``/``failed`` so it
        cannot be retried); otherwise the caller still sees the same plan
        afterwards.
        """
        if terminal_reason:
            self._move(plan, _TERMINAL_FOR[terminal_reason],
                       reason=terminal_reason,
                       code=code)
            self._clear_markers(plan.plan_id)
        raise PlanStateError(message, code=code)

    # ------------------------------------------------------------------
    # Execution-layer guards (inside the lock, before any launch)
    # ------------------------------------------------------------------
    def _strict_identity(self) -> bool:
        """Whether this checker's verdicts should gate authorization."""
        return bool(getattr(self._identity, "strict_identity", False))

    def _expire_previous_authorization(self, new_plan_id: str) -> None:
        """Atomically expire a previously authorized plan (§2.6)."""
        if self._authorized and self._authorized != new_plan_id:
            old = self._plans.get(self._authorized)
            if old is not None and old.state == STATE_AUTHORIZED:
                expired = self._move(
                    old, STATE_EXPIRED,
                    reason="superseded by a newer authorization",
                    code=CODE_PLAN_SUPERSEDED)
                logger.warning("command_authorization_superseded: old=%s",
                               expired.plan_id)

    def _plan_state_refusal(self, plan: CommandPlan) -> PlanStateError:
        """B1's refusal for a plan that is not in ``authorized``."""
        if plan.state in (STATE_RUNNING, STATE_FINISHED, STATE_TIMEOUT,
                          STATE_CANCELLED, STATE_FAILED):
            return PlanStateError("this plan has already been started",
                                  code=CODE_PLAN_ALREADY_RUN)
        return PlanStateError("start from state %r is not allowed"
                              % plan.state,
                              code=CODE_PLAN_INVALID_TRANSITION)

    def _check_spec_unchanged(self, plan: CommandPlan,
                              root: Optional[str]) -> None:
        """The request still validates to the authorized spec hash."""
        fresh = validate_request(plan.request, project_root=root,
                                 executable=None)
        current_hash = plan.spec_hash
        if not fresh.allowed or fresh.spec is None \
                or fresh.spec.spec_hash != current_hash:
            self._refuse(
                plan, "the plan no longer matches what was shown; build a "
                      "new one", CODE_PLAN_STALE,
                terminal_reason="the request changed since it was shown")

    def _check_target_before_start(self, plan: CommandPlan, spec: CommandSpec,
                                   root: Optional[str]
                                   ) -> Optional[Tuple[str, str, str]]:
        """Re-verify the snapshot and audit git's configuration (§2.3)."""
        snapshot = self._snapshots.get(plan.plan_id)
        if snapshot is None and self._strict_identity():
            # An authorized plan without a photograph means the checker
            # that authorized it is gone; refuse rather than assume.
            return ("the target could not be re-verified",
                    "the plan has no identity to verify against",
                    CODE_PLAN_STALE)
        if snapshot is not None:
            fresh = self._identity.inspect(
                spec.executable, project_root=root or "", cwd=spec.cwd)
            before = snapshot.executable_identity
            after = fresh.executable_identity
            changed = (before is None or after is None) or (
                before.path, before.device, before.inode, before.size,
                before.sha256) != (
                after.path, after.device, after.inode, after.size,
                after.sha256)
            if changed or fresh.executable_state != "proven":
                return ("the executable changed since it was authorized",
                        "the executable changed since it was authorized",
                        CODE_EXECUTABLE_CHANGED_RUN)
            if fresh.cwd_state != "proven":
                return ("the working directory can no longer be proven",
                        "the working directory can no longer be proven",
                        CODE_CWD_UNPROVEN_RUN)
        reasons = self._git_config_reasons(root)
        if reasons:
            return ("git configuration is unsafe",
                    "git configuration may run another program: "
                    + ", ".join(reasons[:3]), CODE_GIT_CONFIG_UNSAFE)
        return None

    def _git_config_reasons(self, root: Optional[str]) -> Tuple[str, ...]:
        """Reasons git's configuration is unsafe; empty for a safe tree.

        Read on every start, never cached (R7). When the checker does not
        implement the audit the answer is empty and the executor's other
        guards still stand — B1's default checker runs nothing at all.
        """
        auditor = getattr(self._identity, "git_config_unsafe", None)
        if auditor is None or not self._strict_identity():
            return ()
        try:
            return tuple(auditor(root))
        except Exception:                     # noqa: BLE001 - audit failed
            logger.exception("git config audit failed for root=%s", root)
            return ("config-audit-failed",)


__all__ = ["CONFIRMERS", "OPEN_STATES", "CommandRunService"]
