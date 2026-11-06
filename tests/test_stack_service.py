"""P1.4-B3 integration: ``detect_stack`` persistence and field isolation.

Uses the shared temporary-SQLite fixtures from ``conftest.py``; the real
``data/ai_dev_hub.db`` is never opened.
"""
from __future__ import annotations

import json

import pytest

from app.core.exceptions import ProjectNotFoundError
from app.projects.adapter_base import TechStack
from app.projects.registry import AdapterRegistry


def _write(root, relative, content):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture()
def python_project(tmp_path):
    root = tmp_path / "pyproj"
    _write(root, "pyproject.toml",
           '[project]\nname = "svc"\ndependencies = ["fastapi"]\n')
    _write(root, "requirements.txt", "uvicorn\n")
    return root


@pytest.fixture()
def registered(project_service, python_project):
    return project_service.register_project(str(python_project))


# ----------------------------------------------------------------------
# Persistence
# ----------------------------------------------------------------------
def test_detect_stack_persists_detected_stack(registered, context_service):
    stacks, errors = context_service.detect_stack(registered.id)

    assert errors == []
    assert [stack.kind for stack in stacks] == ["python"]
    profile = context_service.get_profile(registered.id)
    assert profile is not None
    assert isinstance(profile.detected_stack, list)
    entry = profile.detected_stack[0]
    assert entry["kind"] == "python"
    assert entry["framework"] == "FastAPI"
    assert entry["evidence"] == ["pyproject.toml", "requirements.txt"]
    assert entry["confidence"] == 1.0


def test_unknown_project_persists_empty_list(project_service, context_service,
                                             project_dir):
    project = project_service.register_project(str(project_dir))

    stacks, errors = context_service.detect_stack(project.id)

    assert stacks == [] and errors == []
    profile = context_service.get_profile(project.id)
    assert profile.detected_stack == []


def test_repeated_detection_is_stable(registered, context_service):
    context_service.detect_stack(registered.id)
    first = context_service.get_profile(registered.id).detected_stack
    updated_at = context_service.get_profile(registered.id).updated_at

    context_service.detect_stack(registered.id)
    second = context_service.get_profile(registered.id).detected_stack

    assert json.dumps(first, sort_keys=True) == json.dumps(second,
                                                           sort_keys=True)
    assert updated_at is not None


def test_multi_stack_project_persists_all_entries(project_service,
                                                  context_service, tmp_path):
    root = tmp_path / "mixed"
    _write(root, "backend/requirements.txt", "django\n")
    _write(root, "frontend/package.json",
           json.dumps({"name": "fe", "dependencies": {"react": "18"}}))
    _write(root, "frontend/package-lock.json", "{}")
    project = project_service.register_project(str(root))

    stacks, _ = context_service.detect_stack(project.id)

    profile = context_service.get_profile(project.id)
    assert [(item["kind"], item["module"]) for item in
            profile.detected_stack] == [("python", "backend"),
                                        ("web", "frontend")]
    assert [stack.module for stack in stacks] == ["backend", "frontend"]


# ----------------------------------------------------------------------
# Field isolation
# ----------------------------------------------------------------------
def test_detection_preserves_other_profile_fields(registered,
                                                  context_service):
    context_service.save_profile(
        registered.id,
        detected_stack=[{"legacy": True}],
        structure_summary={"files": 3, "total_bytes": 120},
        metadata={"scanner_version": "1.0", "custom": "keep"})

    context_service.detect_stack(registered.id)

    profile = context_service.get_profile(registered.id)
    assert profile.structure_summary == {"files": 3, "total_bytes": 120}
    assert profile.metadata == {"scanner_version": "1.0", "custom": "keep"}
    assert profile.detected_stack[0]["framework"] == "FastAPI"


def test_detection_keeps_scanner_metadata(registered, context_service):
    context_service.detect_stack(registered.id)
    context_service._persist_profile_summary(
        registered.id, 1, _fake_scan())

    context_service.detect_stack(registered.id)

    profile = context_service.get_profile(registered.id)
    assert profile.metadata["scanner_version"]
    assert profile.structure_summary["files"] == 1


def test_detection_does_not_change_project_type(registered, project_service,
                                                context_service):
    before = project_service.get_project(registered.id)
    context_service.detect_stack(registered.id)
    after = project_service.get_project(registered.id)

    assert before.project_type == after.project_type == "unknown"
    assert before.updated_at == after.updated_at


def test_detection_does_not_touch_knowledge(registered, context_service):
    entry = context_service.create_knowledge(
        registered.id, "note", "Design", content="keep me")

    context_service.detect_stack(registered.id)

    entries = context_service.list_knowledge(registered.id)
    assert [(item.id, item.content) for item in entries] == [
        (entry.id, "keep me")]


def test_detection_does_not_replace_existing_snapshot_or_scan_records(
        registered, context_service):
    context_service.create_git_snapshot(registered.id, branch="main",
                                        commit_hash="a" * 40)

    context_service.detect_stack(registered.id)

    assert len(context_service.list_git_snapshots(registered.id)) == 1
    assert context_service.list_scan_runs(registered.id) == []


def test_detection_does_not_create_a_duplicate_profile(registered,
                                                       context_service,
                                                       session):
    from app.database.models import ProjectProfile

    context_service.detect_stack(registered.id)
    context_service.detect_stack(registered.id)

    count = session.query(ProjectProfile).filter(
        ProjectProfile.project_id == registered.id).count()
    assert count == 1


# ----------------------------------------------------------------------
# Edge cases
# ----------------------------------------------------------------------
def test_missing_project_raises(context_service):
    with pytest.raises(ProjectNotFoundError):
        context_service.detect_stack(9999)


def test_missing_directory_returns_error_and_persists_empty(
        project_service, context_service, project_dir):
    project = project_service.register_project(str(project_dir))
    project_dir.rmdir()

    stacks, errors = context_service.detect_stack(project.id)

    assert stacks == []
    assert errors
    assert context_service.get_profile(project.id).detected_stack == []


def test_custom_registry_is_used(registered, context_service):
    registry = AdapterRegistry()
    registry.register(_FixedAdapter())

    stacks, errors = context_service.detect_stack(registered.id,
                                                  registry=registry)

    assert errors == []
    assert [stack.name for stack in stacks] == ["Custom"]
    assert context_service.get_profile(
        registered.id).detected_stack[0]["name"] == "Custom"


def test_failing_adapter_is_reported_but_persisted_result_is_partial(
        registered, context_service):
    registry = AdapterRegistry()
    registry.register(_ExplodingAdapter())
    from app.projects.adapters import PythonAdapter

    registry.register(PythonAdapter())

    stacks, errors = context_service.detect_stack(registered.id,
                                                  registry=registry)

    assert len(errors) == 1
    assert [stack.kind for stack in stacks] == ["python"]


def test_stored_data_round_trips_through_tech_stack(registered,
                                                    context_service):
    context_service.detect_stack(registered.id)
    stored = context_service.get_profile(registered.id).detected_stack

    restored = TechStack.deserialise(stored)

    assert len(restored) == 1
    assert restored[0].framework == "FastAPI"
    assert restored[0].to_dict() == stored[0]


def test_legacy_missing_detected_stack_still_reads(registered,
                                                   context_service):
    context_service.save_profile(registered.id, structure_summary={"a": 1})

    profile = context_service.get_profile(registered.id)

    assert profile.detected_stack is None
    assert TechStack.deserialise(profile.detected_stack) == []


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
class _FixedAdapter:
    def stack(self, path):
        return [TechStack(kind="web", name="Custom",
                          evidence=["package.json"], confidence=1.0)]


class _ExplodingAdapter:
    def stack(self, path):
        raise RuntimeError("adapter exploded")


class _FakeScan:
    def to_profile_summary(self):
        return {"files": 1, "total_bytes": 1}

    errors = []
    truncated = False
    budget_hit = None


def _fake_scan():
    return _FakeScan()
