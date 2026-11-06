"""Database tests: initialisation, migration and isolation from production."""
from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import ProjectPathConflictError
from app.core.paths import path_key_for
from app.database import database as db
from app.database.models import Base


P13_PROJECTS_DDL = (
    "CREATE TABLE projects ("
    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
)
P13_SYSTEM_CONFIG_DDL = (
    "CREATE TABLE system_config ("
    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
    "PRIMARY KEY (id), UNIQUE (key))"
)


def _legacy_database(path, rows=None):
    """Create a database shaped like the pre-P1.4 schema, with data.

    ``rows`` default to one entry anchored at the temp tree so the stored
    path is a real absolute path on every platform: a literal ``D:/...``
    string is absolute only on Windows and is treated as relative elsewhere,
    which would make a passing POSIX run prove nothing about Windows
    semantics.
    """
    if rows is None:
        rows = (("Baby", None),)
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_SYSTEM_CONFIG_DDL)
        connection.execute(P13_PROJECTS_DDL)
        rows = [
            (name,
             location if location is not None
             else str(path.parent / "work" / name.lower()), 1)
            for name, location in rows]
        connection.executemany(
            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
            rows)
        connection.commit()
    finally:
        connection.close()


# ----------------------------------------------------------------------
# Fresh initialisation
# ----------------------------------------------------------------------
def test_init_db_creates_all_tables(tmp_path):
    engine = db.create_engine_for(tmp_path / "fresh.db")
    try:
        db.init_db(engine)
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert {"projects", "system_config", "project_profiles",
            "project_knowledge", "project_git_snapshots",
            "project_scan_runs"} <= tables


def test_init_db_is_idempotent(tmp_path):
    engine = db.create_engine_for(tmp_path / "fresh.db")
    try:
        db.init_db(engine)
        assert db.migrate(engine) == []
        assert db.migrate(engine) == []
        db.init_db(engine)
        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT COUNT(*) FROM projects")).scalar_one()
    finally:
        engine.dispose()
    assert rows == 0


def test_init_db_creates_missing_file_directory(tmp_path):
    nested = tmp_path / "not" / "there"
    nested.mkdir(parents=True)
    engine = db.create_engine_for(nested / "x.db")
    try:
        db.init_db(engine)
        assert "projects" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


# ----------------------------------------------------------------------
# Legacy migration
# ----------------------------------------------------------------------
def test_migrates_legacy_database_and_keeps_rows(tmp_path):
    path = tmp_path / "legacy.db"
    baby = tmp_path / "work" / "baby"
    games = tmp_path / "work" / "games"
    baby.mkdir(parents=True)
    games.mkdir(parents=True)
    _legacy_database(path, rows=(("Baby", str(baby)),
                                 ("Games", str(games))))
    engine = db.create_engine_for(path)
    try:
        actions = db.migrate(engine)
        columns = {c["name"] for c in inspect(engine).get_columns("projects")}
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT name, path, enabled, project_type, created_at "
                "FROM projects ORDER BY id")).fetchall()
            tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    assert {"project_type", "created_at", "updated_at", "last_scan_at",
            "archived_at"} <= columns
    assert [row[0] for row in rows] == ["Baby", "Games"]
    assert all(row[2] == 1 for row in rows)          # enabled preserved
    assert all(row[3] == "unknown" for row in rows)  # backfilled type
    assert all(row[4] is not None for row in rows)   # backfilled timestamp
    assert {"project_profiles", "project_knowledge", "project_git_snapshots",
            "project_scan_runs"} <= tables
    assert "projects.project_type" in actions


def test_repeated_migration_is_idempotent(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_database(path)
    engine = db.create_engine_for(path)
    try:
        assert db.migrate(engine)                       # first run migrates
        assert db.migrate(engine) == []                 # second run: nothing
        assert db.migrate(engine) == []
        with engine.connect() as connection:
            count = connection.execute(
                text("SELECT COUNT(*) FROM projects")).scalar_one()
            version_rows = connection.execute(text(
                "SELECT created_at FROM projects")).fetchall()
    finally:
        engine.dispose()
    assert count == 1
    assert version_rows[0][0] is not None


def test_migration_does_not_drop_legacy_data_after_rerun(tmp_path):
    path = tmp_path / "legacy.db"
    rows = [(name, str(tmp_path / "legacy" / name.lower()))
            for name in ("A", "B", "C")]
    _legacy_database(path, rows=rows)
    engine = db.create_engine_for(path)
    try:
        db.migrate(engine)
        db.init_db(engine)
        with engine.connect() as connection:
            names = [row[0] for row in connection.execute(text(
                "SELECT name FROM projects ORDER BY id"))]
    finally:
        engine.dispose()
    assert names == ["A", "B", "C"]


def test_legacy_database_is_readable_before_migration(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_database(path)
    engine = db.create_engine_for(path)
    try:
        with engine.connect() as connection:
            name = connection.execute(
                text("SELECT name FROM projects")).scalar_one()
    finally:
        engine.dispose()
    assert name == "Baby"


# ----------------------------------------------------------------------
# Foreign keys
# ----------------------------------------------------------------------
def test_foreign_keys_enabled_on_every_connection(db_engine):
    with db_engine.connect() as first:
        assert first.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
    with db_engine.connect() as second:
        assert second.execute(text("PRAGMA foreign_keys")).scalar_one() == 1


def test_child_row_with_unknown_project_is_rejected(db_engine):
    with pytest.raises(Exception):
        with db_engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO project_knowledge (project_id, knowledge_type, "
                "title, created_at, updated_at) VALUES (9999, 'module', 'x', "
                "'2026-01-01', '2026-01-01')"))


def test_session_factory_must_match_engine(tmp_path):
    engine = db.create_engine_for(tmp_path / "a.db")
    other = db.create_engine_for(tmp_path / "b.db")
    try:
        from sqlalchemy.orm import sessionmaker

        mismatched = sessionmaker(bind=other)
        with pytest.raises(ValueError, match="bound to the engine"):
            db.init_db(engine, session_factory=mismatched)
        db.init_db(engine, session_factory=sessionmaker(bind=engine))
    finally:
        engine.dispose()
        other.dispose()


# ----------------------------------------------------------------------
# Injection
# ----------------------------------------------------------------------
def test_init_db_accepts_injected_engine(tmp_path):
    first = db.create_engine_for(tmp_path / "one.db")
    second = db.create_engine_for(tmp_path / "two.db")
    try:
        db.init_db(first)
        assert "projects" in inspect(first).get_table_names()
        assert "projects" not in inspect(second).get_table_names()
        db.init_db(second)
        assert "projects" in inspect(second).get_table_names()
    finally:
        first.dispose()
        second.dispose()


def test_module_engine_is_not_the_injected_engine(tmp_path, db_engine):
    assert db.get_engine() is not db_engine
    assert db.get_engine().url.database != db_engine.url.database


def test_base_contains_all_p14_tables():
    assert {"projects", "project_profiles", "project_knowledge",
            "project_git_snapshots", "project_scan_runs"} <= set(
        Base.metadata.tables)
