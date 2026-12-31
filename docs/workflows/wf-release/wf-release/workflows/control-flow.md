# 控制步骤（control-flow）

> 本文件是 `task-flow` 第二部分迁出的机制说明：`control.*` 步骤**不进 gate、缺了不阻断写入**，
> 只作事实留痕。AI 日常推进读 `task-flow` 的 required 步骤即可；本文件只在核对 enforcement 面时查。

## 二、控制步骤（scope=control，due=operation_end）

### control.task.create [record · repeatable]

- 时点：task-new 动作结束
- enforcement: `wflib/tasks.py::cmd_task_new`（对象侧车单一 task.create 父动作）
- 动作：创建任务规划记录：目录防撞、按请求身份幂等、写记录；不写共享绑定（没有 `bind` 命令）。
  普通任务在**创建时**核自举前置（项目配置与活基线已生效）；缺前置只能在创建 `initialize`/`bootstrap` 任务前拦。
- 出口：目标占用 → `WF_TARGET_COLLISION`；记录不可解析 → `WF_RECORD_INVALID`；普通任务缺基线/配置 → `WF_CAPABILITY_UNAVAILABLE`。多会话并行是常态：建控制记录与开工都不按其他对象的保留 WIP 阻断，本任务只按自己的批准触碰面核对。

### control.task.transition [record · repeatable]

- 时点：每次状态/阶段迁移结束
- enforcement: `wflib/tasks.py::cmd_task_start` / `cmd_task_replan` / `cmd_task_resume`
- 动作：迁移到 Execute 或 Plan；首次开工写 `entry_snapshot` 与 `baseline_head`，再入保留原基线。
- 出口：批准缺失 `WF_APPROVAL_MISSING`；门禁缺项按其码返回；越界 `WF_SCOPE_VIOLATION`。

### control.task.attribute [record · repeatable]

- 时点：归属裁决动作结束
- enforcement: `wflib/tasks.py::cmd_task_attribute`
- 动作：按证据把未归属提交裁决给显式 `--task` 对象；一个提交至多归属一个任务。
- 出口：提交不存在 → `WF_HISTORY_UNRESOLVED`；trailer 冲突或已被其他任务归属 → `WF_SEMANTIC_DECISION`。

### control.baseline.apply [record · repeatable]

- 时点：基线/配置成组应用结束
- enforcement: `wflib/tasks.py::cmd_baseline_apply`
- 动作：按人审提案成组写活文件与配置；应用后重新核验检查有效性。
- 出口：提案缺项 → `WF_SEMANTIC_DECISION`；路径越界 → `WF_PATH_INVALID` / `WF_SCOPE_UNRESOLVED`。

### control.task.retrospect [record · repeatable]

- 时点：复盘记录结束
- enforcement: `wflib/tasks.py::cmd_task_retrospect`（同一 action 写 `task.retrospective` 与 completed 回执）
- 动作：记录触发事实引用、结论与是否必需；可选复盘记 `required=false`，不进入门禁。
- 出口：结论缺失 → `WF_SEMANTIC_DECISION`。

### control.task.check [record · repeatable]

- 时点：Check 动作结束
- enforcement: `wflib/tasks.py::cmd_task_check`（固定步骤由 `wflib/check.py::run_check_scope` / `run_check_execute` / `run_check_finish` 执行）
- 动作：写检查记录、指纹与回执；pass 时阶段进入 Finish。带 `execution.step` 的实例任务还要兑现该步骤的契约：必做动作须有 `--decision` 的 `choice=done|waived`（subject 含动作 id）、步骤内人判点须有对应决定、定义声明的验证 id 须出现在已批准 `plan.verifications` 里。另提供 `--run-verification <id>`：只跑一条已批准验证并记一次运行，不产生 Check 结论、不动 check/锚点。
- 出口：任一必要验证失败按其码返回，不写可 pass 的结果；契约未兑现 → `WF_SEMANTIC_DECISION`；单次运行只回报运行事实。

### control.task.pause [record · repeatable]

- 时点：暂停动作结束
- enforcement: `wflib/tasks.py::cmd_task_pause`
- 动作：记暂停与待处理原因；不改变对象身份。未完成的业务操作（archive/stop/task-abandon）只保留未完成操作标记；暂停、恢复、状态查询与重新 Check 不会覆盖它，按原恢复入口续做已落地部分不重复。`spec-update` 的局部恢复计划独立保存在任务记录中，不进入任务级标记。
- 出口：任何会话带显式 `--task <id>` 都能暂停/恢复该对象；两个会话同时归档时，同一对象的记录读写与目录移动由对象级锁串行；业务/记录提交按精确路径幂等重入，不删锁或手工提交。

### control.session.stop [record · repeatable]

- 时点：收工动作结束
- enforcement: `wflib/tasks.py::stop_work`
- 动作：人给收工选择（commit/keep/reverse/transfer）后记录真实 WIP 并暂停；每个 `choice=commit` 条目的 `subject` 是该条提交子集与授权，`choice=keep` 条目记保留子集（`handoff.wip.paths`）；顺序无关。单独 `reverse`/`transfer` 是整任务去向。两组不得重叠或遗漏。
- 首次提交核对 `stop --draft` 中提交条目的 `subject` 和 `object_digest`；`WF_PREVIEW_STALE` 时重新展示待提交内容并取得新授权。
- 出口：去向未落实/分组重叠或遗漏 → `WF_WORKSPACE_UNRESOLVED`；旧 WIP 未显式覆盖 → `WF_SEMANTIC_DECISION`；提交失败 → `WF_PERSISTENCE_FAILED`（`facts.stage=stop.wip`，按 `facts.exits` 重入同一 `stop`，提交按精确路径幂等）。pre-commit 改写文件时报告 `changed/extra`，由人决定接受改写后内容（重跑 Check/重新确认）或恢复原字节；不自动回滚。未处置的 changed/extra 保留最小违规事实并在 `status`/`ready`/`gate` 给出处置出口；处置前重入仍拒绝，成功出口是 `task-resume`。

### control.task.archive [record · repeatable]

- 时点：归档动作结束（含提交步骤）
- enforcement: `wflib/tasks.py::cmd_archive`
- 动作：预检与核对已展示决定 → 业务提交 → 写终态、移动目录与记录组提交 → 只读核对。`finish` 决定确认提交路径（`commit_contents` 为预览时的路径/内容身份，草稿由 `archive --draft` 预填；内容变化后旧草稿按 `WF_PREVIEW_STALE` 拒绝，重新出草稿请人确认）。业务段与记录段分离：业务段已落地时只补记录组提交，不重复业务提交；只带任务 id 可恢复未完成记录组。记录组提交前固定文件清单；提交失败按精确路径幂等重入。记录段失败后内容变化时，`archive --draft` 生成 `record_reconfirm` 草稿（绑定当前记录文件摘要），`--from-draft` 只补记录段；旧记录身份不得静默重放。记录段首次检出的 `changed/extra` 写入 `record_violation`（含 `record` 与 extra 路径的父树 `baseline`）并提交为 `wf: record violation` 事实（只更新任务记录、不提交业务内容也不回滚坏提交；提交消息/前置 hook 拒绝时保留本地事实并报告 `record_violation_persisted=false`，不绕过项目规则），`status`/`ready` 直接消费该事实；恢复原字节（含清除 `record_violation`）或回退坏记录提交及事实提交后解除，恢复后另一任务的合法提交不复活旧违规；普通归档与放弃共用同一处置关闭逻辑：任务重入确认处置后提交 `wf: clear record violation` 清除提交，使正常 squash 后处置结论仍成立；清除提交自身夹带/改写或索引同步失败时保留事实并按违规阻断，不报告清除成功；清除提交已落地但真实索引同步失败时，普通归档与放弃都按清除后的最新结算结果返回 `WF_PERSISTENCE_FAILED`/未完成，保留提交身份、受影响路径与恢复出口，解锁后重入修复索引；清除提交被项目提交规则/前置 hook 拒绝时，结算报 `clearance_pending` 而不是 `settled`，普通归档、放弃与父实例都不报告完成，`status`/`ready` 指出待关闭原因与原操作重入命令，修正项目提交条件后重入只关闭一次；父实例在子任务清除待办完成前不提交父结案记录组，避免快照冻结旧子记录字节；主记录完整性按提交前绑定的内容摘要独立核对，已入 HEAD 的主记录缺摘要、摘要无效或不匹配即判违规；普通归档与放弃续做都只认首次固定的记录组与主记录内容，当前工作树被改写即 `WF_RECORD_INVALID`，接受新内容走 `record_reconfirm`。未完成操作只保留标记，不再重放业务段固定内容身份。
- 出口：门禁未过按其码返回；碰撞 `WF_TARGET_COLLISION`；提交失败 `WF_PERSISTENCE_FAILED`（`facts.stage=archive.business|archive.record`、`facts.committed` 指明已落地段，按 `facts.exits` 重入）；pre-commit 改写或越权路径报告 `changed/extra`，提交已在 HEAD，不自动回滚；未处置的违规事实保留在固定计划/提交树投影中，`status`/`ready`/`gate` 与重入给同一处置出口；由人接受改写后内容（重跑 Check/重新确认）或恢复原字节，处置前不得正常完成。`check-logs/` 默认由 `.gitignore` 托管段排除；显式 `--include-check-logs` 时按可选通道强制纳入。

### control.task.abandon [record · repeatable]

- 时点：单任务放弃动作结束
- enforcement: `wflib/tasks.py::cmd_task_abandon`
- 动作：保存停止决定与逐项去向后异常归档；未落实去向不结案。决定唯一绑定当前任务；每个待处置实际路径恰有一条去向（`commit|reverse|transfer|retain`），重复/重叠拒绝。`commit` 去向由 disposition 授权；`--draft` 的 `disposition_draft` 带预览时的路径/内容身份，正式入口核对并在内容变化时要求重新确认。所有去向/授权/共享引用/暂存冲突/归档目标碰撞在首个副作用前核完。
- 出口：错误对象决定/重复去向/提交与保留冲突 → `WF_RECORD_INVALID`；去向未覆盖或反向/承接未落实 → `WF_WORKSPACE_UNRESOLVED`；授权未覆盖 → `WF_COMMIT_NOT_AUTHORIZED`；授权摘要过期 → `WF_PREVIEW_STALE`；提交失败 → `WF_PERSISTENCE_FAILED`（`facts.stage=abandon.changes|abandon.record`，按 `facts.exits` 重入续做，精确路径幂等）。pre-commit 改写报告 `changed/extra`，不自动回滚；未处置的违规事实保留并在各入口拒绝正常完成；业务段已落地只补记录组，未落地重试需原决定与去向材料。
