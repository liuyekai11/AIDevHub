# P1.4-B-α 实施报告：Adapter 协议映射

日期：2026-11-27　分支：`feature/p1.3-provider-manager`　基线提交：`f36856c`
本轮性质：**只实施 B-α**（Adapter 协议映射）。未开始 B-β、B-γ；未 Commit、未 Push；
未修改 `.env`、`data/`、真实凭据、stash 与既有未跟踪文件；未改数据库模型、未执行迁移、
未改动扫描器忽略列表、未新增第三方依赖。

依据：`docs/tasks/P1_4_PROJECT_CONTEXT_MANAGER.md` §3.3，
`docs/reports/P1_4_B_GAP_AUDIT.md`（本轮获批的 B-α 批次与验收口径），
以及本轮指令中约定的命名、字段映射与实现约束。

---

## 0. 结论先行

- 三个内置 Adapter（Python / Unity / Web）均实现了 `detect_project_stack(path) -> ProjectStack | None`，
  把已有的 `stack()` 解析结果转换成 P1.4-A 的 `ProjectStack`；非目标项目、或没有可识别信息的项目返回 `None`。
- 命名按约定使用 `detect_project_stack`；`AdapterRegistry.detect()`、`AdapterRegistry.identify()`、
  `ProjectContextService.detect_stack()` 语义全部保持不变。
- “一次分析、两种视图”：`detect_project_stack()` 与 `stack()` 复用同一份解析结果，同一次检测中同一 manifest
  只被打开一次（有测试按 `ManifestReader._load` 实际读盘次数验证）。
- 持久化格式与展示均不受影响：入口点的传输编码在 `TechStack.to_dict()` 处被剔除，落库 JSON 与改动前
  逐字节一致。
- 新增专项测试 `tests/test_p1_4_b_alpha_project_stack.py`（33 项）；相关套件 490 passed / 3 skipped；
  全量 **2039 passed / 25 skipped**（基线 2005 passed / 25 skipped，新增 34 项均为本轮新测试，
  无失败、无回归）。真实数据库 `data/ai_dev_hub.db` 运行前后 sha256、大小、mtime 均未变化。

---

## 1. 修改文件与实现

### 1.1 `app/projects/adapter_base.py`（协议与转换）

| 内容 | 说明 |
|---|---|
| `ProjectAdapter.detect_project_stack(path) -> Optional[ProjectStack]` | 协议新增方法，docstring 明确区别于 `stack()`（多条目列表）与 `ProjectContextService.detect_stack()`（检测并落库某已注册项目的多条目列表） |
| `project_stack_from_evidence(stacks, entry_points=())` | 把某 Adapter 的 `stack()` 结果转换为 `ProjectStack`：取第一条（即根目录最近的一条，Adapter 自身顺序），`language` / `framework` / `package_manager` / `confidence` 原样复制，`python_version` 仅在 `kind == "python"` 时取 `version`，否则为 `None`；`tools` 不进入 `ProjectStack` |
| `encode_entry_points(names)` / `decode_entry_points(stacks)` / `is_encoded_control(tool)` | 入口点的传输编码：作为一条 `tools` 条目，以控制字符前缀 `\x1eentry-points:` + 分隔符 `\x1f` 编码。沿用 `git_analyzer` 用 `\x1f` 作字段分隔的既有做法 |
| `TechStack.to_dict()` | 输出 `tools` 时剔除上述编码条目。**这是核心保护点**：`detected_stack` 落库与 `context_builder` 展示都经 `to_dict()`，因此落库 JSON 与改动前逐字节一致，入口点只存在于运行期的解析结果上 |
| `__all__` | 导出上述新函数与常量 |

`ProjectStack` 本身（P1.4-A 已落地）未改动字段。

### 1.2 `app/projects/adapters/python_adapter.py`

- 抽出 `_analyse(path)`：遍历 manifest 目录，每个目录的 `pyproject.toml` **在此处解析一次**，
  结果作为参数传给 `_stack_for(...)`；`stack()` 与 `detect_project_stack()` 共用 `_analyse`。
  （改动前 `_stack_for` 内部自己读并解析 pyproject；现在解析位置上移，`_stack_for` 不再读取它。）
- 新增 `_scripts(pyproject)`：合并 `[project.scripts]` 与 `[tool.poetry.scripts]`；
  `_with_entry_points(tools, scripts)` 在存在脚本时附加编码条目。
- `detect_project_stack()`：
  ```python
  stacks = self._analyse(path)
  return project_stack_from_evidence(stacks, decode_entry_points(stacks))
  ```

### 1.3 `app/projects/adapters/unity_adapter.py`

- `detect_project_stack()` = `project_stack_from_evidence(self.stack(path))`。
- `entry_points` 恒为 `[]`（manifest 中没有可靠的入口点来源）；`version`（编辑器版本）仍保留在
  `TechStack.version`，**不会**被当作 `python_version` 上报。

### 1.4 `app/projects/adapters/web_adapter.py`

- `_parse_package()` 记录新增 `entry_points`（`package.json` 的 `scripts` 键，排序），
  在原有的一次解析中顺带取得，不增加读取。
- `_analyse()` 用 `os.path.abspath` 计算根目录，确定项目的“自有 `package.json`”
  （根目录本身；若根本身是 workspace 容器，则由容器声明脚本），把脚本编码附到**第一条**输出的 stack 上。
- `detect_project_stack()` = `project_stack_from_evidence(stacks, decode_entry_points(stacks))`。

### 1.5 `app/projects/registry.py`

- `AdapterRegistry.project_stack()` 通过 `getattr(adapter, "detect_project_stack", None)` 获取 verdict；
  无该方法时返回 `(adapter, None)`，抛错时记入 `registry.errors` 并尝试下一个。语义与 P1.4-A 一致，仅方法名对齐。
- 模块 docstring 注明命名理由。`detect()` / `identify()` 未改动。

### 1.6 `app/projects/context_builder.py`

- `_stack_section` 在构造 `TechnicalStackEntry.tools` 时额外过滤 `is_encoded_control`，
  防御手改过的入库数据把编码条目当作工具展示。正常入库数据不包含该条目（见 §1.1）。

### 1.7 `tests/test_p1_4_a_protocol.py`（同步更新）

- 测试替身方法由 `detect_stack` 改名为 `detect_project_stack`；新增
  `test_project_stack_uses_the_adapter_verdict_method`（仍只响应 `detect_stack` 的适配器不被采纳）、
  协议表面断言（含 `detect_project_stack`、不含 `detect_stack`）。

---

## 2. 三个 Adapter 的字段映射结果

| `ProjectStack` 字段 | Python | Unity | Web |
|---|---|---|---|
| `language` | `"Python"`（复制自 stack） | `"C#"`（复制） | `"TypeScript"` / `"JavaScript"`（复制） |
| `framework` | 复制（Django / FastAPI / Flask …，无则为 `None`） | `"Unity"`（复制） | 复制（React / Vue / Next.js / Svelte …，无则为 `None`） |
| `package_manager` | 复制（poetry / uv / pipenv / pip） | `"unity-package-manager"`，无包清单时为 `None`（复制） | 复制（lockfile 优先：npm / yarn / pnpm / bun；另含 `packageManager` 字段） |
| `python_version` | 复制 `version`（`requires-python` / Poetry `python` / `setup.cfg` `python_requires`） | **恒为 `None`** | **恒为 `None`** |
| `entry_points` | `[project.scripts]` ∪ `[tool.poetry.scripts]` 的键，排序 | **恒为 `[]`**（无可靠来源，设计亦未要求扫描源码补全） | 项目自有 `package.json` 的 `scripts` 键，排序 |
| `confidence` | 复制 | 复制 | 复制 |

实测示例（均来自专项测试的真实 Adapter 运行结果）：

- Python：`requires-python = ">=3.11"` + FastAPI → `ProjectStack(language="Python", framework="FastAPI",
  package_manager="pip", python_version=">=3.11", entry_points=["demo", "demo-worker"], confidence=1.0)`。
- Unity：`ProjectVersion.txt` + URP/InputSystem 包 → `language="C#"`, `framework="Unity"`,
  `package_manager="unity-package-manager"`, `python_version=None`, `entry_points=[]`, `confidence=1.0`；
  缺少 `Packages/manifest.json` 时 `confidence=0.85`、`package_manager=None`，与 `stack()` 一致。
- Web：React + Vite + lockfile + `scripts` → `language="JavaScript"`, `framework="React"`,
  `package_manager="npm"`, `entry_points=["build", "dev", "test"]`。
- 非目标：仅 `notes.py`、仅有 `Assets/` 目录、仅 `tsc` 的 TS 库、纯 README 目录 → `None`。

---

## 3. Manifest 单次读取验证

方法：在 `ManifestReader._load`（Adapter 读取文件的唯一通道，本身带缓存）上计数，只记录真正到达文件系统的
读取。测试位于 `tests/test_p1_4_b_alpha_project_stack.py` 的 “One analysis, two views” 小节：

| 场景 | 读盘记录 | 结论 |
|---|---|---|
| Python `stack()`（pyproject + requirements） | `pyproject.toml`, `requirements.txt` | 每个 manifest 一次 |
| Python `detect_project_stack()` | 同上 | 每个 manifest 一次；pyproject 不会被再解析一次 |
| Unity `stack()` / `detect_project_stack()` | `ProjectVersion.txt`, `manifest.json` | 各自每文件一次 |
| Web `stack()` / `detect_project_stack()` | `package.json` | lockfile 仅按存在性取证据、从不打开；脚本来自同一次解析 |
| `registry.identify()` + `registry.project_stack()` | `package.json` ×3 | 详见下方说明 |

关于 registry 场景的 3 次读取：`WebAdapter.identify()` 在“只有 `package.json`、无 lockfile / 配置文件”时
需要读取它来判断依赖是否构成 Web 证据——这是改动前就有的行为（`test_detection_never_reads_a_manifest_twice`
已覆盖 `stack()` 单次读取）。随后 `project_stack()` 内部先 `identify()`（1 次）再取 verdict（1 次），
两次各自创建新的 `ManifestReader`。**本轮未引入任何新的重复读取**；跨调用的（identify → verdict）共享需要
调用方在两个方法之间传递 reader，属于 B-β 服务接线的话题，本轮按“不扩大范围”未做。若 B-β 需要，
建议的方向是给 Adapter 增加一个接收共享 reader/分析结果的方法，而不是在 Adapter 实例上缓存。

---

## 4. 测试结果

环境：`./.venv/Scripts/python.exe -m pytest`（系统 Python 缺 `requests`，此为既有环境问题）。

### 4.1 新增专项测试 `tests/test_p1_4_b_alpha_project_stack.py` — **33 passed**

覆盖本轮验收项：

1. Python / Unity / Web 分别产生正确的 `ProjectStack`（字段逐项断言）。
2. 非目标项目返回 `None`（仅脚本目录、仅 `Assets/`、仅 `tsc` 的 TS 库、空目录）。
3. Python `python_version` 正确（`requires-python` 与 Poetry `python`）。
4. `framework` / `package_manager` / `language` / `confidence` 与 `stack()` 结果一致。
5. 单次检测中同一 manifest 只读取一次（见 §3）。
6. Registry：返回识别成功的 Adapter 本身；Unity 与 Web 分别命中；非目标返回 `None`；三个内置 Adapter
   均实现 verdict。
7. 持久化不变：编码条目不出现在 `TechStack.serialise` 结果中；序列化结果不含控制字符；round-trip 一致；
   存储记录恢复到内存时不含编码条目。
8. 编码/解码辅助函数：去重排序、空名丢弃、坏记录容错。
9. `project_stack_from_evidence`：空输入 → `None`；复制首条目；Unity 版本不冒充 Python 版本；
   无识别信息的条目 → `None`。

### 4.2 相关套件 — **490 passed / 3 skipped**

```
tests/test_stack_detector.py  tests/test_stack_service.py  tests/test_context_builder.py
tests/test_project_understanding.py  tests/test_context_reader.py  tests/test_analysis_advisor.py
tests/test_p1_4_a_protocol.py  tests/test_p1_4_b_alpha_project_stack.py
tests/test_projects_page_knowledge.py  tests/test_project_repositories.py
```

其中 `tests/test_p1_4_a_protocol.py` 19 项（含同步更新的协议测试）全部通过。

### 4.3 全量测试 — **2039 passed / 25 skipped**（148.83s）

| | 基线（本轮改动前） | 本轮之后 |
|---|---|---|
| passed | 2005 | **2039**（+34：专项测试 33 + 协议测试新增 1） |
| skipped | 25 | 25 |
| failed | 0 | **0** |

### 4.4 真实数据库未受影响

`data/ai_dev_hub.db` 全程（改前、相关套件后、全量套件后）一致：

```
sha256  414624fdf47d3b210a0fd639a91dbe49f805746cbfa9ce8e9fef0c3a204e910a
size    61440
mtime   2026-11-27 16:15:37
```

---

## 5. 与原接口的兼容性

| 接口 | 状态 |
|---|---|
| `AdapterRegistry.detect()` / `detect_with_errors()` | 未改动；`test_stack_detector.py` 全通过 |
| `AdapterRegistry.identify()` | 未改动语义（P1.4-A 新增，本轮只同步测试） |
| `AdapterRegistry.project_stack()` | 返回契约不变 `(adapter, ProjectStack) | None`；仅改为读取 `detect_project_stack` |
| `ProjectContextService.detect_stack(project_id)` | 未改动，未接线 |
| `Project.project_type` | 未改动、未推断（B-β 范围） |
| `TechStack` 字段 / `from_dict` / `deserialise` | 未改动；`to_dict` 仅多一步剔除编码条目 |
| `ProjectProfile.detected_stack` 落库内容 | 与改动前逐字节一致（测试断言） |
| `context_builder` 输出的 `TechnicalStackEntry` | 正常数据不变；仅对手改数据防御性过滤 |
| 扫描器忽略列表 / `app/core/config.py` | 未改动（B-γ 范围） |
| 第三方依赖 | 未新增 |

---

## 6. 未完成项与风险

### 6.1 明确的取舍

1. **入口点只存在于运行期的解析结果上**。`TechStack` 是落库结构，`ProjectStack.entry_points`
   目前也不入库（设计未要求）。为避免改变落库格式与界面展示，编码条目在 `to_dict()` 处被剔除。
   代价：如果以后需要“从已存的 `detected_stack` 还原入口点”，需要重新检测，而不是读库。
2. **`project_stack_from_evidence` 的判断不依赖 `language`**。所有 Adapter 无论是否找到 manifest 都会
   填 `language`（Python / C# / JavaScript），若以其为“有识别信息”的依据，一个孤立的 `vite.config.ts`
   就会把目录判成 Web/JavaScript 项目。因此判断只依据 framework / package_manager / version / entry_points。
   该规则对现有三类项目的表现已由测试覆盖；未来新增 Adapter 若只有 language 有值，需要重新审视此规则
   （函数 docstring 已注明）。
3. **`entry_points` 的编码是过渡手段**。它避免了扩大 `TechStack`、避免了第二次读取，但把数据“藏”在
   `tools` 里，可读性不如显式字段。若后续设计允许调整 `TechStack` 结构（例如增加 `module_scripts`
   或不落库的伴随结构），可在一次格式升级中替换掉 `encode_/decode_entry_points`。
4. **Web workspace 的脚本归属**：取“根目录/容器”的 `scripts`；根不是容器时就是项目自身；多包仓库中
   脚本挂在第一条 stack 上，交由 `project_stack_from_evidence` 取出。Unity 无入口点来源，恒为空。

### 6.2 留给后续批次的事项（本轮未做）

| 事项 | 批次 |
|---|---|
| Registry 跨 `identify()` / `project_stack()` 共享一次解析（见 §3 说明） | 待定（如需，建议 B-β 讨论时决定） |
| `ProjectContextService` 使用 `project_stack()` 推断 / 写入 `project_type` | B-β |
| 扫描器忽略列表与设计 §3.2 的差异 | B-γ |
| `ProjectStack` 是否落库（新列或新表） | 设计层决定，未在 B-α 范围内 |

### 6.3 风险

- 低：所有行为变更都有测试覆盖；落库格式有逐字节断言；`detect()` 未变。
- 环境：系统 Python 缺 `requests`，必须用 `.venv` 运行完整套件（既有问题，与本轮无关）。

---

## 7. 本轮变更清单

```
修改：
  app/projects/adapter_base.py
  app/projects/adapters/python_adapter.py
  app/projects/adapters/unity_adapter.py
  app/projects/adapters/web_adapter.py
  app/projects/registry.py
  app/projects/context_builder.py
  tests/test_p1_4_a_protocol.py
新增：
  tests/test_p1_4_b_alpha_project_stack.py
  docs/reports/P1_4_B_ALPHA_REPORT.md（本文件）
```

> 注：`git diff` 显示 `registry.py` 中的 `identify()` / `project_stack()` 也出现在差异里，这是因为
> 它们与 `app/projects/__init__.py`、`app/projects/service.py` 等 P1.4-A 的改动同处未提交的工作区；
> 本轮对 `registry.py` 的实际修改只有 `project_stack()` 中 verdict 方法名与模块 docstring。

未 Commit、未 Push，等待审查与人工验收。
