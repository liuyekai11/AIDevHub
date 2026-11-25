# F4-B3-02-B 交付报告：命令执行闭环

日期：2026-11-24　分支：`feature/p1.3-provider-manager`　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

任务：在 Commands 页面接上 `CommandRunService` 的运行闭环——开始执行、运行状态、输出展示、取消、超时、运行历史。**未修改** B1 六个保护文件，**未修改** B2 的 `service.py` / `launcher.py` / `runner.py` / `live.py` / `history.py`，**未修改** `background.py` / `main_window.py` / `app_services.py`，B3-01、B3-02-A 的既有行为与测试保持。

**本阶段评价标准的回答**：用户可以在 Commands 页面完成一次完整的运行管理流程——选一个已授权计划 → 开始执行 → 看到运行中的计时 → 运行结束后看到服务记录的状态、退出码、stdout/stderr 尾部 → 历史表出现这一条记录；运行中可点「取消运行」，超时由服务终止进程组并在页面显示。**在本 Windows 宿主上「真实进程」这一段是关闭的**（见 §6），页面上能做的是门控允许范围内的全部动作加上运行闭环的完整交互（用替身 launcher 验证）。

## 1. 实现的功能

| 功能 | 页面行为 | 服务接口 |
|---|---|---|
| 开始执行 | 仅「门控允许 ∧ 无后台任务 ∧ 无运行 ∧ 选中计划为 authorized」时启用；点击前重读 `service.plan(id)`，状态非 authorized 或 `spec_hash` 与列表不一致则拒绝并刷新 | `start_run(plan_id)`（后台线程） |
| 重复提交防护 | 运行在飞时 `_start_clicked` 直接返回；`_begin_run` 期间的按钮由 `_update_actions()` 统一禁用；再次调用 `start_run` 由服务答 `command_busy` | 服务单槽 |
| 运行状态 | “当前运行”行：等待启动 → 运行中 N.N s → 状态：{已完成/已失败/已取消/已超时}。**一律取服务**：运行中读 `starting_plan()/starting_seconds()`，结束后读返回的 `plan.state` 与 `RunRecord.outcome` | `starting_plan`、`starting_seconds`、`plan(id)` |
| 实时进度 | 250 ms 子 `QTimer` 在 GUI 线程只做读操作，不阻塞；运行结束后计时器停止 | 同上 |
| 输出 | 运行结束后显示 stdout/stderr 尾部（B2 每条流保留 4 KiB）；空输出显示「（没有输出）」；截断显示截断说明；输出框上限 500 块，长输出不拖慢页面 | `RunRecord.outcome` |
| 取消运行 | 「取消运行」仅在运行在飞时启用；点击只调 `cancel_current()`，提示“已请求取消…”**不预判结果**；最终状态以服务记录为准（取消与自然结束竞态时显示真实结果） | `cancel_current()` |
| 超时 | 页面不自行计时终止；launcher 按 `spec.timeout_seconds`（30 s 默认）终止整个进程组，页面显示「已超时」与“进程组已被强制结束” | launcher（B2） |
| 运行历史 | 运行结束（成功/失败/取消/超时）后重读 `AppServices.run_history()`；UI 不写历史文件 | `run_history()` |
| 运行计划可见 | 计划进入 running 后离开 `open_plans()`，页面用 `_run_tracked` 以 `service.plan(id)` 把运行中/终态计划补进计划表 | `plan(id)` |
| 关闭窗口 | 运行在飞时调 `service.stop_all()`（即进程组终止），**不**用 `task.cancel()`（后者会让排队任务跳过） | `stop_all()` |

## 2. 文件清单

**修改**
- `app/ui/commands_page.py` — 运行闭环主体：`_run_task/_run_plan_id/_last_record/_run_timer`、`run_label`/`output_box` 控件、`_start_clicked`/`_begin_run`/`_poll_run`/`_stop_poll`/`_end_run`/`_run_finished`/`_run_refused`/`_cancel_clicked`、`_run_tracked`、`_update_actions` 统一推导、`_start_refusal`、`close()` 走 `stop_all()`。
- `app/ui/presenters.py` — 新增纯函数：`command_run_phase`、`command_timeout_of`、`command_run_line`、`command_output_pending`、`command_output_view`、`command_run_hint`、`command_run_error_text`；常量 `COMMAND_RUN_PHASE_WAITING/RUNNING`；授权文案改为“可在本页点击「开始执行」”。
- `tests/test_ui_commands_page.py` — 新增 “F4-B3-02-B: the run loop” 段 16 个用例（原 32 → 48）。

**新增**
- `scripts/task_f4_b3_02_b_commands_run_smoke.py` — offscreen 全流程验收（真实 MainWindow + 窗口自己的 `AppServices`，只替换 launcher/identity/history）。
- `scripts/task_f4_b3_02_b_manual_window.py` — 带屏人工验收启动器（真实门控、真实服务；验证 Windows 拒绝路径）。
- `docs/reports/F4_B3_02_B_REPORT.md`（本文件）、`docs/reports/f4_b3_02b_commands_run.png`。

**未改**：B1 六文件（models/catalog/validate/prompt/identity/exceptions）、B2 全部、`app/ui/background.py`、`app/ui/main_window.py`、`app/ui/app_services.py`。

## 3. 页面 ↔ 服务接口对应

| 页面动作 | 页面方法 | 服务方法 | 失败时页面表现 |
|---|---|---|---|
| 开始执行 | `_start_clicked` → `_begin_run` | `start_run(plan_id)` | `_run_refused`：显示错误码文案（`command_launch_unavailable` / `command_busy` / 其他），清空输出框，刷新计划表；计划状态不变 |
| 运行中读数 | `_poll_run` | `starting_plan()`、`starting_seconds()` | 异常只记日志，界面保持上一帧 |
| 读取计划 | `refresh_plans`、`_live_plan`、`_run_tracked` | `open_plans()`、`refused_plans()`、`plan(id)` | 读失败记日志并清空表 |
| 运行结果 | `_run_finished` | `start_run` 返回值 `(plan, record)` | — |
| 取消运行 | `_cancel_clicked` | `cancel_current()` | 返回值 False → “运行刚刚结束，取消请求未生效”；True → “已请求取消…” |
| 历史 | `refresh_history` | `AppServices.run_history()` | 读失败记日志并显示空表 |
| 关闭窗口 | `close()` | `stop_all()` | — |

页面从不构造 `CommandRunService`（读 `services.command_service`），从不调用 `subprocess`。

## 4. 专项测试（真实运行输出）

`pytest tests/test_ui_commands_page.py -q`：**48 passed**（32 既有 + 16 新增）。新增用例覆盖：

- presenter 纯函数（阶段文字、运行行、输出视图、错误文案）；
- 开始执行启用条件（draft / 待确认 / 已授权 / 未选 / 门控关闭）；
- 门控关闭时已授权计划仍禁用且 `_start_clicked` **不触达** `start_run`；
- 正常结束：launcher 收到 executable/argv/cwd/timeout、状态 finished、输出框含 stdout/stderr、hint 含退出码、历史首行、按钮复位；
- 超时显示；取消 → cancelled（handle 观察到 cancel）；
- 取消与自然结束竞态 → 显示真实结果；无运行时取消提示且不调服务；
- 拒绝启动（`supported=False`）：显示错误码、计划仍 authorized、launcher 0 调用、输出框为空、仍可重新开始；
- busy 拒绝；进度轮询出现“运行中”、结束后计时器停止；
- launcher 抛异常 → failed；重复点击防护（launcher 只收到一次调用）；
- 运行结束后 `run_history` 被重读；运行时关闭窗口走服务取消；运行中的计划在计划表里保持可见。

**这些用例使用替身 launcher（`tests/_runner_standin.py`），不代表真实进程启动成功。**

`pytest tests/ -k "command or ui" -q`：**763 passed, 4 skipped**。

## 5. 全量测试

```
pytest tests/ -q
1802 passed, 23 skipped in 143.91s (0:02:23)
```

（进程退出码为既有的 PySide6 退出问题，以 pytest 汇总行为准。）

既有验收脚本复跑：
- `task_f4_b3_01_commands_page_smoke.py` → 0 failure(s)
- `task_f4_b3_02_a_commands_plans_smoke.py` → 0 failure(s)
- `task_f4_b3_02_t_seed_check.py` → 0 failure(s)

新验收脚本 `task_f4_b3_02_b_commands_run_smoke.py` → **0 failure(s)**，20 项 PASS：

```
[PASS] the commands page opens
[PASS] an authorized plan enables 开始执行
[PASS] the run reached 已完成 from the service finished
[PASS] the run line names the final state 状态：已完成 · git status --short · 超时上限 30 s
[PASS] the output box shows the captured stdout
[PASS] the hint shows the exit code 运行已结束：运行完成；退出码 0；耗时 14 ms。本轮已结束。
[PASS] the history table shows the run
[PASS] 取消运行 is available while running
[PASS] the hint says the cancel was requested 已请求取消：服务将终止进程组并记录最终结果…
[PASS] the run reached 已取消 from the service cancelled
[PASS] the launcher handle saw the cancel
[PASS] history now has two runs
[PASS] the run reached 已超时 from the service timeout
[PASS] the hint explains the forced end 运行已结束：运行超时；运行超过超时上限，进程组已被强制结束。
[PASS] a second start hears command_busy 未能开始执行：已有命令正在运行（错误码：command_busy）…
[PASS] the busy-refused plan is still authorized
[PASS] a refused start shows command_launch_unavailable …本机不执行真实命令；命令没有启动，计划状态未改变。
[PASS] the refused plan stays authorized
[PASS] no process factory was reached
[PASS] screenshot saved docs/reports/f4_b3_02b_commands_run.png
0 failure(s)
```

脚本同时把 `subprocess.Popen`（模块级与 launcher 内的引用）换成计数炸弹，**全程 0 触达**。

## 6. 真实进程测试与环境说明

**环境：无 POSIX 宿主。** 任务书要求的 POSIX 真实冒烟（真实 stdout/stderr、正常退出、取消、超时、进程组终止、历史持久化到 `data/run_history.json`）**未验证**。本次开发与测试均在 Windows 11 上完成，该宿主的执行门控 `launch_supported=False`，按设计拒绝真实启动。

**已实际运行的 Windows 侧验证**——`scripts/task_f4_b3_02_b_manual_window.py`（真实 `MainWindow`，真实 `AppServices`，真实 `describe_gate()`）：

```
本机执行门控 launch_supported = False
门控原因：real command execution is not enabled on this host: a Windows child
          process cannot be terminated as a whole tree here, so the launch is
          refused by design
已种入一条已授权计划：git status --short  [authorized]
按钮状态：开始执行=False  取消运行=False
强制调用 service.start_run 的结果：command_launch_unavailable
调用后计划状态：authorized
服务 start_run 累计调用：1（被拒绝的那一次不含进程）
进程工厂触达：0
```

这一条是**真实运行**的：真实窗口、真实门控、真实服务拒绝路径。验证了：门控关闭时按钮禁用；服务自己拒绝；计划保持 authorized；无进程创建。**它不验证任何真实子进程行为。**

**实时输出**：B2 launcher 在运行结束后才交出 4 KiB 尾部，运行期间没有流式输出接口。按规划阶段的决定，采用“进度实时（计时轮询）+ 输出结束后显示”，未改 B2。页面文案明确写了这一点。这是**已知限制**，不是 BUG。

## 7. 已知 BUG 与优先级

| 级别 | 问题 | 影响 | 处置 |
|---|---|---|---|
| P2 | `CommandRunService.running_plan()` 恒返回 None（B2：`_running` 从不赋值） | 页面不使用它，改用 `starting_plan()` + `plan(id)`，无实际影响 | 未改 B2；已登记 |
| P2 | 实时输出受 B2 launcher 限制，运行中只显示计时 | 长时间命令运行期间看不到进度输出 | 用户已同意此方案；流式输出需改 B2 launcher，属后续任务 |
| P3 | 命中超时/取消时，launcher 仍会收集已读到的输出尾部；页面如实显示，但可能为空 | 用户看到“没有输出” | 符合实际数据 |
| P3 | offscreen 截图无中文字体，文字呈方框（与 B3-01/B3-02-A 截图同因） | 仅影响截图可读性 | 不做处理 |

本次修改未引入新的 P0/P1 问题。

## 8. 尚未完成

- **POSIX 真实进程验证**：需要在 Linux/macOS 宿主上重复运行本脚本与 `task_f4_b3_02_b_manual_window.py` 的 POSIX 版本（真实 git、真实取消、真实超时、进程组终止、`run_history.json` 落盘）。**当前标记为未验证。**
- **运行中的流式输出**：需要修改 B2 launcher（增加读取回调），不在本任务范围。
- **人工带屏验收**：`scripts/task_f4_b3_02_b_manual_window.py` 只做了 offscreen 自动退出冒烟（4 秒，0 崩溃、输出符合预期），真实带屏逐按钮验收需你执行。

## 9. 截图

`docs/reports/f4_b3_02b_commands_run.png` — 运行闭环验收结束时的页面：计划表中可见运行过与已拒绝的计划，下方“当前运行”行与“运行输出”框、再下方为运行历史（多条记录）。offscreen 下中文显示为方框（既有环境限制），布局与控件位置可核对。

## 10. 不在本任务内的动作

未提交 Git，未进入下一阶段。等待人工验收。
