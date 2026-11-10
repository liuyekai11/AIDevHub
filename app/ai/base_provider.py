"""Base class for AI providers."""
from __future__ import annotations

from typing import List, Dict, Any, Optional
from abc import ABC, abstractmethod


class BaseProvider(ABC):
    provider_name: str = "base"
    supported_models: List[str] = []

    def __init__(self, api_key: str | None = None, base_url: str | None = None, timeout: float = 60.0):
        self.api_key = api_key
        self.base_url = base_url
        self.timeout = timeout

    @abstractmethod
    def test_connection(self) -> Dict[str, Any]:
        """Test provider connectivity and return diagnostic info."""

    @abstractmethod
    def chat(self, model: str, prompt: str, max_tokens: int = 64,
             temperature: float | None = None,
             request_options: Optional[Dict[str, Any]] = None
             ) -> Dict[str, Any]:
        """Send a chat request to the model and return response data.

        ``request_options`` carries optional provider-specific request
        parameters as one dict (for DeepSeek: ``thinking`` /
        ``reasoning_effort``). A provider that does not know an option
        ignores it; providers without such parameters accept the argument
        and drop it, so any caller can pass the same options to every
        provider. It arrives as a single keyword argument — the same
        envelope :meth:`AIService.chat` forwards — never spread into
        separate keywords.
        """
