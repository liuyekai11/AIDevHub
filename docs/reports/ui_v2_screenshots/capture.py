"""UI V2 screenshot capture (offscreen).

Run from the repo root:

    set GUI1_FONT_DIR=C:\\Windows\\Fonts
    .venv\\Scripts\\python.exe docs\\reports\\ui_v2_screenshots\\capture.py

The offscreen platform registers no system fonts, so a CJK font is loaded
from ``GUI1_FONT_DIR`` before anything is drawn. The database is a throwaway
file under the system temp directory: the real ``data/ai_dev_hub.db`` is
never touched.
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
work = tempfile.mkdtemp(prefix="ui-v2-shots-")
os.environ["DATABASE_PATH"] = os.path.join(work, "ui_v2.db")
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
from app.ui.app_services import AppServices  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import apply_theme  # noqa: E402

# ``app.main`` applies the theme at startup; this script builds the window
# itself, so it applies the same theme here.
apply_theme(app)

out = os.path.dirname(os.path.abspath(__file__))
init_db()
services = AppServices()

sample = os.path.join(work, "sample_project")
os.makedirs(os.path.join(sample, "src"), exist_ok=True)
with open(os.path.join(sample, "pyproject.toml"), "w",
          encoding="utf-8") as handle:
    handle.write("[project]\nname=\"sample\"\ndependencies=[\"fastapi\"]\n")
with open(os.path.join(sample, "src", "main.py"), "w",
          encoding="utf-8") as handle:
    handle.write("print(1)\n")
record = services.add_project(sample)
services.scan_project(record.id)
services.detect_stack(record.id)

window = MainWindow(services)
window.show()
app.processEvents()


def shot(name: str) -> None:
    app.processEvents()
    window.grab().save(os.path.join(out, name))


shot("01_workbench.png")                       # 项目页 + 右侧助手
window.pages[0].table.selectRow(0)
shot("02_projects_page.png")
window.nav.setCurrentRow(1)
window.pages[1]._load_clicked()
shot("03_context_page.png")
window.nav.setCurrentRow(2)
shot("04_understanding_page.png")
window.nav.setCurrentRow(3)                    # 助手导航：中间列不变
shot("05_assistant_focus.png")
window.nav.setCurrentRow(4)
shot("06_models_page.png")
window.nav.setCurrentRow(5)                    # 占位页
shot("07_placeholder_page.png")
window.close()
print("db:", os.environ["DATABASE_PATH"])
