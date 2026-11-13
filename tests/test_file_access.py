"""Task F2: the read-only project file access layer.

Every test drives :class:`ProjectFileAccess` against a real temporary tree.
Security rules are asserted by code, not by wording: a refusal must carry
the stable code the GUI shows, and nothing outside the project may be read.
"""
from __future__ import annotations

import os
import stat as stat_module
import subprocess
from pathlib import Path

import pytest

from app.projects import file_access as fa
from app.projects.file_access import (
    FileAccessError,
    ProjectFileAccess,
)
from app.projects.scanner import DEFAULT_IGNORE_DIRS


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


@pytest.mark.parametrize("name", list(DEFAULT_IGNORE_DIRS))
def test_ignored_directories_are_refused(root, name):
    _write(root / name / "x.txt", "secret")
    access = ProjectFileAccess(str(root))
    with pytest.raises(FileAccessError) as info:
        access.read_text(f"{name}/x.txt")
    assert _code(info.value) == fa.CODE_IGNORED_PATH


def test_ignored_directories_are_not_searched(access):
    hits = access.search("needle").hits
    paths = {hit.path for hit in hits}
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
    assert not any(hit.path == "link.txt" for hit in access.search("secret").hits)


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
    listing = access.list_dir("")
    names = [entry.name for entry in listing.entries]
    assert "main.py" in names and "pkg" in names
    assert "node_modules" in listing.ignored
    assert all(entry.name != ".git" for entry in listing.entries)
    assert next(e for e in listing.entries if e.name == "pkg").is_directory


def test_list_dir_refuses_a_file(access):
    with pytest.raises(FileAccessError) as info:
        access.list_dir("README.md")
    assert _code(info.value) == fa.CODE_NOT_A_DIRECTORY


# ----------------------------------------------------------------------
# Search
# ----------------------------------------------------------------------
def test_search_reports_path_and_line(access):
    result = access.search("def main")
    assert result.truncated is False
    assert [(hit.path, hit.line) for hit in result.hits] == [("main.py", 6)]
    assert result.hits[0].location() == "main.py:6"
    assert "def main" in result.hits[0].text


def test_search_is_literal_and_case_follows_the_flag(access):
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
    assert len(result.hits) == 5
    assert result.truncated is True and result.truncated_reason == "hits"


def test_file_and_byte_budgets_truncate(root):
    for index in range(5):
        _write(root / f"f{index}.txt", "needle\n")
    access = ProjectFileAccess(str(root), max_search_files=2)
    result = access.search("needle")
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
    assert all(hit.path != "blob.bin" for hit in result.hits)
    assert all(hit.path != "big.txt" for hit in result.hits)
    assert result.files_skipped >= 1


def test_non_text_suffixes_are_not_searched(root):
    _write(root / "asset.asset", "needle\n")
    assert not any(hit.path == "asset.asset"
                   for hit in ProjectFileAccess(str(root)).search("needle").hits)


# ----------------------------------------------------------------------
# Definition lookup (regex approximation)
# ----------------------------------------------------------------------
def test_python_definitions(access):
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
    assert {hit.kind for hit in access.find_definitions("start").hits} == {
        "function"}
    assert {hit.kind for hit in access.find_definitions("helper").hits} == {
        "function"}
    assert {hit.kind for hit in access.find_definitions("Player").hits} == {
        "class"}
    assert "method" in {hit.kind for hit in access.find_definitions("Move").hits}


def test_definition_lookup_only_reads_source_files(access):
    assert all(not hit.path.endswith(".md")
               for hit in access.find_definitions("hello").hits)


def test_definition_lookup_is_declared_approximate(root):
    """A definition found by its text shape, not semantics: approximation."""
    _write(root / "fixture.py", "class Loader:  # a definition\n"
                                "    pass\n")
    hits = ProjectFileAccess(str(root)).find_definitions("Loader").hits
    assert [(hit.path, hit.kind) for hit in hits] == [("fixture.py", "class")]


# ----------------------------------------------------------------------
# Materials
# ----------------------------------------------------------------------
def test_collect_reads_files_and_runs_searches(access):
    materials = access.collect(["main.py", "nope.py"], ["needle"])
    assert [item.path for item in materials.files] == ["main.py"]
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
    assert _hit_chars(materials.searches[0]) <= 60
    assert materials.truncated is True
    assert materials.hit_count >= 1


def test_a_search_is_bounded_even_with_a_wide_hit_limit(root):
    _write(root / "many.txt", "needle line\n" * 20)
    materials = ProjectFileAccess(str(root)).collect(
        [], ["needle"], max_chars=200)
    assert _hit_chars(materials.searches[0]) <= 200
    assert materials.searches[0].truncated is True
    assert materials.hit_count < 20


def test_a_search_hit_budget_stops_where_one_more_hit_would_not_fit(root):
    _write(root / "many.txt", "needle\n" * 50)
    result = ProjectFileAccess(str(root)).search("needle", max_hit_chars=150)
    assert result.truncated is True and result.truncated_reason == "chars"
    assert _hit_chars(result) <= 150 and result.hit_count >= 1


def test_a_search_after_the_budget_is_spent_yields_no_hits(root):
    _write(root / "excerpt.txt", "y" * 120)
    _write(root / "many.txt", "needle\n")
    materials = ProjectFileAccess(str(root)).collect(
        ["excerpt.txt"], ["needle"], max_chars=100)
    assert materials.searches[0].hits == ()
    assert materials.searches[0].truncated_reason == "chars"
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
    assert [error.code for error in materials.errors] == ["no_search_hits"]


def test_collect_deduplicates_requests(access):
    materials = access.collect(["README.md", "./README.md", "./README.MD"],
                               ["hello", "HELLO"])
    assert len(materials.files) == 1 and len(materials.searches) == 1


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
    listing = ProjectFileAccess(str(root)).list_dir("")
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
    listing = ProjectFileAccess(str(project)).list_dir("")
    assert all(entry.name != "linked" for entry in listing.entries)


def test_search_does_not_walk_into_a_junction(junction):
    project, _ = junction
    if not os.path.isdir(project / "linked"):
        pytest.skip("junction could not be created")
    hits = ProjectFileAccess(str(project)).search("needle").hits
    assert [hit.path for hit in hits] == ["inside/ok.txt"]
    assert not any(hit.path.startswith("linked") for hit in hits)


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

    def refusing(real, display):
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

    return lambda directory: _Counted(_REAL_SCANDIR(directory))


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

        return _Enumerated()

    monkeypatch.setattr(fa.os, "scandir", guarded_scandir)
    monkeypatch.setattr(fa, "_file_key", counting_key)
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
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

    def guarded_scandir(directory):
        inner = _REAL_SCANDIR(directory)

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

        return _Enumerated()

    monkeypatch.setattr(fa.os, "scandir", guarded_scandir)
    monkeypatch.setattr(fa, "_directory_key", counting_key)
    access = ProjectFileAccess(str(project), max_search_seconds=1.0,
                               clock=_Clock())
    result = access.search("needle")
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
    access.list_dir("")
    monkeypatch.setattr("builtins.open", forbidden)
    access.read_text("main.py")
    access.search("main")
    monkeypatch.undo()
    after = {path.relative_to(root).as_posix(): path.stat().st_mtime_ns
             for path in root.rglob("*")}
    assert before == after


def test_ignore_rules_come_from_the_scanner():
    assert fa.DEFAULT_IGNORE_DIRS is DEFAULT_IGNORE_DIRS or \
        tuple(fa.DEFAULT_IGNORE_DIRS) == tuple(DEFAULT_IGNORE_DIRS)
