"""Registry of project adapters and multi-adapter stack detection.

The registry keeps the original register/list API and adds
:meth:`AdapterRegistry.detect`, which runs every registered adapter over a
project directory, collects what each one recognised, and continues past a
failing adapter. The result is always a list — empty when nothing is
recognised — in a stable order, and it never raises for project content.

P1.4-A adds registration-order queries next to it: :meth:`identify` returns
the first adapter that recognises the directory (or ``None``), and
:meth:`project_stack` adds that adapter's project-level verdict
(:class:`ProjectStack`). ``detect`` keeps its meaning unchanged.

The adapter-side verdict is named ``detect_project_stack`` (P1.4-B-α) so it
is never confused with ``ProjectContextService.detect_stack``, which detects
the multi-entry stack list of a registered project.
"""
from __future__ import annotations

from typing import List, Tuple

from .adapter_base import ProjectAdapter, ProjectStack, TechStack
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

    def identify(self, path: str):
        """The first registered adapter that recognises ``path``, or ``None``.

        ``detect`` above answers a different question (every stack found by
        every adapter, sorted); this one keeps registration order and returns
        the adapter itself, so a later step can ask it for its verdict.
        """
        return self._identify(path, None)

    def _identify(self, path: str, shared):
        for adapter in self.adapters:
            identify = getattr(adapter, "identify", None)
            if not callable(identify):
                continue
            try:
                if shared is not None and "reader" in _reader_parameter(
                        identify):
                    matched = identify(path, shared)
                else:
                    matched = identify(path)
                if matched:
                    return adapter
            except Exception as error:  # noqa: BLE001 - adapters isolated
                self._record(adapter, error)
        return None

    def project_stack(self, path: str):
        """``(adapter, ProjectStack)`` from the first matching adapter.

        Returns ``None`` when no adapter recognises ``path`` or the match has
        no verdict. Never raises for project content: an adapter that raises
        is recorded in :attr:`errors` and the next one is tried.

        One :class:`ManifestReader` is made for ``path`` and handed to the
        matching adapter for both its ``identify`` and its verdict call, so
        a manifest read while recognising is not read again for the verdict.
        """
        shared = None
        try:
            from .adapters.manifest_files import ManifestReader

            shared = ManifestReader(path)
        except (TypeError, ValueError):  # pragma: no cover - defensive
            shared = None
        verdict_answered = [False]
        for adapter in self.adapters:
            identify = getattr(adapter, "identify", None)
            if not callable(identify):
                continue
            try:
                if shared is None:
                    matched = identify(path)
                elif _reader_parameter(identify):
                    matched = identify(path, shared)
                else:
                    matched = identify(path)
                if not matched:
                    continue
            except Exception as error:  # noqa: BLE001 - adapters isolated
                self._record(adapter, error)
                continue
            verdict = self._verdict(adapter, path, shared,
                                    verdict_answered)
            if verdict is None and not verdict_answered[0]:
                # A matching adapter whose verdict *raised* does not end the
                # search: the remaining adapters are still tried (recorded in
                # :attr:`errors`). A verdict of ``None`` without an error is
                # an answer — that adapter matched and has no verdict.
                continue
            return adapter, verdict
        return None

    def _verdict(self, adapter, path: str, shared, answered):
        """The adapter's verdict; ``answered[0]`` is cleared when it raised."""
        verdict_of = getattr(adapter, "detect_project_stack", None)
        answered[0] = True
        if not callable(verdict_of):
            return None
        try:
            if shared is not None and _reader_parameter(verdict_of):
                return verdict_of(path, shared)
            return verdict_of(path)
        except Exception as error:  # noqa: BLE001 - adapters isolated
            self._record(adapter, error)
            answered[0] = False
            return None

    @staticmethod
    def module_root(adapter, path: str) -> str:
        """The directory a project found at ``path`` is actually rooted at.

        An adapter probes the registered folder *and* a bounded set of
        directories below it (``candidate_directories``), so a container
        folder such as ``D:/mon`` holding ``D:/mon/DFHMI03`` yields a
        verdict for the child. The verdict's stacks carry that child in
        their ``module``; evidence paths are spelled relative to it
        (``ManifestReader.relative``). The root-most stack is the project,
        so the answer is the folder the project would be registered at,
        with the caller's spelling kept (a relative path stays relative).
        """
        import os

        stacks_of = getattr(adapter, "stack", None)
        if not callable(stacks_of):
            return path
        try:
            stacks = stacks_of(path)
        except Exception:  # noqa: BLE001 - adapters isolated
            return path
        modules = [getattr(stack, "module", None) or ""
                   for stack in stacks or ()]
        module = next((item for item in modules if not item), None)
        if module is None:
            module = next(iter(modules), "")
        if not module:
            return path
        try:
            return os.path.normpath(os.path.join(str(path), module))
        except (TypeError, ValueError):  # pragma: no cover - defensive
            return path

    def _record(self, adapter, error: Exception) -> None:
        label = getattr(adapter, "kind", None) or type(adapter).__name__
        self.errors.append(
            f"{label} adapter failed: {error.__class__.__name__}: {error}")


def _reader_parameter(method) -> bool:
    """Whether ``method`` accepts the optional shared-reader keyword.

    Built-in adapters do; a protocol-legacy adapter without the parameter
    still works, it just gets no reader (and no sharing) for this call.
    """
    import inspect

    try:
        parameters = inspect.signature(method).parameters
    except (TypeError, ValueError):  # pragma: no cover - exotic callables
        return False
    return "reader" in parameters


def default_registry() -> AdapterRegistry:
    """A registry with the built-in Python, Unity and Web adapters."""
    from .adapters import default_adapters

    registry = AdapterRegistry()
    for adapter in default_adapters():
        registry.register(adapter)
    return registry


__all__ = ["AdapterRegistry", "default_registry"]
