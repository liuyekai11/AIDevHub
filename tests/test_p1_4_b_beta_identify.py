"""P1.4-B-β: explicit project-type backfill, parent-folder probing, read
sharing and the ignore-directory defaults.

Every test builds its own synthetic project under ``tmp_path`` and uses the
temporary-SQLite fixtures from ``conftest.py``; the real
``data/ai_dev_hub.db`` is never opened and no real project directory is read.
"""
from __future__ import annotations

import json
import os

import pytest

from app.projects.adapters import (PythonAdapter, UnityAdapter, WebAdapter,
                                   default_adapters)
from app.projects.adapters.manifest_files import (ManifestReader,
                                                 reader_for)
from app.projects.context import ProjectType
from app.projects.registry import default_registry
from app.projects.scanner import (DEFAULT_IGNORE_DIRS as SCANNER_ORIGINAL,
                                  SCAN_IGNORE_DIRS,
                                  SCANNER_EXTRA_IGNORE_DIRS as DESIGN_EXTRA)


# ----------------------------------------------------------------------
# Fixture helpers (no mocks: real adapters read real files)
# ----------------------------------------------------------------------
def key_of(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


class _CountingReads:
    """Counts the files that reach the disk while one analysis runs.

    ``ManifestReader._load`` is replaced by a wrapper that lets the real
    loader run (so the cache is filled exactly as in production) and
    records the call afterwards unless the file was already in memory —
    in this reader's cache or the cache of the reader it shares with.
    Two calls for the same file are a read and its cache hit, not two
    reads.
    """

    def __enter__(self):
        self._original = ManifestReader._load
        self._read = []
        self._loaded = set()
        original = self._original
        read = self._read
        loaded = self._loaded

        def in_memory(reader, key):
            if key in reader._cache:
                return True
            shared = reader._shared
            if shared is None:
                return False
            return key in shared._cache or (
                shared._shared is not None and key in shared._shared._cache)

        def counting(reader, path):
            key = key_of(path)
            was_memory = in_memory(reader, key)
            result = original(reader, path)
            if not was_memory and key not in loaded:
                loaded.add(key)
                read.append(os.path.basename(key))
            return result

        ManifestReader._load = counting
        return self

    def __exit__(self, *exc_info):
        ManifestReader._load = self._original

    def files(self):
        return list(self._read)


def write(root, relative: str, content: str = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def make_dir(root, relative: str) -> None:
    (root / relative).mkdir(parents=True, exist_ok=True)


def python_project(root) -> None:
    write(root, "pyproject.toml",
          '[project]\nname = "svc"\ndependencies = ["fastapi"]\n'
          'requires-python = ">=3.11"\n')


def unity_project(root) -> None:
    for name in ("Assets", "ProjectSettings"):
        make_dir(root, name)
    write(root, "ProjectSettings/ProjectVersion.txt",
          "m_EditorVersion: 2022.3.10f1\n")
    write(root, "Packages/manifest.json",
          json.dumps({"dependencies": {"com.unity.ugui": "1.0.0"}}))


def web_project(root) -> None:
    write(root, "package.json", json.dumps({
        "name": "app", "dependencies": {"next": "14.0.0"},
        "scripts": {"dev": "next dev"}}))
    write(root, "next.config.js", "module.exports = {}\n")


# ----------------------------------------------------------------------
# 1. identify_project_type: explicit trigger, backfill only on success
# ----------------------------------------------------------------------
def test_identify_project_type_backfills_python(project_service,
                                                context_service,
                                                project_dir):
    python_project(project_dir)
    project = project_service.register_project(str(project_dir))

    project_type, source = context_service.identify_project_type(project.id)

    assert project_type is ProjectType.PYTHON
    # The service stores the normalised path; the root it reports is that
    # same directory (the module root, which is the project root here).
    assert os.path.normcase(os.path.realpath(source)) == os.path.normcase(
        os.path.realpath(str(project_dir)))
    assert project_service.get_project(project.id).project_type == "python"


def test_identify_project_type_backfills_unity_and_web(project_service,
                                                       context_service,
                                                       tmp_path):
    unity = tmp_path / "unity"
    web = tmp_path / "web"
    unity.mkdir()
    web.mkdir()
    unity_project(unity)
    web_project(web)
    unity_row = project_service.register_project(str(unity))
    web_row = project_service.register_project(str(web))

    assert context_service.identify_project_type(unity_row.id)[0] is \
        ProjectType.UNITY
    assert context_service.identify_project_type(web_row.id)[0] is \
        ProjectType.WEB
    assert project_service.get_project(unity_row.id).project_type == "unity"
    assert project_service.get_project(web_row.id).project_type == "web"


def test_identification_failure_keeps_the_existing_type(project_service,
                                                        context_service,
                                                        project_dir):
    write(project_dir, "README.md", "nothing to recognise\n")
    project = project_service.register_project(
        str(project_dir), project_type=ProjectType.WEB.value)

    project_type, _source = context_service.identify_project_type(project.id)

    assert project_type is None
    assert project_service.get_project(project.id).project_type == "web"


def test_missing_directory_is_a_failure_not_an_exception(project_service,
                                                         context_service,
                                                         project_dir):
    project = project_service.register_project(
        str(project_dir), project_type=ProjectType.UNITY.value)
    for item in sorted(project_dir.iterdir(), reverse=True):
        item.rmdir() if item.is_dir() else item.unlink()
    project_dir.rmdir()

    project_type, _source = context_service.identify_project_type(project.id)

    assert project_type is None
    assert project_service.get_project(project.id).project_type == "unity"


def test_unknown_project_id_raises(project_service, context_service):
    import pytest
    from app.core.exceptions import ProjectNotFoundError

    with pytest.raises(ProjectNotFoundError):
        context_service.identify_project_type(999_999)


def test_identification_touches_nothing_else(project_service,
                                             context_service,
                                             project_dir):
    python_project(project_dir)
    project = project_service.register_project(str(project_dir))
    context_service.save_profile(
        project.id,
        detected_stack=[{"kind": "web", "name": "kept", "evidence": ["x"]}],
        structure_summary={"files": 3},
        metadata={"scanner_version": "1.0", "custom": "keep"})
    entry = context_service.create_knowledge(
        project.id, "architecture", "Kept", content="keep me")
    snapshot = context_service.create_git_snapshot(
        project.id, branch="main", commit_hash="abc")
    run = context_service.create_scan_run(project.id, "completed")
    before = project_service.get_project(project.id)

    context_service.identify_project_type(project.id)

    profile = context_service.get_profile(project.id)
    assert profile.detected_stack[0]["name"] == "kept"
    assert profile.structure_summary == {"files": 3}
    assert profile.metadata == {"scanner_version": "1.0", "custom": "keep"}
    entries = context_service.list_knowledge(project.id)
    assert [(item.id, item.content) for item in entries] == [
        (entry.id, "keep me")]
    assert [item.id for item in context_service.list_git_snapshots(
        project.id)] == [snapshot.id]
    assert [item.id for item in context_service.list_scan_runs(
        project.id)] == [run.id]
    after = project_service.get_project(project.id)
    assert after.project_type == "python"
    assert after.last_scan_at is None
    assert after.archived_at is None
    assert after.created_at == before.created_at


def test_detect_stack_still_does_not_set_the_type(project_service,
                                                  context_service,
                                                  project_dir):
    python_project(project_dir)
    project = project_service.register_project(str(project_dir))

    context_service.detect_stack(project.id)

    assert project_service.get_project(project.id).project_type == "unknown"


def test_registration_does_not_identify(context_service, project_service,
                                        project_dir):
    python_project(project_dir)

    project = project_service.register_project(str(project_dir))

    assert project.project_type == "unknown"
    assert context_service.get_profile(project.id) is None


# ----------------------------------------------------------------------
# 2. Parent-folder probing: the verdict is spelled relative to the module
# ----------------------------------------------------------------------
def test_container_folder_verdict_is_relative_to_the_project(tmp_path):
    container = tmp_path / "container"
    unity_project(container / "game")

    adapter, stack = default_registry().project_stack(str(container))

    assert isinstance(adapter, UnityAdapter)
    assert stack.language == "C#"


def test_module_root_reports_the_project_directory(tmp_path):
    container = tmp_path / "container"
    unity_project(container / "game")
    registry = default_registry()

    adapter, _stack = registry.project_stack(str(container))
    root = registry.module_root(adapter, str(container))

    assert root == str(container / "game")


def test_module_root_is_the_registered_folder_for_a_real_root(tmp_path):
    unity_project(tmp_path)
    registry = default_registry()

    adapter, _stack = registry.project_stack(str(tmp_path))
    root = registry.module_root(adapter, str(tmp_path))

    assert root == str(tmp_path)


def test_module_root_keeps_a_relative_input_relative(tmp_path, monkeypatch):
    container = tmp_path / "container"
    unity_project(container / "game")
    monkeypatch.chdir(tmp_path)
    registry = default_registry()

    adapter, _stack = registry.project_stack("container")

    assert registry.module_root(adapter, "container") == os.path.join(
        "container", "game")


def test_container_evidence_paths_belong_to_the_project(tmp_path):
    container = tmp_path / "container"
    game = container / "game"
    unity_project(game)

    result = default_registry().project_stack(str(container))

    assert result is not None
    adapter, stack = result
    assert isinstance(adapter, UnityAdapter)
    assert stack.language == "C#"
    stacks = adapter.stack(str(container))
    unity = [item for item in stacks if item.kind == "unity"][0]
    # The verdict itself carries no paths. ``module`` (when the adapter
    # runs on its own, no shared reader) names the child the project is;
    # evidence is relative to the folder the adapter was asked about.
    assert unity.module == "game"
    assert "game/ProjectSettings/ProjectVersion.txt" in unity.evidence
    assert (container / "game/ProjectSettings/ProjectVersion.txt").exists()
    # A folder that is a project itself keeps the root spelling.
    assert adapter.stack(str(game))[0].module == ""


def test_module_root_accepts_a_project_inside_a_container(tmp_path):
    container = tmp_path / "container"
    unity_project(container / "game")
    registry = default_registry()

    result = registry.project_stack(str(container / "game"))

    assert result is not None
    adapter, stack = result
    assert isinstance(adapter, UnityAdapter) and stack.language == "C#"
    assert registry.module_root(adapter, str(container / "game")) == \
        str(container / "game")


def test_module_root_never_breaks_a_directory_without_a_verdict(tmp_path):
    write(tmp_path, "README.md", "plain\n")
    registry = default_registry()

    assert registry.project_stack(str(tmp_path)) is None
    assert registry.module_root(PythonAdapter(), str(tmp_path)) == \
        str(tmp_path)


# ----------------------------------------------------------------------
# 2b. ManifestReader: an entered module root is readable, nothing above it
# ----------------------------------------------------------------------
def test_reader_reads_a_file_inside_an_entered_module_root(tmp_path):
    module = tmp_path / "container" / "game"
    write(module, "pyproject.toml", '[project]\nname = "g"\n')
    reader = ManifestReader(tmp_path / "container")

    reader.module_roots([module])

    found = reader.find(module, "pyproject.toml")
    assert found == module / "pyproject.toml"
    assert 'name = "g"' in (reader.read_text(found) or "")
    assert reader.relative(found) == "pyproject.toml"


def test_reader_module_roots_do_not_widen_the_container(tmp_path):
    module = tmp_path / "container" / "game"
    module.mkdir(parents=True)
    sibling = tmp_path / "container" / "other"
    write(sibling, "secret.txt", "no")
    outside = tmp_path / "outside"
    write(outside, "outside.txt", "no")
    write(tmp_path, "top.txt", "no")
    reader = ManifestReader(tmp_path / "container")

    reader.module_roots([module])

    # Files inside the container stay readable (they were before); an
    # entered module root adds nothing to the container or above it.
    assert reader.find(sibling, "secret.txt") is not None
    assert reader.find(module, "package.json") is None
    assert reader.find(sibling, "pyproject.toml") is None
    assert reader.find(outside, "outside.txt") is None
    assert reader.find(tmp_path, "top.txt") is None


def test_reader_rejects_a_symlinked_module_root(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    write(real, "pyproject.toml", "")
    link = tmp_path / "container"
    if os.name == "nt":
        try:
            os.symlink(str(real), str(link), target_is_directory=True)
        except (OSError, NotImplementedError):
            return  # link creation needs a privilege Windows often lacks
    else:
        os.symlink(str(real), str(link))
    reader = ManifestReader(tmp_path / "container")

    reader.module_roots([link])

    assert reader.find(real, "pyproject.toml") is None


def test_reader_for_reuses_the_callers_reader_on_the_same_root(tmp_path):
    root_reader = ManifestReader(tmp_path)

    assert reader_for(str(tmp_path), root_reader) is root_reader
    assert reader_for(tmp_path, root_reader) is root_reader


def test_reader_for_only_reads_through_a_reader_of_another_root(tmp_path):
    other = ManifestReader(tmp_path / 'elsewhere')
    module = tmp_path / 'container' / 'game'
    module.mkdir(parents=True)

    adapter_reader = reader_for(str(module), other)

    # Not the caller's reader: an analysis never writes into a cache it
    # does not own. The path rules still apply to the reader it got.
    assert adapter_reader is not other
    assert adapter_reader._shared is not other or \
        adapter_reader._shared.root == adapter_reader.root


def test_reader_for_does_not_reuse_a_reader_with_another_size_limit(tmp_path):
    root_reader = ManifestReader(tmp_path, max_bytes=10)

    adapter_reader = reader_for(str(tmp_path), root_reader, 1024)

    assert adapter_reader is not root_reader
    assert adapter_reader._max_bytes == 1024


def test_reader_for_builds_a_plain_reader_without_a_caller(tmp_path):
    adapter_reader = reader_for(str(tmp_path))

    assert isinstance(adapter_reader, ManifestReader)
    assert adapter_reader._shared is None
    assert adapter_reader.root == tmp_path.resolve()

def test_short_lived_readers_read_through_one_root(tmp_path):
    module = tmp_path / "container" / "game"
    write(module, "package.json", json.dumps({"name": "g"}))
    root_reader = ManifestReader(tmp_path / "container")
    reader = root_reader.sharing(tmp_path / "container")
    root_reader.module_roots([module])

    first = root_reader.read_text(root_reader.find(module, "package.json"))
    second = reader.read_text(reader.find(module, "package.json"))

    assert first == second
    assert reader._shared is root_reader


# ----------------------------------------------------------------------
# 3. Manifest reads: identify + verdict share one reader
# ----------------------------------------------------------------------
def test_verdict_reuses_what_identify_read(tmp_path):
    write(tmp_path, "pyproject.toml", '[project]\nname = "svc"\n')
    root_reader = ManifestReader(tmp_path)
    reader = root_reader.sharing(tmp_path)  # what an adapter builds
    adapter = PythonAdapter()

    assert adapter.identify(str(tmp_path), reader) is True

    with _CountingReads() as counter:
        stack = adapter.detect_project_stack(str(tmp_path), reader)

    assert stack is not None
    # The verdict found the manifest identify() already parsed through
    # the same root reader: toml, dependencies and entries were answered
    # from its cache, nothing was opened a second time.
    assert counter.files() == ["pyproject.toml"], counter.files()


def test_registry_shares_one_reader_between_identify_and_verdict(tmp_path):
    web_project(tmp_path)
    registry = default_registry()
    original = ManifestReader._load
    reads = []

    def counting(reader, path):
        key = os.path.normcase(os.path.abspath(str(path)))
        cached = key in reader._cache or (
            reader._shared is not None and key in reader._shared._cache)
        result = original(reader, path)
        if not cached:
            reads.append(os.path.normcase(str(path)))
        return result

    ManifestReader._load = counting
    try:
        adapter, stack = registry.project_stack(str(tmp_path))
    finally:
        ManifestReader._load = original

    assert isinstance(adapter, WebAdapter) and stack.framework == "Next.js"
    # identify() parsed package.json through the registry's reader; the
    # verdict (evidence probe, entries, Next.js config) read that cache,
    # so the manifest reached the disk once in the whole call.
    assert [os.path.basename(item) for item in reads] == ["package.json"]


def test_registry_still_works_for_adapters_without_the_reader(tmp_path):
    class Legacy:
        kind = "legacy"

        def identify(self, path):
            return True

        def detect_project_stack(self, path):
            from app.projects.adapter_base import ProjectStack
            return ProjectStack(language="Legacy")

    from app.projects.registry import AdapterRegistry

    registry = AdapterRegistry()
    registry.register(Legacy())

    adapter, stack = registry.project_stack(str(tmp_path))

    assert isinstance(adapter, Legacy)
    assert stack.language == "Legacy"
    assert registry.errors == []


def test_registry_records_the_error_message(tmp_path):
    class Broken:
        kind = "broken"

        def identify(self, path):
            raise RuntimeError("manifest exploded in a specific way")

        def detect_project_stack(self, path):
            return None

    from app.projects.registry import AdapterRegistry

    registry = AdapterRegistry()
    registry.register(Broken())

    assert registry.project_stack(str(tmp_path)) is None
    assert registry.errors == [
        "broken adapter failed: RuntimeError: "
        "manifest exploded in a specific way"]


# ----------------------------------------------------------------------
# 4. Ignore rules: design §3.2 defaults the scanner did not skip
# ----------------------------------------------------------------------
# 4. Ignore rules: the scanner keeps the design §3.2 defaults, and the
#    assistant's access rules stay their own list
# ----------------------------------------------------------------------
def test_design_defaults_are_ignored_by_the_scanner(tmp_path):
    from app.projects.scanner import ProjectScanner

    root = tmp_path / "proj"
    write(root, "main.py", "1\n")
    for name in DESIGN_EXTRA:
        write(root, f"{name}/deep/junk.py", "junk\n")

    result = ProjectScanner().scan(str(root))

    assert result.files_scanned == 1
    assert set(result.ignored_dirs) >= set(DESIGN_EXTRA)
    assert set(SCAN_IGNORE_DIRS) == set(DESIGN_EXTRA) | {
        ".git", ".vs", "node_modules", ".venv", "venv", "Library", "Temp",
        "Obj", "Build", "Builds", "Logs", "__pycache__", ".pytest_cache"}


def test_access_rules_do_not_grow_with_the_scanner(tmp_path):
    # The follow-up decoupling: build output the scanner skips stays
    # readable by the assistant, while every original sandbox rule is
    # still refused.
    from app.projects.file_access import DEFAULT_IGNORE_DIRS as ACCESS
    from app.projects.file_access import FileAccessError, ProjectFileAccess

    assert set(ACCESS) == set(SCANNER_ORIGINAL)
    assert not set(DESIGN_EXTRA) & set(ACCESS)

    access = ProjectFileAccess(str(tmp_path))
    write(tmp_path, "vendor/lib.js", "visible")
    write(tmp_path, ".git/config", "secret")
    assert access.read_text("vendor/lib.js").content == "visible"
    with pytest.raises(FileAccessError):
        access.read_text(".git/config")


def test_builtin_adapters_are_unchanged_in_count():
    assert [type(adapter) for adapter in default_adapters()] == [
        PythonAdapter, UnityAdapter, WebAdapter]
