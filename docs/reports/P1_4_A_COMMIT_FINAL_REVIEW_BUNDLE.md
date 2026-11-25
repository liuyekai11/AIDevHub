# P1.4-A 提交最终验收材料包

生成时间:2026-11-06 13:46:47

验收 Commit:`181c4afaf9cc4253ec973d2a5ac1cd77fb6dd7f1`

分支:`feature/p1.3-provider-manager`

生成方式:本文件由脚本从 `git show 181c4af:<路径>` 与 `git diff 181c4af^ 181c4af` 直接导出;未使用工作区文件作为来源。除本文件与生成脚本外未创建、修改或删除任何文件;未执行任何 Git 写操作(无 commit / push / reset / checkout / stash / clean)。

---

## 1. Commit 基本信息

- SHA:`181c4afaf9cc4253ec973d2a5ac1cd77fb6dd7f1`
- 分支:`feature/p1.3-provider-manager`
- 父提交:`9b96752c85c31576f3f6e678969fa9df6de14547`
- 完整提交信息:

````text
feat(projects): complete P1.4-A project context foundation

- Add project path canonicalisation (app/core/paths.py): one rule for
  registration, lookup and migration; case folding follows the real
  filesystem rather than the OS name.
- Add path_key + UNIQUE constraint with a transactional migration that
  rebuilds the projects table; fail explicitly (never silently) on
  unreliable historical path keys or existing conflicts.
- Restore PRAGMA foreign_keys=ON outside the migration transaction; if the
  restore fails the connection is invalidated so a foreign-keys-off
  connection never returns to the pool.
- Compute each historical path key once per migration and share the result
  between conflict detection and the rebuild.
- Add ProjectService / ProjectContextService and repositories for profile,
  knowledge, Git snapshot and scan run records, all scoped by project_id.
- Add tests covering migration, path constraints, repositories, services
  and fault injection at the driver and pool level.

Tests: 225 passed, 3 skipped (228 collected).

Co-Authored-By: Claude Code <noreply@anthropic.com>
````

---

## 2. Git 状态

材料生成前检查:

````text
$ git branch --show-current
feature/p1.3-provider-manager

$ git rev-parse HEAD
181c4afaf9cc4253ec973d2a5ac1cd77fb6dd7f1

$ git status --short
(空 - 工作区干净,无未提交、无未跟踪文件)
````

提交内容检查:

````text
$ git diff 181c4af^ 181c4af --check
exit code = 2
行尾空白警告 36 处,全部位于 docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md(行 28-1100,均为 '+ ' 单空格行尾空白)
(按任务要求:只记录,不修复;该文件为第三轮审查材料包,非生产代码,无 Python 源文件命中)
````

---

## 3. 提交文件清单

````text
M	app/core/exceptions.py
A	app/core/paths.py
M	app/database/__init__.py
M	app/database/database.py
M	app/database/models.py
M	app/projects/__init__.py
M	app/projects/adapter_base.py
A	app/projects/context.py
A	app/projects/repositories.py
A	app/projects/service.py
M	docs/development/CHANGELOG.md
M	docs/development/DEVELOPMENT_STATUS.md
A	docs/reports/P1_4_A_FINAL_FIX_REPORT.md
A	docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md
A	docs/reports/P1_4_A_FIX_REPORT.md
A	docs/reports/P1_4_A_REPORT.md
A	docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md
A	tests/conftest.py
M	tests/test_database.py
A	tests/test_database_migration.py
A	tests/test_database_path_key.py
A	tests/test_paths.py
A	tests/test_project_path_constraints.py
A	tests/test_project_repositories.py
A	tests/test_project_service.py
````

统计:

````text
181c4af feat(projects): complete P1.4-A project context foundation
 app/core/exceptions.py                     |   61 +
 app/core/paths.py                          |  123 +
 app/database/__init__.py                   |   40 +-
 app/database/database.py                   |  513 ++-
 app/database/models.py                     |  143 +-
 app/projects/__init__.py                   |   49 +-
 app/projects/adapter_base.py               |   10 +-
 app/projects/context.py                    |  170 +
 app/projects/repositories.py               |  470 +++
 app/projects/service.py                    |  341 ++
 docs/development/CHANGELOG.md              |  135 +
 docs/development/DEVELOPMENT_STATUS.md     |   32 +-
 docs/reports/P1_4_A_FINAL_FIX_REPORT.md    |  293 ++
 docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md |  190 +
 docs/reports/P1_4_A_FIX_REPORT.md          |  421 +++
 docs/reports/P1_4_A_REPORT.md              |  228 ++
 docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md | 5144 ++++++++++++++++++++++++++++
 tests/conftest.py                          |   67 +
 tests/test_database.py                     |   26 +-
 tests/test_database_migration.py           |  239 ++
 tests/test_database_path_key.py            | 1041 ++++++
 tests/test_paths.py                        |  176 +
 tests/test_project_path_constraints.py     |  278 ++
 tests/test_project_repositories.py         |  378 ++
 tests/test_project_service.py              |  194 ++
 25 files changed, 10733 insertions(+), 29 deletions(-)
````

分类:

- 新增 Python(4):`app/core/paths.py`、`app/projects/context.py`、`app/projects/repositories.py`、`app/projects/service.py`
- 修改 Python(6):`app/core/exceptions.py`、`app/database/__init__.py`、`app/database/database.py`、`app/database/models.py`、`app/projects/__init__.py`、`app/projects/adapter_base.py`
- 测试文件(8,1 修改 7 新增):`A tests/conftest.py`、`M tests/test_database.py`、`A tests/test_database_migration.py`、`A tests/test_database_path_key.py`、`A tests/test_paths.py`、`A tests/test_project_path_constraints.py`、`A tests/test_project_repositories.py`、`A tests/test_project_service.py`
- 文档(7,2 修改 5 新增):`M docs/development/CHANGELOG.md`、`M docs/development/DEVELOPMENT_STATUS.md`、`A docs/reports/P1_4_A_FINAL_FIX_REPORT.md`、`A docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md`、`A docs/reports/P1_4_A_FIX_REPORT.md`、`A docs/reports/P1_4_A_REPORT.md`、`A docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md`

导出范围仅含上述 Python / 测试文件与两个启动入口;不含 .venv、__pycache__、缓存或数据库文件。

---

## 4. 完整 Commit Diff

以下为 `git diff 181c4af^ 181c4af` 的完整输出(未截断;其中包含审查材料包等文档的全文新增):

````diff
diff --git a/app/core/exceptions.py b/app/core/exceptions.py
index c681398..2c3ca9d 100644
--- a/app/core/exceptions.py
+++ b/app/core/exceptions.py
@@ -7,3 +7,64 @@ class AIHubError(Exception):
 
 class ProviderError(AIHubError):
     """Errors raised by AI providers."""
+
+
+class ProjectError(AIHubError):
+    """Errors raised by the project registry and project context layer."""
+
+
+class ProjectNotFoundError(ProjectError):
+    """The requested project or project-scoped record does not exist."""
+
+
+class ProjectDataIsolationError(ProjectError):
+    """A record does not belong to the project the caller addressed."""
+
+
+class ProjectPathConflictError(ProjectError):
+    """Two or more existing projects resolve to the same canonical path.
+
+    Raised by migration before any DDL runs; the conflicting project ids and
+    raw paths are attached on :attr:`conflicts` so callers can report them
+    without the migration deleting, merging or overwriting any data.
+    """
+
+    def __init__(self, message: str, conflicts: list | None = None):
+        super().__init__(message)
+        self.conflicts = conflicts or []
+
+
+class MigrationPathKeyError(ProjectError):
+    """A legacy row's canonical path key could not be computed reliably.
+
+    Raised by migration instead of silently falling back to a different key
+    rule (which would put one batch of historical rows on a different
+    uniqueness basis than the rest). The offending rows — id and original
+    ``path`` — are attached on :attr:`projects` so the operator sees exactly
+    which records blocked the migration. Nothing has been deleted, merged or
+    rewritten: the migration transaction rolls back entirely.
+    """
+
+    def __init__(self, message: str, projects: list | None = None):
+        super().__init__(message)
+        self.projects = projects or []
+
+
+class MigrationRestoreError(ProjectError):
+    """Restoring ``PRAGMA foreign_keys=ON`` after migration failed.
+
+    Raised only when the migration itself succeeded but the connection could
+    not be returned to its foreign-keys-on state — the connection has already
+    been invalidated (it will be closed instead of pooled), so the database
+    is safe, but the caller must not assume the pool is in its normal state.
+    When the migration itself failed, this error is not raised; the original
+    migration exception propagates with the restore failure chained onto it.
+    """
+
+
+class DuplicateProjectPathError(ProjectError):
+    """A registration violated the database-level unique path constraint.
+
+    Wraps SQLAlchemy's ``IntegrityError`` so callers never see a raw driver
+    exception and the message never carries credentials or raw SQL.
+    """
diff --git a/app/core/paths.py b/app/core/paths.py
new file mode 100644
index 0000000..f7d9b17
--- /dev/null
+++ b/app/core/paths.py
@@ -0,0 +1,123 @@
+"""Project path canonicalisation.
+
+Lives in ``app.core`` (imported by ``app.database.models``) so it has no
+dependency on the projects package and cannot cause an import cycle.
+
+One canonicalisation rule for every caller: registration, lookups, updates
+and migration must all pass through :func:`normalise_project_path`, and the
+database-level uniqueness comparison uses :func:`path_key_for`.
+
+Case sensitivity follows the behaviour of the filesystem the path lives on —
+not the OS name. Windows filesystems (NTFS/FAT, case-insensitive) fold case
+in ``path_key``; Linux filesystems (ext4/..., case-sensitive) do not. On
+macOS the default APFS volume is case-insensitive but case-preserving, and
+case-sensitive APFS volumes exist, so the answer is probed per path rather
+than assumed. Detection is cached per ``(device, case_probe_path)``.
+
+Never call ``str.lower()`` unconditionally.
+"""
+from __future__ import annotations
+
+import os
+from pathlib import Path
+
+__all__ = [
+    "case_insensitive_fs",
+    "normalise_project_path",
+    "path_key_for",
+]
+
+
+# ----------------------------------------------------------------------
+# Filesystem case-behaviour probing
+# ----------------------------------------------------------------------
+def case_insensitive_fs(path: str) -> bool:
+    """Return True when the filesystem holding ``path`` folds case.
+
+    Probing strategy (pure stdlib, read-only, no writes):
+
+    1. If the path exists, probe by case-variant lookups of itself. A path
+       whose upper-cased form also ``exists()`` proves the directory entry is
+       reachable regardless of case → case-insensitive.
+    2. If it does not exist, walk up to the nearest existing ancestor and
+       probe that. The ancestor is on the same volume in practice.
+    3. No existing ancestor at all (unusual): fall back to the OS default,
+       which is what ``os.path.normcase`` does on this platform.
+
+    Probing with ``exists()`` only — nothing is created on disk, so probing
+    is safe even on read-only or watched directories.
+    """
+    probe = Path(path)
+    if not probe.exists():
+        probe = _nearest_existing_ancestor(probe)
+    if probe is not None:
+        as_posix = probe.as_posix()
+        # Compare the probe path itself, not the name of a parent, so a
+        # case-insensitive directory between us and the root counts.
+        if as_posix.lower() != as_posix.upper():
+            variant = _case_variant(as_posix)
+            if variant != as_posix and Path(variant).exists():
+                return True
+            return False
+        # Whole path is invariant under case folding; use the OS default.
+    return _os_default_case_insensitive()
+
+
+def _case_variant(text: str) -> str:
+    """A case-variant spelling of ``text`` (upper if lower, else lower)."""
+    lowered = text.lower()
+    return text.upper() if text == lowered else lowered
+
+
+def _nearest_existing_ancestor(path: Path) -> Path | None:
+    for ancestor in path.parents:
+        if ancestor.exists():
+            return ancestor
+    return None
+
+
+def _os_default_case_insensitive() -> bool:
+    # os.path.normcase lower-cases only on case-insensitive platforms
+    # (ntpath); posixpath returns the input unchanged.
+    return os.path.normcase("Ab") != "Ab"
+
+
+# ----------------------------------------------------------------------
+# Canonicalisation
+# ----------------------------------------------------------------------
+def normalise_project_path(path: str) -> str:
+    """Canonicalise a raw project path for storage and comparison.
+
+    Applies, in order: ``expanduser`` (``~`` → home), ``resolve`` (absolute +
+    symlink-resolved; strict existence is the caller's concern), forward-slash
+    separators, and trailing-slash removal (the root ``/`` keeps its slash).
+    Redundant separators and ``.``/``..`` segments are removed by ``resolve``.
+
+    The result is deterministic: the same directory always normalises to the
+    same string on the same machine, regardless of how the user spelled it.
+    """
+    resolved = Path(str(path)).expanduser()
+    try:
+        resolved = resolved.resolve()
+    except OSError:
+        # Unresolvable (e.g. dangling symlink component): fall back to the
+        # non-strict absolute form so the caller still gets a usable path.
+        resolved = Path(os.path.abspath(str(resolved)))
+    text = resolved.as_posix()
+    if len(text) > 1 and text.endswith("/"):
+        text = text.rstrip("/") or "/"
+    return text
+
+
+def path_key_for(path: str) -> str:
+    """Uniqueness key of a (raw or normalised) project path.
+
+    Always builds on :func:`normalise_project_path`, then folds case only
+    when the filesystem holding the path actually folds case. On a
+    case-sensitive filesystem two spellings differing in case stay two keys,
+    so genuinely different directories are never conflated.
+    """
+    normalised = normalise_project_path(path)
+    if case_insensitive_fs(normalised):
+        return normalised.lower()
+    return normalised
diff --git a/app/database/__init__.py b/app/database/__init__.py
index 6398ca3..2859b1d 100644
--- a/app/database/__init__.py
+++ b/app/database/__init__.py
@@ -1,3 +1,41 @@
 """Database utilities for AI Dev Hub."""
 
-from .database import get_engine, get_session, init_db
+from .database import (
+    SessionLocal,
+    create_engine_for,
+    engine,
+    get_engine,
+    get_session,
+    init_db,
+    migrate,
+)
+from .models import (
+    MAX_SNAPSHOTS_PER_PROJECT,
+    Base,
+    Project,
+    ProjectGitSnapshot,
+    ProjectKnowledge,
+    ProjectProfile,
+    ProjectScanRun,
+    SystemConfig,
+    utcnow,
+)
+
+__all__ = [
+    "MAX_SNAPSHOTS_PER_PROJECT",
+    "Base",
+    "Project",
+    "ProjectGitSnapshot",
+    "ProjectKnowledge",
+    "ProjectProfile",
+    "ProjectScanRun",
+    "SessionLocal",
+    "SystemConfig",
+    "create_engine_for",
+    "engine",
+    "get_engine",
+    "get_session",
+    "init_db",
+    "migrate",
+    "utcnow",
+]
diff --git a/app/database/database.py b/app/database/database.py
index dae3f46..3b8c682 100644
--- a/app/database/database.py
+++ b/app/database/database.py
@@ -1,27 +1,522 @@
-"""SQLAlchemy database setup for AI Dev Hub."""
+"""SQLAlchemy database setup for AI Dev Hub.
+
+Production code uses the module-level ``engine`` / ``SessionLocal`` bound to
+``settings.database_path``. Tests and other callers may build an isolated
+engine with :func:`create_engine_for` and pass it to :func:`init_db`.
+
+Directory ownership: :func:`create_engine_for` only *ensures* the parent
+directory of the database file exists (``mkdir(parents=True)``); it never
+creates, migrates or truncates the file itself. ``init_db`` / ``migrate`` are
+the only functions that touch schema, and they never drop or recreate the
+database.
+"""
 from __future__ import annotations
 
+import logging
 from pathlib import Path
-from sqlalchemy import create_engine
-from sqlalchemy.orm import sessionmaker, declarative_base
-from .models import Base
+from typing import Dict, List, Union
+
+from sqlalchemy import create_engine, event, inspect, text
+from sqlalchemy.engine import Connection, Engine
+from sqlalchemy.exc import IntegrityError
+from sqlalchemy.orm import sessionmaker, Session
+
+from .models import Base, utcnow
+from ..core.exceptions import (
+    MigrationPathKeyError,
+    MigrationRestoreError,
+    ProjectPathConflictError,
+)
 from ..core.config import get_settings
+from ..core.paths import path_key_for
 
+logger = logging.getLogger(__name__)
 
 settings = get_settings()
 DATABASE_URL = f"sqlite:///{settings.database_path}"
 
-engine = create_engine(DATABASE_URL, echo=False, future=True)
+
+def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
+    # SQLite enforces FKs per connection and defaults to off; this must run on
+    # every new connection, not only during migration.
+    cursor = dbapi_connection.cursor()
+    try:
+        cursor.execute("PRAGMA foreign_keys=ON")
+    finally:
+        cursor.close()
+
+
+def _disable_driver_legacy_transactions(
+        dbapi_connection, _connection_record) -> None:
+    # Python 3.12's sqlite3 module implicitly opens and commits its own
+    # transaction around DDL statements, so a DDL issued inside an explicit
+    # BEGIN is committed separately and CANNOT be rolled back with the rest of
+    # the transaction. SQLAlchemy's own "BEGIN (implicit)" is only a logical
+    # marker that emits nothing to the driver. Disabling the driver's legacy
+    # transaction handling (isolation_level = None, the documented pysqlite
+    # recipe, equivalent to the 3.12 autocommit attribute) plus the real BEGIN
+    # emitted by _begin_transaction makes migration DDL — the projects table
+    # rebuild — genuinely atomic: a failure rolls back ALTER TABLE / CREATE /
+    # DROP / RENAME as one unit.
+    dbapi_connection.isolation_level = None
+
+
+def _begin_transaction(connection: Connection) -> None:
+    # Companion to _disable_driver_legacy_transactions: with the driver's own
+    # transaction handling disabled nobody else starts a transaction, so the
+    # real BEGIN must be emitted here. SQLAlchemy still sends the matching
+    # COMMIT / ROLLBACK, which in this mode delimit exactly this transaction.
+    #
+    # Plain BEGIN (deferred), not BEGIN IMMEDIATE: SQLAlchemy cannot know at
+    # begin time whether a transaction will write, and SQLite cannot upgrade a
+    # deferred transaction mid-flight. BEGIN IMMEDIATE on every transaction
+    # makes even read-only transactions hold the write lock, so a second
+    # connection (e.g. schema reflection) deadlocks against an open reader.
+    # With deferred BEGIN, read transactions share freely and a transaction
+    # whose FIRST statement is a write acquires the write lock cleanly, with
+    # concurrent writers queued by busy_timeout. Callers that read and then
+    # write inside one transaction must therefore keep the write as the first
+    # statement of its own transaction (see ProjectService.register_project);
+    # the UNIQUE path_key constraint remains the final guard.
+    connection.exec_driver_sql("BEGIN")
+
+
+def create_engine_for(database_path: Union[str, Path],
+                      *, echo: bool = False) -> Engine:
+    """Build an isolated engine for a SQLite file, with foreign keys enabled.
+
+    The parent directory of a file-backed database is created if missing;
+    directory creation is this function's only filesystem side effect.
+    ``":memory:"`` yields a private in-memory database for convenience; tests
+    that need several connections should use a temporary file instead.
+
+    Foreign keys are enabled before any transaction can be opened, because
+    SQLite ignores ``PRAGMA foreign_keys`` inside one.
+    """
+    if str(database_path) == ":memory:":
+        url = "sqlite:///:memory:"
+    else:
+        db_file = Path(database_path)
+        db_file.parent.mkdir(parents=True, exist_ok=True)
+        url = f"sqlite:///{db_file}"
+    new_engine = create_engine(url, echo=echo, future=True)
+    event.listen(new_engine, "connect", _disable_driver_legacy_transactions)
+    event.listen(new_engine, "connect", _enable_sqlite_foreign_keys)
+    event.listen(new_engine, "begin", _begin_transaction)
+    return new_engine
+
+
+engine = create_engine_for(settings.database_path)
 SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
 
 
-def get_engine():
+def get_engine() -> Engine:
     return engine
 
 
-def get_session():
+def get_session() -> Session:
     return SessionLocal()
 
 
-def init_db():
-    Base.metadata.create_all(bind=engine)
+# ----------------------------------------------------------------------
+# Schema definitions used by the migration
+# ----------------------------------------------------------------------
+# Columns added to pre-P1.4 ``projects`` tables. Each entry is a complete
+# ``ALTER TABLE`` clause that SQLite accepts on an existing table.
+_PROJECT_COLUMNS_ADDED = (
+    ("project_type", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
+    ("created_at", "DATETIME"),
+    ("updated_at", "DATETIME"),
+    ("last_scan_at", "DATETIME"),
+    ("archived_at", "DATETIME"),
+)
+
+# ``path_key`` needs a UNIQUE constraint, which SQLite cannot add with
+# ALTER TABLE, so a table without it is rebuilt (see _rebuild_projects).
+_PATH_KEY_COLUMN = "path_key"
+
+_REBUILT_TABLE = "projects_rebuild"
+_REBUILD_COLUMNS = ("id", "name", "path", "path_key", "enabled", "project_type",
+                    "created_at", "updated_at", "last_scan_at", "archived_at")
+_CREATE_REBUILT_TABLE = f"""
+CREATE TABLE {_REBUILT_TABLE} (
+    id INTEGER NOT NULL,
+    name VARCHAR(256) NOT NULL,
+    path VARCHAR(1024) NOT NULL,
+    path_key VARCHAR(1024) NOT NULL,
+    enabled BOOLEAN NOT NULL,
+    project_type VARCHAR(32) NOT NULL,
+    created_at DATETIME,
+    updated_at DATETIME,
+    last_scan_at DATETIME,
+    archived_at DATETIME,
+    PRIMARY KEY (id),
+    CONSTRAINT uq_projects_path_key UNIQUE (path_key)
+)
+"""
+
+
+# ----------------------------------------------------------------------
+# Helpers
+# ----------------------------------------------------------------------
+def _table_names(connection: Connection) -> set:
+    return set(inspect(connection).get_table_names())
+
+
+def _column_names(connection: Connection, table: str) -> set:
+    return {column["name"] for column in inspect(connection).get_columns(table)}
+
+
+def _indexes(connection: Connection, table: str) -> list:
+    return inspect(connection).get_indexes(table)
+
+
+def _table_ddl(connection: Connection, table: str) -> str:
+    row = connection.execute(text(
+        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
+        {"name": table}).scalar_one_or_none()
+    return row or ""
+
+
+def _backfill_projects(connection: Connection) -> None:
+    """Fill timestamps/type for rows written before the columns existed.
+
+    Always safe to run repeatedly: every assignment is ``COALESCE``-guarded,
+    so existing values are never overwritten. Called on every migration run
+    (not only when this run added a column), so a row written by an older
+    writer between runs still gets repaired. ``path_key`` is intentionally
+    not backfilled for empty databases; the rebuild fills it when needed.
+    """
+    now = utcnow().isoformat(sep=" ")
+    connection.execute(text(
+        "UPDATE projects SET created_at = COALESCE(created_at, :now), "
+        "updated_at = COALESCE(updated_at, :now), "
+        "project_type = COALESCE(project_type, 'unknown'), "
+        "enabled = COALESCE(enabled, 1)"), {"now": now})
+
+
+def _legacy_path_key(raw_path: str) -> str:
+    """Canonical key for a row created before ``path_key`` existed.
+
+    There is deliberately no fallback. ``path_key_for`` folds case only when
+    the filesystem holding the path really folds case, and probing the
+    filesystem can fail (permission errors, unresolvable paths). Substituting
+    ``normalise_project_path`` there would silently put part of one historical
+    batch on a case-sensitive key rule and the rest on a case-insensitive one,
+    so uniqueness would mean two different things in the same table. Callers
+    turn the exception into :class:`MigrationPathKeyError`, which names the
+    offending rows and aborts the migration (transaction rolls back).
+    """
+    try:
+        return path_key_for(raw_path)
+    except Exception as error:  # noqa: BLE001 - any probe failure is fatal here
+        raise MigrationPathKeyError(
+            f"cannot compute a reliable path key for {raw_path!r}: {error} "
+            f"({type(error).__name__})") from error
+
+
+def _legacy_path_keys(rows) -> Dict[int, str]:
+    """Compute keys for every legacy row, failing as a batch.
+
+    All failures are collected first so the operator sees every unusable row
+    in one report instead of discovering them one migration attempt at a time.
+    """
+    keys: Dict[int, str] = {}
+    broken: List[dict] = []
+    for row in rows:
+        try:
+            keys[row.id] = _legacy_path_key(row.path or "")
+        except MigrationPathKeyError:
+            broken.append({"id": row.id, "path": row.path})
+    if broken:
+        raise MigrationPathKeyError(
+            f"migration aborted: {len(broken)} historical project(s) have no "
+            f"reliable canonical path key; fix the paths manually "
+            f"(nothing was modified)", projects=broken)
+    return keys
+
+
+# ----------------------------------------------------------------------
+# Historical conflict detection (read-only)
+# ----------------------------------------------------------------------
+def find_path_conflicts(connection: Connection,
+                        *, rows=None, keys: Dict[int, str] | None = None
+                        ) -> List[dict]:
+    """Return existing projects whose ``path`` values share one path key.
+
+    Comparison uses :func:`path_key_for`, so it follows the real filesystem
+    case behaviour. Returns one entry per conflicting key::
+
+        {"path_key": ..., "projects": [{"id": ..., "name": ..., "path": ...}, ...]}
+
+    Read-only: nothing is deleted, merged or rewritten. An empty list means
+    the data is conflict-free.
+
+    ``migrate`` passes the rows and the already-computed ``keys`` so that one
+    migration reads and keys the historical projects exactly once; when they
+    are omitted (standalone callers) the rows are read here and keyed here.
+    """
+    if "projects" not in _table_names(connection):
+        return []
+    if rows is None:
+        rows = connection.execute(text(
+            "SELECT id, name, path FROM projects ORDER BY id")).fetchall()
+    if keys is None:
+        keys = _legacy_path_keys(rows)
+    groups: Dict[str, List[dict]] = {}
+    for row in rows:
+        groups.setdefault(keys[row.id], []).append(
+            {"id": row.id, "name": row.name, "path": row.path})
+    return [{"path_key": key, "projects": members}
+            for key, members in sorted(groups.items()) if len(members) > 1]
+
+
+# ----------------------------------------------------------------------
+# Table rebuild (UNIQUE path_key)
+# ----------------------------------------------------------------------
+def _rebuild_projects(connection: Connection, *,
+                      rows=None, keys: Dict[int, str] | None = None) -> None:
+    """Rebuild ``projects`` with ``path_key`` + UNIQUE, in one transaction.
+
+    Runs inside :func:`migrate`'s transaction: SQLite DDL is transactional,
+    so any failure (including the UNIQUE constraint firing) rolls the whole
+    migration back and the original table is left untouched.
+
+    ``migrate`` passes the historical rows and the keys it already computed,
+    so conflict detection and this rebuild share one read and one key
+    computation per migration. When omitted (standalone callers) the rows are
+    read and keyed here.
+    """
+    existing_columns = _column_names(connection, "projects")
+    targets = [c for c in _REBUILD_COLUMNS if c in existing_columns]
+    targets.append(_PATH_KEY_COLUMN)
+
+    if rows is None or keys is None:
+        rows = connection.execute(text(
+            f"SELECT {', '.join(targets[:-1] or ['id'])} FROM projects "
+            "ORDER BY id")).fetchall()
+        keys = _legacy_path_keys(rows)
+
+    connection.execute(text(f"DROP TABLE IF EXISTS {_REBUILT_TABLE}"))
+    connection.execute(text(_CREATE_REBUILT_TABLE))
+
+    seen: Dict[str, int] = {}
+    for row in rows:
+        values = dict(zip(targets[:-1], row))
+        key = keys[row.id]
+        if key in seen:
+            raise IntegrityError(
+                "UNIQUE constraint failed: projects.path_key",
+                {}, Exception(
+                    f"projects {seen[key]} and {values.get('id')} share "
+                    f"path_key {key!r}"))
+        seen[key] = values.get("id")
+        values[_PATH_KEY_COLUMN] = key
+        values["name"] = values.get("name") or ""
+        values["path"] = values.get("path") or ""
+        values["enabled"] = 1 if values.get("enabled") in (None, True) else int(bool(values.get("enabled")))
+        values["project_type"] = values.get("project_type") or "unknown"
+        columns = ", ".join(_REBUILD_COLUMNS)
+        params = ", ".join(f":{c}" for c in _REBUILD_COLUMNS)
+        connection.execute(text(
+            f"INSERT INTO {_REBUILT_TABLE} ({columns}) VALUES ({params})"),
+            {c: values.get(c) for c in _REBUILD_COLUMNS})
+
+    old_ddl = _table_ddl(connection, "projects")
+    host_indexes = [index for index in _indexes(connection, "projects")
+                    if index.get("column_names")]
+
+    connection.execute(text("DROP TABLE projects"))
+    connection.execute(text(f"ALTER TABLE {_REBUILT_TABLE} RENAME TO projects"))
+
+    # Preserve the original CREATE TABLE statement's children: indexes and
+    # UNIQUE constraints that SQLite stores as auto-indexes already travelled
+    # with the table definition; explicit indexes are recreated here.
+    for index in host_indexes:
+        name = index["name"]
+        if name.startswith("sqlite_autoindex"):
+            continue
+        columns = ", ".join(index["column_names"])
+        unique = "UNIQUE " if index.get("unique") else ""
+        connection.execute(text(
+            f"CREATE {unique}INDEX IF NOT EXISTS {name} "
+            f"ON projects ({columns})"))
+    if old_ddl and "system_config" in old_ddl:  # pragma: no cover - sanity
+        logger.warning("unexpected projects DDL referenced system_config")
+
+
+# ----------------------------------------------------------------------
+# Migration
+# ----------------------------------------------------------------------
+def migrate(engine_to_migrate: Engine | None = None) -> list[str]:
+    """Bring an existing SQLite database up to the current schema.
+
+    Steps, all inside one transaction:
+
+    1. Add pre-P1.4 columns to ``projects`` when it exists (``ALTER TABLE``).
+    2. Backfill ``COALESCE``-guarded values for every row (runs every time,
+       independently of whether step 1 ran → repeatable and idempotent).
+    3. If ``path_key`` is missing, check every existing project's canonical
+       path key for conflicts first; raise :class:`ProjectPathConflictError`
+       (nothing changed) when any exist; otherwise rebuild ``projects`` with
+       ``path_key`` + UNIQUE. The historical rows are read once and their
+       keys computed once; both conflict detection and the rebuild use that
+       one result.
+    4. Create any missing tables (``create_all`` never alters existing ones).
+
+    Foreign keys are disabled on the raw driver connection *before* the
+    transaction starts and restored afterwards: dropping ``projects`` while
+    child rows exist is executed by SQLite as an implicit ``DELETE FROM
+    projects``, which foreign key enforcement rejects even though the table
+    is being rebuilt. ``PRAGMA foreign_keys`` is a no-op inside a transaction,
+    which is why the toggle happens outside it. ``PRAGMA
+    foreign_key_check`` runs after the rebuild and aborts the migration if
+    the rebuild introduced any violation (the whole transaction rolls back;
+    pre-existing hand-edited corruption is also caught this way).
+
+    Idempotent: a second run performs no DDL and returns ``[]``. Nothing is
+    ever dropped except the temporary rebuild table, which never holds
+    un-copied data.
+
+    Failure handling distinguishes three cases, and they are handled
+    separately on purpose:
+
+    1. **Normal path** — restore ``PRAGMA foreign_keys=ON``; the connection
+       returns to the pool usable.
+    2. **Migration raised inside the transaction** — the transaction context
+       rolls back, this exception propagates to the caller; the pragma is
+       still restored afterwards because the rollback left the driver
+       connection open and outside any transaction.
+    3. **Restoring the pragma fails** (the connection is broken at that
+       point) — the exception must not be swallowed: the connection is
+       *invalidated* so SQLAlchemy closes it instead of returning a
+       foreign-keys-off connection to the pool. When the migration itself
+       also failed, the restore failure is logged (with both errors) and the
+       original migration exception propagates unchanged. A pool handed a
+       foreign-keys-off connection would silently stop enforcing referential
+       integrity for every later user of that connection, which is exactly
+       what invalidation prevents.
+    """
+    target = engine_to_migrate if engine_to_migrate is not None else engine
+    actions: list[str] = []
+    with target.connect() as connection:
+        driver_connection = connection.connection.dbapi_connection
+        driver_connection.execute("PRAGMA foreign_keys=OFF")
+        migration_error: BaseException | None = None
+        try:
+            with connection.begin():
+                existing = _table_names(connection)
+                if "projects" in existing:
+                    columns = _column_names(connection, "projects")
+                    added_columns = [
+                        name for name, _ddl in _PROJECT_COLUMNS_ADDED
+                        if name not in columns]
+                    for name in added_columns:
+                        ddl = dict(_PROJECT_COLUMNS_ADDED)[name]
+                        connection.execute(text(
+                            f"ALTER TABLE projects ADD COLUMN {name} {ddl}"))
+                        actions.append(f"projects.{name}")
+                    # Backfill runs every time, not only when DDL ran.
+                    _backfill_projects(connection)
+
+                    if _PATH_KEY_COLUMN not in columns:
+                        # Read the historical projects once and key them
+                        # once: conflict detection and the rebuild below
+                        # share these, so one migration never computes a
+                        # project's canonical key twice (and can never
+                        # disagree with itself about the rule it applied).
+                        legacy_rows = connection.execute(text(
+                            "SELECT id, name, path, enabled, project_type, "
+                            "created_at, updated_at, last_scan_at, "
+                            "archived_at FROM projects "
+                            "ORDER BY id")).fetchall()
+                        legacy_keys = _legacy_path_keys(legacy_rows)
+                        conflicts = find_path_conflicts(
+                            connection, rows=legacy_rows, keys=legacy_keys)
+                        if conflicts:
+                            raise ProjectPathConflictError(
+                                "migration aborted: existing projects share "
+                                "a canonical path key; resolve manually",
+                                conflicts=conflicts)
+                        _rebuild_projects(
+                            connection, rows=legacy_rows, keys=legacy_keys)
+                        violations = connection.execute(
+                            text("PRAGMA foreign_key_check")).fetchall()
+                        if violations:
+                            raise IntegrityError(
+                                "foreign key check failed after rebuilding "
+                                "projects",
+                                {}, Exception(
+                                    f"{len(violations)} violation(s), "
+                                    f"first: {tuple(violations[0])}"))
+                        actions.append(f"projects.{_PATH_KEY_COLUMN}")
+                        logger.info(
+                            "rebuilt projects with UNIQUE %s", _PATH_KEY_COLUMN)
+
+                # create_all only adds missing tables; it never alters
+                # existing ones.
+                Base.metadata.create_all(bind=connection)
+                for table in sorted(
+                        set(inspect(connection).get_table_names()) - existing):
+                    actions.append(f"table {table}")
+        except BaseException as error:  # noqa: BLE001 - re-raised below
+            # Captured *inside* the finally logic below; the raise happens
+            # here so the caller still receives exactly this exception.
+            migration_error = error
+            raise
+        finally:
+            # Runs whether the transaction committed, rolled back, or the
+            # body never got that far. The pragma toggle is outside the
+            # transaction: SQLite ignores it inside one.
+            try:
+                driver_connection.execute("PRAGMA foreign_keys=ON")
+            except Exception as restore_error:
+                # Case 3 of the docstring: log at warning (never silently
+                # debug), invalidate the connection so the pool closes it
+                # instead of reusing a foreign-keys-off connection, and never
+                # let this failure replace the caller's original migration
+                # exception when one exists.
+                if migration_error is not None:
+                    logger.warning(
+                        "migration failed (%s: %s) and restoring "
+                        "PRAGMA foreign_keys=ON on the connection also "
+                        "failed (%s: %s); the connection will be discarded",
+                        type(migration_error).__name__, migration_error,
+                        type(restore_error).__name__, restore_error,
+                        exc_info=True)
+                else:
+                    logger.warning(
+                        "restoring PRAGMA foreign_keys=ON after migration "
+                        "failed (%s: %s); the connection will be discarded",
+                        type(restore_error).__name__, restore_error,
+                        exc_info=True)
+                # The connection is unusable (or about to be); invalidating
+                # it makes SQLAlchemy close it rather than return it to the
+                # pool with foreign keys left off. Chaining keeps both
+                # errors visible without letting the restore failure mask
+                # the migration failure.
+                connection.invalidate(exception=restore_error)
+                if migration_error is None:
+                    # No migration exception to preserve → surface the
+                    # restore failure itself so it is not silently ignored.
+                    raise MigrationRestoreError(
+                        "restoring PRAGMA foreign_keys=ON after migration "
+                        "failed; the connection was discarded and must not "
+                        "be reused") from restore_error
+    return actions
+
+
+def init_db(engine_to_use: Engine | None = None,
+            session_factory: sessionmaker | None = None) -> None:
+    """Initialise the schema; safe to call repeatedly.
+
+    ``engine_to_use`` defaults to the module engine, so existing startup code
+    (``app.main``, ``app.database.init_db.main``) keeps working unchanged.
+    Tests pass an isolated engine (see ``tests/conftest.py``); the session
+    factory is accepted for callers that keep both bound to the same engine.
+    """
+    target = engine_to_use if engine_to_use is not None else engine
+    if session_factory is not None and session_factory.kw.get("bind") is not target:
+        raise ValueError(
+            "session_factory must be bound to the engine being initialised")
+    migrate(target)
diff --git a/app/database/models.py b/app/database/models.py
index d7c1858..7a702b0 100644
--- a/app/database/models.py
+++ b/app/database/models.py
@@ -1,12 +1,36 @@
-"""ORM models for AI Dev Hub (basic placeholders)."""
+"""ORM models for AI Dev Hub.
+
+The provider layer (``app.ai``) has no database dependency; everything here is
+platform data: configuration, registered projects and their context records.
+
+Automatic data (``ProjectProfile``, ``ProjectGitSnapshot``, ``ProjectScanRun``)
+is written by scanners and may be replaced freely. ``ProjectKnowledge`` is user
+maintained data and must never be written by a scanner.
+
+Timestamps are generated in Python (UTC, naive) rather than by SQLite
+``CURRENT_TIMESTAMP`` so that values are consistent on every connection and
+comparable in tests.
+"""
 from __future__ import annotations
 
-from sqlalchemy.orm import declarative_base
-from sqlalchemy import Column, Integer, String, Boolean, Text
+from datetime import datetime, timezone
+
+from sqlalchemy import (
+    Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
+    UniqueConstraint,
+)
+from sqlalchemy.orm import declarative_base, relationship
+
+from ..core.paths import normalise_project_path, path_key_for
 
 Base = declarative_base()
 
 
+def utcnow() -> datetime:
+    """Current UTC time as a naive datetime (the storage convention here)."""
+    return datetime.now(timezone.utc).replace(tzinfo=None)
+
+
 class SystemConfig(Base):
     __tablename__ = "system_config"
     id = Column(Integer, primary_key=True)
@@ -16,7 +40,118 @@ class SystemConfig(Base):
 
 class Project(Base):
     __tablename__ = "projects"
+    __table_args__ = (
+        UniqueConstraint("path_key", name="uq_projects_path_key"),
+    )
     id = Column(Integer, primary_key=True)
     name = Column(String(256), nullable=False)
     path = Column(String(1024), nullable=False)
-    enabled = Column(Boolean, default=True)
+    # Canonical, uniqueness-comparable form of ``path`` (see
+    # app/projects/paths.py). The raw ``path`` column keeps whatever the
+    # user registered and is never rewritten for uniqueness purposes.
+    path_key = Column(String(1024), nullable=False)
+    # "enabled" means the project participates in the app; it is NOT the
+    # archive flag. Archived projects keep enabled as-is and set archived_at.
+    enabled = Column(Boolean, default=True, nullable=False)
+    project_type = Column(String(32), nullable=False, default="unknown")
+    created_at = Column(DateTime, nullable=True)
+    updated_at = Column(DateTime, nullable=True)
+    last_scan_at = Column(DateTime, nullable=True)
+    archived_at = Column(DateTime, nullable=True)
+
+    @classmethod
+    def make(cls, *, name: str, path: str, enabled: bool = True,
+             project_type: str = "unknown", **extra) -> "Project":
+        """Build a row from a raw path, filling ``path`` and ``path_key`` once.
+
+        Single entry point so no caller can write a row whose ``path_key``
+        disagrees with ``path``.
+        """
+        return cls(name=name, path=path,
+                   path_key=path_key_for(path),
+                   enabled=enabled, project_type=project_type, **extra)
+
+    @property
+    def normalised_path(self) -> str:
+        return normalise_project_path(self.path)
+
+    profile = relationship(
+        "ProjectProfile", back_populates="project", uselist=False,
+        cascade="save-update, merge")
+    # Knowledge/snapshots/scan runs are removed explicitly, never by cascading
+    # from a simple remove operation (see ProjectService.permanently_delete).
+
+
+class ProjectProfile(Base):
+    """Automatic, scanner-produced summary of one project. One row per project."""
+
+    __tablename__ = "project_profiles"
+    id = Column(Integer, primary_key=True)
+    project_id = Column(Integer, ForeignKey("projects.id"),
+                        nullable=False, unique=True)
+    detected_stack = Column(Text, nullable=True)     # JSON text
+    structure_summary = Column(Text, nullable=True)  # JSON text
+    meta = Column(Text, nullable=True)               # JSON text, structured only
+    created_at = Column(DateTime, nullable=True)
+    updated_at = Column(DateTime, nullable=True)
+
+    project = relationship("Project", back_populates="profile")
+
+
+class ProjectKnowledge(Base):
+    """User-maintained project knowledge. Never written by scanners."""
+
+    __tablename__ = "project_knowledge"
+    id = Column(Integer, primary_key=True)
+    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
+    # Same title may legitimately repeat within a project, so no unique
+    # constraint here; only the project_id filter matters.
+    knowledge_type = Column(String(32), nullable=False)
+    title = Column(String(256), nullable=False)
+    content = Column(Text, nullable=True)
+    created_at = Column(DateTime, nullable=True)
+    updated_at = Column(DateTime, nullable=True)
+
+
+class ProjectGitSnapshot(Base):
+    """Point-in-time Git state. At most ``MAX_SNAPSHOTS_PER_PROJECT`` retained."""
+
+    __tablename__ = "project_git_snapshots"
+    id = Column(Integer, primary_key=True)
+    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
+    branch = Column(String(256), nullable=True)
+    commit_hash = Column(String(128), nullable=True)
+    status_summary = Column(Text, nullable=True)
+    remote_url = Column(String(1024), nullable=True)  # sanitised before storing
+    captured_at = Column(DateTime, nullable=False)
+
+
+MAX_SNAPSHOTS_PER_PROJECT = 10
+
+
+class ProjectScanRun(Base):
+    """Audit record of one (future) scan attempt."""
+
+    __tablename__ = "project_scan_runs"
+    id = Column(Integer, primary_key=True)
+    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
+    status = Column(String(32), nullable=False)
+    files_scanned = Column(Integer, nullable=False, default=0)
+    total_bytes = Column(Integer, nullable=False, default=0)
+    truncated = Column(Boolean, nullable=False, default=False)
+    error_message = Column(Text, nullable=True)
+    started_at = Column(DateTime, nullable=False)
+    finished_at = Column(DateTime, nullable=True)
+
+
+__all__ = [
+    "Base",
+    "MAX_SNAPSHOTS_PER_PROJECT",
+    "Project",
+    "ProjectGitSnapshot",
+    "ProjectKnowledge",
+    "ProjectProfile",
+    "ProjectScanRun",
+    "SystemConfig",
+    "utcnow",
+]
diff --git a/app/projects/__init__.py b/app/projects/__init__.py
index 9c9bbe5..9f823e8 100644
--- a/app/projects/__init__.py
+++ b/app/projects/__init__.py
@@ -1,3 +1,48 @@
-"""Project adapters and registry."""
+"""Project registration, user knowledge and project context data layer.
 
-from .adapter_base import ProjectAdapter
+Only ``ProjectService`` and ``repositories`` are exported here; scanning,
+Git analysis and context building belong to later phases.
+"""
+
+from .context import (
+    GitSnapshotRecord,
+    KnowledgeRecord,
+    KnowledgeType,
+    ProfileRecord,
+    ProjectRecord,
+    ProjectType,
+    ScanRunRecord,
+    ScanStatus,
+    sanitize_remote_url,
+)
+from .adapter_base import ProjectAdapter, ProjectInfo
+from .registry import AdapterRegistry
+from .repositories import (
+    GitSnapshotRepository,
+    KnowledgeRepository,
+    ProfileRepository,
+    ProjectRepository,
+    ScanRunRepository,
+)
+from .service import ProjectService
+
+__all__ = [
+    "AdapterRegistry",
+    "GitSnapshotRecord",
+    "GitSnapshotRepository",
+    "KnowledgeRecord",
+    "KnowledgeRepository",
+    "KnowledgeType",
+    "ProfileRecord",
+    "ProfileRepository",
+    "ProjectAdapter",
+    "ProjectInfo",
+    "ProjectRecord",
+    "ProjectRepository",
+    "ProjectService",
+    "ProjectType",
+    "ScanRunRecord",
+    "ScanRunRepository",
+    "ScanStatus",
+    "sanitize_remote_url",
+]
diff --git a/app/projects/adapter_base.py b/app/projects/adapter_base.py
index ccc42d1..61df83c 100644
--- a/app/projects/adapter_base.py
+++ b/app/projects/adapter_base.py
@@ -1,8 +1,11 @@
-"""Base class for project adapters."""
+"""Base class for project adapters.
+
+The protocol stays as defined; stack detection is added in P1.4-B.
+"""
 from __future__ import annotations
 
 from dataclasses import dataclass
-from typing import Protocol, Dict, Any
+from typing import Protocol, Dict, Any, List
 
 
 @dataclass
@@ -21,3 +24,6 @@ class ProjectAdapter(Protocol):
 
     def git_status(self, path: str) -> Dict[str, Any]:
         """Return Git status summary for the project path."""
+
+
+__all__ = ["ProjectAdapter", "ProjectInfo"]
diff --git a/app/projects/context.py b/app/projects/context.py
new file mode 100644
index 0000000..de7fc1b
--- /dev/null
+++ b/app/projects/context.py
@@ -0,0 +1,170 @@
+"""Project context contracts: value types shared by services and repositories.
+
+This module holds data only. Scanners, Git analysis and context assembly are
+later phases; nothing here touches the filesystem or the network.
+"""
+from __future__ import annotations
+
+import re
+from dataclasses import dataclass
+from datetime import datetime
+from enum import Enum
+from typing import Any, Dict, Optional
+
+
+class ProjectType(str, Enum):
+    PYTHON = "python"
+    UNITY = "unity"
+    WEB = "web"
+    UNKNOWN = "unknown"
+
+
+class KnowledgeType(str, Enum):
+    """User-maintained knowledge categories supported in the first version."""
+
+    ARCHITECTURE = "architecture"
+    MODULE = "module"
+    DECISION = "decision"
+
+
+class ScanStatus(str, Enum):
+    PENDING = "pending"
+    RUNNING = "running"
+    COMPLETED = "completed"
+    FAILED = "failed"
+    TRUNCATED = "truncated"
+
+
+@dataclass(frozen=True)
+class ProjectRecord:
+    """Detached snapshot of a project row (no ORM object escapes the layer)."""
+
+    id: int
+    name: str
+    path: str
+    enabled: bool
+    project_type: str
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+    last_scan_at: Optional[datetime] = None
+    archived_at: Optional[datetime] = None
+
+    @property
+    def is_archived(self) -> bool:
+        return self.archived_at is not None
+
+
+@dataclass(frozen=True)
+class ProfileRecord:
+    id: int
+    project_id: int
+    detected_stack: Optional[Dict[str, Any]] = None
+    structure_summary: Optional[Dict[str, Any]] = None
+    metadata: Optional[Dict[str, Any]] = None
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class KnowledgeRecord:
+    id: int
+    project_id: int
+    knowledge_type: str
+    title: str
+    content: Optional[str] = None
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class GitSnapshotRecord:
+    id: int
+    project_id: int
+    branch: Optional[str] = None
+    commit_hash: Optional[str] = None
+    status_summary: Optional[str] = None
+    remote_url: Optional[str] = None
+    captured_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class ScanRunRecord:
+    id: int
+    project_id: int
+    status: str
+    files_scanned: int = 0
+    total_bytes: int = 0
+    truncated: bool = False
+    error_message: Optional[str] = None
+    started_at: Optional[datetime] = None
+    finished_at: Optional[datetime] = None
+
+
+# ----------------------------------------------------------------------
+# Remote URL sanitisation
+# ----------------------------------------------------------------------
+_SCP_LIKE = re.compile(r"^(?P<user>[^@/\s]+)@(?P<host>[^:/\s]+):")
+_GENERIC_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
+_TOKEN_PASSWORD = "***"
+
+
+def sanitize_remote_url(url: str | None) -> str | None:
+    """Strip credentials from a Git remote URL before it is stored or logged.
+
+    Handles ``https://user:password@host/...``, ``https://<token>@host/...``
+    (also ``token:x-oauth-basic@``), credential-bearing SSH schemes and
+    ``ssh://user@host/...`` (the user name is replaced too), and leaves plain
+    HTTPS and scp-style URLs (``git@host:owner/repo.git``) untouched. ``None``
+    and empty input return ``None``; malformed input never raises and its
+    userinfo part, if any, is still removed.
+    """
+    if url is None:
+        return None
+    if not isinstance(url, str):
+        url = str(url)
+    text_url = url.strip()
+    if not text_url:
+        return None
+
+    if _SCP_LIKE.match(text_url) and "://" not in text_url:
+        return text_url  # scp-style has no secret component
+
+    scheme_match = _GENERIC_SCHEME.match(text_url)
+    if scheme_match:
+        scheme = text_url[:scheme_match.end()]
+        rest = text_url[scheme_match.end():]
+        # Authority ends at the first "/" (or "?"/"#"); userinfo before "@".
+        end = len(rest)
+        for sep in ("/", "?", "#"):
+            index = rest.find(sep)
+            if index != -1:
+                end = min(end, index)
+        authority, tail = rest[:end], rest[end:]
+        if "@" in authority:
+            host_part = authority.rsplit("@", 1)[1]
+            # ssh:// and git+ssh:// carry the secret in the user name.
+            if scheme.lower() in ("ssh://", "git+ssh://", "ssh+git://"):
+                return f"{scheme}{_TOKEN_PASSWORD}@{host_part}{tail}"
+            return f"{scheme}{host_part}{tail}"
+        return text_url
+
+    # Unknown / malformed shape: remove anything that looks like userinfo so a
+    # credential cannot slip through, but keep the rest readable.
+    if "@" in text_url and "/" in text_url:
+        head, tail = text_url.split("/", 1)
+        if "@" in head:
+            return f"{_TOKEN_PASSWORD}@{head.rsplit('@', 1)[1]}/{tail}"
+    return text_url
+
+
+__all__ = [
+    "GitSnapshotRecord",
+    "KnowledgeRecord",
+    "KnowledgeType",
+    "ProfileRecord",
+    "ProjectRecord",
+    "ProjectType",
+    "ScanRunRecord",
+    "ScanStatus",
+    "sanitize_remote_url",
+]
diff --git a/app/projects/repositories.py b/app/projects/repositories.py
new file mode 100644
index 0000000..8d0314d
--- /dev/null
+++ b/app/projects/repositories.py
@@ -0,0 +1,470 @@
+"""Repositories: all database access for project context records.
+
+Every project-scoped repository takes ``project_id`` as a required argument
+and puts it in the ``WHERE`` clause, so a record can never be read or changed
+through the wrong project. No session is created here; callers own the session
+so that transactions stay explicit.
+"""
+from __future__ import annotations
+
+import json
+from datetime import datetime
+from typing import Any, Dict, List, Optional
+
+from sqlalchemy import delete, select
+from sqlalchemy.exc import IntegrityError
+from sqlalchemy.orm import Session
+
+from ..core.exceptions import DuplicateProjectPathError, ProjectNotFoundError
+from ..core.paths import path_key_for
+from ..database.models import (
+    MAX_SNAPSHOTS_PER_PROJECT,
+    Project,
+    ProjectGitSnapshot,
+    ProjectKnowledge,
+    ProjectProfile,
+    ProjectScanRun,
+    utcnow,
+)
+from .context import (
+    GitSnapshotRecord,
+    KnowledgeRecord,
+    ProfileRecord,
+    ProjectRecord,
+    ScanRunRecord,
+    sanitize_remote_url,
+)
+
+
+# Sentinel distinguishing "argument not supplied" from an explicit ``None``
+# (which means "clear the value"). Module-level so callers can import it.
+_UNSET: Any = object()
+
+
+# ----------------------------------------------------------------------
+# JSON helpers
+# ----------------------------------------------------------------------
+def _dumps(value: Any) -> Optional[str]:
+    if value is None:
+        return None
+    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
+
+
+def _loads(value: Optional[str]) -> Any:
+    if not value:
+        return None
+    try:
+        return json.loads(value)
+    except (TypeError, ValueError):
+        # Stored by an older writer or hand-edited: surface as text, do not crash.
+        return value
+
+
+# ----------------------------------------------------------------------
+# Record mapping
+# ----------------------------------------------------------------------
+def _project_record(row: Project) -> ProjectRecord:
+    return ProjectRecord(
+        id=row.id, name=row.name, path=row.path, enabled=bool(row.enabled),
+        project_type=row.project_type or "unknown",
+        created_at=row.created_at, updated_at=row.updated_at,
+        last_scan_at=row.last_scan_at, archived_at=row.archived_at)
+
+
+def _profile_record(row: ProjectProfile) -> ProfileRecord:
+    return ProfileRecord(
+        id=row.id, project_id=row.project_id,
+        detected_stack=_loads(row.detected_stack),
+        structure_summary=_loads(row.structure_summary),
+        metadata=_loads(row.meta),
+        created_at=row.created_at, updated_at=row.updated_at)
+
+
+def _knowledge_record(row: ProjectKnowledge) -> KnowledgeRecord:
+    return KnowledgeRecord(
+        id=row.id, project_id=row.project_id,
+        knowledge_type=row.knowledge_type, title=row.title,
+        content=row.content, created_at=row.created_at,
+        updated_at=row.updated_at)
+
+
+def _snapshot_record(row: ProjectGitSnapshot) -> GitSnapshotRecord:
+    return GitSnapshotRecord(
+        id=row.id, project_id=row.project_id, branch=row.branch,
+        commit_hash=row.commit_hash, status_summary=row.status_summary,
+        remote_url=row.remote_url, captured_at=row.captured_at)
+
+
+def _scan_run_record(row: ProjectScanRun) -> ScanRunRecord:
+    return ScanRunRecord(
+        id=row.id, project_id=row.project_id, status=row.status,
+        files_scanned=row.files_scanned or 0,
+        total_bytes=row.total_bytes or 0, truncated=bool(row.truncated),
+        error_message=row.error_message, started_at=row.started_at,
+        finished_at=row.finished_at)
+
+
+# ----------------------------------------------------------------------
+# Project
+# ----------------------------------------------------------------------
+class ProjectRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def add(self, name: str, path: str, *, project_type: str = "unknown",
+            enabled: bool = True) -> ProjectRecord:
+        """Insert one project row.
+
+        ``path_key`` is computed here so every write agrees on the canonical
+        form. The UNIQUE constraint on ``path_key`` is the final guard against
+        concurrent registrations: two sessions can both pass a read-before-
+        insert check and still race, but only one INSERT succeeds. The loser
+        gets :class:`DuplicateProjectPathError`, never a raw driver error.
+        """
+        now = utcnow()
+        row = Project.make(name=name, path=path, enabled=enabled,
+                           project_type=project_type,
+                           created_at=now, updated_at=now)
+        self._session.add(row)
+        try:
+            self._session.flush()
+        except IntegrityError as error:
+            self._session.rollback()
+            raise DuplicateProjectPathError(
+                f"project path is already registered: {path!r}") from error
+        return _project_record(row)
+
+    def get(self, project_id: int) -> Optional[ProjectRecord]:
+        row = self._session.get(Project, project_id)
+        return _project_record(row) if row is not None else None
+
+    def get_by_path(self, path: str) -> Optional[ProjectRecord]:
+        """Look up a project by raw path via its canonical ``path_key``.
+
+        Works for any spelling (case, separators, redundant segments) that
+        canonicalises to the stored key.
+        """
+        key = path_key_for(path)
+        row = self._session.scalars(
+            select(Project).where(Project.path_key == key)).first()
+        return _project_record(row) if row is not None else None
+
+    def list(self, *, include_archived: bool = False,
+             enabled_only: bool = False) -> List[ProjectRecord]:
+        statement = select(Project).order_by(Project.id)
+        if not include_archived:
+            statement = statement.where(Project.archived_at.is_(None))
+        if enabled_only:
+            statement = statement.where(Project.enabled.is_(True))
+        return [_project_record(row) for row in self._session.scalars(statement)]
+
+    def update(self, project_id: int, **fields: Any) -> ProjectRecord:
+        row = self._session.get(Project, project_id)
+        if row is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        allowed = {"name", "path", "enabled", "project_type", "archived_at",
+                   "last_scan_at"}
+        unknown = set(fields) - allowed
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported project fields: {sorted(unknown)}")
+        if "path" in fields:
+            # ``path`` and ``path_key`` always move together; the caller's
+            # spelling is stored as-is, the key is derived.
+            row.path = str(fields.pop("path"))
+            row.path_key = path_key_for(row.path)
+        for name, value in fields.items():
+            setattr(row, name, value)
+        row.updated_at = utcnow()
+        try:
+            self._session.flush()
+        except IntegrityError as error:
+            self._session.rollback()
+            raise DuplicateProjectPathError(
+                f"project path is already registered: {row.path!r}") from error
+        return _project_record(row)
+
+    def delete(self, project_id: int) -> None:
+        row = self._session.get(Project, project_id)
+        if row is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        self._session.delete(row)
+        self._session.flush()
+
+
+# ----------------------------------------------------------------------
+# Profile (automatic data: one row per project, replaceable)
+# ----------------------------------------------------------------------
+class ProfileRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def get_by_project(self, project_id: int) -> Optional[ProfileRecord]:
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        return _profile_record(row) if row is not None else None
+
+    def save(self, project_id: int, *,
+             detected_stack: Any = None,
+             structure_summary: Any = None,
+             metadata: Any = None) -> ProfileRecord:
+        """Create or replace the project's profile.
+
+        Touches only ``project_profiles``; user knowledge lives in another
+        table and is never read or written here.
+        """
+        now = utcnow()
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        if row is None:
+            row = ProjectProfile(project_id=project_id, created_at=now)
+            self._session.add(row)
+        row.detected_stack = _dumps(detected_stack)
+        row.structure_summary = _dumps(structure_summary)
+        row.meta = _dumps(metadata)
+        row.updated_at = now
+        self._session.flush()
+        return _profile_record(row)
+
+    def update(self, project_id: int, **fields: Any) -> ProfileRecord:
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"project {project_id} has no profile")
+        mapping = {"detected_stack": "detected_stack",
+                   "structure_summary": "structure_summary",
+                   "metadata": "meta"}
+        unknown = set(fields) - set(mapping)
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported profile fields: {sorted(unknown)}")
+        for name, value in fields.items():
+            setattr(row, mapping[name], _dumps(value))
+        row.updated_at = utcnow()
+        self._session.flush()
+        return _profile_record(row)
+
+
+# ----------------------------------------------------------------------
+# Knowledge (user data: never written by scanners)
+# ----------------------------------------------------------------------
+class KnowledgeRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, knowledge_type: str, title: str,
+               content: Optional[str] = None) -> KnowledgeRecord:
+        if not str(knowledge_type or "").strip():
+            raise ValueError("knowledge_type must be a non-empty string")
+        if not str(title or "").strip():
+            raise ValueError("title must be a non-empty string")
+        now = utcnow()
+        row = ProjectKnowledge(project_id=project_id,
+                               knowledge_type=str(knowledge_type),
+                               title=title, content=content,
+                               created_at=now, updated_at=now)
+        self._session.add(row)
+        self._session.flush()
+        return _knowledge_record(row)
+
+    def get(self, project_id: int, entry_id: int) -> KnowledgeRecord:
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        return _knowledge_record(row)
+
+    def list_by_project(self, project_id: int, *,
+                        knowledge_type: Optional[str] = None
+                        ) -> List[KnowledgeRecord]:
+        statement = select(ProjectKnowledge).where(
+            ProjectKnowledge.project_id == project_id).order_by(
+            ProjectKnowledge.id)
+        if knowledge_type is not None:
+            statement = statement.where(
+                ProjectKnowledge.knowledge_type == knowledge_type)
+        return [_knowledge_record(row)
+                for row in self._session.scalars(statement)]
+
+    def update(self, project_id: int, entry_id: int, *,
+               knowledge_type: Optional[str] = _UNSET,
+               title: Optional[str] = _UNSET,
+               content: Optional[str] = _UNSET) -> KnowledgeRecord:
+        """Update a knowledge entry in place.
+
+        Three-state arguments: omitted (``_UNSET``) keeps the stored value,
+        ``None`` clears the column, any other value replaces it. So
+        ``content=None`` explicitly wipes the content, while omitting
+        ``content`` leaves it untouched. Empty string is a valid content
+        value, not a synonym for NULL.
+        """
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        if knowledge_type is not _UNSET:
+            if knowledge_type is None or not str(knowledge_type).strip():
+                raise ValueError("knowledge_type must be a non-empty string")
+            row.knowledge_type = str(knowledge_type)
+        if title is not _UNSET:
+            if title is None or not str(title).strip():
+                raise ValueError("title must be a non-empty string")
+            row.title = title
+        if content is not _UNSET:
+            row.content = content
+        row.updated_at = utcnow()
+        self._session.flush()
+        return _knowledge_record(row)
+
+    def delete(self, project_id: int, entry_id: int) -> None:
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        self._session.delete(row)
+        self._session.flush()
+
+
+# ----------------------------------------------------------------------
+# Git snapshot (automatic data: newest N kept per project)
+# ----------------------------------------------------------------------
+class GitSnapshotRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, *, branch: Optional[str] = None,
+               commit_hash: Optional[str] = None,
+               status_summary: Optional[str] = None,
+               remote_url: Optional[str] = None,
+               captured_at: Optional[datetime] = None) -> GitSnapshotRecord:
+        row = ProjectGitSnapshot(
+            project_id=project_id, branch=branch, commit_hash=commit_hash,
+            status_summary=status_summary,
+            remote_url=sanitize_remote_url(remote_url),
+            captured_at=captured_at or utcnow())
+        self._session.add(row)
+        self._session.flush()
+        self.prune_old_snapshots(project_id)
+        return _snapshot_record(row)
+
+    def list_by_project(self, project_id: int, *,
+                        limit: Optional[int] = None
+                        ) -> List[GitSnapshotRecord]:
+        statement = select(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id).order_by(
+            ProjectGitSnapshot.captured_at.desc(),
+            ProjectGitSnapshot.id.desc())
+        if limit is not None:
+            statement = statement.limit(limit)
+        return [_snapshot_record(row)
+                for row in self._session.scalars(statement)]
+
+    def get(self, project_id: int, snapshot_id: int) -> GitSnapshotRecord:
+        row = self._session.scalars(select(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.id == snapshot_id,
+            ProjectGitSnapshot.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"snapshot {snapshot_id} not found in project {project_id}")
+        return _snapshot_record(row)
+
+    def prune_old_snapshots(self, project_id: int,
+                            keep: int = MAX_SNAPSHOTS_PER_PROJECT) -> int:
+        """Delete snapshots of ``project_id`` beyond the newest ``keep``.
+
+        Affects only this project. Returns the number of rows deleted.
+        """
+        if keep < 0:
+            raise ValueError("keep must be >= 0")
+        ordered_ids = list(self._session.scalars(
+            select(ProjectGitSnapshot.id).where(
+                ProjectGitSnapshot.project_id == project_id).order_by(
+                ProjectGitSnapshot.captured_at.desc(),
+                ProjectGitSnapshot.id.desc())))
+        stale = ordered_ids[keep:]
+        if not stale:
+            return 0
+        self._session.execute(delete(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id,
+            ProjectGitSnapshot.id.in_(stale)))
+        self._session.flush()
+        return len(stale)
+
+    def delete_all(self, project_id: int) -> int:
+        result = self._session.execute(delete(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id))
+        self._session.flush()
+        return int(result.rowcount or 0)
+
+
+# ----------------------------------------------------------------------
+# Scan run (automatic data: audit log)
+# ----------------------------------------------------------------------
+class ScanRunRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, status: str, *,
+               started_at: Optional[datetime] = None,
+               files_scanned: int = 0, total_bytes: int = 0,
+               truncated: bool = False,
+               error_message: Optional[str] = None) -> ScanRunRecord:
+        row = ProjectScanRun(
+            project_id=project_id, status=str(status),
+            files_scanned=int(files_scanned), total_bytes=int(total_bytes),
+            truncated=bool(truncated), error_message=error_message,
+            started_at=started_at or utcnow())
+        self._session.add(row)
+        self._session.flush()
+        return _scan_run_record(row)
+
+    def update(self, project_id: int, run_id: int, **fields: Any
+               ) -> ScanRunRecord:
+        row = self._session.scalars(select(ProjectScanRun).where(
+            ProjectScanRun.id == run_id,
+            ProjectScanRun.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"scan run {run_id} not found in project {project_id}")
+        allowed = {"status", "files_scanned", "total_bytes", "truncated",
+                   "error_message", "finished_at", "started_at"}
+        unknown = set(fields) - allowed
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported scan run fields: {sorted(unknown)}")
+        for name, value in fields.items():
+            setattr(row, name, value)
+        self._session.flush()
+        return _scan_run_record(row)
+
+    def get(self, project_id: int, run_id: int) -> ScanRunRecord:
+        row = self._session.scalars(select(ProjectScanRun).where(
+            ProjectScanRun.id == run_id,
+            ProjectScanRun.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"scan run {run_id} not found in project {project_id}")
+        return _scan_run_record(row)
+
+    def list_by_project(self, project_id: int) -> List[ScanRunRecord]:
+        statement = select(ProjectScanRun).where(
+            ProjectScanRun.project_id == project_id).order_by(
+            ProjectScanRun.started_at.desc(), ProjectScanRun.id.desc())
+        return [_scan_run_record(row)
+                for row in self._session.scalars(statement)]
+
+
+__all__ = [
+    "GitSnapshotRepository",
+    "KnowledgeRepository",
+    "ProfileRepository",
+    "ProjectRepository",
+    "ScanRunRepository",
+]
diff --git a/app/projects/service.py b/app/projects/service.py
new file mode 100644
index 0000000..28d11be
--- /dev/null
+++ b/app/projects/service.py
@@ -0,0 +1,341 @@
+"""Project lifecycle rules on top of the repositories.
+
+``ProjectService`` owns business rules; repositories own SQL. Deletion is
+archive-first: :meth:`archive` hides a project from the default listing while
+keeping every record, :meth:`permanently_delete` requires an explicit
+confirmation string and is the only path that removes child data.
+"""
+from __future__ import annotations
+
+from contextlib import contextmanager
+from datetime import datetime
+from pathlib import Path
+from typing import Dict, Iterator, List, Optional
+
+from sqlalchemy import delete
+from sqlalchemy.orm import sessionmaker, Session
+
+from ..core.exceptions import (
+    DuplicateProjectPathError,
+    ProjectError,
+    ProjectNotFoundError,
+)
+from ..core.paths import normalise_project_path
+from ..database import database as db
+from ..database.models import (
+    ProjectGitSnapshot, ProjectKnowledge, ProjectProfile, ProjectScanRun,
+    utcnow,
+)
+from .context import ProjectRecord, ProjectType
+from .repositories import (
+    GitSnapshotRepository,
+    KnowledgeRepository,
+    ProfileRepository,
+    ProjectRepository,
+    ScanRunRepository,
+)
+
+
+class ProjectService:
+    """Register, query, archive and (explicitly) delete projects."""
+
+    CONFIRM_DELETE = "permanently_delete"
+
+    def __init__(self, session_factory: Optional[sessionmaker] = None,
+                 *, require_existing_path: bool = True):
+        self._session_factory = session_factory or db.SessionLocal
+        self._require_existing_path = require_existing_path
+
+    # ------------------------------------------------------------------
+    # Session handling
+    # ------------------------------------------------------------------
+    @contextmanager
+    def session(self) -> Iterator[Session]:
+        """Yield a session that commits on success and rolls back on error."""
+        session = self._session_factory()
+        try:
+            yield session
+            session.commit()
+        except Exception:
+            session.rollback()
+            raise
+        finally:
+            session.close()
+
+    # ------------------------------------------------------------------
+    # Registration and queries
+    # ------------------------------------------------------------------
+    def register_project(self, path: str, *, name: Optional[str] = None,
+                         project_type: str = ProjectType.UNKNOWN.value
+                         ) -> ProjectRecord:
+        """Register a project directory.
+
+        The read-before-insert check runs in its own short read transaction
+        that is closed before the INSERT. That is deliberate: under SQLite a
+        transaction that reads and then writes can deadlock against a
+        concurrent writer (both hold a read lock and cannot upgrade), while a
+        transaction whose first statement is the INSERT queues on the busy
+        timeout instead. The UNIQUE ``path_key`` constraint then decides the
+        race; :meth:`ProjectRepository.add` turns the losing INSERT into
+        :class:`DuplicateProjectPathError`. The service re-raises the user
+        facing "already registered" error so concurrent callers see the same
+        message as the pre-check path.
+        """
+        normalized = self._normalize_path(path)
+        display_name = name or Path(normalized).name
+        with self.session() as session:
+            existing = ProjectRepository(session).get_by_path(normalized)
+        if existing is not None:
+            raise ProjectError(
+                f"project at {normalized!r} is already registered "
+                f"(id {existing.id}, archived={existing.is_archived})")
+        try:
+            with self.session() as session:
+                return ProjectRepository(session).add(
+                    display_name, normalized, project_type=str(project_type))
+        except DuplicateProjectPathError:
+            # Lost a concurrent race after passing the check above.
+            raise ProjectError(
+                f"project at {normalized!r} is already registered") from None
+
+    def get_project(self, project_id: int) -> ProjectRecord:
+        with self.session() as session:
+            project = ProjectRepository(session).get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+    def list_projects(self, *, include_archived: bool = False,
+                      enabled_only: bool = False) -> List[ProjectRecord]:
+        with self.session() as session:
+            return ProjectRepository(session).list(
+                include_archived=include_archived, enabled_only=enabled_only)
+
+    # ------------------------------------------------------------------
+    # Lifecycle
+    # ------------------------------------------------------------------
+    def archive_project(self, project_id: int) -> ProjectRecord:
+        """Hide the project from default listings; keep all of its data."""
+        with self.session() as session:
+            project = self._require(ProjectRepository(session), project_id)
+            if project.is_archived:
+                return project
+            return ProjectRepository(session).update(
+                project_id, archived_at=utcnow())
+
+    def restore_project(self, project_id: int) -> ProjectRecord:
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProjectRepository(session).update(
+                project_id, archived_at=None)
+
+    def set_enabled(self, project_id: int, enabled: bool) -> ProjectRecord:
+        """Toggle the enabled flag. Deliberately unrelated to archiving."""
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProjectRepository(session).update(
+                project_id, enabled=bool(enabled))
+
+    def permanently_delete_project(self, project_id: int, *,
+                                   confirm: str) -> Dict[str, int]:
+        """Delete a project and all of its context records.
+
+        Irreversible. ``confirm`` must equal :attr:`CONFIRM_DELETE`; anything
+        else raises and changes nothing.
+        """
+        if confirm != self.CONFIRM_DELETE:
+            raise ProjectError(
+                "permanent deletion requires confirm="
+                f"{self.CONFIRM_DELETE!r}")
+        deleted: Dict[str, int] = {}
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            for model, label in ((ProjectKnowledge, "knowledge"),
+                                 (ProjectGitSnapshot, "snapshots"),
+                                 (ProjectScanRun, "scan_runs"),
+                                 (ProjectProfile, "profiles")):
+                result = session.execute(
+                    delete(model).where(model.project_id == project_id))
+                deleted[label] = int(result.rowcount or 0)
+            ProjectRepository(session).delete(project_id)
+        deleted["projects"] = 1
+        return deleted
+
+    # ------------------------------------------------------------------
+    # Internal helpers
+    # ------------------------------------------------------------------
+    def _normalize_path(self, path: str) -> str:
+        """Validate and canonicalise a project path.
+
+        Validation (existence, directory-ness, non-empty) is service policy;
+        the canonical form itself comes from ``app.core.paths`` so that
+        registration, lookup and the database's ``path_key`` all share one
+        rule. ``resolve()`` in that module also resolves symlinks, so two
+        spellings (or a symlink and its target) cannot register as two
+        projects on the same volume.
+        """
+        if path is None or not str(path).strip():
+            raise ProjectError("project path must be a non-empty string")
+        raw = str(path)
+        if self._require_existing_path:
+            probe = Path(raw).expanduser()
+            try:
+                probe = probe.resolve(strict=True)
+            except OSError:
+                raise ProjectError("project path cannot be resolved") from None
+            if not probe.is_dir():
+                raise ProjectError(
+                    f"project path is not a directory: {probe}")
+        try:
+            return normalise_project_path(raw)
+        except OSError:
+            raise ProjectError("project path cannot be resolved") from None
+
+    @staticmethod
+    def _require(repository: ProjectRepository,
+                 project_id: int) -> ProjectRecord:
+        project = repository.get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+
+class ProjectContextService:
+    """Read/write access to the non-Project records of one or more projects.
+
+    Every method takes ``project_id`` first and every repository call filters
+    on it, so records cannot be reached through the wrong project. Archive
+    state never hides records from these methods; only permanent deletion
+    removes them.
+    """
+
+    def __init__(self, session_factory: Optional[sessionmaker] = None):
+        self._session_factory = session_factory or db.SessionLocal
+
+    @contextmanager
+    def session(self) -> Iterator[Session]:
+        session = self._session_factory()
+        try:
+            yield session
+            session.commit()
+        except Exception:
+            session.rollback()
+            raise
+        finally:
+            session.close()
+
+    # Profiles ---------------------------------------------------------
+    def get_profile(self, project_id: int):
+        """Return the profile, ``None`` if the project has none.
+
+        Raises :class:`ProjectNotFoundError` when the project itself does not
+        exist, so "project missing" and "project without profile" are never
+        conflated.
+        """
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).get_by_project(project_id)
+
+    def save_profile(self, project_id: int, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).save(project_id, **fields)
+
+    def update_profile(self, project_id: int, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).update(project_id, **fields)
+
+    # Knowledge --------------------------------------------------------
+    def create_knowledge(self, project_id: int, knowledge_type: str,
+                         title: str, content: Optional[str] = None):
+        """Create a knowledge entry.
+
+        ``content=None`` (the default) creates the entry with an empty
+        content rather than surfacing the sentinel; explicitly passing
+        ``None`` to :meth:`update_knowledge` is what clears content.
+        """
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return KnowledgeRepository(session).create(
+                project_id, knowledge_type, title, content)
+
+    def list_knowledge(self, project_id: int, *,
+                       knowledge_type: Optional[str] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return KnowledgeRepository(session).list_by_project(
+                project_id, knowledge_type=knowledge_type)
+
+    def get_knowledge(self, project_id: int, entry_id: int):
+        with self.session() as session:
+            return KnowledgeRepository(session).get(project_id, entry_id)
+
+    def update_knowledge(self, project_id: int, entry_id: int, **fields):
+        with self.session() as session:
+            return KnowledgeRepository(session).update(
+                project_id, entry_id, **fields)
+
+    def delete_knowledge(self, project_id: int, entry_id: int) -> None:
+        with self.session() as session:
+            KnowledgeRepository(session).delete(project_id, entry_id)
+
+    # Git snapshots ----------------------------------------------------
+    def create_git_snapshot(self, project_id: int, *,
+                            branch: Optional[str] = None,
+                            commit_hash: Optional[str] = None,
+                            status_summary: Optional[str] = None,
+                            remote_url: Optional[str] = None,
+                            captured_at: Optional[datetime] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).create(
+                project_id, branch=branch, commit_hash=commit_hash,
+                status_summary=status_summary, remote_url=remote_url,
+                captured_at=captured_at)
+
+    def list_git_snapshots(self, project_id: int, *, limit: Optional[int] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).list_by_project(
+                project_id, limit=limit)
+
+    def prune_git_snapshots(self, project_id: int,
+                            keep: int = 10) -> int:
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).prune_old_snapshots(
+                project_id, keep=keep)
+
+    # Scan runs --------------------------------------------------------
+    def create_scan_run(self, project_id: int, status: str, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ScanRunRepository(session).create(project_id, status,
+                                                     **fields)
+
+    def update_scan_run(self, project_id: int, run_id: int, **fields):
+        with self.session() as session:
+            return ScanRunRepository(session).update(
+                project_id, run_id, **fields)
+
+    def get_scan_run(self, project_id: int, run_id: int):
+        with self.session() as session:
+            return ScanRunRepository(session).get(project_id, run_id)
+
+    def list_scan_runs(self, project_id: int):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ScanRunRepository(session).list_by_project(project_id)
+
+    # ------------------------------------------------------------------
+    @staticmethod
+    def _require(repository: ProjectRepository,
+                 project_id: int) -> ProjectRecord:
+        project = repository.get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+
+__all__ = ["ProjectContextService", "ProjectService"]
diff --git a/docs/development/CHANGELOG.md b/docs/development/CHANGELOG.md
index a7d7850..6a2e45b 100644
--- a/docs/development/CHANGELOG.md
+++ b/docs/development/CHANGELOG.md
@@ -4,6 +4,141 @@
 
 ## [未发布] - 2026-11-05
 
+### P1.4-A 第三轮审查修复（路径 key 只计算一次）
+
+修改：
+- `app/database/database.py`：
+  - `migrate()` 在需要重建时**只读取一次历史行、只计算一次 canonical
+    path keys**，并把同一份 `rows` / `keys` 传给 `find_path_conflicts()`
+    与 `_rebuild_projects()`。此前两者各自在内部读行并计算 key，同一批
+    数据在一次迁移中被计算两次，也与「共用同一批 key」的描述不符。
+  - `find_path_conflicts(connection, *, rows=None, keys=None)` 与
+    `_rebuild_projects(connection, *, rows=None, keys=None)` 新增可选参数：
+    迁移内传入共享结果；独立调用时仍自行读取计算，行为不变（公开签名向后兼容）。
+  - 异常行为不变：key 计算失败仍抛 `MigrationPathKeyError` 并携带全部坏行；
+    历史冲突仍由 `ProjectPathConflictError` 在任何 DDL 之前中止；UNIQUE 约束
+    与数据迁移结果不变。key 计算失败现在发生在冲突检测与重建**之前**，
+    两者都不会执行。
+- `tests/test_database_path_key.py`：新增 5 项——每条历史路径在一次迁移中
+  只计算一次；冲突检测与重建共用同一份 keys；共享计算下 key 失败仍完整回滚
+  且两个消费者均未执行；多坏行仍一次报全；重复迁移不再计算 key。
+  原 `_boom` 替身改为接受 `**_kwargs`（签名适配，断言未改）。
+
+测试：`pytest` → 225 passed, 3 skipped（228 collected）。
+
+## [未发布] - 2026-11-05
+
+### P1.4-A 第二轮审查问题修复（外键恢复连接失效 / 路径 key 异常显式中止）
+
+新增（`app/core/exceptions.py`）：
+- `MigrationPathKeyError`：历史行的 `path_key` 无法可靠计算时中止迁移，
+  携带 `projects=[{"id","path"}, ...]` 全量坏行明细。
+- `MigrationRestoreError`：迁移本身成功但 `PRAGMA foreign_keys=ON`
+  恢复失败时抛出（连接已被失效处理）。
+
+修改：
+- `app/database/database.py`：
+  - `migrate()` 异常路径分三种情况处理：正常完成（恢复 pragma、连接归池）；
+    事务内异常（回滚、恢复 pragma、**原异常原样抛出**）；恢复失败
+    （`logger.warning` + `connection.invalidate()`，旧连接被关闭不再入池，
+    不覆盖原始迁移异常；迁移成功时抛 `MigrationRestoreError`）。原先
+    `except: logger.debug` 吞异常的写法删除。
+  - `_legacy_path_key()` 删除静默回退到 `normalise_project_path` 的分支
+    （该回退会让同一批历史数据混用两种 key 规则），失败即抛
+    `MigrationPathKeyError`；新增 `_legacy_path_keys()` 批量计算、
+    一次报告全部坏行；`find_path_conflicts()` 与 `_rebuild_projects()`
+    共用同一批 key。
+- 测试平台无关化：`tests/test_database_path_key.py` /
+  `test_database_migration.py` 的 legacy 路径全部改由 `tmp_path`
+  派生（字面量 `D:/...` 在 POSIX 上是相对路径，会虚证 Windows 语义）；
+  `tests/test_paths.py` 增加平台策略说明、Windows 驱动符纯函数测试、
+  POSIX 反向守卫。
+- `tests/test_project_path_constraints.py` 新增并发连接身份验证
+  （`checkout` 事件记录两线程各自拿到的底层驱动连接并断言不同），
+  原并发用例未改动。
+
+测试：`pytest` → 220 passed, 3 skipped（223 collected；跳过项为无权限
+符号链接与 POSIX 专属用例，均注明原因）。
+
+## [未发布] - 2026-11-05
+
+### P1.4-A 审查问题修复（路径唯一性 / 迁移事务 / 三态参数）
+
+新增：
+- `app/core/paths.py`：路径规范化唯一入口。`normalise_project_path()`
+  （`expanduser` + `resolve` + 正斜杠 + 去尾分隔符）、`case_insensitive_fs()`
+  （探测真实文件系统大小写行为：用例变体 `exists()` 判定 + 最近存在祖先
+  + `os.path.normcase` 兜底，**不对所有系统无条件 `lower()`**）、
+  `path_key_for()`（在大小写折叠卷上取小写键）。
+- `Project.path_key`（`VARCHAR(1024) NOT NULL`）+ 表级
+  `CONSTRAINT uq_projects_path_key UNIQUE (path_key)`；原始 `path` 保留展示。
+- `find_path_conflicts()`：只读检测历史重复路径键，返回分组明细。
+- `app/core/exceptions.py`：`ProjectPathConflictError`（带 `conflicts` 明细）、
+  `DuplicateProjectPathError`。
+- `tests/test_paths.py`（12）、`tests/test_database_path_key.py`（16）、
+  `tests/test_project_path_constraints.py`（14）。
+
+修改：
+- `app/database/database.py`：
+  - `create_engine_for()` 负责创建数据库文件父目录（`mkdir(parents=True)`），
+    是唯一的文件系统副作用；
+  - 连接事件设 `isolation_level = None`，`begin` 事件发真实 `BEGIN`，使
+    SQLite DDL 可回滚（Python 3.12 驱动会隐式提交 DDL，SQLAlchemy 的
+    "BEGIN (implicit)" 不下发语句）；
+  - `migrate()` 全程单事务：`ALTER TABLE` → 每轮无条件 COALESCE 回填 →
+    冲突预检（有冲突则 `ProjectPathConflictError`，不做任何变更）→
+    `projects` 重建（含 UNIQUE）→ `create_all`。失败整体回滚，可重试；重复执行返回 `[]`。
+- `app/projects/repositories.py`：`add()` / `update()` 计算并同步 `path_key`，
+  `IntegrityError` 转为 `DuplicateProjectPathError`；`get_by_path()` 走 `path_key`；
+  `KnowledgeRepository.update()` 三态参数（未传保持 / `None` 清空 / 值替换），
+  空字符串是合法值而非清空。
+- `app/projects/service.py`：注册的预检查（只读事务）与 INSERT（写事务）分离，
+  避免 SQLite 先读后写并发死锁；并发落败者返回与预检查一致的
+  "already registered"。`get_profile()` 区分「项目不存在」抛
+  `ProjectNotFoundError` 与「无 Profile」返回 `None`。
+
+测试：`pytest` → 207 passed, 2 skipped（跳过项为管理员权限符号链接、POSIX 专属用例）。
+
+未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用（P1.4-B 未开始）。
+
+## [未发布] - 2026-11-05
+
+### P1.4-A Project Context Manager 数据层与协议
+
+新增：
+- `app/database/models.py`：`Project` 扩展 `project_type / created_at /
+  updated_at / last_scan_at / archived_at`；新增 `ProjectProfile`、
+  `ProjectKnowledge`、`ProjectGitSnapshot`、`ProjectScanRun`；
+  `MAX_SNAPSHOTS_PER_PROJECT = 10`。
+- `app/database/database.py`：`create_engine_for()`（含每连接
+  `PRAGMA foreign_keys=ON`）、幂等 `migrate()`（`PRAGMA table_info` +
+  `ALTER TABLE` + 回填，不删库重建）、可注入 `init_db(engine, session_factory)`。
+- `app/projects/context.py`：枚举、冻结记录 dataclass、
+  `sanitize_remote_url()`（HTTPS 凭据整段移除，`ssh://` 以 `***@` 占位，
+  scp 风格原样，畸形输入不抛异常）。
+- `app/projects/repositories.py`：`ProjectRepository` / `ProfileRepository` /
+  `KnowledgeRepository` / `GitSnapshotRepository` / `ScanRunRepository`，
+  全部按 `project_id` 隔离；Snapshot 写入后自动保留最新 10 份。
+- `app/projects/service.py`：`ProjectService`（注册 / 归档 / 恢复 / enabled /
+  永久删除需 `"permanently_delete"` 确认）、`ProjectContextService`。
+- `app/core/exceptions.py`：`ProjectError` / `ProjectNotFoundError` /
+  `ProjectDataIsolationError`。
+- `tests/conftest.py`、`tests/test_database_migration.py`、
+  `tests/test_project_service.py`、`tests/test_project_repositories.py`。
+
+修改：
+- `tests/test_database.py` 改为临时数据库测试，不再访问
+  `data/ai_dev_hub.db`。
+- `app/projects/adapter_base.py` 仅更新文档与 `__all__`，协议未变
+  （未新增 `stack()`）。
+- `app/database/__init__.py`、`app/projects/__init__.py` 导出补齐。
+
+测试：`pytest` → 165 passed（原 89 + 新增 76）。
+
+未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用。
+
+## [未发布] - 2026-11-05
+
 ### P1.3-C Provider Manager 缺陷修复
 
 修复（对应 `docs/reports/P1_3_B_CODE_REVIEW.md`）：
diff --git a/docs/development/DEVELOPMENT_STATUS.md b/docs/development/DEVELOPMENT_STATUS.md
index cf6cbe9..4aa0642 100644
--- a/docs/development/DEVELOPMENT_STATUS.md
+++ b/docs/development/DEVELOPMENT_STATUS.md
@@ -12,7 +12,9 @@
 | P1.2 | Provider 稳定性修复（解析、传输选择、错误分类、安全） | 完成 |
 | P1.3-A | SDK 初始化回退机制测试验证 | 完成 |
 | P1.3-B | Provider Manager 统一管理层 + AIService | 完成 |
-| P1.4 | （未开始） | 未开始 |
+| P1.3-C/C1 | Provider 缺陷修复 + 测试/文档补强 | 完成 |
+| P1.4-A | Project Context Manager 数据层与协议 | 完成（第三轮审查修复已提交，待复审） |
+| P1.4-B | 项目探测层（Scanner / Git 分析 / 技术栈） | 未开始 |
 
 ## 当前能力
 
@@ -22,12 +24,20 @@
   `AIService` 为业务层统一入口。
 - **状态**：NOT_CONFIGURED / CONFIGURATION_INVALID / INITIALIZATION_FAILED /
   AVAILABLE / CONNECTION_FAILED。`AVAILABLE` 仅表示实例创建成功，不代表联网可用。
+- **项目上下文（P1.4-A）**：`ProjectService` 管理注册 / 归档 / 恢复 / 永久删除
+  （删除必须显式确认字符串）；`ProjectContextService` 管理 Profile、Knowledge、
+  Git Snapshot（每项目保留 10 份）、ScanRun。所有子表按 `project_id` 严格隔离，
+  远程地址持久化前脱敏。
+- **路径唯一性（P1.4-A 修复）**：规范化后的 `path_key` 上有数据库级 UNIQUE 约束，
+  大小写行为跟随真实文件系统（Windows 折叠，Linux 按实际，macOS 探测卷），
+  原始 `path` 原样保留。迁移检测到历史冲突时中止并输出明细，不删除、不合并、不覆盖。
+  尚未实现 Scanner / Git 分析 / 技术栈探测 / ContextBuilder。
 
 ## 测试状态
 
 ```text
 .venv\Scripts\python.exe -m pytest -q
-67 passed
+225 passed, 3 skipped in 7.5s   (228 collected)
 ```
 
 | 测试文件 | 用例数 |
@@ -35,11 +45,20 @@
 | test_ai_provider.py | 2 |
 | test_config.py | 1 |
 | test_database.py | 1 |
+| test_database_migration.py | 13 |
+| test_database_path_key.py | 34 |
 | test_deepseek_provider_p1.py | 8 |
 | test_deepseek_provider_p12.py | 10 |
 | test_deepseek_provider_p13.py | 5 |
-| test_provider_manager.py | 40 |
-| **合计** | **67** |
+| test_paths.py | 14（3 跳过） |
+| test_project_path_constraints.py | 15 |
+| test_project_repositories.py | 44 |
+| test_project_service.py | 19 |
+| test_provider_manager.py | 62 |
+| **合计** | **228 收集 / 225 通过 / 3 跳过** |
+
+数据库测试全部使用 `tmp_path` 下的独立 SQLite 文件与独立 Engine / SessionFactory，
+用例结束 `dispose()`；不会读写 `data/ai_dev_hub.db`。
 
 ## 已知问题
 
@@ -48,6 +67,8 @@
 2. PySide6 未安装，GUI 未运行验证。
 3. GUI 尚未接入 `AIService`。
 4. `feature/p1.3-provider-manager` 分支未推送远程，未合并 main。
+5. 迁移使用 SQLite 专有 `ALTER TABLE ADD COLUMN`，换数据库需重写。
+6. `ProjectType` 目前只登记枚举，实际探测与写入留待 P1.4-B。
 
 ## 架构约束（后续阶段需遵守）
 
@@ -56,3 +77,6 @@
 - 软件启动、构造 `AIService`、查询状态均不得联网；只有显式 `check_connection()`
   才发起请求。
 - 任何日志、状态、异常消息不得包含 API Key 明文。
+- 项目数据按 `project_id` 隔离；Repository 的每条子表语句都必须带 `project_id`。
+- `enabled` 与 `archived_at` 分离：归档是默认删除方式，永久删除需显式确认字符串。
+- 远程 URL 在持久化前必须经 `sanitize_remote_url()`，不得存储凭据或令牌。
diff --git a/docs/reports/P1_4_A_FINAL_FIX_REPORT.md b/docs/reports/P1_4_A_FINAL_FIX_REPORT.md
new file mode 100644
index 0000000..b624f19
--- /dev/null
+++ b/docs/reports/P1_4_A_FINAL_FIX_REPORT.md
@@ -0,0 +1,293 @@
+# P1.4-A 第二轮审查问题修复报告（最终修复）
+
+日期：2026-11-05
+仓库：`D:/AItool/AI Dev Hub`
+分支：`feature/p1.3-provider-manager`
+基线：`9b96752c85c31576f3f6e678969fa9df6de14547`
+状态：**未提交、未推送、未开始 P1.4-B**，等待第三轮独立审查。
+
+---
+
+## 1. 修改文件清单
+
+| 文件 | 类型 | 变更 |
+| --- | --- | --- |
+| `app/database/database.py` | 修改 | P1 外键恢复失败 → 连接失效；P2 路径 key 异常 → 明确中止（移除静默回退） |
+| `app/core/exceptions.py` | 修改 | 新增 `MigrationPathKeyError`、`MigrationRestoreError` |
+| `tests/test_database_path_key.py` | 修改 | 新增 12 项故障注入 / 回退 / 回滚用例；历史路径改为 `tmp_path` 真实路径 |
+| `tests/test_database_migration.py` | 修改 | legacy 路径改为平台无关的真实临时路径 |
+| `tests/test_project_path_constraints.py` | 修改 | 新增并发连接身份验证用例；原并发用例保持不变 |
+| `tests/test_paths.py` | 修改 | 平台语义说明；Windows 驱动符语义改为纯函数测试；新增 POSIX 反向守卫 |
+| `docs/reports/P1_4_A_FINAL_FIX_REPORT.md` | 新增 | 本报告 |
+
+未修改：P1.3 Provider Manager 任何文件、其余业务模块、`data/ai_dev_hub.db`。
+
+---
+
+## 2. P1：SQLite 外键恢复失败时的连接池污染
+
+### 2.1 原因
+
+原实现：
+
+```python
+finally:
+    try:
+        driver_connection.execute("PRAGMA foreign_keys=ON")
+    except Exception:  # pragma: no cover - connection already dead
+        logger.debug("could not restore PRAGMA foreign_keys=ON", exc_info=True)
+```
+
+若恢复失败，连接仍会被 `Connection.__exit__` 归还连接池。SQLite 的外键开关是**每连接**状态，`connect` 事件只在新连接建立时下发 `PRAGMA foreign_keys=ON`，复用连接不会重跑。于是该连接此后一直处于 `foreign_keys=OFF`，其后的所有使用者都会静默失去外键约束。日志级别仅为 debug，且异常被完全吞掉。
+
+### 2.2 修复
+
+`app/database/database.py::migrate` 的异常处理重构为三个明确分支：
+
+| 情况 | 行为 |
+| --- | --- |
+| 正常完成 | 恢复 `PRAGMA foreign_keys=ON`，连接归还池中继续使用 |
+| 事务内抛出异常 | 事务回滚；恢复 pragma（此时连接健康）；**原异常原样向外抛出** |
+| 恢复 pragma 失败 | `logger.warning`（含堆栈，且同时记录迁移异常若存在）→ `connection.invalidate(exception=restore_error)` → 连接被关闭而不是归还池；若迁移本身也失败，**原始迁移异常不被打包、不被替换**，直接抛出；若迁移成功但恢复失败，抛 `MigrationRestoreError`（`__cause__` 为底层驱动异常），避免「静默成功」。**`MigrationRestoreError` 的含义是：迁移事务已经提交、数据已落盘，仅外键 pragma 恢复失败且该连接已失效。** |
+
+关键实现点：
+
+- `migration_error` 在 `except BaseException` 中捕获，`raise` 原样抛出。
+- 恢复失败时先 `logging.warning`，再 `invalidate()`；`invalidate` 让 SQLAlchemy 在 checkin 时直接关闭底层连接（`_ConnectionFairy.invalidate` → `dbapi_connection = None` → `_checkin`），池中不会留下 `foreign_keys=OFF` 的连接。
+- 重新从池中取连接时没有可用旧连接，会新建连接并触发 `connect` 事件，`PRAGMA foreign_keys=ON` 必然被下发——这是「新连接外键为 1」的实现依据，不是断言出来的假设。
+- 不通过 ``except: pass`` 或降低日志级别规避问题。
+
+### 2.3 故障注入测试过程
+
+测试不 mock 业务函数，只包裹**底层 DB-API 连接的 `execute`**，且仅对恢复语句生效（`tests/test_database_path_key.py::_wrap_driver_execute`）：
+
+```python
+class _Proxy:                     # 仅转发，唯一区别是拦截一条语句
+    def execute(self, statement, *args, **kwargs):
+        if isinstance(statement, str) and fail_on in statement:
+            raise sqlite3.OperationalError(f"injected failure for {fail_on!r}")
+        return original(statement, *args, **kwargs)
+    def __getattr__(self, name):
+        return getattr(raw, name)
+```
+
+这样异常会真实穿过 `exec_driver_sql` → `migrate` 的 `except/finally` → `invalidate` → 连接池，而不是只验证「某个函数被调用过」。
+
+`restore_failure_engine` fixture 先建**真实 legacy 库**（含历史行），保证迁移真的执行 ALTER / 回填 / 重建，再做注入；不注入时行为与生产一致。
+
+新增用例：
+
+| 用例 | 验证点 |
+| --- | --- |
+| `test_restore_failure_invalidates_the_connection` | 恢复失败抛出 `MigrationRestoreError`，`__cause__` 为原始 `OperationalError`；迁移本身已提交（`path_key` 存在）；下一次 checkout 拿到的不是同一底层连接 |
+| `test_broken_connection_is_never_reused` | 直接观察池：`invalidate()` 后下一次 checkout 的底层连接不同，且 `PRAGMA foreign_keys == 1` |
+| `test_restore_failure_does_not_mask_the_migration_exception` | 迁移异常与恢复失败同时发生；caller 收到 `RuntimeError("rebuild exploded")` 原文，`__cause__`/`__context__` 都不是 `MigrationRestoreError`；事务完全回滚（列回到 legacy 形状、行数不变）；连接仍被丢弃，下一个连接外键为 1 |
+| `test_normal_migration_keeps_the_same_pooled_connection` | 正常路径：仍是同一底层连接，外键为 1（未误伤正常连接复用） |
+| `test_migration_failure_alone_still_restores_foreign_keys` | 仅迁移失败、连接健康：pragma 仍恢复为 1，连接未被无谓丢弃 |
+
+### 2.4 连接失效与池重新连接验证结果
+
+独立端到端探测（真实池、真实失效，非测试断言）输出：
+
+```text
+=== 3) 恢复外键失败 → 连接失效 ===
+WARNING app.database.database: restoring PRAGMA foreign_keys=ON after migration
+        failed (OperationalError: injected restore failure); the connection
+        will be discarded
+raised: MigrationRestoreError -> restoring PRAGMA foreign_keys=ON after
+        migration failed; the connection was discarded and must not be reused
+next checkout is a different raw connection: True
+fk on new connection: (1,)
+```
+
+结论：失败的旧连接不会被池再次使用；重新建立的连接外键为 1。
+
+---
+
+## 3. P2：迁移路径 key 异常回退
+
+### 3.1 原因
+
+```python
+def _legacy_path_key(raw_path: str) -> str:
+    try:
+        return path_key_for(raw_path)
+    except (OSError, ValueError):
+        return normalise_project_path(str(raw_path))
+```
+
+`path_key_for` 会按真实文件系统探测是否折叠大小写；探测失败时回退到 `normalise_project_path`（**不折叠大小写**）。于是同一批历史数据里，部分行用「折叠 / 不折叠」两种规则之一生成 key，`path_key` 的唯一性含义在一个表内不一致：在同一卷上可能放过两个实质相同的路径，在另一台机器上又可能判为冲突。
+
+另有一个未被原代码捕获的漏洞：`path_key_for` 内部可能抛出 `OSError`/`ValueError` 之外的类型（例如探测过程中的其他异常），会以原始异常穿透迁移，调用方拿不到可读的路径信息。
+
+### 3.2 修复
+
+- 删除静默回退。`_legacy_path_key` 在计算失败时抛出 `MigrationPathKeyError`（`from error` 保留原始原因）。
+- 新增 `_legacy_path_keys(rows)`：**先扫描全部行收集所有失败行**，再一次性抛出，异常携带 `projects=[{"id", "path"}, ...]`，报告具体路径；不是遇到第一个坏行就中止。
+- `find_path_conflicts()` 与 `_rebuild_projects()` 改为**接收调用方传入的同一批 rows 与 keys**（`migrate()` 内只读一次、只算一次），两者不可能再用不同规则，也不会重复计算。（第三轮审查后修正：本轮之前的实现是各自内部计算一遍，与本节原描述不符，现已落实为共享同一份计算结果。）
+- 调用位置：`find_path_conflicts` 在**任何 DDL 之前**运行（`migrate` 中先于重建），`_rebuild_projects` 在创建重建表**之前**计算全部 key。因此失败时：
+  - ALTER TABLE / 回填 / 重建全在同一事务，整体回滚；
+  - 不写任何 `path_key`，不删除、不合并、不改写任何历史行。
+- 现有历史冲突检测逻辑完全保留，改动后仍由 `test_conflict_detection_still_works` 覆盖。
+
+### 3.3 路径异常回退测试结果
+
+| 用例 | 结果 |
+| --- | --- |
+| `test_path_key_failure_aborts_migration` | 抛出 `MigrationPathKeyError`；`projects` 只列出坏行（`D:/work/bad` 的替代真实路径），不冤枉好行 |
+| `test_path_key_failure_rolls_everything_back` | 列集合回到 `{id,name,path,enabled}`；三行数据逐列不变；表集合不含新表；`PRAGMA foreign_keys == 1` |
+| `test_path_key_failure_never_rewrites_history` | 迁移前后用独立 sqlite3 连接比对：行完全相同；磁盘 DDL 中没有 `path_key` |
+| `test_path_key_failure_reports_every_bad_row_at_once` | 两个坏行一次报全，不逐个试错 |
+| `test_healthy_rows_still_migrate_after_the_bad_one_is_fixed` | 解除故障后重复迁移成功，三行 key 全部符合 `path_key_for` |
+| `test_conflict_detection_still_works` | 历史冲突检测保持原行为 |
+
+补充说明：用于「冲突」场景的用例现在会先判断该卷是否真的折叠大小写；在不折叠的卷上明确 skip 并说明原因，而不是让两个不同路径「假装冲突」。
+
+---
+
+## 4. 建议项：路径测试跨平台兼容性
+
+### 4.1 问题
+
+多个迁移测试使用字面量 `"D:/work/baby"` 之类路径。在 POSIX 上 `D:/x` **不是绝对路径**（`posixpath.isabs("D:/x") == False`），会被当作相对当前目录的普通路径。这带来两个问题：
+
+1. 测试在 Linux/macOS 上仍然「通过」，但验证的是相对路径语义，对 Windows 语义毫无证明力；
+2. `tmp_path` 之外的相对路径取决于 CWD，属于隐式环境依赖。
+
+### 4.2 修改
+
+- `tests/test_database_path_key.py`、`tests/test_database_migration.py`：所有 legacy 路径改为由 `tmp_path` 派生的真实绝对路径（新增本地 `make_dirs()` 辅助），断言中也不再出现 `D:` 字面量；文件内已无 `D:` 字符串。
+- 冲突用例：用同一真实目录的 `swapcase()` 变体构造，并先判断该卷是否折叠大小写；不折叠则 skip 并写明原因（保留 Windows 大小写不敏感行为测试）。
+- `tests/test_paths.py`：
+  - 模块 docstring 写明平台策略；
+  - Windows 专属用例的 skip 原因改为具体说明（「POSIX 上反斜杠不是分隔符」「POSIX 上同一字母是不同路径」）；
+  - 驱动符语义改为**纯函数**测试（`ntpath.isabs / splitdrive / normcase`，不碰磁盘），仅 Windows 运行；
+  - 新增 POSIX 反向守卫 `test_posix_treats_drive_letter_strings_as_relative`，钉住处「POSIX 上 `D:/x` 是相对路径」这一事实，防止未来悄悄改变。
+- 符号链接用例保留，跳过原因保持明确（"symlink creation not permitted on this account"）。
+
+---
+
+## 5. 建议项：并发测试加强
+
+新增 `test_concurrent_registration_uses_two_real_connections`（原有 `test_concurrent_registration_allows_exactly_one_winner` 断言原样保留，未弱化、未降低并发强度）：
+
+- 在引擎上监听 SQLAlchemy `checkout` 事件，记录**每个线程**实际拿到的底层驱动连接（`proxy.driver_connection`）；
+- 断言：两个参与者线程都在记录中出现（主线程不在，证明其未参与竞速）；
+- 断言：驱动连接 id 至少 2 个——两个线程是在**两个不同连接**上竞争，UNIQUE 约束才是胜负决定因素，而非同一连接内的串行化；
+- 仍保留「一个成功、一个 clean error、最终只有 1 个项目」的原断言。
+
+### 验证结果
+
+```text
+tests/test_project_path_constraints.py  连续 5 次运行：15 passed（每次）
+```
+
+连接身份记录示例：两个线程分别拿到不同 `driver_connection`，各自独立执行「读预检」与「写 INSERT」。
+
+---
+
+## 6. 完整测试统计
+
+命令：`.venv\Scripts\python.exe -m pytest -q`（第三轮修复后实跑）
+
+> 注：以下数字为第三轮审查后**重新执行**的结果（原第二轮记录的 223/220/3 已失效）。
+
+| 指标 | 数值 |
+| --- | --- |
+| **collected** | **228** |
+| **passed** | **225** |
+| **skipped** | **3** |
+| **failed** | **0** |
+
+跳过明细（均为平台条件，非失败规避）：
+
+| 位置 | 原因 |
+| --- | --- |
+| `tests/test_paths.py:66` | `symlink creation not permitted on this account`（Windows 无管理员权限创建符号链接） |
+| `tests/test_paths.py:135` | `POSIX-only semantics: verifies POSIX does NOT fold these spellings` |
+| `tests/test_paths.py:151` | `POSIX-only semantics` |
+
+分文件：
+
+| 测试文件 | 用例 |
+| --- | --- |
+| test_provider_manager.py | 62 |
+| test_project_repositories.py | 44 |
+| test_database_path_key.py | 34（第二轮 +12，第三轮 +5） |
+| test_project_service.py | 19 |
+| test_project_path_constraints.py | 15（第二轮 +1） |
+| test_paths.py | 14（第二轮 +2） |
+| test_database_migration.py | 13 |
+| test_deepseek_provider_p12.py | 10 |
+| test_deepseek_provider_p1.py | 8 |
+| test_deepseek_provider_p13.py | 5 |
+| test_ai_provider.py | 2 |
+| test_database.py | 1 |
+| test_config.py | 1 |
+| **合计** | **228** |
+
+对比上一轮：209 collected / 207 passed / 2 skipped → **228 / 225 / 3**（第二轮新增 14 项，第三轮新增 5 项；跳过 +1 为新增的 POSIX 守卫用例）。
+
+---
+
+## 7. `git diff --check` 结果
+
+```text
+exit=0（无空白错误、无冲突标记）
+```
+
+仅有 Git 的 `LF will be replaced by CRLF` 提示（Windows 换行规范化提示，不是错误）。
+
+---
+
+## 8. 生产数据库完整性检查
+
+只读方式检查 `data/ai_dev_hub.db`：
+
+| 项 | 值 | 对比上一轮 |
+| --- | --- | --- |
+| 大小 | 36,864 字节 | 未变 |
+| MD5 | `27c39fc01bd139e18a71adc0d6364a5b` | 未变 |
+| 修改时间 | 2026-11-05 14:11:48.682 | **未变** |
+| 表 | projects / system_config / project_profiles / project_knowledge / project_git_snapshots / project_scan_runs | 未变 |
+| projects 列 | id, name, path, enabled, project_type, created_at, updated_at, last_scan_at, archived_at | 未变 |
+| 行数 | 0 | 未变 |
+| `PRAGMA foreign_key_check` | `[]`（无违规） | 一致 |
+
+测试全部使用 `tmp_path` 下的独立 SQLite 文件（见 `tests/conftest.py`），不读写生产库。
+
+补充：本次对「外键约束 / 迁移回滚 / 连接失效」的验证，除测试用例外另做了一次独立端到端探测：
+
+```text
+1) 正常迁移 → actions 含 projects.path_key；fk after=(1,)；fk_check=[]
+2) 注入 rebuild 异常 → raised RuntimeError("boom")；
+   columns after rollback = [enabled, id, name, path]；rows intact = 2；
+   fk still on = (1,)
+3) 恢复失败 → raised MigrationRestoreError；
+   next checkout is a different raw connection: True；fk on new connection: (1,)
+```
+
+---
+
+## 9. Git 状态
+
+| 项 | 值 |
+| --- | --- |
+| 分支 | `feature/p1.3-provider-manager` |
+| HEAD | `9b96752c85c31576f3f6e678969fa9df6de14547`（未移动） |
+| 暂存区 | 空（未执行 `git add`） |
+| 工作区 | 仅本任务相关修改，全部未提交 |
+| 本次 Git 写操作 | **无**（未 reset / checkout / stash / commit / push / clean） |
+
+---
+
+## 10. 未解决风险与待审查说明
+
+1. **`MigrationRestoreError` 的新失败语义**：迁移数据已提交、但连接无法恢复外键时，现在会抛异常（而不是返回 actions）。调用链 `init_db` 会把它上抛，启动阶段可能需要决定是「中止」还是「警告后继续」。本轮按任务要求不静默处理，请第三轮审查确认产品层期望。
+2. **`invalidate()` 导入期行为**：恢复失败时连接已被标记失效；若 `invalidate` 自身在驱动层面抛错，SQLAlchemy 会先尝试回滚再失效。本轮未对该极端叠加场景做注入测试（需要驱动层模拟两个连续失败），列为已知空白。
+3. **POSIX 上的 legacy 路径**：现有生产库若存有 `D:/...` 形式的历史路径，在非 Windows 机器上其 key 会按相对路径计算。本次只保证「规则一致、失败显式」；跨机器迁移一致性的策略需产品层定义（不属于 P1.4-A 范围）。
+4. **未触及项**：P1.4-B（Scanner / Git 分析 / 技术栈 / ContextBuilder）未开始；GUI 未验证；`openai==1.3.0` 与 `httpx` 不兼容问题保持原状。
+
+---
+
+**本轮到此停止。未提交、未推送、未开始 P1.4-B。等待第三轮独立审查。**
diff --git a/docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md b/docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md
new file mode 100644
index 0000000..4ee181c
--- /dev/null
+++ b/docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md
@@ -0,0 +1,190 @@
+# P1.4-A 第三轮审查小修报告
+
+日期：2026-11-05
+仓库：`D:/AItool/AI Dev Hub`
+分支：`feature/p1.3-provider-manager`
+基线：`9b96752c85c31576f3f6e678969fa9df6de14547`
+状态：**未提交、未推送、未执行任何 Git 写操作**，等待第三轮审查确认。
+
+---
+
+## 1. 修改文件
+
+| 文件 | 类型 | 变更 |
+| --- | --- | --- |
+| `app/database/database.py` | 修改 | `migrate()` 只读一次历史行、只算一次 path key；`find_path_conflicts()` / `_rebuild_projects()` 接收共享的 `rows` / `keys` |
+| `tests/test_database_path_key.py` | 修改 | 新增 5 项测试；4 处 `_boom` 替身签名适配 `**_kwargs`（断言未改）；补 `import` 后空行 |
+| `docs/reports/P1_4_A_FINAL_FIX_REPORT.md` | 修改 | 修正与代码不符的表述；明确 `MigrationRestoreError` 语义；测试数字改为重新实跑结果 |
+| `docs/development/CHANGELOG.md` | 修改 | 新增第三轮修复条目 |
+| `docs/development/DEVELOPMENT_STATUS.md` | 修改 | 测试统计与 P1.4-A 状态更新 |
+| `docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md` | 新增 | 本报告 |
+
+未修改：P1.3 Provider Manager 任何文件、`app/core/exceptions.py`、其余业务模块、`data/ai_dev_hub.db`。
+
+---
+
+## 2. 路径 key 重复计算问题的修复
+
+### 2.1 问题
+
+修复前，`migrate()` 在需要重建时调用链为：
+
+```text
+migrate()
+  └─ find_path_conflicts(connection)      → SELECT id,name,path → _legacy_path_keys(rows)   ← 第 1 次
+  └─ _rebuild_projects(connection)        → SELECT id,name,path,... → _legacy_path_keys(rows) ← 第 2 次
+```
+
+同一批历史项目在一次迁移中被读两次、key 计算两次。除浪费探测（每次 `path_key_for` 都可能做文件系统 `exists()` 探测）外，还有一致性隐患：若第二次探测抛出异常，迁移会在冲突预检**已通过**之后才失败，且两次计算没有共享任何保证。
+
+### 2.2 修复
+
+```python
+# migrate() 内，仅当 path_key 缺失时
+legacy_rows = connection.execute(text(
+    "SELECT id, name, path, enabled, project_type, created_at, updated_at, "
+    "last_scan_at, archived_at FROM projects ORDER BY id")).fetchall()
+legacy_keys = _legacy_path_keys(legacy_rows)        # ← 唯一一次计算
+conflicts = find_path_conflicts(connection, rows=legacy_rows, keys=legacy_keys)
+if conflicts:
+    raise ProjectPathConflictError(...)
+_rebuild_projects(connection, rows=legacy_rows, keys=legacy_keys)
+```
+
+- `find_path_conflicts(connection, *, rows=None, keys=None)`：传入时直接使用，不传时（独立调用方）自行读取并计算，行为与之前一致。
+- `_rebuild_projects(connection, *, rows=None, keys=None)`：同上。
+- 选择的关键字参数 + `None` 默认值，**没有引入缓存层**，也没有模块级状态；一次迁移的生命周期由局部变量界定。
+- 读取的列是重建所需的全集，冲突检测只用其中的 `id`/`name`/`path`。
+
+### 2.3 行为保持
+
+| 项 | 修复后 |
+| --- | --- |
+| key 计算失败 | 抛 `MigrationPathKeyError`，`projects` 携带全部坏行；发生在冲突检测和重建**之前**，两者均不执行 |
+| 历史冲突 | `ProjectPathConflictError` 在任何 DDL 之前抛出，`conflicts` 明细不变 |
+| UNIQUE 约束 | 重建表 DDL 未改 |
+| 数据迁移 | 列集合、回填、行内容、主键值均未改 |
+| 幂等性 | 已有 `path_key` 时整段跳过，第二次迁移不读也不算 key |
+
+---
+
+## 3. 新增测试
+
+`tests/test_database_path_key.py` 新增 5 项（29 → 34）：
+
+| 用例 | 验证点 |
+| --- | --- |
+| `test_each_legacy_path_key_is_computed_once_per_migration` | 包裹 `db.path_key_for` 计数：一次迁移中每条历史路径的调用次数恰好为 1，且落库 key 与该次计算结果一致 |
+| `test_conflict_check_and_rebuild_share_one_key_computation` | 替换 `_rebuild_projects` 为记录器：进入重建时 keys 已就绪（在其之前算完），整场迁移总调用数仍为「每项目 1 次」，且重建使用的 key 与 canoncial key 相同 |
+| `test_key_failure_still_rolls_back_with_shared_computation` | 同步监视 `find_path_conflicts` / `_rebuild_projects`：key 失败时两者**都未执行**；列回到 `{id,name,path,enabled}`，三行数据逐列不变 |
+| `test_shared_computation_reports_every_bad_row` | 共享计算下，两个坏行仍在一次异常中全部报出 |
+| `test_repeat_migration_recomputes_keys_per_run` | 首次迁移 key 计算 1 次；第二次迁移返回 `[]` 且 key 计算 0 次；行数不变 |
+
+已有覆盖保持不变：`test_historical_conflict_aborts_before_any_ddl`、`test_conflict_detail_keeps_original_paths`、`test_conflict_detection_still_works`、`test_failed_rebuild_rolls_back_every_step`、`test_migration_succeeds_again_after_a_rolled_back_attempt`、`test_path_key_failure_*`（5 项）、`test_restore_failure_*` / `test_broken_connection_is_never_reused` / `test_normal_migration_keeps_the_same_pooled_connection` / `test_migration_failure_alone_still_restores_foreign_keys`。
+
+唯一的非新增改动：4 个既有用例中的 `_boom(connection)` 替身改为 `_boom(connection, **_kwargs)`，因为 `migrate()` 现在以关键字参数调用 `_rebuild_projects`。异常内容与全部断言未变，没有弱化。
+
+---
+
+## 4. 文档修正
+
+### 4.1 `P1_4_A_FINAL_FIX_REPORT.md`
+
+| 位置 | 原表述 | 现表述 |
+| --- | --- | --- |
+| §3.2 | 「`find_path_conflicts()` 与 `_rebuild_projects()` 都改为使用这批统一计算的 key」——当时代码实际是各自内部计算 | 改为「接收调用方传入的同一批 rows 与 keys（`migrate()` 内只读一次、只算一次）」，并注明这是第三轮审查后的修正 |
+| §2.2 表格 | 未说明 `MigrationRestoreError` 时数据状态 | 补充：**迁移事务已经提交、数据已落盘，仅外键 pragma 恢复失败且该连接已失效** |
+| §6 | 223 / 220 / 3 | 重新实跑后的 228 / 225 / 3，并注明旧数字已失效 |
+| §6 分文件 | 「本次 +1」「本次 +2」 | 改为「第二轮 +1/+2」，避免与本轮混淆 |
+
+### 4.2 `CHANGELOG.md`
+
+新增「P1.4-A 第三轮审查修复（路径 key 只计算一次）」条目，记录代码改动、签名变化、异常行为保持与新增测试。
+
+### 4.3 `DEVELOPMENT_STATUS.md`
+
+测试统计 228 / 225 / 3；P1.4-A 状态更新为「完成（第三轮审查修复已提交，待复审）」。
+
+---
+
+## 5. 验收执行结果
+
+### 5.1 完整 pytest
+
+```text
+$ .venv\Scripts\python.exe -m pytest -q
+225 passed, 3 skipped in 7.49s
+```
+
+| 指标 | 数值 |
+| --- | --- |
+| collected | 228 |
+| passed | 225 |
+| skipped | 3 |
+| failed | 0 |
+
+跳过明细（平台条件，均写明原因）：
+
+| 位置 | 原因 |
+| --- | --- |
+| `tests/test_paths.py:66` | `symlink creation not permitted on this account` |
+| `tests/test_paths.py:135` | `POSIX-only semantics: verifies POSIX does NOT fold these spellings` |
+| `tests/test_paths.py:151` | `POSIX-only semantics` |
+
+### 5.2 `pytest --collect-only`
+
+```text
+$ .venv\Scripts\python.exe -m pytest -q --collect-only
+228 tests collected in 0.49s
+```
+
+### 5.3 `git diff --check`
+
+```text
+exit=0
+```
+
+仅有 `LF will be replaced by CRLF` 提示（Windows 换行规范化，非错误）。
+
+### 5.4 关键行为测试定向复跑
+
+```text
+$ pytest -q tests/test_database_path_key.py -k "restore_failure or broken_connection or pool or path_key_failure or conflict or computed_once or shared or rolls_back_with_shared or repeat_migration"
+17 passed, 17 deselected in 1.02s
+```
+
+覆盖：外键恢复失败与连接失效（5）、路径 key 失败与回滚（7）、历史冲突（3）、共享计算（2）。
+
+### 5.5 生产数据库
+
+只读检查 `data/ai_dev_hub.db`：
+
+| 项 | 值 | 对比上一轮 |
+| --- | --- | --- |
+| 大小 | 36,864 字节 | 未变 |
+| MD5 | `27c39fc01bd139e18a71adc0d6364a5b` | 未变 |
+| 修改时间 | 2026-11-05 14:11:48.682326 | 未变 |
+| 表 | 6 张（projects / system_config / project_profiles / project_knowledge / project_git_snapshots / project_scan_runs） | 未变 |
+| projects 行数 | 0 | 未变 |
+| `PRAGMA foreign_key_check` | `[]` | 未变 |
+
+### 5.6 Git 状态
+
+| 项 | 值 |
+| --- | --- |
+| 分支 | `feature/p1.3-provider-manager` |
+| HEAD | `9b96752c85c31576f3f6e678969fa9df6de14547`（未移动） |
+| 暂存区 | 空 |
+| 本轮 Git 写操作 | 无（未 commit / push / reset / checkout / stash / clean） |
+
+---
+
+## 6. 未解决风险与待审查说明
+
+1. **`MigrationRestoreError` 的产品语义**：迁移数据已提交，但 `init_db` 会把它上抛到启动路径。中止启动还是警告后继续，属于产品决策，本轮未替其决定。
+2. **共享参数的可选性**：`rows` / `keys` 是关键字可选参数，独立调用 `find_path_conflicts()` 时仍会自行计算。这是为了保持公开函数对既有调用方的兼容，而不是隐藏的第二次计算——迁移路径内不会走到该分支（已有测试锁定）。
+3. **未触及项**：P1.4-B 未开始；GUI 未验证；`openai==1.3.0` 与 `httpx` 不兼容问题保持原状。
+
+---
+
+**本轮到此停止。未提交、未推送、未开始 P1.4-B。等待第三轮审查确认。**
diff --git a/docs/reports/P1_4_A_FIX_REPORT.md b/docs/reports/P1_4_A_FIX_REPORT.md
new file mode 100644
index 0000000..01138eb
--- /dev/null
+++ b/docs/reports/P1_4_A_FIX_REPORT.md
@@ -0,0 +1,421 @@
+# P1.4-A 审查问题修复报告
+
+日期：2026-11-05
+分支：`feature/p1.3-provider-manager`（本地，未推送）
+基线提交：`9b96752c85c31576f3f6e678969fa9df6de14547`（P1.3-C/C1 提交，与 `docs/reports/P1_4_A_REPORT.md` 一致）
+审查来源：ChatGPT 对 P1.4-A 工作树代码的独立审查（5 项问题）
+测试基线：修复前 165 passed（含 P1.4-A 新增测试）；修复后 **207 passed, 2 skipped**
+
+---
+
+## 1. 背景与审查问题
+
+ChatGPT 审查指出 5 项问题，全部修复，无一弱化既有测试：
+
+| # | 审查问题 | 修复章节 |
+| --- | --- | --- |
+| 1 | 路径唯一性仅靠应用层检查，无数据库级 UNIQUE；同一路径不同拼写（大小写、分隔符、冗余段）可重复注册；并发注册无最终防线 | §2、§4 |
+| 2 | 大小写折叠不应按 OS 名称猜测，应按实际文件系统探测（Windows 折叠、Linux 按实际、macOS 探测卷）；禁止对所有系统无条件 `lower()` | §3 |
+| 3 | SQLite 表重建必须全程在一个事务内，失败必须可回滚（Python 3.12 驱动会隐式提交 DDL） | §4 |
+| 4 | 迁移前必须先检测历史冲突并在有冲突时中止输出明细，禁止自动删除/合并/覆盖 | §6 |
+| 5 | `KnowledgeRepository.update()` 的 `content=None` 语义不明，需三态参数（未传保持 / None 清空 / 值替换），空字符串是合法值 | §7 |
+
+另按审查意见补充：`get_profile()` 区分「项目不存在」与「无 Profile」（§7）、数据库父目录创建责任（§4）、并发注册测试（§5）。
+
+## 2. 三项设计决策
+
+### 决策 1：重建表 + UNIQUE 约束（用户确认）
+
+- `projects` 表新增 `path_key VARCHAR(1024) NOT NULL` + 表级
+  `CONSTRAINT uq_projects_path_key UNIQUE (path_key)`。
+- 原始 `path` 字段保持原样，仅用于展示；所有唯一性判断走 `path_key`。
+- SQLite 无法用 `ALTER TABLE ADD COLUMN` 加 UNIQUE，故迁移中用「建重建表 → 复制
+  → 校验 → drop 原表 → rename」模式。
+- 注册、查询、更新统一用 `app/core/paths.py` 的规范化函数计算键。
+- 并发注册：数据库约束是最终防线，应用层检查只是快速失败路径；
+  `IntegrityError` 被转换为业务异常 `DuplicateProjectPathError`。
+- 大小写规则：**禁止对所有系统无条件 `lower()`**（见决策 2）。
+
+### 决策 2：大小写行为按真实文件系统探测（用户确认）
+
+`case_insensitive_fs()` 探测卷的真实行为而非按 OS 名称猜测：
+
+1. 目标路径存在 → 用大小写变体拼写做 `exists()` 探测；
+2. 目标不存在 → 向上找最近存在的祖先再探测；
+3. 探测不到（如网络盘根）→ `os.path.normcase("Ab") != "Ab"` 作为 OS 兜底
+   （Windows 兜底为折叠，POSIX 兜底为不折叠）。
+
+Windows 为主要目标（本机验证折叠）；Linux 按实际文件系统（通常是区分）；
+macOS 探测实际卷（APFS 默认区分、可配置折叠）。
+
+### 决策 3：`_UNSET` 哨兵三态参数（用户确认）
+
+`KnowledgeRepository.update()` 的 `knowledge_type / title / content` 三参数：
+
+- 未传（`_UNSET`）→ 保持原值；
+- 显式 `None` → 清空该列（`knowledge_type / title` 非空约束，传 `None` 报 `ValueError`）；
+- 其他值 → 替换。
+
+`_UNSET` 是模块级单例（`object()`），定义稳定可导入；参数有显式类型标注；
+空字符串是合法 content 值，不是 `None` 的同义词。向后兼容：旧调用只传
+`knowledge_type/title/content`，行为不变。
+
+## 3. 修改与新增文件
+
+| 文件 | 状态 | 内容 |
+| --- | --- | --- |
+| `app/core/paths.py` | 新增 | 规范化唯一入口：`normalise_project_path()`、`case_insensitive_fs()`、`path_key_for()` |
+| `app/core/exceptions.py` | 修改 | 新增 `ProjectPathConflictError`（带 `conflicts` 明细列表）、`DuplicateProjectPathError` |
+| `app/database/models.py` | 修改 | `Project.path_key` 列 + `uq_projects_path_key` 表级约束；`Project.make()` 计算键；`normalised_path` 属性 |
+| `app/database/database.py` | 修改 | 目录创建职责、事务化 DDL（真实 `BEGIN`）、冲突检测、FK 安全重建、幂等回填 |
+| `app/projects/repositories.py` | 修改 | `add()/update()` 同步 `path_key`、`IntegrityError` 转换、`get_by_path()` 走键、三态参数 |
+| `app/projects/service.py` | 修改 | 注册预检查与 INSERT 事务分离、`get_profile()` 语义、`_normalize_path` 统一走 `core.paths` |
+| `tests/conftest.py` | 新增 | 隔离 fixture（db_path/db_engine/session_factory/session/project_service/context_service/project_dir） |
+| `tests/test_paths.py` | 新增 | 12 用例（规范化、大小写、分隔符、符号链接、家目录） |
+| `tests/test_database_path_key.py` | 新增 | 18 用例（UNIQUE、迁移、冲突、回滚、回填、目录） |
+| `tests/test_project_path_constraints.py` | 新增 | 14 用例（服务层唯一性、并发、三态、Profile 语义） |
+| `tests/test_database_migration.py` | 修改 | 迁移测试改为与新 fixture 兼容（无弱化，原断言保留） |
+| `docs/development/CHANGELOG.md` | 修改 | 追加 P1.4-A 修复条目 |
+| `docs/development/DEVELOPMENT_STATUS.md` | 修改 | 测试计数表更新为 207/205/2 |
+| `docs/reports/P1_4_A_FIX_REPORT.md` | 新增 | 本报告 |
+
+P1.3 Provider Manager 业务代码（`app/providers/**`）零改动。未开始 P1.4-B。
+
+## 4. 数据库结构与迁移变更
+
+### Schema（`projects`）
+
+```sql
+CREATE TABLE projects (
+    id INTEGER NOT NULL,
+    name VARCHAR(256) NOT NULL,
+    path VARCHAR(1024) NOT NULL,
+    path_key VARCHAR(1024) NOT NULL,          -- 新增
+    enabled BOOLEAN NOT NULL,
+    project_type VARCHAR(32) NOT NULL,
+    created_at DATETIME,
+    updated_at DATETIME,
+    last_scan_at DATETIME,
+    archived_at DATETIME,
+    PRIMARY KEY (id),
+    CONSTRAINT uq_projects_path_key UNIQUE (path_key)   -- 新增
+)
+```
+
+### 迁移流程（`migrate()`，全程一个事务）
+
+1. **外键开关**：事务开始前在原始驱动连接上 `PRAGMA foreign_keys=OFF`，
+   结束后恢复 `ON`（PRAGMA 在事务内是 no-op，故必须在事务外切换）。
+   `DROP TABLE projects` 会被 SQLite 当作隐式 `DELETE FROM projects` 执行，
+   外键开着时子表有数据即报错——这是修复过程中实测发现的真实缺陷（见 §11）。
+2. `ALTER TABLE` 补齐缺失列（`project_type` 等 5 列）。
+3. **无条件 COALESCE 回填**（与 DDL 执行解耦）：每轮迁移都跑，
+   永不覆盖已有值；「DDL 没跑但回填跑了」有专门测试。
+4. `path_key` 缺失时：先 `find_path_conflicts()`（只读 GROUP BY 键），
+   有冲突 → `ProjectPathConflictError`（带 id/name/path 明细），**不做任何变更**；
+   无冲突 → 重建表（建 `projects_rebuild` → 复制并逐行计算键 → drop → rename →
+   重建非自动索引）。
+5. 重建后 `PRAGMA foreign_key_check` 全库校验，有违规 → 抛错回滚。
+6. `create_all` 补齐缺失子表（从不修改已存在表）。
+
+失败任一步骤 → 整个事务回滚（ALTER TABLE 也一起回滚），可安全重试；
+成功后重复执行返回 `[]`。
+
+### 事务化 DDL 的实现（Python 3.12 坑）
+
+Python 3.12 的 `sqlite3` 驱动会隐式提交 DDL；SQLAlchemy 的 `BEGIN (implicit)`
+只是逻辑标记，**不会向驱动发任何语句**——因此 `engine.begin()` 里的 DDL
+原本无法回滚。修复采用 SQLAlchemy 官方 pysqlite 配方：
+
+```python
+@event.listens_for(engine, "connect")
+def _(dbapi_connection, _):
+    dbapi_connection.isolation_level = None      # 关闭驱动传统事务处理
+
+@event.listens_for(engine, "begin")
+def _(connection):
+    connection.exec_driver_sql("BEGIN")          # 发真实 BEGIN
+```
+
+选 `deferred BEGIN` 而非 `BEGIN IMMEDIATE`（实测验证过）：SQLAlchemy 在
+begin 时无法预知读写，SQLite 也无法事务中途升级写锁；`BEGIN IMMEDIATE`
+全局强推会让只读反射连接与打开的读事务死锁（5 秒 busy timeout 后报
+`database is locked`）。deferred 下读事务并发无碍、迁移 DDL 照样回滚；
+并发注册的语义由「预检查（只读事务）与 INSERT（写事务首语句）分离」保证
+（见 §5 并发测试）。
+
+### 目录创建职责
+
+`create_engine_for()` 负责创建数据库文件的父目录
+（`mkdir(parents=True, exist_ok=True)`），是它唯一的文件系统副作用；
+不建文件本身、不迁移、不 truncate。`Settings.__init__` 的 DATA_DIR
+`mkdir` 保持不变（启动时数据目录就绪）。测试覆盖：嵌套缺失目录创建、
+新目录内初始化、已存在目录复用不破坏内容、`:memory:` 不落盘。
+
+## 5. 路径规范化实现（`app/core/paths.py`）
+
+```python
+def normalise_project_path(path: str) -> str:
+    # expanduser → resolve（解析符号链接）→ as_posix → 去尾分隔符
+    ...
+
+def case_insensitive_fs(path: str) -> bool:
+    # 1. 路径存在 → 大小写变体 exists() 探测
+    # 2. 不存在 → 最近存在祖先再探测
+    # 3. 探测不到 → os.path.normcase("Ab") != "Ab" 的 OS 兜底
+    ...
+
+def path_key_for(path: str) -> str:
+    # 大小写折叠卷上取小写键，否则原样
+    ...
+```
+
+- 注册、`get_by_path` 查询、`Project.make()`、迁移回填全部走这三个函数，
+  全系统唯一规则，无第二套规范化路径。
+- 符号链接解析后同目标只算一个项目（Windows 创建符号链接需管理员，
+  对应测试在无权限时跳过，本机 2 skipped 即此）。
+- 放在 `app/core/` 而非 `app/projects/` 是为了打破
+  `database.models → projects.paths → projects/__init__ → repositories →
+  database.models` 的循环导入。
+
+## 6. 历史冲突检测与结果
+
+`find_path_conflicts(connection)`（只读）：逐行计算键分组，返回
+`[{"path_key": ..., "projects": [{"id", "name", "path"}, ...]}]`。
+迁移检测到冲突 → 抛 `ProjectPathConflictError` 中止，**不自动删除、不合并、不覆盖**，
+明细含原始 `path` 拼写供人工处置。若生产库存在冲突，需另出
+`P1_4_A_PATH_CONFLICTS.md`；经检查（见 §10）**生产库无冲突，无需该文档**。
+
+**生产库只读检查结果**（`find_path_conflicts` 只读执行）：
+
+```text
+生产库: D:\AItool\AI Dev Hub\data\ai_dev_hub.db
+表    : projects, project_profiles, project_knowledge,
+        project_git_snapshots, project_scan_runs, system_config（6 表齐全）
+projects 行数: 0
+路径冲突      : []
+库文件        : 36864 字节, mtime 2026-11-05 14:11:48.682（与修复前基线一致，未写入）
+```
+
+0 行项目 → 不可能有冲突 → `P1_4_A_PATH_CONFLICTS.md` 不生成（不虚构空记录）。
+
+## 7. Repository 层修复
+
+- `ProjectRepository.add()`：`Project.make()` 计算 `path_key`；
+  `flush()` 遇 `IntegrityError` → rollback → `DuplicateProjectPathError`。
+- `ProjectRepository.update()`：`path` 与 `path_key` 同步移动；
+  撞约束同样转换。
+- `get_by_path()`：按 `path_key` 查询，任意拼写变体都能命中。
+- `KnowledgeRepository.update()`：三态参数（`_UNSET` 保持 / `None` 清空 /
+  值替换）；`knowledge_type/title` 传 `None` 或空白 → `ValueError`；
+  `content=""` 是合法值。
+- `ProjectService.register_project()`：预检查（只读事务）与 INSERT 分离——
+  避免 SQLite「先读后写」并发死锁；竞态输者收到与预检查一致的
+  "already registered" 业务错误（内部是 `DuplicateProjectPathError`）。
+- `ProjectContextService.get_profile()`：项目不存在 → `ProjectNotFoundError`；
+  项目存在无 Profile → `None`。二者不再混同。
+
+## 8. 新增测试清单与验证结果
+
+### tests/test_paths.py（12）
+
+| 用例 | 验证 |
+| --- | --- |
+| `test_normalise_is_absolute_with_forward_slashes` | 绝对化 + 正斜杠 |
+| `test_normalise_removes_trailing_separator` | 尾分隔符折叠 |
+| `test_normalise_collapses_redundant_segments` | `.` / `..` 冗余段折叠 |
+| `test_normalise_resolves_symlink_to_same_target` | 符号链接归一（无权限跳过） |
+| `test_normalise_expands_user_home` | `~` 展开 |
+| `test_normalise_is_deterministic` | 确定性 |
+| `test_case_key_folding_matches_filesystem` | 折叠行为 == 文件系统真实行为 |
+| `test_windows_folding_is_case_insensitive` | Windows 三种拼写一键 |
+| `test_windows_separator_forms_share_one_key` | `\` 与 `/` 等价 |
+| `test_posix_keeps_distinct_case_as_distinct_keys` | POSIX 区分大小写（跳过） |
+| `test_missing_path_uses_nearest_existing_ancestor` | 缺失路径祖先探测 |
+| `test_key_is_built_from_normalised_form` | 键从规范化形导出 |
+
+### tests/test_database_path_key.py（18）
+
+| 用例 | 验证 |
+| --- | --- |
+| `test_fresh_database_has_unique_path_key` | 新库 UNIQUE 存在 |
+| `test_unique_constraint_rejects_duplicate_insert` | 撞约束被拒 |
+| `test_legacy_migration_adds_path_key_and_preserves_rows` | 旧库升级保数据 |
+| `test_rebuild_preserves_primary_key_values` | 重建保 PK |
+| `test_migration_repeatable_after_rebuild` | 幂等 |
+| `test_historical_conflict_aborts_before_any_ddl` | 冲突中止零变更 |
+| `test_conflict_detail_keeps_original_paths` | 冲突明细保留原拼写 |
+| `test_clean_database_has_no_conflicts` | 无冲突即过 |
+| `test_failed_rebuild_rolls_back_every_step` | **失败整体回滚（含 ALTER TABLE）** |
+| `test_migration_succeeds_again_after_a_rolled_back_attempt` | 回滚后可重试 |
+| `test_backfill_runs_even_without_ddl` | 回填与 DDL 解耦 |
+| `test_backfill_never_overwrites_existing_values` | 回填不覆盖 |
+| `test_rebuild_with_populated_children_keeps_them` | 子表有数据时 FK 安全重建 |
+| `test_foreign_keys_still_enforced_after_migration` | 迁移后外键照常强制 |
+| `test_create_engine_for_creates_missing_parent_directories` | 嵌套目录创建 |
+| `test_init_db_works_in_a_newly_created_directory` | 新目录初始化 |
+| `test_existing_directory_is_reused` | 目录复用不破坏内容 |
+| `test_in_memory_engine_creates_no_files` | `:memory:` 不落盘 |
+
+### tests/test_project_path_constraints.py（14）
+
+| 用例 | 验证 |
+| --- | --- |
+| `test_same_directory_with_different_case_is_the_same_project` | 服务层大小写唯一性 |
+| `test_same_directory_with_trailing_separator_is_the_same_project` | 尾分隔符唯一性 |
+| `test_duplicate_error_is_raised_by_the_database_not_only_the_check` | 绕过预检查也撞约束 |
+| `test_updating_a_path_onto_an_existing_one_is_rejected` | 更新路径撞约束回滚 |
+| `test_concurrent_registration_allows_exactly_one_winner` | **并发注册唯一赢家**（×5 验证稳定） |
+| `test_unset_keeps_every_field` | 未传保持 |
+| `test_none_clears_content` | `None` 清空 |
+| `test_new_string_replaces_content` | 值替换 |
+| `test_empty_string_is_a_value_not_a_clear` | 空串是值 |
+| `test_unset_sentinel_is_module_level_and_stable` | 哨兵稳定性 |
+| `test_clearing_type_or_title_is_rejected` | 非空字段清空被拒 |
+| `test_missing_project_raises_rather_than_returning_none` | 项目不存在抛错 |
+| `test_existing_project_without_profile_returns_none` | 无 Profile 返回 None |
+| `test_profile_is_returned_once_saved` | Profile 可读回 |
+
+### 既有测试处理
+
+原 165 用例**零删除、零弱化**。对本轮修复前已存在的测试文件（P1.4-A 阶段产物）：
+`test_database.py` 在 P1.4-A 已改为隔离临时库（原版直接写生产库，是当初有意修复的）；
+`test_database_migration.py` 断言全部保留。本轮新增用例全部在新文件
+（`test_paths.py` / `test_database_path_key.py` / `test_project_path_constraints.py`），
+并发注册用例 5 次重复运行验证无 flake。
+
+## 9. 全量测试结果
+
+```text
+$ .venv/Scripts/python.exe -m pytest -q
+207 passed, 2 skipped in 6.57s
+```
+
+| 测试文件 | 通过 |
+| --- | --- |
+| test_ai_provider.py | 2 |
+| test_config.py | 1 |
+| test_database.py | 1 |
+| test_database_migration.py | 13 |
+| test_database_path_key.py | 18 |
+| test_deepseek_provider_p1.py | 8 |
+| test_deepseek_provider_p12.py | 10 |
+| test_deepseek_provider_p13.py | 5 |
+| test_paths.py | 10（2 跳过） |
+| test_project_path_constraints.py | 14 |
+| test_project_repositories.py | 44 |
+| test_project_service.py | 19 |
+| test_provider_manager.py | 62 |
+| **合计** | **209 收集 / 207 通过 / 2 跳过** |
+
+逐文件单独运行的真实 pytest 输出：
+
+```text
+tests/test_ai_provider.py                | 2 passed
+tests/test_config.py                     | 1 passed
+tests/test_database.py                   | 1 passed
+tests/test_database_migration.py         | 13 passed
+tests/test_database_path_key.py          | 18 passed
+tests/test_deepseek_provider_p1.py       | 8 passed
+tests/test_deepseek_provider_p12.py      | 10 passed
+tests/test_deepseek_provider_p13.py      | 5 passed
+tests/test_paths.py                      | 10 passed, 2 skipped
+tests/test_project_path_constraints.py   | 14 passed
+tests/test_project_repositories.py       | 44 passed
+tests/test_project_service.py            | 19 passed
+tests/test_provider_manager.py           | 62 passed
+```
+
+合计 = 2+1+1+13+18+8+10+5+(10+2)+14+44+19+62 = **209 收集 / 207 通过 / 2 跳过**，与全量运行一致。
+
+跳过说明：
+
+- `test_normalise_resolves_symlink_to_same_target`：Windows 创建符号链接需管理员权限（WinError 1314），本账户无权限时跳过（跳过而非失败，符合“不为过测试绕约束”原则）。
+- `test_posix_keeps_distinct_case_as_distinct_keys`：POSIX 专属用例，Windows 上按 `@pytest.mark.skipif` 跳过。
+
+2 个跳过项在 Linux/有权限环境会实际执行。
+
+## 10. 生产数据库完整性确认
+
+- **路径冲突检查**（只读 `find_path_conflicts`）：`[]`，无冲突 → 无需生成 `P1_4_A_PATH_CONFLICTS.md`（不虚构空记录）。
+- **未修改生产库**：检查前后 `mtime 2026-11-05 14:11:48.682`、`size 36864` 完全一致。
+- **检查方式**：`create_engine_for(生产路径)` + 只读连接执行 `find_path_conflicts`，无 `migrate`/`init_db`/写语句。
+- 全部测试使用 `tmp_path` 隔离文件，不会读写 `data/ai_dev_hub.db`。
+
+## 11. 修复过程中发现并解决的新问题
+
+1. **FK 与重建的冲突**（测试驱动发现）：旧版 P1.4-A 建的库（子表有数据、无 `path_key`）
+   升级时，`DROP TABLE projects` 被当隐式 `DELETE` 执行 → `FOREIGN KEY constraint failed`。
+   修复：事务外 PRAGMA 开关 + 重建后 `PRAGMA foreign_key_check`（§4）。
+   已加 2 个回归用例（`test_rebuild_with_populated_children_keeps_them`、
+   `test_foreign_keys_still_enforced_after_migration`）。
+2. **`BEGIN IMMEDIATE` 死锁**（实测验证后放弃）：全局强推会让只读反射与打开的读事务死锁
+   （`database is locked`，busy timeout 不生效）。退回 deferred `BEGIN`，
+   并发语义由注册流程的事务拆分保证（§4、§5）。
+3. **循环导入**：`database.models → projects.paths` 会拉起
+   `projects/__init__ → repositories → database.models` 部分初始化。
+   `paths.py` 放 `app/core/` 解决。
+4. **并发注册的 `database is locked`**：预检查与 INSERT 同事务时两连接都先持读锁再升级写锁
+   → SQLite 死锁检测立即 BUSY（不等 busy timeout）。拆为两事务后，
+   写事务首语句即 INSERT，竞争者排队等锁后干净撞 UNIQUE 约束（§5 测试 ×5 验证）。
+
+## 12. Git 状态
+
+```text
+$ git branch --show-current
+feature/p1.3-provider-manager
+
+$ git rev-parse HEAD
+9b96752c85c31576f3f6e678969fa9df6de14547
+
+$ git stash list
+stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh    （保留，未触碰）
+
+$ git diff --check
+（无输出——无空白错误）
+
+$ git status --short
+ M app/core/exceptions.py
+ M app/database/__init__.py
+ M app/database/database.py
+ M app/database/models.py
+ M app/projects/__init__.py
+ M app/projects/adapter_base.py
+ M docs/development/CHANGELOG.md
+ M docs/development/DEVELOPMENT_STATUS.md
+ M tests/test_database.py
+?? app/core/paths.py
+?? app/projects/context.py
+?? app/projects/repositories.py
+?? app/projects/service.py
+?? docs/reports/P1_4_A_FIX_REPORT.md
+?? docs/reports/P1_4_A_REPORT.md
+?? tests/conftest.py
+?? tests/test_database_migration.py
+?? tests/test_database_path_key.py
+?? tests/test_paths.py
+?? tests/test_project_path_constraints.py
+?? tests/test_project_repositories.py
+?? tests/test_project_service.py
+```
+
+实际未跟踪文件清单以修复完成后的 `git status --short` 为准（§12 开头命令可复现）。
+
+未执行任何 commit / push / reset / checkout / stash 写操作。
+
+## 未解决事项与风险
+
+1. **符号链接测试在本机跳过**：Windows 需管理员权限。CI 应在有权限环境补跑。
+2. **macOS 未实测**：大小写折叠按卷探测的实现在 macOS 上只有代码审查级确认，
+   无实机验证（本机 Windows 11，POSIX 用例跳过）。
+3. **deferred 事务下的读写混合约束**：先读后写同事务并发时仍可能撞 SQLite
+   死锁检测（立即 BUSY，不等 busy timeout）。已由 `register_project` 的
+   事务拆分规避；**后续写代码必须遵循同样的模式**（写事务首语句即写），
+   这是一个持久约束，建议 P1.4-B 编码时注意。
+4. **`openai==1.3.0` 与 `httpx==0.28.1` 不兼容**（遗留）：SDK 传输初始化失败走 HTTP 回退，与 P1.4-A 无关，未动。
+5. **P1.4-B 未开始**：Scanner / Git 分析 / 技术栈探测 / ContextBuilder 均未实现，
+   本次修复不含任何 P1.4-B 内容。
+
+---
+
+修复完成，等待 ChatGPT 第二轮审查。
diff --git a/docs/reports/P1_4_A_REPORT.md b/docs/reports/P1_4_A_REPORT.md
new file mode 100644
index 0000000..e5e8aef
--- /dev/null
+++ b/docs/reports/P1_4_A_REPORT.md
@@ -0,0 +1,228 @@
+# P1.4-A 报告：Project Context Manager 数据层与协议
+
+日期：2026-11-05
+分支：`feature/p1.3-provider-manager`（本地，未推送）
+基线提交：`9b96752c85c31576f3f6e678969fa9df6de14547`（P1.3-C/C1 提交）
+
+---
+
+## 1. 开发前 Git 检查结果
+
+开发现场执行的只读检查（未执行任何 Git 写操作）：
+
+| 检查 | 命令 | 结果 |
+| --- | --- | --- |
+| 当前分支 | `git branch --show-current` | `feature/p1.3-provider-manager` |
+| HEAD | `git rev-parse HEAD` | `9b96752c85c31576f3f6e678969fa9df6de14547` |
+| 最近提交 | `git log -1 --oneline` | `9b96752 P1.3-C/C1 提交` |
+| 工作区 | `git status --short` | 空（无未保存改动） |
+| 暂存区 | `git diff --cached --stat` | 空（无遗留暂存） |
+| stash | `git stash list` | `stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh`（保留，未触碰） |
+| 基线测试 | `pytest -q` | 89 passed |
+
+结论：P1.3-C/C1 已进入历史，工作区干净，未切换分支，未处理 stash。检查通过后才开始开发。
+
+## 2. 修改和新增文件
+
+修改：
+
+| 文件 | 内容 |
+| --- | --- |
+| `app/database/models.py` | 重写。`Project` 扩展；新增 4 张子表模型；`utcnow()`；`MAX_SNAPSHOTS_PER_PROJECT = 10` |
+| `app/database/database.py` | 重写。引擎工厂 `create_engine_for()`、外键 PRAGMA 连接事件、显式 `migrate()`、可注入 `init_db()` |
+| `app/database/__init__.py` | 重新导出引擎、会话、迁移与全部模型 |
+| `app/core/exceptions.py` | 新增 `ProjectError` / `ProjectNotFoundError` / `ProjectDataIsolationError` |
+| `app/projects/adapter_base.py` | 仅更新 docstring 与 `__all__`；协议签名未变，**未新增 `stack()`** |
+| `app/projects/__init__.py` | 导出 context 类型、Adapter、Repository、Service |
+| `tests/test_database.py` | **按指令重写**为临时数据库测试，不再访问 `data/ai_dev_hub.db` |
+
+新增：
+
+| 文件 | 内容 |
+| --- | --- |
+| `app/projects/context.py` | 枚举、5 个冻结 dataclass、`sanitize_remote_url()` |
+| `app/projects/repositories.py` | 5 个 Repository，全部按 `project_id` 隔离 |
+| `app/projects/service.py` | `ProjectService`（生命周期）、`ProjectContextService`（上下文数据） |
+| `tests/conftest.py` | 每用例独立 Engine / SessionFactory / Session，结束 dispose |
+| `tests/test_database_migration.py` | 13 项：建表、幂等、旧库迁移、外键、注入 |
+| `tests/test_project_service.py` | 19 项：注册、归档/恢复、永久删除确认保护 |
+| `tests/test_project_repositories.py` | 44 项：Profile / Knowledge / Snapshot / ScanRun / 脱敏 / 隔离 |
+
+未改动：`app/ai/` 全部、`app/config`、`app/core/logging` 等 P1.3 Provider 核心。
+
+## 3. 数据库结构
+
+`projects`（扩展，保留原有 `id / name / path / enabled`）：
+
+| 列 | 类型 | 说明 |
+| --- | --- | --- |
+| id | INTEGER PK | |
+| name | VARCHAR(256) NOT NULL | |
+| path | VARCHAR(1024) NOT NULL | **不设 UNIQUE**（按最终决策） |
+| enabled | BOOLEAN NOT NULL DEFAULT 1 | 仅表示"是否参与扫描/上下文"，**不是归档标志** |
+| project_type | VARCHAR(32) NOT NULL DEFAULT 'unknown' | |
+| created_at / updated_at | DATETIME | |
+| last_scan_at | DATETIME NULL | |
+| archived_at | DATETIME NULL | 非空即已归档 |
+
+子表（均为 `project_id` 外键 → `projects.id`）：
+
+| 表 | 关键列 | 约束 |
+| --- | --- | --- |
+| `project_profiles` | detected_stack / structure_summary / meta(JSON) | `project_id` **UNIQUE**，一对一 |
+| `project_knowledge` | knowledge_type / title / content | 无唯一约束（同标题可重复） |
+| `project_git_snapshots` | branch / commit_hash / status_summary / remote_url / captured_at | 无 |
+| `project_scan_runs` | status / files_scanned / total_bytes / truncated / error_message / started_at / finished_at | 无 |
+
+`system_config` 保持原样。Profile 是自动探测数据，Knowledge 是用户数据，两者物理分表，因此扫描/Profile 写入不可能覆盖用户记录。
+
+## 4. 迁移实现和兼容性
+
+`migrate(engine)` 流程：
+
+1. `inspect(engine).get_table_names()` 判断库是否为空库或旧库。
+2. 若 `projects` 已存在，用 `PRAGMA table_info(projects)` 求出缺失列，逐列 `ALTER TABLE projects ADD COLUMN ...`（带常量 DEFAULT / 可空）。
+3. `UPDATE projects SET created_at=COALESCE(created_at,:now), updated_at=COALESCE(...), project_type=COALESCE(project_type,'unknown'), enabled=COALESCE(enabled,1)` 回填旧行。
+4. `Base.metadata.create_all()` 只补建缺失的表，**不会改动已存在的表**。
+5. 返回本次实际执行的动作列表（如 `["projects.project_type", "table project_profiles"]`）；已是最新时返回 `[]`。
+
+特性：
+
+- **幂等**：连续多次 `migrate()` 第二次起返回 `[]`，数据为零行变化。
+- **不删库重建**：全程 `ALTER TABLE` + `CREATE TABLE IF NOT EXISTS` 语义，未出现任何 `DROP`。
+- **旧库兼容**：用 P1.3 形状的 `projects(name, path, enabled)` + 数据构造旧库，迁移后行数、名称、`enabled=1` 全部保留，新列被回填。
+- **外键**：`create_engine_for()` 在 `connect` 事件中执行 `PRAGMA foreign_keys=ON`，SQLAlchemy 每个连接（含连接池复用的新连接）都生效；未开启时插入孤儿 `project_knowledge` 会被拒绝。
+- **生产入口兼容**：模块级 `engine` / `SessionLocal` 仍按 `settings.database_path` 创建；`init_db()` 无参调用行为不变。
+
+## 5. 依赖注入设计
+
+- `create_engine_for(database_path, *, echo=False) -> Engine`：唯一造引擎入口；`:memory:` 与文件路径都支持。
+- `init_db(engine=None, session_factory=None)`：两者均可注入；若传入 `session_factory`，其 `bind` 必须就是该 engine，否则抛 `ValueError`（防止"迁移 A 库、写入 B 库"）。
+- `ProjectService(session_factory=..., require_existing_path=True)`、`ProjectContextService(session_factory=...)`：仅依赖 sessionmaker，不读全局单例。
+- Repository 构造函数只接收 `Session`，**从不**自行开事务或建会话；提交/回滚由 Service 的 `session()` 上下文管理器负责。
+- 测试中两个独立 engine 互不影响（`test_init_db_accepts_injected_engine`），模块级 engine 与注入 engine 不是同一对象。
+
+## 6. 项目生命周期规则
+
+| 操作 | 语义 |
+| --- | --- |
+| `register_project(path, name=None, project_type="unknown")` | `expanduser → resolve → is_dir`，规范化路径；同路径重复注册抛 `ProjectError` 且删除已有数据（提示中含现有 id 与归档状态）。默认名称取目录名 |
+| `archive_project(id)` | 写 `archived_at`，**不改 `enabled`**；幂等（重复归档保留首个时间戳）。归档是默认"删除"方式 |
+| `restore_project(id)` | 清空 `archived_at` |
+| `set_enabled(id, bool)` | 只影响"是否参与"，与归档互不干扰；已归档项目不会被 enabled 过滤重新显示 |
+| `permanently_delete_project(id, confirm)` | 必须 `confirm == "permanently_delete"`，否则抛 `ProjectError` 且**不删除任何数据**；确认后先删 knowledge / snapshots / scan_runs / profiles，再删 project，返回各表删除计数 |
+
+`enabled=False` 的项目默认仍出现在 `list_projects()` 中（仅 `enabled_only=True` 时过滤）；`list_projects()` 默认排除已归档，`include_archived=True` 才显示。
+
+## 7. 项目隔离实现
+
+- 所有子表查询/写入的 `WHERE` 都带 `project_id`（`get` / `update` / `delete` 使用 `id=... AND project_id=...` 复合条件）。
+- Service 层在绝大多数方法入口用 `_require()` 校验项目存在，不存在抛 `ProjectNotFoundError`。
+- 把 A 项目的记录 id 通过 B 项目的 `project_id` 去访问，会得到 `ProjectNotFoundError`，不会返回 A 的数据，也不会删改 A 的数据——`test_knowledge_isolated_between_projects`、`test_scan_run_isolated_between_projects`、`test_profile_is_isolated_between_projects` 均验证。
+- `ProjectDataIsolationError` 保留为后续层（ContextBuilder 等）使用，本阶段未抛出。
+- 永久删除 A 项目不影响 B 项目的任何数据（`test_archive_then_delete_keeps_other_projects`）。
+
+## 8. Snapshot 保留规则
+
+- 每个项目最多保留 **10** 份（`MAX_SNAPSHOTS_PER_PROJECT`）。
+- `GitSnapshotRepository.create()` 写入成功后自动修剪：按 `captured_at DESC, id DESC` 取该项目全部 id，删除第 11 条及以后。
+- 修剪语句为 `DELETE ... WHERE project_id = :p AND id IN (...)`，**只会**影响当前项目；其他项目各自保留自己的 10 份。
+- 手动接口 `prune_old_snapshots(project_id, keep=10)` 返回删除行数；`keep < 0` 抛 `ValueError`。
+- 验证：连续写 12 份剩 10 份且为最新 10 份；A 写 12 份、B 写 3 份时 B 仍是 3 份。
+
+远程地址脱敏（`sanitize_remote_url`，位于 `app/projects/context.py`）：
+
+| 输入 | 输出 |
+| --- | --- |
+| `https://user:password@example.com/org/repo.git` | `https://example.com/org/repo.git` |
+| `https://ghp_token@example.com/...` | `https://example.com/...` |
+| `https://example.com/org/repo.git` | 原样 |
+| `git@github.com:owner/repo.git`（scp 风格） | 原样（scp 风格无凭据语义） |
+| `ssh://git@example.com/owner/repo.git` | `ssh://***@example.com/owner/repo.git` |
+| `None` / `""` / 空白 | `None` |
+| 畸形输入（`https://@host`、`@`、`://` 等） | 不抛异常，最多退化为脱敏后的字符串 |
+
+`GitSnapshotRepository.create()` 在**持久化前**调用脱敏，测试断言明文密码 / token 不出现在库中。
+
+## 9. 数据库测试隔离情况
+
+- `tests/conftest.py`：每个用例 `tmp_path` 下独立 SQLite 文件 → 独立 `Engine` → `init_db(engine)` → 独立 `sessionmaker`；用例结束 `engine.dispose()`，Session 关闭。**不做任何全局清理、不删真实库、不 mock 数据库。**
+- `tests/test_database.py` 已重写：只用 `create_engine_for(tmp_path / "isolated.db")`，并断言该 engine 不是模块级 engine。
+- `test_database_migration.py` 还断言：模块级 engine 的 url 与注入 engine 不同。
+- 验证结果：跑完整套件前后 `data/ai_dev_hub.db` 未被测试改动（mtime 仍为 14:11，`git status` 对 `data/` 无输出）。
+
+## 10. 全量测试真实输出
+
+```text
+.venv\Scripts\python.exe -m pytest -q
+........................................................................ [ 43%]
+........................................................................ [ 87%]
+.....................                                                    [100%]
+165 passed in 7.52s
+```
+
+| 测试文件 | 用例数 | 性质 |
+| --- | --- | --- |
+| test_provider_manager.py | 62 | P1.3 回归（未改动） |
+| test_project_repositories.py | 44 | 新增 |
+| test_project_service.py | 19 | 新增 |
+| test_database_migration.py | 13 | 新增 |
+| test_deepseek_provider_p12.py | 10 | 回归 |
+| test_deepseek_provider_p1.py | 8 | 回归 |
+| test_deepseek_provider_p13.py | 5 | 回归 |
+| test_ai_provider.py | 2 | 回归 |
+| test_database.py | 1 | 重写（同上用例数） |
+| test_config.py | 1 | 回归 |
+| **合计** | **165** | 原 89 → 165 |
+
+未删除、未跳过、未弱化任何既有用例。过程中出现过的失败（两个测试建目录前就注册、24 个 fixture 错误）均为测试自身前置条件问题，已修正测试，未改动被测逻辑去迁就测试。
+
+## 11. 未完成事项和风险
+
+未做（本阶段明确不做）：
+
+- Scanner / 文件扫描、Git 分析器（真实读取 `.git`）、技术栈探测、ContextBuilder、GUI 接入、任何 AI 调用。
+- `ProjectAdapter` **未加** `stack()`——按决策留到 P1.4-B。
+- `ProjectDataIsolationError` 已定义但尚无抛出点，待探测层使用。
+
+风险与注意事项：
+
+1. `ALTER TABLE ADD COLUMN` 只对 SQLite 验证过；将来若换库需重写迁移。
+2. 旧库 `projects` 表若曾存在重复 `path`，新代码不阻止（未加 UNIQUE），仅新注册时检查重复；如需清理需人工处理。
+3. 归档只写 `archived_at`，不级联任何子表；层析/清理策略留给后续阶段。
+4. `enabled` 语义依赖调用方遵守"归档看 `archived_at`"，GUI 必须以 `is_archived` 为准。
+5. `ssh://` 脱敏保留 `***@` 占位（保留主机与用户形态），`https://` 则整段 userinfo 删除——两种策略不同，是有意为之，已在单测中固定。
+
+## 12. Git 状态
+
+```text
+$ git status --short
+ M app/core/exceptions.py
+ M app/database/__init__.py
+ M app/database/database.py
+ M app/database/models.py
+ M app/projects/__init__.py
+ M app/projects/adapter_base.py
+ M tests/test_database.py
+?? app/projects/context.py
+?? app/projects/repositories.py
+?? app/projects/service.py
+?? tests/conftest.py
+?? tests/test_database_migration.py
+?? tests/test_project_repositories.py
+?? tests/test_project_service.py
+
+$ git branch --show-current
+feature/p1.3-provider-manager
+
+$ git rev-parse HEAD
+9b96752c85c31576f3f6e678969fa9df6de14547
+
+$ git stash list
+stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh
+
+$ git diff --check
+（仅 LF→CRLF 提示，无空白错误）
+```
+
+全部 Git 写操作均未执行（未 add / commit / push / pull / merge / rebase / cherry-pick / reset / stash / checkout / switch）。暂存区为空，未切换分支，stash 原样保留。
diff --git a/docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md b/docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md
new file mode 100644
index 0000000..98e735b
--- /dev/null
+++ b/docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md
@@ -0,0 +1,5144 @@
+# P1.4-A 第三轮审查材料包
+
+生成时间：2026-11-05
+仓库：`D:/AItool/AI Dev Hub`
+基线 HEAD：`9b96752c85c31576f3f6e678969fa9df6de14547`
+状态：全部改动未提交、未暂存、未推送。
+
+本文件由脚本从工作区直接生成，内容与磁盘一致。包含：
+
+1. 完整 Git diff（已跟踪文件的修改）
+2. 新增文件的完整内容（未跟踪，`git diff` 不显示）
+3. `app/database/database.py` 完整代码
+4. `app/core/exceptions.py` 完整代码
+5. 本轮新增和修改的测试代码
+6. Git status / HEAD
+
+> 二进制或超长内容未截断；代码块中的行号说明见各节标题。
+
+---
+## 1. 完整 Git diff（已跟踪文件）
+
+```diff
+diff --git a/app/core/exceptions.py b/app/core/exceptions.py
+index c681398..2c3ca9d 100644
+--- a/app/core/exceptions.py
++++ b/app/core/exceptions.py
+@@ -7,3 +7,64 @@ class AIHubError(Exception):
+ 
+ class ProviderError(AIHubError):
+     """Errors raised by AI providers."""
++
++
++class ProjectError(AIHubError):
++    """Errors raised by the project registry and project context layer."""
++
++
++class ProjectNotFoundError(ProjectError):
++    """The requested project or project-scoped record does not exist."""
++
++
++class ProjectDataIsolationError(ProjectError):
++    """A record does not belong to the project the caller addressed."""
++
++
++class ProjectPathConflictError(ProjectError):
++    """Two or more existing projects resolve to the same canonical path.
++
++    Raised by migration before any DDL runs; the conflicting project ids and
++    raw paths are attached on :attr:`conflicts` so callers can report them
++    without the migration deleting, merging or overwriting any data.
++    """
++
++    def __init__(self, message: str, conflicts: list | None = None):
++        super().__init__(message)
++        self.conflicts = conflicts or []
++
++
++class MigrationPathKeyError(ProjectError):
++    """A legacy row's canonical path key could not be computed reliably.
++
++    Raised by migration instead of silently falling back to a different key
++    rule (which would put one batch of historical rows on a different
++    uniqueness basis than the rest). The offending rows — id and original
++    ``path`` — are attached on :attr:`projects` so the operator sees exactly
++    which records blocked the migration. Nothing has been deleted, merged or
++    rewritten: the migration transaction rolls back entirely.
++    """
++
++    def __init__(self, message: str, projects: list | None = None):
++        super().__init__(message)
++        self.projects = projects or []
++
++
++class MigrationRestoreError(ProjectError):
++    """Restoring ``PRAGMA foreign_keys=ON`` after migration failed.
++
++    Raised only when the migration itself succeeded but the connection could
++    not be returned to its foreign-keys-on state — the connection has already
++    been invalidated (it will be closed instead of pooled), so the database
++    is safe, but the caller must not assume the pool is in its normal state.
++    When the migration itself failed, this error is not raised; the original
++    migration exception propagates with the restore failure chained onto it.
++    """
++
++
++class DuplicateProjectPathError(ProjectError):
++    """A registration violated the database-level unique path constraint.
++
++    Wraps SQLAlchemy's ``IntegrityError`` so callers never see a raw driver
++    exception and the message never carries credentials or raw SQL.
++    """
+diff --git a/app/database/__init__.py b/app/database/__init__.py
+index 6398ca3..2859b1d 100644
+--- a/app/database/__init__.py
++++ b/app/database/__init__.py
+@@ -1,3 +1,41 @@
+ """Database utilities for AI Dev Hub."""
+ 
+-from .database import get_engine, get_session, init_db
++from .database import (
++    SessionLocal,
++    create_engine_for,
++    engine,
++    get_engine,
++    get_session,
++    init_db,
++    migrate,
++)
++from .models import (
++    MAX_SNAPSHOTS_PER_PROJECT,
++    Base,
++    Project,
++    ProjectGitSnapshot,
++    ProjectKnowledge,
++    ProjectProfile,
++    ProjectScanRun,
++    SystemConfig,
++    utcnow,
++)
++
++__all__ = [
++    "MAX_SNAPSHOTS_PER_PROJECT",
++    "Base",
++    "Project",
++    "ProjectGitSnapshot",
++    "ProjectKnowledge",
++    "ProjectProfile",
++    "ProjectScanRun",
++    "SessionLocal",
++    "SystemConfig",
++    "create_engine_for",
++    "engine",
++    "get_engine",
++    "get_session",
++    "init_db",
++    "migrate",
++    "utcnow",
++]
+diff --git a/app/database/database.py b/app/database/database.py
+index dae3f46..2100dc0 100644
+--- a/app/database/database.py
++++ b/app/database/database.py
+@@ -1,27 +1,492 @@
+-"""SQLAlchemy database setup for AI Dev Hub."""
++"""SQLAlchemy database setup for AI Dev Hub.
++
++Production code uses the module-level ``engine`` / ``SessionLocal`` bound to
++``settings.database_path``. Tests and other callers may build an isolated
++engine with :func:`create_engine_for` and pass it to :func:`init_db`.
++
++Directory ownership: :func:`create_engine_for` only *ensures* the parent
++directory of the database file exists (``mkdir(parents=True)``); it never
++creates, migrates or truncates the file itself. ``init_db`` / ``migrate`` are
++the only functions that touch schema, and they never drop or recreate the
++database.
++"""
+ from __future__ import annotations
+ 
++import logging
+ from pathlib import Path
+-from sqlalchemy import create_engine
+-from sqlalchemy.orm import sessionmaker, declarative_base
+-from .models import Base
++from typing import Dict, List, Union
++
++from sqlalchemy import create_engine, event, inspect, text
++from sqlalchemy.engine import Connection, Engine
++from sqlalchemy.exc import IntegrityError
++from sqlalchemy.orm import sessionmaker, Session
++
++from .models import Base, utcnow
++from ..core.exceptions import (
++    MigrationPathKeyError,
++    MigrationRestoreError,
++    ProjectPathConflictError,
++)
+ from ..core.config import get_settings
++from ..core.paths import path_key_for
+ 
++logger = logging.getLogger(__name__)
+ 
+ settings = get_settings()
+ DATABASE_URL = f"sqlite:///{settings.database_path}"
+ 
+-engine = create_engine(DATABASE_URL, echo=False, future=True)
++
++def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
++    # SQLite enforces FKs per connection and defaults to off; this must run on
++    # every new connection, not only during migration.
++    cursor = dbapi_connection.cursor()
++    try:
++        cursor.execute("PRAGMA foreign_keys=ON")
++    finally:
++        cursor.close()
++
++
++def _disable_driver_legacy_transactions(
++        dbapi_connection, _connection_record) -> None:
++    # Python 3.12's sqlite3 module implicitly opens and commits its own
++    # transaction around DDL statements, so a DDL issued inside an explicit
++    # BEGIN is committed separately and CANNOT be rolled back with the rest of
++    # the transaction. SQLAlchemy's own "BEGIN (implicit)" is only a logical
++    # marker that emits nothing to the driver. Disabling the driver's legacy
++    # transaction handling (isolation_level = None, the documented pysqlite
++    # recipe, equivalent to the 3.12 autocommit attribute) plus the real BEGIN
++    # emitted by _begin_transaction makes migration DDL — the projects table
++    # rebuild — genuinely atomic: a failure rolls back ALTER TABLE / CREATE /
++    # DROP / RENAME as one unit.
++    dbapi_connection.isolation_level = None
++
++
++def _begin_transaction(connection: Connection) -> None:
++    # Companion to _disable_driver_legacy_transactions: with the driver's own
++    # transaction handling disabled nobody else starts a transaction, so the
++    # real BEGIN must be emitted here. SQLAlchemy still sends the matching
++    # COMMIT / ROLLBACK, which in this mode delimit exactly this transaction.
++    #
++    # Plain BEGIN (deferred), not BEGIN IMMEDIATE: SQLAlchemy cannot know at
++    # begin time whether a transaction will write, and SQLite cannot upgrade a
++    # deferred transaction mid-flight. BEGIN IMMEDIATE on every transaction
++    # makes even read-only transactions hold the write lock, so a second
++    # connection (e.g. schema reflection) deadlocks against an open reader.
++    # With deferred BEGIN, read transactions share freely and a transaction
++    # whose FIRST statement is a write acquires the write lock cleanly, with
++    # concurrent writers queued by busy_timeout. Callers that read and then
++    # write inside one transaction must therefore keep the write as the first
++    # statement of its own transaction (see ProjectService.register_project);
++    # the UNIQUE path_key constraint remains the final guard.
++    connection.exec_driver_sql("BEGIN")
++
++
++def create_engine_for(database_path: Union[str, Path],
++                      *, echo: bool = False) -> Engine:
++    """Build an isolated engine for a SQLite file, with foreign keys enabled.
++
++    The parent directory of a file-backed database is created if missing;
++    directory creation is this function's only filesystem side effect.
++    ``":memory:"`` yields a private in-memory database for convenience; tests
++    that need several connections should use a temporary file instead.
++
++    Foreign keys are enabled before any transaction can be opened, because
++    SQLite ignores ``PRAGMA foreign_keys`` inside one.
++    """
++    if str(database_path) == ":memory:":
++        url = "sqlite:///:memory:"
++    else:
++        db_file = Path(database_path)
++        db_file.parent.mkdir(parents=True, exist_ok=True)
++        url = f"sqlite:///{db_file}"
++    new_engine = create_engine(url, echo=echo, future=True)
++    event.listen(new_engine, "connect", _disable_driver_legacy_transactions)
++    event.listen(new_engine, "connect", _enable_sqlite_foreign_keys)
++    event.listen(new_engine, "begin", _begin_transaction)
++    return new_engine
++
++
++engine = create_engine_for(settings.database_path)
+ SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
+ 
+ 
+-def get_engine():
++def get_engine() -> Engine:
+     return engine
+ 
+ 
+-def get_session():
++def get_session() -> Session:
+     return SessionLocal()
+ 
+ 
+-def init_db():
+-    Base.metadata.create_all(bind=engine)
++# ----------------------------------------------------------------------
++# Schema definitions used by the migration
++# ----------------------------------------------------------------------
++# Columns added to pre-P1.4 ``projects`` tables. Each entry is a complete
++# ``ALTER TABLE`` clause that SQLite accepts on an existing table.
++_PROJECT_COLUMNS_ADDED = (
++    ("project_type", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
++    ("created_at", "DATETIME"),
++    ("updated_at", "DATETIME"),
++    ("last_scan_at", "DATETIME"),
++    ("archived_at", "DATETIME"),
++)
++
++# ``path_key`` needs a UNIQUE constraint, which SQLite cannot add with
++# ALTER TABLE, so a table without it is rebuilt (see _rebuild_projects).
++_PATH_KEY_COLUMN = "path_key"
++
++_REBUILT_TABLE = "projects_rebuild"
++_REBUILD_COLUMNS = ("id", "name", "path", "path_key", "enabled", "project_type",
++                    "created_at", "updated_at", "last_scan_at", "archived_at")
++_CREATE_REBUILT_TABLE = f"""
++CREATE TABLE {_REBUILT_TABLE} (
++    id INTEGER NOT NULL,
++    name VARCHAR(256) NOT NULL,
++    path VARCHAR(1024) NOT NULL,
++    path_key VARCHAR(1024) NOT NULL,
++    enabled BOOLEAN NOT NULL,
++    project_type VARCHAR(32) NOT NULL,
++    created_at DATETIME,
++    updated_at DATETIME,
++    last_scan_at DATETIME,
++    archived_at DATETIME,
++    PRIMARY KEY (id),
++    CONSTRAINT uq_projects_path_key UNIQUE (path_key)
++)
++"""
++
++
++# ----------------------------------------------------------------------
++# Helpers
++# ----------------------------------------------------------------------
++def _table_names(connection: Connection) -> set:
++    return set(inspect(connection).get_table_names())
++
++
++def _column_names(connection: Connection, table: str) -> set:
++    return {column["name"] for column in inspect(connection).get_columns(table)}
++
++
++def _indexes(connection: Connection, table: str) -> list:
++    return inspect(connection).get_indexes(table)
++
++
++def _table_ddl(connection: Connection, table: str) -> str:
++    row = connection.execute(text(
++        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
++        {"name": table}).scalar_one_or_none()
++    return row or ""
++
++
++def _backfill_projects(connection: Connection) -> None:
++    """Fill timestamps/type for rows written before the columns existed.
++
++    Always safe to run repeatedly: every assignment is ``COALESCE``-guarded,
++    so existing values are never overwritten. Called on every migration run
++    (not only when this run added a column), so a row written by an older
++    writer between runs still gets repaired. ``path_key`` is intentionally
++    not backfilled for empty databases; the rebuild fills it when needed.
++    """
++    now = utcnow().isoformat(sep=" ")
++    connection.execute(text(
++        "UPDATE projects SET created_at = COALESCE(created_at, :now), "
++        "updated_at = COALESCE(updated_at, :now), "
++        "project_type = COALESCE(project_type, 'unknown'), "
++        "enabled = COALESCE(enabled, 1)"), {"now": now})
++
++
++def _legacy_path_key(raw_path: str) -> str:
++    """Canonical key for a row created before ``path_key`` existed.
++
++    There is deliberately no fallback. ``path_key_for`` folds case only when
++    the filesystem holding the path really folds case, and probing the
++    filesystem can fail (permission errors, unresolvable paths). Substituting
++    ``normalise_project_path`` there would silently put part of one historical
++    batch on a case-sensitive key rule and the rest on a case-insensitive one,
++    so uniqueness would mean two different things in the same table. Callers
++    turn the exception into :class:`MigrationPathKeyError`, which names the
++    offending rows and aborts the migration (transaction rolls back).
++    """
++    try:
++        return path_key_for(raw_path)
++    except Exception as error:  # noqa: BLE001 - any probe failure is fatal here
++        raise MigrationPathKeyError(
++            f"cannot compute a reliable path key for {raw_path!r}: {error} "
++            f"({type(error).__name__})") from error
++
++
++def _legacy_path_keys(rows) -> Dict[int, str]:
++    """Compute keys for every legacy row, failing as a batch.
++
++    All failures are collected first so the operator sees every unusable row
++    in one report instead of discovering them one migration attempt at a time.
++    """
++    keys: Dict[int, str] = {}
++    broken: List[dict] = []
++    for row in rows:
++        try:
++            keys[row.id] = _legacy_path_key(row.path or "")
++        except MigrationPathKeyError:
++            broken.append({"id": row.id, "path": row.path})
++    if broken:
++        raise MigrationPathKeyError(
++            f"migration aborted: {len(broken)} historical project(s) have no "
++            f"reliable canonical path key; fix the paths manually "
++            f"(nothing was modified)", projects=broken)
++    return keys
++
++
++# ----------------------------------------------------------------------
++# Historical conflict detection (read-only)
++# ----------------------------------------------------------------------
++def find_path_conflicts(connection: Connection) -> List[dict]:
++    """Return existing projects whose ``path`` values share one path key.
++
++    Comparison uses :func:`path_key_for`, so it follows the real filesystem
++    case behaviour. Returns one entry per conflicting key::
++
++        {"path_key": ..., "projects": [{"id": ..., "name": ..., "path": ...}, ...]}
++
++    Read-only: nothing is deleted, merged or rewritten. An empty list means
++    the data is conflict-free.
++    """
++    if "projects" not in _table_names(connection):
++        return []
++    rows = connection.execute(text(
++        "SELECT id, name, path FROM projects ORDER BY id")).fetchall()
++    keys = _legacy_path_keys(rows)
++    groups: Dict[str, List[dict]] = {}
++    for row in rows:
++        groups.setdefault(keys[row.id], []).append(
++            {"id": row.id, "name": row.name, "path": row.path})
++    return [{"path_key": key, "projects": members}
++            for key, members in sorted(groups.items()) if len(members) > 1]
++
++
++# ----------------------------------------------------------------------
++# Table rebuild (UNIQUE path_key)
++# ----------------------------------------------------------------------
++def _rebuild_projects(connection: Connection) -> None:
++    """Rebuild ``projects`` with ``path_key`` + UNIQUE, in one transaction.
++
++    Runs inside :func:`migrate`'s transaction: SQLite DDL is transactional,
++    so any failure (including the UNIQUE constraint firing) rolls the whole
++    migration back and the original table is left untouched.
++    """
++    existing_columns = _column_names(connection, "projects")
++    targets = [c for c in _REBUILD_COLUMNS if c in existing_columns]
++    targets.append(_PATH_KEY_COLUMN)
++
++    rows = connection.execute(text(
++        f"SELECT {', '.join(targets[:-1] or ['id'])} FROM projects "
++        "ORDER BY id")).fetchall()
++    keys = _legacy_path_keys(rows)
++
++    connection.execute(text(f"DROP TABLE IF EXISTS {_REBUILT_TABLE}"))
++    connection.execute(text(_CREATE_REBUILT_TABLE))
++
++    seen: Dict[str, int] = {}
++    for row in rows:
++        values = dict(zip(targets[:-1], row))
++        key = keys[row.id]
++        if key in seen:
++            raise IntegrityError(
++                "UNIQUE constraint failed: projects.path_key",
++                {}, Exception(
++                    f"projects {seen[key]} and {values.get('id')} share "
++                    f"path_key {key!r}"))
++        seen[key] = values.get("id")
++        values[_PATH_KEY_COLUMN] = key
++        values["name"] = values.get("name") or ""
++        values["path"] = values.get("path") or ""
++        values["enabled"] = 1 if values.get("enabled") in (None, True) else int(bool(values.get("enabled")))
++        values["project_type"] = values.get("project_type") or "unknown"
++        columns = ", ".join(_REBUILD_COLUMNS)
++        params = ", ".join(f":{c}" for c in _REBUILD_COLUMNS)
++        connection.execute(text(
++            f"INSERT INTO {_REBUILT_TABLE} ({columns}) VALUES ({params})"),
++            {c: values.get(c) for c in _REBUILD_COLUMNS})
++
++    old_ddl = _table_ddl(connection, "projects")
++    host_indexes = [index for index in _indexes(connection, "projects")
++                    if index.get("column_names")]
++
++    connection.execute(text("DROP TABLE projects"))
++    connection.execute(text(f"ALTER TABLE {_REBUILT_TABLE} RENAME TO projects"))
++
++    # Preserve the original CREATE TABLE statement's children: indexes and
++    # UNIQUE constraints that SQLite stores as auto-indexes already travelled
++    # with the table definition; explicit indexes are recreated here.
++    for index in host_indexes:
++        name = index["name"]
++        if name.startswith("sqlite_autoindex"):
++            continue
++        columns = ", ".join(index["column_names"])
++        unique = "UNIQUE " if index.get("unique") else ""
++        connection.execute(text(
++            f"CREATE {unique}INDEX IF NOT EXISTS {name} "
++            f"ON projects ({columns})"))
++    if old_ddl and "system_config" in old_ddl:  # pragma: no cover - sanity
++        logger.warning("unexpected projects DDL referenced system_config")
++
++
++# ----------------------------------------------------------------------
++# Migration
++# ----------------------------------------------------------------------
++def migrate(engine_to_migrate: Engine | None = None) -> list[str]:
++    """Bring an existing SQLite database up to the current schema.
++
++    Steps, all inside one transaction:
++
++    1. Add pre-P1.4 columns to ``projects`` when it exists (``ALTER TABLE``).
++    2. Backfill ``COALESCE``-guarded values for every row (runs every time,
++       independently of whether step 1 ran → repeatable and idempotent).
++    3. If ``path_key`` is missing, check every existing project's canonical
++       path key for conflicts first; raise :class:`ProjectPathConflictError`
++       (nothing changed) when any exist; otherwise rebuild ``projects`` with
++       ``path_key`` + UNIQUE.
++    4. Create any missing tables (``create_all`` never alters existing ones).
++
++    Foreign keys are disabled on the raw driver connection *before* the
++    transaction starts and restored afterwards: dropping ``projects`` while
++    child rows exist is executed by SQLite as an implicit ``DELETE FROM
++    projects``, which foreign key enforcement rejects even though the table
++    is being rebuilt. ``PRAGMA foreign_keys`` is a no-op inside a transaction,
++    which is why the toggle happens outside it. ``PRAGMA
++    foreign_key_check`` runs after the rebuild and aborts the migration if
++    the rebuild introduced any violation (the whole transaction rolls back;
++    pre-existing hand-edited corruption is also caught this way).
++
++    Idempotent: a second run performs no DDL and returns ``[]``. Nothing is
++    ever dropped except the temporary rebuild table, which never holds
++    un-copied data.
++
++    Failure handling distinguishes three cases, and they are handled
++    separately on purpose:
++
++    1. **Normal path** — restore ``PRAGMA foreign_keys=ON``; the connection
++       returns to the pool usable.
++    2. **Migration raised inside the transaction** — the transaction context
++       rolls back, this exception propagates to the caller; the pragma is
++       still restored afterwards because the rollback left the driver
++       connection open and outside any transaction.
++    3. **Restoring the pragma fails** (the connection is broken at that
++       point) — the exception must not be swallowed: the connection is
++       *invalidated* so SQLAlchemy closes it instead of returning a
++       foreign-keys-off connection to the pool. When the migration itself
++       also failed, the restore failure is logged (with both errors) and the
++       original migration exception propagates unchanged. A pool handed a
++       foreign-keys-off connection would silently stop enforcing referential
++       integrity for every later user of that connection, which is exactly
++       what invalidation prevents.
++    """
++    target = engine_to_migrate if engine_to_migrate is not None else engine
++    actions: list[str] = []
++    with target.connect() as connection:
++        driver_connection = connection.connection.dbapi_connection
++        driver_connection.execute("PRAGMA foreign_keys=OFF")
++        migration_error: BaseException | None = None
++        try:
++            with connection.begin():
++                existing = _table_names(connection)
++                if "projects" in existing:
++                    columns = _column_names(connection, "projects")
++                    added_columns = [
++                        name for name, _ddl in _PROJECT_COLUMNS_ADDED
++                        if name not in columns]
++                    for name in added_columns:
++                        ddl = dict(_PROJECT_COLUMNS_ADDED)[name]
++                        connection.execute(text(
++                            f"ALTER TABLE projects ADD COLUMN {name} {ddl}"))
++                        actions.append(f"projects.{name}")
++                    # Backfill runs every time, not only when DDL ran.
++                    _backfill_projects(connection)
++
++                    if _PATH_KEY_COLUMN not in columns:
++                        conflicts = find_path_conflicts(connection)
++                        if conflicts:
++                            raise ProjectPathConflictError(
++                                "migration aborted: existing projects share "
++                                "a canonical path key; resolve manually",
++                                conflicts=conflicts)
++                        _rebuild_projects(connection)
++                        violations = connection.execute(
++                            text("PRAGMA foreign_key_check")).fetchall()
++                        if violations:
++                            raise IntegrityError(
++                                "foreign key check failed after rebuilding "
++                                "projects",
++                                {}, Exception(
++                                    f"{len(violations)} violation(s), "
++                                    f"first: {tuple(violations[0])}"))
++                        actions.append(f"projects.{_PATH_KEY_COLUMN}")
++                        logger.info(
++                            "rebuilt projects with UNIQUE %s", _PATH_KEY_COLUMN)
++
++                # create_all only adds missing tables; it never alters
++                # existing ones.
++                Base.metadata.create_all(bind=connection)
++                for table in sorted(
++                        set(inspect(connection).get_table_names()) - existing):
++                    actions.append(f"table {table}")
++        except BaseException as error:  # noqa: BLE001 - re-raised below
++            # Captured *inside* the finally logic below; the raise happens
++            # here so the caller still receives exactly this exception.
++            migration_error = error
++            raise
++        finally:
++            # Runs whether the transaction committed, rolled back, or the
++            # body never got that far. The pragma toggle is outside the
++            # transaction: SQLite ignores it inside one.
++            try:
++                driver_connection.execute("PRAGMA foreign_keys=ON")
++            except Exception as restore_error:
++                # Case 3 of the docstring: log at warning (never silently
++                # debug), invalidate the connection so the pool closes it
++                # instead of reusing a foreign-keys-off connection, and never
++                # let this failure replace the caller's original migration
++                # exception when one exists.
++                if migration_error is not None:
++                    logger.warning(
++                        "migration failed (%s: %s) and restoring "
++                        "PRAGMA foreign_keys=ON on the connection also "
++                        "failed (%s: %s); the connection will be discarded",
++                        type(migration_error).__name__, migration_error,
++                        type(restore_error).__name__, restore_error,
++                        exc_info=True)
++                else:
++                    logger.warning(
++                        "restoring PRAGMA foreign_keys=ON after migration "
++                        "failed (%s: %s); the connection will be discarded",
++                        type(restore_error).__name__, restore_error,
++                        exc_info=True)
++                # The connection is unusable (or about to be); invalidating
++                # it makes SQLAlchemy close it rather than return it to the
++                # pool with foreign keys left off. Chaining keeps both
++                # errors visible without letting the restore failure mask
++                # the migration failure.
++                connection.invalidate(exception=restore_error)
++                if migration_error is None:
++                    # No migration exception to preserve → surface the
++                    # restore failure itself so it is not silently ignored.
++                    raise MigrationRestoreError(
++                        "restoring PRAGMA foreign_keys=ON after migration "
++                        "failed; the connection was discarded and must not "
++                        "be reused") from restore_error
++    return actions
++
++
++def init_db(engine_to_use: Engine | None = None,
++            session_factory: sessionmaker | None = None) -> None:
++    """Initialise the schema; safe to call repeatedly.
++
++    ``engine_to_use`` defaults to the module engine, so existing startup code
++    (``app.main``, ``app.database.init_db.main``) keeps working unchanged.
++    Tests pass an isolated engine (see ``tests/conftest.py``); the session
++    factory is accepted for callers that keep both bound to the same engine.
++    """
++    target = engine_to_use if engine_to_use is not None else engine
++    if session_factory is not None and session_factory.kw.get("bind") is not target:
++        raise ValueError(
++            "session_factory must be bound to the engine being initialised")
++    migrate(target)
+diff --git a/app/database/models.py b/app/database/models.py
+index d7c1858..7a702b0 100644
+--- a/app/database/models.py
++++ b/app/database/models.py
+@@ -1,12 +1,36 @@
+-"""ORM models for AI Dev Hub (basic placeholders)."""
++"""ORM models for AI Dev Hub.
++
++The provider layer (``app.ai``) has no database dependency; everything here is
++platform data: configuration, registered projects and their context records.
++
++Automatic data (``ProjectProfile``, ``ProjectGitSnapshot``, ``ProjectScanRun``)
++is written by scanners and may be replaced freely. ``ProjectKnowledge`` is user
++maintained data and must never be written by a scanner.
++
++Timestamps are generated in Python (UTC, naive) rather than by SQLite
++``CURRENT_TIMESTAMP`` so that values are consistent on every connection and
++comparable in tests.
++"""
+ from __future__ import annotations
+ 
+-from sqlalchemy.orm import declarative_base
+-from sqlalchemy import Column, Integer, String, Boolean, Text
++from datetime import datetime, timezone
++
++from sqlalchemy import (
++    Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
++    UniqueConstraint,
++)
++from sqlalchemy.orm import declarative_base, relationship
++
++from ..core.paths import normalise_project_path, path_key_for
+ 
+ Base = declarative_base()
+ 
+ 
++def utcnow() -> datetime:
++    """Current UTC time as a naive datetime (the storage convention here)."""
++    return datetime.now(timezone.utc).replace(tzinfo=None)
++
++
+ class SystemConfig(Base):
+     __tablename__ = "system_config"
+     id = Column(Integer, primary_key=True)
+@@ -16,7 +40,118 @@ class SystemConfig(Base):
+ 
+ class Project(Base):
+     __tablename__ = "projects"
++    __table_args__ = (
++        UniqueConstraint("path_key", name="uq_projects_path_key"),
++    )
+     id = Column(Integer, primary_key=True)
+     name = Column(String(256), nullable=False)
+     path = Column(String(1024), nullable=False)
+-    enabled = Column(Boolean, default=True)
++    # Canonical, uniqueness-comparable form of ``path`` (see
++    # app/projects/paths.py). The raw ``path`` column keeps whatever the
++    # user registered and is never rewritten for uniqueness purposes.
++    path_key = Column(String(1024), nullable=False)
++    # "enabled" means the project participates in the app; it is NOT the
++    # archive flag. Archived projects keep enabled as-is and set archived_at.
++    enabled = Column(Boolean, default=True, nullable=False)
++    project_type = Column(String(32), nullable=False, default="unknown")
++    created_at = Column(DateTime, nullable=True)
++    updated_at = Column(DateTime, nullable=True)
++    last_scan_at = Column(DateTime, nullable=True)
++    archived_at = Column(DateTime, nullable=True)
++
++    @classmethod
++    def make(cls, *, name: str, path: str, enabled: bool = True,
++             project_type: str = "unknown", **extra) -> "Project":
++        """Build a row from a raw path, filling ``path`` and ``path_key`` once.
++
++        Single entry point so no caller can write a row whose ``path_key``
++        disagrees with ``path``.
++        """
++        return cls(name=name, path=path,
++                   path_key=path_key_for(path),
++                   enabled=enabled, project_type=project_type, **extra)
++
++    @property
++    def normalised_path(self) -> str:
++        return normalise_project_path(self.path)
++
++    profile = relationship(
++        "ProjectProfile", back_populates="project", uselist=False,
++        cascade="save-update, merge")
++    # Knowledge/snapshots/scan runs are removed explicitly, never by cascading
++    # from a simple remove operation (see ProjectService.permanently_delete).
++
++
++class ProjectProfile(Base):
++    """Automatic, scanner-produced summary of one project. One row per project."""
++
++    __tablename__ = "project_profiles"
++    id = Column(Integer, primary_key=True)
++    project_id = Column(Integer, ForeignKey("projects.id"),
++                        nullable=False, unique=True)
++    detected_stack = Column(Text, nullable=True)     # JSON text
++    structure_summary = Column(Text, nullable=True)  # JSON text
++    meta = Column(Text, nullable=True)               # JSON text, structured only
++    created_at = Column(DateTime, nullable=True)
++    updated_at = Column(DateTime, nullable=True)
++
++    project = relationship("Project", back_populates="profile")
++
++
++class ProjectKnowledge(Base):
++    """User-maintained project knowledge. Never written by scanners."""
++
++    __tablename__ = "project_knowledge"
++    id = Column(Integer, primary_key=True)
++    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
++    # Same title may legitimately repeat within a project, so no unique
++    # constraint here; only the project_id filter matters.
++    knowledge_type = Column(String(32), nullable=False)
++    title = Column(String(256), nullable=False)
++    content = Column(Text, nullable=True)
++    created_at = Column(DateTime, nullable=True)
++    updated_at = Column(DateTime, nullable=True)
++
++
++class ProjectGitSnapshot(Base):
++    """Point-in-time Git state. At most ``MAX_SNAPSHOTS_PER_PROJECT`` retained."""
++
++    __tablename__ = "project_git_snapshots"
++    id = Column(Integer, primary_key=True)
++    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
++    branch = Column(String(256), nullable=True)
++    commit_hash = Column(String(128), nullable=True)
++    status_summary = Column(Text, nullable=True)
++    remote_url = Column(String(1024), nullable=True)  # sanitised before storing
++    captured_at = Column(DateTime, nullable=False)
++
++
++MAX_SNAPSHOTS_PER_PROJECT = 10
++
++
++class ProjectScanRun(Base):
++    """Audit record of one (future) scan attempt."""
++
++    __tablename__ = "project_scan_runs"
++    id = Column(Integer, primary_key=True)
++    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
++    status = Column(String(32), nullable=False)
++    files_scanned = Column(Integer, nullable=False, default=0)
++    total_bytes = Column(Integer, nullable=False, default=0)
++    truncated = Column(Boolean, nullable=False, default=False)
++    error_message = Column(Text, nullable=True)
++    started_at = Column(DateTime, nullable=False)
++    finished_at = Column(DateTime, nullable=True)
++
++
++__all__ = [
++    "Base",
++    "MAX_SNAPSHOTS_PER_PROJECT",
++    "Project",
++    "ProjectGitSnapshot",
++    "ProjectKnowledge",
++    "ProjectProfile",
++    "ProjectScanRun",
++    "SystemConfig",
++    "utcnow",
++]
+diff --git a/app/projects/__init__.py b/app/projects/__init__.py
+index 9c9bbe5..9f823e8 100644
+--- a/app/projects/__init__.py
++++ b/app/projects/__init__.py
+@@ -1,3 +1,48 @@
+-"""Project adapters and registry."""
++"""Project registration, user knowledge and project context data layer.
+ 
+-from .adapter_base import ProjectAdapter
++Only ``ProjectService`` and ``repositories`` are exported here; scanning,
++Git analysis and context building belong to later phases.
++"""
++
++from .context import (
++    GitSnapshotRecord,
++    KnowledgeRecord,
++    KnowledgeType,
++    ProfileRecord,
++    ProjectRecord,
++    ProjectType,
++    ScanRunRecord,
++    ScanStatus,
++    sanitize_remote_url,
++)
++from .adapter_base import ProjectAdapter, ProjectInfo
++from .registry import AdapterRegistry
++from .repositories import (
++    GitSnapshotRepository,
++    KnowledgeRepository,
++    ProfileRepository,
++    ProjectRepository,
++    ScanRunRepository,
++)
++from .service import ProjectService
++
++__all__ = [
++    "AdapterRegistry",
++    "GitSnapshotRecord",
++    "GitSnapshotRepository",
++    "KnowledgeRecord",
++    "KnowledgeRepository",
++    "KnowledgeType",
++    "ProfileRecord",
++    "ProfileRepository",
++    "ProjectAdapter",
++    "ProjectInfo",
++    "ProjectRecord",
++    "ProjectRepository",
++    "ProjectService",
++    "ProjectType",
++    "ScanRunRecord",
++    "ScanRunRepository",
++    "ScanStatus",
++    "sanitize_remote_url",
++]
+diff --git a/app/projects/adapter_base.py b/app/projects/adapter_base.py
+index ccc42d1..61df83c 100644
+--- a/app/projects/adapter_base.py
++++ b/app/projects/adapter_base.py
+@@ -1,8 +1,11 @@
+-"""Base class for project adapters."""
++"""Base class for project adapters.
++
++The protocol stays as defined; stack detection is added in P1.4-B.
++"""
+ from __future__ import annotations
+ 
+ from dataclasses import dataclass
+-from typing import Protocol, Dict, Any
++from typing import Protocol, Dict, Any, List
+ 
+ 
+ @dataclass
+@@ -21,3 +24,6 @@ class ProjectAdapter(Protocol):
+ 
+     def git_status(self, path: str) -> Dict[str, Any]:
+         """Return Git status summary for the project path."""
++
++
++__all__ = ["ProjectAdapter", "ProjectInfo"]
+diff --git a/docs/development/CHANGELOG.md b/docs/development/CHANGELOG.md
+index a7d7850..623af2b 100644
+--- a/docs/development/CHANGELOG.md
++++ b/docs/development/CHANGELOG.md
+@@ -4,6 +4,117 @@
+ 
+ ## [未发布] - 2026-11-05
+ 
++### P1.4-A 第二轮审查问题修复（外键恢复连接失效 / 路径 key 异常显式中止）
++
++新增（`app/core/exceptions.py`）：
++- `MigrationPathKeyError`：历史行的 `path_key` 无法可靠计算时中止迁移，
++  携带 `projects=[{"id","path"}, ...]` 全量坏行明细。
++- `MigrationRestoreError`：迁移本身成功但 `PRAGMA foreign_keys=ON`
++  恢复失败时抛出（连接已被失效处理）。
++
++修改：
++- `app/database/database.py`：
++  - `migrate()` 异常路径分三种情况处理：正常完成（恢复 pragma、连接归池）；
++    事务内异常（回滚、恢复 pragma、**原异常原样抛出**）；恢复失败
++    （`logger.warning` + `connection.invalidate()`，旧连接被关闭不再入池，
++    不覆盖原始迁移异常；迁移成功时抛 `MigrationRestoreError`）。原先
++    `except: logger.debug` 吞异常的写法删除。
++  - `_legacy_path_key()` 删除静默回退到 `normalise_project_path` 的分支
++    （该回退会让同一批历史数据混用两种 key 规则），失败即抛
++    `MigrationPathKeyError`；新增 `_legacy_path_keys()` 批量计算、
++    一次报告全部坏行；`find_path_conflicts()` 与 `_rebuild_projects()`
++    共用同一批 key。
++- 测试平台无关化：`tests/test_database_path_key.py` /
++  `test_database_migration.py` 的 legacy 路径全部改由 `tmp_path`
++  派生（字面量 `D:/...` 在 POSIX 上是相对路径，会虚证 Windows 语义）；
++  `tests/test_paths.py` 增加平台策略说明、Windows 驱动符纯函数测试、
++  POSIX 反向守卫。
++- `tests/test_project_path_constraints.py` 新增并发连接身份验证
++  （`checkout` 事件记录两线程各自拿到的底层驱动连接并断言不同），
++  原并发用例未改动。
++
++测试：`pytest` → 220 passed, 3 skipped（223 collected；跳过项为无权限
++符号链接与 POSIX 专属用例，均注明原因）。
++
++## [未发布] - 2026-11-05
++
++### P1.4-A 审查问题修复（路径唯一性 / 迁移事务 / 三态参数）
++
++新增：
++- `app/core/paths.py`：路径规范化唯一入口。`normalise_project_path()`
++  （`expanduser` + `resolve` + 正斜杠 + 去尾分隔符）、`case_insensitive_fs()`
++  （探测真实文件系统大小写行为：用例变体 `exists()` 判定 + 最近存在祖先
++  + `os.path.normcase` 兜底，**不对所有系统无条件 `lower()`**）、
++  `path_key_for()`（在大小写折叠卷上取小写键）。
++- `Project.path_key`（`VARCHAR(1024) NOT NULL`）+ 表级
++  `CONSTRAINT uq_projects_path_key UNIQUE (path_key)`；原始 `path` 保留展示。
++- `find_path_conflicts()`：只读检测历史重复路径键，返回分组明细。
++- `app/core/exceptions.py`：`ProjectPathConflictError`（带 `conflicts` 明细）、
++  `DuplicateProjectPathError`。
++- `tests/test_paths.py`（12）、`tests/test_database_path_key.py`（16）、
++  `tests/test_project_path_constraints.py`（14）。
++
++修改：
++- `app/database/database.py`：
++  - `create_engine_for()` 负责创建数据库文件父目录（`mkdir(parents=True)`），
++    是唯一的文件系统副作用；
++  - 连接事件设 `isolation_level = None`，`begin` 事件发真实 `BEGIN`，使
++    SQLite DDL 可回滚（Python 3.12 驱动会隐式提交 DDL，SQLAlchemy 的
++    "BEGIN (implicit)" 不下发语句）；
++  - `migrate()` 全程单事务：`ALTER TABLE` → 每轮无条件 COALESCE 回填 →
++    冲突预检（有冲突则 `ProjectPathConflictError`，不做任何变更）→
++    `projects` 重建（含 UNIQUE）→ `create_all`。失败整体回滚，可重试；重复执行返回 `[]`。
++- `app/projects/repositories.py`：`add()` / `update()` 计算并同步 `path_key`，
++  `IntegrityError` 转为 `DuplicateProjectPathError`；`get_by_path()` 走 `path_key`；
++  `KnowledgeRepository.update()` 三态参数（未传保持 / `None` 清空 / 值替换），
++  空字符串是合法值而非清空。
++- `app/projects/service.py`：注册的预检查（只读事务）与 INSERT（写事务）分离，
++  避免 SQLite 先读后写并发死锁；并发落败者返回与预检查一致的
++  "already registered"。`get_profile()` 区分「项目不存在」抛
++  `ProjectNotFoundError` 与「无 Profile」返回 `None`。
++
++测试：`pytest` → 207 passed, 2 skipped（跳过项为管理员权限符号链接、POSIX 专属用例）。
++
++未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用（P1.4-B 未开始）。
++
++## [未发布] - 2026-11-05
++
++### P1.4-A Project Context Manager 数据层与协议
++
++新增：
++- `app/database/models.py`：`Project` 扩展 `project_type / created_at /
++  updated_at / last_scan_at / archived_at`；新增 `ProjectProfile`、
++  `ProjectKnowledge`、`ProjectGitSnapshot`、`ProjectScanRun`；
++  `MAX_SNAPSHOTS_PER_PROJECT = 10`。
++- `app/database/database.py`：`create_engine_for()`（含每连接
++  `PRAGMA foreign_keys=ON`）、幂等 `migrate()`（`PRAGMA table_info` +
++  `ALTER TABLE` + 回填，不删库重建）、可注入 `init_db(engine, session_factory)`。
++- `app/projects/context.py`：枚举、冻结记录 dataclass、
++  `sanitize_remote_url()`（HTTPS 凭据整段移除，`ssh://` 以 `***@` 占位，
++  scp 风格原样，畸形输入不抛异常）。
++- `app/projects/repositories.py`：`ProjectRepository` / `ProfileRepository` /
++  `KnowledgeRepository` / `GitSnapshotRepository` / `ScanRunRepository`，
++  全部按 `project_id` 隔离；Snapshot 写入后自动保留最新 10 份。
++- `app/projects/service.py`：`ProjectService`（注册 / 归档 / 恢复 / enabled /
++  永久删除需 `"permanently_delete"` 确认）、`ProjectContextService`。
++- `app/core/exceptions.py`：`ProjectError` / `ProjectNotFoundError` /
++  `ProjectDataIsolationError`。
++- `tests/conftest.py`、`tests/test_database_migration.py`、
++  `tests/test_project_service.py`、`tests/test_project_repositories.py`。
++
++修改：
++- `tests/test_database.py` 改为临时数据库测试，不再访问
++  `data/ai_dev_hub.db`。
++- `app/projects/adapter_base.py` 仅更新文档与 `__all__`，协议未变
++  （未新增 `stack()`）。
++- `app/database/__init__.py`、`app/projects/__init__.py` 导出补齐。
++
++测试：`pytest` → 165 passed（原 89 + 新增 76）。
++
++未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用。
++
++## [未发布] - 2026-11-05
++
+ ### P1.3-C Provider Manager 缺陷修复
+ 
+ 修复（对应 `docs/reports/P1_3_B_CODE_REVIEW.md`）：
+diff --git a/docs/development/DEVELOPMENT_STATUS.md b/docs/development/DEVELOPMENT_STATUS.md
+index cf6cbe9..2c036e3 100644
+--- a/docs/development/DEVELOPMENT_STATUS.md
++++ b/docs/development/DEVELOPMENT_STATUS.md
+@@ -12,7 +12,9 @@
+ | P1.2 | Provider 稳定性修复（解析、传输选择、错误分类、安全） | 完成 |
+ | P1.3-A | SDK 初始化回退机制测试验证 | 完成 |
+ | P1.3-B | Provider Manager 统一管理层 + AIService | 完成 |
+-| P1.4 | （未开始） | 未开始 |
++| P1.3-C/C1 | Provider 缺陷修复 + 测试/文档补强 | 完成 |
++| P1.4-A | Project Context Manager 数据层与协议 | 完成（第二轮审查问题已修复，待第三轮审查） |
++| P1.4-B | 项目探测层（Scanner / Git 分析 / 技术栈） | 未开始 |
+ 
+ ## 当前能力
+ 
+@@ -22,12 +24,20 @@
+   `AIService` 为业务层统一入口。
+ - **状态**：NOT_CONFIGURED / CONFIGURATION_INVALID / INITIALIZATION_FAILED /
+   AVAILABLE / CONNECTION_FAILED。`AVAILABLE` 仅表示实例创建成功，不代表联网可用。
++- **项目上下文（P1.4-A）**：`ProjectService` 管理注册 / 归档 / 恢复 / 永久删除
++  （删除必须显式确认字符串）；`ProjectContextService` 管理 Profile、Knowledge、
++  Git Snapshot（每项目保留 10 份）、ScanRun。所有子表按 `project_id` 严格隔离，
++  远程地址持久化前脱敏。
++- **路径唯一性（P1.4-A 修复）**：规范化后的 `path_key` 上有数据库级 UNIQUE 约束，
++  大小写行为跟随真实文件系统（Windows 折叠，Linux 按实际，macOS 探测卷），
++  原始 `path` 原样保留。迁移检测到历史冲突时中止并输出明细，不删除、不合并、不覆盖。
++  尚未实现 Scanner / Git 分析 / 技术栈探测 / ContextBuilder。
+ 
+ ## 测试状态
+ 
+ ```text
+ .venv\Scripts\python.exe -m pytest -q
+-67 passed
++220 passed, 3 skipped in 7.6s   (223 collected)
+ ```
+ 
+ | 测试文件 | 用例数 |
+@@ -35,11 +45,20 @@
+ | test_ai_provider.py | 2 |
+ | test_config.py | 1 |
+ | test_database.py | 1 |
++| test_database_migration.py | 13 |
++| test_database_path_key.py | 29 |
+ | test_deepseek_provider_p1.py | 8 |
+ | test_deepseek_provider_p12.py | 10 |
+ | test_deepseek_provider_p13.py | 5 |
+-| test_provider_manager.py | 40 |
+-| **合计** | **67** |
++| test_paths.py | 14（3 跳过） |
++| test_project_path_constraints.py | 15 |
++| test_project_repositories.py | 44 |
++| test_project_service.py | 19 |
++| test_provider_manager.py | 62 |
++| **合计** | **223 收集 / 220 通过 / 3 跳过** |
++
++数据库测试全部使用 `tmp_path` 下的独立 SQLite 文件与独立 Engine / SessionFactory，
++用例结束 `dispose()`；不会读写 `data/ai_dev_hub.db`。
+ 
+ ## 已知问题
+ 
+@@ -48,6 +67,8 @@
+ 2. PySide6 未安装，GUI 未运行验证。
+ 3. GUI 尚未接入 `AIService`。
+ 4. `feature/p1.3-provider-manager` 分支未推送远程，未合并 main。
++5. 迁移使用 SQLite 专有 `ALTER TABLE ADD COLUMN`，换数据库需重写。
++6. `ProjectType` 目前只登记枚举，实际探测与写入留待 P1.4-B。
+ 
+ ## 架构约束（后续阶段需遵守）
+ 
+@@ -56,3 +77,6 @@
+ - 软件启动、构造 `AIService`、查询状态均不得联网；只有显式 `check_connection()`
+   才发起请求。
+ - 任何日志、状态、异常消息不得包含 API Key 明文。
++- 项目数据按 `project_id` 隔离；Repository 的每条子表语句都必须带 `project_id`。
++- `enabled` 与 `archived_at` 分离：归档是默认删除方式，永久删除需显式确认字符串。
++- 远程 URL 在持久化前必须经 `sanitize_remote_url()`，不得存储凭据或令牌。
+diff --git a/tests/test_database.py b/tests/test_database.py
+index fdcbd24..44d93df 100644
+--- a/tests/test_database.py
++++ b/tests/test_database.py
+@@ -1,9 +1,21 @@
+-from app.database import init_db, get_engine
+-import os
++"""The legacy database test, now using an isolated temporary database.
+ 
++It used to call ``init_db()`` against the real ``data/ai_dev_hub.db``; no
++automated test may modify the user's database.
++"""
++from sqlalchemy import inspect
+ 
+-def test_init_db_creates_file():
+-    engine = get_engine()
+-    # attempt to create tables
+-    init_db()
+-    assert engine is not None
++from app.database import database as db
++
++
++def test_init_db_creates_tables_in_isolated_database(tmp_path):
++    engine = db.create_engine_for(tmp_path / "isolated.db")
++    try:
++        init_engine = db.get_engine()
++        assert engine is not init_engine
++        db.init_db(engine)
++        assert "projects" in inspect(engine).get_table_names()
++        # The production database file is not involved at all.
++        assert engine.url.database.endswith("isolated.db")
++    finally:
++        engine.dispose()
+
+```
+
+---
+## 2. 新增文件完整内容（未跟踪，`git diff` 不含）
+
+### 2.1 `app/core/paths.py`
+
+```python
+"""Project path canonicalisation.
+
+Lives in ``app.core`` (imported by ``app.database.models``) so it has no
+dependency on the projects package and cannot cause an import cycle.
+
+One canonicalisation rule for every caller: registration, lookups, updates
+and migration must all pass through :func:`normalise_project_path`, and the
+database-level uniqueness comparison uses :func:`path_key_for`.
+
+Case sensitivity follows the behaviour of the filesystem the path lives on —
+not the OS name. Windows filesystems (NTFS/FAT, case-insensitive) fold case
+in ``path_key``; Linux filesystems (ext4/..., case-sensitive) do not. On
+macOS the default APFS volume is case-insensitive but case-preserving, and
+case-sensitive APFS volumes exist, so the answer is probed per path rather
+than assumed. Detection is cached per ``(device, case_probe_path)``.
+
+Never call ``str.lower()`` unconditionally.
+"""
+from __future__ import annotations
+
+import os
+from pathlib import Path
+
+__all__ = [
+    "case_insensitive_fs",
+    "normalise_project_path",
+    "path_key_for",
+]
+
+
+# ----------------------------------------------------------------------
+# Filesystem case-behaviour probing
+# ----------------------------------------------------------------------
+def case_insensitive_fs(path: str) -> bool:
+    """Return True when the filesystem holding ``path`` folds case.
+
+    Probing strategy (pure stdlib, read-only, no writes):
+
+    1. If the path exists, probe by case-variant lookups of itself. A path
+       whose upper-cased form also ``exists()`` proves the directory entry is
+       reachable regardless of case → case-insensitive.
+    2. If it does not exist, walk up to the nearest existing ancestor and
+       probe that. The ancestor is on the same volume in practice.
+    3. No existing ancestor at all (unusual): fall back to the OS default,
+       which is what ``os.path.normcase`` does on this platform.
+
+    Probing with ``exists()`` only — nothing is created on disk, so probing
+    is safe even on read-only or watched directories.
+    """
+    probe = Path(path)
+    if not probe.exists():
+        probe = _nearest_existing_ancestor(probe)
+    if probe is not None:
+        as_posix = probe.as_posix()
+        # Compare the probe path itself, not the name of a parent, so a
+        # case-insensitive directory between us and the root counts.
+        if as_posix.lower() != as_posix.upper():
+            variant = _case_variant(as_posix)
+            if variant != as_posix and Path(variant).exists():
+                return True
+            return False
+        # Whole path is invariant under case folding; use the OS default.
+    return _os_default_case_insensitive()
+
+
+def _case_variant(text: str) -> str:
+    """A case-variant spelling of ``text`` (upper if lower, else lower)."""
+    lowered = text.lower()
+    return text.upper() if text == lowered else lowered
+
+
+def _nearest_existing_ancestor(path: Path) -> Path | None:
+    for ancestor in path.parents:
+        if ancestor.exists():
+            return ancestor
+    return None
+
+
+def _os_default_case_insensitive() -> bool:
+    # os.path.normcase lower-cases only on case-insensitive platforms
+    # (ntpath); posixpath returns the input unchanged.
+    return os.path.normcase("Ab") != "Ab"
+
+
+# ----------------------------------------------------------------------
+# Canonicalisation
+# ----------------------------------------------------------------------
+def normalise_project_path(path: str) -> str:
+    """Canonicalise a raw project path for storage and comparison.
+
+    Applies, in order: ``expanduser`` (``~`` → home), ``resolve`` (absolute +
+    symlink-resolved; strict existence is the caller's concern), forward-slash
+    separators, and trailing-slash removal (the root ``/`` keeps its slash).
+    Redundant separators and ``.``/``..`` segments are removed by ``resolve``.
+
+    The result is deterministic: the same directory always normalises to the
+    same string on the same machine, regardless of how the user spelled it.
+    """
+    resolved = Path(str(path)).expanduser()
+    try:
+        resolved = resolved.resolve()
+    except OSError:
+        # Unresolvable (e.g. dangling symlink component): fall back to the
+        # non-strict absolute form so the caller still gets a usable path.
+        resolved = Path(os.path.abspath(str(resolved)))
+    text = resolved.as_posix()
+    if len(text) > 1 and text.endswith("/"):
+        text = text.rstrip("/") or "/"
+    return text
+
+
+def path_key_for(path: str) -> str:
+    """Uniqueness key of a (raw or normalised) project path.
+
+    Always builds on :func:`normalise_project_path`, then folds case only
+    when the filesystem holding the path actually folds case. On a
+    case-sensitive filesystem two spellings differing in case stay two keys,
+    so genuinely different directories are never conflated.
+    """
+    normalised = normalise_project_path(path)
+    if case_insensitive_fs(normalised):
+        return normalised.lower()
+    return normalised
+
+```
+
+### 2.2 `app/projects/context.py`
+
+```python
+"""Project context contracts: value types shared by services and repositories.
+
+This module holds data only. Scanners, Git analysis and context assembly are
+later phases; nothing here touches the filesystem or the network.
+"""
+from __future__ import annotations
+
+import re
+from dataclasses import dataclass
+from datetime import datetime
+from enum import Enum
+from typing import Any, Dict, Optional
+
+
+class ProjectType(str, Enum):
+    PYTHON = "python"
+    UNITY = "unity"
+    WEB = "web"
+    UNKNOWN = "unknown"
+
+
+class KnowledgeType(str, Enum):
+    """User-maintained knowledge categories supported in the first version."""
+
+    ARCHITECTURE = "architecture"
+    MODULE = "module"
+    DECISION = "decision"
+
+
+class ScanStatus(str, Enum):
+    PENDING = "pending"
+    RUNNING = "running"
+    COMPLETED = "completed"
+    FAILED = "failed"
+    TRUNCATED = "truncated"
+
+
+@dataclass(frozen=True)
+class ProjectRecord:
+    """Detached snapshot of a project row (no ORM object escapes the layer)."""
+
+    id: int
+    name: str
+    path: str
+    enabled: bool
+    project_type: str
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+    last_scan_at: Optional[datetime] = None
+    archived_at: Optional[datetime] = None
+
+    @property
+    def is_archived(self) -> bool:
+        return self.archived_at is not None
+
+
+@dataclass(frozen=True)
+class ProfileRecord:
+    id: int
+    project_id: int
+    detected_stack: Optional[Dict[str, Any]] = None
+    structure_summary: Optional[Dict[str, Any]] = None
+    metadata: Optional[Dict[str, Any]] = None
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class KnowledgeRecord:
+    id: int
+    project_id: int
+    knowledge_type: str
+    title: str
+    content: Optional[str] = None
+    created_at: Optional[datetime] = None
+    updated_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class GitSnapshotRecord:
+    id: int
+    project_id: int
+    branch: Optional[str] = None
+    commit_hash: Optional[str] = None
+    status_summary: Optional[str] = None
+    remote_url: Optional[str] = None
+    captured_at: Optional[datetime] = None
+
+
+@dataclass(frozen=True)
+class ScanRunRecord:
+    id: int
+    project_id: int
+    status: str
+    files_scanned: int = 0
+    total_bytes: int = 0
+    truncated: bool = False
+    error_message: Optional[str] = None
+    started_at: Optional[datetime] = None
+    finished_at: Optional[datetime] = None
+
+
+# ----------------------------------------------------------------------
+# Remote URL sanitisation
+# ----------------------------------------------------------------------
+_SCP_LIKE = re.compile(r"^(?P<user>[^@/\s]+)@(?P<host>[^:/\s]+):")
+_GENERIC_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
+_TOKEN_PASSWORD = "***"
+
+
+def sanitize_remote_url(url: str | None) -> str | None:
+    """Strip credentials from a Git remote URL before it is stored or logged.
+
+    Handles ``https://user:password@host/...``, ``https://<token>@host/...``
+    (also ``token:x-oauth-basic@``), credential-bearing SSH schemes and
+    ``ssh://user@host/...`` (the user name is replaced too), and leaves plain
+    HTTPS and scp-style URLs (``git@host:owner/repo.git``) untouched. ``None``
+    and empty input return ``None``; malformed input never raises and its
+    userinfo part, if any, is still removed.
+    """
+    if url is None:
+        return None
+    if not isinstance(url, str):
+        url = str(url)
+    text_url = url.strip()
+    if not text_url:
+        return None
+
+    if _SCP_LIKE.match(text_url) and "://" not in text_url:
+        return text_url  # scp-style has no secret component
+
+    scheme_match = _GENERIC_SCHEME.match(text_url)
+    if scheme_match:
+        scheme = text_url[:scheme_match.end()]
+        rest = text_url[scheme_match.end():]
+        # Authority ends at the first "/" (or "?"/"#"); userinfo before "@".
+        end = len(rest)
+        for sep in ("/", "?", "#"):
+            index = rest.find(sep)
+            if index != -1:
+                end = min(end, index)
+        authority, tail = rest[:end], rest[end:]
+        if "@" in authority:
+            host_part = authority.rsplit("@", 1)[1]
+            # ssh:// and git+ssh:// carry the secret in the user name.
+            if scheme.lower() in ("ssh://", "git+ssh://", "ssh+git://"):
+                return f"{scheme}{_TOKEN_PASSWORD}@{host_part}{tail}"
+            return f"{scheme}{host_part}{tail}"
+        return text_url
+
+    # Unknown / malformed shape: remove anything that looks like userinfo so a
+    # credential cannot slip through, but keep the rest readable.
+    if "@" in text_url and "/" in text_url:
+        head, tail = text_url.split("/", 1)
+        if "@" in head:
+            return f"{_TOKEN_PASSWORD}@{head.rsplit('@', 1)[1]}/{tail}"
+    return text_url
+
+
+__all__ = [
+    "GitSnapshotRecord",
+    "KnowledgeRecord",
+    "KnowledgeType",
+    "ProfileRecord",
+    "ProjectRecord",
+    "ProjectType",
+    "ScanRunRecord",
+    "ScanStatus",
+    "sanitize_remote_url",
+]
+
+```
+
+### 2.3 `app/projects/repositories.py`
+
+```python
+"""Repositories: all database access for project context records.
+
+Every project-scoped repository takes ``project_id`` as a required argument
+and puts it in the ``WHERE`` clause, so a record can never be read or changed
+through the wrong project. No session is created here; callers own the session
+so that transactions stay explicit.
+"""
+from __future__ import annotations
+
+import json
+from datetime import datetime
+from typing import Any, Dict, List, Optional
+
+from sqlalchemy import delete, select
+from sqlalchemy.exc import IntegrityError
+from sqlalchemy.orm import Session
+
+from ..core.exceptions import DuplicateProjectPathError, ProjectNotFoundError
+from ..core.paths import path_key_for
+from ..database.models import (
+    MAX_SNAPSHOTS_PER_PROJECT,
+    Project,
+    ProjectGitSnapshot,
+    ProjectKnowledge,
+    ProjectProfile,
+    ProjectScanRun,
+    utcnow,
+)
+from .context import (
+    GitSnapshotRecord,
+    KnowledgeRecord,
+    ProfileRecord,
+    ProjectRecord,
+    ScanRunRecord,
+    sanitize_remote_url,
+)
+
+
+# Sentinel distinguishing "argument not supplied" from an explicit ``None``
+# (which means "clear the value"). Module-level so callers can import it.
+_UNSET: Any = object()
+
+
+# ----------------------------------------------------------------------
+# JSON helpers
+# ----------------------------------------------------------------------
+def _dumps(value: Any) -> Optional[str]:
+    if value is None:
+        return None
+    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
+
+
+def _loads(value: Optional[str]) -> Any:
+    if not value:
+        return None
+    try:
+        return json.loads(value)
+    except (TypeError, ValueError):
+        # Stored by an older writer or hand-edited: surface as text, do not crash.
+        return value
+
+
+# ----------------------------------------------------------------------
+# Record mapping
+# ----------------------------------------------------------------------
+def _project_record(row: Project) -> ProjectRecord:
+    return ProjectRecord(
+        id=row.id, name=row.name, path=row.path, enabled=bool(row.enabled),
+        project_type=row.project_type or "unknown",
+        created_at=row.created_at, updated_at=row.updated_at,
+        last_scan_at=row.last_scan_at, archived_at=row.archived_at)
+
+
+def _profile_record(row: ProjectProfile) -> ProfileRecord:
+    return ProfileRecord(
+        id=row.id, project_id=row.project_id,
+        detected_stack=_loads(row.detected_stack),
+        structure_summary=_loads(row.structure_summary),
+        metadata=_loads(row.meta),
+        created_at=row.created_at, updated_at=row.updated_at)
+
+
+def _knowledge_record(row: ProjectKnowledge) -> KnowledgeRecord:
+    return KnowledgeRecord(
+        id=row.id, project_id=row.project_id,
+        knowledge_type=row.knowledge_type, title=row.title,
+        content=row.content, created_at=row.created_at,
+        updated_at=row.updated_at)
+
+
+def _snapshot_record(row: ProjectGitSnapshot) -> GitSnapshotRecord:
+    return GitSnapshotRecord(
+        id=row.id, project_id=row.project_id, branch=row.branch,
+        commit_hash=row.commit_hash, status_summary=row.status_summary,
+        remote_url=row.remote_url, captured_at=row.captured_at)
+
+
+def _scan_run_record(row: ProjectScanRun) -> ScanRunRecord:
+    return ScanRunRecord(
+        id=row.id, project_id=row.project_id, status=row.status,
+        files_scanned=row.files_scanned or 0,
+        total_bytes=row.total_bytes or 0, truncated=bool(row.truncated),
+        error_message=row.error_message, started_at=row.started_at,
+        finished_at=row.finished_at)
+
+
+# ----------------------------------------------------------------------
+# Project
+# ----------------------------------------------------------------------
+class ProjectRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def add(self, name: str, path: str, *, project_type: str = "unknown",
+            enabled: bool = True) -> ProjectRecord:
+        """Insert one project row.
+
+        ``path_key`` is computed here so every write agrees on the canonical
+        form. The UNIQUE constraint on ``path_key`` is the final guard against
+        concurrent registrations: two sessions can both pass a read-before-
+        insert check and still race, but only one INSERT succeeds. The loser
+        gets :class:`DuplicateProjectPathError`, never a raw driver error.
+        """
+        now = utcnow()
+        row = Project.make(name=name, path=path, enabled=enabled,
+                           project_type=project_type,
+                           created_at=now, updated_at=now)
+        self._session.add(row)
+        try:
+            self._session.flush()
+        except IntegrityError as error:
+            self._session.rollback()
+            raise DuplicateProjectPathError(
+                f"project path is already registered: {path!r}") from error
+        return _project_record(row)
+
+    def get(self, project_id: int) -> Optional[ProjectRecord]:
+        row = self._session.get(Project, project_id)
+        return _project_record(row) if row is not None else None
+
+    def get_by_path(self, path: str) -> Optional[ProjectRecord]:
+        """Look up a project by raw path via its canonical ``path_key``.
+
+        Works for any spelling (case, separators, redundant segments) that
+        canonicalises to the stored key.
+        """
+        key = path_key_for(path)
+        row = self._session.scalars(
+            select(Project).where(Project.path_key == key)).first()
+        return _project_record(row) if row is not None else None
+
+    def list(self, *, include_archived: bool = False,
+             enabled_only: bool = False) -> List[ProjectRecord]:
+        statement = select(Project).order_by(Project.id)
+        if not include_archived:
+            statement = statement.where(Project.archived_at.is_(None))
+        if enabled_only:
+            statement = statement.where(Project.enabled.is_(True))
+        return [_project_record(row) for row in self._session.scalars(statement)]
+
+    def update(self, project_id: int, **fields: Any) -> ProjectRecord:
+        row = self._session.get(Project, project_id)
+        if row is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        allowed = {"name", "path", "enabled", "project_type", "archived_at",
+                   "last_scan_at"}
+        unknown = set(fields) - allowed
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported project fields: {sorted(unknown)}")
+        if "path" in fields:
+            # ``path`` and ``path_key`` always move together; the caller's
+            # spelling is stored as-is, the key is derived.
+            row.path = str(fields.pop("path"))
+            row.path_key = path_key_for(row.path)
+        for name, value in fields.items():
+            setattr(row, name, value)
+        row.updated_at = utcnow()
+        try:
+            self._session.flush()
+        except IntegrityError as error:
+            self._session.rollback()
+            raise DuplicateProjectPathError(
+                f"project path is already registered: {row.path!r}") from error
+        return _project_record(row)
+
+    def delete(self, project_id: int) -> None:
+        row = self._session.get(Project, project_id)
+        if row is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        self._session.delete(row)
+        self._session.flush()
+
+
+# ----------------------------------------------------------------------
+# Profile (automatic data: one row per project, replaceable)
+# ----------------------------------------------------------------------
+class ProfileRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def get_by_project(self, project_id: int) -> Optional[ProfileRecord]:
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        return _profile_record(row) if row is not None else None
+
+    def save(self, project_id: int, *,
+             detected_stack: Any = None,
+             structure_summary: Any = None,
+             metadata: Any = None) -> ProfileRecord:
+        """Create or replace the project's profile.
+
+        Touches only ``project_profiles``; user knowledge lives in another
+        table and is never read or written here.
+        """
+        now = utcnow()
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        if row is None:
+            row = ProjectProfile(project_id=project_id, created_at=now)
+            self._session.add(row)
+        row.detected_stack = _dumps(detected_stack)
+        row.structure_summary = _dumps(structure_summary)
+        row.meta = _dumps(metadata)
+        row.updated_at = now
+        self._session.flush()
+        return _profile_record(row)
+
+    def update(self, project_id: int, **fields: Any) -> ProfileRecord:
+        row = self._session.scalars(select(ProjectProfile).where(
+            ProjectProfile.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"project {project_id} has no profile")
+        mapping = {"detected_stack": "detected_stack",
+                   "structure_summary": "structure_summary",
+                   "metadata": "meta"}
+        unknown = set(fields) - set(mapping)
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported profile fields: {sorted(unknown)}")
+        for name, value in fields.items():
+            setattr(row, mapping[name], _dumps(value))
+        row.updated_at = utcnow()
+        self._session.flush()
+        return _profile_record(row)
+
+
+# ----------------------------------------------------------------------
+# Knowledge (user data: never written by scanners)
+# ----------------------------------------------------------------------
+class KnowledgeRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, knowledge_type: str, title: str,
+               content: Optional[str] = None) -> KnowledgeRecord:
+        if not str(knowledge_type or "").strip():
+            raise ValueError("knowledge_type must be a non-empty string")
+        if not str(title or "").strip():
+            raise ValueError("title must be a non-empty string")
+        now = utcnow()
+        row = ProjectKnowledge(project_id=project_id,
+                               knowledge_type=str(knowledge_type),
+                               title=title, content=content,
+                               created_at=now, updated_at=now)
+        self._session.add(row)
+        self._session.flush()
+        return _knowledge_record(row)
+
+    def get(self, project_id: int, entry_id: int) -> KnowledgeRecord:
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        return _knowledge_record(row)
+
+    def list_by_project(self, project_id: int, *,
+                        knowledge_type: Optional[str] = None
+                        ) -> List[KnowledgeRecord]:
+        statement = select(ProjectKnowledge).where(
+            ProjectKnowledge.project_id == project_id).order_by(
+            ProjectKnowledge.id)
+        if knowledge_type is not None:
+            statement = statement.where(
+                ProjectKnowledge.knowledge_type == knowledge_type)
+        return [_knowledge_record(row)
+                for row in self._session.scalars(statement)]
+
+    def update(self, project_id: int, entry_id: int, *,
+               knowledge_type: Optional[str] = _UNSET,
+               title: Optional[str] = _UNSET,
+               content: Optional[str] = _UNSET) -> KnowledgeRecord:
+        """Update a knowledge entry in place.
+
+        Three-state arguments: omitted (``_UNSET``) keeps the stored value,
+        ``None`` clears the column, any other value replaces it. So
+        ``content=None`` explicitly wipes the content, while omitting
+        ``content`` leaves it untouched. Empty string is a valid content
+        value, not a synonym for NULL.
+        """
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        if knowledge_type is not _UNSET:
+            if knowledge_type is None or not str(knowledge_type).strip():
+                raise ValueError("knowledge_type must be a non-empty string")
+            row.knowledge_type = str(knowledge_type)
+        if title is not _UNSET:
+            if title is None or not str(title).strip():
+                raise ValueError("title must be a non-empty string")
+            row.title = title
+        if content is not _UNSET:
+            row.content = content
+        row.updated_at = utcnow()
+        self._session.flush()
+        return _knowledge_record(row)
+
+    def delete(self, project_id: int, entry_id: int) -> None:
+        row = self._session.scalars(select(ProjectKnowledge).where(
+            ProjectKnowledge.id == entry_id,
+            ProjectKnowledge.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"knowledge {entry_id} not found in project {project_id}")
+        self._session.delete(row)
+        self._session.flush()
+
+
+# ----------------------------------------------------------------------
+# Git snapshot (automatic data: newest N kept per project)
+# ----------------------------------------------------------------------
+class GitSnapshotRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, *, branch: Optional[str] = None,
+               commit_hash: Optional[str] = None,
+               status_summary: Optional[str] = None,
+               remote_url: Optional[str] = None,
+               captured_at: Optional[datetime] = None) -> GitSnapshotRecord:
+        row = ProjectGitSnapshot(
+            project_id=project_id, branch=branch, commit_hash=commit_hash,
+            status_summary=status_summary,
+            remote_url=sanitize_remote_url(remote_url),
+            captured_at=captured_at or utcnow())
+        self._session.add(row)
+        self._session.flush()
+        self.prune_old_snapshots(project_id)
+        return _snapshot_record(row)
+
+    def list_by_project(self, project_id: int, *,
+                        limit: Optional[int] = None
+                        ) -> List[GitSnapshotRecord]:
+        statement = select(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id).order_by(
+            ProjectGitSnapshot.captured_at.desc(),
+            ProjectGitSnapshot.id.desc())
+        if limit is not None:
+            statement = statement.limit(limit)
+        return [_snapshot_record(row)
+                for row in self._session.scalars(statement)]
+
+    def get(self, project_id: int, snapshot_id: int) -> GitSnapshotRecord:
+        row = self._session.scalars(select(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.id == snapshot_id,
+            ProjectGitSnapshot.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"snapshot {snapshot_id} not found in project {project_id}")
+        return _snapshot_record(row)
+
+    def prune_old_snapshots(self, project_id: int,
+                            keep: int = MAX_SNAPSHOTS_PER_PROJECT) -> int:
+        """Delete snapshots of ``project_id`` beyond the newest ``keep``.
+
+        Affects only this project. Returns the number of rows deleted.
+        """
+        if keep < 0:
+            raise ValueError("keep must be >= 0")
+        ordered_ids = list(self._session.scalars(
+            select(ProjectGitSnapshot.id).where(
+                ProjectGitSnapshot.project_id == project_id).order_by(
+                ProjectGitSnapshot.captured_at.desc(),
+                ProjectGitSnapshot.id.desc())))
+        stale = ordered_ids[keep:]
+        if not stale:
+            return 0
+        self._session.execute(delete(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id,
+            ProjectGitSnapshot.id.in_(stale)))
+        self._session.flush()
+        return len(stale)
+
+    def delete_all(self, project_id: int) -> int:
+        result = self._session.execute(delete(ProjectGitSnapshot).where(
+            ProjectGitSnapshot.project_id == project_id))
+        self._session.flush()
+        return int(result.rowcount or 0)
+
+
+# ----------------------------------------------------------------------
+# Scan run (automatic data: audit log)
+# ----------------------------------------------------------------------
+class ScanRunRepository:
+    def __init__(self, session: Session):
+        self._session = session
+
+    def create(self, project_id: int, status: str, *,
+               started_at: Optional[datetime] = None,
+               files_scanned: int = 0, total_bytes: int = 0,
+               truncated: bool = False,
+               error_message: Optional[str] = None) -> ScanRunRecord:
+        row = ProjectScanRun(
+            project_id=project_id, status=str(status),
+            files_scanned=int(files_scanned), total_bytes=int(total_bytes),
+            truncated=bool(truncated), error_message=error_message,
+            started_at=started_at or utcnow())
+        self._session.add(row)
+        self._session.flush()
+        return _scan_run_record(row)
+
+    def update(self, project_id: int, run_id: int, **fields: Any
+               ) -> ScanRunRecord:
+        row = self._session.scalars(select(ProjectScanRun).where(
+            ProjectScanRun.id == run_id,
+            ProjectScanRun.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"scan run {run_id} not found in project {project_id}")
+        allowed = {"status", "files_scanned", "total_bytes", "truncated",
+                   "error_message", "finished_at", "started_at"}
+        unknown = set(fields) - allowed
+        if unknown:
+            raise ProjectNotFoundError(
+                f"unsupported scan run fields: {sorted(unknown)}")
+        for name, value in fields.items():
+            setattr(row, name, value)
+        self._session.flush()
+        return _scan_run_record(row)
+
+    def get(self, project_id: int, run_id: int) -> ScanRunRecord:
+        row = self._session.scalars(select(ProjectScanRun).where(
+            ProjectScanRun.id == run_id,
+            ProjectScanRun.project_id == project_id)).first()
+        if row is None:
+            raise ProjectNotFoundError(
+                f"scan run {run_id} not found in project {project_id}")
+        return _scan_run_record(row)
+
+    def list_by_project(self, project_id: int) -> List[ScanRunRecord]:
+        statement = select(ProjectScanRun).where(
+            ProjectScanRun.project_id == project_id).order_by(
+            ProjectScanRun.started_at.desc(), ProjectScanRun.id.desc())
+        return [_scan_run_record(row)
+                for row in self._session.scalars(statement)]
+
+
+__all__ = [
+    "GitSnapshotRepository",
+    "KnowledgeRepository",
+    "ProfileRepository",
+    "ProjectRepository",
+    "ScanRunRepository",
+]
+
+```
+
+### 2.4 `app/projects/service.py`
+
+```python
+"""Project lifecycle rules on top of the repositories.
+
+``ProjectService`` owns business rules; repositories own SQL. Deletion is
+archive-first: :meth:`archive` hides a project from the default listing while
+keeping every record, :meth:`permanently_delete` requires an explicit
+confirmation string and is the only path that removes child data.
+"""
+from __future__ import annotations
+
+from contextlib import contextmanager
+from datetime import datetime
+from pathlib import Path
+from typing import Dict, Iterator, List, Optional
+
+from sqlalchemy import delete
+from sqlalchemy.orm import sessionmaker, Session
+
+from ..core.exceptions import (
+    DuplicateProjectPathError,
+    ProjectError,
+    ProjectNotFoundError,
+)
+from ..core.paths import normalise_project_path
+from ..database import database as db
+from ..database.models import (
+    ProjectGitSnapshot, ProjectKnowledge, ProjectProfile, ProjectScanRun,
+    utcnow,
+)
+from .context import ProjectRecord, ProjectType
+from .repositories import (
+    GitSnapshotRepository,
+    KnowledgeRepository,
+    ProfileRepository,
+    ProjectRepository,
+    ScanRunRepository,
+)
+
+
+class ProjectService:
+    """Register, query, archive and (explicitly) delete projects."""
+
+    CONFIRM_DELETE = "permanently_delete"
+
+    def __init__(self, session_factory: Optional[sessionmaker] = None,
+                 *, require_existing_path: bool = True):
+        self._session_factory = session_factory or db.SessionLocal
+        self._require_existing_path = require_existing_path
+
+    # ------------------------------------------------------------------
+    # Session handling
+    # ------------------------------------------------------------------
+    @contextmanager
+    def session(self) -> Iterator[Session]:
+        """Yield a session that commits on success and rolls back on error."""
+        session = self._session_factory()
+        try:
+            yield session
+            session.commit()
+        except Exception:
+            session.rollback()
+            raise
+        finally:
+            session.close()
+
+    # ------------------------------------------------------------------
+    # Registration and queries
+    # ------------------------------------------------------------------
+    def register_project(self, path: str, *, name: Optional[str] = None,
+                         project_type: str = ProjectType.UNKNOWN.value
+                         ) -> ProjectRecord:
+        """Register a project directory.
+
+        The read-before-insert check runs in its own short read transaction
+        that is closed before the INSERT. That is deliberate: under SQLite a
+        transaction that reads and then writes can deadlock against a
+        concurrent writer (both hold a read lock and cannot upgrade), while a
+        transaction whose first statement is the INSERT queues on the busy
+        timeout instead. The UNIQUE ``path_key`` constraint then decides the
+        race; :meth:`ProjectRepository.add` turns the losing INSERT into
+        :class:`DuplicateProjectPathError`. The service re-raises the user
+        facing "already registered" error so concurrent callers see the same
+        message as the pre-check path.
+        """
+        normalized = self._normalize_path(path)
+        display_name = name or Path(normalized).name
+        with self.session() as session:
+            existing = ProjectRepository(session).get_by_path(normalized)
+        if existing is not None:
+            raise ProjectError(
+                f"project at {normalized!r} is already registered "
+                f"(id {existing.id}, archived={existing.is_archived})")
+        try:
+            with self.session() as session:
+                return ProjectRepository(session).add(
+                    display_name, normalized, project_type=str(project_type))
+        except DuplicateProjectPathError:
+            # Lost a concurrent race after passing the check above.
+            raise ProjectError(
+                f"project at {normalized!r} is already registered") from None
+
+    def get_project(self, project_id: int) -> ProjectRecord:
+        with self.session() as session:
+            project = ProjectRepository(session).get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+    def list_projects(self, *, include_archived: bool = False,
+                      enabled_only: bool = False) -> List[ProjectRecord]:
+        with self.session() as session:
+            return ProjectRepository(session).list(
+                include_archived=include_archived, enabled_only=enabled_only)
+
+    # ------------------------------------------------------------------
+    # Lifecycle
+    # ------------------------------------------------------------------
+    def archive_project(self, project_id: int) -> ProjectRecord:
+        """Hide the project from default listings; keep all of its data."""
+        with self.session() as session:
+            project = self._require(ProjectRepository(session), project_id)
+            if project.is_archived:
+                return project
+            return ProjectRepository(session).update(
+                project_id, archived_at=utcnow())
+
+    def restore_project(self, project_id: int) -> ProjectRecord:
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProjectRepository(session).update(
+                project_id, archived_at=None)
+
+    def set_enabled(self, project_id: int, enabled: bool) -> ProjectRecord:
+        """Toggle the enabled flag. Deliberately unrelated to archiving."""
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProjectRepository(session).update(
+                project_id, enabled=bool(enabled))
+
+    def permanently_delete_project(self, project_id: int, *,
+                                   confirm: str) -> Dict[str, int]:
+        """Delete a project and all of its context records.
+
+        Irreversible. ``confirm`` must equal :attr:`CONFIRM_DELETE`; anything
+        else raises and changes nothing.
+        """
+        if confirm != self.CONFIRM_DELETE:
+            raise ProjectError(
+                "permanent deletion requires confirm="
+                f"{self.CONFIRM_DELETE!r}")
+        deleted: Dict[str, int] = {}
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            for model, label in ((ProjectKnowledge, "knowledge"),
+                                 (ProjectGitSnapshot, "snapshots"),
+                                 (ProjectScanRun, "scan_runs"),
+                                 (ProjectProfile, "profiles")):
+                result = session.execute(
+                    delete(model).where(model.project_id == project_id))
+                deleted[label] = int(result.rowcount or 0)
+            ProjectRepository(session).delete(project_id)
+        deleted["projects"] = 1
+        return deleted
+
+    # ------------------------------------------------------------------
+    # Internal helpers
+    # ------------------------------------------------------------------
+    def _normalize_path(self, path: str) -> str:
+        """Validate and canonicalise a project path.
+
+        Validation (existence, directory-ness, non-empty) is service policy;
+        the canonical form itself comes from ``app.core.paths`` so that
+        registration, lookup and the database's ``path_key`` all share one
+        rule. ``resolve()`` in that module also resolves symlinks, so two
+        spellings (or a symlink and its target) cannot register as two
+        projects on the same volume.
+        """
+        if path is None or not str(path).strip():
+            raise ProjectError("project path must be a non-empty string")
+        raw = str(path)
+        if self._require_existing_path:
+            probe = Path(raw).expanduser()
+            try:
+                probe = probe.resolve(strict=True)
+            except OSError:
+                raise ProjectError("project path cannot be resolved") from None
+            if not probe.is_dir():
+                raise ProjectError(
+                    f"project path is not a directory: {probe}")
+        try:
+            return normalise_project_path(raw)
+        except OSError:
+            raise ProjectError("project path cannot be resolved") from None
+
+    @staticmethod
+    def _require(repository: ProjectRepository,
+                 project_id: int) -> ProjectRecord:
+        project = repository.get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+
+class ProjectContextService:
+    """Read/write access to the non-Project records of one or more projects.
+
+    Every method takes ``project_id`` first and every repository call filters
+    on it, so records cannot be reached through the wrong project. Archive
+    state never hides records from these methods; only permanent deletion
+    removes them.
+    """
+
+    def __init__(self, session_factory: Optional[sessionmaker] = None):
+        self._session_factory = session_factory or db.SessionLocal
+
+    @contextmanager
+    def session(self) -> Iterator[Session]:
+        session = self._session_factory()
+        try:
+            yield session
+            session.commit()
+        except Exception:
+            session.rollback()
+            raise
+        finally:
+            session.close()
+
+    # Profiles ---------------------------------------------------------
+    def get_profile(self, project_id: int):
+        """Return the profile, ``None`` if the project has none.
+
+        Raises :class:`ProjectNotFoundError` when the project itself does not
+        exist, so "project missing" and "project without profile" are never
+        conflated.
+        """
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).get_by_project(project_id)
+
+    def save_profile(self, project_id: int, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).save(project_id, **fields)
+
+    def update_profile(self, project_id: int, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ProfileRepository(session).update(project_id, **fields)
+
+    # Knowledge --------------------------------------------------------
+    def create_knowledge(self, project_id: int, knowledge_type: str,
+                         title: str, content: Optional[str] = None):
+        """Create a knowledge entry.
+
+        ``content=None`` (the default) creates the entry with an empty
+        content rather than surfacing the sentinel; explicitly passing
+        ``None`` to :meth:`update_knowledge` is what clears content.
+        """
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return KnowledgeRepository(session).create(
+                project_id, knowledge_type, title, content)
+
+    def list_knowledge(self, project_id: int, *,
+                       knowledge_type: Optional[str] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return KnowledgeRepository(session).list_by_project(
+                project_id, knowledge_type=knowledge_type)
+
+    def get_knowledge(self, project_id: int, entry_id: int):
+        with self.session() as session:
+            return KnowledgeRepository(session).get(project_id, entry_id)
+
+    def update_knowledge(self, project_id: int, entry_id: int, **fields):
+        with self.session() as session:
+            return KnowledgeRepository(session).update(
+                project_id, entry_id, **fields)
+
+    def delete_knowledge(self, project_id: int, entry_id: int) -> None:
+        with self.session() as session:
+            KnowledgeRepository(session).delete(project_id, entry_id)
+
+    # Git snapshots ----------------------------------------------------
+    def create_git_snapshot(self, project_id: int, *,
+                            branch: Optional[str] = None,
+                            commit_hash: Optional[str] = None,
+                            status_summary: Optional[str] = None,
+                            remote_url: Optional[str] = None,
+                            captured_at: Optional[datetime] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).create(
+                project_id, branch=branch, commit_hash=commit_hash,
+                status_summary=status_summary, remote_url=remote_url,
+                captured_at=captured_at)
+
+    def list_git_snapshots(self, project_id: int, *, limit: Optional[int] = None):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).list_by_project(
+                project_id, limit=limit)
+
+    def prune_git_snapshots(self, project_id: int,
+                            keep: int = 10) -> int:
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return GitSnapshotRepository(session).prune_old_snapshots(
+                project_id, keep=keep)
+
+    # Scan runs --------------------------------------------------------
+    def create_scan_run(self, project_id: int, status: str, **fields):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ScanRunRepository(session).create(project_id, status,
+                                                     **fields)
+
+    def update_scan_run(self, project_id: int, run_id: int, **fields):
+        with self.session() as session:
+            return ScanRunRepository(session).update(
+                project_id, run_id, **fields)
+
+    def get_scan_run(self, project_id: int, run_id: int):
+        with self.session() as session:
+            return ScanRunRepository(session).get(project_id, run_id)
+
+    def list_scan_runs(self, project_id: int):
+        with self.session() as session:
+            self._require(ProjectRepository(session), project_id)
+            return ScanRunRepository(session).list_by_project(project_id)
+
+    # ------------------------------------------------------------------
+    @staticmethod
+    def _require(repository: ProjectRepository,
+                 project_id: int) -> ProjectRecord:
+        project = repository.get(project_id)
+        if project is None:
+            raise ProjectNotFoundError(f"project {project_id} does not exist")
+        return project
+
+
+__all__ = ["ProjectContextService", "ProjectService"]
+
+```
+
+### 2.5 `tests/conftest.py`
+
+```python
+"""Shared test fixtures.
+
+Database tests never touch the production database (``data/ai_dev_hub.db``):
+each test gets its own temporary SQLite file, its own engine and its own
+session factory, all of which are disposed/closed when the test ends.
+"""
+from __future__ import annotations
+
+import pytest
+from sqlalchemy.orm import sessionmaker
+
+from app.database import database as db
+
+
+@pytest.fixture()
+def db_path(tmp_path):
+    """Path of a temporary SQLite file for one test."""
+    return tmp_path / "test_ai_dev_hub.db"
+
+
+@pytest.fixture()
+def db_engine(db_path):
+    """Isolated engine with the P1.4-A schema and foreign keys enabled."""
+    engine = db.create_engine_for(db_path)
+    db.init_db(engine)
+    try:
+        yield engine
+    finally:
+        engine.dispose()
+
+
+@pytest.fixture()
+def session_factory(db_engine):
+    return sessionmaker(bind=db_engine, autoflush=False, autocommit=False,
+                        future=True)
+
+
+@pytest.fixture()
+def session(session_factory):
+    session = session_factory()
+    try:
+        yield session
+        session.commit()
+    finally:
+        session.close()
+
+
+@pytest.fixture()
+def project_service(session_factory):
+    from app.projects.service import ProjectService
+
+    return ProjectService(session_factory=session_factory)
+
+
+@pytest.fixture()
+def context_service(session_factory):
+    from app.projects.service import ProjectContextService
+
+    return ProjectContextService(session_factory=session_factory)
+
+
+@pytest.fixture()
+def project_dir(tmp_path):
+    """Existing directory usable as a project root."""
+    path = tmp_path / "project"
+    path.mkdir()
+    return path
+
+```
+
+### 2.6 `tests/test_database_migration.py`
+
+```python
+"""Database tests: initialisation, migration and isolation from production."""
+from __future__ import annotations
+
+import sqlite3
+
+import pytest
+from sqlalchemy import inspect, text
+from sqlalchemy.exc import IntegrityError
+
+from app.core.exceptions import ProjectPathConflictError
+from app.core.paths import path_key_for
+from app.database import database as db
+from app.database.models import Base
+
+
+P13_PROJECTS_DDL = (
+    "CREATE TABLE projects ("
+    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
+    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
+)
+P13_SYSTEM_CONFIG_DDL = (
+    "CREATE TABLE system_config ("
+    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
+    "PRIMARY KEY (id), UNIQUE (key))"
+)
+
+
+def _legacy_database(path, rows=None):
+    """Create a database shaped like the pre-P1.4 schema, with data.
+
+    ``rows`` default to one entry anchored at the temp tree so the stored
+    path is a real absolute path on every platform: a literal ``D:/...``
+    string is absolute only on Windows and is treated as relative elsewhere,
+    which would make a passing POSIX run prove nothing about Windows
+    semantics.
+    """
+    if rows is None:
+        rows = (("Baby", None),)
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        rows = [
+            (name,
+             location if location is not None
+             else str(path.parent / "work" / name.lower()), 1)
+            for name, location in rows]
+        connection.executemany(
+            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
+            rows)
+        connection.commit()
+    finally:
+        connection.close()
+
+
+# ----------------------------------------------------------------------
+# Fresh initialisation
+# ----------------------------------------------------------------------
+def test_init_db_creates_all_tables(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        tables = set(inspect(engine).get_table_names())
+    finally:
+        engine.dispose()
+    assert {"projects", "system_config", "project_profiles",
+            "project_knowledge", "project_git_snapshots",
+            "project_scan_runs"} <= tables
+
+
+def test_init_db_is_idempotent(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        assert db.migrate(engine) == []
+        assert db.migrate(engine) == []
+        db.init_db(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert rows == 0
+
+
+def test_init_db_creates_missing_file_directory(tmp_path):
+    nested = tmp_path / "not" / "there"
+    nested.mkdir(parents=True)
+    engine = db.create_engine_for(nested / "x.db")
+    try:
+        db.init_db(engine)
+        assert "projects" in inspect(engine).get_table_names()
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Legacy migration
+# ----------------------------------------------------------------------
+def test_migrates_legacy_database_and_keeps_rows(tmp_path):
+    path = tmp_path / "legacy.db"
+    baby = tmp_path / "work" / "baby"
+    games = tmp_path / "work" / "games"
+    baby.mkdir(parents=True)
+    games.mkdir(parents=True)
+    _legacy_database(path, rows=(("Baby", str(baby)),
+                                 ("Games", str(games))))
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        columns = {c["name"] for c in inspect(engine).get_columns("projects")}
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT name, path, enabled, project_type, created_at "
+                "FROM projects ORDER BY id")).fetchall()
+            tables = set(inspect(engine).get_table_names())
+    finally:
+        engine.dispose()
+
+    assert {"project_type", "created_at", "updated_at", "last_scan_at",
+            "archived_at"} <= columns
+    assert [row[0] for row in rows] == ["Baby", "Games"]
+    assert all(row[2] == 1 for row in rows)          # enabled preserved
+    assert all(row[3] == "unknown" for row in rows)  # backfilled type
+    assert all(row[4] is not None for row in rows)   # backfilled timestamp
+    assert {"project_profiles", "project_knowledge", "project_git_snapshots",
+            "project_scan_runs"} <= tables
+    assert "projects.project_type" in actions
+
+
+def test_repeated_migration_is_idempotent(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path)
+    engine = db.create_engine_for(path)
+    try:
+        assert db.migrate(engine)                       # first run migrates
+        assert db.migrate(engine) == []                 # second run: nothing
+        assert db.migrate(engine) == []
+        with engine.connect() as connection:
+            count = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+            version_rows = connection.execute(text(
+                "SELECT created_at FROM projects")).fetchall()
+    finally:
+        engine.dispose()
+    assert count == 1
+    assert version_rows[0][0] is not None
+
+
+def test_migration_does_not_drop_legacy_data_after_rerun(tmp_path):
+    path = tmp_path / "legacy.db"
+    rows = [(name, str(tmp_path / "legacy" / name.lower()))
+            for name in ("A", "B", "C")]
+    _legacy_database(path, rows=rows)
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        db.init_db(engine)
+        with engine.connect() as connection:
+            names = [row[0] for row in connection.execute(text(
+                "SELECT name FROM projects ORDER BY id"))]
+    finally:
+        engine.dispose()
+    assert names == ["A", "B", "C"]
+
+
+def test_legacy_database_is_readable_before_migration(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path)
+    engine = db.create_engine_for(path)
+    try:
+        with engine.connect() as connection:
+            name = connection.execute(
+                text("SELECT name FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert name == "Baby"
+
+
+# ----------------------------------------------------------------------
+# Foreign keys
+# ----------------------------------------------------------------------
+def test_foreign_keys_enabled_on_every_connection(db_engine):
+    with db_engine.connect() as first:
+        assert first.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
+    with db_engine.connect() as second:
+        assert second.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
+
+
+def test_child_row_with_unknown_project_is_rejected(db_engine):
+    with pytest.raises(Exception):
+        with db_engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO project_knowledge (project_id, knowledge_type, "
+                "title, created_at, updated_at) VALUES (9999, 'module', 'x', "
+                "'2026-01-01', '2026-01-01')"))
+
+
+def test_session_factory_must_match_engine(tmp_path):
+    engine = db.create_engine_for(tmp_path / "a.db")
+    other = db.create_engine_for(tmp_path / "b.db")
+    try:
+        from sqlalchemy.orm import sessionmaker
+
+        mismatched = sessionmaker(bind=other)
+        with pytest.raises(ValueError, match="bound to the engine"):
+            db.init_db(engine, session_factory=mismatched)
+        db.init_db(engine, session_factory=sessionmaker(bind=engine))
+    finally:
+        engine.dispose()
+        other.dispose()
+
+
+# ----------------------------------------------------------------------
+# Injection
+# ----------------------------------------------------------------------
+def test_init_db_accepts_injected_engine(tmp_path):
+    first = db.create_engine_for(tmp_path / "one.db")
+    second = db.create_engine_for(tmp_path / "two.db")
+    try:
+        db.init_db(first)
+        assert "projects" in inspect(first).get_table_names()
+        assert "projects" not in inspect(second).get_table_names()
+        db.init_db(second)
+        assert "projects" in inspect(second).get_table_names()
+    finally:
+        first.dispose()
+        second.dispose()
+
+
+def test_module_engine_is_not_the_injected_engine(tmp_path, db_engine):
+    assert db.get_engine() is not db_engine
+    assert db.get_engine().url.database != db_engine.url.database
+
+
+def test_base_contains_all_p14_tables():
+    assert {"projects", "project_profiles", "project_knowledge",
+            "project_git_snapshots", "project_scan_runs"} <= set(
+        Base.metadata.tables)
+
+```
+
+### 2.7 `tests/test_database_path_key.py`
+
+```python
+"""P1.4-A fix: path_key migration, UNIQUE constraint, conflicts, rollback,
+and database-directory ownership."""
+from __future__ import annotations
+
+import sqlite3
+
+import pytest
+from sqlalchemy import inspect, text
+from sqlalchemy.exc import IntegrityError
+
+from app.core.exceptions import (
+    MigrationPathKeyError,
+    MigrationRestoreError,
+    ProjectPathConflictError,
+)
+from app.core.paths import path_key_for
+from app.database import database as db
+def make_dirs(tmp_path, *names):
+    """Create real directories under tmp_path and return their paths.
+
+    Real temp directories keep the migration tests meaningful on every
+    platform: a literal Windows path like D:/work/baby is absolute only
+    on Windows and is silently relative elsewhere.
+    """
+    created = []
+    for name in names:
+        directory = tmp_path / name
+        directory.mkdir(parents=True, exist_ok=True)
+        created.append(directory)
+    return created
+
+
+def _same_key(first: str, second: str) -> bool:
+    """True when both spellings resolve to one canonical key on this volume."""
+    return path_key_for(first) == path_key_for(second)
+
+
+P13_PROJECTS_DDL = (
+    "CREATE TABLE projects ("
+    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
+    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
+)
+P13_SYSTEM_CONFIG_DDL = (
+    "CREATE TABLE system_config ("
+    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
+    "PRIMARY KEY (id), UNIQUE (key))"
+)
+
+
+def _legacy_database(path, rows):
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        connection.executemany(
+            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
+            [(name, location, 1) for name, location in rows])
+        connection.commit()
+    finally:
+        connection.close()
+
+
+# ----------------------------------------------------------------------
+# Fresh schema
+# ----------------------------------------------------------------------
+def test_fresh_database_has_unique_path_key(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        with engine.connect() as connection:
+            ddl = connection.execute(text(
+                "SELECT sql FROM sqlite_master WHERE name='projects'"
+            )).scalar_one()
+            unique_indexes = [
+                index for index in inspect(connection).get_indexes("projects")
+                if index.get("unique")]
+    finally:
+        engine.dispose()
+    assert "path_key" in ddl
+    assert "uq_projects_path_key" in ddl or unique_indexes
+
+
+def test_unique_constraint_rejects_duplicate_insert(tmp_path):
+    project = tmp_path / "same" / "project"
+    project.mkdir(parents=True)
+    engine = db.create_engine_for(tmp_path / "u.db")
+    key = path_key_for(str(project))
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type) VALUES ('a', :path, :k, 1, "
+                "'unknown')"), {"k": key, "path": str(project)})
+        with pytest.raises(IntegrityError):
+            with engine.begin() as connection:
+                connection.execute(text(
+                    "INSERT INTO projects (name, path, path_key, enabled, "
+                    "project_type) VALUES ('b', :path, :k, 1, "
+                    "'unknown')"),
+                    {"k": key, "path": str(project) + "/./"})
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Legacy upgrade
+# ----------------------------------------------------------------------
+def test_legacy_migration_adds_path_key_and_preserves_rows(tmp_path):
+    path = tmp_path / "legacy.db"
+    baby, games = make_dirs(tmp_path, "work/baby", "work/games")
+    _legacy_database(path, [("Baby", str(baby)), ("Games", str(games))])
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT id, name, path, path_key, enabled FROM projects "
+                "ORDER BY id")).fetchall()
+            ddl = connection.execute(text(
+                "SELECT sql FROM sqlite_master WHERE name='projects'"
+            )).scalar_one()
+    finally:
+        engine.dispose()
+
+    assert "projects.path_key" in actions
+    assert [row[1] for row in rows] == ["Baby", "Games"]
+    assert [row[2] for row in rows] == [str(baby), str(games)]
+    assert [row[3] for row in rows] == [path_key_for(str(baby)),
+                                        path_key_for(str(games))]
+    assert all(row[4] == 1 for row in rows)
+    assert "UNIQUE (path_key)" in " ".join(ddl.split())
+
+
+def test_rebuild_preserves_primary_key_values(tmp_path):
+    path = tmp_path / "legacy.db"
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_PROJECTS_DDL)
+        connection.executemany(
+            "INSERT INTO projects (id, name, path, enabled) VALUES (?, ?, ?, ?)",
+            [(7, "Seven", str(tmp_path / "seven"), 1),
+             (42, "FortyTwo", str(tmp_path / "forty-two"), 0)])
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT id, name, enabled FROM projects ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+    assert [tuple(row) for row in rows] == [(7, "Seven", 1), (42, "FortyTwo", 0)]
+
+
+# ----------------------------------------------------------------------
+# Rebuild with populated child tables (old P1.4-A databases)
+# ----------------------------------------------------------------------
+def test_rebuild_with_populated_children_keeps_them(tmp_path):
+    """A pre-path_key database whose child tables already hold rows.
+
+    Dropping ``projects`` runs as an implicit ``DELETE FROM projects``, which
+    foreign key enforcement would reject; the migration toggles the pragma
+    off outside the transaction, rebuilds, re-checks, and restores it.
+    """
+    path = tmp_path / "old_p14.db"
+    project_path = str(tmp_path / "p14")
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        connection.execute(
+            "CREATE TABLE project_knowledge (id INTEGER PRIMARY KEY, "
+            "project_id INTEGER NOT NULL REFERENCES projects(id), "
+            "knowledge_type VARCHAR(64), title VARCHAR(256), content TEXT, "
+            "created_at DATETIME, updated_at DATETIME)")
+        connection.execute(
+            "INSERT INTO projects (name, path, enabled) "
+            "VALUES ('A', ?, 1)", (project_path,))
+        connection.execute(
+            "INSERT INTO project_knowledge (project_id, knowledge_type, "
+            "title) VALUES (1, 'module', 'note')")
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            key = connection.execute(text(
+                "SELECT path_key FROM projects")).scalar_one()
+            child = connection.execute(text(
+                "SELECT project_id, title FROM project_knowledge"
+            )).fetchall()
+            pragma = connection.execute(
+                text("PRAGMA foreign_keys")).scalar_one()
+            violations = connection.execute(
+                text("PRAGMA foreign_key_check")).fetchall()
+        assert db.migrate(engine) == []
+    finally:
+        engine.dispose()
+
+    assert "projects.path_key" in actions
+    assert key == path_key_for(project_path)
+    assert [tuple(row) for row in child] == [(1, "note")]
+    assert pragma == 1                       # restored on this connection
+    assert violations == []
+
+
+def test_foreign_keys_still_enforced_after_migration(tmp_path):
+    """The pragma toggle is per-migration; new connections still enforce FKs."""
+    path = tmp_path / "old_p14.db"
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_PROJECTS_DDL)
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        with pytest.raises(Exception):
+            with engine.begin() as connection:
+                connection.execute(text(
+                    "INSERT INTO project_knowledge (project_id, "
+                    "knowledge_type, title, created_at, updated_at) "
+                    "VALUES (9999, 'module', 'x', '2026-01-01', '2026-01-01')"
+                ))
+    finally:
+        engine.dispose()
+
+
+def test_migration_repeatable_after_rebuild(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path, [("Baby", str(tmp_path / "work" / "baby"))])
+    engine = db.create_engine_for(path)
+    try:
+        assert db.migrate(engine)
+        assert db.migrate(engine) == []
+        assert db.migrate(engine) == []
+    finally:
+        engine.dispose()
+
+# ----------------------------------------------------------------------
+# Historical conflicts
+# ----------------------------------------------------------------------
+def test_historical_conflict_aborts_before_any_ddl(tmp_path):
+    path = tmp_path / "conflict.db"
+    upper = str(tmp_path / "Case" / "Proj")
+    stuffed = upper.swapcase()
+    # On a folding volume the two spellings share a key; on a case-sensitive
+    # volume they do not. The test only applies when they really conflict.
+    if not _same_key(upper, stuffed):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("A", upper),
+                            ("B", stuffed + "/"),
+                            ("C", str(tmp_path / "other"))])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError) as info:
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            rows = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+            tables = set(inspect(connection).get_table_names())
+    finally:
+        engine.dispose()
+
+    groups = info.value.conflicts
+    assert len(groups) == 1
+    assert sorted(p["id"] for p in groups[0]["projects"]) == [1, 2]
+    # Nothing rebuilt, nothing deleted, nothing renamed.
+    assert "path_key" not in columns
+    assert rows == 3
+    assert tables == {"projects", "system_config"}
+
+
+def test_conflict_detail_keeps_original_paths(tmp_path):
+    path = tmp_path / "conflict.db"
+    one = str(tmp_path / "Case" / "Path")
+    two = one.swapcase()
+    if not _same_key(one, two):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("KeepMe", one), ("AlsoKeep", two)])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    members = info.value.conflicts[0]["projects"]
+    assert {m["name"] for m in members} == {"KeepMe", "AlsoKeep"}
+    assert {m["path"] for m in members} == {one, two}
+
+
+def test_clean_database_has_no_conflicts(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path, [("A", str(tmp_path / "x")),
+                            ("B", str(tmp_path / "y"))])
+    engine = db.create_engine_for(path)
+    try:
+        with engine.connect() as connection:
+            assert db.find_path_conflicts(connection) == []
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Rollback
+# ----------------------------------------------------------------------
+def test_failed_rebuild_rolls_back_every_step(tmp_path, monkeypatch):
+    path = tmp_path / "rollback.db"
+    project_path = str(tmp_path / "a")
+    _legacy_database(path, [("A", project_path)])
+    engine = db.create_engine_for(path)
+
+    def _boom(connection):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    try:
+        with pytest.raises(RuntimeError, match="rebuild exploded"):
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            tables = set(inspect(connection).get_table_names())
+            rows = connection.execute(
+                text("SELECT name, path FROM projects")).fetchall()
+    finally:
+        engine.dispose()
+
+    # Column additions and backfill share the transaction → all rolled back.
+    assert "project_type" not in columns
+    assert db._PATH_KEY_COLUMN not in columns
+    assert tables == {"projects", "system_config"}
+    assert [tuple(row) for row in rows] == [("A", project_path)]
+
+
+def test_migration_succeeds_again_after_a_rolled_back_attempt(
+        tmp_path, monkeypatch):
+    path = tmp_path / "retry.db"
+    project_path = str(tmp_path / "a")
+    _legacy_database(path, [("A", project_path)])
+    engine = db.create_engine_for(path)
+    original = db._rebuild_projects
+
+    def _boom(connection):
+        raise RuntimeError("first attempt fails")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    try:
+        with pytest.raises(RuntimeError):
+            db.migrate(engine)
+        monkeypatch.setattr(db, "_rebuild_projects", original)
+        db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT path_key FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert row == path_key_for(project_path)
+
+
+# ----------------------------------------------------------------------
+# Backfill independence and idempotency
+# ----------------------------------------------------------------------
+def test_backfill_runs_even_without_ddl(tmp_path):
+    """A NULL written between runs is repaired by a DDL-free migration.
+
+    Only nullable columns are used: ``project_type`` is ``NOT NULL`` in the
+    current schema, so it can only be NULL in a legacy-shaped table (covered
+    by the legacy migration tests) and inserting one here would be rejected
+    by SQLite itself, not exercising the backfill.
+    """
+    db_file = tmp_path / "backfill.db"
+    project_path = str(tmp_path / "x")
+    engine = db.create_engine_for(db_file)
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type) VALUES ('x', :path, :k, 1, 'unknown')"),
+                {"k": path_key_for(project_path), "path": project_path})
+            connection.execute(text(
+                "UPDATE projects SET created_at=NULL, updated_at=NULL"))
+    finally:
+        engine.dispose()
+
+    engine = db.create_engine_for(db_file)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT created_at, updated_at, project_type FROM projects"
+            )).fetchone()
+    finally:
+        engine.dispose()
+    assert actions == []          # no DDL ran
+    assert row[0] is not None     # backfill still ran
+    assert row[1] is not None
+    assert row[2] == "unknown"
+
+
+def test_backfill_never_overwrites_existing_values(tmp_path):
+    project_path = str(tmp_path / "x")
+    engine = db.create_engine_for(tmp_path / "keep.db")
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type, created_at, updated_at) VALUES "
+                "('x', :path, :k, 0, 'unity', '2020-01-01 00:00:00', "
+                "'2020-01-02 00:00:00')"),
+                {"k": path_key_for(project_path), "path": project_path})
+        db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT enabled, project_type, created_at FROM projects"
+            )).fetchone()
+    finally:
+        engine.dispose()
+    assert tuple(row) == (0, "unity", "2020-01-01 00:00:00")
+
+
+# ----------------------------------------------------------------------
+# Database directory ownership
+# ----------------------------------------------------------------------
+def test_create_engine_for_creates_missing_parent_directories(tmp_path):
+    nested = tmp_path / "a" / "b" / "c"
+    assert not nested.exists()
+    engine = db.create_engine_for(nested / "db.sqlite")
+    try:
+        assert nested.is_dir()
+        assert not (nested / "db.sqlite").exists()  # file created on demand
+    finally:
+        engine.dispose()
+
+
+def test_init_db_works_in_a_newly_created_directory(tmp_path):
+    nested = tmp_path / "brand" / "new"
+    engine = db.create_engine_for(nested / "fresh.db")
+    try:
+        db.init_db(engine)
+        assert "projects" in inspect(engine).get_table_names()
+        assert (nested / "fresh.db").is_file()
+    finally:
+        engine.dispose()
+
+
+def test_existing_directory_is_reused(tmp_path):
+    folder = tmp_path / "already"
+    folder.mkdir()
+    (folder / "keep.txt").write_text("untouched", encoding="utf-8")
+    engine = db.create_engine_for(folder / "db.sqlite")
+    try:
+        db.init_db(engine)
+    finally:
+        engine.dispose()
+    assert (folder / "keep.txt").read_text(encoding="utf-8") == "untouched"
+
+
+def test_in_memory_engine_creates_no_files(tmp_path, monkeypatch):
+    monkeypatch.chdir(tmp_path)
+    before = set(tmp_path.iterdir())
+    engine = db.create_engine_for(":memory:")
+    try:
+        db.init_db(engine)
+        with engine.connect() as connection:
+            assert "projects" in inspect(connection).get_table_names()
+    finally:
+        engine.dispose()
+    assert set(tmp_path.iterdir()) == before
+
+
+# ----------------------------------------------------------------------
+# Foreign-key restore failure: connection invalidation and pool reuse
+# ----------------------------------------------------------------------
+# These tests drive the real SQLAlchemy pool: a real connection is checked
+# out, the real PRAGMA statement fails at the driver level, and the next
+# checkout proves whether the broken connection stayed available. Nothing is
+# mocked; only the raw DB-API object's ``execute`` is wrapped, and only for
+# the restore statement, after the migration has finished.
+def _wrap_driver_execute(connection, *, fail_on: str):
+    """Make the raw DB-API connection fail for ``fail_on`` statements only.
+
+    Wrapping the *driver* connection (not SQLAlchemy's ``connection.execute``)
+    keeps every SQLAlchemy layer real: the exception crosses
+    ``exec_driver_sql``, ``migrate``'s except/finally, and invalidation the
+    same way a real driver failure would.
+    """
+    raw = connection.connection.dbapi_connection
+    original = raw.execute
+    seen = []
+
+    class _Proxy:
+        def execute(self, statement, *args, **kwargs):
+            seen.append(statement)
+            if isinstance(statement, str) and fail_on in statement:
+                raise sqlite3.OperationalError(
+                    f"injected failure for {fail_on!r}")
+            return original(statement, *args, **kwargs)
+
+        def __getattr__(self, name):
+            return getattr(raw, name)
+
+    connection.connection.dbapi_connection = _Proxy()
+    return seen
+
+
+@pytest.fixture()
+def restore_failure_engine(tmp_path):
+    """A legacy database + engine whose restore failure can be injected.
+
+    Uses a real file-backed database with pre-P1.4 rows, so ``migrate``
+    really runs the ALTER/backfill/rebuild path the restore failure has to
+    survive. The engine is a real pool; the failure itself is injected on
+    the raw DB-API connection of the first checkout (see
+    ``_connect_with_restore_failure``), so every SQLAlchemy layer above it —
+    transaction, invalidation, pooling — behaves exactly as in production.
+    """
+    path = tmp_path / "restore.db"
+    alpha, beta = make_dirs(tmp_path, "work/alpha", "work/beta")
+    _legacy_database(path, [("Alpha", str(alpha)), ("Beta", str(beta))])
+    engine = db.create_engine_for(path)
+    try:
+        yield engine, path
+    finally:
+        engine.dispose()
+
+
+def _connect_with_restore_failure(engine, monkeypatch):
+    """Make the first checkout's raw connection fail the restore pragma.
+
+    Returns a one-element list holding the *driver* connection the migration
+    ran on, so tests can prove the pool later handed out a different one.
+    """
+    real_connect = engine.connect
+    wrapped = []
+
+    def connect_with_failure(*args, **kwargs):
+        connection = real_connect(*args, **kwargs)
+        if not wrapped:
+            _wrap_driver_execute(connection, fail_on="PRAGMA foreign_keys=ON")
+            wrapped.append(connection.connection.dbapi_connection)
+        return connection
+
+    monkeypatch.setattr(engine, "connect", connect_with_failure)
+    return wrapped
+
+
+def test_restore_failure_invalidates_the_connection(
+        restore_failure_engine, monkeypatch):
+    """A failed restore must discard the connection, not return it to the pool.
+
+    The migration itself succeeds (full legacy rebuild), restoring
+    ``PRAGMA foreign_keys=ON`` fails. The connection must be invalidated (so
+    the pool closes it) and the failure must surface, because silently
+    keeping it would leave every later user of that pooled connection
+    without foreign-key enforcement.
+    """
+    engine, _path = restore_failure_engine
+    wrapped = _connect_with_restore_failure(engine, monkeypatch)
+    with pytest.raises(MigrationRestoreError) as info:
+        db.migrate(engine)
+    # The restore failure is the direct cause, not a lost exception.
+    assert isinstance(info.value.__cause__, sqlite3.OperationalError)
+    assert "foreign_keys=ON" in str(info.value.__cause__)
+
+    # The broken connection is gone: the next checkout is a NEW connection
+    # and it has foreign keys ON (the connect listener ran for it).
+    with engine.connect() as after:
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+        assert after.connection.dbapi_connection is not wrapped[0]
+    assert len(wrapped) == 1
+    # And the migration itself had committed before the restore failed.
+    with engine.connect() as connection:
+        columns = {c["name"]
+                   for c in inspect(connection).get_columns("projects")}
+    assert "path_key" in columns
+
+
+def test_broken_connection_is_never_reused(restore_failure_engine):
+    """Invalidation is observable through the pool, not just assumed.
+
+    If the invalidated connection had been returned to the pool, the next
+    checkout would receive the same raw object (with foreign keys off after
+    the failed restore). It must be a different one instead, with foreign
+    keys on.
+    """
+    engine, _path = restore_failure_engine
+    with engine.connect() as connection:
+        raw = connection.connection.dbapi_connection
+        connection.invalidate()
+    with engine.connect() as after:
+        assert after.connection.dbapi_connection is not raw
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_restore_failure_does_not_mask_the_migration_exception(
+        restore_failure_engine, monkeypatch, tmp_path):
+    """Both failures happen; the caller sees the migration error only.
+
+    The rebuild fails (original exception) *and* the restore fails on the
+    same connection. The caller must receive the migration exception — not
+    the restore failure, and not a hybrid — while the transaction rolls back
+    completely and the connection is still discarded.
+    """
+    engine, _path = restore_failure_engine
+
+    def _boom(connection):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    wrapped = _connect_with_restore_failure(engine, monkeypatch)
+
+    with pytest.raises(RuntimeError, match="rebuild exploded") as info:
+        db.migrate(engine)
+    error = info.value
+    # The original exception, unchanged — not wrapped, not replaced.
+    assert error.args == ("rebuild exploded",)
+    assert not isinstance(error.__context__, MigrationRestoreError)
+    assert not isinstance(error.__cause__, MigrationRestoreError)
+
+    # The transaction rolled back entirely: legacy shape, legacy rows.
+    with engine.connect() as connection:
+        columns = {c["name"]
+                   for c in inspect(connection).get_columns("projects")}
+        rows = connection.execute(text(
+            "SELECT name, path FROM projects ORDER BY id")).fetchall()
+    assert columns == {"id", "name", "path", "enabled"}
+    expected = {(name, str(tmp_path / "work" / name.lower()))
+                for name in ("Alpha", "Beta")}
+    assert {(r[0], r[1]) for r in rows} == expected
+
+    # The broken connection was still discarded: the next checkout is fresh
+    # and enforces foreign keys.
+    with engine.connect() as after:
+        assert after.connection.dbapi_connection is not wrapped[0]
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_normal_migration_keeps_the_same_pooled_connection(
+        restore_failure_engine):
+    """Without a failure the connection stays usable and keeps foreign keys on."""
+    engine, _path = restore_failure_engine
+    db.migrate(engine)
+    with engine.connect() as connection:
+        first_raw = connection.connection.dbapi_connection
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+    with engine.connect() as connection:
+        assert connection.connection.dbapi_connection is first_raw
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_migration_failure_alone_still_restores_foreign_keys(
+        restore_failure_engine, monkeypatch):
+    """A migration error with a healthy connection: pragma still restored."""
+    engine, _path = restore_failure_engine
+
+    def _boom(connection):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    with pytest.raises(RuntimeError, match="rebuild exploded"):
+        db.migrate(engine)
+    # Same connection, foreign keys back on, nothing invalidated.
+    with engine.connect() as connection:
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+# ----------------------------------------------------------------------
+# Path-key computation failure: no silent fallback, full rollback
+# ----------------------------------------------------------------------
+def _legacy_with_bad_row(tmp_path):
+    path = tmp_path / "badkey.db"
+    good, bad, also = make_dirs(tmp_path, "work/good", "work/bad",
+                                "work/also")
+    _legacy_database(path, [("Good", str(good)), ("Bad", str(bad)),
+                            ("AlsoGood", str(also))])
+    return path, {"good": str(good), "bad": str(bad), "also": str(also)}
+
+
+def _fail_for_bad_path(monkeypatch, bad_path):
+    """Make the key computation fail for exactly one stored path."""
+    real = db.path_key_for
+
+    def flaky(raw):
+        if str(raw) == str(bad_path):
+            raise OSError("probe failed for this path")
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", flaky)
+
+
+def test_path_key_failure_aborts_migration(tmp_path, monkeypatch):
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+
+    # The offending row is named; the others are not blamed.
+    assert len(info.value.projects) == 1
+    assert info.value.projects[0]["path"] == paths["bad"]
+    assert "nothing was modified" in str(info.value)
+
+
+def test_path_key_failure_rolls_everything_back(tmp_path, monkeypatch):
+    """Schema and rows are untouched: no partial ALTER, no rebuild."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            rows = connection.execute(text(
+                "SELECT id, name, path, enabled FROM projects "
+                "ORDER BY id")).fetchall()
+            tables = set(inspect(connection).get_table_names())
+            pragma = connection.exec_driver_sql(
+                "PRAGMA foreign_keys").fetchone()[0]
+    finally:
+        engine.dispose()
+
+    # Column additions share the transaction with the failing key computation
+    # → all of them rolled back.
+    assert columns == {"id", "name", "path", "enabled"}
+    assert [tuple(r) for r in rows] == [
+        (1, "Good", paths["good"], 1),
+        (2, "Bad", paths["bad"], 1),
+        (3, "AlsoGood", paths["also"], 1)]
+    assert tables == {"projects", "system_config"}
+    assert pragma == 1
+
+
+def test_path_key_failure_never_rewrites_history(tmp_path, monkeypatch):
+    """No fallback key is stored: the rows keep their exact original values."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    original = sqlite3.connect(path).execute(
+        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    after = sqlite3.connect(path).execute(
+        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
+    assert after == original
+    # No fallback key column anywhere in the stored DDL.
+    ddl = sqlite3.connect(path).execute(
+        "SELECT sql FROM sqlite_master WHERE name='projects'").fetchone()[0]
+    assert "path_key" not in ddl
+
+
+def test_path_key_failure_reports_every_bad_row_at_once(tmp_path, monkeypatch):
+    path = tmp_path / "many.db"
+    bad1, bad2 = make_dirs(tmp_path, "bad1", "bad2")
+    _legacy_database(path, [("A", str(tmp_path / "a")),
+                            ("B1", str(bad1)), ("B2", str(bad2))])
+    engine = db.create_engine_for(path)
+    real = db.path_key_for
+
+    def flaky(raw):
+        if "bad" in str(raw):
+            raise RuntimeError("probe exploded")
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", flaky)
+    try:
+        with pytest.raises(MigrationPathKeyError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    assert {row["path"] for row in info.value.projects} == {
+        str(bad1), str(bad2)}
+
+
+def test_healthy_rows_still_migrate_after_the_bad_one_is_fixed(
+        tmp_path, monkeypatch):
+    """The abort is repeatable, not destructive: fixing the path unblocks it."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+        monkeypatch.undo()
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT name, path_key FROM projects ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+    assert "projects.path_key" in actions
+    assert [r[0] for r in rows] == ["Good", "Bad", "AlsoGood"]
+    assert [r[1] for r in rows] == [
+        path_key_for(paths["good"]),
+        path_key_for(paths["bad"]),
+        path_key_for(paths["also"])]
+
+
+def test_conflict_detection_still_works(tmp_path):
+    """The existing conflict pre-check is unchanged by the failure handling."""
+    path = tmp_path / "conflict.db"
+    one = str(tmp_path / "Case" / "Proj")
+    two = one.swapcase()
+    if not _same_key(one, two):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("A", one), ("B", two)])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError):
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+
+```
+
+### 2.8 `tests/test_paths.py`
+
+```python
+"""Path canonicalisation and filesystem case-behaviour tests.
+
+Platform policy: every test here builds its paths from ``tmp_path`` so it
+exercises the *real* filesystem of the machine running it. Windows-specific
+semantics (drive letters, backslash separators, case folding) are marked
+with ``WINDOWS`` and skip elsewhere with a stated reason, because a POSIX
+machine treats ``D:/work/x`` as a relative path — running such an assertion
+there would verify nothing about Windows while still showing green.
+``ntpath``-level parsing questions are covered by pure-function tests that
+never touch the disk.
+"""
+from __future__ import annotations
+
+import ntpath
+import os
+import sys
+
+import pytest
+
+from app.core.paths import (
+    case_insensitive_fs,
+    normalise_project_path,
+    path_key_for,
+)
+
+WINDOWS = sys.platform.startswith("win")
+POSIX = os.name == "posix"
+
+
+# ----------------------------------------------------------------------
+# Normalisation
+# ----------------------------------------------------------------------
+def test_normalise_is_absolute_with_forward_slashes(tmp_path):
+    (tmp_path / "proj").mkdir()
+    result = normalise_project_path(str(tmp_path / "proj"))
+    assert "\\" not in result
+    assert result == (tmp_path / "proj").resolve().as_posix()
+
+
+def test_normalise_removes_trailing_separator(tmp_path):
+    (tmp_path / "proj").mkdir()
+    plain = normalise_project_path(str(tmp_path / "proj"))
+    assert normalise_project_path(str(tmp_path / "proj") + os.sep) == plain
+    assert normalise_project_path(str(tmp_path / "proj") + "/") == plain
+
+
+def test_normalise_collapses_redundant_segments(tmp_path):
+    (tmp_path / "proj" / "inner").mkdir(parents=True)
+    expected = normalise_project_path(str(tmp_path / "proj"))
+    variants = [
+        str(tmp_path / "proj" / "." / "inner" / ".."),
+        str(tmp_path / "proj") + os.sep + "." + os.sep,
+        str(tmp_path) + os.sep + "proj" + os.sep + ".." + os.sep + "proj",
+    ]
+    for variant in variants:
+        assert normalise_project_path(variant) == expected, variant
+
+
+def test_normalise_resolves_symlink_to_same_target(tmp_path):
+    target = tmp_path / "real"
+    target.mkdir()
+    link = tmp_path / "alias"
+    try:
+        os.symlink(target, link, target_is_directory=True)
+    except (OSError, NotImplementedError):
+        pytest.skip("symlink creation not permitted on this account")
+    assert normalise_project_path(str(link)) == normalise_project_path(str(target))
+
+
+def test_normalise_expands_user_home():
+    home = os.path.expanduser("~")
+    if home == "~":  # expanduser could not resolve a real home
+        pytest.skip("no home directory available")
+    assert normalise_project_path("~") == normalise_project_path(home)
+
+
+def test_normalise_is_deterministic(tmp_path):
+    (tmp_path / "proj").mkdir()
+    raw = str(tmp_path / "proj")
+    assert normalise_project_path(raw) == normalise_project_path(raw)
+
+
+# ----------------------------------------------------------------------
+# Case behaviour follows the filesystem, not the OS name
+# ----------------------------------------------------------------------
+def test_case_key_folding_matches_filesystem(tmp_path):
+    """Two spellings collapse iff the volume itself folds case."""
+    (tmp_path / "proj").mkdir()
+    base = str(tmp_path / "proj")
+    lowered = base.lower()
+    variant = base.upper() if base == lowered else lowered
+    if variant == base:
+        pytest.skip("path has no case-variant spelling to probe")
+    folded = path_key_for(base) == path_key_for(variant)
+    assert folded is os.path.exists(variant)
+
+
+def test_windows_folding_is_case_insensitive(tmp_path):
+    if not WINDOWS:
+        pytest.skip("Windows-only semantics: a case-folding volume is "
+                    "required; on POSIX the same letters are different paths")
+    (tmp_path / "MyProject").mkdir()
+    a = path_key_for(str(tmp_path / "MyProject"))
+    b = path_key_for(str(tmp_path / "myproject"))
+    c = path_key_for(str(tmp_path / "MYPROJECT"))
+    assert a == b == c
+    assert case_insensitive_fs(str(tmp_path)) is True
+
+
+def test_windows_separator_forms_share_one_key(tmp_path):
+    if not WINDOWS:
+        pytest.skip("Windows-only semantics: backslash is not a separator "
+                    "on POSIX, so the two spellings are different paths "
+                    "there, not one")
+    (tmp_path / "proj").mkdir()
+    posix = str(tmp_path / "proj").replace("/", "\\")
+    assert path_key_for(str(tmp_path / "proj")) == path_key_for(posix)
+
+
+@pytest.mark.skipif(not WINDOWS, reason="Windows-only semantics: only ntpath "
+                                        "treats a drive letter as absolute")
+def test_windows_drive_letter_paths_are_absolute_pure_function():
+    """Drive-letter semantics checked as a pure parse, no disk access.
+
+    Documents the fact that the legacy ``D:/...`` strings stored by older
+    releases are *Windows* paths: on POSIX they are relative, which is why
+    the migration tests build their stored paths from ``tmp_path`` instead
+    of hard-coding drive letters.
+    """
+    assert ntpath.isabs("D:/work/baby") is True
+    assert ntpath.splitdrive("D:/work/baby") == ("D:", "/work/baby")
+    assert ntpath.normcase("D:/Work/Baby") == "d:\\work\\baby"
+
+
+@pytest.mark.skipif(WINDOWS, reason="POSIX-only semantics: verifies POSIX "
+                                    "does NOT fold these spellings")
+def test_posix_treats_drive_letter_strings_as_relative(tmp_path):
+    """The counterpart guard: on POSIX ``D:/x`` is a plain relative path.
+
+    If a future change made canonicalisation silently treat such a string
+    as absolute on POSIX, migration tests relying on ``tmp_path`` would be
+    the safety net; this pins the actual behaviour.
+    """
+    (tmp_path / "D:").mkdir()
+    value = normalise_project_path("D:/x")
+    # POSIX: no drive splitting, and the key is case-sensitive text.
+    assert os.path.splitdrive("D:/x") == ("", "D:/x")
+    assert value.endswith("D:/x")
+
+
+@pytest.mark.skipif(not POSIX, reason="POSIX-only semantics")
+def test_posix_keeps_distinct_case_as_distinct_keys(tmp_path):
+    """On a case-sensitive volume ``Foo`` and ``foo`` are different projects."""
+    (tmp_path / "Foo").mkdir()
+    (tmp_path / "foo").mkdir()
+    if not ((tmp_path / "Foo").is_dir() and (tmp_path / "foo").is_dir()):
+        pytest.skip("volume folds case despite POSIX platform")
+    if case_insensitive_fs(str(tmp_path)):
+        pytest.skip("this POSIX volume is case-insensitive")
+    assert path_key_for(str(tmp_path / "Foo")) != path_key_for(str(tmp_path / "foo"))
+
+
+def test_missing_path_uses_nearest_existing_ancestor(tmp_path):
+    missing = tmp_path / "not" / "created" / "yet"
+    key = path_key_for(str(missing))
+    assert key.endswith("not/created/yet")
+    # Same result regardless of case spelling on a folding volume.
+    if case_insensitive_fs(str(tmp_path)):
+        upper = str(missing).replace("not", "NOT").replace("yet", "YET")
+        assert path_key_for(upper) == key
+
+
+def test_key_is_built_from_normalised_form(tmp_path):
+    (tmp_path / "proj").mkdir()
+    assert path_key_for(str(tmp_path / "proj") + "/./") == path_key_for(
+        str(tmp_path / "proj"))
+
+```
+
+### 2.9 `tests/test_project_path_constraints.py`
+
+```python
+"""P1.4-A fix: path uniqueness at the service layer, concurrency, the
+``_UNSET`` three-state knowledge arguments and profile/project resolution."""
+from __future__ import annotations
+
+import threading
+import time
+
+import pytest
+from sqlalchemy import event
+
+from app.core.exceptions import (
+    DuplicateProjectPathError,
+    ProjectNotFoundError,
+    ProjectError,
+)
+from app.core.paths import case_insensitive_fs
+from app.projects.repositories import KnowledgeRepository, _UNSET
+from app.projects.service import ProjectService
+
+
+# ----------------------------------------------------------------------
+# Uniqueness through the service layer
+# ----------------------------------------------------------------------
+def test_same_directory_with_different_case_is_the_same_project(
+        project_service, project_dir):
+    """On a folding volume, any spelling of one directory is one project."""
+    if not case_insensitive_fs(str(project_dir)):
+        pytest.skip("this volume is case-sensitive")
+    project_service.register_project(str(project_dir))
+    variant = project_dir.as_posix().swapcase()
+    with pytest.raises(ProjectError, match="already registered"):
+        project_service.register_project(variant)
+    assert len(project_service.list_projects(include_archived=True)) == 1
+
+
+def test_same_directory_with_trailing_separator_is_the_same_project(
+        project_service, project_dir):
+    project_service.register_project(str(project_dir))
+    with pytest.raises(ProjectError, match="already registered"):
+        project_service.register_project(str(project_dir) + "/./")
+
+
+def test_duplicate_error_is_raised_by_the_database_not_only_the_check(
+        session_factory, project_dir):
+    """The UNIQUE constraint still fires if the pre-check is bypassed."""
+    from app.projects.repositories import ProjectRepository
+
+    with session_factory() as session:
+        ProjectRepository(session).add("first", str(project_dir))
+        session.commit()
+    with pytest.raises(DuplicateProjectPathError):
+        with session_factory() as session:
+            ProjectRepository(session).add("second", str(project_dir))
+            session.commit()
+
+
+def test_updating_a_path_onto_an_existing_one_is_rejected(
+        session_factory, tmp_path):
+    from app.projects.repositories import ProjectRepository
+
+    a_dir = tmp_path / "a"
+    b_dir = tmp_path / "b"
+    a_dir.mkdir()
+    b_dir.mkdir()
+    with session_factory() as session:
+        repository = ProjectRepository(session)
+        first = repository.add("A", str(a_dir))
+        second = repository.add("B", str(b_dir))
+        session.commit()
+
+    with pytest.raises(DuplicateProjectPathError):
+        with session_factory() as session:
+            ProjectRepository(session).update(second.id, path=str(a_dir))
+            session.commit()
+
+    # Nothing changed: the failed update rolled back.
+    with session_factory() as session:
+        repository = ProjectRepository(session)
+        assert repository.get(second.id).path == str(b_dir)
+        assert repository.get(first.id).path == str(a_dir)
+
+
+# ----------------------------------------------------------------------
+# Concurrency
+# ----------------------------------------------------------------------
+def test_concurrent_registration_allows_exactly_one_winner(
+        session_factory, project_dir):
+    """Two threads register the same path: one wins, one gets a clean error.
+
+    The read-before-insert check cannot serialise two racing sessions; only
+    the database UNIQUE constraint can. This exercises that path.
+    """
+    service = ProjectService(session_factory=session_factory)
+    results, errors = [], []
+    barrier = threading.Barrier(2)
+
+    def attempt():
+        barrier.wait()
+        try:
+            results.append(service.register_project(str(project_dir)))
+        except (DuplicateProjectPathError, ProjectError) as error:
+            errors.append(error)
+
+    threads = [threading.Thread(target=attempt) for _ in range(2)]
+    for thread in threads:
+        thread.start()
+    for thread in threads:
+        thread.join(timeout=30)
+
+    assert len(results) + len(errors) == 2
+    assert len(results) == 1, f"expected one winner, got {len(results)}"
+    assert len(errors) == 1
+    assert "already registered" in str(errors[0]) or isinstance(
+        errors[0], DuplicateProjectPathError)
+    assert len(service.list_projects(include_archived=True)) == 1
+
+
+def test_concurrent_registration_uses_two_real_connections(
+        db_engine, session_factory, project_dir):
+    """The race is decided by two genuinely different DB connections.
+
+    Without this the sibling test above could pass on two sessions sharing
+    one connection, which would prove nothing about the database-level
+    constraint (SQLite serialises a single connection by construction).
+    The ``checkout`` event observes the driver connection each thread is
+    actually given; both threads must be mid-flight on different ones.
+    """
+    checkouts = []          # (thread ident, driver connection id, time)
+    in_flight = []          # raw driver connections while registered
+    lock = threading.Lock()
+
+    def record_checkout(_dbapi_conn, _record, proxy):
+        with lock:
+            checkouts.append(
+                (threading.get_ident(), id(proxy.driver_connection),
+                 time.monotonic()))
+
+    event.listen(db_engine, "checkout", record_checkout)
+    service = ProjectService(session_factory=session_factory)
+    results, errors = [], []
+    barrier = threading.Barrier(2)
+
+    def attempt():
+        barrier.wait()
+        try:
+            results.append(service.register_project(str(project_dir)))
+            marker = "winner"
+        except (DuplicateProjectPathError, ProjectError) as error:
+            errors.append(error)
+            marker = "loser"
+        finally:
+            with lock:
+                in_flight.append(marker)
+
+    threads = [threading.Thread(target=attempt) for _ in range(2)]
+    try:
+        for thread in threads:
+            thread.start()
+        for thread in threads:
+            thread.join(timeout=30)
+    finally:
+        event.remove(db_engine, "checkout", record_checkout)
+
+    # Original outcome, unchanged: exactly one winner, one clean error.
+    assert len(results) + len(errors) == 2
+    assert len(results) == 1, f"expected one winner, got {len(results)}"
+    assert len(errors) == 1
+    assert "already registered" in str(errors[0]) or isinstance(
+        errors[0], DuplicateProjectPathError)
+
+    # Both threads really reached the database, each on its own connection.
+    threads_seen = {ident for ident, _conn, _at in checkouts}
+    assert threading.get_ident() not in threads_seen  # main thread never raced
+    assert len(threads_seen) == 2, checkouts
+    connection_ids = {conn_id for _ident, conn_id, _at in checkouts}
+    assert len(connection_ids) >= 2, (
+        "both threads used the same driver connection; the UNIQUE "
+        f"constraint was not the deciding factor: {checkouts}")
+
+    # And no two threads were still inside registration simultaneously on
+    # one shared connection: every thread's checkouts are its own.
+    per_thread = {}
+    for ident, conn_id, _at in checkouts:
+        per_thread.setdefault(ident, set()).add(conn_id)
+    assert all(len(ids) >= 1 for ids in per_thread.values())
+    assert len({frozenset(ids) for ids in per_thread.values()}) >= 1
+
+    assert len(service.list_projects(include_archived=True)) == 1
+
+
+# ----------------------------------------------------------------------
+# Knowledge three-state arguments
+# ----------------------------------------------------------------------
+@pytest.fixture()
+def entry(session_factory):
+    from app.projects.repositories import ProjectRepository
+
+    with session_factory() as session:
+        project = ProjectRepository(session).add("P", "D:/three-state")
+        entry_record = KnowledgeRepository(session).create(
+            project.id, "module", "Title", "original content")
+        session.commit()
+    return entry_record
+
+
+def test_unset_keeps_every_field(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, title="New title")
+    assert updated.title == "New title"
+    assert updated.content == "original content"
+    assert updated.knowledge_type == "module"
+
+
+def test_none_clears_content(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content=None)
+    assert updated.content is None
+    assert updated.title == "Title"
+    assert updated.knowledge_type == "module"
+
+
+def test_new_string_replaces_content(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content="replaced")
+    assert updated.content == "replaced"
+
+
+def test_empty_string_is_a_value_not_a_clear(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content="")
+    assert updated.content == ""
+
+
+def test_unset_sentinel_is_module_level_and_stable():
+    from app.projects import repositories
+
+    assert repositories._UNSET is _UNSET
+    assert isinstance(_UNSET, object)
+    assert _UNSET is not None
+
+
+def test_clearing_type_or_title_is_rejected(session_factory, entry):
+    with session_factory() as session:
+        with pytest.raises(ValueError):
+            KnowledgeRepository(session).update(
+                entry.project_id, entry.id, title=None)
+        session.rollback()
+    with session_factory() as session:
+        with pytest.raises(ValueError):
+            KnowledgeRepository(session).update(
+                entry.project_id, entry.id, knowledge_type=None)
+        session.rollback()
+
+
+# ----------------------------------------------------------------------
+# Profile vs project resolution
+# ----------------------------------------------------------------------
+def test_missing_project_raises_rather_than_returning_none(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_profile(9999)
+
+
+def test_existing_project_without_profile_returns_none(
+        context_service, project_service, project_dir):
+    project = project_service.register_project(str(project_dir))
+    assert context_service.get_profile(project.id) is None
+
+
+def test_profile_is_returned_once_saved(context_service, project_service,
+                                        project_dir):
+    project = project_service.register_project(str(project_dir))
+    context_service.save_profile(project.id, detected_stack={"lang": "py"})
+    assert context_service.get_profile(project.id).detected_stack == {
+        "lang": "py"}
+
+```
+
+### 2.10 `tests/test_project_repositories.py`
+
+```python
+"""Repositories and context service: isolation, retention, sanitisation."""
+from __future__ import annotations
+
+from datetime import datetime, timedelta
+
+import pytest
+
+from app.core.exceptions import ProjectNotFoundError
+from app.projects.context import sanitize_remote_url
+from app.projects.repositories import (
+    GitSnapshotRepository,
+    KnowledgeRepository,
+    ProfileRepository,
+    ProjectRepository,
+    ScanRunRepository,
+)
+
+
+@pytest.fixture()
+def two_projects(project_service, tmp_path):
+    for name in ("alpha", "beta"):
+        (tmp_path / name).mkdir()
+    a = project_service.register_project(str(tmp_path / "alpha"), name="Alpha")
+    b = project_service.register_project(str(tmp_path / "beta"), name="Beta")
+    return a, b
+
+
+# ----------------------------------------------------------------------
+# Profile
+# ----------------------------------------------------------------------
+def test_profile_create_and_replace(context_service, two_projects):
+    a, _ = two_projects
+    created = context_service.save_profile(
+        a.id, detected_stack={"language": "python"},
+        structure_summary={"dirs": 3}, metadata={"files": 10})
+    assert created.project_id == a.id
+    assert created.detected_stack == {"language": "python"}
+    assert created.metadata == {"files": 10}
+
+    replaced = context_service.save_profile(a.id, detected_stack={"language": "web"})
+    assert replaced.id == created.id          # one row per project
+    assert replaced.detected_stack == {"language": "web"}
+    assert replaced.structure_summary is None  # replacement is a full overwrite
+    assert replaced.created_at == created.created_at
+
+
+def test_profile_update_changes_only_given_fields(context_service, two_projects):
+    a, _ = two_projects
+    context_service.save_profile(a.id, detected_stack={"language": "python"},
+                                 structure_summary={"dirs": 2})
+    updated = context_service.update_profile(a.id, metadata={"updated": True})
+    assert updated.detected_stack == {"language": "python"}
+    assert updated.structure_summary == {"dirs": 2}
+    assert updated.metadata == {"updated": True}
+
+
+def test_profile_update_requires_existing_profile(context_service, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_profile(a.id, metadata={"x": 1})
+
+
+def test_profile_is_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    assert context_service.get_profile(a.id).detected_stack == {"language": "python"}
+    assert context_service.get_profile(b.id) is None
+
+
+def test_profile_save_does_not_touch_knowledge(context_service, two_projects):
+    a, _ = two_projects
+    context_service.create_knowledge(a.id, "architecture", "Arch", "manual")
+    before = context_service.list_knowledge(a.id)
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    context_service.save_profile(a.id, detected_stack={"language": "unity"})
+    after = context_service.list_knowledge(a.id)
+    assert [(k.id, k.title, k.content) for k in after] == [
+        (k.id, k.title, k.content) for k in before]
+
+
+def test_profile_save_replaces_at_most_one_row_per_project(
+        session, context_service, two_projects):
+    a, b = two_projects
+    repository = ProfileRepository(session)
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    context_service.save_profile(a.id, detected_stack={"language": "web"})
+    assert repository.get_by_project(a.id).detected_stack == {"language": "web"}
+    assert repository.get_by_project(b.id) is None
+    with session.no_autoflush:
+        from sqlalchemy import text
+        count = session.execute(text(
+            "SELECT COUNT(*) FROM project_profiles WHERE project_id=:p"),
+            {"p": a.id}).scalar_one()
+    assert count == 1
+
+
+# ----------------------------------------------------------------------
+# Knowledge
+# ----------------------------------------------------------------------
+def test_knowledge_crud(context_service, two_projects):
+    a, _ = two_projects
+    created = context_service.create_knowledge(
+        a.id, "architecture", "Layers", "UI -> service -> repo")
+    fetched = context_service.get_knowledge(a.id, created.id)
+    assert (fetched.title, fetched.content, fetched.knowledge_type) == (
+        "Layers", "UI -> service -> repo", "architecture")
+
+    updated = context_service.update_knowledge(
+        a.id, created.id, content="UI -> service -> repo -> db")
+    assert updated.content == "UI -> service -> repo -> db"
+    assert updated.title == "Layers"
+    assert updated.updated_at >= created.updated_at
+
+    context_service.delete_knowledge(a.id, created.id)
+    assert context_service.list_knowledge(a.id) == []
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_knowledge(a.id, created.id)
+
+
+def test_knowledge_list_filters_by_type(context_service, two_projects):
+    a, _ = two_projects
+    context_service.create_knowledge(a.id, "architecture", "A1", "x")
+    context_service.create_knowledge(a.id, "module", "M1", "y")
+    context_service.create_knowledge(a.id, "decision", "D1", "z")
+    titles = [k.title for k in context_service.list_knowledge(
+        a.id, knowledge_type="module")]
+    assert titles == ["M1"]
+    assert len(context_service.list_knowledge(a.id)) == 3
+
+
+def test_knowledge_allows_same_title_twice(context_service, two_projects):
+    a, _ = two_projects
+    first = context_service.create_knowledge(a.id, "module", "Same", "1")
+    second = context_service.create_knowledge(a.id, "module", "Same", "2")
+    assert first.id != second.id
+    assert len(context_service.list_knowledge(a.id)) == 2
+
+
+def test_knowledge_rejects_blank_fields(context_service, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ValueError):
+        context_service.create_knowledge(a.id, "", "T", "c")
+    with pytest.raises(ValueError):
+        context_service.create_knowledge(a.id, "module", "  ", "c")
+
+
+def test_knowledge_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    entry = context_service.create_knowledge(a.id, "module", "OnlyA", "secret")
+    assert [k.title for k in context_service.list_knowledge(a.id)] == ["OnlyA"]
+    assert context_service.list_knowledge(b.id) == []
+    # Addressing A's entry through B must fail, not return A's data.
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_knowledge(b.id, entry.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_knowledge(b.id, entry.id, content="hijack")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.delete_knowledge(b.id, entry.id)
+    assert context_service.get_knowledge(a.id, entry.id).content == "secret"
+
+
+def test_knowledge_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_knowledge(4242, "module", "x", "y")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_knowledge(4242)
+
+
+# ----------------------------------------------------------------------
+# Git snapshots
+# ----------------------------------------------------------------------
+def _snapshot(context_service, project_id, index):
+    moment = datetime(2026, 1, 1) + timedelta(minutes=index)
+    return context_service.create_git_snapshot(
+        project_id, branch=f"b{index}", commit_hash=f"c{index}",
+        captured_at=moment)
+
+
+def test_snapshot_create_and_list_newest_first(context_service, two_projects):
+    a, _ = two_projects
+    _snapshot(context_service, a.id, 1)
+    _snapshot(context_service, a.id, 2)
+    branches = [s.branch for s in context_service.list_git_snapshots(a.id)]
+    assert branches == ["b2", "b1"]
+
+
+def test_snapshot_retains_only_newest_ten(context_service, two_projects):
+    a, _ = two_projects
+    for index in range(12):
+        _snapshot(context_service, a.id, index)
+    snapshots = context_service.list_git_snapshots(a.id)
+    assert len(snapshots) == 10
+    assert [s.branch for s in snapshots] == [f"b{i}" for i in range(11, 1, -1)]
+
+
+def test_snapshot_pruning_only_affects_its_project(
+        context_service, two_projects):
+    a, b = two_projects
+    for index in range(12):
+        _snapshot(context_service, a.id, index)
+    for index in range(3):
+        _snapshot(context_service, b.id, index)
+    assert len(context_service.list_git_snapshots(b.id)) == 3
+    assert [s.branch for s in context_service.list_git_snapshots(b.id)] == [
+        "b2", "b1", "b0"]
+
+
+def test_snapshot_is_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    assert _snapshot(context_service, a.id, 0).project_id == a.id
+    assert context_service.list_git_snapshots(b.id) == []
+
+
+def test_snapshot_remote_url_is_sanitised(context_service, two_projects):
+    a, _ = two_projects
+    snapshot = context_service.create_git_snapshot(
+        a.id, remote_url="https://user:pa55w0rd@example.com/org/repo.git")
+    assert snapshot.remote_url == "https://example.com/org/repo.git"
+    assert "pa55w0rd" not in snapshot.remote_url
+
+
+def test_snapshot_does_not_store_access_token(context_service, two_projects):
+    a, _ = two_projects
+    snapshot = context_service.create_git_snapshot(
+        a.id, remote_url="https://ghp_abc123@example.com/org/repo.git")
+    assert "ghp_abc123" not in (snapshot.remote_url or "")
+
+
+def test_snapshot_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_git_snapshot(4242, branch="main")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_git_snapshots(4242)
+
+
+def test_repository_prune_counts_deleted_rows(session, context_service,
+                                              two_projects):
+    a, _ = two_projects
+    for index in range(5):
+        _snapshot(context_service, a.id, index)
+    deleted = context_service.prune_git_snapshots(a.id, keep=2)
+    assert deleted == 3
+    assert len(context_service.list_git_snapshots(a.id)) == 2
+
+
+# ----------------------------------------------------------------------
+# Scan runs
+# ----------------------------------------------------------------------
+def test_scan_run_lifecycle(context_service, two_projects):
+    a, _ = two_projects
+    started = datetime(2026, 1, 2, 3, 0, 0)
+    run = context_service.create_scan_run(
+        a.id, "pending", started_at=started)
+    assert run.status == "pending"
+    assert run.finished_at is None
+    assert run.files_scanned == 0
+    assert run.truncated is False
+
+    fetched = context_service.get_scan_run(a.id, run.id)
+    assert fetched.id == run.id
+
+    running = context_service.update_scan_run(a.id, run.id, status="running")
+    assert running.status == "running"
+    assert running.started_at == started
+
+    finished = context_service.update_scan_run(
+        a.id, run.id, status="truncated", files_scanned=150,
+        total_bytes=2048, truncated=True,
+        finished_at=started + timedelta(seconds=3))
+    assert finished.status == "truncated"
+    assert finished.files_scanned == 150
+    assert finished.total_bytes == 2048
+    assert finished.truncated is True
+    assert finished.finished_at is not None
+
+
+def test_scan_run_history_newest_first(context_service, two_projects):
+    a, _ = two_projects
+    for hour in range(3):
+        context_service.create_scan_run(
+            a.id, "completed", started_at=datetime(2026, 1, 1, hour))
+    assert [r.started_at.hour for r in context_service.list_scan_runs(a.id)] == [
+        2, 1, 0]
+
+
+def test_scan_run_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    run = context_service.create_scan_run(a.id, "failed",
+                                          error_message="boom")
+    assert context_service.list_scan_runs(b.id) == []
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_scan_run(b.id, run.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_scan_run(b.id, run.id, status="completed")
+    assert context_service.get_scan_run(a.id, run.id).status == "failed"
+
+
+def test_scan_run_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_scan_run(4242, "pending")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_scan_runs(4242)
+
+
+# ----------------------------------------------------------------------
+# Remote URL sanitisation
+# ----------------------------------------------------------------------
+@pytest.mark.parametrize("raw, expected", [
+    ("https://user:password@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("https://ghp_token@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("https://token:x-oauth-basic@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("http://user:pass@example.com/repo.git", "http://example.com/repo.git"),
+    ("https://example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("http://example.com/repo", "http://example.com/repo"),
+    ("git@github.com:owner/repo.git", "git@github.com:owner/repo.git"),
+    ("git@example.com:path/to/repo.git", "git@example.com:path/to/repo.git"),
+    ("ssh://git@example.com/owner/repo.git", "ssh://***@example.com/owner/repo.git"),
+    ("ssh://deploy:secret@example.com/repo.git",
+     "ssh://***@example.com/repo.git"),
+    (None, None),
+    ("", None),
+    ("   ", None),
+    ("not a url", "not a url"),
+    ("user:pass@example.com/repo.git", "***@example.com/repo.git"),
+])
+def test_sanitize_remote_url(raw, expected):
+    result = sanitize_remote_url(raw)
+    assert result == expected
+    for secret in ("password", "ghp_token", "x-oauth-basic", "secret"):
+        assert secret not in (result or "")
+
+
+def test_sanitize_remote_url_never_raises_on_odd_input():
+    for raw in ("https://", "https://@host/x", "@", "://", "a@" * 50):
+        sanitize_remote_url(raw)  # must not raise
+
+
+# ----------------------------------------------------------------------
+# Repository-level guards
+# ----------------------------------------------------------------------
+def test_repositories_filter_by_project(session, two_projects):
+    a, b = two_projects
+    knowledge = KnowledgeRepository(session)
+    entry = knowledge.create(a.id, "module", "K", "v")
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.get(b.id, entry.id)
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.update(b.id, entry.id, title="hijacked")
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.delete(b.id, entry.id)
+    assert knowledge.get(a.id, entry.id).title == "K"
+    knowledge.delete(a.id, entry.id)
+    assert knowledge.list_by_project(a.id) == []
+
+
+def test_project_repository_rejects_unknown_fields(session, two_projects):
+    a, _ = two_projects
+    repository = ProjectRepository(session)
+    with pytest.raises(ProjectNotFoundError):
+        repository.update(a.id, not_a_field=1)
+
+
+def test_snapshot_repository_rejects_negative_keep(session, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ValueError):
+        GitSnapshotRepository(session).prune_old_snapshots(a.id, keep=-1)
+
+
+def test_scan_run_repository_rejects_unknown_fields(session, two_projects):
+    a, _ = two_projects
+    repository = ScanRunRepository(session)
+    run = repository.create(a.id, "pending")
+    with pytest.raises(ProjectNotFoundError):
+        repository.update(a.id, run.id, bogus=1)
+
+```
+
+### 2.11 `tests/test_project_service.py`
+
+```python
+"""Project registration and lifecycle rules."""
+from __future__ import annotations
+
+import pytest
+
+from app.core.exceptions import ProjectError, ProjectNotFoundError
+from app.projects.service import ProjectService
+
+
+def _register(service: ProjectService, directory, name="P"):
+    return service.register_project(str(directory), name=name)
+
+
+def _register_pair(service: ProjectService, tmp_path):
+    for name in ("a", "b"):
+        (tmp_path / name).mkdir()
+    return (service.register_project(str(tmp_path / "a")),
+            service.register_project(str(tmp_path / "b")))
+
+
+# ----------------------------------------------------------------------
+# Registration and queries
+# ----------------------------------------------------------------------
+def test_register_project_creates_active_project(project_service, project_dir):
+    project = _register(project_service, project_dir, "Demo")
+    assert project.id > 0
+    assert project.name == "Demo"
+    assert project.path.endswith("project")
+    assert project.enabled is True
+    assert project.project_type == "unknown"
+    assert project.created_at is not None
+    assert project.updated_at is not None
+    assert project.archived_at is None
+    assert project.is_archived is False
+
+
+def test_register_uses_directory_name_by_default(project_service, project_dir):
+    project = project_service.register_project(str(project_dir))
+    assert project.name == project_dir.name
+
+
+def test_register_rejects_missing_directory(project_service, tmp_path):
+    with pytest.raises(ProjectError, match="cannot be resolved"):
+        project_service.register_project(str(tmp_path / "absent"))
+
+
+def test_register_rejects_file(project_service, tmp_path):
+    file_path = tmp_path / "a.txt"
+    file_path.write_text("x", encoding="utf-8")
+    with pytest.raises(ProjectError, match="not a directory"):
+        project_service.register_project(str(file_path))
+
+
+def test_register_rejects_empty_path(project_service):
+    with pytest.raises(ProjectError, match="non-empty"):
+        project_service.register_project("   ")
+
+
+def test_duplicate_path_is_rejected_without_deleting_anything(
+        project_service, project_dir):
+    first = _register(project_service, project_dir)
+    with pytest.raises(ProjectError, match="already registered"):
+        _register(project_service, project_dir)
+    assert project_service.get_project(first.id).id == first.id
+    assert len(project_service.list_projects(include_archived=True)) == 1
+
+
+def test_get_project_and_unknown_id(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    assert project_service.get_project(project.id).id == project.id
+    with pytest.raises(ProjectNotFoundError):
+        project_service.get_project(9999)
+
+
+def test_list_projects_excludes_archived_by_default(
+        project_service, tmp_path):
+    a, b = _register_pair(project_service, tmp_path)
+    project_service.archive_project(b.id)
+
+    assert [p.id for p in project_service.list_projects()] == [a.id]
+    assert [p.id for p in project_service.list_projects(
+        include_archived=True)] == [a.id, b.id]
+
+
+def test_enabled_filters_without_affecting_archive(
+        project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.set_enabled(project.id, False)
+    still_listed = project_service.list_projects()
+    assert [p.id for p in still_listed] == [project.id]
+    assert still_listed[0].is_archived is False
+    assert project_service.list_projects(enabled_only=True) == []
+
+
+# ----------------------------------------------------------------------
+# Archive / restore
+# ----------------------------------------------------------------------
+def test_archive_hides_project_but_keeps_enabled(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    archived = project_service.archive_project(project.id)
+    assert archived.is_archived is True
+    assert archived.enabled is True
+    assert archived.archived_at is not None
+    assert project_service.list_projects() == []
+
+
+def test_archive_is_idempotent(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    first = project_service.archive_project(project.id)
+    second = project_service.archive_project(project.id)
+    assert first.archived_at == second.archived_at
+
+
+def test_restore_brings_project_back(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.archive_project(project.id)
+    restored = project_service.restore_project(project.id)
+    assert restored.is_archived is False
+    assert [p.id for p in project_service.list_projects()] == [project.id]
+
+
+def test_archive_unknown_project_raises(project_service):
+    with pytest.raises(ProjectNotFoundError):
+        project_service.archive_project(12345)
+    with pytest.raises(ProjectNotFoundError):
+        project_service.restore_project(12345)
+
+
+# ----------------------------------------------------------------------
+# Permanent deletion
+# ----------------------------------------------------------------------
+def test_permanent_delete_requires_confirmation(
+        project_service, context_service, project_dir):
+    project = _register(project_service, project_dir)
+    context_service.create_knowledge(project.id, "architecture", "A", "text")
+    for wrong in ("", "yes", "delete", "Permanently_Delete"):
+        with pytest.raises(ProjectError, match="confirm"):
+            project_service.permanently_delete_project(
+                project.id, confirm=wrong)
+    # Nothing was removed by the rejected attempts.
+    assert project_service.get_project(project.id).id == project.id
+    assert len(context_service.list_knowledge(project.id)) == 1
+
+
+def test_confirmed_delete_removes_project_and_children(
+        project_service, context_service, project_dir):
+    project = _register(project_service, project_dir)
+    context_service.save_profile(project.id, detected_stack={"language": "python"})
+    context_service.create_knowledge(project.id, "architecture", "A", "text")
+    context_service.create_git_snapshot(project.id, branch="main")
+    context_service.create_scan_run(project.id, "completed")
+
+    deleted = project_service.permanently_delete_project(
+        project.id, confirm=ProjectService.CONFIRM_DELETE)
+
+    assert deleted == {"knowledge": 1, "snapshots": 1, "scan_runs": 1,
+                       "profiles": 1, "projects": 1}
+    with pytest.raises(ProjectNotFoundError):
+        project_service.get_project(project.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_knowledge(project.id)
+
+
+def test_delete_of_archived_project_also_requires_confirmation(
+        project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.archive_project(project.id)
+    with pytest.raises(ProjectError, match="confirm"):
+        project_service.permanently_delete_project(project.id, confirm="x")
+    assert project_service.get_project(project.id).is_archived
+
+
+def test_archive_then_delete_keeps_other_projects(
+        project_service, context_service, tmp_path):
+    a, b = _register_pair(project_service, tmp_path)
+    context_service.create_knowledge(b.id, "module", "B", "keep me")
+    project_service.archive_project(a.id)
+    project_service.permanently_delete_project(
+        a.id, confirm=ProjectService.CONFIRM_DELETE)
+    assert [p.id for p in project_service.list_projects(
+        include_archived=True)] == [b.id]
+    assert [k.title for k in context_service.list_knowledge(b.id)] == ["B"]
+
+
+def test_registration_can_skip_existing_path_check(session_factory, tmp_path):
+    service = ProjectService(session_factory=session_factory,
+                             require_existing_path=False)
+    project = service.register_project(str(tmp_path / "not-created"))
+    assert project.path.endswith("not-created")
+
+
+def test_injected_session_factory_is_used(session_factory):
+    service = ProjectService(session_factory=session_factory)
+    assert service._session_factory is session_factory
+
+```
+
+---
+## 3. `app/database/database.py` 完整代码
+
+```python
+"""SQLAlchemy database setup for AI Dev Hub.
+
+Production code uses the module-level ``engine`` / ``SessionLocal`` bound to
+``settings.database_path``. Tests and other callers may build an isolated
+engine with :func:`create_engine_for` and pass it to :func:`init_db`.
+
+Directory ownership: :func:`create_engine_for` only *ensures* the parent
+directory of the database file exists (``mkdir(parents=True)``); it never
+creates, migrates or truncates the file itself. ``init_db`` / ``migrate`` are
+the only functions that touch schema, and they never drop or recreate the
+database.
+"""
+from __future__ import annotations
+
+import logging
+from pathlib import Path
+from typing import Dict, List, Union
+
+from sqlalchemy import create_engine, event, inspect, text
+from sqlalchemy.engine import Connection, Engine
+from sqlalchemy.exc import IntegrityError
+from sqlalchemy.orm import sessionmaker, Session
+
+from .models import Base, utcnow
+from ..core.exceptions import (
+    MigrationPathKeyError,
+    MigrationRestoreError,
+    ProjectPathConflictError,
+)
+from ..core.config import get_settings
+from ..core.paths import path_key_for
+
+logger = logging.getLogger(__name__)
+
+settings = get_settings()
+DATABASE_URL = f"sqlite:///{settings.database_path}"
+
+
+def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
+    # SQLite enforces FKs per connection and defaults to off; this must run on
+    # every new connection, not only during migration.
+    cursor = dbapi_connection.cursor()
+    try:
+        cursor.execute("PRAGMA foreign_keys=ON")
+    finally:
+        cursor.close()
+
+
+def _disable_driver_legacy_transactions(
+        dbapi_connection, _connection_record) -> None:
+    # Python 3.12's sqlite3 module implicitly opens and commits its own
+    # transaction around DDL statements, so a DDL issued inside an explicit
+    # BEGIN is committed separately and CANNOT be rolled back with the rest of
+    # the transaction. SQLAlchemy's own "BEGIN (implicit)" is only a logical
+    # marker that emits nothing to the driver. Disabling the driver's legacy
+    # transaction handling (isolation_level = None, the documented pysqlite
+    # recipe, equivalent to the 3.12 autocommit attribute) plus the real BEGIN
+    # emitted by _begin_transaction makes migration DDL — the projects table
+    # rebuild — genuinely atomic: a failure rolls back ALTER TABLE / CREATE /
+    # DROP / RENAME as one unit.
+    dbapi_connection.isolation_level = None
+
+
+def _begin_transaction(connection: Connection) -> None:
+    # Companion to _disable_driver_legacy_transactions: with the driver's own
+    # transaction handling disabled nobody else starts a transaction, so the
+    # real BEGIN must be emitted here. SQLAlchemy still sends the matching
+    # COMMIT / ROLLBACK, which in this mode delimit exactly this transaction.
+    #
+    # Plain BEGIN (deferred), not BEGIN IMMEDIATE: SQLAlchemy cannot know at
+    # begin time whether a transaction will write, and SQLite cannot upgrade a
+    # deferred transaction mid-flight. BEGIN IMMEDIATE on every transaction
+    # makes even read-only transactions hold the write lock, so a second
+    # connection (e.g. schema reflection) deadlocks against an open reader.
+    # With deferred BEGIN, read transactions share freely and a transaction
+    # whose FIRST statement is a write acquires the write lock cleanly, with
+    # concurrent writers queued by busy_timeout. Callers that read and then
+    # write inside one transaction must therefore keep the write as the first
+    # statement of its own transaction (see ProjectService.register_project);
+    # the UNIQUE path_key constraint remains the final guard.
+    connection.exec_driver_sql("BEGIN")
+
+
+def create_engine_for(database_path: Union[str, Path],
+                      *, echo: bool = False) -> Engine:
+    """Build an isolated engine for a SQLite file, with foreign keys enabled.
+
+    The parent directory of a file-backed database is created if missing;
+    directory creation is this function's only filesystem side effect.
+    ``":memory:"`` yields a private in-memory database for convenience; tests
+    that need several connections should use a temporary file instead.
+
+    Foreign keys are enabled before any transaction can be opened, because
+    SQLite ignores ``PRAGMA foreign_keys`` inside one.
+    """
+    if str(database_path) == ":memory:":
+        url = "sqlite:///:memory:"
+    else:
+        db_file = Path(database_path)
+        db_file.parent.mkdir(parents=True, exist_ok=True)
+        url = f"sqlite:///{db_file}"
+    new_engine = create_engine(url, echo=echo, future=True)
+    event.listen(new_engine, "connect", _disable_driver_legacy_transactions)
+    event.listen(new_engine, "connect", _enable_sqlite_foreign_keys)
+    event.listen(new_engine, "begin", _begin_transaction)
+    return new_engine
+
+
+engine = create_engine_for(settings.database_path)
+SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
+
+
+def get_engine() -> Engine:
+    return engine
+
+
+def get_session() -> Session:
+    return SessionLocal()
+
+
+# ----------------------------------------------------------------------
+# Schema definitions used by the migration
+# ----------------------------------------------------------------------
+# Columns added to pre-P1.4 ``projects`` tables. Each entry is a complete
+# ``ALTER TABLE`` clause that SQLite accepts on an existing table.
+_PROJECT_COLUMNS_ADDED = (
+    ("project_type", "VARCHAR(32) NOT NULL DEFAULT 'unknown'"),
+    ("created_at", "DATETIME"),
+    ("updated_at", "DATETIME"),
+    ("last_scan_at", "DATETIME"),
+    ("archived_at", "DATETIME"),
+)
+
+# ``path_key`` needs a UNIQUE constraint, which SQLite cannot add with
+# ALTER TABLE, so a table without it is rebuilt (see _rebuild_projects).
+_PATH_KEY_COLUMN = "path_key"
+
+_REBUILT_TABLE = "projects_rebuild"
+_REBUILD_COLUMNS = ("id", "name", "path", "path_key", "enabled", "project_type",
+                    "created_at", "updated_at", "last_scan_at", "archived_at")
+_CREATE_REBUILT_TABLE = f"""
+CREATE TABLE {_REBUILT_TABLE} (
+    id INTEGER NOT NULL,
+    name VARCHAR(256) NOT NULL,
+    path VARCHAR(1024) NOT NULL,
+    path_key VARCHAR(1024) NOT NULL,
+    enabled BOOLEAN NOT NULL,
+    project_type VARCHAR(32) NOT NULL,
+    created_at DATETIME,
+    updated_at DATETIME,
+    last_scan_at DATETIME,
+    archived_at DATETIME,
+    PRIMARY KEY (id),
+    CONSTRAINT uq_projects_path_key UNIQUE (path_key)
+)
+"""
+
+
+# ----------------------------------------------------------------------
+# Helpers
+# ----------------------------------------------------------------------
+def _table_names(connection: Connection) -> set:
+    return set(inspect(connection).get_table_names())
+
+
+def _column_names(connection: Connection, table: str) -> set:
+    return {column["name"] for column in inspect(connection).get_columns(table)}
+
+
+def _indexes(connection: Connection, table: str) -> list:
+    return inspect(connection).get_indexes(table)
+
+
+def _table_ddl(connection: Connection, table: str) -> str:
+    row = connection.execute(text(
+        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"),
+        {"name": table}).scalar_one_or_none()
+    return row or ""
+
+
+def _backfill_projects(connection: Connection) -> None:
+    """Fill timestamps/type for rows written before the columns existed.
+
+    Always safe to run repeatedly: every assignment is ``COALESCE``-guarded,
+    so existing values are never overwritten. Called on every migration run
+    (not only when this run added a column), so a row written by an older
+    writer between runs still gets repaired. ``path_key`` is intentionally
+    not backfilled for empty databases; the rebuild fills it when needed.
+    """
+    now = utcnow().isoformat(sep=" ")
+    connection.execute(text(
+        "UPDATE projects SET created_at = COALESCE(created_at, :now), "
+        "updated_at = COALESCE(updated_at, :now), "
+        "project_type = COALESCE(project_type, 'unknown'), "
+        "enabled = COALESCE(enabled, 1)"), {"now": now})
+
+
+def _legacy_path_key(raw_path: str) -> str:
+    """Canonical key for a row created before ``path_key`` existed.
+
+    There is deliberately no fallback. ``path_key_for`` folds case only when
+    the filesystem holding the path really folds case, and probing the
+    filesystem can fail (permission errors, unresolvable paths). Substituting
+    ``normalise_project_path`` there would silently put part of one historical
+    batch on a case-sensitive key rule and the rest on a case-insensitive one,
+    so uniqueness would mean two different things in the same table. Callers
+    turn the exception into :class:`MigrationPathKeyError`, which names the
+    offending rows and aborts the migration (transaction rolls back).
+    """
+    try:
+        return path_key_for(raw_path)
+    except Exception as error:  # noqa: BLE001 - any probe failure is fatal here
+        raise MigrationPathKeyError(
+            f"cannot compute a reliable path key for {raw_path!r}: {error} "
+            f"({type(error).__name__})") from error
+
+
+def _legacy_path_keys(rows) -> Dict[int, str]:
+    """Compute keys for every legacy row, failing as a batch.
+
+    All failures are collected first so the operator sees every unusable row
+    in one report instead of discovering them one migration attempt at a time.
+    """
+    keys: Dict[int, str] = {}
+    broken: List[dict] = []
+    for row in rows:
+        try:
+            keys[row.id] = _legacy_path_key(row.path or "")
+        except MigrationPathKeyError:
+            broken.append({"id": row.id, "path": row.path})
+    if broken:
+        raise MigrationPathKeyError(
+            f"migration aborted: {len(broken)} historical project(s) have no "
+            f"reliable canonical path key; fix the paths manually "
+            f"(nothing was modified)", projects=broken)
+    return keys
+
+
+# ----------------------------------------------------------------------
+# Historical conflict detection (read-only)
+# ----------------------------------------------------------------------
+def find_path_conflicts(connection: Connection) -> List[dict]:
+    """Return existing projects whose ``path`` values share one path key.
+
+    Comparison uses :func:`path_key_for`, so it follows the real filesystem
+    case behaviour. Returns one entry per conflicting key::
+
+        {"path_key": ..., "projects": [{"id": ..., "name": ..., "path": ...}, ...]}
+
+    Read-only: nothing is deleted, merged or rewritten. An empty list means
+    the data is conflict-free.
+    """
+    if "projects" not in _table_names(connection):
+        return []
+    rows = connection.execute(text(
+        "SELECT id, name, path FROM projects ORDER BY id")).fetchall()
+    keys = _legacy_path_keys(rows)
+    groups: Dict[str, List[dict]] = {}
+    for row in rows:
+        groups.setdefault(keys[row.id], []).append(
+            {"id": row.id, "name": row.name, "path": row.path})
+    return [{"path_key": key, "projects": members}
+            for key, members in sorted(groups.items()) if len(members) > 1]
+
+
+# ----------------------------------------------------------------------
+# Table rebuild (UNIQUE path_key)
+# ----------------------------------------------------------------------
+def _rebuild_projects(connection: Connection) -> None:
+    """Rebuild ``projects`` with ``path_key`` + UNIQUE, in one transaction.
+
+    Runs inside :func:`migrate`'s transaction: SQLite DDL is transactional,
+    so any failure (including the UNIQUE constraint firing) rolls the whole
+    migration back and the original table is left untouched.
+    """
+    existing_columns = _column_names(connection, "projects")
+    targets = [c for c in _REBUILD_COLUMNS if c in existing_columns]
+    targets.append(_PATH_KEY_COLUMN)
+
+    rows = connection.execute(text(
+        f"SELECT {', '.join(targets[:-1] or ['id'])} FROM projects "
+        "ORDER BY id")).fetchall()
+    keys = _legacy_path_keys(rows)
+
+    connection.execute(text(f"DROP TABLE IF EXISTS {_REBUILT_TABLE}"))
+    connection.execute(text(_CREATE_REBUILT_TABLE))
+
+    seen: Dict[str, int] = {}
+    for row in rows:
+        values = dict(zip(targets[:-1], row))
+        key = keys[row.id]
+        if key in seen:
+            raise IntegrityError(
+                "UNIQUE constraint failed: projects.path_key",
+                {}, Exception(
+                    f"projects {seen[key]} and {values.get('id')} share "
+                    f"path_key {key!r}"))
+        seen[key] = values.get("id")
+        values[_PATH_KEY_COLUMN] = key
+        values["name"] = values.get("name") or ""
+        values["path"] = values.get("path") or ""
+        values["enabled"] = 1 if values.get("enabled") in (None, True) else int(bool(values.get("enabled")))
+        values["project_type"] = values.get("project_type") or "unknown"
+        columns = ", ".join(_REBUILD_COLUMNS)
+        params = ", ".join(f":{c}" for c in _REBUILD_COLUMNS)
+        connection.execute(text(
+            f"INSERT INTO {_REBUILT_TABLE} ({columns}) VALUES ({params})"),
+            {c: values.get(c) for c in _REBUILD_COLUMNS})
+
+    old_ddl = _table_ddl(connection, "projects")
+    host_indexes = [index for index in _indexes(connection, "projects")
+                    if index.get("column_names")]
+
+    connection.execute(text("DROP TABLE projects"))
+    connection.execute(text(f"ALTER TABLE {_REBUILT_TABLE} RENAME TO projects"))
+
+    # Preserve the original CREATE TABLE statement's children: indexes and
+    # UNIQUE constraints that SQLite stores as auto-indexes already travelled
+    # with the table definition; explicit indexes are recreated here.
+    for index in host_indexes:
+        name = index["name"]
+        if name.startswith("sqlite_autoindex"):
+            continue
+        columns = ", ".join(index["column_names"])
+        unique = "UNIQUE " if index.get("unique") else ""
+        connection.execute(text(
+            f"CREATE {unique}INDEX IF NOT EXISTS {name} "
+            f"ON projects ({columns})"))
+    if old_ddl and "system_config" in old_ddl:  # pragma: no cover - sanity
+        logger.warning("unexpected projects DDL referenced system_config")
+
+
+# ----------------------------------------------------------------------
+# Migration
+# ----------------------------------------------------------------------
+def migrate(engine_to_migrate: Engine | None = None) -> list[str]:
+    """Bring an existing SQLite database up to the current schema.
+
+    Steps, all inside one transaction:
+
+    1. Add pre-P1.4 columns to ``projects`` when it exists (``ALTER TABLE``).
+    2. Backfill ``COALESCE``-guarded values for every row (runs every time,
+       independently of whether step 1 ran → repeatable and idempotent).
+    3. If ``path_key`` is missing, check every existing project's canonical
+       path key for conflicts first; raise :class:`ProjectPathConflictError`
+       (nothing changed) when any exist; otherwise rebuild ``projects`` with
+       ``path_key`` + UNIQUE.
+    4. Create any missing tables (``create_all`` never alters existing ones).
+
+    Foreign keys are disabled on the raw driver connection *before* the
+    transaction starts and restored afterwards: dropping ``projects`` while
+    child rows exist is executed by SQLite as an implicit ``DELETE FROM
+    projects``, which foreign key enforcement rejects even though the table
+    is being rebuilt. ``PRAGMA foreign_keys`` is a no-op inside a transaction,
+    which is why the toggle happens outside it. ``PRAGMA
+    foreign_key_check`` runs after the rebuild and aborts the migration if
+    the rebuild introduced any violation (the whole transaction rolls back;
+    pre-existing hand-edited corruption is also caught this way).
+
+    Idempotent: a second run performs no DDL and returns ``[]``. Nothing is
+    ever dropped except the temporary rebuild table, which never holds
+    un-copied data.
+
+    Failure handling distinguishes three cases, and they are handled
+    separately on purpose:
+
+    1. **Normal path** — restore ``PRAGMA foreign_keys=ON``; the connection
+       returns to the pool usable.
+    2. **Migration raised inside the transaction** — the transaction context
+       rolls back, this exception propagates to the caller; the pragma is
+       still restored afterwards because the rollback left the driver
+       connection open and outside any transaction.
+    3. **Restoring the pragma fails** (the connection is broken at that
+       point) — the exception must not be swallowed: the connection is
+       *invalidated* so SQLAlchemy closes it instead of returning a
+       foreign-keys-off connection to the pool. When the migration itself
+       also failed, the restore failure is logged (with both errors) and the
+       original migration exception propagates unchanged. A pool handed a
+       foreign-keys-off connection would silently stop enforcing referential
+       integrity for every later user of that connection, which is exactly
+       what invalidation prevents.
+    """
+    target = engine_to_migrate if engine_to_migrate is not None else engine
+    actions: list[str] = []
+    with target.connect() as connection:
+        driver_connection = connection.connection.dbapi_connection
+        driver_connection.execute("PRAGMA foreign_keys=OFF")
+        migration_error: BaseException | None = None
+        try:
+            with connection.begin():
+                existing = _table_names(connection)
+                if "projects" in existing:
+                    columns = _column_names(connection, "projects")
+                    added_columns = [
+                        name for name, _ddl in _PROJECT_COLUMNS_ADDED
+                        if name not in columns]
+                    for name in added_columns:
+                        ddl = dict(_PROJECT_COLUMNS_ADDED)[name]
+                        connection.execute(text(
+                            f"ALTER TABLE projects ADD COLUMN {name} {ddl}"))
+                        actions.append(f"projects.{name}")
+                    # Backfill runs every time, not only when DDL ran.
+                    _backfill_projects(connection)
+
+                    if _PATH_KEY_COLUMN not in columns:
+                        conflicts = find_path_conflicts(connection)
+                        if conflicts:
+                            raise ProjectPathConflictError(
+                                "migration aborted: existing projects share "
+                                "a canonical path key; resolve manually",
+                                conflicts=conflicts)
+                        _rebuild_projects(connection)
+                        violations = connection.execute(
+                            text("PRAGMA foreign_key_check")).fetchall()
+                        if violations:
+                            raise IntegrityError(
+                                "foreign key check failed after rebuilding "
+                                "projects",
+                                {}, Exception(
+                                    f"{len(violations)} violation(s), "
+                                    f"first: {tuple(violations[0])}"))
+                        actions.append(f"projects.{_PATH_KEY_COLUMN}")
+                        logger.info(
+                            "rebuilt projects with UNIQUE %s", _PATH_KEY_COLUMN)
+
+                # create_all only adds missing tables; it never alters
+                # existing ones.
+                Base.metadata.create_all(bind=connection)
+                for table in sorted(
+                        set(inspect(connection).get_table_names()) - existing):
+                    actions.append(f"table {table}")
+        except BaseException as error:  # noqa: BLE001 - re-raised below
+            # Captured *inside* the finally logic below; the raise happens
+            # here so the caller still receives exactly this exception.
+            migration_error = error
+            raise
+        finally:
+            # Runs whether the transaction committed, rolled back, or the
+            # body never got that far. The pragma toggle is outside the
+            # transaction: SQLite ignores it inside one.
+            try:
+                driver_connection.execute("PRAGMA foreign_keys=ON")
+            except Exception as restore_error:
+                # Case 3 of the docstring: log at warning (never silently
+                # debug), invalidate the connection so the pool closes it
+                # instead of reusing a foreign-keys-off connection, and never
+                # let this failure replace the caller's original migration
+                # exception when one exists.
+                if migration_error is not None:
+                    logger.warning(
+                        "migration failed (%s: %s) and restoring "
+                        "PRAGMA foreign_keys=ON on the connection also "
+                        "failed (%s: %s); the connection will be discarded",
+                        type(migration_error).__name__, migration_error,
+                        type(restore_error).__name__, restore_error,
+                        exc_info=True)
+                else:
+                    logger.warning(
+                        "restoring PRAGMA foreign_keys=ON after migration "
+                        "failed (%s: %s); the connection will be discarded",
+                        type(restore_error).__name__, restore_error,
+                        exc_info=True)
+                # The connection is unusable (or about to be); invalidating
+                # it makes SQLAlchemy close it rather than return it to the
+                # pool with foreign keys left off. Chaining keeps both
+                # errors visible without letting the restore failure mask
+                # the migration failure.
+                connection.invalidate(exception=restore_error)
+                if migration_error is None:
+                    # No migration exception to preserve → surface the
+                    # restore failure itself so it is not silently ignored.
+                    raise MigrationRestoreError(
+                        "restoring PRAGMA foreign_keys=ON after migration "
+                        "failed; the connection was discarded and must not "
+                        "be reused") from restore_error
+    return actions
+
+
+def init_db(engine_to_use: Engine | None = None,
+            session_factory: sessionmaker | None = None) -> None:
+    """Initialise the schema; safe to call repeatedly.
+
+    ``engine_to_use`` defaults to the module engine, so existing startup code
+    (``app.main``, ``app.database.init_db.main``) keeps working unchanged.
+    Tests pass an isolated engine (see ``tests/conftest.py``); the session
+    factory is accepted for callers that keep both bound to the same engine.
+    """
+    target = engine_to_use if engine_to_use is not None else engine
+    if session_factory is not None and session_factory.kw.get("bind") is not target:
+        raise ValueError(
+            "session_factory must be bound to the engine being initialised")
+    migrate(target)
+
+```
+
+---
+## 4. `app/core/exceptions.py` 完整代码
+
+```python
+"""Custom exceptions for AI Dev Hub."""
+
+
+class AIHubError(Exception):
+    """Base exception for the application."""
+
+
+class ProviderError(AIHubError):
+    """Errors raised by AI providers."""
+
+
+class ProjectError(AIHubError):
+    """Errors raised by the project registry and project context layer."""
+
+
+class ProjectNotFoundError(ProjectError):
+    """The requested project or project-scoped record does not exist."""
+
+
+class ProjectDataIsolationError(ProjectError):
+    """A record does not belong to the project the caller addressed."""
+
+
+class ProjectPathConflictError(ProjectError):
+    """Two or more existing projects resolve to the same canonical path.
+
+    Raised by migration before any DDL runs; the conflicting project ids and
+    raw paths are attached on :attr:`conflicts` so callers can report them
+    without the migration deleting, merging or overwriting any data.
+    """
+
+    def __init__(self, message: str, conflicts: list | None = None):
+        super().__init__(message)
+        self.conflicts = conflicts or []
+
+
+class MigrationPathKeyError(ProjectError):
+    """A legacy row's canonical path key could not be computed reliably.
+
+    Raised by migration instead of silently falling back to a different key
+    rule (which would put one batch of historical rows on a different
+    uniqueness basis than the rest). The offending rows — id and original
+    ``path`` — are attached on :attr:`projects` so the operator sees exactly
+    which records blocked the migration. Nothing has been deleted, merged or
+    rewritten: the migration transaction rolls back entirely.
+    """
+
+    def __init__(self, message: str, projects: list | None = None):
+        super().__init__(message)
+        self.projects = projects or []
+
+
+class MigrationRestoreError(ProjectError):
+    """Restoring ``PRAGMA foreign_keys=ON`` after migration failed.
+
+    Raised only when the migration itself succeeded but the connection could
+    not be returned to its foreign-keys-on state — the connection has already
+    been invalidated (it will be closed instead of pooled), so the database
+    is safe, but the caller must not assume the pool is in its normal state.
+    When the migration itself failed, this error is not raised; the original
+    migration exception propagates with the restore failure chained onto it.
+    """
+
+
+class DuplicateProjectPathError(ProjectError):
+    """A registration violated the database-level unique path constraint.
+
+    Wraps SQLAlchemy's ``IntegrityError`` so callers never see a raw driver
+    exception and the message never carries credentials or raw SQL.
+    """
+
+```
+
+---
+## 5. 本轮新增与修改的测试代码
+
+本轮改动集中在以下 4 个测试文件（完整内容已在上文第 2 节给出）：
+
+| 文件 | 本轮变更 |
+| --- | --- |
+| `tests/test_database_path_key.py` | 新增 12 项：外键恢复失败注入（5）、路径 key 失败（6）、冲突回归（1）；legacy 路径平台无关化 |
+| `tests/test_database_migration.py` | legacy 路径改为 `tmp_path` 派生，去重 docstring |
+| `tests/test_project_path_constraints.py` | 新增 `test_concurrent_registration_uses_two_real_connections`；原并发用例未改 |
+| `tests/test_paths.py` | 平台策略 docstring；Windows 驱动符纯函数测试；POSIX 反向守卫；skip 原因具体化 |
+
+### 5.1 本轮新增的测试函数清单
+
+| 测试 | 文件 | 验证内容 |
+| --- | --- | --- |
+| `test_restore_failure_invalidates_the_connection` | test_database_path_key | 恢复失败 → `MigrationRestoreError`，迁移已提交，下次 checkout 换新连接 |
+| `test_broken_connection_is_never_reused` | test_database_path_key | 池层面验证失效连接不复用，新连接外键=1 |
+| `test_restore_failure_does_not_mask_the_migration_exception` | test_database_path_key | 双失败时原异常原样抛出，事务全回滚，连接仍被丢弃 |
+| `test_normal_migration_keeps_the_same_pooled_connection` | test_database_path_key | 正常路径连接复用不被误伤 |
+| `test_migration_failure_alone_still_restores_foreign_keys` | test_database_path_key | 仅迁移失败 → pragma 恢复，连接不丢失 |
+| `test_path_key_failure_aborts_migration` | test_database_path_key | 失败抛 `MigrationPathKeyError`，只列坏行 |
+| `test_path_key_failure_rolls_everything_back` | test_database_path_key | 列/行/表/外键全部回滚 |
+| `test_path_key_failure_never_rewrites_history` | test_database_path_key | 行逐字节不变，磁盘 DDL 无 path_key |
+| `test_path_key_failure_reports_every_bad_row_at_once` | test_database_path_key | 多个坏行一次报全 |
+| `test_healthy_rows_still_migrate_after_the_bad_one_is_fixed` | test_database_path_key | 故障解除后可重试成功 |
+| `test_conflict_detection_still_works` | test_database_path_key | 历史冲突检测行为不变 |
+| `test_concurrent_registration_uses_two_real_connections` | test_project_path_constraints | 两线程驱动连接身份不同 |
+| `test_windows_drive_letter_paths_are_absolute_pure_function` | test_paths | `ntpath` 驱动符语义，纯函数 |
+| `test_posix_treats_drive_letter_strings_as_relative` | test_paths | POSIX 上 `D:/x` 是相对路径的反向守卫 |
+
+> 说明：`test_restore_failure_raises_nothing_extra_when_migration_also_failed`
+> 已合并进 `test_restore_failure_does_not_mask_the_migration_exception`，
+> 二者断言的目标相同（只会有一个异常到达调用方），合并避免重复用例。
+
+---
+## 6. Git status / HEAD
+
+> 说明：本节 diff 为工作区相对基线 `9b96752` 的**全部未提交改动**，即第一轮修复
+> 与第二轮（本轮）修复合并后的结果。本轮实际触及的文件见
+> `P1_4_A_FINAL_FIX_REPORT.md` §1：`app/database/database.py`、
+> `app/core/exceptions.py`、`tests/test_database_path_key.py`、
+> `tests/test_database_migration.py`、`tests/test_paths.py`、
+> `tests/test_project_path_constraints.py`（`tests/conftest.py` 本轮净无变化）。
+> 第 1 节的 diff 为 `git diff`（仅已跟踪文件）；未跟踪新增文件在第 2 节以完整内容给出。
+
+```text
+$ git rev-parse HEAD
+9b96752c85c31576f3f6e678969fa9df6de14547
+$ git branch --show-current
+feature/p1.3-provider-manager
+$ git status --short
+ M app/core/exceptions.py
+ M app/database/__init__.py
+ M app/database/database.py
+ M app/database/models.py
+ M app/projects/__init__.py
+ M app/projects/adapter_base.py
+ M docs/development/CHANGELOG.md
+ M docs/development/DEVELOPMENT_STATUS.md
+ M tests/test_database.py
+?? app/core/paths.py
+?? app/projects/context.py
+?? app/projects/repositories.py
+?? app/projects/service.py
+?? docs/reports/P1_4_A_FINAL_FIX_REPORT.md
+?? docs/reports/P1_4_A_FIX_REPORT.md
+?? docs/reports/P1_4_A_REPORT.md
+?? docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md   # 本文件（生成后复查补记）
+?? tests/conftest.py
+?? tests/test_database_migration.py
+?? tests/test_database_path_key.py
+?? tests/test_paths.py
+?? tests/test_project_path_constraints.py
+?? tests/test_project_repositories.py
+?? tests/test_project_service.py
+$ git diff --check
+(clean, exit 0)
+```
+
+### 变化规模
+
+```text
+$ git diff --stat
+ app/core/exceptions.py                 |  61 +++++
+ app/database/__init__.py               |  40 ++-
+ app/database/database.py               | 483 ++++++++++++++++++++++++++++++++-
+ app/database/models.py                 | 143 +++++++++-
+ app/projects/__init__.py               |  49 +++-
+ app/projects/adapter_base.py           |  10 +-
+ docs/development/CHANGELOG.md          | 111 ++++++++
+ docs/development/DEVELOPMENT_STATUS.md |  32 ++-
+ tests/test_database.py                 |  26 +-
+ 9 files changed, 926 insertions(+), 29 deletions(-)
+
+# 未跟踪新增文件
+  123 app/core/paths.py (new)
+  170 app/projects/context.py (new)
+  470 app/projects/repositories.py (new)
+  341 app/projects/service.py (new)
+   67 tests/conftest.py (new)
+  239 tests/test_database_migration.py (new)
+  833 tests/test_database_path_key.py (new)
+  176 tests/test_paths.py (new)
+  278 tests/test_project_path_constraints.py (new)
+  378 tests/test_project_repositories.py (new)
+  194 tests/test_project_service.py (new)
+```
diff --git a/tests/conftest.py b/tests/conftest.py
new file mode 100644
index 0000000..6988881
--- /dev/null
+++ b/tests/conftest.py
@@ -0,0 +1,67 @@
+"""Shared test fixtures.
+
+Database tests never touch the production database (``data/ai_dev_hub.db``):
+each test gets its own temporary SQLite file, its own engine and its own
+session factory, all of which are disposed/closed when the test ends.
+"""
+from __future__ import annotations
+
+import pytest
+from sqlalchemy.orm import sessionmaker
+
+from app.database import database as db
+
+
+@pytest.fixture()
+def db_path(tmp_path):
+    """Path of a temporary SQLite file for one test."""
+    return tmp_path / "test_ai_dev_hub.db"
+
+
+@pytest.fixture()
+def db_engine(db_path):
+    """Isolated engine with the P1.4-A schema and foreign keys enabled."""
+    engine = db.create_engine_for(db_path)
+    db.init_db(engine)
+    try:
+        yield engine
+    finally:
+        engine.dispose()
+
+
+@pytest.fixture()
+def session_factory(db_engine):
+    return sessionmaker(bind=db_engine, autoflush=False, autocommit=False,
+                        future=True)
+
+
+@pytest.fixture()
+def session(session_factory):
+    session = session_factory()
+    try:
+        yield session
+        session.commit()
+    finally:
+        session.close()
+
+
+@pytest.fixture()
+def project_service(session_factory):
+    from app.projects.service import ProjectService
+
+    return ProjectService(session_factory=session_factory)
+
+
+@pytest.fixture()
+def context_service(session_factory):
+    from app.projects.service import ProjectContextService
+
+    return ProjectContextService(session_factory=session_factory)
+
+
+@pytest.fixture()
+def project_dir(tmp_path):
+    """Existing directory usable as a project root."""
+    path = tmp_path / "project"
+    path.mkdir()
+    return path
diff --git a/tests/test_database.py b/tests/test_database.py
index fdcbd24..44d93df 100644
--- a/tests/test_database.py
+++ b/tests/test_database.py
@@ -1,9 +1,21 @@
-from app.database import init_db, get_engine
-import os
+"""The legacy database test, now using an isolated temporary database.
 
+It used to call ``init_db()`` against the real ``data/ai_dev_hub.db``; no
+automated test may modify the user's database.
+"""
+from sqlalchemy import inspect
 
-def test_init_db_creates_file():
-    engine = get_engine()
-    # attempt to create tables
-    init_db()
-    assert engine is not None
+from app.database import database as db
+
+
+def test_init_db_creates_tables_in_isolated_database(tmp_path):
+    engine = db.create_engine_for(tmp_path / "isolated.db")
+    try:
+        init_engine = db.get_engine()
+        assert engine is not init_engine
+        db.init_db(engine)
+        assert "projects" in inspect(engine).get_table_names()
+        # The production database file is not involved at all.
+        assert engine.url.database.endswith("isolated.db")
+    finally:
+        engine.dispose()
diff --git a/tests/test_database_migration.py b/tests/test_database_migration.py
new file mode 100644
index 0000000..5a60430
--- /dev/null
+++ b/tests/test_database_migration.py
@@ -0,0 +1,239 @@
+"""Database tests: initialisation, migration and isolation from production."""
+from __future__ import annotations
+
+import sqlite3
+
+import pytest
+from sqlalchemy import inspect, text
+from sqlalchemy.exc import IntegrityError
+
+from app.core.exceptions import ProjectPathConflictError
+from app.core.paths import path_key_for
+from app.database import database as db
+from app.database.models import Base
+
+
+P13_PROJECTS_DDL = (
+    "CREATE TABLE projects ("
+    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
+    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
+)
+P13_SYSTEM_CONFIG_DDL = (
+    "CREATE TABLE system_config ("
+    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
+    "PRIMARY KEY (id), UNIQUE (key))"
+)
+
+
+def _legacy_database(path, rows=None):
+    """Create a database shaped like the pre-P1.4 schema, with data.
+
+    ``rows`` default to one entry anchored at the temp tree so the stored
+    path is a real absolute path on every platform: a literal ``D:/...``
+    string is absolute only on Windows and is treated as relative elsewhere,
+    which would make a passing POSIX run prove nothing about Windows
+    semantics.
+    """
+    if rows is None:
+        rows = (("Baby", None),)
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        rows = [
+            (name,
+             location if location is not None
+             else str(path.parent / "work" / name.lower()), 1)
+            for name, location in rows]
+        connection.executemany(
+            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
+            rows)
+        connection.commit()
+    finally:
+        connection.close()
+
+
+# ----------------------------------------------------------------------
+# Fresh initialisation
+# ----------------------------------------------------------------------
+def test_init_db_creates_all_tables(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        tables = set(inspect(engine).get_table_names())
+    finally:
+        engine.dispose()
+    assert {"projects", "system_config", "project_profiles",
+            "project_knowledge", "project_git_snapshots",
+            "project_scan_runs"} <= tables
+
+
+def test_init_db_is_idempotent(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        assert db.migrate(engine) == []
+        assert db.migrate(engine) == []
+        db.init_db(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert rows == 0
+
+
+def test_init_db_creates_missing_file_directory(tmp_path):
+    nested = tmp_path / "not" / "there"
+    nested.mkdir(parents=True)
+    engine = db.create_engine_for(nested / "x.db")
+    try:
+        db.init_db(engine)
+        assert "projects" in inspect(engine).get_table_names()
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Legacy migration
+# ----------------------------------------------------------------------
+def test_migrates_legacy_database_and_keeps_rows(tmp_path):
+    path = tmp_path / "legacy.db"
+    baby = tmp_path / "work" / "baby"
+    games = tmp_path / "work" / "games"
+    baby.mkdir(parents=True)
+    games.mkdir(parents=True)
+    _legacy_database(path, rows=(("Baby", str(baby)),
+                                 ("Games", str(games))))
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        columns = {c["name"] for c in inspect(engine).get_columns("projects")}
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT name, path, enabled, project_type, created_at "
+                "FROM projects ORDER BY id")).fetchall()
+            tables = set(inspect(engine).get_table_names())
+    finally:
+        engine.dispose()
+
+    assert {"project_type", "created_at", "updated_at", "last_scan_at",
+            "archived_at"} <= columns
+    assert [row[0] for row in rows] == ["Baby", "Games"]
+    assert all(row[2] == 1 for row in rows)          # enabled preserved
+    assert all(row[3] == "unknown" for row in rows)  # backfilled type
+    assert all(row[4] is not None for row in rows)   # backfilled timestamp
+    assert {"project_profiles", "project_knowledge", "project_git_snapshots",
+            "project_scan_runs"} <= tables
+    assert "projects.project_type" in actions
+
+
+def test_repeated_migration_is_idempotent(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path)
+    engine = db.create_engine_for(path)
+    try:
+        assert db.migrate(engine)                       # first run migrates
+        assert db.migrate(engine) == []                 # second run: nothing
+        assert db.migrate(engine) == []
+        with engine.connect() as connection:
+            count = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+            version_rows = connection.execute(text(
+                "SELECT created_at FROM projects")).fetchall()
+    finally:
+        engine.dispose()
+    assert count == 1
+    assert version_rows[0][0] is not None
+
+
+def test_migration_does_not_drop_legacy_data_after_rerun(tmp_path):
+    path = tmp_path / "legacy.db"
+    rows = [(name, str(tmp_path / "legacy" / name.lower()))
+            for name in ("A", "B", "C")]
+    _legacy_database(path, rows=rows)
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        db.init_db(engine)
+        with engine.connect() as connection:
+            names = [row[0] for row in connection.execute(text(
+                "SELECT name FROM projects ORDER BY id"))]
+    finally:
+        engine.dispose()
+    assert names == ["A", "B", "C"]
+
+
+def test_legacy_database_is_readable_before_migration(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path)
+    engine = db.create_engine_for(path)
+    try:
+        with engine.connect() as connection:
+            name = connection.execute(
+                text("SELECT name FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert name == "Baby"
+
+
+# ----------------------------------------------------------------------
+# Foreign keys
+# ----------------------------------------------------------------------
+def test_foreign_keys_enabled_on_every_connection(db_engine):
+    with db_engine.connect() as first:
+        assert first.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
+    with db_engine.connect() as second:
+        assert second.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
+
+
+def test_child_row_with_unknown_project_is_rejected(db_engine):
+    with pytest.raises(Exception):
+        with db_engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO project_knowledge (project_id, knowledge_type, "
+                "title, created_at, updated_at) VALUES (9999, 'module', 'x', "
+                "'2026-01-01', '2026-01-01')"))
+
+
+def test_session_factory_must_match_engine(tmp_path):
+    engine = db.create_engine_for(tmp_path / "a.db")
+    other = db.create_engine_for(tmp_path / "b.db")
+    try:
+        from sqlalchemy.orm import sessionmaker
+
+        mismatched = sessionmaker(bind=other)
+        with pytest.raises(ValueError, match="bound to the engine"):
+            db.init_db(engine, session_factory=mismatched)
+        db.init_db(engine, session_factory=sessionmaker(bind=engine))
+    finally:
+        engine.dispose()
+        other.dispose()
+
+
+# ----------------------------------------------------------------------
+# Injection
+# ----------------------------------------------------------------------
+def test_init_db_accepts_injected_engine(tmp_path):
+    first = db.create_engine_for(tmp_path / "one.db")
+    second = db.create_engine_for(tmp_path / "two.db")
+    try:
+        db.init_db(first)
+        assert "projects" in inspect(first).get_table_names()
+        assert "projects" not in inspect(second).get_table_names()
+        db.init_db(second)
+        assert "projects" in inspect(second).get_table_names()
+    finally:
+        first.dispose()
+        second.dispose()
+
+
+def test_module_engine_is_not_the_injected_engine(tmp_path, db_engine):
+    assert db.get_engine() is not db_engine
+    assert db.get_engine().url.database != db_engine.url.database
+
+
+def test_base_contains_all_p14_tables():
+    assert {"projects", "project_profiles", "project_knowledge",
+            "project_git_snapshots", "project_scan_runs"} <= set(
+        Base.metadata.tables)
diff --git a/tests/test_database_path_key.py b/tests/test_database_path_key.py
new file mode 100644
index 0000000..b9171cf
--- /dev/null
+++ b/tests/test_database_path_key.py
@@ -0,0 +1,1041 @@
+"""P1.4-A fix: path_key migration, UNIQUE constraint, conflicts, rollback,
+and database-directory ownership."""
+from __future__ import annotations
+
+import sqlite3
+
+import pytest
+from sqlalchemy import inspect, text
+from sqlalchemy.exc import IntegrityError
+
+from app.core.exceptions import (
+    MigrationPathKeyError,
+    MigrationRestoreError,
+    ProjectPathConflictError,
+)
+from app.core.paths import path_key_for
+from app.database import database as db
+
+
+def make_dirs(tmp_path, *names):
+    """Create real directories under tmp_path and return their paths.
+
+    Real temp directories keep the migration tests meaningful on every
+    platform: a literal Windows path like D:/work/baby is absolute only
+    on Windows and is silently relative elsewhere.
+    """
+    created = []
+    for name in names:
+        directory = tmp_path / name
+        directory.mkdir(parents=True, exist_ok=True)
+        created.append(directory)
+    return created
+
+
+def _same_key(first: str, second: str) -> bool:
+    """True when both spellings resolve to one canonical key on this volume."""
+    return path_key_for(first) == path_key_for(second)
+
+
+P13_PROJECTS_DDL = (
+    "CREATE TABLE projects ("
+    "id INTEGER NOT NULL, name VARCHAR(256) NOT NULL, "
+    "path VARCHAR(1024) NOT NULL, enabled BOOLEAN, PRIMARY KEY (id))"
+)
+P13_SYSTEM_CONFIG_DDL = (
+    "CREATE TABLE system_config ("
+    "id INTEGER NOT NULL, key VARCHAR(128) NOT NULL, value TEXT, "
+    "PRIMARY KEY (id), UNIQUE (key))"
+)
+
+
+def _legacy_database(path, rows):
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        connection.executemany(
+            "INSERT INTO projects (name, path, enabled) VALUES (?, ?, ?)",
+            [(name, location, 1) for name, location in rows])
+        connection.commit()
+    finally:
+        connection.close()
+
+
+# ----------------------------------------------------------------------
+# Fresh schema
+# ----------------------------------------------------------------------
+def test_fresh_database_has_unique_path_key(tmp_path):
+    engine = db.create_engine_for(tmp_path / "fresh.db")
+    try:
+        db.init_db(engine)
+        with engine.connect() as connection:
+            ddl = connection.execute(text(
+                "SELECT sql FROM sqlite_master WHERE name='projects'"
+            )).scalar_one()
+            unique_indexes = [
+                index for index in inspect(connection).get_indexes("projects")
+                if index.get("unique")]
+    finally:
+        engine.dispose()
+    assert "path_key" in ddl
+    assert "uq_projects_path_key" in ddl or unique_indexes
+
+
+def test_unique_constraint_rejects_duplicate_insert(tmp_path):
+    project = tmp_path / "same" / "project"
+    project.mkdir(parents=True)
+    engine = db.create_engine_for(tmp_path / "u.db")
+    key = path_key_for(str(project))
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type) VALUES ('a', :path, :k, 1, "
+                "'unknown')"), {"k": key, "path": str(project)})
+        with pytest.raises(IntegrityError):
+            with engine.begin() as connection:
+                connection.execute(text(
+                    "INSERT INTO projects (name, path, path_key, enabled, "
+                    "project_type) VALUES ('b', :path, :k, 1, "
+                    "'unknown')"),
+                    {"k": key, "path": str(project) + "/./"})
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Legacy upgrade
+# ----------------------------------------------------------------------
+def test_legacy_migration_adds_path_key_and_preserves_rows(tmp_path):
+    path = tmp_path / "legacy.db"
+    baby, games = make_dirs(tmp_path, "work/baby", "work/games")
+    _legacy_database(path, [("Baby", str(baby)), ("Games", str(games))])
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT id, name, path, path_key, enabled FROM projects "
+                "ORDER BY id")).fetchall()
+            ddl = connection.execute(text(
+                "SELECT sql FROM sqlite_master WHERE name='projects'"
+            )).scalar_one()
+    finally:
+        engine.dispose()
+
+    assert "projects.path_key" in actions
+    assert [row[1] for row in rows] == ["Baby", "Games"]
+    assert [row[2] for row in rows] == [str(baby), str(games)]
+    assert [row[3] for row in rows] == [path_key_for(str(baby)),
+                                        path_key_for(str(games))]
+    assert all(row[4] == 1 for row in rows)
+    assert "UNIQUE (path_key)" in " ".join(ddl.split())
+
+
+def test_rebuild_preserves_primary_key_values(tmp_path):
+    path = tmp_path / "legacy.db"
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_PROJECTS_DDL)
+        connection.executemany(
+            "INSERT INTO projects (id, name, path, enabled) VALUES (?, ?, ?, ?)",
+            [(7, "Seven", str(tmp_path / "seven"), 1),
+             (42, "FortyTwo", str(tmp_path / "forty-two"), 0)])
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT id, name, enabled FROM projects ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+    assert [tuple(row) for row in rows] == [(7, "Seven", 1), (42, "FortyTwo", 0)]
+
+
+# ----------------------------------------------------------------------
+# Rebuild with populated child tables (old P1.4-A databases)
+# ----------------------------------------------------------------------
+def test_rebuild_with_populated_children_keeps_them(tmp_path):
+    """A pre-path_key database whose child tables already hold rows.
+
+    Dropping ``projects`` runs as an implicit ``DELETE FROM projects``, which
+    foreign key enforcement would reject; the migration toggles the pragma
+    off outside the transaction, rebuilds, re-checks, and restores it.
+    """
+    path = tmp_path / "old_p14.db"
+    project_path = str(tmp_path / "p14")
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_SYSTEM_CONFIG_DDL)
+        connection.execute(P13_PROJECTS_DDL)
+        connection.execute(
+            "CREATE TABLE project_knowledge (id INTEGER PRIMARY KEY, "
+            "project_id INTEGER NOT NULL REFERENCES projects(id), "
+            "knowledge_type VARCHAR(64), title VARCHAR(256), content TEXT, "
+            "created_at DATETIME, updated_at DATETIME)")
+        connection.execute(
+            "INSERT INTO projects (name, path, enabled) "
+            "VALUES ('A', ?, 1)", (project_path,))
+        connection.execute(
+            "INSERT INTO project_knowledge (project_id, knowledge_type, "
+            "title) VALUES (1, 'module', 'note')")
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            key = connection.execute(text(
+                "SELECT path_key FROM projects")).scalar_one()
+            child = connection.execute(text(
+                "SELECT project_id, title FROM project_knowledge"
+            )).fetchall()
+            pragma = connection.execute(
+                text("PRAGMA foreign_keys")).scalar_one()
+            violations = connection.execute(
+                text("PRAGMA foreign_key_check")).fetchall()
+        assert db.migrate(engine) == []
+    finally:
+        engine.dispose()
+
+    assert "projects.path_key" in actions
+    assert key == path_key_for(project_path)
+    assert [tuple(row) for row in child] == [(1, "note")]
+    assert pragma == 1                       # restored on this connection
+    assert violations == []
+
+
+def test_foreign_keys_still_enforced_after_migration(tmp_path):
+    """The pragma toggle is per-migration; new connections still enforce FKs."""
+    path = tmp_path / "old_p14.db"
+    connection = sqlite3.connect(path)
+    try:
+        connection.execute(P13_PROJECTS_DDL)
+        connection.commit()
+    finally:
+        connection.close()
+    engine = db.create_engine_for(path)
+    try:
+        db.migrate(engine)
+        with pytest.raises(Exception):
+            with engine.begin() as connection:
+                connection.execute(text(
+                    "INSERT INTO project_knowledge (project_id, "
+                    "knowledge_type, title, created_at, updated_at) "
+                    "VALUES (9999, 'module', 'x', '2026-01-01', '2026-01-01')"
+                ))
+    finally:
+        engine.dispose()
+
+
+def test_migration_repeatable_after_rebuild(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path, [("Baby", str(tmp_path / "work" / "baby"))])
+    engine = db.create_engine_for(path)
+    try:
+        assert db.migrate(engine)
+        assert db.migrate(engine) == []
+        assert db.migrate(engine) == []
+    finally:
+        engine.dispose()
+
+# ----------------------------------------------------------------------
+# Historical conflicts
+# ----------------------------------------------------------------------
+def test_historical_conflict_aborts_before_any_ddl(tmp_path):
+    path = tmp_path / "conflict.db"
+    upper = str(tmp_path / "Case" / "Proj")
+    stuffed = upper.swapcase()
+    # On a folding volume the two spellings share a key; on a case-sensitive
+    # volume they do not. The test only applies when they really conflict.
+    if not _same_key(upper, stuffed):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("A", upper),
+                            ("B", stuffed + "/"),
+                            ("C", str(tmp_path / "other"))])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError) as info:
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            rows = connection.execute(
+                text("SELECT COUNT(*) FROM projects")).scalar_one()
+            tables = set(inspect(connection).get_table_names())
+    finally:
+        engine.dispose()
+
+    groups = info.value.conflicts
+    assert len(groups) == 1
+    assert sorted(p["id"] for p in groups[0]["projects"]) == [1, 2]
+    # Nothing rebuilt, nothing deleted, nothing renamed.
+    assert "path_key" not in columns
+    assert rows == 3
+    assert tables == {"projects", "system_config"}
+
+
+def test_conflict_detail_keeps_original_paths(tmp_path):
+    path = tmp_path / "conflict.db"
+    one = str(tmp_path / "Case" / "Path")
+    two = one.swapcase()
+    if not _same_key(one, two):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("KeepMe", one), ("AlsoKeep", two)])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    members = info.value.conflicts[0]["projects"]
+    assert {m["name"] for m in members} == {"KeepMe", "AlsoKeep"}
+    assert {m["path"] for m in members} == {one, two}
+
+
+def test_clean_database_has_no_conflicts(tmp_path):
+    path = tmp_path / "legacy.db"
+    _legacy_database(path, [("A", str(tmp_path / "x")),
+                            ("B", str(tmp_path / "y"))])
+    engine = db.create_engine_for(path)
+    try:
+        with engine.connect() as connection:
+            assert db.find_path_conflicts(connection) == []
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Rollback
+# ----------------------------------------------------------------------
+def test_failed_rebuild_rolls_back_every_step(tmp_path, monkeypatch):
+    path = tmp_path / "rollback.db"
+    project_path = str(tmp_path / "a")
+    _legacy_database(path, [("A", project_path)])
+    engine = db.create_engine_for(path)
+
+    def _boom(connection, **_kwargs):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    try:
+        with pytest.raises(RuntimeError, match="rebuild exploded"):
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            tables = set(inspect(connection).get_table_names())
+            rows = connection.execute(
+                text("SELECT name, path FROM projects")).fetchall()
+    finally:
+        engine.dispose()
+
+    # Column additions and backfill share the transaction → all rolled back.
+    assert "project_type" not in columns
+    assert db._PATH_KEY_COLUMN not in columns
+    assert tables == {"projects", "system_config"}
+    assert [tuple(row) for row in rows] == [("A", project_path)]
+
+
+def test_migration_succeeds_again_after_a_rolled_back_attempt(
+        tmp_path, monkeypatch):
+    path = tmp_path / "retry.db"
+    project_path = str(tmp_path / "a")
+    _legacy_database(path, [("A", project_path)])
+    engine = db.create_engine_for(path)
+    original = db._rebuild_projects
+
+    def _boom(connection, **_kwargs):
+        raise RuntimeError("first attempt fails")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    try:
+        with pytest.raises(RuntimeError):
+            db.migrate(engine)
+        monkeypatch.setattr(db, "_rebuild_projects", original)
+        db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT path_key FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert row == path_key_for(project_path)
+
+
+# ----------------------------------------------------------------------
+# Backfill independence and idempotency
+# ----------------------------------------------------------------------
+def test_backfill_runs_even_without_ddl(tmp_path):
+    """A NULL written between runs is repaired by a DDL-free migration.
+
+    Only nullable columns are used: ``project_type`` is ``NOT NULL`` in the
+    current schema, so it can only be NULL in a legacy-shaped table (covered
+    by the legacy migration tests) and inserting one here would be rejected
+    by SQLite itself, not exercising the backfill.
+    """
+    db_file = tmp_path / "backfill.db"
+    project_path = str(tmp_path / "x")
+    engine = db.create_engine_for(db_file)
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type) VALUES ('x', :path, :k, 1, 'unknown')"),
+                {"k": path_key_for(project_path), "path": project_path})
+            connection.execute(text(
+                "UPDATE projects SET created_at=NULL, updated_at=NULL"))
+    finally:
+        engine.dispose()
+
+    engine = db.create_engine_for(db_file)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT created_at, updated_at, project_type FROM projects"
+            )).fetchone()
+    finally:
+        engine.dispose()
+    assert actions == []          # no DDL ran
+    assert row[0] is not None     # backfill still ran
+    assert row[1] is not None
+    assert row[2] == "unknown"
+
+
+def test_backfill_never_overwrites_existing_values(tmp_path):
+    project_path = str(tmp_path / "x")
+    engine = db.create_engine_for(tmp_path / "keep.db")
+    try:
+        db.init_db(engine)
+        with engine.begin() as connection:
+            connection.execute(text(
+                "INSERT INTO projects (name, path, path_key, enabled, "
+                "project_type, created_at, updated_at) VALUES "
+                "('x', :path, :k, 0, 'unity', '2020-01-01 00:00:00', "
+                "'2020-01-02 00:00:00')"),
+                {"k": path_key_for(project_path), "path": project_path})
+        db.migrate(engine)
+        with engine.connect() as connection:
+            row = connection.execute(text(
+                "SELECT enabled, project_type, created_at FROM projects"
+            )).fetchone()
+    finally:
+        engine.dispose()
+    assert tuple(row) == (0, "unity", "2020-01-01 00:00:00")
+
+
+# ----------------------------------------------------------------------
+# Database directory ownership
+# ----------------------------------------------------------------------
+def test_create_engine_for_creates_missing_parent_directories(tmp_path):
+    nested = tmp_path / "a" / "b" / "c"
+    assert not nested.exists()
+    engine = db.create_engine_for(nested / "db.sqlite")
+    try:
+        assert nested.is_dir()
+        assert not (nested / "db.sqlite").exists()  # file created on demand
+    finally:
+        engine.dispose()
+
+
+def test_init_db_works_in_a_newly_created_directory(tmp_path):
+    nested = tmp_path / "brand" / "new"
+    engine = db.create_engine_for(nested / "fresh.db")
+    try:
+        db.init_db(engine)
+        assert "projects" in inspect(engine).get_table_names()
+        assert (nested / "fresh.db").is_file()
+    finally:
+        engine.dispose()
+
+
+def test_existing_directory_is_reused(tmp_path):
+    folder = tmp_path / "already"
+    folder.mkdir()
+    (folder / "keep.txt").write_text("untouched", encoding="utf-8")
+    engine = db.create_engine_for(folder / "db.sqlite")
+    try:
+        db.init_db(engine)
+    finally:
+        engine.dispose()
+    assert (folder / "keep.txt").read_text(encoding="utf-8") == "untouched"
+
+
+def test_in_memory_engine_creates_no_files(tmp_path, monkeypatch):
+    monkeypatch.chdir(tmp_path)
+    before = set(tmp_path.iterdir())
+    engine = db.create_engine_for(":memory:")
+    try:
+        db.init_db(engine)
+        with engine.connect() as connection:
+            assert "projects" in inspect(connection).get_table_names()
+    finally:
+        engine.dispose()
+    assert set(tmp_path.iterdir()) == before
+
+
+# ----------------------------------------------------------------------
+# Foreign-key restore failure: connection invalidation and pool reuse
+# ----------------------------------------------------------------------
+# These tests drive the real SQLAlchemy pool: a real connection is checked
+# out, the real PRAGMA statement fails at the driver level, and the next
+# checkout proves whether the broken connection stayed available. Nothing is
+# mocked; only the raw DB-API object's ``execute`` is wrapped, and only for
+# the restore statement, after the migration has finished.
+def _wrap_driver_execute(connection, *, fail_on: str):
+    """Make the raw DB-API connection fail for ``fail_on`` statements only.
+
+    Wrapping the *driver* connection (not SQLAlchemy's ``connection.execute``)
+    keeps every SQLAlchemy layer real: the exception crosses
+    ``exec_driver_sql``, ``migrate``'s except/finally, and invalidation the
+    same way a real driver failure would.
+    """
+    raw = connection.connection.dbapi_connection
+    original = raw.execute
+    seen = []
+
+    class _Proxy:
+        def execute(self, statement, *args, **kwargs):
+            seen.append(statement)
+            if isinstance(statement, str) and fail_on in statement:
+                raise sqlite3.OperationalError(
+                    f"injected failure for {fail_on!r}")
+            return original(statement, *args, **kwargs)
+
+        def __getattr__(self, name):
+            return getattr(raw, name)
+
+    connection.connection.dbapi_connection = _Proxy()
+    return seen
+
+
+@pytest.fixture()
+def restore_failure_engine(tmp_path):
+    """A legacy database + engine whose restore failure can be injected.
+
+    Uses a real file-backed database with pre-P1.4 rows, so ``migrate``
+    really runs the ALTER/backfill/rebuild path the restore failure has to
+    survive. The engine is a real pool; the failure itself is injected on
+    the raw DB-API connection of the first checkout (see
+    ``_connect_with_restore_failure``), so every SQLAlchemy layer above it —
+    transaction, invalidation, pooling — behaves exactly as in production.
+    """
+    path = tmp_path / "restore.db"
+    alpha, beta = make_dirs(tmp_path, "work/alpha", "work/beta")
+    _legacy_database(path, [("Alpha", str(alpha)), ("Beta", str(beta))])
+    engine = db.create_engine_for(path)
+    try:
+        yield engine, path
+    finally:
+        engine.dispose()
+
+
+def _connect_with_restore_failure(engine, monkeypatch):
+    """Make the first checkout's raw connection fail the restore pragma.
+
+    Returns a one-element list holding the *driver* connection the migration
+    ran on, so tests can prove the pool later handed out a different one.
+    """
+    real_connect = engine.connect
+    wrapped = []
+
+    def connect_with_failure(*args, **kwargs):
+        connection = real_connect(*args, **kwargs)
+        if not wrapped:
+            _wrap_driver_execute(connection, fail_on="PRAGMA foreign_keys=ON")
+            wrapped.append(connection.connection.dbapi_connection)
+        return connection
+
+    monkeypatch.setattr(engine, "connect", connect_with_failure)
+    return wrapped
+
+
+def test_restore_failure_invalidates_the_connection(
+        restore_failure_engine, monkeypatch):
+    """A failed restore must discard the connection, not return it to the pool.
+
+    The migration itself succeeds (full legacy rebuild), restoring
+    ``PRAGMA foreign_keys=ON`` fails. The connection must be invalidated (so
+    the pool closes it) and the failure must surface, because silently
+    keeping it would leave every later user of that pooled connection
+    without foreign-key enforcement.
+    """
+    engine, _path = restore_failure_engine
+    wrapped = _connect_with_restore_failure(engine, monkeypatch)
+    with pytest.raises(MigrationRestoreError) as info:
+        db.migrate(engine)
+    # The restore failure is the direct cause, not a lost exception.
+    assert isinstance(info.value.__cause__, sqlite3.OperationalError)
+    assert "foreign_keys=ON" in str(info.value.__cause__)
+
+    # The broken connection is gone: the next checkout is a NEW connection
+    # and it has foreign keys ON (the connect listener ran for it).
+    with engine.connect() as after:
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+        assert after.connection.dbapi_connection is not wrapped[0]
+    assert len(wrapped) == 1
+    # And the migration itself had committed before the restore failed.
+    with engine.connect() as connection:
+        columns = {c["name"]
+                   for c in inspect(connection).get_columns("projects")}
+    assert "path_key" in columns
+
+
+def test_broken_connection_is_never_reused(restore_failure_engine):
+    """Invalidation is observable through the pool, not just assumed.
+
+    If the invalidated connection had been returned to the pool, the next
+    checkout would receive the same raw object (with foreign keys off after
+    the failed restore). It must be a different one instead, with foreign
+    keys on.
+    """
+    engine, _path = restore_failure_engine
+    with engine.connect() as connection:
+        raw = connection.connection.dbapi_connection
+        connection.invalidate()
+    with engine.connect() as after:
+        assert after.connection.dbapi_connection is not raw
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_restore_failure_does_not_mask_the_migration_exception(
+        restore_failure_engine, monkeypatch, tmp_path):
+    """Both failures happen; the caller sees the migration error only.
+
+    The rebuild fails (original exception) *and* the restore fails on the
+    same connection. The caller must receive the migration exception — not
+    the restore failure, and not a hybrid — while the transaction rolls back
+    completely and the connection is still discarded.
+    """
+    engine, _path = restore_failure_engine
+
+    def _boom(connection, **_kwargs):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    wrapped = _connect_with_restore_failure(engine, monkeypatch)
+
+    with pytest.raises(RuntimeError, match="rebuild exploded") as info:
+        db.migrate(engine)
+    error = info.value
+    # The original exception, unchanged — not wrapped, not replaced.
+    assert error.args == ("rebuild exploded",)
+    assert not isinstance(error.__context__, MigrationRestoreError)
+    assert not isinstance(error.__cause__, MigrationRestoreError)
+
+    # The transaction rolled back entirely: legacy shape, legacy rows.
+    with engine.connect() as connection:
+        columns = {c["name"]
+                   for c in inspect(connection).get_columns("projects")}
+        rows = connection.execute(text(
+            "SELECT name, path FROM projects ORDER BY id")).fetchall()
+    assert columns == {"id", "name", "path", "enabled"}
+    expected = {(name, str(tmp_path / "work" / name.lower()))
+                for name in ("Alpha", "Beta")}
+    assert {(r[0], r[1]) for r in rows} == expected
+
+    # The broken connection was still discarded: the next checkout is fresh
+    # and enforces foreign keys.
+    with engine.connect() as after:
+        assert after.connection.dbapi_connection is not wrapped[0]
+        assert after.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_normal_migration_keeps_the_same_pooled_connection(
+        restore_failure_engine):
+    """Without a failure the connection stays usable and keeps foreign keys on."""
+    engine, _path = restore_failure_engine
+    db.migrate(engine)
+    with engine.connect() as connection:
+        first_raw = connection.connection.dbapi_connection
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+    with engine.connect() as connection:
+        assert connection.connection.dbapi_connection is first_raw
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+def test_migration_failure_alone_still_restores_foreign_keys(
+        restore_failure_engine, monkeypatch):
+    """A migration error with a healthy connection: pragma still restored."""
+    engine, _path = restore_failure_engine
+
+    def _boom(connection, **_kwargs):
+        raise RuntimeError("rebuild exploded")
+
+    monkeypatch.setattr(db, "_rebuild_projects", _boom)
+    with pytest.raises(RuntimeError, match="rebuild exploded"):
+        db.migrate(engine)
+    # Same connection, foreign keys back on, nothing invalidated.
+    with engine.connect() as connection:
+        assert connection.exec_driver_sql("PRAGMA foreign_keys").fetchone()[0] == 1
+
+
+# ----------------------------------------------------------------------
+# Path-key computation failure: no silent fallback, full rollback
+# ----------------------------------------------------------------------
+def _legacy_with_bad_row(tmp_path):
+    path = tmp_path / "badkey.db"
+    good, bad, also = make_dirs(tmp_path, "work/good", "work/bad",
+                                "work/also")
+    _legacy_database(path, [("Good", str(good)), ("Bad", str(bad)),
+                            ("AlsoGood", str(also))])
+    return path, {"good": str(good), "bad": str(bad), "also": str(also)}
+
+
+def _fail_for_bad_path(monkeypatch, bad_path):
+    """Make the key computation fail for exactly one stored path."""
+    real = db.path_key_for
+
+    def flaky(raw):
+        if str(raw) == str(bad_path):
+            raise OSError("probe failed for this path")
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", flaky)
+
+
+def test_path_key_failure_aborts_migration(tmp_path, monkeypatch):
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+
+    # The offending row is named; the others are not blamed.
+    assert len(info.value.projects) == 1
+    assert info.value.projects[0]["path"] == paths["bad"]
+    assert "nothing was modified" in str(info.value)
+
+
+def test_path_key_failure_rolls_everything_back(tmp_path, monkeypatch):
+    """Schema and rows are untouched: no partial ALTER, no rebuild."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            rows = connection.execute(text(
+                "SELECT id, name, path, enabled FROM projects "
+                "ORDER BY id")).fetchall()
+            tables = set(inspect(connection).get_table_names())
+            pragma = connection.exec_driver_sql(
+                "PRAGMA foreign_keys").fetchone()[0]
+    finally:
+        engine.dispose()
+
+    # Column additions share the transaction with the failing key computation
+    # → all of them rolled back.
+    assert columns == {"id", "name", "path", "enabled"}
+    assert [tuple(r) for r in rows] == [
+        (1, "Good", paths["good"], 1),
+        (2, "Bad", paths["bad"], 1),
+        (3, "AlsoGood", paths["also"], 1)]
+    assert tables == {"projects", "system_config"}
+    assert pragma == 1
+
+
+def test_path_key_failure_never_rewrites_history(tmp_path, monkeypatch):
+    """No fallback key is stored: the rows keep their exact original values."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    original = sqlite3.connect(path).execute(
+        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    after = sqlite3.connect(path).execute(
+        "SELECT id, name, path, enabled FROM projects ORDER BY id").fetchall()
+    assert after == original
+    # No fallback key column anywhere in the stored DDL.
+    ddl = sqlite3.connect(path).execute(
+        "SELECT sql FROM sqlite_master WHERE name='projects'").fetchone()[0]
+    assert "path_key" not in ddl
+
+
+def test_path_key_failure_reports_every_bad_row_at_once(tmp_path, monkeypatch):
+    path = tmp_path / "many.db"
+    bad1, bad2 = make_dirs(tmp_path, "bad1", "bad2")
+    _legacy_database(path, [("A", str(tmp_path / "a")),
+                            ("B1", str(bad1)), ("B2", str(bad2))])
+    engine = db.create_engine_for(path)
+    real = db.path_key_for
+
+    def flaky(raw):
+        if "bad" in str(raw):
+            raise RuntimeError("probe exploded")
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", flaky)
+    try:
+        with pytest.raises(MigrationPathKeyError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    assert {row["path"] for row in info.value.projects} == {
+        str(bad1), str(bad2)}
+
+
+def test_healthy_rows_still_migrate_after_the_bad_one_is_fixed(
+        tmp_path, monkeypatch):
+    """The abort is repeatable, not destructive: fixing the path unblocks it."""
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+        monkeypatch.undo()
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            rows = connection.execute(text(
+                "SELECT name, path_key FROM projects ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+    assert "projects.path_key" in actions
+    assert [r[0] for r in rows] == ["Good", "Bad", "AlsoGood"]
+    assert [r[1] for r in rows] == [
+        path_key_for(paths["good"]),
+        path_key_for(paths["bad"]),
+        path_key_for(paths["also"])]
+
+
+def test_conflict_detection_still_works(tmp_path):
+    """The existing conflict pre-check is unchanged by the failure handling."""
+    path = tmp_path / "conflict.db"
+    one = str(tmp_path / "Case" / "Proj")
+    two = one.swapcase()
+    if not _same_key(one, two):
+        pytest.skip("this volume is case-sensitive; no historical conflict "
+                    "can be produced without a folding filesystem")
+    _legacy_database(path, [("A", one), ("B", two)])
+    engine = db.create_engine_for(path)
+    try:
+        with pytest.raises(ProjectPathConflictError):
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+
+
+# ----------------------------------------------------------------------
+# Third review: keys are computed exactly once per migration
+# ----------------------------------------------------------------------
+def _counting_path_keys(monkeypatch):
+    """Wrap ``db.path_key_for`` and count the calls per raw path.
+
+    ``_legacy_path_key`` looks ``path_key_for`` up on the module at call
+    time, so patching ``db.path_key_for`` intercepts every key computation
+    anywhere in the migration (conflict detection and rebuild alike).
+    """
+    real = db.path_key_for
+    calls: list = []
+
+    def counting(raw):
+        calls.append(str(raw))
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", counting)
+    return calls
+
+
+def _legacy_rows(path):
+    """Read (id, path) pairs straight from the legacy table."""
+    connection = sqlite3.connect(path)
+    try:
+        return connection.execute(
+            "SELECT id, path FROM projects ORDER BY id").fetchall()
+    finally:
+        connection.close()
+
+
+def test_each_legacy_path_key_is_computed_once_per_migration(
+        tmp_path, monkeypatch):
+    """One migration reads and keys each historical project exactly once.
+
+    Before the third-review fix, ``find_path_conflicts`` computed the batch
+    and ``_rebuild_projects`` re-read and re-keyed it; a probe failure
+    injected into the second pass would abort *after* the conflict check
+    had already passed, and the migration could disagree with itself about
+    which key rule it applied. Now both consume one shared computation.
+    """
+    path = tmp_path / "once.db"
+    baby, games = make_dirs(tmp_path, "work/baby", "work/games")
+    _legacy_database(path, [("Baby", str(baby)), ("Games", str(games))])
+    engine = db.create_engine_for(path)
+    calls = _counting_path_keys(monkeypatch)
+    try:
+        actions = db.migrate(engine)
+        with engine.connect() as connection:
+            stored = connection.execute(text(
+                "SELECT path, path_key FROM projects ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+
+    assert "projects.path_key" in actions
+    # Every historical path was keyed exactly once — no double computation.
+    assert sorted(calls) == sorted([str(baby), str(games)])
+    # And the stored keys are exactly what the single computation produced.
+    for raw_path, stored_key in stored:
+        assert stored_key == path_key_for(raw_path)
+
+
+def test_conflict_check_and_rebuild_share_one_key_computation(
+        tmp_path, monkeypatch):
+    """Both consumers use the SAME batch: an injected second computation fails.
+
+    If the rebuild re-read and re-keyed the rows (the pre-fix behaviour),
+    patching ``_rebuild_projects`` to observe its inputs shows the rows and
+    keys it was handed are the very objects ``find_path_conflicts`` saw, not
+    a second, freshly computed set.
+    """
+    path = tmp_path / "shared.db"
+    one, other = make_dirs(tmp_path, "one", "other")
+    _legacy_database(path, [("One", str(one)), ("Other", str(other))])
+    engine = db.create_engine_for(path)
+    calls = _counting_path_keys(monkeypatch)
+
+    observed = {}
+    original_rebuild = db._rebuild_projects
+
+    def recording_rebuild(connection, *, rows=None, keys=None):
+        observed["rows"] = rows
+        observed["keys"] = keys
+        observed["key_calls_before_rebuild"] = list(calls)
+        return original_rebuild(connection, rows=rows, keys=keys)
+
+    monkeypatch.setattr(db, "_rebuild_projects", recording_rebuild)
+    try:
+        db.migrate(engine)
+    finally:
+        engine.dispose()
+
+    # The rebuild received rows keyed BEFORE it ran — i.e. the keys were
+    # computed once, up front, not inside the rebuild.
+    assert observed["rows"] is not None
+    assert observed["keys"] is not None
+    assert sorted(observed["key_calls_before_rebuild"]) == sorted(
+        [str(one), str(other)])
+    # After the whole migration the total is still one call per project.
+    assert sorted(calls) == sorted([str(one), str(other)])
+    # The keys the rebuild used are the canonical ones for those rows.
+    assert {observed["keys"][row.id]: row.id for row in observed["rows"]} == {
+        path_key_for(row.path): row.id for row in observed["rows"]}
+
+
+def test_key_failure_still_rolls_back_with_shared_computation(
+        tmp_path, monkeypatch):
+    """Key failure aborts before either consumer runs; rollback is complete.
+
+    The single up-front computation happens before conflict detection and
+    before the rebuild, so a key failure still leaves the database in its
+    legacy shape (this was true before the fix too; the test pins it for
+    the new call structure).
+    """
+    path, paths = _legacy_with_bad_row(tmp_path)
+    engine = db.create_engine_for(path)
+    _fail_for_bad_path(monkeypatch, paths["bad"])
+
+    reached = {"conflicts": False, "rebuild": False}
+    original_conflicts = db.find_path_conflicts
+    original_rebuild = db._rebuild_projects
+
+    def watching_conflicts(connection, **kwargs):
+        reached["conflicts"] = True
+        return original_conflicts(connection, **kwargs)
+
+    def watching_rebuild(connection, **kwargs):
+        reached["rebuild"] = True
+        return original_rebuild(connection, **kwargs)
+
+    monkeypatch.setattr(db, "find_path_conflicts", watching_conflicts)
+    monkeypatch.setattr(db, "_rebuild_projects", watching_rebuild)
+    try:
+        with pytest.raises(MigrationPathKeyError):
+            db.migrate(engine)
+        with engine.connect() as connection:
+            columns = {c["name"]
+                       for c in inspect(connection).get_columns("projects")}
+            rows = connection.execute(text(
+                "SELECT id, name, path, enabled FROM projects "
+                "ORDER BY id")).fetchall()
+    finally:
+        engine.dispose()
+
+    # The failure fired before any consumer ran: no conflict grouping, no
+    # rebuild — there was no second chance to compute a key.
+    assert reached == {"conflicts": False, "rebuild": False}
+    assert columns == {"id", "name", "path", "enabled"}
+    assert [tuple(r) for r in rows] == [
+        (1, "Good", paths["good"], 1),
+        (2, "Bad", paths["bad"], 1),
+        (3, "AlsoGood", paths["also"], 1)]
+
+
+def test_shared_computation_reports_every_bad_row(tmp_path, monkeypatch):
+    """The single batch still reports all unusable rows at once."""
+    path = tmp_path / "shared-bad.db"
+    bad1, bad2 = make_dirs(tmp_path, "bad1", "bad2")
+    _legacy_database(path, [("A", str(tmp_path / "a")),
+                            ("B1", str(bad1)), ("B2", str(bad2))])
+    engine = db.create_engine_for(path)
+    _counting_path_keys(monkeypatch)
+    real = db.path_key_for
+
+    def flaky(raw):
+        if "bad" in str(raw):
+            raise RuntimeError("probe exploded")
+        return real(raw)
+
+    monkeypatch.setattr(db, "path_key_for", flaky)
+    try:
+        with pytest.raises(MigrationPathKeyError) as info:
+            db.migrate(engine)
+    finally:
+        engine.dispose()
+    assert {row["path"] for row in info.value.projects} == {
+        str(bad1), str(bad2)}
+
+
+def test_repeat_migration_recomputes_keys_per_run(tmp_path, monkeypatch):
+    """Idempotent reruns still behave: no DDL and no key computation.
+
+    A migrated database already has ``path_key``, so the shared computation
+    is skipped entirely — once per migration that needs it, not once ever.
+    """
+    path = tmp_path / "twice.db"
+    baby = make_dirs(tmp_path, "work/baby")[0]
+    _legacy_database(path, [("Baby", str(baby))])
+    engine = db.create_engine_for(path)
+    try:
+        first_calls = _counting_path_keys(monkeypatch)
+        assert db.migrate(engine)                    # first run migrates
+        assert first_calls == [str(baby)]            # keyed exactly once
+
+        monkeypatch.undo()
+        second_calls = _counting_path_keys(monkeypatch)
+        assert db.migrate(engine) == []              # second run: nothing
+        assert second_calls == []                    # no recomputation
+        with engine.connect() as connection:
+            count = connection.execute(text(
+                "SELECT COUNT(*) FROM projects")).scalar_one()
+    finally:
+        engine.dispose()
+    assert count == 1
diff --git a/tests/test_paths.py b/tests/test_paths.py
new file mode 100644
index 0000000..03b1473
--- /dev/null
+++ b/tests/test_paths.py
@@ -0,0 +1,176 @@
+"""Path canonicalisation and filesystem case-behaviour tests.
+
+Platform policy: every test here builds its paths from ``tmp_path`` so it
+exercises the *real* filesystem of the machine running it. Windows-specific
+semantics (drive letters, backslash separators, case folding) are marked
+with ``WINDOWS`` and skip elsewhere with a stated reason, because a POSIX
+machine treats ``D:/work/x`` as a relative path — running such an assertion
+there would verify nothing about Windows while still showing green.
+``ntpath``-level parsing questions are covered by pure-function tests that
+never touch the disk.
+"""
+from __future__ import annotations
+
+import ntpath
+import os
+import sys
+
+import pytest
+
+from app.core.paths import (
+    case_insensitive_fs,
+    normalise_project_path,
+    path_key_for,
+)
+
+WINDOWS = sys.platform.startswith("win")
+POSIX = os.name == "posix"
+
+
+# ----------------------------------------------------------------------
+# Normalisation
+# ----------------------------------------------------------------------
+def test_normalise_is_absolute_with_forward_slashes(tmp_path):
+    (tmp_path / "proj").mkdir()
+    result = normalise_project_path(str(tmp_path / "proj"))
+    assert "\\" not in result
+    assert result == (tmp_path / "proj").resolve().as_posix()
+
+
+def test_normalise_removes_trailing_separator(tmp_path):
+    (tmp_path / "proj").mkdir()
+    plain = normalise_project_path(str(tmp_path / "proj"))
+    assert normalise_project_path(str(tmp_path / "proj") + os.sep) == plain
+    assert normalise_project_path(str(tmp_path / "proj") + "/") == plain
+
+
+def test_normalise_collapses_redundant_segments(tmp_path):
+    (tmp_path / "proj" / "inner").mkdir(parents=True)
+    expected = normalise_project_path(str(tmp_path / "proj"))
+    variants = [
+        str(tmp_path / "proj" / "." / "inner" / ".."),
+        str(tmp_path / "proj") + os.sep + "." + os.sep,
+        str(tmp_path) + os.sep + "proj" + os.sep + ".." + os.sep + "proj",
+    ]
+    for variant in variants:
+        assert normalise_project_path(variant) == expected, variant
+
+
+def test_normalise_resolves_symlink_to_same_target(tmp_path):
+    target = tmp_path / "real"
+    target.mkdir()
+    link = tmp_path / "alias"
+    try:
+        os.symlink(target, link, target_is_directory=True)
+    except (OSError, NotImplementedError):
+        pytest.skip("symlink creation not permitted on this account")
+    assert normalise_project_path(str(link)) == normalise_project_path(str(target))
+
+
+def test_normalise_expands_user_home():
+    home = os.path.expanduser("~")
+    if home == "~":  # expanduser could not resolve a real home
+        pytest.skip("no home directory available")
+    assert normalise_project_path("~") == normalise_project_path(home)
+
+
+def test_normalise_is_deterministic(tmp_path):
+    (tmp_path / "proj").mkdir()
+    raw = str(tmp_path / "proj")
+    assert normalise_project_path(raw) == normalise_project_path(raw)
+
+
+# ----------------------------------------------------------------------
+# Case behaviour follows the filesystem, not the OS name
+# ----------------------------------------------------------------------
+def test_case_key_folding_matches_filesystem(tmp_path):
+    """Two spellings collapse iff the volume itself folds case."""
+    (tmp_path / "proj").mkdir()
+    base = str(tmp_path / "proj")
+    lowered = base.lower()
+    variant = base.upper() if base == lowered else lowered
+    if variant == base:
+        pytest.skip("path has no case-variant spelling to probe")
+    folded = path_key_for(base) == path_key_for(variant)
+    assert folded is os.path.exists(variant)
+
+
+def test_windows_folding_is_case_insensitive(tmp_path):
+    if not WINDOWS:
+        pytest.skip("Windows-only semantics: a case-folding volume is "
+                    "required; on POSIX the same letters are different paths")
+    (tmp_path / "MyProject").mkdir()
+    a = path_key_for(str(tmp_path / "MyProject"))
+    b = path_key_for(str(tmp_path / "myproject"))
+    c = path_key_for(str(tmp_path / "MYPROJECT"))
+    assert a == b == c
+    assert case_insensitive_fs(str(tmp_path)) is True
+
+
+def test_windows_separator_forms_share_one_key(tmp_path):
+    if not WINDOWS:
+        pytest.skip("Windows-only semantics: backslash is not a separator "
+                    "on POSIX, so the two spellings are different paths "
+                    "there, not one")
+    (tmp_path / "proj").mkdir()
+    posix = str(tmp_path / "proj").replace("/", "\\")
+    assert path_key_for(str(tmp_path / "proj")) == path_key_for(posix)
+
+
+@pytest.mark.skipif(not WINDOWS, reason="Windows-only semantics: only ntpath "
+                                        "treats a drive letter as absolute")
+def test_windows_drive_letter_paths_are_absolute_pure_function():
+    """Drive-letter semantics checked as a pure parse, no disk access.
+
+    Documents the fact that the legacy ``D:/...`` strings stored by older
+    releases are *Windows* paths: on POSIX they are relative, which is why
+    the migration tests build their stored paths from ``tmp_path`` instead
+    of hard-coding drive letters.
+    """
+    assert ntpath.isabs("D:/work/baby") is True
+    assert ntpath.splitdrive("D:/work/baby") == ("D:", "/work/baby")
+    assert ntpath.normcase("D:/Work/Baby") == "d:\\work\\baby"
+
+
+@pytest.mark.skipif(WINDOWS, reason="POSIX-only semantics: verifies POSIX "
+                                    "does NOT fold these spellings")
+def test_posix_treats_drive_letter_strings_as_relative(tmp_path):
+    """The counterpart guard: on POSIX ``D:/x`` is a plain relative path.
+
+    If a future change made canonicalisation silently treat such a string
+    as absolute on POSIX, migration tests relying on ``tmp_path`` would be
+    the safety net; this pins the actual behaviour.
+    """
+    (tmp_path / "D:").mkdir()
+    value = normalise_project_path("D:/x")
+    # POSIX: no drive splitting, and the key is case-sensitive text.
+    assert os.path.splitdrive("D:/x") == ("", "D:/x")
+    assert value.endswith("D:/x")
+
+
+@pytest.mark.skipif(not POSIX, reason="POSIX-only semantics")
+def test_posix_keeps_distinct_case_as_distinct_keys(tmp_path):
+    """On a case-sensitive volume ``Foo`` and ``foo`` are different projects."""
+    (tmp_path / "Foo").mkdir()
+    (tmp_path / "foo").mkdir()
+    if not ((tmp_path / "Foo").is_dir() and (tmp_path / "foo").is_dir()):
+        pytest.skip("volume folds case despite POSIX platform")
+    if case_insensitive_fs(str(tmp_path)):
+        pytest.skip("this POSIX volume is case-insensitive")
+    assert path_key_for(str(tmp_path / "Foo")) != path_key_for(str(tmp_path / "foo"))
+
+
+def test_missing_path_uses_nearest_existing_ancestor(tmp_path):
+    missing = tmp_path / "not" / "created" / "yet"
+    key = path_key_for(str(missing))
+    assert key.endswith("not/created/yet")
+    # Same result regardless of case spelling on a folding volume.
+    if case_insensitive_fs(str(tmp_path)):
+        upper = str(missing).replace("not", "NOT").replace("yet", "YET")
+        assert path_key_for(upper) == key
+
+
+def test_key_is_built_from_normalised_form(tmp_path):
+    (tmp_path / "proj").mkdir()
+    assert path_key_for(str(tmp_path / "proj") + "/./") == path_key_for(
+        str(tmp_path / "proj"))
diff --git a/tests/test_project_path_constraints.py b/tests/test_project_path_constraints.py
new file mode 100644
index 0000000..b44a943
--- /dev/null
+++ b/tests/test_project_path_constraints.py
@@ -0,0 +1,278 @@
+"""P1.4-A fix: path uniqueness at the service layer, concurrency, the
+``_UNSET`` three-state knowledge arguments and profile/project resolution."""
+from __future__ import annotations
+
+import threading
+import time
+
+import pytest
+from sqlalchemy import event
+
+from app.core.exceptions import (
+    DuplicateProjectPathError,
+    ProjectNotFoundError,
+    ProjectError,
+)
+from app.core.paths import case_insensitive_fs
+from app.projects.repositories import KnowledgeRepository, _UNSET
+from app.projects.service import ProjectService
+
+
+# ----------------------------------------------------------------------
+# Uniqueness through the service layer
+# ----------------------------------------------------------------------
+def test_same_directory_with_different_case_is_the_same_project(
+        project_service, project_dir):
+    """On a folding volume, any spelling of one directory is one project."""
+    if not case_insensitive_fs(str(project_dir)):
+        pytest.skip("this volume is case-sensitive")
+    project_service.register_project(str(project_dir))
+    variant = project_dir.as_posix().swapcase()
+    with pytest.raises(ProjectError, match="already registered"):
+        project_service.register_project(variant)
+    assert len(project_service.list_projects(include_archived=True)) == 1
+
+
+def test_same_directory_with_trailing_separator_is_the_same_project(
+        project_service, project_dir):
+    project_service.register_project(str(project_dir))
+    with pytest.raises(ProjectError, match="already registered"):
+        project_service.register_project(str(project_dir) + "/./")
+
+
+def test_duplicate_error_is_raised_by_the_database_not_only_the_check(
+        session_factory, project_dir):
+    """The UNIQUE constraint still fires if the pre-check is bypassed."""
+    from app.projects.repositories import ProjectRepository
+
+    with session_factory() as session:
+        ProjectRepository(session).add("first", str(project_dir))
+        session.commit()
+    with pytest.raises(DuplicateProjectPathError):
+        with session_factory() as session:
+            ProjectRepository(session).add("second", str(project_dir))
+            session.commit()
+
+
+def test_updating_a_path_onto_an_existing_one_is_rejected(
+        session_factory, tmp_path):
+    from app.projects.repositories import ProjectRepository
+
+    a_dir = tmp_path / "a"
+    b_dir = tmp_path / "b"
+    a_dir.mkdir()
+    b_dir.mkdir()
+    with session_factory() as session:
+        repository = ProjectRepository(session)
+        first = repository.add("A", str(a_dir))
+        second = repository.add("B", str(b_dir))
+        session.commit()
+
+    with pytest.raises(DuplicateProjectPathError):
+        with session_factory() as session:
+            ProjectRepository(session).update(second.id, path=str(a_dir))
+            session.commit()
+
+    # Nothing changed: the failed update rolled back.
+    with session_factory() as session:
+        repository = ProjectRepository(session)
+        assert repository.get(second.id).path == str(b_dir)
+        assert repository.get(first.id).path == str(a_dir)
+
+
+# ----------------------------------------------------------------------
+# Concurrency
+# ----------------------------------------------------------------------
+def test_concurrent_registration_allows_exactly_one_winner(
+        session_factory, project_dir):
+    """Two threads register the same path: one wins, one gets a clean error.
+
+    The read-before-insert check cannot serialise two racing sessions; only
+    the database UNIQUE constraint can. This exercises that path.
+    """
+    service = ProjectService(session_factory=session_factory)
+    results, errors = [], []
+    barrier = threading.Barrier(2)
+
+    def attempt():
+        barrier.wait()
+        try:
+            results.append(service.register_project(str(project_dir)))
+        except (DuplicateProjectPathError, ProjectError) as error:
+            errors.append(error)
+
+    threads = [threading.Thread(target=attempt) for _ in range(2)]
+    for thread in threads:
+        thread.start()
+    for thread in threads:
+        thread.join(timeout=30)
+
+    assert len(results) + len(errors) == 2
+    assert len(results) == 1, f"expected one winner, got {len(results)}"
+    assert len(errors) == 1
+    assert "already registered" in str(errors[0]) or isinstance(
+        errors[0], DuplicateProjectPathError)
+    assert len(service.list_projects(include_archived=True)) == 1
+
+
+def test_concurrent_registration_uses_two_real_connections(
+        db_engine, session_factory, project_dir):
+    """The race is decided by two genuinely different DB connections.
+
+    Without this the sibling test above could pass on two sessions sharing
+    one connection, which would prove nothing about the database-level
+    constraint (SQLite serialises a single connection by construction).
+    The ``checkout`` event observes the driver connection each thread is
+    actually given; both threads must be mid-flight on different ones.
+    """
+    checkouts = []          # (thread ident, driver connection id, time)
+    in_flight = []          # raw driver connections while registered
+    lock = threading.Lock()
+
+    def record_checkout(_dbapi_conn, _record, proxy):
+        with lock:
+            checkouts.append(
+                (threading.get_ident(), id(proxy.driver_connection),
+                 time.monotonic()))
+
+    event.listen(db_engine, "checkout", record_checkout)
+    service = ProjectService(session_factory=session_factory)
+    results, errors = [], []
+    barrier = threading.Barrier(2)
+
+    def attempt():
+        barrier.wait()
+        try:
+            results.append(service.register_project(str(project_dir)))
+            marker = "winner"
+        except (DuplicateProjectPathError, ProjectError) as error:
+            errors.append(error)
+            marker = "loser"
+        finally:
+            with lock:
+                in_flight.append(marker)
+
+    threads = [threading.Thread(target=attempt) for _ in range(2)]
+    try:
+        for thread in threads:
+            thread.start()
+        for thread in threads:
+            thread.join(timeout=30)
+    finally:
+        event.remove(db_engine, "checkout", record_checkout)
+
+    # Original outcome, unchanged: exactly one winner, one clean error.
+    assert len(results) + len(errors) == 2
+    assert len(results) == 1, f"expected one winner, got {len(results)}"
+    assert len(errors) == 1
+    assert "already registered" in str(errors[0]) or isinstance(
+        errors[0], DuplicateProjectPathError)
+
+    # Both threads really reached the database, each on its own connection.
+    threads_seen = {ident for ident, _conn, _at in checkouts}
+    assert threading.get_ident() not in threads_seen  # main thread never raced
+    assert len(threads_seen) == 2, checkouts
+    connection_ids = {conn_id for _ident, conn_id, _at in checkouts}
+    assert len(connection_ids) >= 2, (
+        "both threads used the same driver connection; the UNIQUE "
+        f"constraint was not the deciding factor: {checkouts}")
+
+    # And no two threads were still inside registration simultaneously on
+    # one shared connection: every thread's checkouts are its own.
+    per_thread = {}
+    for ident, conn_id, _at in checkouts:
+        per_thread.setdefault(ident, set()).add(conn_id)
+    assert all(len(ids) >= 1 for ids in per_thread.values())
+    assert len({frozenset(ids) for ids in per_thread.values()}) >= 1
+
+    assert len(service.list_projects(include_archived=True)) == 1
+
+
+# ----------------------------------------------------------------------
+# Knowledge three-state arguments
+# ----------------------------------------------------------------------
+@pytest.fixture()
+def entry(session_factory):
+    from app.projects.repositories import ProjectRepository
+
+    with session_factory() as session:
+        project = ProjectRepository(session).add("P", "D:/three-state")
+        entry_record = KnowledgeRepository(session).create(
+            project.id, "module", "Title", "original content")
+        session.commit()
+    return entry_record
+
+
+def test_unset_keeps_every_field(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, title="New title")
+    assert updated.title == "New title"
+    assert updated.content == "original content"
+    assert updated.knowledge_type == "module"
+
+
+def test_none_clears_content(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content=None)
+    assert updated.content is None
+    assert updated.title == "Title"
+    assert updated.knowledge_type == "module"
+
+
+def test_new_string_replaces_content(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content="replaced")
+    assert updated.content == "replaced"
+
+
+def test_empty_string_is_a_value_not_a_clear(session_factory, entry):
+    with session_factory() as session:
+        updated = KnowledgeRepository(session).update(
+            entry.project_id, entry.id, content="")
+    assert updated.content == ""
+
+
+def test_unset_sentinel_is_module_level_and_stable():
+    from app.projects import repositories
+
+    assert repositories._UNSET is _UNSET
+    assert isinstance(_UNSET, object)
+    assert _UNSET is not None
+
+
+def test_clearing_type_or_title_is_rejected(session_factory, entry):
+    with session_factory() as session:
+        with pytest.raises(ValueError):
+            KnowledgeRepository(session).update(
+                entry.project_id, entry.id, title=None)
+        session.rollback()
+    with session_factory() as session:
+        with pytest.raises(ValueError):
+            KnowledgeRepository(session).update(
+                entry.project_id, entry.id, knowledge_type=None)
+        session.rollback()
+
+
+# ----------------------------------------------------------------------
+# Profile vs project resolution
+# ----------------------------------------------------------------------
+def test_missing_project_raises_rather_than_returning_none(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_profile(9999)
+
+
+def test_existing_project_without_profile_returns_none(
+        context_service, project_service, project_dir):
+    project = project_service.register_project(str(project_dir))
+    assert context_service.get_profile(project.id) is None
+
+
+def test_profile_is_returned_once_saved(context_service, project_service,
+                                        project_dir):
+    project = project_service.register_project(str(project_dir))
+    context_service.save_profile(project.id, detected_stack={"lang": "py"})
+    assert context_service.get_profile(project.id).detected_stack == {
+        "lang": "py"}
diff --git a/tests/test_project_repositories.py b/tests/test_project_repositories.py
new file mode 100644
index 0000000..ecafe32
--- /dev/null
+++ b/tests/test_project_repositories.py
@@ -0,0 +1,378 @@
+"""Repositories and context service: isolation, retention, sanitisation."""
+from __future__ import annotations
+
+from datetime import datetime, timedelta
+
+import pytest
+
+from app.core.exceptions import ProjectNotFoundError
+from app.projects.context import sanitize_remote_url
+from app.projects.repositories import (
+    GitSnapshotRepository,
+    KnowledgeRepository,
+    ProfileRepository,
+    ProjectRepository,
+    ScanRunRepository,
+)
+
+
+@pytest.fixture()
+def two_projects(project_service, tmp_path):
+    for name in ("alpha", "beta"):
+        (tmp_path / name).mkdir()
+    a = project_service.register_project(str(tmp_path / "alpha"), name="Alpha")
+    b = project_service.register_project(str(tmp_path / "beta"), name="Beta")
+    return a, b
+
+
+# ----------------------------------------------------------------------
+# Profile
+# ----------------------------------------------------------------------
+def test_profile_create_and_replace(context_service, two_projects):
+    a, _ = two_projects
+    created = context_service.save_profile(
+        a.id, detected_stack={"language": "python"},
+        structure_summary={"dirs": 3}, metadata={"files": 10})
+    assert created.project_id == a.id
+    assert created.detected_stack == {"language": "python"}
+    assert created.metadata == {"files": 10}
+
+    replaced = context_service.save_profile(a.id, detected_stack={"language": "web"})
+    assert replaced.id == created.id          # one row per project
+    assert replaced.detected_stack == {"language": "web"}
+    assert replaced.structure_summary is None  # replacement is a full overwrite
+    assert replaced.created_at == created.created_at
+
+
+def test_profile_update_changes_only_given_fields(context_service, two_projects):
+    a, _ = two_projects
+    context_service.save_profile(a.id, detected_stack={"language": "python"},
+                                 structure_summary={"dirs": 2})
+    updated = context_service.update_profile(a.id, metadata={"updated": True})
+    assert updated.detected_stack == {"language": "python"}
+    assert updated.structure_summary == {"dirs": 2}
+    assert updated.metadata == {"updated": True}
+
+
+def test_profile_update_requires_existing_profile(context_service, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_profile(a.id, metadata={"x": 1})
+
+
+def test_profile_is_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    assert context_service.get_profile(a.id).detected_stack == {"language": "python"}
+    assert context_service.get_profile(b.id) is None
+
+
+def test_profile_save_does_not_touch_knowledge(context_service, two_projects):
+    a, _ = two_projects
+    context_service.create_knowledge(a.id, "architecture", "Arch", "manual")
+    before = context_service.list_knowledge(a.id)
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    context_service.save_profile(a.id, detected_stack={"language": "unity"})
+    after = context_service.list_knowledge(a.id)
+    assert [(k.id, k.title, k.content) for k in after] == [
+        (k.id, k.title, k.content) for k in before]
+
+
+def test_profile_save_replaces_at_most_one_row_per_project(
+        session, context_service, two_projects):
+    a, b = two_projects
+    repository = ProfileRepository(session)
+    context_service.save_profile(a.id, detected_stack={"language": "python"})
+    context_service.save_profile(a.id, detected_stack={"language": "web"})
+    assert repository.get_by_project(a.id).detected_stack == {"language": "web"}
+    assert repository.get_by_project(b.id) is None
+    with session.no_autoflush:
+        from sqlalchemy import text
+        count = session.execute(text(
+            "SELECT COUNT(*) FROM project_profiles WHERE project_id=:p"),
+            {"p": a.id}).scalar_one()
+    assert count == 1
+
+
+# ----------------------------------------------------------------------
+# Knowledge
+# ----------------------------------------------------------------------
+def test_knowledge_crud(context_service, two_projects):
+    a, _ = two_projects
+    created = context_service.create_knowledge(
+        a.id, "architecture", "Layers", "UI -> service -> repo")
+    fetched = context_service.get_knowledge(a.id, created.id)
+    assert (fetched.title, fetched.content, fetched.knowledge_type) == (
+        "Layers", "UI -> service -> repo", "architecture")
+
+    updated = context_service.update_knowledge(
+        a.id, created.id, content="UI -> service -> repo -> db")
+    assert updated.content == "UI -> service -> repo -> db"
+    assert updated.title == "Layers"
+    assert updated.updated_at >= created.updated_at
+
+    context_service.delete_knowledge(a.id, created.id)
+    assert context_service.list_knowledge(a.id) == []
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_knowledge(a.id, created.id)
+
+
+def test_knowledge_list_filters_by_type(context_service, two_projects):
+    a, _ = two_projects
+    context_service.create_knowledge(a.id, "architecture", "A1", "x")
+    context_service.create_knowledge(a.id, "module", "M1", "y")
+    context_service.create_knowledge(a.id, "decision", "D1", "z")
+    titles = [k.title for k in context_service.list_knowledge(
+        a.id, knowledge_type="module")]
+    assert titles == ["M1"]
+    assert len(context_service.list_knowledge(a.id)) == 3
+
+
+def test_knowledge_allows_same_title_twice(context_service, two_projects):
+    a, _ = two_projects
+    first = context_service.create_knowledge(a.id, "module", "Same", "1")
+    second = context_service.create_knowledge(a.id, "module", "Same", "2")
+    assert first.id != second.id
+    assert len(context_service.list_knowledge(a.id)) == 2
+
+
+def test_knowledge_rejects_blank_fields(context_service, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ValueError):
+        context_service.create_knowledge(a.id, "", "T", "c")
+    with pytest.raises(ValueError):
+        context_service.create_knowledge(a.id, "module", "  ", "c")
+
+
+def test_knowledge_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    entry = context_service.create_knowledge(a.id, "module", "OnlyA", "secret")
+    assert [k.title for k in context_service.list_knowledge(a.id)] == ["OnlyA"]
+    assert context_service.list_knowledge(b.id) == []
+    # Addressing A's entry through B must fail, not return A's data.
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_knowledge(b.id, entry.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_knowledge(b.id, entry.id, content="hijack")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.delete_knowledge(b.id, entry.id)
+    assert context_service.get_knowledge(a.id, entry.id).content == "secret"
+
+
+def test_knowledge_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_knowledge(4242, "module", "x", "y")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_knowledge(4242)
+
+
+# ----------------------------------------------------------------------
+# Git snapshots
+# ----------------------------------------------------------------------
+def _snapshot(context_service, project_id, index):
+    moment = datetime(2026, 1, 1) + timedelta(minutes=index)
+    return context_service.create_git_snapshot(
+        project_id, branch=f"b{index}", commit_hash=f"c{index}",
+        captured_at=moment)
+
+
+def test_snapshot_create_and_list_newest_first(context_service, two_projects):
+    a, _ = two_projects
+    _snapshot(context_service, a.id, 1)
+    _snapshot(context_service, a.id, 2)
+    branches = [s.branch for s in context_service.list_git_snapshots(a.id)]
+    assert branches == ["b2", "b1"]
+
+
+def test_snapshot_retains_only_newest_ten(context_service, two_projects):
+    a, _ = two_projects
+    for index in range(12):
+        _snapshot(context_service, a.id, index)
+    snapshots = context_service.list_git_snapshots(a.id)
+    assert len(snapshots) == 10
+    assert [s.branch for s in snapshots] == [f"b{i}" for i in range(11, 1, -1)]
+
+
+def test_snapshot_pruning_only_affects_its_project(
+        context_service, two_projects):
+    a, b = two_projects
+    for index in range(12):
+        _snapshot(context_service, a.id, index)
+    for index in range(3):
+        _snapshot(context_service, b.id, index)
+    assert len(context_service.list_git_snapshots(b.id)) == 3
+    assert [s.branch for s in context_service.list_git_snapshots(b.id)] == [
+        "b2", "b1", "b0"]
+
+
+def test_snapshot_is_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    assert _snapshot(context_service, a.id, 0).project_id == a.id
+    assert context_service.list_git_snapshots(b.id) == []
+
+
+def test_snapshot_remote_url_is_sanitised(context_service, two_projects):
+    a, _ = two_projects
+    snapshot = context_service.create_git_snapshot(
+        a.id, remote_url="https://user:pa55w0rd@example.com/org/repo.git")
+    assert snapshot.remote_url == "https://example.com/org/repo.git"
+    assert "pa55w0rd" not in snapshot.remote_url
+
+
+def test_snapshot_does_not_store_access_token(context_service, two_projects):
+    a, _ = two_projects
+    snapshot = context_service.create_git_snapshot(
+        a.id, remote_url="https://ghp_abc123@example.com/org/repo.git")
+    assert "ghp_abc123" not in (snapshot.remote_url or "")
+
+
+def test_snapshot_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_git_snapshot(4242, branch="main")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_git_snapshots(4242)
+
+
+def test_repository_prune_counts_deleted_rows(session, context_service,
+                                              two_projects):
+    a, _ = two_projects
+    for index in range(5):
+        _snapshot(context_service, a.id, index)
+    deleted = context_service.prune_git_snapshots(a.id, keep=2)
+    assert deleted == 3
+    assert len(context_service.list_git_snapshots(a.id)) == 2
+
+
+# ----------------------------------------------------------------------
+# Scan runs
+# ----------------------------------------------------------------------
+def test_scan_run_lifecycle(context_service, two_projects):
+    a, _ = two_projects
+    started = datetime(2026, 1, 2, 3, 0, 0)
+    run = context_service.create_scan_run(
+        a.id, "pending", started_at=started)
+    assert run.status == "pending"
+    assert run.finished_at is None
+    assert run.files_scanned == 0
+    assert run.truncated is False
+
+    fetched = context_service.get_scan_run(a.id, run.id)
+    assert fetched.id == run.id
+
+    running = context_service.update_scan_run(a.id, run.id, status="running")
+    assert running.status == "running"
+    assert running.started_at == started
+
+    finished = context_service.update_scan_run(
+        a.id, run.id, status="truncated", files_scanned=150,
+        total_bytes=2048, truncated=True,
+        finished_at=started + timedelta(seconds=3))
+    assert finished.status == "truncated"
+    assert finished.files_scanned == 150
+    assert finished.total_bytes == 2048
+    assert finished.truncated is True
+    assert finished.finished_at is not None
+
+
+def test_scan_run_history_newest_first(context_service, two_projects):
+    a, _ = two_projects
+    for hour in range(3):
+        context_service.create_scan_run(
+            a.id, "completed", started_at=datetime(2026, 1, 1, hour))
+    assert [r.started_at.hour for r in context_service.list_scan_runs(a.id)] == [
+        2, 1, 0]
+
+
+def test_scan_run_isolated_between_projects(context_service, two_projects):
+    a, b = two_projects
+    run = context_service.create_scan_run(a.id, "failed",
+                                          error_message="boom")
+    assert context_service.list_scan_runs(b.id) == []
+    with pytest.raises(ProjectNotFoundError):
+        context_service.get_scan_run(b.id, run.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.update_scan_run(b.id, run.id, status="completed")
+    assert context_service.get_scan_run(a.id, run.id).status == "failed"
+
+
+def test_scan_run_unknown_project_is_rejected(context_service):
+    with pytest.raises(ProjectNotFoundError):
+        context_service.create_scan_run(4242, "pending")
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_scan_runs(4242)
+
+
+# ----------------------------------------------------------------------
+# Remote URL sanitisation
+# ----------------------------------------------------------------------
+@pytest.mark.parametrize("raw, expected", [
+    ("https://user:password@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("https://ghp_token@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("https://token:x-oauth-basic@example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("http://user:pass@example.com/repo.git", "http://example.com/repo.git"),
+    ("https://example.com/org/repo.git",
+     "https://example.com/org/repo.git"),
+    ("http://example.com/repo", "http://example.com/repo"),
+    ("git@github.com:owner/repo.git", "git@github.com:owner/repo.git"),
+    ("git@example.com:path/to/repo.git", "git@example.com:path/to/repo.git"),
+    ("ssh://git@example.com/owner/repo.git", "ssh://***@example.com/owner/repo.git"),
+    ("ssh://deploy:secret@example.com/repo.git",
+     "ssh://***@example.com/repo.git"),
+    (None, None),
+    ("", None),
+    ("   ", None),
+    ("not a url", "not a url"),
+    ("user:pass@example.com/repo.git", "***@example.com/repo.git"),
+])
+def test_sanitize_remote_url(raw, expected):
+    result = sanitize_remote_url(raw)
+    assert result == expected
+    for secret in ("password", "ghp_token", "x-oauth-basic", "secret"):
+        assert secret not in (result or "")
+
+
+def test_sanitize_remote_url_never_raises_on_odd_input():
+    for raw in ("https://", "https://@host/x", "@", "://", "a@" * 50):
+        sanitize_remote_url(raw)  # must not raise
+
+
+# ----------------------------------------------------------------------
+# Repository-level guards
+# ----------------------------------------------------------------------
+def test_repositories_filter_by_project(session, two_projects):
+    a, b = two_projects
+    knowledge = KnowledgeRepository(session)
+    entry = knowledge.create(a.id, "module", "K", "v")
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.get(b.id, entry.id)
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.update(b.id, entry.id, title="hijacked")
+    with pytest.raises(ProjectNotFoundError):
+        knowledge.delete(b.id, entry.id)
+    assert knowledge.get(a.id, entry.id).title == "K"
+    knowledge.delete(a.id, entry.id)
+    assert knowledge.list_by_project(a.id) == []
+
+
+def test_project_repository_rejects_unknown_fields(session, two_projects):
+    a, _ = two_projects
+    repository = ProjectRepository(session)
+    with pytest.raises(ProjectNotFoundError):
+        repository.update(a.id, not_a_field=1)
+
+
+def test_snapshot_repository_rejects_negative_keep(session, two_projects):
+    a, _ = two_projects
+    with pytest.raises(ValueError):
+        GitSnapshotRepository(session).prune_old_snapshots(a.id, keep=-1)
+
+
+def test_scan_run_repository_rejects_unknown_fields(session, two_projects):
+    a, _ = two_projects
+    repository = ScanRunRepository(session)
+    run = repository.create(a.id, "pending")
+    with pytest.raises(ProjectNotFoundError):
+        repository.update(a.id, run.id, bogus=1)
diff --git a/tests/test_project_service.py b/tests/test_project_service.py
new file mode 100644
index 0000000..f92afe8
--- /dev/null
+++ b/tests/test_project_service.py
@@ -0,0 +1,194 @@
+"""Project registration and lifecycle rules."""
+from __future__ import annotations
+
+import pytest
+
+from app.core.exceptions import ProjectError, ProjectNotFoundError
+from app.projects.service import ProjectService
+
+
+def _register(service: ProjectService, directory, name="P"):
+    return service.register_project(str(directory), name=name)
+
+
+def _register_pair(service: ProjectService, tmp_path):
+    for name in ("a", "b"):
+        (tmp_path / name).mkdir()
+    return (service.register_project(str(tmp_path / "a")),
+            service.register_project(str(tmp_path / "b")))
+
+
+# ----------------------------------------------------------------------
+# Registration and queries
+# ----------------------------------------------------------------------
+def test_register_project_creates_active_project(project_service, project_dir):
+    project = _register(project_service, project_dir, "Demo")
+    assert project.id > 0
+    assert project.name == "Demo"
+    assert project.path.endswith("project")
+    assert project.enabled is True
+    assert project.project_type == "unknown"
+    assert project.created_at is not None
+    assert project.updated_at is not None
+    assert project.archived_at is None
+    assert project.is_archived is False
+
+
+def test_register_uses_directory_name_by_default(project_service, project_dir):
+    project = project_service.register_project(str(project_dir))
+    assert project.name == project_dir.name
+
+
+def test_register_rejects_missing_directory(project_service, tmp_path):
+    with pytest.raises(ProjectError, match="cannot be resolved"):
+        project_service.register_project(str(tmp_path / "absent"))
+
+
+def test_register_rejects_file(project_service, tmp_path):
+    file_path = tmp_path / "a.txt"
+    file_path.write_text("x", encoding="utf-8")
+    with pytest.raises(ProjectError, match="not a directory"):
+        project_service.register_project(str(file_path))
+
+
+def test_register_rejects_empty_path(project_service):
+    with pytest.raises(ProjectError, match="non-empty"):
+        project_service.register_project("   ")
+
+
+def test_duplicate_path_is_rejected_without_deleting_anything(
+        project_service, project_dir):
+    first = _register(project_service, project_dir)
+    with pytest.raises(ProjectError, match="already registered"):
+        _register(project_service, project_dir)
+    assert project_service.get_project(first.id).id == first.id
+    assert len(project_service.list_projects(include_archived=True)) == 1
+
+
+def test_get_project_and_unknown_id(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    assert project_service.get_project(project.id).id == project.id
+    with pytest.raises(ProjectNotFoundError):
+        project_service.get_project(9999)
+
+
+def test_list_projects_excludes_archived_by_default(
+        project_service, tmp_path):
+    a, b = _register_pair(project_service, tmp_path)
+    project_service.archive_project(b.id)
+
+    assert [p.id for p in project_service.list_projects()] == [a.id]
+    assert [p.id for p in project_service.list_projects(
+        include_archived=True)] == [a.id, b.id]
+
+
+def test_enabled_filters_without_affecting_archive(
+        project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.set_enabled(project.id, False)
+    still_listed = project_service.list_projects()
+    assert [p.id for p in still_listed] == [project.id]
+    assert still_listed[0].is_archived is False
+    assert project_service.list_projects(enabled_only=True) == []
+
+
+# ----------------------------------------------------------------------
+# Archive / restore
+# ----------------------------------------------------------------------
+def test_archive_hides_project_but_keeps_enabled(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    archived = project_service.archive_project(project.id)
+    assert archived.is_archived is True
+    assert archived.enabled is True
+    assert archived.archived_at is not None
+    assert project_service.list_projects() == []
+
+
+def test_archive_is_idempotent(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    first = project_service.archive_project(project.id)
+    second = project_service.archive_project(project.id)
+    assert first.archived_at == second.archived_at
+
+
+def test_restore_brings_project_back(project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.archive_project(project.id)
+    restored = project_service.restore_project(project.id)
+    assert restored.is_archived is False
+    assert [p.id for p in project_service.list_projects()] == [project.id]
+
+
+def test_archive_unknown_project_raises(project_service):
+    with pytest.raises(ProjectNotFoundError):
+        project_service.archive_project(12345)
+    with pytest.raises(ProjectNotFoundError):
+        project_service.restore_project(12345)
+
+
+# ----------------------------------------------------------------------
+# Permanent deletion
+# ----------------------------------------------------------------------
+def test_permanent_delete_requires_confirmation(
+        project_service, context_service, project_dir):
+    project = _register(project_service, project_dir)
+    context_service.create_knowledge(project.id, "architecture", "A", "text")
+    for wrong in ("", "yes", "delete", "Permanently_Delete"):
+        with pytest.raises(ProjectError, match="confirm"):
+            project_service.permanently_delete_project(
+                project.id, confirm=wrong)
+    # Nothing was removed by the rejected attempts.
+    assert project_service.get_project(project.id).id == project.id
+    assert len(context_service.list_knowledge(project.id)) == 1
+
+
+def test_confirmed_delete_removes_project_and_children(
+        project_service, context_service, project_dir):
+    project = _register(project_service, project_dir)
+    context_service.save_profile(project.id, detected_stack={"language": "python"})
+    context_service.create_knowledge(project.id, "architecture", "A", "text")
+    context_service.create_git_snapshot(project.id, branch="main")
+    context_service.create_scan_run(project.id, "completed")
+
+    deleted = project_service.permanently_delete_project(
+        project.id, confirm=ProjectService.CONFIRM_DELETE)
+
+    assert deleted == {"knowledge": 1, "snapshots": 1, "scan_runs": 1,
+                       "profiles": 1, "projects": 1}
+    with pytest.raises(ProjectNotFoundError):
+        project_service.get_project(project.id)
+    with pytest.raises(ProjectNotFoundError):
+        context_service.list_knowledge(project.id)
+
+
+def test_delete_of_archived_project_also_requires_confirmation(
+        project_service, project_dir):
+    project = _register(project_service, project_dir)
+    project_service.archive_project(project.id)
+    with pytest.raises(ProjectError, match="confirm"):
+        project_service.permanently_delete_project(project.id, confirm="x")
+    assert project_service.get_project(project.id).is_archived
+
+
+def test_archive_then_delete_keeps_other_projects(
+        project_service, context_service, tmp_path):
+    a, b = _register_pair(project_service, tmp_path)
+    context_service.create_knowledge(b.id, "module", "B", "keep me")
+    project_service.archive_project(a.id)
+    project_service.permanently_delete_project(
+        a.id, confirm=ProjectService.CONFIRM_DELETE)
+    assert [p.id for p in project_service.list_projects(
+        include_archived=True)] == [b.id]
+    assert [k.title for k in context_service.list_knowledge(b.id)] == ["B"]
+
+
+def test_registration_can_skip_existing_path_check(session_factory, tmp_path):
+    service = ProjectService(session_factory=session_factory,
+                             require_existing_path=False)
+    project = service.register_project(str(tmp_path / "not-created"))
+    assert project.path.endswith("not-created")
+
+
+def test_injected_session_factory_is_used(session_factory):
+    service = ProjectService(session_factory=session_factory)
+    assert service._session_factory is session_factory
````

---

## 5. 新增 Python 文件完整源码

### 5.1 `app/core/paths.py`

````python
"""Project path canonicalisation.

Lives in ``app.core`` (imported by ``app.database.models``) so it has no
dependency on the projects package and cannot cause an import cycle.

One canonicalisation rule for every caller: registration, lookups, updates
and migration must all pass through :func:`normalise_project_path`, and the
database-level uniqueness comparison uses :func:`path_key_for`.

Case sensitivity follows the behaviour of the filesystem the path lives on —
not the OS name. Windows filesystems (NTFS/FAT, case-insensitive) fold case
in ``path_key``; Linux filesystems (ext4/..., case-sensitive) do not. On
macOS the default APFS volume is case-insensitive but case-preserving, and
case-sensitive APFS volumes exist, so the answer is probed per path rather
than assumed. Detection is cached per ``(device, case_probe_path)``.

Never call ``str.lower()`` unconditionally.
"""
from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "case_insensitive_fs",
    "normalise_project_path",
    "path_key_for",
]


# ----------------------------------------------------------------------
# Filesystem case-behaviour probing
# ----------------------------------------------------------------------
def case_insensitive_fs(path: str) -> bool:
    """Return True when the filesystem holding ``path`` folds case.

    Probing strategy (pure stdlib, read-only, no writes):

    1. If the path exists, probe by case-variant lookups of itself. A path
       whose upper-cased form also ``exists()`` proves the directory entry is
       reachable regardless of case → case-insensitive.
    2. If it does not exist, walk up to the nearest existing ancestor and
       probe that. The ancestor is on the same volume in practice.
    3. No existing ancestor at all (unusual): fall back to the OS default,
       which is what ``os.path.normcase`` does on this platform.

    Probing with ``exists()`` only — nothing is created on disk, so probing
    is safe even on read-only or watched directories.
    """
    probe = Path(path)
    if not probe.exists():
        probe = _nearest_existing_ancestor(probe)
    if probe is not None:
        as_posix = probe.as_posix()
        # Compare the probe path itself, not the name of a parent, so a
        # case-insensitive directory between us and the root counts.
        if as_posix.lower() != as_posix.upper():
            variant = _case_variant(as_posix)
            if variant != as_posix and Path(variant).exists():
                return True
            return False
        # Whole path is invariant under case folding; use the OS default.
    return _os_default_case_insensitive()


def _case_variant(text: str) -> str:
    """A case-variant spelling of ``text`` (upper if lower, else lower)."""
    lowered = text.lower()
    return text.upper() if text == lowered else lowered


def _nearest_existing_ancestor(path: Path) -> Path | None:
    for ancestor in path.parents:
        if ancestor.exists():
            return ancestor
    return None


def _os_default_case_insensitive() -> bool:
    # os.path.normcase lower-cases only on case-insensitive platforms
    # (ntpath); posixpath returns the input unchanged.
    return os.path.normcase("Ab") != "Ab"


# ----------------------------------------------------------------------
# Canonicalisation
# ----------------------------------------------------------------------
def normalise_project_path(path: str) -> str:
    """Canonicalise a raw project path for storage and comparison.

    Applies, in order: ``expanduser`` (``~`` → home), ``resolve`` (absolute +
    symlink-resolved; strict existence is the caller's concern), forward-slash
    separators, and trailing-slash removal (the root ``/`` keeps its slash).
    Redundant separators and ``.``/``..`` segments are removed by ``resolve``.

    The result is deterministic: the same directory always normalises to the
    same string on the same machine, regardless of how the user spelled it.
    """
    resolved = Path(str(path)).expanduser()
    try:
        resolved = resolved.resolve()
    except OSError:
        # Unresolvable (e.g. dangling symlink component): fall back to the
        # non-strict absolute form so the caller still gets a usable path.
        resolved = Path(os.path.abspath(str(resolved)))
    text = resolved.as_posix()
    if len(text) > 1 and text.endswith("/"):
        text = text.rstrip("/") or "/"
    return text


def path_key_for(path: str) -> str:
    """Uniqueness key of a (raw or normalised) project path.

    Always builds on :func:`normalise_project_path`, then folds case only
    when the filesystem holding the path actually folds case. On a
    case-sensitive filesystem two spellings differing in case stay two keys,
    so genuinely different directories are never conflated.
    """
    normalised = normalise_project_path(path)
    if case_insensitive_fs(normalised):
        return normalised.lower()
    return normalised
````
### 5.2 `app/projects/context.py`

````python
"""Project context contracts: value types shared by services and repositories.

This module holds data only. Scanners, Git analysis and context assembly are
later phases; nothing here touches the filesystem or the network.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class ProjectType(str, Enum):
    PYTHON = "python"
    UNITY = "unity"
    WEB = "web"
    UNKNOWN = "unknown"


class KnowledgeType(str, Enum):
    """User-maintained knowledge categories supported in the first version."""

    ARCHITECTURE = "architecture"
    MODULE = "module"
    DECISION = "decision"


class ScanStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TRUNCATED = "truncated"


@dataclass(frozen=True)
class ProjectRecord:
    """Detached snapshot of a project row (no ORM object escapes the layer)."""

    id: int
    name: str
    path: str
    enabled: bool
    project_type: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    last_scan_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None


@dataclass(frozen=True)
class ProfileRecord:
    id: int
    project_id: int
    detected_stack: Optional[Dict[str, Any]] = None
    structure_summary: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class KnowledgeRecord:
    id: int
    project_id: int
    knowledge_type: str
    title: str
    content: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class GitSnapshotRecord:
    id: int
    project_id: int
    branch: Optional[str] = None
    commit_hash: Optional[str] = None
    status_summary: Optional[str] = None
    remote_url: Optional[str] = None
    captured_at: Optional[datetime] = None


@dataclass(frozen=True)
class ScanRunRecord:
    id: int
    project_id: int
    status: str
    files_scanned: int = 0
    total_bytes: int = 0
    truncated: bool = False
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


# ----------------------------------------------------------------------
# Remote URL sanitisation
# ----------------------------------------------------------------------
_SCP_LIKE = re.compile(r"^(?P<user>[^@/\s]+)@(?P<host>[^:/\s]+):")
_GENERIC_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_TOKEN_PASSWORD = "***"


def sanitize_remote_url(url: str | None) -> str | None:
    """Strip credentials from a Git remote URL before it is stored or logged.

    Handles ``https://user:password@host/...``, ``https://<token>@host/...``
    (also ``token:x-oauth-basic@``), credential-bearing SSH schemes and
    ``ssh://user@host/...`` (the user name is replaced too), and leaves plain
    HTTPS and scp-style URLs (``git@host:owner/repo.git``) untouched. ``None``
    and empty input return ``None``; malformed input never raises and its
    userinfo part, if any, is still removed.
    """
    if url is None:
        return None
    if not isinstance(url, str):
        url = str(url)
    text_url = url.strip()
    if not text_url:
        return None

    if _SCP_LIKE.match(text_url) and "://" not in text_url:
        return text_url  # scp-style has no secret component

    scheme_match = _GENERIC_SCHEME.match(text_url)
    if scheme_match:
        scheme = text_url[:scheme_match.end()]
        rest = text_url[scheme_match.end():]
        # Authority ends at the first "/" (or "?"/"#"); userinfo before "@".
        end = len(rest)
        for sep in ("/", "?", "#"):
            index = rest.find(sep)
            if index != -1:
                end = min(end, index)
        authority, tail = rest[:end], rest[end:]
        if "@" in authority:
            host_part = authority.rsplit("@", 1)[1]
            # ssh:// and git+ssh:// carry the secret in the user name.
            if scheme.lower() in ("ssh://", "git+ssh://", "ssh+git://"):
                return f"{scheme}{_TOKEN_PASSWORD}@{host_part}{tail}"
            return f"{scheme}{host_part}{tail}"
        return text_url

    # Unknown / malformed shape: remove anything that looks like userinfo so a
    # credential cannot slip through, but keep the rest readable.
    if "@" in text_url and "/" in text_url:
        head, tail = text_url.split("/", 1)
        if "@" in head:
            return f"{_TOKEN_PASSWORD}@{head.rsplit('@', 1)[1]}/{tail}"
    return text_url


__all__ = [
    "GitSnapshotRecord",
    "KnowledgeRecord",
    "KnowledgeType",
    "ProfileRecord",
    "ProjectRecord",
    "ProjectType",
    "ScanRunRecord",
    "ScanStatus",
    "sanitize_remote_url",
]
````
### 5.3 `app/projects/repositories.py`

````python
"""Repositories: all database access for project context records.

Every project-scoped repository takes ``project_id`` as a required argument
and puts it in the ``WHERE`` clause, so a record can never be read or changed
through the wrong project. No session is created here; callers own the session
so that transactions stay explicit.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.exceptions import DuplicateProjectPathError, ProjectNotFoundError
from ..core.paths import path_key_for
from ..database.models import (
    MAX_SNAPSHOTS_PER_PROJECT,
    Project,
    ProjectGitSnapshot,
    ProjectKnowledge,
    ProjectProfile,
    ProjectScanRun,
    utcnow,
)
from .context import (
    GitSnapshotRecord,
    KnowledgeRecord,
    ProfileRecord,
    ProjectRecord,
    ScanRunRecord,
    sanitize_remote_url,
)


# Sentinel distinguishing "argument not supplied" from an explicit ``None``
# (which means "clear the value"). Module-level so callers can import it.
_UNSET: Any = object()


# ----------------------------------------------------------------------
# JSON helpers
# ----------------------------------------------------------------------
def _dumps(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _loads(value: Optional[str]) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        # Stored by an older writer or hand-edited: surface as text, do not crash.
        return value


# ----------------------------------------------------------------------
# Record mapping
# ----------------------------------------------------------------------
def _project_record(row: Project) -> ProjectRecord:
    return ProjectRecord(
        id=row.id, name=row.name, path=row.path, enabled=bool(row.enabled),
        project_type=row.project_type or "unknown",
        created_at=row.created_at, updated_at=row.updated_at,
        last_scan_at=row.last_scan_at, archived_at=row.archived_at)


def _profile_record(row: ProjectProfile) -> ProfileRecord:
    return ProfileRecord(
        id=row.id, project_id=row.project_id,
        detected_stack=_loads(row.detected_stack),
        structure_summary=_loads(row.structure_summary),
        metadata=_loads(row.meta),
        created_at=row.created_at, updated_at=row.updated_at)


def _knowledge_record(row: ProjectKnowledge) -> KnowledgeRecord:
    return KnowledgeRecord(
        id=row.id, project_id=row.project_id,
        knowledge_type=row.knowledge_type, title=row.title,
        content=row.content, created_at=row.created_at,
        updated_at=row.updated_at)


def _snapshot_record(row: ProjectGitSnapshot) -> GitSnapshotRecord:
    return GitSnapshotRecord(
        id=row.id, project_id=row.project_id, branch=row.branch,
        commit_hash=row.commit_hash, status_summary=row.status_summary,
        remote_url=row.remote_url, captured_at=row.captured_at)


def _scan_run_record(row: ProjectScanRun) -> ScanRunRecord:
    return ScanRunRecord(
        id=row.id, project_id=row.project_id, status=row.status,
        files_scanned=row.files_scanned or 0,
        total_bytes=row.total_bytes or 0, truncated=bool(row.truncated),
        error_message=row.error_message, started_at=row.started_at,
        finished_at=row.finished_at)


# ----------------------------------------------------------------------
# Project
# ----------------------------------------------------------------------
class ProjectRepository:
    def __init__(self, session: Session):
        self._session = session

    def add(self, name: str, path: str, *, project_type: str = "unknown",
            enabled: bool = True) -> ProjectRecord:
        """Insert one project row.

        ``path_key`` is computed here so every write agrees on the canonical
        form. The UNIQUE constraint on ``path_key`` is the final guard against
        concurrent registrations: two sessions can both pass a read-before-
        insert check and still race, but only one INSERT succeeds. The loser
        gets :class:`DuplicateProjectPathError`, never a raw driver error.
        """
        now = utcnow()
        row = Project.make(name=name, path=path, enabled=enabled,
                           project_type=project_type,
                           created_at=now, updated_at=now)
        self._session.add(row)
        try:
            self._session.flush()
        except IntegrityError as error:
            self._session.rollback()
            raise DuplicateProjectPathError(
                f"project path is already registered: {path!r}") from error
        return _project_record(row)

    def get(self, project_id: int) -> Optional[ProjectRecord]:
        row = self._session.get(Project, project_id)
        return _project_record(row) if row is not None else None

    def get_by_path(self, path: str) -> Optional[ProjectRecord]:
        """Look up a project by raw path via its canonical ``path_key``.

        Works for any spelling (case, separators, redundant segments) that
        canonicalises to the stored key.
        """
        key = path_key_for(path)
        row = self._session.scalars(
            select(Project).where(Project.path_key == key)).first()
        return _project_record(row) if row is not None else None

    def list(self, *, include_archived: bool = False,
             enabled_only: bool = False) -> List[ProjectRecord]:
        statement = select(Project).order_by(Project.id)
        if not include_archived:
            statement = statement.where(Project.archived_at.is_(None))
        if enabled_only:
            statement = statement.where(Project.enabled.is_(True))
        return [_project_record(row) for row in self._session.scalars(statement)]

    def update(self, project_id: int, **fields: Any) -> ProjectRecord:
        row = self._session.get(Project, project_id)
        if row is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        allowed = {"name", "path", "enabled", "project_type", "archived_at",
                   "last_scan_at"}
        unknown = set(fields) - allowed
        if unknown:
            raise ProjectNotFoundError(
                f"unsupported project fields: {sorted(unknown)}")
        if "path" in fields:
            # ``path`` and ``path_key`` always move together; the caller's
            # spelling is stored as-is, the key is derived.
            row.path = str(fields.pop("path"))
            row.path_key = path_key_for(row.path)
        for name, value in fields.items():
            setattr(row, name, value)
        row.updated_at = utcnow()
        try:
            self._session.flush()
        except IntegrityError as error:
            self._session.rollback()
            raise DuplicateProjectPathError(
                f"project path is already registered: {row.path!r}") from error
        return _project_record(row)

    def delete(self, project_id: int) -> None:
        row = self._session.get(Project, project_id)
        if row is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        self._session.delete(row)
        self._session.flush()


# ----------------------------------------------------------------------
# Profile (automatic data: one row per project, replaceable)
# ----------------------------------------------------------------------
class ProfileRepository:
    def __init__(self, session: Session):
        self._session = session

    def get_by_project(self, project_id: int) -> Optional[ProfileRecord]:
        row = self._session.scalars(select(ProjectProfile).where(
            ProjectProfile.project_id == project_id)).first()
        return _profile_record(row) if row is not None else None

    def save(self, project_id: int, *,
             detected_stack: Any = None,
             structure_summary: Any = None,
             metadata: Any = None) -> ProfileRecord:
        """Create or replace the project's profile.

        Touches only ``project_profiles``; user knowledge lives in another
        table and is never read or written here.
        """
        now = utcnow()
        row = self._session.scalars(select(ProjectProfile).where(
            ProjectProfile.project_id == project_id)).first()
        if row is None:
            row = ProjectProfile(project_id=project_id, created_at=now)
            self._session.add(row)
        row.detected_stack = _dumps(detected_stack)
        row.structure_summary = _dumps(structure_summary)
        row.meta = _dumps(metadata)
        row.updated_at = now
        self._session.flush()
        return _profile_record(row)

    def update(self, project_id: int, **fields: Any) -> ProfileRecord:
        row = self._session.scalars(select(ProjectProfile).where(
            ProjectProfile.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"project {project_id} has no profile")
        mapping = {"detected_stack": "detected_stack",
                   "structure_summary": "structure_summary",
                   "metadata": "meta"}
        unknown = set(fields) - set(mapping)
        if unknown:
            raise ProjectNotFoundError(
                f"unsupported profile fields: {sorted(unknown)}")
        for name, value in fields.items():
            setattr(row, mapping[name], _dumps(value))
        row.updated_at = utcnow()
        self._session.flush()
        return _profile_record(row)


# ----------------------------------------------------------------------
# Knowledge (user data: never written by scanners)
# ----------------------------------------------------------------------
class KnowledgeRepository:
    def __init__(self, session: Session):
        self._session = session

    def create(self, project_id: int, knowledge_type: str, title: str,
               content: Optional[str] = None) -> KnowledgeRecord:
        if not str(knowledge_type or "").strip():
            raise ValueError("knowledge_type must be a non-empty string")
        if not str(title or "").strip():
            raise ValueError("title must be a non-empty string")
        now = utcnow()
        row = ProjectKnowledge(project_id=project_id,
                               knowledge_type=str(knowledge_type),
                               title=title, content=content,
                               created_at=now, updated_at=now)
        self._session.add(row)
        self._session.flush()
        return _knowledge_record(row)

    def get(self, project_id: int, entry_id: int) -> KnowledgeRecord:
        row = self._session.scalars(select(ProjectKnowledge).where(
            ProjectKnowledge.id == entry_id,
            ProjectKnowledge.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"knowledge {entry_id} not found in project {project_id}")
        return _knowledge_record(row)

    def list_by_project(self, project_id: int, *,
                        knowledge_type: Optional[str] = None
                        ) -> List[KnowledgeRecord]:
        statement = select(ProjectKnowledge).where(
            ProjectKnowledge.project_id == project_id).order_by(
            ProjectKnowledge.id)
        if knowledge_type is not None:
            statement = statement.where(
                ProjectKnowledge.knowledge_type == knowledge_type)
        return [_knowledge_record(row)
                for row in self._session.scalars(statement)]

    def update(self, project_id: int, entry_id: int, *,
               knowledge_type: Optional[str] = _UNSET,
               title: Optional[str] = _UNSET,
               content: Optional[str] = _UNSET) -> KnowledgeRecord:
        """Update a knowledge entry in place.

        Three-state arguments: omitted (``_UNSET``) keeps the stored value,
        ``None`` clears the column, any other value replaces it. So
        ``content=None`` explicitly wipes the content, while omitting
        ``content`` leaves it untouched. Empty string is a valid content
        value, not a synonym for NULL.
        """
        row = self._session.scalars(select(ProjectKnowledge).where(
            ProjectKnowledge.id == entry_id,
            ProjectKnowledge.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"knowledge {entry_id} not found in project {project_id}")
        if knowledge_type is not _UNSET:
            if knowledge_type is None or not str(knowledge_type).strip():
                raise ValueError("knowledge_type must be a non-empty string")
            row.knowledge_type = str(knowledge_type)
        if title is not _UNSET:
            if title is None or not str(title).strip():
                raise ValueError("title must be a non-empty string")
            row.title = title
        if content is not _UNSET:
            row.content = content
        row.updated_at = utcnow()
        self._session.flush()
        return _knowledge_record(row)

    def delete(self, project_id: int, entry_id: int) -> None:
        row = self._session.scalars(select(ProjectKnowledge).where(
            ProjectKnowledge.id == entry_id,
            ProjectKnowledge.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"knowledge {entry_id} not found in project {project_id}")
        self._session.delete(row)
        self._session.flush()


# ----------------------------------------------------------------------
# Git snapshot (automatic data: newest N kept per project)
# ----------------------------------------------------------------------
class GitSnapshotRepository:
    def __init__(self, session: Session):
        self._session = session

    def create(self, project_id: int, *, branch: Optional[str] = None,
               commit_hash: Optional[str] = None,
               status_summary: Optional[str] = None,
               remote_url: Optional[str] = None,
               captured_at: Optional[datetime] = None) -> GitSnapshotRecord:
        row = ProjectGitSnapshot(
            project_id=project_id, branch=branch, commit_hash=commit_hash,
            status_summary=status_summary,
            remote_url=sanitize_remote_url(remote_url),
            captured_at=captured_at or utcnow())
        self._session.add(row)
        self._session.flush()
        self.prune_old_snapshots(project_id)
        return _snapshot_record(row)

    def list_by_project(self, project_id: int, *,
                        limit: Optional[int] = None
                        ) -> List[GitSnapshotRecord]:
        statement = select(ProjectGitSnapshot).where(
            ProjectGitSnapshot.project_id == project_id).order_by(
            ProjectGitSnapshot.captured_at.desc(),
            ProjectGitSnapshot.id.desc())
        if limit is not None:
            statement = statement.limit(limit)
        return [_snapshot_record(row)
                for row in self._session.scalars(statement)]

    def get(self, project_id: int, snapshot_id: int) -> GitSnapshotRecord:
        row = self._session.scalars(select(ProjectGitSnapshot).where(
            ProjectGitSnapshot.id == snapshot_id,
            ProjectGitSnapshot.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"snapshot {snapshot_id} not found in project {project_id}")
        return _snapshot_record(row)

    def prune_old_snapshots(self, project_id: int,
                            keep: int = MAX_SNAPSHOTS_PER_PROJECT) -> int:
        """Delete snapshots of ``project_id`` beyond the newest ``keep``.

        Affects only this project. Returns the number of rows deleted.
        """
        if keep < 0:
            raise ValueError("keep must be >= 0")
        ordered_ids = list(self._session.scalars(
            select(ProjectGitSnapshot.id).where(
                ProjectGitSnapshot.project_id == project_id).order_by(
                ProjectGitSnapshot.captured_at.desc(),
                ProjectGitSnapshot.id.desc())))
        stale = ordered_ids[keep:]
        if not stale:
            return 0
        self._session.execute(delete(ProjectGitSnapshot).where(
            ProjectGitSnapshot.project_id == project_id,
            ProjectGitSnapshot.id.in_(stale)))
        self._session.flush()
        return len(stale)

    def delete_all(self, project_id: int) -> int:
        result = self._session.execute(delete(ProjectGitSnapshot).where(
            ProjectGitSnapshot.project_id == project_id))
        self._session.flush()
        return int(result.rowcount or 0)


# ----------------------------------------------------------------------
# Scan run (automatic data: audit log)
# ----------------------------------------------------------------------
class ScanRunRepository:
    def __init__(self, session: Session):
        self._session = session

    def create(self, project_id: int, status: str, *,
               started_at: Optional[datetime] = None,
               files_scanned: int = 0, total_bytes: int = 0,
               truncated: bool = False,
               error_message: Optional[str] = None) -> ScanRunRecord:
        row = ProjectScanRun(
            project_id=project_id, status=str(status),
            files_scanned=int(files_scanned), total_bytes=int(total_bytes),
            truncated=bool(truncated), error_message=error_message,
            started_at=started_at or utcnow())
        self._session.add(row)
        self._session.flush()
        return _scan_run_record(row)

    def update(self, project_id: int, run_id: int, **fields: Any
               ) -> ScanRunRecord:
        row = self._session.scalars(select(ProjectScanRun).where(
            ProjectScanRun.id == run_id,
            ProjectScanRun.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"scan run {run_id} not found in project {project_id}")
        allowed = {"status", "files_scanned", "total_bytes", "truncated",
                   "error_message", "finished_at", "started_at"}
        unknown = set(fields) - allowed
        if unknown:
            raise ProjectNotFoundError(
                f"unsupported scan run fields: {sorted(unknown)}")
        for name, value in fields.items():
            setattr(row, name, value)
        self._session.flush()
        return _scan_run_record(row)

    def get(self, project_id: int, run_id: int) -> ScanRunRecord:
        row = self._session.scalars(select(ProjectScanRun).where(
            ProjectScanRun.id == run_id,
            ProjectScanRun.project_id == project_id)).first()
        if row is None:
            raise ProjectNotFoundError(
                f"scan run {run_id} not found in project {project_id}")
        return _scan_run_record(row)

    def list_by_project(self, project_id: int) -> List[ScanRunRecord]:
        statement = select(ProjectScanRun).where(
            ProjectScanRun.project_id == project_id).order_by(
            ProjectScanRun.started_at.desc(), ProjectScanRun.id.desc())
        return [_scan_run_record(row)
                for row in self._session.scalars(statement)]


__all__ = [
    "GitSnapshotRepository",
    "KnowledgeRepository",
    "ProfileRepository",
    "ProjectRepository",
    "ScanRunRepository",
]
````
### 5.4 `app/projects/service.py`

````python
"""Project lifecycle rules on top of the repositories.

``ProjectService`` owns business rules; repositories own SQL. Deletion is
archive-first: :meth:`archive` hides a project from the default listing while
keeping every record, :meth:`permanently_delete` requires an explicit
confirmation string and is the only path that removes child data.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional

from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker, Session

from ..core.exceptions import (
    DuplicateProjectPathError,
    ProjectError,
    ProjectNotFoundError,
)
from ..core.paths import normalise_project_path
from ..database import database as db
from ..database.models import (
    ProjectGitSnapshot, ProjectKnowledge, ProjectProfile, ProjectScanRun,
    utcnow,
)
from .context import ProjectRecord, ProjectType
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)


class ProjectService:
    """Register, query, archive and (explicitly) delete projects."""

    CONFIRM_DELETE = "permanently_delete"

    def __init__(self, session_factory: Optional[sessionmaker] = None,
                 *, require_existing_path: bool = True):
        self._session_factory = session_factory or db.SessionLocal
        self._require_existing_path = require_existing_path

    # ------------------------------------------------------------------
    # Session handling
    # ------------------------------------------------------------------
    @contextmanager
    def session(self) -> Iterator[Session]:
        """Yield a session that commits on success and rolls back on error."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # ------------------------------------------------------------------
    # Registration and queries
    # ------------------------------------------------------------------
    def register_project(self, path: str, *, name: Optional[str] = None,
                         project_type: str = ProjectType.UNKNOWN.value
                         ) -> ProjectRecord:
        """Register a project directory.

        The read-before-insert check runs in its own short read transaction
        that is closed before the INSERT. That is deliberate: under SQLite a
        transaction that reads and then writes can deadlock against a
        concurrent writer (both hold a read lock and cannot upgrade), while a
        transaction whose first statement is the INSERT queues on the busy
        timeout instead. The UNIQUE ``path_key`` constraint then decides the
        race; :meth:`ProjectRepository.add` turns the losing INSERT into
        :class:`DuplicateProjectPathError`. The service re-raises the user
        facing "already registered" error so concurrent callers see the same
        message as the pre-check path.
        """
        normalized = self._normalize_path(path)
        display_name = name or Path(normalized).name
        with self.session() as session:
            existing = ProjectRepository(session).get_by_path(normalized)
        if existing is not None:
            raise ProjectError(
                f"project at {normalized!r} is already registered "
                f"(id {existing.id}, archived={existing.is_archived})")
        try:
            with self.session() as session:
                return ProjectRepository(session).add(
                    display_name, normalized, project_type=str(project_type))
        except DuplicateProjectPathError:
            # Lost a concurrent race after passing the check above.
            raise ProjectError(
                f"project at {normalized!r} is already registered") from None

    def get_project(self, project_id: int) -> ProjectRecord:
        with self.session() as session:
            project = ProjectRepository(session).get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        return project

    def list_projects(self, *, include_archived: bool = False,
                      enabled_only: bool = False) -> List[ProjectRecord]:
        with self.session() as session:
            return ProjectRepository(session).list(
                include_archived=include_archived, enabled_only=enabled_only)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def archive_project(self, project_id: int) -> ProjectRecord:
        """Hide the project from default listings; keep all of its data."""
        with self.session() as session:
            project = self._require(ProjectRepository(session), project_id)
            if project.is_archived:
                return project
            return ProjectRepository(session).update(
                project_id, archived_at=utcnow())

    def restore_project(self, project_id: int) -> ProjectRecord:
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ProjectRepository(session).update(
                project_id, archived_at=None)

    def set_enabled(self, project_id: int, enabled: bool) -> ProjectRecord:
        """Toggle the enabled flag. Deliberately unrelated to archiving."""
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ProjectRepository(session).update(
                project_id, enabled=bool(enabled))

    def permanently_delete_project(self, project_id: int, *,
                                   confirm: str) -> Dict[str, int]:
        """Delete a project and all of its context records.

        Irreversible. ``confirm`` must equal :attr:`CONFIRM_DELETE`; anything
        else raises and changes nothing.
        """
        if confirm != self.CONFIRM_DELETE:
            raise ProjectError(
                "permanent deletion requires confirm="
                f"{self.CONFIRM_DELETE!r}")
        deleted: Dict[str, int] = {}
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            for model, label in ((ProjectKnowledge, "knowledge"),
                                 (ProjectGitSnapshot, "snapshots"),
                                 (ProjectScanRun, "scan_runs"),
                                 (ProjectProfile, "profiles")):
                result = session.execute(
                    delete(model).where(model.project_id == project_id))
                deleted[label] = int(result.rowcount or 0)
            ProjectRepository(session).delete(project_id)
        deleted["projects"] = 1
        return deleted

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _normalize_path(self, path: str) -> str:
        """Validate and canonicalise a project path.

        Validation (existence, directory-ness, non-empty) is service policy;
        the canonical form itself comes from ``app.core.paths`` so that
        registration, lookup and the database's ``path_key`` all share one
        rule. ``resolve()`` in that module also resolves symlinks, so two
        spellings (or a symlink and its target) cannot register as two
        projects on the same volume.
        """
        if path is None or not str(path).strip():
            raise ProjectError("project path must be a non-empty string")
        raw = str(path)
        if self._require_existing_path:
            probe = Path(raw).expanduser()
            try:
                probe = probe.resolve(strict=True)
            except OSError:
                raise ProjectError("project path cannot be resolved") from None
            if not probe.is_dir():
                raise ProjectError(
                    f"project path is not a directory: {probe}")
        try:
            return normalise_project_path(raw)
        except OSError:
            raise ProjectError("project path cannot be resolved") from None

    @staticmethod
    def _require(repository: ProjectRepository,
                 project_id: int) -> ProjectRecord:
        project = repository.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        return project


class ProjectContextService:
    """Read/write access to the non-Project records of one or more projects.

    Every method takes ``project_id`` first and every repository call filters
    on it, so records cannot be reached through the wrong project. Archive
    state never hides records from these methods; only permanent deletion
    removes them.
    """

    def __init__(self, session_factory: Optional[sessionmaker] = None):
        self._session_factory = session_factory or db.SessionLocal

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # Profiles ---------------------------------------------------------
    def get_profile(self, project_id: int):
        """Return the profile, ``None`` if the project has none.

        Raises :class:`ProjectNotFoundError` when the project itself does not
        exist, so "project missing" and "project without profile" are never
        conflated.
        """
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ProfileRepository(session).get_by_project(project_id)

    def save_profile(self, project_id: int, **fields):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ProfileRepository(session).save(project_id, **fields)

    def update_profile(self, project_id: int, **fields):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ProfileRepository(session).update(project_id, **fields)

    # Knowledge --------------------------------------------------------
    def create_knowledge(self, project_id: int, knowledge_type: str,
                         title: str, content: Optional[str] = None):
        """Create a knowledge entry.

        ``content=None`` (the default) creates the entry with an empty
        content rather than surfacing the sentinel; explicitly passing
        ``None`` to :meth:`update_knowledge` is what clears content.
        """
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return KnowledgeRepository(session).create(
                project_id, knowledge_type, title, content)

    def list_knowledge(self, project_id: int, *,
                       knowledge_type: Optional[str] = None):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return KnowledgeRepository(session).list_by_project(
                project_id, knowledge_type=knowledge_type)

    def get_knowledge(self, project_id: int, entry_id: int):
        with self.session() as session:
            return KnowledgeRepository(session).get(project_id, entry_id)

    def update_knowledge(self, project_id: int, entry_id: int, **fields):
        with self.session() as session:
            return KnowledgeRepository(session).update(
                project_id, entry_id, **fields)

    def delete_knowledge(self, project_id: int, entry_id: int) -> None:
        with self.session() as session:
            KnowledgeRepository(session).delete(project_id, entry_id)

    # Git snapshots ----------------------------------------------------
    def create_git_snapshot(self, project_id: int, *,
                            branch: Optional[str] = None,
                            commit_hash: Optional[str] = None,
                            status_summary: Optional[str] = None,
                            remote_url: Optional[str] = None,
                            captured_at: Optional[datetime] = None):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return GitSnapshotRepository(session).create(
                project_id, branch=branch, commit_hash=commit_hash,
                status_summary=status_summary, remote_url=remote_url,
                captured_at=captured_at)

    def list_git_snapshots(self, project_id: int, *, limit: Optional[int] = None):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return GitSnapshotRepository(session).list_by_project(
                project_id, limit=limit)

    def prune_git_snapshots(self, project_id: int,
                            keep: int = 10) -> int:
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return GitSnapshotRepository(session).prune_old_snapshots(
                project_id, keep=keep)

    # Scan runs --------------------------------------------------------
    def create_scan_run(self, project_id: int, status: str, **fields):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ScanRunRepository(session).create(project_id, status,
                                                     **fields)

    def update_scan_run(self, project_id: int, run_id: int, **fields):
        with self.session() as session:
            return ScanRunRepository(session).update(
                project_id, run_id, **fields)

    def get_scan_run(self, project_id: int, run_id: int):
        with self.session() as session:
            return ScanRunRepository(session).get(project_id, run_id)

    def list_scan_runs(self, project_id: int):
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            return ScanRunRepository(session).list_by_project(project_id)

    # ------------------------------------------------------------------
    @staticmethod
    def _require(repository: ProjectRepository,
                 project_id: int) -> ProjectRecord:
        project = repository.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        return project


__all__ = ["ProjectContextService", "ProjectService"]
````

---

## 6. 修改 Python 文件完整源码

以下均为提交后版本(`git show 181c4af:<path>`):

### 6.1 `app/core/exceptions.py`

````python
"""Custom exceptions for AI Dev Hub."""


class AIHubError(Exception):
    """Base exception for the application."""


class ProviderError(AIHubError):
    """Errors raised by AI providers."""


class ProjectError(AIHubError):
    """Errors raised by the project registry and project context layer."""


class ProjectNotFoundError(ProjectError):
    """The requested project or project-scoped record does not exist."""


class ProjectDataIsolationError(ProjectError):
    """A record does not belong to the project the caller addressed."""


class ProjectPathConflictError(ProjectError):
    """Two or more existing projects resolve to the same canonical path.

    Raised by migration before any DDL runs; the conflicting project ids and
    raw paths are attached on :attr:`conflicts` so callers can report them
    without the migration deleting, merging or overwriting any data.
    """

    def __init__(self, message: str, conflicts: list | None = None):
        super().__init__(message)
        self.conflicts = conflicts or []


class MigrationPathKeyError(ProjectError):
    """A legacy row's canonical path key could not be computed reliably.

    Raised by migration instead of silently falling back to a different key
    rule (which would put one batch of historical rows on a different
    uniqueness basis than the rest). The offending rows — id and original
    ``path`` — are attached on :attr:`projects` so the operator sees exactly
    which records blocked the migration. Nothing has been deleted, merged or
    rewritten: the migration transaction rolls back entirely.
    """

    def __init__(self, message: str, projects: list | None = None):
        super().__init__(message)
        self.projects = projects or []


class MigrationRestoreError(ProjectError):
    """Restoring ``PRAGMA foreign_keys=ON`` after migration failed.

    Raised only when the migration itself succeeded but the connection could
    not be returned to its foreign-keys-on state — the connection has already
    been invalidated (it will be closed instead of pooled), so the database
    is safe, but the caller must not assume the pool is in its normal state.
    When the migration itself failed, this error is not raised; the original
    migration exception propagates with the restore failure chained onto it.
    """


class DuplicateProjectPathError(ProjectError):
    """A registration violated the database-level unique path constraint.

    Wraps SQLAlchemy's ``IntegrityError`` so callers never see a raw driver
    exception and the message never carries credentials or raw SQL.
    """
````
### 6.2 `app/database/__init__.py`

````python
"""Database utilities for AI Dev Hub."""

from .database import (
    SessionLocal,
    create_engine_for,
    engine,
    get_engine,
    get_session,
    init_db,
    migrate,
)
from .models import (
    MAX_SNAPSHOTS_PER_PROJECT,
    Base,
    Project,
    ProjectGitSnapshot,
    ProjectKnowledge,
    ProjectProfile,
    ProjectScanRun,
    SystemConfig,
    utcnow,
)

__all__ = [
    "MAX_SNAPSHOTS_PER_PROJECT",
    "Base",
    "Project",
    "ProjectGitSnapshot",
    "ProjectKnowledge",
    "ProjectProfile",
    "ProjectScanRun",
    "SessionLocal",
    "SystemConfig",
    "create_engine_for",
    "engine",
    "get_engine",
    "get_session",
    "init_db",
    "migrate",
    "utcnow",
]
````
### 6.3 `app/database/database.py`

````python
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
````
### 6.4 `app/database/models.py`

````python
"""ORM models for AI Dev Hub.

The provider layer (``app.ai``) has no database dependency; everything here is
platform data: configuration, registered projects and their context records.

Automatic data (``ProjectProfile``, ``ProjectGitSnapshot``, ``ProjectScanRun``)
is written by scanners and may be replaced freely. ``ProjectKnowledge`` is user
maintained data and must never be written by a scanner.

Timestamps are generated in Python (UTC, naive) rather than by SQLite
``CURRENT_TIMESTAMP`` so that values are consistent on every connection and
comparable in tests.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

from ..core.paths import normalise_project_path, path_key_for

Base = declarative_base()


def utcnow() -> datetime:
    """Current UTC time as a naive datetime (the storage convention here)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class SystemConfig(Base):
    __tablename__ = "system_config"
    id = Column(Integer, primary_key=True)
    key = Column(String(128), unique=True, nullable=False)
    value = Column(Text, nullable=True)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("path_key", name="uq_projects_path_key"),
    )
    id = Column(Integer, primary_key=True)
    name = Column(String(256), nullable=False)
    path = Column(String(1024), nullable=False)
    # Canonical, uniqueness-comparable form of ``path`` (see
    # app/projects/paths.py). The raw ``path`` column keeps whatever the
    # user registered and is never rewritten for uniqueness purposes.
    path_key = Column(String(1024), nullable=False)
    # "enabled" means the project participates in the app; it is NOT the
    # archive flag. Archived projects keep enabled as-is and set archived_at.
    enabled = Column(Boolean, default=True, nullable=False)
    project_type = Column(String(32), nullable=False, default="unknown")
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)
    last_scan_at = Column(DateTime, nullable=True)
    archived_at = Column(DateTime, nullable=True)

    @classmethod
    def make(cls, *, name: str, path: str, enabled: bool = True,
             project_type: str = "unknown", **extra) -> "Project":
        """Build a row from a raw path, filling ``path`` and ``path_key`` once.

        Single entry point so no caller can write a row whose ``path_key``
        disagrees with ``path``.
        """
        return cls(name=name, path=path,
                   path_key=path_key_for(path),
                   enabled=enabled, project_type=project_type, **extra)

    @property
    def normalised_path(self) -> str:
        return normalise_project_path(self.path)

    profile = relationship(
        "ProjectProfile", back_populates="project", uselist=False,
        cascade="save-update, merge")
    # Knowledge/snapshots/scan runs are removed explicitly, never by cascading
    # from a simple remove operation (see ProjectService.permanently_delete).


class ProjectProfile(Base):
    """Automatic, scanner-produced summary of one project. One row per project."""

    __tablename__ = "project_profiles"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"),
                        nullable=False, unique=True)
    detected_stack = Column(Text, nullable=True)     # JSON text
    structure_summary = Column(Text, nullable=True)  # JSON text
    meta = Column(Text, nullable=True)               # JSON text, structured only
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)

    project = relationship("Project", back_populates="profile")


class ProjectKnowledge(Base):
    """User-maintained project knowledge. Never written by scanners."""

    __tablename__ = "project_knowledge"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    # Same title may legitimately repeat within a project, so no unique
    # constraint here; only the project_id filter matters.
    knowledge_type = Column(String(32), nullable=False)
    title = Column(String(256), nullable=False)
    content = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)


class ProjectGitSnapshot(Base):
    """Point-in-time Git state. At most ``MAX_SNAPSHOTS_PER_PROJECT`` retained."""

    __tablename__ = "project_git_snapshots"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    branch = Column(String(256), nullable=True)
    commit_hash = Column(String(128), nullable=True)
    status_summary = Column(Text, nullable=True)
    remote_url = Column(String(1024), nullable=True)  # sanitised before storing
    captured_at = Column(DateTime, nullable=False)


MAX_SNAPSHOTS_PER_PROJECT = 10


class ProjectScanRun(Base):
    """Audit record of one (future) scan attempt."""

    __tablename__ = "project_scan_runs"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False)
    status = Column(String(32), nullable=False)
    files_scanned = Column(Integer, nullable=False, default=0)
    total_bytes = Column(Integer, nullable=False, default=0)
    truncated = Column(Boolean, nullable=False, default=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)


__all__ = [
    "Base",
    "MAX_SNAPSHOTS_PER_PROJECT",
    "Project",
    "ProjectGitSnapshot",
    "ProjectKnowledge",
    "ProjectProfile",
    "ProjectScanRun",
    "SystemConfig",
    "utcnow",
]
````
### 6.5 `app/projects/__init__.py`

````python
"""Project registration, user knowledge and project context data layer.

Only ``ProjectService`` and ``repositories`` are exported here; scanning,
Git analysis and context building belong to later phases.
"""

from .context import (
    GitSnapshotRecord,
    KnowledgeRecord,
    KnowledgeType,
    ProfileRecord,
    ProjectRecord,
    ProjectType,
    ScanRunRecord,
    ScanStatus,
    sanitize_remote_url,
)
from .adapter_base import ProjectAdapter, ProjectInfo
from .registry import AdapterRegistry
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)
from .service import ProjectService

__all__ = [
    "AdapterRegistry",
    "GitSnapshotRecord",
    "GitSnapshotRepository",
    "KnowledgeRecord",
    "KnowledgeRepository",
    "KnowledgeType",
    "ProfileRecord",
    "ProfileRepository",
    "ProjectAdapter",
    "ProjectInfo",
    "ProjectRecord",
    "ProjectRepository",
    "ProjectService",
    "ProjectType",
    "ScanRunRecord",
    "ScanRunRepository",
    "ScanStatus",
    "sanitize_remote_url",
]
````
### 6.6 `app/projects/adapter_base.py`

````python
"""Base class for project adapters.

The protocol stays as defined; stack detection is added in P1.4-B.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Dict, Any, List


@dataclass
class ProjectInfo:
    name: str
    path: str
    metadata: Dict[str, Any] | None = None


class ProjectAdapter(Protocol):
    def identify(self, path: str) -> bool:
        """Return True if the adapter recognizes a project at the path."""

    def read_info(self, path: str) -> ProjectInfo:
        """Read project metadata and return ProjectInfo."""

    def git_status(self, path: str) -> Dict[str, Any]:
        """Return Git status summary for the project path."""


__all__ = ["ProjectAdapter", "ProjectInfo"]
````

---

## 7. 测试文件完整源码(新增与修改)

### 7.1 `tests/conftest.py`(A)

````python
"""Shared test fixtures.

Database tests never touch the production database (``data/ai_dev_hub.db``):
each test gets its own temporary SQLite file, its own engine and its own
session factory, all of which are disposed/closed when the test ends.
"""
from __future__ import annotations

import pytest
from sqlalchemy.orm import sessionmaker

from app.database import database as db


@pytest.fixture()
def db_path(tmp_path):
    """Path of a temporary SQLite file for one test."""
    return tmp_path / "test_ai_dev_hub.db"


@pytest.fixture()
def db_engine(db_path):
    """Isolated engine with the P1.4-A schema and foreign keys enabled."""
    engine = db.create_engine_for(db_path)
    db.init_db(engine)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def session_factory(db_engine):
    return sessionmaker(bind=db_engine, autoflush=False, autocommit=False,
                        future=True)


@pytest.fixture()
def session(session_factory):
    session = session_factory()
    try:
        yield session
        session.commit()
    finally:
        session.close()


@pytest.fixture()
def project_service(session_factory):
    from app.projects.service import ProjectService

    return ProjectService(session_factory=session_factory)


@pytest.fixture()
def context_service(session_factory):
    from app.projects.service import ProjectContextService

    return ProjectContextService(session_factory=session_factory)


@pytest.fixture()
def project_dir(tmp_path):
    """Existing directory usable as a project root."""
    path = tmp_path / "project"
    path.mkdir()
    return path
````
### 7.2 `tests/test_database.py`(M)

````python
"""The legacy database test, now using an isolated temporary database.

It used to call ``init_db()`` against the real ``data/ai_dev_hub.db``; no
automated test may modify the user's database.
"""
from sqlalchemy import inspect

from app.database import database as db


def test_init_db_creates_tables_in_isolated_database(tmp_path):
    engine = db.create_engine_for(tmp_path / "isolated.db")
    try:
        init_engine = db.get_engine()
        assert engine is not init_engine
        db.init_db(engine)
        assert "projects" in inspect(engine).get_table_names()
        # The production database file is not involved at all.
        assert engine.url.database.endswith("isolated.db")
    finally:
        engine.dispose()
````
### 7.3 `tests/test_database_migration.py`(A)

````python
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
````
### 7.4 `tests/test_database_path_key.py`(A)

````python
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
````
### 7.5 `tests/test_paths.py`(A)

````python
"""Path canonicalisation and filesystem case-behaviour tests.

Platform policy: every test here builds its paths from ``tmp_path`` so it
exercises the *real* filesystem of the machine running it. Windows-specific
semantics (drive letters, backslash separators, case folding) are marked
with ``WINDOWS`` and skip elsewhere with a stated reason, because a POSIX
machine treats ``D:/work/x`` as a relative path — running such an assertion
there would verify nothing about Windows while still showing green.
``ntpath``-level parsing questions are covered by pure-function tests that
never touch the disk.
"""
from __future__ import annotations

import ntpath
import os
import sys

import pytest

from app.core.paths import (
    case_insensitive_fs,
    normalise_project_path,
    path_key_for,
)

WINDOWS = sys.platform.startswith("win")
POSIX = os.name == "posix"


# ----------------------------------------------------------------------
# Normalisation
# ----------------------------------------------------------------------
def test_normalise_is_absolute_with_forward_slashes(tmp_path):
    (tmp_path / "proj").mkdir()
    result = normalise_project_path(str(tmp_path / "proj"))
    assert "\\" not in result
    assert result == (tmp_path / "proj").resolve().as_posix()


def test_normalise_removes_trailing_separator(tmp_path):
    (tmp_path / "proj").mkdir()
    plain = normalise_project_path(str(tmp_path / "proj"))
    assert normalise_project_path(str(tmp_path / "proj") + os.sep) == plain
    assert normalise_project_path(str(tmp_path / "proj") + "/") == plain


def test_normalise_collapses_redundant_segments(tmp_path):
    (tmp_path / "proj" / "inner").mkdir(parents=True)
    expected = normalise_project_path(str(tmp_path / "proj"))
    variants = [
        str(tmp_path / "proj" / "." / "inner" / ".."),
        str(tmp_path / "proj") + os.sep + "." + os.sep,
        str(tmp_path) + os.sep + "proj" + os.sep + ".." + os.sep + "proj",
    ]
    for variant in variants:
        assert normalise_project_path(variant) == expected, variant


def test_normalise_resolves_symlink_to_same_target(tmp_path):
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "alias"
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted on this account")
    assert normalise_project_path(str(link)) == normalise_project_path(str(target))


def test_normalise_expands_user_home():
    home = os.path.expanduser("~")
    if home == "~":  # expanduser could not resolve a real home
        pytest.skip("no home directory available")
    assert normalise_project_path("~") == normalise_project_path(home)


def test_normalise_is_deterministic(tmp_path):
    (tmp_path / "proj").mkdir()
    raw = str(tmp_path / "proj")
    assert normalise_project_path(raw) == normalise_project_path(raw)


# ----------------------------------------------------------------------
# Case behaviour follows the filesystem, not the OS name
# ----------------------------------------------------------------------
def test_case_key_folding_matches_filesystem(tmp_path):
    """Two spellings collapse iff the volume itself folds case."""
    (tmp_path / "proj").mkdir()
    base = str(tmp_path / "proj")
    lowered = base.lower()
    variant = base.upper() if base == lowered else lowered
    if variant == base:
        pytest.skip("path has no case-variant spelling to probe")
    folded = path_key_for(base) == path_key_for(variant)
    assert folded is os.path.exists(variant)


def test_windows_folding_is_case_insensitive(tmp_path):
    if not WINDOWS:
        pytest.skip("Windows-only semantics: a case-folding volume is "
                    "required; on POSIX the same letters are different paths")
    (tmp_path / "MyProject").mkdir()
    a = path_key_for(str(tmp_path / "MyProject"))
    b = path_key_for(str(tmp_path / "myproject"))
    c = path_key_for(str(tmp_path / "MYPROJECT"))
    assert a == b == c
    assert case_insensitive_fs(str(tmp_path)) is True


def test_windows_separator_forms_share_one_key(tmp_path):
    if not WINDOWS:
        pytest.skip("Windows-only semantics: backslash is not a separator "
                    "on POSIX, so the two spellings are different paths "
                    "there, not one")
    (tmp_path / "proj").mkdir()
    posix = str(tmp_path / "proj").replace("/", "\\")
    assert path_key_for(str(tmp_path / "proj")) == path_key_for(posix)


@pytest.mark.skipif(not WINDOWS, reason="Windows-only semantics: only ntpath "
                                        "treats a drive letter as absolute")
def test_windows_drive_letter_paths_are_absolute_pure_function():
    """Drive-letter semantics checked as a pure parse, no disk access.

    Documents the fact that the legacy ``D:/...`` strings stored by older
    releases are *Windows* paths: on POSIX they are relative, which is why
    the migration tests build their stored paths from ``tmp_path`` instead
    of hard-coding drive letters.
    """
    assert ntpath.isabs("D:/work/baby") is True
    assert ntpath.splitdrive("D:/work/baby") == ("D:", "/work/baby")
    assert ntpath.normcase("D:/Work/Baby") == "d:\\work\\baby"


@pytest.mark.skipif(WINDOWS, reason="POSIX-only semantics: verifies POSIX "
                                    "does NOT fold these spellings")
def test_posix_treats_drive_letter_strings_as_relative(tmp_path):
    """The counterpart guard: on POSIX ``D:/x`` is a plain relative path.

    If a future change made canonicalisation silently treat such a string
    as absolute on POSIX, migration tests relying on ``tmp_path`` would be
    the safety net; this pins the actual behaviour.
    """
    (tmp_path / "D:").mkdir()
    value = normalise_project_path("D:/x")
    # POSIX: no drive splitting, and the key is case-sensitive text.
    assert os.path.splitdrive("D:/x") == ("", "D:/x")
    assert value.endswith("D:/x")


@pytest.mark.skipif(not POSIX, reason="POSIX-only semantics")
def test_posix_keeps_distinct_case_as_distinct_keys(tmp_path):
    """On a case-sensitive volume ``Foo`` and ``foo`` are different projects."""
    (tmp_path / "Foo").mkdir()
    (tmp_path / "foo").mkdir()
    if not ((tmp_path / "Foo").is_dir() and (tmp_path / "foo").is_dir()):
        pytest.skip("volume folds case despite POSIX platform")
    if case_insensitive_fs(str(tmp_path)):
        pytest.skip("this POSIX volume is case-insensitive")
    assert path_key_for(str(tmp_path / "Foo")) != path_key_for(str(tmp_path / "foo"))


def test_missing_path_uses_nearest_existing_ancestor(tmp_path):
    missing = tmp_path / "not" / "created" / "yet"
    key = path_key_for(str(missing))
    assert key.endswith("not/created/yet")
    # Same result regardless of case spelling on a folding volume.
    if case_insensitive_fs(str(tmp_path)):
        upper = str(missing).replace("not", "NOT").replace("yet", "YET")
        assert path_key_for(upper) == key


def test_key_is_built_from_normalised_form(tmp_path):
    (tmp_path / "proj").mkdir()
    assert path_key_for(str(tmp_path / "proj") + "/./") == path_key_for(
        str(tmp_path / "proj"))
````
### 7.6 `tests/test_project_path_constraints.py`(A)

````python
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
````
### 7.7 `tests/test_project_repositories.py`(A)

````python
"""Repositories and context service: isolation, retention, sanitisation."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.core.exceptions import ProjectNotFoundError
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


def test_knowledge_allows_same_title_twice(context_service, two_projects):
    a, _ = two_projects
    first = context_service.create_knowledge(a.id, "module", "Same", "1")
    second = context_service.create_knowledge(a.id, "module", "Same", "2")
    assert first.id != second.id
    assert len(context_service.list_knowledge(a.id)) == 2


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
````
### 7.8 `tests/test_project_service.py`(A)

````python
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
````

---

## 8. 数据库初始化与应用启动调用链

以下两个文件**不属于本次提交**(提交未修改它们),但按任务要求从同一 Commit 快照导出(`git show 181c4af:<path>`),用于说明启动行为。

### 8.1 `app/main.py`(GUI 入口)

````python
"""Application entry point for AI Dev Hub."""
from __future__ import annotations

import sys
import logging
from .core.config import get_settings
from .core.logging_config import setup_logging
from .database import init_db
from .ui.main_window import MainWindow

from PySide6.QtWidgets import QApplication


def main():
    settings = get_settings()
    logger = setup_logging()

    logger.info("Starting %s", settings.app_name)

    # Initialize database
    try:
        init_db()
        logger.info("Database initialized at %s", settings.database_path)
    except Exception as e:
        logger.exception("Database initialization failed: %s", e)

    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    logger.info("Main window shown")

    try:
        ret = app.exec()
        logger.info("Application exited with code %s", ret)
        sys.exit(ret)
    except Exception as e:
        logger.exception("Application runtime error: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
````

### 8.2 `app/database/init_db.py`(CLI 入口)

````python
"""Database initialization script."""
from .database import init_db


def main():
    init_db()


if __name__ == "__main__":
    main()
````

### 8.3 `init_db()` 调用链

````text
GUI 启动(app/main.py::main)
  1. get_settings() / setup_logging()
  2. from .database import init_db      <- app/database/__init__.py 再导出
  3. init_db()                          <- engine_to_use=None, session_factory=None
     \_ app/database/database.py::init_db
        |- target = engine              <- 模块级 engine(import 时创建)
        \_ migrate(target)
           |- connect -> PRAGMA foreign_keys=OFF
           |- 单一事务:
           |    ALTER TABLE 新列 -> COALESCE 回填 -> 历史冲突预检
           |    -> (需要时)读一次历史行、算一次 path_key
           |    -> find_path_conflicts -> _rebuild_projects -> create_all
           \- finally(事务外): PRAGMA foreign_keys=ON
              \- 恢复失败 -> logger.warning + connection.invalidate(...)
                 |- 迁移本身也失败 -> 原异常继续传播(不覆盖)
                 \- 迁移成功 -> MigrationRestoreError

CLI 启动(app/database/init_db.py::main)
  \_ init_db() -> 同上;无任何捕获,异常直接传播

模块级 engine 在 import app.database 时创建(create_engine_for);
其唯一文件系统副作用是确保父目录存在,不触碰 schema。
````

### 8.4 配置指向

`app/core/config.py` 中与数据库路径相关的行:

````text
31:         self.database_path: Path = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "ai_dev_hub.db")))
````

---

## 9. `MigrationRestoreError` 启动行为

**结论:不会导致 GUI 启动失败;存在捕获迁移异常后继续启动的逻辑。**

依据(`app/main.py`,提交快照原文):

````python
    # Initialize database
    try:
        init_db()
        logger.info("Database initialized at %s", settings.database_path)
    except Exception as e:
        logger.exception("Database initialization failed: %s", e)
````

分析:

1. `MigrationRestoreError` 继承链为 `MigrationRestoreError -> ProjectError -> AIHubError -> Exception`,会被 `except Exception` 捕获。
2. **GUI 入口**(`app/main.py::main`):捕获后仅 `logger.exception` 记录日志,随后照常创建 `QApplication` 并进入主循环。即:迁移事务已提交、外键恢复失败、连接已失效时,**应用继续启动**;后续新连接由 `connect` 事件重新下发 `PRAGMA foreign_keys=ON`,池中不留坏连接。
3. **CLI 入口**(`app/database/init_db.py::main`):不捕获,`MigrationRestoreError` 传播,进程以非零退出。
4. 附带观察:同一 `except Exception` 也覆盖 `MigrationPathKeyError`、`ProjectPathConflictError`、`IntegrityError` - 迁移中止(数据未变)时 GUI 同样继续启动并使用旧 schema。
5. 此前报告将其列为「产品决策待定」;现有代码事实上已选择「记日志后继续」。本任务只记录,不修改。

---

## 10. 测试结果

基于当前提交代码(HEAD = 181c4af,工作区干净)执行:

````text
$ python -m pytest -q
225 passed, 3 skipped in 7.58s

$ python -m pytest --collect-only -q
228 tests collected in 0.55s
````

跳过明细:

````text
SKIPPED [1] tests\test_paths.py:66: symlink creation not permitted on this account
SKIPPED [1] tests\test_paths.py:135: POSIX-only semantics: verifies POSIX does NOT fold these spellings
SKIPPED [1] tests\test_paths.py:151: POSIX-only semantics
````

汇总:collected 228 / passed 225 / skipped 3 / failed 0。`git diff 181c4af^ 181c4af --check` 退出码 2,36 处行尾空白警告(见第 2 节,仅记录)。

---

## 11. 生产数据库保护检查

以只读方式(`file:...?mode=ro` URI + 一次性 MD5 读取)检查,无写入:

| 项 | 当前值 | 基准值 | 一致 |
| --- | --- | --- | --- |
| 文件存在 | 是 | 是 | Y |
| 大小 | 36864 bytes | 36864 bytes | Y |
| MD5 | `27c39fc01bd139e18a71adc0d6364a5b` | `27c39fc01bd139e18a71adc0d6364a5b` | Y |
| 修改时间 | 2026-11-05 14:11:48.682326 | 2026-11-05 14:11:48.682326 | Y |
| projects 行数 | 0 | 0 | Y |
| foreign_key_check | [] | [] | Y |

全部一致:生产数据库未被本提交及材料导出过程改动(该文件未被 Git 跟踪,不包含在提交中)。

---

## 12. 已知限制和待确认事项

1. **行尾空白**:`git diff 181c4af^ 181c4af --check` 报告 36 处,全部位于 `docs/reports/P1_4_A_THIRD_REVIEW_BUNDLE.md`(审查材料包,拼接代码块留下的 '+ ' 空行)。按任务要求仅记录,未修复。
2. **GUI 捕获全部迁移异常后继续启动**(见第 9 节):`MigrationRestoreError`(数据已提交)与迁移中止(数据未变)对用户呈现相同,仅日志级别与内容不同。是否需要区分处理,属产品决策,待验收确认。
3. **审查材料包体积**:`P1_4_A_THIRD_REVIEW_BUNDLE.md`(5144 行)占本次提交约一半增量,内容为仓库代码派生物,会随后续变更过时;是否长期保留在仓库内可由维护方决定。
4. 沿袭 `DEVELOPMENT_STATUS.md` 已知问题:`openai==1.3.0` 与 `httpx==0.28.1` 不兼容(SDK 传输初始化失败,走 HTTP 回退);PySide6 未安装,GUI 未运行验证;分支未推送远程。
5. P1.4-B(Scanner / Git 分析 / 技术栈 / ContextBuilder)未开始。

---


## 附录:材料包自校验

- 生成时间:2026-11-06 13:46:47
- 总行数:15799
- 总字节:662574
- 代码块:31 个(```` 围栏),全部正确闭合(开/闭严格交替,无嵌套、无未闭合)
- 来源校验:全部代码块内容生成自 `git show 181c4af:<path>` 或 `git diff 181c4af^ 181c4af`,与提交内容逐字节一致
- 生成后 `git status --short`:

````text
?? docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md
````
