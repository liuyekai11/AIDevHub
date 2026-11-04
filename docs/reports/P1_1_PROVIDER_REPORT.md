# P1.1 Provider 标准化与测试报告

检查时间：自动化运行（本机）

一、修改文件清单

- D:\AImv\AI Dev Hub\app\ai\base_provider.py  (抽象 chat 签名保持, 无破坏性修改)
- D:\AImv\AI Dev Hub\app\ai\deepseek_provider.py  (主要改动：统一返回结构、thinking 支持、 finish_reason/错误分类、HTTP fallback 强化)
- D:\AImv\AI Dev Hub\tests\test_deepseek_provider_p1.py  (新增单元测试，使用 mocking 覆盖异常与边界场景)

二、Provider 接口设计（统一返回结构）

所有 provider 应返回一个统一字典（DeepSeek Provider 实现如下键）：

- success (bool): 表示最终是否成功并返回可展示文本
- provider (str): 提供者标识（如 "deepseek"）
- model (str): 使用的模型 ID
- text (str|null): 最终用户展示文本，严格从 message.content 中读取（不可直接使用 reasoning_content）
- thinking (str|null): reasoning_content，仅当 provider 配置了 thinking_enabled=True 时保留
- usage (dict): 若 API 返回包含 usage 则原样返回（prompt_tokens, completion_tokens, total_tokens 等）
- elapsed (float|null): 请求耗时（秒）
- error (str|null): 错误码或错误描述（例如: "truncated", "empty_content", "unauthorized", "rate_limited", "timeout", "no_api_key", "http_error_<code>")
- http_status (int|null): HTTP 状态码（若使用 HTTP fallback）
- finish_reason (str|null): 原始 finish_reason

约定行为：
- message.content 为首选最终文本来源；message.reasoning_content 仅可放入 thinking 字段（需显式启用）。
- finish_reason == "length" 且 content 为空 → 视为截断（truncated），success=False。
- content 非空且 finish_reason != "length" → success=True。
- content 为空且 finish_reason 非 "length" → success=False，error="empty_content"（可能被过滤）。
- SDK 初始化失败不会阻止 HTTP fallback（只要有 API Key 即尝试 HTTP）。

三、测试覆盖与结果

新增测试文件：tests/test_deepseek_provider_p1.py（共 8 个测试）

测试列表：
- test_content_parsing_prefers_content (正常 content 解析)
- test_reasoning_separated_when_enabled (reasoning_content 与 content 分离)
- test_finish_reason_length_truncation_marks_truncated (finish_reason=length)
- test_http_401_unauthorized (HTTP 401)
- test_http_429_rate_limited (HTTP 429)
- test_timeout_results_in_timeout_error (网络超时)
- test_no_api_key_returns_no_api_key_error (API Key 缺失)
- test_sdk_init_failure_uses_http_fallback (模拟 SDK 不可用，HTTP fallback 正常工作)

测试执行结果（本地）:
- pytest -q: 12 passed in 1.30s （原有 4 项 + 新增 8 项 = 12 项全部通过）

四、依赖版本（当前环境，未改动）

请参考项目文件：
- requirements.txt: PySide6, SQLAlchemy>=2.0, openai, pydantic, python-dotenv, pytest
- pyproject.toml: openai = "*", pydantic = "^1.10" 等（注：当前有 openai 与 httpx 版本兼容问题，尚未在本次任务中改动）

五、剩余问题与建议

1. SDK 兼容性（已确认）
   - 当前 openai 包与底层 httpx/http 客户端存在签名不兼容（导致 SDK init 抛出 Client.__init__() got an unexpected keyword argument 'proxies'）。
   - 建议在 P2 中规划受控依赖升降级或切换到 DeepSeek 官方 SDK（若存在），并在 CI 中固定版本。

2. DeepSeek 返回格式差异
   - 实测返回中生成文本可能保存在 message.reasoning_content 而非 message.content；当前策略是默认不展示 reasoning_content（避免展示内部思考），需与 DeepSeek 产品方确认字段语义并决定是否展示/何时展示。

3. 更丰富的错误与重试策略
   - 当前 P1.1 仅实现分类（401,429,timeout,truncated,empty），后续可考虑可配置重试（429/backoff）与归一化错误类。

4. 日志与审计
   - 保证不在日志或报告中写入 API Key 或 Authorization 头；可考虑额外日志级别控制以输出请求/响应元数据（不包含敏感字段）。

六、交付物路径

- 代码变更：D:\AImv\AI Dev Hub\app\ai\deepseek_provider.py
- 新增测试：D:\AImv\AI Dev Hub\tests\test_deepseek_provider_p1.py
- 报告：D:\AImv\AI Dev Hub\docs\reports\P1_1_PROVIDER_REPORT.md

结束。请审阅并告诉我是否需要：
- 将 provider 返回进一步兼容其他 provider（抽象层更强）
- 在 P2 中处理 SDK 版本问题或迁移到官方 SDK
- 将 reasoning_content 自动摘要并作为 non-primary 字段加入 UI 展示（需要 UX 讨论）
