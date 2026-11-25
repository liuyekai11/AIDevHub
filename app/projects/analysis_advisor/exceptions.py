"""Exceptions raised while producing AI modification advice (Task F3-C).

Every one subclasses :class:`~app.core.exceptions.AIHubError`, so a caller
can catch the whole family with one clause. Messages never contain provider
error details, raw HTTP bodies, credentials or the model's answer text —
the provider layer already reduced failures to stable codes, and the
answer's raw text only ever leaves the parser as a bounded ``excerpt`` on
the format error (see :class:`.prompt.AdviceFormatError`).
"""
from __future__ import annotations

from ...core.exceptions import AIHubError


class AdvisorError(AIHubError):
    """Base class for advisor failures."""


class AdvisorProviderError(AdvisorError):
    """The AI call itself failed (network, auth, rate limit, timeout...).

    ``code`` is the provider result's stable ``error`` code (``timeout``,
    ``unauthorized``, ``no_api_key``, ...) — the same vocabulary the
    understanding page already maps to Chinese text, which is why the
    code, never the exception text, is what crosses this boundary.
    """

    def __init__(self, message: str, *, code: str = "provider_failed",
                 model: str | None = None):
        super().__init__(message)
        self.code = code
        self.model = model


class AdvisorInputError(AdvisorError):
    """The caller's request is not usable (e.g. an empty question).

    ``code`` is a stable string the GUI maps to Chinese text, mirroring
    the assistant's ``empty_question``.
    """

    def __init__(self, message: str, *, code: str = "invalid_request"):
        super().__init__(message)
        self.code = code


__all__ = [
    "AdvisorError",
    "AdvisorInputError",
    "AdvisorProviderError",
]
