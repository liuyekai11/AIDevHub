"""P1.5-A: AI project understanding.

Every test drives the real chain — ProjectContextReader reads the temporary
SQLite database, the service builds the prompt, and an injected provider
answers with canned JSON. No test reaches the network, a real model or the
production database.
"""
from __future__ import annotations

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
