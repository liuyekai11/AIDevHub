"""Main window for AI Dev Hub (GUI-1, layout UI V2).

A three-column workbench, split with a horizontal ``QSplitter``:

* left — navigation (the 11 GUI-1 entries: five GUI-1 pages, then the
  F3-D “代码分析” page and five planned sections that open a shared
  placeholder);
* middle — the current page, a ``QStackedWidget`` with the six pages and
  one shared placeholder;
* right — the AI assistant, always visible. It is not part of the middle
  stack: selecting “AI 助手 Assistant” in the navigation focuses this panel
  and leaves the middle workspace where it was.

``self.pages`` keeps its GUI-1 order and indexes — Projects, Context,
Understanding, Assistant, Models, then ``AnalysisPage`` appended — and
``work_area`` keeps its GUI-1 stack indexes (0–4 for the four non-assistant
pages and the assistant's old slot, 5 for the placeholder; F3-D appends the
analysis page as index 6, F4-A the changes page as 7, F4-B3-01 the
commands page as 8), so a caller that addressed a page by index still
does. The navigation rows 5–10 are the planned sections; “代码分析” takes
row 11 and never moves an existing row.

UI V2 adds one :class:`ProjectState` shared by every page: the project
picked on any page is the project the others show. It is created here and
injected into the pages; the pages created stand-alone (in tests or scripts)
keep their private state.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6 import QtCore, QtWidgets

from .app_services import AppServices
from .project_state import ProjectState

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
    # F3-D: the sixth real page. Appended so every GUI-1 row keeps its
    # index; the five planned sections above keep theirs too.
    ("代码分析 Code Analysis", "analysis"),
    # F4-A: the seventh real page, right after 代码分析. Row 13 / stack 7;
    # every earlier row keeps its index and meaning.
    ("代码修改 Code Changes", "changes"),
    # F4-B3-01: the eighth real page, right after 代码修改. Row 14 / stack 8;
    # every earlier row keeps its index and meaning.
    ("命令执行 Commands", "commands"),
)

#: Status-bar text for the sections that are only planned.
PLACEHOLDER_TEXT = ("该页面属于后续功能，本版本尚未实现。\n"
                    "可用的页面：项目、上下文、AI 理解、AI 助手、AI 模型、"
                    "代码分析、代码修改、命令执行。")

#: Initial column widths: navigation, workspace, assistant.
NAV_WIDTH = 190
ASSISTANT_WIDTH = 400


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, services: Optional[AppServices] = None,
                 parent=None):
        super().__init__(parent)
        # Built lazily so the window can be constructed without touching the
        # database or the AI layer when a caller supplies its own services.
        self.services = services if services is not None else AppServices()
        self.state = ProjectState(self.services, self)
        self.setWindowTitle("AI Dev Hub")
        self.resize(1280, 800)
        self.pages: List[object] = []
        self.assistant: Optional[object] = None
        self._setup_ui()
        self.nav.setCurrentRow(0)
        self.statusBar().showMessage("就绪")

    def _setup_ui(self) -> None:
        from .projects_page import ProjectsPage
        from .context_page import ContextPage
        from .understanding_page import UnderstandingPage
        from .assistant_page import AssistantPage
        from .models_page import ModelsPage
        from .analysis_page import AnalysisPage
        from .changes_page import ChangesPage
        from .commands_page import CommandsPage

        central = QtWidgets.QWidget()
        central.setObjectName("Workbench")
        layout = QtWidgets.QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)

        self.nav = QtWidgets.QListWidget()
        self.nav.setObjectName("Navigation")
        self.nav.addItems([label for label, _key in NAV_ITEMS])
        self.nav.setMinimumWidth(150)
        split.addWidget(self.nav)

        self.work_area = QtWidgets.QStackedWidget()
        builders = {
            "projects": ProjectsPage,
            "context": ContextPage,
            "understanding": UnderstandingPage,
            "assistant": AssistantPage,
            "models": ModelsPage,
            "analysis": AnalysisPage,
            "changes": ChangesPage,
            "commands": CommandsPage,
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
            if key == "assistant":
                # UI V2: the assistant lives in the right column; its old
                # workspace slot keeps the GUI-1 stack index but holds the
                # page only while the right panel embeds it. The panel is the
                # page's parent, which also tells the page it is laid out in
                # a narrow column (see ``AssistantPage._narrow``).
                page = builders[key](self.services, self._build_assistant_panel(),
                                     state=self.state)
                page.setObjectName("AssistantPanel")
                # ``self`` is the page's parent, so Qt does not add it to the
                # panel's layout by itself.
                self._assistant_layout.addWidget(page, 1)
                self.pages.append(page)
                self.assistant = page
                index_for[key] = self.work_area.addWidget(
                    self._assistant_placeholder())
                continue
            page = builders[key](self.services, state=self.state)
            self.pages.append(page)
            index_for[key] = self.work_area.addWidget(page)
        self._nav_indexes = [index_for[key] for _label, key in NAV_ITEMS]
        split.addWidget(self.work_area)
        split.setStretchFactor(1, 1)

        split.addWidget(self.assistant_panel)
        split.setCollapsible(0, False)
        split.setCollapsible(1, False)
        split.setCollapsible(2, False)
        split.setSizes([NAV_WIDTH, 1280 - NAV_WIDTH - ASSISTANT_WIDTH,
                        ASSISTANT_WIDTH])

        layout.addWidget(split, 1)
        self.split = split
        self.setCentralWidget(central)
        self.setStatusBar(QtWidgets.QStatusBar())
        # Connect before the initial row is selected (in ``__init__``): Qt
        # emits ``currentRowChanged`` during ``addItems`` while the status
        # bar still does not exist, so set the ready message after the page
        # switch it triggers.
        self.nav.currentRowChanged.connect(self._on_navigation)
        self.state.changed.connect(self._on_project_changed)

    @staticmethod
    def _assistant_placeholder() -> QtWidgets.QWidget:
        """Stand-in for the assistant's former middle-column slot."""
        note = QtWidgets.QLabel("AI 助手常驻右侧面板。")
        note.setAlignment(QtCore.Qt.AlignCenter)
        return note

    def _build_assistant_panel(self) -> QtWidgets.QWidget:
        """The right column: a title over the (empty) assistant slot.

        The page adds itself to this panel's layout when it is constructed
        with the panel as its parent.
        """
        if getattr(self, "assistant_panel", None) is not None:
            return self.assistant_panel
        panel = QtWidgets.QWidget()
        panel.setObjectName("AssistantPanel")
        self.assistant_panel = panel
        layout = QtWidgets.QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        title = QtWidgets.QLabel("AI 助手 ASSISTANT")
        title.setObjectName("PanelTitle")
        layout.addWidget(title)
        panel.setMinimumWidth(320)
        self._assistant_layout = layout
        return panel

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------
    def _on_navigation(self, row: int) -> None:
        if not (0 <= row < len(NAV_ITEMS)):
            return
        key = NAV_ITEMS[row][1]
        if key != "assistant":
            self.work_area.setCurrentIndex(self._nav_indexes[row])
        # The shared state is the single project list; reloading it here
        # replaces GUI-1's per-page ``refresh_projects`` on navigation and
        # never resets the assistant session (no change → no signal).
        # The assistant row reloads too: it switches nothing in the middle
        # column, but a project added meanwhile still appears in the panel.
        self.state.refresh()
        if key == "assistant":
            # The panel is already visible: focus it, keep the middle column.
            self.focus_assistant()

    def focus_assistant(self) -> None:
        """Give the keyboard to the assistant's question box."""
        if self.assistant is None:
            return
        self.assistant.input.setFocus()

    def _on_project_changed(self, project_id) -> None:
        self.statusBar().showMessage(f"当前项目：{self._project_name()}")

    def _project_name(self) -> str:
        project = self.state.current
        return getattr(project, "name", None) or "未选择"

    # ------------------------------------------------------------------
    def refresh_pages(self) -> None:
        """Rebuild every page's project list from the shared state."""
        self.state.refresh()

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
