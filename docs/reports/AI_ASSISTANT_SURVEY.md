# AIDevHub Task F — AI Assistant 现状盘点（仅盘点，未开发）

- 分支：`feature/p1.3-provider-manager`（基线 `91017f2`，含 Task C/D/E 未提交改动）
- 本轮**未修改任何代码**（`git status` 与上一轮结束时一致）
- 结论先行：**没有对话入口，没有多轮对话，没有完整项目上下文 prompt**。模型层、上下文装配和数据都已具备，缺的是「一层的编排 + 一个页面」。最小版本约 3 个新文件 + 2 处接线，不需要动数据层。

---

## 1. 逐项盘点

### 1.1 独立的 AI Assistant 对话入口 / 多轮对话 —— **未实现**

- 全仓 `assistant` / `conversation` / `chat_history` / `messages` 检索：唯一命中是
  [deepseek_provider.py:424](app/ai/deepseek_provider.py#L424) 的请求体
  `"messages": [{"role": "user", "content": prompt}]` —— 每次调用**只有一个 user 消息**，无 system、无历史。
- 导航里没有 Assistant 入口（[main_window.py:19](app/ui/main_window.py#L19) `NAV_ITEMS` 只有 项目 / 上下文 / AI 理解 / AI 模型 四个真实页面，其余为占位）。
- 「AI 理解」页（[understanding_page.py](app/ui/understanding_page.py)）是**一次性结构化分析**：读上下文 → 发 prompt → 解析固定 JSON → 表格展示。它不保留对话、不能追问，也不是聊天式入口。

### 1.2 自动获取当前选中项目 —— **部分具备（页面内部，非全局）**

- 两个页面各自用 `QComboBox` 记住自己的选择：`ContextPage.project_box`（[context_page.py:80-106](app/ui/context_page.py#L80-L106)）、`UnderstandingPage.project_box`（[understanding_page.py:137-159](app/ui/understanding_page.py#L137-L159)）。
- Projects 页用表格选择：`ProjectsPage._selected_id()`（[projects_page.py:138](app/ui/projects_page.py#L138)）。
- `MainWindow._refresh_page_projects()`（[main_window.py:105](app/ui/main_window.py#L105)）只在导航切换时刷新各页项目列表并保留原选择，**不传递"当前项目"**。
- 故：**没有应用级的"当前项目"**；新页面需要自己的项目选择器（与现有页面模式一致），若要和其它页联动则需在 `MainWindow`/`AppServices` 上加一个轻量信号或共享状态。

### 1.3 Project Profile 与 Project Knowledge 接入 —— **已实现**

- Profile：`ProjectContextReader` 读取 `ProfileRepository.get_by_project`，`ContextBuilder._profile_section / _stack_section / _structure_section` 组装（[context_builder.py](app/projects/context_builder.py)）。
- Knowledge：`KnowledgeRepository.list_by_project(project_id)` → `ContextBuilder._knowledge_section`，**条目原文不改写**、按 `id` 排序，预算不足时只截尾部并标注 `knowledge_completeness="partial"`（[context_builder.py:441-475](app/projects/context_builder.py#L441-L475)）。
- Task E 已打通 GUI 写入路径，保存后下一次读取即生效（有做手工验收记录）。

### 1.4 Scanner 结构 / 技术栈 / 扫描状态接入 —— **已实现**

`context.structure` 段包含：`available, files_scanned, total_bytes, directories_scanned, truncated, budget_hit, error_count, category_coverage, code_first, key_files{size,mtime}, key_files_omitted, entry_files, manifest_files`（Task C/D）；技术栈在 `context.technical_stack`（含 `evidence` 路径与 `confidence`）。扫描不完整信号（`truncated/budget_hit/code_first`）在任何预算下都保留（Task D §3）。

### 1.5 Git 分支 / 提交 / 工作区状态 —— **部分**

| 项 | 状态 | 位置 |
| --- | --- | --- |
| 在上下文里的内容 | 仅**最新快照**：分支、提交 hash、脏工作区计数、ahead/behind、错误 | `ContextBuilder._git_section`，数据来自 `GitSnapshotRecord` |
| 采集能力 | `GitAnalyzer` 能采集 `recent_commits`（`GitCommit` 列表） | [git_analyzer.py:43, 366](app/projects/git_analyzer.py#L366) |
| **提交记录是否进上下文** | **不持久化**：`to_status_summary()` 明确"recent commits are deliberately not persisted"（[git_analyzer.py:99-102](app/projects/git_analyzer.py#L99-L102)） | — |

→ 若 Assistant 需要"最近提交"，需要额外调用 `GitAnalyzer().analyze(path)`（只读、无会话），**不要**改快照表结构（这是既有设计决定）。

### 1.6 组织成实际发送给模型的项目上下文 —— **已实现，但只服务"理解"任务**

调用链：
`ProjectContextReader.read(project_id)` →（B4）`ContextBuilder.build(...)` → `ProjectContext.to_json()` → `build_prompt(context_json=..., status=..., warnings=...)`（[prompts.py:136](app/projects/understanding/prompts.py#L136)）→ `AIService.chat(prompt, ...)` → `DeepSeekProvider.chat`。

- 上下文装配、预算裁剪、状态块：**可直接复用**。
- **但** `build_prompt` 的 `_INSTRUCTIONS` 是针对"输出固定 JSON 结构"的理解任务写的（`PROMPT_VERSION = "1.2"`，`REQUIRED_SECTIONS` 等），**不能直接给对话用**——模型会被要求输出评测 JSON 而不是回答问题。
- 复用点应是 `ProjectContext.to_json()` + `ContextReadResult`（status/completeness/warnings），自己拼一个对话用 prompt。
- 预算：理解任务默认 `DEFAULT_MAX_CONTEXT_CHARS = 120_000` 字符，实测真实 Unity 工程约 11k 字符，对话场景足够。

### 1.7 上下文切换 / 对话历史 / 模型配置 —— **模型配置有，其余没有**

| 能力 | 状态 | 位置 |
| --- | --- | --- |
| 模型注册 / 选择 / 默认模型 | 已有 | `AIService.available_models()`、`AppServices.default_model`、`UnderstandingPage.model_box`（"使用默认模型" + 启用模型列表） |
| Provider 状态 / 连通性检查 | 已有 | `AIService.check_provider`、`ModelsPage` |
| **对话历史**（内存或持久化） | **无** | 无表、无内存对象 |
| **上下文切换**（对话中途换项目） | **无** | — |
| Token/用量信息 | 理解结果里有 `prompt_tokens/completion_tokens`（`_model_info`，[service.py:1461](app/projects/understanding/service.py#L1461)） | 可沿用展示方式 |

补充：`AIService.chat` 的默认 `max_tokens=64` —— 对话调用必须显式传大值（理解服务传入 `DEFAULT_MAX_TOKENS`）。

---

## 2. 当前实际调用链（模型调用相关，全量）

```
GUI 页面 (UnderstandingPage / ModelsPage)
   └─ AppServices
        ├─ ProjectUnderstandingService.understand(project_id, model=...)
        │     ├─ ProjectContextReader.read(project_id)        # 1 个短只读会话
        │     │     ├─ ProjectRepository.get
        │     │     ├─ ProfileRepository.get_by_project
        │     │     ├─ KnowledgeRepository.list_by_project     # ← 用户知识在此进入
        │     │     └─ GitSnapshotRepository.list_by_project   # 最新有效快照
        │     │     └─ ContextBuilder.build → ProjectContext (含 structure/stack/knowledge)
        │     ├─ build_prompt(context_json, status, warnings)  # understanding/prompts.py
        │     ├─ AIService.chat(prompt, model, max_tokens, temperature, request_options)
        │     │     └─ ProviderManager.resolve(model) → DeepSeekProvider.chat
        │     │           └─ {"messages": [{"role": "user", "content": prompt}]}
        │     └─ parse_understanding(text) → CitationCheck → ProjectUnderstandingResult
        └─ ModelsPage → AIService.check_provider / provider_state / available_models
```

**没有**任何面向"问答/对话"的服务类或页面。

---

## 3. Task F 最小可用版本建议（MVP）

目标：一个能用的「AI 助手」页——选项目、提问、基于真实项目上下文回答、保留本次会话的多轮历史、可切换项目。

### 3.1 新增 `app/projects/assistant.py` — `ProjectAssistantService`（编排层）

- 构造：`(reader: ProjectContextReader, ai_service: AIService, budget: ContextBudget|None)`；
- `ask(project_id, question, history=(...), model=None, max_tokens=2048)`：
  1. `read = reader.read(project_id, budget=self._budget)`（复用，不改）；
  2. 组 prompt：system 指令（"只依据给定项目上下文回答；上下文未覆盖的内容要明确说不知道；区分'扫描统计'与'用户知识'"）+ `<project_context>{context.to_json()}</project_context>` + `<context_status>{completeness/missing_sources/warnings}</context_status>`；
  3. **多轮**：DeepSeek 的 payload 目前硬编码单个 user 消息。两种做法：
     - **(a) 无侵入（推荐 MVP）**：把历史拼进同一个 user 消息文本（`"用户：…\n助手：…\n用户：<最新问题>"`）。不改 provider，不碰已验收的请求形状。
     - (b) 给 `BaseProvider.chat` / `DeepSeekProvider.chat` 增加可选 `messages` 参数——改动模型层，需回归 P1.2/P1.3 的所有 provider 测试。**不建议**在 MVP 做。
  4. `AIService.chat(...)`，沿用 `UnderstandingProviderError` 的错误码映射（`app/ui/presenters.ERROR_LABELS` 已覆盖 timeout/rate_limited/unauthorized/…）；
  5. 返回 `AssistantTurn(reply, model_info, context_chars, knowledge_entries, took_ms)` 这类小 dataclass，不持久化。
- 复用边界：只调用 `reader.read` + `ai.chat`，不重写上下文装配、不做 CitationCheck（那是评测逻辑，非对话）。

### 3.2 新增 `app/ui/assistant_page.py` — `AssistantPage`

- 顶部：项目下拉（同 Context/Understanding 页模式，`refresh_projects()` 供 `MainWindow._refresh_page_projects` 调用）+ 模型下拉（同 Understanding 页）+「新会话」按钮；
- 中部：`QTextBrowser` 只读的对话记录（用户/助手分段，附耗时与上下文字符数）；
- 底部：`QPlainTextEdit` 输入 + 发送按钮，`BackgroundTask` 后台执行（沿用 `app/ui/background.py`，与 Understanding 页相同的禁用/恢复模式）；
- 切换项目或点「新会话」清空历史（这就是 MVP 的"上下文切换"）；
- 无 API Key 时给出 `no_api_key` 提示而非崩溃（`AppServices.api_key_configured()` 已有）。

### 3.3 接线

- `main_window.py`：`NAV_ITEMS` 增加 `("AI 助手 Assistant", "assistant")`，`builders` 注册 `AssistantPage`；
- `app_services.py`：加 `self.assistant_service = ProjectAssistantService(reader=self.reader, ai_service=self.ai_service)` 和 `def ask(self, project_id, question, history, model=None)`；
- `presenters.py`：加 `chat_transcript(system_reply_pairs)` / `assistant_turn_footer(turn)` 之类的纯映射函数。

### 3.4 MVP 明确不做

- 对话持久化（新表/新迁移）——除非验收要求"重启后历史还在"；
- Provider `messages` 多轮协议改造；
- 流式输出；
- 把 Git `recent_commits` 放进上下文（可直接在 prompt 里用现有快照字段；需要提交列表时再在 service 内调用 `GitAnalyzer`，读时无会话）；
- 工具调用/代码检索（CitationCheck 等保持原样）。

---

## 4. 建议修改的文件

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `app/projects/assistant.py` | 新增 | `ProjectAssistantService` + `AssistantTurn` |
| `app/ui/assistant_page.py` | 新增 | 聊天页（项目/模型选择、历史、后台调用） |
| `app/ui/main_window.py` | 修改 | 导航项 + builders 注册 |
| `app/ui/app_services.py` | 修改 | 构造 assistant service、`ask()` 薄封装 |
| `app/ui/presenters.py` | 修改 | 对话记录/用量文本映射 |
| `tests/test_assistant_service.py` | 新增 | 用 fake `AIService`：上下文注入、多轮拼接、项目隔离、错误码、无知识/无扫描时的降级 |
| `tests/test_ui_assistant_page.py` | 新增 | offscreen：发送→显示、失败提示、切换项目清空历史 |

**不改**：Scanner、CitationCheck、`ContextBuilder`、`ProjectContextReader`、`understanding/`、provider 层、数据库模型。

---

## 5. 风险与注意点

1. **上下文体积**：真实工程上下文约 11k 字符，加历史后仍远低于 120k 默认预算；长会话需在 service 侧限制保留轮数（建议 10 轮）。
2. **max_tokens 默认 64**：对话必须显式传值，否则回答被截断。
3. **系统消息缺失**：provider 只发 user 消息；MVP 把 system 指令与历史一并放进 user 内容，避免改模型层。
4. **错误信息**：`UnderstandingProviderError` 的 code 已映射为中文提示，直接复用；不要展示原始异常文本（沿用 `view.error_text`）。
5. **Git 提交列表**：上下文目前只有分支/hash/工作区计数，没有提交标题；如需，在 assistant service 内只读调用 `GitAnalyzer`，不要改快照表。

盘点结束，未做任何代码修改，等待下一轮开发授权。
