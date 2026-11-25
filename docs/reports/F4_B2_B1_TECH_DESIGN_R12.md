# F4-B2-B1 技术设计 R12：锁与身份验证架构优化（R11 独立评审定点修订）

- 日期：2026-11-19
- 依据：R8、R9、R10、R11 + R11 独立评审（Fence 原子性 / T103 覆盖不足 / 释放异常伪代码未落地 / silent gate 锁前提 / 旧 Event 外部引用）
- 代码基线（只读）：`app/projects/command_runs/`（service.py、models.py、identity.py、launcher.py、runner.py、catalog.py）
- 性质：**定点修订**。保留 R11 已关闭的全部设计内容，本轮只做“证明闭合”类修订。
- **本轮最高目标：证明 Fence 生效后，任何普通状态写入都不可能继续发布。**
- 边界：只新建本文件；不改代码/测试、不执行 Git 写操作、不启动真实进程、不安装依赖、不进入 B2-B；R8/R9/R10/R11 原件保留。

---

## 〇、R11 → R12 修改点对照表

| # | 评审项 | R11 的缺陷 | R12 修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** Fence 与发布的原子性 | `_gate()` 读到 `fenced=False` 后**立即释放 `_fence.lock`**，`_publish` 在其后；`_mark_poisoned` 在**释放 `self._lock` 之后**才置 fence ⇒ 存在“检查→置 fence→仍发布”的窗口 | **取消双锁**：`poison_fence` 改为**只受 `self._lock` 保护的普通布尔**；`_gate` 与 `_publish` 同处一个 `self._lock` 临界区；`_mark_poisoned` 设定 fence 的两个出口（poison 发布失败、以及递归/异常兜底）**都在持有 `self._lock` 时执行** | §2、§3.2–§3.5 |
| 2 | **P0-1** `_publish` 失败与重入 | R11 只在 §12 提了一句 MemoryError → `_mark_poisoned`，未分析重入与 lock 状态 | 给出 `_publish` 完整伪代码、`_mark_poisoned` 完整伪代码、`_mark_poisoned` 内重入 `_apply(poison)` 的语义（RLock 同线程可重入，但**禁止**再置 base）、递归深度恰为 1 的证明 | §3.6–§3.8 |
| 3 | **P0-1** 锁协议表 | 无正式表格，且 R11 的“全局顺序 `self._lock → _fence.lock`”只在文字里 | 正式锁协议表（操作 / 获取顺序 / 释放时机 / 线性化点 / 是否跨回调 / 是否跨 I/O / 可否重入 / 死锁） | §4 |
| 4 | **P0-1** 并发证明 | 只有文字 | 性质 A/B/C/D 的逐条证明，全部落到伪代码行号与锁持有范围 | §5 |
| 5 | **P0-2** T103 | 只覆盖“fence 已置后进入 `_apply`”，未覆盖 `_gate` 读 False 与 `_publish` 之间 | 新增可控暂停点协议 `_fence_probe`（生产空操作）；T103-A / T103-B 两种串行化结果 | §6、§8 |
| 6 | **P1-1** 释放异常伪代码 | §6.3 只有文字要求，§6.1 伪代码没有包裹 | 给出 `_release_quietly()` 实际代码，`except`/`else` 两处都调用；日志与异常选择规则明确 | §7 |
| 7 | **P1-2** silent gate 锁前提 | `_require_not_poisoned_silent` 依赖调用方持锁，但命名/注释/调用关系未表达 | 改为 `_writable_locked() -> bool`（locked-only 命名）+ `_fence_state_locked()`；全部调用点按持锁/不持锁分类 | §4.3 |
| 8 | **P1-3** 旧 Event 外部引用 | 只承认“可能”，未分类持有者 | 逐一列出持有者（service 槽位、R10 的 `Cancellation`、`_GuardedHandle._cancel`、launch 局部变量、测试、`stop_all` 线程），并给出“服务内部 / 外部”边界与残余风险 | §9 |
| 9 | 测试 | T103 不精确 | T103-A/B、T111–T116 十项属性 | §8 |
| 10 | 一致 | R10/R11 伪代码中 `_launch_and_settle` 的 `finally: raw = None` 不足 | R12 给出明确的 `finally`：不持有锁、不吞原异常、明确资源引用释放 | §10 |

---

## 一、总体结构与保留项

三阶段 A（锁内 O(1)）→ B（锁外 I/O）→ C（锁内 O(1)）→ 锁外 launch/wait → 结算；不可变 `ServiceState`；单次引用发布；21 个 Txn kind；`plan_planning` 三态；`FIELDS` 白名单；`_CHAIN_OK`；START/AUTH 预留与 token 所有权；阶段 A 唯一回收点；B1 六源零修改；`RunRecord` 字段不变；`TRANSITIONS` 不变；W2 已知接受风险；真实进程执行关闭。

R11 已关闭且 R12 原样保留：

| R11 关闭项 | R12 位置 |
|---|---|
| `RunningClaim` 完整定义（§2.1） | §2.2（引用，不重写） |
| START Event 生命周期异常保护（§7.2 ⓪） | §10（补 `finally`） |
| cancel/finish 线性化方案 A（§8.5） | §9.2、§9.3（补外部引用分析） |
| T84-A/B 分层（§10.2） | §8.4（保留） |
| T96 错误码规则（§5.1） | §3.9（保留） |
| edit/supersedes 规则（§3.4） | 保留，不再改动 |
| `_require_not_poisoned_silent` 定义 | §4.3（重命名为 `_writable_locked`） |

---

## 二、R11 的问题：双锁带来的真实窗口

### 2.1 R11 伪代码的逐步展开

R11 `_gate` 与 `_publish` 的实际执行序列（线程 A）：

| 步 | 动作 | 持有的锁 |
|---|---|---|
| 1 | `with self._lock:`（调用方） | `self._lock` |
| 2 | `with self._fence.lock:` → 读 `fenced` | `self._lock` + `_fence.lock` |
| 3 | 退出 `_fence.lock` | `self._lock` |
| 4 | 判断 `fenced == False` | `self._lock` |
| ... | 构造 `new` | `self._lock` |
| 5 | `_publish(new)` | `self._lock` |

线程 B（`_mark_poisoned` 的 fence 出口）：

| 步 | 动作 | 持有的锁 |
|---|---|---|
| 1 | `with self._fence.lock:` → `poison_fence = True` | `_fence.lock`（不持 `self._lock`） |

**交错**：A 完成步 3、未到步 5；B 完成步 1。A 的步 5 仍然发布。**Fence 已生效而普通写入发布**——R11 的证明在这一点上不成立。根因不是“少了一次检查”，而是**两把锁**：fence 的写只受 `_fence.lock` 保护，而读-判-发序列只受 `self._lock` 保护，二者没有共同的串行化点。

### 2.2 修订方向的取舍

| 方案 | 内容 | 评估 |
|---|---|---|
| ① 统一到 `_fence.lock` | `_publish` 时持 `_fence.lock` | 否决：普通写在每次发布时都要拿第二把锁，且 fence 写者持有期间会阻塞所有写入口；锁顺序仍需与 `self._lock` 协调 |
| ② 统一到 `self._lock` | fence 是普通布尔，只在 `self._lock` 内读写 | **采纳**：单锁 ⇒ 天然串行化；`_fence.lock` 整体删除；`_gate` 与 `_publish` 自动原子 |
| ③ 双检 + 版本号 | 发布后再查 fence、命中则回滚 | 否决：回滚本身是新的发布，违反“单一引用发布”，且需要第二把锁 |

方案 ② 满足任务 §3.2 的全部核心约束（检查与发布同一临界区、fence 设置持同一锁、锁顺序不反转、不引入非可重入重入、`_fence.lock` 不再存在）。

---

## 三、Fence 最终写入屏障（P0-1）

### 3.1 `_ServiceLocked`：fence 改为 `self._lock` 保护的状态

```python
class _FenceState:
    """Written ONLY while holding self._lock. Never read without it."""
    __slots__ = ("poison_fence", "reason")

    def __init__(self) -> None:
        self.poison_fence: bool = False   # set once, never cleared
        self.reason: str = ""
```

- **没有第二把锁**。`_fence.lock` 在 R12 中被**删除**。
- 写入点只有两个（§3.7）：`_mark_poisoned` 在 poison 发布失败时、`_mark_poisoned` 的重入兜底分支。两处都**已经持有 `self._lock`**。
- 读取点只有三个：`_gate`（持锁）、`_writable_locked`（持锁）、`_fence_state_locked`（持锁）。
- 因此 **fence 的读与写、以及 `_publish`，全部被 `self._lock` 串行化**。

### 3.2 `_gate` 与 `_apply`（最终写入屏障）

```python
def _gate_locked(self, kind: str) -> None:
    """Final write barrier. Precondition: caller holds self._lock."""
    if kind == "poison":
        return                                    # 唯一豁免（性质 C）
    if self._fence.poison_fence:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)
    if self._state.poisoned:
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)


def _apply(self, txn: Txn) -> ServiceState:
    # 前置：调用方已持 self._lock（RLock，同线程可重入）
    st = self._state

    # (0) kind / 白名单（同 R10 §3.2）
    ...                                        # 校验失败 → ArgumentError

    # (0b) Fence 最终屏障（R12：与 (4) 同一临界区）
    self._gate_locked(txn.kind)

    # (1) base 并发屏障
    if txn.base is not st:
        raise PlanStateError("the transaction was built on a stale state",
                             code=CODE_PLAN_INVALID_TRANSITION)

    # (2) 计划（同 R10 §3.3）
    ...
    # (3) 其余字段全部先构造
    ...
    # (4) 唯一发布（R12：捕获构造期 MemoryError → 置 fence → 抛出）
    try:
        new = ServiceState(...)                # 构造可能抛 MemoryError
    except MemoryError:
        self._fence_set_locked("state construction failed")   # 已持锁
        raise
    self._publish(new)
    return new


def _publish(self, new: ServiceState) -> None:
    """The single reference assignment. Precondition: caller holds self._lock."""
    try:
        self._state = new
    except MemoryError:
        # R12：不可发布 ⇒ 立即在当前线程、当前锁内设 fence
        self._fence_set_locked("state publish failed")
        raise
```

**为什么 `_publish` 失败也要 fence**：如果 `self._state = new` 失败，服务已无法前进；但 `ServiceState.poisoned` 也没能发布。fence 是唯一还能表达的“不可写”事实。它必须在**持锁**时设置（R12），否则会重现 §2.1 的窗口。

### 3.3 `_fence_set_locked`（唯一写口）

```python
def _fence_set_locked(self, reason: str) -> None:
    """Set the fence. Precondition: caller holds self._lock. Idempotent."""
    if self._fence.poison_fence:
        return
    self._fence.poison_fence = True
    self._fence.reason = reason
    logger.critical("command_service_fenced: reason=%s", reason)
```

- 不做 I/O（只写一个 bool + 一个 str），不取第二把锁，不调用外部代码 ⇒ 不会在锁内失败。
- 唯一可能失败的是 `logger.critical`（极低）；即使它抛异常，fence 已经置 True，**性质 D 仍然成立**。R12 规定 `logger.critical` 放在置位之后。

### 3.4 `_mark_poisoned` 完整伪代码（R12 版）

```python
def _mark_poisoned(self, reason: str) -> bool:
    """Publish poisoned=True, or fence. Never raises. Never recurses."""
    for attempt in (0, 1):
        try:
            with self._lock:                     # RLock：若调用方已持锁，可重入
                st = self._state
                if st.poisoned:
                    return True                  # 已经 poisoned
                if self._fence.poison_fence:
                    return False                 # 已经 fenced，不再尝试
                try:
                    self._apply(Txn(kind="poison", base=st,
                                    plan_planning="none",
                                    poisoned=True, poison_reason=reason))
                except BaseException as error:   # 含 MemoryError / PlanStateError
                    # 在 _lock 内、释放 _lock 之前设 fence（R12 核心修订）
                    self._fence_set_locked(
                        f"poison publish failed: {type(error).__name__}")
                    logger.critical(
                        "command_service_poison_failed: reason=%s error=%s",
                        reason, type(error).__name__)
                    return False
            logger.critical("command_service_poisoned: reason=%s", reason)
            return True
        except BaseException as error:           # 连 with self._lock 都失败（极端）
            logger.critical("command_service_poison_lock_failed: reason=%s "
                            "error=%s", reason, type(error).__name__)
            continue
    # 两次都连锁都拿不到：无法在锁内设 fence；退化为尽力而为（登记 R-FENCE-FALLBACK）
    self._fence_set_unlocked_fallback(reason)
    return False
```

**与 R10/R11 的差异**：

| R10/R11 | R12 | 原因 |
|---|---|---|
| `except PlanStateError: continue`（重试） | 任意异常 → 锁内 fence → 返回 False | 重试没有意义：poison 是 `plan_planning="none"`、不碰计划，`PlanStateError` 只可能是 base 变化（同线程重入）或 poisoned 已发布；两者都不需要再试 |
| fence 在 `with self._lock` **之外** | fence 在 `with self._lock` **之内** | 消除 §2.1 的窗口 |
| 失败后 `return False` | 同 | — |

**重入分析（任务 §3.3 第 2/6 条）**：

- 调用链：`_settle_running`（持 `self._lock`）→ `_mark_poisoned` → `with self._lock`（RLock 重入）→ `_apply(poison)` → `_gate_locked("poison")` → **直接 return，不取任何锁**。
- `_apply(poison)` 内部**不会**再调用 `_mark_poisoned`：`_publish` 的 `MemoryError` 分支调用的是 `_fence_set_locked`（不是 `_mark_poisoned`）。**递归深度恰为 1**（`_settle_running` → `_mark_poisoned`），不存在自递归。
- 若 `_apply(poison)` 因 `base is not st` 抛 `PlanStateError`（只有同线程两条事务交错才可能）：捕获后**不再重试**，直接 fence → 返回 False。R12 明确：**同一线程内，同一 `self._state` 上连续两条 `_apply` 之间不允许插入其他写**（§4.2 规则 W-1）。

### 3.5 `_apply(poison)` 的路径（性质 C）

| 步 | 动作 | 说明 |
|---|---|---|
| 1 | `_gate_locked("poison")` | `kind == "poison"` → 立即放行；**即使 fence 已置** |
| 2 | `txn.base is st` | poison 由 `_mark_poisoned` 在同一锁内用最新 `st` 构造，恒成立；不成立则 `PlanStateError` → 外层 fence |
| 3 | 计划段 | `plan_planning="none"` → 不碰计划 |
| 4 | `new = ServiceState(..., poisoned=True, ...)` | `MemoryError` → fence → 抛 |
| 5 | `_publish(new)` | `MemoryError` → fence → 抛 |

**结论**：fence 已置后，poison 仍可尝试发布（放行）；若它成功，`poisoned=True` 生效；若失败，fence 保持 True。**任何非 poison 事务在步 1 就被拒绝**。

### 3.6 `_publish` 失败与 `_mark_poisoned` 重入（任务 §3.3 逐条）

| # | 问题 | R12 答案 | 证据 |
|---|---|---|---|
| 1 | `_publish` 失败时是否仍持有 `self._lock` | **是**。`_publish` 的前置条件就是持锁，`_apply` 的调用方持锁 | §3.2 |
| 2 | `_mark_poisoned` 是否可能同线程重入 | **不会**。`_publish` 的失败分支调用 `_fence_set_locked`，不调用 `_mark_poisoned` | §3.2、§3.4 |
| 3 | `_gate("poison")` 是否获取 `_fence.lock` | **不再存在 `_fence.lock`**；`_gate_locked` 只读布尔 | §3.1、§3.2 |
| 4 | `_fence.lock` 是否可能在异常处理期间仍被持有 | **不存在该锁** | §3.1 |
| 5 | 非可重入锁重复获取 | 只剩 `self._lock`（RLock）；无 `threading.Lock` | §4 |
| 6 | `_mark_poisoned` 是否可能递归调用自己 | **不会**（§3.4 调用链） | §3.4 |
| 7 | poison 发布再次失败时如何设置 Fence | 在 `_mark_poisoned` 的 `except BaseException` 内、`with self._lock` 内调用 `_fence_set_locked` | §3.4 |
| 8 | Fence 设置本身发生异常 | `_fence_set_locked` 只做“判 bool → 写 True → 写 str”；`logger.critical` 在置位**之后**；若日志抛异常，fence 已 True。极端情况下 `with self._lock` 本身失败 → 两次循环后走 `_fence_set_unlocked_fallback`（登记 R-FENCE-FALLBACK，并说明其残余风险） | §3.3、§3.4 |

### 3.7 `_fence_set_unlocked_fallback`（极端兜底，诚实标注）

```python
def _fence_set_unlocked_fallback(self, reason: str) -> None:
    """Last resort: the lock itself could not be acquired twice.

    This is NOT atomic with normal publishes and cannot be. It exists
    only so that a service whose lock is broken stops rather than
    continues. Registered as residual risk R-FENCE-FALLBACK.
    """
    self._serviced = False      # 服务级“停止接受写”的粗粒度标志（见下）
    self._fence.poison_fence = True
    logger.critical("command_service_fence_fallback: reason=%s", reason)
```

- 该路径只在 `RLock.acquire()` 本身抛出（内存耗尽、解释器关闭）时才会到达；此时进程通常已经在崩溃边缘。
- **R12 不声称该路径满足性质 A/B**；它在风险表 R-FENCE-FALLBACK 中明示“不可证明，仅作停止信号”，并规定 B2-B 中若可达则改为直接 `os._exit` 类终止（待人工决策 D5）。

### 3.8 删除 `_fence.lock` 的影响面

| 位置 | R10/R11 | R12 |
|---|---|---|
| `_Fence.__init__` | `self.lock = threading.Lock()` | 无 |
| `_gate` | 取 `_fence.lock` 读 | 只读布尔（持 `self._lock`） |
| `_mark_poisoned` fence 出口 | 取 `_fence.lock` 写（**锁外**） | `_fence_set_locked`（**锁内**） |
| `_writable_locked` / `_require_not_poisoned_silent` | 取 `_fence.lock` | 只读布尔 |
| `_is_degraded` | 双锁 | 只读布尔 |
| `_settle_failure_code` | 双锁 | 只读布尔 |

### 3.9 错误码（P1-3 保留）

`_settle_failure_code()` 的判定改为在 `self._lock` 内读 `poison_fence or state.poisoned`；规则不变：degraded → `command_service_poisoned`，healthy → `command_process_failed`。T96/T102/T104 的预期保持 R11。

---

## 四、全局锁协议（任务 §3.4）

### 4.1 锁清单

| 锁 | 类型 | 作用域 | 是否跨外部回调 | 是否跨 I/O |
|---|---|---|---|---|
| `self._lock` | `threading.RLock`（基线 `service.py:184`） | 服务全部状态读写 + fence | 见 R-REENTRANT-ROOT（`_project_root` 回调在锁内，既有问题，R12 不改变） | 否（`cancel_current` 的 `Event.set` 是内存操作） |
| `_fence.lock` | — | **R12 删除** | — | — |
| 进程/管道内部锁 | `subprocess` 内部 | 与 `self._lock` 无交集 | — | 是（在 `self._lock` 之外） |

**全局锁顺序**：只有一把服务锁 ⇒ 不存在锁顺序问题。**不再存在“`self._lock → _fence.lock`”的规则**（R11 §3.2 的表格整体作废，R12 以本节替代）。

### 4.2 正式锁协议表

| 操作 | 获取锁顺序 | 锁释放时机 | 线性化点 | 可重入 | 跨回调/I/O | 死锁 |
|---|---|---|---|---|---|---|
| 普通 `_apply` | 调用方已持 `self._lock` | 由调用方 `with` 退出时 | `_publish(new)`（§3.2） | 同线程可重入（RLock） | 否 | 无（单锁） |
| poison `_apply` | 同上 | 同上 | `_publish(new)` | 同上 | 否 | 无 |
| `_mark_poisoned` | `with self._lock`（若已持则重入） | `with` 退出 | poison 发布成功；否则 `_fence_set_locked` 的布尔写 | 是（RLock） | 否 | 无 |
| `_fence_set_locked` | 无（前置持锁） | — | `poison_fence = True` | 幂等 | 否（日志在置位后） | 无 |
| `_gate_locked` | 无（前置持锁） | — | 读布尔/`st.poisoned` | — | 否 | 无 |
| `cancel_current` | `with self._lock` | `with` 退出 | `binding.event.set()`（锁内） | 是 | 否（`Event.set` 无回调，§9.3） | 无 |
| `_settle_running` | `with self._lock`，内部重入 | `with` 退出 | `_apply(finish)` 的 `_publish` | 是 | 否 | 无 |
| `_launch_and_settle` 的 launch/wait | **不持任何服务锁** | — | — | — | **是（进程 I/O）** | 无（不与 `self._lock` 交织） |
| `finish_run`（公开） | `with self._lock`（短临界区取 claim）→ 释放 → `_settle_running` 再取 | 两段 | 第二段的 `_publish` | 是 | 否 | 无 |

**规则 W-1**：同一线程在同一 `self._state` 上连续两次 `_apply` 之间，不允许插入其他写。违反只会得到 `PlanStateError`（base 变）→ 在 `_mark_poisoned` 中转为 fence（安全失败），不会静默错误。

**规则 W-2**：`_fence.poison_fence` 的**每一次读都在 `self._lock` 内**。代码审查检查项（B2-B）。

**规则 W-3**：不得在 `self._lock` 内执行任何 launcher/handle 方法、文件 I/O、身份检查、git 子进程（沿用 F4-B2-A 的阶段划分）。

### 4.3 `_writable_locked` / `_fence_state_locked`（P1-2）

R11 的 `_require_not_poisoned_silent` 依赖“调用方持锁”的隐含约定。R12 改为**命名即契约**：

```python
def _fence_state_locked(self) -> Tuple[bool, str]:
    """(fenced, reason). Precondition: caller holds self._lock."""
    return self._fence.poison_fence, self._fence.reason


def _writable_locked(self) -> bool:
    """True when writes may proceed. Precondition: caller holds self._lock."""
    if self._fence.poison_fence:
        return False
    return not self._state.poisoned


def _require_writable_locked(self) -> None:
    """Raise CODE_SERVICE_POISONED when unwritable. Holds self._lock."""
    if not self._writable_locked():
        raise PlanStateError("the service is unavailable",
                             code=CODE_SERVICE_POISONED)


def _require_not_poisoned(self) -> None:
    """Public wrappers that do NOT yet hold the lock: acquire, then check."""
    with self._lock:
        self._require_writable_locked()
```

| 函数 | 后缀/前缀 | 锁前提 | 允许的调用者 |
|---|---|---|---|
| `_fence_state_locked` | `_locked` | **必须持锁** | `_mark_poisoned`、`_settle_failure_code`、测试（持锁时） |
| `_writable_locked` | `_locked` | **必须持锁** | `cancel_current`、`finish_run`、公开写入口开头 |
| `_require_writable_locked` | `_locked` | **必须持锁** | 公开写入口（已持锁） |
| `_require_not_poisoned` | 无后缀 | **不得持锁**（内部自己取） | 仅在入口的最外层使用；**禁止**在已持锁处调用 |

- **无法在函数内可靠检查锁状态**（`RLock` 无“是否本线程持有”的公开 API；`_is_owned` 是 CPython 私有）。因此用**命名约定 + 调用点表**保证；B2-B 加代码审查检查项（规则 W-2）。
- `cancel_current` 在 fence 或 poisoned 下：`_writable_locked()` 为 False → **返回 False，不调用 `event.set()`**（任务 §6.6，T115）。

---

## 五、并发证明（任务 §3.5）

记号：`L` = `self._lock`（RLock，同线程重入）；`P(n)` = `self._publish(n)`；`F` = `self._fence.poison_fence`；`S` = `self._state`。

**前提 P0（由协议保证）**：`F` 的读与写、`S` 的读与写、`P` 全部发生在 `L` 内。

### 5.1 性质 A：Fence 后无普通写入

**命题**：若某时刻 `F == True` 已被任何线程观察到，则此后不存在普通 Txn 的 `_publish`。

**证明**：设 `F` 在 `t_f` 被写为 True（§3.3，在 `L` 内）。设某普通 Txn 的 `_apply` 在 `t_a > t_f` 进入 `L`（或已在 `L` 内）。由 P0，它在 `_gate_locked`（§3.2 步 0b）读到的是 `t_a` 时刻的 `F`。因为 `t_f < t_a` 且 `F` 单调（只从 False 变 True，永不回退——`_fence_set_locked` 幂等，且没有任何代码把它写回 False），所以读到 `True` → 抛 `PlanStateError(CODE_SERVICE_POISONED)` → 不执行 (1)–(4)。∎

- 单调性证据：`poison_fence` 的写只出现在 `_fence_set_locked` / `_fence_set_unlocked_fallback`，两处都只写 `True`；`_FenceState.__init__` 是唯一写 `False` 的地方（构造期，无并发）。

### 5.2 性质 B：检查与发布之间没有 Fence 插入窗口

**命题**：不存在“普通 Txn 在 `_gate_locked` 读到 `F == False`，随后 `F` 变为 True，该 Txn 仍然 `_publish`”的执行。

**证明**：假设存在该执行，设该 Txn 读 `F` 于 `t_r`，发布于 `t_p`，`F` 写于 `t_f`，`t_r < t_f < t_p`。由 P0：`t_r` 与 `t_p` 都在该 Txn 的 `L` 临界区内（同一 RLock 持有区间，中间没有 `with L` 的退出——§3.2 的 (0b) 到 (4) 之间没有任何释放）。`F` 的写（§3.3）也要求在 `L` 内。因此 `t_f` 也在某个 `L` 临界区内。`L` 是互斥的（跨线程），而该 Txn 从 `t_r` 到 `t_p` 一直持有 `L` ⇒ 其他线程的写 `F` 的临界区只能发生在 `t_p` 之后或 `t_r` 之前 ⇒ 与 `t_r < t_f < t_p` 矛盾。∎

**关键点**：R11 的证明在这里断裂，因为 `t_f` 只要求在 `_fence.lock` 内，与 `L` 无互斥。R12 删除了 `_fence.lock`，`t_f` 被迫进入 `L`，矛盾成立。

### 5.3 性质 C：poison 唯一豁免

**命题**：`F == True` 后，只有 `kind == "poison"` 的 Txn 能通过 `_gate_locked`。

**证明**：`_gate_locked` 的第一条语句是 `if kind == "poison": return`；其余路径在 `F` 为 True 时无条件抛异常。`_apply` 对 `txn.kind` 先做了 `TXN_KINDS` 校验（步 0），`"poison"` 是 21 个 kind 之一，其他 20 个都走拒绝分支。∎

### 5.4 性质 D：失败收敛

**命题**：poison 发布失败后，fence 设置路径不会因锁顺序、异常重入或递归而失效。

**证明**（逐分支）：

| 失败形态 | 到达位置 | fence 设置 | 是否持锁 |
|---|---|---|---|
| `ServiceState` 构造 `MemoryError` | `_apply` (4) 的 `except MemoryError` | `_fence_set_locked` | **持**（`_apply` 前置） |
| `_publish` `MemoryError` | `_publish` 的 `except MemoryError` | `_fence_set_locked` | **持** |
| `_apply` 抛其他 `BaseException` | `_mark_poisoned` 的 `except BaseException`（在 `with self._lock` 内） | `_fence_set_locked` | **持** |
| `with self._lock` 本身抛异常（两次） | 循环外 | `_fence_set_unlocked_fallback` | 不持（登记 R-FENCE-FALLBACK） |
| `logger.critical` 抛异常 | `_fence_set_locked` 内，置位之后 | 已置 | 持 |

- 不存在“先释放 `L` 再设 fence”的路径（R11 的问题）。
- 不存在第二把锁 ⇒ 无锁顺序反转。
- 递归深度 1（§3.4），无自递归。
- 唯一不可证明的是 R-FENCE-FALLBACK（`L` 本身损坏），已单列风险，不并入性质 D 的保证范围——**R12 明确声明性质 D 在“`RLock` 可正常获取/释放”的前提下成立**。∎

### 5.5 死锁分析

- 服务内只有一把锁 `L`；同线程重入由 RLock 允许；跨线程互斥。
- `_launch_and_settle` 的 launch/wait **不持 `L`**，因此进程 I/O 不会与 `L` 形成等待环。
- `cancel_current` 在 `L` 内调用 `Event.set()`：`Event.set` 只取 Event 内部的 `Condition` 锁并 `notify_all`，不等待被唤醒的线程完成任何事（CPython 语义）。没有线程会“持 Event 内部锁去等 `L`” ⇒ 无环。
- `_project_root` 回调在 `L` 内（基线既有，R-REENTRANT-ROOT）：若回调重入服务写入口，RLock 允许；若回调阻塞，`L` 被长期持有——这是既有风险，R12 不加剧（删除 `_fence.lock` 后反而少一把锁）。

---

## 六、T103 精确竞态（P0-2）

### 6.1 问题：R11 T103 够不到窗口

R11 T103 只做“fence 已置 → 进入 `_apply` → 拒绝”。它无法区分：
- 正确实现（§3.2）；
- 错误实现（R11 的双锁版本，§2.1）。

因为 R11 的错误版本在“fence 事后已置”时也会拒绝。**窗口只在“读到 False 之后、发布之前”打开**。

### 6.2 暂停点协议（`_fence_probe`）

```python
# 模块级，生产环境为空操作；测试注入可阻塞的 callable
_FENCE_PROBE: Callable[[str], None] = lambda _stage: None

def _apply(self, txn: Txn) -> ServiceState:
    ...
    self._gate_locked(txn.kind)
    _FENCE_PROBE("after_gate")        # ← 暂停点：读 F 之后、发布之前
    ...
    _FENCE_PROBE("before_publish")    # ← 第二个暂停点
    self._publish(new)
```

- 生产：`lambda` 无操作 ⇒ 无开销、无行为变化。
- 测试：替换为 `threading.Event.wait` 包装 ⇒ 精确停在“Fence 已读、未发布”。
- **B2-B 实现要求**：该钩子只在 `_apply` 内出现两处；不得在其他地方注入副作用。
- 若评审不接受生产代码中的探针：替代方案是在测试中 `monkeypatch.setattr(svc, "_publish", wrapper)` 包装发布（同样能停在“读 F 后、发布前”，因为 `_publish` 是 `_apply` 的最后一步）。R12 **优先 `_publish` 包装**（不引入生产钩子），`_FENCE_PROBE` 仅作备选，登记 D6。

### 6.3 正式 Fence 设置入口（禁止直接赋值）

T103 必须走**正式路径**。R12 提供两个可达入口：

| 入口 | 代码 | 适用 |
|---|---|---|
| 生产路径 | `_mark_poisoned(reason)`（§3.4） | 首选：与真实故障路径一致 |
| 测试专用内部入口 | `svc._fence_set_locked(reason)` **在 `with svc._lock` 内调用** | 当需要只测 fence 不测 poison 时 |

- 测试中**禁止** `svc._fence.poison_fence = True`（R11 T103 的写法，已被任务 §4 明确禁止）。
- 直接赋值不经过 `L` ⇒ 会制造 R12 不承诺的路径。

### 6.4 T103-A / T103-B

见 §8.2。

---

## 七、B/C 释放异常统一伪代码（P1-1）

### 7.1 `_release_quietly`（实际代码）

```python
def _release_quietly(self, kind: str, token: str, plan_id: str) -> None:
    """Release a reservation without ever masking the exception in flight.

    Used in `except BaseException` before `raise` and in `else` after a
    successful start. A failure here is logged at critical; it never
    replaces the original exception and never raises.
    """
    try:
        released = self._release_if_owner(kind, token, plan_id)
    except BaseException as error:
        logger.critical(
            "command_release_failed: kind=%s plan=%s token=%s error=%s",
            kind, plan_id, token, type(error).__name__)
        return
    if not released:
        # Not an error by itself: another path may have released it
        # (ABORTED txn), or the lease will be reclaimed in Phase A.
        logger.debug("command_release_skipped: kind=%s plan=%s token=%s",
                     kind, plan_id, token)
```

### 7.2 `start_run` 的实际伪代码（含两处包裹）

```python
def start_run(self, plan_id):
    phase = None
    token = None
    try:                                                   # (X)
        st = self._admit(plan_id)                          # A；fence → POISONED
        token, photo = self._reserve_start(st, plan_id)
        try:                                               # (Y)
            verdict = self._phase_b_start(photo)           # B；Exception→ABORTED
            with self._lock:
                try:                                       # (C)
                    phase = self._phase_c_start(photo, token, verdict)
                except PlanStateError:
                    raise                                  # C-①
                except Exception:                          # C-②
                    logger.exception("command_start_verify_failed")
                    raise PlanStateError(
                        "the start could not be verified",
                        code=CODE_PLAN_INVALID_TRANSITION)
        except BaseException:                              # (Z)
            self._release_quietly("start", token, plan_id) # ← 包裹，不覆盖
            raise
        else:                                              # (E)
            self._release_quietly("start", token, plan_id) # ← 包裹
    except PlanStateError:
        raise
    ...
    return self._launch_and_settle(token, plan_id, photo, phase.started_at)


def authorize(self, plan_id):
    token = None
    try:
        st = self._admit_authorize(plan_id)
        token, photo = self._reserve_auth(st, plan_id)
        try:
            verdict = self._phase_b_authorize(photo)
            with self._lock:
                try:
                    result = self._phase_c_authorize(photo, token, verdict)
                except PlanStateError:
                    raise
                except Exception:
                    logger.exception("command_auth_verify_failed")
                    raise PlanStateError(
                        "the authorization could not be verified",
                        code=CODE_PLAN_INVALID_TRANSITION)
        except BaseException:
            self._release_quietly("auth", token, plan_id)  # ← 包裹
            raise
        else:
            self._release_quietly("auth", token, plan_id)  # ← 包裹
    except PlanStateError:
        raise
    return result
```

### 7.3 规则表（任务 §5 第 1–7 条）

| # | 要求 | R12 落实 |
|---|---|---|
| 1 | `except BaseException` 中的释放不能覆盖原异常 | `_release_quietly` 内部 `except BaseException` 后 `return`；外层紧接着 `raise`（无参）重抛原异常 |
| 2 | 释放自身异常有明确日志 | `logger.critical("command_release_failed: ...")` |
| 3 | `else` 中正常释放失败的处理 | 同一函数；返回 False 时 `logger.debug`，不抛。**`else` 的失败不影响已成功的 start**（预留已由 `start` Txn 清除） |
| 4 | Fence 已生效导致释放失败时，调用者行为 | `_release_if_owner` 遇到 `CODE_SERVICE_POISONED` 仍会抛出（R11 §四）；`_release_quietly` 捕获并 critical；调用者继续 `raise` 原异常或返回成功。**预留由新实例隔离**（fence 不可清除） |
| 5 | ABORTED 已清预留后再次释放 | `st.start is None` → `_release_if_owner` 返回 False → `logger.debug`（幂等） |
| 6 | AUTH 路径同步 | §7.2 第二段与 START 同构，`kind="auth"` |
| 7 | 决策表与伪代码逐行一致 | §7.4 |

### 7.4 异常去向表（与 §7.2 行号对应）

| 行 | 位置 | 异常 | 去向 | `else` | 释放 |
|---|---|---|---|---|---|
| `(X)` | `_admit` / `_reserve_start` | `PlanStateError` | 外层 `except PlanStateError: raise` | 否 | 无 |
| `(B)` | `_phase_b_start` | `Exception` | 方法内 → `verdict=ABORTED` | — | 无 |
| `(B)` | `_phase_b_start` | `BaseException` | `(Z)` | 否 | `_release_quietly` |
| `(C-①)` | `_phase_c_start` | `PlanStateError` | `(Z)` | 否 | `_release_quietly` |
| `(C-②)` | `_phase_c_start` | `Exception`→包装 | `(Z)` | 否 | `_release_quietly` |
| `(C-③)` | `_phase_c_start` | `BaseException` | `(Z)` | 否 | `_release_quietly` |
| `(C-ABORTED)` | `_apply(start_aborted)` 后抛 | `PlanStateError` | `(Z)`（Txn 已释放 → 幂等） | 否 | `_release_quietly` |
| `(C-CANCEL)` | 正常返回 `_PhaseC(result=...)` | 无 | — | **是** | `_release_quietly`（no-op） |
| `(C-OK)` | 正常返回 `_PhaseC(result=None, ...)` | 无 | — | **是** | `_release_quietly`（no-op） |
| `(Z)` 内 | `_release_quietly` 自身 | 任意 | 捕获 → critical → 继续 `raise` | — | — |

- 与 R11 §6.1 的**唯一差异**：`(Z)` 与 `(E)` 的释放调用从裸 `_release_if_owner(...)` 改为 `_release_quietly(...)`。控制流图不变。

---

## 八、测试矩阵

### 8.1 保留（R11 全部）

T01–T72、T73–T83、T84-A/B、T85–T95、T96（码按 P1-3）、T97–T102、T104–T110 保留 R11 定义。其中：

- T102（fence 后 `_settle_running` 返回 `(None, None)`，`st is before`）——R12 下仍成立，因为 `_apply(finish)` 在 `_gate_locked` 被拒。
- T104（fence 后 emergency 不重复 poison）——R12 下 `_is_degraded()` 改为只读布尔，语义不变。

### 8.2 T103-A / T103-B（P0-2 核心）

**共用前置**：空服务；`svc` 用 fake launcher；`req` 为合法 `CommandRequest`。

**共用暂停点**：测试内 `orig = svc._publish`；替换为

```python
def paused_publish(new):
    reached.set()          # A 已读完 fence（_gate 已通过）、未发布
    release.wait(5)
    return orig(new)
```

**共同断言**：两线程 `join(timeout=5)` 均结束（无死锁）；`len(records) == 0`。

| 用例 | 1 前置 | 2 注入 | 3 入口 | 4 同步 | 5 预期返回/异常 | 6 ServiceState | 7 记录 | 8 Fence/poisoned | 9 后续写 | 10 超时 |
|---|---|---|---|---|---|---|---|---|---|---|
| **T103-A** 普通事务先发布 | 如上 | `_publish` 包装；线程 B 调 `svc._mark_poisoned("test fence")` | A: `svc.create_plan(req)` | A 在 `paused_publish` 中停住（持 `L`）→ B 启动 `_mark_poisoned`（阻塞在 `with self._lock`）→ 主线程 `release.set()` | A 返回 plan；B 返回 False/True并按 §3.4 | **1 个计划**（A 的 create 已发布）；随后 `poisoned=True`（B 在 A 释放后取锁成功） | 0 | **fence=False，poisoned=True** | `create_plan` → `command_service_poisoned` | 5s |
| **T103-B** Fence 先生效 | 如上 | 同上 | A: `svc.create_plan(req)`；B: `svc._mark_poisoned(...)` | 先让 B 在 `_apply(poison)` 的 `_publish` 上停住 → A 启动 `create_plan`（阻塞在 `L`）→ `release.set()` | A **抛** `PlanStateError(CODE_SERVICE_POISONED)`；B 成功 | **0 个计划**（A 被拒） | 0 | poisoned=True | 拒绝 | 5s |

**能区分正确/错误实现**：

| 实现 | T103-A | T103-B |
|---|---|---|
| R12（单锁） | 通过 | 通过 |
| R11（双锁，`_mark_poisoned` 锁外置 fence） | **可能失败**：若 B 在 A 停住期间完成 fence，A 仍发布，而 B 的 poison 随后也可能成功 → “fence 已置且 A 已发布”与断言 8（B 返回时 fence 不应在 A 发布之前）冲突 | 通过（R11 在 B 先完成时也会拒绝 A） |
| 任一实现中 `_gate` 读 False 后不复查 | T103-A 可能通过，T103-B **失败**（A 会在 poisoned 已发布后仍尝试发布，被 `_gate` 的 `st.poisoned` 再拒） | — |

> 注：T103-A 对 R11 的区分依赖“B 必须真的在 A 停住期间完成”。因此 T103-A 的 `_mark_poisoned` 入口用 `svc._fence_set_locked` 在 `with svc._lock` 内调用会导致 B 阻塞（正确行为）；为了**构造 R11 失败**，评审可在缺陷版本上直接比较时间戳。R12 的断言以“最终状态 + 是否被拒”为准，不依赖时序竞猜。

### 8.3 T111–T116

| 用例 | 1 前置 | 2 注入 | 3 入口 | 4 同步 | 5 预期返回/异常 | 6 ServiceState | 7 记录 | 8 Fence/poisoned | 9 后续写 | 10 超时 |
|---|---|---|---|---|---|---|---|---|---|---|
| **T111** poison 发布失败 → fence | 空服务；`before = svc._state` | `svc._apply` 包装：kind=="poison" 时抛 `MemoryError` | `svc._mark_poisoned("boom")` | 无 | 返回 **False** | `svc._state is before` | 0 | **fence=True**，poisoned=False | `create_plan`、`finish_run`、`cancel_current` 均拒绝/False | 2s |
| **T112** `_publish` 异常与重入 | 空服务 | `svc._publish` 包装：第 1 次抛 `MemoryError`，第 2 次走原实现 | `svc.create_plan(req)` | 无 | 抛 `MemoryError`（原异常） | `state` 未变 | 0 | **fence=True**（`_publish` 的 except 已置） | 拒绝 | 2s |
| | **T112-b** poison 发布时 `_publish` 抛 | 同上 | `svc._mark_poisoned("x")` | 无 | 返回 False；**不递归**（计数 `_mark_poisoned` 调用 = 1） | 未变 | 0 | fence=True | 拒绝 | 2s |
| **T113** Fence 与多入口竞争 | 空服务 | `_mark_poisoned` 在线程 B；线程 A1–A3 分别 `create_plan`/`finish_run`（未知计划）/`cancel_current` | 三线程 + B 同时启动 | `threading.Barrier(4)` | 每个 A 要么成功（在 B 之前）要么 `command_service_poisoned`/False（在 B 之后）；**不存在“B 已完成而 A 仍成功”** | 与成功次数一致的计划数 | 0 | poisoned 或 fence 之一为真 | 全部最终拒绝 | `join(5)` |
| **T114** 释放异常不覆盖原异常 | pending_confirm；`_release_if_owner` 包装为抛 `RuntimeError` | — | `svc.authorize(plan_id)`，identity 注入失败 → C 阶段抛 `PlanStateError` | 无 | **抛原 `PlanStateError`**（`is` 或 code 相等），**不是** `RuntimeError` | 计划 `pending_confirm`（未变） | 0 | 否 | 允许 | 2s |
| | **T114-b** 正常路径释放失败 | authorized | 同上包装；identity 成功 | — | `authorize` 返回成功（释放失败被 critical 记录） | 计划 `authorized` | 0 | 否 | 允许 | 2s |
| **T115** silent gate 契约 | paused 服务（poisoned=True 或 fence=True，两子例） | — | `svc.cancel_current()` | 无 | **返回 False**，且 fake Event 的 `set()` 调用次数 = 0 | 不变 | 0 | 保持 | — | 2s |
| | **T115-b** 可写时 | RUNNING | — | `cancel_current()` | True；Event.set 调用 1 次 | `cancel` 仍存在（finish 前） | 0 | 否 | — | — |
| **T116** 旧 Event 外部引用 | 第一轮 finish 后，测试保存 `handle`（fake launcher 返回的 handle）与 `photo.event` | — | 第二轮 `start_run` | 无 | 第一轮 Store 的 `set()`（经 `handle.cancel()`）不影响第二轮：`svc.cancel_current()` 只作用于第二轮 Event | 第二轮计划按自身结果终态 | 1（第二轮） | 否 | 允许 | 2s |

### 8.4 测试与伪代码逐行一致

| 测试 | 伪代码位置 |
|---|---|
| T103-A | §3.2 (0b)–(4) 同一临界区；§4.2 普通 `_apply` |
| T103-B | §3.2 步 0b 的 `poisoned` 检查 |
| T111 | §3.4 `except BaseException` → `_fence_set_locked` |
| T112 | §3.2 `_publish` 的 `except MemoryError` |
| T114 | §7.1 `_release_quietly` |
| T115 | §4.3 `_writable_locked` |
| T116 | §9 |

---

## 九、Event 外部引用生命周期（P1-3）

### 9.1 R11 已承认的事实（源码复核）

基线 `service.py:603-611`：

```python
with self._lock:
    event = self._cancel_event
event.set()                      # ← 锁外、无条件执行
if self._running is not None or self._starting is not None:
    return True
return False
```

**即使没有 runs 在飞，`event.set()` 也会执行**——这是基线的真实行为（[C]）。R11 方案 A 已把 `set()` 移入锁内且只在 `st.cancel` 非空时执行，服务自身不再有“finish 后再 set”的路径。

### 9.2 谁能持有旧 Event（任务 §7 第 1–3 条）

| 持有者 | 如何获得 | finish 后是否存活 | 能否调用 `set()` | 分类 |
|---|---|---|---|---|
| `ServiceState.cancel.event` | `start` Txn 发布 | **否**：`finish` Txn 置 `cancel=None`；旧 `ServiceState` 若无其他引用即被回收 | 不能（已从服务状态摘除） | 服务内部 |
| `_Photo.event` | `_phase_c_start` 的局部 `photo` | 是，直到 `start_run` 返回 | 是（`photo.event.set()` 可被任意代码调用） | 服务内部（调用栈） |
| `_GuardedHandle._cancel` | `launcher.py:232` `self._cancel = cancel_event` | 是，直到 handle 被回收 | 是（`handle.cancel()` → `self._cancel.set()`，`launcher.py:268-270`） | 服务内部（handle） |
| `start_run` 的局部 `handle` | `_launch_and_settle` 的局部 | 是，直到 `_launch_and_settle` 返回 | 是（`_best_effort_cancel_guarded(handle, ...)`，§10） | 服务内部（调用栈） |
| `_GuardedHandle.wait` 的轮询循环 | `launcher.py:287` `self._cancel.is_set()` | 仅 wait 期间 | 否（只读） | 服务内部 |
| 调用方（测试、UI） | 间接：通过 `photo`/`handle` 的测试注入 | 是 | 是 | **外部** |
| `stop_all` 的调用线程 | 只调 `cancel_current`，不持 Event | — | 否 | 服务内部 |

**结论**：服务内部持有者全部在 `_launch_and_settle` / `start_run` 的调用栈上，或已从状态摘除；没有任何**长生命周期**对象（如注册表、缓存）持有旧 Event。**第三方线程**没有获得 Event 的公开 API。

### 9.3 外部 `set()` 是否影响新一轮（任务 §7 第 4–7 条）

| 问题 | 答案 |
|---|---|
| 外部旧 Event 的 `set()` 能否影响新一轮 | **不能**。新一轮 `start_run` 在 `service.py:461` 处 `threading.Event()` 新建（[C]）；R10/R11 设计保持“每次 start_run 局部新建”。旧对象与新对象无共享字段（`threading.Event` 只有 `_cond/_flag` 两个实例属性）。 |
| 新一轮 start 是否始终用全新 Event | **是**（E2 不变量） |
| 旧 Event 与新 Event 是否共享状态 | **否**（实例属性各自独立） |
| 是否存在其他等待者 | 只有 `_GuardedHandle.wait` 的轮询循环，它在旧 run 结束后退出（`_join_readers` 后返回）；等待者数量 ≤ 1 |
| 旧 Event 被 set 后会发生什么 | 无等待者 → 纯内存写 `_flag=True`，无副作用 |

### 9.4 内外边界与残余风险

| 行为 | 是否服务承诺 | 说明 |
|---|---|---|
| 服务自身在 finish 后 set 旧 Event | **不承诺**（R12 方案 A 已消除） | `set()` 只在 `cancel_current` 的锁内、对当时的 `st.cancel` 执行 |
| 外部代码经 `photo`/`handle` set 旧 Event | **不承诺无害**，登记 **R-STALE-EVENT-EXTERNAL** | 当前所有持有者都在调用栈内；若 B2-B 引入缓存/注册表持有 Event，必须重新评估 |
| 旧 Event 被外部 set 影响新一轮 | **可证明无影响**（§9.3） | 由“每轮新建 + 无共享”保证 |

R12 明确：**区分“服务内部行为”（可证明）与“外部持有者行为”（不承诺，单列风险）**，不再使用“无害”这类概括词。

### 9.5 `cancel_current` 的锁顺序（任务 §9 第 9 条）

`cancel_current` 只取 `self._lock`，不取任何其他锁；`Event.set()` 取 Event 内部 `Condition` 锁。没有线程会持 Event 内部锁去等 `self._lock`（`_GuardedHandle.wait` 只在 `is_set()` 读 `_flag`，不持服务锁）⇒ 无环。

---

## 十、`_launch_and_settle` 的 finally（一致项）

R10/R11 的 `finally: raw = None` 不够：`photo`（含 Event）与 `handle`（含 Event）在函数返回后仍被局部引用直到帧销毁，但它们**不会**因此可被外部拿到。R12 明确：

```python
def _launch_and_settle(self, token, plan_id, photo, started_at):
    handle = None
    try:
        try:
            event = _require_start_event(photo)     # P0-2：在 try 内
            handle = self._launcher.launch(..., cancel_event=event)
            ...
        except Exception as error:
            ...
        finished, record = self._settle_running(...)
        ...
        return finished, record
    except BaseException as exc:
        ...                                          # 见 R11 §7.2 ⑥
        raise
    finally:
        # 不持锁、不抛、不吞原异常
        handle_ref, handle = handle, None            # 断开局部强引用
        photo = None
        if handle_ref is not None:
            logger.debug("command_launch_released: plan=%s", plan_id)
```

- `finally` 中**不调用**任何 launcher/handle 方法（`cancel`/`wait` 已在 ⑥ 完成）。
- 不改变异常传播（`finally` 无 `return`/`raise`）。

---

## 十一、调用关系（更新）

```
公开写入口
   │  with self._lock → _require_writable_locked()
   └──→ _apply
            (0) kind/白名单
            (0b) _gate_locked(kind)      ← 最终写入屏障（poison 豁免）
            (1) base
            (2) 计划   (3) 字段
            (4) ServiceState(...)  ← MemoryError → _fence_set_locked（持锁）
                _publish(new)      ← MemoryError → _fence_set_locked（持锁）

_mark_poisoned
   with self._lock
       _apply(poison) 成功 → return True
       失败 → _fence_set_locked（持锁）→ return False

cancel_current
   with self._lock → _writable_locked()? → st.cancel.event.set()（锁内）

start_run
   _admit → _reserve_start → _phase_b_start（锁外）
   → _phase_c_start（锁内）
   → except BaseException: _release_quietly(...) ; raise
   → else: _release_quietly(...)
   → _launch_and_settle（不持锁；⓪–⑥；finally 断开引用）

finish_run
   with self._lock: gate + 取 claim
   → _settle_running（再取锁）
```

| 核对 | 结论 |
|---|---|
| 所有持久写经 `_apply` | ✅ |
| Fence 在 `_apply` 内生效，且与 `_publish` 同锁 | ✅ §3.2 |
| fence 唯一写口 `_fence_set_locked`，持锁调用 | ✅ §3.3 |
| 服务内单锁（RLock） | ✅ §4.1 |
| `poison` 唯一豁免 | ✅ §5.3 |
| 释放异常不覆盖原异常 | ✅ §7.1 |
| Event 在锁内 set，唯一入口 `cancel_current` | ✅ §9.5 |
| 错误码一致性 | ✅ §3.9 |

---

## 十二、源码只读核对（任务 §9）

标记：**[C]** 源码确认；**[D]** 设计推导；**[U]** 未核实；**[B]** B2-B 验证。

| # | 核对项 | 证据 | 结论 |
|---|---|---|---|
| 1 | `_publish` 的实际异常传播 | 基线无 `_publish`；`self._state = ...` 类赋值在本代码库中不存在（基线直接改 `_plans`/`_running` 等可变容器，`service.py:231`、`:432`、`:508-513`、`:584-593`） | [C] 基线无对应实现；R12 的 `_publish` 是 [D] |
| 2 | `_mark_poisoned` 调用点 | 基线无此函数；R12 调用点：`_settle_running`（判定 3/4、循环结束）、`_emergency_settle` | [D] |
| 3 | `_publish` 失败时锁持有 | R12 规定前置持锁；基线无 `_publish` 故无实证 | [D] |
| 4 | RLock 重入路径 | `self._lock = threading.RLock()`（`service.py:184`，[C]）；`_settle_running`/`finish_run`/`_mark_poisoned` 在已持锁时再次 `with self._lock` | [C]（基线）/[D]（R12） |
| 5 | `_fence.lock` 获取/释放 | **R12 删除**；R10/R11 的读/写位置见其 §8.1、§8.3 | [D] |
| 6 | `_apply` 全部调用者 | 基线无 `_apply` | [D] |
| 7 | `_settle_running` ↔ `_emergency_settle` | R12：`_launch_and_settle` ⑥ → `_emergency_settle` → `_settle_running`；`finish_run` → `_settle_running` | [D] |
| 8 | Event 真实持有者 | 服务槽位 `service.py:201/513`；`Cancellation`（R10 设计）；`_GuardedHandle._cancel`（`launcher.py:232`）；`handle.cancel()` 调 `self._cancel.set()`（`launcher.py:268-270`）；`wait` 轮询 `is_set()`（`launcher.py:287`）；`launch(cancel_event=...)` 参数（`launcher.py:356`、`service.py:527`） | [C] |
| 9 | `cancel_current` 与 finish 的锁顺序 | 基线：`cancel_current` 取锁读 Event、**锁外** `set()`、再读 `_running`/`_starting`（`service.py:603-611`）；`finish_run` 在同一 `with self._lock` 内清 `_starting`/`_running` 并 append（`service.py:581-598`） | [C] |
| 10 | T103 同步点可注入性 | `_publish` 是方法 ⇒ 测试可 `monkeypatch`；fake launcher 已在 `test_command_runner.py` 使用 | [B]（实现细节） |
| 11 | 模块级 `_FENCE_PROBE` 必要性 | 若采用 `_publish` 包装则不需要 | [D]，待 D6 决策 |
| 12 | `identity_default` 的 `codes/notes` 构造 | 未逐行核对（沿用 R11 [U]） | [U] → T100 |

---

## 十三、风险与待人工决策

| # | 风险 | 状态 |
|---|---|---|
| R-FENCE-FALLBACK | `RLock` 自身不可获取时，`_fence_set_unlocked_fallback` 不满足性质 A/B | **保留**，不并入保证；建议 B2-B 改为终止进程（D5） |
| R-STALE-EVENT-EXTERNAL | 外部持有者（`photo`/`handle`）可在 finish 后 set 旧 Event | **保留**；当前无长生命周期持有者，B2-B 不得新增 |
| R-CLAIM-TEST-21 | `test_21` 直写 `svc._starting` | 保留（R11） |
| R-B1-STARTED-AT | `finish_run` 默认 `claim.started_at` vs 基线 `_now()` | 保留（R11） |
| R-SUPERSEDE-MULTI | 一旧计划只被一个计划 supersede | 保留（R11） |
| R-CANCEL-LOCK-HOLD | `Event.set()` 在服务锁内 | 保留；等待者 ≤ 1 |
| R-REENTRANT-ROOT | `_project_root` 回调在锁内 | 保留；R12 删锁后少一把锁 |
| R-ENTRY-CALLABLE | `ProgramEntry.arg_checker` | 保留 |
| R-CLOCK | 墙钟回退 | 保留 |
| R-TOCTOU-W2 | 复验→exec | 保留 |
| R-LAUNCH-RESOURCE | launch 异常时进程状态未知 | 保留 |
| R13 | 0xC0000409 | 保留 |

**待人工决策**：

- D5：`_fence_set_unlocked_fallback` 是否改为进程终止。
- D6：T103 暂停点用 `_publish` 包装（推荐）还是模块级 `_FENCE_PROBE`。
- D1 / D3 / D4：沿用 R11（`reclaim` 不拆；`edit_args` 两 Txn；`_starting` 兼容属性）。

---

## 十四、R11 问题关闭状态

| R11 问题 | R12 关闭 | 位置 |
|---|---|---|
| `_gate` 读后释放 `_fence.lock`，`_publish` 在其后 | ✅ 双锁删除，同锁 | §2、§3.1–§3.2 |
| `_mark_poisoned` 锁外置 fence | ✅ 锁内置 fence | §3.4 |
| `_publish` 失败未分析 | ✅ `_publish` + `_fence_set_locked` | §3.2、§3.6 |
| 锁协议仅文字 | ✅ 正式表 | §4.2 |
| 性质 A–D 仅文字 | ✅ 逐条证明 | §5 |
| T103 未覆盖窗口 | ✅ T103-A/B + 暂停点 | §6、§8.2 |
| 释放异常伪代码未落地 | ✅ `_release_quietly` | §7 |
| silent gate 锁前提隐含 | ✅ `_writable_locked` 命名约定 + 调用点表 | §4.3 |
| 旧 Event 外部引用未分类 | ✅ 持有者表 + 边界 | §9 |
| `_launch_and_settle` `finally` 不足 | ✅ 明确 finally | §10 |

R11 已关闭项（`RunningClaim`、Event 保护、方案 A、T84、T96、edit/supersedes）**原样保留**（§一）。

---

## 十五、工作区与边界

- 只新建 `docs/reports/F4_B2_B1_TECH_DESIGN_R12.md`；R8–R11 保留。
- 未修改 `app/`、`tests/` 或其它源码；未执行 Git 写操作；未启动真实进程；未安装依赖；未进入 B2-B。
- 本轮伪代码均为**设计**，不代表已实现或已通过测试。

（工作区条目数、md5 门禁、stash、HEAD 在最终汇报中给出。）

**停止**：不自行宣布设计通过，不进入 B2-B，等待人工独立评审。

**验收标准（任务 §十二）**：Fence 的设置、普通事务的检查、状态发布三者具有明确、不可绕过的串行化关系——本文件以 §4.1“服务内单锁”+ §5.2 性质 B 的互斥矛盾证明给出。
