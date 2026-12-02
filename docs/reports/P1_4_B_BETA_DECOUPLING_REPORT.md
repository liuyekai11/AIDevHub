# P1.4-B-β 补充整改报告：扫描忽略与文件访问规则解耦

日期：2026-11-30　分支：`feature/p1.3-provider-manager`　基线提交：`f36856c`
本轮性质：**只做 B-β 补充整改**（扫描忽略 ↔ 文件访问规则解耦）。未进入 B-γ；
未 Commit、未 Push；未修改 `app/ai/**`；未新增第三方依赖；未改真实数据库、用户数据与凭据；
未删除或弱化既有测试。

前置：B-β 四项工作（[P1_4_B_BETA_REPORT.md](P1_4_B_BETA_REPORT.md)）已完成并通过测试。
本轮未触碰其中三项——`identify_project_type()`、`module_root()`、`ManifestReader` 读取机制均原样保留。

---

## 0. 结论先行

- 两套规则已拆开：扫描器用 `SCAN_IGNORE_DIRS`（原 13 条 + 设计 §3.2 新增 8 条），
  助手读写用 `file_access.DEFAULT_IGNORE_DIRS`（只有原来那 13 条），二者不再引用同一个常量。
- B-β 新增的 8 个扫描忽略目录**全部保留**，扫描行为不变。
- 助手对 `vendor/`、`bin/`、`dist/`、`target/`、`coverage/`、`UserSettings/`、`.next/`、`.nuxt/`
  下**指名文件**的读取与写入恢复为可用；`.git`、`node_modules`、`.venv`、`Library`、`Build`
  等原有沙箱规则**照旧拒绝**，且越界、大小、符号链接等检查不受影响。
- 全量测试 **2105 passed / 25 skipped**，0 failed；真实数据库指纹未变。
- 一个**未解决的设计问题**已确认并如实记录（§7.1）：`build/` 这类“扫描器从来不跳过、
  助手却读不到”的目录，本轮按约束未改。

---

## 1. 修改文件清单

| 文件 | 修改 |
|---|---|
| `app/projects/scanner.py` | `DEFAULT_IGNORE_DIRS` 恢复为原 13 条（不再含设计新增名）；新增 `SCANNER_EXTRA_IGNORE_DIRS`（8 条）与 `SCAN_IGNORE_DIRS`（两者合并）；`ProjectScanner` 默认改用 `SCAN_IGNORE_DIRS`；模块 docstring 写明扫描规则与访问规则分离；`__all__` 补两个新常量 |
| `app/projects/file_access.py` | 不再从 scanner 导入 `DEFAULT_IGNORE_DIRS`，改为**本模块自有的** `DEFAULT_IGNORE_DIRS`（与原 13 条逐一相同），带说明注释；`__all__` 导出；`FILE_ACCESS_VERSION` 1.1 → 1.2 |
| `app/projects/file_write.py` | **未改代码**：它从 `file_access` 导入 `DEFAULT_IGNORE_DIRS` 作为默认参数，随访问层一起与扫描器脱钩 |
| `tests/test_file_access.py` | 耦合断言 `test_ignore_rules_come_from_the_scanner` → `test_access_rules_are_not_the_scanners_list`；访问拒绝用例改为参数化访问列表本身；新增 8 个“仅扫描器忽略的目录仍可读”用例、8 个“仍受边界约束”用例、1 个搜索仍跳过构建产物的用例、1 个调用方自定义列表的用例 |
| `tests/test_file_write.py` | 新增 8 个“仅扫描器忽略的目录可写”用例、1 个自定义列表拒绝用例 |
| `tests/test_project_scanner.py` | 新增 `test_scanner_extra_names_are_skipped_too`（读取 `SCANNER_EXTRA_IGNORE_DIRS`，后续新增名自动覆盖） |
| `tests/test_p1_4_b_beta_identify.py` | 忽略规则小节改为分别断言两套列表；原“默认名并集”用例改为“访问规则不随扫描器增长”，并实测 `vendor/` 可读、`.git` 拒绝 |

`app/projects/file_write.py` 没有改动，下面是它随 `file_access` 一起脱钩的证据：

```
$ ./.venv/Scripts/python.exe -c "import app.projects.file_write as fw; print(fw.ProjectFileWriter.__init__.__defaults__)"
(None,)                    # 默认参数 = file_access.DEFAULT_IGNORE_DIRS（访问规则）
```

---

## 2. 两套规则的定义及调用关系

### 2.1 定义

| 规则集 | 位置 | 内容 | 用途 |
|---|---|---|---|
| 扫描忽略（原） | `scanner.DEFAULT_IGNORE_DIRS` | `.git .vs node_modules .venv venv Library Temp Obj Build Builds Logs __pycache__ .pytest_cache`（13） | 扫描器原有规则 |
| 扫描忽略（新增） | `scanner.SCANNER_EXTRA_IGNORE_DIRS` | `dist target bin vendor UserSettings coverage .next .nuxt`（8） | 设计 §3.2 默认，只影响扫描预算 |
| 扫描忽略（生效） | `scanner.SCAN_IGNORE_DIRS` | 上两者拼接（21） | `ProjectScanner` 默认值 |
| 访问忽略 | `file_access.DEFAULT_IGNORE_DIRS` | 与原 13 条逐字一致 | `ProjectFileAccess` 与 `ProjectFileWriter` 默认值 |

### 2.2 调用关系（改动后）

```
                         ┌─ DEFAULT_IGNORE_DIRS (13)
scanner.SCAN_IGNORE_DIRS ┤
                         └─ SCANNER_EXTRA_IGNORE_DIRS (8)
                                    │
                         ProjectScanner.__init__(ignore_dirs=None)
                                    │  ← 只有扫描器读这张表
                                    ▼
                             scan walk（预算、目录树、统计）

                         file_access.DEFAULT_IGNORE_DIRS (13, 自有)
                                    │
             ┌──────────────────────┴──────────────────────┐
   ProjectFileAccess(ignore_dirs=…)            ProjectFileWriter(ignore_dirs=…)
       读 / 搜索 / 列目录                          写（内部再建 ProjectFileAccess）
```

两棵树之间**没有引用**：`grep` 结果只有 `file_access.py` 注释里提到 `SCAN_IGNORE_DIRS` 作为说明，
代码层不 import。

### 2.3 为什么访问规则不跟着扫描器长

- 扫描器是**预算驱动**的遍历：跳过构建产物是为了把文件数/字节预算留给项目自己的代码。
- 助手是**请求驱动**的：用户说“看下 `vendor/xyz/index.js`”，就应该能读到；这是 F2 文件访问的
  既有能力，B-β 之前一直成立。
- 沙箱类目录（`.git`、`node_modules`、虚拟环境）不是“预算问题”而是“安全/意义问题”
  （凭据、第三方二进制、解释器），它们才应该出现在访问拒绝表里。

### 2.4 安全边界没有被放松

访问层与写入层的其他检查与 `ignore_dirs` 完全无关，均保持原样并有既有测试守护：
路径规范化与越界拒绝（`path_outside_project`）、文件大小上限、二进制拒绝、符号链接拒绝、
Windows 句柄/重解析点检查、写入前的原文件摘要与回滚。本轮新增的用例也逐条覆盖了
“目录放开了，但越界仍然拒绝”（`tests/test_file_access.py::test_scanner_only_directories_are_still_bounded`、
`test_a_caller_may_add_ignore_names_but_not_drop_the_sandbox`）。

---

## 3. 具体目录行为对照表

下表来自本轮实测（临时目录 + 真实 `ProjectScanner` / `ProjectFileAccess`，逐目录跑一遍），
不是根据常量推断：

| 目录 | 扫描器 | 助手读取 `目录/文件` | 助手写入 | 备注 |
|---|---|---|---|---|
| `dist` | 跳过 | **可读** | 可写 | 设计新增，仅扫描忽略 |
| `target` | 跳过 | **可读** | 可写 | 同上 |
| `bin` | 跳过 | **可读** | 可写 | 同上 |
| `vendor` | 跳过 | **可读** | 可写 | 同上 |
| `UserSettings` | 跳过 | **可读** | 可写 | Unity 编辑器用户设置 |
| `coverage` | 跳过 | **可读** | 可写 | 同上 |
| `.next` | 跳过 | **可读** | 可写 | 同上 |
| `.nuxt` | 跳过 | **可读** | 可写 | 同上 |
| `node_modules` | 跳过 | 拒绝 `ignored_path` | 拒绝 | 原有沙箱 |
| `.git` | 跳过 | 拒绝 `ignored_path` | 拒绝 | 原有沙箱 |
| `.venv` / `venv` | 跳过 | 拒绝 `ignored_path` | 拒绝 | 原有沙箱 |
| `Library` / `Temp` / `Obj` / `Build` / `Builds` / `Logs` | 跳过 | 拒绝 `ignored_path` | 拒绝 | Unity 构建/缓存 |
| `.vs` / `__pycache__` / `.pytest_cache` | 跳过 | 拒绝 `ignored_path` | 拒绝 | 原有沙箱 |
| `out` | 扫描 | 可读 | 可写 | 两张表都没有 |

（写入列由 `tests/test_file_write.py::test_w1_scanner_only_directories_are_writable` 与
`test_w1_ignored_directories_are_refused` 验证。）

---

## 4. 新增和修改的测试

**新增（46 个测试用例）**

| 文件 | 用例 | 保护的行为 |
|---|---|---|
| `test_file_access.py` | `test_scanner_only_directories_stay_readable[×8]` | 8 个仅扫描器忽略的目录下指名文件可读 |
| `test_file_access.py` | `test_scanner_only_directories_are_still_bounded[×8]` | 开放目录后越界仍拒绝 |
| `test_file_access.py` | `test_search_still_skips_the_scanners_build_output` | 指名读取放开 ≠ 搜索放开 |
| `test_file_access.py` | `test_a_caller_may_add_ignore_names_but_not_drop_the_sandbox` | 调用方自定义列表时平台检查照常 |
| `test_file_write.py` | `test_w1_scanner_only_directories_are_writable[×8]` | 8 个目录下可写且落盘校验通过 |
| `test_file_write.py` | `test_w1_extra_names_added_by_the_caller_are_still_refused` | 写入层自定义列表生效 |
| `test_project_scanner.py` | `test_scanner_extra_names_are_skipped_too` | 扫描器确实跳过新增名 |

合计：`test_file_access.py` 18、`test_file_write.py` 9、`test_project_scanner.py` 1，
`test_p1_4_b_beta_identify.py` 0（该文件的用例数是替换而非净增）。

**修改（4 项）**

| 文件 | 内容 |
|---|---|
| `test_file_access.py` | `test_ignore_rules_come_from_the_scanner`（原断言两表相同）→ `test_access_rules_are_not_the_scanners_list`（断言两表**不共享**且内容等于原规则）。原意相反，但这是本轮任务要求的行为变化，不是弱化：新用例断言更强（对象不同、内容精确相等、扫描表 = 原表 + 新增表） |
| `test_file_access.py` | `test_ignored_directories_are_refused` 参数化源由扫描器表改为访问表本身 |
| `test_p1_4_b_beta_identify.py` | `test_design_defaults_are_ignored_by_the_scanner` 改为直接使用 `DESIGN_EXTRA` / `SCAN_IGNORE_DIRS`；`test_ignore_defaults_do_not_claim_the_existing_rules` → `test_access_rules_do_not_grow_with_the_scanner` |
| `tests/test_p1_4_b_beta_identify.py` | 增加模块级 `import pytest`（原只在个别用例内局部导入） |

各文件收集数：`test_file_access.py` 146、`test_file_write.py` 64、`test_project_scanner.py` 59、
`test_p1_4_b_beta_identify.py` 30。没有删除任何用例。

---

## 5. 相关测试与全量测试结果

```
./.venv/Scripts/python.exe -m pytest tests/test_file_access.py tests/test_file_write.py \
    tests/test_project_scanner.py tests/test_p1_4_b_beta_identify.py -q
  286 passed, 13 skipped in 9.67s          （连续 3 次一致：8.88s / 11.63s / 16.37s）

./.venv/Scripts/python.exe -m pytest -q
  2105 passed, 25 skipped in 161.12s      （0 failed / 0 error）

./.venv/Scripts/python.exe -W error::SyntaxWarning -c \
  "import app.projects.file_access, app.projects.file_write, app.projects.scanner"
  imports ok
```

对照：本轮开始前全量 **2085 passed / 25 skipped**；本轮 **2105 passed / 25 skipped**，
净增 **20**，skip 数不变。

逐文件 collect 核对（测后 / 测前；测前＝当前收集数减去本轮新增用例，用 `--collect-only -k`
排除新增用例实测，不是估算）：

| 文件 | 本轮前 | 本轮后 | 差 |
|---|---|---|---|
| `test_file_access.py` | 129 | 146 | +17 |
| `test_file_write.py` | 55 | 64 | +9 |
| `test_project_scanner.py` | 58 | 59 | +1 |
| `test_p1_4_b_beta_identify.py` | 30 | 30 | 0 |
| 四个文件合计 | 272 | 299 | +27 |

四个文件净增 27，全量净增 20——差值 7 来自被改写用例的替换：原 `test_ignored_directories_are_refused`
参数化扫描器表的 21 项，现在参数化访问表的 13 项（−8），其余改动为 1:1 替换。

## 6. 真实数据库未修改的证明

`data/ai_dev_hub.db`（全量测试之后）：

| 项目 | 值 |
|---|---|
| sha256 | `414624fdf47d3b210a0fd639a91dbe49f805746cbfa9ce8e9fef0c3a204e910a` |
| 大小 | 61440 字节 |
| mtime | `2026-11-27 16:15:37` |

与本轮开始前（B-β 报告 §7 记录）完全一致。本轮所有测试只用临时 SQLite 与 `tmp_path`。

---

## 7. 遗留问题

1. **`build/` 仍不可读（已定位原因，按约束未改）**：
   实测 `ProjectFileAccess.read_text("build/config.json")` 返回 `ignored_path`。
   原因不是另有一处硬编码，而是访问表的 `"Build"` 条目与大小写不敏感比较
   （`ignore_dirs` 一律 lower 后比对，Windows 路径也不是问题）把 `build/` 一并拦下。
   B-β 的实测对象之一就是 `D:\mon\DFHMI03\build\config.json`，所以“能否读到
   Unity 的 `build/config.json`”仍然是否定的。
   **这属于“保留原来明确禁止访问的目录规则”的范围，本轮按约束未改动**。
   若希望放行 `build/`（例如让助手读到 Unity 的企业构建配置），需要单独决定
   `"Build"` 是否应继续作为访问拒绝项——它同时是 Unity 的构建输出目录。这不影响本次解耦
   目标（两张表已分开、访问表未随扫描器增长）。
2. **`ignore_dirs` 是“替换”而非“追加”**：调用方传入自定义列表会整体替换默认表，
   平台级检查不受影响。这是既有语义，未改。
3. **扫描器与访问表内容仍然“恰好相同”的 13 条**：现在由两个独立常量维护，内容相等是
   **测试断言**（`set(ACCESS) == set(SCANNER_ORIGINAL)`）而不是代码引用。今后若只想改扫描器，
   改 `SCANNER_EXTRA_IGNORE_DIRS`；若确实要扩大访问拒绝范围，必须同时改 `file_access.py`，
   测试会提醒这一点。
4. **B-β 其他三项未复核**：本轮按约束未改动 `identify_project_type()` / `module_root()` /
   `ManifestReader`，相关测试（含 `test_p1_4_b_beta_identify.py` 其余 26 项）在原位通过。
   B-β 报告 §8 的其他遗留项（Web 真实验收对象缺失、父目录层级歧义等）仍然有效。

---

本轮到此停止，等待人工验收，不进入 B-γ；未 Commit、未 Push。
