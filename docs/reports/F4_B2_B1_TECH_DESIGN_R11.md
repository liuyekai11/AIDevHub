# F4-B2-B1 技术设计 R11：锁与身份验证架构优化（R10 独立评审定点修订）

- 日期：2026-11-19
- 依据：R8、R9、R10 + R10 独立评审（4 个未关闭 P0、4 个 P1、若干一致性问题）
- 代码基线（只读）：`app/projects/command_runs/`（service.py、models.py、identity.py、launcher.py、runner.py、catalog.py）
- 性质：**定点修订**。保留 R10 的三阶段架构、Txn 体系、21 个 kind、计划迁移、预留所有权、降级重试。
- 边界：只新建本文件；不改代码/测试、不执行 Git 写操作、不启动真实进程、不安装依赖、不进入 B2-B；R8/R9/R10 原件保留。

---

## 〇、R10 → R11 修改点对照表

| # | 评审项 | R10 的缺陷 | R11 修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** Fence 屏障 | `_apply` 只看 `st.poisoned`；Fence 只在公开入口检查；`_settle_running` 等内部路径可在 Fence 生效后发布 `finish` | **`_apply` 成为唯一最终写入屏障**：统一 `_gate(txn.kind)` 检查（Fence → poisoned，`poison` 唯一例外）；给出锁获取顺序 `_fence.lock` → `self._lock`（单向，无环）；证明检查与发布在同一 `self._lock` 临界区 | §3.3、§8.1–§8.4 |
| 2 | **P0-2** Event 前置检查 | `_require_start_event(photo)` 在 `try` 外，失败不收敛 RUNNING | 移入主 `try`（阶段 ⓪）；同样走 ⑦ 的 emergency；AUTH 不调用 | §7.2、§7.3 |
| 3 | **P0-3** cancel 线性化 | 锁内取 Event、锁外 `set()`；“旧 Event 不会再被 set”是错的 | 采纳**方案 A**：`set()` 移入 `self._lock`；核实 `Event.set` 不执行外部回调；旧 Event 在 finish 后**仍可能被 set**（如实承认），并定义其无害性与返回值契约 | §8.5 |
| 4 | **P1-1** B/C 决策表 | 把 C 阶段拒绝列为“外层 else 执行”，与真实嵌套不符 | 给出真实嵌套代码、逐异常去向表、`else` 可达条件、释放自身异常规则、ABORTED 幂等规则 | §6.1–§6.4 |
| 5 | **P1-2** T84 分层 | A/B 都是 `finish_run`，未分层 | A：直接调 `_settle_running`；B：经公开 `finish_run`，核对 `started_at` 回填与入口校验 | §10.2 |
| 6 | **P1-3** T96 错误码 | 代码 `POISONED if is_poisoned else PROCESS_FAILED`，T96 预期写 `command_process_failed` | 规则化：fence/poisoned → `command_service_poisoned`；仅“无 fence、无 poison”才 `command_process_failed`；T96/T102/T104 同步 | §5.1、§5.4、§10 |
| 7 | **P1-4** `RunningClaim` | §2 未给完整定义 | 给出完整 dataclass（字段/顺序/类型/默认/非 None 规则/构造入口/兼容性） | §2.1 |
| 8 | 一致 1 `_require_not_poisoned_silent` | 未定义 | 给出两函数定义与共享底层 `_gate_writable()` | §8.4 |
| 9 | 一致 2 edit/supersedes | “同一 Txn 内已 expired”表述错误 | 明确是**前一个 Txn** 已发布 expired；规定 supersede 唯一性（每个旧计划最多被一个未删除的新计划 supersede）；一个 Txn 至多一个新计划 | §3.4、§3.6 |
| 10 | 测试 | — | 修订 T84-A/B、T96；新增 T102–T110 | §10 |

---

## 一、总体结构（保留）

三阶段：A（锁内 O(1)）→ B（锁外 I/O）→ C（锁内 O(1)）→ 锁外 launch/wait → 结算。不可变 `ServiceState`、单次引用发布、统一 `Txn`、21 个 kind、预留与 token 所有权、阶段 A 唯一跨线程回收点、B1 六源零修改、`RunRecord` 字段不变、`TRANSITIONS` 不变、W2 已知接受风险、真实进程关闭——全部保留。

---

## 二、`ServiceState` 与内部 dataclass（P1-4）

### 2.1 `RunningClaim` 完整定义（P1-4）

```python
@dataclass(frozen=True)
class RunningClaim:
    """Who owns the single run slot, and when its attempt began.

    Constructed ONLY in ``_phase_c_start`` (the ``start`` Txn). Never
    reconstructed elsewhere; ``started_at`` is the one reading taken at
    the top of Phase C prep (R8 P0-1 rule) and is the value every record
    of that attempt uses as ``started_at``.
    """

    plan_id: str            # 1  non-empty str
    plan_version: int       # 2  int ≥ 1 == running plan.version
    token: str              # 3  non-empty str (START reservation token)
    since: float            # 4  time.monotonic() of the start Txn
    started_at: datetime    # 5  NOT None; the Phase C reading (wall clock)
```

| 要求 | 结论 |
|---|---|
| 字段类型 | `str / int / str / float / datetime` |
| 字段顺序 | 如上；`started_at` 为**必填**（无默认值） |
| `started_at` 是否可为 None | **不允许**。`RunRecord.started_at` 仍为 `Optional[datetime]`（B1 不变），但 R11 产生的记录总是非 None |
| 默认值 | 无（全部必填），避免“忘记传 started_at”被默认值掩盖 |
| 构造入口 | **唯一**：`_phase_c_start` 的 `start` Txn（§6.3） |
| 旧测试兼容 | 基线 `service.py` **没有** `RunningClaim` 类型（槽位是 `_starting`/`_running` 字符串 + `service.py:514` 的 `started_at = moved.updated_at`）。B2-A 测试只读公开 API（`running_plan()`、`starting_plan()`、`records()`），**不构造** `RunningClaim`；`test_21` 直接写 `svc._starting`（`tests/test_command_runner.py:553`），B2-B 需保留同名兼容属性或同步改测试——**登记 R-CLAIM-TEST-21**，不改测试 |
| `finish_run(started_at=None)` | 取 `claim.started_at`（§5.1）；与基线“默认 now”的**行为差异**登记 R-B1-STARTED-AT（B1 测试若断言“默认约为 now”，需核对；T84-B 覆盖设计语义） |
| 是否修改 `RunRecord` | 否 |

### 2.2 其余 dataclass（与 R10 相同）

`Reservation(kind, plan_id, plan_version, token, since, lease_seconds)`、`Cancellation(owner, token, event)`、`ServiceState(plans, authorized, snapshots, snapshot_roots, start, auth, running, cancel, open_since, records, poisoned, poison_reason)`、`_Photo(version, digest, snapshot, spec, root, event: Optional[threading.Event], started_at=None)`。

---

## 三、`Txn` 与 `_apply`（P0-1 / 一致 2）

### 3.1 `TXN_KINDS`（21 个，同 R10）

`create, confirm, reserve_auth, release_auth, auth_aborted, authorize, authorize_supersede, reserve_start, release_start, start_aborted, start, start_cancelled, finish, finish_interrupted, expire, refuse, fail, edit, forget_project, reclaim, poison`——`assert len(TXN_KINDS) == 21`，`FIELDS` 白名单同 R10（`assert set(FIELDS) == TXN_KINDS`）。

### 3.2 锁协议与获取顺序（P0-1 第 7 条）

| 事实 | 来源 |
|---|---|
| 基线只有一个 `self._lock = threading.RLock()`（`service.py:184`），所有入口与发布都在它里面 | 源码确认 |
| `RLock` 可重入：同线程再次 `with self._lock` 不会自锁 | Python 语义 |
| R11 新增 `self._fence.lock = threading.Lock()`（非可重入） | 设计 |
| **获取顺序（全局唯一方向）** | **先 `_fence.lock`，后 `self._lock`** |
| 释放顺序 | 反序：先 `self._lock`，后 `_fence.lock` |
| 是否存在“持 `self._lock` 再取 `_fence.lock”的路径 | **不存在**（§8.4 的写入口先调 `_require_not_poisoned()`，后者在**进入** `self._lock` 之前取 `_fence.lock`；`_apply` 内的 `_gate` 同样先取 `_fence.lock` 再读 `self._state`，此时调用方已持 `self._lock`——见下） |

> **注意**：`_apply` 由调用方持 `self._lock` 调用，其内部 `_gate` 需要 `_fence.lock` ⇒ 实际顺序是 `self._lock` → `_fence.lock`。这与“写入口先 `_require_not_poisoned`（`_fence.lock` 先）”**方向相反**，因此必须消除重复获取：R11 规定 `_require_not_poisoned()` 与 `_require_not_poisoned_silent()` **只在没有持 `self._lock` 时使用**；持锁内的调用一律使用 `_gate_writable_locked()`（假定已持 `self._lock`，自行取 `_fence.lock`）。这样全局顺序恒为 **`self._lock` → `_fence.lock`**，不存在反向路径，无死锁。

修正后的锁规则：

| 场景 | 顺序 |
|---|---|
| 公开写入口 | `with self._lock:` → `_gate_writable_locked()`（内部取 `_fence.lock`） |
| `_apply` | 调用方已持 `self._lock` → `_gate(kind)` → `_fence.lock` |
| `cancel_current` | `with self._lock:` → `_gate_writable_locked()` → `event.set()` |
| `_mark_poisoned` 置 fence | 已释放 `self._lock` → 取 `_fence.lock` |
| 任何地方 | **从不**“持 `_fence.lock` 再去取 `self._lock`” |

### 3.3 `_apply` 完整伪代码（P0-1：Fence 成为最终写入屏障）

```python
_CHAIN_OK = frozenset({"start_cancelled"})

def _gate(self, kind: str) -> None:
    """The last write barrier: runs inside _apply, under self._lock."""
    with self._fence.lock:                       # 顺序：self._lock → _fence.lock
        fenced = self._fence.poison_fence
    st = self._state
    if kind == "poison":
        return                                   # 唯一允许通过屏障的事务
    if fenced:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)
    if st.poisoned:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)


def _apply(self, txn: Txn) -> ServiceState:
    st = self._state

    # ── (0) kind 合法性 + 字段白名单（同 R10 §3.2）
    if txn.kind not in TXN_KINDS:
        raise ArgumentError(f"unknown transaction kind: {txn.kind!r}")
    planning, allowed_fields = FIELDS[txn.kind]
    if txn.plan_planning != planning:
        raise ArgumentError(f"kind {txn.kind!r} plans {planning!r}, "
                            f"not {txn.plan_planning!r}")
    touched = {f for f in ("put_plans", "put_snapshots", "del_snapshots",
                           "put_snapshot_roots", "open_since_set",
                           "open_since_del", "add_records")
               if getattr(txn, f)}
    touched |= {f for f in _MARKERS if getattr(txn, f) is not UNSET}
    extra = touched - allowed_fields
    if extra:
        raise ArgumentError(f"kind {txn.kind!r} may not set {sorted(extra)}")

    # ── (0b) Fence/poison 最终屏障（R11 P0-1）
    self._gate(txn.kind)

    # ── (1) 并发屏障
    if txn.base is not st:
        raise PlanStateError("the transaction was built on a stale state",
                             code=CODE_PLAN_INVALID_TRANSITION)

    # ── (2) 计划（同 R10 §3.3：new / update / none；_CHAIN_OK 链式）
    ...
    # ── (3) 其余字段；全部在发布前构造
    ...
    # ── (4) 唯一发布
    self._publish(new)
    return new
```

**检查与发布的原子性论证（P0-1 第 7 条）**：

1. `_apply` 只在 `self._lock` 内被调用（RLock，唯一写者）。
2. `_gate` 在**同一** `self._lock` 临界区内读 `fenced`、读 `st.poisoned` 并随后 `_publish`。
3. 置 fence 只在 `_mark_poisoned` 的**发布失败分支**，且该分支在**释放 `self._lock` 之后**执行（`_mark_poisoned` 的 `with self._lock` 已退出）。
4. 因此不存在“检查时 Fence=False、检查后置 True、旧写仍发布”的竞态：要么 `_mark_poisoned` 在其 `self._lock` 临界区内完成 poison 发布（其他写者之后看到 `st.poisoned`），要么它的 poison 发布失败、释放锁后置 fence（其他写者之后在 `_gate` 看到 `fenced`）。两者都以 `self._lock` 为串行化点。
5. **线性化点**：`_publish(new)` 的引用赋值。

### 3.4 新建规则与 `edit` 的 supersedes（一致 2）

`_check_new_plan(plan, staged, kind)` 同 R10 §3.4（拒绝已存在 ID、v1、draft/refused、时间戳一致、code==primary_code）。补充：

| 规则 | 内容 |
|---|---|
| `edit` 的旧计划在哪 | **前一个 Txn**（`expire`）已发布，所以 `edit` 看到的 `staged` 里旧计划是 `expired`；不是“同一 Txn 内” |
| 一个 Txn 至多一个新计划 | 新建分支遍历 `put_plans` 时，**第二个**新建计划出现（无论 ID 是否相同）→ `ArgumentError("one creation per transaction")`。R10 未禁止，R11 明确禁止并测试 |
| supersele 唯一性 | 每个旧计划**最多**被一个当前存在的计划 supersede：`_check_new_plan` 检查 `any(plan.supersedes[0] in p.supersedes for p in staged.values())` → 已存在则 `command_plan_invalid_transition`。基线 `edit_args` 每个旧计划只编辑一次，因此兼容 |
| 旧计划被多个新计划 supersede | **禁止**（见上）；登记 R-SUPERSEDE-MULTI 说明这是设计选择 |
| 旧计划被删除后重新 edit | 旧计划不删除（`_plans` 保留终态），因此**同一旧计划不能再次 edit**——与基线一致（编辑已 expired 的会先 `_refuse`） |

### 3.5 更新规则与多步链（同 R10 §3.5/§3.6）

`_check_update_plan`：版本 +1、TRANSITIONS、request/report 同一对象；重复 ID 只允许 `start_cancelled`（`_CHAIN_OK`），按顺序对 `staged` 累积校验。

### 3.6 21 个 kind 清单

同 R10 §3.7（每 kind：规划模式、字段、入口、测试），仅 §3.4 的 edit 规则补充见上。

---

## 四、预留释放（P0-3 方案 A，同 R10）

`_release_if_owner(kind, token, plan_id)`：持 `self._lock`；非属主或 token/plan_id 不符 → `False` 零写入；START 只清自己的 `cancel`；`_apply` 抛 `command_plan_invalid_transition`（base 变）→ 记 error 返回 `False`，**不重试**；`_apply` 抛 `command_service_poisoned`（fence/poisoned）→ **原样抛出**（不吞，因为服务已不可用）。

> R11 补充：`_release_if_owner` 内部调用 `_apply`，因此**同样受 `_gate` 保护**；fence 生效后，释放也失败——这是安全的（服务已不可写，预留由新实例隔离）。

---

## 五、收敛、降级与错误码（P1-3）

### 5.1 `finish_run` 与错误码（P1-3）

```python
def finish_run(self, plan_id, outcome, *, started_at=None):
    if not isinstance(outcome, RunOutcome):
        raise ArgumentError("outcome must be a RunOutcome")
    with self._lock:
        self._gate_writable_locked()                 # fence/poisoned → POISONED
        st = self._state
        claim = st.running
        if claim is None or claim.plan_id != plan_id:
            self._current(plan_id)                   # unknown → STALE
            raise PlanStateError("only a running plan can finish",
                                 code=CODE_PLAN_INVALID_TRANSITION)
        token = claim.token
        started = started_at if started_at is not None else claim.started_at
    finished, record = self._settle_running(token, plan_id, outcome, started)
    if record is None:
        raise PlanStateError("the run ended but could not be recorded",
                             code=self._settle_failure_code())
    return finished, record


def _settle_failure_code(self) -> str:
    """POISONED whenever the service is degraded; PROCESS_FAILED only if healthy."""
    with self._lock:
        with self._fence.lock:
            fenced = self._fence.poison_fence
        poisoned = self._state.poisoned
    return CODE_SERVICE_POISONED if (fenced or poisoned) else CODE_PROCESS_FAILED
```

**错误码规则（P1-3）**：

| 情形 | 码 |
|---|---|
| poison 成功发布，或 fence 生效 | `command_service_poisoned` |
| `_apply` 被 fence/poisoned 拒绝（T102/T104） | `command_service_poisoned` |
| 结算失败但服务仍健康（例如判定 2 的竞态 no-op，且未 poison） | `command_process_failed` |

这与 R10 §7.2 ⑥ 的代码**一致**；T96 的预期改为 `command_service_poisoned`，R10 的写法（T96 预期 `command_process_failed`）是文档错误，R11 更正。

### 5.2 `_settle_running`（同 R10 §5.2，补 fence 行为）

判定 1–4 不变；判定 5 的循环与 R10 相同。**新增说明**：

- 若 fence 已生效，循环内 `_apply` 一律抛 `command_service_poisoned`。
  - 对 `except PlanStateError` 分支：R11 规定**先判断码**——`command_service_poisoned` → 不调用 `_mark_poisoned`（已不可写），返回 `(None, None)`；其他 `PlanStateError`（版本/迁移）→ 调用 `_mark_poisoned`（若原生 poison 发布也失败，则 fence 已置）。
  - 不新增 RunRecord、不清除 RUNNING、不改任何状态（T102 断言 `st is before`）。

### 5.3 降级对象（同 R10 §5.3）

`_downgrade()` 返回 `RunOutcome(status=RUN_FAILED, code=CODE_PROCESS_FAILED, message="the record could not be built")`；构造失败 → `break` → poison。

### 5.4 T96/T102/T104 的码同步

三个测试统一预期 `command_service_poisoned`（§10）。

---

## 六、阶段 B / C 控制流（P1-1）

### 6.1 真实嵌套结构（逐行可达）

```python
def start_run(self, plan_id):
    phase = None
    try:                                              # (X)
        st = self._admit(plan_id)                     # A 阶段；fence/poisoned → POISONED
        token, photo = self._reserve_start(st, plan_id)
        try:                                          # (Y)
            verdict = self._phase_b_start(photo)      # B：Exception→ABORTED（方法内捕获）
            #   B 的 BaseException 不捕获 → 直接离开 (Y) → (Z)
            with self._lock:
                try:                                  # (C)
                    phase = self._phase_c_start(photo, token, verdict)
                except PlanStateError:                # C-①
                    raise
                except Exception:                     # C-②
                    logger.exception(...)
                    raise PlanStateError(
                        "the start could not be verified",
                        code=CODE_PLAN_INVALID_TRANSITION)
        except BaseException:                         # (Z) 捕获 B 与 C 的 BaseException，
                                                      #     以及 C-①/C-② 向上冒出的异常
            self._release_if_owner("start", token, plan_id)
            raise
        else:                                         # (E) 仅当 (Y) 内部 try 的
                                                      #     (B+C) 整体正常完成时
            self._release_if_owner("start", token, plan_id)
    except PlanStateError:
        raise                                         # A 阶段拒绝：无预留
    ...
```

**逐异常去向（按真实嵌套）**：

| 发生位置 | 异常类型 | 进入 | 是否执行 `else` | 释放来源 | 结果 |
|---|---|---|---|---|---|
| 阶段 A `_admit` / `_reserve_start` | `PlanStateError` | 外层 (X) 的 `except` | 否 | 无（尚未预留） | 原码 |
| 阶段 B `_phase_b_start` | `Exception` | 方法内部捕获 → 返回 `verdict=ABORTED` | — | 无 | 进入 C |
| 阶段 B | `BaseException` | (Z) | 否 | `except` 分支 `_release_if_owner` | 原异常传播 |
| 阶段 C-① | `PlanStateError` | **(Z)**（不是 `else`） | 否 | `except` 分支 | 原码 |
| 阶段 C-② | `Exception`→包装 `PlanStateError` | **(Z)** | 否 | `except` 分支 | 转换码 |
| 阶段 C-③ | `BaseException` | **(Z)** | 否 | `except` 分支 | 原异常 |
| 阶段 C ABORTED 分支 | `_apply(start_aborted)` 成功 → 抛 `PlanStateError` | **(Z)** | 否 | Txn 已释放；`except` 的释放为 no-op | `command_process_failed` |
| 阶段 C 取消分支 | 无异常，返回 `_PhaseC(result=...)` | — | **是** | `else` 的 `_release_if_owner` | 返回取消结果 |
| 阶段 C OK 分支 | 无异常，返回 `_PhaseC(result=None, started_at=...)` | — | **是** | `else`（`st.start` 已 None → no-op） | 进入 `_launch_and_settle` |

**结论（对 R10 §6.2 的更正）**：C 阶段的业务拒绝与意外异常**不经过 `else`**，而是由 `(Z)` 的 `except BaseException` 捕获（因为它们是 `Exception` 子类），释放后**原样抛出**。`else` 只在 C 正常返回（取消/OK）时执行。

**补充事实（不改控制流，登记）**：由于 `(Z)` 是裸 `except BaseException: ... raise`，经它冒出的异常对 (X) 的外层 `except PlanStateError` 是可见的；外层此时**不做额外处理**，只 `raise`。因此 C-② 的转换码会原样到达调用者。

### 6.2 `else` 的可达条件（P1-1 第 3 条）

`else` 可达 ⇔ `(Y)` 内部 try 体（B + 锁内 C）**未抛出任何异常**。即：B 返回（ABORTED 也算正常返回）、C 返回 `_PhaseC`。取消与 OK 是仅有的两种。

### 6.3 释放的幂等与释放自身异常（P1-1 第 4/5 条）

| 情形 | 规则 |
|---|---|
| ABORTED：Txn 已清 `start` → `except` 分支再调 `_release_if_owner` | `st.start is None` → 返回 `False`，零写入（幂等） |
| OK/取消：`else` 调 `_release_if_owner`，`st.start` 已 None | 返回 `False`（幂等） |
| 阶段 B 提前失败：`st.start` 仍在 | `except` 分支释放一次，成功 |
| 释放自身抛异常 | `_release_if_owner` 只在 `_apply` 抛 `command_service_poisoned` 时重新抛出；**R11 规定在 `except`/`else` 中调用释放时包一层**：`try: release except BaseException: logger.critical("command_release_failed: ...")`——**不覆盖正在传播的原始异常** |
| 释放失败后的兜底 | 租约到期后由下一次阶段 A `reclaim` 回收 |

### 6.4 AUTH 路径

同构；`reserve_auth` / `auth_aborted` / `release_auth`；`_Photo.event is None` 合法；**不调用 `_require_start_event`**（T106）。

---

## 七、启动与结算的完整生命周期（P0-2）

### 7.1 `_Photo` 与 Event（同 R10，统一 `Optional`）

`_Photo.event: Optional[threading.Event]`；START 必有；AUTH 恒为 None；`_require_start_event` 返回非 None 对象。

### 7.2 `_launch_and_settle`（P0-2：Event 检查在保护范围内）

```python
def _launch_and_settle(self, token, plan_id, photo, started_at):
    handle = None
    started_mono = time.monotonic()
    try:
        try:
            # ⓪ START Event 前置检查（R11：曾位于 try 外）
            event = _require_start_event(photo)
            # ① launch
            handle = self._launcher.launch(
                executable=photo.spec.executable, argv=photo.spec.argv,
                cwd=_absolute_cwd(photo.root, photo.spec.cwd),
                env=build_environment(request_pairs=photo.spec.env),
                timeout_seconds=float(photo.spec.timeout_seconds),
                cancel_event=event)                     # 同一对象
            # ② handle 协议校验
            self._validate_handle(handle)
            # ③ wait
            raw = handle.wait()
            # ④ 结果转换
            outcome = to_outcome(raw)
            if not isinstance(outcome, RunOutcome):
                raise TypeError("to_outcome returned a non-RunOutcome")
        except Exception as error:              # ⓪–④ 的普通异常
            logger.exception("command_launch_failed: plan=%s", plan_id)
            self._best_effort_cancel_guarded(handle, plan_id, original=error)
            try:
                outcome = to_outcome(_failed_result(
                    CODE_PROCESS_FAILED,
                    f"the process layer failed: {type(error).__name__}",
                    started_mono))
            except Exception:
                outcome = _downgrade()
        # ⑤ 正常结算（含降级；可能 poison）
        finished, record = self._settle_running(token, plan_id, outcome,
                                                started_at)
        if record is None:
            raise PlanStateError(
                "the run ended but could not be recorded",
                code=self._settle_failure_code())        # P1-3
        return finished, record
    except BaseException as exc:                     # ⑥ 中断
        try:
            if not self._is_settled_for(token, plan_id):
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
    finally:
        raw = None
```

**⓪ 的语义（P0-2 要求逐条）**：

| 要求 | 实现 |
|---|---|
| 检查在保护范围内 | 是（内层 try 第一条） |
| 检查时是否已有 RUNNING claim | **是**：`_launch_and_settle` 只在 `start` Txn 发布后调用（§6.1 OK 路径） |
| 失败必须进入安全收敛 | `ArgumentError` 是 `Exception` → 内层 `except Exception`：不 launch、不产生 `outcome`，随后 ⑤ 用 failed outcome 正常结算 → RUNNING 清除、记录 1 条 |
| 不允许遗留 RUNNING | ⑤ 若也失败（poisoned/fence）→ ⑥ 抛 `PlanStateError(POISONED/PROCESS_FAILED)`；无可用 RUNNING（poison 或 fence） |
| 成功时记录符合契约 | 是：`failed/command_process_failed`，`started_at` 为 Phase C 读数 |
| 失败时 poison/fence 兜底 | 是 |
| 原始异常不被覆盖 | ⑥ 的两次清理都有 `except BaseException` 包裹 |
| AUTH 不调用 | 是（§6.4） |
| Event 身份一致 | `reserve_start`、`start` Txn、launcher 收到的都是同一个 `local_event` |

### 7.3 每阶段异常表（同 R10 §7.3，⓪ 新增一行）

| 阶段 | 普通 Exception | BaseException |
|---|---|---|
| ⓪ Event 检查 | `ArgumentError` → failed outcome → ⑤ | ⑥ |
| ①–④ | 如 R10 | ⑥ |
| ⑤ | 内部处理，返回 `(None, None)` | ⑥（未发布 → emergency 重试） |
| ⑥ | 抛 `PlanStateError`（码见 §5.1） | 原异常原样传播 |

### 7.4 `_emergency_settle`（加 fence 行为）

```python
def _emergency_settle(self, token, plan_id, exc, started_at):
    try:
        outcome = RunOutcome(status=RUN_FAILED, code=CODE_INTERRUPTED,
                             message=f"interrupted: {type(exc).__name__}")
    except Exception:
        return self._mark_poisoned("emergency outcome could not be built")
    finished, record = self._settle_running(token, plan_id, outcome,
                                            started_at)
    if record is None and not self._is_degraded():     # fence 或 poisoned
        self._mark_poisoned(
            f"emergency settle failed for {type(exc).__name__}")
    return record
```

- fence 生效时：`_settle_running` 的 `_apply` 被拒 → `(None, None)` → `_is_degraded()` 为真 → **不**再调用 `_mark_poisoned`（T104）。
- 原始异常不覆盖：调用点已包（§7.2 ⑥）。

### 7.5 `_is_degraded` / `_is_settled_for`

```python
def _is_degraded(self) -> bool:
    with self._lock:
        with self._fence.lock:
            return self._fence.poison_fence or self._state.poisoned

def _is_settled_for(self, token, plan_id) -> bool:
    with self._lock:
        st = self._state
        return (st.running is None or st.running.token != token
                or st.running.plan_id != plan_id)
```

---

## 八、Fence、Poison 与 cancel（P0-1 / P0-3）

### 8.1 `_Fence`（同 R10，补锁顺序）

`_fence.lock`（`threading.Lock`，非可重入）+ `poison_fence: bool`；只在 `_mark_poisoned` 发布失败时置 True；全局锁顺序 `self._lock → _fence.lock`。

### 8.2 内部写入口逐一检查（P0-1 第 5 条）

| 内部路径 | 是否经 `_apply` | `_gate` 生效？ | 备注 |
|---|---|---|---|
| `_settle_running` 的 `finish` | 是 | ✅ | T102 |
| `_emergency_settle` → `_settle_running` | 是 | ✅ | T104 |
| `_release_if_owner` → `release_start`/`release_auth` | 是 | ✅ | fence 后释放失败 → 原样抛 |
| `_reclaim_expired` → `reclaim` | 是 | ✅ | fence 后不回收（新实例隔离） |
| `_mark_poisoned` → `poison` | 是 | ✅（`poison` 例外放行） | — |
| `_phase_c_start` → `start`/`start_cancelled`/`start_aborted`/守卫 Txn | 是 | ✅ | 在 `self._lock` 内；fence 会拒绝 |
| `finish_run`（公开） | 是 | ✅ | 入口 `_gate_writable_locked` + `_apply` 双查 |
| `authorize`/`confirm`/`create_plan`/`edit_args`/`refuse`/`expire`/`forget_project` | 是 | ✅ | 同上 |
| `cancel_current` | 否（只 `set`） | 单独规则 | §8.5 |
| `stop_all` | 否 | 调 `cancel_current` | — |

### 8.3 `_mark_poisoned` 与 fence

同 R10 §8.3：最多两次尝试；`PlanStateError` → 重取一次；`BaseException` → 跳出；失败置 fence 并 critical；返回 False。R11 补：置 fence 时**不持有 `self._lock`**（`with self._lock` 已退出），只在 `_fence.lock` 内写布尔，满足锁顺序。

### 8.4 `_gate_writable_locked` / `_require_not_poisoned` / `_require_not_poisoned_silent`（一致 1）

```python
def _gate_writable_locked(self) -> None:
    """Inside self._lock: unified writability check (fence or poisoned)."""
    with self._fence.lock:
        fenced = self._fence.poison_fence
    if fenced or self._state.poisoned:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)

def _require_not_poisoned(self) -> None:
    """Public entries: same check, acquired under self._lock first."""
    with self._lock:
        self._gate_writable_locked()

def _require_not_poisoned_silent(self) -> bool:
    """cancel_current: True when writable, False otherwise. Never raises."""
    with self._fence.lock:
        fenced = self._fence.poison_fence
    return not (fenced or self._state.poisoned)
```

- **共享底层判断**：`_gate_writable_locked`（抛异常）与 `_require_not_poisoned_silent`（返回 bool）判定完全一致，只是错误表现不同。
- **调用点**：`cancel_current` 在 `self._lock` 内用**silent**（**不再**调用需要 `self._lock` 的 `_require_not_poisoned`，避免重复获取）；公开写入口用 `_require_not_poisoned()` 或直接在已持锁后用 `_gate_writable_locked()`；`_apply` 用 `_gate(kind)`。
- `silent` 返回 False 时，`cancel_current` 返回 False（不 set、不读 `st.cancel` 之外的状态）。

### 8.5 cancel / finish 线性化（P0-3 方案 A）

**方案选择依据**：

| 检查 | 结论 |
|---|---|
| `threading.Event.set()` 是否会执行外部回调？ | **不会**。CPython 的 `Event.set()` 只做：加内部 `Condition` 锁、置 `_flag`、`notify_all()`。它不调用用户代码，不会重入 `CommandRunService`（源码语义确认；`Event` 没有可注册的回调）。 |
| `set()` 时 `wait()` 线程在做什么？ | 被唤醒后在 `cancel_event.is_set()` 处继续；不进入服务锁，因此不会形成锁等待环。 |
| 将 `set()` 移入 `self._lock` 是否引入阻塞？ | `notify_all` 不需等待被唤醒线程完成任何操作（只释放 Condition 锁）——持服务锁时间为 O(等待者数量)。登记 R-CANCEL-LOCK-HOLD。 |
| 结论 | **方案 A 成立** |

```python
def cancel_current(self) -> bool:
    with self._lock:
        if not self._require_not_poisoned_silent():
            return False
        binding = self._state.cancel
        if binding is None:
            return False
        binding.event.set()                  # linearization point
    logger.info("command_cancel_requested: owner=%s", binding.owner)
    return True
```

**线性化点**：

| 动作 | 线性化点 |
|---|---|
| cancel | `binding.event.set()`（在 `self._lock` 内执行） |
| finish | `_settle_running` 的 `_apply(Txn(kind="finish"))` → `_publish`（在 `self._lock` 内） |

**交错与结果（如实）**：

| 交错 | 结果 | 记录 |
|---|---|---|
| cancel 先获锁 | set 后释放；launch 线程看到 `is_set()` → cancelled | 1 |
| finish 先获锁 | `st.cancel` 已被置 None → cancel 返回 False，**不触碰任何 Event** | 1 |
| cancel 获锁→set→释放→finish | cancel 返回 True，Event 已 set；finish 随后正常完成 | 1（cancel 的 set 不产生记录） |
| **旧 Event 是否可能被再次 set** | **可能**：若调用方持有 `binding.event` 引用（如 R9 伪代码的“锁外 set”或将来的外部调用），在 finish 后仍可 set。R11 通过“set 只在锁内、且只对当时的 `st.cancel.event`”把**服务自身**的再次 set 消除；**外部持有的旧引用**无法禁止，但无人等待（E4）→ 无害。**R11 明确承认这一点，不再声称“旧 Event 永不再 set”** | — |
| 新一轮 start | **总是**创建新 `Event`（E2，`start_run` 局部）→ 不复用 | 0 影响 |
| Event 跨周期复用 | **不会**；旧对象只存在于已结束的调用栈 | — |
| fence/poisoned 下 cancel | 返回 **False**，不读 `st.cancel` 之外状态、不 set | 0 |

`_cancel_event` 兼容：基线 `test_command_runner.py:469` 用 `threading.Timer(0.05, svc.cancel_current)`（公开 API），不受影响；`test_21` 直接写 `svc._starting`（登记 R-CLAIM-TEST-21，B2-B 同步）。

---

## 九、深层不可变（同 R10 §9）

结论不变：所有模型字段为 str/int/bool/tuple/Optional/frozen 对象；唯一可调用字段 `ProgramEntry.arg_checker` 不入 `ServiceState`；`IdentityReport.codes/notes` 在 `put_snapshots` 前转 tuple（T100）。

---

## 十、测试矩阵

### 10.1 保留

T01–T72、T73–T83、T85–T95、T97–T101 保留 R10 定义（T96 的码按 §5.4 改）。新增 T102–T110。

### 10.2 修订的测试（真正分层）

| 用例 | 前置 | 注入 | 入口 | 预期返回/异常 | ServiceState | marker | 记录 | poisoned/Fence | 下次调用 | 同步 |
|---|---|---|---|---|---|---|---|---|---|---|
| **T84-A** 底层降级 | `start` Txn 已发布（RUNNING） | `_record_for` 第 1 次抛 `RuntimeError` | **直接** `svc._settle_running(token, plan_id, outcome_done, started_at)`（测试内取 `svc._state.running.token`） | `(finished, record)`，非 None | 计划 `failed`、version+1 | `running=None`、`cancel=None`；`start`/`auth` 为 None | 1（降级 outcome：`RUN_OUTCOME.message == "the record could not be built"`） | 否 | 允许 | 无 |
| **T84-B** 公开路径 | 同上 | 同上 | `svc.finish_run(plan_id, RunOutcome(status="done"), started_at=None)` | `(finished, record)` | 同上 | 同上 | 1 | 否 | 允许 | 无 |
| | **B 额外断言** | — | — | `record.started_at == claim.started_at`（调用前从 `svc._state.running.started_at` 取得） | — | — | — | — | — | — |
| | **B 额外断言 2** | — | — | 非 RUNNING 计划 → `command_plan_invalid_transition`（入口校验生效） | 不变 | 不变 | 0 | 否 | 允许 | — |
| **T96** 降级也失败 | RUNNING | `_record_for` 与 `_downgrade` 均抛 | `finish_run` | `PlanStateError`，`code == "command_service_poisoned"` | `poisoned=True` | `running` 仍存在（读入口可见） | 0 | poisoned=True | **拒绝**（`command_service_poisoned`） | 无 |

### 10.3 新增 T102–T110（每项十列）

| 用例 | 1 前置 | 2 注入 | 3 入口 | 4 预期返回/异常 | 5 ServiceState | 6 marker | 7 记录 | 8 poisoned/Fence | 9 下次调用 | 10 同步 |
|---|---|---|---|---|---|---|---|---|---|---|
| **T102** Fence 后内部结算 | RUNNING 已发布；`svc._fence.poison_fence = True`；保存 `before = svc._state` | — | `svc._settle_running(token, plan_id, outcome_done, started_at)` | 返回 `(None, None)`（`_apply` 抛 `command_service_poisoned`，被“fence 分支”捕获→no-op） | `svc._state is before` | `running` 不变；`cancel` 不变；`start`/`auth` 不变 | 0（`len(records)` 不变） | fence=True，`poisoned=False` | `create_plan` → `command_service_poisoned`；`finish_run` → `command_service_poisoned` | 无 |
| **T103** 检查与发布竞争 | 空服务；线程 A 准备 `_apply(create)`；线程 B 置 fence | 两个 `threading.Barrier`：A 进入 `_apply` 前停一次；B 在 A 停点后置 fence 并停第二次 | A: `svc.create_plan(req)`；B: `svc._fence.poison_fence = True` | 结果二选一且**都与锁顺序一致**：① A 先：create 发布，之后 write 全部 POISONED；② B 先：create 抛 `command_service_poisoned`，状态为空 | 与结果一致：① 1 个计划；② 0 个计划 | 无 | 0 | ① fence=True；② fence=True | 均拒绝 | Barrier×2；断言 `threading` 未死锁（`join(timeout=5)` 均完成） |
| **T104** Fence 后 emergency | RUNNING 已发布；fence=True | `^C` 型 BaseException 由 fake wait 注入 | `start_run`（fake launcher） | 传播原异常（`is` 断言） | `running` 不被清除（poisoned/fence 后不可写） | 不变 | 0 | fence=True | 拒绝 | 无 |
| **T105** START Event 缺失 | RUNNING 已发布（`start` Txn 完成）；构造 `_Photo(..., event=None)` | — | 直接 `svc._launch_and_settle(token, plan_id, photo, started_at)` | 不抛（走正常结算）；返回 `(failed_plan, record)` | 计划 `failed` | `running=None`、`cancel=None` | 1（`code == "command_process_failed"`） | 否 | 允许 | 无 |
| | **T105-b** fence 同时生效 | 同上 + fence=True | 同上 | 抛 `PlanStateError`，`code == "command_service_poisoned"` | 不变 | 不变 | 0 | fence=True | 拒绝 | — |
| **T106** AUTH 不触发 START 检查 | pending_confirm | — | `authorize`（fake identity 成功） | 返回 authorized 计划；`_require_start_event` 调用次数 == 0（monkeypatch 计数） | 计划 `authorized` | `auth=None`（已释放）、`cancel=None` | 0 | 否 | 允许 | 无 |
| **T107** cancel 先 set 后 finish | RUNNING | fake wait 阻塞至 Event set | 线程 A `cancel_current()`；线程 B `finish_run(done)`（A 返回后） | A 返回 True；B 返回 `(finished, record)` | 计划 `finished` | `cancel=None`、`running=None` | 1 | 否 | 允许 | `Event.wait` 等待 A 完成 |
| **T108** finish 先发布，cancel 后 | RUNNING | — | 先 `finish_run(done)`，再 `cancel_current()` | `False` | 计划 `finished` | `cancel=None` | 1 | 否 | 允许 | 无 |
| **T109** cancel/finish 关键交错 | RUNNING | 持有 `svc._lock` 在主线程，启动 cancel 线程与 finish 线程 | 主线程释放锁；两线程竞争 | 两种顺序都合法：cancel 先 → True 且 Event set，finish 随后成功；finish 先 → cancel False。**不存在“cancel 已读出 Event、释放锁、finish 发布、再 set”**（set 在锁内） | 计划终态 | 两条路径的 marker 分别为 (`cancel=None`,`running=None`) | 1 | 否 | 允许 | `threading.Event` 控制主线程释放锁的时机；`join(timeout=5)` |
| **T110** 跨周期 Event 隔离 | 第一轮 finish 后保留其 `cancel_event` 引用 | 第二轮 `start_run` | 对第一轮旧 Event 调 `set()`；再 `cancel_current()` | 第二轮 `start_run` 的计划不受影响（旧 Event 不被读取）；`cancel_current()` 只作用于第二轮的 `st.cancel.event` | 第二轮计划按自己的结果终态 | 第二轮 `cancel` 指向新对象（`is not` 旧对象） | 1/轮 | 否 | 允许 | 无 |

### 10.4 测试与伪代码逐行一致检查

- T102 的“fence 分支 no-op”对应 §5.2 的补充说明（`command_service_poisoned` 不调用 `_mark_poisoned`）。
- T103 的两种结果对应 §3.3 的原子性论证（`self._lock` 串行化）。
- T105 对应 §7.2 ⓪ 的 `ArgumentError` → ⑤ 正常结算。
- T107–T109 对应 §8.5 的线性化点表。
- T96 的码对应 §5.1 的 `_settle_failure_code`。

---

## 十一、调用关系与异常路径（更新）

```
公开写入口 (create_plan/confirm/authorize/start_run/finish_run/refuse/
           expire/edit_args/forget_project)
   │  with self._lock → _gate_writable_locked()
   └──→ _apply ─→ _gate(kind)  ← 唯一最终写入屏障（poison 例外）
                    │
                    ├─ _settle_running ─→ _apply(finish/finish_interrupted)
                    │        └─ 失败 ─→ _mark_poisoned ─→ _apply(poison)
                    │                   └─ 失败 ─→ _Fence (self._lock 已释放)
                    ├─ _release_if_owner ─→ _apply(release_*)
                    ├─ _reclaim_expired ─→ _apply(reclaim)
                    └─ _phase_c_start ─→ _apply(start/…)

start_run ─→ _phase_b_start（锁外）
          ─→ _phase_c_start（锁内）
          ─→ _launch_and_settle
                 ⓪ _require_start_event  ← 在 try 内（P0-2）
                 ① launch → ② _validate_handle → ③ wait → ④ to_outcome
                 ⑤ _settle_running
                 ⑥ BaseException → _is_settled_for? → _emergency_settle → 清理 → raise

cancel_current ─→ self._lock → silent gate → st.cancel.event.set()（锁内，P0-3）
```

| 核对 | 结论 |
|---|---|
| 所有持久写经 `_apply` | ✅ |
| Fence 在 `_apply` 内生效 | ✅（含内部路径） |
| 锁顺序 `self._lock → _fence.lock` 单向 | ✅ |
| 所有 RunRecord 经 `_record_for` | ✅ |
| 预留释放守 token | ✅ |
| Event 在锁内 set，唯一入口 `cancel_current` | ✅ |
| 异常路径释放或安全 | ✅ |
| 错误码一致性 | ✅ §5.1 |

---

## 十二、源码只读核对证据表（评审第七节）

标记：**[C]** 已通过源码确认；**[D]** 由设计推导；**[U]** 尚未核实；**[B]** 需 B2-B 实现阶段验证。

| # | 核对项 | 证据 | 结论 |
|---|---|---|---|
| 1 | `_apply` 的所有调用者 | R10/R11 为**新设计**，基线无 `_apply` | [D] |
| 2 | 所有状态发布是否经 `_apply` | 基线直接改 `_plans`/`_running`/`_starting`/`_records`（`service.py:231`、`:432`、`:508-513`、`:539-546`、`:584-593`）；R11 全部替换为 `_apply` | [C]+[D] |
| 3 | `_mark_poisoned` 调用点 | 基线无此函数；R11 调用点：`_settle_running`、`_emergency_settle`、`_publish` MemoryError、`_release_if_owner` | [D] |
| 4 | `_settle_running` 是否可在公开入口外调用 | R11 设计：`finish_run` 与 `_launch_and_settle`/`_emergency_settle`；T84-A 直接调用 | [D] |
| 5 | `cancel_current` 真实实现 | `service.py:603-611`：锁内取 `self._cancel_event`，**锁外** `event.set()`，再按 `_running`/`_starting` 返回 | [C] |
| 6 | Event 类型与用法 | `service.py:461` `threading.Event()`；`:512-513` 清零并换装；`launcher.py:82-95` `LauncherHandle.cancel()` | [C]；`Event.set()` 无回调为 CPython 语义 [C] |
| 7 | `RunningClaim` 原始定义 | 基线**无**该类型；槽位为 `_starting`/`_running` 字符串 + `started_at = moved.updated_at`（`service.py:509,514`） | [C] |
| 8 | `finish_run` 契约 | `service.py:552-598`：公开；`started_at` 可选默认 `_now()`；非 RUNNING → `command_plan_invalid_transition`；`RunRecord` 在锁内构造并 append | [C] |
| 9 | `_root_for` 回调重入 | `service.py:688-697`：在 `create_plan`/`start_run` 的锁内调用；回调可执行任意代码 | [C]；风险 R-REENTRANT-ROOT |
| 10 | 测试对 `_starting`/cancel/finish 的依赖 | `test_21` 直接写 `svc._starting`（`tests/test_command_runner.py:553`）；`test_cancel` 用 `threading.Timer(0.05, svc.cancel_current)`（`:469`）；`test_editing…` 断言 `supersedes`（`test_command_service.py:365`） | [C]；`test_21` 兼容性 [B] |
| 11 | `identity_default` 的 `codes/notes` 是否 tuple | `identity.py:79-80` 声明 tuple；构造方（`identity_default.py`）**未逐行核对** | [U] → T100 |
| 12 | `Event.set` 性能对锁持有影响 | 设计推论（`notify_all` 不等待被唤醒线程） | [D]；R-CANCEL-LOCK-HOLD |

---

## 十三、剩余风险与待人工决策

| # | 风险 | 状态 |
|---|---|---|
| R-CLAIM-TEST-21 | `test_21` 直接写 `svc._starting`；R11 的状态模型无此属性 | 登记；B2-B 保留兼容属性或改测试（不改 B1 测试 → 优先兼容属性） |
| R-B1-STARTED-AT | 基线 `finish_run` 默认 `started_at=_now()`；R11 改为 `claim.started_at` | 登记；T84-B 验证设计语义；B1 测试若断言“约等于 now”需核对 [B] |
| R-SUPERSEDE-MULTI | 一个旧计划只能被一个计划 supersede | 设计选择；与基线一致 |
| R-CANCEL-LOCK-HOLD | `set()` 在服务锁内 | 等待者数量极少；登记 |
| R-REENTRANT-ROOT | `_root_for` 在锁内执行 | 登记；B2-B 约束 |
| R-ENTRY-CALLABLE | `ProgramEntry.arg_checker` | 不入 `ServiceState` |
| R-CLOCK | 墙上时钟回退 | `_last_reading` 钳制 |
| R-TOCTOU-W2 | 复验→exec | 已知接受 |
| R-LAUNCH-RESOURCE | launch 异常时进程状态未知 | launcher 责任 |
| R13 | 全量 0xC0000409 | 既有 |

**待人工决策**：
- D1：`reclaim` 是否拆分（R11 保持一个）。
- D3：`edit_args` 是否合并为单 Txn（R11 保持两个）。
- D4：`test_21` 的兼容属性命名（R11 建议保留 `_starting` 只读属性）。

---

## 十四、R10 未解决问题关闭情况

| R10 问题 | 关闭 | 位置 |
|---|---|---|
| Fence 未覆盖全部写路径 | ✅ | §3.3 `_gate`；§8.2 |
| Event 检查在 try 外 | ✅ | §7.2 ⓪ |
| cancel/finish 线性化错误 | ✅ | §8.5 方案 A + 承认旧 Event 可被外部再次 set |
| B/C 决策表不准确 | ✅ | §6.1 真实嵌套表 |
| T84 未分层 | ✅ | §10.2 |
| T96 码冲突 | ✅ | §5.1、§10.2 |
| `RunningClaim` 缺定义 | ✅ | §2.1 |
| `_require_not_poisoned_silent` 未定义 | ✅ | §8.4 |
| edit/supersedes 表述错误 | ✅ | §3.4 |

---

## 十五、工作区与边界

- 只新建 `docs/reports/F4_B2_B1_TECH_DESIGN_R11.md`；R8、R9、R10 保留。
- 未修改 `app/`、`tests/` 或其它源码；未执行 Git 写操作；未启动真实进程；未安装依赖；未进入 B2-B。
- 本轮伪代码均为**设计**，不代表已实现或已通过测试。

（工作区条目数、md5 门禁、stash、HEAD 在最终汇报中给出。）

R11 设计完成，立即停止，等待人工独立评审；不自行宣布通过，不进入 B2-B。
