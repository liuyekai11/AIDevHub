"""Project context object and its budgeted helper types (P1.4-B4).

:class:`ProjectContext` is the unified, JSON-ready view of one project that
the AI layer will consume. :mod:`app.projects.context_builder` assembles it
from data that has already been read; this module only defines shapes.

Every section is built from stored data. Nothing here reaches the database,
the filesystem, Git or a provider, and every list has a deterministic order
so two builds from the same input serialise to the same JSON text.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

#: Version of the ``ProjectContext`` layout. Bumping it signals a breaking
#: change for readers (B5 and later).
CONTEXT_SCHEMA_VERSION = "1.0"

#: Keys of the top-level object, in output order.
CONTEXT_FIELDS = (
    "schema_version",
    "project",
    "profile",
    "knowledge",
    "knowledge_completeness",
    "technical_stack",
    "git",
    "structure",
    "metadata",
    "warnings",
)

#: Marker that the only change to ``knowledge`` was budget trimming. It is
#: machine-readable so a consumer cannot mistake a partial list for the
#: complete one.
KNOWLEDGE_PARTIAL = "partial"
KNOWLEDGE_COMPLETE = "complete"


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


def _detached(value: Optional[datetime]) -> Optional[str]:
    """Freeze a datetime as ISO text so the context never aliases storage."""
    return _iso(value)


# ----------------------------------------------------------------------
# Sections
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ProjectBasicInfo:
    """Project row fields safe to hand to a model.

    ``path`` is the registered local path exactly as stored (smallest
    change to existing policy). There is no description field in the
    project schema, so it is reported as ``None`` rather than invented.
    """

    project_id: int
    name: str
    path: str
    project_type: str
    description: Optional[str] = None
    enabled: bool = True
    archived: bool = False
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    last_scan_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_id": self.project_id,
            "name": self.name,
            "path": self.path,
            "project_type": self.project_type,
            "description": self.description,
            "enabled": self.enabled,
            "archived": self.archived,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_scan_at": self.last_scan_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["ProjectBasicInfo"]:
        """Accept canonical form or a raw ``ProjectRecord`` field layout."""
        if not isinstance(data, dict):
            return None
        if data.get("project_id") is None and "id" in data:
            data = dict(data, project_id=data.get("id"))
        project_id, name, path = (data.get("project_id"), data.get("name"),
                                  data.get("path"))
        if not isinstance(project_id, int) or isinstance(project_id, bool) \
                or not isinstance(name, str) or not isinstance(path, str):
            return None
        created = data.get("created_at")
        archived = data.get("archived_at")
        return cls(
            project_id=project_id, name=name, path=path,
            project_type=str(data.get("project_type") or "unknown"),
            description=_opt(data.get("description")),
            enabled=data.get("enabled") is not False,
            archived=archived is not None,
            created_at=_str_or_iso(created),
            updated_at=_str_or_iso(data.get("updated_at")),
            last_scan_at=_str_or_iso(data.get("last_scan_at")),
        )


@dataclass
class ProfileSection:
    """Automatic profile data: structure summary and its metadata.

    Detected stacks are not duplicated here; they live in
    :attr:`ProjectContext.technical_stack`.
    """

    present: bool = False
    updated_at: Optional[str] = None
    structure_summary: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "present": self.present,
            "updated_at": self.updated_at,
            "structure_summary": self.structure_summary,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["ProfileSection"]:
        if not isinstance(data, dict):
            return None
        summary = data.get("structure_summary")
        metadata = data.get("metadata")
        return cls(
            present=data.get("present") is True,
            updated_at=_opt(data.get("updated_at")),
            structure_summary=summary if isinstance(summary, dict) else None,
            metadata=dict(metadata) if isinstance(metadata, dict) else {},
        )


@dataclass(frozen=True)
class KnowledgeEntry:
    """One user-maintained knowledge record, verbatim."""

    id: int
    knowledge_type: str
    title: str
    content: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "knowledge_type": self.knowledge_type,
            "title": self.title,
            "content": self.content,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["KnowledgeEntry"]:
        if not isinstance(data, dict):
            return None
        entry_id = data.get("id")
        if not isinstance(entry_id, int):
            return None
        return cls(
            id=entry_id,
            knowledge_type=str(data.get("knowledge_type") or ""),
            title=str(data.get("title") or ""),
            content=_opt(data.get("content")),
            created_at=_str_or_iso(data.get("created_at")),
            updated_at=_str_or_iso(data.get("updated_at")),
        )


@dataclass
class TechnicalStackEntry:
    """One technology stack as detected by B3, with its evidence."""

    kind: str
    name: str
    language: Optional[str]
    framework: Optional[str]
    package_manager: Optional[str]
    version: Optional[str]
    module: str
    evidence: Tuple[str, ...]
    tools: Tuple[str, ...]
    confidence: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "name": self.name,
            "language": self.language,
            "framework": self.framework,
            "package_manager": self.package_manager,
            "version": self.version,
            "module": self.module,
            "evidence": list(self.evidence),
            "tools": list(self.tools),
            "confidence": self.confidence,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["TechnicalStackEntry"]:
        if not isinstance(data, dict):
            return None
        kind, name = data.get("kind"), data.get("name")
        if not isinstance(kind, str) or not isinstance(name, str):
            return None
        try:
            confidence = round(float(data.get("confidence", 0.0)), 3)
        except (TypeError, ValueError):
            confidence = 0.0
        return cls(
            kind=kind, name=name,
            language=_opt(data.get("language")),
            framework=_opt(data.get("framework")),
            package_manager=_opt(data.get("package_manager")),
            version=_opt(data.get("version")),
            module=str(data.get("module") or ""),
            evidence=_str_tuple(data.get("evidence")),
            tools=_str_tuple(data.get("tools")),
            confidence=confidence,
        )


@dataclass
class GitSection:
    """State of the newest B2 Git snapshot.

    Only safe status fields are exposed. The remote URL is reduced to its
    host (or its label when no host is left) — never a full address, and
    never credentials, which :func:`sanitize_remote_url` already removed at
    write time.
    """

    present: bool = False
    snapshot_id: Optional[int] = None
    captured_at: Optional[str] = None
    branch: Optional[str] = None
    commit_hash: Optional[str] = None
    is_repo: Optional[bool] = None
    is_detached: Optional[bool] = None
    is_dirty: Optional[bool] = None
    modified: Optional[int] = None
    added: Optional[int] = None
    deleted: Optional[int] = None
    untracked: Optional[int] = None
    ahead: Optional[int] = None
    behind: Optional[int] = None
    upstream: Optional[str] = None
    remote_host: Optional[str] = None
    errors: Tuple[str, ...] = ()
    error_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "present": self.present,
            "snapshot_id": self.snapshot_id,
            "captured_at": self.captured_at,
            "branch": self.branch,
            "commit_hash": self.commit_hash,
            "is_repo": self.is_repo,
            "is_detached": self.is_detached,
            "is_dirty": self.is_dirty,
            "modified": self.modified,
            "added": self.added,
            "deleted": self.deleted,
            "untracked": self.untracked,
            "ahead": self.ahead,
            "behind": self.behind,
            "upstream": self.upstream,
            "remote_host": self.remote_host,
            "errors": list(self.errors),
            "error_count": self.error_count,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["GitSection"]:
        if not isinstance(data, dict):
            return None
        return cls(
            present=data.get("present") is True,
            snapshot_id=_opt_int(data.get("snapshot_id")),
            captured_at=_opt(data.get("captured_at")),
            branch=_opt(data.get("branch")),
            commit_hash=_opt(data.get("commit_hash")),
            is_repo=_opt_bool(data.get("is_repo")),
            is_detached=_opt_bool(data.get("is_detached")),
            is_dirty=_opt_bool(data.get("is_dirty")),
            modified=_opt_int(data.get("modified")),
            added=_opt_int(data.get("added")),
            deleted=_opt_int(data.get("deleted")),
            untracked=_opt_int(data.get("untracked")),
            ahead=_opt_int(data.get("ahead")),
            behind=_opt_int(data.get("behind")),
            upstream=_opt(data.get("upstream")),
            remote_host=_opt(data.get("remote_host")),
            errors=_str_tuple(data.get("errors")),
            error_count=int(data.get("error_count") or 0),
        )


@dataclass
class StructureSection:
    """B1 scan statistics, copied from the persisted structure summary."""

    available: bool = False
    scanner_version: Optional[str] = None
    files_scanned: Optional[int] = None
    total_bytes: Optional[int] = None
    directories_scanned: Optional[int] = None
    truncated: Optional[bool] = None
    budget_hit: Optional[str] = None
    category_counts: Dict[str, int] = field(default_factory=dict)
    extension_counts: Dict[str, int] = field(default_factory=dict)
    entry_files: Tuple[str, ...] = ()
    manifest_files: Tuple[str, ...] = ()
    error_count: int = 0
    #: Key files the scan took before its budget: path -> ``{"size", "mtime"}``.
    #: A file's existence is a fact the prompt may rely on; its size is not
    #: its content, and neither one proves what the file declares.
    key_files: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    #: Per-category file counts, ``code`` first (the scan's own order).
    category_coverage: Dict[str, int] = field(default_factory=dict)
    #: True when the code-first pass ran: the walk's budget stopped it and
    #: code below the stop was taken from directory listings instead.
    code_first: Optional[bool] = None
    #: True only when key files existed and the context budget's structure
    #: trim dropped them. An empty :attr:`key_files` then means "trimmed
    #: away", not "the scan collected none"; ``False`` says the scan really
    #: had no key files (or none were ever dropped).
    key_files_omitted: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "available": self.available,
            "scanner_version": self.scanner_version,
            "files_scanned": self.files_scanned,
            "total_bytes": self.total_bytes,
            "directories_scanned": self.directories_scanned,
            "truncated": self.truncated,
            "budget_hit": self.budget_hit,
            "category_counts": dict(self.category_counts),
            "extension_counts": dict(self.extension_counts),
            "entry_files": list(self.entry_files),
            "manifest_files": list(self.manifest_files),
            "error_count": self.error_count,
            "key_files": {path: dict(info)
                          for path, info in self.key_files.items()},
            "category_coverage": dict(self.category_coverage),
            "code_first": self.code_first,
            "key_files_omitted": self.key_files_omitted,
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["StructureSection"]:
        if not isinstance(data, dict):
            return None
        return cls(
            available=data.get("available") is True,
            scanner_version=_opt(data.get("scanner_version")),
            files_scanned=_opt_int(data.get("files_scanned")),
            total_bytes=_opt_int(data.get("total_bytes")),
            directories_scanned=_opt_int(data.get("directories_scanned")),
            truncated=_opt_bool(data.get("truncated")),
            budget_hit=_opt(data.get("budget_hit")),
            category_counts=_int_dict(data.get("category_counts")),
            extension_counts=_int_dict(data.get("extension_counts")),
            entry_files=_str_tuple(data.get("entry_files")),
            manifest_files=_str_tuple(data.get("manifest_files")),
            error_count=int(data.get("error_count") or 0),
            key_files=_key_file_dict(data.get("key_files")),
            category_coverage=_int_dict(data.get("category_coverage")),
            code_first=_opt_bool(data.get("code_first")),
            key_files_omitted=data.get("key_files_omitted") is True,
        )


@dataclass
class ContextMetadata:
    """Provenance and budget bookkeeping for the whole context.

    Not frozen: the builder rewrites :attr:`budget` after trimming and a
    rebuild may narrow the optional provenance fields, so a context can be
    re-budgeted without re-assembling it.
    """

    builder_version: str = ""
    project_updated_at: Optional[str] = None
    profile_updated_at: Optional[str] = None
    git_captured_at: Optional[str] = None
    counts: Dict[str, int] = field(default_factory=dict)
    source_errors: Tuple[str, ...] = ()
    sources: Dict[str, str] = field(default_factory=dict)
    budget: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "builder_version": self.builder_version,
            "project_updated_at": self.project_updated_at,
            "profile_updated_at": self.profile_updated_at,
            "git_captured_at": self.git_captured_at,
            "counts": dict(self.counts),
            "source_errors": list(self.source_errors),
            "sources": dict(self.sources),
            "budget": _json_safe(dict(self.budget)),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["ContextMetadata"]:
        if not isinstance(data, dict):
            return None
        budget = data.get("budget")
        sources = data.get("sources")
        return cls(
            builder_version=str(data.get("builder_version") or ""),
            project_updated_at=_opt(data.get("project_updated_at")),
            profile_updated_at=_opt(data.get("profile_updated_at")),
            git_captured_at=_opt(data.get("git_captured_at")),
            counts=_int_dict(data.get("counts")),
            source_errors=_str_tuple(data.get("source_errors")),
            sources={str(k): str(v) for k, v in sources.items()
                     if isinstance(v, str)} if isinstance(sources, dict)
            else {},
            budget=dict(budget) if isinstance(budget, dict) else {},
        )


class _UnsetType:
    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return "UNSET"


#: Distinguishes "argument omitted" (source not loaded) from an explicit
#: ``None`` (source loaded and absent).
UNSET: Any = _UnsetType()


# ----------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------
@dataclass
class ProjectContext:
    """Unified, JSON-ready project context.

    All lists are sorted and all mappings keep their canonical order, so
    ``to_json()`` of two builds from the same input is byte-identical.
    """

    project: ProjectBasicInfo
    profile: ProfileSection = field(default_factory=ProfileSection)
    knowledge: List[KnowledgeEntry] = field(default_factory=list)
    knowledge_completeness: str = KNOWLEDGE_COMPLETE
    technical_stack: List[TechnicalStackEntry] = field(default_factory=list)
    git: GitSection = field(default_factory=GitSection)
    structure: StructureSection = field(default_factory=StructureSection)
    metadata: ContextMetadata = field(default_factory=ContextMetadata)
    warnings: List[str] = field(default_factory=list)
    schema_version: str = CONTEXT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        # Own copies: a caller (or the builder's scratch state) must never
        # alias the lists this context mutates while it is being budgeted.
        # ``list()`` also snapshots views, so a sliced/knowledge-filtered
        # source cannot observe later mutations.
        self.warnings = list(self.warnings)
        self.knowledge = list(self.knowledge)
        self.technical_stack = list(self.technical_stack)

    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        """Fixed-key-order, JSON-ready mapping."""
        return {
            "schema_version": self.schema_version,
            "project": self.project.to_dict(),
            "profile": self.profile.to_dict(),
            "knowledge": [entry.to_dict() for entry in self.knowledge],
            "knowledge_completeness": self.knowledge_completeness,
            "technical_stack": [stack.to_dict()
                                for stack in self.technical_stack],
            "git": self.git.to_dict(),
            "structure": self.structure.to_dict(),
            "metadata": self.metadata.to_dict(),
            "warnings": list(self.warnings),
        }

    def to_json(self, *, indent: Optional[int] = None) -> str:
        """Deterministic JSON text (keys sorted, lists already ordered)."""
        return json.dumps(self.to_dict(), ensure_ascii=False,
                          sort_keys=True, indent=indent)

    def size(self) -> int:
        """Character count of :meth:`to_json` — the budget unit."""
        return len(self.to_json())

    def size_with_warnings(self, warnings: List[str]) -> int:
        """Size the context would have if ``warnings`` replaced its list.

        The builder needs this to budget against a warning list it has not
        committed yet: warnings are part of the serialised context and
        count against the budget like every other field.
        """
        current = self.warnings
        try:
            self.warnings = list(warnings)
            return self.size()
        finally:
            self.warnings = current

    @classmethod
    def from_dict(cls, data: Any) -> "ProjectContext":
        """Rebuild a context. Raises ``ValueError`` on an unusable object.

        A context without a project section is not a project context; every
        other section degrades to its empty form, matching how the builder
        treats absent sources.
        """
        if not isinstance(data, dict):
            raise ValueError("project context must be a JSON object")
        project = ProjectBasicInfo.from_dict(data.get("project"))
        if project is None:
            raise ValueError("project context is missing a valid project "
                             "section")
        knowledge_raw = data.get("knowledge")
        stacks_raw = data.get("technical_stack")
        warnings = data.get("warnings")
        return cls(
            schema_version=str(data.get("schema_version")
                               or CONTEXT_SCHEMA_VERSION),
            project=project,
            profile=ProfileSection.from_dict(data.get("profile"))
            or ProfileSection(),
            knowledge=[entry for entry in
                       (KnowledgeEntry.from_dict(item)
                        for item in knowledge_raw or []
                        if isinstance(knowledge_raw, list))
                       if entry is not None],
            knowledge_completeness=(
                KNOWLEDGE_PARTIAL if data.get("knowledge_completeness")
                == KNOWLEDGE_PARTIAL else KNOWLEDGE_COMPLETE),
            technical_stack=[entry for entry in
                             (TechnicalStackEntry.from_dict(item)
                              for item in stacks_raw or []
                              if isinstance(stacks_raw, list))
                             if entry is not None],
            git=GitSection.from_dict(data.get("git")) or GitSection(),
            structure=StructureSection.from_dict(data.get("structure"))
            or StructureSection(),
            metadata=ContextMetadata.from_dict(data.get("metadata"))
            or ContextMetadata(),
            warnings=[str(item) for item in warnings
                      if isinstance(item, str)] if isinstance(warnings, list)
            else [],
        )

    @classmethod
    def from_json(cls, text: Any) -> "ProjectContext":
        if not isinstance(text, str):
            raise ValueError("project context JSON must be a string")
        try:
            data = json.loads(text)
        except ValueError as error:
            raise ValueError(f"project context JSON is invalid: {error}") \
                from error
        return cls.from_dict(data)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _opt(value: Any) -> Optional[str]:
    return value if isinstance(value, str) else None


def _opt_int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        else None


def _opt_bool(value: Any) -> Optional[bool]:
    return value if isinstance(value, bool) else None


def _compact_ordered(value: Any) -> Dict[str, Any]:
    """Same mapping, unhashable values kept as null (loadable back).

    A list nested directly under a mapping is dropped by ``_int_dict`` and
    the friends it feeds, which is right for counts; for ``key_files`` it
    would make a context unable to load its own JSON.
    """
    if not isinstance(value, dict):
        return {}
    return {str(key): (None if isinstance(item, (list, tuple))
                       else json.loads(json.dumps(item, default=str)))
            for key, item in value.items()}


def _str_tuple(value: Any) -> Tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(str(item) for item in value if isinstance(item, str))


def _str_or_iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.isoformat()
    return _opt(value)


def _int_dict(value: Any) -> Dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()
            if isinstance(item, int) and not isinstance(item, bool)}


def _key_file_dict(value: Any) -> Dict[str, Dict[str, Any]]:
    """``{path: {"size": n, "mtime": t}}`` with only well-formed entries."""
    if not isinstance(value, dict):
        return {}
    cleaned: Dict[str, Dict[str, Any]] = {}
    for path, info in value.items():
        if not isinstance(path, str) or not isinstance(info, dict):
            continue
        size = info.get("size")
        mtime = info.get("mtime")
        entry: Dict[str, Any] = {}
        if isinstance(size, int) and not isinstance(size, bool):
            entry["size"] = size
        if isinstance(mtime, (int, float)) and not isinstance(mtime, bool):
            entry["mtime"] = mtime
        if entry:
            cleaned[path] = entry
    return cleaned


def _json_safe(value: Any) -> Any:
    """Convert to plain JSON types without raising (tuples, sets, dates)."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


__all__ = [
    "CONTEXT_FIELDS",
    "CONTEXT_SCHEMA_VERSION",
    "ContextMetadata",
    "GitSection",
    "KNOWLEDGE_COMPLETE",
    "KNOWLEDGE_PARTIAL",
    "KnowledgeEntry",
    "ProfileSection",
    "ProjectBasicInfo",
    "ProjectContext",
    "StructureSection",
    "TechnicalStackEntry",
    "UNSET",
]
