# F4-B3-02-A-T 交付报告：命令计划人工验收测试数据准备

日期：2026-11-24　分支：`feature/p1.3-provider-manager`　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

任务：为已完成的 B3-02-A 命令计划交互准备人工验收用的测试计划。**本任务不新增产品功能、不改页面、不改服务层、不改 B1 六文件**，只新增验收脚手架。

## 1. 实施前检查：创建计划的真实接口（以代码为准）

| 检查项 | 真实答案 |
|---|---|
| 创建接口 | `CommandRunService.create_plan(CommandRequest) -> CommandPlan`；合法请求进 `draft`；非法请求直接存为终态 `refused` 并带 `code` |
| 状态推进 | `confirm(plan_id)`：draft→pending_confirm；`authorize(plan_id)`：pending_confirm→authorized；`refuse(plan_id)`：draft/pending_confirm→refused（`models.py` `TRANSITIONS` 为准，authorized 无 refused 出口） |
| 查询 | `open_plans()`（draft/pending_confirm/authorized）、`refused_plans()`、`plan(plan_id)` |
| **计划的持久性** | `live.py` 原文：*"Plans themselves stay in memory — they are a session intent, not a record"* → **计划是会话内存态，没有数据库/磁盘存储** |
| 由此得出的结论 | **单独运行一个“种子脚本”再另起窗口是无效的**（计划会随种子进程销毁）。种子必须发生在**将展示窗口的同一进程、同一服务实例**中 → 种子模块由启动器导入，并在 `app.exec()` 之前执行 |

可用作无副作用种子的命令（真实探测结果）：

```
git status --short | git log --oneline -n5 | git branch | git remote | git rev-parse HEAD
  → 均为 allowed draft，risk = medium（中），cwd="." 合法（cwd="" 被拒）
python -c print(1)（origin=AI） → 创建即 refused，code=command_ai_proposal_refused
```

## 2. 测试数据准备方法

新增两个脚手架文件（不进入 `app/`，不影响生产代码）：

| 文件 | 作用 |
|---|---|
| `scripts/f4_b3_02_t_seed.py` | 种子模块：在**窗口自己的** `CommandsPage.command_service` 上用公开 API 创建并推进四条计划；整个种入过程对 `CommandRunService.start_run`、`launcher.subprocess.Popen`、`subprocess.Popen` 打点计数 |
| `scripts/task_f4_b3_02_t_manual_window.py` | **人工验收启动器**：完全镜像 `app/main.py` 的启动序列（settings → logging → `QApplication` → `apply_theme` → `init_db` → `MainWindow()` → 切到 Commands 页 → 种入 → `show()` → `exec()`），退出时打印整个会话的 start_run / Popen 计数 |
| `scripts/task_f4_b3_02_t_seed_check.py` | 无头自检（offscreen）：同样的启动与种入，逐项断言计划已在表格中、状态正确，并截图 |

运行（**不加** `QT_QPA_PLATFORM=offscreen`）：

```
.venv/Scripts/python.exe scripts/task_f4_b3_02_t_manual_window.py
```

种入的四条计划（说明列统一以 `【B3-02-A-T 验收】` 开头，与真实用户计划可区分）：

| 计划 | 命令 | 种子后的状态 | 验收时预期 |
|---|---|---|---|
| 草稿计划 | `git status --short`（用户来源） | 草稿 | 「确认计划」「拒绝计划」可用 |
| 待确认计划 | `git log --oneline -n5`（用户来源） | 待确认 | 「授权执行」「拒绝计划」可用 |
| 已授权计划 | `git branch`（用户来源） | 已授权 | 三个操作均不可用 |
| 已拒绝计划 | `python -c print(1)`（AI 来源） | 已拒绝 | 三个操作均不可用，说明列显示「模型提议的命令被拒绝」 |

已满足的任务约束：

1. 全部经 `CommandRunService` 的 `create_plan / confirm / authorize / refuse`——**没有**直接改 plans 字典或任何持久化数据；
2. 命令全部只读、无副作用；
3. **从未**调用 `start_run`，**从未**触达任何进程创建工厂（种入期与会话期分别计数，均为 0）；
4. 未绕过 `command_gate()`：服务与页面仍是同一实例（`page.command_service`，即窗口 `AppServices.command_service`）；
5. B1 六个保护文件、B3-01 页面功能、B3-02-A 页面代码均未改动。

**已知编排约束**：服务同一时刻只保留一条 `authorized` 计划（新授权会原子过期旧的），因此“已授权”只能准备一条；发起的授权位于 `pending_confirm→authorized` 的正常转移路径上。

## 3. 测试结果（真实运行证据）

`scripts/task_f4_b3_02_t_seed_check.py` 真实输出（节选）：

```
[PASS] the commands page is open row=13
[PASS] seeding reported no error
   草稿计划: state=draft listed=yes
   待确认计划: state=pending_confirm listed=yes
   已授权计划: state=authorized listed=yes
   已拒绝计划: state=refused listed=yes
[PASS] nothing was started start_run=0
[PASS] no process factory was reached Popen=0
[PASS] the table has exactly the four seeded rows rows=4
[PASS] the columns are 命令/状态/风险/工作目录/来源/说明
...（四行 × 5 项断言全部 PASS）
[PASS] 草稿计划   enables {'confirm': True,  'authorize': False, 'refuse': True}
[PASS] 待确认计划 enables {'confirm': False, 'authorize': True,  'refuse': True}
[PASS] 已授权计划 enables {'confirm': False, 'authorize': False, 'refuse': False}
[PASS] 已拒绝计划 enables {'confirm': False, 'authorize': False, 'refuse': False}
[PASS] the plan note is shown for the selection
[PASS] screenshot saved docs/reports/f4_b3_02t_seeded_plans.png
0 failure(s)
```

启动器冒烟（offscreen 下运行**同一个启动器文件**，3 秒后自动退出）：

```
草稿计划 / 待确认计划 / 已授权计划 / 已拒绝计划   均 listed=yes
种入期间 start_run 调用：0  进程工厂触达：0
窗口已关闭。整个会话内 start_run 累计调用：0
整个会话内进程工厂触达：0
```

截图 `docs/reports/f4_b3_02t_seeded_plans.png` 已人工查看：计划表 4 行、选中行后按钮行与详情正常（offscreen 平台无中文字体，文字显示为方框，与 B3-02-A 截图同因）。

**需要说明**：真正带屏幕点击确认/授权/拒绝的人工验收由你执行；本报告中的“启动器”只证明它能启动、种入、运行事件循环并干净退出，**不代表**已在有屏幕环境逐按钮点过。

## 4. 清理方法

- **关闭窗口即完成清理**：四条计划只存在于本进程内存中，随窗口/进程结束全部消失，无需任何删除操作。
- 无数据库写入：没有新增任何表或行。
- `data/run_history.json` **未被写入**：从未执行任何命令（脚本已计数为 0；可在运行前后比较文件修改时间确认）。
- 无临时文件：种子不落盘。截图是可选的证据文件，可保留或删除。

## 5. 已知 BUG 与优先级

无新增 BUG。沿用 B3-02-A 已登记项（refuse docstring 与 TRANSITIONS 不一致 P2 等），本任务未触碰服务层。

## 6. 尚未完成 / 下一步

- 等待人工按本报告 §2 的表格验收 B3-02-A；
- 验收完成后，按你的指示决定是否进入 B3-02-B。**本任务到此停止，不自行进入下一任务。**
