# F4-B2 技术设计（第一轮修订·审核版）

修订日期：2026-11-18（第二轮：按审核意见修订）
状态：**设计文档，未实施**。两轮均只写本文档；未修改任何 Python 源代码、
未修改任何测试代码、未执行 Git 写操作、未安装依赖、未运行真实命令执行测试、
未改变工作区其他文件。
前置：F4-B1 已验收（2026-11-18 人工确认）。B1 验收文件清单见 §1.1。
六项人工决策已全部确认（§0.1）；第二轮审核追加确认四项（§0.2 D1–D4），
并完成风险—测试编号对应检查（§5.5）、B1 兼容性门禁核查（§5.3）、
最终文件修改清单（§6）与 B2-A 实施范围及验收标准（§8）。

---

## 0.1 已确认的六项人工决策（2026-11-18，正式生效）

| # | 决策 | 本文落点 |
| --- | --- | --- |
| 1 | 保留三个核心模块 `identity_default.py` / `launcher.py` / `runner.py` | §2.1 |
| 2 | 授权时拍 Identity Snapshot，执行前重新验证 | §2.3、§2.4 |
| 3 | 增加 `_starting` 启动预留机制，避免长时间持有 RLock | §2.5 |
| 4 | 新授权时原子过期旧授权计划 | §2.6 |
| 5 | 保持全局单槽 + 每计划只能执行一次 | §2.7、§3 |
| 6 | Windows 无法证明文件身份及进程管理安全时，拒绝真实执行 | §2.2、§2.8 |

配套确认（随六项决策一并生效）：

| # | 配套确认 | 本文落点 |
| --- | --- | --- |
| 7 | 不默认使用 `taskkill /T /F` | §2.9 |
| 8 | 不强制 `GIT_CONFIG_NOSYSTEM=1`，但必须审查 `core.fsmonitor` 等可能调用外部程序的配置 | §2.10、§4-R4 |
| 9 | pytest 是执行项目代码的高风险操作，不能归类为只读 | §2.11、§4-R5 |
| 10 | 明确取消、超时、GUI 关闭和线程异常时的清理机制 | §2.12 |
| 11 | 保留 B1 的 `models.py` / `catalog.py` / `validate.py` / `prompt.py` 不变 | §1.1 |
| 12 | 补充 RunRecord 兼容性检查和完整测试计划 | §2.13、§5 |

### 0.2 第二轮审核追加确认（2026-11-18，正式生效）

| # | 决策 | 本文落点 |
| --- | --- | --- |
| D1 | `finish_run(started_at=…)` 签名变化获同意；**必须保留默认值**（B1 原调用方式兼容）；**不修改 `RunRecord` 已有字段定义**；增加兼容性测试 | §2.13、§5.1-21~23 |
| D2 | Strict Identity 获同意：授权时无法证明 executable 身份即拒绝授权；**拒绝时保留 draft 与明确错误信息，不得直接删除用户提案** | §2.3（修订：拒绝保留在 pending_confirm→draft 的原有提案对象上） |
| D3 | git 配置"存在但读取失败 → 保守拒绝"获同意；**审查范围必须包含 `include` / `includeIf` 配置包含关系**及其他可能触发外部程序的配置 | §2.10（修订：include/includeIf 递归审查） |
| D4 | **暂不执行 pytest sleep 真实超时冒烟**；超时逻辑先用 FakeLauncher 与 launcher 单元测试验证；Windows 真实进程终止能力未证明前必须如实标记"未验证"，不允许降低安全标准 | §5.4（修订：超时冒烟改为替身验证）、§2.9（Windows 标注） |

---

## 1. B1 遗产与 B2 边界

### 1.1 B1 已验收文件（内容不得改动）

| 文件 | B2 改动 |
| --- | --- |
| `app/projects/command_runs/models.py` | **不改**（决策 11） |
| `app/projects/command_runs/catalog.py` | **不改**（决策 11） |
| `app/projects/command_runs/validate.py` | **不改**（决策 11） |
| `app/projects/command_runs/prompt.py` | **不改**（决策 11） |
| `app/projects/command_runs/identity.py` | **不改**（接口与 `UnprovenIdentity`；B2 新增实现落在 `identity_default.py`） |
| `app/projects/command_runs/exceptions.py` | **不改** |
| `app/projects/command_runs/service.py` | **受控修改**（§2.3–2.7、§2.13、§2.15；B1 已预留："B2 performs `authorized → running` atomically here"） |
| `app/projects/command_runs/__init__.py` | **受控修改**（导出新模块，更新 docstring） |

F2 受保护文件、F4-A 已验收文件、`app/ui/**`（B3 才接 UI）全部不动。

### 1.2 B1 已固定的可复用契约

- `TRANSITIONS`：`authorized → (running, failed, expired)`、
  `running → (finished, timeout, cancelled, failed)`，其余转换拒绝。
- `CommandSpec`（executable/argv/cwd/env/timeout + `spec_hash`）；
  `RunOutcome`（status/exit_code/stdout_tail/stderr_tail/truncated/
  elapsed_ms/code/message）；`RunRecord`（plan_id/spec_hash/program/argv/
  cwd/origin/started_at/finished_at/outcome）。
- `validate.py` 在 `executable=None` 时只记 note
  `command_executable_unknown`：spec 的 executable 是**假设值**，
  不是通行证——B2 执行器必须把它当陈列用（§2.3 的 identity 复验是真正的门）。
- `identity.py` 接口：`resolve_executable(key, project_root)`、
  `inspect(executable, project_root, cwd) -> IdentityReport`
  （proven/unproven/changed + `FileIdentity(device, inode, size, sha256)`）。
- `service.finish_run`（B1）已实现 `running → 终态 + 写一条 RunRecord`，
  B2 直接使用并扩展一个可选参数（§2.13）。

---

## 2. 设计

### 2.1 模块划分（决策 1：三个核心模块）

| 模块 | 职责 | I/O |
| --- | --- | --- |
| `app/projects/command_runs/identity_default.py` | `SystemIdentity(IdentityChecker)`：候选解析、cwd 容器检查、`FileIdentity` 快照与复验、git 配置文件审查 | 只读文件系统 |
| `app/projects/command_runs/launcher.py` | **唯一的进程创建点**。`launch_supported()` 宿主探测；`launch(spec, …)`；`cancel()`；`RawResult` | 进程 |
| `app/projects/command_runs/runner.py` | `CommandRunner`：编排 identity → 启动前守卫 → launch → outcome → finish_run；`PYTEST_IS_CODE_EXECUTION` 标记 | 编排 |
| `app/projects/command_runs/service.py` | 受控修改：snapshot 拍摄与存储、`_starting`、`start_run` 真执行、旧授权原子过期、`finish_run(started_at=)`、`_raise → _refuse` | — |

设计规则不变（B1 §设计规则全部保留）：AI 只能提议六种只读 git 子命令
（同一 grammar），提议只成 `draft`，只有用户 confirm → authorize 能走向
执行；风险本地计算、只升不降、AI 上限 medium；结构化 argv，任何 shell
字符串在解析层就被拒。

### 2.2 宿主证明原则（决策 6）

与 F4-A 同一原则：**能证明才执行，不能证明就拒绝启动**。
`launcher.launch_supported()` 探测（结果缓存，进程启动时执行一次）：

1. **POSIX**：`os.posix_spawn` 存在，且 `Popen` 支持
   `start_new_session`（新进程组 → 可 `os.killpg` 整组收尸）。
2. **Windows**：需要证明两件事，任一不能证明 → `False`：
   - **可执行文件的启动身份**：按 catalog 候选**绝对路径**逐个探测
     （`os.stat` + 非 reparse；不依赖 `PATH`）；
   - **进程管理安全**：`Popen.kill()` 在持有 `Popen` 对象期间依赖进程
     句柄（PID 在句柄存续期不重用，此为 Windows 内核保证）；但子进程
     **整树终止不可证明**（`taskkill /T` 需要调用系统 `taskkill.exe`，
     决策 7 已排除；`Popen.kill()` 只杀直接子进程）。
   **结论：Windows 上 `launch_supported()` 返回 `False`**——不是
   "降级可用"，而是**拒绝真实执行**：`start_run` 返回
   `command_launch_unavailable`，计划保持 `authorized`。
   与 F4-A 的 Windows `write_unavailable` 同一失败关闭语义。

Windows 上 B2 交付的是：完整的守卫链、状态机、记录与测试（全部用替身），
外加一条如实标注"**Windows 本机未启用真实执行**"的结论。POSIX 宿主探测
通过才真正创建进程。

### 2.3 Identity Snapshot（决策 2；授权拒绝语义按审核 D2 修订）

**授权时**（`service.authorize` 内，锁内）：

```text
snapshot = identity.inspect(spec.executable, project_root=root,
                            cwd=spec.cwd)          → IdentityReport
strict_identity（见下段）且 snapshot.proven 为 False
  → 拒绝授权（PlanStateError，code=command_identity_unproven
             / command_cwd_unproven）
    **拒绝语义（D2）**：不移动、不删除、不覆盖该计划——
    1. 已 confirm 过的计划**回到 draft**（`pending_confirm → draft`
       不在 B1 的 TRANSITIONS 表内，因此实现为：保留原计划对象与
       plan_id，状态字段不动，由调用方（B3 UI）重新发起 confirm；
       更精确的落地见下方"实现注"）；
    2. 错误信息（stable code + message）完整返回给调用方与日志；
    3. 用户的提案（plan.request）原样保留在服务内，
       `open_plans()` 仍列出它，用户可修复环境（装 git、重新挂载
       项目）后重新 confirm → authorize。
    **实现注**：B1 的 TRANSITIONS 不允许 `pending_confirm → draft`，
    且 TRANSITIONS 属 `models.py`（决策 11：不改）。因此拒绝授权时
    计划**保持在 `pending_confirm`**（不移动状态），以稳定 code +
    message 说明"授权被拒绝的原因是目标身份未证明"。用户提案既未被
    删除，也未丢失（仍 open、仍可重新 authorize——身份层变为可证明
    后同一计划的再次 authorize 即可通过）。这同时保住了 B1 状态机
    的完整性与 D2 的"不得删除提案"要求。
snapshot 存入 service 侧 plan_id → snapshot 表
  （CommandPlan 是 frozen，不改动 models.py；snapshot 随
   _clear_markers 一并清理）
```

**执行前**（`start_run` 内，锁内，任何失败都不占槽；对状态的处置见 §2.4 表）：

1. `fresh = identity.inspect(现 executable, project_root, cwd)`；
2. 与授权时 snapshot 逐项比对 `device`/`inode`/`size`/`sha256`：
   任一变化 → `command_executable_changed`，计划转终态 `failed`
   （授权的对象已不存在，重试必须走新授权）；
3. cwd 容器复验失败 → `command_cwd_unproven`，同上转 `failed`；
4. `validate_request(plan.request)` 重算 `spec_hash` 与 plan 的不一致 →
   `command_plan_stale`（B1 语义，计划转 `expired`）。

**为什么授权时也要拍**：授权与执行之间必然有时间差；snapshot 把
"用户看到并同意的那份文件"固定为身份数据，执行前复验对这份身份负责，
而不是对"路径字符串"负责。

**strict 判定**（B1 兼容）：`SystemIdentity` 显式声明类属性
`strict_identity = True`；`service` 据此决定授权是否执行快照拒绝。缺省
`identity=UnprovenIdentity()`（无该属性）→ B1 行为完全不变：授权不因
unproven 拒绝、执行层由 `launch_supported()`（缺省替身返回 False）拒绝。
B1 的 324 项专项因此在 B2 代码落地后仍然全绿（§5.3）。

### 2.4 start_run 全流程（含决策 2/3/5）

```text
start_run(plan_id):
  with RLock:                                    # 第一临界区（短）
    plan = _current(plan_id)
    # —— B1 状态机不变 ——
    state == authorized → 继续
    running/finished/timeout/cancelled/failed → command_plan_already_run
    其他（draft/pending_confirm/refused/expired）→ command_plan_invalid_transition
    spec is None → command_plan_stale
    # —— B2 新增守卫（锁内；busy/stale 两种失败不动状态，其余见 §2.3）——
    if self._running is not None → command_busy          # 单槽
    if self._starting is not None → command_busy          # 启动预留
    fresh = identity.inspect(...)                        # 决策 2 复验
    与授权 snapshot 比对（§2.3 第 2/3/4 步）
    if not launcher.launch_supported() → command_launch_unavailable
      （计划保持 authorized，不改状态、不占槽）
    moved = _move(plan, STATE_RUNNING)                   # 原子转换
    self._starting = moved.plan_id                       # 启动预留（决策 3）
    self._authorized = None
  # —— 锁外：创建进程（可能数百 ms，不能持锁）——
  try:
    handle = launcher.launch(spec, cwd_abs, env, timeout)
    raw = handle.wait()                                  # 阻塞至进程结束
  except Exception:
    raw = RawResult(status=RUN_FAILED, code=command_process_failed, …)
  finally:
    with RLock:                                          # 第二临界区（短）
      self._starting = None
      finished, record = self.finish_run(plan_id, _to_outcome(raw),
                                         started_at=moved.updated_at)
  return finished, record
```

启动前守卫失败时对状态的处置汇总：

| 守卫失败 | code | 状态处置 |
| --- | --- | --- |
| 单槽被占（`_running`/`_starting`） | `command_busy` | 不变（authorized） |
| executable 身份变化 | `command_executable_changed` | → `failed`（终态） |
| cwd 复验失败 | `command_cwd_unproven` | → `failed`（终态） |
| spec_hash 不一致 | `command_plan_stale` | → `expired`（终态，B1 语义） |
| git 配置危险项 | `command_git_config_unsafe` | → `failed`（终态） |
| 宿主不可证明 | `command_launch_unavailable` | 不变（authorized） |
| 启动被取消（`_starting` 期间） | `command_start_cancelled` | → `cancelled`（终态） |

### 2.5 `_starting` 启动预留（决策 3）

问题：进程创建（fork/exec 或 CreateProcess）耗时不可控；若在 RLock 内
做，GUI 线程任何读操作（`open_plans()` 等）都会被卡住整个启动期。

方案：`authorized → running` 转换与 `_starting` 标记在**锁内原子**完成；
进程创建移到锁外。`_starting` 与 `_running` 共同占用全局单槽：

- 第二个 `start_run` 在锁内看到 `_starting is not None` → `command_busy`；
- 启动失败（`launch` 抛异常）→ `finally` 兜底 `finish_run(RUN_FAILED)`
  收敛，不留悬挂；
- GUI 读接口不受影响（锁只在状态操作时短暂持有）；
- 服务关闭时若 `_starting` 仍在：`stop_all()` 置取消事件后，启动线程的
  `finally` 仍会走 `finish_run`（结果 `cancelled` 或 `failed`），不丢；
- 兜底看门狗：`_starting` 挂起超过 `STARTING_WATCHDOG_SECONDS`（初值
  300，覆盖 pytest 全量）→ 日志告警。线程已被硬杀的极端情形无法自动恢复
  （服务对象丢弃即重建），如实记录，不做静默自愈。

### 2.6 新授权原子过期旧授权（决策 4）

`authorize()` 成功路径（锁内）：

```text
if self._authorized and self._authorized != plan.plan_id:
    old = self._plans.get(self._authorized)
    if old is not None and old.state == STATE_AUTHORIZED:
        self._move(old, STATE_EXPIRED,
                   reason="superseded by a newer authorization",
                   code=CODE_PLAN_SUPERSEDED)     # 新 code，§2.14
self._authorized = target.plan_id
```

语义：授权是**当前唯一意向**。用户新授权另一条命令，旧授权自动作废，
杜绝"旧授权还在、用户忘了它、之后又被 start"的窗口。被过期的计划撞
`TRANSITIONS[expired] == ()`：再 start 得 `command_plan_invalid_transition`。
过期是可恢复的：用户对同一 request 重新 confirm + authorize（新计划、
新 snapshot）。

### 2.7 全局单槽与每计划一次（决策 5）

- 单槽：`_running is None and _starting is None` 才允许 start（§2.4）。
- 每计划一次：状态机本身保证（`authorized` 只出现一次；进入
  `running/failed` 后 `start_run` 返回 `already_run`）。
- "重试"语义：失败/超时后要重跑必须**新建计划**（create → confirm →
  authorize，重拍 snapshot）——不提供"同一计划二次 start"。

### 2.8 Windows 失败关闭的精确语义（决策 6）

- `launch_supported()=False` 的宿主上：`start_run` 返回
  `(plan, RunOutcome(status=RUN_FAILED, code=command_launch_unavailable,
  message="真实进程执行在本宿主不可用（无法证明安全）"))`，**不改状态**，
  计划保持 `authorized`。
- 与 B1 boundary 的区分：B1 的 `command_runner_not_implemented` 意味着
  "执行器不存在"；B2 的 `command_launch_unavailable` 意味着"执行器存在
  但本宿主拒绝执行"。两个码分开；B1 的常量保留不删（B1 测试与文档
  引用它），但 start_run 不再返回它。
- `service.py` 的 B1 注释按实际情况更新（"B2 将在此原子转换"→
  "B2 已在此原子转换"），不推翻既有语义、不删除 B1 语义描述。

### 2.9 超时与终止（决策 7；Windows 标注按审核 D4）

POSIX（探测通过的宿主）：
- `Popen(start_new_session=True)`（setsid 新进程组）；
- 超时：`os.killpg(pgid, SIGKILL)` 整组收尸，随后 `wait()` 回收；
- 超时看门狗与两个读流线程并存（§2.12），先完成者胜出。

Windows（默认被 `launch_supported()` 拒绝；若未来启用）：
- 只用 `Popen.kill()`（直接子进程）；**不调用 `taskkill` / `/T` / `/F`**；
- 结果如实记录 "child processes may remain"——不宣称整树终止。
- **验证状态（D4）**：Windows 真实进程终止能力**尚未证明**，B2 报告中
  必须把该项标记为 **"未验证"**（`unverified`），不得写成"已支持"，
  也不得为此降低安全标准（`launch_supported()` 在 Windows 恒为 False）。

### 2.10 git 配置审查（决策 8；按审核 D3 修订：include/includeIf 递归）

不设 `GIT_CONFIG_NOSYSTEM=1`。审查是**文件读取**，不是命令执行
（不运行 git 来审查 git 配置——审查命令本身就是一次执行）。每次执行前
（不缓存到授权时）由 `identity_default` 解析 git 配置文件：

- **范围**：项目内 `.git/config`、全局 `~/.gitconfig`（或
  `$XDG_CONFIG_HOME/git/config`）、system 级 gitconfig（Windows
  `C:\Program Files\Git\etc\gitconfig`，POSIX `/etc/gitconfig`）。
  三处能读则读；**不存在 → 跳过**；**存在但读失败 → 保守拒绝**
  （决策 D3：无法证明 = 不安全）。
- **包含关系（D3）**：配置文件中的
  `[include] path = …` 与 `[includeIf "<条件>"] path = …` 必须**递归
  展开**后审查——被包含的文件同样要读、同样按危险键检查、同样递归其
  自身的 include（防循环：已访问路径集合去重，上限 `MAX_INCLUDE_DEPTH`
  = 10、`MAX_INCLUDE_FILES` = 32，超限即保守拒绝）。
  - `includeIf` 的条件无法在本地静态求值时（`gitdir:`
    `onbranch:` `hasconfig:`），**按"可能生效"处理**：读它指向的文件
    并审查；`gitdir:` 指向项目外路径 → 保守拒绝（`command_git_config_unsafe`）。
  - `include.path` 支持 `~/` 展开与相对路径（相对**包含者所在目录**）；
    路径中含 `..` 且逃出允许根 → 保守拒绝。
  - 被包含文件本身若是链接（符号链接/junction）→ 保守拒绝（与 F4-A
    链接族原则一致）。
- **审查键**（值非空即拒绝 `command_git_config_unsafe`）：
  `core.fsmonitor`、`core.fsmonitorHook`、`core.editor`、`core.askPass`、
  `core.sshCommand`、`core.attributesfile`、`core.hooksPath`、
  `core.pager`（值 ≠ `cat` 即拒绝）、`credential.helper`、`gpg.program`、
  `gpg.ssh.program`、`diff.external`、`difftool.*.cmd`、`merge.tool`、
  `mergetool.*.cmd`、`pager.*`、`sequence.editor`、`credential.*.helper`、
  `http.proxy`、`remote.*.proxy`、`filter.*.clean`、`filter.*.smudge`、
  `filter.*.process`、`submodule.*.update`（非 `none` 即拒绝）、
  `protocol.*.allow`（值为 `always` 即拒绝）。
- 解析走 INI 片段读取，容器校验与 file_access 同源规则；不扩大目录
  枚举（Windows 边界不变）。**读的是文件内容，不是运行 git**。

### 2.11 pytest 风险定性（决策 9）

- **pytest 运行的是项目代码本身**：conftest.py、fixture、pytest 插件、
  `tests/` 内任意 import 都会在用户机器上以用户身份执行。这是
  "执行项目代码"的高风险操作，与 git 只读子命令**不同类**，不得标注只读。
- 落实（不改 catalog，决策 11）：`runner.py` 声明常量
  `PYTEST_IS_CODE_EXECUTION = True` 与 `CODE_EXECUTION_PROGRAMS = (
  "python_pytest",)`；每个 `RunRecord`/展示层可据 `program` 键判定。
  B3 UI 必须按此展示"执行项目代码"。测试断言：pytest 计划必带该标记、
  git 计划不带（§5.1-10）。
- 执行前对 pytest 计划**同样**要求 snapshot proven（无豁免）；
  pytest 冒烟在 §5.4 单列为"高风险样本"。

### 2.12 清理机制（决策 10）：取消、超时、GUI 关闭、线程异常

| 情形 | 机制 | 终态 |
| --- | --- | --- |
| 用户取消（B3 按钮或 `runner.cancel_current()`） | `cancel_event` 置位；取消与超时共用同一看门狗循环（50 ms 步进） | `cancelled` |
| 超时 | 看门狗到时杀进程（§2.9）→ `RawResult(status=RUN_TIMEOUT)` | `timeout` |
| GUI 关闭（`stop_all()`） | `BackgroundTask._SHUTDOWN` 置位 → 与用户取消同一事件源；启动线程 `finally` 走 `finish_run` | `cancelled` |
| 启动线程抛异常 | `finally` 兜底 `finish_run(RUN_FAILED, code=command_process_failed)`（§2.4） | `failed` |
| 启动阶段（`_starting`）被取消 | `launch` 前检查取消事件；已 spawn 则立刻 kill + 收敛 | `cancelled`（`command_start_cancelled`） |
| 线程被硬杀（极端） | 无法保证；设计上把有进程在飞的窗口最小化（仅 `launch` 至 `wait` 返回之间），文档如实说明 | （不可保证） |
| 输出流超限 | 读流线程计数 > `MAX_STREAM_BYTES`（1 MiB/流）即停止读取并置 truncated；进程继续跑完或超时 | 同 outcome |
| stdout/stderr 同时读 | 两个读流线程（避免管道填满死锁） | — |
| 进程结束后资源回收 | `wait()` 后关闭管道；`RawResult` 只留尾部 `MAX_STREAM_TAIL_BYTES`（4 KiB） | — |
| `_starting` 悬挂 | 兜底看门狗日志告警（§2.5）；服务对象丢弃重建 | — |

### 2.13 RunRecord 兼容性检查（决策 12；按审核 D1 确认）

`RunRecord` 字段（models.py，**不改**——D1 明确"不修改 RunRecord 已有
字段定义"）：`plan_id / spec_hash / program / argv / cwd / origin /
started_at / finished_at / outcome`。

B1 `finish_run` 写记录时 `started_at=finished_at=_now()`（同一时刻）。
B2 改进为真实时间：`finish_run` 增加**可选**参数 `started_at=None`：

- 签名：`finish_run(self, plan_id, outcome, *, started_at=None)`；
- **缺省 `None` → 行为与 B1 完全一致**（`_now()`），B1 原调用方式
  （位置参数 `(plan_id, outcome)`）不需要任何修改即可继续工作；
- `start_run` 第二临界区传入 `moved.updated_at` 作为启动时刻。

检查点（对应测试 §5.1-21~23）：

- B2 路径的 `started_at <= finished_at` 且为真实时间；
- `spec_hash == plan.spec_hash`（授权身份链）；
- `argv == spec.argv`、`program == spec.program`、`cwd == spec.cwd`（展示
  与执行一致）；
- `outcome` 是 `RunOutcome` 实例（`RunRecord.__post_init__` 已断言）；
- `records()` 只增不减、上限 `MAX_RECORDS_KEPT`（B1 已有裁剪）；
- **D1 兼容性测试**：B1 旧签名调用（只传 `plan_id`、`outcome`）→ 记录
  字段与 B1 一致（`started_at == finished_at` 语义允许，真实时间字段
  不被破坏）；B1 已有 `test_finish_run_*` 测试**一行不改**、继续通过。

### 2.14 新增稳定错误码（落在 runner.py / service.py，不进 models.py）

| code | 含义 |
| --- | --- |
| `command_launch_unavailable` | 执行器存在但本宿主不可证明安全（Windows） |
| `command_executable_changed` | 启动前复验发现可执行文件已变化 |
| `command_cwd_unproven` | 启动前 cwd 容器复验失败 |
| `command_process_failed` | 进程启动/运行中发生异常 |
| `command_git_config_unsafe` | git 配置含可调起外部程序的项 |
| `command_plan_superseded` | 旧授权被新授权原子过期 |
| `command_start_cancelled` | 启动阶段被取消（`_starting` 期间） |

`models.REFUSAL_CODES` 不改（决策 11）；新码作为模块级常量声明在
`runner.py`，由 service 引用。B1 的 `command_runner_not_implemented` 保留
（B1 测试与文档引用），start_run 不再返回它。

### 2.15 `_raise` 与 `_authorized` 语义（B1 遗留，本轮设计内评估）

- **`_raise`**：B2 中重命名为 `_refuse`，并在过期情形真正执行
  `_move(STATE_EXPIRED)`（其余情形不改状态、只抛）。B1 测试不直接调用
  `_raise`（已 grep 验证：测试只走公共 API），重命名零影响。
- **`_authorized`**：语义定为"**当前授权意向**"（§2.6）——与
  `_running`/`_starting` 互斥的单一指针；`start_run` 成功后清空。
  B1 已验收行为（`authorize` 与 `_clear_markers`）不变，只增加 §2.6 的
  原子过期分支。

---

## 3. 并发与重复启动防护

| 场景 | 机制 | 预期结果 |
| --- | --- | --- |
| 同一计划两线程 start | 锁内状态检查 + `_starting`/`_running` 占用 | 1 成功 + 15 `command_busy`（16 线程用例） |
| 两个不同计划同时 start | 单槽（`_running` 或 `_starting` 任一非空即拒） | 后者 `command_busy` |
| launch 途中另一计划 start | `_starting` 占槽（锁内可见） | `command_busy`，无并发启动 |
| start 与 authorize 并发 | 锁内串行；authorize 时旧授权原子过期（§2.6） | 无双授权窗口 |
| start 与 cancel 并发 | cancel 只置事件；终态由 finish_run 收敛 | 唯一终态，无悬挂 running |
| 进程运行中 project 切换 | `forget_project` 只过期 open 状态计划；running 不在 open 表（B1） | 运行不受影响 |
| GUI 关闭 | `stop_all()` → 取消事件 → finish_run | `cancelled` |
| 线程池并发限制 | 启动线程一次一个（单槽保证） | — |

---

## 4. 风险清单及处理方案

| # | 风险 | 等级 | 处理方案 |
| --- | --- | --- | --- |
| R1 | Windows 无法证明启动身份/进程管理安全 | 高 | 决策 6：`launch_supported()=False` → `command_launch_unavailable`，计划保持 authorized；与 F4-A 同一失败关闭语义；B2 交付完整守卫链 + Windows 拒绝路径测试 |
| R2 | 启动期间持锁过长阻塞 GUI | 高 | 决策 3：`_starting` 预留 + 进程创建移出锁外；锁内只做状态与守卫 |
| R3 | 授权后可执行文件被替换（TOCTOU） | 高 | 决策 2：授权拍 snapshot，执行前复验 device/inode/size/sha256；不符转 `failed` |
| R4 | git 配置调起外部程序（fsmonitor 等）或经 include 绕过 | 中高 | 决策 8 + D3：执行前**读文件**审查项目/全局/system 三级配置，递归展开 `include`/`includeIf`（深度/数量上限、链接拒绝、条件是 gitdir 的按可能生效处理，§2.10）；不运行 git 审查；不设 `GIT_CONFIG_NOSYSTEM` |
| R5 | pytest 执行项目代码风险被低估 | 中高 | 决策 9：`PYTEST_IS_CODE_EXECUTION` 标记 + B3 展示"执行项目代码"；执行前同样要求 snapshot proven |
| R6 | 子进程残留（嵌套子进程） | 中 | 决策 7：不用 taskkill /T /F；POSIX killpg 整组；Windows 默认不启用执行（R1 覆盖）；记录如实标注 |
| R7 | 配置文件在审查后被改（TOCTOU） | 中 | 执行前**每次**重新读（不缓存）；窗口为"读配置→启动"之间，接受并记录 |
| R8 | 输出炸弹 | 中 | 1 MiB/流上限 + 尾部 4 KiB + truncated 标记（§2.12） |
| R9 | 环境变量泄露密钥 | 中 | 继承集剔除 `*KEY*/*TOKEN*/*SECRET*/*PASSWORD*/*PROXY*`；强制 `GIT_TERMINAL_PROMPT=0`、`GIT_PAGER=cat`；测试逐条断言 |
| R10 | RunRecord 字段/时间戳兼容 B1 | 中 | §2.13：`finish_run` 增可选 `started_at`（缺省兼容 B1）；B1 测试不改不坏 |
| R11 | B2 修改 `service.py` 破坏 B1 行为 | 中 | 受控修改清单（§6）+ B1 324 项专项全绿为门禁；`start_run` 契约变化单独评审 |
| R12 | 关闭窗口后迟到信号触 UI | 低 | 运行线程完成时若 `is_stopping()` 只写记录不 emit（沿用 BackgroundTask 规则） |
| R13 | 0xC0000409 退出异常干扰验收 | 中 | 登记项（§7.3），不作为 B2 成败依据，不掩盖不修复 |
| R14 | 硬链 git 可执行文件绕过候选检查 | 低 | snapshot 含 sha256 + device/inode；硬链不改变文件身份，复验仍成立 |
| R15 | `_starting` 泄漏（启动线程崩溃未 finally） | 中 | `finally` 兜底 + 看门狗告警（§2.5）；最坏情形服务对象重建，如实记录 |
| R16 | 误将 pytest 展示为"只读" | 中 | `PYTEST_IS_CODE_EXECUTION` 标记 + 测试断言（§5.1-10） |

---

## 5. 测试计划（全部纯本地；真实进程只在 POSIX 冒烟单列）

替身：`tests/_runner_standin.py`（`FakeLauncher`：记录参数、返回预设
`RawResult`、可模拟超时/启动失败/取消、`launch_supported` 可注入；
`FakeIdentity`：可预设 proven/unproven/changed 三态与 git 配置内容）。
真实进程仅 §5.4 POSIX 冒烟。

### 5.1 service / runner 专项（`tests/test_command_runner.py`，约 40 项）

**状态机与原子性**
1. authorized → running 与 `_starting` 占槽同锁：并发 16 线程 start 同一计划 → 1 成功 + 15 `command_busy`。
2. 成功路径（FakeLauncher 返回 done）→ 终态 finished + 一条 RunRecord。
3. 启动失败（FakeLauncher 抛异常）→ `failed` + `command_process_failed`，`_starting` 清空，无悬挂。
4. `launch_supported()=False` → `command_launch_unavailable`，状态不变 authorized，`_starting`/`_running` 均 None。
5. 两个不同计划连续 start → 第二个 `command_busy`。

**启动前守卫**
6. snapshot 复验：executable changed → `command_executable_changed`，终态 failed。
7. cwd 复验失败 → `command_cwd_unproven`，终态 failed。
8. spec_hash 不一致（request 被改）→ `command_plan_stale`，终态 expired。
9. git 配置含 `core.fsmonitor`（项目 / 全局 / system 任一处）→ `command_git_config_unsafe`；配置为空或 `core.pager=cat` → 放行；配置文件存在但读失败 → 保守拒绝。
10. pytest 计划携带 `PYTEST_IS_CODE_EXECUTION` 标记；git 计划不携带。

**授权快照**
11. strict identity 下 authorize 时 proven=False → 拒绝授权，**计划保留**（不删除、不移动、仍 open、仍可再次 authorize），错误携带 stable code（D2）。
12. authorize 成功后 snapshot 已存储；`edit_args`/expire 后 snapshot 表清理（无泄漏）。
13. 新授权原子过期旧授权 → 旧计划 expired + `command_plan_superseded`；旧计划再 start → `command_plan_invalid_transition`。
14. 缺省 `UnprovenIdentity`（非 strict）→ authorize 不做快照拒绝，B1 行为不变（兼容性）。
15. **D2 复查**：授权被拒后再把身份变为可证明（FakeIdentity 切换），同一计划直接 re-authorize 成功——提案从未丢失。

**清理机制（决策 10）**
16. 运行中 cancel → 终态 cancelled + 记录。
17. 超时（FakeLauncher 模拟）→ timeout + `elapsed_ms` 记录。
18. GUI 关闭（`stop_all()`）→ cancelled（FakeLauncher 观察到取消事件）。
19. 启动线程异常 → `finally` 兜底 failed。
20. 输出超限 → truncated=True + 只留尾部 4 KiB。
21. `_starting` 期间取消 → `command_start_cancelled`；`_starting` 看门狗告警路径（注入超时）。

**RunRecord 兼容（决策 12 / D1）**
22. B2 路径的 started_at/finished_at 为真实时间且 started <= finished。
23. spec_hash/argv/program/cwd 与 spec 一致。
24. B1 旧签名调用（只传 `plan_id, outcome`，不传 `started_at`）→ 行为同 B1；`RunRecord` 字段集合未变（D1 断言）。

**环境构造**
25. 构造环境无 `*KEY*/*TOKEN*/*SECRET*/*PASSWORD*/*PROXY*` 名。
26. 含强制项 `GIT_TERMINAL_PROMPT=0`、`GIT_PAGER=cat`、`NO_COLOR=1`；无 `GIT_DIR`/`GIT_WORK_TREE`/`PYTHONPATH`/`LD_PRELOAD`。

### 5.2 identity_default 专项（`tests/test_command_identity.py`，约 20 项）
候选顺序与存在性；绝对路径优先；`WindowsApps` 拒绝；cwd 链接拒绝（无建链权限跳过）；device/inode/size/sha256 稳定性；替换文件 → changed；不存在的目录 → unproven；git 配置三级解析（项目 / 全局 / system）、大小写、多值键（`[core] fsmonitor`）、危险键清单逐项、`core.pager=cat` 例外；**include/includeIf 专项（D3）**：单层 include、嵌套 include、循环 include（去重不无限递归）、深度超限拒绝、`includeIf gitdir:` 指向项目外拒绝、被包含文件为链接拒绝、被包含文件读失败保守拒绝。

### 5.3 回归与架构断言
- B1 专项 324 项全绿（`catalog`/`validate`/`prompt`/`models` 专项一行不改）。
- `test_command_service.py`：B1 的 4 个 start_run 测试改写为新契约（返回 `(plan, RunRecord)` 或抛 PlanStateError）；其余不改。
- 架构断言：`launcher.py` 之外无 `subprocess`/`os.posix_spawn`；全仓 `shell=True` 零出现；`start_run` 真实调用点唯一（service 内部）+ 替身测试除外；`runner.py`/`identity_default.py` 无文件写入语义。
- 回归基线：全量 1632 passed / 19 skipped（退出码 3221226505，登记项），专项 exit 0。

### 5.3.1 B1 兼容性门禁核查（本轮）

| B1 文件 | 门禁 | 核查方式 | 结论 |
| --- | --- | --- | --- |
| `models.py` | 零改动 | 实施后 `git diff` 无该文件（未跟踪，用 mtime + 内容快照比对） | 设计保证 |
| `catalog.py` / `validate.py` / `prompt.py` | 零改动 | 同上 | 设计保证 |
| `identity.py` 接口 | 零改动 | 同上 | 设计保证 |
| `service.py` | 仅受控修改 | 差异点清单：`start_run`、`authorize`（旧授权过期 + strict 快照）、`finish_run(started_at=)`、`_raise→_refuse`、新增 `_starting`/snapshot 表/`_clear_markers` 清理 | 设计列明 |
| `start_run` 契约 | 旧契约返回 `(plan, RunOutcome)`；新契约返回 `(finished_plan, RunRecord)` 或抛 PlanStateError | `test_command_service.py` 仅 4 项改写；旧契约测试删除/改写逐项列出 | 设计列明 |
| `finish_run` 旧调用 | 位置参数 `(plan_id, outcome)` 必须继续可用 | D1 测试 §5.1-24 + B1 既有 `test_finish_run_*` 不改 | 设计保证 |
| B1 专项 324 项 | 全绿 | 门禁：少于 324 项通过即 B2 不通过 | 设计保证 |

### 5.3.2 风险—测试编号对应检查（本轮）

| 风险 | 覆盖测试 |
| --- | --- |
| R1 Windows 不可证明 | §5.1-4、§5.4-5 |
| R2 启动期持锁 | §5.1-1、§5.1-5、§5.1-21 |
| R3 可执行文件被替换 | §5.1-6、§5.1-12、§5.2 identity 身份测试 |
| R4 git 配置/ include | §5.1-9、§5.2 include 专项 |
| R5 pytest 高风险管理 | §5.1-10、§5.1-11 |
| R6 子进程残留 | §5.1-16、§5.1-17（POSIX 路径）、§5.4 标注（D4：Windows "未验证"） |
| R7 配置审查 TOCTOU | §5.1-9（每次执行前重读）、§5.2 |
| R8 输出炸弹 | §5.1-20 |
| R9 环境泄密 | §5.1-25、§5.1-26 |
| R10 RunRecord 兼容 | §5.1-22~24 |
| R11 service 改动破坏 B1 | §5.3、§5.3.1 |
| R12 迟到信号 | §5.1-18 |
| R13 0xC0000409 | 登记项 §7.3（非测试覆盖，单独报告） |
| R14 硬链绕过 | §5.2 身份稳定性测试（device/inode 不因硬链改变） |
| R15 `_starting` 泄漏 | §5.1-21（看门狗） |
| R16 pytest 标注 | §5.1-10 |

检查结论：R1–R16 全部有对应测试或明确的"登记项"标注；测试编号不做跳号
（§5.1 连续 1–26），与 §2.4 守卫表、§4 风险表逐项对齐。

### 5.4 真机冒烟（单列；POSIX 宿主探测通过才执行，Windows 只做拒绝路径复核）
1. `git --version`：核对 argv[0] 与授权 identity 一致、exit 0、stdout 有界。
2. 临时项目内 `git status --short`。
3. **超时（D4 修订）**：**不执行** pytest sleep 真实超时冒烟。超时逻辑由
   FakeLauncher 单元测试（§5.1-17）与 `launcher.py` 的单元测试
   （假进程对象注入 `Popen`，验证看门狗调用 kill / killpg 的顺序与
   `RawResult(timeout)` 形状）验证。B2 报告中"真实超时终止"一栏标记为
   **未验证**（`unverified`）。
4. pytest 计划一次（高风险样本，§2.11）。
5. Windows 宿主：`launch_supported()=False` → `command_launch_unavailable`，
   断言**零进程创建**（FakeLauncher 未被调用的断言 + 真机复核）。
   报告中"Windows 真实进程终止"一栏标记为 **未验证**（D4）。

---

## 6. 最终文件修改清单（B2-A + B2-B 全景）

| # | 类型 | 文件 | 说明 | 风险 |
| --- | --- | --- | --- | --- |
| 1 | **新增** | `app/projects/command_runs/identity_default.py` | `SystemIdentity`（snapshot、复验、git 配置三级 + include 递归审查） | 中 |
| 2 | **新增** | `app/projects/command_runs/launcher.py` | 唯一进程创建点；`launch_supported()`；`RawResult`；cancel；读流/看门狗线程 | 高 |
| 3 | **新增** | `app/projects/command_runs/runner.py` | 编排守卫链；`PYTEST_IS_CODE_EXECUTION`；新错误码常量；环境构造 | 中 |
| 4 | **受控修改** | `app/projects/command_runs/service.py` | `start_run` 真执行；snapshot 表；`_starting`；授权原子过期；`finish_run(started_at=)`；`_raise → _refuse` | 中高 |
| 5 | **受控修改** | `app/projects/command_runs/__init__.py` | 导出新模块与常量；docstring | 低 |
| 6 | **受控修改** | `tests/test_command_service.py` | 仅 4 个 start_run 测试改新契约；其余一行不改 | 中 |
| 7 | **新增** | `tests/test_command_runner.py` | §5.1 的 26 项 | 低 |
| 8 | **新增** | `tests/test_command_identity.py` | §5.2 的约 20 项（含 include 专项） | 低 |
| 9 | **新增** | `tests/_runner_standin.py` | `FakeLauncher` / `FakeIdentity` 替身 | 低 |
| 10 | **文档（B2 结束后）** | `docs/reports/F4_B2_REPORT.md` | 实施记录、探测结论、冒烟数据、"未验证"项 | — |

**明确不动**：`models.py`、`catalog.py`、`validate.py`、`prompt.py`、
`identity.py`（接口）、`exceptions.py`（决策 11 + D1）；
F2 受保护文件；F4-A 已验收文件；`app/ui/**`（B3 才接 UI）；
`docs/tasks/F4_B2_DESIGN.md` 以外的既有文档。

**B2 不含 UI**：页面/按钮/确认对话框留给 B3；B2 只交付可被测试直接调用的执行层。

---

## 8. B2-A 实施范围与验收标准

### 8.1 阶段划分

B2 拆为两个可独立验收的子阶段（与既有 A/B 命名一致）：

| 子阶段 | 内容 | 依赖 |
| --- | --- | --- |
| **B2-A** | 执行层骨架：identity 快照与复验、`_starting`、单槽、守卫链、launcher 探测与替身路径、超时/取消/清理逻辑、RunRecord 兼容、测试替身与全部单元测试 | 无（不依赖真实进程） |
| **B2-B** | 真实进程：`launcher` 的 POSIX 真实实现、冒烟、报告、探测结论 | B2-A 验收通过 |

**B2-A 不创建任何真实进程**；`launch_supported()` 在 B2-A 中返回 False
（仅探测实现），真实启动留在 B2-B。

### 8.2 B2-A 实施范围

**新增**
1. `identity_default.py`：
   - `SystemIdentity(strict_identity=True)`：`resolve_executable`、
     `inspect`（device/inode/size/sha256、cwd 容器与链接检查）；
   - git 配置审查：三级文件 + `include`/`includeIf` 递归（深度 10 /
     数量 32 / 循环去重 / 链接拒绝 / 读失败保守拒绝），危险键清单（§2.10）。
2. `launcher.py`（骨架）：
   - `launch_supported()`：POSIX 探测（`posix_spawn` + `start_new_session`），
     Windows 恒 False；
   - `RawResult`、`RawLauncherHandle` 协议、`cancel()`；
   - 读流线程、输出上限、看门狗循环——**以可注入的进程工厂实现**，
     单元测试注入假进程验证全部路径；真实 `Popen` 分支在 B2-A 中
     不执行（`launch_supported()` False）。
3. `runner.py`：
   - 启动前守卫链（§2.3 四步 + §2.4 表）；
   - 环境构造（继承集过滤 + 强制项）；
   - `PYTEST_IS_CODE_EXECUTION` / `CODE_EXECUTION_PROGRAMS`；
   - 新错误码常量（§2.14 七个）。
4. `tests/_runner_standin.py`：`FakeLauncher`（可注入结果/延迟/取消
   观察/`launch_supported`）、`FakeIdentity`（三态 + 配置内容）。
5. `tests/test_command_runner.py`（§5.1，26 项）、
   `tests/test_command_identity.py`（§5.2，约 20 项）。

**受控修改**
6. `service.py`：
   - `authorize`：strict 快照拒绝（D2 保留提案）；旧授权原子过期；
   - `start_run`：守卫链 → 原子转换 + `_starting` → 锁外启动 → `finally` 收敛；
     返回 `(finished_plan, RunRecord)` 或抛 `PlanStateError`；
   - `finish_run(..., *, started_at=None)`（D1）；
   - `_raise → _refuse`；snapshot 表随 `_clear_markers` 清理。
7. `__init__.py`：导出新模块与常量。
8. `tests/test_command_service.py`：仅改写 4 个 start_run 测试。

**B2-A 明确不做**
- 不创建真实进程；不跑 pytest/git；
- 不改 `app/ui/**`（B3）；
- 不改 B1 的 `models.py`/`catalog.py`/`validate.py`/`prompt.py`；
- 不写 `F4_B2_REPORT.md`（B2-B 结束再写）。

### 8.3 B2-A 验收标准

1. **功能**：draft → confirm → authorize（strict，快照成功）→ start_run
   （FakeLauncher 返回 done）→ finished + 一条 RunRecord；五个守卫失败
   路径各自返回稳定 code 且状态处置与 §2.4 表一致。
2. **安全边界**：
   - AI 提议/确认/授权链路与 B1 完全相同（B1 对应测试全绿）；
   - 执行前 snapshot 复验、git 配置审查（含 include 递归）、环境过滤、
     单槽、每计划一次全部有专项测试；
   - `launch_supported()` 在 Windows 返回 False，`start_run` 返回
     `command_launch_unavailable` 且断言零启动调用。
3. **B1 兼容**：
   - B1 专项 324 项全绿（仅 4 个 start_run 测试改写）；
   - `finish_run(plan_id, outcome)` 旧签名可用（D1 测试）；
   - `models.py` 等六个 B1 文件零改动（实施后 mtime + 内容比对，写入报告）。
4. **测试**：`test_command_runner.py` 26 项 + `test_command_identity.py`
   约 20 项全绿，退出码 0；全量 1632 → 约 1680+ passed / 19 skipped，
   退出码单独报告（0xC0000409 为登记项，不作为 B2-A 失败依据）。
5. **工作区**：不执行 Git 写操作；原有 20 项修改 + 36 项未跟踪 + stash
   完整保留；B2-A 新增文件以未跟踪形式出现（不 add、不 commit）。
6. **如实性**：报告中 Windows 真实进程执行、真实超时终止均标记
   "未验证"；不宣称未证明的能力。

### 8.4 本设计文档在 B2-A 验收后的去向

B2-B 完成冒烟后，把探测结论、冒烟数据、未验证项写入
`docs/reports/F4_B2_REPORT.md`；本设计文档保留为设计依据，不再改动
（除勘误）。

---

（本设计文档在获得人工确认前，B2-A 编码不得开始。）

---

## 7. 尚未解决的技术问题

### 7.1 实施前需进一步调查（不阻塞设计确认）
1. **POSIX `start_new_session` + `killpg` 的可移植性**：Linux 已知可用；
   macOS `os.posix_spawn` 的 setsid 支持需实测——实施首日写探测，结论写进报告。
2. **system 级 gitconfig 的可读性**：Windows `Program Files` 下读取通常
   无需管理员权限，但需实测；读不到（权限不足）按 D3 保守拒绝
   （文件存在但读失败 → 拒绝）。
3. **审查键清单是否完整**：§2.10 已按 D3 扩充（含 include 递归与
   filter/credential/protocol 等）；实施时对照 git-config 官方文档全量
   复核一次。
4. **snapshot 表的生命周期**：plan_id → snapshot 存 service 内存 dict；
   `edit_args`/`expire`/`refuse`/`forget_project` 时随 `_clear_markers`
   一并清理（实施细节，测试 §5.1-12 断言无泄漏）。

### 7.2 新决策点（第一轮提出，已全部确认）

| # | 决策点 | 结论 |
| --- | --- | --- |
| 1 | `finish_run(started_at=…)` 可选参数 | **已同意**（D1）：保留默认值、不改 RunRecord 字段、增加兼容性测试 |
| 2 | strict identity 下授权即拒绝 unproven | **已同意**（D2）：拒绝时保留提案、给明确错误信息 |
| 3 | git 配置"存在但读失败 → 保守拒绝" | **已同意**（D3）：并扩展 include/includeIf 审查 |
| 4 | pytest sleep 真机超时冒烟 | **暂不执行**（D4）：FakeLauncher + launcher 单测验证；Windows 标"未验证" |

### 7.3 登记项（独立于 B2，不阻塞）
**既有全量测试退出异常 0xC0000409**：用例全部通过后于解释器退出阶段
崩溃，根因未确认；单跑 `test_ui_pages.py` 复现、全量 `--ignore` 该文件
仍复现、5 个命令测试文件单跑恒为 0。不修改 UI 测试、不增加 skip、
不掩饰；B2 验收时单独报告该退出码。

---

（本设计文档在获得人工确认前，B2 编码不得开始。）
