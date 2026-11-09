"""AI project understanding (P1.5-A).

Reads a project's stored context through
:class:`~app.projects.context_reader.ProjectContextReader`, asks the model
configured in the :class:`~app.ai.ai_service.AIService` to explain it, and
returns a structured :class:`ProjectUnderstandingResult`.
"""
from .exceptions import (
    UnderstandingError,
    UnderstandingFormatError,
    UnderstandingProviderError,
)
from .models import (
    EVIDENCE_DETECTED,
    EVIDENCE_INFERRED,
    EVIDENCE_KNOWLEDGE,
    EVIDENCE_LEVELS,
    EVIDENCE_UNKNOWN,
    EvidenceItem,
    ModuleSummary,
    ProjectUnderstandingResult,
    RESULT_FIELDS,
    UNDERSTANDING_SCHEMA_VERSION,
)
from .prompts import PROMPT_VERSION
from .service import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
    ProjectUnderstandingService,
    UnderstandingOptions,
)

__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_TEMPERATURE",
    "EVIDENCE_DETECTED",
    "EVIDENCE_INFERRED",
    "EVIDENCE_KNOWLEDGE",
    "EVIDENCE_LEVELS",
    "EVIDENCE_UNKNOWN",
    "EvidenceItem",
    "ModuleSummary",
    "PROMPT_VERSION",
    "ProjectUnderstandingResult",
    "ProjectUnderstandingService",
    "RESULT_FIELDS",
    "UNDERSTANDING_SCHEMA_VERSION",
    "UnderstandingError",
    "UnderstandingFormatError",
    "UnderstandingOptions",
    "UnderstandingProviderError",
]
