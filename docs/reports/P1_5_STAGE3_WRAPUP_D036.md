# P1.5 阶段三收尾（d036）— 执行报告

- 分支 `feature/p1.3-provider-manager`，基线 `91017f2`
- 修改范围：`app/projects/understanding/service.py`、`tests/test_project_understanding.py`、`docs/reports/P1_5_CITATIONCHECK_STAGE3_REAL_API.md`（本报告为新增）
- 未重新调用真实 API；未写生产库；未改 Unity 工程；未 commit / push / stash / reset / clean；未删除任何原有 untracked 文件（仅删除了我自己在仓库内误建的空白 `%TEMP%/` 目录）

## 1. `_mentions()` CJK/拉丁词边界（定点修复，未重构评分器）

| 项 | 内容 |
| --- | --- |
| 复测发现 | 原规则 `(?<![a-z0-9])…(?![a-z0-9])` **本就把 CJK 当词边界**：「使用URP渲染」「包含physics系列」原规则即可识别；原报告“不会被识别”的判断不成立 |
| 实际缺陷 | 小数邻接：「使用unity.1」中的 `unity` 原规则会命中 |
| 修复 | 保留拉丁边界；新增 `_DECIMAL_LEFT=(?<![0-9][.,])`、`_DECIMAL_RIGHT=(?![.,][0-9])` |
| 引擎约束 | 本机 Python 3.12.10：look-behind 含 CJK 范围时，前一字为 CJK 会整体失配 —— 左侧边界必须拉丁-only，已写入注释 |
| 顺带修复 | `_strip_file_names` 引用了已删除常量 `_WORD_LEFT/_WORD_RIGHT`（调用即 `NameError`），改为行内拉丁边界 |
| 新增测试 | 反向（文件列表文件 → 降级 inferred）、正向（栈证据文件 → 保持 detected）、直接断言（`corrupted`/`urps`/CJK 邻接/版本号/`unity.1`） |

## 2. 阶段三统计三级核对并修正报告

| 层级 | detected | inferred | unknown |
| --- | --- | --- | --- |
| 模型原始回答 | 15 | 17 | 4 |
| `parse_understanding` 解析（单个 JSON 对象，1:1） | 15 | 17 | 4 |
| `CitationCheck` 最终 | 14 | 18 | 4 |

- 恰 1 条降级：`technical_stack_analysis#3`（URP 渲染层，仅引用文件名）。
- 原报告“原始 detected=20”为统计口径错误，已改为 15 并补充 §4.5 解释；问题 A 按复测结论重写。

## 3. 验证结果

| 检查 | 结果 |
| --- | --- |
| 新增边界测试 | 3 passed |
| `tests/test_project_understanding.py` | **111 passed**（原 108 + 3） |
| 36 条离线回放 | detected 11 / inferred 23 / unknown 2，n=36（与修复前一致，无回归） |
| 全量测试 | **833 passed / 8 skipped** |
| 生产库 | SHA1 `79e77cb1…4ea9`、行数 1/2/1/4/0 不变，只读打开 |

## 4. 停止

按要求停止，等待验收。
