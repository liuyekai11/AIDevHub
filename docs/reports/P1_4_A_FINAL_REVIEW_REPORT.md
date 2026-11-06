# P1.4-A 第三轮审查小修报告

日期：2026-11-05
仓库：`D:/AItool/AI Dev Hub`
分支：`feature/p1.3-provider-manager`
基线：`9b96752c85c31576f3f6e678969fa9df6de14547`
状态：**未提交、未推送、未执行任何 Git 写操作**，等待第三轮审查确认。

---

## 1. 修改文件

| 文件 | 类型 | 变更 |
| --- | --- | --- |
| `app/database/database.py` | 修改 | `migrate()` 只读一次历史行、只算一次 path key；`find_path_conflicts()` / `_rebuild_projects()` 接收共享的 `rows` / `keys` |
| `tests/test_database_path_key.py` | 修改 | 新增 5 项测试；4 处 `_boom` 替身签名适配 `**_kwargs`（断言未改）；补 `import` 后空行 |
| `docs/reports/P1_4_A_FINAL_FIX_REPORT.md` | 修改 | 修正与代码不符的表述；明确 `MigrationRestoreError` 语义；测试数字改为重新实跑结果 |
| `docs/development/CHANGELOG.md` | 修改 | 新增第三轮修复条目 |
| `docs/development/DEVELOPMENT_STATUS.md` | 修改 | 测试统计与 P1.4-A 状态更新 |
| `docs/reports/P1_4_A_FINAL_REVIEW_REPORT.md` | 新增 | 本报告 |

未修改：P1.3 Provider Manager 任何文件、`app/core/exceptions.py`、其余业务模块、`data/ai_dev_hub.db`。

---

## 2. 路径 key 重复计算问题的修复

### 2.1 问题

修复前，`migrate()` 在需要重建时调用链为：

```text
migrate()
  └─ find_path_conflicts(connection)      → SELECT id,name,path → _legacy_path_keys(rows)   ← 第 1 次
  └─ _rebuild_projects(connection)        → SELECT id,name,path,... → _legacy_path_keys(rows) ← 第 2 次
```

同一批历史项目在一次迁移中被读两次、key 计算两次。除浪费探测（每次 `path_key_for` 都可能做文件系统 `exists()` 探测）外，还有一致性隐患：若第二次探测抛出异常，迁移会在冲突预检**已通过**之后才失败，且两次计算没有共享任何保证。

### 2.2 修复

```python
# migrate() 内，仅当 path_key 缺失时
legacy_rows = connection.execute(text(
    "SELECT id, name, path, enabled, project_type, created_at, updated_at, "
    "last_scan_at, archived_at FROM projects ORDER BY id")).fetchall()
legacy_keys = _legacy_path_keys(legacy_rows)        # ← 唯一一次计算
conflicts = find_path_conflicts(connection, rows=legacy_rows, keys=legacy_keys)
if conflicts:
    raise ProjectPathConflictError(...)
_rebuild_projects(connection, rows=legacy_rows, keys=legacy_keys)
```

- `find_path_conflicts(connection, *, rows=None, keys=None)`：传入时直接使用，不传时（独立调用方）自行读取并计算，行为与之前一致。
- `_rebuild_projects(connection, *, rows=None, keys=None)`：同上。
- 选择的关键字参数 + `None` 默认值，**没有引入缓存层**，也没有模块级状态；一次迁移的生命周期由局部变量界定。
- 读取的列是重建所需的全集，冲突检测只用其中的 `id`/`name`/`path`。

### 2.3 行为保持

| 项 | 修复后 |
| --- | --- |
| key 计算失败 | 抛 `MigrationPathKeyError`，`projects` 携带全部坏行；发生在冲突检测和重建**之前**，两者均不执行 |
| 历史冲突 | `ProjectPathConflictError` 在任何 DDL 之前抛出，`conflicts` 明细不变 |
| UNIQUE 约束 | 重建表 DDL 未改 |
| 数据迁移 | 列集合、回填、行内容、主键值均未改 |
| 幂等性 | 已有 `path_key` 时整段跳过，第二次迁移不读也不算 key |

---

## 3. 新增测试

`tests/test_database_path_key.py` 新增 5 项（29 → 34）：

| 用例 | 验证点 |
| --- | --- |
| `test_each_legacy_path_key_is_computed_once_per_migration` | 包裹 `db.path_key_for` 计数：一次迁移中每条历史路径的调用次数恰好为 1，且落库 key 与该次计算结果一致 |
| `test_conflict_check_and_rebuild_share_one_key_computation` | 替换 `_rebuild_projects` 为记录器：进入重建时 keys 已就绪（在其之前算完），整场迁移总调用数仍为「每项目 1 次」，且重建使用的 key 与 canoncial key 相同 |
| `test_key_failure_still_rolls_back_with_shared_computation` | 同步监视 `find_path_conflicts` / `_rebuild_projects`：key 失败时两者**都未执行**；列回到 `{id,name,path,enabled}`，三行数据逐列不变 |
| `test_shared_computation_reports_every_bad_row` | 共享计算下，两个坏行仍在一次异常中全部报出 |
| `test_repeat_migration_recomputes_keys_per_run` | 首次迁移 key 计算 1 次；第二次迁移返回 `[]` 且 key 计算 0 次；行数不变 |

已有覆盖保持不变：`test_historical_conflict_aborts_before_any_ddl`、`test_conflict_detail_keeps_original_paths`、`test_conflict_detection_still_works`、`test_failed_rebuild_rolls_back_every_step`、`test_migration_succeeds_again_after_a_rolled_back_attempt`、`test_path_key_failure_*`（5 项）、`test_restore_failure_*` / `test_broken_connection_is_never_reused` / `test_normal_migration_keeps_the_same_pooled_connection` / `test_migration_failure_alone_still_restores_foreign_keys`。

唯一的非新增改动：4 个既有用例中的 `_boom(connection)` 替身改为 `_boom(connection, **_kwargs)`，因为 `migrate()` 现在以关键字参数调用 `_rebuild_projects`。异常内容与全部断言未变，没有弱化。

---

## 4. 文档修正

### 4.1 `P1_4_A_FINAL_FIX_REPORT.md`

| 位置 | 原表述 | 现表述 |
| --- | --- | --- |
| §3.2 | 「`find_path_conflicts()` 与 `_rebuild_projects()` 都改为使用这批统一计算的 key」——当时代码实际是各自内部计算 | 改为「接收调用方传入的同一批 rows 与 keys（`migrate()` 内只读一次、只算一次）」，并注明这是第三轮审查后的修正 |
| §2.2 表格 | 未说明 `MigrationRestoreError` 时数据状态 | 补充：**迁移事务已经提交、数据已落盘，仅外键 pragma 恢复失败且该连接已失效** |
| §6 | 223 / 220 / 3 | 重新实跑后的 228 / 225 / 3，并注明旧数字已失效 |
| §6 分文件 | 「本次 +1」「本次 +2」 | 改为「第二轮 +1/+2」，避免与本轮混淆 |

### 4.2 `CHANGELOG.md`

新增「P1.4-A 第三轮审查修复（路径 key 只计算一次）」条目，记录代码改动、签名变化、异常行为保持与新增测试。

### 4.3 `DEVELOPMENT_STATUS.md`

测试统计 228 / 225 / 3；P1.4-A 状态更新为「完成（第三轮审查修复已提交，待复审）」。

---

## 5. 验收执行结果

### 5.1 完整 pytest

```text
$ .venv\Scripts\python.exe -m pytest -q
225 passed, 3 skipped in 7.49s
```

| 指标 | 数值 |
| --- | --- |
| collected | 228 |
| passed | 225 |
| skipped | 3 |
| failed | 0 |

跳过明细（平台条件，均写明原因）：

| 位置 | 原因 |
| --- | --- |
| `tests/test_paths.py:66` | `symlink creation not permitted on this account` |
| `tests/test_paths.py:135` | `POSIX-only semantics: verifies POSIX does NOT fold these spellings` |
| `tests/test_paths.py:151` | `POSIX-only semantics` |

### 5.2 `pytest --collect-only`

```text
$ .venv\Scripts\python.exe -m pytest -q --collect-only
228 tests collected in 0.49s
```

### 5.3 `git diff --check`

```text
exit=0
```

仅有 `LF will be replaced by CRLF` 提示（Windows 换行规范化，非错误）。

### 5.4 关键行为测试定向复跑

```text
$ pytest -q tests/test_database_path_key.py -k "restore_failure or broken_connection or pool or path_key_failure or conflict or computed_once or shared or rolls_back_with_shared or repeat_migration"
17 passed, 17 deselected in 1.02s
```

覆盖：外键恢复失败与连接失效（5）、路径 key 失败与回滚（7）、历史冲突（3）、共享计算（2）。

### 5.5 生产数据库

只读检查 `data/ai_dev_hub.db`：

| 项 | 值 | 对比上一轮 |
| --- | --- | --- |
| 大小 | 36,864 字节 | 未变 |
| MD5 | `27c39fc01bd139e18a71adc0d6364a5b` | 未变 |
| 修改时间 | 2026-11-05 14:11:48.682326 | 未变 |
| 表 | 6 张（projects / system_config / project_profiles / project_knowledge / project_git_snapshots / project_scan_runs） | 未变 |
| projects 行数 | 0 | 未变 |
| `PRAGMA foreign_key_check` | `[]` | 未变 |

### 5.6 Git 状态

| 项 | 值 |
| --- | --- |
| 分支 | `feature/p1.3-provider-manager` |
| HEAD | `9b96752c85c31576f3f6e678969fa9df6de14547`（未移动） |
| 暂存区 | 空 |
| 本轮 Git 写操作 | 无（未 commit / push / reset / checkout / stash / clean） |

---

## 6. 未解决风险与待审查说明

1. **`MigrationRestoreError` 的产品语义**：迁移数据已提交，但 `init_db` 会把它上抛到启动路径。中止启动还是警告后继续，属于产品决策，本轮未替其决定。
2. **共享参数的可选性**：`rows` / `keys` 是关键字可选参数，独立调用 `find_path_conflicts()` 时仍会自行计算。这是为了保持公开函数对既有调用方的兼容，而不是隐藏的第二次计算——迁移路径内不会走到该分支（已有测试锁定）。
3. **未触及项**：P1.4-B 未开始；GUI 未验证；`openai==1.3.0` 与 `httpx` 不兼容问题保持原状。

---

**本轮到此停止。未提交、未推送、未开始 P1.4-B。等待第三轮审查确认。**
