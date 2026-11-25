# F4-A 交付报告：用户确认后修改项目文件

- 日期：2026-11-17（**修订**：Windows 写入改为失败关闭，按“已实现 / 平台暂不可用 /
  未验证能力”重新区分）
- 分支：`feature/p1.3-provider-manager`（本地，未推送）
- 阶段：F4-A（A1–A5，`docs/tasks/F4_IMPLEMENTATION.md`）
- 状态：**功能已实现；Windows 上的文件替换暂不可用（失败关闭）**——详见 §0.2

---

## 0. 结论

### 0.1 本轮交付的内容

F4-A 建立了应用内**唯一**的项目文件写入口，并把它接进 UI V2 工作台的第七个
可用页面「代码修改」：用户从「代码分析」的建议或自行粘贴的 diff 生成修改计划，
查看完整只读 diff 与前后哈希，**明确勾选确认**后才写入；写入由写层独立重读并
比对期望哈希，审查后被改过的文件一律拒绝；写入后回验磁盘内容；会话内可撤销
上次修改，且只在文件未被再次改动时允许。

九项实施要求与落点：

| 要求 | 实现 |
|---|---|
| 1. 新增 `app/projects/file_write.py` | 写层只在新增模块；F2 受保护文件一行未改；`ProjectFileAccess` 只被构造复用（只读规则） |
| 2. 首版只改已存在文件，不创建、不删除 | 目标不存在 → `path_not_found`，不创建；无删除 / 改名接口（测试断言 `hasattr` 为假）；二进制拒绝 |
| 3. 无数据库审计表 | 会话内存 `_last_write`（项目、路径、`sha256_after`、原文）+ 两条日志（`write_applied` / `write_undone`） |
| 4. F4-B 不在本阶段 | 无命令执行、无子进程；页面不调用模型 |
| 5. 新增独立「代码修改」页 | `NAV_ITEMS` 第 13 行 / 栈页 7；F3 分析页仍无应用按钮（测试断言） |
| 6. SHA256 基于原始文件字节 | `sha256_before` = 句柄读出的原始字节哈希；`sha256_after` = 按约定编码与行尾转换后的字节哈希；不对解码字符串哈希 |
| 7. Windows 写入竞态单独验证 | 专项复核（`F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md`）确认了竞态窗口；Windows 的句柄级改名**无法证明安全**，因此 **Windows 写入统一失败关闭**（见 §0.2） |
| 8. 撤销是受条件约束的反向修改 | 只撤销本会话最近一次成功写入；以 `expected_sha256 = sha256_after` 走同一写层；不一致即 `file_changed_since_review` 拒绝 |
| 9. 不扩大 F2 / F3 边界 | F2 读路径行为不变；F3 分析链未改；分析页无应用按钮；不自动枚举目录 |

### 0.2 能力状态（如实区分）

| 能力 | 状态 | 说明 |
|---|---|---|
| 读取、代码分析、生成修改计划（含 Windows） | **已实现** | Windows 读取仍经 `_open_by_handle`：`lstat` → `O_NOFOLLOW` 打开 → `fstat` 身份 → 重解析位 → `GetFinalPathNameByHandleW` 包含性；F2 受保护文件未改 |
| 计划展示、确认对话框、忙碌 / 生命周期、撤销入口（含 Windows） | **已实现** | 页面流程与平台无关；撤销入口在写入成功后出现 |
| 写层的路径、链接族、哈希、大小、二进制、行尾规则（含 Windows） | **已实现** | 这些检查在替换之前完成，Windows 上照常给出自己的稳定错误码 |
| **Windows 上的文件替换** | **平台暂不可用（失败关闭）** | `write_unavailable`，在任何临时文件创建之前返回；目标字节、mtime、目录清单均不变 |
| POSIX（Linux）上的文件替换 | **已实现，按本机探测启用** | 按身份释放名字（`/proc/self/fd`）+ `linkat` 占用名字（内核 `EEXIST` 即拒绝，绝不复写）+ 身份回验；三项探测任一不满足即同样失败关闭 |
| 其他 POSIX（macOS / BSD） | **平台暂不可用（失败关闭）** | 无 `/proc/self/fd`，命名探测失败 → `write_unavailable`；不会退回按路径操作 |
| POSIX 写入的真机运行 | **未验证能力** | 开发机为 Windows，POSIX 分支只经测试替身覆盖其协议语义，未在 POSIX 真机执行 |
| Windows 句柄级改名 | **未验证能力（已停止尝试）** | class 22 的各布局均被拒绝，唯一成功的是路径级改名；不再尝试猜测结构体布局 |

Windows 写入被 refused 时，页面显示稳定码 `write_unavailable` 与固定文案
「当前系统暂不支持安全替换文件，未执行写入（原文件未被改动）」。这是本版本在
Windows 上的**既定行为**，而非缺陷。

---

## 1. 约束核查

| 约束 | 结果 |
|---|---|
| 不新增第三方依赖 | 仅标准库（`hashlib`、`tempfile`、`os`、`errno`、`re`、`difflib`）与既有 PySide6；写层不引用 `ctypes` / `msvcrt`；`requirements.txt` 未改。测试替身 `tests/_write_standin.py` 在 Windows 上以标准库 `ctypes`/`msvcrt` 打开可移动句柄，仅为测试代码 |
| 不修改 F2 受保护文件 | `app/projects/file_access.py`、`app/projects/assistant.py`、`tests/test_file_access.py`、`tests/test_assistant_service.py`、`tests/test_ui_assistant_page.py`、`scripts/task_f2_file_access_smoke.py`、`docs/reports/F2_FILE_ACCESS_IMPLEMENTATION.md` 均未改动（本轮修改时间均早于
本轮开始；与 HEAD 的差异是更早工作区遗留，非本轮产生） |
| 不扩大 Windows 自动目录枚举 | 写层只接受用户显式给出的项目相对路径；不枚举目录 |
| 不新增数据库持久化 | 无 ORM 导入、无新表；撤销记录只在内存 |
| 不创建、删除文件 | 写层只有替换；临时文件在同目录创建并在失败 / 成功后清理 |
| 不开发 F4-B | 无 `subprocess`、无命令入口 |
| 不增加 F3 分析页面的应用按钮 | 页面按钮集合断言无“应用 / 写入” |
| 不 commit / push / reset / clean | 未执行；工作区修改、未跟踪文件与 stash（`stash@{0}: 1.3 finsh`）原样保留 |
| 生产数据库 | 冒烟 / 截图 / 测试全部使用临时 `DATABASE_PATH`；`data/ai_dev_hub.db` 未被触碰 |

未改动：`app/ai/**`、`app/projects/file_access.py`、`app/projects/assistant.py`、
`app/projects/analysis/**`、`app/projects/analysis_advisor/**`、
`app/database/**`、`requirements.txt`。

---

## 2. 交付物

| 文件 | 说明 |
|---|---|
| `app/projects/file_write.py`（新增） | `ProjectFileWriter.write_text()`：W1–W7 全部规则、稳定错误码、`WriteResult`；POSIX 身份锚定写入；`replacement_available()` 能力探测；Windows 失败关闭 |
| `app/projects/modification/`（新增包） | `models.py`（`ModificationPlan` / `ModificationRefusal` / `ApplyOutcome` / `UndoOutcome` / 稳定码）；`plan.py`（纯函数 `build_plan` / `render_diff` / `source_lines`） |
| `app/ui/app_services.py`（修改） | `plan_modification()`、`plan_pasted_modification()`、`apply_modification()`、`can_undo_last_write()`、`undo_last_write()` |
| `app/ui/changes_page.py`（新增） | 「代码修改」页与 `ConfirmWriteDialog`（勾选后才可应用） |
| `app/ui/presenters.py`（修改） | F4-A 纯函数块：稳定码中文标签（含 `write_unavailable`、`restore_failed`）、`plan_refusal_text`、`apply_outcome_text`、`undo_outcome_text`、`changes_error_text`、`simple_rows_widget` |
| `app/ui/main_window.py`（修改） | 导航第 13 行「代码修改 Code Changes」、栈页 7、占位提示文案 |
| `tests/test_file_write.py`（新增 54） | W1–W7 逐条 + 竞态注入 + 失败关闭 + 架构断言 |
| `tests/_write_standin.py`（新增，测试专用） | 与 POSIX 写层同一协议的替身 names 层，使写入流程与竞态注入在任意宿主上可运行；应用从不导入 |
| `tests/test_modification_plan.py`（新增 19） | 计划生成、拒绝、不可变性、纯函数断言 |
| `tests/test_ui_changes_page.py`（新增 21） | 页面流程、确认、过期拒绝、撤销、生命周期、架构断言；新增 Windows 失败关闭用例 |
| `tests/test_ui_pages.py` / `test_ui_v2_workbench.py` / `test_ui_analysis_page.py`（修改） | 导航计数与索引断言由 12 行 / 深层置 6 页更新为 13 行 / 7 页；既有断言语义不变 |
| `docs/reports/f4a_screenshots/`（新增） | 离屏截图 6 张（含 Windows 拒绝路径）+ `capture.py`（依宿主能力分支的冒烟断言） |
| `docs/reports/F4_A_WINDOWS_WRITE_SAFETY_REVIEW.md` | 竞态复核、失败矩阵与最终处置（含对早期结论的撤回） |
| `docs/development/CHANGELOG.md` / `DEVELOPMENT_STATUS.md` / `docs/tasks/F4_IMPLEMENTATION.md` §11 | 同步更新 |

---

## 3. 设计要点

### 3.1 写层（A1）

- **独立校验**：路径规则在写时重做（规范化、绝对路径 / 盘符 / UNC / `~` /
  越界 `..`、忽略目录、每个中间组件的链接检查），目标身份在**打开后**对句柄
  验证：Windows 用 `fstat` 身份 + 重解析位 + `GetFinalPathNameByHandleW` 最终
  路径必须在根内；POSIX 走根描述符逐组件 `O_NOFOLLOW` 打开。
- **链接族全拒**：符号链接 / Junction / 重解析点 → `symlink_rejected`；
  `st_nlink > 1` → `hardlink_rejected`（含替换前复核）。
- **期望哈希**：对打开的句柄读取原始字节计算 `sha256`，与 `expected_sha256`
  比较（大小写不敏感），不符 → `file_changed_since_review`。
- **能力探测先于一切写入**：`_commit` 首先询问 `_names_for_host()`；返回 `None`
  的平台（Windows）在创建临时文件之前抛 `write_unavailable`。
- **POSIX 的手递（交接名字）**：
  - `tempfile.mkstemp(prefix=".aidh-tmp-", dir=<目标目录>)` 写入 + `flush` +
    `fsync`，并以 `O_CREAT|O_EXCL` 创建；
  - 重新打开目标并与证明时的身份比对；
  - **按身份释放名字**：通过目标自身句柄的 `/proc/self/fd/<n>` 路径 `unlink`，
    名字只因“该身份”而释放；
  - **不带替换权入位（`linkat`，不是 `renameat`）**：`os.link(src_dir_fd=…,
    dst_dir_fd=…, follow_symlinks=False)` 让暂存对象以目标名再增一个链接。
    目标名在此期间被别的对象占用 → 内核直接返回 `EEXIST`，**这是内核自己的
    NOREPLACE 检查**，绝不复写。随后 `unlink` 暂存对象的旧名（临时文件名），
    结束“名字与暂存旧名同时指向它”的中间态。旧名删除失败则撤销本次链接
    （`unlink(name, dir_fd=…)` 尽力而为）并按真实错误上报，失败的手递不留
    多余链接。**不使用 `renameat`**：`renameat(2)` 会静默替换已存在的目标，
    此前版本的“不带替换权 renameat”说法**不成立**，已更正（见 §8.2）。
  - **排他性核对**：入位对象 `nlink == 1` 且名字解析回该对象；
  - **失败恢复**：从原对象句柄 `link` 回名字（不带替换）；若名字已被占或不
    可写 → `restore_failed`，原对象字节仍由打开句柄持有，从不删除。
- **回验**：替换后按同一证明程序重新打开，核对**名字是否持有被暂存的对象**
  （文件身份）并读全文哈希新内容，结果 `verified` 如实上报；不一致不粉饰、
  也不删除。
- 只改已存在的普通 UTF-8 文本文件；行尾沿用原文件；新内容超预算 →
  `file_too_large_after_change`；`dry_run=True` 为默认，无任何文件系统变化。

### 3.2 修改计划（A2）

纯函数：`build_plan(snippet, text=, raw=, max_bytes=)` 在内存中应用每个 hunk，
逐行复核 `-` 与上下文行（`rstrip` 比较），拒绝 `plan_bad_hunk` /
`plan_context_mismatch` / `plan_unchanged` / `plan_too_large` /
`plan_unverified_diff` / `plan_no_diff`；`sha256_before` 取自原始字节，
`sha256_after` 取自编码 + 行尾转换后的字节。`unified_diff` 由 `difflib`
对整个文件渲染（1 行上下文），保证用户看到的是**整份**改动。

### 3.3 门面（A3）

- `apply_modification()` 只接受 `ModificationPlan` 对象（模型文本不进入写入
  路径）；写层的稳定码原样返回（含 `write_unavailable`）。
- 撤销只针对 `_last_write`（本会话最近一次成功写入）：项目不符 →
  `nothing_to_undo`；文件已被改动 → 写层以 `file_changed_since_review` 拒绝，
  绝不覆盖用户之后的修改；成功后清除记录。

### 3.4 页面（A4）

- 两种来源：从「代码分析」带入（`accept_plan()`，分析页仍只读），或在本页
  粘贴 diff 生成（`plan_pasted_modification()`，diff 中的路径须在依据文件内）。
- 展示全部 diff、目标、行数变化、前后哈希、行尾、来源；diff 只读。
- `ConfirmWriteDialog`：写明路径与行数，勾选“我已查看完整修改内容”后
  “应用修改”才可用；取消 → 页面提示“已取消：没有写入任何文件”，不启动任务。
- 确认对话框无法运行（异常）→ 视为拒绝并记录日志，**不会**进入写入路径。
- 写入被拒（含 Windows 的 `write_unavailable`）→ 显示中文标签与稳定码，
  撤销按钮保持不可用。
- 生命周期沿用 F3-D：`BackgroundTask`、`_busy()` 拒绝重复点击、切项目断开
  信号不调用 `cancel()`、关闭置 `_shutdown` 丢弃迟到结果。

### 3.5 架构断言（测试固化）

- 全 `app/**` 中 `dry_run=False` 只出现在 `app/projects/file_write.py`（signature
  与文档）和 `app/ui/app_services.py`（恰两处：确认后的应用、受条件约束的撤销，
  分别绑定 `plan.sha256_before` 与 `last["sha256_after"]`）。
- `file_write.py` 之外无 `os.replace` / `shutil.move` / `shutil.copyfile`。
- `file_write.py` 中不存在 `replace=True`、`FileRenameInfo`、`ctypes`。
- `changes_page.py` 不含 `ai_service` / `AIService`；`FsAnalyze`/`modification` 层
  无 I/O 导入。
- 「代码分析」页无“应用 / 写入”按钮。

---

## 4. 实现中修正的问题

1. **Windows 句柄级改名无法成立**（复核结论撤回）：class 22 各布局均被内核
   拒绝，唯一成功的是路径级改名；按用户决定改为 **Windows 写入失败关闭**，
   并删除未完成的原生改名代码（`ctypes` 结构体、HANDLE 管理、`_TAKEN_ERROR`、
   `_replace` 钩子），`_recover` 不再有 Windows 分支。
2. **目标为目录**：Windows 打开目录抛 `PermissionError`，被误报
   `file_unreadable`；增加“目标是目录”判定 → `not_a_file`。
3. **缺失父目录的错误码**：`no/dir/x.txt` 由中间组件检查报 `not_a_file`（而非
   `path_not_found`）——语义正确，测试期望更正。
4. **`render_diff` 生成器真值**：`difflib.unified_diff` 返回值恒真，“无差异”
   分支永远不走；先 `list()` 再判断。
5. **坏 hunk 测试被 F3-C 先行拒绝**：`parse_snippet` 已把坏 hunk 标为未校验，
   计划层压根看不到；测试改为直接构造 `verified=True` 的片段，单独验证计划层
   自身的复核。
6. **`QDialog.exec` 是 C++ 槽**：实例自带绑定，`monkeypatch` 类属性不生效，
   真实模态会挂起离屏测试。页面改为通过 `type(self)._dialog_cls` 构造对话框，
   测试替换为脚本化子类；同时把“对话框异常”路径改为失败关闭。
7. **导航计数断言**：既有三个 UI 测试硬断言 12 行 / 6 页；按新增页更新为
   13 行 / 7 页（第 13 行、栈页 7），既有 12 行的含义与索引不变。
8. **测试与实现对齐（本轮）**：原先断言 `os.replace` 架构的用例改为断言
   “无替换权入位 + 无 `ctypes`”；竞态注入用例的实际失败码（恢复被拒 →
   `restore_failed`）如实断言；UI 写入成功用例通过测试替身在本机运行，
   并新增 Windows 失败关闭用例。
9. **撤销字节比较（测试）**：UI 撤销用例改为显式 LF 写入样例文件，避免
   宿主 `open(newline=...)` 转写导致原始字节本身含 `\r\n`、而被撤销写成文件
   原有行尾时误判。

---

## 5. 测试结果

本轮用 Python **直接**调用 pytest，在 pytest 进程退出的瞬间记录它的返回值
（不经 PowerShell 的 `$?`）：

```powershell
$env:PYTHONPATH='.'; $env:PYTHONIOENCODING='utf-8'; $env:QT_QPA_PLATFORM='offscreen'
# 精确记录 pytest 进程自身的返回值（见 §5.1）
.\.venv\Scripts\python.exe -I $env:TEMP\run_pytest_exact.py
# 或（stderr 重定向到文件，避免 PowerShell 5.1 的 ErrorRecord 包装）
$p = Start-Process -FilePath .\.venv\Scripts\python.exe `
     -ArgumentList '-m','pytest','-q','-p','no:cacheprovider' `
     -NoNewWindow -Wait -PassThru `
     -RedirectStandardOutput $env:TEMP\f4a_full_out.txt `
     -RedirectStandardError  $env:TEMP\f4a_full_err.txt
$p.ExitCode
```

```text
tests/test_file_write.py                     53 passed, 2 skipped (55, EXIT=0)
tests/test_ui_changes_page.py                21 passed
tests/test_file_write.py + test_ui_changes_page.py   74 passed, 2 skipped
                                                      EXITCODE=0, stderr 0 字节
全量 pytest（1308 passed, 19 skipped, 1327 collected） 退出码见 §5.1
```

F4-A 专项合计 95 项（未被本轮修改的其余用例与 F3 基线同为 1232），无回归。

### 5.1 退出码说明（实测结论）

本轮改为直接读取 pytest 进程的返回值，并且在进程退出的瞬间记录（脚本
`%TEMP%\run_pytest_exact.py`：`Popen(...).wait()` → 立即写
`%TEMP%\f4a_pytest_status.txt`）：

```text
1308 passed, 19 skipped in 146.10s (0:02:26)     stdout 完整；stderr 0 字节
pytest 进程返回值（Popen().wait() 立即记录）：3221226505 = 0xC0000409
  ↑ 这一轮：测试进程收尾未干净退出（0xC0000409，STATUS_STACK_BUFFER_OVERRUN）

同一套用例、直接执行（`cmd /c "... -m pytest -q ... > out 2> err & echo
%ERRORLEVEL%"`，不经 PowerShell 包装）：
1308 passed, 19 skipped in 152.28s (0:02:32)     EXIT=0
```

**结论**：两次完整运行结果**一致**（1308 passed / 19 skipped）。第一轮进程
返回 `0xC0000409`（Windows 的快速失败终止码），第二轮返回 **0**。也就是说
**用例层面全部通过**，**进程退出码不稳定**：它在同样的用例、同样的结果下
交替出现，与“有没有失败用例”无关（有失败时 pytest 必先打印 `failed` 行，
两轮都没有）。

- 这不是 PowerShell 的 `$?` 假象——两种方式都直接读进程返回值；工具层
  早先的 9 / 5 / 1 不采纳。
- **未定位根因**：疑点在解释器 / Qt 在进程收尾时的卸载顺序（GUI 测试结束
  时的对象析构）；本轮限定“只处理两个问题、不做其他重构”，因此**没有继续
  排查**，也没有为了“拿到一个 0”而改退出码或加跳过。
- 对验收的含义：**功能层面全部通过**；**零退出码可以在干净收尾的运行中
  复现（第二轮），但不是每次都能复现**；如实报告，是否需要专项排查该收尾
  崩溃由验收方决定。

单文件 / 专项用例的退出码在 Git Bash 下实测为 0（`tests/test_file_write.py`：
`53 passed, 2 skipped`，`EXIT=0`）。失败用例的完整 stdout / stderr 保存在
`%TEMP%\f4a_full_out.txt` 与 `%TEMP%\f4a_full_err.txt`（本轮 stderr 为空）。
收集总数为 1327（`pytest --co` 实测）。

W4 的写入流程用例经 `tests/_write_standin.py` 在本机（Windows）运行；平台
自身的拒绝由 `test_w4_a_host_without_a_proven_handover_writes_nothing` 与
`test_w4_the_handover_protocol_runs_end_to_end` 分别钉住。2 项跳过为文件系统
不支持创建符号链接（与 F2/F3 基线相同的环境限制）。

覆盖：

- **A1（W1–W7）**：路径拼写与越界、忽略目录、缺失目标不创建、目录目标；
  符号链接 / Junction（无权限跳过）/ 硬链接（`hardlink_rejected` 且其他名字
  未受影响）；读取后换名 / 改内容注入 → `file_changed_since_review`；过期哈希
  （字节与 mtime 都不变时同样拒绝）；临时文件在目标目录、源码只含
  `tempfile.mkstemp` 与 `os.link(`、**不含** `os.rename(` / `os.replace(` /
  `ctypes` / `FileRenameInfo`；入位遇已占用名字 → `file_changed_since_review` 且换入对象
  不被覆盖；**并发占用名字时原目标与占用对象都不被覆盖**（`test_the_claim_…`
  与 `test_w4_the_handover_never_overwrites…`）；
  恢复失败 → `restore_failed` 且原对象字节未被删除；`fsync` / 入位
  失败后原文件字节与 mtime 不变、临时文件已清理；“已写入但内容不符” /
  “名字非暂存对象”如实报 `verified=False` 且不删除；整文件回验；超预算、
  二进制、CRLF / LF 保持、非 UTF-8 拒绝；无创建 / 删除 API；根不可用；
  `dry_run` 默认不改盘；**无可用替换的宿主：`write_unavailable`、字节与
  mtime 不变、无临时文件**。
- **A2**：单 / 多 hunk、删行、CRLF 保持、哈希基于字节；各类拒绝；不可变与
  序列化不含正文；纯函数（AST 检查无 `os`/`subprocess`/`shutil`/`tempfile`、
  无 `open(`）。
- **A4**：导航第 13 行 / 栈页 7、分析页无应用按钮；计划生成与展示（不调模型）；
  不匹配 / 未知依据文件拒绝；取消不写入；勾选框门控应用按钮；确认后写入并
  回验（`sha256_after` 与磁盘一致）；审查后改动 → `file_changed_since_review`
  且字节不变；**无可用替换的宿主：页面显示 `write_unavailable`、字节与 mtime
  不变、无临时文件、撤销不可用**；忙碌拒绝；撤销恢复字节并置灰按钮；撤销后
  文件再改 → 拒绝且不覆盖；切换项目丢弃计划且不置位共享停止事件；关闭丢弃
  迟到结果；架构断言。

---

## 6. 截图与冒烟

离屏截图（`docs/reports/f4a_screenshots/`，脚本 `capture.py`，临时数据库、
本地假 Provider、无网络）：

| 文件 | 内容 | 宿主 |
|---|---|---|
| `01_changes_idle.png` | 「代码修改」页空状态与输入区 | 任意 |
| `02_confirmation_dialog.png` | 确认对话框（未勾选，应用按钮灰） | 任意 |
| `02b_confirmation_checked.png` | 勾选确认项后应用按钮可用 | 任意 |
| `03_plan.png` | 修改计划：整份 diff、前后哈希、行数变化、只读 | 任意 |
| `04_refused_stale_plan.png` | 审查后文件被改：`file_changed_since_review` 拒绝 | 任意 |
| `05_refused_unavailable.png` | **Windows**：替换不可用，页面显示 `write_unavailable` | Windows（本机） |
| `05_applied_and_verified.png` / `06_undone.png` | 写入成功、回验一致 / 撤销 | 仅具备可用替换的宿主（本机不可生成，已移除早先版本） |

冒烟（`capture.py` 第 6 段，Windows 真机、临时项目）：

- **Windows**：`write_text(..., dry_run=False)` → `write_unavailable`；目标
  文件字节、mtime、目录清单（不含临时文件）完全不变。
- 具备可用替换的宿主：真实写入、回验、过期撤销拒绝（脚本中对应分支）。

生产数据库 `data/ai_dev_hub.db` 未被触碰；仓库内文件未被写入。

---

## 7. 已知边界

- **Windows 上不能写入项目文件**：所有替换请求以 `write_unavailable` 失败关闭；
  读取、分析、生成计划与查看 diff 不受影响。
- **POSIX 写入未在真机验证**（本次跑测机为 Windows）：只有探测通过的主机才
  启用，三项探测与平台范围已明确：
  1. `os.name == "posix"`；
  2. 描述符相对打开可用（F2 的 `_descriptor_relative_supported()`）；
  3. 打开的描述符能经 `/proc/self/fd/<n>` 读出宿主路径。
  `/proc` 是 **Linux** 接口；macOS / BSD 上第 3 项探测失败 → `write_unavailable`
  失败关闭（不会退回到按路径操作）。三项任一不满足即拒绝，且在创建临时文件
  之前拒绝。
- 撤销只覆盖**本会话最近一次**成功写入；程序关闭即失效（决策 3：无持久化）。
- 一次确认只写一个文件；多个建议需逐个生成计划、逐个确认。
- 写入为整文件替换；不提供行级补丁应用。
- 文件权限 / ACL 不改变：替换后文件获得新对象的权限（若原文件有特殊 ACL，
  本版本不保留）——未在本阶段处理。
- F4-B 命令执行未开发；「代码修改」页不调用模型，模型输出只能经「代码分析」
  的建议 → 本地校验 → 计划进入本页。

---

## 8. 本轮最后的核验（两项）

### 8.1 全量测试真实退出码

见 §5.1：用例 1308 passed / 19 skipped（1327 collected）。两轮完整运行的
进程返回值为 `0xC0000409` 与 `0` 各一次；通常的 `-q` 直接运行（`cmd`
里读 `%ERRORLEVEL%`、stdout/stderr 重定向到文件）给出 **0**。工具层早先
报出的 9 / 5 / 1 是 PowerShell 包装产物，不采纳。

### 8.2 POSIX 写入的 NOREPLACE 语义

- **核查结论**：旧实现的“无替换权入位”是 `os.rename(..., src_dir_fd=…,
  dst_dir_fd=…)`，即 `renameat(2)`；它**会静默替换**已存在的目标，因此旧
  报告“`EEXIST` 保护成立”的说法**不成立**，而且当时的 `EEXIST` 分支在
  POSIX 上根本不会触发。
- **修正**：入位改为 `linkat` —— `os.link(..., src_dir_fd=…, dst_dir_fd=…,
  follow_symlinks=False)`。目标名已存在时内核返回 `EEXIST`（这是内核自己的
  NOREPLACE 检查），随后 `unlink` 暂存对象的旧名；旧名删除失败则撤销本次
  链接并如实上报。`file_write.py` 中不再出现 `os.rename(` / `os.replace(`，
  架构断言已改为检查这一点。
- **并发占用验证**：
  - `test_the_claim_refuses_a_name_that_is_already_taken`：名字被占用后
    `claim` 返回 `EEXIST`，目标名仍是被占对象（`occupant`），占用对象与
    暂存对象字节都未变；
  - `test_w4_the_handover_never_overwrites_a_name_taken_in_between`：在释放
    名字与入位之间由竞争方用普通 rename 占走名字 → 写入失败、占用对象
    字节 `victim\n` 保持、**原对象未被覆盖、也未被删除**（由句柄持有；
    若恢复也发现名字被占则报 `restore_failed`，同样不覆盖占用对象）；
- **测试替身（`tests/_write_standin.py`）的入位**：Windows 上文件名链接
  （`linkat`/`os.link`）不能指向被打开着的暂存名，替身因此用“先确认目标名
  不存在、再 `os.rename`”实现同样的两步（改名后暂存旧名自然消失）。实测：
  `MoveFileExW(MOVEFILE_FAIL_IF_NOT_EXIST)` 在本机 Windows 11 26100 上
  **并不拒绝已存在的目标**（替换成功），故不依赖它；`os.rename` 在 Windows
  上对已存在目标**会拒绝**（实测 WinError 183），替身在此之上再加存在性
  检查，使拒绝时机明确、不随 Python 版本漂移。这一替身只供测试；生产入位
  仍只在 Linux 探测通过时启用。
- **`/proc/self/fd` 平台范围**：`_descriptor_path()` 以 `os.readlink` 探测，
  异常即 `None`；`_posix_names_available()` 要求 `posix` + 描述符相对打开 +
  该探测成功。Linux 满足；macOS / BSD 无 `/proc` → 探测失败 →
  `write_unavailable`，不会按路径退而求其次。
- **Windows**：仍为 `write_unavailable`，未恢复任何路径级或未证明的句柄级
  写入。

---

## 9. 后续

F4-A 本轮最后核验完成，等待验收。F4-B（结构化 argv 命令执行）
按决策 6 须另出独立规划文档，未开始。
