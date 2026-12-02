# wf 控制流第三轮 dogfood 问题审查与修正

## Goal

用 2026-11-08 的真实 dogfood 会话与当前 `wf` 0.0.32 源码，对两份外部分析报告做质疑性复核；只修**能由明确输入稳定计算、且有明确消费点**的机制缺口，以及会误导 AI 的文档失准；不新增层级、不新增入口、不改已由人裁定的流程边界。

## Background

- 当前基线：`96ea1b0a`（wf 0.0.32）。源树 `docs/workflows/wf/` 干净。
- 外部报告 a/b 基于同一基线；dogfood 会话是 2026-11-08 的旧版本实践，只作「用户实际断点」证据，不把旧版本行为直接当现版本缺陷。
- `/tmp` 中的导出 md、`/tmp/wf-find-*.md` 与 zcode 日志已不存在；本任务从 Codex rollout jsonl 提取会话文本，作为 dogfood 证据。
- 复核明细与逐项判定见 `research/evidence.md`。

## Confirmed Facts

### 机制缺口（当前代码与设计/声明不一致）

- **F1 必需产物未被消费**：`runs._step_outputs` 已记录 `exists`（`runs.py:2026`），但 `advance` 在任务正常归档后直接记 `satisfied`（`runs.py:2494`），`run finish` 只核 `kind=satisfied`（`runs.py:3260`）。`outputs[].required` 没有消费者，末步或无人引用的必需产物可漏到正常终态。
- **F2 外部证据取旧通过**：`check._ai_external_problem` 倒序扫描运行（`check.py:1067`、`:1101`）；遇到较新失败只记 reason 后继续，仍可命中更早的通过。可选且未被验收引用的验证不会在正式 Check 重跑，矛盾不会被发现。
- **F3 动作略过与版本绑定分叉**：定义静态校验只核步骤级 `required=false ⇔ skip`，不核动作；Check 只拦 `required and not skip` 的 waived（`check.py:2236`），`required=false` 无 skip 的 waived 被接受并移除动作级人判点。`execution.actions[].result` 不保存 `plan_version`；replan 后旧 done/waived 继续生效。
- **F4 批准与 Check 验证身份两套判据**：批准侧 `tasks.step_verification_problems` 比对 `existing_project` 的 `invocation`/`consume_at`/`required`（`tasks.py:2562`）；Check 侧只核文件存在、声明块、同名 id、`consume_at`，不核 invocation/required，来源文件改了命令时 Check 仍按旧命令执行。
- **F5 收工投影缺口**：`_archive_draft` 只列 `pending_delivery_paths`（`tasks.py:6152`），不投影 `preexisting_in_scope`；`deferred_suggestions` 只在 `review.py:1501` 记录，归档草稿/wf-finish 没有消费点。

### 文档失准

- **F6 路由 skill 边界自我放宽**：设计稿 §1.1 `:44` 允许路由表「明显长于判断句」；`wf-continue` 首行 >400 字符，复述 `states.json.next_by_position` 已算出的状态→命令映射，形成第二套弱状态机。
- **F7 压缩重读不可判定**：`task-flow.md` 写「若你不能确认……就按未读处理」，没有可执行收敛动作，违反 §1.1 护栏②。
- **F8 人签清单漏项**：§4.4 要求人确认写权交接的接收会话/对象/范围；§1.1 封闭清单未列。
- **F9 机制稿单 reviewer 复用口径漂移**：机制稿写「接受按任务持续有效」；设计稿与 `review.reusable_single_acceptance` 要求同任务、同提交范围、同 `plan_version`。

### 报告中被否定/不采纳的项

- 主会话五轴覆盖并集：`review.merged_coverage` 已计算并回显；AI 填的 `reliance`/`sources` 是语义采信，不是机器可代算的集合。
- `expand` 内容摘要绑定：`expand` 是「先授权后改」，确认时内容尚未改/尚未存在；绑摘要会让确认在正常编辑后必然失效。
- 正式 Check 复用 `--run-verification` 的运行：输入面不在锚点内，2026-12-02 已裁定不复用。
- compaction epoch：需要宿主通知，违反「不依赖 hook」；改为文档收敛动作。
- 审查材料加入红运行日志：改变外发面与证据语义，单独裁决，不在本轮。
- 小修复补验证必须重批：补测试文件属 AI 自决；只有新增/改正式验证项才回 Plan。

## Requirements

### R1 必需产物消费（P0）

- `runs._step_outputs` 记录输出声明的 `required`（缺省 true）。
- `run advance` 在任务正常归档、准备记 `satisfied` 前，核该步骤全部 `required` 输出：路径可解析、当前磁盘存在。
- `run finish` 对已记 `satisfied` 的步骤重核同一事实，缺失不得正常结束。
- 失败输出：`WF_DEPENDENCY_UNMET`（advance）/ `WF_SEMANTIC_DECISION`（finish），facts 列步骤、输出 id、路径、缺失原因；出口是补齐产物（新建维护任务/回到上游）或 `run terminate`。AI 仍判断产物是否满足业务用途；机制只核「声明的必需产物是否存在」。

### R2 外部证据新失败覆盖旧通过（P0）

- 对每个 `v:<id>`，只考虑同时满足以下条件的运行：状态记录在案、验证定义摘要匹配当前批准项、`content_digest` 匹配当前交付、运行时间不早于提交、运行前 HEAD 包含该提交。
- 取这些运行中**最新**的一条；最新为 fail/not_run 时，旧 pass 不再作为「已核对无影响」的证据，给出重跑或交人的出口。
- 人签来源保持直接生效；AI 来源仍须 `diff_digest` + 可解析 `v:` 证据。

### R3 动作略过与规划版本绑定（P0）

- 定义静态校验：动作 `required=false` 必须有 `skip` 对象；`required=true` 不得带 `skip`；`skip.condition` 非空、`skip.decision_point` 命中该动作声明的人判点、`downstream` 形状与步骤级同判据。
- Check：`waived` 一律要求动作有 `skip` 声明（不再只看 `required`）；无 skip 的 waived 记 `waived_requires_skip_declaration`，不结案、不移除其人判点。
- `execution.actions[]` 增加 `result_plan_version`（只增字段）；动作结果落盘时写入当时通过版本核验的 `plan_version`。
- Check 消费历史动作结果时，任务已有规划面且 `result_plan_version` 与当前归一化版本不一致，按 pending 处理，给「用当前版本重下决定」出口；无版本绑定的 legacy 结果不静默沿用。

### R4 验证身份单一判据（P0）

- 抽一处 `check.verification_identity_problems(...)`，同时核：`consume_at` 对齐、定义声明项不得在 plan 里变成 `required=false`、`existing_project` 的 `invocation` 与项目声明文件一致。
- `tasks.step_verification_problems` 与 `check.check_step_contract` 都调用它；Check 的既有文件/块/同名 id/路径安全检查保留。
- 来源文件保留同名 id 改了命令时，Check 阻断并给回 Plan/重批出口，不按旧命令执行。

### R5 收工可见性（P1）

- `archive --draft` 增加 `preexisting_in_scope`（开工前已存在的面内未提交路径）与 `deferred_suggestions`（本轮及历史主会话复核里未核实的非阻塞建议，按 round/slot/finding_id 去重）。
- `wf-finish` 步骤 1 的呈现清单消费这两个字段；仍然不阻断，只让人在最终决策点看见来源与未处置建议。

### R6 文档准确性（P1）

- §1.1「指令分工」：路由 skill 可点名下一步入口与要读的事实，但 `status`/`next` 已算出的状态→命令映射不得在 skill 里复述；路由表只写该状态下的判断与失败出口。
- `wf-continue` 路由表按 R6 改写；去掉首行的 400+ 字符嵌套，保留判断、出口与指针。
- `task-flow` 压缩重读改为可执行动作：压缩/新会话接续后，对当前步骤要依赖的每条规则重新 `spec --file` 读正文，不以「还记得」跳过。
- §1.1 人签清单补「写权交接的接收会话/对象与范围确认」。
- 机制稿单 reviewer 复用口径改为：同一任务、同一提交范围、同一 `plan_version`；replan 或范围变化须重签；随任务终态失效。
- 设计稿补 R1–R5 的消费点与出口（不新增定义，只补消费句与指针）。

## 后续轮次扩展（r3 第二次至第十次外部审查）

首轮交付后，外部 agent 又做了 9 轮质疑性复核（逐轮明细见 `research/review-round2.md` … `review-round10.md`）。本轮任务的实际范围因此扩展为下列主题；判定、采纳/不采纳理由与验证都记在对应 research 文件，不在此重复全文。

- **实例产物闭环**：产物落实例专属根（跨实例不共用）；必需产物在归档预检最前核；产物进入任务 Check 内容指纹与实例记录组；Check 记录逐路径摘要，推进/收尾/续做按同一摘要核对；`run finish --draft` 只读列出记录组；只提交定义声明过的产物。
- **停止与结案**：`closing.mode` 绑定续做命令；结案意图生效后 `run advance` 与实例任务写入一并冻结；缺件时提交前就停住，不把 `done` 写进 Git；记录组不可补齐时允许 `run terminate` 显式接管并记为异常终止。
- **审查材料与读面**：`failing_runs` 脱敏摘要；`report_axes` 回显；`readable_scope.artifacts`（入口计算、只读、不自动外发）；显式空 `readable_scope` 整键替换、不被默认值放大；`reviewers` 决定槽位数量；`review_environment` 只核声明的 reviewer CLI。
- **验证来源单一判据**：`prior_step` 的 `wf-verifications:v1` 在推进/批准/Check 同源核对；替代按 `consumer` 与 `output` 匹配并支持 `project/input/step/action`；`consume_at=start` 的验证在开工时核来源；验证身份含 `cwd`；外部证据取最新运行并核锚点。
- **动作契约**：`waived` 需 `skip.decision_point` 的正向答复；动作依赖核上游完成与声明产物；动作 `inputs/outputs` 随契约落盘；可略动作的输入不作为建任务前置；动作产物定位按当前步骤限定。
- **spec 与规划**：具体路径命中在开工前要求策展/读全，宽 glob 只推迟自己未确定的路径；`implement.md` 行首进度勾选不进入 `plan_version`。
- **状态投影**：实例绑定的 `next` 按游标/暂停/结案/批准事实给出；`--short` 与完整视图同一判据。

不采纳且已记录理由：`expand` 内容摘要绑定、正式 Check 复用 `--run-verification`、compaction epoch、双轴结论“先跑后写”、可选动作由 AI 自行略过（§5.8 人签边界）。动作产物目前只核声明路径存在，尚无独立字节记录（已在 research 登记为残余）。

## Acceptance Criteria

- [x] **A1** 新用例：步骤声明 `outputs[{id: out, required: true, path: ...}]`，任务正常归档但文件不存在 → `run advance` 返回 `WF_DEPENDENCY_UNMET`，facts 含 `step`/`output`/`path`；文件存在则记 `satisfied`。
- [x] **A2** 新用例：同一 `v1` 有「提交后、当前内容/定义上先 pass 后 fail」两条运行 → `_external_checked` 对 AI 证据返回未核对，problems 含「较新失败」或等义事实；只有 fail 后重跑 pass 才通过。
- [x] **A3** 新用例：动作 `required=false` 且无 `skip` → 定义校验报 `skippable action must declare skip`；Check 对其 `waived` 报 `waived_requires_skip_declaration`，动作级人判点仍必需。
- [x] **A4** 新用例：动作结果落盘带 `result_plan_version`；`task-replan` 后旧结果与当前版本不一致 → Check 报 pending，给重下决定出口；带当前版本的 `done` 通过。
- [x] **A5** 新用例：`existing_project` 声明与 plan 的 `consume_at`/`required`/`invocation` 任一不一致 → 批准与 Check 都报同一 `id`/原因；一致时两处都通过。
- [x] **A6** 新用例：`archive --draft` 返回 `preexisting_in_scope` 与 `deferred_suggestions`；`wf-finish` 文本消费两者。
- [x] **A7** 文档检查：`python3 scripts/validate-wf-design.py` 七项检查与覆盖率阈值通过；`wf-continue` 路由首行不再复述 `next_by_position`；`task-flow` 压缩段有明确重读动作；§1.1 清单含 handover；机制稿单 reviewer 条件与实现一致。
- [x] **A8** 回归：相关既有用例（step artifacts/step contract/external evidence/archive draft/review reuse/wf-start）全绿；未改 release 树、未 bump 版本。

- [x] **A9** 归档预检：实例必需产物缺失时在业务提交前返回 `WF_OUTPUT_MISSING`，且预检最先报该事实（`test_required_output_before_archive`）。
- [x] **A10** 产物隔离与指纹：`step_artifact` 落实例专属根、跨实例不共用；产物进入 Check 内容指纹，Check 记录逐路径摘要，推进/收尾/续做按同一摘要核对（`test_step_artifacts`、`test_required_output_before_archive`）。
- [x] **A11** 结案：`closing.mode` 绑定续做命令；缺件不写 `done`；结案期 `advance` 与任务写入冻结；记录组不可补齐时 `run terminate` 可接管（`test_required_output_before_archive`）。
- [x] **A12** 审查材料与读面：`failing_runs` 摘要、`report_axes`、`readable_scope.artifacts`、显式空 scope 整键替换、`reviewers` 决定槽位（`test_check_logs_materialization`、`test_main_review_draft_axes`、`test_review_input_exits`）。
- [x] **A13** 验证来源：`prior_step` 块在推进/批准/Check 同源；替代按 `consumer`+`output` 且支持四类来源；开工时点核来源；身份含 `cwd`（`test_external_ai_evidence`、`test_step_artifacts`、`test_r8_fixes`）。
- [x] **A14** 动作：`waived` 需 skip 判点正向答复；动作依赖核完成与声明产物；动作输入/输出入契约；可略动作输入不阻塞建任务（`test_step_contract`）。
- [x] **A15** spec 与规划：具体路径命中开工前策展/读全，`--none` 不覆盖；`implement.md` 进度勾选不改变 `plan_version`（`test_spec_budget`、`test_plan_progress_digest`）。
- [x] **A16** 状态投影：实例 `next` 覆盖暂停/结案/批准；`--short` 与完整视图一致（`test_states_contract`）。
- [x] **A17** 全量：`scripts/tests/wf_runtime` 全量 1866 项（1 项基线既有失败 `test_w3_session_identity`，与本任务无关）；`instance-task-phases` 双模 repro 通过；`validate-wf-design.py` 七项检查 + 覆盖率通过。
- [x] **A18** 未重建发行树、未改 `README.md` 目标版本、未改 `dev-manifest.json`；行为变化与兼容说明记在 `research/verification.md`。

## Out of Scope

- 不新增 `review-restart`/`review-reauthorize`/`reopen-reviewed` 或任何新 skill/入口/层级。
- 不改 `stop` 的单选去向与 wip schema。
- 不改会话固定绑定、`enable --new-session` 轮换、维护组待提交噪音。
- 不改 `expand` 记录为内容摘要绑定。
- 不实现宿主 compaction epoch；不把红运行日志**正文**加入审查材料（只加脱敏摘要行 `failing_runs`）。
- 不改 `validate_main_review` 的现有校验面；不要求 AI 手算覆盖并集。
- 不重建发行树、不改 `README.md` 目标版本、不提交（提交需用户另行同意）。

## Risks / Open Items

- **兼容性**：旧实例的动作结果没有 `result_plan_version`，修复后会按 pending 处理；出口是用当前版本重下 `done/waived` 或回 Plan。旧实例缺必需产物时 `run finish` 会阻断；出口是补产物、`run terminate` 或新建维护任务。两者都是 fail-closed，需在交付说明中写清。
- **文档索引**：修改 §1.1/§5.7/§5.8/§6.5 后必须同步 `wf-framework-design.index.md` 并跑设计机检；若机检暴露索引漂移，按定义登记规则同批修，不降低阈值。
- **测试范围**：先跑定向单测；若改动触及 `check.py`/`runs.py` 的公共函数，追加相关 full suite/repro，避免只绿单测。
- **未决**：审查材料是否加入红运行日志、`stop` 混合去向、compaction epoch 均留给后续裁决，不在本轮产品改动中假装解决。
