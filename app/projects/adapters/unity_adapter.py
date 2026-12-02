"""Unity project adapter.

A Unity project needs at least two of the three structural markers —
``Assets/``, ``ProjectSettings/`` (directory) and ``Packages/manifest.json``
— *and* at least one Unity-specific marker (``ProjectSettings/``,
``Packages/manifest.json`` or ``ProjectSettings/ProjectVersion.txt``). A
plain folder called ``Assets`` therefore never leads to a Unity verdict.

Version comes from ``ProjectSettings/ProjectVersion.txt``
(``m_EditorVersion: 2022.3.10f1``). Packages from
``Packages/manifest.json``; a universal (URP) or high-definition (HDRP)
render pipeline is reported in ``tools`` only when the package is declared.

The detected stack is ``C#`` (``language="C#"``) with ``framework="Unity"``;
a Unity project is *not* a Web project even when it contains packages.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..adapter_base import (ProjectStack, TechStack,
                            project_stack_from_evidence)
from .manifest_files import DEFAULT_MAX_BYTES, ManifestReader, reader_for

UNITY_VERSION_RE = re.compile(r"m_EditorVersion:\s*(\S+)")
UNITY_VERSION_WITH_REVISION_RE = re.compile(
    r"m_EditorVersionWithRevision:\s*(\S+)\s*\(([^)]+)\)")

#: Package name → reported tool label.
PIPELINE_PACKAGES: Dict[str, str] = {
    "com.unity.render-pipelines.universal": "urp",
    "com.unity.render-pipelines.high-definition": "hdrp",
    "com.unity.render-pipelines.core": "render-pipelines-core",
    "com.unity.inputsystem": "input-system",
    "com.unity.ugui": "ugui",
    "com.unity.textmeshpro": "textmeshpro",
    "com.unity.cinemachine": "cinemachine",
    "com.unity.timeline": "timeline",
    "com.unity.addressables": "addressables",
    "com.unity.ai.navigation": "ai-navigation",
    "com.unity.modules.physics": "physics",
    "com.unity.xr.management": "xr-management",
    "com.unity.services.core": "unity-services",
    "com.unity.multiplayer.center": "multiplayer",
}

#: Structural markers required for a Unity verdict.
REQUIRED_MARKERS = 2


class UnityAdapter:
    """Recognises Unity projects and reads editor version and packages."""

    kind = "unity"

    def __init__(self, *, max_bytes: int = DEFAULT_MAX_BYTES) -> None:
        self._max_bytes = max_bytes

    # ------------------------------------------------------------------
    def identify(self, path: str,
                 reader: Optional[ManifestReader] = None) -> bool:
        return self._analyse(path, reader)[0] is not None

    def stack(self, path: str,
              reader: Optional[ManifestReader] = None) -> List[TechStack]:
        stack, _errors = self._analyse(path, reader)
        return [stack] if stack is not None else []

    def detect_project_stack(self, path: str, reader: Optional[ManifestReader]
                             = None) -> Optional[ProjectStack]:
        """The Unity stack as a :class:`ProjectStack`.

        A Unity project declares no script entry points that the manifests
        record, so ``entry_points`` is empty; the editor version stays in
        the stack's ``version`` and is never reported as a Python version.
        """
        return project_stack_from_evidence(self.stack(path, reader))

    # ------------------------------------------------------------------
    def _analyse(self, path: str,
                 shared: Optional[ManifestReader] = None
                 ) -> Tuple[Optional[TechStack], List[str]]:
        from .layout import candidate_directories, module_roots

        #         # A caller-supplied reader over the same root is used as is, so
        # ProjectVersion.txt / manifest.json that identify() already parsed
        # are read back from its cache, not opened a second time.
        reader = reader_for(path, shared, self._max_bytes)
        for directory in candidate_directories(path):
            stack, errors = self._analyse_directory(directory, reader)
            if stack is not None:
                reader.module_roots(module_roots(reader.root, [directory]))
                return stack, errors
        return None, []

    def _analyse_directory(self, directory: Path, reader: ManifestReader
                           ) -> Tuple[Optional[TechStack], List[str]]:
        assets = reader.directory(directory, "Assets")
        settings = reader.directory(directory, "ProjectSettings")
        packages_dir = reader.directory(directory, "Packages")
        manifest_path = reader.find(packages_dir, "manifest.json")
        version_path = reader.find(settings, "ProjectVersion.txt")

        markers = sum((assets is not None, settings is not None,
                       manifest_path is not None))
        unity_specific = settings or manifest_path is not None or \
            version_path is not None
        if markers < REQUIRED_MARKERS or not unity_specific:
            return None, []

        errors: List[str] = []
        evidence: List[str] = []
        if assets is not None:
            evidence.append(reader.relative(assets))
        if settings is not None:
            evidence.append(reader.relative(settings))
        if manifest_path is not None:
            evidence.append(reader.relative(manifest_path))
        if version_path is not None:
            evidence.append(reader.relative(version_path))

        version: Optional[str] = None
        if version_path is not None:
            text = reader.text(version_path)
            if text is None:
                errors.append("ProjectVersion.txt could not be read")
            else:
                version = _parse_unity_version(text)
                if version is None:
                    errors.append("ProjectVersion.txt has no m_EditorVersion")

        packages: Dict[str, Any] = {}
        if manifest_path is not None:
            data = reader.read_json(manifest_path)
            if data is None:
                errors.append("Packages/manifest.json is not valid JSON")
            elif isinstance(data, dict):
                packages = data.get("dependencies") or {}
                if not isinstance(packages, dict):
                    packages = {}

        tools = sorted({label for package, label in PIPELINE_PACKAGES.items()
                        if package in packages})
        if _has_asmdef(directory, reader):
            tools = sorted(set(tools) | {"asmdef"})
        if packages and "packages-manifest" not in tools:
            tools = sorted(set(tools) | {"packages-manifest"})

        stack = TechStack(
            kind=self.kind,
            name="Unity",
            evidence=sorted(set(evidence)),
            confidence=1.0 if all((assets, settings, manifest_path)) else 0.85,
            language="C#",
            framework="Unity",
            package_manager="unity-package-manager" if packages else None,
            version=version,
            module=_module_of(directory, reader.root),
            tools=tools,
        )
        return stack, errors


# ----------------------------------------------------------------------
def _parse_unity_version(text: str) -> Optional[str]:
    """``m_EditorVersion: 2022.3.10f1`` → ``"2022.3.10f1"`` (revision dropped)."""
    match = UNITY_VERSION_WITH_REVISION_RE.search(text) or \
        UNITY_VERSION_RE.search(text)
    if match is None:
        return None
    value = match.group(1).strip()
    return value or None


def _has_asmdef(directory: Path, reader: ManifestReader) -> bool:
    """True when the top level of ``Assets/`` holds ``.asmdef`` files."""
    assets = reader.directory(directory, "Assets")
    if assets is None:
        return False
    try:
        for child in reader.list_dir(assets):
            if child.suffix.lower() == ".asmdef":
                return True
    except OSError:
        return False
    return False


def _module_of(directory: Path, root: Path) -> str:
    try:
        relative = directory.relative_to(root).as_posix()
    except (OSError, ValueError):
        return ""
    return "" if relative == "." else relative


__all__ = ["PIPELINE_PACKAGES", "REQUIRED_MARKERS", "UNITY_VERSION_RE",
           "UnityAdapter"]
