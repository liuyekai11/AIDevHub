# AI Dev Hub

AI Dev Hub — AI 多模型开发协作管理平台。

本版本（GUI-1）在已有后端能力之上提供第一个可实际操作的图形界面：项目管理、
项目扫描、技术栈识别、Git 信息、项目上下文查看、AI 项目理解与 AI Provider
连通性检查。

## 环境要求

- Windows 11（其他平台未验证）
- Python 3.12（已在 3.12.10 上验证）
- 依赖版本见 `requirements.txt`，其中 `PySide6` 为图形界面运行时

## 安装与启动

在项目根目录执行（PowerShell）：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.main
```

启动时会自动创建/迁移数据库 `data/ai_dev_hub.db`（幂等，可重复启动）。
数据库初始化失败时会弹出错误对话框并退出，细节写入日志。

未配置 API Key 时程序仍可正常启动：项目、上下文、扫描、Git 等页面全部可用，
只有 AI 理解与连通性检查会返回稳定的错误码（如 `no_api_key`）。

## 配置 AI Provider

在项目根目录的 `.env` 中配置（不要把真实 Key 提交到仓库）：

```
DEEPSEEK_API_KEY=你的 Key
DEFAULT_MODEL=deepseek-flash
```

界面上的“AI 模型”页只显示 Key 是否已配置，**不会显示 Key 内容**。

## GUI 页面

左侧导航包含四个可用页面，其余导航项标注“（后续功能）”，点击只显示占位说明：

| 页面 | 功能 |
| --- | --- |
| 项目 Projects | 项目列表、添加项目目录、扫描、技术栈检测、刷新 Git；下方分页展示技术栈 / Git / 扫描记录 |
| 上下文 Context | 通过 `ProjectContextReader` 读取项目上下文，展示完整度、缺失来源、警告与格式化 JSON |
| AI 理解 Understanding | 选择项目与模型，调用项目理解服务，展示概览、技术栈分析、架构、核心模块、依赖、状态、风险、建议，以及证据等级、依据和模型调用信息 |
| AI 模型 Models | Provider 状态、可用模型、默认模型、API Key 状态、连通性检查（含远端模型与耗时） |

扫描、技术栈检测、Git 刷新、AI 理解与连通性检查都在后台线程中执行，
执行期间相关按钮会被禁用，界面不会被阻塞；异常会以稳定的错误码提示，不会崩溃。

## 人工测试建议

1. 启动程序，确认主窗口显示四个可用页面与六个“后续功能”占位项。
2. “项目”页点击“添加项目…”，选择一个代码目录并确认。
3. 选中该项目，依次点击“扫描项目”“检测技术栈”“刷新 Git”，确认下方分页更新。
4. 切换到“上下文”页，选择该项目并点击“加载上下文”，确认状态与 JSON 显示。
5. （已配置 Key 时）切换到“AI 理解”页，选择项目后点击“AI 理解项目”，确认各分页结果与模型信息。
6. 切换到“AI 模型”页，确认默认模型、模型列表与 Key 状态；点击“检查连通性”。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

GUI 测试使用 Qt 的 `offscreen` 平台运行，不需要显示器。
