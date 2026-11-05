# P1.4 Project Context Manager 架构设计

设计日期：2026-11-05
状态：待确认（本文件为设计方案，本轮未写任何业务代码）
前置：P1.3-B 已完成（`931b78f`），审查发现 4 个问题（见
`P1_3_B_CODE_REVIEW.md` C1–C4，建议先修复再进入 P1.4）

---

## 1. 当前项目架构分析

### 1.1 数据库现状

SQLite 单库 `data/ai_dev_hub.db`（已被 gitignore），SQLAlchemy 2.1.8 ORM，
`sqlite3 3.49.1`。当前两张表，全部为空：

```text
projects        -> id, name, path, enabled
system_config   -> id, key, value
```

- `app/database/models.py`：`declarative_base()`，`SystemConfig`、`Project` 两个占位模型。
- `app/database/database.py`：模块级 `engine` + `SessionLocal`；`init_db()` =
  `Base.metadata.create_all`。**注意：engine 在 import 时绑定 settings.database_path，
  测试不可重定向**（现有测试 test_database.py 只跑 `init_db` 不换库）。
- `app/database/__init__.py` 只导出 `get_engine, get_session, init_db`，**未导出
  models 的 `Base`**，新增表后需补导出。

### 1.2 projects 包现状（与 P1.4 高度相关）

`app/projects/` 已有**协议骨架**但零实现、零使用方：

- `ProjectInfo` dataclass：`name` / `path` / `metadata`。
- `ProjectAdapter` Protocol：`identify(path)` / `read_info(path)` / `git_status(path)`。
- `AdapterRegistry`：`register` / `list_adapters`（未注册进 `__init__.py` 导出）。

**结论：P1.4 的 Tech Stack Detector 天然可以落在 `ProjectAdapter` 协议上，但该协议
缺少"返回结构化技术栈"的职责，需要扩展而非另起炉灶。**

### 1.3 其余相关事实

- `Project` 表有 `path` 但**无唯一约束**（同名同路径可重复插入）。
- 无任何扫描、Git 读取、上下文组装代码。
- `app/core/config.py` 的 `Settings` 无任何扫描相关配置。
- 现有测试 67 项，其中数据库测试只有 1 项且不换库（依赖真实 `data/` 目录）。
- 仓库本身扫描成本极低（排除 `.venv/.git` 后 51 个文件、0.38MB），但目标项目
  （Unity、node 等）可能数万文件。
- Git 2.51 可用，`git` CLI 可作为 Git Context 的实现基础。
- `pytest.ini` 仅有 `norecursedirs = scripts`，无 `norecursedirs` 对 tmp 内容的约束。

---

## 2. P1.4 目标架构

```text
app/
  database/
    models.py                 （改）新增 P1.4 表；Project 表加唯一约束
    database.py               （改）支持显式 engine 注入，便于测试
    __init__.py               （改）导出 Base 与新模型
  projects/
    __init__.py               （改）导出新组件
    adapter_base.py           （改）扩展协议：stack() 返回技术栈
    registry.py               （改）AdapterRegistry 按名称查 adapter
    adapters/
      __init__.py             （新）
      python_adapter.py       （新）requirements/pyproject/venv 检测
      unity_adapter.py        （新）ProjectSettings/Assets/包管理清单检测
      web_adapter.py          （新）package.json/前端框架检测
    scanner.py                （新）ProjectScanner：目录遍历 + 预算控制
    git_context.py            （新）GitContext：git 只读命令封装
    context/
      __init__.py             （新）
      profile_store.py        （新）ProjectProfile 的 DB 读写（自动数据）
      knowledge_store.py      （新）ProjectKnowledge 的 DB 读写（用户数据）
      context_builder.py      （新）ContextBuilder：组装 AI 上下文
      isolation.py            （新）查询级隔离 + 路径越权防护
    service.py                （新）ProjectContextService：对外门面
```

依赖方向（从上到下，无环）：

```text
ProjectContextService（门面）
  → scanner / git_context / adapters（探测）
  → profile_store / knowledge_store（持久化）
  → context_builder（组装）
  → isolation（防护）
  → database（底层）
```

**职责原则**：`AI Dev Hub` 自身是工具，不是被管理的项目；所有路径操作默认以
"已注册项目"为根，拒绝走出项目根。

---

## 3. 模块职责

### 3.1 Project Registry（复用现有 Project 表 + Service 层）

不新增注册表——**现有 `projects` 表就是 Project Registry**。给它补唯一约束
（`unique(path)`）+ `project_type` / `created_at` / `updated_at` / `last_scan_at`
列，并新增 `ProjectRegistry` 服务类（`app/projects/service.py` 内）：

- `register(path, name=None, project_type=None)`：路径必须存在；解析为绝对路径；
  重复路径 → 抛 `AIHubError`。
- `get(project_id)` / `get_by_path(path)` / `list_projects(enabled_only=True)` /
  `set_enabled(...)` / `remove(project_id)`（默认保留扫描产物，可选级联删除——
  需要用户确认后实现，默认保守）。

### 3.2 Project Scanner（`scanner.py`）

- `scan(path, *, budget)` 返回 `ScanResult`：文件树摘要（深度 ≤ N 层）、
  目录结构（按层聚合）、文件类型直方图、入口文件清单、build/lock 文件清单。
- **预算控制**（见 §5.2）：`max_files`、`max_bytes`、`max_depth`、`max_seconds`，
  超出即停止并在 `truncated=True` 标记，**不抛异常**。
- **跳过规则**（内置默认 + 项目类型补充）：

```text
默认: .git .hg .svn node_modules venv .venv __pycache__ .pytest_cache
      dist build target bin obj vendor Library Temp Logs UserSettings
      .idea .vscode *.egg-info site-packages coverage .next .nuxt
Unity: Library Temp Obj Build Builds UserSettings Logs
Web:   node_modules dist .cache
Python: .venv site-packages *.egg-info
```

- 扁平化输出（不返回完整树），供 Profile 持久化。

### 3.3 Tech Stack Detector（扩展 `ProjectAdapter`）

在 `adapter_base.py` 的 Protocol 上**新增一个方法**（不重写现有三个）：

```python
def stack(self, path: str) -> TechStack | None
```

`TechStack` dataclass：`language`、`framework`、`package_manager`、`python_version`、
`entry_points`、`confidence`（探测依据文件个数）。三个 adapter 各自基于**清单文件
存在性 + 内容关键字**判定，不解析执行代码：

| adapter | 判定文件 | 提取信息 |
| --- | --- | --- |
| python | `pyproject.toml` / `requirements*.txt` / `setup.py` / `Pipfile` | 依赖、python 版本、包管理器 |
| unity | `ProjectSettings/ProjectVersion.txt` / `Assets/` / `Packages/manifest.json` | unity 版本、包 |
| web | `package.json` / `*.csproj`（排除） / 前端配置 | 框架（vue/react/svelte/…）、构建器 |

`AdapterRegistry`（已有）补 `detect(path) -> ProjectAdapter | None`：按注册顺序
第一个 `identify(path)` 为真者胜出；全部不中 → `project_type="unknown"`。

### 3.4 Git Context（`git_context.py`）

只读封装，五个方法：`current_branch` / `recent_commits(limit)` / `status_summary` /
`is_repository` / `remote_url`。全部走 `subprocess.run(["git", ...], capture_output=True)`
+ 超时（默认 10s）+ `cwd=项目路径`。**禁止** `--porcelain` 之外的复杂解析；
不是 git 仓库 → 所有方法返回 `None` 而非抛错。任何输出原样入库前做长度截断。

### 3.5 Project Profile（自动数据，DB）

一次扫描的**机器产出**，可随时被重扫覆盖。字段见 §4 表 `project_profiles`。

### 3.6 Project Knowledge（用户数据，DB）

**用户手写/确认**的信息，扫描**永不覆盖**。两类字段：
- `architecture`（架构描述 markdown）、`module_map`（模块→职责 JSON）、
  `tech_decisions`（技术决策 JSON 数组：`{title, decision, rationale, date}`）
- 每条带 `updated_at` 与 `source: manual`。

### 3.7 Context Builder（`context_builder.py`）

`build(project_id, *, sections, max_chars) -> BuiltContext`：

- `sections` 允许调用方挑选（默认全选）：`profile / git / knowledge / structure`。
- 组装顺序固定：项目头（名字/类型/路径）→ 技术栈 → 目录结构摘要 → git 状态 →
  用户知识（架构、模块、决策）。
- `max_chars` 硬预算：逐段填充，超预算的段落截断并在段尾标注
  `[truncated, N chars omitted]`；返回 `BuiltContext{text, sections_used, chars}`。
- **纯字符串/结构输出**，不调用 AI——是"AI 任务中心"未来直接消费的原料。

### 3.8 Multi-project Isolation（`isolation.py`）

隔离在**三个层面**：

1. **存储隔离**：所有 P1.4 表以 `project_id` 为外键，所有 store 查询
   `WHERE project_id = ?`，无跨项目 API。
2. **构建隔离**：`ContextBuilder.build(project_id)` 只读取该项目行；`BuiltContext`
   携带 `project_id`，落日志可审计。
3. **路径隔离**：任何以项目内路径为参数的接口（如知识条目里引用文件）先经
   `ensure_inside_project(project_root, candidate)` 校验 `Path.resolve()` 后
   必须以项目根为前缀，否则抛 `ProjectPathViolation`。防止 `../` 逃逸与符号链接。

另：`remove(project_id)` 提供显式"级联删除本项目全部上下文"入口（默认关，见 §9）。

---

## 4. 数据库设计

新增 4 张表，全部挂 `project_id` 外键（`ON DELETE CASCADE` 由应用层显式处理，
SQLite 外键需 `PRAGMA foreign_keys=ON`，见 §9 风险）。`Project` 表本身的迁移：
新增列用 `ALTER TABLE` 风格的轻量迁移函数（见 §7 阶段 1）。

```text
projects（改）
  id, name, path(UNIQUE), enabled,
  + project_type VARCHAR(32)   -- python|unity|web|unknown
  + created_at, updated_at, last_scan_at

project_profiles（新）每项目一行（project_id UNIQUE）
  id, project_id FK UNIQUE
  stack_json        TEXT   -- TechStack 序列化
  structure_json    TEXT   -- 目录摘要（层聚合）
  file_stats_json   TEXT   -- 类型直方图/计数
  entry_points_json TEXT
  truncated         BOOLEAN-- 扫描是否被预算截断
  scanned_at        DATETIME

project_knowledge（新）用户维护
  id, project_id FK
  kind        VARCHAR(32)  -- architecture|module|decision
  title       VARCHAR(256)
  content     TEXT         -- markdown
  metadata_json TEXT
  created_at, updated_at
  UNIQUE(project_id, kind, title)

project_git_snapshots（新）每次显式刷新写入一行，保留最近 N=10
  id, project_id FK
  branch, commit_sha, status_summary TEXT,
  commits_json TEXT  -- 最近提交列表
  captured_at DATETIME

project_scan_runs（新）审计/去重
  id, project_id FK
  started_at, finished_at, file_count, byte_count,
  truncated BOOLEAN, adapter VARCHAR(32), error TEXT
```

**自动 vs 手动的区分**：`profiles` 与 `git_snapshots`、`scan_runs` 全部是机器数据
（可覆盖/可删）；`knowledge` 是唯一用户数据表，扫描代码**根本不 import 它**——
这就是"扫描永不碰用户数据"的结构性保证。

**复用现有 SQLite**：同一 `data/ai_dev_hub.db`，同一个 `Base`，只加表不改
连接方式。`system_config` 表不动。

---

## 5. API 与接口设计

### 5.1 对外门面 `ProjectContextService`

```python
class ProjectContextService:
    def __init__(self, session_factory=None, settings=None, adapters=None): ...

    # Registry
    def register(self, path, *, name=None) -> ProjectRecord
    def list_projects(self, *, enabled_only=True) -> list[ProjectRecord]
    def get_project(self, project_id) -> ProjectRecord
    def remove_project(self, project_id, *, with_context=False) -> None

    # 探测与扫描（显式触发）
    def detect_stack(self, project_id) -> TechStack
    def scan(self, project_id) -> ScanSummary        # 写 profile + scan_run
    def refresh_git(self, project_id) -> GitSnapshot

    # Knowledge（用户数据 CRUD）
    def add_knowledge(self, project_id, kind, title, content, metadata=None) -> KnowledgeRecord
    def update_knowledge(self, project_id, entry_id, *, content=None, metadata=None) -> KnowledgeRecord
    def remove_knowledge(self, project_id, entry_id) -> None
    def list_knowledge(self, project_id, kind=None) -> list[KnowledgeRecord]

    # Context
    def build_context(self, project_id, *, sections=None, max_chars=20000) -> BuiltContext
```

设计要点：

- **所有变更方法显式**：扫描/刷新都是调用方发起，软件启动不扫描。
- 错误统一抛 `AIHubError` 子类（新增 `ProjectContextError`、`ProjectPathViolation`、
  `ScanBudgetExceeded`→ 不抛，转为 truncated 标记）。
- 返回值是 dataclass 记录（`ProjectRecord` 等），不返回 ORM 对象，避免会话生命周期
  泄漏到上层。

### 5.2 扫描预算（防失控的核心）

```python
@dataclass
class ScanBudget:
    max_files: int = 20000
    max_bytes: int = 200 * 1024 * 1024   # 累计读取量（只 stat 不读内容，此项默认不耗）
    max_depth: int = 12
    max_seconds: float = 30.0
```

- 计数器在 `os.walk` 循环内检查，每 256 个文件检查一次时间预算。
- 触发任一上限 → `truncated=True`，保留已收集数据正常返回。
- `Settings` 增加可覆盖项：`scan_max_files` 等（有默认值，不强制配置）。
- **只 stat 不读文件内容**：扫描阶段永不打开文件正文；正文采样留给后续阶段并
  单独设预算。

### 5.3 与 AI 任务中心的未来衔接

`ContextBuilder.build(...)` 的输出是自包含 `BuiltContext`，未来任务中心只需：

```python
context = service.build_context(project_id, sections=["profile","knowledge"], max_chars=...)
prompt = f"...{context.text}..."
ai_service.chat(prompt, model=...)
```

不需要新抽象：任务中心拿到的就是"纯文本 + 元信息"，无需了解扫描细节。为避免环，
`app/projects/**` **不 import** `app/ai/**`；方向永远是 ai → projects。

---

## 6. 文件修改清单

| 文件 | 动作 | 阶段 |
| --- | --- | --- |
| `app/database/models.py` | 改：新表 + Project 列 | P1.4-A |
| `app/database/database.py` | 改：`init_db(engine=None)`、导出 Base | P1.4-A |
| `app/database/__init__.py` | 改：导出 | P1.4-A |
| `app/core/exceptions.py` | 改：新增 3 个异常类 | P1.4-A |
| `app/projects/adapter_base.py` | 改：`stack()` + `TechStack` | P1.4-A |
| `app/projects/registry.py` | 改：`detect()` | P1.4-A |
| `app/projects/adapters/*.py` | 新：3 个 adapter | P1.4-B |
| `app/projects/scanner.py` | 新 | P1.4-B |
| `app/projects/git_context.py` | 新 | P1.4-B |
| `app/projects/service.py` | 新（Registry + Service） | P1.4-C |
| `app/projects/context/*.py` | 新（4 个） | P1.4-C |
| `app/projects/__init__.py` | 改：导出 | P1.4-C |
| `app/core/config.py` | 改：扫描预算配置项（带默认值） | P1.4-B |
| `tests/test_project_scanner.py` | 新 | P1.4-B |
| `tests/test_git_context.py` | 新 | P1.4-B |
| `tests/test_adapters.py` | 新 | P1.4-B |
| `tests/test_project_registry_db.py` | 新 | P1.4-C |
| `tests/test_project_service.py` | 新 | P1.4-C |
| `tests/test_context_builder.py` | 新 | P1.4-C |
| `docs/reports/P1_4_*_REPORT.md` | 新 | 各阶段 |
| `docs/development/*` | 改 | 各阶段 |

不修改：`app/ai/**`（P1.4 不动 AI 层）、UI、`scripts/`、依赖清单（scanner 用纯
标准库 `os.walk`；git 用 subprocess；无新依赖）。

---

## 7. 分阶段开发顺序

### P1.4-A：数据层与协议（先行，最小可测）

1. models 新表 + Project 迁移（`ALTER TABLE` 兼容旧库：try/except 已存在列）。
2. database.py 可注入 engine（`init_db(engine=None)`；默认行为不变）。
3. exceptions 新增。
4. `TechStack` + 协议扩展 + `AdapterRegistry.detect`。
5. 测试：建临时库、建表、注册查询、迁移幂等。
6. 报告 `P1_4_A_REPORT.md`。

### P1.4-B：探测层

1. scanner（预算 + 跳过规则）+ 测试（用 tmp_path 造假目录树，含 node_modules 等）。
2. git_context + 测试（tmp git 仓库：`git init`+commit 制造真实数据；无 git 环境
   时 skip）。
3. 三个 adapter + 测试（各类项目各造最小 fixture）。

### P1.4-C：服务层与上下文

1. service（Registry + 扫描编排 + Knowledge CRUD）。
2. context_builder + isolation + 测试。
3. 端到端测试：注册 tmp 项目 → 扫描 → 写知识 → build_context → 断言内容与隔离
   （两个项目互不掺入对方内容）。
4. 报告 + 更新 DEVELOPMENT_STATUS / CHANGELOG。

每阶段结束跑全量 pytest，确认 67 → 递增且无回归；每阶段一个独立 commit。

---

## 8. 测试方案

**数据库隔离**：所有 DB 测试用 `sqlite:///:memory:` 或 tmp_path 文件库，经
`init_db(engine)` 注入——不碰真实 `data/`。这也顺带修复现有 test_database.py 依赖
真实库的问题（该测试保持原样，不动它）。

| 模块 | 关键用例 |
| --- | --- |
| Scanner | 预算四上限各自触发→truncated；跳过目录确实未进入；深度限制；空目录；权限错误目录不崩溃 |
| Adapters | python/unity/web 各自 fixture 识别正确；互不误判（package.json 项目不被认成 unity）；identify 顺序 |
| GitContext | 真实 tmp 仓库：branch/commit/status 正确；非 git 目录全 None；git 输出中文/引号安全 |
| Registry(DB) | 唯一路径约束；重复注册抛错；enabled 过滤；remove 默认不删上下文 |
| Knowledge | CRUD；unique(kind,title)；update 不碰 updated_at 之外字段；**扫描后再写知识→重扫→知识不变** |
| Isolation | `build_context(pid_a)` 文本不含项目 B 的任何字符串；路径逃逸 `../` 被拒；符号链接逃逸被拒 |
| Builder | sections 选择生效；max_chars 截断标记；无 git 项目段落优雅省略 |
| E2E | 双项目全流程 + 隔离断言 |

Mock 原则：不联网；git 用真实临时仓库而非 mock subprocess（更真实且无网络）；
扫描用 `tmp_path` 构造树。

---

## 9. 风险控制

| 风险 | 控制 |
| --- | --- |
| SQLite 外键默认关闭 | `engine` 事件挂 `PRAGMA foreign_keys=ON`；删除仍以应用层显式级联为准 |
| 旧库迁移（已有 projects 表无新列） | 启动迁移函数幂等：`PRAGMA table_info` 检查列，缺则 `ALTER TABLE ADD COLUMN`；测试覆盖旧结构 |
| 扫描卡死/超大仓库 | 预算四维 + truncated 语义；UI 永远能看到"扫描被截断" |
| Windows 路径/大小写 | 统一 `Path.resolve()`；比较用 `os.path.normcase`；测试含中文与空格路径 |
| subprocess 超时/无 git | `timeout=10`、`FileNotFoundError→None`；非仓库不抛错 |
| 上下文跨项目泄露 | 三层隔离（§3.8）+ 专门测试用"字符串不出现"断言 |
| knowledge 被扫描覆盖 | 结构性：扫描模块不 import knowledge store；测试锁定 |
| 会话泄漏 | service 方法粒度 `session.begin()`，返回 dataclass 不返回 ORM |

---

## 10. 验收标准

1. `projects` 表具备唯一路径约束，注册/查询/启停/移除可用且被测试覆盖。
2. 扫描器在含 `node_modules`、`Library`、`.git` 的目录树上跳过它们，且四项预算
   均有测试证实截断标记。
3. python / unity / web 三类合成项目被正确识别，互不误判。
4. Git 上下文对真实临时仓库返回 branch/commit/status；非仓库返回 None 不抛错。
5. Profile（自动）与 Knowledge（手动）物理分表；重扫后 knowledge 内容逐字不变
   （有测试）。
6. `build_context(A)` 的输出不包含项目 B 的任何内容；`../` 与符号链接逃逸被拒绝。
7. `build_context` 尊重 sections 与 max_chars，超限段落有截断标记。
8. 全量测试通过且不低于 67 项基线无回归；新增测试全部离线。
9. `docs/tasks` 本设计文件、各阶段报告、CHANGELOG/STATUS 更新齐备。
10. 未修改 `app/ai/**`；未新增第三方依赖。

---

## 待用户确认的决策点

1. **C1–C4 先修**：是否按审查报告先做一个 P1.3-C 小修复提交（建议 ~40 行 + 5 测试），
   再进 P1.4-A？还是 P1.4 过程中顺带？
2. **`remove_project` 默认行为**：删项目时默认只删 `projects` 行、保留 profiles/
   knowledge（`with_context=True` 才级联）。可接受吗？
3. **git snapshot 保留策略**：每项目保留最近 10 份，更旧的自动清理。可接受吗？
4. **扫描正文读取**：P1.4 只 stat 不读文件内容（读内容放到 P1.5+ 预算内）。同意吗？
5. **Unity/Web adapter 的 fixture 深度**：是否需要真实小型 Unity 项目做集成测试，
   还是用最小合成 fixture（方案推荐后者）？
