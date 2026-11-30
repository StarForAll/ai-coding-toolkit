# Design：wf 控制流框架修正

## 边界与判据

- 机制层事实（状态、动作状态、决定绑定、摘要、退出）= `payload/lib/wflib/*`；理解/表达 = `wf help`、skills、流程文档。
- 单一实现：复用现有 `decisions.subject_mentions`、`_verification_content_digest`、`_finish_task_action`、`rework_set`；不新造同类判定。
- 失败即不写：能提前核的输入在执行前拒绝；同批 replan 的「拒绝后状态」按人裁保留现状。

## 逐条设计

### A1 返工交接可续做（`tasks.cmd_task_rework`）

根因：动作 `done` 在暂停/WIP/释放之前落盘，后置事实与动作状态分离；入口无重入判据。

改法：

1. 交接字段（`paused`/`pause_reason`/`handoff.wip`）与 `suspended`/`prerequisites` 同批进入 T 的记录，在 `_finish_task_action` 之前落盘（`_start_task_action` 的那次保存已包含全部后置）。
2. 入口按事实识别「同一返工已开始」：`rework_set(T)` 中存在未归档的 `rework_of=T` 记录时复用该 R，不再新建；动作未 done 时用现存 action 完成，不重复建 R。
3. `task.suspended` 不再一律拒绝：仅当不存在未完成的 R 时拒绝（原语义保留）。
4. 写权释放在 `done` 之后，保持现状；重入路径在 R 已存在、T 已暂停/WIP 时只补释放，返回同一 `rework` 与 `resumed: true`。

影响面：`rework_set`、`task-reassess`、`status`、`bind R`、同实例 `sequence_changes`（重入不重复追加）。

### A2 返工决定绑定原任务（`tasks.cmd_task_rework`）

在 `choice` 校验后加 `decisions.subject_mentions(subject, task_id)`；不通过即 `WF_SEMANTIC_DECISION`，facts 给 `subject`/`task` 与出口。复用既有整词判定。

### A3 同批 replan 判据与拒绝分支（`tasks.cmd_task_approve` / `_combined_replan_invalidate`）

1. 候选集合加入 `normalized_plan_version(task)`（草稿给的已批准版本），与 `current_plan_version`、`prd_digest` 并列；判据仍是「人明确要求改方案」的三值绑定。
2. `cmd_task_approve` 内局部变量 `prd_digest` 改名，消除对模块函数 `prd_digest()` 的遮蔽；拒绝分支返回结构化 `WF_RECORD_INVALID`（含 `current_plan_version`/`current_prd_digest`/出口）。
3. 同批拒绝后的状态语义（是否保留回 Plan）不在本任务内选择，报人裁。

### A4 manual 草稿用分项摘要（`tasks.cmd_task_check --decision-draft`）

manual 项复用 `check._verification_content_digest(ctx, task, item, content_digest)`（与直接验收分支同一实现），不再一律填全任务摘要。

### A5 缺双轴 notes 提前拒绝（`check.run_check_scope`）

`review_notes_path` 缺失时与「不可读/非法」同分支抛 `CheckError("WF_SEMANTIC_DECISION", ...)`，附 `--review-notes-draft` 出口；验证命令不再先跑。

## 兼容与回滚

- 记录字段不新增；`task.json` 只改已有键的写入顺序与同批内容。
- 回滚点：单文件 `tasks.py` / `check.py` 改动；回滚即恢复原顺序与判据。

## 不做

- 不把 `status --short` 的复评出口改成返工续做（属指引面，且重试原命令已可达）。
- 不为同批 replan 增加事务/回滚层（人裁项）。
- 不动 `curation_default` 的通配例外、`light_knowledge_default`、五轴复核。
