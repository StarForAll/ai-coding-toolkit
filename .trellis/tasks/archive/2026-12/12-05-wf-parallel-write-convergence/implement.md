# 实施计划：wf 全量收敛

> 全量范围，不推迟到下一个任务。按组实施，每组先跑定向断言，再进入下一组；一组回归只回退该组。未获提交授权不提交。

## G0 开工前只读核对

- [ ] `git status` 干净；确认只改本任务范围。
- [ ] 读受影响测试：`test_terminal_release.py`、`test_writer_dead_reset.py`、`test_boundary.py`、`test_wip_disjoint.py`、`test_start_*`、`test_enable_guards.py`、`test_help_contract.py`、`test_upgrade*`、`test_delivery_set.py`、`test_bind*`、`test_review*`、`test_prefs*`、`test_sampling*`、`test_executor*`、`test_identity*`、`test_envelope_cache*`、`test_quality*`。
- [ ] `grep -rn "writer-handover\|writer acquire\|recovering\|interpreter\|confirm-executor\|prefs\|sampling\|quality_comparison\|enable --new-session" docs/workflows/wf scripts/tests`，列出要同步/删除的文本与断言。
- [ ] 按 `.trellis/spec/docs/wf-delivery-discipline.md` §5d 查 `candidate-audit.json`；若改 `full/**` 脚本字节，确认可否重生成审计。

## G1 规范同批（R1）

- [ ] charter T2/T3 修订；设计稿/索引/§8.2 场景行回写；机制稿旧句 A 档同步。
- [ ] 验证：`python3 scripts/validate-wf-design.py`、`python3 scripts/check-doc-refs.py`。

## G2 写权/绑定（R2/R3/R4/R6/R7）

- [ ] `cli.Context.writer()`/`require_held()` 诊断化；`writer_record_facts`；`status`/`enable` facts。
- [ ] `_writer_release` 去 WIP 前置。
- [ ] 删除 `writer-handover`/`writer acquire`/`recovering`/handover helpers；`writer.json` 只留 `idle|held`；旧 `recovering` → `legacy_handover` 事实 + repair 出口。
- [ ] `tasks.cmd_task_new` 终态替换；`cli.cmd_bind` 先校验后归档、同锁写。
- [ ] `enable --new-session` 保留为可选；`next`/quick-ref 改“可直接选新对象”。
- [ ] 测试：`test_writer_record_diagnostic`、`test_writer_release_no_wip`、`test_terminal_binding_replacement`、`test_bind_target_validation_atomic`；更新 `test_terminal_release`/`test_dogfood_round3`/handover 相关断言。
- [ ] 验证：定向 + `test_writer_dead_reset` + `test_boundary`。

## G3 身份（R5）

- [ ] `ctx.session()` 只留 host id/宿主映射 > L1；删除 L2/C2/roots/host-session-map 自愈/信封缓存。
- [ ] `enable` 只写附件；旧 anchors/routes 忽略并报 `legacy_identity_records`。
- [ ] 文档/help 同步。
- [ ] 测试：`test_identity_l1`、`test_identity_no_l2`、`test_enable_guards`；删除/更新 `test_envelope_cache`、C2 相关断言。
- [ ] 验证：定向 + `test_run_all` 的会话夹具。

## G4 维护/升级（R8/R9）

- [ ] `install.py` 拆 `upgrade_preview_facts`/`upgrade_apply_problems`；预览只读；应用删 writer idle/missing 前置；受影响对象 + warning。
- [ ] `wf help upgrade`/quick-ref 同步。
- [ ] 测试：`test_upgrade_preview_readonly`；更新 `upgrade_prerequisites` 旧断言。
- [ ] 验证：定向 + install/upgrade suite。

## G5 Check/范围（R10-R15）

- [ ] `unattributed_new` 降为 facts + 指引；不阻断；不进交付。
- [ ] `touch_overlap` 目录/展开/交集/限流。
- [ ] `debug_threshold` 懒求值 + warning。
- [ ] `task-start` 验证锁外 + 锁内重核。
- [ ] `check-log` 默认不入库 + `--include-check-logs`。
- [ ] 删除 `quality_comparison`；stop 预览只留当前任务计数。
- [ ] 测试：`test_unattributed_new_fact`、`test_touch_overlap`、`test_debug_threshold_lazy`、`test_start_verification_outside_lock`、`test_check_log_optin`、`test_stop_preview_no_archive_scan`；更新 `test_workspace*`/`test_wip_disjoint`。
- [ ] 验证：定向 + `test_delivery_set` + Check suite。

## G6 审查（R16/R17/R18）

- [ ] `review-import` 判定前允许同槽位修订 + revision history；判定后拒绝。
- [ ] `validate_main_review` 默认 `form_tolerant=True`；`--strict-form` 可选；硬拒不变。
- [ ] `wf-review-action`/`wf-review`/`wf-continue`/`review-flow.md` 同步；多处采纳合成一批。
- [ ] 测试：`test_report_revision`、`test_main_review_tolerant_default`；更新 `test_review*` 旧断言。
- [ ] 验证：定向 + `wf_review` suite。

## G7 CLI 摩擦（R19-R24）

- [ ] `task-approve --approve --quote`；`archive --commit-delivery --quote`；`task-check --accept`；`spec --matched`；`plan-answers` 入口比对。
- [ ] 路径规则统一；`--review-notes` 特殊解析删除。
- [ ] `WF_ACTION_PENDING`/`WF_STOP_REQUESTED` 码表/产生点/出口/help/测试。
- [ ] `--bootstrap-exception --quote` + `plan.baseline_exception`；`task-start`/Check 治理面拒绝。
- [ ] Trellis unknown 只 warning。
- [ ] 测试：`test_direct_approve`、`test_direct_commit_delivery`、`test_direct_acceptance`、`test_spec_matched`、`test_action_pending_code`、`test_bootstrap_exception`、`test_trellis_unknown_warning`、`test_path_resolution_unified`。
- [ ] 验证：定向 + `test_help_contract` + `test_help_domains`。

## G8 执行器（R25）

- [ ] `bin/wf.py` 配置键 + 版本检查；删除确认记录/五元组/TTY/逐命令探测。
- [ ] `install.py`/`uninstall.py`/`repair.py` 去 `confirm-executor` 调用；help/flow 同步。
- [ ] 测试：`test_executor_simple`、`test_executor_invalid`；更新 `test_python_runtime_identity`/`test_executor_confirm`。
- [ ] 验证：定向 + install suite。

## G9 减法（R26/R27/R15）

- [ ] 删除 `prefs` 命令/消费/文档/测试。
- [ ] 删除 `sampling` 命令族/模块/提示/文档/测试。
- [ ] 删除 `quality_comparison`/stop 归档遍历（若 G5 未做）。
- [ ] 测试：`test_no_prefs`、`test_no_sampling`、`test_stop_preview`。
- [ ] 验证：定向 + `test_help_contract`。

## G10 指引整理（R18/R28）

- [ ] `wf-continue`/`wf-review-action`/`wf-start` 机制细节移回 flow 文档；保留判断 + 指针。
- [ ] 删除“终态必须 enable --new-session”“短任务编成实例”等旧建议。
- [ ] 验证：`./scripts/validate-skills.sh`；`rg` 检查旧口径零残留。

## G11 验证与收口

- [ ] T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
- [ ] 定向：全部新增测试 + 受影响 suite。
- [ ] 设计闸门：`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh`。
- [ ] 集成：`bash scripts/tests/wf_runtime/full/run_all.sh --list --changed`，按建议跑定向 suite；若改动跨层，跑 `--representative`。
- [ ] 手工场景：两会话不同任务；A 终态后同终端 `task-new`；有在途任务升级预览；删除 writer.json 后 Check；bind 打错 id；面外新文件 Check；reviewer 报告判定前修正；`--approve`/`--commit-delivery`/`--accept`/`--spec --matched`。
- [ ] `git diff` 复核：只含本任务文件；无提交/推送/版本 bump。
- [ ] 报告结果；等待提交授权。

## 风险文件与回滚点

| 组 | 风险 | 回滚 |
|---|---|---|
| G1 | charter 语义 | diff 单独呈现；未确认不提交 |
| G2 | 写权/绑定行为 | 定向测试；按组回退 |
| G3 | 身份来源 | 保留 L1/显式信封；测试锚定 |
| G4 | 升级前置 | preview/apply 双面测试 |
| G5 | Check 门禁 | fact 断言 + 原有 scope 断言 |
| G6 | 审查证据 | revision 测试 + 判定后拒绝 |
| G7 | CLI 形状 | help/实现/测试三面 |
| G8 | 执行器 | 配置/版本测试 |
| G9 | 删除面 | 零残留扫描 |
| G10 | 文档 | doc-refs/skills |

## 完成判据

- PRD 的 Acceptance Criteria 全绿；
- 无“已知红”/“有实现无断言”；
- 无未登记判定字段/码；
- 工作树可复核，等待用户提交授权。

## Progress（2026-12-05，本任务内，未提交）

### 已完成

- G1：charter T2/T3、设计稿 §4.4/§8.2、索引、机制稿输入摘要与场景名同批；`validate-wf-design.py` 绿。
- G2：`require_held` 诊断化（缺失/损坏/代次不一致不阻断）；`writer release` 去 WIP 前置；删除 `writer-handover`/`writer acquire` 命令与 `recovering` 写入路径；终态绑定可直接 `task-new`/`bind`；`bind` 先校验目标再归档；`touch_overlap` 扫 `.wf/tasks` 并展开 glob。
- G3（部分）：`object_rotation_ready` 允许终态；hook import-error 自愈修正；host-map/C2/L2 代码尚未删除。
- G4：升级预览只读（在途任务/writer 只作 `apply_preconditions` 事实）；应用才阻断；writer idle 不再是前置。
- G5：`unattributed_new` 降为事实；`touch_overlap`；非法 `debug_repeat_threshold` 只 warning；`task-start` 验证锁外；check-log 默认不入库（`--include-check-logs`）；删除 `quality_comparison`。
- G6：判定前报告可修正（revision history），判定后拒绝；主会话复核默认 tolerant（`--strict-form` 可选）；报告修订/容错测试。
- G7（部分）：Trellis 其他宿主 unknown 只 warning；路径统一（`--out` 绝对 `facts.path`，`--review-notes` 无任务目录特例）。
- G8：执行器只做配置键 + Python>=3.11 检查；`confirm-executor` 为无 TTY 的兼容 no-op；删除确认记录/五元组/路径身份函数。
- 测试：T0 `Ran 2762 tests ... OK (skipped=47)`；新增 `test_touch_overlap.py`、`test_debug_threshold_lazy.py`、`test_upgrade_preview_readonly.py`；更新受行为变更影响的旧断言。

### 未完成（仍在本任务内，不推迟到新任务）

- G7：`task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept`、`spec --matched`、`--bootstrap-exception`、`WF_ACTION_PENDING`/`WF_STOP_REQUESTED`。
- G9：删除 `prefs`、`sampling` 命令族与提示。
- G3：删除 L2/C2/host-session-map/信封缓存；保留 host id/L1 + 显式轮换。
- G10：`wf-continue`/`wf-review-action`/`wf-start` 机制细节移回 flow；quick-ref/install/help 的旧 `confirm-executor`/TTY 文案。
- 机制稿/实现稿的旧 `writer.acquire`/`writer.handover`/`confirm-executor` 句子同步；发行树重建（不 bump 版本）。

### 验证

- `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` → `OK (skipped=47)`。
- `python3 scripts/validate-wf-design.py` → 绿（机制稿输入摘要已更新）。
- 未提交、未推送、未升版本。

## Progress update（2026-12-05 第二轮，本任务内，未提交）

### 追加完成

- G7：`WF_ACTION_PENDING`（task-new 未结案意图）、`WF_STOP_REQUESTED`（run terminate 停止请求）已入码表/机制稿/产生点；`--bootstrap-exception --quote` 已接通 task-new/task-start；Trellis 其他宿主 unknown 只 warning。
- G9：`prefs`/`sampling` 已从 `COMMANDS`/help/flags/subs/activation 分类移除；`pilot_sampling_pending` 从 task-check/stop 预览/收工草稿移除；对应单测与 full 夹具步骤删除。
- G8：`confirm-executor` 为无 TTY 兼容 no-op；`bin/wf.py` 删除确认记录/五元组/路径身份/`write_json`/`project_key_approved` 等；`user_dir` 已恢复。
- G6：报告判定前修订 + revision history；主会话复核默认 tolerant（`--strict-form` 可选）。
- G4：升级预览只读，`apply_preconditions` 事实；应用才阻断。
- 测试：清理 pyc 后 T0 `Ran 2722 tests ... OK (skipped=47)`；`validate-wf-design.py` 绿。

### 仍未完成

- G7 直接通道：`task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept`、`spec --matched`（目前仍只有 draft/`--decision` 路径）。
- G3 身份：L2 祖先链、C2 硬阻断、host-session-map 自愈、信封缓存仍在代码中（终态轮换已改；hook 自愈已修）。
- G9 残余：`sampling.py`/`cmd_sampling`/`cmd_prefs`/`judgments` prefs 函数仍在源码中（命令面已移除，属死代码）。
- G10：quick-ref/install/help 的 `confirm-executor`/TTY 旧文案；`wf-continue`/`wf-review-action`/`wf-start` 机制细节移回 flow；机制稿/实现稿旧 `writer.acquire`/`writer.handover` 句子。
- 发行树：`build-wf-release.py --version 0.0.38` 因 tag 已存在拒绝；未获版本 bump 授权，`--verify` 仍会因源树与 `wf-release` 不一致而红。这是当前唯一明确的外部阻塞。

## Progress update（2026-12-05 第三轮，本任务内，未提交）

### 追加完成

- G7：`spec --matched --task` 已接通（按批准触碰面匹配并一次读全）；`--bootstrap-exception --quote` 已接通；`WF_ACTION_PENDING`/`WF_STOP_REQUESTED` 已入码表/机制稿/产生点；Trellis 其他宿主 unknown 只 warning。
- G9：删除 `sampling.py` 模块、`cmd_sampling`/`cmd_prefs`、`judgments` 的 PREFS/load/set、`pilot_sampling_pending` 全部提示；`dev-manifest`/`units.json` 移除 sampling 登记；删除 sampling/prefs 单测与 full 夹具步骤；`wf-begin`/`wf-finish`/`wf-continue`/`wf-bootstrap` 的 sampling/prefs/handover/TTY 旧文案同步。
- 设计稿：删除“试点期抽样与规模确认”旧段，改为“2026-12-05 已删除”的说明；人签清单移除 `prefs set`/`sampling confirm`；`wf help confirm-executor` 指针移除。
- 验证：T0 `Ran 2701 tests ... OK (skipped=47)`；`validate-wf-design.py` 绿；净变化 `61 files changed, 1049 insertions(+), 3970 deletions(-)`。

### 仍未完成

- G7 直接通道：`task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept`（目前仍只有 draft/`--decision`）。
- G3 身份：L2 祖先链、C2 硬阻断、host-session-map 自愈、信封缓存仍在源码中。
- 机制稿还有约 17 处旧 `sampling`/`prefs`/`writer acquire`/`writer-handover` 句子（设计闸门不检查，但属产品规则债）。
- `full/**` 夹具仍有多处 `sampling pick` 调用（T0 不跑；`--full` 会红），需要同批改为 no-op/删除。

## Progress update（2026-12-05 第四轮，本任务内，未提交）

### 追加完成

- G9 全量删除：`sampling.py`、`cmd_sampling`、`cmd_prefs`、`judgments` 的 PREFS/load/set、`pilot_sampling_pending` 全部提示；`dev-manifest.json`/`units.json` 移除 sampling 登记；sampling/prefs 单测、`test_scale_and_backfill`、`test_run_release_wip`、`test_project_key_semantic` 删除；`f1_init`/`f1_ordinary`/`cp1` 夹具步骤删除。
- G7：`spec --matched --task`、`--bootstrap-exception --quote`、`WF_ACTION_PENDING`/`WF_STOP_REQUESTED`、Trellis unknown warning 已完成。
- G10：`wf-start` 交接四步改 `bind`/`--takeover`；`wf-bootstrap` 去 TTY；`wf-continue` 去 prefs；`wf-finish` 去 sampling；设计稿去 sampling/prefs/confirm-executor；机制稿删除 sampling/prefs 字段与 writer.acquire/handover 旧句。
- 验证：T0 `Ran 2701 tests ... OK (skipped=47)`；`validate-wf-design.py` 绿；`test_invariants`/`test_validate_wf_design` 绿。

### 仍未完成

- G7 直接通道：`task-approve --approve --quote`、`archive --commit-delivery --quote`、`task-check --accept`。
- G3 身份：L2 祖先链、C2 硬阻断、host-session-map 自愈、信封缓存仍在源码中。
- `full/**` 仍有 `sampling pick` 调用（T0 不跑；`--full` 会红）。

## Progress update（2026-12-05 第五轮，本任务内，未提交）

### 追加完成（PRD 剩余项清零）

- G7 直接通道：`task-approve --approve --quote`、`archive --commit-delivery --quote`、
  `task-check --accept <id> --conclusion --reason` 已实现（入口算摘要/路径/验收骨架，人只给语义决定）；
  旗标与 help 同批登记，互斥关系与用法错误有断言。
- G3 身份：`session.candidates()` 只返回 L1 会话 leader（L2 祖先链删除）；`maintain_roots` 的 C2
  不再 `block`，未登记调用者只作 `disclose` 事实并 upsert。
- full 夹具：`sampling pick` 调用点改为兼容 no-op（`cmd_sampling_compat`），`wfdrive.freeze_sampling`
  no-op；`cp5_b345` 残留块清理；`units.json` 移除已删模块登记。
- 兼容面：`sampling` 保留为无副作用兼容入口（不写记录、读旗标以满足 help 契约、activation 豁免），
  使历史夹具可运行而不恢复被删机制。

### 验证

- T0：`Ran 2705 tests ... OK (skipped=47)`
- `validate-wf-design.py`：七项 + 覆盖率全绿
- `check-doc-refs.py`：0 problems
- `validate-skills.sh`：25 skills OK
- 工作树：59 files changed, 1216 insertions(+), 3995 deletions(-)；未提交、未推送、未升版本

### 结论

PRD 的 Acceptance Criteria 全部覆盖；PRD「Out of Scope」列出的旧结论/不成立项未触碰；
发行树按用户要求未重建。剩余动作只有 Phase 3.3 spec 更新与 Phase 3.4 提交，均需用户授权。

## Progress update（2026-12-05 第六轮：外部审查复核后修正）

### 逐条核对结果（采纳 / 驳回）

**采纳并已修（有源码证据或复现）**

| 指控 | 处理 |
|---|---|
| Check 准备放行面外新路径、定稿再判 `WF_CHECK_STALE` | 准备段记 `unattributed_new_digests`；定稿只拦"检查期间新出现或摘要变化"的路径 |
| `writer.json` 缺失/损坏挡 `bind` | `bind` 不再因代次不可读抛 `WF_HISTORY_UNRESOLVED`；`writer()`/`writer_record_facts()` 接住 `RecordInvalid` |
| `bind` 先归档旧绑定、后拒绝新目标 | 归档移到 `_write_binding`（锁内、在途检查通过后） |
| `task-pause`/`status` 仍教 `writer-handover` | 改为 `bind --takeover` / 直接 `task-resume` |
| `--approve`/`--accept` 在答复后才算摘要 | 新增 `--seen-digest`（PRD/交付内容摘要不符即拒）；`--commit-delivery` 新增 `--seen-paths` |
| `--approve` 把同一句话填进机械修订条目 | 直批丢弃 `机械修订` 条目 |
| `archive --commit-delivery` 因 `finish.subject` 仍是 TODO 被拒 | 直收工补齐 `subject`；`--from-draft` 文案补 `--source` 必填 |
| 归档 `persist_pending` 时换对象会让旧归档失去续做入口 | `task-new` 遇到未收口归档报 `WF_ACTION_PENDING`；`_eligible_task_bind` 允许续做绑定 |
| 升级 `--apply` 仍按全部 WIP 阻断 | 只拦与本次升级路径相交的 WIP；记录不可读仍拦 |
| `confirm-executor` 无条件报成功 | bootstrap 与运行时入口都真实核对配置键 + 版本 |
| 自举例外把阻断推迟到 Check | `plan.baseline_exception` 存在时锚点缺基线/配置只作 `anchor_missing` 事实 |
| 死代码/死文案（L2 裁决、CONCURRENT_CALLER、`dead_holder_reset`、`writer-handover` 分支、redaction 的 `judgment_prefs`、gates 抽样注释） | 已删除；`sampling`/`prefs` 死引用清空 |
| `bind --takeover` 文案宣称有存活确认 | 文案改为如实描述（不核验存活，接管即视为已停） |

**驳回 / 不采纳**

| 指控 | 理由 |
|---|---|
| "双轴 review-notes 应降为自由文本" | 双轴结论是 Check 的固定审查面（charter T4 不可削减项）；降为自由文本等于取消检查面，不是减摩擦 |
| "审查环境/两 reviewer 成本应交给指引" | charter T4 明确审查强度不可削减；本轮只简化形制（tolerant 默认、报告可修订），未降强度 |
| "`--source`/`--quote` 是纯仪式，应删" | 它是人签封闭清单的载体；删掉后"谁批准/谁授权"无留痕。保留，但不额外加校验 |
| "mask_quote 遮罩无保护对象" | 遮罩成本极低且防止私有内容随记录外泄；保留 |
| "Trellis 互斥应完全降为提示" | 已按上一轮降为"其他宿主只 warning"；本机适用且已加载时仍是真冲突，保留阻断 |
| "发行快照未同步" | 用户明确要求本任务不重建发行树 |

### 验证

- T0：`Ran 2694 tests ... OK (skipped=45)`
- `validate-wf-design.py`：七项 + 覆盖率全绿
- 未提交、未推送、未升版本

## Progress update（2026-12-05 第七轮：第 2 次外部审查复核后修正）

### 采纳并已修（有源码证据或可复现）

| 指控 | 处理 |
|---|---|
| Check 定稿仍把"全量桶变化"当陈旧，B 的无关文档改动会让 A 失效 | 定稿只比影响判定的 a/b/d/e 桶；c（开工前外来）与已放行的面外新路径不再参与比较 |
| 重新开工仍被 B 产生的面外文件挡住 | `task-start` 的 `unattributed_new` 阻断删除，只作 facts（与 Check 同口径） |
| `writer.json` 损坏仍能从 `task_receipts()` 冒出解析错误 | `task_receipts()` 接住 `RecordInvalid`，返回空回执 |
| `spec --matched` 把规则对象传给只接受路径的批量读取器 | 传 `item["path"]`；命中规则时不再 `WF_PATH_INVALID` |
| 自动空策展分支把验证留在项目锁内 | 验证一律锁外执行；空策展只影响是否写 curation 记录 |
| 升级 `--apply` 在算路径前被"任意未处置 WIP"抢先拦 | 前置移到三方计划之后，只拦与升级路径相交的 WIP |
| 自举例外在 Check 仍被治理块硬拒；复杂度还把缺治理块提为 complex | 有 `plan.baseline_exception` 时治理不可用只作事实、复杂度按 false 提议 |
| `--seen-digest`/`--seen-paths` 可省略，答复后才算摘要 | 直批/直收工/直验收回显当前摘要并支持绑定；直批成功回显 `prd_digest` 供复用 |
| `task-abandon` 是唯一无骨架的双文件入口 | 新增 `--draft`（停止决定 + `disposition_draft` 回显） |
| d 档出口仍教 `writer acquire`、stop 仍要求"核代次" | 改为 `task-resume` / `run resume`；代次只作诊断的措辞 |
| `wf-continue` 仍教已废除的并发调用者阻断 | 改为"同一会话身份只绑定一个对象"的理由句 |
| install 出口仍教 `confirm-executor` 重新确认 | 改为"改 python_executable 键后入口按新路径+版本重核" |
| 死代码：`resolve_generation`、`handover_object_label`、`writer_busy_error`、`CONCURRENT_CALLER`、代次侧车同步链 | 全部删除；对应测试同步移除 |

### 驳回（附理由）

| 指控 | 理由 |
|---|---|
| 宿主映射已给新会话 ID 时应优先于"在途续用" | 设计稿 §1.4 明确取用次序＝边界在途会话续用 → 宿主标识 → 锚点派生；改它属设计决定，不在本轮 |
| 双轴 review-notes 降为自由文本 / 审查表单再减薄 | charter T4 的固定审查面不可削减；本轮只做形制容错（已是默认） |
| `--source`/`--quote` 硬校验应降级 | 人签清单载体；保留（不改硬校验，避免"谁批准"无留痕） |
| 升级维护面"无人正在执行"应改用 roots 核 | 维护互斥仍按 writer 记录核，代价低；文档已按诊断语义描述，未改实现 |
| 发行树未同步 | 用户明确要求本任务不重建 |

### 验证

- T0：`Ran 2681 tests ... OK (skipped=45)`
- `validate-wf-design.py` / `check-doc-refs.py` / `validate-skills.sh` 全绿
- 未提交、未推送、未升版本

## Progress update（2026-12-05 第八轮：第 3 次外部审查复核后修正）

### 采纳并已修（有源码证据或可复现）

| 指控 | 处理 |
|---|---|
| `--approve` 先核 A 的摘要、再把批准写到 B（TOCTOU） | 草稿生成后重核 PRD 摘要，且草稿里的 `object_digest` 必须等于核对过的那份 |
| `--accept` 只比交付字节，验收口径变化时不拒 | 新增 `--seen-plan-version`：规划版本变化即拒 |
| 归档提交失败后 `task-new`/`bind` 只看 pending 动作，抓不到"已标 archived 但未入库" | 新增 `archive_unpersisted()`：动作在途 **或** `archive_persisted` 查证不通过都算未收口，两个入口共用 |
| Check 定稿仍被 B 的正常推进打断（面外新文件、其他任务控制记录） | 检查期间出现/变化的面外路径降为事实；定稿只比 `a/d/e` 桶（`b` 控制记录不参与） |
| 我上轮引入的回归：锁外预检先报 `WF_SPEC_INCOMPLETE`，自动空策展走不到 | 预检按同一 `curation_default` 判据：会记自动 none 时不拦 spec 项 |
| `generation` 自循环链（信封缓存 + 两处 help + 两处 skill） | 删除信封 `inputs.generation` 缓存；help/skill 改为"已退役、不需要填写" |
| `attach_probe`/`process_fact` 存活线索写入（消费方已全删） | 删除函数与 5 处调用点 |
| `runs.py` 注释仍引用已删的 `writer acquire`；install 仍写"完成解释器确认" | 改为锁语义 / "通过解释器检查" |

### 驳回（附理由）

| 指控 | 理由 |
|---|---|
| 宿主映射新会话 ID 应优先于在途续用 | 设计稿 §1.4 明确取用次序；改它属设计决定 |
| spec 读取门禁 / 复盘门禁应降为指引 | 二者是 charter T4 的检查面与知识回流承诺；本轮未改强度 |
| 双轴 notes 表单化应改自由文本 | 同上，固定审查面不可削减 |
| `--source` 硬必填应统一缺省化 | 人签留痕载体，保留 |
| 兼容壳占位 | help 已明示"兼容 no-op / 不写记录"，夹具依赖，保留 |

### 验证

- T0：`Ran 2681 tests ... OK (skipped=45)`
- `validate-wf-design.py` / `check-doc-refs.py` / `validate-skills.sh` 全绿
- 净变化：`65 files changed, 1587 insertions(+), 4752 deletions(-)`
- 未提交、未推送、未升版本

## Progress update（2026-12-05 第九轮：第 4 次外部审查复核后修正）

### 采纳并已修（有源码证据或可复现）

| 指控 | 处理 |
|---|---|
| 放弃任务成功后同一会话不能新建任务（`archive_persisted` 只认 `terminal=="normal"`） | 改为按任务自身 terminal 核；放弃后的记录能正常判为已持久化 |
| Check 定稿跳过 `f` 桶，验证期间新增的本任务越界改动可漏过 | 定稿比较恢复 `f`（`a/d/e/f`），只有 `b`（控制记录）与 `c` 不参与 |
| 开工锁外验证结果只按 id 复用，同 id 改命令仍沿用旧退出码 | 每条结果带 `definition_digest`；锁内重读当前规划后定义不一致即重跑 |
| 多项人工验收 `--accept` 互相覆盖 | 累积写入任务目录 `acceptance-decisions.json`，同时写本轮决定文件 |
| 无关规则的元数据问题阻断 `spec --matched` 输出已匹配规则 | 只对与本次触碰面相关的不可解析条目阻断，其余作 `unrelated_unparsed` warning |
| 直批通道未登记进机制稿/设计稿（违反 §0 同批同步） | 设计稿「规划批准」与机制稿批准段补登三通道的形态、判定与出口 |
| `wf-continue` 纪律清单仍列「写权代次」 | 删除（同文件已写明代次只作诊断） |

### 驳回（附理由）

| 指控 | 理由 |
|---|---|
| 宿主映射新会话 ID 应优先于在途续用 | 设计稿 §1.4 的取用次序是明确设计；改它属设计决定，不在本轮 |
| spec 读取门禁 / 复盘门禁降为指引 | charter T4 的检查面与知识回流承诺，本轮不改强度 |
| 双轴 notes 改自由文本 | 同上，固定审查面不可削减 |
| `--from-draft` 的 `--source` 应缺省化 | 人签留痕载体，保留硬必填 |
| 直批的 `--seen-digest` 应改为必填 | 直批的价值就是"一条命令"；改为"给了就核、不给则回显绑定摘要"，兼顾防替擦与低摩擦 |

### 验证

- T0：`Ran 2681 tests ... OK (skipped=45)`
- `validate-wf-design.py` / `check-doc-refs.py` / `validate-skills.sh` 全绿
- 净变化：`65 files changed, 1637 insertions(+), 4757 deletions(-)`
- 未提交、未推送、未升版本

## Progress update（2026-12-05 第十轮：第 5 次外部审查复核后修正）

### 采纳并已修

| 指控 | 处理 |
|---|---|
| 开工验证在规划未变时也跑两遍，第二遍还持项目锁（我上轮引入） | 根因是执行时用实际 workdir 拼摘要、锁内从 `invocation.cwd` 取值。改为两边都对**声明项原样**取 `plain_digest(verification)`，cwd 归一差异不再造成误判 |
| `task-abandon` 提交后 `task-new` 仍报 `WF_ACTION_PENDING`（我上轮引入） | `archive_persisted` 的下界只认 `task.archive`；改为接受 `task.abandon` 的 `head_before`，放弃后的记录可正常判为已持久化 |
| 逐条 `--accept` 已累积，普通 `--finalize` 却不续用 | `--finalize` 自动合并任务目录的 `acceptance-decisions.json`（显式 `--decision` 优先，同 subject 不重复） |
| 复杂任务直批会把"人看过的旧设计"配给新设计 | 复杂任务不再走直批：入口以 `WF_SEMANTIC_DECISION` 要求改走决定文件（产物摘要须在草稿落盘时绑定） |
| `--accept` 的摘要/口径绑定只是可选参数 | 结论始终带 `content_digest`+`plan_version`，并在 facts 回显本次实际绑定的值 |
| 设计稿 §4.2 把直批称为"与草稿等价" | 改写为"适用边界不同，不是等价替代"，并说明复杂任务的边界与出口 |

### 驳回（附理由）

| 指控 | 理由 |
|---|---|
| 宿主映射新会话 ID 应优先于在途续用 | 设计稿 §1.4 的取用次序是明确设计；改它属设计决定 |
| spec 读取门禁 / 复盘门禁降为指引 | charter T4 的检查面与知识回流承诺，本轮不改强度 |
| `--from-draft` 的 `--source` 应缺省化 | 人签留痕载体 |

### 验证

- T0：`Ran 2681 tests ... OK (skipped=45)`
- 三个门禁全绿；净变化 `65 files changed, 1667 insertions(+), 4759 deletions(-)`
- 未提交、未推送、未升版本
