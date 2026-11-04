"""Base class for project adapters."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Dict, Any


@dataclass
class ProjectInfo:
    name: str
    path: str
    metadata: Dict[str, Any] | None = None


class ProjectAdapter(Protocol):
    def identify(self, path: str) -> bool:
        """Return True if the adapter recognizes a project at the path."""

    def read_info(self, path: str) -> ProjectInfo:
        """Read project metadata and return ProjectInfo."""

    def git_status(self, path: str) -> Dict[str, Any]:
        """Return Git status summary for the project path."""
