# P1.4-B-β 实施报告：项目识别服务接线与行为完善

日期：2026-11-27　分支：`feature/p1.3-provider-manager`　基线提交：`f36856c`
本轮性质：**只实施 B-β**（四项工作）。未开始 B-γ；未 Commit、未 Push；
未修改 `app/ai/**`、`.env`、真实凭据；未写真实数据库、未执行迁移；未新增第三方依赖；
未删除或弱化任何既有测试；未进行无关重构。

依据：`docs/tasks/P1_4_PROJECT_CONTEXT_MANAGER.md` §3.2，`docs/reports/P1_4_B_ALPHA_REPORT.md`，
以及本轮指令列出的四项工作与九项交付要求。

---

## 0. 结论先行

| # | 工作项 | 结果 |
|---|---|---|
| 1 | `Project.project_type` 回填 | 新增 `ProjectContextService.identify_project_type(project_id)`：**只能显式触发**，识别成功才回填，失败保留原类型；`detect_stack()`、注册、启动均不触发 |
| 2 | 父目录识别行为 | 判定：探测子目录是既有设计，不是身份混淆；判定本身不带路径信息，所以补了 `AdapterRegistry.module_root()` + 证据路径相对模块根拼写，让结论能对回真实项目根。真实目录实测结论正确 |
| 3 | Manifest 重复读取 | 先测调用链：识别 + 判定原为每个 manifest **2 次**读盘，跨调用共享未真正生效。改为同根直接复用调用方 reader 后降为 **1 次**；跨根只读透、不写入 |
| 4 | 忽略目录规则 | 对照设计 §3.2，只补扫描器确认缺失的 8 个默认名；设计里按类型列的规则（`*.egg-info`、`site-packages`、`.idea`、`.vscode` 等）未补，理由见 §2.4 |

全量测试 **2085 passed / 25 skipped**（B-α 基线 2039 passed / 25 skipped；新增 46 项，无失败、无回归）。
真实数据库 `data/ai_dev_hub.db` 运行前后 sha256 / 大小 / mtime 均未变化。

---

## 1. 修改文件清单

| 文件 | 内容 | 工作项 |
|---|---|---|
| `app/projects/service.py` | 新增 `_PROJECT_TYPE_BY_KIND`、`ProjectContextService.identify_project_type()` | 1 |
| `app/projects/registry.py` | `project_stack()` 共享 reader 并修正 `verdict_answered` 语义；`_record` 记录异常消息；新增 `module_root()`、`_reader_parameter()` | 2、3 |
| `app/projects/adapters/manifest_files.py` | 新增 `reader_for()`（同根复用 / 异根只读透）；`sharing()`、`take_from()`、`text()`、`remember()`、`module_roots()`、`_require_allowed()`；docstring 校正 | 2、3 |
| `app/projects/adapters/layout.py` | 新增 `module_roots(root, directories)`：一次发现过程中进入的模块根，由深到浅 | 2 |
| `app/projects/adapters/python_adapter.py` | 经 `reader_for` 取 reader；`module_roots` 登记；`_toml()` 解析结果回填 reader 缓存 | 2、3 |
| `app/projects/adapters/unity_adapter.py` | 经 `reader_for` 取 reader；`module_roots` 登记；`ProjectVersion.txt` 走 `reader.text` | 2、3 |
| `app/projects/adapters/web_adapter.py` | 经 `reader_for` 取 reader；`module_roots` 登记；`package.json` 走 `reader.text` | 2、3 |
| `app/projects/scanner.py` | `DEFAULT_IGNORE_DIRS` 增补 8 个设计默认名 | 4 |
| `tests/test_project_scanner.py` | 忽略目录参数化用例补 8 个新名 | 4 |
| `tests/test_p1_4_b_alpha_project_stack.py` | 读盘次数期望由 2 收紧为 1（行为改善，见 §2.3） | 3 |
| `tests/test_p1_4_b_beta_identify.py` | 新增专项测试 30 项 | 1–4 |

未改动：`app/ai/**`、`app/database/**`、UI、协议类型（`ProjectStack` / `TechStack` 字段）、
`AdapterRegistry.detect()` / `identify()` / `ProjectContextService.detect_stack()` 的对外语义。

---

## 2. 每项功能实现说明

### 2.1 工作项 1：项目类型回填

`ProjectContextService.identify_project_type(project_id, *, registry=None) -> (Optional[ProjectType], str)`

- **显式触发**：没有任何代码在启动、注册或 `detect_stack()` 中调用它；UI 与启动流程均未接线，
  调用方需自己请求（下一阶段按需接线）。
- **识别方式**：复用既有 adapter，经 `AdapterRegistry.project_stack(project.path)` 取首个匹配
  adapter 的判定；adapter 的 `kind` 经 `_PROJECT_TYPE_BY_KIND` 映射为 `ProjectType`
  （python / unity / web）。不重新实现识别逻辑。
- **只在成功时回填**：识别成功才在**短事务**内 `ProjectRepository.update(project_type=...)`；
  失败（无法识别、目录不存在、目录不可读、adapter 抛错）返回 `None` 且不改动已有类型，
  不用 `"unknown"` 覆盖既有值。
- **只碰这一列**：不写 `detected_stack` / profile、Knowledge、Git snapshot、ScanRun，
  也不改 `last_scan_at` / `archived_at`（有专项测试逐项断言）。
- **会话边界**：与 `detect_stack()` 同构——adapter 在无会话状态下只读运行，写库前
  重新 `_require` 校验项目仍存在。
- 项目 id 不存在时照常抛 `ProjectNotFoundError`；目录缺失只算识别失败，不抛异常。
- `detect_stack()` 语义不变（仍不设置 `project_type`，有测试守护）。

### 2.2 工作项 2：父目录识别行为

**先回答“是否身份混淆”**：不是。`layout.candidate_directories()` 在 P1.4-A 之前就会探测
根目录 + 最多 12 个直接子目录 + `packages/`、`apps/` 子项 + 一层嵌套（`services/api/`），
这是为 monorepo 与“容器文件夹收录多个项目”的既有设计。在 `D:\mon` 上识别出
`D:\mon\DFHMI03` 正是该设计的预期行为。

**真正的问题**是判定本身携带的信息：`ProjectStack` 不含路径，证据串相对“被问的那个文件夹”
拼写，调用方拿到结论时无法知道项目其实在子目录。最小改动：

- `AdapterRegistry.module_root(adapter, path)`：取该 adapter `stack()` 中根最近的条目
  （`module == ""` 优先），与 `path` 拼接得项目真实根；保留调用方拼写（相对路径仍相对）。
- `layout.module_roots()` + `ManifestReader.module_roots()`：登记本次发现实际进入的模块目录，
  证据路径相对模块根拼写（`ProjectSettings/ProjectVersion.txt`，而不是
  `DFHMI03/ProjectSettings/ProjectVersion.txt`）。读取规则不变：仍按精确名查找、受大小上限约束、
  拒绝符号链接、模块根顶层不被枚举、容器与容器以上不被放宽。
- `identify_project_type()` 返回 `(类型, 真实根)`，调用方可以据此判断“注册的文件夹本身不是项目”。

真实目录实测（只读）：

| 注册/探测目录 | 判定 | `module_root` | 该目录单独识别 |
|---|---|---|---|
| `D:\mon` | Unity / C# | `D:\mon\DFHMI03` | Unity / C# |
| `D:\lianxi` | Unity / C# | `D:\lianxi\Gamma_test` | Unity / C# |
| `D:\mon\DFHMI03` | Unity / C# | 自身 | Unity / C# |
| `D:\AItool\AI Dev Hub` | Python / FastAPI | 自身 | Python / FastAPI |

父目录下同时有 Unity 子项目与 Python 子项目时，按注册顺序取第一个匹配 adapter，
`module_root` 指向对应的子项目。

**未做**：不引入“容器模式”或项目根重新注册、不改 `candidate_directories()` 的探测边界、
不改 `ProjectStack` 字段——均超出最小改动范围，留作设计决策（见 §8）。

### 2.3 工作项 3：Manifest 重复读取

**先测调用链再改**。`AdapterRegistry.project_stack(path)` 原流程：为 `path` 建一个
`ManifestReader` → 交给 adapter 的 `identify(path, reader)` → 再交给 `detect_project_stack(path, reader)`。
adapter 内部则各自 `reader.sharing(path)` 建**新** reader。实测结论：

- 新建的 reader 只写自己的缓存，不写回根 reader；根 reader 缓存在整个调用后仍为空。
- 因此 identify 与判定各读一次盘，`project_stack` 每个 manifest 仍是 **2 次**读。
  B-α 报告与代码注释所说的“跨调用共享”当时**没有真正生效**。

**修改**（不改变协议，`reader` 参数仍是可选关键字参数）：

- 新增 `manifest_files.reader_for(path, shared, max_bytes)`，语义三条：
  1. 调用方 reader 的根就是分析根、大小上限也一致 → **直接复用**该 reader
     （identify 解析的内容进入同一缓存，判定从中命中；本次解析的内容也留在其中）；
  2. 其他情况 → 建新 reader 只**读透**调用方缓存，永不写入调用方缓存；
  3. 无调用方 → 普通 reader。
- 三个 adapter 的 `_analyse` / `_manifest_dirs` 改为 `reader_for(...)`；
  python 的 pyproject、web 的 package.json 解析后 `remember()` 回填，供判定阶段命中。
- 修正 `project_stack()` 里 `_verdict` 的语义：仅当判定**抛错**时才继续尝试下一个 adapter；
  匹配但无判定方法（返回 `None` 且未抛错）视为该 adapter 的答案——这是既有测试要求的语义，
  上一版本一度被改错，本轮恢复并有测试守护。
- `_record()` 的错误消息补上异常文本（`"broken adapter failed: RuntimeError: ..."`），
  与 `StackDetector` 格式一致，便于诊断。

**收益实测**：`test_registry_identify_and_verdict_read_each_manifest_once` 中
`registry.project_stack()` 读盘次数由 `["package.json", "package.json"]` 降为 `["package.json"]`；
python 项目 `identify` + 判定合计也只打开 pyproject 一次。不改协议（旧 adapter 无 `reader`
参数时按原方式调用），不改落库与展示。

**未采用**：不在 adapter 实例上挂可变缓存（会跨调用残留、多线程下不确定），
不把缓存改成全局单例（不可控的生命周期与内存）。

### 2.4 工作项 4：忽略目录规则

对照设计 §3.2 的默认忽略列表与本机实测影响（`D:\mon\DFHMI03\UserSettings` 5 个文件 / 59KB、
`D:\AItool\AI Dev Hub\.vscode` 1 个文件，其余目录在本机不存在），**补进扫描器**
`DEFAULT_IGNORE_DIRS` 的 8 个：`dist`、`target`、`bin`、`vendor`、`UserSettings`、`coverage`、
`.next`、`.nuxt`。

- 只改扫描器（及文件访问/写入继承同一列表的既有行为），不扩大任何扫描范围；
  `Obj` / `Build` 等大小写变体由既有大小写不敏感比较覆盖。
- **未补**设计 §3.2 中按类型列出的 `.idea`、`.vscode`、`.cache`、`*.egg-info`、`site-packages`、
  `.hg`、`.svn`：本机实测无确认收益（`.vscode` 仅 1 个文件），且 `.vscode` / `.idea` 可能存放
  用户希望在上下文中看到的配置；按“只处理确认属于必要范围的差异”留作后续决策（§8）。

---

## 3. 关键调用链说明

### 3.1 `identify_project_type(project_id)`

```
ProjectContextService.identify_project_type(project_id)        service.py
  └─ _require_project(project_id)                              # 无会话，只读
  └─ AdapterRegistry.project_stack(project.path)               registry.py
       ├─ ManifestReader(path)                                 # 本次调用唯一的 reader
       ├─ for adapter in 注册顺序:
       │    ├─ adapter.identify(path, reader)                  # 读取/解析并写入 reader 缓存
       │    └─ adapter.detect_project_stack(path, reader)      # 从缓存命中
       │         └─ _analyse / _manifest_dirs
       │              ├─ layout.candidate_directories(path)    # 根 + 有界子目录
       │              ├─ reader_for(path, reader, max_bytes)   # 同根直接复用
       │              ├─ reader.find / reader.text             # 精确名、大小上限、拒绝符号链接
       │              └─ reader.module_roots(layout.module_roots(...))
       └─ 未命中则继续下一个 adapter；抛错的 adapter 记录后跳过
  └─ _PROJECT_TYPE_BY_KIND[adapter.kind] → ProjectType
  └─ with session(): _require(ProjectRepository) → update(project_type=...)
  └─ AdapterRegistry.module_root(adapter, project.path)       # 真实项目根
```

### 3.2 `detect_stack(project_id)`（未改动）

`AdapterRegistry.detect_with_errors()` → `StackDetector` → 每个 adapter 的 `stack(path)`，
写 `ProjectProfile.detected_stack`；不触碰 `project_type`。

### 3.3 Manifest 读取规则（不变）

`ManifestReader`：精确文件名白名单、单文件 ≤ `max_bytes`、拒绝符号链接、解析后路径必须位于
reader 根或已进入的模块根之内、容错解码与容错解析（坏文件返回 `None` + 消息，不抛异常）。

---

## 4. 新增和修改的测试清单

**新增** `tests/test_p1_4_b_beta_identify.py`（30 项）

| 分组 | 测试 |
|---|---|
| 1 类型回填 | `test_identify_project_type_backfills_python`、`..._unity_and_web`、`test_identification_failure_keeps_the_existing_type`、`test_missing_directory_is_a_failure_not_an_exception`、`test_unknown_project_id_raises`、`test_identification_touches_nothing_else`（profile / knowledge / snapshot / scan-run / `last_scan_at` / `archived_at` 全部保持）、`test_detect_stack_still_does_not_set_the_type`、`test_registration_does_not_identify` |
| 2 父目录识别 | `test_container_folder_verdict_is_relative_to_the_project`、`test_module_root_reports_the_project_directory`、`test_module_root_is_the_registered_folder_for_a_real_root`、`test_module_root_keeps_a_relative_input_relative`、`test_container_evidence_paths_belong_to_the_project`、`test_module_root_accepts_a_project_inside_a_container`、`test_module_root_never_breaks_a_directory_without_a_verdict` |
| 2b reader 模块根 | `test_reader_reads_a_file_inside_an_entered_module_root`、`test_reader_module_roots_do_not_widen_the_container`、`test_reader_rejects_a_symlinked_module_root`、`test_short_lived_readers_read_through_one_root`、`test_reader_for_reuses_the_callers_reader_on_the_same_root`、`test_reader_for_only_reads_through_a_reader_of_another_root`、`test_reader_for_does_not_reuse_a_reader_with_another_size_limit`、`test_reader_for_builds_a_plain_reader_without_a_caller` |
| 3 重复读取 | `test_verdict_reuses_what_identify_read`（合计 1 次读盘）、`test_registry_shares_one_reader_between_identify_and_verdict`（`project_stack` 1 次读 package.json）、`test_registry_still_works_for_adapters_without_the_reader`（协议兼容）、`test_registry_records_the_error_message` |
| 4 忽略目录 | `test_design_defaults_are_ignored_by_the_scanner`、`test_ignore_defaults_do_not_claim_the_existing_rules`、`test_builtin_adapters_are_unchanged_in_count` |

**修改**

- `tests/test_p1_4_b_alpha_project_stack.py::test_registry_identify_and_verdict_read_each_manifest_once`：
  读盘期望由 `["package.json"] * 2` 收紧为 `["package.json"]`（与 §2.3 的实测一致）。
  未删除、未放宽任何断言。
- `tests/test_project_scanner.py::test_each_ignore_dir_skipped`：参数化补 8 个新忽略名。

---

## 5. 专项测试结果

```
./.venv/Scripts/python.exe -m pytest tests/test_p1_4_b_beta_identify.py -q
  30 passed in ~1.2s          （连续 5 次运行一致：3.05s / 1.11s / 1.19s / 1.21s / 1.24s）

./.venv/Scripts/python.exe -m pytest \
  tests/test_p1_4_b_beta_identify.py tests/test_p1_4_b_alpha_project_stack.py \
  tests/test_p1_4_a_protocol.py -q
  82 passed in 8.90s

./.venv/Scripts/python.exe -m pytest \
  tests/test_p1_4_b_beta_identify.py tests/test_p1_4_b_alpha_project_stack.py \
  tests/test_p1_4_a_protocol.py tests/test_p1_4_a_database.py \
  tests/test_stack_detector.py tests/test_stack_service.py \
  tests/test_project_service.py tests/test_project_scanner.py \
  tests/test_file_access.py tests/test_project_repositories.py \
  tests/test_projects_page_knowledge.py -q
  428 passed, 14 skipped in 22.26s
```

`python -W error::SyntaxWarning` 导入 `app.projects.adapters` / `registry` / `service` 无告警。

## 6. 全量测试结果

```
./.venv/Scripts/python.exe -m pytest -q
  2085 passed, 25 skipped in 152.09s
```

对照：B-α 验收基线 **2039 passed / 25 skipped**；全量 **2085 passed / 25 skipped**，
净增 **46 项**，**0 failed / 0 error**，skip 数量与基线一致。

46 项的构成（按 collect 实测）：B-β 新增 30 项（`tests/test_p1_4_b_beta_identify.py`）
+ 同一工作树中另行新增的 16 项。**需要如实说明**：新增 P1.4 测试文件合计 99 项
（`test_p1_4_a_protocol.py` 19、`test_p1_4_a_database.py` 17、`test_p1_4_b_alpha_project_stack.py` 33、
`test_p1_4_b_beta_identify.py` 30），但 B-α 验收基线可能已包含其中一部分（会话记录中 B-α 的
新测试计入过基线）；46 是按全量差值核对的，未逐项比对基线包含范围。若需精确归属，
可用 `git stash` + 基线提交重跑全量对比，本轮未做（不改动工作树状态）。

## 7. 数据库未被修改的验证结果

`data/ai_dev_hub.db` 指纹（全量测试前后各取一次，完全一致）：

| 项目 | 值 |
|---|---|
| sha256 | `414624fdf47d3b210a0fd639a91dbe49f805746cbfa9ce8e9fef0c3a204e910a` |
| 大小 | 61440 字节 |
| mtime | `2026-11-27 16:15:37` |

所有新测试只使用 `conftest.py` 的临时 SQLite 夹具与 `tmp_path` 合成项目，不打开真实库、
不读真实用户 Knowledge、不写任何项目文件。

---

## 8. 未解决问题与风险

1. **Web 验收对象仍缺失（继承自 B-α）**：本机没有真实 Web 项目，`web` 路径的端到端验收只有
   合成项目测试。代码逻辑有测试覆盖，但“真实 Web 项目识别”尚未有人工验收证据。
   B-α 验收结论“Web 验证对象缺失、予以保留”在本轮同样成立。
2. **父目录下的层级歧义**：若注册的目录本身就是一个完整的项目结构，其子目录中又有另一个
   项目（如 `D:\x` 与 `D:\x\Unity2` 各自都有 `Assets/` + `ProjectSettings/`），按设计根目录优先，
   判定归 `D:\x`。这是既有 `candidate_directories()` 的顺序语义，本轮未改；如需“子目录优先”
   那是产品决策，应单独立项。
3. **两个直接子目录都进入预算时**，`module_root` 取 `stack()` 中根最近的条目（adapter 顺序）；
   父目录同时含 Unity 与 Python 子项目时，按注册顺序取第一个匹配 adapter。本机真实目录
   （`D:\mon`、`D:\lianxi`）都是单一子项目，实测正确。
4. **忽略目录未覆盖设计 §3.2 的类型相关项**（`.idea`、`.vscode`、`.cache`、`*.egg-info`、
   `site-packages`、`.hg`、`.svn`）：本机无可确认收益，且部分目录可能是用户希望可见的配置，
   留作后续按真实项目反馈决定。
5. **共享 reader 的生命周期**：每次 `project_stack()` 调用新建一个 reader，
   `identify_project_type()` 结束即释放；没有跨调用的全局缓存（避免陈旧与线程问题）。
   收益是“单次识别调用内不再重复读盘”，不是“跨多次调用缓存”。
6. **`reader_for` 的“直接复用”只对同时满足“同根 + 同大小上限”的 reader 生效**；
   自定义 adapter 若使用不同 `max_bytes`，会退化为只读透（正确性不受影响，仅少一次命中）。
7. **`DEFAULT_IGNORE_DIRS` 的联动影响（需人工确认）**：文件访问 `file_access.py` 与文件写入
   `file_write.py` 直接以 `DEFAULT_IGNORE_DIRS` 为默认参数，`tests/test_file_access.py::test_ignored_directories_are_refused`
   对列表每一项参数化断言“拒绝读取”。因此新增的 8 个名字同时意味着**助手不能读取**
   `vendor/`、`bin/`、`dist/`、`target/`、`coverage/`、`UserSettings/`、`.next/`、`.nuxt/` 下的文件
   （读取时 `CODE_IGNORED_PATH`）。这与设计 §3.2 的忽略语义一致，`test_file_access.py` 全部通过，
   但若用户需要在上下文中查看 `vendor/` 内的第三方源码，需要单独立项决定
   “扫描忽略”与“读写忽略”是否拆分——本轮未拆分。

## 9. 是否满足进入 B-γ 的条件

**满足。** 四项工作均有实现与测试，全量套件 2085 passed / 25 skipped，真实数据库未被修改。
进入 B-γ 前建议人工确认的两点：

- 是否要在 UI / 启动流程中接线 `identify_project_type()`（本轮按要求只提供显式 API）；
- §8.1 的 Web 真实验收对象。

本轮到此停止，不进入 B-γ；未 Commit、未 Push。
