# AI Dev Hub 开发状态

更新时间：2026-11-17
当前分支：`feature/p1.3-provider-manager`（本地，未推送）

## 阶段总览

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 工程骨架（配置、数据库、日志、主窗口占位、DeepSeek Provider 初版） | 完成 |
| P1.1 | DeepSeek Provider HTTP 调用与错误分类 | 完成 |
| P1.2 | Provider 稳定性修复（解析、传输选择、错误分类、安全） | 完成 |
| P1.3-A | SDK 初始化回退机制测试验证 | 完成 |
| P1.3-B | Provider Manager 统一管理层 + AIService | 完成 |
| P1.3-C/C1 | Provider 缺陷修复 + 测试/文档补强 | 完成 |
| P1.4-A | Project Context Manager 数据层与协议 | 完成（第三轮审查修复已提交，待复审） |
| P1.4-B1 | Project Scanner（文件结构 / 计数 / 大小 / 类型分布） | 完成（本地提交，待验收） |
| P1.4-B2 | Git Analyzer（分支 / HEAD / 工作区 / 远程 / 最近提交） | 完成（本地提交，待验收） |
| P1.4-B3 | Stack Detector（Python / Unity / Web 多技术栈识别） | 完成（本地提交，待验收） |
| P1.4-B4 | Context Builder（统一 `ProjectContext` 组装 + 字符预算） | 完成（本地提交，待验收） |
| P1.4-B5 | Context Reader（数据库读取与上下文状态判断） | 完成（本地提交，待验收） |
| P1.5-A | AI 项目理解（概览 / 技术栈 / 架构 / 模块 / 依赖 / 状态 / 风险） | 完成（本地提交，待验收） |
| GUI-1 | 图形界面（项目 / 上下文 / AI 理解 / AI 模型 / AI 助手页面） | 完成（本地提交） |
| F1 / F2 | AI 助手问答 / 只读项目文件材料 | 完成（本地提交，待验收） |
| UI V2 | 三栏工作台 + 深色主题 + 共享项目状态 | 完成（已验收） |
| F3-A | 本地代码事实层（`ast` 结构 + F2 规则复用，无 AI） | 完成（已验收） |
| F3-B | 代码关联与定位（导入关系 / 符号引用 / 定位 / 影响范围） | 完成（已验收） |
| F3-C | AI 修改建议（单轮 Provider + 本地引用校验，只读展示） | 完成（已验收） |
| F3-D | 代码分析 UI（工作台第六页：定位 / 引用 / 影响 / 只读建议与 diff）与收尾 | 完成（已验收） |
| F4-A | 用户确认后修改项目文件（安全写入层 + 代码修改页） | 完成（本地，待验收） |
| F4-B | 用户确认后执行项目命令（结构化 argv，受限本地环境） | 方向已定，待 F4-A 验收后独立规划 |

## 当前能力

- **Provider**：DeepSeek（SDK 优先，SDK 初始化失败自动走 HTTP 回退）。
- **模型**：`deepseek-flash`、`deepseek-v4-pro`（`ModelRegistry` 维护）。
- **管理层**：`ProviderManager` 负责注册 / 延迟实例化 / 状态；
  `AIService` 为业务层统一入口。
- **状态**：NOT_CONFIGURED / CONFIGURATION_INVALID / INITIALIZATION_FAILED /
  AVAILABLE / CONNECTION_FAILED。`AVAILABLE` 仅表示实例创建成功，不代表联网可用。
- **项目上下文（P1.4-A）**：`ProjectService` 管理注册 / 归档 / 恢复 / 永久删除
  （删除必须显式确认字符串）；`ProjectContextService` 管理 Profile、Knowledge、
  Git Snapshot（每项目保留 10 份）、ScanRun。所有子表按 `project_id` 严格隔离，
  远程地址持久化前脱敏。
- **路径唯一性（P1.4-A 修复）**：规范化后的 `path_key` 上有数据库级 UNIQUE 约束，
  大小写行为跟随真实文件系统（Windows 折叠，Linux 按实际，macOS 探测卷），
  原始 `path` 原样保留。迁移检测到历史冲突时中止并输出明细，不删除、不合并、不覆盖。
  尚未实现 Scanner / Git 分析 / 技术栈探测 / ContextBuilder。
- **项目扫描（P1.4-B1）**：`app.projects.scanner.ProjectScanner` 只读文件元信息
  （不读正文），四维预算（20000 文件 / 200 MB / 深度 12 / 30 秒）任一触发即
  停止并标记 `truncated`；集中忽略 `.git`、`node_modules`、`.venv`、`venv`、
  `Library`、`Temp`、`Obj`、`Build`、`Builds`、`Logs`、`__pycache__`、
  `.pytest_cache`（大小写不敏感）；不跟随软链接，逐项校验路径不逃逸项目根。
  `ProjectContextService.scan_project()` 写入 ScanRun、Profile 的
  `structure_summary`（scanner 专有）与合并后的 `meta`，仅成功时更新
  `last_scan_at`；`detected_stack` 与用户 Knowledge 不受影响。
  预算可通过环境变量 `SCAN_MAX_FILES` / `SCAN_MAX_TOTAL_BYTES` /
  `SCAN_MAX_DEPTH` / `SCAN_MAX_SECONDS` 覆盖。
- **Git 分析（P1.4-B2）**：`app.projects.git_analyzer.GitAnalyzer` 只读采集
  仓库根、分支、HEAD、游离 HEAD 状态、工作区增删改/未跟踪计数、upstream 与
  ahead/behind、origin 远程地址（脱敏后）、最近 10 条提交（仅内存，不落库）。
  所有命令经单一入口 `_run()` 执行：参数列表、无 shell、逐条超时、禁止交互；
  白名单仅 `rev-parse` `status` `branch` `remote` `log` `rev-list`，拒绝
  `-c` 与 `--output`；不 fetch、不联网、不修改仓库任何状态。
  `ProjectContextService.refresh_git()` 将结果写入既有 Git Snapshot
  （`status_summary` 为结构化 JSON），非 Git 项目返回 `is_repo=False` 且不落库；
  含 `.git` 但不可读时抛 `ProjectError`。Git 分析失败不影响 Scanner。
- **技术栈识别（P1.4-B3）**：`app.projects.adapters` 下三个只读 Adapter
  （Python / Unity / Web），只读取白名单清单文件（单文件 ≤ 1 MiB、拒绝
  符号链接、不离开项目根、不执行项目代码、不联网），目录探测有明确上限
  （12 个根子目录 / 10 个二级目录 / 20 个工作区包）。识别结果 `TechStack`
  含 `kind`、`name`、`language`、`framework`、`package_manager`、`version`、
  `module`、`evidence`、`tools`、`confidence`，可稳定序列化并往返。
  `AdapterRegistry.detect()` 多个 Adapter 同时运行、单点失败不影响其他、
  结果按 `(kind, module, name)` 稳定排序。`detect_stack()` 仅写入
  `ProjectProfile.detected_stack`，不触碰其他列、Knowledge 或
  `project_type`。Monorepo 按包列出（`module` 区分），不做跨包合并。
- **上下文组装（P1.4-B4）**：`app.projects.project_context.ProjectContext` 为统一
  DTO（`schema_version` / `project` / `profile` / `knowledge` /
  `knowledge_completeness` / `technical_stack` / `git` / `structure` /
  `metadata` / `warnings`），`app.projects.context_builder.ContextBuilder.build()`
  把已读取的 Project / Profile / Knowledge / Git Snapshot 记录（或等价 dict）
  组装为它。Builder 不持有 Session、不访问 Repository、不调用
  Scanner / GitAnalyzer / Adapter / AI，不读文件、不修改输入；缺来源或坏字段
  降级为空分区加 warning，单个来源失败不影响其他来源。输出确定（列表排序、
  固定键序、逐字节相同的 JSON），可完整序列化往返。Git 只暴露 `remote_host`，
  不含完整远程地址或凭据。字符预算按 `len(to_json())` 计量：`max_chars` 为目标、
  `hard_max_chars` 为绝对上限；按「元数据 → Git → 结构 → 技术栈」有序裁剪可选
  信息，项目基础信息永不裁剪；知识只在超过硬上限（未设置时为目标值）时从末尾
  收缩，并置 `knowledge_completeness="partial"`、在 `metadata.budget` 计数、
  给出 warning，从不静默截断。
- **上下文读取（P1.4-B5）**：`app.projects.context_reader.ProjectContextReader`
  是业务层读取项目上下文的唯一入口，
  `read(project_id, *, include_knowledge=True, include_git=True, budget=None,
  git_snapshot_id=None, session=None) -> ContextReadResult`。它从数据库读取
  Project、Profile（含 `detected_stack` 与 `structure_summary`）、Knowledge、
  最近一条有效 Git Snapshot，转换成 B4 的输入并调用 `ContextBuilder.build()`；
  不扫描文件、不运行 Git、不重新识别技术栈、不刷新快照、不联网、不调用 AI。
  项目不存在抛 `ProjectNotFoundError`；Profile 缺失继续读取且不自动创建；
  Knowledge 只读、按存储顺序逐字返回；最新快照按 Repository 的
  `captured_at DESC, id DESC` 选取，`status_summary` 不可用则顺延。
  - `ContextReadResult`：`project_id`、`context`、`completeness`
    （`complete` / `partial` / `no_data`）、`status`（项目行读取结果）、
    `missing_sources`、`sources`（六来源各自的 `read` / `not_collected` /
    `absent` / `invalid` / `failed` / `skipped`）、`warnings`、`read_at`、
    `reader_version`、`options`，可 JSON 往返；`knowledge_completeness`
    原样转发 B4，不覆盖。
  - 状态规则：知识为空 ≠ 失败；无 Git Snapshot ≠ 项目缺失；未扫描 ≠ 项目
    损坏；区分「未采集 / 不存在 / 读取失败」；Builder 的 `profile:` /
    `knowledge:` / `git:` warning 把来源降级为 `invalid`；预算收缩知识时
    状态为 `partial` 并给出 `read:` 注释。
  - Session：自开自关（`rollback()` + `close()`，从不提交）；调用方传入的
    会话只使用、不提交、不回滚、不关闭。整次读取只执行 SELECT。
  - 预算：直接转发 `ContextBudget`，调用方 > Reader 默认 > 不设（与 B4 一致）。
  - 数据量（本机测试）：1 / 100 / 1000 条 Knowledge 单次读取约
    4.9 / 7.1 / 36.2 ms（含 B4 组装与序列化）。

- **AI 项目理解（P1.5-A）**：`app.projects.understanding.ProjectUnderstandingService`
  以 `AIService` 与 `ProjectContextReader` 为唯一依赖，
  `understand(project_id, *, model=None, budget=None, max_tokens=None,
  temperature=None) -> ProjectUnderstandingResult`。链路为 Reader → 上下文 →
  Prompt → `AIService.chat()` → ProviderManager → Provider → 解析校验 → 结果。
  不查库、不读文件、不扫描、不运行 Git、不重新识别技术栈；模型选择只经
  `AIService` / ProviderManager，业务代码不含模型名。
  - 结果分区：`overview`、`technical_stack_analysis`、`architecture`、
    `core_modules`、`dependencies`、`project_status`、`risks`、
    `recommendations`，外加 `context_completeness` / `knowledge_completeness` /
    `context_warnings` / `model_info` / `generated_at`，可 JSON 往返。
  - 每条结论带证据等级：`detected`（必须引用已存储事实）、`knowledge`
    （必须对应已存储知识）、`inferred`（AI 推断）、`unknown`（无依据）。
    未引用证据的 `detected` / `knowledge` 一律降为 `inferred`。
  - 失败语义：项目不存在 → `ProjectNotFoundError`；Provider 失败（超时 /
    限流 / 鉴权 / 空内容）→ `UnderstandingProviderError`（稳定错误码）；
    模型输出不可用 → `UnderstandingFormatError`。日志不含 Prompt、Key、响应正文。
  - 结果不落库、不新增 Schema；可对同一项目重复生成。
- **UI V2 工作台**：`app/ui/main_window.py` 改为三栏 `QSplitter`
  （左导航 / 中工作区 / 右 AI 助手常驻）；`app/ui/theme.py` 为启动时统一应用的
  深色 QSS；`app/ui/project_state.py` 为五个页面共享的唯一项目列表与当前项目
  （`reload` 为唯一写入者，仅在真实变化时发 `changed`）。导航项“AI 助手”只聚焦
  右侧面板，不切换中间工作区；GUI-1 的 11 项导航、6 个占位、`window.pages`
  顺序与工作区索引保持不变。AI 助手只在用户真正切换项目时调用 `new_session()`，
  普通刷新与导航切换保留对话。
- **代码关联与定位（F3-B）**：全部建立在 F3-A 的同一个 `StructureIndex` 上，
  仍经 `ProjectFileAccess` 读取、不调用 AI、不写文件、不枚举目录。
  - `index_project(paths)` 建立项目级索引；对调用方显式点名的文件，
    `read_chars` 经 F2 `read_text(max_chars=...)` 申请单次最多 256 KiB
    （不超过 F2 的 `max_file_bytes`），`full_reads=False` 恢复 F2 默认。
  - `references` / `file_references` / `imports`：符号引用分
    `definition` / `import` / `call` / `use` / `text` 五类；`ImportGraph`
    解析绝对/相对/包导入，解析不出的（标准库、第三方）列入 `unresolved`，
    属边界声明而非不完整。
  - `locate` / `locate_symbol` / `locate_file`：从问题或报错文本抽取标识符
    （路径、异常类、常量、驼峰、点号名优先），按定义与使用打分，
    `why` 完全由本地事实拼装；未命中只给“试过的关键词”，不编造位置。
  - `impact`：汇总引用文件、导入方与扇入/扇出，风险分级确定性
    （> 5 文件 `high`；2–5 或扇入 ≥ 2 `medium`；≤ 1 `low`）；
    索引不完整或改动点不在索引内一律 `unknown`，绝不默认 `low`。
  - 完整性语义：索引截断、语法错误文件被跳过、调用方声明 `walk_refused`
    都会使报告 `complete=False`；“未找到”只在 `complete=True` 时陈述。
- **AI 修改建议（F3-C）**：`AnalysisAdvisorService`（`AIService` 构造注入），
  事实全部来自 F3-A/F3-B，单轮 `chat(prompt)`，无 Agent 循环、无工具调用。
  - `FactPack`（文件 / 定义 / `path:line` 引用）是引用校验的唯一基准；
    渲染给模型的 `[分析事实]` 文本只是有界视图（8 000 字符，按整节尾部裁剪）。
  - 模型输出统一为单个顶层 JSON 对象（问题说明 / 定位 / 建议 / 未知项）；
    围栏与前言容忍，≤2 个互补对象合并，冲突或多于 2 个对象即失败。
  - 每条引用的路径、符号、行号都对 `FactPack` 校验；失败项证据**只降不升**
    （`verified → inferred → unknown`），并保留 `mismatches` 原因。
    diff 片段只显示不落盘：文件须在索引内，`-` 与上下文行逐字等于源码，
    `+` 行视为建议不校验。
  - 空事实包 → `status=no_facts`，**不调用模型**并给出明确中文提示；
    模型自述事实不足 → `insufficient`。Provider 失败只透出稳定错误码。
  - `AppServices.advise_code()` 为 AI 入口；`analyze_code()` / `locate_code()` /
    `analyze_impact()` 为纯本地封装（不触 AI）。
- **代码分析页（F3-D）**：UI V2 工作台左侧第 12 项「代码分析」，工作区为
  分析请求（问题 + 项目内文件 / 符号）与六个页签：定位 / 引用 / 影响 / 建议 /
  运行信息。
  - 「本地分析」只走 F3-A/B（`AppServices.analyze_project()`，一次索引 + 定位 +
    导入图 + 影响，返回本次读取的源码文本用于引用行）；「AI 修改建议」调用
    F3-C `advise_code()`，单次模型调用。
  - 证据等级（已校验 / AI 推断 / 无依据）与风险等级由本地校验结果决定，
    降级追加“（已降级）”；未知枚举值原样显示。diff 为只读 `QPlainTextEdit`，
    页面**没有**任何应用 / 写入 / 执行入口。
  - 结果只在页面内存：换项目即清空，不写数据库、不写文件。后台执行走
    `BackgroundTask`，页面关闭后丢弃迟到结果；不调用 `cancel()`（共享停止
    事件会误伤其他页面任务）。
- **代码修改页（F4-A）**：工作台左侧第 13 项「代码修改」，栈页 7，位于
  「代码分析」之后。应用内**唯一**的项目文件写入路径。
  - 来源：从「代码分析」页带入已校验建议（分析页仍只读），或在本页粘贴建议
    diff + 依据文件生成计划；计划由纯函数 `build_plan()` 逐 hunk 复核生成，
    展示整份只读 diff、目标、行数变化与前后内容哈希。
  - 写入：`ConfirmWriteDialog` 勾选“我已查看完整修改内容”后才可应用；
    `ProjectFileWriter.write_text(dry_run=False)` 独立重读文件、比对
    `expected_sha256`，审查后被改过的文件返回 `file_changed_since_review`；
    替换后回验磁盘内容。失败如实显示稳定错误码。
  - **平台能力（失败关闭）**：只有 `replacement_available()` 为真的宿主
    （POSIX + 描述符相对打开 + `/proc/self/fd`，实际为 Linux）才执行替换，
    方式为“按身份释放名字 + `linkat` 占用名字（目标名已存在即内核 `EEXIST`，
    绝不复写；不用会静默替换的 `renameat`）+ 身份回验”；**Windows 上不执行
    任何替换**，写入入口统一返回 `write_unavailable`（页面显示对应中文说明），
    目标文件字节与 mtime 不变。macOS / BSD 无 `/proc`，同样失败关闭。
    Windows 读取、分析、生成计划照常可用。
  - 撤销：仅本会话最近一次写入，且文件当前 `sha256` 仍等于其 `sha256_after`
    时允许；否则拒绝，不覆盖用户之后的修改。审计只在内存与日志。
  - 边界：只改已存在的 UTF-8 文本文件；不创建、不删除；不新增数据库表；
    不调用模型；不执行命令（F4-B 未开发）。

## 后续阶段规划

- **F4-A 自动修改项目文件**（已实施，待验收，报告
  `docs/reports/F4_A_REPORT.md`）：见上文「代码修改页（F4-A）」。实施时遵守
  的边界（已落地并被测试固化）：
  - 写入口唯一：新增 `app/projects/file_write.py`（F2 同包），
    `write_text(dry_run=True 默认)`；**F2 受保护文件一行不改**；
  - 写层独立重做路径与目标身份校验（W1）；符号链接 / Junction / 重解析点 /
    硬链接（`st_nlink > 1`）与路径竞态全拒（W2）；写前对句柄校验
    `expected_sha256`（W3）；同目录临时文件 + 不带替换权的入位（W4）；
    任何失败保留原文件（W5）；替换后回验身份与内容（W6）；不降低 F2
    现有安全标准（W7）；无法证明安全替换的平台（含 Windows）失败关闭；
  - 首版只允许修改已有文本文件，不创建、不删除；
  - 修改计划为纯函数（diff → 内存文本 + `sha256_before`）；应用只接受 plan
    对象，`dry_run=False` 调用点唯一且只在 UI 确认流（架构断言）；
  - 新增独立「代码修改」页（导航第 13 行 / 栈页 7，位于「代码分析」之后）；
    F3 分析页保持只读；
  - 审计只在内存与日志，不新增数据库表；会话内可撤销上次修改；
  - 不新增第三方依赖。
- **F4-B 执行项目命令**：决策方向已定（结构化 argv、用户可编辑后确认、禁止
  自由格式 Shell；本地项目执行环境，限制工作目录 / 可执行程序 / 环境变量 /
  超时 / 输出；明确不具备沙箱隔离），**详细设计待 F4-A 验收后另出独立规划
  文档**，不在 F4 排期内。

## 测试状态

```text
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
1308 passed, 19 skipped   (1327 collected)
进程返回值：直接运行（重定向 + `%ERRORLEVEL%`）为 0；另一次 Popen 记录为
0xC0000409（收尾偶发，根因未定位）；见 F4_A_REPORT.md §5.1
```

| 测试文件 | 用例数 |
| --- | --- |
| test_ai_provider.py | 2 |
| test_context_builder.py | 70 |
| test_context_reader.py | 66 |
| test_project_understanding.py | 73 |
| test_config.py | 1 |
| test_database.py | 1 |
| test_database_migration.py | 13 |
| test_database_path_key.py | 34 |
| test_deepseek_provider_p1.py | 8 |
| test_deepseek_provider_p12.py | 10 |
| test_deepseek_provider_p13.py | 5 |
| test_git_analyzer.py | 37 |
| test_main_startup.py | 10 |
| test_paths.py | 14（3 跳过） |
| test_project_path_constraints.py | 15 |
| test_project_repositories.py | 44 |
| test_project_scanner.py | 39（2 跳过） |
| test_project_service.py | 19 |
| test_provider_manager.py | 62 |
| test_stack_detector.py | 57（3 跳过） |
| test_stack_service.py | 16 |
| test_ui_*.py / test_projects_page_knowledge.py | GUI-1（F1 / F2 阶段） |
| **test_ui_v2_workbench.py（UI V2 新增）** | **22** |
| **test_analysis_structure.py（F3-A 新增）** | **20** |
| **test_analysis_references.py（F3-B 新增）** | **32** |
| **test_analysis_advisor.py（F3-C 新增，Mock AIService）** | **46** |
| **test_ui_analysis_page.py（F3-D 新增）** | **26** |
| **test_file_write.py（F4-A 新增）** | **54（2 跳过）** |
| **test_modification_plan.py（F4-A 新增）** | **19** |
| **test_ui_changes_page.py（F4-A 新增）** | **21** |
| **合计** | **1327 收集 / 1308 通过 / 19 跳过** |

数据库测试全部使用 `tmp_path` 下的独立 SQLite 文件与独立 Engine / SessionFactory，
用例结束 `dispose()`；不会读写 `data/ai_dev_hub.db`。

## 已知问题

1. `openai==1.3.0` 与 `httpx==0.28.1` 不兼容（`TypeError: ... 'proxies'`），SDK 传输
   在本机始终初始化失败，实际走 HTTP 回退。未升级依赖（需人工批准）。
2. ~~PySide6 未安装，GUI 未运行验证。~~ 已解决：PySide6 已安装，GUI-1 / UI V2
   均已在 Windows 真机启动并离屏截图验证。
3. ~~GUI 尚未接入 `AIService`。~~ 已解决：AI 理解、AI 助手与连通性检查均经
   `AIService` 调用。
4. `feature/p1.3-provider-manager` 分支未推送远程，未合并 main。
5. 迁移使用 SQLite 专有 `ALTER TABLE ADD COLUMN`，换数据库需重写。
6. `ProjectType` 目前只登记枚举；Git Analyzer 不推断项目类型，技术栈探测留待后续阶段。
7. P1.4-B1 两项跳过用例：Linux 权限拒绝目录测试在 Windows 不适用；软链接
   跨根测试在无符号链接权限的 Windows 账户上自动跳过。
8. P1.4-B2：本机 Git 可用，因此「Git 缺失」「命令超时」两项以注入方式验证
   （指定不存在的可执行文件 / 替换 `subprocess.run`），未在真实缺 Git 环境下运行。
9. P1.4-B3 三项跳过用例均为符号链接相关（Windows 账户无建链权限）：清单
   指向项目外、`Assets` 目录指向项目外、候选目录跳过链接目录。
10. P1.4-B2 环境修复：本机曾存在误建的空仓库 `C:\Users\yekai.liu\.git`（0 提交、
   无引用、无对象），导致 Git 将所有下属临时目录识别为其工作树；经用户确认后
   已删除。`tests/conftest.py` 另加 autouse 夹具为每个 `tmp_path` 放置空的
   `.git` 标记，使测试不再依赖开发者机器的目录布局。

## 架构约束（后续阶段需遵守）

- 模型元数据只在 `ModelRegistry` 维护；`ProviderManager` 不得缓存模型列表。
- `ProviderManager` 不使用全局单例；实例延迟创建并按 manager 缓存。
- 软件启动、构造 `AIService`、查询状态均不得联网；只有显式 `check_connection()`
  才发起请求。
- 任何日志、状态、异常消息不得包含 API Key 明文。
- 项目数据按 `project_id` 隔离；Repository 的每条子表语句都必须带 `project_id`。
- `enabled` 与 `archived_at` 分离：归档是默认删除方式，永久删除需显式确认字符串。
- 远程 URL 在持久化前必须经 `sanitize_remote_url()`，不得存储凭据或令牌。
- 技术栈识别只读清单文件，不得执行项目代码、安装依赖或联网；新增 Adapter
  必须走 `ManifestReader` 与 `layout.candidate_directories()`，不得自行遍历源码。
- `detected_stack` 为 `TechStack` 字典列表，写入只由 `detect_stack()` 负责。
- `ContextBuilder` 只做组装：不得引入数据库会话、Repository、Scanner、
  GitAnalyzer、Adapter 或 AI Provider 调用，不得读取项目文件或修改输入对象。
  数据读取与上下文状态判断属于 B5。
- 用户 Knowledge 只能读取与组织，不得改写、替换或静默丢弃；预算导致收缩时
  必须置 `knowledge_completeness="partial"` 并留下计数与 warning。
- 项目上下文的读取统一由 `ProjectContextReader.read()` 完成：不得在上层重复
  组合 Repository、不得在 Reader 内重新实现 B4 组装或预算算法、不得隐式扫描
  / 运行 Git / 重新识别技术栈 / 刷新快照；B5 只读取，任何阶段都不写库。
- AI 理解只能经 `AIService` → `ProviderManager` 调用模型：业务层不得直接
  实例化 Provider、不得硬编码模型名、不得在日志或结果中输出 Prompt 原文、
  API Key 或响应正文；AI 推断与已检测事实必须通过证据等级区分。
- 代码分析（F3）只读且有界：文件内容只能经 `ProjectFileAccess` 读取，分析层
  不得自行 `open()`、不得遍历目录（输入只有调用方显式给出的路径）；不得
  import `app.ai` / 数据库 / UI；不得写文件、不得执行命令；截断与跳过必须
  按文件记账（`Skipped` + `truncated_reason`），不得静默丢数据。
- 代码关联与定位（F3-B）只消费 F3-A 的索引：不得重新读文件、不得自行枚举，
  不得把“未找到”建立在 `complete=False` 的索引上；导入解析不出属于
  `unresolved` 边界，不得改写为“无依赖”或据此判定索引不完整；改动点不在
  索引内必须报 `unknown`，不得给出低风险结论。非 Python 命中必须标
  `approximate=True`。
- AI 修改建议（F3-C）只能单轮调用：不得引入 Agent 循环、工具调用或自动重试；
  `AIService` 只能构造注入（`app/projects/**` 仍可经 `service.py` 这一个门面
  调用 AI 层，其余模块不得 import `app.ai`）；模型引用的文件、符号、行号必须
  对 `FactPack` 校验，失败只能降级不得升级；无法校验的 diff 必须报“无法校验”
  而非假定相等；无事实时不得调用模型、不得强行生成建议；建议与 diff 片段只
  展示，不得写入任何项目文件或执行任何命令。
