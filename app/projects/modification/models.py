"""Value types of the local modification layer (Task F4-A).

Frozen dataclasses with ``to_dict()``, like the analysis layer's: no ORM,
no provider types, no file handles. A :class:`ModificationPlan` is the only
thing the write endpoint accepts — the model's text lives in it only as
the resulting content, after the local hunk check produced it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

MODIFICATION_VERSION = "1.0"

#: Why a plan could not be built (``ModificationRefusal.code``). These are
#: plan-side refusals; the write layer has its own stable codes.
CODE_PLAN_NO_DIFF = "plan_no_diff"
CODE_PLAN_UNVERIFIED_DIFF = "plan_unverified_diff"
CODE_PLAN_UNCHANGED = "plan_unchanged"
CODE_PLAN_BAD_HUNK = "plan_bad_hunk"
CODE_PLAN_CONTEXT_MISMATCH = "plan_context_mismatch"
CODE_PLAN_NOT_ENCODABLE = "plan_not_encodable"
CODE_PLAN_LINE_ENDING = "plan_line_ending"
CODE_PLAN_TOO_LARGE = "plan_too_large"

PLAN_CODES: Tuple[str, ...] = (
    CODE_PLAN_NO_DIFF, CODE_PLAN_UNVERIFIED_DIFF, CODE_PLAN_UNCHANGED,
    CODE_PLAN_BAD_HUNK, CODE_PLAN_CONTEXT_MISMATCH, CODE_PLAN_NOT_ENCODABLE,
    CODE_PLAN_LINE_ENDING, CODE_PLAN_TOO_LARGE)


@dataclass(frozen=True)
class ModificationPlan:
    """One file's proposed new content, checked locally and not yet written.

    ``sha256_before`` is the hash of the bytes the plan was built from —
    the write layer refuses when the file no longer hashes to it. The plan
    is immutable; building another state means building another plan.
    """

    path: str                       # project-relative, POSIX separators
    original_text: str              # as read (line endings normalised)
    new_text: str                   # what would be written
    unified_diff: str               # whole-file diff, ``\n`` line endings
    sha256_before: str
    sha256_after: str               # hash of the encoded new content
    line_ending: str                # ``lf`` / ``crlf`` of the original
    original_lines: int = 0
    new_lines: int = 0
    suggestion_title: str = ""      # provenance, for the page's header

    @property
    def line_delta(self) -> int:
        return self.new_lines - self.original_lines

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "sha256_before": self.sha256_before,
            "sha256_after": self.sha256_after,
            "line_ending": self.line_ending,
            "original_lines": self.original_lines,
            "new_lines": self.new_lines,
            "line_delta": self.line_delta,
            "suggestion_title": self.suggestion_title,
        }


@dataclass(frozen=True)
class ModificationRefusal:
    """Why no plan exists: a stable code and a fixed reason."""

    code: str
    detail: str = ""
    path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "detail": self.detail, "path": self.path}


@dataclass(frozen=True)
class ApplyOutcome:
    """What the apply endpoint did, stated as facts.

    ``written`` is true only after the write layer reported a write; a
    refusal carries its stable ``code`` and leaves the file untouched.
    """

    path: str
    written: bool = False
    verified: bool = False
    sha256_before: str = ""
    sha256_after: str = ""
    written_bytes: int = 0
    code: str = ""
    undo_available: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path, "written": self.written,
            "verified": self.verified, "sha256_before": self.sha256_before,
            "sha256_after": self.sha256_after,
            "written_bytes": self.written_bytes, "code": self.code,
            "undo_available": self.undo_available,
        }


@dataclass(frozen=True)
class UndoOutcome:
    """The result of "撤销上次修改"."""

    path: str
    undone: bool = False
    verified: bool = False
    code: str = ""
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"path": self.path, "undone": self.undone,
                "verified": self.verified, "code": self.code,
                "detail": self.detail}


def plan_or_refusal(value: Optional[object]) -> Dict[str, Any]:
    """Uniform shape for the presenter, whether a plan or a refusal."""
    if isinstance(value, (ModificationPlan, ModificationRefusal)):
        result = value.to_dict()
        result["ok"] = isinstance(value, ModificationPlan)
        return result
    return {"ok": False, "code": CODE_PLAN_NO_DIFF, "detail": "no plan",
            "path": ""}


__all__ = [
    "ApplyOutcome", "CODE_PLAN_BAD_HUNK", "CODE_PLAN_CONTEXT_MISMATCH",
    "CODE_PLAN_LINE_ENDING", "CODE_PLAN_NO_DIFF", "CODE_PLAN_NOT_ENCODABLE",
    "CODE_PLAN_TOO_LARGE", "CODE_PLAN_UNCHANGED", "CODE_PLAN_UNVERIFIED_DIFF",
    "MODIFICATION_VERSION", "ModificationPlan", "ModificationRefusal",
    "PLAN_CODES", "UndoOutcome", "plan_or_refusal",
]
