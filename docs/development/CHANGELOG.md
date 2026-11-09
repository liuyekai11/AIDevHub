# 变更日志

本文件记录每个阶段实际交付的变更。日期为提交日期。

## [未发布] - 2026-11-09

### P1.5-A AI 项目理解

新增：
- `app/projects/understanding/`：基于 P1.4 上下文的 AI 项目理解能力
  - `service.py`：`ProjectUnderstandingService(ai_service=, reader=None,
    default_budget=None).understand(project_id, *, model=None, budget=None,
    max_tokens=None, temperature=None) -> ProjectUnderstandingResult`
    - 链路：`ProjectContextReader.read()` → `ContextBuilder`（由 Reader 内部
      调用）→ Prompt → `AIService.chat()` → `ProviderManager` → Provider →
      JSON 解析与校验 → 结构化结果。服务自身不查库、不读文件、不扫描、
      不运行 Git、不重新识别技术栈。
    - 模型只经 `AIService.chat(model=...)` 选择；不指定时使用
      `settings.default_model`；业务代码不出现模型名、不直接调用 Provider。
    - 预算：`budget`（或服务默认）原样转发给 Reader/B4，不重新实现裁剪；
      上下文被裁剪时结果中的 `knowledge_completeness` /
      `context_completeness` / `context_warnings` 如实反映。
    - 异常：项目不存在 → `ProjectNotFoundError`（Reader）；Provider 失败
      （超时、限流、鉴权、空内容、截断等）→ `UnderstandingProviderError`
      （携带稳定 `code`，不含异常原文或凭据）；模型输出不可用 →
      `UnderstandingFormatError`（必要字段缺失、非 JSON、非对象、条目形状
      错误；消息只附 ≤200 字截断片段）。
    - 日志只记录错误码，不记录 Prompt、API Key 或响应正文。
  - `models.py`：`ProjectUnderstandingResult`
    （`schema_version` / `project_id` / `project_name` / `overview` /
    `architecture` / `technical_stack_analysis` / `core_modules` /
    `dependencies` / `project_status` / `risks` / `recommendations` /
    `context_completeness` / `knowledge_completeness` / `context_warnings` /
    `model_info` / `generated_at`），`to_dict` / `to_json` / `from_dict` /
    `from_json` 稳定往返，字段顺序固定。
    - `EvidenceItem`（`text` / `evidence` / `basis`）与 `ModuleSummary`
      （`name` / `roles` / `evidence` / `basis`）。
    - 证据等级：`detected`（扫描器 / 技术栈识别 / Git 写入的事实）、
      `knowledge`（用户维护的知识）、`inferred`（AI 推断）、`unknown`
      （无依据）。服务只降级不升级：`detected` 必须引用至少一条已存储事实
      （技术栈名 / 证据文件 / 清单文件 / 结构摘要 / Git 字段），`knowledge`
      必须对应已存储的 Knowledge（标题出现在 `basis` 或正文），否则降为
      `inferred`；`unknown` 条目不保留 `basis`。
  - `prompts.py`：固定的中文/英文双语任务说明 + JSON 契约 + 上下文状态；
    嵌入 `ProjectContext.to_json()` 原文与读取状态（`completeness` /
    `missing_sources` / `sources` / `warnings`），相同读取产生逐字节相同的
    Prompt。明确要求：无证据时回答「无法从现有上下文判断」，不得编造目录、
    模块、架构或风险；Git 状态不等于开发进度。
  - `parser.py`：容错外壳（允许 markdown 围栏、前后说明文字，提取首个完整
    JSON 对象）+ 严格内容校验（必需分区 `overview` /
    `technical_stack_analysis` / `architecture` / `project_status`；可选分区
    缺省为空；额外字段忽略；重复技术模块名合并）。
  - `exceptions.py`：`UnderstandingError` / `UnderstandingProviderError` /
    `UnderstandingFormatError`，均继承 `AIHubError`。
- `tests/test_project_understanding.py`（73 项）：基础理解、Python / Unity /
  Web / 多技术栈、Reader 调用与只读、上下文不完整与 Knowledge / Git 传递、
  Provider 失败 / 超时 / 缺 Key、JSON 错误 / 缺字段 / 多余字段 / 空内容、
  证据降级、预算、敏感信息、数据不被修改、模型选择、无循环依赖与架构边界、
  扩展 A–D。

修改：
- `app/projects/__init__.py`：导出 `ProjectUnderstandingService`、
  `ProjectUnderstandingResult`、`EvidenceItem`、`ModuleSummary`、
  `UnderstandingOptions` 及理解相关异常（纯增量）。

结果生命周期：本阶段不持久化理解结果，也不新增或修改数据库 Schema；结果由
调用方持有，可重复生成，同一项目每次调用都是一次新的 AI 请求。

未修改：数据库 Schema、`app/ai/**`、`app/main.py`、`app/ui/**`、P1.4 的
Scanner / Git Analyzer / Stack Detector / ContextBuilder /
ProjectContextReader，以及受保护文件

### P1.4-B5 Project Context Reader

新增：
- `app/projects/context_reader.py`：`ProjectContextReader.read(project_id, *,
  include_knowledge=True, include_git=True, budget=None, git_snapshot_id=None,
  session=None, read_at=None) -> ContextReadResult`
  - 统一读取入口：按 `project_id` 从数据库读取 Project、Profile、Knowledge、
    最近一条有效 Git Snapshot，并把其中持久化的 `detected_stack` 与
    `structure_summary` 作为输入交给 B4 `ContextBuilder.build()`；不重新实现
    组装逻辑。只读取，不扫描文件、不运行 Git 命令、不重新识别技术栈、不联网、
    不调用 AI、不刷新快照。
  - 读取来源全部经由既有 Repository：`ProjectRepository.get`、
    `ProfileRepository.get_by_project`、`KnowledgeRepository.list_by_project`
    （按 `id` 升序）、`GitSnapshotRepository.list_by_project`
    （`captured_at DESC, id DESC`）。最新快照取该顺序中第一条
    `status_summary` 可用的记录；不可用则顺延下一条；指定
    `git_snapshot_id` 时用 `GitSnapshotRepository.get` 校验归属
    （他项目的快照 → `ProjectNotFoundError`）。
  - 项目不存在时抛 `ProjectNotFoundError`（不构造伪 Project、不返回空上下文）；
    仅创建 project 不存在的其他数据也不再报错。
  - 数据库查询失败：该来源及后续未尝试来源标记 `failed`，其余已读取来源
    照常返回；Project 本身读取失败时抛 `ProjectNotFoundError`（消息含原因）。
  - Profile 缺失继续读取，不自动创建 Profile、不写入任何数据。
  - Knowledge 只读：按存储顺序返回，逐字保留，不与自动探测数据混合；
    单条数据形状损坏不丢弃其余条目。
  - `ContextReadOptions`（冻结）：`include_knowledge` / `include_git` /
    `budget` / `git_snapshot_id`，可序列化。
  - `ContextReadResult`（冻结）：`project_id`、`context`（B4
    `ProjectContext`）、`status`、`completeness`、`missing_sources`、
    `sources`、`warnings`、`read_at`、`reader_version`、`options`；
    属性 `is_complete` / `project` / `knowledge_completeness` /
    `knowledge_is_partial`；`to_dict` / `to_json` / `from_dict` /
    `from_json` 完整往返。`knowledge_completeness` 原样转发 B4 的值，
    不覆盖、不重新推断。
  - 来源状态：`read`（有可用数据）/ `not_collected`（从未扫描或从未识别）/
    `absent`（库中无记录）/ `invalid`（记录存在但部分不可用，其余可用）/
    `failed`（查询异常）/ `skipped`（调用方排除）。
  - 总体状态：`complete`（六个来源全部 `read` 且知识未被预算收缩）/
    `partial`（有缺失、异常或知识收缩）/ `no_data`（项目存在但可选来源全部
    未采集）。知识为空是 `absent` 而非失败；无 Git Snapshot 不代表项目缺失；
    未扫描不代表项目损坏。
  - `read:` 前缀 warning 说明来源状态（未存储 / 未采集 / 数据不可用 /
    查询失败）；Builder 给出的 `profile:` / `knowledge:` / `git:` warning
    会把对应来源降级为 `invalid`；预算收缩知识时额外给出
    `read: knowledge was shortened to fit the budget` 注释，状态为 `partial`。
  - Session：未传入 `session` 时由 Reader 自己打开并 `rollback()` + `close()`
    （从不提交）；传入调用方会话时只使用、不提交、不回滚、不关闭。
  - 预算直接转发 B4 `ContextBudget`：调用方传入优先，其次 Reader 的
    `default_budget`，都没有则不设预算（与 B4 默认一致）；不重新实现裁剪算法。
- `tests/test_context_reader.py`（66 项）：基础读取、多来源整合、最新快照
  选择、数据完整性、异常与降级、预算与状态、架构边界、多项目隔离、
  数据量与耗时、重复读取稳定性、磁盘到上下文的完整链路。

修改：
- `app/projects/__init__.py`：导出 `ProjectContextReader`、
  `ContextReadResult`、`ContextReadOptions`、`CONTEXT_READER_VERSION`
  （纯增量）。

未修改：数据库 Schema、`app/ai/**`、`app/main.py`、`app/ui/**`、
Service、Scanner、Git Analyzer、Adapter、`ContextBuilder`，以及受保护文件

### P1.4-B4 Context Builder

新增：
- `app/projects/project_context.py`：`ProjectContext` DTO 及其分区类型
  - `ProjectBasicInfo`（冻结）：`project_id`、`name`、`path`（原样）、
    `project_type`、`description`、`enabled`、`archived`、`created_at`、
    `updated_at`、`last_scan_at`。
  - `ProfileSection`：`present`、`updated_at`、`structure_summary`、
    `metadata`（自动检测数据）。
  - `KnowledgeEntry`（冻结）：`id`、`knowledge_type`、`title`、`content`、
    `created_at`、`updated_at`，内容逐字保留（用户维护数据）。
  - `TechnicalStackEntry`：B3 的 `kind` / `name` / `language` / `framework` /
    `package_manager` / `version` / `module` / `evidence` / `tools` /
    `confidence`，不重复识别。
  - `GitSection`：快照 id、采集时间、分支、commit hash、`is_repo` /
    `is_detached` / `is_dirty`、增删改/未跟踪计数、ahead / behind、upstream、
    仅主机名的 `remote_host`、错误列表（截断上限）。不含完整远程地址与凭据。
  - `StructureSection`：B1 扫描摘要（文件/目录/字节数、截断与预算标记、
    类型与扩展名计数、入口/清单文件）。
  - `ContextMetadata`：builder 版本、各来源时间、`counts`、`source_errors`、
    `sources`、`budget`。
  - `to_dict` / `to_json`（键排序、稳定输出）/ `from_dict` / `from_json`
    支持完整往返；`knowledge_completeness`（`complete` / `partial`）随上下文
    一起序列化，消费者不会把被预算裁剪的列表误认为完整数据。
- `app/projects/context_builder.py`：`ContextBuilder.build(project, profile=,
  knowledge=, git_snapshot=, *, budget=)`
  - 纯组装：输入为 `ProjectRecord` / `ProfileRecord` / `KnowledgeRecord` /
    `GitSnapshotRecord` 或等价 dict；不持有 Session、不访问 Repository、
    不调用 Scanner / GitAnalyzer / Adapter / AI Provider、不读文件、不修改输入。
  - 缺数据源 → 空分区 + warning；格式异常字段 → 安全降级 + warning /
    `source_errors`，单个来源失败不影响其他来源；无可用 project 时抛
    `ContextBuilderInputError`。
  - 确定性：知识按 `(id, knowledge_type, title)` 排序，入口/清单文件排序，
    技术栈沿用 B3 顺序，相同输入产生逐字节相同的 JSON。
  - `ContextBudget(max_chars=, hard_max_chars=)`：按 `len(to_json())` 计量
    （不引入 Tokenizer、不调用模型）。`max_chars` 为目标值，`hard_max_chars`
    为绝对上限。超目标后按「可选元数据 → Git 细节 → 结构细节 → 技术栈」顺序
    裁剪并记录 warning 与 `metadata.budget.trimmed`；项目基础信息永不裁剪。
    知识在硬上限内保持完整（超目标时给出说明），超过硬上限才从末尾收缩，
    并设置 `knowledge_completeness="partial"`、在 `metadata.budget` 记录
    `knowledge_entries_total / kept / dropped`、产生明确 warning——从不静默
    截断。受保护内容本身超出目标时原样返回并附 warning。
  - 预算记账（`metadata.budget`）与 warning 本身也计入序列化大小，因此每一步
    都在最终 warning 列表下精确复测；适配提示不写入自测大小，避免自指。
- `tests/test_context_builder.py`（70 项）：基础构建、多数据源组合、
  数据完整性、异常与兼容、上下文预算、架构边界。

修改：
- `app/projects/__init__.py`：导出 `ContextBuilder`、`ContextBudget`、
  `ContextBuilderInputError`、`DEFAULT_MAX_CONTEXT_CHARS`、
  `CONTEXT_BUILDER_VERSION` 及 Context DTO（纯增量）。

未修改：数据库 Schema、`app/ai/**`、`app/main.py`、`app/ui/**`、
Service、Scanner、Git Analyzer、Adapter，以及受保护文件
`docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md`。

测试：`pytest` → 449 passed, 8 skipped（457 collected）。

### P1.4-B3 Stack Detector

新增：
- `app/projects/adapter_base.py`：`TechStack`（`kind` / `name` / `language` /
  `framework` / `package_manager` / `version` / `module` / `evidence` /
  `tools` / `confidence`），固定字段顺序、排序列表、稳定 JSON；
  `to_dict` / `from_dict` / `serialise` / `deserialise` 支持完整往返与
  旧数据、坏数据的安全降级。`ProjectAdapter` 协议新增 `stack(path)`。
- `app/projects/adapters/`：
  - `python_adapter.py`：由 `pyproject.toml`（PEP 621 与 Poetry）、
    `requirements*.txt`、`setup.py`、`setup.cfg`、`Pipfile`、`poetry.lock`、
    `uv.lock` 识别；仅在无任何打包元数据时才不识别（散落的 `.py` 文件不算）；
    框架只从依赖声明推断（Django / FastAPI / Flask 等）；包管理器
    poetry / uv / pipenv / pip；版本取 `requires-python` 或 Poetry
    `[tool.poetry.dependencies].python`。
  - `unity_adapter.py`：`Assets/`、`ProjectSettings/`、`Packages/manifest.json`
    三项中至少两项，且必须有 Unity 专有标记（避免普通 `Assets` 目录误判）；
    读取 `ProjectVersion.txt` 版本与 `manifest.json` 包列表；识别 URP / HDRP
    等渲染管线；输出为 C# 语言 + Unity 框架。
  - `web_adapter.py`：`package.json`、各类锁文件、`vite/next/nuxt/angular/
    webpack/svelte/astro` 配置；框架来自依赖（Next.js、React、Vue、Angular、
    Svelte、Astro 等），宿主框架隐含的视图层（Next.js → React）也记录；
    TypeScript 识别；npm / pnpm / yarn / bun 取自锁文件，`packageManager`
    字段仅作回退；仅含 TypeScript 工具链的库/CLI 不视为 Web 项目。
  - `manifest_files.py`：唯一的清单读取入口。按精确文件名读取（不 glob），
    单文件大小上限（默认 1 MiB）、拒绝符号链接、校验目标位于项目根内、
    UTF-8（含 BOM）宽松解码、解析器容错、同一检测内按路径缓存；不遍历源码。
  - `layout.py`：有界目录探测。根目录 + 根下最多 12 个子目录 + 每个子目录
    最多 10 个二级目录 + `packages/`、`apps/` 下最多 20 个包；跳过
    `.git`、`node_modules`、`.venv`、`dist` 等目录；不跟随符号链接。
  - `stack_detector.py`：逐个运行 Adapter 并隔离异常（单个 Adapter 失败
    只记录错误），结果去重后按 `(kind, module, name)` 稳定排序。
- `app/projects/registry.py`：`AdapterRegistry` 保留 `register` /
  `list_adapters`，新增 `detect(path)` 与 `detect_with_errors(path)`；
  新增 `default_registry()` 注册 Python、Unity、Web 三个默认 Adapter。
- `ProjectContextService.detect_stack(project_id)`：运行检测（不持会话），
  把结果写入 `ProjectProfile.detected_stack`；已有 Profile 只更新该列，
  无 Profile 时创建且 `structure_summary` / `meta` 保持为空；不修改
  `Project.project_type`、Knowledge、Git Snapshot、ScanRun，不新增表。
- `tests/test_stack_detector.py`（57 项，3 项按平台跳过）、
  `tests/test_stack_service.py`（16 项）。

修改：
- `app/projects/__init__.py`：导出 `TechStack`、`StackDetector`、
  `sort_stacks`、`default_registry`、`STACK_KINDS`（纯增量）。

未修改：数据库 Schema、`app/ai/**`、`app/main.py`、`app/ui/**`、
Scanner、Git Analyzer 核心，以及受保护文件
`docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md`。

测试：`pytest` → 379 passed, 8 skipped（387 collected）。

### P1.4-B2 Git Analyzer

新增：
- `app/projects/git_analyzer.py`：只读的 Git 仓库状态采集器。
  - `GitInfo`：`is_repo`、`repository_root`、`branch`、`commit_hash`、
    `is_detached`、`is_dirty`、`modified_count` / `added_count` /
    `deleted_count` / `untracked_count`、`ahead` / `behind` / `upstream`、
    `remote_url`、`recent_commits`、`errors`、`git_available`；
    `to_status_summary()` 生成写入快照的结构化 JSON。
  - `GitCommit`：最近提交的 hash / 作者 / 时间 / 标题（只在内存，不落库）。
  - `GitAnalyzer`：单一执行入口 `_run()`，子命令白名单
    `rev-parse` `status` `branch` `remote` `log` `rev-list`；参数列表调用、
    无 `shell=True`、`stdin=DEVNULL`、UTF-8 解码（`errors="replace"`）、
    逐条超时；环境固定 `GIT_OPTIONAL_LOCKS=0`、`GIT_TERMINAL_PROMPT=0`，
    清除 `GIT_DIR` / `GIT_WORK_TREE`；拒绝 `-c` 与 `--output` 参数。
    不 fetch、不联网、不修改工作区 / 索引 / 引用 / 配置。
  - 异常：`GitNotInstalledError`、`GitTimeoutError`、`GitCommandError`。
    非仓库目录、损坏仓库、无提交仓库均以 `GitInfo.errors` 报告，不抛出。
  - 工作区状态用 `status --porcelain=v1 -z --no-renames` 解析，兼容空格与
    中文文件名；ahead/behind 用 `rev-list --left-right --count`，无 upstream
    时为 `None`（不伪造 0）；远程 URL 经 `sanitize_remote_url()`。
  - 目录若仅位于其他仓库工作树之内（自身无 `.git`），按非仓库处理。
- `tests/test_git_analyzer.py`：37 项用例，除「Git 缺失」「超时」两项以
  注入模拟（本机 Git 可用，无法自然产生）外，全部使用 `tmp_path` 下的
  真实本地仓库，不 Mock subprocess 主体功能。覆盖仓库识别（常规 /
  非仓库 / 子目录 / 裸仓库 / 空仓库）、分支 / HEAD / 游离 HEAD、
  增删改未跟踪计数、中文与空格文件名、不修改仓库状态、无 origin /
  HTTPS / SSH / scp 形式远程、凭据清洗、无 upstream、ahead/behind、
  最近 10 条提交、中文提交标题、Git 缺失、超时、损坏仓库、命令白名单、
  Service 快照写入 / 清洗 / 非仓库不落库 / 保留 10 条 / 项目不存在。

修改：
- `app/projects/service.py`：新增
  `ProjectContextService.refresh_git(project_id)`：取项目 → 校验路径 →
  运行 `GitAnalyzer`（不持会话）→ 非仓库返回明确状态且不落库 → 可读仓库
  （`git_available`、有 `commit_hash`）经既有 `create_git_snapshot()` 写入
  `branch` / `commit_hash` / `status_summary`（结构化 JSON）/
  `remote_url`，返回 `(GitInfo, GitSnapshotRecord)`。不新增 Repository，
  不改既有保留 10 条与清洗语义；含 `.git` 但 Git 无法读取的项目抛
  `ProjectError`，不被掩盖为「无仓库」。
- `app/projects/__init__.py`：导出 Git Analyzer 公开类型（纯增量）。
- `tests/conftest.py`：新增 autouse 夹具，为每个测试的 `tmp_path` 放置空的
  `.git` 标记目录，阻断 Git 向上查找，避免测试结果受开发者机器上
  （如家目录误建仓库）影响。

未修改：`app/ai/**`、`app/database/**`、`app/main.py`、`app/ui/**`、
Scanner、数据库 Schema、依赖清单，以及未跟踪文件
`docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md`。

测试：`pytest` → 309 passed, 5 skipped（314 collected）。

### P1.4-B1 Project Scanner

新增：
- `app/projects/scanner.py`：`ScanBudget`（四维预算：文件数 20,000 /
  累计大小 200 MB / 深度 12（根 = 0）/ 时长 30 s）、`ScanResult`
  （结构化结果：文件数、总字节、目录树、扩展名分布、分类计数、入口文件、
  构建清单、错误列表、`truncated` 与触发原因）、`ProjectScanner`
  （纯文件系统扫描，不接触数据库）。仅采集元信息（名称、扩展名、
  大小、mtime），不读取普通文件正文；入口/清单文件按文件名与路径规则识别。
- `tests/test_project_scanner.py`：37 项用例（另有 2 项按平台跳过），
  覆盖任务要求的 20 类场景：常规扫描、计数、大小、类型统计、目录结构、
  忽略目录（逐个验证 + 大小写不敏感）、四项预算分别触发、权限拒绝子目录
  （`os.walk` `onerror`，Linux）、项目目录缺失、软链接/路径逃逸防护、
  截断标记、ScanRun 创建/更新、Profile 创建/更新、`detected_stack` 保留、
  Knowledge 不受影响、`last_scan_at` 更新规则、失败状态与错误信息。
  时间预算用可注入时钟（`FakeClock`）测试，不等待真实 30 秒。

修改：
- `app/projects/service.py`：`ProjectContextService.scan_project()`
  编排扫描（获取项目 → 校验 → 建 ScanRun → 扫描（不持会话）→ 写统计 →
  写 Profile → 更新 `last_scan_at`）。复用既有 Repository/Service，
  未新增持久化通道。状态复用 `ScanStatus` 既有五个合法值：
  正常完成 `completed`；预算截断 `truncated` 且保留部分结果；根目录不可用
  `failed`（记录错误与结束时间，不改 `last_scan_at`）。Profile 只写
  scanner 拥有的 `structure_summary`（整体替换）与 `meta`（合并：保留
  非扫描键，重写 `scan_run_id` / `scanner_version`）；`detected_stack`
  与用户 Knowledge 不触碰。
- `app/core/config.py`：新增 `scan_max_files` / `scan_max_total_bytes` /
  `scan_max_depth` / `scan_max_seconds` 四项设置（默认 20000 /
  209715200 / 12 / 30.0），支持环境变量覆盖（`SCAN_MAX_FILES` 等）。
- `app/projects/__init__.py`：导出 scanner 公开类型。

测试：`pytest` → 272 passed, 5 skipped（277 collected）。

## [未发布] - 2026-11-05

### P1.4-A 第三轮审查修复（路径 key 只计算一次）

修改：
- `app/database/database.py`：
  - `migrate()` 在需要重建时**只读取一次历史行、只计算一次 canonical
    path keys**，并把同一份 `rows` / `keys` 传给 `find_path_conflicts()`
    与 `_rebuild_projects()`。此前两者各自在内部读行并计算 key，同一批
    数据在一次迁移中被计算两次，也与「共用同一批 key」的描述不符。
  - `find_path_conflicts(connection, *, rows=None, keys=None)` 与
    `_rebuild_projects(connection, *, rows=None, keys=None)` 新增可选参数：
    迁移内传入共享结果；独立调用时仍自行读取计算，行为不变（公开签名向后兼容）。
  - 异常行为不变：key 计算失败仍抛 `MigrationPathKeyError` 并携带全部坏行；
    历史冲突仍由 `ProjectPathConflictError` 在任何 DDL 之前中止；UNIQUE 约束
    与数据迁移结果不变。key 计算失败现在发生在冲突检测与重建**之前**，
    两者都不会执行。
- `tests/test_database_path_key.py`：新增 5 项——每条历史路径在一次迁移中
  只计算一次；冲突检测与重建共用同一份 keys；共享计算下 key 失败仍完整回滚
  且两个消费者均未执行；多坏行仍一次报全；重复迁移不再计算 key。
  原 `_boom` 替身改为接受 `**_kwargs`（签名适配，断言未改）。

测试：`pytest` → 225 passed, 3 skipped（228 collected）。

## [未发布] - 2026-11-05

### P1.4-A 第二轮审查问题修复（外键恢复连接失效 / 路径 key 异常显式中止）

新增（`app/core/exceptions.py`）：
- `MigrationPathKeyError`：历史行的 `path_key` 无法可靠计算时中止迁移，
  携带 `projects=[{"id","path"}, ...]` 全量坏行明细。
- `MigrationRestoreError`：迁移本身成功但 `PRAGMA foreign_keys=ON`
  恢复失败时抛出（连接已被失效处理）。

修改：
- `app/database/database.py`：
  - `migrate()` 异常路径分三种情况处理：正常完成（恢复 pragma、连接归池）；
    事务内异常（回滚、恢复 pragma、**原异常原样抛出**）；恢复失败
    （`logger.warning` + `connection.invalidate()`，旧连接被关闭不再入池，
    不覆盖原始迁移异常；迁移成功时抛 `MigrationRestoreError`）。原先
    `except: logger.debug` 吞异常的写法删除。
  - `_legacy_path_key()` 删除静默回退到 `normalise_project_path` 的分支
    （该回退会让同一批历史数据混用两种 key 规则），失败即抛
    `MigrationPathKeyError`；新增 `_legacy_path_keys()` 批量计算、
    一次报告全部坏行；`find_path_conflicts()` 与 `_rebuild_projects()`
    共用同一批 key。
- 测试平台无关化：`tests/test_database_path_key.py` /
  `test_database_migration.py` 的 legacy 路径全部改由 `tmp_path`
  派生（字面量 `D:/...` 在 POSIX 上是相对路径，会虚证 Windows 语义）；
  `tests/test_paths.py` 增加平台策略说明、Windows 驱动符纯函数测试、
  POSIX 反向守卫。
- `tests/test_project_path_constraints.py` 新增并发连接身份验证
  （`checkout` 事件记录两线程各自拿到的底层驱动连接并断言不同），
  原并发用例未改动。

测试：`pytest` → 220 passed, 3 skipped（223 collected；跳过项为无权限
符号链接与 POSIX 专属用例，均注明原因）。

## [未发布] - 2026-11-05

### P1.4-A 审查问题修复（路径唯一性 / 迁移事务 / 三态参数）

新增：
- `app/core/paths.py`：路径规范化唯一入口。`normalise_project_path()`
  （`expanduser` + `resolve` + 正斜杠 + 去尾分隔符）、`case_insensitive_fs()`
  （探测真实文件系统大小写行为：用例变体 `exists()` 判定 + 最近存在祖先
  + `os.path.normcase` 兜底，**不对所有系统无条件 `lower()`**）、
  `path_key_for()`（在大小写折叠卷上取小写键）。
- `Project.path_key`（`VARCHAR(1024) NOT NULL`）+ 表级
  `CONSTRAINT uq_projects_path_key UNIQUE (path_key)`；原始 `path` 保留展示。
- `find_path_conflicts()`：只读检测历史重复路径键，返回分组明细。
- `app/core/exceptions.py`：`ProjectPathConflictError`（带 `conflicts` 明细）、
  `DuplicateProjectPathError`。
- `tests/test_paths.py`（12）、`tests/test_database_path_key.py`（16）、
  `tests/test_project_path_constraints.py`（14）。

修改：
- `app/database/database.py`：
  - `create_engine_for()` 负责创建数据库文件父目录（`mkdir(parents=True)`），
    是唯一的文件系统副作用；
  - 连接事件设 `isolation_level = None`，`begin` 事件发真实 `BEGIN`，使
    SQLite DDL 可回滚（Python 3.12 驱动会隐式提交 DDL，SQLAlchemy 的
    "BEGIN (implicit)" 不下发语句）；
  - `migrate()` 全程单事务：`ALTER TABLE` → 每轮无条件 COALESCE 回填 →
    冲突预检（有冲突则 `ProjectPathConflictError`，不做任何变更）→
    `projects` 重建（含 UNIQUE）→ `create_all`。失败整体回滚，可重试；重复执行返回 `[]`。
- `app/projects/repositories.py`：`add()` / `update()` 计算并同步 `path_key`，
  `IntegrityError` 转为 `DuplicateProjectPathError`；`get_by_path()` 走 `path_key`；
  `KnowledgeRepository.update()` 三态参数（未传保持 / `None` 清空 / 值替换），
  空字符串是合法值而非清空。
- `app/projects/service.py`：注册的预检查（只读事务）与 INSERT（写事务）分离，
  避免 SQLite 先读后写并发死锁；并发落败者返回与预检查一致的
  "already registered"。`get_profile()` 区分「项目不存在」抛
  `ProjectNotFoundError` 与「无 Profile」返回 `None`。

测试：`pytest` → 207 passed, 2 skipped（跳过项为管理员权限符号链接、POSIX 专属用例）。

未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用（P1.4-B 未开始）。

## [未发布] - 2026-11-05

### P1.4-A Project Context Manager 数据层与协议

新增：
- `app/database/models.py`：`Project` 扩展 `project_type / created_at /
  updated_at / last_scan_at / archived_at`；新增 `ProjectProfile`、
  `ProjectKnowledge`、`ProjectGitSnapshot`、`ProjectScanRun`；
  `MAX_SNAPSHOTS_PER_PROJECT = 10`。
- `app/database/database.py`：`create_engine_for()`（含每连接
  `PRAGMA foreign_keys=ON`）、幂等 `migrate()`（`PRAGMA table_info` +
  `ALTER TABLE` + 回填，不删库重建）、可注入 `init_db(engine, session_factory)`。
- `app/projects/context.py`：枚举、冻结记录 dataclass、
  `sanitize_remote_url()`（HTTPS 凭据整段移除，`ssh://` 以 `***@` 占位，
  scp 风格原样，畸形输入不抛异常）。
- `app/projects/repositories.py`：`ProjectRepository` / `ProfileRepository` /
  `KnowledgeRepository` / `GitSnapshotRepository` / `ScanRunRepository`，
  全部按 `project_id` 隔离；Snapshot 写入后自动保留最新 10 份。
- `app/projects/service.py`：`ProjectService`（注册 / 归档 / 恢复 / enabled /
  永久删除需 `"permanently_delete"` 确认）、`ProjectContextService`。
- `app/core/exceptions.py`：`ProjectError` / `ProjectNotFoundError` /
  `ProjectDataIsolationError`。
- `tests/conftest.py`、`tests/test_database_migration.py`、
  `tests/test_project_service.py`、`tests/test_project_repositories.py`。

修改：
- `tests/test_database.py` 改为临时数据库测试，不再访问
  `data/ai_dev_hub.db`。
- `app/projects/adapter_base.py` 仅更新文档与 `__all__`，协议未变
  （未新增 `stack()`）。
- `app/database/__init__.py`、`app/projects/__init__.py` 导出补齐。

测试：`pytest` → 165 passed（原 89 + 新增 76）。

未包含：Scanner、Git 分析器、技术栈探测、ContextBuilder、GUI、AI 调用。

## [未发布] - 2026-11-05

### P1.3-C Provider Manager 缺陷修复

修复（对应 `docs/reports/P1_3_B_CODE_REVIEW.md`）：
- C1：`ProviderManager.check_connection()` 现在捕获 Provider 的
  `test_connection()` 抛出的异常，置 `CONNECTION_FAILED`，错误分类固定为
  `connection_check_failed`，异常原文不进入状态、日志或返回值。
- C2/C4：新增 `ProviderManager.refresh(provider_id)`，清除指定 Provider 的实例、
  状态与错误缓存，使下一次使用重新解析当前配置。不自动失效、不联网、不影响其他
  Provider。`reset_instance()` 保留为 `refresh()` 的别名。
- C3：新增只读属性 `ProviderManager.settings` 与 `AIService.settings`。

变更（不兼容）：
- `AIService(manager=..., settings=...)` 同时传入 Manager 和**与
  `manager.settings` 不同的 Settings 对象**时会抛 `ValueError`。请改为在构造
  `ProviderManager` 时传入该 Settings，再只传 `manager`，保证两者同源。

改进：
- `AIService.chat()` 不再修改 Provider 返回的 dict，而是返回补全字段后的新 dict，
  Provider 自带字段优先级不变。
- L1 `ProviderManager.has_instance()`、L2 `peek_state` 合并为私有
  `_derive_state`、L3 抽取 `_forget()`。

测试：`pytest` → 86 passed（原 67 + 新增 19）。

## [未发布] - 2026-11-05

### P1.3-B Provider Manager 统一管理层

新增：
- `app/ai/provider_manager.py`
  - `ProviderState`：NOT_CONFIGURED / CONFIGURATION_INVALID /
    INITIALIZATION_FAILED / AVAILABLE / CONNECTION_FAILED。
  - `ProviderRegistration`：Provider 类型静态描述（不含模型信息）。
  - `ProviderManager`：注册 / 查询 / 延迟实例化与缓存 / 状态推导 /
    显式连接检查 / 经 ModelRegistry 查询模型。无全局单例。
- `app/ai/ai_service.py`
  - `AIService`：业务层统一入口（`chat` / `check_provider` /
    `provider_state` / `available_models` / `register_default_providers`）。
- `tests/test_provider_manager.py`：40 项测试，全部使用 Mock，不联网、
  不使用真实 API Key。
- `docs/reports/P1_3_B_REPORT.md`、`docs/development/DEVELOPMENT_STATUS.md`、
  `docs/development/CHANGELOG.md`。

修改：
- `app/ai/__init__.py`：新增导出 `AIService`、`ProviderManager`、
  `ProviderRegistration`、`ProviderState`（纯增量）。

修复：
- `ProviderManager.get_state()` 在实例化前对配置非法的 Provider 错误返回
  `NOT_CONFIGURED`；已改为按配置推导初始状态（仍不实例化、不联网）。

未修改：`base_provider.py`、`deepseek_provider.py`、`model_registry.py`、
`config.py`、GUI、依赖清单、现有测试。

测试：`pytest` → 67 passed（原 27 + 新增 40），无回归。

## [未发布] - 2026-11-05

### P1.3-A DeepSeek Provider 回退机制测试验证

新增：
- `tests/test_deepseek_provider_p13.py`：5 项回退场景测试。
- `docs/reports/P1_3_A_REPORT.md`。

修复：
- 上述测试使用字符串 `patch` 目标时，由于 `deepseek_provider.importlib` 即标准库
  `importlib`，会全局替换 `importlib.import_module`，导致后续 `patch` 的目标解析
  （`pkgutil.resolve_name` → `importlib.import_module("app")`）命中 mock 的
  `side_effect` 而在进入阶段抛错。改用 `patch.object`，断言与场景不变。

测试：`pytest` → 27 passed。

## 历史阶段（详见 docs/reports）

- P1.2 Provider 稳定性修复 — `docs/reports/P1_2_PROVIDER_REPORT.md`
- P1.2 SDK 兼容性调查 — `docs/reports/P1_2_SDK_COMPATIBILITY.md`
- P1.1 Provider 报告 — `docs/reports/P1_1_PROVIDER_REPORT.md`
- P0 阶段报告 — `docs/reports/P0_*.md`
