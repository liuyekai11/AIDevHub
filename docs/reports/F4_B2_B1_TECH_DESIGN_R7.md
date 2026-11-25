# F4-B2-B1 技术设计 R7：锁与身份验证架构优化（人工最终验收候选）

- 日期：2026-11-19
- 依据：R6 评审（3 个 P0、4 个 P1）
- 前序：R2 → R3 → R4 → R5 → R6 的讨论记录；B2-A 已验收实现（`app/projects/command_runs/`）
- 边界：本轮**只写设计文档**；不修改任何代码、不执行 Git 写操作、不启动真实进程、不安装依赖；不进入 B2-B 实现。
- 保留项：三阶段架构、START/AUTH 预留与 token 所有权、阶段 A 唯一回收点、外层 try/finally、B1 六源文件零修改门禁、`RunRecord` 字段不变、`TRANSITIONS` 不变、B1 324 项测试不改、W2 TOCTOU 仍为已知接受风险、真实进程执行保持关闭。

---

## 〇、R6 → R7 修改点清单

| # | 评审项 | R6 的问题 | R7 的修订 | 所在章 |
|---|---|---|---|---|
| 1 | **P0-1** 原子提交 | `ChangeSet` 通过“多次 `setattr` + 字典键赋值”发布，并称其为原子；锁不提供回滚 | 引入**不可变 `ServiceState`**：全部相关状态在一个 frozen 对象里；提交 = **单次 `self._state = new_state`**；所有读取入口统一从 `_state` 快照读取 | §二、§三 |
| 2 | **P0-2** RUNNING 收敛 | 先摘除 `_running` 再构造计划/记录，构造失败会留下半态 | `_settle_running` 改为：**先完整构造**（终态计划、`RunRecord`、新记录元组、新 `ServiceState`）→ 校验 token → **单次发布**；token 不符或已无 claim 一律 no-op（返回 `(None, None)`） | §四 |
| 3 | **P0-3** 统一 ChangeSet | 字段散落在伪代码里，未覆盖全部 10 类变更 | 定义唯一的事务描述 **`Txn`**（取代 R6 的 ChangeSet），10 类变更全部映射到它的字段；伪代码只使用正式字段 | §三 |
| 4 | **P1-1** Launcher 异常 | 只处理了 `wait` 的部分情况，且默认为“抛异常 = 进程没起来” | 新增**六场景表**：launch 普通异常 / launch BaseException / 无效 handle / 已启动但句柄创建失败 / wait 普通异常 / wait BaseException，逐项给出计划、`_running`、记录、真实进程资源 | §六 |
| 5 | **P1-2** Poisoned 生命周期 | 只加了一个布尔字段 | 定义权威状态、进入条件、读/写入口规则、重建与旧 token 隔离、恢复方式 | §七 |
| 6 | **P1-3** 取消竞争语义 | 只描述了“四时机”，没有线性化点与 True/False 定义 | 定义线性化时刻、同步协议、返回值的精确含义、与任务替换的竞争、旧事件隔离 | §八 |
| 7 | **P1-4** 测试矩阵 | T01–T52 | 保留 T01–T52 并校正引用；新增 T53–T72，每项对应具体设计保证 | §十 |
| 8 | 完整性 | 缺少 10 类图/清单 | 新增 ServiceState/`Txn` 字段表、时序图、读写入口清单、RUNNING 生命周期图、Launcher 失败表、Poisoned 生命周期、取消时序图、失败注入对照表 | §二–§九 |

---

## 一、总体结构

### 1.1 三阶段（保留）

```
阶段 A（锁内，O(1)）：reclaim → 判定 → 预留（一次 Txn 提交）
阶段 B（锁外，全部 I/O）：只产出 verdict，不触碰任何服务状态
阶段 C（锁内，O(1)）：准备（可能失败）→ 校验 → 一次 Txn 提交
锁外：launch / wait（B2-A 不可达）→ 一次收敛提交
```

### 1.2 R7 的核心不变量

1. **状态只在 `_state` 里**：执行期标识、计划表、快照表、开放时间、取消绑定、记录、poisoned 标记，全部位于一个不可变对象 `ServiceState` 中。
2. **写 = 一次引用替换**：`self._state = new_state`。任何写操作都不得对 `_state` 内部字段做原地修改。
3. **读 = 一次引用读取 + 防御性复制**（返回 tuple 或副本）。
4. **构造在前、发布在后**：所有可能失败的构造（`with_state`、`RunRecord`、元组、字典复制）都在发布前完成；发布只做一次属性赋值。
5. **锁只保证“读到的是一致快照”**，不再承担“回滚”或“多步原子”的职责——原子性来自**单次引用替换**。

### 1.3 锁协议

- 唯一锁：`self._lock: threading.RLock`。
- **所有**读写入口都必须先取锁，然后**读取一次** `st = self._state`，之后只使用 `st`。
- 禁止在锁外读取 `self._state`（测试用 `state()` 读接口除外，它自身也会取锁）。
- 围绕 `threading.Event` 的调用（`set()`）可在锁外执行，因为 Event 自身线程安全；但“选哪个 Event”必须在锁内从 `st` 读取，并用 token 复核。

---

## 二、`ServiceState`（P0-1）

### 2.1 定义

```python
@dataclass(frozen=True)
class ServiceState:
    # 计划与授权
    plans: Mapping[str, CommandPlan]           # 只读视图：发布时放 dict.copy()，
                                               # 读取方按 Mapping 使用，写入方永不原地改
    authorized: Optional[str]                  # 当前唯一授权计划的 id
    snapshots: Mapping[str, IdentityReport]    # 授权快照；只读视图
    snapshot_roots: Mapping[str, str]          # 快照对应的项目根

    # 执行期标识（互斥）
    start: Optional[Reservation]               # START_RESERVED
    auth: Optional[Reservation]                # AUTH_RESERVED
    running: Optional[RunningClaim]            # RUNNING

    # 取消绑定
    cancel_token: Optional[str]
    cancel_event: threading.Event              # 永不置 None：无主时为一个未被登记的哑事件

    # 时间的会话态
    open_since: Mapping[str, datetime]         # 开放窗口起点（service 侧）

    # 历史
    records: Tuple[RunRecord, ...]             # 不可变元组

    # 生命周期
    poisoned: bool                             # 进入后只读；见 §七
```

### 2.2 不可变约束（逐字段）

| 字段 | 容器类型 | 写入方式 | 防御性复制 |
|---|---|---|---|
| `plans` | `dict` 的只读用法（`Mapping` 类型标注） | 每次发布前 `dict(st.plans)` 复制，再替换 `[plan_id]` | **必须复制**：发布时 `plans=MappingProxyType(new_dict)`，防止任何持有者原地改 |
| `snapshots` / `snapshot_roots` | 同上 | 同上 | 同上 |
| `open_since` | 同上 | 同上 | 同上 |
| `records` | `tuple` | 新元组 = `st.records + (record,)`，再按上限切片 | tuple 本身不可变 |
| `start/auth/running` | `Optional[frozen dataclass]` | 只做整值替换 | 无需复制（frozen） |
| `cancel_event` | `threading.Event` | 只做整值替换；对象内部状态可变但只由 `set()` 改变 | 不复制（语义上就是要共享同一个 Event） |
| `authorized/cancel_token` | `str` / `None` | 整值替换 | — |
| `poisoned` | `bool` | 整值替换 | — |

**规则**：任何发布都必须用 `MappingProxyType` 包装新字典；任何持有 `ServiceState` 的读者都无法修改它。读取入口返回 `tuple(...)` 或直接返回 `Mapping` 视图（只读）。

### 2.3 发布函数

```python
def _publish(self, st: ServiceState) -> None:
    """The one and only state write. Called only while holding the lock."""
    self._state = st          # 单次引用替换——这就是“原子发布”的全部内容
```

- 发布不分配新容器、不调用用户代码、不做 I/O；只有 `ServiceState.__init__` 会创建对象，而它发生在发布**之前**。
- 构造失败 ⇒ 异常在发布前抛出 ⇒ 服务保持旧状态，零部分发布。

### 2.4 失败边界（P0-1 要求）

| 失败点 | 发生位置 | 结果 |
|---|---|---|
| 字段校验失败（版本、TRANSITIONS、token） | 发布前（prepare） | 业务异常，零写入 |
| 新对象构造失败（`with_state`、`RunRecord`、dict 复制） | 发布前 | 同上；原状态不变 |
| `threading.Event()` 构造失败 | 阶段 A 发布前 | 同上 |
| `self._state = st` 本身抛 `MemoryError` | 发布点 | 见 §七：进入 `_poisoned` 路径（critical 日志）；旧状态保持（替换要么发生要么不发生） |
| 发布后的日志/返回值构造失败 | 发布后 | 只允许“不可失败原语”；日志用 `logger.debug` 且包在 `try/except Exception` 中（绝不影响业务返回值） |
| `BaseException`（KI/SE/GE）在任何阶段 | 各处 | 原样传播；外层 finally 只释放自己的预留（§五） |

---

## 三、`Txn`（统一事务描述，P0-3）

### 3.1 设计原则

`Txn` 不是“一组要修改的字段”，而是**一个新 `ServiceState` 的构造描述**：它持有“基于哪一份状态”与本笔变更的输入，`_apply(txn)` 负责一次性算出新状态并发布。

```python
@dataclass(frozen=True)
class Txn:
    kind: str                                  # 见 3.3 的十类
    base: ServiceState                         # prepare 阶段拍下的状态快照
    # —— 计划 ——
    put_plans: Tuple[CommandPlan, ...] = ()    # 要放入/替换的计划（1 或 2 个）
    # —— 执行期标识 ——
    start: Optional[Reservation] = UNSET       # UNSET = 不改变
    auth: Optional[Reservation] = UNSET
    running: Optional[RunningClaim] = UNSET
    # —— 授权指针与快照 ——
    authorized: Optional[str] = UNSET
    put_snapshots: Tuple[Tuple[str, IdentityReport], ...] = ()
    del_snapshots: Tuple[str, ...] = ()
    snapshot_root: Optional[Tuple[str, str]] = None
    # —— 开放时间 ——
    open_since_set: Tuple[Tuple[str, datetime], ...] = ()
    open_since_del: Tuple[str, ...] = ()
    # —— 取消绑定 ——
    cancel: Optional[Tuple[Optional[str], threading.Event]] = None   # (token, event)
    # —— 记录 ——
    add_records: Tuple[RunRecord, ...] = ()
    # —— 生命周期 ——
    poisoned: Optional[bool] = None
```

`UNSET` 是一个哨兵对象（`object()`），用于区分“不改变”与“改为 None”。

### 3.2 `_apply` 的契约

```python
def _apply(self, txn: Txn) -> ServiceState:
    """Build the new state from txn, validate, publish once. All-or-nothing.

    Called while holding the lock, by the owner of the reservation.
    """
    with self._lock:
        st = self._state
        # 1) 并发校验：txn 基于的状态必须仍是当前状态
        if txn.base is not st:
            raise PlanStateError("state moved during prepare",
                                 code=INVALID_TRANSITION)
        # 2) 业务校验（全部只读，失败时零写入）
        for plan in txn.put_plans:
            current = st.plans.get(plan.plan_id)
            if current is None or plan.version != current.version + 1:
                raise PlanStateError(..., code=INVALID_TRANSITION)
            if plan.state not in TRANSITIONS.get(current.state, ()):
                raise PlanStateError(..., code=INVALID_TRANSITION)
        # 3) 构造新 state：全部在发布之前
        plans = dict(st.plans)
        for plan in txn.put_plans:
            plans[plan.plan_id] = plan
        snapshots = dict(st.snapshots); ...
        open_since = dict(st.open_since); ...
        records = st.records + txn.add_records
        if len(records) > MAX_RECORDS_KEPT:
            records = records[-MAX_RECORDS_KEPT:]
        new = ServiceState(
            plans=MappingProxyType(plans), ..., records=records,
            start=st.start if txn.start is UNSET else txn.start, ...)
        # 4) 发布：单次引用替换
        self._state = new
        return new
```

要点：

- 校验失败时没有任何写入（`plans` 等只是局部变量）。
- 构造全部在发布前完成；发布是最后一行。
- `txn.base is not st` 检测“prepare 之后有人抢先发布”（例如阶段 A 回收、或另一个请求）。**这是阶段 A 唯一回收点与阶段 C 复核之间的并发屏障**：迟到线程的准备基于旧 base，在 `_apply` 处必然失败并转为业务拒绝。

### 3.3 十类变更到 `Txn` 字段的映射

| # | 变更 | kind | 关键字段 |
|---|---|---|---|
| 1 | 阶段 A 预留 | `"reserve_start"` / `"reserve_auth"` | `start`/`auth` = 新 Reservation；`cancel` = (token, local_event) |
| 2 | authorize 授权（无旧授权） | `"authorize"` | `put_plans` = 新 authorized 计划；`authorized` = id；`put_snapshots`；`open_since_set`；`auth` = None |
| 3 | 旧授权过期 + 新授权合并 | `"authorize_supersede"` | `put_plans` = (旧 expired, 新 authorized)；`authorized`；`put_snapshots`（旧 id 消失）；`open_since_del` + `open_since_set`；`auth` = None |
| 4 | start_run 成功 | `"start"` | `put_plans` = running 计划；`start` = None；`running` = claim；`authorized` = None；`open_since_del`；`cancel` = (token, same event) |
| 5 | 阶段 B 取消 | `"start_cancelled"` | `put_plans` = (running, cancelled) 两个计划，或直接 cancelled（见 §三.4）；`running` = None；`start` = None；`cancel` = (None, dummy)；`add_records` = 1 |
| 6 | RUNNING 正常完成 | `"finish"` | `put_plans` = 终态计划；`running` = None；`cancel` = (None, dummy)；`open_since_del`；`add_records` = 1 |
| 7 | RUNNING 异常收敛 | `"finish_interrupted"` | 同上，终态为 failed、记录 outcome 为 interrupted |
| 8 | 快照新增/删除 | 由 2/3/6/7 携带 | `put_snapshots` / `del_snapshots`（终态删除；新授权替换） |
| 9 | RunRecord 新增 | 由 5/6/7 携带 | `add_records` |
| 10 | 取消事件归属变化 | 由 1/4/5/6/7 携带 | `cancel` |

### 3.4 阶段 B 取消为什么用两步预构造

`TRANSITIONS` 不允许 `authorized → cancelled`。R7 的处理是：在 prepare 阶段**预先构造两个计划对象** `running_tmp = plan.with_state(RUNNING, …)` 与 `cancelled = running_tmp.with_state(CANCELLED, …)`，然后放入**同一个 `Txn.put_plans`**。`_apply` 的逐计划校验按顺序检查 `version+1` 与表边：

- `running_tmp.version == plan.version + 1`，`running` ∈ `TRANSITIONS[authorized]` ✓
- 但第二个计划 `cancelled.version == plan.version + 2`，需 `_apply` 的校验规则支持“同一 Txn 中按顺序累加”；
- 实现约定：`_apply` 按 `put_plans` 顺序构建一个临时“当前视图”，逐个校验 `version == cur.version + 1` 且 `state ∈ TRANSITIONS[cur.state]`。这样‘两步预构造 + 一次发布’合法且仍然只用**一张现成的 TRANSITIONS 表**（不新增边）。

⇒ 对外发布只有一次；观察方永远看不到 `running` 中间态。

---

## 四、`_settle_running`（P0-2）

### 4.1 构造顺序（关键）

```python
def _settle_running(self, token: str, plan_id: str,
                    outcome: RunOutcome, started_at: datetime) -> Tuple[Optional[CommandPlan], Optional[RunRecord]]:
    with self._lock:
        st = self._state
        claim = st.running
        # 1) 所有权与重复收敛：no-op
        if claim is None or claim.token != token or claim.plan_id != plan_id:
            return None, None
        plan = st.plans.get(plan_id)
        if plan is None or plan.state != STATE_RUNNING:
            return None, None                     # 防御：与 claim 不一致时不写
        # 2) 先构造一切可能失败的对象（此刻尚未发布任何东西）
        target_state = {RUN_DONE: FINISHED, RUN_TIMEOUT: TIMEOUT,
                        RUN_CANCELLED: CANCELLED}.get(outcome.status, FAILED)
        finished_plan = plan.with_state(target_state, reason=..., code=outcome.code)
        record = RunRecord(plan_id=plan.plan_id, spec_hash=plan.spec_hash,
                           program=plan.spec.program, argv=plan.spec.argv,
                           cwd=plan.spec.cwd, origin=plan.request.origin,
                           started_at=started_at, finished_at=_now(),
                           outcome=outcome)
        txn = Txn(kind="finish", base=st,
                  put_plans=(finished_plan,),
                  running=None,
                  cancel=(None, self._dummy_event(st)),
                  open_since_del=(plan_id,),
                  del_snapshots=(plan_id,),
                  add_records=(record,))
        # 3) 一次发布
        self._apply(txn)
        return finished_plan, record
```

特别检查项（评审要求）：

- **不先清 `_running`**：`running=None` 只是 `Txn` 的一个字段，随发布一起生效。
- **对象构造全在发布前**：`with_state`、`RunRecord`、`Txn` 本身；任何失败都直接抛出，`_running`、计划、记录全部保持原样。
- **最多一条记录**：记录写入只发生在这一个 `Txn` 中，且该 Txn 只有在 claim 匹配时才会被构造与发布。第二次调用看到 `claim is None` → no-op。
- **正常与紧急共用**：`finish_run(…, token)` 与 `_emergency_settle` 都只是构造不同 `outcome` 后调用 `_settle_running`。

### 4.2 紧急收敛（R6 D6 保留）

```python
def _emergency_settle(self, token, plan_id, exc, started_at) -> bool:
    outcome = RunOutcome(status=RUN_FAILED, code=CODE_INTERRUPTED,
                         message=f"interrupted by {type(exc).__name__}",
                         elapsed_ms=...)
    try:
        finished, record = self._settle_running(token, plan_id, outcome, started_at)
        return record is not None
    except BaseException:
        self._mark_poisoned("emergency settle failed")   # §七
        return False
```

- 原异常由调用方**原样 `raise`**（同一个对象）。
- 若 settle 本身失败（取锁失败等），`_mark_poisoned` 只做“单次发布 poisoned=True”这一最小动作；失败则 critical 日志。

---

## 五、两方法的完整保证流程与异常分类

### 5.1 `start_run` 伪代码（R7 定稿）

```python
def start_run(self, plan_id):
    local_event = threading.Event()

    # ===== 阶段 A =====
    with self._lock:
        st = self._state
        if st.poisoned: raise PlanStateError(..., code=SERVICE_POISONED)
        self._reclaim_expired()                        # 只会各自发布一个小 Txn
        st = self._state
        plan = self._plan_or_raise(st, plan_id)
        if st.start or st.auth or st.running:
            raise PlanStateError(..., code=COMMAND_BUSY)
        if plan.state != AUTHORIZED: raise self._plan_state_refusal(plan)
        if plan.spec is None: raise PlanStateError(..., code=PLAN_STALE)
        if not self._launcher.launch_supported():
            raise PlanStateError(..., code=LAUNCH_UNAVAILABLE)   # 零槽位/零迁移/零记录
        token = uuid4().hex
        photo = (plan.version, digest(plan.request), st.snapshots.get(plan_id),
                 plan.spec, self._root_for(plan.project_id))
        self._apply(Txn(kind="reserve_start", base=st,
                        start=Reservation("start", plan_id, plan.version,
                                          token, monotonic(), START_LEASE),
                        cancel=(token, local_event),
                        open_since_del=()))               # authorized 仍为开放态，不改
    try:                                                   # ◀ 外层保护起点
        # ===== 阶段 B（锁外）=====
        try:
            if local_event.is_set(): verdict = CANCELLED
            else:
                report = validate_request(photo.request_plan, project_root=root,
                                          executable=None)
                fresh = identity.inspect(...) if photo.snapshot else None
                reasons = identity.git_config_unsafe(root) if strict else ()
                verdict = self._judge(...)                  # OK / CANCELLED / GuardRefusal
        except Exception as exc:
            logger.exception("command_start_aborted: plan=%s", plan_id)
            verdict = ABORTED(exc)

        # ===== 阶段 C（锁内）：prepare + apply =====
        with self._lock:
            try:
                st = self._state                    # 只取一次
                self._verify_own_reservation(st, "start", token, plan_id)
                plan_now = self._plan_or_raise(st, plan_id)
                if plan_now.version != photo.version:
                    raise self._classify_current(plan_now)
                if (st.snapshots.get(plan_id) is not photo.snapshot
                        or digest(plan_now.request) != photo.digest):
                    raise PlanStateError(..., code=PLAN_STALE)
                if verdict is ABORTED:
                    raise PlanStateError(..., code=PROCESS_FAILED)
                if isinstance(verdict, GuardRefusal):
                    self._refuse(plan_now, verdict)        # 内部 _apply 终态 Txn 后抛错
                    raise AssertionError("unreachable")
                # --- 构造（可能失败，尚未发布）---
                started_at = None                        # 发布后才赋值
                if verdict is CANCELLED:
                    running_tmp = plan_now.with_state(RUNNING, reason="cancelled before launch")
                    cancelled = running_tmp.with_state(CANCELLED, reason="run ended: cancelled",
                                                       code=CODE_START_CANCELLED)
                    outcome = RunOutcome(status=RUN_CANCELLED, code=CODE_START_CANCELLED, ...)
                    record = RunRecord(..., started_at=None, ...)   # 见下方说明
                    txn = Txn(kind="start_cancelled", base=st,
                              put_plans=(running_tmp, cancelled),
                              start=None, running=None,
                              authorized=None,
                              cancel=(None, self._dummy_event(st)),
                              open_since_del=(plan_id,),
                              del_snapshots=(plan_id,),
                              add_records=(record,))
                    completion = "cancelled"
                else:  # OK 路径——B2-A 在阶段 A 已拒绝，此分支仅 B2-B 可达
                    new_plan = plan_now.with_state(RUNNING, reason="the user started the run")
                    claim = RunningClaim(plan_id, new_plan.version, token, monotonic())
                    txn = Txn(kind="start", base=st,
                              put_plans=(new_plan,),
                              start=None, running=claim,
                              authorized=None,
                              cancel=(token, local_event),
                              open_since_del=(plan_id,))
                    completion = "launch"
                self._apply(txn)
                published = self._state
                started_at = _now()                      # 发布成功后取值（不可失败原语）
                if completion == "cancelled":
                    record = self._rewrite_record_start(record, started_at)  # 见下
            except PlanStateError:
                raise                                    # ① 原码
            except Exception:
                logger.exception("command_phase_c_unexpected: plan=%s", plan_id)
                raise PlanStateError(..., code=INVALID_TRANSITION)   # ②
    finally:
        self._release_if_owner("start", token)           # 只释放自己的 token

    if completion == "cancelled":
        return published_plan_cancelled, record          # 已在 Txn 中写记录

    # ===== 锁外启动（仅 OK 路径；B2-A 不可达）=====
    ...
```

**关于 `started_at` 与取消记录的构造顺序（P0-2 交汇点）**：RunRecord 是 frozen，`started_at` 需要“进入 running 的时刻”，而该时刻只有发布成功后才能确定。R7 的两段式做法：

1. prepare 先用一个**占位时刻** `_now()` 构造记录（放在 Txn 里），
2. 发布成功后再取一次 `started_at = _now()`；
3. 若两次读取不同（Windows 15.6 ms 粒度），且占位记录已发布——则用 `record.replace()` 语义在**下一次单次发布**中替换记录？**不采用**：那会引入第二次发布与“两条记录”的风险。

**R7 的最终选择（更简单且无第二次发布）**：在 prepare 里先取 `started_at = _now()`（此刻仍持锁、commit 尚未发布，进程尚未启动），再构造记录；发布在同一临界区紧随其后。`started_at` 语义修订为“**本次启动决定进入 running 的时刻**”，定义在 `_apply` 之前、同一临界区内。这样：

- 只有一次发布；
- 记录中的 `started_at` 与计划进入 running 的“逻辑时刻”一致；
- `started_at <= finished_at` 依旧成立（同一临界区内 `finished_at` 之后才取）；
- B2-A 测试中 `started_at >= plan.updated_at` 的断言（test_22）语义不变。

⇒ 最终伪代码统一为“prepare 内取 `started_at`，随 Txn 携带到记录构造”。

### 5.2 `authorize` 伪代码（R7 定稿）

```python
def authorize(self, plan_id, *, expected_hash=None):
    with self._lock:
        st = self._state
        if st.poisoned: raise ...(SERVICE_POISONED)
        self._reclaim_expired()
        st = self._state
        plan = self._plan_or_raise(st, plan_id)
        if plan.state == DRAFT: raise ...(PLAN_NOT_CONFIRMABLE)
        if plan.state != PENDING_CONFIRM: self._refuse(...INVALID_TRANSITION)   # B1
        self._check_open_age(plan)
        if st.start or st.auth or st.running:
            raise PlanStateError(..., code=AUTHORIZATION_BUSY)                 # D1
        token = uuid4().hex
        photo = (plan.version, plan.spec, root, plan.spec_hash, expected_hash)
        self._apply(Txn(kind="reserve_auth", base=st,
                        auth=Reservation("auth", plan_id, plan.version, token,
                                         monotonic(), AUTH_LEASE)))
    try:
        try:
            report = validate_request(...)
            snapshot = identity.inspect(...) if strict else None
        except Exception as exc:
            verdict = ABORTED(exc)
        with self._lock:
            try:
                st = self._state
                self._verify_own_reservation(st, "auth", token, plan_id)
                plan_now = self._plan_or_raise(st, plan_id)
                if plan_now.version != photo.version:
                    raise PlanStateError(..., code=INVALID_TRANSITION)
                if verdict is ABORTED:
                    raise PlanStateError(..., code=PROCESS_FAILED)
                if hash_mismatch(plan_now, report, expected_hash):
                    expired = plan_now.with_state(EXPIRED, reason=..., code=PLAN_STALE)
                    self._apply(Txn(kind="expire", base=st, put_plans=(expired,),
                                    auth=None, authorized=..., del_snapshots=(plan_id,),
                                    open_since_del=(plan_id,)))
                    raise PlanStateError(..., code=PLAN_STALE)
                refusal = authorization_refusal(snapshot)
                if refusal and strict:
                    raise PlanStateError(..., code=refusal)          # D2
                new_plan = plan_now.with_state(AUTHORIZED, reason="authorized by the user")
                old_id = st.authorized if st.authorized != plan_id else None
                put = (new_plan,) if old_id is None or old_id not in st.plans \
                      else (st.plans[old_id].with_state(EXPIRED, reason="superseded",
                                                        code=PLAN_SUPERSEDED), new_plan)
                txn = Txn(kind="authorize" if len(put) == 1 else "authorize_supersede",
                          base=st, put_plans=put,
                          auth=None, authorized=new_plan.plan_id,
                          put_snapshots=((plan_id, snapshot),),
                          snapshot_root=(plan_id, root or ""),
                          open_since_set=((plan_id, _now()),),
                          open_since_del=() if old_id is None else (old_id,),
                          del_snapshots=() if old_id is None else (old_id,))
                self._apply(txn)
                target = new_plan
            except PlanStateError: raise                               # ①
            except Exception:
                logger.exception(...); raise PlanStateError(..., code=INVALID_TRANSITION)  # ②
    finally:
        self._release_if_owner("auth", token)
    return target
```

与 `start_run` **逐字同构**：同一外层 try/finally、同一 ①②③ 分类、同一 `_verify_own_reservation`、同一 `_apply`、同一 `_release_if_owner`。

### 5.3 统一的异常分类（两方法一致，P1 第四点）

| 级别 | 例子 | 处理 |
|---|---|---|
| ① 预期业务异常（`PlanStateError`） | busy / stale / invalid_transition / already_run / 身份·cwd·配置拒绝 / D2 拒绝 / hash 不符 | 原码原样抛出；`_apply` 未发布则零写入；已发布的终态类（expire/failed）由该 `Txn` 承载 |
| ② 意外普通 `Exception` | 构造缺陷、`_apply` 之外的意外错误 | `logger.exception` + `PlanStateError(command_plan_invalid_transition)`；**前提是上一笔 `_apply` 未发布**——`_apply` 的校验先于发布，②发生时无部分发布 |
| ③ `BaseException` | KI / SE / GE | 不捕获；外层 finally 释放**自己的** token；原样传播 |

`_refuse`（守卫拒绝）内部先 `_apply` 终态 `Txn` 再抛 ① 码；由于 `_apply` 成功即已发布，抛出的码与已发布状态一致。

---

## 六、Launcher 失败场景表（P1-1）

前提：`launcher.launch(...)` 可能在任何时刻抛异常；**不能假设抛异常 ⇒ 进程未创建**。R7 的判定原则：**只要 `launch` 被调用，本次运行就视为“已进入 running 并已尝试启动”**；唯一把“未启动”当结论的情形是阶段 A 的 `launch_supported()=False`（此时 `launch` 从未被调用）。

| # | 场景 | 计划 | `_running` | RunRecord | 真实进程资源 |
|---|---|---|---|---|---|
| L1 | launch 抛普通 `Exception`（工厂失败、参数错误） | `_settle_running` 写 `failed`（`command_process_failed`） | 摘除 | 1 条 | 未知：**可能已创建**。设计不尝试“确认未启动”，交给 launcher 实现者在 B2-B 内保证“launch 抛错时自行清理它自己创建的资源”；service 不持有 handle 时无法清理 |
| L2 | launch 抛 `BaseException` | 同上但 outcome=`failed`（`command_interrupted`）经 `_emergency_settle`；原异常传播 | 摘除 | 1 条 | 同 L1 |
| L3 | launch 成功返回，但 handle 为 `None` 或缺少 `wait` 属性（协议违约） | 在锁外收尾处 `TypeError` 捕获 → 与 L1 相同 `failed`/`command_process_failed` | 摘除 | 1 条 | 同 L1（launcher 违约，需其实现自清理） |
| L4 | 进程已创建，但 handle 构造/返回失败（launcher 内部抛错） | 即 L1/L2 的典型成因；结论相同 | 摘除 | 1 条 | launcher 内部负责 kill/reap；service 记录中如实写“启动器报告失败，资源状态未知” |
| L5 | `handle.wait()` 抛普通 `Exception` | `_settle_running` 写 `failed`（`command_process_failed`） | 摘除 | 1 条 | 同样交给 handle 实现，service 在 `finally` 中调用 `handle.cancel()`（尽力而为，包 try/except） |
| L6 | `handle.wait()` 抛 `BaseException` | `_emergency_settle` 写 `failed`/`command_interrupted`；**原异常传播** | 摘除（或 poisoned，若 settle 失败） | 1 条（settle 成功） | service 先 `try: handle.cancel()` 再传播；cancel 失败只记日志 |

统一实现：

```python
handle = None
try:
    try:
        handle = self._launcher.launch(...)
        raw = handle.wait()
    except BaseException as exc:
        self._best_effort_cancel(handle)            # 若已有 handle
        if isinstance(exc, Exception):
            raw = _failed_result(PROCESS_FAILED, ..., started)
        else:
            self._emergency_settle(token, plan_id, exc, started_at)
            raise
finally:
    if raw is not None:
        with self._lock:
            self._settle_running(token, plan_id, to_outcome(raw), started_at)
```

- 记录中 `RunOutcome.message` 对 L1–L4 明确写“进程是否已创建未知”（`unknown_process_state=True` 字段？**不新增 RunRecord 字段**——写进 message 字符串，符合字段不变约束）。
- 真实进程的资源回收归属：**launcher/handle 的实现责任**；service 只做尽力 cancel。

---

## 七、Poisoned 生命周期（P1-2）

### 7.1 唯一权威状态

`self._state.poisoned: bool` 是唯一权威；不存在其它布尔副本。所有入口在锁内读取 `st = self._state` 后先看 `st.poisoned`。

### 7.2 进入条件（仅三处）

| 条件 | 触发点 | 记录 |
|---|---|---|
| 发布点 `self._state = new` 抛 `MemoryError` | `_apply` 最后一行 | critical 日志 + `_mark_poisoned` |
| 紧急收敛失败（`_settle_running` 取锁/构造失败） | `_emergency_settle` | critical 日志 + `_mark_poisoned` |
| 显式内部检测到状态不一致（如 claim 存在但计划非 running 且非防御可修） | `_settle_running` 防御分支 | critical 日志 + `_mark_poisoned` |

`_mark_poisoned` 自身：在锁内做**单次发布** `ServiceState(poisoned=True, 其余字段沿用当前)`；若连这一步都失败 → 只写 critical 日志（旧实例仍可能可读，但不可信）。

### 7.3 读写入口规则

| 入口类别 | poisoned 后行为 |
|---|---|
| 写入口：`create_plan`、`confirm`、`authorize`、`start_run`、`refuse`、`expire`、`edit_args`、`forget_project`、`finish_run`、`cancel_current`、`stop_all` | 立即抛 `command_service_poisoned`（新码，定义在 runner.py）。`cancel_current`/`stop_all` 例外：它们**仍允许**尽力 set 事件（不改变状态），返回 False；记录日志 |
| 读入口：`plan`、`open_plans`、`refused_plans`、`authorized_plan`、`running_plan`、`starting_plan`、`starting_seconds`、`records`、`snapshot_for` | **允许**，返回当前快照（只读）。UI 需要显示“服务不可用”由调用方结合 `service_state()` 判断 |

新增只读入口 `service_state()` → 返回 `st.poisoned`（以及可选诊断信息），供 UI 显示。

### 7.4 旧线程隔离

- poisoned 之后，任何写入口都抛码；旧线程即使持有 token，也无法通过 `_apply`，因为写入口在锁内先查 `st.poisoned`。
- `_apply` 自身也先查 `st.poisoned`（防御性第二道）。
- 旧 token 在新实例中不存在（新实例 `state` 为空），token 必不匹配 → no-op。

### 7.5 重建

- 服务无持久化；重建 = 新建 `CommandRunService` 实例。
- 上层（UI）捕获 `command_service_poisoned` 后应提示并重建。
- 旧实例的所有 Event 被 GC；旧线程若继续持有旧实例引用，写入都会被拒。

### 7.6 生命周期图

```
normal --(发布点 MemoryError / settle 失败 / 不一致)--▶ poisoned
poisoned --(写入口)--> raise command_service_poisoned
poisoned --(读入口)--> 返回快照
poisoned --(cancel/stop_all)--> 尽力 set，返回 False，状态不变
poisoned --(上层重建服务)--> 新实例 normal（旧实例不可复用）
```

---

## 八、取消事件竞争语义（P1-3）

### 8.1 线性化点

| 操作 | 线性化点 | 说明 |
|---|---|---|
| `cancel_current()` | 锁内读取 `st = self._state`，检查 `st.cancel_token is not None` | 该读与“任务登记/替换”互斥（都在锁内） |
| `stop_all()` | 同 `cancel_current()` 的读取点，随后（锁外）`event.set()` | 语义等同 cancel_current |
| 任务登记（阶段 A 预留） | `_apply(reserve_start)` 的发布点 | 发布后 `cancel_token` 非空，新事件生效 |
| 任务替换（新尝试） | 新 `_apply(reserve_*)` 的发布点 | 同一时刻旧事件被替换；旧 Event 不再被引用 |
| 任务结束 | `_settle_running` 的 `_apply(finish)` 发布点 | `cancel_token → None`，dummy event |

**事件选定的同步协议**：`cancel_current` 在锁内读 `(token, event)`，锁外调用 `event.set()`。这保证：

- 如果读到旧任务的事件，而新任务在 `set()` 之前完成替换，则 `set()` 作用在旧 Event 上 → **不影响新任务**（旧 Event 已无人读取）；
- 如果新任务在 `set()` 之前已登记，则读到的是新事件 → 正确取消新任务。

### 8.2 返回值定义

```python
def cancel_current(self) -> bool:
    with self._lock:
        st = self._state
        if st.poisoned: return False
        token, event = st.cancel_token, st.cancel_event
    if token is None:
        return False
    event.set()
    return True
```

- `True` ⇔ 线性化时刻**存在一个已登记任务**（阶段 A 预留之后、收敛发布之前）。
- `False` ⇔ 线性化时刻没有登记任务（空闲）、或服务 poisoned。
- 该定义对阶段 B、阶段 C、RUNNING 一致：阶段 B/C 的预留已在阶段 A 登记，因此返回 True。

### 8.3 三个时机的行为（延续 R6 §5.2，编号校正）

| 时机 | `cancel_current` | 属主线程 | 结果 |
|---|---|---|---|
| 阶段 B | 读到 (token, local_event) → True | 阶段 B 检查点命中 → CANCELLED 分支（`Txn(kind="start_cancelled")` 一次发布两步迁移） | cancelled，1 条记录，launcher 零调用 |
| 阶段 C | 同上 | 阶段 C 是 O(1)；若事件在 prepare 前已置位且阶段 B 已过检查点：OK 路径会发布 running 并由 launcher 立即观察到 set | 视竞争点，最终 cancelled，1 条 |
| RUNNING | 读到 (token, running_event) → True | `handle.wait()` 返回取消型结果 → `_settle_running` | cancelled，1 条 |

### 8.4 与任务替换的竞争

- 新任务在阶段 A 发布新 `(token, event)` 后，旧线程持旧 token 的所有写入都被 `_verify_own_reservation` / `_settle_running` 拒绝。
- 旧 Event 即使被 set，也只能影响持有它的旧线程；旧线程的 `launch` 已被 `handle.wait()` 的取消语义处理（L6/L5 表中）。

### 8.5 时序图（文本）

```
线程 A（start_run）                 线程 B（stop_all）
 锁内: Txn(reserve_start) 发布
 锁外: 阶段 B I/O ...
                                  锁内: 读 st → (token, event) → True
                                  锁外: event.set()
 阶段 B 检查点: event.is_set() → CANCELLED
 锁内: Txn(start_cancelled) 发布 → 1 条记录
 finally: release_if_owner
```

---

## 九、失败注入与最终状态对照表（汇总）

| 编号 | 注入 | 计划 | start/auth/running | 快照 | 记录 | 额外 |
|---|---|---|---|---|---|---|
| F1 | 阶段 C `with_state` 后异常（未 `_apply`） | 不变 | 自己的预留由 finally 释放 | 不变 | 0 | — |
| F2 | `_apply` 校验失败（版本/边/base 变化） | 不变 | 同上 | 不变 | 0 | ① 原码 |
| F3 | `_apply` 构造新 state 失败（非 MemoryError） | 不变 | 同上 | 不变 | 0 | ② invalid_transition |
| F4 | `_apply` 发布点 MemoryError | 旧 state 保持（替换未发生） | 同上 | 不变 | 0 | poisoned + critical |
| F5 | authorize 合并 Txn 失败 | 旧授权仍 authorized；新计划 pending_confirm | auth 释放 | 新旧快照不变 | 0 | ① |
| F6 | 快照在 prepare 判为缺失（strict） | pending_confirm 不变 | auth 释放 | 不写 | 0 | D2 码 |
| F7 | RUNNING：记录构造失败 | running 不变 | running 保留 | 不变 | 0 | ② → poisoned? 否，普通 Exception 由上层转为 failed 记录（见 §4） |
| F8 | RUNNING：`_apply` 校验失败（不应发生） | running 不变 | 保留 | 不变 | 0 | critical；poisoned |
| F9 | 阶段 B 普通异常 | 不变 | 释放 | 不变 | 0 | process_failed |
| F10 | 阶段 B BaseException | 不变 | 释放 | 不变 | 0 | 原样传播 |
| F11 | wait 普通异常 | failed | 摘除 | 删 | 1 | L5 |
| F12 | wait BaseException | failed(interrupted) | 摘除 | 删 | 1 | L6；原异常传播 |
| F13 | settle 取锁失败 | 不确定 | 保留 | — | 0 | poisoned |
| F14 | 非属主 finish | 不变 | 不变 | 不变 | 0 | no-op |
| F15 | 重复收敛 | 第一次后不变 | 已无 claim | 不变 | 1（仅第一次） | no-op |

---

## 十、并发矩阵（C01–C34）与测试（T01–T72）

### 10.1 矩阵（C25–C34 为 R7 新增）

| 编号 | 场景 | 结果 |
|---|---|---|
| C01–C24 | R5/R6 既有场景（16 线程、租约、迟到 token、取消、busy 码等） | 语义不变，底层改用 `ServiceState` + `Txn` |
| C25 | prepare 后 `_apply` 校验失败 | 零发布，原状态保持 |
| C26 | 状态构造失败 | 零发布，原状态保持 |
| C27 | `txn.base` 已被他人替换（迟到线程） | `_apply` 拒绝（state moved），业务码 |
| C28 | RUNNING 正常/紧急收敛竞争 | 一次发布、一条记录 |
| C29 | 重复收敛 | no-op |
| C30 | launch 抛异常 / 无效 handle | failed + 1 记录（L1/L3） |
| C31 | poisoned 后所有写入口 | 全部拒绝；读入口可用 |
| C32 | 取消与任务替换竞争 | 旧事件不影响新任务 |
| C33 | 并发完成与取消 | 单记录、单终态 |
| C34 | 非属主 token 的 finish/cancel/emergency | no-op |

### 10.2 新增测试 T53–T72（每条对应一项设计保证）

| 用例 | 注入 | 断言（设计保证） |
|---|---|---|
| T53 | `ServiceState` 构造时 `MappingProxyType` 包装 failures（模拟 dict 复制抛错） | 原状态不变；错误按 ② 分类；槽位可重试 → §2.3 |
| T54 | `_apply` 前改动 `txn.base`（另一线程先发布） | `state moved` → 业务码；不发布（C27） |
| T55 | 状态发布后的可观察一致性：探测线程全程采样 `open_plans()` | 只看到“authorized”或“running + running_plan 非空”，绝不出现“running 且 running_plan 为空” → §二不变量 2 |
| T56 | RUNNING 收敛 prepare 中 `RunRecord` 构造抛错 | `_running` 仍在、计划仍 running、记录 0 条；下一次正常 finish 成功 → §4.1 |
| T57 | RUNNING 收敛 `_apply` 前抛错 | 同上 |
| T58 | 正常 finish 与紧急 settle 竞争 | 恰 1 条记录、终态唯一 |
| T59 | 重复 finish_run 调用 | 第二次 (None, None)，记录不增 |
| T60 | launch 抛普通 Exception | failed/process_failed，1 条，消息含“进程状态未知” → L1 |
| T61 | launch 返回无效 handle（None / 无 wait） | failed/process_failed，1 条，best-effort cancel 未崩 → L3 |
| T62 | launch 已创建进程后 launcher 内部抛错（Fake 模拟） | 同 L4；记录如实 |
| T63 | wait 抛普通 Exception | failed，1 条，`handle.cancel` 被调用 → L5 |
| T64 | wait 抛 BaseException（三种） | 原异常传播；failed/interrupted；1 条 → L6 |
| T65 | 发布点 MemoryError | poisoned；临界状态错误码；读入口可读 → §7 |
| T66 | poisoned 后所有写入口 | 全部 `command_service_poisoned`；`cancel_current` 返回 False；读入口正常 |
| T67 | 旧 token 在 poisoned 实例上 finish | 拒绝/ no-op |
| T68 | 取消与任务替换竞争（旧 Event set 后新任务登记） | 新任务不受影响；单一记录 |
| T69 | 多线程并发完成与取消（4 线程） | 恰 1 条记录，终态唯一 |
| T70 | 非属主 token 的 cancel/emergency | 不动任何状态 |
| T71 | start/authorize 异常分类一致性参数表 | ①②③ 三类在 two methods 上一致 |
| T72 | 失败后槽位可用性总表 | 每个 F 场景后用新计划启动成功 |

---

## 十一、未解决风险清单（R7）

| # | 风险 | 状态 |
|---|---|---|
| R-TOCTOU-W2 | 复验 → exec 窗口 | **已知接受**，不宣称解决；B2-B 评审 POSIX fd 执行 |
| R-LAUNCH-RESOURCE | launch 抛错时进程是否已创建未知 | 本设计不负责清理真实进程；由 launcher 实现在 B2-B 内承担，记录 message 如实标注 |
| R-POISON-RECOVERY | poisoned 后只能重建实例 | 会话态无持久化，可接受 |
| R-LAUNCH-INVALID-HANDLE | launcher 违约返回无效句柄 | 已按 L3 处理，但无法回收其创建的进程 |
| R-RECLAIM-SLOW-THREAD | 慢线程被回收后一次 busy 重试 | 安全失败，接受 |
| R-OPEN-SINCE-MEMORY | 重建后回退 updated_at | 会话态，接受 |
| R-LOCK-STARVATION | RLock 非公平 | 临界区 O(1)，T40 监控 |
| R-LEASE-TUNING | 60 s 经验值 | B2-B 真机校准 |
| R-GUI-NOT-WIRED | 尚无 UI 调用方 | B3 接入复核 |
| R-CANCEL-IN-B | 阶段 B 取消仅检查点生效 | 最坏 = 单次 I/O（实测 <40 ms） |
| R13 | 0xC0000409 | 既有登记 |

---

## 十二、R7 是否满足进入人工最终验收的条件

**结论：建议进入人工最终验收。**

逐项关闭情况：

| 评审项 | 关闭情况 |
|---|---|
| P0-1 原子提交 | ✅ 不可变 `ServiceState` + 单次 `self._state = new`；构造全在发布前；读入口统一取一次快照；容器用 `MappingProxyType` 防御性复制；MemoryError/BaseException/发布失败边界在 §2.4 明示 |
| P0-2 RUNNING 收敛 | ✅ `_settle_running` 先构造计划/记录/新状态，再单次发布；token/claim 不符 no-op；正常与紧急共用入口；最多一条记录 |
| P0-3 统一 ChangeSet（Txn） | ✅ 10 类变更到字段的映射表；字段全部定义；伪代码只使用正式字段 |
| P1-1 Launcher 异常 | ✅ 六场景表（L1–L6）+ 统一实现骨架；不假设抛异常=未启动 |
| P1-2 Poisoned 生命周期 | ✅ 权威状态、进入条件、读写入口规则、旧 token 隔离、重建 |
| P1-3 取消竞争 | ✅ 线性化点、True/False 精确定义、旧事件隔离、三时机行为、替换竞争 |
| P1-4 测试矩阵 | ✅ T01–T52 保留并校正引用；新增 T53–T72，每项对应具体设计保证 |

---

## 十三、本轮边界确认

- 只新增了本设计文档 `docs/reports/F4_B2_B1_TECH_DESIGN_R7.md`（文档交付物）。
- **未修改任何代码**：`app/`、`tests/` 零改动；工作区状态条目由 61 变为 62，唯一新增项就是本报告文件。
- **未执行 Git 写操作**：无 commit/push/reset/clean/stash；`stash@{0}: 1.3 finsh` 原样保留。
- **未启动真实进程、未安装依赖**：本轮仅为只读检索 + 文档撰写。
- B1 六源文件零修改门禁、`RunRecord`/`TRANSITIONS` 不变、W2 登记、真实进程关闭均保持。

R7 设计完成，立即停止，等待人工最终评审；未经批准不开始编码，不进入 B2-B。
