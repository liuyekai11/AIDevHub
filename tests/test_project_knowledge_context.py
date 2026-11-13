"""Task E: user knowledge through the write path into the AI context.

These tests cover the promises behind the "项目知识" page:

* knowledge written through :class:`ProjectContextService` reaches the real
  context the AI layer reads (:class:`ProjectContextReader`), with title,
  type and content verbatim;
* knowledge is project-scoped — one project's entries never appear in
  another's context;
* editing and deleting takes effect on the next read;
* a scan (which writes the scanner-owned profile columns) never overwrites
  user knowledge, and knowledge writes never touch the profile and never
  add file facts the citation layer could treat as evidence;
* the read path tolerates knowledge whose type was set outside the GUI's
  suggestions.
"""
from __future__ import annotations

import pytest

from app.core.exceptions import ProjectNotFoundError
from app.projects.context_reader import ProjectContextReader


@pytest.fixture()
def projects(project_service, tmp_path):
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "main.py").write_text("x = 1\n", encoding="utf-8")
    a = project_service.register_project(str(tmp_path / "alpha"),
                                         name="Alpha")
    b = project_service.register_project(str(tmp_path / "beta"), name="Beta")
    return a, b


@pytest.fixture()
def reader(session_factory):
    return ProjectContextReader(session_factory=session_factory)


def _entries(context):
    return {entry.title: entry for entry in context.knowledge}


# ----------------------------------------------------------------------
# Reaching the model's context
# ----------------------------------------------------------------------
def test_created_knowledge_reaches_the_context_verbatim(
        context_service, reader, projects):
    a, _ = projects
    context_service.create_knowledge(
        a.id, "architecture", "Layers",
        "UI -> service -> repository -> database")

    read = reader.read(a.id)
    entries = _entries(read.context)
    assert set(entries) == {"Layers"}
    entry = entries["Layers"]
    assert entry.knowledge_type == "architecture"
    assert entry.content == "UI -> service -> repository -> database"
    assert entry.id > 0
    # The prompt embeds to_json(): the text is what the model receives.
    prompt_json = read.context.to_json()
    assert "UI -> service -> repository -> database" in prompt_json
    assert read.has_source("knowledge") is True


def test_knowledge_is_isolated_between_projects(
        context_service, reader, projects):
    a, b = projects
    context_service.create_knowledge(a.id, "note", "Only alpha", "a")
    context_service.create_knowledge(b.id, "note", "Only beta", "b")

    assert set(_entries(reader.read(a.id).context)) == {"Only alpha"}
    assert set(_entries(reader.read(b.id).context)) == {"Only beta"}


def test_update_and_delete_take_effect_on_the_next_read(
        context_service, reader, projects):
    a, _ = projects
    entry = context_service.create_knowledge(a.id, "note", "Title", "v1")
    context_service.update_knowledge(
        a.id, entry.id, knowledge_type="business", title="New title",
        content="v2")

    entries = _entries(reader.read(a.id).context)
    assert set(entries) == {"New title"}
    assert entries["New title"].content == "v2"
    assert entries["New title"].knowledge_type == "business"

    context_service.delete_knowledge(a.id, entry.id)
    read = reader.read(a.id)
    assert read.context.knowledge == []
    assert read.context.knowledge_completeness == "complete"


def test_emptied_content_reads_as_empty_not_missing(
        context_service, reader, projects):
    a, _ = projects
    entry = context_service.create_knowledge(a.id, "note", "T", "text")
    context_service.update_knowledge(a.id, entry.id, content="")
    restored = _entries(reader.read(a.id).context)["T"]
    assert restored.content == ""


def test_unknown_knowledge_type_is_carried_through(
        context_service, reader, projects):
    """A type stored by another writer is shown and sent as-is."""
    a, _ = projects
    context_service.create_knowledge(a.id, "legacy-type", "Old", "x")
    entry = _entries(reader.read(a.id).context)["Old"]
    assert entry.knowledge_type == "legacy-type"


def test_knowledge_cannot_be_reached_through_another_project(
        context_service, reader, projects):
    a, b = projects
    entry = context_service.create_knowledge(a.id, "note", "A", "a")
    with pytest.raises(ProjectNotFoundError):
        context_service.get_knowledge(b.id, entry.id)
    with pytest.raises(ProjectNotFoundError):
        context_service.update_knowledge(b.id, entry.id, title="hijack")
    with pytest.raises(ProjectNotFoundError):
        context_service.delete_knowledge(b.id, entry.id)
    # Untouched.
    assert context_service.get_knowledge(a.id, entry.id).title == "A"


# ----------------------------------------------------------------------
# Automatic vs user-maintained data
# ----------------------------------------------------------------------
def test_scan_never_overwrites_user_knowledge(
        context_service, reader, projects):
    a, _ = projects
    entry = context_service.create_knowledge(
        a.id, "convention", "Naming", "classes use PascalCase")
    context_service.scan_project(a.id)

    stored = context_service.get_knowledge(a.id, entry.id)
    assert (stored.title, stored.content, stored.updated_at) == (
        "Naming", "classes use PascalCase", entry.updated_at)
    assert set(_entries(reader.read(a.id).context)) == {"Naming"}


def test_knowledge_write_never_touches_the_profile(
        context_service, projects):
    a, _ = projects
    before = context_service.save_profile(
        a.id, detected_stack=[{"kind": "python"}],
        structure_summary={"files_scanned": 3}, metadata={"scan_run_id": 1})
    context_service.create_knowledge(a.id, "note", "T", "c")
    after = context_service.get_profile(a.id)
    assert after == before


def test_scanner_fields_survive_a_profile_round_trip(
        context_service, projects):
    """The page only reads the profile: the stored columns stay usable."""
    a, _ = projects
    context_service.scan_project(a.id)
    profile = context_service.get_profile(a.id)
    assert isinstance(profile.structure_summary, dict)
    assert profile.structure_summary.get("files_scanned") is not None
    assert isinstance(profile.metadata, dict)
    assert "scanner_version" in profile.metadata
