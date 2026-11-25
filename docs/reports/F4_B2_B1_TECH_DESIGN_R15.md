# F4-B2-B1 技术设计 R15：锁与身份验证架构优化（R14 独立评审定点修订）

> 状态：**设计草案，等待人工独立评审。** 本轮只写文档：不改 `app/`、不改 `tests/`、不动 R8–R14。
> 修订对象：`docs/reports/F4_B2_B1_TECH_DESIGN_R14.md`
> 基线：分支 `feature/p1.3-provider-manager`，HEAD `bd5784a`；`app/projects/command_runs/service.py` 848 行（只读核对）。

---

## 〇、R14 → R15 修改点对照表

| # | R14 的问题 | R15 的修订 | 位置 |
|---|---|---|---|
| 1 | **P0-1** T103-REG：`a_release.set()` 只表示“允许 A 继续”，不能证明 `replica.publish("A")` 已完成；随后 `gate_b.set()` 让 B 写 F 时，A 可能尚未发布 —— 测出的“F 在 A 之后”是**推断**而非**证明** | 增加 `a_published`：**由 A 线程在 `publish("A")` 返回后自己置位**；主线程必须等 `a_published` 才能放 B；B 写 F 后（`b_fenced`）才放 A2 的 Gate。建立显式偏序 `A Gate → A 发布完成 → B 写 F → A2 Gate → A2 发布` | §二 |
| 2 | **P0-2** T103-C-neg：`b_thread.start()` 后就等 `b_fence_written`，不能证明 B 已执行到 fence 写入；且“`b_fence_written` 未置位”被直接解释为“B 被锁挡住” | 引入 **B 进入握手**（`b_entered`，B 线程第一行置位）与“B 已返回”信号分开；正确实现与变体用**同一协议**；超时不解释为“被锁阻塞”，而记录为 `UNKNOWN`，测试降级为 **`x-fail`（非确定性证据）**；重检 N-1/N-2 | §三 |
| 3 | **P0-3** 线程辅助函数接口不一致：`_call` 在 §3.2 定义成 `_call(fn, *args)` 却用 `box` 全局；T103-C 里 `captured_a`/`captured_b` 未定义 | 统一签名 `_call(box, fn, *args, **kwargs)`；全文只有一个调用形状；改用 `box_a, box_b = ResultBox(), ResultBox()`；给出全文 `_call` 调用点清单 | §四 |
| 4 | **P1-1** `_wait()` 被调用但从未定义 | 定义 `_wait(event, name)`：统一 `WAIT` 超时、超时 `pytest.fail`、先置 `abort` 再 fail、保证后台线程可退出 | §五 |
| 5 | **P1-2** `b_fence_written` 在变体里被引用但不在作用域 | 用**闭包工厂** `_make_variant(events)` 把 Event 显式注入；完整展示变体构造与注入；给出“无自由变量”检查 | §六 |
| 6 | **P1-3** 锁内日志三个口径未分开 | 统一为：**调用点 10 / 函数 8 / 锁内动态调用入口 11**；`_project_root()` 的 **2 个**锁内入口分别计数（`authorize:330`、`start_run:496`）；迁移清单仍 10 项，测试须覆盖两个入口 | §七 |
| 7 | **P1-4** `_release_quietly` 把所有 `PlanStateError` 都归为 fence 拒绝 | 按 `error.code == CODE_SERVICE_POISONED` 精确分类：fence 拒绝 / 普通释放异常两类；同步行为表、日志分类、T114、调用图 | §八 |
| 8 | 一致性 | 辅助函数、变量、返回值契约全文重检；风险表、决策表、测试矩阵、关闭表更新；`[C]`/`[D]`/`[U]` 标注 | §九–§十三 |

---

## 一、R14 测试代码的静态缺陷清单（修订依据）

> 本节是“修改前言”，逐条指向 R14 的具体行号，便于评审核对。**以下均为对 R14 文档的阅读结论，不是运行结果。**

| 编号 | R14 位置 | 缺陷 | 后果 |
|---|---|---|---|
| D-1 | R14 §3.4 测试体 | `a_release.set()` 后立刻 `gate_b.set()`；A 是否已发布未知 | `fence_write_seq == 1` 可能被“A 尚未发布”满足，断言假绿 |
| D-2 | R14 §2.5 | `captured_a`、`captured_b` 从未定义 | 测试无法运行（`NameError`） |
| D-3 | R14 §3.2 | `def _call(fn, *args, **kwargs)` 体内使用未声明的 `box` | `NameError`；且与调用点 `_call(box, fn, ...)` 形状不符 |
| D-4 | R14 §3.4 | `_wait(...)` 从未定义 | `NameError` |
| D-5 | R14 §2.5 变体 | `_r11_shaped_mark_poisoned` 体内 `b_fence_written.set()`，但 `b_fence_written` 定义在另一个函数的作用域 | 变体注入后 `NameError`；变体会因异常而非因“缺陷”变红 —— **假阴性** |
| D-6 | R14 §2.3 步④ / §2.5 | `b_thread.start()` 后直接等 `b_fence_written(2.0)`；未确认 B 已进入函数体 | 无法区分“B 被锁挡住”与“B 尚未被调度” |
| D-7 | R14 §4.4 | 锁内路径写“10 条”，但 `_project_root` 有两个锁内入口 | 计数口径混用 |
| D-8 | R14 §5.3 | `except PlanStateError` 一律记 `("fenced", code)` | 非 fence 的 `PlanStateError` 被误报为 fence 拒绝 |

---

## 二、P0-1：T103-REG 的确定性时序

### 2.1 问题

R14 §3.4 的执行段：

```python
assert a_gated.wait(WAIT), "reg-A 未通过 gate"
a_release.set()                        # ← 只是“允许 A 继续”
assert b_in_window.wait(WAIT), "reg-B 未进入窗口"
assert a2_gated.wait(WAIT),   "reg-A2 未通过 gate"
gate_b.set()                           # ← 此时 A 可能还没 publish("A")
```

`a_release.set()` 只能证明**主线程放行了 A**，不能证明 A 已经执行 `replica.publish("A")`。断言 `fence_write_seq == 1`（F 写于下标 1）要求 `publish_seqs == ["A"]` 的长度在 F 写入时恰为 1；若 A 尚未 append，长度是 0 —— 断言会失败（红），**但失败的原因与缺陷无关**，只是时序没搭好。更糟的情形是：B 写 F 时 A 刚好也在写列表，结果取决于列表操作的原子性，测试结论不可复现。

**根本问题**：R14 用“主线程已发出许可”代替“工作线程已完成动作”。许可 ≠ 完成。

### 2.2 修订后的偏序

必须显式建立并**逐段等待**：

```text
A Gate  →  A 发布完成  →  B 写入 Fence  →  A2 Gate  →  A2 发布
   ↑            ↑              ↑              ↑            ↑
a_gated    a_published      b_fenced      a2_gated     a2_release
```

每一段的主线程等待点：

| 段 | 主线程等待 | 只有该等待返回 True 才允许的下一步 |
|---|---|---|
| A Gate 完成 | `a_gated.wait(WAIT)` | `a_release.set()` |
| A 发布完成 | **`a_published.wait(WAIT)`** | `gate_b.set()`（放 B 写 F） |
| B 写入 Fence | `b_fenced.wait(WAIT)` | `a2_release` 所依赖的 `b_in_window` 已经由同一步覆盖；允许 A2 Gate |
| A2 Gate 完成 | `a2_gated.wait(WAIT)` | `a2_release.set()` |
| A2 发布完成 | `a2_published.wait(WAIT)` | 进入断言 |

### 2.3 关键改动：`a_published` 由 A 自己置位

```python
    def thread_a():
        try:
            ok = replica.apply("A")               # ① Gate（F=False）
            assert ok == "A"
            a_gated.set()                         # ② 主线程可放行
            _wait(a_release, "a_release")         # ③ 等主线程许可
            replica.publish("A")                  # ④ 发布
            a_published.set()                     # ⑤ ★ A 发布完成后自己置位
        except BaseException as e:
            boxes["a"].set_exception(e)
            return
        boxes["a"].set_result("A")
```

`a_published` 的语义是**“`publish("A")` 这一行已经返回”**，由执行它的那个线程置位 —— 这才是“完成”，不是“许可”。

### 2.4 为什么这仍然是合法的回归测试

- 复刻的 `publish()` 是 `list.append`，无锁；`a_published.set()` 在其后，`Event.set` 有内部锁与内存屏障，保证主线程看到 `a_published` 为 True 时 `publish_seqs` 已包含 `"A"`。
- B 在 `b_in_window.set()` 之后被 `gate_b` 拦住，直到主线程确认 `a_published`；因此 **B 写 F 时 `publish_seqs == ["A"]` 是确定的**。
- A2 在 `a2_gated` 之后被 `a2_release` 拦住；主线程确认 `b_fenced` 后才放行，因此 **A2 发布时 F 已是 True 是确定的**。
- 全流程无 `sleep()`，无“等一会看看”的轮询。

### 2.5 完整伪代码（T103-REG，R15 版）

```python
def test_t103_reg_r11_defect_reproducible():
    """R11 双锁复刻的确定性回归：F 在 A 发布之后、A2 发布之前写入。"""
    replica = _R11DoubleLockReplica()

    a_gated      = threading.Event()   # set: thread_a（Gate 通过后）
    a_release    = threading.Event()   # set: 主线程；wait: thread_a
    a_published  = threading.Event()   # set: thread_a（publish 返回后）★
    b_in_window  = threading.Event()   # set: mark_with_window（退出服务锁后）
    gate_b       = threading.Event()   # set: 主线程；wait: mark_with_window
    b_fenced     = threading.Event()   # set: mark_with_window（F 写入后）
    a2_gated     = threading.Event()   # set: thread_a2（Gate 通过后）
    a2_release   = threading.Event()   # set: 主线程；wait: thread_a2
    a2_published = threading.Event()   # set: thread_a2（publish 返回后）★

    boxes = {"a": ResultBox(), "b": ResultBox(), "a2": ResultBox()}

    def thread_a():
        try:
            assert replica.apply("A") == "A"
            a_gated.set()
            _wait(a_release, "a_release")
            replica.publish("A")
            a_published.set()
        except BaseException as error:
            boxes["a"].set_exception(error)
            return
        boxes["a"].set_result("A")

    def thread_b():
        _wait(a_published, "a_published")          # ★ 等 A 真正发布完成
        try:
            replica.mark_poisoned_failed()
        except BaseException as error:
            boxes["b"].set_exception(error)
            return
        boxes["b"].set_result("B")

    def thread_a2():
        _wait(b_in_window, "b_in_window")
        try:
            assert replica.apply("A2") == "A2"     # Gate：此处 F 仍为 False
            a2_gated.set()
            _wait(a2_release, "a2_release")        # 主线程确认 b_fenced 后才放行
            replica.publish("A2")
            a2_published.set()
        except BaseException as error:
            boxes["a2"].set_exception(error)
            return
        boxes["a2"].set_result("A2")

    def mark_with_window():
        with replica.lock:
            pass                                   # poison 发布失败
        b_in_window.set()                          # 已退锁；F 未写
        _wait(gate_b, "gate_b")                    # ★ 主线程已确认 a_published
        with replica.fence_lock:
            replica.poison_fence = True
        replica.fence_write_seq = len(replica.publish_seqs)
        b_fenced.set()

    replica.mark_poisoned_failed = mark_with_window

    a  = threading.Thread(name="reg-A",  daemon=True, target=thread_a)
    b  = threading.Thread(name="reg-B",  daemon=True, target=thread_b)
    a2 = threading.Thread(name="reg-A2", daemon=True, target=thread_a2)
    _start([a, b, a2])

    # ---- 建立偏序，逐段确认 ----
    assert a_gated.wait(WAIT),     "reg-A 未通过 Gate"
    a_release.set()
    assert a_published.wait(WAIT), "reg-A 未完成发布：B 不得写 fence"      # ★ P0-1
    gate_b.set()
    assert b_fenced.wait(WAIT),    "reg-B 未写入 fence"
    assert b_in_window.wait(WAIT), "reg-B 未进入窗口"
    assert a2_gated.wait(WAIT),    "reg-A2 未通过 Gate"
    a2_release.set()
    assert a2_published.wait(WAIT), "reg-A2 未完成发布"
    _join_all([a, b, a2])

    # ---- 断言 ----
    assert boxes["a"].result_or_exception()  == "A"
    assert boxes["b"].result_or_exception()  == "B"
    assert boxes["a2"].result_or_exception() == "A2"
    assert replica.publish_seqs == ["A", "A2"], "复刻应发布两次"
    assert replica.fence_write_seq == 1,        "F 必须在 A 之后、A2 之前写入"
    assert replica.poison_fence is True
```

> `b_in_window.wait(WAIT)` 放在 `b_fenced` 之后检查：`b_in_window` 先于 `b_fenced` 置位，等待时它已置位，因此不会拖慢；保留它是为了在“B 从未进入窗口”时报出准确原因。

### 2.6 Event 契约表（T103-REG）

| Event | 创建 | 设置者 | 等待者 | 超时 | 超时处理 |
|---|---|---|---|---|---|
| `a_gated` | 测试体内 | `thread_a`（Gate 后） | 主线程 | `WAIT` | `_fail_and_release` → fail |
| `a_release` | 测试体内 | 主线程 | `thread_a` | `WAIT` | `_wait` 内 fail |
| `a_published` | 测试体内 | `thread_a`（`publish` 返回后） | `thread_b`、主线程 | `WAIT` | `_wait` 内 fail |
| `b_in_window` | 测试体内 | `mark_with_window` | `thread_a2`、主线程 | `WAIT` | `_wait` 内 fail |
| `gate_b` | 测试体内 | 主线程 | `mark_with_window` | `WAIT` | `_wait` 内 fail |
| `b_fenced` | 测试体内 | `mark_with_window` | 主线程 | `WAIT` | `_fail_and_release` → fail |
| `a2_gated` | 测试体内 | `thread_a2`（Gate 后） | 主线程 | `WAIT` | `_fail_and_release` → fail |
| `a2_release` | 测试体内 | 主线程 | `thread_a2` | `WAIT` | `_wait` 内 fail |
| `a2_published` | 测试体内 | `thread_a2`（`publish` 返回后） | 主线程 | `WAIT` | `_fail_and_release` → fail |

**规则**：所有 Event 只被一个线程 `set()`；生产复刻代码不 `set()` 任何测试 Event；主线程只 `set()` 许可类 Event（`a_release`、`gate_b`、`a2_release`）。

---

## 三、P0-2：T103-C 与 T103-C-neg 的确定性

### 3.1 问题

R14 §2.5：

```python
b_thread.start()
observed["b_observed_fence_before_release"] = b_fence_written.wait(2.0)
```

三处缺陷：

1. **`start()` ≠ 已执行**。`b_thread.start()` 只表示线程被创建，B 可能还没被调度到。此时 `b_fence_written.wait(2.0)` 返回 False 是“B 还没跑”，不是“B 被锁挡住”。
2. **把超时解释成阻塞**。N-1 断言 `b_observed_fence_before_release is False`（即 2 秒内没写）——正确实现下确实会因为锁阻塞而成立，但同一观测在“B 被调度延迟 2 秒以上”时也成立。**测例无法区分“被锁挡住”与“没被运行”。**
3. **正确实现与变体的握手不同**。变体没有 `with self._lock`，`b_fence_written` 会很快置位；这看似区分了两种情况，但若变体的线程启动较慢，测试也会（错误地）变得与正确实现一致。

> 结论：R14 的 N-1 **不是确定性证据**。R15 必须要么补齐握手，要么降低结论。

### 3.2 R15 的握手协议（两侧相同）

引入 **`b_entered`**：B 线程体的**第一条语句**置位，表示“B 已开始执行”。它与“是否拿到锁”无关。

```text
主线程: a_paused.wait(WAIT)          # A 已到达 _publish 包装器、仍持锁
主线程: b_thread.start()
B:      b_entered.set()              # ★ 第一条语句
B:      正确实现 → 阻塞在 with self._lock
        阴性变体 → 直接写 F
主线程: b_observed = b_fence_written.wait(WINDOW)   # 2s 观测窗
主线程: a_may_publish.set()          # 放行 A
```

`b_entered` 证明 B **已进入函数体**；`b_fence_written` 证明 B **完成了 fence 写入**。两者都不是调度推断。

**仍然存在的不确定性**：`b_entered` 置位之后、B 执行到 `with self._lock` 之前，B 可能被抢占超过 2 秒。因此：

| 观测结果 | 正确实现下的含义 | 变体下的含义 | 结论强度 |
|---|---|---|---|
| `b_observed is True` 且 `b_fence_written` 在 `A 发布前`置位 | 不可能（B 必阻塞） | 缺陷被触发 | **强证据**（红） |
| `b_observed is False` 且 `b_entered is True` | B 已进入、未写完 | 不应出现 | **弱证据**（见 3.4） |
| `b_entered is False`（超时） | B 未被调度 | B 未被调度 | **无证据** → `xfail` / 降级 |

### 3.3 N-1 / N-2 的重新审视

R15 将两条断言拆成“**必要条件**”与“**充分证据**”：

| # | 断言 | 类别 | 正确实现 | 变体 |
|---|---|---|---|---|
| N-1a | `b_entered.is_set() is True`（在 `a_paused` 之后 2s 内） | 前提 | 必须成立 | 必须成立 |
| N-1b | `b_observed is False`（`b_fence_written` 在放行 A 前未置位） | 必要条件，**不充分** | 成立 | 不成立（强红） |
| N-2 | `fence_at_publish_exit is False`（A 赋值完成、**锁内**读） | **充分证据** | 成立 | 不成立（强红） |

**关键结论（R15 的降级说明）**：

- **N-2 是唯一不依赖调度的性质断言**：它在 A 持锁的赋值完成瞬间读取 `F`，此时若变体已写 F，则 N-2 必为 True（红）；正确实现下 B 从未越过锁，故 N-2 必为 False（绿）。这条不依赖 B 是否被调度，因为 A 的读取发生在 `a_may_publish` 放行之前、B 已被 `b_entered` 确认进入 —— 但**即使 B 完全没跑**，N-2 在变体上也会是 False（绿），所以 **N-2 单独不能证明变体缺陷**。
- **N-1b 是抓变体缺陷的断言**：变体不等锁，在 `b_entered` 之后必写 F。若 B 被调度延迟，N-1b 可能误绿 —— **这就是 R14 无法证明确定性的地方**。
- **R15 的诚实结论**：T103-C-neg 的“变红”依赖 B 被调度到；测试**不能**声称确定性覆盖。R15 将其标记为 **`@pytest.mark.nondeterministic`**，并在测试文档中写明：“本测例在 B 未能于 `WINDOW` 内被调度时，会因 N-1b 误绿而漏检；完整证明由 T103-REG（确定性复刻）与 Properties B 提供。”

### 3.4 降级机制（超时不解释为阻塞）

```python
b_entered_seen = b_entered.wait(WINDOW)
if not b_entered_seen:
    pytest.skip("T103-C-neg：B 未在观测窗内被调度，本次结果不构成证据")
```

- **正确实现**：`b_entered` 必置位（B 只需进入函数体，不依赖锁），故 skip 几乎不发生；若发生，说明机器极端繁忙 —— skip 是诚实选择。
- **变体**：同上。skip 时测试既不红也不绿，**不会伪造证据**。
- **禁止**：`if not seen: pass`（继续跑，然后断言“未写 F” —— 那就是 R14 的错误）。

### 3.5 完整伪代码（T103-C / T103-C-neg 共用测试体）

**唯一测试体** `_run_t103_c(svc, monkeypatch, fence_event)`：`fence_event` 由调用方注入，正确实现传“`_fence_set_locked` 包装器置位的 Event”，变体传“变体自己置位的 Event”。测试体本身**不含任何实现分支**。

```python
def _run_t103_c(svc, monkeypatch, fence_event):
    """唯一测试体：正确实现与变体共用；差异只经 fence_event 注入。"""
    a_paused      = threading.Event()   # set: A 的 _publish 包装器；wait: 主线程
    a_may_publish = threading.Event()   # set: 主线程；wait: A 的 _publish 包装器
    b_entered     = threading.Event()   # set: B 线程第一条语句；wait: 主线程
    seq = itertools.count(1)
    observed = {"a_read_false": None, "a_publish_seq": None,
                "fence_at_publish_exit": None, "b_entered": False,
                "b_observed": False, "a_outcome": None, "b_outcome": None,
                "final_fence": False, "plan_ids": ()}
    state = {"first": True}

    original_publish = svc._publish

    def publish_wrapper(new):
        if state["first"]:
            observed["a_read_false"] = (svc._fence.poison_fence is False)
            a_paused.set()                                   # A 已持锁、未赋值
            _wait(a_may_publish, "a_may_publish")            # 主线程放行
        original_publish(new)                                # 受保护赋值
        if state["first"]:
            state["first"] = False
            observed["a_publish_seq"] = next(seq)
            observed["fence_at_publish_exit"] = svc._fence.poison_fence  # 锁内读

    monkeypatch.setattr(svc, "_publish", publish_wrapper)

    box_a, box_b = ResultBox(), ResultBox()

    def thread_a():
        _call(box_a, svc.create_plan, _make_request())

    def thread_b():
        b_entered.set()                                      # ★ 第一条语句，先于任何锁操作
        _call(box_b, svc._mark_poisoned, "t103c")

    a_thread = threading.Thread(name="t103c-A", daemon=True, target=thread_a)
    b_thread = threading.Thread(name="t103c-B", daemon=True, target=thread_b)

    a_thread.start()
    if not a_paused.wait(WAIT):
        a_may_publish.set()
        _join_all([a_thread])
        pytest.fail("A 未到达发布前缀：疑似死锁")

    b_thread.start()
    observed["b_entered"] = b_entered.wait(WINDOW)
    if not observed["b_entered"]:
        a_may_publish.set()
        _join_all([a_thread, b_thread])
        pytest.skip("T103-C：B 未在观测窗内被调度，本次结果不构成证据")

    observed["b_observed"] = fence_event.wait(WINDOW)        # 弱信号，见 §3.3
    a_may_publish.set()
    _join_all([a_thread, b_thread])

    observed["a_outcome"] = box_a.result_or_exception()
    observed["b_outcome"] = box_b.result_or_exception()
    observed["final_fence"] = _fence_state(svc)
    observed["plan_ids"] = tuple(p.plan_id for p in svc.open_plans())
    return observed
```

**两个用例（差异只在注入）：**

```python
def test_t103_c_interleaving_not_constructible(svc, monkeypatch):
    """正确实现：A 的受保护赋值完成时 F 必须仍为 False。"""
    fence_event = threading.Event()
    _install_fence_hooks(svc, monkeypatch, fence_event)       # 见 §6.3
    observed = _run_t103_c(svc, monkeypatch, fence_event)

    assert observed["a_read_false"] is True
    assert observed["a_publish_seq"] is not None
    assert observed["fence_at_publish_exit"] is False, \
        "A 赋值完成时 F 已置位：检查与发布之间被插入 fence（违反性质 B）"
    assert isinstance(observed["a_outcome"], CommandPlan)
    assert observed["a_outcome"].plan_id in observed["plan_ids"]
    assert observed["b_outcome"] is True
    assert observed["final_fence"] is True


@pytest.mark.nondeterministic
def test_t103_c_neg_r11_shaped_variant(svc, monkeypatch):
    """阴性对照：锁外写 F 的变体。

    本测例的“变红”依赖 B 在观测窗内被调度；N-1b 在 B 未被调度时会误绿，
    故标记 nondeterministic。确定性证据由 T103-REG 与 Properties B 提供。
    """
    fence_event = threading.Event()
    _install_variant(svc, monkeypatch, fence_event)           # 见 §6.2
    observed = _run_t103_c(svc, monkeypatch, fence_event)

    assert observed["b_observed"] is True, \
        "变体应在 A 放行前完成 fence 写入（失败即说明 B 未被调度，本测例无证据）"
    assert observed["fence_at_publish_exit"] is True, \
        "变体上 A 赋值完成时 F 应为 True（缺陷被复现）"
    assert isinstance(observed["a_outcome"], CommandPlan), \
        "变体上 A 仍应发布成功（gate 已通过、fence 后置）"
```

**必须明确的三个事实**：

| # | 事实 |
|---|---|
| 1 | `_run_t103_c` 内**没有** `if variant` 分支；两种实现的全部差异通过 `fence_event` 的注入方体现 |
| 2 | 变体用例的两条断言是**红状断言**（`is True`）：它们成立才说明缺陷被复现；因此该用例在 pytest 中是“期望通过”的（测试的是变体行为符合 R11 缺陷形状）。若要把它写成“期望失败”，需改为 `pytest.raises(AssertionError)` 包住 `fence_at_publish_exit is False` —— R15 采用前一种（更直白），并在报告中标明其语义 |
| 3 | 变体的 `_mark_poisoned` 永不抛异常，`b_outcome` 为 `False`；正确实现为 `True`。该差异**不**作为断言（否则就引入实现分支），只记录在 `observed` 中供人工诊断 |

### 3.6 边界声明（必须与测试一起提交）

| # | 声明 |
|---|---|
| 1 | T103-C（正确实现）的性质断言 N-2 **不依赖 B 是否被调度**；N-1b 是弱信号，仅作补充。 |
| 2 | T103-C-neg（变体）的“变红”**依赖 B 被调度**；R15 不再声称确定性，标记 `nondeterministic` 并在文档写明漏检条件。 |
| 3 | 变体复刻的是 R11 的 fence 写入形状，不是完整 `_mark_poisoned`。 |
| 4 | “正确实现上变绿”只证明本设计在可构造的交错上不可被打穿；不可构造性的完整证明由 R12 §5 性质 B 承担。 |

---

## 四、P0-3：统一线程辅助函数接口

### 4.1 唯一签名

```python
def _call(box, fn, *args, **kwargs):
    """线程体：把返回值或异常装进 box，绝不吞掉。"""
    try:
        box.set_result(fn(*args, **kwargs))
    except BaseException as error:      # 线程边界：任何异常都要带出来
        box.set_exception(error)
```

**规则**：

| # | 规则 |
|---|---|
| H-1 | `_call` 的第一个参数**永远是** `ResultBox`；第二个是目标可调用对象 |
| H-2 | 线程体内**禁止**直接调用被测方法然后 `return`（不允许“返回值模式”） |
| H-3 | 线程体内允许在 `_call` 前后做**只读**操作（如 `b_entered.set()`），但被测调用必须经 `_call` |
| H-4 | 每次 `_call` 必须带独立的 `ResultBox`；不得两个线程共用一个 box |
| H-5 | box 的结果只在所有 join 完成之后读取 |

### 4.2 全文 `_call` 调用点清单（R15 文档内自检）

| 位置 | 调用形状 | 目标 |
|---|---|---|
| §2.5 `thread_a` | （直接调用 + `boxes["a"].set_result`） | 复刻，非 `svc` 方法 → 不适用 H-2，见 H-6 |
| §3.5 `thread_a` | `_call(box_a, svc.create_plan, _make_request())` | `svc.create_plan` |
| §3.5 `thread_b` | `_call(box_b, svc._mark_poisoned, "t103c")` | `svc._mark_poisoned` |
| §六 `thread_b`（变体） | `_call(box_b, svc._mark_poisoned, "t103c")` | 变体替换后的 `_mark_poisoned` |
| §十 T103-A | `_call(box_a, svc.create_plan, _make_request())` / `_call(box_b, svc._mark_poisoned, "t103a")` | 同 |

> **H-6**：T103-REG 测的是**复刻对象**（普通 Python 对象，不是生产服务），其 `apply/publish` 需要顺序观测（`a_gated`、`a_published`），因此允许显式 `boxes["a"].set_result(...)` 写在 `try/except` 里。这不违反 H-2 的意图（H-2 约束的是 `svc` 方法的调用），但 R15 明确：**该写法只用于复刻测试，不用于生产服务测试**。所有生产服务测试一律 `_call(box, fn, ...)`。

### 4.3 R14 的两处错误

| R14 位置 | 错误 | R15 修复 |
|---|---|---|
| §3.2 | `def _call(fn, *args, **kwargs)` 体内用 `box`（未定义） | 签名改为 `_call(box, fn, ...)`；删除对全局 `box` 的依赖 |
| §2.5 | `captured_a`、`captured_b` 未定义 | 改为 `box_a, box_b = ResultBox(), ResultBox()`，并在测试体开头声明 |

---

## 五、P1-1：补齐 `_wait()`

### 5.1 定义

```python
WAIT = 5.0

class _TestAborted(BaseException):
    """测试失败时的退出信号：由 _wait 抛出，被线程体捕获后写入 box。"""

_ABORT = threading.Event()

def _release_all_events():
    """测试即将失败：让所有仍在 _wait 中的工作线程尽快退出。"""
    _ABORT.set()

def _wait(event, name):
    """工作线程等待主线程许可；超时则释放其它等待者并让测试失败。"""
    if event.wait(WAIT):
        return
    _release_all_events()
    pytest.fail(f"{name} 未在 {WAIT}s 内被置位：疑似死锁或前提不成立")
```

**要点**：

| # | 要点 |
|---|---|
| W-1 | 超时必须让测试**失败**，不得返回、不得继续 |
| W-2 | 失败前先 `_release_all_events()`，让其它在 `_wait` 中的工作线程收到 `_ABORT` 并退出，避免留下无法结束的线程 |
| W-3 | 所有 `_wait` 使用统一常量 `WAIT`；观测窗口用 `WINDOW`，且观测窗口**不**用 `_wait`（它的超时是合法结果） |
| W-4 | `_wait` 只在**工作线程**内使用；主线程等待用显式 `assert ev.wait(WAIT)` / `if not ev.wait(WAIT): pytest.fail(...)`，以便附加诊断 |

### 5.2 后台线程退出机制

```python
def _wait(event, name):
    """R15 最终版：等待许可，同时响应中止信号。"""
    deadline = time.monotonic() + WAIT
    while True:
        if event.wait(0.05):
            return
        if _ABORT.is_set():
            raise _TestAborted(name)          # 线程体捕获后写入 box 并正常结束
        if time.monotonic() >= deadline:
            _release_all_events()
            pytest.fail(f"{name} 未在 {WAIT}s 内被置位：疑似死锁或前提不成立")
```

- 工作线程在 `_wait` 内以 50ms 间隔检查 `_ABORT`（仅用于**退出**，不参与同步语义）；
- `_TestAborted` 继承 `BaseException`，因此不会被 `except Exception` 误吞；线程体的 `except BaseException` 把它写入 box，线程正常结束；
- 测试结束前 `_join_all` 对每个线程 `join(WAIT)` 并断言 `not is_alive()`；仍存活则 `pytest.fail` 并列出线程名 —— 这是 **R-TEST-HANG** 的最后一道防线。

### 5.3 R14 的缺失

R14 §3.4 调用 `_wait(a_release, "a_release")` 但全文未定义该函数 → `NameError`。R15 定义于此节，所有测试体统一使用。

---

## 六、P1-2：`b_fence_written` 的传递

### 6.1 问题

R14 §2.2 的变体定义在模块级文档中：

```python
def _r11_shaped_mark_poisoned(self, reason):
    self._fence.poison_fence = True
    b_fence_written.set()          # ← 自由变量，定义在别的函数里
```

注入到 `svc` 后，调用时 `NameError: name 'b_fence_written' is not defined`。变体会**因异常而非因缺陷**变红 —— 假阴性。

### 6.2 修复：闭包工厂

```python
def _make_r11_shaped_mark_poisoned(fence_written):
    """工厂：把 Event 显式注入，返回一个无自由变量的替换实现。"""
    def variant(self, reason):
        # R11 形状：fence 写入不需要、也不获取 self._lock
        self._fence.poison_fence = True
        if fence_written is not None:
            fence_written.set()
        return False
    return variant


def _install_variant(svc, monkeypatch, fence_written):
    monkeypatch.setattr(svc, "_mark_poisoned",
                        _make_r11_shaped_mark_poisoned(fence_written))
```

**自由变量检查**（编码阶段以 `python -c "import ast..."` 静态扫描）：变体的 `__code__.co_freevars` 只允许是 `fence_written`（由工厂捕获），**不得**包含任何测试局部变量。

### 6.3 正确实现的 `b_fence_written` 来源

正确实现没有“锁外写 F 的代码”，因此 `b_fence_written` 由 `_fence_set_locked` 的测试包装器置位：

```python
def _install_fence_hooks(svc, monkeypatch, fence_event):
    original = svc._fence_set_locked

    def wrapped(reason):
        outcome = original(reason)          # 纯状态写
        if outcome is not None:             # 只有真正写入才置位
            fence_event.set()
        return outcome

    monkeypatch.setattr(svc, "_fence_set_locked", wrapped)
```

> **注意**：正确实现下 B 阻塞在 `with self._lock`，`_fence_set_locked` 在 A 放行、B 拿到锁后才被调用 —— 因此 `b_fence_written` 在 `observed["b_observed"] = b_fence_written.wait(WINDOW)` 的窗口内**不会**置位。这正是 N-1b 的判定依据。

### 6.4 完整注入过程

注入由**调用方**完成，测试体 `_run_t103_c` 只接收一个 `fence_event` 参数，不关心它的来源：

```python
# 正确实现：由 _fence_set_locked 包装器置位
fence_event = threading.Event()
_install_fence_hooks(svc, monkeypatch, fence_event)          # §6.3
observed = _run_t103_c(svc, monkeypatch, fence_event)        # §3.5

# 阴性变体：由变体自己置位
fence_event = threading.Event()
_install_variant(svc, monkeypatch, fence_event)              # §6.2
observed = _run_t103_c(svc, monkeypatch, fence_event)        # 同一测试体
```

`_run_t103_c` 内部不再区分实现，只读 `observed`。**唯一的差异是 `svc` 上注入的是什么。**

**注入位置的语义差异（必须说明）**：

| 实现 | 注入对象 | `fence_event` 何时置位 | 是否在锁内 |
|---|---|---|---|
| 正确实现 | `svc._fence_set_locked`（方法） | B 拿到 `self._lock`、poison 发布失败后，`_fence_set_locked` 真正写入时 | 是（B 持锁） |
| 阴性变体 | `svc._mark_poisoned`（整体替换） | 变体的 `self._fence.poison_fence = True` 之后，**不持锁** | 否 |

因此 `fence_event` 在两侧的“含义”相同（= fence 已被写入），但“时序位置”不同 —— 这正是被测的缺陷面。

---

## 七、P1-3：锁内日志统计的三个口径

### 7.1 三个数字

| 口径 | 数值 | 明细 |
|---|---|---|
| **日志调用点** | **10** | 源码中出现在锁内或经锁内路径的 `logger.*` 语句 |
| **涉及函数** | **8** | 见下表“函数”列去重 |
| **锁内动态调用入口** | **11** | 每个“入口函数 → 调用点”的组合；`_project_root()` 有 **2 个**锁内入口 |

### 7.2 逐点表（调用点 × 锁内入口）

**计数定义**：一个“锁内动态调用入口”= 一个 (调用点, 进入该调用点的锁内入口) 组合。同一调用点若有两条互不相同的锁内调用链，计两次。

| # | 调用点 | 函数 | 锁内入口 A | 锁内入口 B | 入口数 |
|---|---|---|---|---|---|
| 1 | `:232` | `create_plan` | `create_plan` 公共方法体（`:221` 的 `with`） | — | 1 |
| 2 | `:342` | `authorize` | `authorize` 公共方法体（`:317` 的 `with`） | — | 1 |
| 3 | `:355` | `authorize` | 同上 | — | 1 |
| 4 | `:369` | `authorize` | 同上 | — | 1 |
| 5 | `:434` | `edit_args` | `edit_args` 公共方法体（`:407` 的 `with`） | — | 1 |
| 6 | `:487` | `start_run` | `start_run` 公共方法体（`:470` 的 `with`） | — | 1 |
| 7 | `:596` | `finish_run` | `finish_run` 公共方法体（`:571` 的 `with`） | `start_run:545`（`:544` 的 `with` 内调用） | **2** |
| 8 | `:694` | `_project_root` | **`authorize:330`** | **`start_run:496`** | **2** |
| 9 | `:769` | `_expire_previous_authorization` | `authorize:364` | — | 1 |
| 10 | `:844` | `_git_config_reasons` | `_check_target_before_start:824` ← `start_run:499` | — | 1 |
| | | | | **合计** | **11** |

**逐项核对**：

| 核对点 | 结论 | 证据 |
|---|---|---|
| `:232` 是否还有第二个锁内入口 | **没有**。`edit_args`（`:407-436`）不调用 `create_plan`；`propose:263` 调用 `create_plan`，但 `propose` 本身**不持锁**（`for` 循环在锁外） | §7.3 grep 无 `edit_args` → `create_plan` 的调用 |
| `:694` 有几个锁内入口 | **2 个**：`authorize:330`、`start_run:496`；另有 `create_plan:220` 为**锁外**，不计 | §7.3 |
| `:596` 有几个锁内入口 | **2 个**：`finish_run` 公共入口、`start_run:545`（在 `:544` 的 `with` 内调用 `finish_run`，后者在 `:571` 再次进入 RLock —— 可重入，仍在锁内） | `:544-546`、`:571` |
| `:769`/`:844` 各几个 | 各 1 个：`authorize:364`；`_check_target_before_start:824` ← `start_run:499` | §7.3 |
| 直接锁内（自持锁）的调用点 | `:232/:342/:355/:369/:434/:487/:596` = 7 个 | AST 判定 `True`（R14 §4.6 脚本） |
| 经锁内调用（不自持锁）的调用点 | `:694/:769/:844` = 3 个 | 调用图核对 |

**合计校验**：7（直接锁内）+ 3（间接锁内）= **10 个调用点**；入口数 = 10 个调用点各 1 个入口 + `:596` 与 `:694` 各多 1 个入口 = **11**。

✅ 与任务书一致：**日志调用点 10 / 涉及函数 8 / 锁内动态调用入口 11**。`_project_root()` 的两个锁内入口（`authorize:330`、`start_run:496`）**分别计数**。

### 7.3 源码证据

```text
app/projects/command_runs/service.py:220:        root = self._project_root(request.project_id)   # 锁外（:221 才 with）
app/projects/command_runs/service.py:330:            root = self._project_root(plan.project_id)  # 锁内
app/projects/command_runs/service.py:364:            self._expire_previous_authorization(...)    # 锁内
app/projects/command_runs/service.py:496:                root = self._project_root(plan.project_id)  # 锁内
app/projects/command_runs/service.py:497:                guard = self._check_spec_unchanged(plan, root)
app/projects/command_runs/service.py:499:                    guard = self._check_target_before_start(...)  # 锁内
app/projects/command_runs/service.py:545:            finished, record = self.finish_run(...)     # 锁内（:544 with）
app/projects/command_runs/service.py:824:        reasons = self._git_config_reasons(root)         # 由 :499 经 _check_target_before_start
```

`_project_root` 共 **3 个调用点**：`:220`（锁外）、`:330`（锁内）、`:496`（锁内）→ **2 个锁内入口**。

### 7.4 迁移清单（仍 10 项，测试须覆盖 11 个入口）

R14 §4.5 的 M-1…M-10 **保持不变**。R15 增加测试覆盖要求：

| 迁移项 | 调用点 | 验收测例 | 覆盖入口 |
|---|---|---|---|
| M-1 | `:232` | T117-a | `create_plan` |
| M-2 | `:342` | T117-a | `authorize` |
| M-3 | `:355` | T117-a | `authorize` |
| M-4 | `:369` | T117-a | `authorize` |
| M-5 | `:434` | T117-a | `edit_args` |
| M-6 | `:487` | T117-a | `start_run` |
| M-7 | `:596` | T117-a | `finish_run` **和** `start_run:545` |
| M-8 | `:694` | **T117-b 和 T117-c** | **`authorize:330` 和 `start_run:496`** |
| M-9 | `:769` | T117-b | `authorize:364` |
| M-10 | `:844` | T117-c | `start_run:499` |

**T117-c（新增）**：与 T117-b 相同机制，但入口是 `start_run` 的 `:496` 路径（`_project_root` 抛异常）；断言日志在锁外输出、`start_run` 的拒绝路径不变。

### 7.5 R14 的计数错误

| R14 位置 | 原写法 | R15 |
|---|---|---|
| §4.4 锁内路径 | “10 条入口路径” | **11**（`_project_root` 2 + `finish_run` 2 + 其余 7） |
| §4.2 `:232` 行 | 未提 `create_plan` 也被 `edit_args` 调用 | 明确：`edit_args` **不**调用 `create_plan`（R14 引用有误，见 §7.2） |

---

## 八、P1-4：`PlanStateError` 的精确分类

### 8.1 问题

R14 §5.3：

```python
except PlanStateError as error:
    failure = ("fenced", getattr(error, "code", ""))
```

**所有** `PlanStateError` 都被标记为 `fenced`，包括与 fence 无关的释放错误（例如 token 不匹配抛出的其他 code）。这会让日志误报、让 T114-c 的断言变得不精确。

### 8.2 R15 分类规则

| 条件 | 分类 | 日志 |
|---|---|---|
| `isinstance(error, PlanStateError)` 且 `error.code == CODE_SERVICE_POISONED` | **Fence 拒绝** | `critical command_release_fenced` |
| `isinstance(error, PlanStateError)` 且其他 code | **普通释放异常** | `critical command_release_failed` |
| 其他 `BaseException` | **普通释放异常** | `critical command_release_failed` |
| 返回 `True` | 正常释放 | `debug command_release_done` |
| 返回 `False` | 幂等 no-op | `debug command_release_skipped` |

### 8.3 完整实现

```python
def _release_quietly(self, kind, token, plan_id):
    """Release without ever masking the exception in flight. Never raises."""
    released = False
    kind_of_failure = None          # "fenced" | "released" | None
    detail = None                   # (code or type name)
    try:
        released = self._release_if_owner(kind, token, plan_id)   # bool
    except PlanStateError as error:
        if getattr(error, "code", "") == CODE_SERVICE_POISONED:
            kind_of_failure = "fenced"
        else:
            kind_of_failure = "released"
        detail = getattr(error, "code", type(error).__name__)
    except BaseException as error:
        kind_of_failure = "released"
        detail = type(error).__name__

    if kind_of_failure == "fenced":
        _safe_log(logger, "critical",
                  "command_release_fenced: kind=%s plan=%s token=%s code=%s",
                  kind, plan_id, token, detail)
    elif kind_of_failure == "released":
        _safe_log(logger, "critical",
                  "command_release_failed: kind=%s plan=%s token=%s reason=%s",
                  kind, plan_id, token, detail)
    elif released:
        _safe_log(logger, "debug",
                  "command_release_done: kind=%s plan=%s token=%s",
                  kind, plan_id, token)
    else:
        _safe_log(logger, "debug",
                  "command_release_skipped: kind=%s plan=%s token=%s",
                  kind, plan_id, token)
```

### 8.4 行为表（R15）

| 情形 | `_release_if_owner` 表现 | 分类 | 日志 | 函数返回 | 原异常 |
|---|---|---|---|---|---|
| 正常释放 | 返回 True | — | `debug done` | None | 不被掩盖 |
| 幂等 no-op | 返回 False | — | `debug skipped` | None | 不被掩盖 |
| fence 拒绝 | 抛 `PlanStateError(CODE_SERVICE_POISONED)` | **fenced** | `critical fenced` | None | 不被掩盖 |
| 其他 `PlanStateError` | 抛任意 code | **released** | `critical failed` | None | 不被掩盖 |
| 其他 `BaseException` | 抛 | **released** | `critical failed` | None | 不被掩盖 |
| 上述任一 + 日志 handler 抛 | 同上 | 同上 | `_safe_log` 内吞 | None | **不被掩盖** |

### 8.5 T114 同步

| 用例 | 断言 |
|---|---|
| T114 | `RuntimeError` + handler 抛 → 原 `PlanStateError` 类型与 `__context__` 不变；`critical failed` 被尝试 |
| T114-b | True → `done`；False → `skipped` |
| T114-c | **`PlanStateError(CODE_SERVICE_POISONED)`** → `critical fenced` |
| **T114-d（新增）** | **`PlanStateError(其他 code)`** → `critical failed`（**不是** `fenced`） |

### 8.6 调用图同步

```text
_release_quietly
   try: released = _release_if_owner(...)          # bool
   except PlanStateError as e:
       if e.code == CODE_SERVICE_POISONED: fenced else: released
   except BaseException: released
   _safe_log(...)   # 四分支：fenced / failed / done / skipped；永不抛
```

---

## 九、完整测试伪代码（T103-A / T103-B，与本次修订对齐）

### 9.1 T103-A（R14 版基础 + R15 接口统一）

```python
def test_t103_a_normal_write_publishes_first(svc, monkeypatch):
    a_returned = threading.Event()
    b_fenced = threading.Event()
    seq = itertools.count(1)
    observed = {"a_saw_fence": None, "a_publish_seq": None,
                "fence_at_publish_exit": None}
    flags = {"first": True}

    original_publish = svc._publish

    def publish_wrapper(new):
        if flags["first"]:
            observed["a_saw_fence"] = svc._fence.poison_fence
        original_publish(new)
        if flags["first"]:
            flags["first"] = False
            observed["a_publish_seq"] = next(seq)
            observed["fence_at_publish_exit"] = svc._fence.poison_fence

    monkeypatch.setattr(svc, "_publish", publish_wrapper)
    _install_fence_hooks(svc, monkeypatch, b_fenced)

    box_a, box_b = ResultBox(), ResultBox()

    def thread_a():
        try:
            _call(box_a, svc.create_plan, _make_request())
        finally:
            a_returned.set()

    a = threading.Thread(name="t103a-A", daemon=True, target=thread_a)
    b = threading.Thread(name="t103a-B", daemon=True,
                         target=lambda: _call(box_b, svc._mark_poisoned, "t103a"))

    a.start()
    assert a_returned.wait(WAIT), "A 未在时限内返回：疑似死锁"
    b.start()
    assert b_fenced.wait(WAIT), "B 未写入 fence"
    _join_all([a, b])

    plan = box_a.result_or_exception()
    assert isinstance(plan, CommandPlan)
    assert observed["a_saw_fence"] is False
    assert observed["fence_at_publish_exit"] is False
    assert box_b.result_or_exception() is True
    assert _fence_state(svc) is True
```

### 9.2 T103-B（Event 契约补全）

| Event | 创建 | 设置者 | 等待者 | 超时 | 处理 |
|---|---|---|---|---|---|
| `b_paused` | 测试体内 | B 的 `_publish` 包装器（poison 发布前缀） | 主线程 | `WAIT` | fail |
| `b_release` | 测试体内 | 主线程 | B 的包装器 | `WAIT` | `_wait` fail |
| `b_fenced` | 测试体内 | `_fence_set_locked` 包装器 | 主线程 | `WAIT` | fail |
| `a_done` | 测试体内 | A 线程 `finally` | 主线程 | `WAIT` | fail |

预期：B 返回 True；A 抛 `PlanStateError(CODE_SERVICE_POISONED)`；`open_plans() == ()`；`_fence_state(svc) is True`。

---

## 十、全局一致性检查

| # | 检查项 | 状态 | 证据 |
|---|---|---|---|
| 1 | T103-REG 确定性偏序 | 【已修】 | §2.5：`a_published`/`a2_published` 由执行者置位；逐段等待 |
| 2 | T103-REG Event 契约 | 【已修】 | §2.6：9 个 Event 全表 |
| 3 | T103-C 握手 | 【已修】 | §3.5：`b_entered` 第一条语句 |
| 4 | T103-C-neg 确定性声明 | 【已降级】 | §3.6：`nondeterministic`，写明漏检条件 |
| 5 | N-1/N-2 区分力 | 【已修】 | §3.3：N-1b 必要不充分；N-2 充分但不单独证明变体 |
| 6 | `_call` 签名统一 | 【已修】 | §四：唯一签名 + 调用点清单 |
| 7 | `captured_a/captured_b` | 【已修】 | §3.5：改为 `box_a, box_b` |
| 8 | `_wait()` 定义 | 【已修】 | §五 |
| 9 | 后台线程可退出 | 【已修】 | §5.2：`_ABORT` + `_TestAborted` |
| 10 | `b_fence_written` 传递 | 【已修】 | §六：闭包工厂 |
| 11 | 变体无自由变量 | 【已修】 | §6.2：`co_freevars` 检查 |
| 12 | 日志三口径 | 【已修】 | §7.1：10 / 8 / 11 |
| 13 | `_project_root` 双入口 | 【已修】 | §7.2：`authorize:330`、`start_run:496` |
| 14 | M-8 覆盖双入口 | 【已修】 | §7.4：T117-b + T117-c |
| 15 | `PlanStateError` 分类 | 【已修】 | §8.2–§8.3 |
| 16 | T114-d | 【新增】 | §8.5 |
| 17 | 风险表/决策表同步 | 【已修】 | §十一 |
| 18 | 测试矩阵同步 | 【已修】 | §十二 |

**[U] 未确认项**：

| # | 内容 | 处理 |
|---|---|---|
| U-1 | `_fence.poison_fence` 在 B2-B 中是否仍是普通字段 | R-T103-PROBE 保留 |
| U-2 | `_lock._is_owned()` 的可移植性 | R-LOG-PROBE 保留；T117 备选方案不变 |
| U-3 | `authorize:350` 锁内 `inspect` 耗时 | R-IDENTITY-IN-LOCK 保留 |
| U-4 | R14 §4.2 称 `edit_args` 调用 `create_plan` —— **源码未见**（`:407-436` 无此调用） | [C] 纠正：`edit_args` 不调用 `create_plan`；R14 该处引用有误 |

> `[C]`：源码事实（§7.3 grep 结果）；`[D]`：设计决定（D7、§8.2 分类）；`[B]`：基线行为（§7.3 行号）。

---

## 十一、风险表与决策表（更新）

### 11.1 风险表

| 编号 | 风险 | 状态 | 出处 |
|---|---|---|---|
| R-FENCE-FALLBACK | fallback 不满足 A/B | 保留 | R14 §8.3 |
| R-STALE-EVENT-EXTERNAL | 旧 Event 外部持有 | 保留 | R11/R12 |
| R-TRACEBACK-LOSS | 只保留异常类型 | 保留 | R13 §4.6 |
| R-LOG-IN-LOCK-BASELINE | 基线 **10 调用点 / 8 函数 / 11 锁内入口** | **更新口径** | §七 |
| R-LOG-HANDLER | Handler 抛异常 | 保留 | R14 §5 |
| R-IDENTITY-IN-LOCK | `authorize:350` 锁内 `inspect` | 保留 [U] | R13 |
| R-T103-PROBE | 探针依赖普通字段 | 保留 | R14 §2.4 |
| R-LOG-PROBE | T117 依赖 `_is_owned()` | 保留 | R14 §4.5 |
| **R-T103-NEG-NONDET（新增）** | T103-C-neg 依赖 B 被调度，存在漏检窗口 | **新增**；标记 `nondeterministic`，结论降级 | §3.6 |
| **R-TEST-HANG（新增）** | 测试线程超时后残留 | **新增**；`_ABORT` + `_TestAborted` + `_join_all` 保证 | §5.2 |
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

### 11.2 决策表

| 编号 | 决定 | 状态 |
|---|---|---|
| D1 | reclaim 不拆分 | 保留 |
| D3 | `edit_args` 拆两个 Txn | 保留 |
| D4 | `_starting` 兼容属性 | 保留 |
| D5 | fallback → 进程终止？ | **保持开放**，不采纳 |
| D6 | T103 暂停点 = `_publish` 包装器 | 保留 |
| D7 | `_release_if_owner -> bool` | 保留 |
| **D8（新增）** | 测试辅助函数唯一签名 `_call(box, fn, ...)`；`_wait(event, name)`；失败即 fail | 采纳 |
| **D9（新增）** | T103-C-neg 结论降级为 `nondeterministic`，不得声称确定性覆盖 | 采纳 |
| **D10（新增）** | 锁内日志三口径：调用点 10 / 函数 8 / 锁内入口 11 | 采纳 |

---

## 十二、测试矩阵（R15）

| 用例 | 目标 | 状态 | 关键断言 |
|---|---|---|---|
| T103-REG | 双锁复刻 | 保留 | `publish_seqs == ["A","A2"]`；`fence_write_seq == 1`；**`a_published`/`a2_published` 由执行者置位** |
| T103-A | 单锁 | 保留 | 锁内读 `fence_at_publish_exit is False` |
| T103-B | 单锁 | 保留 | B 先完成；A 抛 `CODE_SERVICE_POISONED` |
| T103-C | 单锁 | 修订 | N-2 锁内读；`b_entered` 握手 |
| T103-C-neg | 变体 | **降级** | `nondeterministic`；`b_observed is True` 才断言；超时 skip |
| T111 | 单锁 | 保留 | `_mark_poisoned` → False；F=True |
| T112 | 单锁 | 保留 | `"_state" in calls`；`state is before` |
| T112-b | 单锁 | 保留 | 计数 == 1 |
| T112-c | 单锁 | 保留 | `KeyboardInterrupt` 不被捕获 |
| T114 | 单锁 | 修订 | `RuntimeError` + handler 抛 → `critical failed` |
| T114-b | 单锁 | 保留 | True→`done`；False→`skipped` |
| T114-c | 单锁 | 修订 | `CODE_SERVICE_POISONED` → `critical fenced` |
| **T114-d** | 单锁 | **新增** | 其他 `PlanStateError` → `critical failed` |
| T115 | 单锁 | 保留 | `cancel_current` False；`Event.set` 0 次 |
| T116 | 单锁 | 保留 | 旧 Event 不影响新一轮 |
| T117-a | 单锁 | 保留 | 7 个直接调用点 |
| T117-b | 单锁 | 保留 | `authorize:330` 入口 |
| **T117-c** | 单锁 | **新增** | `start_run:496` 入口（`_project_root` 双入口覆盖） |
| T118 | 单锁 | 保留 | `finally` 无日志 |
| T119 | 单锁 | 保留 | `_fence_set_locked` 纯状态 |

---

## 十三、R14 问题关闭状态

| R14 问题 | R15 关闭证据 | 状态 |
|---|---|---|
| P0-1 T103-REG 时序 | §2.5：`a_published`/`a2_published`；§2.6 契约表 | 关闭 |
| P0-2 T103-C-neg 确定性 | §3.2 握手；§3.4 skip；§3.6 降级声明 | 关闭（**降级**） |
| P0-3 `_call` 接口 | §四：唯一签名 + 调用点清单 | 关闭 |
| P1-1 `_wait()` | §五：定义 + 超时 fail + 后台线程退出 | 关闭 |
| P1-2 `b_fence_written` | §六：闭包工厂 + 注入过程 | 关闭 |
| P1-3 锁内日志三口径 | §七：10 / 8 / 11；`_project_root` 双入口 | 关闭 |
| P1-4 `PlanStateError` 分类 | §八：按 code 区分；T114-d | 关闭 |

---

## 十四、本轮边界与工作区

- 只新增 `docs/reports/F4_B2_B1_TECH_DESIGN_R15.md`；
- 未修改 `app/`、`tests/`、其他既有设计文档；
- 未覆盖 R8–R14；
- 未执行 Git 写操作、未启动进程、未安装依赖、未进入 B2-B；
- 文中所有伪代码为**设计**，不是已实现或已通过的测试；
- 本文中的“R14 行号/写法”均来自对 R14 文档的阅读，不是运行结果。

---

## 十五、停

R15 文档已完成。**等待人工独立评审，不自行宣布通过，不进入 B2-B。**
