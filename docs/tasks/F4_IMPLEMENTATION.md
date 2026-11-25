# F4 自动修改与命令执行 任务设计

设计日期：2026-11-17
状态：**决策已确认（2026-11-17）并按确认结果修订**——F4-A 已实施完成
（2026-11-17，本地，待验收，见 §11）；F4-B 后续独立规划，不在本文件排期。
本文件的修订轮只改规划文档；实施轮只做 F4-A，未做任何 Git 写操作。
前置：F3-A/B/C/D 全部完成并验收；全量测试基线 `1232 collected / 1215 passed /
17 skipped`；分支 `feature/p1.3-provider-manager`（本地，未推送）。

---

## 0.1 已确认的六项决策（2026-11-17，正式生效）

| # | 决策 | 执行方式 |
| --- | --- | --- |
| 1 | **方案 A：新增 `app/projects/file_write.py`** | 写入原语落在 F2 同包的新文件；**F2 受保护文件一行不改，只读路径行为不变**；写层在写时独立执行同一套校验（W1，见 §0.2） |
| 2 | **首版只允许修改已有文件** | 不允许创建文件，不允许删除文件；目标不存在即拒绝（§3.1） |
| 3 | **审计不落库** | 只保留内存记录与必要日志；不新增任何数据库表（§3.6） |
| 4 | **F4-B 命令来源为结构化 argv** | 用户可检查并**编辑** argv 后确认；禁止自由格式 Shell 脚本（§3.5） |
| 5 | **F4-B 本地项目执行环境** | 限制工作目录、可执行程序、环境变量、超时与输出；明确**不具备沙箱隔离**（§3.5） |
| 6 | **新增独立「代码修改」页面** | 位于「代码分析」之后（`NAV_ITEMS` 第 13 行、栈页第 7 页）；**F4-B 后续独立规划** |

### 0.2 补充写入安全要求（2026-11-17 确认，随决策 1 生效）

| # | 要求 | 落点（§3.1 规则号） |
| --- | --- | --- |
| W1 | 写入层独立进行路径和目标身份验证 | 规则 1 / 2：写时不信任任何先前读取，路径与身份校验全部在写时重做 |
| W2 | 防止符号链接、Junction、重解析点、硬链接及路径竞态绕过 | 规则 2（链接族全拒，含硬链接 `st_nlink > 1`）+ 规则 4（替换前身份复验）+ 规则 6（替换后回验） |
| W3 | 写入前校验 `expected_sha256` | 规则 3 |
| W4 | 临时文件与目标文件同目录，安全原子替换 | 规则 4 |
| W5 | 写入失败必须保留原文件 | 规则 5 |
| W6 | 回验实际写入结果 | 规则 6 |
| W7 | 不得降低 F2 现有安全标准 | 规则 7 |

---

## 0. 本轮范围与约束

本文件只做规划：盘点 F4 的复用底座、定义 F4-A（文件修改）的安全边界与模块、
给出拆分顺序、测试方案与验收标准；F4-B（命令执行）只保留已确认的边界方向，
详细设计待 F4-A 验收后另出独立规划文档。**不修改任何生产代码，不做任何
commit / push / reset / clean，不覆盖工作区现有修改、未跟踪文件与 stash。**

用户给定、对 F4 生效的十条要求与落点：

| # | 要求 | 落点 |
| --- | --- | --- |
| 1 | F4-A 与 F4-B 分阶段实施，不混在一起 | §4：本文件只排期 F4-A；F4-B 另行规划 |
| 2 | 所有文件修改必须经过安全访问层，不得绕过 F2 | §3.1：`write_text` 是唯一写入口，与 `ProjectFileAccess` 同包同规则（决策 1） |
| 3 | 修改前展示 Diff，且用户明确确认 | §3.2 / §3.3：diff 已校验 + 确认对话框，应用只接受 plan 对象 |
| 4 | 命令执行展示命令、工作目录、风险，且用户明确确认 | §3.5（F4-B 规划时细化） |
| 5 | AI 不得未经确认自行写文件或执行命令 | §3.4：执行调用点只在 UI 确认处理函数 |
| 6 | 保留 F3 只读分析，不破坏现有 UI 与 Assistant | §6 |
| 7 | 不新增不必要的第三方依赖 | §8：只用标准库 + 既有 PySide6 |
| 8 | 不修改 F2 受保护文件，不降低 Windows 文件访问安全标准 | 决策 1（方案 A）；W7 |
| 9 | 不擅自增加数据库持久化 | 决策 3（§3.6） |
| 10 | 不 commit / push / reset / clean，不覆盖工作区 | §8 |

---

## 1. 现有能力盘点（F4 的复用底座）

### 1.1 F2 文件访问层（`app/projects/file_access.py`，受保护）

- `ProjectFileAccess` 是**唯一的项目内容接触点**，目前只读：
  `read_text()`、`collect()`、`search()`、`find_definitions()`、`resolve()`。
- 已建立的防护（F4-A 写入层全部继承，见 §3.1 规则 7）：
  1. 容器性：路径规范化后 realpath 必须在真实根内；绝对路径、盘符、UNC、`~`、
     `..` 越界在触碰前拒绝。
  2. 链接：任意组件是符号链接 / Windows junction 即拒绝（读、列、走查一致）。
  3. 忽略目录：根级 `DEFAULT_IGNORE_DIRS` 不可进入（与 scanner 共用）。
  4. 大小与二进制：超过 `max_file_bytes`（256 KiB）拒绝；NUL / 不解码拒绝。
  5. 竞态：每次读取都打开再**校验打开的对象**（`fstat` 身份 + Windows
     `GetFinalPathNameByHandleW`），不是"检查后按名字打开"。
  6. 平台：Windows 无 `dir_fd` / `O_NOFOLLOW` 语义，读走"按路径打开 + 校验句柄"；
     Unix 走 `openat` 逐组件 `O_NOFOLLOW`。**目录枚举在 Windows 上一律拒绝**
     （`project_root_unavailable`），F3 因此只接受显式路径。
- **F2 没有任何写入原语**：无写打开、无 `rename`、无 `remove`、无 `mkdir`。
  F4-A 的写能力全部新增在 `file_write.py`（决策 1）。

### 1.2 F3 代码分析（`app/projects/analysis/`）

- `AnalysisService`：显式路径 → `StructureIndex`；`texts` 保存本次读取的源码
  （内存）；`locate` / `references` / `imports` / `impact`。
- 只读、无 AI、不枚举目录（Windows 边界）；预算 20 000 字符 / 2 000 文件 / 20 s。

### 1.3 F3-C 修改建议（`app/projects/analysis_advisor/`）

- `AnalysisAdvisorService.advise()`：单轮 `chat()` → 解析 → 对 `FactPack` 校验引用
  → 证据只降不升。
- `check.parse_snippet()`：把模型给的 unified diff 片段解析为 `DiffSnippet`；
  `verified` 仅在"文件在索引内、有增删行、所有 `-`/上下文行逐字等于该位置源码"
  时为真。`+` 行是提案本身，不校验（它们**尚未存在**）。
- `Suggestion.display_only` 恒为 `True`（F3 决策 5）。

### 1.4 UI 基建

- `ProjectState`：唯一项目选择，`changed(project_id)`，`reason` 区分
  `select` / `add` / `fallback`。
- `BackgroundTask`：`QRunnable` + 进程级共享 `_SHUTDOWN` 事件；
  `cancel()` 置位的是共享事件——**页面切任务不得调用**（F3-D 已立此规则）。
- `AppServices`：唯一门面；`analyze_project()` / `advise_code()` 为 F3 入口。
- `AnalysisPage`：F3-D 页面，diff 只读（`DiffView`，无任何操作按钮）。
- `MainWindow.NAV_ITEMS`：12 项（6 可用页 + 6 占位），栈页索引 0–6。
  F4-A 追加第 13 行「代码修改 Code Changes」→ 栈页第 7 页（决策 6）。

### 1.5 AI 层

- `AIService.chat(prompt, model=..., max_tokens=..., temperature=...,
  request_options=...)` 单轮；Provider 失败抛 `ProviderError`（稳定 `code`）。
- 约束：业务层只能经 `AIService` 调用模型，不得直接实例化 Provider、
  不得在日志 / 结果中输出 Prompt 原文或响应正文。

### 1.6 测试与工作区

- pytest，`QT_QPA_PLATFORM=offscreen`；`conftest.py` 提供 `tmp_path` 数据库与
  临时项目树；arch 断言（禁 `subprocess` / `open(` / ORM 导入）已成惯例。
- 工作区有未提交修改、未跟踪文件与 `stash@{0}: 1.3 finsh`：F4 全程不得触碰。

---

## 2. 目标与边界

### 2.1 F4-A（用户确认后允许 AI 修改项目文件）

一句话：**模型只提出修改；本地校验成 diff；用户看到完整 diff 并明确确认；
然后由 `file_write.py` 的安全写入原语落盘；写前绑定内容哈希、写后回验；
每一步可审计、会话内可撤销。**

### 2.2 F4-B（用户确认后允许 AI 执行项目命令）

方向性一句话（详细设计待 F4-A 验收后另出独立规划文档，见 §3.5）：
**模型只能从受限契约产出结构化命令提案；用户可检查并编辑 argv；UI 展示命令、
工作目录与本地风险分级；明确确认后在受限制的本地项目环境执行并回传有界输出。
明确不具备沙箱隔离。**

### 2.3 明确不做（本版本）

- 不做常驻 Agent / 多轮自主工具调用；不做自动重试。
- 不自动应用任何修改：没有"AI 确认代替用户确认"的路径。
- 不提供创建文件、删除文件、改权限、改 Git 历史、`git push` / `reset` /
  `clean` 的入口（决策 2）。
- 不执行任意 shell 字符串、管道、重定向、变量展开（决策 4）。
- 不新增数据库表（决策 3）。
- 不改变 F2 的只读安全标准，不扩大 Windows 目录枚举能力（W7）。
- 不破坏 F3 只读分析页、Assistant 常驻右栏与既有导航索引。
- 不宣称沙箱隔离：F4-B 的执行环境只是"本地项目环境 + 限制"，不是容器
  （决策 5，如实展示）。

---

## 3. 设计要点

### 3.1 写入原语：`app/projects/file_write.py`（决策 1，方案 A）

新文件，与 `ProjectFileAccess` 同包。**F2 受保护文件一行不改，只读路径行为
不变**。`write_text` 是全应用唯一的项目文件写入口：

```text
ProjectFileWriter.write_text(relative, new_text, *, expected_sha256,
                             dry_run=True) -> WriteResult
```

构造参数与 `ProjectFileAccess` 对齐（`project_root`、`project_id`、
`max_file_bytes`、`ignore_dirs` 等；测试可注入 `clock`）。规则与 W1–W7
一一对应：

1. **独立校验（W1）**：写时不信任任何先前的读取结论。路径校验在写时**重做**
   ——规范化、绝对路径 / 盘符 / UNC / `~` / 越界 `..`、忽略目录、每个中间
   组件的链接检查，规则与 `resolve()` 完全一致，但在本模块独立执行；目标
   身份在打开后对**句柄**验证（Windows：`fstat` + `GetFinalPathNameByHandleW`
   最终路径必须在根内，与 F2 读路径同一证明；unix：根描述符逐组件
   `O_NOFOLLOW` 打开）。
2. **链接族全拒（W2）**：目标或任意中间组件是符号链接 / Windows junction /
   重解析点 → `symlink_rejected`（句柄层面复验，不止路径名检查）。
   **硬链接**：句柄 `st_nlink > 1` → 拒绝（稳定 code `hardlink_rejected`）。
   项目内路径硬链接到项目外文件时，写"项目内"就会改到项目外——这是链接族里
   唯一从路径字符串上看不出来的形态，必须按句柄拒绝。
3. **期望哈希（W3）**：对**打开的句柄**读取当前内容并计算 `sha256`，与
   `expected_sha256` 不符 → `file_changed_since_review`。这一步把"用户确认的
   diff"与"落盘时文件的实际内容"绑定：审查之后任何人（包括其他工具）改过
   文件，写入都会被拒绝。
4. **同目录临时文件 + 按身份交接名字（W4，原“原子替换”，2026-11-17 按复核修订）**：在目标**所在目录**以
   `O_CREAT | O_EXCL` 创建 `.aidh-tmp-<随机>`，写入全部新内容并 `fsync`；
   替换前复验目标仍是第 2 步打开并哈希过的对象。随后按**身份**交接名字，
   不以"按名字替换"完成：
   - 通过目标自身句柄的 `/proc/self/fd` 路径释放名字；临时文件以
     **不带替换权**的 `linkat` 占用名字（名字已被别的对象占用 → 内核
     `EEXIST` → `file_changed_since_review`，绝不复写），随后删除暂存对象
     旧名。**不用 `renameat`**：它会静默替换已存在的目标；
   - 失败时从原对象句柄回链名字，回链失败报 `restore_failed`（原对象字节
     仍由打开句柄持有，不删除）；
   - 该机制需三项探测（POSIX、描述符相对打开、`/proc/self/fd`）全部成立；
     **Windows 上无法证明，写入入口在创建任何临时文件之前以
     `write_unavailable` 失败关闭**（复核见
     `docs/reports/F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md`）。
5. **失败保留原文件（W5）**：上述任何一步失败——创建、写、`fsync`、释放
   名字、入位、回验——原文件要么未被触碰，要么被回链到原名；失败路径
   清理临时文件，删不掉也只留下一个无主的 `.aidh-tmp-*`。失败一律
   `ProjectWriteError` + 稳定 code，**绝不报"已写入"**。
6. **回验（W6）**：replace 后按**读路径的同一套程序**重新打开目标（句柄最终
   路径 / 描述符逐组件），确认它是临时文件那个对象（非链接、`st_nlink == 1`），
   读全文计算 `sha256` 与**预期新内容**比较：一致 → `verified=True`；不一致
   或任何一步无法证明 → `verified=False`，结果里如实写明（此时磁盘上已是新
   内容或被再次替换，结果只陈述事实，不粉饰）。
7. **不降低 F2 标准（W7）**：沿用 F2 全部边界——容器、忽略目录、
   `max_file_bytes`（对**写入后的新内容**判定，超限 →
   `file_too_large_after_change`）；平台差异照旧（Windows 全部按句柄证明，
   unix 走 `openat`）。新内容固定 UTF-8；行尾沿用原文件（原文件含 `\r\n`
   则新行用 `\r\n`，否则 `\n`），不悄悄改行尾。

公共规则（决策 2 与防误用）：

- **只允许修改已存在的普通文本文件**：目标不存在 → `path_not_found`，**不
  顺便创建**；没有删除接口；二进制文件拒绝。
- **`dry_run=True` 是默认值**：只执行规则 1–3 与新内容校验，返回"将会写入"
  的预演结果，不创建任何临时文件、不产生任何文件系统变化；只有 UI 确认流
  以 `dry_run=False` 调用。
- `WriteResult(path, written_bytes, sha256_before, sha256_after,
  verified: bool, backup: str, code: str)`——`backup` 是原文件内容（内存，
  供会话内撤销）；失败时 `verified=False` 并带失败 code。
- 稳定错误码：复用 F2 既有 code（`invalid_path` / `path_outside_project` /
  `ignored_path` / `path_not_found` / `not_a_file` / `symlink_rejected` /
  `file_too_large` / `binary_file` / `project_root_unavailable`），新增
  `hardlink_rejected` / `file_changed_since_review` /
  `file_too_large_after_change` / `write_failed`。

### 3.2 F4-A 流水线：从建议到落盘

```text
用户问题 + 文件
  → AnalysisAdvisorService.advise()（F3-C，不变）
  → 用户选择一条 Suggestion（有 verified diff 的）
  → ModificationPlan：把 DiffSnippet 应用到内存文本，生成
      (path, original_text, new_text, unified_diff, sha256_before)
      ——纯函数，不写文件；hunk 校验失败即 plan 不可用
  → 「代码修改」页展示完整 diff + 目标文件 + 行数变化 + 内容哈希
  → 用户点击"应用此修改"并在确认对话框中明确确认
  → 后台任务调用 ProjectFileWriter.write_text(..., dry_run=False,
      expected_sha256=plan.sha256_before)
      ——写层此时独立重读并比对（W3），过期即拒
  → 回验（W6）→ 审计记录（内存 + 日志）→ 页面显示写入结果
```

关键点：

- `ModificationPlan` 在本地把 hunk 打到文本上并验证：每个 hunk 的 `-`/上下文行
  与源码逐字一致（F3-C 校验过一次，plan 再做一次以对抗过期）；应用后全文可
  UTF-8 编码、行尾风格与原文件一致；`sha256_before` 取自构造 plan 时的源码文本。
- 应用端点的输入是 **plan 对象**（不是模型文本）；模型文本只在生成 plan 时
  出现一次。
- 一个 plan 只作用于一个文件；一次点击最多写一个文件（每个文件单独确认）。
- 撤销：会话内存保存 `backup`（原文件内容）；"撤销上次修改"仅当该文件当前
  `sha256` 仍等于上次写入的 `sha256_after` 时可用（同样走 `write_text`，把
  原内容写回，`expected_sha256` = 当前哈希）。关闭程序即失效。

### 3.3 「代码修改」页面（决策 6）

- `NAV_ITEMS` 追加第 13 行「代码修改 Code Changes」→ 栈页第 7 页；既有 12 行
  的含义与索引不变；6 个占位项原样保留。
- 入口：从「代码分析」页选中的 `Suggestion` 一键带入（同一窗口内）；也可在
  页面里直接指定文件与改动描述重新生成计划。**F3 分析页保持只读，不加任何
  应用按钮**——"应用"只出现在本页。
- 展示：完整只读 diff（沿用 `DiffView` 只读控件）+ 目标文件 + 行数变化 +
  `sha256_before`（用户确认的就是这份内容，写入层据此绑定）。
- 确认对话框：明确说明"将写入项目文件 <路径>"，用户勾选"我已查看完整修改
  内容"后"应用"按钮才可用；取消不产生任何写入。
- 结果：写入成功（含回验状态 `verified`）、失败稳定 code、过期
  （`file_changed_since_review`）提示重新分析；"撤销上次修改"按钮。
- 生命周期遵守 F3-D 立下的规则：`BackgroundTask` 后台执行；切换项目断开信号
  **不调用 `cancel()`**；关闭页面置 `_shutdown`、迟到结果丢弃；忙碌拒绝重复
  点击。写入不可中途撤销——超时与失败由写层自己收敛并如实上报。

### 3.4 模型无执行权（要求 5）

- 模型输出被解析为**数据**（`Suggestion` / `ModificationPlan` 候选），解析器
  拒绝未知形状；执行与写入只接受 plan 对象。
- `write_text(dry_run=False)` 的调用点**只存在于「代码修改」页的确认处理
  函数**；架构测试 grep 断言全仓调用点唯一。
- 架构测试同样断言：`app/projects/modification/**` 无 I/O、无 `subprocess`、
  无 ORM；`file_write.py` 之外不得出现写语义的 `open(` / `os.replace` /
  `os.remove`（生产代码范围内）。
- 审计记录写明 `confirmed_by: "user"`；没有用户确认的写入次数必须为零
  （测试断言）。

### 3.5 F4-B 已确认的边界（方向；详细设计待独立规划文档）

决策 4 与 5 已定，本节只固定边界，不做设计：

- **命令来源**：结构化 `argv`（可执行文件 + 参数列表）。模型只能通过受限
  JSON 契约给出提案；**用户可在确认前检查并编辑 argv**，编辑后的 argv 重新
  过本地校验与风险分级。禁止自由格式 Shell 脚本：任何 `sh -c` / `bash -c` /
  `cmd /c` / `powershell -Command` 形式一律拒绝；无管道、重定向、变量展开。
- **执行环境**：本地项目环境——工作目录限制在项目内（经写层同源的项目路径
  校验）；**可执行程序受限**（白名单，具体清单在 F4-B 规划时确认）；环境
  变量受限（白名单，剔除含 KEY / TOKEN / SECRET / PASSWORD 的变量）；超时
  与输出有上限。**明确不具备沙箱隔离**——这是限制，不是隔离，UI 与文档必须
  如实说明。
- 执行前展示：命令（argv 等宽展示）、工作目录、本地风险分级与理由、超时；
  用户明确确认后执行。风险分级本地计算，不采信模型声明。
- F4-A 验收后另出 `F4_B_*.md` 独立规划文档，含模块、测试与验收标准；
  本文件不为其排期。

### 3.6 审计与回滚（决策 3）

- 首版**只保留内存记录与必要日志**，不新增数据库表：
  - `write_applied`：`project_id`、`path`、`sha256_before/after`、字节数、
    `verified`、`confirmed_by=user`；
  - `write_refused`：稳定 code（`file_changed_since_review` 等），同样记录。
- 日志事件用稳定事件名，不含文件内容全文与 API Key；`sha256` 只记录哈希。
- 回滚见 §3.2：会话内"撤销上次修改"，关闭程序即失效。不做磁盘备份文件
  （不向项目写任何额外文件）。

---

## 4. 阶段拆分（F4-A）

F4-B 不在本文件排期（决策 6）；以下为 F4-A 的五个子阶段，每阶段结束跑全量
pytest，要求无回归。

1. **A1 安全写入原语**（`app/projects/file_write.py`）：§3.1 全部规则
   （W1–W7）；专项测试覆盖路径攻击全表、链接族（含硬链接）、期望哈希、
   原子替换与失败保留、回验、dry_run、决策 2 的"不建不删"。
2. **A2 修改计划**（`app/projects/modification/plan.py` + `models.py`，
   纯函数）：`DiffSnippet` → `ModificationPlan`（内存文本 + hunk 复验 +
   `sha256_before`）；专项测试。
3. **A3 服务门面**（`AppServices.plan_modification()` /
   `apply_modification()` / `undo_last_write()`）：应用只接受 plan 对象；
   过期（哈希不符）由写层拒绝。
4. **A4 UI**（`app/ui/changes_page.py`）：「代码修改」页面（第 13 行 / 栈页
   7）+ 确认对话框 + 回验状态展示 + 撤销上次修改；离屏测试（确认写入 / 取消
   / 过期 / 失败稳定 code / 切换项目 / 关闭窗口迟到结果不写）。
5. **A5 收尾**：全量回归、Windows 真机冒烟（临时项目，真实写入一次并回验、
   一次拒绝路径）、离屏截图、`docs/reports/F4_A_REPORT.md`、CHANGELOG /
   DEVELOPMENT_STATUS / 本文件 §11 实施记录。

F4-A 完成后停止，提交交付报告等待验收；F4-B 届时另出规划文档。

---

## 5. 模块划分（F4-A）

| 模块 | 职责 |
| --- | --- |
| `app/projects/file_write.py` | 唯一写入口：§3.1 规则 1–7（W1–W7）；`write_text` / `WriteResult` |
| `app/projects/modification/models.py` | `ModificationPlan`、`ApplyOutcome` 值类型（frozen + `to_dict()`） |
| `app/projects/modification/plan.py` | diff → 修改计划（纯函数，无 I/O；hunk 复验、新文本、`sha256_before`） |
| `app/ui/changes_page.py` | 「代码修改」页面（展示 / 确认 / 撤销） |
| `app/ui/app_services.py` | 追加门面方法（薄封装） |
| `app/ui/main_window.py` | `NAV_ITEMS` 追加第 13 行、栈页注册 |
| `tests/test_file_write.py` | A1 专项（含 W1–W7 逐条） |
| `tests/test_modification_plan.py` | A2 专项 |
| `tests/test_ui_changes_page.py` | A4 专项（离屏） |

F4-B 的模块（`app/commands/**` 等）待其独立规划文档确定。

不改动：`app/projects/analysis*`（F3 只读链路原样）、`app/projects/assistant.py`
及 F2 其余受保护文件、`app/ai/**`、`app/database/**`。

---

## 6. 兼容性要求（要求 6）

- F3 分析页仍只读，**不在该页新增任何应用按钮**；"应用"只在「代码修改」页。
- Assistant 常驻右栏、`NAV_ITEMS` 前 12 行含义、栈页 0–6 索引不变；新增页为
  第 13 行 / 栈页 7。
- `ProjectState` 语义不变（新页只是新的订阅者）。
- `BackgroundTask` 共享停止事件语义不变：新页同样不调用 `cancel()` 切任务。
- F2 只读 API 签名与行为不变（`read_text` / `collect` / `search` / ……）。

---

## 7. 测试方案（F4-A）

### 7.1 写入原语（A1，W1–W7 逐条）

- **W1**：写路径独立复现 F2 的全部路径攻击——绝对路径 / 盘符 / UNC / `~` /
  越界 `..` / 忽略目录 / 中间组件符号链接，全部拒绝且无任何文件系统变化。
- **W2**：符号链接与 junction（无建链权限的 Windows 账户按既有惯例跳过）；
  **硬链接**：`os.link` 后 `st_nlink == 2` → `hardlink_rejected`，目标外文件
  字节不变；替换前的身份复验注入（哈希后替换目标）→ 拒绝。
- **W3**：`expected_sha256` 与实际不符（模拟审查后被其他工具改过）→
  `file_changed_since_review`，原文件字节与 mtime 不变。
- **W4**：断言临时文件与目标同目录、`O_EXCL` 语义、入位不带替换权
  （架构断言：源码含 `os.link(`，无 `os.rename(` / `os.replace(` /
  `ctypes` / `FileRenameInfo`）；**名字被并发占用时原目标与占用对象都不被
  覆盖**（`claim` 返回 `EEXIST`）；
  窗口内换名 → `file_changed_since_review` 且换入对象不被覆盖；恢复失败 →
  `restore_failed` 且原对象不删除；**无可用替换的宿主 → `write_unavailable`，
  字节与 mtime 不变、无临时文件**。竞态注入经 `tests/_write_standin.py`
  在任意宿主运行。
- **W5**：失败注入（写临时文件失败 / `fsync` 失败 / 复验不符 / 入位失败）→
  原文件字节与 mtime 不变，临时文件尽力清理。
- **W6**：正常写入回验 `verified=True`；注入"替换后内容不符" →
  `verified=False` 且结果如实陈述。
- **W7**：新内容超 `max_file_bytes` → `file_too_large_after_change`；
  CRLF 原文件写入后行尾保留；二进制拒绝；dry_run 全程目录快照不变；
  不存在的目标拒绝且**不创建**（决策 2）。

### 7.2 修改计划（A2）

hunk 行号越界；上下文行不符；空 hunk；应用后内容与行数正确；同一 plan 第二次
应用被 `expected_sha256` 拒绝；plan 不可变（frozen）。

### 7.3 门面与 UI（A3 / A4）

确认后写入成功路径（回验通过）；取消不写；过期提示重新分析；失败显示稳定 code；
切换项目丢弃 plan；关闭窗口后迟到结果不写；"撤销上次修改"成功与被拒（当前
内容已再变）；忙碌拒绝重复点击；`write_text(dry_run=False)` 调用点唯一
（grep 架构断言）；无用户确认的写入次数为零。

### 7.4 回归

全量 pytest 无回归；F3 专项 98 项与 UI 三件套 73 项保持全绿。

---

## 8. 约束核查表（规划期承诺）

| 约束 | 规划承诺 |
| --- | --- |
| 不新增第三方依赖 | 只用标准库（`hashlib`、`os`、`tempfile` 等）+ 既有 PySide6 |
| 不修改 F2 受保护文件 | 决策 1：新增 `file_write.py`；`file_access.py` 等一行不改 |
| 不降低 Windows 文件访问安全标准 | W1 / W2 / W7；不新增目录枚举；Windows 无 `dir_fd` 语义照旧按句柄证明 |
| 不擅自增加数据库持久化 | 决策 3：审计只在内存与日志 |
| F4-A / F4-B 分阶段 | 决策 6：本文件只排期 F4-A；F4-B 另出规划 |
| 不 commit / push / reset / clean | 全程不做；不覆盖工作区修改、未跟踪文件与 stash |
| 不实施代码 | 本轮只修订本文件与状态说明 |

---

## 9. 验收标准（F4-A，草案）

1. 用户能从 F3 建议生成计划、看到完整 diff、明确确认后写入成功且回验通过；
   审查后内容有变则拒绝；取消路径不产生任何写入；撤销上次修改可用。
2. 架构断言：`write_text(dry_run=False)` 调用点唯一且在 UI 确认流；
   `file_write.py` 之外无写语义文件操作；F3 分析页仍只读；Assistant 与既有
   导航索引不受影响。
3. 专项测试（A1/A2/A4）全绿，全量回归无回归（基线 1215 passed / 17 skipped）。
4. Windows 真机冒烟通过（临时项目真实写入 + 拒绝路径各一次），离屏截图与
   `docs/reports/F4_A_REPORT.md`、CHANGELOG / DEVELOPMENT_STATUS / §11 实施记录
   齐全。

---

## 10. 决策点

六项决策已全部确认（2026-11-17，见 §0.1），本文件按确认结果修订。F4-B
独立规划时需另行确认的项（不阻塞 F4-A）：可执行程序白名单内容、超时默认值、
输出上限、环境变量白名单成员、F4-B 页面命名与位置、审计是否届时落库。

---

## 11. 实施记录

### 11.1 实际落点（2026-11-17，F4-A 完成，待验收）

| 子阶段 | 落点 | 与本文档的差异 |
|---|---|---|
| A1 写入层 | `app/projects/file_write.py`：`ProjectFileWriter.write_text()`、`WriteResult`、`ProjectWriteError`、`replacement_available()`、`sha256_bytes` / `detect_line_ending` / `encode_content` / `decode_content` | 规则 1–7 逐条实现，测试逐条覆盖。**与本文档的差异**：§2 规则 4 原写的 `os.replace` 原子替换已被“按身份交接名字”取代；Windows 写入改为失败关闭（`write_unavailable`），见 §11.2-1 与专项复核报告。 |
| A2 修改计划 | `app/projects/modification/`：`models.py`（`ModificationPlan` 增加 `sha256_after`、`line_ending`、`suggestion_title`、`line_delta`；`ApplyOutcome` / `UndoOutcome`）、`plan.py`（`build_plan` 纯函数） | 计划额外记录 `sha256_after`（用户确认后页面可展示写入后的哈希）与 `suggestion_title`（来源）。`sha256_before` / `sha256_after` 均基于字节（用户实施注意事项 1）。 |
| A3 门面 | `AppServices.plan_modification()` / `plan_pasted_modification()` / `apply_modification()` / `can_undo_last_write()` / `undo_last_write()` | 增加 `plan_pasted_modification()`：本页粘贴 diff 时先经 F3-C `parse_snippet` + 依据文件校验再生成计划，不引入第二条模型路径。撤销通过 `write_text(dry_run=False)` 实现，故 `app_services.py` 内有两处 `dry_run=False`（应用 + 撤销），架构断言按“仅门面内、分别绑定 `plan.sha256_before` 与 `last["sha256_after"]`”判定。 |
| A4 UI | `app/ui/changes_page.py`（`ChangesPage` / `ConfirmWriteDialog`）、`presenters.py` 追加 F4-A 文案块、`main_window.py` 第 13 行 | 确认对话框经 `ChangesPage._dialog_cls` 构造（`QDialog.exec` 是 C++ 槽，实例绑定使类属性 monkeypatch 失效，离屏测试需脚本化子类）；对话框异常按拒绝处理（失败关闭）。`accept_plan()` 预留了从分析页带入计划的入口；分析页未加任何应用按钮（A4 边界）。 |
| A5 测试 / 冒烟 / 文档 | `tests/test_file_write.py`（52 passed / 2 skipped）、`tests/test_modification_plan.py`（19）、`tests/test_ui_changes_page.py`（21）、`tests/_write_standin.py`（测试替身）、`docs/reports/f4a_screenshots/`（6 张，含 Windows 拒绝路径）、`docs/reports/F4_A_REPORT.md`、`docs/reports/F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md` | 既有三个 UI 测试的导航计数由 12 行 / 6 页更新为 13 行 / 7 页。 |

### 11.2 实施中修正的问题

1. **Windows 无法证明安全的替换（复核后改为失败关闭）**：专项复核确认
   `os.replace` 前存在 TOCTOU 窗口；随后尝试的 `SetFileInformationByHandle` +
   `FileRenameInfoEx` 句柄级改名在本机所有布局均被内核拒绝，唯一成功的是
   路径级改名（不满足要求），早期报告中“已真机验证成功”的结论已撤回。
   按用户决定：删除未完成的 Windows 原生改名代码，Windows 写入入口在创建
   任何临时文件之前以 `write_unavailable` 失败关闭；POSIX 改为“按身份释放
   名字 + 不带替换权入位 + 身份回验”，仅在探测通过的主机启用。
   （后续核验发现当时入位用的 `renameat` 会静默替换，已改为 `linkat` 占用
   名字，见 11.4。）
2. Windows 打开目录抛 `PermissionError`，被误报 `file_unreadable` → 先判定
   目标是否为目录，再报 `not_a_file`。
3. `difflib.unified_diff` 返回生成器恒真，“无差异”分支失效 → 先 `list()`。
4. F3-C `parse_snippet` 会先拒绝坏 hunk（`verified=False`），计划层测试需
   直接构造 `verified=True` 的片段，单独验证计划层自身的复核。
5. 撤销条件由写层强制：`expected_sha256 = sha256_after`，文件已变则拒绝，
   不覆盖用户之后的修改（用户实施注意事项 3）。

### 11.4 最后核验（本轮）

1. **真实退出码**：直接读 pytest 进程返回值（`Popen().wait()` 立即记录；
   另一次用 `cmd /c ... & echo %ERRORLEVEL%`）。全量 1308 passed / 19 skipped
   （1327 collected）；两轮返回值分别为 `0xC0000409` 与 `0`（用例结果相同，
   收尾偶发崩溃，根因未定位、未掩盖）；单文件专项退出码 0。
2. **NOREPLACE**：原入位是 `os.rename(..., src_dir_fd, dst_dir_fd)` =
   `renameat(2)`，会静默替换 → 改为 `os.link(..., src_dir_fd, dst_dir_fd,
   follow_symlinks=False)` + `unlink` 暂存旧名；`EEXIST` 才真正成立。
   `FILE_WRITE_VERSION` 升为 `f4a-3`。
3. **测试替身**：`BoundNames.claim` 的 Windows 分支先做存在性检查再
   `os.rename`（实测 `MOVEFILE_FAIL_IF_NOT_EXIST` 在本机 Windows 11 26100
   上**不拒绝**，故不依赖它）；新增 `race_take` 与
   `test_the_claim_refuses_a_name_that_is_already_taken`。

### 11.3 验证数字

```text
专项：test_file_write.py 53 passed / 2 skipped（55）
      test_modification_plan.py 19 passed
      test_ui_changes_page.py 21 passed
全量：1327 collected / 1308 passed / 19 skipped（无回归；进程返回值见 11.4）
Windows 真机冒烟：write_unavailable；目标字节、mtime 与目录清单完全不变。
截图：docs/reports/f4a_screenshots/（6 张，含 Windows 拒绝路径）
报告：docs/reports/F4_A_REPORT.md
```

F4-B 的实施记录在其独立规划文档中（尚未开始）。
