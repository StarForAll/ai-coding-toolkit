# 第八轮外部审查（a/b 两组）的复核与修正

基线：r3 前七轮修正之后的工作树（未提交）。

## 1. 逐条判定

| 条目 | 判定 | 依据 / 处理 |
|---|---|---|
| a.1 缺件的正常终态被写进 Git | **成立（P1）** | `run finish` 先写 `done` 并提交记录+快照，再发现产物漏交；Git 里留下假完成态。已修：提交**之前**核记录组完整（存在 + 被授权），缺件直接停在 persist_pending，不写 done、不提交 |
| a.2 结案期间任务入口仍可写 | **成立（P1）** | `task-start`/`task-check` 共用的 `write_scope`/`require_held_for` 只查暂停/终态/游标。已修：`closing.mode` 存在时两道守卫都按 `WF_SEMANTIC_DECISION` 冻结，并指向对应续做命令 |
| a.3 产物丢失后的恢复提示走不通 | **成立（P1）** | 原字节可能从未进 Git，`task-rework` 拒绝已归档任务，正常结案的 persist_pending 又拒绝 terminate。已修：记录组已无法补齐（缺件/字节不符）时，允许人显式 `run terminate` 接管，记录 `closing.takeover` 并把终态如实改为异常终止；推进/收尾出口同步改写 |
| a.4 动作依赖接受缺件、拒绝合法替代 | **成立（P1）** | 已修：上游 `done` 时核声明产物真实存在；`replacement.from` 支持 `action`（同一任务更早动作产物），与定义校验同一判据 |
| a.5 开工时点验证不核来源 | **成立（P2）** | 已修：`task-start` 对 `consume_at=start` 的验证复用步骤契约的来源解析，来源不可解析即 `WF_VERIFICATION_UNREADY`，不等 Check |
| a.6 双轴顺序强制重复取证 | **不采纳（有意成本，已文档化）** | `wf-code-review` 已写明"双轴结论必须在正式结果前固定，防止事后合理化；长验证预跑一条、正式 Check 重跑全部仍会发生"，并给出预算口径。改为"先跑后写"会削弱结论独立性，属设计取舍 |
| b.1 mechanism 同行新旧两句矛盾 | **成立** | 旧句"start 的 spec-loaded 只报 matched 事实、不提前阻断"已删除，改为"具体路径命中且未读/未策展时开工阻断，`--none` 不能覆盖；纯通配仍推迟" |
| b.2 出口承诺策展但开工面不核策展 | **成立** | 已修：未策展的具体命中在开工面按 "matched rule is not curated" 计入 missing，`task-curate` 成为本面核实的动作，与 Check 的 `missing_curation` 同一要求 |

## 2. 本轮改动面

- `runs.py`：提交前记录组完整性；`closing.takeover`；动作替代支持 `from: action`；恢复出口。
- `tasks.py`：`write_scope`/`require_held_for` 冻结；`task-start` 来源核对；具体命中必须策展。
- `check.py`：`done` 源动作产物存在核对；替代按 `action` 解析。
- 文档：设计稿 §5.2 停止决定、机制稿（结案/预检/动作依赖/开工来源）、机制稿 spec 登记行。

## 3. 行为变化

- 正常结案缺件时不再产生 `done` 提交；Git 历史保持可解释。
- 结案期间任务写入被冻结（与 `run advance` 一致）。
- 正常结案无法补齐时可由 `run terminate` 接管，终态变为 abnormal（留 `closing.takeover`）。

## 4. 残余

- 动作产物仍没有独立的字节记录：本轮只核声明的路径存在；替代支持 project/input/step/action 四类来源。
