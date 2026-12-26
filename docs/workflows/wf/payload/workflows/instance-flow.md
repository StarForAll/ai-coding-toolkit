# 实例流程（instance-flow）

> 用户工作流定义、定义校验与实例编排。`definition validate` 与 `run *` 均为当前发行已交付能力，
> 子命令均已实现；升级/导出入口属维护面（系统级 `wf upgrade`，说明见 maintenance-flow），启动与推进的日常子命令用项目脚本 `.wf/bin/wf.py` 运行，不依赖系统命令。

## 定义文件（入口）

- 格式：唯一 `<!-- wf-definition:v1 -->` 标记 + 紧邻 `json` 块；以 `.wf/templates/user-workflow.md` 为骨架。
- 字段闭集、引用来源/顺序、产物路径、可略条件等结构问题：由 `definition validate` 的 `problems[].stage` 逐项给出；不要另写一份 schema。
- `purpose`/`applicability`/`completion` 是否真的覆盖目标、某个 `skip.condition` 该不该认可，由 AI 判断；机制只核结构。
- 起草后运行 `definition validate --id <id>`。校验只读，失败时按 `WF_DEFINITION_INVALID` 的事实修正；通过后直接 `run create`。
  基线/配置文件尚不存在时，定义的首个任务步骤须是 initialize/bootstrap；文件已存在但尚未经 `baseline-apply` 批准（草稿）时，定义校验与实例创建仍可继续，但 `run advance` 生成普通任务按有效配置快照阻断（`WF_CAPABILITY_UNAVAILABLE`）：先经 `baseline-apply` 批准当前内容或恢复已批准字节。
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
- 计划逐任务条目 `{object, decision_ref, reason, disposition?}`：`decision_ref` 是单个内联 Decision（`choice=放弃|保留`；不接受 commit 授权条目，给出即拒绝）。内联决定与独立决定走同一决定校验（必填 `at`/`subject`/`object_digest`/`choice`/`reason`，`source`/`quote` 可选；ISO `at`、非空 `reason`、无 TODO、合法 `object_digest`），`放弃/保留` 决定必须带结构化 `task`（等于计划条目的 `object`；预览骨架已预填，缺该字段即拒绝）；`subject` 只是人读线索；不完整/错对象的决定按 `WF_RECORD_INVALID` 在写任何记录前拒绝。`run terminate --preview` 逐任务给出 `uncommitted`、`commit_contents`、带预览内容身份的 `disposition_draft`（`{preview_digest, contents, changes}`）与 `decision_draft`（结构化 `task` 已预填）；放弃 disposition 的 commit 去向即授权提交（不接受 commit 授权条目，给出即拒绝）。`--decision` 只授权**父实例记录组**（记录/定义快照/产物）：子任务业务文件的提交授权写在 `plan[].decision_ref`，不要把两者混在一个通道里。显式给出的决定必须能对本次结案解释清楚（结构化 `task` 必须等于计划条目的 `object`；`subject` 不参与对象判定；错对象/错操作/错实例摘要一律拒绝且零写入）。
- 终止中断续做：终态前 `status --run` 给出 `run terminate --run <id> --plan <原计划>`（同一计划即可，不需要重新预览/重新决定；计划路径按首次读取的**绝对路径**记住并正确引用）；终态后只补记录组提交（`--plan` 可省）。
- 保留任务不接受 `disposition`：保留=任务脱离实例继续开发，文件去向由后续任务操作处理（`stop` 或任务归档）；保留条目带 `disposition` 在分流前按 `WF_RECORD_INVALID` 拒绝。
- 整批预检先于写 `closing`：逐任务复用 `task-abandon` 的对象绑定、逐路径去向/唯一性/冲突、内容身份与共享结构引用核验；任一失败零写入（不写 `closing`、不动任务、不提交业务），预检失败后子任务普通写入口仍可正常推进。放弃任务复用同一放弃实现，提交内容身份不是由入口选择是否启用的弱化档（直接入口与实例入口一致）。
- 记录组提交：结案主决定授权**整个**固定记录组；显式 `choice=commit` 条目是**可选的范围限制**（只提交其覆盖的记录组路径；必需路径未覆盖时停在 `persist_pending` 并列出 `uncovered`），按内容身份逐路径核对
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
  已表态步骤的适用性；可略步骤可省略为 deferred，由首次推进的 `skip.decision_point` 决定。创建意图按 `creation_digest` 隔离（显式 `--request-id` 再加请求身份），中断按原意图续做；对象由后续显式 `--run <id>` 指定。
- 出口：缺创建授权 → `WF_SEMANTIC_DECISION`（`--authorization-draft` 骨架）；定义未入库 →
  facts 报 `definition_uncommitted`；同一创建输入的裸创建也产生独立实例；只有显式 `--request-id` 重试才幂等返回原在途实例。

### control.run.pause [record · repeatable]

- 时点：实例暂停动作结束
- enforcement: `wflib/runs.py::pause`
- 动作：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不改变绑定。
- 出口：实例不存在/已终态 → `WF_RECORD_INVALID`/`WF_BINDING_MISMATCH`；任务/实例写入按显式 `--task`/`--run` 对象推进，无额外写前置。

### control.run.resume [record · repeatable]

- 时点：实例恢复动作结束
- enforcement: `wflib/runs.py::resume`
- 动作：清实例 `paused` 并记录依据；`run pause` 连带暂停的当前任务默认随实例恢复（`task_resumed` 事实），人单独暂停的任务保持暂停（`current_task_paused`）；`--keep-task-paused` 只清实例；不动游标。
- 出口：未暂停时幂等回显；实例异常收场走 `control.run.terminate`。

### control.run.finish [record · repeatable]

- 时点：实例正常结束动作结束
- enforcement: `wflib/runs.py::finish`
- 动作：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；**结案主决定即授权提交固定记录组**
  （`--decision` 可选，不给时结案动作本身授权）。
  记录组 = 实例记录 + 定义快照 + 已落盘的声明产物 + **用户定义源**；定义源只有当当前字节仍等于本实例
  固定快照时才进有效组，被独立修改只作 `definition_source_drifted` 事实、不静默提交。`run finish --draft`
  只读给出 `facts.records` 与 `decision_draft`（结构化对象已预填）；缺件/未授权/提交失败停在
  `persist_pending` 并按 `facts` 的缺口分类（`missing_files`/`content_problems`/`index_conflicts`/`uncovered`）
  续做，返回 `WF_PERSISTENCE_FAILED` 时透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（空计划合法）。
- 记录组内容身份：`persisted=false` 时先看 `facts` 的哪一类缺口——`missing_files`（缺件）、
  `content_problems`（固定快照/定义源/必需产物**与记录摘要不符**，或成员没有记录过身份）、
  `index_conflicts`（这些路径上你自己有独立暂存）、`uncovered`（内容对但没被授权）。前三类
  **补授权补不回来**：恢复被记录的那份字节、自己处置暂存后重入；只有 `uncovered` 才补 `--decision`。
  记录摘要已在 HEAD 成立（内容相同、索引另有差异）时不会重新暂存，用户的索引原样保留。
- 实例结案后的日常视图按本检出的终态、已入库的必需记录和待续做动作报告。`wf inspect` 的 `facts.run_closings` 列历史成员内容差异和提交来源。写入与失败重试仍核对授权、固定内容和实际 HEAD。已保存的提交失败在合法处置并核实前阻断完成。
- 只读查询（`status`/`gate`/`run locate`/`run finish --draft`）不写项目对象库：计算仓库形态摘要时未入库的用户内容只进进程私有临时对象目录，读完即删；查询不会把未暂存草稿变成项目 Git 对象。
- 任务归档记录组（`archive_persisted`）：新记录按 `task.json` 的 `archive_record_files` 逐文件精确比对 HEAD；未确认的额外文件（包括 `check-logs/` 下的注入文件）判不可核实，走 `inspect`，不要用“恢复成 HEAD 字节后重入”的方式绕过。缺少 `archive_record_files` 的记录组按不可核实处理。任务记录保存 `commit_failure` 后，原目录/干净克隆/实例 `advance`/`finish`/`terminate` 都保持违规与未完成；活动任务的已证明违规也进入实例 settlement，不被当作 in_flight/left_open 隐藏。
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
- 动作：按预览与正式共用的固定候选关系建继任者 S（承接固定原前置、统一继承路径 `paths/commits` 与 `rework_of`、在途实例 `task_map`/`sequence_changes`/游标），下游只重连固定确认集合中的 T 边，最后经同一 `_apply_abandon` 异常归档 T；`pending_operation` 与完整固定放弃计划在发布 S 前一次落盘，重入幂等恢复，已结清重入零写入。
- 出口：预览后下游/前置漂移 → `WF_PREVIEW_STALE` 重新预览；继承路径未被 `touch_paths` 覆盖 → `WF_SEMANTIC_DECISION`（`facts.uncovered`）回规划；候选成环或受控关系冲突 → `WF_DEPENDENCY_UNMET`/`WF_SEMANTIC_DECISION`/`WF_ACTION_INCOMPLETE`：若冲突来自另一未落地替换占用的边，先完成或撤回那个 `task-replace --task <T>`，不要用 `dep` 硬改；只有“T/S 同时存在删 T 保 S”或“T/S 都不在补 S”这类冲突态修边才给可执行 `dep` 命令。重入命令在意图未落盘或使用新决定时带真实 `--decision` 路径；中断后无草稿恢复直接 `task-replace --task <T>`（同一已登记决定），换新决定则带 `--decision`；已有意图时 `--preview` 可省略 `--decision`，`--refresh-object-digest` 只读刷新旧摘要。未落地期间不再替换时，用 `choice=撤回/cancel` 的人签决定调用 `task-replace --task <T> --decision <决定>` 撤回；撤回决定必须带当前操作的 `successor_id` 与 `operation_id`，旧轮次/旧式撤回拒绝零写入。成功撤回恢复 T 原状态与固定下游/实例映射，S 转为独立任务；已落地/已归档拒绝并指向继续完成。
- 冻结边界：未落地替换期间，固定下游（含已重连到 S 的 target 态）不得被 `task-abandon`/`run terminate`/`archive`/`task-replace` 冻结；固定前置不得被异常归档或替换，但正常 `archive` 保持原边，允许与替换并行。否则会收走撤回能力或制造死前置。已有返工意图但 R 尚未发布时，若其任务成为另一替换的固定下游，恢复返工必须先等该替换完成/撤回，R 才会继承一致的当前前置。R 已发布后再被替换时，原返工决定续做沿替换链逐跳核对落地事实后迁移到有效继任者，不生成第二个 R；任一中间跳未落地时指向该跳完成/撤回，R 继任者归档后原决定重入指向 `task-reassess`，多继任者/来源冲突给 `inspect`。普通暂停/恢复保留 `task.rework` 意图，共享动作写入口对未完成返工意图（Check/依赖边/stop 等）在写入前拒绝；固定意图丢失但存在活动 R 时冻结 `inspect`，不建第二个 R。来源任务存在未完成返工子任务时替换/归档/放弃提前拒绝；`run terminate` 对正常登记且计划完整的返工集合允许全保留/全放弃，父保留+子放弃允许并保留父挂起（显式 `dep rm`/`task-reassess`/`task-resume`），父放弃+子保留、缺处置或半写入零写拒绝；实例映射未落盘时终止/状态/检查/归档草稿统一指向原返工决定；R 在来源登记返工边/挂起前不得开工/Check/归档；返工续做补写边前核当前图，成环零写入拒绝并给 `dep rm` 修边出口。
- 预览/撤回资格：业务已提交但终态未写时，status 不报 `cancel_available`/`cancel_draft`，预览也不生成新替换草稿；被另一未落地替换占用（固定下游/前置/继任者）的替换预览直接拒绝并给阻塞命令。内容或 PRD 漂移时，Check、归档/放弃草稿、实例终止和正式拒绝的 `next` 统一指向 `task-replace --task <T> --preview`。
- 显式决定：业务未落地、记录待补、已结清三个阶段都只接受一条主决定；追加 commit/其他条目、缺失或损坏文件均拒绝，裸重入仍可续做。
- 存量边界：旧版 `task-pause` 覆盖 `action.kind` 后仍保留 `successor_id`/S 继承关系的现场，安装器在旧版本升级前阻断；S 已发布但 T 尚未保存 `successor_id`、只剩 S 继承来源的窗口同样识别，旧版本阻断回执明确说明无法安全完成/撤回，不指向必然失败的裸命令。已升级现场由运行时按 `successor_id` 或唯一 S 继承来源接管，S 在接管前不得批准/开工/Check/归档；一个 S 被多个活动源任务共同引用时，无论来源是纯继承、已有固定计划、仅 `successor_id` 还是混合形状，来源预览/正式接管/裸续做/撤回/放弃/归档和 S 推进都冻结并给 `inspect`，status 同时关闭撤回资格；一个源任务有多个 S 时同样按歧义冻结，不得先接管一个再接管另一个。已升级的正式 0.0.97 现场不能用同版 `--upgrade` 覆盖发行身份，需要新发行版本落地修复后再接管。

## 运行子命令（create / pause / resume / finish）

- `run create`：人的创建授权（`--authorization`）→ 固定快照、输入与已表态步骤的适用性（定义校验 `definition validate` 只读）；可略步骤省略即 deferred，首次推进时由 `skip.decision_point` 决定。定义尚未入库时 facts 报 `definition_uncommitted`，首任务开工前由人提交/移走。
- `run pause`：`--reason` 必填；保存暂停原因与当前步骤，并确保当前任务也暂停；不动游标、不改变绑定。可选 `--decision <path>` 为人签 `choice=keep` 决定，把当前任务批准触碰面内 WIP 记进 `handoff.wip`（保留进度并释放后续推进边界）。恢复实例用 `run resume`——**它默认一并恢复本次暂停的当前任务**；只有 `--keep-task-paused`（或任务是被单独 `task-pause` 暂停的）才另跑 `task-resume`。
- `run resume`：清实例 `paused` 并记录依据；**默认连同一并恢复由 `run pause` 暂停的当前任务**（判据是 `pause_reason.by=run.pause` 且指向本实例），人单独暂停的任务不动；`--keep-task-paused` 保留原两步语义；不动游标。实例异常收场走 `run terminate`。
- `run finish`：所有必需步骤 satisfied、任务正常归档、无未处置 WIP 后写终态；结案主决定授权提交整个固定记录组（`--decision` 给出显式 `choice=commit` 条目时作**范围限制**：只提交其覆盖的记录组路径，缺必需路径停在 `persist_pending`），按内容身份提交并核持久化（先用 `run finish --draft` 只读取 `facts.records`）；提交失败返回 `WF_PERSISTENCE_FAILED` 并透出错误，不以 pass 收口。异常终止用 `run terminate --plan`（人给的逐任务处置），空计划合法。

## `run advance` 的 facts 对照（唯一定义位）

`run advance` 每次只做一件确定的事，并把**判断留给你**。先读 `facts`，再决定下一步：

| `facts` | 含义 | 你该做什么 |
|---|---|---|
| 有 `task`、无 `waiting` | 首达该任务步骤，已建任务（`run_id`=本实例、顺序前置=上一个未略过 task 步骤的任务），游标指向它 | 在那个任务上走四阶段（Plan→批准→开工→Check→Finish→由人归档）。**实例不代批准、不代归档** |
| `waiting: true` | 当前步骤的任务还没正常归档（含"还在做"与"异常归档"两种，异常归档会另报 `WF_SEMANTIC_DECISION`） | 回到那个任务推进；**任务还没归档时**异常处置是确认放弃范围与逐项去向（保留/反向修正/具名承接），写 `choice=放弃` 停止决定 + `--disposition`，交 `task-abandon`；**任务已异常归档后**：若它是被替换任务且仍有记录组未入库（`pending_records` 可见、`resume` 指向 `task-replace --task <T>`），先重入该 `task-replace` 只补旧任务记录组；没有继任者的直接异常归档实例层只剩 `run terminate` 逐任务处置——不要再对已归档任务跑 `task-abandon` 或 `task-replace` 新替换，也不要靠再 advance 一次绕过 |
| `skipped: true` | 该步骤已略过：`decision_source=creation` 表示复用创建时的表态，`decision` 表示按 `skip.decision_point` 的答复 | 继续 `advance`；若你认为这个决定此时不成立（条件变了），回人确认，不要自己改记录 |
| 需回答判点（deferred） | 可略步骤创建时未表态，`advance` 要求 `skip.decision_point` 的答复 | 由人回答该判点：首项=本次略过，其他声明选项=执行；**按判点 id 作答，不要按步骤 id 作答**，并带实例绑定（subject 含 run id 或 `object_digest=run:<id>`） |
| `answer: <choice>` | human 步骤的答复已记录 | 继续 `advance`；答复内容由人给，不要代答 |
| `settled: <step>` | 上一任务已正常归档且持久化可核，该步骤记 `satisfied` | 继续 `advance` 推进下一步 |
| `WF_DEPENDENCY_UNMET` | 顺序前置（上一个未略过 task 步骤的任务）尚未正常归档 | 先把那个任务做完并归档；不要删边绕过，也不要把异常归档当满足 |
| `WF_OUTPUT_MISSING` | 该步骤声明的必需产物还没落盘（`facts.missing` 给路径） | 按路径产出后重跑归档/推进；不改定义就不要绕过；不再需要该实例才 `run terminate` |
| 所有步骤都有结果 | 实例的业务步骤都记了结果 | 正常结束走 `run finish`，异常终止走 `run terminate`（均已交付）；不要用 `advance` 反复试探。`run finish` 的结案主决定即授权固定记录组（`--decision` 可省，不必另要一份 `commit` 授权）；**只有要限制提交范围**时才用显式 `choice=commit` 条目（可选的路径范围限制）。需要只读查看记录组时用 `run finish --draft`（`facts.records`）；`persist_pending` 只在缺件/内容不符/显式范围未覆盖必需路径等真实缺口时出现，按 `facts` 的缺口分类补齐 |

**你负责的判断**：某步骤的产物够不够用、能不能记"复用"（机制目前不生成复用事实，需要你自己在任务里核）、
某个可略步骤的判点条件是否成立（机制只核判点/选项与实例绑定，条件本身由人判断）、当前任务的缺口是否该回 Plan。
