"""P1.4-B4: the Context Builder assembles :class:`ProjectContext`.

Every test feeds already-loaded records (or plain mappings) straight to the
builder; nothing here opens a database, a filesystem or Git.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta

import pytest

from app.projects.adapter_base import TechStack
from app.projects.context import (
    GitSnapshotRecord,
    KnowledgeRecord,
    ProfileRecord,
    ProjectRecord,
)
from app.projects.context_builder import (
    CONTEXT_BUILDER_VERSION,
    ContextBudget,
    ContextBuilder,
    ContextBuilderInputError,
)
from app.projects.project_context import (
    CONTEXT_FIELDS,
    CONTEXT_SCHEMA_VERSION,
    KNOWLEDGE_COMPLETE,
    KNOWLEDGE_PARTIAL,
    ProjectContext,
    ProjectBasicInfo,
)


# ----------------------------------------------------------------------
# Fixtures / builders
# ----------------------------------------------------------------------
def _project(project_id=1, **overrides):
    fields = dict(id=project_id, name="demo", path=r"D:\work\demo",
                  enabled=True, project_type="unknown",
                  created_at=datetime(2026, 1, 1, 8, 0),
                  updated_at=datetime(2026, 2, 1, 9, 30),
                  last_scan_at=datetime(2026, 2, 2, 10, 0))
    fields.update(overrides)
    return ProjectRecord(**fields)


def _stack(**overrides):
    fields = dict(kind="python", name="Django", evidence=["requirements.txt"],
                  confidence=1.0, language="Python", framework="Django",
                  package_manager="pip", version=">=3.11", module="",
                  tools=["pip"])
    fields.update(overrides)
    return TechStack(**fields)


def _summary(**overrides):
    summary = {
        "scanner_version": "1.0",
        "project_root": r"D:\work\demo",
        "files_scanned": 12,
        "total_bytes": 4096,
        "directories_scanned": 3,
        "truncated": False,
        "budget_hit": None,
        "elapsed_seconds": 0.01,
        "directory_tree": {"ROOT": {"dirs": ["src", "tests"],
                                    "files": ["main.py"]}},
        "extension_counts": {".py": 10, ".md": 2},
        "extension_bytes": {".py": 4000, ".md": 96},
        "category_counts": {"code": 10, "docs": 2},
        "entry_files": ["main.py"],
        "manifest_files": ["requirements.txt"],
        "ignored_dirs": ["__pycache__"],
        "errors": [],
        "error_count": 0,
    }
    summary.update(overrides)
    return summary


def _profile(**overrides):
    fields = dict(id=7, project_id=1,
                  detected_stack=TechStack.serialise([_stack()]),
                  structure_summary=_summary(),
                  metadata={"scan_run_id": 3, "scanner_version": "1.0"},
                  created_at=datetime(2026, 1, 2),
                  updated_at=datetime(2026, 2, 2, 10, 0))
    fields.update(overrides)
    return ProfileRecord(**fields)


def _status(**overrides):
    status = {
        "analyzer_version": "1.0",
        "is_repo": True,
        "is_detached": False,
        "is_dirty": True,
        "modified": 2,
        "added": 1,
        "deleted": 0,
        "untracked": 3,
        "ahead": 1,
        "behind": 2,
        "upstream": "origin/main",
        "errors": [],
        "error_count": 0,
    }
    status.update(overrides)
    return status


def _snapshot(**overrides):
    fields = dict(id=11, project_id=1, branch="main",
                  commit_hash="a" * 40,
                  status_summary=json.dumps(_status(), sort_keys=True),
                  remote_url="https://github.com/owner/repo.git",
                  captured_at=datetime(2026, 2, 3, 11, 0))
    fields.update(overrides)
    return GitSnapshotRecord(**fields)


def _knowledge(count=3, **overrides):
    entries = []
    for index in range(1, count + 1):
        moment = datetime(2026, 1, 1) + timedelta(days=index - 1)
        fields = dict(id=index, project_id=1, knowledge_type="architecture",
                      title=f"Entry {index}", content=f"Body {index}",
                      created_at=moment, updated_at=moment)
        if index == 1:
            fields.update(overrides)
        entries.append(KnowledgeRecord(**fields))
    return entries


def _full_context(**kwargs):
    kwargs.setdefault("project", _project())
    kwargs.setdefault("profile", _profile())
    kwargs.setdefault("knowledge", _knowledge())
    kwargs.setdefault("git_snapshot", _snapshot())
    return ContextBuilder().build(**kwargs)


# ----------------------------------------------------------------------
# 1. Basic construction
# ----------------------------------------------------------------------
def test_complete_context_has_every_section():
    context = _full_context()

    assert context.schema_version == CONTEXT_SCHEMA_VERSION
    assert context.project.project_id == 1
    assert context.profile.present is True
    assert [entry.id for entry in context.knowledge] == [1, 2, 3]
    assert [stack.kind for stack in context.technical_stack] == ["python"]
    assert context.git.present is True and context.git.branch == "main"
    assert context.structure.available is True
    assert context.metadata.builder_version == CONTEXT_BUILDER_VERSION
    assert context.warnings == []
    assert context.knowledge_completeness == KNOWLEDGE_COMPLETE


def test_json_has_documented_top_level_fields():
    data = json.loads(_full_context().to_json())

    assert tuple(sorted(data)) == tuple(sorted(CONTEXT_FIELDS))
    assert data["schema_version"] == CONTEXT_SCHEMA_VERSION


def test_project_only_is_a_valid_context():
    context = ContextBuilder().build(_project())

    assert context.profile.present is False
    assert context.knowledge == []
    assert context.technical_stack == []
    assert context.git.present is False
    assert context.structure.available is False
    assert any("profile" in item for item in context.warnings)
    assert any("knowledge" in item for item in context.warnings)
    assert any("git" in item for item in context.warnings)


def test_project_basics_are_copied_from_the_record():
    context = ContextBuilder().build(_project())

    basic = context.project.to_dict()
    assert basic["project_id"] == 1
    assert basic["name"] == "demo"
    assert basic["path"] == r"D:\work\demo"
    assert basic["project_type"] == "unknown"
    assert basic["description"] is None
    assert basic["created_at"] == "2026-01-01T08:00:00"
    assert basic["last_scan_at"] == "2026-02-02T10:00:00"
    assert basic["archived"] is False


def test_archived_project_is_reported_as_archived():
    project = _project(archived_at=datetime(2026, 3, 1))

    context = ContextBuilder().build(project)

    assert context.project.archived is True


@pytest.mark.parametrize("missing", ["profile", "knowledge", "git_snapshot"])
def test_each_missing_source_only_affects_its_own_section(missing):
    kwargs = dict(project=_project(), profile=_profile(),
                  knowledge=_knowledge(), git_snapshot=_snapshot())
    kwargs[missing] = None

    context = ContextBuilder().build(**kwargs)

    assert context.project.project_id == 1
    field = {"profile": "profile", "knowledge": "knowledge",
             "git_snapshot": "git"}[missing]
    section = getattr(context, field)
    assert (section == [] if missing == "knowledge"
            else section.present is False or getattr(
                section, "available", True) is False)


def test_missing_detected_stack_leaves_stack_list_empty():
    context = ContextBuilder().build(_project(),
                                     _profile(detected_stack=None))

    assert context.technical_stack == []
    assert context.profile.present is True


def test_missing_structure_summary_warns_and_degrades():
    context = ContextBuilder().build(_project(),
                                     _profile(structure_summary=None))

    assert context.structure.available is False
    assert context.profile.structure_summary is None
    assert any("structure summary" in item for item in context.warnings)


def test_unset_and_none_behave_identically():
    unset_context = ContextBuilder().build(_project())
    none_context = ContextBuilder().build(_project(), None, None, None)

    assert unset_context.to_json() == none_context.to_json()


# ----------------------------------------------------------------------
# 2. Multi-source combinations
# ----------------------------------------------------------------------
def _stack_context(kind, stacks, module=""):
    profile = _profile(detected_stack=TechStack.serialise(stacks))
    return ContextBuilder().build(_project(project_type=kind), profile)


def test_python_project_context():
    context = _stack_context("python", [_stack()])

    entry = context.technical_stack[0]
    assert (entry.kind, entry.language, entry.framework,
            entry.package_manager) == ("python", "Python", "Django", "pip")
    assert entry.evidence == ("requirements.txt",)
    assert entry.confidence == 1.0


def test_unity_project_context():
    unity = TechStack(kind="unity", name="Unity", language="C#",
                      framework="Unity", version="2022.3.10f1",
                      evidence=["ProjectSettings/ProjectVersion.txt",
                                "Packages/manifest.json"],
                      tools=["urp"], confidence=1.0)
    context = _stack_context("unity", [unity])

    entry = context.technical_stack[0]
    assert entry.language == "C#"
    assert entry.version == "2022.3.10f1"
    assert entry.tools == ("urp",)
    assert len(entry.evidence) == 2


def test_web_project_context():
    web = TechStack(kind="web", name="app", language="TypeScript",
                    framework="Next.js", package_manager="pnpm",
                    evidence=["package.json", "next.config.ts"],
                    tools=["typescript"], confidence=1.0)
    context = _stack_context("web", [web])

    entry = context.technical_stack[0]
    assert (entry.framework, entry.language, entry.package_manager) == (
        "Next.js", "TypeScript", "pnpm")


def test_multi_stack_context_keeps_every_entry():
    stacks = [
        _stack(),
        TechStack(kind="web", name="fe", evidence=["frontend/package.json"],
                  confidence=1.0, language="JavaScript", framework="React",
                  package_manager="npm", module="frontend"),
    ]
    context = _stack_context("unknown", stacks)

    assert [(entry.kind, entry.module) for entry in context.technical_stack] \
        == [("python", ""), ("web", "frontend")]


def test_context_with_knowledge_git_and_stack_together():
    context = _full_context()

    assert len(context.knowledge) == 3
    assert context.git.ahead == 1 and context.git.behind == 2
    assert context.technical_stack[0].framework == "Django"
    assert context.structure.files_scanned == 12
    assert context.metadata.counts["tech_stacks"] == 1
    assert context.metadata.counts["knowledge_entries"] == 3


# ----------------------------------------------------------------------
# 3. Data integrity
# ----------------------------------------------------------------------
def test_knowledge_content_is_preserved_verbatim():
    entries = _knowledge(count=2, knowledge_type="decision",
                         title="Use SQLite", content="Until v2 — then Postgres")

    context = ContextBuilder().build(_project(), knowledge=entries)

    first = context.knowledge[0].to_dict()
    assert first == {
        "id": 1, "knowledge_type": "decision", "title": "Use SQLite",
        "content": "Until v2 — then Postgres",
        "created_at": "2026-01-01T00:00:00",
        "updated_at": "2026-01-01T00:00:00",
    }


def test_empty_knowledge_content_is_kept_not_dropped():
    entries = _knowledge(count=1, content=None)

    context = ContextBuilder().build(_project(), knowledge=entries)

    assert len(context.knowledge) == 1
    assert context.knowledge[0].content is None


def test_automatic_data_is_separated_from_user_knowledge():
    context = _full_context()

    knowledge_titles = {entry.title for entry in context.knowledge}
    stack_names = {stack.name for stack in context.technical_stack}
    assert not knowledge_titles & stack_names
    assert context.metadata.sources["knowledge"] == "knowledge"
    assert context.metadata.sources["structure"] == "scanner (via profile)"
    assert context.metadata.sources["git"] == "git snapshot"


def test_builder_does_not_mutate_inputs():
    project, profile = _project(), _profile()
    knowledge, snapshot = _knowledge(), _snapshot()
    before = copy.deepcopy((project, profile, knowledge, snapshot))

    ContextBuilder(budget=ContextBudget(max_chars=800)).build(
        project, profile, knowledge, snapshot)

    assert (project, profile, knowledge, snapshot) == before
    assert profile.detected_stack[0] == _stack().to_dict()
    assert profile.structure_summary["directory_tree"]


def test_valid_profile_fields_are_not_lost():
    metadata = {"scan_run_id": 3, "scanner_version": "1.0", "custom": "x"}

    context = ContextBuilder().build(_project(),
                                     _profile(metadata=metadata))

    assert context.profile.metadata == metadata
    assert context.profile.updated_at == "2026-02-02T10:00:00"
    assert context.profile.structure_summary["extension_counts"] == {
        ".py": 10, ".md": 2}


def test_structure_totals_are_projected():
    context = _full_context()

    structure = context.structure.to_dict()
    assert structure["scanner_version"] == "1.0"
    assert structure["files_scanned"] == 12
    assert structure["total_bytes"] == 4096
    assert structure["truncated"] is False
    assert structure["category_counts"] == {"code": 10, "docs": 2}
    assert structure["entry_files"] == ["main.py"]


def test_git_sensitive_information_never_reaches_the_output():
    snapshot = _snapshot(
        remote_url="https://user:s3cret@gitlab.example.com/team/repo.git",
        status_summary=json.dumps(_status(**{
            "upstream": "origin/main"})))
    context = ContextBuilder().build(_project(), git_snapshot=snapshot)

    text = context.to_json()
    assert "s3cret" not in text
    assert "gitlab.example.com/team/repo" not in text
    assert context.git.remote_host == "gitlab.example.com"
    assert "remote_url" not in text


def test_remote_url_is_reduced_to_host_for_each_url_style():
    cases = {
        "git@github.com:owner/repo.git": "github.com",
        "ssh://git@example.org/team/repo.git": "example.org",
        "https://token@dev.azure.com/org/proj": "dev.azure.com",
    }
    for remote, host in cases.items():
        context = ContextBuilder().build(_project(),
                                         git_snapshot=_snapshot(
                                             remote_url=remote))
        assert context.git.remote_host == host, remote


def test_git_status_fields_are_projected():
    context = ContextBuilder().build(_project(), git_snapshot=_snapshot())

    git = context.git.to_dict()
    assert git["snapshot_id"] == 11
    assert git["branch"] == "main"
    assert git["commit_hash"] == "a" * 40
    assert git["is_dirty"] is True
    assert (git["modified"], git["added"], git["deleted"], git["untracked"]) \
        == (2, 1, 0, 3)
    assert (git["ahead"], git["behind"]) == (1, 2)
    assert git["captured_at"] == "2026-02-03T11:00:00"


def test_stack_evidence_is_preserved():
    context = _full_context()

    entry = context.technical_stack[0]
    assert entry.evidence == ("requirements.txt",)
    assert entry.confidence == 1.0
    assert json.loads(context.to_json())["technical_stack"][0]["evidence"] \
        == ["requirements.txt"]


def test_repeated_builds_are_identical():
    project, profile = _project(), _profile()
    knowledge, snapshot = _knowledge(), _snapshot()

    first = ContextBuilder().build(project, profile, knowledge, snapshot)
    second = ContextBuilder().build(project, profile, knowledge, snapshot)

    assert first.to_json() == second.to_json()
    assert first.to_dict() == second.to_dict()


def test_knowledge_order_is_independent_of_input_order():
    entries = _knowledge()
    forward = ContextBuilder().build(_project(), knowledge=entries)
    backward = ContextBuilder().build(_project(), knowledge=entries[::-1])

    assert forward.to_json() == backward.to_json()


def test_serialisation_round_trips_through_json():
    context = _full_context()

    restored = ProjectContext.from_json(context.to_json())

    assert restored.to_dict() == context.to_dict()
    assert restored.to_json() == context.to_json()


def test_round_trip_keeps_partial_knowledge_flag():
    context = ContextBuilder(budget=ContextBudget(max_chars=3_500)).build(
        _project(), _profile(), _knowledge(count=40), _snapshot())

    restored = ProjectContext.from_json(context.to_json())

    assert context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert restored.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert len(restored.knowledge) == len(context.knowledge)
    assert restored.metadata.budget["knowledge_entries_dropped"] > 0


# ----------------------------------------------------------------------
# 4. Exceptions and compatibility
# ----------------------------------------------------------------------
def test_legacy_profile_json_text_is_parsed():
    profile = _profile(structure_summary=json.dumps(_summary()),
                       metadata=json.dumps({"scanner_version": "1.0"}))

    context = ContextBuilder().build(_project(), profile)

    assert context.structure.files_scanned == 12
    assert context.profile.metadata == {"scanner_version": "1.0"}


def test_profile_mapping_without_optional_fields():
    context = ContextBuilder().build(_project(),
                                     {"project_id": 1})

    assert context.profile.present is True
    assert context.profile.updated_at is None
    assert context.technical_stack == []


def test_corrupt_structure_summary_degrades_with_warning():
    context = ContextBuilder().build(
        _project(), _profile(structure_summary="{not json"))

    assert context.structure.available is False
    assert context.profile.present is True
    assert any("structure_summary" in item for item in context.warnings)


def test_structure_summary_of_wrong_type_degrades():
    context = ContextBuilder().build(_project(),
                                     _profile(structure_summary=[1, 2]))

    assert context.structure.available is False
    assert any("unsupported type" in item for item in context.warnings)


def test_malformed_knowledge_entries_are_skipped_and_reported():
    entries = [_knowledge()[0], object(), {"title": "no id"},
               {"id": "1", "title": "string id"}, None]

    context = ContextBuilder().build(_project(), knowledge=entries)

    assert [entry.id for entry in context.knowledge] == [1]
    assert any("unreadable" in item for item in context.warnings)


def test_git_status_summary_with_invalid_json_degrades():
    snapshot = _snapshot(status_summary="not json at all")

    context = ContextBuilder().build(_project(), git_snapshot=snapshot)

    assert context.git.present is True
    assert context.git.branch == "main"
    assert context.git.is_dirty is None
    assert context.git.error_count == 0
    assert any("status summary" in item for item in context.warnings)


def test_git_status_summary_with_wrong_field_types_degrades():
    status = _status(modified="lots", ahead=None, is_repo="yes")
    snapshot = _snapshot(status_summary=json.dumps(status))

    context = ContextBuilder().build(_project(), git_snapshot=snapshot)

    assert context.git.modified is None
    assert context.git.ahead is None
    assert context.git.is_repo is None
    assert context.git.is_dirty is True  # valid fields survive


def test_detected_stack_of_mixed_shapes_keeps_the_valid_entries():
    profile = _profile(detected_stack=[_stack().to_dict(), {"bad": 1}, 42])

    context = ContextBuilder().build(_project(), profile)

    assert [stack.kind for stack in context.technical_stack] == ["python"]
    assert any("dropped" in item for item in context.warnings)


def test_detected_stack_as_json_text_is_accepted():
    profile = _profile(detected_stack=json.dumps(
        [_stack().to_dict()]))

    context = ContextBuilder().build(_project(), profile)

    assert context.technical_stack[0].name == "Django"


def test_one_broken_source_does_not_affect_the_others():
    context = ContextBuilder().build(
        _project(), _profile(structure_summary="{oops"), _knowledge(),
        _snapshot())

    assert context.structure.available is False
    assert len(context.knowledge) == 3
    assert context.git.branch == "main"
    assert context.technical_stack[0].name == "Django"


def test_knowledge_source_of_wrong_type_degrades():
    context = ContextBuilder().build(_project(), knowledge="not a list")

    assert context.knowledge == []
    assert any("knowledge" in item for item in context.warnings)


@pytest.mark.parametrize("bad", [None, "text", 42, object()])
def test_unusable_project_raises_a_clear_error(bad):
    with pytest.raises(ContextBuilderInputError):
        ContextBuilder().build(bad)


def test_project_mapping_form_is_accepted():
    context = ContextBuilder().build({
        "project_id": 5, "name": "mapped", "path": "/tmp/mapped",
        "project_type": "web", "enabled": False})

    assert context.project.project_id == 5
    assert context.project.enabled is False


def test_special_characters_survive_serialisation():
    project = _project(name="项目「测试」", path=r"D:\工作\demo")

    context = ContextBuilder().build(project)
    restored = ProjectContext.from_json(context.to_json())

    assert restored.project.name == "项目「测试」"
    assert restored.project.path == r"D:\工作\demo"


# ----------------------------------------------------------------------
# 5. Budget
# ----------------------------------------------------------------------
def _big_knowledge(count=60, size=400):
    return [KnowledgeRecord(
        id=index, project_id=1, knowledge_type="module",
        title=f"Module {index}", content="x" * size)
        for index in range(1, count + 1)]


def test_budget_not_exceeded_leaves_everything_intact():
    context = ContextBuilder(budget=ContextBudget(max_chars=1_000_000)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    assert context.metadata.budget["applied"] is False
    assert context.knowledge_completeness == KNOWLEDGE_COMPLETE
    assert len(context.knowledge) == 3
    assert not any(item.startswith("budget:") for item in context.warnings)


def test_budget_exceeded_trims_optional_detail():
    unbounded = _full_context()
    # The protected floor of this fixture leaves only a narrow band where
    # trimming an optional section suffices on its own.
    budget = ContextBudget(max_chars=2_839)
    assert unbounded.size() > budget.max_chars

    context = ContextBuilder(budget=budget).build(
        _project(), _profile(), _knowledge(), _snapshot())

    budget_record = context.metadata.budget
    assert budget_record["applied"] is True
    assert budget_record["initial_chars"] >= budget.max_chars
    assert budget_record["trimmed"]
    assert any(item.startswith("budget: trimmed") for item in context.warnings)
    assert len(context.warnings) > len(unbounded.warnings)
    assert context.knowledge_completeness == KNOWLEDGE_COMPLETE
    assert len(context.knowledge) == 3
    assert context.project.to_dict() == unbounded.project.to_dict()
    assert context.metadata.sources == {}


def test_target_below_protected_floor_reports_the_shortfall():
    # Below roughly 2.6k characters the protected core (project basics,
    # user knowledge, the always-on sections and this context's own
    # warnings/bookkeeping) cannot fit. The builder must not hide that.
    unbounded = _full_context()
    budget = ContextBudget(max_chars=1_500)

    context = ContextBuilder(budget=budget).build(
        _project(), _profile(), _knowledge(), _snapshot())

    assert context.size() > budget.max_chars
    assert context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert any("knowledge entries dropped" in item
               for item in context.warnings)
    assert context.project.to_dict() == unbounded.project.to_dict()
    assert context.metadata.budget["final_chars"] == context.size()

def test_optional_metadata_is_trimmed_before_other_sections():
    context = ContextBuilder(budget=ContextBudget(max_chars=1_700)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    assert context.metadata.sources == {}
    assert any(item.startswith("metadata:") for item in
               context.metadata.budget.get("trimmed", []))
    assert context.git.present is True
    assert context.structure.available is True


def test_trim_order_prefers_git_detail_over_structure_and_stacks():
    context = ContextBuilder(budget=ContextBudget(max_chars=1_550)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    trimmed = context.metadata.budget["trimmed"]
    assert "structure" not in trimmed or "git" in trimmed


def test_knowledge_oversize_is_flagged_not_silently_dropped():
    knowledge = _big_knowledge(count=30)

    # The per-entry cap makes an exact fit impossible: after the scan of the
    # tail the builder must also drop enough entries to make room for its own
    # bookkeeping, so some but not all entries are kept.
    context = ContextBuilder(budget=ContextBudget(max_chars=6_000)).build(
        _project(), knowledge=knowledge)

    assert context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert 0 < len(context.knowledge) < 30
    assert context.metadata.budget["knowledge_entries_dropped"] > 0
    assert any("knowledge entries dropped" in item
               for item in context.warnings)


def test_knowledge_is_shortened_at_the_target_when_no_hard_ceiling():
    knowledge = _big_knowledge(count=20)

    # Without ``hard_max_chars`` the target itself is the ceiling. Each
    # entry is ~400 characters and the protected core is ~1.7k, so a 4k
    # target leaves room for some entries but not all twenty.
    context = ContextBuilder(budget=ContextBudget(max_chars=4_000)).build(
        _project(), knowledge=knowledge)

    assert context.knowledge_completeness == KNOWLEDGE_PARTIAL
    assert 0 < len(context.knowledge) < 20
    assert context.size() <= 4_000


def test_knowledge_below_hard_ceiling_is_kept_in_full_above_target():
    knowledge = _big_knowledge(count=20)
    builder = ContextBuilder(budget=ContextBudget(
        max_chars=2_000, hard_max_chars=50_000))

    context = builder.build(_project(), knowledge=knowledge)

    assert context.knowledge_completeness == KNOWLEDGE_COMPLETE
    assert len(context.knowledge) == 20
    assert context.size() <= 50_000
    assert any("knowledge is protected" in item for item in context.warnings)
    assert any("knowledge" in item for item in context.warnings)


def test_target_below_protected_basics_returns_whole_with_warning():
    context = ContextBuilder(budget=ContextBudget(max_chars=300)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    # Project basics alone cannot fit; nothing is hidden, only reported.
    assert context.project.project_id == 1
    assert context.metadata.budget["final_chars"] == context.size()
    assert context.size() > 300
    assert any("budget:" in item for item in context.warnings)


def test_trimming_records_warnings():
    context = ContextBuilder(budget=ContextBudget(max_chars=1_400)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    budget_warnings = [item for item in context.warnings
                       if item.startswith("budget:")]
    assert budget_warnings
    assert context.metadata.counts["warnings"] == len(context.warnings)


def test_projects_basics_and_knowledge_survive_the_harshest_budget():
    context = ContextBuilder(budget=ContextBudget(max_chars=300)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    assert context.project.project_id == 1
    assert context.project.name == "demo"
    assert context.metadata.budget["applied"] is True


def test_same_budget_and_input_give_the_same_result():
    budget = ContextBudget(max_chars=1_600)
    first = ContextBuilder(budget=budget).build(
        _project(), _profile(), _knowledge(), _snapshot())
    second = ContextBuilder(budget=budget).build(
        _project(), _profile(), _knowledge(), _snapshot())

    assert first.to_json() == second.to_json()


def test_per_call_budget_overrides_the_builder_default():
    builder = ContextBuilder(budget=ContextBudget(max_chars=1_000_000))

    context = builder.build(_project(), _profile(), _knowledge(),
                            _snapshot(), budget=ContextBudget(max_chars=1_500))

    assert context.metadata.budget["applied"] is True
    assert context.metadata.budget["max_chars"] == 1_500


def test_budget_metadata_reports_sizes():
    context = ContextBuilder(budget=ContextBudget(max_chars=1_500)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    budget = context.metadata.budget
    assert budget["initial_chars"] >= budget["final_chars"]
    assert budget["final_chars"] == context.size()


def test_invalid_budget_is_rejected():
    with pytest.raises(ValueError):
        ContextBudget(max_chars=-1)
    with pytest.raises(ValueError):
        ContextBudget(max_chars=100, hard_max_chars=50)



# ----------------------------------------------------------------------
# 5b. Scan coverage handed to the model (Task D)
#
# The prompt embeds ``context.to_json()`` verbatim, so what the structure
# section carries is exactly what the model reads. These tests pin the
# fields down in that text, and pin down the trim order: coverage goes
# before the manifest paths and the stack labels, and ``key_files`` goes
# first among the structure detail.
# ----------------------------------------------------------------------
_COVERAGE_SUMMARY = {
    "truncated": True,
    "budget_hit": "bytes",
    "code_first": True,
    "category_counts": {"code": 900, "asset": 40, "other": 10},
    "key_files": {
        "assets/scripts/vehiclecontroller.cs": {"size": 2048,
                                                "mtime": 1700000000.0},
        "assets/scripts/hmiwindow.cs": {"size": 1024,
                                        "mtime": 1700000001.5},
        "packages/manifest.json": {"size": 320, "mtime": 1699999999.0},
    },
}


def _coverage_context(**budget):
    builder = ContextBuilder(budget=ContextBudget(**budget)) if budget \
        else ContextBuilder()
    return builder.build(_project(),
                         _profile(structure_summary=_summary(
                             **_COVERAGE_SUMMARY)),
                         _knowledge(), _snapshot())


def _coverage_build(max_chars):
    return ContextBuilder(budget=ContextBudget(max_chars=max_chars)).build(
        _project(), _profile(structure_summary=_summary(**_COVERAGE_SUMMARY)),
        _knowledge(), _snapshot())


def _section_dict(context):
    return json.loads(context.to_json())["structure"]


def test_scan_coverage_reaches_the_model_prompt():
    context = _coverage_context()

    # What the prompt embeds is ``to_json()``; the model sees these fields.
    prompt_text = context.to_json()
    section = json.loads(prompt_text)["structure"]

    assert section["truncated"] is True
    assert section["budget_hit"] == "bytes"
    assert section["code_first"] is True
    assert section["category_coverage"] == {"code": 900, "asset": 40,
                                            "other": 10}
    assert section["key_files"] == {
        "assets/scripts/vehiclecontroller.cs": {"size": 2048,
                                                "mtime": 1700000000.0},
        "assets/scripts/hmiwindow.cs": {"size": 1024,
                                        "mtime": 1700000001.5},
        "packages/manifest.json": {"size": 320, "mtime": 1699999999.0},
    }
    for field in ("key_files", "category_coverage", "code_first",
                  "truncated", "budget_hit"):
        assert f'"{field}"' in prompt_text


def test_category_coverage_lists_code_first():
    # ``to_json`` sorts keys, so the mapping order is checked on the object
    # itself; its content is what reaches the prompt.
    context = _coverage_context()

    assert list(context.structure.category_coverage)[0] == "code"


def test_key_files_are_bounded_and_sorted_by_path():
    key_files = {f"assets/{index:02d}.asset": {"size": index}
                 for index in range(60, 0, -1)}
    context = ContextBuilder().build(
        _project(), _profile(structure_summary=_summary(
            key_files=key_files)), _knowledge(), _snapshot())

    built = context.structure.key_files
    assert len(built) == 40
    assert list(built) == sorted(built)
    assert list(built)[0] == "assets/01.asset"


def test_key_files_without_a_well_formed_info_map_are_ignored():
    # A non-string path never reaches the section (its sort would raise).
    context = ContextBuilder().build(
        _project(), _profile(structure_summary=_summary(
            key_files={"a.cs": "not a mapping", "b.cs": {"size": 3},
                       "c.cs": {"size": True, "mtime": "x"}})),
        _knowledge(), _snapshot())

    assert context.structure.key_files == {"b.cs": {"size": 3}}


def test_scan_without_coverage_fields_reports_none_not_false():
    context = _full_context()

    assert context.structure.code_first is None
    assert context.structure.category_coverage == {"code": 10, "docs": 2}
    assert context.structure.key_files == {}
    assert context.structure.truncated is False


def test_missing_scan_summary_carries_no_coverage():
    context = ContextBuilder().build(_project(), knowledge=_knowledge())

    assert context.structure.available is False
    assert context.structure.category_coverage == {}
    assert context.structure.code_first is None
    assert context.structure.key_files == {}


def test_trimming_drops_key_files_before_coverage_and_completeness():
    # A target below the untrimmed size but above what the protected core
    # needs forces the structure compaction, the step that removes keys.
    target = _coverage_context().size() - 400
    trimmed = _coverage_build(target)

    assert "structure:structure section (totals kept in profile summary)" in \
        trimmed.metadata.budget["trimmed"]
    section = _section_dict(trimmed)
    assert section["key_files"] == {}
    # The model can still tell the scan was incomplete, and which parts of
    # it the scan reached.
    assert section["truncated"] is True
    assert section["budget_hit"] == "bytes"
    assert section["code_first"] is True
    assert section["category_coverage"] == {"code": 900, "asset": 40,
                                            "other": 10}
    # An empty map after a real trim is not "no key files".
    assert section["key_files_omitted"] is True


def test_key_files_omitted_is_false_when_keys_were_kept():
    context = _coverage_context()

    assert context.structure.key_files_omitted is False
    assert context.structure.key_files


def test_key_files_omitted_is_false_when_the_scan_had_no_keys():
    # The trim runs (the scan summary is wide) but there is nothing to drop,
    # so an empty map keeps its plain meaning: the scan collected no keys.
    summary = _summary(**{key: value for key, value in
                          _COVERAGE_SUMMARY.items() if key != "key_files"})
    context = ContextBuilder(budget=ContextBudget(max_chars=2_900)).build(
        _project(), _profile(structure_summary=summary), _knowledge(),
        _snapshot())

    assert "structure:structure section (totals kept in profile summary)" in \
        context.metadata.budget["trimmed"]
    assert context.structure.key_files == {}
    assert context.structure.key_files_omitted is False


def test_key_files_omitted_survives_the_json_round_trip():
    trimmed = _coverage_build(_coverage_context().size() - 400)

    restored = ProjectContext.from_json(trimmed.to_json())

    assert restored.structure.key_files_omitted is True
    assert restored.to_json() == trimmed.to_json()


def test_repeated_compaction_keeps_the_omitted_flag():
    # ``context.size()`` invokes ``_apply_budget`` twice. If the second pass
    # reset the flag (the keys are already gone by then), the context would
    # end up saying "the scan had no key files". It must stay True.
    trimmed = _coverage_build(_coverage_context().size() - 400)
    assert trimmed.structure.key_files == {}
    assert trimmed.structure.key_files_omitted is True
    trimmed.size()
    assert trimmed.structure.key_files_omitted is True


def test_key_files_omitted_defaults_to_false_on_input():
    context = ContextBuilder().build(_project(), _profile(), _knowledge(),
                                     _snapshot())

    assert context.structure.key_files_omitted is False
    assert context.structure.key_files == {}


def test_new_scan_fields_never_displace_manifests_or_stack_labels():
    untouched = _full_context()
    target = _coverage_context().size() - 400
    trimmed = _coverage_build(target)
    plain = ContextBuilder(budget=ContextBudget(max_chars=target)).build(
        _project(), _profile(), _knowledge(), _snapshot())

    # Manifest paths and stack labels survive exactly as they would have
    # without the new fields: nothing new was trimmed to make room for them.
    assert tuple(trimmed.structure.manifest_files) == ("requirements.txt",)
    assert trimmed.technical_stack[0].tools == ("pip",)
    assert "requirements.txt" in trimmed.to_json()
    assert '"pip"' in trimmed.to_json()
    assert [stack.tools for stack in trimmed.technical_stack] == \
        [stack.tools for stack in plain.technical_stack]
    # Same content as the run without the new fields: the compaction order
    # put manifests after the new fields, never in front of them.
    assert tuple(trimmed.structure.manifest_files) == \
        tuple(plain.structure.manifest_files)
    assert tuple(untouched.structure.manifest_files) == ("requirements.txt",)


def test_compact_structure_keeps_the_fields_that_describe_coverage():
    from app.projects.context_builder import _compact_structure
    from app.projects.project_context import StructureSection

    section = StructureSection(
        available=True, files_scanned=963, total_bytes=274_286_875,
        directories_scanned=4, truncated=True, budget_hit="bytes",
        key_files={"a.cs": {"size": 1}}, category_coverage={"code": 867},
        code_first=True)

    compact = _compact_structure(section)

    assert compact["key_files"] == {}
    assert compact["category_coverage"] == {"code": 867}
    assert compact["code_first"] is True
    assert compact["truncated"] is True
    assert compact["budget_hit"] == "bytes"


# ----------------------------------------------------------------------
# 6. Architecture boundaries
# ----------------------------------------------------------------------
def test_builder_never_opens_a_database_session(monkeypatch):
    import sqlalchemy.orm

    def _explode(*_args, **_kwargs):
        raise AssertionError("the builder must not open a session")

    monkeypatch.setattr(sqlalchemy.orm.Session, "__init__", _explode)
    context = _full_context()

    assert context.project.project_id == 1


def test_builder_never_calls_scanner_git_or_adapters(monkeypatch):
    from app.projects import scanner, git_analyzer
    from app.projects.adapters import stack_detector

    def _explode(*_args, **_kwargs):
        raise AssertionError("the builder must not run collectors")

    monkeypatch.setattr(scanner.ProjectScanner, "scan", _explode)
    monkeypatch.setattr(git_analyzer.GitAnalyzer, "analyze", _explode)
    monkeypatch.setattr(stack_detector.StackDetector, "detect", _explode)

    context = _full_context()

    assert context.git.branch == "main"


def test_builder_never_subprocesses():
    import app.projects.context_builder as module

    source = open(module.__file__, encoding="utf-8").read()
    for forbidden in ("subprocess", "sqlalchemy", "sessionmaker", "open(",
                      "pathlib", "os."):
        assert forbidden not in source, forbidden


def test_builder_never_calls_an_ai_provider(monkeypatch):
    import app.ai

    def _explode(*_args, **_kwargs):
        raise AssertionError("the builder must not call AI")

    for name in ("ProviderManager", "AIService"):
        if hasattr(app.ai, name):
            monkeypatch.setattr(getattr(app.ai, name), "__init__", _explode,
                                raising=False)
    context = _full_context()

    assert context.technical_stack[0].name == "Django"


# ----------------------------------------------------------------------
# 7. ProjectContext itself
# ----------------------------------------------------------------------
def test_from_dict_requires_a_project_section():
    with pytest.raises(ValueError):
        ProjectContext.from_dict({"schema_version": "1.0"})


def test_from_json_rejects_invalid_text():
    with pytest.raises(ValueError):
        ProjectContext.from_json("{not json")


def test_from_dict_tolerates_unknown_and_missing_sections():
    context = ProjectContext.from_dict({
        "schema_version": "1.0",
        "project": {"project_id": 1, "name": "a", "path": "b"},
        "extra_future_field": True,
    })

    assert context.git.present is False
    assert context.knowledge == []
    assert context.project.project_type == "unknown"


def test_project_basic_info_from_dict_accepts_record_layout():
    basic = ProjectBasicInfo.from_dict(
        {"id": 9, "name": "n", "path": "p", "enabled": True,
         "project_type": "web"})

    assert basic is not None and basic.project_id == 9
