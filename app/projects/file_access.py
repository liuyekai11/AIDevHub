"""Read-only, bounded file access to one project's directory (Task F2).

The single place where the application touches a project's file contents.
Everything that reads or searches a project goes through
:class:`ProjectFileAccess`, which enforces, in this order:

1. **Containment** — a project-relative path is normalised, joined to the
   root, and its *real* path (symbolic links resolved) must stay inside the
   real root. Absolute paths, drive letters, UNC paths, ``~`` and ``..``
   escapes are rejected before anything is touched.
2. **Ignore rules** — the root's own ignored directory names (imported from
   the scanner, so the scan and the access layer agree) are never entered.
3. **File kinds** — only regular files are read: symbolic links are never
   followed or read, directories are not files, special files are refused.
4. **Size and content** — a file larger than ``max_file_bytes`` is refused
   rather than read; a file with NUL bytes (or bytes that do not decode) in
   its head is refused as binary.
5. **Budgets** — every read and search is bounded by file count, bytes, hit
   count and wall-clock seconds; a budget stop is always reported as
   ``truncated`` with the reason, never silently.

A path check alone would leave a race open: the file can be replaced
between the check and the open. Every read therefore opens the file first
and then re-checks *the object it opened* — its type, its attributes, and
whether its identity is still the path's — and reads through that handle.

A full-path ``lstat`` is not proof on unix: a directory in the middle of
the path can be swapped for a symbolic link after the check, and then both
the open and the ``lstat`` land outside the project, agreeing with each
other. On unix, therefore, the path is never opened by name: the project
root is opened once, and every component is opened relative to the
directory descriptor of its parent (``openat`` / ``dir_fd``) with
``O_NOFOLLOW``, so a component that turns out to be a link fails the open
itself. Listings and searches walk the same way: a directory is descended
only through a descriptor, and the files inside are named only as entries
of that descriptor. The files read are those descriptor-relative opens.
Windows has no descriptor-relative open and cannot enumerate a directory
*descriptor* at all: it verifies the handle it opens with
:func:`_handle_final_path`, which proves reads, but a listing or a walk
needs the directory's contents *from that descriptor*, and enumerating by
name can be re-pointed at an outside junction for exactly the enumeration
and restored before any check. So listing and search refuse on Windows
with ``project_root_unavailable`` rather than return entries they cannot
attribute; reads keep their verified handle. On any platform where the descriptor-relative calls
do not exist the access fails closed the same way — it never falls back to
an ordinary, unproven path.

Nothing is written, cached to disk, or kept between calls; the object is
stateless.

File content is untrusted data. The assistant prompt is built elsewhere
(:mod:`app.projects.assistant`) and marks excerpts as data; this module only
returns text plus stable facts about it.
"""
from __future__ import annotations

import errno
import os
import re
import stat as stat_module
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from ..core.paths import case_insensitive_fs, normalise_project_path
from .scanner import CODE_EXTENSIONS

FILE_ACCESS_VERSION = "1.2"

#: Directories the assistant may never read, search or write in.
#:
#: This is an *access* rule, separate from the scanner's list
#: (:data:`~app.projects.scanner.SCAN_IGNORE_DIRS`). The scanner skips build
#: output such as ``dist/`` or ``vendor/`` to spend its budget on the
#: project's own files; the assistant, which asks for one named path at a
#: time, must still be able to read a vendored source file the user points
#: it to. So the access rules grow only when a directory is a sandbox or a
#: lock store, never because the scanner learned a new name.
#:
#: The entries are exactly the scanner's original rules (the set in force
#: before P1.4-B-β), kept here so this list no longer depends on the
#: scanner's module at all.
DEFAULT_IGNORE_DIRS: Tuple[str, ...] = (
    ".git",
    ".vs",
    "node_modules",
    ".venv",
    "venv",
    "Library",
    "Temp",
    "Obj",
    "Build",
    "Builds",
    "Logs",
    "__pycache__",
    ".pytest_cache",
)

#: Single-file read ceiling. A source file above it is refused by
#: :meth:`ProjectFileAccess.read_text`, not silently cut: the caller is told
#: why (``file_too_large``). A search compares each file's size against it
#: too, so a larger file is skipped instead of read.
DEFAULT_MAX_FILE_BYTES = 256 * 1024

#: Default characters returned by one read; the text is cut with a marker.
DEFAULT_MAX_TEXT_CHARS = 20_000

#: Default search budgets: files visited, bytes read, hits kept, seconds.
DEFAULT_MAX_SEARCH_FILES = 5_000
DEFAULT_MAX_SEARCH_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_SEARCH_HITS = 200
DEFAULT_MAX_SEARCH_SECONDS = 10.0

#: How much of a file's head is inspected to decide whether it is binary.
_BINARY_PROBE_BYTES = 8 * 1024

#: Longest line text a search hit keeps.
_HIT_LINE_CHARS = 200

#: Text files a search may open: the scanner's code extensions plus the
#: data / documentation formats a project usually keeps in text.
TEXT_EXTENSIONS: Tuple[str, ...] = tuple(sorted(
    set(CODE_EXTENSIONS) | {
        ".json", ".jsonc", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".conf",
        ".md", ".markdown", ".rst", ".txt", ".adoc", ".csv", ".tsv",
        ".xml", ".html", ".htm", ".css", ".scss", ".less", ".vue", ".svelte",
        ".gradle", ".properties", ".dockerfile", ".gitignore", ".editorconfig",
        ".env", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd",
    }))
_TEXT_SUFFIXES = frozenset(TEXT_EXTENSIONS)

#: Files with these names carry no suffix but are text.
_TEXT_FILE_NAMES = frozenset({
    "dockerfile", "makefile", "cmakelists.txt", "rakefile", "gemfile",
    "procfile", "jenkinsfile", ".gitignore", ".gitattributes",
    ".dockerignore", ".editorconfig", ".env",
})

# ----------------------------------------------------------------------
# Error codes (stable; the GUI maps them to Chinese)
# ----------------------------------------------------------------------
CODE_INVALID_PATH = "invalid_path"
CODE_PATH_OUTSIDE_PROJECT = "path_outside_project"
CODE_IGNORED_PATH = "ignored_path"
CODE_PATH_NOT_FOUND = "path_not_found"
CODE_NOT_A_FILE = "not_a_file"
CODE_NOT_A_DIRECTORY = "not_a_directory"
CODE_SYMLINK_REJECTED = "symlink_rejected"
CODE_FILE_TOO_LARGE = "file_too_large"
CODE_BINARY_FILE = "binary_file"
CODE_FILE_UNREADABLE = "file_unreadable"
CODE_PROJECT_ROOT_UNAVAILABLE = "project_root_unavailable"
CODE_SEARCH_BUDGET_EXHAUSTED = "search_budget_exhausted"
CODE_INVALID_KEYWORD = "invalid_keyword"

#: Reported by :meth:`ProjectFileAccess.collect` — a request that produced
#: no material for a reason other than an access refusal. Distinct from the
#: ``CODE_*`` values above: they describe one request, not a failure.
MATERIALS_TRUNCATED = "materials_truncated"
NO_SEARCH_HITS = "no_search_hits"


class FileAccessError(Exception):
    """A refused or failed file access, carrying a stable ``code``.

    The message names no file content and no absolute host path; the GUI
    shows the code's Chinese label, never this text.
    """

    def __init__(self, message: str, *, code: str,
                 path: Optional[str] = None) -> None:
        super().__init__(message)
        self.code = code
        self.path = path


# ----------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class FileReadResult:
    """One file's text plus the facts that explain how complete it is."""

    path: str                      # project-relative, POSIX separators
    content: str
    total_chars: int
    line_count: int
    size_bytes: int
    truncated: bool = False        # content cut at ``max_chars``
    binary: bool = False           # always False in a successful read

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": self.path, "total_chars": self.total_chars,
            "line_count": self.line_count, "size_bytes": self.size_bytes,
            "truncated": self.truncated,
        }


@dataclass(frozen=True)
class DirEntry:
    """One child of a listed directory."""

    name: str
    is_directory: bool
    size_bytes: Optional[int] = None

    def to_dict(self) -> Dict[str, object]:
        return {"name": self.name, "is_directory": self.is_directory,
                "size_bytes": self.size_bytes}


@dataclass(frozen=True)
class DirListing:
    """The regular children of one directory, one level only."""

    path: str
    entries: Tuple[DirEntry, ...] = ()
    ignored: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, object]:
        return {"path": self.path,
                "entries": [entry.to_dict() for entry in self.entries],
                "ignored": list(self.ignored)}


@dataclass(frozen=True)
class SearchHit:
    """One matching line: where it is and what it says (clipped)."""

    path: str
    line: int
    text: str
    kind: str = "match"            # "match" | definition kind

    def location(self) -> str:
        return f"{self.path}:{self.line}"

    def to_dict(self) -> Dict[str, object]:
        return {"path": self.path, "line": self.line, "text": self.text,
                "kind": self.kind}


@dataclass(frozen=True)
class SearchResult:
    """Hits plus everything that says how far the search really looked."""

    query: str
    hits: Tuple[SearchHit, ...] = ()
    files_searched: int = 0
    files_skipped: int = 0
    bytes_read: int = 0
    elapsed_ms: int = 0
    truncated: bool = False
    truncated_reason: Optional[str] = None
    #: Whether the walk itself was refused (no verified directory
    #: enumeration on this platform). ``to_dict`` keeps its existing shape;
    #: this is for the callers that must not read the empty result as
    #: "no matches".
    walk_refused: bool = False

    @property
    def hit_count(self) -> int:
        return len(self.hits)

    def to_dict(self) -> Dict[str, object]:
        return {
            "query": self.query,
            "hits": [hit.to_dict() for hit in self.hits],
            "files_searched": self.files_searched,
            "files_skipped": self.files_skipped,
            "bytes_read": self.bytes_read,
            "elapsed_ms": self.elapsed_ms,
            "truncated": self.truncated,
            "truncated_reason": self.truncated_reason,
        }


@dataclass(frozen=True)
class MaterialError:
    """A requested file (or search) that could not be provided."""

    request: str
    code: str

    def to_dict(self) -> Dict[str, object]:
        return {"request": self.request, "code": self.code}


@dataclass(frozen=True)
class FileMaterials:
    """The files and searches attached to one assistant question.

    Returned even when part of the request failed: each failure is listed
    in :attr:`errors` and never blocks the question itself.
    """

    files: Tuple[FileReadResult, ...] = ()
    searches: Tuple[SearchResult, ...] = ()
    errors: Tuple[MaterialError, ...] = ()
    truncated: bool = False

    @property
    def total_chars(self) -> int:
        return (sum(len(item.content) for item in self.files)
                + sum(len(hit.text) + len(hit.location()) + 8
                      for search in self.searches for hit in search.hits))

    @property
    def hit_count(self) -> int:
        return sum(search.hit_count for search in self.searches)

    def to_dict(self) -> Dict[str, object]:
        return {
            "files": [item.to_dict() for item in self.files],
            "searches": [search.to_dict() for search in self.searches],
            "errors": [error.to_dict() for error in self.errors],
            "truncated": self.truncated,
            "total_chars": self.total_chars,
        }


# ----------------------------------------------------------------------
# Definition lookup: regex approximations, declared as such
# ----------------------------------------------------------------------
#: ``(suffixes, kind, pattern)``. Patterns are compiled with ``{name}``
#: substituted by :func:`re.escape` of the requested identifier. This is a
#: *text* approximation, not a parser: a match in a comment or a string is
#: still reported (the result of every hit says it is approximate).
_DEFINITION_RULES: Tuple[Tuple[Tuple[str, ...], str, str], ...] = (
    ((".py", ".pyw"), "class", r"^\s*class\s+{name}\b"),
    ((".py", ".pyw"), "function", r"^\s*(?:async\s+)?def\s+{name}\s*\("),
    ((".py", ".pyw"), "variable", r"^[ \t]*{name}\s*(?::[^=\n]+)?=(?!=)"),
    ((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"),
     "class", r"^\s*(?:export\s+)?(?:default\s+)?class\s+{name}\b"),
    ((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"),
     "function",
     r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*"
     r"{name}\s*\("),
    ((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"),
     "function",
     r"^\s*(?:export\s+)?(?:const|let|var)\s+{name}\s*=\s*"
     r"(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)"),
    ((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"), "variable",
     r"^\s*(?:export\s+)?(?:const|let|var)\s+{name}\s*(?::[^=\n]+)?=(?!=)"),
    ((".cs",), "class",
     r"^\s*(?:\[[^\]]*\]\s*)*(?:(?:public|private|protected|internal|"
     r"abstract|sealed|static|partial)\s+)*(?:class|struct|interface|enum|"
     r"record)\s+{name}\b"),
    ((".cs",), "method",
     r"^\s*(?:\[[^\]]*\]\s*)*(?:(?:public|private|protected|internal|"
     r"static|virtual|override|abstract|async|sealed|new|extern|"
     r"partial)\s+)+[\w<>\[\],.?]+\s+{name}\s*(?:<[^>]*>)?\s*\("),
    ((".java", ".kt", ".kts"), "class",
     r"^\s*(?:(?:public|private|protected|internal|abstract|final|open|"
     r"sealed|data|static)\s+)*(?:class|interface|enum|record|object)\s+"
     r"{name}\b"),
    ((".go",), "function", r"^\s*func\s+(?:\([^)]*\)\s*)?{name}\s*\("),
    ((".go",), "variable",
     r"^\s*(?:var|const)\s+{name}\b|^\s*{name}\s*:?=(?!=)"),
    ((".rs",), "function", r"^\s*(?:pub\([^)]*\)\s+|pub\s+)?(?:async\s+)?"
                           r"fn\s+{name}\s*\("),
    ((".rs",), "class", r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+{name}\b"),
    ((".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".m", ".mm"),
     "class", r"^\s*(?:class|struct)\s+{name}\b"),
)

#: Source suffixes that may carry definitions. Files outside this set only
#: get an exact text match (``match``), never a definition claim.
DEFINITION_SUFFIXES: Tuple[str, ...] = tuple(sorted(
    {suffix for suffixes, _kind, _pattern in _DEFINITION_RULES
     for suffix in suffixes}))

#: How many files ``find_definitions`` inspects (its own budget).
DEFAULT_MAX_DEFINITION_FILES = 5_000

_IDENTIFIER = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*\Z")


def _is_identifier(name: str) -> bool:
    return bool(_IDENTIFIER.match(name or ""))


def _compiled_rules(suffix: str, name: str) -> List[Tuple[str, "re.Pattern[str]"]]:
    escaped = re.escape(name)
    return [(kind, re.compile(pattern.replace("{name}", escaped)))
            for suffixes, kind, pattern in _DEFINITION_RULES
            if suffix in suffixes]


# ----------------------------------------------------------------------
# The access object
# ----------------------------------------------------------------------
class ProjectFileAccess:
    """Read and search one project's files, read-only and bounded.

    ``project_root`` is the registered path (:attr:`ProjectRecord.path`).
    The root is resolved once at construction; each call checks it still
    exists so a moved or unmounted project fails with
    :data:`CODE_PROJECT_ROOT_UNAVAILABLE` instead of reading elsewhere.
    """

    def __init__(self, project_root: str, *, project_id: Optional[int] = None,
                 max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
                 max_text_chars: int = DEFAULT_MAX_TEXT_CHARS,
                 max_search_files: int = DEFAULT_MAX_SEARCH_FILES,
                 max_search_bytes: int = DEFAULT_MAX_SEARCH_BYTES,
                 max_search_hits: int = DEFAULT_MAX_SEARCH_HITS,
                 max_search_seconds: float = DEFAULT_MAX_SEARCH_SECONDS,
                 max_definition_files: int = DEFAULT_MAX_DEFINITION_FILES,
                 ignore_dirs: Sequence[str] = DEFAULT_IGNORE_DIRS,
                 text_extensions: Sequence[str] = TEXT_EXTENSIONS,
                 clock: Optional[Callable[[], float]] = None) -> None:
        raw = str(project_root or "").strip()
        if not raw:
            raise FileAccessError("project root is empty",
                                  code=CODE_PROJECT_ROOT_UNAVAILABLE)
        self.project_id = project_id
        # ``normalise_project_path`` resolves links; the containment check
        # below compares against this real root, so a link inside the
        # project that points outside cannot be used.
        self._root = Path(normalise_project_path(raw))
        self._root_lower = self._root.as_posix().lower()
        self._case_insensitive = case_insensitive_fs(self._root)
        # The root's identity and its fully resolved name, pinned at
        # construction. The resolved path is a name; a parent of the root
        # replaced by a junction or symlink makes that name lead somewhere
        # else. Windows reuses inode numbers (a new directory can report the
        # old one), so the device/inode is checked *and* the name is
        # re-resolved with every link followed: both must still name the
        # directory built on (see :meth:`root_available`).
        try:
            self._root_identity: Optional[Tuple[int, int]] = _identity_of(
                self._root)
        except OSError:
            self._root_identity = None
        try:
            self._root_real = Path(os.path.realpath(str(self._root)))
        except OSError:
            self._root_real = self._root
        self.max_file_bytes = max(0, int(max_file_bytes))
        self.max_text_chars = max(0, int(max_text_chars))
        self.max_search_files = max(0, int(max_search_files))
        self.max_search_bytes = max(0, int(max_search_bytes))
        self.max_search_hits = max(0, int(max_search_hits))
        self.max_search_seconds = max(0.0, float(max_search_seconds))
        self.max_definition_files = max(0, int(max_definition_files))
        self._walk_timed_out = False
        #: Whether the last walk could not enumerate its root safely, so
        #: the search refuses instead of reporting an empty result.
        self._walk_refused = False
        #: Whether this host can open a path component relative to a
        #: directory descriptor, which is what makes the unix traversal race
        #: free. False means every read and walk is refused, never that the
        #: plain path is used instead.
        self._anchored = _descriptor_relative_supported()
        self._ignore = {name.lower() for name in ignore_dirs}
        self._text_suffixes = frozenset(ext.lower() for ext in text_extensions)
        self._clock = clock or time.monotonic

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def root(self) -> Path:
        return self._root

    def root_available(self) -> bool:
        """Whether the root is still the directory it was built on.

        The name must be a directory, not a link itself, and it must still
        be the object pinned at construction — by device/inode *and* by
        fully resolving the name again: a parent replaced by a junction or
        symlink makes the name resolve somewhere else, and on Windows a
        fresh directory can even reuse the old inode number, so neither
        check alone is trusted. Anything that cannot be read is "not the
        same": the refusal a lost root already gets.
        """
        try:
            if not self._root.is_dir() or _is_link(self._root):
                return False
            current = _identity_of(self._root)
        except OSError:
            return False
        if self._root_identity is None or current != self._root_identity:
            return False
        try:
            resolved = Path(os.path.realpath(str(self._root)))
        except OSError:
            return False
        return _same_real_path(resolved, self._root_real) and \
            not _parent_traverses_a_link(self._root)

    # ------------------------------------------------------------------
    # Path safety
    # ------------------------------------------------------------------
    def _can_traverse(self) -> bool:
        """Whether this host's calls allow the race-free traversal.

        Read at call time, not kept from construction: it describes what
        the platform provides right now, and every call on a platform
        without it is refused for its own path rather than silently opened
        by name. Opens and reads need the descriptor-relative calls only;
        the walk asks for more (see :meth:`_can_enumerate`).
        """
        return _descriptor_relative_supported()

    def _can_enumerate(self) -> bool:
        """Whether a directory descriptor can be enumerated, as a walk needs.

        Windows has no ``os.scandir(fd)``: a directory can be opened and
        proven by handle there, but its contents cannot be read through
        that handle. A walk that descended by name instead could be pointed
        at an outside junction for exactly the enumeration and restored
        before any check, so it is refused whole — the search and the
        definition lookup report ``project_root_unavailable`` rather than
        return entries they cannot attribute.
        """
        return self._can_traverse() and _descriptor_enumeration_supported()

    def resolve(self, relative: str) -> Path:
        """The real path of ``relative`` inside the project, or raise.

        Refusals (all :class:`FileAccessError`, with codes): empty or
        non-text; absolute paths, drive letters, UNC paths, ``~``;
        ``..`` that leaves the project; an ignored top-level directory; a
        link — a symbolic link, or a Windows junction / reparse point — in
        any component; a real path outside the project; a missing path.

        ``resolve`` is a *check*, not a guarantee: the caller must re-check
        the object it actually opens (see :meth:`_read_bytes`), because the
        path can be replaced between this check and the open.
        """
        if not self.root_available():
            raise FileAccessError("project root is unavailable",
                                  code=CODE_PROJECT_ROOT_UNAVAILABLE)
        text = str(relative or "").strip()
        if not text:
            raise FileAccessError("path is empty", code=CODE_INVALID_PATH)
        if "\x00" in text:
            raise FileAccessError("path contains a NUL byte",
                                  code=CODE_INVALID_PATH)
        # Absolute in any of its spellings, whatever the host OS.
        normalised = text.replace("\\", "/")
        if (normalised.startswith("/") or normalised.startswith("~")
                or re.match(r"[A-Za-z]:", normalised)
                or normalised.startswith("//")):
            raise FileAccessError("absolute paths are not accepted",
                                  code=CODE_PATH_OUTSIDE_PROJECT, path=text)
        parts = [part for part in normalised.split("/")
                 if part not in ("", ".")]
        if any(part == ".." for part in parts):
            # A ``..`` is legal only when the joined path stays inside.
            joined = os.path.join(self._root.as_posix(), *parts)
            if not self._inside_root(Path(os.path.abspath(joined))):
                raise FileAccessError("path leaves the project",
                                      code=CODE_PATH_OUTSIDE_PROJECT,
                                      path=text)
            parts = [part for part in os.path.normpath(
                "/".join(parts)).split("/") if part not in ("", ".")]
        relative_path = "/".join(parts)
        first = relative_path.split("/", 1)[0].lower()
        if first in self._ignore:
            raise FileAccessError("path is inside an ignored directory",
                                  code=CODE_IGNORED_PATH, path=relative_path)
        candidate = self._root.joinpath(*relative_path.split("/")) \
            if relative_path else self._root
        try:
            if _is_link(candidate):
                raise FileAccessError("links are not read",
                                      code=CODE_SYMLINK_REJECTED,
                                      path=relative_path)
            # Every component, not only the last, must be link-free.
            self._check_components(relative_path)
            real = Path(os.path.realpath(str(candidate)))
        except FileAccessError:
            raise
        except OSError as error:
            raise FileAccessError("path cannot be resolved",
                                  code=CODE_PATH_NOT_FOUND,
                                  path=relative_path) from error
        if not self._inside_root(real):
            raise FileAccessError("path leaves the project",
                                  code=CODE_PATH_OUTSIDE_PROJECT,
                                  path=relative_path)
        if not real.exists():
            raise FileAccessError("path does not exist",
                                  code=CODE_PATH_NOT_FOUND,
                                  path=relative_path)
        # The real path is checked again, after existence, so Windows
        # short (8.3) spellings and any remaining link resolve away first.
        if not self._inside_root(real):
            raise FileAccessError("path leaves the project",
                                  code=CODE_PATH_OUTSIDE_PROJECT,
                                  path=relative_path)
        return real

    def _check_components(self, relative_path: str) -> None:
        """No intermediate directory of the path may be a link.

        A symbolic link and a Windows junction / reparse point are both
        refused: ``Path.is_symlink()`` alone does not see a junction.
        """
        if not relative_path:
            return
        current = self._root
        for part in relative_path.split("/")[:-1]:
            current = current / part
            try:
                if _is_link(current):
                    raise FileAccessError(
                        "symbolic links are not followed",
                        code=CODE_SYMLINK_REJECTED, path=relative_path)
            except OSError:
                raise FileAccessError(
                    "path cannot be resolved",
                    code=CODE_PATH_NOT_FOUND, path=relative_path) from None

    def _inside_root(self, path: Path) -> bool:
        text = path.as_posix()
        if self._case_insensitive:
            text, root = text.lower(), self._root_lower
        else:
            root = self._root.as_posix()
        return text == root or text.startswith(root.rstrip("/") + "/")

    def relative_of(self, path: Path) -> str:
        """POSIX path of ``path`` relative to the root (display form)."""
        try:
            return path.relative_to(self._root).as_posix()
        except ValueError:
            return path.name

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    def read_text(self, relative: str, *,
                  max_chars: Optional[int] = None) -> FileReadResult:
        """Read one project text file, within the size and char limits.

        Raises :class:`FileAccessError` for every refusal; a successful
        read may still be ``truncated`` (content cut at ``max_chars``).
        """
        limit = self.max_text_chars if max_chars is None else max(0, int(
            max_chars))
        real = self.resolve(relative)
        display = self.relative_of(real)
        parts = [part for part in display.split("/") if part]
        raw, size = self._read_bytes(real, display, parts)
        if _looks_binary(raw):
            raise FileAccessError("file is binary", code=CODE_BINARY_FILE,
                                  path=display)
        text = _decode(raw)
        return _read_result(display, text, size, limit)

    def list_dir(self, relative: str = "") -> DirListing:
        """The regular children of one directory (one level).

        Needs a directory the kernel can *enumerate by descriptor*
        (:func:`_descriptor_enumeration_supported`), not just open. A
        listing is the directory's contents, so it can only be attributed
        to a proven directory if it is taken from that directory's own
        descriptor. On Windows no such enumeration exists: the name can be
        pointed at an outside junction for exactly the listing and
        restored before any check that follows, and a post-hoc identity
        comparison is then made against the restored directory and passes.
        The listing is therefore refused whole there
        (``project_root_unavailable``) — a refusal, not a claim of
        protection.
        """
        real = self.resolve(relative) if relative else self._root_checked()
        display = self.relative_of(real) if real != self._root else ""
        if not self._can_enumerate():
            if not self._can_traverse():
                message = ("this platform cannot list project paths safely"
                           if os.name != "nt" else
                           "a directory listing cannot be enumerated by "
                           "handle on this platform")
            else:
                message = ("this platform cannot enumerate a directory "
                           "descriptor safely")
            raise FileAccessError(message,
                                  code=CODE_PROJECT_ROOT_UNAVAILABLE,
                                  path=display)
        handle = _RootHandle(self._root, self._root_identity)
        try:
            with handle.listdir(*[part for part in display.split("/")
                                  if part]) as scanned:
                return self._listing(display, scanned)
        except NotADirectoryError as error:
            raise FileAccessError("not a directory",
                                  code=CODE_NOT_A_DIRECTORY,
                                  path=display) from error
        except _ComponentLink as error:
            raise FileAccessError("links are not followed",
                                  code=CODE_SYMLINK_REJECTED,
                                  path=display) from error
        except FileNotFoundError as error:
            raise FileAccessError("path does not exist",
                                  code=CODE_PATH_NOT_FOUND,
                                  path=display) from error
        except FileAccessError:
            raise
        except OSError as error:
            raise FileAccessError("directory cannot be listed",
                                  code=CODE_FILE_UNREADABLE,
                                  path=display) from error
        finally:
            handle.close()

    def _listing(self, display: str, scanned: "os.ScandirIterator"
                 ) -> DirListing:
        """The regular, link-free children of one already-opened directory."""
        entries: List[DirEntry] = []
        ignored: List[str] = []
        with scanned:
            for entry in scanned:
                try:
                    if _entry_is_link(entry):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name.lower() in self._ignore:
                            ignored.append(entry.name)
                            continue
                        entries.append(DirEntry(entry.name, True))
                    elif entry.is_file(follow_symlinks=False):
                        entries.append(DirEntry(
                            entry.name, False,
                            int(entry.stat(follow_symlinks=False).st_size)))
                except OSError:
                    continue
        entries.sort(key=lambda item: (not item.is_directory,
                                       item.name.lower(), item.name))
        return DirListing(display, tuple(entries), tuple(sorted(ignored)))

    def _root_checked(self) -> Path:
        if not self.root_available():
            raise FileAccessError("project root is unavailable",
                                  code=CODE_PROJECT_ROOT_UNAVAILABLE)
        return self._root

    def _read_bytes(self, real: Path, display: str,
                    parts: Optional[Sequence[str]] = None) -> Tuple[bytes, int]:
        """Open and read the file at ``real``, returning ``(bytes, size)``.

        ``parts`` names the file below the project root; given, the file is
        opened by walking from the root's descriptor (a host that cannot do
        that is refused before anything is opened). Without it the path is
        opened by name and :meth:`_verify_opened` checks the handle. In both
        cases the check runs on the object that is then read.
        """
        if self._can_traverse():
            if parts is None:
                raise FileAccessError("path is empty", code=CODE_INVALID_PATH,
                                      path=display)
            return self._read_anchored(display, parts)
        if os.name == "nt":
            # No descriptor-relative open on Windows; the handle itself is
            # verified instead (see _verify_opened).
            if real.is_dir():
                raise FileAccessError("not a regular file",
                                      code=CODE_NOT_A_FILE, path=display)
            return self._read_by_path(real, display)
        raise FileAccessError(
            "this platform cannot read project paths safely",
            code=CODE_PROJECT_ROOT_UNAVAILABLE, path=display)

    def _size_check(self, size: int, display: str) -> int:
        if size > self.max_file_bytes:
            raise FileAccessError(
                f"file is larger than {self.max_file_bytes} bytes",
                code=CODE_FILE_TOO_LARGE, path=display)
        return size

    def _read_anchored(self, display: str, parts: Sequence[str]
                       ) -> Tuple[bytes, int]:
        """Read the file opened through the project root's descriptor.

        No part of the path is resolved by name-globally: every directory
        component and the file itself were opened relative to the parent
        directory's descriptor with ``O_NOFOLLOW``. An intermediate
        directory replaced by a link after the path checks cannot be reached
        here — its open fails as a link — and the object read is the one
        that came back from the kernel, a regular, link-free file.
        """
        if not parts:
            raise FileAccessError("path is empty", code=CODE_INVALID_PATH,
                                  path=display)
        handle = _RootHandle(self._root, self._root_identity)
        try:
            descriptor = handle.file(*parts)
        except _ComponentLink as error:
            raise FileAccessError("links are not read",
                                  code=CODE_SYMLINK_REJECTED,
                                  path=display) from error
        except NotADirectoryError as error:
            raise FileAccessError("path component is not a directory",
                                  code=CODE_NOT_A_FILE, path=display) from error
        except IsADirectoryError as error:
            raise FileAccessError("not a regular file",
                                  code=CODE_NOT_A_FILE, path=display) from error
        except FileNotFoundError as error:
            raise FileAccessError("path does not exist",
                                  code=CODE_PATH_NOT_FOUND,
                                  path=display) from error
        except OSError as error:
            raise FileAccessError("file cannot be read",
                                  code=CODE_FILE_UNREADABLE,
                                  path=display) from error
        finally:
            handle.close()
        opened = None
        try:
            opened = os.fdopen(descriptor, "rb")
            size = self._size_check(int(os.fstat(opened.fileno()).st_size),
                                    display)
            return opened.read(self.max_file_bytes + 1), size
        except OSError as error:
            raise FileAccessError("file cannot be read",
                                  code=CODE_FILE_UNREADABLE,
                                  path=display) from error
        finally:
            # fdopen did not receive the descriptor if it raised: only the
            # file object it returned closes what the traversal opened.
            if opened is not None:
                opened.close()
            else:
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def _read_by_path(self, real: Path, display: str) -> Tuple[bytes, int]:
        """Read on a host whose handle can be verified by the kernel.

        Used on Windows, where a directory handle can be named by the kernel
        (``GetFinalPathNameByHandleW``), and as the generic route when no
        component list is supplied.

        The object is checked *after* it is opened, not only by path: the
        opened handle's identity (``fstat``) must match ``real``'s current
        identity, so a file replaced in the gap between the path checks and
        this open — swapped for a link, or for something outside — is
        refused instead of read. That identity cannot be established (a
        platform reporting no device or inode, or a second stat that
        disagrees) is a refusal, never a pass. On Windows the same handle is
        also asked for its own path (``GetFinalPathNameByHandleW``): the
        kernel resolves *what was opened*, so a junction or reparse point in
        the middle of the path cannot hide behind a matching identity. No
        second handle is opened by name to check — the check describes the
        object that is read, or it says it could not.
        """
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) \
            | getattr(os, "O_NOINHERIT", 0)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        try:
            try:
                descriptor = os.open(real, flags | nofollow)
            except OSError as error:
                if nofollow and error.errno in (errno.ELOOP,
                                                getattr(errno, "EMLINK", -1)):
                    raise FileAccessError("links are not read",
                                          code=CODE_SYMLINK_REJECTED,
                                          path=display) from error
                raise
            with os.fdopen(descriptor, "rb") as handle:
                opened = os.fstat(handle.fileno())
                size = self._verify_opened(real, handle.fileno(), opened,
                                           display)
                size = self._size_check(size, display)
                return handle.read(self.max_file_bytes + 1), size
        except FileAccessError:
            raise
        except OSError as error:
            raise FileAccessError("file cannot be read",
                                  code=CODE_FILE_UNREADABLE,
                                  path=display) from error

    def _verify_opened(self, real: Path, descriptor: int,
                       opened: "os.stat_result", display: str) -> int:
        """Refuse an opened object that is not the checked regular file.

        ``descriptor`` is the already-opened handle being read. Nothing in
        this check opens the path again: what is compared, and what is
        asked for its final path on Windows, is the object that will be
        read.
        """
        current = None
        if _host_identity_verifiable():
            # The name is looked up again only where it can prove something
            # about the handle: on Windows, inside ``\??\``, a file-name
            # lookup follows every intermediate junction, so the final
            # path of the handle is what says where the read really goes.
            try:
                current = os.lstat(real)
            except OSError as error:
                raise FileAccessError(
                    "file was replaced while it was being opened",
                    code=CODE_SYMLINK_REJECTED, path=display) from error
            # The checks on what was opened come first: a path that is now a
            # link fails because of the link, not because its target differs.
            if _is_handle_reparse_point(current) \
                    or stat_module.S_ISLNK(current.st_mode):
                raise FileAccessError("links are not read",
                                      code=CODE_SYMLINK_REJECTED,
                                      path=display)
        if not stat_module.S_ISREG(opened.st_mode):
            raise FileAccessError("not a regular file",
                                  code=CODE_SYMLINK_REJECTED, path=display)
        if _is_handle_reparse_point(opened):
            raise FileAccessError("links are not read",
                                  code=CODE_SYMLINK_REJECTED, path=display)
        if current is not None and not _same_identity(opened, current):
            raise FileAccessError(
                "file was replaced while it was being opened",
                code=CODE_SYMLINK_REJECTED, path=display)
        final = self._final_path(descriptor)
        if final is not None and not self._inside_root(final):
            raise FileAccessError("links are not read",
                                  code=CODE_SYMLINK_REJECTED, path=display)
        if final is None:
            # The kernel could not name the handle, so the containment of
            # the object actually opened is unproven. Without a name the
            # only evidence of where a handle leads would be a path lookup
            # made after opening, which an intermediate directory can point
            # elsewhere by then; that is not accepted.
            if os.name == "nt":
                raise FileAccessError(
                    "file was replaced while it was being opened",
                    code=CODE_SYMLINK_REJECTED, path=display)
        return int(opened.st_size)

    def _final_path(self, descriptor: int) -> Optional[Path]:
        """Where the opened handle really leads, or ``None``.

        The name comes from the handle being read
        (:func:`_handle_final_path`), never from a fresh open of the path:
        a path opened a second time can describe a different object.
        ``None`` means the platform cannot answer; see
        :func:`_handle_final_path` for why that is not a silent pass.
        """
        return _handle_final_path(descriptor)

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def search(self, keyword: str, *, case_sensitive: bool = False,
               max_hits: Optional[int] = None,
               max_chars: Optional[int] = None,
               max_hit_chars: Optional[int] = None) -> SearchResult:
        """Find a literal keyword in the project's text files, line by line.

        The keyword is a literal string, never a regular expression. Hits
        are reported as ``path:line`` with the line clipped; every budget
        stop marks the result ``truncated`` with its reason. ``max_hit_chars``
        bounds the text of all hits together (a search that runs out stops
        with reason ``chars``); ``max_chars`` bounds each file's text before
        matching, which only shortens lines at the very end of a file.
        """
        needle = str(keyword or "")
        if not needle.strip():
            raise FileAccessError("keyword is empty",
                                  code=CODE_INVALID_KEYWORD)
        if "\x00" in needle:
            raise FileAccessError("keyword contains a NUL byte",
                                  code=CODE_INVALID_KEYWORD)
        limit = self.max_search_hits if max_hits is None else max(0, int(
            max_hits))
        return self._scan_lines(
            query=needle, case_sensitive=case_sensitive, max_hits=limit,
            max_chars=max_chars,
            max_hit_chars=(None if max_hit_chars is None
                           else max(0, int(max_hit_chars))))

    def find_definitions(self, name: str, *,
                         max_hits: Optional[int] = None) -> SearchResult:
        """Find class / function / variable definitions of ``name``.

        A *regex approximation* over known source suffixes, not a parser:
        a match inside a comment or string is still reported. What a
        language can be found by is exactly what ``_DEFINITION_RULES``
        lists — Python class / function / variable, JavaScript and
        TypeScript class / function (including arrow-function
        assignments) / variable, C# type declarations and methods
        (``method``, whether static or not), Java / Kotlin class-like
        declarations (``class``, also interface / enum / record / object),
        Go function (including methods) / variable, Rust function and
        type-like declarations (``class``, also struct / enum / trait),
        C / C++ class and struct. Anything else is only a text match.
        Non-source files are not searched at all here.
        """
        identifier = str(name or "").strip()
        if not _is_identifier(identifier):
            raise FileAccessError("name is not a single identifier",
                                  code=CODE_INVALID_KEYWORD)
        limit = self.max_search_hits if max_hits is None else max(0, int(
            max_hits))
        # A definition lookup looks at source files only: it is bounded by
        # its own file budget, never by the wider keyword-search one.
        return self._walk_scan(
            query=identifier, case_sensitive=True, max_hits=limit,
            max_chars=None, definitions=True,
            max_files=self.max_definition_files)

    def _scan_lines(self, *, query: str, case_sensitive: bool, max_hits: int,
                    max_chars: Optional[int],
                    max_hit_chars: Optional[int] = None,
                    definitions: bool = False) -> SearchResult:
        return self._walk_scan(
            query=query, case_sensitive=case_sensitive, max_hits=max_hits,
            max_chars=max_chars, max_hit_chars=max_hit_chars,
            definitions=definitions, max_files=self.max_search_files)

    def _walk_scan(self, *, query: str, case_sensitive: bool, max_hits: int,
                   max_chars: Optional[int], definitions: bool,
                   max_files: int,
                   max_hit_chars: Optional[int] = None) -> SearchResult:
        """Walk the project and match ``query`` line by line.

        Two budgets bound the visit: the number of candidate files the walk
        yields — every file it reaches counts, whether it is then read,
        skipped as non-text, too large or binary, or fails to open — and
        the wall clock, checked inside the walk as well (a directory scan
        and sort count against it). Reads are bounded by bytes and hits,
        and the kept hits' text by ``max_hit_chars``.
        """
        started = self._clock()
        self._root_checked()
        hits: List[SearchHit] = []
        visited = 0
        files = 0
        skipped = 0
        bytes_read = 0
        reason: Optional[str] = None
        needle = query if case_sensitive else query.lower()

        if max_hits <= 0:
            # A zero hit budget is honoured: nothing is read, all truncated.
            return SearchResult(query=query, truncated=True,
                                truncated_reason="hits")
        if self._elapsed(started) >= self.max_search_seconds:
            # Over before the first file: the walk stops in the same place a
            # budget stop between files would, and says so.
            return SearchResult(query=query, truncated=True,
                                truncated_reason="time")
        walk = self._walk_files(started)
        try:
            while True:
                if self._elapsed(started) >= self.max_search_seconds:
                    # Checked before each pull, not after it: time spent
                    # scanning the next directory counts even when that
                    # directory then ends the walk.
                    reason = "time"
                    break
                if visited >= max_files:
                    # Checked before the pull as well: once the file budget
                    # is spent no further candidate is taken from the walk,
                    # not even one that would only be thrown away.
                    reason = "files"
                    break
                item = next(walk, None)
                if item is None:
                    # A walk ended by its own time check (inside a
                    # directory's scan or sort) looks like a finished walk
                    # here; the flag says which one it was.
                    if self._walk_timed_out:
                        reason = "time"
                    break
                relative, real = item
                visited += 1
                suffix = Path(relative).suffix.lower()
                if definitions and suffix not in DEFINITION_SUFFIXES:
                    continue
                if not definitions and not self._is_text_file(relative):
                    skipped += 1
                    continue
                try:
                    size = int(self._candidate_size(relative))
                except OSError:
                    skipped += 1
                    continue
                if size > self.max_file_bytes:
                    skipped += 1
                    continue
                if bytes_read + size > self.max_search_bytes:
                    reason = "bytes"
                    break
                try:
                    raw, size = self._read_bytes(
                        real, relative,
                        [part for part in relative.split("/") if part])
                    bytes_read += len(raw)
                except FileAccessError:
                    skipped += 1
                    continue
                if _looks_binary(raw):
                    skipped += 1
                    continue
                files += 1
                text = _decode(raw)
                if max_chars is not None:
                    text = _clip(text, max(0, int(max_chars)))[0]
                found = self._match_lines(
                    text, relative, query, needle, case_sensitive, hits,
                    max_hits, definitions, max_hit_chars)
                if found:
                    reason = found
                    break
        finally:
            walk.close()

        elapsed_ms = int(self._elapsed(started) * 1000)
        if self._walk_refused and reason is None and not hits:
            # The walk could only skip: reporting a complete, empty result
            # would read as "no matches", which was never proven. The
            # result says it did not finish and why.
            reason = "walk_unavailable"
        return SearchResult(
            query=query, hits=tuple(hits), files_searched=files,
            files_skipped=skipped, bytes_read=bytes_read,
            elapsed_ms=elapsed_ms, truncated=reason is not None,
            truncated_reason=reason,
            walk_refused=self._walk_refused and not files and not hits)

    def _candidate_size(self, relative: str) -> int:
        """Size of a candidate file, read from its descriptor.

        Where the platform allows it, opening the file is how its size is
        learned — the same link-free, descriptor-relative open the read
        uses; a descriptor cannot be swapped between this call and the read
        that follows (the read opens its own, and verifies it). On Windows
        the name is stat'ed and the size is enforced again on the handle.
        """
        if not self._can_traverse():
            return int(os.lstat(self._root.joinpath(*relative.split("/")))
                       .st_size)
        handle = _RootHandle(self._root, self._root_identity)
        try:
            descriptor = handle.file(*[part for part in relative.split("/")
                                       if part])
        finally:
            handle.close()
        try:
            return int(os.fstat(descriptor).st_size)
        finally:
            os.close(descriptor)

    def _match_lines(self, text: str, relative: str, query: str, needle: str,
                     case_sensitive: bool, hits: List[SearchHit],
                     max_hits: int, definitions: bool,
                     max_hit_chars: Optional[int] = None
                     ) -> Optional[str]:
        """Add hits from one file; return the budget that stopped it.

        ``None`` means "keep going". A hit is kept only while the total
        text of all kept hits (line + location) stays within
        ``max_hit_chars``; when the next one would not fit, the search
        stops with reason ``chars`` — its hits are never over budget.
        """
        rules = (_compiled_rules(Path(relative).suffix.lower(), query)
                 if definitions else [])
        used = sum(len(hit.text) + len(hit.location()) + 8 for hit in hits) \
            if max_hit_chars is not None else 0
        for number, line in enumerate(text.splitlines(), start=1):
            if definitions:
                kind = self._definition_kind(line, rules)
                if kind is None:
                    continue
            elif (line if case_sensitive else line.lower()).find(needle) < 0:
                continue
            hit = SearchHit(relative, number,
                            _clip(line.strip(), _HIT_LINE_CHARS)[0],
                            kind if definitions else "match")
            if max_hit_chars is not None:
                cost = len(hit.text) + len(hit.location()) + 8
                if used + cost > max_hit_chars:
                    return "chars"
                used += cost
            hits.append(hit)
            if len(hits) >= max_hits:
                return "hits"
        return None

    @staticmethod
    def _definition_kind(line: str,
                         rules: List[Tuple[str, "re.Pattern[str]"]]
                         ) -> Optional[str]:
        for kind, pattern in rules:
            if pattern.search(line):
                return kind
        return None

    # ------------------------------------------------------------------
    # Materials: files + searches for one question
    # ------------------------------------------------------------------
    def collect(self, file_paths: Sequence[str] = (),
                keywords: Sequence[str] = (), *,
                max_chars: Optional[int] = None) -> FileMaterials:
        """Read the requested files and run the requested searches.

        Failures are recorded per request and never raised: attaching a
        material must not block the question.

        ``max_chars`` bounds the material *content* — the text of the file
        excerpts plus, for each hit, its line and ``path:line`` location —
        and it is one budget shared by *both* kinds of material: each file
        excerpt (truncation marker included) is cut to what is left, every
        search is given what is left after them (as ``max_hit_chars``) and
        its hits stop before they would exceed it, and once nothing is left
        a search reports no hits and the next file is listed as not
        included (``materials_truncated``) rather than dropped silently.
        :attr:`FileMaterials.total_chars` is exactly that content and so
        never exceeds ``max_chars``.

        The prompt that wraps these materials adds its own tags, headers
        and ``materials_status`` lines around the content; those wrapper
        characters are outside this budget by design (see
        :mod:`app.projects.assistant`).
        """
        budget = self.max_text_chars if max_chars is None else max(0, int(
            max_chars))
        files: List[FileReadResult] = []
        searches: List[SearchResult] = []
        errors: List[MaterialError] = []
        truncated = False
        used = 0
        for request in _unique(file_paths):
            try:
                result = self.read_text(request)
            except FileAccessError as error:
                errors.append(MaterialError(request, error.code))
                continue
            remaining = budget - used
            if remaining <= 0:
                errors.append(MaterialError(request, MATERIALS_TRUNCATED))
                truncated = True
                continue
            if len(result.content) > remaining:
                # ``_clip`` reserves room for its truncation marker, so the
                # clipped excerpt fits in ``remaining`` exactly.
                result = _read_result(result.path, result.content,
                                      result.size_bytes, remaining)
                truncated = True
            files.append(result)
            used += len(result.content)
        for keyword in _unique(keywords):
            remaining = budget - used
            if remaining <= 0:
                searches.append(SearchResult(query=keyword, truncated=True,
                                             truncated_reason="chars"))
                errors.append(MaterialError(keyword, MATERIALS_TRUNCATED))
                truncated = True
                continue
            try:
                result = self.search(keyword, max_hit_chars=remaining)
            except FileAccessError as error:
                errors.append(MaterialError(keyword, error.code))
                continue
            if result.walk_refused:
                # An empty search on a platform that cannot walk is not
                # "no hits": it is the same stable refusal a read by path
                # gets, recorded per request.
                errors.append(MaterialError(keyword,
                                            CODE_PROJECT_ROOT_UNAVAILABLE))
                truncated = True
                continue
            if result.truncated:
                truncated = True
            if not result.hits:
                errors.append(MaterialError(keyword, NO_SEARCH_HITS))
            searches.append(result)
            used += sum(len(hit.text) + len(hit.location()) + 8
                        for hit in result.hits)
        return FileMaterials(tuple(files), tuple(searches), tuple(errors),
                             truncated)

    # ------------------------------------------------------------------
    # Walking
    # ------------------------------------------------------------------
    def _walk_files(self, started: float) -> Iterator[Tuple[str, Path]]:
        """Every candidate regular file below the root, in a stable order.

        Ignored directories and links (symbolic links, junctions / reparse
        points) are never entered or yielded. The walk shares the caller's
        clock: once the time budget is spent it stops — inside a directory
        being enumerated, and inside the ordering that follows (a bounded
        chunked sort whose key checks the clock while it runs), so a huge
        directory cannot overrun the budget while its entries are being
        collected, ordered or yielded. Descending is by relative path only
        (:meth:`_entries`); the path yielded with a file is a name, and a
        read of it goes through the root's descriptor, not through that
        name (see :meth:`_read_bytes`).

        A walk that stops on time sets :attr:`_walk_timed_out`; the search
        reads it once the walk ends so a budget crossed *inside* the walk
        is reported as ``time`` instead of looking like a finished walk. A
        platform with no verified way to enumerate a directory yields
        nothing: the walk is refused up front (:meth:`_can_enumerate`) and
        the search reports a truncated walk rather than an empty project.
        Windows is such a platform: a file read is proven by its handle,
        but no directory there can be enumerated from a proven descriptor.
        """
        self._walk_timed_out = False
        self._walk_refused = False
        if not self._can_enumerate():
            # Every directory below would be refused by :meth:`_entries`,
            # and the root has nowhere else to go: there is no verified
            # way to enumerate a project on this platform, so the walk
            # yields nothing and says it was refused rather than finished.
            # Windows reaches this on every search (no ``scandir(fd)``).
            self._walk_refused = True
            return
        deadline = started + self.max_search_seconds
        stack: List[Path] = [Path()]
        while stack:
            if self._clock() >= deadline:
                self._walk_timed_out = True
                return
            directory = stack.pop()
            # The caller decides how a spent budget is reported; nothing is
            # handed over from a directory that was itself past the end.
            if self._clock() >= deadline:
                self._walk_timed_out = True
                return
            files: List[Tuple[str, Path]] = []
            directories: List[Path] = []
            directory_real = self._root / directory
            # The directory is enumerated lazily — never materialised into
            # one list first — and the clock is checked while the entries
            # stream past, so a directory of any size stays inside the
            # budget instead of blowing past it in one scandir() call.
            try:
                entries = self._entries(directory)
            except FileAccessError:
                # A directory that cannot be enumerated safely (a walk on
                # Windows has no verified route at all) is not entered:
                # the walk carries on elsewhere, and nothing below it is
                # ever reached. At the root there is nowhere else to go,
                # so the caller reports the search as refused.
                if not directory.parts:
                    self._walk_refused = True
                continue
            try:
                with entries as scanned:
                    for index, entry in enumerate(scanned):
                        if index % 64 == 0 and self._clock() >= deadline:
                            self._walk_timed_out = True
                            return
                        try:
                            if _entry_is_link(entry):
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name.lower() not in self._ignore:
                                    directories.append(directory / entry.name)
                            elif entry.is_file(follow_symlinks=False):
                                relative = (directory / entry.name).as_posix()
                                files.append((relative, directory_real
                                              / entry.name))
                        except OSError:
                            continue
            except FileAccessError:
                # A directory that cannot be proven inside the root is
                # skipped, never enumerated by name: the walk carries on
                # elsewhere, and nothing below it is ever reached.
                continue
            except OSError:
                continue
            # The directory is only ordered once it is fully enumerated;
            # the ordering itself is bounded and checked (see _ordered).
            ordered = self._ordered(files, lazy_key=True, deadline=deadline)
            if ordered is None:
                return
            for item in ordered:
                yield item
            ordered_directories = self._ordered(directories, lazy_key=False,
                                                deadline=deadline)
            if ordered_directories is None:
                return
            stack.extend(reversed(ordered_directories))

    def _entries(self, directory: Path) -> "__enter__":
        """An iterator of ``directory``'s entries, opened safely.

        ``directory`` is the project-relative path (``Path()`` for the
        root). On a host that can enumerate a directory descriptor the
        directory is descended from the root's descriptor and its
        descriptor is scanned, so the entries describe exactly the
        directory reached. Everywhere else the enumeration is refused
        rather than taken from a name that could have been pointed
        elsewhere — on a host with no descriptor-relative calls at all, and
        on Windows, where a directory's handle can be proven but not
        enumerated (see :func:`_verified_directory_entries`). The walk
        refuses before reaching this (see :meth:`_can_enumerate`); the
        refusal is repeated here so no other caller can enter it.
        """
        parts = [part for part in directory.as_posix().split("/")
                 if part and part != "."]
        if not self._can_enumerate():
            if os.name != "nt":
                raise FileAccessError(
                    "this platform cannot walk project paths safely",
                    code=CODE_PROJECT_ROOT_UNAVAILABLE)
            return _verified_directory_entries(
                self._root, self._root.joinpath(*parts),
                self._case_insensitive)
        handle = _RootHandle(self._root, self._root_identity)
        try:
            scanned = handle.listdir(*parts)
        except BaseException:
            handle.close()
            raise
        # The listing was opened from an independent root descriptor of its
        # own; nothing about it needs that descriptor kept open.
        return _guarded_entries(scanned, handle)

    def _ordered(self, values: List, *, lazy_key: bool,
                 deadline: float) -> Optional[List]:
        """``values`` in their stable order, or ``None`` once time is spent.

        A bounded sort: the list is cut into :data:`_SORT_CHUNK` slices,
        each slice sorted on its own, and the sorted slices merged pairwise
        (bounded loops, not a tournament of every element), with the clock
        checked between every slice, every merge and every sweep of a merge
        — so no single step of the ordering can run past the budget. The
        clock is checked *during* each slice's sort as well: the key
        function, which the sort itself calls, raises :class:`_WalkTimeout`
        once the budget is spent, so a slice being ordered is interrupted
        where it runs, not only before or after it. ``None`` means the time
        budget was crossed; :attr:`_walk_timed_out` records why.
        """
        if len(values) <= 1:
            if self._clock() >= deadline:
                self._walk_timed_out = True
                return None
            return list(values)
        ordered: List[List] = []
        for start in range(0, len(values), _SORT_CHUNK):
            if self._clock() >= deadline:
                self._walk_timed_out = True
                return None
            chunk = values[start:start + _SORT_CHUNK]
            try:
                chunk.sort(key=_stopping_key(_file_key if lazy_key
                                             else _directory_key,
                                             self._clock, deadline))
            except _WalkTimeout:
                self._walk_timed_out = True
                return None
            if self._clock() >= deadline:
                self._walk_timed_out = True
                return None
            ordered.append(chunk)
        while len(ordered) > 1:
            merged: List[List] = []
            for index in range(0, len(ordered), 2):
                if self._clock() >= deadline:
                    self._walk_timed_out = True
                    return None
                if index + 1 == len(ordered):
                    merged.append(ordered[index])
                    continue
                pair = self._merge(ordered[index], ordered[index + 1],
                                   lazy_key=lazy_key, deadline=deadline)
                if pair is None:
                    self._walk_timed_out = True
                    return None
                merged.append(pair)
            ordered = merged
        return ordered[0]

    def _merge(self, left: List, right: List, *, lazy_key: bool,
               deadline: float) -> Optional[List]:
        """Merge two sorted slices, checking the clock as the sweep goes."""
        key = _file_key if lazy_key else _directory_key
        result: List = []
        left_index = right_index = 0
        while left_index < len(left) and right_index < len(right):
            if len(result) % _MERGE_STEP == 0 and self._clock() >= deadline:
                return None
            if key(left[left_index]) <= key(right[right_index]):
                result.append(left[left_index])
                left_index += 1
            else:
                result.append(right[right_index])
                right_index += 1
        # The tails are appended in bounded segments too: one extend() over a
        # long remaining run would be a window the clock never sees.
        if not self._append_tail(result, left, left_index, deadline):
            return None
        if not self._append_tail(result, right, right_index, deadline):
            return None
        if self._clock() >= deadline:
            return None
        return result

    def _append_tail(self, result: List, source: List, start: int,
                     deadline: float) -> bool:
        """Append ``source[start:]`` in segments of at most 64, clock between.

        ``False`` means the time budget was crossed; the merge is abandoned.
        """
        for begin in range(start, len(source), _MERGE_STEP):
            if self._clock() >= deadline:
                return False
            result.extend(source[begin:begin + _MERGE_STEP])
        return True

    def _elapsed(self, started: float) -> float:
        """Seconds since ``started``, never negative.

        Some platforms carry a coarse monotonic clock. A reading that goes
        backwards is treated as no time passing, not as a negative elapsed
        value that would defeat the budget check.
        """
        return max(0.0, self._clock() - started)

    def _is_text_file(self, relative: str) -> bool:
        name = relative.rsplit("/", 1)[-1].lower()
        if name in _TEXT_FILE_NAMES:
            return True
        return Path(name).suffix.lower() in self._text_suffixes


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
#: Windows constants for :func:`_handle_final_path`.
_FILE_NAME_NORMALIZED = 0x0             # GetFinalPathNameByHandleW flag
_VOLUME_NAME_DOS = 0x0
_ATTR_REPARSE_POINT = 0x400            # FILE_ATTRIBUTE_REPARSE_POINT
#: ``OSError.winerror`` for a name that would have to follow a link
#: (ERROR_CANT_RESOLVE_FILENAME, what ``O_NOFOLLOW`` answers with there).
_WINERROR_CANT_RESOLVE_FILENAME = 1921
class _ComponentLink(Exception):
    """A path component turned out to be a link while it was being opened."""


class _RootHandle:
    """The project root, held by descriptor for one traversal.

    ``descriptor`` is ``None`` on a host that cannot open a path relative to
    a directory descriptor: nothing relative to it can be trusted there, so
    any use of the handle fails closed (see :func:`_descriptor_relative_supported`).
    On Windows ``_read_bytes`` opens and verifies by path instead; the
    handle is API-compatible there but never used for an open.
    """

    def __init__(self, root: Path,
                 expected: Optional[Tuple[int, int]] = None) -> None:
        self.root = root
        self.trusted = False
        if not _descriptor_relative_supported():
            # No call to open relative to a descriptor exists here; the
            # name is not opened at all (the caller refuses first).
            self.descriptor: Optional[int] = None
            return
        try:
            # Open the root by name once. What every later component is
            # checked against is this descriptor, not the name again.
            self.descriptor = os.open(str(root),
                                      os.O_RDONLY | _dir_nofollow())
        except OSError:
            # The name cannot name a directory: nothing can be opened
            # relative to it.
            self.descriptor = None
            return
        # ``O_NOFOLLOW`` on the open protects only the final component: a
        # parent of the root replaced by a link would anchor this handle in
        # the link's target, and every component below would then be
        # "safe" relative to the wrong directory. The root is the one
        # object that cannot be checked by its parent, so the handle itself
        # is asked where it leads (Windows: the kernel's final path), and
        # the answer must be the root's real path — the same one the
        # containment checks use. Where the host cannot answer, the handle
        # is compared with ``expected``, the identity the access pinned at
        # construction; without one there is nothing to compare and the
        # handle is not relied on at all.
        self.trusted = self._proves_root(expected)

    def _proves_root(self, expected: Optional[Tuple[int, int]] = None) -> bool:
        if self.descriptor is None:
            return False
        try:
            stats = os.fstat(self.descriptor)
            if not stat_module.S_ISDIR(stats.st_mode) \
                    or _is_handle_reparse_point(stats):
                return False
        except OSError:
            return False
        final = _handle_final_path(self.descriptor)
        if final is None:
            # Not Windows: ``O_NOFOLLOW`` refuses a link in the last
            # position and every component below is opened relative to
            # this handle, so the descriptor itself is the anchor. The
            # name cannot be asked instead — ``lstat(self.root)`` follows
            # a replaced *parent* exactly as the open did, so the two
            # would agree on the wrong directory. The comparison is with
            # the identity pinned at construction, before any swap.
            if expected is None:
                return False
            opened = (int(stats.st_dev), int(stats.st_ino))
            if not stats.st_dev or not stats.st_ino or \
                    not expected[0] or not expected[1]:
                return False
            return opened == expected
        return _same_real_path(final, self.root)

    def directory(self, *parts: str) -> int:
        """A descriptor for the directory ``parts`` below the root.

        Every component is opened relative to the descriptor of its parent
        with ``O_DIRECTORY | O_NOFOLLOW``, so a component that is a link —
        or is replaced by one between any two steps — fails at that step
        instead of resolving elsewhere. Only the last descriptor is handed
        to the caller (which closes it); the intermediates are closed here.
        Components that do not exist raise :class:`FileNotFoundError`; a
        handle that cannot be opened at all (no ``dir_fd`` support) raises
        :class:`FileAccessError` with ``project_root_unavailable``.
        """
        descriptor = self.descriptor
        if descriptor is None or not self.trusted:
            raise FileAccessError(
                "this platform cannot open project paths safely",
                code=CODE_PROJECT_ROOT_UNAVAILABLE)
        if not parts:
            # The root descriptor belongs to this handle; a caller closes
            # what it is given, so hand it a duplicate.
            return os.dup(descriptor)
        held: List[int] = []
        try:
            for name in parts:
                child = _open_at(descriptor, name, _dir_nofollow())
                try:
                    if not stat_module.S_ISDIR(os.fstat(child).st_mode):
                        raise NotADirectoryError(errno.ENOTDIR, name)
                except BaseException:
                    os.close(child)
                    raise
                held.append(child)
                descriptor = child
            # The last descriptor is the caller's; the rest are not.
            for item in held[:-1]:
                try:
                    os.close(item)
                except OSError:
                    pass
            held.clear()
            return descriptor
        finally:
            # Anything still held here is from a failed step.
            for item in held:
                try:
                    os.close(item)
                except OSError:
                    pass

    def file(self, *parts: str) -> int:
        """Open the final component as a regular file, relative to its parent.

        The parent directories are opened as :meth:`directory` does; the
        file itself is opened with ``O_NOFOLLOW`` relative to that
        descriptor, so it is a link-free object in the directory that was
        descended, whatever the full path spells now.
        """
        parent = self.directory(*parts[:-1])
        descriptor = None
        try:
            descriptor = _open_at(parent, parts[-1], _file_flags())
        finally:
            os.close(parent)
        try:
            stats = os.fstat(descriptor)
            if not stat_module.S_ISREG(stats.st_mode) \
                    or _is_handle_reparse_point(stats):
                raise IsADirectoryError(errno.EISDIR, "not a regular file",
                                        parts[-1])
        except BaseException:
            # Anything that refuses the opened file closes it: the caller
            # only ever closes a descriptor that was returned.
            os.close(descriptor)
            raise
        return descriptor

    def listdir(self, *parts: str) -> "os.ScandirIterator":
        """A listing of the directory ``parts``, opened by descriptor.

        On unix the descriptor itself is scanned, so the entries describe
        exactly the directory that was descended. Windows cannot scan a
        descriptor at all, so reaching this on Windows is a refusal rather
        than an unverified listing.
        """
        if not _descriptor_relative_supported() or not self.trusted:
            raise FileAccessError(
                "this platform cannot list project paths safely",
                code=CODE_PROJECT_ROOT_UNAVAILABLE)
        listing = self.directory(*parts)
        try:
            # Hand the descriptor to the iterator, which closes it when
            # the listing is closed: entries are resolved from it as they
            # are read. If the iterator could not be created, the caller
            # could not close what it never received — close it here.
            return os.scandir(listing)
        except BaseException:
            os.close(listing)
            raise

    def close(self) -> None:
        if self.descriptor is not None:
            os.close(self.descriptor)
            self.descriptor = None


def _descriptor_relative_supported() -> bool:
    """Whether this host can open a path relative to a directory descriptor.

    The check is on the functions, not on the operating system's name: a
    platform without ``dir_fd`` support cannot make the traversal
    race-free, and there the access refuses rather than reading by path.
    This includes Windows, whose ``dir_fd`` and ``O_NOFOLLOW`` are not
    implemented (``os.supports_dir_fd`` is empty); Windows instead verifies
    the handle it opened with :func:`_handle_final_path`.
    """
    supports = getattr(os, "supports_dir_fd", ())
    return os.open in supports and os.stat in supports \
        and getattr(os, "O_NOFOLLOW", 0) != 0 \
        and getattr(os, "O_DIRECTORY", 0) != 0


def _descriptor_enumeration_supported() -> bool:
    """Whether a directory *descriptor* can be enumerated, not just opened.

    Asked of the very ``scandir`` object this module calls: a host whose
    ``scandir`` does not accept ``fd`` (Windows' does not) says so by
    omission from ``os.supports_fd``. Every listing (``list_dir``) and
    every walk (``search`` / ``find_definitions``) needs it: the entries
    must come from the proven descriptor, never from a name that could be
    re-pointed while they are read.
    """
    return getattr(os, "scandir", None) in getattr(os, "supports_fd", ())


def _guarded_entries(scanned: "os.ScandirIterator",
                     leaked: Optional[_RootHandle]) -> "_GuardedEntries":
    return _GuardedEntries(scanned, leaked)


def _host_identity_verifiable() -> bool:
    """Whether a second lookup of the name proves anything about the handle.

    On Windows a file-name lookup passes through ``\\??\\``, which follows
    every intermediate junction; the identity of the second lookup is
    therefore evidence about the opened object. On unix a lookup follows a
    symbolic link anywhere in the path, so a path that was swapped after the
    open describes somewhere else and says nothing about the handle; the
    descriptor-relative open is what proves the unix read instead. A
    directory descriptor, when the platform has one, is scanned instead,
    so this is only consulted where the handle is read by path.
    """
    return os.name == "nt"


class _GuardedEntries:
    """A directory listing that closes what it was opened from.

    The walk opens one root descriptor per directory it enumerates; this
    closes it when the listing is closed or when the walk abandons it, so
    no descriptor leaks while many directories are visited.
    """

    def __init__(self, scanned: "os.ScandirIterator",
                 leaked: Optional[_RootHandle]) -> None:
        self._scanned = scanned
        self._leaked = leaked

    def __iter__(self):
        return iter(self._scanned)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self) -> None:
        try:
            self._scanned.close()
        finally:
            if self._leaked is not None:
                self._leaked.close()


def _file_flags() -> int:
    """Flags for opening the final component: read-only, never follow a link."""
    return (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0))


def _dir_nofollow() -> int:
    """Flags for opening an intermediate directory: a real directory, no link."""
    return (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_NOFOLLOW", 0))


def _is_link_refusal(error: OSError) -> bool:
    """Whether ``error`` is the kernel refusing to follow a link.

    ``O_NOFOLLOW`` answers ``ELOOP`` on unix. On Windows an ``OSError``
    raised with that errno is reported as ``ERROR_CANT_RESOLVE_FILENAME``
    (errcode 10062), which is not ``errno.ELOOP``: both spellings count.
    """
    return error.errno in (errno.ELOOP, getattr(errno, "EMLINK", -1),
                           _WINERROR_CANT_RESOLVE_FILENAME,
                           _WINERROR_CANT_RESOLVE_FILENAME & 0xFFFF)


def _open_at(descriptor: int, name: str, flags: int) -> int:
    """``os.open`` relative to ``descriptor`` with ``O_NOFOLLOW``.

    A component that is a symbolic link is refused at the open itself
    (``ELOOP`` / ``EMLINK``); it is never followed and then checked.
    """
    try:
        return os.open(name, flags, dir_fd=descriptor)
    except OSError as error:
        if _is_link_refusal(error):
            raise _ComponentLink(name) from error
        raise


#: How many entries one bounded sort step orders at a time.
_SORT_CHUNK = 512

#: How many entries a merge appends or compares between clock checks.
_MERGE_STEP = 64


class _WalkTimeout(Exception):
    """The walk's time budget was crossed while entries were being ordered."""


def _file_key(pair: Tuple[str, Path]) -> str:
    """Order files by their project-relative path, case-insensitively."""
    return pair[0].lower()


def _directory_key(path: Path) -> str:
    """Order directories by their name, case-insensitively."""
    return path.name.lower()


def _stopping_key(key, clock, deadline: float):
    """``key``, but raises :class:`_WalkTimeout` once the clock is spent.

    A list's ``sort(key=...)`` calls this function from inside the sort
    itself, so the budget is checked while the ordering runs — not only
    before and after it.
    """
    def checked(value):
        if clock() >= deadline:
            raise _WalkTimeout()
        return key(value)
    return checked


def _handle_final_path(descriptor: int) -> Optional[Path]:
    """Where the *opened* handle really leads, per the Windows kernel.

    ``descriptor`` is a file descriptor that is already open and will be
    read. Its OS handle is taken from it (``msvcrt.get_osfhandle``) and
    asked directly — no second ``CreateFile`` by name, which could describe
    a different object than the one being read. The handle is borrowed,
    not owned: it is not closed here, the caller's ``os.fdopen`` closes it.

    The kernel resolves what the handle refers to, so a path that leads
    through a junction, symbolic link or reparse point answers with the
    real target name; the caller compares that against the project root.
    ``None`` on every other platform and whenever the kernel's answer is
    unavailable; the caller decides what that means (see
    :meth:`ProjectFileAccess._verify_opened`: on Windows it is a refusal).
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_final_path = kernel32.GetFinalPathNameByHandleW
        get_final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR,
                                   wintypes.DWORD, wintypes.DWORD]
        get_final_path.restype = wintypes.DWORD

        handle = msvcrt.get_osfhandle(descriptor)
        if not handle or handle == -1:
            return None
        handle = wintypes.HANDLE(handle)
        flags = _FILE_NAME_NORMALIZED | (_VOLUME_NAME_DOS << 1)
        needed = get_final_path(handle, None, 0, flags)
        if not needed:
            return None
        buffer = ctypes.create_unicode_buffer(needed + 1)
        written = get_final_path(handle, buffer, needed + 1, flags)
        if not written or written > needed:
            return None
        raw = buffer.value
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        return None
    if raw.startswith("\\\\?\\UNC\\"):
        raw = "\\\\" + raw[len("\\\\?\\UNC\\"):]
    elif raw.startswith("\\\\?\\"):
        raw = raw[len("\\\\?\\"):]
    return Path(raw) if raw else None


def _inside_text(text: str, root_text: str, case_insensitive: bool) -> bool:
    """:meth:`ProjectFileAccess._inside_root` for two already-spelled paths."""
    if case_insensitive:
        text, root_text = text.lower(), root_text.lower()
    if text == root_text:
        return True
    return text.startswith(root_text.rstrip("\\/") + os.sep) \
        or text.startswith(root_text.rstrip("/") + "/")


def _same_real_path(final: Path, root: Path) -> bool:
    """Whether the handle's kernel path is the root's real path.

    ``root`` is the resolved project root (``normalise_project_path``);
    ``final`` is what the kernel says an opened handle refers to. A root
    anchored through a replaced parent answers with the link's target and
    fails here. Case-insensitivity follows the host filesystem's own rule.
    """
    final_text, root_text = final.as_posix(), root.as_posix()
    if final_text.startswith("//") and not root_text.startswith("//"):
        final_text = final_text[1:]
    return _inside_text(final_text, root_text,
                        case_insensitive_fs(root)) and \
        _inside_text(root_text, final_text, case_insensitive_fs(root))


def _verified_directory_entries(root: Path, directory: Path,
                                case_insensitive: bool) -> "_GuardedEntries":
    """The Windows walk enumeration: refused, because it cannot be proven.

    A directory opened and proven by its handle says what the *handle*
    holds; it says nothing about where the *name* the enumeration must use
    points a moment later. The name can be pointed at an outside junction
    for exactly the duration of the enumeration and restored before any
    check that follows, so a comparison after the enumeration is always
    made against the restored directory and always passes — there is no
    post-hoc comparison, re-resolution or second handle that shows the
    yielded entries came from the proven object. Rebuilding the
    enumeration from the handle (``NtQueryDirectoryFile`` through ctypes)
    is outside the supported Python API and is not used: a home-grown
    enumerator would not be proven either.

    So the walk refuses here (``project_root_unavailable``), and this is a
    refusal rather than a claim of protection. A single listing
    (:meth:`ProjectFileAccess.list_dir`) needs exactly the same
    enumeration, so it is refused by the same rule on this platform; the
    reads keep their verified-handle route, because a read is taken from
    the handle it opened, never from a name.
    """
    raise FileAccessError(
        "a directory walk cannot be enumerated by handle on this platform",
        code=CODE_PROJECT_ROOT_UNAVAILABLE, path=str(directory))


def _identity_of(path: Path) -> Tuple[int, int]:
    """``(st_dev, st_ino)`` of ``path`` as the host reports it now."""
    stats = os.lstat(path) if path.is_symlink() else os.stat(path)
    return (int(stats.st_dev), int(stats.st_ino))


def _parent_traverses_a_link(path: Path) -> bool:
    """Whether reaching ``path`` from the filesystem root crosses a link.

    A symbolic link, a Windows junction or any other reparse point in a
    parent of the project root would anchor the project in that target.
    ``path`` itself is not examined: a project root that *is* spelled
    through a link was already resolved by ``normalise_project_path`` at
    construction, so a link found now is one that appeared since.
    """
    root = Path(path)
    for parent in reversed(root.parents):
        if parent == parent.parent:
            # The filesystem root or a bare drive (``D:\``) cannot be a link.
            continue
        if _is_link(parent):
            return True
    return False


def _is_reparse_point(path: Path) -> bool:
    """True when ``path`` itself is a Windows junction / reparse point."""
    try:
        return bool(getattr(os.lstat(path), "st_file_attributes", 0)
                    & _ATTR_REPARSE_POINT)
    except OSError:
        return False


def _is_link(path: Path) -> bool:
    """A symbolic link — or, on Windows, a junction / reparse point.

    ``Path.is_symlink()`` does not see a junction: a junction is a
    directory whose attributes carry the reparse-point bit, and following
    it leaves the project silently. Both count as a link here.
    """
    try:
        if path.is_symlink():
            return True
    except OSError:
        return False
    return _is_reparse_point(path)


def _entry_is_link(entry: "os.DirEntry") -> bool:
    """:func:`_is_link` for a directory-walk entry (no extra stat)."""
    try:
        if entry.is_symlink():
            return True
        stats = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    return bool(getattr(stats, "st_file_attributes", 0) & _ATTR_REPARSE_POINT)


def _is_handle_reparse_point(stats: "os.stat_result") -> bool:
    """What was opened carries the reparse-point bit (a link or junction)."""
    return bool(getattr(stats, "st_file_attributes", 0) & _ATTR_REPARSE_POINT)


def _same_identity(opened: "os.stat_result", current: "os.stat_result") \
        -> bool:
    """Whether two stats describe the same file object.

    Compares device and inode numbers. When either side reports no device
    or inode (a zero), identity *cannot be verified* — that is not a pass.
    The answer is ``False`` so the caller refuses the read: an identity
    that cannot be checked is treated as not proven, never as proven. On
    filesystems that do report both numbers this only triggers in the
    replacement race it exists to catch.
    """
    if not opened.st_dev or not opened.st_ino \
            or not current.st_dev or not current.st_ino:
        return False
    return (opened.st_dev, opened.st_ino) == (current.st_dev, current.st_ino)


def _unique(values: Sequence[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for value in values or ():
        text = str(value or "").strip()
        # Same file, different spelling (``./x``, ``pkg/../x``, case on a
        # case-insensitive filesystem) is one request.
        key = os.path.normpath(text.replace("\\", "/")).lower()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _looks_binary(raw: bytes) -> bool:
    """NUL in the head, or a high share of bytes that cannot start UTF-8."""
    head = raw[:_BINARY_PROBE_BYTES]
    if b"\x00" in head:
        return True
    if not head:
        return False
    try:
        head.decode("utf-8")
        return False
    except UnicodeDecodeError as error:
        # A cut in the middle of a multi-byte character at the probe edge is
        # not binary; decoding the rest decides.
        pass
    control = sum(1 for byte in head
                  if byte < 8 or 14 <= byte < 32)
    return control > max(8, len(head) // 100)


def _decode(raw: bytes) -> str:
    text = raw.decode("utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _clip(text: str, limit: int) -> Tuple[str, bool]:
    """Clip ``text`` to at most ``limit`` characters, *marker included*.

    The ``…（已截断）`` marker is part of the result, so a clipped string is
    never longer than ``limit``: callers that subtract the result from a
    remaining budget cannot be pushed past it by the marker. The newline
    before the marker is only added when it fits; a limit too small for the
    whole marker clips the marker itself. Empty is returned only when the
    budget cannot hold any visible character.
    """
    if limit <= 0:
        return "", bool(text)
    if len(text) <= limit:
        return text, False
    marker = "…（已截断）"
    # The marker plus the newline that sets it apart is 7 characters: that
    # whole suffix is what has to fit inside ``limit``.
    suffix = "\n" + marker
    if limit > len(suffix):
        return text[:limit - len(suffix)] + suffix, True
    if limit >= len(marker):
        return text[:limit - len(marker)] + marker, True
    return text[:limit], True


def _read_result(path: str, text: str, size_bytes: int,
                 limit: int) -> FileReadResult:
    clipped, truncated = _clip(text, limit)
    return FileReadResult(
        path=path, content=clipped, total_chars=len(text),
        line_count=text.count("\n") + (0 if text.endswith("\n") or not text
                                       else 1),
        size_bytes=size_bytes, truncated=truncated)


__all__ = [
    "CODE_BINARY_FILE",
    "CODE_FILE_TOO_LARGE",
    "CODE_FILE_UNREADABLE",
    "CODE_IGNORED_PATH",
    "CODE_INVALID_KEYWORD",
    "CODE_INVALID_PATH",
    "CODE_NOT_A_DIRECTORY",
    "CODE_NOT_A_FILE",
    "CODE_PATH_NOT_FOUND",
    "CODE_PATH_OUTSIDE_PROJECT",
    "CODE_PROJECT_ROOT_UNAVAILABLE",
    "CODE_SEARCH_BUDGET_EXHAUSTED",
    "CODE_SYMLINK_REJECTED",
    "DEFAULT_IGNORE_DIRS",
    "DEFAULT_MAX_FILE_BYTES",
    "DEFAULT_MAX_SEARCH_BYTES",
    "DEFAULT_MAX_SEARCH_FILES",
    "DEFAULT_MAX_SEARCH_HITS",
    "DEFAULT_MAX_SEARCH_SECONDS",
    "DEFAULT_MAX_TEXT_CHARS",
    "DEFINITION_SUFFIXES",
    "DirEntry",
    "DirListing",
    "FILE_ACCESS_VERSION",
    "FileAccessError",
    "FileMaterials",
    "FileReadResult",
    "MATERIALS_TRUNCATED",
    "MaterialError",
    "NO_SEARCH_HITS",
    "ProjectFileAccess",
    "SearchHit",
    "SearchResult",
    "TEXT_EXTENSIONS",
]
