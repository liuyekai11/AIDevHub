# P1.4-A 报告：Project Context Manager 数据层与协议

日期：2026-11-05
分支：`feature/p1.3-provider-manager`（本地，未推送）
基线提交：`9b96752c85c31576f3f6e678969fa9df6de14547`（P1.3-C/C1 提交）

---

## 1. 开发前 Git 检查结果

开发现场执行的只读检查（未执行任何 Git 写操作）：

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| 当前分支 | `git branch --show-current` | `feature/p1.3-provider-manager` |
| HEAD | `git rev-parse HEAD` | `9b96752c85c31576f3f6e678969fa9df6de14547` |
| 最近提交 | `git log -1 --oneline` | `9b96752 P1.3-C/C1 提交` |
| 工作区 | `git status --short` | 空（无未保存改动） |
| 暂存区 | `git diff --cached --stat` | 空（无遗留暂存） |
| stash | `git stash list` | `stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh`（保留，未触碰） |
| 基线测试 | `pytest -q` | 89 passed |

结论：P1.3-C/C1 已进入历史，工作区干净，未切换分支，未处理 stash。检查通过后才开始开发。

## 2. 修改和新增文件

修改：

| 文件 | 内容 |
| --- | --- |
| `app/database/models.py` | 重写。`Project` 扩展；新增 4 张子表模型；`utcnow()`；`MAX_SNAPSHOTS_PER_PROJECT = 10` |
| `app/database/database.py` | 重写。引擎工厂 `create_engine_for()`、外键 PRAGMA 连接事件、显式 `migrate()`、可注入 `init_db()` |
| `app/database/__init__.py` | 重新导出引擎、会话、迁移与全部模型 |
| `app/core/exceptions.py` | 新增 `ProjectError` / `ProjectNotFoundError` / `ProjectDataIsolationError` |
| `app/projects/adapter_base.py` | 仅更新 docstring 与 `__all__`；协议签名未变，**未新增 `stack()`** |
| `app/projects/__init__.py` | 导出 context 类型、Adapter、Repository、Service |
| `tests/test_database.py` | **按指令重写**为临时数据库测试，不再访问 `data/ai_dev_hub.db` |

新增：

| 文件 | 内容 |
| --- | --- |
| `app/projects/context.py` | 枚举、5 个冻结 dataclass、`sanitize_remote_url()` |
| `app/projects/repositories.py` | 5 个 Repository，全部按 `project_id` 隔离 |
| `app/projects/service.py` | `ProjectService`（生命周期）、`ProjectContextService`（上下文数据） |
| `tests/conftest.py` | 每用例独立 Engine / SessionFactory / Session，结束 dispose |
| `tests/test_database_migration.py` | 13 项：建表、幂等、旧库迁移、外键、注入 |
| `tests/test_project_service.py` | 19 项：注册、归档/恢复、永久删除确认保护 |
| `tests/test_project_repositories.py` | 44 项：Profile / Knowledge / Snapshot / ScanRun / 脱敏 / 隔离 |

未改动：`app/ai/` 全部、`app/config`、`app/core/logging` 等 P1.3 Provider 核心。

## 3. 数据库结构

`projects`（扩展，保留原有 `id / name / path / enabled`）：

| 列 | 类型 | 说明 |
| --- | --- | --- |
| id | INTEGER PK | |
| name | VARCHAR(256) NOT NULL | |
| path | VARCHAR(1024) NOT NULL | **不设 UNIQUE**（按最终决策） |
| enabled | BOOLEAN NOT NULL DEFAULT 1 | 仅表示"是否参与扫描/上下文"，**不是归档标志** |
| project_type | VARCHAR(32) NOT NULL DEFAULT 'unknown' | |
| created_at / updated_at | DATETIME | |
| last_scan_at | DATETIME NULL | |
| archived_at | DATETIME NULL | 非空即已归档 |

子表（均为 `project_id` 外键 → `projects.id`）：

| 表 | 关键列 | 约束 |
| --- | --- | --- |
| `project_profiles` | detected_stack / structure_summary / meta(JSON) | `project_id` **UNIQUE**，一对一 |
| `project_knowledge` | knowledge_type / title / content | 无唯一约束（同标题可重复） |
| `project_git_snapshots` | branch / commit_hash / status_summary / remote_url / captured_at | 无 |
| `project_scan_runs` | status / files_scanned / total_bytes / truncated / error_message / started_at / finished_at | 无 |

`system_config` 保持原样。Profile 是自动探测数据，Knowledge 是用户数据，两者物理分表，因此扫描/Profile 写入不可能覆盖用户记录。

## 4. 迁移实现和兼容性

`migrate(engine)` 流程：

1. `inspect(engine).get_table_names()` 判断库是否为空库或旧库。
2. 若 `projects` 已存在，用 `PRAGMA table_info(projects)` 求出缺失列，逐列 `ALTER TABLE projects ADD COLUMN ...`（带常量 DEFAULT / 可空）。
3. `UPDATE projects SET created_at=COALESCE(created_at,:now), updated_at=COALESCE(...), project_type=COALESCE(project_type,'unknown'), enabled=COALESCE(enabled,1)` 回填旧行。
4. `Base.metadata.create_all()` 只补建缺失的表，**不会改动已存在的表**。
5. 返回本次实际执行的动作列表（如 `["projects.project_type", "table project_profiles"]`）；已是最新时返回 `[]`。

特性：

- **幂等**：连续多次 `migrate()` 第二次起返回 `[]`，数据为零行变化。
- **不删库重建**：全程 `ALTER TABLE` + `CREATE TABLE IF NOT EXISTS` 语义，未出现任何 `DROP`。
- **旧库兼容**：用 P1.3 形状的 `projects(name, path, enabled)` + 数据构造旧库，迁移后行数、名称、`enabled=1` 全部保留，新列被回填。
- **外键**：`create_engine_for()` 在 `connect` 事件中执行 `PRAGMA foreign_keys=ON`，SQLAlchemy 每个连接（含连接池复用的新连接）都生效；未开启时插入孤儿 `project_knowledge` 会被拒绝。
- **生产入口兼容**：模块级 `engine` / `SessionLocal` 仍按 `settings.database_path` 创建；`init_db()` 无参调用行为不变。

## 5. 依赖注入设计

- `create_engine_for(database_path, *, echo=False) -> Engine`：唯一造引擎入口；`:memory:` 与文件路径都支持。
- `init_db(engine=None, session_factory=None)`：两者均可注入；若传入 `session_factory`，其 `bind` 必须就是该 engine，否则抛 `ValueError`（防止"迁移 A 库、写入 B 库"）。
- `ProjectService(session_factory=..., require_existing_path=True)`、`ProjectContextService(session_factory=...)`：仅依赖 sessionmaker，不读全局单例。
- Repository 构造函数只接收 `Session`，**从不**自行开事务或建会话；提交/回滚由 Service 的 `session()` 上下文管理器负责。
- 测试中两个独立 engine 互不影响（`test_init_db_accepts_injected_engine`），模块级 engine 与注入 engine 不是同一对象。

## 6. 项目生命周期规则

| 操作 | 语义 |
| --- | --- |
| `register_project(path, name=None, project_type="unknown")` | `expanduser → resolve → is_dir`，规范化路径；同路径重复注册抛 `ProjectError` 且删除已有数据（提示中含现有 id 与归档状态）。默认名称取目录名 |
| `archive_project(id)` | 写 `archived_at`，**不改 `enabled`**；幂等（重复归档保留首个时间戳）。归档是默认"删除"方式 |
| `restore_project(id)` | 清空 `archived_at` |
| `set_enabled(id, bool)` | 只影响"是否参与"，与归档互不干扰；已归档项目不会被 enabled 过滤重新显示 |
| `permanently_delete_project(id, confirm)` | 必须 `confirm == "permanently_delete"`，否则抛 `ProjectError` 且**不删除任何数据**；确认后先删 knowledge / snapshots / scan_runs / profiles，再删 project，返回各表删除计数 |

`enabled=False` 的项目默认仍出现在 `list_projects()` 中（仅 `enabled_only=True` 时过滤）；`list_projects()` 默认排除已归档，`include_archived=True` 才显示。

## 7. 项目隔离实现

- 所有子表查询/写入的 `WHERE` 都带 `project_id`（`get` / `update` / `delete` 使用 `id=... AND project_id=...` 复合条件）。
- Service 层在绝大多数方法入口用 `_require()` 校验项目存在，不存在抛 `ProjectNotFoundError`。
- 把 A 项目的记录 id 通过 B 项目的 `project_id` 去访问，会得到 `ProjectNotFoundError`，不会返回 A 的数据，也不会删改 A 的数据——`test_knowledge_isolated_between_projects`、`test_scan_run_isolated_between_projects`、`test_profile_is_isolated_between_projects` 均验证。
- `ProjectDataIsolationError` 保留为后续层（ContextBuilder 等）使用，本阶段未抛出。
- 永久删除 A 项目不影响 B 项目的任何数据（`test_archive_then_delete_keeps_other_projects`）。

## 8. Snapshot 保留规则

- 每个项目最多保留 **10** 份（`MAX_SNAPSHOTS_PER_PROJECT`）。
- `GitSnapshotRepository.create()` 写入成功后自动修剪：按 `captured_at DESC, id DESC` 取该项目全部 id，删除第 11 条及以后。
- 修剪语句为 `DELETE ... WHERE project_id = :p AND id IN (...)`，**只会**影响当前项目；其他项目各自保留自己的 10 份。
- 手动接口 `prune_old_snapshots(project_id, keep=10)` 返回删除行数；`keep < 0` 抛 `ValueError`。
- 验证：连续写 12 份剩 10 份且为最新 10 份；A 写 12 份、B 写 3 份时 B 仍是 3 份。

远程地址脱敏（`sanitize_remote_url`，位于 `app/projects/context.py`）：

| 输入 | 输出 |
| --- | --- |
| `https://user:password@example.com/org/repo.git` | `https://example.com/org/repo.git` |
| `https://ghp_token@example.com/...` | `https://example.com/...` |
| `https://example.com/org/repo.git` | 原样 |
| `git@github.com:owner/repo.git`（scp 风格） | 原样（scp 风格无凭据语义） |
| `ssh://git@example.com/owner/repo.git` | `ssh://***@example.com/owner/repo.git` |
| `None` / `""` / 空白 | `None` |
| 畸形输入（`https://@host`、`@`、`://` 等） | 不抛异常，最多退化为脱敏后的字符串 |

`GitSnapshotRepository.create()` 在**持久化前**调用脱敏，测试断言明文密码 / token 不出现在库中。

## 9. 数据库测试隔离情况

- `tests/conftest.py`：每个用例 `tmp_path` 下独立 SQLite 文件 → 独立 `Engine` → `init_db(engine)` → 独立 `sessionmaker`；用例结束 `engine.dispose()`，Session 关闭。**不做任何全局清理、不删真实库、不 mock 数据库。**
- `tests/test_database.py` 已重写：只用 `create_engine_for(tmp_path / "isolated.db")`，并断言该 engine 不是模块级 engine。
- `test_database_migration.py` 还断言：模块级 engine 的 url 与注入 engine 不同。
- 验证结果：跑完整套件前后 `data/ai_dev_hub.db` 未被测试改动（mtime 仍为 14:11，`git status` 对 `data/` 无输出）。

## 10. 全量测试真实输出

```text
.venv\Scripts\python.exe -m pytest -q
........................................................................ [ 43%]
........................................................................ [ 87%]
.....................                                                    [100%]
165 passed in 7.52s
```

| 测试文件 | 用例数 | 性质 |
| --- | --- | --- |
| test_provider_manager.py | 62 | P1.3 回归（未改动） |
| test_project_repositories.py | 44 | 新增 |
| test_project_service.py | 19 | 新增 |
| test_database_migration.py | 13 | 新增 |
| test_deepseek_provider_p12.py | 10 | 回归 |
| test_deepseek_provider_p1.py | 8 | 回归 |
| test_deepseek_provider_p13.py | 5 | 回归 |
| test_ai_provider.py | 2 | 回归 |
| test_database.py | 1 | 重写（同上用例数） |
| test_config.py | 1 | 回归 |
| **合计** | **165** | 原 89 → 165 |

未删除、未跳过、未弱化任何既有用例。过程中出现过的失败（两个测试建目录前就注册、24 个 fixture 错误）均为测试自身前置条件问题，已修正测试，未改动被测逻辑去迁就测试。

## 11. 未完成事项和风险

未做（本阶段明确不做）：

- Scanner / 文件扫描、Git 分析器（真实读取 `.git`）、技术栈探测、ContextBuilder、GUI 接入、任何 AI 调用。
- `ProjectAdapter` **未加** `stack()`——按决策留到 P1.4-B。
- `ProjectDataIsolationError` 已定义但尚无抛出点，待探测层使用。

风险与注意事项：

1. `ALTER TABLE ADD COLUMN` 只对 SQLite 验证过；将来若换库需重写迁移。
2. 旧库 `projects` 表若曾存在重复 `path`，新代码不阻止（未加 UNIQUE），仅新注册时检查重复；如需清理需人工处理。
3. 归档只写 `archived_at`，不级联任何子表；层析/清理策略留给后续阶段。
4. `enabled` 语义依赖调用方遵守"归档看 `archived_at`"，GUI 必须以 `is_archived` 为准。
5. `ssh://` 脱敏保留 `***@` 占位（保留主机与用户形态），`https://` 则整段 userinfo 删除——两种策略不同，是有意为之，已在单测中固定。

## 12. Git 状态

```text
$ git status --short
 M app/core/exceptions.py
 M app/database/__init__.py
 M app/database/database.py
 M app/database/models.py
 M app/projects/__init__.py
 M app/projects/adapter_base.py
 M tests/test_database.py
?? app/projects/context.py
?? app/projects/repositories.py
?? app/projects/service.py
?? tests/conftest.py
?? tests/test_database_migration.py
?? tests/test_project_repositories.py
?? tests/test_project_service.py

$ git branch --show-current
feature/p1.3-provider-manager

$ git rev-parse HEAD
9b96752c85c31576f3f6e678969fa9df6de14547

$ git stash list
stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh

$ git diff --check
（仅 LF→CRLF 提示，无空白错误）
```

全部 Git 写操作均未执行（未 add / commit / push / pull / merge / rebase / cherry-pick / reset / stash / checkout / switch）。暂存区为空，未切换分支，stash 原样保留。
