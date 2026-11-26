"""P1.3 acceptance: save an API key in the real window and watch it take.

Runs the real ``MainWindow``, the real pages and the real ``AppServices``
assembly over the real ``ProviderManager`` and ``ProviderCredentialStore``.
Only two things are redirected:

* ``data/`` — every store the script creates lives in a temporary directory,
  so the developer's own ``data/provider_credentials.json`` and the real
  ``.env`` key are never read, written or printed;
* ``Settings`` — a stand-in whose base URL differs from the environment, so
  the log lines prove which value the provider would use in each step.

No network call is made: the deepseek provider is never instantiated for a
request, and the connectivity button is not pressed.

Run with ``QT_QPA_PLATFORM=offscreen``. One PASS/FAIL line per step.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from types import SimpleNamespace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from unittest.mock import MagicMock  # noqa: E402

import requests.exceptions as requests_exceptions  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ai.credential_store import ProviderCredentialStore  # noqa: E402
from app.ai.provider_manager import ProviderState  # noqa: E402
from app.ui.main_window import MainWindow, NAV_ITEMS  # noqa: E402
from app.ui.models_page import ModelsPage  # noqa: E402


def main() -> int:
    failures = []
    state_dir = Path(tempfile.mkdtemp(prefix="p1_3_accept_"))

    def step(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
        if not ok:
            failures.append(name)

    app = QApplication.instance() or QApplication([])

    # The manager reads its key from this dict instead of os.environ, and
    # AppServices sees the same empty mapping: an unconfigured app.
    environ = {}
    store = ProviderCredentialStore.under(state_dir)
    settings = SimpleNamespace(
        default_model="deepseek-flash",
        deepseek_base_url=os.environ.get("DEEPSEEK_BASE_URL",
                                         "https://api.deepseek.com"))

    from app.ui.app_services import AppServices

    services = AppServices(settings=settings, environ=environ,
                           credential_store=store)
    manager = services.ai_service.manager
    # Keep the real manager off the process environment entirely.
    manager._environ = environ

    window = MainWindow(services=services)
    window.show()
    app.processEvents()

    models_row = [i for i, (_label, key) in enumerate(NAV_ITEMS) if key == "models"][0]
    window.nav.setCurrentRow(models_row)
    app.processEvents()
    page = window.work_area.currentWidget()
    step("the models navigation row opens the ModelsPage",
         isinstance(page, ModelsPage), f"row={models_row + 1}")

    step("no key yet: the source is none",
         services.api_key_source("deepseek") == "none")
    step("the key field is masked",
         page.key_edit.echoMode().name == "Password")
    step("clear is disabled with nothing saved",
         page.btn_clear_key.isEnabled() is False)

    typed = "sk-acceptance-placeholder-0123456789"
    page.key_edit.setText(typed)
    page._save_key_clicked()
    app.processEvents()

    step("the key was written to the temporary store",
         store.has_key("deepseek") is True, f"file={store.path.name}")
    step("the field no longer holds the typed value",
         page.key_edit.text() == "")
    step("the page now reports the key as configured (value never shown)",
         "已配置（值不显示）" in page.key_label.text(),
         f"label={page.key_label.text()!r}")
    step("the label does not contain the key",
         typed not in page.key_label.text())
    step("the hint says the saved key applies immediately",
         "立即生效" in page.key_hint.text())
    step("clear is now enabled", page.btn_clear_key.isEnabled() is True)

    before = services.provider_state("deepseek")
    step("before the first use the state is derived from the saved key",
         before is ProviderState.AVAILABLE, f"state={before.value}")
    instance = manager.get_instance("deepseek")
    step("the provider instance received the saved key (hot reload, "
         "no restart)", instance.api_key == typed)

    env_key = "sk-env-placeholder-987654321"
    environ["DEEPSEEK_API_KEY"] = env_key
    manager.refresh("deepseek")
    step("with the environment set, the environment wins",
         services.api_key_source("deepseek") == "env")
    step("and the provider would use the environment key",
         manager.get_instance("deepseek").api_key == env_key)
    # P1.3-C: a blank environment value is not a key — the saved one stays.
    environ["DEEPSEEK_API_KEY"] = " \t "
    manager.refresh("deepseek")
    page.refresh()
    app.processEvents()
    step("a blank environment value is not counted as a key",
         services.api_key_source("deepseek") == "saved")
    step("and the page still reports the saved key",
         "本应用保存的 Key" in page.key_hint.text()
         and page.btn_clear_key.isEnabled() is True)
    step("and the provider would still use the saved key",
         manager.get_instance("deepseek").api_key == typed)
    del environ["DEEPSEEK_API_KEY"]
    manager.refresh("deepseek")

    # Clear through the page, answering its confirmation with "yes".
    from PySide6.QtWidgets import QMessageBox

    original_question = QMessageBox.question
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    try:
        page._clear_key_clicked()
    finally:
        QMessageBox.question = original_question
    app.processEvents()

    step("the saved key was removed", store.has_key("deepseek") is False)
    step("the source is none again",
         services.api_key_source("deepseek") == "none")
    step("the page reports it as unconfigured",
         "未配置" in page.key_label.text())

    bad_source_before = services.api_key_source("deepseek")
    page.key_edit.setText("sk with a space")
    page._save_key_clicked()
    app.processEvents()
    step("a key with whitespace is refused",
         store.has_key("deepseek") is False
         and bad_source_before == services.api_key_source("deepseek"))
    step("the refusal is explained with a stable reason",
         "key_has_whitespace" in page.hint.text())
    step("the models page is open for the check",
         window.work_area.currentWidget() is page)

    # -- P1.3-B: a connectivity check names the key source it used --------
    from app.ai import deepseek_provider

    def answer(**fields):
        response = MagicMock(status_code=fields.pop("status", 200),
                             **fields)
        return response

    replace = [lambda *a, **k: answer()]
    original_get = deepseek_provider.requests.get
    deepseek_provider.requests.get = lambda *a, **k: replace[0]()

    def run_check():
        page._check_clicked()
        deadline = time.monotonic() + 10.0
        while not (page.btn_check.isEnabled()
                   and page.connection_table.rowCount() > 0):
            app.processEvents()
            time.sleep(0.01)
            if time.monotonic() > deadline:
                break
        return {page.connection_table.item(r, 0).text():
                page.connection_table.item(r, 1).text()
                for r in range(page.connection_table.rowCount())}

    page.key_edit.setText(typed)
    page._save_key_clicked()
    app.processEvents()
    replace[0] = lambda *a, **k: answer(status=401)
    rows = run_check()
    step("the check reports the outcome", rows.get("deepseek 连通性") == "失败",
         f"rows={list(rows)}")
    step("an authentication failure has its own code",
         rows.get("错误码") == "unauthorized")
    step("the check names the key source it used",
         rows.get("本次使用的 Key 来源") == "本应用已保存")
    step("the page says the same source the manager reports",
         services.api_key_source("deepseek") == "saved")
    step("the hint names the source and leaves the key out",
         "本应用已保存" in page.hint.text() and typed not in page.hint.text())

    def timeout(*args, **kwargs):
        raise requests_exceptions.ConnectTimeout(
            "https://api.deepseek.com?api_key=SECRET")

    replace[0] = timeout
    rows = run_check()
    step("a network timeout is classified",
         rows.get("错误码") == "connect_timeout", f"rows={rows}")
    step("a failed check keeps the saved key",
         store.has_key("deepseek") is True
         and services.api_key_source("deepseek") == "saved")
    step("no failure text reaches the page",
         "SECRET" not in page.hint.text()
         and "SECRET" not in " ".join(rows.values()))

    replace[0] = lambda *a, **k: answer()
    rows = run_check()
    step("a successful check passes", rows.get("deepseek 连通性") == "通过")
    step("the successful check names the saved source",
         rows.get("本次使用的 Key 来源") == "本应用已保存")

    environ["DEEPSEEK_API_KEY"] = env_key
    manager.refresh("deepseek")
    rows = run_check()
    step("with the environment set the check uses it",
         rows.get("本次使用的 Key 来源") == "环境变量（优先级最高）"
         and services.api_key_source("deepseek") == "env")
    del environ["DEEPSEEK_API_KEY"]
    manager.refresh("deepseek")

    # P1.3-C: with the environment merely blank, the check uses the saved
    # key and says so — the page never shows a source the probe did not use.
    environ["DEEPSEEK_API_KEY"] = "   "
    manager.refresh("deepseek")
    page.refresh()
    rows = run_check()
    step("a check behind a blank environment uses the saved key",
         rows.get("本次使用的 Key 来源") == "本应用已保存"
         and services.api_key_source("deepseek") == "saved")
    step("and the page state agrees with it",
         "本应用保存的 Key" in page.key_hint.text())
    del environ["DEEPSEEK_API_KEY"]
    manager.refresh("deepseek")
    deepseek_provider.requests.get = original_get

    screenshot = Path(ROOT) / "docs" / "reports" / "p1_3_models_key.png"
    screenshot.parent.mkdir(parents=True, exist_ok=True)
    window.grab().save(str(screenshot))
    step("screenshot saved", screenshot.exists(), str(screenshot.relative_to(ROOT)))

    window.close()
    app.processEvents()
    print(f"{len(failures)} failure(s)")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
