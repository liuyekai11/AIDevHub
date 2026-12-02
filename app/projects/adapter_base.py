"""Base types for project adapters.

An adapter recognises one *kind* of project (Python, Unity, Web, ...) from a
small, explicit set of manifest files and reports what it found as
:class:`TechStack` entries. Adapters never execute project code, never
install anything, never touch the network and never walk the whole source
tree: they read manifest files by name (see
:mod:`app.projects.adapters.manifest_files`) within a size limit.

:class:`TechStack` is JSON-serialisable and round-trips through
``TechStack.from_dict(entry.to_dict())``. Stored ``detected_stack`` is a
*list* of these objects (one project may hold several stacks).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Sequence


#: Recognition kinds. ``TechStack.kind`` is one of these; ``"unknown"`` is
#: never emitted by an adapter.
STACK_KINDS = ("python", "unity", "web")

#: Field names written to JSON, in output order. Kept stable so stored
#: records diff cleanly between runs.
_TECH_STACK_FIELDS = (
    "kind",
    "name",
    "language",
    "framework",
    "package_manager",
    "version",
    "module",
    "evidence",
    "tools",
    "confidence",
)


@dataclass
class TechStack:
    """One recognised technology in a project.

    ``kind``   adapter family: ``"python"``, ``"unity"`` or ``"web"``.
    ``name``   human label: ``"Python"``, ``"Django"``, ``"React"``, ``"Unity"``.
    ``language``        primary language of this stack or ``None`` (a Unity
                        project reports the ``C#`` stack, not a second
                        "Unity" language row).
    ``framework``       framework named by manifest evidence or ``None``.
    ``package_manager`` ``"poetry"``, ``"npm"``, ... or ``None``.
    ``version``         version declared by the manifest (Python
                        ``requires-python``, Unity editor version, React
                        dependency version) or ``None``. Never guessed.
    ``module``          relative POSIX path of the directory that holds the
                        manifest (``""`` for the project root) so a monorepo
                        keeps each package distinguishable.
    ``evidence``        relative POSIX paths of the files that produced this
                        entry. Always non-empty.
    ``tools``           extra recognised tooling (``"typescript"``,
                        ``"vite"``, ``"urp"``, ``"poetry"``, ...), sorted.
    ``confidence``      ``1.0`` when only unambiguous markers were found,
                        otherwise a lower value proportional to how many
                        required markers are present.
    """

    kind: str
    name: str
    evidence: List[str]
    confidence: float
    language: Optional[str] = None
    framework: Optional[str] = None
    package_manager: Optional[str] = None
    version: Optional[str] = None
    module: str = ""
    tools: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Stable, JSON-ready mapping (fixed key order, sorted lists).

        The adapter bookkeeping entry (see :func:`is_encoded_control`) is
        dropped, so a persisted record is exactly what it was before that
        encoding existed; the live object keeps it.
        """
        return {
            "kind": self.kind,
            "name": self.name,
            "language": self.language,
            "framework": self.framework,
            "package_manager": self.package_manager,
            "version": self.version,
            "module": self.module,
            "evidence": sorted(set(self.evidence)),
            "tools": [tool for tool in sorted(set(self.tools))
                      if not is_encoded_control(tool)],
            "confidence": round(float(self.confidence), 3),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["TechStack"]:
        """Rebuild an entry from stored JSON.

        Returns ``None`` for anything that is not a recognisable entry rather
        than raising, so a hand-edited or older record cannot break readers.
        """
        if not isinstance(data, dict):
            return None
        kind = data.get("kind")
        name = data.get("name")
        if not isinstance(kind, str) or not isinstance(name, str):
            return None
        evidence = [str(item) for item in data.get("evidence") or []
                    if isinstance(item, (str, int, float))]
        tools = [str(item) for item in data.get("tools") or []
                 if isinstance(item, (str, int, float))]
        try:
            confidence = float(data.get("confidence", 1.0))
        except (TypeError, ValueError):
            confidence = 0.0
        return cls(
            kind=kind, name=name, evidence=evidence,
            confidence=confidence,
            language=_optional_str(data.get("language")),
            framework=_optional_str(data.get("framework")),
            package_manager=_optional_str(data.get("package_manager")),
            version=_optional_str(data.get("version")),
            module=_optional_str(data.get("module")) or "",
            tools=tools)

    @staticmethod
    def sort_key(stack: "TechStack"):
        """Total order used everywhere results are listed.

        Sorted by kind (adapter family), then module (root first), then name,
        so the output never depends on adapter registration order.
        """
        return (stack.kind, stack.module, stack.name)

    @staticmethod
    def serialise(stacks: List["TechStack"]) -> List[Dict[str, Any]]:
        """List of dicts in the canonical order."""
        return [stack.to_dict() for stack in sorted(stacks,
                                                    key=TechStack.sort_key)]

    @staticmethod
    def deserialise(value: Any) -> List["TechStack"]:
        """Tolerant reader for a stored ``detected_stack`` value.

        Accepts the canonical list, a single legacy dict, JSON text of
        either, or ``None``. Unrecognisable entries are dropped.
        """
        import json

        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return []
        if isinstance(value, dict):
            value = [value]
        if not isinstance(value, list):
            return []
        stacks = [TechStack.from_dict(item) for item in value]
        return [stack for stack in stacks if stack is not None]

    @staticmethod
    def deserialize_stack(value: Any) -> Optional["TechStack"]:
        """Single entry from :meth:`to_dict`; ``None`` when unrecognisable."""
        return TechStack.from_dict(value)


def _optional_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


#: Version of the :class:`ProjectStack` layout.
STACK_SCHEMA_VERSION = "1.0"

#: Prefix of the single ``TechStack.tools`` entry that carries an adapter's
#: declared script names (see :func:`encode_entry_points`). Starts with a
#: control character so no real tool label can collide with it.
_ENTRY_POINTS_PREFIX = "\x1eentry-points:"
#: Separator between script names in that entry.
ENTRY_POINT_SEPARATOR = "\x1f"


@dataclass
class ProjectStack:
    """The design's ``TechStack``: one project-level stack verdict (P1.4-A).

    Distinct from :class:`TechStack` above, which is the multi-entry
    ``detected_stack`` record the services and context builder use today.
    Both exist on purpose: this one answers "what kind of project is this
    folder?" for ``AdapterRegistry.detect`` and the project ``type``;
    :class:`TechStack` describes every stack recognised in a (possibly
    monorepo) tree. Neither replaces the other.
    """

    language: Optional[str] = None
    framework: Optional[str] = None
    package_manager: Optional[str] = None
    python_version: Optional[str] = None
    #: Declared entry points (script names, module paths), in declared order.
    entry_points: List[str] = field(default_factory=list)
    #: 0.0–1.0: how sure the adapter is that this verdict is right.
    confidence: float = 0.0

    def __post_init__(self) -> None:
        self.entry_points = [str(item) for item in self.entry_points or []]

    def to_dict(self) -> Dict[str, Any]:
        """Stable, JSON-ready mapping (fixed key order)."""
        return {
            "language": self.language,
            "framework": self.framework,
            "package_manager": self.package_manager,
            "python_version": self.python_version,
            "entry_points": list(self.entry_points),
            "confidence": round(float(self.confidence), 3),
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["ProjectStack"]:
        """Rebuild a verdict from stored JSON; ``None`` when unrecognisable."""
        if not isinstance(data, dict):
            return None
        try:
            confidence = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        entry_points = data.get("entry_points") or []
        if not isinstance(entry_points, (list, tuple)):
            entry_points = []
        return cls(
            language=_optional_str(data.get("language")),
            framework=_optional_str(data.get("framework")),
            package_manager=_optional_str(data.get("package_manager")),
            python_version=_optional_str(data.get("python_version")),
            entry_points=[str(item) for item in entry_points],
            confidence=confidence)


def project_stack_from_evidence(
        stacks: Sequence["TechStack"], entry_points: Sequence[str] = ()
) -> Optional[ProjectStack]:
    """The project-level verdict implied by one adapter's ``stack()`` output.

    One analysis, two views (P1.4-B-α): an adapter parses its manifests once
    into :class:`TechStack` entries; the first entry — the root-most one in
    the adapter's own order — is the project's own stack, and this function
    turns it into a :class:`ProjectStack` without reading anything.

    Returns ``None`` both when nothing was recognised and when the first
    entry carries no identifying value. The guard rests on the per-project
    fields — framework, package manager, version, entry points — and not
    on ``language``, which every adapter fills from its family (Python,
    C#, JavaScript) whether or not it found a manifest. An adapter that
    builds an entry from config files alone (a stray ``vite.config.ts``)
    recognises something, but that entry has no framework, package
    manager or version to report, and a verdict that claimed the family
    language alone would tell a caller nothing (and would let one stray
    file type a directory as that family's project).

    ``language``, ``framework``, ``package_manager`` and ``confidence`` are
    copied verbatim, so the two views can never disagree. ``version`` is the
    Python version constraint for a ``"python"`` stack and stays ``None``
    for other kinds (a Unity editor version is not a Python version).
    ``entry_points`` are the caller's declared script entry points; ``None``
    is accepted and read as no entry points.
    """
    first = next(iter(stacks or ()), None)
    if first is None:
        return None
    if not (first.framework or first.package_manager or first.version
            or entry_points):
        return None
    return ProjectStack(
        language=first.language,
        framework=first.framework,
        package_manager=first.package_manager,
        python_version=first.version if first.kind == "python" else None,
        entry_points=[str(item) for item in entry_points or ()],
        confidence=first.confidence)


def encode_entry_points(names: Sequence[str]) -> str:
    """Script names as one ``tools`` entry, readable by
    :func:`decode_entry_points`.

    A script table's names are the only record of some data an adapter
    reports (``ProjectStack.entry_points``) but never shows. Encoding them
    as one NUL-free string keeps that data reachable without a second
    manifest read and without widening :class:`TechStack`.

    ``tools`` is persisted (``ProjectProfile.detected_stack``), so the
    control must never reach storage: :meth:`TechStack.to_dict` drops it,
    which keeps the stored JSON exactly what it was before this encoding
    existed. The cost is that entry points are available only on the live
    detection, which is the only place they are used.
    """
    return _ENTRY_POINTS_PREFIX + ENTRY_POINT_SEPARATOR.join(
        sorted({str(name) for name in names if str(name).strip()}))


def is_encoded_control(tool: Any) -> bool:
    """True for the ``tools`` entry :func:`encode_entry_points` produced.

    Dropped by :meth:`TechStack.to_dict` (never persisted); a hand-edited
    stored file that still holds one is read tolerantly — it stays an
    unknown tool there, never becoming a recognised one.
    """
    return isinstance(tool, str) and tool.startswith(_ENTRY_POINTS_PREFIX)


def decode_entry_points(stacks: Sequence["TechStack"]) -> List[str]:
    """The entry points an adapter encoded in its stacks, sorted.

    Searches every ``tools`` list; an adapter encodes at most one entry, and
    a hand-edited record is read tolerantly rather than raising.
    """
    for stack in stacks or ():
        for tool in getattr(stack, "tools", ()) or ():
            if is_encoded_control(tool):
                encoded = tool[len(_ENTRY_POINTS_PREFIX):]
                return [name for name in encoded.split(ENTRY_POINT_SEPARATOR)
                        if name]
    return []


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

    def stack(self, path: str) -> List[TechStack]:
        """Return the technology stacks recognised under ``path``."""

    def detect_project_stack(self, path: str) -> Optional[ProjectStack]:
        """Project-level verdict for ``path``; ``None`` when not recognised.

        Distinct from ``stack`` above (the multi-entry list) and from
        ``ProjectContextService.detect_stack`` (which detects and stores the
        multi-entry list for a registered project). An adapter implements
        this by reusing the :class:`TechStack` entries its own ``stack()``
        found — see :func:`project_stack_from_evidence` — so one analysis
        feeds both views.
        """


__all__ = [
    "ENTRY_POINT_SEPARATOR", "ProjectAdapter", "ProjectInfo", "ProjectStack",
    "STACK_KINDS", "STACK_SCHEMA_VERSION", "TechStack", "decode_entry_points",
    "encode_entry_points", "is_encoded_control",
    "project_stack_from_evidence",
]
