# F4-B2-A 实施报告（执行层骨架，不开放真实进程执行）

日期：2026-11-18
依据：`docs/tasks/F4_B2_DESIGN.md`（第二轮审核版）
分支：`feature/p1.3-provider-manager`（本地，未推送）

---

## 一、新增及修改文件清单

`app/projects/command_runs/` 目前整体仍是未跟踪目录（自 B1 起），交付内容如下：

| 文件 | 类型 | 行数 | 说明 |
|---|---|---|---|
| `app/projects/command_runs/identity_default.py` | 新增 | 695 | 真实系统身份检查器 `SystemIdentity`、git 配置解析与递归审计 |
| `app/projects/command_runs/launcher.py` | 新增 | 422 | 启动器接口、`Launcher`、`REAL_LAUNCH_ENABLED`、host 探测、B2-B 预留工厂 |
| `app/projects/command_runs/runner.py` | 新增 | 264 | 结果归一化（`RunOutcome`）、记录构造、稳定错误码 |
| `app/projects/command_runs/service.py` | 受控修改 | 848 | `start_run` 的 `_starting` 预留、原子状态迁移、授权快照、守卫链、`finish_run` 释放顺序 |
| `app/projects/command_runs/__init__.py` | 受控修改 | 131 | 导出 `identity_default` / `launcher` 的公开名字 |
| `tests/_runner_standin.py` | 新增 | 223 | `FakeLauncher` / `FakeHandle` / `FakeIdentity`（测试替身，不创建进程） |
| `tests/test_command_runner.py` | 新增 | 659 | 执行层 35 项测试（§5.1） |
| `tests/test_command_identity.py` | 新增 | 489 | 真实身份/配置审计 59 项测试（§5.2，1 项仅在非 Windows 有意义而跳过） |
| `tests/test_command_service.py` | 新增/必要修改 | 580 | B1 服务测试，按 B2-A 新语义做了最小调整 |

未修改（经 md5 校验，见第三节）：`models.py`、`catalog.py`、`validate.py`、`prompt.py`、`identity.py`、`exceptions.py`。

---

## 二、每个模块的实现说明

### 1. `identity_default.py` —— 真实身份检查（D3）

- **可执行文件解析**：只用目录化候选（绝对路径），从不查询 `PATH`；`WindowsApps` 别名目录一律拒绝。
- **文件身份**：`dev/inode/size/sha256`；重验时任一变化即 `STATE_CHANGED`。硬链接同 inode 视为同一个文件。
- **工作目录**：必须落在项目根内，且路径上每一级都不能是链接。
- **git 配置审计**：
  - 读取 project / global / system 三级，并递归跟随 `include` 与 `includeIf`（`includeIf` 一律按“可能生效”处理）。
  - 深度上限 `MAX_INCLUDE_DEPTH`、总数上限、环检测（visited 集）。
  - 链接判定在 `stat(follow_symlinks=False)` 上做，**先 stat 再 realpath**：Windows junction 的 realpath 可能穿透链接或抛 `OSError`，因此包含性用 `_inside`（realpath）**或** `_inside_lexical`（abspath）判定，随后 `read_one` 把该文件按 `config-is-link:` 拒绝。
  - 危险键表 `DANGEROUS_CONFIG_KEYS` + 安全值表 `SAFE_VALUES`；`protocol.*.allow` 仅 `always` 危险，`protocol.allow`（命名空间总开关）任何非空值都危险；键匹配要求点段数相同，故 `protocol.allowed` 不会误命中。
  - 任何读失败 / 无法证明都给出保守拒绝原因（`config-unreadable:` 等）。
- **`strict_identity = True`**：无法证明时返回 `STATE_UNPROVEN` + 稳定码，授权侧据此拒绝。

### 2. `launcher.py` —— 启动器接口（B2-A 不创建进程）

- `REAL_LAUNCH_ENABLED = False`；`launch_supported()` 返回缓存值 `REAL_LAUNCH_ENABLED and host_supports_launch()`，**B2-A 恒为 False**。
- `host_supports_launch()`：本机（Windows）探测结果为 `False`；探测只做能力判断，不启动任何东西。
- `Launcher.launch(...)` 在触碰任何工厂之前即抛 `LaunchUnavailable(code="command_launch_unavailable")`。
- `make_posix_factory()` 与 `_PosixProcess` 等真实进程代码仅为 B2-B 预留，**在当前构建中不可达**（`subprocess` 导入只被该工厂使用，且 `launch()` 在到达它之前返回）。
- `RawResult` / `ProcessHandle` 协议：服务层只依赖“句柄有 `wait()/cancel()/poll()`”。

### 3. `runner.py` —— 结果归一化

- 把 `RawResult` 归一为 `RunOutcome`：`RUN_DONE / RUN_TIMEOUT / RUN_CANCELLED / RUN_FAILED`，退出码保留，流被截断时打标记且只保留尾部。
- 构造 `RunRecord`（字段定义未改，见第三节 md5）；`started_at/finished_at` 来自服务传入的时间。
- 稳定错误码：`command_process_failed`、`command_launch_unavailable` 等。

### 4. `service.py` —— 受控修改（核心）

**`start_run` 单次加锁完成分类与迁移：**

1. **槽位优先**：`_running is not None or _starting is not None` → `command_busy`（拒绝但不改计划状态）。
2. **计划状态**：非 `authorized` → `_plan_state_refusal()`（已跑过 → `command_plan_already_run`，其余非法迁移 → `command_plan_invalid_transition`）。
3. **无 spec** → `command_plan_stale`。
4. **`launch_supported()` 为 False** → `command_launch_unavailable`（拒绝，计划保持可用；在守卫之前询问，使不可启动的计划先听到自己的原因）。
5. **守卫链**：`_check_spec_unchanged`（spec/请求变化）→ `_check_target_before_start`（重新验证执行前身份：可执行文件变更、未证明、git 配置危险等）。守卫失败 = 计划进入终态（`expired`/`failed`）并拒绝。
6. 以上全部在**同一临界区**内完成；`refusal` 在锁外抛出。
7. 通过则原子执行 `authorized → running`，并**同时**占用 `_starting`（记录 `time.monotonic()`）、清空 `_authorized`、换装 `cancel_event`。
8. 进程创建（launcher.launch + handle.wait）在锁外；`finally` 无论成功、异常、超时、取消都清 `_starting` 并调用 `finish_run`。

**`finish_run` 释放顺序**：在同一把锁内先 `_starting = None` / `_starting_since = None`，再 `_running = None`，然后写记录 —— 任何调用者都不可能看到“计划已结束但槽位仍被占”。

**授权快照生命周期**：
- `authorize()` 成功时：若已有旧授权，**原子地**将它置为 `expired`（`superseded`），再存放新授权与快照；同一计划重复授权不会自我过期。
- `start_run` 成功迁移时 `_authorized = None`（快照随计划离开 `authorized` 而释放）。
- 计划进入任何终态（完成/失败/取消/超时/过期）时 `_authorized` 被清空。
- 守卫拒绝时**不**删除 `pending_confirm` 计划（拒绝只发生在 `authorized` 之后；`pending_confirm` 从不被 start 触碰）。

**全局单槽**：`_running` 与 `_starting` 共同构成唯一槽位；`starting_plan()` / `starting_seconds()` 供看门狗使用（超时仅告警，不擅自改状态）。

---

## 三、B1 回归测试结果

| 文件 | 结果 | 真实退出码 |
|---|---|---|
| `tests/test_command_catalog.py` | 88 passed | 0 |
| `tests/test_command_models.py` | 26 passed | 0 |
| `tests/test_command_prompt.py` | 33 passed | 0 |
| `tests/test_command_validate.py` | 130 passed | 0 |
| `tests/test_command_service.py` | 47 passed | 0 |
| `tests/test_command_identity.py`（B2-A 新增，含 B1 授权回归） | 58 passed, 1 skipped | 0 |
| `tests/test_command_runner.py`（B2-A 新增） | 35 passed | 0 |
| **七文件合计** | **417 passed, 1 skipped** | **0** |

- B1 零修改门禁（md5 对比 `/tmp/b2_baseline_md5.txt`）：`models.py / catalog.py / validate.py / prompt.py / identity.py / exceptions.py` 以及 `test_catalog / test_validate / test_prompt / test_models` —— **全部不变**。
- `test_command_service.py` 的修改仅限 B2-A 语义必需处（未增加 skip）。
- `test_command_identity.py` 中 1 项跳过是测试自身条件（Windows 上 `test_posix_detail_does_not_apply_here` 的占位跳过），非新增。
- `test_command_runner.py::test_22` 放宽了 Windows 墙钟（`datetime.now()` ~15.6ms 粒度可能倒跳）的外层比较 ±50ms，`started_at <= finished_at` 仍为严格断言；服务侧 `_now()` 增加了单调不回退保护。

---

## 四、B2-A 新增测试结果

- `test_command_runner.py`：35 项，覆盖 §5.1-1 ~ 26（状态机与原子性、launch 失败/超时/取消/异常清理、`_starting` 预留与看门狗、快照生命周期、记录形状、环境变量）。
- `test_command_identity.py`：59 项（58 passed + 1 条件跳过），覆盖 §5.2（候选、链接、硬链接、工作目录、配置三级与 include/includeIf、深度/环、危险键）。
- **16 线程并发测试**（`test_1_sixteen_concurrent_starts_yield_one_run_and_fifteen_busy`）：连续 **15 次**运行全部通过（退出码均为 0）。
  - 说明：此前偶发的不稳定源于测试依赖 OS 线程调度（败者可能在胜者整次运行结束后才被调度，从而如实地看到 `finished` → `command_plan_already_run`），而非服务缺陷。修复方式是**确定性到达屏障**：每个线程进入 `start_run` 前计数并释放信号量，launcher 的 `on_launch` 等待 16 个到达后才放行，从而把全部 16 个调用者钉死在断言所描述的窗口内。无 sleep 轮询、无重试、无 skip、未改服务语义。
- **快照生命周期与泄漏测试**：`test_12` / `test_12b` / `test_13` / `test_13b` / `test_11` / `test_15` 全部通过；配合 `test_1`、`test_3`、`test_19` 验证任何路径下 `running_plan()` 与 `starting_plan()` 最终均为 `None`。

---

## 五、真实进程创建路径检查结果

| 检查 | 结果 |
|---|---|
| `command_runs` 内 `subprocess / Popen / posix_spawn / os.system / os.fork` | 仅出现在 `launcher.py`，且只被 `make_posix_factory()`/`_PosixProcess`（B2-B 预留）引用；`Launcher.launch()` 在到达工厂前抛出 |
| `shell=True` | 全仓库 0 处 |
| `REAL_LAUNCH_ENABLED` | `False` |
| `launch_supported()` 运行时 | `False` |
| `host_supports_launch()` 运行时（本机 Windows） | `False` |
| `Launcher().launch(...)` 直接调用 | 抛 `LaunchUnavailable`，code = `command_launch_unavailable` |
| 服务层在 `launch_supported()=False` 时的行为 | 拒绝 `command_launch_unavailable`，计划保持 `authorized`，不创建进程 |
| 测试替身 | `FakeLauncher` 只记录调用并返回脚本化结果，不创建进程 |

结论：**B2-A 构建中不存在任何可被业务代码到达的真实进程创建路径。**

---

## 六、快照生命周期测试结果

- 授权时创建快照；新授权**原子地**过期旧授权（`test_13`），同一计划重复授权不过期（`test_13b`）。
- 无法证明时拒绝授权且**保留 `pending_confirm` 计划**（`test_11`）；其后目标变为可证明即可成功授权（`test_15`）。
- 计划结束（完成/失败/取消/超时）后不保留快照（`test_12b`）。
- 启动时重新验证：执行文件被替换 → 拒绝并置 `failed`（`test_6`）；变为未证明 → 拒绝（`test_6b`）；工作目录不可证明 → 拒绝（`test_7`）；请求被篡改 → `expired`（`test_8`）；危险 git 配置 → 拒绝（`test_9` 参数化）。
- 所有路径结束后 `running_plan()`、`starting_plan()` 均为 `None`，无槽位泄漏。

---

## 七、工作区保护结果

- **未执行任何 Git 写操作**：无 commit / push / reset / clean / stash；`git diff --cached` 为空；`git reflog` 最新一条仍是 2026-11-13 的 F2 提交。
- 工作区条目数保持 **60**（与 B2-A 开始前一致，B2-A 文件位于尚未跟踪的 `command_runs/` 目录与其他未跟踪文件内）。
- `stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh` **原样保留**。
- F2 受保护文件、F4-A 已验收文件、`app/ui/**`：修改时间早于本次会话（`app/projects/file_access.py` 2026-11-16、`app/ui/main_window.py` 2026-11-17 等），未触碰。
- 生产库 `data/ai_dev_hub.db` 未使用。
- 未安装任何依赖；测试环境复用现有 `.venv`。

---

## 八、尚未解决的问题

1. **全量测试退出码 `0xC0000409`**（`STATUS_STACK_BUFFER_OVERRUN`，PowerShell 显示 `-1073740791`，Git Bash 显示 127）：全量 `pytest tests` 的结果为 **1725 passed, 20 skipped**（无失败），随后进程在 teardown 阶段快速失败。这是已登记的既有问题；本次**未**通过修改测试或增加 skip 去掩盖。专项 7 文件的真实退出码均为 0。
2. `git_analyzer.py` 等 F2 时期代码中存在与本任务无关的进程调用，属既有代码，不在 B2-A 范围内，也未改动。

---

## 九、B2-A 是否达到验收标准

| 验收项 | 结论 |
|---|---|
| `launch_supported()` 恒为 False | ✅ 已验证 |
| 不存在真实进程创建路径 | ✅ 架构与运行时双重验证 |
| Strict Identity 无法证明时拒绝授权 | ✅ `test_11` 等 |
| 拒绝时保留 `pending_confirm` | ✅ |
| 授权创建快照、执行前重新验证 | ✅ 守卫链 + 快照测试 |
| 新授权原子过期旧授权 | ✅ `test_13` |
| 全局单槽 | ✅ `test_1`、`test_5` |
| `_starting` 预留与异常清理 | ✅ `test_3`、`test_19`、`test_21` |
| 保留 B1 授权与安全边界 | ✅ md5 门禁 + 417 项全绿 |
| `RunRecord` 字段未改 | ✅ md5 门禁（`models.py`） |
| B1 专项全通过 / B2-A 新增全通过 / 退出码 0 | ✅ 逐文件退出码均为 0 |
| 16 线程并发 | ✅ 连续 15 次稳定通过 |
| 未执行 Git 写操作、未安装依赖、未增 skip | ✅ |

**结论：F4-B2-A 达到验收标准。**

按批准要求，工作在此停止，等待人工验收。**不进入 B2-B，不开放任何真实进程执行。**
