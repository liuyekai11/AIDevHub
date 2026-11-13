# AIDevHub Task D — Scanner 扫描结果接入 Understanding 上下文 — 完成报告

- 分支：`feature/p1.3-provider-manager`（基线提交 `91017f2`）
- 前置：Task C（Unity Scanner 分层扫描）已验收通过
- 范围：`ContextBuilder` / `ProjectContext.structure` 与相关测试；Scanner、CitationCheck、Understanding 业务逻辑、适配器、UI 均未改动
- 状态：**待验收**（未 commit / push / stash / reset / clean）

---

## 1. 现状检查（目标 1）

实际发给模型的 prompt 由 `understanding/service.py` 的 `build_prompt(context_json=context.to_json(), ...)` 生成，**`ProjectContext.to_json()` 原样嵌入**。因此「哪些扫描信息进入 prompt」完全由 `ContextBuilder` 组装的 `structure` 段决定。Task C 之前：

- `StructureSection` 只有 `files_scanned / total_bytes / truncated / budget_hit / entry_files / manifest_files / category_counts / extension_counts` 等旧字段；
- `key_files`、`category_coverage`、`code_first` 只存在于 profile summary，**未进入上下文**，模型完全看不到。

## 2. 接入方式（目标 2）

在 `StructureSection` 新增三个字段，经 `_structure_section` 从 profile summary 读取：

| 字段 | 来源 | 形态 | 说明 |
| --- | --- | --- | --- |
| `key_files` | `summary["key_files"]` | `{path: {"size", "mtime"}}`，按路径排序，**上限 40 条** | 只保留 well-formed 条目；路径存在 ≠ 内容 |
| `category_coverage` | `summary["category_counts"]` | `{"code": 867, "asset": 13, …}`（`code` 在前） | 让模型知道扫描到了哪些类别、各多少 |
| `code_first` | `summary["code_first"]` | `true/false/null` | `true` = 代码优先救援触发过（说明常规遍历被预算截断）；`null` = 扫描未报告 |

`truncated` / `budget_hit` 原本就在 `structure` 中，本轮保证它们在预算裁剪后**仍保留**（见 §3）。

`StructureSection.to_dict()/from_dict` 同步支持这三个字段（`project_context.py`），上下文可 JSON 往返。

## 3. 预算机制与裁剪顺序（目标 3）

裁剪顺序 `_TRIM_PRIORITY`（metadata → git → structure → technical_stack）**完全未改**；只在 structure 段内部做了两处有意的调整：

1. **structure 压缩步骤**保留 `category_coverage`、`code_first`、`truncated`、`budget_hit`，最先丢弃 `key_files`（它是新增字段里最宽的一个）。即：预算再紧，模型仍能知道「扫描不完整（truncated / budget_hit）」「扫描到哪些类别（category_coverage）」「代码是否靠救援取得（code_first）」，只是拿不到关键文件清单。
2. **structure 压缩与 summary 压缩都保留 `entry_files` / `manifest_files`**。原因：这两份文件清单是上下文里其它部分的事实来源——技术栈的 `evidence` 路径（如 `Packages/manifest.json`）和 CitationCheck 依赖它们作为「文件存在」依据；若被提前裁掉，就会出现「技术栈标签还在、其证据路径已不在」「引用 manifest 路径被判为虚构」的退化。**这是原有的一处耦合缺陷，本轮一并修正。**

> 注意：`key_files` **没有**并入 `_COMPACT_SUMMARY_KEYS` / `_COMPACT_STRUCTURE_KEYS`，压缩后两者都显式为 `{}` / `[]`。为区分「项目本来没有关键文件」与「有关键文件但被预算裁掉」，新增轻量标记 `key_files_omitted`（见 §3.1）。

新增信息不会挤掉已有重要内容：manifest 路径、entry 路径、技术栈标签在压缩后均保留；trim 顺序不变，新增字段只在 structure 段压缩这一步被移除。

### 3.1 `key_files_omitted` 标记（验收补充）

`StructureSection` 新增 `key_files_omitted: bool = False`：

| 情形 | `key_files` | `key_files_omitted` |
| --- | --- | --- |
| 完整上下文，有关键文件 | 非空 | `false` |
| 项目确实没有关键文件（扫描未采集） | `{}` | `false` |
| **因预算裁剪而丢弃关键文件** | `{}` | **`true`** |
| 尚未发生裁剪 | 非空或 `{}` | `false`（默认值） |

实现：仅在 structure 压缩步骤真正丢弃关键文件时置位——`_compact_structure` 返回 `reduced["key_files_omitted"] = bool(structure.key_files)`，`_STEP_STRUCT_COMPACT` 以替换方式写入新的 `StructureSection`；裁剪顺序与证据规则不变。该标记随 `structure` 段进入 prompt，并支持 `to_dict`/`from_dict` 往返（缺省视为 `false`）。

代价：无条件随上下文序列化，约 26 个字符（`"key_files_omitted": false`）。

## 4. 文件存在 / 文件内容 / 结构化统计的区分（目标 4）

- **文件存在**：`manifest_files`、`entry_files`、`key_files` 的键（路径）；
- **文件内容**：本轮**没有任何新字段携带内容**。`key_files` 只带 `size` / `mtime`（字段注释明确：大小不是内容、不能证明文件声明了什么）；
- **结构化统计**：`files_scanned`、`total_bytes`、`category_coverage`、`extension_counts`；
- **完整性元数据**：`truncated`、`budget_hit`、`code_first`。

CitationCheck 逻辑**未修改**：其 `_FIELD_SECTIONS` 与文件事实来源仍是 `manifest_files` / `entry_files` / stack evidence，路径仍只证明「文件存在」。新增的 `key_files` / `category_coverage` 不进入可引用事实集，因此「用路径证明内容」的风险不升反降（模型看到的是统计，而不是更多可引用的路径）。

## 5. 模型识别扫描不完整（目标 5）

`truncated=true` + `budget_hit="bytes"|"files"|"depth"|"time"` + `code_first=true` 三个信号在**任何预算下**都随 `structure` 段保留（§3），配合 `category_coverage` 的类别分布，模型可以判断：

- 常规遍历是否被截断、被什么截断；
- 代码是靠救援取得的（可能只有预算耗尽点附近的代码）；
- 哪些类别根本没被扫到（`category_coverage` 中缺省或计数很小）。

## 6. 测试（目标 6）

### 6.1 新增测试（`tests/test_context_builder.py`，9 个）

- `test_scan_coverage_reaches_the_model_prompt` — prompt 文本（`to_json()`）中确实出现 `key_files` / `category_coverage` / `code_first` / `truncated` / `budget_hit`，且内容正确；
- `test_category_coverage_lists_code_first` — `code` 排第一；
- `test_key_files_are_bounded_and_sorted_by_path` — 上限 40、按路径排序；
- `test_key_files_without_a_well_formed_info_map_are_ignored` — 非映射 / 非数字 / 布尔值条目被丢弃；
- `test_scan_without_coverage_fields_reports_none_not_false` — 旧 summary 无 `code_first` 时为 `None` 而非 `False`；
- `test_missing_scan_summary_carries_no_coverage` — 无 summary 时结构段为空；
- `test_trimming_drops_key_files_before_coverage_and_completeness` — 真实预算裁剪下 `key_files` 被丢弃，`truncated/budget_hit/code_first/category_coverage` 保留；
- `test_new_scan_fields_never_displace_manifests_or_stack_labels` — 裁剪后 manifest 路径与 stack tools 与「无新字段的构建」一致；
- `test_compact_structure_keeps_the_fields_that_describe_coverage` — 压缩集合的单元验证。

### 6.1.1 `key_files_omitted` 补充测试（4 个）

- 真实裁剪后 `key_files == {}` 且 `key_files_omitted is True`（并入 `test_trimming_drops_key_files_before_coverage_and_completeness`）；
- `test_key_files_omitted_is_false_when_keys_were_kept` — 无裁剪时为 `False`；
- `test_key_files_omitted_is_false_when_the_scan_had_no_keys` — 裁剪确实发生、但扫描本无关键文件时仍为 `False`（两种「空」可区分）；
- `test_key_files_omitted_survives_the_json_round_trip` — JSON 往返保持；
- `test_key_files_omitted_defaults_to_false_on_input` — 输入侧默认值。

### 6.2 预算核算修复（本轮暴露的既有缺陷）

新增字段使 `structure` 段变大，暴露了 `metadata.budget.final_chars` 的**自引用**问题：该字段本身也参与序列化，按「占位 `0` 测量后再写回数字」会少算 `位数−1` 个字符，使上下文比目标多出几个字符；`_keep_fitting` 的知识裁剪试验也因未写入 `trimmed` 列表而低估最终尺寸。修复：

- `_zero_measured(context)`：按「占位 `0` 测量的尺寸 + 位数 − 1」给出**返回对象真实尺寸**；
- `_apply_budget`：真实尺寸已在目标内时停止裁剪（`bookkeeping_gap`），不再为几个记账字符多裁一步；
- `_keep_fitting`：试验上下文完整复现 `_finalise` 会写入的 counts / budget / trimmed，并按真实宽度判定；
- `_finalise`：最后写回的 `final_chars` 恒等于 `context.size()`；
- `_try(_STEP_STRUCT_COMPACT)` 改为**替换**为压缩后的 `StructureSection`（原先逐字段 `setattr`，缺失字段不会被清除，导致 `key_files` 从未真正被裁掉）；
- `_compact_summary` 保留 `entry_files` / `manifest_files` 为列表（保证 `StructureSection.from_dict` 可用）。

### 6.3 测试结果

```
.venv/Scripts/python.exe -m pytest tests/test_context_builder.py tests/test_context_reader.py tests/test_project_understanding.py -q
# 260 passed

.venv/Scripts/python.exe -m pytest -q
# 859 passed, 8 skipped（Task C 后基线：846 passed / 8 skipped；新增 13 个测试）
```

仅 `tests/test_context_reader.py` 的 3 个预算断言由 `size() <= 2700` 改为 `_content_size() <= 2700`（剔除项目自身路径长度与 `final_chars` 记账位数这两个与烘焙无关的常量偏移；`final_chars == size()` 的断言改为精确相等，保留原有语义）。`test_project_understanding.py` **未修改**。

## 7. 真实工程验证（`D:/mon/DFHMI03`，只读）

| 场景 | 上下文规模 | `key_files` | `key_files_omitted` | `category_coverage` | `truncated/budget_hit` | `code_first` | manifest 路径 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 默认预算（120k） | 10,979 字符 | 14 条 | **false** | code 867 / other 79 / asset 13 / data 2 / docs 2 | true / bytes | true | 8 条 |
| 目标 20,000（无裁剪） | 10,980 字符 | 14 条 | **false** | 同上 | true / bytes | true | 8 条 |
| 目标 9,000 | 2,857 字符（压缩后） | 0 条（已裁） | **true** | 同上（保留） | true / bytes（保留） | true（保留） | 8 条（保留） |
| 目标 6,000 / 4,500 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 | 同上 |

结论：完整预算下模型可以拿到关键文件、类别覆盖与截断状态；压缩后丢失的只有 `key_files` 与体积统计明细，**截断/覆盖率/代码救援信号与 manifest 路径全部保留**，且 `key_files_omitted=true` 明确告诉模型关键文件是被预算裁掉的、而不是项目没有。

## 8. 剩余问题

1. **`key_files_omitted` 的代价**：无条件序列化约占 26 字符；只有裁剪发生时才有信息量。若后续希望进一步压缩，可改为仅在 `true` 时写入（会改变 JSON 形状，需另行确认）。
2. **`key_files` 上限 40**：真实工程 14 条全部保留；大型工程只保留路径排序前 40 条。
3. **`code_first` 的语义**：`true` 表示「代码优先救援触发」，不表示「全部代码已覆盖」；代码覆盖仍受预算限制（真实工程 867 个 `.cs`，扫描仍 `truncated`）。
4. **`final_chars` 自引用最多带来 3 字符超目标**：当目标恰好卡在「内容尺寸 + 记账位数」之间时，返回对象可能比目标多出 1–3 个字符用于记录自身尺寸；已在 `_zero_measured` 注释中说明，测试按内容尺寸判定。

## 9. 验收建议

1. 复核 §2–§5 的字段选择、裁剪顺序与「路径 ≠ 内容」的边界；
2. 复核 §3 的耦合修复（压缩后保留 `entry_files` / `manifest_files`）是否符合预期；
3. 复核 §3.1 `key_files_omitted` 的语义与开销是否可接受；
4. 如需 commit，请另行指示（当前未提交任何内容）。
