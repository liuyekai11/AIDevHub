"""Shared project selection for the workbench (UI V2).

The five pages each used to own a project list and a selection. UI V2 keeps
one :class:`ProjectState` per window so that the project picked anywhere is
the project every page works on.

The rules:

* :meth:`reload` is the only writer of the list. It keeps the current
  project when it still exists, otherwise falls back to the first one (or
  to ``None`` when there is none), and emits :attr:`changed` only when the
  selection actually moved. A page that reloads the state therefore never
  sees a spurious change — the assistant's session survives an ordinary
  refresh.
* :meth:`select` is what a page calls when the *user* chooses a project; it
  emits only on a real change, so a page echoing a value it was just given
  cannot start a feedback loop.
* :meth:`refresh` re-reads the project list from the services.
* A failing read is reported on :attr:`error` (a display string) instead of
  raised: a page constructor must not fail because the database is down.
* ``unseen_projects`` is the signal of the *add project* dialog: adding to
  the list from inside a page's own reload would re-enter that page, so the
  dialog only records the id here, and :meth:`refresh` picks it up.
"""
from __future__ import annotations

from typing import Any, List, Optional

from PySide6.QtCore import QObject, Signal


class ProjectState(QObject):
    """The workbench's one project list and current project."""

    #: ``(project_id)`` — emitted only when the current project changes.
    changed = Signal(object)

    def __init__(self, services: Any, parent: Any = None):
        super().__init__(parent)
        # The services object is held, never looked up by class: the
        # module deliberately imports no ``AppServices`` name, so a test
        # that patches that name cannot reach a window built here.
        self._services = services
        self._projects: List[Any] = []
        self._current_id: Optional[int] = None
        self._unseen: List[int] = []
        #: The last list-read failure as display text (never exception text).
        self.error: str = ""
        self.reason: str = ""
        # The first reload happens now, before any page exists: a page
        # built later reads the settled selection from the state's single
        # change signal (see ``MainWindow``), so its auto-selected name is
        # not treated as a project switch.
        self.reload()

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    @property
    def projects(self) -> List[Any]:
        return list(self._projects)

    @property
    def current_id(self) -> Optional[int]:
        return self._current_id

    @property
    def current(self) -> Any:
        for project in self._projects:
            if project.id == self._current_id:
                return project
        return None

    def ids(self) -> List[int]:
        return [project.id for project in self._projects]

    def has(self, project_id: Any) -> bool:
        return project_id in self.ids()

    def label(self, project_id: Any) -> str:
        """The combo text every page shows for one project."""
        for project in self._projects:
            if project.id == project_id:
                return f"{project.id} · {project.name}"
        return str(project_id)

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def reload(self, *, fallback: Optional[int] = None) -> Optional[int]:
        """Re-read the list and settle the selection.

        The current project is kept when it still exists. Otherwise the
        selection falls back to ``fallback`` if that project exists, then to
        the first project, then to ``None``. Returns the resulting id.

        :attr:`reason` says what moved the selection when :attr:`changed`
        follows: ``"fallback"`` (the selection was not a project in the
        list, so it moved on its own — the assistant keeps its session) or
        ``"add"`` (a project was just added; it becomes current like a
        user's own choice).
        """
        try:
            projects = list(self._services.list_projects())
        except Exception:  # noqa: BLE001 - shown, not raised
            self.error = "读取项目列表失败，请查看日志。"
            self._projects = []
            self._settle(None, "fallback")
            return self._current_id
        self.error = ""
        self._projects = projects
        ids = self.ids()
        target, reason = self._current_id, "fallback"
        if target not in ids:
            target = fallback if fallback in ids else None
            if target is None and ids:
                target = ids[0]
        self._settle(target, reason)
        return self._current_id

    def select(self, project_id: Any) -> Optional[int]:
        """Make ``project_id`` current; emits only on a real change.

        An id that is not in the list leaves the selection untouched (the
        page's combo briefly reports an empty value while it is rebuilt, and
        that must not clear the selection).
        """
        if project_id is None or not self.has(project_id):
            return self._current_id
        self._settle(int(project_id), "select")
        return self._current_id

    def refresh(self) -> Optional[int]:
        """Reload, honouring a project added through :meth:`note_added`."""
        fallback = self._unseen.pop() if self._unseen else None
        result = self.reload(fallback=fallback)
        # The added project becomes current, exactly like a page that used
        # to select the project it had just added.
        if fallback is not None:
            self.select(fallback)
            # ``select`` reports a user's choice; this one is an addition,
            # and the assistant starts a fresh session for it.
            self.reason = "add"
            return self._current_id
        return result

    def note_added(self, project_id: Any) -> None:
        """Record a project added to the list by a page's own dialog."""
        try:
            self._unseen.append(int(project_id))
        except (TypeError, ValueError):
            return

    def _settle(self, project_id: Optional[int], reason: str) -> None:
        if project_id == self._current_id:
            return
        self._current_id = project_id
        self.reason = reason
        self.changed.emit(project_id)


__all__ = ["ProjectState"]
