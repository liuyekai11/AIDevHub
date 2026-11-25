"""Context page: view one project's stored ``ProjectContext`` (GUI-1/UI V2).

The page reads through :class:`ProjectContextReader` only — the same read the
AI layer performs — and shows its status, warnings and the JSON exactly as
the reader serialised it. It never scans, runs Git or detects stacks.

Reading the context is cheap (one short database session), so it runs on the
GUI thread; only actions that touch the filesystem or a model are
backgrounded.
"""
from __future__ import annotations

import json
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .app_services import AppServices
from .project_state import ProjectState
from . import presenters as view


#: The hint shown while no read has failed.
_IDLE_HINT = "选择项目后点击“加载上下文”。"


class ContextPage(QWidget):
    """Pick a project, read its context, show status + JSON (UI V2).

    The project list and the selection live in a shared
    :class:`ProjectState` when the page is built inside the workbench; a
    page built on its own creates a private one, so it stays usable without
    a window and behaves exactly as in GUI-1.
    """

    def __init__(self, services: AppServices, parent: QWidget = None,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._state = state if state is not None else ProjectState(services)
        self._setup_ui()
        self.refresh_projects(everywhere=state is None)
        if state is not None:
            state.changed.connect(self._on_global_project)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("项目："))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(320)
        row.addWidget(self.project_box, 1)
        self.btn_load = QPushButton("加载上下文")
        row.addWidget(self.btn_load)
        layout.addLayout(row)

        self.hint = QLabel(_IDLE_HINT)
        layout.addWidget(self.hint)

        splitter = QSplitter(Qt.Horizontal)
        self.status_table = QTableWidget(0, 2)
        self.status_table.setHorizontalHeaderLabels(["字段", "值"])
        self.status_table.verticalHeader().setVisible(False)
        self.status_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.status_table.horizontalHeader().setStretchLastSection(True)
        self.status_table.setMinimumWidth(320)
        splitter.addWidget(self.status_table)

        self.json_view = QPlainTextEdit()
        self.json_view.setReadOnly(True)
        self.json_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.json_view.setPlaceholderText("ProjectContext JSON")
        splitter.addWidget(self.json_view)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        self.btn_load.clicked.connect(self._load_clicked)
        self.project_box.currentIndexChanged.connect(self._on_choice)

    # ------------------------------------------------------------------
    # Projects (shared state)
    # ------------------------------------------------------------------
    def refresh_projects(self, *, everywhere: bool = True) -> None:
        """Reload the project list, then show it.

        Only the selection is refreshed: a project that is no longer listed
        falls back to the first one, and a failing read is shown on the hint
        and empties the combo. ``everywhere`` is true only for a page-created
        state (no window around it): it also pulls a newly added project into
        the selection. Inside the workbench the window reloads the state, so
        this method only re-reads the list without moving the selection.
        """
        if everywhere:
            self._state.refresh()
        else:
            self._state.reload()
        self._render(self._state.current_id)
        self.hint.setText(self._state.error or _IDLE_HINT)

    def _render(self, project_id: Optional[int]) -> None:
        box = self.project_box
        box.blockSignals(True)
        try:
            box.clear()
            for project in self._state.projects:
                box.addItem(self._state.label(project.id), project.id)
            if project_id is not None:
                index = box.findData(project_id)
                if index >= 0:
                    box.setCurrentIndex(index)
        finally:
            box.blockSignals(False)

    def _on_choice(self, _index: int = -1) -> None:
        """The user picked a project: tell every other page."""
        self._state.select(self.project_box.currentData())

    def _on_global_project(self, project_id) -> None:
        """Another page changed the project: show it here."""
        self._render(self._state.current_id)

    def _current_project(self) -> Optional[int]:
        data = self.project_box.currentData()
        return int(data) if isinstance(data, int) else None

    def _fill(self, pairs) -> None:
        self.status_table.setRowCount(0)
        for label, value in pairs:
            self.status_table.insertRow(self.status_table.rowCount())
            self.status_table.setItem(self.status_table.rowCount() - 1, 0,
                                      QTableWidgetItem(str(label)))
            self.status_table.setItem(self.status_table.rowCount() - 1, 1,
                                      QTableWidgetItem(str(value)))

    def _load_clicked(self) -> None:
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("没有可加载的项目，请先在“项目”页添加。")
            return
        try:
            read = self._services.read_context(int(project_id))
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self.hint.setText("加载上下文失败。")
            QMessageBox.warning(self, "加载上下文失败", view.error_text(error))
            return
        self._fill(view.context_summary(read))
        warnings = view.context_warnings(read)
        self.json_view.setPlainText(view.context_json(read))
        if warnings:
            self.hint.setText("上下文已加载，但有警告："
                              + "；".join(warnings))
        else:
            self.hint.setText("上下文已加载。")


__all__ = ["ContextPage"]
