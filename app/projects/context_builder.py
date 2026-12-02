"""Context Builder: assemble a :class:`ProjectContext` from loaded data.

This is the pure assembly layer of P1.4-B4. Everything it needs arrives as
arguments — :class:`~app.projects.context.ProjectRecord` /
:class:`~app.projects.context.ProfileRecord` and friends, or their plain
dictionaries. The builder never opens a session or repository, never scans
the filesystem, never runs Git and never talks to a provider, so it can be
unit-tested and reused without a database.

Non-goals (B5's job): fetching records, deciding freshness, caching.

Degradation rules
-----------------
* A source passed as ``UNSET`` or ``None`` is simply absent: empty section,
  ``warning`` recorded. The build never fails because one source is missing.
* A record with a malformed field (bad JSON, wrong type, legacy shape) keeps
  its other fields; the damaged part degrades to an empty value and a
  ``warning`` is recorded. A whole source that cannot be read at all gets its
  own ``source_error`` in ``metadata`` and an empty section.
* User knowledge is copied verbatim — never rewritten, never replaced by
  scan data, never silently dropped. When the character budget forces the
  list to shrink, ``knowledge_completeness`` becomes ``"partial"`` and a
  warning says exactly how many entries were kept and dropped.

Budget
------
``ContextBudget`` limits the character count of the serialised context
(:meth:`ProjectContext.size`). Trimming is ordered by priority — optional
metadata first, then Git detail, then structure detail, then stacks — while
project basics are never trimmed. User knowledge is untouched while the
context fits the hard ceiling (``hard_max_chars``, or the target when none is
set); past that ceiling the list is shortened from its tail, and the loss is
always flagged ``"partial"``, counted and named in a warning — never silent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from .adapter_base import TechStack, is_encoded_control
from .context import (
    GitSnapshotRecord, KnowledgeRecord, ProfileRecord, ProjectRecord,
    sanitize_remote_url,
)
from .project_context import (
    CONTEXT_SCHEMA_VERSION,
    ContextMetadata,
    KNOWLEDGE_COMPLETE,
    KNOWLEDGE_PARTIAL,
    GitSection,
    KnowledgeEntry,
    ProfileSection,
    ProjectBasicInfo,
    ProjectContext,
    StructureSection,
    TechnicalStackEntry,
    UNSET,
    _compact_ordered,
)

#: Bumped whenever the assembly rules change.
CONTEXT_BUILDER_VERSION = "1.0"

#: Order in which optional sections lose detail, trimmed first to last.
#: Project basics are never trimmed; knowledge only at the hard ceiling.
_TRIM_PRIORITY: Tuple[Tuple[str, int], ...] = (
    ("metadata", 0),
    ("git", 1),
    ("structure", 2),
    ("technical_stack", 3),
)

#: Default context budget: 120,000 characters (roughly 30k–60k tokens for
#: CJK/English mixes; a simple character estimate, no tokenizer involved).
DEFAULT_MAX_CONTEXT_CHARS = 120_000

#: Default maximum entries kept per list when a section is trimmed.
_MAX_STACKS_WHEN_TRIMMED = 5
_MAX_GIT_ERRORS_WHEN_TRIMMED = 5

#: Safety bound on the fixed-point loop that sizes the budget warning
#: against the context it lives in (each step shrinks the context, so the
#: note shrinks too and settles long before this).
_MAX_TRIM_ROUNDS = 100

#: Attribute names read from record objects that are not mappings.
_RECORD_FIELDS = (
    "id", "project_id", "name", "path", "enabled", "project_type",
    "description", "created_at", "updated_at", "last_scan_at", "archived_at",
    "detected_stack", "structure_summary", "metadata", "knowledge_type",
    "title", "content", "branch", "commit_hash", "status_summary",
    "remote_url", "captured_at",
)


class ContextBuilderInputError(ValueError):
    """The builder was invoked with no usable project at all."""


class ContextBudget:
    """Character budget for one built context.

    ``max_chars`` is the target size of :meth:`ProjectContext.to_json`
    (``None`` = unlimited); trimming drops optional detail until it fits.
    ``hard_max_chars`` is an absolute ceiling that a caller may set above the
    target for models whose window is known exactly. ``max_chars`` is always
    enforced — above the hard ceiling user knowledge is shortened and
    explicitly flagged ``"partial"``; with no hard ceiling the target itself
    is the point where the knowledge list starts shrinking. That is a stated,
    bookkept policy (counts, flag, warning), never a silent truncation. A
    context that still does not fit (protected basics alone exceed the
    target) is returned whole, with a warning.
    """

    def __init__(self, *, max_chars: Optional[int] = None,
                 hard_max_chars: Optional[int] = None) -> None:
        if max_chars is not None and int(max_chars) < 0:
            raise ValueError("max_chars must be >= 0")
        if hard_max_chars is not None and int(hard_max_chars) < 0:
            raise ValueError("hard_max_chars must be >= 0")
        if (max_chars is not None and hard_max_chars is not None
                and int(hard_max_chars) < int(max_chars)):
            raise ValueError("hard_max_chars must be >= max_chars")
        self.max_chars = None if max_chars is None else int(max_chars)
        self.hard_max_chars = (None if hard_max_chars is None
                               else int(hard_max_chars))

    @property
    def effective_hard_max(self) -> Optional[int]:
        """The point past which protected knowledge may be shortened."""
        return (self.hard_max_chars if self.hard_max_chars is not None
                else self.max_chars)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-ready description of the settings (identity of a budget)."""
        return {"max_chars": self.max_chars,
                "hard_max_chars": self.hard_max_chars}

    def __eq__(self, other: Any) -> bool:
        return (isinstance(other, ContextBudget)
                and self.to_dict() == other.to_dict())

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"ContextBudget({self.to_dict()})"


@dataclass
class _Assembly:
    """Mutable workspace for one build."""
    warnings: List[str] = field(default_factory=list)
    source_errors: List[str] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    sources: Dict[str, str] = field(default_factory=dict)
    budget_applied: Dict[str, Any] = field(default_factory=dict)
    trimmed: List[str] = field(default_factory=list)


class ContextBuilder:
    """Assemble :class:`ProjectContext` objects from already-loaded data.

    The builder is stateless; one instance can serve any number of projects.
    """

    def __init__(self, *, budget: Optional[ContextBudget] = None) -> None:
        self.budget = budget or ContextBudget()

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def build(self, project: Any,
              profile: Any = UNSET,
              knowledge: Any = UNSET,
              git_snapshot: Any = UNSET,
              *, budget: Optional[ContextBudget] = None) -> ProjectContext:
        """Assemble one context.

        ``project`` is required and must be a :class:`ProjectRecord`-shaped
        object or an equivalent mapping; anything else raises
        :class:`ContextBuilderInputError`. Every other source accepts the
        matching record (or a plain mapping of its ``to_dict`` form), a
        ``None`` (loaded, absent) or ``UNSET`` (not loaded — deprecated in
        favour of ``None`` but still accepted).
        """
        effective = budget if budget is not None else self.budget
        state = _Assembly()
        basic = self._project_section(project, state)
        profile_section = self._profile_section(profile, state)
        stacks = self._stack_section(profile, state)
        structure = self._structure_section(profile, state,
                                            profile_section)
        git_section = self._git_section(git_snapshot, state)
        entries = self._knowledge_section(knowledge, state)

        state.counts["warnings"] = 0
        context = ProjectContext(
            schema_version=CONTEXT_SCHEMA_VERSION,
            project=basic,
            profile=profile_section,
            knowledge=entries,
            knowledge_completeness=KNOWLEDGE_COMPLETE,
            technical_stack=stacks,
            git=git_section,
            structure=structure,
            metadata=_metadata(state),
            warnings=list(state.warnings),
        )
        return self._apply_budget(context, effective, state)

    # ------------------------------------------------------------------
    # Sections
    # ------------------------------------------------------------------
    @staticmethod
    def _as_mapping(value: Any) -> Optional[Dict[str, Any]]:
        """Record → ``{field: value}``; mapping passed through."""
        if isinstance(value, dict):
            return value
        getter = getattr(value, "to_dict", None)
        if callable(getter):
            try:
                mapping = getter()
            except Exception:  # noqa: BLE001 - degrading, not crashing
                return None
            return mapping if isinstance(mapping, dict) else None
        if not hasattr(value, "__dict__") and not hasattr(value, "__slots__"):
            return None
        data = {name: getattr(value, name, None) for name in _RECORD_FIELDS}
        return data if any(item is not None for item in data.values()) \
            else None

    @classmethod
    def _project_section(cls, project: Any, state: _Assembly
                         ) -> ProjectBasicInfo:
        if project is None or project is UNSET:
            raise ContextBuilderInputError(
                "a project record is required to build a context")
        data = cls._as_mapping(project)
        basic = ProjectBasicInfo.from_dict(data) if data is not None else None
        if basic is None:
            raise ContextBuilderInputError(
                "project record is not recognisable: expected a "
                "ProjectRecord or an equivalent mapping")
        state.sources["project"] = "project"
        return basic

    @staticmethod
    def _iso_of(value: Any) -> Optional[str]:
        if isinstance(value, datetime):
            return value.isoformat()
        return _opt_str(value)

    @staticmethod
    def _section_mapping(value: Any, label: str, state: _Assembly
                         ) -> Optional[Dict[str, Any]]:
        """A stored JSON column as a dict; ``None`` when absent or broken.

        A value that ``json.loads`` could not parse was surfaced by the
        repository as its raw text — that is a broken field, not a section.
        """
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except ValueError:
                state.warnings.append(f"{label} is not valid JSON")
                state.source_errors.append(f"{label} is not valid JSON")
                return None
            if isinstance(parsed, dict):
                return parsed
        state.warnings.append(f"{label} has an unsupported type")
        state.source_errors.append(f"{label} has an unsupported type")
        return None

    # Profile ----------------------------------------------------------
    @classmethod
    def _profile_section(cls, profile: Any, state: _Assembly
                         ) -> ProfileSection:
        if profile is None or profile is UNSET:
            state.warnings.append("profile: no profile record")
            return ProfileSection()
        data = cls._as_mapping(profile)
        if data is None:
            state.source_errors.append(
                "profile record could not be read")
            state.warnings.append("profile: record unreadable")
            return ProfileSection()
        state.sources["profile"] = "profile"

        updated_raw = data.get("updated_at")
        updated = cls._iso_of(updated_raw)
        summary = cls._section_mapping(data.get("structure_summary"),
                                       "profile.structure_summary", state)
        metadata = cls._section_mapping(data.get("metadata"),
                                        "profile.metadata", state)
        if summary is None:
            state.warnings.append("profile: structure summary missing")
        if metadata is None:
            state.warnings.append("profile: metadata missing")
        return ProfileSection(present=True, updated_at=updated,
                              structure_summary=summary,
                              metadata=metadata or {})

    @classmethod
    def _stack_section(cls, profile: Any, state: _Assembly
                       ) -> List[TechnicalStackEntry]:
        """Detected stacks, taken from the profile's stored payload."""
        if profile is None or profile is UNSET:
            return []
        data = cls._as_mapping(profile)
        if data is None:
            return []
        stored = data.get("detected_stack")
        stacks = TechStack.deserialise(stored)
        dropped = _count_dropped(stored, stacks)
        if dropped:
            state.source_errors.append(
                f"detected_stack: {dropped} unrecognised entries dropped")
            state.warnings.append(
                f"detected_stack: {dropped} unrecognised entries dropped")
        entries = [TechnicalStackEntry(
            kind=stack.kind, name=stack.name, language=stack.language,
            framework=stack.framework,
            package_manager=stack.package_manager,
            version=stack.version, module=stack.module,
            evidence=tuple(stack.evidence),
            # Stored records never hold the encoded adapter bookkeeping
            # (see ``TechStack.to_dict``); filtered again for a hand-edited
            # one so the context never shows it as a tool.
            tools=tuple(tool for tool in stack.tools
                        if not is_encoded_control(tool)),
            confidence=round(float(stack.confidence), 3))
            for stack in stacks]
        state.counts["tech_stacks"] = len(entries)
        return entries

    @classmethod
    def _structure_section(cls, profile: Any, state: _Assembly,
                           profile_section: ProfileSection
                           ) -> StructureSection:
        summary = (profile_section.structure_summary or {}) \
            if profile_section.present else {}
        if not summary:
            return StructureSection()
        category = _int_counts(summary.get("category_counts"))
        extension = _int_counts(summary.get("extension_counts"))
        entry_files = _str_list(summary.get("entry_files"))
        manifest_files = _str_list(summary.get("manifest_files"))
        try:
            error_count = int(summary.get("error_count") or 0)
        except (TypeError, ValueError):
            error_count = 0
        section = StructureSection(
            available=True,
            scanner_version=_opt_str(summary.get("scanner_version")),
            files_scanned=_opt_int(summary.get("files_scanned")),
            total_bytes=_opt_int(summary.get("total_bytes")),
            directories_scanned=_opt_int(summary.get("directories_scanned")),
            truncated=_opt_bool(summary.get("truncated")),
            budget_hit=_opt_str(summary.get("budget_hit")),
            category_counts=category,
            extension_counts=extension,
            entry_files=tuple(sorted(entry_files)),
            manifest_files=tuple(sorted(manifest_files)),
            error_count=error_count,
            key_files=_key_files(summary.get("key_files")),
            category_coverage=_category_coverage(category),
            code_first=_opt_bool(summary.get("code_first")),
        )
        state.sources["structure"] = "scanner (via profile)"
        return section

    # Git ---------------------------------------------------------------
    @classmethod
    def _git_section(cls, snapshot: Any, state: _Assembly) -> GitSection:
        if snapshot is None or snapshot is UNSET:
            state.warnings.append("git: no git snapshot")
            return GitSection()
        data = cls._as_mapping(snapshot)
        if data is None:
            state.source_errors.append("git snapshot could not be read")
            state.warnings.append("git: snapshot unreadable")
            return GitSection()
        state.sources["git"] = "git snapshot"

        status = cls._status_summary(data.get("status_summary"), state)
        remote_raw = data.get("remote_url")
        remote_host = _remote_host(remote_raw)
        if isinstance(remote_raw, str) and remote_host is None:
            state.warnings.append(
                "git: remote url could not be parsed; host omitted")
        section = GitSection(
            present=True,
            snapshot_id=data.get("id") if isinstance(
                data.get("id"), int) else None,
            captured_at=cls._iso_of(data.get("captured_at")),
            branch=_opt_str(data.get("branch")),
            commit_hash=_opt_str(data.get("commit_hash")),
            is_repo=status.get("is_repo") if isinstance(
                status.get("is_repo"), bool) else None,
            is_detached=status.get("is_detached") if isinstance(
                status.get("is_detached"), bool) else None,
            is_dirty=status.get("is_dirty") if isinstance(
                status.get("is_dirty"), bool) else None,
            modified=_opt_int(status.get("modified")),
            added=_opt_int(status.get("added")),
            deleted=_opt_int(status.get("deleted")),
            untracked=_opt_int(status.get("untracked")),
            ahead=_opt_int(status.get("ahead")),
            behind=_opt_int(status.get("behind")),
            upstream=_opt_str(status.get("upstream")),
            remote_host=remote_host,
            errors=tuple(str(item) for item in status.get("errors", [])
                         if isinstance(item, str)),
            error_count=int(status.get("error_count") or 0),
        )
        state.counts["git_errors"] = section.error_count
        return section

    @staticmethod
    def _status_summary(raw: Any, state: _Assembly) -> Dict[str, Any]:
        """Parse the snapshot's stored JSON status summary, tolerantly."""
        if raw is None:
            state.warnings.append("git: status summary missing")
            return {}
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str):
            try:
                parsed = json.loads(raw)
            except ValueError:
                state.warnings.append(
                    "git: status summary is not valid JSON")
                state.source_errors.append(
                    "git status_summary is not valid JSON")
                return {}
            return parsed if isinstance(parsed, dict) else {}
        state.warnings.append("git: status summary has an unsupported type")
        return {}

    # Knowledge ----------------------------------------------------------
    @classmethod
    def _knowledge_section(cls, knowledge: Any, state: _Assembly
                           ) -> List[KnowledgeEntry]:
        records: List[Any]
        if knowledge is None or knowledge is UNSET:
            state.warnings.append("knowledge: no knowledge records")
            return []
        if isinstance(knowledge, (list, tuple)):
            records = list(knowledge)
        else:
            state.source_errors.append(
                "knowledge source is not a list of records")
            state.warnings.append("knowledge: source unreadable")
            return []
        entries: List[KnowledgeEntry] = []
        broken = 0
        for record in records:
            data = cls._as_mapping(record)
            entry = KnowledgeEntry.from_dict(data) if data is not None \
                else None
            if entry is None:
                broken += 1
                continue
            entries.append(entry)
        if broken:
            state.warnings.append(
                f"knowledge: {broken} unreadable entries skipped")
            state.source_errors.append(
                f"knowledge: {broken} unreadable entries skipped")
        entries.sort(key=lambda entry: (entry.id, entry.knowledge_type,
                                        entry.title))
        state.counts["knowledge_entries"] = len(entries)
        state.sources["knowledge"] = "knowledge"
        return entries

    # ------------------------------------------------------------------
    # Budget
    # ------------------------------------------------------------------
    def _apply_budget(self, context: ProjectContext, budget: ContextBudget,
                      state: _Assembly) -> ProjectContext:
        """Fit optional detail into ``budget.max_chars``.

        Steps run in task priority order: optional metadata first, then Git
        detail, then structure detail, then the technical stack. Project
        basics are never trimmed. Warnings are part of the serialised context,
        so every decision is measured with the exact final warning list.

        User knowledge follows its own rule: it is never touched while the
        context fits ``hard_max_chars`` (or the target when no hard ceiling is
        configured, which then acts as the ceiling). Only past that ceiling is
        the list shortened — always flagged ``"partial"`` and counted in
        ``metadata.budget``, never silently. The budget note in the target case
        says the knowledge was protected; the drop case says what was lost.
        """
        context.metadata.budget = _budget_record(budget, context.size())
        if budget.max_chars is None or context.size() <= budget.max_chars:
            return _finalise(context, state)

        steps = _trim_steps(context)
        bookkeeping_gap = False
        for _ in range(_MAX_TRIM_ROUNDS):
            _sync(context, state)
            if context.size() <= budget.max_chars:
                break
            if _zero_measured(context) <= budget.max_chars:
                # What the returned object measures, with the record's own
                # figure in place, is within the target: the step next in
                # line must not be spent on a few bookkeeping characters.
                bookkeeping_gap = True
                break
            step = next(steps, None)
            if step is None:
                break
            detail = step[1]
            state.trimmed.append(f"{_TRIM_SECTIONS[detail]}:{detail}")
            _try(context, detail)
        _sync(context, state)
        if not bookkeeping_gap and context.size() > budget.max_chars:
            context.knowledge_completeness = self._trim_knowledge(
                context, budget, state)
        return _finalise(context, state)

    @staticmethod
    def _trim_knowledge(context: ProjectContext, budget: ContextBudget,
                        state: _Assembly) -> str:
        """Shorten user knowledge past the ceiling; return completeness.

        ``hard_max_chars`` is the absolute limit; without one the target
        ``max_chars`` acts as that limit, so the list shrinks exactly as far
        as the target requires. Entries leave from the end of the ordered
        list. Returns ``"complete"`` when every entry was kept — either the
        whole context fits the ceiling, or it does not but knowledge is still
        protected because no hard ceiling is set and it already fits the
        target — and ``"partial"`` after a drop, which is always counted in
        ``metadata.budget`` and named in a warning.
        """
        ceiling = budget.effective_hard_max
        if ceiling is None:
            return context.knowledge_completeness
        if context.size() <= ceiling:
            size = context.size()
            if budget.max_chars is not None and size > budget.max_chars:
                # Inside the hard ceiling: protected data stays whole and the
                # overshoot is stated, not hidden.
                state.warnings.append(
                    "budget: context exceeds the target but user knowledge "
                    f"is protected and kept in full: {size} chars > "
                    f"{budget.max_chars} (hard limit {ceiling})")
            return context.knowledge_completeness
        total = len(context.knowledge)
        keep = _keep_fitting(context, state, ceiling, total)
        if keep >= total:
            return context.knowledge_completeness
        _apply_knowledge_trim(context, state, total, keep, ceiling)
        return KNOWLEDGE_PARTIAL


def _apply_knowledge_trim(context: ProjectContext, state: _Assembly,
                          total: int, keep: int, ceiling: int) -> None:
    """Drop the tail of the knowledge list and record exactly what went."""
    del context.knowledge[keep:]
    context.metadata.counts["knowledge_entries"] = keep
    state.budget_applied.update({
        "knowledge_entries_total": total,
        "knowledge_entries_kept": keep,
        "knowledge_entries_dropped": total - keep,
        "knowledge_partial": True,
    })
    state.warnings.append(
        f"budget: knowledge entries dropped {total - keep} of {total} "
        f"(kept {keep}, completeness=partial); hard limit {ceiling}")


def _keep_fitting(context: ProjectContext, state: _Assembly, ceiling: int,
                  total: int) -> int:
    """Largest prefix of the knowledge list whose exact final size fits.

    Every candidate is measured as the context would be serialised with the
    knowledge warning and the budget bookkeeping already in place, so the
    answer accounts for the diagnostics it will itself produce. The whole
    final shape is reproduced here: the counts, the whole ``budget_applied``
    record and the ``trimmed`` list are written exactly as :func:`_finalise`
    will write them, and the ``final_chars`` text is measured at its real
    width — a trial that under-measures the final object lets the choice land
    a few characters past the ceiling.
    """
    for keep in range(total, -1, -1):
        warning = (f"budget: knowledge entries dropped {total - keep} of "
                   f"{total} (kept {keep}, completeness=partial); hard "
                   f"limit {ceiling}")
        trial = ProjectContext(
            project=context.project, profile=context.profile,
            knowledge=context.knowledge[:keep],
            knowledge_completeness=KNOWLEDGE_PARTIAL,
            technical_stack=context.technical_stack, git=context.git,
            structure=context.structure, metadata=context.metadata,
            warnings=_planned(context, state) + [warning])
        trial.metadata.budget = dict(context.metadata.budget)
        trial.metadata.budget.update({
            "knowledge_entries_total": total,
            "knowledge_entries_kept": keep,
            "knowledge_entries_dropped": total - keep,
            "knowledge_partial": True,
        })
        trial.metadata.budget.update(state.budget_applied)
        trial.metadata.budget["trimmed"] = sorted(set(state.trimmed))
        trial.metadata.budget["applied"] = True
        trial.metadata.counts = dict(
            context.metadata.counts, knowledge_entries=keep,
            warnings=len(trial.warnings))
        # The recorded size is part of the serialisation; settle on the figure
        # :func:`_finalise` will write and judge the trial at that size.
        trial.metadata.budget["final_chars"] = ctx_size(trial)
        recorded = len(str(trial.metadata.budget["final_chars"]))
        while len(str(trial.metadata.budget["final_chars"])) != recorded:
            trial.metadata.budget["final_chars"] = ctx_size(trial)
        if trial.metadata.budget["final_chars"] + recorded - 1 <= ceiling:
            return keep
    return 0


# ----------------------------------------------------------------------
# Trimming helpers (module-private).
#
# ``_trim_steps`` yields ``(section, detail)`` pairs lazily, section by
# section in ``_TRIM_PRIORITY`` order and within a section in the order
# ``_pending_steps`` lists them. Each pair is built from the context as it is
# at that moment, so a later step never fires on detail an earlier one
# already removed. ``_try`` applies exactly one step by its detail text; the
# caller re-syncs the warnings and re-measures after every step.
# ----------------------------------------------------------------------
def _trim_steps(context: ProjectContext):
    for section, _priority in _TRIM_PRIORITY:
        for detail in _pending_steps(context, section):
            yield section, detail


def _planned(context: ProjectContext, state: _Assembly) -> List[str]:
    """The warnings the context would carry if it stopped now.

    The fit note deliberately names no measured size: a note whose text
    depends on its own length can only be written after a fixed point, and
    ``metadata.budget`` already records the exact numbers.
    """
    warnings = list(state.warnings)
    if state.trimmed:
        sections = ", ".join(dict.fromkeys(
            item.split(":", 1)[0] for item in state.trimmed))
        warnings.append(
            f"budget: trimmed optional {sections} detail to fit "
            f"{context.metadata.budget.get('max_chars')} chars; project "
            "basics and user knowledge are never trimmed")
    return warnings


def _zero_measured(context: ProjectContext) -> int:
    """Size with the record's ``final_chars`` zeroed, then written in full.

    The figure is placed into a zero placeholder, so the text it produces
    is the zeroed size plus its own digit count minus the one character the
    placeholder already held. This is the size that describes the returned
    object — and the one a target can actually be held to: measuring with
    the figure replaced by ``0`` would undercount by its own width.
    """
    budget = context.metadata.budget
    if "final_chars" not in budget:
        return context.size()
    current = budget["final_chars"]
    try:
        budget["final_chars"] = 0
        zeroed = context.size()
    finally:
        budget["final_chars"] = current
    return zeroed + max(0, len(str(zeroed)) - 1)


def _sync(context: ProjectContext, state: _Assembly) -> None:
    """Commit the trimming warnings into the live context (measured).

    Writes item by item: the context owns its list, but a stale reference to
    the same list object must still not be able to grow it here.
    """
    planned = _planned(context, state)
    del context.warnings[len(planned):]
    context.warnings[:len(planned)] = planned


def _pending_steps(context: ProjectContext, section: str) -> List[str]:
    if section == "metadata":
        return _pending_metadata(context)
    if section == "structure":
        return _pending_structure(context)
    if section == "git":
        return _pending_git(context)
    if section == "technical_stack":
        return _pending_stacks(context)
    return []


def _pending_metadata(context: ProjectContext) -> List[str]:
    meta = context.metadata
    steps = []
    if meta.sources:
        steps.append(_STEP_SOURCES)
    if meta.source_errors:
        steps.append(_STEP_SOURCE_ERRORS)
    if meta.counts:
        steps.append(_STEP_COUNTS)
    return steps


def _pending_structure(context: ProjectContext) -> List[str]:
    steps = []
    structure = context.structure
    if structure.available:
        # ``profile.structure_summary`` is the persisted scan record; the
        # structure section is a derived view of it, so it is the first thing
        # to go — once it is gone the profile summary may stay untouched.
        steps.append(_STEP_STRUCT_COMPACT)
    summary = context.profile.structure_summary
    if summary and _compact_summary(summary) != summary:
        steps.append(_STEP_SUMMARY)
    elif summary:
        steps.append(_STEP_SUMMARY_DROP)
    if context.profile.metadata:
        steps.append(_STEP_PROFILE_META)
    return steps


def _pending_git(context: ProjectContext) -> List[str]:
    git = context.git
    steps = []
    if len(git.errors) > _MAX_GIT_ERRORS_WHEN_TRIMMED:
        steps.append(_STEP_GIT_ERROR_CAP)
    elif git.errors:
        steps.append(_STEP_GIT_ERRORS)
    if git.remote_host is not None:
        steps.append(_STEP_GIT_REMOTE)
    if git.upstream is not None:
        steps.append(_STEP_GIT_UPSTREAM)
    return steps


def _pending_stacks(context: ProjectContext) -> List[str]:
    stacks = context.technical_stack
    steps = []
    if len(stacks) > _MAX_STACKS_WHEN_TRIMMED:
        steps.append(_STEP_STACK_CAP)
    if any(stack.evidence for stack in stacks):
        steps.append(_STEP_EVIDENCE)
    if any(stack.tools for stack in stacks):
        steps.append(_STEP_TOOLS)
    return steps


def _try(context: ProjectContext, step: str) -> None:
    """Apply one trimming step identified by its detail text."""
    if step == _STEP_SOURCES:
        context.metadata.sources = {}
    elif step == _STEP_SOURCE_ERRORS:
        context.metadata.source_errors = ()
    elif step == _STEP_COUNTS:
        context.metadata.counts = {}
    elif step == _STEP_SUMMARY:
        summary = context.profile.structure_summary or {}
        context.profile.structure_summary = _compact_summary(summary)
    elif step == _STEP_SUMMARY_DROP:
        context.profile.structure_summary = None
    elif step == _STEP_PROFILE_META:
        context.profile.metadata = {}
    elif step == _STEP_STRUCT_COMPACT:
        # Reduce by replacement: the kept fields are exactly what the
        # compact view holds, so anything absent (the key files) is gone.
        context.structure = StructureSection(
            **_compact_structure(context.structure))
    elif step == _STEP_GIT_ERROR_CAP:
        context.git.errors = context.git.errors[:_MAX_GIT_ERRORS_WHEN_TRIMMED]
    elif step == _STEP_GIT_ERRORS:
        context.git.errors = ()
    elif step == _STEP_GIT_REMOTE:
        context.git.remote_host = None
    elif step == _STEP_GIT_UPSTREAM:
        context.git.upstream = None
    elif step == _STEP_STACK_CAP:
        context.technical_stack = (context.technical_stack
                                   [:_MAX_STACKS_WHEN_TRIMMED])
    elif step == _STEP_EVIDENCE:
        for stack in context.technical_stack:
            stack.evidence = ()
    elif step == _STEP_TOOLS:
        for stack in context.technical_stack:
            stack.tools = ()


def _finalise(context: ProjectContext, state: _Assembly) -> ProjectContext:
    """Copy collected warnings, then re-measure (the copy itself counts).

    ``metadata.counts["warnings"]`` and ``metadata.budget["final_chars"]``
    describe the object that is actually returned, so they are written after
    the last mutation. Measuring happens with a zero placeholder for
    ``final_chars`` (as the knowledge trim does), so the number written
    cannot push the context past the target it was trimmed to fit.
    ``budget["trimmed"]`` holds the short step names, not the warning texts —
    the warnings list already carries those, and duplicating them here would
    inflate the very size the budget is trying to hold down.
    """
    budget = context.metadata.budget
    width = len(str(ctx_size(context)))
    for _ in range(2):
        context.warnings[:] = _planned(context, state)
        state.counts["warnings"] = len(context.warnings)
        context.metadata.counts = dict(state.counts)
        budget.update(state.budget_applied)
        budget["trimmed"] = sorted(set(state.trimmed))
        budget["applied"] = bool(state.trimmed) or bool(state.budget_applied)
        # Size as it stands, then with a zero-width placeholder; the number
        # written back widens the serialisation by its own width (the field
        # is ``0`` before, so no other figure moves).
        budget["final_chars"] = 0
        candidate = ctx_size(context) + width
        budget["final_chars"] = candidate
        width = len(str(candidate))
        # A field an entry carries can hold the recorded value too; settle
        # on the measured size (the figure then describes what is returned,
        # even if that is a digit past the target).
        budget["final_chars"] = context.size()
    return context


def ctx_size(context: ProjectContext) -> int:
    """``context.size()`` with the record's ``final_chars`` zeroed.

    The record is part of the serialised context; its own figure is
    bookkeeping, measured separately at :func:`_finalise`.
    """
    budget = context.metadata.budget
    if "final_chars" not in budget:
        return context.size()
    current = budget["final_chars"]
    try:
        budget["final_chars"] = 0
        return context.size()
    finally:
        budget["final_chars"] = current


_STEP_SOURCES = "optional source provenance"
_STEP_SOURCE_ERRORS = "optional source errors"
_STEP_COUNTS = "optional entry counts"
_STEP_SUMMARY = "full scan summary (directory tree and lists)"
_STEP_SUMMARY_DROP = "profile copy of the scan summary (totals live in structure)"
_STEP_PROFILE_META = "profile metadata"
_STEP_STRUCT_COMPACT = "structure section (totals kept in profile summary)"
_STEP_GIT_ERROR_CAP = f"git error messages (capped at {_MAX_GIT_ERRORS_WHEN_TRIMMED})"
_STEP_GIT_ERRORS = "git error messages"
_STEP_GIT_REMOTE = "git remote host"
_STEP_GIT_UPSTREAM = "git upstream name"
_STEP_STACK_CAP = (f"technical stack list (capped at "
                   f"{_MAX_STACKS_WHEN_TRIMMED} entries)")
_STEP_EVIDENCE = "stack evidence paths"
_STEP_TOOLS = "stack tool lists"

#: Section each trimming step belongs to (``detail → section``).
_TRIM_SECTIONS = {
    _STEP_SOURCES: "metadata",
    _STEP_SOURCE_ERRORS: "metadata",
    _STEP_COUNTS: "metadata",
    _STEP_SUMMARY: "structure",
    _STEP_SUMMARY_DROP: "structure",
    _STEP_PROFILE_META: "structure",
    _STEP_STRUCT_COMPACT: "structure",
    _STEP_GIT_ERROR_CAP: "git",
    _STEP_GIT_ERRORS: "git",
    _STEP_GIT_REMOTE: "git",
    _STEP_GIT_UPSTREAM: "git",
    _STEP_STACK_CAP: "technical_stack",
    _STEP_EVIDENCE: "technical_stack",
    _STEP_TOOLS: "technical_stack",
}


#: Keys of ``ScanResult.to_profile_summary()`` kept when the summary is
#: compacted for the budget. The directory tree and the long file lists go;
#: the scan totals stay — with the file facts the rest of the context cites
#: (entry and manifest paths, which the stack evidence and CitationCheck
#: depend on) and the scan's coverage, so a trimmed context still says how
#: far the scan got. Only the walk-derived lists and key-file sizes go.
_COMPACT_SUMMARY_KEYS = (
    "scanner_version", "files_scanned", "total_bytes",
    "directories_scanned", "truncated", "budget_hit", "error_count",
    "category_coverage", "code_first", "entry_files", "manifest_files",
)

#: Fields of :class:`StructureSection` kept after the structure step (same
#: rationale as the summary above; ``key_files`` is the one that goes).
_COMPACT_STRUCTURE_KEYS = (
    "available", "files_scanned", "total_bytes", "directories_scanned",
    "truncated", "budget_hit", "category_coverage", "code_first",
    "entry_files", "manifest_files",
)

#: Keys of the compacted summary that are lists (kept, never nulled).
_SUMMARY_LIST_KEYS = ("entry_files", "manifest_files")


def _compact_summary(summary: Dict[str, Any]) -> Dict[str, Any]:
    """The summary reduced to its totals, coverage and file facts."""
    reduced = {key: summary[key] for key in _COMPACT_SUMMARY_KEYS
               if key in summary}
    # ``StructureSection.from_dict`` rebuilds the structure from this
    # mapping, so every list it reads must still be a list here.
    for key in _SUMMARY_LIST_KEYS:
        if key in reduced:
            reduced[key] = _json_list(reduced[key])
    return reduced


def _json_list(value: Any) -> List[Any]:
    """A list copy that survives the JSON round trip of the context."""
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return [value] if isinstance(value, (int, float, str)) \
        and not isinstance(value, bool) else []


def _compact_structure(structure: StructureSection) -> Dict[str, Any]:
    """The structure section reduced to its scan totals.

    Only the fields below are honoured once the wider section is trimmed;
    the same totals remain available in ``profile.structure_summary``.
    ``key_files`` is deliberately not kept: it is the widest field and the
    first to go, while the coverage and completeness figures (even an empty
    coverage map, which says "no categories were counted") stay so the model
    can still tell an incomplete scan from a complete one. When keys are
    really dropped here, ``key_files_omitted`` says so — otherwise an empty
    map would read as "the scan found no key files".
    """
    mapping = structure.to_dict()
    compact = _compact_ordered(mapping)
    reduced = {}
    for name in _COMPACT_STRUCTURE_KEYS:
        if name not in compact:
            continue
        # ``_compact_ordered`` nulls nested lists; the file lists must stay
        # lists because ``StructureSection.from_dict`` iterates them.
        reduced[name] = (list(mapping[name]) if name in _SUMMARY_LIST_KEYS
                         else compact[name])
    # ``StructureSection(**reduced)`` refills its defaults; say so explicitly.
    reduced["key_files"] = {}
    # A previous round may already have omitted keys; keep the flag then so
    # repeated compaction cannot turn a recorded omission back into "none".
    reduced["key_files_omitted"] = (bool(structure.key_files)
                                    or structure.key_files_omitted)
    return reduced


def _budget_record(budget: ContextBudget, size: int) -> Dict[str, Any]:
    return dict(budget.to_dict(), applied=False, initial_chars=size,
                final_chars=size)


def _count_dropped(stored: Any, parsed: List[TechStack]) -> int:
    """How many stored entries the tolerant reader had to drop."""
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            return 0
    if isinstance(stored, dict):
        return 1 - len(parsed)
    if not isinstance(stored, list):
        return 0
    return len(stored) - len(parsed)


def _remote_host(raw: Any) -> Optional[str]:
    """Host name of a sanitised remote URL, or ``None``.

    Accepts the value as stored (already credential-free by B2 policy);
    sanitises again defensively, then keeps only the host — never the path,
    never the full address.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    url = sanitize_remote_url(raw) or ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.hostname
    if host:
        return host
    if "//" not in url:
        # scp-style like git@github.com:owner/repo.git
        head = url.split(":", 1)[0]
        candidate = head.rsplit("@", 1)[-1].strip()
        return candidate or None
    return None


def _metadata(state: _Assembly) -> ContextMetadata:
    return ContextMetadata(
        builder_version=CONTEXT_BUILDER_VERSION,
        counts=state.counts,
        source_errors=tuple(state.source_errors),
        sources=state.sources,
    )


def _opt_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


def _opt_int(value: Any) -> Optional[int]:
    return value if isinstance(value, int) and not isinstance(value, bool) \
        else None


def _opt_bool(value: Any) -> Optional[bool]:
    return value if isinstance(value, bool) else None


def _str_list(value: Any) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value if isinstance(item, str)]


def _int_counts(value: Any) -> Dict[str, int]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()
            if isinstance(item, int) and not isinstance(item, bool)}


#: Key files the structure section carries: the project's configuration is a
#: dozen files; the cap only guards a scanner that reports more.
_MAX_KEY_FILES = 40


def _key_files(value: Any) -> Dict[str, Dict[str, Any]]:
    """Key files from the profile summary, bounded and sorted by path."""
    if not isinstance(value, dict):
        return {}
    chosen = sorted(((path, info) for path, info in value.items()
                     if isinstance(path, str) and isinstance(info, dict)),
                    key=lambda item: item[0])
    cleaned: Dict[str, Dict[str, Any]] = {}
    for path, info in chosen[:_MAX_KEY_FILES]:
        entry = {key: info[key] for key in ("size", "mtime")
                 if key in info and isinstance(info[key], (int, float))
                 and not isinstance(info[key], bool)}
        if entry:
            cleaned[path] = entry
    return cleaned


def _category_coverage(counts: Dict[str, int]) -> Dict[str, int]:
    """Per-category file counts, ``code`` first in mapping order.

    ``to_json`` sorts keys, so the order is not visible in the prompt text
    itself; it is kept for in-process readers of the section.
    """
    ordered = {"code": counts["code"]} if "code" in counts else {}
    for name in sorted(counts):
        if name != "code":
            ordered[name] = counts[name]
    return ordered


__all__ = [
    "CONTEXT_BUILDER_VERSION",
    "ContextBudget",
    "ContextBuilder",
    "ContextBuilderInputError",
    "DEFAULT_MAX_CONTEXT_CHARS",
]
