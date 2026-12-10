# wf 控制流阶段 B：清理过期契约与无消费点机制

## Goal

按阶段 A 的证据链修正 wf 当前设计稿、机制稿、帮助文案与实现沉淀，消除“文档说一套、代码做一套”和“已退役机制继续留痕”的问题；保留 charter T4 的不可削减项与人裁边界，不新增层级或 skill。

## Background

阶段 A 已对 `docs/workflows/wf/`、`docs/workflows/wf-framework-*.md`、当前 13 个 skill 与 `payload/lib/wflib/` 做过源码级核对，并对照 2026-11-08 的四段真实 dogfood 会话。已确认：

- 单写者保护在当前“多会话各做各对象”的实际开发中不需要；当前实现已退役会话写权/绑定/代次，方向正确。
- 仍有事实性/契约性缺陷：设计稿多处仍要求 `bind --task`；`wf help` 仍描述已删除的“自动身份模式”；README/设计稿的 tag 事实仍停在 0.1.x。
- 仍有机制缺陷：旧策展记录缺少 `substantive_digest` 时跳过实质比较；非法 `debug_repeat_threshold` 会让 `task-check` 失败。
- 仍有沉淀：`wip_history` 只写不读；`save_binding`/`archive_binding` 无调用者；`--form-tolerant` 是空操作；`single_reviewer_acceptance` 整套命令面已无判定消费点。
- 审查默认仍生成旧五轴骨架；`wf-start` 重复承载定义/实例细节；机制稿与 §1.1 存在“历史注记 + 补丁层”。

## Requirements

### R1 事实性契约修正（必须）

- R1.1 删除设计稿 §4.1/§4.4/§8.2 中所有 `bind` 指令与“status/ready 回显最近对象”的表述，统一为显式 `--task`/`--run`。
- R1.2 修正 `wf help` 与错误出口中的“自动身份模式”：删除自动身份回退；`review-context --as` 明确为必填；`envelope` 说明改为显式对象。
- R1.3 以 `git tag --list 'wf-v*'` 实况重写 README §3 与设计稿 §1.1 的版本/tag 事实；修正 README §6 的 payload py 文件数与流程文档数。
- R1.4 修正 `check.py` 中 reuse 注释与代码相反的问题；修正 `task-new`/`runs.py` 中仍提 `bind` 的注释。

### R2 机制正确性修正（必须）

- R2.1 旧策展记录缺少 `substantive_digest` 且当前规则可计算实质摘要时，不得直接 `continue`；至少用整文件 digest 比较，变化即报“substantive rule changed since curation”或要求重新策展。
- R2.2 `task-check` 不再用严格 `ctx.debug_threshold` 阻断；`debug_repeat` 只走 tolerant 事实。非法提醒键应显示 `debug_repeat.unavailable`，不阻断 Check。
- R2.3 补针对性回归：旧策展记录升级、非法 `debug_repeat_threshold`、`review-context --as`/默认协议、help 文案与实现同源。

### R3 无消费点/空操作清理（必须，删除或给出真实消费点）

- R3.1 `wip_history`：删除，或纳入 `status`/`stop`/归档预览并让第二次 `stop` 必须确认覆盖上一次去向。二选一，不留只写不读。
- R3.2 `save_binding`/`archive_binding`：无调用者则删除；保留 `load_binding`/`binding_owners` 并在 docstring 写清“只读历史/合成提示”。
- R3.3 `--form-tolerant`：从帮助、注册表、解析器删除；保留有真实行为的 `--strict-form`。
- R3.4 `single_reviewer_acceptance`：删除专用命令面（acceptance/revoke/draft/quote/source 与专用 schema），保留 `facts.advisory.single_reviewer`；如仍需人签留痕，改用普通 `judgments`，不维护专用 schema。已由人确认撤回 2026-12-08 的“可写留痕”入口。

### R4 审查默认与指引结构（必须）

- R4.1 `review-context` 默认生成最小报告；旧五轴骨架改为显式 `--full`/`--legacy`，旧报告仍可只读导入。
- R4.2 `wf-start` 去重：只保留“选对象 + 普通任务 + 指向 `instance-flow`/`wf help`”；定义/实例完整步骤回到 `instance-flow` 唯一完整定义位；合并重复的“旧会话兼容/enable”段。
- R4.3 审查独立性完整论述只保留一处（设计稿 §6.5），其余位置一句判断 + 指针；删除 `wf-review`/`review-flow`/`quick-reference`/`wf-review-action` 的重复全文。

### R5 结构性重写（已纳入本任务）

- R5.1 机制稿：把已退役的 `bind`/`acquire`/`generation`/`activation` 段落移出正文到历史附录，正文只保留当前语义；按设计稿 §0 维护协议重写，而不是顶部一句“历史记录”。
- R5.2 设计稿 §1.1：拆为“AI 使用原则（默认规则/自决面/交人判据/两条护栏）”与“机制契约（执行器/命令启动/分支边界/固定流转）”；合并多处“已登记例外”为一张表；同步索引与 `validate-wf-design.py`。
- R5.3 更新 `wf-framework-design.index.md` 的语义消费列与 `scripts/validate-wf-design.py` 的覆盖断言；按 revision gate 第 8 条做反向回扫清单。

### R6 明确不在本任务内（需单独人裁）

- `stop` 的“部分提交 + 部分保留”混合去向（需改 wip schema）。
- `archive` 对 `preexisting_in_scope` 的默认提交口径（改为默认阻断/显式接手会改变 2026-12-07 口径）。
- 审查缺口接受（`--gap-acceptance`）的收窄（涉及审查强度）。
- `runs.py` 实例子系统的冻结/裁剪（charter T2 目标，需 T6 数据）。
- Trellis 硬阻断的放宽（2026-12-10 人裁）。

## Acceptance Criteria

- [x] A1 设计稿、README、`wf help` 与错误出口不再出现已退役的 `bind`/自动身份模式/0.1.x 版本事实；相关命令示例可直接执行。
- [x] A2 旧策展记录在规则 `check`/active `clauses` 改变后必须被识别（阻断或要求重新策展），不得静默沿用。
- [x] A3 非法 `debug_repeat_threshold` 不再阻断 `task-check`，`debug_repeat.unavailable` 可见；正常配置行为不变。
- [x] A4 `wip_history` 不再只写不读；`save_binding`/`archive_binding` 无死代码；`--form-tolerant` 不再出现在帮助/注册表；`single_reviewer_acceptance` 的处理符合人确认的选项。
- [x] A5 `review-context` 默认生成最小报告；旧协议需显式请求；旧报告仍可导入。
- [x] A6 `wf-start` 不再复述 `instance-flow` 的完整定义/实例步骤；审查独立性完整论述只在一处。
- [x] A7 机制稿已把写权/绑定/activation 旧状态机移入历史附录；§1.1 完成拆分；索引/检查器/反向回扫清单同批更新；`validate-wf-design.py` 七项检查与覆盖率达标。debug-ruling 在 §1.3/§11.2 表格中的历史 schema 残留登记为后续候选（当前代码不产生这些条目）。
- [x] A8 相关回归通过（目标单测/validators；发行树重建待版本 bump）：`scripts/tests/wf_runtime` 目标用例、`scripts/validate-wf-docs.py`、`scripts/validate-skills.sh`、`build-wf-release.py --verify`（若触及 payload/发行树）。

## Out of Scope

- 不恢复会话写权/绑定/代次门禁。
- 不删除复杂任务审查、必要验证、人签完成门禁（charter T4）。
- 不新增 skill、层级、调度器、MCP 依赖。
- 不在本任务内改 `stop` 混合去向、`archive` preexisting 默认、review gap acceptance、runs 裁剪、Trellis 硬阻断。

## Decisions

- D1（2026-12-10，人确认）：R5 纳入本任务。机制稿与设计稿 §1.1 做结构性重写，并同批更新索引与 `validate-wf-design.py`。
- D2（2026-12-10，人确认）：`single_reviewer_acceptance` 删除专用命令面（acceptance/revoke/draft/quote/source 与专用 schema），只保留 `facts.advisory.single_reviewer`。旧记录按只读兼容处理，不再产生新写入。
- D3（2026-12-10，人确认）：R6 五项均不纳入本任务，只登记为后续候选，不改变既有承诺/默认值。
- D4（技术决定）：`wip_history` 删除；同一对象已有未处置 `handoff.wip` 时，第二次 `stop` 必须在决定里显式 `replace_previous=true`，否则 `WF_SEMANTIC_DECISION` 并回显上一次去向。这样人签不会被静默覆盖，且不保留只写不读字段。

## Open Questions

- 无阻塞问题。R6 五项已登记为后续候选，不在本任务内实施。

## Verification Record（2026-12-10）

- `python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'`：2155 tests OK（skipped 43）。
- `python3 -m unittest discover -s scripts/tests/wf_review -p 'test_*.py'`：481 tests OK。
- `python3 scripts/validate-wf-design.py`：七项 + 覆盖率通过（定义 100% / 消费 100% / 输入摘要 4/4）。
- `python3 scripts/validate-wf-docs.py`：OK。
- `./scripts/validate-skills.sh`：25 skills OK。
- `run_all.sh --subset` 相关套件（r71/r58/r55/r35r37/r60/r75/r79/r84/r89/r90/f1_ordinary/p5_v1）：12/12 OK；review repro 组 17/17 OK。
- `build-wf-release.py --verify`：源树先行的预期差异；发行树由人发起版本 bump 时重建，不在本任务内改版本。

## Follow-up（不在本任务内）

- `debug-ruling` 在机制稿 §1.3/§11.2 的表格与场景行中仍有历史 schema 描述；当前代码已不产生这些条目（`debug_repeat_triggers` 返回空、`cli.py` 拒绝 debug-ruling 决定）。彻底迁移需与失败计数表同批重写，另开任务。
- R6 五项：`stop` 混合去向、`archive` preexisting 默认、review gap acceptance 收窄、runs 裁剪、Trellis 硬阻断；均需单独人裁。
