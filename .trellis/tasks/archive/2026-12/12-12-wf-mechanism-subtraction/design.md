# 技术设计：wf 机制减法与审查轮次语义收敛

> 依据：`prd.md` 的 R1–R11；上位判据 `docs/workflows/wf-framework-charter.md`（T4 不可削减项、T6 减法）、设计稿 §0.1（判据句与复审义务）、§6.5（审查契约）、§8.2（场景表）。
> 交付纪律：`.trellis/spec/docs/wf-delivery-discipline.md` §1/§2/§4/§15/§29/§30。

## 1. 边界与总原则

- **只删没有消费点的机制、只改已证实反人类的步骤**；charter T4 的失败/阻断输出、异常终态、中断恢复、检查有效性、复杂任务审查、必要验证、人调完成门禁、知识回流一项不动。
- 每个删除项按 §15 场景四元组给出“触发者/前置事实/触发动作/预期出口”，写不出就不删；删除前回答“破坏什么承诺”（T6.2）。
- 判定只保留一处实现（§4）：同一事实不得在 skill、流程文档与代码各写一套条件。
- 旧记录：wf 尚未正式使用，本任务**不承担读兼容**；但按 §30，已登记的原因码不删，只加 `retired` 说明。

## 2. R1 `run create` 顺序（`runs.py::create`）

**现状**：`runs.py:1443-1456` 先扫在途实例并抛 `WF_TARGET_COLLISION`，`1458-1466` 才读创建意图；落盘顺序 `1527`（写 `terminal=None` 记录）→ `1531-1535`（核后置）→ `1536-1540`（清意图）。

**新顺序（持锁后）**：

1. 读 `load_pending_action(key)`。
2. 若 `kind == "run.create"` 且输入匹配：
   - 目标 run 记录不存在 → `_resume_run_create`（原逻辑）。
   - 目标 run 记录存在且 `terminal is None` → 说明上次已落盘且后置可能已满足：只核 `RUN_STEPS` 后置，全满足则清意图并返回 `WF_OK`（**不重写记录**，避免覆盖已推进的游标）；不满足则 `WF_PERSISTENCE_FAILED`（原出口）。
   - 目标 run 记录存在且已终态 → 清意图，继续第 3 步（按新创建处理）。
3. 输入不匹配的意图 → 保持 `WF_RECORD_INVALID`（原逻辑）。
4. 扫在途实例判重 → 生成新 run id → 写意图 → `_advance_run_create`。

**幂等**：同一输入重复调用，在第 2 步返回同一 run；不重复写快照/记录。

## 3. R2 终态重入（`runs.py::_resume_terminal_release`）

删除对旧 holder 的读取与 `tasks._write_release_fact()` 调用，`next_` 改为“实例已完成并持久化；写权记录只作诊断（已退役）”。`_write_release_fact` 若无其它调用者，按 §30 先全域 grep 再决定删/留（当前它还被 `tasks.py` 的归档路径调用，保留函数、只去掉这里的调用）。

## 4. R3 删除 `debug_declarations`

**删除面**（先全域 grep，再按结果删）：

| 位置 | 处理 |
|---|---|
| `tasks.py::_apply_debug_inputs` 的声明解析分支（`5649-5734`） | 整段删除；若函数因此无剩余职责，删除函数与调用点 |
| `tasks.py` 的 `debug_declarations` 字段初始化（`236`） | 删除写入；旧记录字段保留不读 |
| `gates.py::merged_failures` 的 `counted`/`deduped` 项（`137-152`） | 只保留 `_failed_checks_for` + `verification_runs` |
| `gates.py::debug_pending` 的声明来源（`172-176`） | 只从 check_history + verification_runs 收集 `verification_id` |
| `wf-diagnosing-bugs` 的“`dedupe_refs` 指向真实 check 失败” | 改为“失败运行由 `--run-verification` 与 Check 记录自动计数；是否同一根因由你判” |
| 机制稿 §1.3/§8.1/§11.2 的声明字段与判重义务 | 同批删除并保留“提醒不阻断、判断归 AI”的现行语义 |

**保留**：`debug_repeat` facts、阈值、`unavailable` 降级、`task-retrospect` 可选复盘。

**场景四元组**：触发者=主会话；前置=某验证项在 check_history 或 verification_runs 中有 ≥ 阈值失败；动作=跑 Check；出口=`debug_repeat.pending` + “是否同一问题由 AI 判”。删除声明后该出口不变。

## 5. R4 删除材料身份子系统

**删除面**：

- `review.py`：`MATERIALS_PROTOCOL`/`MANIFEST_NAME`、`materials_identity`、`materials_identity_state`、`round_materials_identity`、`round_materials_basis`、`load_materials_manifest`、`verify_materials_manifest`、`write_materials_manifest`、`_materials_drift_facts`、`report_skeleton` 的 `materials_identity` 参数与 `payload["materials"]`、`report_input_problems` 的 `materials_required`/`materials_identity`/`materials_restored`、`review-status` 的 `stale_cause=materials` 与 `restored-historical` 分支、判定侧 `materials_drift` 与 `4987-5006` 的 drift 分支。
  **`review-import --restore` 保留**：它同时承担“遗留记录缺登记摘要时重导报告”的恢复职责（`evidence_identity_problem`），与材料身份无关；只删除 `materials_restored` 这一耦合参数与 `restored` 的材料身份语义。
- `review.py::write_materials`：继续写 `diff.patch`/`prd.md`/`check.json`/`tests.json`/`status.json`，**不写 manifest**；`_publish_materials` 的 staging 原子发布保留。
- 文档：`review-flow.md` 的 drift 段、`wf-review` 第 6 步、`wf-review-action` 的“材料身份只在旧协议”、`wf-finish` 的 `unverifiable_evidence` 段中涉及身份的句子；设计稿 §6.5 的“旧协议报告（…材料身份…）”改为“旧报告带该字段仍可导入、内容忽略”；机制稿 §9.1/§9.2 同批。
- 机检：`validate-wf-docs.py` 的 known-drift 增 `materials-manifest|materials\.identity|materials_identity_state`（豁免“已退役/legacy/历史”行）。

**保留**：`materials` 目录、`materials/check-logs/` 身份核对、`status.json.problems`、`read-scope` 校验、锚点作为唯一新鲜度门禁。

**场景四元组**：触发者=reviewer 重取材料；前置=材料目录被改动；动作=`review-context`；出口=按当前 Check 重出材料（同一内容字节相同），不产生阻断、不产生身份事实。

## 6. R5 `plan-q` 唯一性

- `tasks.py::question_errors`：只保留“重复编号”检查（`seen` 集合）；删除 `number != index` 的连续性检查。
- `unanswered_plan_questions`：已按编号集合匹配（`889-890`），保持不变。
- `gates.py:665-670` 的 `exits` 文案改为“删除重复编号（编号唯一即可，允许跳号）”。
- 文档：`wf-grilling` 做法 2 改“编号唯一、不重复（允许跳号）”；设计稿 §8.2 档位断言的示例把“`plan-q` 编号不连续”换成“未核实项处置的验收项 id 不存在”。

**场景四元组**：触发者=AI 编辑 PRD；前置=删除了一个已解决 `plan-q`；动作=`task-approve`；出口=按剩余编号核答复覆盖，缺答才 `WF_SEMANTIC_DECISION`。

## 7. R6 `task-resume` 的 WIP 事实化

- `tasks.py:5528-5540`：`changed` 从 `raise` 改为 facts（`wip_changed`），继续恢复；记录里保留原指纹（不静默改写证据）。
- 保留阻断：`vanished`（保留路径消失且未登记删除，`5543-5549`）。
- `next_` 增加“内容已变：按当前内容重核归属与范围；要更新保留记录再走一次 `stop`”。
- 文档：设计稿 §4.4 补一句“内容变化只作事实，恢复后按当前内容重核归属/范围”；`wf-continue`「实例暂停之后」/`wf-start` 的恢复句同批。

**场景四元组**：触发者=人恢复任务；前置=`stop` 保留过 WIP，内容已变；动作=`task-resume`；出口=`WF_OK` + `wip_changed` facts + 重核指引。

## 8. R7 `run resume` 连带恢复

- 新增 `--keep-task-paused`（布尔，登记进 `COMMAND_SUB_FLAGS["run"]["resume"]` 与 `COMMAND_BOOL_FLAGS`）。
- `runs.py::resume`：清实例 `paused` 后，若当前任务 `paused=true` 且 `pause_reason.by == "run.pause"` 且 `pause_reason.run == run_id` → 一并 `paused=false`，`resumed.task_resumed=true`；否则保留并回显 `current_task_paused=true`（现状）。
- `--keep-task-paused` 时跳过连带恢复（保留原两步语义）。
- 文档：`instance-flow` 的 `control.run.resume`、`wf-continue`「实例暂停之后」、设计稿 §4.4 的暂停段同批。

**场景四元组**：触发者=人继续实例；前置=实例与其任务均由 `run pause` 暂停；动作=`run resume`；出口=两者恢复；单独 `task-pause` 的任务保持暂停。

## 9. R8 C3 出口

- `review.py::exits_for`：在 `facts` 里读取 `unverifiable`（未判定档，`state=="unresolved"` 且未被 pass 覆盖）非空时追加
  `{"condition":"C3","action":"restore_bytes","round":<n>}` 与（当任一条 `release_allowed`）`{"condition":"C3","action":"human_release","round":<n>}`。
- `cli.py`/`tasks.py` 组装 `repair_scope` 时把 `split_unverifiable` 的 `undecided` 传入（与 `gates.final_gate` 同源，不复制判据）。
- **不改** `final_gate`、`release_allowed` 公式、`wf-review-accept-unknown` 的放行语义。

**场景四元组**：触发者=AI 读 `status --short`；前置=存在未判定轮、报告不可核；动作=读 exits；出口=两条可执行动作；archive 仍阻断。

## 10. R9 审查通过后建议采纳（新语义）

### 10.1 记录形状

`task.reviews.post_pass_adoptions[]`：

```json
{"round": 3, "passed_check_id": "2026...", "check_id": "2026...",
 "finding_ids": ["f2","f4"], "basis": "只改了这两条建议涉及的 X/Y，无其它改动",
 "by": "ai:<source>", "at": "<iso>"}
```

### 10.2 写入口

`task-check --post-pass-adoption <file>`（与 `--review-notes` 同批；文件字段 `round`/`finding_ids`/`basis`）。

**校验**（全部在入口，失败即拒）：

1. 该任务存在第 `round` 轮的**已判定 pass**（`latest_decision(round)` 的 verdict=pass）；
2. `passed_check_id` 由入口从该轮结论取，**不接受文件自报**；
3. `check_id` 取本次新写的 Check；
4. 每个 `finding_id` 必须存在于该轮已导入报告中且 `severity=="suggestion"`；`blocking` 一律拒绝（走正常关闭路径）；
5. 同一 `round` 只允许一条 adoption；第二次 → `WF_SEMANTIC_DECISION`（“要再改就开新一轮”）；
6. 该轮必须仍是**最新已判定轮**（被新轮取代则拒绝）。

### 10.3 门禁消费

`gates.review_binding`：现有“同锚点换 check_id”判定失败后，若存在 adoption 且
`adoption.round == result.round` ∧ `adoption.passed_check_id == result.check_id` ∧ `adoption.check_id == check.id` ∧ `adoption.at > result.decided_at`，则 `binding=True`（`basis="post_pass_adoption"`）。

`final_gate` C4 不变：仍要求 `verdict == pass` ∧ `binding`。

### 10.4 边界与失败出口

- adoption 只覆盖“审查者自己提的建议”；AI 自发现的缺陷、扩面、blocking 修复不适用（入口无法区分，故文档与 `basis` 要求写明，机制只核 finding 身份与类别）。
- 没有 adoption 时，行为与现状完全一致（锚点变 → 需新轮）。
- `review-status` 增加 `post_pass_adoptions` facts，供 AI/人核对。

### 10.5 文档口径

- 设计稿 §6.5 增一段“审查通过后的修订”：默认不采纳建议；要采纳就一批改完、记 adoption、重跑 Check，不新开轮；超出建议范围仍新轮。
- `wf-review-action`「pass 之后」按新语义重写；`review-flow` 同批。
- 所有审查入口补一句：“一个 reviewer 会话可连续服务多轮（每轮重跑 `review-context`），不必每轮开新会话。”

## 11. R10 口径修正

- 设计稿 §1.1「AI 自决面」：把“受控写入…必须等相应门禁或人签”改为“一次批准覆盖其授权范围；越出范围或触及 §4.6 清单才需新的门禁/人签”；正面授权清单补“验证范围与回归广度”。
- `quick-reference.md` 的验证段改为权衡句；同步 `session-flow` 第 6 条、`wf-continue`「工作习惯」、`wf-start` 第 7 条、`wf-finish` 工作习惯（五处同批，只留一处完整论述）。
- `validate-wf-docs.py` known-drift 增“只跑自己的测试文件”这类绝对化表述（命中即报）。

## 12. 兼容、回滚与风险

| 项 | 处理 |
|---|---|
| 旧任务记录含 `debug_declarations`/`materials.identity` | 读路径忽略；不迁移、不回写 |
| 旧报告含 `materials.identity` | 导入忽略该字段，不影响判定 |
| adoption 记录被旧代码读 | 未知字段保留（§5.3 读写两侧保留未知字段） |
| 回滚 | 按批次回滚（见 `implement.md`）；adoption 是新增字段，回滚后门禁恢复“需新轮”，不产生错误放行 |
| 风险：R9 放宽 | 采纳的改动没有第二次外部审查；由 Check + 双轴 + adoption 记录承担。设计稿 §6.5 明确写“这是已接受的残余风险”，并在 §8.2 增正反例 |
| 风险：R4/R3 删过头 | 删前按 §30 全域 grep；保留 `debug_repeat`、材料文件与锚点门禁 |

## 13. 机检与登记

- `validate-wf-design.py`：新增退役词（`materials.identity`、`materials_manifest`、`debug_declaration`、`--restore`、`plan-q 连续`）与索引词面回写；OK 输出自报新增覆盖。
- 机制稿 §0.1 输入摘要按新设计稿/索引刷新。
- 设计稿 §8.2 增/改场景行：R1 中断续做、R4 材料重出、R5 跳号、R6 WIP 变化、R7 恢复、R8 C3 出口、R9 pass 后采纳（正例/反例各一条）。
- `.trellis/spec/docs/wf-delivery-discipline.md` 在 Phase 3.3 增一节（§31）记录本次契约；§29 加“材料身份已整体退役”的状态横幅。

## 14. R12 旧读取面清理（纯版本兼容读路径）

> 前提：wf 从未正式使用，不存在旧绑定/旧任务/旧报告。以下分支当前代码**不再产生**对应形状，只为读旧记录而存在。
> 每项给“删除 / 收紧”处置；收紧指删除旧形状的接受分支并改为拒绝（fail-closed），不是保留兼容。

| # | 位置 | 旧形状 | 处置 |
|---|---|---|---|
| 1 | `session.py:37-41` | `.wf/session-bindings/<key>.json` 绑定文件 | 删除读取；保留 `task:`/`run:` 合成指针 |
| 2 | `session.py:24,62-84` | 旧 key 名 `definition`/`review-context`/`run`；`binding_owners` 扫目录 | 删除旧 key 名分支；`binding_owners` 删除（当前无写点，恒空） |
| 3 | `cli.py:163-165` | `auto_session()` 自动身份 | 删除（恒 None、零产品调用） |
| 4 | `cli.py:325-340` | `Context.activation()`/`require_activation` | 删除（只返回事实、零产品调用） |
| 5 | `cli.py:3802-3810` | “写命令默认要求 activation”的豁免注释 | 删除注释，修正文档漂移 |
| 6 | `cli.py:71-86,100-107,407-410,424-425` | writer `handover`/`recovering` → `legacy_handover` | 删除投影与状态分支（writer 无写点） |
| 7 | `cli.py:650-672` | `session-bindings/history/*` 的 rebound 投影 | 删除（目录不存在） |
| 8 | `cli.py:920` | `task.isolated` → `legacy_isolated` | 删除 facts 键（值恒 None） |
| 9 | `cli.py:4085-4092` | `_can_default_task` 恒 False 兼容断言 | 删除函数与测试两行 |
| 10 | `review.py:3044-3055` 及 8 处 `slots` 读点 | launch 的 `slots` 份数声明 | 删除；`declared_slots` 退化为空，`slots_not_arrived` 消失 |
| 11 | `review.py:4646-4648` | 旧报告路径 `review/review-round-N/<agent>.md` | 删除回退，只认 `review/round-N/review-<agent>.md` |
| 12 | `review.py:4515` | 正文 `reviewer-id` 与文件名一致性 | 删除核对（正文不再要求该字段） |
| 13 | `review.py:4585,4954,4964` | 正文 `source-cli` | 删除读取与 proposer 回退 |
| 14 | `review.py:2799,4082,4097,4241` | `submitted_scope.diff` 布尔/字符串旧形状 | 删除；旧 launch 按“未声明路径”拒绝（收紧） |
| 15 | `tasks.py:1507-1518` | curation 缺 `substantive_digest` 回退 | 删除；缺键按整文件 digest 比较（等价） |
| 16 | `tasks.py:4417-4418` | 验证声明落在 `execution.step.verifications` | 删除；只认 `execution.verifications` |
| 17 | `tasks.py:5017-5034` | `task.action` 上遗留的 `task.create` 意图 | **保留拒绝**（已是 fail-closed）：改为通用“未知遗留动作”拒绝，不删除守卫，也不让它落进普通 pending 恢复 |
| 18 | `tasks.py:11361-11392` | `debug-ruling-*` 证据可核性 | 删除（当前不产生该 subject） |
| 19 | `runs.py:1820,1826-1830` | 步骤结果缺 `decision_source` | 已 fail-closed（返回 False）：只删“旧记录”特判与措辞，保留拒绝语义 |
| 20 | `runs.py:2036-2040` | 步骤契约缺 `established_by`/`stored_in` | **收紧**：缺字段拒绝；删除“按声明 id 消费”回退 |
| 21 | `runs.py:3183` | 记录组含 `.wf/preparations/` | 删除（不写、不读） |
| 22 | `scope.py:603-607`、`protocol/project_data.json:3,7`、`bin/repair.py:515` | `.wf/preparations/` 算项目数据/可修复 | 删除声明；旧目录按外来路径报告（不再当项目数据） |
| 23 | `gates.py:599` | 无轮次台账的旧 `reviews` | **收紧**：要求 `last_round`，缺失按记录不可解析处理 |
| 24 | `check.py:3199-3214,3327` | 验证声明无 `stored_in` → `legacy_verifications` | **收紧**：缺 `stored_in` 拒绝 |
| 25 | `check.py:2196` | 验证运行缺 `verification_digest` 仍作候选 | **收紧**：缺摘要的运行不作候选 |
| 26 | `spec.py:520-524` | 只有外层 `decision`/`replacement` 的旧解除形状 | **保留显式拒绝**，不改成静默跳过；只更新措辞 |

**总原则**：旧形状守卫若已是 fail-closed（明确拒绝），保留拒绝语义，只去掉“旧版本”特判与措辞；不得以“删兼容”为名改成静默跳过（`proposal-self-review` 第 6 条）。

**保留**：`session.load_binding` 的 `task:`/`run:` 合成指针（当前对象键机制）；`authorize.py` 的缺键合并（无法区分旧记录与损坏记录，属健壮性）；`gates.py:599` 之外的缺字段容忍；`check.py:2925-2930`（当前仍写 None）。

## 15. R13 旧命令/协议面清理（可选，风险较高）

| # | 位置 | 旧面 | 处置 |
|---|---|---|---|
| 1 | `cli.py:3760,1125-1141,2842-2845` | `enable` 命令（= `status` doctor 视图） | 删除命令与 5 处文档兼容名；doctor 事实仍从 `status` 取 |
| 2 | `tasks.py:8091` + `cli.py:2871` | `dep --op add\|rm` | 删除旗标别名，只留位置子命令 |
| 3 | `cli.py:2884` | `confirm-executor --scope` | 删除无效旗标（handler 不读） |
| 4 | `cli.py:2283,2697,3833,3901` + `review.py` full 分支 | `review-context --full` 五轴骨架与全量校验 | 删除 `--full` 与全量骨架/校验分支；**保留** `assertion_ref` 作为最小协议的可选字段（`wf-review-action` 仍在用 `t:`） |
| 5 | `cli.py:2710-2711` + `review.py:4364-4376` | `review-import --slot` / `--report` 旧槽位导入 | 删除；只按文件名 `review-<as>.md` 扫描 |
| 6 | `review.py:845-861` + `cli.py:2824` | 处置旧值 `accepted`→`resolved`、`amended`→`deferred` | 删除映射；旧值按未登记拒绝 |
| 7 | `check.py:2435-2436` | `external_pending_unchecked` 兼容键 | 删除（零消费） |
| 8 | `tasks.py:6941-6958` + `cli.py:2558-2570` | `task-knowledge --changes` 的 legacy `{action,path}` | 删除；只接受 `{operation,old_paths,new_paths}` |

**保留**：`--restore`（报告摘要恢复）、`--register-only`（当前登记路径）、`--envelope`（inputs 通道）、`redact_secrets`（测试消费者）、`--preview`/`--draft` 分支、`decisions` 的同义别名（当前写侧语义）。

## 16. R12/R13 的验收与回退

- **R12 验收**：全新项目上 T0/T2 全绿；`status` 少掉 `legacy_handover`/`legacy_isolated`/`binding_rebound_from`/`slots_not_arrived` 等键（facts 断言更新）；旧形状输入按“拒绝”而非“接受”处理（第 19/20/23/24/25/26 项各一条反例断言）。
- **R13 验收**：`wf enable`/`dep --op`/`confirm-executor --scope`/`--full`/`--slot`/`--report` 变为未知用法（`WF_USAGE_INVALID`）；最小报告与 `assertion_ref` 路径不变；处置旧值被拒。
- **回退**：R12/R13 各自独立成批；R13 可整批推迟不影响 R12。
