# P1.5 CitationCheck 证据分级修复 — 阶段二实现报告

- 基线：`91017f2`，分支 `feature/p1.3-provider-manager`
- 本阶段允许修改的文件（仅此三个）：`app/projects/understanding/service.py`、`tests/test_project_understanding.py`、`app/projects/understanding/prompts.py`
- `parser.py` / `tests/test_understanding_parser_multi_object.py` 的改动来自此前已验收阶段（任务 1），本阶段未触碰
- 未 commit、未 push、未 stash/reset/clean、未调用真实 API、未写生产数据库、未修改 Unity 工程、未修改 Scanner/Adapter/ContextBuilder

---

## 一、问题回顾

阶段一结论：`CitationCheck` 只做“basis 字符串是否出现在扁平事实集合中”的匹配，
无法区分“文件被识别”和“文件内容被读取”。Stage-3 真实验收中的越级条目
（dependencies 第 2 条 `detected` 引用 `Packages/manifest.json`，而 `manifest_files=[]`）
即由此产生。

## 二、规则设计（按证据语义匹配结论类型）

`detected` 只有在“所引用事实的种类能支撑结论的种类”时才保留，否则降为 `inferred`：

| 事实种类（来源） | 能支撑的结论 |
|---|---|
| 文件事实：栈 evidence 路径、manifest/entry 文件、`structure`、Git 字段 | 仅“文件存在/被识别”类结论；技术栈内容结论中的技术名必须在 CLAIM 中出现且由上下文携带 |
| 内容事实：`tools` 中由 manifest 内容提取的工具标签 | 仅能支撑 CLAIM 点名的对应工具；标签必须由 prompt 实际携带（预算裁剪后不算） |
| 结构化事实：`framework` / `language` / `version` / `package_manager` | 支撑其自身来源可支撑的结论（版本、语言、包管理器） |
| 列表事实：扫描摘要里的目录清单（`ROOT dirs: …`） | 仅支撑“列举了哪些目录”这类结论，每个目录必须在清单中 |
| 字段事实：`git.xxx = …`、`structure.xxx = …` | 所引用字段必须由 prompt 实际携带；未知 section 不成立 |
| 纯推断（`inferred` / `unknown`） | 永不升级 |

关键机制：

1. **prompt 回溯**：`_delivered_stack_entries(prompt)` 从 prompt 内嵌的 `<project_context>`
   JSON 中逐栈读回 `tools` 与结构化字段。被预算裁剪掉的事实不在 delivered 集合中。
   栈条目整体缺失时才回退到存储值（裁剪只删数据，不会新增）。
2. **CLAIM 文本解析**：去掉 CLAIM 文本中的文件路径、栈名、路径各段（`Assets`、`Packages` 等），
   再识别其点名的工具/技术（`_KNOWN_CONTENT_WORDS` + 存储的标签）。被裁掉的技术标签即使
   仍在知识库/存储中，也不进入 `delivered`。
3. 只有在上述任一条依据成立时才保留 `detected`；否则降为 `inferred`。`unknown` 永不动。
4. 不采用“文件事实一律降级”：文件被识别、内容未被读取时，**文件存在性结论**仍可 `detected`。

## 三、测试（`tests/test_project_understanding.py` 第 20–21 节）

| 测试 | 覆盖场景 |
|---|---|
| `test_manifest_path_alone_does_not_support_package_detected` | 场景 1：manifest 被识别、内容未读 |
| `test_manifest_path_with_unrelated_tool_does_not_cover_the_claim` | 场景 2：内容已读但 URP 不在其中 |
| `test_tool_extracted_from_manifest_content_keeps_detected[6]` | 场景 3：六个 Unity 工具逐一回归 |
| `test_manifest_path_with_extracted_tools_keeps_package_detected` | 场景 6：路径 + 内容证据取强者 |
| `test_file_existence_claim_on_a_file_fact_stays_detected` | 场景 4：文件存在性结论 |
| `test_structured_facts_support_their_own_claims` | 场景 5：版本/语言/包管理器 |
| `test_web_and_python_detected_claims_are_not_broken` | Web/Python 回归 |
| `test_inferred_and_unknown_are_never_upgraded` | 场景 7：只降不升 |
| `test_vague_or_invented_basis_names_nothing[3]` | 模糊/编造 basis |
| `test_trimmed_tool_lists_are_not_proven_by_a_cited_label` | 场景 8（单元级）：标签被裁 |
| `test_budget_trimmed_tools_cannot_be_proven_by_the_manifest_path` | 场景 8（必需，真实预算裁剪） |
| `test_git_and_structure_facts_support_their_own_claims` | 字段事实 + 未知 section |
| `test_content_claim_is_not_proven_by_an_inference_about_a_file` | 引用文件 ≠ 读取内容 |
| `test_a_listing_citation_proves_what_the_listing_shows` | 列表事实 |
| `test_prompt_version_and_git_recommendation_guard` | Prompt 1.2 Git 安全 |

**场景 8 的设计说明**：预算按序列化后的 context 尺寸计，而非 prompt 尺寸。构建器的裁剪
顺序为 metadata → structure → 技术栈 evidence 路径 → 技术栈 tools，tools 在约 2,100 字符处被裁掉。
测试以 `full.context.size() - 800` 为目标，并断言 `budget["trimmed"]` 中确实包含
`technical_stack:stack tool lists`、prompt 中不再有 `"urp"`、且 `Packages/manifest.json` 仍在（作为扫描输出）。
若整个栈条目被裁掉，`__init__` 会回退到存储值，测试即失去意义，因此断言裁剪确实发生在栈条目内部；
服务通过 `default_budget=ContextBudget(max_chars=limit)` 获得同一个预算。

## 四、对原有测试断言的修改及理由

1. `:1285` 预算测试：原 `json.loads(get_profile(...).detected_stack)` 抛
   `TypeError`（`detected_stack` 已是解析后的列表），改为直接断言 `stored[0]["tools"]`。
   这是测试代码缺陷，不涉及语义。
2. `:1305` 预算测试：缺少 `result = service.understand(record.id)`，`NameError`，补齐。
3. 场景 1 的“manifest 内容未采集”条目文案：阶段一核对后改为
   “No package content was captured, so the exact packages cannot be listed.”。
   理由：`manifest` 是内容声明词（`_FILE_DEPENDENT_HINTS`），若结尾出现
   “requires the manifest”，该句就被识别为 manifest 内容结论，与“文件未读”自相矛盾；
   原先的断言与结论类型不符，而非规则错误。

## 五、Prompt 1.2（仅 Git 建议约束）

仅改动 `prompts.py` 两处：`PROMPT_VERSION` 1.1 → 1.2；第 8 项 recommendations 增加
“不推荐把提交/暂存/重置/删除作为单一动作；先审阅 diff 与未跟踪文件、识别重要的未跟踪文件、
确认备份与冲突风险；最终动作由用户决定”。其余 Prompt 内容未扩展。

## 六、验证结果

### 1. 新测试
- `pytest tests/test_project_understanding.py tests/test_understanding_parser_multi_object.py -q` → **136 passed**

### 2. 全部 Understanding 测试
- 同上（两个文件即 Understanding 全部测试）→ 136 passed

### 3. 全量套件
- `pytest -q` → **817 passed, 8 skipped**

### 4. Stage-3 原始回答离线回放（前/后对比）

输入：`docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RAW_ANSWER.txt`
（SHA1 `13af52951d4ba2d12cfb7e8bbadfc94949d28e1f`）
上下文：真实验收时的数据库副本（`%TEMP%/aidh_accept_cxvy92uk/ai_dev_hub_copy.db`，
复制后只读回放，未写生产库），`ProjectContextReader.read()` 重新构建，prompt 重建后传入 `CitationCheck`。

| | detected | inferred | unknown | 合计 |
|---|---|---|---|---|
| 修复前（基线 `91017f2`，扁平匹配，同一回答同一上下文） | 4 | 30 | 2 | 36 |
| 修复后（离线回放） | 11 | 23 | 2 | 36 |

**保留 `detected` 的关键条目**（此前被扁平匹配误判或本次经语义确认）：
- `technical_stack_analysis`：Unity 2022.3.55f1c1 / C# / Unity Package Manager（结构化事实）
- `dependencies`：Unity 2022.3.55f1c1 与 Unity Package Manager（版本 + 包管理器）
- `architecture`：标准 Unity 布局（列表事实 `ROOT dirs: …`）
- `project_status` × 4、`risks` × 3：Git 字段事实（branch/upstream/commit/dirty/behind）
  与扫描结构事实（`structure.truncated`、`structure.budget_hit`）

**降为 `inferred` 的条目（全部为“只有路径匹配、无内容级或结构化事实支撑的内容结论”）**：
1. `technical_stack_analysis`：“Detected Unity tooling includes URP, Cinemachine, Timeline, TextMesh Pro, uGUI and Physics.”
   — 仅引用 workflow 证据路径，无内容级/结构化事实支撑这组工具
2. `technical_stack_analysis`：“URP usage is corroborated by …”
   — 引用的是 Assets 下的文件路径/目录清单，不是 manifest 内容
3. `dependencies`：“Detected Unity packages/tools: …”
   — 仅 `Packages/manifest.json` 路径，即 Stage-3 报告的越级条目（问题所在）

**六个 Unity 工具逐一检查**（在模拟上下文 `_unity_stack(tools=_TOOLS)` 下参数化）：
URP / Cinemachine / Timeline / TextMesh Pro / uGUI / Physics —— 引用自身标签时均保持 `detected`
（`test_tool_extracted_from_manifest_content_keeps_detected[6]` 全部通过）；
而真实 Stage-3 回答中未由内容支撑的三个综合条目降为 `inferred`（上列）。

**“未采集”陈述**：场景 1 中的 “No package content was captured, so the exact packages
cannot be listed.” 是对“内容未被读取”这一文件/结构事实的陈述，不是内容结论，保持 `detected`
（`test_manifest_path_alone_does_not_support_package_detected` 断言）。

### 5. Web / Python 回归
`test_web_and_python_detected_claims_are_not_broken` 通过；Python “Uses PostgreSQL + requirements.txt”
仍降级为 `inferred`。

### 6. Prompt 版本与 Git 安全
`PROMPT_VERSION == "1.2"`；四条 Git 约束短语均在 `_INSTRUCTIONS` 中，测试覆盖。

### 7. 文件保护
- 修改：仅 `service.py`、`tests/test_project_understanding.py`、`prompts.py`（外加此前已验收的 `parser.py`）
- untracked 文件：无删除、无覆盖（12 项 untracked 保持原样）
- 生产数据库、Unity 工程：未触碰
- 新增报告文件：本文件

## 七、本阶段未改动但已知的实现细节

- `_FIELD_SECTIONS` 使用 `fact.partition(".")` 取 section：`git.is_dirty = true` → `git`。
  `requirements.txt (missing)` → section `requirements` 不在表中，不会误判。
- 语音/中英文混排的 claims 只按小写英文字面识别，与既有 `_KNOWN_CONTENT_WORDS` 设计一致。

## 八、停止点

本阶段完成，等待只读评审。未 commit、未 push、未执行阶段三真实 API 验收。
