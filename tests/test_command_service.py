"""The plan state machine and the single-use gate (Task F4-B1/B2-A).

No process is ever started here: these cases drive the service with its
**default** launcher and no process factory, so ``start_run`` either stops
at ``command_launch_unavailable`` (a host the probe cannot prove) or at
``command_process_failed`` (no factory configured — the default launcher
builds its POSIX factory only where the host is provable) before any
process could be created. The concurrency case uses threads on one
service object; nothing else leaves this process. The execution paths
(start, guards, records) are exercised with the stand-in launcher in
``test_command_runner.py``.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta

import pytest

from app.projects.command_runs.exceptions import (
    ArgumentError, PlanStateError, ProposalFormatError,
)
from app.projects.command_runs import launcher
from app.projects.command_runs.identity import CODE_IDENTITY_UNPROVEN
from app.projects.command_runs.models import (
    CODE_PLAN_INVALID_TRANSITION, CODE_PLAN_NOT_CONFIRMABLE, CODE_PLAN_STALE,
    MAX_RECORDS_KEPT, ORIGIN_AI, ORIGIN_USER, RUN_CANCELLED, RUN_DONE,
    RUN_FAILED, RUN_TIMEOUT, CommandPlan, CommandRequest, RunOutcome,
    STATE_AUTHORIZED, STATE_CANCELLED, STATE_DRAFT, STATE_EXPIRED,
    STATE_FAILED, STATE_FINISHED, STATE_PENDING_CONFIRM, STATE_REFUSED,
    STATE_RUNNING, STATE_TIMEOUT, TRANSITIONS,
)
from app.projects.command_runs.runner import (
    CODE_LAUNCH_UNAVAILABLE, CODE_PROCESS_FAILED,
)
from app.projects.command_runs.service import CommandRunService

ROOT = r"D:\work\demo"

#: What the default (no injected factory) launcher answers before any
#: process: the host gate, or the missing production factory on a host
#: that passed the gate but is driven here without one.
_NO_PROCESS_CODE = (CODE_PROCESS_FAILED if launcher.launch_supported()
                    else CODE_LAUNCH_UNAVAILABLE)


def _svc(**kwargs):
    kwargs.setdefault("project_root_for", lambda project_id: ROOT)
    return CommandRunService(**kwargs)


def _request(program="git", args=("status",), *, origin=ORIGIN_USER):
    return CommandRequest(program=program, args=tuple(args), origin=origin,
                          project_id=1)


def _authorized(svc, *, args=("status",)):
    plan = svc.create_plan(_request(args=args))
    svc.confirm(plan.plan_id)
    return svc.authorize(plan.plan_id)


def _assert_refused(call, code):
    with pytest.raises(PlanStateError) as raised:
        call()
    assert raised.value.code == code
    return raised.value


# ----------------------------------------------------------------------
# Creation
# ----------------------------------------------------------------------
def test_an_allowed_request_creates_a_draft():
    svc = _svc()
    plan = svc.create_plan(_request())
    assert plan.state == STATE_DRAFT
    assert plan.allowed is True
    assert plan.spec is not None
    assert svc.open_plans() == (plan,)


def test_a_refused_request_is_stored_terminal_and_listed():
    svc = _svc()
    plan = svc.create_plan(_request("git", ["clean", "-fdx"]))
    assert plan.state == STATE_REFUSED
    assert plan.code
    assert plan.allowed is False
    assert plan not in svc.open_plans()
    assert plan in svc.refused_plans()


@pytest.mark.parametrize("request_", [
    CommandRequest(program="cmd", args=("/c", "dir"), project_id=1),
    CommandRequest(program="python", args=("-c", "x"), project_id=1),
    CommandRequest(program="git", args=("status",), cwd="..", project_id=1),
    CommandRequest(program="git", args=("status",), timeout_seconds=999,
                   project_id=1),
])
def test_each_refusal_kind_is_stored_not_raised(request_):
    plan = _svc().create_plan(request_)
    assert plan.state == STATE_REFUSED
    assert plan.report.codes


def test_an_ai_git_proposal_is_a_draft_awaiting_the_user():
    plan = _svc().create_plan(_request(origin=ORIGIN_AI))
    assert plan.state == STATE_DRAFT
    assert plan.allowed is True
    assert plan.request.origin == ORIGIN_AI


def test_an_ai_python_proposal_is_refused_at_creation():
    plan = _svc().create_plan(CommandRequest(
        program="python", args=("-c", "x"), origin=ORIGIN_AI, project_id=1))
    assert plan.state == STATE_REFUSED
    assert "command_ai_proposal_refused" in plan.report.codes


def test_a_malformed_request_is_an_api_misuse():
    svc = _svc()
    with pytest.raises(ArgumentError):
        svc.create_plan("git status")
    with pytest.raises(ArgumentError):
        svc.create_plan(CommandRequest(program="git"))


def test_propose_without_a_model_answer_creates_nothing():
    assert _svc().propose(1, "为什么？") == []


def test_propose_stores_git_proposals_as_drafts_for_the_user():
    svc = _svc()
    text = json.dumps({"commands": [
        {"program": "git", "args": ["status", "--short"], "reason": "r"},
        {"program": "git", "args": ["log", "-n5", "--oneline"]}], "note": "n"})
    plans = svc.propose(1, "为什么？", text=text)
    assert len(plans) == 2
    for plan in plans:
        assert plan.state == STATE_DRAFT
        assert plan.request.origin == ORIGIN_AI
        assert plan.allowed is True
    assert len(svc.open_plans()) == 2


def test_propose_keeps_illegal_proposals_refused():
    svc = _svc()
    text = json.dumps({"commands": [
        {"program": "git", "args": ["clean", "-fdx"]},
        {"program": "python", "args": ["-c", "print(1)"]},
        {"program": "cmd", "args": ["/c", "dir"]}]})
    plans = svc.propose(1, "q", text=text)
    assert len(plans) == 3
    for plan in plans:
        assert plan.state == STATE_REFUSED
    assert "command_arg_not_allowed" in plans[0].report.codes
    assert "command_ai_proposal_refused" in plans[1].report.codes
    assert "command_program_unknown" in plans[2].report.codes
    assert svc.open_plans() == ()


def test_a_proposal_can_only_reach_authorization_through_the_user():
    svc = _svc()
    plan = svc.propose(1, "q", text=json.dumps({"commands": [
        {"program": "git", "args": ["status"]}]}))[0]
    assert plan.state == STATE_DRAFT
    _assert_refused(lambda: svc.authorize(plan.plan_id),
                    CODE_PLAN_NOT_CONFIRMABLE)
    _assert_refused(lambda: svc.start_run(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)
    assert svc.confirm(plan.plan_id).state == STATE_PENDING_CONFIRM


def test_propose_rejects_a_malformed_answer():
    with pytest.raises(ProposalFormatError):
        _svc().propose(1, "q", text="{not json")


# ----------------------------------------------------------------------
# The happy path
# ----------------------------------------------------------------------
def test_draft_confirm_authorize_then_the_launch_refusal():
    svc = _svc()
    plan = svc.create_plan(_request())
    pending = svc.confirm(plan.plan_id)
    assert pending.state == STATE_PENDING_CONFIRM
    assert pending.version == plan.version + 1

    authorized = svc.authorize(plan.plan_id)
    assert authorized.state == STATE_AUTHORIZED
    assert svc.authorized_plan() == authorized

    # The executor exists, but with the default launcher and no process
    # factory this run stops before a process: the host is unprovable, or
    # (where it is provable) no real target was proven by this checker.
    with pytest.raises(PlanStateError) as raised:
        svc.start_run(plan.plan_id)
    assert raised.value.code in (
        CODE_LAUNCH_UNAVAILABLE, CODE_PROCESS_FAILED, CODE_IDENTITY_UNPROVEN)
    if raised.value.code == CODE_LAUNCH_UNAVAILABLE:
        # A refusal that leaves the plan exactly where it was.
        assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED
        assert svc.authorized_plan() is not None
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    assert svc.records() == ()


def test_finish_run_completes_a_running_plan_and_writes_one_record():
    """The B2 shape, driven directly: the service is unchanged by it."""
    svc = _svc()
    plan = _authorized(svc)
    svc._move(svc.plan(plan.plan_id), STATE_RUNNING)
    finished, record = svc.finish_run(plan.plan_id, RunOutcome(
        status=RUN_DONE, exit_code=0, stdout_tail="ok"))
    assert finished.state == STATE_FINISHED
    assert record.plan_id == plan.plan_id
    assert record.spec_hash == plan.spec_hash
    assert svc.records() == (record,)


def test_the_plan_object_is_immutable_across_transitions():
    svc = _svc()
    plan = svc.create_plan(_request())
    pending = svc.confirm(plan.plan_id)
    assert plan.state == STATE_DRAFT          # the old object is unchanged
    assert pending is not plan
    assert pending.plan_id == plan.plan_id


# ----------------------------------------------------------------------
# 未授权执行拒绝 — start_run before authorization
# ----------------------------------------------------------------------
@pytest.mark.parametrize("prepare,calls", [
    ("draft", ()),
    ("pending", ("confirm",)),
])
def test_an_unauthorized_plan_cannot_start(prepare, calls):
    svc = _svc()
    plan = svc.create_plan(_request())
    for call in calls:
        getattr(svc, call)(plan.plan_id)
    _assert_refused(lambda: svc.start_run(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)
    assert svc.plan(plan.plan_id).state in (STATE_DRAFT,
                                            STATE_PENDING_CONFIRM)


def test_a_refused_plan_cannot_be_confirmed_or_authorized_or_started():
    svc = _svc()
    plan = svc.create_plan(_request("git", ("clean", "-fdx")))
    assert plan.state == STATE_REFUSED
    _assert_refused(lambda: svc.confirm(plan.plan_id),
                    CODE_PLAN_NOT_CONFIRMABLE)
    _assert_refused(lambda: svc.authorize(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)
    _assert_refused(lambda: svc.start_run(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)


def test_a_draft_cannot_be_authorized_without_confirmation():
    svc = _svc()
    plan = svc.create_plan(_request())
    _assert_refused(lambda: svc.authorize(plan.plan_id),
                    CODE_PLAN_NOT_CONFIRMABLE)


def test_only_the_user_may_confirm():
    svc = _svc()
    plan = svc.create_plan(_request())
    _assert_refused(lambda: svc.confirm(plan.plan_id, confirmed_by=ORIGIN_AI),
                    CODE_PLAN_NOT_CONFIRMABLE)
    assert svc.plan(plan.plan_id).state == STATE_DRAFT


# ----------------------------------------------------------------------
# start_run with the default launcher — no process factory here, so the
# run stops before a process on every host (B2-B opened the build gate;
# these service cases still inject nothing and prove nothing)
# ----------------------------------------------------------------------
def test_start_run_refuses_when_the_host_cannot_launch():
    svc = _svc()
    plan = _authorized(svc)
    expected = _NO_PROCESS_CODE
    with pytest.raises(PlanStateError) as raised:
        svc.start_run(plan.plan_id)
    # The production launcher refused — never a silent success.
    assert raised.value.code == _NO_PROCESS_CODE
    # The plan stays authorized, usable, and unclaimed.
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED
    assert svc.plan(plan.plan_id).plan_id == plan.plan_id
    assert svc.authorized_plan() is not None
    assert svc.running_plan() is None
    assert svc.records() == ()
    assert plan in svc.open_plans()


def test_start_run_does_not_take_the_run_slot_or_block_another_plan():
    svc = _svc()
    first = _authorized(svc)
    _assert_refused(lambda: svc.start_run(first.plan_id), _NO_PROCESS_CODE)
    second = _authorized(svc, args=("log", "-n1"))
    _assert_refused(lambda: svc.start_run(second.plan_id), _NO_PROCESS_CODE)
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    # Authorizing the second superseded the first (§2.6): the old plan is
    # expired by design, never startable again.
    assert svc.plan(first.plan_id).state == STATE_EXPIRED
    assert svc.plan(second.plan_id).state == STATE_AUTHORIZED


def test_start_run_does_not_pollute_the_plan_afterwards():
    svc = _svc()
    plan = _authorized(svc)
    for _ in range(3):
        _assert_refused(lambda: svc.start_run(plan.plan_id), _NO_PROCESS_CODE)
    # Still authorized, unclaimed: a refusal consumed nothing.
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED
    assert svc.plan(plan.plan_id).version == plan.version
    assert svc.records() == ()
    # And it can still be voided like any authorized plan.
    assert svc.expire(plan.plan_id).state == STATE_EXPIRED


def test_start_run_refuses_an_unstarted_plan_still():
    svc = _svc()
    plan = svc.create_plan(_request())
    _assert_refused(lambda: svc.start_run(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)


# ----------------------------------------------------------------------
# 非法状态转换拒绝
# ----------------------------------------------------------------------
def test_every_transition_outside_the_table_is_refused():
    svc = _svc()
    plan = svc.create_plan(_request())
    # The table is the authority: draft may not jump to any later state.
    for state in (STATE_AUTHORIZED, STATE_RUNNING, STATE_FINISHED,
                  STATE_TIMEOUT, STATE_CANCELLED, STATE_FAILED):
        assert state not in TRANSITIONS[STATE_DRAFT]
        _assert_refused(lambda state=state: svc._move(plan, state),
                        CODE_PLAN_INVALID_TRANSITION)


def test_terminal_states_are_terminal():
    for state in (STATE_FINISHED, STATE_TIMEOUT, STATE_CANCELLED,
                  STATE_FAILED, STATE_REFUSED, STATE_EXPIRED):
        assert TRANSITIONS.get(state, ()) == ()


def test_finish_run_needs_a_running_plan():
    svc = _svc()
    plan = _authorized(svc)
    _assert_refused(
        lambda: svc.finish_run(plan.plan_id,
                               RunOutcome(status=RUN_DONE)),
        CODE_PLAN_INVALID_TRANSITION)


def test_an_unknown_plan_is_stale():
    _assert_refused(lambda: _svc().confirm("no-such-plan"), CODE_PLAN_STALE)


def test_finish_run_maps_every_status():
    mapping = {RUN_DONE: STATE_FINISHED, RUN_TIMEOUT: STATE_TIMEOUT,
               RUN_CANCELLED: STATE_CANCELLED, RUN_FAILED: STATE_FAILED}
    for status, expected in mapping.items():
        svc = _svc()
        plan = _authorized(svc)
        svc._move(svc.plan(plan.plan_id), STATE_RUNNING)
        finished, _record = svc.finish_run(plan.plan_id,
                                           RunOutcome(status=status))
        assert finished.state == expected


# ----------------------------------------------------------------------
# 参数编辑后旧计划失效
# ----------------------------------------------------------------------
def test_editing_arguments_expires_the_old_plan_and_supersedes_it():
    svc = _svc()
    plan = svc.create_plan(_request())
    edited = svc.edit_args(plan.plan_id, ("status", "--short"))
    assert edited.plan_id != plan.plan_id
    assert edited.supersedes == (plan.plan_id,)
    assert edited.state == STATE_DRAFT
    assert edited.request.args == ("status", "--short")
    old = svc.plan(plan.plan_id)
    assert old.state == STATE_EXPIRED
    assert old not in svc.open_plans()


def test_an_old_plan_cannot_be_confirmed_after_an_edit():
    svc = _svc()
    plan = svc.create_plan(_request())
    svc.edit_args(plan.plan_id, ("status", "--short"))
    _assert_refused(lambda: svc.confirm(plan.plan_id),
                    CODE_PLAN_INVALID_TRANSITION)


def test_authorized_arguments_cannot_be_edited():
    svc = _svc()
    plan = _authorized(svc)
    _assert_refused(lambda: svc.edit_args(plan.plan_id, ("status", "--short")),
                    CODE_PLAN_STALE)
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED


def test_an_edit_that_breaks_the_grammar_creates_a_refused_plan():
    svc = _svc()
    plan = svc.create_plan(_request())
    edited = svc.edit_args(plan.plan_id, ("clean", "-fdx"))
    assert edited.state == STATE_REFUSED
    assert svc.plan(plan.plan_id).state == STATE_EXPIRED


def test_an_edit_cannot_change_the_program():
    # edit_args copies the request's program; only arguments move.
    svc = _svc()
    plan = svc.create_plan(_request())
    edited = svc.edit_args(plan.plan_id, ("--show-toplevel",))
    assert edited.request.program == "git"


def test_editing_with_a_string_is_an_api_misuse():
    svc = _svc()
    plan = svc.create_plan(_request())
    with pytest.raises(ArgumentError):
        svc.edit_args(plan.plan_id, "status --short")


# ----------------------------------------------------------------------
# Staleness
# ----------------------------------------------------------------------
def test_a_displayed_hash_that_no_longer_matches_expires_the_plan():
    svc = _svc()
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)
    _assert_refused(lambda: svc.authorize(plan.plan_id,
                                          expected_hash="0" * 64),
                    CODE_PLAN_STALE)
    assert svc.plan(plan.plan_id).state == STATE_EXPIRED


def test_the_displayed_hash_is_accepted_when_it_matches():
    svc = _svc()
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)
    authorized = svc.authorize(plan.plan_id, expected_hash=plan.spec_hash)
    assert authorized.state == STATE_AUTHORIZED


def test_an_open_plan_expires_after_the_window():
    svc = _svc(open_minutes=1)
    plan = svc.create_plan(_request())
    # Rewind the stored plan's clock: the same id, an older timestamp.
    made_old = CommandPlan(
        plan_id=plan.plan_id, project_id=plan.project_id,
        request=plan.request, report=plan.report,
        created_at=datetime.now() - timedelta(minutes=5),
        updated_at=datetime.now() - timedelta(minutes=5))
    svc._plans[plan.plan_id] = made_old
    _assert_refused(lambda: svc.confirm(plan.plan_id), CODE_PLAN_STALE)
    assert svc.plan(plan.plan_id).state == STATE_EXPIRED
    assert svc.open_plans() == ()


# ----------------------------------------------------------------------
# Open-plan bookkeeping
# ----------------------------------------------------------------------
def test_refuse_and_expire_close_an_open_plan():
    svc = _svc()
    first = svc.create_plan(_request())
    second = svc.create_plan(_request())
    assert svc.refuse(first.plan_id).state == STATE_REFUSED
    assert svc.expire(second.plan_id).state == STATE_EXPIRED
    assert svc.open_plans() == ()


def test_forget_project_expires_only_that_project():
    svc = _svc()
    mine = svc.create_plan(_request())
    other = svc.create_plan(CommandRequest(program="git", args=("status",),
                                           project_id=2))
    expired = svc.forget_project(1)
    assert [plan.plan_id for plan in expired] == [mine.plan_id]
    assert svc.plan(mine.plan_id).state == STATE_EXPIRED
    assert svc.plan(other.plan_id).state == STATE_DRAFT


def test_records_are_bounded():
    svc = _svc()
    for _ in range(MAX_RECORDS_KEPT + 3):
        plan = _authorized(svc)
        svc._move(svc.plan(plan.plan_id), STATE_RUNNING)
        svc.finish_run(plan.plan_id, RunOutcome(status=RUN_DONE))
    assert len(svc.records()) == MAX_RECORDS_KEPT


def test_a_failing_project_lookup_does_not_break_pytest_detection():
    def explode(_project_id):
        raise RuntimeError("boom")
    svc = CommandRunService(project_root_for=explode)
    plan = svc.create_plan(CommandRequest(program="python_pytest",
                                          args=(), project_id=1))
    assert plan.state == STATE_REFUSED
    assert "command_program_unknown" in plan.report.codes


# ----------------------------------------------------------------------
# 并发状态竞争 — threads on one service, no process
# ----------------------------------------------------------------------
def test_concurrent_start_attempts_at_the_launch_gate_change_nothing():
    svc = _svc()
    plan = _authorized(svc)
    barrier = threading.Barrier(8)
    results = []

    def attempt():
        barrier.wait()
        try:
            svc.start_run(plan.plan_id)
            result = "started"
        except PlanStateError as error:
            result = error.code
        with lock:
            results.append(result)

    lock = threading.Lock()
    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Every call answers the same refusal; none claims the plan or a slot.
    assert results == [CODE_LAUNCH_UNAVAILABLE] * 8
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    assert svc.records() == ()


def test_concurrent_confirmations_move_the_plan_once():
    svc = _svc()
    plan = svc.create_plan(_request())
    barrier = threading.Barrier(6)
    outcomes = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            svc.confirm(plan.plan_id)
            result = STATE_PENDING_CONFIRM
        except PlanStateError as error:
            result = error.code
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes.count(STATE_PENDING_CONFIRM) == 1
    assert svc.plan(plan.plan_id).state == STATE_PENDING_CONFIRM


def test_concurrent_edits_never_leave_two_open_plans_from_one():
    svc = _svc()
    plan = svc.create_plan(_request())
    barrier = threading.Barrier(4)
    created = []
    lock = threading.Lock()

    def attempt(index):
        barrier.wait()
        try:
            edited = svc.edit_args(plan.plan_id,
                                   ("log", f"-n{index + 1}"))
            with lock:
                created.append(edited.plan_id)
        except PlanStateError:
            pass

    threads = [threading.Thread(target=attempt, args=(index,))
               for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert created                       # at least one edit succeeded
    assert svc.plan(plan.plan_id).state == STATE_EXPIRED
    open_from_this = [item for item in svc.open_plans()
                      if item.plan_id == plan.plan_id or plan.plan_id in
                      item.supersedes]
    assert len(open_from_this) == 1
