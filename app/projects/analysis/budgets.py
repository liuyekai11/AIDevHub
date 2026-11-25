"""Limits for one local analysis pass (Task F3-A).

Two independent budgets, both fixed defaults (decided by the user for F3 —
there is no settings UI for them):

* ``max_chars`` — how much structure text the pass may collect (the
  fixed default of 20 000 decided for F3; no settings UI). Each file is
  charged 200 + 120 per symbol + 80 per import; a file that would overflow
  is listed as skipped (``structure_budget``) and the pass stops. It never
  silently claims a complete index.
* ``max_files`` / ``max_seconds`` — how many files and how long the pass
  may spend, so a large or slow project ends instead of hanging.

Skipped or cut work is always recorded (``truncated`` + reason), in the
same spirit as F2's search budgets.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

#: Reasons a pass stops early; the same stable strings ``models`` exports
#: so the index and its budget never disagree on what "truncated" means.
from .models import TRUNCATED_CHARS, TRUNCATED_FILES, TRUNCATED_TIME

#: Structure text one pass may collect (characters).
DEFAULT_MAX_STRUCTURE_CHARS = 20_000

#: Files one pass may analyse.
DEFAULT_MAX_ANALYSIS_FILES = 2_000

#: Wall-clock ceiling of one pass, in seconds.
DEFAULT_MAX_ANALYSIS_SECONDS = 20.0

#: How much reference / impact summary text one F3-B report may hold (the
#: fixed 8 000 decided for F3, no settings UI).
DEFAULT_MAX_SUMMARY_CHARS = 8_000

#: How many project files the F3-B confirmation search may look at, and how
#: many files may be read to confirm a match the index did not cover. Both
#: are per-``lookup`` limits; the pass reports what it did not confirm.
DEFAULT_MAX_CONFIRM_FILES = 400
DEFAULT_MAX_CONFIRM_READS = 40

#: The largest single read the structure / reference pass may ask F2 for
#: (bytes). F2 keeps the per-read ceiling as a parameter (``max_chars``) and
#: always enforces its own ``max_file_bytes``; this is the F3-side cap and
#: never exceeds F2's default 256 KiB file ceiling.
MAX_STRUCTURE_READ_CHARS = 256 * 1024


@dataclass(frozen=True)
class StructureBudget:
    """Limits of one structure pass; every limit is independent."""

    max_chars: int = DEFAULT_MAX_STRUCTURE_CHARS
    max_files: int = DEFAULT_MAX_ANALYSIS_FILES
    max_seconds: float = DEFAULT_MAX_ANALYSIS_SECONDS

    def __post_init__(self) -> None:
        if self.max_chars < 0 or self.max_files < 0 or self.max_seconds < 0:
            raise ValueError("budget limits cannot be negative")


class BudgetMeter:
    """Tracks one pass against its :class:`StructureBudget`.

    ``exhausted`` names the first limit that was reached (``None`` while
    there is room). The clock can be injected for deterministic tests.
    """

    def __init__(self, budget: Optional[StructureBudget] = None, *,
                 clock: Optional[Callable[[], float]] = None) -> None:
        self.budget = budget or StructureBudget()
        self._clock = clock or time.monotonic
        self._started = self._clock()
        self.chars_used = 0
        self.files_used = 0
        self.stopped: Optional[str] = None

    # ------------------------------------------------------------------
    @property
    def elapsed(self) -> float:
        return max(0.0, self._clock() - self._started)

    @property
    def exhausted(self) -> Optional[str]:
        """Whether no further file may be accepted, and the reason.

        A full file count (*files*) is reported before the character budget:
        it is the limit that actually stops the pass, whatever the charge of
        the last file happened to be.
        """
        if self.files_used >= self.budget.max_files:
            return TRUNCATED_FILES
        if self.chars_used >= self.budget.max_chars:
            return TRUNCATED_CHARS
        if self.elapsed >= self.budget.max_seconds:
            return TRUNCATED_TIME
        return None

    @property
    def reached(self) -> Optional[str]:
        """The limit the *last accepted file* brought the pass to, if any.

        This is what makes an index honest: a file that exactly fills the
        character budget, or a pass whose file count hits its ceiling, had
        to stop there — later files were not analysed, so the index is
        partial even though nothing was dropped explicitly.
        """
        if self.files_used >= self.budget.max_files:
            return TRUNCATED_FILES
        if self.chars_used >= self.budget.max_chars:
            return TRUNCATED_CHARS
        return None

    @property
    def reason(self) -> Optional[str]:
        """Why the pass is partial: a stopped limit, else one just reached."""
        return self.stopped or self.reached

    @property
    def chars_left(self) -> int:
        return max(0, self.budget.max_chars - self.chars_used)

    def record_file(self, chars: int) -> bool:
        """Charge one file's structure text; return whether it fitted.

        The charge is taken when it fits. A charge that would overflow the
        budget leaves ``chars_used`` untouched and returns ``False``: the
        caller names that file as skipped by budget and stops the pass.
        """
        used = max(0, int(chars))
        if self.exhausted is not None or used > self.chars_left:
            return False
        self.chars_used += used
        self.files_used += 1
        return True

    def adjust(self, delta: int) -> int:
        """Add (or, for a negative ``delta``, refund) structure characters.

        The total never drops below zero: a refund can only give back what
        was charged. A positive adjustment past the budget is allowed —
        the file was read already, and stopping it would only lose the
        structure the pass paid for; the limit is still reported as
        reached (see :attr:`reached`).
        """
        if delta < 0:
            self.chars_used = max(0, self.chars_used + int(delta))
            return delta
        self.chars_used += max(0, int(delta))
        return delta

    def stop(self, reason: Optional[str] = None) -> None:
        """Pin the reason the pass stopped (the first one wins)."""
        if self.stopped is None:
            self.stopped = reason or self.exhausted or TRUNCATED_TIME

    def to_dict(self) -> dict:
        return {"max_chars": self.budget.max_chars,
                "max_files": self.budget.max_files,
                "max_seconds": self.budget.max_seconds,
                "chars_used": self.chars_used,
                "files_used": self.files_used,
                "elapsed_ms": int(self.elapsed * 1000)}


__all__ = [
    "DEFAULT_MAX_STRUCTURE_CHARS", "DEFAULT_MAX_ANALYSIS_FILES",
    "DEFAULT_MAX_ANALYSIS_SECONDS", "DEFAULT_MAX_SUMMARY_CHARS",
    "DEFAULT_MAX_CONFIRM_FILES", "DEFAULT_MAX_CONFIRM_READS",
    "MAX_STRUCTURE_READ_CHARS", "TRUNCATED_CHARS", "TRUNCATED_FILES",
    "TRUNCATED_TIME", "StructureBudget", "BudgetMeter",
]
