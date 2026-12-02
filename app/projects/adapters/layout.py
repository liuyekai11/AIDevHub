"""Bounded discovery of the directories an adapter may inspect.

Adapters never walk the source tree. They look at the project root and, for
monorepos, at a few well-known places one or two levels below it:

* the root itself;
* ``packages/`` and ``apps/`` (one level, for JavaScript monorepos);
* ``packages/*/`` and ``apps/*/`` (two levels);
* one level below each probed subdirectory (``services/api/``);
* immediate subdirectories of the root, up to :data:`MAX_SUBDIR_PROBES`
  that are not in :data:`PROBE_SKIP_DIRS` (covers ``backend/``,
  ``frontend/``, ``client/``, ``server/``, ...).

Limits are fixed and small and counted per category: at most
:data:`MAX_SUBDIR_PROBES` root subdirectories, :data:`MAX_CHILD_PROBES`
children of ``packages/``/``apps/`` and :data:`MAX_NESTED_PROBES`
second-level children below an ordinary subdirectory. Every candidate is an
ordinary directory reached by ``scandir``; symlinks and files are skipped.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator, List, Sequence

#: Immediate subdirectories inspected when looking for nested projects.
MAX_SUBDIR_PROBES = 12
#: Second-level children inspected below an ordinary subdirectory
#: (``services/api/``, ``backend/web/`` ...).
MAX_NESTED_PROBES = 10
#: Children inspected below ``packages/`` and ``apps/``.
MAX_CHILD_PROBES = 20
#: Workspace container directories whose children are package roots.
WORKSPACE_DIRS = ("packages", "apps")
#: Subdirectory names never probed (build output, caches, dependencies).
PROBE_SKIP_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
    "dist", "build", "target", "out", "bin", "obj", "library", "temp",
    "logs", "coverage", ".next", ".nuxt", ".output", ".venv-win", ".idea",
    ".vscode",
})


def _is_plain_dir(path: Path) -> bool:
    try:
        return not path.is_symlink() and path.is_dir()
    except OSError:
        return False


def _plain_children(directory: Path, limit: int) -> List[Path]:
    try:
        entries = []
        for entry in os.scandir(directory):
            try:
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if entry.name.startswith("."):
                continue
            entries.append(directory / entry.name)
    except OSError:
        return []
    entries.sort(key=lambda item: item.name)
    return entries[:limit]


def candidate_directories(path: str | Path) -> Iterator[Path]:
    """Yield the root and bounded, stable-ordered candidates below it.

    Yields each directory at most once. The root always comes first; later
    directories are in lexicographic order so results do not depend on the
    filesystem's enumeration order.
    """
    try:
        root = Path(os.path.abspath(str(path)))
    except (TypeError, ValueError):
        return
    if not _is_plain_dir(root):
        return
    seen = {os.path.normcase(str(root.resolve()))}
    yield root

    subdirs = [item for item in _plain_children(root, MAX_SUBDIR_PROBES + 40)
               if item.name.lower() not in PROBE_SKIP_DIRS]
    subdirs.sort(key=lambda item: (item.name.lower() not in WORKSPACE_DIRS,
                                   item.name.lower()))

    # Each category has its own cap, so a directory full of unrelated
    # subdirectories cannot push the workspace packages out of the budget.
    candidates: List[Path] = list(subdirs[:MAX_SUBDIR_PROBES])
    workspace_children: List[Path] = []
    nested_children: List[Path] = []
    for subdir in subdirs[:MAX_SUBDIR_PROBES]:
        if subdir.name.lower() in WORKSPACE_DIRS:
            workspace_children.extend(
                _plain_children(subdir, MAX_CHILD_PROBES))
        else:
            nested_children.extend(
                child for child in _plain_children(subdir, MAX_NESTED_PROBES)
                if child.name.lower() not in PROBE_SKIP_DIRS)
    candidates.extend(workspace_children[:MAX_CHILD_PROBES])
    candidates.extend(nested_children[:MAX_NESTED_PROBES])
    for candidate in candidates:
        key = os.path.normcase(str(candidate.resolve()))
        if key in seen or not _is_plain_dir(candidate):
            continue
        seen.add(key)
        yield candidate


def module_roots(root: Path, directories: Sequence[Path]) -> List[Path]:
    """Modules a discovery run entered below ``root`` (empty when at root).

    ``candidate_directories(root)`` probes the root and the bounded
    directories below it. These are the roots a project found in the run
    *is* a project of; an adapter hands them to
    :meth:`~app.projects.adapters.manifest_files.ManifestReader.module_roots`
    so its evidence paths are spelled relative to the module, not to the
    container folder it was registered under. Fully contained in the bounds
    of ``candidate_directories``: the same run, no extra scan.
    """
    try:
        base = root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return []
    entered: List[Path] = []
    for directory in directories:
        try:
            resolved = directory.resolve(strict=True)
            resolved.relative_to(base)
        except (OSError, RuntimeError, ValueError):
            continue
        if resolved != base and resolved not in entered:
            entered.append(resolved)
    # Deepest first: ``ManifestReader.relative`` takes the first root that
    # holds the path, so a nested module is not spelled through its parent.
    entered.sort(key=lambda item: len(item.parts), reverse=True)
    return entered


__all__ = ["MAX_CHILD_PROBES", "MAX_NESTED_PROBES", "MAX_SUBDIR_PROBES",
           "PROBE_SKIP_DIRS",
           "WORKSPACE_DIRS", "candidate_directories", "module_roots"]
