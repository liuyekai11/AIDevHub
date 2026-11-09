import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
work = tempfile.mkdtemp(prefix="gui1-shots-")
os.environ["DATABASE_PATH"] = os.path.join(work, "gui1.db")
repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, repo_root)
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtWidgets import QApplication
app = QApplication([])
# GUI-1 screenshot capture (offscreen). Run from the repo root:
#   set GUI1_FONT_DIR=C:\Windows\Fonts   (labels are Chinese; a CJK font
#   is needed because the offscreen platform registers no system fonts)
font_dir = os.environ.get("GUI1_FONT_DIR", "")
if os.path.isdir(font_dir):
    for name in os.listdir(font_dir):
        if name.lower().endswith((".ttc", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(font_dir, name))
app.setFont(QFont("Microsoft YaHei", 9))
from app.database import init_db
from app.ui.app_services import AppServices
from app.ui.main_window import MainWindow
out = os.path.dirname(os.path.abspath(__file__))
init_db()
services = AppServices()
sample = os.path.join(work, "sample_project")
os.makedirs(os.path.join(sample, "src"), exist_ok=True)
open(os.path.join(sample, "pyproject.toml"), "w", encoding="utf-8").write("[project]\nname=\"sample\"\ndependencies=[\"fastapi\"]\n")
open(os.path.join(sample, "src", "main.py"), "w", encoding="utf-8").write("print(1)\n")
record = services.add_project(sample)
services.scan_project(record.id)
services.detect_stack(record.id)
window = MainWindow(services)
window.show()
app.processEvents()
def shot(name):
    app.processEvents()
    window.grab().save(os.path.join(out, name))
shot("01_main_window.png")
window.pages[0].table.selectRow(0)
shot("02_projects_page.png")
window.pages[1]._load_clicked()
window.nav.setCurrentRow(1)
shot("03_context_page.png")
window.nav.setCurrentRow(2)
shot("04_understanding_page.png")
window.nav.setCurrentRow(3)
shot("05_models_page.png")
window.nav.setCurrentRow(4)
shot("06_placeholder_page.png")
window.close()
print("db:", os.environ["DATABASE_PATH"])
