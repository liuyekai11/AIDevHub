# F4-A 专项复核：Windows 写入安全（TOCTOU 路径替换）

- 日期：2026-11-17（**2026-11-17 修订**：撤回 §2 中“句柄级改名已真机验证成功”
  的结论，记录最终处置）
- 对象：`app/projects/file_write.py`（F4-A / A1 写层）
- 性质：只读分析 + 真机探针验证；实现阶段按用户决定采用**失败关闭**
- 结论：**原 Windows 路径存在一个已实测可触发的 TOCTOU 竞态；尝试的“按句柄
  改名”机制在本机无法成立（见 §6）。最终处置：Windows 写入入口统一失败关闭
  （`write_unavailable`），不执行任何文件替换；Windows 的安全读取能力保持不变；
  POSIX 写入采用按身份释放名字 + `linkat` 占用名字（目标名已存在即内核
  `EEXIST`，绝不复写；不用会静默替换的 `renameat`），仅在探测通过的主机上
  启用。**

---

## 0. 结论摘要

| 场景 | 复核时的实现 | 风险 | 最终处置 |
|---|---|---|---|
| 目标被**替换**为另一个文件（另一无删除共享句柄/进程在 check 与 replace 之间 `MoveFile`） | `lstat` 复核在 `os.replace` 之前，两步之间有窗口 | 中：改错对象 | **窗口已消除**：Linux 等可证明主机改为“按身份释放名字 + `linkat` 无替换入位”；Windows 整体失败关闭 |
| 目标被**删除** | 同上窗口 | 低 | 同上 |
| 目标被换成**符号链接 / Junction** | 同上窗口 | 低 | 同上；链接族检查在任何替换之前 |
| 中间目录被换成 Junction | 证明都在替换之前 | 低-中 | 同上；Windows 不再写入 |
| 替换后回验 | 旧回验只证明“磁盘上是新内容” | — | 现回验同时核对**名字是否持有被暂存的对象**（文件身份） |

一句话：**“写后内容对”不等于“写对了对象”**。复核时回验只回答前者；当前实现
两者都核对，且在无法证明替换的主机上不做任何替换。

---

## 1. 竞态窗口（复核时的代码）

复核时的 Windows 流程：

```text
_open_target → _open_by_handle                 fstat 身份 + 重解析位 + 最终路径
  ↓ 校验哈希、编码、dry_run 判定
finally: _close(target.descriptor)             句柄关闭
  ↓
_commit → _write_temporary                     同目录 .aidh-tmp-*
  ↓
_recheck_before_replace                        lstat：非链接、dev/ino 不变、nlink==1
  ↓  ← 窗口 W（无任何句柄钉住名字）
_replace → os.replace(temp, 名字)              MoveFileExW(MOVEFILE_REPLACE_EXISTING)
  ↓
_verify_written                                按名字重新打开，哈希 == 新内容
```

窗口 **W**：复核返回与 `os.replace` 执行之间。`os.replace` 按目标名字操作，
窗口内名字指向哪个对象，哪个对象就被覆盖。

### 1.1 实测（注入，复核时）

写层子类在复核通过后立刻把另一对象 `MoveFile` 到目标名上：

```text
RACE write continued: verified= True
victim name still exists: False
victim object now at project path: (overwritten)
```

即写入“成功”、回验“一致”，但被覆盖的不是用户确认的对象。

### 1.2 分级

- 中：写入落到错误对象（可把“项目内写入”变成“覆盖项目外/其他文件”），需要
  另一进程在毫秒级窗口内命中。
- 已存在、不受本项影响：句柄层证明、链接族拒绝、哈希绑定都在窗口之前完成。

---

## 2. Windows 原生方案调研（真机探针）

探针均在 Python 3.12.10 / Windows 11 Pro 26100 真机执行，临时目录。

> **修订（重要）**：本节初版把 `SetFileInformationByHandle` +
> `FileRenameInfoEx`（class 22）的三行记为“成功”，并据此得出“句柄级改名可
> 用”。**该结论不成立，现予撤回。** 后续按同一 API 复现时，以真实父目录句柄
> 作为 `RootDirectory` 的每一种布局都被内核拒绝；唯一能成功的变体是
> **路径级**改名（根句柄为 NULL、传入完整路径），它按名字操作，不满足“按句柄
> 钉住已证明对象”的要求。完整的失败矩阵见 §6.1。

| 方案 | 真机结果（修订后） | 是否解决窗口 |
|---|---|---|
| `os.replace` / `MoveFileExW(MOVEFILE_REPLACE_EXISTING)`，目标有任意打开句柄 | `WinError 5` | 不可用；且按名字 |
| `SetFileInformationByHandle` + `FileRenameInfoEx`（class 22），`RootDirectory` 为真实父目录句柄 | 全部布局被拒（§6.1），**未成功** | 不成立 |
| 同上，`RootDirectory` 为 NULL、传入完整路径 | 成功，但这是**路径级**改名 | 不解决窗口 |
| `ReplaceFileW(replaced, replacement)`，目标上有只读句柄 | `WinError 32` | 不可用；同样按名字 |
| 文件系统事务（TxF） | 本机未启用，且不提供“按身份比较”的改名 | 不解决窗口 |

补充事实（真机 + 文档，仍然成立）：

- Python 3.12 在 Windows 上 `os.open` 总是以 `share = r|w|d` 打开；以 share=rw
  打开的 `CreateFileW` 句柄同样**阻止**对被打开文件的改名（探针：`WinError 32`）。
  只有持有 `FILE_SHARE_DELETE` 的句柄允许在其打开期间移动名字。
- 没有任何文档化的 Windows API 提供“仅当名字当前指向文件 ID F 时才替换”的
  条件改名。

**修订后的调研结论**：Windows 原生**没有**按文件身份的条件替换；本次也**未能**
证明存在可按句柄钉住已证明对象的改名手段。因此 Windows 上无法在保持现有安全
标准的前提下完成替换。

---

## 3. 候选最小修正方案（复核时提出，最终未全盘实施）

复核时提出的“句柄保存 + 名位释放 + 句柄入位”方案依赖 §2 的 class 22 句柄级
改名，该依赖不成立，故 Windows 分支未实施；取而代之的是 §5 的失败关闭，
以及 §4 的 POSIX 身份锚定写入。

---

## 4. POSIX 实现（独立检查后启用）

仅在同时满足以下探测的主机上启用（`replacement_available()`）：

1. `os.name == "posix"`；
2. 描述符相对打开可用（F2 的 `_descriptor_relative_supported()`）；
3. 打开的描述符可通过 `/proc/self/fd/<n>` 命名（`readlink` 成功）。

`/proc` 是 **Linux** 接口：Linux 上三项均满足；macOS / BSD 没有
`/proc/self/fd`，第 3 项探测失败 → `write_unavailable`，不会退回按路径操作。
Windows 在第 1 项即不满足，本来就在此分支之外。

> **修正记录**：本文件早先版本写的是“不带替换权 `renameat`（`replace=False`），
> `EEXIST` 绝不复写”。这是**错误**的：`renameat(2)` 会静默替换已存在的目标，
> `EEXIST` 分支在 POSIX 上根本不会触发。现实现已改为 `linkat` 占用名字
> （目标名已存在即内核 `EEXIST`），随后删除暂存对象旧名；见 `F4_A_REPORT.md`
> §8.2。

流程：

```text
_open_target（证明：O_NOFOLLOW 逐段打开、fstat 身份、nlink==1、哈希）
  ↓
写入并 fsync 同目录临时文件 .aidh-tmp-*（O_CREAT|O_EXCL）
  ↓
重新打开目标并把身份与证明时比对（_stage_target）
  ↓
按身份释放名字：通过目标自身句柄的 /proc/self/fd 路径 unlink
  ↓
不带替换权入位：linkat(temp → name, src_dir_fd=…, dst_dir_fd=…) —— 不是 renameat
   （名字已被占用时内核返回 EEXIST → file_changed_since_review，绝不复写）
  ↓
释放暂存对象旧名：unlink(temp, dir_fd=…)
   （失败则撤销本次链接；临时文件名同时指向新对象意味着 nlink==2，
    exclusive 会因此拒绝，所以这一步必须是 claim 的一部分）
  ↓
exclusive：入位对象的 nlink==1 且名字解析回该对象
  ↓
回验：重新打开，文件身份必须等于入位对象，全量哈希 == 新内容
  ↓
失败恢复：从原对象句柄 link 回名字（不带替换）；仍失败则 restore_failed，
   原对象字节仍由打开句柄持有，从不删除
```

身份竞态验证：`tests/test_file_write.py` 的 W2/W4/W5/W6 用例在每一次换名、
入位、恢复处注入竞态，断言“目标字节完全不变 / 换入对象不被覆盖 / 失败码稳定”。
审计记录见 §7。

> 说明：以上流程只在具备上述三项探测的主机上执行。本机为 Windows，
> 因此 **POSIX 分支未在本机真机运行**，只通过测试替身（`tests/_write_standin.py`
> 在宿主上模拟同一协议）覆盖其语义；见 `F4_A_REPORT.md` 的“未验证能力”。

---

## 5. 最终处置：Windows 写入失败关闭

1. `_names_for_host()` 在 Windows 返回 `None`；`_commit` 在**创建任何临时文件
   之前**抛出 `ProjectWriteError(code="write_unavailable")`。
2. 该拒绝发生在路径检查、打开证明、哈希校验、内容校验之后——这些仍各自给出
   自己的稳定错误码（`file_changed_since_review`、`file_too_large_after_change`
   等），能力缺失只影响“替换”这一步。
3. Windows 的**读取能力保持不变**：`_open_by_handle`（lstat → `O_NOFOLLOW` 打开
   → fstat 身份 → 重解析位 → `GetFinalPathNameByHandleW` 包含性）、`_check_path`、
   `_open_target`、`_check_link_family` 均未改动；代码分析与“生成修改计划”
   （需要读取目标）在 Windows 上照常工作。
4. 已删除上一轮未完成的 Windows 原生改名代码（`ctypes` 结构体、HANDLE 管理、
   `_TAKEN_ERROR`、`_replace` 钩子），写层不再引用 `ctypes`/`msvcrt`。
5. UI：新增稳定码 `write_unavailable` / `restore_failed` 的中文标签与固定文案；
   页面照常显示稳定错误码。

---

## 6. 句柄级改名的失败记录（撤回依据）

### 6.1 class 22 `FileRenameInfoEx` 探针矩阵

源均为临时文件自身句柄（`GENERIC_READ | DELETE`），`Flags` 取
`FILE_RENAME_FLAG_REPLACE_IF_EXISTS | FILE_RENAME_FLAG_POSIX_SEMANTICS`，
`RootDirectory` 为目标的真实父目录句柄。

| 结构体布局 | 结果 |
|---|---|
| 20 字节头（`FileNameLength`@16，名字紧跟），访问 `GENERIC_READ \| DELETE` | `ERROR_INVALID_PARAMETER`（87） |
| 同上，访问仅 `DELETE` | 87 |
| 同上，访问仅 `FILE_READ_ATTRIBUTES` | `ERROR_ACCESS_DENIED`（5） |
| 24 字节头（u64 长度@16，名字@24） | `ERROR_INVALID_NAME`（123） |
| 16 / 28 / 32 / 36 字节头 | 123 |
| `RootDirectory` 为 NULL、传相对名 | `ERROR_NOT_SAME_DEVICE`（17） |
| class 10 `FileRenameInfo` | 87 |
| **`RootDirectory` 为 NULL、传完整绝对路径** | **成功——路径级改名** |

结论：成功的唯一变体按名字操作，不满足“按句柄钉住已证明对象”，不能作为
安全方案；其余变体的失败原因无法在不猜测结构体布局的情况下解释——按用户
要求，**不再继续尝试猜测布局**。

### 6.2 共享模式事实

| 对目标持有的句柄 | 对目标名 `MoveFile` 的结果 |
|---|---|
| Python `os.open` 描述符（share=r\|w\|d） | `WinError 32` |
| `CreateFileW` share = READ \| WRITE | 32 |
| `CreateFileW` share = READ \| WRITE \| DELETE | 成功 |

因此仅靠 Python 的常规句柄无法在打开期间移动名字；测试替身据此以 share=7
打开自己的句柄（仅测试代码，见 `tests/_write_standin.py`）。

---

## 7. 测试与验证（与本处置对应）

- `tests/test_file_write.py`：
  - `test_w4_a_host_without_a_proven_handover_writes_nothing`：Windows 上
    `write_unavailable`，目标字节与 mtime 不变，目录中**没有**临时文件；
  - `test_w4_the_refusal_precedes_every_check_that_could_pass`：能力缺失不影响
    更早规则的错误码；
  - W2/W4/W5/W6 的竞态注入在替身层上覆盖“入位遇已占用名字”“恢复失败
    `restore_failed` 且不删除原对象”“入位后名字非暂存对象 → verified=False”等；
  - `test_w4_the_source_never_replaces_a_name_it_has_not_proven`：源代码中
    不存在 `replace=True`、`FileRenameInfo`、`ctypes`。
- `tests/test_ui_changes_page.py`：新增
  `test_a_host_without_a_proven_replacement_refuses_and_writes_nothing`
  （页面显示 `write_unavailable`，字节与 mtime 不变，无临时文件，撤销不可用）。
- `docs/reports/f4a_screenshots/capture.py`：在无可用替换的主机上走拒绝分支
  （截图 `05_refused_unavailable.png`），烟雾段断言 `write_unavailable`、
  字节与 mtime 不变、目录清单不变。

---

## 8. 本轮未做的

- 未修改 F2 受保护文件；未新增第三方依赖；生产数据库未触碰。
- 未执行 commit/push/reset/clean；工作区修改、未跟踪文件与 `stash@{0}` 原样
  保留。
- 未在 POSIX 真机上运行写层（本机为 Windows）。
- 真机探针脚本为一次性临时文件（系统临时目录），已删除。
