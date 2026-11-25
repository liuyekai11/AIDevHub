"""Exceptions raised by the command-run planning layer (Task F4-B1).

Every one subclasses :class:`~app.core.exceptions.AIHubError`, so a caller
can catch the whole family with one clause. Each carries a stable ``code``
— the same string the GUI will map to Chinese text — so the message text is
diagnostics for the log only and never needs to cross a boundary.
"""
from __future__ import annotations

from ...core.exceptions import AIHubError
from .models import (
    CODE_BAD_ARGS, CODE_PLAN_INVALID_TRANSITION, CODE_PROPOSAL_INVALID,
)


class CommandRunError(AIHubError):
    """Base class for command-run failures; carries a stable ``code``."""

    def __init__(self, message: str, *, code: str = "command_failed"):
        super().__init__(message)
        self.code = code


class ProposalFormatError(CommandRunError):
    """The model answered, but not with a usable command proposal.

    A bounded ``excerpt`` is attached for diagnostics; the raw answer
    never appears in the message. The code is always
    :data:`~.models.CODE_PROPOSAL_INVALID`.
    """

    def __init__(self, message: str, *, excerpt: str = ""):
        super().__init__(message, code=CODE_PROPOSAL_INVALID)
        self.excerpt = excerpt[:200]


class PlanStateError(CommandRunError):
    """A plan was used in a state that does not allow the operation.

    The code is one of :data:`~.models.STATE_CODES` — ``refused``,
    ``expired``, ``command_not_allowed`` ... — so the GUI can say *why*
    the operation was refused without parsing the message.
    """


class ArgumentError(CommandRunError):
    """A validation call received an argument of the wrong type.

    This is an API misuse, not a security refusal (a malformed *value* is
    reported through :class:`~.models.ValidationReport`); the code is
    :data:`~.models.CODE_BAD_ARGS`.
    """

    def __init__(self, message: str):
        super().__init__(message, code=CODE_BAD_ARGS)


__all__ = [
    "ArgumentError",
    "CODE_BAD_ARGS",
    "CODE_PLAN_INVALID_TRANSITION",
    "CODE_PROPOSAL_INVALID",
    "CommandRunError",
    "PlanStateError",
    "ProposalFormatError",
]
