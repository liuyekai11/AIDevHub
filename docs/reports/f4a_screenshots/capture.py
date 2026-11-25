"""F4-A screenshots of the 代码修改 page, and the Windows smoke run.

Run from the repo root (real Windows, offscreen Qt):

    set GUI1_FONT_DIR=C:\\Windows\\Fonts
    .venv\\Scripts\\python.exe docs\\reports\\f4a_screenshots\\capture.py

Same rules as ``docs/reports/f3_screenshots/capture.py``: a CJK font is
loaded from ``GUI1_FONT_DIR``, the database is a throwaway file under the
system temp directory (the real ``data/ai_dev_hub.db`` is never touched),
and the provider is a local fake — no network call is made.

The sample project also lives under the temp directory: anything this
script writes lands there, on a copy, and never on a repository file.

What the screen flows can show depends on the host. Where a proven
replacement exists (``replacement_available()``) every write below is
real: the path proofs, the same-directory temporary file, the name
handover and the read-back verification all run. On Windows no by-handle
rename could be proven, so the shipped writer refuses every replacement
with ``write_unavailable`` before creating anything; there the screens
show that refusal and the smoke section proves the stronger claim — the
target file is byte-for-byte unchanged. See
``docs/reports/F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md``.
"""
import hashlib
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
work = tempfile.mkdtemp(prefix="f4a-shots-")
os.environ["DATABASE_PATH"] = os.path.join(work, "f4a.db")
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..",
                                         ".."))
sys.path.insert(0, repo_root)

from PySide6.QtGui import QFont, QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
font_dir = os.environ.get("GUI1_FONT_DIR", "")
if os.path.isdir(font_dir):
    for name in os.listdir(font_dir):
        if name.lower().endswith((".ttc", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(font_dir, name))
app.setFont(QFont("Microsoft YaHei", 9))

from app.database import init_db  # noqa: E402
from app.projects.file_write import (  # noqa: E402
    ProjectFileWriter,
    ProjectWriteError,
    replacement_available,
)
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.changes_page import ChangesPage, ConfirmWriteDialog  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

apply_theme(app)
out = os.path.dirname(os.path.abspath(__file__))
init_db()

# ----------------------------------------------------------------------
# A sample project, written once under the temp directory
# ----------------------------------------------------------------------
CORE = '''"""Core helpers."""


def load(name):
    """Load one item."""
    return name


def read(path):
    data = load(path)
    return data
'''
SAMPLE = {
    "pkg/__init__.py": "",
    "pkg/core.py": CORE,
    "pkg/app.py": '''"""Application entry."""
from pkg.core import load


def main():
    return load("x")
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
window.nav.setCurrentRow(12)
page = next(item for item in window.pages if isinstance(item, ChangesPage))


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
    target = widget or window
    target.grab().save(os.path.join(out, name))


def _scripted(checked):
    """A confirmation dialog that answers without a modal loop."""
    def _exec(self):
        self.check.setChecked(checked)
        if checked:
            self.accept()
        else:
            self.reject()
        return self.result()
    return type("_ScriptedDialog", (ConfirmWriteDialog,), {"exec": _exec})


DIFF = ("--- a/pkg/core.py\n+++ b/pkg/core.py\n"
        "@@ -9,2 +9,4 @@\n def read(path):\n"
        "+    if path is None:\n"
        "+        return None\n"
        "     data = load(path)\n")

page.diff_edit.setPlainText(DIFF)
page.files_edit.setText("pkg/core.py")
shot("01_changes_idle.png")

# 1. the plan: the whole diff, both hashes, the source, read-only
page.btn_plan.click()
assert pump(lambda: page._task is None and page.plan is not None)
assert page.plan is not None
shot("03_plan.png")

# 2. the confirmation dialog, as the page really builds it
dialog = ConfirmWriteDialog(page.plan, page)
dialog.show()
app.processEvents()
shot("02_confirmation_dialog.png", dialog)
dialog.check.setChecked(True)
app.processEvents()
shot("02b_confirmation_checked.png", dialog)
dialog.close()
dialog.deleteLater()

# 3. a stale plan: the file changes after it was reviewed
file_path = os.path.join(sample, "pkg", "core.py")
with open(file_path, "a", encoding="utf-8", newline="\n") as handle:
    handle.write("# edited after the plan was reviewed\n")
ChangesPage._dialog_cls = _scripted(True)
page.btn_apply.click()
assert pump(lambda: page._task is None and page.outcome is not None)
assert page.outcome.written is False
assert page.outcome.code == "file_changed_since_review"
shot("04_refused_stale_plan.png")

# 4. a plan against the current bytes, then apply
page.btn_plan.click()
assert pump(lambda: page._task is None and page.plan is not None)
page.btn_apply.click()
assert pump(lambda: page._task is None and page.outcome is not None)
if replacement_available():
    assert page.outcome.written and page.outcome.verified
    with open(file_path, "rb") as handle:
        written = handle.read()
    assert hashlib.sha256(written).hexdigest() == page.outcome.sha256_after
    shot("05_applied_and_verified.png")
else:
    # No proven replacement on this host: the refusal is the outcome,
    # and the file is exactly as it was.
    assert page.outcome.written is False
    assert page.outcome.code == "write_unavailable"
    with open(file_path, "rb") as handle:
        assert hashlib.sha256(handle.read()).hexdigest() != \
            page.outcome.sha256_after
    shot("05_refused_unavailable.png")

if replacement_available():
    # 5. the undo: restores the last write, only while the file is equal
    assert pump(lambda: page.btn_undo.isEnabled())
    page.btn_undo.click()
    assert pump(lambda: page._task is None and page.outcome.undone)
    shot("06_undone.png")

window.close()
app.processEvents()

# ----------------------------------------------------------------------
# 6. the write layer itself: on a host with a proven replacement a
#    write, a read-back and a refused undo; on a host without one the
#    refusal, with the target proven unchanged.
# ----------------------------------------------------------------------
smoke_root = os.path.join(work, "smoke_project")
os.makedirs(os.path.join(smoke_root, "pkg"), exist_ok=True)
target = os.path.join(smoke_root, "pkg", "core.py")
with open(target, "w", encoding="utf-8", newline="\n") as handle:
    handle.write(CORE)

writer = ProjectFileWriter(smoke_root, project_id=record.id)
before = hashlib.sha256(open(target, "rb").read()).hexdigest()
if replacement_available():
    written = writer.write_text("pkg/core.py", CORE + "# smoke\n",
                                expected_sha256=before, dry_run=False)
    after_disk = hashlib.sha256(open(target, "rb").read()).hexdigest()
    assert written.verified and after_disk == written.sha256_after
    print("SMOKE write ok: verified=True before==after_disk=" +
          str(after_disk == written.sha256_after))

    with open(target, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("# the user edits afterwards\n")
    changed = open(target, "rb").read()
    try:
        writer.write_text("pkg/core.py", written.backup,
                          expected_sha256=written.sha256_after,
                          dry_run=False)
    except ProjectWriteError as error:
        assert error.code == "file_changed_since_review"
        assert open(target, "rb").read() == changed
        print("SMOKE undo refused: code=" + error.code + " bytes untouched")
    else:
        raise AssertionError("a stale undo was not refused")
else:
    # Windows: every replacement fails closed. The file, its mtime and
    # the directory listing must be exactly what they were.
    mtime = os.stat(target).st_mtime_ns
    listing = sorted(os.listdir(os.path.dirname(target)))
    try:
        writer.write_text("pkg/core.py", CORE + "# smoke\n",
                          expected_sha256=before, dry_run=False)
    except ProjectWriteError as error:
        assert error.code == "write_unavailable"
        assert hashlib.sha256(open(target, "rb").read()).hexdigest() == before
        assert os.stat(target).st_mtime_ns == mtime
        assert sorted(os.listdir(os.path.dirname(target))) == listing
        print("SMOKE write unavailable: code=" + error.code +
              " bytes and mtime untouched, no temporary file")
    else:
        raise AssertionError("a replacement was attempted on this host")

print("db:", os.environ["DATABASE_PATH"])
print("project:", sample)
print("model calls:", services.ai_service.calls)
print("screenshots:", out)
