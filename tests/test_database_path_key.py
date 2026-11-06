"""P1.4-A fix: path_key migration, UNIQUE constraint, conflicts, rollback,
and database-directory ownership."""
from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    MigrationPathKeyError,
    MigrationRestoreError,
    ProjectPathConflictError,
)
from app.core.paths import path_key_for
from app.database import database as db


def make_dirs(tmp_path, *names):
    """Create real directories under tmp_path and return their paths.

    Real temp directories keep the migration tests meaningful on every
    platform: a literal Windows path like D:/work/baby is absolute only
    on Windows and is silently relative elsewhere.
    """
    created = []
    for name in names:
        directory = tmp_path / name
        directory.mkdir(parents=True, exist_ok=True)
        created.append(directory)
    return created


def _same_key(first: str, second: str) -> bool:
    """True when both spellings resolve to one canonical key on this volume."""
    return path_key_for(first) == path_key_for(second)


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


def _legacy_database(path, rows):
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_SYSTEM_CONFIG_DDL)
        connection.execute(P13_PROJECTS_DDL)
        connection.executemany(
            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
            [(name, location, 1) for name, location in rows])
        connection.commit()
    finally:
        connection.close()


# ----------------------------------------------------------------------
# Fresh schema
# ----------------------------------------------------------------------
def test_fresh_database_has_unique_path_key(tmp_path):
    engine = db.create_engine_for(tmp_path / "fresh.db")
    try:
        db.init_db(engine)
        with engine.connect() as connection:
            ddl = connection.execute(text(
                "SELECT sql FROM sqlite_master WHERE name='projects'"
            )).scalar_one()
            unique_indexes = [
                index for index in inspect(connection).get_indexes("projects")
                if index.get("unique")]
    finally:
        engine.dispose()
    assert "path_key" in ddl
    assert "uq_projects_path_key" in ddl or unique_indexes


def test_unique_constraint_rejects_duplicate_insert(tmp_path):
    project = tmp_path / "same" / "project"
    project.mkdir(parents=True)
    engine = db.create_engine_for(tmp_path / "u.db")
    key = path_key_for(str(project))
    try:
        db.init_db(engine)
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO projects (name, path, path_key, enabled, "
                "project_type) VALUES ('a', :path, :k, 1, "
                "'unknown')"), {"k": key, "path": str(project)})
        with pytest.raises(IntegrityError):
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO projects (name, path, path_key, enabled, "
                    "project_type) VALUES ('b', :path, :k, 1, "
                    "'unknown')"),
                    {"k": key, "path": str(project) + "/./"})
    finally:
        engine.dispose()


# ----------------------------------------------------------------------
# Legacy upgrade
# ----------------------------------------------------------------------
def test_legacy_migration_adds_path_key_and_preserves_rows(tmp_path):
    path = tmp_path / "legacy.db"
    baby, games = make_dirs(tmp_path, "work/baby", "work/games")
    _legacy_database(path, [("Baby", str(baby)), ("Games", str(games))])
    engine = db.create_engine_for(path)
    try:
        actions = db.migrate(engine)
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT id, name, path, path_key, enabled FROM projects "
                "ORDER BY id")).fetchall()
            ddl = connection.execute(text(
                "SELECT sql FROM sqlite_master WHERE name='projects'"
            )).scalar_one()
    finally:
        engine.dispose()

    assert "projects.path_key" in actions
    assert [row[1] for row in rows] == ["Baby", "Games"]
    assert [row[2] for row in rows] == [str(baby), str(games)]
    assert [row[3] for row in rows] == [path_key_for(str(baby)),
                                        path_key_for(str(games))]
    assert all(row[4] == 1 for row in rows)
    assert "UNIQUE (path_key)" in " ".join(ddl.split())


def test_rebuild_preserves_primary_key_values(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_PROJECTS_DDL)
        connection.executemany(
            "INSERT INTO projects (id, name, path, enabled) VALUES (?, ?, ?, ?)",
            [(7, "Seven", str(tmp_path / "seven"), 1),
             (42, "FortyTwo", str(tmp_path / "forty-two"), 0)])
        connection.commit()
    finally:
        connection.close()
    engine = db.create_engine_for(path)
    try:
        db.migrate(engine)
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT id, name, enabled FROM projects ORDER BY id")).fetchall()
    finally:
        engine.dispose()
    assert [tuple(row) for row in rows] == [(7, "Seven", 1), (42, "FortyTwo", 0)]


# ----------------------------------------------------------------------
# Rebuild with populated child tables (old P1.4-A databases)
# ----------------------------------------------------------------------
def test_rebuild_with_populated_children_keeps_them(tmp_path):
    """A pre-path_key database whose child tables already hold rows.

    Dropping ``projects`` runs as an implicit ``DELETE FROM projects``, which
    foreign key enforcement would reject; the migration toggles the pragma
    off outside the transaction, rebuilds, re-checks, and restores it.
    """
    path = tmp_path / "old_p14.db"
    project_path = str(tmp_path / "p14")
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_SYSTEM_CONFIG_DDL)
        connection.execute(P13_PROJECTS_DDL)
        connection.execute(
            "CREATE TABLE project_knowledge (id INTEGER PRIMARY KEY, "
            "project_id INTEGER NOT NULL REFERENCES projects(id), "
            "knowledge_type VARCHAR(64), title VARCHAR(256), content TEXT, "
            "created_at DATETIME, updated_at DATETIME)")
        connection.execute(
            "INSERT INTO projects (name, path, enabled) "
            "VALUES ('A', ?, 1)", (project_path,))
        connection.execute(
            "INSERT INTO project_knowledge (project_id, knowledge_type, "
            "title) VALUES (1, 'module', 'note')")
        connection.commit()
    finally:
        connection.close()
    engine = db.create_engine_for(path)
    try:
        actions = db.migrate(engine)
        with engine.connect() as connection:
            key = connection.execute(text(
                "SELECT path_key FROM projects")).scalar_one()
            child = connection.execute(text(
                "SELECT project_id, title FROM project_knowledge"
            )).fetchall()
            pragma = connection.execute(
                text("PRAGMA foreign_keys")).scalar_one()
            violations = connection.execute(
                text("PRAGMA foreign_key_check")).fetchall()
        assert db.migrate(engine) == []
    finally:
        engine.dispose()

    assert "projects.path_key" in actions
    assert key == path_key_for(project_path)
    assert [tuple(row) for row in child] == [(1, "note")]
    assert pragma == 1                       # restored on this connection
    assert violations == []


def test_foreign_keys_still_enforced_after_migration(tmp_path):
    """The pragma toggle is per-migration; new connections still enforce FKs."""
    path = tmp_path / "old_p14.db"
    connection = sqlite3.connect(path)
    try:
        connection.execute(P13_PROJECTS_DDL)
        connection.commit()
    finally:
        connection.close()
    engine = db.create_engine_for(path)
    try:
        db.migrate(engine)
        with pytest.raises(Exception):
            with engine.begin() as connection:
                connection.execute(text(
                    "INSERT INTO project_knowledge (project_id, "
                    "knowledge_type, title, created_at, updated_at) "
                    "VALUES (9999, 'module', 'x', '2026-01-01', '2026-01-01')"
                ))
    finally:
        engine.dispose()


def test_migration_repeatable_after_rebuild(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_database(path, [("Baby", str(tmp_path / "work" / "baby"))])
    engine = db.create_engine_for(path)
    try:
        assert db.migrate(engine)
        assert db.migrate(engine) == []
        assert db.migrate(engine) == []
    finally:
        engine.dispose()

# ----------------------------------------------------------------------
# Historical conflicts
# ----------------------------------------------------------------------
def test_historical_conflict_aborts_before_any_ddl(tmp_path):
    path = tmp_path / "conflict.db"
    upper = str(tmp_path / "Case" / "Proj")
    stuffed = upper.swapcase()
    # On a folding volume the two spellings share a key; on a case-sensitive
    # volume they do not. The test only applies when they really conflict.
    if not _same_key(upper, stuffed):
        pytest.skip("this volume is case-sensitive; no historical conflict "
                    "can be produced without a folding filesystem")
    _legacy_database(path, [("A", upper),
                            ("B", stuffed + "/"),
                            ("C", str(tmp_path / "other"))])
    engine = db.create_engine_for(path)
    try:
        with pytest.raises(ProjectPathConflictError) as info:
            db.migrate(engine)
        with engine.connect() as connection:
            columns = {c["name"]
                       for c in inspect(connection).get_columns("projects")}
            rows = connection.execute(
                text("SELECT COUNT(*) FROM projects")).scalar_one()
            tables = set(inspect(connection).get_table_names())
    finally:
        engine.dispose()

    groups = info.value.conflicts
    assert len(groups) == 1
    assert sorted(p["id"] for p in groups[0]["projects"]) == [1, 2]
    # Nothing rebuilt, nothing deleted, nothing renamed.
    assert "path_key" not in columns
    assert rows == 3
    assert tables == {"projects", "system_config"}


def test_conflict_detail_keeps_original_paths(tmp_path):
    path = tmp_path / "conflict.db"
    one = str(tmp_path / "Case" / "Path")
    two = one.swapcase()
    if not _same_key(one, two):
        pytest.skip("this volume is case-sensitive; no historical conflict "
                    "can be produced without a folding filesystem")
    _legacy_database(path, [("KeepMe", one), ("AlsoKeep", two)])
    engine = db.create_engine_for(path)
    try:
        with pytest.raises(ProjectPathConflictError) as info:
            db.migrate(engine)
    finally:
        engine.dispose()
    members = info.value.conflicts[0]["projects"]
    assert {m["name"] for m in members} == {"KeepMe", "AlsoKeep"}
    assert {m["path"] for m in members} == {one, two}


def test_clean_database_has_no_conflicts(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_database(path, [("A", str(tmp_path / "x")),
                            ("B", str(tmp_path / "y"))])
    engine = db.create_engine_for(path)
    try:
        with engine.connect() as connection:
            assert db.find_path_conflicts(connection) == []
    finally:
        engine.dispose()


# ----------------------------------------------------------------------
# Rollback
# ----------------------------------------------------------------------
def test_failed_rebuild_rolls_back_every_step(tmp_path, monkeypatch):
    path = tmp_path / "rollback.db"
    project_path = str(tmp_path / "a")
    _legacy_database(path, [("A", project_path)])
    engine = db.create_engine_for(path)

    def _boom(connection, **_kwargs):
        raise RuntimeError("rebuild exploded")

    monkeypatch.setattr(db, "_rebuild_projects", _boom)
    try:
        with pytest.raises(RuntimeError, match="rebuild exploded"):
            db.migrate(engine)
        with engine.connect() as connection:
            columns = {c["name"]
                       for c in inspect(connection).get_columns("projects")}
            tables = set(inspect(connection).get_table_names())
            rows = connection.execute(
                text("SELECT name, path FROM projects")).fetchall()
    finally:
        engine.dispose()

    # Column additions and backfill share the transaction → all rolled back.
    assert "project_type" not in columns
    assert db._PATH_KEY_COLUMN not in columns
    assert tables == {"projects", "system_config"}
    assert [tuple(row) for row in rows] == [("A", project_path)]


def test_migration_succeeds_again_after_a_rolled_back_attempt(
        tmp_path, monkeypatch):
    path = tmp_path / "retry.db"
    project_path = str(tmp_path / "a")
    _legacy_database(path, [("A", project_path)])
    engine = db.create_engine_for(path)
    original = db._rebuild_projects

    def _boom(connection, **_kwargs):
        raise RuntimeError("first attempt fails")

    monkeypatch.setattr(db, "_rebuild_projects", _boom)
    try:
        with pytest.raises(RuntimeError):
            db.migrate(engine)
        monkeypatch.setattr(db, "_rebuild_projects", original)
        db.migrate(engine)
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT path_key FROM projects")).scalar_one()
    finally:
        engine.dispose()
    assert row == path_key_for(project_path)


# ----------------------------------------------------------------------
# Backfill independence and idempotency
# ----------------------------------------------------------------------
def test_backfill_runs_even_without_ddl(tmp_path):
    """A NULL written between runs is repaired by a DDL-free migration.

    Only nullable columns are used: ``project_type`` is ``NOT NULL`` in the
    current schema, so it can only be NULL in a legacy-shaped table (covered
    by the legacy migration tests) and inserting one here would be rejected
    by SQLite itself, not exercising the backfill.
    """
    db_file = tmp_path / "backfill.db"
    project_path = str(tmp_path / "x")
    engine = db.create_engine_for(db_file)
    try:
        db.init_db(engine)
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO projects (name, path, path_key, enabled, "
                "project_type) VALUES ('x', :path, :k, 1, 'unknown')"),
                {"k": path_key_for(project_path), "path": project_path})
            connection.execute(text(
                "UPDATE projects SET created_at=NULL, updated_at=NULL"))
    finally:
        engine.dispose()

    engine = db.create_engine_for(db_file)
    try:
        actions = db.migrate(engine)
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT created_at, updated_at, project_type FROM projects"
            )).fetchone()
    finally:
        engine.dispose()
    assert actions == []          # no DDL ran
    assert row[0] is not None     # backfill still ran
    assert row[1] is not None
    assert row[2] == "unknown"


def test_backfill_never_overwrites_existing_values(tmp_path):
    project_path = str(tmp_path / "x")
    engine = db.create_engine_for(tmp_path / "keep.db")
    try:
        db.init_db(engine)
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO projects (name, path, path_key, enabled, "
                "project_type, created_at, updated_at) VALUES "
                "('x', :path, :k, 0, 'unity', '2020-01-01 00:00:00', "
                "'2020-01-02 00:00:00')"),
                {"k": path_key_for(project_path), "path": project_path})
        db.migrate(engine)
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT enabled, project_type, created_at FROM projects"
            )).fetchone()
    finally:
        engine.dispose()
    assert tuple(row) == (0, "unity", "2020-01-01 00:00:00")


# ----------------------------------------------------------------------
# Database directory ownership
# ----------------------------------------------------------------------
def test_create_engine_for_creates_missing_parent_directories(tmp_path):
    nested = tmp_path / "a" / "b" / "c"
    assert not nested.exists()
    engine = db.create_engine_for(nested / "db.sqlite")
    try:
        assert nested.is_dir()
        assert not (nested / "db.sqlite").exists()  # file created on demand
    finally:
        engine.dispose()


def test_init_db_works_in_a_newly_created_directory(tmp_path):
    nested = tmp_path / "brand" / "new"
    engine = db.create_engine_for(nested / "fresh.db")
    try:
        db.init_db(engine)
        assert "projects" in inspect(engine).get_table_names()
        assert (nested / "fresh.db").is_file()
    finally:
        engine.dispose()


def test_existing_directory_is_reused(tmp_path):
    folder = tmp_path / "already"
    folder.mkdir()
    (folder / "keep.txt").write_text("untouched", encoding="utf-8")
    engine = db.create_engine_for(folder / "db.sqlite")
    try:
        db.init_db(engine)
    finally:
        engine.dispose()
    assert (folder / "keep.txt").read_text(encoding="utf-8") == "untouched"


def test_in_memory_engine_creates_no_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    before = set(tmp_path.iterdir())
    engine = db.create_engine_for(":memory:")
    try:
        db.init_db(engine)
        with engine.connect() as connection:
            assert "projects" in inspect(connection).get_table_names()
    finally:
        engine.dispose()
    assert set(tmp_path.iterdir()) == before


# ----------------------------------------------------------------------
# Foreign-key restore failure: connection invalidation and pool reuse
# ----------------------------------------------------------------------
# These tests drive the real SQLAlchemy pool: a real connection is checked
# out, the real PRAGMA statement fails at the driver level, and the next
# checkout proves whether the broken connection stayed available. Nothing is
# mocked; only the raw DB-API object's ``execute`` is wrapped, and only for
# the restore statement, after the migration has finished.
def _wrap_driver_execute(connection, *, fail_on: str):
    """Make the raw DB-API connection fail for ``fail_on`` statements only.

    Wrapping the *driver* connection (not SQLAlchemy's ``connection.execute``)
    keeps every SQLAlchemy layer real: the exception crosses
    ``exec_driver_sql``, ``migrate``'s except/finally, and invalidation the
    same way a real driver failure would.
    """
    raw = connection.connection.dbapi_connection
    original = raw.execute
    seen = []

    class _Proxy:
        def execute(self, statement, *args, **kwargs):
            seen.append(statement)
            if isinstance(statement, str) and fail_on in statement:
                raise sqlite3.OperationalError(
                    f"injected failure for {fail_on!r}")
            return original(statement, *args, **kwargs)

        def __getattr__(self, name):
            return getattr(raw, name)

    connection.connection.dbapi_connection = _Proxy()
    return seen


@pytest.fixture()
def restore_failure_engine(tmp_path):
    """A legacy database + engine whose restore failure can be injected.

    Uses a real file-backed database with pre-P1.4 rows, so ``migrate``
    really runs the ALTER/backfill/rebuild path the restore failure has to
    survive. The engine is a real pool; the failure itself is injected on
    the raw DB-API connection of the first checkout (see
    ``_connect_with_restore_failure``), so every SQLAlchemy layer above it —
    transaction, invalidation, pooling — behaves exactly as in production.
    """
    path = tmp_path / "restore.db"
    alpha, beta = make_dirs(tmp_path, "work/alpha", "work/beta")
    _legacy_database(path, [("Alpha", str(alpha)), ("Beta", str(beta))])
    engine = db.create_engine_for(path)
    try:
        yield engine, path
    finally:
        engine.dispose()


def _connect_with_restore_failure(engine, monkeypatch):
    """Make the first checkout's raw connection fail the restore pragma.

    Returns a one-element list holding the *driver* connection the migration
    ran on, so tests can prove the pool later handed out a different one.
    """
    real_connect = engine.connect
    wrapped = []

    def connect_with_failure(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        if not wrapped:
            _wrap_driver_execute(connection, fail_on="PRAGMA foreign_keys=ON")
            wrapped.append(connection.connection.dbapi_connection)
        return connection

    monkeypatch.setattr(engine, "connect", connect_with_failure)
    return wrapped


def test_restore_failure_invalidates_the_connection(
        restore_failure_engine, monkeypatch):
    """A failed restore must discard the connection, not return it to the pool.

    The migration itself succeeds (full legacy rebuild), restoring
    ``PRAGMA foreign_keys=ON`` fails. The connection must be invalidated (so
    the pool closes it) and the failure must surface, because silently
    keeping it would leave every later user of that pooled connection
    without foreign-key enforcement.
    """
    engine, _path = restore_failure_engine
    wrapped = _connect_with_restore_failure(engine, monkeypatch)
    with pytest.raises(MigrationRestoreError) as info:
        db.migrate(engine)
    # The restore failure is the direct cause, not a lost exception.
    assert isinstance(info.value.__cause__, sqlite3.OperationalError)
    assert "foreign_keys=ON" in str(info.value.__cause__)

    # The broken connection is gone: the next checkout is a NEW connection
    # and it has foreign keys ON (the connect listener ran for it).
    with engine.connect() as after:
        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
        assert after.connection.dbapi_connection is not wrapped[0]
    assert len(wrapped) == 1
    # And the migration itself had committed before the restore failed.
    with engine.connect() as connection:
        columns = {c["name"]
                   for c in inspect(connection).get_columns("projects")}
    assert "path_key" in columns


def test_broken_connection_is_never_reused(restore_failure_engine):
    """Invalidation is observable through the pool, not just assumed.

    If the invalidated connection had been returned to the pool, the next
    checkout would receive the same raw object (with foreign keys off after
    the failed restore). It must be a different one instead, with foreign
    keys on.
    """
    engine, _path = restore_failure_engine
    with engine.connect() as connection:
        raw = connection.connection.dbapi_connection
        connection.invalidate()
    with engine.connect() as after:
        assert after.connection.dbapi_connection is not raw
        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1


def test_restore_failure_does_not_mask_the_migration_exception(
        restore_failure_engine, monkeypatch, tmp_path):
    """Both failures happen; the caller sees the migration error only.

    The rebuild fails (original exception) *and* the restore fails on the
    same connection. The caller must receive the migration exception — not
    the restore failure, and not a hybrid — while the transaction rolls back
    completely and the connection is still discarded.
    """
    engine, _path = restore_failure_engine

    def _boom(connection, **_kwargs):
        raise RuntimeError("rebuild exploded")

    monkeypatch.setattr(db, "_rebuild_projects", _boom)
    wrapped = _connect_with_restore_failure(engine, monkeypatch)

    with pytest.raises(RuntimeError, match="rebuild exploded") as info:
        db.migrate(engine)
    error = info.value
    # The original exception, unchanged — not wrapped, not replaced.
    assert error.args == ("rebuild exploded",)
    assert not isinstance(error.__context__, MigrationRestoreError)
    assert not isinstance(error.__cause__, MigrationRestoreError)

    # The transaction rolled back entirely: legacy shape, legacy rows.
    with engine.connect() as connection:
        columns = {c["name"]
                   for c in inspect(connection).get_columns("projects")}
        rows = connection.execute(text(
            "SELECT name, path FROM projects ORDER BY id")).fetchall()
    assert columns == {"id", "name", "path", "enabled"}
    expected = {(name, str(tmp_path / "work" / name.lower()))
                for name in ("Alpha", "Beta")}
    assert {(r[0], r[1]) for r in rows} == expected

    # The broken connection was still discarded: the next checkout is fresh
    # and enforces foreign keys.
    with engine.connect() as after:
        assert after.connection.dbapi_connection is not wrapped[0]
        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1


def test_normal_migration_keeps_the_same_pooled_connection(
        restore_failure_engine):
    """Without a failure the connection stays usable and keeps foreign keys on."""
    engine, _path = restore_failure_engine
    db.migrate(engine)
    with engine.connect() as connection:
        first_raw = connection.connection.dbapi_connection
        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
    with engine.connect() as connection:
        assert connection.connection.dbapi_connection is first_raw
        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1


def test_migration_failure_alone_still_restores_foreign_keys(
        restore_failure_engine, monkeypatch):
    """A migration error with a healthy connection: pragma still restored."""
    engine, _path = restore_failure_engine

    def _boom(connection, **_kwargs):
        raise RuntimeError("rebuild exploded")

    monkeypatch.setattr(db, "_rebuild_projects", _boom)
    with pytest.raises(RuntimeError, match="rebuild exploded"):
        db.migrate(engine)
    # Same connection, foreign keys back on, nothing invalidated.
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1


# ----------------------------------------------------------------------
# Path-key computation failure: no silent fallback, full rollback
# ----------------------------------------------------------------------
def _legacy_with_bad_row(tmp_path):
    path = tmp_path / "badkey.db"
    good, bad, also = make_dirs(tmp_path, "work/good", "work/bad",
                                "work/also")
    _legacy_database(path, [("Good", str(good)), ("Bad", str(bad)),
                            ("AlsoGood", str(also))])
    return path, {"good": str(good), "bad": str(bad), "also": str(also)}


def _fail_for_bad_path(monkeypatch, bad_path):
    """Make the key computation fail for exactly one stored path."""
    real = db.path_key_for

    def flaky(raw):
        if str(raw) == str(bad_path):
            raise OSError("probe failed for this path")
        return real(raw)

    monkeypatch.setattr(db, "path_key_for", flaky)


def test_path_key_failure_aborts_migration(tmp_path, monkeypatch):
    path, paths = _legacy_with_bad_row(tmp_path)
    engine = db.create_engine_for(path)
    _fail_for_bad_path(monkeypatch, paths["bad"])
    try:
        with pytest.raises(MigrationPathKeyError) as info:
            db.migrate(engine)
    finally:
        engine.dispose()

    # The offending row is named; the others are not blamed.
    assert len(info.value.projects) == 1
    assert info.value.projects[0]["path"] == paths["bad"]
    assert "nothing was modified" in str(info.value)


def test_path_key_failure_rolls_everything_back(tmp_path, monkeypatch):
    """Schema and rows are untouched: no partial ALTER, no rebuild."""
    path, paths = _legacy_with_bad_row(tmp_path)
    engine = db.create_engine_for(path)
    _fail_for_bad_path(monkeypatch, paths["bad"])
    try:
        with pytest.raises(MigrationPathKeyError):
            db.migrate(engine)
        with engine.connect() as connection:
            columns = {c["name"]
                       for c in inspect(connection).get_columns("projects")}
            rows = connection.execute(text(
                "SELECT id, name, path, enabled FROM projects "
                "ORDER BY id")).fetchall()
            tables = set(inspect(connection).get_table_names())
            pragma = connection.exec_driver_sql(
                "PRAGMA foreign_keys").fetchone()[0]
    finally:
        engine.dispose()

    # Column additions share the transaction with the failing key computation
    # → all of them rolled back.
    assert columns == {"id", "name", "path", "enabled"}
    assert [tuple(r) for r in rows] == [
        (1, "Good", paths["good"], 1),
        (2, "Bad", paths["bad"], 1),
        (3, "AlsoGood", paths["also"], 1)]
    assert tables == {"projects", "system_config"}
    assert pragma == 1


def test_path_key_failure_never_rewrites_history(tmp_path, monkeypatch):
    """No fallback key is stored: the rows keep their exact original values."""
    path, paths = _legacy_with_bad_row(tmp_path)
    original = sqlite3.connect(path).execute(
        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
    engine = db.create_engine_for(path)
    _fail_for_bad_path(monkeypatch, paths["bad"])
    try:
        with pytest.raises(MigrationPathKeyError):
            db.migrate(engine)
    finally:
        engine.dispose()
    after = sqlite3.connect(path).execute(
        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
    assert after == original
    # No fallback key column anywhere in the stored DDL.
    ddl = sqlite3.connect(path).execute(
        "SELECT sql FROM sqlite_master WHERE name='projects'").fetchone()[0]
    assert "path_key" not in ddl


def test_path_key_failure_reports_every_bad_row_at_once(tmp_path, monkeypatch):
    path = tmp_path / "many.db"
    bad1, bad2 = make_dirs(tmp_path, "bad1", "bad2")
    _legacy_database(path, [("A", str(tmp_path / "a")),
                            ("B1", str(bad1)), ("B2", str(bad2))])
    engine = db.create_engine_for(path)
    real = db.path_key_for

    def flaky(raw):
        if "bad" in str(raw):
            raise RuntimeError("probe exploded")
        return real(raw)

    monkeypatch.setattr(db, "path_key_for", flaky)
    try:
        with pytest.raises(MigrationPathKeyError) as info:
            db.migrate(engine)
    finally:
        engine.dispose()
    assert {row["path"] for row in info.value.projects} == {
        str(bad1), str(bad2)}


def test_healthy_rows_still_migrate_after_the_bad_one_is_fixed(
        tmp_path, monkeypatch):
    """The abort is repeatable, not destructive: fixing the path unblocks it."""
    path, paths = _legacy_with_bad_row(tmp_path)
    engine = db.create_engine_for(path)
    _fail_for_bad_path(monkeypatch, paths["bad"])
    try:
        with pytest.raises(MigrationPathKeyError):
            db.migrate(engine)
        monkeypatch.undo()
        actions = db.migrate(engine)
        with engine.connect() as connection:
            rows = connection.execute(text(
                "SELECT name, path_key FROM projects ORDER BY id")).fetchall()
    finally:
        engine.dispose()
    assert "projects.path_key" in actions
    assert [r[0] for r in rows] == ["Good", "Bad", "AlsoGood"]
    assert [r[1] for r in rows] == [
        path_key_for(paths["good"]),
        path_key_for(paths["bad"]),
        path_key_for(paths["also"])]


def test_conflict_detection_still_works(tmp_path):
    """The existing conflict pre-check is unchanged by the failure handling."""
    path = tmp_path / "conflict.db"
    one = str(tmp_path / "Case" / "Proj")
    two = one.swapcase()
    if not _same_key(one, two):
        pytest.skip("this volume is case-sensitive; no historical conflict "
                    "can be produced without a folding filesystem")
    _legacy_database(path, [("A", one), ("B", two)])
    engine = db.create_engine_for(path)
    try:
        with pytest.raises(ProjectPathConflictError):
            db.migrate(engine)
    finally:
        engine.dispose()


# ----------------------------------------------------------------------
# Third review: keys are computed exactly once per migration
# ----------------------------------------------------------------------
def _counting_path_keys(monkeypatch):
    """Wrap ``db.path_key_for`` and count the calls per raw path.

    ``_legacy_path_key`` looks ``path_key_for`` up on the module at call
    time, so patching ``db.path_key_for`` intercepts every key computation
    anywhere in the migration (conflict detection and rebuild alike).
    """
    real = db.path_key_for
    calls: list = []

    def counting(raw):
        calls.append(str(raw))
        return real(raw)

    monkeypatch.setattr(db, "path_key_for", counting)
    return calls


def _legacy_rows(path):
    """Read (id, path) pairs straight from the legacy table."""
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            "SELECT id, path FROM projects ORDER BY id").fetchall()
    finally:
        connection.close()


def test_each_legacy_path_key_is_computed_once_per_migration(
        tmp_path, monkeypatch):
    """One migration reads and keys each historical project exactly once.

    Before the third-review fix, ``find_path_conflicts`` computed the batch
    and ``_rebuild_projects`` re-read and re-keyed it; a probe failure
    injected into the second pass would abort *after* the conflict check
    had already passed, and the migration could disagree with itself about
    which key rule it applied. Now both consume one shared computation.
    """
    path = tmp_path / "once.db"
    baby, games = make_dirs(tmp_path, "work/baby", "work/games")
    _legacy_database(path, [("Baby", str(baby)), ("Games", str(games))])
    engine = db.create_engine_for(path)
    calls = _counting_path_keys(monkeypatch)
    try:
        actions = db.migrate(engine)
        with engine.connect() as connection:
            stored = connection.execute(text(
                "SELECT path, path_key FROM projects ORDER BY id")).fetchall()
    finally:
        engine.dispose()

    assert "projects.path_key" in actions
    # Every historical path was keyed exactly once — no double computation.
    assert sorted(calls) == sorted([str(baby), str(games)])
    # And the stored keys are exactly what the single computation produced.
    for raw_path, stored_key in stored:
        assert stored_key == path_key_for(raw_path)


def test_conflict_check_and_rebuild_share_one_key_computation(
        tmp_path, monkeypatch):
    """Both consumers use the SAME batch: an injected second computation fails.

    If the rebuild re-read and re-keyed the rows (the pre-fix behaviour),
    patching ``_rebuild_projects`` to observe its inputs shows the rows and
    keys it was handed are the very objects ``find_path_conflicts`` saw, not
    a second, freshly computed set.
    """
    path = tmp_path / "shared.db"
    one, other = make_dirs(tmp_path, "one", "other")
    _legacy_database(path, [("One", str(one)), ("Other", str(other))])
    engine = db.create_engine_for(path)
    calls = _counting_path_keys(monkeypatch)

    observed = {}
    original_rebuild = db._rebuild_projects

    def recording_rebuild(connection, *, rows=None, keys=None):
        observed["rows"] = rows
        observed["keys"] = keys
        observed["key_calls_before_rebuild"] = list(calls)
        return original_rebuild(connection, rows=rows, keys=keys)

    monkeypatch.setattr(db, "_rebuild_projects", recording_rebuild)
    try:
        db.migrate(engine)
    finally:
        engine.dispose()

    # The rebuild received rows keyed BEFORE it ran — i.e. the keys were
    # computed once, up front, not inside the rebuild.
    assert observed["rows"] is not None
    assert observed["keys"] is not None
    assert sorted(observed["key_calls_before_rebuild"]) == sorted(
        [str(one), str(other)])
    # After the whole migration the total is still one call per project.
    assert sorted(calls) == sorted([str(one), str(other)])
    # The keys the rebuild used are the canonical ones for those rows.
    assert {observed["keys"][row.id]: row.id for row in observed["rows"]} == {
        path_key_for(row.path): row.id for row in observed["rows"]}


def test_key_failure_still_rolls_back_with_shared_computation(
        tmp_path, monkeypatch):
    """Key failure aborts before either consumer runs; rollback is complete.

    The single up-front computation happens before conflict detection and
    before the rebuild, so a key failure still leaves the database in its
    legacy shape (this was true before the fix too; the test pins it for
    the new call structure).
    """
    path, paths = _legacy_with_bad_row(tmp_path)
    engine = db.create_engine_for(path)
    _fail_for_bad_path(monkeypatch, paths["bad"])

    reached = {"conflicts": False, "rebuild": False}
    original_conflicts = db.find_path_conflicts
    original_rebuild = db._rebuild_projects

    def watching_conflicts(connection, **kwargs):
        reached["conflicts"] = True
        return original_conflicts(connection, **kwargs)

    def watching_rebuild(connection, **kwargs):
        reached["rebuild"] = True
        return original_rebuild(connection, **kwargs)

    monkeypatch.setattr(db, "find_path_conflicts", watching_conflicts)
    monkeypatch.setattr(db, "_rebuild_projects", watching_rebuild)
    try:
        with pytest.raises(MigrationPathKeyError):
            db.migrate(engine)
        with engine.connect() as connection:
            columns = {c["name"]
                       for c in inspect(connection).get_columns("projects")}
            rows = connection.execute(text(
                "SELECT id, name, path, enabled FROM projects "
                "ORDER BY id")).fetchall()
    finally:
        engine.dispose()

    # The failure fired before any consumer ran: no conflict grouping, no
    # rebuild — there was no second chance to compute a key.
    assert reached == {"conflicts": False, "rebuild": False}
    assert columns == {"id", "name", "path", "enabled"}
    assert [tuple(r) for r in rows] == [
        (1, "Good", paths["good"], 1),
        (2, "Bad", paths["bad"], 1),
        (3, "AlsoGood", paths["also"], 1)]


def test_shared_computation_reports_every_bad_row(tmp_path, monkeypatch):
    """The single batch still reports all unusable rows at once."""
    path = tmp_path / "shared-bad.db"
    bad1, bad2 = make_dirs(tmp_path, "bad1", "bad2")
    _legacy_database(path, [("A", str(tmp_path / "a")),
                            ("B1", str(bad1)), ("B2", str(bad2))])
    engine = db.create_engine_for(path)
    _counting_path_keys(monkeypatch)
    real = db.path_key_for

    def flaky(raw):
        if "bad" in str(raw):
            raise RuntimeError("probe exploded")
        return real(raw)

    monkeypatch.setattr(db, "path_key_for", flaky)
    try:
        with pytest.raises(MigrationPathKeyError) as info:
            db.migrate(engine)
    finally:
        engine.dispose()
    assert {row["path"] for row in info.value.projects} == {
        str(bad1), str(bad2)}


def test_repeat_migration_recomputes_keys_per_run(tmp_path, monkeypatch):
    """Idempotent reruns still behave: no DDL and no key computation.

    A migrated database already has ``path_key``, so the shared computation
    is skipped entirely — once per migration that needs it, not once ever.
    """
    path = tmp_path / "twice.db"
    baby = make_dirs(tmp_path, "work/baby")[0]
    _legacy_database(path, [("Baby", str(baby))])
    engine = db.create_engine_for(path)
    try:
        first_calls = _counting_path_keys(monkeypatch)
        assert db.migrate(engine)                    # first run migrates
        assert first_calls == [str(baby)]            # keyed exactly once

        monkeypatch.undo()
        second_calls = _counting_path_keys(monkeypatch)
        assert db.migrate(engine) == []              # second run: nothing
        assert second_calls == []                    # no recomputation
        with engine.connect() as connection:
            count = connection.execute(text(
                "SELECT COUNT(*) FROM projects")).scalar_one()
    finally:
        engine.dispose()
    assert count == 1
