# 阶段三：真实 Unity HMI 项目 Understanding 复测报告

- 日期：2026-11-10
- 代码基线：`91017f2`（`fix(ai): complete understanding controls and secure provider errors`）+ 阶段一/二未提交改动（Parser 多对象合并、Prompt 1.1）
- 分支：`feature/p1.3-provider-manager`（未提交、未推送）
- 验收对象：真实 Unity HMI 工程 `D:\mon\DFHMI03`（Unity 2022.3.55f1c1、C#、URP、branch `dev`、HEAD `661d149c…`）
- 执行方式：全新脚本 `run_retest.py`（位于临时目录，不入库）驱动真实 `AppServices` 全链路；数据库写操作只在**生产库临时副本**上进行，生产库全程只读（`mode=ro` 指纹校验）；日志写临时目录；Unity 工程只读（运行前后 `git status --porcelain` 逐行对比）
- 真实调用次数：**1 次**，无重试
- 原始结果：
  - `docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RUN.json`（21,901 字节，SHA1 `ab6da693bd8d97af6de5ab2d7708a8d66be7abf6`）
  - `docs/reports/REAL_UNITY_HMI_UNDERSTANDING_RETEST_RAW_ANSWER.txt`（10,175 字节，SHA1 `13af52951d4ba2d12cfb7e8bbadfc94949d28e1f`，模型原始回答，一字未改）

---

## 1. 执行前检查

| 检查项 | 结果 |
|---|---|
| HEAD | `91017f2` ✅ 未变 |
| 分支 | `feature/p1.3-provider-manager` ✅ 未变 |
| 阶段一/二改动 | `parser.py` / `prompts.py` / `service.py` 已修改（M），新增测试与 fixture 存在 ✅ |
| 原始 `raw_answer.txt` | SHA1 `7ce48e01…` ✅ 未变 |
| 历史故障 fixture | SHA1 `7ce48e01…` ✅ 与要求一致 |
| 生产数据库 | SHA1 `79e77cb1…` ✅ 与此前记录一致 |
| 原始验收文件 / 诊断报告 / 受保护文件 | 全部存在且 SHA1 未变 ✅ |
| `logs/ai_dev_hub.log` | **SHA1 由 `9c312712…` 变为 `8df5975f…`** ⚠️ 见下方说明 |

### 1.1 生产日志 SHA1 差异说明（唯一异常项，非本任务写入）

在 17:00:52 – 18:32:13 之间，用户侧另有一个 GUI 实例（17:49:20 启动）在运行，于 18:32:13 发起过一次真实理解调用（`prompt_tokens=2957`，对应生产库中另一项目，非 DFHMI03）。我全程未启动 GUI、未调用 API；生产库 SHA1 同时段未变。该进程启动于本任务 Parser 修改落地之前，运行的是旧代码。这一项不属于"必须一致"清单（清单只要求生产库与原始验收资料一致，二者均通过），故继续执行，在此如实登记，不自行处理该进程。

### 1.2 配置确认

| 项 | 值 |
|---|---|
| 默认模型 | `deepseek-flash`（provider `deepseek`）——与历史验收一致，未更换 |
| API key | 从仓库 `.env` 加载，长度 35（密钥本身未打印、未写入任何产物） |
| `base_url` | `https://api.deepseek.com` |
| Understanding 参数 | `max_tokens=8000`、`temperature=0.2`、`thinking={"type":"disabled"}` |
| Prompt 版本 | 期望 `1.1` |

---

## 2. 数据安全

| 检查 | 结果 |
|---|---|
| 生产数据库 SHA1 前 → 后 | `79e77cb17af06e9b3cc999c1431e8763161a4ea9` → 同值 ✅ |
| DB 写入 | 全部发生在临时副本 `ai_dev_hub_copy.db` |
| 日志 | 只写临时目录 `logs/retest.log` |
| Unity 工程 `git status --porcelain` 前 → 后 | 39 行（25 M / 14 ??）、HEAD `661d149c…`，前后逐行一致 ✅ |
| Unity 工程文件写入 | 无（scanner / stack detector 只做 `os.walk`+`stat`；git 调用 stdin 关闭、只读命令） |
| 原验收文件 / 诊断报告 / 受保护文件 | SHA1 全部未变 ✅ |
| 敏感信息泄露 | 临时日志扫描 6 类片段（API key、`Bearer`、`Authorization`、`authorization`、`api_key=`、`sk-`）：**0 泄露** ✅ |

> 注：`REAL_UNITY_HMI_UNDERSTANDING_RETEST_RUN.json` 中出现的字符串 `"sk-"` 是上述扫描的**被测片段标记**，不含任何密钥值。

---

## 3. 逐项验收

### 3.1 项目注册 T1 ✅

副本库中注册成功，project_id=2，name `DFHMI03`。

### 3.2 项目扫描 T2 ⚠️ 不完整（如实报告）

| 项 | 值 |
|---|---|
| 状态 | `truncated` |
| 文件数 | 431 |
| 字节数 | 210,247,067（约 210 MB） |
| 截断原因 | `scan truncated by bytes budget` |
| 耗时 | 0.19s |

与上一次验收完全一致。按任务要求**未修改 scanner、未提高预算**。这意味着本轮上下文是**局部扫描结果**：`.cs` 仅 3 个（工程实际 867 个），`manifest_files=[]`（`Packages/manifest.json` 存在但未被收录摘要），`entry_files=[]`。下文的内容质量评估在此前提下进行。

### 3.3 技术栈识别 T3 ✅

单一 Unity 栈，置信度 1.0：`kind=unity`、`language=C#`、`version=2022.3.55f1c1`、`package_manager=unity-package-manager`，证据 `Assets`、`Packages/manifest.json`、`ProjectSettings`、`ProjectSettings/ProjectVersion.txt`。

### 3.4 Git 上下文 T4 ✅

branch `dev`、HEAD `661d149c140ff372e8564c16958fecd19a8155d0`、dirty（25 modified / 0 added / 0 deleted / 14 untracked）、ahead 0 / behind 2、upstream `origin/dev`；remote 已保存（报告只记 `remote_url_present: true`，未输出 URL）。

### 3.5 项目上下文 T5 ✅ / 部分

completeness `partial`；sources：project/profile/git/structure/stack 均 `read`，`knowledge` 为 `absent`（工程从未录入 Knowledge，属正常状态）；警告仅 `read: knowledge is not stored`；context 12,399 字符，schema 1.0。

### 3.6 模型调用 ✅

| 项 | 值 |
|---|---|
| 模型 | `deepseek-flash`（provider `deepseek`，transport `http`） |
| HTTP | 200 |
| `finish_reason` | `stop` |
| `success` | True |
| 耗时 | provider 13.84s / 全链路 14.64s |
| prompt_tokens | 5,698（cache hit 384 / miss 5,314） |
| completion_tokens | 2,744（`total_tokens` 8,442，远低于 8,000 上限的 completion 部分） |
| **reasoning_tokens** | **unavailable**（响应中无 `completion_tokens_details`，日志记为 `None`）——**不记为 0** |
| thinking | disabled（请求参数 `{"thinking":{"type":"disabled"}}` 实际生效，日志 `thinking=disabled`） |
| Prompt 版本 | `1.1` ✅ **新 Prompt 实际生效** |
| prompt_chars | 16,895 |

### 3.7 原始回答结构 ✅ 单一对象

| 项 | 值 |
|---|---|
| 字节 / 字符 | 10,175 B / 10,151 chars（UTF-8） |
| 行数 | **1**（无换行） |
| 首 / 尾 | `{"overview": "DFHMI03 is a Unity 2022.3.…` / `…missing_sources = [knowledge]"]}]}` |
| 围栏 / 散文 | 无 |
| 顶层对象数 | **1**（括号配对扫描确认） |
| 顶层键 | 8 个，与契约完全一致：`overview`、`technical_stack_analysis`、`architecture`、`core_modules`、`dependencies`、`project_status`、`risks`、`recommendations` |
| 多余键 | 无（`dropped = []`） |

**对比上次**：历史上同一工程连续三次均输出"overview 条目对象 + 7 section 对象"的两对象分裂形态。本轮 Prompt 1.1 一次即得到合规单对象，**分裂形态未复现**。注意：这是一次观测，不能据此断言 1.1 已根治模型的分裂倾向；本轮成功不依赖这一点——Parser 的多对象合并已由离线测试（含真实故障 fixture）独立锁定。

### 3.8 Parser 结果 ✅

`object_count=1`，`merge_notes=[]`，`dropped=[]`。走原单对象路径，未触发合并；历史故障形态的处理由 `tests/test_understanding_parser_multi_object.py` 离线覆盖（含原始 raw 复现）。

### 3.9 四个必填 section ✅

| 必填 section | 存在 |
|---|---|
| `overview` | ✅ 字符串，544 字符 |
| `technical_stack_analysis` | ✅ list，6 条 |
| `architecture` | ✅ list，6 条 |
| `project_status` | ✅ list，5 条 |

### 3.10 七个 Understanding section 条目数（以本次真实输出为准）

| Section | 条目数 |
|---|---|
| `technical_stack_analysis` | 6 |
| `architecture` | 6 |
| `core_modules` | 5 |
| `dependencies` | 4 |
| `project_status` | 5 |
| `risks` | 5 |
| `recommendations` | 5 |
| **合计** | **36** |

（overview 单独为 1 段文本，不计入条目数。与上一轮 44 条不同的原因是：本轮模型输出内容本身不同，属正常的模型输出差异，不是解析丢失。）

### 3.11 最终组装 ✅

`ProjectUnderstandingResult` 组装成功，`to_json()` 可序列化、可 `from_json()` 回读；evidence 分布（经 `CitationCheck` 降级后）：`detected 4`、`inferred 30`、`unknown 2`，无 `knowledge`（工程无知识条目，符合预期）。`context_completeness=partial`、`knowledge_completeness=complete`、`context_warnings=['read: knowledge is not stored']`。

---

## 4. 内容质量（人工检查）

模型对工程自身的定位（"3D 交互/可视化应用"）停留在可推断层面，且明确说明**项目目的、问题与核心目标无法从现有上下文确定**（无 README 内容、无知识条目、description 为 null）——这点是准确的，没有编造。

逐项核实了模型引用的依据是否真实存在于发给模型的上下文中（`directory_tree`、`extension_counts`、`extension_bytes`、Git 快照）：

| 模型引用 | 上下文中是否存在 |
|---|---|
| `Assets/AIRIn`、`Assets/AIROut`、`Assets/CollectedRes`、`Assets/Scenes`、`Assets/Script`、`Assets/Editor`、`Assets/Plugins` | ✅ 均在 `directory_tree` |
| `UserSettings`、`DFHMI03.sln`、`Assembly-CSharp.csproj`、`AmplifyShaderEditor.csproj` | ✅ 在 `directory_tree` 的根/文件列表 |
| `DesktopCombine`、`DrivingModeScene`、`UniversalRenderPipelineGlobalSettings.asset`、`.lighting` 文件 | ✅ 在 `directory_tree` |
| `CatchFish.cs`、`CustomTimeMultiSlotController.cs`、`MaterialParameterController.cs` | ✅ 在 `directory_tree` |
| `.png 80,324,319` / `.unity 93,033,770` / `.psd 7,816,153` / `.db 15,360,000` 字节 | ✅ 与 `extension_bytes` 完全一致 |
| `README.md` 11 字节 | ✅ 实测 `D:\mon\DFHMI03\README.md` 为 11 字节 |
| `.cs=3`、`.csproj=5`、`.shader=11`、`.shadergraph=1`、`.hlsl=1` | ✅ 与 `extension_counts` 一致 |
| Git：dev / 25 modified / 14 untracked / behind 2 | ✅ 与 T4 快照一致 |

**结论**：所有被标为 `detected`/`inferred` 的具体依据都能在上下文中找到，**未发现编造目录、模块或数值**。模型还主动指出了扫描截断导致 `.cs=3` 不可信、`manifest_files=[]` 导致无法列出依赖版本，属于对不完整上下文的正确表述。

**质量瑕疵（不影响验收通过，记录备查）**：
1. `dependencies` 第 2 条标 `detected` 并引用 `Packages/manifest.json`，但上下文中 `manifest_files=[]`、manifest 内容未收录；`CitationCheck` 对 `detected` 只校验 basis 是否命中已收集的事实名（`Packages/manifest.json` 作为技术栈证据文件存在），不会拦下"实际未读取"的情况。这一条的证据等级偏高，建议后续评估 `CitationCheck` 是否应区分"文件被识别"与"内容被读取"。
2. 原始回答为单行 UTF-8 JSON，中文资产名在文件读取时显示正常（`黄鹤楼` 等）；上述终端输出中的乱码属于终端编码，不是数据问题。

---

## 5. 失败与限制

- **扫描不完整（P1 遗留问题，非本轮引入）**：210 MB > 200 MB 默认预算导致 431/10,548 文件被扫描、`.cs` 仅 3/867。本轮理解结果因而**不能视为对完整工程的结论**，模型已在 overview 与 risks 中自行声明该限制。按任务要求未修改 scanner。
- **reasoning_tokens 不可用**：响应未返回该字段，按"unavailable"记录，不当作 0。
- **Prompt 1.1 效果只有一次样本**：模型本轮恰好输出单对象，不能证明 Prompt 已消除分裂概率；Parser 的兜底才是确定性保障。
- 本报告不对模型内容做事实性背书，只核验其依据是否出自上下文。

## 6. 与上次验收（`REAL_UNITY_HMI_ACCEPTANCE.md`）的差异

| 项 | 上次（基线 `91017f2`） | 本次（+阶段一/二） |
|---|---|---|
| T6 结果 | ❌ 三次调用均 `UnderstandingFormatError`（缺 section） | ✅ 一次调用成功，组装完整 |
| 原始回答形态 | 两个顶层 JSON 对象（分裂） | 一个顶层 JSON 对象 |
| Prompt 版本 | 1.0 | 1.1 |
| prompt_tokens | 5,532 | 5,698 |
| completion_tokens | 3,247 / 2,971 / 2,971 | 2,744 |
| 耗时 | 18–32s | 14.64s |
| T1–T5 | 通过（T2 truncated） | 通过（T2 truncated，数值一致） |
| 生产库 / 工程安全 | 未变 | 未变 |

---

## 7. 测试与 Git 状态

- 完整测试套件：**795 passed, 8 skipped**（8 个为 Windows 下 POSIX/symlink 既有跳过），本轮验收后再跑一次结果不变。
- 未执行任何 `git stash / add / commit / push / reset / clean / checkout / restore`，未修改 Git 配置。
- 工作区：3 个已修改文件（阶段一/二）+ 新增未跟踪文件（阶段二测试与 fixture、本报告、本报告配套的 2 个原始文件）。
- 未删除任何已有未跟踪文件，未覆盖任何已有报告。

## 8. 结论

**真实 Unity HMI 链路（项目注册 → 扫描 → 技术栈 → Git → 上下文 → Prompt 1.1 → 模型调用 → Parser → 组装）一次性跑通，产出完整 Understanding 结果，内容依据可逐条追溯到项目上下文。**

限制与说明：扫描仍因字节预算被截断，结果基于局部扫描；本轮为单次调用、Prompt 1.1 只有一个成功样本；内容质量检查发现 1 处证据等级偏高（`detected` 引用未收录的 manifest 内容）。

阶段三完成，按要求停止，等待 ChatGPT 审查。
