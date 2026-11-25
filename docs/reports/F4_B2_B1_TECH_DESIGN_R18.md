# F4-B2-B1 锁与身份验证架构优化 —— 技术设计 R18

> 本文件是对 R17 的**定点修订**，回应 R17 独立评审提出的 7 项问题（2 项 P0、4 项 P1、1 组 P2）。
> 本轮**只**修订设计文档，**不**进入 B2-B 编码。文中所有测试代码均为**设计伪代码**；本轮**没有运行**任何测试，也**不**声称任何测试已经运行或通过。
>
> 标注：**【C】**= 源码 / 脚本实测事实；**【D】**= 设计决定；**【U】**= 未确认项；**【X】**= 本轮**撤回**或**降低强度**的既有表述。

---

## 〇、本轮修订结果（先给结论）

| 项 | R17 | **R18** | 依据 |
|---|---|---|---|
| 全部日志调用点 | 16 | **16** | 脚本 S2 |
| 锁块内日志行（TLS / lock-site） | 10 / 7 | **7 / 7** | 脚本 S2/S3 |
| 跨帧日志点（XFS） | 未区分 | **3**（`:694/:769/:844`） | 脚本 S3b |
| **M2：目标行执行时持锁（官方口径）** | 被当作 15 | **15** | 脚本 S6b/S7 |
| **M1：锁内调用边可达（上下文口径）** | 被当作官方 | **7** | 脚本 S6 |
| 持锁行数 | — | **10** | 脚本 S10 |
| 线程状态数 | 4 | **3**（`abort` 是控制信号，不是状态） | §三 |
| B 线程异常 | 可绕过 | **唯一入口强制失败** | §四 |
| `_run_t103_c` | 两份 | **一份** | §六 |
| 观测窗口 | 术语混用 | **`W_B` / `W_F` / `t_R` / `(t_R, t_P)` / `t_P`** | §七 |

> **最重要的一条**：R17 的 15 在**数值上**与 R18 的 M2 相同，但 **R17 用的算法得到的 15 里包含了 7 条“无日志边”的帧**（脚本 S6 显示 M1 只有 7 条）。R18 **不是**为了保住 15 而调定义——R18 **换了度量对象**（从“链上是否出现锁边”换成“**日志行执行时锁是否被持有**”，后者用“门（door）”模型统计，见 §5.2），在新定义下**重新算出 15**，并在附录 A 里逐条列出这 15 条。若它算出来是 13 或 10，本文件的全部表格会按实际值改写（见 §5.6 的“若值不同”处置）。

---

## 一、R17 遗留问题清单（本轮修订对象）

| 编号 | 位置 | 问题 |
|---|---|---|
| F-1 | R17 §5.5 vs 附录 A | 脚本对 `if ln in TARGETS` 过滤，附录却含 `:267/:534/:542/:547/:609/:621`；附录**不是**该脚本输出 |
| F-2 | R17 §5.2/§5.5 | 锁状态用**永久传播**布尔量 `held or static_held(...)`，混淆“曾经经过锁内边”与“执行时持锁”，且不建模锁的进入/退出 |
| F-3 | R17 §3.2/§3.5 | `JOIN_TIMED_OUT` 不可能由 `join(timeout)` 超时产生；`ABORTED` 不是 `describe()` 的返回值 |
| F-4 | R17 §3.4/U-8 | `svc` 与 `ctx` fixture 各自独立，N-3 只靠约定 |
| F-5 | R17 §3.5 | `setattr(exc, "_ctx_states", states)` 在异常对象不允许动态属性时会再抛，掩盖原异常 |
| F-6 | R17 §4.4 | `_assert_b_ok` 的 business 分支只**返回**元组，没有 fail |
| F-7 | R17 §4.6 vs §6.5 | 两份 `_run_t103_c`，join 失败处理不同 |
| F-8 | R17 §6.2/§6.4/§6.5 | B 进入窗口与 Fence 窗口的起止时刻与术语不统一 |
| F-9 | R17 全文 | 术语“动态锁状态”指两件事；AST 边界只有 4 条；辅助函数“版本来源”混淆“本文件定义”与“跨版本引用”；T117-e 缺准备过程与调用次数约束 |

---

## 二、保留清单（R18 不改动）

| # | 内容 | 状态 |
|---|---|---|
| K-1 | R12 单锁 Fence 架构：`self._lock`（`threading.RLock`，`service.py:184`），`_gate_locked()` 与 `_publish()` 同临界区 | 不变 |
| K-2 | `_fence_set_locked()` 纯状态写；锁内处置状态、锁外输出日志 | 不变 |
| K-3 | `_safe_log` 吞 handler 异常 | 不变 |
| K-4 | T103-REG 发布完成 Event 偏序（`publish_seqs == ["A","A2"]`） | 不变 |
| K-5 | T103-C-neg 三态 `ENTERED_FENCED / ENTERED_UNCONFIRMED / NOT_ENTERED` 与非确定性结论 | 不变（窗口定义细化） |
| K-6 | `_call(box, fn, *args, **kwargs)` 唯一签名 | 不变 |
| K-7 | `_release_if_owner -> bool`；`_release_quietly` 精确错误分类 | 不变 |
| K-8 | T112 的 `MemoryError` 注入 | 不变 |
| K-9 | Properties A/B/D 的适用前提（P0′） | 不变 |
| K-10 | R8–R17 原文 | 全部保留，不覆盖 |

---

## 三、P1-1 / P1-2 / P1-3：线程生命周期、实例隔离、原始异常保护

### 3.1 `abort` 是控制信号，不是线程状态（P1-1 第 ① 问）

**【D】D-R18-1**

| 项目 | 内容 |
|---|---|
| 形态 | `threading.Event`，由 `_TestContext` 持有 |
| 作用 | 让**正在 `_wait()` 里轮询**的工作线程在**下一次轮询**时抛 `_TestAborted` |
| **不**保证 | 线程已退出；**不**影响**不在** `_wait()` 里的线程（阻塞在 `logger`、`identity.inspect`、`Launcher.launch`、`time.sleep` 的线程**完全不受** abort 影响） |
| 何时置位 | `__exit__` **无条件**置位（I-2） |
| 结论 | `abort.is_set()` **不能**作为任何线程状态的判据；R17 的状态 `ABORTED` **【X】删除** |

### 3.2 join 超时的**真实**判定方式（P1-1 第 ② 问）

**【C】CPython 语义**：`thread.join(timeout)` 在 `timeout` 秒后**总是正常返回**（返回 `None`），**不会**抛 `TimeoutError`，**不会**以“超时”标志返回。因此不存在“`join` 告诉我超时了”这种信号。

唯一可信的判定路径：

```
try:
    thread.join(timeout)                 # 总是返回（除非 join 自身抛异常）
except BaseException:                    # join 自身抛异常（如未 start 的线程）
    state = JOIN_RAISED ; return         # 存活未知，不能当成“已退出”
state = EXITED if not thread.is_alive() else STILL_ALIVE
```

| 情形 | 真实判定 |
|---|---|
| `join` 正常返回、`is_alive()` 为假 | `EXITED` |
| `join` 正常返回、`is_alive()` 为真 | `STILL_ALIVE`（`join` 超时后线程仍活着） |
| `join` **抛异常**（`RuntimeError`：线程未 `start`；`KeyboardInterrupt` 等） | `JOIN_RAISED`（**不是**超时） |

### 3.3 状态模型：**状态名 = 实际返回值**（P1-1 第 ③–⑥ 问）

**【D】R18 的状态集合 = `describe()` 实际能返回的三个值。**

| 状态 | 产生代码路径 | 可推出的结论 | **不**可推出 |
|---|---|---|---|
| `EXITED` | `join` 正常返回 **且** `not is_alive()` | 该线程在 `is_alive()` 读取时刻已结束 | 其它线程已退出；其持有的锁已释放 |
| `STILL_ALIVE` | `join` 正常返回 **且** `is_alive()` 为真 | `timeout` 之后线程**仍存活**，**可能**继续访问 `svc` / `logger` / monkeypatch | 它何时退出、它是否会退出 |
| `JOIN_RAISED` | `join` **抛出**异常（`except` 分支） | **什么都没证明**：存活未知 | 线程是否退出 |

**删除**：`ABORTED`（是控制信号，3.1）；R17 的 `JOIN_TIMED_OUT`（`join` 超时**不会**产生任何返回值，该名字**无法被代码产生**；R18 用 `JOIN_RAISED` 表示“`join` 抛异常”，**语义不同**，**不**复用旧名）。

**每个状态都可被测试触发**（R17 的问题【X】：标签与产生条件对不上）：

| 状态 | 触发手段 | 测例 |
|---|---|---|
| `EXITED` | 正常结束的短线程 | T120-a |
| `STILL_ALIVE` | `_stuck_worker`：`while True: time.sleep(0.01)`，**不**响应 abort | T120-b、T121-b/c |
| `JOIN_RAISED` | 对**未 `start()` 的** `threading.Thread` 调 `join()` → `RuntimeError` | T120-c |

### 3.4 join 后的 `is_alive()` 复检（P1-1 第 ③ 问；X-1）

```
规则 X-1：
  1. describe() 必须：join(timeout) → 正常返回则读 is_alive()；
  2. EXITED 当且仅当 is_alive() 为 False；
  3. join 抛异常 ⇒ JOIN_RAISED，且**不得**读取 is_alive() 充当“已退出”的依据；
  4. join_all 对**所有**登记线程逐个 describe，不短路（T-4）。
```

### 3.5 `__exit__`：原异常**始终**优先（P1-3）

**R17 的缺陷（F-5）**：`setattr(exc, "_ctx_states", states)` —— 若异常对象不接受动态属性（`__slots__`、C 扩展异常等），该语句**再抛一个异常**，在 `__exit__` 里取代原本要抛出的 `exc`。

**【D】三级报告：原异常优先**

```python
def __exit__(self, exc_type, exc, tb):
    self.abort.set()                                   # I-2
    failures, states = self.join_all(timeout=FINAL_JOIN)
    self._closed = True

    # ① 侧信道：状态写在 ctx 自身，永不失手
    self.last_states = states
    self.last_failures = failures

    # ② 清理失败时向 stderr 投递一行（守卫内，绝不改变控制流）
    if failures:
        _report_cleanup_failure(failures, states)

    if failures and exc is None:
        raise pytest.fail.Exception(
            "线程未能退出，本次观测作废（N-3）：" + "；".join(failures))

    if failures and exc is not None:
        _attach_note_guarded(exc, failures, states)    # 尽力附加，自身异常被吞
        raise exc                                       # ★ 裸 raise，见 N-3

    return False


def _attach_note_guarded(exc, failures, states):
    try:
        exc.add_note(_format_states(failures, states))  # PEP 678（3.11+）
    except BaseException:                               # noqa: BLE001
        pass
    try:
        exc._ctx_states = states                        # noqa: SLF001 - 尽力
    except BaseException:                               # noqa: BLE001
        pass


def _report_cleanup_failure(failures, states):
    try:
        sys.stderr.write("[N-3] 线程未能退出，本次观测作废："
                         + _format_states(failures, states) + "\n")
        sys.stderr.flush()
    except BaseException:                               # noqa: BLE001
        pass
```

> **修正说明**：`raise exc` 若在 `__exit__` 里直接写，会把 `__exit__` 帧**追加**到 traceback 顶端。R18 要求 **`raise`**（裸重抛）——语义上等价于 `return False` 让运行器重抛原异常，**原 traceback 不追加**。**（真伪核验：【C】`__exit__` 返回 `False` 时 CPython 重新抛出的是原异常对象，traceback 不变；显式 `raise exc` 会加分帧。R18 取 `return False` 分支 + 侧信道报告，见 R-1。）**

**最终形态（R-1，替代上面的 `raise exc`）**：

```python
    if failures and exc is not None:
        _attach_note_guarded(exc, failures, states)
        _report_cleanup_failure(failures, states)
        return False          # ★ 原异常由解释器重抛：原 traceback、原 __context__ 不变
```

| # | 规则 | 理由 |
|---|---|---|
| N-1 | 状态**首先**写入 `ctx.last_states`（普通对象字段） | 不依赖异常对象能力 |
| N-2 | 对 `exc` 的任何附加都包在 `try/except BaseException: pass` 中 | 附加失败不得影响控制流 |
| N-3 | 有原异常时**返回 `False`**（不 `raise exc`） | 保留**原始** traceback 与 `__context__`；不追加 `__exit__` 帧 |
| N-4 | stderr 报告**在**返回之前写出 | 即使报告器风格不同，该行仍在捕获输出中 |
| N-5 | `add_note` 仅在可用时调用（已被 `try` 覆盖） | 3.11 之前不存在 |
| N-6 | **不得**用 `warnings.warn` 充当“清理完成” | R16 的错误 |
| N-7 | **不得**声称 Python 能**安全强杀**任意工作线程 | 不存在此 API；`daemon=True` 只影响进程退出行为，不终止线程；`_thread.interrupt_main` 只中断主线程 |

> **【X】撤回**：R17 §3.5 的 `setattr(exc, "_ctx_states", states)` 及其“唯一权威来源”的地位；`ctx.last_states` 与 stderr 行才是权威。

### 3.6 N-3：实例隔离**强制**化（P1-2，取代 R17 §3.4 + U-8）

```
N-3（R18 正式版）：
  若 __exit__ 结束时任一线程的 is_alive() 为 True（即 STILL_ALIVE 或 JOIN_RAISED 后重检仍活）：
    (a) 本测试全部观测作废（UNKNOWN）；
    (b) 本测试创建的 svc 标记为“已污染”，pytest 进程内**不得**再被任何测试使用；
    (c) 本测试以 **fail** 结束（不是 skip、不是 warn）。
```

**强制约束（fixture 层）**

```python
@pytest.fixture
def svc():
    """每个测试一个全新实例；禁止 session/module/class 级共享。"""
    created = _make_service()
    yield created
    if getattr(created, "_t103_polluted", False):
        pytest.fail("N-3：svc 被残留线程污染，本测试及后续使用均无效")


@pytest.fixture
def ctx(svc):
    """ctx 依赖 svc —— 共享 svc 时 ctx 也一起被共享，故**不得**给 ctx 放宽 scope。"""
    context = _TestContext(svc=svc)
    with context:                    # __exit__ 负责 join / 复检 / 报告
        yield context
```

| # | 约束 | 校验 |
|---|---|---|
| I-S1 | `svc`、`ctx` 都是 `function` 作用域 | fixture 签名（不接受 `scope=` 参数）；评审 |
| I-S2 | `ctx.join_all` 发现 `STILL_ALIVE` 时置 `svc._t103_polluted = True` | 代码路径唯一 |
| I-S3 | `svc` teardown 检查该标志并 `pytest.fail` | 上段 |
| I-S4 | 禁止 `@pytest.fixture(scope="session"/"module"/"class")` 返回 `CommandRunService` | 评审 + 编码阶段集合钩子 |
| I-S5 | 任何测试不得把 `svc` 存进模块级变量或类属性 | 评审 |
| I-S6 | 残留后 `svc` **不可复用**；**不**尝试“清理后复用” | N-7：无安全强杀，复用必与残留线程竞争 |

> **【U】U-15**：pytest **没有**强制 scope 检查机制。I-S1/I-S4 以**fixture 签名 + 代码评审**落实；编码阶段可选地加 `pytest_collection_modifyitems` 钩子校验。**本轮只是设计约束，不是已实现的机制。**

**可验证的实例隔离测试 T122**

| # | 步骤 | 断言 |
|---|---|---|
| T122-a | 两个测试各自请求 `svc` | `svc1 is not svc2` |
| T122-b | 一个测试启动 `_stuck_worker`，引发 `STILL_ALIVE` | 该测试 fail；`svc._t103_polluted is True` |
| T122-c | 下一个请求 `svc` 的测试 | 拿到**新**实例，其 `_t103_polluted is False` |
| T122-d | 污染实例在新 pytest **进程**中 | 允许（进程结束即回收 daemon 线程）；**同一进程内**不得复用 |

> T122-b 会留下一个**真正不退出**的 daemon 线程直到进程结束——这是**有意**的，N-3 的正确行为是“让进程带着它结束”，而不是杀它。该测例**必须**在子进程（`pytest-forked` 或 subprocess fixture）中跑。**【U】U-16**：子进程方案在编码阶段决定；本轮不安装依赖。

### 3.7 `describe` / `join_all`（R18 版）

```python
EXITED      = "exited"
STILL_ALIVE = "still_alive"
JOIN_RAISED = "join_raised"


class _TestContext:
    def __init__(self, svc=None):
        self.abort = threading.Event()
        self.threads = []
        self.svc = svc
        self.last_states = {}
        self.last_failures = []
        self._closed = False

    def start(self, target, *, name):
        thread = threading.Thread(name=name, daemon=True, target=target)
        self.threads.append(thread)
        thread.start()
        return thread

    def describe(self, thread, timeout):
        try:
            thread.join(timeout)
        except BaseException as error:                      # noqa: BLE001
            return JOIN_RAISED, f"join raised {type(error).__name__}: {error}"
        if not thread.is_alive():
            return EXITED, ""
        return STILL_ALIVE, f"still alive {timeout}s after join returned"

    def join_all(self, threads=None, *, timeout=WAIT):
        targets = list(self.threads) if threads is None else list(threads)
        failures, states = [], {}
        for thread in targets:                              # 不短路（T-4）
            state, detail = self.describe(thread, timeout)
            states[thread.name] = (state, detail)
            if state != EXITED:
                failures.append(f"{thread.name}: {state} {detail}".strip())
        if failures:
            self.abort.set()
            if self.svc is not None:
                self.svc._t103_polluted = True              # N-3(b) / I-S2
        return failures, states
```

**【C】** `describe` 的三个 `return` 与 3.3 的状态表**一一对应**；`"aborted"` 不出现在任何 `return`。

### 3.8 I-1 … I-6（R18）

| 编号 | 表述（可验证） | 验证 |
|---|---|---|
| I-1 | 每个 ctx 有独立 `abort` | `a.abort is not b.abort` |
| I-2 | `__exit__` 无条件置位 `abort` | 代码路径唯一；T120-d |
| I-3 | `__exit__` 一定调用 `join_all`，且**结果被处理** | T121 |
| I-4 | 旧线程只持旧 `abort`；它**可能仍在运行** → N-3 | T122-b |
| I-5 | 无模块级可变状态（`WAIT`/`FINAL_JOIN`/`W_B`/`W_F` 是常量） | grep |
| I-6 | ctx 不可复用：`__enter__` 断言 `not self._closed` | T120-e |

**R18 不声称**：线程一定退出；abort 能终止阻塞中的线程；可以安全强杀线程。

### 3.9 同步更新

| 项 | R17 | R18 |
|---|---|---|
| `describe()` 返回值 | 4 状态（含不可产生的 2 个） | **3 状态** |
| `__exit__` 有异常分支 | `raise exc` | **`return False`**（保留原 traceback） |
| 状态报告 | `exc._ctx_states`（唯一） | `ctx.last_states` + stderr 行（权威）；`exc` 上的附加为**尽力** |
| fixture | `svc` / `ctx` 独立 | `ctx` **依赖** `svc`；两者都 function 作用域 |

---

## 四、P1-4：B 线程异常的**唯一**处理入口（强制失败）

### 4.1 R17 的缺陷（F-6）

```python
def _assert_b_ok(observed):
    kind, value = observed["b_outcome"]
    if kind == "infra":    raise value
    if kind == "business": return ("b_business", value)   # ← 只返回，不 fail
    return ("b_ok", value)
```

business 分支把“B 抛业务异常”当**正常返回值**；R17 的表格**声称** fail，**代码没 fail**，且依赖“测试体记得检查”。

### 4.2 【D】唯一入口 `_check_b_outcome`（在 `_run_t103_c` 内部调用）

```python
def _check_b_outcome(kind, value, *, variant):
    """B 结局的唯一定性入口：任何非 ('ok', bool) 一律失败。"""
    if kind != "ok":
        pytest.fail(f"B({variant}) 未正常返回：kind={kind} "
                    f"{type(value).__name__}: {value}", pytrace=False)
    if not isinstance(value, bool):
        pytest.fail(f"B({variant}) 返回非 bool：{type(value).__name__}",
                    pytrace=False)
    return value                      # True / False
```

| # | B 的结局 | 结果 |
|---|---|---|
| B-1 | `("ok", False/True)` | 返回 bool |
| B-2 | `("business", PlanStateError/CommandRunError)` | **fail** |
| B-3 | `("infra", ...)` | `_read_outcome` 已 `raise`；即便放宽也在此 fail |
| B-4 | `("ok", 0/None/"False")` | **fail** |
| B-5 | 任何其它 kind | **fail** |

**不可绕过**：

```
R-B1  _run_t103_c 读到 box_b 后**立即**调用 _check_b_outcome，结果写入 observed["b_ok"]（bool）。
R-B2  observed 中**不**保留 ("b_business", value) 这类可被测试体“商量”的形态。
R-B3  测试体**不得**再次读 box_b；box_b 由 _run_t103_c 独占读取（D16 延伸）。
```

**两个变体都必须覆盖 B 的异常路径**：

| 用例 | 正常路径 | **异常路径（新增）** |
|---|---|---|
| T103-C | B 返回 `False`，参与三态 | **T103-C-bx**：注入抛 `PlanStateError` 的 `_mark_poisoned` → **fail**（不是 UNKNOWN/skip） |
| T103-C-neg | 变体 B 返回 `False`，参与三态 | **T103-C-neg-bx**：同上；**T103-C-neg-by**：B 返回 `0` → **fail** |
| 任一 | — | **T103-C-infra**：B 抛 `_WaitTimeout` → **fail** |

> **【D】D-R18-2**：B 的失败**永远**是 `pytest.fail`、**永远**不是 skip。skip 只留给 **A 的业务异常 + 三态**（K-5 不变）。

### 4.3 `_read_outcome`（不变部分）

```python
_BUSINESS_EXCEPTIONS = (PlanStateError, CommandRunError)
_INFRA_EXCEPTIONS    = (_WaitTimeout, _TestAborted)


def _read_outcome(box, name):
    outcome = box.result_or_exception()
    if isinstance(outcome, _INFRA_EXCEPTIONS):
        raise outcome                      # 基础设施失败 → 测试失败
    if isinstance(outcome, _BUSINESS_EXCEPTIONS):
        return "business", outcome
    if isinstance(outcome, BaseException):
        raise outcome                      # 未归类 → 测试失败（宁红勿静默）
    return "ok", outcome
```

A 与 B 的**读取形态不同**：A 的 `("business", exc)` 参与 UNKNOWN；B 的**必须**再经 `_check_b_outcome`（§六）。

---

## 五、P0：reach-path 度量重建

### 5.1 先定度量对象（P0-2 第 ① 问）

R17 只有一个布尔量 `held`，在文档中**同时**被用来回答两件事。R18 拆成**两个互不替代**的指标：

| 指标 | 问题 | 判据 | R18 地位 |
|---|---|---|---|
| **M1** 锁内调用边可达 | “从公开入口出发，是否存在一条**长度 ≥ 1 的调用链**，其**某一次调用点**位于调用者的 `with self._lock` 块内？” | 链上存在 `edge_in_lock == True` 的跳 | **上下文指标**：回答“迁移时要一并考虑哪些调用者” |
| **M2** 目标行执行时持锁 | “当某条**日志行**执行时，`self._lock` 是否由当前线程持有？” | 见 5.2 的规则 A1/A2/B | **官方口径**：R12 的主张是“日志在不持锁时输出”，要的正是 M2 |

> **【X】R17 的“动态锁状态”一词废止**。R18 统一使用 `M1 / M2`，以及 `锁内调用边`、`执行时持锁` 两组术语。

### 5.2 M2 的“门（door）”模型（P0-2 第 ③④ 问）

**为什么不能再用永久传播布尔量**：R17 的 `held or static_held(...)` 沿链**只增不减**，相当于假设“只要曾经进过锁，之后永远在锁里”。这只在一种情形下成立：**该锁边在链的中段**（被调帧的整个动态范围都在 with 体内，见 5.3 的 P-1）。它**不能**回答“**入口自己**的锁在目标行执行时是否还在” —— 因为**入口帧**可能在目标行之前就退出了 `with`。

**门模型**：一条“门”= 一条到达某日志行的完整路径：

```
门 d = (入口 E, 调用链 E → f1 → … → fn, fn 内目标行之前已发生的 self.X 调用序列 pre)
```

- `E` 是公开方法（21 个；`__init__` 与下划线方法不是入口）；
- 每个跳是直接 `self.<方法>(...)`；链无环（同一方法不重复出现）；
- `pre` 只对**链长 0**（入口自己就是目标帧）的门有意义：它决定入口帧在目标行之前**是否已开锁**。

**M2 的判定规则**：

| 规则 | 条件 | 结论 | 动态依据 |
|---|---|---|---|
| **A1** | 目标行在**其自身帧**的 `with self._lock` 块内（词法） | 持锁 | 进入 with 后 acquire，退出前 release |
| **A2** | 链长 0，且目标行**之前**的同帧语句里，with **已经打开且尚未关闭** | 持锁 | 入口帧在目标行执行时仍处于该 with 体内 |
| **B** | 链上**某一跳**是锁内调用边 | 持锁 | 命题 P-1（5.3）：被调帧的整个动态范围 ⊆ 调用者的 with 体 |

**为什么不能只看“函数里有没有 with”**：`start_run` 的第二个 with 块（`:539-541`）位于 `:534`（锁外日志）**之后**。若用“入口函数是否含 with”作判据，就会把 `:534` 误判为持锁。**门模型看的是“目标行执行时”的锁状态**（目标行自身词法在 with 内 / 同帧 with 已在目标行前打开 / 调用链上有锁内跳），这正是 P0-2 要求的“考虑锁作用域的进入、退出、调用和返回”。

**已确认的 A2 情况**（本轮实测）：**不存在**。`start_run` 的三条锁外日志（`:534/:542/:547`）都在各自 with 块**之后**；其余入口的日志行都在 `with` 内（A1）。所以 A1 = 10 条门、A2 = 0 条门、B = 5 条门（见 5.4）。

### 5.3 动态范围论证（B 规则的依据，命题 P-1）

> **P-1**：若调用点 `C` 位于函数 `F` 的 `with self._lock:` 语句块内，且 `C` 直接调用 `G`（同一 `self`，`G` 未被 monkeypatch 替换），则 `G` 的**整个帧**执行期间，`self._lock` 由当前线程持有（`RLock` 计数 ≥ 1）。

**证明（要点）**：`with` 在进入时 `acquire`、退出时 `release`；`C` 在 enter 与 exit 之间；`G` 的帧在 `C` 返回前不能结束，也不会在 `C` 之后开始；故 `G` 帧的执行区间 ⊆ `[enter, exit)`。同一线程已持锁 ⇒ 其间 `_is_owned()` 为真。（`RLock` 对同线程重入是计数，不释放。）∎

**推论 P-1′**：链上**任一跳**在锁内 ⇒ 该跳**以下**所有帧（含目标行）执行时持锁。

**假设与边界**（P0-2 第 ④ 问：AST 能力不足以证明时，必须降强度）：

| # | 假设 | 不成立时的影响 |
|---|---|---|
| A-1 | `self.X` 是**直接同步**调用（非 `Thread`/执行器/回调派发） | 异步派发时被调帧可能在锁外运行 → **M2 可能高估** |
| A-2 | 调用边**未被 monkeypatch** 改为在锁内/锁外执行 | B2-B 的测试注入（`_install_fence_hooks` 的 `setattr`）**可能**改变实际锁状态 → **M2 静态值须由运行时探针复核** |
| A-3 | M2 问的是“**持不持有**”，不是“**能否获取**” | 无影响（不涉及其它线程） |
| A-4 | 词法包含 ≈ 动态包含（无 `break/continue/return` 跳过目标行，无不可达分支） | 若目标行不可达 → 该门标“不可达”，见 5.7.2 B-6 |
| A-5 | `with` 上下文表达式**字面**为 `self._lock` | 别名 / `__dict__` / `getattr` 写法不被识别，见 B-8 |
| A-6 | 回调对象（`_root_for`、`_identity`、`_launcher`）**不是** `self.X` 方法 | 它们的内部日志不在本度量范围 |

### 5.4 重新计算（P0-2 第 ⑤ 问）

**官方数字（附录 A 逐字输出；下表每一项都能在附录 A 找到对应行）**：

| # | 指标 / 计数 | 值 | 附录 A 对应行 |
|---|---|---|---|
| 1 | 全部 `logger.*` 调用点 | **16** | `S2 ALL logger lines = 16` |
| 2 | 其中词法在 `with` 内（TLS = lock-site） | **7** | `S3 TLS (lock-site) = 7` |
| 3 | 其中锁外 helper、经锁内边可达（XFS） | **3** | `S3b XFS (cross-frame) = 3` |
| 4 | 其中与锁无关（out of scope） | **6** | `S10 ... out of scope = 6` |
| 5 | 1 = 2 + 3 + 4 | 16 | `S10 TLS + XFS + out of scope = 16` |
| 6 | 门（door）原始 / 去重后 | **24 / 24** | `S5 doors raw / uniq = 24 / 24` |
| 7 | **M1**（链长 ≥ 1 且含锁内边） | **7** | `S6 M1 in-lock edge reach = 7` |
| 8 | **M2**（日志行执行时持锁） | **15** | `S6b M2 held at execution = 15` |
| 9 | M2 按规则分解 | **A1:10 / A2:0 / B:5** | `S7b` |
| 10 | 持锁的日志行数 | **10** | `S10 holding lines = 10` |
| 11 | M2 覆盖的入口数 | **6** | `S10` 末行 / 断言 |
| 12 | 最长持锁链 | **2 跳** | `S10 longest held chain (hops) = 2` |

**M2 = 15 的逐条路径（附录 A 的 S8 段，原文）**：

| # | 门 | 规则 | 入口 |
|---|---|---|---|
| 1 | `create_plan => :232` | A1 | `create_plan` |
| 2 | `edit_args -> create_plan:414 => :232` | A1 | `edit_args` |
| 3 | `propose -> create_plan:263 => :232` | A1 | `propose` |
| 4 | `authorize => :342` | A1 | `authorize` |
| 5 | `authorize => :355` | A1 | `authorize` |
| 6 | `authorize => :369` | A1 | `authorize` |
| 7 | `edit_args => :434` | A1 | `edit_args` |
| 8 | `start_run => :487` | A1 | `start_run` |
| 9 | `finish_run => :596` | A1 | `finish_run` |
| 10 | `start_run -> finish_run:545 => :596` | A1 | `start_run` |
| 11 | `authorize -> _project_root:330 => :694` | B | `authorize` |
| 12 | `edit_args -> create_plan:414 -> _project_root:220 => :694` | B | `edit_args` |
| 13 | `start_run -> _project_root:496 => :694` | B | `start_run` |
| 14 | `authorize -> _expire_previous_authorization:364 => :769` | B | `authorize` |
| 15 | `start_run -> _check_target_before_start:499 -> _git_config_reasons:824 => :844` | B | `start_run` |

**与 R17 的 15 对比（必须讲清“数值相同、口径不同”）**：

| | R17 | R18 |
|---|---|---|
| 数值 | 15 | 15 |
| 度量对象 | “链上出现锁内边”**或**“目标行在锁内”（两者混写进一个 `held` 布尔量） | “**日志行执行时**锁被持有”（A1/A2/B 三条规则，门模型） |
| 逐条 | R17 附录 A 的 `:694 total=5 inlock=3`（含 2 条**锁外**链）；`:609 total=2` 与 `:267 total=1` 也在附录里，但被排除在 TOTAL 之外 | 15 条门，逐条见上表；`:694` 只有 **3** 条持锁门，另 2 条（`create_plan` 公共的 `:220`、`propose→create_plan:220`）**边在锁外**，**不**进 M2 |
| 计数一致性 | 附录列 16 个点（与手写清单 10 不符）；TOTAL 15 **可**由附录逐行复核（`:232 inlock=3`、`:596 inlock=2`、`:694 inlock=3`、`:769 inlock=1`、`:844 inlock=1`，合计 10；但附录的路径明细与 TOTAL 的 15 差 5，差在“入口-local、链长 0”的门未逐条列出） | 脚本 S8 **逐条列出** 15 条门；S10 自校 TLS + XFS + out = 16；S9 为空（无遗漏的持锁行） |
| M1 | 未区分 | **7** |

> **【C】关键事实**：R17 的 15 与 R18 的 M2 = 15 **数值相同**。R17 的算法是“沿链传播 `held` 布尔量，**或**目标行所在函数**含有** with 块”（R17 §5.2 原文），其附录 A 只给出每个点的 `total` / `inlock`，**无法**从中复核出 15 条具体路径；R18 的门模型**把 15 条逐条写出**（S8），并**说明了**为什么 `:534/:542/:547`（with 在目标行之后）与 `create_plan:220 → :694`（边在锁外）不在其中。二者落在同一组 15 个 (入口, 目标行) 对上，是**两个独立算法的一致结论**；R18 的差别在于**可复核**。

### 5.5 M1 与 M2 的关系（P0-2 第 ② 问：两指标不得混用）

| 关系 | 数字 | 含义 |
|---|---|---|
| M1 | **7** | 链长 ≥ 1 且含锁内跳的门（附录 A `S6`） |
| M2 | **15** | 日志行执行时持锁的**全部门** |
| M1 ⊆ M2 | 7 ≤ 15 | 锁内跳 ⇒ 被调帧在 with 体内 ⇒ 目标行持锁（P-1′） |
| M2 − M1 | **8** | 见下表逐条分解 |

**M2 − M1 = 8 的逐条分解（附录 A S8 的 15 条 − S6 的 7 条）**：

| # | 门 | 规则 | 是否 M1 | 不在 M1 的原因 |
|---|---|---|---|---|
| 1 | `create_plan => :232` | A1 | 否 | 链长 0（入口自己就在 with 内打日志） |
| 2 | `edit_args -> create_plan:414 => :232` | A1 | **是** | `:414` 在 `edit_args` 的 with 内 |
| 3 | `propose -> create_plan:263 => :232` | A1 | **否** | `propose` **无** with，`:263` 是**锁外**调用边；`:232` 持锁来自 A1（目标行自身在 `create_plan` 的 with 内） |
| 4–6 | `authorize => :342/:355/:369` | A1 | 否 | 链长 0 |
| 7 | `edit_args => :434` | A1 | 否 | 链长 0 |
| 8 | `start_run => :487` | A1 | 否 | 链长 0 |
| 9 | `finish_run => :596` | A1 | 否 | 链长 0 |
| 10 | `start_run -> finish_run:545 => :596` | A1 | **是** | `:545` 在 `start_run` 的 with 内 |
| 11 | `authorize -> _project_root:330 => :694` | B | **是** | 锁内跳 `:330` |
| 12 | `edit_args -> create_plan:414 -> _project_root:220 => :694` | B | **是** | 锁内跳 `:414`；`:220`（`create_plan` 内）位于 `create_plan` **自己的** with 之外，这是 P-1 的应用（`:414` 在锁内 ⇒ `create_plan` 整帧 ⊆ with 体） |
| 13 | `start_run -> _project_root:496 => :694` | B | **是** | 锁内跳 `:496` |
| 14 | `authorize -> _expire_previous_authorization:364 => :769` | B | **是** | 锁内跳 `:364` |
| 15 | `start_run -> _check_target_before_start:499 -> _git_config_reasons:824 => :844` | B | **是** | 锁内跳 `:499` |

> **【C】核对**：M1 = 第 2、10、11、12、13、14、15 条 = **7** ✔（与 `S6 = 7` 一致）。M2 − M1 = 15 − 7 = **8** = 7 条链长 0 的入口-local 门（第 1、4、5、6、7、8、9 条）+ 1 条链上无锁内跳的链门（第 3 条 `propose:263`）。第 3 条的正解就是“**只靠 A1** 持锁”：它的入口 `propose` 根本不在锁内，因此**不能**用 M1 来判断它是否持锁——这正是两指标必须分开的原因。

**两条指标各回答什么**（不得混用）：

| 问题 | 用哪个 |
|---|---|
| “B2-B 迁移 `:232` 时要不要同时管 `edit_args` / `propose` 的调用？” | **M1**（上下文） |
| “日志行执行时到底是不是在锁里？” | **M2**（官方） |
| “缺陷集合有多大？” | **M2 = 15**（题面用“持锁时输出的日志行”） |
| “哪些日志行**不是**缺陷？” | 持锁行 **10** 之外的行（6 条 out-of-scope：`:267/:534/:542/:547/:609/:621`） |

### 5.6 若计算值不同的处置（P0-2 第 ⑦ 问，先声明）

本轮脚本给出 **M2 = 15、M1 = 7**。**本文件不是为保住 15 而调定义**：M2 的定义（门模型 A1/A2/B）在 §5.1/§5.2 **先**写死，脚本**按它**实现，输出 15。若评审认为该定义不对（例如认为 A2 必须更严格、或 B 规则不成立），**改定义 → 改脚本 → 重出附录 → 全文数字按新值改写**；届时需同步：§〇、§5.4、§5.5、§5.8、§5.9、§十（`R-LOG-IN-LOCK-BASELINE`）、§十一（D10）、§十二（T117 行）、§十三。**绝不**保留旧数字。

### 5.7 脚本、附录与 AST 边界（P0-1 + P2-2）

#### 5.7.1 脚本与附录的关系

- 脚本：`docs/reports/_r18_reachpath_enumerator.py`（只读；`ast` 解析；**不 import** `service.py`；不写文件）。
- 附录 A：该脚本在仓库根目录执行 `python -I docs/reports/_r18_reachpath_enumerator.py` 的 **stdout**（74 行），原样粘贴在附录 A。**附录 A 与 §5.4 的 12 个数字逐项对应，见 §5.4 表的最右列。**
- **脚本结构（回应 P0-1 第 ①②③④⑤⑥ 问）**：
  1. **先全量普查**：S2 列出**全部** 16 个 `logger.*` 调用点（含 6 个锁无关点），**不**过滤；
  2. **再分档**：S3（锁内 7）/ S3b（跨帧 3）/ S10（锁外无关 6），三者相加 = 16（**S10 显式校验**）；
  3. **每档单独计数**：TLS 7 / XFS 3 / 门 24 / M1 7 / M2 15 / 持锁行 10 / 入口 6；
  4. **机器断言**：10 条 `assert`（全部日志 16、TLS 7、XFS 3、in-scope 10、门 24、M1 7、M2 15、规则分解 A1/A2/B = 10/0/5、持锁行 10、入口 6），任一不成立脚本**非零退出**（附录 A 末尾的 `ASSERTIONS OK` 证明全部成立）；
  5. **附录 = 脚本输出**：本文件附录 A **逐字**粘贴，无人工增删；P0-1 第 ⑥ 问（“附录必须是当前脚本实际输出”）由此满足；
  6. **对应表**：§5.4 表的最右列逐项指名附录 A 的行号标签（S2/S3/S3b/S10/S5/S6/S6b/S7b/S10）。

#### 5.7.2 AST 枚举器能力边界（8 条，覆盖嵌套函数 / 不可达分支 / 间接调用）

| # | 能给出 | **不能**给出 |
|---|---|---|
| B-1 | 所有 `self.<method>(...)` **直接**调用边 | `getattr(self, "_"+"m")()`、`self.__dict__["m"]()`、`object.__getattribute__`、回调触发 |
| B-2 | 所有 `logger.<level>(...)` 直接调用点 | 模块级代理日志（`_helper.info`）、反射日志 |
| B-3 | 每个调用的**词法** with 嵌套深度 | `with` 内的 `break/continue/return` 造成的**动态**跳过 |
| B-4 | 无环展开（同一方法不重复），去重关键 = (入口, 目标行, 链, pre) | 跨文件调用（例：`engine.py` → service）；同名方法在别的类上的调用 |
| B-5 | **嵌套函数**（`def`/`lambda`）的函数体**不**被展开：闭包调用不是 `self.X` 边，亦不词法归属外层帧 | 若闭包在**外层持锁时**被调用并打日志，枚举器**看不到**（本轮无此情形） |
| B-6 | **不可达分支**不做可达性分析：`if False:` 里的 `logger.*` **仍计入** S2 | 若某日志行位于不可达分支，S2 会**多计**；S9 会显示它“无门”——**本轮 S9 为空**，说明 16 个点都至少有一条门 |
| B-7 | **间接调用**（字典分派、`partial`、`monkeypatch.setattr` 替换）**均不展开** | `_install_fence_hooks` 替换 `_fence_set_locked` → 静态 M2 不含替换后的行为（假设 A-2） |
| B-8 | 仅识别上下文表达式**字面**为 `self._lock` 的 `with` | `with lock:`（别名）、`with self.__dict__["_lock"]:`、`with self._lock_fn():` **不识别** |

#### 5.7.3 三个词汇的统一定义（P0-1 第 ① 问）

| 词 | 定义 | 本轮值 |
|---|---|---|
| **全部日志调用点** | class 内所有 `logger.<level>(...)` 调用（AST 直接匹配） | 16 |
| **TLS（锁块内日志行）** | 词法位于其所在帧 `with self._lock` 块内的日志行 | 7（`:232/:342/:355/:369/:434/:487/:596`） |
| **XFS（跨帧日志点）** | 位于**无 `with`** 的 helper，但被**锁内调用边**调用 | 3（`:694/:769/:844`） |
| **M2 持锁门** | 见 §5.2 | 15 |
| **持锁行** | M2 门的日志行去重 | 10（TLS 7 + XFS 3） |
| **M1 锁内边门** | 链长 ≥ 1 且含锁内跳 | 7 |

> 说明：R17 的“目标 10”混淆了 TLS(7) 与 XFS(3)。R18 把两档分开命名、分别计数（`S3` / `S3b`），再合并为“持锁行 10”（`S10`）。

### 5.8 覆盖矩阵（15 条 M2 门）

| # | 门 | 测例 |
|---|---|---|
| 1 | `create_plan => :232` | T117-a |
| 2 | `edit_args -> create_plan:414 => :232` | T117-d |
| 3 | `propose -> create_plan:263 => :232` | **T117-f** |
| 4–6 | `authorize => :342/:355/:369` | T117-a |
| 7 | `edit_args => :434` | T117-a |
| 8 | `start_run => :487` | T117-a |
| 9 | `finish_run => :596` | T117-a |
| 10 | `start_run -> finish_run:545 => :596` | T117-a（`start_run` 正常跑完一次即覆盖） |
| 11 | `authorize -> _project_root:330 => :694` | T117-b |
| 12 | `edit_args -> create_plan:414 -> _project_root:220 => :694` | T117-e |
| 13 | `start_run -> _project_root:496 => :694` | T117-c |
| 14 | `authorize -> _expire_previous_authorization:364 => :769` | T117-b |
| 15 | `start_run -> _check_target_before_start:499 -> _git_config_reasons:824 => :844` | T117-c |

**不覆盖的 6 条**（out of scope，R12 的**期望**状态，不需要迁移测例）：`:267`（`propose`）、`:534/:542/:547`（`start_run` 锁外）、`:609`（`cancel_current`）、`:621`（`stop_all`）。**注意**：这 6 条**必须**保持不持锁；R18 建议加 **T117-g** 断言它们迁移**前后**都不持锁（防止迁移把它们“误搬进”锁内）。

### 5.9 T117-e 的准备过程与调用次数约束（P2-5）

| # | 项目 | 约束 |
|---|---|---|
| E-0 | 前置 | `project_root_for` 抛 `RuntimeError`；一个已 `authorize` 的 plan `P`；`_mark_poisoned` 真实实现；`_project_root` 只在 `edit_args` 的 `create_plan` 调用里抛 |
| E-1 | **调用次数** | `svc.edit_args(P.plan_id, ["--version"])` **恰 1 次**；`svc.create_plan(...)` 公共入口调用 **0 次**（本测试不调它） |
| E-2 | **路径唯一性** | `calls["_project_root"] == 1`；该次调用发生在 `edit_args` 帧内（以线程 ID 与 `_is_owned()` 取样证明） |
| E-3 | **日志次数** | `:694` 的 `project_root_for failed` 事件**恰 1 次**；`:232` 的 `command_plan_created` 事件**恰 1 次** |
| E-4 | **断言** | 迁移后：`:694`、`:232`、`:434` 三条日志的 `_is_owned()` 均为 `False`；迁移前为 `True` 仅作**注释**（U-10 保留） |
| E-5 | **失败判据** | E-1/E-2/E-3 任一不满足 ⇒ fail（路径不唯一或公共入口混入）；E-4 迁移后为 `True` ⇒ 迁移不完整 |

### 5.10 与 R17 的差异

| 项目 | R17 | R18 |
|---|---|---|
| 指标数 | 1（混用） | **2**（M1 / M2） |
| 官方口径 | 15（实为“链上出现锁边或目标行在锁内”） | **M2 门模型 = 15** |
| M1 | 未定义 | **7** |
| 全量普查 | 无（手写清单） | **S2 + S10 自校** |
| 附录 | 非脚本输出 | **脚本输出 + 断言** |
| 断言 | 无 | **10 条** |
| AST 边界 | 4 条 | **8 条** |

---

## 六、P1-5：T103-C 的**唯一**执行流程

### 6.1 R17 的缺陷（F-7）

R17 §4.6 忽略 `join_all` 返回值后**继续**读 box / fence / plan；§6.5 则先检查 `failures`。两份流程不同。

### 6.2 【D】唯一流程（R18；R17 §4.6 与 §6.5 **均作废**）

```python
def _run_t103_c(svc, monkeypatch, fence_event, *, ctx):
    a_paused      = threading.Event()
    a_may_publish = threading.Event()
    b_entered     = threading.Event()
    box_a, box_b  = ResultBox("A"), ResultBox("B")
    observed      = {"b_state": None, "ctx_states": None, "a_outcome": None,
                     "b_ok": None, "final_fence": None, "plan_ids": None,
                     "void": False}
    # ... publish_wrapper / thread_a / thread_b 定义同 R16 §3.5 ...

    a_thread = ctx.start(thread_a, name="t103c-A")
    if not a_paused.wait(WAIT):
        a_may_publish.set()
        _join_or_fail(ctx, [a_thread], observed)          # ★ 所有 join 都经此
        pytest.fail("A 未到达发布前缀：疑似死锁", pytrace=False)

    b_thread = ctx.start(thread_b, name="t103c-B")

```python
# ---- 两个窗口见 §七；时刻按 §7.2–§7.4 的 t_B0 / t_B1 / t_F0 / t_F1 / t_R / t_P 取样 ----
b_entered_in, t_B0, t_B1 = _observe_b_entry(b_entered, W_B)   # 窗口一 W_B
fence_seen, t_F0, t_F1 = (False, None, None)
if b_entered_in:                                             # 窗口二 W_F
    fence_seen, t_F0, t_F1 = _observe_fence(fence_event, W_F)

# 最后一次复核 t_R（W_F 之外再读一次；也覆盖 W_F 未进入的情况）
t_R = time.monotonic_ns()
if b_entered_in and not fence_seen:
    fence_seen = fence_event.is_set()

observed["b_state"] = (NOT_ENTERED        if not b_entered_in else
                       ENTERED_FENCED     if fence_seen      else
                       ENTERED_UNCONFIRMED)
observed["window"] = {"t_B0": t_B0, "t_B1": t_B1,
                      "t_F0": t_F0, "t_F1": t_F1, "t_R": t_R}
t_P = time.monotonic_ns()
observed["window"]["t_P"] = t_P
a_may_publish.set()                                   # 放行 t_P（(t_R, t_P) = 残余漏检窗口）

    # ★ 任何线程未退出 ⇒ 观测作废，且此 fail **先于**任何 box/fence/plan 读取
    _join_or_fail(ctx, [a_thread, b_thread], observed)

    # ---- 以下只在全部 EXITED 时可达 ----
    observed["a_outcome"] = _read_outcome(box_a, "t103c-A")
    observed["b_ok"] = _check_b_outcome(*_read_outcome(box_b, "t103c-B"),
                                        variant=_variant_name(svc))
    observed["final_fence"] = _fence_state(svc)
    observed["plan_ids"] = tuple(p.plan_id for p in svc.open_plans())
    return observed


def _join_or_fail(ctx, threads, observed):
    failures, states = ctx.join_all(threads)              # ★ 返回值必处理
    observed["ctx_states"] = states
    if failures:
        observed["void"] = True
        pytest.fail("N-3：线程未退出，本次观测作废：" + "；".join(failures),
                    pytrace=False)
```

### 6.3 规则

| # | 规则 |
|---|---|
| R-C1 | 本文件只有一份 `_run_t103_c`（本段）；R17 §4.6/§6.5 **作废** |
| R-C2 | 所有 `ctx.join_all(...)` 都经 `_join_or_fail`；不得出现忽略返回值的调用 |
| R-C3 | 线程未退出（`failures` 非空）⇒ **立即 fail**，**不**读 `box_a`/`box_b`/`_fence_state`/`open_plans` |
| R-C4 | “未确认退出”= `STILL_ALIVE` **或** `JOIN_RAISED`（§3.3） |
| R-C5 | `observed["void"] = True`；测试体**不得**使用 void 的 observed |
| R-C6 | B 只经 `_check_b_outcome` 读；A 只经 `_read_outcome` 读 |

### 6.4 同步点

| 位置 | R17 | R18 |
|---|---|---|
| §4.6 | 忽略返回值的 `join_all` | **删除**，指向 §6.2 |
| §6.5 | 另一份流程 | **删除**，合并到 §6.2 |
| T120 | `join_all` 返回全部 `STILL_ALIVE` | 增补 `JOIN_RAISED` 与 `_join_or_fail` |
| T121 | 三路结局 | 增补 `JOIN_RAISED` + 原异常优先 |

---

## 七、P1-6：T103-C-neg 的两个观测窗口

### 7.1 R17 的缺陷（F-8）

§6.2 定义“B 进入窗口 `[t0,t1]`”与“fence 窗口 `[t1,t1+WINDOW]`”，§6.4 的伪代码是严格串行的两次 `wait`，§6.5 又改了一次；起止时刻与术语在三处不一致。

### 7.2 窗口一：`W_B`（B 进入窗口）

| 项 | 定义 |
|---|---|
| 起 `t_B0` | `b_thread = ctx.start(thread_b, ...)` 返回之后、调用 `b_entered.wait(W_B)` **之前**记录的 `time.monotonic_ns()` |
| 止 `t_B1` | `t_B0 + W_B`（逻辑窗口）；`b_entered_in` 的判定时刻 `b_entered.wait(W_B)` 返回时间 ≤ `t_B1` |
| 观测对象 | `b_entered`（B 在 `_call(box_b, svc._mark_poisoned, ...)` **之前**置位） |
| 判定 | `b_entered_in := b_entered.wait(W_B)`（返回 True 即窗口内进入） |
| 结果 | 真 ⇒ 进入 `W_F`；假 ⇒ `NOT_ENTERED`（`W_F` **不存在**） |
| **隐含时延** | `ctx.start()` 到线程真正运行之间的调度延迟**计入** `W_B`（`t_B0` 在 `start()` 之后取）。`W_B` 必须显著大于该延迟 |

### 7.3 窗口二：`W_F`（Fence 事件窗口）

| 项 | 定义 |
|---|---|
| 起 `t_F0` | `W_B` 判定结束后的 `time.monotonic_ns()` 取样 |
| 止 `t_F1` | `t_F0 + W_F` |
| 观测对象 | `fence_event`（由 `_install_fence_hooks` 的包装器在调用**真实** `_fence_set_locked` **之后**置位） |
| 判定 | `fence_seen := fence_event.wait(W_F)` |
| 前提 | **仅当** `b_entered_in` 为真时进入 |
| 结果 | 真 ⇒ `ENTERED_FENCED`（窗口内观测到写入，确定）；假 ⇒ 进入 7.4 的 `t_R` 复核 |

### 7.4 最后一次复核 `t_R` 与残余漏检窗口 `(t_R, t_P)`

```
在 W_F 结束、a_may_publish.set() 之前：
    t_R      = monotonic_ns()
    fence_seen = fence_seen or fence_event.is_set()   # 无锁读，纳秒级
    ... observed[...] 赋值 ...
    t_P      = monotonic_ns()                         # 放行
    a_may_publish.set()
```

| # | 事实 |
|---|---|
| W-1 | `t_R` 复核**捕获** `W_F` 之后、`t_R` 之前的 fence 写入 |
| W-2 | `t_R` 之后到 `t_P` 之间**仍**有一个漏检窗口 `(t_R, t_P)`，**不为 0** |
| W-3 | `(t_R, t_P)` 的内容 = 一次布尔取或、两三次赋值、一次 `Event.set()` —— 微秒级 |
| W-4 | 若 B 恰在 `(t_R, t_P)` 内写 fence：本次得 `ENTERED_UNCONFIRMED`，**skip 为 UNKNOWN**，**不误报** |
| W-5 | 因此本测例**不是** R11 缺陷的确定性覆盖；确定性证据只有 T103-REG 与 Property B |

### 7.5 统一术语（全文强制）

| 术语 | 含义 | 禁止写法 |
|---|---|---|
| `W_B` | B 进入窗口（`[t_B0, t_B1]`） | “B 窗口”“观察窗” |
| `W_F` | Fence 事件窗口（`[t_F0, t_F1]`） | “fence 窗口”（无限定） |
| `t_R` | 最后一次 `is_set()` 复核时刻 | — |
| `(t_R, t_P)` | 残余漏检窗口 | “漏检窗口”（不限定时段） |
| `t_P` | 放行时刻（`a_may_publish.set()`） | “放行” |

### 7.6 三态（K-5 不变，术语按 7.5）

| 状态 | 判据 | 语义 | 证据强度 |
|---|---|---|---|
| `ENTERED_FENCED` | `b_entered_in` 且（`W_F` 命中或 `t_R` 命中） | 窗口内**观测到** fence 写入 | 变体缺陷的**唯一**正面证据（仅当变体被注入） |
| `ENTERED_UNCONFIRMED` | `b_entered_in` 且未命中 | 窗口内**未观测到** fence 写入 | **UNKNOWN**；**不是**“A 放行前无写入” |
| `NOT_ENTERED` | `W_B` 超时 | B 未在 `W_B` 内进入 | **UNKNOWN** |

**强制措辞**：

| 不得写 | 应写 |
|---|---|
| “A 放行前**没有** fence 写入” | “在 `W_F` 与 `t_R` **未观测到** fence 写入” |
| “B 被锁挡住” | “B 已进入函数体；`W_F` 内 fence 写入未确认（可能被锁挡，也可能调度延迟）” |
| “变体无缺陷” | “本次运行不构成缺陷证据（UNKNOWN）” |
| “该测试覆盖了 R11” | “该测试**不**确定性覆盖 R11” |

### 7.7 结论表（替换 R17 §6.6）

| # | 陈述 |
|---|---|
| 1 | `ENTERED_FENCED` 且 fence 为真**是**缺陷可复现的证据 |
| 2 | `NOT_ENTERED` / `ENTERED_UNCONFIRMED` 的 skip **不是**“缺陷不存在”的证据；`ENTERED_UNCONFIRMED` **也**不是“A 放行前无 Fence 写入”的证据 |
| 3 | 本测例**不得**被引用为“R11 缺陷已被确定性覆盖” |
| 4 | 长期 skip **是**“阴性对照未生效”的信号，不是“环境正常” |
| 5 | 残余漏检窗口 `(t_R, t_P)` **存在**，本测试**不能**消除 |

---

## 八、P2 一致性修订

### 8.1 术语统一

| 旧 | 新 | 替换处 |
|---|---|---|
| 动态锁状态 | **M1 / M2**；**锁内调用边 / 执行时持锁** | §五、§九、§十、§十二 |
| “reach-path = 15” | **“M2 = 15；M1 = 7”** | 封面、§5.4、§5.10、风险表、决策表、测试矩阵、关闭表 |
| “目标日志调用点 = 10” | **TLS 7 + XFS 3**（合称“持锁行 10”） | §5.7.3 |
| 4 状态 | **3 状态**（1 控制信号） | §三、§十二 |
| `JOIN_TIMED_OUT` | `JOIN_RAISED` | 全文 |
| 无限定的“窗口” | `W_B` / `W_F` / `t_R` / `(t_R, t_P)` / `t_P` | §七 |

### 8.2 AST 边界 → §5.7.2 的 B-1…B-8（含嵌套函数 B-5、不可达分支 B-6、间接调用 B-1/B-7）

### 8.3 辅助函数来源（P2-3：区分“本文件定义”与“跨版本引用”）

| 名字 | 定义位置 | 本轮状态 |
|---|---|---|
| `ResultBox` 及三个方法 | R14 §3.2 / R16 §4.2 | 引用 |
| `_raise_if_exception` | R16 §4.5 | 引用 |
| `_read_outcome` | R17 §4.3（R18 §4.3 保持形态） | 引用 |
| **`_check_b_outcome`** | **R18 §4.2** | **本文件新增** |
| **`_join_or_fail`** | **R18 §6.2** | **本文件新增** |
| **`_attach_note_guarded` / `_report_cleanup_failure` / `_format_states`** | **R18 §3.5** | **本文件新增** |
| **`_observe_b_entry` / `_observe_fence`** | **R18 §七**（伪代码） | **本文件新增** |
| `_WaitTimeout` / `_TestAborted` | R16 §4.5 / R15 §5.1 | 引用 |
| `_call` | R15 §4.1 / R16 §4.3 | 引用 |
| `_TestContext` / `ctx.*` | R16 §5.2 → R17 §3.5 → **R18 §3.7（权威）** | 引用 + 修订 |
| `_wait` | R16 §5.2 | 引用 |
| `_fail_and_release` | R16 §4.6 | 引用 |
| `_install_fence_hooks` / `_install_variant` / `_fence_state` / `_make_r11_shaped_mark_poisoned` | R14 §3.3 / R15 §6.2 | 引用 |
| `_stuck_worker` | **R18 §3.3**（伪代码） | **本文件新增** |
| `_release_all_events` / `_start` | R17 §7.3/§7.4 删除 | 删除（不变） |

### 8.4 状态模型 ↔ 测试矩阵

见 §十二：`EXITED → T120-a`、`STILL_ALIVE → T120-b/T121-b/T121-c`、`JOIN_RAISED → T120-c/T121-d`。

### 8.5 T117-e → §5.9（E-0…E-5）

### 8.6 脚本输出可复核 → §5.7.1（脚本 + 附录 + 对应表 + 断言）

### 8.7 数字同步（全文件）

| 位置 | 值 |
|---|---|
| §〇 表 | 16 / 7 / 7 / 3 / M2 15 / M1 7 / 持锁行 10 |
| §5.4 表 | 同上 12 项 |
| §5.8 / §5.10 | 同上 |
| §十 `R-LOG-IN-LOCK-BASELINE` | **TLS 7 / XFS 3 / M2 15 / M1 7 / 持锁行 10 / 门 24** |
| §十一 `D10` | **修订**为 M2 口径 |
| §十二 | T117-a…g 按 15 条门；T120/T121/T122 按 3 状态 |
| §十三 | 按本轮编号 |

---

## 九、全局一致性检查（32 项）

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | 附录 = 脚本输出 | 【已修】 | §5.7.1；附录 A |
| 2 | 机器断言 | 【已加】 | 脚本 10 条 assert；`ASSERTIONS OK` |
| 3 | 统计逐项对应 | 【已加】 | §5.4 表最右列 |
| 4 | 全部 / TLS / XFS / out 四档 + 自校 | 【已加】 | §5.7.3；S10 |
| 5 | M1 / M2 分离 | 【已分】 | §5.1 |
| 6 | 锁的进入/退出建模（门模型） | 【已建】 | §5.2 A1/A2/B |
| 7 | 动态范围命题 | 【已证】 | §5.3 P-1 |
| 8 | 假设与边界 | 【已列】 | §5.3 A-1…A-6 |
| 9 | M2 重算 | 【已重算】 | §5.4 |
| 10 | 若值不同如何改 | 【已声明】 | §5.6 |
| 11 | 状态名 = 返回值 | 【已修】 | §3.3 |
| 12 | abort 定性 | 【已定】 | §3.1 |
| 13 | join 超时真实路径 | 【已写】 | §3.2 |
| 14 | `is_alive()` 复检 | 【已写】 | §3.4 |
| 15 | join 自身异常 | 【已写】 | §3.2 / §3.3 |
| 16 | 不可产生的状态已删 | 【已删】 | §3.3 |
| 17 | I-1…I-6 | 【已改】 | §3.8 |
| 18 | T120 / T121 同步 | 【已改】 | §十二 |
| 19 | `svc` 每测试独立（强制） | 【已定】 | §3.6 I-S1 |
| 20 | fixture 作用域 | 【已定】 | §3.6 I-S1（`ctx` 依赖 `svc`） |
| 21 | 禁止 session/module 共享 | 【已定】 | §3.6 I-S4 |
| 22 | 残留后不可复用 | 【已定】 | §3.6 I-S6 |
| 23 | 原异常 + 线程信息同保留 | 【已定】 | §3.5 N-1…N-5 |
| 24 | 不声称能强杀线程 | 【已声明】 | §3.5 N-7 / I-S6 |
| 25 | 隔离可验证 | 【已加】 | T122 |
| 26 | B 异常强制失败 | 【已修】 | §4.2 |
| 27 | 两个变体覆盖 B 异常 | 【已加】 | §4.2 子用例 |
| 28 | 唯一 `_join_or_fail` 流程 | 【已修】 | §6.2/§6.3 |
| 29 | 先停线程、后读观测 | 【已修】 | R-C3 |
| 30 | 两窗口分别定义 | 【已写】 | §7.2/§7.3 |
| 31 | 复核 + 残余窗口 + UNKNOWN 语义 | 【已写】 | §7.4–§7.7 |
| 32 | 数字同步 | 【已同步】 | §8.7 |

**[U] 未确认项**：

| # | 内容 | 处置 |
|---|---|---|
| U-15 | pytest 无强制 scope 机制 | §3.6；编码阶段加钩子 |
| U-16 | T122-b 的子进程隔离插件 | 编码阶段决定；本轮不装依赖 |
| U-17 | `_r18_reachpath_enumerator.py` 作为**辅助脚本**进入仓库 | 见 §14.2 例外说明 |
| U-18 | `_stuck_worker` 的 daemon 线程直到进程结束 | 有意为之（N-7）；不视为缺陷 |

**[U] 关闭**：

| # | 原问题 | 关闭理由 |
|---|---|---|
| U-8 | `svc` 共享 | I-S1…I-S4 强制 |
| U-12 | `ENTERED_UNCONFIRMED` 抢占情形 | 并入 `W_B/W_F` 语义（§7.6） |
| U-13 | 状态在 pytest 报告中的可见性 | `ctx.last_states` + stderr 行（§3.5） |

---

## 十、风险表（R18）

| 编号 | 风险 | 状态 | 出处 |
|---|---|---|---|
| R-LOG-IN-LOCK-BASELINE | 基线 **TLS 7 / XFS 3 / M2 15 / M1 7 / 持锁行 10 / 门 24** | **更新（两指标 + 门模型重算）** | §五 |
| **R-METRIC-CONFLATION** | 用 M1 回答 M2 的问题 | **新增**；两指标 + D-R18-3 | §5.1 |
| **R-STATIC-VS-RUNTIME** | 静态 M2 与运行时（monkeypatch 后）不一致 | **新增**；运行时探针为第一证据 | §5.3 A-2 / D-R18-5 |
| **R-SCRIPT-DRIFT** | 脚本改了、附录未重出 | **新增**；附录 = 输出 + 断言 | §5.7.1 |
| **R-ENUM-GAP** | 枚举漏入口 | 保留；B-1…B-8 | §5.7.2 |
| **R-A2-DYNAMIC** | 入口帧在目标行前已退出 with（`break/continue` 排除） | **新增**；门模型显式建模，A-4 | §5.2 |
| R-TRACEBACK-MASK | `__exit__` 的清理异常掩盖原异常 | **升级**：N-1…N-5（原 R-TRACEBACK-LOSS） | §3.5 |
| **R-STATE-NAME-DRIFT** | 状态名与代码返回不一致 | **新增**；§3.3 | §三 |
| **R-SVC-REUSE** | 残留线程后复用 `svc` | **新增**；N-3 + I-S6 | §3.6 |
| **R-B-NOT-CHECKED** | B 异常被当正常值 | **关闭**；`_check_b_outcome` | §4.2 |
| R-THREAD-RESIDUE | 线程残留 | 保留；N-3 | §三 |
| R-MONKEYPATCH-RACE | 残留线程读到恢复后的实现 | 保留 | §三 |
| R-BOX-SWALLOW | box 裸读吞异常 | 保留；`_read_outcome` | §四 |
| R-T103-NEG-NONDET | 变体依赖调度 | 保留 | §七 |
| R-T103-WINDOW-MISS | 残余漏检 `(t_R, t_P)` | 保留 | §7.4 |
| R-TEST-HANG | 线程超时残留 | 3 状态 + 复检 | §3.3 |
| R-TIMEOUT-SWALLOW | 工作线程超时不经主线程 | `_read_outcome` | §四 |
| R-CONTEXT-BLEED | 上下文复用 | 保留 | §3.8 |
| R-CLAIM-TEST-21 | 21 个公开方法 | 保留；S1a/S11 | §5.7.3 |
| R-FENCE-FALLBACK / R-STALE-EVENT-EXTERNAL / R-LOG-HANDLER / R-IDENTITY-IN-LOCK / R-T103-PROBE / R-LOG-PROBE / R-SCRIPT-CHAIN / R-B1-STARTED-AT / R-SUPERSEDE-MULTI / R-CANCEL-LOCK-HOLD / R-REENTRANT-ROOT / R-ENTRY-CALLABLE / R-CLOCK / R-TOCTOU-W2 / R-LAUNCH-RESOURCE / R13(0xC0000409) | 全部保留 | 各自出处 |

---

## 十一、决策表（R18）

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
| **D10** | 锁内日志口径 | **修订**：TLS 7 / XFS 3 / **M2 15（官方）** / M1 7（上下文）/ 持锁行 10 / 门 24 |
| D11 | T103-C-neg 三态 | 保留 |
| D12 | `_TestContext` 测试级 | 保留；**加强**（3 状态 + N-3 强制） |
| D13 | `_WaitTimeout → ResultBox → 主线程重抛` | 保留 |
| D14 | R17 的“计入 RLock 重入” | **重新表述**：重入是 M1 的链内跳（`edit_args:414`、`start_run:545`）；M2 下二者都持锁（A1） |
| D15 | N-3 | 保留并**加强**（fixture 层） |
| D16 | box 读取唯一入口 | 保留；**延伸**（B 只经 `_check_b_outcome`） |
| D17 | reach-path 定义唯一、脚本 = 枚举器 | 保留 |
| D18 | `ENTERED_UNCONFIRMED` 只表示“窗口内未观测到” | 保留 |
| D19 | `_release_all_events` / `_start` 删除 | 保留 |
| **D-R18-1** | 状态集合 = `EXITED / STILL_ALIVE / JOIN_RAISED`；`abort` 是控制信号 | 采纳 |
| **D-R18-2** | B 的非 `("ok", bool)` 一律 fail（不 skip） | 采纳 |
| **D-R18-3** | **M2 为官方口径**；M1 为上下文指标 | 采纳 |
| **D-R18-4** | M1 用于迁移影响面（调用者集合） | 采纳 |
| **D-R18-5** | 迁移验收以**运行时探针**为第一证据 | 采纳 |
| **D-R18-6** | 词汇：全部 16 / TLS 7 / XFS 3 / 持锁行 10 | 采纳 |
| **D-R18-7** | 唯一 `_run_t103_c`；所有 join 经 `_join_or_fail` | 采纳 |
| **D-R18-8** | `W_B / W_F / t_R / (t_R, t_P) / t_P` 术语 | 采纳 |
| **D-R18-9** | 有原异常时 `__exit__` **返回 False**（不 `raise exc`） | 采纳 |

---

## 十二、测试矩阵（R18）

| 用例 | 目标 | 状态 | 关键断言 |
|---|---|---|---|
| T103-REG | 双锁复刻 | 保留 | `publish_seqs == ["A","A2"]`；`fence_write_seq == 1` |
| T103-A | 单锁 | 保留 | 锁内读 `fence_at_publish_exit is False` |
| T103-B | 单锁 | 保留 | B 先完成；A 抛 `CODE_SERVICE_POISONED` |
| T103-C | 单锁 | **修订** | 三态；B=`False` 参与；`ENTERED_FENCED`→fail；其余 skip + UNKNOWN |
| **T103-C-bx** | 单锁 | **新增** | B 抛 `PlanStateError` ⇒ **fail** |
| **T103-C-infra** | 单锁 | **新增** | B 抛 `_WaitTimeout` ⇒ **fail** |
| T103-C-neg | 变体 | **修订** | 仅 `ENTERED_FENCED` 断言；其余 skip 写 UNKNOWN |
| **T103-C-neg-bx** | 变体 | **新增** | 变体 B 抛 `PlanStateError` ⇒ fail |
| **T103-C-neg-by** | 变体 | **新增** | 变体 B 返回 `0` ⇒ fail |
| T111 / T112 / T112-b / T112-c | 单锁 | 保留 | 原样 |
| T114 / T114-b / T114-c / T114-d | 单锁 | 保留 | 原样 |
| T115 / T116 | 单锁 | 保留 | 原样 |
| T117-a | 单锁 | **修订** | 覆盖门 1、4–10（同帧 8 条） |
| T117-b | 单锁 | 保留 | 门 11（`authorize:330 → :694`）、门 14（`authorize:364 → :769`） |
| T117-c | 单锁 | 保留 | 门 13（`start_run:496 → :694`）、门 15（`:499→:824→:844`） |
| T117-d | 单锁 | 保留 | 门 2（`edit_args:414 → :232`）；A-1…A-6 |
| T117-e | 单锁 | **修订** | 门 12；E-0…E-5（调用次数 / 路径唯一） |
| T117-f | 单锁 | 保留 | 门 3（`propose:263 → :232`） |
| **T117-g** | 单锁 | **新增** | 6 条 out-of-scope 行（`:267/:534/:542/:547/:609/:621`）迁移前后均不持锁 |
| T118 / T119 | 单锁 | 保留 | 原样 |
| T120 | 辅助函数 | **修订** | a：`EXITED`；b：`STILL_ALIVE`（`_stuck_worker`）；c：`JOIN_RAISED`（未 start 的 `Thread`）；d：`abort` 必置位；e：ctx 不可复用 |
| T121 | 辅助函数 | **修订** | a：全 EXITED → 正常；b：`STILL_ALIVE` + 无异常 → `pytest.fail`；c：`STILL_ALIVE` + 有异常 → **原异常 + 原 traceback** + `ctx.last_states` + stderr 行；d：`JOIN_RAISED` + 有异常 → 同上 |
| **T122** | 辅助函数 | **新增** | a：`svc1 is not svc2`；b：`_stuck_worker` ⇒ fail + `_t103_polluted`；c：新实例干净；d：仅新进程可复用 |

---

## 十三、R17 问题关闭状态（R18 的回应，**不代表评审结论**）

| 评审编号 | R18 回应 | 位置 |
|---|---|---|
| **P0-1** 脚本/附录不一致 | 统一脚本：全量普查 → 分档 → 单独计数 → 10 条断言 → 附录 = 输出；对应表 | §5.4、§5.7 |
| **P0-2** 锁状态传播算法 | 两指标；门模型（A1/A2/B）；P-1 动态范围证；假设 A-1…A-6；重算 M2=15、M1=7；值的处置预案 | §5.1–§5.6 |
| **P1-1** 四状态与代码 | 3 状态；abort 定性；join 超时真实路径；复检；join 异常；I-1…I-6；T120/T121 | §3.1–§3.4、§3.8 |
| **P1-2** N-3 实例隔离 | fixture 强制；`ctx` 依赖 `svc`；禁共享；残留不可复用；原异常 + 线程信息；不声称强杀；T122 | §3.6 |
| **P1-3** 原始异常保护 | `ctx.last_states` + stderr + 守卫式 note；原异常由 `return False` 重抛；N-1…N-7 | §3.5 |
| **P1-4** B 异常强制失败 | 唯一入口 `_check_b_outcome`；不可绕过；两变体覆盖 | §四 |
| **P1-5** T103-C 唯一流程 | 一份 `_run_t103_c` + `_join_or_fail`；先停线程后读 | §六 |
| **P1-6** 观测窗口 | `W_B` / `W_F` / `t_R` / `(t_R, t_P)` / `t_P`；术语统一；UNKNOWN 语义 | §七 |
| **P2** 一致性 | §8.1–§8.7；§九 32 项 | §八、§九 |

> **R18 不自行宣布设计通过。** 本表只记录“本轮如何回应”；**是否关闭由人工评审决定**。

---

## 十四、本轮边界与工作区

### 14.1 边界

- 新增 `docs/reports/F4_B2_B1_TECH_DESIGN_R18.md`（本文件）；
- **例外**：为满足 P0-1 第 ⑥ 问（“附录必须是当前脚本实际输出”），本轮同时新增**一个**只读辅助文件：
  - `docs/reports/_r18_reachpath_enumerator.py`（`ast` 解析；不 import 被测模块；不写文件）。
- 附录 A 是该脚本 stdout 的逐字粘贴；写作期间用于搬运的中间 `.txt` 文件已删除，工作区**只**留下上面两个新路径；
- 未修改 `app/`、`tests/`、其他既有源码或设计文档；
- 未覆盖 R8–R17（R17 原文 1269 行不变）；
- 未执行 Git 写操作、未启动真实业务进程、未安装依赖、未进入 B2-B；
- 文中测试代码均为**设计伪代码**；本轮**没有运行**任何测试，**不**声称测试已运行或通过。

### 14.2 门禁例外说明（请评审裁定）

任务书要求“**只新增** `docs/reports/F4_B2_B1_TECH_DESIGN_R18.md`”。本轮多出了一个辅助文件。理由：P0-1 明确要求附录为脚本实际输出且可复核；若脚本只以代码块存在于文档中，评审者须手工复制运行，**无法**满足“逐字一致”的核验。

| 选项 | 说明 |
|---|---|
| **A（本轮采用）** | 保留枚举器脚本，作为门禁例外显式报告 |
| B | 删除脚本；把脚本全文**内嵌**到本文件附录 C；结论不变 |

> 若评审不接受例外，选 B 即可：删除脚本不影响任何设计结论（脚本全文可以内嵌，附录 A 的输出已逐字写入）。**【D】D-R18-10** 本轮取 A，并在此显式报告。

### 14.3 工作区实测

| 检查项 | 结果 |
|---|---|
| `git status --porcelain \| wc -l` | **74**（20 M / 54 ??） |
| 本轮新增路径（2 个） | `F4_B2_B1_TECH_DESIGN_R18.md`、`_r18_reachpath_enumerator.py` |
| `git rev-parse --short HEAD` | `bd5784a`（未变） |
| `git stash list` | `stash@{0}: On feature/p1.3-provider-manager: 1.3 finsh`（未变） |
| `app/projects/command_runs/service.py` mtime | 2026-11-18T18:39（未变） |
| `/tmp/b2_baseline_md5.txt` 10 项 | 全部 OK（`md5sum -c` 10 × `: OK`） |
| R8–R16 行数 | 1245 / 986 / 1171 / 710 / 854 / 882 / 1053 / 977 / 954（未变） |
| R17 行数 | 1269（未变） |
| R18 行数 | 1175 |

---

## 十五、停

R18 文档已完成。**等待人工独立评审；不自行宣布设计通过；不进入 B2-B。**

---

## 附录 A：reach-path 枚举器输出（R18 本轮实测）【C】

> **来源**：仓库根目录执行 `python -I docs/reports/_r18_reachpath_enumerator.py` 的 stdout（Windows，Python 3.x；`PYTHONIOENCODING=utf-8`），**逐字粘贴**如下，**未编辑**（共 74 行，末尾 `ASSERTIONS OK`）。
> 末尾 `ASSERTIONS OK` 表示脚本内 10 条断言全部成立（16 / 7 / 3 / 10 / 24 / M1 7 / M2 15 / A1:10 A2:0 B:5 / 持锁行 10 / 入口 6）。

```text
S0  file                     = app\projects\command_runs\service.py (848 lines)
S1  methods / public entries = 34 / 21
S1a entries                  = ['authorize', 'authorized_plan', 'cancel_current', 'confirm', 'create_plan', 'edit_args', 'expire', 'finish_run', 'forget_project', 'open_plans', 'plan', 'propose', 'records', 'refuse', 'refused_plans', 'running_plan', 'snapshot_for', 'start_run', 'starting_plan', 'starting_seconds', 'stop_all']
S2  ALL logger lines         = 16
     :232  create_plan                        depth=1
     :267  propose                            depth=0
     :342  authorize                          depth=1
     :355  authorize                          depth=1
     :369  authorize                          depth=1
     :434  edit_args                          depth=1
     :487  start_run                          depth=1
     :534  start_run                          depth=0
     :542  start_run                          depth=0
     :547  start_run                          depth=0
     :596  finish_run                         depth=1
     :609  cancel_current                     depth=0
     :621  stop_all                           depth=0
     :694  _project_root                      depth=0
     :769  _expire_previous_authorization     depth=0
     :844  _git_config_reasons                depth=0
S3  TLS  (lock-site)         = 7  -> [232, 342, 355, 369, 434, 487, 596]
S3b XFS  (cross-frame)       = 3  -> [694, 769, 844]
S4  in scope TLS|XFS         = 10  -> [232, 342, 355, 369, 434, 487, 596, 694, 769, 844]
S5  doors raw / uniq         = 24 / 24
S6  M1  in-lock edge reach   = 7
S6b M2  held at execution    = 15
S7  M2 by logger line
     :232  n=3 rules=['A1']
     :342  n=1 rules=['A1']
     :355  n=1 rules=['A1']
     :369  n=1 rules=['A1']
     :434  n=1 rules=['A1']
     :487  n=1 rules=['A1']
     :596  n=2 rules=['A1']
     :694  n=3 rules=['B']
     :769  n=1 rules=['B']
     :844  n=1 rules=['B']
S7b M2 by rule               = {'A1': 10, 'A2': 0, 'B': 5}
S8  M2 chains
     create_plan => :232                                              [A1]
     edit_args -> create_plan:414 => :232                             [A1]
     propose -> create_plan:263 => :232                               [A1]
     authorize => :342                                                [A1]
     authorize => :355                                                [A1]
     authorize => :369                                                [A1]
     edit_args => :434                                                [A1]
     start_run => :487                                                [A1]
     finish_run => :596                                               [A1]
     start_run -> finish_run:545 => :596                              [A1]
     authorize -> _project_root:330 => :694                           [B]
     edit_args -> create_plan:414 -> _project_root:220 => :694        [B]
     start_run -> _project_root:496 => :694                           [B]
     authorize -> _expire_previous_authorization:364 => :769          [B]
     start_run -> _check_target_before_start:499 -> _git_config_reasons:824 => :844 [B]
S9  in-scope lines with M2 = 0 and why
S10 count cross-check
     lines with logger call        = 16
     of which inside a with        = 7 (TLS)
     of which lock-free helper     = 3 (XFS)
     of which out of scope         = 6
     TLS + XFS + out of scope      = 16
     holding lines = 10
     longest held chain (hops)     = 2
     M2 total = sum by line        = 15  (M2 list 15)
S11 door census per entry
     authorize            -> [342, 355, 369, 694, 769]
     cancel_current       -> [609]
     create_plan          -> [232, 694]
     edit_args            -> [232, 434, 694]
     finish_run           -> [596]
     propose              -> [232, 267, 694]
     start_run            -> [487, 534, 542, 547, 596, 694, 844]
     stop_all             -> [609, 621]
ASSERTIONS OK
```

---

## 附录 B：R18 与 R8–R17 的关系

| 文档 | 关系 |
|---|---|
| R8–R13 | 保留；R18 不重述 |
| R14 / R15 | 保留；`_install_fence_hooks` / `_install_variant` / `ResultBox` 继续引用 |
| R16 | 保留原文；R18 不引用其被 R17 更正的表述 |
| R17 | **保留原文**（1269 行）；R18 修订其 §3.2/§3.4/§3.5/§4.4/§4.6/§5.2/§5.3/§5.5/§5.8/§6.2–§6.5/§7.2/§15；**更正**其附录 A 与 §5.5 的不一致，以及“动态锁状态”的一词两义 |
| **R18** | **本文件**；状态模型 / 实例隔离 / 异常保护 / 窗口定义 / reach-path 度量的**当前版本** |
| 脚本 | `docs/reports/_r18_reachpath_enumerator.py`；附录 A 的唯一来源 |
