"""Value types and the identity interface of the command layer (F4-B1).

Immutability, the shape a confirmation panel reads, the risk rules, and
the identity contract that answers "unproven" until the executor task.
"""
from __future__ import annotations

import dataclasses
import json

import pytest

from app.projects.command_runs.identity import (
    CODE_CHECK_UNAVAILABLE, CODE_EXECUTABLE_CHANGED, CODE_IDENTITY_UNPROVEN,
    STATE_CHANGED, STATE_PROVEN, STATE_UNPROVEN, FileIdentity,
    IdentityReport, UnprovenIdentity,
)
from app.projects.command_runs.models import (
    RISK_HIGH, RISK_LOW,
    RISK_MEDIUM, RUN_DONE, TRANSITIONS, CommandPlan, CommandRequest,
    CommandSpec, RunOutcome, ValidationReport, cap_risk, raise_risk, risk_rank,
    summarise_output,
)


def _spec(**overrides):
    values = dict(program="git", executable=r"C:\Git\git.exe",
                  argv=("status", "--short"), cwd=".",
                  env=(("NO_COLOR", "1"),), timeout_seconds=30)
    values.update(overrides)
    return CommandSpec(**values)


def _report(**overrides):
    values = dict(allowed=True, risk=RISK_LOW, spec=_spec())
    values.update(overrides)
    return ValidationReport(**values)


# ----------------------------------------------------------------------
# Risk
# ----------------------------------------------------------------------
def test_risk_ranks_low_medium_high():
    assert risk_rank(RISK_LOW) < risk_rank(RISK_MEDIUM) < risk_rank(RISK_HIGH)


def test_an_unknown_grade_sorts_as_the_highest():
    assert risk_rank("weird") == risk_rank(RISK_HIGH)


def test_raising_never_lowers():
    assert raise_risk(RISK_MEDIUM, RISK_LOW) == RISK_MEDIUM
    assert raise_risk(RISK_LOW, RISK_MEDIUM) == RISK_MEDIUM
    assert raise_risk(RISK_HIGH, RISK_LOW) == RISK_HIGH


def test_capping_never_raises():
    assert cap_risk(RISK_HIGH, RISK_MEDIUM) == RISK_MEDIUM
    assert cap_risk(RISK_LOW, RISK_MEDIUM) == RISK_LOW


# ----------------------------------------------------------------------
# CommandSpec / ValidationReport
# ----------------------------------------------------------------------
def test_the_spec_is_immutable():
    spec = _spec()
    with pytest.raises(dataclasses.FrozenInstanceError):
        spec.cwd = "app"


def test_the_spec_hash_is_stable_and_sensitive():
    assert _spec().spec_hash == _spec().spec_hash
    assert _spec().spec_hash != _spec(argv=("status",)).spec_hash
    assert _spec().spec_hash != _spec(env=()).spec_hash
    assert _spec().spec_hash != _spec(timeout_seconds=31).spec_hash
    assert len(_spec().spec_hash) == 64


def test_the_spec_exposes_names_but_to_dict_lists_no_values():
    data = _spec().to_dict()
    assert data["env_names"] == ["NO_COLOR"]
    assert "NO_COLOR" not in json.dumps(
        {key: value for key, value in data.items() if key != "env_names"})


def test_the_spec_requires_its_core_fields():
    with pytest.raises(TypeError):
        _spec(program="")
    with pytest.raises(TypeError):
        _spec(argv="status --short")
    with pytest.raises(TypeError):
        _spec(env=(("A",),))


def test_an_allowed_report_needs_a_spec_and_no_codes():
    with pytest.raises(TypeError):
        ValidationReport(allowed=True, risk=RISK_LOW)
    with pytest.raises(TypeError):
        ValidationReport(allowed=True, risk=RISK_LOW, spec=_spec(),
                         codes=("x",))


def test_a_grade_outside_the_scale_is_refused():
    with pytest.raises(TypeError):
        ValidationReport(allowed=False, risk="critical")


# ----------------------------------------------------------------------
# CommandPlan
# ----------------------------------------------------------------------
def _plan(state="draft"):
    return CommandPlan(plan_id="p1", project_id=1,
                       request=CommandRequest(program="git",
                                              args=("status",), project_id=1),
                       report=_report(), state=state)


def test_a_plan_is_immutable_and_its_hash_follows_the_spec():
    plan = _plan()
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.state = "authorized"
    assert plan.spec_hash == _spec().spec_hash


def test_with_state_bumps_the_version_and_keeps_the_id():
    plan = _plan()
    moved = plan.with_state("pending_confirm")
    assert moved.plan_id == plan.plan_id
    assert moved.version == plan.version + 1
    assert moved.state == "pending_confirm"
    assert plan.state == "draft"


def test_a_refused_plan_has_no_spec_hash():
    plan = CommandPlan(plan_id="p2", project_id=1,
                       request=CommandRequest(program="git", project_id=1),
                       report=ValidationReport(allowed=False, risk=RISK_HIGH,
                                               codes=("c",)))
    assert plan.spec_hash is None
    assert plan.is_terminal is False


def test_the_transition_table_has_no_terminal_exit():
    assert TRANSITIONS["running"] == (
        "finished", "timeout", "cancelled", "failed")
    for terminal in ("finished", "timeout", "cancelled", "failed",
                     "refused", "expired"):
        assert TRANSITIONS.get(terminal, ()) == ()


def test_to_dict_is_json_safe():
    data = _plan().to_dict()
    json.dumps(data)
    assert data["spec_hash"] == _spec().spec_hash
    assert data["request"]["program"] == "git"


# ----------------------------------------------------------------------
# Outcomes
# ----------------------------------------------------------------------
@pytest.mark.parametrize("status", ["queued", "", None, "RUNNING"])
def test_an_unknown_run_status_is_refused(status):
    with pytest.raises(TypeError):
        RunOutcome(status=status)


def test_an_outcome_defaults_to_an_empty_shape():
    outcome = RunOutcome(status=RUN_DONE, exit_code=0)
    assert outcome.code == ""
    assert outcome.stdout_tail == ""
    assert outcome.stdout_truncated is False
    assert outcome.succeeded is True


def test_a_run_record_needs_a_real_outcome_and_origin():
    from app.projects.command_runs.models import RunRecord
    with pytest.raises(TypeError):
        RunRecord(plan_id="p", spec_hash="h", program="git",
                  argv=("status",), cwd=".", origin="user",
                  outcome={"status": RUN_DONE})
    with pytest.raises(TypeError):
        RunRecord(plan_id="p", spec_hash="h", program="git",
                  argv=("status",), cwd=".", origin="model",
                  outcome=RunOutcome(status=RUN_DONE))


def test_summarise_output_is_bounded_and_states_the_status():
    text = summarise_output(RunOutcome(status=RUN_DONE, exit_code=0,
                                       stdout_tail="x" * 10000))
    assert len(text) <= 4100
    assert text.startswith("status=done exit=0")


# ----------------------------------------------------------------------
# Identity interface (B1: interface only)
# ----------------------------------------------------------------------
def test_a_file_identity_is_proven_only_with_both_ids():
    proven = FileIdentity(path="a", device=1, inode=2, size=3, sha256="h")
    assert proven.proven is True
    assert FileIdentity(path="a").proven is False


def test_the_report_is_proven_only_when_every_check_is():
    file_id = FileIdentity(path="a", device=1, inode=2, size=3, sha256="h")
    assert IdentityReport(executable_state=STATE_PROVEN,
                          cwd_state=STATE_PROVEN,
                          executable_identity=file_id).proven is True
    assert IdentityReport(executable_state=STATE_PROVEN,
                          cwd_state=STATE_UNPROVEN).proven is False
    assert IdentityReport(executable_state=STATE_PROVEN,
                          cwd_state=STATE_PROVEN,
                          executable_identity=file_id,
                          codes=(CODE_EXECUTABLE_CHANGED,)).proven is True
    with pytest.raises(TypeError):
        IdentityReport(executable_state="fine")


def test_the_default_checker_answers_unproven_and_says_why():
    checker = UnprovenIdentity()
    report = checker.inspect(r"C:\Git\git.exe", project_root=r"D:\work\demo",
                             cwd=".")
    assert report.executable_state == STATE_UNPROVEN
    assert report.cwd_state == STATE_UNPROVEN
    assert report.codes == (CODE_CHECK_UNAVAILABLE,)
    assert report.proven is False
    assert CODE_IDENTITY_UNPROVEN  # the code vocabulary is stable


def test_the_default_checker_resolves_nothing():
    assert UnprovenIdentity().resolve_executable("git", None) is None
