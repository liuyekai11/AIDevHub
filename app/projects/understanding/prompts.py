"""Prompt construction for AI project understanding (P1.5-A).

The prompt is a pure function of the :class:`~app.projects.context_reader`
result: same result in, byte-identical prompt out. It has two halves:

* a fixed instruction block that defines the six tasks, the evidence
  vocabulary and the strict JSON contract, and
* a ``<project_context>`` block holding the context exactly as
  ``ProjectContext.to_json()`` serialised it, followed by the read status
  (completeness, missing sources, warnings) so the model can say what it
  could not see.

Nothing is read from the database or the filesystem here, no model name is
chosen here, and no tokenizer is used: the only size control is the
``ContextBudget`` applied upstream by B4/B5.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List

#: Bumped whenever the instruction text or JSON contract changes.
#: 1.1: the output contract now says "exactly one JSON object" and that the
#: overview is a plain string, not an evidence item.
#: 1.2: recommendations about a dirty or behind Git tree must not advise a
#: blanket commit, stash, reset or delete — review first, the user decides.
PROMPT_VERSION = "1.2"

#: Output sections the model must return, in order. The service requires the
#: first four; the rest may be omitted (they default to empty lists).
PROMPT_SECTIONS = (
    "overview",
    "technical_stack_analysis",
    "architecture",
    "core_modules",
    "dependencies",
    "project_status",
    "risks",
    "recommendations",
)

#: Sections the service refuses to accept a result without.
REQUIRED_SECTIONS = ("overview", "technical_stack_analysis", "architecture",
                     "project_status")

#: Evidence levels the model may use for each item.
EVIDENCE_LEVELS = ("detected", "knowledge", "inferred", "unknown")

_INSTRUCTIONS = """\
You are analysing one software project for a developer tool. You receive \
the project's stored context as JSON: project basics, automatic scan \
summary, detected technology stacks, Git snapshot, and the user's own \
knowledge notes. You have no access to the source code itself.

TASKS
1. overview: say what the project is, what problem it solves and its core \
goal. Ground every claim in the context; say plainly when it cannot be told.
2. technical_stack_analysis: explain the languages, frameworks, package \
managers, key dependencies and how the stacks relate. Items whose text \
restates a detected stack must use evidence "detected" and list the \
detected evidence file names in "basis". Conclusions you draw beyond the \
detected facts use "inferred".
3. architecture: describe the main modules, their responsibilities, the \
relations between them and possible layers. The context contains only file \
counts and entry/manifest file names, not a directory tree. If the context \
does not support a module or a relation, say "cannot be determined from \
the available context" — never invent directories, modules or layers. \
Items listing modules use "inferred" unless the information came from the \
user's knowledge notes, then "knowledge".
4. core_modules: modules you are reasonably certain exist. Every entry \
needs a "name", its "roles", and evidence "knowledge" (named in knowledge) \
or "inferred". Never fabricate a module name that appears in no evidence.
5. dependencies: notable dependencies and how they relate. Detected \
manifests use "detected" with the manifest files in "basis"; guesses use \
"inferred" or "unknown".
6. project_status: summarise branch, latest commit, dirty state and \
upstream ahead/behind from the Git snapshot. Git state is version-control \
state only — it is not development progress, quality or completion. If the \
Git snapshot is absent or incomplete, say so.
7. risks: problems the evidence shows, and potential risks it supports. \
Give the basis for each ("basis": [facts]). Do not invent risks to fill \
the list; an empty list is acceptable.
8. recommendations: concrete improvements, each with its basis. Do not \
present speculative conclusions as facts. When the Git snapshot shows \
uncommitted changes or a branch behind its upstream, do not recommend \
committing, stashing, resetting or deleting files as one blanket action. \
Recommend first reviewing the diff and the untracked files, identifying \
which untracked files matter, and confirming a backup and the conflict \
risk; the final action is the user's decision.

EVIDENCE RULES
- "detected": a fact written by the scanner, stack detector or Git \
analyser (see "technical_stack", "structure", "git", "profile").
- "knowledge": a fact the user wrote in "knowledge" entries.
- "inferred": your reasoning over those facts.
- "unknown": nothing in the context supports the claim.
Every list item is an object {"text": "...", "evidence": "...", \
"basis": ["..."]}. If evidence is insufficient, mark the item "unknown" \
and say so in its text.

CONTEXT STATUS
The context carries "context_status": {"completeness": ..., \
"missing_sources": [...], "warnings": [...]}. Never describe a missing \
source as if it had been inspected.

OUTPUT
Return EXACTLY ONE top-level JSON object, with no prose and no markdown \
fence, containing exactly these eight keys:
{"overview": string,
 "technical_stack_analysis": [item],
 "architecture": [item],
 "core_modules": [{"name": string, "roles": [string], \
"evidence": string, "basis": [string]}],
 "dependencies": [item],
 "project_status": [item],
 "risks": [item],
 "recommendations": [item]}
"item" is {"text": string, "evidence": one of %s, "basis": [string]}.

OUTPUT RULES
- "overview" is ONE plain string, a single sentence or short paragraph. It \
is NOT an item: never write it as an object and never attach "evidence" or \
"basis" to it.
- Every key in the shape above must be present in that one object. Use [] \
for a list section you have nothing for; "risks" may be [].
- Do not output a second JSON object. Do not output the overview as its \
own object followed by the other sections in another object, and do not add \
any other JSON value or object after the closing brace.
- Wrong: {"overview": "..."} then {"technical_stack_analysis": [...], ...}
- Right: one object holding "overview" and all list sections together.
Write in the same language as the user's knowledge notes when they exist, \
otherwise in concise English.
""" % (json.dumps(list(EVIDENCE_LEVELS)),)


def build_prompt(*, context_json: str, status: Dict[str, Any],
                 warnings: List[str] | None = None) -> str:
    """Return the full prompt for one context.

    ``context_json`` is ``ProjectContext.to_json()`` and ``status`` is the
    read status (``completeness``, ``missing_sources``, ``sources``). The
    prompt embeds both verbatim, so it is deterministic for a given read.
    """
    status_block = {
        "completeness": status.get("completeness"),
        "missing_sources": list(status.get("missing_sources") or []),
        "sources": dict(status.get("sources") or {}),
        "warnings": list(warnings or []),
    }
    return (
        f"{_INSTRUCTIONS}\n"
        f"<project_context_format>ProjectContext schema {status.get('schema_version') or '1.0'}</project_context_format>\n"
        f"<project_context>\n{context_json}\n</project_context>\n"
        "<context_status>\n"
        f"{json.dumps(status_block, ensure_ascii=False, sort_keys=True)}\n"
        "</context_status>\n"
    )


__all__ = [
    "EVIDENCE_LEVELS",
    "PROMPT_SECTIONS",
    "PROMPT_VERSION",
    "REQUIRED_SECTIONS",
    "build_prompt",
]
