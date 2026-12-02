"""Task F4-A / A1: the write primitive (``app/projects/file_write.py``).

Each section pins one of the confirmed safety requirements W1-W7
(``docs/tasks/F4_IMPLEMENTATION.md`` §0.2 / §3.1):

* W1 — path and target checks are made again at write time;
* W2 — the link family (symbolic link, junction, hard link, a swap before
  the replace) is refused;
* W3 — ``expected_sha256`` binds the write to what the user reviewed;
* W4 — a same-directory temporary file and a handover that never replaces
  a name another object holds;
* W5 — a failure leaves the original file untouched;
* W6 — the written result is read back and compared;
* W7 — F2's standards: budget against the new content, line endings kept,
  binary refused, no create, no delete, ``dry_run`` changes nothing.

The host decides what can be run: where ``replacement_available()`` is
true (descriptor-relative opens plus ``/proc/self/fd``) the real handover
paths run; everywhere else the same write must fail closed with
``write_unavailable`` and leave the bytes alone. The handover mechanics
are exercised on every host through a small in-process names layer bound
over a temporary directory (``tests/_write_standin.py``), which runs the
same protocol as the POSIX implementation, so a non-POSIX runner still
covers the race injections rather than skipping them.

Hashes are over file bytes throughout: ``sha256_before`` is the hash of the
bytes on disk, ``sha256_after`` of the encoded (and line-ending-converted)
new content.
"""
from __future__ import annotations

import errno
import hashlib
import os
from pathlib import Path

import pytest

from app.projects import file_write as fw
from app.projects.file_write import (
    CODE_FILE_CHANGED_SINCE_REVIEW,
    CODE_FILE_TOO_LARGE_AFTER_CHANGE,
    CODE_HARDLINK_REJECTED,
    CODE_WRITE_FAILED,
    CODE_WRITE_UNAVAILABLE,
    TEMP_PREFIX,
    ProjectFileWriter,
    ProjectWriteError,
    decode_content,
    encode_content,
    line_ending_name,
    replacement_available,
    sha256_bytes,
)
from app.projects.file_access import (
    CODE_BINARY_FILE,
    CODE_FILE_TOO_LARGE,
    CODE_IGNORED_PATH,
    CODE_INVALID_PATH,
    CODE_NOT_A_FILE,
    CODE_PATH_NOT_FOUND,
    CODE_PATH_OUTSIDE_PROJECT,
    CODE_SYMLINK_REJECTED,
)
from app.projects.scanner import SCANNER_EXTRA_IGNORE_DIRS
from tests import _write_standin


# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------
def _write(root, relative, text, newline=""):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as handle:
        handle.write(text)
    return path


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _snapshot(root):
    """Every name below ``root`` with its size and mtime."""
    found = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(base, name)
            try:
                stats = os.lstat(path)
            except OSError:
                continue
            found[os.path.relpath(path, root)] = (stats.st_size,
                                                  stats.st_mtime_ns)
    return found


@pytest.fixture()
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return root


@pytest.fixture()
def writer(project):
    return ProjectFileWriter(str(project))


def _refused(code, writer, relative, text="x", expected=None, **kwargs):
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text(relative, text, expected_sha256=expected or "",
                          **kwargs)
    assert caught.value.code == code
    return caught.value


requires_replacement = pytest.mark.skipif(
    not replacement_available(),
    reason="this host has no proven in-place replacement (write_unavailable)")


# ----------------------------------------------------------------------
# The handover mechanics, runnable on every host
# ----------------------------------------------------------------------
@pytest.fixture()
def replacing(writer, project, monkeypatch):
    """A writer whose handover runs on this host (the mechanics only).

    The replacement must be *available* or the writer refuses before it
    writes; the bound layer supplies the same protocol on a host without
    one, so these cases verify the semantics of a completed write on every
    platform. The platform's own refusal is pinned separately in W4.
    """
    bound = _write_standin.bind(fw, monkeypatch)
    try:
        yield writer, bound
    finally:
        bound.close()


# ----------------------------------------------------------------------
# The helpers: bytes in, bytes out
# ----------------------------------------------------------------------
def test_sha256_is_over_bytes_not_a_string():
    raw = "ü\n".encode("utf-8")
    assert sha256_bytes(raw) == hashlib.sha256(raw).hexdigest()
    # The decoded string has no single byte spelling to hash; only bytes.
    assert sha256_bytes(raw) != hashlib.sha256("ü\n".encode("utf-16")).hexdigest()


def test_encode_applies_the_line_ending_exactly_once():
    assert encode_content("a\nb", fw.EOL_LF) == b"a\nb"
    assert encode_content("a\r\nb", fw.EOL_LF) == b"a\nb"
    assert encode_content("a\nb", fw.EOL_CRLF) == b"a\r\nb"
    assert encode_content("a\r\nb\r\n", fw.EOL_CRLF) == b"a\r\nb\r\n"
    assert line_ending_name(fw.EOL_CRLF) == "CRLF"
    assert line_ending_name(fw.EOL_LF) == "LF"


def test_decode_keeps_the_original_line_endings_for_the_backup():
    assert decode_content(b"a\r\nb\r\n") == "a\r\nb\r\n"
    assert decode_content(b"a\nb\n") == "a\nb\n"


# ----------------------------------------------------------------------
# The happy path, and the dry run
# ----------------------------------------------------------------------
def test_write_replaces_the_file_and_verifies(replacing, project):
    writer, _bound = replacing
    path = _write(project, "pkg/core.py", "def load(x):\n    return x\n")
    before = _hash(path)
    result = writer.write_text("pkg/core.py",
                               "def load(x):\n    return x or None\n",
                               expected_sha256=before, dry_run=False)
    assert result.verified is True
    assert result.path == "pkg/core.py"
    assert result.dry_run is False
    assert result.sha256_before == before
    assert result.sha256_after == _hash(path)
    assert result.written_bytes == len("def load(x):\n    return x or None\n"
                                       .encode("utf-8"))
    assert path.read_text(encoding="utf-8") == \
        "def load(x):\n    return x or None\n"
    assert result.backup == "def load(x):\n    return x\n"


def test_dry_run_changes_nothing_on_disk(writer, project):
    _write(project, "a.txt", "one\n")
    path = project / "a.txt"
    before = _snapshot(project)
    bytes_before = path.read_bytes()
    result = writer.write_text("a.txt", "two\n",
                               expected_sha256=_hash(path))
    assert result.dry_run is True
    assert result.verified is False
    assert result.written_bytes == len(b"two\n")
    assert result.sha256_after == sha256_bytes(b"two\n")
    assert _snapshot(project) == before
    assert path.read_bytes() == bytes_before


def test_no_temporary_file_remains_after_a_write(replacing, project):
    writer, _bound = replacing
    _write(project, "a.txt", "one\n")
    writer.write_text("a.txt", "two\n",
                      expected_sha256=_hash(project / "a.txt"),
                      dry_run=False)
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


# ----------------------------------------------------------------------
# W1: the path, independently re-checked
# ----------------------------------------------------------------------
@pytest.mark.parametrize("relative", [
    "", "   ", "\x00bad", "/etc/passwd", "C:/Windows/win.ini", "c:x.txt",
    "//server/share/x.txt", "~/x.txt",
])
def test_w1_absolute_and_invalid_spellings_are_refused(writer, project,
                                                       relative):
    _write(project, "a.txt", "one\n")
    code = CODE_INVALID_PATH if relative.strip() in ("", "\x00bad") \
        else CODE_PATH_OUTSIDE_PROJECT
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text(relative, "x", expected_sha256="")
    assert caught.value.code == code


def test_w1_escaping_parent_is_refused(writer, project):
    _write(project, "a.txt", "one\n")
    _refused(CODE_PATH_OUTSIDE_PROJECT, writer, "../outside.txt")
    _refused(CODE_PATH_OUTSIDE_PROJECT, writer, "a/../../outside.txt")


def test_w1_a_parent_that_stays_inside_is_accepted(replacing, project):
    writer, _bound = replacing
    _write(project, "pkg/a.txt", "one\n")
    path = project / "pkg" / "a.txt"
    result = writer.write_text("pkg/../pkg/a.txt", "two\n",
                               expected_sha256=_hash(path), dry_run=False)
    assert result.verified is True


def test_w1_ignored_directories_are_refused(writer, project):
    for name in (".git", "node_modules", "__pycache__"):
        _write(project, f"{name}/x.txt", "one\n")
        _refused(CODE_IGNORED_PATH, writer, f"{name}/x.txt")


@pytest.mark.parametrize("name", list(SCANNER_EXTRA_IGNORE_DIRS))
def test_w1_scanner_only_directories_are_writable(replacing, project, name):
    # The scanner skips build output; the writer (and the reader it uses)
    # must not. The rule refusal happens before the handover, so the
    # handover runs on the stand-in and the write is proved on every host.
    writer, _bound = replacing
    _write(project, f"{name}/x.txt", "one" + chr(10))
    path = project / name / "x.txt"

    result = writer.write_text(f"{name}/x.txt", "two" + chr(10),
                               expected_sha256=_hash(path), dry_run=False)

    assert result.verified is True
    assert path.read_text(encoding="utf-8") == "two" + chr(10)


def test_w1_extra_names_added_by_the_caller_are_still_refused(writer,
                                                              project):
    from app.projects.file_write import ProjectFileWriter

    _write(project, "custom/x.txt", "one" + chr(10))
    narrowed = ProjectFileWriter(str(project), ignore_dirs=(".git",
                                                          "custom"))

    _refused(CODE_IGNORED_PATH, narrowed, "custom/x.txt")


def test_w1_missing_target_is_refused_and_not_created(writer, project):
    _refused(CODE_PATH_NOT_FOUND, writer, "not-there.txt", expected="")
    assert not (project / "not-there.txt").exists()


def test_w1_a_missing_parent_directory_is_refused_and_not_created(
        writer, project):
    _refused(CODE_NOT_A_FILE, writer, "no/dir/at/all.txt", expected="")
    assert not (project / "no").exists()


def test_w1_a_directory_target_is_refused(writer, project):
    (project / "pkg").mkdir()
    _refused(CODE_NOT_A_FILE, writer, "pkg")
    # A missing file in an existing directory is missing, not a directory.
    _refused(CODE_PATH_NOT_FOUND, writer, "pkg/missing.txt", expected="")


def test_w1_a_file_below_a_file_is_refused(writer, project):
    _write(project, "a.txt", "one\n")
    _refused(CODE_NOT_A_FILE, writer, "a.txt/b.txt")


# ----------------------------------------------------------------------
# W2: the link family
# ----------------------------------------------------------------------
def test_w2_a_symlinked_target_is_refused(writer, project, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    try:
        (project / "link.txt").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    _refused(CODE_SYMLINK_REJECTED, writer, "link.txt",
             expected=_hash(outside))
    assert outside.read_text(encoding="utf-8") == "outside\n"


def test_w2_a_symlinked_directory_is_refused(writer, project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_text("one\n", encoding="utf-8")
    try:
        (project / "linked").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    _refused(CODE_SYMLINK_REJECTED, writer, "linked/a.txt",
             expected=_hash(outside / "a.txt"))
    assert (outside / "a.txt").read_text(encoding="utf-8") == "one\n"


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_w2_a_junction_is_refused(writer, project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_text("one\n", encoding="utf-8")
    junction = project / "junction"
    import subprocess
    created = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(outside)],
        capture_output=True)
    if created.returncode != 0 or not junction.exists():
        pytest.skip("junctions cannot be created on this machine")
    _refused(CODE_SYMLINK_REJECTED, writer, "junction/a.txt",
             expected=_hash(outside / "a.txt"))
    assert (outside / "a.txt").read_text(encoding="utf-8") == "one\n"


def test_w2_a_hard_link_is_refused_and_the_other_name_untouched(
        writer, project, tmp_path):
    inside = _write(project, "inside.txt", "inside\n")
    outside = tmp_path / "outside.txt"
    try:
        os.link(inside, outside)
    except (OSError, NotImplementedError):
        pytest.skip("hard links cannot be created on this filesystem")
    assert os.stat(inside).st_nlink == 2
    _refused(CODE_HARDLINK_REJECTED, writer, "inside.txt",
             expected=_hash(inside), dry_run=False)
    assert inside.read_text(encoding="utf-8") == "inside\n"
    assert outside.read_text(encoding="utf-8") == "inside\n"


def test_w2_a_target_swapped_after_the_read_is_refused(replacing, project):
    """The name is pointed at another object between proof and replace."""
    writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)
    other = _write(project, "other.txt", "one\n")
    assert _hash(other) == before

    class _Swapping(ProjectFileWriter):
        def _write_temporary(self, target, new_raw):
            # A swap of the name after the proof; the stand-in's handle is
            # movable, so the swap itself is possible.
            temporary = super()._write_temporary(target, new_raw)
            os.replace(_write(project, "replacement.txt", "other\n"), path)
            return temporary

    swapping = _Swapping(str(project))
    with pytest.raises(ProjectWriteError) as caught:
        swapping.write_text("a.txt", "two\n", expected_sha256=before,
                            dry_run=False)
    assert caught.value.code == CODE_FILE_CHANGED_SINCE_REVIEW
    assert path.read_text(encoding="utf-8") == "other\n"


def test_w2_the_logical_name_is_checked_even_when_the_handle_moves(
        replacing, project):
    """A swap done after the handle proof, before the recheck, is caught."""
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)
    moved = project / "moved.txt"

    class _Moving(ProjectFileWriter):
        def _write_temporary(self, target, new_raw):
            temporary = super()._write_temporary(target, new_raw)
            os.replace(path, moved)
            _write(project, "a.txt", "one\n")
            return temporary

    with pytest.raises(ProjectWriteError) as caught:
        _Moving(str(project)).write_text("a.txt", "two\n",
                                         expected_sha256=before,
                                         dry_run=False)
    assert caught.value.code == CODE_FILE_CHANGED_SINCE_REVIEW
    assert path.read_text(encoding="utf-8") == "one\n"
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


# ----------------------------------------------------------------------
# W3: the expected hash
# ----------------------------------------------------------------------
def test_w3_a_stale_hash_is_refused_and_bytes_and_mtime_kept(writer,
                                                             project):
    path = _write(project, "a.txt", "one\n")
    stale = _hash(path)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("two\n")
    bytes_now = path.read_bytes()
    mtime_now = path.stat().st_mtime_ns
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "three\n", expected_sha256=stale,
                          dry_run=False)
    assert caught.value.code == CODE_FILE_CHANGED_SINCE_REVIEW
    assert path.read_bytes() == bytes_now
    assert path.stat().st_mtime_ns == mtime_now


def test_w3_an_empty_expected_hash_never_matches(writer, project):
    _write(project, "a.txt", "one\n")
    _refused(CODE_FILE_CHANGED_SINCE_REVIEW, writer, "a.txt", expected="")


def test_w3_the_hash_is_case_folded(replacing, project):
    writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    result = writer.write_text("a.txt", "two\n",
                               expected_sha256=_hash(path).upper(),
                               dry_run=False)
    assert result.verified is True


# ----------------------------------------------------------------------
# W4: the temporary file, the handover, the platform's own answer
# ----------------------------------------------------------------------
def test_w4_the_temporary_file_sits_next_to_the_target(replacing, project):
    _writer, _bound = replacing
    _write(project, "pkg/a.txt", "one\n")
    seen = {}

    class _Observed(ProjectFileWriter):
        def _write_temporary(self, target, new_raw):
            temporary = super()._write_temporary(target, new_raw)
            seen["dir"] = temporary.parent
            seen["name"] = temporary.name
            return temporary

    path = project / "pkg" / "a.txt"
    _Observed(str(project)).write_text("pkg/a.txt", "two\n",
                                       expected_sha256=_hash(path),
                                       dry_run=False)
    assert seen["dir"] == (project / "pkg")
    assert seen["name"].startswith(TEMP_PREFIX)


def test_w4_the_source_never_replaces_a_name_it_has_not_proven():
    source = (Path(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__)))) / "app" / "projects" / "file_write.py").read_text(
            encoding="utf-8")
    assert "tempfile.mkstemp(" in source
    # mkstemp creates with O_CREAT | O_EXCL by the standard library.
    assert "shutil.move(" not in source
    # The one claim on the target's name is a link with no replace
    # rights: an existing name is the kernel's own EEXIST refusal. A
    # renameat claim would silently replace and is never used.
    assert "os.link(" in source
    assert "os.rename(" not in source
    assert "os.replace(" not in source
    # ``renameat`` appears only where the text says it is not used.
    assert source.count("renameat") == 2
    assert "renameat`` is never used" in source
    # No by-handle rename machinery on Windows: it could not be proven,
    # and it was removed rather than left half-finished.
    assert "FileRenameInfo" not in source
    assert "ctypes" not in source
    # Refusal is decided before anything is created on disk.
    assert source.index("names = _names_for_host()") < source.index(
        "temporary = self._write_temporary(")


def test_w4_the_handover_never_overwrites_a_name_taken_in_between(
        replacing, project, monkeypatch):
    """Window W: another object claims the freed name before promote."""
    _writer, bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)
    victim = _write(project, "victim.txt", "victim\n")
    original_promote = ProjectFileWriter._promote

    def _take_then_promote(self, names, new, target):
        bound.race_take(path, victim)     # the racer's object gets the name
        return original_promote(self, names, new, target)

    monkeypatch.setattr(ProjectFileWriter, "_promote", _take_then_promote)
    with pytest.raises(ProjectWriteError) as caught:
        ProjectFileWriter(str(project)).write_text(
            "a.txt", "two\n", expected_sha256=before, dry_run=False)
    # The claim lost the name. The restore then finds the name taken too,
    # and refuses to overwrite it — that is reported as the restore
    # failure, and the raced-in object survives untouched.
    assert caught.value.code == fw.CODE_RESTORE_FAILED
    # The raced-in object was not overwritten; the original came back.
    assert path.read_text(encoding="utf-8") == "victim\n"
    assert not (project / "victim.txt").exists()
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


def test_w4_a_lost_race_restores_the_original_by_handle(
        replacing, project, monkeypatch):
    """The original is relinked from its handle, not from a path lookup."""
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)

    def _refuse(self, stage, directory, name):
        raise fw._NamesError("the name was taken", 17)   # EEXIST

    monkeypatch.setattr(_write_standin.BoundNames, "claim", _refuse)
    writer = ProjectFileWriter(str(project))
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=before,
                          dry_run=False)
    assert caught.value.code == CODE_FILE_CHANGED_SINCE_REVIEW
    assert path.read_text(encoding="utf-8") == "one\n"
    assert _hash(path) == before


def test_w4_a_failed_restore_is_reported_and_deletes_nothing(
        replacing, project, monkeypatch):
    """Recovery failing gives restore_failed; the bytes are never deleted."""
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)

    def _refuse_claim(self, stage, directory, name):
        raise fw._NamesError("the name was taken", 17)

    def _refuse_restore(self, old, target):
        # Stands in for a failed relink — e.g. a name another object took
        # between the free and the restore, which must not be clobbered.
        raise fw._NamesError("the name is taken", 17)

    monkeypatch.setattr(_write_standin.BoundNames, "claim", _refuse_claim)
    monkeypatch.setattr(_write_standin.BoundNames, "link_back", _refuse_restore)
    writer = ProjectFileWriter(str(project))
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=before,
                          dry_run=False)
    assert caught.value.code == fw.CODE_RESTORE_FAILED
    # Nothing was invented under the target's name, and the original was
    # not deleted as a "cleanup": it is only the name that is missing.
    assert not path.exists()
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []
    assert path.parent.joinpath("a.txt.aside").read_bytes() == b"one\n"


def test_w4_exclusive_refuses_a_name_linked_again_after_the_claim(
        replacing, project, monkeypatch):
    """A hard link made in between makes the name non-exclusive."""
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)
    original_claim = _write_standin.BoundNames.claim

    def _link_then_claim(self, stage, directory, name):
        original_claim(self, stage, directory, name)
        os.link(os.path.join(str(directory), name),
                os.path.join(str(directory), "second-name.txt"))

    monkeypatch.setattr(_write_standin.BoundNames, "claim", _link_then_claim)
    writer = ProjectFileWriter(str(project))
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=before,
                          dry_run=False)
    # The claim found a second name on the staged object and refuses to
    # call it exclusive; the new content is not overwritten by a restore.
    # Recovery is then refused too: the name now belongs to the staged
    # object, and the original must not replace it.
    assert caught.value.code == fw.CODE_RESTORE_FAILED
    assert path.read_bytes() == b"two\n"


def test_w4_a_host_without_a_proven_handover_writes_nothing(
        writer, project):
    """The platform's own answer: a stable code, bytes and temp untouched."""
    if replacement_available():
        pytest.skip("this host has a proven replacement")
    path = _write(project, "a.txt", "one\n")
    before, mtime = path.read_bytes(), path.stat().st_mtime_ns
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=_hash(path),
                          dry_run=False)
    assert caught.value.code == CODE_WRITE_UNAVAILABLE
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    # The refusal comes before any temporary file is created.
    assert sorted(os.listdir(project)) == ["a.txt"]


def test_w4_the_refusal_precedes_every_check_that_could_pass(
        writer, project):
    """A stale hash is still the stale-hash refusal, not write_unavailable.

    The host's capability is about the *replace*, so the earlier rules
    keep their own codes on every platform.
    """
    path = _write(project, "a.txt", "one\n")
    _refused(CODE_FILE_CHANGED_SINCE_REVIEW, writer, "a.txt",
             expected="0" * 64, dry_run=False)
    _refused(CODE_FILE_TOO_LARGE_AFTER_CHANGE,
             ProjectFileWriter(str(project), max_file_bytes=8), "a.txt",
             text="much too long\n", expected=_hash(path), dry_run=False)
    assert path.read_text(encoding="utf-8") == "one\n"


@pytest.mark.skipif(
    replacement_available(),
    reason="this host replaces names for real; the stand-in is unused")
def test_w4_the_handover_protocol_runs_end_to_end(replacing, project):
    """The same protocol, on a host that cannot run production's probe."""
    writer, bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = _hash(path)
    result = writer.write_text("a.txt", "two\n", expected_sha256=before,
                               dry_run=False)
    assert result.verified is True
    assert path.read_text(encoding="utf-8") == "two\n"
    # Freed by identity, claimed by the staged object, never replaced.
    assert bound.unlinked == [str(path)]
    assert bound.claimed[-1] == str(path)
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


# ----------------------------------------------------------------------
# The claim primitive: no-replace semantics, on whichever host runs
# ----------------------------------------------------------------------
def test_the_claim_refuses_a_name_that_is_already_taken(replacing, project):
    """``claim`` never replaces a name another object holds."""
    _writer, bound = replacing
    original = _write(project, "a.txt", "one\n")
    occupant = _write(project, "occupant.txt", "occupant\n")
    bound.race_take(original, occupant)            # the name is now taken
    staged_path = _write(project, "staged.txt", "two\n")
    staged = bound.open_for_rename(str(staged_path))
    with pytest.raises(fw._NamesError) as caught:
        bound.claim(staged, str(project), "a.txt")
    assert caught.value.errno == errno.EEXIST
    # The name still holds the occupant; the occupant and the staged
    # content both keep their bytes.
    assert (project / "a.txt").read_bytes() == b"occupant\n"
    assert staged_path.read_bytes() == b"two\n"


# ----------------------------------------------------------------------
# W5: a failure keeps the original
# ----------------------------------------------------------------------
def test_w5_a_failing_temporary_write_keeps_the_original(
        replacing, project, monkeypatch):
    writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before, mtime = path.read_bytes(), path.stat().st_mtime_ns

    def _explode(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(fw.os, "fsync", _explode)
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=_hash(path),
                          dry_run=False)
    assert caught.value.code == CODE_WRITE_FAILED
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


def test_w5_a_failing_recheck_keeps_the_original(replacing, project):
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before = path.read_bytes()

    class _Lost(ProjectFileWriter):
        def _recheck_before_replace(self, target):
            raise ProjectWriteError("gone", code=CODE_FILE_CHANGED_SINCE_REVIEW)

    with pytest.raises(ProjectWriteError):
        _Lost(str(project)).write_text("a.txt", "two\n",
                                       expected_sha256=_hash(path),
                                       dry_run=False)
    assert path.read_bytes() == before
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


def test_w5_a_failing_claim_keeps_the_original(replacing, project,
                                               monkeypatch):
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    before, mtime = path.read_bytes(), path.stat().st_mtime_ns

    def _explode(self, stage, directory, name):
        raise fw._NamesError("sharing violation", 32)

    monkeypatch.setattr(_write_standin.BoundNames, "claim", _explode)
    writer = ProjectFileWriter(str(project))
    with pytest.raises(ProjectWriteError) as caught:
        writer.write_text("a.txt", "two\n", expected_sha256=_hash(path),
                          dry_run=False)
    assert caught.value.code == CODE_WRITE_FAILED
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert [name for name in os.listdir(project)
            if name.startswith(TEMP_PREFIX)] == []


# ----------------------------------------------------------------------
# W6: the read-back
# ----------------------------------------------------------------------
def test_w6_a_write_that_reads_back_differently_is_reported_unverified(
        replacing, project, monkeypatch):
    """The claim is honest, but the bytes read back from it are not."""
    _writer, _bound = replacing
    path = _write(project, "a.txt", "one\n")
    real_read_all = fw._read_all

    def _corrupt_read(descriptor):
        # Stands in for anything that leaves other bytes of the staged
        # object than the ones written: the name is right, the bytes not.
        raw = real_read_all(descriptor)
        return b"corrupted\n" if raw == b"two\n" else raw

    monkeypatch.setattr(fw, "_read_all", _corrupt_read)
    writer = ProjectFileWriter(str(project))
    result = writer.write_text("a.txt", "two\n", expected_sha256=_hash(path),
                               dry_run=False)
    assert result.verified is False
    # Verification never removes what it read back.
    assert path.read_text(encoding="utf-8") == "two\n"


def test_w6_a_name_that_is_not_the_staged_object_is_unverified(
        replacing, project, monkeypatch):
    _writer, bound = replacing
    path = _write(project, "a.txt", "one\n")
    # The identity the read-back reports is not the staged object's.
    monkeypatch.setattr(type(bound), "file_id",
                        lambda _self, descriptor: bin(descriptor).encode())
    real_still_named = fw._PosixNames.still_named

    def _shown_by_name(self, stage, directory, name):
        # Stands in for the name holding another object that happens to
        # carry the same bytes; the staged object itself is unchanged.
        return real_still_named(self, stage, directory, name) is False

    monkeypatch.setattr(fw._PosixNames, "still_named", _shown_by_name)
    writer = ProjectFileWriter(str(project))
    result = writer.write_text("a.txt", "two\n", expected_sha256=_hash(path),
                               dry_run=False)
    # Equal bytes are not proof: the identity is what is checked.
    assert result.verified is False
    assert path.read_text(encoding="utf-8") == "two\n"


def test_w6_verification_reads_the_whole_file(replacing, project):
    _writer, _bound = replacing
    body = "line\n" * 5000
    path = _write(project, "big.txt", body)
    writer = ProjectFileWriter(str(project))
    result = writer.write_text("big.txt", body + "tail\n",
                               expected_sha256=_hash(path), dry_run=False)
    assert result.verified is True
    assert path.read_text(encoding="utf-8").endswith("tail\n")


# ----------------------------------------------------------------------
# W7: F2's standards kept
# ----------------------------------------------------------------------
def test_w7_new_content_over_the_budget_is_refused(project):
    small = ProjectFileWriter(str(project), max_file_bytes=64)
    path = _write(project, "a.txt", "one\n")
    _refused(CODE_FILE_TOO_LARGE_AFTER_CHANGE, small, "a.txt",
             text="x" * 100, expected=_hash(path), dry_run=False)
    assert path.read_text(encoding="utf-8") == "one\n"


def test_w7_an_oversized_original_is_refused(project):
    small = ProjectFileWriter(str(project), max_file_bytes=4)
    path = _write(project, "a.txt", "long content\n")
    _refused(CODE_FILE_TOO_LARGE, small, "a.txt", expected=_hash(path))


def test_w7_binary_targets_are_refused(writer, project):
    path = project / "blob.bin"
    path.write_bytes(b"\x00\x01\x02")
    _refused(CODE_BINARY_FILE, writer, "blob.bin", expected=_hash(path))
    path.write_bytes(b"\xff\xfe\x00a")
    _refused(CODE_BINARY_FILE, writer, "blob.bin", expected=_hash(path))


def test_w7_crlf_files_keep_crlf(replacing, project):
    writer, _bound = replacing
    path = _write(project, "a.txt", "one\r\ntwo\r\n", newline="")
    assert b"\r\n" in path.read_bytes()
    result = writer.write_text("a.txt", "one\r\nTWO\r\n",
                               expected_sha256=_hash(path), dry_run=False)
    assert result.line_ending == fw.EOL_CRLF
    assert path.read_bytes() == b"one\r\nTWO\r\n"
    assert result.verified is True


def test_w7_lf_files_stay_lf_even_if_crlf_is_offered(replacing, project):
    writer, _bound = replacing
    path = _write(project, "a.txt", "one\ntwo\n")
    writer.write_text("a.txt", "one\r\nTWO\r\n", expected_sha256=_hash(path),
                      dry_run=False)
    assert path.read_bytes() == b"one\nTWO\n"


def test_w7_non_utf8_text_is_refused(writer, project):
    path = project / "gbk.txt"
    path.write_bytes("中文".encode("gbk"))
    _refused(CODE_BINARY_FILE, writer, "gbk.txt", expected=_hash(path))


def test_w7_there_is_no_create_or_delete_api():
    for name in ("create", "delete", "remove", "mkdir"):
        assert not hasattr(ProjectFileWriter, name)


def test_w7_a_missing_root_is_refused(tmp_path):
    writer = ProjectFileWriter(str(tmp_path / "gone"))
    _refused("project_root_unavailable", writer, "a.txt")


# ----------------------------------------------------------------------
# The call path itself
# ----------------------------------------------------------------------
def test_write_text_refuses_to_guess_its_mode(writer, project, tmp_path):
    """``dry_run`` defaults to True: a caller that forgets writes nothing."""
    path = _write(project, "a.txt", "one\n")
    before = path.read_bytes()
    writer.write_text("a.txt", "two\n", expected_sha256=_hash(path))
    assert path.read_bytes() == before
