# AI Dev Hub 开发状态

更新时间：2026-11-05
当前分支：`feature/p1.3-provider-manager`（本地，未推送）

## 阶段总览

| 阶段 | 内容 | 状态 |
| --- | --- | --- |
| P0 | 工程骨架（配置、数据库、日志、主窗口占位、DeepSeek Provider 初版） | 完成 |
| P1.1 | DeepSeek Provider HTTP 调用与错误分类 | 完成 |
| P1.2 | Provider 稳定性修复（解析、传输选择、错误分类、安全） | 完成 |
| P1.3-A | SDK 初始化回退机制测试验证 | 完成 |
| P1.3-B | Provider Manager 统一管理层 + AIService | 完成 |
| P1.4 | （未开始） | 未开始 |

## 当前能力

- **Provider**：DeepSeek（SDK 优先，SDK 初始化失败自动走 HTTP 回退）。
- **模型**：`deepseek-flash`、`deepseek-v4-pro`（`ModelRegistry` 维护）。
- **管理层**：`ProviderManager` 负责注册 / 延迟实例化 / 状态；
  `AIService` 为业务层统一入口。
- **状态**：NOT_CONFIGURED / CONFIGURATION_INVALID / INITIALIZATION_FAILED /
  AVAILABLE / CONNECTION_FAILED。`AVAILABLE` 仅表示实例创建成功，不代表联网可用。

## 测试状态

```text
.venv\Scripts\python.exe -m pytest -q
67 passed
```

| 测试文件 | 用例数 |
| --- | --- |
| test_ai_provider.py | 2 |
| test_config.py | 1 |
| test_database.py | 1 |
| test_deepseek_provider_p1.py | 8 |
| test_deepseek_provider_p12.py | 10 |
| test_deepseek_provider_p13.py | 5 |
| test_provider_manager.py | 40 |
| **合计** | **67** |

## 已知问题

1. `openai==1.3.0` 与 `httpx==0.28.1` 不兼容（`TypeError: ... 'proxies'`），SDK 传输
   在本机始终初始化失败，实际走 HTTP 回退。未升级依赖（需人工批准）。
2. PySide6 未安装，GUI 未运行验证。
3. GUI 尚未接入 `AIService`。
4. `feature/p1.3-provider-manager` 分支未推送远程，未合并 main。

## 架构约束（后续阶段需遵守）

- 模型元数据只在 `ModelRegistry` 维护；`ProviderManager` 不得缓存模型列表。
- `ProviderManager` 不使用全局单例；实例延迟创建并按 manager 缓存。
- 软件启动、构造 `AIService`、查询状态均不得联网；只有显式 `check_connection()`
  才发起请求。
- 任何日志、状态、异常消息不得包含 API Key 明文。
