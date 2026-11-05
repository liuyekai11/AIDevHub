# P1.3-C 修复报告

完成日期：2026-11-05
分支：`feature/p1.3-provider-manager`
基线提交：`931b78f618cd89a7246e97b6e06fc81a64bda722`（P1.3-B）
本轮范围：修复 P1.3-B 审查报告中的 C1–C4、L1–L3 与 AIService 返回 dict 副作用。
本轮**未执行任何 Git 写操作**，未提交、未推送、未切换分支。

## 1. 环境检查结果

| 检查项 | 期望 | 实际 | 结果 |
| --- | --- | --- | --- |
| `git branch --show-current` | `feature/p1.3-provider-manager` | 同左 | 通过 |
| `git rev-parse HEAD` | `931b78f618cd89a7246e97b6e06fc81a64bda722` | 同左 | 通过 |
| `git log -1 --oneline` | P1.3-B 提交 | `931b78f feat: add unified provider manager and AI service (P1.3-B)` | 通过 |
| 起始工作区未提交内容 | 无与本轮冲突的改动 | 仅上一轮生成的 `docs/reports/P1_3_B_CODE_REVIEW.md`、`docs/tasks/`（未跟踪），与 `app/ai`、`tests` 无重叠 | 无冲突 |
| 基线测试 | 67 passed | `67 passed in 1.54s` | 通过 |

预检查（修改前完成的调用点核查）：

- `peek_state` 无外部调用方，仅被 `get_state` 调用 → 可安全合并为私有 `_derive_state`。
- `reset_instance` 的唯一调用方是测试 `test_reset_instance_recreates` → 保留为 `refresh` 的别名，不删除公开 API。

未触发任何停止条件。

## 2. 修改文件清单

| 文件 | 动作 | 变化 |
| --- | --- | --- |
| `app/ai/provider_manager.py` | 修改 | 83 行变动（`git diff --stat`） |
| `app/ai/ai_service.py` | 修改 | 24 行变动（`git diff --stat`） |
| `tests/test_provider_manager.py` | 修改 | 252 行变动，40 → 59 项 |
| `docs/reports/P1_3_C_REPORT.md` | 新增 | 本文件 |

`git diff --stat`：

```text
 app/ai/ai_service.py           |  24 +++-
 app/ai/provider_manager.py     |  83 ++++++++++----
 tests/test_provider_manager.py | 252 ++++++++++++++++++++++++++++++++++++++++-
 3 files changed, 331 insertions(+), 28 deletions(-)
```

**未修改**：`base_provider.py`、`deepseek_provider.py`、`model_registry.py`、
`config.py`、`exceptions.py`、`app/ai/__init__.py`、数据库模块、GUI、依赖清单、
`pytest.ini`、任何其他测试文件。

未新建 `tests/test_ai_service.py`：P1.3-B 已将 AIService 的测试集中放在
`tests/test_provider_manager.py` 第 12 节，本轮 AIService 新增测试紧随其后放入
同一文件，保持现有测试组织，不拆分。

## 3. C1 修复结果 —— PASS

**改动**（`provider_manager.py` `check_connection`）：`instance.test_connection()`
包裹在 `try/except Exception` 中。异常时：

- 状态置 `CONNECTION_FAILED`；
- `_last_errors` 记固定分类 `connection_check_failed`；
- 日志仅 `"Provider %s connection check failed"`（provider_id，无可变异常文本）；
- 返回 `{"ok": False, "error": "connection_check_failed"}`，异常不穿透。

**新增测试**：

| 测试 | 验证点 |
| --- | --- |
| `test_check_connection_exception_sets_connection_failed` | 返回值、状态、`last_error` 完全符合约定；异常文本（`secret-detail` / `sk-LIVE`）不出现 |
| `test_check_connection_exception_text_does_not_leak` | caplog 捕获的全部日志消息与返回值均不含异常原文 |
| `test_check_connection_recovers_after_exception` | 抛异常 → `CONNECTION_FAILED` → 恢复正常 → `AVAILABLE` 且 `last_error is None` |

原有 `test_check_connection_success_sets_available`、
`test_check_connection_failure_sets_connection_failed`、
`test_check_connection_recovers_after_failure` 未改动，全部通过。

## 4. C2 + C4 修复结果 —— PASS

**改动**：新增公开方法 `refresh(provider_id)`：校验注册后调用统一清理
`_forget()`（清除实例、状态、错误三项缓存）。不实例化、不联网、不影响其他
Provider。状态语义不变：清理后 `get_state` 回落到按当前配置推导的值；`AVAILABLE`
仍只表示实例创建成功，`refresh` **不会**自动调用 `check_connection`。
未引入任何自动失效/配置监控机制。

**`reset_instance` 处理**：保留公开签名，改为 `refresh` 的别名（docstring 已注明），
避免破坏 P1.3-B 公开 API 与既有测试。

**新增测试**：

| 测试 | 验证点 |
| --- | --- |
| `test_refresh_recreates_with_new_configuration` | 配置变更后未刷新仍返回旧实例（旧行为不变）；`refresh` 后实例 A ≠ B 且 base_url 为新值 |
| `test_refresh_redetects_removed_api_key` | 删除 key 后：刷新前状态仍缓存为 `AVAILABLE`；刷新后 `NOT_CONFIGURED` 且无实例 |
| `test_refresh_affects_only_target_provider` | 另一个 Provider 的实例与状态不受影响 |
| `test_refresh_requires_registration_and_stays_offline` | 未注册抛 `ProviderError`；refresh/has_instance 期间 requests 零调用 |
| `test_refresh_clears_error_state` | 刷新清除 `last_error` 与失败状态 |
| `test_reset_instance_remains_available_alias` | 旧 API 行为保持 |

## 5. C3 修复结果 —— PASS

**改动**：

- `ProviderManager.settings`：只读 property，返回初始化时持有的 settings 对象。
- `AIService.__init__`：
  - 传入 manager 且未传 settings → 使用 `manager.settings`（同源，不再调用
    `get_settings()`）；
  - 传入 manager 且显式传入**不同对象**的 settings → 抛 `ValueError`，不做静默
    不一致处理（符合"显式 settings 可接受，但不允许静默不一致"）；
  - 未传 manager → 与 P1.3-B 相同（显式 settings 或 `get_settings()`）。

**对既有测试的一处处理（需说明）**：`test_ai_service_register_default_providers`
原先传入了另一个内容相同但**不是同一对象**的 `SimpleNamespace`。新约束下这会触发
`ValueError`。该断言对象是"注册了 deepseek 且 provider_class 为 DeepSeekProvider"，
与 settings 无关，因此把多余的 `settings=` 参数去掉（`AIService(manager=_manager({}))`），
断言一条未改。这是新增约束导致的测试适配，不是弱化；"settings 冲突时拒绝"由新测试
`test_ai_service_rejects_conflicting_settings` 正面覆盖。

**新增测试**：`test_ai_service_defaults_to_manager_settings`、
`test_ai_service_rejects_conflicting_settings`、
`test_ai_service_accepts_matching_settings_object`、
`test_provider_manager_settings_property_is_read_only`。

## 6. L1 / L2 / L3 修复结果 —— PASS

| 项 | 处理 | 测试 |
| --- | --- | --- |
| L1 | 新增 `has_instance(provider_id) -> bool`，只读缓存，未注册沿用 `ProviderError("not registered")` 约定，不创建实例、不联网 | `test_has_instance_tracks_cache_only`；原 `test_state_query_does_not_create_instance` 改为使用该公开方法 |
| L2 | `peek_state` 合并为私有 `_derive_state`，`get_state` 为唯一公开入口；无调用方受影响的预检查已在第 1 节记录 | `test_state_derivation_does_not_create_instance` 断言查询后仍无实例、`peek_state` 已不存在 |
| L3 | 抽取 `_forget(provider_id)`，`register(overwrite=True)`、`unregister`、`refresh` 共用 | `test_overwrite_false_does_not_clear_existing_registration`（overwrite=False 抛错时原注册与实例保持不变）、`test_unregister_clears_all_caches` |

## 7. AIService dict 安全 —— PASS

**改动**：`chat()` 返回 `{**result}` 派生的新 dict，再以 `setdefault` 语义补
`provider` / `model`（Provider 自带值优先），**不再修改 Provider 返回的对象**。
非 dict 结果原样返回。

**新增测试**：`test_ai_service_chat_does_not_mutate_provider_dict`（共享 dict 未被修改、
返回值为新对象、字段正确）、`test_ai_service_chat_keeps_provider_set_fields`。

## 8. 测试结果

```text
.venv\Scripts\python.exe -m pytest -q
86 passed in 1.84s
```

| 测试文件 | 用例数 | 结果 |
| --- | --- | --- |
| test_ai_provider.py | 2 | 通过 |
| test_config.py | 1 | 通过 |
| test_database.py | 1 | 通过 |
| test_deepseek_provider_p1.py | 8 | 通过 |
| test_deepseek_provider_p12.py | 10 | 通过 |
| test_deepseek_provider_p13.py | 5 | 通过 |
| test_provider_manager.py（40 → 59） | 59 | 通过 |
| **合计** | **86** | **86 通过 / 0 失败** |

- 原 67 项全部保留并通过，无删除、无跳过、无断言弱化（唯一修改是第 5 节说明的
  多余参数与 L1 要求的私有成员替换）。
- 新增 19 项，全部使用 `FakeProvider` / 注入 `environ` / `SimpleNamespace` settings /
  `patch.object`，未调用真实 API，未读取 `.env`，未使用真实 Key。

读操作 Git 检查：

```text
git diff --check   -> 无输出（exit 0；仅 CRLF 提示，非错误）
```

## 9. 遗留与后续建议

1. **配置变更仍靠显式 `refresh()`**：按任务书要求未实现自动失效或配置监控；
   后续 GUI 若提供"修改配置后重连"，需在保存配置后调用 `refresh(provider_id)`。
2. **`has_instance` 对未注册 Provider 抛出 `ProviderError`**：沿用 `get_state` /
   `list_models` 的既有约定。若未来 GUI 需要一个不抛异常的"是否已加载"查询，
   需另行约定，本轮未擅自改变异常约定。
3. **`reset_instance` 现在是 `refresh` 的别名**：保留是为了兼容 P1.3-B 公开 API；
   建议在后续版本统一以 `refresh` 为唯一命名，再决定是否废弃别名（本轮不删除）。
4. openai 1.3.0 与 httpx 0.28.1 不兼容、PySide6 未安装等 P1.2 遗留问题本轮未涉及。
5. 本轮未提交 Git；工作区改动待用户验收后自行处理。上一轮的
   `docs/reports/P1_3_B_CODE_REVIEW.md` 与 `docs/tasks/` 仍未跟踪，本轮未改动。

## 验收结论

| 项 | 结论 |
| --- | --- |
| C1 连接检查异常兜底 | PASS |
| C2 显式 `refresh` | PASS |
| C3 settings 同源 | PASS |
| C4 状态刷新 | PASS |
| L1 `has_instance` | PASS |
| L2 `_derive_state` | PASS |
| L3 `_forget` | PASS |
| AIService dict 安全 | PASS |
| 禁止修改文件未被修改 | 确认（`git status` 仅 3 个允许文件被修改） |
| Git 写操作 | 未执行 |

P1.3-C 完成，等待验收。未进入 P1.4，未执行 Git 提交/推送/合并。
