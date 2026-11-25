# F4-B3-01 交付报告：命令页面服务接入与环境状态展示

日期：2026-11-24　分支：`feature/p1.3-provider-manager`　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

## 1. 完成的功能

「命令执行 Commands」页面接入 B2 已实现的命令层，**只做展示与接线，不执行任何命令**：

| 要求 | 实现 |
|---|---|
| 找到合适的页面位置，遵循现有 UI 架构 | `NAV_ITEMS` 追加第 14 行 `("命令执行 Commands", "commands")`；工作区栈索引 8，既有 13 行与栈索引全部不变 |
| 从 AppServices 取 `command_service` | 页面经 `services.command_service` 读窗口唯一实例；展示计划时走 `peek_command_service()`（只读不建） |
| 取 `command_gate()` / `run_history()` | `refresh_gate()` 每次页面打开与「刷新」时读取；`refresh_history()` 读取本机历史（最多 50 条） |
| 页面打开时读取执行能力 | 构造时依次 `refresh_gate → refresh_plans → refresh_history` |
| 展示本机是否允许执行 | 横幅一句结论 + 5 行事实表（执行能力 / 构建开关 / 宿主探测 / 身份检查器 / 不可执行原因） |
| `command_launch_unavailable` 时说明原因 | 横幅第二行「原因：…」原样展示 `describe_gate()["reason"]`；事实表「不可执行原因」同心；错误码在 `COMMAND_CODE_LABELS` 中有中文释义 |
| Windows 禁用执行入口、**不得调用任何启动工厂** | 「开始执行」在本任务中**所有平台恒为禁用**；处理器首行即门控守卫，通过后也只弹「尚未开放」。实测：`start_run` 调用次数 0、`Popen` 到达次数 0 |
| 不建第二套命令服务实例 | 页面不构造 `CommandRunService`；实测同一窗口内 `peek_command_service()` 前后是同一对象 |

页面结构：项目下拉（共享 `ProjectState`）→ 执行能力横幅 → 事实表 → 操作按钮（开始执行/取消运行 禁用，刷新 可用）→ 提示 → 本会话命令计划表 → 历史运行记录表。

## 2. 修改的文件

新增：

- `app/ui/commands_page.py` — `CommandsPage`：门控展示、计划表、历史表；只读窗口服务。
- `tests/test_ui_commands_page.py` — 14 个用例（展示函数 4、页面 6、Windows 门控 2、窗口内 2）。
- `scripts/task_f4_b3_01_commands_page_smoke.py` — 真实装配下的验收脚本（Popen 间谍 + 结论输出 + 截图）。
- `docs/reports/f4_b3_01_commands_page.png` — 真实主窗口截图（已应用主题）。
- 本报告。

修改：

- `app/ui/main_window.py` — `NAV_ITEMS` 第 14 行、页面注册、`PLACEHOLDER_TEXT`、模块说明。
- `app/ui/app_services.py` — `command_service`（懒建）、`peek_command_service()`、`command_gate()`、`run_history()`、`_project_root()`。
- `app/ui/presenters.py` — 命令展示段（错误码/状态/运行状态/门控标签 4 张表 + 11 个纯函数）；**并修复共享组件 `simple_rows_widget` 的既有缺陷**（见 §4-1）。
- `app/ui/theme.py` — 新增 `QLabel#GateBanner` 样式（与既有 `Hint` 同一处）。
- `tests/test_ui_pages.py`、`tests/test_ui_v2_workbench.py`、`tests/test_ui_analysis_page.py`、`tests/test_ui_changes_page.py` — 行数 13→14、页面数 7→8、栈 8→9、索引表与标签断言更新。

未改动：B1 六个保护文件、`command_runs/service.py` 的业务逻辑、`launcher.py`、B2 的 history/live。无 `git` 写操作。

## 3. 测试结果（均为本轮真实运行）

| 运行 | 结果 |
|---|---|
| `pytest tests/test_ui_commands_page.py -q` | `14 passed` |
| `pytest tests/ -k "ui or command" -q` | `729 passed, 4 skipped` |
| `pytest tests/ -q`（全量） | `1768 passed, 23 skipped in 134.04s` |
| 验收脚本 `scripts/task_f4_b3_01_commands_page_smoke.py`（真实 `MainWindow` + 真实 `AppServices`） | 10 项全部 PASS，0 failure |

任务书六项验证对应的证据：

1. 页面能正常打开 — 测试 `test_the_commands_row_opens_the_page_inside_the_window`（主窗口第 14 行 → `work_area.currentWidget()` 是 `CommandsPage`）+ 验收脚本 `row 14 opens the command page`。
2. 页面能获取 `command_service` — `test_the_commands_page_reads_the_window_single_service`、`test_the_page_does_not_build_a_second_service`（页面构造时 `builds == 0`，首次取用只建一次）。
3. 正确读取 `command_gate()` — `test_the_page_reads_the_gate_and_keeps_the_actions_disabled`（`page.gate == describe_gate()`，横幅与事实表一致）+ 验收脚本 `gate table has the five facts`。
4. Windows 显示 `command_launch_unavailable` — `test_on_windows_the_page_reports_launch_unavailable_and_never_launches`、`test_the_launch_unavailable_reason_is_shown_where_it_belongs`；真实门控输出：`launch_supported=False, identity=LauncherProbe`，横幅含完整原因。
5. Windows 下不存在启动进程的调用 — 同用例把 `CommandRunService.start_run` 与 `subprocess.Popen` 换成记录器，点击「开始执行」并 `refresh_all()` 后两者均为空；验收脚本输出 `the service's start_run was never called` / `no process factory was reached`。
6. 其他页面未受影响 — 四个既有 UI 测试文件更新后通过，全量 1768 passed。

## 4. 已知问题

1. **P2（本轮发现并修复）** `presenters.simple_rows_widget().set_values()` 原用 `insertRow(rowCount())` 追加行，Qt 在该索引不插入任何行，于是表格一旦清空便永远为空。**影响面不止本页**：F4-A 代码修改页的「修改摘要」表在每次重新生成计划时都会被清空，且其测试没有断言表格行内容，所以一直未暴露。修复为按传入标签 `setRowCount` 后逐行 `setItem`，`changes_page` 因此自动受益；全量回归 1768 passed 验证无回归。
2. **P2（既有，未修复）** `pytest tests/ -q` 打印 `1768 passed, 23 skipped`，但进程退出码为 `3221226505`（`0xC0000409`，解释器退出阶段中止）。已做基线对照：把 **HEAD 代码**（不含本轮任何改动）导出到临时目录跑 `tests/test_ui_pages.py`，同样 25 passed 且同样返回 `3221226505`；它在本轮之前也会**间歇**以 0 退出（B2 全量曾记录退出码 0，B2 报告 P3-4 也已登记）。判定为 PySide6 6.12.0 在本机的退出阶段问题，与页面代码无关。建议：CI 以 `--junitxml`/汇总行判定，或升级/固定 PySide6 版本，需人工决策。
3. **P3** `command_launch_unavailable` 的「原因」文本沿用 B2 的英文稳定串（`live.WINDOWS_UNSUPPORTED_NOTE`），本任务按「不改 B2 业务逻辑」原样展示；建议 B3 后续统一改为中文（需与 B2 报告口径一起改）。
4. **P3** 计划表只展示状态为 open（草稿/待确认/已授权）的计划；被拒绝的计划（例如模型提议了非法命令）目前不在页面上展示，需在 B3-02 计划交互时补上（服务已有 `refused_plans()`）。
5. **P3** 本任务中「取消运行」按钮无行为（弹提示）；「刷新」会同时重读项目列表、门控、计划、历史。取消执行控制属于后续任务。
6. **P3** 截图使用 `offscreen` 平台，图中中文显示为方框（该平台无字体回退）；布局与控件状态可辨，文字内容以验收脚本的断言为准。

## 5. 未完成的功能（属于后续任务，本任务不涉及）

- 确认/授权/开始的交互闭环（B3-02）；
- 执行过程的实时输出与取消（B3 后续）；
- 被拒绝计划的展示与「编辑参数」；
- 命令提议（AI propose）在页面上的入口。

## 6. 下一步

**B3-01 到此结束，等待人工验收；不继续 B3-02。**

人工验收建议步骤：启动应用 → 左侧第 14 行「命令执行 Commands」→ 确认横幅写明本机不可执行及原因、事实表 5 行、「开始执行」灰显不可点、「刷新」可点且不弹任何进程。

---

# B3-01-A：事实表显示问题核查（2026-11-24）

## 核查结论

人工验收截图只看到「字段」「值」表头，原因是**表格高度**，不是数据：

| 检查项 | 结论 |
|---|---|
| 1. `refresh_gate()` 是否返回五项事实 | **是**。`view.command_gate_rows(gate)` 恒返回 5 行（实测打印确认） |
| 2. 数据是否正确传给事实表 | **是**。`gate_table.set_values(dict(gate_rows))`，单元格内容正确（实测首行 `执行能力 / 不可执行`） |
| 3. 事实表是否正确创建五行 | **是**，但**不可见**。`rowCount()==5`，而控件 `maximumHeight==32`，五行被裁掉，只剩表头 |
| 4. `set_values()` 是否被正确使用 | 使用方式正确；缺陷在 `simple_rows_widget` 内部（见下） |
| 5. 初始化与刷新后是否都能显示 | 修复后两处均显示；修复前两处均不显示 |
| 6. 布局高度/清空后未重填 | **根因在此**：`simple_rows_widget(())` 在构造时以**空列表**算出 `setMaximumHeight(24*(0+1)+8)=32`，之后 `set_values()` 只填数据、从不更新高度 |

## 修改

- `app/ui/presenters.py` — `simple_rows_widget()`：高度改为跟随**当前行数**，在每次 `set_values()` 后重新计算（表头高 + 各行高 + 边框），同时设 min/max 并关闭纵向滚动条；`set_values()` 逻辑不变。
- `tests/test_ui_commands_page.py` — 新增 2 个回归用例：
  - `test_every_fact_row_is_visible_not_only_the_header`：初始化与「刷新」后，逐行断言 `visualItemRect` 落在视口内；
  - `test_the_empty_facts_widget_grows_when_it_is_filled_in`：空表填充 3 行后高度随之增长。
  - 原有用例只断言 `rowCount`，所以没抓到本问题；新用例补上「可见」这一层。
- `scripts/task_f4_b3_01_commands_page_smoke.py` — 新增首次与「刷新」后的可见性检查、刷新后表格截图。

## 影响面

`simple_rows_widget` 的另一个使用者是 F4-A 代码修改页的「修改摘要」表（构造时传 5 行，高度恰好够用，故此前未暴露）；修复后同样按实际行数自适应。

## 真实测试结果

| 运行 | 结果 |
|---|---|
| `pytest tests/test_ui_commands_page.py -q` | `16 passed` |
| `pytest tests/test_ui_changes_page.py tests/test_ui_pages.py tests/test_ui_v2_workbench.py tests/test_ui_analysis_page.py -q` | `94 passed` |
| `pytest tests/ -q`（全量） | `1770 passed, 23 skipped in 138.28s` |
| 验收脚本（真实 MainWindow） | 12 项 PASS，0 failure，含 `all five fact rows visible (initial) height=170 viewport=152 cut=[]` 与 `(after 刷新)` 同项 |

截图：`docs/reports/f4_b3_01_commands_page.png`（页面首次打开）、`docs/reports/f4_b3_01_commands_page_after_refresh.png`（点击「刷新」后的表格），均可见 5 行（offscreen 平台下中文呈方框，字号环境限制，非布局问题）。

## 未改动

命令服务业务逻辑、`launcher.py`、B1 六文件、页面功能范围；未开放执行。**B3-01-A 完成，停止等待人工验收。**
