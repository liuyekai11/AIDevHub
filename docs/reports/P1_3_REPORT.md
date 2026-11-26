# P1.3 交付报告：应用内 API Key 配置 + 热重载

日期：2026-11-25　分支：`feature/p1.3-provider-manager`　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

P1.3 此前只有一条配置路线：改 `.env` 再重启。本任务补上第二条——**在 AI 模型页把 Key 存进应用，保存后立即生效，不用重启**。规则固定为一条：**环境变量永远优先于应用内保存**。

## 1. 实际完成的功能

| 功能 | 行为 | 位置 |
|---|---|---|
| 保存 Key | 模型页新增 Provider 下拉、密码输入框、「保存 Key」；Key 写入 `data/provider_credentials.json`，输入框随即清空 | `models_page.py` |
| 热重载 | 保存后服务层调用 `manager.refresh(provider)`，下一次 AI 请求即用新 Key；Provider 状态从 `not_configured` 直接变 `available` | `app_services.save_api_key` |
| 清除 Key | 「清除已保存 Key」（仅在有保存的 Key 时可用），先弹确认框；删除后回落到环境变量或无 Key | `app_services.clear_api_key` |
| 来源状态 | 页面只显示“环境变量 / 本应用已保存 / 未配置”，**从不显示值**；状态行与提示语随来源变化 | `presenters.api_key_source_text/api_key_hint` |
| 环境优先 | 环境变量存在时 `api_key_status` 返回 `env`，Provider 使用环境里的值；此时清除保存的 Key 不影响它 | `credential_store.effective_api_key` |
| 校验 | Key 必须为可打印 ASCII、8–200 字符、无首尾/内部空白；拒绝时页面给出稳定原因码（`key_has_whitespace` 等），不存任何内容 | `credential_store._validate_key` |
| 文件保护 | 64 KiB 上限；JSON 结构 + version 校验；坏文件一律视为“无 Key”不抛错；POSIX 下写入 `0o600`，读到 group/other 可读的文件直接忽略；临时文件 + `os.replace` 原子写 | `credential_store.py` |
| 总开关 | 环境变量 `AI_SAVE_API_KEY`（默认开；`""/0/false/no/off` 关）关闭后页面控件全禁用，且**不删除已保存的 Key** | `app_services.__init__` |
| 兼容 | 对没有 `set_credentials` / `api_key_status` / `manager` 的替身 AI 层全部 duck-typed 回退，GUI-1/F1 既有页面测试语义不变 | `app_services.py` |

**值永不外泄**：存储层没有读取 API 返回值给 UI；`save_api_key` 返回 `{"provider_id","changed"}`；日志只记 `provider_credential: event=… provider=… outcome=…`（测试断言 Key 不出现在日志、提示、标签、返回值中）。

## 2. 修改文件

**新增**
- `app/ai/credential_store.py` — `ProviderCredentialStore`、`KeyRejected`、`CredentialError`、`effective_api_key()`、`api_key_status()`
- `tests/test_credential_store.py` — 62 个用例（2 个 POSIX-only 在 Windows 跳过）
- `scripts/task_p1_3_models_key_smoke.py` — 真实窗口验收（20 项 PASS）
- `docs/reports/p1_3_models_key.png`、`docs/reports/P1_3_REPORT.md`（本文件）

**修改**
- `app/ai/provider_manager.py` — `credential_store` 参数、`credential_store` 属性、`set_credentials()`、`api_key_status()`、`_forget_all()`；`_resolve_config` 改走 `effective_api_key`
- `app/ui/app_services.py` — `AI_SAVE_API_KEY` 开关、store 注入、`save_api_key`/`clear_api_key`/`api_key_source`/`credentials_changed`/`credential_store` 属性
- `app/ui/models_page.py` — Key 保存/清除控件、状态与提示更新
- `app/ui/presenters.py` — `api_key_source_text`、`api_key_hint`、`api_key_save_line`、`key_error_text`；`ERROR_LABELS/ADVICE` 增补 Key 相关码；`no_api_key`/`unauthorized` 建议改为“也可在模型页保存”
- `tests/test_ui_pages.py` — 模型页 7 个新用例；修复 `test_app_services_without_api_key_is_a_normal_state`
- `tests/test_ui_presenters.py` — 3 个新用例
- `tests/test_ui_changes_page.py` — 架构守卫 `test_no_other_production_module_replaces_a_file` 允许列表加 `app/ai/credential_store.py`（它只替换自己的 data 文件，从不写项目文件）

**未改**：F4-B1/B2/B3 全部文件、`background.py`、`main_window.py`、`.env`、`data/` 下任何已有内容。

## 3. 测试结果（真实运行）

专项：

```
pytest tests/test_credential_store.py -q            60 passed, 2 skipped
pytest tests/test_ui_pages.py tests/test_ui_presenters.py \
       tests/test_provider_manager.py -q            198 passed, 2 skipped
```

全量：

```
pytest tests/ -q
1872 passed, 25 skipped in 148.22s (0:02:28)
```

既有验收脚本复跑均 0 failure：`task_f4_b3_01_commands_page_smoke.py`（14 PASS）、`task_f4_b3_02_a_commands_plans_smoke.py`（21 PASS）、`task_f4_b3_02_b_commands_run_smoke.py`（20 PASS）。

新验收脚本 `scripts/task_p1_3_models_key_smoke.py`（真实 `MainWindow` + 真实 `AppServices` + 真实 `ProviderManager`/`ProviderCredentialStore`，store 与 `data/` 被临时目录替换，manager 的 environ 为注入的空字典）：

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
[PASS] screenshot saved docs\reports\p1_3_models_key.png
0 failure(s)
```

脚本运行后核对：`data/provider_credentials.json` **不存在**（真实 `.env` 的 Key 未被读取，也未写入任何真实目录）。

**未做网络调用**：全程未按“检查连通性”，Provider 实例只被构造以核对收到的 Key。

## 4. 已知 BUG 与优先级

| 级别 | 问题 | 影响 | 处置 |
|---|---|---|---|
| P3 | Key 以明文存于 `data/provider_credentials.json`，只靠文件权限（POSIX 0o600）；Windows 无同等限制 | 本机同一账户可读 | 设计如此并在模块 docstring 说明；应用无法保护不归它管的机器 |
| P3 | 环境变量存在时「保存 Key」仍会写入文件（只是不生效） | 用户可能困惑 | 提示语已明说“环境变量已提供，优先级高于应用内保存”；保留写入以便日后移除环境变量后可用 |

未引入新的 P0/P1/P2 问题。

## 5. 尚未完成

- **带屏人工验收**：`scripts/task_p1_3_models_key_smoke.py` 为 offscreen 自动执行；真实带屏逐控件验收需你执行。
- 截图 `p1_3_models_key.png` 中中文为方框（offscreen 无中文字体，与既有截图同因），布局可核对。
- **GitHub 推送**仍因本机到 github.com:443 连接失败而待网络恢复（`git push origin feature/p1.3-provider-manager`）。本轮未提交、未推送。

## 6. 下一项开发任务

基于本轮结论，建议下一项直接编码的功能：**连通性检查与 Key 来源联动**——在模型页“检查连通性”结果行中显示本次探测使用的 Key 来源（env / saved），并在保存 Key 后自动提示“建议点击检查连通性验证新 Key”，不改 B2/AI 层接口。
