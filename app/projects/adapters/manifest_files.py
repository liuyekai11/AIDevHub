"""Bounded, read-only access to the manifest files adapters are allowed to read.

Every adapter reads files only through :class:`ManifestReader`. The reader
is the single place that enforces:

* an allow-list of bare file names — adapters locate files by name in the
  project root (or in package/module directories below it), never by walking
  arbitrary files or suffix patterns;
* a size limit per file (``max_bytes``) — larger or irregular files are
  skipped, never read;
* no symlinks: a link could point outside the project, so a symlinked
  manifest is treated as absent;
* containment: the canonical file path must resolve inside the project root;
* tolerant decoding (UTF-8 with ``errors="replace"``) and tolerant
  parsers — a corrupt manifest produces ``None`` plus a message, never an
  exception that reaches the caller.

The reader caches decoded text so the same manifest is never read twice in
one detection run.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

#: Hard ceiling on a single manifest read. Larger files are skipped.
DEFAULT_MAX_BYTES = 1024 * 1024

class ManifestReader:
    """Reads a small set of allow-listed manifest files under one root."""

    def __init__(self, root: str | Path, *,
                 max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self._root = Path(os.path.abspath(str(root)))
        self._max_bytes = int(max_bytes)
        self._cache: Dict[str, Tuple[Optional[str], Optional[str]]] = {}

    @property
    def root(self) -> Path:
        return self._root

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def directory(self, base: Path, *parts: str) -> Optional[Path]:
        """``base/parts...`` when it is a plain directory inside the root.

        Symlinks are rejected (a linked ``Assets`` folder would pull a
        different tree into the analysis), as is any path that resolves
        outside the project root.
        """
        if base is None:
            return None
        candidate = base
        for part in parts:
            candidate = candidate / part
        try:
            if candidate.is_symlink() or not candidate.is_dir():
                return None
            candidate.resolve(strict=True).relative_to(self._root)
        except (OSError, RuntimeError, ValueError):
            return None
        return candidate

    def find(self, directory: Path, name: str) -> Optional[Path]:
        """Return ``directory/name`` when it is a readable regular file.

        ``directory`` must already be known to lie inside the root. The
        check is by exact name (case follows the filesystem), never by
        globbing, so an adapter can only reach the file names it asked for.
        ``directory=None`` (an optional parent that does not exist) means
        "absent".
        """
        if directory is None:
            return None
        candidate = directory / name
        try:
            if candidate.is_symlink() or not candidate.is_file():
                return None
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(self._root)
        except (OSError, RuntimeError, ValueError):
            return None
        return candidate

    def list_dir(self, directory: Path) -> List[Path]:
        """Regular-file children of ``directory`` (symlinks excluded)."""
        try:
            if directory.is_symlink():
                return []
            entries = []
            for entry in os.scandir(directory):
                try:
                    if entry.is_symlink() or not entry.is_file():
                        continue
                except OSError:
                    continue
                entries.append(directory / entry.name)
        except OSError:
            return []
        return sorted(entries, key=lambda item: item.name)

    # ------------------------------------------------------------------
    # Text
    # ------------------------------------------------------------------
    def read_text(self, path: Optional[Path]) -> Optional[str]:
        """Return the file's text, or ``None`` when absent/unreadable."""
        if path is None:
            return None
        return self._load(path)[0]

    def read_json(self, path: Optional[Path]) -> Optional[Any]:
        """Parsed JSON, or ``None`` when absent, too large or malformed."""
        text = self.read_text(path)
        if text is None:
            return None
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return None

    def relative(self, path: Path) -> str:
        """POSIX path relative to the root, for evidence strings."""
        try:
            return path.relative_to(self._root).as_posix()
        except ValueError:
            return path.name

    def _load(self, path: Path) -> Tuple[Optional[str], Optional[str]]:
        key = os.path.normcase(os.path.abspath(str(path)))
        if key in self._cache:
            return self._cache[key]
        result: Tuple[Optional[str], Optional[str]] = (None, None)
        try:
            stat = os.stat(str(path))
            if stat.st_size > self._max_bytes:
                result = (None, f"manifest exceeds {self._max_bytes} bytes")
            else:
                with open(path, "rb") as handle:
                    raw = handle.read(self._max_bytes + 1)
                if len(raw) > self._max_bytes:
                    result = (None, f"manifest exceeds {self._max_bytes} bytes")
                else:
                    result = (raw.decode("utf-8-sig", errors="replace"), None)
        except OSError as error:
            result = (None, f"manifest unreadable: {error.__class__.__name__}")
        self._cache[key] = result
        return result


def load_toml(text: Optional[str]) -> Optional[Dict[str, Any]]:
    """Parse TOML text, returning ``None`` on absence or syntax error."""
    if text is None:
        return None
    try:
        import tomllib
    except ImportError:  # pragma: no cover - Python < 3.11
        return None
    try:
        data = tomllib.loads(text)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def load_ini(text: Optional[str]) -> Optional[Dict[str, Dict[str, str]]]:
    """Parse an INI-style file (``setup.cfg``, ``Pipfile``) tolerantly."""
    if text is None:
        return None
    import configparser

    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_string(text)
    except (configparser.Error, ValueError):
        return None
    return {section: dict(parser.items(section)) for section in parser.sections()}


def load_requirements(text: Optional[str]) -> List[str]:
    """Normalised requirement names from a ``requirements`` file."""
    if text is None:
        return []
    names: List[str] = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = split_requirement(line)
        if name and name not in names:
            names.append(name)
    return names


def split_requirement(spec: str) -> Optional[str]:
    """``"django >= 4, < 5"`` → ``"django"`` (lower-cased, extras dropped)."""
    text = str(spec or "").strip()
    if not text:
        return None
    for index, char in enumerate(text):
        if char in " \t<>=!~;[@(":
            text = text[:index]
            break
    name = text.strip().lower().replace("_", "-")
    return name or None


__all__ = [
    "DEFAULT_MAX_BYTES",
    "ManifestReader",
    "load_ini",
    "load_requirements",
    "load_toml",
    "split_requirement",
]
