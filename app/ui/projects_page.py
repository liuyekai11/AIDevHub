"""Projects page: register, scan and inspect one project (GUI-1).

All business rules live in the Services behind :class:`AppServices`; this
page only collects input, starts background tasks and renders their results.
Every button is disabled while its task runs, and a task started before the
window closed can never touch the widgets afterwards (see
:mod:`app.ui.background`).

The detail area has five tabs. Three show data other parts of the app own —
技术栈 (stack detection), Git, 扫描记录 (the scanner) — and two are
user-facing (Task E): 项目资料 shows the stored profile read-only and names
which part wrote each column, and 项目知识 adds, edits and deletes the
user's knowledge entries. Knowledge lives in its own table, so a scan never
overwrites it, and nothing on this page writes the scanner columns.
"""
from __future__ import annotations

from typing import Any, List, Optional

from PySide6.QtCore import QThreadPool, Qt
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
from .project_state import ProjectState
from . import presenters as view


class ProjectsPage(QWidget):
    """List projects and run the operations each one supports.

    UI V2: the project list is the workbench's shared
    :class:`ProjectState` when the page is built inside the window
    (``state`` given); then selecting a row here selects that project on
    every other page too. A page built on its own keeps a private state.
    """

    def __init__(self, services: AppServices, parent: Optional[QWidget] = None,
                 *, state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._task: Optional[BackgroundTask] = None
        self._state = state if state is not None else ProjectState(services)
        self._syncing = False
        self._setup_ui()
        self.refresh(report=False)
        if state is not None:
            state.changed.connect(self._on_global_project)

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
        self.detail.addTab(self._build_profile_tab(), "项目资料")
        self.detail.addTab(self._build_knowledge_tab(), "项目知识")
        self.detail.currentChanged.connect(self._on_tab_changed)
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        self.btn_add.clicked.connect(self._on_add)
        self.btn_reload.clicked.connect(self._load_profile_clicked)
        self.btn_knowledge_new.clicked.connect(self._knowledge_new_clicked)
        self.btn_knowledge_save.clicked.connect(self._knowledge_save_clicked)
        self.btn_knowledge_delete.clicked.connect(
            self._knowledge_delete_clicked)
        self.btn_knowledge_reload.clicked.connect(
            lambda _checked=False: self._load_knowledge())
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
        self._publish_selection(project_id)
        self._show_stack(project_id)
        self._show_git(project_id)
        self._show_scans(project_id)
        self._show_profile(project_id)
        self._load_knowledge(project_id)

    def _publish_selection(self, project_id: int) -> None:
        """A row selected here becomes the shared current project (UI V2)."""
        if self._syncing:
            return
        self._state.select(project_id)

    def _on_global_project(self, project_id) -> None:
        """Another page changed the project: highlight its row here."""
        row = self._row_for(project_id)
        self._syncing = True
        try:
            if row is None:
                self.table.clearSelection()
            else:
                self.table.selectRow(row)
        finally:
            self._syncing = False

    def _row_for(self, project_id) -> Optional[int]:
        if project_id is None:
            return None
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.text() == str(project_id):
                return row
        return None

    # ------------------------------------------------------------------
    # Rendering helpers
    # ------------------------------------------------------------------
    def _fill(self, table: QTableWidget, rows: List[List[str]]) -> None:
        # Clearing the table empties the selection; that is not a choice the
        # user made, so no page is told about it (UI V2).
        self._syncing = True
        try:
            table.setRowCount(0)
            for row in rows:
                table.insertRow(table.rowCount())
                for column, cell in enumerate(row):
                    table.setItem(table.rowCount() - 1, column,
                                  QTableWidgetItem(str(cell)))
        finally:
            self._syncing = False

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

        The user's selection is kept when that project is still listed;
        otherwise the shared state's fallback project is highlighted instead
        of the table simply going blank.
        """
        previous = self._selected_id()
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
        row = self._row_for(previous)
        if row is not None:
            self.table.selectRow(row)
        self._on_selection()

    # ------------------------------------------------------------------
    # Task E: profile (read-only) and user knowledge (CRUD)
    # ------------------------------------------------------------------
    def _build_profile_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(
            "以下内容由程序自动采集，只读。技术栈由“检测技术栈”写入；"
            "扫描概要与元数据由“扫描项目”写入。用户维护的信息在"
            "“项目知识”页，两者互不覆盖。")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        self.profile_hint = QLabel("选择项目后自动加载。")
        row.addWidget(self.profile_hint, 1)
        self.btn_reload = QPushButton("重新加载")
        row.addWidget(self.btn_reload)
        layout.addLayout(row)
        self.profile_table = self._kv_table()
        layout.addWidget(self.profile_table, 1)
        self.profile_json = QPlainTextEdit()
        self.profile_json.setReadOnly(True)
        self.profile_json.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.profile_json.setPlaceholderText("Profile JSON（只读）")
        self.profile_json.setMinimumHeight(80)
        layout.addWidget(self.profile_json, 1)
        return page

    def _build_knowledge_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.knowledge_hint = QLabel("选择项目后自动加载。")
        row.addWidget(self.knowledge_hint, 1)
        self.btn_knowledge_new = QPushButton("新增")
        self.btn_knowledge_save = QPushButton("保存")
        self.btn_knowledge_delete = QPushButton("删除")
        self.btn_knowledge_reload = QPushButton("重新加载")
        for button in (self.btn_knowledge_new, self.btn_knowledge_save,
                       self.btn_knowledge_delete, self.btn_knowledge_reload):
            row.addWidget(button)
        layout.addLayout(row)

        splitter = QSplitter(Qt.Vertical)
        self.knowledge_table = self._table(view.KNOWLEDGE_HEADERS)
        self.knowledge_table.itemSelectionChanged.connect(
            self._on_knowledge_selected)
        splitter.addWidget(self.knowledge_table)

        editor = QWidget()
        form = QVBoxLayout(editor)
        type_row = QHBoxLayout()
        type_row.addWidget(QLabel("类型："))
        self.knowledge_type = QComboBox()
        self.knowledge_type.setEditable(True)
        for name in view.KNOWLEDGE_TYPES:
            self.knowledge_type.addItem(
                f"{view.KNOWLEDGE_TYPE_LABELS[name]}（{name}）", name)
        type_row.addWidget(self.knowledge_type, 1)
        type_row.addWidget(QLabel("该条 ID："))
        self.knowledge_id = QLabel(view.EMPTY)
        type_row.addWidget(self.knowledge_id)
        type_row.addStretch(1)
        form.addLayout(type_row)
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel("标题："))
        self.knowledge_title = QLineEdit()
        title_row.addWidget(self.knowledge_title, 1)
        form.addLayout(title_row)
        content_row = QHBoxLayout()
        content_row.addWidget(QLabel("内容："))
        self.knowledge_content = QPlainTextEdit()
        self.knowledge_content.setPlaceholderText(
            "写给 AI 的项目事实，例如模块职责、约定、业务背景。")
        content_row.addWidget(self.knowledge_content, 1)
        form.addLayout(content_row)
        splitter.addWidget(editor)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        self._knowledge_entries: List[Any] = []
        return page

    def _on_tab_changed(self, index: int) -> None:
        """Reload the tab's data when it becomes visible."""
        project_id = self._selected_id()
        if project_id is None:
            return
        title = self.detail.tabText(index)
        if title == "项目资料":
            self._show_profile(project_id)
        elif title == "项目知识":
            self._load_knowledge(project_id)

    def _show_profile(self, project_id: int) -> None:
        """Render the stored profile; every column is read-only here."""
        try:
            profile = self._services.get_profile(project_id)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self.profile_hint.setText("读取项目资料失败。")
            self.profile_hint.setToolTip(view.error_text(error))
            self._fill_kv(self.profile_table, [])
            self.profile_json.clear()
            return
        if profile is None:
            self.profile_hint.setText(
                "该项目尚无资料：执行“扫描项目”或“检测技术栈”后生成。")
            self.profile_hint.setToolTip("")
            self._fill_kv(self.profile_table, [])
            self.profile_json.clear()
            return
        summary = profile.structure_summary or {}
        meta = profile.metadata or {}
        others = sorted(set(meta) - {"scan_run_id", "scanner_version"})
        pairs = [
            ("资料 ID", view.text(profile.id)),
            ("创建时间", view.time_text(profile.created_at)),
            ("更新时间", view.time_text(profile.updated_at)),
            ("技术栈来源", "检测技术栈"),
            ("技术栈数量", view.text(len(profile.detected_stack or []))),
            ("扫描概要来源", "扫描项目"),
            ("扫描文件数", view.text(summary.get("files_scanned"))),
            ("扫描目录数", view.text(summary.get("directories_scanned"))),
            ("扫描总大小", view.size_text(summary.get("total_bytes"))),
            ("扫描截断", _flag(summary.get("truncated"))),
            ("扫描预算命中", view.text(summary.get("budget_hit"))),
            ("扫描运行 ID", view.text(meta.get("scan_run_id"))),
            ("Scanner 版本", view.text(meta.get("scanner_version"))),
            ("其他元数据", view.text("、".join(others))),
        ]
        self._fill_kv(self.profile_table, pairs)
        self.profile_json.setPlainText(view.pretty_json({
            "detected_stack": profile.detected_stack,
            "structure_summary": profile.structure_summary,
            "metadata": profile.metadata,
        }))
        self.profile_hint.setToolTip("")
        self.profile_hint.setText("项目资料已加载（只读）。")

    def _load_profile_clicked(self) -> None:
        project_id = self._selected_id()
        if project_id is None:
            self.profile_hint.setText("请先在列表中选择一个项目。")
            return
        self._show_profile(project_id)

    def _load_knowledge(self, project_id: Optional[int] = None) -> None:
        """Reload this project's knowledge list from the database."""
        if project_id is not None and not isinstance(project_id, int):
            project_id = None
        if project_id is None:
            project_id = self._selected_id()
        if project_id is None:
            self._knowledge_entries = []
            self._fill(self.knowledge_table, [])
            self.knowledge_hint.setText("请先在列表中选择一个项目。")
            return
        try:
            entries = self._services.list_knowledge(project_id)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self._knowledge_entries = []
            self._fill(self.knowledge_table, [])
            self.knowledge_hint.setText("读取项目知识失败。")
            self.knowledge_hint.setToolTip(view.error_text(error))
            return
        self._knowledge_entries = list(entries)
        self._fill(self.knowledge_table, view.knowledge_rows(entries))
        self.knowledge_hint.setToolTip("")
        self.knowledge_hint.setText(view.knowledge_count_text(len(entries)))
        self._clear_knowledge_editor()

    def _entry_for(self, entry_id: Optional[int]) -> Any:
        for entry in self._knowledge_entries:
            if entry.id == entry_id:
                return entry
        return None

    def _selected_knowledge_id(self) -> Optional[int]:
        rows = sorted({index.row() for index in
                       self.knowledge_table.selectedIndexes()})
        if len(rows) != 1:
            return None
        try:
            return int(self.knowledge_table.item(rows[0], 0).text())
        except (AttributeError, ValueError):
            return None

    def _on_knowledge_selected(self) -> None:
        entry = self._entry_for(self._selected_knowledge_id())
        if entry is None:
            return
        self.knowledge_id.setText(str(entry.id))
        index = self.knowledge_type.findData(entry.knowledge_type)
        if index >= 0:
            self.knowledge_type.setCurrentIndex(index)
        else:
            # A type stored by an earlier version or the database: show it
            # verbatim rather than silently replacing it on save.
            self.knowledge_type.setCurrentText(entry.knowledge_type)
        self.knowledge_title.setText(entry.title or "")
        self.knowledge_content.setPlainText(entry.content or "")

    def _clear_knowledge_editor(self) -> None:
        self.knowledge_table.clearSelection()
        self.knowledge_id.setText(view.EMPTY)
        self.knowledge_type.setCurrentIndex(0)
        self.knowledge_title.clear()
        self.knowledge_content.clear()

    def _knowledge_new_clicked(self) -> None:
        if self._selected_id() is None:
            self.knowledge_hint.setText("请先在列表中选择一个项目。")
            return
        self._clear_knowledge_editor()
        self.knowledge_hint.setText(
            "正在新增：填写类型、标题和内容后点击“保存”。")

    def _typed_knowledge_type(self) -> str:
        """The type the user chose: the stored code, not the display text."""
        text = self.knowledge_type.currentText().strip()
        index = self.knowledge_type.currentIndex()
        data = self.knowledge_type.itemData(index)
        if data and text == self.knowledge_type.itemText(index):
            return str(data)
        return text

    def _knowledge_save_clicked(self) -> None:
        project_id = self._selected_id()
        if project_id is None:
            self.knowledge_hint.setText("请先在列表中选择一个项目。")
            return
        kind = self._typed_knowledge_type()
        title = self.knowledge_title.text().strip()
        content = self.knowledge_content.toPlainText()
        if not kind or not title:
            self.knowledge_hint.setText("类型和标题不能为空。")
            return
        editor_id = self.knowledge_id.text()
        try:
            if editor_id == view.EMPTY:
                record = self._services.add_knowledge(
                    project_id, kind, title, content)
                message = f"已新增知识 {record.id}。"
            else:
                record = self._services.update_knowledge(
                    project_id, int(editor_id), kind, title, content)
                message = f"已保存知识 {record.id}。"
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self._report(error, "保存项目知识失败")
            return
        self._load_knowledge(project_id)
        for row in range(self.knowledge_table.rowCount()):
            item = self.knowledge_table.item(row, 0)
            if item is not None and item.text() == str(record.id):
                self.knowledge_table.selectRow(row)
                break
        self.knowledge_hint.setText(message + " 下一次 AI 理解即生效。")

    def _knowledge_delete_clicked(self) -> None:
        project_id = self._selected_id()
        entry_id = self._selected_knowledge_id()
        if project_id is None or entry_id is None:
            self.knowledge_hint.setText("请先在表格中选择要删除的知识。")
            return
        entry = self._entry_for(entry_id)
        title = getattr(entry, "title", "")
        reply = QMessageBox.question(
            self, "删除项目知识",
            f"确定删除知识 {entry_id}（{title}）？此操作不可撤销。")
        if reply != QMessageBox.Yes:
            return
        try:
            self._services.delete_knowledge(project_id, entry_id)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self._report(error, "删除项目知识失败")
            return
        self._load_knowledge(project_id)
        self.knowledge_hint.setText(f"已删除知识 {entry_id}。")

    # ------------------------------------------------------------------
    # Detail tabs (synchronous: they only read small stored data)
    # ------------------------------------------------------------------
    def _show_stack(self, project_id: int) -> None:
        stacks: List[Any] = []
        try:
            profile = self._services.get_profile(project_id)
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
        message = view.error_text(error)
        advice = view.ERROR_ADVICE.get(view.exception_code(error))
        if advice:
            message = f"{message}\n\n{advice}"
        QMessageBox.warning(self, title, message)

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
            self._show_profile(project_id)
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
            self._show_profile(project_id)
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


def _flag(value: Any) -> str:
    """``是``/``否``/``—`` — never a bare ``None`` or Python boolean."""
    if value is None:
        return view.EMPTY
    return "是" if value else "否"


__all__ = ["ProjectsPage"]
