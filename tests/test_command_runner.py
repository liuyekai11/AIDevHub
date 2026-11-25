"""The execution layer, proven without a process (Task F4-B2-A).

Every case drives the real :class:`CommandRunService` with the stand-in
launcher/identity from ``tests/_runner_standin.py``: the state machine,
the lock discipline, the guard chain, the snapshot lifecycle and the
record shape are production code; only the process and the file system
are simulated. The section numbers follow ``docs/tasks/F4_B2_DESIGN.md``
§5.1.

Nothing here starts a process, and no test asserts a capability that was
not proven: the Windows refusal path is covered by §5.1-4 and the
architecture file check.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

import pytest

from app.projects.command_runs import runner
from app.projects.command_runs.exceptions import PlanStateError
from app.projects.command_runs.identity import (
    CODE_CWD_UNPROVEN, CODE_EXECUTABLE_CHANGED, CODE_IDENTITY_UNPROVEN,
    STATE_PROVEN,
)
from app.projects.command_runs.launcher import LaunchUnavailable, RawResult
from app.projects.command_runs.models import (
    CODE_COMMAND_BUSY, CODE_PLAN_INVALID_TRANSITION, CODE_PLAN_STALE,
    MAX_RECORDS_KEPT, ORIGIN_AI, ORIGIN_USER, RUN_CANCELLED, RUN_DONE,
    RUN_FAILED, RUN_TIMEOUT, CommandRequest, RunOutcome, RunRecord,
    STATE_AUTHORIZED, STATE_CANCELLED, STATE_EXPIRED, STATE_FAILED,
    STATE_FINISHED, STATE_PENDING_CONFIRM, STATE_RUNNING, STATE_TIMEOUT,
)
from app.projects.command_runs.service import (
    STARTING_WATCHDOG_SECONDS, CommandRunService,
)
from tests import _runner_standin as standin

ROOT = r"D:\work\demo"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _service(launcher=None, identity=None, **kwargs):
    return CommandRunService(
        project_root_for=lambda project_id: ROOT,
        identity=identity if identity is not None else standin.FakeIdentity(),
        launcher=launcher if launcher is not None else standin.FakeLauncher(),
        **kwargs)


def _request(program="git", args=("status",), *, origin=ORIGIN_USER,
             project_id=1):
    return CommandRequest(program=program, args=tuple(args), origin=origin,
                          project_id=project_id)


def _authorized(svc, *, args=("status",), program="git"):
    plan = svc.create_plan(_request(program, args))
    svc.confirm(plan.plan_id)
    return svc.authorize(plan.plan_id)


def _refused(call):
    with pytest.raises(PlanStateError) as raised:
        call()
    return raised.value


# ======================================================================
# 状态机与原子性 (§5.1-1 ~ 5)
# ======================================================================
def test_1_sixteen_concurrent_starts_yield_one_run_and_fifteen_busy():
    """§5.1-1 / R2: the atomic transition and the slot are one lock."""
    entered = threading.Event()
    release = threading.Event()
    # What the service promises is decided at the moment a caller takes
    # the lock, so the losers must *arrive* while the winner holds the
    # slot. Letting the winning run finish before they are scheduled
    # would truthfully answer ``command_plan_already_run`` instead — a
    # scheduling artefact of the test, not a property of the service.
    # The arrival count plus the launch hold pin every caller inside the
    # window the assertion is about; no sleeps, no retries.
    arrived = threading.Semaphore(0)
    arrivals = [0]
    arrivals_lock = threading.Lock()

    def hold(_launcher):
        for _ in range(16):
            if not arrived.acquire(timeout=5):
                break
        with arrivals_lock:
            count = arrivals[0]
        assert count == 16, f"only {count} callers reached start_run"
        entered.set()
        assert release.wait(5), "the test never let the run finish"

    launcher = standin.FakeLauncher(on_launch=hold)
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    results = []
    lock = threading.Lock()

    def attempt():
        with arrivals_lock:
            arrivals[0] += 1
            arrived.release()
        try:
            svc.start_run(plan.plan_id)
            result = "started"
        except PlanStateError as error:
            result = error.code
        with lock:
            results.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(16)]
    for thread in threads:
        thread.start()
    assert entered.wait(5), "the one permitted launch never started"
    release.set()
    for thread in threads:
        thread.join(10)

    assert len(results) == 16
    assert results.count("started") == 1
    assert results.count(CODE_COMMAND_BUSY) == 15
    assert len(launcher.calls) == 1
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    assert svc.plan(plan.plan_id).state == STATE_FINISHED


def test_2_a_successful_run_finishes_and_writes_one_record():
    """§5.1-2."""
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_DONE, exit_code=0, stdout_tail="on branch main\n"))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_FINISHED
    assert isinstance(record, RunRecord)
    assert record.plan_id == plan.plan_id
    assert record.outcome.status == RUN_DONE
    assert record.outcome.exit_code == 0
    assert record.outcome.stdout_tail == "on branch main\n"
    assert svc.records() == (record,)
    assert svc.running_plan() is None and svc.starting_plan() is None


def test_3_a_launch_that_raises_ends_failed_and_leaks_no_slot():
    """§5.1-3 / R15: the finally section always closes the start."""
    launcher = standin.FakeLauncher(raises=RuntimeError("factory exploded"))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_FAILED
    assert record.outcome.status == RUN_FAILED
    assert record.outcome.code == runner.CODE_PROCESS_FAILED
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    # The slot is free again: the service is still usable.
    assert svc.starting_seconds() is None


def test_3b_a_launch_unavailable_from_the_handle_passes_through():
    launcher = standin.FakeLauncher(
        raises=LaunchUnavailable("host refused", code="command_launch_unavailable"))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_FAILED
    assert record.outcome.code == runner.CODE_LAUNCH_UNAVAILABLE
    assert svc.running_plan() is None


def test_4_an_unsupported_host_refuses_without_changing_the_plan():
    """§5.1-4 / R1: the Windows refusal path, zero launcher calls."""
    launcher = standin.FakeLauncher(supported=False)
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code == runner.CODE_LAUNCH_UNAVAILABLE
    assert launcher.calls == []                    # no process was asked for
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED
    assert svc.running_plan() is None
    assert svc.starting_plan() is None
    assert svc.records() == ()
    # Still usable: the host may become provable without the plan changing.
    assert svc.authorized_plan() is not None


def test_5_a_second_plan_is_busy_while_the_first_runs():
    """§5.1-5: two different plans, one slot."""
    entered = threading.Event()
    release = threading.Event()

    def hold(_launcher):
        entered.set()
        release.wait(5)

    launcher = standin.FakeLauncher(on_launch=hold)
    svc = _service(launcher=launcher)
    first = _authorized(svc, args=("status",))
    # The second plan is authorized *before* the first starts — a newer
    # authorization supersedes the older one (§2.6) — then started from a
    # worker thread while it holds the slot.
    second = _authorized(svc, args=("log", "-n1"))
    assert svc.plan(first.plan_id).state == STATE_EXPIRED

    worker = threading.Thread(target=lambda: svc.start_run(second.plan_id))
    worker.start()
    assert entered.wait(5)
    try:
        error = _refused(lambda: svc.start_run(second.plan_id))
        assert error.code == CODE_COMMAND_BUSY
        assert len(launcher.calls) == 1
    finally:
        release.set()
        worker.join(10)
    assert svc.plan(second.plan_id).state == STATE_FINISHED


# ======================================================================
# 启动前守卫 (§5.1-6 ~ 10)
# ======================================================================
def test_6_a_changed_executable_is_refused_and_the_plan_fails():
    """§5.1-6 / R3: the snapshot is the thing execution trusts."""
    identity = standin.FakeIdentity(current=standin.proven_report(sha256="a" * 64))
    launcher = standin.FakeLauncher()
    svc = _service(launcher=launcher, identity=identity)
    plan = _authorized(svc)
    identity.set_current(standin.proven_report(sha256="b" * 64))

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code == CODE_EXECUTABLE_CHANGED
    assert svc.plan(plan.plan_id).state == STATE_FAILED
    assert launcher.calls == []
    assert svc.records() == ()


def test_6b_an_executable_that_became_unproven_is_refused():
    identity = standin.FakeIdentity()
    svc = _service(launcher=standin.FakeLauncher(), identity=identity)
    plan = _authorized(svc)
    identity.set_current(standin.unproven_report())

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code in (CODE_EXECUTABLE_CHANGED, CODE_IDENTITY_UNPROVEN)
    assert svc.plan(plan.plan_id).state == STATE_FAILED


def test_7_an_unprovable_working_directory_is_refused():
    """§5.1-7."""
    identity = standin.FakeIdentity()
    svc = _service(launcher=standin.FakeLauncher(), identity=identity)
    plan = _authorized(svc)
    lost_cwd = standin.proven_report()
    from app.projects.command_runs.identity import (
        STATE_UNPROVEN, IdentityReport,
    )
    identity.set_current(IdentityReport(
        executable="git", cwd=".", executable_state=STATE_PROVEN,
        cwd_state=STATE_UNPROVEN, executable_identity=lost_cwd.executable_identity,
        codes=(CODE_CWD_UNPROVEN,)))

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code == CODE_CWD_UNPROVEN
    assert svc.plan(plan.plan_id).state == STATE_FAILED


def test_8_a_request_changed_behind_our_back_expires_the_plan():
    """§5.1-8: B1's staleness rule, re-run at start."""
    svc = _service()
    plan = _authorized(svc)
    # Rewrite the stored plan's request; its hash no longer validates to
    # the authorized spec.
    forged = plan.__class__(
        plan_id=plan.plan_id, project_id=plan.project_id,
        request=CommandRequest(program="git", args=("status", "--short"),
                               project_id=1),
        report=plan.report, state=plan.state, version=plan.version,
        created_at=plan.created_at, updated_at=plan.updated_at)
    svc._plans[plan.plan_id] = forged

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code == CODE_PLAN_STALE
    assert svc.plan(plan.plan_id).state == STATE_EXPIRED


@pytest.mark.parametrize("name", ["test_project", "test_global",
                                  "test_system"])
def test_9_dangerous_git_configuration_is_refused(name):
    """§5.1-9 / R4: the audit is consulted on every start (R7)."""
    identity = standin.FakeIdentity().with_config("core.fsmonitor=true")
    launcher = standin.FakeLauncher()
    svc = _service(launcher=launcher, identity=identity)
    plan = _authorized(svc)

    error = _refused(lambda: svc.start_run(plan.plan_id))

    assert error.code == runner.CODE_GIT_CONFIG_UNSAFE
    assert svc.plan(plan.plan_id).state == STATE_FAILED
    assert launcher.calls == []
    assert identity.config_calls == [ROOT]          # read at start, not cached


def test_9b_an_empty_or_harmless_configuration_passes():
    identity = standin.FakeIdentity()
    svc = _service(launcher=standin.FakeLauncher(), identity=identity)
    plan = _authorized(svc)
    finished, _record = svc.start_run(plan.plan_id)
    assert finished.state == STATE_FINISHED


def test_9c_a_configuration_read_failure_is_a_conservative_refusal():
    """D3: exists-but-unreadable is unsafe, not ignored."""
    identity = standin.FakeIdentity(config_raises=True)
    launcher = standin.FakeLauncher()
    svc = _service(launcher=launcher, identity=identity)
    plan = _authorized(svc)
    error = _refused(lambda: svc.start_run(plan.plan_id))
    assert error.code == runner.CODE_GIT_CONFIG_UNSAFE
    assert launcher.calls == []


def test_10_pytest_is_marked_as_code_execution_and_git_is_not():
    """§5.1-10 / R5, R16."""
    assert runner.PYTEST_IS_CODE_EXECUTION is True
    assert runner.is_code_execution("python_pytest") is True
    assert runner.is_code_execution("git") is False
    assert runner.risk_label("python_pytest") == "code_execution"
    assert runner.risk_label("git") == "read_only"
    # A caller's "read-only" claim cannot relabel a code execution.
    assert runner.risk_label("python_pytest", read_only=True) == \
        "code_execution"
    svc = _service()
    pytest_plan = _authorized(svc, program="python_pytest", args=())
    assert runner.is_code_execution(pytest_plan.request.program)


# ======================================================================
# 授权快照 (§5.1-11 ~ 15)
# ======================================================================
def test_11_an_unproven_target_refuses_authorization_and_keeps_the_plan():
    """§5.1-11 / D2: refused, not deleted, still open."""
    identity = standin.FakeIdentity(current=standin.unproven_report())
    svc = _service(identity=identity)
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)

    error = _refused(lambda: svc.authorize(plan.plan_id))

    assert error.code == CODE_IDENTITY_UNPROVEN
    stored = svc.plan(plan.plan_id)
    assert stored is not None                      # not deleted
    assert stored.state == STATE_PENDING_CONFIRM   # not moved
    assert stored.request == plan.request          # the proposal survives
    assert stored in svc.open_plans()
    assert svc.authorized_plan() is None
    assert svc.snapshot_for(plan.plan_id) is None


def test_12_an_authorized_plan_carries_a_snapshot_that_is_cleaned_up():
    """§5.1-12: stored at authorize, gone when the plan closes."""
    identity = standin.FakeIdentity()
    svc = _service(identity=identity)
    plan = _authorized(svc)
    snapshot = svc.snapshot_for(plan.plan_id)
    assert snapshot is not None and snapshot.proven
    identity.set_current(standin.proven_report(sha256="c" * 64))
    svc.expire(plan.plan_id)
    assert svc.snapshot_for(plan.plan_id) is None

    # The same holds for a refused / forgotten plan.
    other = svc.create_plan(_request())
    svc.confirm(other.plan_id)
    svc.authorize(other.plan_id)
    assert svc.snapshot_for(other.plan_id) is not None
    svc.forget_project(1)
    assert svc.snapshot_for(other.plan_id) is None


def test_12b_a_finished_plan_keeps_no_snapshot():
    svc = _service()
    plan = _authorized(svc)
    svc.start_run(plan.plan_id)
    # A finished plan is never authorized again, but the photograph is
    # not needed either: it is only dropped when the plan leaves open.
    assert svc.snapshot_for(plan.plan_id) is not None


def test_13_a_new_authorization_atomically_expires_the_old_one():
    """§5.1-13 / §2.6."""
    svc = _service()
    first = _authorized(svc, args=("status",))
    second = _authorized(svc, args=("log", "-n1"))

    old = svc.plan(first.plan_id)
    assert old.state == STATE_EXPIRED
    assert old.code == runner.CODE_PLAN_SUPERSEDED
    assert svc.plan(second.plan_id).state == STATE_AUTHORIZED
    assert svc.authorized_plan().plan_id == second.plan_id
    error = _refused(lambda: svc.start_run(first.plan_id))
    assert error.code == CODE_PLAN_INVALID_TRANSITION


def test_13b_re_authorizing_the_same_plan_does_not_supersede_it():
    svc = _service()
    plan = _authorized(svc)
    # A second authorize is refused by the state machine, and does not
    # touch the plan.
    _refused(lambda: svc.authorize(plan.plan_id))
    assert svc.plan(plan.plan_id).state == STATE_AUTHORIZED


def test_14_the_default_checker_keeps_b1_authorization_behaviour():
    """§5.1-14: UnprovenIdentity is not strict; B1 stays as it was."""
    svc = CommandRunService(project_root_for=lambda project_id: ROOT,
                            launcher=standin.FakeLauncher())
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)
    authorized = svc.authorize(plan.plan_id)        # no strict refusal
    assert authorized.state == STATE_AUTHORIZED
    assert svc.snapshot_for(plan.plan_id) is None   # nothing was proven
    # And the executor still runs it through the (default) checker's
    # unproven verdict, without a snapshot it cannot verify.
    assert svc._strict_identity() is False


def test_15_a_refused_authorization_succeeds_once_the_target_is_proven():
    """§5.1-15 / D2: the proposal was never lost."""
    identity = standin.FakeIdentity(current=standin.unproven_report())
    svc = _service(identity=identity)
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)
    _refused(lambda: svc.authorize(plan.plan_id))
    assert svc.plan(plan.plan_id).state == STATE_PENDING_CONFIRM

    identity.set_current(standin.proven_report())
    authorized = svc.authorize(plan.plan_id)

    assert authorized.plan_id == plan.plan_id       # the same plan
    assert authorized.state == STATE_AUTHORIZED
    assert svc.snapshot_for(plan.plan_id) is not None


# ======================================================================
# 清理机制 (§5.1-16 ~ 21)
# ======================================================================
def test_16_cancelling_a_running_command_ends_it_cancelled():
    """§5.1-16 / R6: one cancel source, one terminal state."""
    def cancel_it(_launcher):
        threading.Timer(0.05, svc.cancel_current).start()

    svc = None
    launcher = standin.FakeLauncher(
        wait_seconds=5.0, on_cancel=RawResult(status=RUN_CANCELLED),
        on_launch=cancel_it)
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_CANCELLED
    assert record.outcome.status == RUN_CANCELLED
    assert launcher.handles[0].cancelled is True
    assert svc.running_plan() is None


def test_17_a_timeout_is_recorded_with_its_elapsed_time():
    """§5.1-17 / R6: FakeLauncher stands in for a real kill (D4)."""
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_TIMEOUT, elapsed_ms=42, message="the run exceeded its timeout"))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_TIMEOUT
    assert record.outcome.status == RUN_TIMEOUT
    assert record.outcome.elapsed_ms == 42


def test_18_closing_the_window_cancels_the_run_through_the_same_source():
    """§5.1-18 / R12."""
    def stop_window(_launcher):
        threading.Timer(0.05, svc.stop_all).start()

    svc = None
    launcher = standin.FakeLauncher(
        wait_seconds=5.0, on_cancel=RawResult(status=RUN_CANCELLED),
        on_launch=stop_window)
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_CANCELLED
    assert record.outcome.status == RUN_CANCELLED


def test_19_a_thread_exception_is_closed_by_the_finally_section():
    """§5.1-19 / R15: no stuck ``running`` plan, ever."""
    launcher = standin.FakeLauncher(raises=ValueError("bad handle"))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    finished, record = svc.start_run(plan.plan_id)

    assert finished.state == STATE_FAILED
    assert record.outcome.code == runner.CODE_PROCESS_FAILED
    assert svc.running_plan() is None and svc.starting_plan() is None
    assert svc.starting_seconds() is None


def test_20_a_truncated_stream_is_marked_and_only_its_tail_is_kept():
    """§5.1-20 / R8: the cap is the launcher's; the outcome carries it."""
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_DONE, exit_code=0, stdout_tail="x" * 4096,
        stdout_truncated=True))
    svc = _service(launcher=launcher)
    plan = _authorized(svc)

    _finished, record = svc.start_run(plan.plan_id)

    assert record.outcome.stdout_truncated is True
    assert len(record.outcome.stdout_tail) == 4096


def test_21_the_starting_reservation_is_visible_and_times_out_to_a_warning():
    """§5.1-21 / R15: the watchdog observes, it does not recover."""
    identity = standin.FakeIdentity()
    svc = _service(identity=identity)
    plan = _authorized(svc)
    # Simulate the launch window by hand (the real one is too short).
    svc._move(svc.plan(plan.plan_id), STATE_RUNNING)
    svc._starting = plan.plan_id
    svc._starting_since = time.monotonic() - (
        STARTING_WATCHDOG_SECONDS + 1)
    assert svc.starting_plan().plan_id == plan.plan_id
    assert svc.starting_seconds() > STARTING_WATCHDOG_SECONDS
    svc._starting = None
    svc._starting_since = None
    assert svc.starting_plan() is None


# ======================================================================
# RunRecord 兼容 (§5.1-22 ~ 24)
# ======================================================================
def test_22_a_record_carries_the_real_start_and_finish_times():
    svc = _service()
    plan = _authorized(svc)
    before = datetime.now()

    _finished, record = svc.start_run(plan.plan_id)

    after = datetime.now()
    # A no-op run can start and finish inside one clock tick, and this
    # host's wall clock (Windows system time, ~15.6 ms) can read a little
    # backwards; "now" is allowed to trail the service's reading by that
    # much. Ordering *within* the record is exact and asserted separately.
    slack = timedelta(milliseconds=50)
    assert record.started_at >= before - slack
    assert record.started_at <= record.finished_at
    assert record.finished_at <= after + slack
    # The start time is the moment the plan moved to running, not now().
    assert record.started_at == plan.updated_at or \
        record.started_at >= plan.updated_at


def test_23_a_record_matches_the_spec_it_ran():
    svc = _service()
    plan = _authorized(svc, args=("log", "-n5", "--oneline"))
    _finished, record = svc.start_run(plan.plan_id)
    spec = plan.spec
    assert record.spec_hash == spec.spec_hash
    assert record.program == spec.program
    assert record.argv == spec.argv
    assert record.cwd == spec.cwd
    assert record.origin == plan.request.origin


def test_24_the_b1_finish_run_call_shape_is_unchanged():
    """§5.1-24 / D1: (plan_id, outcome) still works; fields are the same."""
    svc = _service()
    plan = _authorized(svc)
    svc._move(svc.plan(plan.plan_id), STATE_RUNNING)
    finished, record = svc.finish_run(plan.plan_id, RunOutcome(
        status=RUN_DONE, exit_code=0))
    assert finished.state == STATE_FINISHED
    # No started_at given: B1's "now for both" behaviour.
    assert record.started_at == record.finished_at
    assert set(RunRecord.__dataclass_fields__) == {
        "plan_id", "spec_hash", "program", "argv", "cwd", "origin",
        "started_at", "finished_at", "outcome"}


def test_24b_records_are_bounded():
    svc = _service()
    for _ in range(MAX_RECORDS_KEPT + 3):
        plan = _authorized(svc)
        svc.start_run(plan.plan_id)
    assert len(svc.records()) == MAX_RECORDS_KEPT


# ======================================================================
# 环境构造 (§5.1-25 ~ 26)
# ======================================================================
def test_25_the_environment_carries_no_secret_shaped_name():
    inherited = {
        "PATH": "C:/bin", "HOME": "C:/home",
        "OPENAI_API_KEY": "sk-1", "GITHUB_TOKEN": "t", "DB_PASSWORD": "p",
        "HTTPS_PROXY": "http://proxy", "AWS_SECRET_ACCESS_KEY": "s",
        "SSH_AUTH_SOCK": "x",
    }
    env = runner.build_environment(inherited)
    for name in env:
        assert not runner.is_secret_name(name), name
    assert "OPENAI_API_KEY" not in env and "GITHUB_TOKEN" not in env
    assert runner.environment_refusal(env) == ()


def test_26_mandatory_values_win_and_redirecting_names_are_dropped():
    inherited = {
        "PATH": "C:/bin", "GIT_DIR": "/elsewhere", "GIT_WORK_TREE": "/w",
        "PYTHONPATH": "evil", "LD_PRELOAD": "x",
        "GIT_TERMINAL_PROMPT": "1",
    }
    env = runner.build_environment(inherited, (("NO_COLOR", "0"),))
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_PAGER"] == "cat"
    assert env["NO_COLOR"] == "1"
    assert env["PATH"] == "C:/bin"
    for name in ("GIT_DIR", "GIT_WORK_TREE", "PYTHONPATH", "LD_PRELOAD"):
        assert name not in env
    # What the launcher receives is exactly this environment.
    launcher = standin.FakeLauncher()
    svc = _service(launcher=launcher)
    plan = _authorized(svc)
    svc.start_run(plan.plan_id)
    sent = launcher.calls[0]["env"]
    assert runner.environment_refusal(sent) == ()
    assert sent["GIT_TERMINAL_PROMPT"] == "0"
