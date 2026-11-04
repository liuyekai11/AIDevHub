# P1.2 SDK 兼容性调查

调查日期：2026-11-04

## 当前实际安装版本

| 依赖 | 版本 |
| --- | --- |
| Python | 3.12 |
| openai | 1.3.0 |
| httpx | 0.28.1 |
| pydantic | 2.14.2 |
| requests | 2.34.2 |
| pytest | 9.2.0 |
| SQLAlchemy | 2.1.8 |
| python-dotenv | 1.2.4 |
| PySide6 | 未安装 |

本次没有升级或降级任何依赖。

## 调查结论

当前 `openai==1.3.0` 初始化客户端时会向 `httpx.Client` 传递 `proxies` 参数，
而 `httpx==0.28.1` 已不接受该参数，因此产生：

```text
TypeError: Client.__init__() got an unexpected keyword argument 'proxies'
```

这是 OpenAI SDK 与 HTTPX 的版本组合不兼容，不是 API Key 或 DeepSeek HTTP API
故障。Provider 现在会在 **SDK 初始化失败** 时选择 `requests` HTTP transport；但
SDK 请求一旦发出，任何失败均不会再通过 HTTP 重发。

## 后续版本建议（仅建议，未执行）

建议后续建立隔离分支，选择以下一种方案并锁定精确版本：

1. 升级 OpenAI SDK 到明确支持 HTTPX 0.28 的版本，并执行完整回归；或
2. 在继续使用 OpenAI 1.3.0 时，将 HTTPX 固定到其官方依赖约束兼容范围。

风险：升级 OpenAI SDK 可能带来响应对象、异常类型及初始化参数变化；降级 HTTPX
可能影响项目中其他依赖。任何变更均应先查阅目标版本官方 metadata/changelog，
在独立虚拟环境验证后再更新锁文件。P1.2 不修改版本，因此 SDK transport 在当前
环境仍可能初始化失败，HTTP fallback 是当前可用路径。
