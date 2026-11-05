# P1.3-B 代码审查报告

审查日期：2026-11-05
审查范围：P1.3-B 提交 `931b78f`
审查方式：只读。本轮未修改任何 P1.3-B 代码。

审查对象：

- `app/ai/provider_manager.py`
- `app/ai/ai_service.py`
- `app/ai/__init__.py`
- `tests/test_provider_manager.py`

审查时基线：`pytest` → 67 passed。

## 结论摘要

| 编号 | 严重度 | 问题 | 位置 | 状态 |
| --- | --- | --- | --- | --- |
| C1 | 中 | `check_connection` 未捕获 provider 抛出的异常，状态停留在 `AVAILABLE` | `provider_manager.py:171-184` | 待修复 |
| C2 | 中 | 缓存实例不随配置变更失效，读取到旧配置 | `provider_manager.py:124-150` | 待修复 |
| C3 | 中 | `AIService` 可接收与 manager 不一致的 `settings`，默认模型可指向未注册 provider | `ai_service.py:20-24` | 待修复 |
| C4 | 低 | 缓存状态在配置变更/环境变更后不再刷新 | `provider_manager.py:152-159` | 待修复（与 C2 同源） |
| L1 | 低 | 测试访问私有成员 `manager._instances` | `test_provider_manager.py:269` | 建议改进 |
| L2 | 低 | `peek_state` 与 `get_state` 职责重复 | `provider_manager.py:152-163` | 建议简化 |
| L3 | 低 | `unregister` 与 `register` 的资源清理逻辑重复 | `provider_manager.py:99-110` | 建议抽取 |

其余审查项（状态语义、职责边界、密钥安全、无意外网络请求、无循环依赖）通过。

---

## 1. Provider 实例缓存与配置变更

**现状**：实例按 `provider_id` 缓存在 `self._instances`（`get_instance` 第 124-150 行）。
重复调用返回同一对象，延迟创建已由 `test_instance_is_lazy` 锁定。

**问题 C2（中）**：缓存没有失效机制，配置变更后仍返回旧实例。

实测：

```text
A. instance base_url: https://a.example
A. after settings change, get_instance returns same obj: True | base_url still: https://a.example
A. get_state now: available
```

`Settings` 在 `app/core/config.py` 中每次 `get_settings()` 都是新对象，但 manager 持有
传入的那个实例；一旦上层修改了 `settings` 字段、或替换了 `Settings` 对象，manager
不会感知。Provider 构造完成后其 `api_key` / `base_url` 已固化在实例里。

影响：如果未来 GUI 提供"修改 base_url / 切换 Key 后重连"，`get_instance` 仍返回旧实例，
用户会看到状态为 `AVAILABLE` 但实际使用旧配置。当前阶段没有 GUI 修改入口，因此不会
在现有流程中触发，但这是后续阶段的地基缺陷。

**建议修复方式**：不要引入监控配置的复杂机制，保持简单——提供一个显式的
`refresh(provider_id)`（`reset_instance` 的语义化别名），并在 P1.4 之前，
`Settings` 配置一旦可变就要求调用方显式刷新。**P1.3-B 不自行加自动失效逻辑。**

## 2. unregister 和 overwrite 的资源清理

**现状**：`register(overwrite=True)` 与 `unregister` 都会清理 `_instances` /
`_states` / `_last_errors` 三个字典。

实测 C 场景（初始化失败后 unregister）：

```text
C. after init failure state: initialization_failed | instances: []
C. after unregister states: {} instances: {} errors: {}
```

**结论：通过。** 无残留键。这两个方法各自完整清理三项缓存，行为正确。

**L3（低）**：两处清理代码完全相同（第 100-102 行与第 107-110 行），可以抽成
`_forget(provider_id)` 私有方法。纯可读性改进，不改行为。

**注意**：`register` 的 `overwrite=False` 路径在抛异常前**不会**清理任何缓存——这是
正确的，因为此时旧注册仍然有效。有测试 `test_duplicate_registration_raises` 覆盖。

## 3. ProviderState 状态转换

**状态集合**：`NOT_CONFIGURED` / `CONFIGURATION_INVALID` / `INITIALIZATION_FAILED` /
`AVAILABLE` / `CONNECTION_FAILED`，含义在枚举 docstring 中有明确定义。

| 路径 | 结果状态 | 是否符合语义 |
| --- | --- | --- |
| 注册后无 key | `NOT_CONFIGURED` | 是 |
| base_url 非法 | `CONFIGURATION_INVALID` | 是 |
| 构造抛异常 | `INITIALIZATION_FAILED` | 是 |
| 构造成功 | `AVAILABLE` | 是 |
| `check_connection` 返回 ok=False | `CONNECTION_FAILED` | 是 |
| `check_connection` 返回 ok=True | `AVAILABLE` | 是 |
| **`check_connection` 抛异常** | **仍为 `AVAILABLE`** | **否 → 见 C1** |

`test_check_connection_recovers_after_failure` 覆盖了失败→恢复路径，正确。

**C4（低）**：`_states` 一旦有值就不再重新按配置推导（`peek_state` 第 154-156 行
优先返回缓存）。实测：

```text
D. state with key: available
D. after key removed, state: available | cached: True
```

环境变量被删除后状态仍显示 `AVAILABLE`。与 C2 同源，都属于"缓存不跟随配置变化"。
当前无运行期改配置的入口，但需要在后续阶段一并处理。

## 4. check_connection 异常处理与状态恢复

**C1（中，真实缺陷）**：`check_connection` 直接调用 `instance.test_connection()`，
没有 try/except。如果 provider 的实现抛出异常（而不是返回 `{"ok": False}`），
异常会穿透到调用方，同时 **manager 状态不会被更新**——状态停留在 `AVAILABLE`，
`_last_errors` 也不会记录任何内容。

实测：

```text
B. check_connection raised: RuntimeError | state after: available
```

`DeepSeekProvider.test_connection` 内部已经把网络异常收敛为 dict，所以在当前
DeepSeek 实现下不会触发。但这依赖"每个 provider 实现都自己兜住所有异常"这一隐含
契约，而 `BaseProvider` 的接口注释并未要求。未来新增 provider 时，一个漏掉的异常
就会让状态机说谎。

**建议修复**：在 `check_connection` 内捕获 `Exception`，置 `CONNECTION_FAILED`，
`_last_errors` 记为 `"connection_check_failed"`（不含异常文本，沿用不泄露原则），
并返回 `{"ok": False, "error": "connection_check_failed"}`。这样状态机有完整闭环。

## 5. ModelRegistry 与 ProviderManager 职责边界

**结论：通过。** 实测确认：

- `ProviderManager` 不含 `models` / `register_model` 属性，`ProviderRegistration` 无模型字段。
- `list_models` 每次调用 `self._model_registry.list_models()` 现查，不缓存。
- `model_registry.py` 只 import `dataclass` / `typing`，**未 import 任何 provider**。
- `resolve()` 从 registry 取 `ModelInfo.provider` 再交给 manager 取实例，方向正确。

一个已知的边界瑕疵：`model_registry` 的 `register` 不校验 `provider` 是否存在对应注册。
实测 F 场景（模型指向已注册但未配置的 provider）：

```text
F. resolve raises: ProviderError | provider 'p' is not usable: not_configured | state: not_configured
```

以及指向**未注册** provider 时 → `provider 'ghost' is not registered`。两者都抛
`ProviderError`，错误信息可区分，行为可接受。不要求 P1.3-B 增加模型-注册一致性校验
（那属于启动期数据校验，P1.4 可统一处理）。

## 6. AIService 参数传递和异常处理

**参数转发**：`chat()` 将 `model / max_tokens / temperature` 原样传给 provider.chat，
并有 `test_ai_service_chat_returns_provider_dict` 断言 `("fake-1", "ping", 8, 0.2)`
完全一致。`provider` / `model` 用 `setdefault` 补默认值，不会覆盖 provider 自带值。

**异常**：`resolve` 抛出的 `ProviderError` 原样上抛，未吞掉。未知模型、禁用模型、
provider 未配置均有测试覆盖。

**C3（中）**：构造参数可产生不一致状态。实测：

```text
I. AIService settings default_model: deepseek-flash
I. chat raises: ProviderError | provider 'deepseek' is not registered
```

调用 `AIService(manager=some_manager)` 而未传 `settings` 时，服务使用全局
`get_settings()`（`default_model="deepseek-flash"`），但 `some_manager` 可能根本没有
注册 deepseek。错误信息 `provider 'deepseek' is not registered` 会让人误以为注册
出了问题，而真正的原因是 settings 与 manager 不同源。

**建议修复**（二选一，优先第一种）：
1. 构造时若未显式传 `settings`，从 manager 取 `manager.settings`（需给
   `ProviderManager` 增加只读 property），保证两者同源；
2. 或在 `chat()` 未指定 model 且默认模型解析失败时抛出更明确的错误信息。

**另一个小问题**：`chat()` 里 `result.setdefault(...)` 会修改 provider 返回的 dict。
provider 每次都新建 dict，因此无害；但若将来某个 provider 返回共享对象，会产生副作用。
建议改为 `result = {**result, "provider": ..., "model": ...}`，只读不改入参。属低优先级。

## 7. API Key 安全性

**结论：通过。**

- key 只出现在 `_resolve_config` 的 `kwargs` 中，直接传给 provider 构造函数。
- 异常路径使用 `raise ... from None` 并只记录固定文案，不拼接异常对象。
- 日志仅有 `"Provider %s initialization failed"`，不含 key。
- `_last_errors` 只存错误分类字符串。
- 测试 `test_initialization_failure_sets_state_and_hides_detail` 断言异常消息既不含
  `sk-LIVE` 也不含 `secret-detail`。
- `test_api_key_value_never_appears_in_state` 断言 key 不出现在状态值中。

**需注意的边界**：`extra_settings` 若被误用于转发 key 类字段，值会进入 kwargs。
当前无使用方，属于使用约定问题，建议在 docstring 注明"不得用于密钥"。

## 8. 是否存在意外网络请求

**结论：通过。** 逐方法核查：

| 方法 | 是否联网 |
| --- | --- |
| `register` / `unregister` / 各查询 | 否 |
| `get_instance` | 否（Provider 的 SDK 初始化只是构造客户端，不发请求） |
| `peek_state` / `get_state` | 否 |
| `list_models` / `resolve` | 否 |
| `check_connection` | **是，且是唯一入口** |
| `AIService.__init__` / `register_default_providers` | 否 |

测试 `test_get_state_performs_no_network_requests` 与
`test_ai_service_construction_is_offline` 用 `patch.object(requests, ...)` 断言
`get` / `post` 调用次数为 0，锁定该性质。

## 9. 循环依赖与不必要的抽象

**循环依赖：无。** 实际加载 `import app.ai` 时引入的模块链：

```text
app, app.ai, app.ai.ai_service, app.ai.base_provider,
app.ai.model_registry, app.ai.provider_manager,
app.core, app.core.config, app.core.exceptions
```

`deepseek_provider` 未被 `__init__` 导入，只在 `register_default_providers()` 内延迟
import——这是刻意的，避免构造服务时加载 SDK 依赖。

**不必要的抽象 / 冗余（低）：**

- **L2**：`get_state()` 只是 `peek_state()` 的转发。两个公开方法做同一件事，建议保留
  一个（保留 `get_state`，把 `peek_state` 改成私有 `_derive_state`），减少 API 面积。
- **L1**：`test_state_query_does_not_create_instance` 直接断言 `manager._instances`，
  依赖私有实现。建议给 manager 增加 `has_instance(provider_id) -> bool` 公开方法，
  测试与未来 GUI 都能用。
- `_resolve_config` 返回 `{"state": ..., "kwargs": ...}` 这种"半结构化" dict 略隐晦，
  可以用一个小 dataclass `_ResolvedConfig` 替代，提升可读性。属可选改进。

## 10. 建议的修复顺序（供 P1.3-C 或并入 P1.4 前处理）

| 优先级 | 项 | 预估改动 |
| --- | --- | --- |
| 高 | C1 `check_connection` 异常兜底 | ~10 行 + 1 个测试 |
| 高 | C3 AIService settings 同源 | ~5 行 + 1 个测试 |
| 中 | C2/C4 显式 `refresh()` 与缓存语义说明 | ~8 行 + 2 个测试 |
| 低 | L1 `has_instance`、L2 合并 `peek_state`、L3 抽取 `_forget` | ~15 行 |

本轮按要求**只审查，不修改**。上述修复建议在获得确认后单独作为一个小提交完成，
不要与 P1.4 的改动混在一起。

## 11. 审查用到的可复现命令

```text
# 状态语义与缓存
python -c "<构造 Manager，改 settings/environ 后观察 get_instance/get_state>"

# check_connection 异常穿透
python -c "<provider.test_connection 抛 RuntimeError，观察状态是否更新>"

# 循环依赖
python -c "import app.ai; print([m for m in sys.modules if m.startswith('app')])"

# 基线
python -m pytest -q   ->  67 passed
```
