# F4-B2-B1 技术设计 R14：锁与身份验证架构优化（R13 独立评审定点修订）

> 状态：**设计草案，等待人工独立评审。** 本轮不写任何源码、不写任何测试文件、不动 R8–R13。
> 修订对象：`docs/reports/F4_B2_B1_TECH_DESIGN_R13.md`
> 基线：分支 `feature/p1.3-provider-manager`，HEAD `bd5784a`；`app/projects/command_runs/service.py` 848 行，只读核对。

---

## 〇、R13 → R14 修改点对照表

| # | R13 的问题（独立评审指出） | R14 的处理 | 位置 |
|---|---|---|---|
| 1 | **P0-1**：T103-C-neg 的 `broken_mark_poisoned()` 先 `with self._lock: st = self._state` 再出锁写 F —— B 仍然被 A 持有的服务锁挡住，阴性对照永远等不到“缺陷被触发”，测例失去意义 | 阴性变体**完全不触碰 `self._lock`**（它是替换 `_mark_poisoned`，语义上“fence 写入不需要服务锁”——这正是 R11 的缺陷形状）。给出完整 7 步交错、逐项 Event 契约、两侧同一时序/同一断言的实现 | §二 |
| 2 | **P1-1**：T103-REG 只有时序表，没有可执行伪代码；Event 由谁创建/谁 set/谁 wait、超时如何处理均未写明 | 给出**完整可执行测试伪代码**：9 个步骤、每条路径的 Event 契约表、所有 `wait(timeout)` 返回值断言、所有 `join(timeout)` + `is_alive()` 检查、超时一律 `pytest.fail`；无 `sleep()` | §三 |
| 3 | **P1-2**：`_release_if_owner()` 返回契约冲突 —— §4.7/§9.1 说返回 `(ok, reason)`，§5.2 却写 `elif not released:`，`(False, reason)` 为真值，幂等分支永不触发 | **统一为 `bool`**（与 R10 §4.1、R12 §4/§5 调用形状一致，改动最小）。四个使用点 §4.7、§5.2、§5.3、§9.1 全部同步；`_release_quietly` 用 4 类状态判定（正常/幂等/抛异常/fence 导致失败），日志调用不得掩盖原异常；T114/T114-b、§12 关闭表同步 | §五 |
| 4 | **P1-3**：§4.1 列了 10 个行号却写“8 处”；§4.7、§8.6、§9、§11、§13 沿用错误计数 | 以**调用点**为准重新核对：**10 个锁内日志调用点，分布在 8 个函数**（`authorize` 有 3 个调用点）。给出逐点表、调用路径表、AST 核对证据；`propose:267` 是锁外，明确排除；B2-B 迁移清单 = 10 项，不遗漏 | §四 |
| 5 | **P1-4**：T103-A 要求“A 返回时 `F=False`”，但 A 释放锁之后、调用方观察到返回值之前，B 可能已写 fence —— 该断言依赖线程调度 | 改为**发布时刻断言**：在 `_publish` 包装器里于赋值前后各打 `a_publishing` / `a_published` 两个 Event（都在锁内），断言 `a_published` 置位时 `b_fenced` **未**置位；删除“返回时 `F=False`”这条依赖调度的断言。合法的 A 先 / B 后不算失败 | §三.3 |
| 6 | **P1-5**：T112 只有 `_FailingSetAttr` 草稿，缺“一次性开关、`name == "_state"` 精确拦截、注入后如何调用原始 `__setattr__`、`calls` 记录与断言、monkeypatch 自动复原”完整伪代码 | 完整伪代码：先取 `orig_setattr = type(svc).__setattr__`，`failing_setattr` 一次性开关 + `calls.append` + 按需调用原始实现；用 `monkeypatch.setattr(type(svc), "__setattr__", failing_setattr)`，fixture 自动复原；断言清单完整；明确不回退到“外部包装器提前抛”的旧方案 | §六 |
| 7 | 计数一致性 | §4.7 / §8.6 / §9 / §11 / §13 / §10 测试矩阵全部同步为“10 个调用点 / 8 个函数”，并在每处标注本 R14 的 §四 | §四、§八、§九、§十、§十三 |

---

## 一、保留项（R12 / R13 已关闭，R14 原样保留）

以下 19 项在本轮**不得改动**；任何与之冲突的新事实必须登记为新风险/新决策，不得静默修改已关闭的设计。

| # | 保留项 | 出处 |
|---|---|---|
| 1 | 单锁 fence 架构：`self._lock` 是唯一锁 | R12 §3 |
| 2 | 删除 `_fence.lock`（第二把锁不存在） | R12 §3.1 |
| 3 | `poison_fence` 只在 `self._lock` 内读写 | R12 §3.1、§4.2 |
| 4 | `_gate_locked()` 与 `_publish()` 在同一临界区 | R12 §3.2 |
| 5 | `_fence_set_locked()` 是纯状态写，返回原因字符串，无日志/无 I/O | R12 §3.4、R13 §4.4 |
| 6 | `_mark_poisoned()`：锁内做状态处置，锁外做日志 | R13 §4.5 |
| 7 | `_safe_log()` 捕获 handler 异常（含 `BaseException`） | R13 §5.1 |
| 8 | `_release_quietly()` 不掩盖原异常、永不 raise 的目标 | R13 §5.2 |
| 9 | `_launch_and_settle()` 的 finally 只做 `raw = handle = event = photo = None` | R13 §6.2 |
| 10 | 三层引用区分：函数局部引用 / 实际回收 / 外部持有者 | R13 §6.3 |
| 11 | T112 的“真正进入受保护赋值路径”目标 | R13 §7.2 |
| 12 | Properties A/B/D 的 P0′ 前提（正常锁路径） | R13 §8.1 |
| 13 | `_fence_set_unlocked_fallback` **不满足** A/B，只是停止意图记录 | R13 §8.5 |
| 14 | 删除 `_serviced` | R13 §8.5 |
| 15 | 21 个 Txn 种类、RunningClaim、START/AUTH 预留与 token 归属 | R7/R8 |
| 16 | T84-A/B 分层、T96 错误码、edit/supersedes 规则 | R7/R8 |
| 17 | Event 生命周期与 cancel/finish 方案 A | R11/R12 |
| 18 | B/C 异常处置 | R10/R12 |
| 19 | 既有风险表与决策 D1/D3/D4/D5/D6 | R10–R13 |

---

## 二、P0-1：T103-C-neg 阴性对照重做

### 2.1 R13 的做法为什么无效

R13 §3.6 的阴性变体：

```python
def broken_mark_poisoned(self, reason):
    with self._lock:          # ← 问题在这里
        st = self._state
    self._fence.poison_fence = True   # 锁外写 F
    return False
```

T103-C 的时序是：A 在 `_publish` 的包装前缀暂停、**持着 `self._lock`**。B（变体）进入 `with self._lock:` 后**永远拿不到锁**，直到 A 被测试恢复并返回。于是：

- `b_done`（B 完成标志）**不可能在 A 发布前置位**；
- 阴性对照**与正确实现表现相同** —— 它测不出任何东西；
- 更糟的是，这个变体把“R11 缺陷”错误地建模成了**“B 需要服务锁”**，而 R11 缺陷的本质恰恰是 **fence 的写入不需要、也没有使用 `self._lock`**（R11 亲自持 `self._lock` 做 fence 写，见 R12 §2.1 对 R11 §3.4/§8.3 的引证）。用“先取同一把锁再退出锁写 F”去模拟它，是**结构上不可能复现的正确性问题**。

> 评审给出的红线（逐字保留作为本设计的约束）：**不得再次使用“B 先获取同一把服务锁，然后退出锁再写 Fence”的方式模拟 R11 缺陷。**

### 2.2 阴性变体的正确形状

阴性变体必须是：**`_mark_poisoned` 的替换实现，只写 `self._fence.poison_fence = True`（外加测试用的通知），全程不出现 `self._lock`。** 它不是“在正确实现外面套一层”，而是把 R11 的 fence 写入**原样**搬回测试里。

```python
def _r11_shaped_mark_poisoned(self, reason):
    """T103-C 阴性对照：R11 缺陷形状的最小复现。

    与 R11 §3.4 / §8.3 一致之处（这是唯一被复刻的缺陷面）：
      * fence 写入（poison_fence = True）与 poison 发布失败之间没有任何同步；
      * fence 写入**不获取** self._lock；
      * 写入发生在“poison 发布失败之后、任何写者再次检查 fence 之前”的窗口里。

    与 R11 不同之处（测试夹具必须做的简化，见 §2.6）：
      * 不执行真实的 poison Txn 发布（那需要完整 ServiceState）；
      * 以 b_fence_written.set() 代替 R11 中随后的日志输出，仅用于让测试观测写入时刻。
    """
    # R11 形状：poison 发布已失败（这一步在 T103-C 里由测试直接跳过）
    self._fence.poison_fence = True        # ← 唯一的写入；不触碰 self._lock
    b_fence_written.set()                  # ← 测试观测点；不改状态、不加锁
    return False
```

**约束检查（逐条对照评审要求）**：

| 要求 | 满足方式 |
|---|---|
| B 不等待 A 的服务锁 | 变体体内**没有** `with self._lock`、没有 `self._lock.acquire()`、没有任何经 `_fence_set_locked` / `_apply` / `_publish` 的路径（那些都要求持锁）；`self._fence.poison_fence = True` 是纯属性赋值 |
| B 能完成 fence 写 | 纯属性赋值不需要锁，A 持锁不构成阻塞 |
| B 写完后能确认写入 | `b_fence_written` Event + 测试侧 `svc._fence_state()`（测试专用只读探针，见 §2.4） |
| 与正确实现用**同一时序、同一断言** | 见 §2.5：`_run_t103_c(service, hooks)` 是唯一测试体，两种实现都跑它，断言完全相同 |
| 不得断言造假 | §2.5 的断言集在正确实现上自然为绿、在变体上自然为红；没有任何 `if variant: assert ...` 分支 |

### 2.3 交错构造（7 步，Event/Barrier 驱动，无 `sleep()`）

被测对象：`CommandRunService` 实例 `svc`（正确实现），或注入了 `_r11_shaped_mark_poisoned` 的同一实例（阴性对照）。

暂停点采用 D6 已采纳的方案：**`_publish` 包装器**。测试用 `monkeypatch` 在实例上把 `_publish` 换成包装器，包装器在调用原实现前后触发钩子。

```python
def _install_publish_hooks(svc, monkeypatch, hooks):
    """D6：`_publish` 包装器 —— 暂停点在 _publish 内部、持锁区间里。"""
    original = svc._publish

    def wrapped(new):
        hooks.on_publish_enter(new)        # A 已持锁、已通过 _gate_locked、尚未赋值
        original(new)                      # 受保护的赋值
        hooks.on_publish_exit(new)         # 赋值已完成、仍持锁

    monkeypatch.setattr(svc, "_publish", wrapped)
```

| 时刻 | 线程 A（`create_plan` → `_apply` → `_publish`） | 线程 B（`_mark_poisoned`） | 同步原语与判定 |
|---|---|---|---|
| ① | `create_plan(req)`：`_apply(create)` → `_gate_locked()` 读到 `F=False` | — | — |
| ② | `_publish` 包装器 `on_publish_enter`：**记录 `a_read_false = (svc._fence.poison_fence is False)`**（此时持锁，读到的是真实值）；`a_paused.set()`；`a_may_publish.wait(5)` → 必须为 True | — | `a_paused`(Event) 由 A 置、主线程等；`a_may_publish`(Event) 由主线程置、A 等 |
| ③ | （暂停，**仍持 `self._lock`**，尚未发布） | 主线程在 `a_paused` 之后启动 B：`svc._mark_poisoned("t103c")` | 主线程 `a_paused.wait(5)` 为 True 后才 `b_thread.start()` —— **顺序由 Event 保证，不靠线程调度** |
| ④ | — | 正确实现：卡在 `with self._lock`（A 持锁）。<br>阴性变体：**直接执行** `self._fence.poison_fence = True`，`b_fence_written.set()`，返回 False | `b_fence_written.wait(B_WINDOW)`，`B_WINDOW = 2.0`：**这一步的结果就是被测信号**，不是超时失败 |
| ⑤ | 主线程：`b_observed_fence = b_fence_written.wait(2.0)`；随后 `a_may_publish.set()` 让 A 继续 | — | 主线程显式控制，两侧一致 |
| ⑥ | A 从 `on_publish_enter` 返回：`original(new)` 执行 `self._state = new`；`on_publish_exit` 记录 **`a_publish_seq = next_seq()`** 与 **`fence_at_publish_exit = svc._fence.poison_fence`**（均持锁读） | 正确实现：仍在等锁；变体：已返回 | A 随后释放锁 |
| ⑦ | A 返回 plan（或抛 `command_service_poisoned`，见 §2.5 判定） | 正确实现：拿到锁 → poison 发布成功 → 返回 True；变体：早已返回 False | `join(5)` 两侧，`is_alive()` 必须为 False |

**观测点全部在锁内或 Event 上**：`a_read_false`、`fence_at_publish_exit` 由 A 持锁读取；`b_observed_fence` 由主线程在 `b_fence_written` 上观测。没有任何断言依赖“线程某时刻恰好在哪里”。

### 2.4 测试专用只读探针

为了让断言读到的 `F` 与其他状态**同源同锁**，测试允许在实例上临时挂一个只读探针（不改设计、不改生产类）：

```python
def _fence_state(svc):
    """测试专用：在锁内读 fence —— 与生产读路径同一把锁。"""
    with svc._lock:
        return svc._fence.poison_fence
```

该探针只在测试内定义；它不写任何状态。`_fence.poison_fence` 在 R12 设计中是普通布尔字段（§3.1），测试读它不构成对封装的破坏；B2-B 实现时若把 `_fence` 改成属性访问器，此探针需同步调整（登记为编码期注意项，见 §十二 R-T103-PROBE）。

### 2.5 同一测试体、同一断言（两侧无分支）

```python
def _run_t103_c(svc, monkeypatch):
    """T103-C 与 T103-C-neg 的唯一测试体，返回观测结果。"""
    a_paused = threading.Event()
    a_may_publish = threading.Event()
    b_fence_written = threading.Event()
    seq = itertools.count(1)
    observed = {"a_read_false": None, "a_publish_seq": None,
                "fence_at_publish_exit": None, "b_returned": None,
                "b_observed_fence_before_release": False}

    class Hooks:
        def on_publish_enter(self, new):
            if getattr(self, "_a_done", False):
                return                      # 只有 A 这一轮暂停
            self._a_done = True
            observed["a_read_false"] = (svc._fence.poison_fence is False)
            a_paused.set()
            assert a_may_publish.wait(5), "A 未被放行：疑似死锁"

        def on_publish_exit(self, new):
            observed["a_publish_seq"] = next(seq)
            observed["fence_at_publish_exit"] = svc._fence.poison_fence

    _install_publish_hooks(svc, monkeypatch, Hooks())
    req = _make_request(svc.project_id)

    a_thread = threading.Thread(target=lambda: captured_a.set_result(_call(svc.create_plan, req)),
                                name="t103c-A", daemon=True)
    a_thread.start()
    assert a_paused.wait(5), "A 未到达发布前缀：疑似死锁"

    b_thread = threading.Thread(target=lambda: captured_b.set_result(_call(svc._mark_poisoned, "t103c")),
                                name="t103c-B", daemon=True)
    b_thread.start()

    observed["b_observed_fence_before_release"] = b_fence_written.wait(2.0)
    a_may_publish.set()
    a_thread.join(5)
    b_thread.join(5)
    assert not a_thread.is_alive(), "A 未退出：疑似死锁"
    assert not b_thread.is_alive(), "B 未退出：疑似死锁"

    observed["a_outcome"] = captured_a.result_or_exception()
    observed["b_returned"] = captured_b.result_or_exception()
    observed["final_fence"] = _fence_state(svc)
    observed["plans"] = tuple(p.plan_id for p in svc.open_plans())
    observed["a_plan_id"] = req_plan_id_of(captured_a)
    return observed
```

**唯一的差异**是 `svc` 上是否注入了 `_r11_shaped_mark_poisoned`；**测试体、钩子、Event、超时、断言完全相同**。

断言分两组：

**组 1 —— 前提断言（两侧都必须成立，否则测试本身有问题）**

```python
assert observed["a_read_false"] is True,         "A 进入发布时 F 必须为 False"
assert observed["a_publish_seq"] is not None,    "A 必须真正执行了受保护赋值"
```

**组 2 —— 性质断言（正确实现绿、阴性对照红）**

| # | 断言 | 正确实现 | 阴性对照 |
|---|---|---|---|
| N-1 | `observed["b_observed_fence_before_release"] is False` | ✅（B 卡在 `self._lock`，`b_fence_written` 在 2s 内不置位） | ❌（变体不等锁，立即置位） |
| N-2 | `observed["fence_at_publish_exit"] is False` | ✅（A 赋值时 F 仍 False） | ❌（A 赋值时 F 已 True —— **“F=True 早于普通发布”被直接观测到**） |
| N-3 | `observed["a_outcome"]` 是 `CommandPlan`，且 `plan_id in observed["plans"]` | ✅ | 若 A 被拒则此项为 ❌（见下） |
| N-4 | `observed["b_returned"] is True`（正确实现） / `is False`（变体） | 不参与；见注 | 不参与 |
| N-5 | `observed["final_fence"] is True` | ✅（B 随后拿到锁完成的 poison 发布置位 F） | ✅（变体直接置位） |

**N-1 与 N-2 是判定“缺陷是否被追上”的断言**；N-3/N-5 是收尾一致性断言。测试的通过条件是“N-1 且 N-2 成立”，失败即报出**具体违背了哪一条性质**，而不是笼统的 `assert b_done.is_set() is False`。

> **为什么这样能区分两种实现，而 R13 不能**：R13 的 `b_done` 只在 B **完整返回**后置位；而变体卡在锁上时 B 永远不返回，于是 `b_done` 恒为 False —— 看起来“通过”，实则什么都没测。R14 把观测点移到 **fence 写入这一刻**（`b_fence_written`）和 **A 赋值这一刻的 fence 值**（`fence_at_publish_exit`），二者都不依赖 B 是否返回，因此正确实现的“B 写不进去”会被观测到，变体的“B 写进去了”同样会被观测到。

### 2.6 关于 N-3 在变体上的行为（诚实说明，不是钻空子）

在阴性对照中，A 在 `on_publish_enter` 之后才恢复；如果变体已经写了 F，A 的 `_gate_locked()` **已经在步骤 ① 完成**（读到 False），所以 A **仍会发布**——这正是 R11 的缺陷：**检查与发布之间被 fence 设置插进来了**。因此：

- 变体上 N-3（A 发布成功且 `plan_id` 在 `plans` 中）**会通过**；
- 变体上 N-2（`fence_at_publish_exit is False`）**会失败**，这正是我们想抓的红；
- 若某个实现把 fence 检查放在 `_publish` 之内（不是本设计），N-3 会失败、A 抛 `command_service_poisoned` —— 这同样是可接受的“变红”，且 R14 明确：**不把“A 被拒”当作 T103-C 的通过条件**，只把它当作“该实现与 R12 架构不同”的提示。测试报告需同时打印 `a_outcome` 与两条性质断言的结果，便于人工判断。

### 2.7 边界说明（必须随实现一起写入测试 docstring）

1. 变体复刻的是 **R11 的 fence 写入形状**，不是 R11 的完整 `_mark_poisoned`（后者含 poison Txn 发布、`_apply` 失败路径等，需要完整 `ServiceState`/Txn 体系）。
2. “正确实现上变绿”只证明**本设计在可构造的交错上不可被打穿**；不可构造性的完整证明由 R12 §5 性质 B 承担（两者互补，见 R13 §3.5 的同一结论）。
3. 阴性对照的效力是“证明本测例能抓到该缺陷**形状**”，不是“证明 R13 的实现曾经出过线上错误”。
4. 该测例属于主测试集（因为它测的是生产实现），但阴性对照那一半标记 `@pytest.mark.defect_replica`，与 T103-REG 一起评审。

---

## 三、P1-1 / P1-4：T103-REG 完整伪代码与 T103-A 时刻断言

### 3.1 共同约定：Event 契约（全部测例适用）

| 约定 | 内容 |
|---|---|
| E-1 | 每个 Event 在**测试函数体内**创建（不在夹具、不在类属性），名称一律 `x_event`；grep 可枚举 |
| E-2 | 每个 Event 只由**一个**线程 `set()`（契约表逐项写明）；生产实现不 `set()` 任何测试 Event |
| E-3 | 每个 `wait()` 必须带超时；**返回值必须断言为 True**，否则 `pytest.fail("<event> 未在 <t>s 内被置位：疑似死锁或前提不成立")` |
| E-4 | 每个 `join()` 必须带超时，随后 `assert not thread.is_alive()` |
| E-5 | **不得使用 `time.sleep()`**（含 `sleep(0)`）；需要“让出”时用 Event 往返 |
| E-6 | 超时值统一用模块级常量 `WAIT = 5.0`（长）/ `WINDOW = 2.0`（观测窗口）；不得散落魔数 |
| E-7 | 线程一律 `daemon=True` + `name=`，便于失败时 `threading.enumerate()` 诊断 |
| E-8 | 线程体捕获异常：`lambda: box.set_result(_call(...))`，`_call` 把返回值或异常装进 `ResultBox`，测试末尾统一取出，避免线程内异常被吞 |
| E-9 | 超时**永远让测试失败**，绝不“继续执行并掩盖”；失败信息必须包含当前 `F`、`plans` 数、线程存活列表 |

### 3.2 测试工具（先定义，测试体只调用）

```python
WAIT = 5.0            # 正常等待：超时 = 测试失败
WINDOW = 2.0          # 观测窗口：超时 = "未发生"（合法结果，由断言判定）


class ResultBox:
    """装线程结果或异常；测试末尾统一取出。"""
    def __init__(self):
        self._v = None
        self._e = None
        self._done = threading.Event()

    def set_result(self, value):
        self._v = value
        self._done.set()

    def set_exception(self, error):
        self._e = error
        self._done.set()

    def result_or_exception(self):
        assert self._done.wait(WAIT), "线程未在时限内完成：疑似死锁"
        if self._e is not None:
            return self._e
        return self._v


def _call(fn, *args, **kwargs):
    """线程体：把返回值/异常装进 box，绝不吞掉。"""
    try:
        box.set_result(fn(*args, **kwargs))
    except BaseException as error:      # 线程边界：任何异常都要带出来
        box.set_exception(error)


def _start(threads):
    for t in threads:
        t.start()


def _join_all(threads):
    for t in threads:
        t.join(WAIT)
    alive = [t.name for t in threads if t.is_alive()]
    assert not alive, f"线程未退出：{alive}；F={_fence_state(svc)}，plans={len(svc.open_plans())}"
```

### 3.3 T103-A（修订）：普通写先发布 —— 以**发布时刻**断言，不以“返回时 F” 断言

**R13 的缺陷**：R13 §3.3 要求“`F is False at the moment A returned`”。A 释放锁之后、主线程取到 A 的返回值之前，B 完全可能已经取得锁并置位 F —— **这是合法串行化**，把 `F=False` 当作通过条件会**误报失败**（调度依赖）。评审要求：记录真实的发布时刻，断言真实串行化关系，不得把合法的 A 先 / B 后判为失败。

**R14 的做法**：在 `_publish` 包装器里打两个时刻 Event：`a_publishing`（进入，持锁）与 `a_published`（赋值完成，仍持锁）。B 的实现路径上在 `_fence_set_locked` 成功后打 `b_fenced`（同样在锁内，**生产代码不感知**；由 monkeypatch 包装 `_fence_set_locked` 实现）。

```python
def _install_fence_hooks(svc, monkeypatch, fence_event):
    original = svc._fence_set_locked

    def wrapped(reason):
        outcome = original(reason)          # 原实现；纯状态写
        if outcome is not None:             # 只有"真正写入"才置位
            fence_event.set()
        return outcome

    monkeypatch.setattr(svc, "_fence_set_locked", wrapped)
```

**为什么不能“A 停在 `_publish` 里、放 B 去抢”**：A 停在 `_publish` 内部时**仍持有 `self._lock`**，B 的任何生产路径都只能阻塞在锁上。测出来的是“单锁让 B 阻塞”，不是“A 的发布早于 B 的 fence”——后者才是 T103-A 要证明的性质，且它**不需要** B 在 A 发布前就启动。因此 R14 的 T103-A 暂停点**不在发布中途**，而是放在 A 的整个发布完成之后：等 A 的发布结束、再启动 B。这样既避免了依赖调度的“返回时 F”断言，也不让测例退化成 T103-C 的重复。

**R14 最终 T103-A 时序（A 发布完成后再启动 B）**：

| 阶段 | A | B | 主线程 | 断言 / Event 契约 |
|---|---|---|---|---|
| ① | `create_plan` 到 `_publish` 前缀：`on_enter` 记录 `a_saw_fence = svc._fence.poison_fence`（持锁读） | — | — | `a_saw_fence is False` |
| ② | `original(new)` 赋值；`on_exit`：记录 `a_publish_seq = next(seq)`、`fence_at_publish_exit`（仍持锁读）；**不暂停**，随即释放锁 | — | — | `fence_at_publish_exit is False`（性质 A 的核心证据） |
| ③ | 返回 plan | 主线程 `a_returned.wait(WAIT)` 为 True 后才 `b.start()` | `a_returned` 由 A 在 `create_plan` 返回后置位 | **B 的启动在 A 返回之后**——串行化由事件保证，不由调度保证 |
| ④ | — | 拿锁 → poison 发布 → `_fence_set_locked` → `b_fenced.set()` → 返回 True | — | `b_fenced.wait(WAIT)` 为 True（此步必须发生，超时即失败） |
| ⑤ | — | — | 收尾 | `box_a` 是 `CommandPlan` 且 `plan_id in plans`；`box_b` 是 `True`；`_fence_state(svc) is True` |

> 注意 `a_returned` 的置位点必须放在**线程体的 `_call` 返回之后**，不能用“主线程看到 `a_published`”代替：A 可能已赋值但仍在锁内做收尾，用 `a_returned` 才真正等价于“A 的发布已经完成且离开了临界区”。

**测试体（完整）**：

```python
def test_t103_a_normal_write_publishes_first(svc, monkeypatch):
    a_returned = threading.Event()      # A 的 create_plan 已返回；由 A 置
    b_fenced = threading.Event()        # B 的 fence 已写入；由 _install_fence_hooks 置
    seq = itertools.count(1)
    observed = {"a_saw_fence": None, "a_publish_seq": None,
                "fence_at_publish_exit": None}
    done = {"a": False}

    original_publish = svc._publish

    def publish_wrapper(new):
        first = not done["a"]
        if first:
            observed["a_saw_fence"] = svc._fence.poison_fence    # 持锁读
        original_publish(new)                                   # 受保护赋值
        if first:
            done["a"] = True
            observed["a_publish_seq"] = next(seq)
            observed["fence_at_publish_exit"] = svc._fence.poison_fence  # 持锁读

    monkeypatch.setattr(svc, "_publish", publish_wrapper)
    _install_fence_hooks(svc, monkeypatch, b_fenced)

    box_a, box_b = ResultBox(), ResultBox()

    def thread_a():
        try:
            _call(box_a, svc.create_plan, _make_request())
        finally:
            a_returned.set()            # 返回后置位（含异常路径），避免主线程死等
    a = threading.Thread(name="t103a-A", daemon=True, target=thread_a)
    b = threading.Thread(name="t103a-B", daemon=True,
                         target=lambda: _call(box_b, svc._mark_poisoned, "t103a"))

    a.start()
    assert a_returned.wait(WAIT), "A 未在时限内返回：疑似死锁"
    b.start()
    assert b_fenced.wait(WAIT),  "B 未写入 fence：疑似死锁或 fence 路径缺失"
    _join_all([a, b])

    plan = box_a.result_or_exception()
    assert isinstance(plan, CommandPlan), f"A 的发布未完成：{plan!r}"
    assert observed["a_saw_fence"] is False, "A 进入发布时 F 已置位"
    assert observed["a_publish_seq"] is not None
    assert observed["fence_at_publish_exit"] is False, \
        "A 发布时 F 已置位：普通发布发生在 fence 之后（违反性质 A）"
    assert box_b.result_or_exception() is True
    assert _fence_state(svc) is True
    assert plan.plan_id in {p.plan_id for p in svc.open_plans()}
```

**断言的性质**：

| # | 断言 | 性质 | 依赖调度吗 |
|---|---|---|---|
| A-1 | `a_saw_fence is False` | A 发布时 fence 未生效（进入前） | 否（锁内读） |
| A-2 | `fence_at_publish_exit is False` | **A 的发布完成时 fence 仍未生效**（性质 A 的核心） | 否（锁内读，且 B 尚未启动） |
| A-3 | `a_returned` 先于 `b.start()` | **A 的发布早于 B 的 fence 写入**（串行化关系） | 否（事件顺序） |
| A-4 | `box_b is True`、`final F is True` | B 随后正常生效 | 否 |

**不再**断言“A 返回时 F=False”：A-2 在锁内、B 启动前测得的值就是那一刻的真相；A 返回后 F 变成多少是 B 的工作结果，与 T103-A 无关。

若某实现让 fence 早于普通写生效（例如 B 绕过锁、在 A 发布前写 F），A-1/A-2 会红 —— 这是**有效信号**，不是调度误报。

### 3.4 T103-REG：缺陷复刻回归（完整可执行伪代码）

**被测对象**：`_R11DoubleLockReplica`（与 R13 §3.2 相同，复刻 R11 双锁形状；不在生产代码里）。**目标**：确定性复现“fence 已置位、普通写仍发布”，并证明该复刻能让 R14 的断言变红。

```python
class _R11DoubleLockReplica:
    """R11 gate/fence 的最小复刻：fence 有自己的锁，读后立即释放。"""

    def __init__(self):
        self.lock = threading.RLock()       # 服务锁（对应 self._lock）
        self.fence_lock = threading.Lock()  # R11 的 _fence.lock（R12 已删）
        self.poison_fence = False
        self.state = []                     # 已发布列表
        self.fence_write_seq = None
        self.publish_seqs = []

    def gate(self):
        with self.fence_lock:               # 读 F
            return self.poison_fence        # 立即释放 fence_lock ← R11 缺陷面

    def apply(self, item):
        with self.lock:                     # 服务锁
            if self.gate():                 # 读完即放（窗口在这里打开）
                raise RuntimeError("poisoned")
            return item                     # ← A 在持有 self.lock 时返回；发布由调用者做

    def publish(self, item):
        self.publish_seqs.append(item)

    def mark_poisoned_failed(self):
        with self.lock:                     # poison 发布失败（空）
            pass
        # ← 已退出 self.lock，尚未写 F：这就是 R11 的窗口
        with self.fence_lock:
            self.poison_fence = True        # 不需要服务锁
        self.fence_write_seq = len(self.publish_seqs)
```

**注意**：`apply` 只做 gate 判定并返回；真正“发布”在 `with self.lock` **之外**由 `publish` 完成 —— 这**精确**对应 R11 `_publish` 在 `_apply` 之后、但 fence 检查在 `_apply` 之内（且 fence 锁已释放）的形状。R13 的复刻把 `state.append` 放在锁内，实际上把窗口关小了；R14 修正这一点。

**测试体（9 步，Event 驱动）**：

```python
def test_t103_reg_r11_defect_reproducible():
    # ---- 0. 创建（全部在测试体内）----
    replica = _R11DoubleLockReplica()
    a_gated = threading.Event()       # A 已通过 gate（F=False），尚未发布；由 A 置
    a_release = threading.Event()     # 主线程允许 A 发布；由主线程置
    b_in_window = threading.Event()   # B 已退出服务锁、尚未写 F；由 B 置
    b_fenced = threading.Event()      # B 已写 F；由 B 置
    a2_gated = threading.Event()      # A2 已通过 gate（F=False），尚未发布；由 A2 置
    a2_release = threading.Event()    # 主线程允许 A2 发布；由主线程置
    boxes = {"a": ResultBox(), "b": ResultBox(), "a2": ResultBox()}

    def thread_a():
        try:
            ok = replica.apply("A")               # 通过 gate，放锁
            assert ok == "A"
            a_gated.set()                         # ① A 已读完 F=False
            _wait(a_release, "a_release")         # ② 等主线程
            replica.publish("A")                  # ③ 发布（无锁）
        except BaseException as e:
            boxes["a"].set_exception(e)
            return
        boxes["a"].set_result("A")

    def thread_b():
        _wait(a_gated, "a_gated")                 # ④ 等 A 通过 gate
        try:
            replica.mark_poisoned_failed()        # ⑤ 空发布→退锁→（窗口）→写 F
        except BaseException as e:
            boxes["b"].set_exception(e)
            return
        boxes["b"].set_result("B")

    def thread_a2():
        _wait(b_in_window, "b_in_window")         # ⑦ 等 B 进入窗口
        try:
            ok = replica.apply("A2")              # ⑧ 通过 gate（F 仍 False）、放锁
            assert ok == "A2"
            a2_gated.set()
            _wait(a2_release, "a2_release")       # ⑨ 等主线程
            replica.publish("A2")                 # ⑩ 发布（无锁）
        except BaseException as e:
            boxes["a2"].set_exception(e)
            return
        boxes["a2"].set_result("A2")

    # 窗口内观测：临时让 B 在写 F 之前停一下，以便 A2 进入
    gate_b = threading.Event()        # 主线程允许 B 继续；由主线程置

    def mark_with_window():
        with replica.lock:
            pass
        b_in_window.set()                          # ⑥ B 已退出服务锁、F 未写
        _wait(gate_b, "gate_b")                    # ⑪ 主线程让 B 继续
        with replica.fence_lock:
            replica.poison_fence = True
        replica.fence_write_seq = len(replica.publish_seqs)
        b_fenced.set()

    replica.mark_poisoned_failed = mark_with_window

    a = threading.Thread(name="reg-A",  daemon=True, target=thread_a)
    b = threading.Thread(name="reg-B",  daemon=True, target=thread_b)
    a2 = threading.Thread(name="reg-A2", daemon=True, target=thread_a2)

    # ---- 执行 ----
    _start([a, b, a2])                    # A、B、A2 都启动；各自等各自的 Event
    assert a_gated.wait(WAIT),   "reg-A 未通过 gate"
    a_release.set()                        # ③ A 发布（此刻 F 仍 False）
    assert b_in_window.wait(WAIT), "reg-B 未进入窗口"
    assert a2_gated.wait(WAIT),   "reg-A2 未通过 gate"
    gate_b.set()                           # B 现在写 F
    assert b_fenced.wait(WAIT),  "reg-B 未写 F"
    a2_release.set()                       # A2 发布（此时 F 已 True）
    _join_all([a, b, a2])

    # ---- 断言 ----
    assert boxes["a"].result_or_exception() == "A"
    assert boxes["b"].result_or_exception() == "B"
    assert boxes["a2"].result_or_exception() == "A2"
    assert replica.publish_seqs == ["A", "A2"],  "复刻应发布两次"
    assert replica.fence_write_seq == 1,         "F 应在 A 之后、A2 之前写入"
    assert replica.poison_fence is True
    # ← 缺陷复现：「fence 已为 True 之后仍发生了普通发布」
```

**Event 契约表**（任务要求逐项写明）：

| Event | 创建位置 | 谁 set | 谁 wait | 超时 | 超时后果 |
|---|---|---|---|---|---|
| `a_gated` | 测试体内 | `thread_a`（gate 通过后） | `thread_b`、主线程 | `WAIT` | 失败：A 未通过 gate |
| `a_release` | 测试体内 | 主线程 | `thread_a` | `WAIT` | 失败：A 未被放行 |
| `b_in_window` | 测试体内 | `mark_with_window`（退出服务锁后、写 F 前） | `thread_a2`、主线程 | `WAIT` | 失败：B 未进入窗口 |
| `_gate_b` | 测试体内（`gate_b`） | 主线程 | `mark_with_window` | `WAIT` | 失败：B 未被放行写 F |
| `b_fenced` | 测试体内 | `mark_with_window`（写 F 后） | 主线程 | `WAIT` | 失败：F 未写入 |
| `a2_gated` | 测试体内 | `thread_a2`（gate 通过后） | 主线程 | `WAIT` | 失败：A2 未通过 gate |
| `a2_release` | 测试体内 | 主线程 | `thread_a2` | `WAIT` | 失败：A2 未被放行 |

**关键判据**：`replica.fence_write_seq == 1` 表示 **F 在 A 发布之后、A2 发布之前写入**；`publish_seqs == ["A", "A2"]` 表示 **A2 在 F 已 True 之后仍发布了**。若把复刻改成 R12 的单锁形状（gate 与 publish 同一临界区），A2 的 `apply` 会读到 `F=True` 并失败，`publish_seqs == ["A"]`，`boxes["a2"]` 是异常 —— 复刻因此能**区分**两种形状。

**局限（保持 R13 §3.2 第 1、2 条）**：这是复刻不是历史代码；结论外推到“R11 的 gate/fence 形状”。标记 `@pytest.mark.defect_replica`，不进主测试集。

### 3.5 T103-B 与 T103-C（补全超时与契约）

- **T103-B**（保留）：B 先进入 `_mark_poisoned`、在 poison 的 `_publish` 前缀暂停（持锁）；A 启动后阻塞；`release.set()` 后 B 发布 poison 成功、`b_fenced` 置位；A 抛 `PlanStateError(CODE_SERVICE_POISONED)`；`plans == ()`。Event：`b_paused`（B 置、主线程等）、`b_release`（主线程置、B 等）、`a_done`（A 结束置）。超时一律失败。
- **T103-C**（正确实现）：§2.5 的 `_run_t103_c`。
- **T103-C-neg**（阴性对照）：`_run_t103_c` + `monkeypatch.setattr(svc, "_mark_poisoned", _r11_shaped_mark_poisoned)`，断言同 §2.5 N-1/N-2；标记 `@pytest.mark.defect_replica`。

---

## 四、P1-3：锁内日志计数重核（以调用点为准）

### 4.1 核对方法与证据

用 AST 在 `app/projects/command_runs/service.py`（848 行，HEAD `bd5784a`）上枚举**所有** `logger.<level>(...)` 调用，并对每个调用判定其词法位置是否落在某个 `with self._lock:` 语句的行区间内（`ast.With` 的 `context_expr == self._lock`，`lineno <= call.lineno <= end_lineno`）。脚本与输出见本节末。**嵌套调用链**（如 `_project_root` 被锁内调用）另行以调用图核对，因为 AST 只能看到文本位置。

### 4.2 逐点清单：**10 个锁内调用点，分布在 8 个函数**

| # | 行号 | 函数 | 层级 | 日志级别/事件 | 进入本点的锁内路径 | 处置（B2-B） |
|---|---|---|---|---|---|---|
| 1 | `:232` | `create_plan` | 直接位于 `with self._lock:`（`:221`）内 | `info` `command_plan_created` | `create_plan`（公共入口） | 移出锁：先在锁内构造事实元组，出锁后输出 |
| 2 | `:342` | `authorize` | 直接位于 `with self._lock:`（`:317`）内 | `warning` `command_authorize_refused`（hash 变化） | `authorize`（公共入口） | 同上 |
| 3 | `:355` | `authorize` | 同上 | `warning` `command_authorize_refused`（身份不可证） | `authorize` | 同上 |
| 4 | `:369` | `authorize` | 同上 | `info` `command_authorized` | `authorize` | 同上 |
| 5 | `:434` | `edit_args` | 直接位于 `with self._lock:`（`:407`）内 | `info` `command_plan_edited` | `edit_args` | 同上 |
| 6 | `:487` | `start_run` | 直接位于 `with self._lock:`（`:470`）内 | `warning` `command_start_unavailable` | `start_run` | 同上（拒绝分支：已设 `refusal`，出锁后 `raise` 前输出） |
| 7 | `:596` | `finish_run` | 直接位于 `with self._lock:`（`:571`）内 | `info` `command_run_finished` | `finish_run`（公共入口；亦被 `start_run` 调用） | 同上 |
| 8 | `:694` | `_project_root` | 无 `with`；**经锁内调用** | `exception` `project_root_for failed` | ① `create_plan`（`:220` 在锁外调用 → **不进入**；但 `authorize` `:330`、`start_run` `:496` 均在锁内）② `authorize`（`:330`）③ `start_run`（`:496`）；`_check_target_before_start` 不再调用它 | 改为**返回原因/标志**，由调用者在锁外输出 |
| 9 | `:769` | `_expire_previous_authorization` | 无 `with`；**经锁内调用** | `warning` `command_authorization_superseded` | `authorize`（`:364`，锁内）；`forget_project`/`expire` 不调用 | 改为返回 `expired_plan_id`，`authorize` 出锁后输出 |
| 10 | `:844` | `_git_config_reasons` | 无 `with`；**经锁内调用** | `exception` `git config audit failed` | `_check_target_before_start`（`:824`）← `start_run`（`:499`，锁内） | 改为返回原因元组（已含 `"config-audit-failed"`），由 `start_run` 出锁后输出 |

**结论**：**调用点 10 个；函数 8 个**（`authorize` 独占 3 个，其余 7 个函数各 1 个）。R13 §4.1 的“**8 处**”实际等于**函数数**，与它自己列出的 10 个行号矛盾；R14 以此清单取代。

### 4.3 明确排除的调用点（锁外）

| 行号 | 函数 | 原因 |
|---|---|---|
| `:267` | `propose` | 在 `for` 循环之后、**任何 `with` 之外**；`create_plan` 每次自行加锁并已退出 |
| `:534` | `start_run` | `except Exception` 分支，在锁外（`:470` 的 `with` 已退出） |
| `:542` | `start_run` | `finally` 中 `with self._lock:` 已退出之后 |
| `:547` | `start_run` | `with self._lock:`（`:544`）之外，`finish_run` 返回之后 |
| `:609` | `cancel_current` | `event.set()` 之后、锁外（方案 A） |
| `:621` | `stop_all` | 无锁 |

> R13 §4.1 曾把 `:534/:542/:547/:609` 标为锁外 ✅，**这部分正确**；错误仅在于把 `:694/:769/:844` 的“锁内”与直接锁内调用合并后给出总数 8。

### 4.4 计数口径（三个数字必须分开说）

| 口径 | 数值 | 含义 |
|---|---|---|
| 调用点（call site） | **10** | grep/AST 可枚举的 `logger.*` 语句 |
| 涉及函数 | **8** | `create_plan`、`authorize`、`edit_args`、`start_run`、`finish_run`、`_project_root`、`_expire_previous_authorization`、`_git_config_reasons` |
| 锁内路径 | **10 条入口路径** | 直接锁内 7 条（`:232/:342/:355/:369/:434/:487/:596`，同函数内）+ 经锁内调用 3 条（`:694`←`authorize`/`start_run`，`:769`←`authorize`，`:844`←`start_run`） |

### 4.5 B2-B 迁移清单（编码阶段验收项，10/10 不得遗漏）

| 项 | 调用点 | 迁移后的形状 | 验收测例 |
|---|---|---|---|
| M-1 | `:232` | 锁内构造 `facts = (...)`；出锁 `_safe_log(logger, "info", ...)` | T117-a |
| M-2 | `:342` | 锁内置 `refusal_facts`；出锁后输出再 `raise` | T117-a |
| M-3 | `:355` | 同上 | T117-a |
| M-4 | `:369` | 锁内构造 `authorized_facts`；出锁输出 | T117-a |
| M-5 | `:434` | 锁内构造 `edit_facts`；出锁输出 | T117-a |
| M-6 | `:487` | 锁内构造 `unavailable_facts`；出锁后**在 `raise refusal` 之前**输出 | T117-a |
| M-7 | `:596` | 锁内构造 `finished_facts`；出锁输出（`finish_run` 是公共入口，须同时兼容 `start_run` 的调用） | T117-a |
| M-8 | `:694` | `_project_root` 改为返回 `(root, reason)` 或设置标志；调用者出锁输出 | T117-b |
| M-9 | `:769` | 返回 `expired_plan_id`；`authorize` 出锁输出 | T117-b |
| M-10 | `:844` | 返回 `("config-audit-failed",)`（已含）+ 一个 `audit_error` 标志；`start_run` 出锁输出 | T117-b |

**T117**（修订）：用 `_instrumented_logger` 包装 module-level `logger`，记录每次调用时的 `svc._lock` 持有状态（`svc._lock._is_owned()`）；断言 **所有** log 调用时 `held is False`。覆盖 T111/T112/T114 的故障路径 + 上述 10 个迁移点。由于 `_safe_log` 会吞异常，T117 **不能**靠“锁内抛”判定，只能靠持有状态记录 —— 这一点与 R13 §10 一致。

### 4.6 AST 核对脚本（只读，可复现）

```python
import ast, re
p = "app/projects/command_runs/service.py"
tree = ast.parse(open(p, encoding="utf-8").read())
fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
log_calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger"]
for ln in sorted(n.lineno for n in log_calls):
    fn = next((name for name, node in fns.items()
               if node.lineno <= ln <= node.end_lineno), "?")
    spans = [(w.lineno, w.end_lineno) for w in ast.walk(fns[fn])
             if isinstance(w, ast.With)
             and any(ast.unparse(i.context_expr) == "self._lock" for i in w.items)]
    print(ln, fn, any(a < ln <= b for a, b in spans))
```

输出（HEAD `bd5784a`）：`232 create_plan True` / `267 propose False` / `342 authorize True` / `355 authorize True` / `369 authorize True` / `434 edit_args True` / `487 start_run True` / `534 start_run False` / `542 start_run False` / `547 start_run False` / `596 finish_run True` / `609 cancel_current False` / `621 stop_all False` / `694 _project_root False` / `769 _expire_previous_authorization False` / `844 _git_config_reasons False`。

**直接锁内 7 个**（`232/342/355/369/434/487/596`，AST `True`）+ **经锁内调用 3 个**（`694/769/844`，AST `False` 但其调用者持锁）= **10**。

### 4.7 其他章节的计数同步（R13 中已发现同错的位置）

| R13 位置 | R13 原写法 | R14 修正 |
|---|---|---|
| §4.1 结论句 | “基线有 **8 处**锁内日志” | “基线有 **10 个锁内日志调用点，分布在 8 个函数**” |
| §4.7 表末段 | “基线既有锁内日志（8 处）” | 同 §4.2 清单 |
| §5.4 | “基线已有的 8 处锁内日志” | 10 个调用点 |
| §8.6 风险表 | `R-LOG-IN-LOCK-BASELINE`“基线 8 处锁内日志” | 10 个调用点 / 8 个函数 |
| §9.1 调用图 | 无计数 | 加注“`_project_root` 由 `authorize`/`start_run` 锁内调用” |
| §11 源码核对 | “基线锁内日志（8 处）” | 10 个调用点 |
| §12 关闭表 | “基线 8 处登记” | 10 个调用点 |
| §13 风险表 | “基线 8 处锁内日志” | 10 个调用点 |
| §10 测试矩阵 T117 | 未写覆盖数 | 覆盖 10 个迁移点（M-1…M-10） |

---

## 五、P1-2：`_release_if_owner()` 返回契约统一

### 5.1 冲突复述

| 出处 | 写法 |
|---|---|
| R10 §4.1 | 返回 `bool`（持有者释放成功为 True） |
| R12 §4 / §5 | 调用方 `if not self._release_if_owner(...)` 形状 |
| R13 §4.7 表 | “返回 `(bool, reason)`，锁外输出” |
| R13 §9.1 调用图 | `return (ok, reason)` |
| R13 §5.2 `_release_quietly` | `released = self._release_if_owner(...)` + `elif not released:` |

**为什么必须统一**：若真的返回 `(False, reason)`，元组为**真值**，`not released` 恒为 False —— **幂等 no-op 分支永不触发**，且日志会误报为“已释放”。这不是风格问题，是**分支永远不会执行**的缺陷。

### 5.2 决定：统一为 `bool`（决策 D7）

| 方案 | 内容 | 评估 |
|---|---|---|
| **A（采纳）** | `_release_if_owner(kind, token, plan_id) -> bool`：True = 本次释放成功；False = 幂等 no-op（token 已不属于调用者 / 槽位已空）；抛异常 = 释放失败（含 fence 导致的 `CODE_SERVICE_POISONED`） | 与 R10/R12 既有调用形状一致；改动最小；四类状态**已可**由“返回值 + 异常”完全区分（见 §5.3） |
| B | 返回 `(ok, reason)`，所有调用点显式解包 | 可携带原因，但需改 R10/R12 的既有调用形状（R12 §7 的 `start_run`/`authorize` 伪代码），且原因字符串在故障路径上本来就会被异常携带 |
| C | 返回 `Optional[str]`（None=成功） | 与 R12 `_fence_set_locked` 的形状混淆（同名反义），易错 |

**采纳 A**。登记为新决策 **D7**（与 D1/D3/D4/D5/D6 并列）。

### 5.3 四类状态判定（`_release_quietly` 完整实现）

```python
def _release_if_owner(self, kind: str, token: str, plan_id: str) -> bool:
    """Release the reservation if this caller still owns it.

    Precondition: caller holds self._lock.
    True  — this call released the reservation;
    False — idempotent no-op (token no longer ours / slot already free);
    raises PlanStateError(code=CODE_SERVICE_POISONED) — fence set, release
            refused;
    any other exception — release failed.
    No logging here (rule L-1/L-3).
    """
    raise NotImplementedError        # 实现见 R12 §7；本轮仅定义契约
```

```python
def _release_quietly(self, kind: str, token: str, plan_id: str) -> None:
    """Release without ever masking the exception in flight. Never raises."""
    released = False
    failure = None
    try:
        released = self._release_if_owner(kind, token, plan_id)   # bool
    except PlanStateError as error:
        failure = ("fenced", getattr(error, "code", ""))
    except BaseException as error:                                # 业务异常之外的任何东西
        failure = ("error", type(error).__name__)

    if failure is not None:
        _safe_log(logger, "critical", "command_release_failed: kind=%s "
                  "plan=%s token=%s reason=%s code=%s",
                  kind, plan_id, token, failure[0], failure[1])
    elif released:
        _safe_log(logger, "debug", "command_release_done: kind=%s plan=%s "
                  "token=%s", kind, plan_id, token)
    else:
        _safe_log(logger, "debug", "command_release_skipped: kind=%s plan=%s "
                  "token=%s", kind, plan_id, token)
```

| 情形 | `_release_if_owner` 表现 | 分支 | 日志（锁外） | 函数返回 | 调用者的原异常 |
|---|---|---|---|---|---|
| 正常释放 | 返回 **True** | `elif released` | `debug command_release_done` | None | 不被掩盖 |
| 幂等 no-op | 返回 **False** | `else` | `debug command_release_skipped` | None | 不被掩盖 |
| fence 导致拒绝 | 抛 `PlanStateError(CODE_SERVICE_POISONED)` | `failure=("fenced", code)` | `critical command_release_failed` | None | 不被掩盖 |
| 释放抛其他异常 | 抛任意异常 | `failure=("error", name)` | `critical command_release_failed` | None | 不被掩盖 |
| 释放抛异常 **且** 日志 handler 抛 | 同上 | `_safe_log` 内吞 | 无输出 | None | **不被掩盖**（`_safe_log` 吞掉） |

**四个保证**（R13 §5.2 三点 + 新增第四点）：

1. `_release_if_owner` 抛任何 `BaseException` → 记录 → **不重抛**；
2. `_safe_log` 自身抛 → 被吞 → 仍不重抛；
3. 函数体内**没有任何 `raise`** ⇒ 调用者的无参 `raise` 仍看到原业务异常；
4. **True/False/两类异常**互不重叠 —— 不再存在“元组真值导致幂等分支不可达”的问题。

### 5.4 契约同步表（六处，缺一不可）

| # | 位置（R13 编号） | 原内容 | R14 同步后 |
|---|---|---|---|
| 1 | §4.7 全局检查表 `_release_if_owner` 行 | 返回 `(bool, reason)` | **返回 `bool`**；原因由异常携带 |
| 2 | §5.2 `_release_quietly` | `released = ...` + `elif not released` | §5.3 的四类状态实现 |
| 3 | §5.3 行为表 | 只有 5 行（与契约不一致） | §5.3 的 5 行（已对齐 bool + 异常分类） |
| 4 | §9.1 调用图 | `return (ok, reason)` | `return bool` |
| 5 | 测试 T114 / T114-b | 只测“抛出 + 日志抛” | 增加“返回 False 时输出 `skipped`、返回 True 时输出 `done`”两条断言 |
| 6 | §12 关闭表（`_release_quietly` 行） | 冻结旧描述 | 按 D7 更新 |

### 5.5 T114 / T114-b 修订

| 用例 | 场景 | 断言 |
|---|---|---|
| T114（强化） | `_release_if_owner` 抛 `RuntimeError` **且** logger handler 抛 `ValueError`；在 `except PlanStateError: raise` 的现场调用 `_release_quietly` | 抛出的仍是**原来的** `PlanStateError`（`e.__context__` 不得成为新焦点；`type(e)` 不变）；`_safe_log` 被尝试 1 次 |
| T114-b（保留+扩充） | 正常路径 `_release_if_owner` 返回 True；no-op 返回 False | 成功返回不受影响；True→`command_release_done`；False→`command_release_skipped`（用 `caplog` 或注入 logger 捕获） |
| T114-c（新增） | fence 已置位时释放 | `_release_if_owner` 抛 `CODE_SERVICE_POISONED`；`_release_quietly` 不抛；`critical` 日志被尝试 |

---

## 六、P1-5：T112 完整注入伪代码

### 6.1 目标（逐项）

| # | 要求 | 实现 |
|---|---|---|
| 1 | 注入发生在 `_publish` 的 `self._state = new` 那一行 | `__setattr__` 拦 `name == "_state"`，在**原始赋值之前**抛 |
| 2 | 一次性开关 | `flags = {"armed": True}`；触发时 `flags["armed"] = False`（其后所有 `_state` 写恢复正常） |
| 3 | 精确拦截 | 条件必须**同时**满足 `name == "_state"` 且 `flags["armed"]`；其他属性名不受影响 |
| 4 | 注入后如何调用原始 `__setattr__` | 先取 `orig_setattr = type(svc).__setattr__`；`failing_setattr` 在**非触发**路径上 `orig_setattr(obj, name, value)` |
| 5 | `calls` 记录 | 每次进入 `failing_setattr` 且 `name == "_state"` 时 `calls.append(name)`；测试断言 `"_state" in calls` 证明进入了受保护赋值 |
| 6 | monkeypatch 自动复原 | `monkeypatch.setattr(type(svc), "__setattr__", failing_setattr)`；pytest fixture 结束自动恢复 |
| 7 | 不回退旧方案 | 明确禁止“包装 `_publish` 提前抛”（R12 T112 的缺陷，见 R13 §7.1） |

### 6.2 完整伪代码

```python
def test_t112_publish_state_write_failure_sets_fence(svc, monkeypatch):
    """T112（R14）：`_publish` 内部 `self._state = new` 自身失败。"""
    # ---- 前置 ----
    before = svc._state
    calls = []
    flags = {"armed": True}

    # ---- 捕获原始实现（此时尚未打补丁）----
    orig_setattr = type(svc).__setattr__

    def failing_setattr(obj, name, value):
        if name != "_state":
            orig_setattr(obj, name, value)          # 其他属性：完全透明
            return
        calls.append(name)                          # 记录：进入了 _state 赋值
        if flags["armed"]:
            flags["armed"] = False                  # 一次性
            raise MemoryError("injected publish failure")   # ← 在赋值发生之前
        orig_setattr(obj, name, value)              # 后续写入：恢复原始语义

    monkeypatch.setattr(type(svc), "__setattr__", failing_setattr)

    # ---- 断言入口：必须直接调用生产路径 ----
    with pytest.raises(MemoryError) as info:
        svc.create_plan(_make_request())            # lock-in → _gate_locked → _publish

    # ---- 断言 ----
    assert isinstance(info.value, MemoryError)      # 原异常未被吞、未被替换
    assert "_state" in calls, "未进入 _publish 的受保护赋值路径"
    assert svc._state is before, "失败后不得替换状态引用"
    assert _fence_state(svc) is True, "_publish 的 except MemoryError 未置位 fence"
    assert flags["armed"] is False, "一次性开关未生效"

    # ---- 后续写入被拒 ----
    with pytest.raises(PlanStateError) as err:
        svc.create_plan(_make_request())
    assert err.value.code == CODE_SERVICE_POISONED
```

**关键点说明**：

1. **`orig_setattr` 在打补丁之前获取**：`type(svc).__setattr__` 此时是 `object.__setattr__`（或类自定义实现）。若在打补丁之后获取，拿到的是 `failing_setattr`，造成无限递归。
2. **抛在 `orig_setattr` 之前**：这精确模拟“赋值本身失败”，`_publish` 的 `except MemoryError` 会捕获并调用 `_fence_set_locked(...)`，然后 `raise`。
3. **`calls.append` 在 `flags` 判定之前**：即使开关已耗尽，后续 `_state` 写也会被记录 —— 便于诊断。
4. **`_fence_state(svc)`** 是 §2.4 的只读探针（锁内读）。
5. **monkeypatch 作用于 `type(svc)`**：所有同类型实例共享，但测试内只有一个 `svc`；`monkeypatch` 在测试结束后恢复 `__setattr__`。
6. **断言 `svc._state is before`**：`_publish` 的赋值失败，引用未被替换。若实现把赋值包成 `try: self._state = new except: ... self._state = new` 的形式，此断言会失败 —— 这是**有意的**：设计要求“单引用发布，失败即放弃”。

### 6.3 T112-b / T112-c（保留 + 完整化）

- **T112-b**（poison 路径）：注入同上，但入口是 `svc._mark_poisoned("x")`。`_publish` 抛 `MemoryError` → `_fence_set_locked` → 重抛 → `_apply` 外层 `except BaseException` → 再次 `_fence_set_locked`（幂等，返回 None）→ `outcome="failed"` → 返回 **False**。测试用 `_count_calls` 包装 `_mark_poisoned` 自身，断言计数 **== 1**（无递归）；`svc._state is before`。
- **T112-c**（非 MemoryError）：`failing_setattr` 在 `flags["armed"]` 时抛 `KeyboardInterrupt`。`_publish` **不捕获** → `create_plan` 抛 `KeyboardInterrupt`，**`F` 未置位**；随后调用 `svc._mark_poisoned("x")`，其 `except BaseException` 补设 fence → 返回 False。证明两类异常的处置是**有意的**，且 `_mark_poisoned` 的兜底确实存在。

### 6.4 限制声明（保留 R13 §7.6）

| 限制 | 说明 |
|---|---|
| 注入 ≠ 真实 OOM | 注入在赋值前发生；真实 OOM 可能在字典扩容时发生。**两者对 `_publish` 观察到的都是“赋值抛 MemoryError”**，故覆盖了 `except MemoryError` 分支 |
| `__setattr__` 作用于类 | 测试内只有一个实例，不影响其他测试（fixture 隔离 + monkeypatch 复原） |
| 其他 `BaseException` | 见 T112-c；`_publish` 只捕获 `MemoryError` 是设计选择 |

---

## 七、`_launch_and_settle` finally（R13 设计保留，仅补充契约）

```python
def _launch_and_settle(self, ...):
    raw = handle = event = photo = None
    try:
        ...
        event = _require_start_event(photo)      # 在 try 内（R11 P0-2 已修）
        ...
        outcome = to_outcome(raw)
        raw = None                               # 提前断引用
    finally:
        raw = handle = event = photo = None      # 只做赋值：无调用、无日志、无新局部
```

- **不新增局部变量**：`finally` 内不得出现临时名字（例如 `tmp = handle`），否则违反“只做赋值”；
- **不做 launcher/handle 调用**：`handle.cancel()`、`handle.wait()` 等都不在 `finally`；
- **不输出日志**：日志在 `finally` 之前/之后由外层输出（R13 §6.2、T118）；
- **不改变异常传播**：`finally` 内只有赋值，不可能替代在途异常。

---

## 八、证明边界（保留 R13 §8，更新风险编号）

### 8.1 P0′ 前提（原文保留）

`self._lock` 的 `acquire`/`release` 本身不抛异常；`F`/`S` 的读写与 `_publish` 全部在 `self._lock` 持有区间内；不存在绕过 `_fence_set_locked` 的 `F` 写入。

### 8.2 Properties A / B / D（表述不变）

- **A**（fence 置位后不存在普通发布）：由 P0′ + B 成立推出；
- **B**（不存在“检查 → fence → 发布”窗口）：反证 —— 若存在窗口，则 fence 写与发布之间存在时刻 `t`，且有一方在 `t` 未持锁，与 P0′ 矛盾；
- **D**（失败收敛）：任何 `_publish` 失败路径都在 `_mark_poisoned` 的 `except BaseException` 里补设 fence。

### 8.3 fallback 的诚实标注（不变）

`_fence_set_unlocked_fallback` **仅**记录“应当停止”的意图；**不满足** A/B（它绕过了锁）。保留 **R-FENCE-FALLBACK** 风险行。

### 8.4 `_serviced` 删除（不变）

`_serviced` 从未被任何门禁读取，删除不改变任何保护性质。

---

## 九、全局一致性检查（17 项）

| # | 检查项 | 状态 | 证据/结论 |
|---|---|---|---|
| 1 | T103-REG 完整同步伪代码 | 【已修】 | §3.4：7 个 Event 契约表、9 步时序、全部超时断言、无 `sleep()` |
| 2 | T103-A 时刻断言 | 【已修】 | §3.3：两段式；`fence_at_publish_exit`（锁内读）+ `a_done_event`；删除“返回时 F=False” |
| 3 | T103-B | 【已修】 | §3.5：Event 契约补全 |
| 4 | T103-C 交错不可构造 | 【已修】 | §2.5：`_run_t103_c` + N-1/N-2 两组性质断言 |
| 5 | T103-C-neg 真复现 | 【已修】 | §2.2：变体**不触碰 `self._lock`**；同一时序、同一断言；N-1/N-2 变红 |
| 6 | 所有 Event/Barrier/join 有超时 | 【已修】 | §3.1 E-3/E-4/E-9；§2.3 步 ②⑤；§2.7 边界 |
| 7 | `_release_if_owner` 契约唯一 | 【已修】 | §5.2 D7 = bool；§5.4 六处同步 |
| 8 | `_release_quietly` 四类状态可区分 | 【已修】 | §5.3 分支表 |
| 9 | T114 覆盖业务异常 + 日志异常 | 【已修】 | §5.5：T114/T114-b/T114-c |
| 10 | 锁内日志计数一致 | 【已修】 | §4.2：10 调用点 / 8 函数；§4.7：八处同步 |
| 11 | T112 真进入受保护路径 | 【已修】 | §6.2：`"_state" in calls`；`orig_setattr` 预取 |
| 12 | T112-c 边界不变 | 【保留】 | §6.3 |
| 13 | finally 无日志/无调用/无新局部 | 【保留】 | §七 |
| 14 | Properties A/B/D 的 P0′ 与 fallback 排除一致 | 【保留】 | §8 |
| 15 | 风险表与正文一致 | 【已修】 | §十：风险表逐项与正文对应 |
| 16 | 调用图与返回契约一致 | 【已修】 | §十：`_release_if_owner -> bool`；`_release_quietly` 四分支 |
| 17 | 测试矩阵一致 | 【已修】 | 第十二节：18 个用例，逐个列主测试集/缺陷复刻/新增 |

**未能确认的内容（[U]）**：

| 编号 | 内容 | 为何不确定 | 处理 |
|---|---|---|---|
| U-1 | `_fence.poison_fence` 在 B2-B 实现中是否仍为普通属性 | R12 §3.1 设计为普通字段；若 B2-B 改为 `__slots__` 或属性访问器，§2.4 探针需调整 | 已登记 R-T103-PROBE，编码期确认 |
| U-2 | `_lock._is_owned()` 是否为 CPython 公开属性 | 用于 T117 判定“锁内日志”，`RLock` 有此私有属性，但跨实现不稳定 | 已登记 R-LOG-PROBE；T117 备选方案为 `_instrumented_logger` 包装 `logger` 并手动记录持有状态 |
| U-3 | 真实生产环境中 `authorize` 的 `_identity.inspect` 是否可能在 `:350` 阻塞较久 | 只读核对无法判定耗时 | 已登记 R-IDENTITY-IN-LOCK（R13 已有）；B2-B 前需人工决定是否移出锁 |
| U-4 | 基线 `forget_project` 是否在任何调用路径上于锁内触达 `authorize` | AST 调用图显示 `forget_project` 不调用 `authorize`；但 UI 层可能先调 `forget_project` 再调 `authorize` | 已阅读 `service.py` 全量，确认无直接调用；UI 层调用顺序不影响锁内日志计数 |

> 其他 `[C]`（源码事实）已逐条标注行号；`[D]`（设计决定）标注在 §八；`[B]`（基线行为）见 §4.3。

---

## 十、调用图与风险表（更新）

### 10.1 调用图（只标变化）

```text
create_plan
   with self._lock:
       validate_request(...)
       self._plans[...] = plan
       facts = (plan_id, project_id, program, origin, allowed, state, risk, codes)   # 锁内
   （锁外）_safe_log(logger, "info", "command_plan_created: ...", *facts)

authorize
   with self._lock:
       ... _expire_previous_authorization → 返回 expired_plan_id（不日志）
       ... _project_root → 返回 (root, root_error)（不日志）
       facts = (...)
   （锁外）if expired_plan_id: _safe_log(..., "warning", "command_authorization_superseded")；if root_error: ...
   （锁外）_safe_log(logger, "info", "command_authorized: ...", *facts)

_release_if_owner(kind, token, plan_id) -> bool     # 无日志
_release_quietly
   try: released = _release_if_owner(...) except PlanStateError: fenced | except BaseException: error
   _safe_log(...)       # 三分支：failed / done / skipped；永不抛

start_run
   with self._lock:
       ... _project_root（返回原因标志）...
       ... _check_target_before_start → _git_config_reasons（返回原因，不日志）...
       facts = (...)
   （锁外）if refusal: _safe_log(..., "warning", "command_start_unavailable") ; raise refusal
```

### 10.2 风险表（与正文一致）

| 编号 | 风险 | 状态 | 出处 |
|---|---|---|---|
| R-FENCE-FALLBACK | fallback 不满足 A/B | 保留 | §8.3 |
| R-STALE-EVENT-EXTERNAL | 旧 Event 的外部持有者 | 保留 | R11/R12 |
| R-TRACEBACK-LOSS | 只保留异常类型会丢失 traceback | 保留（`_settle_running` 锁内 `format_exc`） | R13 §4.6 |
| R-LOG-IN-LOCK-BASELINE | 基线 **10 个锁内日志调用点**（8 个函数） | 更新计数；B2-B 必修 | §4 |
| R-LOG-HANDLER | 日志 Handler 抛异常 | 保留（`_safe_log`） | §5 |
| R-IDENTITY-IN-LOCK | `authorize:350` 锁内 `inspect` | 保留（[U]） | §九 U-3 |
| R-T103-PROBE（新增） | 测试探针依赖 `_fence.poison_fence` 为普通字段 | 新增；B2-B 若改封装则调整 | §2.4、U-1 |
| R-LOG-PROBE（新增） | T117 依赖 `_lock._is_owned()` | 新增；备选方案见 §九 U-2 | §4.5 |
| R-CLAIM-TEST-21 | 21 类 Txn 覆盖 | 保留 | R8 |
| R-B1-STARTED-AT | `started_at` 兼容 | 保留 | R10 |
| R-SUPERSEDE-MULTI | 多 plan supersede | 保留 | R9 |
| R-CANCEL-LOCK-HOLD | `cancel_current` 锁内读 Event | 保留（方案 A 已移出 `set()`） | R11 |
| R-REENTRANT-ROOT | `_project_root` 回调重入 | 保留 | R10 |
| R-ENTRY-CALLABLE | 入口可调用性 | 保留 | R10 |
| R-CLOCK | 时钟单调性 | 保留 | R10 |
| R-TOCTOU-W2 | W2 TOCTOU 已接受 | 保留 | 既有 |
| R-LAUNCH-RESOURCE | launcher 资源释放 | 保留 | R13 |
| R13(0xC0000409) | 既有栈溢出风险 | 保留 | 既有记录 |

**决策**：D1（reclaim 不拆分）、D3（`edit_args` 拆两个 Txn）、D4（`_starting` 兼容属性）、D5（fallback → 进程终止？**保持开放**，不采纳）、D6（T103 暂停点 = `_publish` 包装器）、**D7（新增：`_release_if_owner -> bool`）**。

---

## 十一、源码只读核对（本轮新增/复核）

| # | 核对项 | 结论 | 分类 |
|---|---|---|---|
| 1 | 锁内日志调用点 | **10 个调用点 / 8 个函数**（§4.2） | [C] |
| 2 | `propose:267` 是否锁内 | 否（`for` 循环之后、`with` 之外） | [C] |
| 3 | `start_run:496-500` 是否锁内 | 是（`with self._lock:` 从 `:470` 开始） | [C] |
| 4 | `_project_root:694` 被谁锁内调用 | `authorize:330`、`start_run:496`；`create_plan:220` 在锁外 | [C] |
| 5 | `_expire_previous_authorization:769` 被谁锁内调用 | `authorize:364` | [C] |
| 6 | `_git_config_reasons:844` 被谁锁内调用 | `_check_target_before_start:824` ← `start_run:499` | [C] |
| 7 | `cancel_current:607` Event.set | 锁外 | [C] |
| 8 | `start_run:461` 新 Event | 每次 start 新建 | [C] |
| 9 | `finish_run:596` | 锁内 | [C] |
| 10 | `authorize:350` `_identity.inspect` | 锁内（违反 W-3） | [C] |
| 11 | `:534/:542/:547/:609/:621` | 锁外 | [C] |
| 12 | `RLock` 定义 | `service.py:184` | [C] |

---

## 十二、测试矩阵汇总（R14 全量）

| 用例 | 目标实现 | 状态 | 关键断言 |
|---|---|---|---|
| T103-REG | 双锁复刻 | 保留（缺陷复刻，`@pytest.mark.defect_replica`） | `publish_seqs == ["A","A2"]`；`fence_write_seq == 1` |
| T103-A | 单锁 | 修订 | A 发布时 `F is False`（锁内读）；`a_done` 之后才启动 B；B 返回 True |
| T103-B | 单锁 | 保留 | B 先完成；A 抛 `CODE_SERVICE_POISONED`；`plans == ()` |
| T103-C | 单锁 | 修订 | N-1 `b_fence_written` 在 A 放行前未置位；N-2 `fence_at_publish_exit is False` |
| T103-C-neg | 注入 `_r11_shaped_mark_poisoned` | 新增（缺陷复刻） | N-1 失败：`b_fence_written` 在 A 放行前**已**置位；N-2 失败：`fence_at_publish_exit is True` |
| T111 | 单锁 | 保留 | `_mark_poisoned` → False；`state is before`；`F=True` |
| T112 | 单锁 | 重做 | `"_state" in calls`；抛 `MemoryError`；`state is before`；`F=True`；后续写被拒 |
| T112-b | 单锁 | 保留 | 返回 False；`_mark_poisoned` 计数 == 1 |
| T112-c | 单锁 | 保留 | `KeyboardInterrupt` 不被 `_publish` 捕获；`_mark_poisoned` 补设 |
| T114 | 单锁 | 强化 | 原异常类型与 `__context__` 不变；`_safe_log` 被调用 |
| T114-b | 单锁 | 扩充 | True→`done`；False→`skipped` |
| T114-c | 单锁 | 新增 | fence 拒绝释放时输出 `critical` |
| T115 | 单锁 | 保留 | `cancel_current` 返回 False；`Event.set` 调用 0 次 |
| T116 | 单锁 | 保留 | 旧 Event 不影响新一轮 |
| T117-a | 单锁 | 修订 | 7 个直接锁内调用点（M-1…M-7）迁移后，所有日志调用时 `held is False` |
| T117-b | 单锁 | 修订 | 3 个间接锁内调用点（M-8…M-10）迁移后，同上 |
| T118 | 单锁 | 保留 | `finally` 阶段让 logger 抛；`_launch_and_settle` 原异常原样传播 |
| T119 | 单锁 | 保留 | `_fence_set_locked` 纯状态；连续两次第二次返回 None |

**主测试集**：T103-A/B/C、T111–T119（除缺陷复刻）。**缺陷复刻集**：T103-REG、T103-C-neg。

---

## 十三、R13 问题关闭状态

| R13 问题 | R14 关闭证据 | 状态 |
|---|---|---|
| P0-1 T103-C-neg 无效 | §2.2：变体不触碰 `self._lock`；§2.5：同一测试体，N-1/N-2 区分 | 关闭 |
| P1-1 T103-REG 缺伪代码 | §3.4：Event 契约表 + 9 步 + 全部超时断言 | 关闭 |
| P1-2 `_release_if_owner` 契约冲突 | §5.2 D7 = bool；§5.4 六处同步 | 关闭 |
| P1-3 日志计数错误 | §4.2：10 调用点 / 8 函数；§4.7 八处同步 | 关闭 |
| P1-4 T103-A 调度依赖 | §3.3：`fence_at_publish_exit` 锁内读 + `a_done` 顺序约束 | 关闭 |
| P1-5 T112 缺注入伪代码 | §6.2：`orig_setattr` 预取 + 一次性开关 + `calls` + monkeypatch 复原 | 关闭 |

---

## 十四、本轮边界与工作区

- **只新增**本文件 `docs/reports/F4_B2_B1_TECH_DESIGN_R14.md`；
- 未修改 `app/` 下任何源码、`tests/` 下任何文件、其他既有设计文档；
- 未覆盖 R8–R13（行数：R8 1245 / R9 986 / R10 1171 / R11 710 / R12 854 / R13 882）；
- 未执行 Git 写操作；未启动真实进程；未安装依赖；未进入 B2-B 编码；
- 文中所有伪代码均为**设计**，不是已实现或已通过的测试。

---

## 十五、停

R14 文档已完成。**等待人工独立评审，不自行宣布通过，不进入 B2-B。**
