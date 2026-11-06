# P1.4-A 第二轮审查问题修复报告（最终修复）

日期：2026-11-05
仓库：`D:/AItool/AI Dev Hub`
分支：`feature/p1.3-provider-manager`
基线：`9b96752c85c31576f3f6e678969fa9df6de14547`
状态：**未提交、未推送、未开始 P1.4-B**，等待第三轮独立审查。

---

## 1. 修改文件清单

| 文件 | 类型 | 变更 |
| --- | --- | --- |
| `app/database/database.py` | 修改 | P1 外键恢复失败 → 连接失效；P2 路径 key 异常 → 明确中止（移除静默回退） |
| `app/core/exceptions.py` | 修改 | 新增 `MigrationPathKeyError`、`MigrationRestoreError` |
| `tests/test_database_path_key.py` | 修改 | 新增 12 项故障注入 / 回退 / 回滚用例；历史路径改为 `tmp_path` 真实路径 |
| `tests/test_database_migration.py` | 修改 | legacy 路径改为平台无关的真实临时路径 |
| `tests/test_project_path_constraints.py` | 修改 | 新增并发连接身份验证用例；原并发用例保持不变 |
| `tests/test_paths.py` | 修改 | 平台语义说明；Windows 驱动符语义改为纯函数测试；新增 POSIX 反向守卫 |
| `docs/reports/P1_4_A_FINAL_FIX_REPORT.md` | 新增 | 本报告 |

未修改：P1.3 Provider Manager 任何文件、其余业务模块、`data/ai_dev_hub.db`。

---

## 2. P1：SQLite 外键恢复失败时的连接池污染

### 2.1 原因

原实现：

```python
finally:
    try:
        driver_connection.execute("PRAGMA foreign_keys=ON")
    except Exception:  # pragma: no cover - connection already dead
        logger.debug("could not restore PRAGMA foreign_keys=ON", exc_info=True)
```

若恢复失败，连接仍会被 `Connection.__exit__` 归还连接池。SQLite 的外键开关是**每连接**状态，`connect` 事件只在新连接建立时下发 `PRAGMA foreign_keys=ON`，复用连接不会重跑。于是该连接此后一直处于 `foreign_keys=OFF`，其后的所有使用者都会静默失去外键约束。日志级别仅为 debug，且异常被完全吞掉。

### 2.2 修复

`app/database/database.py::migrate` 的异常处理重构为三个明确分支：

| 情况 | 行为 |
| --- | --- |
| 正常完成 | 恢复 `PRAGMA foreign_keys=ON`，连接归还池中继续使用 |
| 事务内抛出异常 | 事务回滚；恢复 pragma（此时连接健康）；**原异常原样向外抛出** |
| 恢复 pragma 失败 | `logger.warning`（含堆栈，且同时记录迁移异常若存在）→ `connection.invalidate(exception=restore_error)` → 连接被关闭而不是归还池；若迁移本身也失败，**原始迁移异常不被打包、不被替换**，直接抛出；若迁移成功但恢复失败，抛 `MigrationRestoreError`（`__cause__` 为底层驱动异常），避免「静默成功」。**`MigrationRestoreError` 的含义是：迁移事务已经提交、数据已落盘，仅外键 pragma 恢复失败且该连接已失效。** |

关键实现点：

- `migration_error` 在 `except BaseException` 中捕获，`raise` 原样抛出。
- 恢复失败时先 `logging.warning`，再 `invalidate()`；`invalidate` 让 SQLAlchemy 在 checkin 时直接关闭底层连接（`_ConnectionFairy.invalidate` → `dbapi_connection = None` → `_checkin`），池中不会留下 `foreign_keys=OFF` 的连接。
- 重新从池中取连接时没有可用旧连接，会新建连接并触发 `connect` 事件，`PRAGMA foreign_keys=ON` 必然被下发——这是「新连接外键为 1」的实现依据，不是断言出来的假设。
- 不通过 ``except: pass`` 或降低日志级别规避问题。

### 2.3 故障注入测试过程

测试不 mock 业务函数，只包裹**底层 DB-API 连接的 `execute`**，且仅对恢复语句生效（`tests/test_database_path_key.py::_wrap_driver_execute`）：

```python
class _Proxy:                     # 仅转发，唯一区别是拦截一条语句
    def execute(self, statement, *args, **kwargs):
        if isinstance(statement, str) and fail_on in statement:
            raise sqlite3.OperationalError(f"injected failure for {fail_on!r}")
        return original(statement, *args, **kwargs)
    def __getattr__(self, name):
        return getattr(raw, name)
```

这样异常会真实穿过 `exec_driver_sql` → `migrate` 的 `except/finally` → `invalidate` → 连接池，而不是只验证「某个函数被调用过」。

`restore_failure_engine` fixture 先建**真实 legacy 库**（含历史行），保证迁移真的执行 ALTER / 回填 / 重建，再做注入；不注入时行为与生产一致。

新增用例：

| 用例 | 验证点 |
| --- | --- |
| `test_restore_failure_invalidates_the_connection` | 恢复失败抛出 `MigrationRestoreError`，`__cause__` 为原始 `OperationalError`；迁移本身已提交（`path_key` 存在）；下一次 checkout 拿到的不是同一底层连接 |
| `test_broken_connection_is_never_reused` | 直接观察池：`invalidate()` 后下一次 checkout 的底层连接不同，且 `PRAGMA foreign_keys == 1` |
| `test_restore_failure_does_not_mask_the_migration_exception` | 迁移异常与恢复失败同时发生；caller 收到 `RuntimeError("rebuild exploded")` 原文，`__cause__`/`__context__` 都不是 `MigrationRestoreError`；事务完全回滚（列回到 legacy 形状、行数不变）；连接仍被丢弃，下一个连接外键为 1 |
| `test_normal_migration_keeps_the_same_pooled_connection` | 正常路径：仍是同一底层连接，外键为 1（未误伤正常连接复用） |
| `test_migration_failure_alone_still_restores_foreign_keys` | 仅迁移失败、连接健康：pragma 仍恢复为 1，连接未被无谓丢弃 |

### 2.4 连接失效与池重新连接验证结果

独立端到端探测（真实池、真实失效，非测试断言）输出：

```text
=== 3) 恢复外键失败 → 连接失效 ===
WARNING app.database.database: restoring PRAGMA foreign_keys=ON after migration
        failed (OperationalError: injected restore failure); the connection
        will be discarded
raised: MigrationRestoreError -> restoring PRAGMA foreign_keys=ON after
        migration failed; the connection was discarded and must not be reused
next checkout is a different raw connection: True
fk on new connection: (1,)
```

结论：失败的旧连接不会被池再次使用；重新建立的连接外键为 1。

---

## 3. P2：迁移路径 key 异常回退

### 3.1 原因

```python
def _legacy_path_key(raw_path: str) -> str:
    try:
        return path_key_for(raw_path)
    except (OSError, ValueError):
        return normalise_project_path(str(raw_path))
```

`path_key_for` 会按真实文件系统探测是否折叠大小写；探测失败时回退到 `normalise_project_path`（**不折叠大小写**）。于是同一批历史数据里，部分行用「折叠 / 不折叠」两种规则之一生成 key，`path_key` 的唯一性含义在一个表内不一致：在同一卷上可能放过两个实质相同的路径，在另一台机器上又可能判为冲突。

另有一个未被原代码捕获的漏洞：`path_key_for` 内部可能抛出 `OSError`/`ValueError` 之外的类型（例如探测过程中的其他异常），会以原始异常穿透迁移，调用方拿不到可读的路径信息。

### 3.2 修复

- 删除静默回退。`_legacy_path_key` 在计算失败时抛出 `MigrationPathKeyError`（`from error` 保留原始原因）。
- 新增 `_legacy_path_keys(rows)`：**先扫描全部行收集所有失败行**，再一次性抛出，异常携带 `projects=[{"id", "path"}, ...]`，报告具体路径；不是遇到第一个坏行就中止。
- `find_path_conflicts()` 与 `_rebuild_projects()` 改为**接收调用方传入的同一批 rows 与 keys**（`migrate()` 内只读一次、只算一次），两者不可能再用不同规则，也不会重复计算。（第三轮审查后修正：本轮之前的实现是各自内部计算一遍，与本节原描述不符，现已落实为共享同一份计算结果。）
- 调用位置：`find_path_conflicts` 在**任何 DDL 之前**运行（`migrate` 中先于重建），`_rebuild_projects` 在创建重建表**之前**计算全部 key。因此失败时：
  - ALTER TABLE / 回填 / 重建全在同一事务，整体回滚；
  - 不写任何 `path_key`，不删除、不合并、不改写任何历史行。
- 现有历史冲突检测逻辑完全保留，改动后仍由 `test_conflict_detection_still_works` 覆盖。

### 3.3 路径异常回退测试结果

| 用例 | 结果 |
| --- | --- |
| `test_path_key_failure_aborts_migration` | 抛出 `MigrationPathKeyError`；`projects` 只列出坏行（`D:/work/bad` 的替代真实路径），不冤枉好行 |
| `test_path_key_failure_rolls_everything_back` | 列集合回到 `{id,name,path,enabled}`；三行数据逐列不变；表集合不含新表；`PRAGMA foreign_keys == 1` |
| `test_path_key_failure_never_rewrites_history` | 迁移前后用独立 sqlite3 连接比对：行完全相同；磁盘 DDL 中没有 `path_key` |
| `test_path_key_failure_reports_every_bad_row_at_once` | 两个坏行一次报全，不逐个试错 |
| `test_healthy_rows_still_migrate_after_the_bad_one_is_fixed` | 解除故障后重复迁移成功，三行 key 全部符合 `path_key_for` |
| `test_conflict_detection_still_works` | 历史冲突检测保持原行为 |

补充说明：用于「冲突」场景的用例现在会先判断该卷是否真的折叠大小写；在不折叠的卷上明确 skip 并说明原因，而不是让两个不同路径「假装冲突」。

---

## 4. 建议项：路径测试跨平台兼容性

### 4.1 问题

多个迁移测试使用字面量 `"D:/work/baby"` 之类路径。在 POSIX 上 `D:/x` **不是绝对路径**（`posixpath.isabs("D:/x") == False`），会被当作相对当前目录的普通路径。这带来两个问题：

1. 测试在 Linux/macOS 上仍然「通过」，但验证的是相对路径语义，对 Windows 语义毫无证明力；
2. `tmp_path` 之外的相对路径取决于 CWD，属于隐式环境依赖。

### 4.2 修改

- `tests/test_database_path_key.py`、`tests/test_database_migration.py`：所有 legacy 路径改为由 `tmp_path` 派生的真实绝对路径（新增本地 `make_dirs()` 辅助），断言中也不再出现 `D:` 字面量；文件内已无 `D:` 字符串。
- 冲突用例：用同一真实目录的 `swapcase()` 变体构造，并先判断该卷是否折叠大小写；不折叠则 skip 并写明原因（保留 Windows 大小写不敏感行为测试）。
- `tests/test_paths.py`：
  - 模块 docstring 写明平台策略；
  - Windows 专属用例的 skip 原因改为具体说明（「POSIX 上反斜杠不是分隔符」「POSIX 上同一字母是不同路径」）；
  - 驱动符语义改为**纯函数**测试（`ntpath.isabs / splitdrive / normcase`，不碰磁盘），仅 Windows 运行；
  - 新增 POSIX 反向守卫 `test_posix_treats_drive_letter_strings_as_relative`，钉住处「POSIX 上 `D:/x` 是相对路径」这一事实，防止未来悄悄改变。
- 符号链接用例保留，跳过原因保持明确（"symlink creation not permitted on this account"）。

---

## 5. 建议项：并发测试加强

新增 `test_concurrent_registration_uses_two_real_connections`（原有 `test_concurrent_registration_allows_exactly_one_winner` 断言原样保留，未弱化、未降低并发强度）：

- 在引擎上监听 SQLAlchemy `checkout` 事件，记录**每个线程**实际拿到的底层驱动连接（`proxy.driver_connection`）；
- 断言：两个参与者线程都在记录中出现（主线程不在，证明其未参与竞速）；
- 断言：驱动连接 id 至少 2 个——两个线程是在**两个不同连接**上竞争，UNIQUE 约束才是胜负决定因素，而非同一连接内的串行化；
- 仍保留「一个成功、一个 clean error、最终只有 1 个项目」的原断言。

### 验证结果

```text
tests/test_project_path_constraints.py  连续 5 次运行：15 passed（每次）
```

连接身份记录示例：两个线程分别拿到不同 `driver_connection`，各自独立执行「读预检」与「写 INSERT」。

---

## 6. 完整测试统计

命令：`.venv\Scripts\python.exe -m pytest -q`（第三轮修复后实跑）

> 注：以下数字为第三轮审查后**重新执行**的结果（原第二轮记录的 223/220/3 已失效）。

| 指标 | 数值 |
| --- | --- |
| **collected** | **228** |
| **passed** | **225** |
| **skipped** | **3** |
| **failed** | **0** |

跳过明细（均为平台条件，非失败规避）：

| 位置 | 原因 |
| --- | --- |
| `tests/test_paths.py:66` | `symlink creation not permitted on this account`（Windows 无管理员权限创建符号链接） |
| `tests/test_paths.py:135` | `POSIX-only semantics: verifies POSIX does NOT fold these spellings` |
| `tests/test_paths.py:151` | `POSIX-only semantics` |

分文件：

| 测试文件 | 用例 |
| --- | --- |
| test_provider_manager.py | 62 |
| test_project_repositories.py | 44 |
| test_database_path_key.py | 34（第二轮 +12，第三轮 +5） |
| test_project_service.py | 19 |
| test_project_path_constraints.py | 15（第二轮 +1） |
| test_paths.py | 14（第二轮 +2） |
| test_database_migration.py | 13 |
| test_deepseek_provider_p12.py | 10 |
| test_deepseek_provider_p1.py | 8 |
| test_deepseek_provider_p13.py | 5 |
| test_ai_provider.py | 2 |
| test_database.py | 1 |
| test_config.py | 1 |
| **合计** | **228** |

对比上一轮：209 collected / 207 passed / 2 skipped → **228 / 225 / 3**（第二轮新增 14 项，第三轮新增 5 项；跳过 +1 为新增的 POSIX 守卫用例）。

---

## 7. `git diff --check` 结果

```text
exit=0（无空白错误、无冲突标记）
```

仅有 Git 的 `LF will be replaced by CRLF` 提示（Windows 换行规范化提示，不是错误）。

---

## 8. 生产数据库完整性检查

只读方式检查 `data/ai_dev_hub.db`：

| 项 | 值 | 对比上一轮 |
| --- | --- | --- |
| 大小 | 36,864 字节 | 未变 |
| MD5 | `27c39fc01bd139e18a71adc0d6364a5b` | 未变 |
| 修改时间 | 2026-11-05 14:11:48.682 | **未变** |
| 表 | projects / system_config / project_profiles / project_knowledge / project_git_snapshots / project_scan_runs | 未变 |
| projects 列 | id, name, path, enabled, project_type, created_at, updated_at, last_scan_at, archived_at | 未变 |
| 行数 | 0 | 未变 |
| `PRAGMA foreign_key_check` | `[]`（无违规） | 一致 |

测试全部使用 `tmp_path` 下的独立 SQLite 文件（见 `tests/conftest.py`），不读写生产库。

补充：本次对「外键约束 / 迁移回滚 / 连接失效」的验证，除测试用例外另做了一次独立端到端探测：

```text
1) 正常迁移 → actions 含 projects.path_key；fk after=(1,)；fk_check=[]
2) 注入 rebuild 异常 → raised RuntimeError("boom")；
   columns after rollback = [enabled, id, name, path]；rows intact = 2；
   fk still on = (1,)
3) 恢复失败 → raised MigrationRestoreError；
   next checkout is a different raw connection: True；fk on new connection: (1,)
```

---

## 9. Git 状态

| 项 | 值 |
| --- | --- |
| 分支 | `feature/p1.3-provider-manager` |
| HEAD | `9b96752c85c31576f3f6e678969fa9df6de14547`（未移动） |
| 暂存区 | 空（未执行 `git add`） |
| 工作区 | 仅本任务相关修改，全部未提交 |
| 本次 Git 写操作 | **无**（未 reset / checkout / stash / commit / push / clean） |

---

## 10. 未解决风险与待审查说明

1. **`MigrationRestoreError` 的新失败语义**：迁移数据已提交、但连接无法恢复外键时，现在会抛异常（而不是返回 actions）。调用链 `init_db` 会把它上抛，启动阶段可能需要决定是「中止」还是「警告后继续」。本轮按任务要求不静默处理，请第三轮审查确认产品层期望。
2. **`invalidate()` 导入期行为**：恢复失败时连接已被标记失效；若 `invalidate` 自身在驱动层面抛错，SQLAlchemy 会先尝试回滚再失效。本轮未对该极端叠加场景做注入测试（需要驱动层模拟两个连续失败），列为已知空白。
3. **POSIX 上的 legacy 路径**：现有生产库若存有 `D:/...` 形式的历史路径，在非 Windows 机器上其 key 会按相对路径计算。本次只保证「规则一致、失败显式」；跨机器迁移一致性的策略需产品层定义（不属于 P1.4-A 范围）。
4. **未触及项**：P1.4-B（Scanner / Git 分析 / 技术栈 / ContextBuilder）未开始；GUI 未验证；`openai==1.3.0` 与 `httpx` 不兼容问题保持原状。

---

**本轮到此停止。未提交、未推送、未开始 P1.4-B。等待第三轮独立审查。**
