# Understanding Parser 多 JSON 对象缺陷专项诊断

- 日期：2026-11-10
- 代码基线：`91017f2`（`fix(ai): complete understanding controls and secure provider errors`，Fix-3 + Fix-4 合并提交）
- 背景：真实 Unity HMI 工程 `D:\mon\DFHMI03` 的 T6 AI Understanding 连续三次调用均在 Parser 阶段失败（`UnderstandingFormatError`），模型层本身成功（HTTP 200、`finish_reason=stop`、`reasoning_tokens=None`）
- 性质：**只读诊断。本轮不实施修复。** 未修改源代码、测试、配置；未调用真实 API；未访问或写入生产数据库；未执行任何 Git 写操作
- 原始数据：`C:\Users\yekai.liu\AppData\Local\Temp\aidh_accept_jgqxc_54\raw_answer.txt`（13,736 字节，SHA1 `7ce48e01a73c7f4593106fbfebcac99bd6e170f7`，第三次调用的完整模型回答，未覆盖、未改动）
- 分析方式：对上述**实文件**做逐字节、逐行、逐字段的结构化分析，并用**生产代码本体**（`parser.py` / `prompts.py` / `service.py` 原样 import）离线重放解析。下文所有结论均来自实际文件与代码，不引用验收报告的描述

---

## 一、完整调用链

### 1.1 链路总览

```
GUI/AppServices.understand()
  └─ ProjectUnderstandingService.understand()          app/projects/understanding/service.py:107
       ├─ ProjectContextReader.read(project_id)        app/projects/context_reader.py
       │    └─ ContextBuilder（B4/B5：ContextBudget 字符预算）
       ├─ build_prompt(context_json, status, warnings) app/projects/understanding/prompts.py:115
       ├─ self._chat(prompt, options)                  service.py:149
       │    └─ AIService.chat(..., request_options=...) app/ai/ai_service.py
       │         └─ ProviderManager.get(model) → DeepSeekProvider.chat()  app/ai/deepseek_provider.py:414
       │              ├─ HTTP POST /chat/completions（thinking={"type":"disabled"} 已并入 payload）
       │              └─ _parse_chat_response()  deepseek_provider.py:163
       │                   → {"success": true, "text": <str>, "finish_reason": "stop", "usage": {...}}
       ├─ parse_understanding(result.get("text"))      app/projects/understanding/parser.py:42   ← 缺陷所在层
       └─ self._assemble(read, parsed, result, options) service.py:175
            └─ CitationCheck（降级不升级）→ ProjectUnderstandingResult
```

### 1.2 逐层职责与异常处理

| 层 | 位置 | 职责 | 失败时 |
|---|---|---|---|
| 读取上下文 | `context_reader.py` / `context_builder.py` | 只读 DB 拼装 `ProjectContext`，按 `ContextBudget.max_chars` 收缩可选细节并记账 | 抛 `ProjectNotFoundError` 等 `AIHubError` 子类；缺源记入 `missing_sources`，不抛 |
| Prompt 构建 | `prompts.py:115` `build_prompt` | 纯函数；固定指令 `_INSTRUCTIONS` + `<project_context>` + `<context_status>`；`PROMPT_VERSION="1.0"` | 不抛（仅字符串拼接） |
| 模型调用 | `service.py:149` `_chat` | 调 `AIService.chat(..., request_options=options.request_options)` | `ProviderError` → `UnderstandingProviderError(code="provider_unavailable")`；非 dict → `invalid_provider_result`；`success=False` → `UnderstandingProviderError(code=<provider code>)`（`truncated`/`reasoning_exhausted`/`empty_content`/连接类各码），**不进入 Parser** |
| Provider | `deepseek_provider.py` | 组 payload（白名单 `thinking`/`reasoning_effort`）、HTTP/SDK 传输、`finish_reason` 分类、结构化日志（`ClassName(errno=N)`，无异常文本） | `success=False` + 稳定 `error` 码；绝不抛给上层 |
| **Parser** | `parser.py:42` `parse_understanding` | 容错**信封**（找第一个平衡对象）/ 严格**内容**（必填 section 存在且为 list、条目形状合法、evidence 归一） | 一切不可用都抛 `UnderstandingFormatError`（message 可读、`excerpt` 最多 200 字符，原文不进 message） |
| 校验与组装 | `service.py:175` `_assemble` + `CitationCheck` | 对 `detected`/`knowledge` 声明做引用核对，失败降级为 `inferred`，从不升级；`unknown` 保留且清空 `basis` | `EvidenceItem.__post_init__` 仅校验 evidence 在词表内（parser 已归一，不会触发） |
| 展示 | `app/ui/understanding_page.py:182` `_show_error` | `error_text(error)` = `error_label(exception_code(error))` | 见 4.1 发现：`UnderstandingFormatError` 无 `code` 属性 → 显示 `操作失败（错误码：UnderstandingFormatError）` |

### 1.3 Parser 内部结构（缺陷所在）

`parse_understanding(text)` 的实际步骤：

1. 空/非字符串 → `no content`
2. `_loads_object(text)`：
   - `text.find("{")` 定位第一个 `{`（前置散文被容忍）；
   - `_balanced_object()` 以深度计数+字符串转义跳过的方式找到**该对象的第一个匹配 `}`**，截取子串；
   - 对该子串 `json.loads`，要求结果是 dict。
   - **函数名与语义是“第一个平衡对象”，不是“唯一的对象”**。
3. `overview` 必须是非空字符串；
4. `REQUIRED_SECTIONS = ("overview", "technical_stack_analysis", "architecture", "project_status")` 中除 overview 外，必须存在且为 `list`；
5. 六个列表经 `_items()`（`text` 非空、`evidence` 不在 `EVIDENCE_LEVELS` 则归 `unknown`、`basis` 归字符串），`core_modules` 经 `_modules()`（`name` 必填、同名去重、evidence 缺省 `inferred`）；
6. `dropped` = 顶层多余键（仅诊断，从不合并）。

关键事实：**第 2 步之后，第 3–4 步严格校验只看第一个对象，文本中其余对象在进入内容校验之前就被静默丢弃**——没有任何“存在多余内容”的错误或诊断。

---

## 二、原始响应结构分析（基于实文件）

### 2.1 文件层事实

| 项 | 实测 |
|---|---|
| 字节 / 字符 | 13,736 B / 13,714 chars（1 个 ASCII 换行 `\n`；UTF-8；33 个非 ASCII 字节均为合法 UTF-8，如 `黄鹤楼`、`天空`） |
| 行数 | **2 行**，无 CR，行间仅 `\n` |
| 首字节 | `{"overview":`（无 BOM、无前导空白/散文） |
| 末尾 | `...Packages/manifest.json"]}]}`（无尾随文本） |
| Markdown 围栏 / 前后散文 | **均无** |

### 2.2 逐行 JSON 结构与字段

**第 0 行（1,033 chars）——一个完整的、合法的 JSON 对象**

| 字段 | 类型 | 内容 |
|---|---|---|
| `overview` | str(807) | 关于项目是什么、资产分布、场景名、以及“问题与核心目标无法从现有上下文确定”的完整概述（其中中文资产名 UTF-8 完好） |
| `evidence` | str(8) | `"inferred"` |
| `basis` | list(5) | `["technical_stack: Unity 2022.3.55f1c1", "structure.extension_counts", "structure.directory_tree", "project.description is null", "README.md present but content not captured"]` |

→ 第 0 行**不是**“额外的摘要对象”，而是 **`overview` 段被写成了一个 `{overview, evidence, basis}` 的“条目形态”对象**：`evidence`/`basis` 正是 prompt 中 `item` 的字段（`{"text","evidence","basis"}`），模型把“overview 也是一个带证据的陈述”理解成了独立对象，且把 `text` 改名为 `overview`。

**第 1 行（12,679 chars）——另一个完整的、合法的 JSON 对象，恰好是 7 个列表 section**

| 字段 | 类型 | 条目数 | 条目形状 |
|---|---|---|---|
| `technical_stack_analysis` | list | 7 | `text/evidence/basis` |
| `architecture` | list | 7 | `text/evidence/basis` |
| `core_modules` | list | 7 | `name/roles/evidence/basis` |
| `dependencies` | list | 5 | `text/evidence/basis` |
| `project_status` | list | 6 | `text/evidence/basis` |
| `risks` | list | 6 | `text/evidence/basis` |
| `recommendations` | list | 6 | `text/evidence/basis` |

- 第 1 行的全部 7 个 section 经生产 `_items()`/`_modules()` 校验**全部通过**；evidence 分布：`detected` 16、`inferred` 18、`unknown` 3、module `inferred` 7
- 第 1 行**缺少 `overview`**（它在第 0 行）

### 2.3 交叉分析

| 检查 | 结果 |
|---|---|
| 两对象键重叠 | **无**（`{overview, evidence, basis}` ∩ 7 section = ∅） |
| 两对象字段值冲突 | **无**（无同名键，因此不存在“同字段不同值”） |
| 对象间内容 | 仅 1 个 `\n` |
| 全文本 `json.loads` | `ValueError: Extra data: line 2 column 1 (char 1034)` |
| 合并 `{**obj0, **obj1}` 后 | 10 个键，**无冲突**；多余键为 `evidence`、`basis`（即“overview 条目的证据”，`dropped` 会记录它们，不会被合并进结果） |
| 第 0 行单独解析 | 失败：`the model answer is missing section 'technical_stack_analysis'` |
| 第 1 行单独解析 | 失败：`the model answer has no usable overview` |
| **合并后解析** | **完全成功**：overview 完整 + 7 个 section 共 43 条目，`dropped=['basis','evidence']` |

### 2.4 生产代码离线重放（与 T6 现场一致）

```
full raw text -> UnderstandingFormatError: the model answer is missing section 'technical_stack_analysis'
  excerpt: '{"overview": "DFHMI03 is a Unity 2022.3.55f1c1 project (detected via ProjectSettings/ProjectVersion.txt ...'  (只含第 0 行)
```

**与现场三次调用的错误完全相同。三次调用同一工程上下文，分裂形态稳定复现。**

### 2.5 分裂形态的模式总结

模型**把 8 个 section 拆成两个顶层对象**：`overview` 被当成“条目型”对象单列（用了 `evidence`/`basis` 而非 `text`），其余 7 个列表 section 装入第二个对象；两者以换行拼接，均无围栏、无散文。这**不是**“一个合法对象 + 垃圾尾巴”，而是“两份合规内容被切成两份合约”。第 0 行带出的 `evidence`/`basis` 说明这不是格式失控，而是模型对“overview 也是证据化陈述”的过度演绎。

---

## 三、根因定位

### 3.1 直接根因（已在实文件上证实）

`parser._loads_object` 的契约是“**第一个**平衡 JSON 对象”，而 `parse_understanding` 的校验契约是“**该对象**含全部必填 section”。当模型输出多个顶层对象时：

- 第一个对象（`overview/evidence/basis`）被接受为“答案”；
- 其余对象在 `_loads_object` 返回后即被丢弃，**上层永远看不到完整内容**；
- 于是必填 section 缺失 → `UnderstandingFormatError`。

即：**信封层“容错取第一个”与内容层“必须完整”的组合，在多对象输入下必然产生误判为“缺字段”的失败**。`Extra data` 这个明确信号（“还有内容”）在 `json.loads(candidate)` 这一步被完全绕开了——因为 `candidate` 只截取了第一个对象。

### 3.2 促成根因（上游条件）

1. **Prompt 的合约表述不够“排他”**：`_INSTRUCTIONS` 的 OUTPUT 段只有一句 `Return ONLY one JSON object, no prose and no markdown fence`，未说明 `overview` 是**字符串**、不是带 evidence 的条目；而 EVIDENCE RULES 说“Every list item is an object {text, evidence, basis}”，两者合读，模型把 overview 也条目化——这正是第 0 行的形态。`overview: string` 只出现在 OUTPUT 的示意 JSON 里，缺少强约束措辞。
2. **`_loads_object` 的取第一个平衡对象策略**：设计目标是容忍“围栏/前置散文”（测试 `test_markdown_fence_and_preamble_are_tolerated` 固定了该行为），但没有区分“第一个对象之后是**尾随散文/围栏**（良性）”与“是**第二个 JSON 对象**（模型违约）”。当前代码对两者一视同仁地丢弃。
3. **Provider 层无 `response_format`**：全仓库 `app/` 下 `response_format` / `json_object` **零命中**；`_SUPPORTED_REQUEST_OPTIONS` 仅 `thinking`/`reasoning_effort`。服务端没有 JSON mode 层面的“单对象”兜底。
4. **`finish_reason=stop` 语义**：模型“正常完成”，Provider 层正确地判成功；问题只在结构层，属于 Parser 契约缺口，**不是** Fix-3/Fix-4 回归（修复前该工程在截断阶段就失败，从未到达解析）。

### 3.3 为什么“取最后一个 / 取最后一个非空对象”是错误修法（用户明确禁止）

- 实文件第 0 行 `overview` 是**唯一**的 overview；第 1 行没有 overview。“取最后一个”会得到“无 overview”错误，把现在“缺 3 个 section”的错误换成“缺 overview”，问题没消失、只是换了位置。
- 若某工程模型输出别的方式分裂（例如先出列表、后出 overview），取最后一个又会丢 section；风险随输出形态漂移，不可预测。
- 取最后一个等于**用结构启发式掩盖模型违约**，且丢弃的可能是“唯一正确的那一份”，违背“不通过取最后一个 JSON 对象简单掩盖模型输出违约”的约束。

### 3.4 根因定性

- **主因**：Parser 对“多对象”没有明确的接收/拒绝契约，现有实现表现为“静默接收第一个 + 因内容不全而报错”，错误信息误导（显示为缺 section，实为多对象）。
- **次因**：Prompt 对 overview 的形态约束不足，导致该模型在此上下文下稳定分裂。
- **非原因**：Provider 成功判定、`finish_reason` 分类、thinking 透传、日志脱敏——均已在同一份真实数据上验证正常。

---

## 四、三种修复方案对比

### 4.1 方案 A：Prompt 强约束“恰好一个 JSON 对象”

- 改 `_INSTRUCTIONS` 的 OUTPUT 段：明确 `overview` 必须是**字符串**（不是对象）；全文**恰好一个** JSON 对象；禁止把任何 section 拆成独立对象；可附一条负例（反例）说明“`{"overview": "...", "evidence": ...}` 是错误形态”。
- 影响面：仅 prompt 文本；`PROMPT_VERSION` 需升版（见 4.4）。
- 可靠性：**依赖模型服从**，无任何代码层兜底；同一模型在长上下文下已经稳定分裂三次，单纯加强措辞不能保证收敛。
- 模型兼容性：DeepSeek / OpenAI 等均可读，无 API 参数依赖。
- 数据完整性：若模型仍分裂，结果仍是现在的错误（行为不变）。
- 重复字段风险：不涉及（纯 prompt）。
- 测试复杂度：低（字符串包含断言即可），但**无法离线验证真实效果**（需要真实调用，本轮禁止）。
- 既有功能影响：**零代码行为变化**；但 prompt 变化会改变模型输出分布，属不可离线验证的风险。
- 结论：**必要但不充分**。适合作为与 B/C 组合的第一道“降低发生概率”的措施，单独使用不足以关闭问题，且不能证明有效。

### 4.2 方案 B：`response_format={"type":"json_object"}`

- 需要：① `_SUPPORTED_REQUEST_OPTIONS` 加 `response_format`；② `service.DEFAULT_REQUEST_OPTIONS` 加入（默认开启会改变所有 understanding 请求的 payload）；③ `_PUBLIC_OPTION_KEYS` 加 `response_format`（否则 provenance 不显示）；④ 测试替身（`Fake/`Mock provider 不接受未知 kwargs 的要同步）；⑤ `test_provider_manager.py:515` 的精确调用元组断言不被破坏（`AIService.chat` 新增可选参数，默认不传——与 Fix-3 相同的保护方式）。
- DeepSeek 兼容性：`json_object` 是 OpenAI 兼容模式，但**DeepSeek 文档明确要求 prompt 中必须出现 "json" 字样且通常要求示例**，行为与 OpenAI 不完全一致；且当前 `deepseek-flash` 在该上下文下是否因 JSON mode 而改变分裂形态，**只能真实调用验证**（本轮禁止，且历史上该模型已消耗三次失败调用）。
- 可靠性：服务端 JSON mode 通常保证“合法 JSON”，但**不保证“恰好一个对象”**——多个合法对象拼接在 `json_object` 模式下并非不可能（部分实现只约束可解析性）；即使输出一个对象，也可能仍是“overview 条目化”的语义偏差（此时 JSON 合法、Parser 仍会判 overview 非字符串）。
- 数据完整性：不解决“对象内嵌套错误”的问题（如 overview 被写成对象）。
- 重复字段风险：JSON mode 下同键重复更少见，但不保证。
- 测试复杂度：中（payload 断言 + 兼容性测试），**效果必须真实调用验证**。
- 既有功能影响：所有 understanding 请求 payload 变化；若 DeepSeek 该模型对 `response_format` 报 400，将引入新的全量失败风险（需要版本/模型能力矩阵验证）。
- 结论：**可组合，但不能作为唯一修复**；它对“单对象、字段形态正确”的保证能力弱于方案 C 的确定性，且当前无法离线证明其在本工程上有效。

### 4.3 方案 C：Parser 多对象安全恢复（推荐主体）

核心设计：**把“信封容错”做成显式、有界、可审计的“多对象合并”，而不是“取第一个/最后一个”**。具体：

1. **扫描所有顶层对象**：复用 `_balanced_object` 逐个推进（跳过空白/围栏/散文），得到对象序列及区间；每个对象独立 `json.loads`，非法的对象**记录而不猜测**。
2. **合并规则（唯一、确定）**：
   - 对 8 个已知 section 键：若键只出现在一个对象中，采用该值；若出现在多个对象中且值**完全相同**，采用；若值**不同**→ 抛 `UnderstandingFormatError("conflicting values for section X")`（拒绝静默选择，避免“取最后一个”问题）。
   - `overview` 同理：只接受字符串；若某对象把 overview 写成对象（本实文件的形态），**它不贡献 overview**，其余对象若无 overview 字符串则报“no usable overview”。
   - 未知顶层键：并入 `dropped`（去重、排序），仅诊断——**不合并进结果**。
   - 合并后仍走**原有严格校验**（REQUIRED_SECTIONS 必须为 list 等），不得因合并而放宽条目级校验。
3. **边界与上限**：
   - 只接受 1–N 个顶层对象（建议 N=8，与 section 数一致；超过则报错，防异常输出膨胀）；
   - 单对象必须合法 JSON；若任一对象非法，**整体报错**（不跳过非法对象，防止“用剩下的拼出半成品”）；
   - 合并只发生在顶层，**不做任何嵌套/深层修补**。
4. **诊断增强**：`UnderstandingFormatError` 增加 `parts`/`objects` 计数（或 message 带“model answered with N JSON objects”）、`excerpt` 仍 200 字符；保持“原文不进 message”。
5. **不取最后一个**：合并是“同名同值才接受、冲突即拒绝”，三个模型分裂形态（overview 在首、overview 在尾、section 拆到多对象）都能一致处理；唯一确定，无顺序依赖。

- 可靠性：**最高**——纯本地、确定性、可离线全场景测试；不依赖模型行为。
- 模型兼容性：与模型无关；对“单对象”答案零行为变化（走原路径）。
- 数据完整性：本实文件合并后 43 条 + overview 全部保留，`dropped` 正确记录 `evidence/basis`。
- 重复字段风险：**显式处理**（同名同值接受，不同值拒绝），比“取最后一个”安全得多。
- 测试复杂度：中高（≥12 离线场景，见第六节），但全部离线、无 API。
- 既有功能影响：`_loads_object` 的返回契约需从“第一个对象”扩展为“合并结果 + 计数”；既有测试 `test_markdown_fence_and_preamble_are_tolerated`、`test_extra_fields_are_ignored`、`test_missing_required_section_is_rejected` 等需要逐一确认（见 5.2）。
- 结论：**推荐作为主体修复**；A 作为降低发生概率的前置改进，B 作为“请求侧兜底”的第二步（需真实调用验证后再默认开启）。

### 4.4 方案对比矩阵

| 维度 | A（Prompt） | B（JSON mode） | C（Parser 合并） |
|---|---|---|---|
| 可靠性（可离线证明） | 低（依赖模型） | 中（依赖服务端） | **高（确定性）** |
| 模型兼容性 | 高 | 中（DeepSeek 行为需验证） | 高（与模型无关） |
| 数据完整性 | 不改善 | 部分改善 | **本实文件 100% 恢复** |
| 重复字段风险 | 不涉及 | 低但不保证 | **显式拒绝冲突** |
| 测试复杂度 | 低（但无法离线验证效果） | 中 | 中高（全部离线） |
| 既有功能影响 | 仅 prompt 分布 | 请求 payload 变化，有 400 风险 | 解析层契约扩展，可回归全量验证 |
| 需真实 API 验证 | 需要 | 需要 | **不需要** |
| 结论 | 辅助 | 可选兜底 | **主体（推荐）** |

（补充：`PROMPT_VERSION` 若改 prompt 文本应升为 `1.1`，该值进 `model_info.prompt_version`，便于区分历史结果；`tests/test_ui_pages.py:238`、`tests/test_ui_presenters.py:276` 中的 `"1.0"` 只是 fixture 数据，不绑定常量，升版不破坏它们。）

---

## 五、推荐架构

### 5.1 分层契约

```
Provider 层（不变）            ：只保证 finish_reason / usage / 错误码
  ↓ text（可能多对象）
信封层（增强）  _split_objects ：把 text 切成有界、合法的顶层对象序列
  ↓ [{obj1}, {obj2}, ...] + 被丢弃的非法片段位置（仅诊断）
合并层（新增）  _merge_objects：已知 section 键“唯一或同值”合并；冲突拒绝；未知键 → dropped
  ↓ 单一 dict（等价于模型“理想单对象答案”）
内容校验层（不变）              ：REQUIRED_SECTIONS / 类型 / 条目形状，原样严格
```

- **信封容错只增不减**：围栏/前置散文/尾随散文继续容忍；本次只把“多对象”从“静默丢弃”改为“有界合并”。
- **内容校验零放宽**：合并后的 dict 仍必须通过现有全部检查。
- **错误分层清晰**：多对象但无法合并（冲突/缺失/非法对象/超限）→ `UnderstandingFormatError`，message 说明“模型以 N 个 JSON 对象作答且无法安全合并”，不再是误导性的“missing section”。

### 5.2 与现有测试的兼容性（已核对）

| 现有测试 | 行为 | 兼容性 |
|---|---|---|
| `test_markdown_fence_and_preamble_are_tolerated`（单对象+围栏散文） | 新逻辑仍得 1 个对象 → 原路径 | ✅ |
| `test_extra_fields_are_ignored`（单对象+多余键） | `dropped` 逻辑不变；已确认测试未直接断言 `dropped` 列表 | ✅（需确认合并后未知键仍入 dropped） |
| `test_missing_required_section_is_rejected`（单对象缺必填） | 单对象合并后仍缺 → 报错 | ✅（message 需保留 section 名，断言 `missing in str(caught)`） |
| `test_unusable_model_output_raises_format_error`（`bad_text` 参数化：`"not json at all"`、未闭合的 `technical_stack_analysis`、`"[1, 2, 3]"`、空串、空白串） | **已逐一核对：5 项均不含多个顶层对象**；新逻辑下仍全部报错 | ✅ |
| `test_duplicate_core_modules_are_collapsed` | `_modules()` 去重不变 | ✅ |
| `test_result_lists_keep_model_order` | 合并保持每个对象内顺序 | ✅ |
| GUI `error_text` | 见 4.1/第八节：`UnderstandingFormatError` 无 code → 显示 `UnderstandingFormatError`（现状已如此，非本次引入） | ⚠️ 既有展示缺口，建议另行登记 |

### 5.3 错误消息与 GUI

- 建议新增稳定 code（`UnderstandingFormatError` 增可选 `code`，或 service 包装），例如 `format_multiple_objects` / `format_conflict`，以便 GUI 显示“建议：重新运行或缩短上下文”，避免现在笼统的 `操作失败（错误码：UnderstandingFormatError）`。
- 但注意：**这将改变 GUI 错误码**，需按 Fix-3/Fix-4 的同等审慎评估（测试与文案同步）。

---

## 六、离线测试设计（12+ 场景，全部不调用 API）

测试文件建议：`tests/test_understanding_parser_multi_object.py`（新增）。所有输入用字符串构造，断言 `parse_understanding` 的结果或 `UnderstandingFormatError` 的 message/excerpt。

| # | 场景 | 输入构造 | 期望 |
|---|---|---|---|
| 1 | 单一完整对象 | 现有 `_answer()` JSON | 成功，8 section 与 overview 与旧行为完全一致 |
| 2 | 两个不重叠对象（本实文件形态） | 第 0 行 `{overview, evidence, basis}` + `\n` + 第 1 行 7 section，**使用 raw_answer.txt 全文** | 成功；overview=第 0 行；7 section 条目数与实文件一致（43）；`dropped` 含 `evidence`,`basis` |
| 3 | 两对象且包含全部必填字段 | 对象 1 `{overview}`（字符串）+ 对象 2 其余 7 section | 成功；等价于单一完整对象 |
| 4 | 重复字段（同值） | 两对象都含 `architecture` 且值完全相同 | 成功；不重复计入 |
| 5 | 重复字段（值冲突） | 两对象 `architecture` 不同 | `UnderstandingFormatError`，message 含 `conflicting` 与 `architecture`；**绝不静默选择其中一个** |
| 6 | 第一个完整 + 第二个非法 JSON | 完整对象 + `\n{"overview": `（未闭合） | 报错（非法对象不跳过），message 指向 JSON 无效；断言不产生半填充结果 |
| 7 | 多个对象但合起来仍缺必填 section | `{overview}` + `{architecture}`（缺 technical_stack_analysis/project_status） | 报错，message 与旧行为一致地含 `technical_stack_analysis` |
| 8a | Markdown 围栏 | ```` ```json\n{single}\n``` ```` | 成功（既有测试保留） |
| 8b | 前置散文 | `Here you go:\n{single}` | 成功（既有测试保留） |
| 8c | 后置散文 | `{single}\n希望有帮助` | 成功；散文不当作对象 |
| 9 | 两对象之间夹散文 | `{obj1}\n以下是其余部分：\n{obj2}` | 成功；散文被跳过；**但需记录 skipped 片段**（诊断） |
| 10 | 嵌套对象/数组 | section 条目 `basis` 含对象（非法 item 形态）、或 `core_modules` 内嵌对象 | 条目级校验照旧：`_items` 对非 dict item 报错；嵌套不影响对象切分 |
| 11 | 非法 JSON（首对象未闭合） | `{"overview": "x", ` 截断 | 报错 “not closed” |
| 12 | 超长输出（顶限对象数） | 9 个合法顶层对象（超过 N=8） | 报错（有界保护），不尝试合并 |
| 13 | 空文本 / 仅空白 | `""` / `"  \n"` | 报错 `no content`（既有） |
| 14 | 非字符串 | `None` / `dict()` | 报错 `no content`，excerpt = repr 截断 200 |
| 15 | overview 被写成对象（本实文件第 0 行的语义偏差，单独对象） | `{"overview": {...}, ...7 section}` | 报错 `no usable overview`；确保合并不会把对象当字符串 |
| 16 | 真实 raw 文件回归 | 读取 `raw_answer.txt`（若存在于测试资源，建议脱敏后作为 fixture 存入 `tests/fixtures/`） | 成功，锁定本次缺陷的精确形态 |

补充断言（每个成功场景）：产物结构必须能通过 `ProjectUnderstandingResult` 组装（可用 `CitationCheck` 空上下文）；`excerpt` 长度 ≤200；错误 message 不含原文。

**测试原则**：
- 冲突场景必须断言“报错”，而不是断言“选到了某一个”——这样才证明没有用“取最后一个”掩盖违约；
- 场景 2 使用实文件全文（或其脱敏副本），是本缺陷的回归锁；
- 所有场景均可在无网络、无数据库条件下运行。

---

## 七、回归风险

| 风险 | 说明 | 等级 | 缓解 |
|---|---|---|---|
| 现有 Parser 测试语义变化 | 详见 5.2；`bad_text` 参数化集合若包含多对象，期望需更新 | 中 | 实施前逐条检查 `tests/test_project_understanding.py:443-506` 的输入 |
| `dropped` 语义变化 | 合并后未知键来自多个对象，需去重排序；`test_extra_fields_are_ignored` 不直接断言 dropped，风险低 | 低 | 新增 dropped 合并断言 |
| `UnderstandingFormatError` message 变化 | `test_missing_required_section_is_rejected` 断言 `missing in str(caught.value)` | 低 | 保留 section 名于 message |
| GUI 错误文案 | `format` 类错误现在显示 `操作失败（错误码：UnderstandingFormatError）`；若新增 code 会变化 | 中 | 与 Fix-3 GUI 治理同批处理，或本次只加 message 不加 code |
| 8 section 完整性 | 合并后 section 数与条目数应等于实文件（7/7/7/5/6/6/6 + overview） | — | 场景 2 锁定 |
| `reasoning_exhausted` / `truncated` | Parser 不参与——Provider 层在 Parser 前判定失败；本次不改 Provider | 无 | 保持不动 |
| `request_options` 透传 / thinking disabled | 本次不改 service options（若不做方案 B） | 无 | 若做 B 按 Fix-3 方式加默认不传 |
| Fix-4 日志脱敏 | Parser 错误 message 进日志？service 仅在 provider 失败时 `logger.warning("...: %s", code)`；Parser 异常直接抛出，不记录原文 | 无 | 若新增诊断计数，仅记录整数，绝不记录 excerpt |
| 性能 | 多对象扫描 O(文本长度)，13KB 输出无感；超限保护防异常 | 低 | 上限 N=8 与单对象长度上限（可选） |

---

## 八、Unity 扫描预算优化建议（独立议题，不与 Parser 修复混合）

### 8.1 现状（实测事实）

- `ScanBudget.max_total_bytes` 默认 200 MB（`app/core/config.py:39-40`，env `SCAN_MAX_TOTAL_BYTES`；`app/projects/service.py:507-516` 用 Settings 构造）。
- 扫描是**元数据驱动**：每个文件 `stat().st_size` 全额累加（`scanner.py:326-352`），**所有扩展名同等计入字节预算**；`Library/Temp/Obj/...` 由 `DEFAULT_IGNORE_DIRS` 按大小写不敏感排除。
- 实工程 `D:\mon\DFHMI03`：忽略 `Library/Temp/obj` 后仍有 **10,548 文件 / 4,151 MB**；被预算截断在 **431 文件 / 210,247,067 B**（约 210 MB），`budget_hit="bytes"`。
- 字节分布（实测）：`.png 1711MB`、`.psd 828MB`、`.tga 522MB`、`.fbx 340MB`、`.prefab 254MB`、`.exr 136MB`、`.unity 119MB`；**代码+清单类（`.cs`/`.asmdef`/`.json`/`.txt`/`.md`）合计仅 6.8 MB / 885 文件**。
- 因此：约 **99.8% 的字节预算消耗在二进制资产上，而它们对 Understanding 的信息贡献≈0**（scanner 从不打开文件，只贡献扩展名计数/字节数；二进制资产连扩展名计数也不因截断而显著受益——截断发生在扩展名尾部分，`.png` 等常见扩展名早已计入）。
- 另发现：工程根级存在 `.vs`（Visual Studio 缓存）与 `obj`（Unity C# 编译缓存，实测 1 个目录），`obj` 已命中忽略表（大小写不敏感），`.vs` **未被忽略**（若其中有大容量 DB/缓存会占用预算）。`.idea` 不存在。

### 8.2 预算机制本身的问题（设计层）

1. **预算维度错配**：`max_total_bytes` 的目的是“让扫描在合理时间内结束”，但时间预算 `max_seconds=30` 已独立存在且实测 0.16s；字节预算对“元数据 walk”几乎没有时间保护价值，却主导了**内容覆盖**——截断后 context 的 `extension_counts`/`extension_bytes` 是不完整样本，模型据此做判断（本次 overview 就声称“164 asset files”等不完整统计）。
2. **截断点不可预测**：按目录遍历顺序累加，截断位置取决于文件系统枚举顺序；同一工程两次扫描可能覆盖不同子树（本工程第二次执行 T6 使用的是保存的上下文，但重扫会不同）。
3. **无层级**：所有 `project_type` 共用 200 MB 默认；Unity/UE/游戏工程天然有数百 MB 至数 GB 资产，Web/Node 工程 rarely 触及；单值预算要么对小工程过宽，要么对大工程过窄。
4. **忽略表不完整**：`.vs`、`.idea`、`bin`、`DerivedDataCache`（UE）等常见 IDE/引擎缓存未列入（仅 `Library/Temp/Obj/Build/Builds/Logs` 与 JS/Python 目录）。

### 8.3 建议方案（分层，可独立实施）

**建议一（优先级最高）：字节预算按“代码/文档/清单”类别计费，资产计数但不计字节**

- 在 `ScanBudget` 增加 `counted_categories`（如 `{"code","markup","data","docs"}`）或 `byte_budget_excludes`（如 `{"asset"}`）；`scanner.py:326-352` 处对资产类扩展名**只累加文件数/扩展名统计，不累加 `total_bytes` 预算消耗**（`total_bytes` 字段仍保留实际总量用于展示，新增 `budget_bytes` 计量字段）。
- 效果（本工程实测）：预算消耗 ≈ 6.8 MB，10,548 个文件全部枚举，`.cs` 867 个全部计入 → 上下文从“431 文件截断”变为“完整结构统计”，`truncated=False`。
- 风险：`total_bytes` 语义变化需明确（建议新增字段，不改既有字段含义）；`files_scanned` 上限仍需保护（见建议三）。

**建议二：按 `project_type` 设置默认预算（配置层）**

- `Settings` 增 `scan_max_total_bytes_by_type`（如 `{"unity": 512MB, "python": 200MB, "node": 200MB, ...}`），`service._default_scanner` 按工程类型选择；未知类型用 200MB。
- 但这只解决“阈值”，不解决“资产不应主导预算”的错配；建议与建议一**组合**：资产不计费后，Unity 默认 200MB 足够，类型差异化仅作为保护性上限。

**建议三：分层预算 + 明确截断记录**

- 保留四类独立预算（files/bytes/depth/time）；建议一实施后，bytes 预算实际只计量代码/文档/清单，files/depth/time 继续保护异常工程；
- 增加“扫描覆盖账本”：`scanned_categories`（各类别文件数/字节数）、`skipped_asset_bytes`，并在 `ScanResult.to_dict()` / context 中展示，让模型和用户知道“资产未完整计入”。
- 截断时 `error_message` 明确指出“truncated by code-size budget (assets excluded from byte budget)”而非笼统 bytes。

**建议四：补全忽略目录**

- 追加 `.vs`、`.idea`、`bin`、`DerivedDataCache`、`.gradle`、`.cxx`（Unity）、`Intermediate`（UE）等；保持大小写不敏感。
- 建议先以**只读检查**确认工程内是否存在（本工程 `.vs` 存在、`obj` 已被 `Obj` 覆盖）。

**建议五：不改变“从不打开文件”的安全契约**

- 以上均为元数据层元数据改动；不引入文件内容读取、不改变路径逃逸检查、不改变错误记录策略。

### 8.4 预算建议与 Parser 修复的关系

两者**完全独立**：Parser 修复只影响 Understanding 的解析层；扫描预算影响 context 完整性。建议**分开提交**（Parser 修复为一个 Fix，预算策略为配置/扫描层改动，各自独立测试与验收）。本报告仅提出建议，本轮不实施。

---

## 九、最小实施计划（建议给 ChatGPT 审查，本轮不执行）

### 阶段一：Parser 多对象安全合并（主体，必须）

1. **前置检查（只读）**：逐一核对 `tests/test_project_understanding.py` 中 `bad_text` 参数化与现有 parser 相关断言，确认哪些输入含多对象；列出需调整的期望（不修改测试，只形成清单）。
2. **实现**：`parser.py` 增加 `_split_objects(text) -> list[dict]`（基于 `_balanced_object` 推进，跳过空白/围栏/散文，非法对象即失败）与 `_merge_objects(objects) -> dict`（已知键唯一或同值；冲突报错；未知键入 dropped）。`parse_understanding` 改为：split → merge → **原内容校验一字不改**。
3. **错误信息**：新增“模型以 N 个 JSON 对象作答”与冲突键的描述；`excerpt` 仍 200 字符。
4. **测试**：新增 `tests/test_understanding_parser_multi_object.py`，覆盖第六节 16 个场景（其中场景 2 使用 `raw_answer.txt` 的脱敏副本作 fixture）。
5. **回归**：全量 `pytest -q`，期望既有 754 passed 不变 + 新增测试全绿；特别关注 `test_project_understanding.py` 全部、`test_ui_*`、`test_project_understanding` 的 provider 相关项。

### 阶段二：Prompt 强约束（辅助，可与阶段一同批）

1. `_INSTRUCTIONS` OUTPUT 段：`overview` 必须是字符串；全文**恰好一个** JSON 对象；给出一个“overview 被写成对象是错误”的反例；`PROMPT_VERSION` → `1.1`。
2. 测试：断言 prompt 含关键约束句（字符串包含即可），不依赖真实模型。

### 阶段三（可选，需真实调用验证后）：`response_format=json_object`

1. 仅在阶段一/二上线并**经一次受控真实调用验证**（获得授权后）再评估是否默认开启；
2. 按 Fix-3 的方式加白名单与测试替身兼容；若 DeepSeek 返回 400，则回退（不默认开启）。

### 阶段四：Unity 扫描预算优化（独立，另开 Fix）

- 按第八节建议一/三/四实施，先做只读影响评估（现有 scanner 测试中是否有断言精确 `total_bytes`/`budget_hit="bytes"` 的数学关系），再改。

### 验收门槛（每阶段）

- 不改受保护文件；不调用真实 API（阶段一/二/四全部离线）；不写生产库；
- 提交前执行全部检查（`git diff --check`、全量测试、受保护 SHA1），提交信息按既有规范；
- 阶段三只能在获得授权并记录 token 消耗后进行。

---

## 附录：本轮操作记录

- 只读分析：读取 `parser.py`、`prompts.py`、`models.py`、`exceptions.py`、`service.py`、`scanner.py`、`config.py`、`context_builder.py`、`presenters.py`、`understanding_page.py`、`test_project_understanding.py`、`test_fix4_exception_log_safety.py`、`deepseek_provider.py`、验收脚本与两份验收报告
- 离线重放：在临时目录执行分析脚本（`-I` 隔离运行），对 `raw_answer.txt` 做逐行解析、字段枚举、交叉分析、合并模拟、生产 `parse_understanding` 重放；对 `D:\mon\DFHMI03` 只做 `os.walk`+`stat` 元数据统计（未打开任何文件、未写入工程目录）
- **未**调用任何 AI API；**未**访问或写入 `data/ai_dev_hub.db`；**未**修改本仓库任何文件（本报告为新增未跟踪文件）；**未**执行 git add/commit/push/reset/clean
- 原始 JSON 保持原样（`raw_answer.txt` 13,736 字节 / 1 个换行，SHA1 未变，未覆盖）
- 三个既有未跟踪验收文件保留：`docs/reports/REAL_UNITY_HMI_ACCEPTANCE.md`、`docs/reports/REAL_UNITY_HMI_RUN.json`、`docs/reports/FIX3_FIX4_FINAL_ACCEPTANCE.md`；受保护文件 `docs/reports/P1_4_A_COMMIT_FINAL_REVIEW_BUNDLE.md`、`启动 AI Dev Hub.bat` 未改动

本报告为新增未跟踪文件，**未 git add、未提交、未推送**，是否纳入后续提交由 ChatGPT 审查决定。
