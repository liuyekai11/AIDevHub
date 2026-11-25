# F3-B 代码关联与定位 交付报告

日期：2026-11-17
分支：`feature/p1.3-provider-manager`（本地，未推送、未提交）
前置：F3-A 已验收（19 项专项通过，全量 1110 passed / 17 skipped）
任务文档：`docs/tasks/F3_CODE_ANALYSIS.md`（§0.1 五项决策、§12 F3-B 实施记录）

---

## 0. 先说结论：F2 接口限制的核查

用户要求先确认“现有 F2 接口是否支持单次额度覆盖，不支持则报告接口限制”。

**支持，无需修改 F2 的任何文件。**

| 核查点 | 事实 |
| --- | --- |
| 读取入口 | `ProjectFileAccess.read_text(relative, *, max_chars=None)` 已接受按次覆盖 |
| 覆盖语义 | `limit = self.max_text_chars if max_chars is None else max(0, int(max_chars))` |
| 构造校验 | `__init__` 只做 `max(0, int(...))`，没有给 `max_text_chars` 设上限 |
| 字节上限是否被绕过 | **不会**：字节读取独立受 `max_file_bytes`（默认 256 KiB）约束，超限仍抛 `file_too_large` |

因此本轮的实现是纯调用侧：`AnalysisService.read_text` 以
`read_text(path, max_chars=min(256 KiB, access.max_file_bytes))` 申请额度。
`full_reads=False` 可恢复 F2 自身默认值（20 000 字符），A 阶段既有截断语义
因此保持不变并有测试覆盖。

---

## 1. 本轮范围与约束

| 约束 | 结果 |
| --- | --- |
| 复用 F3-A 的结构索引 | 是；所有 F3-B 入口的第一个参数都是同一个 `StructureIndex` |
| 保持本地分析，不调用 AI | 是；`references/locate/impact` 不 import `app.ai`（有测试断言） |
| 不写文件、不执行命令 | 是；三个模块均无 `open(`、无 `subprocess`（有测试断言） |
| 不新增第三方依赖 | 是；仅标准库 `ast` / `re` / `posixpath` |
| 不修改 F2 遗留的 7 个工作区文件 | 是；mtime 未变（11-13 ~ 11-16，均早于本轮） |
| 不 commit / push / reset / clean | 是；未执行任何 git 写操作，`stash@{0}` 原样保留 |
| 结构预算不变（20 000 字符 / 2 000 文件 / 20 秒） | 是；`StructureBudget` 默认值未改 |
| 不扩大 Windows 目录枚举能力 | 是；F3-B 不做任何枚举，输入始终是调用方给出的路径 |

---

## 2. 交付物

| 文件 | 说明 |
| --- | --- |
| `app/projects/analysis/references.py` | 新增。模块解析、导入图、符号引用、文件引用 |
| `app/projects/analysis/locate.py` | 新增。标识符抽取 + 打分排序 + 本地 `why` |
| `app/projects/analysis/impact.py` | 新增。受影响文件统计 + 确定性风险分级 |
| `app/projects/analysis/models.py` | 扩展。`SymbolRef` / `ReferenceReport` / `ModuleEdge` / `ImportGraph` / `Location` / `LocateResult` / `ImpactReport`，以及引用种类、风险等级、不完整原因常量 |
| `app/projects/analysis/structure.py` | 扩展。每个文件新增 `uses`（行号 + 标识符）与 `modules`（非 Python 的导入文本） |
| `app/projects/analysis/service.py` | 扩展。`read_chars` 额度、`index_project()`、七个 F3-B 入口、`texts` |
| `app/projects/analysis/budgets.py` | 扩展。`DEFAULT_MAX_SUMMARY_CHARS = 8 000`、`MAX_STRUCTURE_READ_CHARS = 256 KiB` |
| `app/projects/analysis/__init__.py` | 导出更新 |
| `tests/test_analysis_references.py` | 新增，32 项专项测试 |
| `tests/test_analysis_structure.py` | 20 项（原 19 + 1 项新增：全读默认值） |
| `docs/reports/F3_B_REPORT.md` | 本报告 |

---

## 3. 五项重点的实现

### 3.1 Import 关系分析

`build_graph(index)` 把每个 `ImportStatement` 解析成 `ModuleEdge{path,
target, line, imported}`。

- 绝对导入（`pkg.core`）、相对导入（`.util`、`..shared`）、包导入
  （`pkg/core/__init__.py`）三种形式都处理。
- 相对导入逐级回退**显式组件**而非 `posixpath.normpath`：后者会把爬出根的
  导入静默压成根下同名模块。爬出项目根 → 返回空候选，不解析。
- 解析不出的导入进 `unresolved`（`(path, line, module)`）。标准库、第三方、
  未索引文件都属于这一类 —— 这是**边界声明**，不是索引不完整的证据，
  因此 `ImportGraph.complete` **不**因 unresolved 而为假。
- 查询：`imports_of` / `importers_of` / `targets_of` / `fan_in` / `fan_out` /
  `unresolved_of`。
- 非 Python 文件（TS/C#/Go…）的导入语句只做词法识别，进 `unresolved`
  且**从不**声称已解析。

### 3.2 符号引用查找

`find_symbol_references(index, name, texts=...)`。

- **分类**：`definition` / `import` / `call` / `use` / `text`。
  - 定义行只记一条 `definition`，不会同时被算作一处使用。
  - `import` 语句绑定的名字计入该行（`from .util import helper` → 第 1 行
    记 `helper`），因为引用链从绑定开始。
  - 非解析源（正则/词法路径）的命中一律 `text` 且 `approximate=True`。
- **精确性**：Python 走 `ast`，注释与字符串中的同名文本不计入（有测试）。
- **限定名**：`Engine.run` 只匹配限定名精确相等的定义；使用时仍按末段
  `run` 匹配（源码里不会写 `Engine.run()` 这种形式）。
- **完整性**：任一情况成立即 `complete=False` 并列出原因：索引被截断、
  存在语法错误文件被跳过、调用方显式声明 `walk_refused`。

### 3.3 文件及符号定位

`locate` / `locate_symbol` / `locate_in_file`。

1. **抽取**（`extract_keywords`）：按特异性排序 —— `path:line` → 文件路径 →
   异常类名（`*Error`/`*Exception`）→ 全大写常量 → 驼峰 → 点号名 →
   下划线名 → 普通词；英文停用词与语言关键字被剔除。同时返回文本中出现的
   路径，作为“问题指向哪个文件”的提示。
2. **打分**：定义命中记 100（限定越靠前的同名定义得分越高），按使用文件数
   加成，命中问题中提到的文件再 +50；无定义时退化为最强使用点（低于定义，
   `why` 明确写出“无定义”）。
3. **`why`**：完全由本地事实拼装，例如
   `定义于 pkg/core.py:4，2 个文件使用，位于 Engine`。
4. **未命中**：`found=False`、`candidates=[]`，并在 `warnings` 里列出试过的
   关键词（`no local match for: …`）。**不编造位置**。

### 3.4 影响范围分析

`analyse_impact(index, change_points)`。

- 收集：符号引用文件、文件引用（import 语句）、被改动文件自身的导入扇出、
  以及符号所属文件的导入扇入（改名一个方法同样影响其模块的导入方）。
- 分级（确定性，0/1/2/5/6 全部有测试）：

  | 条件 | 等级 |
  | --- | --- |
  | > 5 个受影响文件 | `high` |
  | 2–5 个受影响文件，或扇入 ≥ 2 | `medium` |
  | ≤ 1 个受影响文件且无其他导入边 | `low` |
  | 事实不完整，或改动点不在索引内 | `unknown` |

- `reasons` 是逐条可核对的中文说明（`被 3 个文件导入：lib.py`、
  `affected files 4 in [2, 5]`），不是一句风险结论。

### 3.5 引用数量边界与不确定结果处理

这是本轮的核心设计取向，逐条落实：

| 情形 | 处理 |
| --- | --- |
| 索引被截断 | 报告的 `complete=False`，`incomplete_reasons` 带截断原因；“未找到”不成立 |
| 存在语法错误文件 | 该文件计入 `files_skipped`，报告标记不完整（不能把“没解析到”说成“没有”） |
| 宿主无法枚举目录 | `walk_refused` 是**调用方的显式声明**；服务层不自行探测，也不假装走过全项目 |
| 导入解析不出 | 进 `unresolved`，不改写为“无依赖”，也不影响完整性判定 |
| 非 Python 近似命中 | `approximate=True`，`text` 种类 |
| 改动点不在索引内 | `unknown` + `change_point_missing`，**绝不**默认 `low` |
| 未给改动点 | `unknown` + `no_change_point` |
| 引用数为 0 | 只有 `complete=True` 时才作为事实陈述 |

---

## 4. 实施中发现并修正的问题

| 问题 | 处理 |
| --- | --- |
| 真实仓库探测时，F3-A 的 `120/符号 + 80/import` 收费使 12 个文件中 5 个就触发 20 000 字符上限 | 收费改为 `200/文件 + 12/符号 + 8/import`（对结构*摘要*的估计）。同一探测变为 12 文件 / 185 ms / 7 620 字符 / 无截断。预算值本身未动 |
| `posixpath.dirname("")` 返回 `""`，爬出根的相对导入被静默压回根 | 改为显式组件回退，越过根即返回空候选 |
| `from . import x` 未解析到包自身 `__init__.py` | 空 `rest` 分支返回包 `__init__.py` |
| import 语句绑定的名字未进入 uses，`helper` 的引用缺 `import` 一行 | `visit_Import` / `visit_ImportFrom` 记录绑定名 |
| `python_tokens` 的行剥离从偏移 3 开始（`'ort'` 类垃圾） | 改为从 0 开始 |
| 非 Python 的 `uses` 未剔除注释行 | 复用 `_code_lines` 的注释表 |
| 限定名 `Engine.run` 在定位/影响中不被识别 | `_point_kind` 与 `_matches_query` 支持限定名 |
| 服务层自行用 F2 私有探测推断 `walk_refused`，导致 Windows 上一切报告都不完整 | 改为由调用方显式声明；服务层默认 `False`（输入本就是调用方指定的路径集合） |

---

## 5. 测试结果

### 5.1 专项

```text
.venv\Scripts\python.exe -m pytest tests/test_analysis_references.py -q
32 passed

.venv\Scripts\python.exe -m pytest tests/test_analysis_structure.py -q
20 passed
```

F3-B 覆盖：模块候选（三种形式 + 拒绝爬出根）、解析命中/未命中、导入图边与
unresolved、图完整性只随索引、部分索引使一切报告不完整、引用分类（定义不算
使用、import 行计入）、源码行文本、限定名精确性、注释/字符串不误判、语法错误
文件使报告不完整、未知名字为空的完整报告、文件引用（不自引用、JS 相对导入、
注释掉的导入不算）、关键词优先级与停用词、异常类与常量抽取、定位排序与
“问题中点名的文件”加成、未命中不编造、显式符号/文件定位、空索引标记不完整、
影响分级 0/1/2/5/6 五点参数化、受影响文件与 `reasons` 一致、改动点缺失/未给/
索引不完整三种 `unknown`、JSON 就绪、架构断言（无 AI/DB/UI、无 `open(`、
无 `os.scandir`/`os.walk`）、结果不可被后续调用篡改。

### 5.2 全量回归

```text
.venv\Scripts\python.exe -m pytest -q
1143 passed, 17 skipped in 109.23s
1160 tests collected
```

基线 F3-A 为 `1110 passed / 17 skipped`（1127 collected），新增 33 项（32 + 1），
无回归。

### 5.3 真实仓库只读探测

对本仓库 12 个真实源文件（不写入任何内容）：

| 指标 | 结果 |
| --- | --- |
| 索引 | 12 文件 / 185 ms / 7 620 字符 / 未截断 |
| 导入图 | 124 条已解析边，43 条 unresolved（标准库/第三方，属预期） |
| `read_text` 引用 | 3 处：定义 `file_access.py:609`、使用 `service.py:255`、`file_access.py:1201` |
| `read_text` 影响 | `medium`，4 个受影响文件，理由含“被 3 个文件导入：file_access.py” |

---

## 6. 未做与边界

- **未做 F3-C**（AI 建议：`analysis_prompt.py` / `analysis_advisor.py`）与
  **F3-D**（`analysis_page.py` 与导航）。
- **未引入核心模块命中**：初稿 §4.5 提到的“被理解服务标为核心模块”属于跨阶段
  组合，会传递依赖 `app.ai`，留给 F3-C。
- **未用 F2 `search()` 兜底**：引用与定位完全在索引 + 已读文本上完成。
- 非 Python 语言的导入**不做路径解析**（其模块语法与 Python 路径模型不同），
  只做词法标签并标注近似。
- 未新增依赖、未改 `app/ai/**`、未改数据库、未改 F2 的 7 个文件。
- 未 commit / push / reset / clean。

---

## 7. 待验收

1. 专项 32 + 20 passed；全量 1143 passed / 17 skipped（1160 collected）。
2. 接口限制核查结论：F2 已支持单次额度覆盖，未修改 F2。
3. 不确定结果处理可在 `tests/test_analysis_references.py` 中逐条核对
   （`complete` 语义、`unknown` 分级、`unresolved` 与不完整性的区分）。

完成 F3-B，按约定停止，等待验收。
