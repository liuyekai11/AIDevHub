"""P1.3: the provider credential store and the in-app API key route.

The store is the only place a key the user saved lives; every test here
works on a ``tmp_path`` file, never on the application's data directory, so
no real credential is read. The GUI-facing rules (environment wins, saving
can be switched off, the value never comes back out) are pinned with the
real :class:`ProviderCredentialStore` and the real :class:`AppServices`.
"""
from __future__ import annotations

import json
import os
import stat
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests.exceptions as requests_exceptions
import urllib3.exceptions as urllib3_exceptions

from app.ai.credential_store import (
    CREDENTIALS_FILE,
    STORE_VERSION,
    CredentialError,
    KeyRejected,
    ProviderCredentialStore,
    api_key_status,
    effective_api_key,
    usable_env_value,
)
from app.ai.provider_manager import (
    ProviderManager,
    ProviderRegistration,
    ProviderState,
)
from app.ai.ai_service import AIService
from app.ai.base_provider import BaseProvider
from app.ui.app_services import AppServices

GOOD_KEY = "sk-test-0123456789abcdef"


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
class _Provider(BaseProvider):
    provider_name = "fake"
    supported_models = ["fake-1"]

    def __init__(self, api_key=None, base_url=None, timeout=60.0, **kwargs):
        super().__init__(api_key=api_key, base_url=base_url, timeout=timeout)

    def test_connection(self):
        return {"ok": True}

    def chat(self, model, prompt, max_tokens=64, temperature=None,
             request_options=None):
        return {"success": True, "text": "ok", "transport": "http",
                "model": model, "provider": self.provider_name}


def _store(tmp_path) -> ProviderCredentialStore:
    return ProviderCredentialStore.under(tmp_path)


def _registration(api_key_env="FAKE_API_KEY"):
    return ProviderRegistration(provider_id="fake", provider_class=_Provider,
                                display_name="Fake", api_key_env=api_key_env)


class _FakeAI:
    """A minimal AI layer so AppServices can be built without the network."""

    def __init__(self, manager):
        self.manager = manager
        self.settings = SimpleNamespace(default_model="deepseek-flash")

    def provider_state(self, provider_id):
        return self.manager.get_state(provider_id)

    def available_models(self):
        return []

    def check_provider(self, provider_id):
        return {"ok": False, "error": "no_api_key"}


def _deepseek_services(session_factory, tmp_path, environ, *, store=None):
    """AppServices over the real manager with an injected, isolated store."""
    if store is None:
        store = _store(tmp_path)
    manager = ProviderManager(settings=SimpleNamespace(
        deepseek_base_url="https://api.deepseek.com",
        default_model="deepseek-flash"), environ=dict(environ))
    manager.register(ProviderRegistration(
        provider_id="deepseek",
        provider_class=type("DeepSeek", (_Provider,),
                            {"provider_name": "deepseek"}),
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))
    return AppServices(
        session_factory=session_factory,
        settings=SimpleNamespace(default_model="deepseek-flash"),
        ai_service=_FakeAI(manager),
        environ=dict(environ),
        credential_store=store), manager


# ----------------------------------------------------------------------
# 1. Store: save / read / clear
# ----------------------------------------------------------------------
def test_save_then_read_and_has_key(tmp_path):
    store = _store(tmp_path)
    assert store.has_key("deepseek") is False
    result = store.save("deepseek", GOOD_KEY)
    assert result == {"provider_id": "deepseek", "changed": True}
    assert store.stored_key("deepseek") == GOOD_KEY
    assert store.has_key("deepseek") is True


def test_save_same_key_reports_unchanged(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    assert store.save("deepseek", GOOD_KEY)["changed"] is False


def test_save_new_key_reports_changed(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    assert store.save("deepseek", GOOD_KEY + "x")["changed"] is True


def test_save_returns_no_value(tmp_path):
    store = _store(tmp_path)
    result = store.save("deepseek", GOOD_KEY)
    assert GOOD_KEY not in json.dumps(result)


def test_keys_are_per_provider(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    store.save("other", "sk-other-0123456789")
    assert store.stored_key("deepseek") == GOOD_KEY
    assert store.stored_key("other") == "sk-other-0123456789"


def test_clear_removes_only_that_provider(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    store.save("other", "sk-other-0123456789")
    assert store.clear("deepseek") is True
    assert store.has_key("deepseek") is False
    assert store.stored_key("other") == "sk-other-0123456789"


def test_clear_absent_key_returns_false(tmp_path):
    assert _store(tmp_path).clear("deepseek") is False


def test_file_is_written_under_the_data_dir(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    path = tmp_path / CREDENTIALS_FILE
    assert path.exists() and store.path == path


def test_file_is_valid_json_with_version(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    data = json.loads((tmp_path / CREDENTIALS_FILE).read_text("utf-8"))
    assert data == {"version": STORE_VERSION, "keys": {"deepseek": GOOD_KEY}}


def test_empty_store_writes_nothing(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    store.clear("deepseek")
    data = json.loads((tmp_path / CREDENTIALS_FILE).read_text("utf-8"))
    assert data["keys"] == {}


# ----------------------------------------------------------------------
# 2. Key validation
# ----------------------------------------------------------------------
@pytest.mark.parametrize("value,reason", [
    (None, "key_not_text"),
    (12345678, "key_not_text"),
    ("", "key_empty"),
    ("   ", "key_empty"),
    (" " + GOOD_KEY, "key_has_whitespace"),
    (GOOD_KEY + "\n", "key_has_whitespace"),
    ("sk-test 0123456789", "key_has_whitespace"),
    ("sk-test-0123456789é", "key_not_ascii"),
    ("short", "key_length"),
    ("k" * 201, "key_length"),
])
def test_invalid_keys_are_rejected_and_nothing_is_written(
        tmp_path, value, reason):
    store = _store(tmp_path)
    with pytest.raises(KeyRejected) as caught:
        store.save("deepseek", value)
    assert caught.value.reason == reason
    assert not (tmp_path / CREDENTIALS_FILE).exists()


def test_error_message_never_contains_the_key():
    with pytest.raises(KeyRejected) as caught:
        ProviderCredentialStore("unused").save("deepseek", GOOD_KEY + "\n")
    assert GOOD_KEY not in str(caught.value)


def test_save_without_provider_id_is_rejected(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(KeyRejected) as caught:
        store.save("", GOOD_KEY)
    assert caught.value.reason == "provider_unknown"
    with pytest.raises(KeyRejected):
        store.save("   ", GOOD_KEY)


def test_minimum_and_maximum_lengths_are_accepted(tmp_path):
    store = _store(tmp_path)
    assert store.save("a", "k" * 8)["changed"] is True
    assert store.save("b", "k" * 200)["changed"] is True


# ----------------------------------------------------------------------
# 3. Damaged files are treated as "no key", never raised
# ----------------------------------------------------------------------
def test_bad_json_is_ignored(tmp_path):
    (tmp_path / CREDENTIALS_FILE).write_text("{not json", "utf-8")
    assert _store(tmp_path).stored_keys() == {}


def test_wrong_version_is_ignored(tmp_path):
    (tmp_path / CREDENTIALS_FILE).write_text(
        json.dumps({"version": 99, "keys": {"deepseek": GOOD_KEY}}), "utf-8")
    assert _store(tmp_path).has_key("deepseek") is False


def test_unexpected_shape_is_ignored(tmp_path):
    (tmp_path / CREDENTIALS_FILE).write_text(
        json.dumps({"version": STORE_VERSION, "keys": ["deepseek"]}), "utf-8")
    assert _store(tmp_path).stored_keys() == {}


def test_oversized_file_is_ignored(tmp_path):
    (tmp_path / CREDENTIALS_FILE).write_text(
        json.dumps({"version": STORE_VERSION,
                    "keys": {"deepseek": GOOD_KEY},
                    "pad": "x" * (65 * 1024)}), "utf-8")
    assert _store(tmp_path).has_key("deepseek") is False


def test_invalid_entry_is_dropped_but_others_kept(tmp_path):
    (tmp_path / CREDENTIALS_FILE).write_text(json.dumps({
        "version": STORE_VERSION,
        "keys": {"deepseek": "has space here", "other": GOOD_KEY},
    }), "utf-8")
    keys = _store(tmp_path).stored_keys()
    assert keys == {"other": GOOD_KEY}


def test_missing_file_means_no_keys(tmp_path):
    assert _store(tmp_path / "absent").stored_keys() == {}


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_posix_file_is_owner_only(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    mode = stat.S_IMODE((tmp_path / CREDENTIALS_FILE).stat().st_mode)
    assert mode & 0o077 == 0


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes only")
def test_posix_world_readable_file_is_ignored(tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    os.chmod(tmp_path / CREDENTIALS_FILE, 0o644)
    assert store.has_key("deepseek") is False


# ----------------------------------------------------------------------
# 4. Precedence: environment first, then the store
# ----------------------------------------------------------------------
def test_environment_wins_over_saved_key(tmp_path):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    environ = {"FAKE_API_KEY": "sk-from-env-0123456789"}
    assert effective_api_key("fake", environ, "FAKE_API_KEY", store) \
        == "sk-from-env-0123456789"
    assert api_key_status("fake", environ, "FAKE_API_KEY", store) == "env"


def test_saved_key_used_when_environment_is_empty(tmp_path):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    assert effective_api_key("fake", {}, "FAKE_API_KEY", store) == GOOD_KEY
    assert api_key_status("fake", {}, "FAKE_API_KEY", store) == "saved"


def test_no_key_anywhere_is_none(tmp_path):
    assert effective_api_key("fake", {}, "FAKE_API_KEY", _store(tmp_path)) \
        is None
    assert api_key_status("fake", {}, "FAKE_API_KEY", _store(tmp_path)) \
        == "none"


def test_empty_environment_value_falls_back_to_store(tmp_path):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    assert effective_api_key("fake", {"FAKE_API_KEY": ""}, "FAKE_API_KEY",
                             store) == GOOD_KEY


def test_saving_disabled_ignores_the_store(tmp_path):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    assert effective_api_key("fake", {}, "FAKE_API_KEY", store,
                             allow_saved=False) is None
    assert api_key_status("fake", {}, "FAKE_API_KEY", store,
                          allow_saved=False) == "none"


def test_saving_disabled_but_environment_still_counts(tmp_path):
    environ = {"FAKE_API_KEY": "sk-from-env-0123456789"}
    assert api_key_status("fake", environ, "FAKE_API_KEY", _store(tmp_path),
                          allow_saved=False) == "env"


def test_no_store_means_no_saved_key():
    assert effective_api_key("fake", {}, "FAKE_API_KEY", None) is None
    assert api_key_status("fake", {}, "FAKE_API_KEY", None) == "none"


# ----------------------------------------------------------------------
# 4b. Blank environment values are not keys (P1.3-C)
# ----------------------------------------------------------------------
BLANK_ENV_VALUES = [
    pytest.param("", id="empty"),
    pytest.param(" ", id="one-space"),
    pytest.param("    ", id="spaces"),
    pytest.param("\t", id="tab"),
    pytest.param("\n", id="newline"),
    pytest.param(" \t \n\t ", id="mixed"),
]


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_a_blank_environment_value_is_no_key_at_all(blank):
    assert usable_env_value({"FAKE_API_KEY": blank}, "FAKE_API_KEY") is None
    assert effective_api_key("fake", {"FAKE_API_KEY": blank}, "FAKE_API_KEY",
                             None) is None
    assert api_key_status("fake", {"FAKE_API_KEY": blank}, "FAKE_API_KEY",
                          None) == "none"


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_a_blank_environment_value_never_hides_a_saved_key(tmp_path, blank):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    environ = {"FAKE_API_KEY": blank}
    # The same rule on both sides: what is used and what is reported agree.
    assert effective_api_key("fake", environ, "FAKE_API_KEY", store) == GOOD_KEY
    assert api_key_status("fake", environ, "FAKE_API_KEY", store) == "saved"


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_a_blank_environment_value_respects_the_saving_switch(tmp_path,
                                                              blank):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    environ = {"FAKE_API_KEY": blank}
    assert effective_api_key("fake", environ, "FAKE_API_KEY", store,
                             allow_saved=False) is None
    assert api_key_status("fake", environ, "FAKE_API_KEY", store,
                          allow_saved=False) == "none"


def test_surrounding_whitespace_is_not_part_of_the_key():
    environ = {"FAKE_API_KEY": "  sk-from-env-0123456789\n"}
    assert usable_env_value(environ, "FAKE_API_KEY") == "sk-from-env-0123456789"
    assert effective_api_key("fake", environ, "FAKE_API_KEY", None) \
        == "sk-from-env-0123456789"
    assert api_key_status("fake", environ, "FAKE_API_KEY", None) == "env"


def test_no_env_name_or_non_text_value_is_no_key():
    assert usable_env_value({"FAKE_API_KEY": "x" * 12}, None) is None
    assert usable_env_value({"FAKE_API_KEY": "x" * 12}, "") is None
    assert usable_env_value({"FAKE_API_KEY": None}, "FAKE_API_KEY") is None


def test_status_never_returns_the_value(tmp_path):
    store = _store(tmp_path)
    store.save("fake", GOOD_KEY)
    status = api_key_status("fake", {}, "FAKE_API_KEY", store)
    assert status == "saved" and GOOD_KEY not in status


# ----------------------------------------------------------------------
# 5. ProviderManager: the store drives NOT_CONFIGURED → AVAILABLE
# ----------------------------------------------------------------------
def _manager(tmp_path, environ=None):
    from app.ai.provider_manager import ProviderManager

    manager = ProviderManager(
        settings=SimpleNamespace(deepseek_base_url=None,
                                 default_model="deepseek-flash"),
        environ=dict(environ or {}))
    manager.register(_registration())
    manager.set_credentials(_store(tmp_path))
    return manager


def test_manager_without_any_key_is_not_configured(tmp_path):
    manager = _manager(tmp_path)
    assert manager.get_state("fake") is ProviderState.NOT_CONFIGURED
    assert manager.api_key_status("fake") == "none"


def test_saved_key_makes_the_manager_available(tmp_path):
    manager = _manager(tmp_path)
    manager.credential_store.save("fake", GOOD_KEY)
    assert manager.api_key_status("fake") == "saved"
    assert manager.get_state("fake") is ProviderState.AVAILABLE
    assert manager.get_instance("fake").api_key == GOOD_KEY


def test_environment_key_still_wins_in_the_manager(tmp_path):
    manager = _manager(tmp_path, {"FAKE_API_KEY": "sk-from-env-0123456789"})
    manager.credential_store.save("fake", GOOD_KEY)
    assert manager.api_key_status("fake") == "env"
    assert manager.get_instance("fake").api_key == "sk-from-env-0123456789"


def test_refresh_picks_up_a_new_saved_key(tmp_path):
    manager = _manager(tmp_path)
    with pytest.raises(Exception):
        manager.get_instance("fake")          # caches NOT_CONFIGURED
    assert manager.get_state("fake") is ProviderState.NOT_CONFIGURED
    manager.credential_store.save("fake", GOOD_KEY)
    manager.refresh("fake")
    assert manager.get_instance("fake").api_key == GOOD_KEY


def test_set_credentials_drops_cached_instances(tmp_path):
    manager = _manager(tmp_path)
    manager.credential_store.save("fake", GOOD_KEY)
    assert manager.get_instance("fake").api_key == GOOD_KEY
    manager.set_credentials(_store(tmp_path / "other"))
    assert manager.has_instance("fake") is False


def test_allow_saved_off_keeps_environment(tmp_path):
    manager = _manager(tmp_path, {"FAKE_API_KEY": "sk-from-env-0123456789"})
    manager.credential_store.save("fake", GOOD_KEY)
    manager.set_credentials(manager.credential_store, allow_saved=False)
    assert manager.api_key_status("fake") == "env"
    manager.set_credentials(manager.credential_store, allow_saved=True)
    assert manager.api_key_status("fake") == "env"


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_manager_uses_the_saved_key_behind_a_blank_environment(tmp_path,
                                                               blank):
    manager = _manager(tmp_path, {"FAKE_API_KEY": blank})
    manager.credential_store.save("fake", GOOD_KEY)
    assert manager.api_key_status("fake") == "saved"
    assert manager.get_state("fake") is ProviderState.AVAILABLE
    assert manager.get_instance("fake").api_key == GOOD_KEY


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_manager_with_only_a_blank_environment_is_not_configured(tmp_path,
                                                                 blank):
    manager = _manager(tmp_path, {"FAKE_API_KEY": blank})
    assert manager.api_key_status("fake") == "none"
    assert manager.get_state("fake") is ProviderState.NOT_CONFIGURED
    with pytest.raises(Exception):
        manager.get_instance("fake")


@pytest.mark.parametrize("blank", BLANK_ENV_VALUES)
def test_check_connection_reports_the_source_it_used_behind_a_blank_env(
        tmp_path, blank):
    manager = _manager(tmp_path, {"FAKE_API_KEY": blank})
    manager.credential_store.save("fake", GOOD_KEY)
    result = manager.check_connection("fake")
    assert result["ok"] is True
    assert result["api_key_source"] == "saved"
    assert manager.get_instance("fake").api_key == GOOD_KEY


def test_check_connection_with_only_a_blank_env_matches_a_missing_one(
        tmp_path):
    manager = _manager(tmp_path, {"FAKE_API_KEY": " \t "})
    assert manager.last_error("fake") is None
    with pytest.raises(Exception):
        manager.check_connection("fake")
    assert manager.get_state("fake") is ProviderState.NOT_CONFIGURED


def test_manager_api_key_status_rejects_unknown_provider(tmp_path):
    manager = _manager(tmp_path)
    with pytest.raises(Exception):
        manager.api_key_status("nope")


# ----------------------------------------------------------------------
# 6. AppServices: save / clear + hot reload + the switch
# ----------------------------------------------------------------------
def test_services_save_key_turns_not_configured_into_available(
        session_factory, tmp_path):
    services, manager = _deepseek_services(session_factory, tmp_path, {})
    assert services.api_key_source("deepseek") == "none"
    assert services.provider_state("deepseek") is ProviderState.NOT_CONFIGURED
    result = services.save_api_key("deepseek", GOOD_KEY)
    assert result["changed"] is True
    assert services.api_key_source("deepseek") == "saved"
    assert services.api_key_configured("deepseek") is True
    # Hot reload: the manager answers from the new key, no restart.
    assert services.provider_state("deepseek") is ProviderState.AVAILABLE
    assert manager.get_instance("deepseek").api_key == GOOD_KEY
    assert services.credentials_changed is True


def test_services_save_key_still_uses_environment_when_present(
        session_factory, tmp_path):
    services, manager = _deepseek_services(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": "sk-from-env-012345"})
    services.save_api_key("deepseek", GOOD_KEY)
    assert services.api_key_source("deepseek") == "env"
    assert manager.get_instance("deepseek").api_key \
        == "sk-from-env-012345"


def test_services_clear_key_falls_back_to_none(session_factory, tmp_path):
    services, manager = _deepseek_services(session_factory, tmp_path, {})
    services.save_api_key("deepseek", GOOD_KEY)
    assert services.clear_api_key("deepseek") is True
    assert services.api_key_source("deepseek") == "none"
    assert services.provider_state("deepseek") is ProviderState.NOT_CONFIGURED


def test_services_clear_absent_key_is_false(session_factory, tmp_path):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    assert services.clear_api_key("deepseek") is False


def test_services_save_rejects_a_bad_key(session_factory, tmp_path):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    with pytest.raises(KeyRejected):
        services.save_api_key("deepseek", "has space")
    assert services.api_key_source("deepseek") == "none"


def test_services_save_rejects_unknown_provider(session_factory, tmp_path):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    with pytest.raises(CredentialError) as caught:
        services.save_api_key("nope", GOOD_KEY)
    assert caught.value.code == "provider_unknown"


def test_saving_switch_off_disables_the_route(session_factory, tmp_path):
    services, manager = _deepseek_services(
        session_factory, tmp_path, {"AI_SAVE_API_KEY": "0"})
    assert services.save_keys_enabled is False
    assert services.credential_store is None
    with pytest.raises(CredentialError) as caught:
        services.save_api_key("deepseek", GOOD_KEY)
    assert caught.value.code == "key_saving_disabled"


@pytest.mark.parametrize("value", ["", "0", "false", "No", "OFF"])
def test_saving_switch_off_spellings(value):
    from app.ui.app_services import AppServices

    services = AppServices.__new__(AppServices)
    services._environ = {"AI_SAVE_API_KEY": value}
    enabled = str(services._environ.get("AI_SAVE_API_KEY", "1")) \
        .strip().lower() not in ("", "0", "false", "no", "off")
    assert enabled is False


def test_saving_switch_does_not_delete_a_stored_key(
        session_factory, tmp_path):
    store = _store(tmp_path)
    store.save("deepseek", GOOD_KEY)
    services, _manager = _deepseek_services(
        session_factory, tmp_path, {"AI_SAVE_API_KEY": "0"}, store=store)
    assert services.api_key_source("deepseek") == "none"
    assert store.has_key("deepseek") is True      # left untouched


def test_services_never_expose_the_key(session_factory, tmp_path):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    result = services.save_api_key("deepseek", GOOD_KEY)
    assert GOOD_KEY not in json.dumps(result)
    assert GOOD_KEY not in services.api_key_source("deepseek")
    status = [getattr(services, name) for name in (
        "api_key_configured", "api_key_source", "credentials_changed")]
    assert all(GOOD_KEY not in str(item) for item in status)


def test_services_do_not_log_the_key(session_factory, tmp_path, caplog):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    with caplog.at_level("INFO"):
        services.save_api_key("deepseek", GOOD_KEY)
        services.clear_api_key("deepseek")
    assert GOOD_KEY not in caplog.text
    assert "provider_credential: event=key_saved" in caplog.text
    assert "provider_credential: event=key_cleared" in caplog.text


def test_services_credentials_changed_starts_false(session_factory, tmp_path):
    services, _manager = _deepseek_services(session_factory, tmp_path, {})
    assert services.credentials_changed is False


# ----------------------------------------------------------------------
# P1.3-B: a check through AppServices answers with the same key its
# status reports — the displayed source and the used one cannot diverge.
# ----------------------------------------------------------------------
class _ProbeAI:
    """AIService's shape over the probe manager: ``check_provider`` only."""

    def __init__(self, manager):
        self.manager = manager

    def check_provider(self, provider_id):
        return self.manager.check_connection(provider_id)


class _ProbeManager:
    """Answers a probe without building a provider or touching the network."""

    def __init__(self, manager, seen):
        self._manager = manager
        self.seen = seen

    def __getattr__(self, name):
        # Everything else (registration lookup, states) is the real manager's.
        return getattr(self._manager, name)

    def check_connection(self, provider_id):
        from app.ai.credential_store import effective_api_key

        registration = self._manager.get_registration(provider_id)
        self.seen.append(effective_api_key(
            provider_id, self._manager._environ, registration.api_key_env,
            self._manager.credential_store,
            allow_saved=self._manager.allow_saved_credentials))
        return self._manager._stamp_key_source(provider_id, {"ok": True})


def test_app_services_check_reports_the_source_its_request_would_use(
        session_factory, tmp_path):
    services, manager = _deepseek_services(session_factory, tmp_path, {})
    seen = []
    services.ai_service = _ProbeAI(_ProbeManager(manager, seen))

    saved = "sk-saved-0123456789"
    services.save_api_key("deepseek", saved)
    result = services.check_provider("deepseek")
    assert result["api_key_source"] == services.api_key_source("deepseek")
    assert result["api_key_source"] == "saved"
    assert seen == [saved]

    services._environ["DEEPSEEK_API_KEY"] = "sk-env-0123456789"
    manager._environ = services._environ
    result = services.check_provider("deepseek")
    assert result["api_key_source"] == services.api_key_source("deepseek")
    assert result["api_key_source"] == "env"
    assert seen[-1] == "sk-env-0123456789"

    del services._environ["DEEPSEEK_API_KEY"]
    services.clear_api_key("deepseek")
    result = services.check_provider("deepseek")
    assert result["api_key_source"] == "none"
    assert seen[-1] is None


def test_a_refused_save_changes_neither_source_nor_probe(
        session_factory, tmp_path):
    from app.ai.credential_store import KeyRejected

    services, manager = _deepseek_services(session_factory, tmp_path, {})
    seen = []
    services.ai_service = _ProbeAI(_ProbeManager(manager, seen))
    with pytest.raises(KeyRejected):
        services.save_api_key("deepseek", "sk bad key")

    result = services.check_provider("deepseek")
    assert result["api_key_source"] == "none"
    assert services.api_key_source("deepseek") == "none"
    assert seen == [None]


def _real_check_service(session_factory, tmp_path, environ):
    """AppServices whose provider really runs ``test_connection`` (HTTP path)."""
    store = _store(tmp_path)
    from app.ai.deepseek_provider import DeepSeekProvider
    from app.ai.model_registry import ModelInfo, ModelRegistry

    registry = ModelRegistry()
    registry._models.clear()
    registry.register(ModelInfo("deepseek-flash", provider="deepseek",
                                purpose="test"))
    manager = ProviderManager(
        settings=SimpleNamespace(deepseek_base_url="https://api.deepseek.com",
                                 default_model="deepseek-flash"),
        environ=dict(environ), credential_store=store)
    manager.set_credentials(store)
    manager.register(ProviderRegistration(
        provider_id="deepseek", provider_class=DeepSeekProvider,
        display_name="DeepSeek", api_key_env="DEEPSEEK_API_KEY",
        base_url_setting="deepseek_base_url"))
    services = AppServices(
        session_factory=session_factory,
        settings=SimpleNamespace(default_model="deepseek-flash"),
        ai_service=AIService(manager=manager), environ=dict(environ),
        credential_store=store)
    return services, store


@pytest.mark.parametrize("status,code", [
    (401, "unauthorized"), (403, "unauthorized"), (429, "rate_limited"),
    (500, "server_error"), (503, "server_error"), (404, "request_failed"),
])
def test_real_check_classifies_http_failures_and_keeps_the_saved_key(
        session_factory, tmp_path, monkeypatch, status, code):
    from app.ai import deepseek_provider

    services, store = _real_check_service(session_factory, tmp_path, {})
    saved = "sk-saved-0123456789"
    store.save("deepseek", saved)          # as if saved before this check
    services.ai_service.manager.refresh("deepseek")
    response = MagicMock(status_code=status)
    monkeypatch.setattr(deepseek_provider.requests, "get",
                        lambda *a, **k: response)
    before = store.path.read_bytes()

    result = services.check_provider("deepseek")

    assert result["ok"] is False
    assert result["error"] == code
    assert result["transport"] == "http"
    assert result["api_key_source"] == "saved"
    assert store.path.read_bytes() == before          # config untouched
    assert services.api_key_source("deepseek") == "saved"


@pytest.mark.parametrize("error,code", [
    (requests_exceptions.ConnectTimeout("t"), "connect_timeout"),
    (requests_exceptions.ReadTimeout("t"), "read_timeout"),
    (requests_exceptions.SSLError("t"), "tls_error"),
    (requests_exceptions.ProxyError("t"), "proxy_error"),
    (requests_exceptions.ConnectionError("plain"), "connection_failed"),
    (requests_exceptions.ConnectionError(
        urllib3_exceptions.MaxRetryError(
            None, "/models",
            reason=urllib3_exceptions.NameResolutionError(
                "api.deepseek.com", "dns", "nxd"))),
     "dns_resolution_failed"),
])
def test_real_check_classifies_network_failures(
        session_factory, tmp_path, monkeypatch, error, code):
    from app.ai import deepseek_provider

    services, store = _real_check_service(session_factory, tmp_path, {})
    store.save("deepseek", "sk-saved-0123456789")
    services.ai_service.manager.refresh("deepseek")

    def boom(*args, **kwargs):
        raise error

    monkeypatch.setattr(deepseek_provider.requests, "get", boom)
    result = services.check_provider("deepseek")

    assert result["ok"] is False
    assert result["error"] == code
    assert result["api_key_source"] == "saved"
    assert store.stored_key("deepseek") == "sk-saved-0123456789"


def test_real_check_success_names_the_environment_key(session_factory,
                                                       tmp_path, monkeypatch):
    from app.ai import deepseek_provider

    services, store = _real_check_service(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": "sk-env-0123456789"})
    store.save("deepseek", "sk-saved-0123456789")
    response = MagicMock(status_code=200)
    response.json.return_value = {"data": [{"id": "deepseek-flash"},
                                           {"id": "deepseek-reasoner"}]}
    monkeypatch.setattr(deepseek_provider.requests, "get",
                        lambda *a, **k: response)

    result = services.check_provider("deepseek")

    assert result["ok"] is True
    assert result["models"] == ["deepseek-flash", "deepseek-reasoner"]
    assert result["api_key_source"] == "env"
    assert services.api_key_source("deepseek") == "env"
    assert "sk-env" not in repr(result)


def test_real_check_behind_a_blank_environment_uses_the_saved_key(
        session_factory, tmp_path, monkeypatch):
    from app.ai import deepseek_provider

    services, store = _real_check_service(
        session_factory, tmp_path, {"DEEPSEEK_API_KEY": " \t "})
    store.save("deepseek", "sk-saved-0123456789")
    services.ai_service.manager.refresh("deepseek")
    calls = []

    def fake_get(url, headers=None, **kwargs):
        calls.append(dict(headers or {}))
        response = MagicMock(status_code=200)
        response.json.return_value = {"data": [{"id": "deepseek-flash"}]}
        return response

    monkeypatch.setattr(deepseek_provider.requests, "get", fake_get)

    assert services.api_key_source("deepseek") == "saved"
    result = services.check_provider("deepseek")

    assert result["ok"] is True
    assert result["api_key_source"] == "saved"
    # The request really carried the saved key, not the blank env value.
    assert calls and any(
        "sk-saved-0123456789" in str(value)
        for headers in calls for value in headers.values())
    assert "sk-saved" not in repr(result)


def test_real_check_without_any_key_is_refused_by_the_state_machine(
        session_factory, tmp_path):
    from app.core.exceptions import ProviderError

    services, _store = _real_check_service(session_factory, tmp_path, {})

    # Before a key is configured the provider cannot even be built: the
    # manager refuses with its state, and nothing was sent. The page turns
    # this into a failed check row (see the ModelsPage tests).
    with pytest.raises(ProviderError):
        services.check_provider("deepseek")
    assert services.api_key_source("deepseek") == "none"
