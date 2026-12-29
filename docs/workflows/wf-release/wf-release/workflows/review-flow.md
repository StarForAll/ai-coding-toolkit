# 审查流程（review-flow）

> 复杂任务在 Check pass 后、人判前由人打开审查会话：**另开一个独立 reviewer 会话；同一 CLI 的新会话即可，条件允许时换不同 agent/CLI 更好，但不是前置**。
> 报告只写项目树外的暂存目录；导入由主会话完成；判定由入口按已落盘事实与 AI 声明推导；声明本身不被机制验证。
> 报告是辅助证据，不是任务清单：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；未关闭 blocking 阻断归档。

## 适用范围

机制只核**报告存在、task/round/check-anchor 匹配、finding 基本字段、blocking 引用存在、verdict 一致、主会话复核存在且不矛盾、未关闭 blocking 阻断归档**。人数、是否换了另一个 agent/CLI、署名是否与实施 CLI 相同，全部由使用人把握，只进 `facts.advisory`，不阻断判定。五轴、逐报告 reliance、逐 finding 核实、证据前缀、accept-unknown、read-scope 与不可核三态已裁剪；已判轮次的证据集合仍固定，迟到/替换报告不能并入原轮。审查不可用的人签通道按 charter T4 保留，只由人签发，机器不自行豁免；覆盖缺口不再设人签门禁。

- 报告没到齐时按**已导入的报告**判定；至少一份有效报告即可产生结论。
- 只认最新轮：旧轮报告只作留档；判定即固定本轮证据集合，之后导入/替换的报告要进入结论须开新一轮。发起空新轮不使旧 pass 失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象。

## 控制步骤（scope=control，不进 gate）

### control.review.launch [record · repeatable]

- 时点：审查发起动作结束
- enforcement: `wflib/review.py::launch`
- 动作：记录实施 CLI 声明、锚点与材料范围，写轮次公共 `request.json` 并回显 skill 调用文本。报告文件名 `review-<agent>.md` 就是报告标识，来几份按几份判定。
- 出口：无有效 Check pass → `WF_CHECK_FAILED`；请求形状不合格 → `WF_REVIEW_INVALID`。

### control.review.import [record · repeatable]

- 时点：单份报告导入结束
- enforcement: `wflib/review.py::import_report`
- 动作：核协议块、对象/轮次/锚点与 finding 基本字段后原子发布到任务目录并记录哈希。同轮判定前同一报告标识可更新，旧摘要进 `revisions[]`；判定后不同摘要拒绝（换报告要换轮）。同摘要重复导入幂等。
- 出口：锚点失配/报告缺失/字段不成立 → `WF_REVIEW_INVALID`；报告不在暂存目录 → `WF_PATH_INVALID`。

### control.review.decide [record · repeatable]

- 时点：审查判定动作结束
- 前置：结论只属于最新一轮；旧轮已有结论只读保留。`--register-only` 不产生结论。
- enforcement: `wflib/review.py::decide`
- 动作：核主会话复核（`--main-review`）存在且不矛盾，按导入报告推导 pass/fail，并记录逐条处置。未关闭 blocking 阻断归档；关闭只认 `resolved`/`invalid`。
- 出口：人数/署名重叠只进 `facts.advisory`；报告缺失、锚点失配、主会话复核缺失 → `WF_REVIEW_INVALID`；输入成立且有未关闭 blocking → `WF_REVIEW_FAILED`；无有效报告可判 → `WF_REVIEW_UNAVAILABLE`（未获人签审查不可用豁免时暂停或异常归档；豁免仍按 charter T4 绑定当前 Check）。

**发起后、判定前不要改交付内容**：锚点是唯一新鲜度门禁，内容变了本轮报告在 import/decide 被判 `WF_REVIEW_INVALID`（`check-anchor mismatch`）而作废。判 pass 之后采纳 reviewer 的 `suggestion` 不要求新轮：改完一批 → 重跑 Check → `task-check --post-pass-adoption <文件>` 记一次采纳；超出建议范围的内容变化仍要新 Check + 新轮。
