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
