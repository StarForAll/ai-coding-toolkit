# 技术设计：wf 第三轮 dogfood 修正

## 1. 边界与原则

- 只改 wf 模块源树 `docs/workflows/wf/**`、三份上位稿中与本次消费点/口径直接相关的句子，以及 `scripts/tests/wf_runtime/**` 的断言。
- 不重建 `docs/workflows/wf-release/`，不改 `README.md` 目标版本，不创建新入口/skill/层级。
- 机制只接「声明已存在、但当前没有消费者」的字段；语义判断（产物够不够用、验证相关性、建议是否采纳、审查独立性）仍留给 AI/人。
- 任何新增判定都要能指回：**谁写、谁消费、失败出口**。只打印不改变动作的字段不作为门禁。

## 2. 机制修正

### 2.1 必需产物（R1）

**现状**

- `runs._step_outputs(doc, step_id, instance_inputs, root)` 返回 `{id, kind, path, resolved, from_input, exists}`，没有 `required`。
- `runs.cmd_run_advance` 在任务 `terminal=normal` 且归档持久化后直接写 `step_results[current] = {kind: satisfied, outputs: ...}`。
- `runs.cmd_run_finish` 只核 `kind` 属于 `satisfied/skipped`，不重核产物。

**设计**

1. `_step_outputs` 增 `required: output.get("required") is not False`（缺省 true，与 schema 一致）。
2. 新纯函数 `runs._missing_required_outputs(step, outputs)`：
   - 输入：步骤声明、`_step_outputs` 结果。
   - 输出：`[{output, path, reason}]`；只对 `required` 的输出，检查 `resolved` 与 `exists`。
   - 不判断 `kind`、不判断业务内容。
3. `advance` 在写 `satisfied` 前调用；有缺失则抛 `WF_DEPENDENCY_UNMET`，facts：
   ```
   {"reason": "required step output is missing", "step": ..., "missing": [...],
    "exits": ["在上游任务/维护任务中产出该路径后重新归档",
              "改定义中的 output.required/path（需新实例或迁移）",
              "run terminate 按逐任务处置退出"]}
   ```
   不写 `step_results`、不移游标。
4. `run finish` 在步骤面核验里对每个 `kind=satisfied` 重算 `_step_outputs(... root=ctx.root)` 并调用同一函数；缺失加入 `missing_outputs`，与既有 `unsatisfied_steps` 一起返回 `WF_SEMANTIC_DECISION`，next_ 指向补齐/终止出口。
5. 定义静态校验：`output.required` 若出现必须是 bool；不改变默认。

**为什么不是补丁**：`required` 从「只写不读」变成「在它唯一有意义的两个时点被读」；没有新增字段或新状态。旧记录缺少 `required` 按 true 解释，符合 schema 缺省。

### 2.2 外部证据（R2）

**现状**

- `_ai_external_problem` 对每个 `v:<id>` 倒序遍历 `task.execution.verification_runs`；遇到非 passed 记 reason 后 `continue`，后续更早的 pass 仍可 `return None`。

**设计**

1. 抽出 `_matching_external_runs(...)`：对给定 `vid` 返回同时满足以下条件的运行列表（保持记录顺序）：
   - `verification_id == vid`
   - `verification_digest == fingerprint.verification_digest(approved_item)`
   - `content_digest == 当前对象内容摘要`
   - `at >= commit_time`
   - `head` 非空且 `_head_contains(root, commit, head)`
2. `_ai_external_problem` 取该列表**最后一条**（记录为追加序；同一 `at` 以列表序稳定）：
   - 无匹配 → 逐项原因（缺 head/定义不符/内容不符/早于提交/无运行）。
   - 最新匹配 `status != passed` → 返回 `"v:<id> latest matching run is <status>; rerun after resolving"`，**不继续找更早 pass**。
   - 最新匹配 passed → 该 `v:` 通过。
3. 人签来源不进入此函数，保持直接生效。
4. 不改变 `post_commit_runs` 的草稿候选过滤（它只给 AI 提示；正式判定仍由本函数）。但注释说明：草稿若只列 passed，AI 仍可能漏看失败；正式判定的冲突由本函数拒绝。

**为什么不是补丁**：同一验证的「最新可比较运行」只有一个语义；把「旧 pass 可覆盖新 fail」改成「新 fail 使旧 pass 失效」，是消除矛盾而不是新增门禁。

### 2.3 动作略过与规划版本（R3）

**现状**

- `runs._skip_problems` 只遍历步骤；动作的 `required/skip` 没有校验。
- `check.check_step_contract` 的 waived 拦截条件是 `normalized == "waived" and entry.get("required") and not entry.get("skip")`。
- `apply_action_results` 只写 `result` 与 `result_decision`；`check_step_contract` 消费历史 `entry.result` 时不看版本。

**设计**

1. 定义校验（`runs._skip_problems`）：
   - 把步骤级逻辑抽成 `_one_skip_problems(owner, where, doc, step_id, action_order, consumer_position)`；步骤调用一次，每个动作调用一次（`owner=action`，`human_points` 取动作的）。
   - 动作 `required=false` 缺 `skip` → 新 problem（阶段 5）：`skippable action must declare skip {condition, decision_point, downstream}`。
   - 动作 `required=true` 带 `skip` → `required action must declare skip=null`。
   - `skip.decision_point` 必须在动作自身 `human_points` 中；`skip.condition` 非空；`downstream` 用同一 `_consumer_index`/`_from_problems` 校验。
2. Check（`check_step_contract`）：
   - waived 拦截改为 `normalized == "waived" and not entry.get("skip")`（不再看 required）。
   - 历史 `entry.result == "waived"` 且无 `skip`：不加入 `waived_actions`；加入 `pending_actions`，reason `waived_requires_skip_declaration`，其动作级人判点仍要求。这样既拦新记录，也不把旧记录静默洗白。
3. 版本绑定：
   - `step_contract` 的动作初始项加 `result_plan_version: None`（只增字段）。
   - `check_step_contract` 在 `_action_decision` 命中并规范化后，把 `record["plan_version"]`（来自决定，已过 `_step_decision_current`）写入 `action_results[]`；`apply_action_results` 写入 `execution.actions[].result_plan_version`。
   - 消费历史结果前取 `current_version = tasks.normalized_plan_version(task)`；若 `entry.result in ("done","waived")` 且 `entry.result_plan_version != current_version`（含 None）→ 视为 pending，reason `result_plan_version_mismatch`，exit「用当前 plan_version 重下 done/waived，或说明旧结果为何仍适用并回 Plan 记录」。
   - `task-start` 重入不重置 `execution.actions`；版本不符由 Check 暴露，AI 可选择重下决定，不强制全量重做。
4. 兼容：旧记录无 `result_plan_version` 时 fail-closed；这是 schema 演进的既有口径（新字段缺失不得解释为通过）。出口是重下决定，不是手工补字段。

### 2.4 验证身份单一判据（R4）

**现状**

- `tasks.step_verification_problems` 核 `consume_at`、`required=false`、`existing_project` 的 invocation。
- `check.check_step_contract` 核文件存在/可读、`wf-verifications:v1` 块、同名 id 唯一、`consume_at`，不核 invocation/required。

**设计**

1. 在 `check.py` 新增纯函数：
   ```
   verification_identity_problems(*, declared_consume_at, planned, declared_invocation=None)
     -> [{reason, declared?, approved?/plan?}]
   ```
   规则：
   - `declared_consume_at is not None and planned.get("consume_at") != declared_consume_at`
     → `"consume_at differs from the approved plan entry"`
   - `planned.get("required") is False` → `"definition-declared verification cannot be optional in the plan"`
   - `isinstance(declared_invocation, dict) and declared_invocation and declared_invocation != planned.get("invocation")`
     → `"plan invocation differs from the project-declared verification"`
2. `tasks.step_verification_problems` 的对应三段改为调用该函数；保留 `missing from plan` 与 `resolved` 字段形状。
3. `check.check_step_contract` 在完成项目文件检查、拿到 `declared[0]`（若有）与 `planned` 后调用同一函数；把返回项并入 `missing_verifications`，附 `id`/`resolved`。
4. 保留 Check 的路径安全检查（绝对路径/`..`/文件不存在/块不可用/同名 id 数量），这些是文件面事实，不归身份函数。
5. 失败出口：`declared_verification_not_in_plan`（既有），exit 回 Plan 对齐 id/consume_at/required/invocation 后重批。

### 2.5 收工投影（R5）

**现状**

- `_archive_draft` 返回 `title/entries/pilot_sampling_pending/debug_ruled_different/spec_stale`。
- `preexisting_in_scope` 由 `scope.classify_candidates` 产出，但只进 status/Check facts。
- `deferred_suggestions` 由 `review.validate_main_review` 写入 `task.reviews.main_reviews[]`，无人消费。

**设计**

1. `_archive_draft` 内部：
   - `receipts = task_receipts(ctx.root)`；`classified = scope.classify_candidates(ctx.root, task, receipts=receipts)`；`delivery = scope.delivery_set(ctx.root, task, receipts=receipts, classified=classified)`。
   - `pending = sorted(set(delivery["paths"]) & set(scope.uncommitted_paths(ctx.root)))`（与 `pending_delivery_paths` 同口径，不另算一套）。
   - 返回新增：
     - `preexisting_in_scope: classified.get("preexisting_in_scope") or []`
     - `deferred_suggestions`: 遍历 `task.reviews.main_reviews[]`，取 `deferred_suggestions` 数组，按 `(round, slot, finding_id)` 去重，保留 `round/slot/finding_id`。
2. `commit` 条目仍预填全部 `pending`；**不**把 preexisting 路径拆出或排除。它们在草稿里以独立事实列出，AI/人决定是否接管、排除或提交。
3. `wf-finish` 步骤 1 写明：呈现 `preexisting_in_scope`（开工前既有、命中面内）与 `deferred_suggestions`（未核实的非阻塞建议）；不阻断归档。
4. 设计稿 §4.2 的 preexisting 段与 §6.5 的 deferred 段各补一句消费点。

## 3. 文档修正

### 3.1 §1.1「指令分工」路由边界

把「路由型 skill 为免读者跳转……仍属收敛版边界内」改成可判定边界：

- 允许：入口名、该步要读的事实语义、判断动作、失败出口、指向完整论述的指针。
- 不允许：复述 `status`/`next`（`states.json.next_by_position`）已算出的状态→命令映射；复制整份旗标表/字段形状/跨步机制论述。
- 理由：`next` 是唯一判定源；skill 再列一遍就是第二套弱状态机，且会随状态表漂移。

### 3.2 `wf-continue` 路由表

- 表头改为「先读 `status`/`next`；状态→命令以入口输出为准。本表只列读完后要做的判断与失败出口」。
- 首行拆开：`task-approve --draft` 的机检清理 → 呈现机器块/复杂度/TDD → 人批准；复杂任务在同一次批准里确认审查环境。`--draft` 的 `facts.repairs` 细节、单 reviewer 完整口径、`--draft` 形状都指向 `wf help`/`review-flow`，不再塞进表格单元。
- 其余行保留判断与出口，但删除与 `next` 重复的纯命令映射；详细失败读法仍指向下方既有小节（`WF_WORKSPACE_UNRESOLVED`、修复态、实施期判断、实例推进、复杂审查）。

### 3.3 压缩重读

`task-flow.md` 的「若你不能确认某条规则正文仍随手可用」改为：

> 压缩后或新会话接续时，对当前步骤要依赖的每条规则重新 `spec --file` 读正文；不要用「我还记得」跳过。读取留痕只能核本会话读过该版本，不能核正文是否仍在上下文里。

### 3.4 人签清单与单 reviewer 口径

- §1.1 清单新增：写权交接的接收会话/对象与范围确认（§4.4）。
- 机制稿「有记录降级路径」段：把「接受按任务持续有效」改为「同一任务、同一提交范围、同一 `plan_version` 时持续有效；replan（即使路径集不变）或范围变化须重签；随任务终态失效」。
- 设计稿 §1.1 的残余风险接受条已写同范围/同 `plan_version`，不改。

### 3.5 设计稿消费句

- §4.2 外部变更：补「同一验证项在提交后、当前内容/定义上出现较新失败时，旧通过不再作为证据；先重跑或交人」。
- §5.7 验证消费边界：补「批准与 Check 共用同一验证身份核对；来源文件改命令时 Check 不得按旧命令执行」。
- §5.8 步骤推进：补「必需输出在记 satisfied 前真实落盘；run finish 重核」。
- §5.8 略过：补「动作 required=false 同样须声明 skip；动作结果绑当前 plan_version」。
- §6.5 主会话复核：补「deferred_suggestions 由归档草稿/finish 消费」。
- §4.2 工作区边界：补「归档草稿投影 preexisting_in_scope 来源」。

## 4. 兼容与回滚

- **记录兼容**：只增字段（`result_plan_version`、draft 的两个投影字段）。旧记录缺字段时：
  - 动作结果无版本 → 按 pending，出口重下决定；
  - 产物 required 缺省 true → 按 true 核；
  - 旧实例缺产物 → `run finish` 阻断，出口 `run terminate`/补产物。
- **不迁移整库**：不回填旧记录，不重写归档。
- **回滚**：撤销本轮源文件与测试改动即可；不涉及发行树、tag、安装记录。若上线后发现误伤，`git revert` 本任务提交（需用户授权）并重跑受影响测试。
- **版本**：不 bump；README 目标版本保持 0.0.32。

## 5. 不采纳项与理由（防问题遗留）

| 报告项 | 处置 | 理由 |
|---|---|---|
| 主会话五轴覆盖并集机械回显 | 不改 | `merged_coverage` 已算；AI 的 `reliance/sources` 是语义采信，不能代产 |
| `expand` 绑内容摘要 | 不改 | 先授权后改，绑摘要会在正常编辑后失效；与 delete/repo_rules 的时序不同 |
| `--run-verification` 复用为正式证据 | 不改 | 输入面不在锚点内，2026-12-02 已裁定 |
| compaction epoch | 不改 | 依赖宿主 hook，违反无 hook 契约；用文档收敛动作替代 |
| 审查材料加红运行日志 | 不改 | 改变外发面/证据语义，需单独裁决；本轮只在 evidence 记录 |
| 小修复补验证重批 | 不改 | 补测试文件已属 AI 自决；只有改正式验证项才是规划变化 |
| stop 混合去向 | 不改 | 需 wip schema 改造，2026-11-30 人裁维持 |
| 维护组噪音、交接四步、决策类型多 | 不改 | 已知取舍/UX 摩擦，无本轮可验证的新事实 |
| review-restart/reauthorize/reopen | 不新增 | 旧 dogfood 会话在目标项目内临时实现过，但属于审查额度/重开设计，需单独设计；本轮先修真实缺口 |

## 6. 后续轮次设计补充（r3 二次至十次审查）

逐轮判定与理由在 `research/review-round2.md` … `review-round10.md`；这里只登记最终设计口径。

- **实例产物**：`step_artifact` 解析到 `.wf/workflow-runs/<run>/artifacts/<step>/`，静态校验拒绝共享位置；产物并入任务 Check 内容指纹，Check 记录 `step_artifact_digests`，推进/收尾/`persist_pending` 续做都按该摘要核对；记录组只收定义声明过的产物；`run finish --draft` 只读列出记录组。
- **结案**：`closing.mode` 由首次结案固定并绑定续做命令；`closing.record_group` 在首次结案（含缺授权早退、提交失败回滚）固定；缺件时提交前停住，不写 `done`；结案期间 `advance` 与任务写入冻结；记录组不可补齐时 `run terminate` 可接管并记 `closing.takeover`。
- **审查**：材料加 `failing_runs` 摘要（不复制正文）；`main_review_draft` 回显 `report_axes`；`readable_scope.artifacts` 由入口按任务记录计算、只读、不自动外发；`readable_scope`/`exclusions` 整键替换；`reviewers` 决定槽位；`review_environment` 只核声明的 reviewer CLI。
- **验证来源**：`prior_step` 的 `wf-verifications:v1` 在推进、批准、Check 同源核对；替代按 `consumer`+`output` 匹配，支持 `project/input/step/action`；`consume_at=start` 在开工时核来源；验证身份含 `cwd`；外部证据取最新运行并核锚点。
- **动作**：`waived` 需 `skip.decision_point` 正向答复（人判点可声明 `choices`，首项为允许）；动作依赖核上游完成与声明产物；动作 `inputs/outputs` 随契约落盘；可略动作输入不作建任务前置；动作产物定位按当前步骤限定。
- **spec/规划**：具体路径命中在开工前要求策展/读全，`--none` 不能覆盖；宽 glob 只推迟自己未确定的路径；`implement.md` 行首进度勾选不进入 `plan_version`。
- **状态**：实例 `next` 按游标/暂停/结案/批准事实给出；`--short` 与完整视图同一判据。

兼容与回滚：旧 Check 无 `step_artifact_digests` 时推进退回当前字节摘要；旧实例动作结果无 `result_plan_version` 且无 replan 历史时按当前首个批准接受；`plan_version` 因进度归一化一次性重算，需重新批准。
