# P1.3-A DeepSeek Provider 回退机制测试验证报告

执行日期：2026-11-05
任务范围：仅验证已有实现，不开发 P1.3-B，不修改 ProviderManager，不重构架构。

## 1. 仓库初始状态

| 项目 | 结果 |
| --- | --- |
| 分支 | `main` |
| HEAD commit | `859e16c54739bb3e8e0dda6897f404520700a26a`（feat: complete AI Dev Hub P1.2 provider stabilization） |
| 工作区 | clean，无未提交修改、无 stash |
| 远程跟踪 | `main` 与 `origin/main` 同步 |

执行 `git fetch --all --prune` 后，远程存在新分支：

```text
origin/feature/p1.3-deepseek-fallback-tests
```

## 2. 远程测试提交核查

| 项目 | 结果 |
| --- | --- |
| Commit | `0c2f5209e2e97332ac745dae71a83c8be08db48f` |
| 存在 | 是（fetch 后可解析） |
| 提交信息 | `test: cover real DeepSeek SDK initialization fallback` |
| 父提交 | `859e16c`（即当前 HEAD） |
| 变更 | 仅 1 个文件新增：`tests/test_deepseek_provider_p13.py`（+127 行） |
| 是否包含实现代码改动 | 否 |

获取方式：未切换分支、未 merge、未 rebase、未整树 checkout。仅执行
`git checkout 0c2f520 -- tests/test_deepseek_provider_p13.py` 取出该单个文件。
当前 HEAD 仍为 `859e16c`，分支仍为 `main`。

## 3. Python 与依赖环境

虚拟环境：`.venv`，解释器 Python 3.12.10。

| 依赖 | 版本 |
| --- | --- |
| openai | 1.3.0 |
| httpx | 0.28.1（另装有 httpx2 2.16.0） |
| requests | 2.34.2 |
| pytest | 9.2.0 |
| pydantic | 2.14.2 |
| SQLAlchemy | 2.1.8 |
| PySide6 | 未安装 |

环境已知问题（与 P1.2 报告一致，本次未修改依赖）：`openai==1.3.0` 构造客户端时向
`httpx.Client` 传入 `proxies` 参数，`httpx==0.28.1` 已移除该参数，本地实测：

```text
TypeError: Client.__init__() got an unexpected keyword argument 'proxies'
```

因此在本机实际运行时 `DeepSeekProvider` 的 SDK 传输**初始化失败**并自动走 HTTP
回退——这正是 P1.3-A 要覆盖的真实路径。

## 4. 实现执行路径（阅读理解结论）

`app/ai/deepseek_provider.py`：

1. **SDK 初始化**（`__init__`，29–43 行）
   - 无 `api_key`：直接返回，`client=None`。
   - `importlib.import_module("openai")`；`ModuleNotFoundError` → 记录日志并回退。
   - `getattr(module, "OpenAI")` 缺失 → 视为 SDK 接口不受支持并回退。
   - `OpenAI(...)` 构造抛任意异常 → 记录“初始化失败”日志并回退。
   - 成功时 `client` 非空、`_sdk_available=True`。
2. **传输选择**（`chat` / `test_connection` 开头）
   - `transport = "sdk" if client is not None and _sdk_available else "http"`。
3. **HTTP 回退**
   - `chat`：`POST {base_url}/chat/completions`，`Authorization: Bearer <key>`；
     `Timeout`→`timeout`，`ConnectionError`→`connection_failed`，其他→`request_failed`；
     401/403→`unauthorized`，429→`rate_limited`，≥500→`server_error`。
   - `test_connection`：`GET {base_url}/models`，200 时从 `data[].id` 提取模型，
     非 200 按状态码分类。
   - 异常日志不包含底层异常文本、API Key、请求头。
4. **SDK 请求失败不回放**：SDK 通道抛出异常后直接返回错误分类，不切 HTTP 重发。

## 5. 测试执行结果

### 5.1 初次运行 P1.3-A 新增测试（远程原始文件）

```text
python -m pytest tests/test_deepseek_provider_p13.py -v
```

结果：

```text
5 failed in 0.82s
```

5 个测试全部在 **`with` 语句进入阶段**失败，而非断言失败。

### 5.2 失败类型判定

| 候选原因 | 结论 | 依据 |
| --- | --- | --- |
| 本项目代码缺陷 | 否 | 用语义等价的 `patch.object` 写法复跑，5/5 通过（见 5.3） |
| 环境问题 | 否 | Python 3.12.10 / pytest 9.2.0 行为符合 CPython 3.10+ 标准 |
| 依赖问题 | 否 | `unittest.mock` 为 CPython 标准库，无第三方 mock 包 |
| **测试自身问题** | **是** | `patch` 的字符串目标与 mock 作用域冲突 |

### 5.3 根因

`deepseek_provider.importlib` 就是标准库 `importlib` 模块对象本身。因此：

```python
patch("app.ai.deepseek_provider.importlib.import_module", side_effect=ModuleNotFoundError("openai"))
```

实际是**全局替换** `importlib.import_module`。Python 3.10 起 `unittest.mock._patch`
使用 `pkgutil.resolve_name()` 解析字符串目标，而 `resolve_name()` 内部会调用
`importlib.import_module("app")`。于是进入第二个
`patch("app.ai.deepseek_provider.requests.post")` 时，目标解析触发
`import_module("app")`，命中第一个 patch 的 `side_effect=ModuleNotFoundError("openai")`，
异常在 `_patch.__enter__` → `getter()` → `resolve_name()` 中抛出。

失败现象（原始输出节选）：

```text
tests/test_deepseek_provider_p13.py:29: in test_missing_openai_sdk_uses_http_chat_fallback
    ), patch(
...pythoncore-3.12-64\Lib\unittest\mock.py:1451: in __enter__
    self.target = self.getter()
...pythoncore-3.12-64\Lib\pkgutil.py:513: in resolve_name
    mod = importlib.import_module(modname)
E   ModuleNotFoundError: openai
```

其中 `args = ('app',)` 证明抛错的是对 `"app"` 的解析，不是对 `"openai"` 的导入。
使用 `return_value` 的两个用例则表现为
`AttributeError: namespace(OpenAI=...) does not have the attribute 'post'`——同样是
第二个 patch 的目标被第一个 mock 污染。

### 5.4 交叉验证（未计入正式结果）

临时以 `patch.object` 写法逐条等价复刻 5 个场景（断言、side_effect、调用参数完全
一致），通过临时测试文件执行：

```text
5 passed in 0.23s
```

证明 Provider 的 SDK 初始化失败回退逻辑在 5 个场景下行为正确。临时文件已删除。

### 5.5 修复内容

仅修改 mock 目标形式，**未改动任何断言、返回值、场景或实现代码**：

| 修改前 | 修改后 |
| --- | --- |
| `patch("app.ai.deepseek_provider.importlib.import_module", ...)` | `patch.object(deepseek_provider.importlib, "import_module", ...)` |
| `patch("app.ai.deepseek_provider.requests.post", ...)` | `patch.object(deepseek_provider.requests, "post", ...)` |
| `patch("app.ai.deepseek_provider.requests.get", ...)` | `patch.object(deepseek_provider.requests, "get", ...)` |

另新增一行导入 `from app.ai import deepseek_provider` 作为 `patch.object` 的目标载体。

`diff` 核对结果：仅 5 组 `with patch(` → `with patch.object(` 及目标参数拆分为
两个实参，外加 1 行导入。所有 `assert`、`side_effect`、`return_value`、
`assert_called_once_with` 逐字未变。

选择 `patch.object` 的理由：它直接接收模块对象与属性名，不经过
`pkgutil.resolve_name()`，因此不存在“解析目标时被已生效 mock 拦截”的问题。

### 5.6 修复后回归

P1.3-A 单文件：

```text
python -m pytest tests/test_deepseek_provider_p13.py -v
5 passed in 0.30s
```

全部测试：

```text
python -m pytest -v
collected 27 items
27 passed in 2.28s
```

| 测试文件 | 用例数 | 结果 |
| --- | --- | --- |
| test_ai_provider.py | 2 | 通过 |
| test_config.py | 1 | 通过 |
| test_database.py | 1 | 通过 |
| test_deepseek_provider_p1.py | 8 | 通过 |
| test_deepseek_provider_p12.py | 10 | 通过 |
| test_deepseek_provider_p13.py | 5 | 通过 |
| **合计** | **27** | **27 通过 / 0 失败** |

P1.2 基线为 22 passed，本次新增 5 项后为 27 passed，无回归。

## 6. 网络与密钥安全检查

- 本次所有测试通过 `unittest.mock` 替换 SDK 构造函数与 `requests`，未发起真实网络请求。
- 未读取 `.env`，未输出任何真实 API Key。
- 手动核查 SDK 构造失败时所用键为 `dummy-key-not-real` 占位值，仅验证构造异常类型，
  不发起请求。
- 回退路径实测：占位 Key 走 HTTP 时返回 `error=unauthorized`，属预期分类结果，未把
  密钥写入任何输出。

## 7. 修改文件清单

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `tests/test_deepseek_provider_p13.py` | 新增（来自 `0c2f520`） | 从远程提交取出，并修正 mock 目标形式 |
| `docs/reports/P1_3_A_REPORT.md` | 新增 | 本报告 |

未修改：`app/**` 全部实现代码、`BaseProvider`、`ProviderManager`（本阶段未触及）、
依赖清单、`pytest.ini`、数据库、UI。

## 8. 验收结论

| 验收项 | 状态 |
| --- | --- |
| 远程测试提交存在且可安全获取 | 通过 |
| P1.3-A 新增 5 项测试可运行 | 通过 |
| 5 项测试全部通过（断言未放宽） | 通过 |
| 全量回归无退化 | 通过（27 passed） |
| 未修改 Provider 实现 | 通过 |
| 未调用真实 API / 未泄露密钥 | 通过 |
| 未合并 main | 通过 |

**P1.3-A 验收结论：达到验收标准**，前提是接受对测试文件的 mock 目标修正——该修正
不改变任何测试意图或断言强度，仅修正了 mock 作用域缺陷。

## 9. 尚未解决的问题

1. **测试文件与远程分支不一致**：`tests/test_deepseek_provider_p13.py` 当前工作区版本
   与 `origin/feature/p1.3-deepseek-fallback-tests` 上的 `0c2f520` 不同（mock 目标形式）。
   需要用户决定：将修正推送到该功能分支，或新建修正提交，尚未执行任何推送。
2. **openai 1.3.0 与 httpx 0.28.1 不兼容**：本机 SDK 通道始终初始化失败，所有运行
   实际走 HTTP 回退。P1.3-A 只验证了回退行为，**未验证 SDK 通道在真实可用的 SDK
   环境下的行为**。依赖升级属于 P1.2 报告中的待决事项，本次未处理。
3. **PySide6 未安装**：GUI 路径未运行，不在本阶段范围。
4. **`_extract_model_ids` 对非 200 响应**未在 P1.3-A 覆盖；P1.1/P1.2 已有部分状态码分类
   覆盖，但 `GET /models` 返回 401/429/5xx 的路径仍缺显式回归用例。
5. 报告中的 `patch` 作用域问题可作为团队测试规范沉淀：对标准库模块属性打 mock 时应
   使用 `patch.object`，避免字符串目标在解析阶段被自身 mock 拦截。
