# AI Dev Hub 开发状态

更新时间：2026-11-09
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

## 测试状态

```text
.venv\Scripts\python.exe -m pytest -q
588 passed, 8 skipped in 70.2s   (596 collected)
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
| **合计** | **596 收集 / 588 通过 / 8 跳过** |

数据库测试全部使用 `tmp_path` 下的独立 SQLite 文件与独立 Engine / SessionFactory，
用例结束 `dispose()`；不会读写 `data/ai_dev_hub.db`。

## 已知问题

1. `openai==1.3.0` 与 `httpx==0.28.1` 不兼容（`TypeError: ... 'proxies'`），SDK 传输
   在本机始终初始化失败，实际走 HTTP 回退。未升级依赖（需人工批准）。
2. PySide6 未安装，GUI 未运行验证。
3. GUI 尚未接入 `AIService`。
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
