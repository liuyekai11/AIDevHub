# F4-B3-02-A 交付报告：命令计划交互功能

日期：2026-11-24　分支：`feature/p1.3-provider-manager`　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

## 1. 实施前检查（先做，严格以代码为准）

| 问题 | 真实答案（代码依据） |
|---|---|
| 创建计划 | `CommandRunService.create_plan(request) -> CommandPlan`；合法请求进 `draft`，非法请求直接存为终态 `refused` 并带 `code`（`service.py:215`） |
| 确认计划 | `confirm(plan_id, *, confirmed_by=ORIGIN_USER)`：`draft → pending_confirm`；`CONFIRMERS=(ORIGIN_USER,)`；非 draft 抛 `command_plan_not_confirmable`（`service.py:282`） |
| 授权计划 | `authorize(plan_id, *, expected_hash=None)`：`pending_confirm → authorized`；**传入 `expected_hash` 时与重算的 spec_hash 不一致会把计划移到 `expired` 并抛 `command_plan_stale`**；成功授权会原子过期上一条已授权计划（`service.py:303`） |
| 拒绝计划 | `refuse(plan_id, *, reason="")`：实际只允许 `draft`、`pending_confirm → refused`（`models.py` 的 `TRANSITIONS`；`authorized` 无 `refused` 出口，抛 `command_plan_invalid_transition`） |
| 被拒绝计划查询 | `refused_plans() -> Tuple[CommandPlan, ...]`（`service.py:671`）；`open_plans()` 只含 draft/pending_confirm/authorized（`service.py:665`） |
| 单条计划查询 | `plan(plan_id) -> Optional[CommandPlan]`（`service.py:661`） |
| 各状态允许的操作 | 见 `models.py` `TRANSITIONS`：draft→{pending_confirm, refused, expired}；pending_confirm→{authorized, refused, expired}；authorized→{running, failed, expired}；其余为终态 |
| 环境门控的影响 | 门控**只拦 `start_run`**：`launch_supported()=False`（Windows）时服务在启动阶段抛 `command_launch_unavailable`；`confirm/authorize/refuse` 不经过进程工厂，因此在本机可用。`LauncherProbe.strict_identity=False`，所以 Windows 上授权不会做身份强校验 |
| 计划对象语义 | `CommandPlan` 不可变；每次状态转移生成 `version+1` 的新实例。页面上持有的行是**当时的副本**，只有 plan_id 稳定 |

**发现的一处代码文档与实际不一致**：`refuse` 的 docstring 写 "draft|pending_confirm|authorized → refused"，与 B1 保护文件 `models.py` 的 `TRANSITIONS` 表冲突。**以转移表为准**（B1 六文件不修改），页面对 `authorized` 不提供「拒绝计划」，并说明原因。详见 §5-P2-1。

## 2. 实际完成的功能

| 任务要求 | 实现 |
|---|---|
| 1. 展示现有命令计划 | `refresh_plans()` 读 `open_plans()` + `refused_plans()`，按 plan_id 保持选中 |
| 2. 展示状态、风险、工作目录、来源、说明 | 表格 6 列：命令 / 状态 / 风险 / 工作目录 / 来源 / 说明（均为中文措辞）；选中后另有 6 行详情（状态、风险、来源、工作目录、说明、结果码） |
| 3. 展示被拒绝的计划 | 拒绝计划进入同一表格的「已拒绝」分组；「说明」列对终态计划显示拒绝原因（如「模型提议的命令被拒绝」） |
| 4. 根据状态展示可用操作 | `confirm/authorize/refuse` 三个按钮按 `view.command_plan_actions(plan)` 启停；不可用时 tooltip 给出原因 |
| 5. 接入服务的确认、授权、拒绝 | `_send()` → `service.confirm / authorize(expected_hash=显示的 spec_hash) / refuse`，在 `BackgroundTask` 中执行 |
| 6. 操作后刷新状态 | `_show_action_result` 先落结果，再 `refresh_plans()` 从服务重读；选中跟随 plan_id |
| 7. 不允许的操作显示明确原因 | 按钮禁用 + tooltip；点击时 `command_action_refusal()` 给出中文原因（如「已授权的计划不能改判为拒绝；它只能被执行，或在新授权、项目切换时过期。」） |
| 8. 防止重复操作与状态过期 | ① 操作中 `_set_busy(True)`：三个操作按钮、刷新、项目下拉全部禁用；② 发送前 `_live_plan()` 向服务取最新副本并重新校验；③ 对话框期间计划被改动时**不发送**，提示「该计划的状态已变化：…」；④ 计划已不在列表（过期）则提示并刷新；⑤ 服务拒绝时显示稳定错误码并刷新列表 |

界面结构（新增部分）：计划表下方新增一行操作按钮（确认计划 / 授权执行 / 拒绝计划）+ 6 行计划详情；「开始执行」保持禁用。

**本任务不启动真实命令**：`start_run` 从未被调用，`Popen` 从未被触达（见 §4）。

## 3. 修改的文件

新增：

- `scripts/task_f4_b3_02_a_commands_plans_smoke.py` — 真实 `MainWindow` 验收脚本（21 项断言 + 截图）。
- `docs/reports/f4_b3_02a_commands_plans.png` — 真实主窗口截图。
- 本报告。

修改：

- `app/ui/commands_page.py` — 计划交互：`ConfirmPlanDialog`、`_action_clicked/_live_plan/_send/_show_action_result/_show_error`、busy 状态、选中管理、`refused_plans` 入表、`close()`。
- `app/ui/presenters.py` — 新增 `COMMAND_RISK_LABELS / COMMAND_ORIGIN_LABELS / COMMAND_ACTIONS / COMMAND_ACTION_STATES / COMMAND_ACTION_LABELS`，函数 `command_risk_label / command_origin_label / command_plan_state / command_plan_terminal / command_plan_actions / command_action_refusal / command_plan_description / command_plan_note`；`command_plan_row` 改用风险/来源中文与「说明」列。
- `tests/test_ui_commands_page.py` — 由 16 个用例扩到 32 个。

未改动：B1 六个保护文件、`service.py`、`launcher.py`、`app_services.py`、`main_window.py`、`theme.py`、B2 的 history/live。

## 4. 服务接口与页面的对应关系

| 服务接口 | 页面入口 | 触发 | 失败处理 |
|---|---|---|---|
| `open_plans()` + `refused_plans()` | `refresh_plans()` | 构造、刷新、操作完成后 | 异常记日志，表格置空，不抛给用户 |
| `plan(plan_id)` | `_live_plan()` | 点击操作按钮时、对话框确认后 | `None`/终态 → 提示并刷新 |
| `confirm(plan_id)` | `_action_clicked("confirm") → _send` | 「确认计划」+ 对话框 OK | `PlanStateError` → `command_error_text` 显示中文+错误码 |
| `authorize(plan_id, expected_hash=显示的 spec_hash)` | `_action_clicked("authorize") → _send` | 「授权执行」+ 对话框 OK | 同上（`command_plan_stale` 时计划已由服务置为 expired） |
| `refuse(plan_id)` | `_action_clicked("refuse") → _send` | 「拒绝计划」+ 对话框 OK | 同上 |
| `start_run` | **无**（本任务不接线） | — | — |

页面不做任何授权或安全判定：状态的可用性只用于**启停按钮与解释**，真正的判定由服务返回的 `code` 决定。

## 5. 测试结果（均为本轮真实运行）

| 运行 | 结果 |
|---|---|
| `pytest tests/test_ui_commands_page.py -q` | **32 passed**（随机顺序与 `-p no:randomly` 均通过） |
| `pytest tests/ -k "ui or command" -q` | **747 passed, 4 skipped** |
| `pytest tests/ -q`（全量） | **1786 passed, 23 skipped in 139.27s** |
| `scripts/task_f4_b3_02_a_commands_plans_smoke.py`（真实 `MainWindow`） | **21 项 PASS，0 failure**，含 `start_run` 调用 0 次、`Popen` 触达 0 次 |

任务书九项测试要求与对应用例：

| 要求 | 用例 |
|---|---|
| 计划展示 | `test_plans_shown_include_refused_ones`、`test_the_selection_switches_the_buttons_and_shows_the_facts` |
| 被拒绝计划展示 | 同上 + `test_an_action_on_a_refused_plan_is_shown_not_done` |
| 确认操作 | `test_confirm_moves_the_plan_and_reshows_the_list` |
| 授权操作 | `test_authorize_moves_the_plan_with_the_shown_hash` |
| 拒绝操作 | `test_refuse_moves_the_plan_and_keeps_it_visible` |
| 非法状态操作 | `test_an_invalid_state_action_shows_the_service_code`、`test_an_authorized_plan_offers_no_refusal_but_explains_why`、`test_plan_actions_follow_the_transition_table`（逐个状态对照 `TRANSITIONS`） |
| 重复操作 | `test_repeated_actions_are_guarded_while_one_runs` |
| Windows 安全门禁 | `test_the_wiring_never_starts_a_run_and_never_creates_a_process`、B3-01 的两个门禁用例 |
| 刷新后状态同步 | `test_after_a_refresh_the_states_come_from_the_service`、`test_a_stale_selection_is_dropped_and_the_list_refreshed`、`test_a_plan_that_changed_behind_the_dialog_is_not_acted_on` |

验收脚本真实输出（节选）：

```
[PASS] both plans are listed (open + refused) rows=2
[PASS] the refused plan is shown as 已拒绝
[PASS] a draft offers confirm and refuse {'confirm': True, 'authorize': False, 'refuse': True}
[PASS] the plan is now 待确认 / 已授权 / 已拒绝
[PASS] the service's start_run was never called
[PASS] no process factory was reached
```

## 6. 已知 BUG 与优先级

1. **P2（服务层文档不一致，本任务不改服务）** `refuse()` 的 docstring 声称支持 `authorized → refused`，而 `models.py` 的 `TRANSITIONS` 不允许该转移，实际抛 `command_plan_invalid_transition`。本任务以转移表为准（B1 保护文件），页面对已授权计划不提供「拒绝计划」并给出原因。**建议**：B1 负责人确认意图——若要支持，改 `TRANSITIONS`（B1 文件）；若不支持，改 `refuse()` 的 docstring。需人工决策。
2. **P2（既有，未修复）** 全量 `pytest` 退出码非 0（PySide6 6.12.0 退出阶段问题，B3-01 已做过 HEAD 基线对照）。本轮同样以汇总行判定：1786 passed。
3. **P3** 页面只展示 open + refused 计划；`expired` 计划（被新授权取代、超时、项目切换）不在列表中——服务没有 `expired_plans()` 查询接口，若需要展示需在服务层加只读查询（不在本任务范围）。被选中的计划若在页面之外过期，点击操作会提示「已不在本会话的命令列表中（可能已过期）」并刷新。
4. **P3** 计划列表不区分项目：`open_plans()`/`refused_plans()` 返回会话内全部计划，页面按原样展示。计划行有工作目录但无项目名列；同一会话多个项目时用户需看工作目录区分。建议后续在服务层提供按项目过滤，或在表格加项目列。
5. **P3** 「开始执行」「取消运行」仍无行为（弹提示）；执行闭环属 B3-02-B 之后。
6. **P3** 本任务未调用 `forget_project()`：项目切换不会让旧项目的计划过期。是否在切项目时调用是 B3 后续的设计决定（会改变服务语义）。
7. **P3** 截图使用 `offscreen` 平台，中文呈方框（平台无字体回退）；布局与控件状态可辨，文字内容以测试与脚本断言为准。

## 7. 尚未完成的功能

- 执行闭环：「开始执行」接线、实时输出、取消（B3-02-B 及以后）；
- 编辑参数（`edit_args`）在页面上的入口；
- expired 计划的展示（需服务层查询接口）；
- 按项目过滤计划；
- AI 提议（`propose`）在页面上的入口。

## 8. 下一步

**B3-02-A 到此结束，等待人工验收；不进入 B3-02-B。**

人工验收建议：启动应用 → 左侧「命令执行 Commands」→ 选择一条草稿计划，点「确认计划」（对话框显示状态/风险/来源/工作目录/说明）→ 表格变「待确认」→ 点「授权执行」→ 变「已授权」且三个按钮变灰 → 选中一条被拒计划，三个按钮均灰、悬停可见原因 → 确认「开始执行」始终灰显。
