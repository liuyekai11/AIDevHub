# F3 代码分析与修改建议 任务设计

设计日期：2026-11-16
状态：决策已确认（2026-11-16），F3-A 已按确认结果实施（见第 11 节）
前置：F1（AI 助手问答）、F2（只读项目文件材料）、UI V2（三栏工作台 + 共享
`ProjectState`）已完成并通过验收；当前分支 `feature/p1.3-provider-manager`。

---

## 0.1 已确认的五项决策（2026-11-16，正式生效）

| # | 决策 | 执行方式 |
| --- | --- | --- |
| 1 | **新增第 6 个可用页面「代码分析」** | `NAV_ITEMS` 追加一项（F3-D）；现有 6 个占位项原样保留，既有导航索引不改变含义 |
| 2 | **Windows 不做路径级枚举** | Windows 上只接受用户明确指定的文件/符号，读取全部经 F2；**Linux/macOS 无此新增能力**——F2 的目录枚举在 M1 上同样不对外，F3 不新增任何平台差异化的遍历实现。不得降低 F2 安全标准 |
| 3 | **预算固定** | 结构索引 `max_chars = 20 000`、定位与影响摘要 `8 000`，写死为常量默认值，不提供配置界面 |
| 4 | **结果只存页面内存** | 不写库、不落盘、不缓存到磁盘 |
| 5 | **建议只给说明与 diff 片段** | 不导出文件、不自动修改；F3 代码中不存在写文件/执行命令的调用 |

> 第 2 条相对本文初稿的差异：初稿曾提议“Windows 用 `os.scandir` 名称枚举 +
> F2 校验读取”的两段式，以及“Linux/macOS 复用 F2 遍历”。用户确认后两者都
> **不做**：F3-A 的输入只有调用方显式给出的路径列表，分析层自身不遍历任何
> 目录。初稿中与 §4.1 `files.py`、§8 两段式、§9 相关风险条目均按此更正。

---

## 0. 本轮范围与约束

本文件只做三件事：盘点现有可复用能力、定义 F3 的功能边界与模块、给出拆分与
验收标准。本轮**不修改任何生产代码**，也不触碰 F2 遗留的 7 个工作区文件
（`app/projects/file_access.py`、`app/projects/assistant.py`、
`tests/test_file_access.py`、`tests/test_assistant_service.py`、
`tests/test_ui_assistant_page.py`、`scripts/task_f2_file_access_smoke.py`、
`docs/reports/F2_FILE_ACCESS_IMPLEMENTATION.md`）。

---

## 1. 当前项目架构分析

### 1.1 已有能力（F3 的复用底座）

```text
ProjectContextReader.read(project_id)        -> ContextReadResult
    存储事实：项目行、扫描快照、技术栈、Git、用户 Knowledge、完整度/缺失来源/警告
    （只读，不碰文件系统）

ProjectFileAccess(project_root)               -> 只读文件访问（F2）
    read_text / list_dir / search / find_definitions / collect
    预算、忽略目录、符号链接拒绝、Windows 走目录枚举限制

ProjectUnderstandingService.understand()      -> 结构化“项目理解”（证据分级）
ProjectAssistantService.ask()                 -> 单轮问答（上下文 + 材料 + 历史）

AppServices（UI 门面）                         -> 以上服务的薄封装
ProjectState（UI V2）                          -> 五页面共享当前项目
background.BackgroundTask + reset_all()        -> 页面统一的异步执行与取消
presenters.py                                 -> 纯函数展示（行、文案、错误码映射）
```

### 1.2 与 F3 直接相关的既有事实

1. **没有任何语法级分析**。全仓 `app/` 下不存在 `ast`、tree-sitter、jedi、
   astroid、libcst、LSP/ctags、符号表、导入图或调用图的代码。唯一“结构感”的
   功能是 `file_access.find_definitions()`——基于 `_DEFINITION_RULES` 正则的
   **文本近似**，会命中注释/字符串里的同名文本，且不区分重载、嵌套与可见性。
2. **第三方依赖只有** PySide6、SQLAlchemy、openai、pydantic、python-dotenv、
   pytest（另有 Pygments 2.21.0 间接可用，但当前代码未使用）。**没有**
   jedi / radon / networkx / tree-sitter。Python 标准库 `ast` 可用，运行于
   Python 3.12。
3. **Provider 只有单轮 `chat(prompt)`**：`AIService.chat()` →
   `BaseProvider.chat(model, prompt, max_tokens, temperature, request_options)`
   返回 `{success, text, transport, ...}`；没有 tools / function calling /
   多轮 messages 协议，也没有流式。F1 的历史是文本拼接，不是 messages。
4. **F2 的 `collect()` 已具备“文件 + 关键词”统一预算**：一份 `max_chars`（助手
   默认 40 000）同时约束文件摘录与搜索命中，超限以 `materials_truncated` 记账。
5. **F2 在 Windows 上的硬限制**：`list_dir` / `search` / `find_definitions` 在
   Windows 一律整体拒绝（`project_root_unavailable` + `walk_refused=True`），
   因为无法按目录句柄枚举；`read_text` 仍可用（句柄校验）。
6. **F1 / F2 的报告都明确排除了**：模型自主多步工具调用、持久索引 / 向量检索、
   语义代码搜索（tree-sitter / LSP / ctags）、读非文本文件、执行命令、写文件或
   修改代码。F3 的设计必须不推翻这些结论，只能在其上增量。
7. **`app/projects/**` 永不 import `app/ai/**`**（P1.4 §5.3）。AI 调用只能经
   `AIService` 注入，业务层不得直接实例化 Provider、不得硬编码模型名。
8. **`AppServices` 没有直接的文件读取封装**：F2 的文件能力目前只经
   `ask(file_paths=..., search_keywords=...)` 间接生效。F3 需要自己的只读入口。

---

## 2. F3 目标与边界

### 2.1 目标（本阶段对外承诺）

> 给定当前项目与一个“问题”（错误描述、现象、或要改的需求），AI Dev Hub 能：
> **定位代码 → 说明相关函数/类/模块如何关联 → 评估改动影响面 → 产出可审查的
> 修改建议**，全部以证据分级展示，且**不写入项目、不执行任何命令**。

### 2.2 与 F2、F1、F4 的边界

| 能力 | 归属 | F3 的处理 |
| --- | --- | --- |
| 只读读文件、列目录、字面搜索、定义猜测 | F2（已完成） | 直接复用 `ProjectFileAccess`，不重写 |
| 只读安全策略（预算、忽略、链接拒绝、Windows 枚举拒绝） | F2 | 原样继承，F3 不放松任何一条 |
| 单轮问答（上下文 + 用户手选材料） | F1 | 保持现状；F3 是新页面/新服务，不改 `ask()` 语义 |
| 项目理解（概览/架构/风险，证据分级） | 理解服务 | F3 只读它的结果作背景，不重跑 |
| **代码结构抽取（函数/类/模块/导入/引用）** | **F3** | 新建 |
| **问题定位（关键词 → 候选文件/定义 → 排序）** | **F3** | 新建 |
| **关联分析（定义 → 引用点、模块 → 导入关系）** | **F3** | 新建 |
| **修改影响分析（改动点的引用/依赖扇出、风险分级）** | **F3** | 新建 |
| **修改建议生成（结构化建议，含证据与风险）** | **F3** | 新建（输出为文本/diff 样式，不落盘） |
| 自动修改代码、批量打补丁、自动执行测试/命令、Git 提交 | F4 | **不做**，也不预埋执行通道 |
| 向量索引 / 语义检索 / LSP 服务 / tree-sitter 依赖 | — | **不做**（保持零新依赖） |

一句话边界：**F3 只“看”和“说”，不“改”和“跑”。** 产出的建议是给人审阅的
结构化文本（可含统一 diff 样式片段），不写回项目目录，也不生成可执行脚本。

### 2.3 证据分级（沿用理解服务的语义）

F3 的每条结论必须带证据等级，否则不得展示为事实：

| 等级 | 含义 | F3 中的来源 |
| --- | --- | --- |
| `verified` | 由本地解析/文本匹配直接得到，可复现 | `<GEN>` 结构索引、F2 搜索结果 |
| `inferred` | 模型据此推断 | 模型对关联/影响的解释 |
| `unknown` | 数据不足或模型未给依据 | 必须显式列出“无法判断”的原因 |

模型给出的文件路径/行号/符号名必须能在本次提交给模型的事实集中找到，否则降级
为 `inferred` 并在 `warnings` 中记一笔（沿用理解服务的引用校验思路，校验逻辑
独立实现，不 import 理解服务内部函数）。

---

## 3. 目标架构

```text
app/
  projects/
    analysis/                     （新）纯本地、无 AI、无 DB
      __init__.py                 导出 AnalysisService / 模型
      models.py                   CodeSymbol / SymbolRef / ImportEdge / FileSummary ...
      structure.py                （a）源码结构抽取：python(ast) + 其他(正则)
      references.py               （b）引用/导入关系：本地正则 + F2 搜索兜底
      locate.py                   （c）问题定位：关键词 → 候选，排序与打分
      impact.py                   （d）影响分析：符号/文件的扇出与风险分级
      budgets.py                  统一预算与截断记账（复用 F2 常量语义）
    analysis_advisor.py           （新）F3 AI 门面：AIService 注入，组装建议
    analysis_prompt.py            （新）提示词构造 + 输出解析（纯函数）
    files.py                      （新）只读文件发现：一次 stat，输出候选清单
  ui/
    analysis_page.py              （新）中间工作区“代码分析”页
    app_services.py               （改）增加 3 个薄封装
    presenters.py                 （改）增加纯函数展示行
    main_window.py                （改）导航接入新页面
tests/
  test_analysis_structure.py      新
  test_analysis_references.py     新
  test_analysis_locate.py         新
  test_analysis_impact.py         新
  test_analysis_advisor.py        新（Mock AIService）
  test_ui_analysis_page.py        新（offscreen）
docs/reports/F3_*.md              各阶段报告
```

依赖方向（不变）：

```text
UI → AppServices → {AnalysisService, AnalysisAdvisor, ProjectContextReader,
                    ProjectAssistantService, ProjectUnderstandingService}
AnalysisService      → ProjectFileAccess（F2），标准库 ast/re，绝无 AI、绝无 DB 写入
AnalysisAdvisor      → AIService（注入）+ AnalysisService 输出，绝无文件写入
app/projects/**      ↛ app/ai/**（只经构造函数注入的 AIService）
```

---

## 4. 模块职责

### 4.1 `files.py` — 只读文件发现（F3 的地基）

- 职责：在**无符号链接跟随、无忽略目录、有预算**的前提下，一次性列举项目内
  源码候选文件（`path, suffix, size, mtime`），按源码后缀分桶。
- 平台策略：
  - 有目录句柄能力（Linux/macOS）时复用 F2 的 `ProjectFileAccess._walk_*`
    语义思想，但 F3 **不修改 `file_access.py`**，在 `files.py` 内实现同预算的
    `os.scandir` 遍历（跳过 `DEFAULT_IGNORE_DIRS`、拒绝链接组件）。
  - Windows：`os.scandir` 仍可用于**列举名称**（F2 拒绝的原因是按句柄枚举无法
    证明身份）；F3 采用“名称枚举 + 随后逐文件 `read_text` 通过 F2 句柄校验”
    的两段式：列举只是候选，**每个被读取的文件仍走 F2 `read_text`**，因此
    链接/逃逸在读取时被拒绝，安全结论不被削弱。此点必须在实现前由用户确认
    （见决策点 2）。
- 输出：`FileInventory{files, files_skipped, bytes_scanned, truncated,
  truncated_reason, elapsed_ms}`，与 F2 的记账风格一致。

### 4.2 `structure.py` — 源码结构抽取（“函数/类/模块”事实层）

- Python（`.py/.pyw`）：用标准库 `ast` 做**真解析**：
  - 模块级：`Import` / `ImportFrom` 边；
  - 定义：`ClassDef` / `FunctionDef` / `AsyncFunctionDef`（记录 `name`、
    `qualname`、`lineno`、`end_lineno`、`decorator_list`、父符号）；
  - 引用：`Name` / `Attribute` 中出现的标识符（只记名称与行号，不构建类型推导）；
  - 字符串/注释内文本不参与符号判断（相对 F2 正则的实质提升）。
- 其他语言（.js/.ts/.jsx/.tsx/.cs/.java/.go/.rs/.c/.cpp/.vue/.svelte）：复用
  `file_access.DEFINITION_SUFFIXES` 与 `_DEFINITION_RULES` 的**数据**（import
  该模块的公开常量，不复制正则），但**排除注释与字符串行**：简单行级过滤器
  （`//`、`#`、`/* */` 块状态、引号跨行折中处理），失败时回退到 F2 的裸正则
  并标记 `approximate=True`。
- 每个文件的输出 `FileSummary{path, symbols, language, parse: "ast"|"regex",
  approximate, warnings}`；`StructureIndex{files, module_imports, unresolved_imports,
  truncated, elapsed_ms}`。
- 单文件上限：复用 F2 的 256 KiB / 20 000 字符语义（超限文件跳过并记账）。
- 不解析非源码格式（JSON/XML/资源文件按“数据文件”计入清单，不抽符号）。

### 4.3 `references.py` — 引用与导入关系（关联分析）

- 输入：`StructureIndex` + 用户给定的符号名或文件路径。
- 本地正则扫描：只扫“可能引用该符号”的文件（按名称出现在 `symbols` 或文本中
  预筛），产出 `SymbolRef{path, line, kind: "import"|"call"|"text", text}`。
- 依赖 F2 的 `search()` 作为兜底（系统侧调用，用户不可见），并显式报告
  `walk_refused` 的情况——此时引用分析降级为“仅结构索引内的名称匹配”，在
  结果中标注 `references_complete=False`。
- 输出：`ReferenceReport{target, references, files_scanned, complete, notes}`。

### 4.4 `locate.py` — 问题定位（问题 → 代码）

- 输入：用户的问题描述（自然语言/报错文本）+ 可选的显式文件/符号。
- 步骤（全部本地可复现）：
  1. 从问题文本抽取标识符候选（大写下划线、驼峰、`path:line`、异常类名）；
  2. 用 F2 `search()` 与 `structure` 的符号表匹配，打分（定义命中 > 精确词
     命中 > 模糊命中；同名多定义按“距问题路径近/被导入次数多”排序）；
  3. 产出 `Location{path, line, symbol, kind, score, why}` 列表，`why` 是
     可读的本地依据（如“定义于 assets/loader.py:42”“出现在 7 个文件”）。
- 未找到时的行为：明确返回“本地未定位”结论和已尝试的关键词清单，**不编造**；
  AI 只能在此基础上补充“推断”。

### 4.5 `impact.py` — 修改影响分析

- 输入：一组改动点（文件/符号/行区间）。
- 本地计算（不做跨语言类型推导，只做可达的语法级事实）：
  - 直接引用者数量与清单（来自 `references`）；
  - 文件级导入扇入/扇出（来自 `module_imports`）；
  - 同文件内调用关系（Python `ast` 内的 `Call` 名称匹配）；
  - 被理解服务标为“核心模块”的命中（只读 `ProjectUnderstandingResult`，不重跑）。
- 风险分级（本地、确定性的规则，可测试）：
  - `low`：仅被 0–1 个文件引用，且不在核心模块清单；
  - `medium`：2–5 个引用或涉及导入边；
  - `high`：>5 个引用、被其他模块公共导入、或命中核心模块；
  - `unknown`：索引被截断、文件无法解析、Windows 下引用不完整。
- 输出 `ImpactReport{change_points, risk, affected_files, affected_symbols,
  reasons, complete, warnings}`。**影响分析是“提示”不是“保证”**，docstring 与
  UI 文案都要写清这一点。

### 4.6 `analysis_advisor.py` — AI 建议生成（F3 的“说”）

- 注入 `AIService`（与理解/助手一致），不直接实例化 Provider、不硬编码模型。
- 输入：`AnalysisRequest{project_id, question, target_files, target_symbols,
  model, max_tokens, temperature}`。
- 流程：
  1. `reader.read(project_id)` 取项目上下文（与 F1 一致，保证每次最新）；
  2. `files` + `structure` + `locate` + `impact` 产出**事实包**（带预算截断）；
  3. `analysis_prompt.build_prompt(...)` 组装单轮提示词（结构同 F1：指令 →
     项目上下文 → 事实包 → 问题 → 输出格式）；
  4. 一次 `AIService.chat()`；解析 JSON（复用理解服务的“多对象合并 + 平衡括号”
     思路，但**实现放在 `analysis_prompt.py`**，不 import 理解服务内部函数）；
  5. 引用校验：模型提到的路径/符号/行号必须出现在事实包中，否则降为
     `inferred` + `warnings`；
  6. 返回 `AnalysisResult`。
- `AnalysisResult`（dataclass，冻结，含 `to_dict`）：
  `project_id, question, problem_statement, locations:[EvidenceItem2],
  relationships:[EvidenceItem2], impact:ImpactReport, suggestions:[Suggestion],
  context_completeness, analysis_warnings, model_info, tokens, elapsed_ms,
  analysis_version="1.0"`。
- `Suggestion{title, change_kind: "fix"|"refactor"|"defensive"|"test",
  target_files, rationale, snippet(diff 样式文本), risks, confidence, evidence}`。
  `snippet` 只在模型确实给出时展示，并附“仅供参考，未写入磁盘”的固定标注。

### 4.7 `ui/analysis_page.py` — 展示

- 布局约定与其它页面一致：薄页面 + `AppServices` + `BackgroundTask` +
  共享 `ProjectState`；不放业务逻辑，展示一律经 `presenters.py` 纯函数。
- 控件（中间工作区，不进入右侧助手面板）：
  - 项目下拉框（`ProjectState`）+ 模型下拉框；
  - 问题输入（多行）+ “定位并分析”按钮；
  - 可选：文件/符号补充输入（与 F2 材料输入风格一致）；
  - 结果分页：`定位`、`关联`、`影响`、`修改建议`、`运行信息`。
- 行为：
  - 后台线程执行，运行中禁用按钮，`reset_all()` 时取消；
  - 错误只显示稳定错误码对应文案（`presenters.error_text`），不显示异常原文；
  - 切换项目（`ProjectState` 的 `select`/`add`）清空结果；`fallback` 不清空；
  - 无项目/无 Key/无提问时给出明确禁用原因。
- 导航：`NAV_ITEMS` 中新增“代码分析”页；GUI-1 的既有断言（`_nav_indexes`、
  `work_area.count()`、`pages` 顺序）保持不变——只**追加**，不改已有索引。

### 4.8 `app_services.py` — 门面

新增三个薄封装（不承载逻辑）：

```python
def analyze_code(self, project_id, question, *, model=None,
                 file_paths=(), symbols=()) -> AnalysisResult
def locate_code(self, project_id, question, *, file_paths=(), symbols=()) -> LocateResult
def analyze_impact(self, project_id, *, file_paths=(), symbols=()) -> ImpactReport
```

不新增任何“写文件 / 执行命令 / 运行测试”的方法。

---

## 5. 提示词与输出契约

- 输出 JSON 顶层结构（模型必须遵守）：
  `problem_statement`, `locations[]`, `relationships[]`, `impact_summary`,
  `suggestions[]`, `unknowns[]`。每项带 `evidence`（`verified/inferred/unknown`）
  与 `basis[]`。
- `suggestions[].snippet` 为统一 diff 样式文本（`--- a/path` / `+++ b/path`），
  **只作展示**，不落盘、不合成可执行脚本。
- 事实包预算：结构索引 ≤ 20 000 字符、定位/引用/影响摘要 ≤ 8 000 字符、项目
  上下文按 `ContextBudget` 默认值——三者独立记账并在 `analysis_warnings` 中
  声明截断。三处预算取值需用户确认（见决策点 3）。
- Prompt 原文、API Key、响应全文不得进入日志（沿用现有约束）。

---

## 6. 文件修改清单

| 文件 | 动作 | 阶段 |
| --- | --- | --- |
| `app/projects/analysis/__init__.py` | 新 | F3-A |
| `app/projects/analysis/models.py` | 新 | F3-A |
| `app/projects/analysis/budgets.py` | 新 | F3-A |
| `app/projects/files.py` | 新 | F3-A |
| `app/projects/analysis/structure.py` | 新 | F3-A |
| `app/projects/analysis/references.py` | 新 | F3-B |
| `app/projects/analysis/locate.py` | 新 | F3-B |
| `app/projects/analysis/impact.py` | 新 | F3-B |
| `app/projects/analysis_prompt.py` | 新 | F3-C |
| `app/projects/analysis_advisor.py` | 新 | F3-C |
| `app/ui/app_services.py` | 改：3 个薄封装 | F3-C |
| `app/ui/presenters.py` | 改：展示纯函数（只追加） | F3-D |
| `app/ui/analysis_page.py` | 新 | F3-D |
| `app/ui/main_window.py` | 改：导航追加“代码分析” | F3-D |
| `tests/test_analysis_structure.py` | 新 | F3-A |
| `tests/test_analysis_references.py` | 新 | F3-B |
| `tests/test_analysis_locate.py` | 新 | F3-B |
| `tests/test_analysis_impact.py` | 新 | F3-B |
| `tests/test_analysis_advisor.py` | 新（Mock AIService） | F3-C |
| `tests/test_ui_analysis_page.py` | 新（offscreen） | F3-D |
| `docs/reports/F3_*_REPORT.md` | 新 | 各阶段 |
| `docs/development/DEVELOPMENT_STATUS.md` / `CHANGELOG.md` / `README.md` | 改 | 各阶段 |

**不修改**：`app/ai/**`、`app/projects/file_access.py`、`app/projects/assistant.py`、
`app/projects/context_reader.py`、`app/projects/understanding/**`、`app/database/**`、
F2 的 7 个工作区遗留文件、`requirements.txt`（不新增依赖）。

---

## 7. 分阶段开发顺序

### F3-A：事实层（纯本地、无 AI，最小可测）

1. `models.py` / `budgets.py`（细粒度异常 + 预算记账）；
2. `files.py` 候选清单 + 预算 + 忽略目录 + 链接拒绝；
3. `structure.py`：Python `ast` 真解析 → 其他语言正则（复用 F2 规则数据）；
4. 测试：合成项目树（Python 包 + JS 目录 + 解释器文件）+ 截断/超限/语法错误；
5. 报告 `F3_A_REPORT.md`。

### F3-B：关联与定位（仍无 AI）

1. `references.py`：符号/文件引用 + 导入边 + `walk_refused` 降级；
2. `locate.py`：标识符抽取 → 打分排序 → `why` 说明；
3. `impact.py`：扇入/扇出 + 风险分级规则 + `complete` 语义；
4. 测试：真实小型多文件 fixture，断言具体引用数与分级边界（0/1/2/5/6）。
5. 报告 `F3_B_REPORT.md`。

### F3-C：AI 建议（Mock 先行）

1. `analysis_prompt.py`：prompt 构造 + 稳健 JSON 解析 + 引用校验（纯函数）；
2. `analysis_advisor.py`：注入 `AIService`，串联 A/B；
3. `app_services.py` 三个薄封装；
4. 测试：Mock `AIService` 覆盖成功/非 JSON/多对象/引用越界/Provider 错误码；
5. 报告 `F3_C_REPORT.md`。

### F3-D：UI 与收尾

1. `presenters.py` 纯函数 + `analysis_page.py` + `main_window.py` 导航；
2. offscreen 测试：页面刷新、执行中禁用、错误码展示、项目切换清空、导航索引不变；
3. 全量 `pytest`、真实 Windows GUI 启动、离屏截图（沿用 `ui_v2_screenshots`
   脚本风格另建 `f3_screenshots/`）；
4. 更新 README / DEVELOPMENT_STATUS / CHANGELOG，写 `F3_D_REPORT.md`。

每阶段结束跑全量 pytest，要求无回归；每阶段一个独立 commit。

---

## 8. 测试方案

- 全程不联网：AI 一律 Mock `AIService`；文件操作只用 `tmp_path` 合成项目树。
- 不碰真实库：F3 不做 DB 写入；只读 Reader 用现有测试的注入方式。
- Windows 分支单独测：`_walk_refused` 语义、两段式读取（候选 → F2 校验读取）。

| 模块 | 关键用例 |
| --- | --- |
| files | 忽略目录跳过；链接目录/文件被拒；预算四维截断；空目录；中文/空格路径 |
| structure(Py) | 嵌套类/方法 qualname；装饰器；`async def`；import 别名；语法错误文件降级为 `parse="regex"` 并记 warning；大文件超限跳过 |
| structure(其他) | 注释/字符串内同名不计为定义；F2 规则复用；`approximate` 标记出现 |
| references | 定义文件排除自身；导入别名识别；`walk_refused` → `complete=False` |
| locate | 大写下划线/驼峰/`path:line` 抽取；同名多定义排序；完全无命中 → 明确 `not_found` |
| impact | 0/1/2/5/6 引用边界 → low/medium/high；核心模块命中升 high；截断 → `complete=False` |
| advisor | 成功；非 JSON；多 JSON 对象；引用不存在的路径 → 降级 inferred + warning；Provider 错误码透传 |
| UI | 无项目禁用；运行中禁用与 `reset_all` 取消；错误码文案；`select` 清空 / `fallback` 不清空；既有导航/索引断言不变 |

Mock 原则：Mock `AIService.chat`，不 mock `ast`、不 mock 文件系统（用真实 tmp 树）。

---

## 9. 风险控制

| 风险 | 控制 |
| --- | --- |
| 影响分析被误解为“保证” | 输出与 UI 均标注“基于语法级事实的提示”，`complete` 字段显式声明 |
| Windows 枚举限制使引用不完整 | `complete=False` + 说明；不把“未找到引用”当作“无引用” |
| 大项目性能 | 候选清单 + 符号预筛 + 三处独立预算；全部在后台线程，可取消 |
| 模型编造路径/行号 | 引用校验：不在事实包中的引用降级 `inferred` 并记 warning |
| 正则近似误报 | Python 走 `ast`；正则路径带 `approximate=True` 并在 UI 标注 |
| Prompt 注入 | 结构隔离（事实包与问题分段标记）+ 只读，不存在写入通道 |
| 与 F2 重复实现 | `files.py` 只做“发现”，读取一律经 F2；结构规则数据复用 F2 常量 |
| 依赖膨胀 | 零新增依赖；不使用 tree-sitter / LSP / 向量库 |
| F2 工作区文件被误改 | 文件清单显式列为“不修改”；完成前 `git status` 核对 |

---

## 10. 验收标准

1. 给定合成项目（Python + 前端混合），F3 能列出候选源码文件且忽略目录、链接、
   超限文件均被正确排除并记账。
2. Python 文件的结构抽取基于 `ast`：嵌套类方法 `qualname` 正确，注释/字符串中
   的同名文本不计为定义；语法错误文件降级且不崩溃。
3. 给定一个符号名，引用分析返回确定的引用点数量与位置；`walk_refused` 情形
   下 `complete=False` 且 UI 可见。
4. 问题定位对“报错类名/函数名/`path:line`”三类输入均能返回候选与本地 `why`；
   无命中时返回明确的“本地未定位”，不编造。
5. 影响分析对 0/1/2/5/6 引用边界给出 low/medium/high 的确定性结果（有测试）。
6. AI 建议输出满足 JSON 契约；模型引用不存在的事实被降级为 `inferred` 并留
   warning；Provider 错误以稳定错误码透传到 UI。
7. 修改建议以“仅供审阅、未写入磁盘”的方式展示；全流程**不写任何项目文件、
   不执行任何命令**（代码中不存在相应调用，测试断言无写操作）。
8. `AnalysisPage` 复用 `AppServices` + `BackgroundTask` + `ProjectState`，运行中
   可取消、错误不崩溃；既有 UI V2 测试与导航索引断言全部保持通过。
9. 全量 `pytest` 通过，新的测试全部离线（无网络、无真实项目目录依赖）。
10. 未修改 `app/ai/**`、F2 的 7 个遗留文件及其余“不修改”清单；未新增依赖；
    文档（任务、报告、STATUS/CHANGELOG/README）齐备。

---

## 11. F3-A 实施记录（2026-11-16）

实际落地与上文初稿的差异，均来自 §0.1 的五项确认：

| 初稿 | 实际实施 |
| --- | --- |
| 独立 `files.py` 做文件发现 | **不存在**：F3-A 没有发现层。`AnalysisService.analyze(file_paths)` 的输入就是调用方显式给出的项目相对路径列表；后续 F3-B 负责把“符号名”解析成路径 |
| `structure.py` 放在 `app/projects/` 下 | 落在 `app/projects/analysis/` 包内（`models.py` / `budgets.py` / `structure.py` / `service.py`），与理解服务 `app/projects/understanding/` 的分层方式一致 |
| Python 之外的语言“规则内置” | 直接以数据形式复用 F2 的 `_DEFINITION_RULES` / `_compiled_rules` / `DEFINITION_SUFFIXES`，**未复制正则**；匹配前剔除整行注释与块注释正文（保持行号） |

已交付的模块与语义见 `docs/reports/F3_A_REPORT.md` 第 2、3 节。要点：

- 结构索引预算 `20 000` 字符为固定默认（决策 3）；每文件预扣 200 字符、解析后
  按 120/符号 + 80/import 追加；放不下的文件进入 `skipped`（`structure_budget`），
  不静默丢弃。
- 截断原因固定四种：`chars` / `files` / `time` / `file_truncated`；文件数上限
  优先于字符上限上报。
- `analyze_text(path, text)` 用于“文本已在手”的场景，仍执行 F2 的 256 KiB 上限，
  不能绕过 F2。

观察（未处理，留待决策）：F2 默认单次读取上限 20 000 字符会截断大型 Python
文件，结构层据此标注 `file_truncated` 并在必要时降级为正则启发式。F3-B 若要
在“用户点名的大文件”上给出准确行号，需要就“结构抽取是否可单独申请更大的单次
读取额度（仍经 F2、仍受 256 KiB 硬上限）”先取得确认；F3-A 未做任何放宽。

验证：专项 `tests/test_analysis_structure.py` 19 passed；全量 1110 passed /
17 skipped（1127 collected）。未 commit / push / reset / clean。

---

## 12. F3-B 实施记录（2026-11-17）

用户在 F3-A 验收通过后追加了三项确认，全部生效：

1. **单次读取额度**：结构分析对用户明确指定的文件可申请更大的单次读取
   额度，最高 256 KiB，仍必须经 `ProjectFileAccess`。
2. **预算不变**：结构索引 20 000 字符 / 2 000 文件 / 20 秒保持固定默认。
3. **Windows 目录枚举能力不扩大**。

**接口核查结论（先于实施）**：F2 的 `read_text(relative, *, max_chars=...)`
本来就支持按次覆盖读取额度；`ProjectFileAccess.__init__` 对 `max_text_chars`
只做非负截断，字节读取独立受 `max_file_bytes`（256 KiB）约束。**因此无需修改
F2 的任何文件**，`AnalysisService` 以 `read_text(path, max_chars=min(256 KiB,
access.max_file_bytes))` 实现该确认。超限文件仍由 F2 以 `file_too_large`
拒绝。

### 交付与差异

| 初稿 | 实际实施 |
| --- | --- |
| `references.py` 依赖 F2 `search()` 做兜底 | **未用**：F3-B 的引用查找完全在结构索引 + 已读文本上完成（决策 2 下索引就是全部视野）。`mark_incomplete_for_walk()` 保留为公开 API，供未来接入遍历型调用方显式标注 |
| `locate.py` 用 F2 `search()` 匹配 | 同上，全部本地：标识符抽取（`path:line`/异常类/常量/驼峰/下划线/点号名）→ 定义打分 → `why` 说明 |
| 影响分析“被理解服务标为核心模块的命中” | **未做**：F3-B 纯本地阶段不 import 理解服务（会传递依赖 `app.ai`）；核心模块命中留给 F3-C（AI 建议层）组合两个结果 |
| `StructureIndex{files, module_imports, unresolved_imports}` | 实际为 `ImportGraph{edges, unresolved, complete}`，由 `build_graph(index)` 即时构建；`ModuleEdge` 带行号与导入名 |

要点：

- **引用分类**：`definition` / `import` / `call` / `use` / `text`（`text` =
  非解析源中的文本命中，恒 `approximate=True`）。`import` 语句绑定的名字也
  记入 uses（`from .util import helper` 在该行记 `helper`），因为引用链从
  绑定开始。
- **完整语义**：报告仅当索引完整、且没有语法错误文件被跳过时才 `complete=True`。
  “未找到引用”只有在 `complete=True` 时才陈述；否则是“视野内未找到”。
  `walk_refused` 是公开 API 的显式参数，由调用方声明，服务层不自行探测。
- **模块解析**：`module_candidates()` 处理绝对/相对/`__init__.py` 三种形式，
  显式拒绝爬出项目根的相对导入（组件级回退，不做 `normpath` 折叠）。
  解析不出的导入进 `unresolved`（标准库/第三方本就不在索引内，属诚实边界
  而非不完整）。
- **影响分级**（确定性规则，0/1/2/5/6 边界全部测试）：`low` ≤1 受影响文件且
  无导入扇入 ≥2；`medium` 2–5 个受影响文件或扇入 ≥2；`high` >5；事实不完整
  或改动点不在索引内 → `unknown`（绝不静默降为 `low`）。
- **预算记账修正**：F3-A 的每符号 120 字符收费在真实项目上导致 5 个文件就
  触发 20 000 字符上限（一个“广而浅”的索引比“窄而全”更有用）。收费改为
  200/文件 + 12/符号 + 8/import（对结构*摘要*的估计）。同一真实仓库探测：
  12 文件 / 185 ms / 7 620 字符 / 无截断，`read_text` 定位到
  `file_access.py:609`。
- **服务层 F3-B 入口**：`references` / `file_references` / `imports` /
  `locate` / `locate_symbol` / `locate_file` / `impact`，全部基于同一索引与
  已读文本（`service.texts`，仅内存，遵循决策 4）。

验证：专项 `tests/test_analysis_references.py` 32 passed；F3-A 专项
`tests/test_analysis_structure.py` 20 passed（含 1 项新增：全读默认值与
`full_reads=False` 回退）；全量 1143 passed / 17 skipped（1160 collected）。
未 commit / push / reset / clean。

---

## 13. F3-C 实施记录（2026-11-17）

落地位置：`app/projects/analysis_advisor/`（**新包**，而非 §3 中平铺的
`analysis_advisor.py` + `analysis_prompt.py`）。原因与 F3-A 的包化一致：
值类型、事实包、提示词/解析、校验、服务五部分职责清晰，单文件会超过 1 000 行；
外部可见接口不变（`AnalysisAdvisorService.advise(...)`，`__init__` 统一导出）。

实现要点：

1. **事实包（`fact_pack.py`）**：只消费 F3-A 的 `StructureIndex`、F3-B 的
   `LocateResult` / `ImpactReport` 与 F3-A 内存中的 `texts`——**不新增读取、
   不枚举目录**。`FactPack` 保存完整事实（文件 / `(path, line, qualname)` 定义 /
   `path:line` 引用），是校验基准；`[分析事实]` 渲染文本是有界视图（沿用
   `DEFAULT_MAX_SUMMARY_CHARS = 8 000`），超预算按整节尾部裁剪
   （quotes → refs → symbols → impact → locate），`[结构索引]` 与 `[事实状态]`
   永不裁剪，裁剪后追加 `[已截断]`。
2. **提示词与解析（`prompt.py`）**：7 条中文规则 + 单一顶层 JSON 契约；问题与
   路径经 `_escape_inline`，事实行声明为数据而非指令。解析沿用 understanding
   的契约：信封宽容（围栏 / 前言 / ≤ 2 个互补对象合并）、内容严格（必需分区 /
   条目形状），冲突或多于 2 个对象即失败；`AdviceFormatError.excerpt ≤ 200`。
3. **本地校验（`check.py`）**：路径（支持短路径后缀解析，仅当唯一匹配）、
   符号（裸名 / 限定名 / 末段）、`path:line`（必须是本地过程产出过的定义、
   引用或定位行）；diff 片段要求文件在索引内，`-` 与上下文行逐字等于该位置
   源码（`+` 是建议本身，不校验），无增删行报 `diff_empty_hunk`，无源码文本报
   “无法校验”而非假定相等。证据**只降不升**。
4. **服务（`service.py`）**：读上下文根 → F3-A `index_project` → F3-B
   `locate` / `impact` → 事实包 → 空事实包直接 `no_facts`（**不调用模型**）→
   单轮 `chat()` → `parse_advice` → 校验 → 组装。`max_tokens=4096`、
   `temperature=0.2`、`request_options={"thinking": {"type": "disabled"}}`
   （沿用 understanding 的实测）；Provider 失败 → `AdvisorProviderError`
   稳定码；空问题 → `AdvisorInputError("empty_question")`。
5. **门面（`app/ui/app_services.py`）**：`advise_code()`（AI）与
   `analyze_code()` / `locate_code()` / `analyze_impact()`（纯本地）四个薄封装。
   §4.8 原拟签名中的 `symbols` 仅在 `advise_code` 中保留：符号→文件依赖已存储
   的扫描符号表，未存储时不会臆测文件。

与实现中修正的问题（详见 `docs/reports/F3_C_REPORT.md` §4）：`AnalysisService`
的 `access` 是关键字专用参数，位置传参会构造空根并静默跳过全部文件；
`DiffHunkLine.rendered` 的元组成员判断误把 `-`/`+`/` ` 行当 hunk 头；
`--- a/x` / `+++ b/x` 被当正文校验；点号符号与文件名同形导致误判；解析器
先前丢弃模型的 `evidence` 声明；`ProviderError` 无 `code` 形参。

验证：`tests/test_analysis_advisor.py` 46 passed（Mock `AIService`，全离线，
覆盖正常 / Provider 失败 / 无事实 / 截断 / 错误文件 / 错误行号 / diff 校验 /
注入隔离 / 架构）；F3-A/B/C 合计 98 passed；全量 1189 passed / 17 skipped
（1206 collected）。真实仓库探针：4 文件 / 171 定义 / 1 782 条引用；事实包
7 888 字符；`read_text` 定位到 `file_access.py:609`；影响 `medium`（3 文件）。
未 commit / push / reset / clean。

---

## 14. F3-D 实施记录（2026-11-17）

落地位置：`app/ui/analysis_page.py`（新页面）、`app/ui/presenters.py`（F3-D
纯函数块）、`app/ui/main_window.py`（导航追加）、`app/ui/app_services.py`
（`analyze_project()`）。未新增包，未改 `app/projects/**` 与 `app/ai/**`。

实现要点：

1. **导航**：`NAV_ITEMS` 末尾追加「代码分析 Code Analysis」→ 第 12 行、
   `QStackedWidget` 第 6 页。GUI-1 的 11 行与 0–5 页索引、6 个占位项、
   Assistant 常驻右栏均不变。
2. **请求区**：问题输入 +「分析文件 / 符号」（逗号或换行分隔的项目相对路径
   与符号名）。「本地分析」走 `AppServices.analyze_project()`——一次
   F3-A 索引 + F3-B 定位 / 导入图 / 影响，**不调用模型**；「AI 修改建议」
   走 `advise_code()`，单次调用。空问题、无文件且无符号时按钮置灰。
3. **结果展示**：定位（路径 / 行 / 种类 / 原因）、引用（种类 / 文件 / 行 /
   源码，源码取自本次读取的 `texts`）、影响（汇总与风险等级）、建议
   （问题说明 + 每条建议的变更类型 / 依据 / 证据等级 / 置信度 / 风险等级 /
   风险提示 / 只读 diff）、运行信息（模型、调用次数、事实完整性、分析范围、
   耗时）、未知项与降级原因行。
4. **只读边界**：diff 是只读 `QPlainTextEdit`（`DiffView`，无按钮、无菜单），
   页面不存在任何应用 / 写入 / 执行入口；`_start` 只调用两个只读门面方法。
5. **内存边界**：`_local` / `_advice` 只在页面内存；换项目时断开旧 task 信号
   并清空展示（**不调用 `cancel()`**：`BackgroundTask.cancel()` 置位的是
   进程级共享停止事件，会误伤其他页面的任务），结果不进数据库。
6. **边界处理**：Provider 失败 → “获取修改建议失败” + `（错误码：…）`，
   不显示异常原文、不弹对话框；空事实包 / 模型自述不足 → 固定中文引导且不渲染
   diff 区；索引或事实截断 → 提示与「事实完整性」明示；不确定项单列。
7. **生命周期**：`BackgroundTask` 后台执行、GUI 线程回填；`_busy()` 以
   `_task is not None` 判定（task 只在结果渲染后清空），避免“worker 已完成但
   结果未回填”窗口期内重复提交；`close()` 置 `_shutdown` 并丢弃迟到结果。

与任务文档的差异：§7 原列“导航 / 页面测试”一项，实际 `test_ui_analysis_page.py`
按行为拆成 26 项；`analyze_project()` 额外返回 `texts`（页面引用源码行所需，
避免页面自行读文件）；`main_window.py` 的导航不是新文件而是末尾追加一项。

实现中修正的问题（详见 `docs/reports/F3_D_REPORT.md` §4）：`risk_label` 对未知
值二次包裹；`advice_problem_text` 先看 summary 导致空事实包显示错误文案；
建议证据等级显示重复“（已降级）”后缀；清空建议后旧控件在 `deleteLater`
之前的同一事件轮仍可见；第二次点击提示误用“请等待完成”覆盖运行中提示。

验证：`tests/test_ui_analysis_page.py` 26 passed；三个 UI 文件合计 73 passed
（26 + test_ui_pages 25 + test_ui_v2_workbench 22）；全量 1215 passed /
17 skipped（1232 collected）。Windows 真实平台冒烟：12 项导航、页面与右栏
正常，本地分析与建议流程可用，Provider 不可用时显示稳定错误码并恢复控件。
离屏截图 8 张见 `docs/reports/f3_screenshots/`。未 commit / push / reset / clean。

---

## 待用户确认的决策点（已于 2026-11-16 全部确认，见 §0.1）

1. **导航入口**：把“代码分析”作为**第 6 个可用页面**追加到 `NAV_ITEMS`
   （推荐），还是放入已有“Code Review（后续功能）”占位项中启用？前者不影响
   既有索引断言，后者会改变现有占位语义。
2. **Windows 文件枚举**：接受“`os.scandir` 名称枚举 + 每个读取经 F2 `read_text`
   句柄校验”的两段式方案（推荐，可在 Windows 上提供完整定位），还是 Windows
   上仅支持用户显式给出文件/符号（与 F2 的 `walk_refused` 完全一致）？
3. **预算取值**：结构索引 20 000 字符 / 定位与影响摘要 8 000 字符 / 项目上下文
   沿用 `ContextBudget` 默认值——是否接受？是否需要在“设置”页可配置？
4. **结果持久化**：F3 结果是否只存在于页面内存（推荐，与 F1 会话一致），还是
   需要写库以便回看历史分析？
5. **建议输出粒度**：修改建议只做“说明 + diff 样式片段”（推荐），还是需要
   额外给出逐文件“修改清单”表格供导出？导出文件属于 F4 边界，需明确排除。
