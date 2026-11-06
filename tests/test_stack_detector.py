"""Tests for the P1.4-B3 stack detector and its adapters (A–E scenarios).

Every test builds a synthetic project on disk under ``tmp_path`` and runs the
real adapters; nothing about the filesystem is mocked. A helper that fails
to write a file fails the test — these projects are the fixtures.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from app.projects.adapter_base import TechStack
from app.projects.adapters import (
    PythonAdapter,
    UnityAdapter,
    WebAdapter,
    default_adapters,
)
from app.projects.adapters.layout import (
    MAX_CHILD_PROBES,
    MAX_NESTED_PROBES,
    MAX_SUBDIR_PROBES,
    candidate_directories,
)
from app.projects.adapters.manifest_files import ManifestReader
from app.projects.registry import AdapterRegistry, default_registry


# ----------------------------------------------------------------------
# Fixture helpers
# ----------------------------------------------------------------------
def write(root, relative: str, content: str | bytes = "") -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def make_dir(root, relative: str) -> None:
    (root / relative).mkdir(parents=True, exist_ok=True)


def package_json(dependencies=None, dev_dependencies=None, **extra) -> str:
    data = {
        "name": extra.pop("name", "app"),
        "version": "1.0.0",
        "dependencies": dependencies or {},
        "devDependencies": dev_dependencies or {},
    }
    data.update(extra)
    return json.dumps(data)


def detect(root):
    return default_registry().detect_with_errors(str(root))


def by_kind(stacks, kind):
    return [stack for stack in stacks if stack.kind == kind]


# ----------------------------------------------------------------------
# Python
# ----------------------------------------------------------------------
def test_python_django_from_requirements(tmp_path):
    write(tmp_path, "manage.py", "")
    write(tmp_path, "requirements.txt",
          "# web app\nDjango==5.0.1\npsycopg2-binary>=2.9\n")

    stacks, errors = detect(tmp_path)

    assert errors == []
    python = by_kind(stacks, "python")
    assert len(python) == 1
    stack = python[0]
    assert stack.language == "Python"
    assert stack.framework == "Django"
    assert stack.package_manager == "pip"
    assert stack.evidence == ["requirements.txt"]
    assert "psycopg2" in stack.tools
    assert stack.module == ""


def test_python_fastapi_from_pep621(tmp_path):
    write(tmp_path, "pyproject.toml", """
[project]
name = "orders-api"
requires-python = ">=3.11"
dependencies = ["fastapi>=0.110", "uvicorn[standard]", "sqlalchemy>=2"]
""")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "python")[0]
    assert stack.name == "orders-api"
    assert stack.framework == "FastAPI"
    assert stack.version == ">=3.11"
    assert {"uvicorn", "sqlalchemy"} <= set(stack.tools)


def test_python_poetry_uv_and_pipenv_package_managers(tmp_path):
    cases = {
        "poetry": {"pyproject.toml": '[tool.poetry]\nname = "a"\n'
                                    '[tool.poetry.dependencies]\n'
                                    'python = "^3.11"\nflask = "^3"\n'},
        "uv": {"pyproject.toml": '[project]\nname = "b"\n', "uv.lock": ""},
        "pipenv": {"Pipfile": '[packages]\nflask = "*"\n'},
        "pip": {"requirements.txt": "flask\n"},
    }
    for expected, files in cases.items():
        project = tmp_path / expected
        project.mkdir()
        for name, content in files.items():
            write(project, name, content)

        stacks, _ = detect(project)

        python = by_kind(stacks, "python")
        assert len(python) == 1, expected
        assert python[0].package_manager == expected, expected


def test_python_without_packaging_metadata_is_not_a_python_project(tmp_path):
    write(tmp_path, "script.py", "print('hi')\n")
    write(tmp_path, "tool.py", "x = 1\n")
    make_dir(tmp_path, "src")
    write(tmp_path, "src/main.py", "")

    adapter = PythonAdapter()

    assert adapter.identify(str(tmp_path)) is False
    assert adapter.stack(str(tmp_path)) == []
    assert detect(tmp_path)[0] == []


def test_python_multiple_manifests_are_one_stack(tmp_path):
    write(tmp_path, "pyproject.toml",
          '[project]\nname = "svc"\ndependencies = ["fastapi"]\n')
    write(tmp_path, "requirements.txt", "uvicorn\n")
    write(tmp_path, "requirements-dev.txt", "pytest\n")

    stacks, _ = detect(tmp_path)

    python = by_kind(stacks, "python")
    assert len(python) == 1
    assert python[0].evidence == [
        "pyproject.toml", "requirements-dev.txt", "requirements.txt"]
    assert python[0].framework == "FastAPI"


def test_python_framework_only_from_dependencies(tmp_path):
    """A framework name in prose is not evidence."""
    write(tmp_path, "pyproject.toml",
          '[project]\nname = "notes"\ndescription = "Django FastAPI Flask"\n')

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "python")[0]
    assert stack.framework is None


def test_python_setup_cfg_dependencies(tmp_path):
    write(tmp_path, "setup.cfg", """
[metadata]
name = legacy-app
[options]
python_requires = >=3.8
install_requires =
    django>=4
    gunicorn
""")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "python")[0]
    assert stack.framework == "Django"
    assert stack.version == ">=3.8"
    assert "gunicorn" in stack.tools


def test_python_nested_monorepo_packages(tmp_path):
    write(tmp_path, "packages/api/pyproject.toml",
          '[project]\nname = "api"\ndependencies = ["django"]\n')
    write(tmp_path, "packages/worker/pyproject.toml",
          '[project]\nname = "worker"\n')

    stacks, _ = detect(tmp_path)

    modules = {stack.module for stack in by_kind(stacks, "python")}
    assert modules == {"packages/api", "packages/worker"}


# ----------------------------------------------------------------------
# Unity
# ----------------------------------------------------------------------
def unity_project(root, packages=None, version="2022.3.10f1"):
    make_dir(root, "Assets")
    make_dir(root, "ProjectSettings")
    write(root, "ProjectSettings/ProjectVersion.txt",
          f"m_EditorVersion: {version}\n"
          f"m_EditorVersionWithRevision: {version} (ff3792e53c62)\n")
    write(root, "Packages/manifest.json", json.dumps(
        {"dependencies": packages or {"com.unity.ugui": "1.0.0"}}))


def test_unity_project(tmp_path):
    unity_project(tmp_path, {
        "com.unity.ugui": "1.0.0",
        "com.unity.render-pipelines.universal": "14.0.8",
        "com.unity.inputsystem": "1.7.0",
    })

    stacks, errors = detect(tmp_path)

    assert errors == []
    unity = by_kind(stacks, "unity")
    assert len(unity) == 1
    stack = unity[0]
    assert stack.name == "Unity"
    assert stack.language == "C#"
    assert stack.framework == "Unity"
    assert stack.version == "2022.3.10f1"
    assert {"urp", "input-system"} <= set(stack.tools)
    assert "Packages/manifest.json" in stack.evidence


def test_unity_hdrp_pipeline(tmp_path):
    unity_project(tmp_path, {"com.unity.render-pipelines.high-definition":
                             "14.0.8"})

    stacks, _ = detect(tmp_path)

    assert "hdrp" in by_kind(stacks, "unity")[0].tools


def test_plain_assets_folder_is_not_unity(tmp_path):
    make_dir(tmp_path, "Assets")
    write(tmp_path, "Assets/logo.png", b"\x89PNG")
    write(tmp_path, "README.md", "design assets")

    adapter = UnityAdapter()

    assert adapter.identify(str(tmp_path)) is False
    assert detect(tmp_path)[0] == []


def test_assets_and_projectsettings_without_packages_is_unity(tmp_path):
    make_dir(tmp_path, "Assets")
    make_dir(tmp_path, "ProjectSettings")
    write(tmp_path, "ProjectSettings/ProjectVersion.txt",
          "m_EditorVersion: 2021.3.30f1\n")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "unity")[0]
    assert stack.version == "2021.3.30f1"
    assert stack.confidence < 1.0


def test_unity_partial_markers_only_are_not_unity(tmp_path):
    make_dir(tmp_path, "ProjectSettings")
    write(tmp_path, "ProjectSettings/ProjectVersion.txt",
          "m_EditorVersion: 2021.3.30f1\n")

    assert UnityAdapter().identify(str(tmp_path)) is False


def test_unity_invalid_manifest_keeps_project(tmp_path):
    unity_project(tmp_path)
    write(tmp_path, "Packages/manifest.json", "{not json")

    stacks = UnityAdapter().stack(str(tmp_path))

    assert len(stacks) == 1
    assert stacks[0].version == "2022.3.10f1"


# ----------------------------------------------------------------------
# Web
# ----------------------------------------------------------------------
def test_react_vite_typescript_project(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "^18.2.0", "react-dom": "^18.2.0"},
        {"vite": "^5.0.0", "typescript": "^5.3.0"}))
    write(tmp_path, "vite.config.ts", "export default {}")
    write(tmp_path, "tsconfig.json", "{}")
    write(tmp_path, "pnpm-lock.yaml", "")

    stacks, errors = detect(tmp_path)

    assert errors == []
    web = by_kind(stacks, "web")
    assert len(web) == 1
    stack = web[0]
    assert stack.framework == "React"
    assert stack.language == "TypeScript"
    assert stack.package_manager == "pnpm"
    assert {"vite", "typescript"} <= set(stack.tools)


def test_vue_project_with_yarn(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"vue": "^3.4.0"}, {"@vitejs/plugin-vue": "^5"}))
    write(tmp_path, "vite.config.js", "")
    write(tmp_path, "yarn.lock", "")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "web")[0]
    assert stack.framework == "Vue"
    assert stack.package_manager == "yarn"
    assert stack.language == "JavaScript"


def test_nextjs_from_dependency_and_config(tmp_path):
    write(tmp_path, "package.json", package_json({"next": "14.1.0"}))
    write(tmp_path, "next.config.mjs", "")
    write(tmp_path, "bun.lockb", "")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "web")[0]
    assert stack.framework == "Next.js"
    assert "React" in stack.tools or stack.framework == "Next.js"
    assert stack.package_manager == "bun"


def test_framework_from_config_when_dependency_missing(tmp_path):
    """``next.config.ts`` alone is evidence for Next.js (documented case)."""
    write(tmp_path, "package.json", package_json({"react": "18"}))
    write(tmp_path, "next.config.ts", "")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "web")[0]
    assert stack.framework == "Next.js"


def test_package_json_without_framework(tmp_path):
    write(tmp_path, "package.json", package_json({"lodash": "^4"}))
    write(tmp_path, "package-lock.json", "{}")

    stacks, _ = detect(tmp_path)

    stack = by_kind(stacks, "web")[0]
    assert stack.framework is None
    assert stack.language == "JavaScript"
    assert stack.package_manager == "npm"


def test_typescript_cli_only_is_not_web(tmp_path):
    write(tmp_path, "package.json", package_json({}, {"typescript": "^5"}))
    write(tmp_path, "tsconfig.json", "{}")

    assert WebAdapter().identify(str(tmp_path)) is False


def test_package_manager_field_is_fallback(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "18"}, packageManager="pnpm@8.15.0"))

    stack = by_kind(detect(tmp_path)[0], "web")[0]

    assert stack.package_manager == "pnpm"


# ----------------------------------------------------------------------
# Cross-adapter behaviour: no false positives, multi-stack
# ----------------------------------------------------------------------
def test_python_project_is_not_unity_or_web(tmp_path):
    write(tmp_path, "pyproject.toml",
          '[project]\nname = "x"\ndependencies = ["flask"]\n')

    stacks, _ = detect(tmp_path)

    assert [stack.kind for stack in stacks] == ["python"]


def test_unity_project_is_not_web(tmp_path):
    unity_project(tmp_path)

    stacks, _ = detect(tmp_path)

    assert [stack.kind for stack in stacks] == ["unity"]


def test_web_project_is_not_python(tmp_path):
    write(tmp_path, "package.json", package_json({"react": "18"}))
    write(tmp_path, "package-lock.json", "{}")

    stacks, _ = detect(tmp_path)

    assert [stack.kind for stack in stacks] == ["web"]


def test_python_backend_and_react_frontend(tmp_path):
    write(tmp_path, "backend/requirements.txt", "fastapi\nuvicorn\n")
    write(tmp_path, "frontend/package.json", package_json({"react": "18"}))
    write(tmp_path, "frontend/package-lock.json", "{}")

    stacks, errors = detect(tmp_path)

    assert errors == []
    assert [(s.kind, s.module) for s in stacks] == [
        ("python", "backend"), ("web", "frontend")]
    assert stacks[0].framework == "FastAPI"
    assert stacks[1].framework == "React"


def test_workspace_monorepo_lists_each_package(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"turbo": "^2"}, workspaces=["packages/*"], name="root"))
    write(tmp_path, "pnpm-lock.yaml", "")
    write(tmp_path, "packages/app/package.json",
          package_json({"next": "14"}, name="@shop/app"))
    write(tmp_path, "packages/ui/package.json",
          package_json({"react": "18"}, name="@shop/ui"))

    stacks, _ = detect(tmp_path)

    web = by_kind(stacks, "web")
    assert [(s.name, s.module) for s in web] == [
        ("@shop/app", "packages/app"), ("@shop/ui", "packages/ui")]
    # No merged "React + Next.js" entry, and the container is not an app.
    assert [s.framework for s in web] == ["Next.js", "React"]


def test_workspace_root_with_own_app_is_reported_too(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "18"}, workspaces=["packages/*"], name="root-app"))
    write(tmp_path, "packages/ui/package.json",
          package_json({"vue": "3"}, name="@shop/ui"))

    stacks, _ = detect(tmp_path)

    assert {s.name for s in by_kind(stacks, "web")} == {"root-app", "@shop/ui"}


def test_root_without_markers_but_subdir_projects(tmp_path):
    write(tmp_path, "services/api/pyproject.toml",
          '[project]\nname = "api"\ndependencies = ["django"]\n')
    write(tmp_path, "services/web/package.json",
          package_json({"vue": "3"}, name="web"))
    write(tmp_path, "services/web/pnpm-lock.yaml", "")

    stacks, _ = detect(tmp_path)

    assert [(s.kind, s.framework) for s in stacks] == [
        ("python", "Django"), ("web", "Vue")]


def test_empty_and_plain_directories_return_nothing(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    plain = tmp_path / "plain"
    write(plain, "notes.txt", "hello")
    make_dir(plain, "docs")

    assert detect(empty) == ([], [])
    assert detect(plain) == ([], [])


def test_manifests_inside_ignored_directories_are_skipped(tmp_path):
    write(tmp_path, "node_modules/pkg/package.json",
          package_json({"express": "4"}, name="dep"))
    write(tmp_path, ".venv/lib/pyproject.toml",
          '[project]\nname = "installed"\n')

    assert detect(tmp_path)[0] == []


# ----------------------------------------------------------------------
# Registry behaviour
# ----------------------------------------------------------------------
def test_results_ordered_independently_of_registration_order(tmp_path):
    write(tmp_path, "backend/requirements.txt", "fastapi\n")
    write(tmp_path, "frontend/package.json", package_json({"react": "18"}))
    unity_project(tmp_path, {})
    unity_dir = tmp_path / "game"
    unity_dir.mkdir()
    # The unity project was created at the root; also build a nested one.
    unity_project(unity_dir, {})

    forward = AdapterRegistry()
    for adapter in default_adapters():
        forward.register(adapter)

    reverse = AdapterRegistry()
    for adapter in reversed(default_adapters()):
        reverse.register(adapter)

    first = [stack.to_dict() for stack in forward.detect(str(tmp_path))]
    second = [stack.to_dict() for stack in reverse.detect(str(tmp_path))]

    assert first == second
    kinds = [stack["kind"] for stack in first]
    assert kinds == sorted(kinds)


def test_single_adapter_failure_does_not_stop_others(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")

    class Exploding:
        kind = "python"

        def identify(self, path):
            return True

        def stack(self, path):
            raise RuntimeError("boom")

    registry = AdapterRegistry()
    registry.register(Exploding())
    registry.register(WebAdapter())

    stacks, errors = registry.detect_with_errors(str(tmp_path))

    assert stacks == []
    assert len(errors) == 1
    assert "python adapter failed" in errors[0]
    assert "boom" in errors[0]


def test_multiple_adapter_failures_are_all_recorded(tmp_path):
    make_dir(tmp_path, "x")

    class Broken:
        def __init__(self, kind):
            self.kind = kind

        def stack(self, path):
            raise ValueError(self.kind + " broke")

    registry = AdapterRegistry()
    registry.register(Broken("a"))
    registry.register(Broken("b"))

    stacks, errors = registry.detect_with_errors(str(tmp_path))

    assert stacks == []
    assert len(errors) == 2


def test_registry_detect_is_empty_for_non_project(tmp_path):
    registry = default_registry()

    assert registry.detect(str(tmp_path)) == []
    assert registry.errors == []


def test_registry_keeps_original_api():
    registry = AdapterRegistry()
    adapter = PythonAdapter()

    registry.register(adapter)

    assert registry.list_adapters() == [adapter]


# ----------------------------------------------------------------------
# Robustness: missing, broken, oversized, symlinked, odd paths
# ----------------------------------------------------------------------
def test_missing_path_returns_error_not_exception(tmp_path):
    stacks, errors = detect(tmp_path / "absent")

    assert stacks == []
    assert len(errors) == 1


def test_file_path_is_not_a_directory(tmp_path):
    write(tmp_path, "file.txt", "x")

    stacks, errors = detect(tmp_path / "file.txt")

    assert stacks == []
    assert len(errors) == 1


def test_empty_manifests_do_not_raise(tmp_path):
    write(tmp_path, "pyproject.toml", "")
    write(tmp_path, "package.json", "")
    unity_project(tmp_path)
    write(tmp_path, "Packages/manifest.json", "")

    stacks, errors = detect(tmp_path)

    assert errors == []
    assert by_kind(stacks, "python") and by_kind(stacks, "unity")


def test_corrupt_json_is_tolerated(tmp_path):
    write(tmp_path, "package.json", "{ not json at all ")
    write(tmp_path, "package-lock.json", "{}")

    stack = by_kind(detect(tmp_path)[0], "web")[0]

    assert stack.confidence < 1.0
    assert stack.framework is None


def test_corrupt_toml_is_tolerated(tmp_path):
    write(tmp_path, "pyproject.toml", "[project\nname = broken")
    write(tmp_path, "requirements.txt", "flask\n")

    stacks, errors = detect(tmp_path)

    assert errors == []
    stack = by_kind(stacks, "python")[0]
    assert stack.framework == "Flask"


def test_invalid_utf8_manifest_is_decoded_with_replacement(tmp_path):
    write(tmp_path, "package.json",
          b'{"name": "caf\xe9", "dependencies": {"react": "18"}}')

    stack = by_kind(detect(tmp_path)[0], "web")[0]

    assert stack.framework == "React"


def test_oversized_manifest_is_not_read(tmp_path):
    big = json.dumps({"name": "huge", "padding": "x" * (2 * 1024 * 1024),
                      "dependencies": {"react": "18"}})
    write(tmp_path, "package.json", big)

    adapter = WebAdapter(max_bytes=1024 * 1024)
    stacks = adapter.stack(str(tmp_path))
    reader = ManifestReader(tmp_path, max_bytes=1024 * 1024)

    assert stacks == []
    assert reader.read_text(tmp_path / "package.json") is None


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlink support")
def test_symlinked_manifest_pointing_outside_is_ignored(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    write(outside, "package.json", package_json({"react": "18"}))
    project = tmp_path / "project"
    project.mkdir()
    try:
        os.symlink(outside / "package.json", project / "package.json")
    except OSError:
        pytest.skip("symlinks are not permitted for this account")

    assert WebAdapter().identify(str(project)) is False
    assert detect(project)[0] == []


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlink support")
def test_symlinked_assets_directory_does_not_make_unity(tmp_path):
    outside = tmp_path / "outside"
    make_dir(outside, "Assets")
    make_dir(outside, "ProjectSettings")
    write(outside, "Packages/manifest.json", "{}")
    project = tmp_path / "project"
    project.mkdir()
    try:
        os.symlink(outside / "Assets", project / "Assets")
        os.symlink(outside / "ProjectSettings", project / "ProjectSettings")
    except OSError:
        pytest.skip("symlinks are not permitted for this account")

    assert UnityAdapter().identify(str(project)) is False


def test_special_character_directory_names(tmp_path):
    odd = tmp_path / "我的 项目 [v1] & co"
    odd.mkdir()
    write(odd, "requirements.txt", "django\n")

    stacks, errors = detect(odd)

    assert errors == []
    assert by_kind(stacks, "python")[0].framework == "Django"


def test_detection_never_reads_a_manifest_twice(tmp_path):
    """One adapter run reads each file once, even across candidate dirs."""
    write(tmp_path, "package.json", package_json({"react": "18"}))
    write(tmp_path, "package-lock.json", "{}")
    writes = []

    import app.projects.adapters.manifest_files as mf
    original = mf.ManifestReader._load

    def counting(self, path):
        writes.append(str(path))
        return original(self, path)

    mf.ManifestReader._load = counting
    try:
        WebAdapter().stack(str(tmp_path))
    finally:
        mf.ManifestReader._load = original

    names = [Path(name).name for name in writes]
    # The manifest is read exactly once; the lockfile is evidence by
    # presence only, so it is never opened.
    assert names == ["package.json"]


# ----------------------------------------------------------------------
# Bounded discovery
# ----------------------------------------------------------------------
def test_candidate_directories_are_bounded(tmp_path):
    for index in range(MAX_SUBDIR_PROBES + 15):
        make_dir(tmp_path, f"dir{index:03d}")

    candidates = list(candidate_directories(tmp_path))

    assert len(candidates) == 1 + MAX_SUBDIR_PROBES
    assert candidates[0] == tmp_path


def test_workspace_children_counted_separately_from_subdirs(tmp_path):
    for index in range(MAX_SUBDIR_PROBES):
        make_dir(tmp_path, f"plain{index:02d}")
    make_dir(tmp_path, "packages")
    for index in range(MAX_CHILD_PROBES + 5):
        make_dir(tmp_path, f"packages/pkg{index:02d}")

    names = {path.name for path in candidate_directories(tmp_path)}

    assert sum(1 for name in names if name.startswith("pkg")) == MAX_CHILD_PROBES


def test_nested_probing_is_bounded(tmp_path):
    make_dir(tmp_path, "services")
    for index in range(MAX_NESTED_PROBES + 5):
        make_dir(tmp_path, f"services/svc{index:02d}")

    names = {path.name for path in candidate_directories(tmp_path)}

    assert sum(1 for name in names if name.startswith("svc")) == MAX_NESTED_PROBES


def _tree(root):
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


# ----------------------------------------------------------------------
# TechStack serialisation
# ----------------------------------------------------------------------
def test_tech_stack_round_trip():
    stack = TechStack(kind="web", name="app", evidence=["b.json", "a.json"],
                      confidence=0.9, language="TypeScript", framework="React",
                      package_manager="pnpm", module="apps/web",
                      tools=["vite", "vite", "typescript"])

    restored = TechStack.deserialize_stack(stack.to_dict())

    assert restored == TechStack(
        kind="web", name="app", evidence=["a.json", "b.json"],
        confidence=0.9, language="TypeScript", framework="React",
        package_manager="pnpm", module="apps/web",
        tools=["typescript", "vite"])


def test_serialise_is_stable_and_ordered(tmp_path):
    write(tmp_path, "requirements.txt", "flask\n")
    write(tmp_path, "web/package.json", package_json({"react": "18"}))

    stacks, _ = detect(tmp_path)
    first = json.dumps(TechStack.serialise(stacks), sort_keys=True)
    second = json.dumps(TechStack.serialise(stacks), sort_keys=True)

    assert first == second
    assert json.loads(first)[0]["kind"] == "python"


def test_deserialise_tolerates_bad_data():
    assert TechStack.deserialise(None) == []
    assert TechStack.deserialise("not json") == []
    assert TechStack.deserialise([{"kind": 1}]) == []
    assert TechStack.deserialise({"kind": "web", "name": "x"})[0].name == "x"
    legacy = json.dumps([{"kind": "web", "name": "old",
                          "evidence": ["package.json"]}])
    assert TechStack.deserialise(legacy)[0].name == "old"


def test_empty_fields_serialise_as_null_deterministically(tmp_path):
    write(tmp_path, "package.json", package_json({"react": "18"}))

    payload = TechStack(kind="web", name="bare",
                        evidence=["package.json"], confidence=1.0).to_dict()

    assert payload["framework"] is None
    assert payload["package_manager"] is None
    assert payload["version"] is None
    assert payload["language"] is None


# ----------------------------------------------------------------------
# Performance: bounded work, no pathological slowdown
# ----------------------------------------------------------------------
def test_large_project_with_many_unrelated_directories_is_fast(tmp_path):
    make_dir(tmp_path, "assets")
    for index in range(3000):
        write(tmp_path, f"assets/file{index:04d}.bin", b"x")
    for index in range(200):
        make_dir(tmp_path, f"module{index:03d}/src")
        write(tmp_path, f"module{index:03d}/src/code.py", "x = 1\n")
    write(tmp_path, "requirements.txt", "django\n")

    started = time.perf_counter()
    stacks, errors = detect(tmp_path)
    elapsed = time.perf_counter() - started

    assert errors == []
    assert by_kind(stacks, "python")[0].framework == "Django"
    # Well under a second on a normal machine; generous for slow CI disks.
    assert elapsed < 10.0


def test_no_duplicate_manifest_reads_across_adapters(tmp_path):
    """Python and Web adapters sharing ``pyproject.toml``/``package.json``."""
    write(tmp_path, "pyproject.toml", '[project]\nname = "x"\n')
    write(tmp_path, "package.json", package_json({"react": "18"}))
    write(tmp_path, "package-lock.json", "{}")

    calls = []
    original = ManifestReader._load

    def counting(self, path):
        calls.append(str(path))
        return original(self, path)

    ManifestReader._load = counting
    try:
        detect(tmp_path)
    finally:
        ManifestReader._load = original

    package_reads = [path for path in calls if path.endswith("package.json")]
    # Each adapter has its own reader (its own cache); the Python adapter
    # never looks at package.json at all.
    assert len(package_reads) == 1


def test_directory_tree_is_not_modified(tmp_path):
    write(tmp_path, "package.json", package_json({"react": "18"}))
    write(tmp_path, "backend/requirements.txt", "flask\n")
    unity_project(tmp_path / "game")
    before = _tree(tmp_path)

    detect(tmp_path)

    assert _tree(tmp_path) == before


def test_candidate_directories_skip_symlinks(tmp_path):
    target = tmp_path / "target"
    write(target, "package.json", package_json({"react": "18"}))
    root = tmp_path / "root"
    root.mkdir()
    try:
        os.symlink(target, root / "linked")
    except OSError:
        pytest.skip("symlinks are not permitted for this account")

    names = [path.name for path in candidate_directories(root)]

    assert "linked" not in names


__all__ = []
