"""Unified registration, lifecycle and state management for AI providers."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Type

from ..core.config import Settings, get_settings
from ..core.exceptions import ProviderError
from .base_provider import BaseProvider
from .model_registry import ModelInfo, ModelRegistry

logger = logging.getLogger(__name__)


class ProviderState(str, Enum):
    """Lifecycle state of a registered provider.

    States describe what the application knows locally; they never imply that
    a network round trip has happened.

    - NOT_CONFIGURED: the provider is known but its required credentials are
      missing (for example no API key in the environment).
    - CONFIGURATION_INVALID: configuration is present but unusable (for
      example a malformed base URL).
    - INITIALIZATION_FAILED: building the provider instance raised.
    - AVAILABLE: the provider instance was created successfully. This says
      nothing about connectivity.
    - CONNECTION_FAILED: the last explicit connection check failed.
    """

    NOT_CONFIGURED = "not_configured"
    CONFIGURATION_INVALID = "configuration_invalid"
    INITIALIZATION_FAILED = "initialization_failed"
    AVAILABLE = "available"
    CONNECTION_FAILED = "connection_failed"


@dataclass(frozen=True)
class ProviderRegistration:
    """Static description of a provider type.

    Model identifiers are intentionally absent: model metadata lives in
    ModelRegistry and is queried from there.
    """

    provider_id: str
    provider_class: Type[BaseProvider]
    display_name: str
    description: str = ""
    api_key_env: str | None = None
    base_url_setting: str | None = None
    timeout_setting: str | None = None
    extra_settings: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.provider_id or not self.provider_id.strip():
            raise ProviderError("provider_id must be a non-empty string")
        if not isinstance(self.provider_class, type) or not issubclass(
            self.provider_class, BaseProvider
        ):
            raise ProviderError(
                f"provider_class for {self.provider_id!r} must subclass BaseProvider"
            )


class ProviderManager:
    """Registers providers, creates their instances lazily and tracks state.

    Each manager owns its registry and cached instances; there is no global
    singleton. Instances are built on first use, so registering a provider
    never initialises an SDK or touches the network.
    """

    def __init__(self, settings: Settings | None = None,
                 model_registry: ModelRegistry | None = None,
                 environ: Dict[str, str] | None = None,
                 credential_store: Any = None):
        self._settings = settings if settings is not None else get_settings()
        self._model_registry = model_registry if model_registry is not None else ModelRegistry()
        self._environ = environ
        # P1.3: keys the user saved in the app. The environment always wins;
        # see :mod:`app.ai.credential_store` for the precedence rules. A
        # stored key counts only once ``allow_saved_credentials`` is set
        # (the application's saving-keys decision).
        self._credentials = credential_store
        self.allow_saved_credentials = True
        self._registrations: Dict[str, ProviderRegistration] = {}
        self._instances: Dict[str, BaseProvider] = {}
        self._states: Dict[str, ProviderState] = {}
        self._last_errors: Dict[str, str] = {}

    @property
    def settings(self) -> Settings:
        """The settings object this manager resolves provider config from.

        Read-only. To pick up configuration changes:

        - Change values on the current object, then call the affected
          provider's :meth:`refresh`.
        - Replacing the whole Settings object is not supported by the public
          API: build a new ProviderManager instead.
        """
        return self._settings

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def register(self, registration: ProviderRegistration,
                 overwrite: bool = False) -> None:
        if not isinstance(registration, ProviderRegistration):
            raise ProviderError("registration must be a ProviderRegistration")
        provider_id = registration.provider_id
        if provider_id in self._registrations and not overwrite:
            raise ProviderError(f"provider {provider_id!r} is already registered")
        self._registrations[provider_id] = registration
        # Re-registration invalidates any cached instance and state.
        self._forget(provider_id)

    def unregister(self, provider_id: str) -> None:
        if provider_id not in self._registrations:
            raise ProviderError(f"provider {provider_id!r} is not registered")
        self._registrations.pop(provider_id, None)
        self._forget(provider_id)

    def is_registered(self, provider_id: str) -> bool:
        return provider_id in self._registrations

    def get_registration(self, provider_id: str) -> ProviderRegistration | None:
        return self._registrations.get(provider_id)

    def list_registrations(self) -> List[ProviderRegistration]:
        return list(self._registrations.values())

    @property
    def credential_store(self) -> Any:
        """Where user-saved keys live (``None`` when only the env is used)."""
        return self._credentials

    def set_credentials(self, store: Any, *,
                        allow_saved: bool = True) -> None:
        """Hand the manager the app's credential store (P1.3).

        Only a reference and a flag change: no provider is instantiated and
        nothing is read from disk. Cached instances and states are dropped
        only when the store changes, so the next use resolves the new key.
        """
        if store is not self._credentials:
            self._forget_all()
        self._credentials = store
        self.allow_saved_credentials = bool(allow_saved)

    def _forget_all(self) -> None:
        for provider_id in list(self._registrations):
            self._forget(provider_id)

    def api_key_status(self, provider_id: str) -> str:
        """``env`` / ``saved`` / ``none`` for this provider — never a value.

        ``saved`` means a key was stored in the app and no environment
        variable is set, so this key is the one the provider would use.
        """
        registration = self._require_registration(provider_id)
        from .credential_store import api_key_status

        return api_key_status(provider_id, self._env_source(),
                              registration.api_key_env, self._credentials,
                              allow_saved=self.allow_saved_credentials)

    # ------------------------------------------------------------------
    # Instances and state
    # ------------------------------------------------------------------
    def get_instance(self, provider_id: str) -> BaseProvider:
        instance = self._instances.get(provider_id)
        if instance is not None:
            return instance
        registration = self._require_registration(provider_id)
        config = self._resolve_config(registration)
        state = config["state"]
        if state is not ProviderState.AVAILABLE:
            self._states[provider_id] = state
            raise ProviderError(
                f"provider {provider_id!r} is not usable: {state.value}"
            )
        try:
            instance = registration.provider_class(**config["kwargs"])
        except Exception:
            # Third-party errors can carry request details; keep them out of
            # the message and logs.
            logger.warning("Provider %s initialization failed", provider_id)
            self._states[provider_id] = ProviderState.INITIALIZATION_FAILED
            self._last_errors[provider_id] = "initialization_failed"
            raise ProviderError(
                f"provider {provider_id!r} failed to initialize"
            ) from None
        self._instances[provider_id] = instance
        self._states[provider_id] = ProviderState.AVAILABLE
        self._last_errors.pop(provider_id, None)
        return instance

    def get_state(self, provider_id: str) -> ProviderState:
        """Return the current state without creating an instance or networking."""
        return self._derive_state(provider_id)

    def has_instance(self, provider_id: str) -> bool:
        """Whether an instance for ``provider_id`` is already cached.

        Reads the cache only: never constructs a provider and never touches
        the network.
        """
        self._require_registration(provider_id)
        return provider_id in self._instances

    def refresh(self, provider_id: str) -> None:
        """Drop the cached instance, state and last error for one provider.

        Call this after the provider's configuration changed (an API key in
        the environment, a value on ``settings``) to make the next use resolve
        the new configuration. Affects only ``provider_id``. Performs no
        instantiation and no network activity; the state falls back to what
        the current configuration implies until the provider is used again.
        """
        self._require_registration(provider_id)
        self._forget(provider_id)

    def reset_instance(self, provider_id: str) -> None:
        """Alias of :meth:`refresh`, kept for the P1.3-B public API."""
        self.refresh(provider_id)

    def check_connection(self, provider_id: str) -> Dict[str, Any]:
        """Explicitly probe the provider. The only method that uses the network."""
        instance = self.get_instance(provider_id)
        try:
            result = instance.test_connection()
        except Exception:
            # A provider is expected to return a result dict, but one that
            # raises must not break the state machine or leak exception text.
            logger.warning("Provider %s connection check failed", provider_id)
            self._states[provider_id] = ProviderState.CONNECTION_FAILED
            self._last_errors[provider_id] = "connection_check_failed"
            return {"ok": False, "error": "connection_check_failed"}
        ok = bool(result.get("ok")) if isinstance(result, dict) else False
        self._states[provider_id] = (
            ProviderState.AVAILABLE if ok else ProviderState.CONNECTION_FAILED
        )
        if not ok:
            error = result.get("error") if isinstance(result, dict) else None
            self._last_errors[provider_id] = str(error or "connection_failed")
        else:
            self._last_errors.pop(provider_id, None)
        if isinstance(result, dict):
            # P1.3-B: the source of the key this probe actually used, so the
            # page cannot show one source while the request used another.
            # A new dict: the provider's own result is never mutated.
            return self._stamp_key_source(provider_id, result)
        return result

    def _stamp_key_source(self, provider_id: str,
                          result: Dict[str, Any]) -> Dict[str, Any]:
        """Copy ``result`` and add ``api_key_source``.

        Asked *after* the probe, but the answer is re-read, not remembered:
        it is what an identical request would use now. ``_resolve_config``
        and ``api_key_status`` run the same resolution, so a key saved or
        cleared since the instance was built cannot make them disagree.
        """
        stamped = dict(result)
        try:
            source: Any = self.api_key_status(provider_id)
        except ProviderError:
            source = None
        if source is not None:
            stamped["api_key_source"] = source
        return stamped

    def last_error(self, provider_id: str) -> str | None:
        self._require_registration(provider_id)
        return self._last_errors.get(provider_id)

    # ------------------------------------------------------------------
    # Models
    # ------------------------------------------------------------------
    def list_models(self, provider_id: str) -> List[ModelInfo]:
        """Delegate to ModelRegistry; this class stores no model data."""
        self._require_registration(provider_id)
        return [m for m in self._model_registry.list_models()
                if m.provider == provider_id and m.enabled]

    def resolve(self, model_id: str) -> tuple[str, BaseProvider]:
        model = self._model_registry.get(model_id)
        if model is None:
            raise ProviderError(f"model {model_id!r} is not registered")
        if not model.enabled:
            raise ProviderError(f"model {model_id!r} is disabled")
        return model.provider, self.get_instance(model.provider)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _require_registration(self, provider_id: str) -> ProviderRegistration:
        registration = self._registrations.get(provider_id)
        if registration is None:
            raise ProviderError(f"provider {provider_id!r} is not registered")
        return registration

    def _forget(self, provider_id: str) -> None:
        """Drop every cached instance, state and error for one provider."""
        self._instances.pop(provider_id, None)
        self._states.pop(provider_id, None)
        self._last_errors.pop(provider_id, None)

    def _derive_state(self, provider_id: str) -> ProviderState:
        """Return the cached state, or derive the initial state from config.

        Deriving performs no instantiation and no network activity.
        """
        registration = self._require_registration(provider_id)
        cached = self._states.get(provider_id)
        if cached is not None:
            return cached
        return self._resolve_config(registration)["state"]

    def _env(self, name: str) -> str | None:
        return self._env_source().get(name)

    def _env_source(self) -> Any:
        return self._environ if self._environ is not None else os.environ

    def _resolve_config(self, registration: ProviderRegistration) -> Dict[str, Any]:
        """Build constructor kwargs without ever exposing secret values."""
        kwargs: Dict[str, Any] = {}

        if registration.api_key_env:
            from .credential_store import effective_api_key

            api_key = effective_api_key(
                registration.provider_id, self._env_source(),
                registration.api_key_env, self._credentials,
                allow_saved=self.allow_saved_credentials)
            if not api_key:
                return {"state": ProviderState.NOT_CONFIGURED, "kwargs": {}}
            kwargs["api_key"] = api_key
        else:
            kwargs["api_key"] = None

        if registration.base_url_setting:
            base_url = getattr(self._settings, registration.base_url_setting, None)
            if base_url is not None:
                if not isinstance(base_url, str) or not self._valid_url(base_url):
                    return {"state": ProviderState.CONFIGURATION_INVALID,
                            "kwargs": {}}
                kwargs["base_url"] = base_url

        if registration.timeout_setting:
            timeout = getattr(self._settings, registration.timeout_setting, None)
            if timeout is not None:
                try:
                    kwargs["timeout"] = float(timeout)
                except (TypeError, ValueError):
                    return {"state": ProviderState.CONFIGURATION_INVALID,
                            "kwargs": {}}

        for name, env_name in registration.extra_settings.items():
            value = getattr(self._settings, name, self._env(env_name))
            if value is not None:
                kwargs[name] = value

        return {"state": ProviderState.AVAILABLE, "kwargs": kwargs}

    @staticmethod
    def _valid_url(value: str) -> bool:
        return value.startswith(("http://", "https://")) and len(value) > len("https://")
