"""AI project understanding service (P1.5-A).

One call, one understanding:

    ProjectContextReader.read(project_id)   -> ContextReadResult
    build_prompt(context, read status)      -> prompt text
    AIService.chat(prompt, model=...)       -> provider result dict
    parse_understanding(result["text"])     -> validated sections
    ProjectUnderstandingResult              -> structured, JSON-ready

The service reads no files, runs no scanner, analyzer or detector and never
touches the database tables itself: its only data source is the injected
reader, and its only model access is the injected :class:`AIService`, which
resolves the model through the ProviderManager. Model ids never appear in
this module.
"""
from __future__ import annotations

import copy
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from ...ai.ai_service import AIService
from ...core.exceptions import ProviderError
from ...database.models import utcnow
from ..context_builder import ContextBudget
from ..context_reader import ContextReadResult, ProjectContextReader
from ..project_context import ProjectContext
from .exceptions import (
    UnderstandingError,
    UnderstandingFormatError,
    UnderstandingProviderError,
)
from .models import (
    EVIDENCE_DETECTED,
    EVIDENCE_INFERRED,
    EVIDENCE_KNOWLEDGE,
    EVIDENCE_UNKNOWN,
    EvidenceItem,
    ModuleSummary,
    ProjectUnderstandingResult,
)
from .parser import parse_understanding
from .prompts import PROMPT_VERSION, build_prompt

logger = logging.getLogger(__name__)

#: Completion size for one understanding. The JSON has 8 sections, and the
#: model's reasoning tokens are counted against this same budget, so a small
#: cap truncates the answer (the provider reports ``truncated``). Measured
#: against a ~9.6k-char prompt, 3000 was not enough; 8000 is the Fix-1 value.
DEFAULT_MAX_TOKENS = 8000

#: Fixed sampling temperature: understanding is analysis, not creativity.
DEFAULT_TEMPERATURE = 0.2

#: Provider request options for understanding. Thinking mode is disabled
#: deliberately: an experiment (Fix-3) measured the model spending
#: 7638/8000 and 6647/8000 completion tokens on reasoning and returning
#: truncated JSON, while the same prompt with ``thinking: disabled``
#: finished in 16.9s with all eight sections. The option is passed per
#: call, so no other AI feature changes its request shape.
DEFAULT_REQUEST_OPTIONS: Dict[str, Any] = {"thinking": {"type": "disabled"}}

#: Request options that may be echoed into provenance data.
_PUBLIC_OPTION_KEYS = ("thinking", "reasoning_effort")


@dataclass(frozen=True)
class UnderstandingOptions:
    """Everything one understanding call may vary."""

    model: Optional[str] = None
    budget: Optional[ContextBudget] = None
    max_tokens: int = DEFAULT_MAX_TOKENS
    temperature: float = DEFAULT_TEMPERATURE
    request_options: Dict[str, Any] = field(
        default_factory=lambda: _default_options())

    def to_dict(self) -> Dict[str, Any]:
        return {"model": self.model,
                "budget": self.budget.to_dict() if self.budget else None,
                "max_tokens": self.max_tokens,
                "temperature": self.temperature,
                "request_options": _public_options(self.request_options)}


class ProjectUnderstandingService:
    """Turn one project's stored context into a structured understanding."""

    def __init__(self, *, ai_service: AIService,
                 reader: Optional[ProjectContextReader] = None,
                 default_budget: Optional[ContextBudget] = None) -> None:
        self._ai = ai_service
        self._reader = reader or ProjectContextReader()
        self._default_budget = default_budget

    @property
    def reader(self) -> ProjectContextReader:
        return self._reader

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------
    def understand(self, project_id: int, *, model: Optional[str] = None,
                   budget: Optional[ContextBudget] = None,
                   max_tokens: Optional[int] = None,
                   temperature: Optional[float] = None,
                   request_options: Optional[Dict[str, Any]] = None
                   ) -> ProjectUnderstandingResult:
        """Read the project's context and ask the model to understand it.

        ``request_options`` override the provider request parameters
        (by default ``{"thinking": {"type": "disabled"}}``); pass ``{}``
        to fall back to the provider's own defaults.

        Raises :class:`~app.core.exceptions.ProjectNotFoundError` when the
        project does not exist (from the reader), and
        :class:`UnderstandingProviderError` / :class:`UnderstandingFormatError`
        when the model cannot be reached or its answer is unusable. The
        stored data is only read; nothing is persisted by this call.
        """
        options = UnderstandingOptions(
            model=model or None,
            budget=budget if budget is not None else self._default_budget,
            max_tokens=DEFAULT_MAX_TOKENS if max_tokens is None
            else int(max_tokens),
            temperature=DEFAULT_TEMPERATURE if temperature is None
            else float(temperature),
            request_options=_default_options(request_options))
        read = self._reader.read(project_id, budget=options.budget)
        prompt = build_prompt(
            context_json=read.context.to_json(),
            status={"schema_version": read.context.schema_version,
                    "completeness": read.completeness,
                    "missing_sources": list(read.missing_sources),
                    "sources": read.sources},
            warnings=read.warnings)
        result = self._chat(prompt, options)
        parsed = parse_understanding(result.get("text"))
        return self._assemble(read, parsed, result, options,
                              prompt_chars=len(prompt))

    # ------------------------------------------------------------------
    # Model call
    # ------------------------------------------------------------------
    def _chat(self, prompt: str, options: UnderstandingOptions) -> Dict[str, Any]:
        try:
            result = self._ai.chat(prompt, model=options.model,
                                   max_tokens=options.max_tokens,
                                   temperature=options.temperature,
                                   request_options=options.request_options)
        except ProviderError as error:
            # The provider layer's messages are already credential-free.
            raise UnderstandingProviderError(
                str(error), code="provider_unavailable",
                model=options.model) from error
        if not isinstance(result, dict):
            raise UnderstandingProviderError(
                "the provider returned an unexpected result",
                code="invalid_provider_result", model=options.model)
        if not result.get("success"):
            code = str(result.get("error") or "provider_failed")
            logger.warning("Project understanding request failed: %s", code)
            raise UnderstandingProviderError(
                _provider_message(code), code=code,
                model=result.get("model") or options.model)
        return result

    # ------------------------------------------------------------------
    # Assembly
    # ------------------------------------------------------------------
    def _assemble(self, read: ContextReadResult, parsed: Any,
                  result: Dict[str, Any], options: UnderstandingOptions,
                  *, prompt_chars: int) -> ProjectUnderstandingResult:
        context = read.context
        check = CitationCheck(context)
        sections = parsed.sections
        return ProjectUnderstandingResult(
            project_id=read.project_id,
            project_name=context.project.name,
            overview=parsed.overview,
            architecture=check.items("architecture", sections["architecture"]),
            technical_stack_analysis=check.items(
                "technical_stack_analysis",
                sections["technical_stack_analysis"]),
            core_modules=check.modules(sections["core_modules"]),
            dependencies=check.items("dependencies",
                                     sections["dependencies"]),
            project_status=check.items("project_status",
                                       sections["project_status"]),
            risks=check.items("risks", sections["risks"]),
            recommendations=check.items("recommendations",
                                        sections["recommendations"]),
            context_completeness=read.completeness,
            knowledge_completeness=context.knowledge_completeness,
            context_warnings=list(read.warnings),
            model_info=_model_info(result, options, read, prompt_chars),
            generated_at=read.read_at if isinstance(read.read_at, datetime)
            else utcnow(),
        )


# ----------------------------------------------------------------------
# Evidence checking
# ----------------------------------------------------------------------
class CitationCheck:
    """Demote claims the context cannot support; never upgrade them.

    A ``detected`` claim must cite at least one stored fact (a detected
    stack name, an evidence file, a manifest file, the scan summary, or a Git
    field). A ``knowledge`` claim must rest on at least one stored knowledge
    entry — either by entry title in ``basis`` or by quoting a stored title
    or knowledge type in its text. Claims that fail are demoted to
    ``inferred`` (the model still said it, but nothing verifies it);
    ``unknown`` claims stay ``unknown`` and keep no basis.
    """

    def __init__(self, context: ProjectContext) -> None:
        self._detected: List[str] = []
        for stack in context.technical_stack:
            self._detected.extend(
                [stack.kind, stack.name, stack.language, stack.framework,
                 stack.package_manager])
            self._detected.extend(stack.evidence)
            self._detected.extend(stack.tools)
        self._detected.extend(context.structure.manifest_files)
        self._detected.extend(context.structure.entry_files)
        if context.structure.available:
            self._detected.append("structure")
        if context.git.present:
            self._detected.extend(
                ["git", context.git.branch, context.git.upstream])
        self._detected = [fact.lower() for fact in self._detected
                          if isinstance(fact, str) and fact.strip()]
        self._knowledge_titles = [entry.title.lower()
                                  for entry in context.knowledge]
        self._knowledge_types = [entry.knowledge_type.lower()
                                 for entry in context.knowledge]

    def items(self, section: str,
              raw: List[Dict[str, Any]]) -> List[EvidenceItem]:
        return [self._item(raw_item) for raw_item in raw]

    def modules(self, raw: List[Dict[str, Any]]) -> List[ModuleSummary]:
        result: List[ModuleSummary] = []
        for raw_item in raw:
            evidence = self._settle(raw_item, name=raw_item["name"])
            result.append(ModuleSummary(
                name=raw_item["name"], roles=tuple(raw_item["roles"]),
                evidence=evidence,
                basis=() if evidence == EVIDENCE_UNKNOWN
                else tuple(raw_item["basis"])))
        return result

    def _item(self, raw: Dict[str, Any]) -> EvidenceItem:
        evidence = self._settle(raw, text=raw["text"])
        return EvidenceItem(
            text=raw["text"], evidence=evidence,
            basis=() if evidence == EVIDENCE_UNKNOWN
            else tuple(raw["basis"]))

    def _settle(self, raw: Dict[str, Any], *, text: str = "",
                name: str = "") -> str:
        evidence = raw["evidence"]
        if evidence == EVIDENCE_DETECTED and not self._detected_cited(raw):
            return EVIDENCE_INFERRED
        if evidence == EVIDENCE_KNOWLEDGE and not self._knowledge_cited(
                raw, text or name):
            return EVIDENCE_INFERRED
        return evidence

    def _detected_cited(self, raw: Dict[str, Any]) -> bool:
        if not raw["basis"]:
            return False
        return any(fact.lower() in self._detected for fact in raw["basis"])

    def _knowledge_cited(self, raw: Dict[str, Any], text: str) -> bool:
        if any(title and title in (basis.lower(),)
               for title in self._knowledge_titles for basis in raw["basis"]):
            return True
        lowered = text.lower()
        return any(title and title in lowered
                   for title in self._knowledge_titles) or any(
                       kind and kind in lowered for kind in self._knowledge_types)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
_PROVIDER_MESSAGES = {
    "timeout": "the model request timed out",
    "rate_limited": "the model request was rate limited",
    "unauthorized": "the provider rejected the credentials",
    "no_api_key": "the provider is not configured with an API key",
    "truncated": "the model answer was truncated before it finished",
    "reasoning_exhausted": "the model spent its output budget on reasoning "
                           "and left no complete answer",
    "empty_content": "the model returned no content",
    "content_filtered": "the model answer was blocked by a content filter",
    "connection_failed": "the provider could not be reached",
    "connect_timeout": "connecting to the provider timed out",
    "read_timeout": "the provider did not answer in time",
    "dns_resolution_failed": "the provider host name could not be resolved",
    "connection_refused": "the provider refused the connection",
    "connection_reset": "the connection to the provider was reset",
    "proxy_error": "the proxy rejected the connection to the provider",
    "tls_error": "the secure connection to the provider failed",
    "server_error": "the provider reported a server error",
    "invalid_response": "the provider returned an unusable response",
}


def _provider_message(code: str) -> str:
    return _PROVIDER_MESSAGES.get(code, "the model request failed")


def _default_options(request_options: Optional[Dict[str, Any]] = None
                     ) -> Dict[str, Any]:
    """A deep copy of the understanding defaults, or of the caller's dict.

    A deep copy keeps ``DEFAULT_REQUEST_OPTIONS`` a constant: editing the
    nested ``thinking`` dict on a returned options object must not change
    what the next understanding call sends.
    """
    source = DEFAULT_REQUEST_OPTIONS if request_options is None \
        else request_options
    return copy.deepcopy(dict(source))


def _public_options(request_options: Dict[str, Any]) -> Dict[str, Any]:
    """Only the echoable request options, for provenance display."""
    return {key: request_options[key] for key in _PUBLIC_OPTION_KEYS
            if key in request_options}


def _model_info(result: Dict[str, Any], options: UnderstandingOptions,
                read: ContextReadResult, prompt_chars: int) -> Dict[str, Any]:
    """Provenance of one answer; never secrets or raw prompt text."""
    usage = result.get("usage")
    return {
        "model": result.get("model") or options.model,
        "provider": result.get("provider"),
        "transport": result.get("transport"),
        "prompt_version": PROMPT_VERSION,
        "prompt_chars": prompt_chars,
        "context_chars": read.context.size(),
        "prompt_tokens": usage.get("prompt_tokens")
        if isinstance(usage, dict) else None,
        "completion_tokens": usage.get("completion_tokens")
        if isinstance(usage, dict) else None,
        "options": options.to_dict(),
    }


__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_REQUEST_OPTIONS",
    "DEFAULT_TEMPERATURE",
    "ProjectUnderstandingService",
    "UnderstandingOptions",
    "UnderstandingError",
    "UnderstandingFormatError",
    "UnderstandingProviderError",
]
