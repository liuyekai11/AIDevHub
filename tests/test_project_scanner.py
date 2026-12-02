"""Tests for the P1.4-B1 Project Scanner and its service orchestration.

Every filesystem test builds a real directory tree under ``tmp_path`` and
runs the real ``os.walk``-based scanner; nothing about the walk is mocked.
Database tests use the isolated ``session_factory`` fixture, so the
production ``data/ai_dev_hub.db`` is never opened.
"""
from __future__ import annotations

import os

import pytest

from app.core.exceptions import ProjectError
from app.projects.scanner import (
    DEFAULT_IGNORE_DIRS,
    SCAN_IGNORE_DIRS,
    SCANNER_EXTRA_IGNORE_DIRS,
    ProjectScanner,
    ScanBudget,
    ScanPathError,
)
from app.projects.service import ProjectContextService


def _write(path, content: bytes = b"x", newline: str | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if newline is None:
        path.write_bytes(content)
    else:
        path.write_bytes(content.replace(b"\n", newline.encode("ascii")))
    return path


class FakeClock:
    """Monotonic clock advancing a fixed amount per call."""

    def __init__(self, step: float = 0.0):
        self.step = step
        self.now = 0.0

    def __call__(self) -> float:
        value = self.now
        self.now += self.step
        return value


# ----------------------------------------------------------------------
# Scanner: basic facts
# ----------------------------------------------------------------------
def test_normal_scan_reports_root_and_counts(tmp_path):
    root = tmp_path / "proj"
    _write(root / "main.py", b"print(1)\n", "\r\n")
    _write(root / "pkg" / "mod.py", b"x" * 10)
    _write(root / "docs" / "readme.md", b"y" * 5)

    result = ProjectScanner().scan(str(root))

    assert result.project_root == root.resolve().as_posix()
    assert result.files_scanned == 3
    assert result.truncated is False
    assert result.budget_hit is None
    assert result.errors == []
    assert result.total_bytes == 10 + 10 + 5


def test_total_size_counts_bytes(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    _write(root / "a.bin", b"a" * 1234)
    _write(root / "b.bin", b"b" * 66)

    result = ProjectScanner().scan(str(root))

    assert result.total_bytes == 1300


def test_file_type_stats(tmp_path):
    root = tmp_path / "proj"
    _write(root / "main.py", b"1")
    _write(root / "util.py", b"22")
    _write(root / "web" / "app.tsx", b"333")

    result = ProjectScanner().scan(str(root))

    assert result.extension_counts[".py"] == 2
    assert result.extension_counts[".tsx"] == 1
    assert result.extension_bytes[".py"] == 3
    assert result.category_counts["code"] == 3


def test_directory_structure_summary(tmp_path):
    root = tmp_path / "proj"
    _write(root / "README.md", b"r")
    _write(root / "src" / "main.py", b"m")

    result = ProjectScanner().scan(str(root))

    tree = result.directory_tree
    assert "ROOT" in tree
    assert "src" in tree["ROOT"]["dirs"]
    assert tree["ROOT"]["files"] == ["README.md"]
    assert tree["src"]["files"] == ["main.py"]


def test_entry_and_manifest_files_detected_by_name(tmp_path):
    root = tmp_path / "proj"
    _write(root / "main.py", b"m")
    _write(root / "pyproject.toml", b"[project]")
    _write(root / "web" / "package.json", b"{}")
    _write(root / "lib" / "helper.py", b"h")

    result = ProjectScanner().scan(str(root))

    assert result.entry_files == ["main.py"]
    assert set(result.manifest_files) == {"pyproject.toml",
                                          "web/package.json"}


# ----------------------------------------------------------------------
# Key files (project configuration before the budget)
# ----------------------------------------------------------------------
def _unity_project(root) -> None:
    """A Unity-shaped project: settings, manifest, and a bulky asset tree."""
    _write(root / "ProjectSettings" / "ProjectVersion.txt",
           b"m_EditorVersion: 2022.3.55f1c1\n")
    _write(root / "ProjectSettings" / "ProjectSettings.asset", b"s" * 200)
    _write(root / "Packages" / "manifest.json", b'{"dependencies": {}}')
    for index in range(5):
        _write(root / "Assets" / "Textures" / f"tex{index}.png", b"p" * 400)


def _key_path(result, relative: str) -> str:
    """The ``key_files`` spelling of ``relative`` (probed by case)."""
    wanted = relative.lower()
    matches = [path for path in result.key_files if path == wanted]
    assert matches, sorted(result.key_files)
    return matches[0]


def test_key_files_collected_when_the_bytes_budget_stops_the_walk(tmp_path):
    root = tmp_path / "unity"
    _unity_project(root)

    result = ProjectScanner(
        budget=ScanBudget(max_total_bytes=1000)).scan(str(root))

    # The walk still reports its truncation ...
    assert result.truncated is True
    assert result.budget_hit == "bytes"
    # ... and the project facts are there anyway. The key-file pass probes
    # the conventional lower-case path but records the on-disk spelling.
    assert set(result.manifest_files) == {
        "ProjectSettings/ProjectVersion.txt",
        "ProjectSettings/ProjectSettings.asset",
        "Packages/manifest.json",
    }
    version = _key_path(result, "projectsettings/projectversion.txt")
    assert result.key_files[version]["size"] == 31
    settings = _key_path(result, "projectsettings/projectsettings.asset")
    assert result.key_files[settings]["size"] == 200
    assert result.key_files[settings]["mtime"] > 0


def test_key_files_are_counted_once(tmp_path):
    root = tmp_path / "unity"
    _unity_project(root)
    big = "p" * 400
    total = sum(len(contents) for contents in (
        b"m_EditorVersion: 2022.3.55f1c1\n",
        b"s" * 200,
        b'{"dependencies": {}}',
        *(big.encode() for _ in range(5)),
    ))

    result = ProjectScanner().scan(str(root))

    assert result.truncated is False
    assert result.files_scanned == 8
    assert result.total_bytes == total
    assert result.extension_counts[".png"] == 5
    assert result.manifest_files.count("Packages/manifest.json") == 1


def test_key_file_does_not_hide_a_later_manifest(tmp_path):
    root = tmp_path / "proj"
    _write(root / "package.json", b"{}")
    _write(root / "web" / "package.json", b"{}")

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 2
    assert sorted(result.manifest_files) == ["package.json",
                                             "web/package.json"]
    assert list(result.key_files) == ["package.json"]


def test_root_metadata_file_is_key_even_past_the_budget(tmp_path):
    root = tmp_path / "unity"
    _unity_project(root)
    _write(root / "Assembly-CSharp.csproj", b"<Project/>")
    _write(root / "notes.md", b"n")

    result = ProjectScanner(
        budget=ScanBudget(max_total_bytes=100)).scan(str(root))

    # The walk is over before its file loop can help; the key-file pass
    # collected the root metadata and left the plain files to the walk.
    assert result.truncated is True
    _key_path(result, "assembly-csharp.csproj")
    assert all("notes.md" not in path for path in result.key_files)


def test_key_files_placed_in_their_parent_tree_nodes(tmp_path):
    root = tmp_path / "unity"
    _unity_project(root)

    tree = ProjectScanner(
        budget=ScanBudget(max_total_bytes=1000)).scan(str(root)).directory_tree

    assert "manifest.json" in tree["Packages"]["files"]
    assert "ProjectVersion.txt" in tree["ProjectSettings"]["files"]
    assert "manifest.json" not in tree["ROOT"]["files"]
    assert "ProjectVersion.txt" not in tree["ROOT"]["files"]


def test_asmdef_below_assets_is_collected_as_an_entry_file(tmp_path):
    root = tmp_path / "unity"
    _unity_project(root)
    _write(root / "Assets" / "Scripts" / "Game.Runtime.asmdef", b"{}")

    result = ProjectScanner(
        budget=ScanBudget(max_total_bytes=100)).scan(str(root))

    assert "Assets/Scripts/Game.Runtime.asmdef" in result.entry_files


# ----------------------------------------------------------------------
# Code-first pass
# ----------------------------------------------------------------------
def test_code_first_pass_keeps_code_when_assets_exhaust_the_bytes(tmp_path):
    root = tmp_path / "unity"
    _write(root / "Assets" / "Textures" / "huge.png", b"p" * 5000)
    for index in range(80):
        _write(root / "Assets" / "Scripts" / f"s{index}.cs", b"c" * 10)

    result = ProjectScanner(
        budget=ScanBudget(max_total_bytes=2000)).scan(str(root))

    assert result.truncated is True
    assert result.budget_hit == "bytes"
    assert result.code_first is True
    assert result.code_end_files
    assert result.category_counts["code"] >= len(result.code_end_files)
    assert result.to_profile_summary()["code_first"] is True


def test_code_first_pass_does_not_run_without_a_budget_stop(tmp_path):
    root = tmp_path / "proj"
    for index in range(80):
        _write(root / "src" / f"s{index}.py", b"c" * 10)

    result = ProjectScanner().scan(str(root))

    assert result.code_first is False
    assert result.code_end_files == []
    assert result.category_counts["code"] == 80


def test_code_first_pass_never_counts_a_file_twice(tmp_path):
    root = tmp_path / "unity"
    _write(root / "Assets" / "Textures" / "huge.png", b"p" * 5000)
    for index in range(80):
        _write(root / "Assets" / "Scripts" / f"s{index}.cs", b"c" * 10)

    result = ProjectScanner(
        budget=ScanBudget(max_total_bytes=2000)).scan(str(root))

    names = result.code_end_files
    assert len(names) == len(set(name.lower() for name in names))
    assert result.extension_counts[".cs"] == result.category_counts["code"]
    assert result.files_scanned == sum(result.category_counts.values())


def test_walk_orders_largest_subtree_first(tmp_path):
    root = tmp_path / "proj"
    _write(root / "small" / "a.txt", b"a")
    _write(root / "large" / "b.bin", b"b" * 500)
    _write(root / "mid" / "c.bin", b"c" * 100)

    result = ProjectScanner(
        budget=ScanBudget(max_files=1, max_total_bytes=10_000)).scan(str(root))

    assert result.budget_hit == "files"
    # The first file taken comes from the largest subtree.
    assert result.directory_tree["ROOT"]["dirs"] == ["large", "mid", "small"]


def test_vs_directory_is_ignored(tmp_path):
    root = tmp_path / "proj"
    _write(root / "src" / "main.py", b"m")
    _write(root / ".vs" / "proj" / "index.db", b"x" * 10_000)

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 1
    assert result.category_counts.get("data") is None
    assert ".vs" in result.ignored_dirs


# ----------------------------------------------------------------------
# Ignore rules
# ----------------------------------------------------------------------
def test_default_ignore_dirs_are_skipped(tmp_path):
    root = tmp_path / "proj"
    _write(root / "main.py", b"1")
    for name in DEFAULT_IGNORE_DIRS:
        _write(root / name / "junk.py", b"j" * 100)

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 1
    assert result.total_bytes == 1
    assert set(result.ignored_dirs) >= set(DEFAULT_IGNORE_DIRS)


@pytest.mark.parametrize("dir_name", [".git", "node_modules", ".venv",
                                      "Library", "Temp", "Obj", "Build",
                                      "Builds", "Logs", "__pycache__",
                                      ".pytest_cache", "venv",
                                      "NODE_MODULES", "dist", "target",
                                      "bin", "vendor", "UserSettings",
                                      "coverage", ".next", ".nuxt"])
def test_each_ignore_dir_skipped(tmp_path, dir_name):
    root = tmp_path / "proj"
    root.mkdir()
    _write(root / dir_name / "deep" / "file.py", b"ignored")

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 0
    assert dir_name in result.ignored_dirs


def test_scanner_extra_names_are_skipped_too(tmp_path):
    # The scanner's own list is the original rules plus the design §3.2
    # additions; the loop reads the constant so a later name is covered
    # without another hand-written case.
    root = tmp_path / "proj"
    root.mkdir()
    _write(root / "main.py", b"1")
    for name in SCANNER_EXTRA_IGNORE_DIRS:
        _write(root / name / "deep" / "junk.py", b"ignored")

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 1
    assert SCAN_IGNORE_DIRS == DEFAULT_IGNORE_DIRS + SCANNER_EXTRA_IGNORE_DIRS
    assert set(result.ignored_dirs) >= set(SCANNER_EXTRA_IGNORE_DIRS)


# ----------------------------------------------------------------------
# Budgets
# ----------------------------------------------------------------------
def test_file_count_budget_truncates(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    for index in range(10):
        _write(root / f"f{index}.txt", b"x")

    result = ProjectScanner(budget=ScanBudget(max_files=3)).scan(str(root))

    assert result.truncated is True
    assert result.budget_hit == "files"
    assert result.files_scanned == 3


def test_size_budget_truncates(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    for index in range(10):
        _write(root / f"f{index}.bin", b"x" * 100)

    result = ProjectScanner(budget=ScanBudget(max_total_bytes=250)).scan(
        str(root))

    assert result.truncated is True
    assert result.budget_hit == "bytes"
    assert result.total_bytes >= 250
    assert result.total_bytes < 1000


def test_depth_budget_truncates(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    deep = root
    for level in range(10):
        deep = deep / f"d{level}"
    _write(deep / "deep.txt", b"deep")
    _write(root / "top.txt", b"top")

    result = ProjectScanner(budget=ScanBudget(max_depth=3)).scan(str(root))

    assert result.truncated is True
    assert result.budget_hit == "depth"
    assert "top.txt" in result.directory_tree["ROOT"]["files"]
    assert result.files_scanned == 1


def test_time_budget_truncates_without_waiting(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    for index in range(50):
        _write(root / f"f{index}.txt", b"x")

    clock = FakeClock(step=1.0)  # every clock read jumps a full second
    result = ProjectScanner(
        budget=ScanBudget(max_seconds=2.0), clock=clock).scan(str(root))

    assert result.truncated is True
    assert result.budget_hit == "time"
    assert result.elapsed_seconds >= 2.0


# ----------------------------------------------------------------------
# Errors, paths, symlinks
# ----------------------------------------------------------------------
@pytest.mark.skipif(os.name == "nt",
                    reason="chmod does not deny directory listing on Windows")
def test_permission_denied_subdirectory_is_recorded_not_fatal(tmp_path):
    root = tmp_path / "proj"
    blocked = root / "locked"
    blocked.mkdir(parents=True)
    _write(blocked / "secret.py", b"s")
    _write(root / "ok.py", b"o")
    blocked.chmod(0o000)
    try:
        result = ProjectScanner().scan(str(root))
    finally:
        blocked.chmod(0o755)

    assert result.files_scanned == 1
    assert any("cannot list" in error for error in result.errors)


def test_missing_root_raises(tmp_path):
    with pytest.raises(ScanPathError):
        ProjectScanner().scan(str(tmp_path / "nope"))


def test_file_as_root_raises(tmp_path):
    target = _write(tmp_path / "file.txt", b"data")
    with pytest.raises(ScanPathError):
        ProjectScanner().scan(str(target))


def test_symlink_target_outside_root_is_not_followed(tmp_path):
    root = tmp_path / "proj"
    outside = tmp_path / "outside"
    root.mkdir()
    _write(outside / "secret.txt", b"secret")
    _write(root / "ok.txt", b"ok")
    try:
        (root / "link_dir").symlink_to(outside, target_is_directory=True)
        (root / "link_file.txt").symlink_to(outside / "secret.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this filesystem")

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 1
    assert result.directory_tree["ROOT"]["files"] == ["ok.txt"]
    assert not any("secret" in path for path in result.entry_files)
    assert any("symlink" in error.lower() or "escape" in error.lower()
               for error in result.errors)


def test_scan_does_not_read_regular_file_contents(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    _write(root / "main.py", b"content")
    _write(root / "pyproject.toml", b"[project]")

    def forbidden(*args, **kwargs):
        raise AssertionError("scanner opened a regular file")

    monkeypatch.setattr("builtins.open", forbidden)
    monkeypatch.setattr("io.open", forbidden)

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 2
    assert result.entry_files == ["main.py"]


# ----------------------------------------------------------------------
# Service orchestration
# ----------------------------------------------------------------------
@pytest.fixture()
def registered(project_service, project_dir):
    _write(project_dir / "main.py", b"print(1)")
    _write(project_dir / "requirements.txt", b"pytest")
    _write(project_dir / "pkg" / "mod.py", b"x" * 20)
    project = project_service.register_project(str(project_dir))
    return project


def test_scan_run_created_and_updated(registered, context_service):
    run = context_service.scan_project(registered.id)

    assert run.status == "completed"
    assert run.files_scanned == 3
    assert run.total_bytes == len("print(1)") + len("pytest") + 20
    assert run.truncated is False
    assert run.started_at is not None
    assert run.finished_at is not None
    assert [r.id for r in context_service.list_scan_runs(registered.id)] == [
        run.id]


def test_scan_run_records_truncation(registered, context_service):
    run = context_service.scan_project(
        registered.id, budget=ScanBudget(max_files=1))

    assert run.status == "truncated"
    assert run.truncated is True
    assert run.files_scanned == 1
    assert "files budget" in (run.error_message or "")


def test_scan_creates_profile_when_missing(registered, context_service):
    assert context_service.get_profile(registered.id) is None

    run = context_service.scan_project(registered.id)

    profile = context_service.get_profile(registered.id)
    assert profile is not None
    assert profile.structure_summary["files_scanned"] == 3
    assert profile.structure_summary["scanner_version"]
    assert profile.metadata["scan_run_id"] == run.id
    assert profile.detected_stack is None


def test_scan_keeps_existing_detected_stack(registered, context_service):
    context_service.save_profile(
        registered.id, detected_stack={"language": "python", "score": 0.9})

    context_service.scan_project(registered.id)

    profile = context_service.get_profile(registered.id)
    assert profile.detected_stack == {"language": "python", "score": 0.9}
    assert profile.structure_summary["files_scanned"] == 3


def test_scan_merges_meta_and_keeps_foreign_keys(registered,
                                                 context_service):
    context_service.save_profile(
        registered.id,
        detected_stack={"language": "python"},
        structure_summary={"old": True},
        metadata={"owner_note": "keep me", "scan_run_id": 999})

    run = context_service.scan_project(registered.id)

    profile = context_service.get_profile(registered.id)
    assert profile.metadata["owner_note"] == "keep me"
    assert profile.metadata["scan_run_id"] == run.id
    assert profile.structure_summary.get("old") is None  # replaced wholesale
    assert "scanner_version" in profile.structure_summary


def test_scan_does_not_touch_user_knowledge(registered, context_service):
    entry = context_service.create_knowledge(
        registered.id, "architecture", "Layers", "api -> service -> db")

    context_service.scan_project(registered.id)

    stored = context_service.get_knowledge(registered.id, entry.id)
    assert stored.title == "Layers"
    assert stored.content == "api -> service -> db"
    assert len(context_service.list_knowledge(registered.id)) == 1


def test_last_scan_at_updated_only_on_success(project_service,
                                              context_service, project_dir):
    project = project_service.register_project(str(project_dir))
    assert project.last_scan_at is None

    context_service.scan_project(project.id)
    first = project_service.get_project(project.id).last_scan_at
    assert first is not None

    project_dir.rmdir()
    with pytest.raises(ProjectError):
        context_service.scan_project(project.id)

    assert project_service.get_project(project.id).last_scan_at == first


def test_failed_scan_records_error_and_finished_at(project_service,
                                                   context_service,
                                                   project_dir):
    project = project_service.register_project(str(project_dir))
    project_dir.rmdir()

    with pytest.raises(ProjectError):
        context_service.scan_project(project.id)

    runs = context_service.list_scan_runs(project.id)
    assert len(runs) == 1
    assert runs[0].status == "failed"
    assert runs[0].error_message
    assert runs[0].finished_at is not None


def test_scan_missing_project_raises(context_service):
    from app.core.exceptions import ProjectNotFoundError

    with pytest.raises(ProjectNotFoundError):
        context_service.scan_project(9999)


def test_archived_project_cannot_be_scanned(project_service,
                                            context_service, project_dir):
    project = project_service.register_project(str(project_dir))
    project_service.archive_project(project.id)

    with pytest.raises(ProjectError):
        context_service.scan_project(project.id)
    assert context_service.list_scan_runs(project.id) == []


def test_scanner_has_no_database_dependency():
    import app.projects.scanner as scanner_module

    source = open(scanner_module.__file__, encoding="utf-8").read()
    assert "sqlalchemy" not in source
    assert "repositories" not in source
