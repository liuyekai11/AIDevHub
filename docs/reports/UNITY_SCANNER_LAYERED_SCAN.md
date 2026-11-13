# AIDevHub Unity Scanner 分层扫描能力完善 — 完成报告

- 分支：`feature/p1.3-provider-manager`（基线提交 `91017f2`）
- 真实工程：`D:/mon/DFHMI03`（Unity 2022.3.55f1c1，只读验证，未做任何修改）
- 范围：仅 Scanner 与扫描相关测试；Understanding / CitationCheck 业务逻辑未改动
- 状态：**待 ChatGPT 验收**（未 commit / push / stash / reset / clean）

---

## 1. 修改文件

| 文件 | 修改内容 |
| --- | --- |
| `app/projects/scanner.py` | 分层扫描主体：关键文件优先、代码优先救援、最大子树优先遍历、忽略目录补充 |
| `tests/test_project_scanner.py` | 新增 Unity 工程夹具与 12 个分层扫描测试 |
| `tests/test_project_understanding.py` | 两个「真实预算裁剪到工具列表」的测试改为**定位**首个裁剪掉工具列表的预算（原因见 §5） |

未修改：`app/projects/understanding/*`、`app/ui/*`、适配器、生产数据库、真实 Unity 工程。

### 1.1 `app/projects/scanner.py` 设计

**a) 关键文件优先（key-file pass）** — `_scan_key_files` / `_take_key_file`

在遍历开始前，按已知位置采集项目级配置，**不消耗遍历预算**（总量仍计入 `files_scanned` / `total_bytes`）：

- 根目录一层：`package.json`、`*.csproj` / `*.sln` / `*.slnx` / `*.vcxproj` / `*.xcodeproj` 等 IDE/构建元数据；
- `KEY_FILE_PATHS`（10 条 Unity 约定路径）：`ProjectSettings/ProjectVersion.txt`、`ProjectSettings/ProjectSettings.asset`、`QualitySettings` / `EditorSettings` / `TagManager` / `InputManager` / `BuildProfileSettings`、`Packages/manifest.json`、`Packages/packages-lock.json`、`unityversion.txt`；
- `Assets/` 下有界搜索 `*.asmdef`（`KEY_SCAN_DEPTH=4` 层、`KEY_SCAN_DIRECTORIES=20` 个目录、受时间预算约束）；
- 非 Unity 布局（无 `Packages/` 且无 `ProjectSettings/`）时退化为有界的一层目录列表，防止误判。

实现要点：

- **按约定路径探测、按磁盘真实大小写记录**：新增 `_find_child(root, name)` 以忽略大小写的方式定位 `Packages` / `ProjectSettings`，避免在 Windows 上以 `packages` 前缀打开目录导致树节点键变成小写（`KeyError: 'Packages'` 的根因）；
- **不误收同名文件**：`package.json` 只收根目录的（`web/package.json` 等留给遍历），其余关键文件必须命中约定路径或后缀；
- **关键文件不重复计数**：与遍历共用幂等 `record()`（小写路径去重），遍历到达时只补树节点，不二次计数；
- 新增 `ScanResult.key_files`（小写相对路径 → `size` / `mtime`），写入 `to_profile_summary()["key_files"]`（上限 200 条）。

**b) 最大子树优先遍历** — `_walk` / `_subtree_sizes` / `_listing_sizes`

用自实现的 `_walk` 生成器替代 `os.walk`，每个目录只列一次：同时对每个子目录做「子树字节量」加权（仅 stat，`CODE_WEIGHT_DIRECTORIES=2000` 目录上限）与「一层列表字节/文件数」统计，**按子树从大到小**入栈。预算耗尽时留下的是大资源树的一部分，而不是把预算全花在排序靠前的目录上。`os.walk` 原有的忽略、符号链接、越界、深度、错误上报规则全部保留。

**c) 代码优先救援（code-first pass）** — `_code_first_needed` / `_collect_code` / `_code_rescue_slots`

在**进入每个目录之前**，用已经拿到的列表信息预测「继续遍历是否会在到达源码前耗尽预算」（当前目录待遍历文件数 / 字节、各子目录子树字节、一层列表字节与文件数、文件预算余量）。预测为「会」时：

- 先对该目录下的子目录做有界统计（`_weight_of_tree`），把代码文件优先收进结果（`CODE_FILES=5_000` 上限，最少 50 个，且保留一半文件槽位给其后遍历）；
- 字节上限会**预留**当前目录剩余待遍历文件所需字节，保证它们仍能被计入；
- 同一文件即使救援跑了两层（根目录一次、`Assets/Scripts` 一次）也只计数、只登记一次（`code_end_files` 去重）。

结果新增 `code_first: bool` 与 `code_end_files`；`to_profile_summary()` 新增有序的 `category_coverage`（`code` 排第一）。

**d) 预算与截断语义不变**

- 四个独立预算（文件数 20 000 / 字节 200MB / 深度 12 / 时间 30s）与 `truncated` / `budget_hit ∈ {files, bytes, depth, time}` 完全保留；
- 关键文件是「小体积基座事实」，不占用遍历预算；因此 `total_bytes` 可能略超字节上限，但 `budget_hit="bytes"` 仍如实上报；
- `DEFAULT_IGNORE_DIRS` 增加 `.vs`（Visual Studio 每用户状态：`.db` / `.suo` / `.vsidx`，在真实工程中 210MB），`.git` / `Library` / `Logs` / `obj` 等原有忽略不变。

**e) 字段兼容性**

`ScanResult` 只新增字段，未改字段含义；`to_profile_summary()` 只新增键，原有键（`files_scanned`、`truncated`、`entry_files`、`manifest_files` 等）不变。因此 `ContextBuilder`、`Understanding`、`CitationCheck` 均无需修改即可消费。

---

## 2. 测试结果

### 2.1 新增/更新测试（`tests/test_project_scanner.py`）

新增 Unity 夹具 `_unity_project()`（`ProjectSettings/ProjectVersion.txt`、`ProjectSettings.asset`、`Packages/manifest.json`、5 张 `Assets/Textures/*.png`）与 12 个测试，覆盖：

- 字节预算停住遍历时关键文件仍齐全（version / settings / manifest）；
- 关键文件只计一次（`files_scanned` / `total_bytes` / 扩展名统计 / `manifest_files` 各一次）；
- `package.json` 不遮蔽后出现的 `web/package.json`；
- 根目录 IDE 元数据在预算耗尽后仍是关键文件；
- 关键文件落入对应父节点（`Packages` / `ProjectSettings`，且不出现在 `ROOT`）；
- `Assets/Scripts/*.asmdef` 进入 `entry_files`；
- 字节预算耗尽时代码优先救援生效（`code_first`、`code_end_files`）；
- 无预算停按时代码优先救援不触发；
- 救援不重复计数、`code_end_files` 无重复；
- 最大子树优先遍历；
- `.vs` 被忽略。

### 2.2 测试命令与结果

```
.venv/Scripts/python.exe -m pytest tests/test_project_scanner.py -q
# 48 passed, 2 skipped（2 个 skip 为 Windows 不支持的权限/符号链接场景）

.venv/Scripts/python.exe -m pytest -q
# 846 passed, 8 skipped，84.38s（修改前全量基线：835 passed / 8 skipped）
```

全量通过，无回归。

---

## 3. 扫描前后对比（真实工程 `D:/mon/DFHMI03`，默认预算 200MB）

| 指标 | 修改前（基线 `91017f2`） | 修改后 |
| --- | --- | --- |
| 扫描文件数 | **431** | **963** |
| 统计字节 | 210,247,067 | 274,286,875 |
| `truncated` / `budget_hit` | True / bytes | True / **bytes**（保留） |
| 耗时 | 0.17s | **0.95s** |
| `manifest_files` | **`[]`** | **8 条**：`Packages/manifest.json`、`Packages/packages-lock.json`、`ProjectSettings/ProjectVersion.txt`、`ProjectSettings.asset`、`QualitySettings.asset`、`EditorSettings.asset`、`TagManager.asset`、`InputManager.asset` |
| `key_files` | 无此字段 | 14 条：上述 8 条 + `DFHMI03.sln` + 5 个根目录 `*.csproj` |
| `category_counts` | code **3** / asset 164 / other 261 / data 2 / docs 1 | code **867** / other 79 / asset 13 / data 2 / docs 2 |
| `code_first` | 无此字段 | True |
| 目录树节点 | `ROOT`、`Assets`、`Assets/AIRIn`、`Assets/AIROut`、`Assets/CollectedRes`、**`.vs`、`.vs/DFHMI03`** | `ROOT`、`Packages`、`ProjectSettings`、`Assets`、`Assets/Res` |
| 忽略目录 | `.git`、`Library`、`Logs`、`obj` | 同上 + `.vs` |
| Unity 适配器 | 2022.3.55f1c1 / confidence 1.0 | 不变（2022.3.55f1c1 / 1.0，evidence 含 `ProjectSettings/ProjectVersion.txt`） |
| 错误 | 0 | 0 |

关键结论：修改前 200MB 预算被 `.vs` 与 `Assets` 大资源树吃掉，**`Packages/manifest.json` 与 `ProjectSettings/*` 完全未进入结果，C# 代码只有 3 个**；修改后同一预算下基础事实 100% 到位，代码类文件从 3 个提升到 867 个，同时**截断状态与预算命中仍如实上报**。

### 3.1 文件数预算下的救援验证

| 预算 | 文件数 | code | budget_hit | 关键文件 | manifest_files |
| --- | --- | --- | --- | --- | --- |
| `max_files=300` | 238 | 142 | bytes | 14 | 8 |
| `max_files=1000` | 588 | 492 | bytes | 14 | 8 |

### 3.2 非 Unity 工程回归

- AIDevHub 自身（`D:/AItool/AI Dev Hub`）：137 文件，`truncated=False`，`budget_hit=None`，`code_first=False`，无错误，`manifest_files=["pyproject.toml","requirements.txt"]`、`entry_files=["app/main.py"]` 与基线一致；
- 全部现有 scanner / context_builder / understanding 测试通过（§2.2）。

---

## 4. 剩余问题

1. **`Understanding` 不消费 `key_files`**：本轮未扩大范围，`key_files`（含大小/mtime）只写入 profile summary；Understanding 的上下文仍只引用 `manifest_files` / `entry_files`。Unity 版本已通过 `manifest_files` 中的 `ProjectVersion.txt` 进入上下文。
2. **字节预算语义**：关键文件不占遍历预算，因此 `total_bytes` 可超过 `max_total_bytes`（真实工程 274MB vs 200MB）。这是有意的「小体积基座事实」取舍，已在代码注释与报告中说明；若验收要求总量严格 ≤ 上限，需要改为「关键文件先计入、遍历可用字节 = 上限 − 关键文件字节」。
3. **耗时**：每层目录的子树加权仅 stat，不读内容；真实工程 0.95s（修改前 0.17s）。大工程下需要留意 30s 时间预算的余量（目前远未触及）。
4. **真实工程代码覆盖为 867 个 `.cs`，不是全部**：200MB 预算仍会截断（`truncated=True`），救援只保证「预算耗尽点附近」的代码被优先收录；继续提升覆盖需要调大预算或做按目录配额的二阶段扫描，超出本轮范围。
5. **非约定布局的 `.asmdef`**：仅在 `Assets/` 第一层内、且最多 4 层深的有界搜索中采集；其余位置依赖遍历。
6. **`category_coverage` 与 `code_end_files` 的 profile 上限**：分别 50 条 / 50 条（与既有列表一致），完整数据保留在 `ScanResult` 中。

---

## 5. 附带修复（测试稳定性，非业务逻辑改动）

`tests/test_project_understanding.py` 中 `test_budget_trimmed_tools_cannot_be_proven_by_the_manifest_path` 与 `test_trimmed_tool_lists_are_not_proven_by_a_cited_label_in_a_real_trim` 原以固定偏移（`full_size - 800` / `- 900`）构造裁剪预算，依赖扫描摘要的字数。本次扫描摘要新增 `key_files` / `category_coverage` / `code_first` / `code_end_files` 字段，摘要变大，固定偏移不再能裁剪到 `technical_stack:stack tool lists` 这一步。

改为辅助函数 `_first_trim_with_tool_lists_gone()`：在 `full_size` 以下**定位**第一个真正裁剪掉工具列表的预算，再执行原有断言（裁剪步骤、`"urp"` 不在 prompt、`Packages/manifest.json` 仍在 prompt、标注降级为 `inferred`）。测试验证的仍然是「真实裁剪」行为本身，只是不再硬编码字节偏移；Understanding 业务代码未改动。

---

## 6. 验收建议

1. 复核 §1 的分层扫描设计是否满足「关键文件稳定采集 + 预算保护 + 截断标记」；
2. 对 §4-2（`total_bytes` 可超字节上限）的取舍给出结论；
3. 复核 §5 的测试改动方式是否可接受；
4. 如需 commit，请另行指示（当前未提交任何内容）。
