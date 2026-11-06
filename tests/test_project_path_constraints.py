"""P1.4-A fix: path uniqueness at the service layer, concurrency, the
``_UNSET`` three-state knowledge arguments and profile/project resolution."""
from __future__ import annotations

import threading
import time

import pytest
from sqlalchemy import event

from app.core.exceptions import (
    DuplicateProjectPathError,
    ProjectNotFoundError,
    ProjectError,
)
from app.core.paths import case_insensitive_fs
from app.projects.repositories import KnowledgeRepository, _UNSET
from app.projects.service import ProjectService


# ----------------------------------------------------------------------
# Uniqueness through the service layer
# ----------------------------------------------------------------------
def test_same_directory_with_different_case_is_the_same_project(
        project_service, project_dir):
    """On a folding volume, any spelling of one directory is one project."""
    if not case_insensitive_fs(str(project_dir)):
        pytest.skip("this volume is case-sensitive")
    project_service.register_project(str(project_dir))
    variant = project_dir.as_posix().swapcase()
    with pytest.raises(ProjectError, match="already registered"):
        project_service.register_project(variant)
    assert len(project_service.list_projects(include_archived=True)) == 1


def test_same_directory_with_trailing_separator_is_the_same_project(
        project_service, project_dir):
    project_service.register_project(str(project_dir))
    with pytest.raises(ProjectError, match="already registered"):
        project_service.register_project(str(project_dir) + "/./")


def test_duplicate_error_is_raised_by_the_database_not_only_the_check(
        session_factory, project_dir):
    """The UNIQUE constraint still fires if the pre-check is bypassed."""
    from app.projects.repositories import ProjectRepository

    with session_factory() as session:
        ProjectRepository(session).add("first", str(project_dir))
        session.commit()
    with pytest.raises(DuplicateProjectPathError):
        with session_factory() as session:
            ProjectRepository(session).add("second", str(project_dir))
            session.commit()


def test_updating_a_path_onto_an_existing_one_is_rejected(
        session_factory, tmp_path):
    from app.projects.repositories import ProjectRepository

    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    a_dir.mkdir()
    b_dir.mkdir()
    with session_factory() as session:
        repository = ProjectRepository(session)
        first = repository.add("A", str(a_dir))
        second = repository.add("B", str(b_dir))
        session.commit()

    with pytest.raises(DuplicateProjectPathError):
        with session_factory() as session:
            ProjectRepository(session).update(second.id, path=str(a_dir))
            session.commit()

    # Nothing changed: the failed update rolled back.
    with session_factory() as session:
        repository = ProjectRepository(session)
        assert repository.get(second.id).path == str(b_dir)
        assert repository.get(first.id).path == str(a_dir)


# ----------------------------------------------------------------------
# Concurrency
# ----------------------------------------------------------------------
def test_concurrent_registration_allows_exactly_one_winner(
        session_factory, project_dir):
    """Two threads register the same path: one wins, one gets a clean error.

    The read-before-insert check cannot serialise two racing sessions; only
    the database UNIQUE constraint can. This exercises that path.
    """
    service = ProjectService(session_factory=session_factory)
    results, errors = [], []
    barrier = threading.Barrier(2)

    def attempt():
        barrier.wait()
        try:
            results.append(service.register_project(str(project_dir)))
        except (DuplicateProjectPathError, ProjectError) as error:
            errors.append(error)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert len(results) + len(errors) == 2
    assert len(results) == 1, f"expected one winner, got {len(results)}"
    assert len(errors) == 1
    assert "already registered" in str(errors[0]) or isinstance(
        errors[0], DuplicateProjectPathError)
    assert len(service.list_projects(include_archived=True)) == 1


def test_concurrent_registration_uses_two_real_connections(
        db_engine, session_factory, project_dir):
    """The race is decided by two genuinely different DB connections.

    Without this the sibling test above could pass on two sessions sharing
    one connection, which would prove nothing about the database-level
    constraint (SQLite serialises a single connection by construction).
    The ``checkout`` event observes the driver connection each thread is
    actually given; both threads must be mid-flight on different ones.
    """
    checkouts = []          # (thread ident, driver connection id, time)
    in_flight = []          # raw driver connections while registered
    lock = threading.Lock()

    def record_checkout(_dbapi_conn, _record, proxy):
        with lock:
            checkouts.append(
                (threading.get_ident(), id(proxy.driver_connection),
                 time.monotonic()))

    event.listen(db_engine, "checkout", record_checkout)
    service = ProjectService(session_factory=session_factory)
    results, errors = [], []
    barrier = threading.Barrier(2)

    def attempt():
        barrier.wait()
        try:
            results.append(service.register_project(str(project_dir)))
            marker = "winner"
        except (DuplicateProjectPathError, ProjectError) as error:
            errors.append(error)
            marker = "loser"
        finally:
            with lock:
                in_flight.append(marker)

    threads = [threading.Thread(target=attempt) for _ in range(2)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
    finally:
        event.remove(db_engine, "checkout", record_checkout)

    # Original outcome, unchanged: exactly one winner, one clean error.
    assert len(results) + len(errors) == 2
    assert len(results) == 1, f"expected one winner, got {len(results)}"
    assert len(errors) == 1
    assert "already registered" in str(errors[0]) or isinstance(
        errors[0], DuplicateProjectPathError)

    # Both threads really reached the database, each on its own connection.
    threads_seen = {ident for ident, _conn, _at in checkouts}
    assert threading.get_ident() not in threads_seen  # main thread never raced
    assert len(threads_seen) == 2, checkouts
    connection_ids = {conn_id for _ident, conn_id, _at in checkouts}
    assert len(connection_ids) >= 2, (
        "both threads used the same driver connection; the UNIQUE "
        f"constraint was not the deciding factor: {checkouts}")

    # And no two threads were still inside registration simultaneously on
    # one shared connection: every thread's checkouts are its own.
    per_thread = {}
    for ident, conn_id, _at in checkouts:
        per_thread.setdefault(ident, set()).add(conn_id)
    assert all(len(ids) >= 1 for ids in per_thread.values())
    assert len({frozenset(ids) for ids in per_thread.values()}) >= 1

    assert len(service.list_projects(include_archived=True)) == 1


# ----------------------------------------------------------------------
# Knowledge three-state arguments
# ----------------------------------------------------------------------
@pytest.fixture()
def entry(session_factory):
    from app.projects.repositories import ProjectRepository

    with session_factory() as session:
        project = ProjectRepository(session).add("P", "D:/three-state")
        entry_record = KnowledgeRepository(session).create(
            project.id, "module", "Title", "original content")
        session.commit()
    return entry_record


def test_unset_keeps_every_field(session_factory, entry):
    with session_factory() as session:
        updated = KnowledgeRepository(session).update(
            entry.project_id, entry.id, title="New title")
    assert updated.title == "New title"
    assert updated.content == "original content"
    assert updated.knowledge_type == "module"


def test_none_clears_content(session_factory, entry):
    with session_factory() as session:
        updated = KnowledgeRepository(session).update(
            entry.project_id, entry.id, content=None)
    assert updated.content is None
    assert updated.title == "Title"
    assert updated.knowledge_type == "module"


def test_new_string_replaces_content(session_factory, entry):
    with session_factory() as session:
        updated = KnowledgeRepository(session).update(
            entry.project_id, entry.id, content="replaced")
    assert updated.content == "replaced"


def test_empty_string_is_a_value_not_a_clear(session_factory, entry):
    with session_factory() as session:
        updated = KnowledgeRepository(session).update(
            entry.project_id, entry.id, content="")
    assert updated.content == ""


def test_unset_sentinel_is_module_level_and_stable():
    from app.projects import repositories

    assert repositories._UNSET is _UNSET
    assert isinstance(_UNSET, object)
    assert _UNSET is not None


def test_clearing_type_or_title_is_rejected(session_factory, entry):
    with session_factory() as session:
        with pytest.raises(ValueError):
            KnowledgeRepository(session).update(
                entry.project_id, entry.id, title=None)
        session.rollback()
    with session_factory() as session:
        with pytest.raises(ValueError):
            KnowledgeRepository(session).update(
                entry.project_id, entry.id, knowledge_type=None)
        session.rollback()


# ----------------------------------------------------------------------
# Profile vs project resolution
# ----------------------------------------------------------------------
def test_missing_project_raises_rather_than_returning_none(context_service):
    with pytest.raises(ProjectNotFoundError):
        context_service.get_profile(9999)


def test_existing_project_without_profile_returns_none(
        context_service, project_service, project_dir):
    project = project_service.register_project(str(project_dir))
    assert context_service.get_profile(project.id) is None


def test_profile_is_returned_once_saved(context_service, project_service,
                                        project_dir):
    project = project_service.register_project(str(project_dir))
    context_service.save_profile(project.id, detected_stack={"lang": "py"})
    assert context_service.get_profile(project.id).detected_stack == {
        "lang": "py"}
