"""StackDetector: run the default adapters over one project directory.

``StackDetector.detect(path)`` returns the recognised :class:`TechStack`
entries in the canonical order (see :meth:`TechStack.sort_key`), plus the
errors of any adapter or directory that failed. A failure in one adapter
never prevents the others from running.

This class is the engine; :class:`app.projects.registry.AdapterRegistry`
wraps it for callers that want a registry of custom adapters.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from ..adapter_base import TechStack


class StackDetector:
    """Runs a list of adapters and merges their results safely."""

    def __init__(self, adapters: Optional[Iterable] = None) -> None:
        if adapters is None:
            from . import default_adapters

            adapters = default_adapters()
        self._adapters = list(adapters)

    @property
    def adapters(self) -> List:
        return list(self._adapters)

    def detect(self, path: str) -> Tuple[List[TechStack], List[str]]:
        """Return ``(stacks, errors)``; never raises for project content."""
        try:
            import os

            root = Path(os.path.abspath(str(path)))
        except (TypeError, ValueError):
            return [], ["project path is invalid"]
        if not str(path or "").strip():
            return [], ["project path is empty"]
        try:
            if not (root.is_dir() and not root.is_symlink()):
                return [], [f"project path is not a directory: {root.as_posix()}"]
        except OSError:
            return [], [f"project path is not readable: {root.as_posix()}"]

        stacks: List[TechStack] = []
        errors: List[str] = []
        for adapter in self._adapters:
            label = getattr(adapter, "kind", None) or type(adapter).__name__
            try:
                produced = adapter.stack(str(root)) or []
            except Exception as error:  # noqa: BLE001 - adapters are isolated
                errors.append(
                    f"{label} adapter failed: {error.__class__.__name__}: {error}")
                continue
            for stack in produced:
                if isinstance(stack, TechStack):
                    stacks.append(stack)
                else:
                    errors.append(f"{label} adapter returned an invalid entry")
        return sort_stacks(stacks), errors


def sort_stacks(stacks: Iterable[TechStack]) -> List[TechStack]:
    """Deduplicate and order stacks deterministically."""
    seen = set()
    unique: List[TechStack] = []
    for stack in sorted(stacks, key=TechStack.sort_key):
        key = (stack.kind, stack.module, stack.name, stack.framework)
        if key in seen:
            continue
        seen.add(key)
        unique.append(stack)
    return unique


__all__ = ["StackDetector", "sort_stacks"]
