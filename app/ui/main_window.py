"""Main window for AI Dev Hub (GUI-1).

Left navigation switches a ``QStackedWidget`` between the five real pages
(Projects, Context, Understanding, Assistant, AI Models). The remaining entries are
kept visible but marked "(后续功能)" and open a placeholder that says so —
they never pretend to be implemented.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6 import QtCore, QtWidgets

from .app_services import AppServices

#: (label, page key). A ``None`` key is a not-yet-implemented section.
NAV_ITEMS: Tuple[Tuple[str, Optional[str]], ...] = (
    ("项目 Projects", "projects"),
    ("上下文 Context", "context"),
    ("AI 理解 Understanding", "understanding"),
    ("AI 助手 Assistant", "assistant"),
    ("AI 模型 Models", "models"),
    ("Dashboard（后续功能）", None),
    ("Tasks（后续功能）", None),
    ("Code Review（后续功能）", None),
    ("Git Analysis（后续功能）", None),
    ("Reports（后续功能）", None),
    ("Settings（后续功能）", None),
)

#: Status-bar text for the sections that are only planned.
PLACEHOLDER_TEXT = ("该页面属于后续功能，本版本尚未实现。\n"
                    "可用的页面：项目、上下文、AI 理解、AI 助手、AI 模型。")


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, services: Optional[AppServices] = None,
                 parent=None):
        super().__init__(parent)
        # Built lazily so the window can be constructed without touching the
        # database or the AI layer when a caller supplies its own services.
        self.services = services if services is not None else AppServices()
        self.setWindowTitle("AI Dev Hub")
        self.resize(1100, 760)
        self.pages: List[object] = []
        self._setup_ui()
        self.nav.setCurrentRow(0)
        self.statusBar().showMessage("就绪")

    def _setup_ui(self) -> None:
        from .projects_page import ProjectsPage
        from .context_page import ContextPage
        from .understanding_page import UnderstandingPage
        from .assistant_page import AssistantPage
        from .models_page import ModelsPage

        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)

        title = QtWidgets.QLabel("AI Dev Hub")
        title.setAlignment(QtCore.Qt.AlignCenter)
        title.setStyleSheet("font-size:18pt;font-weight:600;")
        layout.addWidget(title)

        hsplit = QtWidgets.QHBoxLayout()

        self.nav = QtWidgets.QListWidget()
        self.nav.addItems([label for label, _key in NAV_ITEMS])
        self.nav.setMaximumWidth(220)
        hsplit.addWidget(self.nav)

        self.work_area = QtWidgets.QStackedWidget()
        builders = {
            "projects": ProjectsPage,
            "context": ContextPage,
            "understanding": UnderstandingPage,
            "assistant": AssistantPage,
            "models": ModelsPage,
        }
        placeholder = QtWidgets.QLabel(PLACEHOLDER_TEXT)
        placeholder.setAlignment(QtCore.Qt.AlignCenter)
        placeholder.setWordWrap(True)
        index_for = {}
        for _row, (_label, key) in enumerate(NAV_ITEMS):
            if key is None:
                index_for.setdefault(None, self.work_area.addWidget(
                    placeholder))
                continue
            page = builders[key](self.services)
            self.pages.append(page)
            index_for[key] = self.work_area.addWidget(page)
        self._nav_indexes = [index_for[key] for _label, key in NAV_ITEMS]
        hsplit.addWidget(self.work_area, 1)

        layout.addLayout(hsplit, 1)

        self.setCentralWidget(central)
        self.setStatusBar(QtWidgets.QStatusBar())
        # Connect before the initial row is selected (in ``__init__``): Qt
        # emits ``currentRowChanged`` during ``addItems`` while the status
        # bar still does not exist, so set the ready message after the page
        # switch it triggers.
        self.nav.currentRowChanged.connect(self._on_navigation)

    def _on_navigation(self, row: int) -> None:
        if not (0 <= row < len(self._nav_indexes)):
            return
        self.work_area.setCurrentIndex(self._nav_indexes[row])
        # Pages that list projects are built before any project exists and
        # never see a project added on the Projects page, so they reload the
        # list each time the navigation changes. ProjectsPage appends to
        # `self.pages` too but has no refresh_projects and is unaffected.
        self._refresh_page_projects()

    def _refresh_page_projects(self) -> None:
        """Reload the project combo of Context and Understanding pages.

        Each page keeps the selected project id when it still exists and
        otherwise falls back to its first item (:meth:`refresh_projects`).
        """
        for page in self.pages:
            refresh = getattr(page, "refresh_projects", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:  # noqa: BLE001 - navigation never raises
                    pass

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """The window, not each page, owns the cancel signal."""
        from .background import stop_all

        stop_all()
        for page in self.pages:
            close = getattr(page, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001 - closing never raises
                    pass
        super().closeEvent(event)


__all__ = ["MainWindow", "NAV_ITEMS", "PLACEHOLDER_TEXT"]
