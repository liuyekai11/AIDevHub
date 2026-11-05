# P1.3-B Provider Manager 开发报告

完成日期：2026-11-05
分支：`feature/p1.3-provider-manager`（基于 P1.3-A 提交 `d06dc51` 创建）
本阶段只做 Provider 管理基础设施，未开发自动模型路由和 Agent 调度。

## 1. 原有架构分析

P1.3-B 开工前的实际状况（见分支首次提交前的代码状态）：

| 组件 | 状态 |
| --- | --- |
| `BaseProvider` | 已有抽象基类（`provider_name` / `supported_models` / `test_connection` / `chat`） |
| `DeepSeekProvider` | 已有，SDK 优先 + HTTP 回退（P1.1–P1.3-A 成果） |
| `ModelRegistry` | 已有，内存字典维护模型元数据，硬编码两个 DeepSeek 模型 |
| **ProviderManager** | **不存在**。全项目没有任何 Provider 注册、工厂或状态管理代码 |
| **AI Service** | **不存在**。`app/ai/` 下只有 4 个文件 |
| 调用方 | 唯一调用方是 `scripts/deepseek_test.py`，直接 `DeepSeekProvider(...)` |
| GUI | `main_window.py` 为占位页，尚未接入任何 AI 调用 |
| 配置 | `Settings` 只含 `deepseek_base_url` / `default_model`，**没有 API Key 字段**；Key 仅由脚本自行读环境变量 |

结论：**不存在与 ProviderManager 职责重复的类**，本阶段是从零建立管理层，但完全
建立在既有 `BaseProvider` / `ModelRegistry` 契约之上，未修改它们。

## 2. 最终架构

```text
app/ai/
    base_provider.py      （未改动）Provider 统一接口
    deepseek_provider.py  （未改动）DeepSeek 实现
    model_registry.py     （未改动）模型元数据唯一真相源
    provider_manager.py    （新增）注册 / 实例生命周期 / 状态
    ai_service.py         （新增）业务层统一调用入口（薄门面）
```

依赖方向（无循环）：

```text
AIService → ProviderManager → BaseProvider / ModelRegistry / Settings
AIService → ModelRegistry（读）
ModelRegistry →（不依赖任何 Provider 代码）
```

## 3. 新增和修改的文件

| 文件 | 动作 | 行数 |
| --- | --- | --- |
| `app/ai/provider_manager.py` | 新增 | 258 |
| `app/ai/ai_service.py` | 新增 | 78 |
| `app/ai/__init__.py` | 修改（导出） | 3 → 13 |
| `tests/test_provider_manager.py` | 新增 | 525 |
| `docs/reports/P1_3_B_REPORT.md` | 新增 | 本文件 |
| `docs/development/DEVELOPMENT_STATUS.md` | 新增（目录新建） | — |
| `docs/development/CHANGELOG.md` | 新增（目录新建） | — |

**未修改**：`base_provider.py`、`deepseek_provider.py`、`model_registry.py`、
`config.py`、`exceptions.py`、GUI、`scripts/deepseek_test.py`、依赖清单、`pytest.ini`、
任何现有测试。

## 4. 模块职责

### ProviderManager（`app/ai/provider_manager.py`）

- `ProviderState` 枚举：`NOT_CONFIGURED` / `CONFIGURATION_INVALID` /
  `INITIALIZATION_FAILED` / `AVAILABLE` / `CONNECTION_FAILED`。
- `ProviderRegistration` frozen dataclass：`provider_id`、`provider_class`、
  `display_name`、`api_key_env`、`base_url_setting` 等；构造时校验 id 非空、
  类必须是 `BaseProvider` 子类。**不含模型字段**。
- `register(..., overwrite=False)`：重复注册抛 `ProviderError`；覆盖式重注册会
  清除旧实例与状态缓存。
- `unregister` / `is_registered` / `get_registration` / `list_registrations`。
- `get_instance`：延迟创建并按 `provider_id` 缓存；配置缺失/非法/构造失败均抛
  `ProviderError` 并落对应状态。
- `get_state`：**纯本地推导**，不实例化、不联网；无缓存时按配置（key 是否存在、
  base_url 是否合法）推导初始状态。
- `check_connection`：**唯一联网方法**，调用 provider 的 `test_connection()` 并更新
  状态为 `AVAILABLE` / `CONNECTION_FAILED`。
- `reset_instance`：释放缓存实例，状态回到配置推导值。
- `list_models(provider_id)` / `resolve(model_id)`：**委托 ModelRegistry**，本类不存
  任何模型数据。
- 实例缓存为 manager 私有字典，**非全局单例**；测试里用独立 manager 即可完全隔离。

### AIService（`app/ai/ai_service.py`）

- 薄门面：`chat(prompt, model=None, ...)`、`check_provider`、`provider_state`、
  `available_models`、`register_default_providers`。
- `chat` 未指定模型时使用 `settings.default_model`，经 `manager.resolve()` 拿到
  provider 实例后**原样返回 provider 的结果 dict**（仅补默认 `provider`/`model`
  字段），保持 P1.x 全部返回结构兼容。
- `register_default_providers()` 显式注册 DeepSeek（不放在 `__init__`，避免构造时
  隐式 import 实现）；应用启动构造 service 与查询状态均不触发任何网络请求。

### 职责边界（对照任务书 3.3）

| ModelRegistry | ProviderManager |
| --- | --- |
| 模型元数据唯一真相源（model_id、provider、purpose、enabled、level） | Provider 类注册、实例缓存、状态 |
| 不创建 Provider 实例、不持有 API Key | **不维护模型列表**：`list_models` 每次现查 ModelRegistry |
| 对 Manager 零依赖 | 只读查询 ModelRegistry |

新增测试 `test_manager_does_not_store_model_data` 用反射断言 Manager 无
`models` / `register_model` 属性、`ProviderRegistration` 无模型字段。

### 状态语义（对照任务书 3.4）

- `AVAILABLE` = 实例已成功创建，**不代表联网验证通过**（已按确认口径实现并有
  测试锁定：`test_available_means_constructed_not_connected`）。
- 连接状态仅由**用户显式调用** `check_connection()` 更新；软件启动/构造 service/
  查询状态不联网（`test_get_state_performs_no_network_requests`、
  `test_ai_service_construction_is_offline` 用 requests mock 断言零调用）。
- 不以"API Key 是否为空"单一条件判可用：无 key → `NOT_CONFIGURED`；key 在但
  base_url 非法 → `CONFIGURATION_INVALID`；构造抛异常 → `INITIALIZATION_FAILED`。

## 5. 测试命令和真实结果

```text
.venv\Scripts\python.exe -m pytest -q
```

```text
67 passed in 1.76s
```

| 测试文件 | 用例 | 结果 |
| --- | --- | --- |
| test_ai_provider.py | 2 | 通过 |
| test_config.py | 1 | 通过 |
| test_database.py | 1 | 通过 |
| test_deepseek_provider_p1.py | 8 | 通过 |
| test_deepseek_provider_p12.py | 10 | 通过 |
| test_deepseek_provider_p13.py | 5 | 通过 |
| **test_provider_manager.py（新增）** | **40** | **通过** |
| **合计** | **67** | **67 通过 / 0 失败** |

原有 27 项测试无回归；新增 40 项覆盖任务书 12 项要求：

1. 注册成功（`test_register_provider_success` 等 6 项注册类）
2. 重复注册（raise + overwrite 两种行为）
3. 查询（get/list/unregister）
4. 不存在查询（get_registration 返回 None，get_instance/get_state/list_models 抛
   ProviderError）
5. 实例创建（创建 + 缓存同一对象 + 延迟性显式验证）
6. 初始化失败（状态落 `INITIALIZATION_FAILED`，且**异常消息不含**构造异常里的
   真实密钥样例文本——专门的防泄漏断言）
7. 配置不完整（无 key / 非法 base_url / timeout 非数值 → 对应状态）
8. 状态判断（5 个状态 + 恢复路径 + 状态查询零联网）
9. Provider 与 Model 关联（list_models 过滤、disabled 过滤、resolve、孤儿模型）
10. 多 Provider 并存（两个实例互不同 + manager 间独立）
11. DeepSeek 兼容（经 Manager 创建 DeepSeekProvider 并 mock 完成 chat；
    无 key 时状态为 NOT_CONFIGURED）
12. AI 调用流程回归（AIService.chat 返回结构、默认模型、异常路径、离线构造）

全部测试使用 Mock（`FakeProvider`、`patch.object`、注入 environ），未使用真实
API Key，未发起任何真实网络请求。

## 6. 安全检查

- 测试与实现中出现的 key 均为 `test-key` / `fake` 等占位值；`ExplodingProvider`
  专门构造含 `sk-LIVE` 样例的异常验证错误消息不外泄。
- `_resolve_config` 将真实 key 仅传入 provider 构造参数，不出现在任何日志、状态
  值或异常消息中。
- 未读取 `.env`（ProviderManager 的 environ 可注入，测试传 dict；生产路径读
  `os.environ`，与现有脚本行为一致）。

## 7. 兼容性

- `DeepSeekProvider` 及 P1.x 全部行为未动；AIService 返回的 dict 结构与
  provider 直连完全一致（仅补默认字段），`scripts/deepseek_test.py` 不受影响。
- `app/ai/__init__.py` 新增导出是纯增量，原有 `from app.ai import ModelRegistry`
  路径不变。
- 无循环导入（已验证 `import app.ai` 及全量测试通过）。

## 8. 开发中发现并修复的问题

`get_state()` 初版实现只读缓存字典，导致"已注册且配置非法"的 Provider 在实例化
前查询状态时错误返回 `NOT_CONFIGURED` 而非 `CONFIGURATION_INVALID`。已修正为：
无缓存时按配置推导初始状态（仍不实例化、不联网）。新增
`test_state_before_use_reflects_configuration` 锁定该行为。

## 9. 尚未解决 / 留给后续阶段

1. GUI 未接入 AIService（本阶段约束：不做 Provider GUI、不重构 GUI）。
2. `register_default_providers` 目前只注册 DeepSeek；OpenAI/Anthropic/Google 的
   Provider 实现属于后续阶段。
3. `Settings` 尚无 API Key 字段，Manager 经 `api_key_env` 读环境变量；后续把凭据
   迁入配置层时只需调整注册参数，无需改 Manager 核心。
4. openai 1.3.0 与 httpx 0.28.1 不兼容（P1.2 遗留），SDK 通道仍不可用，HTTP 回退
   正常。
5. 未推送远程；`feature/p1.3-provider-manager` 仅存在于本地。
