---
name: wf-finish
description: 人显式调用：核对结果与未核实项后执行最终门禁与正常归档。
disable-model-invocation: true
user-invoked: true
---

# wf-finish

> **判断指引**：收工五项判断（影响面 / 规模 / 缺口 / 未核实 / 归属）见下节「收工前要自己判的五件事」；关闭证据见 `wf-repair-loop`。

仅由人调用。它是正常收工的人调用入口（落到 CLI 的 `archive`）；机制只核决定形状、不核调用者，**AI 不发起正常归档**是纪律。

## 收工前要自己判的五件事

- **影响面**：缺口影响谁、什么后果、能否回退；建议（补计划 / 接受 / 异常归档）。
  **`required` 验收项不得以"接受风险"结案**——只能按下面"收窄"或异常归档。人的挑战：「这个缺口影响谁？接受之后出问题谁负责？」
- **规模**：这次改了多少（新增/删除/移动、净增删、扩面条目、与批准面偏离）。框架给"自任务基线以来的累计量"
  事实（在 `judgments show` 的 `preview`/facts 里看 `[规模]` 行），**不设阈值、不比较历史最大值**。
  人的挑战：「这次一共动了多少？为什么不需要我看？」
- **计划没覆盖的缺口**：检索了哪些验收项与 spec 规则、为什么认为没覆盖、影响多大、建议补计划还是接受。
  人的挑战：「你查了哪些标准就说没有？影响有多大？」
- **未核实项**：哪些本机验不了、影响多大、能否收窄。收窄必须同时给**四项依据**：被收窄/去除的验收项 id、
  不可验证的客观原因、影响与被放弃的保障、补偿措施——缺一不予接受；`required` 只能收窄或异常归档。
  收窄依据经 `verify resolve` 落档，人工核验证据走它的核验入口（取值与旗标见 `wf help verify`；`--by human:<来源>` 与 `--quote` 必须由人给出）；
  **报告保管与"未核实项"不是一回事**：已判定通过那轮的报告后来丢失/损坏只作事实（`evidence_unavailable`），
  不找人签放行；**还没判定**（或判定非 pass）的轮次报告不可核时，草稿的 `unverifiable_evidence_pending`
  会点名——那要先找回原字节/重新判定，或由人按 `wf-review-accept-unknown` 放行，归档才会通过。
  **`verify resolve` 只落档、不改变当前 Check**——实质收窄是规划变化，须按 `task-replan` 改 PRD 验收口径、
  重新批准并重检；失败项先修复后重检，不能以收窄结案。
  **手工验证与直接验收默认都不是收窄**：它们要的是人给的验收结论，且该结论必须绑定"人当时看到的交付内容"（批准规划显式声明 `observation_allowed: true` 的项可由 AI 观察证据，见 `wf-continue`；未声明仍只接受人签）
  （入口按 `content_digest` 核这个绑定）——缺它该项按未运行/待定处理，不能当成通过。决定文件的字段形状见
  `wf help task-check`。
- **归属**：逐条列出的提交路径是哪来的——**我改的 / 不确定 / 别人的**。输入是草稿
  `facts.delivery_evidence`（每条给 `diff_digest`、`preexisting`、`shared_path`、
  `other_task_pending`）与 `facts.summary` 的「逐路径归属」行；**它是输入，不是判决**。
  "不确定"交人；"别人的"走排除或让对方先处置（`shared_path` 只作事实，机制不加单写者锁）。
  人的挑战：「这条路径是谁的？你凭什么把它算进这次交付？」

## 步骤

0. **先读修复态，不要试归档探路**：
   **命令与对象**：`status --short` 的短视图（三条件 + exits + 确定阻断）与 `gate` 的归档前到期项；
   旗标拼写、取值与示例见 `wf help status` / `wf help gate`。
   `repair_scope` 的读法见 `wf-repair-loop`；`unverifiable` 未放行时按 `wf-review-accept-unknown`
   找人裁（先呈现事实、再由人写 quote）。不要用 `archive` 试探（完整理由见 `wf-repair-loop`「不要试归档探路」）；
   本 skill 只呈现事实，不宣告结论。
0. **收工发起不等于对尚未展示的草稿的授权**：`/wf-finish` 是人把收工决定交给你这一步；先按下一步
   生成草稿并把 `facts.summary` 原样呈现给人。人看过并明确确认这份草稿后，`archive` 要的
   同一份草稿直接复用（`--quote`/`--source` 为可选来源留痕；人确认后不重复确认，也不重出草稿）。
1. **先跑 `archive --draft --out .wf/.runtime/drafts/<task-id>/finish.json`（草稿落点纪律见 `wf-continue`「证据文件纪律」：决定草稿按对象隔离、不入库），把 `facts.summary` 原样呈现给人**——这份草稿就是人确认的那一份，随后直接复用，不再重出。它已经按同一份 facts 列出 Check/复杂度/审查/知识/**实际提交路径**/开工前已存在路径/验证输入缺口/审查独立性提示/归档前缺项/spec 过期/未核实建议/记录 ignore。呈现时补上你要判的四件事结论与残余风险：
   - 需要人判断的一句话：影响面、规模、缺口、未核实项（见上节四件事）；
   - `facts.summary` 没覆盖、但人必须知道的残余风险（例如 `deferred_suggestions` 的 round/slot/finding_id 清单与你的整体取舍建议；不必逐条写理由）。
   不要把 `facts` 重新抄一遍，也不要手工维护第二份清单；`facts.summary` 与原始 `facts` 同源，入口才是权威。
2. 人确认后，**用同一份草稿**执行归档：`archive --task <id> --from-draft <刚才展示的草稿文件>`（`--quote`/`--source` 可选）。
   入口**读取该文件**原样复用为决定（与独立 `archive --from-draft` 同一路径），不按当前工作区重算；草稿里 `reason` 的 TODO 占位由入口按默认确认语处理，不要求手工替换；`source` 用 `--source` 单独留痕（只有人给出原话或来源时才补 `--quote`/`--source`）；`finish` 条目的 `subject`/`object_digest`/`commit_contents` 由机制预填，不要手改。执行时重核当前 Check 和归档门禁。
   草稿预填的 `finish.object_digest` 与 `commit_contents` 是**人确认时**的提交集合与内容身份，原样保留（不省略/不置空/不改写）；正式入口只核这份身份，不按执行时工作树重新推导集合。归档决定**只含 finish 条目**；显式给出 commit 条目即 `WF_RECORD_INVALID`，不能用来选择/收窄/扩大集合。决定文件的**字段形状与 choice 取值以 `wf help archive` 为准**。
3. 核对回执的提交 SHA、归档路径、`archive_persisted.persisted` 和下一步；`persisted=true` 才报告完成。

## 异常恢复（低频；只在 `next`/`facts` 指向时读）

- **预览后交付内容或提交路径变了**：先重跑受影响的 Check，重新 `archive --draft --out <文件>` 并请人核对变化（同路径重出加 `--force`，或换新文件名；保护旧草稿不被覆盖）；旧决定按 `WF_PREVIEW_STALE` 拒绝，不因失败历史获得额外授权。
- **业务段已落地、只剩记录后置**：直接按 `next` 重入 `archive --task <id>`（消费已持久化的计划/授权/固定记录组，不需要原临时草稿或决定文件，不重复业务提交）。
- **业务段未落地**：按 `next` 提供的材料重入（原决定 `--decision <原决定文件>`，或原草稿 `--from-draft <原草稿>`，或重新 `--draft` 确认新决定；`--quote`/`--source` 可选）。记录内容失配时恢复首次核过的字节后重入，或重新 `archive --draft` 请人确认新决定。
- **Check 日志**：默认保存在任务记录目录但由 `.gitignore` 托管段排除（`/.wf/tasks/**/check-logs/`），只留 `log_digest`；同内容重检新增日志不会使旧决定失效。需要强纳入最后一轮有效日志时在生成草稿和首次应用都带 `--include-check-logs`；显式固定的日志成员若在重试期间变化，固定集合不会默默扩大，旧决定按 `WF_RECORD_INVALID` 拒绝并需 `archive --draft` 重新确认（或恢复原字节）。
- **开工前面内已有未提交路径要接手 / 共享路径要先协调归属**：先按实际 diff 把握手/归属说清（与对方会话或人协调），再重新 `archive --draft`（接手开工前改动加 `--include-preexisting`，同路径加 `--force`）并请人确认新集合。确认集合固定后再给旗标不会改变集合；要改集合只能重新出草稿并请人确认。

## 框架缺陷不是完成

框架入口异常时，查看 `status` 并按 `wf-repair-loop` 核对后续动作。

## 出口

- `WF_COMMIT_NOT_AUTHORIZED`：等人处理，不自行提交。
- `WF_SCOPE_UNRESOLVED`：按入口 `facts.exits` 逐路径处置；范围类可回 Plan 补声明重批，归属争抢（d 档）回 Plan 无效——须由该路径的负责会话/人有登记的任务处置其 WIP 后重扫。`WF_WORKSPACE_UNRESOLVED`：按入口 `facts.exits` 分来源处置——其他对象的保留 WIP 只作报告事实，不构成阻断（2026-12-04 人裁）。记录处置只作事实；出口以入口回显为准。
- `WF_REVIEW_INVALID` / `WF_SEMANTIC_DECISION`：按 `facts` 判断来源——复杂任务缺真实审查/主会话复核缺失或
  不合规、报告自述与旧轮记录冲突、知识处置缺失等都会用这两个码；先按 facts 补齐对应项。
  **人数不足、审查署名与实施 CLI 相同、同一 CLI 的两份报告只算一份证据，都不是拒绝理由**（2026-12-08：独立性由人把握，
  机制只核报告有效性）——这些只进 `facts.advisory`，不需要为此再拉一轮 reviewer。审查环境确不可用
  （一个 reviewer 都起不来）时按 `WF_REVIEW_UNAVAILABLE` 处置：无豁免则暂停等待可用环境，或经人重新规划
  确实符合轻量判据后降级并重新 Check，或按异常退出处置（不降级归档）；**人明确签发豁免时，用
  `review-decide --unavailable <声明> --waiver <人签文件>` 绑定当前任务/轮次/Check 后按已豁免正常收尾**
  （verdict 仍为 unavailable，不伪造成 pass，不替代必要检查）。豁免文件字段与参数形状以
  `wf help review-decide` 为准；机器不能自行豁免，未经人签的不可用留痕不能替代审查。

## 工作习惯

- **并行与显式对象**：归档写命令带显式 `--task <id>`。对象只由**显式 `--task/--run`** 给出、不设默认对象；多会话并行时各会话各带各的显式对象 id，同一对象也可由多个会话接续处理（对象不独占）；同一对象记录写由对象级锁串行化、不同对象可并行，维护/跨对象操作用项目级 `.wf-lock` 排他。完整口径见 `wf-continue`「工作习惯」。
- 收工前的验证范围同理：先跑受影响面，全量回归要先确认对方改动状态；完整口径见 `wf-continue`「工作习惯」。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由命令行给出；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 证据文件纪律

论述见 `wf-continue` 的「证据文件纪律」（唯一完整定义位，不在本文件另留清单）：按"谁生成"判断——入口产的结构不自建文件；人/模型填写的输入以 `wf help <命令>` 的 `inputs` 与 `--draft` 骨架为准。
