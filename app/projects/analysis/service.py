"""Local structure analysis of one project (Task F3-A / F3-B).

:class:`AnalysisService` turns a set of project-relative file paths into a
:class:`~.models.StructureIndex`, reading every byte through F2's
:class:`~app.projects.file_access.ProjectFileAccess`. F3-B's entry points
build on that index: reference lookup, module graph, distance-and-impact
analysis — all on the same object, so one index answers every question
and the caller's read decisions are made once.

Design points (all enforced by tests):

* **Only F2 reads.** Path containment, link refusal, size ceilings and
  binary detection are F2's and stay unchanged. This module never opens a
  file itself and never walks the filesystem.
* **The caller names the files.** There is no enumeration here: F2 refuses
  directory enumeration on hosts that cannot do it by handle (Windows), and
  F3 respects that boundary — explicit paths (or symbols resolved to paths
  by a later stage) are the input on every platform.
* **No AI, no database, no writes.** No provider is imported; the database
  is not touched; nothing under the project is written.
* **Bounded and honest.** The budget caps characters and files; whatever is
  left out is reported per file (``Skipped``) or as truncation.
* **A named file may be read whole.** The user confirmed that a structure
  pass may ask F2 for a larger single read (up to 256 KiB) for files the
  caller named explicitly; F2's own ``max_file_bytes`` ceiling still
  applies, and the pass never overrides it. See
  :attr:`AnalysisService.read_chars`.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence

from ..file_access import (
    CODE_BINARY_FILE, CODE_FILE_TOO_LARGE, CODE_FILE_UNREADABLE,
    CODE_PATH_OUTSIDE_PROJECT, CODE_SYMLINK_REJECTED, FileAccessError,
    ProjectFileAccess,
)
from .budgets import BudgetMeter, MAX_STRUCTURE_READ_CHARS, StructureBudget
from .models import (
    TRUNCATED_CHARS, TRUNCATED_FILE_CONTENT, TRUNCATED_TIME, Skipped,
    StructureIndex,
)
from .structure import (
    extract_python, extract_regex, is_python, python_tokens, supports,
)

#: Skip codes (stable; the UI maps them to Chinese later).
SKIP_TOO_LARGE = "file_too_large"
SKIP_BINARY = "binary_file"
SKIP_UNREADABLE = "file_unreadable"
SKIP_BUDGET = "structure_budget"
SKIP_NO_RULES = "no_definition_rules"

#: F2 refusals that become a per-file skip instead of an exception.
_SKIP_CODES: Dict[str, str] = {
    CODE_FILE_TOO_LARGE: SKIP_TOO_LARGE,
    CODE_BINARY_FILE: SKIP_BINARY,
    CODE_FILE_UNREADABLE: SKIP_UNREADABLE,
    CODE_SYMLINK_REJECTED: SKIP_UNREADABLE,
    CODE_PATH_OUTSIDE_PROJECT: SKIP_UNREADABLE,
}

#: Charge per file when estimating structure text against ``max_chars``.
#: The charges estimate what a *summary* of the structure costs, not the
#: structure itself: they bound how many files a pass may take, and the
#: 20 000-character budget is the summary of what was found. Charging the
#: full symbol count made a real project stop after five files, which is
#: the wrong trade — a partial but broad index answers "who imports this"
#: better than a complete one over a fifth of the project.
_CHARS_PER_FILE = 200
_CHARS_PER_SYMBOL = 12
_CHARS_PER_IMPORT = 8


class AnalysisService:
    """Build a structure index from named files, locally and read-only."""

    def __init__(self, project_root: Optional[str] = None, *,
                 access: Optional[ProjectFileAccess] = None,
                 budget: Optional[StructureBudget] = None,
                 full_reads: bool = True) -> None:
        self._access = access if access is not None else ProjectFileAccess(
            project_root or "")
        self._budget = budget or StructureBudget()
        self._full_reads = bool(full_reads)
        #: The text of every file this service indexed, path → content.
        #: F3-B needs the source lines to show *what* a reference says;
        #: keeping them here means one read answers both stages, and the
        #: mapping is in memory only (decision 4: nothing is persisted).
        self._texts: Dict[str, str] = {}

    @property
    def access(self) -> ProjectFileAccess:
        return self._access

    @property
    def budget(self) -> StructureBudget:
        return self._budget

    @property
    def read_chars(self) -> int:
        """The ``max_chars`` this service asks F2 for on one named file.

        F2 keeps its per-read ceiling as a parameter; the user confirmed a
        structure pass may raise it to 256 KiB for files the caller named
        explicitly, because a half-read Python file cannot be parsed by
        ``ast`` and would silently degrade to a regex approximation. The
        value never exceeds F2's own file ceiling, so a file over 256 KiB
        is still refused by F2 (``file_too_large``) rather than read.
        ``full_reads=False`` restores F2's own default.
        """
        if not self._full_reads:
            return self._access.max_text_chars
        return min(MAX_STRUCTURE_READ_CHARS, self._access.max_file_bytes)

    # ------------------------------------------------------------------
    def analyze(self, file_paths: Sequence[str] = (), *,
                max_chars: Optional[int] = None) -> StructureIndex:
        """Structure of ``file_paths`` (project-relative), in input order.

        A file the structure layer has no rules for (a data or asset file)
        and a file F2 refuses is recorded in ``skipped`` with a stable code;
        neither raises. Duplicates are analysed once. Analysis stops at the
        first exhausted budget limit and says so.
        """
        budget = self._budget
        if max_chars is not None:
            budget = StructureBudget(max_chars=max(0, int(max_chars)),
                                     max_files=budget.max_files,
                                     max_seconds=budget.max_seconds)
        meter = BudgetMeter(budget)
        self._texts = {}
        return self._analyze(file_paths, meter, budget)

    def index_project(self, file_paths: Sequence[str] = ()) -> StructureIndex:
        """Structure of a project-wide set: 20 s, then the file count.

        The user's F3 budget (20 000 chars / 2 000 files / 20 s) bound a
        project pass. Ties between limits are reported in a fixed order —
        time, then files — because the wall clock is what ends a project
        pass in practice and the count is a consequence of how far it got.
        """
        budget = self._budget
        meter = BudgetMeter(budget)
        self._texts = {}
        return self._analyze(file_paths, meter, budget)

    def _analyze(self, file_paths: Sequence[str], meter: BudgetMeter,
                 budget: StructureBudget) -> StructureIndex:
        index = StructureIndex()
        seen = set()
        for raw in file_paths or ():
            requested = str(raw or "").strip().replace("\\", "/")
            if not requested or requested in seen:
                continue
            seen.add(requested)
            if meter.elapsed >= budget.max_seconds:
                # The clock ends a project pass before the count can: the
                # limit that actually stopped it is the honest one.
                _truncate(index, TRUNCATED_TIME)
                break
            # Charge the file's minimum before reading it, add the rest of
            # its structure after: a file that does not even fit a minimal
            # share is named in ``skipped`` (never silently dropped).
            advance = _CHARS_PER_FILE
            if not meter.record_file(advance):
                # The skip carries the limit that actually blocked it.
                blocked = TRUNCATED_TIME if (
                    meter.elapsed >= budget.max_seconds
                ) else (meter.exhausted or TRUNCATED_CHARS)
                index.skipped.append(Skipped(
                    path=requested, code=SKIP_BUDGET, detail=blocked))
                _truncate(index, blocked)
                break
            extra = self._one(requested, index, meter)
            meter.adjust(extra)
        # A limit the last accepted file brought the pass to means there was
        # no room for another file: the index is partial, and says which
        # limit it stopped at.
        if meter.stopped is not None or meter.reached is not None:
            _truncate(index, meter.stopped or meter.reached)
        index.chars_used = meter.chars_used
        index.elapsed_ms = int(meter.elapsed * 1000)
        return index

    @property
    def texts(self) -> Dict[str, str]:
        """The source text of every file indexed by the last pass."""
        return dict(self._texts)

    # ------------------------------------------------------------------
    # F3-B: references, graph, locate, impact
    # ------------------------------------------------------------------
    def references(self, index: StructureIndex, name: str):
        """Every indexed mention of ``name`` (see :func:`.find_symbol_references`)."""
        from .references import find_symbol_references
        return find_symbol_references(index, name, texts=self._texts)

    def file_references(self, index: StructureIndex, path: str):
        """Every import that names ``path`` (see :func:`.find_file_references`)."""
        from .references import find_file_references
        return find_file_references(index, path, texts=self._texts)

    def imports(self, index: StructureIndex):
        """The resolved import graph of the index (see :func:`.build_graph`)."""
        from .references import build_graph
        return build_graph(index)

    def locate(self, index: StructureIndex, query: str, *,
               path_hint: Optional[str] = None):
        """Candidates for a question or error text (see :func:`.locate`)."""
        from .locate import locate
        return locate(index, query, texts=self._texts, path_hint=path_hint,
                      walk_refused=False)

    def locate_symbol(self, index: StructureIndex, name: str):
        """Candidates for one explicit symbol name."""
        from .locate import locate_by_name
        return locate_by_name(index, name, texts=self._texts,
                              walk_refused=False)

    def locate_file(self, index: StructureIndex, path: str):
        """The definitions of one explicitly named file."""
        from .locate import locate_in_file
        return locate_in_file(index, path)

    def impact(self, index: StructureIndex, change_points: Sequence[str]):
        """A graded hint of what changing ``change_points`` may touch."""
        from .impact import analyse_impact
        return analyse_impact(index, change_points, texts=self._texts,
                              walk_refused=False)

    def analyze_text(self, path: str, text: str):
        """Structure of text already in hand (no file access at all).

        Applies the same single-file ceiling as F2's read, so a caller
        cannot route an oversized file past F2 by handing in text.
        """
        size = len(text.encode("utf-8", "replace"))
        if size > self._access.max_file_bytes:
            raise FileAccessError("file is too large",
                                  code=CODE_FILE_TOO_LARGE, path=path)
        return _extract(path, text)

    # ------------------------------------------------------------------
    def _one(self, requested: str, index: StructureIndex,
             meter: BudgetMeter) -> int:
        """Analyse one already-charged file; return the extra charge."""
        if not supports(requested):
            index.skipped.append(Skipped(
                path=requested, code=SKIP_NO_RULES,
                detail="not a source file"))
            return 0
        try:
            read = self._access.read_text(requested, max_chars=self.read_chars)
        except FileAccessError as error:
            index.skipped.append(Skipped(
                path=getattr(error, "path", None) or requested,
                code=_SKIP_CODES.get(error.code, SKIP_UNREADABLE),
                detail=str(error.code)))
            return 0
        summary = _extract(read.path, read.content)
        self._texts[read.path] = read.content
        if read.truncated:
            summary.warnings.append(TRUNCATED_FILE_CONTENT)
            _truncate(index, TRUNCATED_FILE_CONTENT)
        index.files.append(summary)
        return (_CHARS_PER_SYMBOL * len(summary.symbols)
                + _CHARS_PER_IMPORT * len(summary.imports))


def _extract(path: str, text: str):
    if is_python(path):
        return extract_python(path, text)
    return extract_regex(path, text)


def _truncate(index: StructureIndex, reason: str) -> None:
    """Mark the index partial; the first reason wins."""
    if not index.truncated:
        index.truncated = True
        index.truncated_reason = reason


__all__ = [
    "AnalysisService", "SKIP_BINARY", "SKIP_BUDGET", "SKIP_NO_RULES",
    "SKIP_TOO_LARGE", "SKIP_UNREADABLE",
]
