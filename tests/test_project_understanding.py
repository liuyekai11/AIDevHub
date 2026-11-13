"""P1.5-A: AI project understanding.

Every test drives the real chain — ProjectContextReader reads the temporary
SQLite database, the service builds the prompt, and an injected provider
answers with canned JSON. No test reaches the network, a real model or the
production database.
"""
from __future__ import annotations

import copy
import importlib
import inspect
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import event, text

from app.ai.ai_service import AIService
from app.ai.base_provider import BaseProvider
from app.ai.model_registry import ModelInfo, ModelRegistry
from app.ai.provider_manager import (
    ProviderManager,
    ProviderRegistration,
)
from app.core.exceptions import ProjectNotFoundError, ProviderError
from app.projects.context_builder import ContextBudget
from app.projects.context_reader import ProjectContextReader
from app.projects.understanding import (
    EVIDENCE_DETECTED,
    EVIDENCE_INFERRED,
    EVIDENCE_KNOWLEDGE,
    EVIDENCE_UNKNOWN,
    ProjectUnderstandingResult,
    ProjectUnderstandingService,
    UnderstandingFormatError,
    UnderstandingOptions,
    UnderstandingProviderError,
)
from app.projects.understanding import models as understanding_models
from app.projects.understanding import parser as understanding_parser
from app.projects.understanding import prompts as understanding_prompts
from app.projects.understanding import service as understanding_service

# ----------------------------------------------------------------------
# Canned model answers
# ----------------------------------------------------------------------
def _item(text_value, evidence="inferred", basis=None):
    return {"text": text_value, "evidence": evidence,
            "basis": basis or []}


def _answer(**overrides):
    data = {
        "overview": "A small Python service that exposes a FastAPI app.",
        "technical_stack_analysis": [
            _item("Written in Python 3.12 with FastAPI.",
                  EVIDENCE_DETECTED, ["pyproject.toml"]),
            _item("Likely deployed as an HTTP service.", EVIDENCE_INFERRED),
        ],
        "architecture": [
            _item("Entry point is app/main.py.", EVIDENCE_DETECTED,
                  ["main.py"]),
            _item("Cannot determine the internal layers from the available "
                  "context.", EVIDENCE_UNKNOWN),
        ],
        "core_modules": [
            {"name": "app", "roles": ["application entry"],
             "evidence": EVIDENCE_DETECTED, "basis": ["main.py"]},
            {"name": "mystery", "roles": ["unknown"],
             "evidence": EVIDENCE_INFERRED, "basis": []},
        ],
        "dependencies": [
            _item("FastAPI is the web framework.", EVIDENCE_DETECTED,
                  ["pyproject.toml"]),
        ],
        "project_status": [
            _item("Branch main, working tree clean.", EVIDENCE_DETECTED,
                  ["git"]),
        ],
        "risks": [
            _item("Only one entry file is recorded; structure coverage is "
                  "thin.", EVIDENCE_INFERRED, ["structure"]),
        ],
        "recommendations": [
            _item("Record architecture notes in knowledge.",
                  EVIDENCE_INFERRED),
        ],
    }
    data.update(overrides)
    return data


def _json(**overrides):
    return json.dumps(_answer(**overrides), ensure_ascii=False)


# ----------------------------------------------------------------------
# Fake provider
# ----------------------------------------------------------------------
class MockProvider(BaseProvider):
    provider_name = "mock"
    supported_models = ["mock-1", "mock-2"]

    def __init__(self, api_key=None, base_url=None, timeout=60.0, **kwargs):
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)
        self.chat_calls = []
        self.reply = {"success": True, "text": _json()}

    def test_connection(self):
        return {"ok": True}

    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        self.chat_calls.append({"model": model, "prompt": prompt,
                                "max_tokens": max_tokens,
                                "temperature": temperature,
                                "request_options": request_options})
        return {"provider": "mock", "model": model, "transport": "http",
                "usage": {"prompt_tokens": 100, "completion_tokens": 200},
                **dict(self.reply)}


class _Registry:
    """ModelRegistry with only the mock models (plus any extras)."""

    @staticmethod
    def build(*extra):
        registry = ModelRegistry()
        registry._models.clear()
        for model in (ModelInfo("mock-1", provider="mock", purpose="test"),
                      ModelInfo("mock-2", provider="mock", purpose="test"),
                      *extra):
            registry.register(model)
        return registry


def _manager(registry=None, default_model="mock-1"):
    manager = ProviderManager(
        settings=SimpleNamespace(deepseek_base_url=None,
                                 default_model=default_model),
        environ={"MOCK_KEY": "mock-key"},
        model_registry=registry or _Registry.build())
    manager.register(ProviderRegistration(
        provider_id="mock", provider_class=MockProvider,
        display_name="Mock", api_key_env="MOCK_KEY"))
    return manager


# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------
@pytest.fixture()
def reader(session_factory):
    return ProjectContextReader(session_factory=session_factory)


@pytest.fixture()
def manager():
    return _manager()


@pytest.fixture()
def service(manager, reader):
    return ProjectUnderstandingService(ai_service=AIService(manager=manager),
                                       reader=reader)


@pytest.fixture()
def provider(manager):
    return manager.get_instance("mock")


@pytest.fixture()
def project(project_service, tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    return project_service.register_project(str(root))


def _stack(kind="python", name="svc", language="Python",
           framework="FastAPI", evidence=("pyproject.toml",)):
    return {"kind": kind, "name": name, "language": language,
            "framework": framework, "package_manager": "poetry",
            "version": "3.12", "module": "", "evidence": list(evidence),
            "tools": [], "confidence": 1.0}


def _summary(files=12):
    return {"scanner_version": "1.0", "project_root": "/x",
            "files_scanned": files, "total_bytes": 4096,
            "directories_scanned": 3, "truncated": False, "budget_hit": None,
            "category_counts": {"source": files},
            "extension_counts": {".py": files},
            "entry_files": ["main.py"],
            "manifest_files": ["pyproject.toml"], "error_count": 0}


def _git_status(**values):
    data = {"is_repo": True, "is_dirty": False, "modified": 0, "added": 0,
            "deleted": 0, "untracked": 1, "ahead": 0, "behind": 0,
            "upstream": "origin/main", "errors": [], "error_count": 0}
    data.update(values)
    return json.dumps(data, sort_keys=True)


def _seed(context_service, project_id, stacks=None, structure=None,
          knowledge=(("architecture", "Entry", "app/main.py"),), git=True):
    context_service.save_profile(
        project_id, detected_stack=stacks or [_stack()],
        structure_summary=structure or _summary(),
        metadata={"scanner_version": "1.0"})
    for knowledge_type, title, content in knowledge:
        context_service.create_knowledge(project_id, knowledge_type, title,
                                         content)
    if git:
        context_service.create_git_snapshot(
            project_id, branch="main", commit_hash="a" * 40,
            status_summary=_git_status())


# ======================================================================
# 1-5. Understanding each kind of project
# ======================================================================
def test_normal_project_understanding(service, context_service, project,
                                      provider):
    _seed(context_service, project.id,
          knowledge=[("architecture", "Entry", "app/main.py")])

    result = service.understand(project.id)

    assert isinstance(result, ProjectUnderstandingResult)
    assert result.project_id == project.id
    assert result.project_name == "proj"
    assert result.overview.startswith("A small Python service")
    assert len(provider.chat_calls) == 1
    assert result.context_completeness == "complete"
    assert result.knowledge_completeness == "complete"
    assert result.model_info["model"] == "mock-1"
    assert result.model_info["provider"] == "mock"
    assert result.generated_at is not None


@pytest.mark.parametrize("stack,phrase", [
    (_stack(), "Python"),
    (_stack("unity", "game", "C#", "Unity", ("Assets", "ProjectSettings")),
     "Unity"),
    (_stack("web", "web", "JavaScript", "React", ("package.json",)), "web"),
])
def test_python_unity_web_projects(service, context_service, project,
                                   provider, stack, phrase):
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item(f"Uses {phrase}.", EVIDENCE_DETECTED, list(stack["evidence"]))])
    _seed(context_service, project.id, stacks=[stack])

    result = service.understand(project.id)

    item = result.technical_stack_analysis[0]
    assert item.evidence == EVIDENCE_DETECTED
    assert item.basis == tuple(stack["evidence"])
    assert phrase in item.text


def test_multi_stack_project_understanding(service, context_service, project,
                                           provider):
    stacks = [_stack(),
              _stack("web", "front", "TypeScript", "React", ("package.json",)),
              _stack("unity", "game", "C#", "Unity", ("ProjectSettings",))]
    _seed(context_service, project.id, stacks=stacks)

    result = service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    for name in ("svc", "front", "game"):
        assert name in prompt
    assert result.context_completeness == "complete"


# ======================================================================
# 6. The reader is the only data source
# ======================================================================
def test_reader_is_used_for_the_context(service, context_service, project,
                                        monkeypatch):
    _seed(context_service, project.id)
    calls = []
    original = ProjectContextReader.read

    def _spy(self, project_id, **kwargs):
        calls.append((project_id, kwargs))
        return original(self, project_id, **kwargs)

    monkeypatch.setattr(ProjectContextReader, "read", _spy)

    service.understand(project.id)

    assert len(calls) == 1
    assert calls[0][0] == project.id


def test_unknown_project_raises_and_never_calls_the_model(service, provider):
    with pytest.raises(ProjectNotFoundError):
        service.understand(9999)

    assert provider.chat_calls == []


def test_service_never_queries_the_database_itself(service, context_service,
                                                   project, session_factory,
                                                   monkeypatch):
    _seed(context_service, project.id)
    statements = []

    def _capture(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    engine = session_factory.kw["bind"]
    event.listen(engine, "before_cursor_execute", _capture)
    try:
        service.understand(project.id)
    finally:
        event.remove(engine, "before_cursor_execute", _capture)

    assert statements
    assert all(statement.lstrip().upper().startswith(("SELECT", "BEGIN"))
               for statement in statements)


# ======================================================================
# 7-8, 18. Context details reach the prompt
# ======================================================================
def test_incomplete_context_warnings_reach_the_prompt(service,
                                                      context_service,
                                                      project, provider):
    context_service.create_knowledge(project.id, "module", "Only knowledge")

    result = service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert result.context_completeness == "partial"
    assert result.context_warnings
    assert "has not been collected" in prompt
    assert '"completeness": "partial"' in prompt


def test_knowledge_is_passed_verbatim(service, context_service, project,
                                      provider):
    _seed(context_service, project.id,
          knowledge=[("architecture", "Payment flow",
                      "Payments run through app/payments.py\nsecond line")])

    service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert "Payment flow" in prompt
    assert "Payments run through app/payments.py\\nsecond line" in prompt


def test_git_information_reaches_the_prompt(service, context_service,
                                            project, provider):
    _seed(context_service, project.id, git=False)
    context_service.create_git_snapshot(
        project.id, branch="release/2.0", commit_hash="b" * 40,
        status_summary=_git_status(is_dirty=True, modified=3, ahead=2))

    result = service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert "release/2.0" in prompt
    assert '"is_dirty": true' in prompt
    status = {item.text: item for item in result.project_status}
    assert status["Branch main, working tree clean."].evidence \
        == EVIDENCE_DETECTED


# ======================================================================
# 9-15. Provider results and model answers
# ======================================================================
def test_provider_failure_raises_understanding_provider_error(
        service, context_service, project, provider):
    _seed(context_service, project.id)
    provider.reply = {"success": False, "error": "rate_limited"}

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id)

    assert caught.value.code == "rate_limited"
    assert "rate limited" in str(caught.value)


def test_provider_timeout_is_reported_as_timeout(service, context_service,
                                                 project, provider):
    _seed(context_service, project.id)
    provider.reply = {"success": False, "error": "timeout"}

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id)

    assert caught.value.code == "timeout"
    assert "timed out" in str(caught.value)


def test_provider_error_is_wrapped_without_leaking_details(
        service, context_service, project, manager, monkeypatch):
    _seed(context_service, project.id)

    def _boom(*_args, **_kwargs):
        raise ProviderError("provider 'deepseek' is not usable: not_configured")

    monkeypatch.setattr(AIService, "chat", _boom)

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id)

    assert caught.value.code == "provider_unavailable"
    assert "not_configured" in str(caught.value)


def test_missing_api_key_surfaces_as_not_configured(context_service, reader,
                                                    project):
    _seed(context_service, project.id)
    manager = _manager()
    manager.unregister("mock")
    manager.register(ProviderRegistration(
        provider_id="mock", provider_class=MockProvider,
        display_name="Mock", api_key_env="MISSING_KEY"))
    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager), reader=reader)

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id)

    assert caught.value.code == "provider_unavailable"
    assert "not_configured" in str(caught.value)


@pytest.mark.parametrize("bad_text", [
    "not json at all",
    '{"overview": "x", "technical_stack_analysis": [}',
    "[1, 2, 3]",
    '',
    '   ',
])
def test_unusable_model_output_raises_format_error(service, context_service,
                                                  project, provider,
                                                  bad_text):
    _seed(context_service, project.id)
    provider.reply = {"success": True, "text": bad_text}

    with pytest.raises(UnderstandingFormatError):
        service.understand(project.id)


@pytest.mark.parametrize("missing", ["overview", "technical_stack_analysis",
                                     "architecture", "project_status"])
def test_missing_required_section_is_rejected(service, context_service,
                                              project, provider, missing):
    _seed(context_service, project.id)
    answer = _answer()
    del answer[missing]
    provider.reply = {"success": True, "text": json.dumps(answer)}

    with pytest.raises(UnderstandingFormatError) as caught:
        service.understand(project.id)

    assert missing in str(caught.value)


def test_missing_optional_sections_default_to_empty(service, context_service,
                                                    project, provider):
    _seed(context_service, project.id)
    answer = _answer()
    for name in ("dependencies", "risks", "recommendations", "core_modules"):
        del answer[name]
    provider.reply = {"success": True, "text": json.dumps(answer)}

    result = service.understand(project.id)

    assert result.dependencies == []
    assert result.risks == []
    assert result.recommendations == []
    assert result.core_modules == []


def test_extra_fields_are_ignored(service, context_service, project,
                                  provider):
    _seed(context_service, project.id)
    answer = _answer(confidence=0.9, notes="extra", schema="other")
    provider.reply = {"success": True, "text": json.dumps(answer)}

    result = service.understand(project.id)

    assert "confidence" not in result.to_dict()
    assert result.to_dict().keys() == set(understanding_models.RESULT_FIELDS)


def test_markdown_fence_and_preamble_are_tolerated(service, context_service,
                                                   project, provider):
    _seed(context_service, project.id)
    provider.reply = {"success": True,
                      "text": f"Here you go:\n```json\n{_json()}\n```\nDone."}

    result = service.understand(project.id)

    assert result.overview


def test_empty_model_content_is_a_format_error(service, context_service,
                                               project, provider):
    _seed(context_service, project.id)
    provider.reply = {"success": False, "error": "empty_content"}

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id)

    assert caught.value.code == "empty_content"


# ======================================================================
# 16-17. Evidence vs inference
# ======================================================================
def test_uncited_detected_claim_is_demoted_to_inferred(service,
                                                       context_service,
                                                       project, provider):
    _seed(context_service, project.id)
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Uses Django.", EVIDENCE_DETECTED, ["requirements.txt"]),
        _item("Uses FastAPI.", EVIDENCE_DETECTED, ["pyproject.toml"]),
        _item("No basis at all.", EVIDENCE_DETECTED, []),
    ])

    result = service.understand(project.id)

    djangolike, fastapi, no_basis = result.technical_stack_analysis
    assert djangolike.evidence == EVIDENCE_INFERRED
    assert fastapi.evidence == EVIDENCE_DETECTED
    assert no_basis.evidence == EVIDENCE_INFERRED


def test_unknown_claims_keep_no_basis(service, context_service, project,
                                      provider):
    _seed(context_service, project.id)
    provider.reply["text"] = _json(architecture=[
        _item("Cannot determine layers.", EVIDENCE_UNKNOWN, ["guess"])])

    result = service.understand(project.id)

    item = result.architecture[0]
    assert item.evidence == EVIDENCE_UNKNOWN
    assert item.basis == ()


def test_invalid_evidence_label_becomes_unknown(service, context_service,
                                                project, provider):
    _seed(context_service, project.id)
    provider.reply["text"] = _json(risks=[
        {"text": "Something vague", "evidence": "certain", "basis": []}])

    result = service.understand(project.id)

    assert result.risks[0].evidence == EVIDENCE_UNKNOWN


def test_knowledge_claims_must_name_stored_knowledge(service,
                                                      context_service,
                                                      project, provider):
    _seed(context_service, project.id,
          knowledge=[("architecture", "Modular monolith",
                      "Everything runs in one process")])
    provider.reply["text"] = _json(architecture=[
        _item("It is a modular monolith.", EVIDENCE_KNOWLEDGE),
        _item("It uses microservices.", EVIDENCE_KNOWLEDGE),
        _item("Uses a database.", EVIDENCE_KNOWLEDGE, ["Modular monolith"]),
    ])

    result = service.understand(project.id)

    good_by_text, invented, good_by_basis = result.architecture
    assert good_by_text.evidence == EVIDENCE_KNOWLEDGE
    assert invented.evidence == EVIDENCE_INFERRED
    assert good_by_basis.evidence == EVIDENCE_KNOWLEDGE


def test_detected_stack_results_stay_separate_from_ai_explanation(
        service, context_service, project, provider):
    _seed(context_service, project.id,
          stacks=[_stack(), _stack("web", "front", "TypeScript", "React",
                                   ("package.json",))])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Python service with FastAPI.", EVIDENCE_DETECTED,
              ["pyproject.toml"]),
        _item("React frontend alongside the service.", EVIDENCE_INFERRED),
    ])

    result = service.understand(project.id)

    # The AI section is its own list; the detected facts stay in the
    # context that was sent and cited, and each AI item carries its level.
    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_DETECTED, EVIDENCE_INFERRED]
    assert "technical_stack" in provider.chat_calls[0]["prompt"]


# ======================================================================
# 19. Budget
# ======================================================================
def test_budget_is_forwarded_to_the_reader(service, context_service, project,
                                           provider):
    _seed(context_service, project.id)
    budget = ContextBudget(max_chars=2700)

    service.understand(project.id, budget=budget)

    prompt = provider.chat_calls[0]["prompt"]
    assert f'"max_chars": 2700' in prompt


def test_default_budget_is_used(manager, reader, context_service, project,
                                provider):
    _seed(context_service, project.id)
    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager), reader=reader,
        default_budget=ContextBudget(max_chars=2700))

    service.understand(project.id)

    assert '"max_chars": 2700' in provider.chat_calls[0]["prompt"]


def test_knowledge_trimmed_by_budget_is_visible_in_the_result(
        service, context_service, project, provider):
    _seed(context_service, project.id)
    for index in range(30):
        context_service.create_knowledge(project.id, "module", f"K{index}",
                                         "payload " * 20)

    result = service.understand(project.id,
                                budget=ContextBudget(max_chars=3000))

    assert result.knowledge_completeness == "partial"
    assert result.context_completeness == "partial"
    assert any("shortened" in warning for warning in result.context_warnings)


def test_prompt_records_its_size(service, context_service, project):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    info = result.model_info
    assert info["prompt_chars"] > info["context_chars"]
    assert info["prompt_tokens"] == 100
    assert info["completion_tokens"] == 200


# ======================================================================
# 20. No sensitive data in the prompt, the result or the logs
# ======================================================================
def test_no_secrets_leak(service, context_service, project, provider, caplog,
                         monkeypatch):
    monkeypatch.setenv("MOCK_KEY", "sk-mock-secret-value")
    _seed(context_service, project.id)
    context_service.create_git_snapshot(
        project.id, branch="main",
        status_summary=_git_status(),
        remote_url="https://token:secret@github.com/example/repo.git")

    result = service.understand(project.id)

    texts = [provider.chat_calls[0]["prompt"], result.to_json(),
             result.model_info.__repr__(), caplog.text]
    for value in texts:
        assert "sk-mock-secret-value" not in value
        assert "https://token:secret@" not in value


def test_provider_failure_logs_only_the_code(service, context_service,
                                             project, provider, caplog):
    _seed(context_service, project.id)
    provider.reply = {"success": False, "error": "server_error"}

    with pytest.raises(UnderstandingProviderError):
        service.understand(project.id)

    assert "server_error" in caplog.text
    assert "mock-key" not in caplog.text


# ======================================================================
# 21-24. Nothing stored is modified
# ======================================================================
def _snapshot_rows(session_factory):
    names = ("projects", "project_profiles", "project_knowledge",
             "project_git_snapshots", "project_scan_runs")
    with session_factory() as session:
        return {name: [tuple(row) for row in session.execute(
            text(f"SELECT * FROM {name} ORDER BY id"))] for name in names}


def test_understanding_modifies_no_stored_data(service, context_service,
                                               project, session_factory):
    _seed(context_service, project.id,
          knowledge=[("architecture", "Entry", "app/main.py")])
    before = _snapshot_rows(session_factory)

    service.understand(project.id)

    assert _snapshot_rows(session_factory) == before


def test_failed_understanding_modifies_no_stored_data(service,
                                                      context_service,
                                                      project,
                                                      session_factory,
                                                      provider):
    _seed(context_service, project.id)
    before = _snapshot_rows(session_factory)
    provider.reply = {"success": False, "error": "timeout"}

    with pytest.raises(UnderstandingProviderError):
        service.understand(project.id)

    assert _snapshot_rows(session_factory) == before


# ======================================================================
# 25. Model selection goes through the ProviderManager
# ======================================================================
def test_model_comes_from_the_caller_and_the_manager(manager, reader,
                                                     context_service,
                                                     project, provider):
    _seed(context_service, project.id)
    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager), reader=reader)

    service.understand(project.id, model="mock-2")

    assert provider.chat_calls[-1]["model"] == "mock-2"


def test_unknown_model_raises_without_calling_the_provider(service,
                                                           context_service,
                                                           project, provider):
    _seed(context_service, project.id)

    with pytest.raises(UnderstandingProviderError) as caught:
        service.understand(project.id, model="does-not-exist")

    assert provider.chat_calls == []
    assert caught.value.code == "provider_unavailable"


def test_default_model_is_used_when_the_caller_names_none(
        service, context_service, project, provider):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    assert provider.chat_calls[0]["model"] == "mock-1"
    assert result.model_info["model"] == "mock-1"


def test_service_imports_no_provider_implementation():
    source = inspect.getsource(understanding_service)
    assert "DeepSeekProvider" not in source
    assert "deepseek-" not in source


# ======================================================================
# 26. Architecture boundaries
# ======================================================================
def test_no_circular_imports():
    for name in ("app.projects.understanding",
                 "app.projects.understanding.service",
                 "app.projects.understanding.models",
                 "app.projects.understanding.parser",
                 "app.projects.understanding.prompts",
                 "app.projects.understanding.exceptions",
                 "app.projects.context_reader",
                 "app.projects.context_builder",
                 "app.ai.ai_service"):
        importlib.import_module(name)


def test_understanding_does_not_scan_git_or_detect(services_pack):
    service, context_service, project, provider = services_pack
    _seed(context_service, project.id)
    for module in (understanding_service, understanding_parser,
                   understanding_prompts, understanding_models):
        source = inspect.getsource(module)
        for banned in ("ProjectScanner", "GitAnalyzer", "AdapterRegistry",
                       "StackDetector", "subprocess"):
            assert banned not in source, (module.__name__, banned)

    result = service.understand(project.id)
    assert result.overview


def test_understanding_does_not_read_project_files(services_pack, monkeypatch):
    service, context_service, project, provider = services_pack
    _seed(context_service, project.id)

    def _no_open(*_args, **_kwargs):
        raise AssertionError("understanding must not read project files")

    monkeypatch.setattr("pathlib.Path.open", _no_open)
    monkeypatch.setattr("pathlib.Path.read_text", _no_open)
    monkeypatch.setattr("pathlib.Path.read_bytes", _no_open)

    assert service.understand(project.id).overview


def test_prompt_is_deterministic_for_one_context(context_service, project,
                                                 service, provider):
    _seed(context_service, project.id)

    service.understand(project.id)
    service.understand(project.id)

    assert provider.chat_calls[0]["prompt"] == provider.chat_calls[1]["prompt"]


# ======================================================================
# Result model
# ======================================================================
def test_result_round_trips_through_json(service, context_service, project):
    _seed(context_service, project.id,
          knowledge=[("module", "K", "content")])

    result = service.understand(project.id)
    restored = ProjectUnderstandingResult.from_json(result.to_json())

    assert restored.to_dict() == result.to_dict()


def test_result_field_order_is_stable(service, context_service, project):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    assert tuple(result.to_dict()) == understanding_models.RESULT_FIELDS


def test_result_lists_keep_model_order(service, context_service, project,
                                       provider):
    _seed(context_service, project.id)
    provider.reply["text"] = _json(risks=[
        _item("First risk."), _item("Second risk."), _item("Third risk.")])

    result = service.understand(project.id)

    assert [item.text for item in result.risks] == [
        "First risk.", "Second risk.", "Third risk."]


def test_duplicate_core_modules_are_collapsed(service, context_service,
                                              project, provider):
    _seed(context_service, project.id)
    provider.reply["text"] = _json(core_modules=[
        {"name": "app", "roles": ["a"]},
        {"name": "app", "roles": ["b"]},
    ])

    result = service.understand(project.id)

    assert [module.name for module in result.core_modules] == ["app"]


def test_options_are_serialisable():
    options = UnderstandingOptions(model="m", budget=ContextBudget(max_chars=10))

    assert options.to_dict()["model"] == "m"
    assert options.to_dict()["budget"]["max_chars"] == 10


def test_from_dict_rejects_non_object():
    with pytest.raises(ValueError):
        ProjectUnderstandingResult.from_dict([])


@pytest.fixture()
def services_pack(service, context_service, project, provider):
    return service, context_service, project, provider


# ======================================================================
# Extension A — different projects
# ======================================================================
def test_unity_project_is_not_explained_as_web(service, context_service,
                                               project, provider):
    _seed(context_service, project.id,
          stacks=[_stack("unity", "game", "C#", "Unity",
                         ("Assets", "ProjectSettings", "Packages/manifest.json"))])

    service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert '"kind": "unity"' in prompt
    assert '"framework": "Unity"' in prompt
    assert "package.json" not in prompt


def test_python_project_is_not_explained_as_node(service, context_service,
                                                 project, provider):
    _seed(context_service, project.id, stacks=[_stack()])

    service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert '"package_manager": "poetry"' in prompt
    assert "nest" not in prompt.lower()
    assert '"kind": "web"' not in prompt


def test_multi_stack_project_shows_frontend_backend_relation(
        service, context_service, project, provider):
    _seed(context_service, project.id, stacks=[
        _stack(),
        _stack("web", "front", "TypeScript", "React", ("package.json",))])

    service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    python_at, web_at = prompt.index('"kind": "python"'), \
        prompt.index('"kind": "web"')
    assert python_at < web_at


def test_user_knowledge_influences_the_prompt(service, context_service,
                                              project, provider):
    _seed(context_service, project.id, knowledge=[
        ("architecture", "Layering", "Handlers call services only"),
        ("decision", "No ORM", "Raw SQL everywhere")])

    service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert "Handlers call services only" in prompt
    assert "Raw SQL everywhere" in prompt


def test_insufficient_evidence_is_marked_unknown(service, project, provider):
    # Nothing collected and never scanned: the model has no facts.
    result = service.understand(project.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert '"completeness": "no_data"' in prompt
    assert "not_collected" in prompt
    assert result.context_completeness == "no_data"
    assert result.technical_stack_analysis[0].evidence == EVIDENCE_INFERRED
    assert result.architecture[1].evidence == EVIDENCE_UNKNOWN


# ======================================================================
# Extension B — prompt stays stable across missing inputs
# ======================================================================
@pytest.mark.parametrize("stacks,structure,git,knowledge", [
    (None, None, False, ()),                                  # nothing at all
    (None, None, True, ()),                                   # git only
    ([], "summary", False, ()),                               # profile only
    ([_stack()], None, False, ()),                            # stack only
    ([_stack()], None, True, (("module", "K", "c"),)),
    ([], "summary", True, (("module", "K", "c"),)),
])
def test_prompt_survives_every_missing_combination(
        service, context_service, project_service, tmp_path, provider,
        stacks, structure, git, knowledge):
    root = tmp_path / "mixed"
    root.mkdir()
    project = project_service.register_project(str(root))
    if stacks is not None or structure is not None:
        context_service.save_profile(
            project.id, detected_stack=list(stacks or []),
            structure_summary=_summary() if structure else None)
    for knowledge_type, title, content in knowledge:
        context_service.create_knowledge(project.id, knowledge_type, title,
                                         content)
    if git:
        context_service.create_git_snapshot(
            project.id, branch="main", status_summary=_git_status())

    result = service.understand(project.id)

    assert result.project_id == project.id
    assert len(provider.chat_calls) == 1
    prompt = provider.chat_calls[0]["prompt"]
    assert "<project_context>" in prompt and "</project_context>" in prompt
    assert "context_status" in prompt


def test_long_knowledge_is_not_silently_dropped(service, context_service,
                                                project, provider):
    _seed(context_service, project.id, knowledge=[
        ("module", f"Note {index}", "detail " * 40) for index in range(40)])

    result = service.understand(project.id, budget=ContextBudget(max_chars=6000))

    prompt = provider.chat_calls[0]["prompt"]
    total = sum(1 for index in range(40) if f"Note {index}" in prompt)
    if result.knowledge_completeness == "partial":
        assert total < 40
        assert '"knowledge_partial": true' in prompt
    else:
        assert total == 40


def test_large_stack_list_and_many_entries_fit_one_prompt(
        service, context_service, project, provider):
    stacks = [_stack(name=f"svc-{index}",
                     evidence=(f"pkg/{index}/pyproject.toml",))
              for index in range(30)]
    _seed(context_service, project.id, stacks=stacks, knowledge=[
        ("module", f"Note {index}", "x") for index in range(200)])

    result = service.understand(project.id)

    assert result.project_id == project.id
    assert provider.chat_calls[0]["prompt"]


# ======================================================================
# Extension C — result quality
# ======================================================================
def test_result_types_are_consistent(service, context_service, project):
    _seed(context_service, project.id)

    result = service.understand(project.id)
    data = result.to_dict()

    assert isinstance(data["overview"], str)
    for section in ("technical_stack_analysis", "architecture",
                    "dependencies", "project_status", "risks",
                    "recommendations"):
        for item in data[section]:
            assert set(item) == {"text", "evidence", "basis"}
            assert item["evidence"] in understanding_models.EVIDENCE_LEVELS
            assert isinstance(item["basis"], list)
    for module in data["core_modules"]:
        assert set(module) == {"name", "roles", "evidence", "basis"}
        assert isinstance(module["roles"], list)


def test_risks_carry_their_basis(service, context_service, project,
                                 provider):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    assert result.risks
    assert all(item.basis for item in result.risks)


def test_no_evidence_module_is_labelled_inferred(service, context_service,
                                                 project, provider):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    mystery = result.core_modules[1]
    assert mystery.name == "mystery"
    assert mystery.evidence == EVIDENCE_INFERRED


# ======================================================================
# 20. Evidence grading: a file path never proves what a file declares
# ======================================================================
_TOOLS = ("urp", "cinemachine", "timeline", "textmeshpro", "ugui", "physics")
_PATH = ["Packages/manifest.json"]
_TOOLING = ("Detected Unity tooling includes URP, Cinemachine, Timeline, "
            "TextMesh Pro, uGUI and Physics.")
_UNITY_EVIDENCE = ["Assets", "Packages/manifest.json", "ProjectSettings",
                   "ProjectSettings/ProjectVersion.txt"]


def _unity_stack(tools=_TOOLS):
    return {"kind": "unity", "name": "Unity", "language": "C#",
            "framework": "Unity", "package_manager": "unity-package-manager",
            "version": "2022.3.55f1c1", "module": "",
            "evidence": list(_UNITY_EVIDENCE), "tools": list(tools),
            "confidence": 1.0}


def _truncated_structure():
    # The real DFHMI03 scan: truncated before Packages/ was reached.
    return {"scanner_version": "1.0", "project_root": "/x",
            "files_scanned": 431, "total_bytes": 210_247_067,
            "directories_scanned": 23, "truncated": True,
            "budget_hit": "bytes", "category_counts": {"other": 431},
            "extension_counts": {".meta": 221}, "entry_files": [],
            "manifest_files": [], "error_count": 0}


def test_manifest_path_alone_does_not_support_package_detected(
        service, context_service, project, provider):
    """Scenario 1: manifest identified but its content never read."""
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())],
          structure=_truncated_structure())
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP and Cinemachine.",
              EVIDENCE_DETECTED, list(_PATH)),
        _item("No package content was captured, so the exact packages "
              "cannot be listed.", EVIDENCE_DETECTED, list(_PATH))])

    result = service.understand(project.id)

    tooling, no_manifest = result.technical_stack_analysis
    assert tooling.evidence == EVIDENCE_INFERRED
    # A claim that the manifest content was *not* captured is a statement
    # about file existence, so the path supports it.
    assert no_manifest.evidence == EVIDENCE_DETECTED


def test_manifest_path_with_unrelated_tool_does_not_cover_the_claim(
        service, context_service, project, provider):
    """Scenario 2: the manifest was read, but not for this package."""
    _seed(context_service, project.id, stacks=[_unity_stack(tools=("ugui",))],
          structure=_truncated_structure())
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item(_TOOLING, EVIDENCE_DETECTED, list(_PATH))])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_INFERRED


@pytest.mark.parametrize("tool", _TOOLS)
def test_tool_extracted_from_manifest_content_keeps_detected(
        service, context_service, project, provider, tool):
    """Scenario 3: each of the six Stage-3 tools, cited by its label."""
    _seed(context_service, project.id, stacks=[_unity_stack()])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item(f"Detected Unity tooling includes {tool}.",
              EVIDENCE_DETECTED, [tool])])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_DETECTED


def test_manifest_path_with_extracted_tools_keeps_package_detected(
        service, context_service, project, provider):
    """Scenario 6: path + content evidence grade at the stronger level."""
    _seed(context_service, project.id, stacks=[_unity_stack()])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item(_TOOLING, EVIDENCE_DETECTED, _PATH + ["urp", "timeline"])])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_DETECTED


def test_file_existence_claim_on_a_file_fact_stays_detected(
        service, context_service, project, provider):
    """Scenario 4: a claim about the file itself needs no content."""
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("The project has a Packages/manifest.json.", EVIDENCE_DETECTED,
              list(_PATH)),
        _item("The project has a pyproject.toml.", EVIDENCE_DETECTED,
              ["pyproject.toml"]),
        _item("The project has a vyproject.toml.", EVIDENCE_DETECTED,
              ["vyproject.toml"]),
    ])

    result = service.understand(project.id)

    has_manifest, has_pyproject, invented = result.technical_stack_analysis
    assert has_manifest.evidence == EVIDENCE_DETECTED
    assert has_pyproject.evidence == EVIDENCE_DETECTED
    assert invented.evidence == EVIDENCE_INFERRED


def test_structured_facts_support_their_own_claims(
        service, context_service, project, provider):
    """Scenario 5: version / language / package manager are structured."""
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("The project uses Unity 2022.3.55f1c1 on C# with the Unity "
              "Package Manager.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1", "C#", "unity-package-manager"]),
        _item("The engine is Unity.", EVIDENCE_DETECTED, ["unity"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_DETECTED, EVIDENCE_DETECTED]


def test_trimmed_tool_lists_are_not_proven_by_a_cited_label(
        service, context_service, project, provider):
    """Scenario 8 (unit level): the label is stored but not delivered.

    The same shape as the budget-trim test below, without the reader: a
    prompt whose stack carried no ``tools``. A claim citing the label
    ("urp") must demote; a claim citing a fact the prompt carried
    ("2022.3.55f1c1") must not. The label is stored, so a claim of the
    version stays detected — it cites the version, not the label.
    """
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("The project uses Unity 2022.3.55f1c1.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_DETECTED]


def test_git_and_structure_facts_support_their_own_claims(
        service, context_service, project, provider):
    """A filed citation names a fact the prompt delivered, not content.

    The Stage-3 answer writes ``git.modified = 25`` and
    ``structure.truncated = true``. Both facts are in the context, so the
    claims stay detected; an invented section names nothing.
    """
    _seed(context_service, project.id,
          structure=dict(_summary(), truncated=True, budget_hit="bytes",
                         entry_files=[]))
    context_service.create_git_snapshot(
        project.id, branch="dev", commit_hash="b" * 40,
        status_summary=_git_status(is_dirty=True, modified=25,
                                   untracked=14, behind=2))
    provider.reply["text"] = _json(
        project_status=[
            _item("Working tree is dirty: 25 modified files.", EVIDENCE_DETECTED,
                  ["git.is_dirty = true", "git.modified = 25"])],
        risks=[
            _item("The scanner was truncated.", EVIDENCE_DETECTED,
                  ["structure.truncated = true"]),
            _item("The lockfile pins a version.", EVIDENCE_DETECTED,
                  ["lockfile.version = 3"])],
    )

    result = service.understand(project.id)

    assert [item.evidence for item in result.project_status] == [
        EVIDENCE_DETECTED]
    assert [item.evidence for item in result.risks] == [
        EVIDENCE_DETECTED, EVIDENCE_INFERRED]


def test_content_claim_is_not_proven_by_an_inference_about_a_file(
        service, context_service, project, provider):
    """A file presence is not a reading of its content.

    "URP usage is corroborated by UniversalRenderPipelineGlobalSettings
    .asset" cites a directory listing, not the manifest: with tools=()
    the claim names URP, which no context fact carries, so it demotes.
    """
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("URP usage is corroborated by the URP global settings asset.",
              EVIDENCE_DETECTED,
              ["Assets/UniversalRenderPipelineGlobalSettings.asset"]),
    ])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_INFERRED


def test_a_listing_citation_proves_what_the_listing_shows(
        service, context_service, project, provider, session_factory):
    """Scenario 6 extension: a directory listing is a fact of its own.

    "A standard Unity layout: Assets, Packages, ProjectSettings" cites the
    root listing ``ROOT dirs: ...``. The scan lists those directories, so
    the layout claim stays detected; a directory the scan never listed
    ("Dlls") names nothing.
    """
    # ``directory_tree`` is the key a real scanner summary carries. The
    # builder may compact the summary (dropping the tree), so the premise is
    # asserted below rather than assumed. The ROOT listing carries the
    # solution file the claim names — naming only directories would not let
    # a summary stand in for the listing (see the R4 rules).
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets", "Packages", "ProjectSettings"],
                 "files": ["DFHMI03.sln"]}}
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())],
          structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "directory_tree" in prompt, prompt[-2000:]
    # The premise: the prompt really carries the root listing.
    check = understanding_service.CitationCheck(read.context, prompt=prompt)
    assert check._listings.get("root", {}).get("files") == ["dfhmi03.sln"]
    provider.reply["text"] = _json(architecture=[
        _item("The project follows a standard Unity layout: Assets, "
              "Packages, ProjectSettings, with a DFHMI03.sln solution.",
              EVIDENCE_DETECTED,
              ["ROOT dirs: Assets, Packages, ProjectSettings"]),
        _item("The project ships a Dlls folder.", EVIDENCE_DETECTED,
              ["ROOT dirs: Dlls"]),
        _item("DrivingDemo.unity is the main scene.", EVIDENCE_DETECTED,
              ["ROOT dirs: Assets"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.architecture] == [
        EVIDENCE_DETECTED, EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def _unity_project(project_service, context_service, tmp_path):
    """A real Unity project scanned end to end, with its stored stack."""
    from app.projects.adapters.unity_adapter import UnityAdapter
    from app.projects.scanner import ProjectScanner

    root = tmp_path / "unity"
    for name in ("Assets", "Assets/Scenes", "ProjectSettings", "Packages"):
        (root / name).mkdir(parents=True)
    (root / "ProjectSettings" / "ProjectVersion.txt").write_text(
        "m_EditorVersion: 2022.3.55f1c1\n", encoding="utf-8")
    (root / "Packages" / "manifest.json").write_text(json.dumps(
        {"dependencies": {"com.unity.render-pipelines.universal": "14.0.8",
                          "com.unity.ugui": "1.0.0"}}), encoding="utf-8")
    (root / "Assets" / "Scenes" / "DrivingDemo.unity").write_text(
        "scene\n", encoding="utf-8")
    record = project_service.register_project(str(root))
    context_service.scan_project(record.id, scanner=ProjectScanner())
    context_service.save_profile(
        record.id,
        detected_stack=[stack.to_dict()
                        for stack in UnityAdapter().stack(str(root))],
        structure_summary=ProjectScanner().scan(str(root)).to_profile_summary())
    return record


def _first_trim_with_tool_lists_gone(reader, project_id, full_size):
    """The first budget below ``full_size`` whose trim drops the tool lists.

    Trimming runs in a fixed order, so the step that removes ``tools``
    follows a fixed amount of structure detail; that amount depends on the
    scan summary, which a scanner change moves. Searching the target keeps
    the test about the trim's behaviour rather than its byte offset.
    """
    step = "technical_stack:stack tool lists"
    for offset in range(0, full_size):
        limit = full_size - offset
        read = reader.read(project_id,
                           budget=ContextBudget(max_chars=limit))
        if step in read.context.metadata.budget["trimmed"]:
            return read, limit
    raise AssertionError(f"no target below {full_size} trims {step}")


def _real_prompt(reader, project_id, budget=None):
    read = (reader.read(project_id, budget=budget) if budget is not None
            else reader.read(project_id))
    return read, _prompt_for(read.context, read)


def test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values(
        project_service, context_service, manager, tmp_path):
    """R2-A: the prompt carries no stack at all; nothing stored restores it.

    The builder itself never empties ``technical_stack``, so the reachable
    way a prompt carries no stack is a prompt built from a context whose
    stack list is empty (here: the same real project, scanned, then read
    with the stack removed from the stored account by a context copy — the
    same object the builder would serialise). The stored tools, evidence
    paths and content fields of the real stack must not be recovered: the
    ``{}`` branch of ``_delivered_stack_entries`` means "readable prompt,
    no stack".
    """
    record = _unity_project(project_service, context_service, tmp_path)
    reader = ProjectContextReader(session_factory=context_service._session_factory)
    with_stack, prompt_with = _real_prompt(reader, record.id)
    assert "urp" in prompt_with
    # The prompt with no stack, built from the same context the builder
    # serialises (the stack list removed before serialisation).
    context = copy.copy(with_stack.context)
    context.technical_stack = []
    context_json = context.to_json()
    prompt = understanding_prompts.build_prompt(
        context_json=context_json,
        status={"schema_version": context.schema_version,
                "completeness": with_stack.completeness,
                "missing_sources": list(with_stack.missing_sources),
                "sources": with_stack.sources},
        warnings=with_stack.warnings)
    assert json.loads(context_json).get("technical_stack") == []
    assert "urp" not in prompt
    # Grading the real (stored) context against the stack-less prompt.
    check = understanding_service.CitationCheck(with_stack.context,
                                                prompt=prompt)
    stored = with_stack.context.technical_stack[0]
    assert "urp" in stored.tools
    assert check._delivered_tools == []
    assert check._delivered_content == []
    claims = [
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["Packages/manifest.json"]),
        _item("The Unity version is 2022.3.55f1c1.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1"]),
    ]
    assert [check._settle(claim, text=claim["text"]) for claim in claims] == [
        EVIDENCE_INFERRED, EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def test_trimmed_tool_lists_are_not_proven_by_a_cited_label(
        service, context_service, project, provider):
    """Scenario 8 (unit level): the label is stored but not delivered.

    The same shape as the budget-trim test below, without the reader: a
    prompt whose stack carried no ``tools``. A claim citing the label
    ("urp") must demote; a claim citing a fact the prompt carried
    ("2022.3.55f1c1") must not. The label is stored, so a claim of the
    version stays detected — it cites the version, not the label.
    """
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("The Unity version is 2022.3.55f1c1.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_DETECTED]


def test_normal_non_unity_detected_items_stay(
        service, context_service, project, provider):
    """Scenario 5 regression: normal non-Unity detected items stay."""
    web = _stack("web", "front", "TypeScript", "React", ("package.json",))
    web["package_manager"] = "pnpm"
    web["tools"] = ["typescript", "vite"]
    python = _stack()
    python["tools"] = ["uvicorn", "sqlalchemy"]
    _seed(context_service, project.id, stacks=[python, web])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("The backend is a Python service with FastAPI.",
              EVIDENCE_DETECTED, ["pyproject.toml"]),
        _item("The frontend uses React with Vite.", EVIDENCE_DETECTED,
              ["package.json", "vite"]),
        _item("The project uses pnpm.", EVIDENCE_DETECTED, ["pnpm"]),
        _item("The service runs under uvicorn.", EVIDENCE_DETECTED,
              ["uvicorn"]),
        _item("It depends on PostgreSQL.", EVIDENCE_DETECTED,
              ["requirements.txt"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_DETECTED, EVIDENCE_DETECTED, EVIDENCE_DETECTED,
        EVIDENCE_DETECTED, EVIDENCE_INFERRED]


def test_inferred_and_unknown_are_never_upgraded(service, context_service,
                                                 project, provider):
    """Scenario 7: the check only demotes."""
    _seed(context_service, project.id, stacks=[_unity_stack()])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("URP is probably configured for HDR output.", EVIDENCE_INFERRED,
              ["urp"]),
        _item("Cannot tell the render pipeline.", EVIDENCE_UNKNOWN,
              ["Packages/manifest.json"]),
    ])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_INFERRED
    assert result.technical_stack_analysis[1].evidence == EVIDENCE_UNKNOWN


@pytest.mark.parametrize("basis", [["manifest"],
                                   ["requirements.txt (missing)"],
                                   ["dependencies"]])
def test_vague_or_invented_basis_names_nothing(service, context_service,
                                               project, provider, basis):
    """Only whole names cite a fact: a word inside a path does not."""
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Manifest facts.", EVIDENCE_DETECTED, basis)])

    result = service.understand(project.id)

    assert result.technical_stack_analysis[0].evidence == EVIDENCE_INFERRED


def _prompt_for(context: object, read: object) -> str:
    return understanding_prompts.build_prompt(
        context_json=context.to_json(),
        status={"schema_version": context.schema_version,
                "completeness": read.completeness,
                "missing_sources": list(read.missing_sources),
                "sources": read.sources},
        warnings=read.warnings)


def test_budget_trimmed_tools_cannot_be_proven_by_the_manifest_path(
        session_factory, manager, project_service, context_service, tmp_path):
    """Scenario 8 (required): a real budget trim removes the tool lists.

    The prompt the model receives no longer carries ``tools``; the manifest
    path is still there. A URP claim citing that path must not pass — and
    a claim backed by a fact that survived the trim still must.
    """
    from app.projects.adapters.unity_adapter import UnityAdapter
    from app.projects.scanner import ProjectScanner

    root = tmp_path / "unity"
    for name in ("Assets", "ProjectSettings", "Packages"):
        (root / name).mkdir(parents=True)
    (root / "ProjectSettings" / "ProjectVersion.txt").write_text(
        "m_EditorVersion: 2022.3.55f1c1\n", encoding="utf-8")
    (root / "Packages" / "manifest.json").write_text(json.dumps(
        {"dependencies": {"com.unity.render-pipelines.universal": "14.0.8",
                          "com.unity.ugui": "1.0.0"}}), encoding="utf-8")
    record = project_service.register_project(str(root))
    context_service.scan_project(record.id, scanner=ProjectScanner())
    context_service.save_profile(
        record.id,
        detected_stack=[stack.to_dict()
                        for stack in UnityAdapter().stack(str(root))],
        structure_summary=ProjectScanner().scan(str(root)).to_profile_summary())
    # get_profile returns the stack already parsed, not its JSON text.
    stored = context_service.get_profile(record.id).detected_stack
    assert "urp" in stored[0]["tools"]

    reader = ProjectContextReader(session_factory=session_factory)
    full = reader.read(record.id)
    # The budget is measured against the serialised context, not the
    # prompt. The builder trims in a fixed order, so the first target that
    # removes the tool lists is found by tightening it; the assertion below
    # proves the trim did exactly that.
    trimmed, limit = _first_trim_with_tool_lists_gone(
        reader, record.id, full.context.size())
    prompt = _prompt_for(trimmed.context, trimmed)
    assert "technical_stack:stack tool lists" in \
        trimmed.context.metadata.budget["trimmed"]
    # The trim removed the tool lists (and their labels) from the prompt.
    # The stack entry itself survives, so the fallback in CitationCheck
    # does not restore the stored tools.
    assert '"urp"' not in prompt
    # The manifest path is still there, as scan output: its content, not
    # the path, is what would prove a URP claim.
    assert "Packages/manifest.json" in prompt

    provider = manager.get_instance("mock")
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["Packages/manifest.json"]),
        _item("The Unity version is 2022.3.55f1c1.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1"]),
    ])
    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager), reader=reader,
        default_budget=ContextBudget(max_chars=limit))

    result = service.understand(record.id)
    urp_claim, version_claim = result.technical_stack_analysis
    assert urp_claim.evidence == EVIDENCE_INFERRED
    assert version_claim.evidence == EVIDENCE_DETECTED


def test_trimmed_tool_lists_are_not_proven_by_a_cited_label_in_a_real_trim(
        project_service, context_service, manager, tmp_path):
    """R2-B at the real trim: the label is stored, the prompt lacks it.

    A real ``_STEP_TOOLS`` trim on a scanned Unity project. The claim
    "Detected Unity tooling includes URP" cites the tool's own label
    ("urp"); the label is in the stored stack but the prompt's stack
    carries no tools, so it must demote. The version fact survived the
    trim and must stay detected.
    """
    record = _unity_project(project_service, context_service, tmp_path)
    reader = ProjectContextReader(
        session_factory=context_service._session_factory)
    full = reader.read(record.id)
    trimmed, limit = _first_trim_with_tool_lists_gone(
        reader, record.id, full.context.size())
    assert "technical_stack:stack tool lists" in \
        trimmed.context.metadata.budget["trimmed"]
    prompt = _prompt_for(trimmed.context, trimmed)
    assert '"urp"' not in prompt

    provider = manager.get_instance("mock")
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("The Unity version is 2022.3.55f1c1.", EVIDENCE_DETECTED,
              ["2022.3.55f1c1"]),
    ])
    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager), reader=reader,
        default_budget=ContextBudget(max_chars=limit))

    result = service.understand(record.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_DETECTED]


def test_directory_listing_does_not_prove_plugin_usage(
        service, context_service, project, provider, session_factory):
    """R4: directory existence is not a reading of plugin contents."""
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets", "Plugins"], "files": []},
        "Assets": {"dirs": ["Plugins"], "files": []},
        "Assets/Plugins": {"dirs": [], "files": ["AmplifyShaderEditor.dll"]}}
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())],
          structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "directory_tree" in prompt, prompt[-2000:]
    provider.reply["text"] = _json(architecture=[
        _item("The project uses the Amplify Shader Editor plugin.",
              EVIDENCE_DETECTED, ["ROOT dirs: Plugins"]),
        _item("The project uses the Amplify Shader Editor plugin.",
              EVIDENCE_DETECTED, ["Assets/Plugins/AmplifyShaderEditor.dll"]),
        _item("The project keeps a plugins directory inside Assets.",
              EVIDENCE_DETECTED, ["ROOT dirs: Assets, Plugins"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.architecture] == [
        EVIDENCE_INFERRED, EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def test_directory_listing_does_not_prove_a_file_inside_it(
        service, context_service, project, provider, session_factory):
    """R4: a listed directory proves no file the claim puts inside it."""
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets"], "files": []},
        "Assets": {"dirs": ["Scenes"], "files": []},
        "Assets/Scenes": {"dirs": [], "files": ["DesktopCombine.unity"]}}
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())],
          structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "directory_tree" in prompt, prompt[-2000:]
    provider.reply["text"] = _json(architecture=[
        _item("Assets/Scenes/DesktopCombine.unity is the main scene.",
              EVIDENCE_DETECTED, ["ROOT dirs: Assets"]),
        _item("Assets/Scenes/DrivingDemo.unity is the main scene.",
              EVIDENCE_DETECTED, ["ROOT dirs: Assets"]),
        _item("DesktopCombine.unity is in Assets/Scenes.", EVIDENCE_DETECTED,
              ["ROOT files: DesktopCombine.unity"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.architecture] == [
        EVIDENCE_DETECTED, EVIDENCE_INFERRED, EVIDENCE_DETECTED]


def test_directory_listing_does_not_prove_scan_completeness(
        service, context_service, project, provider, session_factory):
    """R4: which directories exist says nothing about how much was read."""
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets", "Packages"], "files": []}}
    _seed(context_service, project.id, stacks=[_unity_stack(tools=())],
          structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "directory_tree" in prompt, prompt[-2000:]
    provider.reply["text"] = _json(risks=[
        _item("All root directories were fully scanned.", EVIDENCE_DETECTED,
              ["ROOT dirs: Assets, Packages"]),
        _item("The scanner read the contents of every root directory.",
              EVIDENCE_DETECTED, ["ROOT dirs: Assets, Packages"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.risks] == [
        EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def test_git_field_values_must_match(service, context_service, project,
                                     provider):
    """R3: a cited field must exist and a stated value must be the real one."""
    _seed(context_service, project.id)
    context_service.create_git_snapshot(
        project.id, branch="dev", commit_hash="b" * 40,
        status_summary=_git_status(is_dirty=True, modified=25,
                                   untracked=14, behind=2))
    provider.reply["text"] = _json(project_status=[
        _item("The working tree has 25 modified files.", EVIDENCE_DETECTED,
              ["git.modified = 25"]),
        _item("The repository is on branch dev.", EVIDENCE_DETECTED,
              ["git.branch = dev"]),
        _item("The repository is on branch main.", EVIDENCE_DETECTED,
              ["git.branch = main"]),
        _item("The project is hosted on github.com.", EVIDENCE_DETECTED,
              ["git.remote_host = github.com"]),
        _item("The working tree has 999 modified files.", EVIDENCE_DETECTED,
              ["git.modified = 999"]),
        _item("The scanner read 9999 directories.", EVIDENCE_DETECTED,
              ["structure.directories_scanned = 9999"]),
        _item("The knowledge base holds the architecture notes.",
              EVIDENCE_DETECTED, ["knowledge.architecture"]),
        _item("The repository uses LFS.", EVIDENCE_DETECTED,
              ["repo.lfs = true"]),
    ])

    result = service.understand(project.id)

    # ``knowledge.architecture`` then names a section the prompt carries
    # with a stored entry of that type, so it holds too (see
    # test_knowledge_field_names_a_stored_entry for the refusing cases).
    assert [item.evidence for item in result.project_status] == [
        EVIDENCE_DETECTED, EVIDENCE_DETECTED, EVIDENCE_INFERRED,
        EVIDENCE_INFERRED, EVIDENCE_INFERRED, EVIDENCE_INFERRED,
        EVIDENCE_DETECTED, EVIDENCE_INFERRED]


def test_delivered_context_includes_the_status_block(service,
                                                     context_service, project):
    """R2: the prompt's own status block is part of what the model saw.

    The prompt carries ``<project_context>`` and then a
    ``<context_status>`` block; a citation into ``context_status`` proves
    what that block states. ``knowledge = []`` is an absence claim: it
    holds only on an empty delivered list, never on a list with entries.
    """
    _seed(context_service, project.id, knowledge=())
    read = ProjectContextReader(
        session_factory=context_service._session_factory).read(project.id)
    assert list(read.missing_sources) == ["knowledge"]
    prompt = _prompt_for(read.context, read)
    assert "<context_status>" in prompt

    delivered = understanding_service._delivered_context(prompt)

    assert delivered["context_status"]["missing_sources"] == ["knowledge"]
    assert delivered["context_status"]["completeness"] == read.completeness
    field = understanding_service._field_matches
    assert field("context_status.missing_sources = [knowledge]", delivered)
    assert field("context_status.missing_sources = [git]", delivered) is False
    assert field("context_status.never_stated", delivered) is False
    assert field("context_status.completeness = 99%", delivered) is False
    assert field("knowledge = []", delivered) is True
    assert field("knowledge", delivered) is True
    # The delivered entry spells its kind ``knowledge_type``.
    with_notes = dict(delivered, knowledge=[{"knowledge_type": "architecture",
                                             "title": "t", "content": "c"}])
    assert field("knowledge = []", with_notes) is False
    assert field("knowledge.architecture", with_notes) is True


def test_a_listed_file_does_not_prove_the_tool_another_entry_declares(
        service, context_service, project, provider, session_factory):
    """R4: a file's existence is not a reading of its content.

    URP is a delivered tool of the project's stack, and the prompt lists
    a URP-named settings file. The file shows the file exists; the tool
    content is proven by the delivered stack fact, not by the listing.
    """
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets"], "files": []},
        "Assets": {"dirs": [], "files": [
            "UniversalRenderPipelineGlobalSettings.asset"]}}
    _seed(context_service, project.id,
          stacks=[_unity_stack(tools=("urp",))], structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "universalrenderpipelineglobalsettings.asset" in prompt.lower()
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("URP usage is corroborated by "
              "UniversalRenderPipelineGlobalSettings.asset.", EVIDENCE_DETECTED,
              ["Assets/UniversalRenderPipelineGlobalSettings.asset"]),
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_DETECTED]


def test_knowledge_field_names_a_stored_entry(service, context_service,
                                              project, provider):
    """R3: ``knowledge.<type>`` holds only for a type the context carries."""
    _seed(context_service, project.id)
    provider.reply["text"] = _json(project_status=[
        _item("The knowledge base suggests architecture decisions.",
              EVIDENCE_DETECTED, ["knowledge.deployment"]),
        _item("The knowledge base notes document the build steps.",
              EVIDENCE_DETECTED, ["knowledge.architecture"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.project_status] == [
        EVIDENCE_INFERRED, EVIDENCE_DETECTED]


# ======================================================================
# 21. Prompt 1.2: Git recommendations must not advise a blanket action
# ======================================================================
def test_an_unreadable_prompt_proves_nothing_from_stored_values(
        service, context_service, project, provider, monkeypatch):
    """d036 #1 (negative): no delivered context, no detected claim.

    The prompt cannot be read back, so nothing is known about what the
    model saw. The tool extracted from the manifest is stored and the
    stored structure carries the manifest path — neither may stand in for
    a delivered fact.
    """
    _seed(context_service, project.id, stacks=[_unity_stack()])
    monkeypatch.setattr(understanding_service, "_delivered_context",
                        lambda prompt: None)
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["Packages/manifest.json"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def test_a_read_prompt_proves_what_it_actually_carries(
        service, context_service, project, provider):
    """d036 #1 (positive): with the prompt read, delivered facts hold.

    The same claim that an unreadable prompt refuses is detected once the
    prompt is read and really carries URP.
    """
    _seed(context_service, project.id, stacks=[_unity_stack()])
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["urp"]),
        _item("Detected Unity tooling includes URP.", EVIDENCE_DETECTED,
              ["Packages/manifest.json"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_DETECTED, EVIDENCE_DETECTED]


def test_a_stored_technology_the_prompt_lacks_is_not_restored(
        service, context_service, project, provider, session_factory):
    """d036 #1: the claim's own text cannot re-deliver a stored name.

    The stack carries Angular among its tools, and the prompt carries
    it too (the builder embeds the context verbatim, so this test builds
    the prompt without that one label on purpose). A claim naming Angular
    cites a file and says Angular is used: the stored label is no
    evidence the model saw it.
    """
    stack = _stack("web", "web", "JavaScript", "React",
                   ("package.json",))
    stack["tools"] = ["angular"]
    _seed(context_service, project.id, stacks=[stack])
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    # The label list the trim removed: the prompt still carries the stack.
    without = prompt.replace(', "tools": ["angular"]', ', "tools": []')
    assert "angular" not in without.lower()
    register = understanding_service.CitationCheck(read.context,
                                                   prompt=without)
    claim = {"text": "The project uses Angular for its interface.",
             "evidence": "detected", "basis": ["package.json"]}

    assert register._settle(claim, text=claim["text"]) == EVIDENCE_INFERRED


def test_a_cited_value_must_equal_the_delivered_one(
        service, context_service, project, provider):
    """d036 #2: a stated value is checked against the delivered value.

    The snapshot says ``main``. The citation states ``main`` (detected),
    ``dev`` (another value, inferred), and the field alone (a reference,
    detected). The key outside the snapshot is invented (inferred).
    """
    _seed(context_service, project.id, git=False)
    context_service.create_git_snapshot(
        project.id, branch="main", commit_hash="a" * 40,
        status_summary=_git_status())
    provider.reply["text"] = _json(project_status=[
        _item("Development happens on main.", EVIDENCE_DETECTED,
              ["git.branch = main"]),
        _item("Development happens on dev.", EVIDENCE_DETECTED,
              ["git.branch = dev"]),
        _item("The repository records a branch.", EVIDENCE_DETECTED,
              ["git.branch"]),
        _item("The repository records a fork.", EVIDENCE_DETECTED,
              ["git.is_fork = true"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.project_status] == [
        EVIDENCE_DETECTED, EVIDENCE_INFERRED, EVIDENCE_DETECTED,
        EVIDENCE_INFERRED]


def test_a_latin_tool_name_touching_chinese_text_is_still_named(
        service, context_service, project, provider, session_factory):
    """CJK word boundary: "使用URP渲染" and "physics系列" name the tool.

    CJK is not a Latin word character, so the boundary stops at it and the
    tool is seen. The cited file is in the prompt's listing, which proves
    the file exists, not the tool's content, so both claims must be
    demoted; this locks the boundary in so a later tightening cannot make
    the hint invisible again and let a file-only claim stay detected.
    """
    summary = _summary()
    summary["directory_tree"] = {
        "ROOT": {"dirs": ["Assets"], "files": []},
        "Assets": {"dirs": [], "files": ["Settings.asset"]}}
    _seed(context_service, project.id,
          stacks=[_unity_stack(tools=("urp", "physics"))], structure=summary)
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    prompt = _prompt_for(read.context, read)
    assert "settings.asset" in prompt.lower()
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("使用URP渲染。", EVIDENCE_DETECTED, ["Assets/Settings.asset"]),
        _item("包含physics系列效果。", EVIDENCE_DETECTED,
              ["Assets/Settings.asset"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_INFERRED, EVIDENCE_INFERRED]


def test_a_latin_tool_name_touching_chinese_text_is_still_proven_when_delivered(
        service, context_service, project, provider, session_factory):
    """CJK word boundary: the evidence file still proves a delivered tool.

    The same claims cite the manifest the stack entry yielded its tools
    from, so the fact was delivered and cited at the right kind: detected.
    The boundary fix must not demote a claim it merely failed to see
    before.
    """
    _seed(context_service, project.id,
          stacks=[_unity_stack(tools=("urp", "physics"))])
    read = ProjectContextReader(session_factory=session_factory).read(
        project.id)
    _prompt_for(read.context, read)  # the real prompt carries both tools
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("使用URP渲染。", EVIDENCE_DETECTED, ["Packages/manifest.json"]),
        _item("包含physics系列效果。", EVIDENCE_DETECTED,
              ["Packages/manifest.json"]),
    ])

    result = service.understand(project.id)

    assert [item.evidence for item in result.technical_stack_analysis] == [
        EVIDENCE_DETECTED, EVIDENCE_DETECTED]


def test_the_word_boundary_still_holds_inside_latin_words():
    """The CJK fix widens the boundary for CJK only, not for Latin text.

    "corrupted" and "URPs" do not name URP; a version still matches itself
    next to Chinese text and as the tail of a decimal is not broken.
    """
    assert understanding_service._mentions("urp", "corrupted") is False
    assert understanding_service._mentions("urp", "37 urps are used") is False
    assert understanding_service._mentions("urp", "使用urp渲染") is True
    # ``_mentions`` is called on lowercased text by every caller.
    assert understanding_service._mentions("urp", "使用URP渲染。".lower()) is True
    assert understanding_service._mentions("physics",
                                           "包含physics系列效果。".lower()) is True
    assert understanding_service._mentions("2022.3.55f1c1",
                                           "版本2022.3.55f1c1已确认") is True
    # A digit joined by "." continues the word: "unity.1" is not Unity.
    assert understanding_service._mentions("unity", "使用unity.1") is False
    assert understanding_service._mentions("unity", "the unity.1 build") is False


def test_prompt_version_and_git_recommendation_guard():
    prompt = understanding_prompts._INSTRUCTIONS

    assert understanding_prompts.PROMPT_VERSION == "1.2"
    assert "do not recommend committing, stashing, resetting or deleting" \
        in prompt
    assert "reviewing the diff and the untracked files" in prompt
    assert "identifying which untracked files matter" in prompt
    assert "the final action is the user's decision" in prompt
    # The rest of the prompt contract is unchanged by 1.2.
    assert "EXACTLY ONE top-level JSON object" in prompt
    assert "never invent directories" in prompt


def test_json_and_dict_agree(service, context_service, project):
    _seed(context_service, project.id)

    result = service.understand(project.id)

    assert json.loads(result.to_json()) == json.loads(
        json.dumps(result.to_dict(), ensure_ascii=False))


# ======================================================================
# Extension D — full chain through every layer
# ======================================================================
def test_full_chain_reader_builder_service_provider_result(
        session_factory, project_service, context_service, manager,
        tmp_path):
    from app.projects.adapters.python_adapter import PythonAdapter
    from app.projects.git_analyzer import GitAnalyzer
    from app.projects.registry import AdapterRegistry
    from app.projects.scanner import ProjectScanner

    root = tmp_path / "chain"
    root.mkdir()
    record = project_service.register_project(str(root))
    (root / "pyproject.toml").write_text(
        '[project]\nname = "chain"\nversion = "0.1.0"\n\n'
        '[tool.poetry.dependencies]\npython = "^3.12"\n'
        'fastapi = "^0.110"\n', encoding="utf-8")
    (root / "main.py").write_text("print('hi')\n", encoding="utf-8")
    context_service.scan_project(record.id, scanner=ProjectScanner())
    registry = AdapterRegistry()
    registry.register(PythonAdapter())
    context_service.detect_stack(record.id, registry=registry)
    context_service.create_knowledge(record.id, "architecture", "Entry",
                                     "main.py")
    context_service.refresh_git(record.id, analyzer=GitAnalyzer())

    service = ProjectUnderstandingService(
        ai_service=AIService(manager=manager),
        reader=ProjectContextReader(session_factory=session_factory))
    provider = manager.get_instance("mock")
    provider.reply["text"] = _json(technical_stack_analysis=[
        _item("Python 3.12 with FastAPI.", EVIDENCE_DETECTED,
              ["pyproject.toml"])])

    result = service.understand(record.id)

    prompt = provider.chat_calls[0]["prompt"]
    assert '"kind": "python"' in prompt
    assert '"framework": "FastAPI"' in prompt
    assert '"files_scanned"' in prompt
    assert "Entry" in prompt
    # Every source this chain writes arrived. The profile is fresh and has
    # no metadata, and the fixture's empty .git is not a repository, so the
    # profile and Git may read as partial details.
    sources = _context_sources(prompt)
    print("SOURCES", sources)
    assert all(sources[source] == "read"
               for source in ("structure", "stack", "knowledge"))
    assert result.technical_stack_analysis[0].evidence == EVIDENCE_DETECTED
    assert ProjectUnderstandingResult.from_json(result.to_json()).to_dict() \
        == result.to_dict()


def _context_sources(prompt):
    """Read the per-source states out of the embedded context status."""
    opening, closing = "<context_status>\n", "\n</context_status>"
    start = prompt.index(opening) + len(opening)
    end = prompt.index(closing)
    return json.loads(prompt[start:end])["sources"]
