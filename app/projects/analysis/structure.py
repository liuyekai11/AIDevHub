"""Source structure extraction (Task F3-A).

Python is parsed with the standard library :mod:`ast`; the other languages
use the F2 definition-rule patterns, which are imported from
``app.projects.file_access`` and never copied. Nothing here lists, reads,
opens or writes files: callers hand in text they already obtained through
:class:`~app.projects.file_access.ProjectFileAccess` (or, for non-project
text such as a pasted snippet, directly).

The ``ast`` path is exact for what Python's grammar records: definitions,
their qualnames, parents and line ranges, and import statements. The
``regex`` path is explicitly an approximation and every summary built by it
says so (``parse="regex"``, ``approximate=True``).
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..file_access import DEFINITION_SUFFIXES, _compiled_rules
from .models import (
    CODE_CLASS, CODE_FUNCTION, CODE_METHOD, CODE_VARIABLE, PARSE_AST,
    PARSE_REGEX, ImportEdge, Symbol,
)

#: Suffixes recognised by the structure layer.
PYTHON_SUFFIXES: Tuple[str, ...] = (".py", ".pyw")
STRUCTURE_SUFFIXES: Tuple[str, ...] = PYTHON_SUFFIXES + tuple(
    suffix for suffix in DEFINITION_SUFFIXES
    if suffix not in PYTHON_SUFFIXES)

#: The F2 rule kinds, kept as they are: F2 already says ``method`` for the
#: C#/Java method rules, and the kind is what F3-C cites when it points at
#: a definition. Python symbols come from ``ast`` and are ``class`` or
#: ``function`` (``ast`` has no method node).
_REGEX_KINDS: Dict[str, str] = {
    "class": CODE_CLASS,
    "function": CODE_FUNCTION,
    "method": CODE_METHOD,
    "variable": CODE_VARIABLE,
}

# ----------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------
@dataclass
class FileStructure:
    """One file's structure.

    ``symbols`` are in source order. ``imports`` exist for Python parsed
    by ``ast`` (the regex path records no import *edges*: their syntax
    varies too much per language for a line rule that would not overstate
    confidence — F3-B's :attr:`modules` carries the files it could name in
    an import statement, and that is all it claims). ``uses`` is
    ``(line, name)`` per identifier the file mentions, from the grammar
    for Python and a comment/string-stripped lexical pass otherwise.
    """

    path: str
    suffix: str
    parse: str
    symbols: List[Symbol] = field(default_factory=list)
    imports: List[ImportEdge] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    uses: List[Tuple[int, str]] = field(default_factory=list)
    modules: List[Tuple[int, str]] = field(default_factory=list)

    @property
    def approximate(self) -> bool:
        """Whether the symbols are a regex approximation, not a parse."""
        return self.parse == PARSE_REGEX

    def definitions(self, name: str) -> List[Symbol]:
        return [symbol for symbol in self.symbols if symbol.name == name]

    def lines_of(self, name: str) -> List[int]:
        """The lines on which ``name`` is used, in ascending order."""
        return sorted({line for line, used in self.uses if used == name})

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": self.path,
            "suffix": self.suffix,
            "parse": self.parse,
            "approximate": self.approximate,
            "symbols": [symbol.to_dict() for symbol in self.symbols],
            "imports": [edge.to_dict() for edge in self.imports],
            "warnings": list(self.warnings),
            "modules": [{"line": line, "module": module}
                        for line, module in self.modules],
        }


# ----------------------------------------------------------------------
# Suffix helpers
# ----------------------------------------------------------------------
def suffix_of(path: str) -> str:
    """The lower-case suffix of ``path`` (``""`` when it has none)."""
    name = str(path or "").replace("\\", "/").rsplit("/", 1)[-1]
    position = name.rfind(".")
    return name[position:].lower() if position > 0 else ""


def supports(path: str) -> bool:
    """Whether the structure layer has an extractor for ``path``."""
    return suffix_of(path) in STRUCTURE_SUFFIXES


def is_python(path: str) -> bool:
    return suffix_of(path) in PYTHON_SUFFIXES


# ----------------------------------------------------------------------
# Python (ast)
# ----------------------------------------------------------------------
class _PythonVisitor(ast.NodeVisitor):
    """Collect definitions and imports with their lexical scope.

    ``qualname`` is the dotted path from the module (``Loader.parse``) and
    ``parent`` the enclosing definition's qualname. ``ast`` has no
    ``method`` node — a method is a function inside a class — so Python
    definitions are ``class`` or ``function`` only; the C#/Java ``method``
    kind comes from the regex rules.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        self.symbols: List[Symbol] = []
        self.imports: List[ImportEdge] = []
        self.uses: List[Tuple[int, str]] = []
        self._scopes: List[str] = []
        self._uses_by_line: Dict[int, set] = {}

    # -- references ---------------------------------------------------
    def _used(self, node: ast.AST, name: str) -> None:
        line = getattr(node, "lineno", 0)
        if line and name not in self._uses_by_line.setdefault(line, set()):
            self._uses_by_line[line].add(name)
            self.uses.append((line, name))

    # -- helpers -----------------------------------------------------
    def _qualname(self, name: str) -> str:
        return ".".join(self._scopes + [name])

    def _definition(self, node: ast.AST, name: str, kind: str) -> None:
        decorators = tuple(
            _unparse(item) for item in getattr(node, "decorator_list", ()))
        parent = self._scopes[-1] if self._scopes else None
        self.symbols.append(Symbol(
            path=self.path, name=name, qualname=self._qualname(name),
            kind=kind, line=getattr(node, "lineno", 0),
            end_line=getattr(node, "end_lineno", None),
            parent=parent, decorators=decorators))
        self._scopes.append(name)
        try:
            self.generic_visit(node)
        finally:
            self._scopes.pop()

    # -- nodes -------------------------------------------------------
    def visit_Name(self, node: ast.Name) -> None:  # noqa: N802
        self._used(node, node.id)

    def visit_Attribute(self, node: ast.Attribute) -> None:  # noqa: N802
        # ``Loader.parse`` records both parts: the leading name (what an
        # import binds) and the attribute (what ``from pkg import Loader``
        # then reaches). The chain itself is not a name.
        parent = node.value
        if isinstance(parent, ast.Name):
            self._used(node, parent.id)
        self._used(node, node.attr)
        self.generic_visit(node)

    def visit_keyword(self, node: ast.keyword) -> None:  # noqa: N802
        if node.arg:
            self._used(node, node.arg)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
        self._definition(node, node.name, CODE_CLASS)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        self._definition(node, node.name, CODE_FUNCTION)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        self.visit_FunctionDef(node)

    def visit_Import(self, node: ast.Import) -> None:  # noqa: N802
        for alias in node.names:
            self.imports.append(ImportEdge(
                path=self.path, module=alias.name, names=(),
                # ``import a.b`` binds ``a`` when it has no alias.
                alias=alias.asname or alias.name.split(".")[0],
                line=node.lineno))
            # The bound name is a use: ``import os`` mentions ``os``.
            self._used(node, alias.asname or alias.name.split(".")[0])
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:  # noqa: N802
        module = "." * (node.level or 0) + (node.module or "")
        for alias in node.names:
            if alias.name == "*":
                continue
            self.imports.append(ImportEdge(
                path=self.path, module=module, names=(alias.name,),
                alias=alias.asname or alias.name, line=node.lineno))
            # ``from .util import helper`` mentions ``helper`` on its line:
            # that is where a symbol's reference chain begins.
            self._used(node, alias.asname or alias.name)
        self.generic_visit(node)


def _unparse(node: ast.AST) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001 - a decorator is descriptive only
        return ""


def extract_python(path: str, text: str) -> FileStructure:
    """Structure of one Python source.

    A file the grammar rejects returns ``parse="regex"`` with a warning
    instead of raising: one broken file must not lose the rest, and the
    caller is told the structure of that file is approximate.
    """
    try:
        tree = ast.parse(text, filename=path)
    except (SyntaxError, ValueError) as error:
        _suffix_of_path = suffix_of(path)
        structure = (extract_regex(path, text)
                     if _RULES.get(_suffix_of_path)
                     else FileStructure(path=path, suffix=_suffix_of_path,
                                        parse=PARSE_REGEX))
        line = getattr(error, "lineno", None)
        message = getattr(error, "msg", None) or str(error)
        structure.warnings.append(
            f"python_syntax_error: line {line}: {message}".rstrip())
        return structure
    visitor = _PythonVisitor(path)
    visitor.visit(tree)
    visitor.symbols.sort(key=lambda item: (item.line, item.qualname))
    visitor.imports.sort(key=lambda item: item.line)
    return FileStructure(path=path, suffix=suffix_of(path), parse=PARSE_AST,
                         symbols=visitor.symbols, imports=visitor.imports,
                         uses=visitor.uses)


def python_tokens(text: str, suffix: str = ".py") -> List[Tuple[int, str]]:
    """The identifiers of one line per line, when ``ast`` cannot help.

    A lexical approximation used for non-Python sources and for Python
    files the grammar rejected: comments and string bodies are removed
    before scanning (``//`` and ``/* … */`` for the JS/C#/Java family via
    the same comment table the definition rules use), so text inside
    quotes or after a comment marker never counts.
    """
    token = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
    uses: List[Tuple[int, str]] = []
    if suffix in PYTHON_SUFFIXES:
        lines = [(number, _strip_python_noise(raw)) for number, raw in
                 enumerate(text.splitlines(), start=1)]
    else:
        lines = _code_lines(text, suffix)
    for number, piece in lines:
        if not piece:
            continue
        for name in token.findall(piece):
            uses.append((number, name))
    return uses


def _strip_python_noise(line: str) -> str:
    """One line with comments and string bodies removed (approximate)."""
    piece = ""
    quote = ""
    position = 0
    while position < len(line):
        char = line[position]
        if quote:
            if char == "\\" and position + 1 < len(line):
                position += 2
                continue
            if line.startswith(quote, position):
                position += len(quote)
                quote = ""
                continue
            position += 1
            continue
        if char == "#":
            break
        if char in "'\"" or line.startswith('"""', position) or \
                line.startswith("'''", position):
            span = 3 if line.startswith('"""', position) or \
                line.startswith("'''", position) else 1
            quote = char * span
            position += span
            continue
        piece += char
        position += 1
    return piece


#: Import statements the lexical path can name, per suffix: an anchored
#: regex per language family. What it captures is the module specifier
#: *text* — an honest, approximate module label, never a resolved path.
_JS_IMPORT = re.compile(
    r"^\s*(?:import|export)\s+(?:type\s+)?"
    r"(?:\*(?:\s+as\s+\w+)?|[\w${},\s*]+?)"
    r"(?:\s+from\s+)?\s*[\"']([^\"']+)[\"']")
_IMPORT_SHAPES: Dict[str, "re.Pattern[str]"] = {
    ".js": _JS_IMPORT,
    ".jsx": _JS_IMPORT, ".ts": _JS_IMPORT, ".tsx": _JS_IMPORT,
    ".mjs": _JS_IMPORT, ".cjs": _JS_IMPORT, ".vue": _JS_IMPORT,
    ".svelte": _JS_IMPORT,
    ".cs": re.compile(r"^\s*using\s+(?:static\s+)?([\w.]+)\s*[=;]"),
    ".java": re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)\s*;"),
    ".kt": re.compile(r"^\s*import\s+([\w.]+)"),
    ".kts": re.compile(r"^\s*import\s+([\w.]+)"),
    ".go": re.compile(r"^\s*(?:import\s+\w+\s+)?[\"']([\w./\-]+)[\"']"),
    ".rs": re.compile(r"^\s*(?:pub\s+)?use\s+([\w:]+)"),
}


def _import_modules(text: str, suffix: str) -> List[Tuple[int, str]]:
    """Module labels a non-Python file names in import statements.

    A coarse lexical pass: it claims only "this line looks like an import
    and names this module text". It never resolves anything — resolution
    against the structure index is the reference layer's job, and it is
    allowed to say it cannot.
    """
    shape = _IMPORT_SHAPES.get(suffix)
    if shape is None:
        return []
    modules: List[Tuple[int, str]] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        match = shape.match(raw)
        if match is not None:
            modules.append((number, match.group(1)))
    return modules


# ----------------------------------------------------------------------
# Other languages (F2 rules as data)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class _Rule:
    kind: str
    pattern: "re.Pattern[str]"


def _rules_for(suffix: str) -> List[_Rule]:
    """The F2 definition rules of one suffix, with the name capturable.

    F2 compiles the rules with the searched name substituted; here the
    name position is replaced by a ``name`` group so one pass finds every
    definition of the file. The patterns themselves come verbatim from
    ``file_access``.
    """
    marker = re.escape("\x00NAME\x00")
    rules: List[_Rule] = []
    for kind, compiled in _compiled_rules(suffix, "\x00NAME\x00"):
        # A rule may mention the name twice (the C# method rule, the Go
        # ``var``/``:=`` rule): the first occurrence is captured, later
        # ones must still consume a name but cannot share the group name.
        pattern = compiled.pattern.replace(
            marker, r"(?P<name>[A-Za-z_$][\w$]*)", 1)
        pattern = pattern.replace(marker, r"[A-Za-z_$][\w$]*")
        rules.append(_Rule(_REGEX_KINDS.get(kind, CODE_VARIABLE),
                           re.compile(pattern)))
    return rules


_RULES: Dict[str, List[_Rule]] = {
    suffix: _rules_for(suffix) for suffix in STRUCTURE_SUFFIXES
    if suffix not in PYTHON_SUFFIXES}

#: Comment shape per suffix: ``(line_prefix, block_open, block_close)``.
_COMMENTS: Dict[str, Tuple[Optional[str], Optional[str], Optional[str]]] = {
    ".js": ("//", "/*", "*/"), ".jsx": ("//", "/*", "*/"),
    ".ts": ("//", "/*", "*/"), ".tsx": ("//", "/*", "*/"),
    ".mjs": ("//", "/*", "*/"), ".cjs": ("//", "/*", "*/"),
    ".vue": ("//", "/*", "*/"), ".svelte": ("//", "/*", "*/"),
    ".cs": ("//", "/*", "*/"), ".java": ("//", "/*", "*/"),
    ".kt": ("//", "/*", "*/"), ".kts": ("//", "/*", "*/"),
    ".go": ("//", "/*", "*/"), ".rs": ("//", "/*", "*/"),
    ".c": ("//", "/*", "*/"), ".h": ("//", "/*", "*/"),
    ".cc": ("/*", "/*", "*/"), ".cpp": ("/*", "/*", "*/"),
    ".cxx": ("/*", "/*", "*/"), ".hpp": ("/*", "/*", "*/"),
    ".hh": ("/*", "/*", "*/"), ".m": ("//", "/*", "*/"),
    ".mm": ("//", "/*", "*/"),
}


def _code_lines(text: str, suffix: str) -> List[Tuple[int, str]]:
    """Lines with (1-based number, text), whole comments removed.

    Removing rather than blanking keeps line numbers exact (the number is
    carried separately). Only whole comments go: a line that starts with
    the language's line-comment token, and block-comment bodies anywhere.
    A trailing ``// comment`` after code stays — no F2 rule matches a
    definition that starts mid-line, so nothing there is a definition.
    """
    prefix, block_open, block_close = _COMMENTS.get(suffix, (None, None, None))
    lines: List[Tuple[int, str]] = []
    in_block = False
    for number, raw in enumerate(text.splitlines(), start=1):
        piece = raw
        if block_open is not None and block_close is not None:
            while True:
                if in_block:
                    end = piece.find(block_close)
                    if end < 0:
                        piece = ""
                        break
                    piece = piece[end + len(block_close):]
                    in_block = False
                    continue
                start = piece.find(block_open)
                if start < 0:
                    break
                end = piece.find(block_close, start + len(block_open))
                if end < 0:
                    piece = piece[:start]
                    in_block = True
                    break
                piece = piece[:start] + piece[end + len(block_close):]
        if prefix is not None and piece.strip().startswith(prefix):
            piece = ""
        lines.append((number, piece))
    return lines


def extract_regex(path: str, text: str) -> FileStructure:
    """Approximate structure of a non-Python source (F2 rules)."""
    suffix = suffix_of(path)
    structure = FileStructure(path=path, suffix=suffix, parse=PARSE_REGEX)
    structure.uses = python_tokens(text, suffix)
    structure.modules = _import_modules(text, suffix)
    rules = _RULES.get(suffix)
    if not rules:
        structure.warnings.append("no_definition_rules")
        return structure
    for number, line in _code_lines(text, suffix):
        if not line:
            continue
        for rule in rules:
            match = rule.pattern.match(line)
            if match is None:
                continue
            name = match.group("name")
            structure.symbols.append(Symbol(
                path=path, name=name, qualname=name, kind=rule.kind,
                line=number))
    return structure


__all__ = [
    "PYTHON_SUFFIXES", "STRUCTURE_SUFFIXES", "FileStructure", "suffix_of",
    "supports", "is_python", "extract_python", "extract_regex",
    "python_tokens",
]
