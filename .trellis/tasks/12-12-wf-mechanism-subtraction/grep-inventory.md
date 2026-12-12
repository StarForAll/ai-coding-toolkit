# 删除面清单（implement.md §0 / 交付纪律 §30「删码前全域 grep」）

> 口径：`\b名称\b` 同时搜 `docs/workflows/wf`（模块源码+技能+流程）与 `scripts`（含 `scripts/tests`、authoring 工具），
> 再看发行树是否另有消费者（发行树由 `build-wf-release.py` 重建，不手改）。
> 三档归类：**产品消费者** / **仅测试** / **文档**。

## 批 2a：`debug_declarations` 人工计数链（R3）

| 位置 | 现状 | 归类 | 处置 |
|---|---|---|---|
| `tasks.py::_apply_debug_inputs` | 两处调用（`cmd_task_check` 准备段/定稿段） | 产品 | 删除函数与两处调用 |
| `tasks.py::_structured_debug_declaration` | 仅被 `_apply_debug_inputs` 调用 | 产品（内部） | 删除 |
| `tasks.py::_debug_idempotency_key` | 仅被 `_apply_debug_inputs` 调用 | 产品（内部） | 删除 |
| `tasks.py::_evidence_exists` | 仅被 `_apply_debug_inputs` 调用 | 产品（内部） | 删除 |
| `tasks.py:236` 记录初始化 `debug_declarations: []` | 无读者（写者同批删） | 产品 | 删除写入；旧记录字段保留不读 |
| `tasks.py::retrospective_evidence_problems` + `_evidence_ref_problem` + `_check_entry_evidence_problem` + `_ref_is_path_like` + `_looks_like_commit` + `SYMBOLIC_EVIDENCE_REFS` | `gates.py:741`（`task.retrospective-done` 门禁）是唯一消费者；它只核 `debug-ruling-*` 旧条目，而该 subject 当前无生产者 | 产品（死分支） | 整组删除（= design §14 第 18 项，随声明链同批，避免留下"读已不写的字段"） |
| `tasks.py` 通用批准路径的 `debug-declaration:` 守卫 | 拒绝该 subject 进 `human_decisions` | 产品 | 删除（机制不存在，守卫失去判据） |
| `gates.py::merged_failures` 的 `counted`/`deduped` | 产品 | 产品 | 只留 `_failed_checks_for` + `verification_runs` |
| `gates.py::debug_pending` 的声明来源 | 产品 | 产品 | 只从 `check_history` + `verification_runs` 收集 |
| `cli.py` 的 `task-check --decision` 帮助（两处声明说明、示例键） | 文档（运行时文案） | 文档 | 改成退役说明 |
| `skills/wf-diagnosing-bugs/SKILL.md` 的 `dedupe_refs` 正/反例 | 文档 | 文档 | 改成"失败由 Check 记录与 `--run-verification` 自动计数" |
| `payload/workflows/task-flow.md` 的 `debug_repeat` 文案 | 文档 | 文档 | 补"计数只来自 Check 记录与失败运行" |
| 机制稿 §0.1/§1.3/§3.5/§12.2/§13.2、实现稿 3 处 | 文档 | 文档 | 同批改口径 + §13.2 记退役 |
| `scripts/tests/wf_runtime/test_debug_declaration_idempotent.py` | 仅测试（整文件测已删机制） | 测试 | 删除文件 |
| `test_combined_replan.py::StructuredDebugDeclarationTest` | 仅测试 | 测试 | 改写为 `DebugDeclarationRetiredTest` |
| `test_debug_threshold_lazy.py::test_debug_ruling_is_ignored` | 仅测试 | 测试 | 改写为"只按记录计数" |
| `test_check_prepared_retention.py` 的 `_apply_debug_inputs` patch | 仅测试 | 测试 | 删除该 patch |
| `full/r80_tests.py` D04、`full/r85_tests.py` R50-10、`full/r86_tests.py` D-11/D-12、`full/p5_v5.py` 形态二 | 仅测试 | 测试 | 改写为退役断言（入口不存在/声明不入账/计数只按记录） |

**保留**（不得连带删）：`debug_repeat` 事实与阈值、`debug_pending_tolerant` 的 `unavailable` 降级、
`execution.verification_runs`、`--run-verification`、`task-retrospect` 可选复盘、`debug-ruling` 的历史登记（§30：码值只增不改义）。

## 批 2b：材料身份（R4）

| 位置 | 现状 | 归类 | 处置 |
|---|---|---|---|
| `review.py` 常量/函数：`MATERIALS_PROTOCOL`/`MANIFEST_NAME`/`MATERIAL_FILES`/`load_materials_manifest`/`verify_materials_manifest`/`materials_identity`/`materials_identity_state`/`round_is_history`/`round_materials_basis`/`round_materials_identity`/`write_materials_manifest` | 产品（内部） | 产品 | 整组删除 |
| `review.py::_publish_materials` | 依赖 manifest 身份归并并发竞态 | 产品 | 保留 staging 原子发布；改为"直接替换"（材料是派生数据，无身份可归并） |
| `review.py::report_skeleton` 的 `materials_identity` 参数与 `payload["materials"]` | 产品 | 产品 | 删除参数与预填 |
| `review.py::report_input_problems` 的 `materials_identity`/`materials_required`/`materials_restored` 与 `materials` 校验块、返回的 `materials_drift` | 产品 | 产品 | 删除；旧报告带该字段按忽略 |
| `review.py::_materials_drift_facts` | 仅 import/decide 使用 | 产品（内部） | 删除 |
| `review.py` import：`entry_record["materials"]` 三种登记分支 | 产品 | 产品 | 删除；`--restore` 只记 `restored: true` |
| `review.py::status_of_round` 的 `stale_cause=materials` / `restored-historical` 分支、`facts.materials` | 产品（输出契约） | 产品 | 删除（保留 report/anchor 两种 stale_cause） |
| `review.py` decide：`current_materials`/`round_materials_basis`/drift 分支、结果里的 `materials` 与 `facts.materials_drift`/`materials_state` | 产品 | 产品 | 删除 |
| `review.py::context`：五态分支（fixed/legacy/legacy_adopted/drift/unmaterialized）、`materials_check`、`materials_rebuilt` | 产品 | 产品 | 改为"每次按当前 Check 重出"（staging + publish） |
| `cli.py::cmd_review_status` 的 `_materials_identity`/`_basis`/`material_stale`/`restored_only`/`mixed`/`materials_state` 与其 6 个分支 | 产品 | 产品 | 删除；保留 pending_import/waiting/已判定/旧轮分支 |
| `cli.py::cmd_lint` 的"见 materials.identity 就要求 --task" | 产品 | 产品 | 删除（`--task` 仍用于 read-scope 核对） |
| `cli.py` help：`review-context` inputs 的 `materials.identity`、`review-import --restore` 措辞、`review-decide` 的材料身份句 | 运行时文案 | 文档 | 改成退役说明 |
| `tasks.py::check_next_hint` 的 `_materials_*` 计算与 drift/mixed 分支 | 产品 | 产品 | 删除；保留"在途轮继续/槽位未到"提示 |
| 文档：`review-flow.md`（drift 段）、`wf-review` 第 6 步、`wf-review-action` 材料身份条、机制稿 §9.1 报告字段行/§9.2 轮次材料固定/§9.2 imported 形状 | 文档 | 文档 | 同批改口径 |
| 机检：`validate-wf-docs.py` RETIRED_RELEASE_PHRASES、`validate-wf-design.py` RETIRED_MECHANISM_TERMS | 机检 | 机检 | 增 `materials-manifest`/`materials.identity`/`materials_identity_state` |
| 测试：`test_review_material_fixed.py`（整文件）、`test_decide_all_blocking.py`（7 例）、`test_review_status_next.py`（9 例）、`test_report_boundary.py`、`test_check_next_route.py`（2 例）、`test_review_minimal.py`、`test_cli_exit_accuracy.py` | 仅测试 | 测试 | 身份用例删除；保留授权范围/请求路径/旧轮拦截/已判定出口等仍在的契约，新增"材料重出不影响判定""材料在不在不改变下一步""旧身份字段可导入"正例 |

**保留**（不得连带删）：`materials/` 目录与五类材料文件、`materials/check-logs/` 的日志身份核对（`expected_logs`）、`status.json.problems`、`read-scope` 校验、锚点作为唯一新鲜度门禁、`review-import --restore`（报告摘要恢复，与材料无关）、staging 原子发布。

## 待办边界（与 PRD 的口径差异，已按 design 执行）

- PRD R4 写"`review-import` 无 `--restore`"，但 `design.md` §5 明确**保留** `--restore`
  （它同时承担"遗留记录缺登记摘要时重导报告"的恢复职责，与材料身份无关），§15 的保留清单亦列它。
  按 design 执行：删 `materials_restored` 耦合参数与 `restored` 的材料身份语义，**不删旗标**。

## 批 6：R12 旧读取面清理（26 项，design.md §14）

| # | 位置 | 处置 | 验证 |
|---|---|---|---|
| 1 | `session.py` 绑定文件读取 | 删除；`load_binding` 只把 `task:`/`run:` 合成为指针 | `test_explicit_object::test_binding_file_is_no_longer_read` |
| 2 | `session.py` 旧 key 名 + `binding_owners` | 删除；`tasks.touch_overlap` 不再投影 owners/owner_identities | 同上 + `test_ready_runs` |
| 3 | `cli.Context.auto_session` | 删除 | `test_help_contract`（无死本地） |
| 4 | `cli.Context.activation`/`require_activation` | 删除 | `test_help_domains`/`test_task_default` 夹具同步 |
| 5 | activation 豁免注释 | 删除（口径已漂移） | — |
| 6 | writer `handover`/`recovering` → `legacy_handover` | 删除投影与状态分支、`handover_next_text` | `test_bootstrap_gate_and_status_next`（相关用例删除） |
| 7 | `session-bindings/history/*` rebound 投影 | 删除 | `test_bootstrap_gate_and_status_next` |
| 8 | `task.isolated` → `legacy_isolated` | 删除 facts 键 | `status` 相关用例 |
| 9 | `_can_default_task` | 删除函数与测试两行 | `test_explicit_object` |
| 10 | `slots` 读点（`declared_slots` 等） | 退化为空：`declared_slots`/`missing_declared_slots` 返回空、`slot_shortfall` 返回 None；`slots_not_arrived` 消失；`stale_round_drafts` 改按暂存报告列 | `test_slot_identity`（重写）、`test_staging_lookup`、`test_report_claim`、`test_review_status`、`test_repair_scope`、`test_launch_blocked_facts` |
| 11 | 旧报告路径 `review/review-round-N/<agent>.md` | 删除回退，只认 `review/round-N/review-<agent>.md` | `test_report_boundary` |
| 12 | 正文 `reviewer-id` 一致性 | 删除核对（身份只看文件名） | `test_report_boundary` |
| 13 | 正文 `source-cli` | 删除读取、proposer 回退与"未声明 CLI"拒绝 | `test_report_variants`（删该 variant） |
| 14 | `submitted_scope.diff` 布尔/字符串旧形状 | 收紧：非对象即 `WF_REVIEW_INVALID` | `test_launch_mechanized`（两例改为拒绝） |
| 15 | curation 缺 `substantive_digest` 回退 | 删除；缺键按整文件 digest 比较 | `test_spec_matched_curation` |
| 16 | `execution.step.verifications` 旧落点 | 删除；只认 `execution.verifications` | 开工验证相关用例 |
| 17 | `task.action` 上的创建类遗留动作 | 保留拒绝，改为通用"未知遗留动作"（`LEGACY_CREATION_KINDS`） | `test_resume_*`/`task-start` 相关 |
| 18 | `debug-ruling-*` 证据可核性 | 已在批 2a 随声明链删除 | — |
| 19 | 步骤结果缺 `decision_source` | 已 fail-closed，只改措辞 | — |
| 20/24 | 缺 `stored_in` 的验证声明 | 收紧：`check_step_contract` 直接拒绝，删 `legacy_verifications` | `test_step_contract`（改写一例） |
| 21/22 | `.wf/preparations/` 声明 | 从 `scope._is_control_record`、`project_data.json`、`bin/repair.py` 删除；旧目录按外来路径报告 | 校验器 + `test_asset_boundaries` |
| 23 | 无轮次台账的旧 `reviews` | 收紧：缺 `last_round` 按记录不可解析拒绝 | `test_repair_scope`/`test_review5_mechanisms` 夹具补 `last_round` |
| 25 | 缺 `verification_digest` 的验证运行 | 已是 fail-closed，只改注释措辞 | `test_check_*` |
| 26 | `spec.py` 旧解除形状 | 保留显式拒绝，只更新措辞 | — |

**保留**（不得连带删）：`task:`/`run:` 合成指针、`slot_assignment` 的"槽位=身份"退化路径、`launch` 对 `--reviewers` 的"接受但忽略"、`legacy_unverifiable` 单列、`review-import --restore`。
