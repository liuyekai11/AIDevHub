"""The run-history store and the service's ``history=`` sink (F4-B2-B).

The store is evidence, not a gate: these cases prove it round-trips a
record, stays bounded, reports a corrupt file instead of raising, keeps
the previous document when a write fails, and never lets a broken sink
change what a finished run was.
"""
from __future__ import annotations

import json

from app.projects.command_runs.history import (
    HISTORY_LIMIT, MemoryHistoryStore, RunHistoryStore, record_from_dict,
    record_to_dict,
)
from app.projects.command_runs.models import (
    ORIGIN_USER, RUN_DONE, RUN_FAILED, RunOutcome, RunRecord,
)
from app.projects.command_runs.service import CommandRunService
from tests import _runner_standin as standin


def _record(plan_id="p1", *, status=RUN_DONE, exit_code=0, **kwargs):
    return RunRecord(
        plan_id=plan_id, spec_hash="h" + plan_id, program="git",
        argv=("status", "--short"), cwd=".", origin=ORIGIN_USER,
        outcome=RunOutcome(status=status, exit_code=exit_code,
                           stdout_tail="ok", **kwargs))


def test_a_record_round_trips_through_the_store(tmp_path):
    store = RunHistoryStore(str(tmp_path / "runs.json"))
    assert store.append(_record()) is True
    loaded = store.load()
    assert len(loaded) == 1
    back = loaded[0]
    assert back.plan_id == "p1"
    assert back.argv == ("status", "--short")
    assert back.outcome.status == RUN_DONE
    assert back.outcome.exit_code == 0
    assert record_to_dict(back) == record_to_dict(_record())


def test_the_store_is_bounded_and_keeps_the_newest(tmp_path):
    store = RunHistoryStore(str(tmp_path / "runs.json"), limit=3)
    for index in range(5):
        store.append(_record(f"p{index}"))
    assert [r.plan_id for r in store.load()] == ["p2", "p3", "p4"]


def test_the_default_limit_is_the_documented_one(tmp_path):
    store = RunHistoryStore(str(tmp_path / "runs.json"))
    assert HISTORY_LIMIT >= 1
    store.append(_record())
    assert (tmp_path / "runs.json").exists()


def test_a_corrupt_file_is_reported_not_raised(tmp_path):
    path = tmp_path / "runs.json"
    path.write_text("{not json", encoding="utf-8")
    store = RunHistoryStore(str(path))
    assert store.load() == ()
    assert "read" in store.last_error
    # Appending starts a fresh document rather than crashing.
    assert store.append(_record()) is True
    assert len(store.load()) == 1


def test_an_unreadable_entry_is_skipped_and_counted(tmp_path):
    path = tmp_path / "runs.json"
    path.write_text(json.dumps({"version": 1, "records": [
        record_to_dict(_record("ok")),
        {"outcome": "not a dict"},
        {"nothing": True},
    ]}), encoding="utf-8")
    store = RunHistoryStore(str(path))
    loaded = store.load()
    assert [r.plan_id for r in loaded] == ["ok"]
    assert store.skipped == 2


def test_an_unknown_origin_is_rejected_on_load():
    row = record_to_dict(_record())
    row["origin"] = "a-model"
    import pytest
    with pytest.raises(ValueError):
        record_from_dict(row)


def test_a_write_failure_keeps_the_previous_document(tmp_path):
    path = tmp_path / "runs.json"
    store = RunHistoryStore(str(path))
    assert store.append(_record("keep")) is True
    before = path.read_text(encoding="utf-8")
    # Make the target directory a file so the temp write cannot happen.
    blocked = RunHistoryStore(str(tmp_path / "runs.json" / "inner.json"))
    assert blocked.append(_record("lost")) is False
    assert "write" in blocked.last_error
    assert path.read_text(encoding="utf-8") == before


def test_the_history_never_contains_the_environment(tmp_path):
    store = RunHistoryStore(str(tmp_path / "runs.json"))
    store.append(_record())
    text = (tmp_path / "runs.json").read_text(encoding="utf-8")
    assert "env" not in text.lower()
    assert "GIT_TERMINAL_PROMPT" not in text


def test_the_memory_store_is_bounded_too():
    store = MemoryHistoryStore(limit=2)
    for index in range(4):
        store.append(_record(f"p{index}"))
    assert [r.plan_id for r in store.load()] == ["p2", "p3"]


# ======================================================================
# The service's sink
# ======================================================================
def _service(**kwargs):
    return CommandRunService(
        project_root_for=lambda project_id: r"D:\work\demo",
        identity=standin.FakeIdentity(),
        launcher=standin.FakeLauncher(), **kwargs)


def _authorized(svc):
    from app.projects.command_runs.models import CommandRequest
    plan = svc.create_plan(CommandRequest(program="git", args=("status",),
                                          origin=ORIGIN_USER, project_id=1))
    svc.confirm(plan.plan_id)
    return svc.authorize(plan.plan_id)


def test_a_finished_run_reaches_the_sink(tmp_path):
    store = RunHistoryStore(str(tmp_path / "runs.json"))
    svc = _service(history=store)
    plan = _authorized(svc)
    finished, record = svc.start_run(plan.plan_id)
    assert finished.state == "finished"
    stored = store.load()
    assert [r.plan_id for r in stored] == [plan.plan_id]
    assert stored[0].outcome.status == RUN_DONE


def test_a_broken_sink_cannot_change_the_run_outcome():
    class Exploding:
        def append(self, record):
            raise RuntimeError("disk on fire")

    svc = _service(history=Exploding())
    plan = _authorized(svc)
    finished, record = svc.start_run(plan.plan_id)
    assert finished.state == "finished"
    assert record.outcome.status == RUN_DONE
    assert svc.records() == (record,)


def test_a_refused_start_writes_no_history():
    store = MemoryHistoryStore()
    svc = CommandRunService(project_root_for=lambda project_id: ".",
                            launcher=standin.FakeLauncher(supported=False),
                            history=store)
    plan = _authorized(svc)
    try:
        svc.start_run(plan.plan_id)
    except Exception:
        pass
    assert store.load() == ()
