"""「代码修改 Code Changes」：user-confirmed file changes (Task F4-A / A4).

The page is the only place in the application that can write a project
file. Its flow is deliberately narrow:

1. a change arrives as a :class:`ModificationPlan` — either from a
   suggestion chosen on the 「代码分析」 page, or built here from a pasted
   suggestion's diff — and the complete diff is shown read-only;
2. the user ticks “我已查看完整修改内容” in the confirmation dialog; only
   then is the apply button live;
3. the write runs in the background through ``AppServices`` and the result
   states whether the content was read back (``verified``) or why not;
4. “撤销上次修改” restores the last write of this session, and refuses if
   the file has changed since.

Nothing here calls the model: the model's text became a plan in the
advisor's own flow. The page keeps no state on disk beyond the file the
user confirmed.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..projects.modification.models import (
    CODE_PLAN_NO_DIFF,
    ModificationPlan,
    ModificationRefusal,
)
from . import presenters as view
from .app_services import AppServices
from .background import BackgroundTask, is_stopping
from .project_state import ProjectState

logger = logging.getLogger(__name__)

_IDLE_HINT = ("从「代码分析」页选择一条已校验的修改建议，或在这里粘贴该建议的 "
              "diff 生成修改计划。写入前会显示完整 diff 并要求确认。")
_CONFIRM_TEXT = "我已查看完整修改内容"


class ConfirmWriteDialog(QDialog):
    """The explicit confirmation before a project file is replaced."""

    def __init__(self, plan: ModificationPlan, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("确认写入项目文件")
        layout = QVBoxLayout(self)
        message = QLabel(
            f"将写入项目文件：{plan.path}\n"
            f"行数：{plan.original_lines} → {plan.new_lines}"
            f"（{plan.line_delta:+d}）\n"
            f"行尾：{view.line_ending_text(plan.line_ending)}")
        message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(message)
        warn = QLabel("写入会替换该文件的现有内容；如文件在你查看后被其他程序修改，"
                      "写入会被拒绝。")
        warn.setWordWrap(True)
        warn.setObjectName("Hint")
        layout.addWidget(warn)
        self.check = QCheckBox(_CONFIRM_TEXT)
        layout.addWidget(self.check)
        self.buttons = QDialogButtonBox()
        self.apply_button = self.buttons.addButton(
            "应用修改", QDialogButtonBox.AcceptRole)
        self.buttons.addButton("取消", QDialogButtonBox.RejectRole)
        self.apply_button.setEnabled(False)
        self.check.toggled.connect(self.apply_button.setEnabled)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def confirmed(self) -> bool:
        return self.result() == QDialog.Accepted and self.check.isChecked()


class ChangesPage(QWidget):
    """Show a modification plan, confirm it, write it, undo it."""

    #: The confirmation dialog; a test substitutes a scripted subclass.
    _dialog_cls = ConfirmWriteDialog

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._shutdown = False
        self._kind = ""               # "apply" | "undo" while running
        self._plan: Optional[ModificationPlan] = None
        self._outcome: Any = None
        self._project_id: Optional[int] = None
        self._state = state if state is not None else ProjectState(services)
        self._setup_ui()
        self.refresh_projects(everywhere=state is None)
        if state is not None:
            state.changed.connect(self._on_global_project)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("项目："))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(240)
        row.addWidget(self.project_box, 1)
        layout.addLayout(row)

        source = QHBoxLayout()
        source.addWidget(QLabel("建议 diff："))
        self.diff_edit = QPlainTextEdit()
        self.diff_edit.setPlaceholderText(
            "粘贴「代码分析」中一条修改建议的 diff（--- a/文件 ... @@ ...），"
            "生成修改计划。")
        self.diff_edit.setMaximumHeight(140)
        source.addWidget(self.diff_edit, 1)
        layout.addLayout(source)

        target = QHBoxLayout()
        target.addWidget(QLabel("依据文件（可选）："))
        self.files_edit = QLineEdit()
        self.files_edit.setPlaceholderText(
            "diff 里已写明文件时可留空；多个用逗号分隔")
        target.addWidget(self.files_edit, 1)
        layout.addLayout(target)

        action = QHBoxLayout()
        self.btn_plan = QPushButton("生成修改计划")
        self.btn_apply = QPushButton("应用此修改")
        self.btn_apply.setEnabled(False)
        self.btn_undo = QPushButton("撤销上次修改")
        self.btn_undo.setEnabled(False)
        action.addWidget(self.btn_plan)
        action.addWidget(self.btn_apply)
        action.addWidget(self.btn_undo)
        action.addStretch(1)
        layout.addLayout(action)

        self.hint = QLabel(_IDLE_HINT)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        self.plan_title = QLabel("尚未生成修改计划")
        self.plan_title.setObjectName("PanelTitle")
        self.plan_title.setWordWrap(True)
        layout.addWidget(self.plan_title)

        self.summary_table = view.simple_rows_widget(
            (("目标文件", ""), ("内容哈希（写入前）", ""),
             ("内容哈希（写入后）", ""), ("行尾", ""), ("来源", "")))
        layout.addWidget(self.summary_table)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        title = QLabel("完整修改内容（只读）")
        title.setObjectName("PanelTitle")
        body_layout.addWidget(title)
        self.diff_view = QPlainTextEdit()
        self.diff_view.setObjectName("DiffView")
        self.diff_view.setReadOnly(True)
        self.diff_view.setLineWrapMode(QPlainTextEdit.NoWrap)
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        self.diff_view.setFont(font)
        body_layout.addWidget(self.diff_view, 1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.result_label.setObjectName("Hint")
        layout.addWidget(self.result_label)

        self.btn_plan.clicked.connect(self._plan_clicked)
        self.btn_apply.clicked.connect(self._apply_clicked)
        self.btn_undo.clicked.connect(self._undo_clicked)
        self.project_box.currentIndexChanged.connect(self._on_choice)

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    def refresh_projects(self, *, everywhere: bool = True) -> None:
        if everywhere:
            self._state.refresh()
        else:
            self._state.reload()
        self._render_projects(self._state.current_id)
        if self._state.error:
            self.hint.setText(self._state.error)
        self._project_id = self._current_project()
        self._undo_state()

    def _render_projects(self, project_id: Optional[int]) -> None:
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

    def _current_project(self) -> Optional[int]:
        data = self.project_box.currentData()
        return int(data) if isinstance(data, int) else None

    def _on_choice(self, _index: int = -1) -> None:
        """The user picked a project here: switch, and drop the old plan."""
        project_id = self._current_project()
        if project_id is not None:
            self._state.select(project_id)
        if project_id != self._project_id:
            self._cancel()
            self._drop_plan()
            self._project_id = project_id
        self._undo_state()

    def _on_global_project(self, project_id) -> None:
        """Another page changed the project: a plan for the old one is void.

        A reload that only renames or reorders keeps the plan; a user's
        choice or an addition clears it (``ProjectState.reason``).
        """
        self._render_projects(self._state.current_id)
        selected = self._current_project()
        if selected != self._project_id:
            if self._state.reason in ("select", "add"):
                self._cancel()
                self._drop_plan()
            self._project_id = selected
        self._undo_state()

    # ------------------------------------------------------------------
    # The plan
    # ------------------------------------------------------------------
    @property
    def plan(self) -> Optional[ModificationPlan]:
        return self._plan

    @property
    def outcome(self) -> Any:
        return self._outcome

    def _drop_plan(self) -> None:
        self._plan = None
        self.diff_view.setPlainText("")
        self.plan_title.setText("尚未生成修改计划")
        self.summary_table.set_values({"目标文件": "", "内容哈希（写入前）": "",
                                       "内容哈希（写入后）": "", "行尾": "",
                                       "来源": ""})
        self.btn_apply.setEnabled(False)
        if self._task is None:
            self.hint.setText(_IDLE_HINT)

    def _plan_clicked(self) -> None:
        if self._busy():
            self._refuse_busy()
            return
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("请先选择项目。")
            return
        raw = self.diff_edit.toPlainText().strip()
        if not raw:
            self.hint.setText("请粘贴一条修改建议 diff。")
            return
        files = [part.strip() for part in self.files_edit.text().split(",")
                 if part.strip()]
        if not files:
            self.hint.setText("请填写 diff 对应的依据文件（项目内相对路径）。")
            return
        self._set_running("plan", "正在生成修改计划…")
        self._start(
            lambda: self._services.plan_pasted_modification(
                project_id, raw, files),
            self._show_plan, self._show_error)

    def accept_plan(self, plan: Any, *, project_id: Optional[int] = None
                    ) -> None:
        """Show a plan handed over by another page (the analysis page)."""
        if project_id is not None and project_id != self._project_id:
            index = self.project_box.findData(project_id)
            if index >= 0:
                self.project_box.setCurrentIndex(index)
        self._show_plan(plan)

    def _show_plan(self, value: Any) -> None:
        self._restore_actions()
        if self._stale():
            return
        self._outcome = None
        self.result_label.setText("")
        if isinstance(value, ModificationRefusal):
            self._drop_plan()
            self.hint.setText(view.plan_refusal_text(value))
            return
        if not isinstance(value, ModificationPlan):
            self._drop_plan()
            self.hint.setText("修改计划无法生成，请重新分析后重试。")
            return
        self._plan = value
        self.plan_title.setText(
            f"修改计划：{value.path}（{value.original_lines} → "
            f"{value.new_lines} 行）")
        self.summary_table.set_values({
            "目标文件": value.path,
            "内容哈希（写入前）": value.sha256_before,
            "内容哈希（写入后）": value.sha256_after,
            "行尾": view.line_ending_text(value.line_ending),
            "来源": value.suggestion_title or "（本页生成）",
        })
        self.diff_view.setPlainText(value.unified_diff)
        self.btn_apply.setEnabled(True)
        self.hint.setText("已生成修改计划。点「应用此修改」后需在确认对话框中"
                          "勾选确认项才会写入。")

    # ------------------------------------------------------------------
    # Applying
    # ------------------------------------------------------------------
    def _apply_clicked(self) -> None:
        if self._busy():
            self._refuse_busy()
            return
        plan = self._plan
        project_id = self._current_project()
        if plan is None or project_id is None:
            self.hint.setText("请先生成修改计划。")
            return
        dialog = type(self)._dialog_cls(plan, self)
        try:
            dialog.exec()
        except Exception:  # noqa: BLE001 - no confirmation, no write
            # A confirmation that cannot run is a refusal: the target must
            # never be written without the user having ticked the box.
            logger.exception("the write confirmation dialog failed")
            accepted = False
        else:
            accepted = dialog.confirmed()
        finally:
            dialog.deleteLater()
        if not accepted:
            self.hint.setText("已取消：没有写入任何文件。")
            return
        # The one place in the application that writes a project file.
        self._set_running("apply", "正在写入并回验…")
        self._start(
            lambda: self._services.apply_modification(project_id, plan),
            self._show_outcome, self._show_error)

    def _show_outcome(self, outcome: Any) -> None:
        self._restore_actions()
        if self._stale():
            return
        self._outcome = outcome
        self.result_label.setText(view.apply_outcome_text(outcome))
        if getattr(outcome, "written", False):
            self.hint.setText("写入完成，结果见下方。")
        else:
            self.hint.setText("写入未完成。请查看下方原因；"
                              "如文件已在审查后被修改，请重新分析。")
        self._undo_state()

    # ------------------------------------------------------------------
    # Undo
    # ------------------------------------------------------------------
    def _undo_state(self) -> None:
        if self._busy():
            self.btn_undo.setEnabled(False)
            return
        available = False
        if self._project_id is not None:
            try:
                available = self._services.can_undo_last_write(
                    self._project_id)
            except Exception:  # noqa: BLE001 - no undo is a fair default
                available = False
        self.btn_undo.setEnabled(available)

    def _undo_clicked(self) -> None:
        if self._busy():
            self._refuse_busy()
            return
        project_id = self._current_project()
        if project_id is None:
            return
        self._set_running("undo", "正在撤销上次修改…")
        self._start(
            lambda: self._services.undo_last_write(project_id),
            self._show_undo, self._show_error)

    def _show_undo(self, outcome: Any) -> None:
        self._restore_actions()
        if self._stale():
            return
        self._outcome = outcome
        self.result_label.setText(view.undo_outcome_text(outcome))
        self.hint.setText("已撤销上次修改。" if getattr(outcome, "undone",
                                                     False)
                          else "未能撤销：文件已变化或没有可撤销的写入。")
        self._drop_plan()
        self._undo_state()

    # ------------------------------------------------------------------
    # Background execution
    # ------------------------------------------------------------------
    def _busy(self) -> bool:
        return self._task is not None

    def _refuse_busy(self) -> None:
        if self._task is not None:
            self.hint.setText("正在处理上一个请求，请稍候。")

    def _start(self, work, on_done, on_failed) -> None:
        if self._shutdown or is_stopping():
            self._restore_actions()
            return
        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(on_done)
        task.signals.failed.connect(on_failed)
        QThreadPool.globalInstance().start(task)

    def _stale(self) -> bool:
        return self._shutdown or is_stopping()

    def _set_running(self, kind: str, message: str) -> None:
        self._kind = kind
        self._set_controls(False)
        self.hint.setText(message)

    def _set_controls(self, enabled: bool) -> None:
        for widget in (self.btn_plan, self.project_box, self.diff_edit,
                       self.files_edit):
            widget.setEnabled(enabled)
        if not enabled:
            self.btn_apply.setEnabled(False)
            self.btn_undo.setEnabled(False)

    def _restore_actions(self) -> None:
        self._task = None
        self._kind = ""
        self._set_controls(True)
        self.btn_apply.setEnabled(self._plan is not None)

    def _cancel(self) -> None:
        """Drop the running request's display without touching the shared
        shutdown event (see ``AnalysisPage._cancel``)."""
        task = self._task
        if task is not None:
            for signal in (task.signals.completed, task.signals.failed):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
        self._restore_actions()

    def _show_error(self, error: BaseException) -> None:
        self._restore_actions()
        if self._stale():
            return
        message = view.changes_error_text(error)
        self.hint.setText(f"操作失败：{message}")
        self.result_label.setText(message)

    # ------------------------------------------------------------------
    def close(self) -> None:
        self._shutdown = True
        if self._task is not None:
            self._task.cancel()


__all__ = ["ChangesPage", "ConfirmWriteDialog"]
