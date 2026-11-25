# F4-B2-B1 技术设计 R10：锁与身份验证架构优化（R9 独立评审定点修订）

- 日期：2026-11-19
- 依据：`docs/reports/F4_B2_B1_TECH_DESIGN_R8.md`、`docs/reports/F4_B2_B1_TECH_DESIGN_R9.md` + R9 独立评审（4 P0、4 P1、3 项架构级检查）
- 前序：R2 → … → R8 → R9
- 代码基线（只读）：`app/projects/command_runs/`（service.py 848 行、models.py、identity.py、launcher.py、runner.py、catalog.py）
- 边界：本轮**只新建本文件**；不改代码/测试、不执行 Git 写操作、不启动真实进程、不安装依赖、不进入 B2-B；R8、R9 原件保留不覆盖。

---

## 〇、R9 → R10 修改点对照表

| # | 评审项 | R9 的缺陷（事实） | R10 的修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** 新建计划 | ① `_check_new_plan(plan)` 之后**没有** `staged[plan.plan_id] = plan`；② 是否“新建”只凭 `cur is None`，已存在 ID 落入更新分支 → 新建可能被当成更新；③ `edit` 的 `supersedes` 未强制出现 | 改为**由 `txn.kind` 决定语义**（`create_planning` = `"new"|"update"`），`kind` 与语义强绑定；每个计划无论新旧都写 staged；新建拒绝已存在 ID；`edit` 必须恰好一个 supersedes 且指向同一 Txn 内已 expired 的旧计划；同一 Txn 重复 plan_id / 两步回绕**一律拒绝** | §3.2、§3.3 |
| 2 | **P0-2** kind 数量 | §3.1 写 20 种、§3.4 表有 21 行；R9 对照表漏记 `auth_aborted` 新增 | 全文统一 **21**；给出**可执行的 `TXN_KINDS`**、每 kind 的 `FIELDS[kind]` 字段白名单；R9→R10 对照表补登 | §3.1、§3.4 |
| 3 | **P0-3** 释放重试 | §4.1 声称“base 变化时重读重判”，伪代码没有；且真的重读会**释放别人的预留** | 核实锁协议后选**方案 A：不重试**；`base` 不匹配 = 其他写者已发布 = 所有权已失效 → 零写入返回 `False` + `error` 日志 | §4.1、§4.3 |
| 4 | **P0-4** 启动/结算异常 | `to_outcome`、`_settle_running` 在内层 try **之外**；结果转换失败会让 RUNNING 永久残留 | 主流程**全包**：launch→校验 handle→wait→to_outcome→settle→emergency 全部在内层 try；外层唯一的 `except BaseException` 做**一次** emergency 收敛；`_settle_running` 的 `_apply` 意外异常也走 emergency；新增“收敛后抛出的业务码不再被重复 emergency” | §7.1–§7.5 |
| 5 | **P1-1** 降级构造 | `_downgrade(outcome)` 在循环外求值；其字段 `stdout_tail=""` 不满足真实 `RunOutcome`（应为 `stdout_truncated`/`stderr_truncated`） | 降级对象在循环内 **try 构造**；字段逐条对照 `models.py:472-496` 核对；降级失败 → 直接 poisoned；重试上限仍为 2 | §5.2、§5.3 |
| 6 | **P1-2** Event 类型 | §7.1 同时写 `threading.Event` 与 `Optional[threading.Event]` | 统一为 `Optional`；START 路径构造时断言非 None；AUTH 路径 None | §7.2 |
| 7 | **P1-3** B/C 控制流 | §6.1 写“BaseException 冒泡到外层 except”，但 §6.4 的 `return` 在取消分支；`except BaseException` 会捕获普通 Exception 却写“③ 不捕获”；`_launch_and_settle` 与释放不兼容 | 给出**逐行真实可达**的控制流：内层 `except Exception` 先捕获普通异常、`except BaseException` 后捕获中断；取消成功走 `phase_c_result` + 显式释放；*必须先释放再启动* 的顺序由 §7.5 说明 | §6.1–§6.5 |
| 8 | **P1-4** T84 路径 | `_settle_running` 与公开 `finish_run` 的关系未核实 | 核实基线：`finish_run` 是**公开 API**（B1 契约），`start_run` 经它写记录；R10 规定 `finish_run` = “入口校验 + `_settle_running`”，`started_at=None` → `claim.started_at`；T84 分层 | §5.1、§10.3 |
| 9 | **架构 A** poison 失败 | 两次 `PlanStateError` 后返回 False，调用方未处理 | `Fence` 对象：`poison_fence = True` 时所有写入口**先拒绝**；poison 发布失败 → 置 fence + critical + 抛 `PlanStateError` | §8.3、§8.4 |
| 10 | **架构 B** 深层不可变 | 仅凭 `frozen=True` | 逐字段读源码给出类型表（`models.py`/`identity.py`/`launcher.py`/`catalog.py`） | §9.2 |
| 11 | **架构 C** cancel/finish 竞争 | 未定义 | 线性化点表 + 4 种交错表 + “旧 Event 永不再 set” | §8.5 |
| 12 | 测试 | T87–T92 与修订脱节 | 修订 T74/T75/T79/T84/T85/T87/T92；新增 T93–T101 | §10 |

---

## 一、总体结构（与 R9 相同，仅补说明）

### 1.1 三阶段

```
A（锁内，O(1)）：Fence 检查 → reclaim → 判定 → 预留（一次 _apply）
B（锁外，全部 I/O）：validate_request / identity.inspect(SHA256) / git 审计 → 只产出 verdict
C（锁内，O(1)）：prepare → 一次 _apply
锁外：launch → wait → settle（每次 _apply 一次发布）
```

### 1.2 保留项

三阶段架构、不可变 `ServiceState`、单次 `self._state` 引用发布、统一 `Txn`、START/AUTH 预留与 token 所有权、阶段 A 唯一回收点、B1 六源零修改、`RunRecord` 字段不变、`TRANSITIONS` 不变、B1 324 项测试不改、W2 已知接受风险、真实进程关闭——全部保留。
本轮新增一项约束（不是架构改变）：**poison fence**（§8.3），用于 poison 发布失败的安全兜底。

### 1.3 发布规则（沿用 R9 §1.5 三层）

- L1：每次 `_apply` 恰好一次引用替换，绝无“先发布再修正”。
- L2：一次公开调用可含 1..N 个 Txn，调用级不承诺整体原子。
- L3：一个业务动作恰好一个 Txn（`start_cancelled` 两跳合并）。

### 1.4 锁协议（P0-3 核实结果）

| 问题 | 事实（基线 + R9 设计） |
|---|---|
| `_release_if_owner` 是否持锁 | 持有 `with self._lock`（RLock） |
| `_apply` 是否要求持锁 | 要求；`_apply` 内不释放 |
| 持锁期间是否存在合法并发发布 | **不存在**。锁是 RLock 且所有发布都在它内部；同线程重入只会让 `base is self._state` 继续成立，除非该线程在持有本调用栈期间又调用了一个写入口（那是重入缺陷，不是合法路径） |
| 是否存在同线程重入/回调导致的状态变化 | 只有 `_root_for` 回调（`_project_root`，`service.py:688-697`）可能执行外部代码；调用点都在锁内，理论上存在“回调内再调用写入口”的重入路径——这是**未登记的反模式**，R10 登记为风险 R-REENTRANT-ROOT 并要求 B2-B 实现时不在回调里调用服务 |
| 结论 | **方案 A：不重试**（§4.1） |

---

## 二、`ServiceState`（不变）

与 R9 §2.1 完全相同：`Reservation(kind, plan_id, plan_version, token, since, lease_seconds)`、`RunningClaim`、`Cancellation(owner, token, event)`、`ServiceState(plans, authorized, snapshots, snapshot_roots, start, auth, running, cancel, open_since, records, poisoned, poison_reason)`。容器发布时 `MappingProxyType`/`tuple`；唯一写点 `_publish`；唯一读点取一次 `st`。

---

## 三、`Txn` 与 `_apply`（P0-1 / P0-2）

### 3.1 21 个 kind 的可执行定义（P0-2）

```python
TXN_KINDS: FrozenSet[str] = frozenset({
    "create", "confirm", "reserve_auth", "release_auth", "auth_aborted",
    "authorize", "authorize_supersede", "reserve_start", "release_start",
    "start_aborted", "start", "start_cancelled", "finish",
    "finish_interrupted", "expire", "refuse", "fail", "edit",
    "forget_project", "reclaim", "poison",
})
assert len(TXN_KINDS) == 21


@dataclass(frozen=True)
class Txn:
    kind: str
    base: ServiceState
    plan_planning: str = "none"          # "new" | "update" | "none"（§3.2）
    put_plans: Tuple[CommandPlan, ...] = ()
    start: object = UNSET
    auth: object = UNSET
    running: object = UNSET
    authorized: object = UNSET
    put_snapshots: Tuple[Tuple[str, "IdentityReport"], ...] = ()
    del_snapshots: Tuple[str, ...] = ()
    put_snapshot_roots: Tuple[Tuple[str, str], ...] = ()
    open_since_set: Tuple[Tuple[str, datetime], ...] = ()
    open_since_del: Tuple[str, ...] = ()
    cancel: object = UNSET
    add_records: Tuple[RunRecord, ...] = ()
    poisoned: object = UNSET
    poison_reason: object = UNSET
```

> 说明：R9 的 `allow_new_plans: bool` 被替换为 `plan_planning: "new"|"update"|"none"`——布尔无法表达“edit 必须新建”“confirm 只能更新”，正是 P0-1 缺陷 ② 的根源。

### 3.2 `FIELDS`：每 kind 的**字段白名单**与规划模式（P0-2 第 4/10 条）

```python
_MARKERS = ("start", "auth", "running", "authorized", "cancel",
            "poisoned", "poison_reason")

# kind → (plan_planning, 允许置位的字段集合)
FIELDS: Dict[str, Tuple[str, FrozenSet[str]]] = {
    "create":             ("new",    {"put_plans"}),
    "edit":               ("new",    {"put_plans"}),
    "confirm":            ("update", {"put_plans"}),
    "authorize":          ("update", {"put_plans", "auth", "authorized",
                                      "put_snapshots", "put_snapshot_roots",
                                      "open_since_set"}),
    "authorize_supersede":("update", {"put_plans", "auth", "authorized",
                                      "put_snapshots", "put_snapshot_roots",
                                      "open_since_set"}),
    "auth_aborted":       ("none",   {"auth"}),
    "release_auth":       ("none",   {"auth"}),
    "reserve_auth":       ("none",   {"auth"}),
    "start":              ("update", {"put_plans", "start", "running",
                                      "authorized", "cancel",
                                      "open_since_del", "del_snapshots"}),
    "start_cancelled":    ("update", {"put_plans", "start", "running",
                                      "authorized", "cancel",
                                      "open_since_del", "del_snapshots",
                                      "add_records"}),
    "reserve_start":      ("none",   {"start", "cancel"}),
    "release_start":      ("none",   {"start", "cancel"}),
    "start_aborted":      ("none",   {"start", "cancel"}),
    "finish":             ("update", {"put_plans", "running", "cancel",
                                      "open_since_del", "del_snapshots",
                                      "add_records"}),
    "finish_interrupted": ("update", {"put_plans", "running", "cancel",
                                      "open_since_del", "del_snapshots",
                                      "add_records"}),
    "expire":             ("update", {"put_plans", "authorized",
                                      "del_snapshots"}),
    "refuse":             ("update", {"put_plans", "authorized",
                                      "del_snapshots"}),
    "fail":               ("update", {"put_plans", "authorized",
                                      "del_snapshots"}),
    "forget_project":     ("update", {"put_plans", "authorized",
                                      "del_snapshots"}),
    "reclaim":            ("update", {"put_plans", "start", "auth"}),
    "poison":             ("none",   {"poisoned", "poison_reason"}),
}
assert set(FIELDS) == TXN_KINDS
```

**派生断言**（构造 `Txn` 时检查，`ArgumentError`）：

1. `txn.plan_planning == FIELDS[kind][0]`。
2. 每个被改动的字段 ∈ `FIELDS[kind][1]`；**未列入白名单却被赋值的字段一律拒绝**（例如 `confirm` 带 `running=...`）。
3. UNSET 字段不算赋值。
4. `poison` 是唯一允许在 `st.poisoned` 后通过的 kind（§3.4 第 (2) 步）。

> **字段修改范围核对**（P0-2 第 4 条）：`reclaim` 允许同时改动 `put_plans` + `start` + `auth`——因为回收时可能在一次发布中清理**两个**过期预留之一并顺带推进计划；如实现时希望保持更细粒度，可拆成两个 Txn，但 R10 统一为“一次 reclaim 一个预留 + 可能一个计划迁移”，由 §3.5 的调用点保证。

### 3.3 `_apply` 完整伪代码（P0-1 核心）

```python
_CHAIN_OK = frozenset({"start_cancelled"})     # §3.6：唯一允许多步链的 kind

def _apply(self, txn: Txn) -> ServiceState:
    st = self._state

    # ── (0) kind 合法性 + 字段白名单（P0-2）
    if txn.kind not in TXN_KINDS:
        raise ArgumentError(f"unknown transaction kind: {txn.kind!r}")
    planning, allowed_fields = FIELDS[txn.kind]
    if txn.plan_planning != planning:
        raise ArgumentError(f"kind {txn.kind!r} plans {planning!r}, "
                            f"not {txn.plan_planning!r}")
    # pt/pst/os 为构造时已规范成 tuple 的普通字段；未赋值 ⇔ 空 tuple
    touched = {f for f in ("put_plans", "put_snapshots", "del_snapshots",
                           "put_snapshot_roots", "open_since_set",
                           "open_since_del", "add_records")
               if getattr(txn, f)}
    touched |= {f for f in _MARKERS if getattr(txn, f) is not UNSET}
    extra = touched - allowed_fields
    if extra:
        raise ArgumentError(f"kind {txn.kind!r} may not set {sorted(extra)}")

    # ── (1) 并发屏障：调用方持锁，因此 base 不等 ⇔ 契约被破坏
    if txn.base is not st:
        raise PlanStateError("the transaction was built on a stale state",
                             code=CODE_PLAN_INVALID_TRANSITION)
    # ── (2) poisoned 第二道
    if st.poisoned and txn.kind != "poison":
        raise PlanStateError("the service is not accepting changes",
                             code=CODE_SERVICE_POISONED)

    # ── (3) 计划：新建与更新由 kind 决定，绝不靠 cur is None 猜测
    staged = dict(st.plans)
    seen: Set[str] = set()
    if planning == "new":
        for plan in txn.put_plans:
            _check_new_plan(plan, staged, txn.kind)   # §3.4
            staged[plan.plan_id] = plan               # ← R9 缺失的写入
            seen.add(plan.plan_id)
    elif planning == "update":
        for plan in txn.put_plans:
            cur = staged.get(plan.plan_id)            # 首步=已存状态，次步=上一步结果
            if cur is None:
                raise PlanStateError("unknown plan in transaction",
                                     code=CODE_PLAN_STALE)
            if plan.plan_id in seen and txn.kind not in _CHAIN_OK:
                raise PlanStateError("a plan appears twice in one "
                                     "transaction", code=CODE_PLAN_STALE)
            _check_update_plan(plan, cur)             # §3.5：版本+1、TRANSITIONS
            staged[plan.plan_id] = plan               # §3.6：链式迁移在此累积
            seen.add(plan.plan_id)
    else:                                             # "none"
        if txn.put_plans:
            raise ArgumentError(f"kind {txn.kind!r} may not carry plans")

    # ── (4) 其余字段（全部在发布前构造）
    snapshots = dict(st.snapshots)
    roots = dict(st.snapshot_roots)
    open_since = dict(st.open_since)
    records = st.records
    for key, value in txn.put_snapshots:    snapshots[key] = value
    for key in txn.del_snapshots:           snapshots.pop(key, None)
    for key, value in txn.put_snapshot_roots: roots[key] = value
    for key, value in txn.open_since_set:   open_since[key] = value
    for key in txn.open_since_del:          open_since.pop(key, None)
    if txn.add_records:
        records = tuple((*st.records, *txn.add_records)) \
            if len(st.records) + len(txn.add_records) <= MAX_RECORDS_KEPT \
            else tuple((*st.records, *txn.add_records))[-MAX_RECORDS_KEPT:]

    def pick(value, current):                         # UNSET 保持原值
        return current if value is UNSET else value

    new = ServiceState(
        plans=_frozen(staged), authorized=pick(txn.authorized, st.authorized),
        snapshots=_frozen(snapshots), snapshot_roots=_frozen(roots),
        start=pick(txn.start, st.start), auth=pick(txn.auth, st.auth),
        running=pick(txn.running, st.running),
        cancel=pick(txn.cancel, st.cancel), open_since=_frozen(open_since),
        records=records, poisoned=pick(txn.poisoned, st.poisoned),
        poison_reason=pick(txn.poison_reason, st.poison_reason))

    # ── (5) 唯一发布
    self._publish(new)
    return new
```

**对 P0-1 的四点逐条回答**：

| 要求 | R10 做法 |
|---|---|
| 区分新建/更新 | `plan_planning` 由 `kind` 决定，并与 `FIELDS` 强绑定（断言 1） |
| 不能只凭 `cur is None` | 新建分支**不读** `cur` 判断语义——语义完全由 `kind`→`plan_planning` 决定，`staged` 只用来**拒绝已存在 ID**；更新分支从 `staged` 取“当前值”（首步即已存状态） |
| 新建必须拒绝已存在 ID | `_check_new_plan` 第一条：`plan.plan_id in staged` → `command_plan_stale` |
| 通过校验必须写 staged | 新建分支与更新分支都有 `staged[plan.plan_id] = plan` |
| 已有计划走版本+1 与 TRANSITIONS | `_check_update_plan`（§3.5） |
| `edit` 校验 supersedes | §3.4 的 edit 专属规则 |
| 同一 Txn 重复 plan_id | 新建分支：第二个同 ID 命中 §3.4 第一条（已存在）→ `command_plan_stale`；更新分支：`seen` 集合 + `_CHAIN_OK` 白名单——只有 `start_cancelled` 可重复，其余一律 `command_plan_stale` |
| 多步迁移 | 通用规则拒绝重复 ID；**唯一例外 `start_cancelled`**：同一 ID 的两条连续版本按顺序对 `staged` 累积校验（`authorized→running→cancelled` 均为既有 TRANSITIONS 边，§3.6） |

### 3.4 新建规则 `_check_new_plan`（含 `edit`）

```python
def _check_new_plan(plan: CommandPlan, staged: Mapping[str, CommandPlan],
                    kind: str) -> None:
    if plan.plan_id in staged:                       # 重复 ID
        raise PlanStateError("the plan id already exists",
                             code=CODE_PLAN_STALE)
    if plan.version != 1:
        raise PlanStateError("a new plan starts at version 1",
                             code=CODE_PLAN_INVALID_TRANSITION)
    if plan.state not in (STATE_DRAFT, STATE_REFUSED):
        raise PlanStateError("a new plan starts draft or refused",
                             code=CODE_PLAN_INVALID_TRANSITION)
    if plan.created_at is None or plan.updated_at != plan.created_at:
        raise PlanStateError("a new plan's timestamps must agree",
                             code=CODE_PLAN_INVALID_TRANSITION)
    spec = plan.spec
    if plan.state == STATE_DRAFT and spec is None:
        raise PlanStateError("a draft plan carries its spec",
                             code=CODE_PLAN_INVALID_TRANSITION)
    if plan.state == STATE_REFUSED and plan.code != plan.report.primary_code:
        raise PlanStateError("a refused plan's code is its primary code",
                             code=CODE_PLAN_INVALID_TRANSITION)
    if kind == "create":
        if plan.supersedes:
            raise PlanStateError("create does not supersede",
                                 code=CODE_PLAN_INVALID_TRANSITION)
    else:                                            # edit
        if len(plan.supersedes) != 1:
            raise PlanStateError("edit supersedes exactly one plan",
                                 code=CODE_PLAN_INVALID_TRANSITION)
        old = staged.get(plan.supersedes[0])
        if old is None or old.state != STATE_EXPIRED:
            raise PlanStateError("edit supersedes an expired plan",
                                 code=CODE_PLAN_INVALID_TRANSITION)
```

> **实现注记（登记，不改 B1）**：基线的 `CommandPlan.__post_init__`（`models.py:390-405`）**没有**强制 `created_at == updated_at`；`create_plan` 会把同一个 `_now()` 赋给两者（`service.py:224-230`），所以该规则对基线成立。B2-B 若从别处构造新计划，必须遵守本规则。
> **`edit` 与 `expire` 的顺序**：R10 规定 `edit_args` 的两个 Txn 为 `expire`（旧计划）→ `edit`（新计划）；`edit` 的 `staged` 里旧计划已是 `expired`（§3.4 要求）。若实现选择合并为一个 Txn，则 `edit` 的 kind 也要允许 `put_plans` 含旧计划——**R10 不采用**，保持两 Txn（同锁内，外部不可见，风险 R-EDIT-TWO-STEP）。

### 3.5 更新规则 `_check_update_plan`

```python
def _check_update_plan(plan: CommandPlan, cur: CommandPlan) -> None:
    if plan.version != cur.version + 1:
        raise PlanStateError("plan version must advance by one",
                             code=CODE_PLAN_INVALID_TRANSITION)
    if plan.state not in TRANSITIONS.get(cur.state, ()):
        raise PlanStateError(f"{cur.state!r} → {plan.state!r} is not allowed",
                             code=CODE_PLAN_INVALID_TRANSITION)
    # with_state() 是唯一构造方式（models.py:433-442），这里只校验结果
    if plan.request is not cur.request or plan.report is not cur.report:
        raise PlanStateError("an update keeps the request and report",
                             code=CODE_PLAN_INVALID_TRANSITION)
```

### 3.6 多步迁移：`start_cancelled` 的唯一例外（明确定义）

- **通用规则**：一个 Txn 的 `put_plans` 中**同一 plan_id 至多出现一次**。
- **唯一例外**：`start_cancelled`（kind 白名单 `_CHAIN_OK = {"start_cancelled"}`）允许同一 ID 的两条连续版本，`_apply` 按**顺序**校验：
  1. 第一条：对 `st.plans[id]` 做 `_check_update_plan`；
  2. 第二条：对**第一条的结果**做 `_check_update_plan`（`cur = staged[id]`，version 必须再 +1，state 必须在上一步的 TRANSITIONS 中）；
  3. 两步之间若出现回绕（如 `cancelled → running`）被 TRANSITIONS 拒绝。
- 其它任何 kind 出现重复 ID → `command_plan_stale`。
- **不改 TRANSITIONS**：`authorized→running`、`running→cancelled` 都是既有边。

（对 P0-1 “同一 Txn 内重复写入同一 plan_id 的行为符合明确定义”的直接回答。）

### 3.7 21 个 kind 的完整清单（P0-2：定义/字段/入口/测试）

| # | kind | 规划 | 字段 | 入口 | 测试 |
|---|---|---|---|---|---|
| 1 | `create` | new | put_plans | `create_plan` | T74、T75、T86 |
| 2 | `confirm` | update | put_plans | `confirm` | B1、T86 |
| 3 | `reserve_auth` | none | auth | `authorize` A | B1、T76 |
| 4 | `release_auth` | none | auth | `authorize` 释放 | T87、T92 |
| 5 | `auth_aborted` | none | auth | `authorize` C（B 异常） | T88、T97 |
| 6 | `authorize` | update | put_plans, auth, authorized, snapshots, roots, open_since | `authorize` C | B1、T86 |
| 7 | `authorize_supersede` | update | 同上 | `authorize` C | B1 test_13、T86 |
| 8 | `reserve_start` | none | start, cancel | `start_run` A | B1 test_1、T76 |
| 9 | `release_start` | none | start, cancel | `start_run` 释放 | T87、T92 |
| 10 | `start_aborted` | none | start, cancel | `start_run` C（B 异常） | T88、T97 |
| 11 | `start` | update | put_plans, start, running, authorized, cancel, open_since_del, del_snapshots | `start_run` C | B1、T86 |
| 12 | `start_cancelled` | update | 同 `start` + add_records | `start_run` C | T73、T94、T86 |
| 13 | `finish` | update | put_plans, running, cancel, open_since_del, del_snapshots, add_records | `finish_run`→`_settle_running` | B1、T84、T86 |
| 14 | `finish_interrupted` | update | 同 `finish` | `_settle_running`（emergency） | T85、T95、T86 |
| 15 | `expire` | update | put_plans, authorized, del_snapshots | `expire`、`_check_open_age`、`edit_args`、`_refuse` | B1 |
| 16 | `refuse` | update | put_plans, authorized, del_snapshots | `refuse`、`_refuse` | B1 |
| 17 | `fail` | update | put_plans, authorized, del_snapshots | `_refuse` | B1 test_6 |
| 18 | `edit` | new | put_plans | `edit_args` | T74、T86 |
| 19 | `forget_project` | update | put_plans, authorized, del_snapshots | `forget_project` | B1 |
| 20 | `reclaim` | update | put_plans, start, auth | `_reclaim_expired` | C 系列、T86 |
| 21 | `poison` | none | poisoned, poison_reason | `_mark_poisoned` | T81、T82、T89、T99 |

**核对结论**：
- 未登记 kind：0（`TXN_KINDS` 与 `FIELDS` 集合相等，`assert`）。
- 登记但无入口：0（R8 的 `start_aborted` 由 §6.4 的 ABORTED 分支补上调用）。
- kind 总数：**21**（§3.1、§3.4、§3.7、§11、§12 全部为 21）。

---

## 四、预留释放（P0-3：方案 A）

### 4.1 `_release_if_owner`（不重试）

```python
def _release_if_owner(self, kind: str, token: str, plan_id: str) -> bool:
    """Release the reservation this call owns. Never releases another's.

    Called with the lock held, from the same stack frame that published the
    reservation. Because ``_apply`` only runs under this lock, ``base`` can
    only differ if ANOTHER write entry published underneath us — which means
    the ownership this call relies on is already stale. Re-reading would then
    "succeed" by deleting the reservation of whoever replaced us; we refuse
    instead, write nothing, and say so in the log.
    """
    with self._lock:
        st = self._state
        if kind == "start":
            res, field, txn_kind = st.start, "start", "release_start"
            txn = Txn(kind=txn_kind, base=st, start=None)
            if st.cancel is not None and st.cancel.token == token:
                txn = Txn(kind=txn_kind, base=st, start=None, cancel=None)
        elif kind == "auth":
            res = st.auth
            txn = Txn(kind="release_auth", base=st, auth=None)
        else:
            raise ArgumentError(f"unknown reservation kind: {kind!r}")

        if res is None or res.token != token or res.plan_id != plan_id:
            return False                       # 非属主：零写入
        try:
            self._apply(txn)
        except PlanStateError as error:
            if error.code == CODE_PLAN_INVALID_TRANSITION:   # base 已变
                logger.error("command_release_stale_base: kind=%s plan=%s "
                             "owner_token_mismatch_after_publish", kind,
                             plan_id)
                return False                   # 不重试、不写
            raise                               # poisoned 等：让上层处理
        return True
```

**方案 A 的依据与后果**：

| 问题 | 结论 |
|---|---|
| 会不会释放别人的预留 | 不会：非属主在 `res.token != token` 处返回；base 变化时直接返回 `False` |
| token 不符是否零写入 | 是（`_apply` 未被调用） |
| START 是否只清自己的 cancel | 是（`st.cancel.token == token` 才清） |
| AUTH 是否涉及 Event | 否 |
| 释放是否可以“可重试” | 不：`base` 变化意味着所有权已经失效，重试只能越权 |

### 4.2 释放点全景（不变，补“失败后果”列）

| 场景 | 释放 kind | 若释放返回 False |
|---|---|---|
| `start_run` OK / 取消 / B 异常 | 同一结算 Txn 内的 `start=None` | 不适用（已一并完成） |
| `start_run` C 业务拒绝 / 意外 Exception / BaseException | `release_start` | 预留残留至租约到期，由阶段 A `reclaim` 兜底；本线程下次调用会得 `command_busy` |
| `authorize` 正常 | `authorize*` 的 `auth=None` | 不适用 |
| `authorize` B 异常 | `auth_aborted` | 同上 |
| `authorize` C 拒绝 / 意外 / BaseException | `release_auth` | 同上 |
| 过期 | `reclaim` | 不适用 |

### 4.3 与阶段 A 回收的关系（不变）

跨线程回收只在阶段 A `_reclaim_expired`（租约到期），使用 `reclaim`；阶段 C 从不回收他人预留。

---

## 五、收敛与降级（P1-1 / P1-4）

### 5.1 `finish_run` 与 `_settle_running` 的关系（P1-4 核实）

**基线事实**（`service.py:552-598`）：`finish_run` 是**公开 API**，B1 契约要求 `finish_run(plan_id, outcome)` 可用（`started_at` 可选、默认“现在”）；`start_run` 在锁外 launch/wait 之后调用它（`:544-546`）。

**R10 设计**：

```python
def finish_run(self, plan_id: str, outcome: RunOutcome, *,
               started_at: Optional[datetime] = None
               ) -> Tuple[CommandPlan, RunRecord]:
    if not isinstance(outcome, RunOutcome):
        raise ArgumentError("outcome must be a RunOutcome")
    with self._lock:
        self._require_not_poisoned()                    # fence + poisoned
        st = self._state
        claim = st.running
        if claim is None or claim.plan_id != plan_id:
            # B1 的“只有 running 计划能结束”在此保持码不变
            self._current(plan_id)                      # unknown → stale
            raise PlanStateError("only a running plan can finish",
                                 code=CODE_PLAN_INVALID_TRANSITION)
        token = claim.token                             # 公开 API 由 claim 授权
        started = started_at if started_at is not None else claim.started_at
    finished, record = self._settle_running(token, plan_id, outcome, started)
    if record is None:
        raise PlanStateError("the run ended but could not be recorded",
                             code=CODE_PROCESS_FAILED)
    return finished, record
```

- **`started_at=None`**：使用 `claim.started_at`（R9 在 §6.4 取得的那一个 `started_at`），**不再**取 `_now()`——否则 B1 记录会失去真实起点。B1 测试构造的“从未启动”场景仍由 `claim is None` → `command_plan_invalid_transition` 保持。
- **降级重试是否经过公开 API**：`finish_run` 直接调用 `_settle_running`，降级循环在其中，因此**公开 API 路径包含降级**；但 `_record_for` 第一次失败需要注入，公开 API 测试通过 monkeypatch 实现（T84-B）。
- `start_run` 的结算调用与 `finish_run` **共用** `_settle_running`（§7.3），不另写路径。

### 5.2 `_settle_running`（P1-1：降级构造受保护）

```python
def _settle_running(self, token, plan_id, outcome, started_at):
    with self._lock:
        st = self._state
        claim = st.running
        if claim is None:                                    # 1 no-op
            return None, None
        if claim.token != token or claim.plan_id != plan_id: # 2 no-op
            return None, None
        plan = st.plans.get(plan_id)                         # 3
        if plan is None:
            self._mark_poisoned("running claim without plan")
            return None, None
        if plan.state != STATE_RUNNING:                      # 4
            self._mark_poisoned("claim present, plan not running")
            return None, None

        last_error: Optional[BaseException] = None
        for attempt in (0, 1):
            try:
                effective = outcome if attempt == 0 else _downgrade()
            except Exception as error:            # 降级构造本身失败（P1-1）
                last_error = error
                logger.exception("command_settle_downgrade_failed: plan=%s",
                                 plan_id)
                break                              # 不再有第二次机会
            try:
                base = self._state                 # 每次重试取最新 base
                current = base.plans.get(plan_id)
                if current is None or current.state != STATE_RUNNING:
                    self._mark_poisoned("running plan changed mid-settle")
                    return None, None
                target = _TERMINAL_FOR_STATUS[effective.status]
                finished = current.with_state(target,
                                              reason=f"run ended: "
                                                     f"{effective.status}",
                                              code=effective.code)
                record = _record_for(current, started_at, effective, _now())
                kind = ("finish_interrupted"
                        if effective.code == CODE_INTERRUPTED else "finish")
                self._apply(Txn(
                    kind=kind, base=base, plan_planning="update",
                    put_plans=(finished,), running=None, cancel=None,
                    open_since_del=(plan_id,), del_snapshots=(plan_id,),
                    add_records=(record,)))
                if attempt:
                    logger.warning("command_settle_degraded: plan=%s", plan_id)
                return finished, record
            except PlanStateError:
                self._mark_poisoned("running settle refused by the state")
                return None, None
            except Exception as error:             # noqa: BLE001
                last_error = error
                logger.exception("command_settle_failed: plan=%s attempt=%d",
                                 plan_id, attempt)
                continue
            # BaseException 不在此捕获：传递给 _launch_and_settle 的外层

        self._mark_poisoned(
            f"running settle failed: {type(last_error).__name__}")
        return None, None
```

### 5.3 降级对象（P1-1 字段核对）

```python
def _downgrade() -> RunOutcome:
    """The smallest outcome that always constructs (fields per models.py:472)."""
    return RunOutcome(status=RUN_FAILED, code=CODE_PROCESS_FAILED,
                      message="the record could not be built")
```

**逐字段核对**（`models.py:472-496`）：

| 字段 | 类型/默认 | 降级值 | 合法 |
|---|---|---|---|
| `status` | str ∈ `RUN_STATUSES` | `RUN_FAILED` | ✅ |
| `exit_code` | `Optional[int]` | 缺省 `None` | ✅ |
| `stdout_tail` / `stderr_tail` | str | 缺省 `""` | ✅ |
| `stdout_truncated` / `stderr_truncated` | bool | 缺省 `False` | ✅（R9 误写成 `truncated`，不存在） |
| `elapsed_ms` | int | 缺省 `0` | ✅ |
| `code` / `message` | str | 常量 | ✅ |

**为什么可能恢复**：第 2 次的输入是常量对象，不依赖 `outcome` 的任何字段；失败只可能来自计划/状态（由 `PlanStateError` 分支处理）或 `_apply`（作为 Exception 会被再次捕获 → poisoned）。**降级构造失败 → 直接 poisoned**（`break`），不进入第二次循环。

`_TERMINAL_FOR_STATUS = {"done": finished, "timeout": timeout, "cancelled": cancelled, "failed": failed}`——`status` 一定在 `RUN_STATUSES` 内（`RunOutcome.__post_init__` 保证），所以**不需要**兜底 `STATE_FAILED`。

---

## 六、阶段 B / C 控制流（P1-3）

### 6.1 精确的异常捕获顺序（事实说明）

Python 语句 `except Exception` 与 `except BaseException` 若同时出现：**前面的先生效**。`Exception` 是 `BaseException` 的子类，所以下文的 `except Exception` **会**捕获普通异常，只有 `KeyboardInterrupt`/`SystemExit`/`GeneratorExit` 与自定义的 `BaseException` 直接子类才会落到 `except BaseException`。

R9 §6.1 写“BaseException ③ 不捕获，冒泡到外层”只在**外层**成立；内层 `try` 必须先列 `except Exception`。R10 逐条修正。

### 6.2 决策表（修正版）

| 位置 | 异常 | 内层处理 | 外层处理 | 计划 | 预留 | 记录 |
|---|---|---|---|---|---|---|
| B | `Exception` | 方法自身 `except Exception` → `verdict = ABORTED` | — | 不变 | 保留到 C | 0 |
| B | `BaseException` | 不捕获 | `except BaseException` → 释放 → `raise` | 不变 | 释放 | 0 |
| C，业务拒绝 | `PlanStateError` | `except PlanStateError: raise` | `else` 释放 → 原码 | 按规则 | 释放 | 0 |
| C，意外 | `Exception` | `except Exception` → 转换 `command_plan_invalid_transition` | `else` 释放 → 转换码 | 不变 | 释放 | 0 |
| C，中断 | `BaseException` | 不捕获 | `except BaseException` → 释放 → `raise` | 不变 | 释放 | 0 |
| C，ABORTED | 无异常 | `_apply(start_aborted)` → 抛 `command_process_failed` | `else` 释放（幂等 no-op） | 不变 | Txn 内释放 | 0 |

### 6.3 `start_run` 结构（最终）

```python
@dataclass(frozen=True)
class _PhaseC:
    result: Optional[Tuple[CommandPlan, RunRecord]]   # 取消路径才有
    started_at: Optional[datetime]                     # OK 路径才有


def start_run(self, plan_id: str):
    phase = None
    try:
        st = self._admit(plan_id)                # 锁内：Fence→reclaim→校验
        token, photo = self._reserve_start(st, plan_id)
        try:
            verdict = self._phase_b_start(photo)         # 锁外；Exception→ABORTED
            with self._lock:
                try:
                    phase = self._phase_c_start(photo, token, verdict)
                except PlanStateError:                   # ① 原码
                    raise
                except Exception:                        # ② 转换
                    logger.exception("command_start_phase_c_failed: plan=%s",
                                     plan_id)
                    raise PlanStateError(
                        "the start could not be verified",
                        code=CODE_PLAN_INVALID_TRANSITION)
        except BaseException:                            # ③ 中断（含 ① ②）
            self._release_if_owner("start", token, plan_id)
            raise
        else:                                            # ① ② 正常返回：幂等释放
            self._release_if_owner("start", token, plan_id)
    except PlanStateError:
        raise                                        # 阶段 A 拒绝：无预留

    if phase.result is not None:                     # 取消路径：已结算
        return phase.result
    return self._launch_and_settle(token, plan_id, photo, phase.started_at)
```

- 阶段 A 的拒绝（`_admit` 抛错）发生在 `token` 绑定之前，`except PlanStateError` 直接抛出，**不释放**（还没有预留）。
- `_phase_c_start` 返回 `_PhaseC`：取消路径 `result=(plan, record), started_at=None`；OK 路径 `result=None, started_at=<那一个 started_at>`。`_launch_and_settle` 拿到的是**同一** `started_at`（§5.1 `finish_run(started_at=None)` 也从 `claim.started_at` 取回它）。
- **取消路径不 return 在 try 内**：`phase.result` 由外层 `else` 完成释放后才使用。
- **OK 路径**：`else` 中 `_release_if_owner` 发现 `st.start` 已被 `start` Txn 置 None → 返回 `False`（幂等）。
- **ABORTED**：`_phase_c_start` 发布 `start_aborted` 并抛 `command_process_failed`；`else` 的释放再次 no-op。

### 6.4 `authorize` 结构

同构：阶段 A `reserve_auth`；B `_phase_b_auth`（Exception→ABORTED）；C 拒绝/意外/ABORTED 处理相同，ABORTED → `auth_aborted`；释放为 `release_auth`。

### 6.5 `_phase_c_start` 的四个分支（与 R9 §6.4 相同，补 ABORTED 的 `plan_planning`）

```python
st = self._state
self._verify_own(st, "start", token, plan_id)        # 预留被 reclaim → busy 类码
plan_now = st.plans.get(plan_id)
if plan_now is None:                 raise PlanStateError(..., STALE)
if plan_now.version != photo.version: raise corrected refusal
if st.snapshots.get(plan_id) is not photo.snapshot:
    raise PlanStateError("the plan changed", CODE_PLAN_STALE)
if plan_now.spec_hash != photo.digest:
    raise PlanStateError("the plan changed", CODE_PLAN_STALE)

if verdict is ABORTED:
    self._apply(Txn(kind="start_aborted", base=st, start=None, cancel=None))
    raise PlanStateError("the process layer failed",
                         code=CODE_PROCESS_FAILED)
started_at = _now()
if verdict is CANCELLED:
    record = _record_for(plan_now, started_at, _cancelled_outcome(), _now())
    hop1 = plan_now.with_state(STATE_RUNNING, reason="cancelled before launch")
    hop2 = hop1.with_state(STATE_CANCELLED, reason="run ended: cancelled",
                           code=CODE_START_CANCELLED)
    self._apply(Txn(kind="start_cancelled", base=st, plan_planning="update",
                    put_plans=(hop1, hop2), start=None, running=None,
                    authorized=None, cancel=None, open_since_del=(plan_id,),
                    del_snapshots=(plan_id,), add_records=(record,)))
    return _PhaseC(result=(hop2, record), started_at=None)
if verdict is GUARD:
    self._apply(self._guard_refusal_txn(st, plan_now, verdict))
    raise PlanStateError(verdict.message, code=verdict.code)

running_plan = plan_now.with_state(STATE_RUNNING,
                                   reason="the user started the run")
claim = RunningClaim(plan_id, running_plan.version, token,
                     time.monotonic(), started_at=started_at)
self._apply(Txn(kind="start", base=st, plan_planning="update",
                put_plans=(running_plan,), start=None, running=claim,
                authorized=None, open_since_del=(plan_id,),
                cancel=Cancellation("running", token, photo.event)))
return _PhaseC(result=None, started_at=started_at)   # OK：交给 _launch_and_settle
```

> `RunningClaim` 增加 `started_at` 字段（§2 补），使 `finish_run(started_at=None)` 能取回真实起点（§5.1）。这是 `ServiceState` 自身的字段，**不改 `RunRecord`**。

---

## 七、启动与结算的完整生命周期（P0-4）

### 7.1 `_Photo` 与 Event（P1-2 统一类型）

```python
@dataclass(frozen=True)
class _Photo:
    version: int
    digest: str                       # plan.spec_hash
    snapshot: Optional[IdentityReport]
    spec: CommandSpec
    root: Optional[str]
    event: Optional[threading.Event]  # START: 必有；AUTH: 恒为 None
    started_at: Optional[datetime] = None


def _require_start_event(photo: _Photo) -> threading.Event:
    if photo.event is None:
        # 程序错误：START 路径必须带 Event；抛 ArgumentError（不是业务码）
        raise ArgumentError("a start launch requires a cancellation event")
    return photo.event
```

- **START**：`reserve_start` 登记 `Cancellation("start", token, local_event)`；`_Photo.event = local_event`；`start` Txn 升级为 `Cancellation("running", token, local_event)`；launch 前 `_require_start_event` 再断言一次。
- **AUTH**：`Cancellation` 不登记；`_Photo.event = None`；从不调用 `_require_start_event`。
- **归属链**：创建（`start_run`）→ 登记（`reserve_start`）→ 升级（`start`）→ 使用（`launch(cancel_event=...)`）→ 清理（`finish`/`start_cancelled`/`start_aborted`/`release_*` 置 None）。

### 7.2 `_launch_and_settle` 完整伪代码（P0-4 核心）

```python
def _launch_and_settle(self, token, plan_id, photo, started_at):
    event = _require_start_event(photo)                 # 前置断言
    handle = None
    raw = None
    started_mono = time.monotonic()
    try:
        try:
            # ① launch
            handle = self._launcher.launch(
                executable=photo.spec.executable, argv=photo.spec.argv,
                cwd=_absolute_cwd(photo.root, photo.spec.cwd),
                env=build_environment(request_pairs=photo.spec.env),
                timeout_seconds=float(photo.spec.timeout_seconds),
                cancel_event=event)                     # 同一对象
            # ② handle 验证
            self._validate_handle(handle)
            # ③ wait
            raw = handle.wait()                         # 基线协议：无参数
            # ④ 结果转换（曾在内层 try 之外）
            outcome = to_outcome(raw)
            if not isinstance(outcome, RunOutcome):
                raise TypeError("to_outcome returned a non-RunOutcome")
        except Exception as error:                      # ①–④ 的普通异常
            logger.exception("command_launch_failed: plan=%s", plan_id)
            self._best_effort_cancel_guarded(handle, plan_id, original=error)
            # ④ 失败时 outcome 尚未生成：用失败结果
            try:
                outcome = to_outcome(_failed_result(
                    CODE_PROCESS_FAILED,
                    f"the process layer failed: {type(error).__name__}",
                    started_mono))
            except Exception:
                outcome = _downgrade()                  # §5.3，不再抛
        # ⑤ 正常结算（含降级重试、可能 poison）
        finished, record = self._settle_running(token, plan_id, outcome,
                                                started_at)
        if record is None:
            # ⑥ 确定的安全路径：_settle_running 已 poison 或拒绝
            raise PlanStateError(
                "the run ended but could not be recorded",
                code=(CODE_SERVICE_POISONED if self._is_poisoned()
                      else CODE_PROCESS_FAILED))
        return finished, record
    except BaseException as exc:                        # ⑦ 中断（含 ⑤/⑥ 抛出的）
        if not self._is_settled_for(token, plan_id):
            self._emergency_settle(token, plan_id, exc, started_at)
        self._best_effort_cancel_guarded(handle, plan_id, original=exc)
        raise
    finally:
        raw = None
```

### 7.3 每个阶段的异常行为（P0-4 要求逐条）

| 阶段 | 普通 Exception | BaseException |
|---|---|---|
| ① `launch` | 记日志、清理 handle、`outcome = failed` → ⑤ 正常结算 | ⑦ emergency 收敛、原样传播 |
| ② `_validate_handle` | `TypeError` → 同上 | ⑦ |
| ③ `wait` | 同上 | ⑦ |
| ④ `to_outcome` | 构造失败结果并**再转换**；仍失败 → `_downgrade()`（常量对象，不再抛） | ⑦ |
| ⑤ `_settle_running` | 内部重试/降级/poison，**不抛普通异常**；返回 `(None, None)` 时 ⑥ | ⑦（settle 内 BaseException 直接冒泡，未发布 → emergency 处理） |
| ⑥ 公开码 | 抛 `PlanStateError`（安全码）；无残留 RUNNING（已 poison） | — |
| ⑦ emergency | `_emergency_settle` 自身只捕获普通异常；再抛则 `_mark_poisoned` 并 critical | 原始 exc 永远是最终传播对象 |

**关键性质（逐条对照评审要求）**：

1. **结果转换失败不得遗留 RUNNING**：④ 的失败仍进入 ⑤，由 ⑤ 写记录并摘除 claim。
2. **正常结算失败不得遗留可用 RUNNING**：⑤ 的两次构造都失败 → `_mark_poisoned`；之后读入口可见 `poisoned`、写入口拒绝。
3. **结算完成后不得重复结算**：⑦ 在调用 `_emergency_settle` 前检查 `_is_settled_for(token, plan_id)`——claim 已被本次清除 → 跳过。该检查是**幂等**的：`_settle_running` 本身在 claim 为 None/token 不符时 no-op，所以即便检查有竞态，也不会写第二条记录。
4. **清理异常不覆盖原始异常**：`_best_effort_cancel_guarded` 吞掉并记 critical。
5. **emergency 失败 → 确定路径**：`_emergency_settle` 失败即 `_mark_poisoned`；poison 也失败 → fence（§8.3）。
6. **返回记录失败时公开 API**：⑥ 抛 `PlanStateError`（`command_process_failed` / `command_service_poisoned`）。
7. **启动器资源责任**：`launch` 抛异常≠进程一定没启动。`handle` 为 None 时无法清理；由 launcher 自己的 `launch` 实现负责不在异常路径泄漏进程（基线 `launcher.py` 的 `launch()` 在创建进程前抛 `LaunchUnavailable`，天然如此）。R10 登记 R-LAUNCH-RESOURCE，并在 `_emergency_settle` 写入 `RunOutcome.message` 的“进程状态未知”文本。

`_is_settled_for`：

```python
def _is_settled_for(self, token: str, plan_id: str) -> bool:
    with self._lock:
        st = self._state
        return (st.running is None
                or st.running.token != token
                or st.running.plan_id != plan_id)
```

### 7.4 `_emergency_settle`

```python
def _emergency_settle(self, token, plan_id, exc, started_at):
    try:
        outcome = RunOutcome(status=RUN_FAILED, code=CODE_INTERRUPTED,
                             message=f"interrupted: {type(exc).__name__}")
    except Exception:
        return self._mark_poisoned("emergency outcome could not be built")
    finished, record = self._settle_running(token, plan_id, outcome,
                                            started_at)
    if record is None and not self._is_poisoned():
        self._mark_poisoned(
            f"emergency settle failed for {type(exc).__name__}")
    return record
```

- 只在 ⑦ 中调用（唯一调用点，§11 调用图）。
- `_settle_running` 内部对 BaseException 不捕获；若 emergency 的 settle 也抛 BaseException，则它从 `_emergency_settle` 冒泡，但 ⑦ 的 `raise` 已在栈上——**原始 exc 会因 finally 中再次抛出而变成被替换**。R10 明确规定：`_emergency_settle` 的调用必须包一层：

```python
    except BaseException as exc:
        try:
            settled = self._is_settled_for(token, plan_id)
            if not settled:
                self._emergency_settle(token, plan_id, exc, started_at)
        except BaseException as cleanup:
            logger.critical("command_emergency_interrupted: plan=%s "
                            "cleanup=%s original=%s", plan_id,
                            type(cleanup).__name__, type(exc).__name__)
        try:
            self._best_effort_cancel_guarded(handle, plan_id, original=exc)
        except BaseException as cleanup:
            logger.critical("command_cleanup_interrupted: plan=%s "
                            "cleanup=%s", plan_id, type(cleanup).__name__)
        raise
```

### 7.5 释放与启动的顺序（为什么 `else` 释放后再 launch 是安全的）

`start_run` 的 `else` 在 `_launch_and_settle` 之前执行 `_release_if_owner("start", ...)`：OK 路径上 `start` Txn 已把 `st.start = None`，因此它返回 `False`，**不会**清掉 RUNNING 绑定（绑定在 `st.running` 与 `st.cancel`，不在 `st.start`）。顺序因此安全。

### 7.6 `_best_effort_cancel_guarded`

```python
def _best_effort_cancel_guarded(self, handle, plan_id, *, original):
    if handle is None:
        return
    cancel = getattr(handle, "cancel", None)
    if not callable(cancel):
        return
    try:
        cancel()
    except BaseException as cleanup:
        logger.critical("command_cleanup_interrupted: plan=%s cleanup=%s "
                        "original=%s", plan_id, type(cleanup).__name__,
                        type(original).__name__)
```

---

## 八、Poison 与并发（架构 A / C）

### 8.1 `Fence`

```python
class _Fence:
    """Stops write entries when poisoned state could not be published."""
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.poison_fence = False
```

- 每个写入口（§8.4 表）进入时：`with self._fence.lock: fenced = self._fence.poison_fence`；`fenced` → 抛 `PlanStateError(code=CODE_SERVICE_POISONED)`。
- fence 只由 `_mark_poisoned` 在**发布失败**时置 True，永不清除（只有重建实例能清）。
- 读入口不受 fence 影响。

### 8.2 调用者逐个检查（架构 A）

| 调用者 | 位置 | 对 False 的处理 |
|---|---|---|
| `_settle_running` 判定 3/4 | §5.2 | 返回 `(None, None)`；若 poison 失败则 fence 已置 → ⑥ 抛 `command_service_poisoned` |
| `_settle_running` 循环结束 | §5.2 | 同上 |
| `_emergency_settle` | §7.4 | 返回 None；⑦ 继续传播原异常 |
| `_publish` 的 `MemoryError` | §2.4 | 直接调用后抛 `MemoryError` 原样 |
| `_release_if_owner` 的 poisoned 分支 | §4.1 | `raise`（不吞） |

**False 的语义**：poison 状态**未能发布**。此时服务**不得**被当成可用：fence 已置，所有写入口拒绝；读入口显示旧状态（绝不是 `poisoned=True`），因此调用方看到的错误是 `command_service_poisoned`（来自 fence），而不是“成功”。

### 8.3 `_mark_poisoned`

```python
def _mark_poisoned(self, reason: str) -> bool:
    for attempt in (0, 1):
        try:
            with self._lock:
                st = self._state
                if st.poisoned:
                    return True
                self._apply(Txn(kind="poison", base=st, plan_planning="none",
                                poisoned=True, poison_reason=reason))
            logger.critical("command_service_poisoned: reason=%s", reason)
            return True
        except PlanStateError:
            continue                        # base 变化（同线程重入）
        except BaseException as error:
            logger.critical("command_service_poison_failed: reason=%s "
                            "error=%s", reason, type(error).__name__)
            break
    with self._fence.lock:
        self._fence.poison_fence = True
    logger.critical("command_service_poison_fenced: reason=%s", reason)
    return False
```

- **不递归**：失败即置 fence，返回 False。
- **恢复边界**：只有重建实例（新 `CommandRunService`）能解除。

### 8.4 写入口的 Fence 检查

所有写入口（`create_plan`、`confirm`、`authorize`、`start_run`、`finish_run`、`refuse`、`expire`、`edit_args`、`forget_project`、`_reclaim_expired`）在锁内第一步调用 `_require_not_poisoned()`：

```python
def _require_not_poisoned(self) -> None:
    with self._fence.lock:
        fenced = self._fence.poison_fence
    if fenced:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)
    if self._state.poisoned:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)
```

### 8.5 cancel / finish 竞争（架构 C）

**基线事实**：`cancel_current`（`service.py:603-611`）在锁内读 `self._cancel_event` 并调用 `event.set()`，返回值“是否 set 了”。

**R10 线性化点**：

| 动作 | 线性化点 | 持锁 |
|---|---|---|
| `cancel_current` 读取 `st.cancel` | 锁内（取 `st = self._state` 的瞬间） | 是 |
| `event.set()` | **锁外**（锁已释放） | 否 |
| `_settle_running` 判定 + `_apply(finish)` | 锁内；`_apply` 成功即线性化点 | 是 |
| claim 清除 | `finish` Txn 的 `running=None` 发布瞬间 | 是 |

**交代表**：

| 交错 | 结果 | 记录 |
|---|---|---|
| cancel 先（拿到 `st.cancel.event`） | set 后 launch 线程在下一次 `is_set()` 看到取消 → `cancelled` | 1 条 |
| finish 先（claim 已清，cancel 为 None） | `cancel_current` 读到的 `st.cancel is None` → 返回 False | 1 条（finish） |
| 同时：cancel 已读出 Event，finish 已发布 | finish 成功；随后的 `set()` 落在**旧 Event** 上——但该 Event 已不被任何人等待（§9.3 E4），且下一次启动用**新** Event；无害 | 1 条 |
| finish 后再次 `cancel_current` | `st.cancel is None` → False | 不变 |

**明确结论**：

1. **业务决定权**：谁先在锁内完成 `_apply`/读取，谁先。finish 发布后，cancel 只会得到 False。
2. **Event 已 set 但 finish 已成功**：不影响已写记录；launch 线程早已结束。
3. **旧 Event 是否可能再次被 set**：`cancel_current` 只能通过 `st.cancel` 拿到 Event；`finish` 把 `st.cancel` 置 None 后，旧 Event **不再可达**（除线程栈上的本地引用，而它只用于 `is_set()`，不用于 `set()`）。⇒ **不会**。
4. **取消是否影响下一次启动**：`start_run` 每次创建新 Event（E2），旧的不会进 `st.cancel`。
5. `cancel_current` 返回 True 当且仅当它在锁内读到 `st.cancel` 并执行了 `set()`——**不允许**返回 True 却没 set。

```python
def cancel_current(self) -> bool:
    with self._lock:
        self._require_not_poisoned_silent()      # fence/poisoned → 直接 False
        st = self._state
        binding = st.cancel
        if binding is None:
            return False
        event = binding.event
    event.set()
    logger.info("command_cancel_requested: owner=%s", binding.owner)
    return True
```

---

## 九、架构检查 B：深层不可变（逐字段）

### 9.1 读源码得到的字段类型（`models.py`、`identity.py`、`launcher.py`、`catalog.py`）

| 类型 | 字段 | 类型 | 可变？ | 结论 |
|---|---|---|---|---|
| `FileIdentity`（identity.py:44-67） | `path`、`sha256` | str | 否 | 深不可变 |
| | `device`、`inode`、`size` | `Optional[int]` | 否 | |
| `IdentityReport`（identity.py:70-106） | `executable`、`cwd` | str | 否 | |
| | `executable_state`、`cwd_state` | str | 否 | |
| | `executable_identity` | `Optional[FileIdentity]`（frozen） | 否 | |
| | `codes`、`notes` | `Tuple[str, ...]` | 否 | |
| `ProgramEntry`（catalog.py:90-157） | `candidates`、`fixed_argv` | `Tuple[str, ...]` | 否 | |
| | `arg_checker` | `Optional[Any]`（可调用对象） | **对象身份不可变，但调用对象本身可携带状态** | 不入 `ServiceState`（目录是模块级常量），风险 R-ENTRY-CALLABLE |
| | 其余（str/bool/int/None） | 标量 | 否 | |
| `CommandSpec`（models.py:177-243） | `argv`、`env` | `Tuple[...]`（`__post_init__` 强制，:196-208） | 否 | 深不可变 |
| | `program`、`executable`、`cwd`、`timeout_seconds` | str/int | 否 | |
| `CommandRequest`（models.py:249-312） | `args`、`env`、`basis` | tuple（强制，:269-295） | 否 | 深不可变 |
| | `program`、`cwd`、`origin`、`reason` | str；`project_id`/`timeout_seconds` 为 `Optional[int]` | 否 | |
| `ValidationReport`（models.py:318-361） | `codes`、`notes` | tuple | 否 | |
| | `spec` | `Optional[CommandSpec]`（frozen） | 否 | |
| `CommandPlan`（models.py:367-458） | `request`、`report` | frozen | 否 | |
| | `supersedes` | tuple | 否 | |
| | `created_at`、`updated_at` | `datetime`（不可变对象） | 否 | |
| | 其余 | str/int/tuple/None | 否 | |
| `RunOutcome`（models.py:472-513） | 全部 | str/bool/int/`Optional[int]`；tail 为 str | 否 | 深不可变 |
| `RunRecord`（models.py:516-552） | `argv` | tuple | 否 | |
| | `outcome` | frozen | 否 | |
| | 其余 | str/`Optional[datetime]` | 否 | |
| `RawResult`（launcher.py:58-70） | 全部 | str/bool/int/`Optional[int]` | 否 | 深不可变（且只作为 `to_outcome` 输入短生命期存在） |

### 9.2 结论与规则

- **无 `list`/`dict`/`set` 字段**；所有序列字段都是 tuple 且被 `__post_init__` 强制；唯一“不可靠”的字段是 `ProgramEntry.arg_checker`（可调用对象），但 `ProgramEntry` **从不进入** `ServiceState`。
- `ServiceState` 仍需防御的只是**容器本身**：`_frozen()` 把 `dict` 包成 `MappingProxyType`，`records` 为 tuple。
- `IdentityReport` 的 `codes`/`notes` 若由 `SystemIdentity` 用 list 构造，**`IdentityReport.__post_init__` 不强制 tuple**——R10 规定 `_phase_b_auth` 在 `put_snapshots` 前调用 `_tuple_report(report)`（`dataclasses.replace(report, codes=tuple(...), notes=tuple(...))`），T100 覆盖。
- **不改 B1 文件**，所以不修改 `IdentityReport` 的 `__post_init__`。

---

## 十、测试矩阵

### 10.1 保留

T01–T72 保留；T73、T76、T79/T80、T86、T88–T91 保留 R9 的定义（T79 增加“launch 收到的 `cancel_event` 与后续 `st.cancel.event` 是同一对象”）。

### 10.2 修订的测试

| 用例 | 前置 | 注入 / 操作 | 入口 | 预期返回/异常 | ServiceState | marker | 记录 | poisoned | 下次调用 |
|---|---|---|---|---|---|---|---|---|---|
| **T74** 新建 | 空 | `create_plan`（allowed）、`create_plan`（refused）、`edit_args` | 公开 | 三个对象，均 v1 | `plan(id)` 可见；`open_plans` 含前两个 | 无 | 0 | 否 | 允许 |
| **T75** 非法新建 | — | 直接调 `_apply`：v2 / state=authorized / 已存在 ID / `edit` 无 supersedes / supersedes 指向非 expired | 内部 | 分别 `command_plan_invalid_transition` ×2、`command_plan_stale`、`command_plan_invalid_transition` ×2 | **逐字段等于调用前**（`st is before`） | 不变 | 0 | 否 | 允许 |
| **T84-A** 底层降级 | RUNNING | `_record_for` 第 1 次抛 `RuntimeError` | `finish_run(plan_id, done)` | `(finished, record)` | 计划 `failed` | `running=None` | 1 条（降级） | 否 | 允许 |
| **T84-B** 公开路径 | RUNNING | 同上（经 `finish_run`，`started_at=None`） | 公开 | 同上；记录 `started_at == claim.started_at` | 同上 | 同上 | 1 | 否 | 允许 |
| **T85** wait+cancel 双 BaseException | RUNNING | `wait()`→`KeyboardInterrupt`，`cancel()`→`GeneratorExit` | `start_run` | 抛 `KeyboardInterrupt`（`is` 同一对象） | — | `running` 为 None 或 poisoned | 0 或 1 | 视 emergency | 视结果 |
| **T87** 释放 | authorized，C 注入业务拒绝 | monkeypatch `_verify_own` 抛 `PlanStateError` | `start_run` | 原码 | 计划 `authorized` | `start=None`、`cancel=None` | 0 | 否 | 允许（不再 busy） |
| **T92** 非属主释放 | start 预留属于线程 A | 线程 B 用伪造 token 调 `_release_if_owner` | 内部 | `False` | 不变（`is`） | `start` 仍在 | 0 | 否 | — |

### 10.3 新增测试 T93–T101

| 用例 | 前置 | 注入 | 预期 |
|---|---|---|---|
| **T93** 结果转换失败 | RUNNING，launcher 返回“正常”结果 | `to_outcome` 第 1 次抛 `ValueError` | 记录 1 条 `failed/command_process_failed`；`running_plan() is None`；未 poisoned；无残留 |
| **T94** `start_cancelled` 多步 | authorized，阶段 B 取消 | — | 计划 `cancelled` v+2；记录 1 条；`cancel=None`；`start=None`；发布 1 次 |
| **T95** 结算中 BaseException | RUNNING | `_apply` 在 `finish` 时抛 `KeyboardInterrupt` | 抛 `KeyboardInterrupt`；emergency 已尝试；`running` None 或 poisoned；记录 ≤1 |
| **T96** 降级构造也失败 | RUNNING | `_record_for` 与 `_downgrade` 均抛 | `finish_run` 抛 `command_process_failed`；poisoned；记录 0；`running` 不变（poisoned 后读可见） |
| **T97** B 阶段异常 | authorized / pending_confirm | `identity.inspect` 抛 `RuntimeError` | `command_process_failed`；计划不变；`start`/`auth` 为 None；记录 0 |
| **T98** `_apply` 字段白名单 | — | 构造 `Txn(kind="confirm", running=...)` | `ArgumentError`；状态不变 |
| **T99** poison 发布失败 | — | `_apply(poison)` 两次均抛 `PlanStateError` | `_mark_poisoned` 返回 False；`fence=True`；随后 `create_plan` 抛 `command_service_poisoned`；无递归 |
| **T100** `IdentityReport` 转 tuple | B 返回 list 版 report | `_phase_b_auth` | `st.snapshots[id].codes` 为 tuple；`IdentityReport` 之外的对象不变 |
| **T101** cancel/finish 竞争 | RUNNING | 用 barrier 使 finish 先发布 | 记录 1 条；`cancel_current()` 返回 False；旧 Event `is_set()` 为 False |

### 10.4 每个测试的九项要求落实

§10.2/§10.3 的列即：前置条件、注入位置、执行入口、预期异常/返回值、ServiceState、RUNNING/START/AUTH/cancel、RunRecord 数量、poisoned、是否允许下一次调用——全部逐列给出。

---

## 十一、调用关系与异常路径核对

```
create_plan ─┐
confirm ─────┤
authorize ───┼─→ _admit ─→ _apply(…)
start_run ───┤        │
finish_run ──┤        └─→ _settle_running ─→ _apply(finish / finish_interrupted)
refuse/expire┤                     └─→ _mark_poisoned ─→ _apply(poison) ─→ (失败) _Fence
edit_args ───┤
forget_project
   │
   └─→ _reclaim_expired ─→ _apply(reclaim)

start_run ─→ _phase_b_start (I/O, 锁外)
          ─→ _phase_c_start ─→ _apply(reserve_start/start/start_cancelled/start_aborted/…)
          ─→ _launch_and_settle
                 ├─ launch / _validate_handle / wait / to_outcome
                 ├─ Exception → _best_effort_cancel_guarded → _settle_running
                 └─ BaseException → _is_settled_for? → _emergency_settle → _settle_running
                                   → _best_effort_cancel_guarded → raise
```

| 核对项 | 结论 |
|---|---|
| 所有持久写经 `_apply` | ✅（`cancel_current` 只 set Event；`_Fence` 是进程内熔断标志，不进入 `ServiceState`） |
| 所有 RunRecord 经 `_record_for` | ✅（§5.2、§6.5；`finish_run` 不直接构造） |
| 所有预留释放守 token | ✅（§4.1；T92） |
| 所有 Event 字段类型一致 | ✅（§7.1 `Optional`；START 断言非 None） |
| 异常路径均能释放或安全 | ✅（§7.3 表；fence 兜底） |
| 普通 Exception / BaseException 一致 | ✅（§6.1 捕获顺序；§7.3） |
| 降级失败有明确处理 | ✅（§5.2 `break` → poisoned） |
| `_mark_poisoned` 失败不让服务继续 | ✅（§8.3 fence） |
| 深层不可变有字段依据 | ✅（§9.1） |
| cancel/finish 有线性化规则 | ✅（§8.5） |

---

## 十二、交叉一致性检查（15 项）

| # | 检查 | 结论 |
|---|---|---|
| 1 | 21 kind 定义/数量/入口/测试 | ✅ §3.1/§3.7 |
| 2 | `_apply` 新建与更新均写 staged | ✅ §3.3 |
| 3 | 重复 ID 不可能被误判为更新 | ✅ planning 由 kind 决定；T75 |
| 4 | 所有持久写经 `_apply` | ✅ §11 |
| 5 | 预留释放守 token | ✅ §4.1 |
| 6 | 所有 RunRecord 经 `_record_for` | ✅ §5.2/§6.5 |
| 7 | 签名与参数一致 | ✅ `_launch_and_settle(token, plan_id, photo, started_at)`；`_settle_running(token, plan_id, outcome, started_at)` |
| 8 | Event 类型与来源一致 | ✅ §7.1 |
| 9 | 异常路径完成释放或安全 | ✅ §7.3/§8.3 |
| 10 | Exception / BaseException 一致 | ✅ §6.1 |
| 11 | 降级失败有处理 | ✅ §5.2 |
| 12 | poison 失败不危险 | ✅ §8.2/§8.3 |
| 13 | 深层不可变有依据 | ✅ §9.1 |
| 14 | cancel/finish 线性化 | ✅ §8.5 |
| 15 | 测试验证伪代码 | ✅ §10.2/§10.3 |

---

## 十三、剩余风险与待人工决策

| # | 风险/问题 | 处理 |
|---|---|---|
| R1 | `models.py:390-405` 不强制 `created_at == updated_at`；§3.4 依赖基线 `create_plan` 的行为 | 已用基线代码核实；B2-B 若从未经 `create_plan` 的路径构造新计划，需补校验 |
| R2 | `ProgramEntry.arg_checker` 是任意可调用对象 | 不进入 `ServiceState`；登记 |
| R3 | `_root_for` 回调在锁内执行，理论上可重入写入口 | 登记 R-REENTRANT-ROOT；B2-B 约束回调不得调用服务 |
| R4 | 未使用 `Txn` 白名单的字段组合（如 `authorize` 带 `running`） | 由 §3.2 断言拒绝；T98 |
| R5 | `reclaim` 允许同时改 `start` 与 `auth` | 文档限定“一次一个预留”；实现时按调用点检查 |
| R6 | `cancel_current` 在锁外 `set()`，与 finish 竞争 | §8.5 表：无害（旧 Event 不可再达） |
| R7 | `_launch_and_settle` 的 `to_outcome` 依赖 `RawResult` 形状 | 失败即降级为 `_downgrade()` |
| R8 | poison 后读入口仍返回旧快照 | 设计如此（诊断用）；写入口全部拒绝 |
| R-TOCTOU-W2 | 复验→exec 窗口 | 已知接受 |
| R-CLOCK | 墙上时钟回退 | `_last_reading` 钳制 + 日志 |
| R13 | 全量测试 0xC0000409 | 既有 |

**待人工决策（不擅自扩大改动）**：
- D1：`reclaim` 是否拆成 `reclaim_start` / `reclaim_auth` 两个 kind（R10 保持一个）。
- D2（已在本轮由 §6.3 `_PhaseC` 解决，保留为记录）：`_phase_c_start` 返回 `_PhaseC(result, started_at)`，取消路径与 OK 路径都能拿到 `started_at`，且 `start_run` 不在 try 内 return。
- D3：`edit_args` 是否合并为单一 Txn（R10 保持两个）。

---

## 十四、交付（对应任务第八节）

1. R9→R10 对照：§〇。
2. P0 关闭证据：
   - P0-1：§3.3（新建分支写 staged、planning 由 kind 决定、拒绝已存在）、§3.4、§3.6（重复 ID/多步）、T74/T75。
   - P0-2：§3.1（可执行 `TXN_KINDS`）、§3.2（`FIELDS`）、§3.7（21 行表 + 核对结论）。
   - P0-3：§1.4（锁协议核实）、§4.1（方案 A 伪代码）、T87/T92。
   - P0-4：§7.2（全包主流程）、§7.3（逐阶段表）、T93/T95/T96。
3. P1 关闭证据：
   - P1-1：§5.2（降级在 try 内）、§5.3（逐字段核对）。
   - P1-2：§7.1（`Optional` 统一 + 断言）。
   - P1-3：§6.1（捕获顺序事实）、§6.2（决策表）。
   - P1-4：§5.1（`finish_run` 关系）、T84-A/T84-B。
4. 架构 A/B/C：§8、§9、§8.5。
5. 21 kind 清单：§3.7。
6. 调用关系与异常路径：§11。
7. 测试矩阵：§10。
8. 风险：§13。
9. 工作区变更：见下。
10. 未改代码/测试：见下。

---

## 十五、工作区与边界

- 只新建 `docs/reports/F4_B2_B1_TECH_DESIGN_R10.md`；R8、R9 保留。
- 未修改 `app/`、`tests/` 或其它源码。
- 未执行 Git 写操作；未启动真实进程；未安装依赖；未进入 B2-B。

（实际工作区条目数、md5 门禁、stash、HEAD 的核对结果在最终汇报中给出。）

R10 设计完成，立即停止，等待人工独立评审；不自行宣布通过，不进入 B2-B。
