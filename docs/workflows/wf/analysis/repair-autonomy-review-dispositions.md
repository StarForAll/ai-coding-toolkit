# 审查回路自主性批：外部审查意见核验与处置（2026-12-09）

> 输入：外部 agent 对 2026-12-09「修复侧自主性」改动的 10 条优化建议（a 组：去残留/简化/降级/收敛/补强）。
> 判据：每条对照 `payload/**` 源码、设计稿/机制稿与既有 2026-12-08 人裁独立核验，不采信建议的结论本身。
> 本文件只作 authoring 留痕，不进入发行清单、不构成产品规则；处置只改被证明有问题的内容，不为"看起来在动"扩范围。

## 1. 成立并已收口

| 编号 | 事实（决定性证据） | 处置 |
|---|---|---|
| 2 `await_material` | `exits_for` 已不产该 token：C4 分支只给 `resume_inflight` / `redecide_round` / `relaunch_review`，`material_missing` 的注释明写"2026-12-08 人裁后不再产出"（`review.py:5344`）；`test_repair_scope.py` 已断言动作集不含它。但 `wf-repair-loop` 动作表仍列该 token 并称"旧轮历史记录里可能出现"——旧轮实际也只走重判/重发 | 从动作表删除该行，标题"十个动作 token"改"九个"；`test_repair_scope` 的 token 清单同步为九个，并加 `assertNotIn("await_material", loop)`，锁住"文档不列永不出现的出口" |
| 9 skill 密度 | `wf-review-action` 仍复述 help/机制稿已有的取值与贡献规则：覆盖的 none/partial/primary 贡献、形制容错的字段清单与 `--strict-form`、`implementation_cli_source=reused`、锚点后果的逐类展开。设计稿 §1.1 的纪律是"字段形状只在 `wf help`，skill 只写判断/事实语义/收敛动作/指针" | 压缩四处为判断 + 指针：覆盖并集按采信计算（贡献规则见 help）、形制默认容错与硬拒边界、换实施 CLI 显式声明（复用规则见 help）、锚点后果判断（完整口径指向 `wf-continue`/`wf-repair-loop`）。不删判断句与测试锚点；另修正 `finding_review.check` 的中文值误写风险——改为英文枚举 `verified`/`disputed`/`unable` + 中文含义，拼写以 help 为准（机制只认英文） |

## 2. 维持既有裁决（重开需人）

| 编号 | 判定 | 理由（决定性证据） |
|---|---|---|
| 1 `--single-reviewer-acceptance` 族 | 维持 2026-12-08 人裁 | 该记录不是"无消费"：`acceptance_projection` 被 `review-status`、`archive --draft` 预览与判定 facts 读取，是人在收工前看的残余风险留痕；人裁原文明确"仍可写并回显…只是留痕"，"撤回后同签名不复活"也是裁决的一部分。删除会反转人裁，不是实现层清理。证据：`review.py:1747/1769/1878/5652`；设计稿 §6.5；README §6 |
| 4 不可核实证据三态机 + `wf-review-accept-unknown` | 维持设计稿 §6.5 / §1.3 | ①"`review_binding` 三重摘要已能发现损坏"不成立：`review_binding` 只核**结论引用**的报告（`gates.py:621` 起），C3 覆盖的是尚未形成结论、未被引用、或所属轮最新 verdict 不是 pass 的不可核实报告（`review.py:5231/5314`）——两层不是同一层；②`wf-review-accept-unknown` 是设计稿 §1.3 登记的"人裁放行步骤 skill"，不是新层级；删除会去掉"证据不可恢复"时正常归档前唯一的人裁出口，任务只能异常归档。要收敛需人裁并同批改 §6.5/§8.2 的 C3 行 |
| 6 `implementation_cli` 校验 | 维持 2026-12-08 人裁的"唯一机制用途" | 设计稿 §6.5 明文把该字段的机制用途收窄到"换实施者后旧结论失效"，并点名 `gates.review_binding`（`gates.py:702-706`）；这是**人裁后保留**的一条，不是漏网。改成 advisory 是判定口径变更，须人重新裁决；当前状态下它只在两轮 launch 都声明了不同 CLI 时拒绝，复用缺省已避免漏报 |
| 7 旧轮留档导入 | 维持 review-flow 的既有口径（与设计稿 §6.5「结论只属最新轮」一致） | 旧轮报告导入是**项目内持久留档**：暂存目录在项目树外、可被清理，不能替代任务目录证据（`review-flow.md:22/57`；`review.py:4107/4414`）。"留档、不参与判定"正是"不产生判定分支"的形态；删除会破坏"reviewer 已完成的工作可入库"的承诺。`evidence_drift`/`stale_extra` 还覆盖"判定后新导入"的最新轮，不是旧轮专用 |

## 3. 不成立 / 无证据（不实施）

| 编号 | 判定 | 理由 |
|---|---|---|
| 3 旧协议 `materials.identity` 设删除时点 | 不实施 | "旧报告绝迹"没有可核触发点；设计稿明确旧协议只读兼容，当前分支无维护写入面。按 charter T5.3，"将来可能需要"不构成变更证据；要立候选须先给出可测量的绝迹条件 |
| 8 五轴固定枚举登记观察项 | 不实施 | "机械并集诱导形式化 basis"是风险假设，没有 dogfood 打回数据。设计稿 §4.3/§8.2 的观察项要求可测口径与实际样本；无样本时新增观察项会变成待办池（charter T6.4） |
| 10 验证 minimal 成为默认路径 | 不实施 | "minimal 是否成为默认路径"是使用观察，不是机制缺陷；`test_review_minimal.py` 已覆盖最小形态可用，真实占比需 dogfood 数据。没有数据时引入"默认协议"判断会新增一层选择 |

## 4. 超范围 / 与设计冲突

| 编号 | 判定 | 理由 |
|---|---|---|
| 5 锁存活探测面与 `task-abandon` 提交移出锁内 | 不实施（超范围且与设计冲突） | 与 review/repair 自主性无关；设计稿 §8.2「互斥与锁生命周期」明确要求"异常退出经持锁标记/存活探测/人确认恢复"，反例明确列"PID 消失即当空闲"。删存活探测/`LockUnavailable` 会直接改变已验收的锁恢复语义；`task-abandon` 提交移出锁内是另一条已登记待办，不能在本批捎带 |

## 5. 未改与边界

- 保留 review 的"不要动"清单：锚点/指纹/Check 有效性、关闭证据类别 `v:/p:/d:`、K4b 与 `f:` 自指拒绝、主会话复核判定前置、blocking 未关闭不得 pass、flock 互斥本身。
- 本批只改 skill 文档与对应断言；不改判定、字段、原因码、版本与发行树，不新增 skill/层级。
- 验证：`test_repair_scope`、`test_dogfood_round3` 定向通过；全量 `python3 -m unittest discover -s scripts/tests` **2741 例 OK（skipped 43）**；`check-wf-analysis` 0；`check-doc-refs` 0。发行树不手改、版本不随本批 bump。

## 6. 第二轮外部审查（2026-12-09，骨架提示）

| 编号 | 事实（决定性证据） | 处置 |
|---|---|---|
| b-1 `--plan-draft` 的 `evidence_refs` 提示漏 `d:` | 机制 `OWN_EVIDENCE_PREFIXES = ("v:", "d:", "p:")`、`wf help review-decide` 的 `--plan` 输入说明与校验、`.trellis/spec/docs/wf-delivery-discipline.md` 的关闭证据行都是 `v:/p:/d:`，唯独生成给 AI 照填的骨架只列 `v:/p:`——骨架是实际填写面，提示不全会让"修复体现在当前锚点差异位置"（`d:`，有差异位置时）被漏用 | 骨架补 `d:<当前锚点差异位置，有差异时>`；新增 `test_dogfood_round3` 断言骨架块包含 `OWN_EVIDENCE_PREFIXES` 的每个类别，防再次漂移 |
| b-2 `f:` 自证按 finding_id 匹配会误拒同名 id 的别条引用（审查方自行判定"无害、不提"） | `f:` 只是随附引用，`verified` 关闭必须另有 `v:`/`p:`/`d:`；`disputed` 关闭不要求 `f:`，误报可在 `reason` 里写明。误拒不改变关闭成立性 | 不实施。若未来 `f:` 成为独立关闭证据，再按 `(round, slot, id)` 三元组收紧；当前改它会新增无消费的字段，违反设计稿 §1.1 判据句 |

- 未改：不把 `d:` 从通用可解析证据表里删除（它在"标准变更/沿用"的 judgment 面仍可解析；关闭面至少一条 `v:`/`p:`/`d:`，其中 `d:` 只在当前锚点存在差异位置时才可解析）。
- 验证：`test_dogfood_round3` 44 例 OK（新增 1 例）；全量 `scripts/tests` 2741 例 OK（skipped 43）；`check-wf-analysis`/`check-doc-refs` 0。发行树不手改、版本不随本轮 bump。
