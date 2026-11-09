"""UI package for AI Dev Hub.

Only :class:`MainWindow` is exported here; importing ``app.ui`` therefore
imports PySide6 but no page and no database code. Tests that need a page
import its module directly.
"""

from .main_window import MainWindow

__all__ = ["MainWindow"]
