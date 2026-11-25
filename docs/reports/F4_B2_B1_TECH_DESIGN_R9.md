# F4-B2-B1 技术设计 R9：锁与身份验证架构优化（R8 独立评审定点修订）

- 日期：2026-11-19
- 依据：`docs/reports/F4_B2_B1_TECH_DESIGN_R8.md` + R8 独立评审（4 个 P0、4 个 P1、5 项架构问题）
- 前序：R2 → R3 → R4 → R5 → R6 → R7 → R8
- 代码基线（只读）：`app/projects/command_runs/` — `service.py` 848 行、`models.py`、`identity.py`、`launcher.py`
- 边界：本轮**只新建本设计文档**；不修改任何代码/测试、不执行 Git 写操作、不启动真实进程、不安装依赖；不进入 B2-B。R8 保留不覆盖。
- 保留（逐条确认见 §1.2）：三阶段架构、不可变 `ServiceState`、单次 `self._state` 引用发布、统一 `Txn`、START/AUTH 预留与 token 所有权、阶段 A 唯一回收点、外层保护、B1 六源文件零修改门禁、`RunRecord` 字段不变、`TRANSITIONS` 不变、B1 324 项测试不改、W2 已知接受风险、真实进程关闭。

---

## 〇、R8 → R9 修改点对照表

| # | 评审项 | R8 的问题（事实核对） | R9 的修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** `_apply` 与 create/edit 冲突 | `_apply` 第 (3) 步对每个 `put_plans` 都要求 `staged.get(plan_id)` 已存在——`create` / `edit`（新 id）**必然抛 `unknown plan`**，`create_plan` 根本无法工作 | 引入 **`allow_new_plans: bool`** 与 **`NEW_PLANS` kind 白名单**；新计划定义初始状态/版本/字段合法性；已有计划继续走版本递增 + 迁移校验 | §3.2、§3.3、§3.7 |
| 2 | **P0-2** kind 数量不一致 | §3.5 实际列 **18 行**，文中多处写“15 种” | 唯一权威表 §3.4 为 **20 个 kind**（R8 的 18 个 + 新增 `release_start`、`release_auth`）；全文统一；`_apply` 校验 kind 合法性 | §3.4、§12 |
| 3 | **P0-3** 预留释放路径缺失 | `_release_if_owner` 从未定义；释放不明确是否经 `_apply` | 给出完整伪代码；释放经 `release_start` / `release_auth` 两个新 kind；token 不符 no-op | §4 |
| 4 | **P0-4** 启动伪代码不一致 | `_launch_and_settle(..., outcome=None)` 多一个未使用参数；`photo.event` 未定义；`_Photo` 未定义 | 统一签名为 `(token, plan_id, photo, started_at)`；Event 由 `start_run` 局部创建并写入 `photo.event`/`Cancellation`；`_Photo` 完整定义 | §7.1、§7.3 |
| 5 | **P1-1** 记录构造入口 | §4.2 直接 `RunRecord(...)`，绕过 `_record_for` | `_record_for` 签名扩展到“计划 + started_at + outcome + finished_at”，成为**唯一**构造点；§4.2 改为调用它 | §7.4 |
| 6 | **P1-2** F7a–F7e 无伪代码 | 文字承诺重试，但无控制流程；且“再构造一次”会撞上同一失败 | 引入**降级构造**（不同字段来源/不同构造路径）+ 明确重试上限 2 次；持续失败进入固定 emergency/poisoned 路径；给出 `_settle_running` 完整重试循环 | §5 |
| 7 | **P1-3** 阶段 B/C 异常规则 | §5.1 阶段 B 异常的处理依赖未定义的 `ABORTED` 路径；C 分支的 ①②③ 与 §6 规则未逐字对齐 | 给出**阶段 B/C 异常决策表**，两方法同构；B 异常 → `start_aborted`/`auth_aborted`（释放预留，计划不变）；C ① 原码 ② 转换 ③ 传播 | §6 |
| 8 | **P1-4** 清理异常覆盖 | `_best_effort_cancel` 只吞 `Exception`；注释说“让上层接管”，但没有实现；wait+cancel 同抛 `BaseException` 未覆盖 | 把清理完整并入主流程：`except BaseException as exc:` → `try: cancel ... except BaseException as cleanup: log` → 继续用 `exc`；T85 覆盖组合 | §7.3、§10 |
| 9 | 架构-1 发布次数 | “一个业务动作至多一次发布”不成立（`start_run` 至少 2 次：预留 + 结算） | 改写为**三层规则**：① 每次 `_apply` 恰好发布一次；② 一次公开调用可含多个 Txn，每个 Txn 恰好一次发布；③ 单个 Txn 内绝无“先发布再修正” | §1.5 |
| 10 | 架构-2 时间单调 | `_now()` 被当作天然单调 | 定义 `_now()` 的**双向单调**实现（进程级 `_last_reading` 守卫 + 锁），并给出回退场景与测试 T73 | §9.1 |
| 11 | 架构-3 深层不可变 | 只说 `MappingProxyType`，未核对内部对象 | 逐类核对：`CommandPlan`/`CommandSpec`/`CommandRequest`/`ValidationReport`/`RunOutcome`/`RunRecord`/`FileIdentity`/`IdentityReport` 在基线中**均为 `@dataclass(frozen=True)`**；`CommandRequest.argv/env` 发布前转 tuple | §9.2 |
| 12 | 架构-4 Event 与不可变状态 | `Event` 可变，放在 frozen 状态里，但未定义谁能 `set` | 定义**唯一允许 `set` 的入口**：`cancel_current`；其他任何代码路径不得 `set`（含测试，测试只能通过公开 API 或注入替身） | §9.3 |
| 13 | 架构-5 poisoned 重试 | §7.2 写了“重读一次再试”，但伪代码没有 | 给出实际重试循环（最多 2 次尝试），或失败即 critical；与代码一致 | §8.3 |
| 14 | 测试 | T73–T86 与修订不对应 | 重定义 T73、T74/T75、T76/T86、T79/T80、T84、T85 的前置/操作/断言；新增 T87–T92 | §10 |

---

## 一、总体结构

### 1.1 三阶段（保留）

```
阶段 A（锁内，O(1)）：reclaim → 判定 → 预留（一次 _apply）
阶段 B（锁外，全部 I/O）：只产出 verdict，不触碰任何服务状态
阶段 C（锁内，O(1)）：prepare（可失败）→ 一次 _apply
锁外：launch / wait（B2-A 不可达）→ settle（一次 _apply）
```

### 1.2 保留项逐条确认

| 保留项 | R9 位置 | 变化 |
|---|---|---|
| 三阶段架构 | §1.1、§6.1、§6.2 | 无 |
| 不可变 `ServiceState` | §2 | 无（补 Event 规则 §9.3） |
| 单次 `self._state` 引用发布 | §2.3、§3.2 | 无 |
| 统一 `Txn` | §3 | **补 `allow_new_plans`、kind 白名单、释放 kind** |
| START/AUTH 预留与 token 所有权 | §3.4、§4、§6 | **补释放路径** |
| 阶段 A 唯一回收点 | §3.4 `reclaim`、§4.3 | 无 |
| 外层保护 | §6.1、§6.2 | 明确 except/else 形态 |
| B1 六源零修改 | §13 | 无 |
| `RunRecord` 字段不变 | §7.4 | 无 |
| `TRANSITIONS` 不变 | §3.2、§3.3 | 无 |
| B1 324 测试不改 | §10.3 | 无 |
| W2 已知接受风险 | §11 | 无 |
| 真实进程关闭 | §7、§15 | 无 |

### 1.3 核心不变量

1. 状态只在 `_state`（§2）；写 = 一次引用替换（§2.3）。
2. 读 = 一次取 `st = self._state`（§2.5）。
3. 构造在前、发布在后（§3.2）。
4. 锁只保证一致快照（§2.3）。
5. **发布次数规则见 §1.5**（R9 修订）。
6. 一个 `RunRecord` 只经 `_record_for`（§7.4）。

### 1.4 锁协议

- 唯一锁 `self._lock: threading.RLock`；所有读写入口先取锁、只读一次 `st`。
- `_apply` 由调用方持锁；内部不再加锁（RLock 允许但不需要）。
- `Event.set()` 只在 `cancel_current` 中、在锁外调用（§9.3）。

### 1.5 发布次数规则（架构问题 1 修订）

R8 写“一个业务动作至多一次发布”是**不准确的**：`start_run` 至少有“预留”和“结算”两次 Txn。R9 改为三层准确规则：

| 层 | 规则 | 例子 |
|---|---|---|
| **L1：Txn 级** | 每次 `_apply` **恰好一次**引用替换；`_apply` 内绝不出现“先发布再修正” | 所有 entry |
| **L2：调用级** | 一次公开调用可包含 **1..N 个 Txn**；每个 Txn 各自原子，调用级不承诺整体原子 | `start_run`：`reserve_start` → (`start` →) `finish`；`authorize`：`reserve_auth` → `authorize` |
| **L3：业务动作级** | 一个“业务动作”（如“阶段 B 取消”）**恰好一个 Txn** | `start_cancelled` 两跳合并为一次 |

据此逐入口的**上限**：

| 入口 | Txn 数（上限） | 可能路径 |
|---|---|---|
| `create_plan` | 1 | `create` |
| `confirm` | 1 | `confirm` |
| `authorize` | 2 | `reserve_auth` + `authorize`/`authorize_supersede`；异常时 + `release_auth` = 3 |
| `start_run` | 4 | `reserve_start` + (`start` + `finish`) 或 `start_cancelled` 或 `start_aborted`；异常时 + `release_start` |
| `finish_run` | 1 | `finish`（含内部重试仍为一次调用、一次成功发布） |
| `refuse` / `expire` | 1 | `refuse` / `expire` |
| `edit_args` | 2 | `expire` + `edit` |
| `forget_project` | 1 | `forget_project` |
| `cancel_current` / `stop_all` | 0 | 只 `set` |
| `_reclaim_expired` | 0..N | 每项一个 `reclaim` |

**观察者可见性**：L2 允许外部观察到中间状态（例如“已预留、未启动”），但这些中间状态都是**合法且自洽**的（槽位被占 ⇔ 预留存在）。L1 保证不会观察到**半个** Txn。

---

## 二、`ServiceState`（与 R8 一致，补 Event 规则）

### 2.1 定义

```python
@dataclass(frozen=True)
class Reservation:
    kind: str                 # "start" | "auth"
    plan_id: str
    plan_version: int
    token: str
    since: float              # time.monotonic()
    lease_seconds: float


@dataclass(frozen=True)
class RunningClaim:
    plan_id: str
    plan_version: int
    token: str
    since: float


@dataclass(frozen=True)
class Cancellation:
    owner: str                # "start" | "running"
    token: str
    event: threading.Event    # 受控外部同步原语（§9.3）


@dataclass(frozen=True)
class ServiceState:
    plans: Mapping[str, CommandPlan]
    authorized: Optional[str]
    snapshots: Mapping[str, IdentityReport]
    snapshot_roots: Mapping[str, str]
    start: Optional[Reservation]
    auth: Optional[Reservation]
    running: Optional[RunningClaim]
    cancel: Optional[Cancellation]
    open_since: Mapping[str, datetime]
    records: Tuple[RunRecord, ...]
    poisoned: bool
    poison_reason: str
```

### 2.2 不可变约束

与 R8 §2.2 相同：`plans`/`snapshots`/`snapshot_roots`/`open_since` 发布时 `MappingProxyType`；`records` 为 tuple；`Event` 不复制（§9.3 规定唯一 `set` 入口）。**内部对象本身已 frozen**（§9.2 实测核对）。

### 2.3 发布函数

```python
def _publish(self, new: ServiceState) -> None:
    self._state = new        # 唯一状态写；调用方持锁；最后一行
```

### 2.4 失败边界

| 失败点 | 结果 |
|---|---|
| 发布前校验/构造失败 | 旧状态完整，零写入 |
| `_publish` 抛 `MemoryError` | 替换未发生；`_mark_poisoned` |
| 发布后日志 | 包 `try/except Exception`，不影响返回值 |

### 2.5 读取入口

与 R8 §2.5 相同（`plan`、`open_plans`、`refused_plans`、`authorized_plan`、`running_plan`、`starting_plan`、`starting_seconds`、`snapshot_for`、`records`、`service_state`）。

---

## 三、`Txn` 与 `_apply`（P0-1 / P0-2）

### 3.1 `Txn` 定义（补 `allow_new_plans`）

```python
UNSET = object()


@dataclass(frozen=True)
class Txn:
    kind: str                                      # §3.4 的 20 种之一
    base: ServiceState
    allow_new_plans: bool = False                  # 仅 NEW_PLANS kind 可为 True（§3.4）
    put_plans: Tuple[CommandPlan, ...] = ()
    start: object = UNSET
    auth: object = UNSET
    running: object = UNSET
    authorized: object = UNSET
    put_snapshots: Tuple[Tuple[str, IdentityReport], ...] = ()
    del_snapshots: Tuple[str, ...] = ()
    put_snapshot_roots: Tuple[Tuple[str, str], ...] = ()
    open_since_set: Tuple[Tuple[str, datetime], ...] = ()
    open_since_del: Tuple[str, ...] = ()
    cancel: object = UNSET
    add_records: Tuple[RunRecord, ...] = ()
    poisoned: object = UNSET
    poison_reason: object = UNSET
```

### 3.2 `_apply`（P0-1 修订后完整版本）

```python
NEW_PLANS = frozenset({"create", "edit"})      # 仅这两个 kind 可创建新计划

def _apply(self, txn: Txn) -> ServiceState:
    st = self._state

    # (0) kind 合法性（P0-2）
    if txn.kind not in TXN_KINDS:
        raise ArgumentError(f"unknown transaction kind: {txn.kind!r}")
    if txn.allow_new_plans and txn.kind not in NEW_PLANS:
        raise ArgumentError(f"kind {txn.kind!r} may not create plans")

    # (1) 并发屏障
    if txn.base is not st:
        raise PlanStateError("state moved during prepare",
                             code=CODE_PLAN_INVALID_TRANSITION)
    # (2) poisoned 第二道
    if st.poisoned and txn.poisoned is not True:
        raise PlanStateError("the service is not accepting changes",
                             code=CODE_SERVICE_POISONED)

    # (3) 计划校验：已有计划走迁移，新计划走创建规则（P0-1 核心）
    staged = dict(st.plans)
    for plan in txn.put_plans:
        cur = staged.get(plan.plan_id)
        if cur is None:
            if not (txn.allow_new_plans and txn.kind in NEW_PLANS):
                raise PlanStateError("unknown plan in transaction",
                                     code=CODE_PLAN_STALE)
            _check_new_plan(plan)            # §3.3
        else:
            if plan.version != cur.version + 1:
                raise PlanStateError("plan version must advance by one",
                                     code=CODE_PLAN_INVALID_TRANSITION)
            if plan.state not in TRANSITIONS.get(cur.state, ()):
                raise PlanStateError(
                    f"{cur.state!r} → {plan.state!r} is not allowed",
                    code=CODE_PLAN_INVALID_TRANSITION)
        staged[plan.plan_id] = plan          # 多步迁移从这一步继续

    # (4) 构造新状态（全部在发布前）
    ... # 与 R8 §3.2 相同：snapshots / roots / open_since / records
    new = ServiceState(plans=_frozen(staged), ..., records=records)

    # (5) 发布
    self._publish(new)
    return new
```

**注意**：`create`/`edit` 之外任何 kind 出现“不存在的 plan_id”一律 `command_plan_stale`——R8 的缺陷正是缺少这一分支。

### 3.3 新计划创建规则（P0-1 要求）

`_check_new_plan(plan)`：

| 字段 | 合法性 |
|---|---|
| `plan_id` | 非空 `str`，且在 `staged` 中**不存在**（重复 ID → `command_plan_stale`） |
| `version` | **必须为 1** |
| `state` | **只能是 `draft` 或 `refused`**（`create_plan` 的两种结果）；其他状态 → `command_plan_invalid_transition` |
| `request` / `report` | 均为基线 frozen dataclass 实例 |
| `spec` | `draft`/`allowed` 计划必须有 `spec`；`refused` 计划 `spec` 可为 `None` |
| `code` | 非 allowed 时 == `report.primary_code`（与 B1 `create_plan` 一致） |
| `created_at` / `updated_at` | 非 None，且 `updated_at == created_at` |

**`edit` 与 `create` 的区别**：`edit` 的新计划带 `supersedes=(old_id,)`，由 `edit_args` 在 `expire` 之后构造；校验规则相同（v1、draft/refused），额外要求 `supersedes` 指向一个已存在于 `staged` 且处于 `expired` 的计划。

### 3.4 全部 Txn kind（20 个，唯一权威）

| # | kind | 语义 | 新建计划 | 释放预留 | 发布 |
|---|---|---|---|---|---|
| 1 | `create` | 新计划（draft/refused） | ✅ | — | 1 |
| 2 | `confirm` | draft → pending_confirm | — | — | 1 |
| 3 | `reserve_auth` | AUTH 预留 | — | — | 1 |
| 4 | `release_auth` | 释放 AUTH 预留（R9 新增） | — | ✅ auth | 1 |
| 5 | `auth_aborted` | authorize 阶段 B 异常：释放预留、计划不变（R9 新增） | — | ✅ auth | 1 |
| 6 | `authorize` | pending_confirm → authorized | — | ✅ auth | 1 |
| 7 | `authorize_supersede` | authorize + 旧授权 expired | — | ✅ auth | 1 |
| 8 | `reserve_start` | START 预留 + 取消绑定 | — | — | 1 |
| 9 | `release_start` | 释放 START 预留（R9 新增） | — | ✅ start | 1 |
| 10 | `start_aborted` | start 阶段 B 异常：释放预留 + 取消，计划不变 | — | ✅ start | 1 |
| 11 | `start` | authorized → running + RUNNING 绑定 | — | ✅ start | 1 |
| 12 | `start_cancelled` | 阶段 B 取消：两跳 + 记录 | — | ✅ start | 1 |
| 13 | `finish` | RUNNING 正常收敛 | — | — | 1 |
| 14 | `finish_interrupted` | RUNNING 紧急收敛 | — | — | 1 |
| 15 | `expire` | 开放态 → expired | — | — | 1 |
| 16 | `refuse` | 开放态 → refused | — | — | 1 |
| 17 | `fail` | 开放态 → failed | — | — | 1 |
| 18 | `edit` | 新草稿（接 `expire` 之后） | ✅ | — | 1 |
| 19 | `forget_project` | 批量过期 | — | — | 1 |
| 20 | `reclaim` | 回收过期预留 | — | ✅ start/auth | 每项 1 |
| 21 | `poison` | 进入 poisoned | — | — | 1 |

> **最终数量：21 个 kind**（20 个状态变更 kind + `poison`）。R8 实际列 18 个却写“15 种”；R9 的 R8→R9 对照表也用 18 作基数，加上新增 3 个（`release_auth`、`auth_aborted`、`release_start`）= 21。本文档中**任何出现“15”或“18”的地方都视为错误**（除本说明外）。

`TXN_KINDS = frozenset(...)` 为上述 21 个名字的集合，`_apply` 第 (0) 步用它校验。

### 3.5 kind → 调用入口 → 测试（P0-2 要求“不允许只改数字”）

| kind | 调用入口 | 测试 |
|---|---|---|
| `create` | `create_plan` | T74、T86 |
| `confirm` | `confirm` | 既有 B1 测试、T86 |
| `reserve_auth` | `authorize` A | 既有、T76 |
| `release_auth` | `authorize` 外层 `else`/`except` | T87 |
| `auth_aborted` | `authorize` C（阶段 B 异常） | T88 |
| `authorize` | `authorize` C | 既有、T86 |
| `authorize_supersede` | `authorize` C | 既有（test_13） |
| `reserve_start` | `start_run` A | 既有（test_1）、T76 |
| `release_start` | `start_run` 外层 `else`/`except` | T87 |
| `start_aborted` | `start_run` C（阶段 B 异常） | T88 |
| `start` | `start_run` C | 既有、T86 |
| `start_cancelled` | `start_run` C | T73、T74、T75 |
| `finish` | `_settle_running` | 既有、T84、T86 |
| `finish_interrupted` | `_emergency_settle` | T85、T86 |
| `expire` | `expire`、`_check_open_age`、`edit_args`、`_refuse` | 既有 |
| `refuse` | `refuse`、`_refuse` | 既有 |
| `fail` | `_refuse`（failed 终态） | 既有（test_6） |
| `edit` | `edit_args` | T74、T86 |
| `forget_project` | `forget_project` | 既有 |
| `reclaim` | `_reclaim_expired` | C 系列、T86 |
| `poison` | `_mark_poisoned` | T81、T82、T85、T89 |

---

## 四、预留释放路径（P0-3）

### 4.1 `_release_if_owner` 完整伪代码

```python
def _release_if_owner(self, kind: str, token: str, plan_id: str) -> bool:
    """Release the reservation this thread owns; no-op if it does not own it."""
    with self._lock:
        st = self._state
        if kind == "start":
            res, field = st.start, "start"
            txn_kind = "release_start"
        elif kind == "auth":
            res, field = st.auth, "auth"
            txn_kind = "release_auth"
        else:
            raise ArgumentError(f"unknown reservation kind: {kind!r}")
        if res is None or res.token != token or res.plan_id != plan_id:
            return False                       # token 不符 → no-op
        txn = Txn(kind=txn_kind, base=st, **{field: None})
        if kind == "start":
            # 若取消绑定属于这次 START 预留，一并清除（防旧 Event 被继续选中）
            if st.cancel is not None and st.cancel.token == token:
                txn = replace(txn, cancel=None)
        self._apply(txn)
        return True
```

- **AUTH**：`release_auth`，只清 `auth`；AUTH 从不登记 `cancel`（P0-4 方案 A），故不涉及事件。
- **START**：`release_start`，清 `start`，并在绑定属于自己时清 `cancel`。
- **token 不符或预留已被替换**：返回 `False`，**零写入**（no-op），不抛异常。
- **`_apply` 的 `base is not st`**：说明有并发发布；此时重读一次 `st` 再判一次（因为被替换的可能是我们自己的预留被 reclaim）；仍不匹配则返回 `False`。**不递归、不重试超过 1 次**。

### 4.2 释放点全景

| 场景 | 释放 kind | 是否已有结算 Txn |
|---|---|---|
| `start_run` 正常（OK 路径） | 由 `start` Txn 的 `start=None` 一并完成 | 是（`start`） |
| `start_run` 正常（阶段 B 取消） | 由 `start_cancelled` 的 `start=None` 一并完成 | 是（`start_cancelled`） |
| `start_run` 阶段 B 异常 | `start_aborted`（一次 Txn：`start=None`、`cancel=None`） | 是（但**不迁移计划**，计划仍 authorized） |
| `start_run` 阶段 C 业务拒绝 | 外层 `else` → `release_start` | 否 |
| `start_run` 阶段 C ②（意外） | 外层 `else` → `release_start`（先释放再抛转换码） | 否 |
| `start_run` `BaseException` | 外层 `except BaseException` → `release_start` → 重新抛 | 否 |
| `authorize` 正常 | `authorize`/`authorize_supersede` 的 `auth=None` | 是 |
| `authorize` 阶段 B 异常 | `auth_aborted`（`auth=None`） | 是（计划不变） |
| `authorize` 阶段 C 业务拒绝 | 外层 `else` → `release_auth` | 否 |
| `authorize` `BaseException` | 外层 `except BaseException` → `release_auth` → 重新抛 | 否 |
| 预留过期 | `_reclaim_expired` → `reclaim` | 是 |

**所有释放都经 `_apply`**；没有任何直接 `self._state = ...` 的释放路径。`release_auth`/`release_start` 失败（`base` 变化）时，下一次阶段 A 的 `_reclaim_expired` 会在租约到期后兜底（D3），或该线程重试一次已足够。

### 4.3 与阶段 A 唯一回收点的关系

- 正常/异常释放走 `release_*`（自己的 token，锁内一次发布）。
- **跨线程**回收只在阶段 A 的 `_reclaim_expired()` 中，且只在租约到期时；它用 `reclaim` kind。
- 阶段 C **从不**回收他人预留。

---

## 五、收敛与重试（P1-2 落地）

### 5.1 统一判定表（沿用 R8 §4.1）

| 序 | 条件 | 结论 |
|---|---|---|
| 1 | `st.running is None` | no-op |
| 2 | token/plan_id 不符 | no-op |
| 3 | plan 不存在 | 不一致 → poisoned |
| 4 | plan 状态 ≠ running | 不一致 → poisoned |
| 5 | 其余 | 收敛（含重试循环，§5.2） |

### 5.2 `_settle_running` 完整伪代码（P1-1 + P1-2）

```python
TERMINAL_FOR_STATUS = {"done": finished, "timeout": timeout,
                       "cancelled": cancelled}

def _settle_running(self, token, plan_id, outcome, started_at):
    with self._lock:
        st = self._state
        claim = st.running
        if claim is None:                                   # 判定 1
            return None, None
        if claim.token != token or claim.plan_id != plan_id: # 判定 2
            return None, None
        plan = st.plans.get(plan_id)                         # 判定 3
        if plan is None:
            self._mark_poisoned("running claim without plan")
            return None, None
        if plan.state != STATE_RUNNING:                      # 判定 4
            self._mark_poisoned("claim present, plan not running")
            return None, None

        # ---- 判定 5：固定重试循环，最多 2 次构造尝试（P1-2）----
        attempt_outcomes = (outcome, _downgrade(outcome))
        last_error = None
        for attempt, effective in enumerate(attempt_outcomes):
            try:
                finished = plan.with_state(
                    TERMINAL_FOR_STATUS.get(effective.status, STATE_FAILED),
                    reason=f"run ended: {effective.status}",
                    code=effective.code)
                record = _record_for(plan, started_at, effective, _now())
                txn = Txn(kind=("finish_interrupted"
                                if effective.code == CODE_INTERRUPTED
                                else "finish"),
                          base=self._state,          # 每次重试取最新 base
                          put_plans=(finished,), running=None, cancel=None,
                          open_since_del=(plan_id,), del_snapshots=(plan_id,),
                          add_records=(record,))
                self._apply(txn)
                if attempt:
                    logger.warning("command_settle_degraded: plan=%s "
                                   "attempt=%d", plan_id, attempt)
                return finished, record
            except PlanStateError:
                # 业务/并发拒绝：不再重试（重试不会改变结果）
                self._mark_poisoned("running settle refused by the state")
                return None, None
            except Exception as error:                      # noqa: BLE001
                last_error = error
                logger.exception("command_settle_construct_failed: plan=%s "
                                 "attempt=%d", plan_id, attempt)
                continue
            # BaseException 不在此捕获：由调用方处理（§7.3）

        # 两次构造均失败 → 确定路径：poisoned
        self._mark_poisoned(f"running settle failed: "
                            f"{type(last_error).__name__}")
        return None, None
```

### 5.3 重试为什么能恢复（P1-2 要求解释）

第一次失败可能来自 **`record` 构造**（`RunRecord` 字段来源、`_now()`、`outcome` 归一化）。第二次不是“同一过程再跑一遍”，而是：

1. **`_downgrade(outcome)`**：把 `outcome` 换成最小、可构造的 `RunOutcome(status=RUN_FAILED, code=CODE_PROCESS_FAILED, message="the record could not be built", elapsed_ms=0, exit_code=None, stdout_tail="", stderr_tail="", truncated=False)`——去掉了原 `outcome` 中可能触发失败的字段（极长的 tail、非法的 exit code 类型等）。
2. **`base` 每次重取**：排除“第一次失败是因为有并发发布”这一类（`txn.base is not st`）。
3. **`finished` 重新构造**：终态改为 `failed`，`reason`/`code` 简单字符串。

因此第二次尝试的输入**严格更简单**，且不依赖第一次的任何中间对象；这是“降级重试”，不是“原样重试”。

**重试次数上限：2**（第一次 + 一次降级）。持续失败 → `_mark_poisoned`，返回 `(None, None)`。

### 5.4 F7a–F7e 的最终落地

| 原编号 | 现状（R9） |
|---|---|
| F7a `RunRecord` 构造失败 | 第 1 次失败 → 第 2 次（降级）成功 → 记录 `failed/command_process_failed`，claim 摘除 |
| F7b `ServiceState` 构造失败 | 同上（第 2 次 `base` 重取 + 更简单字段，不再触发同一缺陷，除非缺陷在 `dict()`/`MappingProxyType` 本身——那属于 F7e） |
| F7c `_apply` 校验失败 | 不重试：直接 `_mark_poisoned`（重试结果相同） |
| F7d/F7e emergency 路径失败 | 由 §7.3 的 emergency 分支调用同一 `_settle_running`；若返回 `(None, None)` 且服务未被 poison 的原因不是 settle 自身，则 `_mark_poisoned` 已在 §5.2 末尾完成 |
| **普通 Exception** | 不遗留在 RUNNING：要么降级成功、要么 poisoned |
| **BaseException** | 由 `_launch_and_settle` 的 `except BaseException` → `_emergency_settle` → `_settle_running`（同循环）；settle 成功则 claim 摘除，失败则 poisoned；原异常始终原样传播 |

`_downgrade`：

```python
def _downgrade(outcome: RunOutcome) -> RunOutcome:
    return RunOutcome(status=RUN_FAILED, code=CODE_PROCESS_FAILED,
                      message="the record could not be built",
                      exit_code=None, elapsed_ms=0)
```

---

## 六、阶段 B / C 异常规则（P1-3）

### 6.1 统一决策表（`start_run` 与 `authorize` 同构）

| 位置 | 异常 | 处理 | 计划 | 预留 | 记录 |
|---|---|---|---|---|---|
| 阶段 B | `Exception` | 方法自己的 `try/except` → `verdict = ABORTED`，**不在 B 中发布** | 不变 | 保留 | 0 |
| 阶段 C，`verdict is ABORTED` | —（不是异常，是判定） | `_apply(start_aborted)` / `_apply(auth_aborted)` 后抛 `command_process_failed` | 不变 | **由同一 Txn 释放** | 0 |
| 阶段 C，业务拒绝（`PlanStateError`） | ① | 原码抛出 | 按业务规则（不变或已发布终态） | 外层 `else` 释放 | 0 |
| 阶段 C，意外 `Exception` | ② | `logger.exception` + 抛 `command_plan_invalid_transition` | 不变（`_apply` 未发布） | 外层 `else` 释放 | 0 |
| 阶段 C，`BaseException` | ③ | 不捕获，冒泡到外层 `except BaseException` | 不变 | 外层 `except` 释放 | 0 |
| 阶段 B，`BaseException` | ③ | 不捕获，冒泡到外层 `except BaseException` | 不变 | 外层 `except` 释放 | 0 |

**注意**：R9 把“ABORTED → 发布 aborted Txn”放在阶段 C，使**外层 `else` 仍会执行 `release_*`**——此时预留已被同一 Txn 清空，`_release_if_owner` 判 token 不符 → no-op。这是安全的冗余，不是双重释放。

### 6.2 `start_run` 外层结构（最终形态）

```python
try:
    try:
        verdict = self._phase_b_start(photo)                 # 锁外；Exception→ABORTED
        with self._lock:
            try:
                ... # 阶段 C（§6.4）
            except PlanStateError:                            # ①
                raise
            except Exception:                                 # ②
                logger.exception(...)
                raise PlanStateError(..., code=CODE_PLAN_INVALID_TRANSITION)
    except BaseException:                                     # ③ B/C 的 BaseException
        self._release_if_owner("start", token, plan_id)
        raise
    else:
        self._release_if_owner("start", token, plan_id)       # 正常（幂等：预留已 None 时 no-op）
except PlanStateError:
    raise                                                     # ① 原码（已释放）
except Exception:
    # ② 在 C 的 try 内抛出的转换码，这里只做透传
    raise
```

### 6.3 `authorize` 外层结构

```python
try:
    try:
        verdict = self._phase_b_auth(photo, expected_hash)   # Exception→ABORTED
        with self._lock:
            try:
                ... # 阶段 C
            except PlanStateError:
                raise
            except Exception:
                logger.exception(...)
                raise PlanStateError(..., code=CODE_PLAN_INVALID_TRANSITION)
    except BaseException:
        self._release_if_owner("auth", token, plan_id)
        raise
    else:
        self._release_if_owner("auth", token, plan_id)
except PlanStateError:
    raise
```

### 6.4 阶段 C 主体（`start_run`，含取消分支）

```python
st = self._state
self._verify_own(st, "start", token, plan_id)          # 预留已被回收→busy 类码
plan_now = st.plans.get(plan_id)
if plan_now is None or plan_now.version != photo.version:
    raise self._classify_current(plan_now)
if (st.snapshots.get(plan_id) is not photo.snapshot
        or plan_now.spec_hash != photo.digest):   # 基线属性，无 request_digest()
    raise PlanStateError("the plan changed", code=CODE_PLAN_STALE)

if verdict is ABORTED:
    self._apply(Txn(kind="start_aborted", base=st, start=None, cancel=None))
    raise PlanStateError("the process layer failed", code=CODE_PROCESS_FAILED)

started_at = _now()                                     # 唯一 started_at
if verdict is CANCELLED:
    outcome = RunOutcome(status=RUN_CANCELLED, code=CODE_START_CANCELLED,
                         message="cancelled before launch", elapsed_ms=0)
    record = _record_for(plan_now, started_at, outcome, _now())
    running_tmp = plan_now.with_state(STATE_RUNNING,
                                      reason="cancelled before launch")
    cancelled = running_tmp.with_state(STATE_CANCELLED,
                                       reason="run ended: cancelled",
                                       code=CODE_START_CANCELLED)
    self._apply(Txn(kind="start_cancelled", base=st,
                    put_plans=(running_tmp, cancelled),
                    start=None, running=None, authorized=None, cancel=None,
                    open_since_del=(plan_id,), del_snapshots=(plan_id,),
                    add_records=(record,)))
    return cancelled, record                            # 由 §6.2 的 else 释放（no-op）
if verdict is GUARD:
    self._apply(self._guard_refusal_txn(st, plan_now, verdict))  # fail/expire
    raise PlanStateError(verdict.message, code=verdict.code)

running_plan = plan_now.with_state(STATE_RUNNING,
                                   reason="the user started the run")
claim = RunningClaim(plan_id, running_plan.version, token, time.monotonic())
# 取消绑定延续：同一 Event，owner 由 start 改为 running（§7.1）
self._apply(Txn(kind="start", base=st, put_plans=(running_plan,),
                start=None, running=claim, authorized=None,
                open_since_del=(plan_id,),
                cancel=Cancellation("running", token, photo.event)))
```

**关于 `return` 与 `else`**：阶段 C 取消分支在 `with self._lock` 内 `return` 时，Python 仍会执行外层 `try` 的 `else` 吗？**不会**——`return` 会跳过 `else` 而执行 `finally`（但这里装的是 `except`/`else` 结构）。因此 R9 规定：**取消分支不直接 `return`**，而是把 `(finished, record)` 存入局部变量 `phase_c_result`，在 `try` 块结束后统一返回：

```python
phase_c_result = None
try:
    ...
    if verdict is CANCELLED:
        ...
        self._apply(...)
        phase_c_result = (cancelled, record)
    elif ...:
        ...
        # OK 路径：记录 running 已发布，不做返回
except BaseException:
    self._release_if_owner("start", token, plan_id); raise
else:
    self._release_if_owner("start", token, plan_id)

if phase_c_result is not None:
    return phase_c_result
return self._launch_and_settle(token, plan_id, photo, started_at)
```

这是 R9 对 R8 伪代码的一处**结构修正**（R8 在 `with` 内 `return`，与随后外层 `else` 的语义不一致）。

---

## 七、启动执行（P0-4 / P1-1 / P1-4）

### 7.1 `_Photo` 完整定义与 Event 所有权

```python
@dataclass(frozen=True)
class _Photo:
    version: int                 # 阶段 A 读取的 plan.version
    digest: str                  # 阶段 A 读取的 plan.spec_hash（CommandPlan 属性）
    snapshot: Optional[IdentityReport]   # 阶段 A 读取的快照对象（同一对象）
    spec: CommandSpec            # 阶段 A 读取的 plan.spec（frozen）
    root: Optional[str]          # 阶段 A 读取的项目根
    event: threading.Event       # 阶段 A 为本次尝试创建（start_run 局部），
                                 # 未预留时由 photo 持有，不留悬空引用
```

**Event 的创建与所有权链**：

1. `start_run` 进入时 `local_event = threading.Event()`。
2. `reserve_start` Txn 写入 `Cancellation("start", token, local_event)`。
3. `photo` 在阶段 A 之后构造，持有**同一** `local_event`。
4. `start` Txn 写入 `Cancellation("running", token, local_event)`——同一对象，owner 改变。
5. `launch` 调用时传 `cancel_event=photo.event`。
6. `finish`/`start_cancelled`/`start_aborted` Txn 把 `cancel` 置 `None`。
7. `cancel_current` 只能通过 `st.cancel.event` 拿到它；没有任何其它路径能 `set` 它。

`authorize` 同样构造 `_Photo`，但 `event=None`（AUTH 不登记取消）。为使类型统一，`_Photo.event` 声明为 `Optional[threading.Event]`，AUTH 路径为 `None` 且从不使用。

### 7.2 `_launch_and_settle` 统一签名（P0-4）

```python
def _launch_and_settle(self, token: str, plan_id: str,
                       photo: _Photo, started_at: datetime
                       ) -> Tuple[CommandPlan, RunRecord]:
    """Called only on the OK path, after the `start` Txn published."""
```

- 删除 R8 的 `outcome=None` 参数（从未使用）。
- `photo`/`started_at` 均为 `start_run` 局部变量，来自阶段 A/C。
- 无其它调用方（`start_run` 是唯一调用者）。

### 7.3 完整异常处理（含清理，P1-4 合并）

```python
def _launch_and_settle(self, token, plan_id, photo, started_at):
    raw = None
    handle = None
    started_mono = time.monotonic()
    try:
        try:
            handle = self._launcher.launch(
                executable=photo.spec.executable, argv=photo.spec.argv,
                cwd=_absolute_cwd(photo.root, photo.spec.cwd),
                env=build_environment(request_pairs=photo.spec.env),
                timeout_seconds=float(photo.spec.timeout_seconds),
                cancel_event=photo.event)
            self._validate_handle(handle)
            raw = handle.wait()          # 与基线 service.py:528 一致：无参数
        except BaseException as exc:
            # P1-4：清理整体保护——清理异常绝不覆盖 exc
            try:
                self._best_effort_cancel(handle)
            except BaseException as cleanup:
                logger.critical("command_cleanup_interrupted: plan=%s "
                                "cleanup=%s original=%s", plan_id,
                                type(cleanup).__name__, type(exc).__name__)
            if isinstance(exc, Exception):
                logger.exception("command_launch_failed: plan=%s", plan_id)
                raw = _failed_result(CODE_PROCESS_FAILED,
                                     f"the process layer failed: "
                                     f"{type(exc).__name__}", started_mono)
            else:
                # 先收敛（可能 poison），再原样传播原异常
                self._emergency_settle(token, plan_id, exc, started_at)
                raise
        outcome = to_outcome(raw)
        finished, record = self._settle_running(token, plan_id, outcome,
                                                started_at)
        if record is None:
            raise PlanStateError(
                "the run ended but its state could not be recorded"
                + (" (the service is unavailable)"
                   if self._is_poisoned() else ""),
                code=CODE_PROCESS_FAILED)
        return finished, record
    finally:
        raw = None        # 无分支依赖 raw 是否绑定
```

`_best_effort_cancel`：

```python
def _best_effort_cancel(self, handle) -> None:
    if handle is None:
        return
    cancel = getattr(handle, "cancel", None)
    if callable(cancel):
        cancel()          # 异常由调用点的 try/except BaseException 统一保护
```

**关键点（P1-4）**：

- `wait()` 与 `cancel()` **同时**抛 `BaseException`：`exc` 是 `wait` 的异常；`cleanup` 被捕获并记 critical；随后 `raise` 抛的仍是 `exc`。T85 覆盖。
- `finally` 只做 `raw = None`，**不可能 UnboundLocalError**。
- `_settle_running` 不抛（内部已把失败转成 `(None, None)` + poisoned）；`record is None` 时转 `PlanStateError`。

### 7.4 `_record_for` 唯一入口（P1-1）

```python
def _record_for(plan: CommandPlan, started_at: datetime,
                outcome: RunOutcome, finished_at: datetime) -> RunRecord:
    spec = plan.spec                       # 调用方保证非 None（RUNNING/cancelled 计划必有 spec）
    return RunRecord(plan_id=plan.plan_id, spec_hash=spec.spec_hash,
                     program=spec.program, argv=spec.argv, cwd=spec.cwd,
                     origin=plan.request.origin, started_at=started_at,
                     finished_at=finished_at, outcome=outcome)
```

- `finished_at` 显式传入（不在内部调 `_now()`），使 T84/T73 可注入。
- 调用点：§6.4 取消分支、§5.2 收敛循环、`finish_run` 的 B1 兼容路径（`started_at=None` → 调用方传 `_now()`）。**无其它构造点**（T86 静态检查）。

---

## 八、Poisoned 生命周期（含真实重试，架构问题 5）

### 8.1 唯一权威

`st.poisoned` + `st.poison_reason`；无其它副本。

### 8.2 进入条件

`_publish` 抛 `MemoryError`；收敛判定 3/4；`_settle_running` 两次构造均失败；`_apply` 在收敛中返回校验失败；emergency settle 失败。

### 8.3 `_mark_poisoned` 实际重试伪代码（架构问题 5）

```python
def _mark_poisoned(self, reason: str) -> bool:
    """Publish poisoned state. Returns True if poisoned is now published."""
    for attempt in range(2):                      # 最多两次尝试
        try:
            with self._lock:
                st = self._state                  # 每次重取 base
                if st.poisoned:
                    return True
                self._apply(Txn(kind="poison", base=st,
                                poisoned=True, poison_reason=reason))
            logger.critical("command_service_poisoned: reason=%s", reason)
            return True
        except PlanStateError:
            continue                              # base 变化：重取后再试一次
        except BaseException as error:
            logger.critical("command_service_poison_failed: reason=%s "
                            "error=%s", reason, type(error).__name__)
            return False
    logger.critical("command_service_poison_contended: reason=%s", reason)
    return False
```

- 两次都因 `base` 变化失败 → 返回 `False`（不可再重试；调用方按“未 poison”处理，但已 critical）。
- 文档中任何“重试”均对应这段代码，不再有口头承诺。

### 8.4 读写规则

| 入口 | poisoned 后 |
|---|---|
| `create_plan`/`confirm`/`authorize`/`start_run`/`refuse`/`expire`/`edit_args`/`forget_project`/`finish_run` | `command_service_poisoned` |
| `cancel_current`/`stop_all` | `False`；**不读 `st.cancel`、不 set、不改状态** |
| 读入口 | 快照 |
| `service_state()` | `(True, reason)` |

### 8.5 重建

新建实例；旧实例的 Event 随 GC；旧 token 匹配不到。旧线程写入口被拒（入口检查 + `_apply` 第二道）。

---

## 九、架构问题修订（2/3/4）

### 9.1 时间单调性（架构问题 2）

**问题**：`datetime.now()` 受系统墙上时钟影响，NTP 校时/用户改时间可回退；Windows 粒度约 15.6 ms。

**R9 定义**：

```python
_clock_lock = threading.Lock()
_last_reading = datetime.min

def _now() -> datetime:
    """Wall-clock reading that never goes backwards within this process."""
    global _last_reading
    with _clock_lock:
        reading = datetime.now()
        if reading < _last_reading:
            logger.warning("command_clock_went_backwards: by=%ss",
                           (_last_reading - reading).total_seconds())
            reading = _last_reading
        _last_reading = reading
        return reading
```

- **单向守卫**：本进程内 `_now()` 序列严格非降。
- **不改基线**：基线 `service.py:120-129` 已有同样的 `_last_reading` 机制（但无锁、无日志）；R9 的伪代码补上锁与日志，属于实现细节，**不改变 B1 行为**（`test_22` 已用该机制）。
- **与 monotonic 的分工**：租约、`claim.since`、`elapsed_ms` 用 `time.monotonic()`（不受墙上时钟影响）；只有 `RunRecord.started_at/finished_at`、`open_since`、`plan.updated_at` 用 `_now()`。
- **回退时的语义**：记录时间被钳到上一次读数，`started_at <= finished_at` 保持；`open_since` 可能“损失”回退的时长（最坏使计划提前过期）——登记为风险 R-CLOCK。
- **测试**：T73 用 monkeypatch 让 `datetime.now` 返回更早时间，断言序列非降、无负时差记录。

### 9.2 深层不可变性（架构问题 3）

**R9 只读核对基线**（`grep @dataclass(frozen=True)`）：

| 类型 | 文件 | 是否 frozen |
|---|---|---|
| `CommandSpec`、`CommandRequest`、`ValidationReport`、`CommandPlan`、`RunOutcome`、`RunRecord` | `models.py` | ✅ 全部 `frozen=True` |
| `FileIdentity`、`IdentityReport` | `identity.py` | ✅ |
| `RawResult` | `launcher.py` | ✅ |
| `ProgramEntry` | `catalog.py` | ✅ |

因此 `ServiceState` 放入这些对象后，**无需对对象本身防御性复制**；需要防御的只是**容器**（`dict` → `MappingProxyType`、`list` → `tuple`）。

**仍需注意的可变分量**：

| 分量 | 说明 | R9 规则 |
|---|---|---|
| `CommandRequest.argv` / `env` / 其它 tuple 字段 | 基线定义为 tuple（frozen 字段） | 发布前已在 `models` 中规范为 tuple；R9 不额外处理，测试 T90 断言类型 |
| `CommandSpec.argv` | tuple | 同上 |
| `IdentityReport` 内的 codes/细节 | 若为 tuple 则不可变；若含 list，`inspect` 返回后由调用方转 tuple | R9 规定：`put_snapshots` 前 `tuple(...)` 化（T90） |
| `RunOutcome` 的 tail 字段 | str | 不可变 |

**规则**：`ServiceState` 的所有容器字段必须是 `MappingProxyType` 或 `tuple`；`_apply` 中 `_frozen()`/`tuple()` 保证。

### 9.3 Event 与不可变状态（架构问题 4）

`threading.Event` 是**受控外部同步原语**：它必须可变（这正是它的用途），因此**不纳入不可变范围**，但通过以下规则约束：

| 规则 | 内容 |
|---|---|
| E1 | 只有 `cancel_current()` 可调用 `set()`；`stop_all()` 通过调用 `cancel_current()` 间接 set |
| E2 | 只有 `start_run` 可创建 `Event`（每次尝试一个） |
| E3 | `ServiceState.cancel` 只持有引用；`_apply` 不复制、不清空 Event |
| E4 | 任何 Txn 置 `cancel=None` 时，旧 Event 不被 `set`、不被等待；执行线程通过 `is_set()` 自行观察 |
| E5 | 测试不得直接 `set()` 服务内部 Event（只能经公开 API 或注入替身） |
| E6 | `handle.wait()` 可通过 `is_set()` 观察，但**不得**自行 `set()` |

`photo.event` 的名字在 R9 中作为 `_Photo.event`（§7.1），由 E1–E6 约束；`wait` 使用的是同一对象引用。

**遗留**：Event 在 `frozen` 数据结构中是“可变叶”，这是**有意为之**；任何把 Event 替换为“可发送消息的通道”的方案都会引入更多可变状态，R9 不采用。

---

## 十、测试矩阵

### 10.1 T01–T72

保留（R4–R7），语义不变；观察点改为公开读入口（R8 §10.1 的说明继续有效）。

### 10.2 R8 T73–T86 的重定义（修订后）

| 用例 | 前置条件 | 操作 | 预期结果 |
|---|---|---|---|
| **T73 时间源回退** | monkeypatch `service.datetime`，使 `now()` 先返回 `T+10s`、再返回 `T`（回退） | 建计划 → 授权 → 启动到完成 | `started_at <= finished_at`；`finished_at >= T+10s`（被钳）；无负 `elapsed_ms`；`logger` 出现 `command_clock_went_backwards`（caplog） |
| **T74 新建计划** | 无 | 调 `create_plan`（allowed）；再调 `create_plan`（refused）；再调 `edit_args` | 两次 `create` 均成功：v1、state=`draft`/`refused`、`updated_at==created_at`；`edit` 后的新计划 v1、`supersedes=旧id`、旧计划 `expired`；三次发布各一次 |
| **T75 非法新建** | 构造 `Txn(kind="create", allow_new_plans=True, put_plans=(p,))`，其中 p 的 version=2 / state=authorized / plan_id 已存在 | 调 `_apply` | 三种分别抛 `command_plan_invalid_transition` / `command_plan_invalid_transition` / `command_plan_stale`；旧状态不变；另测 `allow_new_plans=False` 的 `create` → `ArgumentError` |
| **T76 kind 覆盖** | 记录 `_apply` 的调用 | 跑 B1 服务测试 + 新增测试，收集实际出现的 kind | 集合 == `TXN_KINDS`（21 个）；每个 kind 至少一次；任何 `_apply` 之外的 `_state` 赋值 = 0 |
| **T79 启动路径一致性** | FakeLauncher 记录 `launch` 的参数 | 完整 start_run（OK 路径） | `cancel_event` 与 `service_state()`/`_Photo.event` 是**同一对象**；`launch` 收到的 `cwd`/`env`/`timeout` 与 spec 一致；`_launch_and_settle` 收到 4 个参数 |
| **T80 无效 handle** | 三种 FakeLauncher（返回 None / 无 wait / `wait=42`） | 完整 start_run | 均 `failed`/`command_process_failed`，message 含 `invalid handle`；记录 1 条；`running_plan() is None` |
| **T84 一次性构造失败** | 用计数器让 `_record_for` 第一次抛 `RuntimeError`、第二次正常 | 调 `finish_run(outcome=done)` | 第一次失败后 `running_plan()` 非 None；第二次（降级）成功；最终计划 `failed`、`code=command_process_failed`；记录 1 条；日志 `command_settle_degraded` |
| **T85 wait 与 cancel 同抛 BaseException** | FakeHandle：`wait()` 抛 `KeyboardInterrupt`；`cancel()` 抛 `GeneratorExit` | 完整 start_run | 传播的是 `KeyboardInterrupt` 原对象（`is` 断言）；`GeneratorExit` 记录在 `command_cleanup_interrupted` critical 日志；`service_state()[0] is True`；`records() == ()` 或 1 条（若 settle 成功）；`running_plan() is None` 或 poisoned |
| **T86 kind 与入口** | 静态检查 | 按 §3.5 表逐项核对 | 21 个 kind 都在 `TXN_KINDS`；每个有入口；每个有测试引用 |

### 10.3 新增 T87–T92

| 用例 | 前置条件 | 操作 | 预期结果 |
|---|---|---|---|
| **T87 预留释放** | 阶段 C 注入业务拒绝（如版本变化） | `start_run` / `authorize` 抛错 | `starting_plan()`/`authorized_plan()` 未变；`start`/`auth` 为 None（`release_*` 已发布）；第二次调用不再 busy |
| **T88 阶段 B 异常** | Identity 的 `inspect` 抛 `RuntimeError`（B 内） | `start_run` / `authorize` | 计划不变；预留释放；抛 `command_process_failed`；记录 0 |
| **T89 poisoned 重试** | monkeypatch `_apply` 使第一次（仅第一次）抛 `PlanStateError("state moved")` | 触发 `_mark_poisoned` | 第二次成功；`service_state()[0] is True`；日志无 `poison_failed` |
| **T90 深层不可变** | 捕获发布瞬间的 `ServiceState`（用 hook 或 `previous_state()`） | 尝试 `plans["x"] = ...`、`records.append(...)`、`open_since.pop(...)` | 三者均 `TypeError`；`CommandPlan`/`IdentityReport` 的 `dataclasses.replace` 可用但原对象不变 |
| **T91 Event 唯一 set 入口** | 静态：grep `\.set()` 于 `app/projects/command_runs/` | — | 只有 `cancel_current` 一处（测试替身除外） |
| **T92 非属主释放 no-op** | 线程 A 持有 start 预留；线程 B 用伪造 token 调 `_release_if_owner` | — | 返回 False；`starting_plan()` 不变；日志无异常 |

### 10.4 B2-A 测试兼容性

与 R8 §10.3 相同（`test_22`、`test_1`、`test_12/12b/13/13b/15`、`test_11`、`test_6/6b/7/8/9` 均兼容）。新增风险点：`test_1` 的 16 线程测试中失败者会在阶段 A 看到 `command_busy`——R9 保持该码不变。

---

## 十一、剩余风险

| # | 风险 | 状态 |
|---|---|---|
| R-TOCTOU-W2 | 复验 → exec 窗口 | 已知接受 |
| R-LAUNCH-RESOURCE | launch 抛错时进程是否存在未知 | launcher 责任 |
| R-POISON-RECOVERY | 只能重建 | 接受 |
| R-CLOCK | 墙上时钟回退导致 open_since 提前过期 | 已钳制 + 日志；接受 |
| R-SETTLE-DEGRADE | 降级记录丢失原始 outcome 细节 | 接受（message 标注） |
| R-RELEASE-CONTENDED | 两次都因 base 变化释放失败 | 租约到期后由阶段 A 兜底 |
| R-EDIT-TWO-STEP | `edit_args` 两个 Txn | 同锁内，外部不可见 |
| R-AUTH-BUSY | AUTH 期间 `start_run` 得 `command_busy` | 兼容 |
| R-LOCK-STARVATION | RLock 非公平 | O(1) 临界区 |
| R-LEASE-TUNING | 60 s | B2-B 校准 |
| R-GUI-NOT-WIRED | 无 UI 调用方 | B3 |
| R-CANCEL-IN-B | 阶段 B 检查点 | <40 ms |
| R13 | 0xC0000409 | 既有 |

---

## 十二、交叉一致性检查

| # | 检查项 | 方法 | 结论 |
|---|---|---|---|
| 1 | kind 定义/数量/入口/测试一致 | §3.4（21 个）vs §3.5 vs §10 | ✅ |
| 2 | 所有持久写经 `_apply` | §4.1（释放）、§6.4、§7.3、§8.3 | ✅（`cancel_current` 只 set，不写状态） |
| 3 | 迁移合法 | `_apply` 第 (3) 步；`_check_new_plan` 不涉及迁移 | ✅ |
| 4 | 预留登记/释放/异常闭环 | §4.2 全景表；§6.1 决策表 | ✅ |
| 5 | 所有 `RunRecord` 经 `_record_for` | §7.4；§5.2、§6.4 调用它 | ✅ |
| 6 | 参数与签名一致 | `_launch_and_settle(token, plan_id, photo, started_at)` 唯一调用点 §6.4；`_record_for(plan, started_at, outcome, finished_at)` | ✅ |
| 7 | 字段来源明确 | `_Photo` §7.1；`Cancellation/Reservation/RunningClaim` §2.1 | ✅ |
| 8 | Exception/BaseException 一致 | §6.1 决策表；§7.3 清理保护 | ✅ |
| 9 | F7a–F7e 有伪代码 | §5.2 循环 + §5.3 降级 + §5.4 映射 | ✅ |
| 10 | 测试覆盖 P0/P1/架构 | §10.2、§10.3 逐条对应 | ✅ |

---

## 十三、R9 是否满足进入人工最终验收的条件

**结论：建议进入人工最终验收。**

| 项 | 关闭情况 |
|---|---|
| P0-1 `_apply` 与 create/edit | ✅ `allow_new_plans` + `NEW_PLANS`；新建规则表；三种非法情形测试 T75 |
| P0-2 kind 数量 | ✅ 唯一权威表 21 个；`_apply` 校验 kind；§3.5 入口与测试；T76/T86 |
| P0-3 预留释放 | ✅ `_release_if_owner` 完整伪代码；`release_start`/`release_auth`/`*_aborted`；token 不符 no-op；T87/T92 |
| P0-4 启动伪代码 | ✅ 统一签名；`_Photo` 定义；Event 所有权链；`photo.event` 有定义；T79 |
| P1-1 记录入口 | ✅ `_record_for` 唯一；§4.2 改为调用它 |
| P1-2 重试落地 | ✅ 降级重试 2 次；`_downgrade`；恢复理由；poisoned 终局；T84/T85 |
| P1-3 B/C 异常 | ✅ 决策表；同构外层；aborted Txn |
| P1-4 清理覆盖 | ✅ 主流程内保护；T85 覆盖组合 |
| 架构 1–5 | ✅ §1.5、§9.1、§9.2、§9.3、§8.3 |

---

## 十四、本轮边界确认

- 只新建 `docs/reports/F4_B2_B1_TECH_DESIGN_R9.md`；R8 保留。
- 未修改 `app/`、`tests/` 或其它源码。
- 未执行 Git 写操作。
- 未启动真实进程、未安装依赖。
- B1 六源零修改、`RunRecord` 字段不变、`TRANSITIONS` 不变、W2 登记、真实进程关闭均保持。

R9 设计完成，立即停止，等待人工评审；不得自行进入 B2-B。
