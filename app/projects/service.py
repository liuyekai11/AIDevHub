"""Project lifecycle rules on top of the repositories.

``ProjectService`` owns business rules; repositories own SQL. Deletion is
archive-first: :meth:`archive` hides a project from the default listing while
keeping every record, :meth:`permanently_delete` requires an explicit
confirmation string and is the only path that removes child data.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from sqlalchemy import delete
from sqlalchemy.orm import sessionmaker, Session

from ..core.config import get_settings
from ..core.exceptions import (
    DuplicateProjectKnowledgeError,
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
from .adapter_base import TechStack
from .context import (
    GitSnapshotRecord, ProjectRecord, ProjectType, ScanRunRecord, ScanStatus,
)
from .git_analyzer import GitAnalyzer, GitInfo
from .registry import AdapterRegistry, default_registry
from .scanner import (
    ProjectScanner,
    SCANNER_VERSION,
    ScanBudget,
    ScanPathError,
    ScanResult,
)
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
    ScanRunRepository,
)


#: Adapter kind (``TechStack.kind``) → the project type it is stored as.
_PROJECT_TYPE_BY_KIND: Dict[str, ProjectType] = {
    "python": ProjectType.PYTHON,
    "unity": ProjectType.UNITY,
    "web": ProjectType.WEB,
}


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

        One entry per ``(type, title)`` in a project (design §4): the
        read-before-insert check gives the readable error, and the database
        unique constraint remains the final guard against a race — both
        surface as :class:`DuplicateProjectKnowledgeError`.
        """
        knowledge_type = str(knowledge_type or "")
        title = str(title or "")
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            repository = KnowledgeRepository(session)
            if repository.find(project_id, knowledge_type, title) is not None:
                raise DuplicateProjectKnowledgeError(
                    f"knowledge {knowledge_type!r} / {title!r} already exists "
                    f"in project {project_id}")
            return repository.create(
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
        """Update an entry; a rename into an existing title is refused.

        ``knowledge_type``/``title`` may also be given positionally by the
        GUI, which reaches the repository below like every other field.

        An unknown ``project_id`` raises :class:`ProjectNotFoundError` here
        exactly as the repository's own lookup would (the entry cannot belong
        to a project that does not exist), so addressing through a missing
        project never reports a duplicate instead.
        """
        knowledge_type = fields.get("knowledge_type")
        title = fields.get("title")
        with self.session() as session:
            repository = KnowledgeRepository(session)
            if knowledge_type is not None or title is not None:
                current = repository.get(project_id, entry_id)
                target = (current.knowledge_type if knowledge_type is None
                          else str(knowledge_type),
                          current.title if title is None else str(title))
                found = repository.find(project_id, *target)
                if found is not None and found.id != entry_id:
                    raise DuplicateProjectKnowledgeError(
                        f"knowledge {target[0]!r} / {target[1]!r} already "
                        f"exists in project {project_id}")
            return repository.update(project_id, entry_id, **fields)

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

    # Git analysis -----------------------------------------------------
    def refresh_git(self, project_id: int, *,
                    analyzer: Optional[GitAnalyzer] = None
                    ) -> Tuple[GitInfo, Optional[GitSnapshotRecord]]:
        """Analyse a project's Git repository and snapshot the result.

        The analyzer runs with no session held. A directory that is not a
        Git repository is a normal outcome, not an error: nothing is
        persisted and the returned :class:`GitInfo` carries
        ``is_repo=False`` with the reason. Snapshots are written only for a
        readable repository, through the existing
        :meth:`create_git_snapshot`, which sanitises the remote URL and
        prunes to the newest ten rows.
        """
        project = self._require_project(project_id)
        effective = analyzer or GitAnalyzer()
        info = effective.analyze(project.path)

        if not info.is_repo:
            self._raise_if_broken_repository(project.path, info)
            return info, None
        if info.git_available is False:
            return info, None
        if info.errors and info.commit_hash is None:
            # Readable repo but nothing usable was collected.
            return info, None

        summary_json = json.dumps(info.to_status_summary(),
                                  ensure_ascii=False, sort_keys=True)
        snapshot = self.create_git_snapshot(
            project_id,
            branch=info.branch,
            commit_hash=info.commit_hash,
            status_summary=summary_json,
            remote_url=info.remote_url)
        return info, snapshot

    # Project type -------------------------------------------------------
    def identify_project_type(self, project_id: int, *,
                              registry: Optional[AdapterRegistry] = None
                              ) -> Tuple[Optional[ProjectType], str]:
        """Recognise the project's type and backfill ``Project.project_type``.

        Explicitly triggered only — nothing calls this at start-up, at
        registration or from :meth:`detect_stack`; the caller asks for it.
        The adapters run read-only with no session held (the same pattern
        as :meth:`detect_stack`), and only on success is
        ``Project.project_type`` written, in its own short transaction.
        Nothing else is touched: not ``detected_stack`` / profile,
        Knowledge, Git snapshots or scan runs.

        Returns ``(project_type, source_path)``: the type stored (``None``
        when the project could not be recognised, in which case the
        existing type is kept) and the directory the project was found at.
        :class:`ProjectNotFoundError` is raised only for a missing project;
        a missing directory or an unreadable one is a recognition failure.
        """
        project = self._require_project(project_id)
        detector = registry if registry is not None else default_registry()
        result = detector.project_stack(project.path)
        if result is None:
            return None, project.path
        adapter, _verdict = result
        project_type = _PROJECT_TYPE_BY_KIND.get(getattr(adapter, "kind", None))
        if project_type is None:  # pragma: no cover - built-ins all map
            return None, project.path
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            ProjectRepository(session).update(
                project_id, project_type=project_type.value)
        return project_type, detector.module_root(adapter, project.path)

    # Stack detection --------------------------------------------------
    def detect_stack(self, project_id: int, *,
                     registry: Optional[AdapterRegistry] = None
                    ) -> Tuple[List[TechStack], List[str]]:
        """Detect the project's technology stacks and store them.

        The adapters run read-only, with no session held. The result (a list,
        empty when nothing was recognised) is written to
        ``ProjectProfile.detected_stack`` only; ``structure_summary`` and
        ``meta`` keep their values, and user Knowledge, the project row and
        ``project_type`` are never touched. An existing profile row is
        updated; a missing one is created with empty summary/meta, the same
        way :meth:`save_profile` would.

        Returns ``(stacks, errors)``. A directory that is missing or is not a
        directory produces an empty list and an error — not an exception;
        the project itself must exist, otherwise
        :class:`ProjectNotFoundError` is raised as usual.
        """
        project = self._require_project(project_id)
        detector = registry if registry is not None else default_registry()
        stacks, errors = detector.detect_with_errors(project.path)
        payload = TechStack.serialise(stacks)
        with self.session() as session:
            self._require(ProjectRepository(session), project_id)
            existing = ProfileRepository(session).get_by_project(project_id)
            if existing is None:
                ProfileRepository(session).save(
                    project_id, detected_stack=payload,
                    structure_summary=None, metadata=None)
            else:
                ProfileRepository(session).update(
                    project_id, detected_stack=payload)
        return stacks, errors

    @staticmethod
    def _raise_if_broken_repository(project_path: str,
                                    info: GitInfo) -> None:
        """Fail loudly when the project has a ``.git`` that Git cannot use.

        A directory without ``.git`` is simply "not a repository" and is
        reported as such. A directory *with* ``.git`` that Git rejects
        (corrupt metadata, broken config) is a real problem the caller must
        see, not something to mask as "no repository".
        """
        if info.git_available is False:
            if not any(".git" in error for error in info.errors):
                return
        marker = Path(project_path) / ".git"
        if marker.exists() and not info.is_repo:
            raise ProjectError(
                f"git repository at {project_path!r} is not readable: "
                + ("; ".join(info.errors) or "unknown git error"))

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

    # Scanning ---------------------------------------------------------
    def scan_project(self, project_id: int, *,
                     budget: Optional[ScanBudget] = None,
                     scanner: Optional[ProjectScanner] = None) -> ScanRunRecord:
        """Scan one registered project and persist the outcome.

        Orchestration order: load and validate the project, create the scan
        run in its own short transaction, run the filesystem scanner with no
        session held, then write statistics, the profile structure summary
        and ``last_scan_at`` each in their own transaction.

        * A scan that finished — with or without a budget truncation — ends
          as ``completed``/``truncated`` and updates ``last_scan_at``.
        * A scan whose root is unusable (missing, not a directory) ends as
          ``failed`` with the reason recorded; ``last_scan_at`` is untouched.
        * The profile's auto-generated ``structure_summary`` and scanner
          ``meta`` keys are the only profile columns written: the user's
          ``ProjectKnowledge`` lives in another table and
          ``detected_stack`` is never sent by this flow.
        """
        project = self._require_project(project_id)
        if project.is_archived:
            raise ProjectError(
                f"project {project_id} is archived and cannot be scanned")

        run = self.create_scan_run(project_id, ScanStatus.RUNNING.value)
        started_at = run.started_at or utcnow()

        effective_scanner = scanner or self._default_scanner(budget)
        try:
            scan = effective_scanner.scan(project.path)
        except ScanPathError as error:
            self.update_scan_run(
                project_id, run.id,
                status=ScanStatus.FAILED.value,
                error_message=str(error),
                started_at=started_at,
                finished_at=utcnow())
            raise ProjectError(
                f"scan of project {project_id} failed: {error}") from error
        except OSError as error:
            message = f"filesystem error during scan: {error}"
            self.update_scan_run(
                project_id, run.id,
                status=ScanStatus.FAILED.value,
                error_message=message,
                started_at=started_at,
                finished_at=utcnow())
            raise ProjectError(
                f"scan of project {project_id} failed: {error}") from error

        status = (ScanStatus.TRUNCATED.value if scan.truncated
                  else ScanStatus.COMPLETED.value)
        message = self._scan_error_message(scan)
        self.update_scan_run(
            project_id, run.id,
            status=status,
            files_scanned=scan.files_scanned,
            total_bytes=scan.total_bytes,
            truncated=scan.truncated,
            error_message=message,
            started_at=started_at,
            finished_at=utcnow())

        self._persist_profile_summary(project_id, run.id, scan)
        with self.session() as session:
            ProjectRepository(session).update(
                project_id, last_scan_at=utcnow())
        return self.get_scan_run(project_id, run.id)

    @staticmethod
    def _default_scanner(budget: Optional[ScanBudget]) -> ProjectScanner:
        if budget is not None:
            return ProjectScanner(budget=budget)
        settings = get_settings()
        return ProjectScanner(budget=ScanBudget(
            max_files=settings.scan_max_files,
            max_total_bytes=settings.scan_max_total_bytes,
            max_depth=settings.scan_max_depth,
            max_seconds=settings.scan_max_seconds,
        ))

    def _persist_profile_summary(self, project_id: int, run_id: int,
                                 scan: ScanResult) -> None:
        """Write the scanner-owned profile columns, preserving the rest.

        ``structure_summary`` is scanner-owned and always replaced. ``meta``
        is merged: existing non-scanner keys survive, ``scan_run_id`` and
        ``scanner_version`` are (re)set by this flow. ``detected_stack`` is
        never sent, so whatever a stack detector wrote stays as it is.
        """
        summary = scan.to_profile_summary()
        with self.session() as session:
            existing = ProfileRepository(session).get_by_project(project_id)
            if existing is None:
                ProfileRepository(session).save(
                    project_id,
                    structure_summary=summary,
                    metadata={"scan_run_id": run_id,
                              "scanner_version": SCANNER_VERSION})
                return
            merged_meta = dict(existing.metadata or {})
            merged_meta["scan_run_id"] = run_id
            merged_meta["scanner_version"] = SCANNER_VERSION
            ProfileRepository(session).update(
                project_id,
                structure_summary=summary,
                metadata=merged_meta)

    @staticmethod
    def _scan_error_message(scan: ScanResult) -> Optional[str]:
        if not scan.errors and not scan.truncated:
            return None
        parts: List[str] = []
        if scan.truncated:
            parts.append(f"scan truncated by {scan.budget_hit} budget")
        if scan.errors:
            shown = "; ".join(scan.errors[:10])
            more = len(scan.errors) - 10
            parts.append(f"{len(scan.errors)} error(s): {shown}"
                         + (f" ... (+{more} more)" if more > 0 else ""))
        return " | ".join(parts)

    # ------------------------------------------------------------------
    def _require_project(self, project_id: int) -> ProjectRecord:
        with self.session() as session:
            return self._require(ProjectRepository(session), project_id)

    @staticmethod
    def _require(repository: ProjectRepository,
                 project_id: int) -> ProjectRecord:
        project = repository.get(project_id)
        if project is None:
            raise ProjectNotFoundError(f"project {project_id} does not exist")
        return project


__all__ = ["ProjectContextService", "ProjectService"]
