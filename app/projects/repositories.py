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

from ..core.exceptions import (
    DuplicateProjectKnowledgeError,
    DuplicateProjectPathError,
    ProjectError,
    ProjectNotFoundError,
)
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
        try:
            self._session.flush()
        except IntegrityError as error:
            # P1.4-A: one entry per (project, type, title) — the database is
            # the final guard against a concurrent duplicate. Any other
            # integrity failure (a caller-created project_id) is re-raised
            # untouched.
            self._session.rollback()
            if "project_knowledge" not in str(error.orig):
                raise
            raise DuplicateProjectKnowledgeError(
                f"knowledge {knowledge_type!r} / {title!r} already exists "
                f"in project {project_id}") from error
        return _knowledge_record(row)

    def find(self, project_id: int, knowledge_type: str, title: str
             ) -> Optional[KnowledgeRecord]:
        """The entry with exactly this ``(project, type, title)``, if any."""
        row = self._session.scalars(select(ProjectKnowledge).where(
            ProjectKnowledge.project_id == project_id,
            ProjectKnowledge.knowledge_type == str(knowledge_type),
            ProjectKnowledge.title == title)).first()
        return _knowledge_record(row) if row is not None else None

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
        try:
            self._session.flush()
        except IntegrityError as error:
            # Renaming into an existing (project, type, title) is refused the
            # same way as creating a duplicate; other integrity failures are
            # re-raised untouched.
            self._session.rollback()
            if "project_knowledge" not in str(error.orig):
                raise
            raise DuplicateProjectKnowledgeError(
                f"knowledge {row.knowledge_type!r} / {row.title!r} already "
                f"exists in project {project_id}") from error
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
