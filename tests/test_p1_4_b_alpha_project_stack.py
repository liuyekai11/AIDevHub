"""P1.4-B-α: adapter protocol mapping onto ``ProjectStack``.

Each test builds a synthetic project under ``tmp_path`` and runs the real
adapters; nothing on disk is mocked. Every test is offline and touches no
database.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from app.projects.adapter_base import (
    ENTRY_POINT_SEPARATOR,
    ProjectStack,
    TechStack,
    decode_entry_points,
    encode_entry_points,
    is_encoded_control,
    project_stack_from_evidence,
)
from app.projects.adapters import (
    PythonAdapter,
    UnityAdapter,
    WebAdapter,
    default_adapters,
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


def package_json(dependencies=None, scripts=None, **extra) -> str:
    data = {
        "name": extra.pop("name", "app"),
        "version": "1.0.0",
        "dependencies": dependencies or {},
        "devDependencies": extra.pop("dev_dependencies", {}),
    }
    if scripts is not None:
        data["scripts"] = scripts
    data.update(extra)
    return json.dumps(data)


PYPROJECT = """
[project]
name = "demo"
requires-python = ">=3.11"
dependencies = ["fastapi", "uvicorn"]

[project.scripts]
demo = "demo.cli:main"
demo-worker = "demo.worker:run"
"""


class _CountingLoad:
    """Records every ``ManifestReader._load`` call made inside the block."""

    def __init__(self):
        self.paths = []
        self._original = None

    def __enter__(self):
        self._original = ManifestReader._load
        recorded = self.paths
        original = self._original

        # Records the reads that reach the filesystem: the reader caches
        # per file, and the cache sits inside ``_load`` itself, so a call
        # whose key is already cached never touched the disk. The recorded
        # list lives in the closure (an attribute write on ``self`` inside
        # an instance method goes through the descriptor protocol).
        # A reader's cache and its shared reader's cache both count as
        # cached: a shared read is a cache hit, not a disk read.
        def counting(reader, path):
            key = os.path.normcase(os.path.abspath(str(path)))
            was_cached = key in reader._cache or (
                reader._shared is not None and key in reader._shared._cache)
            result = original(reader, path)
            if not was_cached:
                recorded.append(os.path.normcase(str(path)))
            return result

        ManifestReader._load = counting
        return self

    def __exit__(self, *exc_info):
        ManifestReader._load = self._original

    def names(self):
        """File names read, case-folded for Windows/macOS filesystems."""
        return [Path(path).name.casefold() for path in self.paths]


# ----------------------------------------------------------------------
# Python
# ----------------------------------------------------------------------
def test_python_detect_project_stack_fields(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)

    stack = PythonAdapter().detect_project_stack(str(tmp_path))

    assert isinstance(stack, ProjectStack)
    assert stack.language == "Python"
    assert stack.framework == "FastAPI"
    assert stack.package_manager == "pip"
    assert stack.python_version == ">=3.11"
    assert stack.entry_points == ["demo", "demo-worker"]
    assert stack.confidence == 1.0


def test_python_package_manager_and_version_follow_stack(tmp_path):
    write(tmp_path, "pyproject.toml", """
[tool.poetry]
name = "poetry-app"

[tool.poetry.dependencies]
python = "^3.10"
django = "^4.2"
""")
    write(tmp_path, "poetry.lock", "")

    adapter = PythonAdapter()
    evidence = adapter.stack(str(tmp_path))[0]
    stack = adapter.detect_project_stack(str(tmp_path))

    assert stack.package_manager == evidence.package_manager == "poetry"
    assert stack.framework == evidence.framework == "Django"
    assert stack.language == evidence.language
    assert stack.confidence == evidence.confidence
    assert stack.python_version == "^3.10"


def test_python_entry_points_come_from_project_scripts(tmp_path):
    write(tmp_path, "pyproject.toml", """
[project]
name = "demo"
dependencies = []

[tool.poetry.scripts]
legacy = "demo.legacy:main"
""")

    stack = PythonAdapter().detect_project_stack(str(tmp_path))

    # Both PEP 621 and Poetry script tables are declared entry points.
    assert stack.entry_points == ["legacy"]


def test_python_without_scripts_has_no_entry_points(tmp_path):
    write(tmp_path, "pyproject.toml", '[project]\nname = "demo"\n')

    stack = PythonAdapter().detect_project_stack(str(tmp_path))

    assert stack.entry_points == []


def test_python_without_packaging_metadata_returns_none(tmp_path):
    write(tmp_path, "notes.py", "print('hello')")

    assert PythonAdapter().detect_project_stack(str(tmp_path)) is None


# ----------------------------------------------------------------------
# Unity
# ----------------------------------------------------------------------
def unity_project(root) -> None:
    make_dir(root, "Assets")
    make_dir(root, "ProjectSettings")
    write(root, "ProjectSettings/ProjectVersion.txt",
          "m_EditorVersion: 2022.3.10f1\n")
    write(root, "Packages/manifest.json", json.dumps({
        "dependencies": {
            "com.unity.render-pipelines.universal": "14.0.8",
            "com.unity.inputsystem": "1.7.0",
        }}))


def test_unity_detect_project_stack_fields(tmp_path):
    unity_project(tmp_path)

    stack = UnityAdapter().detect_project_stack(str(tmp_path))

    assert isinstance(stack, ProjectStack)
    assert stack.language == "C#"
    assert stack.framework == "Unity"
    assert stack.package_manager == "unity-package-manager"
    assert stack.entry_points == []
    # The editor version is not a Python version.
    assert stack.python_version is None
    assert stack.confidence == 1.0


def test_unity_confidence_matches_stack(tmp_path):
    unity_project(tmp_path)
    (tmp_path / "Packages" / "manifest.json").unlink()

    adapter = UnityAdapter()
    evidence = adapter.stack(str(tmp_path))[0]
    stack = adapter.detect_project_stack(str(tmp_path))

    assert stack.confidence == evidence.confidence == 0.85
    assert stack.framework == "Unity"


def test_plain_assets_folder_returns_none(tmp_path):
    make_dir(tmp_path, "Assets")

    assert UnityAdapter().detect_project_stack(str(tmp_path)) is None


# ----------------------------------------------------------------------
# Web
# ----------------------------------------------------------------------
def test_web_detect_project_stack_fields(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "^18.2.0", "vite": "^5.0.0"},
        scripts={"dev": "vite", "build": "vite build", "test": "vitest"}))
    write(tmp_path, "package-lock.json", "{}")

    stack = WebAdapter().detect_project_stack(str(tmp_path))

    assert isinstance(stack, ProjectStack)
    assert stack.language == "JavaScript"
    assert stack.framework == "React"
    assert stack.package_manager == "npm"
    assert stack.python_version is None
    assert stack.entry_points == ["build", "dev", "test"]


def test_web_typescript_and_framework_match_stack(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"vue": "^3.4.0", "vite": "^5.0.0", "typescript": "^5.3.0"},
        scripts={"dev": "vite"}))
    write(tmp_path, "yarn.lock", "")

    adapter = WebAdapter()
    evidence = adapter.stack(str(tmp_path))[0]
    stack = adapter.detect_project_stack(str(tmp_path))

    assert stack.language == evidence.language == "TypeScript"
    assert stack.framework == evidence.framework == "Vue"
    assert stack.package_manager == evidence.package_manager == "yarn"
    assert stack.confidence == evidence.confidence


def test_web_workspace_container_declares_the_entry_points(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "^18.2.0"},
        scripts={"dev": "vite", "build": "vite build"},
        workspaces=["packages/*"]))
    write(tmp_path, "packages/ui/package.json",
          package_json({"svelte": "^4.0.0"}))

    stack = WebAdapter().detect_project_stack(str(tmp_path))

    # The root is the project; its scripts are the entry points even when
    # the root is also the workspace container.
    assert stack.framework == "React"
    assert stack.entry_points == ["build", "dev"]


def test_web_config_only_project_has_no_verdict(tmp_path):
    """A stray config file recognises the adapter but yields no verdict."""
    write(tmp_path, "vite.config.ts", "export default {}\n")
    adapter = WebAdapter()

    assert adapter.identify(str(tmp_path)) is True
    assert adapter.stack(str(tmp_path)) != []
    assert adapter.detect_project_stack(str(tmp_path)) is None


def test_typescript_cli_only_returns_none(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"typescript": "^5.0.0"}, dev_dependencies={"@types/node": "^20"}))

    assert WebAdapter().detect_project_stack(str(tmp_path)) is None


# ----------------------------------------------------------------------
# Registry
# ----------------------------------------------------------------------
def test_registry_project_stack_returns_the_detecting_adapter(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    registry = default_registry()

    adapter, stack = registry.project_stack(str(tmp_path))

    assert adapter is registry.adapters[0]
    assert isinstance(adapter, PythonAdapter)
    assert stack.language == "Python"
    assert stack.entry_points == ["demo", "demo-worker"]


def test_registry_project_stack_for_unity_and_web(tmp_path):
    unity = tmp_path / "unity"
    web = tmp_path / "web"
    unity.mkdir()
    web.mkdir()
    unity_project(unity)
    write(web, "package.json", package_json({"next": "^14.0.0"},
                                            scripts={"dev": "next dev"}))

    registry = default_registry()
    unity_adapter, unity_stack = registry.project_stack(str(unity))
    web_adapter, web_stack = registry.project_stack(str(web))

    assert unity_adapter is registry.adapters[1]
    assert unity_stack.framework == "Unity"
    assert web_adapter is registry.adapters[2]
    assert web_stack.framework == "Next.js"
    assert web_stack.entry_points == ["dev"]


def test_registry_project_stack_is_none_for_a_plain_directory(tmp_path):
    write(tmp_path, "README.md", "nothing to see")

    assert default_registry().project_stack(str(tmp_path)) is None


def test_every_builtin_adapter_implements_the_verdict():
    for adapter in default_adapters():
        assert callable(getattr(adapter, "detect_project_stack", None))


# ----------------------------------------------------------------------
# One analysis, two views
# ----------------------------------------------------------------------
def test_python_stack_and_verdict_read_each_manifest_once(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    write(tmp_path, "requirements.txt", "fastapi\n")

    with _CountingLoad() as counter:
        PythonAdapter().stack(str(tmp_path))

    assert counter.names() == ["pyproject.toml", "requirements.txt"]


def test_python_verdict_reads_each_manifest_once(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    write(tmp_path, "requirements.txt", "fastapi\n")

    with _CountingLoad() as counter:
        PythonAdapter().detect_project_stack(str(tmp_path))

    assert counter.names() == ["pyproject.toml", "requirements.txt"]


def test_python_verdict_alone_reads_each_manifest_once(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)

    with _CountingLoad() as counter:
        PythonAdapter().detect_project_stack(str(tmp_path))

    assert counter.names() == ["pyproject.toml"]


def test_unity_stack_and_verdict_read_each_manifest_once(tmp_path):
    unity_project(tmp_path)
    adapter = UnityAdapter()

    with _CountingLoad() as counter:
        adapter.stack(str(tmp_path))
    assert counter.names() == ["projectversion.txt", "manifest.json"]

    with _CountingLoad() as counter:
        adapter.detect_project_stack(str(tmp_path))
    assert counter.names() == ["projectversion.txt", "manifest.json"]


def test_web_stack_and_verdict_read_each_manifest_once(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"react": "^18.0.0"}, scripts={"dev": "vite"}))

    with _CountingLoad() as counter:
        WebAdapter().stack(str(tmp_path))

    # The lockfile is evidence by presence only and is never opened.
    assert counter.names() == ["package.json"]

    with _CountingLoad() as counter:
        WebAdapter().detect_project_stack(str(tmp_path))

    assert counter.names() == ["package.json"]


def test_registry_identify_and_verdict_read_each_manifest_once(tmp_path):
    write(tmp_path, "package.json", package_json(
        {"vue": "^3.0.0"}, scripts={"dev": "vite"}))
    registry = default_registry()

    with _CountingLoad() as counter:
        registry.identify(str(tmp_path))
        assert counter.names() == ["package.json"]

    with _CountingLoad() as counter:
        adapter, stack = registry.project_stack(str(tmp_path))

    # A bare ``package.json`` reaches the disk once: identify() parses it
    # through the registry's reader, and the verdict (web evidence probe
    # and entries alike) reads that same reader's cache.
    assert isinstance(adapter, WebAdapter) and stack.framework == "Vue"
    assert counter.names() == ["package.json"]


# ----------------------------------------------------------------------
# Persistence stays unchanged
# ----------------------------------------------------------------------
def test_encoded_entry_points_never_reach_stored_json(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    stacks = PythonAdapter().stack(str(tmp_path))

    assert any(is_encoded_control(tool) for tool in stacks[0].tools)
    stored = TechStack.serialise(stacks)

    # The stored tools are exactly the real tool labels — ``uvicorn`` is a
    # declared dependency — and never the encoding entry.
    assert stored[0]["tools"] == ["uvicorn"]


def test_stored_json_has_no_control_characters(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    write(tmp_path, "requirements.txt", "fastapi==0.110\n")
    write(tmp_path, "vite.config.ts", "export default {}\n")

    for adapter in default_adapters():
        for entry in TechStack.serialise(adapter.stack(str(tmp_path))):
            text = json.dumps(entry, ensure_ascii=False)
            assert not any(ord(char) < 0x20 for char in text)


def test_a_stored_record_round_trips_to_the_same_entries(tmp_path):
    write(tmp_path, "pyproject.toml", PYPROJECT)
    stacks = PythonAdapter().stack(str(tmp_path))

    restored = TechStack.deserialise(TechStack.serialise(stacks))

    assert [stack.to_dict() for stack in restored] == \
        TechStack.serialise(stacks)
    assert all(not any(is_encoded_control(tool) for tool in stack.tools)
               for stack in restored)


# ----------------------------------------------------------------------
# Encoding helpers
# ----------------------------------------------------------------------
def test_encode_and_decode_entry_points_round_trip():
    encoded = encode_entry_points(["build", "dev", "dev", "", "  "])

    assert ENTRY_POINT_SEPARATOR in encoded
    assert "\x00" not in encoded
    stack = TechStack(kind="web", name="app", evidence=[], confidence=1.0,
                      tools=["vite", encoded])
    # Deduplicated and sorted; blank names are dropped, not trimmed.
    assert decode_entry_points([stack]) == ["build", "dev"]


def test_decode_entry_points_without_an_encoded_entry():
    stack = TechStack(kind="web", name="app", evidence=[], confidence=1.0,
                      tools=["vite", "typescript"])
    assert decode_entry_points([stack]) == []
    assert decode_entry_points([]) == []


def test_decode_entry_points_tolerates_bad_records():
    stack = TechStack(kind="web", name="app", evidence=[], confidence=1.0,
                      tools=[None, 3, encode_entry_points([])])
    assert decode_entry_points([stack]) == []


# ----------------------------------------------------------------------
# Verdict helper
# ----------------------------------------------------------------------
def test_from_evidence_returns_none_for_no_entries():
    assert project_stack_from_evidence([]) is None
    assert project_stack_from_evidence(None) is None


def test_from_evidence_copies_the_root_stack():
    first = TechStack(kind="python", name="api", evidence=["pyproject.toml"],
                      confidence=0.85, language="Python",
                      framework="Django", package_manager="poetry",
                      version=">=3.10")
    second = TechStack(kind="python", name="tools", evidence=["x/setup.py"],
                       confidence=1.0, language="Python")

    stack = project_stack_from_evidence([first, second], ["api"])

    assert stack == ProjectStack(language="Python", framework="Django",
                                 package_manager="poetry",
                                 python_version=">=3.10",
                                 entry_points=["api"], confidence=0.85)


def test_from_evidence_hides_a_version_that_is_not_python(tmp_path):
    unity_project(tmp_path)
    stack = project_stack_from_evidence(UnityAdapter().stack(str(tmp_path)))

    assert stack.package_manager == "unity-package-manager"
    assert stack.python_version is None


def test_from_evidence_returns_none_for_an_empty_verdict():
    blank = TechStack(kind="web", name="x", evidence=["vite.config.ts"],
                      confidence=0.5)

    assert project_stack_from_evidence([blank]) is None
