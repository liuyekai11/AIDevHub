"""Result shapes for AI project understanding (P1.5-A).

Everything here is a plain, JSON-ready dataclass: the service fills these
fields from the model's parsed JSON plus facts taken from the
:class:`~app.projects.project_context.ProjectContext`. This module never
reads the database, the filesystem or a provider.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

#: Version of the understanding layout. Bumping it signals a breaking change
#: for consumers of :class:`ProjectUnderstandingResult`.
UNDERSTANDING_SCHEMA_VERSION = "1.0"

#: Evidence markers. Every AI-produced statement is tagged with one so a
#: consumer can tell a stored fact from the model's reading of it.
EVIDENCE_DETECTED = "detected"      # written by a scanner, detector or Git
EVIDENCE_KNOWLEDGE = "knowledge"    # written by the user
EVIDENCE_INFERRED = "inferred"      # AI reasoning over the stored data
EVIDENCE_UNKNOWN = "unknown"        # nothing in the context supports it
EVIDENCE_LEVELS = (EVIDENCE_DETECTED, EVIDENCE_KNOWLEDGE, EVIDENCE_INFERRED,
                   EVIDENCE_UNKNOWN)

#: Keys of :class:`ProjectUnderstandingResult`, in ``to_dict`` order.
RESULT_FIELDS = (
    "schema_version",
    "project_id",
    "project_name",
    "overview",
    "architecture",
    "technical_stack_analysis",
    "core_modules",
    "dependencies",
    "project_status",
    "risks",
    "recommendations",
    "context_completeness",
    "knowledge_completeness",
    "context_warnings",
    "model_info",
    "generated_at",
)


def _iso(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if isinstance(value, datetime) else None


@dataclass(frozen=True)
class EvidenceItem:
    """One AI statement with the evidence level the model claimed.

    ``text`` is the statement in plain language. ``basis`` lists the stored
    facts the statement rests on (file names from ``technical_stack``
    evidence, knowledge titles, Git fields, ...); it is empty for
    ``unknown`` items and for conclusions the model marked as inference.
    """

    text: str
    evidence: str = EVIDENCE_UNKNOWN
    basis: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.evidence not in EVIDENCE_LEVELS:
            raise ValueError(f"unknown evidence level {self.evidence!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {"text": self.text, "evidence": self.evidence,
                "basis": list(self.basis)}


@dataclass(frozen=True)
class ModuleSummary:
    """One core module of the project as the model described it.

    ``roles`` are free-text responsibilities the model assigned. They are
    always ``inferred``: the context holds no per-directory facts.
    """

    name: str
    roles: Tuple[str, ...] = ()
    evidence: str = EVIDENCE_INFERRED
    basis: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.evidence not in EVIDENCE_LEVELS:
            raise ValueError(f"unknown evidence level {self.evidence!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {"name": self.name, "roles": list(self.roles),
                "evidence": self.evidence, "basis": list(self.basis)}


@dataclass
class ProjectUnderstandingResult:
    """Structured understanding of one project.

    ``project_id``, ``project_name``, the context status fields, ``model_info``
    and ``generated_at`` come from the application. Every other section comes
    from the model's JSON and keeps its evidence markers; nothing here is
    presented as a stored fact unless the marker says so.
    """

    project_id: int
    project_name: str
    overview: Optional[str] = None
    architecture: List[EvidenceItem] = field(default_factory=list)
    technical_stack_analysis: List[EvidenceItem] = field(default_factory=list)
    core_modules: List[ModuleSummary] = field(default_factory=list)
    dependencies: List[EvidenceItem] = field(default_factory=list)
    project_status: List[EvidenceItem] = field(default_factory=list)
    risks: List[EvidenceItem] = field(default_factory=list)
    recommendations: List[EvidenceItem] = field(default_factory=list)
    context_completeness: str = ""
    knowledge_completeness: str = ""
    context_warnings: List[str] = field(default_factory=list)
    model_info: Dict[str, Any] = field(default_factory=dict)
    generated_at: Optional[datetime] = None
    schema_version: str = UNDERSTANDING_SCHEMA_VERSION

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "project_name": self.project_name,
            "overview": self.overview,
            "architecture": [item.to_dict() for item in self.architecture],
            "technical_stack_analysis": [
                item.to_dict() for item in self.technical_stack_analysis],
            "core_modules": [item.to_dict() for item in self.core_modules],
            "dependencies": [item.to_dict() for item in self.dependencies],
            "project_status": [item.to_dict() for item in self.project_status],
            "risks": [item.to_dict() for item in self.risks],
            "recommendations": [
                item.to_dict() for item in self.recommendations],
            "context_completeness": self.context_completeness,
            "knowledge_completeness": self.knowledge_completeness,
            "context_warnings": list(self.context_warnings),
            "model_info": dict(self.model_info),
            "generated_at": _iso(self.generated_at),
        }

    def to_json(self, *, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent,
                          sort_keys=False)

    @classmethod
    def from_dict(cls, data: Any) -> "ProjectUnderstandingResult":
        if not isinstance(data, dict):
            raise ValueError("understanding result must be a JSON object")
        project_id = data.get("project_id")
        if not isinstance(project_id, int) or isinstance(project_id, bool):
            raise ValueError("understanding result needs an integer project_id")
        return cls(
            project_id=project_id,
            project_name=str(data.get("project_name") or ""),
            overview=_opt_text(data.get("overview")),
            architecture=_items(data.get("architecture")),
            technical_stack_analysis=_items(
                data.get("technical_stack_analysis")),
            core_modules=_modules(data.get("core_modules")),
            dependencies=_items(data.get("dependencies")),
            project_status=_items(data.get("project_status")),
            risks=_items(data.get("risks")),
            recommendations=_items(data.get("recommendations")),
            context_completeness=str(data.get("context_completeness") or ""),
            knowledge_completeness=str(
                data.get("knowledge_completeness") or ""),
            context_warnings=_str_list(data.get("context_warnings")),
            model_info=dict(data.get("model_info") or {}),
            generated_at=_parse_iso(data.get("generated_at")),
            schema_version=str(data.get("schema_version")
                               or UNDERSTANDING_SCHEMA_VERSION),
        )

    @classmethod
    def from_json(cls, text: Any) -> "ProjectUnderstandingResult":
        if not isinstance(text, str):
            raise ValueError("understanding result JSON must be a string")
        try:
            return cls.from_dict(json.loads(text))
        except ValueError as error:
            raise ValueError(
                f"understanding result JSON is invalid: {error}") from error


# ----------------------------------------------------------------------
# Tolerant readers for ``from_dict``
# ----------------------------------------------------------------------
def _opt_text(value: Any) -> Optional[str]:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _str_list(value: Any) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value if isinstance(item, str)]


def _basis(value: Any) -> Tuple[str, ...]:
    return tuple(str(item) for item in value
                 if isinstance(item, str)) if isinstance(
                     value, (list, tuple)) else ()


def _items(value: Any) -> List[EvidenceItem]:
    result: List[EvidenceItem] = []
    for item in value if isinstance(value, (list, tuple)) else []:
        if not isinstance(item, dict):
            continue
        text = _opt_text(item.get("text"))
        if text is None:
            continue
        result.append(EvidenceItem(
            text=text,
            evidence=_evidence(item.get("evidence")),
            basis=_basis(item.get("basis"))))
    return result


def _modules(value: Any) -> List[ModuleSummary]:
    result: List[ModuleSummary] = []
    for item in value if isinstance(value, (list, tuple)) else []:
        if not isinstance(item, dict):
            continue
        name = _opt_text(item.get("name"))
        if name is None:
            continue
        result.append(ModuleSummary(
            name=name,
            roles=tuple(role for role in _str_list(item.get("roles"))),
            evidence=_evidence(item.get("evidence")),
            basis=_basis(item.get("basis"))))
    return result


def _evidence(value: Any) -> str:
    return value if value in EVIDENCE_LEVELS else EVIDENCE_UNKNOWN


def _parse_iso(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


__all__ = [
    "EVIDENCE_DETECTED",
    "EVIDENCE_INFERRED",
    "EVIDENCE_KNOWLEDGE",
    "EVIDENCE_LEVELS",
    "EVIDENCE_UNKNOWN",
    "EvidenceItem",
    "ModuleSummary",
    "ProjectUnderstandingResult",
    "RESULT_FIELDS",
    "UNDERSTANDING_SCHEMA_VERSION",
]
