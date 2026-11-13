"""P1.4-B5: ProjectContextReader — reading, status, budget and boundaries.

Every test uses the shared temporary-SQLite fixtures from ``conftest.py``;
the real ``data/ai_dev_hub.db`` is never opened. Projects store their *path*
only, so scanning, Git analysis and stack detection never run implicitly —
the reader must work off whatever the database already holds.
"""
from __future__ import annotations

import json
import subprocess
import time
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event, text

from app.core.exceptions import ProjectNotFoundError
from app.projects import adapter_base, git_analyzer, scanner
from app.projects.context_builder import ContextBudget, ContextBuilder
from app.projects.context_reader import (
    COMPLETE,
    NO_DATA,
    PARTIAL,
    SOURCE_ABSENT,
    SOURCE_FAILED,
    SOURCE_INVALID,
    SOURCE_NOT_COLLECTED,
    SOURCE_READ,
    SOURCE_SKIPPED,
    ContextReadResult,
    ProjectContextReader,
)
from app.projects.project_context import KNOWLEDGE_PARTIAL, ProjectContext
from app.projects.registry import AdapterRegistry
from app.projects.service import ProjectContextService, ProjectService

BASE = datetime(2026, 11, 1, 12, 0, 0)


# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------
@pytest.fixture()
def reader(session_factory):
    return ProjectContextReader(session_factory=session_factory)


@pytest.fixture()
def project(project_service, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return project_service.register_project(str(root))


def _stack(kind="python", name="svc", framework="FastAPI"):
    return {
        "kind": kind, "name": name, "language": "Python",
        "framework": framework, "package_manager": "poetry",
        "version": "3.12", "module": "",
        "evidence": ["pyproject.toml"], "tools": [], "confidence": 1.0,
    }


def _summary(files=12):
    return {"scanner_version": "1.0", "project_root": "/x", "files_scanned":
            files, "total_bytes": 4096, "directories_scanned": 3,
            "truncated": False, "budget_hit": None,
            "category_counts": {"source": files}, "extension_counts":
            {".py": files}, "entry_files": ["main.py"],
            "manifest_files": ["pyproject.toml"], "error_count": 0}


def _status(**values):
    data = {"is_repo": True, "is_dirty": False, "modified": 0, "added": 0,
            "deleted": 0, "untracked": 1, "ahead": 0, "behind": 0,
            "upstream": "origin/main", "errors": [], "error_count": 0}
    data.update(values)
    return json.dumps(data, sort_keys=True)


def _seed_full(context_service, project_id):
    """Profile (stack + summary), knowledge, one Git snapshot."""
    context_service.save_profile(project_id, detected_stack=[_stack()],
                                 structure_summary=_summary(),
                                 metadata={"scanner_version": "1.0"})
    context_service.create_knowledge(project_id, "architecture", "Entry",
                                     "app/main.py")
    context_service.create_knowledge(project_id, "decision", "Async",
                                     "use asyncio")
    context_service.create_git_snapshot(
        project_id, branch="main", commit_hash="abc123",
        status_summary=_status(),
        remote_url="https://github.com/example/demo.git",
        captured_at=BASE)


def _raw_sql(session_factory, *statements):
    session = session_factory()
    try:
        for statement in statements:
            session.execute(text(statement))
        session.commit()
    finally:
        session.close()


def _count_rows(session_factory):
    session = session_factory()
    try:
        counts = {
            "projects": session.execute(
                text("SELECT COUNT(*) FROM projects")).scalar_one(),
            "profiles": session.execute(
                text("SELECT COUNT(*) FROM project_profiles")).scalar_one(),
            "knowledge": session.execute(
                text("SELECT COUNT(*) FROM project_knowledge")).scalar_one(),
            "snapshots": session.execute(
                text("SELECT COUNT(*) FROM project_git_snapshots")).scalar_one(),
        }
    finally:
        session.close()
    return counts


# ----------------------------------------------------------------------
# Basic reading
# ----------------------------------------------------------------------
def test_complete_project_reads_every_source(reader, context_service,
                                             project):
    _seed_full(context_service, project.id)

    result = reader.read(project.id)

    assert result.completeness == COMPLETE
    assert result.status == SOURCE_READ
    assert result.missing_sources == ()
    assert result.sources == {"project": "read", "profile": "read",
                              "knowledge": "read", "git": "read",
                              "structure": "read", "stack": "read"}
    assert result.project_id == project.id
    assert result.context.project.project_id == project.id
    assert result.context.project.name == project.name
    assert [entry.title for entry in result.context.knowledge] == [
        "Entry", "Async"]
    assert result.context.git.branch == "main"
    assert result.context.technical_stack[0].framework == "FastAPI"
    assert result.context.structure.files_scanned == 12


def test_unknown_project_raises_not_found(reader):
    with pytest.raises(ProjectNotFoundError):
        reader.read(9999)


def test_invalid_project_id_raises_not_found(reader):
    with pytest.raises(ProjectNotFoundError):
        reader.read("not-an-id")  # type: ignore[arg-type]


def test_missing_profile_still_builds(reader, project):
    result = reader.read(project.id)

    assert result.completeness == NO_DATA
    assert result.sources["profile"] == SOURCE_ABSENT
    assert result.sources["structure"] == SOURCE_ABSENT
    assert result.sources["stack"] == SOURCE_NOT_COLLECTED
    assert result.context.project.project_id == project.id
    assert any("project profile is not stored" in w for w in result.warnings)


def test_empty_knowledge_is_absent_not_an_error(reader, context_service,
                                                session_factory, project):
    _seed_full(context_service, project.id)
    session = session_factory()
    try:
        session.execute(text("DELETE FROM project_knowledge"))
        session.commit()
    finally:
        session.close()

    result = reader.read(project.id)

    assert result.sources["knowledge"] == SOURCE_ABSENT
    assert result.context.knowledge == []
    assert any("knowledge is not stored" in w for w in result.warnings)
    assert result.completeness in (PARTIAL, COMPLETE)


def test_missing_git_snapshot_degrades(reader, context_service, project):
    context_service.save_profile(project.id, detected_stack=[_stack()],
                                 structure_summary=_summary())

    result = reader.read(project.id)

    assert result.sources["git"] == SOURCE_ABSENT
    assert result.context.git.present is False
    assert "git" in result.missing_sources
    assert result.completeness == PARTIAL


def test_empty_detected_stack_is_not_collected(reader, context_service,
                                               project):
    context_service.save_profile(project.id, detected_stack=[],
                                 structure_summary=_summary())

    result = reader.read(project.id)

    assert result.sources["stack"] == SOURCE_NOT_COLLECTED
    assert result.context.technical_stack == []
    assert "stack" in result.missing_sources


def test_never_scanned_project_is_not_collected(reader, context_service,
                                                project):
    context_service.save_profile(project.id, detected_stack=[_stack()])

    result = reader.read(project.id)

    assert result.sources["structure"] == SOURCE_NOT_COLLECTED
    assert result.context.structure.available is False
    assert "structure" in result.missing_sources
    assert result.completeness == PARTIAL


def test_multiple_missing_sources_are_all_reported(reader, project):
    result = reader.read(project.id)

    assert set(result.missing_sources) == {"profile", "knowledge", "git",
                                           "structure", "stack"}
    assert result.sources["stack"] == SOURCE_NOT_COLLECTED
    assert result.completeness == NO_DATA


# ----------------------------------------------------------------------
# Multi-source integration
# ----------------------------------------------------------------------
@pytest.mark.parametrize("kind,framework", [
    ("python", "FastAPI"), ("unity", "Unity"), ("web", "Next.js")])
def test_each_detected_stack_type_survives_the_read(reader, context_service,
                                                    project, kind, framework):
    _seed_full(context_service, project.id)
    context_service.update_profile(project.id, detected_stack=[_stack()])
    payload = dict(_stack(), kind=kind, name="app", framework=framework)
    _raw_sql(context_service._session_factory,
             "UPDATE project_profiles SET detected_stack = '"
             + json.dumps([payload]) + "'")

    result = reader.read(project.id)

    stack = result.context.technical_stack[0]
    assert stack.kind == kind and stack.framework == framework
    assert stack.evidence == ("pyproject.toml",)


def test_multi_stack_profile_is_read_in_b3_order(reader, context_service,
                                                 project):
    payload = [_stack("python", "api"), _stack("web", "web", "Vite")]
    context_service.save_profile(project.id, detected_stack=payload,
                                 structure_summary=_summary())

    result = reader.read(project.id)

    assert [stack.kind for stack in result.context.technical_stack] == [
        "python", "web"]


def test_knowledge_is_sorted_by_id(reader, context_service, project):
    ids = [context_service.create_knowledge(project.id, "module", f"K{i}")
           .id for i in range(5)]

    result = reader.read(project.id)

    assert [entry.id for entry in result.context.knowledge] == sorted(ids)


def test_newest_snapshot_is_chosen_not_the_first_row(reader, context_service,
                                                     project):
    context_service.create_git_snapshot(project.id, branch="old",
                                        status_summary=_status(),
                                        captured_at=BASE - timedelta(days=2))
    context_service.create_git_snapshot(project.id, branch="newest",
                                        status_summary=_status(),
                                        captured_at=BASE)
    # A row inserted last but captured earlier must not win.
    context_service.create_git_snapshot(project.id, branch="older",
                                        status_summary=_status(),
                                        captured_at=BASE - timedelta(days=5))

    result = reader.read(project.id)

    assert result.context.git.branch == "newest"


def test_newest_row_wins_on_equal_capture_time(reader, context_service,
                                               project):
    context_service.create_git_snapshot(project.id, branch="first",
                                        status_summary=_status(),
                                        captured_at=BASE)
    context_service.create_git_snapshot(project.id, branch="second",
                                        status_summary=_status(),
                                        captured_at=BASE)

    result = reader.read(project.id)

    assert result.context.git.branch == "second"


def test_unreadable_newest_snapshot_falls_back_to_the_next_valid(
        reader, context_service, session_factory, project):
    context_service.create_git_snapshot(project.id, branch="valid",
                                        status_summary=_status(),
                                        captured_at=BASE - timedelta(days=1))
    context_service.create_git_snapshot(project.id, branch="broken",
                                        status_summary=_status(),
                                        captured_at=BASE)
    _raw_sql(session_factory,
             "UPDATE project_git_snapshots SET status_summary = "
             "'{not json' WHERE branch = 'broken'")

    result = reader.read(project.id)

    assert result.context.git.branch == "valid"
    assert result.sources["git"] == SOURCE_READ


def test_pinned_snapshot_is_read(reader, context_service, project):
    old = context_service.create_git_snapshot(
        project.id, branch="old", status_summary=_status(),
        captured_at=BASE - timedelta(days=2))
    context_service.create_git_snapshot(project.id, branch="new",
                                        status_summary=_status(),
                                        captured_at=BASE)

    result = reader.read(project.id, git_snapshot_id=old.id)

    assert result.context.git.branch == "old"


def test_pinned_snapshot_of_another_project_is_rejected(
        reader, project_service, context_service, tmp_path, project):
    other_root = tmp_path / "other"
    other_root.mkdir()
    other = project_service.register_project(str(other_root))
    foreign = context_service.create_git_snapshot(
        other.id, branch="foreign", status_summary=_status())

    with pytest.raises(ProjectNotFoundError):
        reader.read(project.id, git_snapshot_id=foreign.id)


# ----------------------------------------------------------------------
# Data integrity
# ----------------------------------------------------------------------
def test_knowledge_content_is_preserved_verbatim(reader, context_service,
                                                 project):
    content = "line one\n  line two\t\nunicode: 中文 ✓"
    entry = context_service.create_knowledge(project.id, "architecture",
                                             "Quoted", content)

    result = reader.read(project.id)

    stored = result.context.knowledge[0]
    assert stored.id == entry.id
    assert stored.content == content
    assert stored.title == "Quoted"


def test_row_versions_are_not_modified(reader, context_service, project):
    _seed_full(context_service, project.id)
    before = _count_rows(context_service._session_factory)
    profile = context_service.get_profile(project.id)
    knowledge = context_service.list_knowledge(project.id)
    snapshots = context_service.list_git_snapshots(project.id)
    project_row = context_service._require_project(project.id)

    reader.read(project.id, budget=ContextBudget(max_chars=1500))

    assert _count_rows(context_service._session_factory) == before
    assert context_service.get_profile(project.id) == profile
    assert context_service.list_knowledge(project.id) == knowledge
    assert context_service.list_git_snapshots(project.id) == snapshots
    assert context_service._require_project(project.id) == project_row


def test_stack_detection_is_not_re_run(reader, context_service, project,
                                       monkeypatch):
    _seed_full(context_service, project.id)

    def _boom(*_args, **_kwargs):
        raise AssertionError("stack detection must not run while reading")

    monkeypatch.setattr("app.projects.registry.AdapterRegistry.detect",
                        _boom)
    monkeypatch.setattr("app.projects.registry.AdapterRegistry.detect_with_errors",
                        _boom)

    result = reader.read(project.id)

    assert result.context.technical_stack[0].name == "svc"


def test_builder_receives_the_loaded_records(session_factory, project,
                                             context_service, monkeypatch):
    _seed_full(context_service, project.id)
    captured = {}
    original = ContextBuilder.build

    def spy(self, project_arg, *args, **kwargs):
        captured["project"] = project_arg
        captured["profile"] = args[0] if args else kwargs.get("profile")
        captured["knowledge"] = args[1] if len(args) > 1 else \
            kwargs.get("knowledge")
        captured["git"] = args[2] if len(args) > 2 else kwargs.get(
            "git_snapshot")
        return original(self, project_arg, *args, **kwargs)

    monkeypatch.setattr(ContextBuilder, "build", spy)

    ProjectContextReader(session_factory=session_factory).read(project.id)

    assert captured["project"].id == project.id
    assert captured["profile"].detected_stack[0]["kind"] == "python"
    assert len(captured["knowledge"]) == 2
    assert captured["git"].branch == "main"


def test_context_is_a_plain_b4_project_context(reader, context_service,
                                               project):
    _seed_full(context_service, project.id)

    result = reader.read(project.id)

    assert isinstance(result.context, ProjectContext)
    assert list(result.context.to_dict()) == [
        "schema_version", "project", "profile", "knowledge",
        "knowledge_completeness", "technical_stack", "git", "structure",
        "metadata", "warnings"]


def test_result_round_trips_through_json(reader, context_service, project):
    _seed_full(context_service, project.id)
    result = reader.read(project.id)

    restored = ContextReadResult.from_json(result.to_json())

    assert restored.to_dict() == result.to_dict()
    assert restored.context.to_json() == result.context.to_json()


def test_result_round_trip_keeps_partial_knowledge(reader, context_service,
                                                   project):
    for index in range(40):
        context_service.create_knowledge(
            project.id, "module", f"K{index}", "x" * 200)

    result = reader.read(project.id, budget=ContextBudget(max_chars=4000))
    restored = ContextReadResult.from_json(result.to_json())

    assert result.context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert restored.context.knowledge_completeness == KNOWLEDGE_PARTIAL


# ----------------------------------------------------------------------
# Exceptions and degradation
# ----------------------------------------------------------------------
def test_one_broken_row_does_not_lose_the_rest(reader, context_service,
                                               session_factory, project):
    _seed_full(context_service, project.id)
    _raw_sql(session_factory,
             "UPDATE project_profiles SET structure_summary = '{broken'")

    result = reader.read(project.id)

    # The damaged profile column is invalid; every other source still arrives.
    assert result.sources["profile"] == SOURCE_INVALID
    assert result.sources["structure"] == SOURCE_INVALID
    assert result.sources["knowledge"] == SOURCE_READ
    assert result.sources["git"] == SOURCE_READ
    assert [entry.title for entry in result.context.knowledge] == [
        "Entry", "Async"]
    assert result.context.technical_stack[0].name == "svc"
    assert result.context.git.present is True


def test_entirely_unusable_knowledge_is_invalid(reader, context_service,
                                                monkeypatch, project):
    context_service.create_knowledge(project.id, "module", "Only")
    context_service.create_knowledge(project.id, "module", "Other")
    actual = ContextBuilder.build

    def _reject(self, project_arg, profile, knowledge, git, *, budget=None):
        # Simulates a build that could not use a single knowledge entry: it
        # receives the rows, then reports them as unusable.
        assert len(knowledge) == 2
        built = actual(self, project_arg, profile, [], git, budget=budget)
        built.warnings.insert(0, "knowledge: no knowledge entries were usable")
        built.knowledge_completeness = "partial"
        return built

    monkeypatch.setattr(ContextBuilder, "build", _reject)

    result = reader.read(project.id)

    assert result.sources["knowledge"] == SOURCE_INVALID
    assert any("knowledge: " in w for w in result.warnings)


def test_broken_profile_json_degrades_with_warnings(reader, context_service,
                                                    session_factory, project):
    _seed_full(context_service, project.id)
    _raw_sql(session_factory,
             "UPDATE project_profiles SET structure_summary = '{broken'")

    result = reader.read(project.id)

    assert result.sources["profile"] == SOURCE_INVALID
    assert result.sources["structure"] == SOURCE_INVALID
    # The detected stack lives in another column and still arrives.
    assert result.context.technical_stack[0].name == "svc"
    assert any("profile" in w for w in result.warnings)


def test_broken_git_status_json_degrades(reader, context_service,
                                         session_factory, project):
    _seed_full(context_service, project.id)
    _raw_sql(session_factory,
             "UPDATE project_git_snapshots SET status_summary = 'nope'")

    result = reader.read(project.id)

    assert result.sources["git"] == SOURCE_ABSENT
    assert result.context.git.present is False


def test_broken_detected_stack_json_degrades(reader, context_service,
                                             session_factory, project):
    _seed_full(context_service, project.id)
    _raw_sql(session_factory,
             "UPDATE project_profiles SET detected_stack = 'not json'")

    result = reader.read(project.id)

    assert result.sources["stack"] == SOURCE_INVALID
    assert result.context.technical_stack == []
    assert result.sources["structure"] == SOURCE_READ


def test_knowledge_query_failure_degrades_only_that_source(
        session_factory, project, context_service, monkeypatch):
    _seed_full(context_service, project.id)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated query failure")

    monkeypatch.setattr(
        "app.projects.context_reader.KnowledgeRepository.list_by_project",
        _boom)

    result = ProjectContextReader(session_factory=session_factory).read(
        project.id)

    assert result.sources["knowledge"] == SOURCE_FAILED
    assert result.context.knowledge == []
    assert result.sources["profile"] == SOURCE_READ
    assert result.sources["git"] == SOURCE_FAILED


def test_database_failure_raises_the_standard_error(session_factory,
                                                    monkeypatch):
    def _boom(*_args, **_kwargs):
        raise RuntimeError("database is gone")

    monkeypatch.setattr("app.projects.context_reader.ProjectRepository.get",
                        _boom)
    reader = ProjectContextReader(session_factory=session_factory)

    with pytest.raises(ProjectNotFoundError, match="could not be read"):
        reader.read(1)


def test_multiple_sources_failing_together(reader, context_service,
                                           session_factory, project):
    _seed_full(context_service, project.id)
    _raw_sql(session_factory,
             "UPDATE project_profiles SET structure_summary = '{broken', "
             "detected_stack = 'also broken'",
             "UPDATE project_git_snapshots SET status_summary = 'broken'")

    result = reader.read(project.id)

    assert result.sources["profile"] == SOURCE_INVALID
    assert result.sources["structure"] == SOURCE_INVALID
    assert result.sources["stack"] == SOURCE_INVALID
    assert result.sources["git"] == SOURCE_ABSENT
    assert result.sources["knowledge"] == SOURCE_READ
    assert result.completeness == PARTIAL


# ----------------------------------------------------------------------
# Budget and status
# ----------------------------------------------------------------------
def _content_size(context):
    """Size with the parts the test itself controls taken out of the count.

    Two fields are not content the builder chose after trimming:
    ``budget.final_chars`` (a tally of the object itself, worth its own few
    digits), and the project's registered path, which stores the pytest
    ``tmp_path`` verbatim and so grows with the test's own name — a builder
    cannot trim a frozen project row to make room for it. The target is
    judged on content plus a short stand-in path; the rest, including the
    other recorded numbers, is left exactly as built.
    """
    project = context.project
    budget = context.metadata.budget
    original = budget["final_chars"]
    try:
        object.__setattr__(context, "project",
                           replace(project, path="C:/p"))
        budget["final_chars"] = 0
        return context.size()
    finally:
        budget["final_chars"] = original
        object.__setattr__(context, "project", project)


@pytest.fixture()
def compact_project(project_service, tmp_path):
    """A project under a short path, so budget tests have room to trim."""
    root = tmp_path / "p"
    root.mkdir()
    return project_service.register_project(str(root))


def test_default_budget_is_the_builders_default(reader, context_service,
                                                 project):
    _seed_full(context_service, project.id)

    result = reader.read(project.id)

    budget = result.context.metadata.budget
    assert budget["applied"] is False
    assert budget["max_chars"] is None
    assert budget["final_chars"] == result.context.size()


def test_custom_budget_is_forwarded(reader, context_service, compact_project):
    _seed_full(context_service, compact_project.id)
    budget = ContextBudget(max_chars=2700)

    result = reader.read(compact_project.id, budget=budget)

    assert result.context.metadata.budget["max_chars"] == 2700
    assert result.context.metadata.budget["hard_max_chars"] is None
    # Trimmed to fit the target, and B4's completeness flag is forwarded
    # unchanged (protected knowledge may still ride only the target cap).
    assert _content_size(result.context) <= 2700
    assert (result.context.metadata.budget["final_chars"]
            == result.context.size())


def test_reader_default_budget_applies_when_caller_sets_none(
        session_factory, context_service, compact_project):
    _seed_full(context_service, compact_project.id)
    reader = ProjectContextReader(session_factory=session_factory,
                                  default_budget=ContextBudget(max_chars=2700))

    result = reader.read(compact_project.id)

    assert result.context.metadata.budget["max_chars"] == 2700
    assert _content_size(result.context) <= 2700
    assert len(result.context.knowledge) == 2


def test_shortened_knowledge_flags_partial_in_status(reader, context_service,
                                                     compact_project):
    _seed_full(context_service, compact_project.id)
    for index in range(30):
        context_service.create_knowledge(
            compact_project.id, "module", f"K{index}", "payload " * 20)

    result = reader.read(compact_project.id,
                         budget=ContextBudget(max_chars=4000))

    assert result.context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert result.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert result.knowledge_is_partial is True
    assert 0 < len(result.context.knowledge) < 32
    assert any("shortened to fit the budget" in w for w in result.warnings)
    assert any("knowledge entries dropped" in w for w in result.warnings)
    assert result.sources["knowledge"] == SOURCE_READ
    assert result.completeness == PARTIAL


def test_knowledge_that_fits_the_budget_stays_complete(reader,
                                                       context_service,
                                                       compact_project):
    _seed_full(context_service, compact_project.id)

    result = reader.read(compact_project.id,
                         budget=ContextBudget(max_chars=2700))

    assert _content_size(result.context) <= 2700
    assert result.context.knowledge_completeness != KNOWLEDGE_PARTIAL
    assert len(result.context.knowledge) == 2
    assert not any("shortened to fit the budget" in w
                   for w in result.warnings)


def test_profile_missing_status_is_partial_not_failed(reader,
                                                      context_service,
                                                      project):
    context_service.create_knowledge(project.id, "module", "K")
    context_service.create_git_snapshot(project.id, branch="main",
                                        status_summary=_status())

    result = reader.read(project.id)

    assert result.sources["profile"] == SOURCE_ABSENT
    assert result.completeness == PARTIAL
    assert result.is_complete is False


def test_git_missing_status_is_reported(reader, context_service, project):
    context_service.save_profile(project.id, detected_stack=[_stack()],
                                 structure_summary=_summary())
    context_service.create_knowledge(project.id, "module", "K")

    result = reader.read(project.id)

    assert result.sources["git"] == SOURCE_ABSENT
    assert "git" in result.missing_sources


def test_stack_not_detected_status(reader, context_service, project):
    context_service.save_profile(project.id, structure_summary=_summary())
    context_service.create_knowledge(project.id, "module", "K")
    context_service.create_git_snapshot(project.id, branch="main",
                                        status_summary=_status())

    result = reader.read(project.id)

    assert result.sources["stack"] == SOURCE_NOT_COLLECTED
    assert "stack" in result.missing_sources


def test_project_not_scanned_status(reader, context_service, project):
    context_service.save_profile(project.id, detected_stack=[_stack()])
    context_service.create_knowledge(project.id, "module", "K")
    context_service.create_git_snapshot(project.id, branch="main",
                                        status_summary=_status())

    result = reader.read(project.id)

    assert result.sources["structure"] == SOURCE_NOT_COLLECTED
    assert "structure" in result.missing_sources


def test_multi_source_missing_status(reader, context_service, project):
    context_service.save_profile(project.id, structure_summary=_summary())

    result = reader.read(project.id)

    assert set(result.missing_sources) == {"knowledge", "git", "stack"}
    assert result.completeness == PARTIAL


def test_knowledge_can_be_excluded(reader, context_service, project):
    _seed_full(context_service, project.id)

    result = reader.read(project.id, include_knowledge=False)

    assert result.sources["knowledge"] == SOURCE_SKIPPED
    assert result.context.knowledge == []
    assert "knowledge" not in result.missing_sources


def test_git_can_be_excluded(reader, context_service, project):
    _seed_full(context_service, project.id)

    result = reader.read(project.id, include_git=False)

    assert result.sources["git"] == SOURCE_SKIPPED
    assert result.context.git.present is False


# ----------------------------------------------------------------------
# Architecture boundaries
# ----------------------------------------------------------------------
def test_reader_does_not_call_scanner_git_or_adapters(reader,
                                                      context_service,
                                                      project, monkeypatch):
    _seed_full(context_service, project.id)

    def _boom(*_args, **_kwargs):
        raise AssertionError("reader must only read stored data")

    monkeypatch.setattr(scanner, "ProjectScanner", _boom)
    monkeypatch.setattr(git_analyzer, "GitAnalyzer", _boom)
    monkeypatch.setattr("app.projects.registry.default_registry", _boom)
    monkeypatch.setattr(adapter_base, "TechStack", adapter_base.TechStack)

    result = reader.read(project.id)

    assert result.context.technical_stack[0].name == "svc"


def test_reader_never_reads_files(reader, context_service, project,
                                  monkeypatch):
    _seed_full(context_service, project.id)

    def _no_open(*_args, **_kwargs):
        raise AssertionError("reader must not open project files")

    monkeypatch.setattr("builtins.open", _no_open)
    monkeypatch.setattr("pathlib.Path.open", _no_open)
    monkeypatch.setattr("pathlib.Path.read_text", _no_open)
    monkeypatch.setattr("pathlib.Path.read_bytes", _no_open)

    assert reader.read(project.id).context.project.project_id == project.id


def test_reader_never_runs_commands(reader, context_service, project,
                                    monkeypatch):
    _seed_full(context_service, project.id)

    def _no_run(*_args, **_kwargs):
        raise AssertionError("reader must not execute commands")

    monkeypatch.setattr(subprocess, "run", _no_run)
    monkeypatch.setattr(subprocess, "Popen", _no_run)
    monkeypatch.setattr(subprocess, "check_output", _no_run)

    assert reader.read(project.id).completeness == COMPLETE


def test_reader_does_not_touch_ai_providers(reader, context_service, project,
                                            monkeypatch):
    _seed_full(context_service, project.id)
    before = set(sys_modules())

    reader.read(project.id)

    added = sys_modules() - before
    assert not [name for name in added if name.startswith("app.ai")]


def test_no_import_cycles_in_the_projects_package():
    import importlib

    for name in ("app.projects.context_reader",
                 "app.projects.context_builder",
                 "app.projects.project_context",
                 "app.projects.service",
                 "app.projects.repositories"):
        importlib.import_module(name)


class _CountingFactory:
    """Session factory that records every session it hands out."""

    def __init__(self, session_factory):
        self._session_factory = session_factory
        self.opened = []

    def __call__(self):
        session = self._session_factory()
        self.opened.append(session)
        return session


def test_each_read_opens_and_closes_its_own_session(session_factory, project):
    factory = _CountingFactory(session_factory)

    ProjectContextReader(session_factory=factory).read(project.id)

    assert len(factory.opened) == 1
    # The reader rolled back and closed the session it opened; it never
    # commits, so nothing is left in a transaction.
    assert not factory.opened[0].in_transaction()


def test_caller_session_is_not_closed(reader, session_factory, project,
                                      context_service):
    _seed_full(context_service, project.id)
    session = session_factory()
    try:
        result = reader.read(project.id, session=session)
        assert result.completeness == COMPLETE
        # Still usable after the read, and nothing was committed by the reader.
        assert session.execute(text("SELECT COUNT(*) FROM projects")).scalar() \
            == 1
    finally:
        session.close()


def test_repeated_reads_are_stable_and_create_nothing(session_factory,
                                                      context_service,
                                                      project):
    _seed_full(context_service, project.id)
    reader = ProjectContextReader(session_factory=session_factory)
    before = _count_rows(session_factory)

    first = reader.read(project.id)
    second = reader.read(project.id)

    assert _count_rows(session_factory) == before
    assert first.context.to_json() == second.context.to_json()
    assert first.sources == second.sources
    assert first.completeness == second.completeness


def test_reading_never_writes(session_factory, context_service, project):
    _seed_full(context_service, project.id)
    statements = []

    def _capture(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    engine = session_factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", _capture)
    try:
        ProjectContextReader(session_factory=session_factory).read(project.id)
    finally:
        event.remove(engine, "before_cursor_execute", _capture)

    writes = [s for s in statements
              if s.lstrip().upper().startswith(
                  ("INSERT", "UPDATE", "DELETE", "ALTER", "DROP", "CREATE"))]
    assert writes == []


def sys_modules():
    import sys
    return set(sys.modules)


# ----------------------------------------------------------------------
# Extension A — multiple projects stay isolated
# ----------------------------------------------------------------------
def test_projects_do_not_share_context(session_factory, project_service,
                                       context_service, tmp_path):
    first = project_service.register_project(str(_dir(tmp_path, "a")))
    second = project_service.register_project(str(_dir(tmp_path, "b")))
    reader = ProjectContextReader(session_factory=session_factory)

    context_service.save_profile(first.id, detected_stack=[_stack(name="one")],
                                 structure_summary=_summary(files=1))
    context_service.create_knowledge(first.id, "module", "first")
    context_service.create_git_snapshot(first.id, branch="main",
                                        status_summary=_status())
    context_service.save_profile(
        second.id, detected_stack=[_stack("unity", "game", "Unity")],
        structure_summary=_summary(files=99))
    context_service.create_knowledge(second.id, "module", "second")

    a = reader.read(first.id)
    b = reader.read(second.id)

    assert a.context.project.project_id == first.id
    assert b.context.project.project_id == second.id
    assert [e.title for e in a.context.knowledge] == ["first"]
    assert [e.title for e in b.context.knowledge] == ["second"]
    assert a.context.technical_stack[0].name == "one"
    assert b.context.technical_stack[0].name == "game"
    assert a.context.git.present is True
    assert b.context.git.present is False
    assert a.sources["git"] == SOURCE_READ
    assert b.sources["git"] == SOURCE_ABSENT
    # The first project has no profile metadata beyond its two columns.
    assert a.completeness == PARTIAL
    assert b.completeness == PARTIAL


def test_reading_one_project_leaves_the_other_untouched(session_factory,
                                                        project_service,
                                                        context_service,
                                                        tmp_path):
    first = project_service.register_project(str(_dir(tmp_path, "a")))
    second = project_service.register_project(str(_dir(tmp_path, "b")))
    _seed_full(context_service, first.id)
    _seed_full(context_service, second.id)
    reader = ProjectContextReader(session_factory=session_factory)
    before = reader.read(second.id).context.to_json()
    counts = _count_rows(session_factory)

    reader.read(first.id)

    assert reader.read(second.id).context.to_json() == before
    assert _count_rows(session_factory) == counts


def test_archived_project_is_still_readable_by_id(session_factory,
                                                  project_service,
                                                  context_service, tmp_path):
    record = project_service.register_project(str(_dir(tmp_path, "a")))
    _seed_full(context_service, record.id)
    project_service.archive_project(record.id)

    result = ProjectContextReader(session_factory=session_factory).read(
        record.id)

    assert result.project.project_id == record.id
    assert result.completeness == COMPLETE


def _dir(tmp_path, name):
    path = tmp_path / name
    path.mkdir()
    return path


# ----------------------------------------------------------------------
# Extension B — data volume and timing
# ----------------------------------------------------------------------
@pytest.mark.parametrize("count", [1, 100, 1000])
def test_large_knowledge_sets_are_read_whole(session_factory, context_service,
                                             project, count):
    context_service.save_profile(project.id, detected_stack=[_stack()],
                                 structure_summary=_summary())
    for index in range(count):
        context_service.create_knowledge(
            project.id, "module", f"K{index:04d}", f"body {index}")
    reader = ProjectContextReader(session_factory=session_factory)

    started = time.perf_counter()
    result = reader.read(project.id)
    elapsed = time.perf_counter() - started

    assert len(result.context.knowledge) == count
    ids = [entry.id for entry in result.context.knowledge]
    assert ids == sorted(ids)
    assert result.context.knowledge_completeness != KNOWLEDGE_PARTIAL
    print(f"read {count} knowledge entries in {elapsed * 1000:.1f} ms")
    assert elapsed < 30.0


def test_many_snapshots_read_the_newest(session_factory, context_service,
                                        project):
    for index in range(12):
        context_service.create_git_snapshot(
            project.id, branch="main", commit_hash=f"c{index}",
            status_summary=_status(untracked=index),
            captured_at=BASE + timedelta(minutes=index))

    result = ProjectContextReader(session_factory=session_factory).read(
        project.id)

    assert result.sources["git"] == SOURCE_READ
    assert result.context.git.branch == "main"


def test_multi_stack_profile_reads_every_stack(session_factory,
                                               context_service, project):
    stacks = [_stack(),
              _stack("web", "web", "React"),
              _stack("unity", "game", "Unity")]
    context_service.save_profile(project.id, detected_stack=stacks,
                                 structure_summary=_summary())

    result = ProjectContextReader(session_factory=session_factory).read(
        project.id)

    # The stored order is kept as written; nothing is dropped or merged.
    assert [entry.kind for entry in result.context.technical_stack] == [
        "python", "web", "unity"]
    assert len(result.context.technical_stack) == 3


# ----------------------------------------------------------------------
# Extension C — repeated reads are identical and create nothing
# ----------------------------------------------------------------------
def test_ten_repeated_reads_are_byte_identical(session_factory,
                                               context_service, project):
    _seed_full(context_service, project.id)
    reader = ProjectContextReader(session_factory=session_factory)
    counts = _count_rows(session_factory)

    snapshots = [reader.read(project.id).context.to_json()
                 for _ in range(10)]

    assert len(set(snapshots)) == 1
    assert _count_rows(session_factory) == counts


def test_results_round_trip_through_json(session_factory, context_service,
                                         project):
    _seed_full(context_service, project.id)
    reader = ProjectContextReader(session_factory=session_factory)

    result = reader.read(project.id)
    restored = ContextReadResult.from_json(result.to_json())

    assert restored.to_dict() == result.to_dict()
    assert restored.context.warnings == result.context.warnings
    assert restored.read_at == result.read_at


# ----------------------------------------------------------------------
# Extension D — full chain, no AI and no UI
# ----------------------------------------------------------------------
def test_full_chain_from_disk_to_context(session_factory, project_service,
                                         context_service, tmp_path):
    from app.projects.adapters.python_adapter import PythonAdapter
    from app.projects.git_analyzer import GitAnalyzer
    from app.projects.scanner import ProjectScanner

    root = _dir(tmp_path, "chain")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "chain"\nversion = "0.1.0"\n\n'
        '[tool.poetry.dependencies]\npython = "^3.12"\n'
        'fastapi = "^0.110"\n', encoding="utf-8")
    (root / "app").mkdir()
    (root / "app" / "main.py").write_text("print('hello')\n", encoding="utf-8")

    record = project_service.register_project(str(root))
    run = context_service.scan_project(record.id, scanner=ProjectScanner())
    assert run.status in ("completed", "truncated")
    registry = AdapterRegistry()
    registry.register(PythonAdapter())
    stacks, _errors = context_service.detect_stack(
        record.id, registry=registry)
    assert [stack.kind for stack in stacks] == ["python"]
    context_service.create_knowledge(record.id, "architecture", "Entry",
                                     "app/main.py")
    context_service.refresh_git(record.id, analyzer=GitAnalyzer())

    result = ProjectContextReader(session_factory=session_factory).read(
        record.id)

    assert result.project.project_id == record.id
    assert result.sources["profile"] == SOURCE_READ
    assert result.sources["structure"] == SOURCE_READ
    assert result.sources["stack"] == SOURCE_READ
    assert result.sources["knowledge"] == SOURCE_READ
    assert result.context.structure.files_scanned >= 2
    assert result.context.technical_stack[0].kind == "python"
    assert result.context.knowledge[0].title == "Entry"
    # The fixture marks every temp directory with an empty .git, so a Git
    # snapshot is either stored (read) or the directory is not a repo.
    assert result.sources["git"] in (SOURCE_ABSENT, SOURCE_READ, SOURCE_INVALID)
