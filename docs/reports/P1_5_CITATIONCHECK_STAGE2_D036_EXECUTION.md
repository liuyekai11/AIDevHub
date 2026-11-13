# P1.5 CitationCheck — d036 定点修订执行报告

- 分支：`feature/p1.3-provider-manager`；基线：`91017f2`
- 修改范围：仅 `app/projects/understanding/service.py`、`tests/test_project_understanding.py`
- R1–R4 既有修复全部保留；未重构；未触碰 parser、prompts、context_builder、Scanner、Adapter、数据库、Unity 工程
- 未 commit / push / stash / reset / clean；未删除或覆盖任何 untracked 文件

## 1. 问题 1：prompt 无法确认交付时，不用存储值证明

审查结论：主体规则在上一轮已满足（`_delivered_stack_entries` 的 `None` / `{}` / dict 三态，`_delivered_context` 不可读则 `False`），但 `_detected_cited` 中有一个旁路：

**`unproven_names` 的 `prose` 兜底**（service.py，`unproven_names` 计算处）。`prose` 文本里出现的技术名会豁免“未送达”判定——即使 prompt 已成功解析。这让 claim 自己的文字（例如 “Angular 3.” 中的 “angular”）重新承认了裁剪掉的存储标签。

修订：`prose` 剥离与豁免只在 `self._context_data is None`（prompt 不可读）时生效。prompt 可读时，未送达的名称一律 unproven。

- 可读 prompt + 标签未送达 → 降级（新测试 `test_a_stored_technology_the_prompt_lacks_is_not_restored`）
- 不可读 prompt → 工具类 claim 降级（新测试 `test_an_unreadable_prompt_proves_nothing_from_stored_values`，monkeypatch `_delivered_context` 返回 `None`）
- 可读且送达 → 保持 detected（新测试 `test_a_read_prompt_proves_what_it_actually_carries`）

## 2. 问题 2：明确声称的值必须与实际交付值一致

审查结论：`_field_matches` 已在上一轮实现值比对（`git.modified = 25` 必须等于送达值；列表字段按成员包含；`knowledge = []` 只在空列表成立；值不匹配或字段/段落不存在一律 False）。本轮补正反向测试：

- `test_a_cited_value_must_equal_the_delivered_one`：快照 branch=`main` →
  `git.branch = main` detected；`git.branch = dev` inferred；`git.branch`（只引用字段）detected；`git.is_fork = true`（字段不存在）inferred。

## 3. 测试结果

| 级别 | 结果 |
| --- | --- |
| `pytest tests/test_project_understanding.py -q` | **108 passed** |
| `pytest -q -k understanding` | **165 passed**, 673 deselected |
| `pytest -q` | **830 passed, 8 skipped** (83.5s) |

测试文件仍为纯新增：`git diff -U0` 中删除行数为 0；本轮新增 4 个测试（3 个问题 1，1 个问题 2）。

## 4. 回归校验

- 探针 `probe_r2`：A 全 detected；B 全 inferred；C 路径/标签 inferred、version detected；D 路径/标签 inferred、version detected（不可读 prompt 下工具类 claim 不回落）
- `probe_budget`：A/B 两种真实裁剪下，URP 引用标签或 manifest 路径均为 inferred
- `probe_git_scope`：12 项与上一轮一致（正确值 detected、编造值/段落 inferred、字段引用 detected）
- `probe_r4c`：11 项与上一轮一致
- 离线回放（36 条）：detected **11** / inferred 23 / unknown 2，与修订前一致，无新增 detected

## 5. 风险与已知限制

- `prose` 兜底现在只在 prompt 不可读时生效；若未来有“prompt 可读但只截断了部分内容”的形态，需要把“未送达”判定下沉到字段级。
- `test_an_unreadable_prompt_proves_nothing_from_stored_values` 用 monkeypatch 模拟不可读 prompt；生产路径中 `_delivered_context` 返回 `None` 的条件（无标签 / JSON 损坏）未改。
- `test_a_stored_technology_the_prompt_lacks_is_not_restored` 构造 prompt 时移除了 `"angular"` 标签以模拟裁剪后的送达内容（builder 本身不会逐标签裁剪），已在测试 docstring 说明。

## 6. 停止条件

按要求完成并停止，等待 ChatGPT 验收。
