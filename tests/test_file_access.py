"""Task F2: the read-only project file access layer.

Every test drives :class:`ProjectFileAccess` against a real temporary tree.
Security rules are asserted by code, not by wording: a refusal must carry
the stable code the GUI shows, and nothing outside the project may be read.
"""
from __future__ import annotations

import os
import stat as stat_module
import errno
import subprocess
import types
from pathlib import Path

import pytest

from app.projects import file_access as fa
from app.projects.file_access import (
    FileAccessError,
    ProjectFileAccess,
)
from app.projects.scanner import (DEFAULT_IGNORE_DIRS as SCANNER_RULES,
                                  SCANNER_EXTRA_IGNORE_DIRS, SCAN_IGNORE_DIRS)


def _write(path, data: str | bytes = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")


@pytest.fixture()
def root(tmp_path):
    project = tmp_path / "proj"
    _write(project / "main.py",
           "import os\n\n"
           "class Entry:\n"
           "    pass\n\n"
           "def main():\n"
           "    return 1\n\n"
           "async def load():\n"
           "    return 2\n\n"
           "TIMEOUT = 3\n")
    _write(project / "app.js",
           "export function start() {}\n"
           "const helper = () => 1;\n")
    _write(project / "Player.cs",
           "public class Player\n{\n"
           "    public void Move() {}\n"
           "}\n")
    _write(project / "README.md", "hello\nworld\n")
    _write(project / "pkg" / "mod.py", "VALUE = 'needle'\n")
    _write(project / "node_modules" / "lib.js", "needle\n")
    _write(project / ".git" / "config", "needle\n")
    return project


@pytest.fixture()
def access(root):
    return ProjectFileAccess(str(root), project_id=1)


def _code(error: FileAccessError) -> str:
    return error.code


def _host_folds_case(path) -> bool:
    """Whether this host's filesystem folds case (the walk's order does)."""
    return fa.case_insensitive_fs(Path(path))


def _assert_walk_refused(result) -> None:
    """A search whose walk was refused: empty *and* saying so.

    The platform has no way to enumerate a proven directory (Windows), so
    the result must never pass for "no matches": no hits, no files read,
    and the truncation reason names the refused walk.
    """
    assert result.hits == ()
    assert result.files_searched == 0
    assert result.walk_refused is True
    assert result.truncated is True
    assert result.truncated_reason == "walk_unavailable"


# ----------------------------------------------------------------------
# Path safety
# ----------------------------------------------------------------------
def test_reads_a_relative_path(access):
    result = access.read_text("pkg/mod.py")
    assert result.path == "pkg/mod.py"
    assert result.content.strip() == "VALUE = 'needle'"
    assert result.line_count == 1 and result.truncated is False


def test_dot_slash_and_backslashes_normalise(access):
    assert access.read_text("./README.md").path == "README.md"
    assert access.read_text("pkg\\mod.py").path == "pkg/mod.py"


@pytest.mark.parametrize("path", [
    "../../etc/passwd", "..", "pkg/../../outside.txt",
    "/etc/passwd", "C:/Windows/win.ini", "c:\\windows\\win.ini",
    "//server/share/x", "~/secret.txt",
])
def test_escaping_and_absolute_paths_are_refused(access, path):
    with pytest.raises(FileAccessError) as info:
        access.read_text(path)
    assert _code(info.value) == fa.CODE_PATH_OUTSIDE_PROJECT


def test_a_dotdot_that_stays_inside_is_allowed(access):
    assert access.read_text("pkg/../README.md").path == "README.md"


# Every rule the assistant enforces, whether or not the scanner also
# skips that name: access rules are their own list.
@pytest.mark.parametrize("name", list(fa.DEFAULT_IGNORE_DIRS))
def test_ignored_directories_are_refused(root, name):
    _write(root / name / "x.txt", "secret")
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.read_text(f"{name}/x.txt")
    assert _code(info.value) == fa.CODE_IGNORED_PATH


@pytest.mark.parametrize("name", list(SCANNER_EXTRA_IGNORE_DIRS))
def test_scanner_only_directories_stay_readable(root, name):
    # The scanner skips these (build output, editor state); the assistant
    # may still read a file the user asked for. The read goes through the
    # same containment, size and link checks as any other file.
    _write(root / name / "x.txt", "visible")
    access = ProjectFileAccess(str(root))

    result = access.read_text(f"{name}/x.txt")

    assert result.content == "visible"
    assert result.path == f"{name}/x.txt"


@pytest.mark.parametrize("name", list(SCANNER_EXTRA_IGNORE_DIRS))
def test_scanner_only_directories_are_still_bounded(root, name):
    # Relaxing the access rules for build output must not relax the
    # assistant's other safety checks: the file is read, but a path that
    # leaves the project is refused even inside such a directory.
    _write(root / name / "x.txt", "visible")
    access = ProjectFileAccess(str(root))

    with pytest.raises(FileAccessError) as info:
        access.read_text(f"{name}/../../outside.txt")

    assert _code(info.value) == fa.CODE_PATH_OUTSIDE_PROJECT


def test_search_still_skips_the_scanners_build_output(root):
    _write(root / "pkg" / "mod.py", "needle" + chr(10))
    _write(root / "dist" / "bundle.js", "needle" + chr(10))
    _write(root / "vendor" / "lib.js", "needle" + chr(10))
    access = ProjectFileAccess(str(root))

    result = access.search("needle")

    if result.walk_refused:
        assert result.hits == ()
        return
    paths = {hit.path for hit in result.hits}
    # Reading a named file is allowed; the unbounded walk is not.
    assert "pkg/mod.py" in paths
    assert not any(path.startswith(("dist/", "vendor/")) for path in paths)


def test_a_caller_may_add_ignore_names_but_not_drop_the_sandbox(root):
    # ``ignore_dirs`` replaces the whole list, so a caller that narrows it
    # takes responsibility for the sandbox rules; the platform checks
    # (containment, size, links) are unconditional and stay on regardless.
    _write(root / ".git" / "config", "secret")
    _write(root / "dist" / "bundle.js", "visible")
    access = ProjectFileAccess(str(root), ignore_dirs=(".git", "custom"))

    assert access.read_text("dist/bundle.js").content == "visible"
    with pytest.raises(FileAccessError) as info:
        access.read_text("custom/x.txt")
    assert _code(info.value) in (fa.CODE_IGNORED_PATH, fa.CODE_PATH_NOT_FOUND)
    with pytest.raises(FileAccessError) as info:
        access.read_text("custom/../../outside.txt")
    assert _code(info.value) == fa.CODE_PATH_OUTSIDE_PROJECT

def test_ignored_directories_are_not_searched(access):
    result = access.search("needle")
    if result.walk_refused:
        # Windows: a walk cannot be enumerated through a proven handle,
        # so it refuses rather than descending by name (P1-1). Nothing
        # from an ignored directory can slip in through a refusal.
        assert result.hits == ()
        return
    paths = {hit.path for hit in result.hits}
    assert "pkg/mod.py" in paths
    assert not any(path.startswith("node_modules") for path in paths)
    assert not any(path.startswith(".git") for path in paths)


def test_symlinked_file_is_refused(root, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        (root / "link.txt").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.read_text("link.txt")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED
    # A refused walk yields nothing, which is also "not the link's target".
    assert not any(hit.path == "link.txt" for hit in access.search("secret").hits)
    # And the link really is not listed as a file (where listing exists).
    if fa._descriptor_enumeration_supported():
        assert not any(entry.name == "link.txt"
                       for entry in access.list_dir("").entries)


def test_symlinked_directory_is_refused_and_not_walked(root, tmp_path):
    outside = tmp_path / "outside_dir"
    _write(outside / "secret.py", "needle\n")
    try:
        (root / "linked").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.read_text("linked/secret.py")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED
    assert not any(hit.path.startswith("linked")
                   for hit in access.search("needle").hits)


def test_empty_and_nul_paths_are_invalid(access):
    for path in ("", "   ", "a\x00b"):
        with pytest.raises(FileAccessError) as info:
            access.read_text(path)
        assert _code(info.value) == fa.CODE_INVALID_PATH


def test_missing_path_is_not_found(access):
    with pytest.raises(FileAccessError) as info:
        access.read_text("nope.py")
    assert _code(info.value) == fa.CODE_PATH_NOT_FOUND


def test_directory_is_not_a_file(access):
    with pytest.raises(FileAccessError) as info:
        access.read_text("pkg")
    assert _code(info.value) == fa.CODE_NOT_A_FILE


def test_unavailable_root_is_reported(tmp_path):
    missing = tmp_path / "gone"
    access = ProjectFileAccess(str(missing))
    with pytest.raises(FileAccessError) as info:
        access.read_text("x.py")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


def test_root_moved_after_construction_is_reported(root):
    access = ProjectFileAccess(str(root))
    (root / "README.md").unlink()
    root.rmdir() if not any(root.iterdir()) else None
    # Remove the whole tree to simulate a moved/unmounted project.
    for path in sorted(root.rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    root.rmdir()
    with pytest.raises(FileAccessError) as info:
        access.read_text("README.md")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


def test_empty_root_argument_is_refused():
    with pytest.raises(FileAccessError) as info:
        ProjectFileAccess("  ")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


# ----------------------------------------------------------------------
# Reading
# ----------------------------------------------------------------------
def test_bom_is_stripped_and_crlf_lines_counted(root):
    _write(root / "bom.txt", b"\xef\xbb\xbfalpha\r\nbeta\r\n")
    result = ProjectFileAccess(str(root)).read_text("bom.txt")
    assert result.content == "alpha\nbeta\n"
    assert result.line_count == 2


def test_invalid_bytes_do_not_crash(root):
    _write(root / "gbk.txt", "中文".encode("gbk") + b"\nmore\n")
    result = ProjectFileAccess(str(root)).read_text("gbk.txt")
    assert result.content.endswith("more\n")


def test_empty_file_reads_as_empty(root):
    _write(root / "empty.txt", b"")
    result = ProjectFileAccess(str(root)).read_text("empty.txt")
    assert result.content == "" and result.line_count == 0


def test_large_file_is_refused_not_truncated(root):
    _write(root / "big.txt", "x" * 2048)
    access = ProjectFileAccess(str(root), max_file_bytes=1024)
    with pytest.raises(FileAccessError) as info:
        access.read_text("big.txt")
    assert _code(info.value) == fa.CODE_FILE_TOO_LARGE


def test_binary_file_is_refused(root):
    _write(root / "image.dat", b"\x89PNG\r\n\x1a\n\x00\x00\x00binary")
    with pytest.raises(FileAccessError) as info:
        ProjectFileAccess(str(root)).read_text("image.dat")
    assert _code(info.value) == fa.CODE_BINARY_FILE


def test_char_limit_tells_the_reader_it_cut(root):
    _write(root / "long.txt", "y" * 500)
    result = ProjectFileAccess(str(root)).read_text("long.txt", max_chars=100)
    assert result.truncated is True
    assert "已截断" in result.content
    # The marker is counted in the limit: the whole returned text fits in
    # the 100 characters asked for, which is 92 "y" plus "\n…（已截断）".
    assert len(result.content) == 100
    assert result.content.startswith("y" * 92)
    assert result.total_chars == 500


def test_the_size_field_reports_the_bytes_on_disk(root):
    _write(root / "bytes.txt", b"abc\n")
    assert ProjectFileAccess(str(root)).read_text("bytes.txt").size_bytes == 4


# ----------------------------------------------------------------------
# Directory listing
# ----------------------------------------------------------------------
def test_list_dir_lists_files_and_directories(access):
    if not fa._descriptor_enumeration_supported():
        # P1-1 (listing): Windows has no descriptor enumeration, so a
        # listing cannot be attributed to a proven directory at all.
        with pytest.raises(FileAccessError) as info:
            access.list_dir("")
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
        return
    listing = access.list_dir("")
    names = [entry.name for entry in listing.entries]
    assert "main.py" in names and "pkg" in names
    assert "node_modules" in listing.ignored
    assert all(entry.name != ".git" for entry in listing.entries)
    assert next(e for e in listing.entries if e.name == "pkg").is_directory


def test_list_dir_refuses_a_file(access):
    if not fa._descriptor_enumeration_supported():
        pytest.skip("a listing is refused whole on this platform")
    with pytest.raises(FileAccessError) as info:
        access.list_dir("README.md")
    assert _code(info.value) == fa.CODE_NOT_A_DIRECTORY


# ----------------------------------------------------------------------
# Search
# ----------------------------------------------------------------------
def test_search_reports_path_and_line(access):
    result = access.search("def main")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is False
    assert [(hit.path, hit.line) for hit in result.hits] == [("main.py", 6)]
    assert result.hits[0].location() == "main.py:6"
    assert "def main" in result.hits[0].text


def test_search_is_literal_and_case_follows_the_flag(access):
    if access.search("def MAIN").walk_refused:
        _assert_walk_refused(access.search("def MAIN"))
        return
    assert access.search("def MAIN", case_sensitive=True).hits == ()
    assert len(access.search("def MAIN", case_sensitive=False).hits) == 1
    # A regex metacharacter matches itself only.
    assert access.search("(function").hits == ()
    _write((access.root / "re.js"), "export function start() {}\n")
    assert access.search("export function").hits


def test_empty_keyword_is_refused(access):
    with pytest.raises(FileAccessError) as info:
        access.search("   ")
    assert _code(info.value) == fa.CODE_INVALID_KEYWORD


def test_definition_name_must_be_an_identifier(access):
    for name in ("", "a b", "x.y", "MOVE()"):
        with pytest.raises(FileAccessError) as info:
            access.find_definitions(name)
        assert _code(info.value) == fa.CODE_INVALID_KEYWORD


def test_hit_limit_truncates_with_reason(root):
    _write(root / "many.txt", "needle\n" * 50)
    access = ProjectFileAccess(str(root), max_search_hits=5)
    result = access.search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert len(result.hits) == 5
    assert result.truncated is True and result.truncated_reason == "hits"


def test_file_and_byte_budgets_truncate(root):
    for index in range(5):
        _write(root / f"f{index}.txt", "needle\n")
    access = ProjectFileAccess(str(root), max_search_files=2)
    result = access.search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is True and result.truncated_reason == "files"
    access = ProjectFileAccess(str(root), max_search_bytes=5)
    result = access.search("needle")
    assert result.truncated is True and result.truncated_reason == "bytes"


def test_time_budget_truncates_without_waiting(root):
    _write(root / "a.txt", "needle\n")
    ticks = iter([0.0] + [100.0] * 50)
    access = ProjectFileAccess(str(root), max_search_seconds=1.0,
                               clock=lambda: next(ticks, 100.0))
    result = access.search("needle")
    assert result.truncated is True and result.truncated_reason == "time"


def test_binary_and_oversized_files_are_skipped_by_search(root):
    _write(root / "blob.bin", b"\x00needle")
    _write(root / "big.txt", "needle " * 400)
    access = ProjectFileAccess(str(root), max_file_bytes=1024)
    result = access.search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert all(hit.path != "blob.bin" for hit in result.hits)
    assert all(hit.path != "big.txt" for hit in result.hits)
    assert result.files_skipped >= 1


def test_non_text_suffixes_are_not_searched(root):
    _write(root / "asset.asset", "needle\n")
    result = ProjectFileAccess(str(root)).search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert not any(hit.path == "asset.asset" for hit in result.hits)


# ----------------------------------------------------------------------
# Definition lookup (regex approximation)
# ----------------------------------------------------------------------
def test_python_definitions(access):
    result = access.find_definitions("Entry")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    kinds = {(hit.text.strip().split()[0], hit.kind)
             for hit in access.find_definitions("Entry").hits}
    assert ("class", "class") in kinds
    assert any(hit.kind == "function"
               for hit in access.find_definitions("main").hits)
    assert any(hit.kind == "function"
               for hit in access.find_definitions("load").hits)
    assert any(hit.kind == "variable"
               for hit in access.find_definitions("TIMEOUT").hits)


def test_javascript_and_csharp_definitions(access):
    result = access.find_definitions("start")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert {hit.kind for hit in access.find_definitions("start").hits} == {
        "function"}
    assert {hit.kind for hit in access.find_definitions("helper").hits} == {
        "function"}
    assert {hit.kind for hit in access.find_definitions("Player").hits} == {
        "class"}
    assert "method" in {hit.kind for hit in access.find_definitions("Move").hits}


def test_definition_lookup_only_reads_source_files(access):
    result = access.find_definitions("hello")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert all(not hit.path.endswith(".md")
               for hit in access.find_definitions("hello").hits)


def test_definition_lookup_is_declared_approximate(root):
    """A definition found by its text shape, not semantics: approximation."""
    _write(root / "fixture.py", "class Loader:  # a definition\n"
                                "    pass\n")
    result = ProjectFileAccess(str(root)).find_definitions("Loader")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert [(hit.path, hit.kind) for hit in result.hits] == [
        ("fixture.py", "class")]


# ----------------------------------------------------------------------
# Materials
# ----------------------------------------------------------------------
def test_collect_reads_files_and_runs_searches(access):
    materials = access.collect(["main.py", "nope.py"], ["needle"])
    assert [item.path for item in materials.files] == ["main.py"]
    if not fa._descriptor_enumeration_supported():
        # A refused walk is recorded, never reported as "no hits", and no
        # empty SearchResult stands in for it.
        assert [error.code for error in materials.errors] == [
            fa.CODE_PATH_NOT_FOUND, fa.CODE_PROJECT_ROOT_UNAVAILABLE]
        assert materials.searches == ()
        assert materials.truncated is True
        return
    assert materials.searches and materials.searches[0].query == "needle"
    assert [error.code for error in materials.errors] == [
        fa.CODE_PATH_NOT_FOUND]
    assert materials.truncated is False


def test_collect_marks_a_shared_character_budget(access):
    materials = access.collect(["main.py", "app.js"], [], max_chars=30)
    assert len(materials.files) == 1 and materials.files[0].truncated
    assert materials.truncated is True
    assert any(error.code == "materials_truncated"
               for error in materials.errors)


def _hit_chars(search) -> int:
    return sum(len(hit.text) + len(hit.location()) + 8 for hit in search.hits)


def _first_search(materials):
    """The search of ``materials``, or ``None`` when the walk was refused.

    A refused walk is reported as an error and no ``SearchResult`` stands
    in for it (except the budget-refusal placeholder ``collect`` adds when
    the character budget is spent before the search is tried).
    """
    if not fa._descriptor_enumeration_supported() and any(
            error.code == fa.CODE_PROJECT_ROOT_UNAVAILABLE
            for error in materials.errors):
        assert all(search.hits == () for search in materials.searches)
        return None
    return materials.searches[0]


def test_file_excerpts_and_search_hits_share_one_budget(root):
    """Both kinds of material are cut by the same character budget, so
    attaching more of one cannot push the other past the limit.

    The excerpt takes its full share; the search that follows is given
    only what is left, and its hits stay inside that.
    """
    _write(root / "excerpt.txt", "y" * 100)
    _write(root / "many.txt", "needle line\n" * 20)
    access = ProjectFileAccess(str(root))
    materials = access.collect(["excerpt.txt"], ["needle"], max_chars=160)
    assert len(materials.files[0].content) == 100
    search = _first_search(materials)
    if search is None:
        return
    assert _hit_chars(materials.searches[0]) <= 60
    assert materials.truncated is True
    assert materials.hit_count >= 1


def test_a_search_is_bounded_even_with_a_wide_hit_limit(root):
    _write(root / "many.txt", "needle line\n" * 20)
    materials = ProjectFileAccess(str(root)).collect(
        [], ["needle"], max_chars=200)
    search = _first_search(materials)
    if search is None:
        return
    assert _hit_chars(search) <= 200
    assert materials.searches[0].truncated is True
    assert materials.hit_count < 20


def test_a_search_hit_budget_stops_where_one_more_hit_would_not_fit(root):
    _write(root / "many.txt", "needle\n" * 50)
    result = ProjectFileAccess(str(root)).search("needle", max_hit_chars=150)
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is True and result.truncated_reason == "chars"
    assert _hit_chars(result) <= 150 and result.hit_count >= 1


def test_a_search_after_the_budget_is_spent_yields_no_hits(root):
    _write(root / "excerpt.txt", "y" * 120)
    _write(root / "many.txt", "needle\n")
    materials = ProjectFileAccess(str(root)).collect(
        ["excerpt.txt"], ["needle"], max_chars=100)
    search = _first_search(materials)
    if search is None:
        return
    assert search.hits == ()
    assert search.truncated_reason == "chars"
    assert any(error.code == fa.MATERIALS_TRUNCATED
               for error in materials.errors)


@pytest.mark.parametrize("budget", [1, 4, 6, 7, 8, 9, 10, 11, 12, 20, 41])
def test_a_truncated_excerpt_never_exceeds_the_budget(root, budget):
    """The truncation marker is inside the budget, not on top of it.

    A cut excerpt used to end with ``…（已截断）`` appended after a full
    ``limit`` characters, so the material ran past what ``collect`` was
    given. Every budget — including ones smaller than the marker — must
    leave the excerpt's content and ``total_chars`` at or under it.
    """
    _write(root / "long.txt", "y" * 500)
    materials = ProjectFileAccess(str(root)).collect(
        ["long.txt"], [], max_chars=budget)
    assert materials.truncated is True
    assert materials.files[0].truncated is True
    excerpt = materials.files[0].content
    assert len(excerpt) <= budget
    assert materials.total_chars <= budget
    if budget >= 8:                        # room for the whole marker
        assert excerpt.endswith("\n…（已截断）")
        assert excerpt.startswith("y")
    elif budget >= 6:                      # the marker alone fits
        assert excerpt.endswith("…（已截断）")
        assert excerpt == "y" * (budget - 6) + "…（已截断）"


def test_total_material_chars_never_exceed_the_collect_budget(root):
    """Files and searches together stay within one ``max_chars``, marker
    included, however the budget is split between them."""
    _write(root / "long.txt", "y" * 300)
    _write(root / "second.txt", "z" * 300)
    for index in range(20):
        _write(root / "hits" / f"h{index:02d}.py", "needle in a line\n")
    for budget in (50, 170, 333, 499, 800):
        materials = ProjectFileAccess(str(root)).collect(
            ["long.txt", "second.txt"], ["needle", "in a"], max_chars=budget)
        assert materials.total_chars <= budget, budget
        assert materials.truncated is True


def test_collect_reports_a_search_without_hits(access):
    materials = access.collect([], ["definitely_absent"])
    if not fa._descriptor_enumeration_supported():
        # The absence is a refusal of the walk, not a proven "no hits".
        assert [error.code for error in materials.errors] == [
            fa.CODE_PROJECT_ROOT_UNAVAILABLE]
        return
    assert [error.code for error in materials.errors] == ["no_search_hits"]


def test_collect_deduplicates_requests(access):
    materials = access.collect(["README.md", "./README.md", "./README.MD"],
                               ["hello", "HELLO"])
    assert len(materials.files) == 1
    # Both keywords name one search — or, where the walk is refused, one
    # refusal: never two.
    assert len(materials.searches) + len(
        [e for e in materials.errors
         if e.code == fa.CODE_PROJECT_ROOT_UNAVAILABLE]) == 1


def test_search_hit_limit_zero_yields_no_hits(access):
    # A zero budget is honoured, not treated as "no limit".
    result = access.search("needle", max_hits=0)
    assert result.hits == () and result.truncated is True


def test_a_symlinked_intermediate_directory_is_refused(root, tmp_path):
    outside = tmp_path / "linked_target"
    _write(outside / "deep.py", b"needle\n")
    try:
        (root / "mid").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    with pytest.raises(FileAccessError) as info:
        ProjectFileAccess(str(root)).read_text("mid/deep.py")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED


def test_listing_hides_symlinked_children(root, tmp_path):
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        (root / "alias.txt").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")
    access = ProjectFileAccess(str(root))
    if not fa._descriptor_enumeration_supported():
        with pytest.raises(FileAccessError) as info:
            access.list_dir("")
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
        return
    listing = access.list_dir("")
    assert all(entry.name != "alias.txt" for entry in listing.entries)


# ----------------------------------------------------------------------
# Links on the other side of the path check: junctions / reparse points,
# and a file replaced between the path check and the open (F2 correction)
# ----------------------------------------------------------------------
def _make_junction(link: Path, target: Path) -> None:
    """Create a Windows junction, or skip where that is not possible.

    A junction needs no symbolic-link privilege (unlike ``mklink /D``), so
    it is the one reparse point most test machines can create. Elsewhere
    the tests skip rather than pretend the check ran.
    """
    if os.name != "nt":
        pytest.skip("junctions are a Windows reparse-point feature")
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    except (ImportError, AttributeError, OSError, FileExistsError):
        pass
    try:
        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pytest.skip("junctions cannot be created on this machine")
    if done.returncode != 0 or not os.path.isdir(link):
        pytest.skip("junctions cannot be created on this machine")


@pytest.fixture()
def junction(tmp_path):
    """A small project: ``inside/ok.txt`` and a junction ``linked``.

    The junction points outside the project and must never be entered.
    """
    project = tmp_path / "jproj"
    _write(project / "inside" / "ok.txt", "needle\n")
    outside = tmp_path / "joutside"
    _write(outside / "secret.txt", "needle secret\n")
    _make_junction(project / "linked", outside)
    return project, outside


def test_junction_attributes_are_seen_but_is_symlink_is_not(junction):
    """The premise: a junction is a reparse point, not a symbolic link."""
    project, _ = junction
    if not os.path.isdir(project / "linked"):
        pytest.skip("junction could not be created")
    assert fa._is_link(project / "linked") is True
    assert fa._is_reparse_point(project / "linked") is True
    assert (project / "linked").is_symlink() is False


def test_a_junction_file_is_refused(junction):
    project, _ = junction
    if not os.path.isdir(project / "linked"):
        pytest.skip("junction could not be created")
    access = ProjectFileAccess(str(project))
    with pytest.raises(FileAccessError) as info:
        access.read_text("linked/secret.txt")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED


def test_a_junction_is_not_listed(junction):
    project, _ = junction
    if not os.path.isdir(project / "linked"):
        pytest.skip("junction could not be created")
    access = ProjectFileAccess(str(project))
    if not fa._descriptor_enumeration_supported():
        with pytest.raises(FileAccessError) as info:
            access.list_dir("")
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
        return
    listing = access.list_dir("")
    assert all(entry.name != "linked" for entry in listing.entries)


def test_search_does_not_walk_into_a_junction(junction):
    project, _ = junction
    if not os.path.isdir(project / "linked"):
        pytest.skip("junction could not be created")
    result = ProjectFileAccess(str(project)).search("needle")
    assert not any(hit.path.startswith("linked") for hit in result.hits)
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert [hit.path for hit in result.hits] == ["inside/ok.txt"]


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_the_windows_walk_refuses_an_outside_tree_it_cannot_attribute(
        root, tmp_path):
    """P1-1 on Windows: the refusal covers exactly the swap the walk risks.

    ``pkg`` is replaced by a junction to an outside tree that holds a
    matching file. Because the walk cannot enumerate a proven directory
    there, the search never descends by name at all: it reports the
    refusal, and the outside file is not even reachable as a hit.
    """
    outside = tmp_path / "outside_walk"
    _write(outside / "secret.py", "needle TOP-SECRET\n")
    (root / "pkg").rename(tmp_path / "pkg-saved")
    _make_junction(root / "pkg", outside)
    result = ProjectFileAccess(str(root)).search("TOP-SECRET")
    _assert_walk_refused(result)


def _same(stats: "os.stat_result", **changes) -> "os.stat_result":
    """Copy of a stat result with some fields replaced (e.g. a new inode)."""
    fields = {name: getattr(stats, name) for name in (
        "st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
        "st_size", "st_atime", "st_mtime", "st_ctime")}
    fields.update(changes)
    extra = {name: getattr(stats, name) for name in
             ("st_file_attributes", "st_reparse_tag") if hasattr(stats, name)}
    return os.stat_result(tuple(fields[name] for name in (
        "st_mode", "st_ino", "st_dev", "st_nlink", "st_uid", "st_gid",
        "st_size", "st_atime", "st_mtime", "st_ctime")), extra)


def test_identity_comparison_distinguishes_a_replaced_file(root):
    """The identity check itself: same file matches, another does not.

    Windows may report the same inode number before and after a real
    replacement (inode numbers encode the directory and are reused), so a
    test that really replaces a file cannot prove the comparison runs; the
    identities are therefore supplied directly — the check sees what a
    successful swap leaves behind and must tell the two apart.
    """
    real = ProjectFileAccess(str(root)).resolve("README.md")
    known = os.lstat(real)
    assert fa._same_identity(known, known) is True
    assert fa._same_identity(_same(known, st_ino=known.st_ino + 1),
                             known) is False
    assert fa._same_identity(_same(known, st_dev=known.st_dev + 1),
                             known) is False


def test_a_replaced_file_refused_by_the_open_surfaces_as_a_link_refusal(
        root, monkeypatch):
    """A refusal at open time reaches ``read_text``'s caller unchanged."""
    replaced = ProjectFileAccess(str(root))

    def refusing(real, display, parts=None):
        raise FileAccessError(
            "file was replaced while it was being opened",
            code=fa.CODE_SYMLINK_REJECTED, path=display)

    monkeypatch.setattr(replaced, "_read_bytes", refusing)
    with pytest.raises(FileAccessError) as info:
        replaced.read_text("README.md")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED


def test_the_read_comes_from_the_opened_handle_after_one_check(root,
                                                              monkeypatch):
    """The file is checked once, right after it is opened, then read: a
    path swapped after that check is not the object being read."""
    access = ProjectFileAccess(str(root))
    real = access.resolve("README.md")
    seen = []

    def watching(self, path, descriptor, opened, display):
        seen.append((path, stat_module.S_ISREG(opened.st_mode), display))
        return int(opened.st_size)

    monkeypatch.setattr(ProjectFileAccess, "_verify_opened", watching)
    raw, size = access._read_bytes(real, "README.md")
    assert raw.replace(b"\r\n", b"\n") == b"hello\nworld\n"
    assert size == len(raw)
    assert seen == [(real, True, "README.md")]


def test_an_unchanged_file_is_read_with_an_exact_size(root):
    """The size reported comes from the opened file, not a prior stat."""
    _write(root / "exact.txt", b"abc\n")
    result = ProjectFileAccess(str(root)).read_text("exact.txt")
    assert result.size_bytes == 4 and result.content == "abc\n"


@pytest.mark.skipif(os.name != "nt", reason="needs Windows file semantics")
def test_a_real_swap_before_the_open_cannot_be_read(root, tmp_path,
                                                    monkeypatch):
    """The race itself: a file replaced while it is being opened.

    Windows cannot replace a file someone holds for reading, so the swap is
    simulated at the one instant it could happen (the open) and the opened
    handle is *not* the replacement. Both outcomes are refused: a different
    object (the usual one) and the same object reached through a link (a
    junction's reparse tag).
    """
    secret = tmp_path / "replacement.txt"
    secret.write_text("TOP-SECRET\n", encoding="utf-8")
    access = ProjectFileAccess(str(root))
    real = access.resolve("README.md")
    original_open, original_lstat = os.open, os.lstat
    state = {"swapped": False}

    def swapping_lstat(path, *args, **kwargs):
        if state["swapped"] and os.fspath(path) == os.fspath(real):
            return original_lstat(secret)      # what the path holds now
        return original_lstat(path, *args, **kwargs)

    def swapping_open(path, flags, *args, **kwargs):
        if os.fspath(path) == os.fspath(real):
            state["swapped"] = True
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(fa.os, "open", swapping_open)
    monkeypatch.setattr(fa.os, "lstat", swapping_lstat)
    # The final-path check runs on the handle really opened: that is where
    # the second handle must not be opened, so it is exercised as it is.
    with pytest.raises(FileAccessError) as info:
        access.read_text("README.md")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED


def test_the_size_read_from_the_handle_is_enforced(root, monkeypatch):
    """A small file that grew after the pre-check is refused, not read."""
    _write(root / "small.txt", b"ok\n")
    access = ProjectFileAccess(str(root), max_file_bytes=1024)
    known = os.lstat(access.resolve("small.txt"))
    grown = _same(known, st_size=4096)
    monkeypatch.setattr(access, "_verify_opened",
                        lambda path, descriptor, opened, display:
                        int(grown.st_size))
    with pytest.raises(FileAccessError) as info:
        access.read_text("small.txt")
    assert _code(info.value) == fa.CODE_FILE_TOO_LARGE


# ----------------------------------------------------------------------
# Final correction: the handle is what is verified, identity that cannot
# be checked is a refusal, the walk stays inside its budget, and the
# shared character budget is exact
# ----------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="the final-path check is Windows")
def test_the_final_path_is_asked_of_the_opened_handle(root, monkeypatch):
    """The handle being read is what the kernel is asked about.

    A second ``CreateFileW`` of the path is forbidden — it can describe a
    different object than the one read. The check is therefore observed on
    the real handle: exactly one open happens (the read's), its final path
    is inside the project, and the answering function never opens anything.
    """
    access = ProjectFileAccess(str(root))
    real = access.resolve("README.md")
    original_open = os.open
    opened = []

    def watching_open(path, flags, *args, **kwargs):
        descriptor = original_open(path, flags, *args, **kwargs)
        if os.fspath(path) == os.fspath(real):
            opened.append(descriptor)
        return descriptor

    monkeypatch.setattr(fa.os, "open", watching_open)
    asked = []
    finals = []
    original_final = fa._handle_final_path

    def answering(descriptor):
        asked.append(descriptor)
        # Asked while the read still holds the handle, as production does.
        finals.append(original_final(descriptor))
        return finals[-1]

    monkeypatch.setattr(fa, "_handle_final_path", answering)
    raw, size = access._read_bytes(real, "README.md")

    assert raw.replace(b"\r\n", b"\n") == b"hello\nworld\n"
    assert size == len(raw)
    assert len(opened) == 1                      # the read's own open
    assert asked == opened                       # the same descriptor
    assert finals[0] is not None and access._inside_root(finals[0])


def test_identity_that_cannot_be_verified_is_a_refusal(root):
    """Zero or missing dev/ino is "unknown", never "same".

    A filesystem that reports no identity would otherwise let a race in
    every file: the check must say it could not verify, and the caller must
    refuse rather than treat that as a pass.
    """
    known = os.lstat(ProjectFileAccess(str(root)).resolve("README.md"))
    same_zero_inode = (_same(known, st_ino=0), known)
    same_zero_device = (known, _same(known, st_dev=0))
    both_zero = (_same(known, st_ino=0), _same(known, st_dev=0))
    for opened, current in (same_zero_inode, same_zero_device, both_zero):
        assert fa._same_identity(opened, current) is False


def test_a_read_with_unverifiable_identity_is_refused(root, monkeypatch):
    """Through the read path: no identity means no read, with the stable
    replacement code (the same one a detected swap uses)."""
    access = ProjectFileAccess(str(root))
    original_lstat = os.lstat

    def no_identity(path, *args, **kwargs):
        stats = original_lstat(path, *args, **kwargs)
        if os.fspath(path).lower().endswith("readme.md"):
            return _same(stats, st_ino=0, st_dev=0)
        return stats

    monkeypatch.setattr(fa.os, "lstat", no_identity)
    with pytest.raises(FileAccessError) as info:
        access.read_text("README.md")
    assert _code(info.value) == fa.CODE_SYMLINK_REJECTED


# ----------------------------------------------------------------------
# Budgets count what was traversed (F2 correction)
# ----------------------------------------------------------------------
def test_skipped_candidates_count_toward_the_file_budget(root):
    """Non-text and binary files the walk reaches count, not only reads."""
    for index in range(5):
        _write(root / f"blob{index}.bin", b"\x00binary needle")
    access = ProjectFileAccess(str(root), max_search_files=2)
    result = access.search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is True and result.truncated_reason == "files"
    # The walk reached exactly the budget, whatever the files turned out to
    # be: one .md (read) and one .bin (skipped), nothing beyond them.
    assert result.files_searched + result.files_skipped == 2
    assert result.files_skipped == 1 and not any(
        hit.path.endswith(".bin") for hit in result.hits)


def test_definition_lookup_uses_its_own_file_budget(root):
    for index in range(5):
        _write(root / f"m{index}.py", f"def found_one_{index}():\n    pass\n")
    access = ProjectFileAccess(str(root), max_definition_files=2,
                               max_search_files=5000)
    result = access.find_definitions("found_one_0")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is True and result.truncated_reason == "files"
    # Two source files traversed, then the definition budget stops the walk.
    assert result.files_searched == 2


def test_definition_budget_is_independent_of_the_search_budget(root):
    _write(root / "only.py", "def kept():\n    pass\n")
    access = ProjectFileAccess(str(root), max_definition_files=0)
    result = access.find_definitions("kept")
    assert result.hits == ()
    assert result.truncated_reason == "files"


def test_time_budget_covers_directory_scanning(root):
    """A clock that never advances must still let the tree be searched:
    the walk must not be cut by elapsed time it did not observe."""
    _write(root / "pkg" / "deep.py", "onlyneedlehere\n")
    access = ProjectFileAccess(str(root), clock=lambda: 7.0)
    result = access.search("onlyneedlehere")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert [hit.path for hit in result.hits] == ["pkg/deep.py"]
    assert result.truncated is False


def test_time_budget_stops_the_walk_inside_a_large_directory(root):
    for index in range(30):
        _write(root / "many" / f"f{index:03d}.txt", "needle\n")
        _write(root / "many" / f"g{index:03d}.py", "needle\n")
    # Search starts at 0; the walk's first clock check already sees 100.
    ticks = iter([0.0] + [100.0] * 400)
    access = ProjectFileAccess(str(root), max_search_seconds=1.0,
                               clock=lambda: next(ticks, 100.0))
    result = access.search("needle")
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0


def test_a_budget_crossed_during_the_walk_stops_it(tmp_path):
    """The clock is read inside the walk: time spent scanning a directory
    counts, so a budget crossed between files ends the search at once."""
    project = tmp_path / "proj2"
    for name in ("a.txt", "b.txt", "c.txt"):
        _write(project / name, "needle\n")

    class _Clock:
        """Readings 1, 3, 5 are inside the budget; 2, 4, 6 are outside.

        The walk checks its deadline several times per directory, so a
        budget crossed *mid-directory* lands on one of the even readings.
        """

        def __init__(self):
            self.reads = 0

        def __call__(self):
            self.reads += 1
            return 0.0 if self.reads % 2 else 5.0

    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0


_REAL_SCANDIR = os.scandir


def _guarded_scandir(counter):
    """``os.scandir`` whose iterator reports how many entries it produced.

    Lets a test decide when the budget runs out *exactly* — after the Nth
    entry is pulled — instead of guessing how often the clock is read.
    """

    class _Counted:
        def __init__(self, scanned):
            self._scanned = scanned

        def __iter__(self):
            return self

        def __next__(self):
            entry = next(self._scanned)
            counter["entries"] += 1
            return entry

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return self._scanned.__exit__(*exc)

        def close(self):
            return self._scanned.close()

    return lambda directory, **kwargs: _Counted(
        _REAL_SCANDIR(directory, **kwargs))


def test_the_directory_is_enumerated_lazily_under_the_clock(tmp_path,
                                                            monkeypatch):
    """Scandir is never drained into one list up front.

    Materialising a whole directory is a window in which the clock is not
    read and the budget can pass unnoticed. The walk must pull one entry
    at a time: a budget that runs out while the directory is being
    enumerated stops the walk before its files are handed over.
    """
    project = tmp_path / "only_lazy"
    for name in ("a.py", "b.py", "c.py", "d.py"):
        _write(project / name, "needle\n")
    counter = {"entries": 0}

    class _Clock:
        def __call__(self):
            # The budget is crossed as the third entry is pulled, so the
            # fourth is never produced — a drained directory would have
            # yielded all four files to the search.
            return 100.0 if counter["entries"] >= 3 else 0.0

    monkeypatch.setattr(fa.os, "scandir", _guarded_scandir(counter))
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
    if result.walk_refused:
        _assert_walk_refused(result)
        return
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0
    assert counter["entries"] < 8          # the directory was not drained


def test_the_sort_of_a_directory_is_inside_the_budget(tmp_path, monkeypatch):
    """The clock is checked *during* a directory's ordering, not only around it.

    A key function is called by the running ``list.sort``; the clock below
    stays quiet through the enumeration and flips on the 20th key call —
    i.e. while the sort is executing. A walk that only checked before and
    after the sort could not be interrupted there and would hand the files
    over; this one stops and searches nothing.
    """
    project = tmp_path / "only_sorted"
    for index in range(40):
        _write(project / f"f{index:03d}.py", "needle\n")
    enumerating = {"done": False}
    key_calls = {"count": 0}
    original_key = fa._file_key

    def counting_key(pair):
        if enumerating["done"]:
            key_calls["count"] += 1
        return original_key(pair)

    class _Clock:
        def __call__(self):
            # Quiet while the directory is scanned (the guarded scandir
            # reports when it is done), then spent once the sort has made
            # real progress — inside sort(), not before it.
            if not enumerating["done"]:
                return 0.0
            return 100.0 if key_calls["count"] >= 20 else 0.0

    def guarded_scandir(directory):
        counted = _guarded_scandir({"entries": 0})(directory)
        inner = counted._scanned

        class _Enumerated:
            def __iter__(self):
                return self

            def __next__(self):
                try:
                    return next(inner)
                except StopIteration:
                    enumerating["done"] = True
                    raise

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return inner.__exit__(*exc)

            def close(self):
                return inner.close()

        return _Enumerated()

    monkeypatch.setattr(fa.os, "scandir", guarded_scandir)
    monkeypatch.setattr(fa, "_file_key", counting_key)
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
    if not fa._descriptor_enumeration_supported():
        _assert_walk_refused(result)
        return
    assert key_calls["count"] >= 20         # the sort did run, then was cut
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0


def test_the_directory_ordering_inside_the_budget_is_interrupted(
        tmp_path, monkeypatch):
    """The same for directories: their ordering is also cut short.

    A root with 40 subdirectories keeps the walk busy ordering directories
    after its files are handed over; the clock flips on the 20th key call
    of the directory sort, so the subdirectories are never entered.
    """
    project = tmp_path / "only_dirs"
    project.mkdir()
    for index in range(40):
        (project / f"d{index:03d}").mkdir()
        _write(project / f"d{index:03d}" / "deep.py", "needle\n")
    enumerating = {"done": False}
    key_calls = {"count": 0}
    original_key = fa._directory_key

    def counting_key(path):
        if enumerating["done"]:
            key_calls["count"] += 1
        return original_key(path)

    class _Clock:
        def __call__(self):
            if not enumerating["done"]:
                return 0.0
            return 100.0 if key_calls["count"] >= 20 else 0.0

    def guarded_scandir(directory, **kwargs):
        inner = _REAL_SCANDIR(directory, **kwargs)

        class _Enumerated:
            def __iter__(self):
                return self

            def __next__(self):
                try:
                    return next(inner)
                except StopIteration:
                    enumerating["done"] = True
                    raise

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return inner.__exit__(*exc)

            def close(self):
                return inner.close()

        return _Enumerated()

    monkeypatch.setattr(fa.os, "scandir", guarded_scandir)
    monkeypatch.setattr(fa, "_directory_key", counting_key)
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
    if not fa._descriptor_enumeration_supported():
        _assert_walk_refused(result)
        return
    assert key_calls["count"] >= 20
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0


def test_a_directory_over_one_chunk_is_ordered_as_one_list(tmp_path):
    """More entries than one bounded chunk: the merge restores the order.

    The ordering is cut into chunks and merged back; the result must be
    exactly the stable, case-insensitive path order the walk promises —
    chunk boundaries (including an odd last chunk) are not observable.
    """
    project = tmp_path / "big_order"
    names = [f"F{index:04d}.py" for index in range(40)]
    names += [f"g{index:04d}.py" for index in range(505)]
    for name in names:
        _write(project / name, "needle\n")
    assert len(names) == fa._SORT_CHUNK + 33      # 2 chunks, last one short
    access = ProjectFileAccess(str(project))
    first = [rel for rel, _ in access._walk_files(access._clock())]
    second = [rel for rel, _ in access._walk_files(access._clock())]
    assert first == second
    if not fa._descriptor_enumeration_supported():
        assert first == []                   # a refused walk yields nothing
        return
    assert first == sorted(names, key=str.lower)


def test_a_merge_tail_also_obeys_the_budget(tmp_path, monkeypatch):
    """An appended tail is cut into segments with a clock check between them.

    Two runs of equal length merge until both are exhausted, so the clock
    stays quiet through the comparison — it flips only on the second
    ``extend`` of a tail's right-hand slice, a segment that is appended
    *after* the run it completes. With one unbounded ``extend`` that
    second append never happens and nothing could interrupt it.
    """
    project = tmp_path / "only_tail"
    for index in range(fa._SORT_CHUNK + 40):
        _write(project / f"f{index:04d}.py", "needle\n")
    state = {"extended": 0, "crossed": False}
    original = fa.ProjectFileAccess._append_tail

    def counting(self, result, source, start, deadline):
        crossed = original(self, result, source, start, deadline)
        state["extended"] += 1
        if state["extended"] == 2:
            state["crossed"] = True
        return crossed

    class _Clock:
        def __call__(self):
            return 100.0 if state["crossed"] else 0.0

    monkeypatch.setattr(fa.ProjectFileAccess, "_append_tail", counting)
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               max_search_hits=10_000, clock=_Clock())
    result = access.search("needle")
    if not fa._descriptor_enumeration_supported():
        _assert_walk_refused(result)
        return
    assert state["extended"] >= 2            # tails were appended, not skipped
    assert result.truncated is True and result.truncated_reason == "time"
    assert result.files_searched == 0


def test_no_candidate_is_pulled_after_the_file_budget_is_spent(
        tmp_path, monkeypatch):
    """The file budget stops the walk before another entry is pulled.

    With ``max_search_files=1`` exactly one candidate may be taken from
    the walk; the next one is never asked for (and the truncation reason
    names the file budget, not time or a finished walk).
    """
    project = tmp_path / "only_budget"
    for name in ("a.py", "b.py", "c.py"):
        _write(project / name, "needle\n")
    counter = {"entries": 0}
    monkeypatch.setattr(fa.os, "scandir", _guarded_scandir(counter))
    access = ProjectFileAccess(str(project), max_search_seconds=10.0,
                               max_search_files=1)
    result = access.search("needle")
    if result.walk_refused:
        # Nothing was ever pulled: there is no budget to cross.
        _assert_walk_refused(result)
        assert counter["entries"] == 0
        return
    assert result.truncated is True and result.truncated_reason == "files"
    assert result.files_searched == 1
    assert counter["entries"] == 3          # the directory itself, no more


# ----------------------------------------------------------------------
# Read-only guarantees and consistency with the scanner
# ----------------------------------------------------------------------
def test_nothing_is_written(root, monkeypatch):
    access = ProjectFileAccess(str(root))
    before = {path.relative_to(root).as_posix(): path.stat().st_mtime_ns
              for path in root.rglob("*")}

    original = open

    def forbidden(*args, **kwargs):
        mode = args[1] if len(args) > 1 else kwargs.get("mode", "r")
        if "w" in mode or "a" in mode or "+" in mode:
            raise AssertionError("a file was opened for writing")
        return original(*args, **kwargs)

    access.read_text("main.py")
    access.search("main")
    access.find_definitions("Entry")
    if fa._descriptor_enumeration_supported():
        access.list_dir("")
    monkeypatch.setattr("builtins.open", forbidden)
    access.read_text("main.py")
    access.search("main")
    monkeypatch.undo()
    after = {path.relative_to(root).as_posix(): path.stat().st_mtime_ns
             for path in root.rglob("*")}
    assert before == after


def test_access_rules_are_not_the_scanners_list():
    # P1.4-B-β follow-up: the scanner learned build-output names of its
    # own; the assistant's rules stay as they were. Keeping the two lists
    # distinct is the point, so they are compared, not shared.
    assert fa.DEFAULT_IGNORE_DIRS is not SCANNER_RULES
    assert tuple(fa.DEFAULT_IGNORE_DIRS) == tuple(SCANNER_RULES)
    assert SCAN_IGNORE_DIRS == SCANNER_RULES + SCANNER_EXTRA_IGNORE_DIRS


# ----------------------------------------------------------------------
# P1-1: descriptor-anchored traversal, and the race it closes
#
# On unix a directory in the middle of the path can be replaced by a
# symbolic link after the path has been checked: the open then lands in
# the link's target, and a second ``lstat`` of the same path lands there
# too, so their device/inode agree while both are outside the project.
# The traversal below opens every component relative to its parent's
# descriptor with ``O_NOFOLLOW``, so that replacement is refused at the
# component itself. These tests exercise that path even on a test host
# that has no ``dir_fd`` support (Windows), by supplying a pretend
# descriptor-relative platform and recording the component names.
# ----------------------------------------------------------------------
_UNIX_ONLY = ("dir_fd / O_NOFOLLOW are unix-only: a test that really "
              "replaces an intermediate directory between the check and "
              "the open runs only where symbolic links can be used this way")


def _make_symlink(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are not available on this filesystem")


def test_roots_components_are_opened_relative_to_their_parent(root):
    """What the traversal opens is a name, one step at a time.

    The real ``os.open`` is only ever asked for a single component with
    ``dir_fd`` (or, on Windows, the one root by name): never for a full
    path below the root. The recording is done around the real calls, so
    this asserts the code under test, not a stand-in for it.
    """
    real_open = os.open
    calls = []

    def recording(path, flags, *args, **kwargs):
        calls.append((os.fspath(path) if not isinstance(path, int) else path,
                      kwargs.get("dir_fd")))
        return real_open(path, flags, *args, **kwargs)

    if fa._descriptor_relative_supported():
        # The real calls take dir_fd here: record the ones the code makes.
        real_open, real_stat = os.open, os.stat
        recorded = []

        def recording(path, flags, *args, **kwargs):
            parent = kwargs.get("dir_fd")
            recorded.append((os.fspath(path), parent))
            return real_open(path, flags, *args, **kwargs)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(fa.os, "open", recording)
            result = ProjectFileAccess(str(root)).read_text("pkg/mod.py")
        calls = recorded
    else:
        # No dir_fd on this host: the pretend platform records instead.
        platform = _pretend_descriptor_platform(root)
        platform.install()
        try:
            result = ProjectFileAccess(str(root)).read_text("pkg/mod.py")
            calls = list(platform.opens)
        finally:
            platform.undo()
    assert result.content == "VALUE = 'needle'\n"
    if fa._descriptor_relative_supported():
        opens = [name for name, parent in calls if parent is not None]
        assert "pkg" in opens and "mod.py" in opens
        assert all("/" not in name and "\\" not in name for name in opens)


def test_a_directory_swapped_for_a_link_after_the_check_is_refused(
        root, tmp_path):
    """The P1-1 race, forced at the exact instant.

    ``mid`` is a real directory when the path checks run; the first
    descriptor-relative open of ``mid`` is replaced, at that call, by a
    symbolic link to a directory outside the project. A traversal that
    opened the full path would read ``outside/secret.py`` — the path
    lookup after the open would agree with the open. The anchored one
    opens ``mid`` with ``O_NOFOLLOW`` relative to the root's descriptor
    and gets ``ELOOP``: the secret is never opened, for a read, a search
    or a listing.
    """
    outside = tmp_path / "outside"
    _write(outside / "secret.py", "TOP-SECRET\n")
    state = {"fired": False, "real_swap": True}
    if os.name == "nt":
        # Most Windows accounts cannot create a symbolic link (no
        # SeCreateSymbolicLinkPrivilege). The race is then forced on the
        # object instead: when the traversal opens ``mid`` — after the path
        # checks, before the open — the name it was given now names a link,
        # so the open answers as the kernel does for one (ELOOP) and
        # ``mid`` is left as a name leading outside the project.
        state["real_swap"] = False

    # The directory exists for the path checks whichever way the swap is
    # forced; the open that follows is the one the hook intercepts.
    _write(root / "mid" / "deep.py", "inside\n")

    def swap() -> None:
        saved = tmp_path / "mid-saved"
        if state["fired"]:
            return
        if not state["real_swap"]:
            (root / "mid").rename(saved)
            try:
                (root / "mid").symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                pass
            state["fired"] = True
            # Python maps the errno through the host's error table; the
            # module recognises both the unix and the Windows spelling.
            raise OSError(fa.errno.ELOOP, "symbolic link",
                          str(root / "mid"))
        (root / "mid").rename(saved)
        try:
            (root / "mid").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            return
        state["fired"] = True

    platform = _pretend_descriptor_platform(root)
    platform.before_component = swap
    platform.install()
    try:
        access = ProjectFileAccess(str(root))
        with pytest.raises(FileAccessError) as info:
            access.read_text("mid/deep.py")
        assert _code(info.value) in (fa.CODE_SYMLINK_REJECTED,
                                     fa.CODE_PATH_NOT_FOUND,
                                     fa.CODE_FILE_UNREADABLE)
        assert state["fired"] is True

        # A search and a listing see the link only as a non-directory and
        # never descend into it. (On Windows without the swap privilege the
        # raise above stands in for the link; the walk itself opens ``mid``
        # without it and would name an ordinary directory here.)
        if state["real_swap"]:
            hits = access.search("TOP-SECRET").hits
            assert all("secret" not in hit.path for hit in hits)
            listing = access.list_dir("")
            assert all(entry.name != "mid" for entry in listing.entries)
            assert not any("secret" in entry.name
                           for entry in listing.entries)
    finally:
        platform.undo()


def test_a_platform_without_descriptor_opens_fails_closed(root, monkeypatch):
    """No ``dir_fd`` / ``O_NOFOLLOW``: refuse, never read by plain path."""
    if os.name == "nt":
        # Windows reads through the verified handle instead; it has no
        # descriptor route at all and must not be described as having one.
        assert ProjectFileAccess(str(root))._anchored is False
        return
    monkeypatch.setattr(fa.os, "supports_dir_fd", set())
    monkeypatch.setattr(fa.os, "supports_fd", set())
    monkeypatch.setattr(fa.os, "O_NOFOLLOW", 0)
    monkeypatch.setattr(fa.os, "O_DIRECTORY", 0)
    access = ProjectFileAccess(str(root))
    assert access._anchored is False
    with pytest.raises(FileAccessError) as info:
        access.read_text("main.py")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    assert access.search("VALUE").truncated is True


# ----------------------------------------------------------------------
# P1-1 follow-up: the Windows listing is proven by the opened handle, a
# root whose parent was swapped cannot anchor, and no descriptor leaks
# ----------------------------------------------------------------------
@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_a_directory_swapped_for_a_junction_is_not_listed(root, tmp_path):
    """A junction put where a directory was: the listing refuses it.

    The path checks catch the junction itself (any link component is
    refused). On a host that can enumerate a descriptor the root listing
    never shows the name; on Windows the listing is refused whole, for the
    platform reason, so that refusal is what is asserted there.
    """
    outside = tmp_path / "outside_dir"
    _write(outside / "secret.py", "TOP-SECRET\n")
    _write(root / "mid" / "deep.py", "inside\n")
    # Replace ``mid`` with a junction to the outside directory after the
    # path checks would have passed on the real directory.
    saved = tmp_path / "mid-saved"
    (root / "mid").rename(saved)
    _make_junction(root / "mid", outside)
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.list_dir("mid")
    assert _code(info.value) in (fa.CODE_SYMLINK_REJECTED,
                                 fa.CODE_PATH_NOT_FOUND,
                                 fa.CODE_PROJECT_ROOT_UNAVAILABLE)
    if fa._descriptor_enumeration_supported():
        assert all(entry.name != "mid"
                   for entry in access.list_dir("").entries)
    else:
        with pytest.raises(FileAccessError) as info:
            access.list_dir("")
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    assert all("secret" not in hit.path
               for hit in access.search("TOP-SECRET").hits)


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_a_walk_directory_swapped_for_a_junction_is_not_enumerated(root,
                                                                   tmp_path):
    """The same swap behind the walk: the handle proof gates the walk too."""
    outside = tmp_path / "outside_dir"
    _write(outside / "secret.py", "TOP-SECRET\n")
    _write(root / "mid" / "deep.py", "inside\n")
    saved = tmp_path / "mid-saved"
    (root / "mid").rename(saved)
    _make_junction(root / "mid", outside)
    access = ProjectFileAccess(str(root))
    # The walk's own enumeration of the root must skip or refuse the
    # swapped child; nothing from the junction is ever read.
    result = access.search("TOP-SECRET")
    assert all(hit.path != "secret.py" for hit in result.hits)
    if result.walk_refused:
        # Windows refuses the walk whole, so *nothing* is enumerated —
        # including the junction. The inside files are not lost: a known
        # path is still read, and the listing still shows them.
        _assert_walk_refused(result)
        read = access.read_text("pkg/mod.py")
        assert read.content.strip() == "VALUE = 'needle'"
        return
    # And the walk does not die mid-way: a real file next to it is found.
    assert any(hit.path == "pkg/mod.py"
               for hit in access.search("VALUE").hits)


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_the_windows_listing_refuses_instead_of_enumerating_by_name(
        root, monkeypatch):
    """P1-1 (listing): Windows cannot enumerate a proven directory.

    The attack the old route could not stop: the directory handle is
    opened and proven, then the name is pointed at an outside junction for
    exactly the listing and restored before the post-check, so the re-check
    compares against the restored directory and passes. No post-hoc
    comparison proves what the listing yielded, so ``list_dir`` refuses
    before it enumerates at all. The by-name ``scandir`` is watched: it
    must never be called.
    """
    access = ProjectFileAccess(str(root))
    enumerated = []
    real_scandir = os.scandir

    def watching(path="."):
        enumerated.append(path)
        return real_scandir(path)

    monkeypatch.setattr(fa.os, "scandir", watching)
    for relative in ("", "pkg"):
        with pytest.raises(FileAccessError) as info:
            access.list_dir(relative)
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    assert enumerated == [], "the listing enumerated a directory by name"
    assert not hasattr(fa, "_verified_directory_descriptor"),         "the by-name listing route must be gone, not just unused"
    # The refusal is not the read route: a read of a known path still works.
    assert access.read_text("main.py").content != ""


def test_the_windows_walk_refuses_instead_of_enumerating_by_name(tmp_path,
                                                                 monkeypatch):
    """P1-1 (walk): Windows cannot enumerate a proven directory.

    The attack the old route could not stop: the directory handle is
    opened and proven, then the name is pointed at an outside junction for
    exactly the enumeration and restored before the post-check, so the
    re-check compares against the restored directory and passes. This is
    not a window to narrow — no post-hoc comparison proves what the
    enumeration yielded — so the walk refuses before it enumerates at all.
    The by-name listing is watched: it must never be called.
    """
    if os.name != "nt":
        pytest.skip("the Windows walk route is exercised on Windows")
    project = tmp_path / "walkproj"
    _write(project / "pkg" / "mod.py", "VALUE = 1\n")
    access = ProjectFileAccess(str(project))
    enumerated = []
    real_scandir = os.scandir

    def watching(path="."):
        enumerated.append(path)
        return real_scandir(path)

    monkeypatch.setattr(fa.os, "scandir", watching)
    result = access.search("VALUE")
    assert enumerated == [], "the walk enumerated a directory by name"
    assert result.hits == ()
    assert result.files_searched == 0
    assert result.walk_refused is True
    assert result.truncated is True
    assert result.truncated_reason == "walk_unavailable"
    # The refusal is not the read route: a read of a known path still works.
    assert access.read_text("pkg/mod.py").content == "VALUE = 1\n"


def test_definition_lookup_refuses_an_unprovable_walk(tmp_path):
    """``find_definitions`` walks too, so it refuses rather than empty."""
    if os.name != "nt":
        pytest.skip("the Windows walk route is exercised on Windows")
    project = tmp_path / "walkproj"
    _write(project / "pkg" / "mod.py", "def target():\n    pass\n")
    access = ProjectFileAccess(str(project))
    result = access.find_definitions("target")
    assert result.hits == ()
    assert result.walk_refused is True
    assert result.truncated_reason == "walk_unavailable"


def test_collect_records_the_refused_walk_per_keyword(tmp_path):
    """A refused walk is a stable error per request, never "no hits"."""
    if os.name != "nt":
        pytest.skip("the Windows walk route is exercised on Windows")
    project = tmp_path / "walkproj"
    _write(project / "pkg" / "mod.py", "VALUE = 1\n")
    access = ProjectFileAccess(str(project))
    materials = access.collect(keywords=["VALUE"])
    assert [error.code for error in materials.errors] == [
        fa.CODE_PROJECT_ROOT_UNAVAILABLE]
    assert materials.errors[0].request == "VALUE"
    assert materials.searches == ()
    assert materials.truncated is True


def test_the_windows_listing_refuses_the_swap_after_the_handle_is_proven(
        tmp_path):
    """P1-1: the exact by-name listing route ``list_dir`` used to take.

    The listing has no descriptor to enumerate on Windows, so it took the
    directory *by name* and compared identities afterwards. Replayed here
    step by step on the real kernel: the project's directory is moved
    aside and a real junction to an outside tree is put at its name, then
    the listing is taken by name — it yields the outside file. A
    post-enumeration comparison can only compare identities, and the
    listing it is asked to vouch for never went through the handle, so its
    verdict says nothing about the entries.

    Real kernel: the rename, the junction and the ``scandir`` of it. The
    access itself is not mocked; its refusal is the contract under test.
    """
    if os.name != "nt":
        pytest.skip("the Windows listing route is exercised on Windows")
    project = tmp_path / "raceproj"
    _write(project / "pkg" / "mod.py", "VALUE = 1\n")
    outside = tmp_path / "outside_listing"
    _write(outside / "secret.py", "TOP-SECRET\n")
    saved = tmp_path / "pkg-saved"
    access = ProjectFileAccess(str(project))
    # The state the old route verified before taking the name: a handle
    # on the project's own directory, proven inside the root.
    handle = fa._open_directory_handle if hasattr(
        fa, "_open_directory_handle") else None
    (project / "pkg").rename(saved)
    _make_junction(project / "pkg", outside)
    enumerated = {entry.name for entry in os.scandir(project / "pkg")}
    assert "secret.py" in enumerated      # the swap: the listing leaks it
    # The access does not take that name at all: the junction the name
    # now is fails the path checks (``symlink_rejected``), and on a
    # platform that cannot enumerate a descriptor a listing is refused
    # whole even when the name is an ordinary directory.
    with pytest.raises(FileAccessError) as info:
        access.list_dir("pkg")
    assert _code(info.value) in (fa.CODE_PROJECT_ROOT_UNAVAILABLE,
                                 fa.CODE_SYMLINK_REJECTED)
    assert handle is None, "the by-name listing route is still in the module"


def test_the_windows_walk_refuses_the_swap_after_a_by_name_enumeration(
        tmp_path):
    """P1-1: the by-name walk enumeration, replayed on the real kernel.

    The walk's enumeration had the same shape as the listing's: prove a
    directory handle, then enumerate the *name*. Once the name is an
    outside junction the enumeration yields outside files, and no check
    made afterwards can attribute them to the proven handle. The walk
    therefore refuses before enumerating; the enumeration that *would*
    have leaked is replayed here so the test fails if that route returns.

    Real kernel: the rename, the junction and the ``scandir`` of it.
    """
    if os.name != "nt":
        pytest.skip("the Windows walk route is exercised on Windows")
    project = tmp_path / "raceproj"
    _write(project / "pkg" / "mod.py", "VALUE = 1\n")
    outside = tmp_path / "outside_walk"
    _write(outside / "secret.py", "TOP-SECRET\n")
    saved = tmp_path / "pkg-saved"
    access = ProjectFileAccess(str(project))
    (project / "pkg").rename(saved)
    _make_junction(project / "pkg", outside)
    enumerated = {entry.name for entry in os.scandir(project / "pkg")}
    assert "secret.py" in enumerated
    result = access.search("VALUE")
    assert all(hit.path != "secret.py" for hit in result.hits)
    _assert_walk_refused(result)


def test_a_refused_walk_is_not_claimed_on_a_host_that_can_enumerate(
        root, monkeypatch):
    """The refusal follows the capability, not the platform's name."""
    if not fa._descriptor_relative_supported():
        pytest.skip("needs a host whose walk can run, to leave it intact")
    monkeypatch.setattr(fa, "_descriptor_enumeration_supported",
                        lambda: False)
    result = ProjectFileAccess(str(root)).search("needle")
    assert result.walk_refused is True
    assert result.hits == ()
    monkeypatch.undo()
    assert ProjectFileAccess(str(root)).search("needle").walk_refused is False


def test_the_windows_walk_enumeration_refuses_before_opening_anything(
        root, monkeypatch):
    """``_verified_directory_entries`` refuses whatever the directory is.

    There is no directory for which the walk's by-name enumeration is
    proven, so the helper refuses before opening anything — the swap it
    would protect against happens after the open, not before it. The
    by-name ``scandir`` must not be reached either.
    """
    if os.name != "nt":
        pytest.skip("the Windows walk route is exercised on Windows")
    enumerated = []
    real_scandir = os.scandir
    monkeypatch.setattr(fa.os, "scandir",
                        lambda path=".": enumerated.append(path)
                        or real_scandir(path))
    with pytest.raises(fa.FileAccessError) as info:
        fa._verified_directory_entries(root, root / "pkg",
                                       fa.case_insensitive_fs(root))
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    assert enumerated == []


def test_the_by_name_enumeration_route_is_gone(root):
    """P1-1: the helpers that took a listing by name are deleted.

    ``_directory_still_verified`` and friends existed to vouch for a
    by-name ``scandir`` after it ran. No comparison made after a listing
    can attribute the yielded entries to the directory that was proven, so
    the helpers are not kept "just in case": a listing must come from a
    descriptor, or be refused.
    """
    for gone in ("_directory_still_verified", "_listing_verified",
                 "_verified_directory_descriptor", "_open_directory_handle"):
        assert not hasattr(fa, gone), (
            f"the by-name listing proof {gone} is still present")


def test_file_closes_the_descriptor_when_the_verification_raises(root,
                                                                monkeypatch):
    """``_RootHandle.file``: an exception after the open closes it."""
    platform = _pretend_descriptor_platform(root)
    platform.install()
    handle = None
    try:
        handle = fa._RootHandle(platform.root,
                                ProjectFileAccess(str(root))._root_identity)
        handle.trusted = True
        real_fstat = fa.os.fstat
        opened = []

        def watching(descriptor):
            if descriptor in platform.table and descriptor != platform.ROOT:
                opened.append(descriptor)
                raise OSError("the opened file cannot be inspected")
            return real_fstat(descriptor)

        monkeypatch.setattr(fa.os, "fstat", watching)
        with pytest.raises(OSError):
            handle.file("pkg", "mod.py")
        assert opened, "the file was opened before the verification"
        # Nothing opened by this call is left in the table.
        assert all(fd not in platform.table for fd in opened)
    finally:
        if handle is not None:
            handle.close()
        platform.undo()


def test_file_closes_the_descriptor_of_a_non_regular_file(root):
    """A directory opened where a file was expected is closed as well."""
    platform = _pretend_descriptor_platform(root)
    platform.install()
    handle = None
    try:
        platform._os.dup = lambda descriptor: descriptor
        handle = fa._RootHandle(platform.root,
                                ProjectFileAccess(str(root))._root_identity)
        handle.trusted = True
        before = set(platform.table)
        with pytest.raises(IsADirectoryError):
            handle.file("pkg")
        # Only the handle's own root descriptor remains.
        assert set(platform.table) <= before | {platform.ROOT}
    finally:
        if handle is not None:
            handle.close()
        platform.undo()


def test_listdir_closes_the_descriptor_when_scandir_cannot_be_created(
        root, monkeypatch):
    """``_RootHandle.listdir``: a failing ``os.scandir`` leaks nothing.

    ``os.scandir`` takes the directory descriptor over when it succeeds;
    when its *creation* fails it never received it, and the descriptor
    must be closed by the handle itself, not left open.
    """
    # The handle must be trusted for the listing to be attempted; on the
    # pretend platform its root descriptor is proven directly.
    platform = _pretend_descriptor_platform(root)
    platform.install()
    try:
        handle = fa._RootHandle(platform.root,
                                ProjectFileAccess(str(root))._root_identity)
        handle.trusted = True
        monkeypatch.setattr(fa, "_descriptor_relative_supported",
                            lambda: True)

        def refusing(descriptor):
            raise OSError("the iterator could not be created")

        monkeypatch.setattr(fa.os, "scandir", refusing)
        with pytest.raises(OSError):
            handle.listdir("pkg")
        # The descriptor handed to the failing scandir was closed again:
        # an open one would still be in the table.
        assert handle.descriptor is not None
        assert all(fd != 201 for fd in platform.table)
    finally:
        handle.close()
        platform.undo()


def test_the_root_handle_never_trusts_a_root_without_a_known_identity(root):
    """No pinned identity, no Windows final path: the root is not trusted.

    On a host whose descriptor cannot be asked for a path, the only
    evidence left is the identity pinned at construction. Without it the
    descriptor is discarded before anything is inspected, so a root that
    was swapped for another directory is never anchored.
    """
    saved = (os.open, fa._handle_final_path)
    os.open = lambda path, flags, *args, **kwargs: 4242
    fa._handle_final_path = lambda descriptor: None
    try:
        handle = fa._RootHandle(root, None)
        assert handle.trusted is False
        assert handle.descriptor is None
        with pytest.raises(FileAccessError) as info:
            handle.directory()
        assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    finally:
        os.open, fa._handle_final_path = saved


@pytest.mark.skipif(os.name == "nt",
                    reason="the identity check is the unix proof route")
def test_a_root_swapped_after_construction_is_not_trusted(tmp_path):
    """The whole project root replaced after construction: not trusted.

    The root itself is moved aside and a *different* directory is renamed
    into its name — not a child of the root (replacing ``pkg`` would only
    change a path below a root that is still the one built on). The access
    pinned the old directory's identity, so the name now names another
    object: ``root_available`` is false, the handle opened on the name is
    not trusted, and every route refuses instead of serving the
    replacement's files. Real kernel, no simulation; the swap is two
    renames, which need no privilege.
    """
    base = tmp_path / "swapbase"
    project = base / "proj"
    _write(project / "pkg" / "mod.py", "VALUE = 1\n")
    # The replacement: another directory with the same layout and name,
    # holding a different file that must not be served.
    other = base / "otherproj"
    _write(other / "pkg" / "mod.py", "VALUE = 2\n")

    access = ProjectFileAccess(str(project))
    assert access.root_available() is True
    assert access.read_text("pkg/mod.py").content.strip() == "VALUE = 1"
    pinned = access._root_identity

    project.rename(base / "proj-moved")
    other.rename(project)                  # now at the root's old name

    # The swap really happened: the name is a directory, its identity is
    # the replacement's, and the old pinned identity no longer matches.
    assert project.is_dir() and not project.is_symlink()
    assert access._root_identity == pinned
    current = os.lstat(project)
    assert (int(current.st_dev), int(current.st_ino)) != pinned

    assert access.root_available() is False
    handle = fa._RootHandle(access.root, access._root_identity)
    try:
        assert handle.trusted is False
    finally:
        handle.close()
    with pytest.raises(FileAccessError) as info:
        access.read_text("pkg/mod.py")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    with pytest.raises(FileAccessError) as info:
        access.list_dir("")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    with pytest.raises(FileAccessError) as info:
        access.search("VALUE")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


@pytest.mark.skipif(os.name == "nt",
                   reason="the pre-existing intermediate symlink is a unix case")
def test_a_preexisting_unix_symlink_in_the_intermediate_directory_is_refused(
        root, tmp_path):
    """A symlink *already* at the intermediate directory: refused.

    This is **not** the TOCTOU race and must not be read as one: the
    symlink replaces ``mid`` *before* the access is constructed, so the
    path checks see a link component from the start. What it proves is
    that an intermediate link — pre-existing, or one that has fully
    settled before the call — never leads outside the project: every
    route (read, listing, search) refuses or skips it. The race in
    which the directory is swapped *between* the check and the open is
    covered by the pretend-platform test
    :func:`test_a_directory_swapped_for_a_link_after_the_check_is_refused`,
    whose swap fires at the component open itself.
    """
    outside = tmp_path / "outside_dir"
    _write(outside / "secret.py", "TOP-SECRET\n")
    _write(root / "mid" / "deep.py", "inside\n")
    (root / "mid").rename(tmp_path / "mid-saved")
    _make_symlink(root / "mid", outside)

    # The link exists before construction: this is the pre-existing case.
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.read_text("mid/deep.py")
    assert _code(info.value) in (fa.CODE_SYMLINK_REJECTED,
                                 fa.CODE_PATH_NOT_FOUND,
                                 fa.CODE_FILE_UNREADABLE)
    hits = access.search("TOP-SECRET").hits
    assert all("secret" not in hit.path for hit in hits)
    listing = access.list_dir("")
    assert all(entry.name != "mid" for entry in listing.entries)


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows-only")
def test_a_root_parent_swapped_for_a_junction_after_construction_is_refused(
        tmp_path):
    """The root's *parent* replaced after construction: the root is gone.

    ``normalise_project_path`` resolved links when the access was built, so
    at that moment the root was a plain directory. Swapping its parent for
    a junction afterwards keeps the root's own name and inode number valid
    while every full path through it now leads to another tree — where each
    opened handle's final path would still be "inside" the (moved) root and
    every containment proof would pass. The lineage of the root is checked,
    so the whole access fails closed. Real junction, real kernel.
    """
    base = tmp_path / "swapbase"
    outside = base / "outside"
    _write(outside / "proj" / "secret.py", "TOP-SECRET\n")
    parent = base / "parent"
    project = parent / "proj"
    _write(project / "ok.py", "inside\n")

    access = ProjectFileAccess(str(project))
    assert access.root_available() is True
    assert access.read_text("ok.py").content.strip() == "inside"

    (project).rename(base / "proj_moved")
    parent.rmdir()
    _make_junction(parent, outside)

    assert access.root_available() is False
    with pytest.raises(FileAccessError) as info:
        access.read_text("secret.py")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    with pytest.raises(FileAccessError):
        access.list_dir("")
    with pytest.raises(FileAccessError) as info:
        access.search("TOP-SECRET")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


@pytest.mark.skipif(os.name == "nt",
                    reason="the real race needs unix symlink semantics")
def test_a_root_parent_swapped_for_a_symlink_after_construction_is_refused(
        tmp_path):
    """The unix form of the same swap, on a real kernel.

    The root's parent becomes a symbolic link to a tree that contains a
    directory of the root's name; the root's own inode is intact, so only
    the lineage check separates the two. Every route must refuse.
    """
    base = tmp_path / "swapbase"
    outside = base / "outside"
    _write(outside / "proj" / "secret.py", "TOP-SECRET\n")
    parent = base / "parent"
    project = parent / "proj"
    _write(project / "ok.py", "inside\n")

    access = ProjectFileAccess(str(project))
    assert access.root_available() is True

    project.rename(base / "proj_moved")
    parent.rmdir()
    _make_symlink(parent, outside)

    assert access.root_available() is False
    with pytest.raises(FileAccessError) as info:
        access.read_text("secret.py")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE
    with pytest.raises(FileAccessError):
        access.list_dir("")
    with pytest.raises(FileAccessError) as info:
        access.search("TOP-SECRET")
    assert _code(info.value) == fa.CODE_PROJECT_ROOT_UNAVAILABLE


class _pretend_descriptor_platform:
    """Run the anchored traversal on a host without ``dir_fd`` (Windows).

    ``os.open`` / ``os.stat`` called with ``dir_fd`` resolve the name
    against a descriptor table by hand; an ``O_NOFOLLOW`` open of a
    symbolic link raises ``ELOOP`` exactly as the kernel would. The root
    descriptor is given the number :data:`ROOT`; the fixture's ``swap``
    hook runs just before a component is opened, which is where the race
    under test lives.
    """

    ROOT = 97

    def __init__(self, root: Path) -> None:
        self.root = root
        self.table = {self.ROOT: str(root)}
        self.stats = {self.ROOT: os.lstat(root)}
        #: real file numbers handed out by the fake ``fdopen``, mapped to
        #: the pretend descriptor they stand for.
        self.file_numbers = {}
        # ``fa.os`` is replaced on ``install``; restored on ``undo``.
        self.counter = 200
        self.opens = []
        self.before_component = None
        self._saved = (os.open, os.stat, getattr(os, "supports_dir_fd", set()),
                       getattr(os, "supports_fd", set()),
                       getattr(os, "O_NOFOLLOW", 0),
                       getattr(os, "O_DIRECTORY", 0))

    # -- installation ----------------------------------------------
    def install(self) -> None:
        # Rebind the module's ``os`` to a namespace whose ``open`` is the
        # fake, so the code under test calls it even on a host whose own
        # ``os`` has no ``dir_fd`` (the real module is left untouched).
        self._os = types.SimpleNamespace(**{
            name: getattr(os, name) for name in dir(os)
            if not name.startswith("__")})
        real_open, real_stat = self._saved[:2]
        pretend = self
        #: The fake flag bits below are ours alone; the kernel must not see
        #: them, so they are masked off before any real open.
        own_bits = 0x200000 | 0x10000

        def resolve(path, parent):
            if isinstance(path, int):
                return path
            if parent is None:
                return os.fspath(path)
            return os.path.join(pretend.table[parent], os.fspath(path))

        def fake_open(path, flags, *args, **kwargs):
            parent = kwargs.get("dir_fd")
            if parent is None and len(args) >= 2:
                parent = args[1]
            if parent is None and isinstance(path, int) \
                    and path == pretend.ROOT:
                return pretend.ROOT
            if parent is None and os.fspath(path) == str(pretend.root):
                # The one open by name the traversal is allowed to make.
                return pretend.ROOT
            if parent is None:
                return real_open(path, flags & ~own_bits
                                 | getattr(os, "O_BINARY", 0))
            full = resolve(path, parent)
            pretend.opens.append((os.fspath(path), parent))
            if pretend.before_component is not None:
                hook = pretend.before_component
                pretend.before_component = None
                hook()
                if os.path.islink(full):
                    raise OSError(errno.ELOOP, "symbolic link", str(path))
            if flags & pretend._os.O_DIRECTORY and not os.path.isdir(full):
                raise OSError(errno.ENOTDIR, "not a directory", full)
            # The component is a real directory here; the fake names it.
            # A real Windows open of a directory is refused, so the fake
            # stat stands in for it: the entry is lstat'ed and described by
            # a stat_result whose device/inode make it unique in the table.
            pretend.counter += 1
            try:
                info = os.lstat(full)
            except OSError:
                raise FileNotFoundError(errno.ENOENT, "not found", full)
            pretend.stats[pretend.counter] = info
            pretend.table[pretend.counter] = full
            return pretend.counter

        def fake_stat(path, *args, **kwargs):
            parent = kwargs.get("dir_fd")
            if parent is None and args:
                parent = args[0]
            if isinstance(path, int):
                return pretend.stats[path]
            return real_stat(resolve(path, parent))

        def fake_fdopen(descriptor, mode="r", *args, **kwargs):
            # The pretend descriptors are not OS handles, so ``os.fdopen``
            # cannot wrap them: a real file is opened and stands in for the
            # descriptor, which ``fileno`` maps back to the table.
            handle = open(pretend.table[descriptor], mode, *args, **kwargs)
            pretend.file_numbers[handle.fileno()] = descriptor
            return handle

        def fake_fstat(descriptor):
            # ``os.fstat`` has no ``dir_fd`` form; the table is enough.
            descriptor = pretend.file_numbers.get(descriptor, descriptor)
            return pretend.stats[descriptor]

        def fake_close(descriptor):
            # Only the pretend descriptors pass through the table.
            pretend.table.pop(descriptor, None)
            pretend.stats.pop(descriptor, None)

        self._os.open = fake_open
        self._os.stat = fake_stat
        self._os.fstat = fake_fstat
        self._os.fdopen = fake_fdopen
        self._os.close = fake_close
        # The sets must hold the very objects bound on the namespace: set
        # membership is identity, so the module's own names would not be
        # found in a set of the real ones once ``open`` is faked.
        self._os.supports_dir_fd = {fake_open, fake_stat}
        self._os.supports_fd = {self._os.scandir}
        self._os.O_NOFOLLOW = 0x200000
        self._os.O_DIRECTORY = 0x10000
        fa.os = self._os

    def undo(self) -> None:
        fa.os = os
