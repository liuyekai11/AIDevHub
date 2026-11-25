"""F3-D screenshots of the 代码分析 page (offscreen).

Run from the repo root:

    set GUI1_FONT_DIR=C:\\Windows\\Fonts
    .venv\\Scripts\\python.exe docs\\reports\\f3_screenshots\\capture.py

Same rules as ``docs/reports/ui_v2_screenshots/capture.py``: the offscreen
platform registers no system fonts, so a CJK font is loaded from
``GUI1_FONT_DIR`` before anything is drawn, and the database is a throwaway
file under the system temp directory — the real ``data/ai_dev_hub.db`` is
never touched. The provider is a local fake: no network call is made.

The project is a small read-only sample tree. Nothing is written to it: the
advice the page shows is display-only, and this script only captures what
the page renders.
"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
work = tempfile.mkdtemp(prefix="f3d-shots-")
os.environ["DATABASE_PATH"] = os.path.join(work, "f3d.db")
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                         ".."))
sys.path.insert(0, repo_root)

from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication, QPlainTextEdit  # noqa: E402

app = QApplication([])
font_dir = os.environ.get("GUI1_FONT_DIR", "")
if os.path.isdir(font_dir):
    for name in os.listdir(font_dir):
        if name.lower().endswith((".ttc", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(font_dir, name))
app.setFont(QFont("Microsoft YaHei", 9))

from app.database import init_db  # noqa: E402
from app.ui.analysis_page import (  # noqa: E402
    TAB_ADVICE, TAB_IMPACT, TAB_LOCATE, TAB_REFERENCES, TAB_RUN,
    AnalysisPage,
)
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

apply_theme(app)
out = os.path.dirname(os.path.abspath(__file__))
init_db()

# ----------------------------------------------------------------------
# A sample project, written once under the temp directory
# ----------------------------------------------------------------------
SAMPLE = {
    "pkg/__init__.py": "",
    "pkg/core.py": '''"""Core helpers."""


def load(name):
    """Load one item."""
    return name


def read(path):
    data = load(path)
    return data
''',
    "pkg/app.py": '''"""Application entry."""
from pkg.core import load


def main():
    return load("x")
''',
    "main.py": '''"""Top level."""
from pkg import core


def run():
    return core.read("y")
''',
}

sample = os.path.join(work, "sample_project")
for relative, body in SAMPLE.items():
    path = os.path.join(sample, *relative.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)


# ----------------------------------------------------------------------
# A local fake provider (no network)
# ----------------------------------------------------------------------
class _Model:
    model_id = "deepseek-chat"
    enabled = True


class _Manager:
    def list_models(self, provider_id):
        return [_Model()]


REPLY = {
    "problem_statement": "core.read 直接透传 path，没有校验参数。",
    "locations": [{"text": "read 定义在 pkg/core.py:9",
                   "basis": ["pkg/core.py:9"], "evidence": "verified"}],
    "suggestions": [{
        "title": "为 read 增加空值校验",
        "change_kind": "defensive",
        "problem": "read 把调用方的参数直接交给 load。",
        "approach": "在 read 开头判断 path 是否为空，为空时直接返回 None。",
        "target_files": ["pkg/core.py"],
        "target_symbols": ["read"],
        "rationale": "调用方可能传入空值；load 对空值的处理不在本次事实范围内。",
        "basis": ["pkg/core.py:9"],
        "evidence": "verified",
        "confidence": "medium",
        "risks": ["调用方依赖原有异常行为时需要评估。"],
        "snippet": ("--- a/pkg/core.py\n+++ b/pkg/core.py\n"
                    "@@ -9,2 +9,4 @@\n def read(path):\n"
                    "+    if path is None:\n"
                    "+        return None\n"
                    "     data = load(path)\n"),
    }],
    "unknowns": [{"text": "不确定 load 对空值的既有处理",
                  "evidence": "unknown"}],
}


class _FakeAI:
    """The subset of ``AIService`` the advisor uses; answers locally."""

    def __init__(self):
        self.manager = _Manager()
        self.calls = 0

    def available_models(self):
        return [_Model()]

    def chat(self, prompt, **kwargs):
        self.calls += 1
        return {"success": True, "text": json.dumps(REPLY, ensure_ascii=False),
                "model": "deepseek-chat", "provider": "fake",
                "transport": "local",
                "usage": {"prompt_tokens": 1200, "completion_tokens": 180}}


services = AppServices(ai_service=_FakeAI(), environ={})
record = services.add_project(sample)

window = MainWindow(services)
window.show()
app.processEvents()
window.nav.setCurrentRow(11)
page = next(item for item in window.pages if isinstance(item, AnalysisPage))


def pump(predicate, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def shot(name, widget=None):
    app.processEvents()
    (widget or window).grab().save(os.path.join(out, name))


page.question_edit.setPlainText("读取项目文件时的路径校验在哪里？")
page.files_edit.setText("pkg/core.py, pkg/app.py, main.py")
page.symbols_edit.setText("read")
shot("01_analysis_idle.png")

# 1. the local pass: locate, references, impact (no model call)
page.btn_local.click()
assert pump(lambda: page._task is None)
page.tabs.setCurrentIndex(TAB_LOCATE)
shot("02_local_locate.png")
page.tabs.setCurrentIndex(TAB_REFERENCES)
shot("03_local_references.png")
page.tabs.setCurrentIndex(TAB_IMPACT)
shot("04_local_impact.png")

# 2. the advice: checked citations, risk, display-only diff
page.btn_advice.click()
assert pump(lambda: page._task is None)
assert page.advice is not None
page.tabs.setCurrentIndex(TAB_ADVICE)
shot("05_advice.png")
# The whole advice column, scrolled past the header: the diff is below it.
scroll = page.advice_body.parentWidget().parentWidget()
scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
shot("05b_advice_suggestion.png")
scroll.verticalScrollBar().setValue(0)
app.processEvents()

# 3. the diff alone, and the run information
for widget in page.advice_body.findChildren(QPlainTextEdit):
    if widget.objectName() == "DiffView":
        widget.grab().save(os.path.join(out, "06_diff_display_only.png"))
        break

page.tabs.setCurrentIndex(TAB_RUN)
shot("07_run_info.png")

window.close()
print("db:", os.environ["DATABASE_PATH"])
print("model calls:", services.ai_service.calls)
print("screenshots:", out)
