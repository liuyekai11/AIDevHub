"""Context page: view one project's stored ``ProjectContext`` (GUI-1).

The page reads through :class:`ProjectContextReader` only — the same read the
AI layer performs — and shows its status, warnings and the JSON exactly as
the reader serialised it. It never scans, runs Git or detects stacks.

Reading the context is cheap (one short database session), so it runs on the
GUI thread; only actions that touch the filesystem or a model are
backgrounded.
"""
from __future__ import annotations

import json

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
from . import presenters as view


class ContextPage(QWidget):
    """Pick a project, read its context, show status + JSON."""

    def __init__(self, services: AppServices, parent: QWidget = None):
        super().__init__(parent)
        self._services = services
        self._setup_ui()
        self.refresh_projects()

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

        self.hint = QLabel("选择项目后点击“加载上下文”。")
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

    # ------------------------------------------------------------------
    def refresh_projects(self) -> None:
        current = self.project_box.currentData()
        self.project_box.clear()
        try:
            projects = self._services.list_projects()
        except Exception:  # noqa: BLE001 - shown, not raised
            self.hint.setText("读取项目列表失败，请查看日志。")
            return
        for project in projects:
            self.project_box.addItem(f"{project.id} · {project.name}",
                                     project.id)
        if current is not None:
            index = self.project_box.findData(current)
            if index >= 0:
                self.project_box.setCurrentIndex(index)
            # else: the project is gone; the combo selects its first item.

    def _fill(self, pairs) -> None:
        self.status_table.setRowCount(0)
        for label, value in pairs:
            self.status_table.insertRow(self.status_table.rowCount())
            self.status_table.setItem(self.status_table.rowCount() - 1, 0,
                                      QTableWidgetItem(str(label)))
            self.status_table.setItem(self.status_table.rowCount() - 1, 1,
                                      QTableWidgetItem(str(value)))

    def _load_clicked(self) -> None:
        project_id = self.project_box.currentData()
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
