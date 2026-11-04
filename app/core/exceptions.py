"""Custom exceptions for AI Dev Hub."""


class AIHubError(Exception):
    """Base exception for the application."""


class ProviderError(AIHubError):
    """Errors raised by AI providers."""
