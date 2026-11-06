"""Built-in project adapters: Python, Unity and Web.

Each adapter is read-only and evidence-based. See
:mod:`app.projects.adapters.manifest_files` for the file-access rules and
:class:`app.projects.adapter_base.TechStack` for the result shape.
"""
from __future__ import annotations

from typing import List

from ..adapter_base import ProjectAdapter
from .manifest_files import DEFAULT_MAX_BYTES, ManifestReader
from .python_adapter import PythonAdapter
from .unity_adapter import UnityAdapter
from .web_adapter import WebAdapter


def default_adapters(max_bytes: int = DEFAULT_MAX_BYTES) -> List[ProjectAdapter]:
    """The built-in adapters, in their stable registration order."""
    return [
        PythonAdapter(max_bytes=max_bytes),
        UnityAdapter(max_bytes=max_bytes),
        WebAdapter(max_bytes=max_bytes),
    ]


__all__ = [
    "DEFAULT_MAX_BYTES",
    "ManifestReader",
    "PythonAdapter",
    "UnityAdapter",
    "WebAdapter",
    "default_adapters",
]
