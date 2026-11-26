# P1.3-B 交付报告：Provider 连通性检查与 Key 来源联动

日期：2026-11-25　分支：`feature/p1.3-provider-manager`（未提交、未推送）　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0 / requests 2.34.2 / urllib3 2.8.0

本轮在已验收的 P1.3（应用内 API Key + 热重载）之上补齐两件事：**连通性检查使用并显示当前实际生效的 Key**，以及**保存/检查/清除之后界面来源与实际请求来源始终一致**。Key 的存储层没有改动任何数据契约：仍然是 `data/provider_credentials.json`，接口不变。

## 1. 实现的功能

| # | 要求 | 实现 | 位置 |
|---|---|---|---|
| 1.1 | 主动检查连通性 | 沿用模型页「检查连通性」按钮，逐个 Provider 后台探测 | `models_page._check_clicked` |
| 1.2 | 使用当前实际生效的 Key | 探测由 `ProviderManager` 用 `effective_api_key`（env > saved）解析后的配置构造实例；结果再附上**该 Provider 实际会用的来源** | `provider_manager.check_connection` / `_stamp_key_source` |
| 1.3 | 区分成功 / 认证失败 / 网络错误 / 服务端错误 | 复用 `DeepSeekProvider.test_connection` 的稳定错误码：`ok` / `unauthorized` / `connect_timeout`·`read_timeout`·`dns_resolution_failed`·`connection_refused`·`connection_reset`·`tls_error`·`proxy_error`·`connection_failed` / `server_error`·`rate_limited`·`request_failed` / `no_api_key` | `deepseek_provider.py`（未改） |
| 1.4 | 显示必要错误信息 | 结果表新增「本次使用的 Key 来源」行（与「错误码」「传输方式」「耗时」「远端模型」并列）；提示语写明本次来源，来源为 none 时明说“本次未使用 API Key，结果不代表账号可用性” | `presenters.connection_rows` / `connection_source_line` |
| 1.5 | 检查失败不破坏已有配置 | 检查只改状态与 `last_error`；测试逐字节比对 store 文件前后一致 | 测试 `*_keeps_the_saved_key` / `*_never_touches_*` |
| 1.6 | 不把 Key 明文写进日志或提示 | 错误分类只用异常类名 + errno（`_safe_reason`，既有 Fix-4 约束）；页面任何文本不含 Key；测试断言提示、表格、返回值里都找不到 Key 或异常消息 | 测试断言 |
| 2.1 | 识别 Key 来源 | `api_key_status` → `env` / `saved` / `none`，界面只显示文字，从不读取值 | 既有，本轮在检查结果中复用 |
| 2.2 | 区分应用内保存与 `.env` | 两者同时存在 → `env`（环境变量优先），检查结果与页面提示一致 | 同上 |
| 2.3 | 保存、热加载后界面与实际一致 | 保存 → `manager.refresh` → 下一次检查用新 Key，且结果行的来源与 `api_key_source` 相同；端到端测试用真实 `effective_api_key` 核对“实际拿到的 Key” | 测试 `test_after_a_save_the_probe_uses_and_reports_the_saved_key`、`test_real_check_*` |
| 2.4 | 来源变化后及时刷新 | 保存后提示语立即写当前的来源；清除、`.env` 变化后下一次检查的来源即时反映 | `models_page._save_key_clicked` |
| 2.5 | 不得显示一个来源、实际用另一个 | 三重保证：① 探测期间**冻结** Key 输入框、保存/清除按钮、Provider 下拉与刷新按钮，消除竞态窗口；② 结果来源由 manager 在探测**之后**重新解析（与构造实例同一套解析函数）；③ 页面不会自造来源，manager 没给才退回探测开始时读到的值 | `models_page._set_checking`、`presenters.connection_rows` |
| 3 | 与现有功能集成 | 复用 CredentialStore、ProviderManager、`manager.refresh` 热加载；未重复实现存储；P1.3 的保存/清除/开关行为不变（相关 62+ 项测试全绿） | — |

### 行为细节

- **无 Key 时检查**：Provider 无法构造，manager 抛 `ProviderError`；页面把它显示为一行「失败 / 错误码 `not_configured` / 来源 未配置」，不再弹错误框，也不再只留下空表——这正是用户排查时最需要看到的信息。
- **其他意外错误**（调用路径本身的 bug）：仍走原来的「连通性检查失败」对话框，异常文本不进提示。
- **保存后**：提示语为“API Key 已保存，下一次 AI 请求即生效（无需重启）；当前来源：本应用已保存。建议点击「检查连通性」验证新 Key。”
- **结果提示行**：“连通性检查完成。deepseek 连通性检查：本次使用的 Key 来源为 本应用已保存。检查失败不影响已保存的配置。”

## 2. 变更文件清单

**修改（本轮）**
- `app/ai/provider_manager.py` — `check_connection` 成功/失败都返回带 `api_key_source` 的新 dict；新增 `_stamp_key_source`（探测后重新解析来源，返回副本，不改 provider 自己的 dict）。`ProviderError` 分支（无法构造）保持原样。
- `app/ui/models_page.py` — 检查期间冻结 Key 控件与 Provider 下拉（`_set_checking`）；探测开始即读取来源（`_key_source`）并在结果中补齐（`_stamp`）；`ProviderError` → 失败行（`_run_check` / `_state_code`）；结果提示含来源（`_show_result`）；保存后提示含来源与“建议检查”（`_save_key_clicked`）；docstring 更新。
- `app/ui/presenters.py` — `connection_rows` 新增「本次使用的 Key 来源」行；新增 `connection_source_line`、`save_check_hint` 并加入 `__all__`。
- `tests/test_provider_manager.py` — 新增 7 项（来源 stamping：env / saved / none / 热重载链路 / 开关关闭 / `ProviderError` 不带值 / AIService 透传）。
- `tests/test_credential_store.py` — 新增 16 项：AppServices 层“检查来源 == 状态来源且 == 实际解析出的 Key”（saved→env→none 全链路）、拒绝保存后来源与探测不变、真实 `DeepSeekProvider` 经 AppServices 的 6 类 HTTP 状态码 + 6 类网络异常分类（均保留已保存 Key）、成功时远端模型列表、无 Key 时被状态机拒绝。
- `tests/test_ui_pages.py` — 新增 8 项（保存来源、环境变量优先、不可构造显示为失败行、失败不碰配置、检查期间控件冻结、保存后提示、保存→检查端到端一致）。
- `tests/test_ui_presenters.py` — 新增 5 项（来源行、无来源保持旧形状、提示行文案、保存提示）。
- `scripts/task_p1_3_models_key_smoke.py` — 扩展 12 个连通性步骤（见 §4）。
- `docs/reports/p1_3_models_key.png` — 重截（暴露检查结果表）。

**未改**：`deepseek_provider.py`（错误分类已完备，未动）、`credential_store.py`、`ai_service.py`、`app_services.py`、`background.py`、`main_window.py`、`.env`、`data/` 下任何内容、F4 全部模块。

## 3. 测试结果（真实运行）

相关回归：

```
pytest tests/test_ui_pages.py tests/test_ui_presenters.py \
       tests/test_provider_manager.py tests/test_credential_store.py \
       tests/test_fix3_thinking_and_errors.py tests/test_fix4_exception_log_safety.py \
       tests/test_ui_v2_workbench.py tests/test_ui_changes_page.py -q
364 passed, 2 skipped
```

全量（对比基线 1872 passed / 25 skipped）：

```
pytest tests/ -q
1908 passed, 25 skipped in 136.59s (0:02:16)
```

**+36 passed，skipped 不变（25）**；新用例合计 7 + 16 + 8 + 5 = 36，与差值吻合，无既有用例被跳过或删除。

专项覆盖速览（用例名 → 断言要点）：
- 来源：`test_check_connection_stamps_the_environment_source` / `_saved_source` / `_absent_source`、`test_check_sources_follow_the_store_through_a_hot_reload`（saved→env→saved→none）、`test_a_saving_disabled_key_is_not_the_counted_source`。
- 异常路径：真实 provider 经真实 manager/AppServices：401/403→`unauthorized`、429→`rate_limited`、500/503→`server_error`、404→`request_failed`；`ConnectTimeout`/`ReadTimeout`/`SSLError`/`ProxyError`/裸 `ConnectionError`/DNS `MaxRetryError` 各自稳定码；每次比对 store 文件前后字节一致。
- 一致性：`test_after_a_save_the_probe_uses_and_reports_the_saved_key`（真实 `effective_api_key` 拿到的 Key == 结果行来源）、`test_app_services_check_reports_the_source_its_request_would_use`（saved→env→none 三步，每一步“状态来源 == 检查来源 == 实际 Key”）。
- 竞态：`test_the_key_controls_are_frozen_while_a_check_runs`（检查中 5 个控件均禁用；重复点击不产生第二次探测）。

## 4. GUI Smoke

`scripts/task_p1_3_models_key_smoke.py`（offscreen，真实 `MainWindow` + 真实 `AppServices` + 真实 `ProviderManager`/`ProviderCredentialStore`；store 在临时目录；manager 的 environ 为注入的空字典；`requests.get` 替换为替身——**未做真实网络调用**）：

```
[PASS] the models navigation row opens the ModelsPage row=5
[PASS] no key yet: the source is none
[PASS] the key field is masked
[PASS] clear is disabled with nothing saved
[PASS] the key was written to the temporary store file=provider_credentials.json
[PASS] the field no longer holds the typed value
[PASS] the page now reports the key as configured (value never shown)
[PASS] the label does not contain the key
[PASS] the hint says the saved key applies immediately
[PASS] clear is now enabled
[PASS] before the first use the state is derived from the saved key state=available
[PASS] the provider instance received the saved key (hot reload, no restart)
[PASS] with the environment set, the environment wins
[PASS] and the provider would use the environment key
[PASS] the saved key was removed
[PASS] the source is none again
[PASS] the page reports it as unconfigured
[PASS] a key with whitespace is refused
[PASS] the refusal is explained with a stable reason
[PASS] the models page is open for the check
[PASS] the check reports the outcome
[PASS] an authentication failure has its own code
[PASS] the check names the key source it used
[PASS] the page says the same source the manager reports
[PASS] the hint names the source and leaves the key out
[PASS] a network timeout is classified
[PASS] a failed check keeps the saved key
[PASS] no failure text reaches the page
[PASS] a successful check passes
[PASS] the successful check names the saved source
[PASS] with the environment set the check uses it
[PASS] screenshot saved docs\reports\p1_3_models_key.png
0 failure(s)
```

截图 `docs/reports/p1_3_models_key.png`：连通性结果表显示 6 行（连通性通过 / 传输方式 http / 耗时 / 远端模型，以及测试中最后一步）。中文在 offscreen 下为方框（无中文字体，与既有截图同因），布局可核对。

既有验收脚本复跑均 0 failure：`task_f4_b3_01_commands_page_smoke.py`、`task_f4_b3_02_a_commands_plans_smoke.py`、`task_f4_b3_02_b_commands_run_smoke.py`。

运行后核对：`data/provider_credentials.json` **不存在**（真实 `.env` 的 Key 未被读取，也未写入任何真实目录）。

## 5. 已知问题与未完成事项

| 级别 | 问题 | 影响 | 处置 |
|---|---|---|---|
| P3 | 无 Key 时检查显示“失败 / `not_configured`”，而非 `test_connection` 自带的 `no_api_key` | 仅措辞差异：manager 在构造实例前就拒绝，`no_api_key` 只有在“注册项要求 Key 但实例拿到空 Key”时才会出现 | 两个码都有中文标签与建议；不为此放宽状态机 |
| P3 | 检查结果里的来源取自探测结束后的解析；若探测期间被其他线程改了 `.env`，结果行反映的是“现在会用的”而非“刚才用的” | 只可能在外部程序并发修改环境时出现 | GUI 内已冻结全部相关控件；符合“界面 == 现在实际生效”的口径 |
| P3 | `DNS`/`refused`/`reset` 细分依赖 `requests` 把 urllib3 的 `MaxRetryError` 包进 `ConnectionError.args[0]`；裸 `urllib3` 异常直接抛出时只到 `connection_failed`/`request_failed` | requests 2.x（当前 2.34.2）路径正确；未来 requests 改包装方式时细分会退化 | 既有 Fix-3 测试锁定当前行为；本轮加测真实 provider 路径 |
| — | **真实网络**连通性（真实 Key + 真实 DeepSeek 端点）未在自动化中执行；本轮全部用替身响应 | 用户可按 §6 手工验证 | 有意为之：避免将真实 Key 用于自动化、避免网络不确定性 |

未引入新的 P0/P1/P2 问题。

## 6. 人工验收操作步骤

前置：`.venv\Scripts\python.exe -m app.main`（或项目既有的启动方式），**不要**设置 `AI_SAVE_API_KEY=0`。

1. **空状态来源**：打开左侧「AI 模型」页 → “API Key 状态”显示 `deepseek: 未配置` → 提示语为“尚未配置 API Key…”。
2. **无 Key 检查**：点击「检查连通性」→ 结果表出现「deepseek 连通性 = 失败」「错误码 = not_configured」「本次使用的 Key 来源 = 未配置」，提示行写“本次未使用 API Key（来源：未配置），结果不代表账号可用性”。**不出现弹窗**。
3. **保存 Key**：在“API Key”框粘贴一个有效 Key → 点「保存 Key」。期望：输入框清空、状态变 `已配置（值不显示）`、「清除已保存 Key」可用、提示含“当前来源：本应用已保存。建议点击「检查连通性」验证新 Key。”。
4. **保存后检查（真实网络）**：点「检查连通性」→ 期望「通过」、`本次使用的 Key 来源 = 本应用已保存`、有“远端模型”行与耗时。
5. **认证失败**：把保存在应用里的 Key 换成一段无效但格式合法的字符串（如 `sk-invalid-000000000000`）并保存 → 再检查 → 期望「失败 / `unauthorized` / 来源 本应用已保存」，提示建议核对 Key；**状态行仍显示已配置，Key 未被改动**。
6. **环境变量优先**：在项目根目录的 `.env` 中加入（或修改）`DEEPSEEK_API_KEY`，重启应用后：
   - 状态提示应为“环境变量已提供 API Key，优先级高于应用内保存”；
   - 点「检查连通性」→ `本次使用的 Key 来源 = 环境变量（优先级最高）`，与页面上方状态一致。
7. **检查期间冻结**：点「检查连通性」后立刻尝试操作 Key 输入框 / 「保存 Key」/「清除已保存 Key」/ Provider 下拉 / 「刷新状态」→ 均应不可操作；检查完成后自动恢复。
8. **清除后回落**：在环境变量**不**存在的情况下点「清除已保存 Key」并确认 → 状态回 `未配置`，再检查 → 来源 `未配置`。
9. **失败不破坏配置**：步骤 5 之后再点「刷新状态」→ Key 状态仍与检查前一致；关闭并重开应用 → 已保存的 Key 仍在。

提醒：不要把真实 Key 贴进报告、截图或提交记录；截图中的输入框为密码模式，不会显示明文。
