"""References and the import graph (Task F3-B).

Everything here works on a :class:`~.models.StructureIndex` built by F3-A
plus, when the caller has it, the text of the files that were indexed.
Nothing reads, walks or writes a file: a caller cannot get here without
having decided which files exist (F3-A's rule), and this module keeps that
decision as it was.

Three questions, three answers:

* :func:`build_graph` — which indexed file imports which, resolved from
  the import statements F3-A recorded. An import that does not name a
  file of the index is *unresolved*, and is listed as such; an unresolved
  import is never silently dropped.
* :func:`find_symbol_references` — every line of the indexed files that
  mentions a symbol, classified as definition / import / call / use, with
  what the index could and could not see stated in ``complete``.
* :func:`find_file_references`` — every import statement that names a
  given file.

Completeness is the point of this module: "no references" and "I could not
look everywhere" are different answers, and only a complete report may
say the first.
"""
from __future__ import annotations

import posixpath
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import (
    INCOMPLETE_CONFIRM_LIMIT, INCOMPLETE_WALK_REFUSED, REF_CALL,
    REF_DEFINITION, REF_IMPORT, REF_TEXT, REF_USE, ImportGraph, ModuleEdge,
    ReferenceReport, Skipped, StructureIndex, Symbol, SymbolRef,
)
from .structure import FileStructure, is_python, suffix_of

#: Python package marker file name.
_INIT = "__init__.py"

#: Longest reference text kept (characters of the source line).
_MAX_LINE_CHARS = 200

#: The reference text cutoff is a *summary* budget, not a correctness one:
#: the 8 000 characters decided for F3 bound what the UI shows, and a
#: clipped snippet never turns a found reference into a missing one.


# ----------------------------------------------------------------------
# Module resolution
# ----------------------------------------------------------------------
def module_candidates(module: str, source_path: str) -> Tuple[str, ...]:
    """Project paths a Python import statement may name, best first.

    ``source_path`` is the file containing the statement (``""`` when
    unknown) and decides what a relative import is relative to. A
    non-relative module is tried from the project root only: F3 does not
    guess ``sys.path``, so a project that puts its packages under
    ``src/`` resolves only if the import names them (``src.pkg.loader``).
    Absolute and relative forms are returned together; the caller keeps
    whichever exists in the index.
    """
    text = str(module or "").strip()
    if not text:
        return ()
    if text.startswith("."):
        dots = len(text) - len(text.lstrip("."))
        rest = text[dots:]
        # Climb with explicit components: ``posixpath.dirname("")`` stays
        # ``""``, which would silently clamp an escaping import to the
        # root instead of refusing it.
        parts = [part for part in
                 (posixpath.dirname(source_path) if source_path else ""
                  ).split("/") if part]
        for _ in range(dots - 1):
            if not parts:
                return ()          # climbs above the project root
            parts.pop()
        rest_parts = [part for part in rest.split(".") if part]
        if not rest_parts:
            # ``from . import x``: the package's own ``__init__``.
            if not parts:
                return ()
            return (posixpath.join("/".join(parts), _INIT),)
        stem = "/".join(parts + rest_parts)
    else:
        stem = "/".join(part for part in text.split(".") if part)
    if not stem:
        return ()
    return (stem + ".py", posixpath.join(stem, _INIT))


def resolve_module(module: str, source_path: str,
                   known: Iterable[str]) -> Optional[str]:
    """The indexed file an import names, or ``None`` when the index has none."""
    files = set(known)
    for candidate in module_candidates(module, source_path):
        if candidate in files:
            return candidate
    return None


def _module_label(path: str) -> str:
    """A Python file's dotted module name (``pkg/loader.py`` → ``pkg.loader``)."""
    stem = path[:-3] if path.endswith(".py") else path
    parts = [part for part in stem.split("/") if part]
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


# ----------------------------------------------------------------------
# Graph
# ----------------------------------------------------------------------
def build_graph(index: StructureIndex) -> ImportGraph:
    """Resolve every import statement of the index to an index file.

    Only files parsed by ``ast`` carry import edges (F3-A records them
    for Python only), so non-Python files appear in the graph only as
    targets or not at all — the graph says that through
    :attr:`ImportGraph.complete` when the index itself was partial.

    An import of something outside the index (``os``, ``react``, a file
    the caller never named) is listed in ``unresolved``. That is *not*
    incompleteness of the index: it is the honest boundary of what a
    local, named-files pass can claim, and the warning says so.
    """
    graph = ImportGraph()
    known = {summary.path for summary in index.files}
    for summary in index.files:
        for edge in summary.imports:
            target = resolve_module(edge.module, summary.path, known)
            if target is None:
                graph.unresolved.append((summary.path, edge.line, edge.module))
                continue
            graph.edges.append(ModuleEdge(
                path=summary.path, target=target, line=edge.line,
                imported=tuple(edge.names)))
        # Files the lexical pass named (JS/TS/C#/Java/…) are reported but
        # never resolved: their module syntax is not a Python path.
        for line, module in getattr(summary, "modules", ()):
            graph.unresolved.append((summary.path, line, module))
    if index.truncated:
        graph.add_reason(index.truncated_reason or "structure_truncated")
    graph.edges.sort(key=lambda edge: (edge.path, edge.line, edge.target))
    graph.unresolved.sort(key=lambda item: (item[0], item[1], item[2]))
    graph.warnings.append(
        "graph covers the indexed files only; imports of files outside "
        "the index are listed as unresolved")
    return graph


# ----------------------------------------------------------------------
# Line text
# ----------------------------------------------------------------------
def _lines(text: str) -> List[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def _line_text(lines: Sequence[str], line: int) -> str:
    if 1 <= line <= len(lines):
        piece = lines[line - 1].strip()
        if len(piece) > _MAX_LINE_CHARS:
            piece = piece[:_MAX_LINE_CHARS] + "…"
        return piece
    return ""


# ----------------------------------------------------------------------
# Symbol references
# ----------------------------------------------------------------------
def find_symbol_references(index: StructureIndex, name: str, *,
                           texts: Optional[Dict[str, str]] = None,
                           include_definitions: bool = True,
                           report: Optional[ReferenceReport] = None
                           ) -> ReferenceReport:
    """Every indexed mention of ``name``, classified.

    ``name`` may be a bare identifier (``helper``) or a qualified one
    (``Engine.run``). A qualified name narrows the *definitions* to that
    qualified symbol; the uses are still the bare final segment's, because
    a file calls ``run()`` through an instance, never through the
    qualified spelling.

    ``texts`` maps a path to its source text when the caller has it (F3-A
    keeps no text); a file without text still yields its references —
    only the line snippet is empty. The definition's own line is a
    ``definition`` reference when ``include_definitions`` is true, and the
    same line is never also reported as a use.

    The report is ``complete`` only when the index was complete; otherwise
    it says why in ``incomplete_reasons`` and "not found" means "not found
    in what was visible".
    """
    query = str(name or "").strip()
    bare = query.rsplit(".", 1)[-1]
    result = report if report is not None else ReferenceReport()
    result.target = query
    result.target_kind = "symbol"
    if not bare:
        result.add_reason(INCOMPLETE_CONFIRM_LIMIT)
        result.warnings.append("empty symbol name")
        return result
    lines_by_path: Dict[str, List[str]] = {}
    if texts:
        for path, text in texts.items():
            lines_by_path[path] = _lines(text)
    definitions: Dict[str, List[Symbol]] = {}
    for summary in index.files:
        for symbol in summary.symbols:
            if _matches_query(symbol, query, bare):
                definitions.setdefault(summary.path, []).append(symbol)
        if literal_marker(summary):
            result.files_skipped += 1
            result.add_reason(INCOMPLETE_CONFIRM_LIMIT)
            continue
        result.files_scanned += 1
        own = {symbol.line for symbol in definitions.get(summary.path, ())}
        for line, used in getattr(summary, "uses", ()):
            if used != bare:
                continue
            if line in own:
                continue
            kind = _classify_line(lines_by_path.get(summary.path, ()),
                                  line, bare, summary)
            result.add(SymbolRef(
                path=summary.path, line=line, kind=kind,
                text=_line_text(lines_by_path.get(summary.path, ()), line),
                symbol=bare, approximate=summary.approximate))
    for path, symbols in definitions.items():
        result.definitions.extend(symbols)
        if not include_definitions:
            continue
        for symbol in symbols:
            result.add(SymbolRef(
                path=path, line=symbol.line, kind=REF_DEFINITION,
                text=_line_text(lines_by_path.get(path, ()), symbol.line),
                symbol=symbol.qualname,
                approximate=not is_parsed(index, path)))
    if index.truncated:
        result.add_reason(index.truncated_reason or "structure_truncated")
    result.references.sort(key=lambda ref: (ref.path, ref.line, ref.kind))
    result.definitions.sort(key=lambda symbol: (symbol.path, symbol.line))
    result.incomplete_reasons.sort()
    return result


def _matches_query(symbol: Symbol, query: str, bare: str) -> bool:
    """Whether a definition answers ``query`` (bare or qualified)."""
    if "." not in query:
        return symbol.name == bare
    qualified = symbol.qualname or symbol.name
    return qualified == query or qualified.endswith("." + bare) and \
        qualified == query


def is_parsed(index: StructureIndex, path: str) -> bool:
    """Whether ``path`` was parsed by the grammar (not a regex pass)."""
    for summary in index.files:   # type: FileStructure
        if summary.path == path:
            return summary.parse == "ast"
    return False


def literal_marker(summary: FileStructure) -> bool:
    """Whether the file's structure is too coarse to trust for any name.

    A file the structure layer could not parse has no reliable uses list;
    treating its absence of a mention as absence would be a lie, so the
    reference report marks the pass incomplete for it.
    """
    return any(warning.startswith("python_syntax_error")
               for warning in summary.warnings)


def _classify_line(lines: Sequence[str], line: int, name: str,
                   summary: FileStructure) -> str:
    """The kind of one mention, from the structure and the line's text."""
    for edge in getattr(summary, "imports", ()):
        if edge.line == line and (edge.alias == name or name in edge.names):
            return REF_IMPORT
    text = _line_text(lines, line)
    if not text:
        return REF_USE
    stripped = text.lstrip()
    if stripped.startswith(("import ", "from ")) and name in stripped:
        return REF_IMPORT
    if not is_python(summary.path) and summary.parse == "regex":
        return REF_TEXT
    # A call site: the name is followed (allowing whitespace) by "(".
    position = text.find(name)
    while position >= 0:
        after = text[position + len(name):].lstrip()
        before = text[:position]
        if after.startswith("(") and before.endswith((" ", "(")):
            return REF_CALL
        position = text.find(name, position + 1)
    return REF_USE


# ----------------------------------------------------------------------
# File references
# ----------------------------------------------------------------------
def find_file_references(index: StructureIndex, path: str, *,
                         texts: Optional[Dict[str, str]] = None,
                         report: Optional[ReferenceReport] = None
                         ) -> ReferenceReport:
    """Every import statement of the index that names ``path``.

    Also matches lexical module labels (``./util`` in a TypeScript file)
    that point at the file, and reports them as approximate. Files that
    import the target through a name the index cannot map are not visible
    here; that is what ``unresolved`` on the graph is for.
    """
    target = str(path or "").strip().replace("\\", "/")
    result = report if report is not None else ReferenceReport()
    result.target = target
    result.target_kind = "file"
    if not target:
        result.add_reason(INCOMPLETE_CONFIRM_LIMIT)
        result.warnings.append("empty target path")
        return result
    known = {summary.path for summary in index.files}
    module = _module_label(target) if target.endswith(".py") else ""
    lines_by_path = {key: _lines(text) for key, text in (texts or {}).items()}
    for summary in index.files:
        if summary.path == target:
            continue
        result.files_scanned += 1
        for edge in summary.imports:
            resolved = resolve_module(edge.module, summary.path, known)
            matched = (resolved == target or
                       (module and edge.module.lstrip(".") in
                        (module, module.split(".")[-1])))
            if not matched:
                continue
            result.add(SymbolRef(
                path=summary.path, line=edge.line, kind=REF_IMPORT,
                text=_line_text(lines_by_path.get(summary.path, ()),
                                edge.line),
                symbol=edge.module))
        for line, label in getattr(summary, "modules", ()):
            if not _relative_label_matches(label, summary.path, target):
                continue
            result.add(SymbolRef(
                path=summary.path, line=line, kind=REF_IMPORT,
                text=_line_text(lines_by_path.get(summary.path, ()), line),
                symbol=label, approximate=True))
    result.references.sort(key=lambda ref: (ref.path, ref.line))
    if index.truncated:
        result.add_reason(index.truncated_reason or "structure_truncated")
    return result


def _relative_label_matches(label: str, source_path: str, target: str) -> bool:
    """Whether a lexical module label points at ``target`` from its file."""
    text = label.strip()
    if not text.startswith("."):
        return False
    # Drop a file extension the label may carry (``./util.js``).
    for suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue",
                   ".svelte", ".mjs", ".cjs"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    base = posixpath.dirname(source_path)
    joined = posixpath.normpath(posixpath.join(base, text))
    stem = target
    for suffix in sorted({suffix_of(target)}, key=len, reverse=True):
        if suffix and stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    return joined == stem or joined == target


def mark_incomplete_for_walk(report: ReferenceReport,
                             reason: str = INCOMPLETE_WALK_REFUSED) -> None:
    """Record that the host cannot walk the project (F2's refusal)."""
    report.add_reason(reason)
    report.warnings.append(
        "this host cannot enumerate project directories (F2 refusal): the "
        "report covers the indexed files only, not the whole project")


def known_paths(index: StructureIndex) -> Tuple[str, ...]:
    """Indexed paths, sorted (a stable iteration order for callers)."""
    return tuple(sorted(summary.path for summary in index.files))


__all__ = [
    "build_graph", "find_file_references", "find_symbol_references",
    "is_parsed", "known_paths", "literal_marker",
    "mark_incomplete_for_walk", "module_candidates", "resolve_module",
]
