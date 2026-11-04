# P1.2 DeepSeek Provider 稳定性修复报告

完成日期：2026-11-04

## 修改文件

- `D:\AImv\AI Dev Hub\app\ai\deepseek_provider.py`
- `D:\AImv\AI Dev Hub\tests\test_deepseek_provider_p12.py`
- `D:\AImv\AI Dev Hub\docs\reports\P1_2_PROVIDER_REPORT.md`
- `D:\AImv\AI Dev Hub\docs\reports\P1_2_SDK_COMPATIBILITY.md`

`base_provider.py` 无需修改；既有接口签名保持兼容。未修改其他业务模块、数据库、
UI 或依赖版本。

## Provider 修复

1. 新增集中解析工具 `_field`、`_to_dict`、`_extract_response` 和
   `_extract_model_ids`，统一支持字典、普通 SDK 对象和 Pydantic 风格对象。
2. `message.content` 始终作为最终 `text`；`reasoning_content` 仅在
   `thinking_enabled=True` 时进入独立 `thinking` 字段。
3. 统一提取 `finish_reason` 和 `usage`；分类截断、内容过滤和空内容。
4. 明确 `transport=sdk|http`。SDK 初始化成功时优先 SDK；SDK 初始化失败时使用
   HTTP。SDK 请求发出后，无论超时、响应异常或请求异常，都不会进行 HTTP 重发。
5. 删除旧版 `ChatCompletion.create()` 自动尝试。
6. `test_connection()` 与 `chat()` 使用相同传输选择原则，并支持 SDK 模型对象 ID。
7. 对认证失败、限流、超时、服务端错误、连接失败和普通请求失败进行安全分类；
   返回值与日志均不包含底层异常文本、API Key、Authorization 或完整请求头。

## 新增测试清单

新增 10 项：

1. SDK 对象响应解析
2. SDK 字典响应解析
3. SDK/Pydantic 风格 usage 对象解析
4. SDK reasoning_content 与 text 分离
5. SDK 初始化失败后的 HTTP fallback
6. SDK 超时后不进行 HTTP 重发
7. SDK 异常后不调用旧版接口或 HTTP
8. test_connection SDK 模型对象解析
9. HTTP 5xx 服务端错误分类
10. HTTP 连接失败分类

P1.1 已有测试继续覆盖 HTTP 401、HTTP 429、HTTP 超时、API Key 缺失、空 content、
`finish_reason=length` 等场景，未删除任何现有测试。

## 测试结果

执行：

```text
pytest -q
```

最终回归结果：`22 passed in 1.15s`

- 测试总数：22
- 通过：22
- 失败：0

所有 Provider 测试均使用 Mock，没有访问真实网络或产生 API 费用。

## 安全检查

- API Key 只用于 SDK 初始化或在内存中构造请求，不写入返回结构或日志。
- 不记录 Authorization、完整请求头或请求 payload。
- 不向 UI 返回底层异常文本。
- 日志仅记录稳定、非敏感的错误类别说明。

## 尚未解决的问题

1. 当前 `openai==1.3.0` 与 `httpx==0.28.1` 不兼容，SDK 初始化仍可能失败；详见
   `P1_2_SDK_COMPATIBILITY.md`。
2. PySide6 当前未安装；本任务禁止 UI 开发，因此未安装或验证 GUI。
3. 依赖清单使用宽松版本范围，后续应在人工批准后建立可复现锁定策略。
