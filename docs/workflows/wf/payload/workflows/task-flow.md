# 任务流程（task-flow）

> 单个任务的四阶段：Plan → Execute → Check → Finish。步骤标 `[required · once|repeatable]`，
> required 不允许附理由跳过；**`control.*` 标题里的 `[record]` 只表示留痕建议，不参与任何门禁、缺了不阻断写入**（见 session-flow），不要把它当开工/归档前置。once 只在产物仍有效且完成判据满足时复用。
> 本文件是发行资产（随升级覆盖，本地修改按偏离保护）；enforcement 行登记每步的执行/检查面。

## 一、任务级 required 步骤

### task.plan-approved [required · once]

- 时点：Plan 末（before_execute）
- enforcement: `wflib/tasks.py::cmd_task_approve`（处理器）＋ `wflib/gates.py::verify_step`（核验）
- 动作：人批准当前规划的机读块、复杂度与 TDD 取值；入口提取 PRD 的 `plan-q-<n>` 问题全集并核批答覆盖。批量作答用 `--plan-answers <文件>`（对象含 `prd_digest`，空 choice/旧 PRD 拒绝）；纯行尾/机读块 JSON 空白/键序/进度勾选变化可用 `--normalize-equivalent` 接等价链，不重复人批。
- 出口：版本不符、批准缺失或问题未答 → `WF_APPROVAL_MISSING` / `WF_SEMANTIC_DECISION`，回 Plan 重批。

### task.spec-loaded [required · repeatable]

- 时点：`before_execute`（开工前完成一期）。Check 与 Finish 是对**当前读到的内容**重核（版本/哈希/是否完整），不新开期次、不另建「Check 必须再读一次」的回执。
- enforcement: `wflib/cli.py::cmd_spec`（写读取留痕侧车，按 `--task`/`--run` 对象键归属）＋ `wflib/tasks.py::spec_loaded_fact`（核验全文与版本）
- 动作：按策展清单逐文件读取正文；日志/摘要不算完整读取。多份一起读时用 `spec --files` 走预算总量
  （截断条目只给索引/短提醒，并按 `complete=false` 留痕；依赖前逐个 `--file` 读全）。开工前也可用 `spec --matched` 按批准触碰面
  一次读全命中规则并留痕（入口回显 matched/unparsed），避免逐条漏读。
- **读取留痕核什么（唯一口径）**：回执只证明「本次读取完整交付了正文，且交付版本与当前文件一致」，
  不证明「模型还记得」。留痕按对象键（`--task`/`--run` → `task:<id>`/`run:<id>`）归属、跨宿主会话共用——
  机制分不清宿主会话（已声明边界），换宿主会话不自动失效。**上下文压缩/摘要重建后按动作重读**：
  对当前步骤要依赖的每条规则重新 `spec --file` 读正文；不要用「我还记得」作为跳过依据。
  摘要不变不构成"我还记得全文"的证据（2026-12-02 盲审 #6；r3 改为可执行动作）。
- 判定表（机制只核可稳定核实的事实；开工与 Check 的分工不同，见各行）：
  - 正文被预算截断（回执 `complete=false`）→ 阻断（开工与 Check），逐个 `--file` 读全后重试；
    同一版本此前已完整交付过的条目，后来的截断读取不降级门禁凭据（门禁问的是
    「这个版本完整读过没有」，不是「最近一次读全没有」）；文件变了（摘要变）才按新条目计；
  - 留痕版本与当前文件不符（摘要不一致）→ 阻断，重读；
  - 元数据不可解析：**已策展条目 → Check 阻断**（`path_problems` 列出；`task-check` 入口还有
    策展清单预检）；**开工只作 warning**（`facts.spec_unparsed`，开工是提示面、Check 是执法面）；
    `spec --matched` 对任何不可解析条目直接拒绝（否则它们既不参与策展也无法被读全）；
    未策展且交付路径未命中的条目 → 只提示（warning），不阻断；
  - 命中但当前对象键下没有读取记录 → `unread` 事实（`facts.spec.unread`），**不阻断**——读不读是 AI 的判断指引；
  - 已读但到期/`extracted` → 事实面，不阻断，交 Finish 人判（`spec_stale`）；
  - 回执文件损坏（非法 JSON 或形状不对）或写入失败 → 按"没有回执"处理（侧车是可丢弃
    运行态）：重读即自愈，不放大为读取/开工/Check 的阻断。
- 项目存在规则 spec 但本任务无相关规则时：开工入口按批准触碰面用与 Check 相同的匹配重算；**通配段只推迟它自己尚未确定的路径**：触碰面里有具体路径且已命中规则时，机制把命中登记为策展事实（`curation` 条目带 `auto: true`，`facts.curation_matched` 可见），开工只核**读全与版本**；只有"含通配段且无具体命中"才不记 none、不阻塞（`facts.deferred=wildcard`，判定推迟到 Check 的实际交付路径）；Check 无实际命中不阻断，有命中再逐条 `task-curate`。无通配且无命中才自动记 `curation_declared_none`（`purpose` 标 `auto`，`facts.curation_default` 可见）。
  命中只表示**必须读**，不等于规则适用：读全正文后判断不适用可经 `task-curate --spec <路径> --purpose "已读，不适用"` 覆写 purpose，但不跳读取；空策展不再真空通过。
  开工 facts 的 `spec.matched` 列出命中、`spec.unread` 列出**当前对象键下尚未读全**的命中（**事实，不阻断**——读不读是 AI 的判断指引）；纯通配命中推迟到 Check——按实际交付路径收敛后，命中且读全的规则由机制登记（`unread` 同样只作事实回显；prepare/定稿重读记录后按同一集合重放）；重新批准时按新面收回不再命中的自动条目；replan/同批 replan 会清除旧的
  `none` 声明（触碰面已变化）。
  **已读但到期/`extracted` 的条目是事实面**：依赖它就先核实（`spec-update` 更新 `verified_at` 并给证据），
  否则在 purpose 写「依赖但未核实」及原因；Check 不因这类条目阻断，Finish 人判时在归档预览的 `spec_stale`
  里可见（设计稿 §6.4）。`--none` 只覆盖“无相关规则”，不覆盖机制算出的命中。
- 出口：截断、版本不符、Check 核到已策展条目元数据不可解析、**有具体命中而本任务未策展**、或 `--none` 与已算出的命中冲突 → `WF_SPEC_INCOMPLETE`（Check 的覆盖核对逐条列出规则名），按判定表处置后重跑；**只是"没读"不再阻断**（`spec.unread` 是事实，见上）；开工对元数据不可解析只提示、不阻断（Check 执法）；计划触碰面无具体命中时由 Check 按实际交付路径复核，不要求先声明 `--none`。

### task.work-satisfied [required · once]

- 时点：进入 Check 前（before_check）
- enforcement: `wflib/tasks.py::work_satisfied_fact`（核验）＋ `cmd_task_check` 在同一 action 内写 completed 回执
- 动作：声明的必需用户动作已答复，且工作区里至少有一个实际产物（或已有成果复用 `execution.reuse`：路径在批准触碰面内、当前存在且摘要匹配；或纯删除/改名/返工谱系成立）；**完整度与验收不在这里判**——由 Check 按批准验收项与验证逐条核。零触碰面的纯调查任务以**已批准规划的验收项**为可观察成果（Check 逐条给结论）。
  其他受控 wf 任务已提交到本任务批准触碰面的路径同样算可观察成果（`mode=committed_by_other_task`；Check 的 `other_task_commits` 列出提交与路径）：同一文件、双方都在途时先归档方提交整文件，后归档方不因交付集里少了这条路径而停在这里；验收仍由 Check 判。
- 出口：交付物缺失或用户动作未答 → `WF_CHECK_FAILED` / `WF_SEMANTIC_DECISION`。

### task.check-passed [required · repeatable]

- 时点：归档前（before_archive）
- enforcement: `wflib/check.py::run_check_scope` / `run_check_execute` / `run_check_finish`（执行三段）＋ `wflib/gates.py::verify_step`（锚点核验）
- 动作：固定五步：范围核对 → 验证就绪 → 实际执行 → 双轴内部审查（判断指引见 `wf-code-review`）→ 写结果与指纹。
  验收项结论的来源按**是否挂验证 id** 分两档：挂了 `verification_ids` 的按这些验证的实际结果自动判（绿/红/输入缺失），**不需要 `--accept`**；只有空 `verification_ids` 的直接验收项才要人给 `--accept <id> --conclusion <passed|failed>`（绑定人看过的交付摘要）。可两段式：`--prepare` 只跑 argv 验证并存证（不要求 notes；manual 项延后），写好 notes 后 `--finalize --review-notes` 在**同一锚点/内容**下复用，不重跑；锚点/内容变即 `WF_CHECK_STALE`（人工验证在定稿按当前答复重算，不复用准备时的 not_run）。已有成果用 `--reuse <文件>` 登记。
- 事实面（不阻断，当步可见）：`verification_inputs.uncommitted` 列出**已声明**验证输入里未提交的部分——它们不一定随交付提交，别把这次绿当成交付提交可复现；确实依赖就把它纳入交付（批准触碰面 + 提交授权），或在没有它的条件下重跑相关验证。未声明的输入（导入模块、被忽略 fixture）不在覆盖面，空列表不证明可独立复现。`verification_inputs.missing` 列出已声明却不在工作树的输入：验证可能已回退默认样本或跳过用例，这次绿还能支撑哪些验收由你判断。`debug_repeat.pending` 是同一验证项反复失败越过诊断阈值的事实，根因是否相同、是否值得复盘由 AI 判断（判断为同一问题时 `task-retrospect`）。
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
- 动作：当前对象有一份或多份审查报告，审查者**建议**与实施不同（人数、是否换了另一个 agent/CLI、署名是否与实施 CLI 相同都靠人自觉，只作 `facts.advisory`，不是完成条件）；机制只核报告有效性：结构/锚点/摘要/关闭证据/主会话复核，且锚点与当前 Check 一致。**报告是辅助证据**：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；不打补丁、不引入新问题、不遗留；blocking 的 `verified` 关闭须带自己的执行/产物证据（`v:`/`p:`/`d:`；误报/重分类走 `disputed`），报告陈述、验收项与判断记录不能单独关闭。
- 出口：报告缺失或输入不成立/锚点失配 → `WF_REVIEW_INVALID`；环境不足 → `WF_REVIEW_UNAVAILABLE`；审查给出的正当不通过 → `WF_REVIEW_FAILED`。

### task.knowledge-disposed [required · once]

- 时点：归档前（before_archive）
- enforcement: `wflib/tasks.py::cmd_task_knowledge`（写入）＋ `wflib/gates.py::verify_step`（核验）
- 动作：知识处置留痕：`no-update` 或 `updated`；curation 显式存在（允许为空数组）。
  Check 收尾无知识提议（未写 knowledge、changes 为空、且无实际知识变更记录
  `knowledge_activity`）时自动记 `no-update`（`default=no-proposals`，`task-check` 的
  `facts.knowledge_default` 可见，不按复杂度分流）；有提议或执行过 `spec-update` 仍走 `task-knowledge`。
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

> **本节的 `control.*` 步骤不进 gate，缺了不阻断任何写入**（详见 `session-flow`）。AI 日常阅读
> 只需第一部分的 required 步骤；需要核对某个控制步骤的 enforcement 面时，查
> `.wf/workflows/control-flow.md`（机制说明，不是判断指引）。

