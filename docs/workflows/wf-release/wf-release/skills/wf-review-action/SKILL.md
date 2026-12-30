---
name: wf-review-action
description: 当 review-import 后需要逐条处置审查发现时使用：读指定轮次已导入报告，汇总发现并准备处置。
disable-model-invocation: false
---

# wf-review-action

主会话（该对象的推进者）在 `review-import` 之后使用。它汇总报告、准备处置；本轮之后的**范围内修复仍由本会话完成**——reviewer 不修代码，写处置记录也不等于修好。
报告是**待质疑的假设清单**，不是任务清单：先核它的覆盖/证据/因果，再自己复现/定位、按根因收敛到关联面；不打补丁、不引入新问题、不遗留（口径见 `wf-repair-loop` 0 节）。

## 步骤

**命令与对象**：`review-import`（任务、轮次）导入本轮已完成报告（重复调用幂等）→ `review-decide`（主会话复核 + 本轮处置）。
判定前可以修报告：形状写错时改同一份报告后同轮重导即可（旧摘要进 `revisions[]`）；判定之后同一轮不能换报告，要换就 `review-launch` 开新一轮。轮次显式给：缺省取**最新轮**（它必须未判定）；已判定/被新轮取代的旧轮不能判定，查看用 `review-status --round <n>`。旗标拼写、决定/复核文件的字段形状与示例只在 `wf help review-import` / `wf help review-decide`。

1. 导入后读 `facts.imported_agents`；报告正文在任务目录 `review/` 下。若本轮 launch 的 `scope.narrowed` 为真，报告只覆盖交付集合的声明子集；在相关轴 `basis` 写清未选路径是否相关、能否补证、还剩什么风险，只有确实留下需要人接受的残余风险时才登记 judgment。
2. **主会话复核**：写 `protocol`/`task`/`round` 与自己的 `main_findings`（可为空；只填 `verdict` 的骨架也可），**协议字段必填**。最小复核文件示例：

   ```json
   {"protocol": "wf-main-min-v1", "task": "<任务 id>", "round": 1, "main_findings": []}
   ```

   用 `--main-review-draft` 生成的骨架时，按 next 填 `verdict` 即可（有 blocking 时逐条填 `check`/`basis`）；`adopt`/`axes` 是可选富字段（空占位按未采信/未覆盖处理），不进入门禁。只有 `protocol`、缺 `task`/`round` 或原样未填骨架（无 `verdict` 也无 `main_findings`）都会被 `WF_REVIEW_INVALID` 拒绝。

   五轴、逐报告 `report_review`、逐 finding `finding_review`、证据前缀或缺口人签均不进入门禁；这些字段只作可选富输入。**报告锚点必须与当前 Check 一致**（入口按当前工作区重算，失配即该轮报告无效、开新一轮）。判 `fail` 必须指回未关闭的 blocking finding；判 `pass` 不能覆盖未关闭 blocking。
3. 先汇总、再自己核：列出共识、分歧与互相矛盾的事实，标明来源 agent 与 finding id。**reviewer 报告是辅助证据**：报告未覆盖的轴，你能核实就自己补；补不了才交人。每条 blocking 的处置按 `wf-repair-loop` 0 节走（先自己复现/定位，再定修复面）。
   - 只有 blocking finding 需要逐条处置；非阻塞建议可延后。
   - 主会话自己核实、reviewer 未提出的 blocking 写进 `main_findings[]`。
   - 缺陷落在已批准验收项/验证/spec 条款之外时，先判断是否仍在原触碰面内、能否直接修：能修就继续修，并把 `assertion_ref` 写成 `t:<触碰面内路径>`、finding 同时补 location；只有要改验收/承诺/授权或需人确认残余风险时才登记 judgment。
   - 报告未到齐时，可先用 `review-decide` 的登记入口提交已核实 `main_findings`（不产生 verdict）；正式判定按已导入报告进行，至少一份有效报告即可判。
4. 对要处置的 finding 逐条给出去向：已修复/已核实写 `resolved`、误报/重分类写 `invalid`（这两类才关闭），其余 `deferred`/`rejected` 只留痕不关闭。关闭只认 `resolved`/`invalid`，不再要求证据前缀或逐 finding 核实；误报/重分类在 `reason` 写清性质。复核人必填；reviewer 报告的 finding 不得由它自己复核，主会话自己提的 `main_findings` 可由主会话复核关闭。
5. 把处置写成处置文件元素数组，再交 `review-decide`。
6. 驳回必须本地核实；「作者不认可」不是证据。

## 处置（只有 `resolved`/`invalid` 清零）

只有 `resolved`（已修复/已核实）与 `invalid`（误报/重分类）会关闭；其余 `deferred`/`rejected` 只留痕不关闭。误报写 `invalid`，不要用 `rejected` 表达不同意；`resolved` 表示处置结果已成立。

## 处置时机

`review-decide` 按**当前工作区内容**重算锚点；代码改过之后旧轮报告就失配，在旧轮补处置必被拒。误报/重分类可随 fail 轮一并写；「已修复」随修好 + 重查之后的新一轮 `review-decide` 捎带。

## fail 之后

1. 在**当前批准触碰面内**修；要碰面外路径先走 `authorize record` 的 `choice=expand` 或回 Plan 扩范围；按根因与关联面修，改动后重跑受影响的验证。
2. 重跑 `task-check`（旧 Check 与旧锚点一律失效）。
3. 新锚点上 `review-launch` 重新判。`review_binding` 核结论绑定当前 Check 且属于有效轮；换实施 CLI 只影响独立性 advisory。

- 轮次不设上限；"这轮算过"的唯一依据是 `review-decide` 的 pass 加上既有 disposition 关闭事实。
- 没有未关闭 blocking 后准备收工材料（Check 结果、未核实项、待提交路径），交人调用 `wf-finish`。

## pass 之后

- 纯建议**不阻塞收工**。按价值判断本轮是否采纳；采纳时按根因与关联面修，不引入新问题。
- 采纳建议不要求新轮：改完 → 重跑 Check → `task-check --post-pass-adoption <文件>` 记一次采纳。超出建议范围（blocking 修复、自己发现的缺陷、扩面）一律新 Check + 新轮。
- 明确不采纳的留档并写明理由；未处理的进 `deferred_suggestions`，不必逐条补理由。

## 判定边界

`review-decide` 的 pass/fail 由入口按已落盘事实与 AI 声明推导；本 skill 不给 verdict。**独立性不参与判定**，只进 `facts.advisory`。

## 纪律

- 运行纪律见 `.wf/workflows/session-flow.md`「运行约定」：对象由显式 `--task`/`--run` 给出；不代人作答；入口输出是唯一判定源；运行期每次解析执行器；失效时按入口提示修复。

## 来源与差异

| 项 | 值 |
|---|---|
| 来源 | 本仓库一次性适配源 `skills/multi-cli-review-action`（非当前路径，不以路径作基线） |
| 许可 | 跟随本仓库（内部私有源，无第三方 NOTICE 义务） |
| 基线 | 适配基线＝该源文件最终适配版本的内容摘要 `sha256:e882c998793825b2290354005f3081a7661086648a7ac0ee1379cfde6d86186a`；本副本为唯一发行件，上游改动不自动流入 |
| 差异 | 只读指定轮次并先汇总后决策，写回 dispositions 而非直接改记录；2026-12-28 裁剪五轴/逐报告 reliance/逐 finding 核实/证据前缀/缺口人签等协议 |
| 最近正例 | 2026-11-03 全链路实测：两异种 reviewer 的报告按轴汇总、主会话复核后，把处置写成 dispositions，`review-decide` 据此判 pass |
| 最近反例 | 主会话复核缺失时 `review-decide` 拒绝输入、不产生 verdict；同一 CLI 出两份报告只标 `duplicate_reporter` 并照常判定；报告身份只来自文件名 |
