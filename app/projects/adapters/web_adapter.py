"""Web / Node.js project adapter.

A web project needs web evidence: a ``package.json``, a JavaScript lockfile
(``package-lock.json``, ``yarn.lock``, ``pnpm-lock.yaml``, ``bun.lockb``) or
a framework config (``vite.config.*``, ``next.config.*``, ``nuxt.config.*``,
``angular.json``, ``webpack.config.*``, ``svelte.config.*``, ...). A package
that only uses ``tsc`` with ``typescript`` on its own is not a web project.

Framework, TypeScript and build tools come from ``package.json``
dependencies (and devDependencies); Next.js/Nuxt/Angular/Vite are also
recognised from their config file when the dependency entry is missing.
Node package manager comes from the lockfile, then ``packageManager`` in
``package.json``.

Monorepos: each directory with its own ``package.json`` becomes a separate
entry (``module`` = its relative path). A root ``package.json`` whose
``workspaces`` lists only a directory that *has its own* manifest is treated
as the workspace container, not as an application of its own.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from ..adapter_base import (ProjectStack, TechStack, decode_entry_points,
                            encode_entry_points,
                            project_stack_from_evidence)
from .manifest_files import DEFAULT_MAX_BYTES, ManifestReader, reader_for

#: Lockfile name → package manager.
LOCKFILES: Dict[str, str] = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "yarn.lock": "yarn",
    "pnpm-lock.yaml": "pnpm",
    "bun.lockb": "bun",
    "bun.lock": "bun",
}

#: Framework dependency → display label. Order decides which one is reported
#: in ``framework``; the rest go to ``tools``.
FRAMEWORK_PACKAGES: Tuple[Tuple[str, str], ...] = (
    ("next", "Next.js"),
    ("nuxt", "Nuxt"),
    ("@angular/core", "Angular"),
    ("react", "React"),
    ("vue", "Vue"),
    ("svelte", "Svelte"),
    ("solid-js", "Solid"),
    ("astro", "Astro"),
    ("@remix-run/react", "Remix"),
    ("@sveltejs/kit", "SvelteKit"),
    ("express", "Express"),
    ("koa", "Koa"),
    ("fastify", "Fastify"),
    ("@nestjs/core", "NestJS"),
)

#: Build tools reported in ``tools``.
TOOL_PACKAGES: Dict[str, str] = {
    "vite": "vite",
    "webpack": "webpack",
    "typescript": "typescript",
    "tailwindcss": "tailwindcss",
    "eslint": "eslint",
    "prettier": "prettier",
    "jest": "jest",
    "vitest": "vitest",
    "playwright": "playwright",
    "@playwright/test": "playwright",
    "cypress": "cypress",
    "turbo": "turbo",
    "nx": "nx",
}

#: Config file (exact, lower-cased) → framework label.
CONFIG_FRAMEWORKS: Dict[str, str] = {
    "next.config.js": "Next.js",
    "next.config.mjs": "Next.js",
    "next.config.cjs": "Next.js",
    "next.config.ts": "Next.js",
    "nuxt.config.js": "Nuxt",
    "nuxt.config.ts": "Nuxt",
    "nuxt.config.mjs": "Nuxt",
    "angular.json": "Angular",
    "vite.config.js": "Vite",
    "vite.config.ts": "Vite",
    "vite.config.mjs": "Vite",
    "vite.config.mts": "Vite",
    "vite.config.cjs": "Vite",
    "svelte.config.js": "Svelte",
    "astro.config.mjs": "Astro",
}

#: Non-lock evidence files recognised by exact name.
EVIDENCE_FILES = tuple(sorted(set(CONFIG_FRAMEWORKS) | {
    "tsconfig.json", "package.json"}))

#: Dependencies that make a bare ``package.json`` web evidence. A manifest
#: without a lockfile or config counts only when it declares one of these.
WEB_EVIDENCE_PACKAGES = frozenset(
    {package for package, _ in FRAMEWORK_PACKAGES} | {
        "vite", "webpack", "@vitejs/plugin-react", "@vitejs/plugin-vue",
        "nuxt", "next", "@angular/cli", "react-dom", "react-scripts",
        "@sveltejs/kit", "astro", "parcel", "rollup", "esbuild",
        "tailwindcss",
})

#: ``packageManager`` field pattern: ``"pnpm@8.6.0"``.
PACKAGE_MANAGER_RE = re.compile(r"^\s*([a-z]+)@")

#: Files tried as ``<base>.config.<ext>``.
_CONFIG_EXTS = ("js", "cjs", "mjs", "ts", "mts", "cts")
_CONFIG_BASES = ("vite", "next", "nuxt", "webpack", "svelte", "astro", "rollup")


class WebAdapter:
    """Recognises Node.js / web projects and reads their declared stack."""

    kind = "web"

    def __init__(self, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self._max_bytes = max_bytes

    # ------------------------------------------------------------------
    def identify(self, path: str,
                 reader: Optional[ManifestReader] = None) -> bool:
        return bool(self._analyse(path, reader)[0])

    def stack(self, path: str,
              reader: Optional[ManifestReader] = None) -> List[TechStack]:
        return self._analyse(path, reader)[0]

    def detect_project_stack(self, path: str, reader: Optional[ManifestReader]
                             = None) -> Optional[ProjectStack]:
        """The root-most web stack as a :class:`ProjectStack`.

        ``entry_points`` are the declared ``scripts`` of the project's own
        ``package.json`` (the workspace container's, when the root is one),
        carried on the entries by :func:`stack` — no second read.
        """
        stacks = self._analyse(path, reader)[0]
        return project_stack_from_evidence(stacks,
                                           decode_entry_points(stacks))

    # ------------------------------------------------------------------
    def _analyse(self, path: str, shared: Optional[ManifestReader] = None
                 ) -> Tuple[List[TechStack], List[str]]:
        from .layout import candidate_directories, module_roots

        root_dir = Path(os.path.abspath(str(path)))
        manifest_dirs: List[Tuple[Path, ManifestReader, Dict[str, Path]]] = []
        reader = reader_for(path, shared, self._max_bytes)
        for directory in candidate_directories(path):
            package = reader.find(directory, "package.json")
            locks = {name: reader.find(directory, name)
                     for name in LOCKFILES}
            locks = {name: item for name, item in locks.items()
                     if item is not None}
            configs = {}
            for base in _CONFIG_BASES:
                for extension in _CONFIG_EXTS:
                    name = f"{base}.config.{extension}"
                    located = reader.find(directory, name)
                    if located is not None:
                        configs[name] = located
            extra = {}
            for name in ("tsconfig.json", "angular.json"):
                located = reader.find(directory, name)
                if located is not None:
                    extra[name] = located
            if package is None and not locks and not configs:
                continue
            if package is not None and not locks and not configs:
                # ``package.json`` alone: a manifest is web evidence only
                # when it declares a web framework or build tool. A TS/JS
                # library or CLI with ``tsc`` alone is not a web app.
                probe = self._parse_package(reader, {"package.json": package})
                if not _has_web_evidence(probe.get("dependencies") or {}):
                    continue
            files = {"package.json": package, **locks, **configs, **extra}
            manifest_dirs.append(
                (directory, reader, {k: v for k, v in files.items()
                                     if v is not None}))

        if not manifest_dirs:
            return [], []

        reader.module_roots(module_roots(reader.root,
                                         [directory for directory, _, _
                                          in manifest_dirs]))

        parsed = {}
        for directory, reader, files in manifest_dirs:
            parsed[directory] = self._parse_package(reader, files)

        roots = {directory for directory, _, _ in manifest_dirs}
        container = self._workspace_containers(parsed)
        # A workspace root's lockfile covers every package it lists, so a
        # child without its own lockfile inherits the root's package manager.
        inherited: Dict[Path, Optional[str]] = {}
        for root_dir in container:
            for child in roots - {root_dir}:
                if child not in inherited and _inside(child, root_dir):
                    inherited[child] = parsed[root_dir].get(
                        "package_manager") or None

        # The project's own ``package.json`` (the root, or the workspace
        # container the root is) declares the project's scripts; a container
        # whose children carry their own manifests has no stack of its own,
        # so its scripts ride on the first child's entry.
        owner = next((directory for directory, _, _ in manifest_dirs
                      if directory == root_dir), None)
        entry_points = (parsed[owner].get("entry_points") or ()
                        if owner is not None else ())

        stacks: List[TechStack] = []
        for directory, reader, files in manifest_dirs:
            data = parsed[directory]
            if directory in container and self._container_only(
                    directory, data, roots):
                continue
            stack = self._stack_for(directory, reader, files, data)
            if stack is not None:
                if stack.package_manager is None:
                    stack.package_manager = inherited.get(directory) or \
                        _root_lockfile_manager(root_dir=directory,
                                               manifest_dirs=manifest_dirs)
                if not stacks and entry_points:
                    stack.tools = sorted(set(stack.tools) | {
                        encode_entry_points(list(entry_points))})
                stacks.append(stack)
        return stacks, []

    # ------------------------------------------------------------------
    @staticmethod
    def _parse_package(reader: ManifestReader, files: Dict[str, Path]
                       ) -> Dict[str, Any]:
        data: Any = None
        package = files.get("package.json")
        if package is not None:
            text = reader.text(package)
            if text is not None:
                try:
                    data = json.loads(text)
                except (TypeError, ValueError):
                    data = None
        record: Dict[str, Any] = {
            "valid_json": isinstance(data, dict),
            "present": package is not None,
            "dependencies": {},
            "workspaces": [],
            "package_manager": None,
            "name": None,
            "entry_points": [],
        }
        if not isinstance(data, dict):
            return record
        merged: Dict[str, str] = {}
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            section = data.get(key)
            if isinstance(section, dict):
                for name, version in section.items():
                    if isinstance(name, str):
                        merged[name] = str(version) if version is not None else ""
        record["dependencies"] = merged
        workspaces = data.get("workspaces")
        if isinstance(workspaces, dict):
            workspaces = workspaces.get("packages")
        if isinstance(workspaces, list):
            record["workspaces"] = [str(item) for item in workspaces
                                    if isinstance(item, str)]
        declared = data.get("packageManager")
        if isinstance(declared, str):
            match = PACKAGE_MANAGER_RE.match(declared)
            if match:
                record["package_manager"] = match.group(1).lower()
        name = data.get("name")
        if isinstance(name, str) and name.strip():
            record["name"] = name.strip()
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            record["entry_points"] = sorted(
                str(key) for key in scripts if str(key).strip())
        return record

    @staticmethod
    def _workspace_containers(parsed: Dict[Path, Dict[str, Any]]) -> Set[Path]:
        return {directory for directory, data in parsed.items()
                if data.get("workspaces")}

    @staticmethod
    def _container_only(directory: Path, data: Dict[str, Any],
                        roots: Set[Path]) -> bool:
        """A workspace root with no application of its own.

        A root that declares its own framework/build dependencies is a real
        application and keeps its own entry; a purely structural root is not
        reported as yet another stack.
        """
        if not data.get("workspaces"):
            return False
        own = data.get("dependencies") or {}
        return not _has_web_evidence(own)

    def _stack_for(self, directory: Path, reader: ManifestReader,
                   files: Dict[str, Path], data: Dict[str, Any]
                   ) -> Optional[TechStack]:
        dependencies: Dict[str, str] = data.get("dependencies") or {}
        package_present = "package.json" in files
        config_names = {name.lower() for name in files
                        if ".config." in name.lower() or name.lower()
                        == "angular.json"}

        frameworks: List[Tuple[int, str]] = []
        for order, (package, label) in enumerate(FRAMEWORK_PACKAGES):
            if package in dependencies:
                frameworks.append((order, label))
        config_frameworks: Set[str] = set()
        for config_name in config_names:
            label = CONFIG_FRAMEWORKS.get(config_name)
            if label and label != "Vite":
                config_frameworks.add(label)
        # A framework config (``next.config.ts``) is stronger evidence for
        # the meta-framework than a plain ``react`` dependency is for React,
        # so config-detected frameworks are ordered first.
        config_order = [(0, label) for label in sorted(config_frameworks)
                        if label not in [item[1] for item in frameworks]]
        dependency_order = [(order + 1, label)
                            for order, label in frameworks]
        frameworks = sorted(config_order + dependency_order)

        # Next.js/Nuxt/Angular imply React/Vue as their view layer.
        labels = [label for _, label in frameworks]
        implied = {"Next.js": "React", "Nuxt": "Vue", "Remix": "React"}
        for host in list(labels):
            child = implied.get(host)
            if child and child not in labels:
                labels.append(child)

        tools: Set[str] = set()
        for package, label in TOOL_PACKAGES.items():
            if package in dependencies:
                tools.add(label)
        if "Vite" in config_frameworks:
            tools.add("vite")
        if "typescript" in dependencies or "tsconfig.json" in files:
            tools.add("typescript")
        if not package_present and not data.get("valid_json"):
            tools.add("lockfile-only")

        lockfiles = [name for name in LOCKFILES if name in files]
        package_manager = _package_manager(lockfiles, config_names,
                                           data.get("package_manager"))

        evidence = sorted(reader.relative(path)
                          for name, path in files.items())
        if not evidence:
            return None

        name = data.get("name") or directory.name or directory.as_posix()
        confidence = _confidence(package_present, data.get("valid_json"),
                                 labels, lockfiles, config_names)
        return TechStack(
            kind=self.kind,
            name=name,
            evidence=evidence,
            confidence=confidence,
            language="TypeScript" if "typescript" in tools else "JavaScript",
            framework=labels[0] if labels else None,
            package_manager=package_manager,
            version=None,
            module=_module_of(directory, reader.root),
            tools=sorted(tools),
        )


# ----------------------------------------------------------------------
def _has_web_evidence(dependencies: Dict[str, str]) -> bool:
    return any(name in WEB_EVIDENCE_PACKAGES for name in dependencies)


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _root_lockfile_manager(root_dir: Path,
                           manifest_dirs: List[Tuple[Path, ManifestReader,
                                                    Dict[str, Path]]]
                           ) -> Optional[str]:
    """Lockfile found in this very directory, if any."""
    for directory, _, files in manifest_dirs:
        if directory == root_dir:
            for name in LOCKFILES:
                if name in files:
                    return LOCKFILES[name]
    return None


def _package_manager(lockfiles: List[str], config_names: Set[str],
                     declared: Optional[str]) -> Optional[str]:
    """Lockfile evidence wins; ``packageManager`` is a fallback.

    In a workspace, child packages usually carry no lockfile of their own —
    the single lockfile lives at the workspace root — so a child that
    declares nothing stays ``None`` instead of guessing.
    """
    for name in LOCKFILES:
        if name in lockfiles:
            return LOCKFILES[name]
    if declared:
        return declared
    return None


def _confidence(package_present: bool, valid_json: Any,
                labels: List[str], lockfiles: List[str],
                config_names: Set[str]) -> float:
    if not package_present:
        return 0.6
    if valid_json and labels:
        return 1.0
    if valid_json and (lockfiles or config_names):
        return 0.9
    if valid_json:
        return 0.85
    # package.json exists but could not be parsed: the file itself is the
    # only evidence left.
    return 0.5


def _module_of(directory: Path, root: Path) -> str:
    try:
        relative = directory.relative_to(root).as_posix()
    except (OSError, ValueError):
        return ""
    return "" if relative == "." else relative


__all__ = ["CONFIG_FRAMEWORKS", "EVIDENCE_FILES", "FRAMEWORK_PACKAGES",
           "LOCKFILES", "TOOL_PACKAGES", "WEB_EVIDENCE_PACKAGES",
           "WebAdapter"]
