# 实施计划：收敛 wf 控制流不可达逻辑

> 顺序按"先代码、再协议、再上位稿、最后审计/纪律"，每步都能单独验证与回滚。
> 所有命令从仓库根运行；Python 用 `/softwares/python/bin/python3`（仓库既有约定）。

## 0. 开工前基线

- [ ] `git status` 只含用户未提交的审计文档改动，先记录其 `git diff` 摘要（不得丢弃）。
- [ ] 记录基线：`python3 scripts/validate-wf-design.py`（应全绿）；`rg` 各删除符号的命中清单（用于收口对比）。
- [ ] 读取 `.trellis/spec/docs/wf-delivery-discipline.md` §15 与 `docs/workflows/wf-framework-charter.md` T4/T6/T7（已读，写入任务记录）。

## 1. R1 孤儿函数删除（代码）

逐文件删除（先调用者后调用者链）：

- [ ] `bin/uninstall.py`: `_inside`
- [ ] `install.py`: `_evidence_entry`
- [ ] `lib/wflib/actions.py`: `is_done`、`reentry_state`
- [ ] `lib/wflib/assets.py`: `manifest_assets`、`load_required_steps`、`parse_release`、`git_ref_exists`、`local_branches`、`branch_source_check`、`compare`、`CapabilityUnavailable`（R3 完成后类才无抛出点）
- [ ] `lib/wflib/cli.py`: `_binding_for`、`_requester_touch_paths`、`_unavailable`（R3 再删 `main()` 的异常转换）
- [ ] `lib/wflib/config.py`: `load_global_config`、`project_python_key`
- [ ] `lib/wflib/fingerprint.py`: `anchor_rule_version`
- [ ] `lib/wflib/identity_store.py`: `routes_of_session`、`sessions_of_root`、`boundary_alive`
- [ ] `lib/wflib/judgments.py`: `required_unverified_items`
- [ ] `lib/wflib/paths.py`: `sorted_paths`
- [ ] `lib/wflib/records.py`: `merge_unknown` → `update_record` → `sorted_unique`、`today_str`、`parse_time`
- [ ] `lib/wflib/scope.py`: `attributed_by_other_tasks`、`workspace_groups`
- [ ] `lib/wflib/spec.py`: `_frontmatter_meta`
- [ ] `lib/wflib/tasks.py`: `_load_decision_list`
- [ ] `lib/wflib/writer.py`: `new_holder_id`（连带 `import uuid`）
- [ ] 导入清理：按 design §2.1 表逐个核对，不留未用导入/未用局部 import。
- [ ] 验证：`python3 -c "import sys; sys.path.insert(0,'docs/workflows/wf/payload/lib'); import wflib.cli"` 等逐模块导入；`python3 -m compileall -q docs/workflows/wf/payload`。
- [ ] 提交点 A：`refactor(wf): 删除零消费者函数（审计 F1）`。

## 2. R2 仅测试函数删除与断言迁移

- [ ] 删 `actions.step_done`、`decisions.subject_tokens`、`identity_store.verify_attachment_identity`、`lock.verify_holder`、`projection.chain_head_check`、`protocol.threshold_defaults`、`tasks.definition_human_ids`、`writer.blocking_receipts`。
- [ ] 单测调整：
  - `test_action_steps_shape.py`：删 `step_done` 两条用例与 legacy-step 用例。
  - `test_decision_canonical.py`：删 `subject_tokens` 断言/用例。
  - `test_identity_store.py`：删 `verify_attachment_identity` 用例。
  - `test_lock.py`：删 `verify_holder` 用例。
  - `test_projection.py`：删 `chain_head_check` 用例。
  - `test_invariants.py`：projection 等值断言改为从 `protocol.thresholds()` 就地计算缺省值。
  - `test_acceptance_identity.py`：删 `definition_human_ids` 断言（保留 `human_object_ids` / `definition_verification_ids`）。
  - `test_writer_dead_reset.py`：只按需改 docstring 里对 `verify_holder` 的引用（代码用 `probe_holder`，不动行为）。
- [ ] 场景套件调整：
  - `full/r75_tests.py`：存活探测用 `wf_lock.holder_mark(F)` + `wf_lock.proc_state(os.getpid())` 断言。
  - `full/r76_tests.py`：同上，保留"探测与运行时同一事实源"场景。
  - `full/r59_tests.py`：删两条 `writer.blocking_receipts` 断言（重叠判据由 task-start 面覆盖），`expect` 8→6。
- [ ] 验证：`python3 -m unittest scripts/tests/wf_runtime/test_action_steps_shape.py scripts/tests/wf_runtime/test_decision_canonical.py scripts/tests/test_identity_store.py scripts/tests/wf_runtime/test_lock.py scripts/tests/wf_review/test_projection.py scripts/tests/wf_protocol/test_invariants.py scripts/tests/wf_runtime/test_acceptance_identity.py`
- [ ] 提交点 B：`refactor(wf): 删除仅测试消费的函数并迁移断言（审计 F2）`。

## 3. R3 撤回能力桩与交付轮次

- [ ] `lib/wflib/gates.py`：删 `_stub_rounds`、`STEP_DELIVERY_ROUND`、`CURRENT_DELIVERY_ROUND`、`required_step_specs()` 的 `delivery_round`、`support_report()` 桩分支与 `delivery_round` 校验段。
- [ ] `lib/wflib/cli.py`：删 `main()` 的 `except assets.CapabilityUnavailable`（`_unavailable` 已在 R1 删除）。
- [ ] `install.py`：`runtime_support()` 去掉 `stubs`/`delivery_round`；自检去掉桩检测段与 `manifest.delivery_round` 校验。
- [ ] `scripts/wf_release_common.py`：清单不再写顶层 `delivery_round` 与 `required_steps[].delivery_round`。
- [ ] 夹具/测试：`full/cp3_tests.py` 删"合成桩探针"与"缺交付轮次被拒"断言（`expect` 19→17）；`test_w1_upgrade_path_identity.py`、`test_w3_hooks_sync.py`、`test_w4_upgrade.py` 去掉 `delivery_round` 字段引用。
- [ ] 验证：`bash scripts/tests/wf_runtime/full/run_all.sh --subset`（`WF_SUITES=cp3_tests`）；`python3 -m unittest scripts/tests/test_install_manifest.py scripts/tests/test_build_wf_release.py`。
- [ ] 提交点 C：`refactor(wf): 撤回能力桩与交付轮次机制（审计 F3）`。

## 4. R4 删除回执复用写/读路径

- [ ] `lib/wflib/gates.py`：`receipt_state` 只认 `completed`；删 `evaluate` 的 `reused` 分支；`write_receipt` 去 `reused_from`/`skip_basis`；`_has_stale_rule_receipt` 只判 `completed`。
- [ ] 调用点核对：`tasks.py` 6 处 `write_receipt(...)` 不传被删参数，签名兼容。
- [ ] 测试：`full/cp1_tests.py` 删"不含非法 reused"断言（`expect` 20→19）；`rg skip_basis|reused` 复核无产品读取。
- [ ] 验证：`bash scripts/tests/wf_runtime/full/run_all.sh --subset`（`WF_SUITES=cp1_tests`）；`python3 -m unittest scripts/tests/wf_runtime/test_acceptance_identity.py`。
- [ ] 提交点 D：`refactor(wf): 删除无生产者的回执复用路径（审计 F12）`。

## 5. R5 迁移登记修正

- [ ] `protocol/states.json`：`suspend.action=task-rework`、`archive-abnormal.action=task-abandon`，notes 写清真实写者与复用入口。
- [ ] 验证：`python3 -m unittest scripts/tests/wf_protocol/test_invariants.py`；内存探针 `protocol.States(json.load(...))` 通过。
- [ ] 入口断言：在复评/归档相关套件中断言 `task-rework` 写 `suspended=True`、`task-abandon` 写 `terminal=abnormal`（已有断言则只核不重复新增）。

## 6. R6 复评死分支

- [ ] `lib/wflib/tasks.py`：删 `reassess_write_right` 与 `cmd_task_reassess` 的 `mine, holder = True, None` / `if not mine` 块；docstring 改"写权只作诊断"。
- [ ] 测试：`test_rework_reassess.py` 删 `reassess_write_right` 用例；`test_reassess_consumption.py` 去掉对该符号的 `mock.patch`。
- [ ] 文档：机制稿 §6.2、§12.1 D07；实现稿 §6.4 ③。
- [ ] 验证：`python3 -m unittest scripts/tests/wf_runtime/test_rework_reassess.py scripts/tests/wf_runtime/test_reassess_consumption.py`。

## 7. R7 交接 key 校验

- [ ] `lib/wflib/cli.py::_handover_begin`：删 `_problem = None` 块与两处重复 `handover_receiver_key_problem` 校验；修正"已一并删除"注释与缺参数名的出口文案。
- [ ] 验证：`python3 -m unittest scripts/tests/wf_runtime/test_handover_discovery.py`；补一条"入口只校验一次"的行为断言（现有用例若已覆盖则只核）。
- [ ] 提交点 E：`fix(wf): 收敛复评/交接/审查门禁的不可达分支（审计 F9-F11）`（与 §8 合并）。

## 8. R8 审查/TDD 兜底

- [ ] `lib/wflib/gates.py::verify_step`：删 `task.review-passed` 的非 complex 段；`task.tdd-verified` 合并为"未要求红绿 → 文档性适用性出口"单一返回。
- [ ] 测试：`test_tdd_gate_history.py`、`test_gate_timing.py`、`test_acceptance_identity.py` 复核；批准侧降级校验断言（`tasks.py:3704`）保持不变。
- [ ] 验证：`python3 -m unittest scripts/tests/wf_runtime/test_tdd_gate_history.py scripts/tests/wf_review/test_gate_timing.py scripts/tests/wf_runtime/test_acceptance_identity.py`。

## 9. R9 文档与审计

- [ ] 机制稿（§6.2、§9.3、§10.2、§11.2、§12.1）与实现稿（§4.2、§6.4、§7.1）按 design §2.6 改写。
- [ ] 审计文档新增 §9"本轮处置"表；§5 标注已裁/待裁。
- [ ] 交付纪律 §15 事实来源计数 34→37。
- [ ] 验证：`python3 scripts/validate-wf-design.py`（全绿）；`rg -n 'delivery_round|skip_basis|reused|能力桩' docs/workflows/wf-framework-mechanism.md docs/workflows/wf-framework-implementation.md` 复核只剩历史说明。

## 10. 收口

- [ ] AC1–AC3 的 `rg` 零命中检查（含 `scripts` 排除 `tests` 后逐项确认同名不同义）。
- [ ] 全量单测：`python3 -m unittest discover -s scripts/tests -p 'test_*.py'`（或按目录分批，记录失败项与原因）。
- [ ] 受影响场景套件：`WF_SUITES="cp1_tests,cp3_tests,r59_tests,r75_tests,r76_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset`；按 `run_all.sh --list --changed` 建议补跑。
- [ ] `full/units.json` 的 `expect` 与实跑断言数一致（cp1 19、cp3 17、r59 6、r75/r76 按实际）。
- [ ] `git diff` 复核：无无关改动；用户原有审计文档改动仍在（本轮在其上追加 §9）。
- [ ] `trellis-check`、`trellis-update-spec`（如需）、Phase 3.4 提交（按提交点 A–E 分组或合并，说明写明破坏的承诺与回滚方式）。

## 11. 回滚点

| 提交点 | 回滚方式 | 影响面 |
|---|---|---|
| A 孤儿函数 | `git revert` 该提交 | 纯删除，无行为变化 |
| B 仅测试函数 | revert | 单测/场景断言恢复 |
| C 能力桩/轮次 | revert | 清单 schema 与自检恢复；发行树未动 |
| D 回执复用 | revert | 回执写/读恢复为 completed-only 之前状态 |
| E 分支收敛 | revert | 复评/交接/审查门禁恢复死分支 |
| 文档/审计 | revert | 只影响文档一致性 |
