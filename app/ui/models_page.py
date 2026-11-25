"""Models page: provider status, models and connectivity (GUI-1).

Shows what the AI layer knows locally — provider state, registered models,
the configured default — and, on request, runs the one network probe the
backend offers: :meth:`AIService.check_provider`. Nothing here constructs a
provider implicitly: the state and model lists come from the manager's
registry, and an instance is only created by the explicit connectivity check.

The API key is never displayed. The page only reports whether the env var
the provider registration names is present.
"""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .app_services import AppServices
from .background import BackgroundTask
from .project_state import ProjectState
from . import presenters as view


class ModelsPage(QWidget):
    """Provider state, model list, default model and connectivity check.

    UI V2: the provider and model lists are global, but the page still
    follows the workbench's shared project (``state``) so the header names
    the project whose questions these models will answer.
    """

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._state = state
        self._setup_ui()
        self.refresh()
        if state is not None:
            state.changed.connect(self._on_global_project)
            self._on_global_project(state.current_id)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        self.project_label = QLabel()
        self.project_label.setObjectName("Hint")
        self.default_label = QLabel()
        self.key_label = QLabel()
        layout.addWidget(self.project_label)
        layout.addWidget(self.default_label)
        layout.addWidget(self.key_label)

        buttons = QHBoxLayout()
        self.btn_refresh = QPushButton("刷新状态")
        self.btn_check = QPushButton("检查连通性")
        buttons.addWidget(self.btn_refresh)
        buttons.addWidget(self.btn_check)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.provider_table = self._table(view.PROVIDER_HEADERS)
        layout.addWidget(QLabel("Provider"))
        layout.addWidget(self.provider_table, 1)

        self.model_table = self._table(view.MODEL_HEADERS)
        layout.addWidget(QLabel("可用模型"))
        layout.addWidget(self.model_table, 1)

        self.connection_table = self._table(view.CONNECTION_HEADERS)
        layout.addWidget(QLabel("连通性检查结果"))
        layout.addWidget(self.connection_table, 1)

        self.hint = QLabel("“检查连通性”会访问 Provider 网络接口。")
        layout.addWidget(self.hint)

        self.btn_refresh.clicked.connect(self._refresh_clicked)
        self.btn_check.clicked.connect(self._check_clicked)

    @staticmethod
    def _table(headers) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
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
    def _on_global_project(self, project_id) -> None:
        if self._state is None:
            self.project_label.setText("当前项目：未选择")
        elif self._state.current is None:
            self.project_label.setText("当前项目：未选择")
        else:
            self.project_label.setText(
                "当前项目：{}（AI 理解与 AI 助手使用该项目）".format(
                    self._state.label(project_id)))

    def refresh(self) -> None:
        try:
            provider_ids = self._services.provider_ids()
            self._fill(self.provider_table,
                       view.provider_rows(self._services, provider_ids))
            default = self._services.default_model
            self._fill(self.model_table,
                       view.model_rows(self._services.available_models(),
                                       default))
        except Exception:  # noqa: BLE001 - shown, not raised
            self.hint.setText("读取 AI 状态失败，请查看日志。")
            return
        self.default_label.setText(f"当前默认模型：{view.text(default)}")
        key_state = ", ".join(
            "{}: {}".format(
                provider_id,
                view.api_key_state(
                    self._services.api_key_configured(provider_id)))
            for provider_id in provider_ids)
        self.key_label.setText(f"API Key 状态：{key_state}")

    def _refresh_clicked(self) -> None:
        self.refresh()
        self.hint.setText("状态已刷新。")

    def _check_clicked(self) -> None:
        if self._task is not None and not self._task.finished:
            self.hint.setText("连通性检查正在执行，请等待完成。")
            return
        provider_ids = self._services.provider_ids()
        self.btn_check.setEnabled(False)
        self.btn_refresh.setEnabled(False)
        self.hint.setText("正在检查连通性…")

        def work():
            return [(provider_id,
                     self._services.check_provider(provider_id))
                    for provider_id in provider_ids]

        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(self._show_result)
        task.signals.failed.connect(self._show_error)
        QThreadPool.globalInstance().start(task)

    def _restore_actions(self) -> None:
        self._task = None
        self.btn_check.setEnabled(True)
        self.btn_refresh.setEnabled(True)

    def _show_error(self, error: BaseException) -> None:
        self._restore_actions()
        self.hint.setText("连通性检查失败。")
        QMessageBox.warning(self, "连通性检查失败", view.error_text(error))

    def _show_result(self, results) -> None:
        self._restore_actions()
        rows = []
        for provider_id, result in results:
            rows.extend(view.connection_rows(provider_id, result))
        self._fill(self.connection_table, rows)
        self.refresh()
        self.hint.setText("连通性检查完成。")

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()


__all__ = ["ModelsPage"]
