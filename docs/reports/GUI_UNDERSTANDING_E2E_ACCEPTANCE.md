# AIDevHub Understanding GUI 端到端人工验收报告

- 日期：2026-11-12
- 分支：`feature/p1.3-provider-manager`（基线提交 `91017f2`）
- 范围：GUI 端到端验收（选择项目 → 上下文读取 → 真实 API 调用 → 结果解析 → 七个结果模块展示 → 证据徽标 → 运行记录 → API 异常提示）
- 数据库：生产库 `data/ai_dev_hub.db`，本轮**只允许正常业务写入**，未清空、未重建
- 结论：五项验收全部通过；验收中发现 3 个界面问题，均已最小修复并补充测试

---

## 1. 验收方式

本机无可用交互桌面来自动点击真实窗口，因此用一段**离屏驱动脚本**（`%TEMP%/r2review/gui_e2e_acceptance.py`，不在仓库内）实例化真实的 `MainWindow`，对页面控件的真实槽函数（`_git_clicked` / `_scan_clicked` / `_detect_clicked` / `btn_load.click` / `btn_run.click`）逐个触发，再读回页面渲染出的表格、徽标与提示文本。

- 走的是与用户点击完全相同的页面 → `BackgroundTask` → Service 代码路径，没有绕过 UI 直接调 Service。
- `QMessageBox` 临时替换为「记录而不阻塞」的桩（离屏事件循环下模态框会永久阻塞），记录到对话框的标题/正文即视为用户看到的内容。
- Understanding 一步是**真实 API 调用**（DeepSeek），离线无法替代。
- 标准 pytest 套件（835 passed / 8 skipped）与本次脚本是两条独立验证线。

截图：`%TEMP%/gui_e2e/01_projects.png` … `08_error.png`（含 9 个结果 tab 的 `06b_tab_0.png` … `06b_tab_8.png`）。原始数据：`%TEMP%/gui_e2e/report.json`。

> 说明：离屏平台默认不注册系统字体，首轮截图中文为方框。脚本改为注册 `C:\Windows\Fonts` 字体并使用 Microsoft YaHei 后重跑，最终一组截图（14:31）中文渲染正常。

---

## 2. 验收结果

### 2.1 选择项目、执行 Understanding —— 通过

| 项 | 观测值 |
| --- | --- |
| 项目列表 | 1 行：`1 · AI Dev Hub`（Python，`D:/AItool/AI Dev Hub`，状态正常） |
| 理解页项目选择 | `1 · AI Dev Hub` |
| 模型选择 | `（使用默认模型）` |
| 结果提示 | `AI 理解完成（上下文完整度：partial）。` |
| 项目概览 | 562 字，内容与项目实际结构一致（`app/main.py`、`app/ai`、`app/projects` 等） |

### 2.2 上下文读取 / 真实 API 调用 / 结果解析 —— 通过

**上下文读取**（Context 页「加载上下文」）：

- 完整度 `partial`，JSON 10 298 字符
- 来源：`project=read, profile=read, knowledge=absent, git=read, structure=read, stack=read`
- 页面提示：`上下文已加载，但有警告：read: knowledge is not stored`（知识库为空，属预期，页面如实提示）

**真实 API 调用**（日志）：

```
DeepSeek chat usage: model=deepseek-flash finish_reason=stop success=True
max_tokens=8000 prompt_tokens=3529 completion_tokens=2776 transport=http http_status=200 thinking=disabled
```

**结果解析**：结构化结果完整（概览 + 7 个分节），模型信息表：

| 字段 | 值 |
| --- | --- |
| 模型 / Provider / 传输 | `deepseek-flash` / `deepseek` / `http` |
| 提示词版本 / 字数 | `1.2` / `11591` |
| 上下文字数 | `6734` |
| 输入 / 输出 tokens | `3529` / `2776` |
| 温度 / 推理模式 | `0.2` / `disabled` |

### 2.3 数据库保存 —— 通过（按设计理解）

`understand()` 本身**按设计不写库**（`service.py` 明示 “The stored data is only read; nothing is persisted by this call”），因此这一步的正确观测是：结果可由已存数据复现，且不产生任何意外写入。

- 运行后 `project_scan_runs` / `project_git_snapshots` / `project_profiles` / `project_knowledge` 计数与理解调用前后一致（该步前后只增来自扫描/Git 刷新，见 §5）。
- Context 页在理解后重新「加载上下文」仍得到同一项目数据（读取时间刷新、内容一致）。

**写入核算**（本轮全部写入均为授权业务写入，经页面自身路径产生）：

| 时间 | 动作 | `project_scan_runs` | `project_git_snapshots` |
| --- | --- | --- | --- |
| 会话开始时 | — | 2 | 4 |
| 最终一轮之前 | 3 轮验收运行 | 7 | 9 |
| 最终一轮 | 扫描 +1、Git 刷新 +1 | **8** | **10** |

`projects` 恒为 1，`project_profiles` 恒为 1，`project_knowledge` 恒为 0（未改写，未清空）。最终库 SHA1：`c723adb08565127c122ecdcebe7e86cb0d0d2a86`。

### 2.4 七个结果模块页面展示 —— 通过

9 个 tab：`项目概览`、`技术栈分析`、`架构分析`、`核心模块`、`依赖`、`项目状态`、`风险`、`建议`、`模型信息`。

| 模块 | 行数 | 证据等级分布 |
| --- | --- | --- |
| 技术栈分析 | 7 | 3 已检测 / 4 AI 推断 |
| 架构分析 | 7 | 1 已检测 / 5 AI 推断 / 1 无依据 |
| 核心模块 | 6 | 1 已检测 / 5 AI 推断 |
| 依赖 | 5 | 4 已检测 / 1 无依据 |
| 项目状态 | 5 | 4 已检测 / 1 AI 推断 |
| 风险 | 5 | 3 已检测 / 2 AI 推断 |
| 建议 | 5 | 5 AI 推断 |

（数量随模型每次输出略有差异，属正常；结构、等级与依据列稳定。）

### 2.5 detected / inferred / unknown 徽标与引用依据 —— 通过

- 徽标计数：`已检测` 16 / `用户知识` 0 / `AI 推断` 22 / `无依据` 2（共 40 条）
- `level_labels_ok = true`：每个证据等级都由 `EVIDENCE_LABELS` 渲染为固定中文徽标，没有原始英文枚举值漏出
- `basis_filled = 7`：7 个分节表的「依据」列全部有值，例如
  - 技术栈分析 → `pyproject.toml, requirements.txt`
  - 架构分析 → `app/main.py, app/ai, app/core, app/database, app/projects, app/ui`
  - 项目状态 → `git.branch, git.is_detached, git.present`
  - 风险 → `git.is_dirty, git.modified, git.untracked`
- 未出现在上下文中的断言被降级为 `无依据`，而非伪装成 `已检测`

### 2.6 运行记录查看 —— 通过

- 扫描记录表：8 条，ID 8→1 倒序，状态 `completed`，文件数 136 / 2.6 MB，未截断
- Context 页与控制页各自首次进入时都自行加载最新记录，切页后重新加载正常
- Git 记录：分支 `feature/p1.3-provider-manager`、提交 `91017f25`、改动 `修改 7 / 新增 0 / 删除 0 / 未跟踪 18`、远端主机 `github.com`、采集时间已填充

### 2.7 API 异常提示 —— 通过

注入 `UnderstandingProviderError(code="no_api_key")` 后的实际 UI：

- 对话框标题：`AI 理解失败`
- 正文：`Provider 未配置 API Key。建议：在 .env 中配置 DEEPSEEK_API_KEY 后重启。（错误码：no_api_key）`
- 页面提示：`AI 理解失败。`
- 按钮恢复可用，可再次点击

异常文本与凭据从不进入界面，只显示稳定错误码与中文建议。

---

## 3. 发现的问题

| # | 问题 | 严重度 | 是否阻塞 |
| --- | --- | --- | --- |
| 1 | Git 刷新后，「远端主机」「采集时间」显示 `—` | 中 | 否（展示不全） |
| 2 | Understanding 类异常在界面显示为 `操作失败（错误码：UnderstandingFormatError）` 等英文类名，无中文说明 | 中 | 否（信息可读性差） |
| 3 | `MainWindow` 就绪提示在导航初始化阶段设置，依赖构造顺序 | 低 | 否（防御性修复） |

**问题 1 根因**：页面渲染的是**实时** `GitInfo`（字段 `modified_count`、`remote_url`，且没有 `remote_host` / `captured_at`），而存储快照 `GitSection` 才有这两项。`Presenters` 只做了 `*_count → *` 的映射，导致实时刷新后两项恒为 `—`，而重新加载已存快照时正常。

**问题 2 根因**：`ERROR_LABELS` / `ERROR_ADVICE` 只有 Provider 与项目层的稳定码，`exception_code()` 对未登记的异常回退为类名。

**问题 3 说明**：`_setup_ui()` 中先 `showMessage("就绪")` 再连接 `currentRowChanged`，而 `addItems` 期间 Qt 已会发出该信号，顺序上依赖“状态栏先建好”这一隐含前提。改为在构造末尾 `nav.setCurrentRow(0)` 之后设置就绪消息，语义更明确。

---

## 4. 修复内容

修改严格限于必要文件，无重构。

### 4.1 `app/ui/presenters.py`

- `GitInfo` 实时结果经 `_analyzer_git()` 归一化：
  - `*_count → *`（沿用原映射）
  - `remote_host` 由 `urlsplit(remote_url).hostname` 推导，**只取主机**，URL 中的用户信息/凭据绝不展示
  - `captured_at` 取当前时间（本次分析即此刻采集）
  - 只在实时 `GitInfo` 形状（含 `modified_count` 或 `remote_url`）时走该支路，存储快照路径不变
- `ERROR_LABELS` / `ERROR_ADVICE` 新增：`UnderstandingFormatError`、`UnderstandingProviderError`、`UnderstandingError`、`project_not_found`，各配中文标签与操作建议

### 4.2 `app/ui/main_window.py`

- 就绪消息从 `_setup_ui()` 移到 `__init__` 中 `nav.setCurrentRow(0)` 之后
- 原位置改为说明性注释，避免后续再被移动回去

### 4.3 `tests/test_ui_presenters.py`

- `test_error_text_of_unparseable_answer_is_chinese_not_a_class_name`：断言中文标签、含建议、以错误码结尾、原始异常文本不出现
- `test_live_git_info_shows_remote_host_and_capture_time`：实时 `GitInfo`（`remote_url` 中含 `user:secret@`）渲染后 `远端主机 == github.com`、`采集时间` 非空、改动计数正确，且输出中不含 `secret`

未修改 `parser.py` / `prompts.py`（其未提交改动属 Stage-2，本轮不触碰），未修改 Service 业务逻辑。

---

## 5. 测试结果

| 命令 | 结果 |
| --- | --- |
| `.venv/Scripts/python.exe -m pytest -q`（全量） | **835 passed, 8 skipped**，76.8s |
| `tests/test_ui_presenters.py`（单文件） | 34 passed |
| `tests/test_ui_pages.py`（单文件） | 25 passed |

全量套件在各次运行/脚本结束之后执行，覆盖了本轮 UI 修复。

已知、非本轮引入的告警：启动时日志出现 `DeepSeek SDK transport initialization failed`，随后自动回退 HTTP 传输并成功（`transport=http http_status=200`），属既有问题 C，不影响功能。

---

## 6. 工作区状态

本轮**未 commit / push / stash / reset / clean**，未删除任何 untracked 文件。

```
 M app/projects/understanding/parser.py      (Stage-2 既有改动，未触碰)
 M app/projects/understanding/prompts.py     (Stage-2 既有改动，未触碰)
 M app/projects/understanding/service.py     (阶段 3 收尾修复)
 M app/ui/main_window.py                     (本轮修复 3)
 M app/ui/presenters.py                      (本轮修复 1、2)
 M tests/test_project_understanding.py       (阶段 3 测试)
 M tests/test_ui_presenters.py               (本轮测试)
?? docs/reports/...                          (各阶段报告，含本文件)
```

---

## 7. 遗留观察（未修，待审查决定）

1. **模型信息「预算」显示 `—`**：`ContextBudget` 记录的是字符预算（`max_chars` / `hard_max_chars`），理解页未设置字符预算时两者均为 `None`，界面便显示 `—`。而实际生效的是 token 预算（日志 `max_tokens=8000`）。建议后续要么把 token 预算写入 `model_info`，要么将标签改为「字符预算」，避免用户误读为“未设预算”。
2. **`type` 列显示 `unknown`**：项目列表的「类型」来自项目登记字段，AIDevHub 自身未设置。不属阻塞。

以上两项均不影响功能，本轮不扩大修改范围。
