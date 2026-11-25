"""A names layer that behaves like production's, on any host — tests only.

Production (``app/projects/file_write.py``) frees a proven object's name by
unlinking through the handle's ``/proc/self/fd`` path and claims the freed
name with a link that has no replace rights (``EEXIST`` when taken), then
drops the staged object's old name. That needs a POSIX kernel with
descriptor-relative opens and ``/proc/self/fd`` (Linux). On Windows the
write refuses before it starts (``write_unavailable``), because no
by-handle rename could be proven there.

This module supplies the same *protocol* over plain host paths so the
write flow's mechanics — the temporary file, the name handover, the race
injections, the restore — are exercised on every host instead of being
skipped. It is never imported by the application.

The three moves:

* **free** — the proven object's name is taken away (on Windows a rename
  to a private ``.aside`` name, since an open file cannot be unlinked; on
  POSIX a plain unlink), held by the same identity;
* **claim** — the freed name is claimed by the staged object with the
  same kind of no-replace primitive production uses (a link that refuses
  with ``EEXIST``), so a name taken in between fails and is never
  clobbered;
* **relink** — during recovery the original is put back from its handle,
  also without replacing.

On Windows every handle here is opened with ``FILE_SHARE_DELETE``: a name
cannot be moved while an ordinary shared-read handle is open, and
``os.open`` always opens with that share mode.
"""
from __future__ import annotations

import errno
import os


#: ``CreateFileW`` arguments used by :func:`shareable` on Windows.
_GENERIC_READ = 0x80000000
_SHARE_ALL = 0x7                      # READ | WRITE | DELETE
_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000


def shareable(file_write_module, path):
    """A read-only handle that may be renamed or unlinked while open."""
    file_write = file_write_module
    if os.name != "nt":
        return os.open(str(path), file_write._FILE_FLAGS)
    import ctypes
    import msvcrt
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                       wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(str(path), _GENERIC_READ, _SHARE_ALL, None,
                    _OPEN_EXISTING, _FILE_FLAG_OPEN_REPARSE_POINT, None)
    if not handle or int(handle) == wintypes.HANDLE(-1).value:
        raise OSError(ctypes.get_last_error(), "open refused", str(path))
    descriptor = msvcrt.open_osfhandle(int(handle), os.O_RDONLY)
    msvcrt.setmode(descriptor, os.O_BINARY)
    return descriptor


def _move_to_absent_name(source, destination):
    """Rename ``source`` to ``destination``; refuse if it already exists.

    ``os.rename`` on Windows refuses an existing destination; the check is
    made here first so the refusal is explicit and never depends on
    Python's version. (``MOVEFILE_FAIL_IF_NOT_EXIST`` was measured *not*
    to refuse in this Windows 11 build — it replaced — so it is not
    relied on.) A lost name becomes :class:`FileExistsError` with
    ``EEXIST``, like ``linkat``.
    """
    if os.path.lexists(str(destination)):
        raise FileExistsError(errno.EEXIST, "the claim was refused",
                              str(destination))
    try:
        os.rename(str(source), str(destination))
    except FileExistsError:
        raise
    except OSError as error:
        raise FileExistsError(errno.EEXIST, "the claim was refused",
                              str(destination)) from error


class BoundNames:
    """``ProjectFileWriter``'s names layer, over plain host paths.

    Construct it with the ``app.projects.file_write`` module (for its
    ``_Stage`` / ``_NamesError`` types), then bind it as the writer's
    ``_names_for_host``. Names are checked against ``st_dev``/``st_ino``
    wherever production checks a file id.
    """

    def __init__(self, file_write_module) -> None:
        self.file_write = file_write_module
        self.oracle = {}              # descriptor -> where its name now is
        self.handles = []
        self.unlinked = []
        self.claimed = []

    def close(self) -> None:
        for descriptor in self.handles:
            try:
                os.close(descriptor)
            except OSError:
                pass
        self.handles.clear()

    # ------------------------------------------------------------------
    def _track(self, descriptor, path):
        self.handles.append(descriptor)
        self.oracle[descriptor] = str(path)
        return self.file_write._Stage(descriptor=descriptor, path=str(path))

    # ------------------------------------------------------------------
    # The names layer's operations
    # ------------------------------------------------------------------
    def open_for_rename(self, path):
        try:
            descriptor = shareable(self.file_write, path)
        except OSError as error:
            raise self.file_write._NamesError(
                "file cannot be opened", error.errno) from error
        return self._track(descriptor, path)

    def attach(self, descriptor, directory, name):
        # The writer's proof descriptor cannot be moved on Windows; the
        # stand-in holds its own movable handle on the same name. The
        # writer closes its descriptor, not this one.
        path = os.path.join(str(directory), name)
        return self._track(shareable(self.file_write, path), path)

    def open_directory(self, path):
        return os.open(str(path), os.O_RDONLY)

    def claim(self, stage, directory, name):
        """Claim ``name`` for the staged object, never by replacing it.

        Mirrors production's ``linkat`` claim: an existing ``name`` is an
        ``EEXIST`` refusal (never a clobber), and the staged object's old
        name is dropped afterwards. On Windows a link cannot be made onto
        an open file's staged name, so the same two steps take a different
        form: the staged name is *moved* into the target name only if that
        name is absent (checked first, then ``os.rename``, which Windows
        refuses for an existing destination), and the object's old name —
        the temporary file's name — is then the one that is gone. A target
        name that is taken is refused with ``EEXIST`` and the taken name
        is never replaced.
        """
        destination = os.path.join(str(directory), name)
        source = self.oracle[stage.descriptor]
        if os.name == "nt":
            try:
                _move_to_absent_name(source, destination)
            except FileExistsError as error:
                raise self.file_write._NamesError(
                    "the claim was refused", error.errno) from error
        else:
            try:
                os.link(source, destination, follow_symlinks=False)
            except FileExistsError as error:
                raise self.file_write._NamesError(
                    "the claim was refused", error.errno) from error
            os.unlink(source)
        self.oracle[stage.descriptor] = destination
        self.claimed.append(destination)

    def unlink(self, stage):
        """Free the name: take it away from the proven object."""
        source = self.oracle[stage.descriptor]
        if os.name == "nt":
            # An open file cannot be unlinked on Windows; moving its name
            # aside frees the name just the same, by the same identity. A
            # previous loss may have left an aside name behind, so it is
            # removed first — this is the stand-in's own scratch, never
            # the target's name.
            aside = os.path.join(os.path.dirname(source),
                                 os.path.basename(source) + ".aside")
            if os.path.exists(aside):
                os.unlink(aside)
            os.rename(source, aside)
            self.oracle[stage.descriptor] = aside
        else:
            os.unlink(source)
        self.unlinked.append(source)

    def link_back(self, old, target):
        os.rename(self.oracle[old.descriptor],
                  os.path.join(str(target.directory), target.parts[-1]))

    def file_id(self, descriptor):
        stats = os.fstat(descriptor)
        return f"{int(stats.st_dev)}:{int(stats.st_ino)}".encode("ascii")

    # ------------------------------------------------------------------
    def race_take(self, path, newcomer):
        """What an ordinary racer does: put its own object on ``path``.

        The name is removed and its object renamed into place — the plain
        ``rename(2)``/``MoveFileExW`` the production claim deliberately
        does not use. The stand-in's own claim must then lose the name.
        """
        try:
            os.unlink(str(path))
        except FileNotFoundError:
            pass
        os.rename(str(newcomer), str(path))

    def still_named(self, stage, directory, name):
        try:
            current = os.lstat(os.path.join(str(directory), name))
        except OSError:
            return False
        mine = os.fstat(stage.descriptor)
        return (int(current.st_dev), int(current.st_ino)) == \
            (int(mine.st_dev), int(mine.st_ino))

    def exclusive(self, target, new):
        return int(getattr(os.fstat(new.descriptor), "st_nlink", 1)) == 1 \
            and self.still_named(new, str(target.directory),
                                 target.parts[-1])


def bind(file_write_module, monkeypatch):
    """Bind a :class:`BoundNames` as the writer's layer, for one test.

    Only the names layer is replaced. The proof of the target, the
    read-back and every rule stay the code under test; the one further
    substitution is ``_open_anchored``, which production reaches only on a
    host with descriptor-relative opens — here it opens by host path with
    a movable handle so this host can run the flow too.
    """
    bound = BoundNames(file_write_module)
    monkeypatch.setattr(file_write_module, "_names_for_host", lambda: bound)

    def _open_by_path(writer, parts):
        return shareable(file_write_module,
                         writer._root.joinpath(*parts))

    monkeypatch.setattr(file_write_module.ProjectFileWriter,
                        "_open_anchored", _open_by_path)
    return bound
