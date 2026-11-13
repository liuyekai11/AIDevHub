# P1.5 CitationCheck 阶段二 — R3 最小修订报告（R2-A / R2-B / R3 / R4）

- 分支：`feature/p1.3-provider-manager`
- 基线提交：`91017f2`
- 任务：d036「P1.5 CitationCheck 阶段二 — R3 最小修订执行授权」
- 状态：代码修改、测试、离线回放与探针均已执行完毕；**未 commit、未 push、未执行阶段三真实 API 验收**。

---

## 1. 修改文件清单

| 文件 | 是否授权 | 说明 |
| --- | --- | --- |
| `app/projects/understanding/service.py` | 是 | 本次 R2-A / R2-B / R3 / R4 修订的全部代码 |
| `tests/test_project_understanding.py` | 是 | 新增 23 个测试函数（纯新增，`git diff -U0` 无删除行） |

**未修改**（受保护）：`parser.py`、`prompts.py`、`context_builder.py`、Scanner / Adapter / ContextBuilder、数据库模型、生产数据库、Unity 工程。
`parser.py` 与 `prompts.py` 中的未提交修改来自上一阶段已授权的 Stage-2 工作，本次未触碰，也未回滚。

`git status --short`：

```
 M app/projects/understanding/parser.py          (阶段二既有修改，本次未动)
 M app/projects/understanding/prompts.py         (阶段二既有修改，本次未动)
 M app/projects/understanding/service.py         (本次修订)
 M tests/test_project_understanding.py           (本次新增测试)
?? docs/reports/FIX3_FIX4_FINAL_ACCEPTANCE.md
?? docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md
?? docs/reports/P1_5_CITATIONCHECK_STAGE2_R2_REVIEW.md
?? docs/reports/P1_5_CITATION_EVIDENCE_GRADING_STAGE2.md
?? docs/reports/PARSER_MULTIPLE_JSON_DIAGNOSIS.md
?? docs/reports/REAL_UNITY_HMI_ACCEPTANCE.md
?? docs/reports/REAL_UNITY_HMI_RUN.json
?? docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST.md
?? docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RAW_ANSWER.txt
?? docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RUN.json
?? scripts/real_unity_hmi_acceptance.py
?? tests/fixtures/
?? tests/test_understanding_parser_multi_object.py
?? "启动 AI Dev Hub.bat"
```

`git diff --stat`：

```
 app/projects/understanding/parser.py  |  174 ++++-
 app/projects/understanding/prompts.py |   29 +-
 app/projects/understanding/service.py | 1137 ++++++++++++++++++++++++++++++++-
 tests/test_project_understanding.py   |  750 ++++++++++++++++++++++
 4 files changed, 2032 insertions(+), 58 deletions(-)
```

（`service.py` / `tests` 的统计包含阶段二的 R1/R2 工作；`parser.py` / `prompts.py` 为阶段二既有修改。本次 R3 追加的改动见下节。）

---

## 2. 每项修订的代码位置与语义

### R2-A：预算裁剪后“未送达”的栈字段不得由存储值补回

**`_delivered_stack_entries`（service.py:1230）**

- 返回 `None`：prompt 不可读（无 prompt / 无标签 / JSON 不可解析 / 不是对象）→ 此时存储值是“模型看到了什么”的唯一依据，允许回落。
- 返回 `{}`：prompt **可读**但 `technical_stack` 不是列表 → 没有栈被送达，任何存储工具/内容字段都不得补回。
- 返回 `{index: entry}`：逐条按 prompt 实际内容判定；条目存在但 `tools` 被裁剪 → 使用 prompt 中的空工具列表，`framework/language/version/package_manager` 不被重新引入。

`__init__`（service.py:262-281）据此构建 `_delivered_tools` / `_delivered_content`：条目缺失时只保留 `name`（结构），内容字段为空。

### R2-B：named_facts 旁路 — 工具标签是内容事实，必须由 prompt 送达

- `proven_names`（service.py:532）只包含“存储扫描中有 **且** prompt 实际送达”的名称。
- 文件规则（service.py:633）、尾部规则（service.py:672）均要求 `named_stored <= proven_names`；tool 标签额外受 `tool_claims` 约束（见 R4）。
- 真实的 `_STEP_TOOLS` 裁剪场景（`technical_stack:stack tool lists`）由 `test_trimmed_tool_lists_are_not_proven_by_a_cited_label_in_a_real_trim` 覆盖：prompt 中无 `"urp"` → citing `urp` 降级；version 事实仍送达 → 保持 detected。

### R3：`_FIELD_SECTIONS` 字段引用必须读取 prompt 实际携带的 project_context

**`_field_matches`（service.py:1262 起）与 `_section_values` / `_section_lists`（service.py:1255、1262）**

- 引用中的 section 必须属于 `_FIELD_SECTIONS = {git, structure, knowledge, context_status, profile}`；不存在的 section（如 `repo.lfs`）一律不成立。
- section 中的字段必须真实存在于 prompt 携带的 JSON 中；`=` 后的值必须与送达值一致（数值、布尔、字符串、列表按 `_as_members` 比较）。
- `knowledge` 特例：
  - `knowledge.architecture`（带点）要求送达的 knowledge 列表中存在 `knowledge_type == architecture` 的条目；
  - `knowledge = []`（不带点）只有当送达列表确为空时才成立，空列表不会“证明”任何存储条目；
  - 裸 `knowledge`（无 `=`）只要求该 section 存在。
- `_delivered_context`（service.py:1186）此前忽略 prompt 末尾的 `<context_status>{...}</context_status>` 块，导致 `context_status.missing_sources = [knowledge]` 无法被证明。现将其折叠进送达字典的 `data["context_status"]`（completeness / missing_sources 从正文继承后由状态块覆盖）。

要求中的探针（`probe_git_scope.py` 实测，见 §5）：
`git.modified = 25` → detected；`git.branch = main`（实为 dev）→ inferred；`git.remote_host = github.com`（不匹配）→ inferred；`structure.directories_scanned = 9999` → inferred；knowledge 为空时 `knowledge.architecture` → inferred；`repo.lfs = true` → inferred；被裁剪的 `git.remote_host`（无 `=`）→ detected（字段本身送达，值未声明）。

### R4：目录列表 ≠ 文件列表；文件存在不能证明内容；补齐 `all()` 空集恒真

- **目录/文件区分**：`_tree_entries` 保持 `dirs` 与 `files` 分离；`_listing_cited` + `_files_permit` + `_files_listed`（service.py:1085）要求声称的文件必须真实出现在某个列表条目的 `files` 中——父目录存在不能推出文件存在。
- **技术/插件/框架用途**：目录存在不能证明；`_uncarried`、`technologies`、`tool_claims`、`_listing_cited` 中的完整性判定共同拒绝“列表 → 用途”的跳跃。
- **扫描完整性**：`_COMPLETENESS_WORDS`（service.py:1110）使“fully scanned / read the contents / every file …”类claim无法由任何目录列表证明。
- **`named` 为空时 `all()` 恒真**：文件规则（service.py:658）与 `_listing_cited` 均改为 `not named_content or ...` / 显式非空判断，空集不再自动通过。
- **保留正常目录枚举结论**：“A standard Unity layout: Assets, Packages …” 仍 detected（`test_directory_listing_*` 与 probe 4 的 5a）。

**证据文件 vs 列表文件（本次新增，R4 收尾）**

- `self._evidence_files`（service.py:291-304）：prompt 实际送达的栈条目中，**tools 非空**的条目的 evidence 路径。裁剪掉工具列表的条目，其 evidence 路径不再具备“能佐证所声明工具”的资格。
- `self._listed_files`（service.py:353）：出现在目录列表 `files` 中的文件名——只证明存在，不证明内容。
- `tool_claims`（service.py:436）与 `cites_evidence`（service.py:443）：claim 命名了工具标签（`_TOOL_LABELS`）时，文件引用只有在 `cites_evidence`（引用了某条已送达工具的 evidence 路径）且所有 tool 标签都已在 prompt 送达时才可通过文件规则/尾部规则；否则只能由送达的内容事实（`_names(fact, self._delivered_tools/_delivered_content)`）证明。
- 设计效果：`Packages/manifest.json`（栈条目 evidence）可佐证 URP；`UniversalRenderPipelineGlobalSettings.asset`（仅出现在列表里）不可。

---

## 3. 新增 / 修改的测试

`tests/test_project_understanding.py` 共新增 23 个测试函数（原有测试**无修改**：`git diff -U0` 显示删除行数为 0）。

| 测试 | 对应要求 | 说明 |
| --- | --- | --- |
| `test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values` | R2-A（指定名） | 真实扫描项目；prompt 由同一 context 序列化时移除栈列表构建（builder 本身不会清空 technical_stack，这是可达的“prompt 无栈”形态）；stored tools / manifest path / version 全部 inferred |
| `test_trimmed_tool_lists_are_not_proven_by_a_cited_label` (x3 变体) | R2-B（指定名，已收紧） | 条目存在但 tools 为空：`urp` inferred、version detected |
| `test_trimmed_tool_lists_are_not_proven_by_a_cited_label_in_a_real_trim` | R2-B | 真实 `_STEP_TOOLS` 裁剪：断言 `technical_stack:stack tool lists` 被裁剪、prompt 中无 `"urp"` |
| `test_budget_trimmed_tools_cannot_be_proven_by_the_manifest_path` | R2-B | 被裁剪标签 + manifest 路径 citation → inferred |
| `test_git_field_values_must_match` | R3（指定名） | 值匹配 detected；值不符 / 编造字段 / 不存在 section inferred；`knowledge.architecture` 在种子含 architecture 条目时 detected（种子 `_seed` 默认写入 `("architecture", "Entry", ...)`，旧断言为 inferred 与“字段必须真实存在”语义相矛盾） |
| `test_knowledge_field_names_a_stored_entry` | R3 | `knowledge.deployment` inferred、`knowledge.architecture` detected |
| `test_delivered_context_includes_the_status_block` | R3 | `<context_status>` 被读取；missing_sources / completeness 引用可证明；空 knowledge 列表语义 |
| `test_directory_listing_does_not_prove_plugin_usage` | R4（指定名） | 目录存在与列表内 dll 均不能证明插件被使用 |
| `test_directory_listing_does_not_prove_a_file_inside_it` | R4 | 父目录存在不能推出文件存在 |
| `test_directory_listing_does_not_prove_scan_completeness` | R4 | 目录列表不能证明扫描完整 |
| `test_a_listed_file_does_not_prove_the_tool_another_entry_declares` | R4（本次新增） | URP 已送达；引用 URP 命名的列表文件 → inferred；引用 `urp` 标签 → detected |
| `test_a_listing_citation_proves_what_the_listing_shows` | R4 正向 | 正常目录枚举结论仍 detected |
| `test_normal_non_unity_detected_items_stay` | 回归 | 非 Unity 项目的正常 detected 不受影响 |
| `test_inferred_and_unknown_are_never_upgraded` | 只降不升 | — |
| 其余（manifest 路径系列、structured facts、content inference 等） | R1/R2 既有 + 回归 | 见 `git diff` 新增块 |

---

## 4. 测试结果（逐级）

| 级别 | 命令 | 结果 |
| --- | --- | --- |
| 本文件 | `pytest tests/test_project_understanding.py -q` | **104 passed** |
| understanding 范围 | `pytest -q tests -k understanding` | **161 passed**, 673 deselected |
| 全量 | `pytest -q` | **826 passed, 8 skipped** (73.3s) |

（全量基线为 824 passed / 8 skipped：+2 来自本文件新增测试之后的全量计数；`test_understanding_parser_multi_object.py` 属未提交的既有工作，本次未改动。）

---

## 5. 探针结果

### R2 场景（`probe_r2.py`，真实 prompt 往返）

```
A stack delivered:   path -> detected, label -> detected, version -> detected
B whole stack absent: path -> inferred, label -> inferred, version -> inferred   ({} 分支)
C tools trimmed:      path -> inferred, label -> inferred, version -> detected
D empty prompt:       path -> inferred, label -> inferred, version -> detected   (None 回落)
```

### 真实预算裁剪（`probe_budget.py`）

```
A 1 stack:  trimmed includes 'technical_stack:stack tool lists'
            URP citing 'urp' -> inferred; URP citing Packages/manifest.json -> inferred
B 7 stacks: trimmed includes 'technical_stack:technical stack list (capped at 5 entries)'
            URP citing 'urp' -> inferred; URP citing Packages/manifest.json -> inferred
```

### R3 字段探针（`probe_git_scope.py`）

```
real dirty counts  detected  git.modified = 25
real behind        detected  git.behind
invented remote    inferred  git.remote_host = github.com
remote trimmed     detected  git.remote_host            (字段送达，未声明值)
invented branch    inferred  git.branch = main          (实为 dev)
invented dirty     inferred  git.modified = 999
truncated          detected  structure.truncated = true
invented scanned   inferred  structure.directories_scanned = 9999
profile section    inferred  profile.metadata = x
knowledge          inferred  knowledge.architecture      (knowledge 为空)
unknown section    inferred  repo.lfs = true
no dot             detected  git.is_dirty
```

### R4 探针（`probe_r4c.py`）

```
1  plugin     inferred   Amplify Shader Editor plugin (ROOT dirs: Plugins)
1b plugin     inferred   (Assets/Plugins/AmplifyShaderEditor.dll)
2  file       inferred   Assets/Scenes/DrivingDemo.unity
2b real file  detected   Assets/DesktopCombine.unity
2c file list  detected   DesktopCombine.unity in root
3  tech       inferred   Unity ECS (DOTS)
4  scanned    inferred   All root directories were fully scanned
4b read       inferred   scanner read the contents of every root directory
5a layout     detected   standard Unity layout
5b dlls       inferred   standard layout: Assets, Dlls
```

---

## 6. 离线回放：修订前 / 修订后（36 条 claim）

回放：`run_both.py old|new`，对 `REAL_UNITY_HMI_UNDERSTANDING_RETEST_RAW_ANSWER.txt` 中 36 条 claim，在数据库副本（项目 2）上用真实 prompt 评分。

| 规则 | detected | inferred | unknown |
| --- | --- | --- | --- |
| baseline（旧规则，不用 prompt） | 4 | 30 | 2 |
| 修订前（R1/R2 之后） | **11** | 23 | 2 |
| **修订后（本次 R3）** | **11** | 23 | 2 |

**修订前后逐条对比：36 条 claim 的状态完全一致（0 条变化）。** 新增 detected 数量为 0，无需逐条解释；也未为满足数量要求做任何批量降级。

值得记录的两个点：

1. **risks#3**（“No knowledge notes and no README content…” 引用 `knowledge = []` 与 `context_status.missing_sources = [knowledge]`）：在 R3 修订过程中曾一度被误降为 inferred，原因是 `_delivered_context` 未读取 `<context_status>` 块、且 `knowledge = []` 无点写法未被解析。修复后恢复为 detected，与修订前计数一致。
2. **technical_stack_analysis#3**（“URP usage is corroborated by UniversalRenderPipelineGlobalSettings.asset and lighting settings files”）：在引入 `tool_claims` 的第一个版本中曾一度被提升为 detected（→12 条），原因是 `cites_evidence` 尚未引入、列表文件被当作内容证据。引入“证据文件 vs 列表文件”区分后回到 inferred。这正是桌面探针 `test_a_listed_file_does_not_prove_the_tool_another_entry_declares` 所固定的语义。

14 条 detected 明细（与修订前相同）：technical_stack_analysis#1、technical_stack_analysis#6、architecture#1、dependencies#1、project_status#1-#4、risks#1-#3。

---

## 7. 未解决问题与风险

1. **`tool_claims` 的识别范围**：`_TOOL_LABELS` 是固定词表（urp / cinemachine / timeline / textmesh pro / ugui / physics）。不在词表中的第三方工具（如 “Amplify Shader Editor”）不进入 `tool_claims`，仍走原有的 `technologies` / `_uncarried` 路径。已由 `test_directory_listing_does_not_prove_plugin_usage` 覆盖其被拒的路径，但“未来新增工具词”需要同步维护词表。
2. **`unproven_names` 中的 `not _mentions(claim, prose)` 反转判断**较为脆弱：它依赖 `prose`（剥掉使用动词、栈名、已知事实后的文本）里是否还出现该名称。当前所有测试与探针通过，但后续修改 `prose` 的构造方式需同步复核。
3. **`_layout_files_permit` 与 `_files_permit` 职责部分重叠**：前者用于 listing 分支，后者用于文件分支；两者对“目录/文件”的判定口径一致，但若未来放宽其一，需检查另一侧。
4. **`_evidence_files` 的“tools 非空”条件**：这是为了让“裁剪掉工具列表的条目”不再以 evidence 路径佐证工具。若 builder 未来新增“保留 evidence 但裁剪 tools”的其他步骤，语义仍成立；但若出现“tools 为空但 evidence 仍应佐证**内容字段**（如 version）”的场景，需要重新审视——当前 version 事实走 `_delivered_content`，不依赖 `_evidence_files`。
5. **`test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values` 的构造方式**：真实 builder 不会产出空 `technical_stack`，测试通过在同一真实项目 context 的副本上清空栈列表后序列化来构造 `{}` 分支。这是通过真实 reader / context 类型可达的最直接方式，但理论上仍是“构造的 prompt”而非 builder 直接产物——已在测试 docstring 中说明。
6. **回放数据库副本**：`%TEMP%/aidh_accept_cxvy92uk/ai_dev_hub_copy.db` 为既有验收副本，未写生产库。

---

## 8. 停止条件

按要求：代码修改、测试、探针与报告均已完成，**立即停止**。未执行 commit、push、stash、reset、clean；未调用真实 API；未执行阶段三真实 API 验收；未写生产数据库。等待 ChatGPT 只读验收。
