# P1 真实 Unity HMI 项目验收报告

- 日期：2026-11-10
- 代码基线：`91017f2`（`fix(ai): complete understanding controls and secure provider errors`，Fix-3 + Fix-4 合并提交）
- 验收对象：真实 Unity HMI 工程 `D:\mon\DFHMI03`（Unity 2022.3.55f1c1、URP、Cinemachine、867 个 C# 文件、约 10489 个 Assets 文件、Git 仓库 `origin/dev`）
- 执行方式：脚本 `scripts/real_unity_hmi_acceptance.py`（未跟踪新增，未提交）驱动真实 Service 全链路；所有写操作落在 **生产库的临时副本** 上，生产库 `data/ai_dev_hub.db` 全程只读（`mode=ro` URI 校验 + 前后 SHA1 对比）
- 原始数据：`docs/reports/REAL_UNITY_HMI_RUN.json`（未跟踪新增，未提交）

---

## T1 添加项目 ✅

- `ProjectService.register_project("D:/mon/DFHMI03")` 成功，project_id=2（副本库），name=DFHMI03
- `project_type` 注册时为 `unknown`（由后续 stack 检测刷新为 `unity`）
- 耗时 0.03s

## T2 项目扫描 ⚠️（功能正常，预算截断）

- 状态 `truncated`：431 个文件、210,247,067 bytes（约 210 MB）
- 原因：`scan_max_total_bytes` 默认 200 MB 被 Unity 资源击穿（`error_message: "scan truncated by bytes budget"`）
- `Library`（9 万文件）正确排除；Assets 下大型 FBX/贴图仍超预算——**真实 Unity 项目的预期行为**（预算机制本身按设计工作），但上下文因此缺失了大量资源信息
- 耗时 0.16s（增量目录枚举）

## T3 技术栈识别 ✅

识别出单一 Unity 栈，置信度 1.0，证据充分：

| 字段 | 值 |
|---|---|
| kind | `unity` |
| language | C# |
| framework | Unity 2022.3.55f1c1 |
| package_manager | unity-package-manager |
| evidence | `Assets`、`Packages/manifest.json`、`ProjectSettings`、`ProjectSettings/ProjectVersion.txt` |

## T4 Git 分析 ✅

- 分支 `dev`、HEAD `661d149…`、dirty（25 modified / 0 added / 0 deleted / 14 untracked）
- ahead 0 / behind 2，upstream `origin/dev`
- remote `https://codeup.aliyun.com/…/DFHMI03.git`（含清洗后的 URL 入库）
- snapshot 落库成功（副本库）
- 耗时 0.91s

## T5 Context 构建 ✅

- completeness `partial`；sources：project/profile/git/structure/stack 全 `read`，仅 `knowledge` 为 `absent`（该工程从未录入 Knowledge，属正常状态，非读取失败）
- knowledge_completeness `complete`（结构信息完整）
- context JSON 12,399 字符；schema 1.0
- 警告仅 `read: knowledge is not stored`

## T6 AI Understanding ❌（模型层成功，解析失败——真实发现）

三次真实 API 调用（验收消耗，非测试自动化）：

| 次序 | prompt_tokens | completion_tokens | reasoning_tokens | finish_reason | HTTP | 结果 |
|---|---|---|---|---|---|---|
| 1 | 5532 | 3247 | None | stop | 200 | Parser 失败 |
| 2 | 5532 | 2971 | None | stop | 200 | Parser 失败 |
| 3 | 5532 | 2971 | None | stop | 200 | Parser 失败（保留 raw dump 复现） |

**Fix-3/Fix-4 修复效果全部确认生效**：

1. **thinking disabled** ✅ 日志 `thinking=disabled`，`reasoning_tokens=None` —— 修复前同工程规模下 7638/8000 全耗在推理、`finish_reason=length`；现在 0 推理、`stop` 正常结束
2. **request_options 透传** ✅ Provider 正确收到 `{"thinking":{"type":"disabled"}}`（否则日志不会显示 `thinking=disabled`）
3. **max_tokens 一致性** ✅ 请求 8000，实际用量 2971/3247 远低于上限
4. **finish_reason 分类** ✅ `stop` → success（非截断）
5. **reasoning_exhausted** ✅ 未触发（thinking 已禁用，按设计不出现）
6. **截断≠成功** ✅ 模型成功但解析拒绝半成品：`UnderstandingFormatError` 抛出，没有任何半填充结果
7. **日志安全** ✅ 验收日志仅两行（SDK 初始化警告 + usage 元数据），全部 6 类敏感片段（API key 长度 35、Bearer、Authorization、api_key=、sk-）零泄露
8. **sections 完整性**：**未能验证**——解析失败（见问题 1）
9. **Context/Knowledge 完整度** ✅ partial/knowledge absent 合理（见 T5）
10. **生产库只读** ✅ 前/后 SHA1 一致 `79e77cb17af06e9b3cc999c1431e8763161a4ea9`，行数前后一致（projects=1），副本操作未污染生产库

### 发现的问题

**问题 1（真实缺陷）：模型偶发输出“两个换行分隔的 JSON 对象”，Parser 只取第一个导致失败**

- 复现步骤：
  1. 基线 `91017f2`，运行 `python scripts/real_unity_hmi_acceptance.py --project D:\mon\DFHMI03 --understand --dump-raw --keep`
  2. T6 抛 `UnderstandingFormatError: the model answer is missing section 'technical_stack_analysis'`
  3. 检查 raw dump：答案由两行组成——第 1 行 `{"overview":…, "evidence":…, "basis":…}`（把 overview 当成了独立条目），第 2 行 `{"technical_stack_analysis":…, "architecture":…, "core_modules":…, …}`（完整 7 分节）
  4. `_balanced_object` 只提取第一个平衡对象，丢掉了第 2 行的全部 sections
- 三次调用全部以同一形态失败 → 对该工程上下文，deepseek-flash 在 thinking disabled 下**稳定**输出这种分裂形态
- 归类：P1.5-A Parser 契约健壮性问题（Prompt 未严格强制"单一 JSON 对象"、Parser 未处理多对象答案）。**不是 Fix-3/Fix-4 回归**——修复前该场景根本到不了解析阶段（截断即失败）
- 按约束“不修改源代码/测试”，本次只登记不修

**问题 2（观察）：大资源 Unity 工程触发扫描字节预算截断**

- 210 MB > 200 MB 默认预算。预算机制按设计工作（truncated=true、error_message 明确），但上下文丢失大半资源信息。属配置/预算策略议题，建议在 Fix-5 一并评估（如按 project_type 提高预算或跳过二进制资源计数）。

### 耗时与模型信息

- 实际模型：`deepseek-flash`（transport `http`；SDK 不可用为已知遗留，日志仅记 "SDK transport initialization failed" 无细节）
- T6 单次耗时 18–32s
- prompt_cache：640 hit / 4892 miss（第三轮）

### 数据与文件状态

- 生产 DB：SHA1 `79e77cb17af06e9b3cc999c1431e8763161a4ea9`（前后一致，只读验证通过）
- 生产日志 `logs/ai_dev_hub.log`：验收期间未增长（17:00:52 后无写入；验收日志写在临时目录）
- 新增未跟踪文件：`scripts/real_unity_hmi_acceptance.py`、`docs/reports/REAL_UNITY_HMI_RUN.json`、本报告
- 未提交、未推送；受保护文件 SHA1 不变

---

## 结论与建议

**Fix-3 / Fix-4 的十个重点验证项中九项通过，一项（sections 完整性）因问题 1 无法验证。**

- Fix-3 的核心修复（thinking disabled 消除截断、request_options 正确透传、stop 分类）在真实 Unity HMI 工程上**实测有效**
- Fix-4 的日志安全（零泄露）在真实调用中**实测有效**
- 生产库只读保护**实测有效**

**建议：**
1. P1 阶段按“有条件通过”关闭：Fix-3/Fix-4 修复本身已验证，但真实链路存在 Parser 契约缺口（问题 1）。
2. 问题 1 建议作为 **Fix-5 首位事项**：Parser 支持合并/选取多个 JSON 对象（或 Prompt 增加"输出恰好一个 JSON 对象"强约束 + `response_format=json_object`，后者已在 Fix-3 风险清单登记）。
3. 问题 2 与 Fix-5 的扫描预算策略一起评估。
4. 本验收不消耗后续验证额度：问题 1 复现不依赖新 API 调用（已有 raw dump 可离线复现）。
