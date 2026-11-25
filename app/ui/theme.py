"""Dark, minimal theme for AI Dev Hub (UI V2).

One application-wide stylesheet, applied once in ``app.main`` after the
``QApplication`` exists. Widgets keep their object names and signals; the
theme only changes colours, spacing and borders, so every GUI-1 behaviour is
unchanged.

The palette is deliberately low-contrast and low-density: three surface
levels (window / panel / raised), one accent, and text that is muted until
it carries content. Colors are defined here rather than in per-widget
stylesheets so the whole window can be re-toned in one place.
"""
from __future__ import annotations

from typing import Any

#: Surface levels, darkest to lightest.
WINDOW = "#14161a"
PANEL = "#1a1d22"
RAISED = "#22262e"
BORDER = "#2c313a"
BORDER_STRONG = "#3a404b"

TEXT = "#d7dae0"
TEXT_MUTED = "#8a919c"
TEXT_FAINT = "#5f6670"
ACCENT = "#5b8def"
ACCENT_SOFT = "#22314d"
DANGER = "#e06c75"

#: Fonts are set by the platform; only the family order for CJK text is
#: given so Chinese labels do not fall back to a serif face.
FONT_FAMILIES = '"Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif'


def stylesheet() -> str:
    """The application-wide QSS."""
    return f"""
QWidget {{
    background: {WINDOW};
    color: {TEXT};
    font-family: {FONT_FAMILIES};
    font-size: 9pt;
}}
QMainWindow, QWidget#Workbench {{
    background: {WINDOW};
}}

/* ---- navigation ---- */
QListWidget#Navigation {{
    background: {PANEL};
    border: none;
    border-right: 1px solid {BORDER};
    outline: none;
    padding: 8px 0;
}}
QListWidget#Navigation::item {{
    padding: 9px 16px;
    border-left: 3px solid transparent;
    color: {TEXT_MUTED};
}}
QListWidget#Navigation::item:hover {{
    background: {RAISED};
    color: {TEXT};
}}
QListWidget#Navigation::item:selected {{
    background: {RAISED};
    border-left: 3px solid {ACCENT};
    color: {TEXT};
}}

/* ---- assistant panel ---- */
QWidget#AssistantPanel {{
    background: {PANEL};
    border-left: 1px solid {BORDER};
}}
QLabel#PanelTitle {{
    color: {TEXT_MUTED};
    font-size: 8pt;
    letter-spacing: 1px;
    padding: 2px 0;
}}
QLabel#Hint {{
    color: {TEXT_MUTED};
}}
/* F4-B3-01: the command page's execution-capability banner. */
QLabel#GateBanner {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    padding: 6px 8px;
    color: {TEXT};
}}

/* ---- generic surfaces ---- */
QLabel {{
    background: transparent;
}}
QPushButton {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    padding: 5px 12px;
    color: {TEXT};
}}
QPushButton:hover {{
    border-color: {ACCENT};
}}
QPushButton:pressed {{
    background: {ACCENT_SOFT};
}}
QPushButton:disabled {{
    color: {TEXT_FAINT};
    border-color: {BORDER};
}}
QComboBox, QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 3px;
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QComboBox {{
    padding: 4px 8px;
}}
QComboBox QAbstractItemView {{
    background: {RAISED};
    border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT_SOFT};
}}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    padding: 4px;
}}

/* ---- tables ---- */
QTableWidget {{
    background: {PANEL};
    alternate-background-color: {WINDOW};
    gridline-color: {BORDER};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background: {WINDOW};
    color: {TEXT_MUTED};
    border: none;
    border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
    padding: 4px 6px;
}}
QTableCornerButton::section {{
    background: {WINDOW};
    border: none;
}}

/* ---- tabs ---- */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    background: {PANEL};
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_MUTED};
    padding: 6px 14px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}

/* ---- splitter ---- */
QSplitter::handle {{
    background: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 1px;
}}
QSplitter::handle:vertical {{
    height: 1px;
}}

/* ---- misc ---- */
QStatusBar {{
    background: {PANEL};
    color: {TEXT_MUTED};
    border-top: 1px solid {BORDER};
}}
QScrollBar:vertical {{
    background: {WINDOW};
    width: 10px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0;
}}
QToolTip {{
    background: {RAISED};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
}}
"""


def apply_theme(app: Any) -> None:
    """Apply the stylesheet to ``app`` (a ``QApplication``)."""
    app.setStyleSheet(stylesheet())


__all__ = ["apply_theme", "stylesheet"]
