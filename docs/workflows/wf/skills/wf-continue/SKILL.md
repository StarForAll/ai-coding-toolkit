---
name: wf-continue
description: 当已绑定对象需要推进（继续/开工/Check/暂停/收工）时使用：批准规划、开工、Check、暂停/恢复、收工、策展、知识处置、复盘、归属裁决、审查记录。
disable-model-invocation: false
---

# wf-continue

> **判断指引**：实施期的归属与扩面判断见下节「实施期要自己判的几件事」；关闭证据见 `wf-repair-loop`；收工四项见 `wf-finish`。

已启用会话内的推进入口。先确认本会话已 `wf-start` 启用且绑定一致，再按当前状态路由。
门禁规则在 `.wf/workflows/task-flow.md` 与 `session-flow.md`，本 skill 只做路由。

**持续推进**：在现有授权与批准目标内，持续完成调查、实现、必要修复、验证与下一步准备，直到完成条件满足或出现需要人新增授权/改变承诺/明确人判的事项。不因一个 skill 段落结束、一条命令返回或一份报告读完而停下；也不要为“把所有建议做完”无限加轮。

## 路由

先跑 `status --short`（短视图）与 `status --json`：入口给出的是**位置、阻断事实与可用入口**（`position` / `next` / `exits`）；状态迁移的合法顺序只有一套，不要另推一套映射。`next` 的粒度是"当前阶段的下一个门禁入口"，不是"本回合唯一该做的事"——在 Execute 阶段里，诊断、实现、补测、核实建议都由你在既有授权内自决（见 §1.1 默认规则），只有越出授权、改变承诺或需要人判时才停。本表只列读完后要做的判断与失败出口；命令旗标与字段形状见 `wf help <命令>`。

| 判断场景 | 要判断什么（入口名只用于定位；状态与下一步以 `status`/`next` 为准） |
|---|---|
| 批准前（当前规划未批准） | 机检问题是否已清掉；PRD 机读块、复杂度与 TDD 的取值/理由（取批准骨架的 `complexity_proposal`/`tdd`）、（复杂任务）审查环境是否一次呈现给人。机器提议的分级是下限：发现未覆盖的复杂信号（对外契约、门禁/判定字段、记录 schema、范围扩张）要主动指出并建议重出草稿，最终由人确认。**复杂任务在批准前同时确认审查环境**：把可用**审查** CLI 写进批准决定的 `plan.review_environment`；优先两个异种，只有一个时走单 reviewer + 人签残余风险接受（见 `review-flow`/`wf help review-decide`），不是自动改轻量；完全不可用才暂停/异常归档。**不要等 Check 后才暴露**。 |
| 开工前（已批准未开工） | 批准 warnings 的 `tdd_source` 要不要告诉人（要记成人的选择或改值，补 `plan.tdd` 重批）。开工入口由 `next` 给。 |
| 实施期 | 是否在批准触碰面内；实例任务先看 `task.step_outputs` 的本步必需产物（`step_artifact` 已展开成实例专属落点），不要等归档预检才补。开工快照的 `preexisting_in_scope` 先按快照/提交/WIP 证据判归属：外来走排除声明，本任务交付就继续；只有证据冲突或要决定接管/排除/提交时才问人。读规则用 `spec` 单文件入口，多份用批量入口（截断再逐份读全）；索引/检查清单不算规则，不要 `task-curate`。单点面外扩展按 `wf help authorize` 记录后纳入交付；批量扩面/改验收口径回 Plan。改 `.gitignore`/依赖清单/锁文件/CI 等 K6⑤ 规则文件：先取得人的同意，改完立即 `authorize record`（内容摘要绑定，改后再改即失效）。 |
| Check | 双轴结论与依据够不够；人工验收/直接验收是否绑定人当时看到的交付内容（内容变了旧结论不沿用，入口按 `content_digest` 核）；重复调试的「同一问题/不同问题」是你在授权内的裁定。实例任务的步骤契约（必做动作/人判点/声明验证）也在这里兑现。要留一次针对性红测用 `--run-verification`（不产生 Check 结论）。字段形状见 `wf help task-check`；人工验证/直接验收先用 `--decision-draft` 取预填骨架，双轴用 `--review-notes-draft --out notes.json` 直接落盘（notes 放任务目录，相对任务目录解析；锚点由入口预填，不手抄）。**两段式**（可选）：`--prepare` 先跑 argv 验证并存证（不要求 notes；manual 项延后），写好 notes 后 `--finalize --review-notes notes.json` 在同一锚点/内容下复用，不重跑；锚点/内容变即 `WF_CHECK_STALE`。已有成果用 `--reuse <文件>` 登记（路径须在批准触碰面内）；声明 `observation_allowed: true` 的验证可给 `source=ai:observation` + `observation.paths/digests`（digests 可省略，入口机械补），主观验收仍人签。**Plan 时就判断**：manual/直接验收项若你能用可核证据独立核实，就在 PRD 里写 `observation_allowed: true`；只有必须人看的才留 false——不要等到 Check 才发现要改规划重批。 |
| 需要记录知识处置 | 轻量任务无提议且未执行 `spec-update` 时 Check 自动 `no-update`；有提议或 `spec-update` 才需要处置。完整判据见 task-flow 的 `task.knowledge-disposed`；入口 `task-knowledge`。 |
| 复盘触发 | refs 必须覆盖全部 `uncovered_triggers`；入口 `task-retrospect`。 |
| 需要返工/替换 | 先取人签。R 是 T 的 WIP 承接方；T 暂停且写权释放后，由人 `enable --new-session` 轮换到新会话再绑定 R；R 完成后清挂起并核销。入口 `task-rework`/`task-replace`（形态见 `wf help`）。 |
| 项目有规则 spec 但本任务无相关规则 | 无通配且无命中开工自动记 `none`；具体路径已命中就开工前逐条策展并读正文；只有"含通配段且无具体命中"才推迟到 Check 按实际交付判定。 |
| 建/删依赖边 | 只在确有依赖时建；前置与顺序由入口校验（入口 `dep`）。 |
| 基线/项目配置变更 | 首次建立按 `wf-start` 初始化序列（写草案 → 预览 → 人签摘要 → 应用）；已建立后的变更走 replan + `baseline-apply`；不要用 `--workspace-exclusion` 让配置改动“生效但不提交”；spec 变更走 `wf-spec-update`。 |
| 用户工作流定义编辑/校验 | 未绑定会话走 `definition prepare/validate`；已绑定任务回当前 Plan 重批；实例推进的入口由 `next` 给。 |
| 写权被占用/交接中间态 | 读 `status --short` 的 `writer{state,checkpoint,handover}`：接收方核对自己是不是接收者；发起方/第三方等其接收或走 `repair`；持有会话已消失（关终端/崩溃）时存活探测会机械复位（判活/不可判才走 `repair`）；`checkpoint` 是最后核实点。入口形态见 `wf help writer-handover`。 |
| 交付归属需裁决（人手工提交等） | 归属按可核事实裁决：trailer 或提交路径能证明时由持写权会话以 source=ai:* 记录理由；证据冲突或改变承诺才请人（source=human:*）。`task-attribute --decision` 是登记通道。 |
| 暂停/恢复（任务） | 暂停是人的休息决定；恢复前复核当前内容与前置未变。交接同一任务：先暂停、保持写权再发起交接；单纯离场才先释放。绑定丢旧会话/新边界按 `WF_WRITER_BUSY`/`WF_BINDING_MISMATCH` 走 `repair`。要交回 WIP 用收工保留。入口由 `status`/`next` 给。 |
| 实例暂停之后 | 先读 `paused_reason`：解除与继续是两个决定（见下节「实例暂停之后」）。实例推进/回读的入口由 `next` 给。 |
| 收工/放弃 | 一个去向；先看后定用只读预览。未提交改动逐项去向，删除需 K6② 先 record。入口 `stop`/`task-abandon`（形态见 `wf help`）。 |
| 归档中断 / 归档后释放失败 | `status=archived` 但记录仍在活动区：先取写权，再重入归档（同一决定）续做；`write_release.released=false` 时按回显重跑释放。入口由 `next` 给。 |
| `WF_WORKSPACE_UNRESOLVED` | 按 `facts` 分辨 d 档 / 写权前置 / 开工后面外新增。 |
| Finish（收工准备） | 先读修复态（见下节），把 Check 结果、未核实项、`archive --draft` 的 `preexisting_in_scope`/`preexisting_suggested_entry`/`spec_stale`/`deferred_suggestions`、待提交路径准备好，再请人核对后由人调用 `wf-finish`。开工前已存在的路径默认**不**纳入提交；要接手须显式加 `--include-preexisting` 重新出草稿，或把建议条目加入 `commits`，不接手就先排除/处置。决定结构拿不准先取 `archive --draft`。试点期可跑一次 `sampling pick`（不阻断）。 |
| 人明确要求改方案 / 批量扩面或改验收口径 | 同批一次签：人出一份决定，同时含 `choice=replan`（绑当前规划）与新规划批准；分两步也可。不要等 Check 打回才动。入口 `task-replan`/`task-approve`。 |
| PRD 只改排版/转义、验收与触碰面不变 | 取人签 `choice=机械修订`，入口经等价链核验后不重复人批；改语义仍走 replan。 |

## WF_WORKSPACE_UNRESOLVED 怎么读

开工前已存在的无关外来路径默认忽略（只报 `ignored_foreign`，不产生本码）；先看 `facts` 给的是哪一面：

- **写权前置面**（`facts.blocked`）：报的是「其他对象的未处置 WIP」。排除声明与回 Plan 对本变体无效；
  由各持有方实际处置（提交 / 移走 / 具名承接）或人 `repair`。
- **开工后新出现、且面外的未提交路径**（`facts.unattributed_new`；开工入口也会先行回显，Check 才阻断）：开工快照里没有它（或内容与开工时不同），不能证明
  「与任务无关」——它可能是本任务写出的面外文件。属本任务：先 `authorize record` 一条
  `choice=expand`（paths）取得人的正面授权再重跑；确属他人：写 `--workspace-exclusion` 排除声明，
  或由人实际处置。工具产物反复出现就写 `.gitignore`（先纳入批准 `touch_paths` 并 `authorize record
  choice=repo_rules`）。
- **d 档**（归属存疑：被另一任务登记为未处置 WIP）：争抢路径只能由持有方处置，`expand` 与排除声明都不生效。
- **同一路径反复出现**：写 `.gitignore`——先纳入批准 `touch_paths` 并 `authorize record
  choice=repo_rules`（K6⑤）；不建项目级忽略清单。
- **不要做的**：不要把验证产物目录写进 `touch_paths`——命中的未跟踪文件会进交付集合，Check 前后的
  分类/指纹变化会让本次 Check `WF_CHECK_STALE`；验证产物写到项目外或 `.wf/.runtime/`（已忽略的运行态）。
  确实必须写项目内且要保留的产物，先改 `.gitignore` 并取 `authorize record`（在批准面内）。

## 修复态先读什么（⑥）

进入 finish、或收到 `fail` / `unavailable` / 报告损坏 / 换实施宿主的信号时，先读事实再动作：

命令与对象：`status --short`（短视图：四条件 + exits + 确定阻断，旗标见 `wf help status`）与 `gate`
（到期时点为归档前，取值与旗标见 `wf help gate`）。

- `repair_scope` 的四组事实与 `exits` 怎么读：见 `wf-repair-loop`。
- **不要用 `archive` 试归档探路**：为什么不行、还差什么该从哪里读，完整论述见
  `wf-repair-loop`「不要试归档探路」，此处不重复。
- 要人裁放行不可核实证据时，用 `wf-review-accept-unknown`（先按 `wf-review-accept-unknown`
  skill 呈现事实与采集 quote）。

## 实施期要自己判的几件事（这些不是机制结论）

- **交付面**：逐路径判"这是我改的 / 不确定 / 别人的"。框架给信号（开工快照、提交 trailer、他人 WIP 声明），
  **信号是输入不是判决**；"不确定"必须给理由。多算＝把别人的活提交了；少算＝漏审自己的交付。
  依据写进 `judgments add`（kind=归属）。人的挑战：「这几条为什么算你的？我不认会不会漏掉你的交付？」
- **扩面**：要碰批准面之外的文件时，先判每条新路径对应哪个问题、为什么非改不可、总量是否该回 Plan 重批；
  **判断 → 提出 → 人确认 → 才修改**。`expand` 的确认是**路径级**的（它证明人同意动这条路径，
  不证明改成什么样——理由见机制稿 K6 登记段）：所以"改成什么样"由你按这一步的验收口径自己保证，
  再由 Check 的执行结果、复杂任务的审查与归档提交分别核对；不要把这条记录当成内容没变的证明。
  人的挑战：「这些新文件是哪条问题逼出来的？总量是不是该回计划？」
- **补测试 vs 改验证定义**：为已批准的验证项补测试文件是你的事，不需要回 Plan；若要在 PRD 里
  **新增/改一条验证项**（新的必需证据），那是改验收证据、不是等价实现，属规划变化，走回 Plan 重批。
- **不要把框架资产写进 PRD 的 `touch_paths`**：`.wf/lib/**`、`.wf/workflows/**`、`.wf/bin/**`、
  `.wf/templates/**`、`.wf/protocol/**` 与安装的 skill 都是框架资产（K5），批准/开工会以
  `WF_PATH_INVALID` 直接拒绝；Check 的交付集合也会排除它们——
  计划宣称的交付不会发生，而每次改动都会让 `control_plane_digest` 变化、Check 与审查锚点反复失效。
  `touch_paths` 只列业务路径与项目数据（`.wf/spec/**`、`.wf/baseline.md`、`.wf/project-config.json` 等）。
- **vendor_dirty / 框架自有改动**：`status`/`task-check`/归档回显的 `vendor_dirty` 非空即说明工作区有
  `.wf/**` 框架自有改动——它不阻断推进，但**去向**要人裁一次（回源仓库立项/另开任务/保持现场），
  属「偏离裁决」的那一类；一直不裁，就会把框架缺陷悄悄并入业务任务。
  这条只在**真要定去向**时才成为停点。先自己核实是哪些路径、影响了什么：去向还没被后续动作
  逼定时，可先继续未受影响的活（Check 失效要重跑这件事照做），不要读成"停下等答复"。
  确认留痕走判断记录（可审计）：按 `wf help judgments` 的 inputs 写一条判断条目——判断类取
  「框架改动」一类、内容写归属去向（回源仓库立项/另开任务/保持现场）、依据与 `by=human`，
  经 `judgments add` 入库（判断类写在条目里而不是旗标上；task-check/归档回显的
  `vendor_judgments` 可见）。回源仓库立项的修复在源仓库按补丁/记录立项，归属与取舍仍是人判。
  不要把它当业务交付或审查材料：现场改 vendor 升级会丢、也不进提交。改 `.wf/**`
  会使当前 Check 失效（`WF_CHECK_STALE`——锚点的 `control_plane_digest` 随 vendor 内容
  变化），这是预期后果、不是误报；drift 的 `d:control_plane_paths` 会列出变化的框架
  文件清单。当前任务只记录“发现框架缺陷”的归属与边界。回源仓库立项的修复在源仓库
  按补丁/记录立项：运行系统级 `wf upgrade` 的只读导出子操作 `--export-deviations`（在项目内或
  `wf --project <绝对路径> upgrade` 的同一子操作）只读导出本地偏离补丁与
  `manifest.json`；导出基线是登记源的最新发行，**不取写权、不暂停任务、不改安装记录**，未接受项标
  `status=pending`。导出后仍由人把补丁带入源仓库、按作者仓库流程修复并发版；源仓库修复
  发版后再 `wf upgrade`（应用）升级回目标项目并重跑 Check——现场改 `.wf` 的旧
  Check 失效是预期。手工 `git diff` 只在导出不可用情形作兜底。
  不要把导出当成“已接受偏离”或“已回源”。这不算违反：只读 `.wf` 状态、读取/导出安装记录；
  改 `.wf/**` 才需要归属确认与回源。
- **本机判断偏好**：本机可把某类判断设为"必须交人"或"自定"（`wf prefs show` 查看；取值与旗标见
  `wf help prefs`）。设为必须交人时，该类只能写 `escalated` 交人，写 `applied` 会被 `judgments add` 拒；
  设为自定时的越界升级要在条目里写清为什么判断不了。偏好是本地用户设置，不是项目契约，不要改写它。
- **与人的限制冲突**（"别动 `.wf/`""不要提交""先别装依赖"）：停下并报告冲突点、你选的做法与影响；
  不自行取舍、不隐瞒、不改限制本身。冲突无法调和时停下报告是合法终态。

## 实例推进怎么读（`run advance`）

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
| 所有步骤都有结果 | 实例的业务步骤都记了结果 | 正常结束走 `run finish`，异常终止走 `run terminate`（均已交付）；不要用 `advance` 反复试探。结束前先跑 `run finish --draft` 只读取记录组（记录 + 定义快照 + 已落盘的声明产物），把 `facts.records` 一次性呈现给人并取得覆盖全部路径的 commit 授权；无授权时入口只落终态、停在 `persist_pending`、写权不释放，需要再向人要一次覆盖路径 |

**你负责的判断**：某步骤的产物够不够用、能不能记"复用"（机制目前不生成复用事实，需要你自己在任务里核）、
某个可略步骤的判点条件是否成立（机制只核判点/选项与实例绑定，条件本身由人判断）、当前任务的缺口是否该回 Plan。

## 实例暂停之后

`run pause` 会把实例标 `paused` **并暂停当前步骤的任务**（否则那个任务还是执行候选，别人能接着干），
**不动游标**。所以解除时有两件事，它们是**两个决定**：

1. **解除实例暂停**：`run resume`（可选决定文件，见下）。机制只清 `paused` 并记录谁/何时/依据，
   **不恢复任务、不动游标、不推进**。
2. **是否恢复当前任务**：另跑 `task-resume`（它会核真实 WIP 指纹、身份与前置）。**不要顺手替人做第二个决定**：
   人可能只想先解除实例暂停、让任务继续停着。

恢复后从 `cursor` 继续 `advance`，**不要跳到下一步**（跳过该步的合法路径只有 `creation.steps` 已表态的 `skipped`，或 `deferred` 步骤的 `skip.decision_point` 答复）。
**命令形态以 `wf help <命令>` 为准**：本表只说"这一步该读什么事实、该做什么判断"，不复述旗标与字段清单
（两处各写一份就会漂移——`gate --due` 曾在帮助里支持 `after_archive`、实现却拒绝，六轮复核已修）。

决定文件是**可选**的：单纯解除不必写；当人有附加约束（"先恢复但 task X 别动"）或这次恢复需要留痕时，
用决定文件记录——机制会把它存进 `resumed.decision`，并核 `subject` 与本实例当前暂停时点匹配（拿旧决定清新暂停会被拒）。

## 复杂任务审查

发起前先取人的外发范围确认（`authorize record` choice=export；材料类、字段与边界见 `wf-review` 与 `wf help authorize`）。同一任务、同一材料类集合的确认持续有效；换任务或新增材料类才需要重签，后续轮次直接发起即可。外发属 K6 第③类不可逆动作，这个一次性范围确认是安全底线；确认覆盖材料**类**集合，不覆盖每轮的具体内容。

之后按 `wf-review` 的流程发起、导入、主会话复核与正式判定；导入用一次调用导入本轮全部已完成报告，导入/判定时轮次显式给 `--round <n>`（缺省只取唯一未决轮，多个/没有未决轮入口拒绝）。命令旗标与报告字段以 `wf help review-context`/`wf help review-import`/`wf help review-decide` 为准，本 skill 不重复；报告/复核的只读骨架（`--draft`）先用骨架再填。

## 证据文件纪律（按"谁生成"分类）

真实 dogfood 发现：把"入口该生成的结构"写成文件，会让任务目录膨胀、并迫使模型读源码猜字段。因此：

- **入口生成、不要手写**：验证结果（`task-check` 记）、门禁预览（`gate`）、提交清单与摘要（`archive` 记）、
  审查材料与轮次记录（`review-*` 记）、安装/维护回执。这些一旦由模型自述，就会和真实事实分叉。
- **人/模型按命令契约填写的输入**：决定文件、主会话复核、双轴审查结论、spec/知识变更、
  处置数组、判断条目、复盘证据、外来改动排除声明。它们不是"五类白名单"能穷举的：**命令名与字段形状
  以 `wf help <命令>` 的 `inputs` 为准**；多数命令另有骨架，先用骨架再填。骨架有两种形态：只打印（不带 `--out` 时）与直接写到给定路径
  （`--out <路径>` / `--main-review-draft <文件>`）；需要落盘时优先 `--out`，避免手抄摘要/路径。
  `--out` 默认不覆盖已有文件（防把已填结论改回 TODO），覆盖用 `--force`；`--force` 也只放开草稿目标，
  不能指向 `task.json`/PRD/三件套/`check-logs`。**决定草稿放 `.wf/.runtime/`**（不入库、不进报告面）；
  只有 `--review-notes` 放任务目录（Check 读取并在记录中绑定摘要）。
- **步骤动作结果/人判答复的条目要带当前 `plan_version`（或批准对象摘要 `object_digest`）**：任务已有规划时，两者都缺的决定不当作当前答复（Check 按未完成/未答复处理）——机制无法区分“旧文件没写版本”与“当前文件没写版本”，所以别省这个绑定。
- 决定内容必须是人已明确给出的选择，模型只负责按它转录（作决定与转录是两件事）——但 §1.1 正面授权内的 AI 自决项除外：诊断裁定、以及外部提交的「已核对无影响」（附 `diff_digest` + 提交之后、当前内容与当前验证定义上通过的运行，`source=ai:<来源>`）可由你直接记，证据不足或冲突才交人。
- **输入文件放被忽略的运行态区**（2026-12-01 收敛，取代"放项目外 /tmp"旧指引）：决定文件、复核 JSON、排除声明等**输入**不要留在项目根/工作树的未跟踪位置——它们会作为无关外来路径出现在 `ignored_foreign` 报告里（不再阻断，但白占报告面）。统一放 `.wf/.runtime/` 下（安装器托管 `.gitignore` 已忽略该目录：不产生未跟踪路径、不进 `ignored_foreign` 报告；且在项目内，归档中断重入/换终端都不丢——`/tmp` 会丢且与 cwd 重置相性差）。`--review-notes` 仍按入口指引放任务目录。
- 需要知道输入结构：`<python> <项目根>/.wf/bin/wf.py help <命令>`（有最小示例，不必读源码）。
- "决定文件只能转录人的答复"**不覆盖诊断裁定与外部核对**：重复调试的「同一问题/不同问题」由你在授权内判（见
  `wf-diagnosing-bugs`）；外部提交的「已核对无影响」在附上述证据时同样由你判。`task-check` 的决定输入记录的是你的裁定/证据与依据，不是等人的签字；证据不足以
  区分根因时才交人。

## 不做

- 不调用 `wf-finish`、不发起正常收工归档、不自行提交（`archive` 的 commit 授权与 `stop` 的
  commit 去向都只在拿到精确路径授权时由对应入口执行）。
  这不算违反：归档中断（`status=archived` 未移目录）按上面路由表重入 `archive` 续做；在批准触碰面内
  改业务文件；按精确路径授权由归档/`stop` 入口执行提交。
- 不替人回答 `plan-q`、不伪造 review 结论。

## 工作习惯（唯一完整定义位）

- **同一终端同时只推进一个任务**；并行请另开终端/窗口。
  同一终端里的第二个 agent 会被 `WF_IDENTITY_UNRESOLVED(concurrent_unregistered_caller)` 阻断，
  须人显式 `wf.py enable` 登记后才放行，且此后与前者共享同一执行会话。
- **自动模式下不需要手写信封**：直接跑 `wf.py <子命令>`；身份由执行边界派生，
  写权代次由本会话运行态携带（显式 `inputs.generation` 可覆盖，不填不报错）。
- **已绑定会话可省略 `--task`**：入口按绑定对象（任务或实例游标所指任务）补齐；
  显式传值仍优先。多对象/复核场景请显式传，避免把“默认”当“确认”。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：身份只经信封或宿主映射通道；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。
- **机制已经判过的事不要重新论证，也不要找路绕过**：归属分类、范围核对、锚点失效、写权代次、实例游标、
  输入必填与类型 —— 这些是事实与阻断，不是"建议"。按 `facts` 修正或按 `next` 换路；判不了就交人，不编依据。
