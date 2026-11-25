"""Turn a checked diff snippet into a modification plan (Task F4-A / A2).

Pure: no file is opened, no clock is read, no model is called. The caller
supplies the file's current text and the bytes it was decoded from (for the
hash), and gets either a :class:`ModificationPlan` or a
:class:`ModificationRefusal`.

The snippet is re-checked here even though F3-C checked it: the plan is
built later than the advice, and a hunk that no longer matches the text
must not become a plan. Every ``-`` and context line must equal the source
line at its position; ``+`` lines are the proposal and are taken as given.
"""
from __future__ import annotations

import difflib
import hashlib
import re
from typing import List, Sequence, Tuple

from ..analysis_advisor.models import DiffSnippet
from .models import (
    CODE_PLAN_BAD_HUNK,
    CODE_PLAN_CONTEXT_MISMATCH,
    CODE_PLAN_NO_DIFF,
    CODE_PLAN_NOT_ENCODABLE,
    CODE_PLAN_TOO_LARGE,
    CODE_PLAN_UNCHANGED,
    CODE_PLAN_UNVERIFIED_DIFF,
    ModificationPlan,
    ModificationRefusal,
)

_HUNK = re.compile(r"@@\s*-(?P<old_start>\d+)(?:,(?P<old_count>\d+))?\s*"
                   r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))?\s*@@")

#: Same convention as the write layer: ``\r\n`` anywhere means CRLF.
EOL_LF = "lf"
EOL_CRLF = "crlf"


def source_lines(text: str) -> List[str]:
    """The text as lines, endings normalised, no trailing empty line."""
    normalised = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = normalised.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def detect_line_ending(raw: bytes) -> str:
    return EOL_CRLF if b"\r\n" in raw else EOL_LF


def encode_text(text: str, line_ending: str) -> bytes:
    """The bytes ``text`` becomes on disk under ``line_ending``."""
    normalised = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if line_ending == EOL_CRLF:
        normalised = normalised.replace("\n", "\r\n")
    return normalised.encode("utf-8")


def build_plan(snippet: DiffSnippet, *, text: str, raw: bytes,
               max_bytes: int, suggestion_title: str = ""
               ) -> object:
    """The plan for ``snippet`` applied to ``text``, or a refusal.

    ``raw`` is the bytes ``text`` was decoded from — the origin of
    ``sha256_before``; ``max_bytes`` is the write layer's budget, applied
    to the encoded new content here so the page can refuse before writing.
    """
    path = str(snippet.path or "")
    if not snippet.lines:
        return ModificationRefusal(code=CODE_PLAN_NO_DIFF, path=path,
                                   detail="the snippet has no diff")
    if not getattr(snippet, "verified", False):
        return ModificationRefusal(
            code=CODE_PLAN_UNVERIFIED_DIFF, path=path,
            detail="the diff did not verify against the source")
    lines = source_lines(text)
    applied, refusal = _apply(snippet, lines, path)
    if refusal is not None:
        return refusal
    new_lines = applied
    ending = detect_line_ending(raw)
    if new_lines == lines:
        return ModificationRefusal(code=CODE_PLAN_UNCHANGED, path=path,
                                   detail="the change leaves the file as it "
                                          "is")
    new_text = "\n".join(new_lines) + "\n" if new_lines else ""
    try:
        new_raw = encode_text(new_text, ending)
    except UnicodeEncodeError:
        return ModificationRefusal(code=CODE_PLAN_NOT_ENCODABLE, path=path,
                                   detail="the new content is not UTF-8")
    if max_bytes and len(new_raw) > max_bytes:
        return ModificationRefusal(
            code=CODE_PLAN_TOO_LARGE, path=path,
            detail="the new content is larger than the write budget")
    original = "\n".join(lines) + "\n" if lines else ""
    return ModificationPlan(
        path=path, original_text=original, new_text=new_text,
        unified_diff=render_diff(path, lines, new_lines),
        sha256_before=hashlib.sha256(raw).hexdigest(),
        sha256_after=hashlib.sha256(new_raw).hexdigest(),
        line_ending=ending, original_lines=len(lines),
        new_lines=len(new_lines), suggestion_title=str(suggestion_title or ""))


def _apply(snippet: DiffSnippet, lines: Sequence[str], path: str
           ) -> Tuple[List[str], object]:
    """Apply every hunk; ``(new_lines, None)`` or ``([], refusal)``."""
    result: List[str] = []
    position = 0                     # 0-based index into ``lines``
    seen_hunk = False
    hunk_start = 0
    hunk_body: List[Tuple[str, str]] = []

    def flush(hunk_lines: List[Tuple[str, str]]) -> object:
        nonlocal position
        if not hunk_lines:
            return ModificationRefusal(code=CODE_PLAN_BAD_HUNK, path=path,
                                       detail="an empty hunk")
        # Where the hunk claims to start, and the text actually there.
        if hunk_start - 1 < position:
            return ModificationRefusal(
                code=CODE_PLAN_BAD_HUNK, path=path,
                detail="a hunk overlaps or moves backwards")
        if hunk_start - 1 > len(lines):
            return ModificationRefusal(code=CODE_PLAN_BAD_HUNK, path=path,
                                       detail="a hunk starts past the end")
        result.extend(lines[position:hunk_start - 1])
        cursor = hunk_start - 1
        for kind, body in hunk_lines:
            if kind == "+":
                result.append(body)
                continue
            source = lines[cursor] if cursor < len(lines) else None
            if source is None or source.rstrip() != body.rstrip():
                return ModificationRefusal(
                    code=CODE_PLAN_CONTEXT_MISMATCH, path=path,
                    detail=f"line {cursor + 1} does not match the source")
            cursor += 1
            if kind == " ":
                result.append(body)
        position = cursor
        return None

    for row in snippet.lines:
        if row.kind == "hunk":
            if seen_hunk:
                problem = flush(hunk_body)
                if problem is not None:
                    return (), problem
            match = _HUNK.search(row.text or "")
            if match is None:
                return (), ModificationRefusal(
                    code=CODE_PLAN_BAD_HUNK, path=path,
                    detail="a hunk header cannot be read")
            hunk_start = int(match.group("old_start"))
            hunk_body = []
            seen_hunk = True
            continue
        if row.kind in (" ", "-", "+"):
            hunk_body.append((row.kind, row.text))
    if not seen_hunk:
        return (), ModificationRefusal(code=CODE_PLAN_NO_DIFF, path=path,
                                       detail="the snippet has no hunk")
    problem = flush(hunk_body)
    if problem is not None:
        return (), problem
    result.extend(lines[position:])
    return result, None


def render_diff(path: str, before: Sequence[str], after: Sequence[str]) -> str:
    """A whole-file unified diff with one line of context."""
    body = difflib.unified_diff(list(before), list(after),
                                fromfile="a/" + path, tofile="b/" + path,
                                n=1, lineterm="")
    body = list(body)               # the generator is truthy regardless
    if not body:
        return ""
    return "\n".join(body) + "\n"


__all__ = [
    "EOL_CRLF", "EOL_LF", "build_plan", "detect_line_ending", "encode_text",
    "render_diff", "source_lines",
]
