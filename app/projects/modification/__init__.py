"""Local modification plans (Task F4-A): diff snippet -> checked plan.

Pure and read-only: nothing here opens a project file, calls a model or
touches the database. A plan is built from text the caller already read
through F2; only :mod:`app.projects.file_write` writes.
"""
from .models import (
    ApplyOutcome, CODE_PLAN_BAD_HUNK, CODE_PLAN_CONTEXT_MISMATCH,
    CODE_PLAN_LINE_ENDING, CODE_PLAN_NO_DIFF, CODE_PLAN_NOT_ENCODABLE,
    CODE_PLAN_TOO_LARGE, CODE_PLAN_UNCHANGED, CODE_PLAN_UNVERIFIED_DIFF,
    MODIFICATION_VERSION, ModificationPlan, ModificationRefusal, PLAN_CODES,
    UndoOutcome, plan_or_refusal,
)
from .plan import EOL_CRLF, EOL_LF, build_plan, render_diff, source_lines

__all__ = [
    "ApplyOutcome", "CODE_PLAN_BAD_HUNK", "CODE_PLAN_CONTEXT_MISMATCH",
    "CODE_PLAN_LINE_ENDING", "CODE_PLAN_NO_DIFF", "CODE_PLAN_NOT_ENCODABLE",
    "CODE_PLAN_TOO_LARGE", "CODE_PLAN_UNCHANGED",
    "CODE_PLAN_UNVERIFIED_DIFF", "EOL_CRLF", "EOL_LF",
    "MODIFICATION_VERSION", "ModificationPlan", "ModificationRefusal",
    "PLAN_CODES", "UndoOutcome", "build_plan", "plan_or_refusal",
    "render_diff", "source_lines",
]
