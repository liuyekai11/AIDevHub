"""Application services shared by the GUI pages (GUI-1).

The GUI owns exactly one :class:`AppServices`: it builds the existing
Services and the AI entry point once and hands the same objects to every
page. No business rule lives here — every method is a thin pass-through to
the Service that already implements it, so the GUI can never drift from the
tested backend.

Construction touches nothing external: ``AIService`` only registers the
provider *type* (instances are created lazily by the ProviderManager on
first use) and no network call happens. A missing API key is a normal state
for the GUI, not a startup failure.
"""
from __future__ import annotations

import logging
import os
from typing import Any, List, MutableMapping, Optional

from sqlalchemy.orm import sessionmaker

from ..ai.ai_service import AIService
from ..ai.credential_store import CredentialError
from ..ai.provider_manager import ProviderState
from ..core.config import DATA_DIR, Settings, get_settings
from ..database import database as db
from ..projects.analysis.service import AnalysisService
from ..projects.analysis_advisor.models import AnalysisAdvice
from ..projects.analysis_advisor.service import AnalysisAdvisorService
from ..projects.file_write import ProjectFileWriter, ProjectWriteError
from ..projects.modification.models import (
    ApplyOutcome, CODE_PLAN_NO_DIFF, CODE_PLAN_UNVERIFIED_DIFF,
    ModificationPlan, ModificationRefusal, UndoOutcome,
)
from ..projects.modification.plan import build_plan
from ..projects.assistant import AssistantTurn, ProjectAssistantService
from ..projects.context_reader import ProjectContextReader
from ..projects.service import ProjectContextService, ProjectService
from ..projects.understanding.models import ProjectUnderstandingResult
from ..projects.understanding.service import ProjectUnderstandingService

logger = logging.getLogger(__name__)

#: Providers the GUI expects the AI layer to have registered.
PROVIDER_IDS = ("deepseek",)


class AppServices:
    """One shared set of Services for the GUI."""

    def __init__(self, *, session_factory: Optional[sessionmaker] = None,
                 settings: Optional[Settings] = None,
                 ai_service: Optional[AIService] = None,
                 reader: Optional[ProjectContextReader] = None,
                 environ: Optional[MutableMapping[str, str]] = None,
                 credential_store: Optional[Any] = None) -> None:
        self.settings = settings if settings is not None else get_settings()
        # Read once, when the assembly is built: the pages ask repeatedly.
        self._environ = os.environ if environ is None else environ
        factory = session_factory or db.SessionLocal
        self.project_service = ProjectService(session_factory=factory)
        self.context_service = ProjectContextService(
            session_factory=factory)
        self.reader = reader or ProjectContextReader(session_factory=factory)
        # P1.3: keys saved in the app count only when the app saves them.
        self.save_keys_enabled = str(self._environ.get(
            "AI_SAVE_API_KEY", "1")).strip().lower() not in (
                "", "0", "false", "no", "off")
        if not self.save_keys_enabled:
            self._credential_store = None
        elif credential_store is not None:
            self._credential_store = credential_store
        else:
            from ..ai.credential_store import ProviderCredentialStore

            self._credential_store = ProviderCredentialStore.under(DATA_DIR)
        self._credentials_changed = False
        self.ai_service = ai_service or self._build_ai_service()
        # P1.3: attach the store the manager resolves keys from. Duck-typed:
        # an AI layer without a manager (a page test's stand-in) is left
        # alone, and so is a stand-in manager without ``set_credentials``.
        manager = getattr(self.ai_service, "manager", None)
        set_credentials = getattr(manager, "set_credentials", None)
        if callable(set_credentials):
            try:
                set_credentials(self._credential_store,
                                allow_saved=self.save_keys_enabled)
            except (AttributeError, TypeError):
                # A stand-in that predates the store keeps its own answer.
                pass
        self.understanding_service = ProjectUnderstandingService(
            ai_service=self.ai_service, reader=self.reader)
        self.assistant_service = ProjectAssistantService(
            ai_service=self.ai_service, reader=self.reader)
        # F3-C: the AI advisor over the local analysis. Built lazily per
        # project by ``advise_code`` (it needs the project's own root), so
        # no file access happens at assembly time.
        self.advisor_service = AnalysisAdvisorService(
            ai_service=self.ai_service, reader=self.reader)
        # F4-A: the last write this session made, for "undo last change".
        # Held in memory only (decision 3) and dropped when the app closes.
        self._last_write: Optional[dict] = None
        # F4-B2-B: command plans and execution, built once for the window.
        # The identity/launcher pair is chosen in ``live.build_service``:
        # SystemIdentity where the host can launch, a refusing probe where
        # it cannot — plans then answer ``command_launch_unavailable``.
        self._command_service = None

    # ------------------------------------------------------------------
    def _build_ai_service(self) -> AIService:
        service = AIService(settings=self.settings)
        service.register_default_providers()
        return service

    # ------------------------------------------------------------------
    # AI status (no network, no instantiation)
    # ------------------------------------------------------------------
    @property
    def default_model(self) -> str:
        return self.settings.default_model

    def provider_state(self, provider_id: str) -> ProviderState:
        return self.ai_service.provider_state(provider_id)

    def has_instance(self, provider_id: str) -> bool:
        """Whether the manager already built the instance (cache read only)."""
        manager = self.ai_service.manager
        if not manager.is_registered(provider_id):
            return False
        return manager.has_instance(provider_id)

    def provider_ids(self) -> List[str]:
        return [registration.provider_id
                for registration in
                self.ai_service.manager.list_registrations()] \
            or list(PROVIDER_IDS)

    def available_models(self):
        return self.ai_service.available_models()

    def api_key_configured(self, provider_id: str = "deepseek") -> bool:
        """Whether the provider's key is present — the value is not read."""
        if self.api_key_source(provider_id) == "none":
            return False
        return True

    def api_key_source(self, provider_id: str = "deepseek") -> str:
        """``env`` / ``saved`` / ``none``: where the key comes from."""
        manager = getattr(self.ai_service, "manager", None)
        if manager is None or not manager.is_registered(provider_id):
            return "none"
        status_of = getattr(manager, "api_key_status", None)
        if callable(status_of):
            return status_of(provider_id)
        # A stand-in manager that predates the credential store answers the
        # old way: only the environment counts.
        registration = manager.get_registration(provider_id)
        env_name = getattr(registration, "api_key_env", None)
        if not env_name:
            return "none"
        source = getattr(manager, "_environ", None)
        if not isinstance(source, dict):
            source = self._environ
        return "env" if source.get(env_name) else "none"

    @property
    def credential_store(self):
        """Where keys saved in the app live (``None`` when saving is off)."""
        return self._credential_store

    def save_api_key(self, provider_id: str = "deepseek", api_key: str = ""):
        """Save a key in the app; the next use of the provider picks it up.

        The key is validated by the store and written to its file; the
        provider's cached instance is then refreshed (no instantiation, no
        network here). Returns ``{"provider_id", "changed"}`` — no value.
        """
        store = self.credential_store
        if store is None:
            raise CredentialError("key_saving_disabled",
                                  "saving keys is turned off in this app")
        manager = self.ai_service.manager
        registration = manager.get_registration(provider_id)
        if registration is None:
            raise CredentialError("provider_unknown",
                                  f"provider {provider_id!r} is not registered")
        result = store.save(provider_id, api_key)
        manager.refresh(provider_id)
        self._credentials_changed = True
        self._record_credential("key_saved", provider_id,
                                "changed" if result["changed"] else "same")
        return result

    def clear_api_key(self, provider_id: str = "deepseek") -> bool:
        """Forget the key saved in the app; the provider falls back to env."""
        store = self.credential_store
        if store is None:
            raise CredentialError("key_saving_disabled",
                                  "saving keys is turned off in this app")
        manager = self.ai_service.manager
        if manager.get_registration(provider_id) is None:
            raise CredentialError("provider_unknown",
                                  f"provider {provider_id!r} is not registered")
        removed = store.clear(provider_id)
        manager.refresh(provider_id)
        self._credentials_changed = True
        self._record_credential("key_cleared", provider_id,
                                "removed" if removed else "absent")
        return removed

    @property
    def credentials_changed(self) -> bool:
        """Whether this session saved or cleared a key."""
        return self._credentials_changed

    @staticmethod
    def _record_credential(event: str, provider_id: str, outcome: str) -> None:
        # Never the key itself, never a prefix of it.
        logger.info("provider_credential: event=%s provider=%s outcome=%s",
                    event, provider_id, outcome)

    def check_provider(self, provider_id: str = "deepseek"):
        return self.ai_service.check_provider(provider_id)

    # ------------------------------------------------------------------
    # Command execution (F4-B2-B)
    # ------------------------------------------------------------------
    @property
    def command_service(self):
        """The window's :class:`CommandRunService`, built on first use.

        Built lazily so the GUI's assembly touches no data directory
        until a command page is opened. History is persisted under
        ``data/run_history.json``; plans themselves stay in memory.
        """
        if self._command_service is None:
            from ..projects.command_runs.live import build_service
            self._command_service = build_service(
                project_root_for=self._project_root, data_dir=str(DATA_DIR))
        return self._command_service

    def peek_command_service(self):
        """The window's command service **without building it** (or None)."""
        return self._command_service

    def command_gate(self) -> dict:
        """What this host will do with a command (the status page)."""
        from ..projects.command_runs.live import describe_gate
        return describe_gate()

    def run_history(self, limit: int = 50):
        """Persisted runs of earlier sessions, newest last."""
        from ..projects.command_runs.history import RunHistoryStore
        store = RunHistoryStore(str(DATA_DIR / "run_history.json"))
        return store.load(limit=limit)

    def _project_root(self, project_id: int):
        """The project's own directory for the command layer."""
        try:
            read = self.reader.read(project_id)
        except Exception:            # noqa: BLE001 - no root, no candidates
            logger.exception("command project root lookup failed: %s",
                             project_id)
            return None
        return read.context.project.path

    # ------------------------------------------------------------------
    # Project operations — each is one existing Service call
    # ------------------------------------------------------------------
    def list_projects(self):
        return self.project_service.list_projects()

    def add_project(self, path: str, name: Optional[str] = None):
        return self.project_service.register_project(path, name=name)

    def scan_project(self, project_id: int):
        return self.context_service.scan_project(project_id)

    def list_scan_runs(self, project_id: int):
        return self.context_service.list_scan_runs(project_id)

    def detect_stack(self, project_id: int):
        return self.context_service.detect_stack(project_id)

    def refresh_git(self, project_id: int):
        return self.context_service.refresh_git(project_id)

    def get_profile(self, project_id: int):
        """The stored profile, or ``None`` when the project has none.

        The scanner owns ``structure_summary`` / ``meta``; ``detected_stack``
        is written by stack detection. The GUI only displays all three and
        never writes them.
        """
        return self.context_service.get_profile(project_id)

    # User knowledge: written only through these calls, never by a scan.
    def list_knowledge(self, project_id: int):
        return self.context_service.list_knowledge(project_id)

    def get_knowledge(self, project_id: int, entry_id: int):
        return self.context_service.get_knowledge(project_id, entry_id)

    def add_knowledge(self, project_id: int, knowledge_type: str,
                      title: str, content: str = ""):
        return self.context_service.create_knowledge(
            project_id, knowledge_type, title, content)

    def update_knowledge(self, project_id: int, entry_id: int,
                         knowledge_type: str, title: str, content: str):
        return self.context_service.update_knowledge(
            project_id, entry_id, knowledge_type=knowledge_type,
            title=title, content=content)

    def delete_knowledge(self, project_id: int, entry_id: int) -> None:
        self.context_service.delete_knowledge(project_id, entry_id)

    def read_context(self, project_id: int):
        return self.reader.read(project_id)

    def understand(self, project_id: int, *,
                   model: Optional[str] = None
                   ) -> ProjectUnderstandingResult:
        return self.understanding_service.understand(project_id, model=model)

    def ask(self, project_id: int, question: str, *, history=(),
            model: Optional[str] = None,
            file_paths=(), search_keywords=()) -> AssistantTurn:
        """One assistant turn; history is this session's finished turns.

        ``file_paths`` (project-relative) and ``search_keywords`` attach
        read-only project materials to this turn (Task F2); empty keeps the
        F1 behaviour.
        """
        return self.assistant_service.ask(
            project_id, question, history=history, model=model,
            file_paths=file_paths, search_keywords=search_keywords)

    # ------------------------------------------------------------------
    # Code analysis (F3-C) — each is one existing Service call
    # ------------------------------------------------------------------
    def advise_code(self, project_id: int, question: str, *,
                    model: Optional[str] = None, file_paths=(),
                    symbols=()) -> AnalysisAdvice:
        """AI modification advice on the named files (F3-C).

        Read-only and display-only: nothing is written to the project,
        no command runs, nothing is persisted.
        """
        return self.advisor_service.advise(
            project_id, question, model=model, file_paths=file_paths,
            symbols=symbols)

    def analyze_code(self, project_id: int, *, file_paths=()):
        """The F3-A structure index of the named files (no AI involved)."""
        return self._analysis(project_id).index_project(file_paths)

    def locate_code(self, project_id: int, question: str, *, file_paths=()):
        """F3-B locations for a question over the named files (no AI)."""
        analyzer = self._analysis(project_id)
        index = analyzer.index_project(file_paths)
        return analyzer.locate(index, question)

    def analyze_impact(self, project_id: int, *, file_paths=()):
        """F3-B impact grade for the named files (no AI)."""
        analyzer = self._analysis(project_id)
        index = analyzer.index_project(file_paths)
        return analyzer.impact(index, list(file_paths))

    def analyze_project(self, project_id: int, question: str, *,
                        files=(), symbols=()):
        """One local pass for the code-analysis page (F3-D).

        Returns ``{"index", "locate", "graph", "impact", "texts"}`` for
        the named ``files``/``symbols`` plus what the ``question`` itself
        locates. ``texts`` maps each indexed path to the source text the
        pass read, so the page can quote a line without reading the file
        itself. Pure local work — no AI call — so the page can show the
        facts before (and without) the advice request.
        """
        analyzer = self._analysis(project_id)
        index = analyzer.index_project(files)
        locate = analyzer.locate(index, question) if index.files else None
        for name in symbols or ():
            more = analyzer.locate_symbol(index, str(name))
            locate = _merge_locate(locate, more)
        graph = analyzer.imports(index) if index.files else None
        impact = analyzer.impact(index, list(files)) if files else None
        texts = dict(getattr(analyzer, "texts", None) or {})
        return {"index": index, "locate": locate, "graph": graph,
                "impact": impact, "texts": texts}

    # ------------------------------------------------------------------
    # Code changes (F4-A) — plan, apply, undo
    # ------------------------------------------------------------------
    def plan_modification(self, project_id: int, snippet, *,
                          suggestion_title: str = ""):
        """Turn one checked ``DiffSnippet`` into a ``ModificationPlan``.

        The file is read through the write layer's own access object, the
        hunks are re-applied and re-checked locally, and the result is a
        plan or a ``ModificationRefusal`` — nothing is written and no
        model is called. The page then shows the complete diff and asks
        the user to confirm it.
        """
        path = str(getattr(snippet, "path", "") or "").strip()
        if not path:
            return ModificationRefusal(code=CODE_PLAN_NO_DIFF,
                                       detail="the snippet names no file")
        if not getattr(snippet, "verified", False):
            return ModificationRefusal(
                code=CODE_PLAN_UNVERIFIED_DIFF, path=path,
                detail="the diff did not verify against the source")
        writer = self._writer(project_id)
        try:
            parts, display = writer._check_path(path)
            target = writer._open_target(parts, display)
        except ProjectWriteError as error:
            return ModificationRefusal(
                code=error.code, path=error.path or path,
                detail="the file cannot be read for modification")
        try:
            raw = target.raw
        finally:
            os.close(target.descriptor)
        return build_plan(snippet, text=raw.decode("utf-8-sig"), raw=raw,
                          max_bytes=writer.max_file_bytes,
                          suggestion_title=suggestion_title)

    def plan_pasted_modification(self, project_id: int, raw_diff: str,
                                 files) -> object:
        """Build a plan from a diff the user pasted (the page's own route).

        The named files are read through F2 (the only read path), the raw
        text is parsed with the advisor's own snippet parser and checked
        against what was read, and the plan is built from the target
        file's current bytes. Nothing is written and no model is called.
        """
        from ..projects.analysis_advisor.check import parse_snippet
        from ..projects.analysis_advisor.models import (
            FactPack, MISMATCH_DIFF_UNKNOWN_FILE,
        )
        read = self.reader.read(project_id)
        access = self._project_access(read)
        texts: dict = {}
        paths = []
        for name in files or ():
            try:
                result = access.read_text(str(name))
            except Exception:  # noqa: BLE001 - an unreadable file is absent
                continue
            texts[result.path] = result.content
            paths.append(result.path)
        if not paths:
            return ModificationRefusal(
                code=CODE_PLAN_NO_DIFF,
                detail="the basis files could not be read")
        pack = FactPack(files=tuple(paths), symbols=(), citations=())
        snippet = parse_snippet(str(raw_diff), pack, texts)
        if not snippet.verified and any(
                item.kind == MISMATCH_DIFF_UNKNOWN_FILE
                for item in snippet.mismatches):
            return ModificationRefusal(
                code=CODE_PLAN_NO_DIFF, path=snippet.path,
                detail="the diff names a file that was not read")
        if not snippet.path or snippet.path not in texts:
            return ModificationRefusal(code=CODE_PLAN_NO_DIFF,
                                       path=snippet.path,
                                       detail="the diff names no read file")
        writer = self._writer(project_id)
        try:
            parts, display = writer._check_path(snippet.path)
            target = writer._open_target(parts, display)
        except ProjectWriteError as error:
            return ModificationRefusal(
                code=error.code, path=error.path or snippet.path,
                detail="the target file cannot be read")
        try:
            raw_bytes = target.raw
        finally:
            os.close(target.descriptor)
        return build_plan(snippet, text=raw_bytes.decode("utf-8-sig"),
                          raw=raw_bytes, max_bytes=writer.max_file_bytes,
                          suggestion_title="粘贴的修改建议")

    def apply_modification(self, project_id: int,
                           plan: ModificationPlan) -> ApplyOutcome:
        """Write a confirmed plan; the input must be a plan object.

        The write layer re-reads the file and refuses when it no longer
        hashes to ``plan.sha256_before``; the outcome states what happened.
        """
        if not isinstance(plan, ModificationPlan):
            return ApplyOutcome(path="", code=CODE_PLAN_NO_DIFF)
        writer = self._writer(project_id)
        try:
            result = writer.write_text(
                plan.path, plan.new_text,
                expected_sha256=plan.sha256_before, dry_run=False)
        except ProjectWriteError as error:
            logger.warning("write_refused: path=%s code=%s",
                           plan.path, error.code)
            return ApplyOutcome(path=plan.path, written=False,
                                sha256_before=plan.sha256_before,
                                code=error.code)
        except Exception:            # noqa: BLE001 - reported as a code
            logger.exception("write failed unexpectedly: path=%s", plan.path)
            return ApplyOutcome(path=plan.path, written=False,
                                sha256_before=plan.sha256_before,
                                code="write_failed")
        # The audit record: memory plus one log line (decision 3).
        self._last_write = {
            "project_id": project_id, "path": result.path,
            "sha256_after": result.sha256_after, "backup": result.backup,
        }
        logger.info("write_applied: project=%s path=%s bytes=%s verified=%s "
                    "confirmed_by=user", project_id, result.path,
                    result.written_bytes, result.verified)
        return ApplyOutcome(
            path=result.path, written=True, verified=result.verified,
            sha256_before=result.sha256_before,
            sha256_after=result.sha256_after,
            written_bytes=result.written_bytes, undo_available=True)

    def can_undo_last_write(self, project_id: Optional[int] = None) -> bool:
        last = self._last_write
        if not last:
            return False
        return project_id is None or last["project_id"] == project_id

    def undo_last_write(self, project_id: Optional[int] = None
                        ) -> UndoOutcome:
        """Write the last change back, only if nothing touched it since.

        The original text is restored through the same write layer, bound
        to the last write's ``sha256_after``: if the file has changed since
        (a later edit of the user's own, say), the undo is refused rather
        than overwriting that edit.
        """
        last = self._last_write
        if not last or (project_id is not None
                        and last["project_id"] != project_id):
            return UndoOutcome(path=last["path"] if last else "",
                               code="nothing_to_undo",
                               detail="no write in this session")
        writer = self._writer(last["project_id"])
        try:
            result = writer.write_text(last["path"], last["backup"],
                                       expected_sha256=last["sha256_after"],
                                       dry_run=False)
        except ProjectWriteError as error:
            return UndoOutcome(path=last["path"], code=error.code)
        except Exception:            # noqa: BLE001 - stable code out
            logger.exception("undo failed unexpectedly: path=%s",
                             last["path"])
            return UndoOutcome(path=last["path"], code="write_failed")
        self._last_write = None
        logger.info("write_undone: project=%s path=%s verified=%s",
                    last["project_id"], last["path"], result.verified)
        return UndoOutcome(path=last["path"], undone=True,
                           verified=result.verified)

    def _writer(self, project_id: int) -> ProjectFileWriter:
        """A ``ProjectFileWriter`` rooted at the project's own directory."""
        read = self.reader.read(project_id)
        return ProjectFileWriter(read.context.project.path,
                                 project_id=read.project_id)

    def _analysis(self, project_id: int) -> AnalysisService:
        """An ``AnalysisService`` rooted at the project's own directory."""
        read = self.reader.read(project_id)
        return AnalysisService(access=self._project_access(read))

    @staticmethod
    def _project_access(read):
        """The F2 access rooted at the project ``read`` described."""
        from ..projects.file_access import ProjectFileAccess
        return ProjectFileAccess(read.context.project.path,
                                 project_id=read.project_id)


def _merge_locate(base, more):
    """Merge a symbol locate into the question's locate result (F3-B shapes).

    The advisor merges the same way for its own pass; neither import the
    other, so the few lines stay local to each facade.
    """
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


__all__ = ["AppServices", "PROVIDER_IDS"]
