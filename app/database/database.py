"""SQLAlchemy database setup for AI Dev Hub.

Production code uses the module-level ``engine`` / ``SessionLocal`` bound to
``settings.database_path``. Tests and other callers may build an isolated
engine with :func:`create_engine_for` and pass it to :func:`init_db`.

Directory ownership: :func:`create_engine_for` only *ensures* the parent
directory of the database file exists (``mkdir(parents=True)``); it never
creates, migrates or truncates the file itself. ``init_db`` / ``migrate`` are
the only functions that touch schema, and they never drop or recreate the
database.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, List, Union

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker, Session

from .models import Base, utcnow
from ..core.exceptions import (
    MigrationPathKeyError,
    MigrationRestoreError,
    ProjectKnowledgeConflictError,
    ProjectPathConflictError,
)
from ..core.config import get_settings
from ..core.paths import path_key_for

logger = logging.getLogger(__name__)

settings = get_settings()
DATABASE_URL = f"sqlite:///{settings.database_path}"


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    # SQLite enforces FKs per connection and defaults to off; this must run on
    # every new connection, not only during migration.
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def _disable_driver_legacy_transactions(
        dbapi_connection, _connection_record) -> None:
    # Python 3.12's sqlite3 module implicitly opens and commits its own
    # transaction around DDL statements, so a DDL issued inside an explicit
    # BEGIN is committed separately and CANNOT be rolled back with the rest of
    # the transaction. SQLAlchemy's own "BEGIN (implicit)" is only a logical
    # marker that emits nothing to the driver. Disabling the driver's legacy
    # transaction handling (isolation_level = None, the documented pysqlite
    # recipe, equivalent to the 3.12 autocommit attribute) plus the real BEGIN
    # emitted by _begin_transaction makes migration DDL — the projects table
    # rebuild — genuinely atomic: a failure rolls back ALTER TABLE / CREATE /
    # DROP / RENAME as one unit.
    dbapi_connection.isolation_level = None


def _begin_transaction(connection: Connection) -> None:
    # Companion to _disable_driver_legacy_transactions: with the driver's own
    # transaction handling disabled nobody else starts a transaction, so the
    # real BEGIN must be emitted here. SQLAlchemy still sends the matching
    # COMMIT / ROLLBACK, which in this mode delimit exactly this transaction.
    #
    # Plain BEGIN (deferred), not BEGIN IMMEDIATE: SQLAlchemy cannot know at
    # begin time whether a transaction will write, and SQLite cannot upgrade a
    # deferred transaction mid-flight. BEGIN IMMEDIATE on every transaction
    # makes even read-only transactions hold the write lock, so a second
    # connection (e.g. schema reflection) deadlocks against an open reader.
    # With deferred BEGIN, read transactions share freely and a transaction
    # whose FIRST statement is a write acquires the write lock cleanly, with
    # concurrent writers queued by busy_timeout. Callers that read and then
    # write inside one transaction must therefore keep the write as the first
    # statement of its own transaction (see ProjectService.register_project);
    # the UNIQUE path_key constraint remains the final guard.
    connection.exec_driver_sql("BEGIN")


def create_engine_for(database_path: Union[str, Path],
                      *, echo: bool = False) -> Engine:
    """Build an isolated engine for a SQLite file, with foreign keys enabled.

    The parent directory of a file-backed database is created if missing;
    directory creation is this function's only filesystem side effect.
    ``":memory:"`` yields a private in-memory database for convenience; tests
    that need several connections should use a temporary file instead.

    Foreign keys are enabled before any transaction can be opened, because
    SQLite ignores ``PRAGMA foreign_keys`` inside one.
    """
    if str(database_path) == ":memory:":
        url = "sqlite:///:memory:"
    else:
        db_file = Path(database_path)
        db_file.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{db_file}"
    new_engine = create_engine(url, echo=echo, future=True)
    event.listen(new_engine, "connect", _disable_driver_legacy_transactions)
    event.listen(new_engine, "connect", _enable_sqlite_foreign_keys)
    event.listen(new_engine, "begin", _begin_transaction)
    return new_engine


engine = create_engine_for(settings.database_path)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_engine() -> Engine:
    return engine


def get_session() -> Session:
    return SessionLocal()


# ----------------------------------------------------------------------
# Schema definitions used by the migration
# ----------------------------------------------------------------------
# Columns added to pre-P1.4 ``projects`` tables. Each entry is a complete
# ``ALTER TABLE`` clause that SQLite accepts on an existing table.
_PROJECT_COLUMNS_ADDED = (
    ("project_type", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
    ("created_at", "DATETIME"),
    ("updated_at", "DATETIME"),
    ("last_scan_at", "DATETIME"),
    ("archived_at", "DATETIME"),
)

# P1.4-A: columns added to the child tables by design §4. A database created
# before them has tables without these columns; ``create_all`` never alters an
# existing table, so without this migration the ORM's whole-row SELECT would
# fail on that database. Same shape as ``_PROJECT_COLUMNS_ADDED``.
_CHILD_COLUMNS_ADDED = (
    ("project_profiles", (
        ("file_stats_json", "TEXT"),
        ("entry_points_json", "TEXT"),
        ("truncated", "BOOLEAN"),
        ("scanned_at", "DATETIME"),
    )),
    ("project_git_snapshots", (
        ("commits_json", "TEXT"),
    )),
    ("project_scan_runs", (
        ("adapter", "VARCHAR(32)"),
    )),
)

# The design's UNIQUE(project_id, kind, title) on project_knowledge (the
# column is named ``knowledge_type``). SQLite cannot add a constraint with
# ALTER TABLE, so a table without it is rebuilt — same approach and safety
# rules as the ``path_key`` rebuild (conflict check first, abort untouched).
_KNOWLEDGE_UNIQUE = ("project_id", "knowledge_type", "title")
_KNOWLEDGE_REBUILD_TABLE = "project_knowledge_rebuild"
_KNOWLEDGE_REBUILD_COLUMNS = ("id", "project_id", "knowledge_type", "title",
                              "content", "created_at", "updated_at")
_CREATE_KNOWLEDGE_REBUILD = f"""
CREATE TABLE {_KNOWLEDGE_REBUILD_TABLE} (
    id INTEGER NOT NULL,
    project_id INTEGER NOT NULL,
    knowledge_type VARCHAR(32) NOT NULL,
    title VARCHAR(256) NOT NULL,
    content TEXT,
    created_at DATETIME,
    updated_at DATETIME,
    PRIMARY KEY (id),
    FOREIGN KEY(project_id) REFERENCES projects (id),
    CONSTRAINT uq_project_knowledge_title
        UNIQUE (project_id, knowledge_type, title)
)
"""

# ``path_key`` needs a UNIQUE constraint, which SQLite cannot add with
# ALTER TABLE, so a table without it is rebuilt (see _rebuild_projects).
_PATH_KEY_COLUMN = "path_key"

_REBUILT_TABLE = "projects_rebuild"
_REBUILD_COLUMNS = ("id", "name", "path", "path_key", "enabled", "project_type",
                    "created_at", "updated_at", "last_scan_at", "archived_at")
_CREATE_REBUILT_TABLE = f"""
CREATE TABLE {_REBUILT_TABLE} (
    id INTEGER NOT NULL,
    name VARCHAR(256) NOT NULL,
    path VARCHAR(1024) NOT NULL,
    path_key VARCHAR(1024) NOT NULL,
    enabled BOOLEAN NOT NULL,
    project_type VARCHAR(32) NOT NULL,
    created_at DATETIME,
    updated_at DATETIME,
    last_scan_at DATETIME,
    archived_at DATETIME,
    PRIMARY KEY (id),
    CONSTRAINT uq_projects_path_key UNIQUE (path_key)
)
"""


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _table_names(connection: Connection) -> set:
    return set(inspect(connection).get_table_names())


def _column_names(connection: Connection, table: str) -> set:
    return {column["name"] for column in inspect(connection).get_columns(table)}


def _indexes(connection: Connection, table: str) -> list:
    return inspect(connection).get_indexes(table)


def _table_ddl(connection: Connection, table: str) -> str:
    row = connection.execute(text(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
        {"name": table}).scalar_one_or_none()
    return row or ""


def _backfill_projects(connection: Connection) -> None:
    """Fill timestamps/type for rows written before the columns existed.

    Always safe to run repeatedly: every assignment is ``COALESCE``-guarded,
    so existing values are never overwritten. Called on every migration run
    (not only when this run added a column), so a row written by an older
    writer between runs still gets repaired. ``path_key`` is intentionally
    not backfilled for empty databases; the rebuild fills it when needed.
    """
    now = utcnow().isoformat(sep=" ")
    connection.execute(text(
        "UPDATE projects SET created_at = COALESCE(created_at, :now), "
        "updated_at = COALESCE(updated_at, :now), "
        "project_type = COALESCE(project_type, 'unknown'), "
        "enabled = COALESCE(enabled, 1)"), {"now": now})


def _legacy_path_key(raw_path: str) -> str:
    """Canonical key for a row created before ``path_key`` existed.

    There is deliberately no fallback. ``path_key_for`` folds case only when
    the filesystem holding the path really folds case, and probing the
    filesystem can fail (permission errors, unresolvable paths). Substituting
    ``normalise_project_path`` there would silently put part of one historical
    batch on a case-sensitive key rule and the rest on a case-insensitive one,
    so uniqueness would mean two different things in the same table. Callers
    turn the exception into :class:`MigrationPathKeyError`, which names the
    offending rows and aborts the migration (transaction rolls back).
    """
    try:
        return path_key_for(raw_path)
    except Exception as error:  # noqa: BLE001 - any probe failure is fatal here
        raise MigrationPathKeyError(
            f"cannot compute a reliable path key for {raw_path!r}: {error} "
            f"({type(error).__name__})") from error


def _legacy_path_keys(rows) -> Dict[int, str]:
    """Compute keys for every legacy row, failing as a batch.

    All failures are collected first so the operator sees every unusable row
    in one report instead of discovering them one migration attempt at a time.
    """
    keys: Dict[int, str] = {}
    broken: List[dict] = []
    for row in rows:
        try:
            keys[row.id] = _legacy_path_key(row.path or "")
        except MigrationPathKeyError:
            broken.append({"id": row.id, "path": row.path})
    if broken:
        raise MigrationPathKeyError(
            f"migration aborted: {len(broken)} historical project(s) have no "
            f"reliable canonical path key; fix the paths manually "
            f"(nothing was modified)", projects=broken)
    return keys


# ----------------------------------------------------------------------
# Historical conflict detection (read-only)
# ----------------------------------------------------------------------
def find_path_conflicts(connection: Connection,
                        *, rows=None, keys: Dict[int, str] | None = None
                        ) -> List[dict]:
    """Return existing projects whose ``path`` values share one path key.

    Comparison uses :func:`path_key_for`, so it follows the real filesystem
    case behaviour. Returns one entry per conflicting key::

        {"path_key": ..., "projects": [{"id": ..., "name": ..., "path": ...}, ...]}

    Read-only: nothing is deleted, merged or rewritten. An empty list means
    the data is conflict-free.

    ``migrate`` passes the rows and the already-computed ``keys`` so that one
    migration reads and keys the historical projects exactly once; when they
    are omitted (standalone callers) the rows are read here and keyed here.
    """
    if "projects" not in _table_names(connection):
        return []
    if rows is None:
        rows = connection.execute(text(
            "SELECT id, name, path FROM projects ORDER BY id")).fetchall()
    if keys is None:
        keys = _legacy_path_keys(rows)
    groups: Dict[str, List[dict]] = {}
    for row in rows:
        groups.setdefault(keys[row.id], []).append(
            {"id": row.id, "name": row.name, "path": row.path})
    return [{"path_key": key, "projects": members}
            for key, members in sorted(groups.items()) if len(members) > 1]


# ----------------------------------------------------------------------
# Table rebuild (UNIQUE path_key)
# ----------------------------------------------------------------------
def _rebuild_projects(connection: Connection, *,
                      rows=None, keys: Dict[int, str] | None = None) -> None:
    """Rebuild ``projects`` with ``path_key`` + UNIQUE, in one transaction.

    Runs inside :func:`migrate`'s transaction: SQLite DDL is transactional,
    so any failure (including the UNIQUE constraint firing) rolls the whole
    migration back and the original table is left untouched.

    ``migrate`` passes the historical rows and the keys it already computed,
    so conflict detection and this rebuild share one read and one key
    computation per migration. When omitted (standalone callers) the rows are
    read and keyed here.
    """
    existing_columns = _column_names(connection, "projects")
    targets = [c for c in _REBUILD_COLUMNS if c in existing_columns]
    targets.append(_PATH_KEY_COLUMN)

    if rows is None or keys is None:
        rows = connection.execute(text(
            f"SELECT {', '.join(targets[:-1] or ['id'])} FROM projects "
            "ORDER BY id")).fetchall()
        keys = _legacy_path_keys(rows)

    connection.execute(text(f"DROP TABLE IF EXISTS {_REBUILT_TABLE}"))
    connection.execute(text(_CREATE_REBUILT_TABLE))

    seen: Dict[str, int] = {}
    for row in rows:
        values = dict(zip(targets[:-1], row))
        key = keys[row.id]
        if key in seen:
            raise IntegrityError(
                "UNIQUE constraint failed: projects.path_key",
                {}, Exception(
                    f"projects {seen[key]} and {values.get('id')} share "
                    f"path_key {key!r}"))
        seen[key] = values.get("id")
        values[_PATH_KEY_COLUMN] = key
        values["name"] = values.get("name") or ""
        values["path"] = values.get("path") or ""
        values["enabled"] = 1 if values.get("enabled") in (None, True) else int(bool(values.get("enabled")))
        values["project_type"] = values.get("project_type") or "unknown"
        columns = ", ".join(_REBUILD_COLUMNS)
        params = ", ".join(f":{c}" for c in _REBUILD_COLUMNS)
        connection.execute(text(
            f"INSERT INTO {_REBUILT_TABLE} ({columns}) VALUES ({params})"),
            {c: values.get(c) for c in _REBUILD_COLUMNS})

    old_ddl = _table_ddl(connection, "projects")
    host_indexes = [index for index in _indexes(connection, "projects")
                    if index.get("column_names")]

    connection.execute(text("DROP TABLE projects"))
    connection.execute(text(f"ALTER TABLE {_REBUILT_TABLE} RENAME TO projects"))

    # Preserve the original CREATE TABLE statement's children: indexes and
    # UNIQUE constraints that SQLite stores as auto-indexes already travelled
    # with the table definition; explicit indexes are recreated here.
    for index in host_indexes:
        name = index["name"]
        if name.startswith("sqlite_autoindex"):
            continue
        columns = ", ".join(index["column_names"])
        unique = "UNIQUE " if index.get("unique") else ""
        connection.execute(text(
            f"CREATE {unique}INDEX IF NOT EXISTS {name} "
            f"ON projects ({columns})"))
    if old_ddl and "system_config" in old_ddl:  # pragma: no cover - sanity
        logger.warning("unexpected projects DDL referenced system_config")


# ----------------------------------------------------------------------
# Child-table migration (P1.4-A)
# ----------------------------------------------------------------------
def _add_child_columns(connection: Connection, existing: set,
                       actions: list[str]) -> None:
    """Add design §4 columns to child tables that predate them.

    Idempotent by construction: a column is added only when it is missing, so
    a second migration run performs no DDL. Every added column is nullable
    (or has a default), so existing rows stay valid and existing values are
    never rewritten.
    """
    for table, columns in _CHILD_COLUMNS_ADDED:
        if table not in existing:
            continue  # create_all below creates it with every column
        present = _column_names(connection, table)
        for name, ddl in columns:
            if name in present:
                continue
            connection.execute(text(
                f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
            actions.append(f"{table}.{name}")


def _knowledge_has_unique(connection: Connection) -> bool:
    """Whether ``project_knowledge`` already carries the composite UNIQUE."""
    for constraint in inspect(connection).get_unique_constraints(
            "project_knowledge"):
        if tuple(constraint["column_names"]) == _KNOWLEDGE_UNIQUE:
            return True
    return False


def find_knowledge_conflicts(connection: Connection) -> List[dict]:
    """Existing knowledge rows that would violate the composite UNIQUE.

    Returns one entry per duplicated ``(project_id, knowledge_type, title)``::

        {"project_id": ..., "knowledge_type": ..., "title": ...,
         "ids": [1, 2, ...]}

    Read-only: nothing is deleted, merged or rewritten.
    """
    rows = connection.execute(text(
        "SELECT project_id, knowledge_type, title, id FROM project_knowledge "
        "ORDER BY project_id, knowledge_type, title, id")).fetchall()
    groups: Dict[tuple, List[int]] = {}
    for project_id, knowledge_type, title, row_id in rows:
        groups.setdefault((project_id, knowledge_type, title), []).append(
            row_id)
    return [{"project_id": project_id, "knowledge_type": knowledge_type,
             "title": title, "ids": ids}
            for (project_id, knowledge_type, title), ids
            in sorted(groups.items(), key=lambda item: str(item[0]))
            if len(ids) > 1]


def _rebuild_knowledge(connection: Connection) -> None:
    """Rebuild ``project_knowledge`` with the composite UNIQUE.

    Runs inside :func:`migrate`'s transaction: a failure rolls the whole
    migration back and the original table is left untouched. Row ids are
    preserved, so callers holding an id keep addressing the same row.
    """
    connection.execute(text(f"DROP TABLE IF EXISTS {_KNOWLEDGE_REBUILD_TABLE}"))
    connection.execute(text(_CREATE_KNOWLEDGE_REBUILD))
    connection.execute(text(
        f"INSERT INTO {_KNOWLEDGE_REBUILD_TABLE} "
        f"({', '.join(_KNOWLEDGE_REBUILD_COLUMNS)}) "
        f"SELECT {', '.join(_KNOWLEDGE_REBUILD_COLUMNS)} FROM project_knowledge"))
    host_indexes = [index for index in _indexes(connection, "project_knowledge")
                    if index.get("column_names")]
    connection.execute(text("DROP TABLE project_knowledge"))
    connection.execute(text(
        f"ALTER TABLE {_KNOWLEDGE_REBUILD_TABLE} RENAME TO project_knowledge"))
    # SQLite does not index foreign-key columns automatically; the P1.3
    # table was created by create_all, which may have emitted one.
    for index in host_indexes:
        name = index["name"]
        if name.startswith("sqlite_autoindex"):
            continue
        columns = ", ".join(index["column_names"])
        unique = "UNIQUE " if index.get("unique") else ""
        connection.execute(text(
            f"CREATE {unique}INDEX IF NOT EXISTS {name} "
            f"ON project_knowledge ({columns})"))


# ----------------------------------------------------------------------
# Migration
# ----------------------------------------------------------------------
def migrate(engine_to_migrate: Engine | None = None) -> list[str]:
    """Bring an existing SQLite database up to the current schema.

    Steps, all inside one transaction:

    1. Add pre-P1.4 columns to ``projects`` when it exists (``ALTER TABLE``).
    2. Backfill ``COALESCE``-guarded values for every row (runs every time,
       independently of whether step 1 ran → repeatable and idempotent).
    3. If ``path_key`` is missing, check every existing project's canonical
       path key for conflicts first; raise :class:`ProjectPathConflictError`
       (nothing changed) when any exist; otherwise rebuild ``projects`` with
       ``path_key`` + UNIQUE. The historical rows are read once and their
       keys computed once; both conflict detection and the rebuild use that
       one result.
    4. Create any missing tables (``create_all`` never alters existing ones).
    5. P1.4-A: add the design §4 columns to child tables that predate them
       and, on ``project_knowledge``, add the composite
       ``UNIQUE(project_id, knowledge_type, title)``. SQLite cannot alter a
       constraint in, so a table without it is rebuilt after a read-only
       duplicate check: duplicates abort the migration with
       :class:`ProjectKnowledgeConflictError` and nothing is modified.

    Foreign keys are disabled on the raw driver connection *before* the
    transaction starts and restored afterwards: dropping ``projects`` while
    child rows exist is executed by SQLite as an implicit ``DELETE FROM
    projects``, which foreign key enforcement rejects even though the table
    is being rebuilt. ``PRAGMA foreign_keys`` is a no-op inside a transaction,
    which is why the toggle happens outside it. ``PRAGMA
    foreign_key_check`` runs after the rebuild and aborts the migration if
    the rebuild introduced any violation (the whole transaction rolls back;
    pre-existing hand-edited corruption is also caught this way).

    Idempotent: a second run performs no DDL and returns ``[]``. Nothing is
    ever dropped except the temporary rebuild table, which never holds
    un-copied data.

    Failure handling distinguishes three cases, and they are handled
    separately on purpose:

    1. **Normal path** — restore ``PRAGMA foreign_keys=ON``; the connection
       returns to the pool usable.
    2. **Migration raised inside the transaction** — the transaction context
       rolls back, this exception propagates to the caller; the pragma is
       still restored afterwards because the rollback left the driver
       connection open and outside any transaction.
    3. **Restoring the pragma fails** (the connection is broken at that
       point) — the exception must not be swallowed: the connection is
       *invalidated* so SQLAlchemy closes it instead of returning a
       foreign-keys-off connection to the pool. When the migration itself
       also failed, the restore failure is logged (with both errors) and the
       original migration exception propagates unchanged. A pool handed a
       foreign-keys-off connection would silently stop enforcing referential
       integrity for every later user of that connection, which is exactly
       what invalidation prevents.
    """
    target = engine_to_migrate if engine_to_migrate is not None else engine
    actions: list[str] = []
    with target.connect() as connection:
        driver_connection = connection.connection.dbapi_connection
        driver_connection.execute("PRAGMA foreign_keys=OFF")
        migration_error: BaseException | None = None
        try:
            with connection.begin():
                existing = _table_names(connection)
                if "projects" in existing:
                    columns = _column_names(connection, "projects")
                    added_columns = [
                        name for name, _ddl in _PROJECT_COLUMNS_ADDED
                        if name not in columns]
                    for name in added_columns:
                        ddl = dict(_PROJECT_COLUMNS_ADDED)[name]
                        connection.execute(text(
                            f"ALTER TABLE projects ADD COLUMN {name} {ddl}"))
                        actions.append(f"projects.{name}")
                    # Backfill runs every time, not only when DDL ran.
                    _backfill_projects(connection)

                    if _PATH_KEY_COLUMN not in columns:
                        # Read the historical projects once and key them
                        # once: conflict detection and the rebuild below
                        # share these, so one migration never computes a
                        # project's canonical key twice (and can never
                        # disagree with itself about the rule it applied).
                        legacy_rows = connection.execute(text(
                            "SELECT id, name, path, enabled, project_type, "
                            "created_at, updated_at, last_scan_at, "
                            "archived_at FROM projects "
                            "ORDER BY id")).fetchall()
                        legacy_keys = _legacy_path_keys(legacy_rows)
                        conflicts = find_path_conflicts(
                            connection, rows=legacy_rows, keys=legacy_keys)
                        if conflicts:
                            raise ProjectPathConflictError(
                                "migration aborted: existing projects share "
                                "a canonical path key; resolve manually",
                                conflicts=conflicts)
                        _rebuild_projects(
                            connection, rows=legacy_rows, keys=legacy_keys)
                        violations = connection.execute(
                            text("PRAGMA foreign_key_check")).fetchall()
                        if violations:
                            raise IntegrityError(
                                "foreign key check failed after rebuilding "
                                "projects",
                                {}, Exception(
                                    f"{len(violations)} violation(s), "
                                    f"first: {tuple(violations[0])}"))
                        actions.append(f"projects.{_PATH_KEY_COLUMN}")
                        logger.info(
                            "rebuilt projects with UNIQUE %s", _PATH_KEY_COLUMN)

                # create_all only adds missing tables; it never alters
                # existing ones.
                Base.metadata.create_all(bind=connection)
                for table in sorted(
                        set(inspect(connection).get_table_names()) - existing):
                    actions.append(f"table {table}")

                # P1.4-A child-table migration, after create_all so only
                # pre-existing tables are altered (fresh ones came complete).
                current = _table_names(connection)
                _add_child_columns(connection, current, actions)
                if "project_knowledge" in current and not _knowledge_has_unique(
                        connection):
                    conflicts = find_knowledge_conflicts(connection)
                    if conflicts:
                        raise ProjectKnowledgeConflictError(
                            "migration aborted: existing knowledge rows repeat "
                            "a (project, type, title); resolve manually",
                            conflicts=conflicts)
                    _rebuild_knowledge(connection)
                    violations = connection.execute(
                        text("PRAGMA foreign_key_check")).fetchall()
                    if violations:
                        raise IntegrityError(
                            "foreign key check failed after rebuilding "
                            "project_knowledge",
                            {}, Exception(
                                f"{len(violations)} violation(s), "
                                f"first: {tuple(violations[0])}"))
                    actions.append("project_knowledge.unique")
                    logger.info(
                        "rebuilt project_knowledge with UNIQUE %s",
                        ", ".join(_KNOWLEDGE_UNIQUE))
        except BaseException as error:  # noqa: BLE001 - re-raised below
            # Captured *inside* the finally logic below; the raise happens
            # here so the caller still receives exactly this exception.
            migration_error = error
            raise
        finally:
            # Runs whether the transaction committed, rolled back, or the
            # body never got that far. The pragma toggle is outside the
            # transaction: SQLite ignores it inside one.
            try:
                driver_connection.execute("PRAGMA foreign_keys=ON")
            except Exception as restore_error:
                # Case 3 of the docstring: log at warning (never silently
                # debug), invalidate the connection so the pool closes it
                # instead of reusing a foreign-keys-off connection, and never
                # let this failure replace the caller's original migration
                # exception when one exists.
                if migration_error is not None:
                    logger.warning(
                        "migration failed (%s: %s) and restoring "
                        "PRAGMA foreign_keys=ON on the connection also "
                        "failed (%s: %s); the connection will be discarded",
                        type(migration_error).__name__, migration_error,
                        type(restore_error).__name__, restore_error,
                        exc_info=True)
                else:
                    logger.warning(
                        "restoring PRAGMA foreign_keys=ON after migration "
                        "failed (%s: %s); the connection will be discarded",
                        type(restore_error).__name__, restore_error,
                        exc_info=True)
                # The connection is unusable (or about to be); invalidating
                # it makes SQLAlchemy close it rather than return it to the
                # pool with foreign keys left off. Chaining keeps both
                # errors visible without letting the restore failure mask
                # the migration failure.
                connection.invalidate(exception=restore_error)
                if migration_error is None:
                    # No migration exception to preserve → surface the
                    # restore failure itself so it is not silently ignored.
                    raise MigrationRestoreError(
                        "restoring PRAGMA foreign_keys=ON after migration "
                        "failed; the connection was discarded and must not "
                        "be reused") from restore_error
    return actions


def init_db(engine_to_use: Engine | None = None,
            session_factory: sessionmaker | None = None) -> None:
    """Initialise the schema; safe to call repeatedly.

    ``engine_to_use`` defaults to the module engine, so existing startup code
    (``app.main``, ``app.database.init_db.main``) keeps working unchanged.
    Tests pass an isolated engine (see ``tests/conftest.py``); the session
    factory is accepted for callers that keep both bound to the same engine.
    """
    target = engine_to_use if engine_to_use is not None else engine
    if session_factory is not None and session_factory.kw.get("bind") is not target:
        raise ValueError(
            "session_factory must be bound to the engine being initialised")
    migrate(target)
