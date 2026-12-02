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

| 当前状态 | 动作 |
|---|---|
| 未开工 / plan，未批准 | **先跑 `task-approve --draft` 消掉全部机检问题，再请人批准**（它的 `facts.repairs` 逐项给 `where/got/expect/fix`；模板/占位/机读块/触碰面问题只在正式批准暴露，人签完才发现必拒）；呈现 PRD 机读块、复杂度与 TDD（取值与理由取批准入口只读骨架里的 `complexity_proposal`/`tdd`，不要自己猜分级；但机器提议是**下限不是上限**——你读需求/代码时发现提议没覆盖的复杂信号（对外契约、门禁/判定字段、记录 schema、范围扩张），要主动向人指出并建议按 complex 重出草稿，最终分级仍由人确认），请人批准 → `task-approve`（决定文件形状见 `wf help task-approve`）。**复杂任务在批准前同时确认审查环境**：把可用审查 CLI 写进批准决定的 `plan.review_environment`（随 plan 保存，缺失会出 warning）；优先两个异种审查 CLI；只有一个时可走单 reviewer + 人签残余风险接受（完整口径见 `review-flow.md` 与 `wf help review-decide`）（`review-decide` 的单 reviewer 接受子操作，旗标见 help），不是自动改轻量；完全不可用才暂停/异常归档。不要等 Check 后才暴露 |
| 已批准，未开工 | 先看批准结果的 warnings：TDD 提示「未由人确认」时，把缺省值告诉人即可（设计允许按缺省执行，记录已记 `tdd_source`；要记成人的选择或改值，补 `plan.tdd` 重批），然后 `task-start`；复杂分级缺决定在批准时已被拒，不会再出现在本步 |
| in_progress/execute | 在批准触碰面内实施（开工前已存在的未提交路径若出现在 `preexisting_in_scope` 事实里：先按快照、提交和 WIP 证据判它是本任务交付还是外来——外来走排除声明，是本任务交付就继续；只有证据冲突、或必须决定接管/排除/提交时才问人，判断口径见下节「实施期要自己判的几件事」）；读规则：单份用 `spec` 的单文件入口；开工时多份用它的批量入口（同一预算契约，截断条目再逐份读全；旗标与清单文件写法见 `wf help spec`）；**索引/检查清单等结构文件不要 `task-curate`**（不参与规则匹配，直接用它的单文件入口）；规则才需要时 `task-curate`。**单点面外扩展**：触碰面外一个具体路径、人又同意直接改时，走轻量通道——按 `wf help authorize` 的扩面形态记录（字段名与取值以 help 为准），`delivery_set` 会把它纳入本次交付；只有改验收口径/批量扩面才回 Plan 重批，不为单点走完整 replan。
**改仓库级规则文件（.gitignore/依赖清单/锁文件/CI 配置等——提交时按 K6 第 5 类确认拦截）**：改动前先取得人的同意；**改动完成后立即** `wf authorize record` 落档（形状与必填字段见 `wf help authorize`）——入口按内容摘要绑定确认，**确认之后再改内容即失效**，需按新内容重新 record。record 必须发生在改动之后（绑定的是实际生效的内容）；人先口头同意、改动、record 落档是认可顺序——**机制只核记录存在与内容摘要，不核先后顺序**（与扩面段同一强度声明：先改后补在记录上同样能过，顺序是纪律不是拦截；删除类 K6② 的"record 必须在前"才是机制可拦的） |
| in_progress/check | `task-check`；实例任务的**步骤契约**（必做动作/步骤内人判点/声明验证）也在这里兑现——动作结果按 `task-check` 的动作结果决定记录（取值域与字段见 `wf help task-check`）；要留一次针对性红测用 `--run-verification`（不产生 Check 结论）。双轴结论与决定输入的字段形状见 `wf help task-check`；人工验证/直接验收先用 `--decision-draft` 取预填摘要的只读骨架，双轴结论用 `--review-notes-draft`。**你要判的是**：双轴结论与依据够不够；人工验收/直接验收的结论是否绑定"人当时看到的交付内容"（内容变了旧结论不沿用——入口会用 `content_digest` 核它，缺该值就按未通过处理；验证项/验收项声明 `content_paths` 时按项取 `status` 回显里的该项内容摘要（键名以入口回显为准），其他路径修复不使该项结论失效）；重复调试的「同一问题/不同问题」是你在授权内的裁定，不要套用验收字段 |
| 需要记录知识处置（Check/归档前） | `task-knowledge`（取值域见 `wf help task-knowledge`）。轻量任务无知识提议且未执行 `spec-update` 时 Check 自动记 `no-update`（`facts.knowledge_default` 可见）；有提议/执行过 `spec-update` 才需要本条（`--no-update` 会被拒，变更走 `wf-spec-update`）。完整判据见 task-flow 的 `knowledge-dispose`。 |
| 复盘触发（入口 facts 的触发集合非空） | `task-retrospect`（结论写在 evidence 的 `conclusion`；**refs 必须逐条覆盖门禁回显的 uncovered_triggers**——形状以 `wf help task-retrospect` 为准，ref 原样转写（如 debug-ruling-v2-1），缺 refs 会持续阻断归档，形状见 `wf help task-retrospect`）；触发项与证据缺口由入口 facts 给出，不自行缩减 |
| 需要返工或替换 | **先取人签决定**（`choice=返工/rework` 或 `替换`；返工/替换是需人签的决定，不由 AI 代作）→ `task-rework`（建 R、挂起 T、继承前置）/ `task-replace`（先可取只读预览）。**R 是 T 的交接承接方**：T 的保留 WIP 不挡 R 的绑定/取写权；T 已暂停且写权已释放后，由人 `enable --new-session` 轮换到新会话再 `bind --task R`（或新开执行边界）；实例内任务按 `run advance` 的游标定位。R 完成后由 `task-reassess` 清挂起并核销 T 的旧登记（`wf help task-rework` 给形状） |
| 项目有规则 spec 但本任务无相关规则 | 触碰面无通配且无命中时开工自动记 `none`（`facts.curation_default`）；含通配段开工不记 none、不阻塞（`facts.deferred=wildcard`），Check 按实际交付路径判定，有命中再策展。完整匹配/出口见 task-flow 的 `spec-loaded` 段；本步只判命中/缺条，多条用 `--specs` 一次登记、仍须逐条读正文。 |
| 任务挂起需要复评 | `task-reassess`（单任务复评；未挂起时幂等返回、不写记录） |
| 建/删依赖边 | `dep`（建/删边形态见 `wf help dep`）；前置状态与顺序由入口校验，不手改记录 |
| 基线/项目配置变更 | **首次建立**（`initialize`/`bootstrap`）按 `wf-start` 的初始化序列（写草案 → `baseline-apply` 预览 → 人签摘要 → 应用），不要先 `task-replan`；**已建立后的变更**才把路径纳入已批准 `touch_paths`，`task-replan`+重批+`task-start` 后用 `baseline-apply`（先只读预览，再由人的批准决定承载）；不要用 `--workspace-exclusion` 让配置改动“生效但不提交”；spec 变更走 `wf-spec-update` |
| 用户工作流定义编辑/校验 | **未绑定会话**才走准备通道：`definition prepare`（先取人的准备范围授权，见 `wf-start`）/ `definition validate`。**已绑定任务或实例的会话不要走它**——入口会报 `WF_BINDING_MISMATCH`；改定义回当前任务的 Plan 重新批准（触碰面覆盖该路径即可），实例推进用 `run advance` |
| 开工/Check/取写权报 `WF_WORKSPACE_UNRESOLVED` | 按 `facts` 分辨 d 档 / 写权前置两种变体（无关外来路径已默认忽略，不再报此码），读法与出口见下节「WF_WORKSPACE_UNRESOLVED 怎么读」 |
| in_progress/finish | **先读修复态**（见下节），把 Check 结果、未核实项、待提交路径准备好，再请人核对后由人调用 `wf-finish`；准备完成前不停止。决定文件结构拿不准时先跑 `archive` 的只读草稿（只打印不落盘）。试点期可跑一次 `sampling pick`（先冻结再落盘；不跑不阻断，入口会在 Check next_ 里提示） |
| 人**明确要求**改方案 | **同批一次签（推荐）**：人出一份决定文件，同时含 `choice=replan`（绑当前规划：subject 含任务 id + object_digest=当前 plan.version/PRD 摘要）与新规划批准两条 → `task-approve --decision <该文件>`（入口先按 replan 判据核验并失效旧批准，再批准新规划；判据核不过给出口）→ `task-start`。分两步也仍可用：`task-replan --decision` → `task-approve` → `task-start` |
| 实施中发现需要**批量扩面或改验收口径**（单点面外扩展不够用；准备编辑时发现需要范围外路径就在这条） | 同上（人明确要求改方案）那条 replan：先向人说明为什么当前批准面不够，人签一份含 replan 与新规划批准的决定（把新路径写进 touch_paths/改验收）→ `task-approve` → `task-start`。**不要等 Check/范围闸门打回才动**——被 `WF_SCOPE_VIOLATION` 拦后再走同一条路只是多一次往返 |
| PRD 只改排版/转义等、验收与触碰面不变（机械修订） | 取人签的 `choice=机械修订` 决定 → `task-approve`：入口经等价链核验后**不重复人批**，回到执行继续。该签认是对散文等价性（只改排版/转义）的人签，"不重复问人"由"不重复批准"承载；前置是本任务已有批准（改语义仍走上一行的 replan，不经 task-replan） |
| 写权被占用 / 交接中间态 | 读 `status --short` 的 `writer{state,checkpoint,handover}`：接收方（`handover.receiver_session_key` 是本会话）运行 `writer-handover accept`；发起方/第三方等其接收或 `repair`；持有者是会话且已消失（关终端/崩溃）时直接 `writer acquire`——锁内机械存活探测判死会自动复位并授予（探测判活/不可判才走人 repair）；`checkpoint` 是最后核实点，按它核对占据者是否仍在动作 |
| 暂停 / 恢复（任务） | `task-pause` / `task-resume`；**交接同一任务**：先 `task-pause`，保持 held 直接 `writer-handover begin`（不要先 release，否则 begin 报 handover requires held writer）；**单纯离场（不交接）**才先 `writer release`，否则写权可能被已消失的会话占住：同一边界（绑定可续）的 `writer acquire` 会探测判死并机械复位；绑定随旧会话丢失、或新边界无绑定时按 `WF_WRITER_BUSY`/`WF_BINDING_MISMATCH` 的出口走 `repair`（判活/不可判同样只走 repair）；要交回 WIP 用 `stop` |
| 绑定对象是**实例**（`run locate` 显示 `terminal=null`） | `run advance` 推进；`run pause` 受控暂停；只读回读用 `run locate` |
| 实例处于暂停态（`paused=true`） | 先读 `paused_reason`（原因/时间/停在哪一步）；解除与继续的判读见下节「实例暂停之后」 |
| 收工 | `stop`（一个去向，取值域见 `wf help stop`）；先看后定用它的只读预览 |
| 放弃 | `task-abandon`（**有未提交改动时必须逐项给去向**，覆盖 `preview.uncommitted`；形状见 `wf help task-abandon`）。提交范围含删除时另需 K6 第 2 类确认：**删除前**按 `wf help authorize` 的删除形态记录（paths 覆盖被删路径——摘要绑定被删时的内容；先删后 record 绑不上、会被拒） |
| `status=archived` 但记录仍在活动区（归档中断：终态已写、目录未移） | 若写权已被释放，先 `writer acquire`（对象来自会话绑定）；再**重入 `archive`（同一决定）续做**。该入口会补做目录移动，不另开恢复命令 |
| 归档成功但回显 `write_release.released=false` | 按回显事实重跑 `writer release`（对象已终态，`ensure_releasable` 放行）；正常归档成功时入口已自动释放 |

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

命令与对象：`status`（短视图：四条件 + exits + 确定阻断，旗标见 `wf help status`）与 `gate`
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
  **判断 → 提出 → 人确认 → 才修改**。注意机制的真实强度：`expand` 记录只核存在与**路径覆盖**，
  **不核内容摘要、不核先后**——路径内容后续再改也不使确认失效，先改后补在记录上同样能过；
  纪律要求先取得人的正面授权，不要把这类记录当成“拦得住”，也不要把“当时确认过”当成内容没变的保证。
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
| `skipped: true` | 该步骤按 `creation.steps` 声明略过，决定已记录 | 继续 `advance`；若你认为这个决定此时不成立（条件变了），回人确认，不要自己改记录 |
| `answer: <choice>` | human 步骤的答复已记录 | 继续 `advance`；答复内容由人给，不要代答 |
| `settled: <step>` | 上一任务已正常归档且持久化可核，该步骤记 `satisfied` | 继续 `advance` 推进下一步 |
| `WF_DEPENDENCY_UNMET` | 顺序前置（上一个未略过 task 步骤的任务）尚未正常归档 | 先把那个任务做完并归档；不要删边绕过，也不要把异常归档当满足 |
| 所有步骤都有结果 | 实例的业务步骤都记了结果 | 正常结束走 `run finish`，异常终止走 `run terminate`（均已交付）；不要用 `advance` 反复试探。结束前把人给的 commit 授权准备好（覆盖实例记录组与快照；无授权时入口只落终态、停在 `persist_pending`、写权不释放，需要再向人要一次覆盖路径） |

**你负责的判断**：某步骤的产物够不够用、能不能记"复用"（机制目前不生成复用事实，需要你自己在任务里核）、
某个可略步骤此时是否还成立、当前任务的缺口是否该回 Plan。

## 实例暂停之后

`run pause` 会把实例标 `paused` **并暂停当前步骤的任务**（否则那个任务还是执行候选，别人能接着干），
**不动游标**。所以解除时有两件事，它们是**两个决定**：

1. **解除实例暂停**：`run resume`（可选决定文件，见下）。机制只清 `paused` 并记录谁/何时/依据，
   **不恢复任务、不动游标、不推进**。
2. **是否恢复当前任务**：另跑 `task-resume`（它会核真实 WIP 指纹、身份与前置）。**不要顺手替人做第二个决定**：
   人可能只想先解除实例暂停、让任务继续停着。

恢复后从 `cursor` 继续 `advance`，**不要跳到下一步**（跳过该步的合法路径只有 `creation.steps` 声明 + 决定）。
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
  以 `wf help <命令>` 的 `inputs` 为准**；多数命令另有只读骨架，先用骨架再填（骨架只打印、不落盘、不消费输入）。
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

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：身份只经信封或宿主映射通道；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。
- **机制已经判过的事不要重新论证，也不要找路绕过**：归属分类、范围核对、锚点失效、写权代次、实例游标、
  输入必填与类型 —— 这些是事实与阻断，不是"建议"。按 `facts` 修正或按 `next` 换路；判不了就交人，不编依据。
