"""Build the local fact pack the advisor reasons on (Task F3-C).

Inputs are the outputs F3-A/F3-B already produced — the
:class:`~app.projects.analysis.models.StructureIndex`, the
:class:`~app.projects.analysis.models.LocateResult` and the
:class:`~app.projects.analysis.models.ImpactReport` — plus the source text
of the *indexed* files (F3-A keeps it in memory; nothing new is read here).
Nothing outside the index is ever fetched, no directory is enumerated, and
nothing is written.

Two outputs, one rule:

* the :class:`~.models.FactPack` — the complete local facts (files,
  definitions, ``path:line`` citations, limits). A model citation is
  checked against **this**, never against the rendered text;
* the rendered ``<analysis_facts>`` text — a deterministic, budget-bounded
  view of the same facts. A fact the budget trimmed is still a fact of the
  pass; the model is told, in the ``[事实状态]`` section, that the block is
  partial.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from ..analysis.budgets import DEFAULT_MAX_SUMMARY_CHARS
from ..analysis.models import (
    RISK_UNKNOWN, ImpactReport, LocateResult, StructureIndex,
)
from .models import EVIDENCE_VERIFIED, FactPack

#: Files whose lines are quoted in ``[文件摘录]``.
_QUOTE_FILES = 3
#: Source lines quoted per file.
_QUOTE_LINES = 40
#: Longest quoted source line.
_QUOTE_LINE_CHARS = 200
#: Located candidates rendered.
_RENDER_CANDIDATES = 8
#: Files listed under ``[引用与使用]``.
_RENDER_REF_FILES = 12
#: Lines listed per file under ``[引用与使用]``.
_RENDER_REF_LINES = 6
#: Marker appended when the block was cut.
_TRIM_MARKER = "[已截断]"


# ----------------------------------------------------------------------
# Pack
# ----------------------------------------------------------------------
def build_fact_pack(*, project_id: int, question: str, intent: str,
                    index: StructureIndex,
                    locate: Optional[LocateResult],
                    impact: Optional[ImpactReport],
                    change_points: Sequence[str] = (),
                    texts: Optional[Dict[str, str]] = None,
                    max_chars: int = DEFAULT_MAX_SUMMARY_CHARS
                    ) -> Tuple[FactPack, str]:
    """Collect the local facts, render them, and keep both.

    ``texts`` is F3-A's in-memory source map (``AnalysisService.texts``);
    it supplies the file excerpts and the snippet check. Without it the
    excerpts are omitted and a removed diff line is reported as
    unverifiable rather than assumed.
    """
    symbols = _collect_symbols(index)
    citations: List[str] = []
    limits: List[str] = []
    for summary in index.files:
        for symbol in summary.symbols:
            citations.append(f"{summary.path}:{symbol.line}")
        for line, _name in summary.uses:
            citations.append(f"{summary.path}:{line}")
        for edge in summary.imports:
            if edge.line:
                citations.append(f"{summary.path}:{edge.line}")
        if getattr(summary, "parse", "") == "regex":
            limits.append("regex_parse")
    if locate is not None:
        for candidate in locate.candidates:
            citations.append(f"{candidate.path}:{candidate.line}")
        if not locate.complete:
            limits.extend(locate.incomplete_reasons)
        for candidate in locate.candidates:
            if candidate.confidence != EVIDENCE_VERIFIED:
                limits.append("approximate_location")
                break
    if impact is not None:
        if not impact.complete:
            limits.extend(impact.incomplete_reasons)
        if impact.risk == RISK_UNKNOWN:
            limits.append("impact_unknown")
    if index.truncated:
        limits.append(f"index_truncated:{index.truncated_reason}")
    if index.skipped:
        limits.append("files_skipped")

    pack = FactPack(
        project_id=int(project_id), question=str(question or ""),
        intent=str(intent or ""),
        files=tuple(sorted(summary.path for summary in index.files)),
        symbols=tuple(symbols),
        citations=tuple(sorted(set(citations))),
        keywords=tuple(locate.keywords) if locate is not None else (),
        index_truncated=bool(index.truncated),
        index_reason=index.truncated_reason,
        files_skipped=tuple(item.path for item in index.skipped),
        limits_truncated=tuple(sorted(set(limits))))
    rendered = render_fact_pack(pack, index, locate, impact,
                                change_points, texts or {}, max_chars)
    # The pack records what the model actually saw, for diagnostics only.
    object.__setattr__(pack, "render_chars", len(rendered))
    return pack, rendered


def _collect_symbols(index: StructureIndex) -> List[Tuple[str, int, str]]:
    result: List[Tuple[str, int, str]] = []
    for summary in index.files:
        for symbol in summary.symbols:
            result.append((summary.path, symbol.line, symbol.qualname))
    result.sort(key=lambda item: (item[0], item[1], item[2]))
    return result


# ----------------------------------------------------------------------
# Render
# ----------------------------------------------------------------------
def render_fact_pack(pack: FactPack, index: StructureIndex,
                     locate: Optional[LocateResult],
                     impact: Optional[ImpactReport],
                     change_points: Sequence[str],
                     texts: Dict[str, str],
                     max_chars: int) -> str:
    """Render the pack, then trim whole tail sections to the budget.

    Sections are cut whole, from the least essential end (quotes first),
    so no section is ever half-rendered; the status section is never cut.
    A trim appends a marker so the model cannot mistake a partial block
    for a complete one.
    """
    sections: List[Tuple[str, List[str]]] = [
        ("structure", _structure_lines(pack, index)),
        ("locate", _locate_lines(pack, locate)),
        ("impact", _impact_lines(impact, change_points)),
        ("symbols", _symbol_lines(pack)),
        ("refs", _ref_lines(index)),
        ("quotes", _quote_lines(pack, locate, texts)),
        ("status", _status_lines(pack)),
    ]
    # Cut whole sections, least essential first, until the block fits.
    # ``structure`` and ``status`` are never cut: they are what the model
    # must see to know what was analysed and what was not.
    order = ("quotes", "refs", "symbols", "impact", "locate")
    dropped: List[str] = []
    while True:
        text = _join(sections)
        if len(text) <= max_chars:
            return _finalise(sections, dropped, max_chars)
        names = [name for name, _ in sections]
        victim = next((name for name in order if name in names), None)
        if victim is None:
            return _finalise(sections, dropped, max_chars)
        sections = [item for item in sections if item[0] != victim]
        dropped.append(victim)


def _finalise(sections: List[Tuple[str, List[str]]], dropped: List[str],
              max_chars: int) -> str:
    """Join the kept sections; a trimmed block says it was trimmed."""
    if dropped:
        lines: List[str] = []
        for name, block in sections:
            lines.extend(block)
        lines.append(f"{_TRIM_MARKER} 事实包超过字符预算，"
                     f"以下分区未包含：{', '.join(dropped)}。")
        text = "\n".join(lines)
        if len(text) <= max_chars:
            return text
        # Even the kept sections overflow: cut the rendered text, keep the
        # marker, and let [事实状态] say the block is partial.
        return text[:max_chars - len(_TRIM_MARKER) - 2].rstrip() + \
            f"\n\n{_TRIM_MARKER} 事实包超过字符预算。"
    return _join(sections)


def _join(sections: List[Tuple[str, List[str]]]) -> str:
    lines: List[str] = []
    for _name, block in sections:
        lines.extend(block)
    return "\n".join(lines)


def _structure_lines(pack: FactPack, index: StructureIndex) -> List[str]:
    lines = ["[结构索引]",
             f"files={len(index.files)} "
             f"truncated={'yes' if index.truncated else 'no'}"
             + (f" reason={pack.index_reason}" if pack.index_reason else "")]
    if pack.files:
        lines.append("files: " + ", ".join(pack.files[:200]))
    if pack.files_skipped:
        lines.append("skipped: " + ", ".join(pack.files_skipped[:20]))
    lines.append("")
    return lines


def _locate_lines(pack: FactPack,
                  locate: Optional[LocateResult]) -> List[str]:
    lines = ["[定位]"]
    if locate is None:
        lines.append("(无)")
    elif not locate.candidates:
        lines.append("(本地未能定位)")
    else:
        if pack.keywords:
            lines.append("keywords: " + " ".join(pack.keywords[:_QUOTE_LINES]))
        for candidate in locate.candidates[:_RENDER_CANDIDATES]:
            symbol = f" {candidate.symbol}" if candidate.symbol else ""
            lines.append(f"- {candidate.path}:{candidate.line}{symbol}"
                         f" — {candidate.why}")
    lines.append("")
    return lines


def _impact_lines(impact: Optional[ImpactReport],
                  change_points: Sequence[str]) -> List[str]:
    lines = ["[影响]"]
    if impact is None:
        lines.append("(无)")
    else:
        points = list(impact.change_points or change_points)
        lines.append(f"change_points: {', '.join(points) if points else '-'}")
        lines.append(f"risk={impact.risk} "
                     f"affected_files={len(impact.affected_files)}")
        for path in impact.affected_files[:12]:
            lines.append(f"- affected: {path}")
        for reason in impact.reasons[:10]:
            lines.append(f"- {reason}")
    lines.append("")
    return lines


def _symbol_lines(pack: FactPack) -> List[str]:
    lines = ["[定义]"]
    if not pack.symbols:
        lines.append("(无)")
    for path, line, qualname in pack.symbols[:120]:
        lines.append(f"- {path}:{line} {qualname}")
    if len(pack.symbols) > 120:
        lines.append(f"(另有 {len(pack.symbols) - 120} 个定义未列出)")
    lines.append("")
    return lines


def _ref_lines(index: StructureIndex) -> List[str]:
    lines = ["[引用与使用]"]
    entries = sorted(
        ((summary.path, sorted({line for line, _n in summary.uses}))
         for summary in index.files if summary.uses))
    if not entries:
        lines.append("(无)")
    for path, numbers in entries[:_RENDER_REF_FILES]:
        shown = ", ".join(str(n) for n in numbers[:_RENDER_REF_LINES])
        lines.append(f"- {path}: lines {shown}")
    lines.append("")
    return lines


def _quote_lines(pack: FactPack, locate: Optional[LocateResult],
                 texts: Dict[str, str]) -> List[str]:
    """Short numbered excerpts of the most relevant indexed files.

    Each line is ``path:number text`` — the citation form the answer must
    use — so the model quotes facts rather than recalling them.
    """
    priority: List[str] = []
    if locate is not None:
        priority.extend(candidate.path for candidate in locate.candidates)
    for path, _line, _name in pack.symbols:
        if path not in priority:
            priority.append(path)
    lines = ["[文件摘录]"]
    quoted = 0
    for path in priority:
        if quoted >= _QUOTE_FILES:
            break
        text = texts.get(path)
        if not text:
            continue
        source = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        wanted = {candidate.line for candidate in
                  (locate.candidates if locate is not None else ())
                  if candidate.path == path}
        wanted.update(line for symbol_path, line, _n in pack.symbols
                      if symbol_path == path)
        picks = sorted(number for number in wanted
                       if 1 <= number <= len(source))[:_QUOTE_LINES]
        if not picks:
            continue
        lines.append(f"--- {path} ---")
        for number in picks:
            lines.append(f"{path}:{number} "
                         f"{source[number - 1].rstrip()[:_QUOTE_LINE_CHARS]}")
        lines.append("")
        quoted += 1
    if quoted == 0:
        lines.append("(无)")
    lines.append("")
    return lines


def _status_lines(pack: FactPack) -> List[str]:
    lines = ["[事实状态]"]
    if pack.index_truncated:
        lines.append(f"结构索引被截断（{pack.index_reason}）：未列入的文件"
                     "与行号不在事实中，不得引用。")
    if pack.limits_truncated:
        lines.append("局限: " + ", ".join(pack.limits_truncated))
    else:
        lines.append("局限: 无")
    lines.append("")
    return lines


__all__ = ["build_fact_pack", "render_fact_pack"]
