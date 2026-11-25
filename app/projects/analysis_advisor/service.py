"""The AI advisor over F3-A/F3-B local analysis (Task F3-C).

One question in, one :class:`~.models.AnalysisAdvice` out. The flow the
task doc (§4.6) and the user fixed:

1. :meth:`~app.projects.analysis.service.AnalysisService.index_project`
   over the caller-named files (F3-A) — the caller names them; this
   service never enumerates a directory — and ``locate`` + ``impact`` on
   the index (F3-B);
2. :func:`~.fact_pack.build_fact_pack` collects the facts and renders the
   bounded ``<analysis_facts>`` block;
3. an **empty pack** short-circuits: the model is never called and an
   explicit ``no_facts`` answer goes out (user rule 7 — state the
   shortfall, never fabricate advice);
4. otherwise **one** :meth:`AIService.chat` round (no agent loop), the
   answer parsed (:func:`~.prompt.parse_advice`), every citation checked
   against the pack (:mod:`~.check`), and the advice assembled with the
   evidence demoted where a citation failed.

Provider failures raise :class:`~.exceptions.AdvisorProviderError` with
the provider's stable ``code`` — never raw exception text. Nothing is
persisted, no command runs, no file is written; diff snippets are
display-only and say so.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ...ai.ai_service import AIService
from ...core.exceptions import ProviderError
from ..analysis.service import AnalysisService
from ..context_reader import ContextReadResult, ProjectContextReader
from ..file_access import ProjectFileAccess
from .check import (
    check_items, check_suggestion_files, check_suggestion_symbols,
    parse_snippet,
)
from .exceptions import AdvisorInputError, AdvisorProviderError
from .fact_pack import build_fact_pack
from .models import (
    ADVICE_EVIDENCE_LEVELS, EVIDENCE_INFERRED, EVIDENCE_UNKNOWN,
    EVIDENCE_VERIFIED, AdviceItem, AnalysisAdvice, DiffSnippet, FactPack,
    Suggestion, STATUS_ANSWERED, STATUS_INSUFFICIENT, STATUS_NO_FACTS,
)
from .prompt import (
    PROMPT_VERSION, AdviceFormatError, build_advice_prompt, parse_advice,
)

#: Answer length. An advice answer carries problem statements, suggestions
#: and diff snippets; the AI layer's own default (64 tokens) would cut
#: every answer short.
DEFAULT_MAX_ANSWER_TOKENS = 4096

#: Sampling temperature: factual analysis, so the understanding task's
#: measured 0.2 rather than the dialogue's looser 0.3.
DEFAULT_TEMPERATURE = 0.2

#: The request option the understanding service measured: with thinking
#: mode the model spent 7638/8000 tokens on reasoning and truncated;
#: disabled it finished in 16.9 s. Same choice for the same reason.
DEFAULT_REQUEST_OPTIONS: Dict[str, Any] = {"thinking": {"type": "disabled"}}

#: Provider result ``error`` codes the GUI already labels in Chinese (the
#: understanding page's table); any other code passes through unchanged,
#: because a code the GUI does not know is still better than raw text.
_PASSTHROUGH_CODES = frozenset({
    "timeout", "connect_timeout", "read_timeout", "rate_limited",
    "unauthorized", "no_api_key", "connection_failed", "provider_failed",
    "request_failed",
})

_NO_FACTS_SUMMARY = (
    "本地分析没有获得任何可依据的事实（没有文件被成功索引）。"
    "请提供要分析的文件路径或符号，再重新提问。")


class AnalysisAdvisorService:
    """Answer one question about a project's code with checked advice."""

    def __init__(self, *, ai_service: AIService,
                 reader: Optional[ProjectContextReader] = None,
                 analyzer_factory: Optional[Any] = None,
                 max_answer_tokens: int = DEFAULT_MAX_ANSWER_TOKENS,
                 temperature: float = DEFAULT_TEMPERATURE,
                 request_options: Optional[Dict[str, Any]] = None) -> None:
        if ai_service is None:
            raise ValueError("ai_service is required")
        self._ai = ai_service
        self._reader = reader or ProjectContextReader()
        # The analyzer is built per call, from the project's own root (an
        # ``AnalysisService`` with no root cannot be constructed); tests
        # inject their own service through ``analyzer_factory``.
        self._analyzer_factory = analyzer_factory
        self._max_tokens = max(1, int(max_answer_tokens))
        self._temperature = float(temperature)
        self._request_options = dict(
            request_options if request_options is not None
            else DEFAULT_REQUEST_OPTIONS)

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def advise(self, project_id: int, question: str, *,
               model: Optional[str] = None,
               file_paths: Sequence[str] = (),
               symbols: Sequence[str] = (),
               max_tokens: Optional[int] = None,
               temperature: Optional[float] = None
               ) -> AnalysisAdvice:
        """Answer one question with checked, display-only advice.

        ``file_paths`` (project-relative) name what to index — the caller
        decides, this service never walks the project. ``symbols`` are
        explicit symbol names to locate and merge into the facts. With
        neither, the pack holds only what the question alone can locate,
        which may be nothing — and that is the ``no_facts`` path.
        """
        started = time.monotonic()
        question_text = str(question or "").strip()
        if not question_text:
            raise AdvisorInputError("the question is empty",
                                    code="empty_question")
        read = self._reader.read(project_id)
        access = ProjectFileAccess(read.context.project.path,
                                   project_id=read.project_id)
        # ``access`` is keyword-only on AnalysisService: a positional pass
        # would land on ``project_root`` and build a different, empty root.
        analyzer = self._analyzer_factory(access) if self._analyzer_factory \
            is not None else AnalysisService(access=access)
        paths = self._target_paths(read, file_paths, symbols)
        index = analyzer.index_project(paths)
        locate = None
        impact = None
        if index.files:
            locate = analyzer.locate(index, question_text)
            for name in symbols:
                locate = _merge_locate(
                    locate, analyzer.locate_symbol(index, str(name)))
            if paths:
                impact = analyzer.impact(index, list(paths))
        pack, facts_text = build_fact_pack(
            project_id=read.project_id, question=question_text,
            intent=_intent(question_text, paths, symbols),
            index=index, locate=locate, impact=impact,
            change_points=list(paths), texts=analyzer.texts)
        warnings: List[str] = []
        if pack.index_truncated:
            warnings.append(f"index_truncated:{pack.index_reason}")
        if pack.files_skipped:
            warnings.append("files_skipped")
        if pack.empty:
            # User rule 7: no facts to reason on — say so, never ask.
            return AnalysisAdvice(
                project_id=read.project_id, question=question_text,
                intent=_intent(question_text, paths, symbols),
                status=STATUS_NO_FACTS, summary=_NO_FACTS_SUMMARY,
                facts=pack, warnings=tuple(warnings),
                model_info={}, elapsed_ms=_elapsed_ms(started),
                created_at=_now())
        prompt = build_advice_prompt(facts_text=facts_text,
                                     question=question_text,
                                     path_hint=_path_hint(paths))
        result = self._chat(prompt, model=model, max_tokens=max_tokens,
                            temperature=temperature)
        parsed = parse_advice(result.get("text"))
        return self._assemble(
            read=read, question=question_text,
            intent=_intent(question_text, paths, symbols), pack=pack,
            parsed=parsed, result=result, locate=locate, impact=impact,
            texts=analyzer.texts, warnings=warnings,
            prompt_chars=len(prompt), started=started)

    # ------------------------------------------------------------------
    # Local facts
    # ------------------------------------------------------------------
    def _target_paths(self, read: ContextReadResult,
                      file_paths: Sequence[str],
                      symbols: Sequence[str]) -> List[str]:
        """The files to index: the named paths plus the named symbols'
        defining files, when the stored scan recorded them. Nothing is
        enumerated here.
        """
        paths: List[str] = []
        seen: set = set()
        for raw in file_paths or ():
            path = str(raw or "").strip().replace("\\", "/")
            if path and path not in seen:
                seen.add(path)
                paths.append(path)
        for path in _symbol_paths(read, symbols):
            if path not in seen:
                seen.add(path)
                paths.append(path)
        return paths

    # ------------------------------------------------------------------
    # Provider call
    # ------------------------------------------------------------------
    def _chat(self, prompt: str, *, model: Optional[str],
              max_tokens: Optional[int], temperature: Optional[float]
              ) -> Dict[str, Any]:
        """One provider call, translated to the advisor's error type."""
        tokens = max_tokens if max_tokens is not None else self._max_tokens
        heat = float(temperature if temperature is not None
                     else self._temperature)
        try:
            result = self._ai.chat(
                prompt, model=model, max_tokens=int(tokens),
                temperature=heat, request_options=self._request_options)
        except ProviderError as error:
            # ``ProviderError`` carries no code of its own, but a provider
            # adapter may set one before raising (the transport layer does
            # elsewhere in the app). A known code passes through; anything
            # else — including no code — is a generic request failure.
            code = str(getattr(error, "code", "") or "")
            raise AdvisorProviderError(
                "the AI call failed",
                code=code if code in _PASSTHROUGH_CODES else "request_failed",
                model=model) from error
        if not isinstance(result, dict):
            raise AdvisorProviderError("the AI layer returned no result",
                                       code="invalid_provider_result",
                                       model=model)
        if not result.get("success"):
            code = str(result.get("error") or "provider_failed")
            raise AdvisorProviderError(
                "the AI call failed", code=code,
                model=result.get("model") or model)
        return result

    # ------------------------------------------------------------------
    # Assembly
    # ------------------------------------------------------------------
    def _assemble(self, *, read: ContextReadResult, question: str,
                  intent: str, pack: FactPack, parsed, result: Dict[str, Any],
                  locate, impact, texts: Dict[str, str],
                  warnings: List[str], prompt_chars: int,
                  started: float) -> AnalysisAdvice:
        """Check every citation, demote what failed, and build the advice."""
        locations = _checked_items(parsed.locations, pack)
        unknowns = _checked_items(parsed.unknowns, pack)
        suggestions = tuple(self._suggestion(entry, pack, texts)
                            for entry in parsed.suggestions)
        if parsed.dropped:
            warnings.append("dropped_keys:" + ",".join(parsed.dropped))
        if parsed.merge_notes:
            warnings.append("envelope:" + "; ".join(parsed.merge_notes))
        # ``insufficient`` is the model's own honest "the facts do not
        # support a change": it said so in unknowns and proposed nothing.
        status = STATUS_ANSWERED if suggestions else STATUS_INSUFFICIENT
        impact_risk = impact.risk if impact is not None else ""
        impact_files = tuple(impact.affected_files) if impact is not None \
            else ()
        return AnalysisAdvice(
            project_id=read.project_id, question=question, intent=intent,
            status=status,
            summary=_first_line(parsed.problem_statement),
            problem_statement=parsed.problem_statement,
            locations=locations, suggestions=suggestions,
            unknowns=unknowns,
            impact_risk=impact_risk, impact_files=impact_files,
            facts=pack, warnings=tuple(warnings),
            model_info=_model_info(result, prompt_chars=prompt_chars),
            elapsed_ms=_elapsed_ms(started), created_at=_now())

    def _suggestion(self, entry: Dict[str, Any], pack: FactPack,
                    texts: Dict[str, str]) -> Suggestion:
        """One suggestion: check targets, snippet and basis; demote."""
        mismatches: List[Any] = []
        kinds_seen: set = set()

        def _keep(items: Sequence[Any]) -> None:
            for item in items:
                if item.kind not in kinds_seen:
                    kinds_seen.add(item.kind)
                    mismatches.append(item)

        _keep(check_suggestion_files(entry.get("target_files", ()), pack))
        _keep(check_suggestion_symbols(entry.get("target_symbols", ()), pack))
        basis = [str(item).strip() for item in entry.get("basis", ())
                 if str(item).strip()]
        for item in check_items([(entry.get("title") or "", basis,
                                  entry.get("evidence") or "")], pack):
            _keep(item.mismatches)
        snippets: List[DiffSnippet] = []
        raw_snippet = str(entry.get("snippet") or "")
        if raw_snippet:
            snippet = parse_snippet(raw_snippet, pack, texts)
            snippets.append(snippet)
            _keep(snippet.mismatches)
        evidence = _suggestion_evidence(entry, bool(basis or
                                                    entry.get("target_files")
                                                    or entry.get(
                                                        "target_symbols")),
                                        kinds_seen)
        return Suggestion(
            title=str(entry.get("title") or ""),
            change_kind=str(entry.get("change_kind") or "fix"),
            problem=str(entry.get("problem") or ""),
            approach=str(entry.get("approach") or ""),
            target_files=tuple(str(p) for p in entry.get("target_files", ())),
            target_symbols=tuple(str(s) for s in
                                 entry.get("target_symbols", ())),
            rationale=str(entry.get("rationale") or ""),
            snippets=snippets,
            risks=tuple(str(r) for r in entry.get("risks", ())),
            evidence=evidence,
            confidence=str(entry.get("confidence") or ""),
            basis=tuple(basis),
            mismatches=tuple(mismatches))

    # ------------------------------------------------------------------
    @property
    def reader(self) -> ProjectContextReader:
        return self._reader


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _checked_items(entries: Sequence[Dict[str, Any]], pack: FactPack
                   ) -> Tuple[AdviceItem, ...]:
    """Check and build the ``locations`` / ``unknowns`` tuples."""
    return tuple(check_items(
        [(item["text"], item["basis"], _item_hint(item))
         for item in entries], pack))


def _item_hint(item: Dict[str, Any]) -> str:
    """The evidence an item claimed, as the parser clamped it.

    The parser already turned a missing or unrecognised claim into
    ``inferred``, so a bare default here would discard a legitimate
    ``unknown`` — the level the model uses to say it could not tell.
    """
    return str(item.get("evidence") or EVIDENCE_UNKNOWN)


def _suggestion_evidence(entry: Dict[str, Any], has_citations: bool,
                          mismatch_kinds: set) -> str:
    """Demote-only: a suggestion is ``verified`` only when every citation
    and snippet survived and something was cited at all."""
    claimed = str(entry.get("evidence") or "").strip()
    if claimed not in ADVICE_EVIDENCE_LEVELS:
        claimed = EVIDENCE_INFERRED
    if claimed != EVIDENCE_VERIFIED:
        return claimed
    if not has_citations:
        return EVIDENCE_INFERRED
    if mismatch_kinds:
        return EVIDENCE_INFERRED
    return EVIDENCE_VERIFIED


def _merge_locate(base, more):
    """Merge an explicit symbol locate into the question locate result."""
    if more is None or not getattr(more, "candidates", None):
        return base
    if base is None:
        return more
    for candidate in more.candidates:
        if not any(item.path == candidate.path and
                   item.line == candidate.line
                   for item in base.candidates):
            base.candidates.append(candidate)
    for keyword in more.keywords:
        if keyword not in base.keywords:
            base.keywords.append(keyword)
    if not more.complete:
        base.complete = False
        for reason in more.incomplete_reasons:
            if reason not in base.incomplete_reasons:
                base.incomplete_reasons.append(reason)
    return base


def _symbol_paths(read: ContextReadResult, symbols: Sequence[str]) -> List[str]:
    """Files that define any of ``symbols``, per the stored scan.

    The stored structure summary is the record of what a scan found; a
    symbol it does not know simply contributes no file — the local locate
    in the advice flow is what then tries the question's own keywords.
    """
    names = {str(item or "").strip() for item in (symbols or ())
             if str(item or "").strip()}
    if not names:
        return []
    structure = getattr(read.context, "structure", None)
    metadata = getattr(structure, "metadata", None)
    if not isinstance(metadata, dict):
        return []
    result: List[str] = []
    for path, info in metadata.items():
        if not isinstance(path, str) or not isinstance(info, dict):
            continue
        table = info.get("symbols")
        if not isinstance(table, list):
            continue
        for record in table:
            if isinstance(record, dict) and \
                    str(record.get("name") or "") in names:
                if path not in result:
                    result.append(path)
                break
    return result


def _intent(question: str, paths: Sequence[str],
            symbols: Sequence[str]) -> str:
    parts = ["advice"]
    if paths:
        parts.append(f"files={len(paths)}")
    if symbols:
        parts.append(f"symbols={len(symbols)}")
    return " ".join(parts)


def _path_hint(paths: List[str]) -> Optional[str]:
    for path in paths:
        return path
    return None


def _model_info(result: Dict[str, Any], prompt_chars: int = 0
                ) -> Dict[str, Any]:
    """What the GUI shows about the call: names and numbers, never text."""
    usage = result.get("usage") if isinstance(result.get("usage"), dict) \
        else {}
    info: Dict[str, Any] = {
        "model": result.get("model"),
        "provider": result.get("provider"),
        "transport": result.get("transport"),
        "prompt_version": PROMPT_VERSION,
        "prompt_chars": int(prompt_chars or 0),
    }
    for key in ("prompt_tokens", "completion_tokens"):
        value = usage.get(key)
        info[key] = int(value) if isinstance(value, int) else None
    return info


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _first_line(text: str) -> str:
    return str(text or "").strip().split("\n", 1)[0][:300]


__all__ = [
    "AnalysisAdvisorService", "DEFAULT_MAX_ANSWER_TOKENS",
    "DEFAULT_REQUEST_OPTIONS", "DEFAULT_TEMPERATURE",
]
