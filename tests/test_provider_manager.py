"""Tests for the unified provider management layer (P1.3-B)."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.ai import deepseek_provider
from app.ai.ai_service import AIService
from app.ai.base_provider import BaseProvider
from app.ai.deepseek_provider import DeepSeekProvider
from app.ai.model_registry import ModelInfo, ModelRegistry
from app.ai.provider_manager import (
    ProviderManager,
    ProviderRegistration,
    ProviderState,
)
from app.core.exceptions import ProviderError


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
class FakeProvider(BaseProvider):
    provider_name = "fake"
    supported_models = ["fake-1"]

    def __init__(self, api_key=None, base_url=None, timeout=60.0, **kwargs):
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)
        self.extra = kwargs
        self.chat_calls = []
        self.connection_result = {"ok": True, "transport": "http", "models": []}

    def test_connection(self):
        return dict(self.connection_result)

    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        self.chat_calls.append((model, prompt, max_tokens, temperature))
        self.request_options = request_options
        return {"success": True, "text": f"echo:{prompt}", "transport": "http",
                "model": model, "provider": self.provider_name}


class ExplodingProvider(BaseProvider):
    provider_name = "boom"

    def __init__(self, *args, **kwargs):
        raise RuntimeError("secret-detail /sk-LIVE-key-should-not-leak")

    def test_connection(self):
        return {"ok": False}

    def chat(self, model, prompt, max_tokens=64, temperature=None):
        return {"success": False}


def _settings(**overrides):
    values = {
        "deepseek_base_url": "https://api.deepseek.com",
        "default_model": "deepseek-flash",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _manager(environ=None, settings=None, registry=None):
    return ProviderManager(settings=settings or _settings(),
                           environ=environ if environ is not None else {},
                           model_registry=registry)


def _fake_registration(api_key_env="FAKE_API_KEY", base_url_setting=None):
    return ProviderRegistration(
        provider_id="fake",
        provider_class=FakeProvider,
        display_name="Fake",
        description="test provider",
        api_key_env=api_key_env,
        base_url_setting=base_url_setting,
    )


def _registry_with(*models):
    registry = ModelRegistry()
    registry._models.clear()
    for model in models:
        registry.register(model)
    return registry


# ----------------------------------------------------------------------
# 1. Registration
# ----------------------------------------------------------------------
def test_register_provider_success():
    manager = _manager()
    manager.register(_fake_registration())
    assert manager.is_registered("fake")
    assert manager.get_state("fake") == ProviderState.NOT_CONFIGURED


def test_duplicate_registration_raises():
    manager = _manager()
    manager.register(_fake_registration())
    with pytest.raises(ProviderError, match="already registered"):
        manager.register(_fake_registration())


def test_duplicate_registration_with_overwrite():
    manager = _manager()
    manager.register(_fake_registration())
    manager.register(ProviderRegistration(
        provider_id="fake", provider_class=DeepSeekProvider,
        display_name="Fake v2"), overwrite=True)
    assert manager.get_registration("fake").display_name == "Fake v2"


def test_registration_rejects_non_provider_class():
    with pytest.raises(ProviderError, match="BaseProvider"):
        ProviderRegistration(provider_id="x", provider_class=object,
                             display_name="X")


def test_registration_rejects_empty_id():
    with pytest.raises(ProviderError, match="non-empty"):
        ProviderRegistration(provider_id="  ", provider_class=FakeProvider,
                             display_name="X")


def test_unregister_provider():
    manager = _manager()
    manager.register(_fake_registration())
    manager.unregister("fake")
    assert not manager.is_registered("fake")


# ----------------------------------------------------------------------
# 3/4. Queries
# ----------------------------------------------------------------------
def test_get_registration_and_list():
    manager = _manager()
    manager.register(_fake_registration())
    registration = manager.get_registration("fake")
    assert registration.display_name == "Fake"
    assert [r.provider_id for r in manager.list_registrations()] == ["fake"]


def test_unknown_provider_queries():
    manager = _manager()
    assert manager.get_registration("missing") is None
    assert manager.is_registered("missing") is False
    with pytest.raises(ProviderError, match="not registered"):
        manager.get_instance("missing")
    with pytest.raises(ProviderError, match="not registered"):
        manager.get_state("missing")
    with pytest.raises(ProviderError, match="not registered"):
        manager.list_models("missing")


# ----------------------------------------------------------------------
# 5. Instance creation and caching
# ----------------------------------------------------------------------
def test_get_instance_creates_and_caches():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    first = manager.get_instance("fake")
    second = manager.get_instance("fake")
    assert first is second
    assert isinstance(first, FakeProvider)
    assert manager.get_state("fake") == ProviderState.AVAILABLE


def test_instance_is_lazy(tmp_path):
    manager = _manager({"FAKE_API_KEY": "k"})
    constructed = []

    class Tracking(FakeProvider):
        def __init__(self, *args, **kwargs):
            constructed.append(True)
            super().__init__(*args, **kwargs)

    manager.register(ProviderRegistration(
        provider_id="tracking", provider_class=Tracking,
        display_name="T", api_key_env="FAKE_API_KEY"))
    assert constructed == []
    manager.get_instance("tracking")
    assert constructed == [True]


def test_reset_instance_recreates():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    first = manager.get_instance("fake")
    manager.reset_instance("fake")
    second = manager.get_instance("fake")
    assert first is not second


def test_registration_forwards_configuration():
    manager = _manager({"FAKE_API_KEY": "abcdef"})
    manager.register(_fake_registration(base_url_setting="deepseek_base_url"))
    instance = manager.get_instance("fake")
    assert instance.api_key == "abcdef"
    assert instance.base_url == "https://api.deepseek.com"


# ----------------------------------------------------------------------
# 6. Initialization failure
# ----------------------------------------------------------------------
def test_initialization_failure_sets_state_and_hides_detail():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(ProviderRegistration(
        provider_id="boom", provider_class=ExplodingProvider,
        display_name="Boom", api_key_env="FAKE_API_KEY"))
    with pytest.raises(ProviderError) as excinfo:
        manager.get_instance("boom")
    message = str(excinfo.value)
    assert "failed to initialize" in message
    assert "sk-LIVE" not in message
    assert "secret-detail" not in message
    assert manager.get_state("boom") == ProviderState.INITIALIZATION_FAILED
    assert manager.last_error("boom") == "initialization_failed"


# ----------------------------------------------------------------------
# 7. Incomplete / invalid configuration
# ----------------------------------------------------------------------
def test_missing_api_key_is_not_configured():
    manager = _manager({})
    manager.register(_fake_registration())
    with pytest.raises(ProviderError, match="not_configured"):
        manager.get_instance("fake")
    assert manager.get_state("fake") == ProviderState.NOT_CONFIGURED


def test_invalid_base_url_is_configuration_invalid():
    manager = _manager({"FAKE_API_KEY": "k"},
                       settings=_settings(deepseek_base_url="not-a-url"))
    manager.register(_fake_registration(base_url_setting="deepseek_base_url"))
    with pytest.raises(ProviderError, match="configuration_invalid"):
        manager.get_instance("fake")
    assert manager.get_state("fake") == ProviderState.CONFIGURATION_INVALID


def test_api_key_value_never_appears_in_state():
    manager = _manager({"FAKE_API_KEY": "super-secret-key"})
    manager.register(_fake_registration())
    manager.get_instance("fake")
    for state in ProviderState:
        assert "super-secret-key" not in state.value
    assert "super-secret-key" not in manager.get_state("fake").value


# ----------------------------------------------------------------------
# 8. State semantics
# ----------------------------------------------------------------------
def test_available_means_constructed_not_connected():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")
    assert manager.get_state("fake") == ProviderState.AVAILABLE
    assert instance.connection_result == {"ok": True, "transport": "http",
                                          "models": []}


def test_state_query_does_not_create_instance():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    # Configured providers report a config-derived state before first use...
    assert manager.get_state("fake") == ProviderState.AVAILABLE
    # ...but querying never materialises an instance.
    assert manager.has_instance("fake") is False


def test_state_before_use_reflects_configuration():
    valid = _manager({"FAKE_API_KEY": "k"})
    valid.register(_fake_registration())
    assert valid.get_state("fake") == ProviderState.AVAILABLE

    missing_key = _manager({})
    missing_key.register(_fake_registration())
    assert missing_key.get_state("fake") == ProviderState.NOT_CONFIGURED

    bad_url = _manager({"FAKE_API_KEY": "k"},
                       settings=_settings(deepseek_base_url="nope"))
    bad_url.register(_fake_registration(base_url_setting="deepseek_base_url"))
    assert bad_url.get_state("fake") == ProviderState.CONFIGURATION_INVALID


def test_get_state_performs_no_network_requests():
    manager = _manager({"DEEPSEEK_API_KEY": "k"})
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=DeepSeekProvider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))
    with patch.object(deepseek_provider.requests, "get") as get, \
            patch.object(deepseek_provider.requests, "post") as post:
        manager.get_state("deepseek")
        manager.list_models("deepseek")
        assert get.call_count == 0
        assert post.call_count == 0


def test_check_connection_success_sets_available():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    result = manager.check_connection("fake")
    assert result["ok"] is True
    assert manager.get_state("fake") == ProviderState.AVAILABLE


def test_check_connection_failure_sets_connection_failed():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")
    instance.connection_result = {"ok": False, "error": "timeout"}
    result = manager.check_connection("fake")
    assert result["ok"] is False
    assert manager.get_state("fake") == ProviderState.CONNECTION_FAILED
    assert manager.last_error("fake") == "timeout"


def test_check_connection_recovers_after_failure():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")
    instance.connection_result = {"ok": False, "error": "timeout"}
    manager.check_connection("fake")
    instance.connection_result = {"ok": True}
    manager.check_connection("fake")
    assert manager.get_state("fake") == ProviderState.AVAILABLE
    assert manager.last_error("fake") is None


def test_check_connection_exception_sets_connection_failed():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")

    def boom():
        raise RuntimeError("secret-detail /sk-LIVE-key-should-not-leak")

    instance.test_connection = boom
    result = manager.check_connection("fake")
    assert result == {"ok": False, "error": "connection_check_failed"}
    assert manager.get_state("fake") == ProviderState.CONNECTION_FAILED
    assert manager.last_error("fake") == "connection_check_failed"


def test_check_connection_exception_text_does_not_leak(caplog):
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")

    def boom():
        raise RuntimeError("secret-detail /sk-LIVE-key-should-not-leak")

    instance.test_connection = boom
    with caplog.at_level("DEBUG"):
        result = manager.check_connection("fake")
    leaked = " ".join([str(result), " ".join(caplog.messages)])
    assert "sk-LIVE" not in leaked
    assert "secret-detail" not in leaked


def test_check_connection_recovers_after_exception():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")
    instance.test_connection = lambda: (_ for _ in ()).throw(RuntimeError("x"))
    manager.check_connection("fake")
    assert manager.get_state("fake") == ProviderState.CONNECTION_FAILED
    del instance.test_connection
    instance.connection_result = {"ok": True}
    manager.check_connection("fake")
    assert manager.get_state("fake") == ProviderState.AVAILABLE
    assert manager.last_error("fake") is None


# ----------------------------------------------------------------------
# 9. Provider and model association
# ----------------------------------------------------------------------
def test_models_linked_to_provider():
    registry = _registry_with(
        ModelInfo("fake-1", provider="fake", purpose="a"),
        ModelInfo("fake-2", provider="fake", purpose="b"),
        ModelInfo("other-1", provider="other", purpose="c"),
    )
    manager = _manager({"FAKE_API_KEY": "k"}, registry=registry)
    manager.register(_fake_registration())
    ids = [m.model_id for m in manager.list_models("fake")]
    assert ids == ["fake-1", "fake-2"]


def test_disabled_models_are_filtered():
    registry = _registry_with(
        ModelInfo("fake-1", provider="fake", purpose="a"),
        ModelInfo("fake-off", provider="fake", purpose="b", enabled=False),
    )
    manager = _manager({"FAKE_API_KEY": "k"}, registry=registry)
    manager.register(_fake_registration())
    assert [m.model_id for m in manager.list_models("fake")] == ["fake-1"]


def test_manager_does_not_store_model_data():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    assert not hasattr(manager, "models")
    assert not hasattr(manager, "register_model")
    assert "model" not in ProviderRegistration.__dataclass_fields__


def test_resolve_model_to_provider_instance():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    manager = _manager({"FAKE_API_KEY": "k"}, registry=registry)
    manager.register(_fake_registration())
    provider_id, instance = manager.resolve("fake-1")
    assert provider_id == "fake"
    assert isinstance(instance, FakeProvider)
    assert manager.resolve("fake-1")[1] is instance


def test_resolve_unknown_or_disabled_model_raises():
    registry = _registry_with(
        ModelInfo("fake-off", provider="fake", purpose="a", enabled=False))
    manager = _manager({"FAKE_API_KEY": "k"}, registry=registry)
    manager.register(_fake_registration())
    with pytest.raises(ProviderError, match="not registered"):
        manager.resolve("nope")
    with pytest.raises(ProviderError, match="disabled"):
        manager.resolve("fake-off")


def test_resolve_model_whose_provider_is_unregistered():
    registry = _registry_with(
        ModelInfo("orphan", provider="ghost", purpose="a"))
    manager = _manager({}, registry=registry)
    with pytest.raises(ProviderError, match="not registered"):
        manager.resolve("orphan")


# ----------------------------------------------------------------------
# 10. Multiple providers
# ----------------------------------------------------------------------
def test_multiple_providers_coexist():
    manager = _manager({"FAKE_API_KEY": "k", "OTHER_API_KEY": "k2"})
    manager.register(_fake_registration())
    manager.register(ProviderRegistration(
        provider_id="other", provider_class=FakeProvider,
        display_name="Other", api_key_env="OTHER_API_KEY"))
    fake = manager.get_instance("fake")
    other = manager.get_instance("other")
    assert fake is not other
    assert manager.get_instance("fake") is fake
    assert {r.provider_id for r in manager.list_registrations()} == {
        "fake", "other"}


def test_managers_are_independent():
    first = _manager({"FAKE_API_KEY": "k"})
    second = _manager({"FAKE_API_KEY": "k"})
    first.register(_fake_registration())
    assert not second.is_registered("fake")
    assert first.get_instance("fake") is not None


# ----------------------------------------------------------------------
# 11. DeepSeek compatibility
# ----------------------------------------------------------------------
def test_deepseek_works_through_manager():
    settings = _settings(deepseek_base_url="https://example.invalid/v1")
    manager = _manager({"DEEPSEEK_API_KEY": "test-key"}, settings=settings)
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=DeepSeekProvider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))

    response = MagicMock(status_code=200)
    response.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": "hi"},
                     "finish_reason": "stop"}],
        "usage": {"total_tokens": 2},
    }
    with patch.object(deepseek_provider.importlib, "import_module",
                      side_effect=ModuleNotFoundError("openai")), \
            patch.object(deepseek_provider.requests, "post",
                         return_value=response) as post:
        provider = manager.get_instance("deepseek")
        result = provider.chat("deepseek-flash", "hello")

    assert isinstance(provider, DeepSeekProvider)
    assert result["success"] is True
    assert result["transport"] == "http"
    assert result["text"] == "hi"
    post.assert_called_once()


def test_deepseek_state_is_not_available_without_key():
    manager = _manager({})
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=DeepSeekProvider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))
    assert manager.get_state("deepseek") == ProviderState.NOT_CONFIGURED


# ----------------------------------------------------------------------
# 12. AIService call flow
# ----------------------------------------------------------------------
def _service_with_fake(environ=None, registry=None, settings=None):
    settings = settings or _settings(default_model="fake-1")
    manager = _manager(environ if environ is not None else {"FAKE_API_KEY": "k"},
                       settings=settings, registry=registry)
    manager.register(_fake_registration())
    return AIService(manager=manager, settings=settings)


def test_ai_service_chat_returns_provider_dict():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    service = _service_with_fake(registry=registry)
    result = service.chat("ping", max_tokens=8, temperature=0.2)
    assert result["success"] is True
    assert result["text"] == "echo:ping"
    assert result["provider"] == "fake"
    instance = service.manager.get_instance("fake")
    assert instance.chat_calls == [("fake-1", "ping", 8, 0.2)]


def test_ai_service_uses_default_model_when_omitted():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    service = _service_with_fake(registry=registry)
    result = service.chat("x")
    assert result["model"] == "fake-1"


def test_ai_service_unknown_model_raises():
    service = _service_with_fake(registry=_registry_with())
    with pytest.raises(ProviderError):
        service.chat("x", model="missing-model")


def test_ai_service_state_and_models():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    service = _service_with_fake(registry=registry)
    assert service.provider_state("fake") == ProviderState.AVAILABLE
    assert service.manager.get_state("fake") is ProviderState.AVAILABLE
    assert [m.model_id for m in service.available_models()] == ["fake-1"]


def test_ai_service_check_provider_delegates():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    service = _service_with_fake(registry=registry)
    result = service.check_provider("fake")
    assert result["ok"] is True
    assert service.provider_state("fake") == ProviderState.AVAILABLE


def test_ai_service_register_default_providers():
    service = AIService(manager=_manager({}))
    service.register_default_providers()
    registration = service.manager.get_registration("deepseek")
    assert registration is not None
    assert registration.provider_class is DeepSeekProvider


def test_ai_service_construction_is_offline():
    with patch.object(deepseek_provider.requests, "get") as get, \
            patch.object(deepseek_provider.requests, "post") as post:
        service = AIService(manager=_manager({"DEEPSEEK_API_KEY": "k"}))
        service.register_default_providers()
        service.provider_state("deepseek")
        assert get.call_count == 0
        assert post.call_count == 0


# ----------------------------------------------------------------------
# P1.3-C: C2/C4 refresh
# ----------------------------------------------------------------------
def test_refresh_recreates_with_new_configuration():
    settings = _settings()
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings)
    manager.register(_fake_registration(base_url_setting="deepseek_base_url"))
    first = manager.get_instance("fake")
    assert first.base_url == "https://api.deepseek.com"

    settings.deepseek_base_url = "https://changed.example"
    assert manager.get_instance("fake") is first  # stale until refreshed
    manager.refresh("fake")
    assert manager.get_instance("fake") is not first
    assert manager.get_instance("fake").base_url == "https://changed.example"
    assert manager.get_state("fake") == ProviderState.AVAILABLE


def test_refresh_redetects_removed_api_key():
    environ = {"FAKE_API_KEY": "k"}
    manager = _manager(environ)
    manager.register(_fake_registration())
    manager.get_instance("fake")
    assert manager.get_state("fake") == ProviderState.AVAILABLE

    del environ["FAKE_API_KEY"]
    assert manager.get_state("fake") == ProviderState.AVAILABLE  # cached
    manager.refresh("fake")
    assert manager.get_state("fake") == ProviderState.NOT_CONFIGURED
    assert manager.has_instance("fake") is False


def test_refresh_affects_only_target_provider():
    manager = _manager({"FAKE_API_KEY": "k", "OTHER_API_KEY": "k2"})
    manager.register(_fake_registration())
    manager.register(ProviderRegistration(
        provider_id="other", provider_class=FakeProvider,
        display_name="Other", api_key_env="OTHER_API_KEY"))
    fake = manager.get_instance("fake")
    other = manager.get_instance("other")
    manager.refresh("fake")
    assert manager.get_instance("fake") is not fake
    assert manager.get_instance("other") is other
    assert manager.get_state("other") == ProviderState.AVAILABLE


def test_refresh_requires_registration_and_stays_offline():
    manager = _manager()
    with pytest.raises(ProviderError, match="not registered"):
        manager.refresh("missing")
    with pytest.raises(ProviderError, match="not registered"):
        manager.has_instance("missing")
    with patch.object(deepseek_provider.requests, "get") as get, \
            patch.object(deepseek_provider.requests, "post") as post:
        manager.register(_fake_registration())
        manager.refresh("fake")
        manager.has_instance("fake")
        assert get.call_count == 0
        assert post.call_count == 0


def test_refresh_clears_error_state():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    instance = manager.get_instance("fake")
    instance.connection_result = {"ok": False, "error": "timeout"}
    manager.check_connection("fake")
    assert manager.last_error("fake") == "timeout"
    manager.refresh("fake")
    assert manager.last_error("fake") is None
    assert manager.get_state("fake") == ProviderState.AVAILABLE


def test_reset_instance_remains_available_alias():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    first = manager.get_instance("fake")
    manager.reset_instance("fake")
    assert manager.has_instance("fake") is False
    assert manager.get_instance("fake") is not first


# ----------------------------------------------------------------------
# P1.3-C: L1/L2/L3 internals
# ----------------------------------------------------------------------
def test_has_instance_tracks_cache_only():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    assert manager.has_instance("fake") is False
    manager.get_instance("fake")
    assert manager.has_instance("fake") is True
    manager.unregister("fake")
    with pytest.raises(ProviderError, match="not registered"):
        manager.has_instance("fake")


def test_state_derivation_does_not_create_instance():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    assert manager.get_state("fake") == ProviderState.AVAILABLE
    assert manager.has_instance("fake") is False
    assert not hasattr(manager, "peek_state")  # L2: folded into _derive_state


def test_overwrite_false_does_not_clear_existing_registration():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    first = manager.get_instance("fake")
    with pytest.raises(ProviderError, match="already registered"):
        manager.register(_fake_registration())
    assert manager.get_instance("fake") is first
    assert manager.get_state("fake") == ProviderState.AVAILABLE


def test_unregister_clears_all_caches():
    manager = _manager({"FAKE_API_KEY": "k"})
    manager.register(_fake_registration())
    manager.get_instance("fake")
    manager.unregister("fake")
    assert not manager.is_registered("fake")
    with pytest.raises(ProviderError, match="not registered"):
        manager.get_state("fake")
    with pytest.raises(ProviderError, match="not registered"):
        manager.last_error("fake")


# ----------------------------------------------------------------------
# P1.3-C: C3 settings source
# ----------------------------------------------------------------------
def test_ai_service_defaults_to_manager_settings():
    settings = _settings(default_model="fake-1")
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
    manager.register(_fake_registration())
    service = AIService(manager=manager)
    assert service.settings is settings  # same source, no silent copy
    assert service.settings is manager.settings

    result = service.chat("ping")
    assert result["model"] == "fake-1"


def test_ai_service_rejects_conflicting_settings():
    manager = _manager({"FAKE_API_KEY": "k"})
    with pytest.raises(ValueError, match="manager.settings"):
        AIService(manager=manager, settings=_settings(default_model="other"))


def test_ai_service_accepts_matching_settings_object():
    settings = _settings(default_model="fake-1")
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings)
    service = AIService(manager=manager, settings=settings)
    assert service.settings is settings


def test_provider_manager_settings_property_is_read_only():
    settings = _settings()
    manager = _manager(settings=settings)
    assert manager.settings is settings
    with pytest.raises(AttributeError):
        manager.settings = _settings()


# ----------------------------------------------------------------------
# P1.3-C: AIService dict safety
# ----------------------------------------------------------------------
class SharedDictProvider(FakeProvider):
    shared_result = {"success": True, "text": "shared"}

    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        self.chat_calls.append((model, prompt, max_tokens, temperature))
        return self.shared_result


def test_ai_service_chat_does_not_mutate_provider_dict():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    settings = _settings(default_model="fake-1")
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
    manager.register(ProviderRegistration(
        provider_id="fake", provider_class=SharedDictProvider,
        display_name="Fake", api_key_env="FAKE_API_KEY"))
    service = AIService(manager=manager)

    result = service.chat("ping")
    assert result is not SharedDictProvider.shared_result
    assert SharedDictProvider.shared_result == {"success": True, "text": "shared"}
    assert result["provider"] == "fake"
    assert result["model"] == "fake-1"


def test_ai_service_chat_keeps_provider_set_fields():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    settings = _settings(default_model="fake-1")
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
    manager.register(ProviderRegistration(
        provider_id="fake", provider_class=FakeProvider,
        display_name="Fake", api_key_env="FAKE_API_KEY"))
    service = AIService(manager=manager)

    result = service.chat("ping")
    assert result["provider"] == "fake"  # provider's own value wins
    assert result["text"] == "echo:ping"


# ----------------------------------------------------------------------
# P1.3-C1: DeepSeekProvider raising test_connection
# ----------------------------------------------------------------------
class RaisingDeepSeekProvider(DeepSeekProvider):
    """Real DeepSeek provider whose connection probe raises."""

    def __init__(self, *args, **kwargs):
        # Force the HTTP path so no SDK client is built during the test.
        with patch.object(deepseek_provider.importlib, "import_module",
                          side_effect=ModuleNotFoundError("openai")):
            super().__init__(*args, **kwargs)


def _raising_deepseek_manager(**instance_attrs):
    manager = _manager({"DEEPSEEK_API_KEY": "sk-LIVE-deepseek-key"},
                       settings=_settings(
                           deepseek_base_url="https://example.invalid/v1"))
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=RaisingDeepSeekProvider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))
    instance = manager.get_instance("deepseek")
    for name, value in instance_attrs.items():
        setattr(instance, name, value)
    return manager


def test_deepseek_raising_check_is_caught_and_classified(caplog):
    manager = _raising_deepseek_manager()
    instance = manager.get_instance("deepseek")
    assert instance.client is None  # HTTP path, no SDK client

    def boom():
        raise RuntimeError("sk-LIVE-deepseek-key /sk-LIVE response body")

    instance.test_connection = boom
    with caplog.at_level("DEBUG"):
        result = manager.check_connection("deepseek")

    assert result == {"ok": False, "error": "connection_check_failed"}
    assert manager.get_state("deepseek") == ProviderState.CONNECTION_FAILED
    assert manager.last_error("deepseek") == "connection_check_failed"
    leaked = " ".join([repr(result), str(manager.get_state("deepseek")),
                       str(manager.last_error("deepseek")),
                       " ".join(caplog.messages)])
    assert "sk-LIVE" not in leaked
    assert "response body" not in leaked


def test_deepseek_recovers_after_raising_check():
    manager = _raising_deepseek_manager()
    instance = manager.get_instance("deepseek")
    instance.test_connection = lambda: (_ for _ in ()).throw(
        RuntimeError("sk-LIVE-deepseek-key"))
    manager.check_connection("deepseek")
    assert manager.get_state("deepseek") == ProviderState.CONNECTION_FAILED

    del instance.test_connection  # back to the real implementation
    response = MagicMock(status_code=200)
    response.json.return_value = {"data": [{"id": "deepseek-flash"}]}
    with patch.object(deepseek_provider.requests, "get",
                      return_value=response) as get:
        result = manager.check_connection("deepseek")

    assert result["ok"] is True
    assert result["models"] == ["deepseek-flash"]
    assert manager.get_state("deepseek") == ProviderState.AVAILABLE
    assert manager.last_error("deepseek") is None
    get.assert_called_once()


# ----------------------------------------------------------------------
# P1.3-C1: Provider-supplied result fields keep priority through AIService
# ----------------------------------------------------------------------
class CustomFieldsProvider(FakeProvider):
    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        self.chat_calls.append((model, prompt, max_tokens, temperature))
        return {"success": True, "provider": "custom-provider",
                "model": "custom-model"}


def test_ai_service_preserves_provider_custom_fields():
    registry = _registry_with(ModelInfo("fake-1", provider="fake", purpose="a"))
    settings = _settings(default_model="fake-1")
    manager = _manager({"FAKE_API_KEY": "k"}, settings=settings, registry=registry)
    manager.register(ProviderRegistration(
        provider_id="fake", provider_class=CustomFieldsProvider,
        display_name="Fake", api_key_env="FAKE_API_KEY"))
    service = AIService(manager=manager)
    instance = manager.get_instance("fake")
    original = CustomFieldsProvider.chat(
        instance, "ping", 64)  # what the provider returns

    result = service.chat("ping")

    assert result is not original
    assert original == {"success": True, "provider": "custom-provider",
                        "model": "custom-model"}
    assert result["success"] is True
    assert result["provider"] == "custom-provider"
    assert result["model"] == "custom-model"


# ----------------------------------------------------------------------
# P1.3-B: every check result names the key source the probe used
# ----------------------------------------------------------------------
def _store_manager(tmp_path, environ, *, allow_saved=True):
    from app.ai.credential_store import ProviderCredentialStore

    store = ProviderCredentialStore.under(tmp_path)
    manager = ProviderManager(settings=_settings(), environ=dict(environ),
                              credential_store=store)
    manager.set_credentials(store, allow_saved=allow_saved)
    manager.register(_fake_registration())
    return manager, store


def _keyless_registration(api_key_env=None):
    return ProviderRegistration(
        provider_id="fake", provider_class=FakeProvider,
        display_name="Fake", api_key_env=api_key_env)


def test_check_connection_stamps_the_environment_source(tmp_path):
    manager, _store = _store_manager(tmp_path, {"FAKE_API_KEY": "k"})
    instance = manager.get_instance("fake")
    before = dict(instance.connection_result)

    result = manager.check_connection("fake")

    assert result["api_key_source"] == "env"
    # A copy: the provider's own result is never mutated.
    assert instance.connection_result == before
    assert "api_key_source" not in instance.connection_result
    assert "k" not in repr(result["api_key_source"])


def _keyless_manager(tmp_path, environ):
    """A registration without an env key: probes run, nothing configures it."""
    manager, store = _store_manager(tmp_path, environ)
    manager.unregister("fake")
    manager.register(_keyless_registration())
    return manager, store


def test_check_connection_stamps_the_saved_source(tmp_path):
    manager, store = _store_manager(tmp_path, {})
    store.save("fake", "sk-saved-0123456789")

    result = manager.check_connection("fake")

    assert result["api_key_source"] == "saved"
    assert "sk-saved" not in repr(result)


def test_check_connection_stamps_the_absent_source(tmp_path):
    manager, _store = _keyless_manager(tmp_path, {})

    result = manager.check_connection("fake")

    assert result["ok"] is True          # the probe itself still answers
    assert result["api_key_source"] == "none"

    manager.allow_saved_credentials = False   # the app said "no" (P1.3)
    assert manager.check_connection("fake")["api_key_source"] == "none"


def test_a_provider_with_no_key_at_all_is_not_probed(tmp_path):
    manager, _store = _store_manager(tmp_path, {})

    with pytest.raises(ProviderError):
        manager.check_connection("fake")
    assert manager.get_state("fake") == ProviderState.NOT_CONFIGURED


def test_a_saved_key_that_cannot_build_a_provider_refuses_the_check(
        tmp_path):
    """The manager refuses with its state — and never with a value."""
    store_setup = _store_manager(tmp_path, {"FAKE_API_KEY": "k"})
    manager, store = store_setup
    manager.unregister("fake")
    manager.register(ProviderRegistration(
        provider_id="fake", provider_class=FakeProvider,
        display_name="Fake", api_key_env="FAKE_API_KEY",
        base_url_setting="fake_base_url"))
    manager.settings.fake_base_url = "not-a-url"
    store.save("fake", "sk-saved-0123456789")

    with pytest.raises(ProviderError) as caught:
        manager.check_connection("fake")

    assert manager.get_state("fake") == ProviderState.CONFIGURATION_INVALID
    assert "sk-saved" not in str(caught.value)
    # Nothing was touched: the saved key is still there.
    assert store.has_key("fake") is True


def test_check_sources_follow_the_store_through_a_hot_reload(tmp_path):
    """Save, clear and the environment each change the next stamp."""
    manager, store = _store_manager(tmp_path, {})
    store.save("fake", "sk-saved-0123456789")

    assert manager.check_connection("fake")["api_key_source"] == "saved"
    assert manager.get_instance("fake").api_key == "sk-saved-0123456789"

    manager._environ["FAKE_API_KEY"] = "env-key-0123456789"
    manager.refresh("fake")
    assert manager.check_connection("fake")["api_key_source"] == "env"
    assert manager.get_instance("fake").api_key == "env-key-0123456789"

    del manager._environ["FAKE_API_KEY"]
    manager.refresh("fake")
    assert manager.check_connection("fake")["api_key_source"] == "saved"

    store.clear("fake")
    manager.refresh("fake")
    assert manager.api_key_status("fake") == "none"
    with pytest.raises(ProviderError):
        manager.check_connection("fake")


def test_a_saving_disabled_key_is_not_the_counted_source(tmp_path):
    manager, store = _keyless_manager(tmp_path, {})
    store.save("fake", "sk-saved-0123456789")
    manager.set_credentials(store, allow_saved=False)

    # The app said no; the store's key is neither used nor reported.
    assert manager.check_connection("fake")["api_key_source"] == "none"
    assert manager.api_key_status("fake") == "none"


def test_ai_service_check_provider_reports_the_source(tmp_path):
    store_setup = _store_manager(tmp_path, {"FAKE_API_KEY": "k"})
    manager, _store = store_setup
    result = AIService(manager=manager).check_provider("fake")

    assert result["api_key_source"] == "env"
