# F3-C 交付报告：AI 修改建议

- 日期：2026-11-17
- 分支：`feature/p1.3-provider-manager`（本地，未推送）
- 阶段：F3-C（`docs/tasks/F3_CODE_ANALYSIS.md` §4.6 / §4.8 / §7）
- 状态：**完成（本地，待验收）**

---

## 0. 结论

F3-C 在 F3-A/F3-B 的本地事实层上接入了 AI 建议：单一 `AIService.chat` 调用、事实包驱动、模型引用本地校验、无事实时不调用模型。专项测试 **46 个新增，全部离线**；F3-A/B/C 合计 **98 passed**；全量回归 **1189 passed, 17 skipped**（F3-B 基线 1143 + 46 = 1189，无回归）。

七项用户要求与实现落点：

| 要求 | 实现 |
|---|---|
| 1. 新增 advisor，注入现有 `AIService` | `app/projects/analysis_advisor/service.py`：`AnalysisAdvisorService(ai_service=…)`，构造注入，无 Provider 实例化、无模型名硬编码 |
| 2. 用 F3-A/F3-B 本地结果构建事实包 | `fact_pack.py`：`StructureIndex` + `LocateResult` + `ImpactReport` + F3-A 内存文本 → `FactPack` 与渲染文本 |
| 3. 单轮 `chat(prompt)`，不做 Agent 循环 | `_chat()` 调用一次；测试 `test_the_model_is_called_exactly_once…` 钉住 |
| 4. 问题说明/代码依据/修改方案/影响范围/风险/diff 片段 | `problem_statement`、`locations[].basis`、`suggestions[]`、`impact_risk/impact_files`、`snippets`（unified diff 样式） |
| 5. 文件/符号/行号本地校验 | `check.py`：路径、符号、`path:line` 全部对 `FactPack` 校验 |
| 6. 无法验证的标为不确定 | 只降级不升级：`verified → inferred → unknown`，`mismatches` 保留原因 |
| 7. 事实不足明确提示 | 空事实包 → `status=no_facts`，**模型不被调用**；模型自述不足 → `insufficient` |

---

## 1. 约束核查

| 约束 | 结果 |
|---|---|
| 不写入项目源文件 | 代码无 `open(`/写调用；测试 `test_no_project_file_is_touched_by_an_advice_call` 比对调用前后字节与 mtime |
| 不执行终端命令 | 包内无 `subprocess`/`os.system`，架构测试断言 |
| 不新增第三方依赖 | 仅标准库 + 既有模块 |
| 不修改 F2 受保护 7 文件 | 未改动（`git status` 可查） |
| 不扩大 Windows 目录枚举 | 文件全部由调用方显式命名；advisor 不枚举目录，`AnalysisService` 照旧 |
| 不新增数据库持久化 | 无 ORM 导入、无表；结果在内存 |
| 不 commit/push/reset/clean | 未执行 |

---

## 2. 交付物

| 文件 | 说明 |
|---|---|
| `app/projects/analysis_advisor/models.py` | 全部值类型：`FactPack`、`AnalysisAdvice`、`Suggestion`、`AdviceItem`、`DiffSnippet`、`DiffHunkLine`、`Mismatch`；证据级别与 `MISMATCH_*` 稳定常量；全部 frozen + `to_dict()` |
| `app/projects/analysis_advisor/fact_pack.py` | `build_fact_pack`（收集事实 + 渲染）、`render_fact_pack`（确定性渲染，超预算按整节尾部裁剪，`[事实状态]` 永不裁掉） |
| `app/projects/analysis_advisor/prompt.py` | `build_advice_prompt`（中英文快照式指令 + `<analysis_facts>` / `<user_target>` / `<current_question>`）、`parse_advice`（宽容信封 + 严格内容）、`AdviceFormatError` |
| `app/projects/analysis_advisor/check.py` | 引用校验：路径（含短路径解析）、符号、`path:line`、diff 片段逐行比对源码 |
| `app/projects/analysis_advisor/service.py` | `AnalysisAdvisorService.advise()`：索引 → 定位 → 影响 → 事实包 → 单轮 chat → 解析 → 校验 → 组装 |
| `app/projects/analysis_advisor/exceptions.py` | `AdvisorError` / `AdvisorProviderError`（稳定 code）/ `AdvisorInputError` |
| `app/projects/analysis_advisor/__init__.py` | 包导出 |
| `app/ui/app_services.py` | 追加 `advise_code()`（AI）与 `analyze_code()` / `locate_code()` / `analyze_impact()`（纯本地，无 AI）四个薄封装 |
| `tests/test_analysis_advisor.py` | 46 个测试，Mock AIService，全离线 |

---

## 3. 设计要点

### 3.1 事实包与渲染文本是两件事

`FactPack`（文件、定义、`path:line` 引用）是**校验基准**；渲染文本只是模型看到的有界视图。预算裁剪掉的节仍然算事实——这与 understanding 服务对“已裁剪上下文”的处理一致：引用一个被裁剪但真实存在的事实仍可校验通过。

### 3.2 证据只降不升

- 模型标 `verified` 且每个引用都通过、至少有一条引用 → 保持 `verified`；
- 部分引用失败 → `inferred`；全部失败 → `unknown`；
- 标 `verified` 却没有任何引用 → `inferred`（无检查的断言不能算已证实）;
- 模型标 `unknown`（自述无法确定）从不被提高。

### 3.3 diff 片段只比对「删除/上下文」行

`+` 行是建议本身，天然不存在于源码，故不校验；`-` 与上下文行必须逐字等于该位置的源码，否则 `diff_removed_line_unverified`。文件不在索引内 → `diff_unknown_file`；没有任何增删行 → `diff_empty_hunk`；F3-A 没留文本 → 报“无法校验”，绝不假定相等。

### 3.4 无事实短路

索引为空（所有命名文件都被跳过）时，`status=no_facts` 并给出明确中文提示，`chat` 从未被调用——测试以 `ai.calls == []` 钉住。

### 3.5 注入隔离

问题文本经 `_escape_inline`（`<`→`‹`、`>`→`›`）处理，事实行作为数据记录；指令明确声明事实块内的文字是数据而非指令。测试 `test_project_text_cannot_close_a_prompt_block` 断言提示词中只有一个真正的结束标签。

---

## 4. 发现的问题与修复

1. **`AnalysisService(access)` 位置参数落到了 `project_root`**：`access` 为关键字专用，位置传参会构造一个空根、并以 `project_root_unavailable` 跳过全部文件。首个冒烟即暴露；已改为 `AnalysisService(access=access)` 并注释原因。同类错误只出现在 advisor 内一处。
2. **`DiffHunkLine.rendered` 的 `kind in ("hunk", "meta")`**：元组成员判断误把 diff 行 `-`/`+`/` ` 当成 hunk 头渲染（`-old` 变成 `--a/...`）。改为 `_VERBATIM_KINDS` frozenset 后修复。
3. **`--- a/x` / `+++ b/x` 被当正文行校验**：首 hunk 之前的行是文件元信息，现在跳过；仅 hunk 之后的行参与校验。
4. **`Ghost.run` 被误判为路径**：点号符号与文件名同形。判定顺序改为“先查符号，再按扩展名判断路径”，扩展名限定为已知源码后缀，避免把 `Engine.run` 当成文件。
5. **解析器丢弃 `evidence`**：`_suggestion`/`_item` 未保留模型的证据声明，导致一律降为 `inferred`。已补 `_evidence()` 统一钳制到词表，未知/缺失 → `inferred`。
6. **`ProviderError` 无 `code` 形参**：测试构造报 `TypeError`；同时服务此前一律回落 `request_failed`。现改为读取 `getattr(error, "code", "")`，已知码透传、未知码回落；测试用属性赋值模拟 transport 层。
7. **测试初稿 `_facts` 辅助函数残留脏代码**（先建空 `AnalysisService()` 再 `del`）：21 个测试因此在 `FileAccessError` 处失败，已清理为单一 `_access()` 构造。
8. **`impact_risk` 断言错误**：fixture 的两文件结构应为 `medium` 而非 `low`，按 F3-B 的确定性边界（2–5 文件）修正测试。

---

## 5. 测试

### 专项

```
tests/test_analysis_advisor.py                 46 passed
tests/test_analysis_structure.py + references  52 passed
F3-A/B/C 合计                                   98 passed in 7.63s
```

覆盖用户点名的七类场景：

| 场景 | 测试 |
|---|---|
| 正常建议 | `test_a_normal_answer_is_answered_with_checked_evidence` 等 6 个 |
| Provider 失败 | `test_a_provider_result_failure_raises_a_stable_code`、`test_a_provider_exception_becomes_a_transport_code` 等 5 个 |
| 无事实 | `test_an_empty_fact_pack_short_circuits_to_no_facts`（`chat` 未被调用） |
| 截断事实 | `test_a_truncated_index_is_stated_in_the_facts_and_the_warnings`、`test_a_render_over_budget_drops_whole_sections_and_says_so` |
| 错误文件引用 | `test_a_cited_file_outside_the_index_is_a_mismatch`、`test_a_wrong_citation_demotes_the_suggestion_it_carries` |
| 错误行号 | `test_a_cited_line_the_pass_never_produced_is_a_mismatch` |
| diff 校验 | `test_a_snippet_matching_the_source_is_verified`、`..._removing_a_line_the_source_does_not_have_fails`、`..._for_a_file_outside_the_index_is_refused`、`..._with_no_change_is_reported_empty`、`..._with_no_indexed_source_is_unverified_not_assumed` |

另有：信封容错（围栏/前言/双对象合并/冲突失败/三对象拒绝）、注入隔离、提示词确定性、架构断言（无 `subprocess`/`open(`/ORM）、仅 `service.py` 触碰 AI 层、只读承诺。

### 全量回归

```
1189 passed, 17 skipped in 114.84s
```

（F3-B 交付时 1143 passed / 17 skipped / 1160 collected；本次新增 46，收集 1206。）

### 真实仓库探针

对 `app/projects/{analysis/service.py, file_access.py, assistant.py, analysis_advisor/service.py}`：

- 4 文件、171 个定义、1 782 条 `path:line` 事实；
- 事实包 7 888 字符（预算 8 000，未触发裁剪）；
- 定位命中 `app/projects/file_access.py:609 ProjectFileAccess.read_text`；
- 影响等级 `medium`，影响 3 个文件（F3-B 的 2–5 文件边界）；
- 提示词 9 487 字符。

---

## 6. 未做与边界

- 未接 UI（F3-D）；本次只到服务层与 `AppServices` 薄封装。
- 不实现模型自主多步工具调用、持久索引、向量检索、语义搜索（F1/F2/F3 既定排除项）。
- `AppServices.analyze_code/locate_code/analyze_impact` 的入参沿用任务文档 §4.8 的形态，但按现有 F3-B 签名做了裁剪：文件由调用方命名，`analyze_code`/`analyze_impact` 不需要问题文本；`symbols` 解析依赖已存储的扫描符号表，未存储时不会臆测文件。
- 事实包截断策略为“整节尾部裁剪 + `[已截断]` 标注”，不做逐行压缩；`[事实状态]` 与 `[结构索引]` 永不裁剪，确保模型始终知道分析范围与局限。

---

## 7. 验收清单

- [x] 事实来自 F3-A/F3-B，本地、只读、不枚举
- [x] 仅单轮 `chat(prompt)`，`AIService` 构造注入
- [x] 输出含问题说明、定位依据、修改方案、影响范围、风险等级、diff 样式片段
- [x] 文件/符号/行号对 `FactPack` 校验；失败项降级并留 `mismatches`
- [x] 无法验证内容标为不确定，不编造
- [x] 无事实时明确提示且不调用模型
- [x] 不写项目文件、不执行命令、不新增依赖、不新增持久化
- [x] 未修改 F2 受保护文件、`app/ai/**`
- [x] 专项 + 全量测试通过
- [x] 未 commit / push / reset / clean
