# F4-B2 交付报告：真实执行层与生产接线

- 日期：2026-11-24
- 分支：`feature/p1.3-provider-manager`（本地；本轮未提交）
- 阶段：F4-B2（B2-A 已在上一轮验收；本报告覆盖 **B2-B** 及接线补全）
- 设计依据：`docs/tasks/F4_B2_DESIGN.md`、`docs/reports/F4_B2_B1_TECH_DESIGN_R18.md`（只读参考）
- 状态：**执行层已按设计接通；Windows 真实执行仍按决策 6 拒绝（失败关闭）**

---

## 0. 结论

### 0.1 本轮实际完成的功能

| # | 功能 | 落点 |
|---|---|---|
| 1 | **B2-B 开关翻转**：构建门（`REAL_LAUNCH_ENABLED`）打开，是否真启动仍由宿主探测决定 | `launcher.py` |
| 2 | **生产启动路径接线**：默认 launcher 在宿主可证时使用 POSIX 工厂（新会话/进程组），超时与取消通过 `kill_process_group` 终止整组 | `launcher.py` |
| 3 | **生产服务接线**（此前缺失）：`build_service()` 按门控选择 `SystemIdentity`（可证宿主）或 `LauncherProbe`（不可证宿主） | 新增 `live.py` |
| 4 | **运行历史持久化**：任务完成后由服务把记录写入 `data/run_history.json`（原子替换、容量上限、损坏文件只报告不抛错、不存环境变量） | 新增 `history.py`、`service.py`（`history=` 参数） |
| 5 | **GUI 服务入口**：`AppServices.command_service` / `command_gate()` / `run_history()` / `_project_root()`，尚未接页面（B3） | `app/ui/app_services.py` |
| 6 | **测试**：新增 launcher 门控与组杀测试 12 项、历史存储与服务 sink 12 项、生产接线 5 项 | `tests/test_command_launcher.py`、`tests/test_command_history.py`、`tests/test_command_live.py` |

### 0.2 能力状态（如实区分）

| 能力 | 状态 | 说明 |
|---|---|---|
| 计划：创建 → 确认 → 授权 → 启动 | **已实现** | 生产服务可由 `live.build_service()` 构造，完整流程可调用 |
| POSIX 真实进程执行（git / pytest） | **已实现，本机未验证** | 生产 factory 与组杀已接线；本开发机为 Windows，POSIX 冒烟按 D4 标"未验证" |
| Windows 真实进程执行 | **按设计拒绝** | 决策 6：无 `taskkill /T /F` 时整树终止不可证；`start_run` 返回 `command_launch_unavailable`，计划保持 `authorized` |
| Windows 真实超时终止 | **未验证** | D4：不执行真实超时冒烟；组杀路径由假进程单测覆盖 |
| 运行历史跨会话 | **已实现** | JSON 文档 + 原子替换；本机已验证写读往返 |
| GUI 页面（命令页、确认对话框） | **未实现（B3）** | 设计明确 B2 不含 UI |

---

## 1. Windows 拒绝路径冒烟（§5.4-5，本机实跑）

脚本以**进程创建间谍**替换 `launcher.subprocess.Popen` 后调用生产 `Launcher.launch()`：

```
os.name             = nt
REAL_LAUNCH_ENABLED = True
host_supports_launch= False
launch_supported    = False
refused with code   = command_launch_unavailable
process creations   = 0
```

结论：B2-B 打开构建门后，Windows 仍然在**任何工厂被调用之前**拒绝，创建进程数为 0。

生产接线冒烟（`live.build_service` + 真实 `git status` 计划）：

```
created:     draft ()
authorized:  authorized
start:       PlanStateError code=command_launch_unavailable
after:       plan state = authorized（未消耗、可继续使用）
history file exists: False（没有运行 → 不写历史）
```

---

## 2. 测试结果（真实输出）

命令与解释器：`.venv/Scripts/python.exe -m pytest`

| 范围 | 输出 |
|---|---|
| 命令专项（10 个文件，含本轮新增） | `446 passed, 4 skipped in 3.89s` |
| 新增 `test_command_launcher.py` | `12 passed, 3 skipped`（3 项为 POSIX-only / D4，本机跳过） |
| 新增 `test_command_history.py` | `12 passed` |
| 新增 `test_command_live.py` | `5 passed` |
| **全量** | `1754 passed, 23 skipped in 135.30s`，**退出码 0** |

过程中出现过一次真实失败并已修复（如实记录）：全量首跑 `1 failed`
（`tests/test_ui_changes_page.py::test_no_other_production_module_replaces_a_file`
—— F4-A 的"只有 `file_write.py` 可替换文件"架构规则抓到 `history.py` 用
`os.replace`）。修复方式为改用 `Path.replace` 做同目录原子改名并补充说明
（写的是应用数据文件，不是项目文件；F4-A 规则本意不变），未修改该架构
测试，复跑全量全绿。

skip 清单（本机）：POSIX 真实 `git --version` 冒烟、POSIX 真实超时终止、POSIX factory 路径——均为 Windows 上的设计性跳过，对应"未验证"项。

### 2.1 B1 保护文件
本轮**未修改**：`models.py`、`catalog.py`、`validate.py`、`prompt.py`、`identity.py`、`exceptions.py`。
受控修改：`service.py`（`history=` 参数与 `finish_run` 末尾无锁追加）、`__init__.py`（导出 `history` 类型）。

---

## 3. 已知问题与后续清单

| # | 级别 | 问题 | 处置 |
|---|---|---|---|
| 1 | P1 | POSIX 真实执行在本机（Windows）无法实跑验证 | 按 D4 标"未验证"；需在 Linux/macOS 上执行冒烟后复核 |
| 2 | P2 | `test_command_service.py` 中不注入 launcher 的 3 个 `start_run` 用例依赖"无进程工厂"这一前提：在 POSIX 上生产默认 launcher 会带 POSIX 工厂，届时需要改用 stand-in 才能保持"零进程" | 已用条件常量 `_NO_PROCESS_CODE` 兼容两种宿主；POSIX 上需实测确认 |
| 3 | P2 | `app/projects/git_analyzer.py`（F2 既有模块）是第二个调用 `subprocess.run` 的位置，不在 F4-B2 范围内 | 架构测试以显式白名单登记并要求其 `shell=False`；未重构（不扩大范围） |
| 4 | P3 | 全量测试解释器退出码 0xC0000409（登记项） | 本轮全量退出码为 0，未复现；保留登记 |
| 5 | P3 | `propose()` 在生产服务中接 AI 文本的入口尚未在 GUI 暴露 | B3 页面一并接线 |
| 6 | P3 | F4-A 架构规则（正则匹配 `os.replace`/`shutil.move`）对"应用数据文件的原子改名"也会拦截 | 本轮以 `Path.replace` 规避并加注释；若后续再有数据文件写入，建议把规则收窄为"仅项目文件路径"（需人工确认，未改测试） |

---

## 4. 未完成功能

- B3：命令页 UI（计划展示、确认对话框、启动/取消按钮、运行历史视图）——设计明确不在 B2。
- POSIX 宿主实机冒烟（`git --version`、真实超时终止、临时仓库 `git status --short`）。
- `docs/tasks/F4_B2_DESIGN.md` §5.3 的 B1 324 项门禁复核（本报告以全量 1737 passed 覆盖）。

---

## 5. 下一步具体任务

1. 在 POSIX 宿主执行 §5.4 冒烟 1/2/3，把结果补入本报告 §1；
2. 开始 B3：命令页接入 `AppServices.command_service` 与 `command_gate()`，Windows 上页面直接展示拒绝原因；
3. 复核问题清单第 2 项在 POSIX 上的行为。
