"""Code analysis page: locate, references, impact and checked AI advice.

The page is a thin shell over the F3 services:

1. :meth:`AppServices.analyze_project` runs the local pass (F3-A index +
   F3-B locate / graph / impact) on a worker thread and fills the 定位结果,
   引用关系 and 影响分析 tabs;
2. :meth:`AppServices.advise_code` asks the advisor (F3-C) for modification
   advice over the same files and fills 修改建议, 未知项 and 运行信息.

Everything the page shows comes from those two services; nothing is
prompted, parsed or checked here — the advisor owns all of that. Results
live in this page's memory only (``self._local`` / ``self._advice``):
nothing is persisted, and no diff is ever applied, written or run. The
diff views carry the fixed “仅供查看” label and offer no button that could
act on them.

Session rules (the same the assistant follows):

* one request at a time; switching the project while a request runs
  cancels that request's result (a stale answer belongs to the old
  project);
* a real project switch (``ProjectState`` reason ``select`` / ``add``)
  clears the results; an ordinary list reload never does;
* failures show the stable error code through
  :func:`app.ui.presenters.analysis_error_text`, never exception text.
"""
from __future__ import annotations

import logging
import re
from typing import Any, List, Optional

from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .app_services import AppServices
from .background import BackgroundTask, is_stopping
from .project_state import ProjectState
from . import presenters as view

logger = logging.getLogger(__name__)

#: The idle hint (nothing has been analysed yet).
_IDLE_HINT = ("输入问题（可附文件名或符号名），点击“定位并分析”运行本地分析；"
              "点击“AI 修改建议”再请求模型。分析只读，不会修改项目文件。")

#: Tab indexes of the result widget, in display order.
TAB_LOCATE = 0
TAB_REFERENCES = 1
TAB_IMPACT = 2
TAB_ADVICE = 3
TAB_UNKNOWNS = 4
TAB_RUN = 5

#: Empty-state text of each tab, shown in its note label.
_EMPTY_NOTES = (
    "还没有分析结果。",       # 定位结果
    "还没有引用数据。",       # 引用关系
    "还没有影响分析。",       # 影响分析
    "还没有修改建议。",       # 修改建议
    "没有未知项。",           # 未知项
    "还没有运行信息。",       # 运行信息
)


def _split_requests(text: str) -> List[str]:
    """Split a comma/、-separated field into trimmed, unique requests."""
    seen, result = set(), []
    for part in re.split(r"[,，、;；]", str(text or "")):
        item = part.strip()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


class AnalysisPage(QWidget):
    """Choose a project, ask about code, show local facts and advice."""

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._shutdown = False        # the window is closing: never restart
        self._kind = ""               # "local" | "advice" while running
        self._local: Optional[dict] = None
        self._advice: Any = None
        self._texts: dict = {}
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
        layout.addLayout(row)

        question_row = QHBoxLayout()
        question_row.addWidget(QLabel("问题："))
        self.question_edit = QPlainTextEdit()
        self.question_edit.setPlaceholderText(
            "例如：读取项目文件时的路径校验在哪里？"
            "（可附文件名或符号名帮助定位）")
        self.question_edit.setMaximumHeight(72)
        question_row.addWidget(self.question_edit, 1)
        layout.addLayout(question_row)

        target_row = QHBoxLayout()
        target_row.addWidget(QLabel("分析文件："))
        self.files_edit = QLineEdit()
        self.files_edit.setPlaceholderText(
            "项目内相对路径，多个用逗号分隔，如 app/projects/file_access.py")
        target_row.addWidget(self.files_edit, 2)
        target_row.addWidget(QLabel("符号："))
        self.symbols_edit = QLineEdit()
        self.symbols_edit.setPlaceholderText(
            "可选，如 ProjectFileAccess.read_text")
        target_row.addWidget(self.symbols_edit, 1)
        layout.addLayout(target_row)

        action_row = QHBoxLayout()
        self.btn_local = QPushButton("定位并分析")
        self.btn_advice = QPushButton("AI 修改建议")
        action_row.addWidget(self.btn_local)
        action_row.addWidget(self.btn_advice)
        action_row.addStretch(1)
        layout.addLayout(action_row)

        self.hint = QLabel(_IDLE_HINT)
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        self.tabs = QTabWidget()
        # Notes are collected in tab order while the tabs are built, then
        # indexed by tab position (the same order as ``TAB_*``).
        self._pending_notes: List[QLabel] = []
        self.locate_table = self._table(
            ("位置", "行号", "符号", "类型", "得分", "依据"))
        self.tabs.addTab(self._tab(self.locate_table), "定位结果")

        self.reference_table = self._table(
            ("源码", "位置", "行号", "符号", "类型", "关系"))
        self.tabs.addTab(self._tab(self.reference_table), "引用关系")

        self.impact_table = self._table(("字段", "值"))
        self.tabs.addTab(self._tab(self.impact_table), "影响分析")

        advice_tab, self.advice_body = self._advice_tab()
        self.tabs.addTab(advice_tab, "修改建议")

        self.unknown_table = self._table(("未知项", "证据等级", "依据"))
        self.tabs.addTab(self._tab(self.unknown_table), "未知项")

        self.run_table = self._table(("字段", "值"))
        self.tabs.addTab(self._tab(self.run_table), "运行信息")

        self._notes = {index: note for index, note in
                       enumerate(self._pending_notes)}
        for index, text in enumerate(_EMPTY_NOTES):
            self._notes[index].setText(text)
        layout.addWidget(self.tabs, 1)

        self.btn_local.clicked.connect(self._local_clicked)
        self.btn_advice.clicked.connect(self._advice_clicked)
        self.project_box.currentIndexChanged.connect(self._on_choice)

    @staticmethod
    def _table(headers) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(list(headers))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setWordWrap(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for column in range(1, len(headers)):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        return table

    def _tab(self, table: QTableWidget) -> QWidget:
        """A table with a note label above it (the tab's own status)."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel("")
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(table, 1)
        self._pending_notes.append(note)
        return page

    def _advice_tab(self):
        """The 修改建议 tab: header, problem text, then one block per item."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        note = QLabel(_EMPTY_NOTES[TAB_ADVICE])
        note.setObjectName("Hint")
        note.setWordWrap(True)
        layout.addWidget(note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.advice_layout = QVBoxLayout(body)
        self.advice_layout.setContentsMargins(4, 4, 4, 4)
        self.advice_layout.setSpacing(10)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self._pending_notes.append(note)
        return page, body

    @staticmethod
    def _fill(table: QTableWidget, rows) -> None:
        table.setRowCount(0)
        for row in rows:
            table.insertRow(table.rowCount())
            for column, cell in enumerate(row):
                table.setItem(table.rowCount() - 1, column,
                              QTableWidgetItem(str(cell)))

    def _clear_advice_view(self) -> None:
        """Remove every advice block from the scroll body."""
        while self.advice_layout.count():
            item = self.advice_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    # ------------------------------------------------------------------
    # Projects (shared state — same rules as the other pages)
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

    def add_texts(self, texts: Any) -> None:
        """Keep the source lines the local pass read (memory only).

        The 引用关系 tab shows the source line of each mention when it has
        the file text; the page never reads a file itself, so the only
        text it can show is what a service already read.
        """
        if isinstance(texts, dict):
            self._texts = dict(texts)

    def _current_project(self) -> Optional[int]:
        data = self.project_box.currentData()
        return int(data) if isinstance(data, int) else None

    def _on_choice(self, _index: int = -1) -> None:
        """The user picked a project here: switch, and tell the others."""
        project_id = self._current_project()
        if project_id is not None:
            self._state.select(project_id)
        if project_id != self._project_id:
            self._cancel()
            self.clear_results()
            self._project_id = project_id

    def _on_global_project(self, project_id) -> None:
        """Another page changed the project.

        A user's choice or an addition clears the results — they belong to
        the previous project. A project that merely appears or disappears
        through a reload does not.
        """
        self._render_projects(self._state.current_id)
        selected = self._current_project()
        if selected != self._project_id:
            if self._state.reason in ("select", "add"):
                self._cancel()
                self.clear_results()
            self._project_id = selected

    # ------------------------------------------------------------------
    # Results (memory only)
    # ------------------------------------------------------------------
    def clear_results(self) -> None:
        """Drop every displayed result; nothing was persisted to clear."""
        self._local = None
        self._advice = None
        self._texts = {}
        for table in (self.locate_table, self.reference_table,
                      self.impact_table, self.unknown_table, self.run_table):
            self._fill(table, [])
        self._reset_advice_tabs()
        for index, text in enumerate(_EMPTY_NOTES):
            self._notes[index].setText(text)
        if self._task is None:
            self.hint.setText(_IDLE_HINT)

    def _reset_advice_tabs(self) -> None:
        """Empty the two advice-only tabs and the advice scroll body."""
        self._advice = None
        self._clear_advice_view()
        self._fill(self.unknown_table, [])
        self._fill(self.run_table, [])
        self._notes[TAB_UNKNOWNS].setText(_EMPTY_NOTES[TAB_UNKNOWNS])
        self._notes[TAB_RUN].setText(_EMPTY_NOTES[TAB_RUN])
        self._notes[TAB_ADVICE].setText(_EMPTY_NOTES[TAB_ADVICE])
        # ``deleteLater`` only queues the removal: the queued deletes run
        # on the next event-loop turn, so the body is swept right away —
        # a cleared view must never keep the previous advice visible.
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    @property
    def local(self) -> Optional[dict]:
        return self._local

    @property
    def advice(self) -> Any:
        return self._advice

    # ------------------------------------------------------------------
    # Local pass
    # ------------------------------------------------------------------
    def _targets(self) -> tuple:
        """``(question, files, symbols, problem)`` from the input fields."""
        question = self.question_edit.toPlainText().strip()
        files = _split_requests(self.files_edit.text())
        symbols = _split_requests(self.symbols_edit.text())
        if not question and not files and not symbols:
            return question, files, symbols, "请输入问题，或指定要分析的文件 / 符号。"
        for path in files:
            if ":" in path or '"' in path or "\x00" in path:
                return question, files, symbols, f"分析文件路径无效：{path}"
        return question, files, symbols, ""

    def _busy(self) -> bool:
        # The task is released only when its result (or failure) is
        # rendered on the GUI thread, so ``_task`` alone means “a request
        # is pending”. ``BackgroundTask.finished`` is set by the worker
        # *before* the signal is delivered; a second click that lands in
        # that gap waits for the result instead of starting another one.
        return self._task is not None

    def _refuse_busy(self) -> bool:
        """Answer a click made while a request is pending.

        While the worker still runs the user is told to wait. In the short
        gap after it finished the hint is left alone: it already says the
        request is running, and the result is about to replace it.
        """
        if self._task is None:
            return False
        if not self._task.finished:
            self.hint.setText("分析正在进行，请等待完成。")
        return True

    def _local_clicked(self) -> None:
        if self._refuse_busy():
            return
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("没有可分析的项目，请先在“项目”页添加。")
            return
        question, files, symbols, problem = self._targets()
        if problem:
            self.hint.setText(problem)
            return
        self._set_running("local",
                          "正在运行本地分析（索引 / 定位 / 引用 / 影响）…"
                          "（不会阻塞界面）")
        project_id = int(project_id)
        work = lambda: self._services.analyze_project(
            project_id, question, files=files, symbols=symbols)
        self._start(work, self._show_local, self._show_error)

    def _show_local(self, result: Any) -> None:
        self._restore_actions()
        if self._stale():
            return
        if not isinstance(result, dict):
            self.hint.setText("本地分析返回了无法识别的结果。")
            return
        self._local = result
        self.add_texts(result.get("texts"))
        # The advice belongs to the files it was computed over; a new
        # local pass over other files replaces it.
        self._advice = None
        self._reset_advice_tabs()

        index = result.get("index")
        locate = result.get("locate")
        graph = result.get("graph")
        impact = result.get("impact")
        self._fill(self.locate_table, view.location_rows(locate))
        self._notes[TAB_LOCATE].setText(view.location_note(locate))
        self._fill(self.reference_table,
                   view.reference_rows(index, self._texts))
        self._notes[TAB_REFERENCES].setText(view.reference_note(index, graph))
        self._fill(self.impact_table, view.impact_rows(impact))

        analysed = len(getattr(index, "files", ()) or ())
        skipped = len(getattr(index, "skipped", ()) or ())
        message = f"本地分析完成：分析了 {analysed} 个文件"
        if skipped:
            message += f"，{skipped} 个文件未分析"
        if getattr(index, "truncated", False):
            message += f"（索引截断：{view.text(index.truncated_reason)}）"
        message += "。"
        self.hint.setText(message)

    # ------------------------------------------------------------------
    # Advice
    # ------------------------------------------------------------------
    def _advice_clicked(self) -> None:
        if self._refuse_busy():
            return
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("没有可分析的项目，请先在“项目”页添加。")
            return
        question, files, symbols, problem = self._targets()
        if problem:
            self.hint.setText(problem)
            return
        if not question:
            self.hint.setText("AI 修改建议需要一个问题，请先输入。")
            return
        model = self.model_box.currentData()
        self._set_running("advice",
                          "正在运行本地分析并请求模型给出修改建议…"
                          "（不会阻塞界面）")
        project_id = int(project_id)
        work = lambda: self._services.advise_code(
            project_id, question, model=model, file_paths=files,
            symbols=symbols)
        self._start(work, self._show_advice, self._show_error)

    def _show_advice(self, advice: Any) -> None:
        self._restore_actions()
        if self._stale():
            return
        try:
            self._render_advice(advice)
        except Exception as error:  # noqa: BLE001 - render failures
            # A render failure is a bug in the page, not an answer from the
            # service: it is logged and shown plainly, and the stable error
            # code (which the user could act on) is not implied.
            logger.warning("Advice could not be rendered: %s",
                           type(error).__name__)
            self.hint.setText("修改建议无法显示，请查看日志。")

    def _render_advice(self, advice: Any) -> None:
        self._advice = advice
        self._fill(self.run_table, view.run_info_rows(advice))
        self._notes[TAB_RUN].setText("")
        unknowns = getattr(advice, "unknowns", ()) or ()
        self._fill(self.unknown_table, view.unknown_rows(unknowns))
        self._notes[TAB_UNKNOWNS].setText(
            "" if unknowns else _EMPTY_NOTES[TAB_UNKNOWNS])

        self._clear_advice_view()
        header = self._table(("字段", "值"))
        header.setMaximumHeight(190)
        self._fill(header, view.advice_summary_rows(advice))
        self.advice_layout.addWidget(header)

        problem = QPlainTextEdit()
        problem.setObjectName("AdviceProblem")
        problem.setReadOnly(True)
        problem.setMaximumHeight(110)
        problem.setPlainText(view.advice_problem_text(advice))
        self.advice_layout.addWidget(problem)

        suggestions = getattr(advice, "suggestions", ()) or ()
        for number, suggestion in enumerate(suggestions, start=1):
            self.advice_layout.addWidget(
                self._suggestion_block(suggestion, number))
        if not suggestions:
            empty = QLabel("模型没有给出修改方案。")
            empty.setObjectName("Hint")
            self.advice_layout.addWidget(empty)
        self.advice_layout.addStretch(1)

        status = view.advice_status_text(advice)
        if suggestions:
            mismatched = sum(1 for item in suggestions
                             if getattr(item, "mismatches", ()))
            status += f"：{len(suggestions)} 条修改方案"
            if mismatched:
                status += f"，其中 {mismatched} 条含未通过校验的引用"
            status += "。diff 仅供查看，不会写入磁盘。"
        self._notes[TAB_ADVICE].setText(status)
        self.hint.setText(f"AI 修改建议完成（{view.advice_status_text(advice)}）。")
        self.tabs.setCurrentIndex(TAB_ADVICE)

    def _suggestion_block(self, suggestion: Any, number: int) -> QWidget:
        """One suggestion: its detail table, failed citations and diff views.

        The diff is a read-only text view with the fixed display-only
        label; no widget here offers to apply, save or run it.
        """
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel(view.suggestion_title(suggestion, number))
        title.setObjectName("PanelTitle")
        layout.addWidget(title)

        detail = self._table(("项", "内容"))
        self._fill(detail, view.suggestion_rows(suggestion))
        detail.setMinimumHeight(200)
        layout.addWidget(detail)

        mismatches = view.suggestion_mismatch_rows(suggestion)
        if mismatches:
            failed = QTableWidget(0, 2)
            failed.setHorizontalHeaderLabels(["未通过的引用", "内容"])
            failed.verticalHeader().setVisible(False)
            failed.setEditTriggers(QAbstractItemView.NoEditTriggers)
            failed.horizontalHeader().setSectionResizeMode(
                0, QHeaderView.ResizeToContents)
            failed.horizontalHeader().setSectionResizeMode(
                1, QHeaderView.Stretch)
            self._fill(failed, mismatches)
            failed.setMaximumHeight(120)
            layout.addWidget(failed)

        for snippet in getattr(suggestion, "snippets", ()) or ():
            layout.addWidget(self._diff_widget(snippet))

        note = view.suggestion_advice_text(suggestion)
        if note:
            advice_label = QLabel(note)
            advice_label.setObjectName("Hint")
            advice_label.setWordWrap(True)
            layout.addWidget(advice_label)
        return block

    @staticmethod
    def _diff_widget(snippet: Any) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        label = QLabel(view.DIFF_DISPLAY_ONLY)
        label.setObjectName("PanelTitle")
        layout.addWidget(label)
        text = QPlainTextEdit()
        text.setObjectName("DiffView")
        text.setReadOnly(True)
        text.setLineWrapMode(QPlainTextEdit.NoWrap)
        text.setPlainText(view.diff_view(snippet))
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        text.setFont(font)
        text.setMinimumHeight(150)
        text.setMaximumHeight(320)
        layout.addWidget(text)
        return box

    # ------------------------------------------------------------------
    # Background execution
    # ------------------------------------------------------------------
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
        """A result that must not be shown: the window is closing."""
        return self._shutdown or is_stopping()

    def _set_running(self, kind: str, message: str) -> None:
        self._kind = kind
        self._set_controls(False)
        self.hint.setText(message)

    def _set_controls(self, enabled: bool) -> None:
        for widget in (self.btn_local, self.btn_advice, self.project_box,
                       self.model_box, self.question_edit, self.files_edit,
                       self.symbols_edit):
            widget.setEnabled(enabled)

    def _restore_actions(self) -> None:
        self._task = None
        self._kind = ""
        self._set_controls(True)

    def _cancel(self) -> None:
        """Drop the running request: its result will not be shown.

        Only the *display* is stopped. ``BackgroundTask.cancel`` would also
        flip the one process-wide shutdown event every page shares (that is
        what closing the window must do), so switching projects never calls
        it: the late result is simply disconnected from this page.
        """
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
        message = view.analysis_error_text(error)
        self.hint.setText(f"分析失败：{message}")
        QMessageBox.warning(self, "代码分析失败", message)

    # ------------------------------------------------------------------
    def close(self) -> None:
        """The window is closing: cancel the task and refuse to restart one.

        The page outlives its window (tests keep it), so the flag matters:
        without it a cancelled result and a later click would race.
        """
        self._shutdown = True
        if self._task is not None:
            self._task.cancel()


__all__ = ["AnalysisPage"]
