# F3-D 交付报告：代码分析 UI 与收尾

- 日期：2026-11-17
- 分支：`feature/p1.3-provider-manager`（本地，未推送）
- 阶段：F3-D（`docs/tasks/F3_CODE_ANALYSIS.md` §4.7 / §7 / §14）
- 状态：**完成（本地，待验收）**

---

## 0. 结论

F3-D 把 F3-A/B/C 的代码分析能力接进了 UI V2 工作台：左侧新增第 6 个可用页面
「代码分析」，工作区展示定位 / 引用 / 影响，以及 AI 修改建议（事实依据、证据
等级、风险等级、只读 diff）。专项 **26 项新增**，三个 UI 文件合计 **73 passed**；
全量回归 **1215 passed, 17 skipped**（1232 collected；F3-C 基线 1189 + 26，
无回归）。Windows 真实平台冒烟通过，离屏截图 8 张。

八项用户要求与实现落点：

| 要求 | 实现 |
|---|---|
| 1. 左侧第六个可用页面，保留占位导航 | `main_window.NAV_ITEMS` 末尾追加「代码分析 Code Analysis」→ 第 12 行 / 第 6 页；另有 6 个占位项；GUI-1 的 11 行与 0–5 页索引不变 |
| 2. 请求输入 + 定位 / 引用 / 影响展示 | `analysis_page.py`：问题 + 文件 / 符号输入；四个页签（定位、引用含源码行、影响、建议）+ 运行信息 |
| 3. 建议、事实依据、风险等级、只读 diff | 每条建议显示变更类型 / 依据 / 证据等级 / 置信度 / 风险等级 / 风险提示 / diff；证据与风险由本地校验结果决定 |
| 4. diff 只展示 | `QPlainTextEdit` 只读（`DiffView`），无按钮、无菜单；页面无任何应用 / 写入 / 执行入口 |
| 5. 复用 `ProjectState` / `BackgroundTask` / `AppServices` | `ProjectState` 判断当前项目与空项目提示；`BackgroundTask` 后台执行；`AppServices.analyze_project()` / `advise_code()` |
| 6. 结果只在页面内存 | `_local` / `_advice` 只在内存；换项目清空；不写数据库、不写文件 |
| 7. Provider 失败 / 空事实 / 截断 / 不确定 | 稳定中文提示 + `（错误码：…）`；空事实包固定引导且不渲染 diff；截断在提示与「事实完整性」明示；不确定项单列 |
| 8. Assistant 右栏与 GUI-1 / UI V2 兼容 | 右栏常驻不变；原有 UI 测试（25 + 22）全部通过 |

---

## 1. 约束核查

| 约束 | 结果 |
|---|---|
| 不新增第三方依赖 | 仅使用 PySide6（既有）与标准库；`requirements.txt` 未改 |
| 不修改 F2 受保护文件 | 未改动 `app/projects/file_access.py`、`app/projects/assistant.py` 及对应 5 个测试 / 脚本 / 报告文件 |
| 不扩大 Windows 自动目录枚举 | 文件与符号全部由用户显式输入；页面只把路径交给 F2 的 `read_text` |
| 不新增数据库持久化 | 页面无 ORM 导入、无表；分析结果只在内存 |
| 不开发 F4（自动修改 / 命令执行） | 无编辑、写入、执行入口；`_start` 只调用两个只读门面方法 |
| 不 commit / push / reset / clean | 未执行；工作区修改、未跟踪文件与 stash 原样保留 |

未改动：`app/ai/**`、`app/projects/**`（含 `analysis`、`analysis_advisor`、
`understanding`）、`app/database/**`、`requirements.txt`。

---

## 2. 交付物

| 文件 | 说明 |
|---|---|
| `app/ui/analysis_page.py`（新增） | 「代码分析」页面：请求区、定位 / 引用 / 影响 / 建议 / 运行信息页签、后台任务与生命周期处理 |
| `app/ui/presenters.py`（修改） | F3-D 纯函数块：定位行、引用行、影响行、建议头部 / 摘要 / 未知项行、`advice_problem_text()`、`risk_label()`、`ADVICE_EVIDENCE_LABELS`；`__all__` 去重并补齐（85 项） |
| `app/ui/main_window.py`（修改） | 导航追加第 12 项「代码分析 Code Analysis」，栈页第 6 页 |
| `app/ui/app_services.py`（修改） | 新增 `analyze_project()`：一次本地分析返回 `index` / `locate` / `graph` / `impact` / `texts` |
| `tests/test_ui_analysis_page.py`（新增） | 26 项离屏测试 |
| `docs/reports/f3_screenshots/`（新增） | 8 张离屏截图 + `capture.py` 脚本（临时数据库、无网络） |
| `docs/development/CHANGELOG.md` / `DEVELOPMENT_STATUS.md` / `docs/tasks/F3_CODE_ANALYSIS.md` / `README.md` | 同步更新 |

---

## 3. 设计要点

### 3.1 两条路径：本地分析与 AI 建议分开

- **本地分析**（`analyze_project()`）：F3-A 索引 + F3-B 定位 / 导入图 / 影响，
  完全离线。**不调用模型**，所以用户可以在花掉一次模型调用之前先看到事实。
- **AI 修改建议**（`advise_code()`）：F3-C 的单次调用。仅在点按钮时发生。

### 3.2 证据与风险只由本地结果决定

证据等级（`已校验` / `AI 推断` / `无依据`）来自 F3-C 的引用校验，降级时追加
“（已降级）”；风险等级来自 F3-B 的影响分级（未知则显示 `未知`）。未知枚举值
原样显示，不猜测、不二次包裹。

### 3.3 只读 diff

`_diff_widget()` 构造只读 `QPlainTextEdit`（`objectName="DiffView"`、等宽字体、
不换行），上方固定一句“只读展示：不会写入项目文件”。页面无按钮、无上下文菜单，
也不存在写入或执行的代码路径。

### 3.4 生命周期（沿用 UI V2 的既有语义）

- `BackgroundTask` 后台执行，结果在 GUI 线程回填后才清空 `_task`。
- `_busy()` 以 `_task is not None` 判定，覆盖“worker 已完成、结果尚未回填”的
  窗口期；`_refuse_busy()` 只在 worker 仍在运行时改提示，不覆盖运行中提示。
- 切换项目：**断开**旧 task 的信号并清空展示，**不调用 `cancel()`**——
  `BackgroundTask.cancel()` 置位的是进程级共享停止事件，会误伤其他页面的任务。
- 关闭页面 / 程序退出：`close()` 置 `_shutdown`，迟到的结果被 `_stale()` 丢弃；
  `is_stopping()` 阻止退出期间启动新任务。
- 清空建议区后调用 `sendPostedEvents(None, QEvent.DeferredDelete)`，使旧控件
  在同一事件轮内真正消失（`deleteLater` 只排队）。

### 3.5 错误与边界

| 情形 | 页面表现 |
|---|---|
| Provider 失败 | “获取修改建议失败” + 稳定原因 + `（错误码：…）`；控件恢复；无对话框 |
| 空事实包 | “模型没有给出修改方案” + 固定引导（补文件或更具体的问题）；不渲染 diff 区 |
| 模型自述事实不足 | 固定中文引导 + 「未知项」 |
| 索引 / 事实截断 | 提示与「事实完整性」页签明示；分析范围行显示实际文件数 |
| 渲染异常 | 记录日志，页面显示“修改建议无法显示，请查看日志。”，不弹对话框 |
| 空问题 | 按钮置灰；即使被触发也不启动任务 |

---

## 4. 实现中修正的问题

1. `risk_label()` 对未知值二次包裹（`"weird（weird）"`）→ 未知值原样返回。
2. `advice_problem_text()` 先读 `problem_statement` / `summary`，导致空事实包
   显示模型的固定总结而非引导语 → 状态检查前置。
3. 建议证据等级把“AI 推断”和调用方的“（已降级）”叠加成两个后缀 →
   标签只含等级名，后缀由调用方统一追加。
4. 清空建议区后旧 diff 控件在同一事件轮内仍可被找到 → 显式处理
   `DeferredDelete` 事件。
5. 第二次点击的提示会覆盖运行中提示 → 仅在 worker 仍在运行时改提示。
6. `analyze_project()` 起初不返回源码文本，引用行无源码、diff 校验退化为
   “无法校验” → 返回本次读取到的 `texts`，页面不再自行读文件。

---

## 5. 测试结果

```text
tests/test_ui_analysis_page.py              26 passed
test_ui_analysis_page + test_ui_pages
  + test_ui_v2_workbench                     73 passed
全量 pytest                                  1215 passed, 17 skipped  (1232 collected)
```

覆盖：导航第 12 行与右栏常驻；本地分析与建议两段流程；定位 / 引用（含源码行）
/ 影响表格；证据降级与“（已降级）”；未知项；空事实包（不调模型、无 diff 区）；
截断告知；Provider 失败稳定码；空问题；忙碌拒绝重复点击；结果回填前的点击；
切换项目不置位共享停止事件且清空结果；关闭页面丢弃迟到结果；无应用 / 写入 /
执行控件；状态只在内存；presenters 纯函数（含 diff 只读标签）。

原有 UI 测试未改动、全部通过（`test_ui_pages.py` 25、
`test_ui_v2_workbench.py` 22）。

---

## 6. 截图与 Windows 冒烟

离屏截图（`docs/reports/f3_screenshots/`，脚本 `capture.py`，临时数据库、
本地假 Provider、无网络）：

| 文件 | 内容 |
|---|---|
| `01_analysis_idle.png` | 空状态与输入区 |
| `02_local_locate.png` | 本地分析：定位结果 |
| `03_local_references.png` | 引用关系（含源码行） |
| `04_local_impact.png` | 影响分析 |
| `05_advice.png` | 修改建议头部与摘要 |
| `05b_advice_suggestion.png` | 滚动到建议详情与只读 diff |
| `06_diff_display_only.png` | diff 控件（只读） |
| `07_run_info.png` | 运行信息 |
| `08_gui_smoke_provider_failure.png` | 真实平台：Provider 不可用的稳定错误码 |

Windows 真实平台冒烟：

- 主窗口打开，左侧 12 项导航（6 可用 + 6 占位），「代码分析」为第 6 个可用页；
  Assistant 右栏常驻。
- 本地分析完成、四个表格有内容；建议请求在无有效 Key 的真实 Provider 上按
  事实不足诚实降级，控件恢复可用。
- Provider 不可达（`http://127.0.0.1:9`）：页面显示“获取修改建议失败” +
  `（错误码：connection_refused）`，无异常原文、无对话框，控件恢复。
- 页面无任何应用 / 写入 / 执行入口；真实项目目录未被写入。
- 生产数据库 `data/ai_dev_hub.db` 未被触碰（截图与冒烟脚本使用临时
  `DATABASE_PATH`）。

---

## 7. 已知边界

- 分析为单次、无缓存：每次点按钮重新索引（与 F3-A/B 的确定性设计一致）；
  大项目受 F3-A 索引预算限制，截断会在界面明示。
- 引用行的源码来自本次本地分析读取的 `texts`；未进入索引的文件不显示源码。
- 建议质量取决于 Provider；页面只如实展示模型输出与本地校验结果，不做重试、
  不做自动修正（F4 范围外）。
- 结果不持久化：换项目、关闭程序即丢失（符合要求 6）。

---

## 8. 后续

F3-D 完成后 F3 全部子阶段落地。是否进入 F4（自动修改 / 命令执行）由用户决定；
本阶段未做任何 F4 能力准备。
