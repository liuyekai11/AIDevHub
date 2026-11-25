"""AI assistant page: ask questions about the selected project (Task F1).

The page is a thin shell: it collects the project, the model and the
question, runs :meth:`AppServices.ask` on a worker thread (see
:mod:`app.ui.background`) and renders the answer with the facts the turn
carries. No prompt is built here — :mod:`app.projects.assistant` owns it.

Session rules, all enforced in ``_clear_session``:

* a finished turn is kept in memory only (nothing is persisted);
* sending is refused while a request runs (one request at a time);
* switching project or pressing “新建会话” drops the transcript and the
  history, so one project's conversation never leaks into another.

UI V2: the page is embedded in the window's right column and shares the
workbench's :class:`ProjectState`. A project chosen on another page is
followed here, and a real project switch still means a new session — but
an ordinary reload of the list never does, even when the very first
project is filled in automatically.

Task F2 adds two optional attachment fields — project-relative file paths
and search keywords — passed to the service with the question. The page
does no file reading itself: the project's file access layer validates,
bounds and reads everything, and reports per-request failures on the turn.
"""
from __future__ import annotations

import re
from typing import Any, List, Optional

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..projects.assistant import AssistantMessage, AssistantTurn
from .app_services import AppServices
from .background import BackgroundTask
from .project_state import ProjectState
from . import presenters as view


_MATERIALS_IDLE_HINT = ("可选：附加文件内容或搜索结果会作为材料随本轮问题发送；"
                        "材料只读，不会修改项目文件。")


def _split_requests(text: str) -> List[str]:
    """Split a comma/、-separated field into trimmed, unique requests."""
    seen, result = set(), []
    for part in re.split(r"[,，、;；]", str(text or "")):
        item = part.strip()
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


class AssistantPage(QWidget):
    """Choose a project, model and ask questions about it."""

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._turns: List[AssistantTurn] = []
        self._project_id: Optional[int] = None
        self._pending_question: str = ""
        self._state = state if state is not None else ProjectState(services)
        # UI V2: inside the window the page is built with a parent; a page
        # built on its own (no parent: tests, scripts) keeps GUI-1's row.
        # ``parentWidget()`` is already set by ``super().__init__`` above, so
        # the constructor's argument is what tells the two apart.
        self._narrow = parent is not None
        self._setup_ui()
        self.refresh_projects(everywhere=state is None)
        if state is not None:
            state.changed.connect(self._on_global_project)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)

        # UI V2: the workbench embeds this page in its ~350 px right column,
        # where one row cannot hold the project, the model and both buttons.
        # A page built on its own keeps the GUI-1 single row.
        narrow = self._narrow

        row = QHBoxLayout()
        row.addWidget(QLabel("项目："))
        self.project_box = QComboBox()
        if not narrow:
            self.project_box.setMinimumWidth(260)
        row.addWidget(self.project_box, 1)
        if narrow:
            # The model and the buttons go on a row of their own; the
            # stretch keeps the narrow project box from eating the row.
            row.addStretch(1)
            layout.addLayout(row)
            row = QHBoxLayout()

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

        self.btn_new = QPushButton("新建会话")
        self.btn_send = QPushButton("发送")
        row.addWidget(self.btn_new)
        row.addWidget(self.btn_send)
        layout.addLayout(row)

        self.hint = QLabel("选择项目后输入问题；回答只依据该项目的已存上下文。")
        self.hint.setWordWrap(narrow)   # the column is ~350 px wide
        layout.addWidget(self.hint)

        if narrow:
            # Two fields on one line leave each ~130 px: they are stacked
            # in the panel, and the idle hint below them is hidden there
            # (it repeats what the placeholder text already says).
            materials = QVBoxLayout()
            materials_row = QHBoxLayout()
            materials_row.addWidget(QLabel("附加文件："))
            self.files_edit = QLineEdit()
            self.files_edit.setPlaceholderText(
                "项目内相对路径，多个用逗号分隔，如 app/main.py, README.md")
            materials_row.addWidget(self.files_edit, 1)
            materials.addLayout(materials_row)
            keyword_row = QHBoxLayout()
            keyword_row.addWidget(QLabel("搜索关键词："))
            self.keywords_edit = QLineEdit()
            self.keywords_edit.setPlaceholderText(
                "在项目文本中搜索，多个用逗号分隔")
            keyword_row.addWidget(self.keywords_edit, 1)
            materials.addLayout(keyword_row)
            self.materials_hint = QLabel(_MATERIALS_IDLE_HINT)
            self.materials_hint.setWordWrap(True)
            self.materials_hint.setVisible(False)
        else:
            materials = QHBoxLayout()
            materials.addWidget(QLabel("附加文件："))
            self.files_edit = QLineEdit()
            self.files_edit.setPlaceholderText(
                "项目内相对路径，多个用逗号分隔，如 app/main.py, README.md")
            materials.addWidget(self.files_edit, 2)
            materials.addWidget(QLabel("搜索关键词："))
            self.keywords_edit = QLineEdit()
            self.keywords_edit.setPlaceholderText(
                "在项目文本中搜索，多个用逗号分隔")
            materials.addWidget(self.keywords_edit, 1)
            self.materials_hint = QLabel(_MATERIALS_IDLE_HINT)
            self.materials_hint.setWordWrap(True)
        layout.addLayout(materials)
        layout.addWidget(self.materials_hint)
        self._materials_idle = _MATERIALS_IDLE_HINT

        splitter = QSplitter(Qt.Vertical)
        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(False)
        self.transcript.setPlaceholderText("对话记录")
        splitter.addWidget(self.transcript)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "输入问题，例如：这个项目的入口在哪里？"
            "（Ctrl+Enter 发送）")
        self.input.setMinimumHeight(90)
        splitter.addWidget(self.input)
        # Ctrl+Enter sends; plain Enter inserts a newline as usual.
        self._send_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self.input)
        self._send_shortcut.setContext(Qt.WidgetShortcut)
        self._send_shortcut.activated.connect(self._send_clicked)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)

        self.btn_send.clicked.connect(self._send_clicked)
        self.btn_new.clicked.connect(self.new_session)
        self.project_box.currentIndexChanged.connect(self._on_project_changed)

    # ------------------------------------------------------------------
    # Projects
    # ------------------------------------------------------------------
    def refresh_projects(self, *, everywhere: bool = True) -> None:
        """Reload the project list, keeping the session on an ordinary reload.

        A refresh never starts a new session. Only a project switch the
        *user* made (here or on another page) does, and that arrives through
        :meth:`_on_project_changed` / :meth:`_on_global_project`; the
        automatic pick of the first project after an empty list is a load,
        not a switch, so it keeps a transcript written before any project
        was known.
        """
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

    def _current_project(self) -> Optional[int]:
        data = self.project_box.currentData()
        return int(data) if isinstance(data, int) else None

    def _on_project_changed(self, _index: int = -1) -> None:
        """The user picked a project here: switch, and tell the others."""
        project_id = self._current_project()
        if project_id is not None:
            self._state.select(project_id)
        if project_id != self._project_id:
            self.new_session()
        self._project_id = project_id

    def _on_global_project(self, project_id) -> None:
        """Another page changed the project.

        A user's choice starts a new session; a project that appears or
        disappears through a reload does not by itself. The selection is
        always followed.
        """
        self._render_projects(self._state.current_id)
        selected = self._current_project()
        if selected != self._project_id:
            if self._state.reason in ("select", "add"):
                self.new_session()
            self._project_id = selected

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------
    @property
    def turns(self) -> List[AssistantTurn]:
        return list(self._turns)

    def new_session(self) -> None:
        """Drop the transcript, the in-memory history and attachments."""
        self._turns = []
        self.transcript.clear()
        self.input.clear()
        self.files_edit.clear()
        self.keywords_edit.clear()
        self._set_materials_idle()
        self.hint.setText("新会话已开始；历史只保存在本次会话中。")

    def _history(self) -> List[AssistantMessage]:
        return [turn.as_message() for turn in self._turns]

    def _set_materials_idle(self) -> None:
        """Back to the idle text; hidden in the narrow workbench column."""
        self.materials_hint.setText(self._materials_idle)
        if self._narrow:
            self.materials_hint.setVisible(False)

    def _render(self) -> None:
        self.transcript.setPlainText(view.chat_transcript(self._turns))
        bar = self.transcript.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------
    def _busy(self) -> bool:
        return self._task is not None and not self._task.finished

    def _attachment_requests(self) -> tuple:
        """The two attachment fields, split into requests and validated.

        Returns ``(file_paths, keywords, problem)``. A path with a quote or
        drive letter is refused here so the user is told before a request
        is made; everything else (existence, size, containment) is decided
        by the project's file access layer.
        """
        files = _split_requests(self.files_edit.text())
        keywords = _split_requests(self.keywords_edit.text())
        for path in files:
            if ":" in path or '"' in path or "\x00" in path:
                return files, keywords, f"附加文件路径无效：{path}"
        for keyword in keywords:
            if "\x00" in keyword:
                return files, keywords, "搜索关键词包含非法字符。"
        return files, keywords, ""

    def _send_clicked(self) -> None:
        if self._busy():
            self.hint.setText("上一个问题还在回答，请稍候。")
            return
        project_id = self._current_project()
        if project_id is None:
            self.hint.setText("没有可选项目，请先在“项目”页添加。")
            return
        question = self.input.toPlainText().strip()
        if not question:
            self.hint.setText("请输入问题。")
            return
        files, keywords, problem = self._attachment_requests()
        if problem:
            self.hint.setText(problem)
            return
        model = self.model_box.currentData()
        history = self._history()
        self.input.clear()
        self._pending_question = question
        self._set_sending(True)
        if files or keywords:
            self.hint.setText(
                f"正在读取项目上下文和 {len(files)} 个附加文件 / "
                f"{len(keywords)} 组关键词并请求模型…（不会阻塞界面）")
        else:
            self.hint.setText("正在读取项目上下文并请求模型…（不会阻塞界面）")

        work = lambda: self._services.ask(
            project_id, question, history=history, model=model,
            file_paths=files, search_keywords=keywords)
        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(self._show_turn)
        task.signals.failed.connect(self._show_error)
        QThreadPool.globalInstance().start(task)

    def _set_sending(self, sending: bool) -> None:
        self.btn_send.setEnabled(not sending)
        self.btn_new.setEnabled(not sending)
        self.project_box.setEnabled(not sending)
        self.model_box.setEnabled(not sending)
        self.files_edit.setEnabled(not sending)
        self.keywords_edit.setEnabled(not sending)

    def _restore_actions(self) -> None:
        self._task = None
        self._set_sending(False)

    def _show_turn(self, turn: Any) -> None:
        self._restore_actions()
        self._pending_question = ""
        if not isinstance(turn, AssistantTurn):
            self.hint.setText("模型返回了无法识别的结果。")
            QMessageBox.warning(self, "AI 助手", "模型返回了无法识别的结果。")
            return
        self._turns.append(turn)
        self._render()
        warnings = len(turn.context_warnings)
        message = f"回答完成（{turn.elapsed_ms} ms）。"
        if turn.files_read or turn.search_queries:
            message += (f" 附加文件 {turn.files_read} 个，搜索 "
                        f"{turn.search_queries} 组，命中 {turn.search_hits} 处。")
        if turn.materials_truncated:
            message += " 附加材料超出长度上限，已截断。"
        if warnings:
            message += f" 上下文有 {warnings} 条警告。"
        if not turn.answer:
            message += " 模型返回了空内容。"
        self.hint.setText(message)
        failed = view.material_errors_text(turn.material_errors)
        if failed:
            self.materials_hint.setText("部分附加材料未能提供：\n" + failed)
            self.materials_hint.setVisible(True)
        else:
            self._set_materials_idle()

    def _show_error(self, error: BaseException) -> None:
        self._restore_actions()
        message = view.assistant_error_text(error)
        if self._pending_question:
            # Give the text back so the user can retry without retyping.
            self.input.setPlainText(self._pending_question)
        self.hint.setText(f"发送失败：{message}")
        QMessageBox.warning(self, "AI 助手", message)

    # ------------------------------------------------------------------
    def close(self) -> None:
        if self._task is not None:
            self._task.cancel()


__all__ = ["AssistantPage"]
