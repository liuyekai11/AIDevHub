"""Exceptions raised while producing an AI project understanding (P1.5-A).

All of them subclass :class:`~app.core.exceptions.AIHubError` so callers can
catch the whole family with one clause. Messages never contain provider
error details, raw HTTP bodies or credentials — the provider layer already
reduced those to stable codes.
"""
from __future__ import annotations

from ...core.exceptions import AIHubError


class UnderstandingError(AIHubError):
    """Base class for project-understanding failures."""


class UnderstandingProviderError(UnderstandingError):
    """The AI call itself failed (network, auth, rate limit, timeout...).

    The provider result's stable ``error`` code is carried in
    :attr:`code` (``timeout``, ``unauthorized``, ``no_api_key``, ...) —
    never the exception text, which may embed request details.
    """

    def __init__(self, message: str, *, code: str = "provider_failed",
                 model: str | None = None):
        super().__init__(message)
        self.code = code
        self.model = model


class UnderstandingFormatError(UnderstandingError):
    """The model answered, but the answer is not usable structured JSON.

    Covers empty text, unparsable JSON, a JSON value that is not an object,
    and an object that fails the required-field validation. The model's raw
    text is *not* embedded in the message; a short, bounded excerpt is
    attached on :attr:`excerpt` for diagnostics.
    """

    def __init__(self, message: str, *, excerpt: str = ""):
        super().__init__(message)
        self.excerpt = excerpt[:200]


__all__ = [
    "UnderstandingError",
    "UnderstandingFormatError",
    "UnderstandingProviderError",
]
