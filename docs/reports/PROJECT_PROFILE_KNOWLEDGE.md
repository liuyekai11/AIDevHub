# AIDevHub Task E — Project Profiles / Project Knowledge 完善 — 完成报告

- 分支：`feature/p1.3-provider-manager`（基线提交 `91017f2`）
- 前置：Task C（Scanner）与 Task D（扫描结果接入上下文）已验收
- 范围：`app/ui/`（Projects 页、presenters、AppServices）与必要测试；Scanner、CitationCheck、Understanding 业务逻辑、数据层（Repository / Service / 数据模型）**未改结构**，仅在既有接口上接线
- 状态：**待验收**（未 commit / push / stash / reset / clean）

---

## 1. 现状检查（先看再补）

| 层 | 已有能力 | 结论 |
| --- | --- | --- |
| 数据层 `app/projects/repositories.py` | `KnowledgeRepository` 已有 create/get/list_by_project/update/delete，全部 `project_id` 过滤；`ProfileRepository` 已有 get/save/update | **完整，未修改** |
| 业务层 `ProjectContextService` | `get_profile / create_knowledge / list_knowledge / get_knowledge / update_knowledge / delete_knowledge` 全部存在，含项目存在性校验与三态更新语义 | **完整，未修改** |
| 上下文 `ProjectContextReader` | 每次读取都从 `project_knowledge` 按 `project_id` 加载并交给 `ContextBuilder`（`knowledge` 段，原文不改写） | **已接入，未修改** |
| GUI | Projects 页只有 技术栈 / Git / 扫描记录 三个只读 tab，没有项目资料与知识入口；`AppServices` 未暴露知识方法 | **缺口，本轮补齐** |

## 2. 改动文件

| 文件 | 改动 |
| --- | --- |
| `app/ui/app_services.py` | 新增 `get_profile`、`list_knowledge`、`get_knowledge`、`add_knowledge`、`update_knowledge`、`delete_knowledge`——每个都是一次既有 `ProjectContextService` 调用的薄封装，无业务规则 |
| `app/ui/presenters.py` | 新增知识行映射 `knowledge_row(s)`、类型标签 `knowledge_type_label`（未知类型原样显示）、内容摘要 `knowledge_preview`、计数提示 `knowledge_count_text`，及 `KNOWLEDGE_TYPES/HEADERS/TYPE_LABELS`；`__all__` 合并 |
| `app/ui/projects_page.py` | 新增「项目资料」与「项目知识」两个 tab；选中项目、切换 tab、扫描/技术栈完成后自动重新加载；新增/保存/删除/重新加载按钮；`_show_stack` 改走 `services.get_profile` |
| `app/projects/context_builder.py` | 一处防御性修正：`_compact_structure` 保留已有的 `key_files_omitted=True`，重复压缩不会把「已被裁剪」改写成「本来没有」（Task D 补充项的回归，见 §6） |
| `tests/test_project_knowledge_context.py`（新增） | 9 个：知识写入 → Reader → 上下文原文；项目隔离；更新/删除即时生效；空内容；未知类型；跨项目越权被拒；扫描不覆盖知识；知识写入不动 profile |
| `tests/test_projects_page_knowledge.py`（新增） | 11 个：真实数据库 + 真实 Reader 下的页面级 增/改/删/切换项目/重新加载/空标题拒绝/取消删除/保存失败提示/资料 tab/切 tab 重载 |
| `tests/test_context_builder.py` | +1 个：重复压缩保持 `key_files_omitted` |
| `scripts/task_e_gui_acceptance.py`（新增） | 真实 GUI 验收脚本（见 §5） |

## 3. 功能说明

### 3.1 项目资料（Profile，只读）

- 显示 `project_profiles` 的 `detected_stack`、`structure_summary`、`metadata` 摘要表 + 原样 JSON；
- 每一行标注写入方：**技术栈由“检测技术栈”写入，扫描概要与元数据由“扫描项目”写入**；
- 页面上没有任何写 profile 的按钮。原因：scan 与 detect_stack 是 profile 列的“所有者”，GUI 提供自由编辑会造成自动与用户数据互相覆盖，违反目标 4。用户可维护的信息走「项目知识」；
- “重新加载”从数据库重读；“扫描/检测”完成后该 tab 自动刷新。

### 3.2 项目知识（Knowledge，增删改查）

- 列表：ID / 类型 / 标题 / 内容摘要 / 更新时间；
- 新增：清空编辑器 → 填类型（下拉含 说明/架构/约定/业务/术语，可自由输入）、标题、内容 → 保存；
- 编辑：选中表格行 → 编辑器载入该条（ID 显示、类型回填）→ 修改后保存（`update_knowledge`，按 ID 原地更新）；
- 删除：需确认对话框，取消则不删；
- 重新加载：丢弃未保存的编辑，从数据库重读；
- 切换项目、切换 tab 都会重新读取，不会把上一个项目的知识显示在下个项目名下。

### 3.3 进入 AI 上下文与项目隔离

GUI 只是写入数据库；`ProjectContextReader.read(project_id)` 每次都会按 `project_id` 重新加载知识并交给 `ContextBuilder`，`ProjectUnderstandingService.understand(project_id)` 使用同一个 Reader。因此：

- **保存后下一次 AI 理解即生效**（页面提示语即此含义）；
- 知识按项目隔离（Repository 与 Service 均以 `project_id` 过滤，`get/update/delete` 跨项目一律 `ProjectNotFoundError`，有测试覆盖）；
- 知识内容原样进入上下文（`ContextBuilder` 不改写），`knowledge_completeness` 与预算裁剪规则不变。

### 3.4 自动采集 vs 用户维护

| 数据 | 表 | 写入方 | GUI |
| --- | --- | --- | --- |
| 扫描概要 / scanner 元数据 | `project_profiles.structure_summary / meta` | 扫描 | 只读展示 |
| 技术栈 | `project_profiles.detected_stack` | 检测技术栈 | 只读展示 |
| Git 快照 | `project_git_snapshots` | 刷新 Git | 只读展示 |
| 扫描记录 | `project_scan_runs` | 扫描 | 只读展示 |
| **用户知识** | `project_knowledge` | **仅 GUI 知识页** | 增删改查 |

扫描只写 profile 的 scanner 列（`_persist_profile_summary` 合并 meta，不碰 `detected_stack` 与 `project_knowledge`），测试 `test_scan_never_overwrites_user_knowledge` 与 `test_knowledge_write_never_touches_the_profile` 覆盖两个方向。

## 4. 测试结果

```
.venv/Scripts/python.exe -m pytest tests/test_project_knowledge_context.py tests/test_projects_page_knowledge.py tests/test_context_builder.py -q
# 104 passed

.venv/Scripts/python.exe -m pytest -q
# 880 passed, 8 skipped（Task D 后基线：860 passed / 8 skipped；新增 20 个测试）
```

（Task D 结束时全量为 859 passed + 8 skipped；期间 `test_context_builder.py` 新增 1 个、本轮两个新文件 20 个，合计 880。）

## 5. GUI 验收结果

脚本：`scripts/task_e_gui_acceptance.py`（offscreen 平台，真实 `MainWindow` / `ProjectsPage` / Services / 生产库 `data/ai_dev_hub.db`；写操作只有脚本自己创建的临时知识条目，结束前已删除）。

```
.venv/Scripts/python.exe scripts/task_e_gui_acceptance.py
[PASS] navigate projects page
[PASS] select project            已选择项目 1
[PASS] five detail tabs          技术栈 / Git / 扫描记录 / 项目资料 / 项目知识
[PASS] profile tab renders       14 rows; JSON 7342 chars
[PASS] profile reload
[PASS] knowledge tab loads       该项目暂无用户知识
[PASS] add knowledge             id 1
[PASS] edit knowledge            Task E 验收临时条目（已编辑）
[PASS] knowledge reaches AI context   1 entries
[PASS] delete knowledge          row removed

10/10 steps passed for 1 · AI Dev Hub
```

验收后数据库复核：项目 1 的知识条目数 = 0（临时条目已删除，原有数据未被改动）。

说明：生产库目前只注册了一个项目，所以「切换项目」在真实库上只验证了单项目加载；跨项目隔离由 `test_knowledge_isolation_when_switching_projects`（两个临时项目、真实页面操作）与 `test_knowledge_is_isolated_between_projects`（Reader 层）覆盖。

## 6. 附带修复（Task D 补充项回归）

发现 `key_files_omitted` 在 `context.size()` 这类重复调用 `_apply_budget` 的路径上会被第二次压缩重置为 `False`（第一次已丢 keys，第二次 `bool(structure.key_files)` 为假）。已改为 `bool(structure.key_files) or structure.key_files_omitted`，并加 `test_repeated_compaction_keeps_the_omitted_flag`。裁剪顺序与其它行为不变。

## 7. 剩余问题

1. **Profile 不可编辑是设计选择**：若验收需要人工修订 `structure_summary` 等 scanner 列，需要先定义「人工覆盖」语义（例如单独的 override 表或 `meta` 中的命名空间），否则扫描下一次就会覆盖；本轮按目标 4 保持只读。
2. **知识类型无枚举约束**：数据库列为字符串，GUI 提供常用类型但允许自由输入；旧的/外部写入的类型原样显示与保存。如需严格枚举需改表或加校验层。
3. **记录唯一性仅靠「数一」而非数据库约束**：单进程 GUI 下足够；多窗口并发新增的极端情况未处理。
4. **真实库只有一个项目**：多项目切换的真实库演练需要再注册第二个项目；先用临时库测试覆盖。
5. 已删除条目不可恢复（删除前有确认框）。

## 8. 验收建议

1. 启动 GUI，在「项目」页选择项目，查看「项目资料」与「项目知识」两个 tab；
2. 新增一条知识 → 保存 → 切走再切回确认仍在；编辑后保存；删除前确认对话框；
3. 在「AI 理解」页运行一次（如需真实模型），确认新知识影响回答；
4. 执行一次「扫描项目」，回到「项目知识」确认条目未丢、未改；
5. 如有第二个项目，验证切换后各自只显示自己的知识。
