# 实例流程（instance-flow）

> 用户工作流定义、准备通道与实例编排。`definition prepare` 与 `run *` 均为当前发行已交付能力，
> 子命令均已实现；升级/导出入口属维护面（系统级 `wf upgrade`，说明见 maintenance-flow），启动与推进的日常子命令用项目脚本 `.wf/bin/wf.py` 运行，不依赖系统命令。

## required 步骤

### control.definition.prepare [required · repeatable]

- 时点：准备定义动作结束
- enforcement: `wflib/runs.py::prepare`
- 动作：人给出准备范围授权（`--authorization`，`choice=准备定义` + `scope_paths` + 范围摘要）后固定准备范围，
  并**取得限定到该路径的准备写权**（准备期仍是单写者）；起草/校验定义并保存校验结果与待决项；
  同范围重跑复用已签授权，改范围须新签；定稿后 `prepare --end` 或直接 `run create` 收口释放写权——`--end` 要求
  范围内未提交路径已由人提交/移走，或按 `retain` 记风险与待处置项保留草稿（准备通道不授权提交）。
- 出口：缺授权 → `WF_SEMANTIC_DECISION`（给 `--authorization-draft` 骨架）；已绑定会话调用 → `WF_BINDING_MISMATCH`（准备通道只给未绑定会话）；未处置编辑就结束 → `WF_WORKSPACE_UNRESOLVED`；静校失败 → `WF_DEFINITION_INVALID`。
  **准备会话丢失**（终端关闭/宿主会话不可续）时写权仍由旧会话持有：直接重入 `definition prepare`——
  入口按写权判死机械复位口径（探测判死自动复位并授予，回执 origin=auto-probe）接续；探测判活或
  不可判才由人确认旧会话已停止后运行 `wf repair`（预览 → 指纹 → `--apply`）复位写者。准备记录与草稿
  保留，再由新会话接续。不要手改 `.wf/writer.json`，也不要把准备写权当空闲。

### control.run.advance [required · repeatable]

- 时点：实例推进动作结束
- enforcement: `wflib/runs.py::advance`
- 动作：核固定快照、游标与任务归属后推进步骤，必要时按展开规则创建任务与顺序边；人判/略过步骤按已落盘结果结案推进。
  为步骤建任务时把该步骤的**契约**写进任务记录 `execution`：`step`（workflow/step/定义摘要）、
  `actions`（必做动作，`result` 初始 `pending`）、`human_points`、`verifications`（声明摘要）——
  它们随后由 Check 消费（见 `task-flow` 的 `control.task.check`），机制只搬运声明，不解释业务语义。
  步骤的 `goal`/`acceptance` 随契约写进任务记录，供起草 PRD；带 `id` 的结构化 acceptance
  在批准时核是否镜像进 `plan.acceptance`（同 id 且覆盖其 `verification_ids`），纯文本条目仍是指引。
  **起草/批准前**把步骤声明的 verification id 与 `consume_at` 镜像进 `plan.verifications`；Check 按
  已批准 plan 核对，缺了只能回 Plan 改 PRD 重批（不要等到 Check 才发现）。
- 出口：快照/游标不明 → `WF_HISTORY_UNRESOLVED`；待决人判 → `WF_SEMANTIC_DECISION`（任务已异常归档时给实例层出口）。

### control.run.terminate [required · repeatable]

- 时点：实例终止动作结束
- enforcement: `wflib/runs.py::terminate`（已交付）
- 动作：按人确认的批量计划逐任务放弃或保留，写实例终态并授权提交。
- 出口：改动去向未落实 → `WF_WORKSPACE_UNRESOLVED`；只报终止与保留风险，不报验收通过。

### control.run.create [required · repeatable]

- 时点：实例创建动作结束
- enforcement: `wflib/runs.py::create`
- 动作：消费已签的准备范围授权与人的创建授权（`--authorization`），固定定义快照、输入与
  已表态步骤的适用性并首次绑定；可略步骤可省略为 deferred，由首次推进的 `skip.decision_point` 决定；准备写权随之收口释放。意图与写权授予同批落盘，中断按原意图续做。
- 出口：缺创建授权 → `WF_SEMANTIC_DECISION`（`--authorization-draft` 骨架）；定义未入库 →
  facts 报 `definition_uncommitted`；已绑定会话 → `WF_BINDING_MISMATCH`。

### control.run.pause [required · repeatable]

- 时点：实例暂停动作结束
- enforcement: `wflib/runs.py::pause`
- 动作：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不释放写权。
- 出口：实例不存在/已终态 → `WF_RECORD_INVALID`/`WF_BINDING_MISMATCH`；未持写权 → `WF_WRITER_BUSY`。

### control.run.resume [required · repeatable]

- 时点：实例恢复动作结束
- enforcement: `wflib/runs.py::resume`
- 动作：只清实例 `paused` 并记录依据；不恢复任务（那是 `task-resume` 的独立决定）、不动游标。
- 出口：未暂停时幂等回显；实例异常收场走 `control.run.terminate`。

### control.run.finish [required · repeatable]

- 时点：实例正常结束动作结束
- enforcement: `wflib/runs.py::finish`
- 动作：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；记录组提交授权
  （`--decision` 的 commit 决定）覆盖实例记录、定义快照与已落盘的声明产物时提交并核持久化
  （先用 `run finish --draft` 只读取 `facts.records`，一次给全）；无授权停在
  `persist_pending`（写权不释放，可补授权重入续做）；提交失败返回 `WF_PERSISTENCE_FAILED`
  并透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（空计划合法）。
- 出口：步骤未满足/跳过非法/任务未正常归档 → `WF_ACTION_INCOMPLETE`；必需产物缺失 → `WF_OUTPUT_MISSING`（补齐后重试；任务 finish 本身仍由人调用）；有未处置 WIP → `WF_WORKSPACE_UNRESOLVED`。

### control.dependency.change [required · repeatable]

- 时点：建边/删边动作结束
- enforcement: `wflib/tasks.py::cmd_dep`（已交付）
- 动作：校验两端存在、无自环无环后落边；删边只改未归档持有侧。
- 出口：环或悬空 → `WF_DEPENDENCY_UNMET`；无法解析 → `WF_HISTORY_UNRESOLVED`。

### control.task.rework [required · repeatable]

- 时点：返工动作结束
- enforcement: `wflib/tasks.py::cmd_task_rework`（已交付）
- 动作：建 R、继承原前置、给 T 挂起，并按实例/普通任务分别处置定位与写权。
- 出口：候选图不合法 → `WF_DEPENDENCY_UNMET`；T 挂起未完成 → 阻止 R 提前执行。

### control.task.replace [required · repeatable]

- 时点：替换动作结束
- enforcement: `wflib/tasks.py::cmd_task_replace`（已交付）
- 动作：继任者承接原前置、继承路径与在途实例映射，原任务异常归档。
- 出口：继任者未覆盖继承路径 → 回规划；图不一致 → `WF_SEMANTIC_DECISION`。

## 运行子命令（create / pause / resume / finish）

- `run create`：先 `definition prepare`（人的准备范围授权）→ 人的创建授权（`--authorization`）→ 固定快照、输入与已表态步骤的适用性并首次绑定；可略步骤省略即 deferred，首次推进时由 `skip.decision_point` 决定。定义尚未入库时 facts 报 `definition_uncommitted`，首任务开工前由人提交/移走；准备通道不授权提交。
- `run pause`：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不释放写权。恢复实例用 `run resume`，恢复当前任务是另一个决定（`task-resume`）。
- `run resume`：只清实例 `paused` 并记录依据；不恢复任务、不动游标。实例异常收场走 `run terminate`。
- `run finish`：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；记录组提交授权（`--decision` 的 commit 决定，可一条多路径）覆盖实例记录、定义快照与已落盘的声明产物时提交并核持久化（先用 `run finish --draft` 只读取 `facts.records`）；无授权停在 `persist_pending`（写权不释放，可补授权重入）；提交失败返回 `WF_PERSISTENCE_FAILED` 并透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（人给的逐任务处置），空计划合法。
