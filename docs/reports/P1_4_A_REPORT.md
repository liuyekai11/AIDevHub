# P1.4-A 交付报告：数据层与协议

日期：2026-11-26　分支：`feature/p1.3-provider-manager`　基线提交：`f36856c`（未提交、未推送）

本轮范围：P1.4 架构设计（`docs/tasks/P1_4_PROJECT_CONTEXT_MANAGER.md`）第一批——数据层与协议。**未开始 P1.4-B/C。**

---

## 1. 与任务书的关键差异（请先读）

任务书假设 P1.4-A 需要“从零实现”，但读代码后发现**绝大部分功能在 P1.4-B/B1–B5 已随其他轮次落地**（`DEVELOPMENT_STATUS.md` 记录 P1.4-A/B/B1–B5 均已完成）：

| 任务书要求 | 代码现状（`f36856c`） | 本轮处理 |
|---|---|---|
| `Project` 增加 `project_type/created_at/updated_at/last_scan_at` | 已存在（另有 `archived_at`、`path_key`） | 不重复添加 |
| 新增四张子表并挂 `project_id` | 已存在 | 不重复创建 |
| Profile 每项目一条 | 已存在（`project_id UNIQUE`） | 不重复 |
| Git Snapshot 每项目保留最近 10 条 | 已存在（`MAX_SNAPSHOTS_PER_PROJECT = 10`） | 不重复 |
| `path` 唯一约束 | 已有 `path_key UNIQUE`（跟随文件系统大小写行为） | 见 §3.3 |
| `init_db(engine=None)`，默认行为不变 | 已存在 | 不重复 |
| 旧版 projects 表幂等迁移 | 已存在（`_PROJECT_COLUMNS_ADDED` + `path_key` 检查-重建） | 不重复 |
| `ProjectContextError`/`ProjectPathViolation`/`ScanBudgetExceeded` | 不存在 | **本轮新增** |
| 注册顺序 `detect(path)` 返回首个 Adapter | 已有 `detect()` 返回全部栈（被多处使用） | 新增 `identify()`/`project_stack()`，保留 `detect()` 语义 |
| 设计版 `TechStack`（language/framework/…） | 已有同名 `TechStack`（多条目记录，服务/UI/测试大量使用） | 新增独立 `ProjectStack`，见 §3.2 |
| Profile/GitSnapshot/ScanRun 的设计 §4 字段 | 缺失 | **本轮新增**（模型 + 幂等迁移） |
| Knowledge 组合唯一 `(project_id, kind, title)` | **缺失**，注释明确“同标题可重复” | **本轮新增**（模型、迁移、服务/GUI 行为） |

因此本轮是**补设计缺口**，而不是重写数据层。

## 2. 新增 / 修改文件

| 文件 | 类型 | 内容 |
|---|---|---|
| `app/core/exceptions.py` | 改 | `ProjectContextError(ProjectError, ValueError)`、`ProjectPathViolation`、`ScanBudgetExceeded`、`ProjectKnowledgeConflictError`（迁移专用，带 `conflicts`）、`DuplicateProjectKnowledgeError`（服务/DB 唯一冲突） |
| `app/database/models.py` | 改 | `ProjectKnowledge` 组合唯一 `uq_project_knowledge_title`；`ProjectProfile` + `file_stats_json/entry_points_json/truncated/scanned_at`；`ProjectGitSnapshot` + `commits_json`；`ProjectScanRun` + `adapter`；`Project.path` 处注明不加 raw-path UNIQUE 的原因 |
| `app/database/database.py` | 改 | `_CHILD_COLUMNS_ADDED` 幂等加列；`find_knowledge_conflicts()`（只读）；`_rebuild_knowledge()`；`migrate()` 接入（create_all 之后执行，失败整体回滚） |
| `app/projects/adapter_base.py` | 改 | `ProjectStack` dataclass（`to_dict`/`from_dict`）+ 协议方法 `detect_stack()`；`STACK_SCHEMA_VERSION`；`__all__` 更新 |
| `app/projects/registry.py` | 改 | `identify(path)`：按注册顺序返回首个识别成功的 adapter 或 `None`；`project_stack(path)`：返回 `(adapter, ProjectStack|None)` 或 `None`；`detect()` 不变 |
| `app/projects/__init__.py` | 改 | 导出 `ProjectStack` |
| `app/projects/repositories.py` | 改 | `KnowledgeRepository.find()`；create/update 把本表唯一冲突转为 `DuplicateProjectKnowledgeError`（其它完整性错误原样抛出） |
| `app/projects/service.py` | 改 | `create_knowledge` 先查重（可读错误），DB 约束兜底并发；`update_knowledge` 改名为已存在的 (type,title) 时拒绝 |
| `app/ui/presenters.py` | 改 | 错误码 `DuplicateProjectKnowledgeError` 的中文标签与建议 |
| `app/ui/projects_page.py` | 改 | `_report()` 在存在建议时追加建议行（该建议表此前未在项目页使用） |
| `tests/test_p1_4_a_database.py` | 新增 | 17 项（§4） |
| `tests/test_p1_4_a_protocol.py` | 新增 | 18 项（§4） |
| `tests/test_project_repositories.py` | 改 | 原 `test_knowledge_allows_same_title_twice` 与设计冲突 → 改写为“同 (type,title) 被拒绝”（见 §5），新增 5 项 |
| `tests/test_projects_page_knowledge.py` | 改 | 新增 2 项 GUI 用例（重复被拒、不同类型可重复） |
| `docs/reports/P1_4_A_REPORT.md` | 改 | 覆盖此前的 P1.4-A 阶段报告（见 §1，功能已由其前后轮次落地），内容为本轮实测结果 |

**未改**：`app/ai/**`、依赖清单、`.env`、`data/`、`_probe_wire.py`、`docs/reports/_r18_reachpath_enumerator.py`、stash。未新增第三方依赖。未实现：目录扫描器、三个具体 Adapter（未新增 `detect_stack` 实现，返回 `None`）、Git Context、`ProjectContextService` 新服务、Knowledge CRUD 新服务、ContextBuilder、Isolation、GUI 新页面。

## 3. 设计文档与代码不一致处的处理

### 3.1 大多数 P1.4-A 功能已存在

按任务书“先以现有代码为基准分析，不能直接重写模块”，已存在的部分不动，只补缺口。

### 3.2 `TechStack` 命名冲突 → 新增 `ProjectStack`

设计 §3.3 的 `TechStack` 是“项目级单一判定”；代码里已有 `TechStack` 是 `detected_stack` 的**多条目**记录（`kind/name/evidence/tools/…`），被 service、context builder、UI 与数十个测试使用。重命名会破坏已验收功能，因此：

- 保留原 `TechStack` 不动；
- 新增 `ProjectStack`（`language/framework/package_manager/python_version/entry_points/confidence`，默认 `None`/`[]`/`0.0`），并在 docstring 中写明两者区别。

### 3.3 `detect` 语义冲突 → 新增 `identify` / `project_stack`

现有 `AdapterRegistry.detect(path) -> List[TechStack]`（全部 adapter、排序、容错）被 UI 与测试使用。设计要求的“按注册顺序返回第一个识别成功的 adapter”作为新方法提供：

- `identify(path) -> adapter | None`；
- `project_stack(path) -> (adapter, ProjectStack|None) | None`（adapter 没有 `detect_stack` 时第二项为 `None`；adapter 抛异常时记入 `errors` 并继续）。

两者都不因项目内容抛异常，与 `detect` 的容错语义一致。

### 3.4 `path UNIQUE` → 保持 `path_key UNIQUE`

设计 §4 要求 `path` 唯一；现有实现用 `path_key` 唯一（规范化路径，按真实文件系统大小写行为折叠）。加 raw-path UNIQUE 会与 `path_key` 规则冲突（同一目录两种大小写写法既有各自 `path` 又会映射到同一 `path_key`）。因此**不加 raw-path UNIQUE**，`path_key` 是注册唯一性规则，模型注释已说明。

### 3.5 Knowledge 的 `kind` 列名为 `knowledge_type`

设计写 `kind`，代码用 `knowledge_type`（服务、builder、UI 均读此名）。约束按设计语义加在 `(project_id, knowledge_type, title)`，命名为 `uq_project_knowledge_title`。

## 4. 测试结果（真实运行）

### 4.1 P1.4-A 专项（全部使用 `tmp_path` 临时库或内存引擎，从未打开真实库）

```
tests/test_p1_4_a_database.py   17 passed
tests/test_p1_4_a_protocol.py   18 passed
```

覆盖任务书 12 项：

1. 临时库建全部新表 — `test_fresh_database_creates_every_design_table`
2. Project 新字段（默认值、往返、ORM 全列读取） — `test_project_new_fields_default_and_round_trip`、`test_fresh_database_has_all_design_columns`、`test_project_rows_survive_orm_read_of_every_column`
3. path 唯一约束生效（`path_key`，§3.4） — `test_path_key_unique_constraint_is_enforced`
4. Knowledge 组合唯一约束生效（含旧库迁移后） — `test_knowledge_composite_unique_is_enforced`、`test_knowledge_different_type_or_project_is_allowed`、`test_legacy_knowledge_gets_composite_unique`
5. 旧库迁移成功（P1.3 全表形状 + 数据） — `test_legacy_child_tables_get_design_columns`、`test_legacy_migration_keeps_child_rows_and_foreign_keys`
6. 迁移重复执行成功、不加列 — `test_legacy_migration_is_idempotent_and_adds_nothing_twice`
7. `init_db(engine)` 用注入库 — 既有 `tests/test_database_migration.py::test_init_db_accepts_injected_engine`（未改动）；本轮新增测试全部显式注入 `create_engine_for(tmp_path/...)`
8. 默认初始化无回归 — 既有 `test_init_db_creates_all_tables`、`test_init_db_is_idempotent`
9. `ProjectStack` 字段及默认值/容错 — `test_project_stack_*`（4 项）
10. Registry 按注册顺序识别 — `test_identify_returns_first_registered_match`、`test_project_stack_pairs_adapter_with_its_verdict`
11. 无匹配返回 `None` — `test_identify_returns_none_when_nothing_matches`、`test_project_stack_returns_none_when_nothing_matches`
12. 原 Adapter 接口兼容 — `test_builtin_adapters_keep_the_original_interface`、`test_protocol_surface_is_declared`

另有：迁移冲突中止不改数据（`test_knowledge_conflict_aborts_migration_and_changes_nothing`）、人工解决后重试成功、重建失败整体回滚（含新增列）等。

### 4.2 相关既有套件

```
tests/test_p1_4_a_*.py tests/test_database_migration.py tests/test_database_path_key.py
tests/test_database.py tests/test_stack_detector.py        137 passed, 3 skipped
```

### 4.3 全量

基线（`f36856c`，P1.3-C 修复后）：**1964 passed / 25 skipped**

本轮：**2005 passed / 25 skipped**（151.16 s）

差值 **+41**，与新增用例逐项吻合：新文件 35（17 + 18）+ repository 净 +4（1 条改写被 1 条替换，另新增 5 条）+ GUI 2 = 41。**未删除、未跳过任何既有用例**；skipped 数不变。

### 4.4 冒烟复跑

`scripts/task_p1_3_models_key_smoke.py`（37 项）、`scripts/task_f4_b3_01_commands_page_smoke.py`：**0 failure**。

## 5. 行为变化（设计直接导致）

1. **同一项目内、同一类型、同一标题的知识只能有一条。** 这是设计 §4 的明确要求。原仓库中 `test_knowledge_allows_same_title_twice` 断言的正是相反行为，本轮将其改写为 `test_knowledge_rejects_a_second_same_type_and_title` 并新增跨类型/跨项目可重复、改名冲突被拒、改名为自身值可保存等用例。既有服务注释“同标题可重复”同步失效。
2. **GUI 保存重复知识**：弹窗显示“该项目已有相同类型和标题的知识条目”与建议，不写入。
3. 迁移遇到已有重复知识时**中止并列出重复组**（`ProjectKnowledgeConflictError.conflicts`，含 project_id / knowledge_type / title / 行 id），不删除、不合并、不改写；人工处理后可重新迁移成功。

## 6. 旧库兼容验证

真实库 `data/ai_dev_hub.db`（sha256 `c5ce2967…c630b`，53248 字节，mtime `13:41:26`）：

- 复制到临时目录后迁移：`['project_profiles.file_stats_json', 'project_profiles.entry_points_json', 'project_profiles.truncated', 'project_profiles.scanned_at', 'project_git_snapshots.commits_json', 'project_scan_runs.adapter', 'project_knowledge.unique']`；第二次 `[]`（幂等）；`PRAGMA foreign_key_check` 无违规；行数 4/1/1/10/8 全部保留；ORM 全列读取成功（Project/Profile/Knowledge/GitSnapshot/ScanRun）。
- 原库存在 1 条 Profile 行、无重复知识（读只读副本确认），因此下次应用启动时迁移会成功。

**是否触碰真实数据库**：否。

| 时点 | sha256 | mtime |
|---|---|---|
| 本轮开始前 | `c5ce2967…c630b` | `2026-11-26 13:41:26` |
| 全部测试 + 冒烟后 | `c5ce2967…c630b` | `2026-11-26 13:41:26`（未变） |

`data/provider_credentials.json`（周长、mtime `14:38:40`）与 `.env` 均未读取内容、未改动。

## 7. 已知问题（未处理，超出本轮范围）

| 级别 | 问题 | 说明 | 处置 |
|---|---|---|---|
| P2 | `project_knowledge` 重建后外键由 `PRAGMA foreign_key_check` 兜底 | 重建在 `migrate()` 事务内逐列复制并复检外键；失败整体回滚 | 已由测试锁定 |
| P2 | `data/provider_credentials.json` 未被 `.gitignore`（P1.3 轮发现，用户已知） | 存在被误提交风险 | 未经指示不动 |
| P3 | 三个内置 Adapter 尚未实现 `detect_stack` | 任务书明确本轮不实现；`project_stack()` 对它们返回 `(adapter, None)` | 待 P1.4-B |
| P3 | 既有隔离缺口：有测试路径刷新真实库 mtime | 上轮发现；本轮全部测试前后 mtime 均未变 | 未经指示不动 |
| — | 未在真实带屏环境人工操作 | 与既往各轮相同 | 见 §8 |

## 8. 人工验收建议

1. 启动应用（会触发真实库迁移）：项目列表、项目资料、项目知识均正常显示。
2. 项目知识页：新增一条“说明 / Domain”；再新增同样标题同样类型 → 弹窗“已有相同类型和标题”；改成“架构 / Domain” → 可保存。
3. 编辑一条知识，把标题改成另一条已有标题 → 弹窗拒绝，原数据不变。
4. 重启应用，确认数据仍在，且再次迁移不产生任何变更。

---

本轮完成，已停止，等待人工验收。未开始 P1.4-B，未 Commit、未 Push。
