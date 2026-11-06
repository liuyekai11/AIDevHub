"""Path canonicalisation and filesystem case-behaviour tests.

Platform policy: every test here builds its paths from ``tmp_path`` so it
exercises the *real* filesystem of the machine running it. Windows-specific
semantics (drive letters, backslash separators, case folding) are marked
with ``WINDOWS`` and skip elsewhere with a stated reason, because a POSIX
machine treats ``D:/work/x`` as a relative path — running such an assertion
there would verify nothing about Windows while still showing green.
``ntpath``-level parsing questions are covered by pure-function tests that
never touch the disk.
"""
from __future__ import annotations

import ntpath
import os
import sys

import pytest

from app.core.paths import (
    case_insensitive_fs,
    normalise_project_path,
    path_key_for,
)

WINDOWS = sys.platform.startswith("win")
POSIX = os.name == "posix"


# ----------------------------------------------------------------------
# Normalisation
# ----------------------------------------------------------------------
def test_normalise_is_absolute_with_forward_slashes(tmp_path):
    (tmp_path / "proj").mkdir()
    result = normalise_project_path(str(tmp_path / "proj"))
    assert "\\" not in result
    assert result == (tmp_path / "proj").resolve().as_posix()


def test_normalise_removes_trailing_separator(tmp_path):
    (tmp_path / "proj").mkdir()
    plain = normalise_project_path(str(tmp_path / "proj"))
    assert normalise_project_path(str(tmp_path / "proj") + os.sep) == plain
    assert normalise_project_path(str(tmp_path / "proj") + "/") == plain


def test_normalise_collapses_redundant_segments(tmp_path):
    (tmp_path / "proj" / "inner").mkdir(parents=True)
    expected = normalise_project_path(str(tmp_path / "proj"))
    variants = [
        str(tmp_path / "proj" / "." / "inner" / ".."),
        str(tmp_path / "proj") + os.sep + "." + os.sep,
        str(tmp_path) + os.sep + "proj" + os.sep + ".." + os.sep + "proj",
    ]
    for variant in variants:
        assert normalise_project_path(variant) == expected, variant


def test_normalise_resolves_symlink_to_same_target(tmp_path):
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "alias"
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not permitted on this account")
    assert normalise_project_path(str(link)) == normalise_project_path(str(target))


def test_normalise_expands_user_home():
    home = os.path.expanduser("~")
    if home == "~":  # expanduser could not resolve a real home
        pytest.skip("no home directory available")
    assert normalise_project_path("~") == normalise_project_path(home)


def test_normalise_is_deterministic(tmp_path):
    (tmp_path / "proj").mkdir()
    raw = str(tmp_path / "proj")
    assert normalise_project_path(raw) == normalise_project_path(raw)


# ----------------------------------------------------------------------
# Case behaviour follows the filesystem, not the OS name
# ----------------------------------------------------------------------
def test_case_key_folding_matches_filesystem(tmp_path):
    """Two spellings collapse iff the volume itself folds case."""
    (tmp_path / "proj").mkdir()
    base = str(tmp_path / "proj")
    lowered = base.lower()
    variant = base.upper() if base == lowered else lowered
    if variant == base:
        pytest.skip("path has no case-variant spelling to probe")
    folded = path_key_for(base) == path_key_for(variant)
    assert folded is os.path.exists(variant)


def test_windows_folding_is_case_insensitive(tmp_path):
    if not WINDOWS:
        pytest.skip("Windows-only semantics: a case-folding volume is "
                    "required; on POSIX the same letters are different paths")
    (tmp_path / "MyProject").mkdir()
    a = path_key_for(str(tmp_path / "MyProject"))
    b = path_key_for(str(tmp_path / "myproject"))
    c = path_key_for(str(tmp_path / "MYPROJECT"))
    assert a == b == c
    assert case_insensitive_fs(str(tmp_path)) is True


def test_windows_separator_forms_share_one_key(tmp_path):
    if not WINDOWS:
        pytest.skip("Windows-only semantics: backslash is not a separator "
                    "on POSIX, so the two spellings are different paths "
                    "there, not one")
    (tmp_path / "proj").mkdir()
    posix = str(tmp_path / "proj").replace("/", "\\")
    assert path_key_for(str(tmp_path / "proj")) == path_key_for(posix)


@pytest.mark.skipif(not WINDOWS, reason="Windows-only semantics: only ntpath "
                                        "treats a drive letter as absolute")
def test_windows_drive_letter_paths_are_absolute_pure_function():
    """Drive-letter semantics checked as a pure parse, no disk access.

    Documents the fact that the legacy ``D:/...`` strings stored by older
    releases are *Windows* paths: on POSIX they are relative, which is why
    the migration tests build their stored paths from ``tmp_path`` instead
    of hard-coding drive letters.
    """
    assert ntpath.isabs("D:/work/baby") is True
    assert ntpath.splitdrive("D:/work/baby") == ("D:", "/work/baby")
    assert ntpath.normcase("D:/Work/Baby") == "d:\\work\\baby"


@pytest.mark.skipif(WINDOWS, reason="POSIX-only semantics: verifies POSIX "
                                    "does NOT fold these spellings")
def test_posix_treats_drive_letter_strings_as_relative(tmp_path):
    """The counterpart guard: on POSIX ``D:/x`` is a plain relative path.

    If a future change made canonicalisation silently treat such a string
    as absolute on POSIX, migration tests relying on ``tmp_path`` would be
    the safety net; this pins the actual behaviour.
    """
    (tmp_path / "D:").mkdir()
    value = normalise_project_path("D:/x")
    # POSIX: no drive splitting, and the key is case-sensitive text.
    assert os.path.splitdrive("D:/x") == ("", "D:/x")
    assert value.endswith("D:/x")


@pytest.mark.skipif(not POSIX, reason="POSIX-only semantics")
def test_posix_keeps_distinct_case_as_distinct_keys(tmp_path):
    """On a case-sensitive volume ``Foo`` and ``foo`` are different projects."""
    (tmp_path / "Foo").mkdir()
    (tmp_path / "foo").mkdir()
    if not ((tmp_path / "Foo").is_dir() and (tmp_path / "foo").is_dir()):
        pytest.skip("volume folds case despite POSIX platform")
    if case_insensitive_fs(str(tmp_path)):
        pytest.skip("this POSIX volume is case-insensitive")
    assert path_key_for(str(tmp_path / "Foo")) != path_key_for(str(tmp_path / "foo"))


def test_missing_path_uses_nearest_existing_ancestor(tmp_path):
    missing = tmp_path / "not" / "created" / "yet"
    key = path_key_for(str(missing))
    assert key.endswith("not/created/yet")
    # Same result regardless of case spelling on a folding volume.
    if case_insensitive_fs(str(tmp_path)):
        upper = str(missing).replace("not", "NOT").replace("yet", "YET")
        assert path_key_for(upper) == key


def test_key_is_built_from_normalised_form(tmp_path):
    (tmp_path / "proj").mkdir()
    assert path_key_for(str(tmp_path / "proj") + "/./") == path_key_for(
        str(tmp_path / "proj"))
