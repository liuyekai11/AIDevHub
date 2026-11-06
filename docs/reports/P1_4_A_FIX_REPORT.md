# P1.4-A 审查问题修复报告

日期：2026-11-05
分支：`feature/p1.3-provider-manager`（本地，未推送）
基线提交：`9b96752c85c31576f3f6e678969fa9df6de14547`（P1.3-C/C1 提交，与 `docs/reports/P1_4_A_REPORT.md` 一致）
审查来源：ChatGPT 对 P1.4-A 工作树代码的独立审查（5 项问题）
测试基线：修复前 165 passed（含 P1.4-A 新增测试）；修复后 **207 passed, 2 skipped**

---

## 1. 背景与审查问题

ChatGPT 审查指出 5 项问题，全部修复，无一弱化既有测试：

| # | 审查问题 | 修复章节 |
| --- | --- | --- |
| 1 | 路径唯一性仅靠应用层检查，无数据库级 UNIQUE；同一路径不同拼写（大小写、分隔符、冗余段）可重复注册；并发注册无最终防线 | §2、§4 |
| 2 | 大小写折叠不应按 OS 名称猜测，应按实际文件系统探测（Windows 折叠、Linux 按实际、macOS 探测卷）；禁止对所有系统无条件 `lower()` | §3 |
| 3 | SQLite 表重建必须全程在一个事务内，失败必须可回滚（Python 3.12 驱动会隐式提交 DDL） | §4 |
| 4 | 迁移前必须先检测历史冲突并在有冲突时中止输出明细，禁止自动删除/合并/覆盖 | §6 |
| 5 | `KnowledgeRepository.update()` 的 `content=None` 语义不明，需三态参数（未传保持 / None 清空 / 值替换），空字符串是合法值 | §7 |

另按审查意见补充：`get_profile()` 区分「项目不存在」与「无 Profile」（§7）、数据库父目录创建责任（§4）、并发注册测试（§5）。

## 2. 三项设计决策

### 决策 1：重建表 + UNIQUE 约束（用户确认）

- `projects` 表新增 `path_key VARCHAR(1024) NOT NULL` + 表级
  `CONSTRAINT uq_projects_path_key UNIQUE (path_key)`。
- 原始 `path` 字段保持原样，仅用于展示；所有唯一性判断走 `path_key`。
- SQLite 无法用 `ALTER TABLE ADD COLUMN` 加 UNIQUE，故迁移中用「建重建表 → 复制
  → 校验 → drop 原表 → rename」模式。
- 注册、查询、更新统一用 `app/core/paths.py` 的规范化函数计算键。
- 并发注册：数据库约束是最终防线，应用层检查只是快速失败路径；
  `IntegrityError` 被转换为业务异常 `DuplicateProjectPathError`。
- 大小写规则：**禁止对所有系统无条件 `lower()`**（见决策 2）。

### 决策 2：大小写行为按真实文件系统探测（用户确认）

`case_insensitive_fs()` 探测卷的真实行为而非按 OS 名称猜测：

1. 目标路径存在 → 用大小写变体拼写做 `exists()` 探测；
2. 目标不存在 → 向上找最近存在的祖先再探测；
3. 探测不到（如网络盘根）→ `os.path.normcase("Ab") != "Ab"` 作为 OS 兜底
   （Windows 兜底为折叠，POSIX 兜底为不折叠）。

Windows 为主要目标（本机验证折叠）；Linux 按实际文件系统（通常是区分）；
macOS 探测实际卷（APFS 默认区分、可配置折叠）。

### 决策 3：`_UNSET` 哨兵三态参数（用户确认）

`KnowledgeRepository.update()` 的 `knowledge_type / title / content` 三参数：

- 未传（`_UNSET`）→ 保持原值；
- 显式 `None` → 清空该列（`knowledge_type / title` 非空约束，传 `None` 报 `ValueError`）；
- 其他值 → 替换。

`_UNSET` 是模块级单例（`object()`），定义稳定可导入；参数有显式类型标注；
空字符串是合法 content 值，不是 `None` 的同义词。向后兼容：旧调用只传
`knowledge_type/title/content`，行为不变。

## 3. 修改与新增文件

| 文件 | 状态 | 内容 |
| --- | --- | --- |
| `app/core/paths.py` | 新增 | 规范化唯一入口：`normalise_project_path()`、`case_insensitive_fs()`、`path_key_for()` |
| `app/core/exceptions.py` | 修改 | 新增 `ProjectPathConflictError`（带 `conflicts` 明细列表）、`DuplicateProjectPathError` |
| `app/database/models.py` | 修改 | `Project.path_key` 列 + `uq_projects_path_key` 表级约束；`Project.make()` 计算键；`normalised_path` 属性 |
| `app/database/database.py` | 修改 | 目录创建职责、事务化 DDL（真实 `BEGIN`）、冲突检测、FK 安全重建、幂等回填 |
| `app/projects/repositories.py` | 修改 | `add()/update()` 同步 `path_key`、`IntegrityError` 转换、`get_by_path()` 走键、三态参数 |
| `app/projects/service.py` | 修改 | 注册预检查与 INSERT 事务分离、`get_profile()` 语义、`_normalize_path` 统一走 `core.paths` |
| `tests/conftest.py` | 新增 | 隔离 fixture（db_path/db_engine/session_factory/session/project_service/context_service/project_dir） |
| `tests/test_paths.py` | 新增 | 12 用例（规范化、大小写、分隔符、符号链接、家目录） |
| `tests/test_database_path_key.py` | 新增 | 18 用例（UNIQUE、迁移、冲突、回滚、回填、目录） |
| `tests/test_project_path_constraints.py` | 新增 | 14 用例（服务层唯一性、并发、三态、Profile 语义） |
| `tests/test_database_migration.py` | 修改 | 迁移测试改为与新 fixture 兼容（无弱化，原断言保留） |
| `docs/development/CHANGELOG.md` | 修改 | 追加 P1.4-A 修复条目 |
| `docs/development/DEVELOPMENT_STATUS.md` | 修改 | 测试计数表更新为 207/205/2 |
| `docs/reports/P1_4_A_FIX_REPORT.md` | 新增 | 本报告 |

P1.3 Provider Manager 业务代码（`app/providers/**`）零改动。未开始 P1.4-B。

## 4. 数据库结构与迁移变更

### Schema（`projects`）

```sql
CREATE TABLE projects (
    id INTEGER NOT NULL,
    name VARCHAR(256) NOT NULL,
    path VARCHAR(1024) NOT NULL,
    path_key VARCHAR(1024) NOT NULL,          -- 新增
    enabled BOOLEAN NOT NULL,
    project_type VARCHAR(32) NOT NULL,
    created_at DATETIME,
    updated_at DATETIME,
    last_scan_at DATETIME,
    archived_at DATETIME,
    PRIMARY KEY (id),
    CONSTRAINT uq_projects_path_key UNIQUE (path_key)   -- 新增
)
```

### 迁移流程（`migrate()`，全程一个事务）

1. **外键开关**：事务开始前在原始驱动连接上 `PRAGMA foreign_keys=OFF`，
   结束后恢复 `ON`（PRAGMA 在事务内是 no-op，故必须在事务外切换）。
   `DROP TABLE projects` 会被 SQLite 当作隐式 `DELETE FROM projects` 执行，
   外键开着时子表有数据即报错——这是修复过程中实测发现的真实缺陷（见 §11）。
2. `ALTER TABLE` 补齐缺失列（`project_type` 等 5 列）。
3. **无条件 COALESCE 回填**（与 DDL 执行解耦）：每轮迁移都跑，
   永不覆盖已有值；「DDL 没跑但回填跑了」有专门测试。
4. `path_key` 缺失时：先 `find_path_conflicts()`（只读 GROUP BY 键），
   有冲突 → `ProjectPathConflictError`（带 id/name/path 明细），**不做任何变更**；
   无冲突 → 重建表（建 `projects_rebuild` → 复制并逐行计算键 → drop → rename →
   重建非自动索引）。
5. 重建后 `PRAGMA foreign_key_check` 全库校验，有违规 → 抛错回滚。
6. `create_all` 补齐缺失子表（从不修改已存在表）。

失败任一步骤 → 整个事务回滚（ALTER TABLE 也一起回滚），可安全重试；
成功后重复执行返回 `[]`。

### 事务化 DDL 的实现（Python 3.12 坑）

Python 3.12 的 `sqlite3` 驱动会隐式提交 DDL；SQLAlchemy 的 `BEGIN (implicit)`
只是逻辑标记，**不会向驱动发任何语句**——因此 `engine.begin()` 里的 DDL
原本无法回滚。修复采用 SQLAlchemy 官方 pysqlite 配方：

```python
@event.listens_for(engine, "connect")
def _(dbapi_connection, _):
    dbapi_connection.isolation_level = None      # 关闭驱动传统事务处理

@event.listens_for(engine, "begin")
def _(connection):
    connection.exec_driver_sql("BEGIN")          # 发真实 BEGIN
```

选 `deferred BEGIN` 而非 `BEGIN IMMEDIATE`（实测验证过）：SQLAlchemy 在
begin 时无法预知读写，SQLite 也无法事务中途升级写锁；`BEGIN IMMEDIATE`
全局强推会让只读反射连接与打开的读事务死锁（5 秒 busy timeout 后报
`database is locked`）。deferred 下读事务并发无碍、迁移 DDL 照样回滚；
并发注册的语义由「预检查（只读事务）与 INSERT（写事务首语句）分离」保证
（见 §5 并发测试）。

### 目录创建职责

`create_engine_for()` 负责创建数据库文件的父目录
（`mkdir(parents=True, exist_ok=True)`），是它唯一的文件系统副作用；
不建文件本身、不迁移、不 truncate。`Settings.__init__` 的 DATA_DIR
`mkdir` 保持不变（启动时数据目录就绪）。测试覆盖：嵌套缺失目录创建、
新目录内初始化、已存在目录复用不破坏内容、`:memory:` 不落盘。

## 5. 路径规范化实现（`app/core/paths.py`）

```python
def normalise_project_path(path: str) -> str:
    # expanduser → resolve（解析符号链接）→ as_posix → 去尾分隔符
    ...

def case_insensitive_fs(path: str) -> bool:
    # 1. 路径存在 → 大小写变体 exists() 探测
    # 2. 不存在 → 最近存在祖先再探测
    # 3. 探测不到 → os.path.normcase("Ab") != "Ab" 的 OS 兜底
    ...

def path_key_for(path: str) -> str:
    # 大小写折叠卷上取小写键，否则原样
    ...
```

- 注册、`get_by_path` 查询、`Project.make()`、迁移回填全部走这三个函数，
  全系统唯一规则，无第二套规范化路径。
- 符号链接解析后同目标只算一个项目（Windows 创建符号链接需管理员，
  对应测试在无权限时跳过，本机 2 skipped 即此）。
- 放在 `app/core/` 而非 `app/projects/` 是为了打破
  `database.models → projects.paths → projects/__init__ → repositories →
  database.models` 的循环导入。

## 6. 历史冲突检测与结果

`find_path_conflicts(connection)`（只读）：逐行计算键分组，返回
`[{"path_key": ..., "projects": [{"id", "name", "path"}, ...]}]`。
迁移检测到冲突 → 抛 `ProjectPathConflictError` 中止，**不自动删除、不合并、不覆盖**，
明细含原始 `path` 拼写供人工处置。若生产库存在冲突，需另出
`P1_4_A_PATH_CONFLICTS.md`；经检查（见 §10）**生产库无冲突，无需该文档**。

**生产库只读检查结果**（`find_path_conflicts` 只读执行）：

```text
生产库: D:\AItool\AI Dev Hub\data\ai_dev_hub.db
表    : projects, project_profiles, project_knowledge,
        project_git_snapshots, project_scan_runs, system_config（6 表齐全）
projects 行数: 0
路径冲突      : []
库文件        : 36864 字节, mtime 2026-11-05 14:11:48.682（与修复前基线一致，未写入）
```

0 行项目 → 不可能有冲突 → `P1_4_A_PATH_CONFLICTS.md` 不生成（不虚构空记录）。

## 7. Repository 层修复

- `ProjectRepository.add()`：`Project.make()` 计算 `path_key`；
  `flush()` 遇 `IntegrityError` → rollback → `DuplicateProjectPathError`。
- `ProjectRepository.update()`：`path` 与 `path_key` 同步移动；
  撞约束同样转换。
- `get_by_path()`：按 `path_key` 查询，任意拼写变体都能命中。
- `KnowledgeRepository.update()`：三态参数（`_UNSET` 保持 / `None` 清空 /
  值替换）；`knowledge_type/title` 传 `None` 或空白 → `ValueError`；
  `content=""` 是合法值。
- `ProjectService.register_project()`：预检查（只读事务）与 INSERT 分离——
  避免 SQLite「先读后写」并发死锁；竞态输者收到与预检查一致的
  "already registered" 业务错误（内部是 `DuplicateProjectPathError`）。
- `ProjectContextService.get_profile()`：项目不存在 → `ProjectNotFoundError`；
  项目存在无 Profile → `None`。二者不再混同。

## 8. 新增测试清单与验证结果

### tests/test_paths.py（12）

| 用例 | 验证 |
| --- | --- |
| `test_normalise_is_absolute_with_forward_slashes` | 绝对化 + 正斜杠 |
| `test_normalise_removes_trailing_separator` | 尾分隔符折叠 |
| `test_normalise_collapses_redundant_segments` | `.` / `..` 冗余段折叠 |
| `test_normalise_resolves_symlink_to_same_target` | 符号链接归一（无权限跳过） |
| `test_normalise_expands_user_home` | `~` 展开 |
| `test_normalise_is_deterministic` | 确定性 |
| `test_case_key_folding_matches_filesystem` | 折叠行为 == 文件系统真实行为 |
| `test_windows_folding_is_case_insensitive` | Windows 三种拼写一键 |
| `test_windows_separator_forms_share_one_key` | `\` 与 `/` 等价 |
| `test_posix_keeps_distinct_case_as_distinct_keys` | POSIX 区分大小写（跳过） |
| `test_missing_path_uses_nearest_existing_ancestor` | 缺失路径祖先探测 |
| `test_key_is_built_from_normalised_form` | 键从规范化形导出 |

### tests/test_database_path_key.py（18）

| 用例 | 验证 |
| --- | --- |
| `test_fresh_database_has_unique_path_key` | 新库 UNIQUE 存在 |
| `test_unique_constraint_rejects_duplicate_insert` | 撞约束被拒 |
| `test_legacy_migration_adds_path_key_and_preserves_rows` | 旧库升级保数据 |
| `test_rebuild_preserves_primary_key_values` | 重建保 PK |
| `test_migration_repeatable_after_rebuild` | 幂等 |
| `test_historical_conflict_aborts_before_any_ddl` | 冲突中止零变更 |
| `test_conflict_detail_keeps_original_paths` | 冲突明细保留原拼写 |
| `test_clean_database_has_no_conflicts` | 无冲突即过 |
| `test_failed_rebuild_rolls_back_every_step` | **失败整体回滚（含 ALTER TABLE）** |
| `test_migration_succeeds_again_after_a_rolled_back_attempt` | 回滚后可重试 |
| `test_backfill_runs_even_without_ddl` | 回填与 DDL 解耦 |
| `test_backfill_never_overwrites_existing_values` | 回填不覆盖 |
| `test_rebuild_with_populated_children_keeps_them` | 子表有数据时 FK 安全重建 |
| `test_foreign_keys_still_enforced_after_migration` | 迁移后外键照常强制 |
| `test_create_engine_for_creates_missing_parent_directories` | 嵌套目录创建 |
| `test_init_db_works_in_a_newly_created_directory` | 新目录初始化 |
| `test_existing_directory_is_reused` | 目录复用不破坏内容 |
| `test_in_memory_engine_creates_no_files` | `:memory:` 不落盘 |

### tests/test_project_path_constraints.py（14）

| 用例 | 验证 |
| --- | --- |
| `test_same_directory_with_different_case_is_the_same_project` | 服务层大小写唯一性 |
| `test_same_directory_with_trailing_separator_is_the_same_project` | 尾分隔符唯一性 |
| `test_duplicate_error_is_raised_by_the_database_not_only_the_check` | 绕过预检查也撞约束 |
| `test_updating_a_path_onto_an_existing_one_is_rejected` | 更新路径撞约束回滚 |
| `test_concurrent_registration_allows_exactly_one_winner` | **并发注册唯一赢家**（×5 验证稳定） |
| `test_unset_keeps_every_field` | 未传保持 |
| `test_none_clears_content` | `None` 清空 |
| `test_new_string_replaces_content` | 值替换 |
| `test_empty_string_is_a_value_not_a_clear` | 空串是值 |
| `test_unset_sentinel_is_module_level_and_stable` | 哨兵稳定性 |
| `test_clearing_type_or_title_is_rejected` | 非空字段清空被拒 |
| `test_missing_project_raises_rather_than_returning_none` | 项目不存在抛错 |
| `test_existing_project_without_profile_returns_none` | 无 Profile 返回 None |
| `test_profile_is_returned_once_saved` | Profile 可读回 |

### 既有测试处理

原 165 用例**零删除、零弱化**。对本轮修复前已存在的测试文件（P1.4-A 阶段产物）：
`test_database.py` 在 P1.4-A 已改为隔离临时库（原版直接写生产库，是当初有意修复的）；
`test_database_migration.py` 断言全部保留。本轮新增用例全部在新文件
（`test_paths.py` / `test_database_path_key.py` / `test_project_path_constraints.py`），
并发注册用例 5 次重复运行验证无 flake。

## 9. 全量测试结果

```text
$ .venv/Scripts/python.exe -m pytest -q
207 passed, 2 skipped in 6.57s
```

| 测试文件 | 通过 |
| --- | --- |
| test_ai_provider.py | 2 |
| test_config.py | 1 |
| test_database.py | 1 |
| test_database_migration.py | 13 |
| test_database_path_key.py | 18 |
| test_deepseek_provider_p1.py | 8 |
| test_deepseek_provider_p12.py | 10 |
| test_deepseek_provider_p13.py | 5 |
| test_paths.py | 10（2 跳过） |
| test_project_path_constraints.py | 14 |
| test_project_repositories.py | 44 |
| test_project_service.py | 19 |
| test_provider_manager.py | 62 |
| **合计** | **209 收集 / 207 通过 / 2 跳过** |

逐文件单独运行的真实 pytest 输出：

```text
tests/test_ai_provider.py                | 2 passed
tests/test_config.py                     | 1 passed
tests/test_database.py                   | 1 passed
tests/test_database_migration.py         | 13 passed
tests/test_database_path_key.py          | 18 passed
tests/test_deepseek_provider_p1.py       | 8 passed
tests/test_deepseek_provider_p12.py      | 10 passed
tests/test_deepseek_provider_p13.py      | 5 passed
tests/test_paths.py                      | 10 passed, 2 skipped
tests/test_project_path_constraints.py   | 14 passed
tests/test_project_repositories.py       | 44 passed
tests/test_project_service.py            | 19 passed
tests/test_provider_manager.py           | 62 passed
```

合计 = 2+1+1+13+18+8+10+5+(10+2)+14+44+19+62 = **209 收集 / 207 通过 / 2 跳过**，与全量运行一致。

跳过说明：

- `test_normalise_resolves_symlink_to_same_target`：Windows 创建符号链接需管理员权限（WinError 1314），本账户无权限时跳过（跳过而非失败，符合“不为过测试绕约束”原则）。
- `test_posix_keeps_distinct_case_as_distinct_keys`：POSIX 专属用例，Windows 上按 `@pytest.mark.skipif` 跳过。

2 个跳过项在 Linux/有权限环境会实际执行。

## 10. 生产数据库完整性确认

- **路径冲突检查**（只读 `find_path_conflicts`）：`[]`，无冲突 → 无需生成 `P1_4_A_PATH_CONFLICTS.md`（不虚构空记录）。
- **未修改生产库**：检查前后 `mtime 2026-11-05 14:11:48.682`、`size 36864` 完全一致。
- **检查方式**：`create_engine_for(生产路径)` + 只读连接执行 `find_path_conflicts`，无 `migrate`/`init_db`/写语句。
- 全部测试使用 `tmp_path` 隔离文件，不会读写 `data/ai_dev_hub.db`。

## 11. 修复过程中发现并解决的新问题

1. **FK 与重建的冲突**（测试驱动发现）：旧版 P1.4-A 建的库（子表有数据、无 `path_key`）
   升级时，`DROP TABLE projects` 被当隐式 `DELETE` 执行 → `FOREIGN KEY constraint failed`。
   修复：事务外 PRAGMA 开关 + 重建后 `PRAGMA foreign_key_check`（§4）。
   已加 2 个回归用例（`test_rebuild_with_populated_children_keeps_them`、
   `test_foreign_keys_still_enforced_after_migration`）。
2. **`BEGIN IMMEDIATE` 死锁**（实测验证后放弃）：全局强推会让只读反射与打开的读事务死锁
   （`database is locked`，busy timeout 不生效）。退回 deferred `BEGIN`，
   并发语义由注册流程的事务拆分保证（§4、§5）。
3. **循环导入**：`database.models → projects.paths` 会拉起
   `projects/__init__ → repositories → database.models` 部分初始化。
   `paths.py` 放 `app/core/` 解决。
4. **并发注册的 `database is locked`**：预检查与 INSERT 同事务时两连接都先持读锁再升级写锁
   → SQLite 死锁检测立即 BUSY（不等 busy timeout）。拆为两事务后，
   写事务首语句即 INSERT，竞争者排队等锁后干净撞 UNIQUE 约束（§5 测试 ×5 验证）。

## 12. Git 状态

```text
$ git branch --show-current
feature/p1.3-provider-manager

$ git rev-parse HEAD
9b96752c85c31576f3f6e678969fa9df6de14547

$ git stash list
stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh    （保留，未触碰）

$ git diff --check
（无输出——无空白错误）

$ git status --short
 M app/core/exceptions.py
 M app/database/__init__.py
 M app/database/database.py
 M app/database/models.py
 M app/projects/__init__.py
 M app/projects/adapter_base.py
 M docs/development/CHANGELOG.md
 M docs/development/DEVELOPMENT_STATUS.md
 M tests/test_database.py
?? app/core/paths.py
?? app/projects/context.py
?? app/projects/repositories.py
?? app/projects/service.py
?? docs/reports/P1_4_A_FIX_REPORT.md
?? docs/reports/P1_4_A_REPORT.md
?? tests/conftest.py
?? tests/test_database_migration.py
?? tests/test_database_path_key.py
?? tests/test_paths.py
?? tests/test_project_path_constraints.py
?? tests/test_project_repositories.py
?? tests/test_project_service.py
```

实际未跟踪文件清单以修复完成后的 `git status --short` 为准（§12 开头命令可复现）。

未执行任何 commit / push / reset / checkout / stash 写操作。

## 未解决事项与风险

1. **符号链接测试在本机跳过**：Windows 需管理员权限。CI 应在有权限环境补跑。
2. **macOS 未实测**：大小写折叠按卷探测的实现在 macOS 上只有代码审查级确认，
   无实机验证（本机 Windows 11，POSIX 用例跳过）。
3. **deferred 事务下的读写混合约束**：先读后写同事务并发时仍可能撞 SQLite
   死锁检测（立即 BUSY，不等 busy timeout）。已由 `register_project` 的
   事务拆分规避；**后续写代码必须遵循同样的模式**（写事务首语句即写），
   这是一个持久约束，建议 P1.4-B 编码时注意。
4. **`openai==1.3.0` 与 `httpx==0.28.1` 不兼容**（遗留）：SDK 传输初始化失败走 HTTP 回退，与 P1.4-A 无关，未动。
5. **P1.4-B 未开始**：Scanner / Git 分析 / 技术栈探测 / ContextBuilder 均未实现，
   本次修复不含任何 P1.4-B 内容。

---

修复完成，等待 ChatGPT 第二轮审查。
