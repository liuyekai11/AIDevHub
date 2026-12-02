"""P1.4-A adapter protocol: ``ProjectStack`` and registration-order detection."""
from __future__ import annotations

import pytest

from app.projects.adapter_base import (
    STACK_KINDS,
    ProjectAdapter,
    ProjectInfo,
    ProjectStack,
    TechStack,
)
from app.projects.adapters import default_adapters
from app.projects.registry import AdapterRegistry, default_registry


class _Adapter:
    """Minimal adapter: ``identify``/``stack`` results are injected."""

    kind = "fake"

    def __init__(self, name, *, identifies=True, verdict="unset",
                 fails=False):
        self.name = name
        self._identifies = identifies
        self._verdict = verdict
        self._fails = fails
        self.calls = []

    def identify(self, path):
        self.calls.append(("identify", path))
        if self._fails:
            raise RuntimeError("identify exploded")
        return self._identifies

    def read_info(self, path):
        return ProjectInfo(name=self.name, path=path)

    def git_status(self, path):
        return {"branch": None}

    def stack(self, path):
        return []

    def detect_project_stack(self, path):
        self.calls.append(("detect_project_stack", path))
        if self._verdict == "unset":
            return ProjectStack(language="Python", confidence=0.5)
        return self._verdict


def _registry(*adapters):
    registry = AdapterRegistry()
    for adapter in adapters:
        registry.register(adapter)
    return registry


# ----------------------------------------------------------------------
# ProjectStack
# ----------------------------------------------------------------------
def test_project_stack_defaults():
    stack = ProjectStack()
    assert stack.language is None
    assert stack.framework is None
    assert stack.package_manager is None
    assert stack.python_version is None
    assert stack.entry_points == []
    assert stack.confidence == 0.0


def test_project_stack_fields_are_kept():
    stack = ProjectStack(language="Python", framework="Django",
                         package_manager="poetry", python_version="3.12",
                         entry_points=("manage.py",),
                         confidence=0.75)
    assert stack.entry_points == ["manage.py"]
    assert stack.to_dict() == {
        "language": "Python",
        "framework": "Django",
        "package_manager": "poetry",
        "python_version": "3.12",
        "entry_points": ["manage.py"],
        "confidence": 0.75,
    }
    assert ProjectStack.from_dict(stack.to_dict()) == stack


def test_project_stack_round_trip_is_tolerant():
    assert ProjectStack.from_dict(None) is None
    assert ProjectStack.from_dict("nope") is None
    restored = ProjectStack.from_dict(
        {"language": "Web", "confidence": "bad", "entry_points": None})
    assert restored == ProjectStack(language="Web", confidence=0.0)


def test_project_stack_is_distinct_from_tech_stack():
    assert ProjectStack is not TechStack
    assert not hasattr(ProjectStack(), "kind")
    assert "kind" in TechStack(kind="python", name="Python", evidence=[],
                               confidence=1.0).to_dict()


# ----------------------------------------------------------------------
# Registry: registration-order detection
# ----------------------------------------------------------------------
def test_identify_returns_first_registered_match():
    first = _Adapter("first")
    second = _Adapter("second")
    assert _registry(first, second).identify("/x") is first
    # Order decides, not the adapter's own preference.
    assert _registry(second, first).identify("/x") is second


def test_identify_skips_non_matching_adapters():
    miss = _Adapter("miss", identifies=False)
    hit = _Adapter("hit")
    registry = _registry(miss, hit)
    assert registry.identify("/x") is hit
    assert [call[0] for call in miss.calls] == ["identify"]


def test_identify_returns_none_when_nothing_matches():
    registry = _registry(_Adapter("a", identifies=False),
                         _Adapter("b", identifies=False))
    assert registry.identify("/x") is None
    assert _registry().identify("/x") is None


def test_identify_continues_past_a_failing_adapter():
    broken = _Adapter("broken", fails=True)
    hit = _Adapter("hit")
    registry = _registry(broken, hit)
    first = registry.identify("/x")
    assert first is hit
    assert any("adapter failed: RuntimeError" in error
               for error in registry.errors)
    # A recorded failure is not raised: the call still returns a result.
    assert first is not None


def test_registry_records_failures_without_raising():
    """A failing adapter is recorded on the registry, never raised.

    Each registry instance owns its ``errors`` list (assigned in ``__init__``);
    the new ``identify``/``project_stack`` append to it like the P1.3 detector
    does, so one caller's failures stay on that caller's registry.
    """
    first = _registry(_Adapter("broken", fails=True))
    first.identify("/x")
    assert any("adapter failed: RuntimeError" in error
               for error in first.errors)
    assert _registry().errors == []


def test_identify_skips_adapters_without_identify():
    class _Bare:
        kind = "bare"

    hit = _Adapter("hit")
    assert _registry(_Bare(), hit).identify("/x") is hit


def test_project_stack_pairs_adapter_with_its_verdict():
    hit = _Adapter("hit", verdict=ProjectStack(language="Unity",
                                               confidence=0.9))
    adapter, verdict = _registry(_Adapter("miss", identifies=False),
                                 hit).project_stack("/x")
    assert adapter is hit
    assert verdict.language == "Unity"
    assert verdict.confidence == 0.9


def test_project_stack_returns_none_when_nothing_matches():
    assert _registry(_Adapter("a", identifies=False)).project_stack("/x") is None


def test_project_stack_handles_adapters_without_a_verdict():
    class _NoVerdict(_Adapter):
        detect_project_stack = None

    adapter, verdict = _registry(_NoVerdict("plain")).project_stack("/x")
    assert isinstance(adapter, _NoVerdict)
    assert verdict is None


def test_project_stack_skips_a_failing_verdict():
    broken = _Adapter("broken")

    def _raise(path):
        raise RuntimeError("verdict exploded")

    broken.detect_project_stack = _raise
    hit = _Adapter("hit", verdict=ProjectStack(language="Web"))
    registry = _registry(broken, hit)
    adapter, verdict = registry.project_stack("/x")
    assert adapter is hit
    assert verdict.language == "Web"
    assert any("adapter failed: RuntimeError" in error
               for error in registry.errors)


def test_detect_still_returns_every_stack(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8")
    registry = default_registry()
    stacks = registry.detect(str(tmp_path))
    assert [stack.kind for stack in stacks] == ["python"]
    assert registry.identify(str(tmp_path)).kind == "python"
    adapter, verdict = registry.project_stack(str(tmp_path))
    assert adapter.kind == "python"
    assert isinstance(verdict, ProjectStack)
    assert verdict.python_version is None


def test_project_stack_uses_the_adapter_verdict_method(tmp_path):
    """P1.4-B-α: the adapter-side method is ``detect_project_stack``.

    The old name ``detect_stack`` belongs to ``ProjectContextService`` only;
    a registry whose adapter still answers to it returns no verdict.
    """
    class _Legacy(_Adapter):
        detect_project_stack = None

        def detect_stack(self, path):  # the pre-α name; no longer read
            raise AssertionError("detect_stack must not be consulted")

    legacy = _Legacy("legacy")
    adapter, verdict = _registry(legacy).project_stack("/x")
    assert adapter is legacy
    assert verdict is None
    assert [call[0] for call in legacy.calls] == ["identify"]


# ----------------------------------------------------------------------
# Existing adapter interface is unchanged
# ----------------------------------------------------------------------
def test_builtin_adapters_keep_the_original_interface(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8")
    for adapter in default_adapters():
        assert callable(adapter.identify)
        assert isinstance(adapter.identify(str(tmp_path)), bool)
        stacks = adapter.stack(str(tmp_path))
        assert isinstance(stacks, list)
        assert all(isinstance(stack, TechStack) for stack in stacks)
        # Every built-in adapter also answers the new verdict question.
        assert callable(adapter.detect_project_stack)
    assert {adapter.kind for adapter in default_adapters()} == set(
        STACK_KINDS)


def test_protocol_surface_is_declared():
    members = set(getattr(ProjectAdapter, "__protocol_attrs__", ()))
    assert {"identify", "read_info", "git_status", "stack",
            "detect_project_stack"} <= members
    assert "detect_stack" not in members


def test_registry_lists_adapters_in_registration_order():
    first, second = _Adapter("first"), _Adapter("second")
    assert _registry(first, second).list_adapters() == [first, second]
