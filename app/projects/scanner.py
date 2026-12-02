"""Project Scanner: filesystem-only, metadata-only project structure scan.

The scanner walks a project root and collects structural facts — file
counts, sizes, extension distribution, a bounded directory tree, entry
files and build/dependency manifests — inside four independent budgets
(files, bytes, depth, elapsed time). It never opens a regular file: every
fact comes from directory listings and ``stat`` metadata (name, size, mtime).
Entry files and manifests are recognised by file name and path rules alone.

The scanner does not know about the database. It returns a
:class:`ScanResult` and :class:`~app.projects.service.ProjectContextService`
owns persistence / scan-run orchestration.

Safety rules:

* Ignored directory names (see :data:`SCAN_IGNORE_DIRS`) are never
  descended into. This is a scanning rule only: the assistant's
  read/write rules are a separate list (``file_access.py``).
* Symbolic links are reported but never followed, so a link cycle cannot
  loop the walk.
* Every directory entry is checked to still resolve inside the project
  root; an escaping entry is recorded as an error and skipped.
* A recoverable error (permission denied, vanished entry, special file)
  is recorded on the result and the scan continues; it never aborts.
* Any budget hit stops the walk promptly and sets ``truncated=True``.
"""
from __future__ import annotations

import os
import stat as stat_module
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import (Any, Callable, Dict, Iterator, List, Optional,
                    Set, Tuple)


SCANNER_VERSION = "1.0"

#: Default number of directory entries shown per tree level.
DEFAULT_MAX_TREE_ENTRIES = 200
#: Default number of directory levels included in ``directory_tree``.
DEFAULT_MAX_TREE_DEPTH = 3

#: Directory names skipped entirely. Compared case-insensitively so a
#: Windows spelling such as ``NODE_MODULES`` is ignored too.
#: ``.vs`` is Visual Studio's per-user state and holds the largest files of a
#: large project (``.suo``, sqlite indexes); read first, it used to exhaust
#: the bytes budget before any source or asset directory was reached.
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

#: Design §3.2 defaults added after the scanner's first release. They stop
#: the scan from spending its budget on build output and editor state.
#: **Scanning only**: the assistant's read/write rules are a separate list
#: (:data:`~app.projects.file_access.DEFAULT_IGNORE_DIRS`) and do not grow
#: with this one.
SCANNER_EXTRA_IGNORE_DIRS: Tuple[str, ...] = (
    "dist",
    "target",
    "bin",
    "vendor",
    "UserSettings",
    "coverage",
    ".next",
    ".nuxt",
)

#: What the scanner skips: the original rules plus the design additions.
SCAN_IGNORE_DIRS: Tuple[str, ...] = DEFAULT_IGNORE_DIRS + \
    SCANNER_EXTRA_IGNORE_DIRS

#: How many ``key_files`` entries the profile summary keeps.
KEY_FILE_LIST_LIMIT = 200
#: Bounded search for a key file placed outside its conventional directory
#: (an ``Assets/`` folder holding a package ``manifest.json``, say). Only
#: directory listings are read, and the time budget still applies.
KEY_SCAN_DEPTH = 4
KEY_SCAN_DIRECTORIES = 20
#: Directory beyond the parents of :data:`KEY_FILE_PATHS` that the key-file
#: pass descends into: ``.asmdef`` files beneath ``Assets/`` are the only
#: record of a Unity project's module layout.
_KEY_SCAN_PARENT = "Assets"

#: Well-known entry files, matched by file name (lower-cased).
ENTRY_FILE_NAMES: Tuple[str, ...] = (
    "main.py",
    "__main__.py",
    "app.py",
    "manage.py",
    "run.py",
    "wsgi.py",
    "asgi.py",
    "index.html",
    "index.js",
    "index.ts",
    "main.js",
    "main.ts",
    "main.tsx",
    "app.js",
    "app.tsx",
    "Program.cs",
    "main.go",
    "main.rs",
    "Main.java",
)

#: Build / dependency manifest files, matched by file name (lower-cased).
MANIFEST_FILE_NAMES: Tuple[str, ...] = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "requirements-dev.txt",
    "pipfile",
    "pipfile.lock",
    "poetry.lock",
    "uv.lock",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "tsconfig.json",
    "vite.config.js",
    "vite.config.ts",
    "webpack.config.js",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "makefile",
    "cmakelists.txt",
    "go.mod",
    "cargo.toml",
    "pom.xml",
    "build.gradle",
    "projectsettings.asset",
    "packages/manifest.json",
    "manifest.json",
)

_ENTRY_NAMES_LOWER = {name.lower() for name in ENTRY_FILE_NAMES}
_MANIFEST_NAMES_LOWER = {name.lower() for name in MANIFEST_FILE_NAMES}

#: Project-level configuration files, matched by path relative to the root
#: (lower-cased, ``/``-separated). They sit at a known place, so the walk can
#: pick them up before any budget is consulted — see
#: :meth:`ProjectScanner._scan_key_files`. A project-type marker (the editor
#: version, the package manifest, the project config) must never be missing
#: just because large asset trees were walked first.
KEY_FILE_PATHS: Tuple[str, ...] = (
    "projectsettings/projectversion.txt",
    "packages/manifest.json",
    "packages/packages-lock.json",
    "projectsettings/projectsettings.asset",
    "projectsettings/qualitysettings.asset",
    "projectsettings/buildprofilesettings.asset",
    "projectsettings/editorsettings.asset",
    "projectsettings/tagmanager.asset",
    "projectsettings/inputmanager.asset",
    "unityversion.txt",
)
_KEY_FILE_PATHS = frozenset(KEY_FILE_PATHS)
#: ``.asmdef`` / ``.asmdef.meta``: every Unity assembly definition.
_KEY_FILE_SUFFIXES: Tuple[str, ...] = (".asmdef", ".asmdef.meta")
#: Suffixes of solution / build / IDE metadata files at the project root
#: (``*.csproj``, ``*.sln``, ``*.csproj.user``). Metadata only: the walk
#: counts them, nothing reads them.
_ROOT_FILE_SUFFIXES: Tuple[str, ...] = (
    ".csproj", ".csproj.user", ".sln", ".slnx", ".slnf", ".suo", ".user",
    ".vcxproj", ".vcxproj.filters", ".xcodeproj",
)

#: Code directories walked first when the bytes budget would otherwise stop
#: the walk inside an asset tree (``Assets/Scripts``, ``src``, ``Source``…).
CODE_DIR_NAMES: Tuple[str, ...] = (
    "scripts", "script", "src", "source", "code", "editor", "runtime",
)
_CODING_NAMES = frozenset(name.lower() for name in CODE_DIR_NAMES)
#: Listing every directory of a project up front is bounded both ways.
CODE_WEIGHT_DIRECTORIES = 2_000
#: Code files kept for the code-first pass (others are left to the walk).
CODE_FILES = 5_000
#: Fewest code files a code-first pass takes: a Unity project's code may be a
#: single ``Assets/Plugins/*.zip`` import, and those files are the only code
#: the summary would otherwise never see.
CODE_RESCUE_MIN_FILES = 50

_EXTENSION_LABEL_FALLBACK = "other"

#: File categories reported alongside the extension counts.
CATEGORY_EXTENSIONS: Dict[str, Set[str]] = {
    "code": {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".cs", ".java",
        ".kt", ".go", ".rs", ".c", ".cc", ".cpp", ".h", ".hpp", ".rb", ".php",
        ".swift", ".m", ".mm", ".lua", ".sh", ".ps1", ".bat", ".vue", ".svelte",
    },
    "markup": {".html", ".htm", ".xml", ".xaml", ".css", ".scss", ".sass", ".less"},
    "data": {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".xml"},
    "docs": {".md", ".rst", ".txt", ".adoc"},
    "asset": {
        ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp",
        ".ttf", ".otf", ".woff", ".woff2", ".mp3", ".wav", ".ogg", ".mp4",
        ".fbx", ".obj", ".mat", ".prefab", ".unity", ".asset",
    },
}

#: The code category, as a fixed tuple for the code-first pass.
CODE_EXTENSIONS: Tuple[str, ...] = tuple(sorted(CATEGORY_EXTENSIONS["code"]))
_CODE_SUFFIXES = frozenset(CODE_EXTENSIONS)


class ScanPathError(Exception):
    """The project path is unusable (missing, not a directory, unresolvable)."""


@dataclass(frozen=True)
class ScanBudget:
    """Limits for one scan. All four are independent; any hit truncates."""

    max_files: int = 20_000
    max_total_bytes: int = 200 * 1024 * 1024
    max_depth: int = 12
    max_seconds: float = 30.0


@dataclass
class ScanResult:
    """Facts collected by one scan. Contains no database state."""

    project_root: str
    files_scanned: int = 0
    total_bytes: int = 0
    truncated: bool = False
    budget_hit: Optional[str] = None  # "files" | "bytes" | "depth" | "time"
    elapsed_seconds: float = 0.0
    errors: List[str] = field(default_factory=list)
    ignored_dirs: List[str] = field(default_factory=list)
    directory_tree: Dict[str, Any] = field(default_factory=dict)
    extension_counts: Dict[str, int] = field(default_factory=dict)
    extension_bytes: Dict[str, int] = field(default_factory=dict)
    category_counts: Dict[str, int] = field(default_factory=dict)
    entry_files: List[str] = field(default_factory=list)
    manifest_files: List[str] = field(default_factory=list)
    directories_scanned: int = 0
    #: Files taken by the key-file pass, with their size and mtime (seconds).
    #: They bypass the walk budgets and are counted in every total.
    key_files: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    #: True once the code-first pass ran on at least one directory: the walk
    #: reached a budget and the code below the remaining directories was
    #: collected from listings instead.
    code_first: bool = False
    #: Code files taken by the code-first pass, in walk order.
    code_end_files: List[str] = field(default_factory=list)

    def to_profile_summary(self) -> Dict[str, Any]:
        """Structure summary written to the project profile.

        Deliberately bounded: the tree is already capped by the scanner, and
        the lists are top-N so a profile row stays small.
        """
        return {
            "scanner_version": SCANNER_VERSION,
            "project_root": self.project_root,
            "files_scanned": self.files_scanned,
            "total_bytes": self.total_bytes,
            "directories_scanned": self.directories_scanned,
            "truncated": self.truncated,
            "budget_hit": self.budget_hit,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "directory_tree": self.directory_tree,
            "extension_counts": self._top(self.extension_counts),
            "extension_bytes": self._top(self.extension_bytes),
            "category_counts": self.category_counts,
            "entry_files": self.entry_files[:50],
            "manifest_files": self.manifest_files[:50],
            "key_files": {
                relative: dict(info) for relative, info in
                sorted(self.key_files.items())[:KEY_FILE_LIST_LIMIT]
            },
            "category_coverage": self._coverage(),
            "code_first": self.code_first,
            "code_end_files": self.code_end_files[:50],
            "ignored_dirs": sorted(set(self.ignored_dirs)),
            "errors": self.errors[:50],
            "error_count": len(self.errors),
        }

    def _coverage(self) -> Dict[str, int]:
        """File count per category.

        ``code`` is listed first: after a budget stop it says whether the
        stop left any source in the summary (and ``code_first`` says whether
        the listing fallback ran).
        """
        ordered = {"code": self.category_counts.get("code", 0)}
        for name in sorted(self.category_counts):
            if name != "code":
                ordered[name] = self.category_counts[name]
        return ordered

    @staticmethod
    def _top(mapping: Dict[str, int], limit: int = 50) -> Dict[str, int]:
        ordered = sorted(mapping.items(), key=lambda item: (-item[1], item[0]))
        return dict(ordered[:limit])


class ProjectScanner:
    """Walk a project directory and return a :class:`ScanResult`.

    Pure filesystem access; safe to instantiate per scan. ``clock`` is a
    monotonic-seconds callable, injectable so the time budget can be tested
    without waiting.
    """

    def __init__(self, budget: Optional[ScanBudget] = None, *,
                 ignore_dirs: Optional[Tuple[str, ...]] = None,
                 max_tree_entries: int = DEFAULT_MAX_TREE_ENTRIES,
                 max_tree_depth: int = DEFAULT_MAX_TREE_DEPTH,
                 clock: Optional[Callable[[], float]] = None) -> None:
        self.budget = budget or ScanBudget()
        names = ignore_dirs if ignore_dirs is not None else SCAN_IGNORE_DIRS
        self._ignore_lower = {name.lower() for name in names}
        self._max_tree_entries = max(0, int(max_tree_entries))
        self._max_tree_depth = max(0, int(max_tree_depth))
        self._clock = clock or time.monotonic
        # Set by the walk, never reset: once the file budget stopped a
        # directory early the code-first pass is not repeated for the rest.
        self._code_overflowed = False

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def scan(self, project_root: str) -> ScanResult:
        """Scan ``project_root`` within the configured budget.

        Raises :class:`ScanPathError` when the root itself is unusable
        (missing, not a directory, or a symbolic link). Recoverable errors
        below the root are recorded on the result, never raised.
        """
        root = self._resolve_root(project_root)
        result = ScanResult(project_root=root.as_posix())
        started = self._clock()
        self._code_overflowed = False

        extensions: Dict[str, int] = result.extension_counts
        ext_bytes: Dict[str, int] = result.extension_bytes
        categories: Dict[str, int] = result.category_counts
        state: Dict[str, Any] = {
            "stop": None, "entries": 0, "elapsed": 0.0, "sizes": {},
            # Files (and the bytes they add) in the directory being walked
            # that the file loop has not reached yet.
            "pending": 0, "pending_bytes": 0,
            "code_first": False,
        }

        counted: Set[str] = set()

        def is_counted(relative: str) -> bool:
            # Case-insensitive: the key-file pass probes a conventional
            # lower-case spelling, the walk reports the on-disk one, and on
            # Windows both name one file.
            return relative.lower() in counted

        def record(relative: str, stat: os.stat_result) -> None:
            """Count one file in every aggregate the summary reports.

            Idempotent per path: the code-first pass may see a file the walk
            is about to visit as well.
            """
            key = relative.lower()
            if key in counted:
                return
            counted.add(key)
            result.files_scanned += 1
            size = int(stat.st_size)
            result.total_bytes += size
            extension = _extension_of(relative.rsplit("/", 1)[-1])
            extensions[extension] = extensions.get(extension, 0) + 1
            ext_bytes[extension] = ext_bytes.get(extension, 0) + size
            category = _category_of(extension)
            categories[category] = categories.get(category, 0) + 1

        self._scan_key_files(root, result, record)

        def on_walk_error(error: OSError) -> None:
            result.errors.append(
                f"cannot list {self._safe_display(error.filename)}: "
                f"{error.strerror or error}")

        for (dirpath, dirnames, filenames, ignored, sizes, pending_sizes,
             listed, counts) in self._walk(root, [root], on_walk_error):
            result.ignored_dirs.extend(ignored)
            state["sizes"] = sizes
            state["listed"] = listed
            state["counts"] = counts
            elapsed = self._clock() - started
            state["elapsed"] = elapsed
            if self._budget_hit(result, elapsed):
                state["stop"] = result.budget_hit
                break
            current = Path(dirpath)
            try:
                relative = current.relative_to(root)
            except ValueError:
                # Should not happen with os.walk, but never trust a path.
                result.errors.append(
                    f"path escapes project root: {current.as_posix()}")
                dirnames[:] = []
                continue
            depth = 0 if relative == Path(".") else len(relative.parts)
            result.directories_scanned += 1

            if depth > self.budget.max_depth:
                result.truncated = True
                result.budget_hit = result.budget_hit or "depth"
                dirnames[:] = []
                continue

            kept_dirs: List[str] = []
            code_dirs: List[Tuple[Path, os.stat_result]] = []
            rescue = self._code_first_needed(result, dirnames, state)
            state["code_first"] = state["code_first"] or rescue
            for name in sorted(dirnames):
                child = current / name
                if self._ignore_lower and name.lower() in self._ignore_lower:
                    result.ignored_dirs.append(name)
                    continue
                if depth + 1 > self.budget.max_depth:
                    result.truncated = True
                    result.budget_hit = result.budget_hit or "depth"
                    continue
                if self._is_escaping(child, root):
                    result.errors.append(
                        f"path escapes project root: {child.as_posix()}")
                    continue
                if child.is_symlink():
                    # Report but never follow: a link cycle must not loop.
                    result.errors.append(
                        f"symlinked directory not followed: "
                        f"{self._relative(child, root)}")
                    continue
                kept_dirs.append(name)
                # What the walk would miss below this directory once the
                # budgets are spent: listed by name and size only, and only
                # when the prediction says this directory is where the walk
                # would stop.
                if not rescue or self._code_overflowed:
                    continue
                code_dirs.extend(self._weight_of_tree(child))

            for index, name in enumerate(filenames):
                if state["stop"]:
                    break
                remaining = filenames[index:]
                state["pending"] = len(remaining)
                state["pending_bytes"] = sum(pending_sizes[name]
                                             for name in remaining)
                path = current / name
                relative_text = self._relative(path, root)
                if self._is_escaping(path, root):
                    result.errors.append(
                        f"path escapes project root: {relative_text}")
                    continue
                try:
                    stat = path.lstat()
                except FileNotFoundError:
                    result.errors.append(f"vanished during scan: {relative_text}")
                    continue
                except OSError as error:
                    result.errors.append(
                        f"cannot stat {relative_text}: "
                        f"{error.strerror or error}")
                    continue

                if path.is_symlink():
                    result.errors.append(
                        f"symlink not followed: {relative_text}")
                    continue
                if not _is_regular_file(stat.st_mode):
                    result.errors.append(f"special file skipped: {relative_text}")
                    continue

                lowered = name.lower()
                # A key file was already counted, listed and classified by
                # the key-file pass; only its place in the tree is recorded
                # here, never a second count.
                if not is_counted(relative_text):
                    record(relative_text, stat)
                    if lowered in _ENTRY_NAMES_LOWER or (
                            depth <= 1 and lowered.endswith(".asmdef")):
                        result.entry_files.append(relative_text)
                    if lowered in _MANIFEST_NAMES_LOWER:
                        result.manifest_files.append(relative_text)

                if self._tree_visible(depth):
                    self._add_tree_entry(result.directory_tree, relative, name)
                if result.files_scanned >= self.budget.max_files:
                    result.truncated = True
                    result.budget_hit = result.budget_hit or "files"
                    state["stop"] = "files"
                elif result.total_bytes >= self.budget.max_total_bytes:
                    result.truncated = True
                    result.budget_hit = result.budget_hit or "bytes"
                    state["stop"] = "bytes"

            if depth < self._max_tree_depth and kept_dirs:
                self._add_tree_children(result.directory_tree, relative,
                                        kept_dirs)

            # The budgets would end the walk before the code below this
            # directory (``Assets/Scripts`` behind gigabytes of textures):
            # take it now, bounded by :data:`CODE_FILES`, so a bytes stop
            # cannot erase the code category.
            if rescue and not self._code_overflowed:
                # The subtrees are taken in the walk's order; the walk then
                # reaches only what the code pass could not fit.
                self._collect_code(result, code_dirs, root, record,
                                   pending=state["pending_bytes"])

        state["elapsed"] = self._clock() - started
        result.elapsed_seconds = state["elapsed"]
        if result.budget_hit is None and self._budget_hit(result,
                                                          state["elapsed"]):
            result.truncated = True
        result.code_first = state["code_first"]
        return result

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _resolve_root(self, project_root: str) -> Path:
        if project_root is None or not str(project_root).strip():
            raise ScanPathError("project root must be a non-empty path")
        raw = Path(str(project_root)).expanduser()
        if raw.is_symlink():
            raise ScanPathError(
                f"project root is a symbolic link: {raw.as_posix()}")
        try:
            root = raw.resolve(strict=True)
        except OSError:
            raise ScanPathError(
                f"project root does not exist: {raw.as_posix()}") from None
        if not root.is_dir():
            raise ScanPathError(
                f"project root is not a directory: {root.as_posix()}")
        return root

    def _budget_hit(self, result: ScanResult, elapsed: float) -> bool:
        # Key files could already have crossed a limit on their own; the walk
        # then does not begin. The hit is reported, the files are kept.
        if result.files_scanned >= self.budget.max_files:
            result.budget_hit = result.budget_hit or "files"
        elif result.total_bytes >= self.budget.max_total_bytes:
            result.budget_hit = result.budget_hit or "bytes"
        elif elapsed >= self.budget.max_seconds:
            result.budget_hit = result.budget_hit or "time"
        if result.budget_hit is not None:
            result.truncated = True
            return True
        return False

    # ------------------------------------------------------------------
    # Key files
    # ------------------------------------------------------------------
    def _scan_key_files(self, root: Path, result: ScanResult,
                        record: Callable[[str, os.stat_result], None]) -> None:
        """Collect project-level configuration before the walk starts.

        The root itself is listed once (version, solution and build metadata,
        the readme), the parents of :data:`KEY_FILE_PATHS` are listed one
        level deep, and ``Assets/`` is searched down to
        :data:`KEY_SCAN_DEPTH` levels / :data:`KEY_SCAN_DIRECTORIES`
        directories for ``.asmdef`` files — a huge asset tree yields what
        was seen rather than stalling the scan. No directory listing is read
        twice, and nothing beyond those directories is visited.

        These files never consume the walk's budget: version, manifest and
        project settings are what makes a project describable at all, and a
        large asset tree walked before them used to exhaust the budget first.
        The ``bytes`` limit is a ceiling for the walked files; the key files
        are reported in the same totals, so ``total_bytes`` may exceed it.
        Symlinks are never followed, missing optional files are not errors.
        """
        started = self._clock()
        seen: Set[str] = set()

        for entry in self._list_children(root):
            self._take_key_file(root, self._relative(entry, root), result,
                                record, seen)
        self._take_assembly_definitions(root, result, record, seen, started)
        for parent in sorted({relative.rsplit("/", 1)[0]
                              for relative in KEY_FILE_PATHS
                              if "/" in relative}):
            # Probed without regard to case, walked by its on-disk spelling:
            # opening ``root / 'packages'`` would report every file below it
            # in lower case (Windows), and the tree node would not be the one
            # the walk creates.
            directory = self._find_child(root, parent)
            if directory is not None:
                self._scan_key_children(directory, root, result, record, seen)
        if self._clock() - started >= self.budget.max_seconds:
            return
        if (root / "Packages").is_dir() or (root / "ProjectSettings").is_dir():
            return
        # Not a conventional layout: a bounded slice of the walk looks for a
        # key file placed elsewhere (an ``Assets/`` package ``manifest.json``).
        for directory in self._bounded_directory_list(root, started):
            self._scan_key_children(directory, root, result, record, seen)

    def _take_assembly_definitions(
            self, root: Path, result: ScanResult,
            record: Callable[[str, os.stat_result], None],
            seen: Set[str], started: float) -> None:
        """Bounded search of ``Assets/`` for ``.asmdef`` files.

        An assembly definition states a Unity module and may sit anywhere in
        the asset tree; the search stops at :data:`KEY_SCAN_DEPTH` levels,
        :data:`KEY_SCAN_DIRECTORIES` directories or the time budget and
        reports what it saw. The walk lists those directories again later
        (the names are not ``seen``), so nothing is counted twice.
        """
        assets = root / _KEY_SCAN_PARENT
        if not assets.is_dir() or assets.is_symlink():
            return
        listed = 0
        stack: List[Tuple[Path, int]] = [(assets, 0)]
        while stack:
            current, level = stack.pop()
            if (level >= KEY_SCAN_DEPTH or listed >= KEY_SCAN_DIRECTORIES or
                    self._clock() - started >= self.budget.max_seconds):
                continue
            listed += 1
            try:
                children = sorted(os.scandir(current), key=lambda e: e.name)
            except OSError:
                continue
            for entry in children:
                try:
                    if entry.is_file(follow_symlinks=False):
                        if entry.name.lower().endswith(_KEY_FILE_SUFFIXES):
                            self._take_key_file(
                                root, self._relative(Path(entry.path), root),
                                result, record, seen)
                        continue
                    if (level + 1 < KEY_SCAN_DEPTH and
                            entry.is_dir(follow_symlinks=False) and
                            entry.name.lower() not in self._ignore_lower):
                        stack.append((Path(entry.path), level + 1))
                except OSError:
                    continue

    @staticmethod
    def _list_children(directory: Path) -> List[Path]:
        """Regular-looking files directly inside ``directory`` (names only)."""
        try:
            with os.scandir(directory) as entries:
                return sorted(
                    (Path(entry.path) for entry in entries
                     if not entry.is_dir(follow_symlinks=False)),
                    key=lambda path: path.name)
        except OSError:
            return []

    def _bounded_directory_list(self, root: Path,
                                started: float) -> List[Path]:
        """Named directories inside a small, bounded slice of the walk."""
        directories: List[Path] = []
        for dirpath, dirnames, _filenames in os.walk(
                root, topdown=True, followlinks=False):
            current = Path(dirpath)
            try:
                depth = len(current.relative_to(root).parts)
            except ValueError:
                depth = 0
            if depth >= KEY_SCAN_DEPTH:
                dirnames[:] = []
            dirnames[:] = sorted(
                name for name in dirnames
                if name.lower() not in self._ignore_lower
                and not (current / name).is_symlink())
            directories.append(current)
            if (len(directories) >= KEY_SCAN_DIRECTORIES or
                    self._clock() - started >= self.budget.max_seconds):
                break
        return directories

    @staticmethod
    def _find_child(root: Path, name: str) -> Optional[Path]:
        """The real child of ``root`` named ``name``, ignoring case.

        The conventional spelling in :data:`KEY_FILE_PATHS` is lower case;
        on a case-insensitive filesystem the directory on disk may not be.
        """
        try:
            with os.scandir(root) as entries:
                for entry in entries:
                    if entry.name.lower() == name:
                        if entry.is_dir(follow_symlinks=False):
                            return Path(entry.path)
                        return None
        except OSError:
            return None
        return None

    def _scan_key_children(self, directory: Path, root: Path,
                           result: ScanResult,
                           record: Callable[[str, os.stat_result], None],
                           seen: Set[str]) -> None:
        """Take the key files directly inside ``directory``."""
        try:
            children = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            return
        for entry in children:
            try:
                if entry.is_file(follow_symlinks=False):
                    self._take_key_file(
                        root, self._relative(Path(entry.path), root),
                        result, record, seen)
            except OSError:
                continue

    def _take_key_file(self, root: Path, relative_text: str,
                       result: ScanResult,
                       record: Callable[[str, os.stat_result], None],
                       seen: Set[str]) -> bool:
        """Record one key file if it exists, is regular and is not a link."""
        key = relative_text.lower()
        if key in seen or key in result.key_files:
            return False
        name = key.rsplit("/", 1)[-1]
        at_root = "/" not in key
        # A ``package.json`` in a source directory belongs to the walk; at the
        # project root it is the project's own manifest — in a Unity project
        # that is Omnisharp's workspace file. The other key files have a known
        # name or a known place, so they are taken wherever they are found.
        root_manifest = at_root and name == "package.json"
        known_place = key in _KEY_FILE_PATHS
        known_suffix = key.endswith(_KEY_FILE_SUFFIXES) or (
            at_root and key.endswith(_ROOT_FILE_SUFFIXES))
        if not (known_place or root_manifest or known_suffix):
            return False
        path = root / relative_text
        if self._is_escaping(path, root):
            return False
        try:
            if path.is_symlink():
                return False
            stat_result = path.lstat()
        except OSError:
            # Absent is normal: KEY_FILE_PATHS lists what may exist.
            return False
        if not _is_regular_file(stat_result.st_mode):
            return False
        seen.add(key)
        # Conventional lower-case paths are probed without regard to case
        # (Windows, macOS); the on-disk spelling is what gets recorded, so
        # the walk and the tree see one name.
        relative_text = path.relative_to(root).as_posix()
        record(relative_text, stat_result)
        result.key_files[key] = {
            "size": int(stat_result.st_size),
            "mtime": round(float(stat_result.st_mtime), 3),
        }
        # Classified by the walk's own rule (``.asmdef`` is an entry file up
        # to one directory deep); an assembly definition below ``Assets/``
        # is a module of this project as well, so it counts wherever it sits.
        # A manifest name, or a conventional project file that the walk never
        # reaches (``ProjectSettings/ProjectVersion.txt``), is a declaration.
        if name in _ENTRY_NAMES_LOWER or (
                name.endswith(".asmdef") and
                (at_root or key.split("/")[0] == "assets")):
            result.entry_files.append(relative_text)
        if name in _MANIFEST_NAMES_LOWER or known_place:
            result.manifest_files.append(relative_text)
        self._place_in_tree(result.directory_tree, root, relative_text)
        return True

    def _place_in_tree(self, tree: Dict[str, Any], root: Path,
                       relative_text: str) -> None:
        """Add a key file to its parent's node when the tree lists it.

        The node is created if the walk has not reached the directory yet;
        its ``dirs`` entry is filled in when (or if) the walk gets there.
        """
        path = root / relative_text
        relative = path.relative_to(root)
        if not self._tree_visible(len(relative.parts) - 1):
            return
        node = self._tree_node(tree, relative.parent)
        name = path.name
        listed = {entry.lower() for entry in node["files"]}
        if name.lower() not in listed and \
                len(node["files"]) < self._max_tree_entries:
            node["files"].append(name)

    def _code_first_needed(self, result: ScanResult, dirnames: List[str],
                           state: Dict[str, Any]) -> bool:
        """True when walking ``dirnames`` next would end the scan here.

        Predicted from the tree already listed — no file is read: the files
        still to walk in this directory, then the files directly inside each
        subdirectory (one step of the walk) and the bytes of its whole
        subtree, are compared with what the budgets have left.
        """
        if self._code_overflowed:
            return False
        pending = state["pending"]
        remaining_files = self.budget.max_files - result.files_scanned
        near_files = remaining_files <= max(
            CODE_RESCUE_MIN_FILES, int(0.1 * self.budget.max_files))
        if pending >= remaining_files or near_files:
            return True
        remaining_bytes = (self.budget.max_total_bytes - result.total_bytes -
                           state["pending_bytes"])
        if remaining_bytes <= 0:
            return True
        remaining_files -= pending
        listed = state.get("listed") or {}
        counts = state.get("counts") or {}
        sizes = state.get("sizes") or {}
        code_below = False
        unreachable = False
        for name in dirnames:
            if self._ignore_lower and name.lower() in self._ignore_lower:
                continue
            if name.lower() in _CODING_NAMES and (
                    sizes.get(name, 0) > self.budget.max_total_bytes // 4):
                # A code directory too large to be walked after the files
                # here: its code is what the summary would lose.
                unreachable = code_below = True
            remaining_bytes -= sizes.get(name, listed.get(name, 0))
            if remaining_bytes <= 0:
                return True
            remaining_files -= counts.get(name, 0)
            if remaining_files <= 0:
                return True
        # Only a code directory that cannot be walked afterwards is taken
        # first; with enough slots left for it, the walk is the better pass.
        return (unreachable and remaining_files >= CODE_RESCUE_MIN_FILES and
                self._code_rescue_slots(remaining_files) >=
                CODE_RESCUE_MIN_FILES)

    def _code_rescue_slots(self, slots: int) -> int:
        """Code files the code-first pass may take while leaving a reserve.

        Half the remaining file slots, never fewer than
        :data:`CODE_RESCUE_MIN_FILES`, so the files walked after the code
        still fit the budget.
        """
        return max(CODE_RESCUE_MIN_FILES, slots // 2) if slots > 0 else 0

    def _collect_code(self, result: ScanResult,
                      code_dirs: List[Tuple[Path, os.stat_result]],
                      root: Path,
                      record: Callable[[str, os.stat_result], None],
                      *, pending: int = 0) -> None:
        """Take code from the subtrees the walk would not reach itself.

        Stops at the files budget, at :data:`CODE_FILES`, or one file short
        of the bytes needed by the files still pending in this directory, so
        those are always walked. The directories whose code was taken are not
        visited afterwards, so nothing is counted twice.
        """
        slots = self.budget.max_files - result.files_scanned
        limit = min(CODE_FILES, self._code_rescue_slots(slots))
        byte_limit = (self.budget.max_total_bytes - result.total_bytes -
                      pending)
        for code_path, stat_result in code_dirs[:limit]:
            size = int(stat_result.st_size)
            if (result.files_scanned >= self.budget.max_files or
                    result.total_bytes + size > byte_limit):
                self._code_overflowed = True
                return
            relative_file = self._relative(code_path, root)
            before = result.files_scanned
            record(relative_file, stat_result)
            # The pass may run again one level down (root, then
            # ``Assets/Scripts``): a file already counted is not listed twice.
            if result.files_scanned > before:
                result.code_end_files.append(relative_file)
        if len(code_dirs) > limit:
            self._code_overflowed = True

    def _tree_visible(self, depth: int) -> bool:
        """Tree lists files of directories shallower than the tree depth."""
        return depth < self._max_tree_depth

    # ------------------------------------------------------------------
    # Code-first pass
    # ------------------------------------------------------------------
    def _weight_of_tree(self, directory: Path
                        ) -> List[Tuple[Path, os.stat_result]]:
        """The code files below ``directory`` (names and sizes only).

        Bounded by :data:`CODE_WEIGHT_DIRECTORIES` directories and
        :data:`CODE_FILES` code files: a small subtree is listed in full,
        a pathological one yields a partial list rather than stalling the
        scan.
        """
        code_files: List[Tuple[Path, os.stat_result]] = []
        visited = 0
        for dirpath, dirnames, filenames in os.walk(
                directory, topdown=True, followlinks=False):
            visited += 1
            if (visited > CODE_WEIGHT_DIRECTORIES or
                    len(code_files) >= CODE_FILES):
                break
            current = Path(dirpath)
            dirnames[:] = sorted(
                name for name in dirnames
                if name.lower() not in self._ignore_lower and
                not (current / name).is_symlink())
            for name in filenames:
                if not _is_code_name(name):
                    continue
                try:
                    stat_result = os.stat(current / name,
                                          follow_symlinks=False)
                except OSError:
                    continue
                if _is_regular_file(stat_result.st_mode):
                    code_files.append((current / name, stat_result))
        return code_files

    def _walk(self, root: Path, stack: List[Path],
              on_listing_error: Callable[[OSError], None]) -> Iterator[
            Tuple[Path, List[str], List[str], List[str], Dict[str, int],
                  Dict[str, int], Dict[str, int], Dict[str, int]]]:
        """``os.walk`` that lists each directory before descending.

        Ignored and symlinked directories are dropped here *before* any of
        their entries is read (the caller records the ignored names). Each
        directory's listings are read once; subdirectories are weighted from
        those listings only (bounded by :data:`CODE_WEIGHT_DIRECTORIES`) and
        yielded largest first, so a budget stop leaves out deep directories
        rather than a bulky asset tree. What follows are the weights the
        listings already gave — bytes per file, bytes and file counts of each
        subdirectory's own listing, bytes per subtree — so the caller
        predicts the code-first pass without listing anything again.
        """
        while stack:
            directory = stack.pop()
            kept: List[str] = []
            filenames: List[str] = []
            ignored: List[str] = []
            try:
                names = sorted(os.listdir(directory))
            except OSError as error:
                # Reported the way ``os.walk(onerror=...)`` did; the
                # directory contributes no entries and is not descended.
                on_listing_error(error)
                continue
            for name in names:
                path = directory / name
                try:
                    if path.is_dir():
                        if name.lower() in self._ignore_lower:
                            # Named for the caller's report; never read.
                            ignored.append(name)
                            continue
                        if path.is_symlink():
                            continue
                        kept.append(name)
                    elif path.is_file():
                        filenames.append(name)
                except OSError:
                    continue
            sizes = _subtree_sizes(directory, kept, self._ignore_lower)
            listed, counts = _listing_sizes(directory, kept)
            file_sizes = _file_sizes(directory, filenames)
            kept.sort(key=lambda name: (-sizes.get(name, 0), name))
            yield (directory, kept, filenames, ignored, sizes, file_sizes,
                   listed, counts)
            for name in reversed(kept):
                stack.append(directory / name)

    # ------------------------------------------------------------------
    # Key files
    # ------------------------------------------------------------------
    @staticmethod
    def _tree_node(tree: Dict[str, Any], relative: Path) -> Dict[str, List[str]]:
        key = "ROOT" if relative == Path(".") else relative.as_posix()
        node = tree.get(key)
        if node is None:
            node = {"dirs": [], "files": []}
            tree[key] = node
        return node

    def _add_tree_entry(self, tree: Dict[str, Any], relative: Path,
                        name: str) -> None:
        # Case-insensitive: the key-file pass may have placed this file
        # first, and Windows has one name for either spelling.
        node = self._tree_node(tree, relative)
        listed = {entry.lower() for entry in node["files"]}
        if name.lower() not in listed and \
                len(node["files"]) < self._max_tree_entries:
            node["files"].append(name)

    def _add_tree_children(self, tree: Dict[str, Any], relative: Path,
                           child_dirs: List[str]) -> None:
        node = self._tree_node(tree, relative)
        for child in child_dirs:
            if len(node["dirs"]) < self._max_tree_entries:
                node["dirs"].append(child)

    @staticmethod
    def _is_escaping(path: Path, root: Path) -> bool:
        """True when ``path`` (or its link target) is outside ``root``."""
        try:
            current = Path(os.path.abspath(str(path)))
        except OSError:
            return True
        try:
            current.relative_to(root)
        except ValueError:
            return True
        try:
            if path.is_symlink():
                target = Path(os.path.realpath(str(path)))
                target.relative_to(root)
        except (OSError, ValueError):
            return True
        return False

    @staticmethod
    def _relative(path: Path, root: Path) -> str:
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            return path.name

    @staticmethod
    def _safe_display(value: Any) -> str:
        if value is None:
            return "<unknown>"
        try:
            return Path(str(value)).as_posix()
        except (TypeError, ValueError):
            return str(value)


# ----------------------------------------------------------------------
# Module helpers
# ----------------------------------------------------------------------
def _is_regular_file(mode: int) -> bool:
    """True for regular files only (not dirs, links, devices, FIFOs)."""
    return stat_module.S_ISREG(mode)


def _extension_of(name: str) -> str:
    lowered = name.lower()
    if lowered.endswith(".tar.gz"):
        return ".tar.gz"
    suffix = Path(lowered).suffix
    if not suffix:
        return _EXTENSION_LABEL_FALLBACK
    return suffix


def _subtree_sizes(directory: str, names: List[str],
                   ignored: Set[str]) -> Dict[str, int]:
    """Bytes below each named subdirectory of ``directory``, listings only.

    ``names`` is every subdirectory of ``directory``: each is summed in full
    (bounded by :data:`CODE_WEIGHT_DIRECTORIES` directories), so the byte
    order of the children never depends on which one was visited last. No
    file contents and no wall clock.
    """
    found: Dict[str, int] = {}
    stack: List[Tuple[str, str]] = [
        (os.path.join(directory, name), name) for name in names]
    budget = CODE_WEIGHT_DIRECTORIES
    while stack and budget > 0:
        current, owner = stack.pop()
        budget -= 1
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.lower() not in ignored:
                                stack.append((entry.path, owner))
                            continue
                        found[owner] = found.get(owner, 0) + int(
                            entry.stat(follow_symlinks=False).st_size)
                    except OSError:
                        continue
        except OSError:
            continue
    for name in names:
        found.setdefault(name, 0)
    return found


def _listing_sizes(directory: str,
                   names: List[str]) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Bytes and file count of each named subdirectory's own listing.

    What one further step of the walk would cost: used to predict the
    code-first pass and to compare a subtree with what the walk takes.
    """
    sizes: Dict[str, int] = {}
    counts: Dict[str, int] = {}
    for name in names:
        total = 0
        number = 0
        try:
            with os.scandir(os.path.join(directory, name)) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        continue
                    try:
                        total += int(entry.stat(follow_symlinks=False).st_size)
                        number += 1
                    except OSError:
                        continue
        except OSError:
            pass
        sizes[name] = total
        counts[name] = number
    return sizes, counts


def _file_sizes(directory: str, names: List[str]) -> Dict[str, int]:
    """Bytes of the named files directly inside ``directory``, listings only.

    A name that cannot be stat'ed (vanished, special file) weighs zero; the
    walk reports it. Used to predict the code-first pass, never to count.
    """
    sizes: Dict[str, int] = {}
    for name in names:
        try:
            sizes[name] = max(0, int(os.stat(
                os.path.join(directory, name),
                follow_symlinks=False).st_size))
        except OSError:
            sizes[name] = 0
    return sizes


def _is_code_name(name: str) -> bool:
    return Path(name.lower()).suffix in _CODE_SUFFIXES


def _category_of(extension: str) -> str:
    for category, members in CATEGORY_EXTENSIONS.items():
        if extension in members:
            return category
    return _EXTENSION_LABEL_FALLBACK


__all__ = [
    "CODE_DIR_NAMES",
    "CODE_EXTENSIONS",
    "KEY_FILE_PATHS",
    "DEFAULT_IGNORE_DIRS",
    "SCANNER_EXTRA_IGNORE_DIRS",
    "SCAN_IGNORE_DIRS",
    "ENTRY_FILE_NAMES",
    "MANIFEST_FILE_NAMES",
    "ProjectScanner",
    "SCANNER_VERSION",
    "ScanBudget",
    "ScanPathError",
    "ScanResult",
]
