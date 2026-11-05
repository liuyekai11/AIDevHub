# 变更日志

本文件记录每个阶段实际交付的变更。日期为提交日期。

## [未发布] - 2026-11-05

### P1.3-B Provider Manager 统一管理层

新增：
- `app/ai/provider_manager.py`
  - `ProviderState`：NOT_CONFIGURED / CONFIGURATION_INVALID /
    INITIALIZATION_FAILED / AVAILABLE / CONNECTION_FAILED。
  - `ProviderRegistration`：Provider 类型静态描述（不含模型信息）。
  - `ProviderManager`：注册 / 查询 / 延迟实例化与缓存 / 状态推导 /
    显式连接检查 / 经 ModelRegistry 查询模型。无全局单例。
- `app/ai/ai_service.py`
  - `AIService`：业务层统一入口（`chat` / `check_provider` /
    `provider_state` / `available_models` / `register_default_providers`）。
- `tests/test_provider_manager.py`：40 项测试，全部使用 Mock，不联网、
  不使用真实 API Key。
- `docs/reports/P1_3_B_REPORT.md`、`docs/development/DEVELOPMENT_STATUS.md`、
  `docs/development/CHANGELOG.md`。

修改：
- `app/ai/__init__.py`：新增导出 `AIService`、`ProviderManager`、
  `ProviderRegistration`、`ProviderState`（纯增量）。

修复：
- `ProviderManager.get_state()` 在实例化前对配置非法的 Provider 错误返回
  `NOT_CONFIGURED`；已改为按配置推导初始状态（仍不实例化、不联网）。

未修改：`base_provider.py`、`deepseek_provider.py`、`model_registry.py`、
`config.py`、GUI、依赖清单、现有测试。

测试：`pytest` → 67 passed（原 27 + 新增 40），无回归。

## [未发布] - 2026-11-05

### P1.3-A DeepSeek Provider 回退机制测试验证

新增：
- `tests/test_deepseek_provider_p13.py`：5 项回退场景测试。
- `docs/reports/P1_3_A_REPORT.md`。

修复：
- 上述测试使用字符串 `patch` 目标时，由于 `deepseek_provider.importlib` 即标准库
  `importlib`，会全局替换 `importlib.import_module`，导致后续 `patch` 的目标解析
  （`pkgutil.resolve_name` → `importlib.import_module("app")`）命中 mock 的
  `side_effect` 而在进入阶段抛错。改用 `patch.object`，断言与场景不变。

测试：`pytest` → 27 passed。

## 历史阶段（详见 docs/reports）

- P1.2 Provider 稳定性修复 — `docs/reports/P1_2_PROVIDER_REPORT.md`
- P1.2 SDK 兼容性调查 — `docs/reports/P1_2_SDK_COMPATIBILITY.md`
- P1.1 Provider 报告 — `docs/reports/P1_1_PROVIDER_REPORT.md`
- P0 阶段报告 — `docs/reports/P0_*.md`
