# 审查流程（review-flow）

> 复杂任务在 Check pass 后、人判前由人打开审查会话：**建议换一个与实施不同的 agent/CLI**。
> 报告只写项目树外的暂存目录；导入由主会话完成（写权只作诊断，不需要先取得）；判定由入口按已落盘事实与 AI 声明推导；声明本身不被机制验证。
> 报告是辅助证据，不是任务清单：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；不打补丁、不引入新问题、不遗留，`verified` 关闭要有自己的执行/产物证据（误报/重分类走 `disputed`；判断口径见 `wf-repair-loop` 0 节）。

## 适用范围（**最低验证需求**）

多 CLI / 多 agent 是**使用指引，不是机制门禁**（2026-12-08 人裁）：

- **机制只核报告有效性**：结构/锚点/摘要一致、finding 关闭证据、主会话复核、规划与 Check 仍有效。
  这些是可以机械判定的事实，删掉就等于允许"没审也能过"。
- **独立性全部靠人自觉**：人数、是否真的换了另一个 agent/CLI、审查署名是否与实施 CLI 相同，都归
  使用人判断。报告身份是自报文件名、实施 CLI 是自报声明——机制无法区分"同一份工作的自审"与
  "同一 CLI 的独立会话"，所以只把可观察事实写进 `facts.advisory`（`single_reviewer` /
  `implementer_overlap` / `duplicate_reporter` / `slots_not_arrived`），**不据此拒绝判定**。
  `slots_not_arrived` 的差集只来自 launch 声明：旧记录把 reviewer 名当槽位写（身份不可核对）时只给
  `missing_count`，不编造槽位名。
- 人签残余风险接受（`review-decide --single-reviewer-acceptance`）仍可写、会被记录与回显，但它
  不是判定前置；撤回后用同一份签名重交不会复活（回显按撤回态）。它只回答"人知道这轮独立性不足"。
- 报告没到齐时按**已导入的报告**判定；**至少一份有效报告即可产生结论**，未到的声明槽位只进 `facts.advisory`，要不要等齐由你判断。导入、`task-check` 的下一步与
  状态页也都只认最新轮：给旧轮（已被新轮取代）导入报告只作留档，提示会直接说明"不参与判定"；
  旧轮也不能再取材料/建报告骨架（`review-context` 直接拒绝，避免 reviewer 白写一份判不了报告）。**判定即固定本轮证据集合**
  （`rounds[].slots/image` 记判定当时的槽位与报告摘要）：结论只引用这些报告，之后导入或替换的
  报告不并入该轮（在 `launch_facts.evidence_drift` / `evidence_replaced` 与 `stale_extra` 里可见）
  ——要它们进入判定须开新一轮。集合按**该轮**核对，所以新轮判定不会顶替旧轮的集合；
  同一轮在**尚未定稿**时重判（如 fail 轮）仍成立，重判会同时更新该轮记录；但**只有最新一轮**
  能改写当前结论（`reviews.result`）——旧轮结论留在 `rounds[]` 里只读，否则实施 CLI 一变，
  归档门禁会因"结论产生于另一个实施 CLI"拒绝。
- 人签接受这条留痕在 `decide` 的 facts、`review-status` 与收工预览里都**读当前记录**，不读
  "最近一次调用传了什么参数"：重试时省略 `--single-reviewer-acceptance` 不会让有效记录消失。
- **只能由实施者自审时照常审查即可**：独立性（人数/同 CLI/同名）只进 `facts.advisory`，机制照收报告、
  照常判定（2026-12-08 人裁）。`--unavailable` 只用于"**一个 reviewer CLI 都起不来**"——那时复杂任务
  暂停或异常退出（不以环境不足降级为轻量、不伪造 pass）。

## required 步骤

### control.review.launch [record · repeatable]

- 时点：审查发起动作结束
- enforcement: `wflib/review.py::launch`
- 动作：记录实施 CLI 声明、槽位、锚点与材料范围，为每个槽位写 request.json 并回显可粘贴的 skill 调用文本。
  槽位份数只作留痕与提示（缺省 1；要两份在 launch-request 写 `reviewers=2`），不构成准入。
- 出口：无有效 Check pass → `WF_CHECK_FAILED`；声明形状不合格（缺槽位 id、份数非法）→ `WF_REVIEW_INVALID`。槽位声明与实施 CLI 相同不拒绝（只进 advisory）。

### control.review.import [record · repeatable]

- 时点：单个槽位报告导入结束
- enforcement: `wflib/review.py::import_report`
- 动作：核协议块、元数据、槽位与当前锚点后原子发布到任务目录并记录哈希。
- 出口：锚点失配/协议不支持 → `WF_REVIEW_INVALID`；报告不在其暂存目录 → `WF_PATH_INVALID`。

### control.review.decide [record · repeatable]

- 时点：审查判定动作结束
- 前置：**结论只属于最新一轮**（最新 `review-launch` 的轮次）；缺省轮次也取最新轮，
  被新轮取代的未决旧轮不再被缺省选中（它的报告判不了，只可显式 `--round` 查看/导入留档）。旧轮已有结论时只读保留
  （`review-status --round <n>` 可看），重判旧轮会被拒并指向"用最新轮判定 / 开新一轮"；
  `--register-only` 不受此限，它不产生结论。
- enforcement: `wflib/review.py::decide`
- 动作：先核主会话五轴复核（`--main-review`；`--main-review-draft` 只生成待填骨架），再按导入报告与主会话复核推导 pass/fail/unavailable，并记录逐条处置。报告是辅助证据，覆盖由两源合并；修复侧先质疑报告的覆盖/证据/因果、按根因收敛到关联面，再自行复现/定位处置，`verified` 关闭须带自己的执行/产物证据（`v:`/`p:`/`d:`；报告陈述、验收项与判断记录不能单独关闭，`f:` 不得指向被关闭的 finding 自己）。
  已导入的报告不足声明的槽位数时按已有报告判定（未到的槽位进 `facts.advisory`），要不要等齐由你判断。
- 出口：**人数不足、署名与实施 CLI 重叠、同一 CLI 占两个槽位只进 `facts.advisory`，照常判定**（2026-12-08：审查独立性由人把握，机制只核报告有效性）；主会话复核缺失/不合规、报告自述与槽位声明冲突 → 拒绝输入、不产生判定结论（`WF_REVIEW_INVALID`/`WF_SEMANTIC_DECISION`）；**关闭证据不可解析或只有报告/计划/判断陈述 → `WF_REVIEW_INVALID`，同样不产生结论**；一个 reviewer 都起不来 → `WF_REVIEW_UNAVAILABLE`；
  输入成立且有未关闭 blocking 的**正当不通过** → `WF_REVIEW_FAILED`（与输入不成立分码，按 findings 修复后重跑 Check 再发起新一轮）。
