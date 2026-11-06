"""Project registration and lifecycle rules."""
from __future__ import annotations

import pytest

from app.core.exceptions import ProjectError, ProjectNotFoundError
from app.projects.service import ProjectService


def _register(service: ProjectService, directory, name="P"):
    return service.register_project(str(directory), name=name)


def _register_pair(service: ProjectService, tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    return (service.register_project(str(tmp_path / "a")),
            service.register_project(str(tmp_path / "b")))


# ----------------------------------------------------------------------
# Registration and queries
# ----------------------------------------------------------------------
def test_register_project_creates_active_project(project_service, project_dir):
    project = _register(project_service, project_dir, "Demo")
    assert project.id > 0
    assert project.name == "Demo"
    assert project.path.endswith("project")
    assert project.enabled is True
    assert project.project_type == "unknown"
    assert project.created_at is not None
    assert project.updated_at is not None
    assert project.archived_at is None
    assert project.is_archived is False


def test_register_uses_directory_name_by_default(project_service, project_dir):
    project = project_service.register_project(str(project_dir))
    assert project.name == project_dir.name


def test_register_rejects_missing_directory(project_service, tmp_path):
    with pytest.raises(ProjectError, match="cannot be resolved"):
        project_service.register_project(str(tmp_path / "absent"))


def test_register_rejects_file(project_service, tmp_path):
    file_path = tmp_path / "a.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(ProjectError, match="not a directory"):
        project_service.register_project(str(file_path))


def test_register_rejects_empty_path(project_service):
    with pytest.raises(ProjectError, match="non-empty"):
        project_service.register_project("   ")


def test_duplicate_path_is_rejected_without_deleting_anything(
        project_service, project_dir):
    first = _register(project_service, project_dir)
    with pytest.raises(ProjectError, match="already registered"):
        _register(project_service, project_dir)
    assert project_service.get_project(first.id).id == first.id
    assert len(project_service.list_projects(include_archived=True)) == 1


def test_get_project_and_unknown_id(project_service, project_dir):
    project = _register(project_service, project_dir)
    assert project_service.get_project(project.id).id == project.id
    with pytest.raises(ProjectNotFoundError):
        project_service.get_project(9999)


def test_list_projects_excludes_archived_by_default(
        project_service, tmp_path):
    a, b = _register_pair(project_service, tmp_path)
    project_service.archive_project(b.id)

    assert [p.id for p in project_service.list_projects()] == [a.id]
    assert [p.id for p in project_service.list_projects(
        include_archived=True)] == [a.id, b.id]


def test_enabled_filters_without_affecting_archive(
        project_service, project_dir):
    project = _register(project_service, project_dir)
    project_service.set_enabled(project.id, False)
    still_listed = project_service.list_projects()
    assert [p.id for p in still_listed] == [project.id]
    assert still_listed[0].is_archived is False
    assert project_service.list_projects(enabled_only=True) == []


# ----------------------------------------------------------------------
# Archive / restore
# ----------------------------------------------------------------------
def test_archive_hides_project_but_keeps_enabled(project_service, project_dir):
    project = _register(project_service, project_dir)
    archived = project_service.archive_project(project.id)
    assert archived.is_archived is True
    assert archived.enabled is True
    assert archived.archived_at is not None
    assert project_service.list_projects() == []


def test_archive_is_idempotent(project_service, project_dir):
    project = _register(project_service, project_dir)
    first = project_service.archive_project(project.id)
    second = project_service.archive_project(project.id)
    assert first.archived_at == second.archived_at


def test_restore_brings_project_back(project_service, project_dir):
    project = _register(project_service, project_dir)
    project_service.archive_project(project.id)
    restored = project_service.restore_project(project.id)
    assert restored.is_archived is False
    assert [p.id for p in project_service.list_projects()] == [project.id]


def test_archive_unknown_project_raises(project_service):
    with pytest.raises(ProjectNotFoundError):
        project_service.archive_project(12345)
    with pytest.raises(ProjectNotFoundError):
        project_service.restore_project(12345)


# ----------------------------------------------------------------------
# Permanent deletion
# ----------------------------------------------------------------------
def test_permanent_delete_requires_confirmation(
        project_service, context_service, project_dir):
    project = _register(project_service, project_dir)
    context_service.create_knowledge(project.id, "architecture", "A", "text")
    for wrong in ("", "yes", "delete", "Permanently_Delete"):
        with pytest.raises(ProjectError, match="confirm"):
            project_service.permanently_delete_project(
                project.id, confirm=wrong)
    # Nothing was removed by the rejected attempts.
    assert project_service.get_project(project.id).id == project.id
    assert len(context_service.list_knowledge(project.id)) == 1


def test_confirmed_delete_removes_project_and_children(
        project_service, context_service, project_dir):
    project = _register(project_service, project_dir)
    context_service.save_profile(project.id, detected_stack={"language": "python"})
    context_service.create_knowledge(project.id, "architecture", "A", "text")
    context_service.create_git_snapshot(project.id, branch="main")
    context_service.create_scan_run(project.id, "completed")

    deleted = project_service.permanently_delete_project(
        project.id, confirm=ProjectService.CONFIRM_DELETE)

    assert deleted == {"knowledge": 1, "snapshots": 1, "scan_runs": 1,
                       "profiles": 1, "projects": 1}
    with pytest.raises(ProjectNotFoundError):
        project_service.get_project(project.id)
    with pytest.raises(ProjectNotFoundError):
        context_service.list_knowledge(project.id)


def test_delete_of_archived_project_also_requires_confirmation(
        project_service, project_dir):
    project = _register(project_service, project_dir)
    project_service.archive_project(project.id)
    with pytest.raises(ProjectError, match="confirm"):
        project_service.permanently_delete_project(project.id, confirm="x")
    assert project_service.get_project(project.id).is_archived


def test_archive_then_delete_keeps_other_projects(
        project_service, context_service, tmp_path):
    a, b = _register_pair(project_service, tmp_path)
    context_service.create_knowledge(b.id, "module", "B", "keep me")
    project_service.archive_project(a.id)
    project_service.permanently_delete_project(
        a.id, confirm=ProjectService.CONFIRM_DELETE)
    assert [p.id for p in project_service.list_projects(
        include_archived=True)] == [b.id]
    assert [k.title for k in context_service.list_knowledge(b.id)] == ["B"]


def test_registration_can_skip_existing_path_check(session_factory, tmp_path):
    service = ProjectService(session_factory=session_factory,
                             require_existing_path=False)
    project = service.register_project(str(tmp_path / "not-created"))
    assert project.path.endswith("not-created")


def test_injected_session_factory_is_used(session_factory):
    service = ProjectService(session_factory=session_factory)
    assert service._session_factory is session_factory
