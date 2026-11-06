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
from typing import Any, Dict, List, Optional, Protocol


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
        """Stable, JSON-ready mapping (fixed key order, sorted lists)."""
        return {
            "kind": self.kind,
            "name": self.name,
            "language": self.language,
            "framework": self.framework,
            "package_manager": self.package_manager,
            "version": self.version,
            "module": self.module,
            "evidence": sorted(set(self.evidence)),
            "tools": sorted(set(self.tools)),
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


__all__ = ["ProjectAdapter", "ProjectInfo", "STACK_KINDS", "TechStack"]
