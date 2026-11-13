# P1.5 CitationCheck 阶段二 — R2 定点复审报告（只读）

- 基线：`91017f2`，分支 `feature/p1.3-provider-manager`
- 审查对象：工作区中的阶段二实现（`service.py` / `tests/test_project_understanding.py` / `prompts.py`）
- 本轮性质：**只读审查**。未修改任何代码、测试或配置；未创建 commit、未 push；未 stash/reset/clean；
  未调用真实 API；未写生产数据库；未修改 Unity 工程；未修改 Scanner/Adapter/ContextBuilder；
  untracked 文件全部保留；`parser.py` 未触碰。
- 复审后工作区状态：`git diff --stat` 与审查开始时一致（4 个已修改文件），
  `pytest tests/test_project_understanding.py tests/test_understanding_parser_multi_object.py -q` → **136 passed**。
- 所有探针脚本位于仓库之外的临时目录（`%TEMP%/r2review/`），仅导入 `app` 包、只读打开数据库副本。

---

## 一、R1：detected 4→11 的逐条解释

### 1. 复现方法（说明“同输入”是否成立）

- 数据：真实验收数据库副本 `%TEMP%/aidh_accept_cxvy92uk/ai_dev_hub_copy.db`（只读复制后再读），
  `ProjectContextReader.read(2)` 用**同一份存储数据**重建上下文。
- 回答：`docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RAW_ANSWER.txt`
  （SHA1 `13af52951d4ba2d12cfb7e8bbadfc94949d28e1f`）。
- 旧规则：从 `91017f2` 提取的 `service.py`/`prompts.py`/`parser.py`，以绝对导入改写后作为独立模块加载。
- 新规则：工作区代码。
- 同一份 36 条 claim（同一解析结果）分别交给两套规则评分；旧规则未传 prompt（基线签名不接受 prompt），
  新规则传入 `build_prompt` 重建的 prompt。

**结论：输入相同、解析结果相同。** 变化来自规则本身。处理阶段相同（都在 `_assemble` 的
`CitationCheck._settle` 处评分）；差异在于阶段二新增了“prompt 回溯”（`_delivered_stack_entries`）、
字段 section 识别、目录列表识别三类“结构化事实匹配能力”。

### 2. 36 条 claim 逐条表

状态列：`改前`＝`91017f2` 扁平规则；`改后`＝工作区规则。改动行加粗。

| # | claim_id | 类别 | 模型自评 | 改前 | 改后 | basis（摘） | 判定依据 / 未变原因 |
|---|---|---|---|---|---|---|---|
| 1 | technical_stack_analysis#1 | stack | detected | detected | detected | Assets, Packages/manifest.json, ProjectSettings, ProjectVersion.txt | 版本/语言/包管理器为结构化事实（`_structured`/`_content`）。旧规则恰好也命中扁平名。 |
| 2 | technical_stack_analysis#2 | stack | detected | **detected** | **inferred** | 同上 | 文本点名 URP/Cinemachine/Timeline…，basis 只有路径。旧规则中 `Assets` 等少数路径字符串在扁平集合里，误通过；新规则中 `named_facts` 非空且引用为文件 → 文件门 `_uncarried` + `named_stored ⊆ proven_names` 不成立 → 降级。 |
| 3 | technical_stack_analysis#3 | stack | detected | **detected** | **inferred** | Assets/UniversalRenderPipelineGlobalSettings.asset 等 | 旧规则：文件路径在扁平集合中即通过。新规则：claim 点名 URP 但该路径不是 `urp` 标签，`named_stored ⊆ proven_names` 不成立 → 降级。**（阶段二报告曾把此条列为“本次降级造成的回归”，经复核实为“旧规则已在降级”，见第五节勘误）** |
| 4 | technical_stack_analysis#4 | stack | inferred | inferred | inferred | 扩展名计数、AmplifyShaderEditor.csproj | 模型自评 inferred，规则只降不升。 |
| 5 | technical_stack_analysis#5 | stack | inferred | inferred | inferred | extension_counts… | 同上。 |
| 6 | technical_stack_analysis#6 | stack | detected | **inferred** | **detected** | structure.manifest_files = [] | 旧规则扁平集合没有此字符串 → 误降。新规则命中 `_FIELD_SECTIONS`（`structure.` 且 delivered 非空）→ 保持 detected。 |
| 7 | architecture#1 | architecture | detected | **inferred** | **detected** | ROOT dirs: Assets, Packages, ProjectSettings, UserSettings / DFHMI03.sln / Assembly-CSharp.csproj | 旧规则扁平集合无 `ROOT dirs: …` 合成串 → 误降。新规则经 `_listing_cited`（每个目录都在 `_tree_dirs` 中，且无未携带技术词）→ detected。 |
| 8 | architecture#2 | architecture | inferred | inferred | inferred | Assets/AIRIn, Assets/AIROut | 模型自评 inferred。 |
| 9 | architecture#3 | architecture | inferred | inferred | inferred | Assets/Scenes 等 | 同上。 |
| 10 | architecture#4 | architecture | inferred | inferred | inferred | Assets/CollectedRes 等 | 同上。 |
| 11 | architecture#5 | architecture | inferred | inferred | inferred | Assets/Editor, Assets/Plugins, AmplifyShaderEditor.csproj | 同上。 |
| 12 | architecture#6 | architecture | unknown | unknown | unknown | structure provides counts… | unknown 永不改。 |
| 13 | dependencies#1 | dependencies | detected | detected | detected | ProjectVersion.txt, Packages/manifest.json | 文本只点名版本/包管理器（结构化事实）且均已 delivered。 |
| 14 | dependencies#2 | dependencies | detected | **detected** | **inferred** | Packages/manifest.json, ProjectVersion.txt | **Stage-3 越级条目**：文本点名 Cinemachine/Timeline/TextMesh Pro/uGUI/Physics/URP，basis 只有路径。旧规则因路径在扁平集合中通过；新规则 `_uncarried(technologies)` 为真 → 降级。 |
| 15 | dependencies#3 | dependencies | inferred | inferred | inferred | AmplifyShaderEditor.csproj 等 | 模型自评 inferred。 |
| 16 | dependencies#4 | dependencies | unknown | unknown | unknown | structure.manifest_files = [] | unknown 永不改。 |
| 17 | project_status#1 | project_status | detected | **inferred** | **detected** | git.branch = dev, git.upstream = origin/dev, git.remote_host = codeup.aliyun.com | 旧规则无 `git.*` 字段 → 误降；新规则 `_FIELD_SECTIONS` 命中。 |
| 18 | project_status#2 | project_status | detected | **inferred** | **detected** | git.commit_hash, git.captured_at | 同上。 |
| 19 | project_status#3 | project_status | detected | **inferred** | **detected** | git.is_dirty = true, git.modified = 25, git.untracked = 14 | 同上。 |
| 20 | project_status#4 | project_status | detected | **inferred** | **detected** | git.behind = 2, git.ahead = 0, git.is_detached = false | 同上。 |
| 21 | project_status#5 | project_status | inferred | inferred | inferred | git snapshot semantics | 模型自评 inferred。 |
| 22 | risks#1 | risks | detected | **inferred** | **detected** | git.modified = 25, git.untracked = 14, git.behind = 2 | 字段 section，见第三节 R3 的限定说明。 |
| 23 | risks#2 | risks | detected | **inferred** | **detected** | structure.truncated = true, structure.budget_hit = bytes | 同上。 |
| 24 | risks#3 | risks | detected | **inferred** | **detected** | knowledge = [], context_status.missing_sources = [knowledge], README.md size 11 bytes | 同上；注意第二条是 `context_status.` 字段、第三条文本不是 `knowledge.` 前缀。 |
| 25 | risks#4 | risks | inferred | inferred | inferred | extension_bytes .png = … | 模型自评 inferred。 |
| 26 | risks#5 | risks | inferred | inferred | inferred | extension_counts .cs = 3 … | 同上。 |
| 27 | recommendations#1 | recommendations | inferred | inferred | inferred | git.modified = 25 … | 模型自评 inferred。 |
| 28 | recommendations#2 | recommendations | inferred | inferred | inferred | README.md size 11 bytes, knowledge = [] | 同上。 |
| 29 | recommendations#3 | recommendations | inferred | inferred | inferred | extension_bytes … | 同上。 |
| 30 | recommendations#4 | recommendations | inferred | inferred | inferred | structure.truncated = true … | 同上。 |
| 31 | recommendations#5 | recommendations | inferred | inferred | inferred | knowledge = [], context_status.missing_sources… | 同上。 |
| 32 | core_modules#1 | module | inferred | inferred | inferred | Assets/AIRIn 等 | 模块 roles 永为 inferred。 |
| 33 | core_modules#2 | module | inferred | inferred | inferred | Assets/AIROut 等 | 同上。 |
| 34 | core_modules#3 | module | inferred | inferred | inferred | Assets/CollectedRes 等 | 同上。 |
| 35 | core_modules#4 | module | inferred | inferred | inferred | Assets/Scenes 等 | 同上。 |
| 36 | core_modules#5 | module | inferred | inferred | inferred | Assets/Script 等 | 同上。 |

合计：改前 4 / 30 / 2；改后 11 / 23 / 2（detected / inferred / unknown）。
与基线相比共 11 条状态变化：**2 条降级**（#2、#14）＋ **9 条恢复**（#6、#7、#17–#20、#22–#24），净 +7。
模型自评本身为 detected 的共 14 条，其中 3 条被新规则降为 inferred（#2、#3、#14）、11 条保留；
其中 #3 在旧规则下已是 inferred。

### 3. 新增 detected 的具体条目与原因

9 条恢复均为“模型自评 detected、旧规则误降”，原因分三类：

1. **字段事实**（#6、#17–#20、#22–#24，共 9 条次中的 8 条）：回答把事实写成 `section.field = value`。
   旧规则只做“basis 字符串是否在扁平集合中”，而扁平集合只存原值（如 `25`、`true`、`dev`），
   不含 `git.modified = 25` 这类合成串，因此全部误降。新规则用 `fact.partition(".")` 识别
   `_FIELD_SECTIONS = {git, structure, knowledge, context_status, profile}`，并要求 prompt 已交付正文
   （`delivered` 非空）。
2. **目录列表事实**（#7）：回答以 `ROOT dirs: …` 引用扫描摘要的目录树；旧规则无此格式。
3. **列表事实与文件事实的区分**（#6 同时涉及）：`structure.manifest_files = []` 是字段，不是文件。

### 4. 是否存在 inferred→detected / unknown→detected

**不存在。** 36 条中模型自评 inferred 20 条、unknown 2 条，改后仍为 inferred 20 条、unknown 2 条
（只有 detected→inferred 的方向）。`_settle` 的结构保证这一点：

```python
if evidence == EVIDENCE_DETECTED and not self._detected_cited(raw):
    return EVIDENCE_INFERRED      # 唯一的改写方向
```

因此“只降不升”原则**未被违反**。但请注意：`_detected_cited` 的判定本身是否可靠是另一回事，
R2/R3/R4 的各条发现都可以让**模型自评 detected** 的条目错误地保留 detected，见下。

### 5. 对阶段二报告的一处勘误

阶段二报告第五节把 “URP usage is corroborated by …”（#3）列为“本次降级”的条目之一。
复核显示：该条在 `91017f2` 下**已经**被降级（旧规则其实在降），新规则只是继续保持降级。
阶段二报告同时写“降为 inferred 的条目”共 3 条，这也是不准确的——真实降级只有 2 条
（#2、#14），准确说法是“在基线 4 条 detected 之外，剩下 30 条 inferred 中……”
更精确的表述是：“baseline 下 4 条 detected，其中 #2、#14 为误升、本次按证据语义降级；
同时恢复了 9 条被旧规则误降的条目”。

### 6. 回放保真度说明（重要）

本次回放使用的数据库副本是 **17:05 早些时候的验收运行**的副本，不是 18:43 retest 运行：
- `git.captured_at` 存的是 `2026-11-10T09:06:26.042170`，回答里写的是 `2026-11-10T10:43:28`
  （`project_status#2` 的 basis 是 `git.captured_at` 字段、不带值，所以这条不影响检测结论）；
- 扫描摘要 `elapsed_seconds` 等运行字段同属该次运行。
其余与 retest 报告一致：branch `dev`、commit `661d149c…`、dirty（25 modified/14 untracked）、
behind 2、tools 七项（含 urp）、`manifest_files: []`、`truncated: true`、`budget_hit: bytes`、
`directories_scanned: 23`、`files_scanned: 431`。所以本节计数只做“规则对比”，不应作为
报警点。**下一次阶段三真实验收应在同一数据库状态上完成读取与回放。**

---

## 二、R2：整个 `technical_stack` 被预算裁掉的情形

### 1. 代码路径

**(a) 生产路径：构建器能否把整个 section 删掉？** 不能。`app/projects/context_builder.py`：

```python
_TRIM_PRIORITY = (("metadata", 0), ("git", 1), ("structure", 2), ("technical_stack", 3))
_MAX_STACKS_WHEN_TRIMMED = 5

def _pending_stacks(context):
    steps = []
    if len(stacks) > _MAX_STACKS_WHEN_TRIMMED:
        steps.append(_STEP_STACK_CAP)      # technical_stack[:5]
    if any(stack.evidence for stack in stacks): steps.append(_STEP_EVIDENCE)  # evidence = ()
    if any(stack.tools for stack in stacks):    steps.append(_STEP_TOOLS)     # tools = ()
    return steps
```

构建器对技术栈只会做三件事：截到前 5 项、清空 evidence、清空 tools。**它永远不会把
`technical_stack` 变成空列表**，所以生产路径下 `<project_context>` 里总能解析出至少一个
栈条目；`context` 对象里也永远有同一批栈（截断后的前 5 项）。

**(b) 服务路径：`CitationCheck.__init__`**（`service.py:249–275`）：

```python
delivered = _delivered_stack_entries(prompt)
for index, stack in enumerate(context.technical_stack):
    entry = delivered.get(index)
    if entry is None:
        # Not in the prompt (or no prompt given): keep the stored facts —
        # trimming only removes data, it never adds any.
        values = {"name": stack.name, "tools": stack.tools}
        values.update({key: getattr(stack, key, None) for key in self._CONTENT_KEYS})
    else:
        values = {key: entry.get(key) for key in ("name", "tools") + self._CONTENT_KEYS}
```

**关键问题**：`_delivered_stack_entries(prompt)` 在四类情形下都返回 `{}`：

| 情形 | 返回 | `__init__` 行为 |
|---|---|---|
| `<project_context>` 标签缺失 | `{}` | 回退存储值 |
| JSON 解析失败 | `{}` | 回退存储值 |
| JSON 中 `technical_stack` 不是 list | `{}` | 回退存储值 |
| **prompt 本身可解析，但上下文里没有技术栈**（例如 `technical_stack: []`） | `{}` | **回退存储值——错误** |

也就是说，**“prompt 读不到”** 和 **“prompt 里确实没有技术栈”** 两种情形没有被区分，
两者都触发回退。

**(c) `context.technical_stack` 与 prompt 的不对称**：生产路径中 `CitationCheck` 拿到的
`context` 是**已裁剪后的同一个对象**（`read.context`：见 `service.py:136–151`，`build_prompt`
用的是 `read.context.to_json()`，`CitationCheck(context=read.context)`）。因此生产路径中
`context.technical_stack` 与 prompt 里的 `technical_stack` **一致**（至多经过同一份裁剪）。
**只有当 prompt 和 context 不一致时回退才会“补回”数据**——目前的调用路径中不存在这种不一致
（见下面的探针 B 说明），所以回退在生产路径里是**潜在缺陷**，而不是现行缺陷。

### 2. 只读探针结果（`%TEMP%/r2review/probe_r2.py`，真实副本 2 号项目，7 个工具含 urp）

| 场景 | prompt 中的栈 | `_delivered_tools` | claim：URP 引用 `Packages/manifest.json` | claim：URP 引用 `urp` | claim：版本引用 `2022.3.55f1c1` |
|---|---|---|---|---|---|
| A 控制组：栈已交付 | 有 | 7 个工具 | detected | detected | detected |
| B 整个栈不在 prompt | **无**（`entries = {}`） | **7 个存储工具被回填** | **detected（错误）** | **detected（错误）** | detected |
| C 只裁剪 tools、条目仍存在 | 有，`tools: []` | `[]` | inferred（正确） | **detected（错误，见 3.c）** | detected |
| D 空 prompt（文档化回退） | — | 7 个 | detected | detected | detected |

探针 A（真实预算裁剪，`size-800`）：裁剪步骤依次为 metadata → structure → 证据路径 → tools，
`entries = [0]`、`urp` 不再出现在 prompt 中，`delivered_tools = []`，URP 引用路径/标签均 inferred ——
与 `test_budget_trimmed_tools_cannot_be_proven_by_the_manifest_path` 一致。

**真实裁剪中“条目被删掉”是否可能？** 构建器有差分式上限（逐项 `_pending_steps` + 固定 5 项上限），
且 `_MAX_STACKS_WHEN_TRIMMED = 5`；探针 B（7 个栈）按真实裁剪跑到 break 也**只裁到上限 5 项**
（`technical_stack:technical stack list (capped at 5 entries)`），裁剪后 context 与 prompt 都只剩 5 个栈，
**两者仍一致**，URP 引用 path/标签均正确为 inferred。把项目统一到测试可注入的小上限
（`CB._MAX_STACKS_WHEN_TRIMMED = 1`，`CB._TRIM_PRIORITY` 让技术栈先裁）后模拟“URP 条目被截掉”：
**context 与 prompt 同时请求截断**，URP claim 仍为 inferred —— 回退仍未触发。
这支持上面的结论：**在当前生产路径下，回退是一个潜在缺陷（prompt/context 格式漂移、
prompt 被改写、空 prompt、构造非对称上下文等），而不是现行路径的 bug。**

### 3. 四个问题逐项回答

| 问题 | 结论 |
|---|---|
| (1) 存储的 tools 是否会重新进入 delivered？ | **会**，只要 prompt 没有任何技术栈（或无法解析）。场景 B/D 中 `delivered_tools` 被完整回填。生产路径（A/真实裁剪）中不会。 |
| (2) CitationCheck 是否会把它们标为 detected？ | **会**：`_delivered_tools` 回填后，`_names(fact, self._delivered_tools)` 命中，URP 引用 `urp`/路径的条目直接 detected。 |
| (3) manifest 路径是否“间接证明”被裁掉的工具？ | **是**，但只经过回退：`Packages/manifest.json` 本身只是文件事实；一旦工具被回填，`named_stored ⊆ proven_names` 成立 → 文件门通过。没有回退时，路径**不能**证明（场景 A/C 正确为 inferred）。 |
| (4) “整条缺失”与“只裁 tools 字段”是否被区分？ | **只裁 tools**：条目仍在、`entry.get("tools")` 为空 → `delivered_tools = []` → 正确降级（场景 C 路径）。**整条缺失**：`entry is None` → 回退存储值 → **未区分**。两者编码在同一个分支里，只有“条目在不在”能区分；而“prompt 无法解析”与“prompt 里本来就没有技术栈”被混为一谈。 |

### 4. 额外发现：named_facts 分支绕过“交付检查”（**现行路径可触发**）

场景 C（只裁 tools，构建器 `_STEP_TOOLS` 的真实形状）中，URP claim 引用标签 `urp` 仍为
**detected**。原因在 `_detected_cited`（`service.py:433–446`）：

```python
if named_facts:
    if _names(fact, self._structured):  return True
    if _names(fact, named_facts) or _names(fact, named_stored):  return True   # ← 无 delivered 检查
    if not _names(fact, self._files):   return False
```

claim 点名 `urp`，基准确引 `urp`，`named_stored` 包含 `urp` → 直接 `return True`，
**不检查该标签是否被 prompt 交付**。`urp`（2 字符）不会被 `_strip_stack_names`（≥5 字符）去掉，
所以 `named_facts` 非空，分支进入。

这与 `test_trimmed_tool_lists_are_not_proven_by_a_cited_label` 的意图**直接冲突**：那个测试之所以通过，
只是因为它的 fixture 存的是 `tools=()`（`urp` 根本不在 `named_stored` 中），而不是因为实现了
“标签被裁后不得引用”的规则。把测试的真实形状换成 `tools=("urp",)` + `_STEP_TOOLS` 裁剪即可暴露。

`_STEP_TOOLS` 是构建器的**真实运行步骤**（`context_builder.py:708–709, 745–747`），
所以该缺陷是**生产可达的**，只需预算足够低就会触发。

### 5. 修复建议（仅提议，本轮不实施）

**修复 1——区分“读不到 prompt”与“prompt 没有技术栈”**（`service.py`，仅此一文件）：

```python
def _delivered_stack_entries(prompt):   # 保持签名
    ...
    # 返回 None 表示“prompt 读不到 / 无 prompt”
    # 返回 {}  表示“prompt 可读，且其中 technical_stack 为空”
```
调用处：

```python
delivered = _delivered_stack_entries(prompt)
if delivered is None:          # 回退只允许在“无从得知”时发生
    values = stored facts ...
else:
    entry = delivered.get(index)
    values = ({key: entry.get(key) for ...} if entry is not None
              else {"name": stack.name, "tools": [], "framework": None, ...})
```
“条目缺失”时 **name 用存储值（结构化标签不是工具内容），tools 与内容字段一律为空**。
这样回退只用于读不到 prompt 的情形，且不会重新引入被裁掉的工具。

**修复 2——named_facts 分支必须有交付检查**：

```python
if _names(fact, self._structured):                              return True
if (_names(fact, named_facts) or _names(fact, named_stored)) \
        and named_stored <= proven_names | set(_labels_of(self._structured)):
    return True
```
即：引用的标签是**内容事实**（工具标签），就必须像文件门/tail 一样满足“已被 prompt 交付”。
结构化事实（framework/language/version/package_manager）的引用保持现在的直接通过。

**建议的测试（本轮不写）**：

1. `test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values`
   —— 任务指定名称。用真实预算把技术栈裁到至少“URP 条目不在 prompt 中”，断言
   `_delivered_stack_entries(prompt)` 不含该条目，且 URP 引用 `urp` / `Packages/manifest.json`
   均为 inferred；若暂不修改构建器，新测试将**失败**（回退会回填）。
2. `test_trimmed_tool_lists_are_not_proven_by_a_cited_label`
   —— 收紧为“存储里有 urp、prompt 中 tools 被裁”：`_seed(..., stacks=[_unity_stack()])`，
   构造 `technical_stack[0].tools = ()` 的 prompt（模拟 `_STEP_TOOLS` 后），断言引用 `urp` 为 inferred。
   现测试用的是 `_unity_stack(tools=())`，未覆盖该分支。
3. `test_manifest_path_alone_does_not_prove_a_claim_citing_an_undelivered_label`
   —— 覆盖 named_facts 的交付检查（修复 2）。

> **R2 结论**：在**现行生产路径**下，构建器不会删掉整个技术栈，且 context 与 prompt 始终一致，
> 因此“整栈缺失回退”目前是**潜在缺陷**（设计上不安全，需要关闭）；而“引用标签绕过交付检查”
> 是**现行缺陷**（`_STEP_TOOLS` 可触发，与场景 8 的意图相冲突）。阶段二“预算裁剪后标签不得证明”
> 的要求**尚未完全满足**。

---

## 三、R3：Stage-3 三条 risks 的语义分析

### 1. 三条 claim 的完整内容与引用字段

**risks#1** — ”The working tree has 25 modified and 14 untracked files, so uncommitted work could
be lost or conflict with the 2 upstream commits.”
basis：`git.modified = 25`、`git.untracked = 14`、`git.behind = 2`。
字段原值：`modified: 25`、`untracked: 14`、`behind: 2`（三项均在 prompt 中逐字出现）。

**risks#2** — ”The scanner was truncated (budget_hit: bytes, truncated: true), so the structure
summary under-represents the project and any analysis based on it may be incomplete.”
basis：`structure.truncated = true`、`structure.budget_hit = bytes`。原值：`"truncated": true`、
`"budget_hit": "bytes"`。

**risks#3** — ”No knowledge notes and no README content are available, so project intent,
conventions and known issues are undocumented in the context.”
basis：`knowledge = []`、`context_status.missing_sources = [knowledge]`、`README.md size 11 bytes`。
原值：上下文中 `"knowledge": []`；context_status 中 `"missing_sources": ["knowledge"]`；
`README.md` 出现在扫描摘要 `ROOT.files` 列表（**没有**任何大小字段，`"size": 11` 不在 prompt 中）。

### 2. 逐条判定：直接事实 vs 推导

| 条目 | 直接事实（可被 detected） | 推导部分 | 当前 detected 是否合理 |
|---|---|---|---|
| #1 | 25 modified、14 untracked、2 behind —— 均属实 | “uncommitted work could be lost or conflict with the 2 upstream commits”是**风险推断** | **偏低但可接受**。“有未提交改动 + 落后 2 个提交”是 Git 事实；“可能丢失/冲突”是风险解读。字段本身真实存在，前半句可 detected；但结论中的“风险”不是 Git 能直接陈述的事实。 |
| #2 | `truncated: true`、`budget_hit: bytes` —— 均属实 | “structure summary under-represents … analysis may be incomplete”是从截断事实推出的后果 | **合理**。截断是扫描器自己写在结构事实里的状态字段，风险文字描述的正是该字段的语义；属于直接事实支撑的结论。 |
| #3 | `knowledge: []`、`missing_sources: [knowledge]` —— 属实 | “README.md size 11 bytes”**无法从上下文核对**（只有文件名，没有大小）；“intent/conventions/known issues are undocumented”是解读 | **需修正**。前两个字段可 detected；“size 11 bytes”是一个**未经任何上下文字段支撑的细节**，字段 section 规则也检查不到 `README.md size 11 bytes` 的真实性（它没有 `section.` 前缀，也不在 `_files` 中）。模型是从别处（或推断）得到“11 bytes”的。 |

### 3. 关于 `git.is_dirty = true` 的范围限定（任务特别提出）

当前实现（字段 section 规则）对 `git.<任意字段>` 一视同仁，**只看 section 前缀是否存在、
prompt 是否 delivered，不核对值，也不核对字段是否真实存在**。只读探针
（`probe_git_scope.py`，真实上下文）的结果：

| 构造 claim | basis | 结果 |
|---|---|---|
| 真实 “25 modified” | `git.modified = 25` | detected（正确） |
| 真实 “2 behind” | `git.behind` | detected（合理，“省略值”的引用） |
| **“The project is hosted on github.com”** | `git.remote_host = github.com` | **detected（错误）** |
| **“The repository is on branch main”** | `git.branch = main` | **detected（错误；真实为 dev）** |
| **“The working tree has 999 modified files”** | `git.modified = 999` | **detected（错误；真实为 25）** |
| **“The scanner read 9999 directories”** | `structure.directories_scanned = 9999` | **detected（错误）** |
| **“The profile has a metadata block”** | `profile.metadata = x` | **detected（错误）** |
| **“The knowledge base holds the architecture notes”** | `knowledge.architecture` | **detected（错误；knowledge 为空）** |
| 未知 section | `repo.lfs = true` | inferred（正确） |
| 不含点号的 section | `git.is_dirty` | detected（正确） |

**结论**：`_FIELD_SECTIONS` 规则只能证明“这个字段很可能存在于上下文”，**不能证明“值正确、
字段真实存在”**。`git.is_dirty = true` 只是这种问题的**一个合法实例**（真实存在、值正确）；
但它同样会放过编造的值、编造的字段（如 `git.remote_host = github.com`）、以及 `profile.`/
`knowledge.` 这类在 context JSON 中**没有对应键**的 section。

- `git.is_dirty = true` 本身只直接证明“工作区有未提交改动”，**不能直接证明“代码丢失风险存在”**
  —— 该风险是推断（并且 #1 的表述比 `is_dirty` 更丰富：还引用了 modified/untracked/behind）。
- 建议的修复方向：把字段 section 规则收紧为“**cited value 必须出现在 prompt 中（或字段在 JSON 中
  真实存在且值可核对）**”。
  实现上可基于 prompt 中实际序列化的上下文做“`section.field` → 值”的扫描
  （无需修改 ContextBuilder），例如用 `json.loads(context_json)` 后按 section 取值、再核对
  `= value` 是否与之一致；“省略值”的引用仍可接受（值存在即可）。
  该修复**只影响** `service.py`，且现有 `test_git_and_structure_facts_support_their_own_claims` 的
  正例（`git.modified = 25`、`structure.truncated = true`）仍会通过；未知 section 反例仍通过。
  需要新增反例测试：`git.branch = main`、`git.remote_host = github.com`、`knowledge.architecture`。

---

## 四、R4：目录清单证据边界

### 1. `ROOT dirs` 匹配逻辑（`service.py` 中的 `_tree_dirs` / `_listing_cited`）

```python
def _listing_cited(fact, listings, named, technologies, known):
    if ":" not in fact:                      return False
    named_dirs = [p.strip() for p in fact.split(":", 1)[1].split(",") if p.strip()]
    if not named_dirs:                       return False
    listed = {e for l in listings for e in l}      # 所有 listing 的 "dirs" 合并
    if not all(d in listed for d in named_dirs):  return False
    if _uncarried(technologies, known):     return False
    return all(any(_mentions(name, directory) for directory in named_dirs)
               for name in named)
```

- `_tree_dirs` 只收集每个目录条目的 **`dirs` 列表**，**完全忽略 `files` 列表**。
- `named` 是 claim 文本中点名的“内容词”（`_KNOWN_CONTENT_WORDS`、存储的标签、声明词），
  且**经过路径段剥离**（`Assets`、`Scenes`、`manifest` 等都会被移除）。
- 对“插件名/文件名”类内容——只要不在 `_KNOWN_CONTENT_WORDS` 里、也不是存储工具标签——
  `named = []`，最后一个 `all(...)` **空集为真**，直接通过。

### 2. 只读探针（`probe_r4.py` / `probe_r4b.py`，真实上下文，prompt 为真实 prompt）

| # | Claim | basis | 结果 | 是否越过边界 |
|---|---|---|---|---|
| 1 | “The project uses the Amplify Shader Editor plugin.” | `ROOT dirs: Assets` | **detected** | **是**（插件名不在词表，`named=[]`，`listing_cited=True`） |
| 1b | 同上 | `ROOT dirs: Plugins` | **detected** | **是** |
| 2 | “Assets/Scenes/DrivingDemo.unity is the main scene.” | `ROOT dirs: Assets` | **detected** | **是**（该文件既不在 `files` 也不存在，但 `Scenes` 在 `Assets` 的 dirs 中；`named=[]`） |
| 3 | “The project uses Unity ECS (DOTS).” | `ROOT dirs: Assets` | **detected** | **是**（ECS/DOTS 不在词表） |
| 3b | “The project uses DOTS.” | `ROOT dirs: Assets` | **detected** | **是** |
| 3c | “The project uses DOTS.” | `Assets/Scenes`（文件事实） | inferred | 正确（非列表分支） |
| 4 | “All root directories were fully scanned.” | `ROOT dirs: Assets, Packages` | **detected** | **是**（清单只说明“这些目录存在”，不说明“完全扫描”） |
| 4b | “The scanner read the contents of every root directory.” | 同上 | **detected** | **是** |
| 5a | 真实 architecture#1 | 真实 basis | detected | 正确（列举式结论） |
| 5b | “The project has a standard layout: Assets, Dlls.” | `ROOT dirs: Assets, Dlls` | inferred | 正确（Dlls 不在清单） |
| 5c | “The project uses ECS: ROOT dirs: Assets.” | `ROOT dirs: Assets` | **detected** | **是** |

### 3. 四个边界问题的回答

| 问题 | 能否被错误支撑 | 说明 |
|---|---|---|
| (a) 某目录下存在某具体文件 | **能**（探针 2） | `_tree_dirs` 丢弃 `files`；文件名又被路径段剥离，`named=[]` → 通过。 |
| (b) 某目录使用了某技术 | **能**（探针 3/3b，前提是该技术不在 `_KNOWN_CONTENT_WORDS`） | 词表内的技术（urp、react…）会进入 `technologies`/`named`，从而正确拦截；词表外的（DOTS、ECS、Amplify Shader Editor）漏过。 |
| (c) 目录已被完整扫描 | **能**（探针 4/4b） | 目录清单本身不含“扫描完整度”语义；即使 `truncated: true` 输入也没有随之拦截。 |
| (d) 目录下存在某插件/框架 | **能**（探针 1/1b） | 插件名不在词表中即为 `named=[]`。 |

### 4. 反例测试设计（仅提议，本轮不写）

`test_directory_listing_does_not_prove_plugin_usage`：

```python
summary = _summary()
summary["directory_tree"] = {
    "ROOT": {"dirs": ["Assets", "Packages"], "files": ["README.md"]},
    "Assets": {"dirs": ["Scenes", "Plugins"], "files": []}}
_seed(context_service, project.id, stacks=[_unity_stack(tools=())],
      structure=summary)
provider.reply["text"] = _json(architecture=[
    _item("The project uses the Amplify Shader Editor plugin.",
          EVIDENCE_DETECTED, ["ROOT dirs: Assets"]),
    _item("Assets/Scenes/DrivingDemo.unity is the main scene.",
          EVIDENCE_DETECTED, ["ROOT dirs: Assets"]),
    _item("The project follows a standard Unity layout: Assets, Packages.",
          EVIDENCE_DETECTED, ["ROOT dirs: Assets, Packages"]),
])
assert 前两条 == EVIDENCE_INFERRED, 第三条 == EVIDENCE_DETECTED
```

另有建议（同文件）：
- `test_directory_listing_does_not_prove_a_file_inside_it`（探针 2）
- `test_directory_listing_does_not_prove_scan_completeness`（探针 4）

修复方向：`_listing_cited` 需同时满足
1. `named` 非空（或在 claim 中未被剥离的内容词必须全部出现在**列表名**中）；
2. 目录名匹配时必须来自 `dirs`；
3. 若 claim 点名的对象既不在 `dirs` 也不在 `files` 中，即使它是“目录的子目录”也不得通过；
4. 对 `files` 的引用需要 `files` 实际包含该名字（`_tree_dirs` 需同时采集 `files`）；
5. claim 中如出现“fully scanned/contents”等完整性语义，不应由列表清单证明（可由 `structure` 字段证）。

> **R4 结论**：目录清单规则**超出了证据边界**。它只支持“列举了哪些目录”这类结论；
> 对“目录内容存在什么”“使用了什么技术/插件”“被完整扫描”均不能证明。
> 现行实现中 `named == []` 的空集通过是最主要原因，其次是 `_tree_dirs` 丢弃了 `files`。

---

## 五、最小修订建议与建议文件清单

所有修订均**只涉及 `app/projects/understanding/service.py` 与 `tests/test_project_understanding.py`**；
不需要修改 `context_builder.py`，不需要修改 `prompts.py`，不需要改动 `parser.py`。

| # | 修订 | 位置 | 对应发现 |
|---|---|---|---|
| 1 | `_delivered_stack_entries` 返回 `None`（读不到 prompt）与 `{}`（prompt 可读但无栈）分开；条目缺失时 `tools=()`、内容字段为空，name 保留存储值 | `service.py` `_delivered_stack_entries` + `__init__` | R2 (1)(2)(4) |
| 2 | named_facts 分支：引用内容标签时必须满足“已交付”（`named_stored ⊆ proven_names` 或标签属于结构化事实） | `service.py` `_detected_cited` | R2 §4 |
| 3 | 字段 section 规则收紧：`section.field` 的**值**必须在 prompt 中可核对（或字段在 context JSON 中真实存在）；`profile.`/`knowledge.` 需改为真实存在的字段才算 | `service.py` `_detected_cited` 字段分支 | R3 §3 |
| 4 | 列表规则收紧：`_tree_dirs` 同时采集 `files`；`_listing_cited` 要求 `named` 非空且内容词出现在列表名/files 中；完整性语义不由列表证明 | `service.py` `_tree_dirs` / `_listing_cited` | R4 |
| 5 | 收紧/新增测试：`test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values`（R2，任务指定名称）、`test_trimmed_tool_lists_are_not_proven_by_a_cited_label` 收紧为“存储有 urp、prompt 中 tools 被裁”、`test_directory_listing_does_not_prove_plugin_usage`、`test_git_field_values_must_match` | `tests/test_project_understanding.py` | R2/R3/R4 |

修订后**必须回归**：阶段二 15 个场景测试 + 本报告提出的 4 个新测试；
离线回放应从 11/23/2 **不变或下降**（不允许任何条目因修复而上升）；
`parser.py` 不改动，`test_understanding_parser_multi_object.py` 不受影响。

---

## 六、阶段二正式验收建议

**不建议在本次修订前做正式验收。**

理由：
1. **R2 的 named_facts 绕过**是现行路径可达的缺陷（`_STEP_TOOLS` 是构建器真实运行步骤），
   与场景 8 的验收意图直接冲突；现有 `test_trimmed_tool_lists_are_not_proven_by_a_cited_label`
   只是“碰巧通过”（fixture 存的是空 tools），并未覆盖该语义。
2. **R2 的回退**是潜在缺陷：构建器不会删整个栈、context 与 prompt 始终一致，所以当前不触发；
   但它把“读不到 prompt”与“prompt 无栈”混为一谈，一旦 prompt 格式变化或调用方传入不一致的
   context/prompt，就会把被裁掉的工具重新“证明”出来。设计上必须关闭。
3. **R3 的字段 section 规则**放过编造的值与 `profile.`/`knowledge.` 这类无对应键的 section；
   `git.is_dirty = true` 值正确所以不暴露，但 `git.branch = main`、`git.remote_host = github.com`
   都已经是 detected。
4. **R4 的列表规则**允许用 `ROOT dirs` 证明插件、文件、技术、完整扫描 —— 全部超出边界，
   与“文件事实只能证明文件存在”的原则不一致。

阶段二其余部分（只降不升、结构化事实、manifest 路径与内容区分、Git 建议守卫、PROMPT 1.2）
在 R1 中均得到验证，行为正确。

## 七、阶段三（真实 API 验收）条件

**不满足，需在 R2/R3/R4 修订完成并重新验收后执行。** 具体门槛：

1. §五 的修订 1–5 完成，阶段二 15 个场景 + 新增测试全部通过（至少 136 + 新增）；
2. `test_budget_trimmed_entire_stack_cannot_be_proven_by_stored_values` 通过；
3. 阶段三真实运行使用**同一个数据库状态**完成读取与回放（本次 R1 回放副本是 17:05 运行的，
   不是 18:43 的 retest 运行，需在阶段三修正）；
4. 阶段三结果与离线回放的一致性检查（detected 计数不升于离线回放）。

---

## 八、停止点

本报告完成，立即停止。未修复任何问题、未提交代码、未执行阶段三。
等待下一轮评审。
