# 任务流程（task-flow）

> 单个任务的四阶段：Plan → Execute → Check → Finish。步骤标 `[required · once|repeatable]`，
> required 不允许附理由跳过；**`control.*` 标题里的 `[record]` 只表示留痕建议，不参与任何门禁、缺了不阻断写入**（见 session-flow），不要把它当开工/归档前置。once 只在产物仍有效且完成判据满足时复用。
> 本文件是发行资产（随升级覆盖，本地修改按偏离保护）；enforcement 行登记每步的执行/检查面。

## 一、任务级 required 步骤

### task.plan-approved [required · once]

- 时点：Plan 末（before_execute）
- enforcement: `wflib/tasks.py::cmd_task_approve`（处理器）＋ `wflib/gates.py::verify_step`（核验）
- 动作：起草 PRD 时，可由 AI 用项目内可核观察（文件/摘要/命令输出）判断的验收项/验证项，直接在条目声明 `observation_allowed: true`（规划期 opt-in，不必等到 Check）。人批准当前规划的机读块；复杂度与 TDD 由 AI 按事实判断（只作可见性），plan-q 只作提问记录、不作批准阻断。纯行尾/机读块 JSON 空白/键序/进度勾选变化可用 `--normalize-equivalent` 接等价链，不重复人批。
- 出口：版本不符、批准缺失或问题未答 → `WF_APPROVAL_MISSING` / `WF_SEMANTIC_DECISION`，回 Plan 重批。

### task.spec-loaded [required · repeatable]

- 时点：`before_execute`（开工前完成一期）。Check 与 Finish 对**当前规则内容**重核（策展/哈希/可解析），不新开期次、不另建「Check 必须再读一次」的回执。
- enforcement: `wflib/cli.py::cmd_spec`（只读正文/命中）＋ `wflib/tasks.py::spec_loaded_fact`（策展、可解析、版本）
- 动作（AI 指引，不是机制回执）：按策展清单读取正文；日志/摘要不算完整读取。多份一起读时用 `spec --files` 走预算总量
  （截断条目只给索引/短提醒，依赖前逐个 `--file` 读全）。开工前也可用 `spec --matched` 按批准触碰面
  一次取命中（入口回显 matched/unparsed），避免逐条漏读。
- **机制核什么（唯一口径）**：命中规则必须**策展**；读取正文是 AI 的判断指引，`uncurated` 只作事实，
  不证明「模型还记得」，也不阻断。上下文压缩/摘要重建后按动作重读，是使用纪律，不是机制可核事实。
- 判定表（机制只核可稳定核实的事实；开工与 Check 的分工不同，见各行）：
  - 正文被预算截断 → 入口提示 `facts.truncated` 并给「逐个 `--file` 读全」的 next；截断不写成
    「完整读取」，也不作为通过凭据；
  - 已策展文件的当前内容与锚点记录不符（spec 哈希变）→ Check 阻断/重查；
  - 元数据不可解析：**命中本任务或已策展条目 → Check 阻断**（`path_problems` 列出；`task-check`
    入口还有策展清单预检）；**开工与 Check 共用同一规则有效性判据**：命中本任务或已策展条目的元数据不可解析阻断（无关条目只 warning，见 `facts.spec_unparsed`）；
    `spec --matched` 只对 `matches=true` 的元数据坏条目拒绝；无关条目列 `facts.unparsed` 警告；
  - **非法 glob 按条失效**：只作 `path_warnings` 提示，合法路径继续参与匹配；不因同一条规则里
    另一个坏条目前置阻断本任务；整段解析不可靠才整文件不可路由；
  - 命中但未策展 → `uncurated` 事实（`facts.spec.uncurated`），**不阻断**——读不读是 AI 的判断指引；
  - 已读但到期/`extracted` → 事实面，不阻断，交 Finish 人判（`spec_stale`）；
  - spec 只读正文、不留回执：规则有效性只核上方策展/锚点/元数据各面。
- 项目存在规则 spec 但本任务无相关规则时：开工入口按批准触碰面用与 Check 相同的匹配重算；**通配段只推迟它自己尚未确定的路径**：触碰面里有具体路径且已命中规则时，机制把命中登记为策展事实（`curation` 条目带 `auto: true`，`facts.curation_matched` 可见），开工只核**策展与版本**；只有"含通配段且无具体命中"才不记 none、不阻塞（`facts.deferred=wildcard`，判定推迟到 Check 的实际交付路径）；Check 无实际命中不阻断，有命中自动登记策展。无通配且无命中才自动记 `curation_declared_none`（`purpose` 标 `auto`，`facts.curation_default` 可见）。
  命中只表示**必须策展**，不等于规则适用，也不等于机制能证明你读过：读取正文是 AI 的判断指引；读全正文后判断不适用可经 `task-curate --spec <路径> --purpose "已读，不适用"` 覆写 purpose。显式 `--none` 不豁免机制算出的命中核对。
  开工 facts 的 `spec.matched` 列出命中、`spec.uncurated` 列出**命中但尚未策展**的规则（**事实，不阻断**）；纯通配命中推迟到 Check——按实际交付路径收敛后，命中且已策展的规则由机制登记；重新批准时按新面收回不再命中的自动条目；replan/同批 replan 会清除旧的
  `none` 声明（触碰面已变化）。
  **已读但到期/`extracted` 的条目是事实面**：依赖它就先核实（`spec-update` 更新 `verified_at` 并给证据），
  否则在 purpose 写「依赖但未核实」及原因；Check 不因这类条目阻断，Finish 人判时在归档预览的 `spec_stale`
  里可见（设计稿 §6.4）。`--none` 只覆盖“无相关规则”，不覆盖机制算出的命中。
- 出口：截断提示未处理、已策展内容与锚点不符、Check 核到命中本任务或已策展条目的元数据不可解析、**显式 `--none` 与已算出的命中冲突** → `WF_SPEC_INCOMPLETE`（Check 的覆盖核对逐条列出规则名），按判定表处置后重跑；**只是"没读"不阻断**（`spec.uncurated` 是事实）；无关条目的元数据不可解析只提示（命中本任务或已策展条目在开工与 Check 都阻断）；计划触碰面无具体命中时由 Check 按实际交付路径复核，不要求先声明 `--none`。

### task.work-satisfied [required · once]

- 时点：进入 Check 前（before_check）
- enforcement: `wflib/tasks.py::work_satisfied_fact`（核验）＋ `cmd_task_check` 在同一 action 内写 completed 回执
- 动作：声明的必需用户动作已答复，且工作区里至少有一个实际产物（或已有成果复用 `execution.reuse`：路径在批准触碰面内、当前存在且摘要匹配；或纯删除/改名/返工谱系成立）；**完整度与验收不在这里判**——由 Check 按批准验收项与验证逐条核。零触碰面的纯调查任务以**已批准规划的验收项**为可观察成果（Check 逐条给结论）。
  其他受控 wf 任务已提交到本任务批准触碰面的路径同样算可观察成果（`mode=committed_by_other_task`；Check 的 `other_task_commits` 列出提交与路径）：同一文件、双方都在途时先归档方提交整文件，后归档方不因交付集里少了这条路径而停在这里；验收仍由 Check 判。
- 出口：交付物缺失 → `WF_CHECK_FAILED`；必需动作尚未完成 → `WF_ACTION_INCOMPLETE`；确待人裁的未决问题 → `WF_SEMANTIC_DECISION`。

### task.check-passed [required · repeatable]

- 时点：归档前（before_archive）
- enforcement: `wflib/check.py::run_check_scope` / `run_check_execute` / `run_check_finish`（执行三段）＋ `wflib/gates.py::verify_step`（锚点核验）
- 动作：固定步骤：范围核对 → 验证就绪 → 实际执行 → 写结果与指纹；双轴 notes 只作可选指引（`wf-code-review`）。
  验收项结论的来源按**是否挂验证 id** 分两档：挂了 `verification_ids` 的按这些验证的实际结果自动判（绿/红/输入缺失），**不需要直批**；只有空 `verification_ids` 的直接验收项才要人以 `--decision-draft`/`--decision` 给出结论（入口绑定人看过的交付摘要）；规划显式声明 `observation_allowed: true` 的项可用 `--decision` 的 `source=ai:observation` + `observation:{paths,digests}` 采纳 AI 可核观察，未声明仍只接受人签。可两段式：`--prepare` 只跑 argv 验证并存证（manual 项延后），`--finalize` 在**同一锚点/内容**下复用，不重跑；锚点/内容变即 `WF_CHECK_STALE`。已有成果用 `--reuse <文件>` 登记。notes 可选（复杂任务也不阻断）；验证结果是证据不是结论。
- 事实面（不阻断，当步可见）：`verification_inputs.uncommitted` 列出**已声明**验证输入里未提交的部分——它们不一定随交付提交，别把这次绿当成交付提交可复现；确实依赖就把它纳入交付（批准触碰面 + 提交授权），或在没有它的条件下重跑相关验证。未声明的输入（导入模块、共享源码、被忽略 fixture）不在覆盖面，空列表不证明可独立复现。`verification_inputs.missing` 列出已声明却不在工作树的输入：对应必要验证按 `input_problems` 判未通过（脚本回退默认样本或跳过用例的 exit 0 不算通过）；其他独立验证可以继续。已采信且绑定当前 Check/当前交付（锚点仍一致）的双轴自审结论（含 `standard`/`requirement` 的 `fail`/`undecided` 与 basis）在成功 facts 的 `internal_review` 与 status/ready/gate/收工摘要展示，只作事实、不改变通过判据；未采用/过期/形状错误/缺依据的 notes 只在 `review_notes_problem`；双轴缺省按未要求、轴字段问题只作事实且保留绑定有效的 TDD 证据，共同锚点或内容摘要失配时整份 notes（含 TDD 证据）不采用。`tdd_evidence` 数组逐条采信，不可采信条目记 `tdd` 未采信事实（含 `rejected` 索引与原因）；验收项显式声明 `requires_tdd_evidence: true` 时按已采信条目逐项核覆盖，未覆盖仍阻断；必需验收已覆盖时附加的无效/有效可选条目不否决 Check。AI 直接看失败轨迹判断是否重复试同一假设，需要时 `task-retrospect`。
- 出口：范围越界 `WF_SCOPE_VIOLATION`；检查失败 `WF_CHECK_FAILED`；对象变化 `WF_CHECK_STALE`。

### task.tdd-verified [required · repeatable]

- 时点：归档前（before_archive）
- enforcement: `wf-tdd` 原语；`tdd_scope`（批准规划的验收项显式 `requires_tdd_evidence: true` 时要求覆盖其验证 id 的红绿证据）
- 动作：只有验收项显式声明 `requires_tdd_evidence: true` 时才要求可采信的红→绿证据（红绿需逐项覆盖每条此类验收项引用的验证 id 之一），未覆盖或无已采信证据阻断 Check 与归档；只选择 TDD 策略（`plan.tdd=true`）或未声明该验收要求时不强制，可选记录，写了仍核引用，不可采信只记未采信事实、不阻断。`tdd_evidence` 为数组，每条覆盖一个验证项，可提交多条覆盖多条必要验收；逐条采信，必需验收已覆盖时附带的无效/有效可选条目只作事实、不否决。文档/调查类任务按独立可观察验证承担验收。

### task.review-passed [required · repeatable]

- 时点：归档前（before_archive，仅复杂任务适用）
- enforcement: `wflib/review.py::decide`（判定）＋ `wflib/gates.py::verify_step`（核验结果与当前 check 绑定）
- 动作：当前对象有一份或多份审查报告；建议另开独立 reviewer 会话（同一 CLI 新会话即可，人数/独立性只作 `facts.advisory`）。机制只核报告存在、task/round/check-anchor 匹配、finding 基本字段、blocking 引用存在、verdict 一致、主会话复核存在且不矛盾；未关闭 blocking 阻断归档。当前只保留报告/锚点/基本 finding/blocking/verdict/主会话复核。
- 出口：报告缺失或锚点失配 → `WF_REVIEW_INVALID`；审查给出的正当不通过 → `WF_REVIEW_FAILED`。

### task.knowledge-disposed [required · once]

- 时点：归档前（before_archive）
- enforcement: `wflib/tasks.py::cmd_task_knowledge`（写入）＋ `wflib/gates.py::verify_step`（核验）
- 动作：知识处置留痕：`no-update` 或 `updated`；curation 显式存在（允许为空数组）。
  Check 收尾无知识提议（未写 knowledge、changes 为空、且无实际知识变更记录
  `knowledge_activity`）时自动记 `no-update`（`default=no-proposals`，`task-check` 的
  `facts.knowledge_default` 可见，不按复杂度分流）；有提议或执行过 `spec-update` 仍走 `task-knowledge`。
  存在未完成的 `spec.update` 局部恢复计划时不得自动记 `no-update`；该计划不占用任务级 `pending_operation`、不阻断 Check/停止/暂停/恢复；归档预览会显示它，正式归档前须先沿回执恢复计划。若原归档业务已入库，按同一规范变更文件续做，重新 Check、登记知识处置并确认新归档草稿。
  `spec-update` 会清除自动 `no-update`（含 Finish 期变更回 Check）；`task-knowledge --decision updated`
  可省略 `--changes`，从已记录的 `knowledge_activity` 派生变更集合。
- 出口：缺处置记录 → `WF_ACTION_INCOMPLETE`（AI 在授权内补 `task-knowledge`）；字段缺失 → `WF_RECORD_INVALID`。

### task.retrospective-done [optional]

- 时点：任意；由 AI 按实际轨迹判断是否值得回看（有返工也不强制）。
- enforcement: `wflib/tasks.py::cmd_task_retrospect`（写入）＋ `wflib/gates.py::retrospective_triggers`（只读事实，不作门禁）。
- 动作：选择复盘时记录一条结论与必要引用；机械修复类返工可只写“不需要复盘 + 理由”，不要求长文或逐条覆盖。
- 出口：不阻断归档；复盘后新增事实形成新期次。

### task.archived [required · once]

- 时点：归档后（after_archive）
- enforcement: `wflib/tasks.py::cmd_archive` 的提交后只读后置派生
- 动作：归档终态、目录移动与归档提交可核；归档提交后核验本任务交付已按授权持久化
  （`changes_persisted_fact` 作为动作内后置，不再单独占一个 required 步骤：无授权
  `WF_COMMIT_NOT_AUTHORIZED`、未处置 WIP `WF_WIP_UNRESOLVED`、提交失败/回读不符
  `WF_PERSISTENCE_FAILED`；已发现的 changed/extra 未处置前不得正常完成，按 `commit_violation`/`facts.exits` 由人处置）；不要求也不追加回执行记录。
- 出口：不可核 → `WF_PERSISTENCE_FAILED`；只报告事实，不重启已归档任务。

## 二、控制步骤（scope=control，due=operation_end）

> **本节的 `control.*` 步骤不进 gate，缺了不阻断任何写入**（详见 `session-flow`）。AI 日常阅读
> 只需第一部分的 required 步骤；需要核对某个控制步骤的 enforcement 面时，查
> `.wf/workflows/control-flow.md`（机制说明，不是判断指引）。
