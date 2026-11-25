"""Check the model's citations against the fact pack (Task F3-C).

The prompt asked the model to cite only paths, symbols and lines that
``<analysis_facts>`` carried. This module verifies that claim against the
:class:`~.models.FactPack` — the files, definitions and ``path:line``
facts the *local pass produced* — never against the rendered prompt, so a
fact the render's budget trimmed can still verify a citation that names it
(the same delivered-vs-stored distinction the understanding service makes).

Three levels of checking:

* **paths** — a cited path must be an indexed file (a suffix of one is
  accepted, because the model shortens long paths);
* **symbols** — a cited symbol must be a bare name or qualname of an
  indexed definition;
* **lines** — a cited ``path:line`` must be a line the local pass produced
  for that file: a definition, a reference/use, or a located line;
* **diffs** — the snippet's file must be indexed and every removed and
  context line must equal the indexed source at its hunk position. Only
  ``+`` lines go unchecked: they are the proposal.

Anything that fails becomes a :class:`~.models.Mismatch` with a stable
kind, and the carrying item is demoted at most to ``inferred`` — nothing is
ever upgraded, and an item whose every citation failed is left ``unknown``.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from .models import (
    EVIDENCE_INFERRED, EVIDENCE_UNKNOWN, EVIDENCE_VERIFIED, AdviceItem,
    DiffHunkLine, DiffSnippet, FactPack, Mismatch,
    MISMATCH_DIFF_EMPTY_HUNK, MISMATCH_DIFF_REMOVED_LINE,
    MISMATCH_DIFF_UNKNOWN_FILE, MISMATCH_LINE_NOT_CITED,
    MISMATCH_UNKNOWN_PATH, MISMATCH_UNKNOWN_SYMBOL,
)

#: A ``path:line`` citation (ASCII colon, or the fullwidth one a Chinese
#: answer often types).
_CITATION = re.compile(
    r"(?P<path>[\w./\\-]*[./\\][\w./\\-]*)\s*[:：]\s*(?P<line>\d+)\s*$")
#: A diff hunk header: ``@@ -12,3 +12,5 @@ text``.
_HUNK = re.compile(r"@@\s*-(?P<old_start>\d+)(?:,(?P<old_count>\d+))?\s*"
                   r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))?\s*@@")


# ----------------------------------------------------------------------
# Advice items
# ----------------------------------------------------------------------
def check_items(items: Sequence[Tuple[str, Sequence[str], str]],
                pack: FactPack) -> List[AdviceItem]:
    """Check each ``(text, basis, evidence_hint)`` into an AdviceItem.

    The hint is the evidence the model claimed; it is kept, demoted when
    a citation failed, or demoted when "verified" was claimed with nothing
    cited (a claim with no check). A hint outside the vocabulary is
    treated as ``inferred``.
    """
    result: List[AdviceItem] = []
    for text, basis, hint in items:
        basis = [str(entry).strip() for entry in basis
                 if str(entry).strip()]
        mismatches = check_basis(basis, pack)
        evidence = _evidence(hint, basis, mismatches)
        result.append(AdviceItem(text=str(text), evidence=evidence,
                                 basis=tuple(basis),
                                 mismatches=tuple(mismatches)))
    return result


def _evidence(hint: str, basis: Sequence[str],
              mismatches: Sequence[Mismatch]) -> str:
    """The checked evidence level (demote-only, never upgrade).

    ``unknown`` is the model saying "I could not establish this" and is
    never raised — that is the honest level. ``inferred`` is a claim the
    local facts cannot prove. Only a claimed ``verified`` is *lowered*
    when nothing confirms it; nothing is ever raised.
    """
    level = str(hint or "").strip()
    if level not in (EVIDENCE_VERIFIED, EVIDENCE_INFERRED, EVIDENCE_UNKNOWN):
        level = EVIDENCE_INFERRED
    if level != EVIDENCE_VERIFIED:
        return level
    if not basis:
        return EVIDENCE_INFERRED
    if mismatches:
        # Every citation failed: nothing local supports the claim at all.
        return EVIDENCE_UNKNOWN if len(mismatches) >= len(basis) \
            else EVIDENCE_INFERRED
    return EVIDENCE_VERIFIED


def check_basis(basis: Sequence[str], pack: FactPack) -> List[Mismatch]:
    """Every mismatch in one citation list (empty = all confirmed)."""
    mismatches: List[Mismatch] = []
    for entry in basis:
        for mismatch in _check_one(str(entry), pack):
            if mismatch not in mismatches:
                mismatches.append(mismatch)
    return mismatches


def _check_one(entry: str, pack: FactPack) -> List[Mismatch]:
    """The mismatches of one basis entry (``path:line``, path or symbol)."""
    text = entry.strip()
    if not text:
        return []
    match = _CITATION.fullmatch(text)
    if match is not None:
        return _check_citation(match.group("path").strip(),
                               int(match.group("line")), pack)
    if pack.has_symbol(text):
        return []
    if "/" in text or "\\" in text or _is_file_name(text):
        # A bare path (no line): only its presence is checkable.
        if resolve_path(text, pack) is None:
            return [Mismatch(kind=MISMATCH_UNKNOWN_PATH, where=text,
                             detail="file not among the indexed files")]
        return []
    return [Mismatch(kind=MISMATCH_UNKNOWN_SYMBOL, where=text,
                     detail="symbol not among the indexed definitions")]


def _check_citation(path: str, line: int, pack: FactPack) -> List[Mismatch]:
    """Check one ``path:line`` citation."""
    resolved = resolve_path(path, pack)
    if resolved is None:
        return [Mismatch(kind=MISMATCH_UNKNOWN_PATH,
                         where=f"{path}:{line}",
                         detail="file not among the indexed files")]
    if line <= 0:
        return [Mismatch(kind=MISMATCH_LINE_NOT_CITED,
                         where=f"{resolved}:{line}",
                         detail="line numbers are 1-based")]
    if pack.has_citation(resolved, line):
        return []
    return [Mismatch(kind=MISMATCH_LINE_NOT_CITED,
                     where=f"{resolved}:{line}",
                     detail="line not among the facts collected for this "
                            "file")]


def _is_file_name(text: str) -> bool:
    """``loader.py`` / ``file_access.js`` — a *file*, not a symbol.

    A dotted symbol (``Engine.run``) has the same shape, so the caller
    checks symbols first; a real file name's last segment is not a
    capitalised identifier, which is the heuristic Python style gives us.
    """
    base = text.rsplit("/", 1)[-1]
    if not re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", base):
        return False
    last = base.rsplit(".", 1)[-1]
    if not last.islower():
        return False
    known = {"py", "pyw", "js", "jsx", "ts", "tsx", "cs", "java", "kt",
             "go", "rs", "c", "h", "cpp", "hpp", "cc", "rb", "php", "swift",
             "m", "mm", "lua", "gd", "shader", "hlsl", "glsl", "json",
             "yaml", "yml", "toml", "ini", "cfg", "md"}
    return last in known


def resolve_path(text: str, pack: FactPack) -> Optional[str]:
    """The indexed path a citation names (exact, or as a path suffix).

    ``None`` when no indexed file matches — the model shortened a path
    from the facts (``core.py`` for ``pkg/core.py``) or invented one; the
    former resolves, the latter is a mismatch.
    """
    cleaned = str(text or "").strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned:
        return None
    known = {path.lower(): path for path in pack.files}
    if cleaned in pack.files:
        return cleaned
    if cleaned.lower() in known:
        return known[cleaned.lower()]
    suffix = "/" + cleaned.lower()
    matches = [path for path in pack.files if path.lower().endswith(suffix)]
    if len(matches) == 1:
        return matches[0]
    return None


# ----------------------------------------------------------------------
# Suggestions
# ----------------------------------------------------------------------
def check_suggestion_files(paths: Sequence[str], pack: FactPack
                           ) -> List[Mismatch]:
    """Check a suggestion's ``target_files`` against the index."""
    mismatches: List[Mismatch] = []
    for path in paths:
        if resolve_path(str(path), pack) is None:
            mismatches.append(Mismatch(
                kind=MISMATCH_UNKNOWN_PATH, where=str(path),
                detail="target file not among the indexed files"))
    return mismatches


def check_suggestion_symbols(symbols: Sequence[str], pack: FactPack
                             ) -> List[Mismatch]:
    """Check a suggestion's ``target_symbols`` against the index."""
    mismatches: List[Mismatch] = []
    for symbol in symbols:
        if not pack.has_symbol(str(symbol)):
            mismatches.append(Mismatch(
                kind=MISMATCH_UNKNOWN_SYMBOL, where=str(symbol),
                detail="target symbol not among the indexed definitions"))
    return mismatches


# ----------------------------------------------------------------------
# Diff snippets
# ----------------------------------------------------------------------
def parse_snippet(raw: str, pack: FactPack,
                  texts: Dict[str, str]) -> DiffSnippet:
    """Parse and check one unified-diff-style snippet.

    Display-only (decision 5): nothing applies it. ``verified`` is true
    only when the file is indexed, a hunk actually proposes a change, and
    every removed/context line equals the indexed source at its position.
    A source line the pass never read is *unverifiable*, which is reported
    — never assumed equal.
    """
    raw_text = str(raw or "").strip()
    path = _snippet_path(raw_text)
    resolved = resolve_path(path, pack) if path else None
    if resolved is None:
        return DiffSnippet(
            path=path, header=_first_line(raw_text), lines=(),
            verified=False,
            mismatches=(Mismatch(
                kind=MISMATCH_DIFF_UNKNOWN_FILE, where=path or "(no file)",
                detail="the snippet's file is not among the indexed files"),))
    source = _source_lines(texts.get(resolved))
    lines: List[DiffHunkLine] = []
    mismatches: List[Mismatch] = []
    cursor: Optional[int] = None
    seen_hunk = False
    for row in raw_text.split("\n"):
        if row.startswith("@@"):
            match = _HUNK.search(row)
            cursor = int(match.group("old_start")) if match else None
            seen_hunk = True
            lines.append(DiffHunkLine(kind="hunk", text=row))
            continue
        if not row.strip():
            continue
        if not seen_hunk:
            # ``--- a/x`` / ``+++ b/x`` precede the first hunk; anything
            # before it is file metadata, not diff content to check.
            continue
        kind, body = _split_line(row)
        lines.append(DiffHunkLine(kind=kind, text=body))
        if kind == "+":
            continue                   # the proposal itself: not checked
        if cursor is None:
            mismatches.append(Mismatch(
                kind=MISMATCH_DIFF_REMOVED_LINE, where=resolved,
                detail="a removed/context line appears before any hunk "
                       "header"))
            continue
        position = cursor
        cursor += 1
        expected = source[position - 1] if 1 <= position <= len(source) \
            else None
        if expected is None or expected.rstrip() != body.rstrip():
            mismatches.append(Mismatch(
                kind=MISMATCH_DIFF_REMOVED_LINE,
                where=f"{resolved}:{position}",
                detail="the line does not match the indexed source"))
    if not any(line.kind in ("-", "+") for line in lines):
        mismatches.append(Mismatch(
            kind=MISMATCH_DIFF_EMPTY_HUNK, where=resolved,
            detail="the snippet proposes no removed or added line"))
    return DiffSnippet(path=resolved, header=_first_line(raw_text),
                       lines=tuple(lines), verified=not mismatches,
                       mismatches=tuple(mismatches))


def _split_line(row: str) -> Tuple[str, str]:
    """``(kind, body)`` for one diff line; an unprefixed row is context."""
    first = row[:1]
    if first in ("+", "-", " "):
        return first, row[1:]
    return " ", row


def _source_lines(text: Optional[str]) -> List[str]:
    if not text:
        return []
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _first_line(raw: str) -> str:
    return raw.split("\n", 1)[0].strip() if raw else ""


def _snippet_path(raw: str) -> str:
    """The file a snippet names: its ``--- a/path`` line, else its ``@@``.

    The model was told to start with ``--- a/path``; a snippet that omits
    it is still read, using the file named anywhere before the first hunk.
    """
    head: List[str] = []
    for row in raw.split("\n"):
        if row.startswith("@@"):
            break
        head.append(row)
    for row in head:
        if row.startswith("--- "):
            candidate = row[4:].split("\t", 1)[0].strip()
            if candidate and candidate != "/dev/null":
                return re.sub(r"^[ab]/", "", candidate)
    for row in head:
        match = re.search(r"([\w-]+(?:/[\w./-]+)+|[\w.-]+\.\w+)", row)
        if match is not None:
            return re.sub(r"^[ab]/", "", match.group(1))
    return ""


__all__ = [
    "check_basis", "check_items", "check_suggestion_files",
    "check_suggestion_symbols", "parse_snippet", "resolve_path",
]
