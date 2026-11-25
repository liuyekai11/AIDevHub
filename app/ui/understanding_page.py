"""Understanding page: run the AI project understanding (GUI-1).

The page calls :meth:`ProjectUnderstandingService.understand` on a worker
thread and renders the returned ``ProjectUnderstandingResult``: overview,
every section as an evidence table (content / level / basis), the model call
information and the context warnings. Evidence levels are shown verbatim so
the user can tell a stored fact from an inference.

The page holds no prompt and no provider knowledge: model choice stays in
the caller/AI layer, and when ``model`` is not set the configured default is
used.
"""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .app_services import AppServices
from .background import BackgroundTask
from .project_state import ProjectState
from . import presenters as view


class UnderstandingPage(QWidget):
    """Choose a project, ask the model, show the structured result."""

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._state = state if state is not None else ProjectState(services)
        self._setup_ui()
        self.refresh_projects(everywhere=state is None)
        if state is not None:
            state.changed.connect(self._on_global_project)

    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("项目："))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(280)
        row.addWidget(self.project_box, 1)

        row.addWidget(QLabel("模型："))
        self.model_box = QComboBox()
        self.model_box.addItem("（使用默认模型）", None)
        try:
            models = self._services.available_models()
        except Exception:  # noqa: BLE001 - the default model still works
            models = []
        for model in models:
            if getattr(model, "enabled", True):
                self.model_box.addItem(str(model.model_id), model.model_id)
        row.addWidget(self.model_box, 1)

        self.btn_run = QPushButton("AI 理解项目")
        row.addWidget(self.btn_run)
        layout.addLayout(row)

        self.hint = QLabel("选择项目后点击“AI 理解项目”，调用会消耗模型额度。")
        layout.addWidget(self.hint)

        splitter = QSplitter(Qt.Vertical)
        self.info_table = QTableWidget(0, 2)
        self.info_table.setHorizontalHeaderLabels(["字段", "值"])
        self.info_table.verticalHeader().setVisible(False)
        self.info_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.info_table.setMaximumHeight(150)
        self.info_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeToContents)
        self.info_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Stretch)
        splitter.addWidget(self.info_table)

        self.tabs = QTabWidget()
        self.overview = QTextEdit()
        self.overview.setReadOnly(True)
        self.tabs.addTab(self.overview, "项目概览")
        self.section_tables = {}
        for key, title in view.SECTION_TITLES:
            if key == "overview":
                continue
            is_modules = key == "core_modules"
            table = self._table(view.MODULE_HEADERS if is_modules
                                else view.EVIDENCE_HEADERS)
            self.section_tables[key] = table
            self.tabs.addTab(table, title)
        self.model_table = self._table(("字段", "值"))
        self.tabs.addTab(self.model_table, "模型信息")
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        self.btn_run.clicked.connect(self._run_clicked)
        self.project_box.currentIndexChanged.connect(self._on_choice)

    @staticmethod
    def _table(headers) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setWordWrap(True)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, len(headers)):
            table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeToContents)
        return table

    @staticmethod
    def _fill(table: QTableWidget, rows) -> None:
        table.setRowCount(0)
        for row in rows:
            table.insertRow(table.rowCount())
            for column, cell in enumerate(row):
                table.setItem(table.rowCount() - 1, column,
                              QTableWidgetItem(str(cell)))

    # ------------------------------------------------------------------
    # Projects (shared state — same rules as the Context page)
    # ------------------------------------------------------------------
    def refresh_projects(self, *, everywhere: bool = True) -> None:
        """Reload the project list, then show it (same rules as Context)."""
        if everywhere:
            self._state.refresh()
        else:
            self._state.reload()
        self._render(self._state.current_id)
        if self._state.error:
            self.hint.setText(self._state.error)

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

    # ------------------------------------------------------------------
    def _run_clicked(self) -> None:
        if self._task is not None and not self._task.finished:
            self.hint.setText("理解任务正在执行，请等待完成。")
            return
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("没有可理解的项目，请先在“项目”页添加。")
            return
        model = self.model_box.currentData()
        self.btn_run.setEnabled(False)
        self.project_box.setEnabled(False)
        self.model_box.setEnabled(False)
        self.hint.setText("正在调用模型分析项目…（不会阻塞界面）")

        work = lambda: self._services.understand(int(project_id), model=model)
        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(self._show_result)
        task.signals.failed.connect(self._show_error)
        QThreadPool.globalInstance().start(task)

    def _restore_actions(self) -> None:
        self._task = None
        self.btn_run.setEnabled(True)
        self.project_box.setEnabled(True)
        self.model_box.setEnabled(True)

    def _show_error(self, error: BaseException) -> None:
        self._restore_actions()
        self.hint.setText("AI 理解失败。")
        QMessageBox.warning(self, "AI 理解失败", view.error_text(error))

    def _show_result(self, result: Any) -> None:
        self._restore_actions()
        try:
            self.overview.setPlainText(view.overview_text(result))
            for key, table in self.section_tables.items():
                items = getattr(result, key, []) or []
                rows = view.module_rows(items) if key == "core_modules" \
                    else view.evidence_rows(items)
                self._fill(table, rows)
            self._fill(self.info_table, view.result_summary(result))
            self._fill(self.model_table, view.model_info_rows(result))
        except Exception as error:  # noqa: BLE001 - render failures
            QMessageBox.warning(self, "结果无法显示", view.error_text(error))
            return
        level = getattr(result, "context_completeness", None)
        self.hint.setText(f"AI 理解完成（上下文完整度：{view.text(level)}）。")

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()


__all__ = ["UnderstandingPage"]
