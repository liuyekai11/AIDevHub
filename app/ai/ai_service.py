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
        self._settings = settings if settings is not None else get_settings()
        self._manager = manager if manager is not None else ProviderManager(
            settings=self._settings)

    @property
    def manager(self) -> ProviderManager:
        return self._manager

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
             temperature: Optional[float] = None) -> Dict[str, Any]:
        """Send a chat request through the provider owning ``model``.

        Returns the provider's result dict unchanged (success, text,
        transport, error, ...). Raises ProviderError for unknown models or
        providers that cannot be instantiated.
        """
        model_id = model or self._settings.default_model
        provider_id, provider = self._manager.resolve(model_id)
        result = provider.chat(model=model_id, prompt=prompt,
                               max_tokens=max_tokens, temperature=temperature)
        if isinstance(result, dict):
            result.setdefault("provider", provider_id)
            result.setdefault("model", model_id)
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
