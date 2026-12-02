# 证据与复核记录（r3）

结论基线：`96ea1b0a`（wf 0.0.32）当前源码；外部报告 a/b 写于同一基线。
会话原文已从 Codex rollout 提取到 `research/transcripts/`（session 1–4；原文含会话细节，**不入库**，只保留在本机作证据；本文件的结论与逐轮 review 已摘录关键事实）。`/tmp` 中的导出 md、`/tmp/wf-find-*.md` 与 zcode 日志在本机已不存在，无法按原路径读取；本任务以 jsonl 提取文本为会话证据，以源码/测试为机制事实。

## 1. dogfood 会话事实（用户实际遇到）

| 事实 | 证据 |
|---|---|
| 审查第 1 轮被 `single-provider` 拒绝，原因是两份报告命名/状态头不符合 `review-<agent>.md` 协议；用户连续要求改名/修正 | `session_4.txt` 中 `WF_REVIEW_INVALID / single-provider`、用户「不是两份报告吗，怎么又变成了单reviewer」 |
| action 侧只登记处置、未修代码，用户多次追问「为什么不执行修正操作」 | `session_4.txt` 用户轮「为什么不执行修正操作，其建议如果是当前任务需要的……就去修正」 |
| 两轮审查额度 + 锚点失效使审查无法继续，用户要求「手动跳过当前 wf 框架存在的缺陷」「手动改文件」 | `session_4.txt` 用户轮「如何实现task-rework 能力交付」「那当前直接将旧报告修正到最新的锚点，手动跳过当前wf框架存在的缺陷」 |
| 目标项目内直接改了 `.wf/lib/wflib/cli.py`、`review.py` 等框架资产来加 `review-restart`/`review-reauthorize`/`reopen-reviewed`；这些入口在当前源树中不存在 | `session_4.txt` 的多段 apply_patch；当前 `grep -rn "review-restart"` 无结果 |
| 首个初始化任务经历 generation 未携带、决定 choice 不被接受、批准摘要因 JSON 转义改变、归档决定缺 `object_digest` 等多次往返 | `session_1.txt` 的 `WF_GENERATION_STALE`、`approve-light` 被拒、`WF_APPROVAL_MISSING`、归档缺字段 |
| 连续小任务每次都重新 `$wf-start`、换对象需会话轮换，用户在第 2/3 个会话出现「新会话仍绑定旧任务」的排障 | `session_2.txt`/`session_3.txt`/`session_4.txt` 开头与 `session_4` 用户轮「当前是新会话，判断为什么当前还是绑定旧任务」 |

说明：这些是 2026-11-08 的旧版本行为；本任务只把它们当作「用户实际感受/工作流断点」的背景证据，不把旧版本缺陷直接当 0.0.32 的缺陷。

## 2. 报告 a 的逐项复核

| 报告项 | 判定 | 依据 |
|---|---|---|
| §1.1 默认规则、正面授权、指引就地 | 准确 | 设计稿 `:42`、`:46`、`:58`；与 dogfood 里 AI 在授权内自行诊断/修复的行为一致 |
| 路由表过长、复述 `facts`/`next`，形成第二套弱状态机 | **成立** | `states.json` 的 `next_by_position` 已经是状态→下一步命令的唯一映射；`wf-continue` 路由表首行 >400 字符并复述同一映射 |
| 「强度如实声明」行过载 | **部分成立（可读性，不是失真）** | 内容与实现一致；问题是把 `review-decide` 的机制细节塞进「原则」行 |
| 压缩后 spec 重读「若你不能确认」不可判定 | **成立** | `task-flow.md` 的表述停在「要求确认」，没有收敛动作；护栏②要求写到可执行动作 |
| 主会话五轴覆盖并集应由机制算 | **不成立** | `review.merged_coverage` 已计算并回显覆盖；AI 要填的 `reliance`/`sources` 是语义采信，不是机器可代产的集合运算 |
| `expand` 记录应绑内容摘要 | **不成立** | `expand` 是「先授权后改」，确认时目标内容尚不存在/尚未改；绑摘要会使确认在 AI 正常编辑后立即失效。`delete`/`repo_rules` 的摘要顺序不同，不能类比 |
| 压缩 epoch | **不成立/超范围** | 需要宿主 compaction 通知；wf 的契约是不依赖 hook。可改为无机制的「压缩后重读依赖规则」 |
| 双轴结论后不重跑正式验证 | **不成立（已有相反裁定）** | `run_single_verification` 与 `check.py` 明确「输入面不在锚点内，不能复用」；报告 a 的建议会重新引入 2026-12-02 已修的误判 |
| `deferred_suggestions` 无 finish 消费点 | **成立** | 仅 `review.py:1501` 记录；`_archive_draft`/wf-finish 未投影 |
| 审查材料只含通过日志 | **不采纳为缺陷** | reviewer 拿到的是「当前 Check 的结果」；红运行属于 TDD 开发证据，不是当前 Check 证据。加入会增加外发面。可在候选表登记，不在本轮改 |
| 审查身份=文件名 | **已知边界，不改** | 设计稿 §1.5/§6.5 已声明自报不防伪；改身份机制超出报告范围 |
| 人签类型多、`--draft` 两次往返 | **已知 UX 摩擦，不改** | 属操作成本；没有证据表明导致放弃，且有骨架兜底 |
| 维护组待提交噪音 | **已知摩擦，不改** | 设计稿 §4.2 已把维护组与真脏区分；归档预览不是唯一核对面 |
| stop 单选、混合提交不支持 | **人裁维持，不改** | 设计稿 `:303` 2026-11-30 人裁；改 wip schema 是大改，不在本轮 |

## 3. 报告 b 的逐项复核

| 报告项 | 判定 | 依据 |
|---|---|---|
| 实例缺少必需产物仍可正常终态 | **成立** | `runs.py:2026` 记录 `exists`；`:2494` 在任务归档后直接记 `satisfied`，未核 `output.required`；`run finish` 只核 `kind=satisfied` |
| 外部变更核对可采到较新失败之前的旧通过 | **成立** | `check.py:1067` `_ai_external_problem` 倒序扫运行，遇到 fail 记 reason 后 `continue`，仍可能命中更早的 pass；可选验证未被验收引用时正式 Check 不重跑 |
| 动作略过规则与设计分叉 | **成立（两半）** | `check.py:2236` 只拦 `required and not skip`；`required=false` 无 skip 的 waived 被接受，且其动作级人判点被移除。`execution.actions[].result` 没有 `plan_version`，replan 后旧 done/waived 继续生效 |
| 实例验证在批准与 Check 用两套判据 | **成立** | `tasks.py:2562` 批准侧比对 `existing_project` 的 invocation/consume_at/required；`check.py` 的 `check_step_contract` 只核文件、块、同名 id、consume_at，不核 invocation/required |
| 归档草稿不显示 `preexisting_in_scope` | **成立** | `scope.classify_candidates` 产出该事实；`_archive_draft` 只列 `pending_delivery_paths`，不区分开工前既有路径 |
| 小修复补验证要重批 | **不成立（已有正确分工）** | 补测试文件属 AI 自决；只有新增/改正式验证项（改验收证据）才是规划变化。诊断命令本身不需要写进 plan |
| 长验证双倍成本 | **不成立（已有相反裁定）** | 同 a 的复跑项；锚点覆盖不了命令输入，复用会误判 |
| 插单/交接/复杂审查摩擦 | **已知取舍，不改** | 都是 2026-11-30 前后人裁的边界；本轮不推翻 |
| §1.1 人签清单漏 writer-handover 接收决定 | **成立（文档准确性）** | §4.4 要求人确认接收会话/对象；§1.1 封闭清单未列 |
| 机制稿单 reviewer 复用口径过宽 | **成立（文档漂移）** | 机制稿写「按任务持续有效」；设计稿与 `reusable_single_acceptance` 要求同任务、同提交范围、同 `plan_version` |

## 4. 本轮采纳的修正面

**机制（有明确消费点，可稳定计算）**
1. `outputs[].required` 在步骤记 `satisfied` 前核真实落盘；`run finish` 重核。缺产物给可执行出口。
2. 外部变更证据按「同一验证、同一内容/定义、提交之后」取**最新匹配运行**；较新失败不得被更早通过覆盖。
3. 动作 `required=false` 必须有 `skip` 声明（定义校验 + Check 同判据）；动作结果写入 `result_plan_version`，replan 后旧结果不自动沿用。
4. 批准与 Check 共用 `existing_project` 验证身份核对（id/consume_at/required/invocation）。
5. 归档草稿投影 `preexisting_in_scope` 与 `deferred_suggestions`，让人的最终决策看见来源与未处置建议。

**文档（准确性与收敛）**
6. §1.1「指令分工」收紧路由 skill 边界：不得复述 `status`/`next` 已算出的状态→命令映射。
7. `wf-continue` 路由表改为「命令看 `status.next`，本表只写判断与出口」。
8. `task-flow` 压缩重读改为可执行动作（压缩/接续后重读当前依赖规则）。
9. §1.1 人签清单补 writer-handover 接收决定；机制稿单 reviewer 复用口径改成与设计/实现一致。
10. 设计稿补：必需输出消费、外部证据较新失败、动作 skip/版本绑定、批准/Check 同一身份、草稿投影消费。

## 5. 明确不做的（避免补丁式修正/不引入新层）

- 不新增 `review-restart`/`review-reauthorize`/`reopen-reviewed` 入口；先修本轮真实机制缺口，审查额度/重开属于另一轮设计。
- 不把主会话五轴覆盖并集改成 AI 手算，也不改 `validate_main_review` 的现有校验面；报告 a 的前提不成立。
- 不给 `expand` 绑内容摘要；会给正常扩面制造必然失效。
- 不实现宿主 compaction epoch；不依赖 hook。
- 不把红运行日志塞进审查材料；外发面与证据语义都需单独裁决。
- 不改 stop 混合去向、会话轮换、维护组噪音等已人裁的边界。
