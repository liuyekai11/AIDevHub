# AIDevHub — F2 项目文件读取与代码定位 — 只读现状盘点

- 盘点日期：2026-11-13
- 分支：`feature/p1.3-provider-manager`（工作区含 C/D/E/F1 未提交改动）
- 范围：只读检查，未修改任何代码、配置或数据；未 commit / push / stash / reset / clean；未删除任何文件。
- 结论先行：**当前系统没有任何"按需读取项目文件内容"或"搜索代码"的能力**。AI 助手只能看到上下文 JSON（扫描统计 + 关键文件路径/大小 + 用户知识 + Git 快照），看不到任何文件内容。F2 需要新增一个带安全边界的只读文件访问层，并把它接到助手调用链上。

---

## 1. 当前已有能力

### 1.1 项目路径登记与规范化（可直接复用）

| 能力 | 位置 | 依据 |
| --- | --- | --- |
| 项目根路径存储（原文） | `app/projects/project_context.py`（`ProjectBasicInfo.path`） | docstring：*"``path`` is the registered local path exactly as stored"*；该路径会进入 `ProjectContext` 并出现在助手 prompt 的 `<project_context>` 中 |
| 路径规范化 + 大小写探测 | `app/core/paths.py` | `normalise_project_path()`、`path_key_for()`、`case_insensitive_fs()`（只读探测，不创建文件） |
| 项目查找 | `app/projects/repositories.py`（`ProjectRepository.get`，经 `context_reader._project`） | `ProjectContextReader.read()` 第一步即取 `ProjectRecord`，拿不到抛 `ProjectNotFoundError` |

结论：**"项目 id → 项目根目录"的映射已存在**，F2 不需要新表、不需要新的路径登记逻辑，只需从 `ProjectRecord.path` 出发。

### 1.2 目录遍历与扫描（元数据级，不读内容）

| 能力 | 位置 | 依据 |
| --- | --- | --- |
| 目录遍历 | `app/projects/scanner.py` `ProjectScanner.scan()` | 模块 docstring：*"It never opens a regular file: every fact comes from directory listings and ``stat`` metadata"* |
| 忽略目录名单 | `scanner.py:49` `DEFAULT_IGNORE_DIRS`（`.git`、`.vs`、`node_modules`、`.venv`、`Library`、`Temp`、`Obj`、`Build`、`Logs`、`__pycache__`、`.pytest_cache`），大小写不敏感比较 | `self._ignore_lower` |
| 符号链接不跟随 | `scanner.py` `_walk()`：`if path.is_symlink(): continue`；文件循环中 `"symlink not followed"` 记入 errors | — |
| 越界检测（目录项/真实路径均须落在 root 内） | `scanner.py:1000` `_is_escaping()`：`os.path.abspath` + `relative_to(root)` + `os.path.realpath` 检查链接目标 | — |
| 预算 | `scanner.py:209` `ScanBudget`（`max_files`、`max_total_bytes`、`max_depth`、`max_seconds`），任一命中 `truncated=True`、`budget_hit` 记原因 | — |
| 代码扩展名集合 | `scanner.py:200` `CODE_EXTENSIONS`；分类表 `CATEGORY_EXTENSIONS`（`scanner.py:183`）含 code / markup / data / docs / asset | 可直接用于"哪些文件允许搜索" |
| 扫描结果中的文件清单 | `ScanResult.directory_tree`（深度 3、每层 ≤200 项）、`entry_files`、`manifest_files`、`key_files`（路径 + size + mtime）、`code_end_files` | `to_profile_summary()`，`scanner.py:247` |
| 扫描明确不读文件内容 | 回归测试 `tests/test_project_scanner.py:457` `test_scan_does_not_read_regular_file_contents`（monkeypatch `open`/`io.open` 抛错，扫描仍然通过） | — |

注意：`directory_tree` 是有界摘要（默认 `max_tree_entries=200`、`max_tree_depth=3`），**不是完整文件索引**；扫描也不保存每一条文件记录到数据库，只保存顶层统计。

### 1.3 唯一真正的"文件内容读取"（范围极窄，可借鉴不可直接复用）

`app/projects/adapters/manifest_files.py` `ManifestReader`（第 31–150 行）已实现了 F2 需要的**大部分安全规则**：

- 允许名单：只按**裸文件名**在已知目录内查找（`find(directory, name)`），不做 glob、不做任意路径；
- 大小上限：`DEFAULT_MAX_BYTES = 1 MiB`，超限不读（`_load()` 第 138–145 行）；
- 不读符号链接：`find()` 中 `candidate.is_symlink()` → `None`；`list_dir()` 过滤 `entry.is_symlink()`；
- 包含性检查：`candidate.resolve(strict=True).relative_to(self._root)`（第 82–83 行）；
- 容错解码：`raw.decode("utf-8-sig", errors="replace")`（第 146 行）；
- 错误不抛出：`(None, message)` 元组，调用方得到 `None`。

**局限**：只服务于 stack 检测的 manifest（`pyproject.toml`、`package.json`、`UnityVersion.txt` 等），入口是"目录 + 裸文件名"，不支持相对路径、不支持搜索、不支持行号。跨项目调用（例如 `ManifestReader(root_b).find(dir_in_a, ...)`）时，若目标目录不落在 `root_b` 内会被包含性检查拒绝，但它在被拒绝前并不校验 `directory` 本身是否由自己取得——F2 的新读取器应把"相对路径 → 绝对路径 → 包含性校验"作为**第一步**，而不是依赖"调用方给的目录是安全的"。

`app/projects/adapters/python_adapter.py:110-119`、`unity_adapter.py:108`、`web_adapter.py` 只是 `ManifestReader` 的调用方，**没有**额外的文件读取路径。全仓检索 `open(` / `read_text(` / `read_bytes(`，`app/` 下仅 `manifest_files.py:141` 一处读取通用文件。

### 1.4 上下文读取与组装（可直接复用，但不含文件内容）

| 能力 | 位置 |
| --- | --- |
| 读库 → 组装 → 预算 | `ProjectContextReader.read(project_id, budget=...)` → `ContextBuilder.build(...)` |
| 上下文结构 | `ProjectContext`：`project` / `profile` / `knowledge`（用户知识，**原文**，含 title + content）/ `technical_stack` / `git` / `structure` / `metadata` / `warnings` |
| 结构章节字段 | `StructureSection`（`project_context.py:319`）：`entry_files`、`manifest_files`、`key_files: {path: {size, mtime}}`、`category_counts`、`truncated`、`budget_hit` 等 |
| 预算裁剪 | `ContextBudget(max_chars=120_000 默认)`；裁剪顺序 metadata → git → structure → stack，知识只在硬上限才裁剪 |

即：**AI 现在"知道"哪些文件存在、多大、什么时候改的**，但**不知道任何一个文件里写了什么**——除非用户手动把内容写进"项目知识"。

### 1.5 AI 助手调用链（F2 的接入点）

```
AssistantPage._send_clicked()                       app/ui/assistant_page.py:173
  └─ BackgroundTask(work)                            app/ui/background.py
       work = lambda: AppServices.ask(...)           app/ui/assistant_page.py:192
         └─ ProjectAssistantService.ask(...)         app/ui/app_services.py:166 → app/projects/assistant.py:252
              ├─ ProjectContextReader.read(pid)      assistant.py:276   ← 取项目行（含 path）
              ├─ build_assistant_prompt(...)         assistant.py:279
              │     <project_context> + <context_status>
              │     + <conversation_history> + <current_question>
              └─ AIService.chat(prompt, model, max_tokens=2048, temperature=0.3)
```

关键事实：

- **一问一次调用**：页面 `_send_clicked()` 只发一个问题就启动一个 task；完成信号 `_show_turn()` 渲染后结束。没有"模型要求继续看文件 → 再调用工具"的循环。
- **模型无法主动索要文件**：`AIService.chat()` → `DeepSeekProvider.chat()` 只发送 `messages: [{role: "user", content: prompt}]`，无 tools、无 function calling，返回的是纯文本。
- **Prompt 中没有任何文件内容**：`build_assistant_prompt()`（`assistant.py:181`）只拼接 `read.context.to_json()`；指令第 3 条明确要求模型 *"文件路径只能证明'该文件存在'；不能据此断定文件内容"*（`assistant.py:176`）。
- **`path` 在本进程内可拿到，但不进 `AssistantTurn`**：`read.context.project.path`（`project_context.py:66`）在 `ask()` 内已可用（prompt JSON 里也有它），因此 F2 不需要新查询就能拿到项目根；但 `AssistantTurn`（`assistant.py:119`）没有保存它，页面与 presenter 若要展示或多步使用，需在 turn 上补字段或由 Service 内部使用。

### 1.6 现有测试覆盖（与文件访问相关）

| 测试文件 | 覆盖 |
| --- | --- |
| `tests/test_project_scanner.py` | 忽略目录、预算截断、符号链接不跟随、越界 escape 记录、**不读文件内容**、目录树裁剪 |
| `tests/test_stack_detector.py` | `ManifestReader` 路径（含大小上限、符号链接、容错解码） |
| `tests/test_context_reader.py` | 读取状态、预算、项目不存在 |
| `tests/test_assistant_service.py` / `tests/test_ui_assistant_page.py` | 上下文注入、多轮历史、项目隔离、错误码（均基于"上下文 JSON"） |
| `tests/test_project_path_constraints.py`、`tests/test_paths.py` | 路径规范化、大小写、唯一性 |

**没有任何**针对"按路径读文件 / 按关键词搜索 / 行号定位"的测试。

---

## 2. 缺失能力

| 编号 | 目标能力 | 现状 | 缺口 |
| --- | --- | --- | --- |
| M1 | 按项目相对路径读取文件内容 | 无 | 无"相对路径 → 安全绝对路径"的读取器；`ManifestReader` 入口是"已知目录 + 裸文件名" |
| M2 | 按关键词搜索项目文件及代码 | 无 | 无遍历全部文件的搜索路径；扫描器刻意不读内容，且其目录树是截断摘要 |
| M3 | 搜索类/函数/变量定义 | 无 | 无任何语言感知能力；仓库无 tree-sitter / ast 解析层，`ast` 也未被使用 |
| M4 | 搜索结果带文件路径与行号 | 无 | 无行号来源（扫描器只有 size/mtime） |
| M5 | 把读取/搜索内容提供给 AI 助手 | 部分（只能拼接进首次 prompt） | 无法多步调用；无"工具结果"通道；`AIService`/Provider 不支持 tools |
| M6 | 文件大小/二进制/忽略目录/访问范围限制 | 规则散落，部分缺失 | 大小上限只在 `ManifestReader`；忽略目录在 `scanner.DEFAULT_IGNORE_DIRS`；**二进制识别**缺失（仅解码 `errors="replace"`，会把二进制当文本）；**路径穿越**（`../`、绝对路径、盘符、UNC）没有针对性单点校验 |
| M7 | 文件读取的审计/可解释信息 | 无 | 无"本轮读了哪些文件、为什么"的记录 |

另外两个设计层面的缺口：

- **路径可达性**：项目 `path` 可能已移动/删除/成为网络盘。`read(ctx)` 不会碰文件系统，所以 F2 的读取器需要定义"项目根不可用"的错误码（如 `project_root_unavailable`）。
- **助手 → 文件**：`ProjectAssistantService` 目前只依赖 `reader` + `ai`，没有文件访问依赖；页面只知道 `project_id`。

---

## 3. 可直接复用的模块

| 模块 / 符号 | 用途 | 复用方式 |
| --- | --- | --- |
| `ProjectRecord`（`get`）与 `ProjectContextReader.read()` | 项目 id → 根路径 | F2 读取器在 `ask()` 中拿到 `read.context.project.path`，或单独查 `ProjectRepository`（避免重复读库：`ask()` 已经读了，直接复用） |
| `app.core.paths.normalise_project_path` / `case_insensitive_fs` | 根路径规范化、Windows 大小写 | 直接调用 |
| `scanner.DEFAULT_IGNORE_DIRS` | 忽略目录名单 | **导入复用，不复制**（保持扫描与读取口径一致） |
| `scanner.CODE_EXTENSIONS` / `CATEGORY_EXTENSIONS` | 允许搜索的"代码"扩展名 | 导入复用 |
| `scanner.ProjectScanner._is_escaping()`（静态方法） | 越界判断（abspath + realpath） | 读取器内实现同语义的检查（其签名面向 `Path`，可直接借用思路）；不建议把 `_` 私有方法当公共 API 依赖，可在 F2 读取器内写一个公开版并在报告中说明 |
| `scanner.ScanBudget` 的"多预算 + 截断标记"设计 | 搜索预算（文件数 / 字节 / 命中数 / 秒） | 复制设计模式 |
| `ManifestReader`（`adapters/manifest_files.py`） | 大小上限、符号链接拒绝、包含性校验、容错解码的现成写法 | 抽取/借鉴其 `_load()` 与包含性检查；或在其上加一个"相对路径"入口 |
| `ContextBudget` 与 `ProjectContext` | 把检索结果放进 prompt 时沿用字符预算理念 | 新增独立块（见 §5），不修改既有预算裁剪逻辑 |
| `UnderstandingProviderError` + `presenters.error_text` | 稳定错误码 → 中文映射 | 新错误类型继承 `AssistantError`（带 `code`），复用 `assistant_error_text` |
| `BackgroundTask`（`app/ui/background.py`） | 页面后台执行（搜索/读取可能耗时） | 页面直接复用 |
| `chat_transcript` / `turn_footer`（`presenters.py`） | 助手页渲染 | F2 仅在页脚/提示中增加"读取文件数 / 搜索命中数"字段 |

---

## 4. 建议新增或修改的文件

### 4.1 新增

| 文件 | 内容 | 说明 |
| --- | --- | --- |
| `app/projects/file_access.py` | `ProjectFileAccess`（只读）：`resolve(relative_path)`、`read_text(...)`、`list_dir(...)`、`search(...)`、`find_definitions(...)`；`FileReadResult` / `SearchHit` / `SearchResult` 数据类；错误类型 `FileAccessError(code)`（`path_outside_project` / `path_not_found` / `not_a_file` / `file_too_large` / `binary_file` / `ignored_directory` / `project_root_unavailable` / `search_budget_exhausted`） | 单一安全边界：所有文件系统访问只经此模块；实现上复用 `DEFAULT_IGNORE_DIRS`、`CODE_EXTENSIONS`、`normalise_project_path` |
| `app/projects/file_context.py`（可选，也可并入 `file_access.py`） | 把"读取/搜索结果"渲染为 prompt 片段、带字符预算与截断标记（`<file_excerpt>`、`<search_results>`） | 与 `build_assistant_prompt()` 的块风格一致 |
| `tests/test_file_access.py` | 读取/搜索/定义/边界/预算/错误码 | 见 §6 |
| `docs/reports/F2_FILE_ACCESS_SURVEY.md` | 本文件 | — |

### 4.2 修改（最小化）

| 文件 | 修改 | 风险 |
| --- | --- | --- |
| `app/projects/assistant.py` | `ProjectAssistantService.__init__` 增加可选 `file_access_factory`（默认 `None` → 保持现状）；`ask(..., files=None)` 或在 F1 上新增 `ask_with_files()`；prompt 增加 `<file_excerpts>` / `<search_results>` 块与对应指令 | 低：新增可选参数，历史行为不变 |
| `app/ui/app_services.py` | 构造 `ProjectFileAccess` 或用工厂；新增 `read_file(project_id, rel_path)` / `search_files(project_id, keyword)` 供页面调用 | 低：薄封装 |
| `app/ui/assistant_page.py` | 新增"附带文件/搜索"入口（一个输入框 + "读取并提问"按钮），结果作为本轮提问的附加材料；页脚显示读取文件数与搜索命中数 | 中：新增控件，不改现有发送逻辑 |
| `app/ui/presenters.py` | 新增 `file_excerpt_footer()` / `search_hit_row()` / 文件访问错误码标签 | 低 |
| `app/ui/main_window.py` | 无需修改（除非新增独立页；建议不新增页） | — |

**明确不修改**：`scanner.py`（已验收，且 F2 不依赖其内部改动）、`context_reader.py` / `context_builder.py` / `project_context.py`（已验收的上下文层）、`app/ai/*`（Provider）、`understanding/*`。

> 如果后续希望"模型自己决定读哪个文件"（真正的 Agent 工具调用），必须改 Provider 的请求形状（tools / function calling）并引入多轮工具循环——**超出 F2 第一版**，见 §5.4。

---

## 5. F2 第一版最小实现方案

### 5.1 原则

1. **单点安全边界**：文件系统访问只经 `ProjectFileAccess`；任何"相对路径"先规范化，再解析，再校验包含性，最后才 `open`。
2. **只读、无副作用**：不写文件、不建索引、不改数据库；不做缓存文件。
3. **预算化**：读取与搜索都有明确上限，超限返回"截断"标记而不是静默丢弃。
4. **不改已验收模块**：扫描器、上下文层、Provider 不动。
5. **助手侧是"显式附带"而非"自主工具"**：用户在助手页选择"读取某文件 / 搜索某关键词再提问"，结果作为本轮 prompt 的一部分；模型不能自行发起下一次读取（第一版边界）。

### 5.2 `ProjectFileAccess` 设计（第一版）

```python
ProjectFileAccess(
    project_id: int,
    project_root: str,           # 来自 ProjectRecord.path
    *,
    max_file_bytes: int = 256 * 1024,      # 单文件读取上限
    max_excerpt_chars: int = 20_000,       # 单文件送入 prompt 的字符上限
    max_search_files: int = 5_000,         # 搜索遍历文件上限
    max_search_bytes: int = 20 * 1024 * 1024,
    max_search_hits: int = 200,
    max_search_seconds: float = 10.0,
    ignore_dirs=DEFAULT_IGNORE_DIRS,       # 导入 scanner 的常量
    text_extensions=CODE_EXTENSIONS + (".md", ".json", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".html", ".css"),
    clock=time.monotonic,
)
```

方法（全部返回数据类 + 错误码，不抛裸异常）：

| 方法 | 行为 |
| --- | --- |
| `resolve(relative: str) -> Path` | 拒绝：空、绝对路径、盘符、UNC、`..` 逃逸、忽略目录内的路径；`os.path.abspath` 后必须 `relative_to(root)`；`realpath` 后必须仍在 root 内；符号链接 → 错误。返回 on-disk 路径 |
| `read_text(relative, *, max_chars=None)` | 检查：是普通文件（`lstat` → `S_ISREG`）、非链接、大小 ≤ `max_file_bytes`；**二进制检测**：读取前 8 KiB，含 `\x00` 或不可解码比例过高 → `binary_file`；解码 `utf-8-sig, errors="replace"`；返回 `content`、`total_chars`、`truncated` 标记、`line_count` |
| `list_dir(relative="")` | 只列一层；过滤忽略目录、符号链接、非常规文件；返回名称 + 是否目录 + 大小 |
| `search(keyword, *, case_sensitive=False, max_hits=...)` | 遍历 root（不进入忽略目录、不跟随链接、只读文本扩展名）；逐行匹配，返回 `(relative_path, line_no, line_text[:200])`；命中数/文件数/字节/秒任一超限 → `truncated` + 原因 |
| `find_definitions(name)` | **第一版用正则近似**（按扩展名分类）：Python `^\s*(class|def|async def)\s+NAME\b`；JS/TS `(class|function)\s+NAME\s*\(`、`const NAME\s*=`、`^\s*(public|private|protected|static|async)?\s*NAME\s*\(`；C# `^\s*(public|private|protected|internal|static|...)` 方法/`class NAME`；Unity C# 同 C#。返回与 `search` 相同结构 + `kind` 字段。**明确声明这是文本近似**，不是语法分析 |

行号来源：搜索与定义都按 `enumerate(lines, 1)` 计数；`read_text` 同时返回 `line_count`，供页面显示"第 N 行"。

**安全复核清单（写入测试）**：
- `../../etc/passwd`、`C:\Windows\win.ini`、`\\server\share\x`、`/abs/path` → `path_outside_project` 或 `invalid_path`
- 指向项目外的符号链接 → `symlink_rejected`
- `.git/config`、`node_modules/x.js` → `ignored_path`
- 1 MiB 以上文件 → `file_too_large`；`.png`/含 `\x00` 的文件 → `binary_file`
- 项目根被删除/改名 → `project_root_unavailable`
- 大小写：Windows 下 `README.md` 与 `readme.md` 命中同一文件（用 `normalise_project_path` / `case_insensitive_fs` 决定）

### 5.3 助手接入（第一版）

```
AssistantPage
  [问题输入框] [附加：读取文件 ___ ] [附加：搜索关键词 ___ ] [发送]
        │
        ▼
AppServices.ask(project_id, question, history=..., model=...,
                file_paths=[...], search_keywords=[...])
        │
        ▼
ProjectAssistantService.ask(...)
  ├─ read = reader.read(project_id)                      # 已有
  ├─ root = read.context.project.path                    # 已有数据，无需新查询
  ├─ materials = ProjectFileAccess(root).collect(file_paths, search_keywords)
  │      → 读取结果 + 搜索结果（各自带截断标记）
  ├─ prompt = build_assistant_prompt(..., materials=materials)
  │      <project_context> … </project_context>
  │      <file_excerpts>  (每个文件：路径、行数、是否截断、内容)
  │      </file_excerpts>
  │      <search_results> (关键词、命中数、是否截断、path:line: text)
  │      </search_results>
  │      <current_question> …
  └─ ai.chat(prompt, max_tokens=2048, temperature=0.3)
```

- prompt 指令新增第 3 条改写：*"`<file_excerpts>` 与 `<search_results>` 是系统实际读取到的内容，可以直接引用；未附带文件时，路径仍只能证明存在。"* 并新增：*"引用文件内容时给出 `路径:行号`；内容被截断时要说明。搜索结果是逐行匹配，不代表语义定义，定义类问题需说明是文本近似。"*
- 预算：`file_excerpts` 总字符 ≤ 60k，`search_results` ≤ 20k，超出按"文件数 / 命中数"截断并在块首注明（复用 `ContextBudget` 的"截断必须有标记"原则，但不修改其实现）。
- `AssistantTurn` 增加字段：`files_read: tuple[str,...]`、`search_queries: tuple[str,...]`、`materials_truncated: bool`；`turn_footer()` 显示"读取 2 个文件 · 搜索命中 17 条（已截断）"。
- 页面：两个附加输入框，发送前收集；空则行为与 F1 完全一致（回归测试保证）。

### 5.4 明确不做（第一版）

- 模型自主多步工具调用（需要 Provider 支持 tools + 循环，且会改变 `AIService` 契约）；
- 持久化索引 / 向量检索；
- 语义代码搜索（tree-sitter、LSP、ctags）；
- 读取非文本文件（图片、二进制资源）或执行任何命令；
- 写入文件、修改代码。

### 5.5 实施顺序建议

1. `app/projects/file_access.py` + `tests/test_file_access.py`（纯逻辑，无 UI、无 AI）；
2. `assistant.py` 接入 `materials`（可选参数）+ Service 测试；
3. `presenters.py` 页脚/错误码 + 测试；
4. `app_services.py` + `assistant_page.py` 附加输入框 + UI 测试；
5. 真实项目手工验收（在只读的真实项目上读取与搜索，不修改任何文件）。

---

## 6. 预计涉及的测试

### 6.1 新增 `tests/test_file_access.py`（核心，约 25–35 个用例）

| 组 | 用例 |
| --- | --- |
| 路径安全 | 绝对路径 / 盘符 / UNC / `..` 逃逸 / 空路径 / 忽略目录 / 符号链接（文件与目录）/ 越界 realpath |
| 读取 | 正常 UTF-8、UTF-8 BOM、GBK 乱码不崩溃（replace）、空文件、CRLF 行号、大小上限、二进制（`\x00`）、目录当文件、不存在 |
| 搜索 | 大小写开关、命中行号正确、忽略目录不搜、二进制不搜、命中上限截断、文件数上限截断、字节上限截断、秒预算（注入 `clock`）、正则特殊字符按字面处理 |
| 定义查找 | Python `class`/`def`/`async def`、JS `function`/`const`、C# `class`/方法、注释中的同名不误报（或已声明为近似时记录该行为） |
| 项目根失效 | 根不存在 → `project_root_unavailable` |
| 一致性 | `DEFAULT_IGNORE_DIRS` 与扫描器一致（导入而非复制，测试断言语义一致） |
| 不写盘 | 读取/搜索后目录 mtime 不变；monkeypatch `open(..., "w")` 抛错仍通过 |

### 6.2 修改 `tests/test_assistant_service.py`

- 不传 `file_paths/search_keywords` 时 prompt 无新块（F1 回归）；
- 传文件路径时 `<file_excerpts>` 含内容与路径；
- 搜索结果进入 `<search_results>` 且带行号；
- 材料总字符超预算时被截断且带标记；
- 读取失败（路径越界）不阻断提问，错误以"材料不可用"记录在 turn 中。

### 6.3 修改 `tests/test_ui_assistant_page.py`

- 附加文件框为空时行为不变；
- 附加一个文件后发送，模型层收到的 prompt 含该文件内容；
- 页脚显示"读取 N 个文件 / 搜索命中 M 条"；
- 文件访问错误 → 中文提示 + 稳定错误码。

### 6.4 修改 `tests/test_ui_presenters.py`

- `file_excerpt_footer`、`search_hit_row`、文件访问错误码映射。

### 6.5 回归

- 全量 `pytest -q` 保持绿色（当前基线：914 passed / 8 skipped）；
- `tests/test_project_scanner.py:457`（扫描不读内容）与 `tests/test_stack_detector.py`（`ManifestReader`）保持不变；
- 真实项目验收：对 `D:/mon/DFHMI03` 只做读取与搜索（只读），确认不产生任何写入。

---

## 7. 关键文件与行号索引（供评审核对）

- `app/projects/scanner.py:1-25` 扫描器职责与非目标；`:49` `DEFAULT_IGNORE_DIRS`；`:200` `CODE_EXTENSIONS`；`:209` `ScanBudget`；`:1000` `_is_escaping`；`:1025` `_safe_display`
- `app/projects/scanner.py` `_walk()`（约 `:918-968`）：列目录、忽略、不跟随链接
- `app/projects/adapters/manifest_files.py:31-150` `ManifestReader`（大小、链接、包含性、容错解码）
- `app/projects/context_reader.py:255-290` `read()` 与只读事务；`:363` `_project()`
- `app/projects/project_context.py:56-104` `ProjectBasicInfo`（`:66` `path`）；`:318-370` `StructureSection`（`entry_files` / `key_files`）
- `app/projects/context_builder.py:174-211` `build()`；`:480-523` 预算裁剪
- `app/projects/assistant.py:171-178` 指令（"路径只能证明存在"）；`:181-218` `build_assistant_prompt`；`:252-296` `ask()`；`:119-165` `AssistantTurn`
- `app/ui/assistant_page.py:173-198` `_send_clicked()`（一问一 task）；`:210-225` `_show_turn()`
- `app/ui/app_services.py:41-58` 组装；`:158-170` `read_context` / `ask`
- `app/ai/deepseek_provider.py:414-424` `chat()` 与请求体 `"messages": [{"role": "user", "content": prompt}]`（无 tools / 无 system 消息）
- 测试依据：`tests/test_project_scanner.py:457` `test_scan_does_not_read_regular_file_contents`；`tests/test_project_path_constraints.py`；`tests/test_assistant_service.py`；`tests/test_ui_assistant_page.py`

---

未修改任何代码或配置，未执行 commit / push / stash / reset / clean，未删除或覆盖任何文件。停在此处，等待审查。
