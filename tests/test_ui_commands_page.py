"""F4-B3-01 / B3-02-A / B3-02-B: the 「命令执行」page and its presenters.

The page shows what the command layer knows — the gate, this session's
plans (open **and** refused) and the stored history — and lets the user
confirm, authorize or refuse a plan through ``CommandRunService``. These
cases prove

* it opens inside the main window and reads ``command_service`` through
  ``AppServices`` instead of building its own;
* the gate is shown as-is, and a host that may not launch shows the
  stable ``command_launch_unavailable`` reason with every action disabled;
* the plan list holds open and refused plans, the action buttons follow
  the plan's state, and an action re-reads the plan before sending it;
* a refusal from the service is shown with its stable code, the list is
  re-read after every action, and a stale selection is dropped;
* on a host that may not launch the page makes **no** launch call — the
  service's launch is not invoked at all, and no process factory is
  reachable from here;
* (B3-02-B) the run loop: start hands the plan to ``start_run`` on a
  worker thread, the shown state and output come back from the service,
  cancel goes through ``cancel_current`` and a race shows the real
  result, and history is re-read through ``run_history``. Runs are
  driven with the stand-ins from ``tests/_runner_standin.py`` — no real
  process is ever started here.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QMessageBox, QPushButton,
)

from app.projects.command_runs import launcher as launcher_mod  # noqa: E402
from app.projects.command_runs.history import MemoryHistoryStore  # noqa: E402
from app.projects.command_runs.launcher import RawResult  # noqa: E402
from app.projects.command_runs.models import (  # noqa: E402
    RUN_CANCELLED, RUN_FAILED, RUN_TIMEOUT, STATE_AUTHORIZED,
    STATE_CANCELLED, STATE_FAILED, STATE_FINISHED, STATE_TIMEOUT,
)
from tests import _runner_standin as standin  # noqa: E402
from app.projects.command_runs.live import (  # noqa: E402
    build_service, describe_gate,
)
from app.projects.command_runs.models import (  # noqa: E402
    ORIGIN_AI, ORIGIN_USER, RUN_DONE, CommandRequest, RunOutcome, RunRecord,
)
from app.projects.command_runs.service import CommandRunService  # noqa: E402
from app.ui import presenters as view  # noqa: E402
from app.ui.background import reset_all  # noqa: E402
from app.ui.commands_page import CommandsPage, ConfirmPlanDialog  # noqa: E402
from app.ui.main_window import MainWindow, NAV_ITEMS  # noqa: E402

IS_WINDOWS = os.name == "nt"


@pytest.fixture(autouse=True)
def _rearm():
    """A window closed by an earlier case must not stop this one's tasks."""
    reset_all()
    yield
    reset_all()


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


class FakeServices:
    """The three ``AppServices`` reads the page uses, nothing more."""

    def __init__(self, *, gate=None, service=None, history=(),
                 history_provider=None):
        self.gate = gate if gate is not None else describe_gate()
        self._service = service
        self._history = tuple(history)
        self._history_provider = history_provider
        self.gate_calls = 0
        self.history_calls = 0
        self.peek_calls = 0
        self.builds = 0

    def list_projects(self):
        return []

    def command_gate(self):
        self.gate_calls += 1
        return dict(self.gate)

    @property
    def command_service(self):
        self.builds += 1
        if self._service is None:
            self._service = build_service(
                project_root_for=lambda project_id: None,
                history=MemoryHistoryStore())
        return self._service

    def peek_command_service(self):
        self.peek_calls += 1
        return self._service

    def run_history(self, limit=50):
        self.history_calls += 1
        if self._history_provider is not None:
            return tuple(self._history_provider())[-limit:]
        return self._history[:limit]


def _record(plan_id="p1"):
    return RunRecord(
        plan_id=plan_id, spec_hash="h1", program="git", argv=("status",),
        cwd=".", origin=ORIGIN_USER,
        started_at=datetime(2026, 11, 24, 10, 0, 0),
        finished_at=datetime(2026, 11, 24, 10, 0, 1),
        outcome=RunOutcome(status=RUN_DONE, exit_code=0, stdout_tail="ok"))


def _page(services) -> CommandsPage:
    return CommandsPage(services)


def _request(*, program="git", args=("status", "--short"),
             origin=ORIGIN_USER, reason="查看改动"):
    return CommandRequest(program=program, args=args, origin=origin,
                          project_id=1, cwd=".", reason=reason)


def _plan(svc, **kwargs) -> str:
    return svc.create_plan(_request(**kwargs)).plan_id


def _pump(app, predicate, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _act(app, page, action: str) -> None:
    """Click an action button and wait until its task has landed."""
    page.action_buttons[action].click()
    assert _pump(app, lambda: page._task is None), \
        f"the {action} task never finished"


def _select(app, page, plan_id: str) -> None:
    page.refresh_plans()
    app.processEvents()
    row = next((index for index, plan in enumerate(page._plans)
                if plan.plan_id == plan_id), None)
    assert row is not None, f"plan {plan_id} is not shown"
    page.plans_table.selectRow(row)
    app.processEvents()


@pytest.fixture()
def scripted_ok(monkeypatch):
    """A confirmation dialog that always says OK, as the user did."""
    calls = []

    def _exec(self):
        calls.append(self.action())
        self.accept()
        return self.result()

    scripted = type("_OkDialog", (ConfirmPlanDialog,), {"exec": _exec})
    monkeypatch.setattr(CommandsPage, "_dialog_cls", scripted, True)
    return calls


@pytest.fixture()
def scripted_cancel(monkeypatch):
    def _exec(self):
        self.reject()
        return self.result()

    scripted = type("_CancelDialog", (ConfirmPlanDialog,),
                    {"exec": _exec})
    monkeypatch.setattr(CommandsPage, "_dialog_cls", scripted, True)


@pytest.fixture()
def no_modal_dialog(monkeypatch):
    """Any modal box a bug might open fails the test instead of hanging."""
    def _refuse(*args, **kwargs):
        raise AssertionError("an unexpected modal dialog was opened")

    monkeypatch.setattr(QMessageBox, "information", staticmethod(_refuse),
                        raising=False)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(_refuse),
                        raising=False)
    monkeypatch.setattr(QMessageBox, "question", staticmethod(_refuse),
                        raising=False)


# ----------------------------------------------------------------------
# Presenters
# ----------------------------------------------------------------------
def test_gate_text_and_rows_follow_the_gate_flag():
    open_gate = {"build_enabled": True, "host_supports_launch": True,
                 "launch_supported": True, "identity": "SystemIdentity",
                 "reason": ""}
    closed = {"build_enabled": True, "host_supports_launch": False,
              "launch_supported": False, "identity": "LauncherProbe",
              "reason": "refused by design"}
    assert "允许执行真实命令" in view.command_gate_text(open_gate)
    assert "refused by design" not in view.command_gate_text(open_gate)
    closed_text = view.command_gate_text(closed)
    assert "不执行真实命令" in closed_text
    assert "原因：refused by design" in closed_text
    rows = dict(view.command_gate_rows(closed))
    assert rows["执行能力"] == "不可执行"
    assert rows["宿主探测（host_supports_launch）"] == "未通过"
    assert rows["身份检查器"] == "LauncherProbe"


def test_command_code_label_keeps_unknown_codes_visible():
    label = view.command_code_label("command_launch_unavailable")
    assert "不允许执行真实命令" in label
    assert "整树" in label
    assert view.command_code_label("some_new_code") == "some_new_code"
    assert view.command_state_label("authorized") == "已授权"
    assert view.command_run_status_label("timeout") == "超时"


def test_record_and_outcome_text_use_stable_fields_only():
    record = _record()
    row = view.command_history_row(record)
    assert row[1] == "git status" and row[2] == "完成" and row[3] == "0"
    text = view.command_outcome_text(record.outcome)
    assert "运行完成" in text and "退出码 0" in text and "耗时 0 ms" in text
    assert view.command_output_text(record.outcome) == "标准输出：\nok"
    assert view.command_output_text(None) == ""


def test_plan_rows_for_a_refused_plan_without_a_spec():
    from app.projects.command_runs.service import CommandRunService
    service = CommandRunService(project_root_for=lambda project_id: None)
    plan = service.create_plan(CommandRequest(
        program="python", args=("-c", "print(1)"), origin=ORIGIN_USER,
        project_id=1))
    assert plan.state == "refused" and plan.spec is None
    row = view.command_plan_row(plan)
    assert row[0] == "python -c print(1)"
    assert row[1] == "已拒绝"
    assert row[2] == "中"                # the report's risk, as a word
    assert row[4] == "用户"              # the origin, as a word
    assert row[5] == "该程序不在允许清单内"


def test_plan_actions_follow_the_transition_table():
    """Presenters mirror ``TRANSITIONS``; they never allow more than it."""
    from app.projects.command_runs.models import (
        STATE_AUTHORIZED, STATE_CANCELLED, STATE_DRAFT, STATE_EXPIRED,
        STATE_FAILED, STATE_FINISHED, STATE_PENDING_CONFIRM, STATE_REFUSED,
        STATE_RUNNING, STATE_TIMEOUT, TRANSITIONS,
    )

    class _P:
        def __init__(self, state):
            self.state = state
            self.is_terminal = state not in (
                STATE_DRAFT, STATE_PENDING_CONFIRM, STATE_AUTHORIZED)

    states = (STATE_DRAFT, STATE_PENDING_CONFIRM, STATE_AUTHORIZED,
              STATE_RUNNING, STATE_FINISHED, STATE_TIMEOUT,
              STATE_CANCELLED, STATE_FAILED, STATE_REFUSED, STATE_EXPIRED)
    expected = {
        "confirm": (STATE_PENDING_CONFIRM,),
        "authorize": (STATE_AUTHORIZED,),
        "refuse": (STATE_REFUSED,),
    }
    for state in states:
        offered = view.command_plan_actions(_P(state))
        for action in view.COMMAND_ACTIONS:
            target = expected[action][0]
            # Offered only when the table allows that exact transition.
            assert (action in offered) is (target in TRANSITIONS.get(
                state, ())), (state, action)
        for action in view.COMMAND_ACTIONS:
            if action not in offered:
                assert view.command_action_refusal(action, _P(state)), \
                    (state, action)


def test_an_authorized_plan_offers_no_refusal_but_explains_why():
    """The table has no ``authorized → refused``; the page must not pretend."""
    from app.projects.command_runs.models import (
        STATE_AUTHORIZED, TRANSITIONS,
    )
    assert "refused" not in TRANSITIONS[STATE_AUTHORIZED]
    svc = build_service(project_root_for=lambda project_id: None,
                        history=MemoryHistoryStore())
    plan = svc.create_plan(_request())
    svc.confirm(plan.plan_id)
    plan = svc.authorize(plan.plan_id)
    assert view.command_plan_actions(plan) == ()
    reason = view.command_action_refusal("refuse", plan)
    assert "已授权" in reason and "不能改判" in reason
    with pytest.raises(Exception) as raised:
        svc.refuse(plan.plan_id)
    assert raised.value.code == "command_plan_invalid_transition"


# ----------------------------------------------------------------------
# The page
# ----------------------------------------------------------------------
def test_the_page_reads_the_gate_and_keeps_the_actions_disabled(app):
    gate = {"build_enabled": True, "host_supports_launch": False,
            "launch_supported": False, "identity": "LauncherProbe",
            "reason": "refused by design"}
    services = FakeServices(gate=gate)
    page = _page(services)
    assert services.gate_calls == 1
    assert page.gate == gate
    assert page.execution_allowed is False
    assert "不执行真实命令" in page.banner.text()
    assert "原因：refused by design" in page.banner.text()
    assert all(not button.isEnabled()
               for button in page.findChildren(QPushButton)
               if button.text() in ("开始执行", "取消运行"))
    assert page.btn_refresh.isEnabled()
    assert services.builds == 0          # showing the gate built nothing


def test_the_page_does_not_build_a_second_service(app):
    services = FakeServices()
    page = _page(services)
    # Showing the page builds nothing at all.
    assert services.peek_calls == 1
    assert services.builds == 0 and services._service is None
    assert page.plans_table.rowCount() == 0
    # The page takes the window's one service, however often it asks.
    first = page.command_service
    assert page.command_service is first
    assert first is services._service
    assert services.builds == 1          # built by AppServices, not the page
    assert page.command_service is services.command_service


def test_the_page_uses_the_window_service_and_shows_its_plans(app):
    sink = MemoryHistoryStore()
    service = build_service(project_root_for=lambda project_id: None,
                            history=sink)
    services = FakeServices(service=service)
    page = _page(services)
    assert page.command_service is service
    plan = service.create_plan(CommandRequest(
        program="git", args=("status", "--short"), origin=ORIGIN_USER,
        project_id=1, cwd="."))
    assert plan.allowed, plan.report.codes
    service.confirm(plan.plan_id)
    service.authorize(plan.plan_id)
    page.refresh_plans()
    table = page.plans_table
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "git status --short"
    assert table.item(0, 1).text() == "已授权"
    assert table.item(0, 2).text() == "中"
    assert table.item(0, 4).text() == "用户"


def test_the_page_shows_stored_history_newest_first(app):
    services = FakeServices(history=[_record("old"), _record("new")])
    page = _page(services)
    assert services.history_calls >= 1
    table = page.history_table
    assert table.rowCount() == 2
    assert table.item(0, 1).text() == "git status"


def test_an_unreadable_gate_or_history_is_shown_not_raised(app):
    class Broken(FakeServices):
        def command_gate(self):
            raise RuntimeError("boom")

        def run_history(self, limit=50):
            raise RuntimeError("boom")

    page = _page(Broken())
    assert page.gate == {}
    assert page.execution_allowed is False
    assert page.history_table.rowCount() == 0


# ----------------------------------------------------------------------
# Windows: no launch call, no process
# ----------------------------------------------------------------------
def test_on_windows_the_page_reports_launch_unavailable_and_never_launches(
        app, monkeypatch):
    if not IS_WINDOWS:
        pytest.skip("Windows gate")
    from app.projects.command_runs.service import CommandRunService
    launched = []
    monkeypatch.setattr(CommandRunService, "start_run",
                        lambda self, plan_id: launched.append(plan_id),
                        raising=False)
    made = []
    monkeypatch.setattr(launcher_mod.subprocess, "Popen",
                        lambda *a, **k: made.append(a))

    # The real production wiring: AppServices' own gate and service.
    from app.ui.app_services import AppServices
    from app.core.config import Settings
    services = AppServices.__new__(AppServices)
    services._command_service = None
    services.reader = None
    page = _page(services)
    assert page.gate["launch_supported"] is False
    assert page.gate["reason"] == describe_gate()["reason"]
    assert "命令执行入口已禁用" in page.banner.text()
    assert describe_gate()["reason"] in page.banner.text()
    rows = {}
    for row in range(page.gate_table.rowCount()):
        rows[page.gate_table.item(row, 0).text()] = \
            page.gate_table.item(row, 1).text()
    assert rows["执行能力"] == "不可执行"
    assert rows["不可执行原因"] == describe_gate()["reason"]
    assert page.btn_start.isEnabled() is False
    page.btn_start.click()
    app.processEvents()
    page.refresh_all()
    app.processEvents()
    assert launched == []            # the service's start was never called
    assert made == []                # no process was created


def test_the_launch_unavailable_reason_is_shown_where_it_belongs(app):
    """A gate that refuses renders the stable reason, not an empty banner."""
    if not IS_WINDOWS:
        pytest.skip("Windows gate")
    page = _page(FakeServices())
    assert page.gate["reason"] == describe_gate()["reason"]
    labels = [page.gate_table.item(row, 0).text()
              for row in range(page.gate_table.rowCount())]
    assert len(labels) == 5, labels
    assert labels[4] == "不可执行原因", labels
    assert page.gate_table.item(4, 1).text() == describe_gate()["reason"]


def test_every_fact_row_is_visible_not_only_the_header(app):
    """B3-01-A: five facts must *show*, not merely exist as rows.

    The first version of the page kept all five rows in the model but the
    widget stayed 32 px tall (the empty-table height computed at build
    time), so the acceptance screenshot showed only the header. The height
    now follows the rows, on the initial read and after 「刷新」.
    """
    page = _page(FakeServices())
    for phase, refresh in (("initially", lambda: None),
                           ("after refresh", page.refresh_all)):
        refresh()
        app.processEvents()
        table = page.gate_table
        rows = table.rowCount()
        needed = (table.horizontalHeader().height()
                  + sum(table.rowHeight(row) for row in range(rows)))
        assert rows == 5, phase
        # Every row's rectangle is inside the viewport: nothing is cut off.
        for row in range(rows):
            for column in (0, 1):
                rect = table.visualItemRect(table.item(row, column))
                assert rect.bottom() <= table.viewport().height(), \
                    f"{phase}: row {row} column {column} is cut off"
        assert table.height() >= needed, (phase, table.height(), needed)


def test_the_empty_facts_widget_grows_when_it_is_filled_in(app):
    """The shared ``simple_rows_widget`` fits its rows, from empty or not."""
    widget = view.simple_rows_widget(())
    assert widget.maximumHeight() <= 40        # nothing shown yet
    widget.set_values({"a": "1", "b": "2", "c": "3"})
    assert widget.rowCount() == 3
    needed = (widget.horizontalHeader().height()
              + sum(widget.rowHeight(row) for row in range(3)))
    assert widget.maximumHeight() >= needed
    assert widget.minimumHeight() == widget.maximumHeight()


# ----------------------------------------------------------------------
# Inside the main window
# ----------------------------------------------------------------------
def test_the_commands_row_opens_the_page_inside_the_window(app):
    from app.ui.app_services import AppServices
    from app.ui.main_window import MainWindow
    from app.ui.project_state import ProjectState
    from tests.test_ui_v2_workbench import _FakeAI  # the workbench's fakes

    from app.core.config import Settings
    from app.database import database as db

    services = AppServices(session_factory=db.SessionLocal,
                           settings=Settings(), ai_service=_FakeAI(),
                           environ={})
    window = MainWindow(services)
    try:
        window.show()
        app.processEvents()
        window.nav.setCurrentRow(13)
        app.processEvents()
        page = window.work_area.currentWidget()
        assert isinstance(page, CommandsPage)
        assert page is next(item for item in window.pages
                            if isinstance(item, CommandsPage))
        assert isinstance(window.state, ProjectState)
        assert page._services is services
        assert page._state is window.state
        assert page.project_box.count() == 0     # the test DB has no project
        assert page.btn_start.isEnabled() is False
    finally:
        window.close()


def test_the_commands_page_reads_the_window_single_service():
    """The page never builds a second service: it uses the window's one."""
    built = []

    class _Services(FakeServices):
        @property
        def command_service(self):
            built.append(True)
            return super().command_service

    services = _Services()
    page = _page(services)
    assert built == []                       # opening the page builds none
    first = page.command_service
    assert built == [True]
    assert page._peek_service() is first
    assert page.command_service is first
    assert built == [True]                   # one build, ever


def test_the_commands_page_is_in_the_navigation():
    from app.ui.main_window import PLACEHOLDER_TEXT

    assert NAV_ITEMS[13] == ("命令执行 Commands", "commands")
    assert "命令执行" in PLACEHOLDER_TEXT


# ----------------------------------------------------------------------
# F4-B3-02-A: plan interaction
# ----------------------------------------------------------------------
def _svc() -> CommandRunService:
    return build_service(project_root_for=lambda project_id: None,
                         history=MemoryHistoryStore())


def _show(app, page) -> CommandsPage:
    page.refresh_plans()
    app.processEvents()
    return page


def test_plans_shown_include_refused_ones(app):
    """The list holds open and refused plans, newest first, facts in words."""
    svc = _svc()
    draft = _plan(svc)
    refused = svc.create_plan(_request(
        program="python", args=("-c", "print(1)"), origin=ORIGIN_AI,
        reason="模型提议")).plan_id
    page = _show(app, _page(FakeServices(service=svc)))
    table = page.plans_table
    assert table.rowCount() == 2
    # Newest first within each group, open group before the refused group.
    assert table.item(0, 0).text() == "git status --short"
    assert table.item(0, 1).text() == "草稿"
    assert table.item(0, 2).text() == "中"
    assert table.item(0, 4).text() == "用户"
    assert table.item(0, 5).text() == "查看改动"
    assert table.item(1, 1).text() == "已拒绝"
    assert table.item(1, 4).text() == "AI 提议"
    assert table.item(1, 5).text() == "模型提议的命令被拒绝"
    assert svc.plan(draft).state == "draft"    # nothing was acted on


def test_the_selection_switches_the_buttons_and_shows_the_facts(app):
    svc = _svc()
    good = _plan(svc)
    refused = svc.create_plan(_request(
        program="python", args=("-c", "print(1)"))).plan_id
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, good)
    assert page.btn_confirm.isEnabled()
    assert not page.btn_authorize.isEnabled()
    assert page.btn_refuse.isEnabled()
    description = page.plan_label.text()
    assert "草稿" in description and "风险：中" in description
    assert "来源：用户" in description and "说明：查看改动" in description
    _select(app, page, refused)
    assert all(not button.isEnabled()
               for button in page.action_buttons.values())
    assert "已拒绝" in page.plan_label.text()


def test_confirm_moves_the_plan_and_reshows_the_list(app, scripted_ok):
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    _act(app, page, "confirm")
    assert scripted_ok == ["confirm"]
    assert svc.plan(plan_id).state == "pending_confirm"
    assert page.plans_table.item(0, 1).text() == "待确认"
    assert "已确认" in page.hint.text()
    # After the action the selection follows the same plan, now pending.
    assert page._selected is not None and \
        page._selected.plan_id == plan_id
    assert page.btn_authorize.isEnabled()


def test_authorize_moves_the_plan_with_the_shown_hash(app, scripted_ok):
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    svc.confirm(plan_id)
    _select(app, page, plan_id)
    _act(app, page, "authorize")
    assert scripted_ok == ["authorize"]
    assert svc.plan(plan_id).state == "authorized"
    assert "已授权" in page.hint.text()
    assert "开始执行" in page.hint.text()
    # Authorized: nothing further offered (the table has no exit to refused).
    assert all(not button.isEnabled()
               for button in page.action_buttons.values())


def test_refuse_moves_the_plan_and_keeps_it_visible(app, scripted_ok):
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    _act(app, page, "refuse")
    assert scripted_ok == ["refuse"]
    assert svc.plan(plan_id).state == "refused"
    # Still shown, in the refused group, with no actions.
    _select(app, page, plan_id)
    assert page.plans_table.item(0, 1).text() == "已拒绝"
    assert all(not button.isEnabled()
               for button in page.action_buttons.values())
    assert "已拒绝" in page.hint.text()


def test_a_cancelled_dialog_changes_nothing(app, scripted_cancel):
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    page.btn_confirm.click()
    app.processEvents()
    assert svc.plan(plan_id).state == "draft"
    assert "已取消" in page.hint.text()
    assert page._task is None


def test_an_action_on_a_refused_plan_is_shown_not_done(app):
    svc = _svc()
    plan_id = svc.create_plan(_request(
        program="python", args=("-c", "print(1)"))).plan_id
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    # The buttons are all off; the reason is asked for, not a service call.
    page._action_clicked("confirm")
    assert "已拒绝" in page.hint.text()
    assert svc.plan(plan_id).state == "refused"


def test_an_invalid_state_action_shows_the_service_code(app, scripted_ok):
    """When the service refuses, the page shows the stable code, not a
    traceback — and re-reads the list so the row tells the truth.

    The page re-checks the state before sending, so a click cannot reach
    this on its own; the last line of defence is proven directly at the
    seam the page uses to talk to the service: ``_send`` a draft plan to
    ``authorize`` and watch the refusal come back as a stable code.
    """
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    page._send("authorize", svc.plan(plan_id))
    assert _pump(app, lambda: page._task is None)
    assert "操作未完成" in page.hint.text()
    assert "command_plan_not_confirmable" in page.hint.text()
    assert svc.plan(plan_id).state == "draft"    # nothing was moved
    assert page.plans_table.item(0, 1).text() == "草稿"  # list re-read


def test_a_stale_selection_is_dropped_and_the_list_refreshed(app, scripted_ok):
    """A plan that expired behind the page is not acted on."""
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)
    svc.expire(plan_id)              # behind the page's back
    page._action_clicked("refuse")
    assert page._task is None          # nothing was sent
    assert "已不在本会话的命令列表中" in page.hint.text()
    assert svc.plan(plan_id).state == "expired"
    assert table_ids(page) == []       # expired plans are not shown


def table_ids(page) -> list:
    return [str(plan.plan_id) for plan in page._plans]


def test_repeated_actions_are_guarded_while_one_runs(app, monkeypatch,
                                                     scripted_ok):
    """The second action while the first is in flight changes nothing."""
    import threading

    svc = _svc()
    first = _plan(svc)
    second = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))

    calls = []
    release = threading.Event()
    real_confirm = CommandRunService.confirm

    def held_confirm(self, plan_id, **kwargs):
        calls.append(plan_id)
        if len(calls) == 1:
            release.wait(10.0)          # the first call is held in flight
        return real_confirm(self, plan_id, **kwargs)

    monkeypatch.setattr(CommandRunService, "confirm", held_confirm)
    _select(app, page, first)
    page.btn_confirm.click()
    assert _pump(app, lambda: page._task is not None)
    assert page._busy()
    # The buttons are disabled while busy; driving the handler directly
    # still proves the door is shut even if a click slips through.
    page._action_clicked("refuse")
    assert "上一个操作尚未完成" in page.hint.text()
    assert page._task is not None
    release.set()
    assert _pump(app, lambda: page._task is None)
    assert calls == [first]             # only the first confirm reached it
    assert svc.plan(first).state == "pending_confirm"
    assert svc.plan(second).state == "draft"


def test_after_a_refresh_the_states_come_from_the_service(app, scripted_ok):
    """「刷新」 re-reads both lists; the rows never show a cached state."""
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    assert page.plans_table.item(0, 1).text() == "草稿"
    svc.confirm(plan_id)
    svc.refuse(_plan(svc))
    page.refresh_all()
    app.processEvents()
    states = [page.plans_table.item(row, 1).text()
              for row in range(page.plans_table.rowCount())]
    assert "待确认" in states and "已拒绝" in states
    assert "草稿" not in states


def test_the_wiring_never_starts_a_run_and_never_creates_a_process(
        app, monkeypatch, scripted_ok):
    """Plan actions are local: no start_run call, no process factory."""
    if not IS_WINDOWS:
        pytest.skip("Windows gate")
    launched = []
    monkeypatch.setattr(CommandRunService, "start_run",
                        lambda self, plan_id: launched.append(plan_id),
                        raising=False)
    made = []
    monkeypatch.setattr(launcher_mod.subprocess, "Popen",
                        lambda *a, **k: made.append(a))

    from app.ui.app_services import AppServices
    services = AppServices.__new__(AppServices)
    services._command_service = None
    services.reader = None
    page = _page(services)
    svc = page.command_service
    plan_id = svc.create_plan(_request()).plan_id
    _select(app, page, plan_id)
    _act(app, page, "confirm")
    _act(app, page, "authorize")
    _act(app, page, "refuse")     # would be refused: plan is authorized
    page.btn_start.click()        # disabled, guarded twice
    page.refresh_all()
    app.processEvents()
    assert svc.plan(plan_id).state == "authorized"
    assert launched == []         # the service's start was never called
    assert made == []             # no process was created


def test_a_plan_that_changed_behind_the_dialog_is_not_acted_on(
        app, monkeypatch):
    """The dialog opened on a draft; the service confirms it meanwhile.

    The OK is answered, but the plan is no longer in the state the user
    was looking at — the page asks the service first and does not send.
    """
    svc = _svc()
    plan_id = _plan(svc)
    page = _show(app, _page(FakeServices(service=svc)))
    _select(app, page, plan_id)

    def _exec_then_move(self):
        # Another window confirms the plan while this dialog is open.
        CommandRunService.confirm(svc, plan_id)
        self.accept()
        return self.result()

    scripted = type("_MovingDialog", (ConfirmPlanDialog,),
                    {"exec": _exec_then_move})
    monkeypatch.setattr(CommandsPage, "_dialog_cls", scripted, True)
    page.btn_confirm.click()
    app.processEvents()
    assert page._task is None             # nothing was sent
    assert "状态已变化" in page.hint.text()
    assert svc.plan(plan_id).state == "pending_confirm"
    assert svc.plan(plan_id).version == 2  # the one confirm only


def test_the_dialog_shows_the_plan_facts_before_an_ok(app):
    """The dialog carries state, risk, origin, cwd and the note."""
    from PySide6.QtWidgets import QLabel

    svc = _svc()
    plan_id = _plan(svc)
    dialog = ConfirmPlanDialog("confirm", svc.plan(plan_id))
    try:
        text = "\n".join(label.text() for label in dialog.findChildren(QLabel))
        assert "状态：草稿" in text
        assert "风险：中" in text
        assert "来源：用户" in text
        assert "工作目录：." in text
        assert "说明：查看改动" in text
        assert dialog.windowTitle() == "确认命令计划"
        assert dialog.action() == "confirm"
        assert dialog.confirmed() is False      # not shown yet
    finally:
        dialog.deleteLater()


# ----------------------------------------------------------------------
# F4-B3-02-B: the run loop (stand-in launcher; no real process)
# ----------------------------------------------------------------------
RUN_ROOT = r"D:\work\demo"


def _open_gate():
    return {"build_enabled": True, "host_supports_launch": True,
            "launch_supported": True, "identity": "FakeIdentity", "reason": ""}


def _run_svc(*, launcher=None, identity=None):
    return CommandRunService(
        project_root_for=lambda project_id: RUN_ROOT,
        identity=identity if identity is not None else standin.FakeIdentity(),
        launcher=launcher if launcher is not None else standin.FakeLauncher(),
        history=MemoryHistoryStore())


def _run_page(*, launcher=None, identity=None, gate=None):
    svc = _run_svc(launcher=launcher, identity=identity)
    services = FakeServices(
        gate=gate if gate is not None else _open_gate(), service=svc,
        history_provider=svc.records)
    page = _page(services)
    return page, svc, services


def _authorize(svc, **kwargs) -> str:
    plan_id = _plan(svc, **kwargs)
    svc.confirm(plan_id)
    svc.authorize(plan_id)
    return plan_id


def _click_start(app, page) -> None:
    page.btn_start.click()
    app.processEvents()


def _wait_run(app, page, timeout: float = 20.0) -> bool:
    return _pump(app, lambda: not page._run_busy(), timeout=timeout)


def _wait_started(app, page, timers: int = 3, timeout: float = 5.0) -> None:
    """Pump until the progress timer has fired a few times (it runs only
    while a run is in flight, so this also proves the run started)."""
    _pump(app, lambda: page._polled >= timers, timeout=timeout)


def _states(page):
    return [page.plans_table.item(row, 1).text()
            for row in range(page.plans_table.rowCount())]


def test_run_presenters_name_the_phase_from_service_reads():
    assert view.command_run_phase(None) == "等待启动"
    assert view.command_run_phase(0.0) == "运行中 0.0 s"
    assert view.command_run_phase(3.04) == "运行中 3.0 s"
    assert view.command_run_phase(-2) == "运行中 0.0 s"
    page, svc, _ = _run_page()
    try:
        plan_id = _authorize(svc)
        plan = svc.plan(plan_id)
        line = view.command_run_line(plan, None)
        assert line.startswith("等待启动")
        assert "git status --short" in line
        assert f"超时上限 {view.command_timeout_of(plan)} s" in line
        assert view.command_run_phase(None) in view.command_output_pending(None)
        assert "运行结束后显示" in view.command_output_pending(None)
        assert view.command_output_view(None) == "（没有输出）"
        assert view.command_output_view(RunOutcome(
            status=RUN_DONE, exit_code=0, stderr_truncated=True)) == (
            "（没有输出）\n\n输出已截断：只保留本轮输出的末尾部分。")
        busy = type("E", (Exception,), {"code": "command_busy"})()
        text = view.command_run_error_text(busy)
        assert "已有命令正在运行" in text and "command_busy" in text
        gate = type("E", (Exception,), {"code": "command_launch_unavailable"})()
        assert "计划状态未改变" in view.command_run_error_text(gate)
        assert "进程组已被强制结束" in view.command_run_hint(RunOutcome(
            status=RUN_TIMEOUT, elapsed_ms=30000))
    finally:
        page.deleteLater()


def test_start_is_off_until_an_authorized_plan_is_selected(app):
    page, svc, _ = _run_page()
    try:
        assert page.btn_start.isEnabled() is False           # nothing selected
        draft = _plan(svc)
        _select(app, page, draft)
        assert page.btn_start.isEnabled() is False
        assert "授权" in page.btn_start.toolTip()
        pending = _plan(svc)
        svc.confirm(pending)
        _select(app, page, pending)
        assert page.btn_start.isEnabled() is False
        authorized = _authorize(svc)
        _select(app, page, authorized)
        assert page.btn_start.isEnabled() is True
        assert page.btn_cancel.isEnabled() is False
    finally:
        page.deleteLater()


def test_a_closed_gate_keeps_start_off_for_an_authorized_plan(app,
                                                              monkeypatch):
    launched = []
    monkeypatch.setattr(CommandRunService, "start_run",
                        lambda self, plan_id: launched.append(plan_id),
                        raising=False)
    gate = dict(_open_gate(), launch_supported=False,
                host_supports_launch=False, reason="test host")
    page, svc, _ = _run_page(gate=gate)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        assert page.btn_start.isEnabled() is False
        assert "本机不执行真实命令" in page.btn_start.toolTip()
        page._start_clicked()                 # the guard, not just the button
        app.processEvents()
        assert launched == []
        assert page.hint.text().startswith("无法执行：")
    finally:
        page.deleteLater()


def test_start_runs_the_plan_and_shows_the_service_result(app):
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_DONE, exit_code=0, stdout_tail="hello out",
        stderr_tail="warn", elapsed_ms=12))
    page, svc, services = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        before = services.history_calls
        _click_start(app, page)
        assert _wait_run(app, page)
        call = launcher.calls[0]
        assert call["executable"]
        assert call["timeout_seconds"] == view.command_timeout_of(
            svc.plan(plan_id))
        assert svc.plan(plan_id).state == STATE_FINISHED
        assert "状态：已完成" in page.run_label.text()
        box = page.output_box.toPlainText()
        assert "标准输出" in box and "hello out" in box
        assert "标准错误" in box and "warn" in box
        assert "退出码 0" in page.hint.text()
        assert "已完成" in _states(page)
        assert services.history_calls > before
        first = [page.history_table.item(0, c).text()
                 for c in range(page.history_table.columnCount())]
        assert "git status --short" in first[1]
        assert first[2] == "完成"
        assert page.btn_start.isEnabled() is False     # plan is terminal now
        assert page.btn_cancel.isEnabled() is False
    finally:
        page.deleteLater()


def test_a_timeout_is_shown_from_the_recorded_outcome(app):
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_TIMEOUT, exit_code=None, elapsed_ms=30000,
        message="the run exceeded its timeout"))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _wait_run(app, page)
        assert svc.plan(plan_id).state == STATE_TIMEOUT
        assert "状态：已超时" in page.run_label.text()
        assert "运行超时" in page.hint.text()
        assert "进程组已被强制结束" in page.hint.text()
        assert "已超时" in _states(page)
    finally:
        page.deleteLater()


def test_cancel_asks_the_service_and_shows_its_real_result(app):
    launcher = standin.FakeLauncher(
        wait_seconds=30.0,
        on_cancel=RawResult(status=RUN_CANCELLED, exit_code=None))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy()
                     and launcher.handles)
        assert page.btn_cancel.isEnabled() is True
        page.btn_cancel.click()
        app.processEvents()
        assert "已请求取消" in page.hint.text()
        assert _wait_run(app, page)
        assert launcher.handles[0].cancelled is True
        assert svc.plan(plan_id).state == STATE_CANCELLED
        assert "状态：已取消" in page.run_label.text()
        assert "运行取消" in page.hint.text()
    finally:
        page.deleteLater()


def test_a_cancel_racing_the_natural_end_shows_the_real_status(app,
                                                               monkeypatch):
    launcher = standin.FakeLauncher(wait_seconds=0.3, result=RawResult(
        status=RUN_DONE, exit_code=0, stdout_tail="done"))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        # The cancel finds no run to end: the run is finishing on its own.
        monkeypatch.setattr(CommandRunService, "cancel_current",
                            lambda self: False)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy())
        page._cancel_clicked()
        assert "运行刚刚结束" in page.hint.text()
        assert _wait_run(app, page)
        assert svc.plan(plan_id).state == STATE_FINISHED
        assert "运行完成" in page.hint.text()
    finally:
        page.deleteLater()


def test_cancel_without_a_run_says_so_and_asks_nothing(app, monkeypatch):
    asked = []
    monkeypatch.setattr(CommandRunService, "cancel_current",
                        lambda self: asked.append(1) or True)
    page, svc, _ = _run_page()
    try:
        assert page.btn_cancel.isEnabled() is False
        page._cancel_clicked()
        assert "当前没有正在运行的命令" in page.hint.text()
        assert asked == []
    finally:
        page.deleteLater()


def test_a_refused_start_shows_the_code_and_leaves_the_plan_authorized(app):
    launcher = standin.FakeLauncher(supported=False)
    page, svc, _ = _run_page(launcher=launcher)   # the gate lies: open
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        assert page.btn_start.isEnabled() is True
        _click_start(app, page)
        assert _wait_run(app, page)
        text = page.hint.text()
        assert "command_launch_unavailable" in text
        assert "计划状态未改变" in text
        assert launcher.calls == []
        assert svc.plan(plan_id).state == STATE_AUTHORIZED
        assert page.output_box.toPlainText() == ""
        _select(app, page, plan_id)
        assert page.btn_start.isEnabled() is True       # still startable
    finally:
        page.deleteLater()


def test_a_busy_refusal_is_shown_with_its_code(app):
    launcher = standin.FakeLauncher(wait_seconds=30.0,
                                    on_cancel=RawResult(
                                        status=RUN_CANCELLED))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        first = _authorize(svc)
        _select(app, page, first)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy() and launcher.handles)
        # A second plan in the single slot: the service's ``command_busy``
        # is what the second start hears.
        second = _authorize(svc)
        page._begin_run(svc.plan(second))
        assert _pump(app, lambda: "command_busy" in page.hint.text(),
                     timeout=10)
        assert svc.plan(second).state == STATE_AUTHORIZED
        svc.cancel_current()
        _pump(app, lambda: svc.plan(first).state == STATE_CANCELLED,
              timeout=10)
    finally:
        page.deleteLater()


def test_the_progress_line_ticks_while_the_run_is_in_flight(app):
    launcher = standin.FakeLauncher(wait_seconds=30.0,
                                    on_cancel=RawResult(
                                        status=RUN_CANCELLED))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        _wait_started(app, page, timers=4)
        assert "运行中" in page.run_label.text()
        assert "git status --short" in page.run_label.text()
        assert "运行结束后显示" in page.output_box.toPlainText()
        page.btn_cancel.click()
        assert _wait_run(app, page)
        assert page._run_timer.isActive() is False
    finally:
        page.deleteLater()


def test_a_launcher_exception_is_recorded_as_a_failed_run(app):
    launcher = standin.FakeLauncher(raises=RuntimeError("boom"))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _wait_run(app, page)
        assert svc.plan(plan_id).state == STATE_FAILED
        assert "状态：失败" in page.run_label.text()
        assert "运行失败" in page.hint.text()
        assert "command_process_failed" in page.hint.text()
    finally:
        page.deleteLater()


def test_a_second_start_click_while_running_is_guarded(app):
    launcher = standin.FakeLauncher(wait_seconds=30.0,
                                    on_cancel=RawResult(
                                        status=RUN_CANCELLED))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy() and launcher.handles)
        assert page.btn_start.isEnabled() is False
        page.btn_start.click()
        app.processEvents()
        assert len(launcher.calls) == 1
        page.btn_cancel.click()
        assert _wait_run(app, page)
    finally:
        page.deleteLater()


def test_history_is_reread_through_run_history_after_a_run(app):
    launcher = standin.FakeLauncher(result=RawResult(
        status=RUN_DONE, exit_code=3))
    page, svc, services = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        before = services.history_calls
        _click_start(app, page)
        assert _wait_run(app, page)
        assert services.history_calls > before
        assert page.history_table.rowCount() == 1
        assert page.history_table.item(0, 3).text() == "3"
    finally:
        page.deleteLater()


def test_closing_mid_run_ends_it_through_the_service(app):
    launcher = standin.FakeLauncher(wait_seconds=30.0,
                                    on_cancel=RawResult(
                                        status=RUN_CANCELLED))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy() and launcher.handles)
        page.close()
        assert page._run_timer.isActive() is False
        assert _pump(app, lambda: svc.plan(plan_id).state ==
                     STATE_CANCELLED, timeout=10)
    finally:
        page.deleteLater()


def test_the_run_plan_stays_visible_while_running_and_after(app):
    launcher = standin.FakeLauncher(wait_seconds=30.0,
                                    on_cancel=RawResult(
                                        status=RUN_CANCELLED))
    page, svc, _ = _run_page(launcher=launcher)
    try:
        plan_id = _authorize(svc)
        _select(app, page, plan_id)
        _click_start(app, page)
        assert _pump(app, lambda: page._run_busy() and launcher.handles)
        page.refresh_plans()
        app.processEvents()
        assert "运行中" in _states(page)
        page.btn_cancel.click()
        assert _wait_run(app, page)
        assert "已取消" in _states(page)
        assert any(plan.plan_id == plan_id for plan in page._plans)
    finally:
        page.deleteLater()
