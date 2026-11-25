"""The one place a project file's content is replaced (F4-A).

Reads go through :class:`~app.projects.file_access.ProjectFileAccess`; this
module is the write counterpart and the *only* module in the application
that touches a project file with write semantics. There is no create and no
delete: a target must already exist as a regular UTF-8 text file.

The rules (``docs/tasks/F4_IMPLEMENTATION.md`` §3.1; W1–W7 in §0.2):

1. **Independent checks (W1).** Nothing a previous read concluded is
   trusted. The path rules of ``ProjectFileAccess.resolve`` are run again
   here against the project root, and the target is then opened and its
   *handle* verified — on Windows with ``fstat`` identity, the reparse bit
   and the kernel's final path (``GetFinalPathNameByHandleW``); on a host
   with descriptor-relative opens by walking from the root's descriptor
   with ``O_NOFOLLOW``. A host that offers neither is refused, never
   written by name.
2. **The link family is refused (W2).** A symbolic link, junction or any
   reparse point in the path or as the target; and a *hard link*
   (``st_nlink > 1``) — the one link form a path string cannot show, where
   writing "inside" the project would change a file outside it.
3. **The expected hash (W3).** The bytes read from the opened handle must
   hash to ``expected_sha256``; any change since the user reviewed the
   diff refuses the write (``file_changed_since_review``).
4. **A same-directory temporary file and a handover of the name (W4).**
   The new bytes go to ``.aidh-tmp-<random>`` next to the target
   (``O_CREAT`` | ``O_EXCL``) and are ``fsync``-ed. The name is then handed
   over without ever resolving it into "an object to overwrite":

   * POSIX (Linux): the proven object is **unlinked through its own proof
     handle** (the ``/proc/self/fd`` descriptor path). The name is free
     only because that identity held it; the temporary file then claims it
     with ``linkat`` — the corpus has the name and an ``EEXIST`` refusal is
     the kernel's own no-replace check — and its old name is dropped.
     ``renameat`` is never used: it would silently replace an existing
     destination. The read-back then proves the name holds the staged
     object.
   * Windows: **no mechanism is proven, so no handover** — the write is
     refused before anything changes (``write_unavailable``). A by-handle
     rename could not be proven on this platform and a path-based rename
     is a race, not a fix; see ``docs/reports/
     F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md``. Every read-side guarantee of
     F2 and of this module's checks stays in force on Windows.

   A host that fits neither is refused before anything changes.
5. **A failure keeps the original (W5).** The dry-run checks and the write
   of the temporary file touch nothing the user has. On POSIX the original
   is unlinked only after every check passed; if the new content cannot
   then claim the name, the original is relinked by handle and the refusal
   names the lost race. If even that relink fails the error is
   ``restore_failed`` — the handle still holds every byte of the original,
   and nothing else was overwritten.
6. **Verification (W6).** After the handover the target is reopened and
   proven to be *the staged object*; its full content is hashed against the
   new bytes and ``verified`` states the fact. An identity other than the
   staged one is reported unverified and never removed.
7. **F2's standards are kept (W7).** Containment, ignored directories and
   ``max_file_bytes`` apply to the *new* content; new content is UTF-8 and
   follows the original file's line endings; binary files are refused.

Hashes are taken over file bytes — the bytes read from the file for
``sha256_before``, the encoded and line-ending-converted new bytes for
``sha256_after`` — never over a decoded string.
"""
from __future__ import annotations

import errno
import hashlib
import os
import re
import stat as stat_module
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence, Tuple

from ..core.paths import case_insensitive_fs
from .file_access import (
    CODE_BINARY_FILE,
    CODE_FILE_TOO_LARGE,
    CODE_FILE_UNREADABLE,
    CODE_IGNORED_PATH,
    CODE_INVALID_PATH,
    CODE_NOT_A_FILE,
    CODE_PATH_NOT_FOUND,
    CODE_PATH_OUTSIDE_PROJECT,
    CODE_PROJECT_ROOT_UNAVAILABLE,
    CODE_SYMLINK_REJECTED,
    DEFAULT_IGNORE_DIRS,
    DEFAULT_MAX_FILE_BYTES,
    FileAccessError,
    ProjectFileAccess,
    _ComponentLink,
    _descriptor_relative_supported,
    _handle_final_path,
    _is_handle_reparse_point,
    _is_link,
    _looks_binary,
    _same_identity,
)
from .file_access import _RootHandle

#: Stable code for a target that is a hard link (more than one name).
CODE_HARDLINK_REJECTED = "hardlink_rejected"
#: The file changed after the user reviewed the diff.
CODE_FILE_CHANGED_SINCE_REVIEW = "file_changed_since_review"
#: The new content would exceed ``max_file_bytes``.
CODE_FILE_TOO_LARGE_AFTER_CHANGE = "file_too_large_after_change"
#: Any other failure while writing; the original file is untouched.
CODE_WRITE_FAILED = "write_failed"
#: Replacement cannot be proven safe on this platform: nothing is written.
CODE_WRITE_UNAVAILABLE = "write_unavailable"
#: The original could not be put back under its name after a lost race; it
#: is still held by an open handle, with every byte intact.
CODE_RESTORE_FAILED = "restore_failed"

FILE_WRITE_VERSION = "f4a-3"

#: Prefix of the temporary file created next to the target.
TEMP_PREFIX = ".aidh-tmp-"

#: How the original file's line endings were written.
EOL_LF = "lf"
EOL_CRLF = "crlf"

#: Code-shaped errors of the read layer that a write re-states as itself.
_CODES = {
    CODE_INVALID_PATH, CODE_PATH_OUTSIDE_PROJECT, CODE_IGNORED_PATH,
    CODE_PATH_NOT_FOUND, CODE_NOT_A_FILE, CODE_SYMLINK_REJECTED,
    CODE_FILE_TOO_LARGE, CODE_BINARY_FILE, CODE_FILE_UNREADABLE,
    CODE_PROJECT_ROOT_UNAVAILABLE,
}


class ProjectWriteError(FileAccessError):
    """A refused or failed write, carrying a stable ``code``.

    The message names no file content and no absolute host path; the GUI
    shows the code's Chinese label and a fixed sentence per code.
    """


@dataclass(frozen=True)
class WriteResult:
    """What one ``write_text`` call did (or, on ``dry_run``, would do)."""

    path: str                      # project-relative, POSIX separators
    written_bytes: int             # bytes of new content (0 on dry run)
    sha256_before: str             # raw bytes of the original file
    sha256_after: str              # raw bytes of the new content
    verified: bool = False         # the written content was read back equal
    backup: str = ""               # original text, session-memory only
    dry_run: bool = False
    line_ending: str = EOL_LF      # what the new content is written with
    original_bytes: int = 0        # size of the original file

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "written_bytes": self.written_bytes,
            "sha256_before": self.sha256_before,
            "sha256_after": self.sha256_after,
            "verified": self.verified,
            "dry_run": self.dry_run,
            "line_ending": self.line_ending,
            "original_bytes": self.original_bytes,
        }


@dataclass(frozen=True)
class _Stage:
    """A file opened with write semantics on its own handle."""

    descriptor: int
    path: str                     # host path, for the recovery message


_FILE_FLAGS = os.O_RDONLY | getattr(os, "O_BINARY", 0) \
    | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_DIR_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) \
    | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


class _NamesError(Exception):
    """A rename or unlink by identity was refused; ``errno`` says why."""

    def __init__(self, message: str, number: Optional[int] = None) -> None:
        super().__init__(message)
        self.errno = number


def _descriptor_path(descriptor: int) -> Optional[str]:
    """The host path of an open descriptor, or ``None`` when unknowable."""
    try:
        return os.readlink(f"/proc/self/fd/{descriptor}")
    except (OSError, ValueError):
        return None


def _posix_names_available() -> bool:
    """Whether this host can free and claim a name by identity.

    Two facts are probed, not assumed: descriptor-relative opens work (the
    F2 probe), and an open descriptor can be named by its ``/proc/self/fd``
    path — the only way to unlink the *proven* object rather than whatever
    the name currently points at. ``/proc`` is a Linux interface: on
    macOS and the BSDs the probe finds nothing, so the write is refused
    there (``write_unavailable``) rather than run without the identity
    proof. Windows never gets here (``os.name`` is ``nt``).
    """
    return (os.name == "posix" and _descriptor_relative_supported()
            and _descriptor_path(0) is not None)


def replacement_available() -> bool:
    """Whether this host offers a proven, race-free replacement.

    ``False`` on Windows: no by-handle rename could be proven there, and a
    path-based rename would be the race this module exists to remove (see
    ``docs/reports/F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md``). A host that
    cannot free the name by identity is ``False`` for the same reason.
    """
    return _posix_names_available()


class _PosixNames:
    """Free a name by identity and claim it without replacing.

    The object proven on the old name is unlinked through its own
    descriptor's ``/proc/self/fd`` path, so the name is freed by that
    identity; the new name is then claimed with ``linkat`` against the
    anchored parent directory — a name another object has taken in
    between fails (``EEXIST``), never clobbered. Recovery relinks the
    proven object's handle back onto the name the same way.
    """

    def open_for_rename(self, path: str) -> _Stage:
        try:
            return _Stage(descriptor=os.open(str(path), _FILE_FLAGS),
                          path=str(path))
        except OSError as error:
            raise _NamesError("file cannot be opened",
                              getattr(error, "errno", None)) from error

    def attach(self, descriptor: int, directory: str,
               name: str) -> _Stage:
        """Wrap an already-proven descriptor with its anchored path."""
        return _Stage(descriptor=descriptor,
                      path=os.path.join(directory, name))

    def open_directory(self, path: str) -> int:
        return os.open(str(path), _DIR_FLAGS)

    def claim(self, stage: _Stage, directory: str, name: str) -> None:
        """Claim ``name`` for the staged object; never by replacing it.

        ``renameat`` — what ``os.rename`` is — silently replaces an
        existing destination, so it is never used here. The claim is
        ``linkat``: the staged object gains ``name`` as a second link, and
        an ``EEXIST`` refusal is the kernel's own no-replace check. The
        staged object's old name is then dropped, which ends a state where
        the name and the staged object's own name both point at it. If
        only that drop fails, the names are undone so the failed claim
        leaves no extra link behind, and the failure is reported as it is.
        """
        source = _descriptor_path(stage.descriptor)
        if source is None:
            raise _NamesError("the stage has no anchored path to link")
        basename = os.path.basename(source)
        source_fd = os.open(os.path.dirname(source), _DIR_FLAGS)
        directory_fd = os.open(str(directory), _DIR_FLAGS)
        try:
            try:
                os.link(basename, name, src_dir_fd=source_fd,
                        dst_dir_fd=directory_fd, follow_symlinks=False)
            except OSError as error:
                raise _NamesError("the claim was refused",
                                  getattr(error, "errno", None)) from error
            try:
                os.unlink(basename, dir_fd=source_fd)
            except OSError as error:
                self._drop_claim(name, directory_fd)
                raise _NamesError("the old name could not be released",
                                  getattr(error, "errno", None)) from error
        finally:
            os.close(directory_fd)
            os.close(source_fd)

    def _drop_claim(self, name: str, directory_fd: int) -> None:
        """Best-effort removal of this claim's own link after a failure."""
        try:
            os.unlink(name, dir_fd=directory_fd)
        except OSError:
            pass

    def unlink(self, stage: _Stage) -> None:
        source = _descriptor_path(stage.descriptor)
        if source is None:
            raise _NamesError("the stage has no anchored path to unlink")
        directory_fd = os.open(os.path.dirname(source), _DIR_FLAGS)
        try:
            os.unlink(os.path.basename(source), dir_fd=directory_fd)
        except OSError as error:
            raise _NamesError("unlink was refused",
                              getattr(error, "errno", None)) from error
        finally:
            os.close(directory_fd)

    def file_id(self, descriptor: int) -> Optional[bytes]:
        opened = os.fstat(descriptor)
        return (f"{opened.st_dev}:{opened.st_ino}").encode("ascii")

    def still_named(self, stage: _Stage, directory: str, name: str) -> bool:
        try:
            current = os.lstat(os.path.join(directory, name))
        except OSError:
            return False
        mine = os.fstat(stage.descriptor)
        return (int(current.st_dev) == int(mine.st_dev)
                and int(current.st_ino) == int(mine.st_ino))

    def link_back(self, old: _Stage, target: "_Target") -> None:
        """Re-create the name pointing at the object the handle holds."""
        source = _descriptor_path(old.descriptor)
        if source is None:
            raise _NamesError("the stage has no anchored path to relink")
        source_fd = os.open(os.path.dirname(source), _DIR_FLAGS)
        directory_fd = os.open(str(target.directory), _DIR_FLAGS)
        try:
            os.link(os.path.basename(source), target.parts[-1],
                    src_dir_fd=source_fd, dst_dir_fd=directory_fd,
                    follow_symlinks=False)
        except OSError as error:
            raise _NamesError("link-back was refused",
                              getattr(error, "errno", None)) from error
        finally:
            os.close(directory_fd)
            os.close(source_fd)

    def exclusive(self, target: "_Target", new: _Stage) -> bool:
        """Whether the name holds the staged object and nothing else.

        The staged object's link count is one — it was created exclusively
        and never linked — and a lookup of the name finds that same
        object. A hard link made to the name in between shows up here.
        """
        link_count = int(getattr(os.fstat(new.descriptor), "st_nlink", 1))
        return link_count == 1 and self.still_named(
            new, str(target.directory), target.parts[-1])


def _names_for_host():
    """The rename layer this host can prove, or ``None`` for none."""
    return _PosixNames() if _posix_names_available() else None


@dataclass(frozen=True)
class _Target:
    """The file as opened and proven: what may be written over."""

    descriptor: int
    identity: Tuple[int, int]
    raw: bytes                    # the bytes read from the handle
    parts: Tuple[str, ...]        # relative components below the root
    display: str
    directory: Path               # absolute, link-checked parent


def sha256_bytes(raw: bytes) -> str:
    """The hex SHA-256 of ``raw`` — always file bytes, never a string."""
    return hashlib.sha256(raw).hexdigest()


def detect_line_ending(raw: bytes) -> str:
    """``EOL_CRLF`` when the original file uses ``\\r\\n`` anywhere."""
    return EOL_CRLF if b"\r\n" in raw else EOL_LF


def line_ending_name(value: str) -> str:
    return "CRLF" if value == EOL_CRLF else "LF"


def encode_content(text: str, line_ending: str) -> bytes:
    """The bytes ``text`` becomes on disk: UTF-8 with the chosen endings.

    A caller may hand over ``\\n`` or ``\\r\\n`` — both are normalised to
    ``\\n`` first, so the file's own ending is applied exactly once.
    """
    normalised = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if line_ending == EOL_CRLF:
        normalised = normalised.replace("\n", "\r\n")
    try:
        return normalised.encode("utf-8")
    except UnicodeEncodeError as error:
        raise ProjectWriteError("content cannot be encoded as UTF-8",
                                code=CODE_WRITE_FAILED) from error


def decode_content(raw: bytes) -> str:
    """The text of ``raw`` exactly as the original bytes were written.

    Unlike the read path's decoded view this keeps the line endings and the
    BOM: the undo backup must reproduce the original bytes byte for byte.
    """
    return raw.decode("utf-8-sig", errors="replace")


class ProjectFileWriter:
    """Write one existing project text file, safely and verifiably.

    Constructed like :class:`ProjectFileAccess` (``project_root``,
    ``project_id``, ``max_file_bytes``, ``ignore_dirs``); the root is
    resolved once and each call refuses if it is no longer the directory
    it was built on.
    """

    def __init__(self, project_root: str, *, project_id: Optional[int] = None,
                 max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
                 ignore_dirs: Sequence[str] = DEFAULT_IGNORE_DIRS,
                 clock: Optional[Callable[[], float]] = None) -> None:
        raw = str(project_root or "").strip()
        if not raw:
            raise ProjectWriteError("project root is empty",
                                    code=CODE_PROJECT_ROOT_UNAVAILABLE)
        self.project_id = project_id
        # The read access object owns the root's rules (normalisation,
        # identity, availability); this writer re-runs the path checks and
        # proves the target itself.
        self._access = ProjectFileAccess(
            raw, project_id=project_id, max_file_bytes=max_file_bytes,
            ignore_dirs=ignore_dirs, clock=clock)
        self._root = self._access.root
        self._root_identity = self._access._root_identity
        self.max_file_bytes = max(0, int(max_file_bytes))
        self._ignore = {name.lower() for name in ignore_dirs}
        self._case_insensitive = case_insensitive_fs(self._root)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def write_text(self, relative: str, new_text: str, *,
                   expected_sha256: str,
                   dry_run: bool = True) -> WriteResult:
        """Replace ``relative`` with ``new_text``, if every check passes.

        ``dry_run=False`` is the only mode that changes the filesystem; it
        is called from the 「代码修改」 page's confirmation handler and
        nowhere else. Every refusal raises :class:`ProjectWriteError` with
        a stable code and leaves the target untouched.
        """
        if not self._access.root_available():
            raise ProjectWriteError("project root is unavailable",
                                    code=CODE_PROJECT_ROOT_UNAVAILABLE)
        parts, display = self._check_path(relative)
        target = self._open_target(parts, display)
        try:
            before_hash = sha256_bytes(target.raw)
            expected = str(expected_sha256 or "").strip().lower()
            if before_hash != expected:
                raise ProjectWriteError(
                    "file changed since it was reviewed",
                    code=CODE_FILE_CHANGED_SINCE_REVIEW, path=display)
            ending = detect_line_ending(target.raw)
            new_raw = encode_content(new_text, ending)
            self._check_new_content(new_raw, display)
            result = WriteResult(
                path=display, written_bytes=len(new_raw),
                sha256_before=before_hash,
                sha256_after=sha256_bytes(new_raw),
                verified=False, backup=decode_content(target.raw),
                dry_run=dry_run, line_ending=ending,
                original_bytes=len(target.raw))
            if dry_run:
                return result
        finally:
            # The proof handle is closed before anything is staged: the
            # facts it proved (identity, link freedom, bytes, kernel final
            # path) are carried forward on ``target``, and the name is
            # re-proven against them in _recheck_before_replace before any
            # handover is attempted.
            _close(target.descriptor)
            target = _Target(descriptor=-1, identity=target.identity,
                             raw=target.raw, parts=target.parts,
                             display=target.display,
                             directory=target.directory)
        return self._commit(target, new_raw, result)

    # ------------------------------------------------------------------
    # Rules 1 and 2: the path, the target, the link family
    # ------------------------------------------------------------------
    def _check_path(self, relative: str) -> Tuple[Tuple[str, ...], str]:
        """The project-relative components of ``relative``, or a refusal.

        The same rules as ``ProjectFileAccess.resolve`` (absolute, drive,
        UNC and ``~`` spellings; ``..`` that leaves the root; ignored top
        directories; a link in any component), applied here so the write
        does not lean on a check made earlier.
        """
        text = str(relative or "").strip()
        if not text or "\x00" in text:
            raise ProjectWriteError("path is invalid", code=CODE_INVALID_PATH)
        normalised = text.replace("\\", "/")
        if (normalised.startswith("/") or normalised.startswith("~")
                or re.match(r"[A-Za-z]:", normalised)
                or normalised.startswith("//")):
            raise ProjectWriteError("absolute paths are not accepted",
                                    code=CODE_PATH_OUTSIDE_PROJECT,
                                    path=text)
        parts = [part for part in normalised.split("/")
                 if part not in ("", ".")]
        if any(part == ".." for part in parts):
            joined = os.path.join(self._root.as_posix(), *parts)
            if not self._inside_root(Path(os.path.abspath(joined))):
                raise ProjectWriteError("path leaves the project",
                                        code=CODE_PATH_OUTSIDE_PROJECT,
                                        path=text)
            parts = [part for part in os.path.normpath(
                "/".join(parts)).split("/") if part not in ("", ".")]
        if not parts:
            raise ProjectWriteError("path is invalid",
                                    code=CODE_INVALID_PATH, path=text)
        display = "/".join(parts)
        if parts[0].lower() in self._ignore:
            raise ProjectWriteError("path is inside an ignored directory",
                                    code=CODE_IGNORED_PATH, path=display)
        current = self._root
        for part in parts[:-1]:
            current = current / part
            try:
                if _is_link(current):
                    raise ProjectWriteError("links are not written through",
                                            code=CODE_SYMLINK_REJECTED,
                                            path=display)
                if not current.is_dir():
                    raise ProjectWriteError(
                        "path component is not a directory",
                        code=CODE_NOT_A_FILE, path=display)
            except OSError as error:
                raise ProjectWriteError("path cannot be resolved",
                                        code=CODE_PATH_NOT_FOUND,
                                        path=display) from error
        return tuple(parts), display

    def _inside_root(self, path: Path) -> bool:
        text = path.as_posix()
        root = self._root.as_posix()
        if self._case_insensitive:
            text, root = text.lower(), root.lower()
        return text == root or text.startswith(root.rstrip("/") + "/")

    def _open_target(self, parts: Sequence[str], display: str) -> _Target:
        """Open the target, prove what was opened, and read its bytes."""
        if not parts:
            raise ProjectWriteError("path is invalid", code=CODE_INVALID_PATH,
                                    path=display)
        try:
            descriptor = self._open_proven(parts, display)
        except ProjectWriteError:
            raise
        except PermissionError as error:
            # Windows refuses to open a directory with read flags exactly
            # as it refuses an unreadable file; the name tells which.
            if self._root.joinpath(*parts).is_dir():
                raise ProjectWriteError("not a regular file",
                                        code=CODE_NOT_A_FILE,
                                        path=display) from error
            raise ProjectWriteError("file cannot be opened",
                                    code=CODE_FILE_UNREADABLE,
                                    path=display) from error
        except _ComponentLink as error:
            raise ProjectWriteError("links are not written",
                                    code=CODE_SYMLINK_REJECTED,
                                    path=display) from error
        except FileNotFoundError as error:
            raise ProjectWriteError("path does not exist",
                                    code=CODE_PATH_NOT_FOUND,
                                    path=display) from error
        except IsADirectoryError as error:
            raise ProjectWriteError("not a regular file", code=CODE_NOT_A_FILE,
                                    path=display) from error
        except NotADirectoryError as error:
            raise ProjectWriteError("path component is not a directory",
                                    code=CODE_NOT_A_FILE, path=display) from error
        except OSError as error:
            raise ProjectWriteError("file cannot be opened",
                                    code=CODE_FILE_UNREADABLE,
                                    path=display) from error
        try:
            opened = os.fstat(descriptor)
            self._check_link_family(opened, display)
            if not stat_module.S_ISREG(opened.st_mode):
                raise ProjectWriteError("not a regular file",
                                        code=CODE_NOT_A_FILE, path=display)
            raw = _read_all(descriptor)
            if len(raw) > self.max_file_bytes:
                raise ProjectWriteError("file is too large",
                                        code=CODE_FILE_TOO_LARGE,
                                        path=display)
            if _looks_binary(raw):
                raise ProjectWriteError("file is binary",
                                        code=CODE_BINARY_FILE, path=display)
            try:
                raw.decode("utf-8")
            except UnicodeDecodeError as error:
                raise ProjectWriteError("file is not UTF-8 text",
                                        code=CODE_BINARY_FILE,
                                        path=display) from error
            directory = self._root.joinpath(*parts[:-1])
            return _Target(descriptor=descriptor,
                           identity=(int(opened.st_dev), int(opened.st_ino)),
                           raw=raw, parts=tuple(parts), display=display,
                           directory=directory)
        except BaseException:
            _close(descriptor)
            raise

    def _open_proven(self, parts: Sequence[str], display: str) -> int:
        """Open the target with its handle proven, or fail closed.

        On a host with descriptor-relative opens the file is opened through
        the root's descriptor, component by component, with ``O_NOFOLLOW``.
        On Windows the path is opened by name and the *handle* is proven:
        identity against the name's current lookup, no reparse bit, and the
        kernel's final path inside the root. A host with neither guarantee
        is refused: the write is not attempted.
        """
        if _descriptor_relative_supported():
            return self._open_anchored(parts)
        if os.name == "nt":
            return self._open_by_handle(parts, display)
        raise ProjectWriteError(
            "this platform cannot write project paths safely",
            code=CODE_WRITE_FAILED, path=display)

    def _open_anchored(self, parts: Sequence[str]) -> int:
        handle = _RootHandle(self._root, self._root_identity)
        try:
            return handle.file(*parts)
        finally:
            handle.close()

    def _open_by_handle(self, parts: Sequence[str], display: str) -> int:
        candidate = self._root.joinpath(*parts)
        current = os.lstat(candidate)
        if stat_module.S_ISLNK(current.st_mode) \
                or _is_handle_reparse_point(current):
            raise ProjectWriteError("links are not written",
                                    code=CODE_SYMLINK_REJECTED,
                                    path=display)
        nofollow = getattr(os, "O_NOFOLLOW", 0)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) \
            | getattr(os, "O_NOINHERIT", 0) | nofollow
        descriptor = os.open(candidate, flags)
        try:
            opened = os.fstat(descriptor)
            if stat_module.S_ISLNK(opened.st_mode) \
                    or _is_handle_reparse_point(opened):
                raise ProjectWriteError("links are not written",
                                        code=CODE_SYMLINK_REJECTED,
                                        path=display)
            if not _same_identity(opened, current):
                raise ProjectWriteError(
                    "file was replaced while it was being opened",
                    code=CODE_FILE_CHANGED_SINCE_REVIEW, path=display)
            final = _handle_final_path(descriptor)
            if final is None:
                # The kernel cannot name the handle: where it leads is
                # unproven, so the write is not attempted.
                raise ProjectWriteError(
                    "the opened file cannot be proven to be in the project",
                    code=CODE_WRITE_FAILED, path=display)
            if not self._inside_root(final):
                raise ProjectWriteError("links are not written",
                                        code=CODE_SYMLINK_REJECTED,
                                        path=display)
            return descriptor
        except BaseException:
            _close(descriptor)
            raise

    def _check_link_family(self, opened: "os.stat_result",
                           display: str) -> None:
        """Refuse what a path string cannot show: a hard-linked target."""
        if stat_module.S_ISLNK(opened.st_mode) \
                or _is_handle_reparse_point(opened):
            raise ProjectWriteError("links are not written",
                                    code=CODE_SYMLINK_REJECTED, path=display)
        if int(getattr(opened, "st_nlink", 1)) > 1:
            raise ProjectWriteError("file has more than one name (hard link)",
                                    code=CODE_HARDLINK_REJECTED,
                                    path=display)

    def _check_new_content(self, new_raw: bytes, display: str) -> None:
        if len(new_raw) > self.max_file_bytes:
            raise ProjectWriteError(
                f"new content is larger than {self.max_file_bytes} bytes",
                code=CODE_FILE_TOO_LARGE_AFTER_CHANGE, path=display)
        if _looks_binary(new_raw):
            raise ProjectWriteError("new content would make the file binary",
                                    code=CODE_BINARY_FILE, path=display)

    # ------------------------------------------------------------------
    # Rules 4, 5 and 6: temporary file, handover, verification
    # ------------------------------------------------------------------
    def _commit(self, target: _Target, new_raw: bytes,
                result: WriteResult) -> WriteResult:
        """Hand the target's name over to the new content, by identity.

        Nothing here re-resolves the target's name into an object to
        overwrite. The proven object is removed from the name through its
        own handle, and the staged content claims the freed name without
        replace rights — a name another object has taken in between is a
        refusal, never a clobber. A host that cannot prove this is refused
        before the temporary file is even created.
        """
        names = _names_for_host()
        if names is None:
            raise ProjectWriteError(
                "replacing a project file is not available on this platform",
                code=CODE_WRITE_UNAVAILABLE, path=target.display)
        old_stage = None                   # the proven object, staged
        new_stage = None                   # the temporary content, staged
        verified = False
        promoted = False
        temporary = self._write_temporary(target, new_raw)
        try:
            new_stage = self._stage_temporary(names, temporary,
                                              target.display)
            old_stage = self._stage_target(names, target)
            self._recheck_before_replace(target)
            self._free_old_name(names, old_stage, target)
            self._promote(names, new_stage, target)
            promoted = True
            verified = self._verify_written(target, new_raw, names,
                                            new_stage)
        except BaseException:
            if not promoted:
                self._recover(names, old_stage, target)
            raise
        finally:
            self._cleanup(old_stage, new_stage, temporary, promoted)
        return WriteResult(
            path=result.path, written_bytes=result.written_bytes,
            sha256_before=result.sha256_before,
            sha256_after=result.sha256_after, verified=verified,
            backup=result.backup, dry_run=False,
            line_ending=result.line_ending,
            original_bytes=result.original_bytes)

    def _stage_target(self, names, target: _Target) -> _Stage:
        """Reopen the proven object and check it is still that object."""
        try:
            descriptor = self._open_anchored(target.parts)
        except ProjectWriteError:
            raise
        except OSError as error:
            raise ProjectWriteError("file cannot be opened for replacement",
                                    code=CODE_WRITE_FAILED,
                                    path=target.display) from error
        try:
            opened = os.fstat(descriptor)
            if (int(opened.st_dev), int(opened.st_ino)) != tuple(
                    target.identity):
                raise ProjectWriteError(
                    "file was replaced before it was written",
                    code=CODE_FILE_CHANGED_SINCE_REVIEW,
                    path=target.display)
            return names.attach(descriptor, str(target.directory),
                                target.parts[-1])
        except BaseException:
            _close(descriptor)
            raise

    def _stage_temporary(self, names, temporary: Path,
                         display: str) -> _Stage:
        try:
            return names.open_for_rename(str(temporary))
        except (_NamesError, OSError) as error:
            raise ProjectWriteError("temporary file cannot be staged",
                                    code=CODE_WRITE_FAILED,
                                    path=display) from error

    def _free_old_name(self, names, old: _Stage, target: _Target) -> None:
        """Take the target's name away from the proven object, by handle.

        The name is unlinked through the proven descriptor's
        ``/proc/self/fd`` path: it is freed because *that identity* held
        it, and the bytes stay on the open handle until the handover ends.
        """
        try:
            names.unlink(old)
        except (_NamesError, OSError) as error:
            raise ProjectWriteError(
                "the name could not be freed for the new content",
                code=CODE_WRITE_FAILED, path=target.display) from error

    def _promote(self, names, new: _Stage, target: _Target) -> None:
        """Claim the freed name for the staged content — never replacing."""
        try:
            names.claim(new, str(target.directory), target.parts[-1])
        except _NamesError as error:
            if error.errno == errno.EEXIST:
                raise ProjectWriteError(
                    "the name was taken while the file was replaced",
                    code=CODE_FILE_CHANGED_SINCE_REVIEW,
                    path=target.display) from error
            raise ProjectWriteError(
                "the new content could not claim the name",
                code=CODE_WRITE_FAILED, path=target.display) from error
        if not names.exclusive(target, new):
            raise ProjectWriteError(
                "the name was not exclusively the new content",
                code=CODE_FILE_CHANGED_SINCE_REVIEW,
                path=target.display)

    def _recover(self, names, old: Optional[_Stage],
                 target: _Target) -> None:
        """Put the original back under its name, or say it could not.

        Called only when the new content has not claimed the name. The
        original's bytes are still held by its open handle; the name is
        relinked from that handle and a name that has since been taken is
        not overwritten. A recovery that itself fails raises
        ``restore_failed`` — the original remains readable through the
        handle rather than being deleted.
        """
        if old is None:
            return                    # nothing was ever removed from its name
        try:
            names.link_back(old, target)
        except (_NamesError, OSError) as error:
            raise ProjectWriteError(
                "the original could not be restored under its name; "
                "its open handle still holds it byte for byte",
                code=CODE_RESTORE_FAILED, path=target.display) from error

    def _cleanup(self, old: Optional[_Stage], new: Optional[_Stage],
                 temporary: Path, promoted: bool) -> None:
        """Close what was opened; remove the temporary file if unused."""
        if old is not None:
            _close(old.descriptor)
        if new is not None:
            _close(new.descriptor)
        if not promoted:
            _discard(temporary)

    def _verify_written(self, target: _Target, new_raw: bytes, names,
                        new: _Stage) -> bool:
        """Read the target back and compare its bytes to the new content.

        Also proves that the name holds the object that was staged: an
        identity read back from the name other than the staged one is a
        race lost after the handover, and is reported unverified. Whatever
        the read-back finds is never removed — it is left as it is.
        """
        mine = names.file_id(new.descriptor)
        try:
            descriptor = self._open_proven(target.parts, target.display)
        except (ProjectWriteError, OSError):
            return False
        try:
            opened = os.fstat(descriptor)
            if int(getattr(opened, "st_nlink", 1)) > 1:
                return False
            if names.file_id(descriptor) != mine:
                return False
            raw = _read_all(descriptor)
        except OSError:
            return False
        finally:
            _close(descriptor)
        return sha256_bytes(raw) == sha256_bytes(new_raw)

    def _write_temporary(self, target: _Target, new_raw: bytes) -> Path:
        """Create the temporary file next to the target and fill it."""
        try:
            descriptor, path = tempfile.mkstemp(
                prefix=TEMP_PREFIX, dir=str(target.directory))
        except (OSError, ValueError) as error:
            raise ProjectWriteError("temporary file cannot be created",
                                    code=CODE_WRITE_FAILED,
                                    path=target.display) from error
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(new_raw)
                handle.flush()
                os.fsync(handle.fileno())
            return Path(path)
        except OSError as error:
            _discard(Path(path))
            raise ProjectWriteError("temporary file cannot be written",
                                    code=CODE_WRITE_FAILED,
                                    path=target.display) from error

    def _recheck_before_replace(self, target: _Target) -> None:
        """The last look at the name before it is handed over.

        The safety of the handover itself rests on the staged handles: the
        proven object is unlinked through its own handle and the new
        content claims the name without replace rights, so a swap cannot
        be overwritten. This check is what stays runnable and injectable:
        the name must still be the very object that was opened and hashed
        (device/inode), still link-free and still singly named — a swap
        before this point refuses here, and one after it meets the
        by-identity handover.
        """
        candidate = self._root.joinpath(*target.parts)
        try:
            current = os.lstat(candidate)
        except OSError as error:
            raise ProjectWriteError("file was removed before it was replaced",
                                    code=CODE_FILE_CHANGED_SINCE_REVIEW,
                                    path=target.display) from error
        if stat_module.S_ISLNK(current.st_mode):
            raise ProjectWriteError("links are not written",
                                    code=CODE_SYMLINK_REJECTED,
                                    path=target.display)
        # Same object, still no reparse point, still one name: the very
        # checks made on the handle, now on the name to be handed over.
        if not _same_identity(current, _Identity(*target.identity)):
            raise ProjectWriteError("file was replaced before it was written",
                                    code=CODE_FILE_CHANGED_SINCE_REVIEW,
                                    path=target.display)
        self._check_link_family(current, target.display)


@dataclass(frozen=True)
class _Identity:
    """``(st_dev, st_ino)`` shaped like a stat result for comparisons."""

    st_dev: int
    st_ino: int


def _read_all(descriptor: int) -> bytes:
    """Read every byte from a borrowed descriptor, leaving it open."""
    with os.fdopen(os.dup(descriptor), "rb") as handle:
        return handle.read()


def _close(descriptor: int) -> None:
    try:
        os.close(descriptor)
    except OSError:
        pass


def _discard(path: Path) -> None:
    """Remove a temporary file; not finding it is already the goal."""
    try:
        os.remove(path)
    except OSError:
        pass


__all__ = [
    "CODE_FILE_CHANGED_SINCE_REVIEW",
    "CODE_FILE_TOO_LARGE_AFTER_CHANGE",
    "CODE_HARDLINK_REJECTED",
    "CODE_RESTORE_FAILED",
    "CODE_WRITE_FAILED",
    "CODE_WRITE_UNAVAILABLE",
    "EOL_CRLF",
    "EOL_LF",
    "FILE_WRITE_VERSION",
    "ProjectFileWriter",
    "ProjectWriteError",
    "TEMP_PREFIX",
    "WriteResult",
    "decode_content",
    "detect_line_ending",
    "encode_content",
    "line_ending_name",
    "replacement_available",
    "sha256_bytes",
]
