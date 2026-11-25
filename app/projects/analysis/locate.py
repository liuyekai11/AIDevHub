"""Locate the code a question or an error message is about (Task F3-B).

The whole job is done locally and deterministically over a
:class:`~.models.StructureIndex`:

1. identifiers are pulled out of the text — an explicit ``path:line``, a
   dotted or slashed path, an identifier-shaped word, an exception class
   name, an ALL_CAPS constant;
2. each identifier's definitions are scored (an exact definition wins over
   an import, which wins over a plain use), and ties are broken by what
   the import graph says (a symbol used in many files is a better answer
   than one used in none);
3. every candidate carries a human-readable ``why`` composed from the
   same facts — no model, no guessing.

When nothing matches, the answer is ``found=False`` with the list of
keywords tried. That is a result, not an error, and it is never padded
with a plausible-looking location.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .models import (
    RISK_UNKNOWN, Location, LocateResult, ReferenceReport, StructureIndex,
)
from .references import find_symbol_references, known_paths, mark_incomplete_for_walk

#: Question words and language keywords that are never a candidate.
_STOPWORDS = frozenset("""
a about after all also am an and any are as at be been before being but by can
could did do does doing done for from get got had has have having he her here
him his how i if in into is it its just like make me more most my no not now of
on once only or other our out over own same should so some such than that the
their them then there these they this those through to too under until up very
was we were what when where which while who whom why will with would you your
class def function method error exception fail failed failure traceback line
file files call called calling undefined null none true false self cls return
import from as pass raise try except finally with lambda yield global nonlocal
assert del in is not and or while for if elif else break continue print value
object type int str float bool list dict set tuple len range error occurred
cannot unable expected actual got when during while because
""".split())

#: Suffixes that make a word look like a file name inside a question.
_FILE_SUFFIXES = (
    "py", "pyw", "js", "jsx", "ts", "tsx", "mjs", "cjs", "vue", "svelte",
    "cs", "java", "kt", "kts", "go", "rs", "c", "h", "cc", "cpp", "cxx",
    "hpp", "hh", "m", "mm", "json", "xml", "yaml", "yml", "md", "txt",
    "sh", "bat", "ps1")

#: Identifier shapes worth trying, most specific first.
_PATH_LINE = re.compile(r"(?P<path>[\w./\\-]+\.\w{1,8}):(?P<line>\d+)")
_PATH = re.compile(
    r"(?:[A-Za-z]:)?[\\/][\w.\\/-]+"                       # absolute path
    r"|(?<![\w.])[\w./-]+\.(?:" + "|".join(_FILE_SUFFIXES) + r")\b")
_EXCEPTION = re.compile(r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception))\b")
_CONSTANT = re.compile(r"\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\b")
_CAMEL = re.compile(
    r"\b([a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*)\b")
_DOTTED = re.compile(r"\b(?P<qual>[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+)\b")
_UNDERSCORE = re.compile(r"\b([a-z_][a-z0-9_]*_[a-z0-9_]+)\b")
_WORD = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\b")

#: Score weights. They only order candidates; no score is ever presented
#: as a probability.
_SCORE_DEFINITION = 100
_SCORE_PATH_MATCH = 60
_SCORE_IMPORT_USERS = 4       # per importing file, capped below
_SCORE_USERS = 1              # per using file
_SCORE_PATH_HINT = 50         # the question names the candidate's file

_MAX_KEYWORDS = 24
_MAX_CANDIDATES = 20


# ----------------------------------------------------------------------
# Keyword extraction
# ----------------------------------------------------------------------
def extract_keywords(text: str, *, limit: int = _MAX_KEYWORDS
                     ) -> Tuple[List[str], List[str]]:
    """Identifiers worth looking for in ``text``, and the paths it names.

    Ordered: a ``path:line`` first, then paths, exception names, constants,
    dotted names, camel and underscore names, then plain words — the order
    is also the priority the caller's budget spends.
    """
    source = str(text or "")
    keywords: List[str] = []
    paths: List[str] = []

    def _add(name: str) -> bool:
        piece = name.strip()
        if not piece or piece.lower() in _STOPWORDS:
            return False
        if piece not in keywords and len(keywords) < limit:
            keywords.append(piece)
        return True

    for match in _PATH_LINE.finditer(source):
        _add(match.group("path"))
        paths.append(match.group("path"))
    for match in _PATH.finditer(source):
        path = match.group(0).replace("\\", "/").strip("/")
        if path and "/" in path.replace("\\", "/"):
            paths.append(path)
            _add(path)
    for pattern in (_EXCEPTION, _CONSTANT, _CAMEL, _DOTTED, _UNDERSCORE):
        for match in pattern.finditer(source):
            group = match.groupdict().get("qual") or match.group(1)
            _add(group)
    for match in _WORD.finditer(source):
        word = match.group(1)
        # A word that is only a fragment of a name already tried is noise.
        if any(word in known and word != known for known in keywords):
            continue
        if len(keywords) >= limit:
            break
        _add(word)
    seen_paths: List[str] = []
    for path in paths:
        if path not in seen_paths:
            seen_paths.append(path)
    return keywords, seen_paths


# ----------------------------------------------------------------------
# Locate
# ----------------------------------------------------------------------
def locate(index: StructureIndex, query: str, *,
           texts: Optional[Dict[str, str]] = None,
           path_hint: Optional[str] = None,
           walk_refused: bool = False,
           max_candidates: int = _MAX_CANDIDATES) -> LocateResult:
    """Candidates for ``query``, best first, with local evidence.

    ``path_hint`` (or a path written in the query) adds weight to
    candidates in that file: a question about ``loader.py`` is most often
    about what ``loader.py`` defines.
    """
    result = LocateResult(query=str(query or ""))
    keywords, paths = extract_keywords(query)
    result.keywords = list(keywords)
    hints = {item.lower() for item in paths}
    if path_hint:
        hints.add(str(path_hint).lower().replace("\\", "/"))
    if walk_refused:
        mark_incomplete_for_walk(result)
    if not keywords:
        result.warnings.append("no identifier in the question text")
        return result
    indexed = known_paths(index)
    by_path = {summary.path: summary for summary in index.files}
    scored: Dict[Tuple[str, int, str], Location] = {}
    unused: List[str] = []
    for keyword in keywords:
        before = len(scored)
        _collect(index, keyword, texts, hints, by_path, scored)
        if len(scored) == before:
            unused.append(keyword)
    candidates = sorted(
        scored.values(),
        key=lambda item: (-item.score, item.path, item.line, item.symbol))
    result.candidates = candidates[:max_candidates]
    if unused:
        result.warnings.append(
            "no local match for: " + ", ".join(unused))
    if not indexed:
        result.add_reason("empty_index")
    elif index.truncated:
        result.add_reason(index.truncated_reason or "structure_truncated")
    return result


def _collect(index: StructureIndex, keyword: str,
             texts: Optional[Dict[str, str]], hints: Set[str],
             by_path: Dict[str, object],
             out: Dict[Tuple[str, int, str], Location]) -> None:
    report = find_symbol_references(index, keyword, texts=texts,
                                    include_definitions=True)
    users: Dict[str, Set[int]] = {}
    for reference in report.references:
        users.setdefault(reference.path, set()).add(reference.line)
    definitions = report.definitions
    for symbol in definitions:
        score = _SCORE_DEFINITION + _SCORE_IMPORT_USERS * min(
            len(users), 5) + len(users)
        if _matches_hint(symbol.path, hints):
            score += _SCORE_PATH_HINT
        why = ["定义于 {}:{}".format(symbol.path, symbol.line),
               "{} 个文件使用".format(len(users))]
        if symbol.parent:
            why.append("位于 {}".format(symbol.parent))
        out[(symbol.path, symbol.line, symbol.qualname)] = Location(
            path=symbol.path, line=symbol.line, symbol=symbol.qualname,
            kind=symbol.kind, score=score, why="，".join(why))
    if definitions:
        return
    # No definition: fall back to the strongest use, so a file that only
    # calls the name is still a candidate — with a lower score and an
    # explicit ``why`` that says it is not a definition.
    for path, lines in users.items():
        if any(item.path == path for item in report.references
               if item.kind == "definition"):
            continue
        line = min(lines)
        score = _SCORE_DEFINITION // 2 + len(lines)
        if _matches_hint(path, hints):
            score += _SCORE_PATH_HINT
        approximate = any(item.approximate for item in report.references
                          if item.path == path)
        out[(path, line, keyword)] = Location(
            path=path, line=line, symbol=keyword, kind="use", score=score,
            why="无定义；在 {} 处被使用 {} 行{}".format(
                path, len(lines), "（近似匹配）" if approximate else ""),
            confidence="verified" if not approximate else "approximate")


def _matches_hint(path: str, hints: Iterable[str]) -> bool:
    lowered = path.lower()
    base = lowered.rsplit("/", 1)[-1]
    for hint in hints:
        clean = hint.replace("\\", "/").lstrip("./")
        if not clean:
            continue
        if clean in (lowered, base) or lowered.endswith("/" + clean) or \
                base in clean:
            return True
    return False


def locate_in_file(index: StructureIndex, path: str) -> LocateResult:
    """The definitions of one file, as candidates (an explicit file target)."""
    result = LocateResult(query=path)
    result.keywords = [path]
    for summary in index.files:   # type: object
        if getattr(summary, "path", None) != path:
            continue
        for symbol in getattr(summary, "symbols", ()):
            result.candidates.append(Location(
                path=symbol.path, line=symbol.line, symbol=symbol.qualname,
                kind=symbol.kind, score=_SCORE_DEFINITION,
                why="定义于 {}:{}".format(symbol.path, symbol.line)))
        break
    result.candidates.sort(key=lambda item: (item.line, item.symbol))
    if not result.candidates:
        result.warnings.append("该文件没有可定位的定义（或未被索引）")
    if index.truncated:
        result.add_reason(index.truncated_reason or "structure_truncated")
    return result


def locate_by_name(index: StructureIndex, name: str, *,
                   texts: Optional[Dict[str, str]] = None,
                   walk_refused: bool = False) -> LocateResult:
    """Candidates for one explicit symbol name (an explicit symbol target)."""
    result = LocateResult(query=name)
    result.keywords = [name]
    if walk_refused:
        mark_incomplete_for_walk(result)
    report: ReferenceReport = find_symbol_references(index, name, texts=texts)
    for position, symbol in enumerate(report.definitions):
        result.candidates.append(Location(
            path=symbol.path, line=symbol.line, symbol=symbol.qualname,
            kind=symbol.kind,
            score=_SCORE_DEFINITION - position,
            why="定义于 {}:{}，{} 个文件使用".format(
                symbol.path, symbol.line, len(report.files))))
    if not result.candidates:
        result.warnings.append("本地未找到该符号的定义")
        if report.references:
            result.warnings.append(
                "有 {} 处引用但无定义（可能定义在未索引的文件中）".format(
                    len(report.references)))
    if not report.complete:
        for reason in report.incomplete_reasons:
            result.add_reason(reason)
    if report.definitions and all(
            not _is_parsed(index, symbol.path)
            for symbol in report.definitions):
        result.warnings.append("定义来自近似匹配（非 ast 解析）")
    return result


def _is_parsed(index: StructureIndex, path: str) -> bool:
    for summary in index.files:
        if getattr(summary, "path", None) == path:
            return getattr(summary, "parse", "") == "ast"
    return False


__all__ = [
    "extract_keywords", "locate", "locate_by_name", "locate_in_file",
]
