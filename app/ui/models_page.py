"""Models page: provider status, models and connectivity (GUI-1).

Shows what the AI layer knows locally — provider state, registered models,
the configured default — and, on request, runs the one network probe the
backend offers: :meth:`AIService.check_provider`. Nothing here constructs a
provider implicitly: the state and model lists come from the manager's
registry, and an instance is only created by the explicit connectivity check.

P1.3 adds the in-app API key route: the page can save a key for one
provider (typed into a masked field, never read back) and clear a saved one.
The environment always wins; after a save the manager refreshes the
provider, so the next AI request uses the new key without a restart.
The value never comes back out of the services — the page only ever asks
where the key comes from (env / saved / none).

P1.3-B joins the two: every check result names the key source the probe
used ("本次使用的 Key 来源"), the key controls are frozen while a check is in
flight, and a refused probe (a provider that cannot even be built) shows up
as a failed check row instead of an error dialog. A failed check never
touches the saved key.

The API key is never displayed. The page reports only the key's source.
"""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.exceptions import ProviderError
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

        # P1.3: save a key here instead of editing .env and restarting.
        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("API Key"))
        self.provider_combo = QComboBox()
        key_row.addWidget(self.provider_combo)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("粘贴 API Key（不显示明文）")
        key_row.addWidget(self.key_edit, 1)
        self.btn_save_key = QPushButton("保存 Key")
        self.btn_clear_key = QPushButton("清除已保存 Key")
        key_row.addWidget(self.btn_save_key)
        key_row.addWidget(self.btn_clear_key)
        layout.addLayout(key_row)
        self.key_hint = QLabel()
        self.key_hint.setWordWrap(True)
        layout.addWidget(self.key_hint)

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
        self.btn_save_key.clicked.connect(self._save_key_clicked)
        self.btn_clear_key.clicked.connect(self._clear_key_clicked)
        self.provider_combo.currentIndexChanged.connect(
            lambda _index: self._update_key_controls())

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

    def _selected_provider(self) -> str:
        text = self.provider_combo.currentText().strip()
        return text or "deepseek"

    def _saving_enabled(self) -> bool:
        return getattr(self._services, "credential_store", None) is not None

    def _update_key_controls(self) -> None:
        """Enable/disable the key controls from the services' own answer."""
        enabled = self._saving_enabled()
        provider_id = self._selected_provider()
        try:
            source = self._services.api_key_source(provider_id)
        except Exception:            # noqa: BLE001 - status is display only
            source = "none"
        self.key_hint.setText(view.api_key_hint(source, enabled))
        self.key_edit.setEnabled(enabled)
        self.btn_save_key.setEnabled(enabled)
        self.btn_clear_key.setEnabled(enabled and source == "saved")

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
        self._sync_provider_combo(provider_ids)
        self._update_key_controls()

    def _sync_provider_combo(self, provider_ids) -> None:
        """Keep the combo equal to the providers; never clear a selection."""
        current = self.provider_combo.currentText()
        wanted = [str(pid) for pid in provider_ids]
        if [self.provider_combo.itemText(i)
                for i in range(self.provider_combo.count())] == wanted:
            return
        self.provider_combo.blockSignals(True)
        try:
            self.provider_combo.clear()
            self.provider_combo.addItems(wanted)
            if current in wanted:
                self.provider_combo.setCurrentText(current)
        finally:
            self.provider_combo.blockSignals(False)

    def _refresh_clicked(self) -> None:
        self.refresh()
        self.hint.setText("状态已刷新。")

    # ------------------------------------------------------------------
    # P1.3: save / clear the key (hot reload after the manager refresh)
    # ------------------------------------------------------------------
    def _save_key_clicked(self) -> None:
        provider_id = self._selected_provider()
        api_key = self.key_edit.text()
        try:
            self._services.save_api_key(provider_id, api_key)
        except Exception as error:   # noqa: BLE001 - shown as a code
            self.hint.setText("保存 API Key 失败：" +
                              view.key_error_text(error))
            return
        finally:
            # The typed value is not kept in the widget once it is handled.
            self.key_edit.clear()
        self.refresh()
        # P1.3-B: the verified source after the save, plus the one step that
        # proves the new key works. Never the value.
        self.hint.setText(view.save_check_hint(
            provider_id, self._services.api_key_source(provider_id)))

    def _clear_key_clicked(self) -> None:
        provider_id = self._selected_provider()
        answer = QMessageBox.question(
            self, "清除已保存的 API Key",
            "确定要删除本应用为 {} 保存的 API Key 吗？".format(provider_id))
        if answer != QMessageBox.Yes:
            return
        try:
            removed = self._services.clear_api_key(provider_id)
        except Exception as error:   # noqa: BLE001 - shown as a code
            self.hint.setText("清除 API Key 失败：" +
                              view.key_error_text(error))
            return
        self.refresh()
        self.hint.setText(
            "已清除保存的 API Key。" if removed
            else "没有找到已保存的 API Key，无需清除。")

    def _check_clicked(self) -> None:
        if self._task is not None and not self._task.finished:
            self.hint.setText("连通性检查正在执行，请等待完成。")
            return
        provider_ids = self._services.provider_ids()
        # P1.3-B: freeze the key controls for the duration of the probe, and
        # read the source at the same moment — the one answer the result
        # carries is the one the user sees while it is frozen.
        sources = {provider_id: self._key_source(provider_id)
                   for provider_id in provider_ids}
        self._set_checking(True)
        self.hint.setText("正在检查连通性…")

        def work():
            return [(provider_id,
                     self._stamp(self._run_check(provider_id),
                                 sources.get(provider_id, "none")))
                    for provider_id in provider_ids]


        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(self._show_result)
        task.signals.failed.connect(self._show_error)
        QThreadPool.globalInstance().start(task)

    def _run_check(self, provider_id: str):
        """One provider's probe, as a result dict (runs on the worker)."""
        try:
            return self._services.check_provider(provider_id)
        except ProviderError:
            # A provider that cannot even be built (not configured, a bad
            # base URL) is reported by its state — never the exception text.
            return {"ok": False, "error": self._state_code(provider_id)}
        # Any other failure is a bug in the call path: ``_show_error``
        # reports it, exactly as before.

    def _key_source(self, provider_id: str) -> str:
        try:
            return self._services.api_key_source(provider_id)
        except Exception:            # noqa: BLE001 - display only
            return "none"

    def _state_code(self, provider_id: str) -> str:
        try:
            state = self._services.provider_state(provider_id)
            code = getattr(state, "value", state)
            return str(code) if code else "connection_check_failed"
        except Exception:            # noqa: BLE001 - display only
            return "connection_check_failed"

    @staticmethod
    def _stamp(result, source: str):
        """Make sure the result names its key source (one dict copy).

        A manager that stamps itself (``ProviderManager.check_connection``)
        is believed: its answer is re-read after the probe, so it is never
        older than the one read here.
        """
        if isinstance(result, dict) and "api_key_source" not in result:
            return {**result, "api_key_source": source}
        return result

    def _set_checking(self, checking: bool) -> None:
        """The actions and key controls while a check is in flight."""
        self.btn_check.setEnabled(not checking)
        self.btn_refresh.setEnabled(not checking)
        self.provider_combo.setEnabled(not checking)
        if checking:
            self.key_edit.setEnabled(False)
            self.btn_save_key.setEnabled(False)
            self.btn_clear_key.setEnabled(False)
        else:
            self._update_key_controls()

    def _restore_actions(self) -> None:
        self._task = None
        self._set_checking(False)

    def _show_error(self, error: BaseException) -> None:
        self._restore_actions()
        self.hint.setText("连通性检查失败。")
        QMessageBox.warning(self, "连通性检查失败", view.error_text(error))

    def _show_result(self, results) -> None:
        self._restore_actions()
        rows = []
        lines = []
        for provider_id, result in results:
            rows.extend(view.connection_rows(provider_id, result))
            source = (result.get("api_key_source")
                      if isinstance(result, dict) else None)
            lines.append(view.connection_source_line(provider_id, source))
        self._fill(self.connection_table, rows)
        self.refresh()
        self.hint.setText("连通性检查完成。" + " ".join(lines) +
                          "检查失败不影响已保存的配置。")

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()


__all__ = ["ModelsPage"]
