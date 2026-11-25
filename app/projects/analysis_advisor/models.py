"""Value types of AI modification advice (Task F3-C).

The advisor is the first F3 stage that talks to a model, so every type here
carries the distinction the earlier stages established: a fact the local
analysis verified (``verified``), a claim the model made that local facts
support only partially (``inferred``), and a claim nothing could verify
(``unknown``). Nothing is ever upgraded — a model citation is checked
against the fact pack or demoted, and a demoted item keeps the reason it was
demoted.

All dataclasses are frozen and plain (``to_dict()``); no ORM object, no
provider type and no prompt text crosses this boundary.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

ADVISOR_VERSION = "1.0"

#: Evidence levels of one advice item, in the order the UI should show them.
EVIDENCE_VERIFIED = "verified"
EVIDENCE_INFERRED = "inferred"
EVIDENCE_UNKNOWN = "unknown"
ADVICE_EVIDENCE_LEVELS: Tuple[str, ...] = (
    EVIDENCE_VERIFIED, EVIDENCE_INFERRED, EVIDENCE_UNKNOWN)

#: Change kinds a suggestion may declare.
CHANGE_FIX = "fix"
CHANGE_REFACTOR = "refactor"
CHANGE_DEFENSIVE = "defensive"
CHANGE_TEST = "test"
CHANGE_KINDS: Tuple[str, ...] = (
    CHANGE_FIX, CHANGE_REFACTOR, CHANGE_DEFENSIVE, CHANGE_TEST)

#: Why one citation the model made did not survive checking. Stable
#: strings; the UI may show the kind as-is.
#: A cited path is not among the indexed files.
MISMATCH_UNKNOWN_PATH = "unknown_path"
#: A cited ``path:line`` names an indexed file but a line the local pass
#: never produced for it.
MISMATCH_LINE_NOT_CITED = "line_not_in_facts"
#: A diff hunk position is beyond the file's indexed length.
MISMATCH_LINE_OUT_OF_RANGE = "line_out_of_range"
#: A cited symbol is not among the indexed definitions.
MISMATCH_UNKNOWN_SYMBOL = "unknown_symbol"
#: The snippet's file is not among the indexed files.
MISMATCH_DIFF_UNKNOWN_FILE = "diff_unknown_file"
#: The snippet has no removed or added line at all.
MISMATCH_DIFF_EMPTY_HUNK = "diff_empty_hunk"
#: A removed or context line does not equal the indexed source at the
#: hunk's position (only ``+`` added lines go unchecked — they *are* the
#: proposal).
MISMATCH_DIFF_REMOVED_LINE = "diff_removed_line_unverified"

#: Status of one advice answer. ``no_facts``: the local pass had nothing
#: to reason on and the model was never called. ``insufficient``: the
#: model answered but proposed no change (its unknowns carry what was
#: missing).
STATUS_ANSWERED = "answered"
STATUS_NO_FACTS = "no_facts"
STATUS_INSUFFICIENT = "insufficient"


@dataclass(frozen=True)
class Mismatch:
    """One model citation that local facts could not confirm.

    ``kind`` is a ``MISMATCH_*`` constant and ``where`` the citation as the
    model wrote it (``loader.py:42``, ``Engine.run``, ``-- a/app.py``). The
    evidence of every item carrying a mismatch is demoted at most to
    ``inferred`` and the text of the mismatch is kept for the UI.
    """

    kind: str
    where: str = ""
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "where": self.where, "detail": self.detail}


@dataclass(frozen=True)
class AdviceItem:
    """One explained fact in the advisor's answer.

    ``evidence`` is ``verified`` only when at least one citation was
    confirmed and none failed; a demoted item says why in ``mismatches``.
    """

    text: str
    evidence: str = EVIDENCE_UNKNOWN
    basis: Tuple[str, ...] = ()
    mismatches: Tuple[Mismatch, ...] = ()

    @property
    def demoted(self) -> bool:
        return bool(self.mismatches)

    def to_dict(self) -> Dict[str, Any]:
        return {"text": self.text, "evidence": self.evidence,
                "basis": list(self.basis),
                "mismatches": [item.to_dict() for item in self.mismatches]}


#: ``kind`` values that render verbatim rather than with a prefix.
_VERBATIM_KINDS = frozenset(("hunk", "meta"))


@dataclass(frozen=True)
class DiffHunkLine:
    """One line of a proposed diff snippet, as the model wrote it.

    ``kind`` is ``"hunk"`` (a ``@@`` header, kept verbatim), ``" "``
    (context), ``"-"`` (removed) or ``"+"`` (added). Context and removed
    lines are checked against the indexed source; added lines are the
    proposal itself and never are.
    """

    kind: str
    text: str

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "text": self.text}

    @property
    def rendered(self) -> str:
        if self.kind in _VERBATIM_KINDS:
            return self.text
        return self.kind + self.text


@dataclass(frozen=True)
class DiffSnippet:
    """One unified-diff-style hunk, checked against the indexed files.

    ``path`` must be an indexed file; every context line must equal the
    source line at its position (or the hunk is reported as unverified).
    The snippet is display-only: nothing writes it anywhere.
    """

    path: str
    header: str
    lines: Tuple[DiffHunkLine, ...] = ()
    verified: bool = False
    mismatches: Tuple[Mismatch, ...] = ()

    @property
    def removed_lines(self) -> Tuple[str, ...]:
        return tuple(line.text for line in self.lines if line.kind == "-")

    @property
    def added_lines(self) -> Tuple[str, ...]:
        return tuple(line.text for line in self.lines if line.kind == "+")

    def rendered(self) -> str:
        parts: List[str] = []
        header = self.header
        if header.startswith("--- "):
            # Rebuild the paired +++ line the model wrote; the snippet is
            # display-only, so the pair is shown as it was given.
            parts.append(header)
            parts.append("+++ " + header[4:].replace("a/", "b/", 1)
                         if header[4:].startswith("a/")
                         else "+++ " + header[4:])
        elif header:
            parts.append(header)
        parts.extend(line.rendered for line in self.lines)
        return "\n".join(parts)

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "header": self.header,
                "lines": [line.to_dict() for line in self.lines],
                "verified": self.verified,
                "mismatches": [item.to_dict() for item in self.mismatches],
                "rendered": self.rendered()}


@dataclass(frozen=True)
class Suggestion:
    """One proposed change, with its evidence and its checked diff.

    ``evidence`` is ``verified`` only when every file, symbol and line the
    suggestion cites exists in the indexed facts and a diff it carries
    (if any) verified. ``confidence`` is the model's own claim, kept
    separate from what local facts prove.
    """

    title: str
    change_kind: str = CHANGE_FIX
    problem: str = ""
    approach: str = ""
    target_files: Tuple[str, ...] = ()
    target_symbols: Tuple[str, ...] = ()
    rationale: str = ""
    snippets: Tuple[DiffSnippet, ...] = ()
    risks: Tuple[str, ...] = ()
    evidence: str = EVIDENCE_UNKNOWN
    confidence: str = ""
    basis: Tuple[str, ...] = ()
    mismatches: Tuple[Mismatch, ...] = ()

    def __post_init__(self) -> None:
        if self.change_kind not in CHANGE_KINDS:
            raise ValueError(f"unknown change kind {self.change_kind!r}")

    @property
    def display_only(self) -> bool:
        """Always true: a snippet is shown, never applied (decision 5)."""
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {"title": self.title, "change_kind": self.change_kind,
                "problem": self.problem, "approach": self.approach,
                "target_files": list(self.target_files),
                "target_symbols": list(self.target_symbols),
                "rationale": self.rationale,
                "snippets": [item.to_dict() for item in self.snippets],
                "risks": list(self.risks), "evidence": self.evidence,
                "confidence": self.confidence, "basis": list(self.basis),
                "mismatches": [item.to_dict() for item in self.mismatches],
                "display_only": True}


@dataclass(frozen=True)
class FactPack:
    """The local facts one advice call is built on, before prompting.

    ``files`` are the indexed paths, ``symbols`` every ``Symbol.to_dict()``
    as ``(path, line, qualname)`` tuples, ``citations`` every ``path:line``
    a reference or location produced, ``limits_truncated`` the budget limits
    that cut the facts (empty when nothing was cut). The pack is what a
    model citation is checked against — never the prompt text.
    """

    project_id: int = 0
    question: str = ""
    intent: str = ""
    files: Tuple[str, ...] = ()
    symbols: Tuple[Tuple[str, int, str], ...] = ()
    citations: Tuple[str, ...] = ()
    keywords: Tuple[str, ...] = ()
    index_truncated: bool = False
    index_reason: Optional[str] = None
    files_skipped: Tuple[str, ...] = ()
    limits_truncated: Tuple[str, ...] = ()
    render_chars: int = 0

    @property
    def empty(self) -> bool:
        return not self.files

    def has_citation(self, path: str, line: int) -> bool:
        return f"{path}:{int(line)}" in self.citations

    def has_symbol(self, name: str) -> bool:
        """Whether ``name`` is a bare symbol or a qualname of any symbol."""
        return any(symbol[2] == name or symbol[2].rsplit(".", 1)[-1] == name
                   for symbol in self.symbols)

    def to_dict(self) -> Dict[str, Any]:
        return {"project_id": self.project_id, "question": self.question,
                "intent": self.intent, "files": list(self.files),
                "symbols": [list(item) for item in self.symbols],
                "citations": list(self.citations),
                "keywords": list(self.keywords),
                "index_truncated": self.index_truncated,
                "index_reason": self.index_reason,
                "files_skipped": list(self.files_skipped),
                "limits_truncated": list(self.limits_truncated),
                "render_chars": self.render_chars}


@dataclass(frozen=True)
class AnalysisAdvice:
    """The advisor's answer about one question on one project.

    ``status`` is ``answered``, ``no_facts`` (the local pass found nothing
    to reason about — the model was never asked) or ``insufficient`` (the
    model itself said the facts did not support an answer). ``unknowns``
    lists what could not be established; ``warnings`` what limits the
    answer. ``display_only`` is the constant promise that nothing here was
    written anywhere.
    """

    project_id: int
    question: str
    intent: str = ""
    status: str = "answered"
    summary: str = ""
    problem_statement: str = ""
    locations: Tuple[AdviceItem, ...] = ()
    suggestions: Tuple[Suggestion, ...] = ()
    unknowns: Tuple[AdviceItem, ...] = ()
    impact_risk: str = ""
    impact_files: Tuple[str, ...] = ()
    facts: Optional[FactPack] = None
    warnings: Tuple[str, ...] = ()
    model_info: Dict[str, Any] = field(default_factory=dict)
    elapsed_ms: int = 0
    created_at: Optional[str] = None
    advisor_version: str = ADVISOR_VERSION

    @property
    def answered(self) -> bool:
        return self.status == "answered"

    def to_dict(self) -> Dict[str, Any]:
        return {"project_id": self.project_id, "question": self.question,
                "intent": self.intent, "status": self.status,
                "summary": self.summary,
                "problem_statement": self.problem_statement,
                "locations": [item.to_dict() for item in self.locations],
                "suggestions": [item.to_dict() for item in self.suggestions],
                "unknowns": [item.to_dict() for item in self.unknowns],
                "impact_risk": self.impact_risk,
                "impact_files": list(self.impact_files),
                "facts": self.facts.to_dict() if self.facts else None,
                "warnings": list(self.warnings),
                "model_info": dict(self.model_info),
                "elapsed_ms": self.elapsed_ms,
                "created_at": self.created_at,
                "advisor_version": self.advisor_version,
                "display_only": True}


__all__ = [
    "ADVICE_EVIDENCE_LEVELS", "ADVISOR_VERSION", "CHANGE_DEFENSIVE",
    "CHANGE_FIX", "CHANGE_KINDS", "CHANGE_REFACTOR", "CHANGE_TEST",
    "EVIDENCE_INFERRED", "EVIDENCE_UNKNOWN", "EVIDENCE_VERIFIED",
    "MISMATCH_DIFF_EMPTY_HUNK", "MISMATCH_DIFF_REMOVED_LINE",
    "MISMATCH_DIFF_UNKNOWN_FILE", "MISMATCH_LINE_NOT_CITED",
    "MISMATCH_LINE_OUT_OF_RANGE", "MISMATCH_UNKNOWN_PATH",
    "MISMATCH_UNKNOWN_SYMBOL", "STATUS_ANSWERED", "STATUS_INSUFFICIENT",
    "STATUS_NO_FACTS",
    "AdviceItem", "AnalysisAdvice", "DiffHunkLine", "DiffSnippet",
    "FactPack", "Mismatch", "Suggestion",
]
