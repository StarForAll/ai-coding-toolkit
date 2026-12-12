# 执行进度（2026-12-12）

## 已完成

| 批 | 内容 | 代码 | 测试 | 文档 | 验证 |
|---|---|---|---|---|---|
| 1 | R1 `run create` 中断续做先于判重、只核后置不重写；R2 删除终态"补释放写权"假事实 | `runs.py` | 新增 `test_run_create_resume.py`（6 例） | — | T0 绿 |
| 2a | R3 删除 `debug_declarations` 人工计数链（含 `_apply_debug_inputs`/`_structured_debug_declaration`/`_debug_idempotency_key`/`_evidence_exists`/`retrospective_evidence_problems` 及其门禁分支） | `tasks.py`/`gates.py`/`cli.py` | 删 1 个文件、改写 5 个用例、4 个 full 套件 | 机制稿 §0.1/§1.3/§3.5/§12.2/§13.2、实现稿 3 处、`wf-diagnosing-bugs`、`task-flow` | T0 绿 |
| 2b | R4 删除材料身份子系统（manifest/五态/`materials_drift`/`stale_cause=materials`/`restored-historical`/报告 `materials.identity`），保留 `--restore` 的报告摘要恢复与 staging 原子发布 | `review.py`/`cli.py`/`tasks.py` | 改写 `test_review_material_fixed`/`test_decide_all_blocking`/`test_review_status_next`/`test_review_minimal`/`test_cli_exit_accuracy`/`test_check_next_route` | `review-flow`、`wf-review` §6、`wf-review-action`、机制稿 §9.1/§9.2、help 文案 | T0 绿 |
| 3 | R5 `plan-q` 只要求唯一（允许跳号）；R6 `task-resume` 的 WIP 变化改为 `wip_changed` 事实；R7 `run resume` 连带恢复 `run pause` 暂停的任务 + `--keep-task-paused` | `tasks.py`/`gates.py`/`runs.py`/`cli.py` | 新增 `test_plan_questions_gap.py`、`test_task_resume_wip_facts.py`、`test_run_resume_task.py` | `wf-grilling`、机制稿 §1.3、设计稿 §4.4、`instance-flow`、`wf-continue`、`quick-reference` | T0 绿 |
| 4 | R8 补齐 C3 出口（`restore_bytes`/`human_release`，与 `split_unverifiable` 同源）；R9 pass 后采纳建议（`task-check --post-pass-adoption` + `review_binding` adoption 分支 + `review-status` facts） | `review.py`/`gates.py`/`tasks.py`/`cli.py` | 新增 `test_repair_scope_c3_exits.py`、`test_post_pass_adoption.py` | 设计稿 §6.5 新段、`review-flow`、`wf-review-action`「pass 之后」、`wf-repair-loop` §3、`wf-review-accept-unknown` | T0 绿 |
| 5 | R10 口径修正（§1.1 一次批准覆盖授权范围 + 验证范围/回归广度入 AI 自决面；`quick-reference` 验证段改权衡句；五处副本对齐；机检加"只跑自己的测试文件"）；R11 §8.2 增 7 条场景行并映射 §12.2 | 设计稿/机制稿/5 份 skill 与流程文档 | `test_repair_scope` 断言随 R8 更新 | 设计稿/机制稿/索引机检 | 四个校验器 + T0 全绿 |

**T0 基线**：2984 例 OK（43 skipped）；**当前**：2986 例 OK（43 skipped）。

| 6 | R12 旧读取面清理（26 项） | `session.py`/`cli.py`/`review.py`/`tasks.py`/`runs.py`/`gates.py`/`check.py`/`spec.py`/`scope.py`/`project_data.json`/`bin/repair.py` | 改写 10 个用例文件（槽位=身份、绑定文件不再读、`submitted_scope.diff` 旧形状被拒、`last_round` 必填、`stored_in` 必填、`legacy_verifications` 删除） | `session-flow`/`wf-continue`/`wf-start`/`wf-finish`/`review-flow`/`wf-repair-loop`/机制稿 §9.1 | T0 绿（2979 例） |

## 收口证据（2026-12-12）

- **T0**：`Ran 2979 tests … OK (skipped=43)`。
- **T2**：`run_all.sh --full --repro green` 与 **基线（HEAD a2b6eb28）worktree 对齐**——FAIL 行集合完全相同
  （12 个，均为既有失败）；`bad` 集合是基线的子集（基线的 `cp4_a8`/`cp5_b12`/`r72` 三个**夹具基础设施失败**
  在本树通过）。本任务**未新增任何失败**。
- **四个校验器**：`validate-wf-docs.py` OK、`validate-wf-design.py` OK（二值场景 100/100）、
  `check-doc-refs.py` 0 problem、`validate-skills.sh` OK（25 skills）。
- **套件改写**（旧机制编码在 full 套件里，按 R3/R6/R12 同批改）：`cp2_tests`（A13 改用运行记录计数）、
  `cp3_tests`（launch 新形状）、`cp5_b345`（B4 声明链退役）、`r40r42_tests`（R42 改为 `wip_changed` 事实）、
  `r71_tests`（审查流程去槽位）、`r80/r81/r85/r86_tests`（退役断言与文档断言）、repro 6 个（`_review_flow`/
  `_review_launch`/`review-identity-c6`/`review-input-independence`/`review-material-pending`/`review-filename-identity`）。
- **spec**：`.trellis/spec/docs/wf-delivery-discipline.md` 增 §31，§29 加"材料身份已被 §31 取代"状态横幅。

## 未完成

- **批 7（R13 旧命令/协议面清理）**：`design.md` §15 的 8 项，**可选、风险较高**，需用户决定是否纳入（默认不纳入）。
- **提交**：等用户明确同意（Phase 3.4）。

## 与 PRD 的口径差异（已按 design 执行）

- PRD R4 写"`review-import` 无 `--restore`"，design §5/§15 明确**保留**（它承担"遗留记录缺登记摘要时
  重导报告"的恢复职责，与材料身份无关）。已按 design 执行：删材料身份耦合参数与语义，不删旗标。

## 待用户决定

- R13（批 7）是否纳入本任务；不纳入则整批推迟，不影响 R12。

## 复审修正（2026-12-12 第三轮，按外部审查意见复核后）

**真缺陷（已修）**

| 项 | 事实 | 修正 |
|---|---|---|
| 机制稿 §9.2 材料段自相矛盾 | 退役声明前置后，旧机制正文（`materials-manifest.json`/五态/`materials_check`/`--restore` 豁免）2055 字符仍在同段 | 删除旧正文；同段"槽位"口径改为"暂存目录按 task/round、槽位即身份"；**pass 后采纳**规则由"一律新轮"改写为 R9 的两条路径（建议范围内记 adoption 不新轮 / 超范围新轮） |
| `review-flow.md` launch 行 | 仍写"为每个槽位写 request.json"（实现只写一份轮次公共 request.json） | 改写为单份 request.json + 不声明份数/槽位 |
| `--as`/`--slot`/`--report` help | 仍写"兼容旧槽位制" | 改为"槽位即身份"与"通常省掉让入口按文件名发现" |
| `write_materials` docstring | 写"由调用方落 manifest" | 改为"不再写材料身份" |
| `run pause` 出口与文档 | next_ 与 instance-flow 仍写"恢复当前任务是另一个决定" | 改为"`run resume` 默认一并恢复；`--keep-task-paused` 或单独 `task-pause` 才需 `task-resume`"（docstring 同步） |
| `write_release` 假事实 | 归档/实例收尾仍回显 `{released: True, already: True}`，而写权已退役、无释放动作 | **整体删除**：`_write_release_fact` 删除、`_archive_next(kept_run)` 只按"实例是否在途"给下一步、runs/tasks 结果去字段、f1_init/f1_candidate_smoke/instance-task-phases/test_terminal_release 断言同批改写 |
| 设计稿"旧绑定只读" | 仍把旧绑定写成"入口可读" | 改写为"对象键与旧绑定"：绑定文件读取已删除，旧目录只是运行态残留；索引行与摘要同批回写 |

**判为决策项（未擅自改）**

- **宽 glob 归属**：未提交、未归属的路径落在批准触碰面内即进 e 桶——机制没有写入追踪，无法机械区分"我的"与"对方的"；缓解仍是"精确 touch_paths + 归档提交由人按精确路径授权"。要改需设计层决定（引入写入追踪或收窄 e 桶）。
- **返工强制复盘**：charter T4 把知识回流列为不可削减项，降级为 AI 判断需人裁。
- **双报告协议 / 小型兼容残留（`enable`、§13 历史章、两枚死码、writer 旧字段、`bindings_present`）**：属 R13 面；`bindings_present` 复核后保留（它报的是运行态残留，不是机制承诺）。
- **`--seen-digest` 人工抄写**：属已登记协议（0.0.1 起），轻化需人决定。

**验证**：T0 `Ran 2979 tests … OK`；T2 与基线 FAIL 集合完全一致（无新增），`bad` 为基线子集；四个校验器全绿。

## 复审修正（2026-12-12 第四轮）

| 项 | 事实 | 修正 |
|---|---|---|
| 裸 `task-new` 中断后重试建重复任务 | 意图键用"本次将建的对象 id"，中断（`create_dir` 完成、`write_record` 未落）后重试得到新 id ⇒ 找不到意图 ⇒ 第二份任务 | 意图键改为**请求内容身份**（kind/title/template/request-id）；裸调用也读意图并续做同一任务。幂等边界不变：只有显式 `--request-id` 扫任务记录做建成后的幂等，裸调用建成后重跑仍是新请求。新增 `test_task_new_bare_retry.py`（中断续做 / 建成后分叉），`wf help task-new` 同步改写 |
| 范围冲突出口仍是旧恢复顺序 | `check.py` 的 `WF_SCOPE_UNRESOLVED` 出口写 `run resume → task-resume → 重跑` | 改为"`run resume`（默认连同一并恢复当前任务）→ 重跑 task-check" |
| `legacy_handover` 仍被承诺 | 事实已删，但设计稿 §4.4/§5.6/§5.4 与 `wf-start` §5 仍让 AI 去读它；`_run_next_text` docstring 仍提 `handover_for_me` | 四处旧口径整句删除（repair 侧"旧 handover 残留可复位"保留），docstring 去除该条 |
| quick-reference 绑定残句 | "绑定/旧 `session-bindings` 只是非权威提示" | 改为"对象只由显式 `--task`/`--run` 给出（绑定读取已删除，旧目录只是运行态残留）" |

**验证**：T0 `Ran 2981 tests … OK`（含新增 2 例）；T2 与基线 FAIL 集合一致（零新增）；四个校验器全绿（设计稿/索引摘要已同步刷新）。

**仍未修（判为决策项，同前）**：宽 glob 归属（无写入追踪，机械不可判）、返工强制复盘（charter T4）、直通道人工摘要、双报告协议与小型兼容残留（R13，用户确认暂不纳入）。

## 复审修正（2026-12-12 第五轮）

| 项 | 事实 | 修正 |
|---|---|---|
| 份数/槽位链未删干净（NR1） | `declared_slots`/`missing_declared_slots`/`slot_shortfall` 三个"恒空"桩仍在；`slot_assignment` 仍留着三档位置分配与 `derived`/`slot_derived`；3 处 `slots_not_arrived` 死发射点；`import_next_text(missing_slots=)` 分支；状态页 `required`/`missing` 恒空；`request_slots` 事实；launch 仍按旧请求的 `slots` 建逐槽位目录并写 request.json；`review-environment` 名单核对依赖声明槽位 | **整链删除**：三个桩函数删除、`slot_assignment` 收敛为"槽位=身份"、`slot_derived` 分支删除、3 处死发射点删除、`import_next_text` 去参、状态页去 `required`/`missing`（`material_ready` 改为"本轮已出现的报告都可用且至少一份"）、`request_slots` 事实删除、launch 只写本轮公共 `request.json`（旧请求的 `slots`/`reviewers` 按已退役字段忽略）、名单核对不再预告。文档侧：设计稿 §6.5、机制稿 §9.2、实现稿 §5.2/§7、`review-flow`、`wf-review-action`、`wf-repair-loop` 的枚举与目录形状同批改写 |
| 机制稿 §13.2 开头仍是旧口径（NR2） | 章首写"只保留 `debug_declarations` 的计数"，章尾已是 R3 新口径 | 章首改写为**当前生效语义**（两源计数、声明链整体退役），旧记录形状只作历史说明 |
| 返工复盘的口径冲突 | 设计稿已写"AI 判断是否值得复盘/可选"，而 `task-flow` 与帮助读起来像"必须写复盘长文" | 判为**指引面**而非机制面：机制只要求"判断留痕"（一条 conclusion + 覆盖触发集合的 refs），不是长文。三处同步写清（设计稿 §4.4、`task-flow`、`wf help task-retrospect`），并把帮助里的触发示例从已退役的 `review_fail/round-1` 改为 `rework/<返工任务 id>` |
| 导入拒绝丢失问题清单 | 发现式导入在多份全失败时只带 `reason/agent/exits` 重抛，丢掉 `problems`——出口说"按问题清单修正"却没有清单 | 改为**原样带出第一份错误的 facts**（逐项 problems 是修正的唯一依据），repro 侧同时修正"被拒报告仍留在暂存目录被再次发现"的夹具缺陷 |

**验证**：T0 `Ran 2980 tests … OK`；T2 与基线 FAIL 集合一致（零新增）；review repro 组 15/17（余下 2 个为既有失败）；四校验器全绿。

**仍未修（决策项）**：宽 glob 归属（无写入追踪，机械不可判）。

## 复审修正（2026-12-12 第六轮）

| 项 | 事实 | 修正 |
|---|---|---|
| 裸 `task-new` 续做已进实现、上位文档仍是旧口径（NR3） | 上一轮的键改动让"裸调用不读共享意图/每次新建"成了反话：机制稿 §5.1、设计稿 §1.3 仍这么写 | 两句改写为当前语义（**中断续做按请求内容身份分键、显式与裸调用同规则；建成之后只有显式 `--request-id` 幂等**）；设计稿 §8.2 补 `任务创建中断续做` 场景行（应允许/应拒绝），机制稿 §12.2 的 G10 行与实现稿 §7.2 的 G10 行同批登记；两处摘要刷新 |

**验证**：T0 `Ran 2980 tests … OK`；T2 与基线 FAIL 集合一致（零新增）；四校验器全绿（二值场景 101/101）。

**仍判为决策项（本轮复核后维持）**

- **宽 glob 归属**（第 4 次提出）：复核了 `scope.classify_candidates`——`e` 桶判据是"命中触碰面"，`owned` 同时接受"本任务提交归属"与"触碰面模式匹配"两条来源。没有写入追踪时，"我新建但未提交"与"对方新建未提交"在机制上**不可区分**；能机械区分的那部分（已提交归属、他任务已登记 WIP、`touch_overlap`/`shared_paths`）已在做。收窄 e 桶或加"无归属即排除"的事实都会把正常交付（本任务自己未提交的新文件）一起误伤，属设计层决定。
- **返工复盘**（第 2 次提出）：设计稿 §4.4 只把**深度复盘**（`task-retrospect`）写成可选，归档前"回看真实轨迹"仍是要求；机制用一个结论 + 覆盖触发集合的 `refs` 承载这条留痕。要把它降级为"完全不产生 required 步骤"须动 charter T4（知识回流留痕为不可削减项）+ 发行清单里的义务集合，按 T7.3 需人审。

## 复审修正（2026-12-12 第七轮）

本轮外部意见**没有新缺陷**：a 侧两条（宽 glob、返工复盘）是前几轮同项的重述，b 侧是 F1–F4 与 L1/L2（L1/L2 属 R13，已确认不纳入）。

**自查发现并处理的两处死代码（我前几轮收尾没清干净）**

| 项 | 事实 | 修正 |
|---|---|---|
| `cli._review_session` 不可达 | 它要求 `--task`，而带 `--task` 的调用必然已由 `_stateless_session()` 派生成功——审查侧兜底会话这条分支永远走不到；注释还写着"旧协议命令" | 删除该分支与函数，留下"会话键只由显式对象派生"的一句口径 |
| `cli._has_explicit_object` 无调用方 | 全库零引用 | 删除 |

用 AST 扫了一遍 `wflib/*.py` 的自有函数定义 + 全库引用计数（≤1 视为死），除上述两项外无新增死面。

**维持决策项（附本轮复核要点）**

- **宽 glob 归属（第 5 次）**：`e` 桶的 `owned` 有两条来源（本任务提交归属 / 触碰面模式匹配）；无写入追踪时"我新建未提交"与"对方新建未提交"不可区分，任何"无归属即排除"的机械规则都会误伤本任务自己的新文件。收窄语义或引入写入追踪属设计层。
- **返工复盘（第 3 次）**：设计稿 §4.4 现在明写"回看的留痕只需一条结论（简单返工写「不需要复盘 + 理由」即可），不要求复盘长文"——即**留痕是要求、深度是可选项**，与机制现行实现一致；把该 required 步骤降级为 advisory 会动 charter T4（知识回流留痕为不可削减项）与发行清单的义务集合，按 T7.3 需人审（可选做法：`task-retrospect --not-needed --reason` 免证据文件，仍需人决定是否接受）。

**验证**：T0 `Ran 2980 tests … OK`；T2 与基线 FAIL 集合一致（零新增）；四校验器全绿。
