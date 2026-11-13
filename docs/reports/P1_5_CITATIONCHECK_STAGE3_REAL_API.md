# P1.5 CitationCheck 阶段三 — 真实 API 最小验证报告

- 分支：`feature/p1.3-provider-manager`；基线：`91017f2`
- 首次验证轮：只执行验证，未修改任何生产代码或测试
- 修订（收尾）：按验收意见做两件事 —— 定点修复 `_mentions()` 的 CJK/拉丁词边界（见 §5 问题 A）并核对本报告的分级统计（见 §4.5）；**未重新调用真实 API**，本报告的调用数据仍来自首次验证的原始回答，统计部分基于该原始回答离线重算修正
- 保护边界：未 commit / push / stash / reset / clean；未删除 untracked 文件；未写生产数据库；未修改 Unity 工程
- 验证脚本：`%TEMP%/r2review/stage3_live.py`（临时目录，未进入仓库）
- 原始产物：`%TEMP%/stage3_7yvtcfgd/report.json`、`raw_answer.txt`

## 1. 验证方法

1. **只读**打开生产库 `data/ai_dev_hub.db`（SQLite `mode=ro` URI）：记录 SHA1、mtime、size 与 5 张相关表行数。
2. 复制生产库到 `%TEMP%/stage3_*/stage3_copy.db`；生产库只有项目 1（AI Dev Hub），Unity HMI 项目（id 2）从只读的验收数据 `%TEMP%/r2review/replay_new.db` 复制其 project / profile / git snapshot 行到**副本**。
3. 用真实 `ProjectContextReader` 读取上下文，用真实 `prompts.build_prompt` 生成 prompt（17208 字符），真实 `CitationCheck(ctx, prompt=prompt)` 作为评分器。
4. **一次**真实 `AIService.chat(...)` 调用（理解模块默认参数：model=`deepseek-flash`，max_tokens=8000，temperature=0.2，thinking 关闭）。
5. 真实 `parse_understanding` 解析，真实 `check.items()/modules()` 分级。
6. 运行后再指纹生产库并比对行数。

## 2. 真实调用结果

| 项 | 值 |
| --- | --- |
| provider / model | deepseek / `deepseek-flash` |
| 传输 | HTTP（SDK 初始化失败后回退，非致命） |
| 结果 | success，`http_status=200`，`finish_reason=stop` |
| 耗时 | 14.4s（provider 13.6s） |
| token | prompt 5740，completion 2749，total 8489（缓存命中 256） |
| 原始回答 | 7382 字符，单个 JSON 对象（`object_count=1`，无多对象合并） |
| 段落条数 | stack 6 / architecture 5 / dependencies 5 / status 5 / risks 5 / recommendations 5 / modules 5 |
| **分级结果** | **detected 14 / inferred 18 / unknown 4**（共 36） |
| 生产库 | SHA1 `79e77cb1…4ea9` 前后一致；行数前后一致（1/2/1/4/0）；`production_db_unchanged=true` |

## 3. 交付事实核对（prompt 实际携带）

| 类别 | prompt 中确认存在 |
| --- | --- |
| 文件事实 | 根目录列表 5 个目录（.vs、Assets、Packages、ProjectSettings、UserSettings）与 9 个文件（含 DFHMI03.sln、FR2.csproj 等）；栈证据文件 Packages/manifest.json、ProjectSettings/ProjectVersion.txt |
| 内容事实 | 技术栈标签：cinemachine、packages-manifest、physics、textmeshpro、timeline、ugui、urp；结构化内容：unity、c#、2022.3.55f1c1、unity-package-manager |
| 结构化事实 | `structure.truncated=true`（扫描被预算截断） |
| 字段事实 | `git.branch=dev`、`git.modified=25`、`git.remote_host=codeup.aliyun.com` |
| 上下文状态 | `completeness=partial`，knowledge 为空 |

## 4. 分级与引用依据核对（逐条）

### 4.1 字段事实（project_status / risks）— 正确

| claim | 模型标注 | 定级 | 依据是否成立 |
| --- | --- | --- | --- |
| 分支 dev / origin/dev / codeup.aliyun.com | detected | detected | 是，三点均与交付字段一致 |
| 提交 661d149c… / 采集时间 2026-11-10T09:06:26 | detected | detected | 是 |
| 25 修改 / 14 未跟踪 / 无新增删除 | detected | detected | 是，值与交付值一致 |
| 落后 2 / 领先 0 | detected | detected | 是 |
| “以上仅为版本控制状态…” | inferred | inferred | 是（解释性） |
| risks：25 修改+14 未跟踪、落后 2 提交、截断+budget_hit+体积、缺知识笔记与描述 | detected | detected | 是，均落在交付字段/状态上 |

### 4.2 文件事实与结构化事实 — 正确

| claim | 定级 | 依据是否成立 |
| --- | --- | --- |
| 根目录存在 AmplifyShaderEditor.csproj、Assembly-CSharp*.csproj、FR2.csproj、DFHMI03.sln（“说明曾使用 VS/ASE”，但 manifest_files 为空无法确认依赖） | inferred | 是：引用的 .csproj/.sln 都在交付的根目录列表内，但“说明曾使用…”是推断，降级正确 |
| C# 仅 3 个 .cs 文件（CatchFish.cs 等）+ structure.extension_counts，项目主体是资源 | detected | 是：文件出现在交付内容中，计数引用结构化字段 |
| .hlsl + 11 .shader + 1 .shadergraph（“具体技术细节无法确定”） | detected | 是 |
| 根目录 AmplifyShaderEditor.csproj 疑似 ASE 依赖；FR2.csproj 用途未知；manifest 内容未扫描 | inferred / unknown / unknown | 是 |
| 目录命名可推断功能区；场景入口；材质按香型后缀组织；模块调用关系未知 | inferred / inferred / inferred / unknown | 是 |
| core_modules 5 条（AIRIn、AIROut、CollectedRes、Scenes、CatchFish） | inferred | 是，角色描述为推断 |

### 4.3 内容事实（技术栈 / 依赖）— 本轮关键检查

| claim | 模型标注 | 定级 | 依据是否成立 |
| --- | --- | --- | --- |
| 使用 Unity 2022.3.55f1c1、C#、Unity Package Manager | detected | detected | 是，三者都在交付内容中，引用 ProjectVersion.txt / manifest.json |
| 检测到的工具/包包括 cinemachine、physics、textmeshpro、timeline、ugui 与 URP（通用渲染管线） | detected | detected | 是，7 个标签全部交付 |
| 检测到的包：cinemachine、physics、textmeshpro、timeline、ugui、urp | detected | detected | 是 |
| **渲染层使用 URP：URP GlobalSettings.asset + .lighting + shader**（同一 claim 同时引用 URP 与 shadergraph） | **detected** | **inferred（已降级）** | **正确降级**：引用的只是根目录列表中的文件名，未引用栈证据文件；URP 是工具标签，文件名不能证明其内容。这正是阶段二规则在本轮要防的“文件存在 ≠ 内容”误 detected |
| Unity 引擎与 UPM 是核心运行时 | detected | detected | 是 |

过程复验的字段级探针（用本轮的交付字段字典直接调用 `_field_matches`）：`git.modified = 25` ✓、`git.modified = 24` ✗、`git.is_dirty = true` ✓、`git.is_dirty = false` ✗、`git.behind = 2` ✓、`git.ahead = 1` ✗、`git.captured_at = 2026-11-10T09:06:26` ✓（存储格式为 `2026-11-10 09:06:26.042170`，经 `_iso_of` 归一），而**未交付**的字段一律不成立：`git.errors = []` ✗、`git.errors` ✗、`structure.budget_hit = bytes` ✗、`git.remote_url = …` ✗（`remote_url` 不进入上下文字段）。即本轮真实回答中 risks 第 3 条的 `structure.budget_hit` 虽出现在正文，但若作为引用依据不会被接受——该条成立靠的是 `structure.truncated` 与 `structure.extension_bytes`。

> 与离线回放对比：回放（存储回答）为 detected 11 / inferred 23 / unknown 2；本次真实新回答为 14 / 18 / 4。差异来自模型本次回答更保守（architecture 2 条 unknown、dependencies 2 条 unknown、多条“无法确认”表述），以及 URP 渲染层 claim 被正确由 detected 降为 inferred。**逐条核对未发现“模型标 detected、评分器仍保留 detected”的错误保留**。

### 4.4 证据不足时是否出现错误的 detected

- 逐条核对未发现证据不足却保留 detected 的条目：其余 detected 条目的 basis 均指向交付的字段、结构化事实、文件列表或栈证据文件。
- 模型自标 unknown 的 4 条（架构分层、模块调用关系、FR2.csproj 用途、manifest 内容未扫描）未被升级，符合“只降不升”。
- 复验脚本用原始回答 + 真实 prompt 重跑 `CitationCheck`，只有 1 条状态变化（URP 渲染层 detected → inferred），分级在本回答上是确定性的，没有随机或顺序依赖。

### 4.5 分级统计三级核对（修订：修正原报告的“detected 20 条”误报）

原报告写“模型原始 detected=20、仅降级 1 条”，与最终 detected=14 对不上。本次用原始回答（`raw_answer.txt`）+ 真实 prompt 离线重算三级数量，并逐条对比模型标注与最终分级：

| 层级 | detected | inferred | unknown | 合计 |
| --- | --- | --- | --- | --- |
| ① 模型原始回答（模型自标） | 15 | 17 | 4 | 36 |
| ② `parse_understanding` 解析后 | 15 | 17 | 4 | 36 |
| ③ `CitationCheck` 最终分级 | 14 | 18 | 4 | 36 |

数量变化的解释：

- **①→② 无变化**：原始回答是单个 JSON 对象（`object_count=1`，无多对象合并），解析按 1:1 保留全部 36 条及各自 evidence 标注（stack 6 / architecture 5 / dependencies 5 / status 5 / risks 5 / recommendations 5 / modules 5）。
- **②→③ 恰好 1 条降级**：`technical_stack_analysis#3`（“渲染层使用 URP…”）由 detected → inferred。原因见 §4.3：该条 basis 只引用根目录列表中的文件名（`.asset`/`.lighting`/`.shadergraph`），不是栈证据文件（`Packages/manifest.json`、`ProjectSettings/ProjectVersion.txt`），文件存在不能证明 URP 内容。这正是阶段二“文件存在 ≠ 内容”规则要拦截的误 detected。
- 原报告的"20"是**统计口径错误**（把若干 inferred 误计入 detected 的加总笔误），不是评分行为差异：重算确认模型自标 detected 只有 15 条（stack 5、dependencies 2、status 4、risks 4），15 − 1 = 14，与最终 detected 完全一致。

## 5. 发现的问题

### 问题 A（中，已修复）：中文紧邻拉丁词的词边界

`_mentions()` 用 `(?<![a-z0-9])…(?![a-z0-9])` 做整词匹配，两侧只把 ASCII 字母数字视为“词内字符”。

**复测更正。** 原报告称「使用URP渲染」「包含physics系列」不会被识别，这一判断**不成立**：CJK 字符不在 `[a-z0-9]` 里，原规则本就把 CJK 当作词边界。探针实测原规则（基线 `91017f2` 的 `service.py`）：`urp` 对「使用URP渲染」→ 命中，`physics` 对「包含physics系列效果」→ 命中，`urp` 对「corrupted」「37 urps」→ 不命中。因此原报告“复现”的结果（「使用URP渲染」被判 detected）并非词边界失效，而是 §4.3 所述的规则本意：**该条只引用了文件列表中的文件名，属“文件存在 ≠ 内容”，本来就应降级**——阶段二规则在真实回答上已把同样写法（stack#3）正确降级。

**实际可复现的缺陷是小数邻接**：「使用unity.1」「the unity.1 build」中的 `unity` 不是独立出现的 Unity，原规则却会命中（`.` 是边界）。修复方式是加入小数环绕断言：数字后紧跟 `.`/`,`、或 `.`/`,` 后紧跟数字时，不算词边界。

**本轮修复（仅 `_mentions`，未重构评分器）：**

- 保留拉丁整词边界 `(?<![a-z0-9])…(?![a-z0-9])`：CJK 自然构成词边界，「使用URP渲染」「physics系列」仍可识别，`corrupted`/`urps` 仍不命中。
- 新增 `_DECIMAL_LEFT = (?<![0-9][.,])`、`_DECIMAL_RIGHT = (?![.,][0-9])`，切断 `unity.1` 这类小数邻接。
- **CJK 范围不得放入 look-behind**：本机 Python 3.12.10 上，look-behind 含 CJK 范围的模式在“前一个字是 CJK”时会整体失配（实测 `re.search(r"(?<![一-鿿])urp", "使用urp")` 为 `None`），反而会把所有 CJK 邻接写法全部漏识别。故左侧边界保持拉丁-only，已在代码注释中记录该引擎行为。
- 同步修复 `_strip_file_names` 中引用已删除常量 `_WORD_LEFT/_WORD_RIGHT` 的潜在 `NameError`（改为行内同样的拉丁边界）。

**新增测试**（`tests/test_project_understanding.py`）：

| 测试 | 断言 |
| --- | --- |
| `test_a_latin_tool_name_touching_chinese_text_is_still_named` | 反向：“使用URP渲染。”“包含physics系列效果。”只引用目录列表文件 `Assets/Settings.asset` → 两条均降级为 `inferred` |
| `test_a_latin_tool_name_touching_chinese_text_is_still_proven_when_delivered` | 正向：同样写法引用栈证据文件 `Packages/manifest.json` → 保持 `detected`（修复不能误伤有证据的 claim） |
| `test_the_word_boundary_still_holds_inside_latin_words` | 直接断言 `corrupted`/`urps` 否、CJK 邻接写法是、版本号是、`unity.1` 否 |

**验证结果：** `tests/test_project_understanding.py` 111 passed；36 条离线回放 detected 11 / inferred 23 / unknown 2（与修复前一致，无回归）；全量测试 833 passed / 8 skipped。未重新调用真实 API（本轮无代码路径改变原真实回答的最终分级）。

### 问题 B（低）：依赖清单结论依赖标签词表，“physics”与“Physics 引擎”无法区分

模型把 `physics` 标签解释为“Unity 物理引擎”。真实 Unity 项目里 `com.unity.modules.physics` 常是内置模块：标签确实由 manifest.json 解析得到（与其它包标签同源），所以结论不算错误 detected；但它**不是**通过 manifest 内容逐条核对的。上下文本身不携带该标签的提取依据，评分器无法区分“physics 模块”与“physics 引擎”。仅作记录，不建议在本阶段修改。

### 问题 C（低，既有）：SDK 初始化为失败后回退 HTTP

每次真实调用前打印 `DeepSeek SDK transport initialization failed`，随后 HTTP 回退成功。属既有行为（阶段二前已存在），不影响结果，但生产日志应明确这是回退而非错误。回归轮次可单独处理。

### 问题 D（信息）：Unity HMI 项目未注册在生产库

生产库只有 AI Dev Hub。本轮验证用**只读副本 + 临时副本**完成，未向生产库写入 Unity 项目。如果人工验收需要在 GUI 中对 Unity 项目复验，需先由人工决定是否注册。

## 6. 人工验收步骤

前置：`.env` 中 `DEEPSEEK_API_KEY` 有效；`.venv` 可用。

1. **复现真实调用**：保持生产库不动，在临时目录运行
   `.venv/Scripts/python.exe %TEMP%/r2review/stage3_live.py`
   预期末行 `STATUS ok COUNTS {'detected': ~14, 'inferred': ~18, 'unknown': ~4} UNCHANGED True`（模型每次输出条数会浮动，关键看 `UNCHANGED True`）。
2. **核对生产库**：`report.json` 中 `production_db_before.sha1 == production_db_after.sha1`，`rows_*` 前后一致。
3. **核对交付事实**：`report.json.prompt_delivered` 中 `git_branch=dev`、`git_modified=25`、`structure_truncated=true`、7 个工具标签存在。
4. **核对字段事实**：确认 project_status 中所有标 `detected` 的 claim，文字里的值（branch、commit、25、14、2、0）与 `prompt_delivered` 一致。
5. **核对内容事实**：在 `raw_answer.txt` 中找所有标注 `detected` 且提到 urp/cinemachine/timeline/textmesh pro/ugui/physics 的 claim，其 `basis` 必须引用 `Packages/manifest.json` 或 `ProjectSettings/ProjectVersion.txt`（栈证据文件），且这些标签在 `prompt_delivered.tools`/`content` 中；只引用 `.asset`/目录/普通文件的应已降级为 inferred。
6. **核对异常/证据不足**：确认标 `unknown` 的条目（架构分层、模块调用关系、FR2.csproj、manifest 内容）保持 unknown 或 inferred，未被升级为 detected。
7. **复核问题 A（已修复）**：`"使用URP渲染。"` + basis `["Assets/UniversalRenderPipelineGlobalSettings.asset"]` 调用 `CitationCheck` 应返回 `inferred`（文件列表只证文件存在）；basis 改为 `["Packages/manifest.json"]` 时应返回 `detected`。
   运行 `.venv/Scripts/python.exe -m pytest tests/test_project_understanding.py -q -k "touching_chinese or word_boundary"`（3 passed）。
8. **GUI 人工功能测试**（可选，未执行）：启动应用 → 选择 AI Dev Hub 项目 → 运行 Understanding → 检查页面中 detected/inferred/unknown 徽标与引用；该步骤会写生产库，需人工授权后执行。

## 7. 结论与停止条件

- 最小真实 API 验证已执行：1 次真实调用，结果成功，分级 14/18/4，生产库与 Unity 工程零改动。
- 阶段二规则在真实回答上表现符合预期：URP 渲染层的误 detected 被正确降级；字段事实逐值一致；证据不足条目未被升级。
- 问题 A 经复测更正（原文断词判断不成立，实际缺陷为小数邻接），已在收尾轮定点修复 `_mentions` 并补充正反向测试；分级统计已按三级重算修正（原始 15/17/4 → 解析一致 → 最终 14/18/4，仅 1 条降级）。
- 按要求停止，等待 ChatGPT 验收。未 commit / push。
