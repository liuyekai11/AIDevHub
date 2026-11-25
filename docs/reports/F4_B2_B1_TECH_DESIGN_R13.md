# F4-B2-B1 技术设计 R13：锁与身份验证架构优化（R12 独立评审定点修订）

- 日期：2026-11-19
- 依据：R12 + R12 独立评审（T103-A 不能复现 R11 窗口 / 锁内日志 / `_release_quietly` 日志异常 / `finally` 引用释放 / T112 注入无效 / 性质前提边界）
- 代码基线（只读）：`app/projects/command_runs/`（service.py、models.py、identity.py、launcher.py、runner.py、catalog.py）
- 性质：**定点修订**。**不推翻 R12 的单锁 Fence 架构**；本轮只修测试有效性、日志与异常边界、引用生命周期、证明前提。
- 边界：只新建本文件；不改代码/测试、不执行 Git 写操作、不启动真实进程、不安装依赖、不进入 B2-B；R8–R12 原件保留。

---

## 〇、R12 → R13 修改点对照表

| # | 评审项 | R12 的缺陷 | R13 修订 | 位置 |
|---|---|---|---|---|
| 1 | **P0-1** T103-A 无效 | A 在 `_publish` 内暂停时**已持 `self._lock`**，B 的 `_mark_poisoned` 必然阻塞在同一把锁 ⇒ 单锁实现与双锁实现在该测例下表现相同，**不能区分** | 拆成 (a) **缺陷版本回归测试**（在 R11 双锁实现上确定性复现窗口，用锁替代物精确控制交错）与 (b) **正确版本并发测试**（证明单锁下该交错不可构造）；明确二者边界，并说明在 R12 实现上无法复现该交错**正是正确性证据** | §3 |
| 2 | **P1-1** 锁内日志 | `_fence_set_locked` 在持锁时 `logger.critical`；`_mark_poisoned` 在 `with self._lock` 内两处 `logger.critical`；`_settle_running` 在锁内 `logger.exception`（沿基线 `service.py:596`）；`_release_if_owner` 在锁内 `logger.error` | **`logger` 的每一次调用都在 `self._lock` 之外**；`_fence_set_locked` 只写状态、返回原因字符串；日志一律在 `with` 退出后、用**安全日志包装**输出；给出“关键状态记录 / 尽力而为诊断”两类清单 | §4 |
| 3 | **P1-2** `_release_quietly` 日志异常 | `except BaseException: logger.critical(...); return` —— 若 `logger.critical` 自身抛出，异常逃出函数并覆盖原异常 | `_safe_log(fn, *args)` 安全包装（内层 `except BaseException: pass`）；释放路径**只**经 `_safe_log`；给出行为表与异常边界 | §5 |
| 4 | **P1-3** `finally` 引用释放 | `handle_ref, handle = handle, None` —— `handle_ref` 仍持有对象，**没有断开引用**，且引入了额外局部强引用；`photo = None` 只断一个；`event`/`raw` 未处理 | `finally` 中**不引入新局部**，直接 `handle = None; photo = None; event = None; raw = None`；并区分“函数局部引用 / 对象回收 / 外部持有者”三个层次 | §6 |
| 5 | **P1-4** T112 注入无效 | 包装 `_publish` 并在调用原实现**之前**抛 `MemoryError` ⇒ `_publish` 的 `except MemoryError` 分支**从未执行** | 给出**真正进入** `_publish` 受保护区**之后**的注入点（包装 `ServiceState` 订阅式不可行 → 采用“替换实例的 `__setattr__` 代理”或“`_store_state` 单点赋值 + 注入其目标”），两种方案逐一评估可行性与局限 | §7 |
| 6 | **证明边界** | 性质 A/B 的表述未显式排除 `_fence_set_unlocked_fallback`；`_serviced=False` 从未被写入屏障读取，却写得像一种保护 | 性质 A/B/D 全部显式限定在“`self._lock` 正常获取/释放”前提；fallback **不满足** A/B，只作“停止信号”，且 `_serviced` 未被任何屏障读取 ⇒ **删除该标志，不宣称任何保护** | §8 |
| 7 | 一致性 | — | 全局一致性检查表（11 项） | §9 |

---

## 一、保留项（R12 已关闭，R13 原样保留）

| 保留内容 | R12 位置 | R13 状态 |
|---|---|---|
| 单锁 Fence 架构（`_fence.lock` 删除、`poison_fence` 只受 `self._lock` 保护） | §3.1 | **保留** |
| `_gate_locked()` 与 `_publish()` 同处一个 `self._lock` 临界区 | §3.2 | **保留** |
| `_mark_poisoned()` 在锁内设置 Fence | §3.4 | **保留**（只把日志移出锁） |
| 21 个 Txn kind、`RunningClaim`、START/AUTH 预留与 token 所有权 | R10/R11 | **保留** |
| T84-A/B 分层、T96 错误码规则、edit/supersedes 规则 | R11 | **保留** |
| Event 生命周期与 cancel/finish 方案 A | R11 §8.5、R12 §9 | **保留** |
| B/C 阶段异常处理、`_release_quietly` 的结构 | R12 §7 | **保留结构，补日志安全** |
| 风险登记 R-FENCE-FALLBACK、R-STALE-EVENT-EXTERNAL 等 | R12 §13 | **保留并修订措辞** |

---

## 二、R11 缺陷交错的精确描述（P0-1 的第 1 条要求）

### 2.1 交错（双锁实现，按 R11 §3.2/§3.4/§8.3 的伪代码）

设线程 A 执行一次普通 `_apply`（例如 `create`），线程 B 执行 `_mark_poisoned`。R11 的代码是：

- `_gate`：`with self._fence.lock: fenced = F`（**读完即释放**）
- `_publish`：在 `self._lock` 内
- `_mark_poisoned`：poison 发布失败后，**退出 `with self._lock`**，再 `with self._fence.lock: F = True`

| 步 | A（普通写） | B（poison 失败） | `F` | 谁持 `self._lock` |
|---|---|---|---|---|
| 1 | `with self._lock` 进入 | — | False | A |
| 2 | `_gate`：读 `F=False`，退出 `_fence.lock` | — | False | A |
| 3 | 构造 `new`（仍在锁内） | — | False | A |
| 3′ | — | 自己的 poison `_apply` 失败 → 退出 `with self._lock` | False | 无 |
| 4 | `_publish(new)` ← **发布普通事务** | — | False | A |
| 4′ | — | `with self._fence.lock: F=True` | **True** | 无 |
| 5 | 退出 `self._lock` | — | True | 无 |

**注意步序**：在双锁实现里，B 设置 `F` 不需要 A 的锁，所以 `t_f` 可以落在 **A 的 `_gate` 之后、`_publish` 之前**；或者更糟——落在 **A 发布之后**（这时 A 的发布“先于”fence，属于合法的串行化），但**调用者观察到的顺序**可以是 `F=True` 先被别的线程看到，而 A 的普通发布随后才可见。

**真正不可接受的那种交错**（评审要求复现的）是：

1. B 的 poison 发布失败；
2. B 释放 `self._lock`；
3. B **尚未**设置 Fence；
4. A 获取 `self._lock`，读到 `F=False`；
5. B 在锁外设置 `F=True`；
6. A 仍然发布普通事务。

**为什么它不可接受**：从“服务已宣布不可写”到“普通写仍可见”之间没有任何同步边界。任何在步 5 之后读取 `F` 的观察者都会相信服务已停止写入，但步 6 的发布随后出现——性质 A 被违反。

### 2.2 单锁实现下该交错为何不可能

R12（及 R13）中，`F` 只能在持有 `self._lock` 时写（`_fence_set_locked` 的前置条件）。因此：

- 步 2（B 释放锁）与步 5（B 写 F）**之间必然还有一次加锁**，即步 5 实际必然发生在“B 再次进入 `self._lock`”之后。
- 而步 4（A 读 F）也要求持 `self._lock`。
- 两者互斥 ⇒ 不可能出现“A 读 F 时 B 已退出锁但尚未写 F”。

**这正是 R13 要在测试层面证明的东西**：在正确实现上，该交错**不可构造**（T103-C）；在缺陷实现上，该交错**可确定性复现**（T103-REG）。

---

## 三、T103 重做（P0-1）

### 3.1 分类

| 测例 | 目标实现 | 目的 | 是否在 R12/R13 主测试集 |
|---|---|---|---|
| **T103-REG** | **R11 双锁实现**（测试夹具中重建该实现） | 确定性复现 §2.1 交错，证明“该测试能抓到缺陷” | 缺陷回归夹具，独立文件/标记 |
| **T103-A** | R13 单锁实现 | 普通事务**先**完成发布，随后 fence/poison 生效 | ✅ 主测试集 |
| **T103-B** | R13 单锁实现 | fence/poison **先**生效，普通事务被拒 | ✅ 主测试集 |
| **T103-C** | R13 单锁实现 | 用正确实现的**同一种交错尝试**构造 §2.1，断言**无法构造**（B 必然在 A 释放锁之后才写 F） | ✅ 主测试集（新增，替代 R12 T103-A 的“证明职责”） |

### 3.2 T103-REG：缺陷版本回归（确定性）

**被测对象**：测试夹具里的**最小双锁复刻**（不是生产代码），逐行照抄 R11 §3.2/§3.4 的形状：

```python
class _R11DoubleLockReplica:
    """A minimal replica of R11's gate: two locks, fence read released early."""

    def __init__(self):
        self.lock = threading.RLock()
        self.fence_lock = threading.Lock()
        self.poison_fence = False
        self.state = []                     # 一个列表即可代表“已发布”
        self.hooks = {}                     # 测试注入

    def gate(self):
        with self.fence_lock:
            return self.poison_fence

    def apply(self, item):
        with self.lock:
            if self.gate():                 # 读 F，释放 fence_lock
                raise RuntimeError("poisoned")
            self.hooks["after_gate"]()      # ← 暂停点（A）
            self.state.append(item)

    def mark_poisoned_failed(self):
        with self.lock:
            pass                            # poison 发布失败（空）
        self.hooks["before_fence"]()        # ← 暂停点（B1）
        with self.fence_lock:
            self.poison_fence = True
        self.hooks["after_fence"]()         # ← 暂停点（B2）
```

**交错构造（Barrier × 3，全程确定性，无 sleep）**：

| 时刻 | 线程 A（`apply`） | 线程 B（`mark_poisoned_failed`） | 同步原语 |
|---|---|---|---|
| ① | 进入 `with self.lock`，`gate()` 读到 False | — | — |
| ② | `after_gate` 钩子 `a_paused.set(); b_may_run.wait()` | — | `a_paused`(Event) |
| ③ | — | 进入 `with self.lock`，**阻塞**（A 持锁）；`b_may_run.set()` 已在钩子里 | — |
| ④ | 钩子继续：`release.wait()` | — | — |
| ⑤ | 主线程：`release.set()` → A `state.append` → 退出锁 | B 获得锁，空发布，退出锁 | — |
| ⑥ | — | `before_fence` 钩子 `b_paused.set(); a2_may_run.wait()` | `b_paused`(Event) |
| ⑦ | （A 已退出；此时启动 A2 线程再调一次 `apply`）A2 进入锁、读到 False、停在 `after_gate` | — | `a2_paused`(Event) |
| ⑧ | 主线程：`a2_may_run.set()` → B 写 `F=True` | — | — |
| ⑨ | A2 继续 → `state.append("leaked")` | — | — |

**在双锁复刻上，步 ⑨ 会成功**（`len(state) == 2` 且 `F is True`）——这就是缺陷被复现。

> 说明为什么必须用 A2 而不是 A：A 在 `_publish` 前持锁，B 只能在 A 之后写 F，这是**合法**的串行化（A 先、B 后）。缺陷只在“B 已退出锁但未写 F”的窗口里被**另一个**写者抓住。因此回归测试必须有两个连续写入者。这也是 R12 T103-A 无效的根本原因：它只有一个写者落在窗口内，而该写者又自己持锁。

**局限（必须写明）**：

1. 该测试测的是**复刻**，不是 R11 的历史代码（R11 是文档，没有可执行实现）。因此它的效力是“证明测试设计能抓到该缺陷形态”，不是“证明 R11 在 2025 年曾经出过线上错误”。
2. 复刻故意只保留与本交错相关的部分（gate / 发布 / fence），不包含 R11 的 Txn 体系；结论只能外推到“R11 的 gate/fence 形状”。
3. 该测例**不进入**主测试集（主测试集只测 R13 实现）；标记 `@pytest.mark.defect_replica`，随 R13 一起评审。

### 3.3 T103-A（R13 实现：普通写先发布）

**断言目标**：在单锁实现里，普通写与 fence 之间存在**明确的串行化**——要么普通写先完成，要么被拒；不存在“fence 生效后普通写仍发布”。

| 项 | 内容 |
|---|---|
| 前置 | 空服务（`poisoned=False`，`F=False`）；fake launcher |
| 同步 | A 线程调 `create_plan`；A 在 `_publish` 的**包装前缀**（进入 `_publish` 后、赋值前）`a_paused.set()`，再 `release.wait(5)`；主线程在 `a_paused` 后启动 B 线程调 `_mark_poisoned("test")`；B 必然阻塞在 `with self._lock`（因为 A 持锁）；主线程 `release.set()` |
| 恢复顺序 | A 先发布并释放锁 → B 获得锁发布 poison |
| 预期 | A 返回 plan；B 返回 True |
| ServiceState | `plans == {A.plan_id}`；`poisoned is True` |
| 记录 | 0 |
| 功能态 | `F=False`，`poisoned=True` |
| 后续写 | 拒绝，`CODE_SERVICE_POISONED` |
| 超时 | 两线程 `join(5)`；`event.wait(5)` 全部返回 True（否则 fail 并打印“疑似死锁”） |

**能区分什么**：A 必须先于 B 完成（B 被锁阻塞）。若某实现让 B 绕过锁先写 F，A 会抛 `command_service_poisoned`——测例仍“通过”但走的是 B 分支，因此**必须额外断言 `A.returned_plan is not None` 且 `F is False at the moment A returned`**（后者由 A 的返回值后主线程读 `_fence_state_locked` 在锁内读取）。

### 3.4 T103-B（R13 实现：fence 先生效）

| 项 | 内容 |
|---|---|
| 前置 | 同上 |
| 同步 | B 线程先进入 `_mark_poisoned`，在 `_publish`（poison）的包装前缀暂停（持锁）；A 线程调 `create_plan`（阻塞在锁）；主线程 `release.set()` |
| 预期 | B 发布 poison 成功（`poisoned=True`）；A 抛 `PlanStateError(CODE_SERVICE_POISONED)` |
| ServiceState | `plans == {}` |
| 记录 | 0；`F=False`，`poisoned=True` |
| 后续写 | 拒绝 |

### 3.5 T103-C（R13 实现：交错不可构造）——**新增，替代 R12 T103-A 的证明职责**

**目的**：直接针对 §2.1 的六步，断言在正确实现上**无法构造**。

| 项 | 内容 |
|---|---|
| 设计 | 在 A 的 `_publish` 包装前缀处暂停（A 持 `self._lock`）；B 调 `_mark_poisoned`；断言：① B **尚未**写入 F（在 B 返回前轮询 `F` 必须为 False）；② A 恢复后发布成功；③ 之后 B 返回，F 或 `poisoned` 之一为真；④ **整个过程中不存在“F 已为 True 但 A 后来才发布”的窗口**——通过在发布前后各读一次 `F` 并在锁内读取来验证 |
| 关键断言 | `B_finished_before_A_publish is False`（用 `b_done` Event 与 A 的发布时刻比较）；若为 True 则 fail |
| 补充断言 | 即使把 A 的暂停延长到 5 秒，B 也只能在 A 释放后写 F（因为 B 卡在 `with self._lock`）——这一步**就是单锁的证据** |
| 局限 | 本测例只能证明“在单锁实现上该交错不可构造”；它**不能**证明“任何单锁实现都不可构造”（后者由 §8 的性质 B 数学证明承担）。**两者互补，不可互相替代** |

### 3.6 覆盖边界（任务 §二 P0-1 第 6 条要求）

| 问题 | 答案 |
|---|---|
| 能否在 R13 实现上通过生产路径确定性构造 §2.1 交错？ | **不能，且不该能**。构造成功即说明实现有缺陷。这也意味着“绿色通过”本身是弱证据，真实证据是 T103-C 的**不可构造**断言 + §8 的证明。 |
| 那 T103-C 是不是“用一个测不过的东西当测试”？ | 不是：T103-C 测的是“B 在 A 发布前无法完成”，这是一个**可执行的正面断言**（`b_done.is_set() is False`），失败会真实变红。 |
| 缺陷版本怎么办 | T103-REG 用复刻确定性复现（§3.2），并把复刻当作“测试有效性自检”。 |
| 有没有更接近生产路径的办法 | 有：把 `_mark_poisoned` 的实现替换为“故意在锁外写 F 的变体”（monkeypatch 到实例上），再跑 T103-C —— 此时 `b_done.is_set()` 会变 True，测例变红。**R13 采此作为 T103-C 的“阴性对照”**：同一测例在正确实现上绿、在锁外写 F 变体上红。这比复刻更接近真实信号路径。 |

**阴性对照设计（T103-C-neg）**：

```python
def broken_mark_poisoned(self, reason):          # 测试内定义
    with self._lock:
        st = self._state
    # 故意：退出锁后再写 F —— 模拟 R11 缺陷
    self._fence.poison_fence = True
    return False

monkeypatch.setattr(svc, "_mark_poisoned", broken_mark_poisoned)
# 跑 T103-C 的同一时序
assert b_done.is_set() is True        # 缺陷被触发
assert len(svc.open_plans()) == 1     # 普通写已泄漏
```

R13 要求 T103-C 与 T103-C-neg **成对存在**，任何一侧缺失都视为测试不完整。

---

## 四、锁内日志全面清理（P1-1）

### 4.1 基线现状（源码证据）

| 位置 | 持锁？ | 日志 |
|---|---|---|
| `service.py:221-237` `create_plan` | **是**（`with self._lock` 内 `logger.info` 于 `:232`） | 锁内 |
| `service.py:317-373` `authorize` | **是**（`:342`、`:355`、`:369` 都在锁内；且 `:350` 在锁内调 `self._identity.inspect(...)`） | 锁内 |
| `service.py:407-436` `edit_args` | **是**（`:434` 在锁内） | 锁内 |
| `service.py:487` `start_run` 拒绝分支 | **是** | 锁内 |
| `service.py:571-598` `finish_run` | **是**（`:596` 在锁内） | 锁内 |
| `service.py:534` `command_launch_failed` | 否（lock 外） | 锁外 ✅ |
| `service.py:542` `starting_guard_cleared` | 否（`with` 退出后） | 锁外 ✅ |
| `service.py:547` `run_completed` | 否 | 锁外 ✅ |
| `service.py:609` `cancel_requested` | 否（R11 方案 A 后移到锁外） | 锁外 ✅ |
| `service.py:694` `project_root_for failed` | **是**（在 `_project_root` 内，被 `create_plan`/`authorize`/`start_run` 的锁内调用） | 锁内 |
| `service.py:769` `authorization_superseded` | **是**（`_expire_previous_authorization` 在锁内被调） | 锁内 |
| `service.py:844` `git config audit failed` | **是** | 锁内 |

**结论**：基线有 **8 处**锁内日志（`[C]`）。R12 的 `_fence_set_locked` / `_mark_poisoned` / `_settle_running` 沿用了同样的坏形态（`[D]`）。

### 4.2 R13 规则

| 规则 | 内容 |
|---|---|
| **L-1** | `with self._lock:` 的 **`with` 体内不得出现 `logger.*`**（含 `logger.debug`）。代码审查检查项。 |
| **L-2** | 锁内需要记录的**事实**，先写入局部变量或返回值，`with` 退出后统一输出。 |
| **L-3** | `_fence_set_locked` **只写状态、返回原因**，不做任何 I/O。 |
| **L-4** | 所有日志输出在 R13 的“故障路径”上必须经 `_safe_log`（§5），因为此时日志 Handler 可能已损坏。 |
| **L-5** | 正常路径的日志可直调 `logger`（不在持锁状态、不在 `BaseException` 处理中）；但 R13 **建议**统一经 `_safe_log`，理由见 §5.4。 |

### 4.3 日志分类（任务 P1-1 第 6 条）

| 类别 | 定义 | 失败时行为 | 示例 |
|---|---|---|---|
| **关键状态记录** | 服务进入不可恢复状态的事实 | **不因日志失败而丢失状态**：先置状态，再 `_safe_log`；日志失败只意味着“没有留痕”，状态仍成立 | `command_service_poisoned`、`command_service_fenced`、`command_release_failed`、`command_service_fence_fallback` |
| **尽力而为诊断** | 帮助排障但不改变控制流 | `_safe_log` 吞掉异常 | `command_settle_failed`、`command_launch_failed`、`command_plan_created`、`command_release_skipped` |

**R13 明确**：没有任何一条日志是“必须成功”的。日志永远不参与控制流，永不改变返回值，永不改变状态。

### 4.4 `_fence_set_locked`（R13 版：无日志）

```python
def _fence_set_locked(self, reason: str) -> Optional[str]:
    """Set the fence. Precondition: caller holds self._lock.

    Pure state write: no logging, no I/O, cannot raise (except a
    pathological MemoryError on the string assignment, which leaves the
    bool already set). Returns the reason when it actually set the
    fence, None when it was already set — the caller logs after the lock.
    """
    if self._fence.poison_fence:
        return None
    self._fence.poison_fence = True          # 先置位
    try:
        self._fence.reason = reason
    except BaseException:                    # 字符串赋值失败也不回退 bool
        pass
    return reason
```

- **顺序**：先写 bool，后写 reason。任何原因字段的失败都不会让 bool 回退。
- **无异常**：`except BaseException: pass` 在 reason 赋值上；bool 赋值不可能失败（Python 对象属性写）。
- **无日志**：调用方在锁外 `_safe_log("command_service_fenced", ...)`。

### 4.5 `_mark_poisoned`（R13 版：日志全部移出锁）

```python
def _mark_poisoned(self, reason: str) -> bool:
    """Publish poisoned=True, or fence. Never raises. Never recurses."""
    outcome = None            # "poisoned" | "already" | "fenced" | "failed" | "nofence"
    fence_reason = None
    error_name = None
    for _attempt in (0, 1):
        try:
            with self._lock:
                st = self._state
                if st.poisoned:
                    outcome = "already"
                    break
                if self._fence.poison_fence:
                    outcome = "fenced"
                    break
                try:
                    self._apply(Txn(kind="poison", base=st,
                                    plan_planning="none",
                                    poisoned=True, poison_reason=reason))
                    outcome = "poisoned"
                    break
                except BaseException as error:          # 持锁中，只记录事实
                    error_name = type(error).__name__
                    fence_reason = self._fence_set_locked(
                        f"poison publish failed: {error_name}")
                    outcome = "failed"
                    break                               # 不重试
        except BaseException as error:                  # 连 with self._lock 都失败
            error_name = type(error).__name__
            continue
    if outcome is None:                                  # 两次都没进锁
        fence_reason = self._fence_set_unlocked_fallback(reason)
        outcome = "nofence"

    # ── 从这里开始：不持锁，全部日志 ──
    if outcome in ("poisoned", "already"):
        _safe_log(logger, "critical", "command_service_poisoned: reason=%s "
                  "outcome=%s", reason, outcome)
        return True
    if outcome == "fenced":
        _safe_log(logger, "critical", "command_service_already_fenced: "
                  "reason=%s", reason)
        return False
    if outcome == "failed":
        _safe_log(logger, "critical", "command_service_poison_failed: "
                  "reason=%s error=%s", reason, error_name)
        if fence_reason is not None:
            _safe_log(logger, "critical", "command_service_fenced: reason=%s",
                      fence_reason)
        return False
    # "nofence"
    _safe_log(logger, "critical", "command_service_fence_fallback: reason=%s",
              reason)
    return False
```

**与 R12 的差异**：

| R12 | R13 |
|---|---|
| `logger.critical` 在 `with self._lock` 内共 3 处 | **0 处**在锁内 |
| `except PlanStateError: continue` 重试（R10/R11） | 任意异常 → 锁内 fence → `break` |
| fence 失败时直接 `return False` | 记录 `fence_reason`，锁外判定是否输出 `command_service_fenced` |
| 日志失败可能抛到调用者 | `_safe_log` 吞掉 |

### 4.6 `_settle_running`（锁内日志移出）

R12 沿用了 R10 的形态：`with self._lock:` 内 `logger.exception("command_settle_failed")`、`logger.warning("command_settle_degraded")`（基线 `service.py:596` 也是同形态）。R13：

```python
def _settle_running(self, token, plan_id, outcome, started_at):
    degraded = False
    diagnostic = None          # ("settle_failed", attempt) 之类，锁外再输出
    with self._lock:
        ...判定 1–4（同 R10 §5.2）...
        for attempt in (0, 1):
            ...
            try:
                ...
                self._apply(Txn(kind=kind, ...))
                degraded = bool(attempt)
                break
            except PlanStateError:
                ...                        # 不在这里日志
                return None, None
            except Exception as error:
                diagnostic = (attempt, type(error).__name__)
                continue
    # ── 锁外 ──
    if diagnostic is not None:
        _safe_log(logger, "exception", "command_settle_failed: plan=%s "
                  "attempt=%d error=%s", plan_id, diagnostic[0], diagnostic[1])
    if degraded:
        _safe_log(logger, "warning", "command_settle_degraded: plan=%s",
                  plan_id)
    ...
```

**注意**：`logger.exception` 需要活动异常上下文；锁外无法原样复现。R13 规定：锁内只记录 `(attempt, type(error).__name__)`，锁外以 `logger.error` + 显式 error 类型输出（丢失 traceback，登记 **R-TRACEBACK-LOSS**：可改为锁内 `traceback.format_exc()` 存入局部字符串，锁外输出——**R13 采用后者**，见下）。

```python
            except Exception as error:
                diagnostic = (attempt, traceback.format_exc())   # 锁内只格式化
                continue
    ...
    if diagnostic is not None:
        attempt, tb = diagnostic
        _safe_log(logger, "error", "command_settle_failed: plan=%s "
                  "attempt=%d\n%s", plan_id, attempt, tb)
```

- `traceback.format_exc()` 是纯格式化，不 I/O、不锁、不回调 ⇒ 锁内安全。
- 输出仍在锁外。

### 4.7 全局检查结果表

| R13 函数 | 锁内日志 | 处置 |
|---|---|---|
| `_apply` | 无 | ✅ |
| `_publish` | 无 | ✅ |
| `_fence_set_locked` | 无（R12 有 1 处） | **已移出** |
| `_mark_poisoned` | 无（R12 有 3 处） | **已移出** |
| `_settle_running` | 无（R12 有 2 处） | **已移出** |
| `_emergency_settle` | 无 | ✅ |
| `_release_if_owner` | 无（R12 有 `logger.error`） | **已移出**（返回 `(bool, reason)`，锁外输出） |
| `_release_quietly` | 无 | ✅ |
| `_reclaim_expired` | 无 | ✅ |
| `cancel_current` | 无（R11 后已在锁外） | ✅ |
| `finish_run` | 无 | ✅ |
| `_project_root` | **有**（基线 `:694`） | **登记 R-LOG-IN-LOCK-BASELINE**；B2-B 移出 |
| `_git_config_reasons` | **有**（基线 `:844`） | 同上 |
| `_expire_previous_authorization` | **有**（基线 `:769`） | 同上 |
| `create_plan`/`authorize`/`edit_args`/`start_run` 拒绝分支 | **有**（基线 4 处） | 同上 |

**基线既有锁内日志（8 处）不在本轮修复范围**（B1 六源零修改），但 R13 明确登记：**B2-B 必须全部迁出**，并列为编码阶段的验收项。同时 **`authorize` 在锁内调用 `self._identity.inspect`（`service.py:350`）违反规则 W-3**，登记 **R-IDENTITY-IN-LOCK**。

---

## 五、`_release_quietly` 与 `_safe_log`（P1-2）

### 5.1 `_safe_log`

```python
def _safe_log(log, level: str, msg: str, *args: object) -> None:
    """Emit a log without ever letting the logging layer raise.

    Logging is not part of the control flow: a broken handler, a closed
    stream or a formatting error must not change a return value, mask an
    exception in flight, or interrupt a cleanup path.
    """
    try:
        getattr(log, level)(msg, *args)       # level ∈ {"debug","info","warning","error","critical","exception"}
    except BaseException:
        pass
```

- **粒度**：整体包裹 `getattr + call`，因为 `logger.exception` 取当前异常上下文也可能抛。
- **不吞业务异常**：它只包日志调用本身；调用点的业务异常在 `_safe_log` 之外传播。
- **不用 `@contextmanager`**：避免在 `BaseException` 路径上再引入生成器对象与帧。

### 5.2 `_release_quietly`（R13 版）

```python
def _release_quietly(self, kind: str, token: str, plan_id: str) -> None:
    """Release without ever masking the exception in flight. Never raises."""
    released = False
    failure = None
    try:
        released = self._release_if_owner(kind, token, plan_id)
    except BaseException as error:
        failure = type(error).__name__
    if failure is not None:
        _safe_log(logger, "critical", "command_release_failed: kind=%s "
                  "plan=%s token=%s error=%s", kind, plan_id, token, failure)
    elif not released:
        _safe_log(logger, "debug", "command_release_skipped: kind=%s "
                  "plan=%s token=%s", kind, plan_id, token)
```

**三点保证**：

1. `_release_if_owner` 抛 `BaseException` → `failure` 记录 → **不重抛**。
2. `_safe_log` 自身抛异常 → 被吞 → 仍不重抛。
3. 函数内**没有任何 `raise`** ⇒ 调用者的 `raise`（无参重抛）看到的仍是原业务异常（`sys.exc_info()` 未被覆盖，因为 `_release_quietly` 内所有异常都被捕获且不再进入 `raise`）。

### 5.3 行为表

| 情形 | `_release_if_owner` | `_safe_log` | 返回值 | 调用者看到 |
|---|---|---|---|---|
| 正常释放 | True | 正常/异常 | None | 继续（`raise` 原异常 / 继续成功） |
| 幂等 no-op | False | 正常/异常 | None | 同上（debug 日志） |
| 释放抛异常 | 抛 `RuntimeError` | 正常 | None | 继续，**原异常不变** |
| 释放抛异常 + 日志抛 | 抛出 | 抛出 | None | 继续，**原异常不变** |
| fence 导致释放失败 | 抛 `CODE_SERVICE_POISONED` | 正常/异常 | None | 继续，**原异常不变** |

### 5.4 为什么正常路径也建议用 `_safe_log`

- 日志 Handler 可能是用户配置的（`logging` 允许任意 handler 抛异常）。Qt/GUI 环境下曾出现 handler 与信号槽交互导致异常。
- 成本：一次 `try`，可忽略。
- R13 规定：**所有 `logger.*` 调用统一改用 `_safe_log(logger, ...)`**（机械替换），作为 B2-B 的 lint 检查项。基线已有的 8 处锁内日志在迁移时同步替换。

---

## 六、`_launch_and_settle` 的 finally（P1-3）

### 6.1 R12 的问题

```python
finally:
    handle_ref, handle = handle, None      # ← handle_ref 仍持有对象
    photo = None
    if handle_ref is not None:
        logger.debug(...)
```

- `handle_ref` 是**新增的局部强引用**，对象并未失去最后一个引用。
- `photo = None` 只断一个变量；`event`（`_require_start_event` 的返回值）与 `raw` 未处理。
- `logger.debug` 在 `finally` 中，若抛异常会**覆盖原异常**（Python 3.8+ 中 `finally` 的异常替换 `try` 的异常）。

### 6.2 R13 设计

```python
def _launch_and_settle(self, token, plan_id, photo, started_at):
    handle = None
    event = None
    raw = None
    try:
        try:
            event = _require_start_event(photo)         # P0-2：在 try 内
            handle = self._launcher.launch(..., cancel_event=event)
            self._validate_handle(handle)
            raw = handle.wait()
            outcome = to_outcome(raw)
            ...
        except Exception as error:
            _safe_log(logger, "exception", "command_launch_failed: plan=%s",
                      plan_id)
            self._best_effort_cancel_guarded(handle, plan_id, original=error)
            ...
        finished, record = self._settle_running(...)
        ...
        return finished, record
    except BaseException as exc:
        ...                                              # 见 R11 §7.2 ⑥
        raise
    finally:
        # 1) 断开本函数的全部局部强引用（不引入新变量）
        raw = None
        handle = None
        event = None
        photo = None
        # 2) 无日志：finally 中任何调用都可能覆盖原异常
```

### 6.3 生命周期说明（任务要求区分三层）

| 层 | 含义 | R13 的保证 |
|---|---|---|
| **函数局部引用** | `_launch_and_settle` 帧内的 `handle`/`photo`/`event`/`raw` | `finally` 中四者置 None ⇒ 帧内不再持有 |
| **对象实际回收** | 引用计数归零 / GC | **不保证**：`start_run` 的帧可能仍持有 `photo`；调用方可能持有 handle。R13 只保证“本函数不再持有”，不宣称“对象被回收” |
| **外部持有者** | 测试、UI、`_GuardedHandle` 内部（`self._cancel`） | **不改变**。R13 不声称能断开外部引用；相关风险见 §8.6 R-STALE-EVENT-EXTERNAL |

**为什么不在 `finally` 输出日志**：

- Python 中 `finally` 抛出的异常会**替换**正在传播的异常（且原异常进入 `__context__`，但调用者收到的是新异常）。这与 P1-2 的“不覆盖原异常”要求同源。
- 若确需记录，必须在 `except BaseException` 分支（即 ⑥）里用 `_safe_log` 记录——R11 §7.2 ⑥ 已有两处 `_safe_log`。
- R13 明确：**`finally` 体内不得出现任何调用**（包括日志、`len()`、`is not None` 之外的属性访问）。仅允许 `x = None`。

### 6.4 `raw` 的生命周期

`raw` 只在内层 `try` 内使用一次（`to_outcome(raw)`）；`finally` 中置 None 是为了让帧在长时间 `_settle_running` 期间不额外持有 `RawResult`（其中 `stdout_tail`/`stderr_tail` 可能很大）。但 `finally` 在**整个函数结束时**才执行，所以实际效果有限——**R13 说明这一点，不夸大**：如需提前释放，应改为 `outcome = to_outcome(raw); raw = None`（在 ④ 之后立即置空）。R13 **采用后者**：

```python
            raw = handle.wait()
            outcome = to_outcome(raw)
            raw = None                                  # 提前断开
```

`finally` 中的 `raw = None` 仅作兜底（异常路径）。

---

## 七、T112 重做（P1-4）

### 7.1 R12 T112 的真实缺陷

R12 的包装是：

```python
def wrapper(new):
    raise MemoryError("injected")     # ← 在任何受保护代码之前
    return orig(new)
```

**`_publish` 的函数体从未执行**，其 `except MemoryError` 分支从未被触达。该测例实际验证的是“包装器抛 MemoryError 时，`_apply` 外层把它当作普通异常”——这与 `_publish` 内部保护**无关**。

### 7.2 `_publish` 内部结构（R13）

```python
def _publish(self, new: ServiceState) -> None:
    """Single reference assignment. Precondition: caller holds self._lock."""
    try:
        self._state = new
    except MemoryError:
        self._fence_set_locked("state publish failed")
        raise
```

**受保护操作**是 `self._state = new`。它要么成功，要么抛 `MemoryError`，要么抛其他 `BaseException`——后者不被 `except MemoryError` 捕获，会原样上抛（此时 fence **未设**）。

### 7.3 注入方案评估（任务要求逐项）

| 方案 | 做法 | 能否进入受保护区 | 局限 |
|---|---|---|---|
| ① 包装 `_publish` 提前抛 | R12 做法 | ❌ | 不执行内部代码 |
| ② 包装 `_publish` 调 `orig` 后抛 | `orig(new); raise MemoryError` | ❌（`orig` 已成功，`except` 分支不执行） | 测的是“发布后抛”，与“发布时抛”不同 |
| ③ 替换 `svc._state` 属性代理 | 让 `svc.__dict__["_state"] = proxy`，`proxy.__setattr__` 抛 | ⚠️ 需要改实例内部 | 侵入性强，且 `_apply` 每次都在锁内改 |
| ④ **`__setattr__` 注入** | `type(svc)` 子类化，重写 `__setattr__`：当 `name == "_state"` 且开关打开时 `raise MemoryError` | ✅ **进入受保护区** | 影响所有 `self._state =` 写入；用一次性开关限定 |
| ⑤ 重新赋值一个“不可赋值的”目标 | 让 `_state` 指向 `property`（无 setter） | ✅ 但只能制造 `AttributeError` | 与 MemoryError 语义不同，但能验证 `except` 分支不匹配时的上抛 |
| ⑥ 直接把 `_publish` 的 `self._state` 改为访问会抛的对象 | `svc._state_target = ThrowingSlot()`，`_publish` 写 `self._state_target.value = new` | ✅ | 需要设计里给 `_publish` 一个可替换的存储点 |

**R13 采用 ④（`__setattr__` 子类化 + 一次性开关）**，理由：

1. 真正执行到 `self._state = new` 这一行；
2. 不需要修改设计结构（不引入 `_state_target`）；
3. 一次性开关保证只影响被测试的那一次发布；
4. 与 Python 语义一致（在 `__setattr__` 里抛 `MemoryError`，等价于赋值本身失败）。

### 7.4 T112（R13 版）

```python
class _FailingSetAttr(type(svc)):                  # 动态子类
    fail_next_state_write = False

    def __setattr__(self, name, value):
        if name == "_state" and type(self).fail_next_state_write:
            type(self).fail_next_state_write = False     # 一次性
            raise MemoryError("injected publish failure")
        super().__setattr__(name, value)
```

**注意**：更直接的做法是 `monkeypatch.setattr(type(svc), "__setattr__", ...)`。R13 要求测试用 `monkeypatch`，以便自动复原。

| 项 | 内容 |
|---|---|
| 1 前置 | 空服务；`before = svc._state`；`F=False` |
| 2 注入 | `monkeypatch.setattr(type(svc), "__setattr__", failing_setattr)`，开关**只对下一次 `_state` 写生效** |
| 3 入口 | `svc.create_plan(req)` |
| 4 同步 | 无（单线程） |
| 5 预期 | 抛 **`MemoryError`**（原注入异常，未被吞） |
| 6 ServiceState | `svc._state is before`（引用未变） |
| 7 记录 | 0 |
| 8 功能态 | **`F=True`**（`_publish` 的 `except MemoryError` 已执行） |
| 9 后续写 | `create_plan` → `command_service_poisoned` |
| 10 超时 | 2s（单线程，仅防挂起） |

**断言内省（证明受保护区被执行）**：在 `failing_setattr` 里 `calls.append(name)`；测试断言 `"_state" in calls` —— 这直接证明进入的是 `self._state = new` 这一行，而不是 `_publish` 之外。

### 7.5 T112-b（保留并强化）

| 项 | 内容 |
|---|---|
| 入口 | `svc._mark_poisoned("x")`，`__setattr__` 对 `_state` 抛 `MemoryError` |
| 预期 | 返回 **False** |
| ServiceState | 未变 |
| 功能态 | `F=True` |
| **不递归** | `_mark_poisoned` 调用计数（测试内包一层计数）**== 1** |
| 后续写 | 拒绝 |

`_publish` 的 `MemoryError` → `_fence_set_locked` → 重抛 → `_apply` 外层（`_mark_poisoned` 的 `except BaseException`）→ **再次** `_fence_set_locked`（幂等，返回 None）→ `outcome="failed"` → 锁外日志 → 返回 False。**fence 已置，不重试，不递归**。

### 7.6 限制声明（任务要求）

| 限制 | 说明 |
|---|---|
| `__setattr__` 注入与真实 OOM 不等价 | 真实 OOM 可能在属性字典扩容时发生；注入在赋值前发生。**两者对 `_publish` 观察到的都是“赋值抛 MemoryError”**，因此该测例覆盖了 `_publish` 的 `except MemoryError` 分支。 |
| CPython 优化路径 | `self._state = new` 走通用 `object.__setattr__`（实例有 `__dict__`），不存在绕过自定义 `__setattr__` 的情形。 |
| 其他 `BaseException`（如 `KeyboardInterrupt`） | `_publish` 只捕获 `MemoryError`；其他异常上抛且**不设 fence**。R13 明确：这是设计选择——非内存类异常通常来自外部中断，应由调用方（`_launch_and_settle` ⑥）走 emergency。**但**若它发生在 poison 发布中，`_mark_poisoned` 的 `except BaseException` 仍会补设 fence（T112-c 覆盖）。 |

**T112-c（新增）**：`__setattr__` 在第 N 次 `_state` 写时抛 `KeyboardInterrupt`；`create_plan` 抛 `KeyboardInterrupt` 且 **`F=False`**（`_publish` 不捕获），随后 `_mark_poisoned` 路径补设 fence。证明两类异常的不同处置是**有意的**。

---

## 八、证明边界修订（任务 §三）

### 8.1 前提（R13 显式化）

**前提 P0′（正常锁路径）**：

1. `self._lock` 是 `threading.RLock`，其 `acquire`/`release` **本身不抛异常**（内存充足、解释器正常）。
2. `F` 的所有读与写、`S` 的所有读与写、`_publish` 全部发生在 `self._lock` 持有区间内。
3. 不存在绕过 `_fence_set_locked` 的 `F` 写入。

**R13 明确**：性质 A/B/D 只在 **P0′ 成立**时有效。`_fence_set_unlocked_fallback` 的作用是“锁本身失效时的最后停止信号”，**它不满足 P0′，因而 A/B 对它无效**。

### 8.2 性质 A（修订表述）

> 在 P0′ 前提下，若 `F=True` 在时刻 `t_f` 被写入（在 `L` 内），则此后不存在普通 Txn 的 `_publish`。

**证明**：同 R12 §5.1；额外说明：`_fence_set_unlocked_fallback` 写 `F` **不在 `L` 内**，因此它的写入**可能**与某普通写的读交错。R13 因此**不把 fallback 计入性质 A 的保证范围**，并在 §8.5 单独说明其实际能力。

### 8.3 性质 B（修订表述）

> 在 P0′ 前提下，不存在“普通 Txn 在 `_gate_locked` 读到 `F=False`，随后 `F` 被写入 True，该 Txn 仍 `_publish`”的执行。

**证明**：R12 §5.2 的互斥论证成立，**前提是 `t_f` 的写也在 `L` 内**。fallback 的 `t_f` 不在 `L` 内 ⇒ 该论证对它不适用。R13 明确排除。

### 8.4 性质 D（修订表述）

> 在 P0′ 前提下，poison 发布失败后，fence 设置路径不会因锁顺序、异常重入或递归而失效。

**证明**：R12 §5.4 的分支表全部落在 `L` 内；唯一 `L` 外的分支是 fallback，**单列为“不可证明”**。

### 8.5 fallback 的实际保护能力（诚实标注）

```python
def _fence_set_unlocked_fallback(self, reason: str) -> Optional[str]:
    """Last resort when self._lock itself could not be acquired twice.

    NOT atomic with publishes; does NOT satisfy Properties A/B.
    Only records the stopping intent so that a later diagnostic can
    see it. It is not a write barrier.
    """
    if self._fence.poison_fence:
        return None
    self._fence.poison_fence = True      # 尽力而为的写入
    try:
        self._fence.reason = reason
    except BaseException:
        pass
    return reason
```

| 问题 | 答案 |
|---|---|
| `F=True` 会被普通写读到吗 | **可能不会**：普通写在自己的 `L` 内读 `F`；fallback 不持 `L`，其写入在 CPython 的 GIL 下仍会**最终**可见，但**不保证**与某次具体读的顺序 |
| 它能阻止后续普通写吗 | **仅当**那次读发生在写之后：一旦读到 True，`_gate_locked` 会拒绝。**但它不保证之后不会被某个已读到 False 的事务发布** |
| 那为什么保留 | 它的价值是：① 记录事实；② 让之后**新进入**的写被拒。它**不是**屏障 |
| `_serviced=False` | **R12 的 `_serviced` 标志从未被任何写入屏障读取** ⇒ **R13 删除它**，并明确“它不构成保护”。若未来要一个不依赖 `L` 的紧急停止位，必须是 `_gate_locked` **第一个**读取的字段（登记 D5） |

### 8.6 风险表修订

| 风险 | R13 措辞 |
|---|---|
| R-FENCE-FALLBACK | “`self._lock` 本身不可获取（两次）时，fallback 设置 `F` **不具备单锁原子性，不满足性质 A/B**。仅作停止意图记录；之后新进入的写会被拒。不代表已形成可靠屏障。” |
| R-STALE-EVENT-EXTERNAL | 与 R12 相同（外部持有者可 set 旧 Event；服务内部路径可证明无影响）。 |
| R-TRACEBACK-LOSS | **新增**：锁内日志迁出后，`logger.exception` 的自动 traceback 需在锁内 `traceback.format_exc()` 捕获；R13 已采用，但需确认 B2-B 迁移时不遗漏（只记录类型名会丢失 traceback）。 |
| R-LOG-IN-LOCK-BASELINE | **新增**：基线 8 处锁内日志（§4.1），B1 零修改门禁下不修，B2-B 必须迁出。 |
| R-LOG-HANDLER | **新增**：日志 Handler 可抛任意异常；R13 用 `_safe_log` 全局包裹。 |

### 8.7 待人工决策（保留 D5，不擅自改）

- **D5（继续待决）**：`_fence_set_unlocked_fallback` 是否改为进程终止。R13 **不采纳**该方案，只保留选项；若采纳，需另行设计“终止前是否 flush 关键记录”。
- D6：T103 暂停点用 `_publish` 包装（R13 采用）。
- D1 / D3 / D4：沿用 R11。

---

## 九、全局一致性检查（任务 §四）

| # | 检查项 | R13 结果 |
|---|---|---|
| 1 | `_fence_set_locked` 职责与调用点 | 只写状态、返回 reason，**无日志**（§4.4）；调用点：`_publish` 的 except、`_mark_poisoned` 的 except。两处都在锁内、都只用返回值，日志在锁外。 |
| 2 | 日志调用位置与锁协议 | 全部在 `with self._lock` 之外（§4.7）；`finally` 中无日志（§6.3）。 |
| 3 | `_mark_poisoned` 的异常处理与返回值 | 三种成功态（poisoned/already/fenced）+ 两种失败态（failed/nofence）；**从不抛**（§4.5）。 |
| 4 | `_release_quietly` 的异常传播 | 永不抛（§5.2）；调用点 `(Z)` 与 `(E)` 均使用它（R12 §7.2 的结构不变）。 |
| 5 | `_launch_and_settle` 的 finally | 只有 4 个 `= None`，无调用、无日志（§6.2）。 |
| 6 | T103-A/B/C/REG 时序 | §3.2–§3.5；四者互不重叠，各有明确断言。 |
| 7 | T111–T116 与伪代码 | T111 对应 §4.5 `failed` 分支；T112 对应 §7；T112-c 对应 §7.6；T114 对应 §5.2；T115 对应 §4.3；T116 对应 R12 §9（不变）。 |
| 8 | 性质 A/B/D 前提 | 全部显式限定 P0′（§8.1）。 |
| 9 | 风险表 | 新增 3 项（R-TRACEBACK-LOSS、R-LOG-IN-LOCK-BASELINE、R-LOG-HANDLER），修订 1 项（R-FENCE-FALLBACK），保留其余。 |
| 10 | 调用图 | 无结构变化；只有 `_mark_poisoned` / `_settle_running` / `_release_if_owner` 的日志位置变化。 |
| 11 | `_serviced` | **已删除**（§8.5）。 |

### 9.1 更新后的调用图（只标变化）

```
_mark_poisoned
   with self._lock:
        _apply(poison)
        失败 → _fence_set_locked(...) → 记录 fence_reason → break
   （锁外）_safe_log(...)

_settle_running
   with self._lock:
        ... 判定 / 重试 / _apply(finish)
        失败 → diagnostic = (attempt, traceback.format_exc())
   （锁外）_safe_log(...)

_release_if_owner
   with self._lock: ...            （无日志）
   return (ok, reason)              ← 日志由调用方在锁外输出

_release_quietly
   try: _release_if_owner(...) except BaseException: failure = ...
   _safe_log(...)                   ← 永不抛

_launch_and_settle
   finally: raw = handle = event = photo = None   （无调用、无日志）
```

---

## 十、测试矩阵汇总（R13 全量变更部分）

| 用例 | 状态 | 关键断言 |
|---|---|---|
| T103-REG | 新增（缺陷复刻夹具） | 双锁复刻上 `len(state) == 2` 且 `F is True` |
| T103-A | 修订 | A 先返回 plan；B 后完成；`poisoned=True`；`F=False` |
| T103-B | 保留 | B 先完成；A 抛 `command_service_poisoned`；0 计划 |
| T103-C | 新增 | `b_done` 在 A 发布前**未置位** |
| T103-C-neg | 新增（阴性对照） | 锁外写 F 的变体上 `b_done` 已置位、`len(open_plans()) == 1` |
| T111 | 保留 | `_mark_poisoned` → False；`state is before`；`F=True` |
| T112 | 重做 | `__setattr__` 注入；`"_state" in calls`；抛 MemoryError；`state is before`；`F=True` |
| T112-b | 保留 | poison 路径返回 False；计数 == 1（无递归） |
| T112-c | 新增 | 非 MemoryError 异常不设 fence；`_mark_poisoned` 补设 |
| T114 | 强化 | 释放抛 `RuntimeError` **且** `_safe_log` 抛异常 → 原异常仍是 `PlanStateError` |
| T114-b | 保留 | 正常路径释放失败不影响成功返回 |
| T115 | 保留 | 不可写时 `cancel_current` 返回 False 且 Event.set 调用 0 次 |
| T116 | 保留 | 旧 Event 不影响新一轮 |
| **T117（新增）** | 锁内无日志 | `monkeypatch` 让 `logger` 在持锁时被调用即抛；所有故障路径（T111/T112/T114）仍按预期完成 |
| **T118（新增）** | `finally` 无日志 | 在 `finally` 阶段让 `logger` 抛异常；`_launch_and_settle` 的原异常仍原样传播 |
| **T119（新增）** | `_fence_set_locked` 纯状态 | 调用后无日志记录、返回 reason；连续两次调用第二次返回 None |

**T117 设计要点**：`_safe_log` 的存在使“日志在锁内”变得**难以观测**——因此 T117 不是检查 logger 是否被调用，而是检查**锁内被调用次数**：

```python
def _instrumented_logger(lock_owner):
    ...  # 每次调用记录 threading.get_ident() 与 lock_owner.is_held_by_current()
```

实现上：测试用 `svc._lock.acquire()/release()` 包一个探针，或直接断言“调用日志时的线程正持有 `self._lock`”为 False。**R13 要求 T117 覆盖 `_mark_poisoned`、`_settle_running`、`_release_if_owner` 三条路径。**

---

## 十一、源码只读核对（新增部分）

标记：**[C]** 源码确认；**[D]** 设计推导；**[U]** 未核实；**[B]** B2-B 验证。

| # | 核对项 | 证据 | 结论 |
|---|---|---|---|
| 1 | 基线锁内日志（8 处） | `service.py:232`（create_plan 锁内）、`:342`/`:355`/`:369`（authorize 锁内）、`:434`（edit_args 锁内）、`:487`（start_run 拒绝）、`:596`（finish_run 锁内）、`:694`（`_project_root` 失败）、`:769`（superseded）、`:844`（git audit） | [C] |
| 2 | `authorize` 锁内做身份检查 | `service.py:349-351`：`with self._lock` 内调 `self._identity.inspect(...)` | [C]，风险 R-IDENTITY-IN-LOCK |
| 3 | `finish_run` 锁内日志 | `service.py:571` 起 `with self._lock`，`:596` `logger.info` 仍在锁内 | [C] |
| 4 | `_publish` 的 `self._state = new` 形态 | 基线无单点赋值（直接改 `_plans` 等容器，`:231`/`:432`/`:508-513`/`:584-593`） | [C]；R13 的 `_publish` 是 [D] |
| 5 | `__setattr__` 注入可行性 | Python 实例赋值走 `object.__setattr__` 查找链，重写可拦截；`ServiceState` 为 frozen dataclass，但注入目标是**服务实例**的 `_state` 属性，不受影响 | [D]，[B] 实现时确认 |
| 6 | 基线 `cancel_current` 锁内无日志 | R11 方案 A 后 `logger.info` 在锁外（R11 §8.5） | [D] |
| 7 | `_GuardedHandle.__init__` 保存 `cancel_event` | `launcher.py:232` `self._cancel = cancel_event` | [C]，与 R12 §9 一致 |

---

## 十二、R12 问题关闭状态

| R12 问题 | R13 关闭 | 位置 |
|---|---|---|
| T103-A 不能确定性复现 R11 窗口 | ✅ 拆分为 REG（缺陷复刻）/ A（正确先发布）/ B（正确先 fence）/ C（交错不可构造）+ C-neg（阴性对照） | §3 |
| 锁内日志（`_fence_set_locked`、`_mark_poisoned`、`_settle_running`、`_release_if_owner`） | ✅ 全部移出；规则 L-1–L-5；基线 8 处登记 | §4 |
| `_release_quietly` 日志异常逃逸 | ✅ `_safe_log`；函数内无 `raise` | §5 |
| `finally` 的 `handle_ref` 仍持有对象 | ✅ 四个 `= None`，无新局部，无调用/日志 | §6 |
| T112 未进入 `_publish` 受保护区 | ✅ `__setattr__` 注入 + 内省断言 `"_state" in calls` | §7 |
| 性质 A/B/D 前提未含 fallback 排除 | ✅ P0′；fallback 明确不满足 A/B；删除 `_serviced` | §8 |

R12 已关闭项（单锁 Fence、21 kind、`RunningClaim`、T84、T96、edit/supersedes、Event 方案 A、B/C 异常）全部保留（§一）。

---

## 十三、剩余风险与待人工决策

| # | 风险 | 状态 |
|---|---|---|
| R-FENCE-FALLBACK | fallback 不满足性质 A/B | 保留（修订措辞） |
| R-STALE-EVENT-EXTERNAL | 外部持有者可 set 旧 Event | 保留 |
| R-TRACEBACK-LOSS | 锁内日志迁出后 traceback 需显式捕获 | 新增；R13 已用 `traceback.format_exc()` |
| R-LOG-IN-LOCK-BASELINE | 基线 8 处锁内日志 | 新增；B2-B 必修 |
| R-LOG-HANDLER | Handler 可抛任意异常 | 新增；`_safe_log` 全局覆盖 |
| R-IDENTITY-IN-LOCK | 基线 `authorize` 锁内调 `inspect` | 新增；B2-B 迁移到 B 阶段 |
| R-CLAIM-TEST-21 / R-B1-STARTED-AT / R-SUPERSEDE-MULTI / R-CANCEL-LOCK-HOLD / R-REENTRANT-ROOT / R-ENTRY-CALLABLE / R-CLOCK / R-TOCTOU-W2 / R-LAUNCH-RESOURCE / R13(0xC0000409) | 沿用 | 保留 |

**待人工决策**：D5（fallback 是否终止进程——R13 不采纳，仅保留）、D6（暂停点方案——R13 采用 `_publish` 包装）、D1/D3/D4（沿用 R11）。

---

## 十四、工作区与边界

- 只新建 `docs/reports/F4_B2_B1_TECH_DESIGN_R13.md`；R8–R12 保留。
- 未修改 `app/`、`tests/` 或其它源码；未执行 Git 写操作；未启动真实进程；未安装依赖；未进入 B2-B。
- 本轮伪代码均为**设计**，不代表已实现或已通过测试。

（工作区条目数、md5 门禁、stash、HEAD 在最终汇报中给出。）

**停止**：不自行宣布设计通过，不进入 B2-B，等待人工独立评审。
