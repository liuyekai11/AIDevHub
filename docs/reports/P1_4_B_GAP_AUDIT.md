# P1.4-B 开发前缺口盘点（只读）

日期：2026-11-27　分支：`feature/p1.3-provider-manager`　基线提交：`f36856c`
本轮性质：**只读盘点**。未修改任何代码、数据库、配置、测试；未执行迁移；未提交、未推送。

依据：`docs/tasks/P1_4_PROJECT_CONTEXT_MANAGER.md`（§2 架构、§3.2 扫描器、§3.3 技术栈探测、
§3.4 Git Context、§5.2 预算、§6 文件清单、§7.B 阶段、§8 测试方案、§10 验收标准）、
`docs/development/DEVELOPMENT_STATUS.md`、`docs/development/CHANGELOG.md`、当前代码。

---

## 0. 结论先行

**P1.4-B 的“探测层”整体已经落地并被测试覆盖**（B1 Scanner、B2 Git、B3 三个 Adapter 均有
独立提交：`ef0dd72`、`f55ea69`、`a04cc01`；此后 `bd5784a` 又强化了扫描器）。本轮全量
`2005 passed / 25 skipped`，与 P1.4-A 报告记录的基线一致。

因此 **P1.4-B 不需要重新开发**。真正的缺口只有一类：**P1.4-B 与 P1.4-A 新增协议之间的
衔接没有完成**——三个内置 Adapter 都没有实现 `detect_stack()`，于是
`AdapterRegistry.project_stack()` 对任何真实项目都返回 `(adapter, None)`，
`ProjectStack` 在运行期从未被生产；同时 `Project.project_type` 也从未由探测器推断。

属于“可选增强”的缺口（设计未明示为必须）：Adapter 输出中无入口点 → `ProjectStack.entry_points`
没有数据来源；设计 §5.2 的“每 256 个文件检查一次时间预算”在实现中是在 **每个目录** 检查
（更频繁，安全性不降，仅与设计文字不同）。

---

## 1. P1.4-B 正式任务清单（来自设计文档）

| # | 设计条款 | 要求 |
|---|---|---|
| T1 | §3.2 扫描器 | 返回文件树摘要、目录结构、类型直方图、入口文件、构建/锁文件清单 |
| T2 | §3.2 / §5.2 预算 | `max_files` / `max_bytes` / `max_depth` / `max_seconds` 四维独立，任一触发 `truncated=True`，**不抛异常**；只 stat 不读正文 |
| T3 | §3.2 跳过规则 | 默认 + Unity/Web/Python 补充目录（`.git`、`node_modules`、`venv`、`.venv`、`Library`、`Temp`、`Logs`、`site-packages`、`dist`、`build`、`target`、`bin`、`obj`、`.idea`、`.vscode`、`*.egg-info`、`.next`、`.nuxt` 等） |
| T4 | §8 测试方案 | 预算四上限各自截断；跳过目录确实未进入；深度限制；空目录；权限错误不崩溃 |
| T5 | §3.4 Git Context | 只读 `subprocess.run`；分支 / 最近提交 / 状态摘要 / 是否仓库 / 远程地址；默认 10s 超时；非仓库返回 `None` 不抛错；长度截断 |
| T6 | §8 测试方案 | 真实 tmp 仓库：branch/commit/status 正确；非 git 全 None；无 git 环境 skip |
| T7 | §3.3 Python Adapter | `pyproject.toml` / `requirements*.txt` / `setup.py` / `Pipfile`；提取依赖、Python 版本、包管理器 |
| T8 | §3.3 Unity Adapter | `ProjectSettings/ProjectVersion.txt` / `Assets/` / `Packages/manifest.json`；提取编辑器版本、包 |
| T9 | §3.3 Web Adapter | `package.json` / 前端配置；框架（vue/react/svelte/…）、构建器 |
| T10 | §8 测试方案 | python/unity/web 各自 fixture 正确；互不误判；`identify` 顺序 |
| T11 | §3.3 | `AdapterRegistry.detect(path)`：注册顺序第一个识别成功者胜出；全部不中 → `project_type="unknown"` |
| T12 | §6 / §7.B | 新增 `tests/test_project_scanner.py`、`tests/test_git_context.py`、`tests/test_adapters.py`；`app/core/config.py` 加扫描预算配置（带默认值） |
| T13 | §10.3 / §10.8 | 全量测试通过、无回归；新增测试全部离线；未新增第三方依赖 |

> 说明：设计 §3.3 还要求 `stack(path) -> TechStack | None` 与字段集 `language/framework/
> package_manager/python_version/entry_points/confidence`；该 DTO 在 P1.4-A 以
> `ProjectStack` 之名落地（见 `P1_4_A_REPORT.md` §3.2），原 `TechStack` 保留为多条目记录。

---

## 2. 每项当前实现位置与实际状态

状态口径：**完整** = 实现 + 测试均满足设计；**缺口** = 有代码但未满足设计条款；
**缺失** = 无实现；**不一致** = 实现与设计文字不同但语义等价或更严。

| # | 实现位置 | 状态 | 证据 |
|---|---|---|---|
| T1 | `app/projects/scanner.py:299` `ProjectScanner.scan` → `ScanResult`（`to_profile_summary` 输出目录树 / 扩展名与字节直方图 / 分类计数 / `entry_files` / `manifest_files` / `key_files`）；落库经 `app/projects/service.py:472` `scan_project` → `ProjectProfile.structure_summary` | **完整** | `tests/test_project_scanner.py:49-283` |
| T2 | `scanner.py:208` `ScanBudget(max_files=20000, max_total_bytes=200MB, max_depth=12, max_seconds=30)`；`_budget_hit`、`truncated`/`budget_hit` 标记；`service.scan_project` 写 `ScanStatus.TRUNCATED/COMPLETED`，`ScanPathError` 才转 `failed` | **完整** | `test_project_scanner.py:344-407`（四预算）；`:457` 不读正文；`:486-611` 服务编排 |
| T3 | `scanner.py:49` `DEFAULT_IGNORE_DIRS` = `.git .vs node_modules .venv venv Library Temp Obj Build Builds Logs __pycache__ .pytest_cache`（大小写不敏感）；`layout.py:36` `PROBE_SKIP_DIRS` 供 Adapter 用 | **部分**：设计清单中的 `site-packages`、`*.egg-info`、`dist`、`target`、`bin`、`.idea`、`.vscode`、`.next`、`.nuxt` **不在扫描器忽略表**（其中 `dist`/`target`/`site-packages` 等在 Adapter 的 `PROBE_SKIP_DIRS` 中有）。后果：Python 项目的 `.venv/site-packages` 因 `.venv` 被忽略而不会进入，但仓库根下的 `dist/`、`build/`（`build` 已忽略）与 `*.egg-info` 会计入统计 | 设计 §3.2 跳过表 vs `scanner.py:49-63` |
| T4 | 同 T1 测试文件 | **完整**（权限错误、软链接跨根 2 项在 Windows 自动跳过） | `test_project_scanner.py:409-456` |
| T5 | `app/projects/git_analyzer.py:121` `GitAnalyzer`（`analyze()` 返回 `GitInfo`）：`ALLOWED_SUBCOMMANDS` 白名单、`shell=False`、`GIT_TERMINAL_PROMPT=0`、`timeout=10`、`GitNotInstalledError`/`GitTimeoutError` 自吞；分支、HEAD、游离、工作区计数、upstream/ahead/behind、远程（`sanitize_remote_url`）、最近 10 条提交。落库经 `service.refresh_git` → `create_git_snapshot`（10 条保留） | **完整（有强化）**：额外区分“目录位于他人工作区内（无自己的 `.git`）”与真实仓库；非仓库 `is_repo=False` 不抛；**例外**：项目目录含 `.git` 但不可读时服务层抛 `ProjectError`（`service.py:431`），这是对设计的收窄 | `tests/test_git_analyzer.py`（39 项，2 项注入式：无 git / 超时） |
| T6 | 同 T5 | **完整** | `test_git_analyzer.py:65-487`，`conftest.py:16` 提供 `.git` 隔离 |
| T7 | `adapters/python_adapter.py:66` `PythonAdapter`：PEP 621 / Poetry / `requirements*.txt` / `setup.cfg` / `Pipfile` / `poetry.lock` / `uv.lock`；框架仅从依赖推断；包管理器 poetry/uv/pipenv/pip；版本取 `requires-python` 或 Poetry `python` | **完整** | `tests/test_stack_detector.py:71-210` |
| T8 | `adapters/unity_adapter.py:52` `UnityAdapter`：三项结构标记至少两项 + 必须含 Unity 专有标记；`ProjectVersion.txt` 版本；`manifest.json` 包；URP/HDRP 等管线写入 `tools` | **完整** | `test_stack_detector.py:212-285` |
| T9 | `adapters/web_adapter.py:116` `WebAdapter`：`package.json`、锁文件、`vite/next/nuxt/angular/webpack/svelte/astro` 配置；框架优先级与宿主隐含视图层；npm/yarn/pnpm/bun；monorepo 每包一条 | **完整** | `test_stack_detector.py:287-480` |
| T10 | 同上 | **完整**（互不误判、注册顺序无关的稳定排序、单 Adapter 异常隔离） | `test_stack_detector.py:376-560` |
| T11 | `registry.py:33` `detect(path) -> List[TechStack]`（**全部** Adapter 结果，P1.3/B3 语义）；`registry.py:48` `identify(path)`（**注册顺序首个**，P1.4-A 新增）；`registry.py:68` `project_stack(path)`（P1.4-A 新增）；**`project_type` 推断缺失** | **部分**：注册顺序识别已有（`identify`），但“胜出者 → `Project.project_type` 写库”在 `ProjectContextService` 中**不存在**（`service.py` 中 `project_type` 只在注册时由调用方传入，`models.py:84` 默认 `unknown`） | `test_p1_4_a_protocol.py:107-233`；`grep project_type= app/projects/service.py` 仅注册处 |
| T12 | `tests/test_project_scanner.py`(616 行)、`tests/test_git_analyzer.py`(491 行)、`tests/test_stack_detector.py`(873 行)、`tests/test_stack_service.py`(267 行)；`config.py:38-42` `scan_max_files/scan_max_total_bytes/scan_max_depth/scan_max_seconds`（环境变量可覆盖），`service._default_scanner` 使用 | **完整（文件名不同）**：设计写 `test_git_context.py`/`test_adapters.py`，实现为 `test_git_analyzer.py`/`test_stack_detector.py`；内容等价 | 见 §4 |
| T13 | `.venv` 下 `pytest` → `2005 passed, 25 skipped`（154.69s）；被测套件未引入新依赖（`os.walk` / `subprocess` / 标准库） | **完整** | 本轮实测，见 §4.1 |

### 2.1 P1.4-A 协议衔接（用户重点第 6 项）

| 衔接点 | 现状 | 状态 |
|---|---|---|
| `ProjectStack` DTO + `detect_stack(path)` 协议 | `adapter_base.py:174/249` 已定义；registry 已通过 `getattr` 调用 | 协议就绪 |
| 三个内置 Adapter 实现 `detect_stack` | **均未实现**（`grep detect_stack app/projects/adapters/` 无结果） | **缺口** |
| `registry.project_stack(path)` | 代码正确，但真实项目实测返回 `(adapter, None)` | **缺口（因上一层）** |
| `registry.identify(path)` | 实测：Python→`python`、Web→`web`、Unity→`unity`，正确 | 可用 |
| `registry.detect(path)` | 实测：多栈（`python`+`web`）正常返回 | 可用 |
| `detect_stack` 调用的唯一生产方 | **无**：`service.detect_stack(project_id)` 走的是 `detect_with_errors`（多条目 `TechStack`），不调用 `project_stack`；UI 与 `scripts/real_unity_hmi_acceptance.py` 也只走 `service.detect_stack` | 未接线 |
| `ProjectStack.entry_points` 数据来源 | Scanner 有 `entry_files`，但 Adapter 的 `stack()` 不产出入口点；`ProjectStack` 无生产方 | 无来源（可选增强） |
| 命名碰撞风险 | 协议方法名 `detect_stack`（单项目判定）与 `ProjectContextService.detect_stack`（多栈检测+落库）同名异义 | 待决策（见 §7） |

### 2.2 GUI / 服务调用现状

| 入口 | 调用 | 位置 |
|---|---|---|
| 项目页「扫描」 | `ProjectContextService.scan_project`（后台线程 `_start`） | `app/ui/projects_page.py:654` |
| 项目页「技术栈」 | `ProjectContextService.detect_stack` | `projects_page.py:672`、`app/ui/app_services.py:282` |
| 项目页「刷新 Git」 | `ProjectContextService.refresh_git` | `projects_page.py:684` |
| 扫描摘要展示 | 读 `structure_summary.budget_hit` 等 | `projects_page.py:380` |
| **未接线** | `AdapterRegistry.project_stack` / `ProjectStack` / `project_type` 推断 | 无任何调用方 |

---

## 3. 已完成且无需重复开发的功能

1. **目录扫描器**（`scanner.py` + `service.scan_project`）：四维预算、截断标记、只读元数据、
   软链接不跟随、越界拦截、逐条错误记录、key-file 预扫（Unity 版本 / 清单不被资产目录耗尽预算
   吞掉）、code-first 保底、`Settings.scan_max_*` 覆盖。测试 39 项 + GUI 冒烟可用。
2. **Git Context**（`git_analyzer.py` + `service.refresh_git`）：只读白名单子命令、超时/缺 git
   自吞、中文与空格文件名、脱敏远程、快照保留 10 条。测试 39 项。
3. **三个 Adapter**（`adapters/`）：证据驱动、白名单清单读取（≤1 MiB、拒软链、不越根）、
   有界目录探测（`layout.py`）、互不误判。测试 57 项 + 服务层 16 项。
4. **配置项** `scan_max_*` 及其接线。
5. **现有测试与自动隔离**：全部使用 `tmp_path` 临时库 / 临时目录；本轮前后真实库
   sha256 `414624fd…`、mtime `2026-11-27 16:15:37` 均未变化。

---

## 4. 尚未完成的功能及具体缺口

| 编号 | 缺口 | 具体内容 | 影响 | 建议级别 |
|---|---|---|---|---|
| G1 | **Adapter `detect_stack` 未实现** | 在 `PythonAdapter` / `UnityAdapter` / `WebAdapter` 上实现 `detect_stack(path) -> ProjectStack | None`，从已有 `stack()` 结果映射（`language/framework/package_manager`，`python_version` 取自 Python `version` 字段，`entry_points` 需新增来源），**不重复解析清单**（复用同一 `ManifestReader` 与解析结果） | `project_stack()` 永远返回 `None` 判定；`ProjectStack` 无生产方 | P1 |
| G2 | **`project_stack` 未接线到服务与 `project_type`** | `ProjectContextService` 无“判定项目类型并写入 `Project.project_type`”的方法；UI 的「技术栈」只写 `detected_stack`，不写 `project_type` | 设计 §3.3 “全部不中 → `project_type='unknown'`”只在注册默认值上成立，识别成功也不回填 | P1 |
| G3 | **适配器职责重复** | `detect_stack` 若独立解析会与 `stack()` 第二次读同一批清单，违反 B3 “同一检测内不重复读取”的设计与 `test_detection_never_reads_a_manifest_twice` 的精神 | 性能与一致性风险 | P1（在 G1 内一并解决） |
| G4 | **扫描器忽略表与设计不一致** | `dist`、`target`、`bin`、`site-packages`、`*.egg-info`、`.idea`、`.vscode`、`.next`、`.nuxt` 未在 `DEFAULT_IGNORE_DIRS` | Web 项目 `dist/`、Python `*.egg-info` 进入统计，可能挤占预算（对 Unity 无影响） | P2（需确认是否属 B1 “设计补充”之外的有意取舍，`bd5784a` 已调整过该表） |
| G5 | **时间预算检查粒度** | 实现按“每个目录 + 每个文件”检查，设计写“每 256 个文件检查一次” | 行为更严（不会更慢发现超时），无功能损失 | 记录即可 |
| G6 | **`ProjectStack.entry_points` 无来源** | Scanner 已有 `entry_files`；Adapter 结果无入口点字段 | 若 `detect_stack` 映射时留空数组，字段恒为空 | P3（可选增强） |
| G7 | **测试文件名与设计不同** | `test_git_analyzer.py` / `test_stack_detector.py` 对应设计 `test_git_context.py` / `test_adapters.py` | 仅追溯成本；无需改名 | 记录即可 |
| G8 | **`detect_stack` 方法名重载** | Adapter 协议 `detect_stack(path)` vs `ProjectContextService.detect_stack(project_id)` | 阅读易混；已在 P1.4-A 备注 | 待用户决策（§7） |
| G9 | **扫描器权限错误用例在 Windows 跳过** | `test_permission_denied_subdirectory_is_recorded_not_fatal` 在 Windows 无效 | 平台测试覆盖缺口 | 记录即可 |
| G10 | **Git 前端缺失的真实环境用例为注入式** | 缺 git / 超时两项用注入模拟 | 可接受 | 记录即可 |

---

## 5. 建议的最小实施顺序

> 本轮不实施。以下为下一轮（若批准）的最小批次划分，**每批独立可测**。

| 批次 | 内容 | 触及文件 | 不触及 |
|---|---|---|---|
| **B-α：协议映射（G1/G3，含 G6 的最小实现）** | 三个 Adapter 实现 `detect_stack()`：把行 `stack()` 的结果映射为 `ProjectStack`；实现上让 `detect_stack` 复用 `stack()` 的解析缓存（例如在同一适配实例上保存最近一次结果，或抽出一个“分析一次 → 产出两视图”的内部方法），保证 `identify + stack + detect_stack` 不重复读清单；`entry_points` 暂用 Python `[project.scripts]` / `package.json` 的 `scripts` 作为可选来源（若实现成本高，可先返回 `[]` 并在报告注明） | `app/projects/adapters/*.py` | DB、服务、UI |
| **B-β：服务接线（G2）** | 新增一个显式方法（如 `ProjectContextService.identify_project_type(project_id)` 或并入 `detect_stack` 的返回），用 `registry.project_stack` 得出第一个胜出 Adapter，写 `Project.project_type`（`unknown` 表示全部不中）；**显式触发**，启动时不自动执行；不触碰 Knowledge / `detected_stack` 其它列 | `app/projects/service.py`、必要时 `app/ui/app_services.py` | Scanner / Git 核心 |
| **B-γ（可选）：忽略表对齐（G4）** | 经确认后把设计中但缺失的目录加入扫描器默认忽略表，补 1–2 项测试 | `app/projects/scanner.py` | 其它 |

B-α 与 B-β 不可颠倒：服务接线依赖 Adapter 的 `detect_stack` 存在。

---

## 6. 每批开发对应的验收标准

### B-α 验收
1. `PythonAdapter/UnityAdapter/WebAdapter` 各实现 `detect_stack()`；对非目标项目返回 `None`。
2. `default_registry().project_stack(path)`：Python 项目 → `(python_adapter, ProjectStack(language="Python", package_manager=…))`；Unity → `framework="Unity"`；Web → `framework` 为识别到的框架；非项目 → `None`。
3. `ProjectStack.python_version` 对 Python 项目取自 `requires-python` / Poetry `python`；其它类型为 `None`。
4. 单次 `identify() + stack() + detect_stack()` 对同一清单文件**只读一次**（以 `ManifestReader` 计数或 monkeypatch 打开次数断言）。
5. `registry.detect()` 行为与既有 B3 测试逐项不变；全量 `pytest` 无回归（≥ 2005 passed）。
6. 新用例全部使用 `tmp_path`，离线，不读真实库。

### B-β 验收
1. 对注册的 tmp 项目调用新方法后，`Project.project_type` 分别为 `python` / `unity` / `web`；无法识别 → `unknown`。
2. 调用为显式；应用启动不触发；不修改 `ProjectProfile.detected_stack`、Knowledge、Git Snapshot、ScanRun。
3. 未识别 / 路径不存在时不抛未包装异常（项目不存在仍抛 `ProjectNotFoundError`）。
4. 服务层测试 + 进程内真实库隔离（`tmp_path` 库）通过；全量无回归。

### B-γ 验收（如批准）
1. 在含 `dist/`、`*.egg-info/`、`.next/` 的合成树上，这些目录不计入 `files_scanned`，且记入 `ignored_dirs`。
2. 全量无回归；`data/ai_dev_hub.db` 迁移前后哈希不变（扫描器不触库）。

---

## 7. 需要用户决策的点

1. `project_type` 回填放在 **`detect_stack` 内部**（一次调用同时完成多栈检测与单类型判定），还是**独立的新方法**（职责单一，UI 可分别触发）？
2. Adapter 协议方法名 `detect_stack`（单项目判定）与 `ProjectContextService.detect_stack`（多栈检测）同名异义：是否在 B-α 中给协议方法更名（例如 `project_stack(path)` 或 `stack_verdict(path)`）？改名会触及 P1.4-A 协议与 `test_p1_4_a_protocol.py`（该轮已验收）。
3. `ProjectStack.entry_points` 是否要在 B-α 中实现真实来源（Python `[project.scripts]`、`package.json.scripts`），还是先以 `[]` 占位？
4. G4（扫描器忽略表与设计不一致）是否纳入本轮后续批次，还是维持现状（`bd5784a` 的调整可能是有意的）？

---

## 8. 本轮执行记录与安全声明

### 8.1 测试结果（真实运行）

```
.venv/Scripts/python -m pytest tests/test_project_scanner.py tests/test_git_analyzer.py \
    tests/test_stack_detector.py tests/test_stack_service.py \
    tests/test_p1_4_a_protocol.py tests/test_p1_4_a_database.py -q
→ 190 passed, 5 skipped in 35.10s

.venv/Scripts/python -m pytest -q
→ 2005 passed, 25 skipped in 154.69s
```

> 注：系统默认 `python` 解释器缺少 `requests`，直接运行全量会有 9 个 Provider 测试模块
> 收集失败；**这是解释器环境问题，不是代码问题**，改用项目 `.venv` 后全量通过。该现象
> 与本轮无关，不在本报告处置范围。

### 8.2 行为实测（临时目录，运行后已删除）

| 夹具 | `detect()` | `identify()` | `project_stack()` |
|---|---|---|---|
| Python（`pyproject.toml` + FastAPI） | `[('python','demo','FastAPI'), ('web','fe','React','frontend')]` | `python` | `(PythonAdapter, None)` |
| Web（React + Vite） | `[('web','fe','React')]` | `web` | `(WebAdapter, None)` |
| Unity（`ProjectSettings` + `Assets` + `Packages`） | `[('unity','Unity','Unity')]` | `unity` | `(UnityAdapter, None)` |

确认 G1：`project_stack` 的第二项对三个内置 Adapter 恒为 `None`。

另：Scanner 对含 `frontend/package.json` 的 Python 项目，`manifest_files` 正确列出
`frontend/package.json` 与 `frontend/package-lock.json`（语义无问题，仅为观察记录）。

### 8.3 是否触碰真实数据库：否

| 时点 | sha256（前 16 位） | 大小 | mtime |
|---|---|---|---|
| 本轮测试前 | `414624fdf47d3b21` | 61440 | 2026-11-27 16:15:37 |
| 全量测试后 | `414624fdf47d3b21` | 61440 | 2026-11-27 16:15:37（未变） |

未执行迁移；未读取 `.env` 或 `data/provider_credentials.json`；未修改 `_probe_wire.py`、
`docs/reports/_r18_reachpath_enumerator.py` 等未跟踪文件。

---

本轮完成，已停止，等待审查。未开始 P1.4-B 开发，未修改任何代码，未 Commit、未 Push。
