"""Registry of project adapters and multi-adapter stack detection.

The registry keeps the original register/list API and adds
:meth:`AdapterRegistry.detect`, which runs every registered adapter over a
project directory, collects what each one recognised, and continues past a
failing adapter. The result is always a list — empty when nothing is
recognised — in a stable order, and it never raises for project content.
"""
from __future__ import annotations

from typing import List, Tuple

from .adapter_base import ProjectAdapter, TechStack
from .adapters.stack_detector import StackDetector


class AdapterRegistry:
    def __init__(self):
        self.adapters: List[ProjectAdapter] = []
        self.errors: List[str] = []

    def register(self, adapter: ProjectAdapter):
        self.adapters.append(adapter)

    def list_adapters(self) -> List[ProjectAdapter]:
        return list(self.adapters)

    def detect(self, path: str) -> List[TechStack]:
        """Stacks recognised by every registered adapter, in stable order.

        Never raises: an adapter that fails is recorded in
        :attr:`errors` (cleared at the start of each call) and the remaining
        adapters still run.
        """
        return self.detect_with_errors(path)[0]

    def detect_with_errors(self, path: str) -> Tuple[List[TechStack], List[str]]:
        detector = StackDetector(self.adapters)
        stacks, errors = detector.detect(path)
        self.errors = errors
        return stacks, errors


def default_registry() -> AdapterRegistry:
    """A registry with the built-in Python, Unity and Web adapters."""
    from .adapters import default_adapters

    registry = AdapterRegistry()
    for adapter in default_adapters():
        registry.register(adapter)
    return registry


__all__ = ["AdapterRegistry", "default_registry"]
