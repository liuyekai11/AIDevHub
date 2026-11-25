# F4-B2-B1 技术设计 R16：锁与身份验证架构优化（R15 独立评审定点修订）

> 状态：**设计草案，等待人工独立评审。** 本轮只写文档：不改 `app/`、不改 `tests/`、不动 R8–R15。
> 修订对象：`docs/reports/F4_B2_B1_TECH_DESIGN_R15.md`
> 基线：分支 `feature/p1.3-provider-manager`，HEAD `bd5784a`；`app/projects/command_runs/service.py` 848 行（只读核对）。
> 文中标注：**【C】** 源码只读事实（AST / grep 输出）；**【D】** 本设计决定；**【U】** 未确认、留待编码阶段或评审决定。测试代码一律为**设计伪代码**，本轮没有运行任何测试。

---

## 〇、R15 → R16 修改点对照表

| # | R15 的问题 | R16 的修订 | 位置 |
|---|---|---|---|
| 1 | **P1-1** §7.2 表格逐行合计为 **12**，但表头与校验句写 **11**（“10 + 2 = 11”本身算术错误）；且“`edit_args` 不调用 `create_plan`”与源码不符 | 重新按 AST 逐入口确认：口径改为 **调用点 10 / lock-site 7 / reach-path 14 / 函数 8**；逐行相加 = 14；补 `:232` 的 `edit_args:414` 入口与 `:694` 的第三个 reach-path；给出 AST 证据与 R15 三数对照 | §七 |
| 2 | **P1-2** §3.3/§3.4 把“`fence_event` 未置位”与“B 被锁挡住”混为一谈；只有两态（见/未见） | 引入**三态结果** `ENTERED_FENCED / ENTERED_UNCONFIRMED / NOT_ENTERED`；只有第一种构成缺陷证据；后两种记录为 `UNKNOWN` 并按规则 skip；§3.3 逐条改写 | §三 |
| 3 | **P1-3** §5 的 `_ABORT` 是模块级全局 Event，一次超时污染后续测试；旧线程在 `clear()` 后可能继续运行 | 改为**测试级 `_TestContext`（上下文管理器）**：每次测试新建、结束时置 abort 并 join；`_wait` 只读当前上下文；禁止全局 `clear()` | §五 |
| 4 | **P1-4** `_wait()` 在**工作线程**内 `pytest.fail`——那只会让工作线程抛异常，主测试线程不受影响 | `_wait` 超时改为**抛 `_WaitTimeout(BaseException)`**，由 `_call` 装入 `ResultBox`；主线程 `join` 后统一读取并重抛；`_join_all` 即使一个线程失败也继续检查其它线程 | §五、§四 |
| 5 | **P2-1** `ResultBox` / `_join_all` / `_start` / `_fail_and_release` 只在 R14 出现过或被别处引用，从未给完整契约 | §四新增“测试辅助函数总表”：每个函数的签名、返回值、异常、来源、使用约束 | §四 |
| 6 | **P2-2** §6.2 写“无自由变量”，说反了（闭包**必然**有自由变量） | 改为“仅允许捕获 `fence_written` 一个明确依赖”；给出 `co_freevars`/`co_names` 的精确断言 | §六 |
| 7 | **P2-3** `edit_args → create_plan` 的“纠正”缺证据，且与 R14 的原文关系含混 | 单列 §八：文档引用与源码只读核对**分开陈述**，附 AST/grep 输出与本轮核对的命令 | §八 |
| 8 | 一致性 | 测试矩阵、风险表、决策表、关闭表更新；新增 R-SCRIPT-CHAIN / R-CONTEXT-BLEED 等风险 | §十一–§十三 |

---

## 一、R15 缺陷清单（修订依据）

> 本节逐条指向 R15 的具体位置。**以下是对 R15 文档的阅读结论 + 对本轮源码的只读核对结论，不是运行结果。**

| 编号 | R15 位置 | 缺陷 | 后果 |
|---|---|---|---|
| E-1 | §7.2 表格 | 逐行入口数 `1+1+1+1+1+1+2+2+1+1 = 12`，但表头写“合计 11” | 文档自相矛盾 |
| E-2 | §7.2 校验句 | “10 个调用点各 1 个入口 + `:596` 与 `:694` 各多 1 个入口 = **11**” —— 算术错误（应为 12） | 用一个错误的等式“证明”了错误的总数 |
| E-3 | §7.2 核对表 | “`edit_args`（`:407-436`）不调用 `create_plan`” —— **源码 `:414` 明确调用** | 事实错误；导致 `:232` 的入口数被少算 1 |
| E-4 | §7.2 表 | `:232` 只记 1 个入口（`create_plan` 公共入口） | 漏记 `edit_args:414` 这条锁内入口 |
| E-5 | §7.1 | 口径本身缺定义：没有区分“含直接赋值的日志调用点”与“含经辅助函数间接可达的日志调用点” | 10 / 8 / 11 三个数字无法互相校验 |
| E-6 | §3.3 / §3.4 | `fence_event` 未置位被等价于“B 被锁挡住” | 与 R15 自己在 §3.3 的降级声明矛盾；§3.4 仍以两态分支 |
| E-7 | §5.1 | `_wait` 超时调用 `pytest.fail`，而 `_wait` 只在线程内使用 | 主测试线程不会失败；后台线程变成“抛异常的僵尸”，与 W-1“超时必须让测试失败”不符 |
| E-8 | §5.1 / §5.2 | `_ABORT` 是模块级 `threading.Event()`，全文没有初始化与清理 | 一次超时后 `_ABORT` 常置位，后续测试的 `_wait` 立刻抛 `_TestAborted` |
| E-9 | §5.2 | “线程体捕获 `_TestAborted` 写入 box”与 `_call` 的 `except BaseException` 重复；若上下文已重置，旧线程会读到一个“干净的” abort 并继续运行 | 跨测试污染 |
| E-10 | §6.2 | “返回一个**无自由变量**的替换实现” | 闭包必然有自由变量；这句话与紧随其后的 `co_freevars` 检查自相矛盾 |
| E-11 | §4 | `ResultBox` / `_join_all` / `_start` / `_fail_and_release` 被使用但从未给出完整契约（`_fail_and_release` 在全文**没有定义**） | 未定义引用 |
| E-12 | §9.2 | `_install_fence_hooks` 在 §6.3 被定义，但 R15 全文引用时未说明其注入对象在 T103-B 中是否与 T103-C 相同 | 复用点含混 |
| **E-13** | §3.5 | `_run_t103_c` 使用 `next(seq)`，但 `seq = itertools.count(1)` 在该函数体内**从未定义**（R15 §2.5 的 T103-REG 有，§3.5 没有） | `NameError`：整个 T103-C 测试体无法运行 |
| **E-14** | §3.5 | 函数签名 `_run_t103_c(svc, monkeypatch, fence_event)` 无 ctx 参数，但函数体要创建线程、需要测试级中止状态 | R16 增加 `ctx` 关键字参数（§5.2） |
| **E-15** | §3.3 | “N-2 不依赖 B 是否被调度”这一表述过强：N-2 的**观测**不依赖，但 N-2 在变体上**单独不是证据** | 与 §3.6 自相矛盾；R16 拆成四条陈述（§3.4） |
| **E-16** | §9.1 | T103-A 的 `thread_a` 用 `try/finally` 调 `_call`，而 `_call` 自己吞异常；`finally` 里的 `a_returned.set()` 会在 `_call` 返回后才执行 —— 语义正确但依赖一个未写明的顺序 | R16 在 §十 明确该顺序并加注释 |

---

## 二、保留的既有设计（R15 已确认，R16 不动）

| # | 保留项 | 依据 |
|---|---|---|
| 1 | R12 单锁 Fence 架构；`self._lock` 唯一锁；`_gate_locked()` + `_publish()` 同一临界区 | R12 §3 |
| 2 | `_fence_set_locked()` 纯状态操作、无日志无 I/O；锁内状态处置、锁外日志 | R12 §6 |
| 3 | T103-REG 的 `a_published` / `a2_published` **由执行线程**在 `publish()` 返回后置位 | R15 §2.3 |
| 4 | T103-C-neg 降级为非确定性证据（`@pytest.mark.nondeterministic`） | R15 §3.6 / D9 |
| 5 | `_call(box, fn, *args, **kwargs)` 统一接口 | R15 §4.1 / D8 |
| 6 | `_release_if_owner -> bool` | R14 §5 / D7 |
| 7 | `_release_quietly` 按 `code` 精确区分 Fence 拒绝与普通释放异常；T114-d | R15 §八 |
| 8 | T112 的 `__setattr__` MemoryError 注入方式 | R14 §六 |
| 9 | `finally` 仅断开局部引用，不夸大对象回收保证 | R14 §七 |
| 10 | Properties A/B/D 的 P0′ 前提；unlocked fallback 不满足 A/B | R12 §5 |
| 11 | 21 种 Txn / RunningClaim / START-AUTH 预留 / token 归属；T84/T96/edit/supersedes/Event 生命周期/cancel/finish 已关闭设计 | R8–R14 |
| 12 | R8–R15 全部保留，不覆盖、不修改 | — |

---

## 三、P1-2：T103-C-neg 的三态结论

### 3.1 R15 的问题

R15 §3.3 一方面说“`b_entered` 已确认进入，但 N-2 单独不能证明变体缺陷”，另一方面 §3.4 的分支仍是：

```python
b_entered_seen = b_entered.wait(WINDOW)
if not b_entered_seen:
    pytest.skip(...)
observed["b_observed"] = fence_event.wait(WINDOW)   # False ⇒ 被当作“被锁挡住”
```

`fence_event.wait(WINDOW)` 返回 False 有两种完全不同的原因：

- B **已进入函数体**，但还没执行到 fence 写入（正确实现下这是必然，变体下这是调度延迟）；
- B **已进入**，且是变体，但被抢占到窗口之外。

R15 没有把这两者分开，也没有把“`b_entered` 未置位”与“`b_entered` 置位但 `fence_event` 未置位”分开。

### 3.2 三态定义（R16）

| 状态 | 判定条件 | 语义 | 对缺陷复现的意义 |
|---|---|---|---|
| `ENTERED_FENCED` | `b_entered.is_set()` **且** `fence_event` 在 `A 放行前`置位 | B 进入函数体，并在观测窗内完成 fence 写入 | **唯一的缺陷证据**（仅对变体有意义；正确实现下不可能出现） |
| `ENTERED_UNCONFIRMED` | `b_entered.is_set()` **且** `fence_event` 在 `A 放行前`**未**置位 | B 进入函数体，但未能在窗口内确认 fence 写入 | **UNKNOWN**：既不能证明正确实现阻塞，也不能证明变体无缺陷 |
| `NOT_ENTERED` | `b_entered` 在 `WINDOW` 内未置位 | B 未被调度到函数体 | **UNKNOWN**：与实现无关 |

**关键修正**：`ENTERED_UNCONFIRMED` **不是**“正确实现阻塞”的证据。正确实现下它确实会出现（B 阻塞在 `with self._lock`），但变体在调度延迟下也会出现 —— 二者在同一观测下不可区分。R15 把它当作 N-1b 的“弱证据”，R16 降级为**无证据**。

### 3.3 断言规则（R16）

| 用例 | 允许出现的状态 | 断言 |
|---|---|---|
| T103-C（正确实现） | `ENTERED_UNCONFIRMED`、`ENTERED_FENCED`（后者为设计违约，应红） | `NOT_ENTERED` → `skip`；`ENTERED_FENCED` → `pytest.fail("正确实现上 B 不应在 A 放行前写 fence")`；`ENTERED_UNCONFIRMED` → 继续执行性质断言 N-2 |
| T103-C-neg（变体） | `ENTERED_FENCED` 才断言；其余 `skip` | `NOT_ENTERED` / `ENTERED_UNCONFIRMED` → `skip("UNKNOWN：…")`；`ENTERED_FENCED` → 断言 `fence_at_publish_exit is True` |

**`ENTERED_UNCONFIRMED` 在变体上必须 skip 而不是断言**：若在变体上断言“未置位 ⇒ 测试失败”，就把调度延迟误判为缺陷未复现；若断言“未置位 ⇒ 通过”，就是 R14 的错误。两种都不是证据。

### 3.4 T103-C（正确实现）的证明边界（R16 收紧）

R15 §3.3 说“N-2 不依赖 B 是否被调度”。R16 修正为更精确的表述：

| # | 陈述 | 依据 |
|---|---|---|
| 1 | N-2 的**观测**（A 在锁内读 `F`）不依赖 B 是否运行 | A 的读取发生在自己的临界区内，是主线程已知的串行点 |
| 2 | N-2 在**正确实现**上是有效性质断言：B 只能通过 `self._lock` 写 F，而 A 持锁时 B 不可能写 | R12 §5 性质 B |
| 3 | N-2 在**变体**上单独**不是**有效证据：变体也可能因未被调度而没有写 F | 需要 `ENTERED_FENCED`（§3.2） |
| 4 | 因此“正确实现变绿”**只**证明“本次运行里 B 没有写 F”，不证明“B 无法写 F” | 不可构造性的证明由 Property B 承担，不由测例承担 |

### 3.5 修订后的 `_run_t103_c`

```python
ENTERED_FENCED       = "entered_fenced"
ENTERED_UNCONFIRMED  = "entered_unconfirmed"
NOT_ENTERED          = "not_entered"


def _run_t103_c(svc, monkeypatch, fence_event, *, ctx):
    """唯一测试体：正确实现与变体共用；差异只经 fence_event 注入。"""
    a_paused      = threading.Event()
    a_may_publish = threading.Event()
    b_entered     = threading.Event()
    seq = itertools.count(1)                                   # ← R15 漏定义，R16 补
    observed = {"a_read_false": None, "a_publish_seq": None,
                "fence_at_publish_exit": None, "b_state": None,
                "a_outcome": None, "b_outcome": None,
                "final_fence": False, "plan_ids": ()}
    state = {"first": True}

    original_publish = svc._publish

    def publish_wrapper(new):
        if state["first"]:
            observed["a_read_false"] = (svc._fence.poison_fence is False)
            a_paused.set()
            _wait(a_may_publish, "a_may_publish", ctx=ctx)
        original_publish(new)
        if state["first"]:
            state["first"] = False
            observed["a_publish_seq"] = next(seq)
            observed["fence_at_publish_exit"] = svc._fence.poison_fence

    monkeypatch.setattr(svc, "_publish", publish_wrapper)

    box_a, box_b = ResultBox("t103c-a"), ResultBox("t103c-b")

    def thread_a():
        _call(box_a, svc.create_plan, _make_request())

    def thread_b():
        b_entered.set()                       # ★ 第一条语句，先于任何锁操作
        _call(box_b, svc._mark_poisoned, "t103c")

    a_thread = ctx.start(thread_a, name="t103c-A")
    if not a_paused.wait(WAIT):
        a_may_publish.set()
        ctx.join_all([a_thread])
        pytest.fail("A 未到达发布前缀：疑似死锁")

    b_thread = ctx.start(thread_b, name="t103c-B")

    # ---- 三态判定 ----
    if not b_entered.wait(WINDOW):
        observed["b_state"] = NOT_ENTERED
    elif fence_event.wait(WINDOW):
        observed["b_state"] = ENTERED_FENCED
    else:
        observed["b_state"] = ENTERED_UNCONFIRMED

    a_may_publish.set()
    ctx.join_all([a_thread, b_thread])

    observed["a_outcome"] = box_a.result_or_exception()
    observed["b_outcome"] = box_b.result_or_exception()
    observed["final_fence"] = _fence_state(svc)
    observed["plan_ids"] = tuple(p.plan_id for p in svc.open_plans())
    return observed
```

```python
def test_t103_c_interleaving_not_constructible(svc, monkeypatch):
    ctx = _TestContext()                       # 见 §5.2
    with ctx:
        fence_event = threading.Event()
        _install_fence_hooks(svc, monkeypatch, fence_event)
        observed = _run_t103_c(svc, monkeypatch, fence_event, ctx=ctx)

    if observed["b_state"] == NOT_ENTERED:
        pytest.skip("T103-C：B 未被调度，本次运行不构成证据")
    assert observed["b_state"] != ENTERED_FENCED, \
        "正确实现上 B 不得在 A 放行前写 fence"
    assert observed["a_read_false"] is True
    assert observed["fence_at_publish_exit"] is False, \
        "A 赋值完成时 F 已置位：检查与发布之间被插入 fence（违反性质 B）"
    assert isinstance(observed["a_outcome"], CommandPlan)


@pytest.mark.nondeterministic
def test_t103_c_neg_r11_shaped_variant(svc, monkeypatch):
    """阴性对照：锁外写 F 的变体。

    只有 ENTERED_FENCED 才断言；其余两态为 UNKNOWN，skip。
    本测例不声称确定性覆盖（D9）。
    """
    ctx = _TestContext()
    with ctx:
        fence_event = threading.Event()
        _install_variant(svc, monkeypatch, fence_event)
        observed = _run_t103_c(svc, monkeypatch, fence_event, ctx=ctx)

    if observed["b_state"] != ENTERED_FENCED:
        pytest.skip(f"T103-C-neg：UNKNOWN（b_state={observed['b_state']}），"
                    "本次运行不构成缺陷证据")
    assert observed["fence_at_publish_exit"] is True, \
        "变体上 A 赋值完成时 F 应为 True（缺陷被复现）"
    assert isinstance(observed["a_outcome"], CommandPlan)
```

### 3.6 T103-C-neg 的结论表述（替换 R15 §3.6 第 2 条）

| # | R16 陈述 |
|---|---|
| 1 | T103-C-neg 的通过（`ENTERED_FENCED` 且 F=True）**是**缺陷可复现的证据。 |
| 2 | T103-C-neg 的 skip（`NOT_ENTERED` / `ENTERED_UNCONFIRMED`）**不是**“缺陷不存在”的证据；测试输出必须写明 UNKNOWN 及原因。 |
| 3 | 本测例**不得**被引用为“R11 缺陷已被确定性覆盖”。确定性证据只有 T103-REG（§九）与 Property B。 |
| 4 | 若 CI 中本测例长期 skip，应视为“阴性对照未生效”的信号，而不是“环境正常”。 |

---

## 四、P2-1 / P1-4：测试辅助函数的完整契约

### 4.1 总表

| 函数 | 签名 | 返回 | 抛出 | 来源 | 约束 |
|---|---|---|---|---|---|
| `ResultBox` | `ResultBox(name: str)` | 实例 | — | R14 §3.2 定义，**R16 补 `name` 与失败诊断** | 每个线程一个；只在 join 后读取 |
| `ResultBox.set_result(value)` | → None | — | 断言：不得二次置位 | R14 | 线程内调用 |
| `ResultBox.set_exception(error)` | → None | — | 同上 | R14 | 线程内调用 |
| `ResultBox.result_or_exception()` | → value \| BaseException | 值或**异常对象**（不抛） | `AssertionError` 当 `WAIT` 内未完成 | R14 §3.2 定义；R16 明确返回语义 | 主线程调用 |
| `_raise_if_exception(box, name)` | → value | 盒子里的**值** | 若盒子装的是异常：**重新 raise 它** | **R16 新增**（§4.5） | 主线程读取的**唯一**推荐入口 |
| `_WaitTimeout` | `BaseException` 子类 | — | — | **R16 新增**（§4.5） | 由 `_wait` 抛出，由 `_call` 入 box |
| `_TestAborted` | `BaseException` 子类 | — | — | R15 §5.1 定义；R16 保留 | 由 `_wait` 在 `ctx.abort` 置位时抛出 |
| `_call(box, fn, *args, **kwargs)` | → None | — | 不抛（全部写入 box） | R15 §4.1 | 见 H-1…H-6 |
| `_TestContext` | `_TestContext()` | 上下文管理器 | — | **R16 新增** | 每个测试一个 |
| `ctx.start(target, name)` | → `Thread` | — | — | **R16 新增** | 线程登记在 ctx 中 |
| `ctx.abort` | `threading.Event` | — | — | **R16 新增** | `_wait` 只读它 |
| `ctx.join_all(threads)` | → None | — | `pytest.fail` | R16 | 逐个 join，**失败也继续检查其余** |
| `_wait(event, name, ctx)` | → None | — | `_WaitTimeout`（由 `_call` 入 box） | R16 改写（原 R15 §5） | 只在工作线程内使用 |
| `_release_all_events(ctx)` | → None | — | — | R15 §5.1，**R16 改为作用于 ctx** | 置 `ctx.abort` |
| `_fail_and_release(ctx, msg)` | → None | — | `pytest.fail(msg)` | **R16 补定义**（R15 引用了但没定义） | 主线程使用：先置 abort，再 fail |
| `_start(threads)` | → None | — | — | R14 §3.2 | R16 收窄为 `ctx.start` 的薄包装（仅 T103-REG 使用） |
| `_install_fence_hooks(svc, monkeypatch, fence_event)` | → None | — | — | R14 §3.3 / R15 §6.3 | 包装 `_fence_set_locked` |
| `_install_variant(svc, monkeypatch, fence_written)` | → None | — | — | R15 §6.2 | 替换 `_mark_poisoned` |
| `_fence_state(svc)` | → bool | `svc._fence.poison_fence` | — | R14 | 只读 |

### 4.2 `ResultBox`（R16 版）

```python
class ResultBox:
    """装一个线程的结果或异常；只在 join 之后读取。"""

    def __init__(self, name):
        self._name = name
        self._value = None
        self._error = None
        self._set_count = 0
        self._done = threading.Event()

    def set_result(self, value):
        assert self._set_count == 0, f"{self._name}: ResultBox 被二次置位"
        self._set_count += 1
        self._value = value
        self._done.set()

    def set_exception(self, error):
        assert self._set_count == 0, f"{self._name}: ResultBox 被二次置位"
        self._set_count += 1
        self._error = error
        self._done.set()

    def result_or_exception(self):
        """返回结果**或异常对象**（不抛）；未完成则断言失败。"""
        assert self._done.wait(WAIT), f"{self._name}: 线程未在 {WAIT}s 内完成"
        return self._error if self._error is not None else self._value
```

> **命名说明**（R16 补）：`result_or_exception()` 返回异常**对象**，不抛 —— R14 未说清，R15 的部分用例写成了 `assert ... == "A"`，依赖的是“值模式”。R16 明确：**调用方若需要抛出，用 `_raise_if_exception(box, name)`**（§4.5），不要依赖隐式行为。

### 4.3 `_call`（继承 R15 §4.1，规则不变）

```python
def _call(box, fn, *args, **kwargs):
    try:
        box.set_result(fn(*args, **kwargs))
    except BaseException as error:      # 线程边界：任何异常都要带出来
        box.set_exception(error)
```

规则 H-1…H-5 同 R15 §4.1；H-6（复刻测试可直接 `set_result`）同 R15 §4.2。

### 4.4 `join_all`（R16 修正）

R15 §5.2 说“`_join_all` 对每个线程 join(WAIT) 并断言 `not is_alive()`”。R14 §3.2 的 `_join_all` 是 `assert not alive` —— 用 `assert` 意味着一个线程存活会**短路**后续检查（第一个存活线程之后的线程不再被检查）。任务书 P1-4 要求“即使某个线程失败，也继续检查其他线程”。R16 的最终版（唯一实现，下面是 `_TestContext.join_all` 的方法体）：

```python
def join_all(self, threads=None, *, timeout=WAIT):
    """Join every thread; report every survivor, not just the first."""
    targets = self.threads if threads is None else list(threads)
    failures = []
    for thread in targets:
        try:
            thread.join(timeout)
        except BaseException as error:          # noqa: BLE001 - 收集，不中断
            failures.append(f"{thread.name}: join raised "
                            f"{type(error).__name__}")
        if thread.is_alive():
            failures.append(f"{thread.name}: still alive after {timeout}s")
    if failures:
        self.abort.set()                        # 让仍在 _wait 的线程退出
        pytest.fail("；".join(failures))         # 一次性报出全部，不短路
```

要点：(a) `join` 的异常被收集而不是中断循环，每个线程都一定被 join、一定被检查存活；(b) 所有失败合并成**一条** `pytest.fail`，诊断信息一次看全；(c) `pytest.fail` 之前先置 `ctx.abort`，让仍在 `_wait` 中的线程能退出。

### 4.5 P1-4：工作线程超时如何传到主线程

R15 的链路是错的：

```text
工作线程 _wait 超时 → pytest.fail(...)  ← 失败发生在工作线程，主测试线程不受影响
```

R16 的链路：

```text
工作线程 _wait 超时
   → 置 ctx.abort（让其它工作线程尽快退出）
   → raise _WaitTimeout(name)             # BaseException，不会被 except Exception 吞
线程体: _call 的 except BaseException 捕获 → box.set_exception(_WaitTimeout)
线程正常结束
主线程: ctx.join_all → box.result_or_exception() → _raise_if_exception(box)
   → 重新 raise _WaitTimeout → pytest 看到失败
```

```python
class _WaitTimeout(BaseException):
    """工作线程在 _wait 中等待超时。由 _call 装入 box，主线程重抛。"""


def _raise_if_exception(box, name):
    outcome = box.result_or_exception()
    if isinstance(outcome, BaseException):
        raise outcome
    return outcome
```

**要点**：

| # | 要点 |
|---|---|
| T-1 | `_wait` **永不**在工作线程内调用 `pytest.fail`；它只抛 `_WaitTimeout` |
| T-2 | `_WaitTimeout` 继承 `BaseException`，不会被线程体里任何 `except Exception` 误吞 |
| T-3 | 主线程**必须**通过 `_raise_if_exception` 读取，否则超时会被静默吞掉（R15 的隐患） |
| T-4 | `_join_all` 无条件检查所有线程；一个线程失败不影响其它线程的检查与清理 |
| T-5 | 测试在 `with _TestContext():` 块结束后**一定会** join 所有由它启动的线程（`__exit__` 中执行） |

### 4.6 `_fail_and_release`（R15 引用了但没定义）

```python
def _fail_and_release(ctx, message):
    """主线程失败前先放走所有工作线程，再 fail。"""
    ctx.abort.set()
    ctx.join_all(ctx.threads, timeout=FINAL_JOIN)
    pytest.fail(message)
```

`FINAL_JOIN = 1.0`：主线程已失败，给工作线程 1 秒退出窗口；存活线程仍会被 `join_all` 报出并 fail。

---

## 五、P1-3：`_ABORT` 的测试级隔离

### 5.1 R15 的问题

| R15 写法 | 问题 |
|---|---|
| `_ABORT = threading.Event()`（模块级） | 全局可变状态；一次超时后常置位 |
| 全文没有 `_ABORT.clear()` | 后续所有测试的第一个 `_wait` 立刻抛 `_TestAborted` |
| 若在测试开头 `clear()` | 上一次测试残留的工作线程（daemon，仍在 `_wait` 的 50ms 循环里）会在 `clear()` 之后**继续运行**，并与新测试共享模块级 Event |
| `_release_all_events()` 无参数 | 无法区分“哪一次测试”的等待者 |

### 5.2 R16：`_TestContext`

```python
FINAL_JOIN = 1.0


class _TestContext:
    """一次测试的中止状态与线程登记。不可复用、不可跨测试共享。"""

    def __init__(self):
        self.abort = threading.Event()      # 本测试专属
        self.threads = []
        self._closed = False

    # ---- 线程 ----
    def start(self, target, *, name):
        thread = threading.Thread(name=name, daemon=True, target=target)
        self.threads.append(thread)
        thread.start()
        return thread

    def join_all(self, threads=None, *, timeout=WAIT):
        targets = self.threads if threads is None else list(threads)
        failures = []
        for thread in targets:
            try:
                thread.join(timeout)
            except BaseException as error:          # noqa: BLE001 - 收集，不中断
                failures.append(f"{thread.name}: join raised "
                                f"{type(error).__name__}")
            if thread.is_alive():
                failures.append(f"{thread.name}: still alive after {timeout}s")
        if failures:
            self.abort.set()
            pytest.fail("；".join(failures))

    # ---- 生命周期 ----
    def __enter__(self):
        assert not self._closed, "_TestContext 不可复用"
        return self

    def __exit__(self, exc_type, exc, tb):
        self.abort.set()                            # 无条件：任何退出路径都放走等待者
        try:
            self.join_all(timeout=FINAL_JOIN)
        except BaseException:                       # noqa: BLE001
            if exc is None:
                raise                               # 它是本次测试真正的失败
            # 测试已因其它原因失败：保留原异常，把线程泄漏信息附在 traceback 之外
            import warnings
            warnings.warn("_TestContext: 退出时仍有未退出的线程："
                          f"{[t.name for t in self.threads if t.is_alive()]}")
        finally:
            self._closed = True
        return False


def _wait(event, name, *, ctx):
    """工作线程等待许可；超时抛 _WaitTimeout（由 _call 入 box），绝不直接 fail。"""
    deadline = time.monotonic() + WAIT
    while True:
        if event.wait(0.05):
            return
        if ctx.abort.is_set():
            raise _TestAborted(name)               # 本测试已被中止
        if time.monotonic() >= deadline:
            ctx.abort.set()                        # 先放其它等待者
            raise _WaitTimeout(name)               # 再由主线程重抛
```

### 5.3 隔离性说明

| # | 性质 | 机制 |
|---|---|---|
| I-1 | 一个测试的 abort 不影响另一个测试 | `abort` 是 `_TestContext` 的实例字段，每次测试新建 |
| I-2 | 测试结束时**一定**置 abort | `__exit__` 无条件 `self.abort.set()`，无论正常退出还是异常 |
| I-3 | 测试结束时**一定** join 所有线程 | `__exit__` 调用 `join_all(timeout=FINAL_JOIN)` |
| I-4 | 旧线程不会读到“被重置的 abort” | 不存在共享 Event，因此**没有**“重置后继续运行”的窗口；旧线程只持有旧的 ctx.abort，而它在 `__exit__` 已置位 |
| I-5 | 不存在模块级可变状态 | `_ABORT` 删除；`WAIT` / `WINDOW` / `FINAL_JOIN` 是常量 |
| I-6 | ctx 不可复用 | `__enter__` 断言 `not self._closed`；复用直接失败（见 §5.2 的实现） |

### 5.4 与 R15 的差异

| R15 | R16 |
|---|---|
| 模块级 `_ABORT` | 每测试 `ctx.abort` |
| `_release_all_events()` 无参置全局 | `ctx.abort.set()` |
| `pytest.fail` 在工作线程内 | 抛 `_WaitTimeout`，主线程重抛 |
| 无清理阶段 | `__exit__` 无条件 abort + join |
| 线程由 `threading.Thread(...)` 直接创建 | 只经 `ctx.start(...)` 创建（便于登记与统一清理） |

---

## 六、P2-2：闭包术语与自由变量断言

### 6.1 R15 的错误表述

R15 §6.2：

> 工厂：把 Event 显式注入，返回一个**无自由变量**的替换实现。

闭包**必然**有自由变量 —— 这正是它捕获 `fence_written` 的方式。R15 紧接着又写“`co_freevars` 只允许是 `fence_written`”，两句互相矛盾。

### 6.2 R16 表述

> 工厂返回的替换实现**仅允许捕获 `fence_written` 一个明确依赖**；不得捕获任何其它测试局部变量。

```python
def _make_r11_shaped_mark_poisoned(fence_written):
    """工厂：把 Event 显式注入；返回的实现只捕获 fence_written 一个依赖。"""
    def variant(self, reason):
        # R11 形状：fence 写入不需要、也不获取 self._lock
        self._fence.poison_fence = True
        if fence_written is not None:
            fence_written.set()
        return False
    return variant
```

### 6.3 静态断言（编码阶段执行）

| # | 断言 | 说明 |
|---|---|---|
| F-1 | `variant.__code__.co_freevars == ("fence_written",)` | 精确相等，不是子集 |
| F-2 | `"self"` **不在** `co_freevars` | `self` 是参数，不是闭包变量 |
| F-3 | `"self"` **在** `variant.__code__.co_varnames` | 佐证 F-2 |
| F-4 | `variant.__code__.co_names` **不包含**任何 `_lock` 相关名字 | 变体不得接近服务锁 |
| F-5 | `variant.__code__.co_names` **不包含**测试局部名（`observed`、`ctx`、`box_*` 等） | 防止隐式捕获 |

F-4 的意义：若有人把变体写成 `with self._lock: ...`，`co_names` 会出现 `_lock`，F-4 立刻失败 —— 这正是任务书“不得再次使用 B 先获取同一把服务锁”的红线。

> **[U] U-5**：`co_freevars` 的顺序在 CPython 中是按变量名排序的，但这是实现细节。R16 建议 F-1 使用 `sorted(...) == ["fence_written"]` 而非依赖顺序。编码阶段二选一，R16 取 `set(__code__.co_freevars) == {"fence_written"}`。

### 6.4 `fence_event` 在两侧的语义（保留 R15 §6.4，补一条）

| 实现 | 注入对象 | `fence_event` 何时置位 | 是否在锁内 |
|---|---|---|---|
| 正确实现 | `svc._fence_set_locked` | B 拿到 `self._lock` 后真正写入时 | 是 |
| 阴性变体 | `svc._mark_poisoned`（整体替换） | 变体赋值后立即 | 否 |

**新增**：`fence_event` 在正确实现下若在 `A 放行前`置位，说明 B 绕过了锁 —— 这本身就是设计违约，`ENTERED_FENCED` 在 T103-C 上必须 fail（§3.3）。

---

## 七、P1-1：锁内日志入口计数（重新核对）

### 7.1 口径定义

R15 的三个数字（10 / 8 / 11）混用了两个不同的度量，且**入口数算错**。R16 先定义三个**互不混用**的口径：

| 口径 | 定义 | R16 数值 |
|---|---|---|
| **日志调用点**（`log_site`） | 源码中 `logger.*` 语句的直接位置（行号唯一） | **10** |
| **lock-site** | (日志调用点, **直接包裹它的** `with self._lock` 块) 组合；`logger` 直接写在锁块里才算 | **7** |
| **reach-path** | 从某个**公开方法入口**出发、在持有 `self._lock` 时**可到达**该日志调用点的调用链；同一调用点经不同入口到达计多次 | **14** |
| **涉及函数** | 上述 10 个调用点所属的函数名去重 | **8** |

R16 不再使用“锁内动态调用入口 11”这一数值；改用 `reach-path = 14`。**若评审要求保持 R15 的“入口”术语，其正确数值同样是 14，不是 11。**

### 7.2 逐调用点核对（AST 实测）

以下为本轮对 `app/projects/command_runs/service.py` 的 AST 只读统计（脚本见 §7.4）。

| # | 行 | 函数 | 级别 / 事件 | 直接持锁？ | reach-path 入口 |
|---|---|---|---|---|---|
| 1 | `:232` | `create_plan` | info `command_plan_created` | ✅ 是（`:221`） | ① `create_plan` 公共入口 ② `edit_args:414`（锁内调用） |
| 2 | `:342` | `authorize` | warning `command_authorize_refused`（hash 变化） | ✅ 是（`:317`） | ① `authorize` 公共入口 |
| 3 | `:355` | `authorize` | warning `command_authorize_refused`（身份拒绝） | ✅ 是 | ① `authorize` 公共入口 |
| 4 | `:369` | `authorize` | info `command_authorized` | ✅ 是 | ① `authorize` 公共入口 |
| 5 | `:434` | `edit_args` | info `command_plan_edited` | ✅ 是（`:407`） | ① `edit_args` 公共入口 |
| 6 | `:487` | `start_run` | warning `command_start_unavailable` | ✅ 是（`:470`） | ① `start_run` 公共入口 |
| 7 | `:596` | `finish_run` | info `command_run_finished` | ✅ 是（`:571`） | ① `finish_run` 公共入口 ② `start_run:545`（`:544` 锁内） |
| 8 | `:694` | `_project_root` | exception `project_root_for failed` | ❌ 否 | ① `authorize:330` ② `start_run:496` ③ **`edit_args:414 → create_plan:220 → :694`**（见 §7.3） |
| 9 | `:769` | `_expire_previous_authorization` | warning `command_authorization_superseded` | ❌ 否 | ① `authorize:364` |
| 10 | `:844` | `_git_config_reasons` | exception `git config audit failed` | ❌ 否 | ① `start_run:499 → _check_target_before_start:824` |
| | | | | **lock-site** | **7** |
| | | | | **reach-path** | **14** ← 见 §7.3 修正 |

### 7.3 关键修正：`edit_args:414 → create_plan` 的锁状态

R15 §7.2 写：

> `:232` 是否还有第二个锁内入口 —— **没有**。`edit_args`（`:407-436`）不调用 `create_plan`。

**这是错的。** 源码 `:414`：

```text
app/projects/command_runs/service.py:407:        with self._lock:
app/projects/command_runs/service.py:413:            self.expire(plan_id, reason="arguments were edited")
app/projects/command_runs/service.py:414:            edited_plan = self.create_plan(CommandRequest(
app/projects/command_runs/service.py:220:        root = self._project_root(request.project_id)      # ← 在 create_plan 内
app/projects/command_runs/service.py:221:        with self._lock:                                   # ← 再次进入（RLock）
app/projects/command_runs/service.py:232:            logger.info("command_plan_created: ...")
```

后果有三条，必须在 R16 中同时修正：

1. **`:232` 有 2 个 reach-path**（公共入口 + `edit_args:414`），不是 1 个。
2. **`:694` 有 3 个锁内 reach-path**，不是 2 个：`authorize:330`、`start_run:496`、以及 **`edit_args:414 → create_plan:220`**。`create_plan:220` 自身在锁外（`:221` 才 `with`），但**当 `create_plan` 被 `edit_args` 在锁内调用时**，`:220` 确实在持有 `self._lock` 的状态下执行 —— RLock 可重入，`:221` 的 `with` 是第二次进入。
3. R16 的 `reach-path` 因此为 **14**：

```text
:232   2   (create_plan / edit_args:414)
:342   1   (authorize)
:355   1   (authorize)
:369   1   (authorize)
:434   1   (edit_args)
:487   1   (start_run)
:596   2   (finish_run / start_run:545)
:694   3   (authorize:330 / start_run:496 / edit_args:414→create_plan:220)
:769   1   (authorize:364)
:844   1   (start_run:499→_check_target_before_start:824)
--------------------------------------------
            14
```

**校验**：`lock-site 7`（`:232/:342/:355/:369/:434/:487/:596`）+ `间接 reach 7`（`:694`×3、`:769`×1、`:844`×1、`:596` 的第二个入口 1、`:232` 的第二个入口 1）= **14**。
（`:596` 与 `:232` 的第二入口虽在 `lock-site` 里已计一次，但作为**不同入口**再计一次。）

### 7.4 源码证据（本轮 AST 输出，只读）

```text
create_plan                  line  220  -> _project_root                    in-lock=False
propose                      line  263  -> create_plan                      in-lock=False
authorize                    line  330  -> _project_root                    in-lock=True
authorize                    line  364  -> _expire_previous_authorization   in-lock=True
edit_args                    line  413  -> expire                           in-lock=True
edit_args                    line  414  -> create_plan                      in-lock=True   ← R15 漏掉的入口
start_run                    line  545  -> finish_run                       in-lock=True
start_run                    line  496  -> _project_root                    in-lock=True
start_run                    line  497  -> _check_spec_unchanged            in-lock=True
start_run                    line  499  -> _check_target_before_start       in-lock=True
_check_target_before_start   line  824  -> _git_config_reasons              in-lock=False
```

```text
logger calls directly inside a with self._lock block:
  create_plan                  line  232  info
  authorize                    line  369  info
  authorize                    line  342  warning
  authorize                    line  355  warning
  edit_args                    line  434  info
  start_run                    line  487  warning
  finish_run                   line  596  info
```

```text
lock blocks per function:
  create_plan      [(221, 238)]
  authorize        [(317, 373)]
  edit_args        [(407, 436)]
  start_run        [(539, 541), (544, 546), (470, 519)]
  finish_run       [(571, 598)]
  ...
```

> 生成脚本（编码阶段复核用）：
>
> ```python
> import ast
> tree = ast.parse(open("app/projects/command_runs/service.py", encoding="utf-8").read())
> cls = [n for n in tree.body
>        if isinstance(n, ast.ClassDef) and n.name == "CommandRunService"][0]
> for fn in cls.body:
>     if not isinstance(fn, ast.FunctionDef):
>         continue
>     lock = [(w.lineno, w.end_lineno) for w in ast.walk(fn)
>             if isinstance(w, ast.With)
>             and any("self._lock" in ast.unparse(i.context_expr) for i in w.items)]
>     for call in ast.walk(fn):
>         if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
>             v = call.func.value
>             if isinstance(v, ast.Name) and v.id == "self":
>                 print(fn.name, call.lineno, call.func.attr,
>                       any(lo <= call.lineno <= hi for lo, hi in lock))
> ```

### 7.5 与 R14 / R15 的数字对照（供评审快速定位）

| 口径 | R14 写的 | R15 写的 | R16 实测 | 说明 |
|---|---|---|---|---|
| 调用点 | 10 | 10 | **10** | 三轮一致 |
| 涉及函数 | 8 | 8 | **8** | 三轮一致。R16 的函数清单见 §7.1 下方的去重明细 |
| 锁内路径 / 入口 | 10（“10 条入口路径”） | 11（表内逐行相加为 12） | **reach-path 14** | R14 按“调用点 + 3 条无锁日志的经锁调用”计；R15 试图改成 11 但**表与总数不符**；R16 按 (调用点, 锁内入口) 逐对计数 |
| — | — | — | **lock-site 7** | 新增口径，与 R14 的“直接锁内 7 条”一致 |

**R14 → R15 的差异根因**：R14 的 10 = 7 个直接锁内调用点 + 3 个经锁调用的调用点（`:694/:769/:844` 各计 1）。R15 试图在 R14 基础上“把 `_project_root` 拆成 2 个入口”，但**忘了 `finish_run` 也被拆成 2 个**的情况下自己的加法，且**误否定了 `edit_args → create_plan`**。R16 直接按 (调用点, 入口) 对枚举，绕开“先算 X 再调整”的叠罗汉式推导。

**函数去重明细（8）**：`create_plan`、`authorize`、`edit_args`、`start_run`、`finish_run`、`_project_root`、`_expire_previous_authorization`、`_git_config_reasons`。**【C】** —— `:844` 的 `logger.exception` 位于 `_git_config_reasons` 内（`:831` 定义、`:844` 行）；`_check_target_before_start` **不含**日志语句，因此**不计入**函数列（R16 初稿曾误列，已修正）。

### 7.6 迁移清单（B2-B：10 项不变，测试覆盖 14 条路径）

| 迁移项 | 调用点 | 迁移后的形状（沿用 R14 §4.5） | 验收测例 |
|---|---|---|---|
| M-1 | `:232` | 锁内构造 `facts`；出锁 `_safe_log` | T117-a **+ T117-d** |
| M-2 | `:342` | 锁内置 `refusal_facts`；出锁输出再 `raise` | T117-a |
| M-3 | `:355` | 同上 | T117-a |
| M-4 | `:369` | 锁内构造 `authorized_facts`；出锁输出 | T117-a |
| M-5 | `:434` | 锁内构造 `edit_facts`；出锁输出 | T117-a |
| M-6 | `:487` | 锁内构造 `unavailable_facts`；出锁后在 `raise refusal` 之前输出 | T117-a |
| M-7 | `:596` | 锁内构造 `finished_facts`；出锁输出（兼容 `start_run` 的调用） | T117-a |
| M-8 | `:694` | `_project_root` 改为返回 `(root, reason)` 或设置标志；调用者出锁输出 | T117-b、T117-c、T117-e |
| M-9 | `:769` | 返回 `expired_plan_id`；`authorize` 出锁输出 | T117-b |
| M-10 | `:844` | 返回 `("config-audit-failed",)`（已含）+ `audit_error` 标志；`start_run` 出锁输出 | T117-c |

**覆盖矩阵（14 条 reach-path 必须全部有测例）**：

| reach-path | 覆盖测例 |
|---|---|
| `:232` ← `create_plan`（1） | T117-a |
| `:232` ← `edit_args:414`（2） | **T117-d** |
| `:342`（3）、`:355`（4）、`:369`（5） ← `authorize` | T117-a |
| `:434`（6） ← `edit_args` | T117-a |
| `:487`（7） ← `start_run` | T117-a |
| `:596`（8） ← `finish_run` | T117-a |
| `:596`（9） ← `start_run:545` | T117-a（`start_run` 正常跑完一次即覆盖） |
| `:694`（10） ← `authorize:330` | T117-b |
| `:694`（11） ← `start_run:496` | T117-c |
| `:694`（12） ← `edit_args:414→create_plan:220` | **T117-e** |
| `:769`（13） ← `authorize:364` | T117-b |
| `:844`（14） ← `start_run:499→824` | T117-c |

- **T117-d（新增）**：`edit_args` 内调用 `create_plan`，使 `_root_for` 抛 → 断言 `:694` 的 `logger.exception` 在**锁外**输出、`command_plan_created`（`:232`）在**锁外**输出、`edit_args` 的返回值不变。
- **T117-e（新增）**：同 T117-d 的调用路径，但注入点在 `edit_args` 的 create_plan 分支，用于把 `:694` 的第三个 reach-path 单独覆盖（与 T117-d 共用夹具，断言不同的观测点）。

> **[U] U-6**：T117-d / T117-e 是否合并为一个参数化用例，由编码阶段决定；R16 建议保留两个用例名，以便关闭表逐条对应。

---

## 八、P2-3：`edit_args → create_plan` 的证据分层

### 8.1 文档引用层（R14 原文说了什么）

R14 §4.2 的表格在 `:232` 行的“入口”列写的是 `create_plan`（公共入口），**没有**写“`edit_args` 不调用 `create_plan`”。R14 §4.4 的“10 条入口路径”把 `:232` 计为 1 条。

**R15 的“纠正”声称**：“R14 §4.2 称 `edit_args` 调用 `create_plan` —— 源码未见”。这句话**同时错了两半**：

- R14 §4.2 **没有**做过这个声称（R14 的错是**漏计**，不是**多计**）；
- “源码未见”是错的 —— 源码 `:414` 明确存在该调用。

### 8.2 源码只读核对层（本轮实测）

| 核对项 | 命令 | 结果 |
|---|---|---|
| `create_plan` 的全部调用点 | `grep -n "create_plan(" app/projects/command_runs/service.py` | `:208`（定义）、`:263`（`propose`，锁外）、`:414`（`edit_args`，锁内） |
| `edit_args` 的锁范围 | AST `lock blocks per function` | `edit_args [(407, 436)]` |
| `:414` 是否在锁内 | AST `in-lock` 判定 | **True** |
| `create_plan:220` 是否在锁内 | AST | 直接为 False；被 `edit_args` 调用时为 True（RLock 外层） |

### 8.3 R16 的结论

| # | 结论 | 层级 |
|---|---|---|
| 1 | `edit_args` **确实**调用 `create_plan`（`:414`），且在锁内 | 【C】 |
| 2 | R14 的错是“把 `:232` 的入口算成 1 个”，不是“声称了不存在的调用” | 【关于文档的陈述】 |
| 3 | R15 的“纠正”本身是错的，必须撤销 | 【关于文档的陈述】 |
| 4 | 因此 `:232` 的 reach-path = 2，`:694` 的 reach-path = 3 | 【C】+【D】计数口径 |

> **措辞规范**（R16 起统一）：凡引用其它轮次的文档，写成“R\<n\> §x 原文为『…』”；凡陈述源码，写成“\[C\] `service.py:<行>` 显示…”。二者不混在一句里。

---

## 九、T103-REG：沿用 R15，仅做辅助函数对齐

R15 §2.5 的偏序（`A Gate → A 发布完成 → B 写 F → A2 Gate → A2 发布`）与 §2.6 的 9 个 Event 契约**全部保留**。R16 只改辅助函数调用形状：

| R15 写法 | R16 写法 |
|---|---|
| `_start([a, b, a2])` | `a = ctx.start(thread_a, name="reg-A")` 等 |
| `boxes = {"a": ResultBox(), ...}` | `boxes = {"a": ResultBox("reg-a"), ...}` |
| `_join_all([a, b, a2])` | `ctx.join_all()`（不传时自动用 ctx.threads） |
| 主线程 `assert ev.wait(WAIT)` | 不变（主线程不用 `_wait`，W-4） |
| `boxes["a"].result_or_exception() == "A"` | `_raise_if_exception(boxes["a"], "reg-a") == "A"` |
| 线程体 `_wait(a_release, "a_release")` | `_wait(a_release, "a_release", ctx=ctx)` |

**Event 契约表（9 项）不变**，见 R15 §2.6。

---

## 十、T103-A / T103-B 的辅助函数对齐

| 用例 | R15 写法 | R16 写法 |
|---|---|---|
| T103-A | `a.start()` / `b.start()` | `ctx.start(...)` |
| T103-A | `_join_all([a, b])` | `ctx.join_all()` |
| T103-A | `box_a.result_or_exception()` | `_raise_if_exception(box_a, "t103a-A")` |
| T103-B | `b_paused` / `b_release` / `a_done` | 同上，全部经 ctx |

T103-B 的 Event 契约（`b_paused` / `b_release` / `b_fenced` / `a_done`）不变。

**E-16 的顺序说明（T103-A）**：`thread_a` 写成

```python
def thread_a():
    try:
        _call(box_a, svc.create_plan, _make_request())
    finally:
        a_returned.set()
```

`_call` 内部吞掉一切异常并写入 box（R15 §4.1），所以 `finally` 总在 `_call` **返回之后**执行 —— 即“A 的 `create_plan` 已返回（成功或失败）且已离开 `self._lock`”。这不是调度推断，是单线程内的语句顺序。R16 保留该写法并写明：`a_returned` 的语义是“A 的 `_call` 已结束”，不是“A 成功”。

---

## 十一、全局一致性检查

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | §7 入口计数 | 【已修】 | §7.2：10 / 7 / 14 / 8；逐行相加 = 14 |
| 2 | `edit_args` 调用 `create_plan` | 【已修】 | §7.3 源码证据 + §八 证据分层 |
| 3 | `:694` 的第三入口 | 【已修】 | §7.2 第 8 行；`edit_args:414→create_plan:220` |
| 4 | T103-C 三态 | 【已修】 | §3.2 |
| 5 | T103-C-neg 只认 `ENTERED_FENCED` | 【已修】 | §3.3、§3.5 |
| 6 | `_ABORT` 测试级隔离 | 【已修】 | §5.2 `_TestContext` |
| 7 | 工作线程超时传播 | 【已修】 | §4.5 `_WaitTimeout` + `_raise_if_exception` |
| 8 | 辅助函数契约 | 【已修】 | §4.1 总表；`_fail_and_release` 已定义 |
| 9 | 闭包术语 | 【已修】 | §6.2“仅允许捕获 `fence_written` 一个明确依赖” |
| 10 | 自由变量断言 | 【已修】 | §6.3 F-1…F-5；F-1 用集合比较 |
| 11 | T103-REG 偏序 | 【保留】 | R15 §2.5/§2.6；§九 仅改调用形状 |
| 12 | T103-REG Event 契约 | 【保留】 | R15 §2.6 |
| 13 | `_call(box, fn, ...)` | 【保留】 | R15 §4.1 |
| 14 | `_release_if_owner -> bool` | 【保留】 | R14 §5 / D7 |
| 15 | `_release_quietly` 分类 | 【保留】 | R15 §八 |
| 16 | T114-d | 【保留】 | R15 §8.5 |
| 17 | T112 注入 | 【保留】 | R14 §六 |
| 18 | 新增 T117-d / T117-e / T120 | 【新增】 | §7.6、§十四 |
| 19 | 风险表 / 决策表 / 矩阵 | 【已修】 | §十二–§十四 |
| 20 | 未定义引用 | 【已清零】 | §4.1 总表覆盖 R15 全文出现的每个辅助函数 |
| 21 | `seq` 未定义（R15 E-13） | 【已修】 | §3.5 补 `seq = itertools.count(1)` |
| 22 | `_run_t103_c` 缺 ctx（R15 E-14） | 【已修】 | 签名加 `*, ctx` |
| 23 | N-2 过强表述（R15 E-15） | 【已修】 | §3.4 拆成四条 |
| 24 | T103-A `a_returned` 顺序（R15 E-16） | 【已修】 | §十 末段说明 |
| 25 | `_TestContext.__exit__` 吞掉真实失败 | **自审修正** | §5.2：`exc is None` 才 raise；否则保留原异常 |

**[U] 未确认项**：

| # | 内容 | 处理 |
|---|---|---|
| U-1 | `_fence.poison_fence` 在 B2-B 中是否仍是普通字段 | R-T103-PROBE 保留 |
| U-2 | `_lock._is_owned()` 的可移植性 | R-LOG-PROBE 保留；T117 备选方案不变 |
| U-3 | `authorize:350` 锁内 `inspect` 耗时 | R-IDENTITY-IN-LOCK 保留 |
| U-4 | R14 §4.2 的原文是不是“`edit_args` 调用 `create_plan`” | **撤销** R15 的该纠正；R14 是漏计，不是错报（§8.1） |
| **U-5** | `co_freevars` 的顺序是否可作为断言的一部分 | R16 取集合比较（§6.3） |
| **U-6** | T117-d / T117-e 是否合并为参数化用例 | R16 建议保留两个名字（§7.6） |
| U-7 | `reach-path` 是否应计入 `RLock` 重入产生的“同一把锁的不同进入点” | R16 计入（`:232` 的 `edit_args:414`、`:694` 的 `edit_args:414→create_plan:220` 即是重入）；若评审要求排除重入，则 `reach-path = 12`，`:232` 与 `:694` 各减 1，**其余口径不变** |

---

## 十二、风险表（R16 新增项）

| 编号 | 风险 | 状态 | 出处 |
|---|---|---|---|
| R-FENCE-FALLBACK | fallback 不满足 A/B | 保留 | R14 §8.3 |
| R-STALE-EVENT-EXTERNAL | 旧 Event 外部持有 | 保留 | R11/R12 |
| R-TRACEBACK-LOSS | 只保留异常类型 | 保留 | R13 §4.6 |
| R-LOG-IN-LOCK-BASELINE | 基线 **10 调用点 / 7 lock-site / 14 reach-path / 8 函数** | **更新口径** | §七 |
| R-LOG-HANDLER | Handler 抛异常 | 保留 | R14 §5 |
| R-IDENTITY-IN-LOCK | `authorize:350` 锁内 `inspect` | 保留 [U] | R13 |
| R-T103-PROBE | 探针依赖普通字段 | 保留 | R14 §2.4 |
| R-LOG-PROBE | T117 依赖 `_is_owned()` | 保留 | R14 §4.5 |
| R-T103-NEG-NONDET | T103-C-neg 依赖 B 被调度 | 保留；三态后漏检窗口**更透明**（§3.6） | §三 |
| R-TEST-HANG | 测试线程超时后残留 | **改写**：`_TestContext` 生命周期兜底；`join_all` 收集全部存活线程 | §5.2、§4.4 |
| **R-TIMEOUT-SWALLOW（新增）** | 工作线程超时若不经 `_raise_if_exception`，主线程看不到 | **新增**；T-1…T-5 规则 | §4.5 |
| **R-CONTEXT-BLEED（新增）** | 上下文复用 / 跨测试共享 abort | **新增**；`_TestContext` 不可复用断言（I-1…I-6） | §5.3 |
| **R-SCRIPT-CHAIN（新增）** | `edit_args` 在锁内调用 `create_plan`，链上任何 `_project_root` 阻塞都拉长锁持有 | **新增**；R-REENTRANT-ROOT 的延伸，B2-B 迁移时须评估 | §7.3 |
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

## 十三、决策表（R16）

| 编号 | 决定 | 状态 |
|---|---|---|
| D1 | reclaim 不拆分 | 保留 |
| D3 | `edit_args` 拆两个 Txn | 保留 |
| D4 | `_starting` 兼容属性 | 保留 |
| D5 | fallback → 进程终止？ | **保持开放** |
| D6 | T103 暂停点 = `_publish` 包装器 | 保留 |
| D7 | `_release_if_owner -> bool` | 保留 |
| D8 | 测试辅助函数唯一签名 `_call(box, fn, ...)` | 保留 |
| D9 | T103-C-neg 非确定性，不得声称确定性覆盖 | 保留 |
| D10 | 锁内日志口径 | **修订**：调用点 10 / lock-site 7 / reach-path 14 / 函数 8（R15 的 10/8/11 作废） |
| **D11（新增）** | T103-C-neg 采用**三态**，仅 `ENTERED_FENCED` 构成证据 | 采纳 |
| **D12（新增）** | 中止状态**测试级**（`_TestContext`），禁止模块级 `_ABORT` 与 `clear()` | 采纳 |
| **D13（新增）** | 工作线程失败通过 `_WaitTimeout → ResultBox → 主线程重抛`，禁止线程内 `pytest.fail` | 采纳 |
| **D14（新增）** | `reach-path` 计入 `RLock` 重入入口（`:232`×2、`:694`×3） | 采纳（见 U-7） |

---

## 十四、测试矩阵（R16）

| 用例 | 目标 | 状态 | 关键断言 |
|---|---|---|---|
| T103-REG | 双锁复刻 | 保留（辅助函数对齐） | `publish_seqs == ["A","A2"]`；`fence_write_seq == 1`；`a_published`/`a2_published` 由执行者置位 |
| T103-A | 单锁 | 保留 | 锁内读 `fence_at_publish_exit is False` |
| T103-B | 单锁 | 保留 | B 先完成；A 抛 `CODE_SERVICE_POISONED` |
| T103-C | 单锁 | **修订** | 三态；`ENTERED_FENCED` → fail；`NOT_ENTERED` → skip；否则断言 N-2 |
| T103-C-neg | 变体 | **修订** | 仅 `ENTERED_FENCED` 断言；其余 skip 并写明 UNKNOWN |
| T111 | 单锁 | 保留 | `_mark_poisoned` → **False**；`state is before`；F=True（R12 §8.3 定义） |
| T112 | 单锁 | 保留 | `"_state" in calls`；`state is before` |
| T112-b | 单锁 | 保留 | 计数 == 1 |
| T112-c | 单锁 | 保留 | `KeyboardInterrupt` 不被捕获 |
| T114 | 单锁 | 保留 | `RuntimeError` + handler 抛 → 原异常不变；`critical failed` 被尝试 |
| T114-b | 单锁 | 保留 | True→`done`；False→`skipped` |
| T114-c | 单锁 | 保留 | `CODE_SERVICE_POISONED` → `critical fenced` |
| T114-d | 单锁 | 保留 | 其他 `PlanStateError` → `critical failed` |
| T115 | 单锁 | 保留 | `cancel_current` False；`Event.set` 0 次 |
| T116 | 单锁 | 保留 | 旧 Event 不影响新一轮 |
| T117-a | 单锁 | 保留 | 7 个 lock-site 调用点 |
| T117-b | 单锁 | 保留 | `authorize:330`、`authorize:364` |
| T117-c | 单锁 | 保留 | `start_run:496`、`start_run:499` |
| **T117-d** | 单锁 | **新增** | `edit_args:414→create_plan` 的 `:232` 与 `:694` 锁外输出 |
| **T117-e** | 单锁 | **新增** | `:694` 第三 reach-path 单独覆盖 |
| T118 | 单锁 | 保留 | `finally` 无日志 |
| T119 | 单锁 | 保留 | `_fence_set_locked` 纯状态 |
| **T120（新增）** | 辅助函数 | **新增** | `_TestContext` 不可复用断言；`join_all` 报出**全部**存活线程；`_WaitTimeout` 经 box 传到主线程 |

---

## 十五、R15 问题关闭状态

| R15 问题 | R16 关闭证据 | 状态 |
|---|---|---|
| P1-1 入口计数 | §7.2 逐行 = 14；§7.3 补 `edit_args:414`；§7.5 三数对照 | 关闭（口径改为 10 / 7 / 14 / 9） |
| P1-2 T103-C-neg 超时 | §3.2 三态；§3.3 断言规则；§3.6 结论表述 | 关闭 |
| P1-3 `_ABORT` 隔离 | §5.2 `_TestContext`；§5.3 I-1…I-6 | 关闭 |
| P1-4 工作线程异常传播 | §4.5 `_WaitTimeout` + `_raise_if_exception`；§4.4 `join_all` | 关闭 |
| P2-1 辅助函数接口 | §4.1 总表；`ResultBox` / `join_all` / `ctx.start` / `_fail_and_release` 全定义 | 关闭 |
| P2-2 闭包术语 | §6.2 改写；§6.3 F-1…F-5 | 关闭 |
| P2-3 源码核对证据 | §八 文档层 / 源码层分开陈述 | 关闭 |

---

## 十六、本轮边界与工作区

- 只新增 `docs/reports/F4_B2_B1_TECH_DESIGN_R16.md`；
- 未修改 `app/`、`tests/`、其他既有源码或设计文档；
- 未覆盖 R8–R15；
- 未执行 Git 写操作、未启动真实进程、未安装依赖、未进入 B2-B；
- 文中所有测试代码为**设计伪代码**，本轮**没有运行**任何测试，也不声称任何测试已通过；
- 源码事实均标注【C】并附 AST / grep 输出；设计决定标注【D】；未确认项标注【U】。

---

## 十七、停

R16 文档已完成。**等待人工独立评审，不自行宣布设计通过，不进入 B2-B。**
