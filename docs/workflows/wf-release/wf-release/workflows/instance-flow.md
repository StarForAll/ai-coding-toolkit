# 实例流程（instance-flow）

> 用户工作流定义、定义校验与实例编排。`definition validate` 与 `run *` 均为当前发行已交付能力，
> 子命令均已实现；升级/导出入口属维护面（系统级 `wf upgrade`，说明见 maintenance-flow），启动与推进的日常子命令用项目脚本 `.wf/bin/wf.py` 运行，不依赖系统命令。

## 定义文件（入口）

- 格式：唯一 `<!-- wf-definition:v1 -->` 标记 + 紧邻 `json` 块；以 `.wf/templates/user-workflow.md` 为骨架。
- 字段闭集、引用来源/顺序、产物路径、可略条件等结构问题：由 `definition validate` 的 `problems[].stage` 逐项给出；不要另写一份 schema。
- `purpose`/`applicability`/`completion` 是否真的覆盖目标、某个 `skip.condition` 该不该认可，由 AI 判断；机制只核结构。
- 校验：起草后跑 `definition validate --id <id>`（**只读**，重入即重算）。它不写任何记录（准备记录 2026-12-11 退役），
  失败 → `WF_DEFINITION_INVALID`；通过后直接 `run create`（无"准备"步骤，也无创建前置记录）。
  旧 `.wf/preparations/` 目录已退役（R12，2026-12-12）：不再算项目数据，存在时按外来路径报告，不写、不迁移、不参与门禁。定义文件损坏时用 `wf repair`（预览 → 指纹 → `--apply`）。
  不要手改 `.wf/.runtime/maintenance.json` 或 `.wf/install/maintenance.jsonl`（维护标记与回执）。

## 控制步骤（scope=control，不进 gate）

### control.run.advance [record · repeatable]

- 时点：实例推进动作结束
- enforcement: `wflib/runs.py::advance`
- 动作：核固定快照、游标与任务归属后推进步骤，必要时按展开规则创建任务与顺序边；人判/略过步骤按已落盘结果结案推进。
  为步骤建任务时把该步骤的**契约**写进任务记录 `execution`：`step`（workflow/step/定义摘要）、
  `actions`（必做动作，`result` 初始 `pending`）、`human_points`、`verifications`（声明摘要）——
  它们随后由 Check 消费（见 `control-flow` 的 `control.task.check`），机制只搬运声明，不解释业务语义。
  步骤的 `goal`/`acceptance` 随契约写进任务记录，供起草 PRD；带 `id` 的结构化 acceptance
  在批准时核是否镜像进 `plan.acceptance`（同 id 且覆盖其 `verification_ids`），纯文本条目仍是指引。
  **机制预填可推导字段**：创建步骤任务时把结构化 acceptance（同 id，引用经落点映射）与声明的
  验证 id/`consume_at` 直接写进 PRD 机读块；`existing_project`/已落盘 `prior_step` 来源可解析时
  连 `invocation`/`cwd`/`input_refs` 一起预填（批准按同一份声明核对），解析不出才留
  `__WF_REQUIRED__`；`run advance` 的 `facts.prefilled_plan` 报写了哪些。纯文本 acceptance 仍由 AI 结构化为 `plan.acceptance`
  （id/verification_ids 是语义映射，机制不能替猜），`touch_paths`、执行命令与人工判据也由 AI 补。
  **起草/批准前**把步骤声明的 verification id 与 `consume_at` 镜像进 `plan.verifications`；Check 按
  已批准 plan 核对，缺了只能回 Plan 改 PRD 重批（不要等到 Check 才发现）。
- 出口：快照/游标不明 → `WF_HISTORY_UNRESOLVED`；待决人判 → `WF_SEMANTIC_DECISION`（任务已异常归档时给实例层出口）；
  游标任务**正常终态已落、记录组未入库** → `WF_ACTION_INCOMPLETE`（可恢复，不是异常终止：出口点名重入
  `archive --task <id>` 续做记录组提交，不要用 `run terminate`）。完成判定只认 `tasks.settlement_facts`
  的四态，`status --run`/`gate --run`/`ready` 读同一投影。
  `status --run` 的 `run.complete` 是**实例层**完整性（实例记录组 + 结案快照里已归档子对象的记录组）。
  判据按 **Git 内容身份**重证：记录、固定快照与固定记录组里的必需产物在 HEAD 里必须就是记录摘要那一份，
  “工作区干净”“路径存在”都不构成完成证明；记录不在这份检出（未提交 / 克隆 / id 打错）时投影仍给
  `complete=false`，不给“已完成”；
  `cursor_task_record_pending`/`pending_task_records` 是**任务轴**尚未入库的记录。两者可以同时为真：
  保留任务在实例终止后被独立接续、其记录尚未提交时，实例仍完整，任务轴另有待提交记录（按
  `resume.command` 续做任务自己的记录组，不要重入终止入口）。

### control.run.terminate [record · repeatable]

- 时点：实例终止动作结束
- enforcement: `wflib/runs.py::terminate`（已交付）
- 动作：按人确认的批量计划逐任务放弃或保留，写实例终态并授权提交。
- 记录组提交授权：`--decision <文件>` 里一条 `choice=commit` 的决定，`subject` 覆盖实例记录与定义快照
  （或用 `object_digest=run:<本实例 id>` 绑定实例）；空计划时这是唯一通道。缺授权时入口如实
  `persisted=false` 并列出 `missing_records`/`uncovered`，补授权后重入同一入口（不需要重做处置）。
- 记录组内容身份/索引冲突的处置与 `run finish` 同口径（见上）：定义快照与记录必须仍是记录摘要那一份，
  这些路径上的独立暂存不被覆盖；两者都在写 done 之前拒绝。
- 接管（正常结案已不可能补齐时）：`run finish` 报"内容身份不可能成立/缺件"时，`run terminate --run <id>`
  是**可执行**的出口——接管前提与提交前提同源（缺件，或记录身份无法用 Git 内容表示），成立就按异常终止
  落记录组并写 `closing.takeover`。`status --run`/`ready`/`gate --run` 对同一事实给同一条出口，
  不会一边让去接管、一边让回去补授权。
- 接管的判据与**检出无关**：同一份 HEAD 在原 CRLF 检出、LF 克隆、其他机器上给同一结论；接管提交
  失败后动作停在 `persist_pending`（磁盘上不会留下"done"），重入只会补一次接管提交，命中后
  才报 `persisted=true`。
- 出口：改动去向未落实 → `WF_WORKSPACE_UNRESOLVED`；只报终止与保留风险，不报验收通过。

### control.run.create [record · repeatable]

- 时点：实例创建动作结束
- enforcement: `wflib/runs.py::create`
- 动作：消费人的创建授权（`--authorization`），固定定义快照、输入与
  已表态步骤的适用性；可略步骤可省略为 deferred，由首次推进的 `skip.decision_point` 决定。不再要求准备记录存在或未结束。创建意图按 `creation_digest` 隔离（显式 `--request-id` 再加请求身份），中断按原意图续做；创建不写/不移动会话绑定，对象由后续显式 `--run <id>` 指定。
- 出口：缺创建授权 → `WF_SEMANTIC_DECISION`（`--authorization-draft` 骨架）；定义未入库 →
  facts 报 `definition_uncommitted`；同一创建输入的裸创建也产生独立实例；只有显式 `--request-id` 重试才幂等返回原在途实例。

### control.run.pause [record · repeatable]

- 时点：实例暂停动作结束
- enforcement: `wflib/runs.py::pause`
- 动作：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不改变绑定。
- 出口：实例不存在/已终态 → `WF_RECORD_INVALID`/`WF_BINDING_MISMATCH`；写权不再是前置（任务/实例写入都照常推进）。

### control.run.resume [record · repeatable]

- 时点：实例恢复动作结束
- enforcement: `wflib/runs.py::resume`
- 动作：清实例 `paused` 并记录依据；`run pause` 连带暂停的当前任务默认随实例恢复（`task_resumed` 事实），人单独暂停的任务保持暂停（`current_task_paused`）；`--keep-task-paused` 只清实例；不动游标。
- 出口：未暂停时幂等回显；实例异常收场走 `control.run.terminate`。

### control.run.finish [record · repeatable]

- 时点：实例正常结束动作结束
- enforcement: `wflib/runs.py::finish`
- 动作：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；记录组提交授权
  （`--decision` 的 commit 决定）覆盖实例记录、定义快照与已落盘的声明产物时提交并核持久化
  （先用 `run finish --draft` 只读取 `facts.records`，一次给全）；无授权停在
  `persist_pending`（记录组未提交，可补授权重入续做）；提交失败返回 `WF_PERSISTENCE_FAILED`
  并透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（空计划合法）。
- 记录组内容身份：`persisted=false` 时先看 `facts` 的哪一类缺口——`missing_files`（缺件）、
  `content_problems`（固定快照/定义源/必需产物**与记录摘要不符**，或成员没有记录过身份）、
  `index_conflicts`（这些路径上你自己有独立暂存）、`uncovered`（内容对但没被授权）。前三类
  **补授权补不回来**：恢复被记录的那份字节、自己处置暂存后重入；只有 `uncovered` 才补 `--decision`。
  记录摘要已在 HEAD 成立（内容相同、索引另有差异）时不会重新暂存，用户的索引原样保留。
- 结案提交来源（`record_scope_evidence`）：新记录保留用户真实作者/提交者身份，提交消息 trailer 带 `wf-close-token`（无缩进行，commit-msg 追加合法说明段落不影响识别）；旧 `0.0.82` committer 令牌兼容已按 D1 退役。**已直接证明的违规**（首次核对发现授权外路径/内容偏离且分支策略拒绝回退）把提交号与 `changed`/`extra` 保存在 `closing.commit_failure`，并随只改实例记录的快进提交进入历史：之后重开会话、消息追加、重新解析历史或干净克隆在未处置前继续判 `violation`（`inspect` 诊断与人工处置，不隐式改写历史），不降级为证据不足；人合法处置并恢复授权/基线内容后，公开入口按当前 HEAD/Index/工作树内容重新核实，核实通过以 `resolved_violation` 表达并可继续，历史事实保留。无已保存失败事实时：改动全在授权集合内为 `verified`；浅历史边界、squash/merge/rebase 整合、无父提交，或新格式下带授权外路径但无法证明来源（消息 token 保留、父提交仍可能是 `head_before`）为 `insufficient`——只按当前内容完整性判定完成，不宣称越权、不建议 `git revert`、不改写已提交 done 记录；旧 schema 实例只读 legacy，不再按 committer 令牌兼容读取。保存失败事实的第二笔提交也受同一固定内容保护；若它也发生新越权且回退失败，回执如实列出两笔提交、偏离路径、实际 HEAD 与 Index，不递归制造第三笔补偿提交，交人合法处置后重新核实；若第二笔提交本身失败，回执明确 `failure_fact_persisted=false`：失败事实只在原工作区记录，HEAD 与干净克隆不可见，干净克隆只能按来源证据不足表达边界，不伪造已证明违规。
- 只读查询（`status`/`gate`/`run locate`/`run finish --draft`）不写项目对象库：计算仓库形态摘要时未入库的用户内容只进进程私有临时对象目录，读完即删；查询不会把未暂存草稿变成项目 Git 对象。
- 任务归档记录组（`archive_persisted`）：新记录按 `task.json` 的 `archive_record_files` 逐文件精确比对 HEAD；未确认的额外文件（包括 `check-logs/` 下的注入文件）判不可核实，走 `inspect`，不要用“恢复成 HEAD 字节后重入”的方式绕过。旧格式没有文件映射时，`--include-check-logs` 的强制日志必须由任务记录的 `evidence_ref` + `log_digest` 自证，不能因为当前目录额外出现日志就一律判失败。任务记录保存 `commit_failure` 后，原目录/干净克隆/实例 `advance`/`finish`/`terminate` 都保持违规与未完成；活动任务的已证明违规也进入实例 settlement，不被当作 in_flight/left_open 隐藏。
- 出口：步骤未满足/跳过非法/任务未正常归档 → `WF_ACTION_INCOMPLETE`；必需产物缺失 → `WF_OUTPUT_MISSING`（补齐后重试；任务 finish 本身仍由人调用）；有未处置 WIP → `WF_WORKSPACE_UNRESOLVED`。

### control.dependency.change [record · repeatable]

- 时点：建边/删边动作结束
- enforcement: `wflib/tasks.py::cmd_dep`（已交付）
- 动作：校验两端存在、无自环无环后落边；删边只改未归档持有侧。
- 出口：环或悬空 → `WF_DEPENDENCY_UNMET`；无法解析 → `WF_HISTORY_UNRESOLVED`。

### control.task.rework [record · repeatable]

- 时点：返工动作结束
- enforcement: `wflib/tasks.py::cmd_task_rework`（已交付）
- 动作：建 R、继承原前置、给 T 挂起，并按实例/普通任务分别处置定位与绑定。
- 出口：候选图不合法 → `WF_DEPENDENCY_UNMET`；T 挂起未完成 → 阻止 R 提前执行。

### control.task.replace [record · repeatable]

- 时点：替换动作结束
- enforcement: `wflib/tasks.py::cmd_task_replace`（已交付）
- 动作：继任者承接原前置、继承路径与在途实例映射，原任务异常归档。
- 出口：继任者未覆盖继承路径 → 回规划；图不一致 → `WF_SEMANTIC_DECISION`。

## 运行子命令（create / pause / resume / finish）

- `run create`：人的创建授权（`--authorization`）→ 固定快照、输入与已表态步骤的适用性（无准备记录；定义校验 `definition validate` 只读）；可略步骤省略即 deferred，首次推进时由 `skip.decision_point` 决定。定义尚未入库时 facts 报 `definition_uncommitted`，首任务开工前由人提交/移走；准备通道不授权提交。
- `run pause`：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不改变绑定。恢复实例用 `run resume`——**它默认一并恢复本次暂停的当前任务**；只有 `--keep-task-paused`（或任务是被单独 `task-pause` 暂停的）才另跑 `task-resume`。
- `run resume`：清实例 `paused` 并记录依据；**默认连同一并恢复由 `run pause` 暂停的当前任务**（判据是 `pause_reason.by=run.pause` 且指向本实例），人单独暂停的任务不动；`--keep-task-paused` 保留原两步语义；不动游标。实例异常收场走 `run terminate`。
- `run finish`：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；记录组提交授权（`--decision` 的 commit 决定，可一条多路径）覆盖实例记录、定义快照与已落盘的声明产物时提交并核持久化（先用 `run finish --draft` 只读取 `facts.records`）；无授权停在 `persist_pending`（记录组未提交，可补授权重入）；提交失败返回 `WF_PERSISTENCE_FAILED` 并透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（人给的逐任务处置），空计划合法。

## `run advance` 的 facts 对照（唯一定义位）

`run advance` 每次只做一件确定的事，并把**判断留给你**。先读 `facts`，再决定下一步：

| `facts` | 含义 | 你该做什么 |
|---|---|---|
| 有 `task`、无 `waiting` | 首达该任务步骤，已建任务（`run_id`=本实例、顺序前置=上一个未略过 task 步骤的任务），游标指向它 | 在那个任务上走四阶段（Plan→批准→开工→Check→Finish→由人归档）。**实例不代批准、不代归档** |
| `waiting: true` | 当前步骤的任务还没正常归档（含"还在做"与"异常归档"两种，异常归档会另报 `WF_SEMANTIC_DECISION`） | 回到那个任务推进；**任务还没归档时**异常处置是确认放弃范围与逐项去向（保留/反向修正/具名承接），写 `choice=放弃` 停止决定 + `--disposition`，交 `task-abandon`；**任务已异常归档后**实例层只剩两条路：`run terminate` 逐任务处置（放弃/保留），或由人裁定 `task-replace` 后继后重建推进——不要再对已归档任务跑 `task-abandon`，也不要靠再 advance 一次绕过 |
| `skipped: true` | 该步骤已略过：`decision_source=creation` 表示复用创建时的表态，`decision` 表示按 `skip.decision_point` 的答复 | 继续 `advance`；若你认为这个决定此时不成立（条件变了），回人确认，不要自己改记录 |
| 需回答判点（deferred） | 可略步骤创建时未表态，`advance` 要求 `skip.decision_point` 的答复 | 由人回答该判点：首项=本次略过，其他声明选项=执行；**按判点 id 作答，不要按步骤 id 作答**，并带实例绑定（subject 含 run id 或 `object_digest=run:<id>`） |
| `answer: <choice>` | human 步骤的答复已记录 | 继续 `advance`；答复内容由人给，不要代答 |
| `settled: <step>` | 上一任务已正常归档且持久化可核，该步骤记 `satisfied` | 继续 `advance` 推进下一步 |
| `WF_DEPENDENCY_UNMET` | 顺序前置（上一个未略过 task 步骤的任务）尚未正常归档 | 先把那个任务做完并归档；不要删边绕过，也不要把异常归档当满足 |
| `WF_OUTPUT_MISSING` | 该步骤声明的必需产物还没落盘（`facts.missing` 给路径） | 按路径产出后重跑归档/推进；不改定义就不要绕过；不再需要该实例才 `run terminate` |
| 所有步骤都有结果 | 实例的业务步骤都记了结果 | 正常结束走 `run finish`，异常终止走 `run terminate`（均已交付）；不要用 `advance` 反复试探。结束前先跑 `run finish --draft` 只读取记录组（记录 + 定义快照 + 已落盘的声明产物），把 `facts.records` 一次性呈现给人并取得覆盖全部路径的 commit 授权；无授权时入口只落终态、停在 `persist_pending`，需要再向人要一次覆盖路径 |

**你负责的判断**：某步骤的产物够不够用、能不能记"复用"（机制目前不生成复用事实，需要你自己在任务里核）、
某个可略步骤的判点条件是否成立（机制只核判点/选项与实例绑定，条件本身由人判断）、当前任务的缺口是否该回 Plan。
