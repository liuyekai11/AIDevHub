"""The production wiring of the execution layer (Task F4-B2-B).

``build_service`` must pick collaborators that match what the host can
actually prove: ``SystemIdentity`` where the launcher gate is open,
``LauncherProbe`` where it is not. The probe may only change the *code*
a user sees — it must never prove a target on a host that cannot run,
and it must never let a launch happen on one.

The POSIX case simulates an open gate (the probe result is patched) so
the collaborator choice is proven on every host; no process is created
in this file.
"""
from __future__ import annotations

import os

import pytest

from app.projects.command_runs import launcher as launcher_mod
from app.projects.command_runs.history import MemoryHistoryStore
from app.projects.command_runs.identity import (
    CODE_CHECK_UNAVAILABLE, STATE_UNPROVEN,
)
from app.projects.command_runs.identity_default import SystemIdentity
from app.projects.command_runs.live import (
    LauncherProbe, WINDOWS_UNSUPPORTED_NOTE, build_service, describe_gate,
)
from app.projects.command_runs.models import (
    ORIGIN_USER, STATE_AUTHORIZED, CommandRequest,
)
from app.projects.command_runs.exceptions import PlanStateError

IS_WINDOWS = os.name == "nt"


def _request():
    return CommandRequest(program="git", args=("status",), origin=ORIGIN_USER,
                          project_id=1)


def test_the_probe_proves_nothing_and_says_so():
    probe = LauncherProbe()
    report = probe.inspect("/usr/bin/git", project_root="/repo", cwd=".")
    assert report.executable_state == STATE_UNPROVEN
    assert report.cwd_state == STATE_UNPROVEN
    assert report.codes == (CODE_CHECK_UNAVAILABLE,)
    assert report.notes == (WINDOWS_UNSUPPORTED_NOTE,)
    assert report.proven is False
    assert probe.strict_identity is False
    assert probe.resolve_executable("git", "/repo") is None


def test_describe_gate_matches_the_launcher_gate():
    gate = describe_gate()
    assert gate["build_enabled"] is True
    assert gate["launch_supported"] == launcher_mod.launch_supported()
    assert gate["host_supports_launch"] == launcher_mod.host_supports_launch()
    if launcher_mod.launch_supported():
        assert gate["identity"] == "SystemIdentity"
        assert gate["reason"] == ""
    else:
        assert gate["identity"] == "LauncherProbe"
        assert gate["reason"] == WINDOWS_UNSUPPORTED_NOTE


def test_an_open_gate_wires_the_real_identity_checker(monkeypatch):
    monkeypatch.setattr(launcher_mod, "host_supports_launch", lambda: True)
    monkeypatch.setattr(launcher_mod, "REAL_LAUNCH_ENABLED", True)
    launcher_mod.reset_probe_cache()
    try:
        service = build_service(project_root_for=lambda pid: None,
                                history=MemoryHistoryStore())
        assert isinstance(service._identity, SystemIdentity)
    finally:
        launcher_mod.reset_probe_cache()


def test_the_closed_gate_authorizes_then_refuses_at_launch(monkeypatch):
    if not IS_WINDOWS:
        pytest.skip("the closed-gate path is the Windows behaviour")
    service = build_service(project_root_for=lambda pid: os.getcwd(),
                            history=MemoryHistoryStore())
    assert isinstance(service._identity, LauncherProbe)
    plan = service.create_plan(_request())
    assert plan.state == "draft"
    service.confirm(plan.plan_id)
    authorized = service.authorize(plan.plan_id)
    assert authorized.state == STATE_AUTHORIZED
    with pytest.raises(PlanStateError) as raised:
        service.start_run(plan.plan_id)
    assert raised.value.code == "command_launch_unavailable"
    # A refusal keeps the plan where it was: nothing ran, nothing consumed.
    assert service.plan(plan.plan_id).state == STATE_AUTHORIZED
    assert service.records() == ()


def test_build_service_persists_history_only_when_given_a_dir(tmp_path):
    sink = MemoryHistoryStore()
    service = build_service(project_root_for=lambda pid: None, history=sink)
    assert service._history is sink
    service2 = build_service(project_root_for=lambda pid: None,
                             data_dir=str(tmp_path))
    assert type(service2._history).__name__ == "RunHistoryStore"
    assert service2._history.path == str(tmp_path / "run_history.json")
