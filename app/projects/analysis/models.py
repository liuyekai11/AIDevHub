"""Value types of the local code-analysis layer (Task F3).

Plain frozen dataclasses with ``to_dict()`` — no ORM objects, no database
session, no provider types cross this boundary. Task F3-A uses
:class:`Symbol`, :class:`ImportEdge` and :class:`StructureIndex`; F3-B adds
:class:`SymbolRef` / :class:`ReferenceReport` / :class:`ImportGraph` /
:class:`Location` / :class:`ImpactReport`. The names are the stable
vocabulary later F3 stages and the UI reuse.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

ANALYSIS_VERSION = "1.0"

#: Symbol kinds. Python definitions come from ``ast`` and are ``class`` or
#: ``function``; ``method`` / ``variable`` come from the regex rules.
CODE_CLASS = "class"
CODE_FUNCTION = "function"
CODE_METHOD = "method"
CODE_VARIABLE = "variable"
SYMBOL_KINDS: Tuple[str, ...] = (
    CODE_CLASS, CODE_FUNCTION, CODE_METHOD, CODE_VARIABLE)

#: How a file's structure was obtained (``FileStructure.parse``).
PARSE_AST = "ast"
PARSE_REGEX = "regex"

#: How a reference uses the name (``SymbolRef.kind``). ``import`` is a
#: binding in an import statement, ``definition`` the symbol's own
#: definition, ``call`` a call site, ``use`` any other identifier use,
#: ``text`` a plain-text occurrence from a source the structure layer could
#: not parse (always approximate).
REF_IMPORT = "import"
REF_DEFINITION = "definition"
REF_CALL = "call"
REF_USE = "use"
REF_TEXT = "text"
REFERENCE_KINDS: Tuple[str, ...] = (
    REF_IMPORT, REF_DEFINITION, REF_CALL, REF_USE, REF_TEXT)

#: Risk grades of an impact report (stable strings).
RISK_LOW = "low"
RISK_MEDIUM = "medium"
RISK_HIGH = "high"
RISK_UNKNOWN = "unknown"
IMPACT_RISKS: Tuple[str, ...] = (RISK_LOW, RISK_MEDIUM, RISK_HIGH,
                                 RISK_UNKNOWN)

#: Why a pass is incomplete, when the reason is not a F3-A truncation
#: (those reuse ``TRUNCATED_*`` above). ``walk_refused`` means the host
#: cannot walk the project (F2's directory-enumeration refusal): the
#: answer covers only the files the caller named, not the whole project.
INCOMPLETE_WALK_REFUSED = "walk_refused"
INCOMPLETE_CONFIRM_LIMIT = "confirm_limit"
INCOMPLETE_UNRESOLVED_IMPORT = "unresolved_import"


# ----------------------------------------------------------------------
# Structure (F3-A)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Symbol:
    """One definition in a source file.

    ``qualname`` is the dotted path inside the file (``Loader.parse``) and
    equals ``name`` for a top-level definition; ``parent`` is the enclosing
    definition's ``qualname``. Lines are 1-based; ``end_line`` is ``None``
    when the extractor cannot know it (the regex rules never can).
    """

    name: str
    kind: str
    path: str
    line: int
    qualname: str = ""
    end_line: Optional[int] = None
    parent: Optional[str] = None
    decorators: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind not in SYMBOL_KINDS:
            raise ValueError(f"unknown symbol kind {self.kind!r}")
        if not self.qualname:
            object.__setattr__(self, "qualname", self.name)

    @property
    def location(self) -> str:
        return "{}:{}".format(self.path, self.line)

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "path": self.path,
                "line": self.line, "end_line": self.end_line,
                "qualname": self.qualname, "parent": self.parent,
                "decorators": list(self.decorators)}


@dataclass(frozen=True)
class ImportEdge:
    """One import of a Python file.

    ``module`` is the module as written (relative imports keep their dots);
    ``names`` are the imported names (``()`` for ``import a.b``); ``alias``
    is the name the file binds afterwards.
    """

    module: str
    path: str
    names: Tuple[str, ...] = ()
    alias: Optional[str] = None
    line: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"module": self.module, "path": self.path,
                "names": list(self.names), "alias": self.alias,
                "line": self.line}


@dataclass(frozen=True)
class Skipped:
    """One requested file that was not analysed, with a stable code.

    ``code`` is a skip code (``file_too_large``, ``binary_file``,
    ``file_unreadable``, ``structure_budget``, ``no_definition_rules``) —
    never a raw exception text.
    """

    path: str
    code: str
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "code": self.code, "detail": self.detail}


#: Reasons an index is partial (stable strings).
TRUNCATED_CHARS = "chars"
TRUNCATED_FILES = "files"
TRUNCATED_TIME = "time"
TRUNCATED_FILE_CONTENT = "file_truncated"
TRUNCATED_PLATFORM = "platform_cannot_enumerate"


@dataclass
class StructureIndex:
    """Result of one structure pass over a set of named files."""

    files: List[object] = field(default_factory=list)      # FileStructure
    skipped: List[Skipped] = field(default_factory=list)
    truncated: bool = False
    truncated_reason: Optional[str] = None
    chars_used: int = 0
    elapsed_ms: int = 0
    index_version: str = ANALYSIS_VERSION

    @property
    def analyzed(self) -> int:
        return len(self.files)

    def definitions(self, name: str) -> Tuple[Symbol, ...]:
        return tuple(symbol for summary in self.files
                     for symbol in summary.symbols if symbol.name == name)

    def imports_of(self, path: str) -> Tuple[ImportEdge, ...]:
        for summary in self.files:
            if summary.path == path:
                return tuple(summary.imports)
        return ()

    def to_dict(self) -> Dict[str, Any]:
        return {"index_version": self.index_version,
                "files": [summary.to_dict() for summary in self.files],
                "skipped": [item.to_dict() for item in self.skipped],
                "analyzed": self.analyzed, "truncated": self.truncated,
                "truncated_reason": self.truncated_reason,
                "chars_used": self.chars_used, "elapsed_ms": self.elapsed_ms}


# ----------------------------------------------------------------------
# References (F3-B)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class SymbolRef:
    """One place in the project that mentions a symbol.

    ``kind`` is a ``REF_*`` constant. ``text`` is the source line clipped
    (never more than the caller's limit); ``approximate`` is true when the
    line came from a source the structure layer could not parse, so the
    mention is a text match rather than a parsed identifier.
    """

    path: str
    line: int
    kind: str
    text: str = ""
    symbol: Optional[str] = None
    approximate: bool = False

    def __post_init__(self) -> None:
        if self.kind not in REFERENCE_KINDS:
            raise ValueError(f"unknown reference kind {self.kind!r}")

    @property
    def location(self) -> str:
        return "{}:{}".format(self.path, self.line)

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "line": self.line, "kind": self.kind,
                "text": self.text, "symbol": self.symbol,
                "approximate": self.approximate}


@dataclass
class ReferenceReport:
    """Where one symbol (or file) is used.

    ``complete`` is false whenever anything could make the list shorter
    than the project's real usage: the host cannot walk the project
    (``walk_refused``), the structure index is partial, a pass budget
    stopped, or some matches were not confirmed. ``incomplete_reasons``
    names each, with stable strings. "Not found" is only reported as such
    when ``complete`` is true; otherwise it means "not found in what could
    be seen".
    """

    target: str = ""
    target_kind: str = ""                      # "symbol" | "file" | ""
    references: List[SymbolRef] = field(default_factory=list)
    files_scanned: int = 0
    files_skipped: int = 0
    definitions: List[Symbol] = field(default_factory=list)
    complete: bool = True
    incomplete_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    elapsed_ms: int = 0

    def add_reason(self, reason: str) -> None:
        """Mark the report incomplete with one stable reason (once)."""
        if reason not in self.incomplete_reasons:
            self.incomplete_reasons.append(reason)
        self.complete = False

    def add(self, reference: SymbolRef) -> None:
        """Append one reference, keeping order stable and unique."""
        if reference not in self.references:
            self.references.append(reference)

    @property
    def files(self) -> Tuple[str, ...]:
        """The files the target is used in, in first-seen order."""
        seen: List[str] = []
        for reference in self.references:
            if reference.path not in seen:
                seen.append(reference.path)
        return tuple(seen)

    def to_dict(self) -> Dict[str, Any]:
        return {"target": self.target, "target_kind": self.target_kind,
                "references": [item.to_dict() for item in self.references],
                "reference_count": len(self.references),
                "files": list(self.files),
                "files_scanned": self.files_scanned,
                "files_skipped": self.files_skipped,
                "definitions": [item.to_dict() for item in self.definitions],
                "complete": self.complete,
                "incomplete_reasons": list(self.incomplete_reasons),
                "warnings": list(self.warnings),
                "elapsed_ms": self.elapsed_ms}


# ----------------------------------------------------------------------
# Import graph (F3-B)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class ModuleEdge:
    """One resolved import: ``path`` imports ``target`` (both project paths).

    ``line`` and ``imported`` are the statement's line and the imported
    name(s) (empty for a plain ``import``); ``target`` is the file the
    import resolves to inside the index.
    """

    path: str
    target: str
    line: int = 0
    imported: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "target": self.target, "line": self.line,
                "imported": list(self.imported)}


@dataclass
class ImportGraph:
    """Resolved import edges between the files of one structure index.

    ``unresolved`` lists import statements whose module is not a file of
    the index (standard library, third-party, or a file outside the named
    set) as ``(path, line, module)``. An unresolved import is *not* an
    error: it is the honest statement that the project-local part of that
    edge is unknown.
    """

    edges: List[ModuleEdge] = field(default_factory=list)
    unresolved: List[Tuple[str, int, str]] = field(default_factory=list)
    complete: bool = True
    incomplete_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def add_reason(self, reason: str) -> None:
        """Mark the graph incomplete with one stable reason (once)."""
        if reason not in self.incomplete_reasons:
            self.incomplete_reasons.append(reason)
        self.complete = False

    # -- queries -------------------------------------------------------
    def imports_of(self, path: str) -> Tuple[ModuleEdge, ...]:
        """Edges leaving ``path``."""
        return tuple(edge for edge in self.edges if edge.path == path)

    def importers_of(self, path: str) -> Tuple[ModuleEdge, ...]:
        """Edges entering ``path`` (who imports it)."""
        return tuple(edge for edge in self.edges if edge.target == path)

    def targets_of(self, path: str) -> Tuple[str, ...]:
        """The project files ``path`` imports, de-duplicated, sorted."""
        return tuple(sorted({edge.target for edge in self.edges
                             if edge.path == path}))

    def fan_out(self, path: str) -> int:
        """How many distinct project files ``path`` imports."""
        return len(self.targets_of(path))

    def fan_in(self, path: str) -> int:
        """How many distinct project files import ``path``."""
        return len({edge.path for edge in self.edges if edge.target == path})

    def unresolved_of(self, path: str) -> Tuple[Tuple[str, int, str], ...]:
        return tuple(item for item in self.unresolved if item[0] == path)

    def to_dict(self) -> Dict[str, Any]:
        return {"edges": [edge.to_dict() for edge in self.edges],
                "edge_count": len(self.edges),
                "unresolved": [{"path": path, "line": line, "module": module}
                               for path, line, module in self.unresolved],
                "unresolved_count": len(self.unresolved),
                "complete": self.complete,
                "incomplete_reasons": list(self.incomplete_reasons),
                "warnings": list(self.warnings)}


# ----------------------------------------------------------------------
# Locate (F3-B)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class Location:
    """One candidate place a question or error message points at.

    ``score`` and ``why`` come from local, deterministic rules; ``why`` is
    the evidence text (``定义于 loader.py:42``, ``被 7 个文件导入``). A
    ``found=False`` result carries no candidates: "not located locally" is
    an answer, not a failure.
    """

    path: str
    line: int
    symbol: str = ""
    kind: str = ""
    score: int = 0
    why: str = ""
    confidence: str = "verified"

    @property
    def location(self) -> str:
        return "{}:{}".format(self.path, self.line)

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "line": self.line, "symbol": self.symbol,
                "kind": self.kind, "score": self.score, "why": self.why,
                "confidence": self.confidence}


@dataclass
class LocateResult:
    """The result of locating a question or error text in the code.

    ``keywords`` lists every identifier that was tried, in the order they
    were tried; ``found`` is false exactly when ``candidates`` is empty,
    and then ``warnings``/``incomplete_reasons`` say what was and was not
    searched.
    """

    query: str = ""
    keywords: List[str] = field(default_factory=list)
    candidates: List[Location] = field(default_factory=list)
    complete: bool = True
    incomplete_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    elapsed_ms: int = 0

    @property
    def found(self) -> bool:
        return bool(self.candidates)

    def add_reason(self, reason: str) -> None:
        if reason not in self.incomplete_reasons:
            self.incomplete_reasons.append(reason)
        self.complete = False

    def to_dict(self) -> Dict[str, Any]:
        return {"query": self.query, "keywords": list(self.keywords),
                "candidates": [item.to_dict() for item in self.candidates],
                "found": self.found, "complete": self.complete,
                "incomplete_reasons": list(self.incomplete_reasons),
                "warnings": list(self.warnings),
                "elapsed_ms": self.elapsed_ms}


# ----------------------------------------------------------------------
# Impact (F3-B)
# ----------------------------------------------------------------------
@dataclass
class ImpactReport:
    """A hint about what a change may touch — never a guarantee.

    ``risk`` is a deterministic grade of the local facts collected
    (``RISK_*``); ``reasons`` lists each rule that fired; ``complete`` says
    whether every project file could be examined (see
    :class:`ReferenceReport`). ``affected_files`` / ``affected_symbols``
    are sorted and de-duplicated. ``unknown`` risk is used when the facts
    are too incomplete to grade, never as a silent default for "low".
    """

    change_points: List[str] = field(default_factory=list)
    risk: str = RISK_UNKNOWN
    affected_files: List[str] = field(default_factory=list)
    affected_symbols: List[str] = field(default_factory=list)
    reference_count: int = 0
    fan_in: int = 0
    reasons: List[str] = field(default_factory=list)
    complete: bool = True
    incomplete_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.risk not in IMPACT_RISKS:
            raise ValueError(f"unknown risk {self.risk!r}")

    def add_reason(self, reason: str) -> None:
        if reason not in self.incomplete_reasons:
            self.incomplete_reasons.append(reason)
        self.complete = False

    def to_dict(self) -> Dict[str, Any]:
        return {"change_points": list(self.change_points), "risk": self.risk,
                "affected_files": list(self.affected_files),
                "affected_symbols": list(self.affected_symbols),
                "reference_count": self.reference_count, "fan_in": self.fan_in,
                "reasons": list(self.reasons), "complete": self.complete,
                "incomplete_reasons": list(self.incomplete_reasons),
                "warnings": list(self.warnings)}


__all__ = [
    "ANALYSIS_VERSION", "CODE_CLASS", "CODE_FUNCTION", "CODE_METHOD",
    "CODE_VARIABLE", "SYMBOL_KINDS", "PARSE_AST", "PARSE_REGEX",
    "REF_IMPORT", "REF_DEFINITION", "REF_CALL", "REF_USE", "REF_TEXT",
    "REFERENCE_KINDS", "RISK_LOW", "RISK_MEDIUM", "RISK_HIGH",
    "RISK_UNKNOWN", "IMPACT_RISKS", "INCOMPLETE_WALK_REFUSED",
    "INCOMPLETE_CONFIRM_LIMIT", "INCOMPLETE_UNRESOLVED_IMPORT",
    "TRUNCATED_CHARS", "TRUNCATED_FILES", "TRUNCATED_TIME",
    "TRUNCATED_FILE_CONTENT", "TRUNCATED_PLATFORM",
    "Symbol", "ImportEdge", "Skipped", "StructureIndex",
    "SymbolRef", "ReferenceReport", "ImportGraph", "ModuleEdge",
    "Location", "ImpactReport",
]
