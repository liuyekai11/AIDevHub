"""Simple PySide6 main window for AI Dev Hub."""
from __future__ import annotations

import sys
from PySide6 import QtWidgets, QtCore


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AI Dev Hub")
        self.resize(1000, 700)
        self._setup_ui()

    def _setup_ui(self):
        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)

        # Top project title
        title = QtWidgets.QLabel("AI Dev Hub")
        title.setAlignment(QtCore.Qt.AlignCenter)
        title.setStyleSheet("font-size:18pt;font-weight:600;")
        layout.addWidget(title)

        # Horizontal split: left navigation and central area
        hsplit = QtWidgets.QHBoxLayout()

        nav = QtWidgets.QListWidget()
        nav_items = ["Dashboard", "Projects", "AI Models", "Tasks", "Code Review", "Git Analysis", "Reports", "Settings"]
        nav.addItems(nav_items)
        nav.setMaximumWidth(200)
        hsplit.addWidget(nav)

        work_area = QtWidgets.QStackedWidget()
        placeholder = QtWidgets.QLabel("Welcome to AI Dev Hub. This is a placeholder page.")
        placeholder.setAlignment(QtCore.Qt.AlignCenter)
        work_area.addWidget(placeholder)
        hsplit.addWidget(work_area)

        layout.addLayout(hsplit)

        # Status bar
        status = QtWidgets.QStatusBar()
        status.showMessage("Ready")

        self.setCentralWidget(central)
        self.setStatusBar(status)
