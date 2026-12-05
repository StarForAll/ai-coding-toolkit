# 收敛 wf 控制流不可达逻辑

## Goal

以 `docs/workflows/wf/analysis/controlflow-unreachable-audit.md`（2026-12-05 复核，基线 `dbc29b4d` / 0.0.38）为事实来源，把 `docs/workflows/wf/` 里**没有真实入口的处置逻辑**收敛掉：删除零消费者函数与重复判据、撤回能力桩机制、删除无生产者的回执复用写/读路径、修正两条迁移登记，并同步上位稿契约与测试断言，使收口后的控制流只保留有触发者、前置事实、触发动作和出口的路径。

## Background

- 审计五档口径（A 可达 / B 条件可达 / C 无出口 / D 结构不可达 / E 证据不足）与逐项归属见审计 F1–F13。
- 本轮只处理 **D（结构不可达）与被它证明无生产者的实现**；C（有契约缺出口）中的 F5（模板占位双向核对）、F6（策展引用统计）、F13（实例引用巡检占位）不在本轮删除或接线范围，按 §5 待裁项保留原状。
- 项目工作流：dsh inline 模式；收口按 Phase 3.4 提交本任务范围内改动。`wf` 版本号只由人发起，本轮**不重建发行树、不改版本号**。

## Requirements

### R1 删除零消费者实现（审计 F1，保留 F5/F6 相关项）

删除下列 32 个顶层函数与 1 个异常类（路径相对 `docs/workflows/wf/payload/`，锚点为审计 F1 行号）：

| 位置 | 删除对象 |
|---|---|
| `bin/uninstall.py:333` | `_inside` |
| `install.py:3068` | `_evidence_entry` |
| `lib/wflib/actions.py:114,153` | `is_done`、`reentry_state` |
| `lib/wflib/assets.py:134,138,142,152` | `manifest_assets`、`load_required_steps`、`parse_release`、`git_ref_exists` |
| `lib/wflib/assets.py:166,182` | `local_branches`、`branch_source_check`（安装器自含同类实现，F7） |
| `lib/wflib/assets.py:22,147` | `CapabilityUnavailable` 与 `compare`（F3 撤桩后无抛出点） |
| `lib/wflib/cli.py:973,2757,4218` | `_binding_for`、`_requester_touch_paths`、`_unavailable` |
| `lib/wflib/config.py:164,193` | `load_global_config`、`project_python_key` |
| `lib/wflib/fingerprint.py:126` | `anchor_rule_version` |
| `lib/wflib/identity_store.py:139,144,302` | `routes_of_session`、`sessions_of_root`、`boundary_alive` |
| `lib/wflib/judgments.py:171` | `required_unverified_items` |
| `lib/wflib/paths.py:312` | `sorted_paths` |
| `lib/wflib/records.py:46,203,213,246,250` | `sorted_unique`、`merge_unknown`、`update_record`、`today_str`、`parse_time` |
| `lib/wflib/scope.py:1076,1122` | `attributed_by_other_tasks`、`workspace_groups` |
| `lib/wflib/spec.py:1040` | `_frontmatter_meta`（`curation_stats` 属 F6，保留） |
| `lib/wflib/tasks.py:4562` | `_load_decision_list` |
| `lib/wflib/writer.py:527` | `new_holder_id` |
| `lib/wflib/templates.py` 的 4 个函数与 `TemplateError` | **不删**，属 F5 待裁 |

保留项理由：`spec.curation_stats`、`templates.marker_uses/json_value_marker_violations/load_template_json/double_check/TemplateError` 是 F5、F6 契约的现存实现，删除会替人做出"撤回契约"裁定。

### R2 删除仅测试消费的函数（审计 F2）并保住其承载的真实判据

删除 `actions.step_done`、`decisions.subject_tokens`、`identity_store.verify_attachment_identity`、`lock.verify_holder`、`projection.chain_head_check`、`protocol.threshold_defaults`、`tasks.definition_human_ids`、`writer.blocking_receipts`。

同步处理：
- `tests/wf_protocol/test_invariants.py` 的 projection 等值断言改为直接从 `protocol.thresholds()` 计算缺省值，保留断言、不保留死函数。
- `full/r75_tests.py` / `full/r76_tests.py` 的锁存活探针改用产品原语 `lock.holder_mark` + `lock.proc_state`（`writer` 的死持锁判定本来就消费这两个原语），不删场景断言。
- `full/r59_tests.py` 的重复判据断言（`writer.blocking_receipts`）删除；产品判据 `tasks._block_overlapping_maintenance` 已由 task-start 面覆盖。
- 其余仅测试函数连同其单测一起删除，不留墓碑。

### R3 撤回能力桩与交付轮次机制（审计 F3）

删除全部桩相关事实源与消费点：
- `gates._stub_rounds`、`support_report` 中桩检测分支、`STEP_DELIVERY_ROUND` / `CURRENT_DELIVERY_ROUND` 常量与 `required_step_specs()` 的 `delivery_round` 键；
- `cli._unavailable`（R1）与 `cli.main()` 的 `except assets.CapabilityUnavailable`；
- `install.py::runtime_support` 导出的 `stubs`/`delivery_round`、`install.py` 自检的桩检测段；
- `scripts/wf_release_common.py` 清单生成中的顶层 `delivery_round` 与 `required_steps[].delivery_round`；
- 发行清单 schema 文本（机制稿 §10.2、实现稿 §4.2）与 `full/cp3_tests.py`、`test_w1_upgrade_path_identity.py`、`test_w3_hooks_sync.py`、`test_w4_upgrade.py` 中对应的夹具字段/断言。

保留：其他 `WF_CAPABILITY_UNAVAILABLE` 产生点（锁对象不可识别、缺必需资产、执行边界无法解析等）不动。

### R4 删除回执复用的写/读路径（审计 F12 的 D 面）

- `gates.write_receipt` 只写 `result=completed`，删除 `reused_from` / `skip_basis` 参数与 `skip_basis` 键；
- `gates.receipt_state` 只认 `completed`，删除 `reused` 返回与 `evaluate()` 的 `reused` 分支；
- `_has_stale_rule_receipt` 只按 `completed` 判过期；
- 机制稿 §11.2 的 `result` 取值、`reused` 写者、`skip_basis` 结构、§9.3 最终门禁第 1 项与非 `execution.required_steps` 字段表同步改为"completed 回执按期次/规则版本核验；重入不追加第二条"。

### R5 修正两条迁移登记（审计 F8）

`protocol/states.json`：`suspend` 的 `action` 改为真实写者 `task-rework`（notes 说明 `task-reassess` 只清挂起）；`archive-abnormal` 的 `action` 改为 `task-abandon`（notes 列出 `task-replace` / `run terminate` 复用同一异常终态写入）。

### R6 删除复评的恒假分支（审计 F9）

删除 `cmd_task_reassess` 的 `mine, holder = True, None` + `if not mine` 块与仅供其用的 `reassess_write_right`；命令 docstring 与机制稿 §6.2、实现稿 §6.4 ③、机制稿 §12.1 D07 的"未持权只报告待复评"改为"写权只作诊断，锁内仍核绑定与复评条件"。

### R7 删除交接接收方 key 的三处不可达拒绝（审计 F10）

删除 `_handover_begin` 中 `_problem = None` 恒假分支、重声明路径与首次交接路径的第二次形态校验（入口已在读决定文件前核过同一纯形态函数）；修正"`--allow-unverified-receiver` 已删除"的过期注释与缺了参数名的出口文案（该参数仍被附件与绑定守卫读取）。

### R8 删除审查/TDD 的不可达兜底（审计 F11）

- `verify_step("task.review-passed")`：删除 `complexity != complex` 的降级证据检查分支（`applicable()` 只在 `complex` 时选入该步骤；批准入口 `tasks.py:3704` 已有真实降级校验）。
- `verify_step("task.tdd-verified")`：删除"计划未要求 TDD"的最终兜底返回；未要求 TDD 时步骤不会被选入，保留下来的"文档/调查适用性"出口仍成立。

### R9 文档、审计处置与断言同步

- 上位稿只改被本轮契约变更触及的句子（机制稿 §6.2、§9.3、§10.2、§11.2、§12.1；实现稿 §4.2、§6.4、§7.1 相关行）；不改设计稿/charter 条文，不新增规则。
- 审计文档补"§9 本轮处置"表（finding → 处置 → 证据位置），§5 待裁项保留 F5/F6/F13。
- `.trellis/spec/docs/wf-delivery-discipline.md` §15 的事实来源数字由 34 校正为本轮复核口径（37/8），不新增规则。
- 测试侧：删除为死代码而存在的断言；删除后如场景仍成立，改用产品原语断言；`full/units.json` 的 `expect` 随实际断言数更新。

## Acceptance Criteria

- [ ] AC1 审计 F1/F2 删除对象在 `docs/workflows/wf/payload`、`docs/workflows/wf-cli`、`scripts`（排除 `scripts/tests`）中零命中：`rg -n '\b(_inside|_evidence_entry|is_done|reentry_state|manifest_assets|load_required_steps|parse_release|git_ref_exists|branch_source_check|local_branches|compare|_binding_for|_requester_touch_paths|_unavailable|load_global_config|project_python_key|anchor_rule_version|routes_of_session|sessions_of_root|boundary_alive|required_unverified_items|sorted_paths|sorted_unique|update_record|today_str|parse_time|attributed_by_other_tasks|workspace_groups|_frontmatter_meta|_load_decision_list|new_holder_id|step_done|subject_tokens|verify_attachment_identity|verify_holder|chain_head_check|threshold_defaults|definition_human_ids|blocking_receipts)\b'`（`install.py`/`uninstall.py` 自含实现同名属同名不同义，按文件逐个核对）
- [ ] AC2 桩/轮次机制零残留：`rg -n 'wf_delivery_round|_stub_rounds|CURRENT_DELIVERY_ROUND|STEP_DELIVERY_ROUND|CapabilityUnavailable|delivery_round' docs/workflows/wf/payload docs/workflows/wf-cli scripts`（排除 `wf-release/`）只剩历史说明或测试夹具的显式说明，无读取分支
- [ ] AC3 回执复用零残留：`rg -n 'reused_from|skip_basis|result.*reused' docs/workflows/wf/payload/lib/wflib` 无命中；`gates.receipt_state` 只返回 `completed`/`None`
- [ ] AC4 `states.json` 两条迁移指向真实写者，`protocol.py` 自校验通过；从公开入口断言 `suspended=True`（task-rework）与 `terminal=abnormal`（task-abandon）的写入
- [ ] AC5 `task-reassess` 未持写权不再返回 `pending_reassessment`；条件不齐仍返回 `waiting` + 逐条条件；docstring 与机制稿/实现稿描述一致
- [ ] AC6 交接 begin 的形态校验在入口只发生一次；出口文案含 `--allow-unverified-receiver`；注释不再声称该参数已删除
- [ ] AC7 `verify_step` 对 `task.review-passed`（非 complex）与 `task.tdd-verified`（计划未要求）不再有独立分支；TDD 文档适用性与批准降级校验仍通过既有断言
- [ ] AC8 `python3 scripts/validate-wf-design.py` 全绿（定义命中/消费点命中 ≥90%、三档表与索引结构性检查通过）
- [ ] AC9 相关单测与场景套件通过：`python3 -m unittest discover -s scripts/tests -p 'test_*.py'`（或按层分批）；`bash scripts/tests/wf_runtime/full/run_all.sh` 的受影响子集（cp1/cp3/r59/r75/r76 与按 `--list --changed` 建议的套件）通过，`units.json` 与实跑断言数一致
- [ ] AC10 最终 diff 复核：无无关重构、无新增"将来可能用"的占位分支/测试；审计 §9 与上位稿改动与代码一一对应

## Out of Scope

- F5（模板占位双向核对）、F6（策展引用统计）、F13（实例引用巡检占位）：不改实现、不接线，保持待裁。
- F4（`successor_id`）：审计已撤销 D 判定，不动。
- 能力桩之外的其他 `WF_CAPABILITY_UNAVAILABLE` 出口、异常归档、中断恢复、检查有效性、复杂任务审查、知识回流等 charter T4 必要控制。
- 发行树重建、版本号变更、tag/release 操作。
- 目标项目安装副本、`tmp/` 历史探针、仓库外调用者。

## Key Decisions

- D1（人裁 2026-12-05）：全量收敛，含能力桩撤回与回执复用写路径删除；F5/F6/F13 只留待裁。
- D2：删除契约承载的死实现时，同步改写上位稿对应句子并在审计 §9 记"破坏了什么承诺"。
- D3：测试只保留能锚在产品入口/产品原语上的断言；为死函数存在的断言直接删，不改造死函数求存。
- D4：本轮不动版本号与发行树（AGENTS.md 的"版本由人发起"）。
