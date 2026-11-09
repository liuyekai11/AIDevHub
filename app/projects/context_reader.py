"""Project Context Reader: read a project's stored data and build its context.

P1.4-B5. The reader is the one entry point upper layers call to obtain a
:class:`~app.projects.project_context.ProjectContext` for a project id. It
does the data work — one short, read-only database session and the existing
repositories' ``project_id``-scoped queries — and hands the loaded records to
:class:`~app.projects.context_builder.ContextBuilder`, which stays the only
place that assembles and budgets a context. Nothing is re-implemented here.

It never scans the filesystem, runs Git, re-detects stacks, calls a provider,
or writes anything. A missing source (no profile, no knowledge, no Git
snapshot, no scan, no stack detection) is a normal state reported in
:class:`ContextReadResult`, not a failure; only a missing *project* raises.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, sessionmaker

from ..core.exceptions import ProjectError, ProjectNotFoundError
from ..database import database as db
from ..database.models import utcnow
from .context import GitSnapshotRecord, ProfileRecord, ProjectRecord
from .context_builder import (
    ContextBudget,
    ContextBuilder,
    ContextBuilderInputError,
)
from .project_context import KNOWLEDGE_PARTIAL, ProjectContext
from .repositories import (
    GitSnapshotRepository,
    KnowledgeRepository,
    ProfileRepository,
    ProjectRepository,
)

logger = logging.getLogger(__name__)

#: Bumped whenever the reading rules or the status vocabulary change.
CONTEXT_READER_VERSION = "1.0"

SOURCE_PROJECT = "project"
SOURCE_PROFILE = "profile"
SOURCE_KNOWLEDGE = "knowledge"
SOURCE_GIT = "git"
SOURCE_STRUCTURE = "structure"
SOURCE_STACK = "stack"

#: Every optional source, in its fixed reporting order.
_OPTIONAL_SOURCES: Tuple[str, ...] = (
    SOURCE_PROFILE, SOURCE_KNOWLEDGE, SOURCE_GIT, SOURCE_STRUCTURE,
    SOURCE_STACK,
)
_ALL_SOURCES: Tuple[str, ...] = (SOURCE_PROJECT,) + _OPTIONAL_SOURCES

# Per-source states.
#: The store has (loadable) data for the source.
SOURCE_READ = "read"
#: The project has never produced this source (no scan, no stack detection).
SOURCE_NOT_COLLECTED = "not_collected"
#: The store holds no record of this source at all.
SOURCE_ABSENT = "absent"
#: A record exists but part of it could not be used; the rest was.
SOURCE_INVALID = "invalid"
#: Querying the source raised; the rest of the context is still returned.
SOURCE_FAILED = "failed"
#: The caller asked the reader to leave this source out.
SOURCE_SKIPPED = "skipped"

#: Overall completeness. ``no_data`` means the project exists but none of the
#: optional sources was ever collected — not a read failure.
COMPLETE = "complete"
PARTIAL = "partial"
NO_DATA = "no_data"

#: Sentinel for "the caller excluded this source" (distinct from ``None``).
_SKIPPED: Any = object()

#: Key in the source map meaning "the build had to shorten user knowledge".
#: It is not a source, so it never appears in ``ContextReadResult.sources``.
_TRIMMED = "trimmed"

#: Key under which :class:`_ReadState` records that the session is unusable
#: (SQLAlchemy leaves a session unusable once a statement raises).
_DATABASE = "database"


@dataclass(frozen=True)
class ContextReadOptions:
    """Which optional sources to read. Defaults: read everything.

    ``budget=None`` means "use the builder's own default budget"; a
    :class:`ContextBudget` passed here is forwarded unchanged, and it is
    carried in the result so a stored result can be restored identically.
    ``git_snapshot_id`` pins one snapshot of the project instead of choosing
    the newest valid one.
    """

    include_knowledge: bool = True
    include_git: bool = True
    budget: Optional[ContextBudget] = None
    git_snapshot_id: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "include_knowledge": self.include_knowledge,
            "include_git": self.include_git,
            "budget": self.budget.to_dict() if self.budget else None,
            "git_snapshot_id": self.git_snapshot_id,
        }


@dataclass(frozen=True)
class ContextReadResult:
    """One context plus the read status upper layers act on.

    ``context`` is a normal B4 :class:`ProjectContext` — same structure, same
    ``knowledge_completeness``. The status fields add what B4 cannot know:
    which sources were read, which were never collected, which are absent
    and which could not be used. Both :attr:`status` and
    :attr:`completeness` are stable, serialisable values.
    """

    project_id: int
    context: ProjectContext
    status: str
    completeness: str
    missing_sources: Tuple[str, ...]
    sources: Dict[str, str]
    warnings: Tuple[str, ...]
    read_at: datetime
    reader_version: str = CONTEXT_READER_VERSION
    options: ContextReadOptions = field(default_factory=ContextReadOptions)

    # Convenience predicates -------------------------------------------
    @property
    def is_complete(self) -> bool:
        return self.completeness == COMPLETE

    @property
    def project(self) -> Any:
        """The context's project section (the record itself is not kept)."""
        return self.context.project

    @property
    def knowledge_completeness(self) -> str:
        """B4's flag, forwarded — never recomputed here."""
        return self.context.knowledge_completeness

    @property
    def knowledge_is_partial(self) -> bool:
        return self.context.knowledge_completeness == KNOWLEDGE_PARTIAL

    def status_of(self, source: str) -> Optional[str]:
        return self.sources.get(source)

    def has_source(self, source: str) -> bool:
        return self.sources.get(source) == SOURCE_READ

    # Serialisation -----------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "context": self.context.to_dict(),
            "status": self.status,
            "completeness": self.completeness,
            "missing_sources": list(self.missing_sources),
            "sources": dict(self.sources),
            "warnings": list(self.warnings),
            "read_at": self.read_at.isoformat(),
            "reader_version": self.reader_version,
            "options": self.options.to_dict(),
        }

    def to_json(self, *, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False,
                          sort_keys=True, indent=indent)

    @classmethod
    def from_dict(cls, data: Any) -> "ContextReadResult":
        if not isinstance(data, dict):
            raise ValueError("context read result must be a JSON object")
        context = ProjectContext.from_dict(data.get("context"))
        sources = data.get("sources")
        options_raw = data.get("options")
        if not isinstance(options_raw, dict):
            options_raw = {}
        budget_raw = options_raw.get("budget")
        budget = (ContextBudget(max_chars=budget_raw.get("max_chars"),
                                hard_max_chars=budget_raw.get("hard_max_chars"))
                  if isinstance(budget_raw, dict) else None)
        missing = data.get("missing_sources")
        return cls(
            project_id=int(data["project_id"]),
            context=context,
            status=str(data.get("status") or ""),
            completeness=str(data.get("completeness") or ""),
            missing_sources=tuple(str(item) for item in
                                  (missing if isinstance(missing, list)
                                   else [])),
            sources={str(k): str(v) for k, v in sources.items()
                     if isinstance(v, str)} if isinstance(sources, dict)
            else {},
            warnings=tuple(str(item) for item in
                           (data.get("warnings") or [])
                           if isinstance(item, str)),
            read_at=_parse_iso(data.get("read_at")),
            reader_version=str(data.get("reader_version")
                               or CONTEXT_READER_VERSION),
            options=ContextReadOptions(
                include_knowledge=options_raw.get("include_knowledge")
                is not False,
                include_git=options_raw.get("include_git") is not False,
                budget=budget,
                git_snapshot_id=_opt_int(options_raw.get("git_snapshot_id"))),
        )

    @classmethod
    def from_json(cls, text: Any) -> "ContextReadResult":
        if not isinstance(text, str):
            raise ValueError("context read result JSON must be a string")
        try:
            return cls.from_dict(json.loads(text))
        except ValueError as error:
            raise ValueError(
                f"context read result JSON is invalid: {error}") from error


class ProjectContextReader:
    """Read one project's stored data and build its :class:`ProjectContext`.

    Uses ``session_factory`` the way the services do: one short session per
    read, closed afterwards; the read's transaction is always rolled back,
    never committed, because the reader only reads. A caller may pass a live
    ``session`` instead — the reader then never commits, rolls back or closes
    it, leaving the caller's transaction and lifetime untouched.
    """

    def __init__(self,
                 session_factory: Optional[sessionmaker] = None,
                 *, builder: Optional[ContextBuilder] = None,
                 default_budget: Optional[ContextBudget] = None) -> None:
        self._session_factory = session_factory or db.SessionLocal
        self._builder = builder or ContextBuilder()
        self._default_budget = default_budget

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def read(self, project_id: int, *,
             include_knowledge: bool = True,
             include_git: bool = True,
             budget: Optional[ContextBudget] = None,
             git_snapshot_id: Optional[int] = None,
             session: Optional[Session] = None,
             read_at: Optional[datetime] = None) -> ContextReadResult:
        """Load the project and build its context.

        Raises :class:`ProjectNotFoundError` when the project does not exist,
        when its rows cannot be read at all (the database is unusable), or
        when a pinned ``git_snapshot_id`` is not a snapshot of this project.
        Every other problem degrades the result instead of raising.
        """
        stamped = _opt_int(project_id)
        if stamped is None:
            raise ProjectNotFoundError(
                f"project {project_id!r} does not exist")
        options = ContextReadOptions(
            include_knowledge=bool(include_knowledge),
            include_git=bool(include_git),
            budget=budget,
            git_snapshot_id=_opt_int(git_snapshot_id))
        stamp = read_at or utcnow()
        if session is not None:
            return self._read_in(session, stamped, options, stamp)
        own = self._session_factory()
        try:
            return self._read_in(own, stamped, options, stamp)
        finally:
            # Read-only: the transaction opened by the first statement is
            # rolled back (not committed), then the session is returned.
            try:
                own.rollback()
            finally:
                own.close()

    # ------------------------------------------------------------------
    # Read flow
    # ------------------------------------------------------------------
    def _read_in(self, session: Session, project_id: int,
                 options: ContextReadOptions,
                 read_at: datetime) -> ContextReadResult:
        project = _project(session, project_id)
        state = _ReadState(project_id)
        loaded = _load(session, project_id, options, state)
        base = _classify(loaded, options, state)
        budget = options.budget if options.budget is not None \
            else self._default_budget
        context = self._build(project, loaded, base, budget, state)
        status = _final_status(base, context)
        return ContextReadResult(
            project_id=project_id,
            context=context,
            status=status.sources[SOURCE_PROJECT],
            completeness=status.completeness,
            missing_sources=status.missing,
            sources=dict(status.sources),
            warnings=tuple(status.warnings),
            read_at=read_at,
            options=options,
        )

    def _build(self, project: ProjectRecord, loaded: "_LoadedRecords",
               base: "_ReadStatus", budget: Optional[ContextBudget],
               state: "_ReadState") -> ProjectContext:
        """Hand the loaded records to B4's builder — never re-implement it."""
        profile = loaded.profile
        if base.sources.get(SOURCE_PROFILE) == SOURCE_INVALID:
            # Unusable columns are handed over as absent so the builder does
            # not report the same damage twice; the ``read:`` warnings in the
            # result carry that information instead.
            profile = _blank_profile(profile)
        try:
            return self._builder.build(project, profile, loaded.knowledge,
                                       loaded.git, budget=budget)
        except ContextBuilderInputError as error:
            state.errors["build"] = _describe(error)
            raise ProjectError(
                f"project {state.project_id} has no usable record: "
                f"{error}") from error
        except (ValueError, TypeError) as error:
            state.errors["build"] = _describe(error)
            logger.warning("context build failed for project %s: %s",
                           state.project_id, error)
            raise ProjectError(
                f"building the context of project {state.project_id} "
                f"failed: {error}") from error


# ----------------------------------------------------------------------
# Loading (read-only, project-scoped, tolerant)
# ----------------------------------------------------------------------
@dataclass
class _ReadState:
    """Failure bookkeeping for one read."""

    project_id: int
    errors: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _LoadedRecords:
    profile: Any = None
    knowledge: Any = None
    git: Any = None


def _project(session: Session, project_id: int) -> ProjectRecord:
    """The project row, or the standard "does not exist" error.

    A query failure means there is no project to return, so it is reported
    with the exception type upper layers already handle, chained from the
    database error so the cause stays in the traceback.
    """
    try:
        project = ProjectRepository(session).get(project_id)
    except ProjectError:
        raise
    except Exception as error:  # noqa: BLE001 - surfaced as the known error
        raise ProjectNotFoundError(
            f"project {project_id} could not be read: {_describe(error)}"
        ) from error
    if project is None:
        raise ProjectNotFoundError(f"project {project_id} does not exist")
    return project


def _load(session: Session, project_id: int, options: ContextReadOptions,
          state: _ReadState) -> _LoadedRecords:
    return _LoadedRecords(
        profile=_query(state, SOURCE_PROFILE,
                       lambda: ProfileRepository(session).get_by_project(
                           project_id)),
        knowledge=_query(state, SOURCE_KNOWLEDGE,
                         lambda: KnowledgeRepository(session).list_by_project(
                             project_id)) if options.include_knowledge
        else _SKIPPED,
        git=_query(state, SOURCE_GIT,
                   lambda: _newest_valid_snapshot(session, project_id,
                                                  options.git_snapshot_id))
        if options.include_git else _SKIPPED,
    )


def _query(state: _ReadState, source: str, query: Callable[[], Any]) -> Any:
    """Run one scoped query; a failure degrades that source only.

    A database failure is *not* treated as "the row is absent": it is
    recorded and returned as ``None`` with the reason kept in ``state``, so
    the caller can report the source as ``failed``. No further queries are
    attempted after a failure — SQLAlchemy leaves a session unusable once a
    statement raises — those sources are recorded as not attempted.
    """
    if state.errors.get(_DATABASE) is not None:
        state.errors[source] = "not attempted: " + state.errors[_DATABASE]
        return None
    try:
        return query()
    except ProjectNotFoundError:
        raise
    except Exception as error:  # noqa: BLE001 - degrade, never crash
        state.errors[source] = _describe(error)
        state.errors[_DATABASE] = _describe(error)
        logger.warning("reading %s of project %s failed: %s", source,
                       state.project_id, error)
        return None


def _newest_valid_snapshot(session: Session, project_id: int,
                           snapshot_id: Optional[int]
                           ) -> Optional[GitSnapshotRecord]:
    """The newest usable snapshot, or the pinned one.

    "Newest" follows the repository's documented order (``captured_at``
    descending, ``id`` descending) — never an arbitrary first row. A row
    whose stored status text no longer parses is skipped in favour of the
    next one; a pinned id is returned as asked (an unknown id raises from
    the repository — a caller error, not a degraded source).
    """
    repository = GitSnapshotRepository(session)
    if snapshot_id is not None:
        return repository.get(project_id, snapshot_id)
    for snapshot in repository.list_by_project(project_id):
        if _status_summary_usable(snapshot.status_summary):
            return snapshot
    return None


def _status_summary_usable(raw: Any) -> bool:
    if raw is None or isinstance(raw, dict):
        return True
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        return isinstance(json.loads(raw), dict)
    except ValueError:
        return False


def _blank_profile(profile: Any) -> Optional[ProfileRecord]:
    """The profile with unusable columns dropped; readable ones survive."""
    if not isinstance(profile, ProfileRecord):
        return None
    stack = profile.detected_stack
    summary = profile.structure_summary
    metadata = profile.metadata
    return ProfileRecord(
        id=profile.id, project_id=profile.project_id,
        detected_stack=None if isinstance(stack, str) else stack,
        structure_summary=None if isinstance(summary, str) else summary,
        metadata=None if isinstance(metadata, str) else metadata,
        created_at=profile.created_at, updated_at=profile.updated_at)


# ----------------------------------------------------------------------
# Classification
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class _ReadStatus:
    sources: Dict[str, str]
    missing: Tuple[str, ...]
    completeness: str
    warnings: Tuple[str, ...]


def _raw(value: Any) -> bool:
    """The repository surfaces unparsable JSON as its raw text."""
    return isinstance(value, str)


def _profile_state(profile: Any, state: _ReadState) -> str:
    if state.errors.get(SOURCE_PROFILE) is not None:
        return SOURCE_FAILED
    if profile is None:
        return SOURCE_ABSENT
    if not isinstance(profile, ProfileRecord):
        return SOURCE_INVALID
    stack, summary = profile.detected_stack, profile.structure_summary
    if _raw(stack) or _raw(summary) or _raw(profile.metadata):
        return SOURCE_INVALID
    return SOURCE_READ


def _structure_state(profile: Any, state: _ReadState) -> str:
    if state.errors.get(SOURCE_PROFILE) is not None:
        return SOURCE_FAILED
    if not isinstance(profile, ProfileRecord):
        return SOURCE_ABSENT
    summary = profile.structure_summary
    if summary is None:
        return SOURCE_NOT_COLLECTED
    return SOURCE_INVALID if _raw(summary) or not isinstance(summary, dict) \
        else SOURCE_READ


def _stack_state(profile: Any, state: _ReadState) -> str:
    if state.errors.get(SOURCE_PROFILE) is not None:
        return SOURCE_FAILED
    if not isinstance(profile, ProfileRecord):
        return SOURCE_NOT_COLLECTED
    stack = profile.detected_stack
    if stack is None or (isinstance(stack, list) and not stack):
        return SOURCE_NOT_COLLECTED
    if _raw(stack) or not isinstance(stack, (list, dict)):
        return SOURCE_INVALID
    return SOURCE_READ


def _knowledge_state(knowledge: Any, state: _ReadState) -> str:
    if knowledge is _SKIPPED:
        return SOURCE_SKIPPED
    if state.errors.get(SOURCE_KNOWLEDGE) is not None:
        return SOURCE_FAILED
    if knowledge is None:
        return SOURCE_ABSENT
    if not isinstance(knowledge, list):
        return SOURCE_INVALID
    if not knowledge:
        return SOURCE_ABSENT
    if all(_entry_unusable(item) for item in knowledge):
        return SOURCE_INVALID
    return SOURCE_READ



def _entry_unusable(entry: Any) -> bool:
    to_dict = getattr(entry, "to_dict", None)
    if callable(to_dict):
        try:
            data = to_dict()
        except Exception:  # noqa: BLE001 - a bad record is a broken record
            return True
        return not (isinstance(data, dict) and isinstance(data.get("id"), int))
    return not isinstance(_field(entry, "id"), int)


def _field(record: Any, name: str) -> Any:
    getter = getattr(record, "to_dict", None)
    if callable(getter):
        try:
            return getter().get(name)
        except Exception:  # noqa: BLE001 - unreadable record
            return None
    return getattr(record, name, None)


def _git_state(git: Any, state: _ReadState) -> str:
    if git is _SKIPPED:
        return SOURCE_SKIPPED
    if state.errors.get(SOURCE_GIT) is not None:
        return SOURCE_FAILED
    if git is None:
        return SOURCE_ABSENT
    if not isinstance(git, GitSnapshotRecord):
        return SOURCE_INVALID
    return SOURCE_READ if _status_summary_usable(git.status_summary) \
        else SOURCE_INVALID


def _classify(loaded: _LoadedRecords, options: ContextReadOptions,
              state: _ReadState) -> _ReadStatus:
    """Per-source state from what was loaded, before the build runs."""
    sources: Dict[str, str] = {SOURCE_PROJECT: SOURCE_READ}
    sources[SOURCE_PROFILE] = _profile_state(loaded.profile, state)
    sources[SOURCE_STRUCTURE] = _structure_state(loaded.profile, state)
    sources[SOURCE_STACK] = _stack_state(loaded.profile, state)
    if not options.include_knowledge:
        sources[SOURCE_KNOWLEDGE] = SOURCE_SKIPPED
    else:
        sources[SOURCE_KNOWLEDGE] = _knowledge_state(loaded.knowledge, state)
    if not options.include_git:
        sources[SOURCE_GIT] = SOURCE_SKIPPED
    else:
        sources[SOURCE_GIT] = _git_state(loaded.git, state)
    return _status_from(sources)


def _status_from(sources: Dict[str, str]) -> _ReadStatus:
    ordered = {source: sources.get(source, SOURCE_ABSENT)
               for source in _ALL_SOURCES}
    return _ReadStatus(
        sources=ordered,
        missing=tuple(source for source in _OPTIONAL_SOURCES
                      if ordered[source] in (SOURCE_ABSENT,
                                             SOURCE_NOT_COLLECTED)),
        completeness=_completeness_for(ordered),
        warnings=tuple(_source_warnings(ordered)))


def _completeness_for(sources: Dict[str, str]) -> str:
    """``complete`` only when every source was read and nothing was dropped.

    Knowledge shortened by the budget keeps a ``read`` source but is not a
    complete read, so the status says ``partial`` — B4's own
    ``knowledge_completeness`` is never altered to say it.
    """
    states = [sources.get(source) for source in _OPTIONAL_SOURCES]
    if all(state == SOURCE_READ for state in states) \
            and not sources.get(_TRIMMED):
        return COMPLETE
    if all(state in (SOURCE_ABSENT, SOURCE_NOT_COLLECTED) for state in states):
        return NO_DATA
    return PARTIAL


_LABELS = {
    SOURCE_PROFILE: "project profile",
    SOURCE_KNOWLEDGE: "knowledge",
    SOURCE_GIT: "git snapshot",
    SOURCE_STRUCTURE: "structure summary",
    SOURCE_STACK: "detected stack",
}


def _source_warnings(sources: Dict[str, str]) -> List[str]:
    warnings: List[str] = []
    for source in _OPTIONAL_SOURCES:
        state = sources.get(source)
        label = _LABELS[source]
        if state == SOURCE_ABSENT:
            warnings.append(f"read: {label} is not stored")
        elif state == SOURCE_NOT_COLLECTED:
            warnings.append(f"read: {label} has not been collected")
        elif state == SOURCE_INVALID:
            warnings.append(f"read: {label} data is unusable")
        elif state == SOURCE_FAILED:
            warnings.append(f"read: {label} could not be queried")
    return warnings


def _final_status(base: _ReadStatus, context: ProjectContext) -> _ReadStatus:
    """Reconcile the pre-build classification with what the build reported.

    The builder is the authority on what it could use: a source it warned
    about is ``invalid`` even if the stored shape looked usable. A knowledge
    list it had to shorten stays ``read`` — B4's own
    ``knowledge_completeness`` (preserved untouched) says it is partial, and a
    ``read:`` note says so too. Warnings are ordered: read notes, then the
    knowledge note, then the builder's own messages.
    """
    sources = dict(base.sources)
    for source, prefix in ((SOURCE_PROFILE, "profile:"),
                           (SOURCE_KNOWLEDGE, "knowledge:"),
                           (SOURCE_GIT, "git:")):
        if sources.get(source) == SOURCE_READ and any(
                warning.startswith(prefix) for warning in context.warnings):
            sources[source] = SOURCE_INVALID
    notes: List[str] = []
    if context.knowledge_completeness == KNOWLEDGE_PARTIAL:
        sources[_TRIMMED] = True
        notes.append("read: knowledge was shortened to fit the budget "
                     "(knowledge_completeness=partial)")
    build = [warning for warning in context.warnings
             if not warning.startswith("read: ")]
    return _ReadStatus(
        sources={source: sources.get(source, SOURCE_ABSENT)
                 for source in _ALL_SOURCES},
        missing=tuple(source for source in _OPTIONAL_SOURCES
                      if sources.get(source) in (SOURCE_ABSENT,
                                                 SOURCE_NOT_COLLECTED)),
        completeness=_completeness_for(sources),
        warnings=tuple(_source_warnings(sources) + notes + build))


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def _opt_int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        else None


def _parse_iso(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return utcnow()


__all__ = [
    "COMPLETE",
    "CONTEXT_READER_VERSION",
    "ContextReadOptions",
    "ContextReadResult",
    "NO_DATA",
    "PARTIAL",
    "ProjectContextReader",
    "SOURCE_ABSENT",
    "SOURCE_FAILED",
    "SOURCE_INVALID",
    "SOURCE_NOT_COLLECTED",
    "SOURCE_READ",
    "SOURCE_SKIPPED",
]
