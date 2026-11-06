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

* Ignored directory names (see :data:`DEFAULT_IGNORE_DIRS`) are never
  descended into.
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
from typing import Any, Callable, Dict, List, Optional, Set, Tuple


SCANNER_VERSION = "1.0"

#: Default number of directory entries shown per tree level.
DEFAULT_MAX_TREE_ENTRIES = 200
#: Default number of directory levels included in ``directory_tree``.
DEFAULT_MAX_TREE_DEPTH = 3

#: Directory names skipped entirely. Compared case-insensitively so a
#: Windows spelling such as ``NODE_MODULES`` is ignored too.
DEFAULT_IGNORE_DIRS: Tuple[str, ...] = (
    ".git",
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
# Unity entry file: an ``.asmdef`` file is a project assembly marker.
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
            "ignored_dirs": sorted(set(self.ignored_dirs)),
            "errors": self.errors[:50],
            "error_count": len(self.errors),
        }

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
        names = ignore_dirs if ignore_dirs is not None else DEFAULT_IGNORE_DIRS
        self._ignore_lower = {name.lower() for name in names}
        self._max_tree_entries = max(0, int(max_tree_entries))
        self._max_tree_depth = max(0, int(max_tree_depth))
        self._clock = clock or time.monotonic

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

        extensions: Dict[str, int] = result.extension_counts
        ext_bytes: Dict[str, int] = result.extension_bytes
        categories: Dict[str, int] = result.category_counts
        state: Dict[str, Any] = {"stop": None, "entries": 0, "elapsed": 0.0}

        def on_walk_error(error: OSError) -> None:
            result.errors.append(
                f"cannot list {self._safe_display(error.filename)}: "
                f"{error.strerror or error}")

        for dirpath, dirnames, filenames in os.walk(
                root, topdown=True, onerror=on_walk_error,
                followlinks=False):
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
            dirnames[:] = kept_dirs

            for name in sorted(filenames):
                if state["stop"]:
                    break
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

                result.files_scanned += 1
                size = int(stat.st_size)
                result.total_bytes += size
                extension = _extension_of(name)
                extensions[extension] = extensions.get(extension, 0) + 1
                ext_bytes[extension] = ext_bytes.get(extension, 0) + size
                category = _category_of(extension)
                categories[category] = categories.get(category, 0) + 1

                lowered = name.lower()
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

        state["elapsed"] = self._clock() - started
        result.elapsed_seconds = state["elapsed"]
        if result.budget_hit is None and self._budget_hit(result,
                                                          state["elapsed"]):
            result.truncated = True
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

    def _tree_visible(self, depth: int) -> bool:
        """Tree lists files of directories shallower than the tree depth."""
        return depth < self._max_tree_depth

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
        node = self._tree_node(tree, relative)
        if len(node["files"]) < self._max_tree_entries:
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


def _category_of(extension: str) -> str:
    for category, members in CATEGORY_EXTENSIONS.items():
        if extension in members:
            return category
    return _EXTENSION_LABEL_FALLBACK


__all__ = [
    "DEFAULT_IGNORE_DIRS",
    "ENTRY_FILE_NAMES",
    "MANIFEST_FILE_NAMES",
    "ProjectScanner",
    "SCANNER_VERSION",
    "ScanBudget",
    "ScanPathError",
    "ScanResult",
]
