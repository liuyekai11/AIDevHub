"""Registry for project adapters (simple)."""
from __future__ import annotations

from typing import List
from .adapter_base import ProjectAdapter


class AdapterRegistry:
    def __init__(self):
        self.adapters: List[ProjectAdapter] = []

    def register(self, adapter: ProjectAdapter):
        self.adapters.append(adapter)

    def list_adapters(self) -> List[ProjectAdapter]:
        return list(self.adapters)
