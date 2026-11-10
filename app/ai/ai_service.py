"""Thin application-level entry point for AI calls.

The service keeps the provider layer at arm's length: business code asks for a
chat completion by model id and never imports a concrete provider class. It
adds no business logic of its own and performs no network activity on its own
behalf - every request goes through the provider instance.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..core.config import Settings, get_settings
from .model_registry import ModelInfo
from .provider_manager import ProviderManager, ProviderState


class AIService:
    """Unified AI entry point backed by a ProviderManager."""

    def __init__(self, manager: ProviderManager | None = None,
                 settings: Settings | None = None):
        if manager is not None:
            if settings is not None and settings is not manager.settings:
                # A service and its manager must agree on settings, otherwise
                # the default model can point at a provider the manager never
                # resolves its config from.
                raise ValueError(
                    "settings must match manager.settings; construct the "
                    "manager with this settings object instead")
            self._manager = manager
            self._settings = manager.settings
        else:
            self._settings = settings if settings is not None else get_settings()
            self._manager = ProviderManager(settings=self._settings)

    @property
    def manager(self) -> ProviderManager:
        return self._manager

    @property
    def settings(self) -> Settings:
        """Return the settings object used by this service."""
        return self._settings

    def register_default_providers(self) -> None:
        """Register the providers shipped with the application.

        Kept explicit (and out of __init__) so constructing the service never
        imports provider implementations implicitly.
        """
        from .deepseek_provider import DeepSeekProvider
        from .provider_manager import ProviderRegistration

        self._manager.register(ProviderRegistration(
            provider_id="deepseek",
            provider_class=DeepSeekProvider,
            display_name="DeepSeek",
            description="DeepSeek chat models via SDK or HTTP fallback",
            api_key_env="DEEPSEEK_API_KEY",
            base_url_setting="deepseek_base_url",
        ))

    def chat(self, prompt: str, *, model: Optional[str] = None,
             max_tokens: int = 64,
             temperature: Optional[float] = None,
             request_options: Optional[Dict[str, Any]] = None
             ) -> Dict[str, Any]:
        """Send a chat request through the provider owning ``model``.

        ``request_options`` are provider-specific request parameters passed
        straight to :meth:`BaseProvider.chat` (for DeepSeek: ``thinking`` /
        ``reasoning_effort``). They are forwarded only when given, so a
        caller that omits them gets exactly the previous request shape.

        Returns the provider's result dict unchanged (success, text,
        transport, error, ...). Raises ProviderError for unknown models or
        providers that cannot be instantiated.
        """
        model_id = model or self._settings.default_model
        provider_id, provider = self._manager.resolve(model_id)
        extras: Dict[str, Any] = {}
        if request_options:
            extras["request_options"] = dict(request_options)
        result = provider.chat(model=model_id, prompt=prompt,
                               max_tokens=max_tokens, temperature=temperature,
                               **extras)
        if isinstance(result, dict):
            # Merge into a new dict: never mutate the provider's object. A
            # value the provider set wins, as setdefault would have done.
            merged = {**result}
            merged.setdefault("provider", provider_id)
            merged.setdefault("model", model_id)
            return merged
        return result

    def check_provider(self, provider_id: str) -> Dict[str, Any]:
        """Explicitly probe connectivity for one provider."""
        return self._manager.check_connection(provider_id)

    def provider_state(self, provider_id: str) -> ProviderState:
        return self._manager.get_state(provider_id)

    def available_models(self) -> List[ModelInfo]:
        """List enabled models from every registered provider."""
        models: List[ModelInfo] = []
        for registration in self._manager.list_registrations():
            models.extend(self._manager.list_models(registration.provider_id))
        return models
