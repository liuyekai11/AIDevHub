# F4-B2-B1 技术设计 R17：锁与身份验证架构优化（R16 独立评审定点修订）

> 状态：**设计草案，等待人工独立评审。** 本轮只写文档：不改 `app/`、不改 `tests/`、不动 R8–R16。
> 修订对象：`docs/reports/F4_B2_B1_TECH_DESIGN_R16.md`（954 行）
> 基线：分支 `feature/p1.3-provider-manager`，HEAD `bd5784a`；`app/projects/command_runs/service.py` 848 行（只读核对）。
> 文中标注：**【C】** 源码只读事实（AST / grep 输出）；**【D】** 本设计决定；**【U】** 未确认、留待编码阶段或评审决定；**【文档】** 关于其它轮次文档的阅读结论。测试代码一律为**设计伪代码**，本轮没有运行任何测试。

---

## 〇、R16 → R17 修改点对照表

| # | R16 的问题（R17 任务书编号） | R17 的修订 | 位置 |
|---|---|---|---|
| 1 | **P1-1** `_TestContext.__exit__` 的 `join_all(FINAL_JOIN)` 被当作“线程一定退出”；`warnings.warn` 被当作清理完成 | 引入**4 状态线程生命周期模型**；`join_all` 返回值与 `__exit__` 三路结局；新增 **N-3：线程残留后不得复用共享 `svc`**；`warnings.warn` 不作为清理完成 | §三 |
| 2 | **P1-2** `_run_t103_c` 用 `result_or_exception()` 直接读 box，B 的**基础设施异常**可能被当作 UNKNOWN 吞掉 | 统一 `_raise_if_exception` 读契约；新增 `_read_outcome`（**业务异常** vs **基础设施异常**二分）；所有读取点列全；T-1…T-5 改写 | §四 |
| 3 | **P1-3** §7.4 的 AST 脚本只打印 `self.*` **直接调用**，却被放在 reach-path 结论旁，易被读成“完整自动统计工具” | 给出 **reach-path 唯一官方计数定义**；公开入口集合、调用边、每路径锁持有状态、去重规则、RLock 重入判决、递归/循环处理；**真正的 path 枚举脚本**（输出见附录 A） | §五 |
| 4 | **P1-4** `ENTERED_UNCONFIRMED` 的文字“在 A 放行前未置位”可被读成“严格证明 A 放行前无 Fence 写入”；窗口未分析、未收缩 | 三态定义按**观测窗口**重写；反复声明“UNCONFIRMED ≠ 证明无写入”；把 `fence_event.wait` 超时到 `a_may_publish.set()` 的窗口压到**一条语句**并加 `fence_event.is_set()` 复核 | §六 |
| 5 | **P2-1** §十五 关闭表第一行“口径改为 10 / 7 / **14 / 9**”——残留的 9 | 改为 **10 / 7 / 15 / 8**（数字变化的**根因**见 §5.1 F-7 / §5.3） | §7.1、§5.3 |
| 6 | **P2-2** §4.1 表列了 `_release_all_events` 但正文从未定义；`_start` 一行“R16 收窄为 ctx.start 的薄包装（仅 T103-REG 使用）”与 §九 已改 `ctx.start` 矛盾 | **删除 `_start`**；**定义 `_release_all_events`（并说明它被 `_raise_if_exception` 取代，仅作兼容别名或删除）**；**表格每一行补“版本来源”列** | §7.2、§7.3、§7.4 |
| 7 | **P2-3** F-4 的 `co_names` 检查被当成“变体不接近服务锁”的证明 | 声明 **`co_names` 只识别直接名称引用**；F-4 降级为“防止直接写法”的护栏，**不是**“间接访问均不存在”的证明；给出它覆盖不到的反例 | §八 |
| 8 | **P2-4** T117-d / T117-e 只有一行目标描述，没有执行场景与断言依据 | 补全**前置条件、注入点、调用序、观测点、断言依据、失败判据** | §五 §5.6 |
| 9 | 一致性 | 风险表、决策表、测试矩阵、关闭表、封面数字全部按新口径对齐 | §十一–§十五 |

**保留项（9 条，任务书指定）**：R12 单锁 Fence 架构；T103-REG 发布完成 Event 偏序；T103-C-neg 三态 + `nondeterministic`；`_call(box, fn, ...)`；`_release_if_owner -> bool`；`_release_quietly` 精确错误分类；T112 MemoryError 注入；Properties A/B/D 适用前提；**R8–R16 全部保留，不覆盖、不修改**。

---

## 一、R16 缺陷清单（R17 修订依据）【文档】

> 以下是对 R16 文档的**阅读结论**。源码事实单列于 §五的【C】证据。两处不混在一句里。

| 编号 | R16 位置 | 缺陷 | 后果 |
|---|---|---|---|
| F-1 | §5.2 `__exit__` / §4.4 `join_all` | `join_all(timeout=FINAL_JOIN)` **返回即视为“已清理”**；未区分“abort 已发出”“已正常退出”“join 超时”“仍存活” | 读者会误以为测试结束后线程必已退出；`warnings.warn` 写法让残留线程在 `with` 块外继续访问共享 `svc` |
| F-2 | §5.3 I-3 | “测试结束时**一定** join 所有线程” | join 是**有限的等待**，不蕴含线程退出 |
| F-3 | §5.3 I-4 | “旧线程只持有旧的 ctx.abort，而它在 `__exit__` 已置位”——只讲了 abort，没讲**退出** | abort 只对处在 `_wait` 的线程有效；处在 `time.sleep`、`logger`、`identity.inspect` 中的线程无感知 |
| F-4 | §3.5 | `observed["a_outcome"] = box_a.result_or_exception()`、`observed["b_outcome"] = box_b.result_or_exception()` | 违反 §4.5 T-3“主线程必须通过 `_raise_if_exception` 读取”；`_WaitTimeout` 只能从 `a_outcome` 被读到（若有 `raise`），`b_outcome` 永远不 `raise` |
| F-5 | §3.5 | `if not b_entered.wait(WINDOW)` 之后的 `skip` 分支用 `observed["b_state"]`，而 `b_outcome` 中的 `_WaitTimeout` 不会被判为基础设施失败 | B 在 `_call` 内部就抛异常（例如 `_mark_poisoned` 出 bug）→ 走到 `ENTERED_UNCONFIRMED` → **UNKNOWN skip**，B 自己的异常被静默忽略 |
| F-6 | §7.4 | AST 脚本只打印 `self.*` 直接调用与 `logger.` 行；§7.4 末句“生成脚本（编码阶段复核用）”与其**相邻的 reach-path 结论**并列 | 易被读成“这就是 reach-path 自动统计工具”；实际上它**不枚举路径**、**不区分入口**、**不做去重**、**不沿调用链** |
| F-7 | §7.1 / §7.3 | reach-path = 14 的枚举**漏了 `propose:263 → create_plan`**（`propose` 是 `:232` 的第三个锁内入口）；且 §7.4 的表格 `edit_args:414` 行标为 `in-lock=True`，但**同一张表中** `_project_root` 的 `:694` 却在其静态函数体内为 `in-lock=False` | 两个数字混淆了“**调用点**是否在锁块内”与“**整条路径**是否在锁下”；前者是 14，后者是 **15** |
| F-8 | §十五 关闭表第一行 | “口径改为 10 / 7 / 14 / **9**” | 残留的 9；实际是 8（**函数去重**），本轮是 **15**（reach-path，见 F-7） |
| F-9 | §4.1 `_release_all_events` | 表里列了但正文从未定义 | 未定义引用 |
| F-10 | §4.1 `_start` | “R16 收窄为 `ctx.start` 的薄包装（仅 T103-REG 使用）”——但 §九 已把 T103-REG 改成 `ctx.start` | 死代码 + 与正文矛盾；R17 直接**删除** |
| F-11 | §6.3 F-4 | “`co_names` **不包含**任何 `_lock` 相关名字 —— 变体不得接近服务锁” | `co_names` 是**静态直接名称引用**集合；`getattr(self, "_" + "lock")`、`self.__dict__["_lock"]`、`object.__getattribute__(self, "_lock")` 等**均不出现**在 `co_names` 里 |
| F-12 | §7.6 T117-d / T117-e | 只有一行目标，没有执行场景与断言依据 | 编码阶段无法据此写出测试 |
| F-13 | §3.2 `ENTERED_UNCONFIRMED` 行 | 写成“`fence_event` 在 `A 放行前`**未**置位” | “未置位”读起来是**事实判定**；实际只是“在**观测窗口**结束时未确认”，见 §六 |
| F-14 | §3.5 窗口 | `b_entered.wait(WINDOW)` 到 `fence_event.wait(WINDOW)` 之间**没有**任何语义说明；`fence_event.wait` 返回 False 之后到 `a_may_publish.set()` 之间也没有复核 | 该窗口内的 fence 写入会被错判为 `ENTERED_UNCONFIRMED`；窗口长度 = 调度延迟，需缩小 + 复核 |

---

## 二、保留的既有设计（R17 不动）

| # | 保留项 | 依据 | R17 处理 |
|---|---|---|---|
| 1 | R12 单锁 Fence 架构；`self._lock` 唯一锁；`_gate_locked()` + `_publish()` 同一临界区 | R12 §三 | 保留 |
| 2 | `_fence_set_locked()` 纯状态操作、无日志无 I/O | R12 §六 | 保留 |
| 3 | T103-REG 的 `a_published` / `a2_published` 由执行线程置位；9 个 Event 契约 | R15 §2.3/§2.6 | 保留 |
| 4 | T103-C-neg 三态 + `@pytest.mark.nondeterministic`（D9） | R15 §3.6 / R16 D11 | 保留；§六 仅改写**文字定义** |
| 5 | `_call(box, fn, *args, **kwargs)` | R15 §4.1 / D8 | 保留 |
| 6 | `_release_if_owner -> bool` | R14 §五 / D7 | 保留 |
| 7 | `_release_quietly` 按 `code` 精确分类；T114-d | R15 §八 | 保留 |
| 8 | T112 MemoryError 注入 | R14 §六 | 保留 |
| 9 | Properties A/B/D 的 P0′ 前提 | R12 §五 | 保留 |
| 10 | **R8–R16 全部保留，不覆盖、不修改** | 任务书 | 本文件为**新增**，R16 原文保持原样 |

> R17 **只新增本文件**；R16 的 §4.1 `_release_all_events` / `_start` 的未定义/矛盾问题在本文件中**定义或删除**，R16 原文不动。

---

## 三、P1-1：工作线程生命周期（`_TestContext` 重写）

### 3.1 R16 的过强表述

R16 §5.3 I-3 写“测试结束时**一定** join 所有线程”，§4.4 的 `join_all` 用 `pytest.fail("；".join(failures))` 结束；`__exit__` 在已有异常时只 `warnings.warn`。问题有五个，任务书 P1-1 逐条点名：

| # | 问题 | R16 的现状 |
|---|---|---|
| Q-1 | **有限时间 join ≠ 线程一定退出** | `join(timeout)` 返回只意味着“在超时内没等到”；`is_alive()` 为 False 才是**已退出**。R16 的 I-3 把 join 当成退出 |
| Q-2 | **`abort` 不能终止已进入其它阻塞操作的线程** | `_wait` 只在 `event.wait(0.05)` 的轮次里检查 `ctx.abort`。线程若在 `time.sleep`、`logger.*`（handler 阻塞）、`identity.inspect`（子进程）里，根本不读 `abort` |
| Q-3 | **线程残留后可能继续访问共享服务对象** | 线程是 `daemon=True`，`with ctx:` 块退出后进程不退出，残留线程仍持有 `svc` 引用，会继续执行 `svc.create_plan(...)`、`svc._mark_poisoned(...)` |
| Q-4 | **测试结束后 monkeypatch 可能已恢复，旧线程仍在运行** | pytest 的 `monkeypatch` fixture 在**测试函数返回后**执行 undo；`__exit__` 的 `warnings.warn` 路径意味着测试**已经返回**，但线程可能还在跑 → 线程看到的是**恢复后**的 `_publish`/`_fence_set_locked`，与变体/探针设计不符 |
| Q-5 | **原始测试异常不能被清理异常覆盖** | R16 的 `__exit__` 已有 `exc is None` 守卫——**这一点 R17 保留**；R17 只把“清理失败”的**后果**写清（见 3.4 N-3） |

### 3.2 4 状态模型

R16 用“是否 warn”一个布尔量同时表达 4 件不同的事。R17 拆开。

**状态 1 —— abort 已发出（`ABORTED`）**
- 判据：`ctx.abort.is_set()` 为真。
- 语义：**只**表示“所有正在 `_wait` 的线程**下一次轮询**会看到中止信号”。
- **不**表示任何线程已经退出。
- 写法：`_TestContext.__exit__` 无条件 `self.abort.set()`（R16 已如此，保留）。

**状态 2 —— 线程已正常退出（`EXITED`）**
- 判据：`thread.is_alive()` 为 **False**，且（可选）`thread.join()` 不带超时立即返回。
- 语义：**唯一**可以推出“该线程不再访问 `svc`”的状态。
- 写法：以 `is_alive()` 判定，不以 `join(timeout)` 返回判定。

**状态 3 —— join 超时（`JOIN_TIMED_OUT`）**
- 判据：`thread.join(timeout)` 在 `timeout` 内**没有**返回。
- 语义：**什么都没证明**——线程可能恰好在超时前后退出，也可能仍在运行。
- **R17 新规则**：`join_all` 在 `join` 超时后**必须**再读一次 `is_alive()`；若此时为 False，改判 `EXITED`（消除“超时瞬间退出”的误报）。

**状态 4 —— 线程仍存活（`STILL_ALIVE`）**
- 判据：`join(timeout)` 后 `is_alive()` 为 **True**。
- 语义：该线程会**继续执行**，并**可能**继续访问 `svc`、`logger`、注入的 `monkeypatch`。
- **R17 新规则**：`STILL_ALIVE` 是清理**失败**，不是清理**完成**。

| 状态 | 判据 | 可推出的结论 | 不可推出的结论 |
|---|---|---|---|
| `ABORTED` | `abort.is_set()` | 后续 `_wait` 会抛 `_TestAborted` | 线程已退出 |
| `EXITED` | `not is_alive()` | 该线程不再访问 `svc` | 其它线程已退出 |
| `JOIN_TIMED_OUT` | `join(t)` 未返回且**尚未**复检 | 无 | 任何关于存活的结论 |
| `STILL_ALIVE` | `join(t)` 后 `is_alive()` | 线程可能仍在 **访问 `svc`** | — |

### 3.3 可验证的线程退出约束（R17 新增，替代 R16 I-3）

> 任务书要求“给出可验证的线程退出约束；如果某线程无法保证退出，则明确指出该测试不能安全地继续使用共享服务实例，不得仅用 warning 视为清理完成。”

**约束 X-1（join-recheck 约束，可验证）**
对每个线程，`join_all` **必须**执行 `join(timeout)` 然后 `is_alive()` 复检；**只有** `is_alive()` 为 False 才记为 `EXITED`。这条约束在代码中可直接断言（见 3.5 `_describe` 与 T120）。

**约束 X-2（阻塞点约束，设计层，不可由 join 验证）**
`_wait` 只覆盖 `event.wait(0.05)`。**进入 `_wait` 之外**的任何阻塞（`logger`、`identity.inspect`、`time.sleep`、`Launcher.launch`）都**不受 abort 影响**。设计层允许这些阻塞存在（它们在 B2-B 中本来就是潜在的锁持有者），但**必须**在测试中声明：**可达阻塞点集合 = {`_wait` 的 `event.wait`} ∪ {被 monkeypatch 替换掉的生产阻塞}**。本轮伪代码中的 `_run_t103_c` **只**让 B 在 `_mark_poisoned` / `_fence_set_locked` 内阻塞；`_mark_poisoned` 是纯状态写、不阻塞。故 T103-C 的线程可达阻塞点 = {`_wait`}。

**约束 X-3（monkeypatch 顺序约束，可验证）**
`monkeypatch` 的 undo 发生在测试返回后；R17 要求**所有** `svc` 访问在工作线程内完成后才离开 `with ctx:`，其判据是 **`__exit__` 里每个线程都必须是 `EXITED`**。若任一为 `STILL_ALIVE`，R17 的结论是 **N-3 触发（见 3.4）**——不得用 warn 代替。

**约束 X-4（共享 `svc` 安全使用约束）**
`STILL_ALIVE` 出现时，**本次测试已获得的观测全部作废**（结论为 UNKNOWN），且 **该 `svc` 实例在 pytest 进程内不得再被任何测试使用**。实现见 3.4 N-3。

### 3.4 N-3（新性质）：线程残留 ⇒ 共享 `svc` 不可复用

```
N-3：若 __exit__ 结束时存在任一线程 is_alive() 为 True，
     本测试的全部观测作废（UNKNOWN），且不得再使用该 svc 实例。
```

**为什么不能“warn 后继续”**：R16 的 `warnings.warn` 路径让测试正常返回；pytest 的 `monkeypatch` 随后 undo；残留线程若在 `with self._lock:` 里被杀掉（不会，daemon 不会被杀）、或在下一次 `_publish` 调用中读到**恢复后**的 `_publish` —— 无论哪种，测例证据都已失真。**warn 不是清理完成**。

**N-3 的实现（pytest fixture 层，非模块级全局）**：

```python
@pytest.fixture
def svc():
    created = _make_service()              # 单个测试实例
    try:
        yield created
    finally:
        # 不在这里断言；断言在 ctx.__exit__ 里做（见 3.5）
        pass


@pytest.fixture
def ctx():
    """每测试一个新 context；如 __exit__ 报告 STILL_ALIVE，让 pytest 在下一个测试前失败。"""
    context = _TestContext()
    with context:
        yield context
    # __exit__ 里若出现 STILL_ALIVE 已经成功 fail；走到这里即 EXITED。
```

> **【U】U-8**：`svc` fixture 在 pytest 中若被**其它 fixture 复用**，N-3 无法从 fixture 层面阻断。R17 的建议是**每个用 ctx 的测试新建自己的 `svc`**（见 T103-C 的伪代码 `ctx` + `svc` 都是本测试局部变量），而**不**在 `conftest.py` 里共享 `svc`。编码阶段落实。

### 3.5 `_TestContext`（R17 版，替代 R16 §5.2）

```python
FINAL_JOIN = 1.0
WAIT       = 2.0           # 工作线程等待许可的最长时间（_wait 用）

# 4 状态常量（仅用于诊断与断言；真实状态由 is_alive 判定）
ABORTED          = "aborted"
EXITED           = "exited"
JOIN_TIMED_OUT   = "join_timed_out"
STILL_ALIVE      = "still_alive"


class _TestContext:
    """一次测试的中止状态与线程登记。不可复用、不可跨测试共享。"""

    def __init__(self):
        self.abort = threading.Event()
        self.threads = []
        self._closed = False

    # ---------- 线程 ----------
    def start(self, target, *, name):
        thread = threading.Thread(name=name, daemon=True, target=target)
        self.threads.append(thread)
        thread.start()
        return thread

    # ---------- join（R17：状态模型取代布尔量） ----------
    def describe(self, thread, timeout):
        """返回 (state, detail)。R17 的 join-recheck 约束 X-1 在这里落实。"""
        try:
            thread.join(timeout)
        except BaseException as error:                   # noqa: BLE001 - 收集，不中断
            return JOIN_TIMED_OUT, f"join raised {type(error).__name__}"
        if not thread.is_alive():
            return EXITED, ""                            # ★ 唯一可推出“已退出”的判据
        return STILL_ALIVE, f"still alive after {timeout}s"

    def join_all(self, threads=None, *, timeout=WAIT):
        """逐个 join 并复检；返回 failures 列表（不直接 fail，便于 scenarize）。"""
        targets = self.threads if threads is None else list(threads)
        failures, states = [], {}
        for thread in targets:
            state, detail = self.describe(thread, timeout)
            states[thread.name] = (state, detail)
            if state != EXITED:
                failures.append(f"{thread.name}: {state} {detail}".strip())
        if failures:
            self.abort.set()                              # 先放走 _wait 里的线程
        return failures, states                           # 由调用方决定 fail / skip

    # ---------- 生命周期 ----------
    def __enter__(self):
        assert not self._closed, "_TestContext 不可复用"
        return self

    def __exit__(self, exc_type, exc, tb):
        self.abort.set()                                  # 无条件
        failures, states = self.join_all(timeout=FINAL_JOIN)
        self._closed = True
        if failures and exc is None:
            # 本测试没有其它失败：清理失败就是测试失败（不是 warn）
            raise pytest.fail.Exception(                   # pytest.Failed
                "线程未能退出，本次观测作废（N-3）：" + "；".join(failures))
        if failures and exc is not None:
            # 已有测试异常：保留原异常（Q-5），把线程泄漏信息挂到 exc 上供报告查看
            setattr(exc, "_ctx_states", states)            # 不改掷出行为
            raise exc                                       # 原异常不被覆盖
        return False
```

**三路结局表（Q-5 的落实）**：

| 场景 | `exc` | 线程状态 | `__exit__` 行为 |
|---|---|---|---|
| 全部 `EXITED` | 任意 | 全 `EXITED` | 正常 `return False` |
| 有 `STILL_ALIVE`，测试本身**成功** | `None` | 至少一个非 `EXITED` | **`pytest.fail`**（不是 warn） |
| 有 `STILL_ALIVE`，测试本身**已失败** | 非 `None` | 至少一个非 `EXITED` | **保留原异常**；线程信息挂到 `exc._ctx_states`，不覆盖 |

> **注意**：`pytest.fail.Exception` 在 pytest 中即 `Failed` 异常；R16 直接用 `pytest.fail(...)` 会**立刻抛出**并跳过 `finally` 之后的代码，R17 用 `raise pytest.fail.Exception(...)` 显式构造，便于在 `__exit__` 中精确控制。**这是编码阶段的细节，R17 仅规定语义。**

### 3.6 I-1 … I-6 重定义（不再承诺不可保证的线程退出）

| 编号 | R16 原文 | R17 重定义 | 可验证性 |
|---|---|---|---|
| I-1 | 一个测试的 abort 不影响另一个测试 | **保留**：`abort` 是 `_TestContext` 实例字段 | `ctx.abort is not other.abort` |
| I-2 | 测试结束时**一定**置 abort | **保留**：`__exit__` 无条件 `self.abort.set()` | 代码路径单一，无 early return |
| I-3 | 测试结束时**一定** join 所有线程 | **改写**：`__exit__` **一定**调用 `join_all`；join 的**结果**被复检（X-1）；**不**承诺线程退出 | `join_all` 的返回值/描述即证据 |
| I-4 | 旧线程不会读到“被重置的 abort” | **保留 + 补**：旧线程只持有旧的 `abort`，且它在 `__exit__` 已置位；**但**旧线程可能仍在运行（Q-2），此时**N-3 触发** | `states` 显示 `STILL_ALIVE` |
| I-5 | 不存在模块级可变状态 | **保留**：`WAIT`/`WINDOW`/`FINAL_JOIN` 是常量 | grep 无模块级 Event |
| I-6 | ctx 不可复用 | **保留**：`__enter__` 断言 `not self._closed`；`__exit__` **先** `self._closed = True`（R16 在 `finally` 里，OK） | 两次 `with` 同一 ctx → 第二个 `AssertionError` |

**R17 不再声称**：`I-3` 的任何形式“线程已退出”；`I-4` 的任何形式“旧线程不会继续访问 svc”。

### 3.7 与 R16 的差异

| R16 | R17 |
|---|---|
| `join_all` 直接 `pytest.fail` | `join_all` 返回 `(failures, states)`，调用方决定 fail/skip |
| `__exit__` 在已有异常时 `warnings.warn` | `__exit__` 在已有异常时**保留原异常**，挂 `_ctx_states` |
| `join_all` 用 `is_alive()` 断言但**没有复检**语义 | `describe()` 在 `join` 超时后**复检** `is_alive()` |
| 只有“存活/未存活”两态 | 4 状态模型（`ABORTED / EXITED / JOIN_TIMED_OUT / STILL_ALIVE`） |
| 无 N-3 | **N-3：线程残留 ⇒ 共享 `svc` 不可复用 + 观测作废** |
| `_release_all_events(ctx)` 在表中但未定义 | **`_release_all_events` 删除**（被 `ctx.abort.set()` 直接替代） |
| `_start` “薄包装” | **删除 `_start`** |

---

## 四、P1-2：ResultBox 的读取契约（`_run_t103_c` 全部读取点）

### 4.1 R16 的读取点（问题）

R16 §3.5：

```python
observed["a_outcome"] = box_a.result_or_exception()
observed["b_outcome"] = box_b.result_or_exception()
```

两行都**不抛**，返回“值或异常对象”。R16 §4.5 T-3 明确说“主线程**必须**通过 `_raise_if_exception` 读取，否则超时会被静默吞掉”。**这两行违反了 T-3。**

### 4.2 读取点全表（`_run_t103_c` 中所有 box 读取位置）

| # | 位置 | R16 写法 | R17 写法 | 理由 |
|---|---|---|---|---|
| R-1 | `_run_t103_c` 末尾 `a_outcome` | `box_a.result_or_exception()` | `_read_outcome(box_a, "t103c-a")` | 统一读契约 → §4.3 |
| R-2 | `_run_t103_c` 末尾 `b_outcome` | `box_b.result_or_exception()` | `_read_outcome(box_b, "t103c-b")` | 同上 |
| R-3 | T103-C 测试体 `a_outcome` 判定 | `assert isinstance(observed["a_outcome"], CommandPlan)` | `_assert_plan(observed, "a")` | 走 `observed` 里已读过的值，避免二次读 box |
| R-4 | T103-C-neg 测试体 | 同上 | `_assert_plan(observed, "a")` | 同上 |
| R-5 | T103-REG | `_raise_if_exception(boxes["a"], "reg-a") == "A"` | **保留** | R16 已正确 |
| R-6 | T103-A | `_raise_if_exception(box_a, "t103a-A")` | **保留** | R16 已正确 |

**R17 规则**：**任何**主线程对 box 的读取点，**必须**走 `_read_outcome`（用于 T103-C 系列，因为它需要区分业务/基础设施）或 `_raise_if_exception`（其它测试，直接抛）。**不允许**裸调 `result_or_exception()` 之外的隐式读取。

### 4.3 `_read_outcome`：业务异常 vs 基础设施异常

```python
# 业务异常：被测代码按设计可能抛出的异常；它们不影响“本次测试是 UNKNOWN 还是缺陷证据”
_BUSINESS_EXCEPTIONS = (PlanStateError, CommandRunError)

# 基础设施异常：测试自身机制故障；必须让测试失败，不能被写成 UNKNOWN
_INFRA_EXCEPTIONS = (_WaitTimeout, _TestAborted)


def _read_outcome(box, name):
    """读 box，按异常类别分流；返回 (kind, value)。

    kind == "ok"      → value 是返回值
    kind == "business"→ value 是业务异常对象（调用方按 UNKNOWN 处理，但**保留**在 observed 里）
    kind == "infra"   → **重新 raise**（测试失败，不是 UNKNOWN）
    """
    outcome = box.result_or_exception()
    if isinstance(outcome, _INFRA_EXCEPTIONS):
        raise outcome                                    # 基础设施失败：直接失败
    if isinstance(outcome, _BUSINESS_EXCEPTIONS):
        return "business", outcome
    if isinstance(outcome, BaseException):
        # 其它异常（例如 AssertionError 来自 ResultBox 内部？—— 实际不会，ResultBox 在
        # 本线程内不会抛；但若控件被改坏，必须让测试失败而不是静默）
        raise outcome                                    # 未归类 = 基础设施失败
    return "ok", outcome
```

**要点**：

| # | 要点 |
|---|---|
| O-1 | `_WaitTimeout` 与 `_TestAborted` **必须**让测试失败（`raise outcome`），不能被归类为 UNKNOWN |
| O-2 | `PlanStateError` / `CommandRunError` 视为**业务异常**：在 T103-C-neg 中，A 抛这个异常是合法的（B 先完成时 A 应抛 `CODE_SERVICE_POISONED`） |
| O-3 | B 抛**任何**异常（不只是业务异常）都**不能**被 UNKNOWN 吞掉；见 O-4 |
| O-4 | T103-C-neg 里 **B 的异常**：B 是变体线程，条件是“B 必须成功返回 `False`”。若 B 抛异常（例如 `_mark_poisoned` 被 monkeypatch 改坏），这**不是** UNKNOWN，而是**变体注入失败**——必须让测试失败（不是 skip） |

### 4.4 T103-C-neg 不得把 B 自己的异常误判为 UNKNOWN

R17 在 `_run_t103_c` 的返回值中**保留 `b_outcome` 的 kind 与 value**；两个测试体的判定规则如下：

```python
def _assert_b_ok(observed):
    """B 的结局必须是 ok/business 之外——B 成功返回 False 才是变体的有效运行。"""
    kind, value = observed["b_outcome"]
    if kind == "infra":
        raise value                                     # 已在 _read_outcome 抛出，这里兜底
    if kind == "business":
        return ("b_business", value)                    # 交由测试体判定
    return ("b_ok", value)
```

| 测试体 | B 的 `kind` | R17 判定 |
|---|---|---|
| T103-C（正确实现） | `"ok"`，值为 `False` | 合法；断言 `fence_at_publish_exit is False` |
| T103-C（正确实现） | `"business"` | **fail**（正确实现上 B 不应抛业务异常；B 是 `_mark_poisoned` 调用，正常情况下返回 bool） |
| T103-C-neg（变体） | `"ok"`，值为 `False` | 合法；断言 `fence_at_publish_exit is True` 当且仅当 `ENTERED_FENCED` |
| T103-C-neg（变体） | `"business"` | **fail**（变体不抛业务异常；抛了 → 注入失败） |
| T103-C-neg（变体） | `"infra"` | **fail**（`_read_outcome` 已抛） |
| 任一 | `"ok"` 但值不是 bool | **fail**（`_mark_poisoned` 契约是返回 bool） |

**结论**：**B 的任何异常都不会被写成 UNKNOWN**。UNKNOWN 只来自 **A 的业务异常 + 三态判定**，不来自 B。

### 4.5 T-1 … T-5 更新

| 编号 | R16 原文 | R17 表述 |
|---|---|---|
| T-1 | `_wait` 永不工作线程内 `pytest.fail` | 保留 |
| T-2 | `_WaitTimeout` 继承 `BaseException` | 保留 |
| T-3 | 主线程**必须**通过 `_raise_if_exception` 读取 | **改写**：主线程读取点**必须**经 `_read_outcome`（T103-C 系列）或 `_raise_if_exception`（其它）；**禁止**裸 `result_or_exception()` |
| T-4 | `join_all` 无条件检查所有线程 | 保留（R17 `describe` + `join_all` 的 `for` 不短路） |
| T-5 | 测试在 `with _TestContext():` 块结束后**一定** join 所有线程 | **改写**：`__exit__` **一定**调用 `join_all`；**不**承诺线程退出（见 §三 I-3、N-3） |

### 4.6 修订后的 `_run_t103_c`（仅差量）

```python
def _run_t103_c(svc, monkeypatch, fence_event, *, ctx):
    # ... 前置与 R16 §3.5 相同；seq = itertools.count(1) 保留 ...

    a_may_publish.set()
    ctx.join_all([a_thread, b_thread])
    # ★ R17：不再 result_or_exception() 裸读
    observed["a_outcome"] = _read_outcome(box_a, "t103c-a")
    observed["b_outcome"] = _read_outcome(box_b, "t103c-b")
    observed["final_fence"] = _fence_state(svc)
    observed["plan_ids"] = tuple(p.plan_id for p in svc.open_plans())
    return observed
```

> **注**：`ctx.join_all([a_thread, b_thread])` 在 R17 返回 `(failures, states)`；若 `failures` 非空，调用方应最先 fail（线程未退出 ⇒ N-3）。R16 的 `obs` 结构里再加一个 `"ctx_states"` 键。
>
> ```python
> failures, states = ctx.join_all([a_thread, b_thread])
> if failures:
>     pytest.fail("N-3：线程未退出，观测作废：" + "；".join(failures))
> observed["ctx_states"] = states
> ```

---

## 五、P1-3：reach-path 的完整证据链

### 5.1 为什么 R16 的 14 错、15 对

R16 §7.2 的说明对 `:694` 用了两种口径，在**同一张表**里混用：

- 对 `edit_args:414` 行（`:232` 的入口）：标“锁内调用”——**按动态锁状态**。
- 对 `_project_root:694` 行：标“无锁”——**按静态函数体**。
- **没有**把 `propose:263 → create_plan` 计入（R16 的 `:232` 行漏了它）。
- **没有**把 `create_plan:220 → _project_root:694` 计入（这两行是**同一张表**中对同一条调用边的不同侧面）。

R17 用**一个**计数定义消解这一切，脚本见 §5.5，输出见附录 A。

### 5.2 唯一官方计数定义（R17 起生效）

> **reach-path（锁内日志可达路径）= 所有满足以下三条的 (日志调用点, 有序调用链) 对：**
>
> 1. **有序调用链** 从某个**公开入口方法** `E` 开始（入口自身的方法体不算在链里；链是 `E → f1 → f2 → … → fn` 的 `self.X(...)` 调用序列，**不含** `E` 自身的方法体）。
> 2. 链是**无环**的（同一函数在同一链中不得出现两次）。
> 3. 该链的**动态锁状态**为“持有 `self._lock`”：即沿链**至少有一次** `self.X(...)` 调用点**落在其所在函数的 `with self._lock:` 块内**，或**目标日志行本身**落在其所在函数的 `with self._lock:` 块内（后一种覆盖“入口自己就在锁内打日志”的情形）。
>
> **同一 (日志调用点, 链)** 只计一次（**去重**）。不同链 → 不同路径。

**这是唯一的定义。** R17 以及后续轮次引用“reach-path”一律用它。以下说明 6 个具体问题：

#### 5.2.1 公开入口集合（**由源码确定**）【C】

`CommandRunService` 的**非下划线方法**（`ast` 检查 `service.py:165-845` 的 `ClassDef.body`）：

```text
create_plan, propose, confirm, authorize, refuse, expire, edit_args,
start_run, finish_run, cancel_current, stop_all,
starting_plan, starting_seconds, snapshot_for, plan, open_plans,
refused_plans, authorized_plan, running_plan, records, forget_project
```

共 **21** 个（与 R16 §7.5 的“21 种 Txn”无直接关系，这里指方法数量）。它们的**任何**调用都视为从入口出发。

> **【U】U-9**：`__init__` 不是入口（不参与 reach-path）。

#### 5.2.2 函数调用边（**由 AST 确定，`self.X(...)` 形式**）【C】

只认 `self.<name>(...)` 形式。`_root_for(project_id)`（在 `__init__` 中保存的回调属性）**不是** `self._xxx` 方法，故 **不** 计入边集合——这符合“回调不是同一把锁下的服务方法”的语义。

脚本按函数逐个收集 `(行, 被调方法)`；`in-lock` 由该行是否落在该函数的某个 `with self._lock:` 区间判定。附录 A 的脚本输出包含**每条完整链**（不只是调用边）。

#### 5.2.3 每条路径的锁持有状态

- **动态锁状态**按**链上任意一次在锁内的边**判定，**不**按“目标行是否在锁内”单独判定。
  - 例：`:694` 在 `_project_root` 内（`_project_root` 自身无锁），但路径 `authorize → _project_root:330` 的边 `authorize:330` **在锁内** → 该路径为**锁内路径**。
  - 例：路径 `create_plan → _project_root:220` 的边 `create_plan:220` **在锁外** → 该路径为**锁外路径**（不计入 15）。
- **`:232` 的公共入口**：主线程直接调 `svc.create_plan(...)`；`:232` 在 `create_plan` 自己的 `with self._lock:` 内 → **入口自身在锁内** → 路径为锁内（按 5.2 规则 3 的后半句）。
- **`:232` 的 `propose → create_plan`**：`propose:263` 的边**在锁外**（`propose` 无锁）；目标 `:232` **在锁内** → 按规则 3 后半句，**计入**。**R16 漏了这一条。**
- **`:232` 的 `edit_args → create_plan`**：`edit_args:414` 在锁内 → 计入。**注意**：`propose:263` 是**非重入链**（`propose` 无锁）与 `edit_args:414`（重入链）**不同**；§5.2.5 的“排除重入”敏感性只减 `edit_args` 的两条，不减 `propose`。
- **`:596` 的 `start_run → finish_run`**：`start_run:545` 在锁内 → 计入；`finish_run` 公共入口的 `:596` 在锁内 → 计入。
- **`:694` 的 `edit_args → create_plan → _project_root`**：`edit_args:414` 在锁内 → 计入；`:220` 在锁外，但链上已有锁内边。

#### 5.2.4 去重规则

- 同一 `(目标行, 链)` 只计一次。同一条边可能因**循环**被多次访问（见 §5.2.6）；R17 的脚本用“链中函数名去重”防止重复。
- **`:232` 的公共入口**（链 = `[create_plan]`）与 **`edit_args → create_plan`**（链 = `[edit_args, create_plan]`）是**两条不同路径**。
- **`:232` 的 `propose → create_plan`** 与 **`create_plan` 公共入口** 也是两条不同路径。
- **`:232` 的 `propose → create_plan`** 是**非重入**链：`propose` 自身无锁，`create_plan` 被调用时**先**执行 `:220`（锁外）**后**进 `:221`；`:232` 在 `:221` 的 `with` 内 —— 入口在锁内是**目标行**锁内，不是**链**锁内。

#### 5.2.5 RLock 重入的判决（**U-7 正式关闭**）

**R17 决定：计入。** 理由与论证：

1. **度量目的**：本口径度量的是“**在持有 `self._lock` 的状态下可以到达哪些 `logger` 调用点**”。RLock 重入并不改变“持有”这一事实；`edit_args:414` 调用 `create_plan` 时，`:220` 与 `:232` 都在**持锁**中执行。
2. **迁移视角**：B2-B 要把这些 `logger` 调用迁移到锁外。`edit_args → create_plan` 这条链意味着**迁移 `:232` 时**要考虑 `edit_args` 的上下文（`create_plan` 的 `:232` 若搬出锁，`edit_args` 调用它时也出锁；这是两个调用点，**两份**迁移成本）。
3. **若排除重入会怎样**：`reach-path` 减为 **13**（`:232` 减 1（`edit_args:414`）、`:694` 减 1（`edit_args:414→create_plan:220`）；`propose:263` **不**是重入边，仍计入）。R17 **不**采用这一口径，理由 1+2 足以否决。
4. **R17 的统一表述**：
   > U-7 关闭：`reach-path` **计入** RLock 重入入口。排除重入的口径 = 13，仅作为敏感性分析，**不**作为官方口径。

#### 5.2.6 递归与循环路径

- **函数内循环**（`for request in parsed.commands: plans.append(self.create_plan(...))`，`propose:262-266`）：R16/R17 把循环体中的调用边**只计一次**，因为循环次数不影响“该调用点是否在锁内”。
- **函数间递归**：本轮 `service.py` 中**没有** `self.X` 形式的函数间递归（脚本以“链中函数名去重”兜底，若未来出现递归，圈内只保留首次出现的链）。
- **重复边**：同一函数多次调 `self.X`，按不同行计为不同边（`authorize` 对 `_move` 的 `:339`/`:362`、`start_run` 对 `_project_root` 的 `:496`、`finish_run` 的 `:572`）。

### 5.3 逐调用点（R17 官方计数，附 R16 对照）

| # | 行 | 函数 | 级别 | lock-site | reach-path（R17 官方） | R16 写的 | 差异原因 |
|---|---|---|---|---|---|---|---|
| 1 | `:232` | `create_plan` | info | ✅（`:221`） | **3**：`create_plan` 公共、`propose:263`、`edit_args:414` | 2 | R16 漏 `propose:263`（F-7） |
| 2 | `:342` | `authorize` | warning | ✅（`:317`） | 1：`authorize` 公共 | 1 | — |
| 3 | `:355` | `authorize` | warning | ✅ | 1：`authorize` 公共 | 1 | — |
| 4 | `:369` | `authorize` | info | ✅ | 1：`authorize` 公共 | 1 | — |
| 5 | `:434` | `edit_args` | info | ✅（`:407`） | 1：`edit_args` 公共 | 1 | — |
| 6 | `:487` | `start_run` | warning | ✅（`:470`） | 1：`start_run` 公共 | 1 | — |
| 7 | `:596` | `finish_run` | info | ✅（`:571`） | 2：`finish_run` 公共、`start_run:545` | 2 | — |
| 8 | `:694` | `_project_root` | exception | ❌（自身） | **3**：`authorize:330`、`start_run:496`、`edit_args:414→create_plan:220` | 3 | — |
| 9 | `:769` | `_expire_previous_authorization` | warning | ❌ | 1：`authorize:364` | 1 | — |
| 10 | `:844` | `_git_config_reasons` | exception | ❌ | 1：`start_run:499→_check_target_before_start:824` | 1 | — |
| | | | | **lock-site = 7** | **reach-path = 15** | 14 | **多 1 条 `propose:263`** |

**reach-path 15 的分项**：`:232`×3 + `:342/:355/:369/:434/:487`×5 + `:596`×2 + `:694`×3 + `:769`×1 + `:844`×1 = **15**。
**校验**：`lock-site 7`（`:232/:342/:355/:369/:434/:487/:596`，**每个调用点**的直接 lock-site）+ 经锁边可达的 8 条（`:232` 的两条：`propose:263`/`edit_args:414`；`:596` 的一条：`start_run:545`；`:694` 的三条；`:769` 的一条；`:844` 的一条）= **15**。✔

**函数数量 = 8**（`:232/:342/:355/:369/:434/:487/:596/:694/:769/:844` 归属函数去重）：`create_plan`、`authorize`、`edit_args`、`start_run`、`finish_run`、`_project_root`、`_expire_previous_authorization`、`_git_config_reasons`。**【C】** `_check_target_before_start` 与 `propose` **不含** `logger.*`，**不计入**函数列。

### 5.4 四条计数的互相校验

| 口径 | R17 值 | 校验式 |
|---|---|---|
| 日志调用点 | **10** | 逐行见 §5.3 第 1–10 行；`grep -c 'logger\.\(info\|warning\|debug\|exception\|error\|critical\)(' = 16`，其中 `:267/:534/:542/:547/:609/:621` **6 条在锁外/不在路径上**，**不**影响“调用点 10”（调用点只数**直接落在锁块内**或**经锁边可达**的 10 条；`:267` 等 6 条是锁外调用点，**不**计入本口径） |
| lock-site | **7** | `:232/:342/:355/:369/:434/:487/:596`，每个调用点**恰好一次**（`authorize` 三个调用点同处一个 `with`） |
| reach-path | **15** | §5.3 分项，脚本复核见附录 A |
| 涉及函数 | **8** | 10 个调用点去重 |

> **【C】与 R16 的调用点/函数数一致；差异只在 reach-path（14 → 15）。** `lock-site 7` 与 `调用点 10` 三项一致，说明差异纯粹来自**多算了一条 R16 漏掉的入口**，不是其它口径变了。

### 5.5 附录 A：真正的 path 枚举脚本（**不是**“直接调用关系打印”）【C】

R16 §7.4 的脚本只打印 `self.*` 的**直接调用**与 `logger.` 行，**不枚举路径**。R17 的脚本：

1. 沿 `self.X` 边做**深度优先**展开（无环，链中函数名去重）；
2. 对每条**完整链**判定“链上是否有锁内边或目标行锁内”；
3. 按 `(目标行, 链)` **去重**；
4. 输出**每一条路径**（含锁状态），并给出分类合计。

脚本全文（仅使用 `ast`，不 import `service.py`）：

```python
"""R17 官方 reach-path 枚举器。
输入：app/projects/command_runs/service.py
输出：每个日志调用点的全部 (链, 锁状态) 对 + 分类合计
"""
import ast
from collections import defaultdict

PATH = "app/projects/command_runs/service.py"
tree = ast.parse(open(PATH, encoding="utf-8").read())
cls = [n for n in tree.body
       if isinstance(n, ast.ClassDef) and n.name == "CommandRunService"][0]
M = {}
for fn in cls.body:
    if not isinstance(fn, ast.FunctionDef):
        continue
    locks = [(w.lineno, w.end_lineno) for w in ast.walk(fn)
             if isinstance(w, ast.With)
             and any("self._lock" in ast.unparse(i.context_expr) for i in w.items)]
    logs = sorted(n.lineno for n in ast.walk(fn)
                  if isinstance(n, ast.Call)
                  and isinstance(n.func, ast.Attribute)
                  and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger")
    edges = sorted((n.lineno, n.func.attr) for n in ast.walk(fn)
                   if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute)
                   and isinstance(n.func.value, ast.Name) and n.func.value.id == "self")
    M[fn.name] = dict(locks=locks, logs=logs, edges=edges)

def static_held(name, ln):
    return any(a <= ln <= b for a, b in M[name]["locks"])

def walk(name, trace, held, out):
    # 记录本函数内所有日志调用点
    for ln in M[name]["logs"]:
        out.append((ln, tuple(trace), held or static_held(name, ln)))
    # 沿边扩展
    for (cl, callee) in M[name]["edges"]:
        if callee in M and callee not in {t[0] for t in trace}:
            walk(callee, trace + [(callee, cl)], held or static_held(name, cl), out)

ENTRIES = ["create_plan", "propose", "confirm", "authorize", "refuse", "expire",
           "edit_args", "start_run", "finish_run", "cancel_current", "stop_all",
           "starting_plan", "starting_seconds", "snapshot_for", "plan", "open_plans",
           "refused_plans", "authorized_plan", "running_plan", "records", "forget_project"]

TARGETS = {232, 342, 355, 369, 434, 487, 596, 694, 769, 844}

out = []
for e in ENTRIES:
    walk(e, [(e, 0)], False, out)

seen, sites = set(), defaultdict(list)
for ln, tr, h in out:
    key = (ln, tuple(tr), h)
    if key in seen:
        continue
    seen.add(key)
    if ln in TARGETS:
        sites[ln].append((tr, h))

for ln in sorted(sites):
    il = [(t, h) for t, h in sites[ln] if h]
    print(f":{ln}  total={len(sites[ln])} inlock={len(il)}")
    for tr, h in sites[ln]:
        print("    ", " -> ".join(f"{a}:{b}" for a, b in tr), "[INLOCK]" if h else "[out]")
print("TOTAL in-lock reach-paths =",
      sum(1 for ln in sites for _, h in sites[ln] if h))
print("TOTAL all-variant      =", sum(len(v) for v in sites.values()))
```

**脚本界限（必须写清，不得含糊）**：

| # | 脚本**能**证明 | 脚本**不能**证明 |
|---|---|---|
| B-1 | 凡 `self.X(...)` 形式的方法调用边，均被列举 | 通过 `getattr(self, "x")()`、`handler` 回调、模块级函数间接调用**不**被展开 |
| B-2 | 链无环时，路径**完整** | 若存在递归/环，链被截断（本轮源码无此类） |
| B-3 | 每条路径的锁状态按“链上是否有锁内边”判定 | 若某函数在**运行时**被 monkeypatch 包装成在锁内，静态脚本**看不到**（本轮无此情况） |
| B-4 | 输出 15 与 §5.3 的分项一致 | 不代表“15 是唯一可能数”——若把 `self._root_for` 回调视作调用边、或把 RLock 重入排除，会有其它合法口径（见 5.2.5） |

> **R17 的表述规范**：§5.5 脚本**只**能称为“reach-path 枚举器”，且**只**在 §5.2 定义的“`self.X` 边 + 链无环 + 动态锁状态”口径下成立。R16 §7.4 的“生成脚本”在 R17 中被**替换**为本文 §5.5；**R16 原文不动**，但 R17 明确指出 R16 §7.4 **不是** reach-path 统计工具。

### 5.6 T117-d / T117-e 的完整执行场景与断言依据（P2-4）

R16 只有一行“edit_args 内调用 create_plan → 断言锁外输出”。R17 补全：

#### T117-d：`edit_args → create_plan` 的锁外日志

**前置条件**
- `svc = CommandRunService(project_root_for=raising_project_root)`；`raising_project_root(pid)` 抛 `RuntimeError("boom")`。
- 一个已完成 `authorize` 的 plan `P`（`svc.authorize(P, ...)` 返回 plan）。
- 一个日志记录器：`caplog` 或自定义 `Handler` 捕获 `logger` 输出。
- `svc._mark_poisoned` 未注入（使用真实实现）。

**调用序**
1. 主线程调 `svc.edit_args(P.plan_id, ["--version"])`。
2. `edit_args:407` 进 `with self._lock:`。
3. `edit_args:413` 调 `expire(P.plan_id)`；`expire:387` 进 `with self._lock:`（RLock 重入）。
4. `edit_args:414` 调 `create_plan(new_request)`；`create_plan:220` 调 `_project_root(new_request.project_id)`。
5. `_project_root:692` 调 `self._root_for(pid)` **抛 `RuntimeError`**。
6. `_project_root:694` `logger.exception("project_root_for failed ...")`；**此时持锁**（`:407` 的 `with`）。
7. `_project_root` 返回 `None`（`:693-696`，`except Exception` 后 `return None`）。
8. `create_plan:221` 进 `with self._lock:`（RLock 重入）。
9. `:232` `logger.info("command_plan_created: ...")`；**此时持锁**。
10. `create_plan` 返回 plan。
11. `edit_args` 继续，最终 `:434` `logger.info("command_plan_edited: ...")`；**此时持锁**。
12. `edit_args` 返回 plan。

**观测点**
- `logger.exception`（`:694`）的**线程与锁状态**：`svc._lock._is_owned()` 在 `:694` 前后取样。
- `logger.info`（`:232`、`:434`）的**锁状态**：同上。

**断言依据（B2-B 之后）**
| # | 断言 | 依据 |
|---|---|---|
| A-1 | `edit_args` 的返回值与 R16 迁移前**相同**（同一 plan 的 `plan_id`/`state`/`version`） | 迁移只改日志位置，不改状态机 |
| A-2 | `:694` 的日志**发生在锁外**（`_is_owned() == False`） | R16 §4.5 M-8 的迁移形状 `_project_root` 返回 `(root, reason)`，由调用者出锁输出 |
| A-3 | `:232` 的日志**发生在锁外** | 同上 M-1 |
| A-4 | `:434` 的日志**发生在锁外** | 同上 M-5 |
| A-5 | 日志事件名与迁移前一致（`project_root_for failed...`、`command_plan_created...`、`command_plan_edited...`） | R16 §4.1 的口径：迁移不改事件名 |
| A-6 | `:694` 的**异常对象**保持原类型（`RuntimeError`），不被 `_safe_log` 改写 | R16 §4.5 M-8 要求 `_project_root` 只记录**原因**，异常本身由调用方处理 |

**失败判据**：A-1 不一致 ⇒ 迁移改坏了状态机；A-2/A-3/A-4 任一显示锁内 ⇒ 迁移不完整；A-5 不一致 ⇒ 观测口径变了；A-6 不一致 ⇒ 异常被误吞。

#### T117-e：单独覆盖 `:694` 的第三个 reach-path

**与 T117-d 的区别**（**断言**不同、**共用夹具**）：
- T117-d 断言 **`:232` 与 `:434` 也出锁**（三条日志的锁状态）。
- T117-e **只**断言 **`:694` 这一条**，且**要求**它的触发点**必须**来自 `edit_args → create_plan → _project_root`（**不是** `create_plan` 公共入口）。

**前置条件**（在 T117-d 基础上再加）
- `create_plan` 公共入口**不可**被本测试调用——否则 `:694` 可能来自公共入口，无法区分。
- 具体做法：`_project_root` 只在**`edit_args`** 的 `create_plan` 调用里抛；公共 `create_plan` 路径本测试不触发。
- 设 `svc._call_log = []`（**不**做，保持只读）；R17 的替代做法：**统计 `_project_root` 的调用次数** `calls["_project_root"]` 为 1，且该次**位于 `edit_args` 内**（以线程 ID 与 `svc._lock._is_owned()` 取样证明）。

**调用序**（**不**含公共 `create_plan`）
1. `svc.edit_args(P.plan_id, ["--version"])`。
2. 同上 T117-d 的步骤 2–7。
3. **不**调公共 `create_plan`。

**观测点**
- `:694` 的日志**只**出现 **1** 次。
- 该次的线程 ID == 主线程 ID（T117-e 在主线程跑；若要跨线程，用 `ctx`）。
- 该次的锁状态：`_is_owned() == True`（**迁移前**）/ `False`（**迁移后**）。
- `create_plan` 的返回：`None` 或抛错，均**不**由 T117-e 断言（T117-d 承担）。

**断言依据**
| # | 断言 | 依据 |
|---|---|---|
| E-1 | `:694` 的日志事件**恰好一次** | 本测试只有 `edit_args` 一条路径可达 `_project_root` |
| E-2 | 该次的锁状态在**迁移前**为 `True`，**迁移后**为 `False` | M-8 的迁移形状 |
| E-3 | `:232` 的日志**不**出现（因为 `create_plan` 被 `_project_root` 抛错打回，`report.allowed` 未定义？）—— **反思**：`:232` **会**出现（`create_plan:221` 的 `with` 在 `_project_root` 之后，`:232` 在 `with` 内，`create_plan` 正常返回） | E-3 改为：`:232` 出现**恰好一次**，且其锁状态迁移前为 `True`、迁移后为 `False` |
| E-4 | `edit_args` 的返回值与 T117-d 相同（同一输入） | 两个测试的前置相同 |

**失败判据**：E-1 出现 0 次或 ≥2 次 ⇒ 路径不唯一/漏算；E-2 迁移后仍为 `True` ⇒ M-8 未落实；E-3 出现次数不为 1 ⇒ 公共入口混入（**E-3 用于区分 T117-e 与 T117-d**）。

> **【U】U-10**：E-2 的“迁移前”断言在 B2-B **之前**无法跑（代码未迁移），只能跑“迁移后”。R17 的编码阶段建议：T117-e 只用 **`_is_owned() == False`** 作为**唯一**断言，把“迁移前为 True”写入**注释**（作为设计意图），避免测试在 B2-B 之前**因未迁移而失败**。

### 5.7 与 R16 §七 的对照

| 项目 | R16 | R17 |
|---|---|---|
| `:232` 的入口 | 2（公共 + `edit_args`） | **3**（公共 + `propose` + `edit_args`） |
| `:694` 的入口 | 3（`authorize`/`start_run`/`edit_args→create_plan`） | 3（不变） |
| reach-path | 14 | **15** |
| lock-site / 调用点 / 函数 | 7 / 10 / 8 | 7 / 10 / 8 |
| 脚本 | §7.4 只打印直接调用 | §5.5 枚举完整链 |
| 定义 | 分散在 §7.1–§7.3 | §5.2 唯一官方定义 |

### 5.8 覆盖率矩阵更新（15 条）

| reach-path | 覆盖测例 |
|---|---|
| `:232`（1） ← `create_plan` 公共 | T117-a |
| `:232`（2） ← `propose:263` | **T117-f（新增）** |
| `:232`（3） ← `edit_args:414` | T117-d |
| `:342`（4）/ `:355`（5）/ `:369`（6） ← `authorize` | T117-a |
| `:434`（7） ← `edit_args` | T117-a |
| `:487`（8） ← `start_run` | T117-a |
| `:596`（9） ← `finish_run` 公共 | T117-a |
| `:596`（10） ← `start_run:545` | T117-a（`start_run` 正常跑完一次即覆盖） |
| `:694`（11） ← `authorize:330` | T117-b |
| `:694`（12） ← `start_run:496` | T117-c |
| `:694`（13） ← `edit_args:414→create_plan:220` | T117-e |
| `:769`（14） ← `authorize:364` | T117-b |
| `:844`（15） ← `start_run:499→824` | T117-c |

**T117-f（新增）**：`svc.propose(project_id, "q", text="git status")` → `propose:263` 调 `create_plan` → `:232` 输出。断言 `:232` 的日志事件 `command_plan_created` **迁移后**在锁外输出（与 T117-a 的公共入口分开计数），且 `propose` 自身**无锁**（`_is_owned()` 在 `:263` 前后为 False）。

> **【U】U-11**：T117-f 与 T117-a 共用夹具；R17 建议保留 `T117-f` 独立用例名，以便关闭表逐条对应。

---

## 六、P1-4：T103-C-neg 的观测边界

### 6.1 R16 的文字问题

R16 §3.2 的 `ENTERED_UNCONFIRMED` 行：

> `b_entered.is_set()` **且** `fence_event` 在 `A 放行前`**未**置位

“未置位”读起来是**已经发生的事实**；实际是“**在观测窗口结束时**，我们**还没有观测到**置位”。二者差别巨大。

### 6.2 三态的精确定义（**观测窗口**为准）

设：
- `WINDOW`：观测窗口时长（R16 取 `WINDOW = 0.2s`，R17 不变）。
- 观测窗口 `[t0, t1]`：`t0` = `b_thread` 启动之后**紧接** `b_entered.wait(WINDOW)` 开始；`t1` = `t0 + WINDOW`。
- `fence_event.wait(WINDOW)` 在 `[t1, t1+WINDOW]` 内**再**观测（见 6.4 的窗口收缩）。

| 状态 | **严格定义** | 语义 | 证据强度 |
|---|---|---|---|
| `ENTERED_FENCED` | `b_entered.is_set()` **为真**，且 `fence_event.is_set()` **在 `a_may_publish.set()` 之前**为真（按 6.4 的窗口时序） | 在窗口内**观测到** fence 写入 | **唯一**的变体缺陷证据（且仅当变体被注入） |
| `ENTERED_UNCONFIRMED` | `b_entered.is_set()` **为真**，且 `fence_event.is_set()` **在 `a_may_publish.set()` 之前**为假（或 `fence_event.wait` 在 `WINDOW` 内超时） | B 进入函数体，但在窗口内**未观测到** fence 写入 | **UNKNOWN**；**不**是“A 放行前无 Fence 写入”的证明 |
| `NOT_ENTERED` | `b_entered.wait(WINDOW)` 在 `[t0, t1]` 内**超时** | B 在窗口内未进入函数体 | **UNKNOWN** |

**关键措辞规范（R17 起强制）**：

| 不得写成 | 应写成 |
|---|---|
| “A 放行前**没有** fence 写入” | “在观测窗口内**未观测到** fence 写入” |
| “B 被锁挡住” | “B 已进入函数体，本窗口内 fence 写入未确认（可能被锁挡住，也可能调度延迟）” |
| “变体无缺陷” | “本次运行不构成缺陷证据（UNKNOWN）” |

### 6.3 为什么 `ENTERED_UNCONFIRMED` **不能**证明“A 放行前无 Fence 写入”

反例构造（**无需**注入，自然发生）：

1. 变体 B 在 `_mark_poisoned` 的**第一条语句**写 `self._fence.poison_fence = True`，第二条 `fence_event.set()`。
2. 调度器在“写 `True` 之后、`set()` 之前”抢占 B 线程。
3. B 在窗口内**未** `set()` → `ENTERED_UNCONFIRMED`。
4. 但 A 之后再读 `_fence.poison_fence` —— **已是 `True`**。

因此“未观测到 `fence_event` 置位”**不**能推出“未写入 fence”。R16 的“`未`置位”文字**默示**了这条不成立的反推。

### 6.4 窗口收缩（`fence_event.wait` 超时 → `a_may_publish.set()`）

R16 §3.5：

```python
if not b_entered.wait(WINDOW):
    observed["b_state"] = NOT_ENTERED
elif fence_event.wait(WINDOW):
    observed["b_state"] = ENTERED_FENCED
else:
    observed["b_state"] = ENTERED_UNCONFIRMED       # ← 这里到 a_may_publish.set() 之间是“漏检窗口”

a_may_publish.set()                               # ← 关键是这两行之间的时间
```

**漏检窗口** = 从 `fence_event.wait(WINDOW)` 返回（超时返回）到 `a_may_publish.set()` 之间的**主线程代码**。R16 中该窗口包括：
- `observed["b_state"] = ...` 赋值
- 条件语句分支
- 函数调用开销

R17 把它缩到**最小**，并**在放行前**做**最后一次** `is_set()` **复核**：

```python
# ---- 三态判定（R17：最小窗口 + 放行前复核） ----
entered = b_entered.is_set() or b_entered.wait(WINDOW)
fenced  = False
if entered:
    # 窗口内等待；返回 False = 超时
    fenced = fence_event.wait(WINDOW)
    if not fenced:
        # ★ 放行前最后一次复核：在 "wait 超时 → 下一行 set()" 之间
        fenced = fence_event.is_set()
observed["b_state"] = (
    NOT_ENTERED       if not entered else
    ENTERED_FENCED    if fenced    else
    ENTERED_UNCONFIRMED
)
a_may_publish.set()        # ← 放行
```

**收缩论证**：

| # | 事实 | 结论 |
|---|---|---|
| W-1 | `fence_event.wait(WINDOW)` 返回 False 时，**Fence 写入**发生在 `wait` 返回**之后**的情形**必然**被 `is_set()` 复核**捕获**（若在复核前写入） | 漏检窗口缩短到“复核之后 → `a_may_publish.set()`”之间 |
| W-2 | `is_set()` 是**无锁读取**（`Event` 的实现基于 condvar；`is_set()` 只读 flag） | 不会与 A 的写发生死锁 |
| W-3 | 复核之后到 `a_may_publish.set()` 之间**只有** `observed[...]` 赋值与 `set()` 调用 | 极短（通常纳秒级）；仍**不为 0**，见 W-4 |
| W-4 | **任何**有限代码都有漏检窗口 | “零漏检”**不可**保证；R17 只宣称“**收缩**”，**不**宣称消除 |
| W-5 | 若变体 B 在 `wait` 超时之后、`a_may_publish.set()` 之前写 fence，且恰好错过复核 → 状态为 `ENTERED_UNCONFIRMED`，**不**为 `ENTERED_FENCED` | 该次运行**不构成**证据，`skip` 为 UNKNOWN（**正确**的行为——宁可漏检，不可误报） |

> **R17 的结论**：`ENTERED_UNCONFIRMED` **永远**是 UNKNOWN；`WINDOW` 的两段等待 + 复核**降低**了漏检率，但**不**消除。见风险表 R-T103-NEG-NONDET。

### 6.5 伪代码：修订后的三态判定（完整函数）

```python
def _run_t103_c(svc, monkeypatch, fence_event, *, ctx):
    # ... R16 的主框架保留；以下替换 §3.5 的“三态判定”段 ...
    a_paused      = threading.Event()
    a_may_publish = threading.Event()
    b_entered     = threading.Event()
    seq           = itertools.count(1)
    observed      = {..., "b_state": None, "ctx_states": None}

    # ... publish_wrapper / thread_a / thread_b 同 R16 ...

    a_thread = ctx.start(thread_a, name="t103c-A")
    if not a_paused.wait(WAIT):
        a_may_publish.set()
        ctx.join_all([a_thread])
        pytest.fail("A 未到达发布前缀：疑似死锁")

    b_thread = ctx.start(thread_b, name="t103c-B")

    # ---- 三态判定（R17 窗口收缩 + 放行前复核） ----
    entered = b_entered.wait(WINDOW)
    fenced  = False
    if entered:
        fenced = fence_event.wait(WINDOW)
        if not fenced:
            fenced = fence_event.is_set()          # ★ 放行前复核
    observed["b_state"] = (
        NOT_ENTERED        if not entered else
        ENTERED_FENCED     if fenced    else
        ENTERED_UNCONFIRMED
    )
    a_may_publish.set()                            # ← 放行（在这之后 B 才可能写 fence）

    failures, states = ctx.join_all([a_thread, b_thread])
    observed["ctx_states"] = states
    if failures:
        pytest.fail("N-3：线程未退出，观测作废：" + "；".join(failures))

    observed["a_outcome"] = _read_outcome(box_a, "t103c-a")
    observed["b_outcome"] = _read_outcome(box_b, "t103c-b")
    return observed
```

> **注**：`b_entered.wait(WINDOW)` 返回 False 时，`fence_event` **不**再等——因为 B 未进入函数体，fence 不可能被写（**除非** B 在 `b_entered.set()` 与函数体入口之间被抢占到窗口之外，见下）。
>
> **[U] U-12**：B 的 `b_entered.set()` 是 `_call(box_b, svc._mark_poisoned, ...)` 之前的**第一条语句**；若 `b_entered.set()` 之后、`_mark_poisoned` 之前被抢占到 `WINDOW` 之外，则 `entered=True, fenced=False` → `ENTERED_UNCONFIRMED`（**正确**的 UNKNOWN）。这种情形下 A 放行后 B **会**写 fence，但**不在**观测窗口内。R17 接受这一点，并把它写进 `ENTERED_UNCONFIRMED` 的语义里（“B 已进入函数体，**但**窗口内未确认”）。

### 6.6 结论表更新（替换 R16 §3.6 第 2 条）

| # | R17 陈述 |
|---|---|
| 1 | T103-C-neg 的通过（`ENTERED_FENCED` 且 `F=True`）**是**缺陷可复现的证据。 |
| 2 | T103-C-neg 的 skip（`NOT_ENTERED` / `ENTERED_UNCONFIRMED`）**不是**“缺陷不存在”的证据；**`ENTERED_UNCONFIRMED` 也不是**“A 放行前无 Fence 写入”的证据。skip 必须写明 UNKNOWN 及原因。 |
| 3 | 本测例**不得**被引用为“R11 缺陷已被确定性覆盖”。确定性证据只有 T103-REG 与 Property B。 |
| 4 | 若 CI 中本测例长期 skip，应视为“阴性对照未生效”的信号，而不是“环境正常”。 |
| 5 | **观测窗口**是 `ENTERED_UNCONFIRMED` 的唯一边界；任何“A 放行前无 Fence 写入”的断言**超出**本测例能证明的范围。 |

### 6.7 风险表影响

| 风险 | R16 | R17 |
|---|---|---|
| R-T103-NEG-NONDET | 保留；三态后漏检窗口“更透明” | 保留；**新增 W-1…W-5 窗口分析**，漏检窗口被**收缩**但**未消除** |
| **R-T103-WINDOW-MISS（新增）** | — | 变体 B 在复核后、`a_may_publish.set()` 前写 fence → 误判 `ENTERED_UNCONFIRMED`；**后果**：该次 skip（**不误报**）；**缓解**：复核 + `WINDOW` 取 0.2s（B 写完 `_mark_poisoned` 只做两次赋值，理论时延 < 1ms） |

---

## 七、P2-1 / P2-2：函数数量与辅助函数清理

### 7.1 P2-1：函数数量统一为 8

R16 §十五 关闭表第一行“口径改为 10 / 7 / 14 / 9”——**9 是 R16 初稿时误列**（R16 §7.5 已改为 8，但关闭表未同步）。R17 统一为：

| 口径 | R17 值 | 与 R16 §7.5 一致性 |
|---|---|---|
| 调用点 | 10 | ✔ |
| lock-site | 7 | ✔ |
| reach-path | **15** | ✘（R16 §7.5 是 14，见 §5.1/F-7） |
| 涉及函数 | **8** | ✔（R16 §7.5 是 8） |

> **R17 的表述**：数字**不是**做“全文数字替换”得到的；`reach-path` 从 14 → 15 的**根因**是 §5.1 的 F-7（R16 漏了 `propose:263`），**不是**对“14”的机械改写。

### 7.2 P2-2：辅助函数总表（**新增“版本来源”列**）

| 函数 | 签名 | 返回 | 抛出 | **版本来源（R17 起）** | 约束 |
|---|---|---|---|---|---|
| `ResultBox` | `(name: str)` | 实例 | — | R14 §3.2 定义；R16 补 `name` | 每线程一个；只在 join 后读 |
| `ResultBox.set_result` | `(value)` | None | 断言：二次置位 | R14 | 线程内调 |
| `ResultBox.set_exception` | `(error)` | None | 同上 | R14 | 线程内调 |
| `ResultBox.result_or_exception` | `()` | value \| BaseException | `AssertionError` | R14 §3.2；R16 明确返回语义 | **R17：主线程不得裸调**（见 §4.2） |
| `_raise_if_exception` | `(box, name)` | value | 异常对象原样 raise | R16 §4.5 | 主线程**唯一**读 box 入口（T103-C 系列用 `_read_outcome`） |
| `_read_outcome` | `(box, name)` | `(kind, value)` | `_WaitTimeout`/`_TestAborted`/其它**未归类** BaseException 原样 raise | **R17 新增**（§4.3） | T103-C 系列**唯一**读 box 入口 |
| `_WaitTimeout` | `BaseException` 子类 | — | — | R16 §4.5 | `_wait` 抛；`_call` 入 box |
| `_TestAborted` | `BaseException` 子类 | — | — | R15 §5.1 | `ctx.abort` 置位时 `_wait` 抛 |
| `_call` | `(box, fn, *args, **kwargs)` | None | 不抛 | R15 §4.1 / R16 §4.3 | H-1…H-6 同 R15 |
| `_TestContext` | `()` | 上下文管理器 | — | R16 §5.2 | 每测试一个 |
| `ctx.start` | `(target, *, name)` | `Thread` | — | R16 §5.2 | 线程登记在 ctx |
| `ctx.abort` | `threading.Event` | — | — | R16 §5.2 | `_wait` 只读 |
| `ctx.describe` | `(thread, timeout)` | `(state, detail)` | — | **R17 新增**（§3.5） | 4 状态之一 |
| `ctx.join_all` | `(threads=None, *, timeout=WAIT)` | `(failures, states)` | — | **R17 改写**（§3.5） | **返回**，不直接 fail |
| `_wait` | `(event, name, *, ctx)` | None | `_WaitTimeout`/`_TestAborted` | R16 §5.2 | 只工作线程用 |
| `_fail_and_release` | `(ctx, msg)` | None | `pytest.fail` | R16 §4.6 | 主线程；先置 abort 再 fail |
| `_install_fence_hooks` | `(svc, monkeypatch, fence_event)` | None | — | R14 §3.3 / R15 §6.3 | 包 `_fence_set_locked` |
| `_install_variant` | `(svc, monkeypatch, fence_written)` | None | — | R15 §6.2 | 替换 `_mark_poisoned` |
| `_fence_state` | `(svc)` | bool | — | R14 | 只读 |
| `_make_r11_shaped_mark_poisoned` | `(fence_written)` | callable | — | R15 §6.2 | 见 §九 F-1…F-5 |

### 7.3 `_release_all_events`：**删除**

R16 §4.1 表列了这一行，但**正文从未定义**。R17 的决定：

| 项目 | R16 | R17 |
|---|---|---|
| 定义 | 未定义 | **删除** |
| 理由 | — | 其语义（“置 `ctx.abort`”）已由 `ctx.abort.set()` 直接承担；保留一个只有一行的包装只会增加未定义引用 |
| 兼容 | — | 若编码阶段确需该名字，定义为 `def _release_all_events(ctx): ctx.abort.set()`，并**只在**测试内部使用；**不**进入 R17 官方契约表 |

### 7.4 `_start`：**删除**

R16 §4.1 的 `_start` 一行：

> “R14 §3.2 —— R16 收窄为 `ctx.start` 的薄包装（仅 T103-REG 使用）”

但 R16 §九 明确把 T103-REG 改为 `ctx.start`。**两处矛盾**。R17：

| 项目 | R16 | R17 |
|---|---|---|
| 定义 | “薄包装” | **删除** |
| 理由 | — | 无使用者；`ctx.start` 已覆盖全部功能 |
| 兼容 | — | 不保留别名 |

### 7.5 无未定义引用（核对）

R17 全文出现的每个辅助函数：

| 名字 | 定义位置 |
|---|---|
| `ResultBox` / `set_result` / `set_exception` / `result_or_exception` | §7.2 第 1–4 行；R16 §4.2 代码 |
| `_raise_if_exception` | §7.2 第 5 行；R16 §4.5 代码 |
| `_read_outcome` | §4.3 代码 |
| `_WaitTimeout` / `_TestAborted` | R16 §4.5 / R15 §5.1 |
| `_call` | R16 §4.3 |
| `_TestContext` / `ctx.start` / `ctx.abort` / `ctx.describe` / `ctx.join_all` | §3.5 代码 |
| `_wait` | R16 §5.2 代码 |
| `_fail_and_release` | R16 §4.6 代码 |
| `_install_fence_hooks` / `_install_variant` / `_fence_state` | R14 / R15 |
| `_make_r11_shaped_mark_poisoned` | R15 §6.2 |
| `_release_all_events` | **删除（§7.3）** |
| `_start` | **删除（§7.4）** |

**结论**：R17 **不**出现未定义引用；R16 原文的两处未定义/矛盾引用在本文件**关闭**。

---

## 八、P2-3：`co_names` 的能力边界

### 8.1 F-4 的原始表述（R16 §6.3）

> F-4：`variant.__code__.co_names` **不包含**任何 `_lock` 相关名字 —— 变体不得接近服务锁。

### 8.2 R16 的隐含推理

R16 把 F-4 当作“变体不接近服务锁”的**充分条件**。**这不对**。

### 8.3 `co_names` 只能识别**直接名称引用**

`co_names` 是**编译期**收集的、方法体内**按名引用**的全局名与属性名。以下写法**均不**出现 `_lock`：

```python
# 都不出现 "_lock" 于 co_names：
getattr(self, "_" + "lock")
self.__dict__["_lock"]
object.__getattribute__(self, "_lock")
self.__class__.__dict__["_lock"]
import builtins; getattr(self, vars(self)["_lock"][1])
```

此外，`with self._lock:` 的 `_lock` 在 **`co_names`** 里**会**出现（`self._lock` 的属性名 `_lock`），这条检查能抓住**直接写法**；但**间接写法**抓不住。

### 8.4 F-4 的 R17 降级

| 项目 | R16 | R17 |
|---|---|---|
| F-4 的**性质** | “不接近服务锁”的证明 | **只**防止**直接**写法；**不**证明“间接访问均不存在” |
| 反例 | 未提及 | §8.3 的四行 |
| 替代/补充 | — | **不**提供自动的完整证明；R17 建议编码阶段在代码评审中**人工**确认变体体只有三次赋值 + 一次 `set()`（R15 §6.2 的完整体已写明） |

### 8.5 R17 的表述规范

> F-4：`variant.__code__.co_names` **不**包含 `_lock` —— 防止**直接**写法。**不**能证明间接访问（`getattr`、`__dict__`、`__getattribute__`）不存在；间接访问由**代码评审**确认。R15 §6.2 给出的 `_make_r11_shaped_mark_poisoned` 只有三行赋值 + 一次 `set()`，**不含**任何 `getattr`/`__dict__`/`__getattribute__`。

---

## 九、全局一致性检查（R17）

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | reach-path 官方定义 | 【已定义】 | §5.2；R16 的 14 → **15** |
| 2 | `propose:263` 计入 `:232` | 【已修】 | §5.3 行 1；附录 A |
| 3 | RLock 重入判决 | 【已关闭】 | §5.2.5（U-7 关闭） |
| 4 | 递归/循环处理 | 【已声明】 | §5.2.6 |
| 5 | 去重规则 | 【已声明】 | §5.2.4 |
| 6 | 脚本**不是**“直接调用打印” | 【已声明】 | §5.5 界限表 B-1…B-4 |
| 7 | 三态定义按窗口 | 【已改写】 | §6.2 |
| 8 | `ENTERED_UNCONFIRMED ≠ 证明无写入` | 【已声明】 | §6.3 反例、§6.6 第 5 条 |
| 9 | 窗口收缩 + 复核 | 【已实现】 | §6.4 W-1…W-5 |
| 10 | 线程 4 状态 | 【已实现】 | §3.2 |
| 11 | I-1…I-6 重定义 | 【已改写】 | §3.6 |
| 12 | N-3 | 【新增】 | §3.4 |
| 13 | `__exit__` 三路结局 | 【已定义】 | §3.5 三路表 |
| 14 | `_read_outcome` | 【新增】 | §4.3 |
| 15 | T-1…T-5 更新 | 【已改写】 | §4.5 |
| 16 | 所有 box 读取点 | 【已列全】 | §4.2 R-1…R-6 |
| 17 | B 异常不被 UNKNOWN 吞 | 【已实现】 | §4.4 |
| 18 | `_release_all_events` | 【删除】 | §7.3 |
| 19 | `_start` | 【删除】 | §7.4 |
| 20 | 版本来源列 | 【已加】 | §7.2 |
| 21 | 函数数 8 | 【已统一】 | §7.1 |
| 22 | `co_names` 边界 | 【已降级】 | §8.4 |
| 23 | T117-d / T117-e 场景 | 【已补全】 | §5.6 |
| 24 | T117-f | 【新增】 | §5.8 |
| 25 | 风险表对齐 | 【已对齐】 | §十 §6.7 |
| 26 | 决策表 | 【已对齐】 | §十一 |
| 27 | 测试矩阵 | 【已对齐】 | §十二 |
| 28 | 关闭表 | 【已对齐】 | §十三 |

**[U] 未确认项（R17）**：

| # | 内容 | 处理 |
|---|---|---|
| U-8 | `svc` fixture 是否共享 | R17 建议每测试新建（§3.4） |
| U-9 | `__init__` 是否入口 | 否（§5.2.1） |
| U-10 | T117-e 的“迁移前为 True”断言 | 建议只留迁移后断言（§5.6） |
| U-11 | T117-f 与 T117-a 是否合并 | 建议独立（§5.8） |
| U-12 | `ENTERED_UNCONFIRMED` 的抢占情形 | 已写入语义（§6.5 注） |
| U-13 | 4 状态在 pytest 报告中的可见性 | 建议用 `ctx.join_all` 的返回值 | 
| U-14 | `_read_outcome` 的“未归类 BaseException”会让测试失败 | 建议保留（宁红勿静默） |

**[U] 关闭（R17）**：

| # | 内容 | 关闭理由 |
|---|---|---|
| U-5 | `co_freevars` 顺序 | R16 已取集合比较；R17 沿用 |
| U-6 | T117-d / T117-e 合并 | R17 建议独立（§5.6） |
| **U-7** | RLock 重入 | **关闭**：计入（§5.2.5） |

---

## 十、风险表（R17）

| 编号 | 风险 | 状态 | 出处 |
|---|---|---|---|
| R-FENCE-FALLBACK | fallback 不满足 A/B | 保留 | R14 §8.3 |
| R-STALE-EVENT-EXTERNAL | 旧 Event 外部持有 | 保留 | R11/R12 |
| R-TRACEBACK-LOSS | 只保留异常类型 | 保留 | R13 §4.6 |
| R-LOG-IN-LOCK-BASELINE | 基线 **10 调用点 / 7 lock-site / 15 reach-path / 8 函数** | **更新（14→15）** | §五 |
| R-LOG-HANDLER | Handler 抛异常 | 保留 | R14 §五 |
| R-IDENTITY-IN-LOCK | `authorize:350` 锁内 `inspect` | 保留 [U] | R13 |
| R-T103-PROBE | 探针依赖普通字段 | 保留 | R14 §2.4 |
| R-LOG-PROBE | T117 依赖 `_is_owned()` | 保留 | R14 §4.5 |
| R-T103-NEG-NONDET | T103-C-neg 依赖 B 被调度 | 保留；**新增窗口分析** | §6.7 |
| **R-T103-WINDOW-MISS（新增）** | 复核到 `a_may_publish.set()` 之间的漏检 | **新增**；**后果**为“少证据（skip）”，**不**误报 | §6.4 W-4 |
| **R-THREAD-RESIDUE（新增）** | 线程 `STILL_ALIVE` 后继续访问 `svc` | **新增**；N-3（§3.4）| §三 |
| **R-MONKEYPATCH-RACE（新增）** | 测试返回后 monkeypatch 已恢复，残留线程读到“恢复后”实现 | **新增**；N-3 + X-3（§3.3）| §三 |
| **R-BOX-SWALLOW（新增）** | box 裸读吞掉基础设施异常 | **新增**；`_read_outcome`（§4.3）| §四 |
| **R-ENUM-GAP（新增）** | 手工/脚本枚举漏掉入口 | **新增**；§5.5 脚本 + 附录 A + 人工复核 | §五 |
| R-TEST-HANG | 测试线程超时后残留 | **改写**：4 状态 + 复检（§3.2） | §三 |
| R-TIMEOUT-SWALLOW | 工作线程超时不经主线程 | **改写**：`_read_outcome` 强制 | §四 |
| R-CONTEXT-BLEED | 上下文复用 / 跨测试共享 abort | 保留 | §3.6 |
| R-SCRIPT-CHAIN | `edit_args` 锁内调 `create_plan` 拉长锁持有 | 保留 | R16 §7.3 |
| R-CLAIM-TEST-21 | 21 类 Txn | 保留 | R8 |
| R-B1-STARTED-AT | `started_at` 兼容 | 保留 | R10 |
| R-SUPERSEDE-MULTI | 多 plan supersede | 保留 | R9 |
| R-CANCEL-LOCK-HOLD | `cancel_current` 锁内读 Event | 保留 | R11 |
| R-REENTRANT-ROOT | `_project_root` 回调重入 | 保留 | R10 |
| R-ENTRY-CALLABLE | 入口可调用性 | 保留 | R10 |
| R-CLOCK | 时钟单调性 | 保留 | R10 |
| R-TOCTOU-W2 | W2 TOCTOU | 保留 | 既有 |
| R-LAUNCH-RESOURCE | launcher 资源释放 | 保留 | R13 |
| R13(0xC0000409) | 既有栈溢出 | 保留 | 既有记录 |

---

## 十一、决策表（R17）

| 编号 | 决定 | 状态 |
|---|---|---|
| D1 | reclaim 不拆分 | 保留 |
| D3 | `edit_args` 拆两个 Txn | 保留 |
| D4 | `_starting` 兼容属性 | 保留 |
| D5 | fallback → 进程终止？ | **保持开放** |
| D6 | T103 暂停点 = `_publish` 包装器 | 保留 |
| D7 | `_release_if_owner -> bool` | 保留 |
| D8 | 唯一签名 `_call(box, fn, ...)` | 保留 |
| D9 | T103-C-neg 非确定性 | 保留 |
| D10 | 锁内日志口径 | **修订**：调用点 10 / lock-site 7 / **reach-path 15** / 函数 8 |
| D11 | T103-C-neg 三态 | 保留 |
| D12 | `_TestContext` 测试级 | 保留；**加强**（4 状态 + N-3） |
| D13 | `_WaitTimeout → ResultBox → 主线程重抛` | 保留；**加强**（`_read_outcome`） |
| D14 | `reach-path` 计入 RLock 重入 | 保留（U-7 关闭） |
| **D15（新增）** | 线程 `STILL_ALIVE` ⇒ N-3：共享 `svc` 不可复用 + 观测作废；`warnings.warn` 不视为清理完成 | 采纳 |
| **D16（新增）** | box 读取唯一入口：T103-C 系列用 `_read_outcome`，其它用 `_raise_if_exception`；**禁止**裸调 `result_or_exception()` | 采纳 |
| **D17（新增）** | reach-path 定义：§5.2 唯一；脚本 §5.5 是**枚举器**，**不是**“直接调用打印” | 采纳 |
| **D18（新增）** | `ENTERED_UNCONFIRMED` **只**表示“窗口内未观测到”；**不**推出“无写入” | 采纳 |
| **D19（新增）** | `_release_all_events` 与 `_start` **删除** | 采纳 |

---

## 十二、测试矩阵（R17）

| 用例 | 目标 | 状态 | 关键断言 |
|---|---|---|---|
| T103-REG | 双锁复刻 | 保留 | `publish_seqs == ["A","A2"]`；`fence_write_seq == 1` |
| T103-A | 单锁 | 保留 | 锁内读 `fence_at_publish_exit is False` |
| T103-B | 单锁 | 保留 | B 先完成；A 抛 `CODE_SERVICE_POISONED` |
| T103-C | 单锁 | **修订** | 三态；`ENTERED_FENCED` → fail；`NOT_ENTERED` → skip；否则断言 N-2 |
| T103-C-neg | 变体 | **修订** | 仅 `ENTERED_FENCED` 断言；其余 skip 并写明 UNKNOWN（§6.6） |
| T111 | 单锁 | 保留 | `_mark_poisoned → False` |
| T112 | 单锁 | 保留 | `"_state" in calls`；`state is before` |
| T112-b | 单锁 | 保留 | 计数 == 1 |
| T112-c | 单锁 | 保留 | `KeyboardInterrupt` 不被捕获 |
| T114 | 单锁 | 保留 | `RuntimeError` + handler 抛 → 原异常不变 |
| T114-b | 单锁 | 保留 | True→`done`；False→`skipped` |
| T114-c | 单锁 | 保留 | `CODE_SERVICE_POISONED` → `critical fenced` |
| T114-d | 单锁 | 保留 | 其他 `PlanStateError` → `critical failed` |
| T115 | 单锁 | 保留 | `cancel_current` False；`Event.set` 0 次 |
| T116 | 单锁 | 保留 | 旧 Event 不影响新一轮 |
| T117-a | 单锁 | 保留 | 7 个 lock-site 调用点 |
| T117-b | 单锁 | 保留 | `authorize:330`、`authorize:364` |
| T117-c | 单锁 | 保留 | `start_run:496`、`start_run:499` |
| T117-d | 单锁 | **修订** | §5.6 的 A-1…A-6 |
| T117-e | 单锁 | **修订** | §5.6 的 E-1…E-4 |
| **T117-f（新增）** | 单锁 | **新增** | `propose:263` 路径的 `:232` 锁外输出（§5.8） |
| T118 | 单锁 | 保留 | `finally` 无日志 |
| T119 | 单锁 | 保留 | `_fence_set_locked` 纯状态 |
| T120 | 辅助函数 | **修订** | `_TestContext` 不可复用；`join_all` 返回**全部** `STILL_ALIVE`；`_WaitTimeout` 经 `_read_outcome` 重抛；**`_read_outcome` 对 `b_outcome` 的 3 种 kind** |
| **T121（新增）** | 辅助函数 | **新增** | §3.5 三路结局：`EXITED`→正常；`STILL_ALIVE`+无异常→fail；`STILL_ALIVE`+有异常→保留原异常 + `_ctx_states` |

---

## 十三、R16 问题关闭状态

| R16 问题（任务书编号） | R17 关闭证据 | 状态 |
|---|---|---|
| **P1-1** 线程生命周期 | §三：4 状态；§3.4 N-3；§3.5 三路结局；§3.6 I-1…I-6 重定义 | **关闭** |
| **P1-2** ResultBox 读取 | §四：`_read_outcome`；§4.2 全读取点；§4.4 B 异常不吞；§4.5 T-1…T-5 | **关闭** |
| **P1-3** reach-path 证据链 | §五：§5.2 唯一定义；§5.3 逐点；§5.5 枚举器；§5.8 矩阵 | **关闭**（数字由 14 修正为 15；理由见 §5.1） |
| **P1-4** T103-C-neg 边界 | §六：§6.2 窗口定义；§6.3 反例；§6.4 窗口收缩；§6.6 结论表 | **关闭** |
| **P2-1** 函数数量 8 | §7.1 | **关闭** |
| **P2-2** 辅助函数 | §7.2 表 + 版本来源；§7.3 `_release_all_events` 删除；§7.4 `_start` 删除；§7.5 无未定义引用 | **关闭** |
| **P2-3** `co_names` 边界 | §八 | **关闭** |
| **P2-4** T117-d / T117-e 场景 | §5.6 | **关闭** |

---

## 十四、本轮边界与工作区

- 只新增 `docs/reports/F4_B2_B1_TECH_DESIGN_R17.md`；
- 未修改 `app/`、`tests/`、其他既有源码或设计文档；
- 未覆盖 R8–R16（R16 原文保持 954 行不变）；
- 未执行 Git 写操作、未启动真实进程、未安装依赖、未进入 B2-B；
- 文中所有测试代码为**设计伪代码**，本轮**没有运行**任何测试，也不声称任何测试已通过；
- 源码事实均标注【C】并附 AST / grep 输出；设计决定标注【D】；未确认项标注【U】。

**工作区门禁核对（本轮）**：

| 检查项 | 结果 |
|---|---|
| `git status --porcelain` 条目数 | 71（20 M / 51 ??）；**R17 新增后应 72** |
| `git rev-parse --short HEAD` | `bd5784a`（未变） |
| `git stash list` | `stash@{0}`（内容不变） |
| `app/projects/command_runs/service.py` mtime | 2026-11-18T18:39（未变） |
| `/tmp/b2_baseline_md5.txt` 10 项 | 全部 OK |
| R8–R16 行数 | 1245 / 986 / 1171 / 710 / 854 / 882 / 1053 / 977 / 954（未变） |
| R17 行数 | **（本文件）** |

---

## 十五、停

R17 文档已完成。**等待人工独立评审，不自行宣布设计通过，不进入 B2-B。**

---

## 附录 A：reach-path 枚举器输出（R17 本轮实测）【C】

> 由 §5.5 的脚本对 `app/projects/command_runs/service.py` 运行得到（仅 `ast`，不 import 被测模块）。**这是路径枚举输出，不是 R16 §7.4 的“直接调用打印”**。

```text
:232  total=3 inlock=3
     create_plan:0 [INLOCK]
     propose:0 -> create_plan:263 [INLOCK]
     edit_args:0 -> create_plan:414 [INLOCK]
:267  total=1 inlock=0
     propose:0 [out]
:342  total=1 inlock=1
     authorize:0 [INLOCK]
:355  total=1 inlock=1
     authorize:0 [INLOCK]
:369  total=1 inlock=1
     authorize:0 [INLOCK]
:434  total=1 inlock=1
     edit_args:0 [INLOCK]
:487  total=1 inlock=1
     start_run:0 [INLOCK]
:534  total=1 inlock=0
     start_run:0 [out]
:542  total=1 inlock=0
     start_run:0 [out]
:547  total=1 inlock=0
     start_run:0 [out]
:596  total=2 inlock=2
     start_run:0 -> finish_run:545 [INLOCK]
     finish_run:0 [INLOCK]
:609  total=2 inlock=0
     cancel_current:0 [out]
     stop_all:0 -> cancel_current:620 [out]
:621  total=1 inlock=0
     stop_all:0 [out]
:694  total=5 inlock=3
     create_plan:0 -> _project_root:220 [out]
     propose:0 -> create_plan:263 -> _project_root:220 [out]
     authorize:0 -> _project_root:330 [INLOCK]
     edit_args:0 -> create_plan:414 -> _project_root:220 [INLOCK]
     start_run:0 -> _project_root:496 [INLOCK]
:769  total=1 inlock=1
     authorize:0 -> _expire_previous_authorization:364 [INLOCK]
:844  total=1 inlock=1
     start_run:0 -> _check_target_before_start:499 -> _git_config_reasons:824 [INLOCK]
TOTAL in-lock reach-paths = 15
TOTAL all-variant          = 24
```

**对 `TARGETS` 集合过滤后（`:232/:342/:355/:369/:434/:487/:596/:694/:769/:844`）**：`15` 条锁内路径，与 §5.3 的逐点分项一致。

**观察项**：

| 行 | 级别 | 是否计为“日志调用点 10” | 说明 |
|---|---|---|---|
| `:267` | info | **否** | `propose` 锁外；**不**在目标 10 内 |
| `:534` | exception | **否** | `start_run` 锁外 |
| `:542` | debug | **否** | `start_run` 锁外 |
| `:547` | info | **否** | `start_run` 锁外 |
| `:609` | info | **否** | `cancel_current` 锁外 |
| `:621` | info | **否** | `stop_all` 锁外 |

> 因此 `grep -c 'logger\.\(info\|warning\|debug\|exception\|error\|critical\)(' = 16` **并不**等于“调用点 10”；两者差 6，正好是上表 6 条**锁外**调用点。**R17 正式声明这一口径**，避免再次出现 R16 §7.1 的“三个数字无法互相校验”。

---

## 附录 B：R17 与 R8–R16 的关系

| 文档 | 关系 |
|---|---|
| R8–R14 | 保留；R17 **不**重述 |
| R15 | 保留；T103-REG 偏序与 Event 契约继续引用 |
| R16 | **保留原文**；R17 **修订** 其 §三/§四/§五/§六/§七/§十五；**更正** 其 §七 的 14 → 15（含 §7.4 的“脚本不是枚举器”的说明） |
| **R17** | **本文件**；reach-path 口径的**最终版**；后续轮次若再改数字，必须给出与 §5.5 脚本一致的新输出 |
