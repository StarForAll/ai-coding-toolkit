# 控制步骤（control-flow）

> 本文件是 `task-flow` 第二部分迁出的机制说明：`control.*` 步骤**不进 gate、缺了不阻断写入**，
> 只作事实留痕。AI 日常推进读 `task-flow` 的 required 步骤即可；本文件只在核对 enforcement 面时查。

## 二、控制步骤（scope=control，due=operation_end）

### control.task.create [record · repeatable]

- 时点：task-new 动作结束
- enforcement: `wflib/tasks.py::cmd_task_new`（对象侧车单一 task.create 父动作）
- 动作：创建任务规划记录：目录防撞、按请求身份幂等、写记录；不写共享绑定（没有 `bind` 命令）。
  普通任务在**创建时**就核自举前置（项目配置与活基线**已生效**：有覆盖两者的已批准 `baseline-apply` 且当前两文件摘要与其 `digests` 一致；在途自举任务尚未批准新提案但活文件未变时旧批准继续有效，活文件已偏离则阻断；不按在途自举任务的存在阻断无关任务）；缺前置只能在创建 `initialize`/`bootstrap`
  任务前拦，不能等开工——那时对象已存在但不可开工，出口是另建 initialize/bootstrap 任务（可在本会话直接建）。
- 出口：目标占用 → `WF_TARGET_COLLISION`；记录不可解析 → `WF_RECORD_INVALID`；
  普通任务缺基线/配置 → `WF_CAPABILITY_UNAVAILABLE`（出口指向 `--kind initialize|bootstrap`）。
  多会话并行是常态（2026-12-04 人裁）：建控制记录与开工都**不**按其他对象的保留 WIP 阻断，
  本任务只按自己的批准触碰面核对。

### control.task.transition [record · repeatable]

- 时点：每次状态/阶段迁移结束
- enforcement: `wflib/tasks.py::cmd_task_start` / `cmd_task_replan` / `cmd_task_resume`
- 动作：迁移到 Execute 或 Plan；首次开工写 `entry_snapshot` 与 `baseline_head`，再入保留原基线。
- 出口：批准缺失 `WF_APPROVAL_MISSING`；门禁缺项按其码返回；越界 `WF_SCOPE_VIOLATION`。

### control.task.attribute [record · repeatable]

- 时点：归属裁决动作结束
- enforcement: `wflib/tasks.py::cmd_task_attribute`
- 动作：按证据把未归属提交裁决给显式 `--task` 对象（证据由入口按记录核对，不由 AI 自证；证据冲突或要改验收/承诺时才交人）；**一个提交至多归属一个任务**——已被其他任务归属的提交拒绝并回显现归属，不并存两份裁决。
- 出口：提交不存在 → `WF_HISTORY_UNRESOLVED`；trailer 冲突或提交已被其他任务归属 → `WF_SEMANTIC_DECISION`（后者 facts 含 `owner_task`/`owner_dir` 与两条出口）。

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
- enforcement: `wflib/tasks.py::cmd_task_check`（五步由 `wflib/check.py::run_check_scope` / `run_check_execute` / `run_check_finish` 执行）
- 动作：写检查记录、指纹与回执；pass 时阶段进入 Finish。
  带 `execution.step` 的实例任务还要兑现该步骤的契约：必做动作须有 `--decision` 的
  `choice=done|waived`（subject 含动作 id）、步骤内人判点须有对应决定、定义声明的验证 id 须出现在
  已批准 `plan.verifications` 里；缺任何一项即停（出口见下）。
  另提供 `--run-verification <id>`：只跑一条已批准验证并记一次运行（`execution.verification_runs`），
  **不产生 Check 结论、不动 check/锚点**——供 TDD 的红证据消费，与 `--decision/--review-notes/--workspace-exclusion` 互斥。
- 出口：五步任一失败按其码返回，不写可 pass 的结果；契约未兑现 → `WF_SEMANTIC_DECISION`（列出缺哪类），
  单次运行只回报运行事实（退出码/日志/身份摘要），不据此判 pass。

### control.task.pause [record · repeatable]

- 时点：暂停动作结束
- enforcement: `wflib/tasks.py::cmd_task_pause`
- 动作：记暂停与待处理原因；不改变对象身份。未完成的业务操作（archive/stop/task-abandon）由任务记录里的独立操作计划 `pending_operation` 保存，暂停、恢复、状态查询与重新 Check 不会覆盖它（`task-pause`/`task-resume` 保留原动作，`task-check`/`archive`/`stop` 明确指向原恢复入口）。`spec-update` 的局部恢复计划独立保存在任务记录中，不进入任务级 `pending_operation`，不阻断 `task-check`/`stop`/暂停/恢复；归档预览会显示它，正式归档前必须先完成或经人明确放弃任务；同一变更重入时按预期后像跳过已完成步骤、前像才应用。恢复后同一决定仍消费首次固定内容并重新核实动态条件；需要改变内容或范围时，在副作用尚未落地前给出明确的新决定。
- 出口：写权不再是前置（2026-12-04 人裁；2026-12-05 写权退役）：任何会话带 `--task <id>` 都能暂停/恢复该对象，不需要先绑定；
  两个会话同时归档时，同一对象的记录读写与目录移动由对象级锁串行（项目级 `.wf-lock` 负责维护/跨对象排他；对象操作持共享锁），业务/记录提交由 git 自身串行且在锁外；
  撞上 git `index.lock` 时按 `WF_PERSISTENCE_FAILED` 幂等重入归档即可，不要删锁或手工提交。
  真正的出口是暂停态本身（`WF_SEMANTIC_DECISION`）与内容/前置已变（复评或回 Plan）。

### control.session.stop [record · repeatable]

- 时点：收工动作结束
- enforcement: `wflib/tasks.py::stop_work`
- 动作：人给收工选择（commit/keep/reverse/transfer）后记录真实 WIP 并暂停；一次可同时给提交子集与保留子集——每个 `choice=commit` 条目的 `subject` 是该条提交子集与内容绑定（逐次提交授权已退役，条目本身即去向授权），`choice=keep` 条目的 `subject` 是保留子集（`handoff.wip.paths` 记 keep 组）；顺序无关。单独 `reverse`/`transfer` 是整任务去向（记移交路径 + `resolved.evidence.transferred_to`）。两组不得重叠或遗漏。形状以 `wf help stop` 为准。
- 首次提交核对 `stop --draft` 中提交条目的 `subject` 和 `object_digest`。收到 `WF_PREVIEW_STALE` 时重新展示待提交内容并取得新授权。
- 出口：去向未落实/分组重叠或遗漏 → `WF_WORKSPACE_UNRESOLVED`；旧 WIP 未显式覆盖 → `WF_SEMANTIC_DECISION`；
  提交失败 → `WF_PERSISTENCE_FAILED`（`facts.stage=stop.wip`，按 `facts.exits` 重入同一 `stop`——提交按精确路径幂等）。
  同一决定重试只消费首次固定的内容身份：若 hook 改写了待提交内容并退回，恢复首次核过的原字节后重入，或由人给出新决定；只移除 hook、保留错误内容重放原决定会被拒，不会自动提交。暂停/恢复或其他普通动作不会让原决定重新绑定当前内容。
  若分支策略拒绝回退、错误提交留在历史，任务记录保存 `commit_failure`，后续 stop/archive/abandon 与实例推进都按 `inspect` 交人合法处置后重新核实，不自动消除；人合法处置并恢复授权/基线内容后，公开入口按当前 HEAD/Index/工作树重新核实，核实通过可继续推进，历史事实仍保留在记录里。
  成功出口是 `task-resume`（收工把任务置为暂停，恢复同一个对象）。`keep` 只适用于**批准触碰面内且归属明确**的路径：面外草稿不能靠 `keep` 留档，要么补进触碰面重新批准，要么按提交/另行处置。

### control.task.archive [record · repeatable]

- 时点：归档动作结束（含提交步骤）
- enforcement: `wflib/tasks.py::cmd_archive`
- 动作：预检与核对已展示决定 → 业务提交 → 写终态、移动目录与记录组提交 → 只读核对；`persist_pending` 表示提交尚未完成。首次应用与业务未落地重试都必须核对 `finish.object_digest` 是否仍对应当前 Check 锚点与固定提交内容（失败历史不赋予旧决定额外授权；输入变化重检后旧决定按 `WF_PREVIEW_STALE` 拒绝，须重新出草稿请人确认）。`finish` 的 `object_digest` 必须取 `archive --draft` 的预填值（缺/空/不符即拒，不得省略或手改）；逐次提交授权已退役，finish 决定绑定的 `commit_contents`（提交路径与内容身份）即授权提交；归档决定只接受 finish 条目（`commit` 条目已退役，给出即 `WF_RECORD_INVALID`）。业务段已真实落地后只执行剩余固定记录后置，不重复业务提交、不再要求当前业务内容重新通过；此时仅凭持久化事实即可用 `archive --task <id>` 续做（消费记录里的 `finish_decision`/`commit_grants`/固定计划与记录组，不依赖原临时草稿）。业务未落地时状态/`next` 明确给出所需材料：原归档决定文件 `--decision <原决定>` 或原草稿 `--from-draft <原草稿>`（`--quote`/`--source` 可选）。
  replan 后重入**沿用首次开工快照**，本任务已写、未提交的交付不会被记成 `preexisting`；只有开工前已存在且内容未变的面内路径才需要 `--include-preexisting`（会一并提交原有改动）。若只是验证命令/包标记的机械修正，入口提议的 complex 可用 `plan.downgrade` + 人签说明“验收语义未变”。
  提交前把另一个在途任务的**同一路径**待交付情况作为 `touch_overlap` 事实回显；不阻断归档，
  也不把单边越面写入当成冲突（那是对方 Check 的职责）。其他受控 wf 任务的提交只作
  `other_task_commits` 事实，不按外部提交逐条取证。
  **同一文件、双方都在途**（都没有未处置的 `stop --keep` 登记）时同样只作事实：先归档方按自己的
  交付集提交整文件，后归档方在 `task.work-satisfied` 以 `committed_by_other_task` 通过，Check 的
  `other_task_commits` 列出对方提交与路径；不因文件相交阻断任何一方。只有对方显式 `stop --keep`
  登记的路径（d 档）才要求先表态（排除/对方处置/人裁）。
- 出口：门禁未过按其码返回；碰撞 `WF_TARGET_COLLISION`；提交失败 `WF_PERSISTENCE_FAILED`（`facts.stage=archive.business|archive.record` 指明失败段、`facts.committed` 回显已落地的业务提交，按 `facts.exits` 重入同一 `archive` 续做——业务/记录提交都按精确路径幂等，不会重复；不要另开对象或手改记录）；触碰面相交按 `touch_overlap` 事实由人/AI 判断。
  首次归档在业务提交前固定操作计划（授权、路径、预期内容、日志证据、固定记录文件集合）：重试消费同一份计划，不按当前内容重算；只移除 hook、保留改写内容重放原决定会被拒。同一决定重试仍重新观察动态有效性（Check/审查/批准/必需产物/验证输入）：固定内容身份先于动态门禁核对，内容偏离报持久化失败，内容未变而动态条件失效则按对应码拒绝；业务段已真实落地时只补记录段，不重复业务提交。操作计划跨暂停/恢复/重新 Check 保留。若分支策略拒绝回退、违规提交留在历史，任务记录保存 `commit_failure`，原目录重入、干净克隆与实例 advance/finish 在未处置前保持违规与未完成，按 `inspect` 由人合法处置后重新核实，不自动消除；人恢复授权/基线内容并经当前内容核实后可继续，历史事实保留；合法历史整合只标来源证据不足，不误判越权。保存失败事实的第二笔提交若也失败，回执明确失败事实只在原工作区记录（`failure_fact_persisted=false`），HEAD 与干净克隆只能按来源证据不足表达边界，不伪造已证明违规。
  记录组提交前固定归档目录的**文件清单与内容身份**：`pre-commit` 等提交期间改写、追加或删除记录会让本次提交退回（HEAD 不前移、索引按提交前恢复，`facts.changed`/`facts.extra`/`facts.expected` 给出偏离路径与原身份）；恢复被核过的那份字节（可用 `expected` 的 blob 身份核对原内容）后重入，不要拿变化后的内容重试。默认 `check-logs/` 由 `.gitignore` 托管段排除，同内容重检新增日志不改变记录目录固定集合；若显式 `--include-check-logs` 固定的日志集合在重试期间发生变化（或旧记录含未被忽略的 check-logs 新文件），首次固定的 `archive_record_files` 不会默默扩大，旧决定按 `WF_RECORD_INVALID` 拒绝并给可执行出口——重新 `archive --draft` 生成新草稿、由人确认新决定（新草稿的新决定身份会固定当前记录集合），或恢复首次核过的原字节后重入；若再次应用的 `--include-check-logs` 日志由最后一条有效 Check 的 `evidence_ref` + `log_digest` 证明（缺失/改写/无摘要按持久化失败拒绝，未声明辅助文件与失败后新增的排序靠后目录不入库）。恢复只执行原授权的剩余动作：已有固定清单时不再重新扫描目录、不扩大集合，也不需要重新提供首次参数；业务段已落地时只核剩余固定记录后置（不因之后的正常业务变化要求重新提交业务段）。归档后 `archive_persisted` 也按 HEAD 重算 `task.json` 登记的记录组身份（新记录按 `archive_record_files` 逐文件精确比对）：缺失、新增或内容不符判不可核实（走 `inspect` 只读核对），`check-logs/` 下的未确认文件同样算新增；缺少 `archive_record_files` 的记录无法按当前 schema 核实，日志引用与摘要不足以替代记录组清单；干净克隆与工作树同一结论。所有实际提交入口（含 `stop` 与 `task-abandon`/复用的放弃路径）都必须有固定内容身份，pre-commit 改写/夹带会退回而非把错误内容留在历史。

### control.task.abandon [record · repeatable]

- 时点：单任务放弃动作结束
- enforcement: `wflib/tasks.py::cmd_task_abandon`
- 动作：保存停止决定与逐项去向后异常归档；未落实去向不结案。决定必须唯一绑定当前任务：首条 `choice=放弃` 必须带结构化 `task` 且等于当前任务（缺/指向别任务按 `WF_RECORD_INVALID` 拒绝，零业务变化）；`subject` 只是人读线索。`--disposition` 的每个待处置实际路径必须恰有一条去向（`commit|reverse|transfer|retain`；路径按仓库相对规范化，`./a` 与 `a` 是同一实际路径，重复/glob 重叠都拒绝），不得缺失去向；`commit` 去向由 disposition 本身授权：`--draft` 的 `disposition_draft` 带**预览时**的逐路径内容身份（`{preview_digest, contents, changes}`），正式入口只消费与核对这份身份并在首个副作用前按"提交/已落地/变化需重确认/消失需重确认"逐路径给结论，不得按当前工作树重新生成授权依据（逐次提交授权已退役；**commit 授权条目也已退役**：给出即 `WF_RECORD_INVALID`，内容身份只由去向承载）。决定以结构化 `task` 绑定对象（草稿预填，缺该字段即输入不成立）；`subject` 只是人读线索，可自由引用别的对象，不参与对象判定。同一路径同时给 `commit` 与 `retain`（或其它非 commit 去向）按 `WF_RECORD_INVALID` 拒绝，不产生业务提交或虚假保留记录。`disposition.pending` 非空时按未落实项在首个写入/提交前拒绝（零副作用）。允许部分路径 commit、其余明确 retain（或已实际反向/移交）的合法组合，且不强迫未提交路径一律提交。所有去向/授权/共享引用/固定记录文件/暂存冲突/归档目标碰撞在首个副作用前核完；相同业务语义经 `task-abandon`、`task-replace` 与 `run terminate` 共用同一实现与内容核验；`task-replace` 在创建继任者、重连下游或修改实例映射前先跑同一预检，未通过不建继任者、不改游标。
- 出口：错误对象决定/重复去向/提交与保留冲突 → `WF_RECORD_INVALID`；去向未覆盖或反向/承接尚未实际落实 → `WF_WORKSPACE_UNRESOLVED`；去向要求提交但授权未覆盖 → `WF_COMMIT_NOT_AUTHORIZED`（零提交、可补授权或改 retain 后重入）；授权摘要过期 → `WF_PREVIEW_STALE`；提交失败 → `WF_PERSISTENCE_FAILED`（`facts.stage=abandon.changes|abandon.record`，按 `facts.exits` 重入同一 `task-abandon` 续做；提交按精确路径幂等）；改动去向提交与 `stop` 的 commit 去向一样必须携带固定内容身份，pre-commit 改写/夹带时从分支退回、HEAD 不前移、索引恢复且不写完成状态；同一决定重放不自动提交被拒内容，恢复原字节或由人给新决定后才推进；操作计划跨暂停/恢复等普通动作保留。业务段已落地、只剩记录组时按回显续做（不重复业务提交）；业务未落地的重试需原决定与去向材料。分支策略拒绝回退时违规提交留在历史，任务记录保存 `commit_failure`，重入/克隆/实例推进不重新认定成功，按 `inspect` 人工处置后重新核实；人恢复授权/基线内容并经当前内容核实后可继续，历史事实保留；只报告退出完成，不报告验收通过。
