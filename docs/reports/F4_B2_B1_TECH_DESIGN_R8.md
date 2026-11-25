# F4-B2-B1 技术设计 R8：锁与身份验证架构优化（R7 定点修订）

- 日期：2026-11-19
- 依据：`docs/reports/F4_B2_B1_TECH_DESIGN_R7.md` + R7 人工评审（4 个 P0、4 个 P1）
- 前序：R2 → R3 → R4 → R5 → R6 → R7
- 代码基线：`app/projects/command_runs/service.py` 848 行（B2-A 已验收状态，只读盘点）
- 边界：本轮**只写设计文档**；不修改任何代码、不执行 Git 写操作、不启动真实进程、不安装依赖；不进入 B2-B。
- 保留（全部保留，逐条见 §1.2）：三阶段架构、不可变 `ServiceState`、单次 `self._state` 引用发布、统一 `Txn`、START/AUTH 预留与 token 所有权、阶段 A 唯一回收点、外层 try/finally、B1 六源文件零修改门禁、`RunRecord` 字段不变、`TRANSITIONS` 不变、B1 324 项测试不改、W2 为已知接受风险、真实进程执行关闭。
- **不得**通过修改 `RunRecord` 字段或新增 `TRANSITIONS` 边来规避问题（本轮全部修订均不触碰二者）。

---

## 〇、R7 → R8 修改点清单

| # | 评审项 | R7 的问题 | R8 的修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** `started_at` 与记录发布不一致 | §5.1 取消分支先用 `started_at=None` 构造并发布记录，再构造局部 `record` 并改写——服务内部保存的仍是 `None` | **单一 `started_at`**：prepare 阶段**第一行**取 `started_at = _now()`（持锁、`_apply` 之前），此后所有记录构造使用它；**取消分支只出版一次**，`_apply` 之后再无任何记录/状态修正；删除 `_rewrite_record_start` 这一 R7 遗留 | §5.1、§4.3 |
| 2 | **P0-2** `_apply` 多步迁移校验 | 循环每次从 `st.plans` 读取原始计划，第二个计划（`running → cancelled`）永远校验失败 | 引入**临时 `plans` 字典 + 逐条累加**校验：读临时视图、`version == cur.version+1`、`state ∈ TRANSITIONS[cur.state]`、写回临时视图；全部通过才构造 `ServiceState`，最后**一次**引用替换 | §3.3 |
| 3 | **P0-3** 写入口未全覆盖、kind 未定义 | 十类映射有遗漏；伪代码出现 `kind="expire"` 但未定义 | 全量盘点 14 个入口 + `_reclaim_expired` + `_apply` + `_mark_poisoned`；**15 个 Txn kind 正式定义**；所有写路径**只经 `_apply`**；给出“入口 → kind → 字段 → 迁移 → 发布次数”总表 | §3.4、§3.5 |
| 4 | **P0-4** AUTH_RESERVED 的取消语义 | `reserve_auth` 也登记 `cancel_token/event`，但 `authorize` 阶段 B 不检查取消 → `cancel_current` 返回 True 却没有取消效果 | **采用“仅 START/RUNNING 可取消”方案**：`reserve_auth` 不登记取消绑定；取消键 `cancel` 单独列在 `ServiceState`；`cancel_current` 的 True 只在“已置位一个属主的 START 或 RUNNING 事件”时返回 | §8.1、§8.3 |
| 5 | **P1-1** Launcher raw 初始化与 handle 验证 | `raw` 可能未绑定；`handle.wait` 直接调用，未验证协议 | `raw = None` 显式初始化；`_validate_handle`（None / 无 `wait` / 不可调用 → L3）；`finally` 只用 `raw is not None`；**原 `BaseException` 永不被清理异常覆盖**（清理包在 `try/except Exception` 中） | §6.2 |
| 6 | **P1-2** 收敛与一致性规则 | §4 与 §7 对“claim 有、plan 无/非 running”处理不同 | 统一**五分类判定表**（claim 无 / token 不符 → no-op；plan 缺 / 非 running → **不一致 → poisoned**；正常 / 紧急 → 统一 settle），§4.1 与 §7.2 引用同一张表 | §4.1、§7.2 |
| 7 | **P1-3** poisoned 后的取消行为 | §7 允许“尽力 set”，§8 直接返回 False | 统一为：**poisoned 时不读事件、不 set、返回 False、不改变状态**；取消永不修改 poisoned | §7.4、§8.2 |
| 8 | **P1-4** 记录/状态构造失败恢复 | F7 写成“由上层处理” | 五情形逐一给出：`_running` 保留、计划保持 RUNNING、记录数、poisoned 与否、可重试、防永久 RUNNING、资源泄漏 | §4.3、§9.4 |
| 9 | 测试 | T01–T72 | 保留 T01–T72 并校正引用；新增 **T73–T86**，每条给出输入、注入点、预期状态断言 | §10.2 |
| 10 | 一致性 | — | 11 项交叉检查表，逐项给出校验方式与结论 | §12 |

**R7 中被动修正的既有缺陷**（在 R8 盘点时发现，非评审项，但影响一致性）：

| 缺陷 | 情况 | R8 处理 |
|---|---|---|
| R7 §2.1 `start`/`running` 语义 | R7 用 `Optional[Reservation]`，但基线代码中 `_running` 是 `plan_id`、`_starting` 是独立字段 | `ServiceState` 统一为 `start: Optional[Reservation]`（START_RESERVED）、`running: Optional[RunningClaim]`（含 plan_id/version/token/since） |
| R7 §2.1 `cancel_event` 永不为 None | 与“AUTH 不可取消”冲突（AUTH 期间必须有“无事件”的表达） | 改为 `cancel: Optional[Cancellation]`，`None` = 无任务可取消 |
| R7 §3.1 `Txn` 无 `kind="expire"` | `expire`/`_reclaim_expired`/`forget_project` 需要终态发布 | 新增 `expire`、`supersede`、`edit`、`forget_project`、`reclaim`、`poison` 等 kind（§3.5） |

---

## 一、总体结构

### 1.1 三阶段（保留）

```
阶段 A（锁内，O(1)）：reclaim → 判定 → 预留（Txn commit）
阶段 B（锁外，全部 I/O）：只产出 verdict，不触碰任何服务状态
阶段 C（锁内，O(1)）：prepare（可能失败）→ 发布（Txn commit）
锁外：launch / wait（B2-A 不可达）→ settle（Txn commit）
```

### 1.2 保留项逐条确认

| 保留项 | R8 位置 | 是否有变化 |
|---|---|---|
| 三阶段架构 | §1.1、§5.1、§5.2 | 无 |
| 不可变 `ServiceState` | §2 | 补全字段（§0 既有缺陷表），机制不变 |
| 单次 `self._state` 发布 | §2.3、§3.3 | 无 |
| 统一 `Txn` | §3 | 补全 kind 定义，机制不变 |
| START/AUTH 预留与 token 所有权 | §3.5、§5 | 无 |
| 阶段 A 唯一回收点 | §3.5 `reclaim` | 无 |
| 外层 try/finally | §5.1、§5.2 | 无 |
| B1 六源零修改 | §13 | 文档末核验 |
| `RunRecord` 字段不变 | §4、§5 | 无（记录全字段在发布前构造） |
| `TRANSITIONS` 不变 | §3.3、§3.5 | 无（多步迁移在临时视图上逐边校验现表） |
| B1 324 测试不改 | §10 | 无 |
| W2 已知接受风险 | §11 | 无 |
| 真实进程关闭 | §6、§13 | 无 |

### 1.3 核心不变量

1. 状态只在 `_state` 中（§2）。
2. 写 = 一次引用替换（§2.3）。
3. 读 = 一次取 `st = self._state`，此后只用 `st`（§2.5）。
4. 所有可能失败的构造在发布前；发布只做一次赋值（§3.2）。
5. 锁只保证一致快照；原子性来自单次引用替换（§2.3）。
6. **一个业务动作 = 至多一次发布**（§3.4）；唯一的例外是“守卫拒绝”和“记录构造失败重试”，两者都在文档中单列（§3.4 备注、§4.3）。

### 1.4 锁协议

- 唯一锁：`self._lock: threading.RLock`（保留 B2-A 实现的可重入性，供 `_apply` 内部复用）。
- 所有读写入口**先取锁**，**只读一次** `st = self._state`。
- 禁止在锁外读 `self._state`；测试可读接口自身也取锁。
- `Event.set()` 可在锁外调用（Event 线程安全）；但“选哪个 Event”必须在锁内从 `st.cancel` 取得（§8）。

---

## 二、完整 `ServiceState` 定义

### 2.1 定义

```python
@dataclass(frozen=True)
class Reservation:
    kind: str                 # "start" | "auth"（仅调试/日志用）
    plan_id: str
    plan_version: int
    token: str                # uuid4().hex
    since: float              # time.monotonic()
    lease_seconds: float      # START_LEASE / AUTH_LEASE


@dataclass(frozen=True)
class RunningClaim:
    plan_id: str
    plan_version: int
    token: str
    since: float              # time.monotonic()；RUNNING 无租约，不回收


@dataclass(frozen=True)
class Cancellation:
    owner: str                # "start" | "running"
    token: str
    event: threading.Event


@dataclass(frozen=True)
class ServiceState:
    # —— 计划与授权 ——
    plans: Mapping[str, CommandPlan]            # MappingProxyType 只读视图
    authorized: Optional[str]                   # 当前唯一授权计划 id
    snapshots: Mapping[str, IdentityReport]     # 只读视图
    snapshot_roots: Mapping[str, str]           # 只读视图

    # —— 执行期标识（三者互斥；槽位占用 ⇔ 任一非空）——
    start: Optional[Reservation]                # START_RESERVED
    auth: Optional[Reservation]                 # AUTH_RESERVED
    running: Optional[RunningClaim]             # RUNNING

    # —— 取消绑定（仅 START/RUNNING；§8）——
    cancel: Optional[Cancellation]

    # —— 会话时间 ——
    open_since: Mapping[str, datetime]          # service 侧开放窗口起点

    # —— 历史 ——
    records: Tuple[RunRecord, ...]              # 不可变元组，尾部为最新

    # —— 生命周期 ——
    poisoned: bool
    poison_reason: str                          # 诊断用；未 poisoned 时为 ""
```

### 2.2 字段与不可变约束

| 字段 | 容器 | 写入方式 | 防御性复制 |
|---|---|---|---|
| `plans` | `Mapping`（实际 `MappingProxyType(dict)`） | 每次发布前 `dict(st.plans)` 复制 | **必须**：发布时包装 `MappingProxyType` |
| `snapshots` / `snapshot_roots` / `open_since` | 同上 | 同上 | **必须** |
| `records` | `tuple` | `st.records + txn.add_records`，超 `MAX_RECORDS_KEPT` 截尾 | tuple 天然不可变 |
| `start` / `auth` / `running` | `frozen dataclass` | 整值替换 | 无需 |
| `cancel` | `Optional[frozen dataclass]`（持有可变的 `Event`） | 整值替换 | 不复制（语义上共享同一 Event） |
| `authorized` | `str / None` | 整值替换 | — |
| `poisoned` / `poison_reason` | `bool` / `str` | 整值替换 | — |

### 2.3 唯一发布函数

```python
def _publish(self, new: ServiceState) -> None:
    """The only state write. Caller holds the lock; this is the last statement."""
    self._state = new
```

- 不分配容器、不做 I/O、不调用用户代码（`ServiceState` 已构造完毕）。
- 若这一行抛 `MemoryError`：替换未发生，旧状态完整；调用方转入 `_mark_poisoned`（§7.2）。

### 2.4 失败边界

| 失败点 | 位置 | 结果 |
|---|---|---|
| 业务校验失败 | 发布前 | `PlanStateError`，零写入 |
| `with_state` / `RunRecord` / dict 复制 / `MappingProxyType` 失败 | 发布前 | 同上，旧状态完整 |
| `_publish` 本身抛 `MemoryError` | 发布点 | 旧状态保持；`_mark_poisoned`（critical 日志） |
| 发布后的日志 | 发布后 | `logger.info(...)` 包在 `try/except Exception`；绝不影响返回值 |
| `BaseException` 任一处 | 各处 | 原样传播；外层 finally 只释放自己的 token |

### 2.5 全部状态读取入口

| 入口 | 读字段 | 返回 |
|---|---|---|
| `plan(plan_id)` | `plans` | `CommandPlan / None` |
| `open_plans()` | `plans` | `tuple`（draft/pending_confirm/authorized） |
| `refused_plans()` | `plans` | `tuple` |
| `authorized_plan()` | `authorized` + `plans` | `CommandPlan / None` |
| `running_plan()` | `running` + `plans` | `CommandPlan / None` |
| `starting_plan()` | `start` + `plans` | `CommandPlan / None`（阶段 B 窗口） |
| `starting_seconds()` | `start.since` | `float / None`（看门狗） |
| `snapshot_for(plan_id)` | `snapshots` | `IdentityReport / None` |
| `records()` | `records` | `tuple` |
| `service_state()`（R8 新增） | `poisoned`、`poison_reason` | `tuple[bool, str]` |

全部为**纯只读**，不需要 `Txn`；全部在锁内读取一次 `st = self._state`。

---

## 三、完整 `Txn` 定义

### 3.1 定义

```python
UNSET = object()          # 与“改为 None”区分


@dataclass(frozen=True)
class Txn:
    kind: str                                      # §3.5 的 15 种之一
    base: ServiceState                             # prepare 时拍下的状态

    # 计划
    put_plans: Tuple[CommandPlan, ...] = ()        # 1..N 个，按顺序累加校验
    # 执行期标识
    start: object = UNSET                          # Reservation | None | UNSET
    auth: object = UNSET                           # Reservation | None | UNSET
    running: object = UNSET                        # RunningClaim | None | UNSET
    # 授权指针与快照
    authorized: object = UNSET                     # str | None | UNSET
    put_snapshots: Tuple[Tuple[str, IdentityReport], ...] = ()
    del_snapshots: Tuple[str, ...] = ()
    put_snapshot_roots: Tuple[Tuple[str, str], ...] = ()
    # 开放时间
    open_since_set: Tuple[Tuple[str, datetime], ...] = ()
    open_since_del: Tuple[str, ...] = ()
    # 取消绑定
    cancel: object = UNSET                         # Cancellation | None | UNSET
    # 记录
    add_records: Tuple[RunRecord, ...] = ()
    # 生命周期
    poisoned: object = UNSET                       # bool | UNSET
    poison_reason: object = UNSET                  # str | UNSET
```

**字段一致性要求**（§12 检查 1）：`Txn` 能表达的每一项都必须在 `ServiceState` 存在同名字段；`Txn` 不引入 `ServiceState` 之外的持久状态。

### 3.2 `_apply` 契约（修订后，P0-2）

```python
def _apply(self, txn: Txn) -> ServiceState:
    """Validate → build → publish once. All-or-nothing.

    Caller holds self._lock. Nothing is written unless every check passes
    and the new ServiceState is fully constructed.
    """
    st = self._state

    # (1) 并发屏障：prepare 之后状态已被他人替换（reclaim、别的请求、poison）
    if txn.base is not st:
        raise PlanStateError("state moved during prepare",
                             code=CODE_PLAN_INVALID_TRANSITION)
    # (2) poisoned 第二道防御（§7.5）
    if st.poisoned and txn.poisoned is not True:
        raise PlanStateError("the service is not accepting changes",
                             code=CODE_SERVICE_POISONED)

    # (3) 多步迁移校验：在【临时视图】上累加（P0-2 核心）
    staged = dict(st.plans)
    for plan in txn.put_plans:
        cur = staged.get(plan.plan_id)
        if cur is None:
            raise PlanStateError("unknown plan in transaction",
                                 code=CODE_PLAN_STALE)
        if plan.version != cur.version + 1:
            raise PlanStateError("plan version must advance by one",
                                 code=CODE_PLAN_INVALID_TRANSITION)
        if plan.state not in TRANSITIONS.get(cur.state, ()):
            raise PlanStateError(
                f"{cur.state!r} → {plan.state!r} is not an allowed transition",
                code=CODE_PLAN_INVALID_TRANSITION)
        staged[plan.plan_id] = plan          # 下一步从这一步的结果继续

    # (4) 构造新状态：全部在发布之前
    snapshots = dict(st.snapshots)
    for key, value in txn.put_snapshots:
        snapshots[key] = value
    for key in txn.del_snapshots:
        snapshots.pop(key, None)
    roots = dict(st.snapshot_roots)
    for key, value in txn.put_snapshot_roots:
        roots[key] = value
    for key in txn.del_snapshots:
        roots.pop(key, None)
    open_since = dict(st.open_since)
    for key, value in txn.open_since_set:
        open_since[key] = value
    for key in txn.open_since_del:
        open_since.pop(key, None)
    records = st.records + txn.add_records
    if len(records) > MAX_RECORDS_KEPT:
        records = records[-MAX_RECORDS_KEPT:]
    new = ServiceState(
        plans=_frozen(staged),
        authorized=_pick(st.authorized, txn.authorized),
        snapshots=_frozen(snapshots),
        snapshot_roots=_frozen(roots),
        start=_pick(st.start, txn.start),
        auth=_pick(st.auth, txn.auth),
        running=_pick(st.running, txn.running),
        cancel=_pick(st.cancel, txn.cancel),
        open_since=_frozen(open_since),
        records=records,
        poisoned=_pick(st.poisoned, txn.poisoned),
        poison_reason=_pick(st.poison_reason, txn.poison_reason))

    # (5) 发布：单次引用替换（最后一行）
    self._publish(new)
    return new
```

`_frozen(d)` = `MappingProxyType(d)`；`_pick(current, value)` = `current if value is UNSET else value`。

### 3.3 AUTHORIZED → RUNNING → CANCELLED 的完整验证过程（P0-2 要求展示）

输入：`plan`（v=5, state=authorized），`txn.put_plans = (running_tmp, cancelled)`，
`running_tmp = plan.with_state(RUNNING)`（v=6），`cancelled = running_tmp.with_state(CANCELLED)`（v=7）。

| 步骤 | 读取 | 检查 1（存在） | 检查 2（版本） | 检查 3（迁移边） | staged 写入 |
|---|---|---|---|---|---|
| 步 1 | `staged[pid]` = plan(v5, authorized) | ✅ | `6 == 5 + 1` ✅ | `RUNNING ∈ TRANSITIONS[authorized]` ✅ | `staged[pid] = running_tmp(v6, running)` |
| 步 2 | `staged[pid]` = running_tmp(v6, running) | ✅ | `7 == 6 + 1` ✅ | `CANCELLED ∈ TRANSITIONS[running]` ✅ | `staged[pid] = cancelled(v7, cancelled)` |
| 结束 | — | — | — | — | 构造 `ServiceState`（`plans[pid] = cancelled`）→ 一次 `_publish` |

关键点：

- 步 2 **从 `staged` 读**而非从 `st.plans` 读——这正是 R7 的缺陷所在。
- 若改成“每步都从 `st.plans` 读”，步 2 会看到 `authorized(v5)`，`7 != 5+1` → 失败。
- `TRANSITIONS` **一行未改**；两跳是**沿现有边依次**走的，不是新边。
- 外部观察者只看到 `authorized(v5)` 或 `cancelled(v7)`，**永远看不到 `running(v6)`**（单次发布）。
- 对 `Txn(kind="authorize_supersede")` 的 `put_plans = (old_expired, new_authorized)`：两个计划**不同 id**，各自以自己当前版本累加，同样按上述规则校验。

### 3.4 写操作分类

| 类别 | 例子 | 发布次数 | `Txn` |
|---|---|---|---|
| 纯只读 | §2.5 全部读入口 | 0 | 否 |
| 单步写 | `create_plan`、`confirm`、`refuse`、`expire`、`edit_args`（第 1 步） | 1 | 是 |
| 双计划写（不同 id） | `authorize` 的 supersede 合并 | 1 | 是（`put_plans` 两个 id） |
| 多步写（同 id） | 阶段 B 取消 `start_cancelled` | 1 | 是（`put_plans` 两跳） |
| 不带计划的写 | `reserve_start` / `reserve_auth` / `reclaim` / `poison` / 纯 cancel 变更 | 1 | 是（`put_plans` 为空） |

**备注（唯一两种“一次动作、两次发布”的情形）**：

1. **守卫拒绝**（`_refuse_out_of_lock`）：发布终态 `Txn` 一次，随后 `raise`。这是一次发布，符合。
2. **记录构造失败后的重试**（§4.3）：第一次 `_settle_running` 在**发布前**失败（零发布），重试是**第二次调用**，仍各自只发布一次。**任何时刻都不会出现“已发布但事后修改”**。

除以上外，不存在“先发布再修正”的路径；R7 的 `_rewrite_record_start` 已删除（§5.1）。

### 3.5 全部 Txn kind 正式定义（P0-3）

| kind | 语义 | 修改字段 | 典型调用入口 | 发布次数 |
|---|---|---|---|---|
| `create` | 新增一个计划 | `put_plans`、`open_since_set`（开放态时） | `create_plan` | 1 |
| `confirm` | `draft → pending_confirm` | `put_plans` | `confirm` | 1 |
| `reserve_auth` | `auth` 预留 | `auth` = 新 Reservation | `authorize` 阶段 A | 1 |
| `authorize` | 授权（无旧授权） | `put_plans`、`auth=None`、`authorized`、`put_snapshots`、`put_snapshot_roots`、`open_since_set` | `authorize` 阶段 C | 1 |
| `authorize_supersede` | 授权 + 旧授权过期（合并） | 同上 + 旧计划在 `put_plans`、`open_since_del(旧)`、`del_snapshots(旧)` | `authorize` 阶段 C | 1 |
| `reserve_start` | `start` 预留 + 取消绑定 | `start`、`cancel` | `start_run` 阶段 A | 1 |
| `start` | `authorized → running` + 占用 RUNNING | `put_plans`、`start=None`、`running`、`authorized=None`、`open_since_del`、`cancel` | `start_run` 阶段 C（OK） | 1 |
| `start_cancelled` | 阶段 B 取消：两跳 + 记录 | `put_plans`(2)、`start=None`、`running=None`、`authorized=None`、`cancel=None`、`open_since_del`、`del_snapshots`、`add_records` | `start_run` 阶段 C（取消） | 1 |
| `start_aborted` | 阶段 B 异常 / 发射前 abort：不迁移计划 | `start=None`、`cancel=None` | `start_run` 阶段 B 异常 | 1 |
| `finish` | RUNNING 正常收敛 | `put_plans`、`running=None`、`cancel=None`、`open_since_del`、`del_snapshots`、`add_records` | `_settle_running` | 1 |
| `finish_interrupted` | RUNNING 紧急收敛 | 同上（outcome=interrupted） | `_emergency_settle` → `_settle_running` | 1 |
| `expire` | 开放态 → expired | `put_plans`、`authorized`（如指向它则 None）、`del_snapshots`、`open_since_del` | `expire`、`_check_open_age`、`edit_args` 第 1 步、`forget_project` 单项 | 1 |
| `refuse` | 开放态 → refused | `put_plans`、`authorized`、`del_snapshots`、`open_since_del` | `refuse`、`_refuse`（带终态时） | 1 |
| `fail` | 开放态 → failed（守卫链拒绝） | 同上 | `_refuse`（`failed` 终态） | 1 |
| `edit` | 第 2 步：登记新草稿（接在 `expire` 之后，同一入口） | `put_plans`（新 id）、`open_since_set` | `edit_args` 第 2 步 | 1（与第 1 步合计 2） |
| `forget_project` | 批量过期一个项目的开放计划 | `put_plans`（N 个）、`authorized`、`del_snapshots`、`open_since_del` | `forget_project` | 1 |
| `reclaim` | 回收过期 START/AUTH 预留 | `start=None` / `auth=None`、`cancel=None`（仅 START） | `_reclaim_expired` | 每项 1 |
| `poison` | 进入 poisoned | `poisoned`、`poison_reason` | `_mark_poisoned` | 1 |

> `edit_args` 是唯一由**两个连续 `_apply`** 组成的业务入口（`expire` 然后 `edit`）。二者都在同一把锁内、由同一线程执行，中间**不释放锁**，因此外部观察者看不到“旧已过期、新未登记”的中间态；若第二次构造失败，旧计划已过期、不登记新草稿——这正是 B1 的既有语义（“先过期，再建新”），且**不是**局部修复。此点列入 §12 检查 3 的例外说明。

### 3.6 全部状态写入口映射表（P0-3 要求）

| 入口 | 锁内/锁外 | 使用的 Txn kind | 修改字段 | 状态迁移 | 发布次数 |
|---|---|---|---|---|---|
| `create_plan` | 锁内（校验+构造） | `create` | plans、open_since | ∅ → draft / ∅ → refused | 1 |
| `confirm` | 锁内 | `confirm` | plans | draft → pending_confirm | 1 |
| `authorize` | 锁内（A）+ 锁外（B）+ 锁内（C） | `reserve_auth` + `authorize`/`authorize_supersede` | auth、plans、authorized、snapshots、roots、open_since | pending_confirm → authorized（+ 旧 authorized → expired） | 2（A 与 C 各 1） |
| `start_run` | 锁内（A）+ 锁外（B、launch）+ 锁内（C/settle） | `reserve_start` + `start` / `start_cancelled` / `start_aborted` + `finish` | start、running、plans、authorized、cancel、snapshots、open_since、records | authorized → running（或 cancelled；或终止于 failed） | 2–3（A、C、settle；`launch_supported=False` 时 0） |
| `finish_run` | 锁内 | `finish`（经 `_settle_running`） | 同 `finish` | running → finished/timeout/cancelled/failed | 1 |
| `refuse` | 锁内 | `refuse` | plans、authorized、snapshots、open_since | draft/pending_confirm/authorized → refused | 1 |
| `expire` | 锁内 | `expire` | plans、authorized、snapshots、open_since | 开放态 → expired | 1 |
| `edit_args` | 锁内 | `expire` + `edit` | 同上 + 新计划 | 旧 → expired；新 → draft/refused | 2 |
| `forget_project` | 锁内 | `forget_project` | plans（N）、authorized、snapshots、open_since | 开放态（该项目） → expired | 1 |
| `cancel_current` | 锁内读 + 锁外 set | **无 Txn** | 无持久字段（只 set Event） | — | 0 |
| `stop_all` | 同 `cancel_current` | **无 Txn** | 无 | — | 0 |
| `_reclaim_expired` | 锁内（由 A 入口调用） | `reclaim` | start/auth/cancel | 无计划迁移（D3） | 每项 1 |
| `_settle_running` | 锁内 | `finish` / `finish_interrupted` | 见 finish | running → 终态 | 1（或 0，若失败） |
| `_mark_poisoned` | 锁内 | `poison` | poisoned、poison_reason | normal → poisoned | 1 |
| `_refuse`（内部） | 锁内 | `fail` / `expire` / `refuse` | 见上 | 开放态 → 终态 | 1（带终态时）或 0 |
| `_check_open_age`（内部） | 锁内 | `expire` | 见 expire | 开放态 → expired | 1（超龄时） |
| `_expire_previous_authorization`（内部） | 锁内 | 合并进 `authorize_supersede` | — | 旧 authorized → expired | 0（合并） |
| `_move`（内部） | 锁内 | **不直接发布**；构造计划对象交给调用方的 Txn | — | 由 Txn 校验 | 0 |
| `finish_run` 的 `_starting` 清理 | — | 由 `finish` 的 `running=None` 一并完成 | — | — | 0 |

**规则确认**：上表中**没有任何入口**直接写 `self._state` 的字段或原地修改 `plans`/`records`；所有持久写入都经 `_apply` → `_publish`。

---

## 四、修订后的 `_settle_running` 与收敛一致性

### 4.1 统一判定表（P1-2）

`_settle_running(token, plan_id, outcome, started_at)` 在锁内按顺序判定：

| 序 | 条件 | 结论 | 动作 |
|---|---|---|---|
| 1 | `st.running is None` | **no-op** | 返回 `(None, None)` |
| 2 | `st.running.token != token` 或 `st.running.plan_id != plan_id` | **no-op**（非属主/旧 token） | 返回 `(None, None)`；debug 日志 |
| 3 | `plan_id not in st.plans` | **不一致 → poisoned** | `_mark_poisoned("running claim without plan")`；返回 `(None, None)` |
| 4 | `st.plans[plan_id].state != STATE_RUNNING` | **不一致 → poisoned** | `_mark_poisoned("claim present, plan not running")`；返回 `(None, None)` |
| 5 | 其余 | **正常收敛** | 构造并单次发布（§4.2） |

- `finish_run`（正常）与 `_emergency_settle`（紧急）共用入口；差别只在 `outcome`。
- 判定 3/4 进入 poisoned 后，`_running` **保留**（不摘除）——这正是“不一致”的可见证据，且 poisoned 后所有写入口拒绝，不会掩盖。
- §7.2 的“进入条件”表与此表逐行一致，不再各写一套。

### 4.2 修订后的 `_settle_running`

```python
def _settle_running(self, token: str, plan_id: str,
                    outcome: RunOutcome, started_at: datetime
                    ) -> Tuple[Optional[CommandPlan], Optional[RunRecord]]:
    with self._lock:
        st = self._state
        claim = st.running
        if claim is None:                                   # 判定 1
            return None, None
        if claim.token != token or claim.plan_id != plan_id: # 判定 2
            return None, None
        plan = st.plans.get(plan_id)                        # 判定 3
        if plan is None:
            self._mark_poisoned("running claim without plan")
            return None, None
        if plan.state != STATE_RUNNING:                     # 判定 4
            self._mark_poisoned("claim present, plan not running")
            return None, None

        # ---- 判定 5：先构造一切可能失败的对象，尚未发布 ----
        target = _TERMINAL_FOR_STATUS.get(outcome.status, STATE_FAILED)
        finished = plan.with_state(target, reason=f"run ended: {outcome.status}",
                                   code=outcome.code)
        record = RunRecord(                                  # 全字段在发布前
            plan_id=plan.plan_id, spec_hash=plan.spec_hash,
            program=plan.spec.program, argv=plan.spec.argv,
            cwd=plan.spec.cwd, origin=plan.request.origin,
            started_at=started_at, finished_at=_now(), outcome=outcome)
        txn = Txn(kind=("finish_interrupted" if outcome.code == CODE_INTERRUPTED
                        else "finish"),
                  base=st, put_plans=(finished,),
                  running=None, cancel=None,
                  open_since_del=(plan_id,), del_snapshots=(plan_id,),
                  add_records=(record,))
        self._apply(txn)                                     # 唯一发布
        return finished, record
```

### 4.3 构造失败的五种情形（P1-4）

对 `_settle_running` 判定 5 的每一个可能失败点，逐一定义：

**总则**：所有失败都发生在 `_apply` **之前**，`_running`、计划、记录**全部保持原样**（计划仍 `running`，claim 仍持有）。失败本身**不直接**进入 poisoned；由调用方按 §4.3.1/§4.3.2 决定重试或 emergency。

| # | 情形 | 触发点 | `_running` | 计划状态 | 记录数 | poisoned | 允许重试 | 防永久 RUNNING | 资源泄漏 |
|---|---|---|---|---|---|---|---|---|---|
| **F7a** | 正常 finish：`RunRecord` 构造失败（普通 `Exception`） | `_settle_running` 判定 5 的 `RunRecord(...)` | **保留** | **保持 RUNNING** | 0（未发布） | 否 | **是**：调用方 catch → 以 `outcome=RunOutcome(RUN_FAILED, CODE_PROCESS_FAILED, "the record could not be built")` 再调一次；这一次只需构造 `RunOutcome`+`with_state`+`RunRecord` 中更少字段（若仍失败见 F7b） | 第二次 `_apply` 成功后 claim 摘除；若两次均失败 → 转 **F7d**（emergency）→ 仍失败 → poisoned | 无（record 为局部对象，未发布） |
| **F7b** | 正常 finish：`ServiceState` 构造失败（`dict` 复制 / `MappingProxyType` / dataclass 初始化） | `_apply` 的第 (4) 步 | **保留** | **保持 RUNNING** | 0 | 否（`_apply` 捕获不到的特殊情况除外，见 F7e） | 是（同上） | 同上 | 无（`staged` 等为局部） |
| **F7c** | `_apply` 校验失败（base 被替换、版本/边不符） | `_apply` 第 (1)(3) 步 | **保留** | **保持 RUNNING** | 0 | 否 | **否**：说明有并发写者（不该发生）→ 记录 critical → 转 F7d | emergency 第二次仍失败 → poisoned | 无 |
| **F7d** | **emergency**：`RunRecord` 构造失败（`BaseException` 路径，即原异常是 KI/SE/GE 且记录也构造失败） | `_emergency_settle` → `_settle_running` 判定 5 | **保留** | **保持 RUNNING** | 0 | **是**（`_mark_poisoned("emergency settle failed")`） | 否 | claim 不会被自动回收；poisoned 使服务不可再写 → 由 UI 重建实例（§7.6） | 无（record 局部） |
| **F7e** | **emergency**：`ServiceState` 构造失败 | `_apply` 第 (4) 步 | **保留** | **保持 RUNNING** | 0 | **是** | 否 | 同上 | 无 |

补充说明：

- **禁止永久 RUNNING 的手段**：F7a/F7b 的重试路径保证“只要记录能构造，就一定收敛”；F7c/F7d/F7e 说明的是“连记录都构造不出来”的极端情形，此时选择 **poisoned + 外部重建**，而不是留下一个可以继续被调用的 `running` 服务。
- **`_mark_poisoned` 本身失败**：只在 critical 日志中记录；旧 `ServiceState` 不变（仍显示 `running`），调用方会收到 `BaseException` 或 `PlanStateError`，UI 应视为“服务不可用”。
- **记录为 0 的语义**：`RunRecord` 从未发布，因此 `records()` 不含该次运行——这是明确的“未完成写入”，不是“部分记录”。
- **资源泄漏**：`_settle_running` 不触碰进程资源（handle 由 launcher 实现持有）；失败时 handle 已在 `finally` 中尽力 cancel（§6.2）。

### 4.4 紧急收敛

```python
def _emergency_settle(self, token, plan_id, exc, started_at) -> bool:
    outcome = RunOutcome(status=RUN_FAILED, code=CODE_INTERRUPTED,
                         message=f"interrupted by {type(exc).__name__}",
                         elapsed_ms=int((time.monotonic() - ...) * 1000))
    try:
        _finished, record = self._settle_running(token, plan_id, outcome, started_at)
        return record is not None
    except Exception:
        logger.exception("command_emergency_settle_failed: plan=%s", plan_id)
        self._mark_poisoned("emergency settle failed")
        return False
    except BaseException:
        try:
            self._mark_poisoned("emergency settle failed")
        except BaseException:
            logger.critical("command_poison_failed: plan=%s", plan_id)
        return False
```

- 原异常由调用方**原样 `raise`**（同一对象）；此处**不吞** `BaseException`。
- `except Exception` 与 `except BaseException` 分开，是为了在选择 poisoned 分支时不再次被同一异常类型打断。

---

## 五、修订后的 `start_run` 与 `authorize`

### 5.1 `start_run`（P0-1 修订后的完整版本）

```python
def start_run(self, plan_id: str) -> Tuple[CommandPlan, RunRecord]:
    local_event = threading.Event()

    # ===== 阶段 A（锁内，O(1)）=====
    with self._lock:
        st = self._state
        if st.poisoned:
            raise PlanStateError("the service is not accepting changes",
                                 code=CODE_SERVICE_POISONED)
        self._reclaim_expired()                       # 0..N 次 reclaim Txn
        st = self._state
        plan = st.plans.get(plan_id)
        if plan is None:
            raise PlanStateError("unknown plan", code=CODE_PLAN_STALE)
        if st.start is not None or st.auth is not None or st.running is not None:
            raise PlanStateError("another command is already running",
                                 code=CODE_COMMAND_BUSY)
        if plan.state != STATE_AUTHORIZED:
            raise self._plan_state_refusal(plan)
        if plan.spec is None:
            raise PlanStateError("the plan has no command to start",
                                 code=CODE_PLAN_STALE)
        if not self._launcher.launch_supported():
            raise PlanStateError(                      # 零槽位、零迁移、零记录
                "real process execution is not available on this host",
                code=CODE_LAUNCH_UNAVAILABLE)
        token = uuid.uuid4().hex
        root = self._root_for_plan(plan)               # 纯读取，不抛业务错
        photo = _Photo(version=plan.version, digest=plan.request_digest(),
                       snapshot=st.snapshots.get(plan_id),
                       spec=plan.spec, root=root)
        self._apply(Txn(kind="reserve_start", base=st,
                        start=Reservation("start", plan_id, plan.version,
                                          token, time.monotonic(), START_LEASE),
                        cancel=Cancellation("start", token, local_event)))
    try:                                               # ◀ 外层保护起点
        # ===== 阶段 B（锁外，全部 I/O）=====
        verdict = self._phase_b_start(photo, local_event)   # OK|CANCELLED|GUARD|ABORTED

        # ===== 阶段 C（锁内，O(1)）=====
        with self._lock:
            try:
                st = self._state
                self._verify_own(st, "start", token, plan_id)
                plan_now = st.plans.get(plan_id)
                if plan_now is None or plan_now.version != photo.version:
                    raise self._classify_current(plan_now)
                if (st.snapshots.get(plan_id) is not photo.snapshot
                        or plan_now.request_digest() != photo.digest):
                    raise PlanStateError("the plan changed",
                                         code=CODE_PLAN_STALE)
                if verdict is ABORTED:
                    raise PlanStateError("the process layer failed",
                                         code=CODE_PROCESS_FAILED)
                    # 注：ABORTED 时 start 预留由 finally 释放，计划仍 authorized

                # ---- 唯一的 started_at：prepare 第一行（P0-1）----
                started_at = _now()
                outcome = None
                if verdict is CANCELLED:
                    outcome = RunOutcome(status=RUN_CANCELLED,
                                         code=CODE_START_CANCELLED,
                                         message="cancelled before launch",
                                         elapsed_ms=0)
                    record = _record_for(plan_now, started_at, outcome)
                    running_tmp = plan_now.with_state(
                        STATE_RUNNING, reason="cancelled before launch")
                    cancelled = running_tmp.with_state(
                        STATE_CANCELLED, reason="run ended: cancelled",
                        code=CODE_START_CANCELLED)
                    txn = Txn(kind="start_cancelled", base=st,
                              put_plans=(running_tmp, cancelled),
                              start=None, running=None, authorized=None,
                              cancel=None, open_since_del=(plan_id,),
                              del_snapshots=(plan_id,),
                              add_records=(record,))
                    finished = cancelled
                elif verdict is GUARD:
                    self._refuse_guard(plan_now, verdict)   # 自己的 fail/expire Txn
                    raise AssertionError("unreachable")
                else:
                    record = None
                    running_plan = plan_now.with_state(
                        STATE_RUNNING, reason="the user started the run")
                    claim = RunningClaim(plan_id, running_plan.version, token,
                                         time.monotonic())
                    txn = Txn(kind="start", base=st, put_plans=(running_plan,),
                              start=None, running=claim, authorized=None,
                              open_since_del=(plan_id,),
                              cancel=Cancellation("running", token, local_event))
                    finished = None
                self._apply(txn)                            # 唯一发布
            except PlanStateError:
                raise                                       # ① 原码
            except Exception:
                logger.exception("command_phase_c_unexpected: plan=%s", plan_id)
                raise PlanStateError("the plan could not be started",
                                     code=CODE_PLAN_INVALID_TRANSITION)  # ②
    except BaseException:
        self._release_if_owner("start", token)               # 只释放自己的
        raise                                                # ③ 原样传播
    else:
        self._release_if_owner("start", token)               # 正常路径：发布之后再释放

    if finished is not None:                                 # 阶段 B 取消
        return finished, record
    return self._launch_and_settle(                          # 锁外执行（OK 路径）
        token, plan_id, photo, started_at, outcome=None)
```

**修订要点（P0-1）逐条对照**：

| 要求 | 实现 |
|---|---|
| 1. prepare 阶段取得 `started_at` | 阶段 C 锁内 `started_at = _now()`，在所有分支之前（含取消分支） |
| 2. prepare 阶段完成 `RunRecord` 构造 | `record = _record_for(plan_now, started_at, outcome)`，在 `Txn` 构造之前 |
| 3. 完整 `RunRecord` 放入 `Txn` | `add_records=(record,)` |
| 4. 只一次 `ServiceState` 发布 | 取消分支只有 `self._apply(txn)` 这一处；`_apply` 内部一次 `_publish` |
| 5. 发布后禁止修正局部记录 | 删除 R7 的 `_rewrite_record_start`；`record` 变量在发布后**只读**（返回给调用方） |
| 6. `started_at` 语义 | **“本次尝试决定进入 RUNNING 的时刻”**：在同一锁临界区内、`_apply` 之前取；对取消路径即“取消被判定为终态的时刻”；对 OK 路径即“启动即将发生的时刻”。定义见 §5.3 |
| 7. B2-A `test_22` 兼容性 | test_22 断言 `started_at <= finished_at`（严格）与 `started_at >= plan.updated_at`（±50 ms 容差）。`started_at` 在 `with_state(RUNNING)` 之前取，`with_state` 赋 `updated_at = created_at?` 保持旧值（D2 缺陷）→ `started_at >= plan.updated_at` 仍成立；`finished_at = _now()` 在同一临界区之后取，且 `_now()` 单调不回退 → `started_at <= finished_at` 恒成立。**兼容**（§10.3 用 T73 固化） |

**关于外层 `finally` 的精确形态**（R5 保留项，避免与上面示意冲突）：

```python
try:
    ...
except BaseException:
    self._release_if_owner("start", token)
    raise
else:
    self._release_if_owner("start", token)
```

等价于 R5 的 `try/finally`，但把“是否允许先完成阶段 C 发布再释放”显式化：**释放永远在发布之后**，且只释放 `token` 属于自己的预留。

### 5.2 修订后的 `authorize`

```python
def authorize(self, plan_id: str, *, expected_hash=None) -> CommandPlan:
    # ===== 阶段 A（锁内，O(1)）=====
    with self._lock:
        st = self._state
        if st.poisoned:
            raise PlanStateError("the service is not accepting changes",
                                 code=CODE_SERVICE_POISONED)
        self._reclaim_expired()
        st = self._state
        plan = st.plans.get(plan_id)
        if plan is None:
            raise PlanStateError("unknown plan", code=CODE_PLAN_STALE)
        if plan.state == STATE_DRAFT:
            raise PlanStateError("a plan must be confirmed before it can be "
                                 "authorized", code=CODE_PLAN_NOT_CONFIRMABLE)
        if plan.state != STATE_PENDING_CONFIRM:
            self._refuse_in_lock(plan, "authorize from state %r is not "
                                 "allowed" % plan.state, CODE_PLAN_INVALID_TRANSITION)
            raise AssertionError("unreachable")
        self._check_open_age(plan)                    # 可能发布 expire 后抛错
        if st.start is not None or st.auth is not None or st.running is not None:
            raise PlanStateError("another command is being authorized or is "
                                 "running", code=CODE_AUTHORIZATION_BUSY)   # D1
        token = uuid.uuid4().hex
        root = self._root_for_plan(plan)
        photo = _Photo(version=plan.version, digest=plan.request_digest(),
                       snapshot=None, spec=plan.spec, root=root)
        self._apply(Txn(kind="reserve_auth", base=st,
                        auth=Reservation("auth", plan_id, plan.version, token,
                                         time.monotonic(), AUTH_LEASE)))
                        # 注意：不登记 cancel（P0-4）
    try:
        # ===== 阶段 B（锁外）=====
        verdict = self._phase_b_auth(photo, expected_hash)   # OK|STALE|GUARD|ABORTED
        with self._lock:
            try:
                st = self._state
                self._verify_own(st, "auth", token, plan_id)
                plan_now = st.plans.get(plan_id)
                if plan_now is None or plan_now.version != photo.version:
                    raise PlanStateError("the plan changed",
                                         code=CODE_PLAN_STALE)
                if verdict is ABORTED:
                    raise PlanStateError("the identity check failed",
                                         code=CODE_PROCESS_FAILED)
                if verdict is STALE:
                    expired = plan_now.with_state(
                        STATE_EXPIRED,
                        reason="the request changed since it was shown",
                        code=CODE_PLAN_STALE)
                    self._apply(Txn(kind="expire", base=st,
                                    put_plans=(expired,), auth=None,
                                    del_snapshots=(plan_id,),
                                    open_since_del=(plan_id,)))
                    raise PlanStateError("the plan no longer matches what was "
                                         "shown; build a new one",
                                         code=CODE_PLAN_STALE)
                if verdict.refusal:                        # D2：拒绝但不迁移
                    raise PlanStateError("the target's identity cannot be "
                                         "proven; the plan is kept",
                                         code=verdict.refusal)

                # ---- 构造（发布前）----
                now = _now()
                new_plan = plan_now.with_state(AUTHORIZED,
                                               reason="authorized by the user")
                old_id = st.authorized if st.authorized != plan_id else None
                superseded = None
                if old_id is not None and old_id in st.plans \
                        and st.plans[old_id].state == STATE_AUTHORIZED:
                    superseded = st.plans[old_id].with_state(
                        STATE_EXPIRED, reason="superseded by a newer authorization",
                        code=CODE_PLAN_SUPERSEDED)
                put = (new_plan,) if superseded is None else (superseded, new_plan)
                put_snaps = ((plan_id, verdict.snapshot),) \
                    if verdict.snapshot is not None else ()
                txn = Txn(kind="authorize" if superseded is None
                          else "authorize_supersede",
                          base=st, put_plans=put, auth=None,
                          authorized=new_plan.plan_id,
                          put_snapshots=put_snaps,
                          put_snapshot_roots=((plan_id, root or ""),)
                              if verdict.snapshot is not None else (),
                          open_since_set=((plan_id, now),),
                          open_since_del=(() if old_id is None else (old_id,)),
                          del_snapshots=(() if old_id is None else (old_id,)))
                self._apply(txn)
                target = new_plan
            except PlanStateError:
                raise                                       # ①
            except Exception:
                logger.exception("command_authorize_unexpected: plan=%s",
                                 plan_id)
                raise PlanStateError("the plan could not be authorized",
                                     code=CODE_PLAN_INVALID_TRANSITION)  # ②
    except BaseException:
        self._release_if_owner("auth", token)               # ③
        raise
    else:
        self._release_if_owner("auth", token)
    return target
```

与 `start_run` **逐字同构**：同一锁内 A、同一锁外 B、同一锁内 C、同一 ①②③ 分类、同一 `_verify_own`、同一 `_apply`、同一 `_release_if_owner`。

**与基线的对照**（B2-A `authorize` 是单临界区，`service.py:317-373`）：R8 把它拆成 A/B/C，但**对外语义逐项保持**——`DRAFT → NOT_CONFIRMABLE`、非 `PENDING_CONFIRM → invalid_transition`、hash 变化 → `expired` + `command_plan_stale`、D2 拒绝 → 计划保持、成功 → 旧授权 `expired` + 新快照。B1 的四条 authorize 测试不受影响（§10.3）。

### 5.3 `started_at` 的统一语义（P0-1 要求 6）

| 路径 | `started_at` 取值点 | 含义 | 记录 |
|---|---|---|---|
| 阶段 B 取消 | 阶段 C 锁内、`_apply(start_cancelled)` **之前** | “本次尝试被判定取消的时刻” | 1 条，非 None |
| OK → launch → finish | 阶段 C 锁内、`_apply(start)` **之前** | “本次尝试决定进入 RUNNING 的时刻” | 1 条，非 None |
| launch 抛异常 / wait 抛异常 | 同一 `started_at` 传入 `_settle_running` | 同上 | 1 条 |
| 阶段 B 异常（ABORTED） | 不进入 C 的发布，只释放预留 | — | 0 条 |
| 守卫拒绝 | 不记录 | — | 0 条 |
| `finish_run` 被测试直接调用且未传 `started_at` | `_now()`（B1 兼容默认） | “记录时刻” | 1 条 |

**不变量**：任何存在的 `RunRecord` 都满足 `started_at is not None` 且 `started_at <= finished_at`。由 `_record_for` 统一构造保证（§5.4）。

### 5.4 记录构造的唯一入口

```python
def _record_for(plan: CommandPlan, started_at: datetime,
                outcome: RunOutcome) -> RunRecord:
    """Build the record; the only place a RunRecord is constructed."""
    return RunRecord(
        plan_id=plan.plan_id, spec_hash=plan.spec.spec_hash,
        program=plan.spec.program, argv=plan.spec.argv,
        cwd=plan.spec.cwd, origin=plan.request.origin,
        started_at=started_at, finished_at=_now(), outcome=outcome)
```

- `_settle_running`、`start_run` 取消分支、`finish_run` 的兼容路径全部调用它（`_settle_running` 用同一形状，见 §4.2；为保持 `spec` 语义一致，三者取字段相同）。
- **不新增任何 `RunRecord` 字段**；`started_at` 不再有 `None` 分支。

---

## 六、修订后的 Launcher 异常处理（P1-1）

### 6.1 失败场景表（R7 L1–L6 保留并补全）

| # | 场景 | 检测点 | 计划 | `_running` | 记录 | 真实进程资源 |
|---|---|---|---|---|---|---|
| L1 | `launch` 抛普通 `Exception` | `try` 内 | `failed` / `command_process_failed` | 摘除 | 1 | 未知；launcher 自清理 |
| L2 | `launch` 抛 `BaseException` | 同上 | `failed` / `command_interrupted` | 摘除（settle 成功）或 poisoned | 1（成功） | 尽力 cancel 已无 handle |
| L3 | `launch` 返回 `None` | `_validate_handle` | `failed` / `command_process_failed`（message 含 `invalid handle: none`） | 摘除 | 1 | 未知；launcher 违约 |
| L3b | 返回对象无 `wait` 属性 | `_validate_handle` | 同上（`invalid handle: no wait`） | 摘除 | 1 | 同上 |
| L3c | `wait` 存在但不可调用 | `_validate_handle` | 同上（`invalid handle: wait not callable`） | 摘除 | 1 | 同上 |
| L4 | 进程已创建但 launcher 内部抛错 | 即 L1 | 同上 | 摘除 | 1 | launcher 负责 kill/reap |
| L5 | `wait()` 抛普通 `Exception` | `try` 内 | `failed` / `command_process_failed` | 摘除 | 1 | `handle.cancel()` 尽力 |
| L6 | `wait()` 抛 `BaseException` | 同上 | `failed` / `command_interrupted` | 摘除或 poisoned | 1（成功） | 先 cancel 再传播 |

### 6.2 统一异常处理（完整可读版本）

```python
def _launch_and_settle(self, token, plan_id, photo, started_at) -> Tuple[CommandPlan, RunRecord]:
    raw = None                    # P1-1-1：进入 try 前显式初始化
    handle = None
    pending_exc = None            # P1-1-9：待传播的原始 BaseException
    started_mono = time.monotonic()
    try:
        try:
            handle = self._launcher.launch(
                executable=photo.spec.executable, argv=photo.spec.argv,
                cwd=_absolute_cwd(photo.root, photo.spec.cwd),
                env=build_environment(request_pairs=photo.spec.env),
                timeout_seconds=float(photo.spec.timeout_seconds),
                cancel_event=photo.event)
            self._validate_handle(handle)             # P1-1-2..5：三种违约 → 抛 TypeError
            raw = handle.wait()
        except BaseException as exc:
            self._best_effort_cancel(handle)          # 包 try/except Exception
            if isinstance(exc, Exception):
                logger.exception("command_launch_failed: plan=%s", plan_id)
                raw = _failed_result(CODE_PROCESS_FAILED,
                                     f"the process layer failed: "
                                     f"{type(exc).__name__}", started_mono)
            else:
                pending_exc = exc                     # BaseException：先收敛再传播
        if pending_exc is not None:
            self._emergency_settle(token, plan_id, pending_exc, started_at)
            raise pending_exc                         # 原对象，原样传播
        outcome = to_outcome(raw)
        with self._lock:
            finished, record = self._settle_running(token, plan_id, outcome, started_at)
        if record is None:                            # 收敛失败（F7d/F7e）
            raise PlanStateError("the run ended but could not be recorded",
                                 code=CODE_PROCESS_FAILED)
        return finished, record
    finally:
        # P1-1-8：finally 只做不依赖 raw 的收尾，不可能 UnboundLocalError
        if raw is not None:
            raw = None                                # 释放引用（显式，可读）
```

`_validate_handle`：

```python
@staticmethod
def _validate_handle(handle) -> None:
    if handle is None:
        raise TypeError("invalid handle: none")
    wait = getattr(handle, "wait", None)
    if wait is None:
        raise TypeError("invalid handle: no wait")
    if not callable(wait):
        raise TypeError("invalid handle: wait not callable")
```

`_best_effort_cancel`：

```python
def _best_effort_cancel(self, handle) -> None:
    if handle is None:
        return
    cancel = getattr(handle, "cancel", None)
    if not callable(cancel):
        return
    try:
        cancel()
    except Exception:
        logger.exception("command_handle_cancel_failed")
    # BaseException 不吞：cancel 抛 BaseException 时让上层的
    # ``except BaseException`` 接管——但那会覆盖 pending_exc。
```

**关于“清理异常不得覆盖原 BaseException”（P1-1-9）**：`_best_effort_cancel` 只吞 `Exception`；若 `cancel()` 抛 `BaseException`，会从 `except BaseException as exc:` 块内部逃出并**替换**原异常。为此加一层：

```python
except BaseException as exc:
    try:
        self._best_effort_cancel(handle)
    except BaseException:
        logger.critical("command_cleanup_interrupted: plan=%s", plan_id)
    ...
```

即：**清理阶段捕获一切，记录 critical，再继续处理原异常**。这样原 `BaseException` 永远是最终传播者。

### 6.3 资源归属约定（保留 R7）

- 真实进程的创建与回收属于 **launcher/handle 的实现责任**；`service` 只做 `handle.cancel()` 尽力而为。
- 记录 message 对 L1–L4 明确写“进程是否已创建未知”；**不新增 `RunRecord` 字段**（写进 `RunOutcome.message`）。

---

## 七、修订后的 Poisoned 生命周期

### 7.1 唯一权威

`self._state.poisoned`（+ `poison_reason`）。无任何其他布尔副本。所有入口锁内先读 `st = self._state`，先看 `st.poisoned`。

### 7.2 进入条件（与 §4.1 判定表逐行一致）

| 条件 | 触发点 | 日志 | `_running` 处理 |
|---|---|---|---|
| 发布点 `_publish` 抛 `MemoryError` | `_apply` 最后一行 | critical | 保留（替换未发生） |
| 收敛判定 3：claim 存在、plan 不存在 | `_settle_running` | critical | 保留 |
| 收敛判定 4：claim 存在、plan 非 RUNNING | `_settle_running` | critical | 保留 |
| emergency settle 失败（F7d/F7e） | `_emergency_settle` | critical | 保留 |

`_mark_poisoned`：

```python
def _mark_poisoned(self, reason: str) -> None:
    with self._lock:
        st = self._state
        if st.poisoned:
            return
        try:
            self._apply(Txn(kind="poison", base=st, poisoned=True,
                            poison_reason=reason))
            logger.critical("command_service_poisoned: reason=%s", reason)
        except BaseException:
            logger.critical("command_service_poison_failed: reason=%s", reason)
```

- 若 `_apply` 因 `base is not st` 失败（并发发布）：重读一次 `st` 再试**一次**；仍失败则只写 critical（不递归）。
- `_mark_poisoned` 自身**不**再触发 poisoned 判定。

### 7.3 读写入口规则

| 入口 | poisoned 后 |
|---|---|
| `create_plan` / `confirm` / `authorize` / `start_run` / `refuse` / `expire` / `edit_args` / `forget_project` / `finish_run` | 抛 `command_service_poisoned` |
| `cancel_current` / `stop_all` | **返回 False，不读事件、不 set、不改变状态**（§7.4） |
| 全部读入口（§2.5） | 返回当前快照（只读） |
| `service_state()` | 返回 `(True, reason)` |

### 7.4 取消在 poisoned 下的行为（P1-3 统一）

- **允许**读取 `st.cancel` 吗？→ **不读**。poisoned 意味着状态不可信，读到的事件也可能属于已失效的任务。
- **允许** `event.set()` 吗？→ **不允许**。原因：set 一个可能导致执行线程进入“取消收敛”的事件，而 convergence 在 poisoned 下必然被拒 → 产生无意义唤醒。
- **返回值**：一律 `False`。
- **不变量**：`True` 当且仅当**已实际 set 了一个属主的 START 或 RUNNING 事件**（§8.2）。poisoned 下永不 set，故永不 True。
- 取消**永不允许**修改 `poisoned`（不论从 True→False 还是重复置 True）。

### 7.5 旧线程隔离

- 写入口锁内先查 `st.poisoned` → 拒绝。
- `_apply` 第 (2) 步再查一次（第二道）。
- 旧 token 在新实例中不存在；旧实例的 `plans` 是新实例不共享的字典副本。

### 7.6 重建

- 无持久化；重建 = 新建 `CommandRunService`。
- UI 捕获 `command_service_poisoned` 或调用 `service_state()` 后提示并重建。
- 旧实例持有的 Event 随实例 GC；旧线程调用旧实例一律被拒。

### 7.7 生命周期图

```
normal ──(_publish MemoryError | settle 判定3/4 | emergency 失败)──▶ poisoned
poisoned ──(写入口)──────▶ raise command_service_poisoned
poisoned ──(读入口)──────▶ 快照（只读）
poisoned ──(cancel/stop_all)─▶ False，不读不 set 不改状态
poisoned ──(上层重建)─────▶ 新实例 normal（旧实例不可复用）
poisoned ──(poison 再进入)──▶ no-op（已在）
```

---

## 八、修订后的取消机制（P0-4 / P1-3）

### 8.1 职责边界（P0-4 决策）

**采用方案 A：只有 START_RESERVED 与 RUNNING 可取消。**

| 阶段 | `st.cancel` | `cancel_current` 返回 |
|---|---|---|
| 空闲 | `None` | `False` |
| AUTH_RESERVED（authorize 阶段 B） | `None`（**不登记**） | `False` |
| START_RESERVED（start_run 阶段 B） | `Cancellation("start", token, local_event)` | `True`（并 set） |
| RUNNING（launch/wait） | `Cancellation("running", token, local_event)` | `True`（并 set） |
| 收敛中/完成 | `None` | `False` |

**理由**：authorize 的 I/O 是**读取性证明**（inspect + git config 审计），已在阶段 A 判定，最长约 36 ms + 19 ms；它不创建进程、不可“运行很久”，因此没有“取消”的产品意义。若为其登记事件却不在阶段 B 检查，就会出现“返回 True 但什么也没发生”——正是 R7 P0-4 指出的问题。方案 A 从**所有权层面**消除该缺陷，而不是补一个检查点。

**放弃的方案 B**（AUTH 也支持取消）：需要在 `authorize` 阶段 B 增加检查点并把计划收敛到某个终态；但 `pending_confirm → expired` 已可表达“用户不再授权”，且该语义与 `cancel_current`（“取消运行”）混淆。方案 B 带来的边与测试成本（按 P0-4 要求需完整阶段 B 检查点与收敛）没有换来用户价值，故否决。

**并发行为检查**：

| 并发组合 | 结果 |
|---|---|
| AUTH 进行中调用 `cancel_current` | 返回 `False`；authorize 正常完成或拒绝（其自身 A/B/C 流程不受影响） |
| AUTH 进行中调用 `stop_all` | 只记录日志；返回 None；authorize 不受影响 |
| AUTH 进行中调用 `start_run` | 槽位被 `auth` 占用 → `command_busy` |
| START 进行中调用 `authorize` | 槽位被 `start` 占用 → `command_authorization_busy` |
| cancel 与 start_run 竞争 | 见 §8.4 |

### 8.2 `cancel_current` / `stop_all`（修订后）

```python
def cancel_current(self) -> bool:
    with self._lock:
        st = self._state
        if st.poisoned:
            return False
        cancel = st.cancel
        if cancel is None:
            return False
        if cancel.owner == "start":
            token_ok = st.start is not None and st.start.token == cancel.token
        else:                                     # "running"
            token_ok = st.running is not None and st.running.token == cancel.token
        if not token_ok:
            return False                          # 防御：绑定与属主不一致
        event = cancel.event
    event.set()                                   # 锁外、Event 自身线程安全
    logger.info("command_cancel_requested: owner=%s", cancel.owner)
    return True


def stop_all(self) -> None:
    self.cancel_current()                         # 语义等同于取消当前
    logger.info("command_stop_all")
```

**True 的精确定义**：线性化时刻（锁内读 `st`）存在一个 `Cancellation`，其 `owner` 为 `"start"` 或 `"running"`，且对应属主的 token 与之一致；函数随后**必定**执行 `set()` 并返回 `True`。

**False 的定义**：空闲、AUTH 阶段、poisoned、或绑定与属主不一致。

### 8.3 线性化点表（更新）

| 操作 | 线性化点 | 结果 |
|---|---|---|
| 任务登记（START） | `_apply(reserve_start)` 发布点 | `cancel` 变为 START 绑定 |
| 任务登记（RUNNING） | `_apply(start)` 发布点 | `cancel` 变为 RUNNING 绑定（token 不变） |
| 任务结束 | `_settle_running` 的 `_apply(finish)` 发布点 | `cancel` → `None` |
| 阶段 B 取消 | `_apply(start_cancelled)` 发布点 | `cancel` → `None` |
| AUTH 预留 | `_apply(reserve_auth)` 发布点 | `cancel` **不变**（始终 `None`，因槽位空闲） |
| emergency 收敛 | `_apply(finish_interrupted)` 发布点 | `cancel` → `None` |
| `cancel_current` | 锁内读 `st.cancel` + 属主 token 校验 | 读到即线性化；`set()` 在锁外 |
| `stop_all` | 同 `cancel_current` | — |

### 8.4 时序图（更新）

**A. START 阶段 B 取消**

```
线程 A: start_run                       线程 B: cancel_current
 锁内: _apply(reserve_start)             锁内: st.cancel = ("start", tA) → True
        cancel=("start", tA, ev)
 锁外: 阶段 B I/O
                                         锁外: ev.set()
 检查点: ev.is_set() → CANCELLED
 锁内: started_at=_now(); _record_for(...)
       _apply(start_cancelled)  [running_tmp→cancelled]
 finally: release_if_owner("start", tA)
```

**B. author 阶段 B 内调用 cancel_current（P0-4 关键）**

```
线程 A: authorize                      线程 B: cancel_current
 锁内: _apply(reserve_auth)             锁内: st.poisoned=False
        （cancel 保持 None）                  st.cancel is None → False
 锁外: inspect + git config             锁外: （无动作）
 锁内: _apply(authorize)                ← authorize 正常完成
 finally: release_if_owner("auth", tA)
```

**C. 取消与任务替换竞争**

```
线程 A: 旧任务 RUNNING                  线程 A': 新任务 start_run
                                        锁内: 槽位被占 → command_busy（不会替换）

（替换只发生在旧任务收敛之后：）
线程 A: 锁内 _apply(finish) → cancel=None, running=None
线程 A': 锁内 _apply(reserve_start) → cancel=("start", tA', ev')
线程 B: 锁内读到 (tA', ev') → set → True（作用于新任务，正确）
线程 B（若更早）: 锁内读到老 ev → set → True（作用于旧任务，已结束也无害）
```

**D. RUNNING 取消**：`_apply(start)` 时 `cancel` 的 token 与 `start` 相同、`owner` 改为 `"running"`——**同一 Event** 从 START 期延续到 RUNNING 期，中间不出现“无主”窗口。

### 8.5 旧事件隔离

- 旧 `Event` 只在 `st.cancel` 指向它时可被 set；任务收敛后 `st.cancel = None`，旧 Event 不再可达。
- 新任务登记创建**新** `Event`（`start_run` 每调用一次 `threading.Event()`）。
- 旧线程持有旧 token 的任何写入在 `_verify_own` / `_settle_running` 判定 2 处被拒。

---

## 九、完整失败注入矩阵

### 9.1 阶段 A / B / C

| 编号 | 注入 | 计划 | 预留 | 记录 | 额外 |
|---|---|---|---|---|---|
| F1 | 阶段 C `with_state` 前抛错 | 不变 | finally 释放自己的 | 0 | — |
| F2 | `_apply` 第 (1) 步 base 变化 | 不变 | 释放 | 0 | ① `invalid_transition` |
| F3 | `_apply` 第 (3) 步多步校验失败 | 不变 | 释放 | 0 | ① `invalid_transition` |
| F4 | `_apply` 第 (4) 步构造失败 | 不变 | 释放 | 0 | ② `invalid_transition` |
| F5 | `_publish` `MemoryError` | 不变 | 释放 | 0 | poisoned |
| F6 | 阶段 B 普通异常（start） | 不变 | 释放 | 0 | `command_process_failed` |
| F7 | 阶段 B `BaseException`（start） | 不变 | 释放 | 0 | 原样传播 |
| F8 | 阶段 B 普通异常（authorize） | pending_confirm 不变 | 释放 | 0 | `command_process_failed` |
| F9 | authorize hash 变化 | pending_confirm → expired | 释放 | 0 | `command_plan_stale` |
| F10 | authorize D2 拒绝 | 保持 pending_confirm | 释放 | 0 | D2 码 |
| F11 | authorize supersede 合并失败 | 旧 authorized 仍 authorized；新仍 pending_confirm | 释放 | 0 | ① |
| F12 | AUTH 期间 `cancel_current` | 不变 | auth 保持 | 0 | `False`（P0-4） |

### 9.2 launch / wait（见 §6.1 L1–L6）

### 9.3 RUNNING 收敛

| 编号 | 注入 | 计划 | claim | 记录 | poisoned | 重试 |
|---|---|---|---|---|---|---|
| F13 | `_settle_running` 判定 5 `RunRecord` 失败（普通） | 仍 running | 保留 | 0 | 否 | 是（F7a） |
| F14 | `_settle_running` 判定 5 `ServiceState` 构造失败 | 仍 running | 保留 | 0 | 否 | 是（F7b） |
| F15 | `_apply` 校验失败（判定 5 之后） | 仍 running | 保留 | 0 | 否 | 否 → emergency（F7c） |
| F16 | emergency `RunRecord` 失败 | 仍 running | 保留 | 0 | **是** | 否（F7d） |
| F17 | emergency `ServiceState` 失败 | 仍 running | 保留 | 0 | **是** | 否（F7e） |
| F18 | 判定 3（plan 缺失） | — | 保留 | 0 | **是** | — |
| F19 | 判定 4（plan 非 running） | — | 保留 | 0 | **是** | — |
| F20 | 非属主 token（判定 2） | 不变 | 不变 | 0 | 否 | — |
| F21 | 重复收敛（判定 1） | 不变 | 已无 | 0（第二次） | 否 | — |

### 9.4 失败后槽位可用性

| 失败 | 新计划能否启动 | 依据 |
|---|---|---|
| F1–F5（阶段 C） | 能（预留已释放） | `release_if_owner` |
| F6–F7（阶段 B） | 能 | 同上 |
| F8–F11（authorize） | 能（auth 已释放） | 同上 |
| F13–F15 + 重试成功 | 能（claim 已摘除） | 重试路径 |
| F16–F17（poisoned） | **不能**；需重建实例 | §7.6 |
| F18–F19（poisoned） | **不能**；需重建 | §7.6 |
| L1–L6 | 能（settle 成功） | §6.1 |

---

## 十、测试矩阵

### 10.1 保留 T01–T72

T01–T52（R4–R6）与 T53–T72（R7）**保留**，语义不变。由于 R8 改用 `ServiceState` + `Txn`，这些测试的**调用方式不变**（公开 API 不变），但**实现观察点**改变（不再有 `_starting`、`_running`、`_records` 直接访问）。凡测试直接读这些私有属性的，改为读公开读入口（`starting_plan()`、`running_plan()`、`records()`）；这是**测试适配**，不允许改变断言语义。

### 10.2 新增 T73–T86

| 用例 | 输入 / 注入点 | 预期断言（设计保证） |
|---|---|---|
| **T73** | 注入阶段 B 检查点前 `ev.set()`；launcher 断言零调用 | 返回 `(cancelled_plan, record)`；`record.started_at is not None`；`record.started_at <= record.finished_at`；`records() == (record,)` → §5.1 P0-1 |
| **T74** | 直接构造 `Txn(kind="start_cancelled", put_plans=(running_tmp(v6), cancelled(v7)))`，base 为 `authorized(v5)` | `_apply` 成功；`plan(pid).version == 7` 且状态 cancelled；`staged` 中间体 `running_tmp` 从未发布 → §3.3 |
| **T75** | 同上，但 `cancelled` 改为从 v5 直接 `with_state`（v6、cancelled）→ 版本/边不合 | `_apply` 抛 `invalid_transition`；旧状态不变 → §3.3 + TRANSITIONS 未改 |
| **T76** | 静态 + 运行时：检查 `CommandRunService` 的每个写入口都在 `_apply` 内发布；对每个 kind 记录调用 | 所有 15 个 kind 均有调用入口；无直接写 `_state` → §3.5、§3.6 |
| **T77** | SlowIdentity（300ms sleep）；authorize 进行中调用 `cancel_current` | 返回 `False`；authorize 正常完成；`authorized_plan()` 为该计划 → P0-4 |
| **T78** | 同上，调用 `stop_all` | 返回 None；authorize 结果不变；无记录 → P0-4 |
| **T79** | Launcher 在 `launch` 中抛普通 `Exception`（`raw` 从未赋值） | 返回 `(failed_plan, record)`；无 `UnboundLocalError`；记录 1 条 → §6.2 |
| **T80** | Launcher 返回 `None` / 返回无 `wait` 的对象 / 返回 `wait=42` | 三种均得到 `failed`/`command_process_failed`；message 含 `invalid handle`；记录 1 条 → §6.2 |
| **T81** | 构造 `ServiceState` 使 `running=claim` 但 `plans` 中没有该 id；调用 `finish_run` | 不抛未捕获异常；`service_state() == (True, "running claim without plan")`；`running_plan()` 仍返回 None（plan 缺失）→ §4.1 判定 3 |
| **T82** | `running=claim` 但计划状态为 `finished`；调用 `finish_run` | `service_state()[0] is True`；记录不增 → §4.1 判定 4 |
| **T83** | 使服务 poisoned；调用 `cancel_current` 与 `stop_all` | 均 `False`；`service_state()[0] is True`；事件未被 set（用探测 Event 断言）→ §7.4 |
| **T84** | monkeypatch `RunRecord` 构造在该次调用抛 `RuntimeError`；调用 `finish_run` | `running_plan()` 仍非 None、计划仍 running、`records()` 不变；解除 patch 后再次 `finish_run` 成功且恰 1 条 → F7a/F7b |
| **T85** | emergency：`wait` 抛 `KeyboardInterrupt`，且 `_settle_running` 中 `RunRecord` 构造抛错 | 传播的仍是 `KeyboardInterrupt` 原对象；`service_state()[0] is True`；`records()` 不增 → F7d/F7e |
| **T86** | 对 §3.5 的 15 个 kind 逐一检查：有定义、有调用入口、有至少一个测试覆盖 | 全部 ✅ → §3.5 |

### 10.3 B2-A 测试兼容性

| 测试 | R8 影响 | 结论 |
|---|---|---|
| `test_22`（`started_at >= plan.updated_at`、`started_at <= finished_at`） | §5.3 语义保持 | **兼容**，T73 固化 |
| `test_1`（16 线程并发） | R8 阶段 A 的 `_apply(reserve_start)` 在锁内一次成功；`command_busy` 码不变 | **兼容** |
| `test_12/12b/13/13b/15`（快照生命周期） | 新授权过期旧授权合并为 `authorize_supersede`；快照删除与开放时间删除同时发生 | **兼容**（语义相同，发布点更少） |
| `test_11`（D2 拒绝） | 阶段 B 返回 `GUARD`（无计划迁移） | **兼容** |
| `test_6/6b/7/8/9`（守卫拒绝） | `_refuse` 在锁内发布终态然后抛码 | **兼容** |

---

## 十一、剩余风险

| # | 风险 | 状态 |
|---|---|---|
| R-TOCTOU-W2 | 复验 → exec 窗口 | **已知接受**；B2-B 评审 POSIX fd 执行 |
| R-LAUNCH-RESOURCE | launch 抛错时进程是否已创建未知 | launcher 实现负责；记录 message 标注 |
| R-POISON-RECOVERY | poisoned 后只能重建 | 会话态，可接受 |
| R-LAUNCH-INVALID-HANDLE | launcher 违约返回无效句柄 | L3 已处理；无法回收其进程 |
| R-AUTH-BUSY | AUTH 期间 start_run 得到 `command_busy` 而非授权类码 | 兼容 B2-A 的 busy 语义；B2-B 可细化 |
| R-EDIT-TWO-STEP | `edit_args` 由两个 `_apply` 组成 | 同一锁内连续两次，对外不可见中间态；失败时旧计划已过期（B1 语义） |
| R-RECLAIM-SLOW-THREAD | 慢线程被回收后重试 | 安全失败 |
| R-OPEN-SINCE-MEMORY | 重建后回退 `updated_at` | 会话态 |
| R-LOCK-STARVATION | RLock 非公平 | 临界区 O(1) |
| R-LEASE-TUNING | 60 s 经验值 | B2-B 真机校准 |
| R-GUI-NOT-WIRED | 尚无 UI 调用方 | B3 接入 |
| R-CANCEL-IN-B | 阶段 B 取消仅检查点生效 | 最坏 = 单次 I/O（<40 ms） |
| R13 | 0xC0000409 | 既有登记 |

---

## 十二、一致性交叉检查

| # | 检查项 | 方法 | 结论 |
|---|---|---|---|
| 1 | `ServiceState` 与 `Txn` 字段一致 | 表 §2.1 vs §3.1 | ✅ 同名同义；`Txn` 有 `UNSET` 语义，`ServiceState` 无 |
| 2 | `Txn` kind 全部定义 | §3.5 15 种 | ✅ |
| 3 | 每个 kind 有调用入口 | §3.6 表 | ✅；`edit` 为 `edit_args` 的第二步 |
| 4 | 每个写入口经 `_apply` | §3.6 全覆盖；`_move` 标记为“只构造、不发布” | ✅ |
| 5 | 迁移符合 TRANSITIONS | `_apply` 第 (3) 步逐边校验 | ✅ |
| 6 | `RunRecord` 在发布前完整构造 | `_record_for` 唯一入口；§4.2、§5.1 | ✅ |
| 7 | `started_at` 统一语义 | §5.3 | ✅ |
| 8 | `cancel_token` 与任务所有权一致 | §8.1、§8.2 的 token 校验 | ✅ |
| 9 | poisoned 规则统一 | §4.1 判定表 ≡ §7.2 进入条件；§7.4 ≡ §8.2 | ✅ |
| 10 | 每个失败场景有最终状态 | §9.1–§9.4 | ✅ |
| 11 | 每个测试对应设计保证 | §10.2 末列 | ✅ |
| 12 | 无未定义字段/方法/kind | 伪代码逐行比对 §2.1、§3.1、§3.5、§5.4、§6.2 | ✅ |

---

## 十三、R8 是否满足进入人工最终验收的条件

**结论：建议进入人工最终验收。**

| 评审项 | 关闭情况 |
|---|---|
| **P0-1** `started_at` 与记录发布 | ✅ 单一 `started_at`（prepare 第一行）；记录全字段在 Txn 内；取消分支只发布一次；删除 `_rewrite_record_start`；`test_22` 兼容性分析 + T73 |
| **P0-2** 多步迁移校验 | ✅ 临时 `plans` 字典累加；版本连续；逐边过现表；完整 AUTHORIZED→RUNNING→CANCELLED 验算表；`TRANSITIONS` 未改；T74/T75 |
| **P0-3** 写入口全覆盖 | ✅ 21 个入口 / 17 个内部或外部写路径；15 个 kind 正式定义；完整映射表；无绕过；T76/T86 |
| **P0-4** AUTH 取消语义 | ✅ 方案 A：AUTH 不登记取消；`cancel` 与预留分离；True/False 精确；并发组合表；线性化点表；时序图；T77/T78 |
| **P1-1** raw 初始化与 handle 验证 | ✅ `raw = None`；`_validate_handle` 三种违约；`finally` 无 `UnboundLocalError`；清理不覆盖原 `BaseException`；T79/T80 |
| **P1-2** 收敛一致性 | ✅ 五分类判定表；§4 与 §7 引用同一表；T81/T82 |
| **P1-3** poisoned 下的取消 | ✅ 不读、不 set、返回 False、不改状态；T83 |
| **P1-4** 失败恢复 | ✅ 五情形表（F7a–F7e）逐项给 `_running`/计划/记录/poisoned/重试/防永久 RUNNING/资源；T84/T85 |

**已知未解决项**：R-TOCTOU-W2、R-LAUNCH-RESOURCE、R-POISON-RECOVERY（均登记，前者为接受风险）。

---

## 十四、本轮边界确认

- 只新增本设计文档 `docs/reports/F4_B2_B1_TECH_DESIGN_R8.md`。
- **未修改任何代码**：`app/`、`tests/` 零改动。
- **未执行 Git 写操作**；`stash` 原样。
- **未启动真实进程、未安装依赖**。
- B1 六源零修改、`RunRecord` 字段不变、`TRANSITIONS` 不变、W2 登记、真实进程关闭均保持。

R8 设计完成，立即停止，等待人工最终评审；未经批准不开始编码，不进入 B2-B。
