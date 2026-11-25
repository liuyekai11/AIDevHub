"""Change impact, as a hint from local facts (Task F3-B).

The rules are deterministic and every grade is derived from counts the
caller can re-derive — nothing here is a guarantee about a change's real
blast radius. The docstrings, the reasons and the UI copy all keep saying
"提示" and never "保证".

Risk grades (fixed, tested on their boundaries):

* ``low``   — at most one referencing file, no import edges named it, and
  the index was complete;
* ``medium`` — two to five referencing files, or import edges exist;
* ``high``  — more than five referencing files;
* ``unknown`` — the facts are incomplete (index truncated, host cannot
  walk the project, the change point itself is not in the index), and a
  grade on top of that would overstate confidence.

An impact report that finds no references at all is still graded: "no
local reference" is a fact about the index, and when the index is complete
it is the honest grade for a leaf change.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from .models import (
    IMPACT_RISKS, INCOMPLETE_WALK_REFUSED, RISK_HIGH, RISK_LOW,
    RISK_MEDIUM, RISK_UNKNOWN, ImpactReport, ReferenceReport, StructureIndex,
)
from .references import (
    build_graph, find_file_references, find_symbol_references,
    is_parsed, mark_incomplete_for_walk,
)

#: Reference-count boundaries of the risk rules (inclusive lower bounds).
LOW_MAX_FILES = 1
MEDIUM_MAX_FILES = 5


# ----------------------------------------------------------------------
# Change points
# ----------------------------------------------------------------------
def _normalise_points(points: Sequence[str]) -> List[str]:
    seen: List[str] = []
    for raw in points or ():
        item = str(raw or "").strip().replace("\\", "/")
        if item and item not in seen:
            seen.append(item)
    return seen


def _point_kind(index: StructureIndex, point: str) -> str:
    """``file`` / ``symbol`` / ``missing`` — never guessed."""
    for summary in index.files:
        if summary.path == point:
            return "file"
    bare = point.rsplit(".", 1)[-1]
    for summary in index.files:
        for symbol in summary.symbols:
            if symbol.name == bare and (
                    "." not in point or symbol.qualname == point):
                return "symbol"
    return "missing"


# ----------------------------------------------------------------------
# Impact
# ----------------------------------------------------------------------
def analyse_impact(index: StructureIndex, change_points: Sequence[str], *,
                   texts: Optional[Dict[str, str]] = None,
                   walk_refused: bool = False) -> ImpactReport:
    """Grade the local impact of changing ``change_points``.

    ``change_points`` are file paths and/or symbol names (the two the UI
    can produce). A point that is neither in the index makes the report
    ``unknown``-risk and lists itself — an honest "cannot grade what I
    cannot see", never a default of ``low``.
    """
    points = _normalise_points(change_points)
    report = ImpactReport(change_points=points)
    if not points:
        report.warnings.append("no change point given")
        report.risk = RISK_UNKNOWN
        report.reasons.append("no_change_point")
        return report
    graph = build_graph(index)
    if walk_refused:
        mark_incomplete_for_walk(report)
        graph.add_reason(INCOMPLETE_WALK_REFUSED)
    if index.truncated:
        report.add_reason(index.truncated_reason or "structure_truncated")
        graph.add_reason(index.truncated_reason or "structure_truncated")

    files_by_path: Dict[str, List[str]] = {}
    symbols: List[str] = []
    missing: List[str] = []
    for point in points:
        kind = _point_kind(index, point)
        if kind == "file":
            files_by_path[point] = [point]
        elif kind == "symbol":
            symbols.append(point)
        else:
            missing.append(point)

    reference_counts: Dict[str, ReferenceReport] = {}
    affected_files: List[str] = []
    affected_symbols: List[str] = []
    reasons: List[str] = []
    total_references = 0
    fan_in_max = 0

    for symbol in symbols:
        symbol_report = find_symbol_references(
            index, symbol, texts=texts, include_definitions=False)
        reference_counts[symbol] = symbol_report
        total_references += len(symbol_report.references)
        # The file a symbol is defined in is affected by its change too,
        # and so is that file's own import fan-in: renaming a method
        # touches every importer of its module, not just the callers.
        for definition in symbol_report.definitions:
            if definition.path not in files_by_path:
                files_by_path[definition.path] = []
            imports = graph.fan_in(definition.path)
            fan_in_max = max(fan_in_max, imports)
            if imports:
                reasons.append(
                    f"{definition.path} 被 {imports} 个文件导入")
        for path in symbol_report.files:
            if path not in affected_files:
                affected_files.append(path)
        for item in symbol_report.references:
            if item.kind == "import" and item.path not in affected_files:
                affected_files.append(item.path)
        fan_in_max = max(fan_in_max, len(symbol_report.files))
        if not symbol_report.complete:
            for reason in symbol_report.incomplete_reasons:
                report.add_reason(reason)

    for path in files_by_path:
        file_report = find_file_references(index, path, texts=texts)
        reference_counts[path] = file_report
        total_references += len(file_report.references)
        for reference in file_report.references:
            if reference.path not in affected_files:
                affected_files.append(reference.path)
        imports = graph.fan_in(path)
        fan_in_max = max(fan_in_max, imports)
        if imports:
            report.reasons.append(f"被 {imports} 个文件导入：{path}")
        if not file_report.complete:
            for reason in file_report.incomplete_reasons:
                report.add_reason(reason)

    for path in files_by_path:
        # A changed file affects what it imports too: the change may break
        # the assumptions those modules were built on. Fan-out counts the
        # distinct imports, not their lines.
        for target in graph.targets_of(path):
            if target not in affected_files:
                affected_files.append(target)

    report.reference_count = total_references
    report.fan_in = fan_in_max
    report.affected_files = affected_files
    report.affected_symbols = symbols
    if missing:
        report.warnings.append(
            "change point not in the index: " + ", ".join(missing))
        report.risk = RISK_UNKNOWN
        report.reasons.append("change_point_missing")
        return report

    count = len(affected_files)
    if not report.complete:
        report.risk = RISK_UNKNOWN
        report.reasons.append("facts_incomplete")
    elif count > MEDIUM_MAX_FILES:
        report.risk = RISK_HIGH
        report.reasons.append(f"affected files {count} > {MEDIUM_MAX_FILES}")
    elif count >= 2 or fan_in_max >= 2:
        report.risk = RISK_MEDIUM
        report.reasons.append(
            f"affected files {count} in [2, {MEDIUM_MAX_FILES}]"
            if count >= 2 else f"fan-in {fan_in_max} ≥ 2")
    else:
        report.risk = RISK_LOW
        report.reasons.append(
            f"at most {LOW_MAX_FILES} affected file and no other import "
            "edge involved")
    report.affected_files.sort()
    report.affected_symbols.sort()
    return report


__all__ = ["analyse_impact", "LOW_MAX_FILES", "MEDIUM_MAX_FILES"]
