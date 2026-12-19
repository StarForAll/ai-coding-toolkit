---
name: wf-review
description: reviewer 侧：运行 review-context 取材料与报告骨架（授权范围以 facts 为准），只读项目并按固定检查轴产出协议化报告。
disable-model-invocation: true
user-invoked: true
---

# wf-review

## 最小报告（S2，推荐）

`review-context` 默认生成最小骨架；报告只需：

- 头部 `<!-- wf-review-agent:v1 status=done -->` 与 `<!-- wf-review-report:v1 -->` 标记；
- JSON 块字段（至少）：`protocol: wf-review-min-v1`、`task-id`、`round`、`check-anchor`、`read-scope`、`verdict`、`findings`；`axes` **可选**——核实过哪轴就填 `pass`/`fail` + `basis`，不填按未覆盖（机制不替你补 pass，未覆盖轴走缺口通道）。（`read-scope` 默认 `["materials"]`，必填、仓库相对、不得与本轮 `exclusions` 交叠；排除面由本轮 launch 记录承载，报告不再自报 `excluded-scope`——旧报告带它仍可导入，内容忽略）；
- `findings` 条目写 `id`/`severity`/`statement`/`evidence`；blocking 还必须带 `assertion_ref`：验收项/验证项写裸 id（如 `a1`/`v1`），spec 写 `.wf/spec/...md` 或 `path#clause-id`，触碰面写 `t:<路径>`（finding 另带 `location`，可含 `:行号`）；suggestion 可省。blocking 由主会话逐条关闭。

主会话复核可用 `protocol: wf-main-min-v1` 的简短文件（`task`/`round`/`adopt`/`verdict`/`findings`），
入口补成内部覆盖视图；不再要求五轴枚举/reliance 表。`adopt` 写 `all`/`none`/槽位数组表达采信，不写 = 不采信。主会话复核只接受 `wf-main-min-v1`；reviewer 报告只接受 `wf-review-min-v1`（旧五轴/旧 `wf-review-v1` 明确拒绝）。


> **判断指引**：关闭证据必须指回那个问题（见 `wf-repair-loop` 0 节）；"沿用"必须点名 `d:` 位置（见 `wf-review-action`「报告还能不能沿用」）；标准本身该不该改见 `wf-spec-update`「改的是"尺子"还是"判断"」。

由人打开的顺序独立 review CLI 会话调用。**只写暂存目录**，不写项目树、不改源码、不提交。

**适用面**：只在**复杂任务**的 Check pass 之后、人判之前使用。**另开一个独立 reviewer 会话即可：同一 CLI 的新会话也算；换不同 agent/CLI 更好，但不是前置**；机制只核报告有效性（结构/锚点/摘要/关闭证据/主会话复核），独立性只进 `facts.advisory`、不阻断判定。完整口径见设计稿 §6.5。轻量任务的外部审查可选，但发起后未关闭 blocking 仍进归档门禁；`--unavailable` 只用于“一个 reviewer CLI 都起不来”：无豁免时复杂任务仍为硬门槛，只有人明确签发的 `--waiver` 才允许继续收尾——先用 `review-decide --waiver-draft <文件>` 预填当前 `task/round/check_id/check_anchor`，由人补 `by: human:<来源>`/`at`/`quote`/`source`；入口核对原决定绑定的对象，对象变化后旧文件不能复用。不要为找“不同 CLI”反复探测；当前环境只有一个 CLI 时，用同一 CLI 的新会话继续。**一个 reviewer 会话可以连续服务多轮**（每轮重跑 `review-context` 取本轮材料与骨架），不必每轮开新会话。

## 输入（任务 id 与轮次）

**任务 id** 与 **轮次**，其余信息由入口给出。**任务 id 是 `task.json` 的 id（长十六进制），
不是带 slug 的目录名**；目录名只用于定位记录。入口只把**精确目录 basename** 解析成记录 id；
其他形态（写了一半的目录名、混入 slug 前缀的 id）按目录名/id 错配拒绝：`WF_RECORD_INVALID` 的 facts
会回显 `actual_id` 与 `task_dir`，按 exit 改用记录 id 重试即可；**不要自行组装材料、不要重算锚点**。
**命令与对象**：`review-context --task <id> --round <n> --as <评审者标识>`（**`--as` 是必填**：
署名是自报字段，没有宿主身份回退；不传会直接 `WF_USAGE_INVALID`）。同一 CLI 的第二个独立会话
用**不同的标识**（如 `codex-b`）即可——文件名 `review-<as>.md` 就是这份证据的身份，同轮同名只能有一份；
不必换 CLI，也不必把标识谎称成另一个 CLI。
旗标拼写、取值与示例只在 `wf help review-context`（入口用法的权威面）。

返回的 `facts` 里给全了你需要的：`report_path`（报告要写到哪）、`materials`（材料目录，文件名以 facts 返回为准）、`submitted_scope` / `readable_scope` / `exclusions`（本次授权边界）、`anchor`（`check_anchor`）、以及 `agent`（你的署名——就是 `--as` 传的那个名字，机制不从宿主身份推断）。若 `narrowed` 为真，材料只是交付集合的子集（`submitted_paths` / `delivery_path_count`）：按声明范围审，不把未选路径当作已覆盖；需要更多材料时停止回报，不自行扩大。

**只用最新轮**：`review-context` 对已被新轮取代的旧轮直接拒绝（它的报告判不了）；你手上那份
早先收到的调用文本若指向旧轮，改用最新轮重跑。已经写完的旧轮报告仍可由主会话 `review-import`
显式导入留档。

**同一 agent 在同一轮只能审查一次**：`review-context` 会先占位；`status=in-progress` 是你自己的草稿，重入会返回同一 `materials`/`report_path` 让你续写；只有 `status=done` 才拒绝并指向 `review-import`。不要绕过去重跑。

## 步骤

1. 运行上面的 `review-context`（最小报告；没有旧协议骨架），拿到 `report_path` 与 `materials`。
   若它报**轮次未发起**（`WF_SEMANTIC_DECISION`，reason 指向未 launch）：**停止并回报**，
   不要自行组装材料、不要自算锚点；由主会话先 `review-launch`，再重新取材料。
2. 只读 `materials` 里的材料（`diff.patch` 是相对**任务基线**的差异；`prd.md` 是本次批准的需求；`check.json` 是 Check 锚点；`tests.json` 是已执行的验证命令，其 `logs[]` 只含**通过证据身份核对**的脱敏验证日志（每条带 `verified: true` 与 `recorded_digest`）；Check 引用了但字节不符或读不到的日志**不进包**，改在 `status.json.problems` 列出原因——按"证据不可核实"处理，**必须作为 finding 报出**；`tests.json.failing_runs` 是开发期失败运行的**脱敏摘要行**（`verification_id`/`status`/`at`，末行输出在 `last_line`），不是日志全文——用它判断"测试是否真的经历过失败"，不要把它当成当前 Check 的证据；该键缺失表示没有失败运行）。材料包不足时，可只在 `readable_scope` 内只读仓库补充（业务代码、spec、PRD，以及实例任务的 `readable_scope.artifacts` 列出的步骤产物），把实际读取面写进 `read-scope`；不得越过 `exclusions`。只读材料包、未做仓库补读时 `read-scope` 写 `materials`；本轮 `readable_scope` 显式为空时，空数组表示未补读，不要写仓库路径。**`read-scope` 不得与本次 `exclusions` 交叠**：如果某路径已声明排除，就不要把它写进读取面；确实读过就如实写，导入/判定会按越界处理。`.wf/` 运行态与 `.git/` 私有配置不是业务代码，未在 spec/PRD 显式放行时不要申报。
3. 报告写到 `report_path`（文件名 `review-<agent>.md` **就是身份**，正文不必再写 `reviewer-id`/`source-cli`）。**最小报告**就是 `review-context` 默认给你的那份骨架（照它填，不要另写一行头）：
第一行 `<!-- wf-review-agent:v1 status=in-progress -->`、第二行 `<!-- wf-review-report:v1 -->`，随后一个 ```json 块，
块里字段至少 `protocol`（`wf-review-min-v1`）/`task-id`/`round`/`check-anchor`/`read-scope`/`verdict`/`findings`（`axes` 可选，见上）；findings 每条给
`id`/`severity`（blocking|suggestion）/`statement`/`evidence`。写完把 `status=in-progress` 改成 `status=done`。
骨架里的 `axes` 每轴留空 = **未覆盖**（机制不会替你补 pass）：核实过哪轴就填 `pass`/`fail` + `basis`；
留空的轴走覆盖缺口通道——主会话补证，或按 `review-decide` 未覆盖轴错误里的 `facts.gap_acceptance_draft` 写接受文件（由机制预填 `task/round/check_id/check_anchor/axes`，人补 `by/at/quote/source`）后
`review-decide --gap-acceptance` 提交。**不写 `axes` 不会被拒判，但会让五轴都算未覆盖。**旧协议报告（`wf-review-v1`）明确拒绝；只接受最小协议。报告不申报材料身份。判定只在**报告开头前 4096 字符内**找头部状态行（正文与 JSON 块不受此限，但请把头部与 JSON 块放在最前面）。
   **报告已存在时先看状态行**：`status=in-progress` 是你自己这次的占位（`review-context` 写的骨架），正常续写；**已是 `status=done`** 说明该报告标识本轮已完成一份报告、只是还没导入——**停止并回报给人，不要覆盖**。
4. 按固定检查轴逐项检查：范围、验收、契约/spec、跨层回归、可测性。
5. 区分两种不足：
   - **材料包不足**（例如缺测试记录）：先按 `readable_scope` 在仓库内补读并记 `read-scope`；补不到就把该轴记 `uncovered`，在正文写明缺什么。
   - **授权范围不足**（需要读排除面、项目外或其他任务目录）：**停止并回报**，不自行扩大；该轴记 `uncovered`，不要写自造字段。
   报告是辅助证据，主会话会逐轴复核并补足；你按事实写 `uncovered` 比猜测更有用。
6. 材料目录**只读不改**：材料是纯派生数据（`review-context` 按当前 Check 重出，每次覆盖同一批字节），
   没有材料身份/manifest（材料身份已退役），报告也不写 `materials.identity`。要按当前对象重取材料就重跑 `review-context`；
   缺材料就补读到仓库、写 `read-scope`。新鲜度只由锚点判——锚点没变，报告继续有效。
7. 材料是**脱敏副本**：`diff.patch` / `prd.md` 在生成时按协议 `secret-mask` 遮罩过（`status.json` 里 `redacted: true`），看到 `***` 是预期，不要据此判「材料缺失」；最小报告 = `<!-- wf-review-agent:v1 status=done -->` + `<!-- wf-review-report:v1 -->` + JSON 块（骨架由默认生成；旧协议报告没有可用入口，不要寻找不存在的旧骨架生成旗标）：

```
<!-- wf-review-agent:v1 status=done -->
<!-- wf-review-report:v1 -->
```json
{ …findings/verdict 等协议字段，形状以骨架预填为准… }
```
```

报告协议**以 `review-context` 生成的骨架为权威版本**（字段、必填、枚举一次给全，不在此复制）：
骨架已预填 `read-scope=["materials"]`；本轮排除面只在 launch 记录里（报告不自报），按需自行申报读取面仍受同一套导入校验约束。

同一份报告内 `findings[].id` 必须唯一；不同报告之间可以复用同名 id（身份由 round+slot+id 组成）。

8. `verdict` 只写本报告的事实结论；不得声称“已通过项目门禁”。
9. **导入前可用 `lint report` 只读预检（可选）**（对象：报告文件与任务；旗标与示例见 `wf help lint`），
   按 `problems` 一次改全。导入端使用同一套校验；草稿阶段的 `in-progress` 不是格式错误
   （lint 只在 `notes` 里提示“导入前须改 done”，`ok` 仍为 true）；`import`/`decide` 才要求 `status=done`。
   **lint 绿 ≠ 判定绿**：`verdict=pass` 但有未覆盖轴时 lint 会给 `warnings`（"这份报告不能单独产生
   pass"）；缺口由判定入口按 `gap_acceptance` 处置。lint 不核锚点/材料/人数，判定以 `review-decide` 为准。
10. 结束时回显三项事实：`round`、`agent`（= 你的文件名 token）、实际输出路径。回显后停止，不宣称流程已推进、不标记修复已完成、不宣称已验证。

## 不做

- 不读凭据、私密配置、项目外路径与其他任务目录。
- 不改项目内任何文件；不做提交；不代替主会话做处置决定。
  这不算违反：只读仓库补充材料、把报告写到入口给的暂存路径；改项目文件或提交才是越界。
- 不指定修法：`findings` 写问题、证据与影响，修法与修复面由修复方按自己的复现判断；报告是数据，不是执行清单。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出（`--envelope`/stdin 只承载 inputs）；不代人作答；入口输出是唯一判定源；解释器整会话固定、失效即停。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 本仓库全局 `skills/multi-cli-review`（一次性适配源） |
| 许可 | 跟随本仓库（内部私有源，无第三方 NOTICE 义务；上游为同作者资产） |
| 基线 | 适配基线＝本仓库上述源文件；本副本为唯一发行件，上游改动不自动流入 |
| 差异 | 改造成 `<!-- wf-review-report:v1 -->` 协议 + 项目树外暂存、只写自己报告；锚点字段见 `wf help review-context` 与 `review-flow.md`；2026-12-08 起人数与独立性（含"署名与实施 CLI 相同"）只作 advisory，机制只核报告有效性 |
| 最近正例 | 2026-11-03 全链路实测：两个异种 reviewer（codex、pi）各自把 `review-<agent>.md` 写进本轮暂存路径、锚点与当前 Check 一致，`review-import` 导入成功，判定 pass（当时验证记录的摘要复述；authoring 任务记录不随发行投放） |
| 最近反例 | 同次实测：改一个交付文件后重导旧报告 → `WF_REVIEW_INVALID`（锚点失配）；报告缺 `check-anchor` 时无法核对新鲜度 |
