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
from typing import List, MutableMapping, Optional

from sqlalchemy.orm import sessionmaker

from ..ai.ai_service import AIService
from ..ai.provider_manager import ProviderState
from ..core.config import Settings, get_settings
from ..database import database as db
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
                 environ: Optional[MutableMapping[str, str]] = None) -> None:
        self.settings = settings if settings is not None else get_settings()
        # Read once, when the assembly is built: the pages ask repeatedly.
        self._environ = os.environ if environ is None else environ
        factory = session_factory or db.SessionLocal
        self.project_service = ProjectService(session_factory=factory)
        self.context_service = ProjectContextService(
            session_factory=factory)
        self.reader = reader or ProjectContextReader(session_factory=factory)
        self.ai_service = ai_service or self._build_ai_service()
        self.understanding_service = ProjectUnderstandingService(
            ai_service=self.ai_service, reader=self.reader)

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
        """Presence of the provider's key env var — the value is not read."""
        manager = self.ai_service.manager
        registration = manager.get_registration(provider_id)
        env_name = getattr(registration, "api_key_env", None)
        if not env_name:
            return False
        source = getattr(manager, "_environ", None)
        if not isinstance(source, dict):
            source = self._environ
        return bool(source.get(env_name))

    def check_provider(self, provider_id: str = "deepseek"):
        return self.ai_service.check_provider(provider_id)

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

    def read_context(self, project_id: int):
        return self.reader.read(project_id)

    def understand(self, project_id: int, *,
                   model: Optional[str] = None
                   ) -> ProjectUnderstandingResult:
        return self.understanding_service.understand(project_id, model=model)


__all__ = ["AppServices", "PROVIDER_IDS"]
