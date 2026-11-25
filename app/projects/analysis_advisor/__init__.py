"""AI modification advice over local code analysis (Task F3-C).

The package wires the two layers the task fixed: F3-A/F3-B's local
analysis (:mod:`app.projects.analysis`) produces the facts;
:class:`~.service.AnalysisAdvisorService` sends them in **one** provider
round and checks every citation of the answer against them.

Design rules (all enforced by tests):

* **injected AI.** ``AIService`` arrives by constructor; no business
  module instantiates a provider or names a model;
* **one round.** ``chat(prompt)`` once — no agent loop, no tool calls;
* **facts first.** An empty fact pack short-circuits to ``no_facts`` and
  the model is never called (user rule 7);
* **checked citations.** A path, symbol or line the local pass never
  produced is a mismatch and the carrying item is demoted, never
  upgraded; unverifiable content is marked, never guessed;
* **display-only diffs.** Nothing here writes a file, runs a command, or
  persists anything.
"""
from .check import (
    check_basis, check_items, check_suggestion_files,
    check_suggestion_symbols, parse_snippet, resolve_path,
)
from .exceptions import (
    AdvisorError, AdvisorInputError, AdvisorProviderError,
)
from .fact_pack import build_fact_pack, render_fact_pack
from .models import (
    ADVICE_EVIDENCE_LEVELS, ADVISOR_VERSION, CHANGE_DEFENSIVE, CHANGE_FIX,
    CHANGE_KINDS, CHANGE_REFACTOR, CHANGE_TEST, EVIDENCE_INFERRED,
    EVIDENCE_UNKNOWN, EVIDENCE_VERIFIED, MISMATCH_DIFF_EMPTY_HUNK,
    MISMATCH_DIFF_REMOVED_LINE, MISMATCH_DIFF_UNKNOWN_FILE,
    MISMATCH_LINE_NOT_CITED, MISMATCH_LINE_OUT_OF_RANGE,
    MISMATCH_UNKNOWN_PATH, MISMATCH_UNKNOWN_SYMBOL, AdviceItem,
    AnalysisAdvice, DiffHunkLine, DiffSnippet, FactPack, Mismatch,
    Suggestion, STATUS_ANSWERED, STATUS_INSUFFICIENT, STATUS_NO_FACTS,
)
from .prompt import (
    ADVICE_SECTIONS, AdviceFormatError, ParsedAdvice, PROMPT_VERSION,
    build_advice_prompt, parse_advice,
)
from .service import (
    AnalysisAdvisorService, DEFAULT_MAX_ANSWER_TOKENS,
    DEFAULT_REQUEST_OPTIONS, DEFAULT_TEMPERATURE,
)

__all__ = [
    "ADVICE_EVIDENCE_LEVELS", "ADVICE_SECTIONS", "ADVISOR_VERSION",
    "AdvisorError", "AdvisorFormatError", "AdvisorInputError",
    "AdvisorProviderError", "AnalysisAdvisorService",
    "CHANGE_DEFENSIVE", "CHANGE_FIX", "CHANGE_KINDS", "CHANGE_REFACTOR",
    "CHANGE_TEST", "DEFAULT_MAX_ANSWER_TOKENS", "DEFAULT_REQUEST_OPTIONS",
    "DEFAULT_TEMPERATURE", "EVIDENCE_INFERRED", "EVIDENCE_UNKNOWN",
    "EVIDENCE_VERIFIED", "MISMATCH_DIFF_EMPTY_HUNK",
    "MISMATCH_DIFF_REMOVED_LINE", "MISMATCH_DIFF_UNKNOWN_FILE",
    "MISMATCH_LINE_NOT_CITED", "MISMATCH_LINE_OUT_OF_RANGE",
    "MISMATCH_UNKNOWN_PATH", "MISMATCH_UNKNOWN_SYMBOL", "ParsedAdvice",
    "PROMPT_VERSION", "STATUS_ANSWERED", "STATUS_INSUFFICIENT",
    "STATUS_NO_FACTS",
    "AdviceItem", "AnalysisAdvice", "DiffHunkLine", "DiffSnippet",
    "FactPack", "Mismatch", "Suggestion",
    "build_advice_prompt", "build_fact_pack", "check_basis", "check_items",
    "check_suggestion_files", "check_suggestion_symbols", "parse_advice",
    "parse_snippet", "render_fact_pack", "resolve_path",
]
