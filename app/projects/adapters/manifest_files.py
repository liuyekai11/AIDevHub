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
* containment: the canonical file path must resolve inside the project root
  or inside a *module root* the adapter has explicitly entered (the
  directories returned by :meth:`ManifestReader.module_roots` — the bounded
  children of a container folder that an adapter probes below the root);
* tolerant decoding (UTF-8 with ``errors="replace"``) and tolerant
  parsers — a corrupt manifest produces ``None`` plus a message, never an
  exception that reaches the caller.

The reader caches decoded text so the same manifest is never read twice in
one detection run. An adapter handed a caller's reader over the same root
uses it as is (:func:`reader_for`), so what one analysis parsed is read
back by the next one (``identify`` then the verdict) instead of being
opened again; a reader over another root is only read through
(:meth:`ManifestReader.sharing`), so an analysis never writes entries
into a cache it does not own.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: Hard ceiling on a single manifest read. Larger files are skipped.
DEFAULT_MAX_BYTES = 1024 * 1024


class ManifestReader:
    """Reads a small set of allow-listed manifest files under one root."""

    def __init__(self, root: str | Path, *,
                 max_bytes: int = DEFAULT_MAX_BYTES,
                 shared: Optional["ManifestReader"] = None) -> None:
        self._root = Path(os.path.abspath(str(root)))
        self._max_bytes = int(max_bytes)
        self._cache: Dict[str, Tuple[Optional[str], Optional[str]]] = {}
        #: Extra directories this reader may read under, only when they are
        #: roots a module was *entered* from (see :meth:`module_roots`).
        self._extra_roots: List[Path] = []
        #: Another reader over the same root whose content cache this one
        #: reads through (see :meth:`sharing`).
        self._shared: Optional["ManifestReader"] = None
        if shared is not None:
            self.take_from(shared)

    def sharing(self, path: str | Path) -> "ManifestReader":
        """A new reader for ``path`` that reuses this reader's content cache.

        Two analyses of the same directory (``identify`` then
        ``detect_project_stack``, say) otherwise open every manifest twice.
        The path rules still apply: a path outside this reader's root gets a
        plain reader, so a share can never widen what a caller may read.
        Entries parsed through the new reader stay in *its* cache (see
        :func:`reader_for` for the same-root case, where the caller's
        reader is used directly instead).
        """
        try:
            Path(os.path.abspath(str(path))).resolve().relative_to(
                self._root.resolve())
        except (OSError, ValueError):
            return ManifestReader(path, max_bytes=self._max_bytes)
        # The caller's own root reader is the chained one to read through;
        # nesting new readers on every call would keep references alive in
        # a chain for as long as one analysis call runs.
        return ManifestReader(path, max_bytes=self._max_bytes,
                              shared=self._shared or self)

    def take_from(self, other: "ManifestReader") -> None:
        """Read through ``other``'s cache for entries this reader has missed.

        Only readers with the same root and the same size limit share, so a
        cached entry is exactly the one this reader would have produced.
        The reference is one-way: ``other`` never sees this reader's entries,
        so a caller sharing a short-lived reader upward keeps its own cache
        bounded.
        """
        if other is self or other._root != self._root or \
                other._max_bytes != self._max_bytes:
            return
        # Only the newest generation holds the store: re-sharing a reader
        # that already shares would otherwise need a second hop to find it.
        self._shared = other._shared or other

    @property
    def root(self) -> Path:
        return self._root

    def module_roots(self, modules: Sequence[Path]) -> None:
        """Allow reads under ``modules`` — roots a module was entered from.

        An adapter probes below its root only through
        ``candidate_directories`` (bounded children of the given folder).
        Such a *module root* may lie outside the registered folder (a
        container folder whose project is the child ``D:/mon/DFHMI03``
        under the registered ``D:/mon``); the read rules still apply
        inside it — its name is looked up by exact name, files are read
        through ``find`` with the same size limit, symlinks stay rejected,
        and its top level is not enumerated. Only the listed roots are
        added; a root outside this reader's own folder becomes readable
        nowhere else. (A module *inside* the root already obeys the
        caller's containment, so it is only recorded for :meth:`relative`.)
        """
        root = self._root.resolve()
        for candidate in modules:
            try:
                resolved = Path(candidate).resolve(strict=True)
            except (OSError, RuntimeError, ValueError):
                continue
            if resolved == root or resolved in self._extra_roots:
                continue
            # ``relative`` prefers the deepest entered root that holds
            # the path, so spell evidence relative to this one.
            self._extra_roots.append(resolved)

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
            self._require_allowed(candidate.resolve(strict=True))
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
            self._require_allowed(candidate.resolve(strict=True))
        except (OSError, RuntimeError, ValueError):
            return None
        return candidate

    def _require_allowed(self, resolved: Path) -> None:
        """``resolved`` must lie inside the root or an entered module root."""
        if _inside(resolved, self._root):
            return
        for module in self._extra_roots:
            if _inside(resolved, module):
                return
        raise ValueError(f"{resolved} is outside the readable roots")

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

    def text(self, path: Optional[Path]) -> Optional[str]:
        """Text the reader has parsed, without a second open.

        A path read through this reader (or the reader it shares with) is
        answered from the memory cache; anything else is a normal, fully
        checked :meth:`read_text`.
        """
        if path is not None:
            candidate = self._cache.get(_cache_key(path))
            if candidate is None and self._shared is not None:
                candidate = self._shared._cache.get(_cache_key(path))
            if candidate is not None:
                return candidate[0]
        text = self.read_text(path)
        self.remember(path, text)
        return text

    def remember(self, path: Optional[Path], text: Optional[str]) -> None:
        """Cache text read outside :meth:`read_text` (never for ``None``).

        Adapters that hand a manifest's text straight to a parser (rather
        than letting a later :meth:`text` call open it again) store the
        parsed text here; :meth:`text` answers from it. ``None`` is not
        stored: an unreadable file is retried, as it always was.
        """
        if path is not None and text is not None:
            self._cache.setdefault(_cache_key(path), (text, None))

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
        """POSIX path relative to the root, for evidence strings.

        A file under an entered module root is spelled relative to that
        root, so evidence of the project ``D:/mon/DFHMI03`` says
        ``ProjectSettings/ProjectVersion.txt`` and never depends on the
        container folder the user happened to register.
        """
        for base in self._extra_roots + [self._root]:
            try:
                return path.relative_to(base).as_posix()
            except ValueError:
                continue
        return path.name

    def _load(self, path: Path) -> Tuple[Optional[str], Optional[str]]:
        key = _cache_key(path)
        if key in self._cache:
            return self._cache[key]
        shared = self._shared
        if shared is not None:
            cached = shared._cache.get(key)
            if cached is not None:
                return cached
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


def reader_for(path: str | Path,
               shared: Optional[ManifestReader] = None,
               max_bytes: int = DEFAULT_MAX_BYTES) -> ManifestReader:
    """The reader an adapter should analyse ``path`` with.

    A caller's reader whose root *is* ``path`` is used directly: the
    entries it already holds (parsed by ``identify``, say) are answered
    from memory and what this analysis parses lands in the same cache, so
    the next analysis of the directory opens nothing again. Any other
    reader — another root, or another size limit — is only read through,
    never written into. With no caller reader, a plain one is built.
    """
    if shared is None:
        return ManifestReader(path, max_bytes=max_bytes)
    try:
        same_root = Path(os.path.abspath(str(path))).resolve() == \
            shared.root.resolve()
    except (OSError, RuntimeError, ValueError):  # pragma: no cover
        same_root = False
    if same_root and shared._max_bytes == int(max_bytes):
        return shared
    # Another root or another limit: read through, never write into. The new
    # reader keeps this adapter's limit (``sharing`` would copy the
    # caller's), and it only shares when the limits agree, so a cache entry
    # it reads back is exactly the one it would have produced itself.
    return ManifestReader(path, max_bytes=max_bytes, shared=shared)


def _cache_key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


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
    "reader_for",
    "split_requirement",
]
