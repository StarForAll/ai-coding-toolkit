---
name: wf-review-action
description: 当 review-import 后需要逐条处置审查发现时使用：读指定轮次已导入报告，先汇总各轴发现再做逐条处置建议。
disable-model-invocation: false
---

# wf-review-action

主会话（该对象的推进者）在 `review-import` 之后使用。它汇总报告、准备处置；本轮之后的**范围内修复仍由本会话完成**——reviewer 不修代码，写处置记录也不等于修好。
报告是**待质疑的假设清单**，不是任务清单：先核它的覆盖/证据/因果，再自己复现/定位、按根因收敛到关联面；不打补丁、不引入新问题、不遗留（口径见 `wf-repair-loop` 0 节）；不要按 finding 逐条排产。

## 步骤（任务 id 已知；主会话复核文件按下面命令生成/填写）

本会话知道当前任务与审查轮次；主会话复核文件是必填输入（形状与旗标见 `wf help review-decide`）：

**命令与对象**：`review-import`（任务、轮次）导入本轮已完成报告（重复调用幂等）→ `review-decide`
**判定前可以修报告**：报告形状/范围声明写错时，改同一份报告后同轮重导即可（旧摘要进 `revisions[]`，不必开新一轮）；
判定之后同一轮不能换报告（不同摘要被拒），要换就 `review-launch` 开新一轮。同内容重复导入不会清空修订历史。
的只读复核骨架（不产生结论；放 `.wf/.runtime/drafts/<task-id>/`，该目录不入库）→ `review-decide`（复核 + 本轮处置）。
轮次显式给：缺省取**最新轮**（它必须未判定）；已判定/被新轮取代的旧轮不能判定（结论只属于最新轮），查看用 `review-status --round <n>`、补复核/登记给 `--round`。旗标拼写、决定/复核文件的
字段形状与示例只在 `wf help review-import` / `wf help review-decide`（入口用法的权威面）。

1. 导入后读 `facts.imported_agents`（本轮报告来自哪些 agent）；报告正文在任务目录 `review/` 下。若本轮 launch 的 `scope.narrowed` 为真，报告只覆盖交付集合的声明子集；这是实施侧对审查输入面的判断：在受影响轴的 `basis` 写清未选路径是否相关、能否补证、还剩什么风险，`review-decide` 的 `scope.unselected` 会随判定记录；只有确实留下需要人接受的残余风险时才登记 judgment，不要为每次收窄机械补一条规模判断。不要把它当作全交付面审查。
2. **主会话复核（不是可选步骤）**：默认用最小复核（`protocol: wf-main-min-v1`）。
   **默认最小形态（够用就停在这里）**：只写三样——`verdict`；每条 blocking 的核实与证据（`finding_review.check` 写 `verified`/`disputed`/`unable`，即已核实/有争议/无法核实）；你要主张覆盖的轴自己的 `conclusion` + `basis`（来源写 `main` 或具体报告槽位；与某采信报告一致的轴，`basis` 一句指向即可，如"与 r1 一致"）。不要求 `report_review`、`reliance`、逐 finding 全表；**采信用一句 `adopt` 表达**（`all` / `none` / 槽位数组）——不写 = 不采信，报告轴不贡献覆盖、未声明轴走缺口通道；要逐报告写理由时才写 `report_review`；骨架已把每份报告在各轴的原始结论（pass/fail/uncovered）列成 `report_axes`——那是入口读出来的事实，不必重读报告去重建；你要判的是采信。不主张的轴留空 = 未覆盖，判定会转 `WF_SEMANTIC_DECISION` 并要人签缺口。
   **可选严格形态（只在需要逐报告采信视图时用）**：填 `report_review.reliance`（采信程度，并写清为什么）；`reliance` 的取值拼写**只按 `wf help review-decide` 的 inputs**——机制只认英文枚举，写中文会被拒。逐条 finding 仍按上一段的核实规则；非阻塞建议填不填由你判断。
   两种形态都适用：**blocking 关闭必须有修复侧证据**（`v:` 本次 Check 实际通过的验证、`p:` 交付/触碰面内路径，或当前锚点差异中的 `d:`；报告陈述、验收项存在与判断记录只能随附）；**报告锚点必须与当前 Check 一致**（入口按当前工作区重算，失配即该轮报告无效、开新一轮）。判 `fail` 必须指回本轮未关闭的 blocking finding；判 `pass` 不能覆盖未关闭 blocking。**采信与否是你的判断**：报告覆盖率、证据与结论都要质疑，不要为了与报告对齐而改自己的核实结论。**覆盖按你的采信计算**：并集由入口按采信统一计算并回显（`reliance` 的取值与各档贡献规则见 `wf help review-decide`），你只需写清采信与各轴自己的结论，别把不采信的报告当覆盖来源。材料收窄时若某轴留未覆盖，就不要把覆盖该轴的报告标主采信（入口会拒绝这对矛盾）。
3. 先汇总、再自己核：按轴列出共识、分歧与互相矛盾的事实，标明来源 agent 与 finding id。**reviewer 报告是辅助证据**：报告未覆盖的轴，你能核实就自己补（写 `pass/fail` + 依据），补不了才留 `uncovered` 交人；不要为补一个 reviewer 的未覆盖轴自动再发一轮。每条 blocking 的处置按 `wf-repair-loop` 0 节走（先自己复现/定位，再定修复面）。
   - **只有 blocking finding 必须逐条核实**（`finding_review`）；非阻塞建议填不填由你判断，未填会记进 `deferred_suggestions`，不影响本轮成立；草稿骨架只给 blocking 留占位，建议的空占位直接删掉即可视为延后。修正复核只需提交新增/改动的 `main_findings`，入口按 id 并集保留旧的，并沿用它们上次的核实状态（重交草稿也一样；要改状态就显式写 `finding_review`）。
   - 主会话复核 `fail` 轴必须指回一条**未关闭**的 blocking finding；修好后重跑 Check、发**新一轮**，不要改已判轮次的复核。
   - **形制默认容错**：形状/notes 类问题只作 warning，覆盖缺口、未关闭 blocking 与结构缺失仍硬拒（收紧方式见 `wf help review-decide`）。
   - 主会话自己核实、reviewer 未提出的 blocking：写进 `main_findings[]`（按 `wf help review-decide` 的 inputs 填字段），失败轴的 finding 引用用"主会话"槽位，关闭时处置也写该槽位；这不是伪造 reviewer finding。逐条核实状态可省（默认已核实），要写有争议/无法核实时才补。
   - `finding_review.check=unable` 的 finding 不能靠 `resolved` 关闭；先补核实，或保持 open 让判定 fail。blocking main finding 的 severity 降级/关闭必须先走 dispositions；`broken-reference` 只有所引规则确实被本任务改过才要求人复核。
   - 缺陷落在已批准验收项/验证/spec 条款之外时，先判断是否仍在原触碰面内、能否直接修：能修就继续修，并把 `assertion_ref` 写成 `t:<触碰面内路径>`、**finding 同时补 location 字段**（入口核验：路径在批准触碰面内且覆盖 location，即按 blocking 处理）；不要为凑 `assertion_ref` 降成 suggestion 或先停下请批。只有要改验收/承诺/授权，或需要人确认残余风险时，才登记 `judgment`（kind=缺口/未核实, outcome=escalated）请人扩判据。
   - 报告未到齐时，可先用 `review-decide` 的登记入口提交已核实 main_findings（不产生 verdict；文件形状见 `wf help review-decide`），入口补 discovery 并标未就绪。**正式判定按已导入报告进行**：至少一份有效报告即可判 fail/pass；“完整审查”指主会话复核覆盖已导入报告，不是等齐所有报告；来几份按几份判定，报告标识即身份。已判 `pass/unavailable` 后不能用登记入口改写复核；先关闭、后核实为 verified 的 finding，核实那次必须补可解析的 evidence_refs（至少一条 `v:`/`p:`/`d:`）。
   - 你认为某条 finding 是误报/重分类时，主会话复核对应轴写 `pass`、`finding_review.check=disputed`，按处置规则写 `invalid`（误报/重分类）或 `resolved`（已修复）；同一轮重判可在 finding 关闭后通过。判定为 `pass`/`unavailable` 后不可替换复核；判定为 `fail` 或尚未判定时，可提交修正复核（旧复核保留并标 `supersedes`）。若复核仍有 `fail` 轴，不能据此产 `pass`。
4. 对要处置的 finding 逐条给出处置：已修复/已核实写 `resolved`、误报/重分类写 `invalid`（这两类才关闭），其余取值（`deferred`/`rejected`）只留痕不关闭（取值与形状见 `wf help review-decide`，后果见下节）。finding 命中多轮/多槽位时，在处置元素里补上轮次与槽位重交即可，不需要请人裁。`verified` 关闭的证据要指回问题本身，且必须是修复侧自己的执行/产物证据（类别与判据见 `wf-repair-loop` 0 节；报告陈述、验收项与判断记录不能单独关闭）；误报/重分类走 `disputed` + 依据，不要求修复证据。
5. 把处置写成处置文件的元素数组，再交 `review-decide`（形状见 `wf help review-decide`）。
6. 驳回必须本地核实；「作者不认可」不是证据。

## 报告还能不能沿用（内容或标准变了之后）

- 三条路：① **沿用**（说明为什么变更不影响该结论）② **重发**（说明为什么影响）③ **`escalated` 交人**（判不了时的默认出口）。
- 判"沿用"必须点名漂移差异里的**具体位置**（`d:` + hunk/字段/行号）；框架只校验位置存在，**相关性与粒度是你的判断**——写进 `kind=沿用` 的 judgment（依据写实），判不了才 `outcome=escalated` 交人，不默认请示。
- **纠错型漂移**（`broken-reference`，旧验证从未成功执行）不给"沿用"这条路：锚点指向被纠错 check 的报告只能重发。
- 框架不判决后果，只保证"带 `standard_drift` 且没有对应 judgment 的报告不能产出 pass"。
- 关闭证据要指回问题本身：见 `wf-repair-loop` 0 节。

## 处置（只有 `resolved`/`invalid` 清零）

每条处置按 `wf help review-decide` 的 inputs 写（finding 身份、处置种类、理由、复核人；
字段形状与取值只在帮助里）。

- **只有 `resolved`（已修复/已核实）与 `invalid`（误报/重分类）会关闭**（从 `open_blocking` 消失）；
  `deferred`（本轮不处理）与 `rejected`（驳回该处置）只记录、**不关闭**：
  写入后 `open_blocking` 仍在，`facts.not_closing` 会如实回报“未关闭”，别把“已答复”当成“已了结”。
- **误报写 `invalid`**（不是 `rejected`、也不是 `resolved`），并在 `reason` 里写明性质（经复核认定误报，
  无需改代码），复核侧 `finding_review.check` 写 `disputed`；`resolved` 需要修复侧证据（`v:`/`p:`/`d:`），
  `invalid` 不需要修复证据、但需要 `disputed` 复核与理由。
- 只写 `resolved`/`invalid`/`deferred`/`rejected`；旧值 `accepted`/`amended` 明确拒绝。
  不要用"驳回"表达“我不同意”——那不会关闭，机制也不追溯翻转历史。
- 复核人必填；**reviewer 报告的 finding 不得由它自己复核**（同一份报告不能自证）。**例外：主会话自己提的
  `main_findings` 可以由主会话自己复核关闭**（署名是自报字段，逼它换名只是剧场；2026-12-08）（校验细节见 `wf help review-decide`
  与本轮 facts，本 skill 只写后果）。
- `resolved` 只能表示「**处置结果已成立**」：已修复且已重查通过（或已核实）；`invalid` 表示
  「经复核认定误报/已重分类」。**「同意某种修法但还没做」不得写这两个值**——finding 会立刻从
  `open_blocking` 消失，light 任务又没有 C4 兜底；此时保持 open，或写 `deferred` + 理由（不关闭）。

## 处置时机与类型的对应

`review-decide` 按**当前工作区内容**重算锚点；代码改过之后旧轮报告就失配，在旧轮补处置必被拒。
两条合法路径各自对应不同处置类型：

| 路径 | 只适用于 | 为什么 |
|---|---|---|
| 随 **fail 轮**那次 `review-decide` 一并写 | 误报 / 重分类（处置结果无需改代码即成立） | 内容未变，锚点仍匹配 |
| 随**修好 + 重查之后的新一轮** `review-decide` 捎带 | 「已修复」 | 内容必然已变，必须在新锚点下判 |

> 审查者身份由**报告文件名**承载（`review-<agent>.md`）。两份报告同名即同一份证据、署名与实施 CLI 相同疑似自审——两者都只作 `facts.advisory`（人数与独立性靠人自觉，见 `wf-review`「适用面」），不拒绝判定。判定只核报告有效性。

## fail 之后：谁修、怎么算收敛

`review-decide` 判 fail 不是终点，也不是"把建议登记完"就结束。收敛由本会话按下面三步完成：

1. 在**当前批准触碰面内**修（要碰面外路径：单点且人同意直接改时走轻量通道——`authorize record` 一条 `choice=expand` 后按 `wf-continue` 扩面段处理；批量扩面/改验收口径才回 Plan 扩范围）；按根因与关联面修，不按报告逐条打补丁；改动后重跑受影响的验证，不把“报告没再提”当已解决（口径见 `wf-repair-loop` 0 节）；
2. 重跑 `task-check`（旧 Check 与旧锚点一律失效，不能沿用旧 pass）；
3. 外发确认**同任务、同材料类集合持续有效**（见 `wf-continue`「复杂任务审查」——仅换任务或新增材料类才需人重签，不逐轮重取），新锚点上直接 `review-launch` 重新判。
   **换实施 CLI 只影响独立性 advisory**：`--implementation-cli` 可选，缺省复用上一轮记录值；它不使旧结论失效，也不阻止新轮发起。`review_binding` 核结论绑定当前 Check 且属于有效轮：等于最新已发起轮，或之后的空新轮（无已导入报告、主会话复核、判定或处置记录）不使旧 pass 失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象。实施/修正主体原则见设计稿 §6.5：报告是待核对假设，修法与修复面由实际实施/修正者决定。

- 轮次不设上限；"这轮算过"的唯一依据是 `review-decide` 的 pass 加上既有 disposition 关闭事实，
  不是"报告读完了"或"建议都登记了"。
- 本轮仍有未覆盖的轴时，主会话先补能核实的部分。需要人接受缺口时，直接保存 `facts.gap_acceptance_draft`，由人填写 `by`、`at` 和 `quote`，随后用 `--gap-acceptance` 重判。
- 关闭证据与处置类型见 `wf-repair-loop` 0 节；定位事实见 `wf-continue`。

## pass 之后：建议取舍与主动收敛

> **判定前不要改交付内容**：锚点是唯一新鲜度门禁，改了就使本轮报告失效（import/decide 报
> `check-anchor mismatch`），只能开新一轮。本节的采纳路径只适用于**已判 pass** 的轮次。

- `review-decide` 判 pass 后，纯建议**不阻塞收工**。按价值判断本轮是否采纳（不必为每条都写处置）：
  明显值得且不改验收/范围才改；采纳时按根因与关联面修，不打补丁、不引入新问题（口径见 `wf-repair-loop` 0 节）。
- **采纳建议不要求新轮**（2026-12-12，R9）：把本轮要采纳的 `suggestion` 一次改完 → 重跑一次 Check →
  `task-check --post-pass-adoption <文件>` 记一次采纳（`{round, finding_ids, basis}`；`passed_check_id`
  由入口从该轮结论取、`check_id` 取本次新 Check）→ C4 继续成立。同一轮可多次采纳：每次改完重跑 Check 并记一条，不必为此开新一轮。
- **超出建议范围就必须新轮**：blocking 修复、你自己发现的缺陷、扩面，一律新 Check + 新轮；
  采纳记录只覆盖 reviewer 自己提的建议，机制无法核"改动是否真的只在建议范围内"——`basis` 写清
  "只改了这些建议涉及的什么、无其它改动"，这是已声明的残余风险（完整口径见设计稿 §6.5）。
- 只改任务内非判定叙述或处置记录且不改锚点时，报告继续有效；拿不准就重算锚点比对，以工具输出为准。
  不要拿旧 pass 掩盖实质变更。
- **明确不采纳**的留档并写明理由（影响面、为什么不值得本轮做、是否留作后续）；未处理的会记进
  `deferred_suggestions`，不必逐条补理由；不要为了“把所有建议都做完”无限加轮。
- 没有未关闭 blocking、缺口已接受或无需缺口时，准备收工材料（Check 结果、未核实项、待提交路径），交人调用 `wf-finish`；不要停在“报告读完了”。

## 判定边界

`review-decide` 的 pass/fail 由入口按已落盘事实与 AI 声明推导（报告有效性：锚点/摘要/结构、主会话复核与采信报告的覆盖、未关闭 blocking；声明本身不被机制验证）；本 skill 不给 verdict。
**独立性不参与判定**（2026-12-08）：只进 `facts.advisory`，不设专用接受/撤回入口（完整口径见设计稿 §6.5）。
接受/复用/撤回的完整口径只在 `wf-review` 适用面一处；本入口只按 `wf help review-decide` 的旗标执行。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 本仓库曾有的全局 `skills/multi-cli-review-action`（一次性适配源；已退役并移除，非当前路径，不以路径作基线） |
| 许可 | 跟随本仓库（内部私有源，无第三方 NOTICE 义务；上游为同作者资产） |
| 基线 | 适配基线＝退役前该源文件的内容摘要 `sha256:e882c998793825b2290354005f3081a7661086648a7ac0ee1379cfde6d86186a`；本副本为唯一发行件，上游改动不自动流入 |
| 差异 | 只读指定轮次并先汇总后决策，写回 dispositions 而非直接改记录 |
| 最近正例 | 2026-11-03 全链路实测：两异种 reviewer 的两份报告按轴汇总、主会话写五轴复核后，把处置写成 `--plan` 的 dispositions 元素，`review-decide` 据此判 pass（authoring 任务记录不随发行投放，此处为摘要复述） |
| 最近反例 | 同次实测：主会话复核缺失时 `review-decide` **拒绝输入、不产生 verdict**；同一 CLI 出两份报告只标 `duplicate_reporter` 并照常判定（2026-12-08：独立性交人判断，旧口径的"拒判"已退役；R12 起正文的 `reviewer-id`/`source-cli` 自述不再核对，身份只来自文件名）；把汇总与决策混写会让判定无法回溯到具体报告 |
