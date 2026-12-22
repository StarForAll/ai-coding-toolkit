# 审查流程（review-flow）

> 复杂任务在 Check pass 后、人判前由人打开审查会话：**另开一个独立 reviewer 会话；同一 CLI 的新会话即可，条件允许时换不同 agent/CLI 更好，但不是前置**（完整口径见本节「适用范围」）。
> 报告只写项目树外的暂存目录；导入由主会话完成；判定由入口按已落盘事实与 AI 声明推导；声明本身不被机制验证。
> 报告是辅助证据，不是任务清单：修复侧先质疑报告的覆盖/证据/因果，再自行复现/定位、按根因收敛到关联面；不打补丁、不引入新问题、不遗留，`verified` 关闭要有自己的执行/产物证据（误报/重分类走 `disputed`；判断口径见 `wf-repair-loop` 0 节）。

## 适用范围（最低验证需求）

多 CLI / 多 agent 是**使用指引，不是机制门禁**：机制只核报告有效性（结构/锚点/摘要、finding 关闭证据、主会话复核、规划与 Check 仍有效）；人数、是否换了另一个 agent/CLI、署名是否与实施 CLI 相同，全部由使用人把握，只进 `facts.advisory`，不阻断判定。完整口径见设计稿 §6.5；本节只保留操作后果：

- 不设专用接受/撤回入口；判定不依赖任何“接受”签名。
- 报告没到齐时按**已导入的报告**判定；至少一份有效报告即可产生结论（没有"未到份数"这类事实）。
- 只认最新轮：旧轮报告只作留档，不参与判定；判定即固定本轮证据集合，之后导入/替换的报告要进入结论须开新一轮。**A2（2026-12-21）**：发起空新轮（该轮及中间新轮无已导入报告、主会话复核、判定或处置记录）不使旧 pass/豁免失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象，已导入 blocking 仍由全历史 C2 阻断。
- `--unavailable` 只用于“一个 reviewer CLI 都起不来”；无豁免时复杂任务暂停或异常退出，不以环境不足降级为轻量、不伪造 pass。人明确豁免时用 `review-decide --unavailable <声明> --waiver <人签文件>` 留痕：先用 `review-decide --waiver-draft <文件>` 生成骨架（机制预填 `task/round/check_id/check_anchor`），由人只填写 `by/at/quote/source`；正式执行核对原始豁免绑定的对象，不能把旧豁免重新绑定到变化后的 Check；机器不能自行豁免，豁免记录不把 verdict 改成 pass。

## 控制步骤（scope=control，不进 gate）

### control.review.launch [record · repeatable]

- 时点：审查发起动作结束
- enforcement: `wflib/review.py::launch`
- 动作：记录实施 CLI 声明、锚点与材料范围，写一份轮次公共 `request.json` 并回显可粘贴的 skill 调用文本。
  **不声明审查份数**（2026-12-12）：报告文件名 `review-<agent>.md` 就是报告标识，来几份就按几份判定；
  没有"未到份数"这类事实，准入只看报告有效性。
- 出口：无有效 Check pass → `WF_CHECK_FAILED`；请求形状不合格（`submitted_scope.diff` 不是带 `paths` 的对象）→ `WF_REVIEW_INVALID`。实施 CLI 相同不拒绝（只进 advisory）。

### control.review.import [record · repeatable]

- 时点：单份报告导入结束
- enforcement: `wflib/review.py::import_report`
- 动作：核协议块、元数据、报告标识与当前锚点后原子发布到任务目录并记录哈希。
  报告列出实际 `read-scope`，路径须相对仓库且避开 launch 登记的排除面。
  材料由 `review-context` 根据 Check 派生，同一锚点续写时复用已物化的材料。
  **同轮修正报告（2026-12-22 对齐）**：判定前同一轮/同一报告标识可写入新字节，旧摘要追加进该导入记录的
  `revisions[]`（不开新一轮）；判定后不同摘要一律拒绝（换报告要换轮 `review-launch`）。同摘要重复导入是幂等的，
  重建导入记录时保留已有 `revisions[]`——一次无变化的重复导入不清空修订历史。
- 出口：锚点失配/协议不支持（含 `wf-review-v1` 旧报告）→ `WF_REVIEW_INVALID`；报告不在其暂存目录 → `WF_PATH_INVALID`。

### control.review.decide [record · repeatable]

- 时点：审查判定动作结束
- 前置：**结论只属于最新一轮**（最新 `review-launch` 的轮次）；缺省轮次也取最新轮，
  被新轮取代的未决旧轮不再被缺省选中（它的报告判不了，只可显式 `--round` 查看/导入留档）。旧轮已有结论时只读保留
  （`review-status --round <n>` 可看），重判旧轮会被拒并指向"用最新轮判定 / 开新一轮"；
  `--register-only` 不受此限，它不产生结论。归档绑定的空新轮例外按上文 A2；判定入口仍只允许最新轮重判。
- enforcement: `wflib/review.py::decide`
- 动作：先核主会话五轴复核（`--main-review`；`--main-review-draft` 只生成待填骨架），再按导入报告与主会话复核推导 pass/fail/unavailable，并记录逐条处置。报告是辅助证据（判断口径只在 `wf-repair-loop` 0 节，本处不复述），覆盖由两源合并。`--unavailable` 可附 `--waiver <人签文件>`：人明确接受本轮无可用 reviewer；文件由 `--waiver-draft` 预填当前任务/轮次/`check_id`/`check_anchor`，人补 `by: human:<来源>`、`at`、`quote`、`source: user-declared`。入口核对原决定绑定的任务/轮次/Check；对象变化后重交旧文件被拒，须重新生成骨架由人确认。无豁免仍为 `WF_REVIEW_UNAVAILABLE`，豁免后记录仍为 unavailable 但任务可按已豁免收尾；豁免不放行未关闭 blocking。
  已导入的报告不足发起时预期的份数时按已有报告判定（未到份数进 `facts.advisory`），要不要等齐由你判断。
  最小复核只需填写亲自复核的轴，显式用 `adopt` 声明采信范围。轴的 `sources` 只认 `main` 与本轮已导入报告的槽位名。
  省略的轴仍须由采信报告覆盖，或按缺口通道处置。
- 出口：**人数不足、署名与实施 CLI 重叠、同一 CLI 产两份报告只进 `facts.advisory`，照常判定**（2026-12-08：审查独立性由人把握，机制只核报告有效性）；主会话复核缺失/不合规、报告自述与报告标识冲突 → 拒绝输入、不产生判定结论（`WF_REVIEW_INVALID`；缺人签才交人时用 `WF_SEMANTIC_DECISION`）；**关闭证据不可解析或只有报告/计划/判断陈述 → `WF_REVIEW_INVALID`，同样不产生结论**；一个 reviewer 都起不来 → 无豁免为 `WF_REVIEW_UNAVAILABLE`，人明确签发 `--waiver`（旧文件绑定对象变化即拒）后按已豁免收尾；
  主会话复核与报告都未覆盖的轴 → `WF_SEMANTIC_DECISION`，facts 给 `uncovered_axes`、`covered_by` 与两条出口
（主会话补轴 / 人签 `--gap-acceptance`）。允许接受时，保存 `facts.gap_acceptance_draft` 为确认文件，由人填写 `by`、`at` 和 `quote`，保留预填的来源、对象、Check 和轴集合。
  经复核核实的关闭记录绑定当次 Check。缺少该绑定时，重新用当前有效 Check 提交关闭处置及证据。
**发起后、判定前不要改交付内容**：锚点是唯一新鲜度门禁，内容变了本轮报告就在 import/decide 被判 `WF_REVIEW_INVALID`（`check-anchor mismatch`）而作废——要改就改完再发起，已发起则改后开新一轮；采纳建议放在 pass 判定之后（见下）。
判 pass 之后采纳 reviewer 的 `suggestion` 不要求新轮：改完一批 → 重跑 Check →
`task-check --post-pass-adoption <文件>` 记一次采纳（`review_binding` 按它继续成立）；超出建议范围的
任何内容变化仍要新 Check + 新轮。一个 reviewer 会话可连续服务多轮（每轮重跑 `review-context`）。
输入成立且有未关闭 blocking 的**正当不通过** → `WF_REVIEW_FAILED`（与输入不成立分码；修复与重开轮的完整路径见 `wf-review-action`「fail 之后」）。
