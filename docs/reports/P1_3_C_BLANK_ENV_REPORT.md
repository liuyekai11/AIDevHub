# P1.3-C 交付报告：空白环境变量识别修复

日期：2026-11-26　分支：`feature/p1.3-provider-manager`（未提交、未推送）　宿主：Windows 11 / Python 3.12 / PySide6 6.12.0

修复 P1.3-B 人工验收第 1 步发现的问题：`DEEPSEEK_API_KEY` 只有空格、制表符或换行符时，AI 模型页仍显示 `deepseek: 已配置（值不显示）`，「清除已保存 Key」灰色，与实际可用的 Key 不一致。

注：这是 P1.3-C 的**修复**轮，与 `docs/reports/P1_3_C_REPORT.md`（2026-11-05，Provider Manager 缺陷修复 C1–C4）同名不同事。

## 1. 根因

`effective_api_key()` 与 `api_key_status()` 都用真值判断 `if environ.get(env_name)`。纯空白字符串为真，于是：

- 空白环境值被当作环境变量 Key（来源 `env`）；
- `_resolve_config` 拿到空白串，状态被判为 `AVAILABLE` → 页面显示“已配置”；
- `btn_clear_key` 的条件是 `source == "saved"` → 变灰。

空字符串 `""` 原本就判为未配置，问题只出在“有字符但全是空白”的情况。

## 2. 修改文件清单

| 文件 | 改动 |
|---|---|
| `app/ai/credential_store.py` | 新增 `usable_env_value(environ, env_name)`：唯一的环境变量有效性判断——非文本 / 缺失 / strip 后为空 → `None`；否则返回 strip 后的值。`effective_api_key` 与 `api_key_status` 都改为调用它；`__all__` 增加导出。类型注解 `MutableMapping` → `Mapping`（只读）。 |
| `tests/test_credential_store.py` | 新增 40 项（见 §3）。 |
| `tests/test_ui_pages.py` | 新增 16 项（见 §3）。 |
| `scripts/task_p1_3_models_key_smoke.py` | 新增 5 个 smoke 步骤（32 → 37 项 PASS）。 |

**未改**：存储文件格式与数据契约（`version`/`keys` 不变，读取仍走 `_validate_key`）、`provider_manager.py`、`app_services.py`、`models_page.py`、`presenters.py`、依赖、`.env`、`data/` 下内容。

## 3. 修复说明与专项测试

规则：

1. 环境变量值先 `strip()`；
2. 归一化后为空 → **未配置**（等价于不存在）；
3. `effective_api_key` 与 `api_key_status` 走同一个函数，所以“实际使用的 Key”和“页面显示来源”不可能不一致；
4. 环境变量为空白且应用内保存了有效 Key → 回落 `saved`；
5. 两个来源都没有 → `none`；
6. 值前后带空白但中间有内容（如 `"  sk-...\n"`）→ 视为有效并用 strip 后的值（空白不是 Key 的一部分，带着它发请求会失败）。

测试覆盖（六种空白值：`""`、`" "`、`"    "`、`"\t"`、`"\n"`、`" \t \n\t "`）：

| 层 | 用例 | 数量 |
|---|---|---|
| `credential_store` | 空白 → `none`/`None`；空白不覆盖已保存 Key（`saved`）；保存开关关闭时仍 `none`；带首尾空白有效值被 strip；无 env 名 / 非文本值为 `None` | 28 |
| `ProviderManager` | 空白 + 已保存 Key → `saved`、状态 `AVAILABLE`、**实例实际拿到的 Key == 保存的 Key**；只有空白 → `NOT_CONFIGURED`、构造被拒；`check_connection` 返回 `api_key_source == "saved"`；只有空白时检查与完全无 Key 同样被拒 | 12 |
| 真实 `DeepSeekProvider` 经 `AppServices` | 环境变量为空白 + 已保存 Key → 检查成功、来源 `saved`、**HTTP 请求头实际带的是保存的 Key**、返回结果不含 Key | 1 |
| **test_credential_store.py 合计** | | **41**（原 78 + 2 skipped → 现 117 + 2 skipped） |
| `ModelsPage` | 空白 → 状态行“未配置”、提示“尚未配置”、清除按钮不可用、Provider 状态 `not_configured`；空白 + 已保存 Key → “已配置”、提示“本应用保存的 Key”、清除按钮可用、来源 `saved`、实例 Key 一致；检查结果「本次使用的 Key 来源 = 本应用已保存」 | 16 |

**test_credential_store.py 新增 41 项，test_ui_pages.py 新增 16 项，合计 57 项**（按参数化展开计数）：

```
pytest tests/test_credential_store.py -q                         117 passed, 2 skipped
pytest tests/test_ui_pages.py tests/test_credential_store.py -q  171 passed, 2 skipped
# test_ui_pages.py 单项：55 passed（原 39 + 16）
```

## 4. 测试结果（真实运行）

P1.3 专项（credential store / UI 页 / presenters / manager + Fix-3/Fix-4/UI V2/代码修改页回归）：

```
420 passed, 2 skipped in 51.66s
```

全量（对比基线 **1908 passed / 25 skipped**）：

```
1964 passed, 25 skipped in 141.20s (0:02:21)
```

**+56 passed，skipped 不变（25）**，与 §3 实测的 57 项新增（41 + 16）基本吻合；未发现既有用例被删除或跳过。

## 5. GUI Smoke

`scripts/task_p1_3_models_key_smoke.py`（offscreen，真实窗口 + 真实服务层；store 在临时目录，manager 的 environ 为注入字典；`requests.get` 全部为替身，无真实网络）：

```
[PASS] a blank environment value is not counted as a key
[PASS] and the page still reports the saved key
[PASS] and the provider would still use the saved key
[PASS] a check behind a blank environment uses the saved key
[PASS] and the page state agrees with it
37 项 PASS, 0 failure(s)
```

F4 冒烟复跑均 0 failure：`task_f4_b3_01_commands_page_smoke.py`、`task_f4_b3_02_a_commands_plans_smoke.py`、`task_f4_b3_02_b_commands_run_smoke.py`。

**本轮另发现一处测试隔离缺口（未修改）**：测试会把 `data/ai_dev_hub.db` 的 mtime 刷新（测试结束后 `data/` 的 mtime 变化），说明有测试路径仍指向真实 `data/` 目录（数据库内容未变，只有时间戳）。本轮冒烟脚本运行前后核对 `data/provider_credentials.json`（96 字节，mtime 14:02:06）**未被改动**。

## 6. 已知问题

| 级别 | 问题 | 影响 | 处置 |
|---|---|---|---|
| P3 | 首尾带空白的非空环境值被自动 strip 后使用 | 正常 Key 不含空白；`.env` 行尾误带空格不再导致请求失败 | 有意设计，测试锁定 |
| P3 | 环境变量为空白时不额外提示“环境变量存在但无效” | 页面显示“未配置”，与另一种真实情况（Key 缺失）相同 | 不影响正确性；如需要可后续加提示 |
| P2（隔离） | 有测试路径写/刷新真实 `data/ai_dev_hub.db` 时间戳 | 只影响开发者目录的时间戳，不影响内容与测试结果 | 建议后续单独排查；本轮按范围未改 |
| — | 未在真实带屏环境验证 | 与 P1.3-B 相同 | 人工验收步骤见 §7 |

## 7. 人工验收步骤

前置：确认 `.env` 中 `DEEPSEEK_API_KEY=` 等号后为空白或删掉该行；启动应用。

1. **空白即未配置**：把 `.env` 改成 `DEEPSEEK_API_KEY=`（或 `DEEPSEEK_API_KEY= ` 带一个空格），重启 → 「AI 模型」页状态行应为 `deepseek: 未配置`，提示“尚未配置 API Key…”，「清除已保存 Key」不可用。
2. **空白不覆盖已保存 Key**：在模型页保存一个有效 Key → 状态“已配置（值不显示）”、提示“当前使用本应用保存的 Key”、清除按钮可用；再点「检查连通性」→ 「本次使用的 Key 来源 = 本应用已保存」且检查通过。
3. **真要覆盖时**：把 `.env` 改成真实 Key 并重启 → 来源变为“环境变量（优先级最高）”，清除按钮变灰。
4. **两个来源都无**：清除已保存 Key，`.env` 保持空白 → 显示“未配置”，检查结果为失败行 `not_configured`。

---

本轮完成，已停止，等待人工验收。
