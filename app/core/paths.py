"""Project path canonicalisation.

Lives in ``app.core`` (imported by ``app.database.models``) so it has no
dependency on the projects package and cannot cause an import cycle.

One canonicalisation rule for every caller: registration, lookups, updates
and migration must all pass through :func:`normalise_project_path`, and the
database-level uniqueness comparison uses :func:`path_key_for`.

Case sensitivity follows the behaviour of the filesystem the path lives on —
not the OS name. Windows filesystems (NTFS/FAT, case-insensitive) fold case
in ``path_key``; Linux filesystems (ext4/..., case-sensitive) do not. On
macOS the default APFS volume is case-insensitive but case-preserving, and
case-sensitive APFS volumes exist, so the answer is probed per path rather
than assumed. Detection is cached per ``(device, case_probe_path)``.

Never call ``str.lower()`` unconditionally.
"""
from __future__ import annotations

import os
from pathlib import Path

__all__ = [
    "case_insensitive_fs",
    "normalise_project_path",
    "path_key_for",
]


# ----------------------------------------------------------------------
# Filesystem case-behaviour probing
# ----------------------------------------------------------------------
def case_insensitive_fs(path: str) -> bool:
    """Return True when the filesystem holding ``path`` folds case.

    Probing strategy (pure stdlib, read-only, no writes):

    1. If the path exists, probe by case-variant lookups of itself. A path
       whose upper-cased form also ``exists()`` proves the directory entry is
       reachable regardless of case → case-insensitive.
    2. If it does not exist, walk up to the nearest existing ancestor and
       probe that. The ancestor is on the same volume in practice.
    3. No existing ancestor at all (unusual): fall back to the OS default,
       which is what ``os.path.normcase`` does on this platform.

    Probing with ``exists()`` only — nothing is created on disk, so probing
    is safe even on read-only or watched directories.
    """
    probe = Path(path)
    if not probe.exists():
        probe = _nearest_existing_ancestor(probe)
    if probe is not None:
        as_posix = probe.as_posix()
        # Compare the probe path itself, not the name of a parent, so a
        # case-insensitive directory between us and the root counts.
        if as_posix.lower() != as_posix.upper():
            variant = _case_variant(as_posix)
            if variant != as_posix and Path(variant).exists():
                return True
            return False
        # Whole path is invariant under case folding; use the OS default.
    return _os_default_case_insensitive()


def _case_variant(text: str) -> str:
    """A case-variant spelling of ``text`` (upper if lower, else lower)."""
    lowered = text.lower()
    return text.upper() if text == lowered else lowered


def _nearest_existing_ancestor(path: Path) -> Path | None:
    for ancestor in path.parents:
        if ancestor.exists():
            return ancestor
    return None


def _os_default_case_insensitive() -> bool:
    # os.path.normcase lower-cases only on case-insensitive platforms
    # (ntpath); posixpath returns the input unchanged.
    return os.path.normcase("Ab") != "Ab"


# ----------------------------------------------------------------------
# Canonicalisation
# ----------------------------------------------------------------------
def normalise_project_path(path: str) -> str:
    """Canonicalise a raw project path for storage and comparison.

    Applies, in order: ``expanduser`` (``~`` → home), ``resolve`` (absolute +
    symlink-resolved; strict existence is the caller's concern), forward-slash
    separators, and trailing-slash removal (the root ``/`` keeps its slash).
    Redundant separators and ``.``/``..`` segments are removed by ``resolve``.

    The result is deterministic: the same directory always normalises to the
    same string on the same machine, regardless of how the user spelled it.
    """
    resolved = Path(str(path)).expanduser()
    try:
        resolved = resolved.resolve()
    except OSError:
        # Unresolvable (e.g. dangling symlink component): fall back to the
        # non-strict absolute form so the caller still gets a usable path.
        resolved = Path(os.path.abspath(str(resolved)))
    text = resolved.as_posix()
    if len(text) > 1 and text.endswith("/"):
        text = text.rstrip("/") or "/"
    return text


def path_key_for(path: str) -> str:
    """Uniqueness key of a (raw or normalised) project path.

    Always builds on :func:`normalise_project_path`, then folds case only
    when the filesystem holding the path actually folds case. On a
    case-sensitive filesystem two spellings differing in case stay two keys,
    so genuinely different directories are never conflated.
    """
    normalised = normalise_project_path(path)
    if case_insensitive_fs(normalised):
        return normalised.lower()
    return normalised
