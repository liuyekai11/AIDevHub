"""P1.4-A database layer: new tables/columns, constraints and migrations.

Every test here builds its own SQLite file under ``tmp_path`` (or an
in-memory engine); none of them opens the production database.
"""
from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ProjectKnowledgeConflictError
from app.core.paths import path_key_for
from app.database import database as db
from app.database.models import (
    MAX_SNAPSHOTS_PER_PROJECT,
    Project,
    ProjectGitSnapshot,
    ProjectKnowledge,
    ProjectProfile,
    ProjectScanRun,
    utcnow,
)

P13_SYSTEM_CONFIG_DDL = (
    "CREATE TABLE system_config ("
    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
    "PRIMARY KEY (id), UNIQUE (key))"
)
P13_PROJECTS_DDL = (
    "CREATE TABLE projects ("
    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
)
# P1.3-era child table: no ``file_stats_json``/``entry_points_json``/
# ``truncated``/``scanned_at`` and no composite UNIQUE.
P13_PROFILE_DDL = (
    "CREATE TABLE project_profiles ("
    "id INTEGER NOT NULL, project_id INTEGER NOT NULL, detected_stack TEXT, "
    "structure_summary TEXT, meta TEXT, created_at DATETIME, "
    "updated_at DATETIME, PRIMARY KEY (id), UNIQUE (project_id), "
    "FOREIGN KEY(project_id) REFERENCES projects (id))"
)
P13_KNOWLEDGE_DDL = (
    "CREATE TABLE project_knowledge ("
    "id INTEGER NOT NULL, project_id INTEGER NOT NULL, "
    "knowledge_type VARCHAR(32) NOT NULL, title VARCHAR(256) NOT NULL, "
    "content TEXT, created_at DATETIME, updated_at DATETIME, PRIMARY KEY (id), "
    "FOREIGN KEY(project_id) REFERENCES projects (id))"
)
P13_GIT_DDL = (
    "CREATE TABLE project_git_snapshots ("
    "id INTEGER NOT NULL, project_id INTEGER NOT NULL, branch VARCHAR(256), "
    "commit_hash VARCHAR(128), status_summary TEXT, remote_url VARCHAR(1024), "
    "captured_at DATETIME NOT NULL, PRIMARY KEY (id), "
    "FOREIGN KEY(project_id) REFERENCES projects (id))"
)
P13_SCAN_RUN_DDL = (
    "CREATE TABLE project_scan_runs ("
    "id INTEGER NOT NULL, project_id INTEGER NOT NULL, "
    "status VARCHAR(32) NOT NULL, files_scanned INTEGER NOT NULL, "
    "total_bytes INTEGER NOT NULL, truncated BOOLEAN NOT NULL, "
    "error_message TEXT, started_at DATETIME NOT NULL, "
    "finished_at DATETIME, PRIMARY KEY (id), "
    "FOREIGN KEY(project_id) REFERENCES projects (id))"
)


def _p13_database(path, *, knowledge_rows=(), project_path=None):
    """A P1.3-shaped database (every table, pre-P1.4 columns), with data."""
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_SYSTEM_CONFIG_DDL)
        connection.execute(P13_PROJECTS_DDL)
        connection.execute(P13_PROFILE_DDL)
        connection.execute(P13_KNOWLEDGE_DDL)
        connection.execute(P13_GIT_DDL)
        connection.execute(P13_SCAN_RUN_DDL)
        connection.execute(
            "INSERT INTO projects (id, name, path, enabled) VALUES (?, ?, ?, ?)",
            (1, "Legacy", project_path, 1))
        connection.execute(
            "INSERT INTO project_profiles (id, project_id, detected_stack, "
            "structure_summary, meta, created_at, updated_at) "
            "VALUES (1, 1, '[]', '{}', '{}', '2026-01-01', '2026-01-01')")
        connection.executemany(
            "INSERT INTO project_knowledge (id, project_id, knowledge_type, "
            "title, content, created_at, updated_at) VALUES (?, 1, ?, ?, ?, "
            "'2026-01-01', '2026-01-01')",
            knowledge_rows)
        connection.execute(
            "INSERT INTO project_git_snapshots (id, project_id, branch, "
            "commit_hash, status_summary, captured_at) "
            "VALUES (1, 1, 'main', 'abc', 'clean', '2026-01-01')")
        connection.execute(
            "INSERT INTO project_scan_runs (id, project_id, status, "
            "files_scanned, total_bytes, truncated, started_at) "
            "VALUES (1, 1, 'ok', 3, 100, 0, '2026-01-01')")
        connection.commit()
    finally:
        connection.close()


@pytest.fixture()
def engine(tmp_path):
    engine = db.create_engine_for(tmp_path / "p14a.db")
    try:
        yield engine
    finally:
        engine.dispose()


def _columns(engine, table):
    return {column["name"] for column in inspect(engine).get_columns(table)}


def _unique_columns(engine, table):
    with engine.connect() as connection:
        return {tuple(constraint["column_names"])
                for constraint in inspect(connection).get_unique_constraints(
                    table)}


def _insert_project(engine, **overrides):
    values = dict(name="App", path=str(overrides.pop("path", "/tmp/app")),
                  path_key=None, enabled=True, project_type="python")
    values.update(overrides)
    values["path_key"] = values["path_key"] or path_key_for(values["path"])
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO projects (name, path, path_key, enabled, project_type)"
            " VALUES (:name, :path, :path_key, :enabled, :project_type)"),
            values)


# ----------------------------------------------------------------------
# Fresh schema
# ----------------------------------------------------------------------
def test_fresh_database_creates_every_design_table(engine):
    db.init_db(engine)
    tables = set(inspect(engine).get_table_names())
    assert {"projects", "project_profiles", "project_knowledge",
            "project_git_snapshots", "project_scan_runs"} <= tables


def test_fresh_database_has_all_design_columns(engine):
    db.init_db(engine)
    assert {"project_type", "created_at", "updated_at", "last_scan_at",
            "path"} <= _columns(engine, "projects")
    assert {"project_id", "detected_stack", "structure_summary", "meta",
            "file_stats_json", "entry_points_json", "truncated",
            "scanned_at"} <= _columns(engine, "project_profiles")
    assert {"project_id", "knowledge_type", "title", "content"} <= _columns(
        engine, "project_knowledge")
    assert "commits_json" in _columns(engine, "project_git_snapshots")
    assert "adapter" in _columns(engine, "project_scan_runs")


def test_project_new_fields_default_and_round_trip(session):
    project = Project.make(name="App", path="/tmp/app", project_type="python")
    session.add(project)
    session.commit()
    loaded = session.get(Project, project.id)
    assert loaded.project_type == "python"
    assert loaded.enabled is True
    # The ORM default and the DB default agree on ``unknown``.
    other = Project.make(name="Other", path="/tmp/other")
    session.add(other)
    session.commit()
    assert other.project_type == "unknown"
    loaded.updated_at = utcnow()
    session.commit()
    assert session.get(Project, project.id).updated_at is not None


def test_project_rows_survive_orm_read_of_every_column(engine):
    db.init_db(engine)
    _insert_project(engine, project_type="unity")
    with engine.connect() as connection:
        row = connection.execute(text(
            "SELECT project_type, created_at, updated_at, last_scan_at "
            "FROM projects")).one()
    assert row[0] == "unity"


def test_path_key_unique_constraint_is_enforced(engine):
    db.init_db(engine)
    _insert_project(engine)
    with pytest.raises(IntegrityError):
        _insert_project(engine, name="Copy")
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT COUNT(*) FROM projects")).scalar_one() == 1


def test_knowledge_composite_unique_is_enforced(engine):
    db.init_db(engine)
    _insert_project(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO project_knowledge (project_id, knowledge_type, title)"
            " VALUES (1, 'note', 'Same')"))
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO project_knowledge (project_id, knowledge_type, "
                "title) VALUES (1, 'note', 'Same')"))


def test_knowledge_different_type_or_project_is_allowed(engine):
    db.init_db(engine)
    _insert_project(engine)
    _insert_project(engine, name="Second", path="/tmp/second")
    with engine.begin() as connection:
        for insert in (
                {"project_id": 1, "knowledge_type": "note", "title": "Same"},
                {"project_id": 1, "knowledge_type": "module", "title": "Same"},
                {"project_id": 2, "knowledge_type": "note", "title": "Same"}):
            connection.execute(text(
                "INSERT INTO project_knowledge (project_id, knowledge_type, "
                "title) VALUES (:project_id, :knowledge_type, :title)"), insert)
        count = connection.execute(
            text("SELECT COUNT(*) FROM project_knowledge")).scalar_one()
    assert count == 3


def test_knowledge_unique_constraint_has_design_name(engine):
    db.init_db(engine)
    with engine.connect() as connection:
        names = {constraint["name"] for constraint in
                 inspect(connection).get_unique_constraints("project_knowledge")}
    assert "uq_project_knowledge_title" in names
    assert ("project_id", "knowledge_type", "title") in _unique_columns(
        engine, "project_knowledge")


def test_git_snapshot_retention_constant_is_ten():
    assert MAX_SNAPSHOTS_PER_PROJECT == 10


def test_child_models_carry_design_columns():
    assert {"file_stats_json", "entry_points_json", "truncated",
            "scanned_at"} <= set(ProjectProfile.__table__.columns.keys())
    assert "commits_json" in ProjectGitSnapshot.__table__.columns
    assert "adapter" in ProjectScanRun.__table__.columns
    assert "project_id" in ProjectKnowledge.__table__.columns


# ----------------------------------------------------------------------
# Legacy migration
# ----------------------------------------------------------------------
def test_legacy_child_tables_get_design_columns(tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path))
    engine = db.create_engine_for(path)
    try:
        actions = db.migrate(engine)
        profile_columns = _columns(engine, "project_profiles")
        git_columns = _columns(engine, "project_git_snapshots")
        run_columns = _columns(engine, "project_scan_runs")
        with engine.connect() as connection:
            profile = connection.execute(text(
                "SELECT detected_stack, structure_summary, meta, "
                "file_stats_json, truncated FROM project_profiles")).one()
    finally:
        engine.dispose()
    assert {"file_stats_json", "entry_points_json", "truncated",
            "scanned_at"} <= profile_columns
    assert "commits_json" in git_columns
    assert "adapter" in run_columns
    assert {"project_profiles.file_stats_json",
            "project_profiles.scanned_at",
            "project_git_snapshots.commits_json",
            "project_scan_runs.adapter"} <= set(actions)
    # Existing values are untouched; new columns are NULL.
    assert profile[0] == "[]"
    assert profile[1] == "{}"
    assert profile[3] is None and profile[4] is None


def test_legacy_knowledge_gets_composite_unique(tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path),
                  knowledge_rows=[(1, "note", "Alpha", "a"),
                                  (2, "note", "Beta", "b")])
    engine = db.create_engine_for(path)
    try:
        actions = db.migrate(engine)
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT id, title, content FROM project_knowledge "
                "ORDER BY id")).fetchall()
        assert "project_knowledge.unique" in actions
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO project_knowledge (project_id, "
                    "knowledge_type, title) VALUES (1, 'note', 'Alpha')"))
    finally:
        engine.dispose()
    assert [tuple(row) for row in rows] == [(1, "Alpha", "a"),
                                            (2, "Beta", "b")]


def test_legacy_migration_is_idempotent_and_adds_nothing_twice(tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path))
    engine = db.create_engine_for(path)
    try:
        first = db.migrate(engine)
        assert first
        assert db.migrate(engine) == []
        assert db.migrate(engine) == []
        db.init_db(engine)
        with engine.connect() as connection:
            columns = inspect(connection).get_columns("project_profiles")
            count = connection.execute(
                text("SELECT COUNT(*) FROM project_knowledge")).scalar_one()
    finally:
        engine.dispose()
    names = [column["name"] for column in columns]
    assert names.count("file_stats_json") == 1
    assert count == 0


def test_legacy_migration_keeps_child_rows_and_foreign_keys(tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path),
                  knowledge_rows=[(1, "note", "Alpha", "a")])
    engine = db.create_engine_for(path)
    try:
        db.migrate(engine)
        with engine.begin() as connection:
            counts = [
                connection.execute(text(f"SELECT COUNT(*) FROM {table}")
                                   ).scalar_one()
                for table in ("projects", "project_profiles",
                              "project_knowledge", "project_git_snapshots",
                              "project_scan_runs")]
        with pytest.raises(Exception):
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO project_knowledge (project_id, "
                    "knowledge_type, title) VALUES (999, 'note', 'Orphan')"))
    finally:
        engine.dispose()
    assert counts == [1, 1, 1, 1, 1]


def test_knowledge_conflict_aborts_migration_and_changes_nothing(tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path),
                  knowledge_rows=[(1, "note", "Same", "first"),
                                  (2, "note", "Same", "second")])
    engine = db.create_engine_for(path)
    try:
        with pytest.raises(ProjectKnowledgeConflictError) as caught:
            db.migrate(engine)
        conflicts = caught.value.conflicts
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT id, content FROM project_knowledge "
                "ORDER BY id")).fetchall()
            columns = _columns(engine, "project_profiles")
            unique = _unique_columns(engine, "project_knowledge")
    finally:
        engine.dispose()
    assert conflicts == [{"project_id": 1, "knowledge_type": "note",
                          "title": "Same", "ids": [1, 2]}]
    # Nothing was deleted or rewritten, and no DDL was committed.
    assert [tuple(row) for row in rows] == [(1, "first"), (2, "second")]
    assert "file_stats_json" not in columns
    assert ("project_id", "knowledge_type", "title") not in unique


def test_knowledge_conflict_is_resolved_by_editing_rows_then_retrying(
        tmp_path):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path),
                  knowledge_rows=[(1, "note", "Same", "first"),
                                  (2, "note", "Same", "second")])
    engine = db.create_engine_for(path)
    try:
        with pytest.raises(ProjectKnowledgeConflictError):
            db.migrate(engine)
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE project_knowledge SET title='Same (2)' WHERE id=2"))
        actions = db.migrate(engine)
        assert "project_knowledge.unique" in actions
        assert db.migrate(engine) == []
    finally:
        engine.dispose()


def test_knowledge_rebuild_failure_rolls_back_every_step(tmp_path,
                                                         monkeypatch):
    path = tmp_path / "legacy.db"
    _p13_database(path, project_path=str(tmp_path),
                  knowledge_rows=[(1, "note", "Alpha", "a")])
    engine = db.create_engine_for(path)

    def _boom(connection, **_kwargs):
        raise RuntimeError("rebuild exploded")

    monkeypatch.setattr(db, "_rebuild_knowledge", _boom)
    try:
        with pytest.raises(RuntimeError, match="rebuild exploded"):
            db.migrate(engine)
        with engine.connect() as connection:
            columns = _columns(engine, "project_profiles")
            count = connection.execute(
                text("SELECT COUNT(*) FROM project_knowledge")).scalar_one()
    finally:
        engine.dispose()
    assert "file_stats_json" not in columns
    assert count == 1
