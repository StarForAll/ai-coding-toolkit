# 任务流程（task-flow）

> 单个任务的四阶段：Plan → Execute → Check → Finish。步骤标 `[required · once|repeatable]`，
> required 不允许附理由跳过；**`control.*` 标题里的 `[required]` 只表示留痕义务，不参与任何门禁、缺了不阻断写入**（见 session-flow），不要把它当开工/归档前置。once 只在产物仍有效且完成判据满足时复用。
> 本文件是发行资产（随升级覆盖，本地修改按偏离保护）；enforcement 行登记每步的执行/检查面。

## 一、任务级 required 步骤

### task.plan-approved [required · once]

- 时点：Plan 末（before_execute）
- enforcement: `wflib/tasks.py::cmd_task_approve`（处理器）＋ `wflib/gates.py::verify_step`（核验）
- 动作：人批准当前规划的机读块、复杂度与 TDD 取值；入口提取 PRD 的 `plan-q-<n>` 问题全集并核批答覆盖。批量作答用 `--plan-answers <文件>`（对象含 `prd_digest`，空 choice/旧 PRD 拒绝）；纯行尾/机读块 JSON 空白/键序/进度勾选变化可用 `--normalize-equivalent` 接等价链，不重复人批。
- 出口：版本不符、批准缺失或问题未答 → `WF_APPROVAL_MISSING` / `WF_SEMANTIC_DECISION`，回 Plan 重批。

### task.spec-loaded [required · repeatable]

- 时点：`before_execute`（开工前完成一期）。Check 与 Finish 是对**当前读到的内容**重核（版本/哈希/是否完整），不新开期次、不另建「Check 必须再读一次」的回执。
- enforcement: `wflib/cli.py::cmd_spec`（写本会话读取侧车）＋ `wflib/tasks.py::spec_loaded_fact`（核验全文与版本）
- 动作：按策展清单逐文件读取正文；日志/摘要不算完整读取。多份一起读时用 `spec --files` 走预算总量
  （截断条目只给索引/短提醒，依赖前逐个 `--file` 读全）。
- **上下文压缩/摘要重建后按动作重读**：读取留痕只能核"本会话读过这个版本"（会话标识 + 文件摘要），
  核不到正文是否还在当前模型上下文里。压缩后或新会话接续时，对当前步骤要依赖的每条规则重新
  `spec --file` 读正文；不要用「我还记得」作为跳过依据。摘要不变不构成"我还记得全文"的证据
  （2026-12-02 盲审 #6；r3 改为可执行动作）。
- 项目存在规则 spec 但本任务无相关规则时：开工入口按批准触碰面用与 Check 相同的匹配重算；**通配段只推迟它自己尚未确定的路径**：触碰面里有具体路径且已命中规则时，开工按 `WF_SPEC_INCOMPLETE` 要求先策展/读全；只有"含通配段且无具体命中"才不记 none、不阻塞（`facts.deferred=wildcard`，判定推迟到 Check 的实际交付路径）；Check 无实际命中不阻断，有命中再逐条 `task-curate`。无通配且无命中才自动记 `curation_declared_none`（`purpose` 标 `auto`，`facts.curation_default` 可见）。
  有命中的规则仍须逐条记录：单条 `task-curate --spec <路径>`，多条可用 `--specs <p1,p2,...>` 一次登记（同一 purpose；仍须逐条 `spec --file` 读正文）；空策展不再真空通过。命中只表示**必须读并记录**，不等于规则适用：读后可在 purpose 写“已读，不适用”，但不得跳过读取。
  开工 facts 的 `spec.matched` 列出命中：**具体路径命中且未读/未策展时开工阻断**（纯通配命中不阻断、推迟到 Check 逐条拦）；replan/同批 replan 会清除旧的
  `none` 声明（触碰面已变化）。
  **已读但到期/`extracted` 的条目是事实面**：依赖它就先核实（`spec-update` 更新 `verified_at` 并给证据），
  否则在 purpose 写「依赖但未核实」及原因；Check 不因这类条目阻断，Finish 人判时在归档预览的 `spec_stale`
  里可见（设计稿 §6.4）。`--none` 只覆盖“无相关规则”，不覆盖机制算出的命中。
- 出口：正文未完整读取或哈希不符 → `WF_SPEC_INCOMPLETE`，分批读全后重试；宿主会话标识变化后必须重读（同一 OS 会话内无法区分时共用读取留痕，见 §1.3 已声明边界）。有规则 spec 而本任务未策展也未声明 none、或 `--none` 与已算出的命中冲突 → 同为 `WF_SPEC_INCOMPLETE`（Check 的覆盖核对逐条列出规则名），按 facts 补 `task-curate --none --purpose <依据>` 或 `task-curate --spec <路径>` 后重跑。

### task.work-satisfied [required · once]

- 时点：进入 Check 前（before_check）
- enforcement: `wflib/tasks.py::work_satisfied_fact`（核验）＋ `cmd_task_check` 在同一 action 内写 completed 回执
- 动作：声明的必需用户动作已答复，且工作区里至少有一个实际产物（或已有成果复用 `execution.reuse`：路径在批准触碰面内、当前存在且摘要匹配；或纯删除/改名/返工谱系成立）；**完整度与验收不在这里判**——由 Check 按批准验收项与验证逐条核。零触碰面的纯调查任务以**已批准规划的验收项**为可观察成果（Check 逐条给结论）。
- 出口：交付物缺失或用户动作未答 → `WF_CHECK_FAILED` / `WF_SEMANTIC_DECISION`。

### task.check-passed [required · repeatable]

- 时点：归档前（before_archive）
- enforcement: `wflib/check.py::run_check_scope` / `run_check_execute` / `run_check_finish`（执行三段）＋ `wflib/gates.py::verify_step`（锚点核验）
- 动作：固定五步：范围核对 → 验证就绪 → 实际执行 → 双轴内部审查（判断指引见 `wf-code-review`）→ 写结果与指纹。可两段式：`--prepare` 只跑 argv 验证并存证（不要求 notes；manual 项延后），写好 notes 后 `--finalize --review-notes` 在**同一锚点/内容**下复用，不重跑；锚点/内容变即 `WF_CHECK_STALE`（人工验证在定稿按当前答复重算，不复用准备时的 not_run）。已有成果用 `--reuse <文件>` 登记。
- 出口：范围越界 `WF_SCOPE_VIOLATION`；检查失败 `WF_CHECK_FAILED`；对象变化 `WF_CHECK_STALE`。

### task.tdd-verified [required · repeatable]

- 时点：归档前（before_archive，仅 TDD 开启时适用）
- enforcement: `wflib/check.py::tdd_evidence_problem`（核验）＋ `wflib/gates.py::verify_step`（门禁重核；红绿与适用性判断见 `wf-tdd`）
- 动作：红运行须是**同一 `verification_id`** 的历史失败运行、绿运行须是本次通过运行（两段引用各自指向真实运行）；
  文档/调查类对象按批准规划里的 `tdd_applicability`（`docs`/`investigation`）以独立可观察验证代替红绿。
- 出口：开关开启而缺证据、或红绿跨验证项拼凑 → `WF_CHECK_FAILED`，不得以其余检查通过顶替。

### task.review-passed [required · repeatable]

- 时点：归档前（before_archive，仅复杂任务适用）
- enforcement: `wflib/review.py::decide`（判定）＋ `wflib/gates.py::verify_step`（核验结果与当前 check 绑定）
- 动作：当前对象有两个与实施 CLI 不同、彼此也不同的审查 CLI 报告（机制只核报告名称/差异，实际审查质量由人承担），或单 reviewer + 人签残余风险接受（留痕降级、不默认）；锚点与当前 Check 一致。
- 出口：报告缺失/身份或人数不合格/锚点失配 → `WF_REVIEW_INVALID`；环境不足 → `WF_REVIEW_UNAVAILABLE`；审查给出的正当不通过 → `WF_REVIEW_FAILED`。

### task.knowledge-disposed [required · once]

- 时点：归档前（before_archive）
- enforcement: `wflib/tasks.py::cmd_task_knowledge`（写入）＋ `wflib/gates.py::verify_step`（核验）
- 动作：知识处置留痕：`no-update` 或 `updated`；curation 显式存在（允许为空数组）。
  轻量任务 Check 收尾无知识提议（未写 knowledge、changes 为空、且无实际知识变更记录
  `knowledge_activity`）时自动记 `no-update`（`default=light-no-proposals`，`task-check` 的
  `facts.knowledge_default` 可见）；有提议、执行过 `spec-update` 或复杂任务仍走 `task-knowledge`。
  `spec-update` 会清除自动 `no-update`（含 Finish 期变更回 Check）；`task-knowledge --decision updated`
  可省略 `--changes`，从已记录的 `knowledge_activity` 派生变更集合。
- 出口：缺处置记录 → `WF_ACTION_INCOMPLETE`（AI 在授权内补 `task-knowledge`）；字段缺失 → `WF_RECORD_INVALID`。

### task.retrospective-done [required · once]

- 时点：归档前（before_archive，仅存在触发事实时适用）
- enforcement: `wflib/tasks.py::cmd_task_retrospect`（写入）＋ `wflib/gates.py::retrospective_triggers`（触发集合重建）
- 动作：复盘结论覆盖当前触发集合（返工、审查失败、已确认的重复调试；调试判重与诊断指引见 `wf-diagnosing-bugs`）。
- 出口：触发事实未被覆盖 → `WF_SEMANTIC_DECISION`；复盘后新增事实形成新期次。

### task.changes-persisted [required · repeatable]

- 时点：归档前（before_archive）
- enforcement: `wflib/tasks.py::changes_persisted_fact`（核验）＋ `cmd_archive` 的授权提交
- 动作：本任务交付按授权提交，工作区无本任务未处理改动；外来改动未被捎带。
- 出口：无授权 `WF_COMMIT_NOT_AUTHORIZED`；已授权但归档尚未执行 → `WF_ACTION_INCOMPLETE`（`fulfilled_by=archive_commit`：归档会提交，不要先手工提交）；提交失败 `WF_PERSISTENCE_FAILED`；WIP 未处置 `WF_WIP_UNRESOLVED`。

### task.archived [required · once]

- 时点：归档后（after_archive）
- enforcement: `wflib/tasks.py::cmd_archive` 的提交后只读后置派生
- 动作：归档终态、目录移动与归档提交可核；不要求也不追加回执行记录。
- 出口：不可核 → `WF_PERSISTENCE_FAILED`；只报告事实，不重启已归档任务。

## 二、控制步骤（scope=control，due=operation_end）

### control.task.create [required · repeatable]

- 时点：task-new 动作结束
- enforcement: `wflib/tasks.py::cmd_task_new`（会话侧车单一 task.create 父动作）
- 动作：创建任务规划记录：目录防撞、写记录与首次绑定成组完成。
  普通任务在**创建时**就核自举前置（项目配置与活基线已存在）；缺前置只能在创建 `initialize`/`bootstrap`
  任务前拦，不能等开工——那时会话已绑定这个不可开工对象，出口（另建 initialize 任务）在本会话不可执行。
- 出口：目标占用 → `WF_TARGET_COLLISION`；记录不可解析 → `WF_RECORD_INVALID`；
  普通任务缺基线/配置 → `WF_CAPABILITY_UNAVAILABLE`（出口指向 `--kind initialize|bootstrap`）。
  多会话并行是常态（2026-12-04 人裁）：建控制记录与开工都**不**按其他对象的保留 WIP 阻断，
  本任务只按自己的批准触碰面核对。

### control.task.transition [required · repeatable]

- 时点：每次状态/阶段迁移结束
- enforcement: `wflib/tasks.py::cmd_task_start` / `cmd_task_replan` / `cmd_task_resume`
- 动作：迁移到 Execute 或 Plan；首次开工写 `entry_snapshot` 与 `baseline_head`，再入保留原基线。
- 出口：批准缺失 `WF_APPROVAL_MISSING`；门禁缺项按其码返回；越界 `WF_SCOPE_VIOLATION`。

### control.task.attribute [required · repeatable]

- 时点：归属裁决动作结束
- enforcement: `wflib/tasks.py::cmd_task_attribute`
- 动作：绑定该对象的会话按证据把未归属提交裁决给本任务（证据由入口按记录核对，不由 AI 自证；证据冲突或要改验收/承诺时才交人）；一个提交至多归属一个任务。
- 出口：提交不存在 → `WF_HISTORY_UNRESOLVED`；trailer 冲突 → `WF_SEMANTIC_DECISION`。

### control.task.quarantine [required · repeatable]

- 时点：把开工后新出现、未跟踪、不在批准触碰面的临时路径移出工作区后
- enforcement: `wflib/tasks.py::cmd_task_quarantine`
- 动作：移动到 `.wf/.runtime/quarantine/<时间>/`（移动不是删除，文件保留、可恢复）；随后重跑 Check。
- 出口：路径已跟踪/开工前已存在/在批准触碰面内 → `WF_RECORD_INVALID`；有交付价值的走扩面/排除。

### control.task.isolate [required · repeatable]

- 时点：任务因**框架缺陷**无法完成、进入可恢复隔离态或解除隔离后
- enforcement: `wflib/tasks.py::cmd_task_isolate`
- 动作：写/清 `task.isolated` 标记（`status` 仍为 `in_progress`，**不是终态**）。
  进入需三要素齐备：阻塞源证据（指名的框架对象 + 症状）、偏离补丁已导出到**项目树外**、人的决定
  `choice=隔离`；解除用 `--release --decision`（人签 `choice=解除隔离`）。
- 出口：缺证据/补丁在项目内/无决定 → `WF_SEMANTIC_DECISION` 或 `WF_PATH_INVALID`；
  隔离态下正常归档 → `WF_SEMANTIC_DECISION`（两个出口：解除隔离后按正常流程，或 `task-abandon` 异常归档）。
  修框架仍走 `export-deviations → 源仓库 → 发版 → upgrade`，本步骤**不**放开框架资产写入。

### control.baseline.apply [required · repeatable]

- 时点：基线/配置成组应用结束
- enforcement: `wflib/tasks.py::cmd_baseline_apply`
- 动作：按人审提案成组写活文件与配置；应用后重新核验检查有效性。
- 出口：提案缺项 → `WF_SEMANTIC_DECISION`；路径越界 → `WF_PATH_INVALID` / `WF_SCOPE_UNRESOLVED`。

### control.task.retrospect [required · repeatable]

- 时点：复盘记录结束
- enforcement: `wflib/tasks.py::cmd_task_retrospect`（同一 action 写 `task.retrospective` 与 completed 回执）
- 动作：记录触发事实引用、结论与是否必需；可选复盘记 `required=false`，不进入门禁。
- 出口：结论缺失 → `WF_SEMANTIC_DECISION`。

### control.task.check [required · repeatable]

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

### control.task.pause [required · repeatable]

- 时点：暂停动作结束
- enforcement: `wflib/tasks.py::cmd_task_pause`
- 动作：记暂停与待处理原因；不改变绑定。
- 出口：写权不再是前置（2026-12-04 人裁）：任何会话都能暂停/恢复自己绑定的对象；
  真正的出口是暂停态本身（`WF_SEMANTIC_DECISION`）与内容/前置已变（复评或回 Plan）。

### control.session.stop [required · repeatable]

- 时点：收工动作结束
- enforcement: `wflib/tasks.py::stop_work`
- 动作：人给一个去向（commit/keep/reverse/transfer）后记录真实 WIP 并暂停。
- 出口：去向未落实 → `WF_WORKSPACE_UNRESOLVED`；无提交授权 → `WF_COMMIT_NOT_AUTHORIZED`。

### control.task.archive [required · repeatable]

- 时点：归档动作结束（含提交步骤）
- enforcement: `wflib/tasks.py::cmd_archive`
- 动作：预检 → 写终态 → 移动目录 → 授权提交 → 只读核对；`persist_pending` 表示提交尚未完成。
  replan 后重开工会把本会话已写、未提交的交付记成 `preexisting`；归档时用 `--draft --include-preexisting` 接手（保护用户未提交工作，不是判错）。若只是验证命令/包标记的机械修正，入口提议的 complex 可用 `plan.downgrade` + 人签说明“验收语义未变”。
  提交前核另一个在途任务是否也把**同一路径**列为待交付（三重交集：本任务交付 ∩ 对方待交付 ∩ 对方批准面）：命中须由人用 `--accept-overlap --quote <人的原话>` 确认；不加宽到单边越面写入（对方 Check 的职责）；其他受控 wf 任务的提交只作 `other_task_commits` 事实，不按外部提交逐条取证。
- 出口：门禁未过按其码返回；碰撞 `WF_TARGET_COLLISION`；提交失败 `WF_PERSISTENCE_FAILED`；触碰面相交按 `touch_overlap` 事实由人/AI 判断。

### control.task.abandon [required · repeatable]

- 时点：单任务放弃动作结束
- enforcement: `wflib/tasks.py::cmd_task_abandon`
- 动作：保存停止决定与逐项去向后异常归档；未落实去向不结案。
- 出口：去向未落实 → `WF_WORKSPACE_UNRESOLVED`；只报告退出完成，不报告验收通过。
