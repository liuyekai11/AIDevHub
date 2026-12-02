"""Python project adapter.

A *Python project* is recognised only from Python packaging metadata:
``pyproject.toml``, ``requirements*.txt``, ``setup.py``, ``setup.cfg``,
``Pipfile``, ``poetry.lock`` or ``uv.lock``. Loose ``.py`` files do not make
a project — a notes folder full of scripts is not a Python project.

Frameworks come from declared dependencies (``[project.dependencies]``,
Poetry dependencies, ``requirements*.txt``, ``Pipfile``), never from a
framework name appearing in prose. Package manager: Poetry (``[tool.poetry]``
or ``poetry.lock``), uv (``uv.lock`` or ``[tool.uv]``), Pipenv (``Pipfile``),
otherwise pip.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from ..adapter_base import (ProjectStack, TechStack, decode_entry_points,
                            encode_entry_points,
                            project_stack_from_evidence)
from .manifest_files import (
    DEFAULT_MAX_BYTES,
    ManifestReader,
    load_ini,
    reader_for,
    load_requirements,
    load_toml,
    split_requirement,
)

#: Framework dependency name → display label. Exclusive "big frameworks":
#: when one is declared the project gets exactly one framework entry.
BIG_FRAMEWORKS = {
    "django": "Django",
    "fastapi": "FastAPI",
    "flask": "Flask",
    "tornado": "Tornado",
    "aiohttp": "aiohttp",
    "starlette": "Starlette",
    "pyramid": "Pyramid",
}

#: Libraries that are reported in ``tools`` rather than as a framework.
TOOL_LIBRARIES = {
    "uvicorn": "uvicorn",
    "gunicorn": "gunicorn",
    "hypercorn": "hypercorn",
    "daphne": "daphne",
    "pydantic": "pydantic",
    "sqlalchemy": "sqlalchemy",
    "alembic": "alembic",
    "celery": "celery",
    "redis": "redis",
    "psycopg2": "psycopg2",
    "psycopg": "psycopg",
    "psycopg2-binary": "psycopg2",
    "asyncpg": "asyncpg",
    "aiosqlite": "aiosqlite",
    "pytest": "pytest",
    "django-rest-framework": "djangorestframework",
    "djangorestframework": "django-rest-framework",
}

#: requirements*.txt files are matched by these exact names.
REQUIREMENTS_FILES = ("requirements.txt", "requirements-dev.txt")


class PythonAdapter:
    """Recognises Python projects and their declared framework stack."""

    kind = "python"

    def __init__(self, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self._max_bytes = max_bytes

    # ------------------------------------------------------------------
    def identify(self, path: str,
                 reader: Optional[ManifestReader] = None) -> bool:
        """True when Python packaging metadata is present under ``path``."""
        return bool(self._manifest_dirs(path, reader))

    def stack(self, path: str,
              reader: Optional[ManifestReader] = None) -> List[TechStack]:
        """One entry per directory that holds Python packaging metadata."""
        return self._analyse(path, reader)

    def detect_project_stack(self, path: str, reader: Optional[ManifestReader]
                             = None) -> Optional[ProjectStack]:
        """The root-most Python stack as a :class:`ProjectStack`."""
        stacks = self._analyse(path, reader)
        return project_stack_from_evidence(stacks,
                                           decode_entry_points(stacks))

    # ------------------------------------------------------------------
    def _analyse(self, path: str,
                 shared: Optional[ManifestReader] = None) -> List[TechStack]:
        """Parse every Python manifest directory once, build both views."""
        stacks: List[TechStack] = []
        for directory, reader, files in self._manifest_dirs(path, shared):
            pyproject = self._toml(reader, files.get("pyproject.toml"))
            stack = self._stack_for(directory, reader, files, pyproject)
            if stack is not None:
                stacks.append(stack)
        return stacks

    @staticmethod
    def _toml(reader: ManifestReader, path: Optional[Path]
              ) -> Optional[Dict[str, Any]]:
        """``load_toml`` on the reader's text, through the reader's cache."""
        text = reader.read_text(path)
        if text is not None:
            reader.remember(path, text)
        return load_toml(text)

    # ------------------------------------------------------------------
    def _manifest_dirs(self, path: str,
                       shared: Optional[ManifestReader] = None):
        """(directory, reader, {name: absolute path}) for each Python manifest dir."""
        from .layout import candidate_directories, module_roots

        found = []
          # One reader for the whole run: its root is the project root, so
        # evidence paths and ``module`` are relative to the project. A
        # caller-supplied reader over the same root is used as is, so what
        # identify() parsed lands in its cache and the verdict reads it
        # back instead of opening the manifest again; a reader over another
        # root is still read through, never written into.
        reader = reader_for(path, shared, self._max_bytes)
        for directory in candidate_directories(path):
            files: Dict[str, Path] = {}
            for name in ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile",
                         "poetry.lock", "uv.lock", *REQUIREMENTS_FILES):
                located = reader.find(directory, name)
                if located is not None:
                    files[name] = located
            if files:
                found.append((directory, reader, files))
        reader.module_roots(module_roots(reader.root,
                                         [directory for directory, _, _
                                          in found]))
        return found

    def _stack_for(self, directory: Path, reader: ManifestReader,
                   files: Dict[str, Path],
                   pyproject: Optional[Dict[str, Any]]
                   ) -> Optional[TechStack]:
        setup_cfg = load_ini(reader.text(files.get("setup.cfg")))
        pipfile = load_ini(reader.text(files.get("Pipfile")))

        dependencies: Set[str] = set()
        requirements_evidence = []
        for name in REQUIREMENTS_FILES:
            if name in files:
                dependencies.update(
                    load_requirements(reader.text(files[name])))
                requirements_evidence.append(reader.relative(files[name]))
        if pipfile:
            for section in ("packages", "dev-packages"):
                dependencies.update(split_requirement(item)
                                    for item in (pipfile.get(section) or {}))
        if pyproject is not None:
            dependencies.update(_pyproject_dependencies(pyproject))
        if setup_cfg:
            dependencies.update(_setup_cfg_dependencies(setup_cfg))
        dependencies.discard(None)  # type: ignore[arg-type]

        project_meta = _project_metadata(pyproject)
        framework = _pick_framework(dependencies)
        package_manager = _package_manager(files, pyproject)
        version = _python_version(pyproject, project_meta, setup_cfg)
        tools = sorted({TOOL_LIBRARIES[name] for name in dependencies
                        if name in TOOL_LIBRARIES})
        if package_manager and package_manager != "pip":
            tools = sorted(set(tools) | {package_manager})

        evidence = sorted(
            [reader.relative(files[name]) for name in files]
            + [item for item in requirements_evidence
               if item not in {reader.relative(files[name]) for name in files}]
        )
        name = _display_name(directory, project_meta, setup_cfg)
        confidence = _confidence(files, framework, dependencies)
        return TechStack(
            kind=self.kind,
            name=name,
            evidence=evidence,
            confidence=confidence,
            language="Python",
            framework=framework,
            package_manager=package_manager,
            version=version,
            module=_module_of(directory, reader.root),
            # The declared script names travel with the entry (encoded in
            # ``tools``) so ``detect_project_stack`` reuses them without a
            # second parse and without changing the stored JSON layout.
            tools=_with_entry_points(tools, _scripts(pyproject)),
        )


def _scripts(pyproject: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """``[project.scripts]`` and Poetry's ``[tool.poetry.scripts]``, merged."""
    if not pyproject:
        return {}
    scripts: Dict[str, Any] = {}
    project = pyproject.get("project")
    if isinstance(project, dict) and isinstance(project.get("scripts"), dict):
        scripts.update(project["scripts"])
    poetry = (pyproject.get("tool") or {}).get("poetry")
    if isinstance(poetry, dict) and isinstance(poetry.get("scripts"), dict):
        scripts.update(poetry["scripts"])
    return scripts


def _with_entry_points(tools: List[str],
                       scripts: Dict[str, Any]) -> List[str]:
    """``tools`` plus the encoded script names, when any are declared."""
    if not scripts:
        return tools
    return sorted(set(tools) | {encode_entry_points(list(scripts))})


# ----------------------------------------------------------------------
# Manifest helpers
# ----------------------------------------------------------------------
def _project_metadata(pyproject: Optional[Dict[str, Any]]
                      ) -> Dict[str, Any]:
    """Merged ``project`` / ``tool.poetry`` table, preferring PEP 621."""
    if not pyproject:
        return {}
    project = pyproject.get("project")
    poetry = (pyproject.get("tool") or {}).get("poetry")
    merged: Dict[str, Any] = {}
    if isinstance(poetry, dict):
        merged.update(poetry)
    if isinstance(project, dict):
        merged.update(project)
    return merged


def _iter_dependency_names(value: Any) -> List[str]:
    """Names from any manifest dependency shape (list or table)."""
    names: List[str] = []
    if isinstance(value, dict):
        for key in value:
            name = split_requirement(key)
            if name:
                names.append(name)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                name = split_requirement(item)
                if name:
                    names.append(name)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                name = split_requirement(item["name"])
                if name:
                    names.append(name)
    elif isinstance(value, str):
        name = split_requirement(value)
        if name:
            names.append(name)
    return names


def _pyproject_dependencies(pyproject: Dict[str, Any]) -> Set[str]:
    names: Set[str] = set()
    project = pyproject.get("project")
    if isinstance(project, dict):
        names.update(_iter_dependency_names(project.get("dependencies")))
        optional = project.get("optional-dependencies")
        if isinstance(optional, dict):
            for group in optional.values():
                names.update(_iter_dependency_names(group))
    poetry = (pyproject.get("tool") or {}).get("poetry")
    if isinstance(poetry, dict):
        names.update(_iter_dependency_names(poetry.get("dependencies")))
        for group in (poetry.get("dev-dependencies"),
                      poetry.get("group")):
            if isinstance(group, dict):
                if "dependencies" in group or any(
                        isinstance(v, dict) for v in group.values()):
                    for value in group.values():
                        if isinstance(value, dict):
                            names.update(_iter_dependency_names(
                                value.get("dependencies")))
                    names.update(_iter_dependency_names(
                        group.get("dependencies")))
    return names


def _setup_cfg_dependencies(cfg: Dict[str, Dict[str, str]]) -> Set[str]:
    names: Set[str] = set()
    options = cfg.get("options") or {}
    for chunk in str(options.get("install_requires") or "").splitlines():
        name = split_requirement(chunk)
        if name:
            names.add(name)
    for group in ("options.extras_require",):
        for value in (cfg.get(group) or {}).values():
            for chunk in str(value or "").splitlines():
                name = split_requirement(chunk)
                if name:
                    names.add(name)
    return names


def _pick_framework(dependencies: Set[str]) -> Optional[str]:
    """The one exclusive framework to report, most specific first."""
    present = [BIG_FRAMEWORKS[name] for name in BIG_FRAMEWORKS
               if name in dependencies]
    if not present:
        return None
    priority = ["Django", "FastAPI", "Flask", "Tornado", "aiohttp",
                "Starlette", "Pyramid"]
    return sorted(present, key=priority.index)[0]


def _package_manager(files: Dict[str, Path],
                     pyproject: Optional[Dict[str, Any]]) -> str:
    tool = (pyproject or {}).get("tool") or {}
    if "uv.lock" in files or "uv" in tool:
        return "uv"
    if "pyproject.toml" in files and isinstance(
            tool.get("poetry"), dict) or "poetry.lock" in files:
        return "poetry"
    if "Pipfile" in files:
        return "pipenv"
    return "pip"


def _python_version(pyproject: Optional[Dict[str, Any]],
                    project_meta: Dict[str, Any],
                    setup_cfg: Optional[Dict[str, Dict[str, str]]]
                    ) -> Optional[str]:
    if pyproject:
        project = pyproject.get("project")
        if isinstance(project, dict) and isinstance(
                project.get("requires-python"), str):
            return project["requires-python"].strip() or None
    for key in ("requires-python", "python_requires"):
        value = project_meta.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if pyproject:
        poetry = (pyproject.get("tool") or {}).get("poetry")
        if isinstance(poetry, dict):
            dependencies = poetry.get("dependencies") or {}
            if isinstance(dependencies, dict):
                value = dependencies.get("python")
                if isinstance(value, str) and value.strip():
                    return value.strip()
    if setup_cfg:
        value = (setup_cfg.get("options") or {}).get("python_requires")
        if value and value.strip():
            return value.strip()
    return None


def _display_name(directory: Path, project_meta: Dict[str, Any],
                  setup_cfg: Optional[Dict[str, Dict[str, str]]]) -> str:
    for key in ("name", "package_name"):
        value = project_meta.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if setup_cfg:
        name = (setup_cfg.get("metadata") or {}).get("name")
        if name and name.strip():
            return name.strip()
    return directory.name or directory.as_posix()


def _module_of(directory: Path, root: Path) -> str:
    try:
        relative = directory.relative_to(root).as_posix()
    except (OSError, ValueError):
        return ""
    return "" if relative == "." else relative


def _confidence(files: Dict[str, Path], framework: Optional[str],
                dependencies: Set[str]) -> float:
    """1.0 for strong metadata + framework evidence; lower otherwise."""
    strong = any(name in files for name in ("pyproject.toml", "setup.py",
                                            "setup.cfg")) or (
        "requirements.txt" in files)
    if not strong:
        return 0.7
    if framework or "pyproject.toml" in files or "setup.py" in files:
        return 1.0
    return 0.85 if dependencies else 0.8


__all__ = ["BIG_FRAMEWORKS", "PythonAdapter", "REQUIREMENTS_FILES",
           "TOOL_LIBRARIES"]
