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
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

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
        if parsed.object_count > 1:
            # Counts and key names only, never the answer text.
            logger.warning(
                "Project understanding answer was split over %d JSON "
                "objects and merged: %s", parsed.object_count,
                "; ".join(parsed.merge_notes))
        return self._assemble(read, parsed, result, options, prompt=prompt,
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
                  *, prompt: str, prompt_chars: int
                  ) -> ProjectUnderstandingResult:
        context = read.context
        check = CitationCheck(context, prompt=prompt)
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

    A ``detected`` claim is checked against the *kind* of fact it cites,
    not just against a flat list of strings (evidence grading):

    * content facts — the tool labels the adapters extracted by reading a
      manifest's content, and the structured facts (framework, language,
      version, package manager) the adapter's own analysis produced — meet
      a claim that names them;
    * file facts — an evidence path, a manifest or entry file, the scan
      summary, the Git fields — prove that something was identified or that
      a file exists. They meet a claim only when the claim does not name a
      content fact (see :func:`_content_claims`): "the project has a
      pyproject.toml" needs no manifest content, "urp is used" does;
    * a listed fact earns ``detected`` when it meets the claim, *and* is
      delivered in the prompt when the claim names a content fact: a
      framework label removed by the budget trim cannot prove that the
      framework is used, and a tool label is always content-derived, so
      citing one that the prompt no longer carries proves nothing.

    A ``knowledge`` claim must rest on at least one stored knowledge entry —
    either by entry title in ``basis`` or by quoting a stored title or
    knowledge type in its text. Claims that fail are demoted to ``inferred``
    (the model still said it, but nothing verifies it); ``unknown`` claims
    stay ``unknown`` and keep no basis.
    """

    #: Structured keys that count as content facts when the claim names them.
    _CONTENT_KEYS = ("framework", "language", "version", "package_manager")

    def __init__(self, context: ProjectContext, *, prompt: str = ""
                 ) -> None:
        # ``None``: the prompt cannot be read, so the stored values are the
        # only account of what the model saw. A dict: exactly what the
        # prompt carried — an entry it lacks was not delivered, and no
        # stored tool or content field may stand in for it.
        delivered = _delivered_stack_entries(prompt)
        self._context_data = _delivered_context(prompt)
        tools: List[str] = []
        structured: List[str] = []
        tool_labels: List[str] = []
        delivered_tools: List[str] = []
        delivered_content: List[str] = []
        for index, stack in enumerate(context.technical_stack):
            tool_labels.extend(stack.tools)
            entry = None if delivered is None else delivered.get(index)
            if entry is not None:
                values = {key: entry.get(key) for key in
                          ("name", "tools") + self._CONTENT_KEYS}
            else:
                # The stack's name is structure, not content: the prompt
                # carried it (or nothing is known). Tools and the content
                # fields were not delivered, so they contribute nothing.
                values = {"name": stack.name}
                if delivered is None:
                    values.update({key: getattr(stack, key, None)
                                   for key in self._CONTENT_KEYS})
                else:
                    values["tools"] = ()
            structured.extend(_labels(values["name"]))
            delivered_tools.extend(values.get("tools") or [])
            for key in self._CONTENT_KEYS:
                delivered_content.extend(_labels(values.get(key)))
        self._structured = _clean_facts(structured)
        self._delivered_tools = _clean_facts(delivered_tools)
        self._delivered_content = _clean_facts(delivered_content)
        self._all_labels = [label.lower() for label in self._structured]
        # Every stack name, before file and directory facts join the list.
        self._stack_labels = list(self._all_labels)
        file_facts: List[str] = []
        for stack in context.technical_stack:
            file_facts.extend(stack.evidence)
        # A file the prompt carried is a file fact; with a readable prompt
        # an evidence path the trim removed proves nothing. The evidence
        # file names go to their own list: a file a stack entry cites says
        # the file exists, not that it declares that entry's tools.
        # An evidence file stands for the entry's delivered facts only while
        # the tools it yielded were delivered with it: a budget trim that
        # drops the tool list leaves the path with nothing it could show.
        self._evidence_files: List[str] = []
        if self._context_data is not None:
            for entry in (self._context_data.get("technical_stack") or []):
                if isinstance(entry, dict) and entry.get("tools"):
                    evidence = entry.get("evidence")
                    if isinstance(evidence, list):
                        self._evidence_files.extend(
                            value for value in evidence
                            if isinstance(value, str))
        file_facts.extend(self._evidence_files)
        file_facts.extend(context.structure.manifest_files)
        file_facts.extend(context.structure.entry_files)
        if context.structure.available:
            file_facts.append("structure")
        if context.git.present:
            file_facts.extend(["git", context.git.branch, context.git.upstream])
        self._files = _clean_facts(file_facts)
        # The directory listings the stored scan carries (the profile
        # summary's directory tree), so a claim about a listing can cite
        # one. They are facts in their own right, not file content.
        self._listings = _tree_entries(
            getattr(getattr(context, "profile", None),
                    "structure_summary", None))
        # The listings the prompt carried are what a citation can prove. A
        # summary the trim compacted or dropped is still stored, and its
        # listing proves nothing the model did not see: with a readable
        # prompt, only its own tree counts (``None``: unreadable, so the
        # stored tree is the only account of what was seen).
        if self._context_data is not None:
            self._listings = _tree_entries(
                (self._context_data.get("profile") or {}).get(
                    "structure_summary")
                if isinstance(self._context_data.get("profile"), dict)
                else None)
        # The names a delivery listing answers to: "ROOT dirs: Assets,
        # Plugins" is cited by the files it lists and by the directories
        # it shows, and by nothing else (a stack name that is also a
        # directory does not turn a listing into a name match).
        self._listed_names: List[str] = []
        for name, listing in self._listings.items():
            self._listed_names.extend(listing["files"])
            self._listed_names.extend(f"{name}/{item}"
                                      for item in listing["files"])
            self._listed_names.extend(listing["dirs"])
            if "/" in name:
                self._listed_names.append(name.rsplit("/", 1)[1])
        self._listed_names.append("root dirs")
        self._listed_names.append("root files")
        self._depth = {name: name.count("/") + (name != "root")
                       for name in self._listings}
        # The content facts as labelled: version / language / package
        # manager spelled out ("2022.3.55f1c1", "c#", "unity", "package",
        # "manager"), so a cited label meets them like any other name.
        # A listing shows which files exist, not what they declare: the
        # listing showed the files, so a claim naming one cites real
        # evidence, while a tool's content ("URP") another stack entry
        # declares is proven only by a delivered fact, never by a file the
        # listing happens to name.
        self._listed_files = _clean_facts(
            [name for listing in self._listings.values()
             for name in listing["files"]])
        file_facts.extend(self._listed_files)
        # A listed directory is a fact too: the listing showed it, so a
        # layout claim naming it cites real evidence (a listing filed under
        # that directory proves every directory that leads to it).
        for name in self._listings:
            for part in name.split("/"):
                if part and part != "root" and part not in file_facts:
                    file_facts.append(part)
        self._files = _clean_facts(file_facts)
        self._evidence_files = _clean_facts(self._evidence_files)
        content = [label for label in structured if label.lower()
                   not in self._files]
        # Every content fact the context carries (cited by label, so it is
        # recognised whether or not the prompt carried it), every such fact
        # the prompt actually carried, and the words that name a declaration.
        self._known = _clean_facts(tool_labels + structured + delivered_content)
        self._content = _clean_facts(structured + delivered_content)
        # The names a structured fact also answers to ("Unity Package
        # Manager" for unity-package-manager), so a cited variant meets it.
        self._content += _clean_facts(
            [name for fact in structured + delivered_content
             for name in _labels(fact)])
        # A tool label the context carries is a fact; a tool label it does
        # not carry is still content the claim names — "URP is used" with
        # no URP in the context cannot be proven by a file path. The tool
        # vocabulary is fixed, so every known technology word is a claim.
        self._content_claims = _content_claims(
            list(_KNOWN_CONTENT_WORDS) + tool_labels + delivered_content)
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
        text = f"{raw.get('text') or ''} {raw.get('name') or ''}".lower()
        # What the claim says on its own, and what it says about content:
        # mentioning a file is not mentioning its content.
        plain = text
        # A tool label is content, not structure ("URP", the project's
        # stack name, is not). A claim naming one ("URP usage is
        # corroborated by <file>") states what that file shows, and a file's
        # existence never proves its content, whichever rule below the
        # citation reaches.
        tool_claims = [claim for claim in self._content_claims
                       if isinstance(claim, str)
                       and claim in _TOOL_LABELS
                       and _mentions(claim.lower(), plain)]
        # A claim naming a tool label is content: a file proves it only when
        # the file is evidence a stack entry yielded that tool from (a mere
        # listing names the file, it does not show what it declares).
        cites_evidence = any(_names(cited.lower(), self._evidence_files)
                             for cited in raw["basis"])
        text = _strip_file_names(text, self._files)
        text = _strip_stack_names(text, self._all_labels)
        # The words a path is spelled with named the path, not its
        # content: "standard layout: Assets, Packages" names the
        # ``Packages`` directory the context lists, not what
        # ``Packages/manifest.json`` declares. Every component of every
        # known path is dropped, as a whole word.
        for segment in {segment.lower() for stored in self._files
                        for segment in stored.replace("\\", "/").split("/")}:
            if len(segment) >= 3:
                text = re.sub(r"(?<![a-z0-9])" + re.escape(segment)
                              + r"(?![a-z0-9])", " ", text)
        # The content a claim names, split into the facts it names and the
        # declaration words ("packages", "manifest") it uses. The claim text
        # is lowercased, so the claims are too.
        named = [str(claim).lower() for claim in self._content_claims
                 if isinstance(claim, str) and _mentions(claim.lower(), text)]
        # Every fact the claim names, tool labels included: "Uses Python."
        # names the language, "Unity tooling includes URP" names the tool.
        known_claims = set(_labels_of(self._known))
        named_facts = [claim for claim in named if claim in known_claims]
        # The technologies the claim names — the manifest content it says
        # it read. The stack's own name ("Unity tooling includes URP") is
        # not one of them: the claim is about the tools.
        named_content = [claim for claim in named
                         if claim in _DECLARATION_WORDS
                         or (claim in _KNOWN_CONTENT_WORDS
                             and claim not in self._all_labels)]
        technologies = [claim for claim in named_content
                        if claim in _KNOWN_CONTENT_WORDS]
        # "Uses Python." is a claim about Python only when it says so; the
        # word inside "pyproject.toml" does not count.
        named_content = [claim for claim in named_content
                         if claim not in _KNOWN_CONTENT_WORDS
                         or _mentions(claim, plain)]
        # "The project uses X." states a technology is in use; a cited
        # technology outside the claimed layout is doubt enough that a
        # listing cannot prove the claim (see the listing rule below).
        # A tool label is content even without a verb: "Unity tooling
        # includes URP" names URP as in use ("The project uses X" and
        # "tooling includes X" are the answer style's two spellings of the
        # same claim).
        claims_use = any(_mentions(verb, plain) for verb in _USE_VERBS)
        claims_use = claims_use or any(
            claim in self._all_labels for claim in named)
        # "Uses web." states its stack is in use — that is a use claim, not
        # a claim that manifest content was read.
        stack_use = claims_use and bool(self._all_labels) and any(
            _mentions(label, plain) for label in self._all_labels)
        # A human spelling ("textmesh pro") names the stored label
        # ("textmeshpro") for the purpose of citing it.
        stored_of = {human: stored for stored, human in _HUMAN_LABELS.items()}
        named_stored = {stored_of.get(claim, claim) for claim in named_facts}
        # Every fact the prompt actually carried, by every name it answers
        # to: "Unity Package Manager" delivered is "unity-package-manager".
        delivered = set(_labels_of(self._delivered_tools
                                   + self._delivered_content))
        # Every fact the stored scan carries (before any budget trim).
        stored = set(_labels_of(self._known)) | set(self._all_labels)
        # A claim naming a known fact the prompt did not deliver ("React is
        # used" with only pyproject.toml in the prompt) does not pass on an
        # empty named list: the claim states a fact the model did not see.
        # A claim that only states its stack is in use ("Uses web.") names
        # the stack the context carries; the name is not manifest content.
        prose = re.sub(r"(?<![a-z0-9])" + r"(?:"
                       + "|".join(re.escape(verb)
                                  for verb in sorted(_USE_VERBS,
                                                     key=len,
                                                     reverse=True))
                       + r")(?![a-z0-9])", " ", plain)
        if self._all_labels and raw["basis"]:
            for label in sorted(self._all_labels, key=len, reverse=True):
                prose = re.sub(r"(?<![a-z0-9])" + re.escape(label)
                               + r"(?![a-z0-9])", " ", prose)
        # A stack name the stored facts carry ("React" in a React stack) is
        # not evidence that the technology's content was read. The prompt
        # carries the context verbatim, so a stored name the prompt lacks
        # was not delivered: a claim naming it is unproven, exactly as an
        # undelivered tool label is. (While the prompt cannot be read the
        # stored account is all there is, and the text has to decide.)
        unreadable = self._context_data is None
        if unreadable:
            for fact_name in list(stored):
                if len(fact_name) < 4:
                    continue
                prose = re.sub(r"(?<![a-z0-9])" + re.escape(fact_name)
                               + r"(?![a-z0-9])", " ", prose)
        unproven_names = [
            claim for claim in technologies
            if claim in known_claims
            and not any(_mentions(label, claim) for label in delivered)
            and (not unreadable or not _mentions(claim, prose))]
        # A claim that says a technology was NOT captured ("No URP was
        # captured") is about what the scan saw of that technology.
        absent = any(negation in text for negation in _NEGATIONS)
        # A name the stored scan carries and the prompt delivered — even
        # when the claim calls it a package ("Unity package manager")
        # rather than the tool name — is proven: the model read it in the
        # context and cites the file for it. A name the context carries
        # but the trim removed ("URP" with the tool lists trimmed), or does
        # not carry at all ("URP" with tools=("ugui",)), is never proven.
        proven_names = {claim for claim in named_stored
                        if claim in stored and claim in delivered}
        # The content words the claim names that only the stored scan
        # carries. The prompt carries the context verbatim, so the fact
        # is delivered exactly when the text the claim is about is in it.
        # A technology no stored fact carries is left to ``_uncarried``.
        unproven_content = [
            claim for claim in technologies
            if claim in stored and _mentions(claim, plain)
            and not any(_mentions(claim, label) for label in delivered)]
        # The cited listing an earlier basis entry named ("ROOT dirs:
        # Assets, Packages"): it proves only the layout it lists. The answer
        # style adds its own summary claim ("The project follows a standard
        # Unity layout: ..."), normally listed as a technical_stack fact,
        # and that claim stands only when this layout was cited.
        layout = False
        for cited in raw["basis"]:
            fact = cited.lower()
            if _names(fact, self._delivered_tools):
                return True
            if _names(fact, self._delivered_content):
                return True
            # The cited listing proves only the layout it lists. The answer
            # style adds its own summary claim ("The project follows a
            # standard Unity layout: ..."), normally a technical_stack fact;
            # it stands only when another basis entry cited this layout.
            if _listing_cited(fact, self._listings, plain, technologies,
                              known_claims):
                layout = True
            # The answer style is a field citation ("git.modified = 25"):
            # the section and field must be in the context the prompt
            # carried, and a stated value must be the delivered one.
            if _field_matches(fact, self._context_data):
                return True
            if named_facts:
                # The cited fact is what the claim names: a tool label the
                # manifest content yielded ("urp"), or a structured fact
                # ("python", "2022.3.55f1c1"). A path proves neither, and
                # one unproven name is enough to refuse the claim, so the
                # remaining basis entries are not consulted. A tool label
                # is content: citing it proves the claim only when the
                # prompt delivered it — a label the budget trim removed, or
                # one the prompt never carried, proves nothing.
                if _names(fact, self._structured):
                    return True
                if _names(fact, named_facts) or _names(fact, named_stored):
                    if named_stored <= proven_names:
                        return True
                    continue
                # A cited fact that is not the name refuses the claim. A
                # file or a listed directory falls through to the rules
                # below, and a later basis entry may still name the fact.
                if not (_names(fact, self._files)
                        or _names(fact, self._listed_names)):
                    return False
            if _names(fact, self._content) and not [
                    claim for claim in tool_claims
                    if claim not in proven_names]:
                return True
            if _names(fact, self._structured):
                return True
            # A listing the context carries ("ROOT dirs: Assets, Packages,
            # ProjectSettings, UserSettings") proves what it lists — the
            # directories and files it names — and nothing about their
            # contents or about how complete the scan was. A content claim
            # ("uses X", "depends on X", "the manifest declares X") must
            # name what the listing itself lists: naming a directory does
            # not name what is inside it. A file the claim names must
            # appear in a listed directory's ``files``: a directory's
            # existence proves no file inside it.
            if (_listing_cited(fact, self._listings, plain, technologies,
                              known_claims)
                    and not claims_use
                    and (not named_content
                         or all(claim in _STRUCTURAL_WORDS
                                or claim in _STRUCTURE_NAMES
                                or claim in self._all_labels
                                for claim in named_content))
                    and self._layout_files_permit(fact, plain, named)):
                return True
            if ":" in fact and fact.partition(":")[0].strip() in (
                    "root", "root dirs", "root files"):
                continue
            # A file proves a claim about the file itself ("No package
            # content was captured"), a claim naming only content the scan
            # proved (the cited manifest file itself, tools extracted from
            # it), or a claim about the layout (see ``_files_permit``).
            # A tool or technology the claim names or states is used is
            # refused. A claim of ABSENCE ("no package content was
            # captured") is about what the scan saw, and the scan DID see
            # this file and read nothing in it — that is what the context
            # carries — so it passes when no tool the claim calls captured
            # was actually read.
            if (_names(fact, self._files)
                    and not [claim for claim in named if claim in _TOOL_WORDS]
                    # A file a stack entry cites shows the file exists; it
                    # does not prove the content facts that entry declares
                    # ("this file shows URP") — only a delivered fact does.
                    # A claim about the file itself ("no package content
                    # was captured") names no content fact and passes.
                    and (not _names(fact, self._evidence_files)
                         or not [claim for claim in named
                                 if claim not in _STRUCTURAL_WORDS
                                 and claim not in self._all_labels])
                    # A tool label the claim names is content the cited
                    # file would have to show. A delivered label may be
                    # corroborated only by the evidence file its entry
                    # yielded it from; a listing that merely names a file
                    # shows no content.
                    and (not tool_claims
                         or (cites_evidence
                             and not [claim for claim in tool_claims
                                      if claim not in proven_names]))
                    and (not claims_use or stack_use)
                    and not unproven_names
                    and not _uncarried(technologies, known_claims)
                    and named_stored <= proven_names
                    and not unproven_content
                    and (not named_content
                         or (claims_use and named)
                         or (absent and _manifest_unread(technologies,
                                                         named_stored,
                                                         proven_names))
                         or _files_permit(plain, named, self._listings))):
                return True
        # A file that did not prove the names above still proves a claim
        # that only names facts the context carries ("Uses Python.") when
        # every name it states was delivered — the model read the fact in
        # the context and cites the file for it. A technology the context
        # lacks ("URP" with tools=()) stays unproven. The same holds for a
        # tool label the claim names: a cited file proves its existence,
        # not that it shows the tool.
        return (bool(named_stored) and not absent
                and not _uncarried(technologies, known_claims)
                and named_stored <= proven_names
                and not unproven_content
                and (not tool_claims
                     or (cites_evidence
                         and not [claim for claim in tool_claims
                                  if claim not in proven_names])))

    def _layout_files_permit(self, fact: str, claim: str,
                             named: List[str]) -> bool:
        """True when the cited listing shows what a layout claim states.

        A directory the claim names must be one the listing shows, and a
        directory the claim puts somewhere ("Plugins under Assets") must
        really sit there. A file the claim names bare ("DFHMI03.sln in the
        root") must be in the cited listing's ``files``; a file the claim
        gives a path for ("Assets/Scenes/A.unity") must appear in exactly
        that directory's listing — being listed elsewhere proves a
        different fact. A claim naming no file proves nothing from a files
        listing.
        """
        kind, _, rest = fact.partition(":")
        cited_names = {part.strip() for part in rest.split(",")
                       if part.strip()}
        if "files" in kind:
            listed = set()
            for listing in self._listings.values():
                listed.update(listing["files"])
            return all(_files_listed([name], list(listed))
                       for name in _claim_files(claim))
        listed = set()
        for name, listing in self._listings.items():
            listed.update(listing["dirs"])
            listed.update(listing["files"])
        for token in re.findall(r"[a-z0-9_.-]+", claim):
            if token in self._listings:
                # A token spelled like a directory is its own word
                # ("plugins"), not half of a longer path.
                continue
            # A chain of directories ("Assets/Plugins", "under
            # Assets/Scenes") must be listed, each step under the one
            # before it.
            for match in re.finditer(
                    r"(?<![a-z0-9_.-/])((?:[a-z0-9_.-]+/)+[a-z0-9_.-]+)"
                    r"(?![a-z0-9_.-])", claim):
                parent, _, child = match.group(1).rpartition("/")
                if child in _CLAIM_PATH_WORDS or parent in _CLAIM_PATH_WORDS:
                    continue
                if parent not in self._listings:
                    return False
                if child not in self._listings[parent]["dirs"] and \
                        child not in self._listings[parent]["files"]:
                    return False
        # A directory the claim names with another listed directory as its
        # home ("Plugins inside Assets") must appear in that listing.
        for match in re.finditer(
                r"([a-z0-9_. -]+)\s+(?:inside|under|in|within)\s+"
                r"([a-z0-9_.-]+)", claim):
            parent = match.group(2).strip().rstrip(".")
            if parent not in self._listings:
                continue
            # "Plugins inside Assets": the subject is the first word of the
            # phrase that is itself a listed directory; "a plugins
            # directory inside Assets" states that directory.
            for word in match.group(1).split():
                word = word.strip(".")
                if word in self._listings:
                    return word in self._listings[parent]["dirs"]
            noun = [word for word in match.group(1).split()
                    if word.strip(".") not in _CLAIM_PATH_WORDS]
            # "Plugins inside Assets" (npm-style layout): a name no listing
            # mentions cannot be proved to sit inside the parent.
            return not noun or _mentions(noun[-1].strip("."), parent)
        # Every file the claim names, by path or bare name, must be shown.
        # A path claim is checked against the listing of exactly that
        # directory; a bare name is checked against the directory level
        # that holds it (a file the claim puts inside a listed
        # subdirectory must be in that subdirectory's listing, not in the
        # directory above it).
        path_re = (r"(?<![a-z0-9_/.-])((?:[a-z0-9_. -]+/)+"
                   r"([a-z0-9_-]+(?:\.[a-z0-9_-]+)*?\.[a-z]{2,8}))"
                   r"(?![a-z0-9])")
        paths = re.findall(path_re, claim)
        path_names = {path[1] for path in paths}
        bare = [name for name in _claim_files(claim)
                if name not in path_names]
        listed: Dict[Tuple[str, int], List[str]] = {}
        for name, listing in self._listings.items():
            key = (name, self._depth[name])
            listed.setdefault(key, []).extend(
                listing["files"] + [f"{name}/{item}"
                                    for item in listing["files"]]
                + listing["dirs"] + [f"{name}/{item}"
                                     for item in listing["dirs"]])
        for path in paths:
            target = path[0]
            target = re.sub(r"^(?:inside|under|in|within|at)\s+", "", target)
            target = target.rstrip(".")
            parts = [part.strip() for part in target.split("/")]
            directory = "/".join(parts[:-1])
            if directory == "root":
                directory = "root"
            if directory not in self._listings:
                return False
            if path[1] not in listed.get((directory, self._depth[directory]),
                                         []):
                return False
        for name in bare:
            holders = [directory for (directory, _depth_) in listed
                       if name in listed[(directory, _depth_)]]
            if not holders:
                return False
            if "root" in holders:
                continue
            # The file sits at the shallowest directory level that shows
            # it; a claim that also names a directory must have that
            # directory among the file's holders.
            level = min(self._depth[directory] for directory in holders)
            depth = min(self._depth[directory] for directory in holders)
            mentioned = [directory for directory in holders
                         if _mentions(directory, claim)]
            if not mentioned:
                return False
            if depth != level:
                return False
        return True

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
#: Content-claim hints that are not tool labels: a claim naming one of them
#: is about what a manifest declares, and a file path alone cannot prove it.
_FILE_DEPENDENT_HINTS = (
    "depends on", "dependenc", "declared", "declares", "packages",
    "manifest", "is used", "are used",
)

#: Verb forms that state a technology is in use ("The project uses X").
#: They name content by themselves, whatever the technology is called.
_USE_VERBS = ("use", "uses", "used", "using", "adopts", "ships",
              "relies on", "built on")

#: Hints that only say how something was found; they name no content.
_DECLARATION_WORDS = frozenset({"is used", "are used"})

#: A claim naming a tool as used ("URP and Cinemachine are used", "The
#: project uses Amplify Shader Editor") asserts usage, which no file and no
#: directory proves. "Unity tooling includes URP" is about what the scan
#: found; whether the layout lists URP is then checked there.
_TOOL_WORDS = frozenset({"urp", "cinemachine", "timeline", "textmesh pro",
                         "ugui", "physics"})

#: Words that name a project's layout rather than its contents: "A standard
#: layout: Assets, Packages" is about directories, so a listing proves it.
_STRUCTURAL_WORDS = frozenset({"package", "packages", "declared", "declares",
                               "manifest"})

#: Technologies that name a project's structure rather than its content:
#: "A standard layout: Assets, Packages" names Unity's directory layout.
#: A listing can prove such a claim; any other technology ("URP", named
#: with directories alone) cannot be proven by directories.
_STRUCTURE_NAMES = frozenset(
    {"unity", "package", "packages", "vendor", "dependencies", "shared"})

#: Words around a directory path that describe the claim, not a directory
#: ("Plugins under Assets", "inside", "in", "the", "a").
_CLAIM_PATH_WORDS = frozenset({
    "inside", "under", "in", "within", "at", "on", "of", "the", "a", "an",
    "root", "directory", "folder", "dirs", "dir", "files", "file", "and",
    "with", "keeps", "has", "contains", "project", "layout", "standard"})

#: Field qualifiers the answer style uses before an equals sign
#: ("git.modified = 25", "structure.truncated = true"). The section names
#: come from the context itself, so a qualifier outside them is invented.
_FIELD_SECTIONS = frozenset({
    "git", "structure", "knowledge", "context_status", "profile"})

#: Negations that turn a content claim into a statement about absence.
_NEGATIONS = ("no ", "not ", "cannot ", "none", "failed", "missing",
              "unavailable", "empty")

#: Technology words that name manifest content even when the context does
#: not carry them: a claim naming one of these is about what a manifest
#: declares, which a file path cannot prove.
_KNOWN_CONTENT_WORDS = (
    "urp", "cinemachine", "timeline", "textmesh pro", "ugui", "physics",
    "unity", "fastapi", "django", "flask", "react", "vue", "angular", "svelte",
    "next.js", "vite", "webpack", "typescript", "javascript", "python",
    "postgresql", "mysql", "sqlalchemy", "uvicorn", "sqlite", "redis",
)


#: The known technology words that are tool names rather than languages or
#: frameworks. A claim naming one ("URP usage is corroborated by <file>")
#: is about what the file shows: its existence proves no content.
_TOOL_LABELS = (
    "urp", "cinemachine", "timeline", "textmesh pro", "ugui", "physics",
)


def _clean_facts(values: List[str]) -> List[str]:
    return [value.lower() for value in values
            if isinstance(value, str) and value.strip()]


def _labels(value: Any) -> List[str]:
    """A structured value and, for compound labels, its parts.

    ``package_manager="unity-package-manager"`` also answers to "Unity
    Package Manager"; ``framework="Next.js"`` to "Next" and "Next.js".
    Short fragments (below four characters) are dropped so they cannot
    match everything.
    """
    if not isinstance(value, str) or not value.strip():
        return []
    text = value.strip()
    parts = [text]
    for separator in ("-", "_", " "):
        parts.extend(text.replace(separator, " ").split())
    result = [text]
    for part in parts:
        normalised = part.strip()
        if normalised.endswith("js") and "." not in normalised:
            normalised = f"{normalised}.js"
        if len(normalised.strip(".")) >= 4 and normalised not in result:
            result.append(normalised)
    return result


#: One Latin word character: what continues a hint on either side. Every
#: caller lowercases its text, so "a-z" covers the Latin half. CJK text is
#: a word break for a Latin hint: Chinese prose writes "使用URP渲染" with no
#: separators, and since CJK characters are not in this class the boundary
#: already stops at them. The class deliberately stays Latin-only: a CJK
#: range in a look-behind makes ``re`` fail to match an occurrence preceded
#: by a CJK character on this Python build, which would silently hide every
#: CJK-adjacent hint instead of recognising it.
_LATIN = "a-z0-9"

#: A digit before "." or "." before a digit is a decimal number
#: ("unity.1"), not a word: a version such as "2022.3.55f1c1" matches as
#: itself even when a claim writes it against Chinese text.
_DECIMAL_LEFT = r"(?<![0-9][.,])"
_DECIMAL_RIGHT = r"(?![.,][0-9])"


def _mentions(hint: str, text: str) -> bool:
    """True when ``hint`` appears in ``text`` as a whole word or phrase.

    The hint may be Latin ("urp") inside Chinese prose ("使用URP渲染"):
    CJK characters are word breaks for a Latin hint. Versions
    ("2022.3.55f1c1") still match as themselves; a hint inside a longer
    Latin word ("corrupted") or a decimal run ("unity.1") does not.
    Callers pass lowercased text.
    """
    pattern = (r"(?<![a-z0-9])" + _DECIMAL_LEFT
               + re.escape(hint)
               + r"(?![a-z0-9])" + _DECIMAL_RIGHT)
    return re.search(pattern, text) is not None


def _strip_file_names(text: str, files: List[str]) -> str:
    """Drop file paths from a claim's text.

    Mentioning a file does not make a claim be about its content: "No
    package manifest content was captured" stays a statement about the
    file when its text names ``Packages/manifest.json`` only as the file.
    """
    for stored in files:
        name = stored.replace("\\", "/")
        if len(name) >= 4 and name in text:
            # A path written against Chinese text ("查看Packages/"
            # "manifest.json目录") still names the path: CJK characters are
            # not Latin word characters, so the boundary stops at them.
            text = re.sub(r"(?<![a-z0-9])" + re.escape(name)
                          + r"(?![a-z0-9])", " ", text)
    return text


def _strip_stack_names(text: str, labels: List[str]) -> str:
    """Drop stack names from a claim's text.

    "No Unity tooling was captured" is a statement about what the scanner
    saw, not a conclusion that Unity is used; without this, the stack's
    own name would make every such claim look content-dependent.
    """
    for label in sorted(set(labels), key=len, reverse=True):
        if len(label) >= 5 and any(character in label
                                   for character in "./\\"):
            continue
        if len(label) >= 5:
            text = re.sub(r"(?<![a-z0-9])" + re.escape(label)
                          + r"(?![a-z0-9])", " ", text)
    return text


def _labels_of(facts: List[str]) -> List[str]:
    """Every fact and every label it answers to, lowercased."""
    result: List[str] = []
    for fact in facts:
        result.append(fact.lower())
        result.extend(_labels(fact))
    return [value.lower() for value in result]


def _names(fact: str, facts: List[str]) -> bool:
    """Exact name match after case folding.

    A stored path is named by its full text or by its trailing segment;
    "pyproject.toml" names ``pyproject.toml``, a version names itself, and
    a label names itself. Partial words and invented qualifiers do not
    match: "requirements.txt (missing)" names nothing.
    """
    return any(fact == stored.lower()
               or fact.endswith("/" + stored.lower())
               or fact.endswith("\\" + stored.lower()) for stored in facts)


def _uncarried(technologies: List[str], known: set) -> bool:
    """True when the claim names a technology no context fact carries.

    "URP and Cinemachine" with tools=("ugui",) names content the scan
    never found; "Uses Python." names the language the scan detected.
    """
    return any(technology not in known for technology in technologies)


def _listed(fact: str, named: List[str], files: List[str]) -> bool:
    """True when every content word the claim names is in the cited fact.

    "A standard Unity layout: Assets, Packages, ProjectSettings" names the
    ``Packages`` directory, and the cited ``ROOT dirs: [... Packages ...]``
    fact lists that directory: the claim is about the listing, not about
    what the manifest inside it declares. A claim that names nothing (a
    plugin, a file, a technology the vocabulary does not know) says nothing
    a file fact could prove, so it does not pass on silence.
    """
    if not named:
        return False
    return all(_mentions(name, fact) for name in named)


def _tree_entries(value: Any) -> Dict[str, Dict[str, List[str]]]:
    """Every directory's listing inside a stored scan summary.

    Maps ``directory → {"dirs": [...], "files": [...]}`` (both lowercased).
    The two lists are kept apart: "ROOT dirs: Assets" and "ROOT files:
    README.md" are different facts, and a file proves nothing about the
    directory it sits in, nor the other way round. A listing keyed
    ``Assets/Scenes`` is a directory's own listing only when nothing inside
    that entry describes a deeper directory: a directory whose children are
    listed separately has no listing of its own here, so a file is proved
    by the listing that shows it, not by its ancestor.
    """
    entries: Dict[str, Dict[str, List[str]]] = {}
    if isinstance(value, dict):
        for name, entry in value.items():
            if isinstance(entry, dict):
                dirs = entry.get("dirs")
                files = entry.get("files")
                nested = [item for item in entry.values()
                          if isinstance(item, dict)]
                if nested:
                    entries.update(_tree_entries(entry))
                    continue
                if isinstance(dirs, list) or isinstance(files, list):
                    entries[str(name).lower()] = {
                        "dirs": [str(item).lower() for item in dirs
                                 if isinstance(item, str)]
                        if isinstance(dirs, list) else [],
                        "files": [str(item).lower() for item in files
                                  if isinstance(item, str)]
                        if isinstance(files, list) else []}
                entries.update(_tree_entries(entry))
    return entries


def _tree_dirs(value: Any) -> List[List[str]]:
    """Every directory listing inside a stored scan summary (names only)."""
    return [listing["dirs"] for listing in _tree_entries(value).values()]


#: Text that looks like a file name ("DrivingDemo.unity", "manifest.json"):
#: a dot, then an extension of letters long enough to name a format. Version
#: strings ("1.2.3", "0.55f1") carry no letters in their extension, so they
#: are not file names. The path prefix ("Assets/Scenes/") is left out, and
#: a letter or digit inside the name (not a dot) keeps it whole, so the
#: extension half of "desktopcombine.unity" does not match by itself.
_FILE_TOKEN = re.compile(r"(?<![a-z0-9_.-])([a-z0-9_-]+(?:\.[a-z0-9_-]+)*?\."
                         r"[a-z]{2,8})(?![a-z0-9])(?![`'\"])")


def _files_permit(claim: str, named: List[str], listings,
                  cited: str = "") -> bool:
    """True when the listing a layout claim cites covers what it names.

    "A standard layout: Assets, Packages, with DFHMI03.sln" is a layout the
    listing can prove when it lists those directories and that file. A file
    the claim names must be in a listed directory's ``files`` (a directory's
    existence proves no file inside it), and a tool label the claim names
    ("Unity tooling includes URP") must appear among the listed names. A
    directory the claim uses to say WHERE a cited file sits ("Assets.x is
    in Assets") must itself be listed in the cited entry.
    """
    wanted = list(named)
    files = _claim_files(claim)
    if files:
        wanted.extend(files)
    if not wanted:
        return False
    listed: List[str] = []
    for name, listing in listings.items():
        listed.extend(listing["dirs"])
        listed.extend(listing["files"])
        listed.extend(f"{name}/{item}" for item in listing["files"])
    for want in wanted:
        if not any(_names(want, [item]) or _mentions(want, item)
                   for item in listed):
            return False
    return True


def _manifest_unread(technologies: List[str], named_stored: set,
                     proven_names: set) -> bool:
    """True when a claim of absence names nothing the prompt delivered.

    "No package content was captured" names no tool (``technologies``
    empty) and cites the manifest path: the file exists in the context and
    its content never reached the prompt. "No URP tooling was captured",
    with URP's tool list delivered, names a tool the prompt carries — the
    context proves the opposite, so the claim is refused.
    """
    return (not technologies
            or not any(claim in proven_names for claim in named_stored)
            or all(claim in _STRUCTURE_NAMES for claim in named_stored))


def _claim_files(text: str) -> List[str]:
    """The file names a claim's text names ("Assets/Scenes/A.unity")."""
    found: List[str] = []
    for match in _FILE_TOKEN.finditer(text):
        token = match.group(1).strip(".")
        if token and token not in found:
            found.append(token)
    return found


def _files_listed(claim_files: List[str], files: List[str]) -> bool:
    """True when every file the claim names is a file the scan names.

    The scan's ``files`` list is the only evidence that a file exists; the
    directory a claim puts it in is the claim's own assertion ("Assets/
    Scenes/A.unity"), so the file must be listed somewhere, by its name or
    by its scanned path. Only the listed names are evidence — a directory
    name ("structures") does not prove "structure.md". A claim naming no
    file proves nothing by silence.
    """
    if not claim_files:
        return False
    named = [name.lower().replace("\\", "/") for name in files
             if "." in name or "/" in name or "\\" in name]
    for claim_file in claim_files:
        if _names(claim_file, named):
            continue
        if not any(entry.endswith("/" + claim_file) for entry in named):
            return False
    return True


#: Claim words that make the claim about scan completeness or contents —
#: a directory listing says which entries exist, never that they were
#: scanned, read or complete.
_COMPLETENESS_WORDS = (
    "fully scanned", "scanned completely", "complete scan",
    "fully scanned,", "read the contents", "every file", "all files",
    "entire tree", "full scan", "completely", "fully", "scanned all",
    "read every", "all of the", "whole tree", "contents of",
)


def _listing_cited(fact: str, listings: Dict[str, Dict[str, List[str]]],
                   claim_text: str, technologies: List[str],
                   known: set) -> bool:
    """True when the cited fact lists every directory it names.

    The answer cites a context listing as "ROOT dirs: Assets, Packages,
    ProjectSettings, UserSettings". Each name after the colon must be in a
    directory listing the scan carries; a directory the scan never listed
    ("ROOT dirs: Dlls") names nothing. A listing proves only what it lists:
    not a file inside a listed directory, not a technology, plugin or
    framework used there, and not that the scan was complete — a claim
    naming any of those cites the wrong kind of fact.
    """
    if ":" not in fact:
        return False
    kind, _, names = fact.partition(":")
    kind = kind.strip()
    wants_files = "files" in kind
    named_items = [part.strip() for part in names.split(",") if part.strip()]
    if not named_items:
        return False
    listed: set = set()
    for listing in listings.values():
        listed.update(listing["files"] if wants_files else listing["dirs"])
    if not all(item in listed for item in named_items):
        return False
    if _uncarried(technologies, known):
        return False
    # A claim about completeness or about reading contents states more than
    # any listing shows.
    if any(word in claim_text for word in _COMPLETENESS_WORDS):
        return False
    return True


#: A human spelling for labels whose stored form is not a word. Every other
#: label is matched as itself.
_HUMAN_LABELS = {
    "textmeshpro": "textmesh pro",
    "input-system": "input system",
    "render-pipelines-core": "render pipelines core",
    "ai-navigation": "ai navigation",
    "xr-management": "xr management",
    "unity-services": "unity services",
    "packages-manifest": "packages manifest",
}


def _content_claims(tools: List[str]) -> List[str]:
    """Text hints that a claim is about manifest content, not file existence.

    Every stored tool label in its human spelling (``textmeshpro`` →
    "textmesh pro"), plus the words that name a declaration. The caller
    matches a hint as a whole word, so "urp" does not fire inside
    "corrupted".
    """
    hints = set(_FILE_DEPENDENT_HINTS)
    for tool in tools:
        label = tool.strip().lower()
        if len(label) >= 2:
            hints.add(_HUMAN_LABELS.get(label, label))
    # A technology use stated verbatim ("The project uses X.") names content
    # even when X is neither a known word nor a stored label. The regular
    # verbs are claims too ("Used by Y"), so their forms are hints as well.
    hints.update(_USE_VERBS)
    return sorted(hints)


def _delivered_context(prompt: str) -> Optional[Dict[str, Any]]:
    """The context JSON exactly as the prompt carried it.

    ``None`` when the prompt carries no readable project context (no prompt,
    no tags, unparseable JSON): nothing at all is known about what the
    model saw. When a dict comes back, it *is* what the model saw — a list
    it lacks was not delivered, which is not the same as "unknown".
    """
    # The opening tag may carry attributes ("<project_context ...>"); the
    # closing tag is what ends the block.
    match = re.search(r"<project_context\b[^>]*>", prompt)
    if match is None:
        return None
    start = match.end()
    end = prompt.find("</project_context>", start)
    if end < 0:
        return None
    try:
        data = json.loads(prompt[start:end].strip())
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    # The prompt states completeness and missing sources in its own block
    # ("<context_status>{...}</context_status>"); a citation into
    # ``context_status.missing_sources`` proves what the prompt said, so the
    # block belongs to the delivered context.
    match = re.search(r"<context_status\b[^>]*>", prompt)
    if match is not None:
        block_end = prompt.find("</context_status>", match.end())
        if block_end >= 0:
            try:
                status = json.loads(prompt[match.end():block_end].strip())
            except ValueError:
                status = None
            if isinstance(status, dict):
                carried = {name: data[name]
                           for name in ("completeness", "missing_sources")
                           if name in data}
                carried.update(status)
                data["context_status"] = carried
    return data


def _delivered_stack_entries(
        prompt: str) -> Optional[Dict[int, Dict[str, Any]]]:
    """The ``technical_stack`` entries exactly as the prompt carried them.

    The prompt embeds ``ProjectContext.to_json()`` verbatim. Reading it back
    tells which structured facts (framework, language, version, package
    manager) and tool labels the model actually saw — a budget-trimmed
    context has none of the trimmed ones.

    ``None`` means the prompt cannot be read at all (no prompt, no tags,
    unparseable JSON, not an object); only then may stored values stand in
    for what was delivered. ``{}`` means the prompt *was* read and carries
    no ``technical_stack`` list: a stack absent from it was not delivered,
    and nothing stored may be re-delivered in its place.
    """
    data = _delivered_context(prompt)
    if data is None:
        return None
    stacks = data.get("technical_stack")
    if not isinstance(stacks, list):
        return {}
    return {index: entry for index, entry in enumerate(stacks)
            if isinstance(entry, dict)}


def _section_lists(section: str) -> Tuple[str, ...]:
    """The fields of one section that hold a list rather than a value."""
    return {"structure": ("entry_files", "manifest_files"),
            "context_status": ("missing_sources", "warnings"),
            "knowledge": ("knowledge",)}.get(section, ())


def _section_values(data: Dict[str, Any], section: str) -> Dict[str, Any]:
    """The fields of one context section, as the prompt carried them.

    ``context_status`` sits inside the top-level ``context_status`` block
    the prompt appends (a section the context itself does not carry has
    none); ``knowledge`` is a list, so "knowledge.architecture" names an
    entry and "knowledge = []" names the list. A section the context does
    not carry yields no fields, so no citation into it can hold.
    """
    if section == "context_status":
        status = data.get("context_status")
        if isinstance(status, dict):
            return status
        carried = {name: data[name] for name in ("knowledge_completeness",)
                   if name in data}
        return carried
    value = data.get(section)
    if section == "knowledge":
        return {"knowledge": value} if isinstance(value, list) else {}
    return value if isinstance(value, dict) else {}


def _field_matches(fact: str, data: Optional[Dict[str, Any]]) -> bool:
    """True when a ``section.field = value`` citation names a delivered fact.

    The section and the field must really be in the context the prompt
    carried, and a stated value must equal the delivered one: "git.modified
    = 25" holds when the snapshot says 25, "git.branch = main" does not when
    the branch is dev, and "structure.directories_scanned = 9999" does not
    when the scan counted 23. A citation naming the field alone
    ("git.is_dirty") is a reference to whatever the context says: a real
    field, any value. ``data`` is ``None`` when the prompt could not be read
    at all; then no field can be checked and none is trusted.
    """
    if data is None:
        return False
    # "knowledge = []" names the list itself: it has no field part, so the
    # section is what stands before "=", and the stated value is what
    # follows it (the section then is its own field name).
    section, dot, rest = fact.partition(".")
    field, equals, stated = rest.partition("=")
    if not dot:
        section, equals, stated = fact.partition("=")
        section, field = section.strip(), section.strip()
    if section not in _FIELD_SECTIONS:
        return False
    field = field.strip()
    values = _section_values(data, section)
    if section == "knowledge":
        entries = values.get("knowledge") or []
        if dot:
            # "knowledge.architecture" names a stored entry of that type:
            # the section must carry one, or the claim says nothing the
            # context has.
            return any(
                isinstance(entry, dict)
                and str(entry.get("knowledge_type") or "").lower()
                == field.lower() for entry in entries)
        # "knowledge = []" states the list is empty: it holds only on an
        # empty list, never on a list with entries.
        return not equals or (not entries and _as_members(stated) == [])
    if field not in values:
        return False
    if not equals:
        return True
    lists = _section_lists(section)
    if field not in lists:
        expected = _as_value(stated)
        return _same_value(expected, values[field])
    # A list field: the cited members must all be in the delivered list, so
    # "manifest_files = []" holds on an empty list and names nothing else.
    members = _as_members(stated)
    actual = values[field]
    if members is None or not isinstance(actual, list):
        return False
    delivered_members = {str(item).lower() for item in actual}
    return all(member.lower() in delivered_members for member in members)


def _as_value(text: str) -> Any:
    try:
        return json.loads(text.strip())
    except ValueError:
        return text.strip()


def _as_members(text: str) -> Optional[List[str]]:
    """The members of a cited list ("[]", "[knowledge]", "[a, b]")."""
    text = text.strip()
    if not (text.startswith("[") and text.endswith("]")):
        return None
    inner = text[1:-1].strip()
    return [part.strip() for part in inner.split(",") if part.strip()]


def _same_value(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected == actual
    return str(expected).strip().lower() == str(actual).strip().lower()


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
