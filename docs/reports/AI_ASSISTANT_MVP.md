# AIDevHub Task F1 — AI Assistant 最小可用版本 — 完成报告

- 分支：`feature/p1.3-provider-manager`（基线 `91017f2`，含 C/D/E 未提交改动）
- 依据：[AI_ASSISTANT_SURVEY.md](AI_ASSISTANT_SURVEY.md)（Task F 盘点）
- 状态：**待审查**（未 commit / push / stash / reset / clean）

---

## 1. 修改文件

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `app/projects/assistant.py` | 新增 | `ProjectAssistantService`、`AssistantTurn`、`AssistantMessage`、对话 prompt、错误类型 |
| `app/ui/assistant_page.py` | 新增 | 对话页：项目/模型选择、对话记录、输入、新建会话、后台调用 |
| `app/ui/main_window.py` | 修改 | 导航新增「AI 助手 Assistant」，注册 `AssistantPage`，占位提示文案 |
| `app/ui/app_services.py` | 修改 | 构造 `ProjectAssistantService`；`ask()` 薄封装 |
| `app/ui/presenters.py` | 修改 | `chat_bubble / chat_transcript / turn_footer / assistant_error_text` 及错误码标签 |
| `tests/test_assistant_service.py` | 新增 | 21 个 Service 测试 |
| `tests/test_ui_assistant_page.py` | 新增 | 9 个页面测试（offscreen，真实 Service + 假模型层） |
| `tests/test_ui_presenters.py` | 修改 | +4 个映射测试 |
| `tests/test_ui_pages.py` | 修改 | 主窗口测试由「四页 + 占位」更新为「五页 + 占位」 |
| `scripts/task_f1_assistant_smoke.py` | 新增 | 真实 DeepSeek 冒烟脚本（只读数据库） |

**未修改**：Provider（`app/ai/*`）、Scanner、CitationCheck、ContextBuilder、ProjectContextReader、Understanding、数据库模型（无新表）。

## 2. 功能说明

### 2.1 Service（`ProjectAssistantService.ask`）

```
ask(project_id, question, history=(), model=None,
    max_tokens=2048, temperature=0.3, budget=None) -> AssistantTurn
```

- **上下文**：每次调用都执行 `ProjectContextReader.read(project_id)` —— 与 AI 理解同一读取路径（Profile / 用户知识 / Git 快照 / 扫描概要 / 技术栈）。上一轮保存的知识或新扫描，下一问即可见（有测试）。
- **Prompt**：`build_assistant_prompt()` 独立组装，顺序为
  指令 → `<project_context>`（`ProjectContext.to_json()` 原文）→ `<context_status>`（completeness / missing_sources / sources / warnings）→ `<conversation_history>`（若有）→ `<current_question>`。
  指令要求：只依据上下文、区分扫描统计 / 工具检测 / 用户知识、路径只证明存在不证明内容、上下文未覆盖要明说、不声称修改了文件。**不复用** Understanding 的 JSON 评测 prompt。
- **多轮**：Provider 每次只接受一条 user 消息（未改 Provider），历史按 `用户：… / 助手：…` 渲染进同一 prompt；只取最近 **10 轮**（`MAX_HISTORY_TURNS`，构造参数可调），单条引用超过 2000 字符截断，空历史不输出该段。
- **参数**：`max_tokens` 默认 **2048**（AI 层默认 64 会截断），`temperature` 默认 0.3，均显式传入；`request_options` 不传，请求形状与既有功能一致。
- **返回 `AssistantTurn`**：回答、model/provider/transport、耗时 ms、上下文与 prompt 字符数、知识条数、引用历史轮数、上下文完整度与警告、token 用量、时间戳；`to_dict()` 可 JSON 序列化，`as_message()` 直接作为下一轮 history。
- **错误**：空问题 → `AssistantEmptyQuestionError(code="empty_question")`，不发请求；项目不存在 → Reader 的 `ProjectNotFoundError`；Provider 失败 → `AssistantProviderFailure`（`UnderstandingProviderError` 子类，携带 provider 原始 code：`no_api_key / rate_limited / timeout / …`，复用 GUI 现有中文错误映射）；非 dict 结果 → `invalid_provider_result`。
- **不持久化**：无表、无文件；会话只在页面内存中。

### 2.2 页面（`AssistantPage`）

- 项目下拉（`refresh_projects()`，`MainWindow` 导航切换时自动刷新并保留选择）、模型下拉（默认模型 + 已启用模型）；
- `QTextBrowser` 展示对话（用户/助手分块 + 页脚：模型、上下文字符数、耗时、历史轮数、完整度、tokens、知识条数）；
- 输入框 + 发送；`Ctrl+Enter` 发送；`BackgroundTask` 执行请求，期间发送/新建会话/项目/模型控件禁用；
- **新建会话**按钮与**切换项目**都会清空对话记录与历史（切换项目后的问题只带新项目的上下文，有测试）；
- 失败时弹窗显示中文说明 + 稳定错误码，并把刚才的问题放回输入框便于重试；不展示原始异常文本；
- 没有项目、空问题、上一问未完成时给出提示，不调用模型。

## 3. 测试结果

```
.venv/Scripts/python.exe -m pytest tests/test_assistant_service.py tests/test_ui_assistant_page.py \
    tests/test_ui_pages.py tests/test_ui_presenters.py -q
# 93 passed

.venv/Scripts/python.exe -m pytest -q
# 914 passed, 8 skipped（Task E 后基线：880 passed / 8 skipped；新增 34 个测试）
```

覆盖点：上下文注入与项目隔离、每问重新读取、历史拼接/顺序/上限/截断/畸形条目跳过、模型与 max_tokens/temperature 参数、空问题离线拒绝、provider 结果失败与异常 → 错误码、空回答不抛异常、页面发送与显示、失败提示与问题保留、新建会话与切换项目清空历史、无项目时安全。

## 4. 真实调用验证（DeepSeek）

`scripts/task_f1_assistant_smoke.py`（只读，未写库），项目 1「AI Dev Hub」：

```
[1] 6733 ms, context 6881 chars, model deepseek-flash, tokens 2834/847
[2] 5811 ms, context 6881 chars, history 1 turn(s)
```

- 第一问回答以扫描事实为依据，并主动说明"knowledge 为空、路径只能证明存在"；
- 第二问正确复述上一轮内容，说明历史拼接生效；
- 模型自报 `deepseek-flash`——是当前配置的默认模型，非页面缺陷。

## 5. 人工验收步骤

1. 启动 GUI（`启动 AI Dev Hub.bat`），左侧选择「AI 助手 Assistant」；
2. 选择项目，输入「用三句话介绍这个项目的整体结构」，Ctrl+Enter 发送，等待回答；
3. 再问「上一轮你说了什么？」——确认回答引用了第一轮；
4. 在「项目」页给该项目加一条知识，再问「我加的知识里写了什么」——确认新知识已进入上下文；
5. 点击「新建会话」——对话与历史清空；再问一句，确认 prompt 不带历史；
6. 切换到另一个项目——记录清空，回答只基于该项目；
7. 断开网络或填错 Key 后发送——应显示中文错误（含错误码），问题文本回到输入框；
8. 模型下拉选择非默认模型再发送，页脚显示的模型应随之变化。

## 6. 剩余问题与边界

1. **历史是文本拼接**：Provider 仍是一条 user 消息；若将来需要真正的 `messages` 协议、流式输出，需要改 Provider 层（本轮按要求未动）。
2. **无持久化**：关闭页面/应用后对话丢失；按本轮边界不做。
3. **上下文未含 Git 提交列表**：仍是最新快照的分支/hash/工作区计数（采集器本来就不持久化提交）。
4. **`deepseek-flash` 为默认模型**：如希望对话用 `deepseek-chat`，在模型页修改默认或在页面下拉选择。
5. **只读工具**：助手不能读取文件内容、不能改代码，回答受上下文信息量约束（这正是指令要求它明说的局限）。
6. 页面当前不支持中途取消正在进行的请求（窗口关闭会取消，与其它页一致）。

未 commit / push / stash / reset / clean，未删除任何 untracked 文件。停在此处等待审查。
