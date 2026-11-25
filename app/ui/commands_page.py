"""「命令执行 Commands」：the command page, its gate, plans and runs.

Task F4-B3-01 built the page and showed the gate; F4-B3-02-A added the
plan interaction; F4-B3-02-B wires the run loop. The page **shows** what
the command layer knows — the execution gate of this host, the session's
open and refused plans, the current run and the run history — and lets
the user confirm, authorize, refuse, start and cancel a plan through
``CommandRunService``'s own methods.

The rules the page follows:

* every business action goes to the service (``confirm``/``authorize``/
  ``refuse``/``start_run``/``cancel_current``). The page never decides by
  itself whether an action is allowed: it reads the plan's state only to
  switch its buttons, and an action the service refuses is shown with the
  service's stable code;
* a run's state is read from the service (``starting_plan()`` while it
  runs, ``plan(id)`` and the returned ``RunRecord`` after), never from a
  page flag. Cancelling asks the service and the outcome it records is
  what is shown — a cancel racing a natural end shows the real result;
* the B2 launcher keeps each stream's tail and hands it over when the
  run ends, so the output box shows the result after the run while the
  current-run line ticks the elapsed time;
* the 「开始执行」 button is enabled only on a host that may launch and
  with an authorized plan selected; on a host that may not launch,
  ``start_run`` is never called;
* the gate is still the first fact: on a host that may not launch, the
  banner says so. That gate only concerns running a command — confirming,
  authorizing and refusing a plan are local bookkeeping and remain
  available (the service decides if an authorization can be proven);
* a plan is shown as a *copy* taken when the list was read. Each state
  change makes a new plan version, so the copies in the table go stale;
  after every action the list is re-read from the service, and an action
  is never sent for a plan that is no longer open;
* the page never constructs a :class:`CommandRunService`: it reads the one
  the window's ``AppServices`` built (``services.command_service``), so the
  single-slot rule and the run history have one owner.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import presenters as view
from .app_services import AppServices
from .background import BackgroundTask, is_stopping
from .project_state import ProjectState

logger = logging.getLogger(__name__)

#: Shown before any plan exists.
_IDLE_HINT = ("选择一个「已授权」的计划后点击「开始执行」。确认、授权、拒绝都是"
              "本机操作；运行中的命令可以取消，运行结束后结果与输出显示在下方。")
#: The explanation shown while the host may not launch.
_BLOCKED_HINT = ("本机不能执行真实命令，因此「开始执行」保持禁用。确认、授权与"
                 "拒绝命令计划不启动进程，仍可在此页完成；原因见上方环境状态。")
#: How often the current-run line reads the service while a run is in flight.
_RUN_POLL_MS = 250
#: The output box's block cap (the tails themselves are 4 KiB each).
_OUTPUT_BLOCKS = 500
_PLAN_HEADERS = ("命令", "状态", "风险", "工作目录", "来源", "说明")
_HISTORY_HEADERS = ("完成时间", "命令", "结果", "退出码", "说明")
_HISTORY_ROWS = 50
#: What each plan action's confirmation dialog asks and warns about.
_ACTION_TITLES: Dict[str, str] = {
    "confirm": "确认命令计划",
    "authorize": "授权命令计划",
    "refuse": "拒绝命令计划",
}
_ACTION_QUESTIONS: Dict[str, str] = {
    "confirm": "确认该计划后，它进入「待确认」，可由用户在下一步授权。",
    "authorize": ("授权即表示你同意该计划中的命令与工作目录；授权后可在本页点击"
                  "「开始执行」运行它（本机不可执行的宿主上不会启动）。"),
    "refuse": "拒绝后该计划进入「已拒绝」，不能再确认或授权。",
}


class ConfirmPlanDialog(QDialog):
    """The explicit ``OK`` before a plan changes state.

    The dialog carries the plan's facts and one sentence about what the
    action does. It asks nothing else: the state machine belongs to the
    service. A test substitutes a scripted subclass through
    ``CommandsPage._dialog_cls``.
    """

    def __init__(self, action: str, plan: Any,
                 parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._action = action
        self._plan = plan
        self.setWindowTitle(_ACTION_TITLES.get(action, "命令计划"))
        layout = QVBoxLayout(self)
        message = QLabel(view.command_plan_description(plan))
        message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(message)
        question = QLabel(_ACTION_QUESTIONS.get(action, ""))
        question.setWordWrap(True)
        question.setObjectName("Hint")
        layout.addWidget(question)
        self.buttons = QDialogButtonBox()
        self.ok_button = self.buttons.addButton(
            _ACTION_TITLES.get(action, "确定"), QDialogButtonBox.AcceptRole)
        self.buttons.addButton("取消", QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def action(self) -> str:
        return self._action

    def confirmed(self) -> bool:
        return self.result() == QDialog.Accepted


class CommandsPage(QWidget):
    """Show the execution gate, act on the session's plans, show history."""

    #: The confirmation dialog; a test substitutes a scripted subclass.
    _dialog_cls = ConfirmPlanDialog

    def __init__(self, services: AppServices, parent: Any = None, *,
                 state: Optional[ProjectState] = None):
        super().__init__(parent)
        self._services = services
        self._state = state if state is not None else ProjectState(services)
        #: The gate read once in ``_setup_ui``; ``refresh_gate`` replaces it.
        self.gate: dict = {}
        #: The service the window built; read on demand, never replaced.
        self._command_service: Any = None
        #: Whether this host may create a process (only affects 「开始执行」).
        self.execution_allowed = False
        #: The plans shown, newest first, as copies read from the service.
        self._plans: List[Any] = []
        #: The plan chosen in the table, as the copy that was displayed.
        self._selected: Any = None
        #: The action in flight and the plan it was sent for (duplicate guard).
        self._task: Optional[BackgroundTask] = None
        self._pending_action: str = ""
        self._pending_plan_id: str = ""
        #: The start_run task in flight (duplicate guard; never cancelled
        #: directly — the service's cancel event ends the run).
        self._run_task: Optional[BackgroundTask] = None
        #: The plan the page is running (or last ran), kept visible.
        self._run_plan_id: str = ""
        #: The record of the last finished run (the service's own object).
        self._last_record: Any = None
        #: Reads the service while a run is in flight; a child of the page.
        self._run_timer: Optional[QTimer] = None
        #: How many progress reads happened (a test reads this).
        self._polled = 0
        #: The last action's stable result line.
        self.last_message = ""
        self._shutdown = False
        self._setup_ui()
        self.refresh_gate()
        self.refresh_plans()
        self.refresh_history()
        if state is not None:
            state.changed.connect(self._on_global_project)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        title = QLabel("命令执行 COMMANDS")
        title.setObjectName("PanelTitle")
        layout.addWidget(title)

        row = QHBoxLayout()
        row.addWidget(QLabel("项目："))
        self.project_box = QComboBox()
        self.project_box.setMinimumWidth(240)
        row.addWidget(self.project_box, 1)
        layout.addLayout(row)

        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setObjectName("GateBanner")
        self.banner.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.banner)

        self.gate_table = view.simple_rows_widget(())
        layout.addWidget(self.gate_table)

        actions = QHBoxLayout()
        self.btn_start = QPushButton("开始执行")
        self.btn_start.setEnabled(False)
        self.btn_start.setToolTip("选择一个「已授权」的计划后开始执行。")
        self.btn_cancel = QPushButton("取消运行")
        self.btn_cancel.setEnabled(False)
        self.btn_refresh = QPushButton("刷新")
        actions.addWidget(self.btn_start)
        actions.addWidget(self.btn_cancel)
        actions.addWidget(self.btn_refresh)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.hint = QLabel(_IDLE_HINT)
        self.hint.setWordWrap(True)
        self.hint.setObjectName("Hint")
        layout.addWidget(self.hint)

        run_title = QLabel("当前运行")
        run_title.setObjectName("PanelTitle")
        layout.addWidget(run_title)
        self.run_label = QLabel("")
        self.run_label.setWordWrap(True)
        self.run_label.setObjectName("Hint")
        self.run_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.run_label)
        output_title = QLabel("运行输出（只读；运行结束后显示）")
        output_title.setObjectName("PanelTitle")
        layout.addWidget(output_title)
        self.output_box = QPlainTextEdit()
        self.output_box.setReadOnly(True)
        self.output_box.setMaximumBlockCount(_OUTPUT_BLOCKS)
        self.output_box.setMaximumHeight(160)
        self.output_box.setPlaceholderText("尚未运行命令。")
        self.output_box.setToolTip(
            "进程输出在运行结束后显示（服务保留每条输出流的末尾 4 KiB）。")
        layout.addWidget(self.output_box)

        plans_title = QLabel("本会话的命令计划（含已拒绝）")
        plans_title.setObjectName("PanelTitle")
        layout.addWidget(plans_title)
        self.plans_table = _table(_PLAN_HEADERS)
        self.plans_table.setSelectionMode(QAbstractItemView.SingleSelection)
        layout.addWidget(self.plans_table, 1)

        plan_actions = QHBoxLayout()
        self.btn_confirm = QPushButton("确认计划")
        self.btn_authorize = QPushButton("授权执行")
        self.btn_refuse = QPushButton("拒绝计划")
        self.action_buttons: Dict[str, QPushButton] = {
            "confirm": self.btn_confirm,
            "authorize": self.btn_authorize,
            "refuse": self.btn_refuse,
        }
        for button in self.action_buttons.values():
            button.setEnabled(False)
            plan_actions.addWidget(button)
        plan_actions.addStretch(1)
        layout.addLayout(plan_actions)

        self.plan_label = QLabel(view.command_plan_description(None))
        self.plan_label.setWordWrap(True)
        self.plan_label.setObjectName("Hint")
        self.plan_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.plan_label)

        history_title = QLabel("历史运行记录（本机保存）")
        history_title.setObjectName("PanelTitle")
        layout.addWidget(history_title)
        self.history_table = _table(_HISTORY_HEADERS)
        layout.addWidget(self.history_table, 1)

        self.btn_refresh.clicked.connect(self.refresh_all)
        self.btn_start.clicked.connect(self._start_clicked)
        self.btn_cancel.clicked.connect(self._cancel_clicked)
        self.project_box.currentIndexChanged.connect(self._on_choice)
        self.btn_confirm.clicked.connect(lambda: self._action_clicked("confirm"))
        self.btn_authorize.clicked.connect(
            lambda: self._action_clicked("authorize"))
        self.btn_refuse.clicked.connect(lambda: self._action_clicked("refuse"))
        self.plans_table.itemSelectionChanged.connect(self._selection_changed)
        self._run_timer = QTimer(self)
        self._run_timer.setInterval(_RUN_POLL_MS)
        self._run_timer.timeout.connect(self._poll_run)

    # ------------------------------------------------------------------
    # The gate and the service
    # ------------------------------------------------------------------
    def refresh_gate(self) -> None:
        """Re-read what this host can do; never raises into the page."""
        try:
            gate = self._services.command_gate()
        except Exception:                     # noqa: BLE001 - shown, not raised
            logger.exception("command gate read failed")
            gate = {}
        self.gate = gate if isinstance(gate, dict) else {}
        self.execution_allowed = bool(self.gate.get("launch_supported"))
        self.banner.setText(view.command_gate_text(self.gate))
        gate_rows = view.command_gate_rows(self.gate)
        self.gate_table.set_values(dict(gate_rows))
        if not self._busy() and not self._run_busy():
            self.hint.setText(_IDLE_HINT if self.execution_allowed
                              else _BLOCKED_HINT)
        self._update_actions()

    @property
    def command_service(self) -> Any:
        """The window's one ``CommandRunService`` (built lazily there)."""
        if self._command_service is None:
            self._command_service = self._services.command_service
        return self._command_service

    # ------------------------------------------------------------------
    # Lists
    # ------------------------------------------------------------------
    def refresh_all(self) -> None:
        self.refresh_projects()
        self.refresh_gate()
        self.refresh_plans()
        self.refresh_history()

    def refresh_projects(self) -> None:
        self._state.reload()
        box = self.project_box
        box.blockSignals(True)
        try:
            box.clear()
            for project in self._state.projects:
                box.addItem(self._state.label(project.id), project.id)
            if self._state.current_id is not None:
                index = box.findData(self._state.current_id)
                if index >= 0:
                    box.setCurrentIndex(index)
        finally:
            box.blockSignals(False)

    def refresh_plans(self) -> None:
        """Every open plan and every refused one, newest first.

        A plan change replaces the stored plan with a new version, so the
        rows are rebuilt from the service on every read; the user's
        selection is kept by plan id when that plan is still shown.
        """
        service = self._peek_service()
        if service is None:
            self._plans = []
            _fill(self.plans_table, [])
            self._selection_changed()
            return
        try:
            open_plans = list(service.open_plans())
            refused = list(service.refused_plans())
        except Exception:                     # noqa: BLE001 - shown, not raised
            logger.exception("command plans read failed")
            self._plans = []
            _fill(self.plans_table, [])
            self._selection_changed()
            return
        plans = list(reversed(open_plans)) + list(reversed(refused))
        # A plan leaves ``open_plans`` the moment it starts running. Keep
        # the one the page is running (or last ran) visible, as the
        # service's own copy, so its state is always the service's.
        tracked = self._run_tracked(plans, service)
        if tracked is not None:
            plans.append(tracked)
        self._plans = plans
        wanted = self._selected_plan_id()
        _fill(self.plans_table,
              [view.command_plan_row(plan) for plan in plans],
              [str(plan.plan_id) for plan in plans])
        self._restore_selection(wanted)

    def _run_tracked(self, plans: List[Any], service: Any) -> Any:
        """The service's copy of the run plan, when the list lacks it."""
        plan_id = self._run_plan_id
        if not plan_id or any(str(getattr(plan, "plan_id", "")) == plan_id
                              for plan in plans):
            return None
        try:
            tracked = service.plan(plan_id)
        except Exception:                     # noqa: BLE001 - shown, not raised
            logger.exception("command run plan read failed")
            return None
        if tracked is None:
            return None
        if view.command_plan_state(tracked) in ("draft", "pending_confirm",
                                                "authorized"):
            # Still open but not listed: that is the open list's business.
            return None
        return tracked

    def _selected_plan_id(self) -> str:
        plan = self._selected
        return str(getattr(plan, "plan_id", "") or "")

    def _restore_selection(self, plan_id: str) -> None:
        table = self.plans_table
        row = _row_for_id(self._plans, plan_id) if plan_id else -1
        if row < 0 and plan_id:
            self._selected = None
        table.blockSignals(True)
        try:
            if row >= 0:
                table.selectRow(row)
            else:
                table.clearSelection()
        finally:
            table.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self) -> None:
        """Show the chosen plan's facts and enable only the allowed actions."""
        table = self.plans_table
        row = table.currentRow()
        model = table.selectionModel()
        has = model is not None and model.hasSelection()
        current = self._plans[row] if has and 0 <= row < len(self._plans) \
            else None
        self._selected = current
        plan = self._selected
        self.plan_label.setText(view.command_plan_description(plan))
        allowed = set(view.command_plan_actions(plan))
        blocked = self._busy() or self._run_busy()
        for action, button in self.action_buttons.items():
            enabled = action in allowed and not blocked
            button.setEnabled(enabled)
            self._action_tooltip(button, action, plan, enabled)
        self._update_actions()

    def _action_tooltip(self, button: QPushButton, action: str, plan: Any,
                        enabled: bool) -> None:
        if enabled:
            button.setToolTip(view.command_plan_title(plan))
        elif self._busy() or self._run_busy():
            button.setToolTip("上一个操作或运行尚未完成。")
        else:
            reason = view.command_action_refusal(action, plan)
            button.setToolTip(reason or "该操作当前不可用。")

    # ------------------------------------------------------------------
    # The gate decides the run buttons (single place)
    # ------------------------------------------------------------------
    def _update_actions(self) -> None:
        """Derive 「开始执行」/「取消运行」 from the gate and the service."""
        blocked = self._busy() or self._run_busy()
        start_ok = (self.execution_allowed and not blocked
                    and view.command_plan_state(self._selected) == "authorized")
        self.btn_start.setEnabled(start_ok)
        if not start_ok:
            self.btn_start.setToolTip(self._start_refusal())
        else:
            self.btn_start.setToolTip(
                "执行选中的「已授权」计划：" + view.command_plan_title(
                    self._selected))
        running = self._run_busy()
        self.btn_cancel.setEnabled(running)
        self.btn_cancel.setToolTip(
            "请求取消正在运行的命令；服务将终止其进程组。" if running
            else "当前没有正在运行的命令。")

    def _start_refusal(self) -> str:
        """Why 「开始执行」 is off (a tooltip; the service decides for real)."""
        if not self.execution_allowed:
            return "本机不执行真实命令：" + view.command_code_label(
                "command_launch_unavailable")
        if self._run_busy() or self._busy():
            return "有一个操作或运行正在进行，请稍候。"
        plan = self._selected
        if plan is None:
            return "请先在下方的计划列表中选择一条计划。"
        state = view.command_plan_state(plan)
        if state == "draft":
            return "草稿计划需要先「确认计划」并「授权执行」。"
        if state == "pending_confirm":
            return "待确认计划需要先「授权执行」。"
        return f"「{view.command_state_label(state)}」状态的计划不能开始执行。"

    def _peek_service(self) -> Any:
        """The window's service, or ``None`` when it is not built yet.

        Reading the page must not *build* the service: its construction
        is owned by ``AppServices`` on first real use, and a page that
        only displays an empty plan list has nothing to build it for.
        """
        if self._command_service is None:
            try:
                self._command_service = self._services.peek_command_service()
            except Exception:                 # noqa: BLE001 - shown only
                logger.exception("command service lookup failed")
                return None
        return self._command_service

    def refresh_history(self) -> None:
        """Runs stored by earlier sessions, newest first."""
        try:
            records = list(self._services.run_history(limit=_HISTORY_ROWS))
        except Exception:                     # noqa: BLE001 - shown, not raised
            logger.exception("command history read failed")
            records = []
        rows = [view.command_history_row(record)
                for record in reversed(records)]
        _fill(self.history_table, rows)

    # ------------------------------------------------------------------
    # Plan actions (confirm / authorize / refuse, through the service)
    # ------------------------------------------------------------------
    def _action_clicked(self, action: str) -> None:
        """Ask the dialog, then hand the plan to the service."""
        if self._busy():
            self.hint.setText("上一个操作尚未完成，请稍候。")
            return
        plan = self._selected
        reason = view.command_action_refusal(action, plan)
        if reason:
            # The button should already be disabled; show the reason only.
            self.hint.setText(reason)
            return
        # The selection is a snapshot; ask the service what the plan is now.
        plan = self._live_plan(plan)
        if plan is None:
            self.hint.setText("该计划已不在本会话的命令列表中（可能已过期），"
                              "列表已刷新。")
            self.refresh_plans()
            return
        reason = view.command_action_refusal(action, plan)
        if reason:
            self.hint.setText(f"该计划的状态已变化：{reason}")
            return
        dialog = type(self)._dialog_cls(action, plan, self)
        try:
            dialog.exec()
        except Exception:  # noqa: BLE001 - no confirmation, no action
            logger.exception("the plan confirmation dialog failed")
            accepted = False
        else:
            accepted = dialog.confirmed()
        finally:
            dialog.deleteLater()
        if not accepted:
            self.hint.setText("已取消：计划状态没有变化。")
            return
        # The dialog was open for a while: the plan may have moved on
        # (another window, a superseding authorization). Re-read it and
        # re-check the state so a stale copy is never sent.
        fresh = self._live_plan(plan)
        if fresh is None:
            self.hint.setText("该计划已不在本会话的命令列表中（可能已过期），"
                              "列表已刷新。")
            self.refresh_plans()
            return
        reason = view.command_action_refusal(action, fresh)
        if reason:
            self.hint.setText(f"该计划的状态已变化：{reason}")
            self.refresh_plans()
            return
        self._send(action, fresh)

    def _live_plan(self, shown: Any) -> Any:
        """The service's current copy of ``shown``, or ``None`` if it is
        no longer open (terminal plans are never acted on)."""
        service = self._peek_service()
        plan_id = str(getattr(shown, "plan_id", "") or "")
        if service is None or not plan_id:
            return None
        try:
            current = service.plan(plan_id)
        except Exception:                     # noqa: BLE001 - shown, not raised
            logger.exception("command plan read failed")
            return None
        if current is None or view.command_plan_terminal(current):
            return None
        return current

    def _send(self, action: str, plan: Any) -> None:
        """Hand one action to the service in the background."""
        if self._shutdown or is_stopping():
            return
        plan_id = str(plan.plan_id)
        expected = getattr(plan, "spec_hash", None)
        self._pending_action = action
        self._pending_plan_id = plan_id
        self._set_busy(True, f"正在{view.COMMAND_ACTION_LABELS[action]}…")
        service = self.command_service
        if action == "confirm":
            work = lambda: service.confirm(plan_id)  # noqa: E731
        elif action == "authorize":
            # ``expected_hash`` is what the page displayed: the service
            # expires the plan instead of authorizing a different spec.
            work = lambda: service.authorize(        # noqa: E731
                plan_id, expected_hash=expected)
        else:
            work = lambda: service.refuse(plan_id)   # noqa: E731
        task = BackgroundTask(work)
        self._task = task
        task.signals.completed.connect(self._show_action_result)
        task.signals.failed.connect(self._show_error)
        QThreadPool.globalInstance().start(task)

    def _show_action_result(self, moved: Any) -> None:
        """The service's new plan version: show it, then re-read the list."""
        self._task = None
        self._set_busy(False)
        if self._stale():
            return
        action = self._pending_action
        if action == "confirm":
            message = "已确认：计划进入「待确认」，可由用户授权。"
        elif action == "authorize":
            message = ("已授权：选中它后点击「开始执行」即可运行。"
                       if self.execution_allowed else
                       "已授权：本机不执行真实命令，「开始执行」保持禁用。")
        else:
            message = "已拒绝：该计划不能再确认或授权。"
        self.last_message = message
        self.hint.setText(message)
        self._selected = moved if moved is not None else None
        self._pending_action = ""
        self._pending_plan_id = ""
        self.refresh_plans()

    def _show_error(self, error: BaseException) -> None:
        """A refused action: show the service's stable code, then re-read."""
        self._task = None
        self._set_busy(False)
        if self._stale():
            return
        message = f"操作未完成：{view.command_error_text(error)}"
        self.last_message = message
        self.hint.setText(message)
        self._pending_action = ""
        self._pending_plan_id = ""
        self.refresh_plans()

    # ------------------------------------------------------------------
    # Busy state
    # ------------------------------------------------------------------
    def _busy(self) -> bool:
        return self._task is not None

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.btn_refresh.setEnabled(not busy)
        self.project_box.setEnabled(not busy)
        if busy:
            for button in (*self.action_buttons.values(), self.btn_start,
                           self.btn_cancel):
                button.setEnabled(False)
            self.hint.setText(message)
        else:
            self._selection_changed()          # also calls _update_actions

    def _stale(self) -> bool:
        return self._shutdown or is_stopping()

    def _abandon_task(self) -> None:
        """Forget an in-flight task's display without touching its result."""
        task = self._task
        if task is not None:
            for signal in (task.signals.completed, task.signals.failed):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
        self._task = None
        self._pending_action = ""
        self._pending_plan_id = ""

    # ------------------------------------------------------------------
    # The run loop (start / progress / cancel / result)
    # ------------------------------------------------------------------
    def _run_busy(self) -> bool:
        return self._run_task is not None

    def _start_clicked(self) -> None:
        """开始执行: hand the selected authorized plan to the service.

        The authorization was the explicit act; this second click is the
        user's consent to create the process now. Everything is re-read
        from the service first, and a host that may not launch never
        reaches ``start_run``.
        """
        if self._shutdown or is_stopping():
            return
        if self._busy() or self._run_busy():
            self.hint.setText("有一个操作或运行正在进行，请稍候。")
            return
        if not self.execution_allowed:
            # The button is disabled; the guard is the page's own promise.
            # ``refresh_gate`` also re-shows the blocked hint.
            self.refresh_gate()
            self.hint.setText("无法执行：" + view.command_code_label(
                "command_launch_unavailable"))
            return
        shown = self._selected
        if view.command_plan_state(shown) != "authorized":
            self.hint.setText(self._start_refusal())
            return
        live = self._live_plan(shown)
        if live is None or view.command_plan_state(live) != "authorized":
            self.hint.setText("该计划已不在「已授权」状态（可能已过期或被取代），"
                              "列表已刷新。")
            self.refresh_plans()
            return
        if str(getattr(live, "spec_hash", "")) != str(
                getattr(shown, "spec_hash", "")):
            self.hint.setText("计划内容与显示时不一致，请刷新后重新选择。")
            self.refresh_plans()
            return
        self._begin_run(live)

    def _begin_run(self, plan: Any) -> None:
        """Dispatch ``start_run`` to a worker thread; the page only reads."""
        plan_id = str(plan.plan_id)
        self._run_plan_id = plan_id
        self._last_record = None
        self.run_label.setText(view.command_run_line(
            plan, None, timeout_seconds=view.command_timeout_of(plan)))
        self.output_box.setPlainText(view.command_output_pending(None))
        self.hint.setText("正在启动：" + view.command_plan_title(plan))
        self.last_message = self.hint.text()
        service = self.command_service
        task = BackgroundTask(lambda: service.start_run(plan_id))
        self._run_task = task
        task.signals.completed.connect(self._run_finished)
        task.signals.failed.connect(self._run_refused)
        if self._run_timer is not None:
            self._run_timer.start()
        self._update_actions()
        QThreadPool.globalInstance().start(task)

    def _poll_run(self) -> None:
        """GUI thread, service reads only: elapsed time of the live run."""
        if not self._run_busy() or self._last_record is not None:
            self._stop_poll()
            return
        self._polled += 1
        service = self._peek_service()
        if service is None:
            return
        plan = None
        seconds = None
        try:
            starting = service.starting_plan()
            if starting is not None and str(starting) == self._run_plan_id:
                seconds = service.starting_seconds()
            plan = service.plan(self._run_plan_id)
        except Exception:                     # noqa: BLE001 - display only
            logger.exception("command run poll failed")
            return
        self.run_label.setText(view.command_run_line(plan, seconds))
        self.output_box.setPlainText(view.command_output_pending(seconds))

    def _stop_poll(self) -> None:
        if self._run_timer is not None:
            self._run_timer.stop()

    def _end_run(self) -> None:
        self._stop_poll()
        self._run_task = None

    def _run_finished(self, result: Any) -> None:
        """The service's own result: (finished plan, RunRecord)."""
        self._end_run()
        if self._stale():
            return
        try:
            plan, record = result
        except (TypeError, ValueError):
            logger.error("command run returned an unexpected result")
            self.hint.setText("运行已结束，但服务没有返回结果。")
            self.refresh_plans()
            self.refresh_history()
            self._update_actions()
            return
        self._last_record = record
        outcome = getattr(record, "outcome", None)
        if plan is not None:
            self._run_plan_id = str(plan.plan_id)
        self.run_label.setText(view.command_run_line(
            plan, None, timeout_seconds=view.command_timeout_of(plan)))
        self.output_box.setPlainText(view.command_output_view(outcome))
        message = f"运行已结束：{view.command_run_hint(outcome)}"
        self.last_message = message
        self.hint.setText(message)
        self.refresh_plans()
        self.refresh_history()
        self._update_actions()

    def _run_refused(self, error: BaseException) -> None:
        """The run never started: show the service's stable code."""
        self._end_run()
        if self._stale():
            return
        message = f"未能开始执行：{view.command_run_error_text(error)}"
        self.last_message = message
        self.hint.setText(message)
        self.run_label.setText("")
        self.output_box.setPlainText("")
        self._last_record = None
        self.refresh_plans()                   # the plan is unchanged or moved
        self._update_actions()

    def _cancel_clicked(self) -> None:
        """Ask the service to end the in-flight run; never assume an answer."""
        service = self._peek_service()
        accepted = False
        if service is not None and self._run_busy():
            try:
                accepted = bool(service.cancel_current())
            except Exception:                 # noqa: BLE001 - shown, not raised
                logger.exception("command cancel request failed")
        if not self._run_busy():
            message = "当前没有正在运行的命令。"
        elif accepted:
            message = "已请求取消：服务将终止进程组并记录最终结果…"
        else:
            message = "运行刚刚结束，取消请求未生效；等待服务记录结果…"
        self.last_message = message
        self.hint.setText(message)

    def _on_choice(self, _index: int = -1) -> None:
        data = self.project_box.currentData()
        if isinstance(data, int):
            self._state.select(data)

    def _on_global_project(self, _project_id) -> None:
        box = self.project_box
        box.blockSignals(True)
        try:
            value = self._state.current_id
            if value is not None:
                index = box.findData(value)
                if index >= 0:
                    box.setCurrentIndex(index)
        finally:
            box.blockSignals(False)

    # ------------------------------------------------------------------
    # Closing
    # ------------------------------------------------------------------
    def close(self) -> None:
        self._shutdown = True
        self._stop_poll()
        if self._task is not None:
            self._task.cancel()
        # A start_run task must not be ``cancel()``-ed: that skips a run
        # that has not begun and would leave the display lying. The
        # service's own cancel event ends the process group; the record
        # is still written by the service's thread.
        if self._run_busy():
            service = self._peek_service()
            if service is not None:
                try:
                    service.stop_all()
                except Exception:             # noqa: BLE001 - closing
                    logger.exception("command stop_all failed")


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------
def _row_for_id(plans: List[Any], plan_id: str) -> int:
    for row, plan in enumerate(plans):
        if str(getattr(plan, "plan_id", "") or "") == plan_id:
            return row
    return -1


def _table(headers) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(list(headers))
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    header = table.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.Stretch)
    for column in range(1, len(headers)):
        header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
    return table


def _fill(table: QTableWidget, rows: List[List[str]],
          keys: Optional[List[str]] = None) -> None:
    table.setRowCount(0)
    for index, row in enumerate(rows):
        table.insertRow(index)
        for column, value in enumerate(row):
            table.setItem(index, column, QTableWidgetItem(str(value)))
        if keys is not None and index < len(keys):
            # The row's plan id: what the row stands for, in the service.
            table.item(index, 0).setData(Qt.UserRole, keys[index])


__all__ = ["CommandsPage", "ConfirmPlanDialog"]
