"""Projects page: register, scan and inspect one project (GUI-1).

All business rules live in the Services behind :class:`AppServices`; this
page only collects input, starts background tasks and renders their results.
Every button is disabled while its task runs, and a task started before the
window closed can never touch the widgets afterwards (see
:mod:`app.ui.background`).
"""
from __future__ import annotations

from typing import Any, List, Optional

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..projects.adapter_base import TechStack
from .app_services import AppServices
from .background import BackgroundTask
from . import presenters as view


class ProjectsPage(QWidget):
    """List projects and run the operations each one supports."""

    def __init__(self, services: AppServices, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._setup_ui()
        self.refresh(report=False)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        buttons = QHBoxLayout()
        self.btn_add = QPushButton("添加项目…")
        self.btn_refresh = QPushButton("刷新列表")
        self.btn_scan = QPushButton("扫描项目")
        self.btn_detect = QPushButton("检测技术栈")
        self.btn_git = QPushButton("刷新 Git")
        for button in (self.btn_add, self.btn_refresh, self.btn_scan,
                       self.btn_detect, self.btn_git):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.hint = QLabel("先在列表中选择一个项目，再执行操作。")
        layout.addWidget(self.hint)

        splitter = QSplitter(Qt.Vertical)
        self.table = self._table(view.PROJECT_HEADERS)
        self.table.itemSelectionChanged.connect(self._on_selection)
        splitter.addWidget(self.table)

        self.detail = QTabWidget()
        self.stack_table = self._table(view.STACK_HEADERS)
        self.git_table = self._kv_table()
        self.scan_table = self._table(view.SCAN_HEADERS)
        self.detail.addTab(self.stack_table, "技术栈")
        self.detail.addTab(self.git_table, "Git")
        self.detail.addTab(self.scan_table, "扫描记录")
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        self.btn_add.clicked.connect(self._on_add)
        self.btn_refresh.clicked.connect(self._refresh_clicked)
        self.btn_scan.clicked.connect(self._scan_clicked)
        self.btn_detect.clicked.connect(self._detect_clicked)
        self.btn_git.clicked.connect(self._git_clicked)
        self._set_actions_enabled(True)

    @staticmethod
    def _table(headers) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setWordWrap(False)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents)
        return table

    @staticmethod
    def _kv_table() -> QTableWidget:
        table = QTableWidget(0, 2)
        table.setHorizontalHeaderLabels(["字段", "值"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setWordWrap(False)
        table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.Stretch)
        return table

    # ------------------------------------------------------------------
    # Selection
    # ------------------------------------------------------------------
    def _selected_id(self) -> Optional[int]:
        indexes = self.table.selectedIndexes()
        rows = sorted({index.row() for index in indexes})
        if len(rows) != 1:
            return None
        try:
            return int(self.table.item(rows[0], 0).text())
        except (AttributeError, ValueError):
            return None

    def _on_selection(self) -> None:
        project_id = self._selected_id()
        if project_id is None:
            self.hint.setText("先在列表中选择一个项目，再执行操作。")
            return
        self.hint.setText(f"已选择项目 {project_id}。")
        self._show_stack(project_id)
        self._show_git(project_id)
        self._show_scans(project_id)

    # ------------------------------------------------------------------
    # Rendering helpers
    # ------------------------------------------------------------------
    def _fill(self, table: QTableWidget, rows: List[List[str]]) -> None:
        table.setRowCount(0)
        for row in rows:
            table.insertRow(table.rowCount())
            for column, cell in enumerate(row):
                table.setItem(table.rowCount() - 1, column,
                             QTableWidgetItem(str(cell)))

    def _fill_kv(self, table: QTableWidget,
                 pairs: List[tuple]) -> None:
        table.setRowCount(0)
        for label, value in pairs:
            table.insertRow(table.rowCount())
            table.setItem(table.rowCount() - 1, 0,
                          QTableWidgetItem(str(label)))
            table.setItem(table.rowCount() - 1, 1,
                          QTableWidgetItem(str(value)))

    def refresh(self, *, report: bool = True) -> None:
        """Reload the project table.

        A failing read (for example a database that was never initialised)
        leaves an empty table and an explicit hint instead of raising out of
        a widget constructor. ``report`` controls whether a modal warning is
        shown; callers that only need the list pass ``report=False``.
        """
        try:
            projects = self._services.list_projects()
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self._fill(self.table, [])
            self.hint.setText("读取项目列表失败。")
            if report:
                QMessageBox.warning(self, "读取项目列表失败",
                                    view.error_text(error))
            return
        self._fill(self.table, view.project_rows(projects))
        self._on_selection()

    # ------------------------------------------------------------------
    # Detail tabs (synchronous: they only read small stored data)
    # ------------------------------------------------------------------
    def _show_stack(self, project_id: int) -> None:
        stacks: List[Any] = []
        try:
            profile = self._services.context_service.get_profile(project_id)
        except Exception:  # noqa: BLE001 - detail tabs never raise
            profile = None
        stored = getattr(profile, "detected_stack", None)
        if stored is not None:
            stacks = TechStack.deserialise(stored)
        self._fill(self.stack_table, view.stack_rows(stacks))

    def _show_git(self, project_id: int) -> None:
        try:
            snapshots = self._services.context_service.list_git_snapshots(
                project_id)
        except Exception:  # noqa: BLE001 - detail tabs never raise
            snapshots = []
        if not snapshots:
            self._fill_kv(self.git_table, view.git_values(None))
            return
        self._fill_kv(self.git_table, view.git_snapshot_values(snapshots[0]))

    def _show_scans(self, project_id: int) -> None:
        try:
            runs = self._services.list_scan_runs(project_id)
        except Exception:  # noqa: BLE001 - detail tabs never raise
            runs = []
        self._fill(self.scan_table, view.scan_rows(runs))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _refresh_clicked(self) -> None:
        self.refresh()

    def _on_add(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path = QFileDialog.getExistingDirectory(
            self, "选择项目目录", "")
        if not path:
            return
        name: Optional[str] = None
        reply = QMessageBox.question(
            self, "添加项目",
            f"将目录注册为项目？\n{path}")
        if reply != QMessageBox.Yes:
            return
        try:
            record = self._services.add_project(path, name=name)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self._report(error, "添加项目失败")
            return
        self.refresh()
        self.hint.setText(f"已添加项目 {record.id}（{record.name}）。")

    def _guard(self, action: str) -> Optional[int]:
        """Common prelude: one task at a time, one project selected."""
        if self._task is not None and not self._task.finished:
            self.hint.setText("有任务正在执行，请等待完成。")
            return None
        project_id = self._selected_id()
        if project_id is None:
            self.hint.setText("请先在列表中选择一个项目。")
            return None
        self._set_actions_enabled(False)
        self.hint.setText(f"{action}中…")
        return project_id

    def _start(self, work, on_done, action: str) -> None:
        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(
            lambda value: self._completed(action, value, on_done))
        task.signals.failed.connect(
            lambda error: self._failed(action, error))
        QThreadPool.globalInstance().start(task)

    def _completed(self, action: str, value: Any, on_done) -> None:
        self._task = None
        self._set_actions_enabled(True)
        try:
            on_done(value)
            self.hint.setText(f"{action}完成。")
        except Exception as error:  # noqa: BLE001 - render failures
            self._report(error, f"{action}结果无法显示")

    def _failed(self, action: str, error: BaseException) -> None:
        self._task = None
        self._set_actions_enabled(True)
        self.hint.setText(f"{action}失败。")
        self._report(error, f"{action}失败")

    def _report(self, error: BaseException, title: str) -> None:
        QMessageBox.warning(self, title, view.error_text(error))

    def _set_actions_enabled(self, enabled: bool) -> None:
        for button in (self.btn_add, self.btn_refresh, self.btn_scan,
                       self.btn_detect, self.btn_git):
            button.setEnabled(enabled)

    def _scan_clicked(self) -> None:
        project_id = self._guard("扫描")
        if project_id is None:
            return

        def _done(run) -> None:
            self._show_scans(project_id)
            self.hint.setText(
                f"扫描完成：状态 {getattr(run, 'status', '?')}，"
                f"文件 {getattr(run, 'files_scanned', 0)} 个。")

        self._start(lambda: self._services.scan_project(project_id),
                    _done, "扫描")

    def _detect_clicked(self) -> None:
        project_id = self._guard("技术栈检测")
        if project_id is None:
            return

        def _done(value) -> None:
            stacks, errors = value
            self._show_stack(project_id)
            found = len(stacks)
            message = f"技术栈检测完成：识别到 {found} 个技术栈。"
            if errors:
                message += f"（{len(errors)} 条检测警告）"
            self.hint.setText(message)

        self._start(lambda: self._services.detect_stack(project_id),
                    _done, "技术栈检测")

    def _git_clicked(self) -> None:
        project_id = self._guard("Git 刷新")
        if project_id is None:
            return

        def _done(value) -> None:
            info, _snapshot = value
            self._fill_kv(self.git_table, view.git_values(info))

        self._start(lambda: self._services.refresh_git(project_id),
                    _done, "Git 刷新")

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()


__all__ = ["ProjectsPage"]
