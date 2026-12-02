"""Repositories and context service: isolation, retention, sanitisation."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.exceptions import (
    DuplicateProjectKnowledgeError,
    ProjectNotFoundError,
)
from app.projects.context import sanitize_remote_url
from app.projects.repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)


@pytest.fixture()
def two_projects(project_service, tmp_path):
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
    a = project_service.register_project(str(tmp_path / "alpha"), name="Alpha")
    b = project_service.register_project(str(tmp_path / "beta"), name="Beta")
    return a, b


# ----------------------------------------------------------------------
# Profile
# ----------------------------------------------------------------------
def test_profile_create_and_replace(context_service, two_projects):
    a, _ = two_projects
    created = context_service.save_profile(
        a.id, detected_stack={"language": "python"},
        structure_summary={"dirs": 3}, metadata={"files": 10})
    assert created.project_id == a.id
    assert created.detected_stack == {"language": "python"}
    assert created.metadata == {"files": 10}

    replaced = context_service.save_profile(a.id, detected_stack={"language": "web"})
    assert replaced.id == created.id          # one row per project
    assert replaced.detected_stack == {"language": "web"}
    assert replaced.structure_summary is None  # replacement is a full overwrite
    assert replaced.created_at == created.created_at


def test_profile_update_changes_only_given_fields(context_service, two_projects):
    a, _ = two_projects
    context_service.save_profile(a.id, detected_stack={"language": "python"},
                                 structure_summary={"dirs": 2})
    updated = context_service.update_profile(a.id, metadata={"updated": True})
    assert updated.detected_stack == {"language": "python"}
    assert updated.structure_summary == {"dirs": 2}
    assert updated.metadata == {"updated": True}


def test_profile_update_requires_existing_profile(context_service, two_projects):
    a, _ = two_projects
    with pytest.raises(ProjectNotFoundError):
        context_service.update_profile(a.id, metadata={"x": 1})


def test_profile_is_isolated_between_projects(context_service, two_projects):
    a, b = two_projects
    context_service.save_profile(a.id, detected_stack={"language": "python"})
    assert context_service.get_profile(a.id).detected_stack == {"language": "python"}
    assert context_service.get_profile(b.id) is None


def test_profile_save_does_not_touch_knowledge(context_service, two_projects):
    a, _ = two_projects
    context_service.create_knowledge(a.id, "architecture", "Arch", "manual")
    before = context_service.list_knowledge(a.id)
    context_service.save_profile(a.id, detected_stack={"language": "python"})
    context_service.save_profile(a.id, detected_stack={"language": "unity"})
    after = context_service.list_knowledge(a.id)
    assert [(k.id, k.title, k.content) for k in after] == [
        (k.id, k.title, k.content) for k in before]


def test_profile_save_replaces_at_most_one_row_per_project(
        session, context_service, two_projects):
    a, b = two_projects
    repository = ProfileRepository(session)
    context_service.save_profile(a.id, detected_stack={"language": "python"})
    context_service.save_profile(a.id, detected_stack={"language": "web"})
    assert repository.get_by_project(a.id).detected_stack == {"language": "web"}
    assert repository.get_by_project(b.id) is None
    with session.no_autoflush:
        from sqlalchemy import text
        count = session.execute(text(
            "SELECT COUNT(*) FROM project_profiles WHERE project_id=:p"),
            {"p": a.id}).scalar_one()
    assert count == 1


# ----------------------------------------------------------------------
# Knowledge
# ----------------------------------------------------------------------
def test_knowledge_crud(context_service, two_projects):
    a, _ = two_projects
    created = context_service.create_knowledge(
        a.id, "architecture", "Layers", "UI -> service -> repo")
    fetched = context_service.get_knowledge(a.id, created.id)
    assert (fetched.title, fetched.content, fetched.knowledge_type) == (
        "Layers", "UI -> service -> repo", "architecture")

    updated = context_service.update_knowledge(
        a.id, created.id, content="UI -> service -> repo -> db")
    assert updated.content == "UI -> service -> repo -> db"
    assert updated.title == "Layers"
    assert updated.updated_at >= created.updated_at

    context_service.delete_knowledge(a.id, created.id)
    assert context_service.list_knowledge(a.id) == []
    with pytest.raises(ProjectNotFoundError):
        context_service.get_knowledge(a.id, created.id)


def test_knowledge_list_filters_by_type(context_service, two_projects):
    a, _ = two_projects
    context_service.create_knowledge(a.id, "architecture", "A1", "x")
    context_service.create_knowledge(a.id, "module", "M1", "y")
    context_service.create_knowledge(a.id, "decision", "D1", "z")
    titles = [k.title for k in context_service.list_knowledge(
        a.id, knowledge_type="module")]
    assert titles == ["M1"]
    assert len(context_service.list_knowledge(a.id)) == 3


def test_knowledge_rejects_a_second_same_type_and_title(context_service,
                                                        two_projects):
    """P1.4-A: one entry per (project, type, title) — design §4.

    The read-before-insert check refuses the duplicate up front; the
    database unique constraint is the final guard for the concurrent case
    (verified in test_p1_4_a_database.py).
    """
    a, _ = two_projects
    first = context_service.create_knowledge(a.id, "module", "Same", "1")
    with pytest.raises(DuplicateProjectKnowledgeError):
        context_service.create_knowledge(a.id, "module", "Same", "2")
    assert len(context_service.list_knowledge(a.id)) == 1
    assert context_service.get_knowledge(a.id, first.id).content == "1"


def test_knowledge_allows_same_title_across_types(context_service,
                                                  two_projects):
    a, _ = two_projects
    context_service.create_knowledge(a.id, "module", "Same", "1")
    second = context_service.create_knowledge(a.id, "note", "Same", "2")
    assert second.id is not None
    assert len(context_service.list_knowledge(a.id)) == 2


def test_knowledge_allows_same_title_across_projects(context_service,
                                                     two_projects):
    a, b = two_projects
    context_service.create_knowledge(a.id, "module", "Same", "1")
    context_service.create_knowledge(b.id, "module", "Same", "2")
    assert len(context_service.list_knowledge(a.id)) == 1
    assert len(context_service.list_knowledge(b.id)) == 1


def test_knowledge_update_renaming_into_a_duplicate_is_refused(
        context_service, two_projects):
    a, _ = two_projects
    first = context_service.create_knowledge(a.id, "module", "Same", "1")
    context_service.create_knowledge(a.id, "module", "Other", "2")
    with pytest.raises(DuplicateProjectKnowledgeError):
        context_service.update_knowledge(a.id, first.id, title="Other")
    assert context_service.get_knowledge(a.id, first.id).title == "Same"


def test_knowledge_update_to_its_own_values_is_allowed(context_service,
                                                       two_projects):
    a, _ = two_projects
    first = context_service.create_knowledge(a.id, "module", "Same", "1")
    updated = context_service.update_knowledge(
        a.id, first.id, title="Same", content="3")
    assert (updated.title, updated.content) == ("Same", "3")


def test_knowledge_rejects_blank_fields(context_service, two_projects):
    a, _ = two_projects
    with pytest.raises(ValueError):
        context_service.create_knowledge(a.id, "", "T", "c")
    with pytest.raises(ValueError):
        context_service.create_knowledge(a.id, "module", "  ", "c")


def test_knowledge_isolated_between_projects(context_service, two_projects):
    a, b = two_projects
    entry = context_service.create_knowledge(a.id, "module", "OnlyA", "secret")
    assert [k.title for k in context_service.list_knowledge(a.id)] == ["OnlyA"]
    assert context_service.list_knowledge(b.id) == []
    # Addressing A's entry through B must fail, not return A's data.
    with pytest.raises(ProjectNotFoundError):
        context_service.get_knowledge(b.id, entry.id)
    with pytest.raises(ProjectNotFoundError):
        context_service.update_knowledge(b.id, entry.id, content="hijack")
    with pytest.raises(ProjectNotFoundError):
        context_service.delete_knowledge(b.id, entry.id)
    assert context_service.get_knowledge(a.id, entry.id).content == "secret"


def test_knowledge_unknown_project_is_rejected(context_service):
    with pytest.raises(ProjectNotFoundError):
        context_service.create_knowledge(4242, "module", "x", "y")
    with pytest.raises(ProjectNotFoundError):
        context_service.list_knowledge(4242)


# ----------------------------------------------------------------------
# Git snapshots
# ----------------------------------------------------------------------
def _snapshot(context_service, project_id, index):
    moment = datetime(2026, 1, 1) + timedelta(minutes=index)
    return context_service.create_git_snapshot(
        project_id, branch=f"b{index}", commit_hash=f"c{index}",
        captured_at=moment)


def test_snapshot_create_and_list_newest_first(context_service, two_projects):
    a, _ = two_projects
    _snapshot(context_service, a.id, 1)
    _snapshot(context_service, a.id, 2)
    branches = [s.branch for s in context_service.list_git_snapshots(a.id)]
    assert branches == ["b2", "b1"]


def test_snapshot_retains_only_newest_ten(context_service, two_projects):
    a, _ = two_projects
    for index in range(12):
        _snapshot(context_service, a.id, index)
    snapshots = context_service.list_git_snapshots(a.id)
    assert len(snapshots) == 10
    assert [s.branch for s in snapshots] == [f"b{i}" for i in range(11, 1, -1)]


def test_snapshot_pruning_only_affects_its_project(
        context_service, two_projects):
    a, b = two_projects
    for index in range(12):
        _snapshot(context_service, a.id, index)
    for index in range(3):
        _snapshot(context_service, b.id, index)
    assert len(context_service.list_git_snapshots(b.id)) == 3
    assert [s.branch for s in context_service.list_git_snapshots(b.id)] == [
        "b2", "b1", "b0"]


def test_snapshot_is_isolated_between_projects(context_service, two_projects):
    a, b = two_projects
    assert _snapshot(context_service, a.id, 0).project_id == a.id
    assert context_service.list_git_snapshots(b.id) == []


def test_snapshot_remote_url_is_sanitised(context_service, two_projects):
    a, _ = two_projects
    snapshot = context_service.create_git_snapshot(
        a.id, remote_url="https://user:pa55w0rd@example.com/org/repo.git")
    assert snapshot.remote_url == "https://example.com/org/repo.git"
    assert "pa55w0rd" not in snapshot.remote_url


def test_snapshot_does_not_store_access_token(context_service, two_projects):
    a, _ = two_projects
    snapshot = context_service.create_git_snapshot(
        a.id, remote_url="https://ghp_abc123@example.com/org/repo.git")
    assert "ghp_abc123" not in (snapshot.remote_url or "")


def test_snapshot_unknown_project_is_rejected(context_service):
    with pytest.raises(ProjectNotFoundError):
        context_service.create_git_snapshot(4242, branch="main")
    with pytest.raises(ProjectNotFoundError):
        context_service.list_git_snapshots(4242)


def test_repository_prune_counts_deleted_rows(session, context_service,
                                              two_projects):
    a, _ = two_projects
    for index in range(5):
        _snapshot(context_service, a.id, index)
    deleted = context_service.prune_git_snapshots(a.id, keep=2)
    assert deleted == 3
    assert len(context_service.list_git_snapshots(a.id)) == 2


# ----------------------------------------------------------------------
# Scan runs
# ----------------------------------------------------------------------
def test_scan_run_lifecycle(context_service, two_projects):
    a, _ = two_projects
    started = datetime(2026, 1, 2, 3, 0, 0)
    run = context_service.create_scan_run(
        a.id, "pending", started_at=started)
    assert run.status == "pending"
    assert run.finished_at is None
    assert run.files_scanned == 0
    assert run.truncated is False

    fetched = context_service.get_scan_run(a.id, run.id)
    assert fetched.id == run.id

    running = context_service.update_scan_run(a.id, run.id, status="running")
    assert running.status == "running"
    assert running.started_at == started

    finished = context_service.update_scan_run(
        a.id, run.id, status="truncated", files_scanned=150,
        total_bytes=2048, truncated=True,
        finished_at=started + timedelta(seconds=3))
    assert finished.status == "truncated"
    assert finished.files_scanned == 150
    assert finished.total_bytes == 2048
    assert finished.truncated is True
    assert finished.finished_at is not None


def test_scan_run_history_newest_first(context_service, two_projects):
    a, _ = two_projects
    for hour in range(3):
        context_service.create_scan_run(
            a.id, "completed", started_at=datetime(2026, 1, 1, hour))
    assert [r.started_at.hour for r in context_service.list_scan_runs(a.id)] == [
        2, 1, 0]


def test_scan_run_isolated_between_projects(context_service, two_projects):
    a, b = two_projects
    run = context_service.create_scan_run(a.id, "failed",
                                          error_message="boom")
    assert context_service.list_scan_runs(b.id) == []
    with pytest.raises(ProjectNotFoundError):
        context_service.get_scan_run(b.id, run.id)
    with pytest.raises(ProjectNotFoundError):
        context_service.update_scan_run(b.id, run.id, status="completed")
    assert context_service.get_scan_run(a.id, run.id).status == "failed"


def test_scan_run_unknown_project_is_rejected(context_service):
    with pytest.raises(ProjectNotFoundError):
        context_service.create_scan_run(4242, "pending")
    with pytest.raises(ProjectNotFoundError):
        context_service.list_scan_runs(4242)


# ----------------------------------------------------------------------
# Remote URL sanitisation
# ----------------------------------------------------------------------
@pytest.mark.parametrize("raw, expected", [
    ("https://user:password@example.com/org/repo.git",
     "https://example.com/org/repo.git"),
    ("https://ghp_token@example.com/org/repo.git",
     "https://example.com/org/repo.git"),
    ("https://token:x-oauth-basic@example.com/org/repo.git",
     "https://example.com/org/repo.git"),
    ("http://user:pass@example.com/repo.git", "http://example.com/repo.git"),
    ("https://example.com/org/repo.git",
     "https://example.com/org/repo.git"),
    ("http://example.com/repo", "http://example.com/repo"),
    ("git@github.com:owner/repo.git", "git@github.com:owner/repo.git"),
    ("git@example.com:path/to/repo.git", "git@example.com:path/to/repo.git"),
    ("ssh://git@example.com/owner/repo.git", "ssh://***@example.com/owner/repo.git"),
    ("ssh://deploy:secret@example.com/repo.git",
     "ssh://***@example.com/repo.git"),
    (None, None),
    ("", None),
    ("   ", None),
    ("not a url", "not a url"),
    ("user:pass@example.com/repo.git", "***@example.com/repo.git"),
])
def test_sanitize_remote_url(raw, expected):
    result = sanitize_remote_url(raw)
    assert result == expected
    for secret in ("password", "ghp_token", "x-oauth-basic", "secret"):
        assert secret not in (result or "")


def test_sanitize_remote_url_never_raises_on_odd_input():
    for raw in ("https://", "https://@host/x", "@", "://", "a@" * 50):
        sanitize_remote_url(raw)  # must not raise


# ----------------------------------------------------------------------
# Repository-level guards
# ----------------------------------------------------------------------
def test_repositories_filter_by_project(session, two_projects):
    a, b = two_projects
    knowledge = KnowledgeRepository(session)
    entry = knowledge.create(a.id, "module", "K", "v")
    with pytest.raises(ProjectNotFoundError):
        knowledge.get(b.id, entry.id)
    with pytest.raises(ProjectNotFoundError):
        knowledge.update(b.id, entry.id, title="hijacked")
    with pytest.raises(ProjectNotFoundError):
        knowledge.delete(b.id, entry.id)
    assert knowledge.get(a.id, entry.id).title == "K"
    knowledge.delete(a.id, entry.id)
    assert knowledge.list_by_project(a.id) == []


def test_project_repository_rejects_unknown_fields(session, two_projects):
    a, _ = two_projects
    repository = ProjectRepository(session)
    with pytest.raises(ProjectNotFoundError):
        repository.update(a.id, not_a_field=1)


def test_snapshot_repository_rejects_negative_keep(session, two_projects):
    a, _ = two_projects
    with pytest.raises(ValueError):
        GitSnapshotRepository(session).prune_old_snapshots(a.id, keep=-1)


def test_scan_run_repository_rejects_unknown_fields(session, two_projects):
    a, _ = two_projects
    repository = ScanRunRepository(session)
    run = repository.create(a.id, "pending")
    with pytest.raises(ProjectNotFoundError):
        repository.update(a.id, run.id, bogus=1)
