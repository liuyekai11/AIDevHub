# UI V2 实施报告

日期：2026-11-16
分支：`feature/p1.3-provider-manager`（本地，未提交、未推送）
范围：在现有 GUI-1 之上，将 Projects、Context、Understanding、Models、Assistant
整合为统一的三栏桌面工作台。未扩展任何后续阶段功能。

---

## 一、实现目标与结果

| 目标 | 结果 |
| --- | --- |
| 左侧功能导航 | 保留 GUI-1 全部 11 项（5 个可用页面 + 6 个“后续功能”占位） |
| 中间当前页面工作区 | `QStackedWidget`，导航切换页面 |
| 右侧持续显示 AI Assistant | 独立的第三列，任何页面下都可见、可用，可拖动调整宽度（最小 320 px） |
| 深色主题、极简、低信息密度 | `app/ui/theme.py` 深色 QSS，启动时统一应用 |
| 五个页面统一项目状态 | 共享 `ProjectState`，任一页面选择的项目即所有页面的当前项目，双向同步 |
| Assistant 会话规则 | 只有**真正切换项目**才 `new_session()`；普通刷新、导航切换不重置 |

四个实施步骤全部完成，未发现需要扩大范围的地方。

---

## 二、实际修改文件

### 新增

| 文件 | 内容 |
| --- | --- |
| `app/ui/project_state.py` | `ProjectState(QObject)`：工作台唯一的项目列表与当前项目 |
| `app/ui/theme.py` | 深色极简 QSS：`stylesheet()` / `apply_theme(app)`，不导入 Qt |
| `tests/test_ui_v2_workbench.py` | UI V2 专项测试，22 项 |
| `docs/reports/ui_v2_screenshots/capture.py` | 离屏截图脚本（临时数据库，不触碰真实库） |
| `docs/reports/ui_v2_screenshots/*.png` | 7 张离屏截图 |
| `docs/reports/UI_V2_REPORT.md` | 本报告 |

### 修改

| 文件 | 内容 |
| --- | --- |
| `app/ui/main_window.py` | 改写为三栏 `QSplitter` 工作台；创建并注入唯一的 `ProjectState`；导航“AI 助手”只聚焦右栏 |
| `app/main.py` | 启动时在构造主窗口前应用主题（失败只记日志，不影响启动） |
| `app/ui/assistant_page.py` | 接入共享状态；会话只在真正切换项目时重置；右侧窄栏自适应布局 |
| `app/ui/context_page.py` | 接入共享状态（双向同步、失败提示） |
| `app/ui/understanding_page.py` | 接入共享状态（双向同步、失败提示） |
| `app/ui/projects_page.py` | 表格选中行即全局当前项目；其它页面切换时同步高亮 |
| `app/ui/models_page.py` | 只读“当前项目”标签，随共享状态更新 |
| `tests/test_ui_pages.py` | 按 UI V2 调整 3 处断言（见第六节），验证意图不变 |
| `README.md` | 三栏工作台说明、共享项目、助手会话规则、人工测试步骤 |
| `docs/development/DEVELOPMENT_STATUS.md` | 阶段总览、当前能力、测试状态（1091 / 17） |
| `docs/development/CHANGELOG.md` | UI V2 变更条目 |

### 明确未修改

- `app/ui/presenters.py`、`app/ui/background.py`、`app/ui/app_services.py`：
  本次改动中曾临时加入presenter 辅助函数，已**完整移除**，`git diff` 为空。
- `AIService`（`app/ai/`）：未改动。
- F2 相关文件（`app/projects/file_access.py`、`app/projects/assistant.py`、
  `tests/test_ui_assistant_page.py`、`tests/test_file_access.py`、
  `tests/test_assistant_service.py`、`scripts/task_f2_file_access_smoke.py`、
  `docs/reports/F2_FILE_ACCESS_IMPLEMENTATION.md`）：本阶段没有修改；它们在
  `git status` 中显示为已修改，是 F2 阶段遗留的工作区改动。
- 未执行 commit / push / reset / clean；未删除或覆盖任何现有文件与未跟踪文件；
  保留 stash `stash@{0}: 1.3 finsh` 与未跟踪
  `docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md`。

---

## 三、完成的 UI 功能

### 3.1 三栏工作台

```
┌──────────┬───────────────────────────────┬──────────────────┐
│ 导航 190 │ 当前页面工作区                │ AI 助手 ASSISTANT│
│ 11 项    │ Projects / Context /          │ 项目 / 模型      │
│          │ Understanding / 占位 / Models │ 附加文件 / 关键词│
│          │                               │ 对话记录 / 输入  │
└──────────┴───────────────────────────────┴──────────────────┘
```

- 三列均为 `QSplitter` 子控件，可拖动调整宽度，均不可折叠；初始 190 / 剩余 / 400，
  窗口默认 1280×800。
- 导航第 3 行“AI 助手 Assistant”只把焦点移到右侧输入框，并刷新共享项目列表，
  **不切换**中间工作区。
- 状态栏显示“当前项目：…”。
- GUI-1 兼容性：`window.pages` 顺序与类型不变（Projects、Context、Understanding、
  Assistant、Models），`window.pages[3] is window.assistant`；
  `work_area.count() == 6`；`_nav_indexes == [0,1,2,3,4,5,5,5,5,5,5]`。
  助手原来的中间栈槽位保留为一句说明文本（“AI 助手常驻右侧面板。”），
  以保证按索引寻址的旧代码不失效。

### 3.2 深色主题

- `app/ui/theme.py` 定义调色板常量（窗口 `#14161a`、面板、悬浮、边框、
  正文/次要/弱化文字、强调色 `#5b8def`、危险色）与 `FONT_FAMILIES`。
- QSS 覆盖：工作区背景、导航（选中项左侧强调条）、右侧助手面板与标题、
  提示文字、按钮（含 hover/pressed/disabled）、输入框、下拉框、表格与表头、
  分页、分隔条、状态栏、滚动条、工具提示。
- 在 `app/main.py` 中于构造主窗口前调用一次；异常被捕获并记录日志，
  不影响启动（`tests/test_main_startup.py` 的假 QApplication 不实现
  `setStyleSheet`，走日志分支，测试照常通过）。

### 3.3 共享项目状态

`ProjectState` 的规则：

- `reload()` 是列表的**唯一写入者**：当前项目仍存在则保留；否则回退到
  `fallback` → 第一个项目 → `None`。
- `changed` 信号**仅在选择真正变化时**发出，因此页面回显不会形成反馈环。
- `reason` 区分三种变化：`fallback`（列表驱动的自动迁移）、`select`
  （用户选择）、`add`（刚添加的项目）。
- `select()` 忽略 `None` 与不在列表中的 id（下拉框重建瞬间的空值不会清空选择）。
- 读取失败写入 `error` 展示文本而不抛出：页面构造不会因数据库不可用而失败。
- 页面接线：`__init__(services, parent=None, *, state=None)`。窗口内五个页面共享
  同一个实例；单独构造（测试、脚本）时使用私有实例，行为与 GUI-1 一致。

同步规则：

| 操作 | 结果 |
| --- | --- |
| 在 Context / Understanding / Assistant 下拉框选择项目 | 所有页面切换（含项目表格高亮） |
| 在项目表格选中一行 | 所有页面切换 |
| 在项目页新增项目 | 下次导航切换时出现在所有页面并成为当前项目（`reason="add"`） |
| 导航切换页面 | 重新读取列表；选择未变则不发信号，助手会话保留 |

### 3.4 AI 助手会话规则

- 普通刷新（导航、`refresh_projects()`）**从不**重置会话。
- 自动选中的第一个项目、因项目消失而回退，都属于“加载”而非“切换”，
  保留已有对话（`reason="fallback"`）。
- 用户在任何页面真正切换项目（`reason` 为 `select` / `add`）时，助手清空
  对话、历史与附件输入，开始新会话。
- 在助手内切换项目同样写回共享状态，其它页面随之更新。
- F2 的附加文件 / 关键词行为未改动。

### 3.5 窄栏自适应（右栏 ~350 px）

右侧面板宽度有限，GUI-1 的单行字段布局在此会把按钮压到约 62 px、下拉框截断
文字。因此当助手页面被嵌入窗口时：项目一行，模型与“新建会话/发送”一行，
附加文件、搜索关键词各一行；提示文本自动换行，空闲材料说明隐藏
（材料失败时仍显示）。单独构造的助手页面保持 GUI-1 布局不变。

---

## 四、专项测试与全量回归

### 4.1 UI V2 专项测试

```text
.venv\Scripts\python.exe -m pytest tests/test_ui_v2_workbench.py -q
22 passed
```

覆盖：`ProjectState` 单元行为（保留选择 / 仅真实变化发信号 / 项目消失回退 /
读取失败不抛出 / 认领新增项目）；三栏布局与 GUI-1 不变量；导航行为；
共享状态双向同步（含项目表格两个方向）；会话规则（4 项）；
主题应用；单独构造页面。

### 4.2 原有 UI / 助手测试

```text
pytest tests/test_ui_pages.py tests/test_ui_assistant_page.py \
       tests/test_projects_page_knowledge.py tests/test_main_startup.py -q
61 passed
```

`tests/test_ui_assistant_page.py` 为 F2 受保护文件，**未修改**，原样通过。

### 4.3 全量回归

```text
.venv\Scripts\python.exe -m pytest -q
1091 passed, 17 skipped in 112.59s   (1108 collected)
```

- UI V2 之前基线：1069 passed / 17 skipped。
- 新增 22 项，全部通过；无跳过变化（17 项均为既有平台相关跳过）。

### 4.4 测试问题定位与修复

实施过程中 `tests/test_ui_v2_workbench.py` 出现 6 项失败。定位结果为**测试夹具
顺序问题**（不是生产缺陷）：pytest 先实例化 `window`、后实例化 `projects`，
窗口在空数据库上构建，共享状态停留在空列表，页面下拉框为空，传播断言失败。
修复方式是：

- 新增 `empty_window` 夹具，固定两个“以空列表开头”的用例的起点；
- `window` 夹具显式依赖 `projects`，保证窗口构建于项目已登记之后；
- 拒绝路径的断言改为检查提示文本（“没有可选项目”），不再依赖任务是否创建；
- 删除调试探针与无效的替代假设代码。

生产代码未为通过测试而放宽行为。另对原有 `tests/test_ui_pages.py` 做了三处
**最小调整**（见第六节），校验意图均保留。

---

## 五、GUI 验证结果及截图位置

### 5.1 Windows 真机启动

非 offscreen 平台，使用真实 `data/ai_dev_hub.db`（只读式启动，未清空、未重建）：

```text
('title', 'AI Dev Hub')
('theme', True)
('projects', 1)
('row', 0, 0, True)    # Projects
('row', 1, 1, True)    # Context
('row', 2, 2, True)    # Understanding
('row', 3, 2, True)    # AI 助手：中间不变，右栏仍可见
('row', 4, 4, True)    # Models
('row', 5..10, 5, True) # 6 个占位
closed cleanly
```

结论：主题生效、11 项导航正确、助手面板在所有页面可见、第 3 行不切换工作区、
窗口正常关闭（后台任务被停止）。

### 5.2 离屏截图

脚本：`docs/reports/ui_v2_screenshots/capture.py`
（临时数据库、`GUI1_FONT_DIR=C:\Windows\Fonts` 加载中文字体、
`apply_theme(app)` 后再建窗口）。

| 文件 | 内容 |
| --- | --- |
| `01_workbench.png` | 三栏工作台总览（项目页 + 右栏助手） |
| `02_projects_page.png` | 选中项目后的表格与分页 |
| `03_context_page.png` | 上下文状态与 JSON |
| `04_understanding_page.png` | AI 理解页 |
| `05_assistant_focus.png` | 点击“AI 助手”导航：中间工作区不变，输入框获得焦点 |
| `06_models_page.png` | AI 模型页，含“当前项目”标签 |
| `07_placeholder_page.png` | 后续功能占位页，右栏助手仍可见 |

截图目录：`docs/reports/ui_v2_screenshots/`。

---

## 六、原有测试的三处调整（说明）

`tests/test_ui_pages.py` 中有三处断言固化了“UI V2 之前”的布局行为，按本次
确认的方案必须调整。这三处都是**机械调整，验证意图不变**：

1. `test_main_window_builds_five_pages_and_one_placeholder`：
   期望的工作区索引由 `[0,1,2,3,4,5,…]` 改为 `[0,1,2,2,4,5,…]`。
   原意图是“导航切换页面”；在 UI V2 中第 3 行（AI 助手）按设计不切换中间
   工作区，堆栈中该槽位也不再承载页面。页面数量、`window.pages` 顺序、
   6 个占位等断言全部保留。
2. `test_refresh_falls_back_when_selected_project_is_gone`：
   项目列表现在由共享状态持有，测试中替换的服务对象相应改为
   `page._state._services`。验证的是同一个行为：选中的项目不在列表中时回退
   到第一个项目。
3. `test_refresh_with_read_failure_does_not_raise`：
   同上，替换对象改为 `page._state._services`；验证“读取失败不抛出、
   下拉框为空并显示稳定提示”的行为，为此 Context/Understanding 页的
   `refresh_projects()` 在读成功后恢复空闲提示。

没有删除任何测试，没有放宽任何断言。

---

## 七、尚未解决的问题

1. **右栏宽度**：AI 助手固定约 350–400 px，项目下拉框在项目名很长时会截断
   显示文本（数据完整，可点开查看）。可拖动分隔条加宽；如需更宽的默认布局，
   建议下一阶段调整 `ASSISTANT_WIDTH` 或提供布局偏好。
2. **助手页布局分支**：窄栏布局以“是否带父控件构造”区分（窗口内 vs 单独
   构造），不是按实际像素宽度自适应。窗口改为上下/左右分栏等新布局时需要
   重新确认。
3. **“添加项目”后的即时同步**：在项目页新增项目后，其它页面在**下次导航
   切换**时更新（与 GUI-1 行为一致），不是立即推送。`ProjectState.note_added()`
   已预留接口，可在后续阶段接到对话框完成后即时刷新。
4. **未验证项**：未在真实 Provider 联网条件下对右栏助手做完整问答（沿用 F2
   的离线冒烟方式）；未对多屏 / 高 DPI 缩放下的三栏比例做专项验证。
5. `feature/p1.3-provider-manager` 分支仍未推送、未合并 main；F2 阶段遗留的
   7 个修改文件仍在工作区中（本次未触碰）。
6. 已知历史问题不变：`openai==1.3.0` 与 `httpx==0.28.1` 不兼容导致 SDK 传输
   始终走 HTTP 回退（升级依赖需人工批准）。

---

## 八、验收检查清单

- [x] 三栏布局：导航 / 工作区 / 常驻助手
- [x] 深色主题，启动时统一应用
- [x] 11 项导航与 6 个占位保留
- [x] 导航“AI 助手”只聚焦右栏，不切换工作区
- [x] 五个页面共享当前项目，双向同步（含项目表格）
- [x] 助手仅在真正切换项目时新开会话
- [x] 未修改 Presenter / BackgroundTask / app_services / AIService / F2 文件
- [x] 专项测试 22 项通过；原有 UI / 助手测试通过
- [x] 全量回归 1091 passed / 17 skipped
- [x] Windows 真机启动验证
- [x] 离屏截图 7 张
- [x] README / DEVELOPMENT_STATUS / CHANGELOG 更新
- [ ] 等待验收
