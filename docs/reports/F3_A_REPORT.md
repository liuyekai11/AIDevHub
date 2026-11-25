# F3-A 本地代码事实层 交付报告

日期：2026-11-16
分支：`feature/p1.3-provider-manager`（本地，未推送、未提交）
任务文档：`docs/tasks/F3_CODE_ANALYSIS.md`（五项决策已确认）

---

## 1. 本轮范围

按用户确认的决策实施 F3-A：本地代码事实层（结构抽取），**不调用 AI、不写库、
不写项目文件、不执行命令、不遍历目录、不修改 F2 遗留文件**。

| 约束 | 结果 |
| --- | --- |
| 标准库 `ast`，无新增依赖 | 是；`requirements.txt` 未改动 |
| 纯本地分析，不调用 AI | 分析层不 import `app.ai`（有测试断言） |
| 通过 F2 安全读取文件 | 所有内容经 `ProjectFileAccess.read_text`；分析层无 `open(` |
| 不写入项目文件 / 不执行命令 | 代码中无写操作、无 subprocess（有测试断言） |
| 不修改 F2 遗留的 7 个工作区文件 | `mtime` 仍为 11-13 ~ 17:04；本轮只新增文件 |
| 不 commit / push / reset / clean | 未执行任何 git 写操作；工作区与 stash 原样保留 |

决策 2 的执行差异：Windows 与 Linux/macOS **都不做**路径级枚举；分析入口只接受
调用方显式给出的路径列表，分析层自身不遍历目录（任务文档 §0.1 已同步）。

---

## 2. 交付物

| 文件 | 说明 |
| --- | --- |
| `app/projects/analysis/__init__.py` | 公开导出 |
| `app/projects/analysis/models.py` | `Symbol` / `ImportEdge` / `Skipped` / `StructureIndex`，稳定种类与截断原因常量 |
| `app/projects/analysis/budgets.py` | `StructureBudget`（20 000 字符 / 2 000 文件 / 20 秒，固定默认）+ `BudgetMeter` |
| `app/projects/analysis/structure.py` | Python `ast` 抽取 + 其他语言 F2 规则复用（含注释过滤） |
| `app/projects/analysis/service.py` | `AnalysisService.analyze(paths)` / `analyze_text(path, text)` |
| `tests/test_analysis_structure.py` | 19 项专项测试 |
| `docs/tasks/F3_CODE_ANALYSIS.md` | 决策已同步为生效状态 |
| `docs/development/CHANGELOG.md` / `DEVELOPMENT_STATUS.md` | 新增 F3-A 记录与架构约束 |
| `docs/reports/F3_A_REPORT.md` | 本报告 |

---

## 3. 设计实现要点

### 3.1 结构抽取

- **Python（`.py` / `.pyw`）**：`ast.parse` → 类/函数（含 `async`）、`qualname`、
  父定义、起止行、装饰器；`Import` / `ImportFrom` 边（模块名保留相对点、别名、
  行号；`import a.b` 无别名时绑定 `a`）。
- **其他语言**：复用 F2 `_DEFINITION_RULES`（经 `DEFINITION_SUFFIXES` 与
  `_compiled_rules`，**未复制任何正则**），把名字位置换成 `(?P<name>…)` 组，
  逐行匹配；匹配前剔除整行注释与块注释正文（行号保持不变）。规则里出现两次
  `{name}` 的模式（C# 方法、Go 变量）只捕获第一次。
- **F2 种类保留**：C#/Java 的 `method` 规则输出 `kind="method"`。
- **降级不抛出**：Python 语法错误 → `parse="regex"` + `python_syntax_error` 警告。

### 3.2 读取路径与安全

- 每个文件经 `ProjectFileAccess.read_text`：路径包含、符号链接拒绝、256 KiB
  上限、二进制检测全部沿用 F2。
- F2 拒绝转为 `Skipped`（稳定码）：`file_too_large`、`binary_file`、
  `file_unreadable`（含 `ignored_path` / `path_not_found` / `symlink_rejected` /
  `path_outside_project`，原始 F2 码保留在 `detail`）、`structure_budget`、
  `no_definition_rules`。
- `analyze_text` 是“文本已在手”的入口，仍执行 F2 的单文件大小上限，不能绕过。

### 3.3 预算与诚实记账

- 每文件预扣 200 字符，解析后按 120/符号 + 80/import 追加；放不下最小份额的
  文件记入 `skipped`（`structure_budget`）并停止，**不静默丢弃**。
- `truncated_reason` 仅四种：`chars` / `files` / `time` / `file_truncated`；
  文件数上限优先于字符上限（它才是真正阻止继续的原因）。
- F2 读取被截断（20 000 字符）→ 该文件 `warnings += file_truncated`，索引
  `truncated_reason = file_truncated`；被切断的 Python 文件解析失败时同时给出
  语法错误警告，调用方可据此判断“不完整而非语法错误”。

---

## 4. 测试结果

### 4.1 专项

```text
.venv\Scripts\python.exe -m pytest tests/test_analysis_structure.py -q
19 passed
```

覆盖：suffix 判定；`ast` 的 `qualname`/父节点/行区间/装饰器；import 别名与
相对导入；注释/字符串同名文本不计为定义；语法错误降级；`match` 语句正常解析；
TS 注释过滤与 `variable` 种类；C# `class`/`method` 规则与注释过滤；无规则后缀
不猜测；服务层跳过码、输入顺序、`to_dict` 输出、读取截断标记、字符预算
（精确填满 / 超出 / 小于单文件）、文件预算、`analyze_text` 大小上限、空输入；
架构断言（不 import aware 层、service 无 `open(`/`os.scandir`/`os.walk`、使用
注入的 F2 读取器）。

### 4.2 全量回归

```text
.venv\Scripts\python.exe -m pytest -q
1110 passed, 17 skipped in 109.30s   (1127 collected)
```

基线为 UI V2 的 `1091 passed / 17 skipped`，新增 19 项，无回归。

### 4.3 真实仓库只读探测（不写任何文件）

| 场景 | 结果 |
| --- | --- |
| 4 个真实源文件（`analyze`） | 32 ms，7 640 字符；`analyze` 定义定位到 `AnalysisService.analyze:77` |
| `app/projects/analysis/service.py` / `structure.py` | `ast`，9 / 22 符号，21 / 18 import 边 |
| `app/projects/file_access.py`（96 KB） | 经 F2 读取被截断到 20 000 字符 → 标记 `file_truncated` 并按正则降级（**符合诚实记账设计**） |
| 同文件 `analyze_text`（全文在内存） | `ast`，30 ms，100 个符号 / 22 条 import，13 个类 |

> 说明：F2 单次读取上限 20 000 字符对大型 Python 文件会截断；F3-A 如实标注为
> 不完整。是否需要在 F3-B 之前为结构抽取单独申请更大的单次读取额度（仍经 F2、
> 仍受 256 KiB 硬上限约束），属于需要用户确认的后续决策——本轮未做任何放宽。

---

## 5. 未做与边界

- 未开始 F3-B（引用 / 定位 / 影响分析）、F3-C（AI 建议）、F3-D（UI）。
- 未新增依赖、未改 `app/ai/**`、未改数据库、未改 F2 的 7 个遗留文件。
- 未做任何自动修改、命令执行、导出或持久化。
- 未 commit / push / reset / clean；`stash@{0}`、未跟踪报告与 UI V2 改动原样保留。

---

## 6. 待验收

1. 专项 `19 passed`、全量 `1110 passed / 17 skipped`。
2. 分析层安全边界可在 `tests/test_analysis_structure.py` 的架构断言中直接核对。
3. 任务文档五项决策已同步为生效条款。

完成 F3-A，按约定停止，等待验收。
