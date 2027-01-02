# wf 模块交付纪律（轮次收口的可执行契约）

> 适用范围：`docs/workflows/wf/**`（模块源码）、`docs/workflows/wf-framework-*.md`（三份上位稿）、
> `scripts/tests/wf_runtime/**`（用例）。来源：2026-11-12 的 `11-12-wf-round2` 任务——该任务的三轮审计
> 各漏一批义务，本文把"为什么漏"和"怎么核"固定下来，避免下次重新推导。

> **现行口径（覆盖较早章节中的过期描述）**：审查只有最小协议 `wf-review-min-v1`（旧五轴/`wf-review-v1`
> 报告明确拒绝，`--minimal`/`--full`/`--single-reviewer-acceptance` 已删除）。不声明审查份数或槽位；
> `review-launch` 请求出现旧 `reviewers`/`slots`/`implementation_clis`/`attempts`/`export_decision` 一律 `WF_REVIEW_INVALID`
> 拒绝（`review.py::launch`）；新轮不写 `slots` 字段，报告文件名 `review-<agent>.md` 即身份，
> 按实际到达的报告判定；人数、是否换 CLI、署名与实施 CLI 相同只进 `facts.advisory`，不阻断判定也不构成
> 完成前门禁。复杂任务仍有实际审查 pass 或人签豁免的 T4 要求。**结论只属于最新已发起轮，空新轮例外（A2，2026-12-21）**
> （`reviews.last_round`）：正式 `review-launch` 发起空新轮（该轮及中间新轮无已导入报告、主会话复核、判定或处置记录）
> 不使旧 pass/豁免失效；新轮一旦有记录证据，旧 pass 不再绑定当前对象，旧轮重判仍被拒；已导入 blocking 仍由全历史 C2 阻断。
> 这是现行产品裁决，不因“只追加报告/顺手复用”放宽。材料是纯派生数据、锚点是唯一新鲜度门禁；
> 材料 manifest/身份五态已于 2026-12-12 整体退役，旧章节中的相关描述以 §29/§31/§32 为准。
>
> **2026-12-21 产品裁决补充**：决定文件的 `source`/`quote` 为可选来源留痕，不再要求
> `human:<来源>` 逐字必填；必填字段为 `at`/`subject`/`choice`/`reason` 及命令特定摘要。
> **提交授权载体**：归档只接受 `finish` 条目（提交集合由 `finish.commit_contents` 承载；外部决定给出
> `choice=commit` 条目即 `WF_RECORD_INVALID`，`tasks.py::cmd_archive`）；`stop` 的每条 `choice=commit`
> 条目即该 `subject` 的提交授权（`keep` 是保留子集，`tasks.py::stop_work`）；放弃/替换/终止的去向由
> `disposition` 的 `contents`/`preview_digest` 承载（`_reject_extra_decisions` 拒绝额外 commit 条目）。
> **治理面路径命中只作提示**（`governance_actual`），范围和声明覆盖仍机检，是否按复杂处理由
> AI 判断；只有项目明确规则要求审查时才强制。**机械修订可由 AI 记录等价理由**并衔接快照，
> 只有目标/约束/验收/授权/触碰面实质变化才回 Plan 重批。重复失败计数与阈值提醒
> （`debug_repeat`/`debug_repeat_threshold`）已退役；配置里出现该键按普通未知键输出 warning（不消费、不静默忽略，也不再享有免进锚点的旧键豁免）。旧
> `wf-session-identity.py` host hook 专用安装/卸载/运行态分类链已移除；`host_hook` 通用资产类、`platform` 键与 `.codex/hooks.json` 维护逻辑也已彻底删除（H1，2026-12-21），旧 `host_hook_entries` 字段原样保留但不消费。`wf` 不迁移/不清理 Trellis：存在 `.trellis/` 时只进 `status` 的 `facts.trellis`
> 只读线索，不阻断普通任务。在途 initialize/bootstrap 仍受“同一时间不得并行建第二份
> 初始化/接入任务”约束；但普通任务只按当前基线/配置是否已生效判定（覆盖 `.wf/baseline.md` 与
> `.wf/project-config.json` 的已批准 `baseline-apply` 且当前两文件摘要与其 `digests` 一致）：
> 在途初始化/接入任务尚未批准新的 `baseline-apply` 但活文件未变时，旧批准继续有效，不阻断无关
> 普通任务；活文件已偏离批准摘要时普通任务阻断，直到新的 `baseline-apply` 批准或恢复原字节
> （2026-12-22 收窄口径）。
> **维护标记已简化（2026-12-21，B 方案）**：`.wf/.runtime/maintenance.json` 只分
> normal/pending/corrupt；删除 active/interrupted/unknown 四态与 pid/boot_id 存活探测。
> 标记存在即 pending，同 kind 维护命令重跑续做，其他入口走 repair 清理；任何已存在的标记都不按
> normal 兼容（按上一次维护未完成阻断写入）。spec 读取/输出码点预算逻辑不变。
> **其余 2026-12-21 产品裁决**：B-log-1——Check 日志默认留运行态（`.gitignore` 托管段排除 `/.wf/tasks/**/check-logs/`），
> 只记摘要、显式 `--include-check-logs` 才强制纳入；托管段随清单升级时，仅当当前段精确等于上一安装清单登记的段才整段重写并记 `.gitignore` 前后摘要，其他差异按偏离交人；B-rule-1——`rules_digest` 保留完整发行包身份，
> 新增判定面 `judgment_digest` 与 `effective_rule_version=H("wf-effective-rules-v2", ...)` 只覆盖判定面资产
> （workflow/skill 指导文档字节变化不使旧 Check/规则类回执失效）；D-B——设计稿 §6.5 新增「实施/修正主体原则」，
> 复杂任务推荐验证先行两段式（`--prepare` 取证 → 实施者自审 notes → `--finalize`），单段自审先行仍合法，
> 验证结果是证据不是结论、自审结论由实施者填写；E1——`.wf-lock` 删除持锁者 pid/start 写入与存活探测，
> 纯 flock 承担互斥，旧 holder 行识别已于 2026-12-22 删除；H1——删除 `host_hook` 通用资产类；G1——专用人签
> （`verify resolve`、`authorize record`、review gap/waiver 等）仍保持既有 `by/quote` 要求。

**当前替换与归档恢复**。以设计稿 §5.3、§5.6、§7.2 和机制稿 §4.1、§6.3、§10.4 为准。旧替换形态只验证拒绝和零副作用。发布前的替换固定计划与归档后记录续做分别核权威载体。归档双挂起回归应沿公开入口完成规范恢复、重检和重新确认，并核 Git 没有重复提交业务。失败事实提交应验证进入同一个 `git-index` scope，以及回锁后仍能报告真实失败。

---

## 1. 轮次收口核对（Scope / Trigger）

**Trigger**：声称为某一轮（首轮/第二轮/第三轮）"已交付"之前。

**Contract**：以下三份清单**逐行**核过才算收口，缺一张都不算：

| 清单 | 位置 | 核什么 |
|---|---|---|
| 义务表 | 机制稿 §12.1（D 编号 → 机制节 → 轮次标签） | 该轮每一行的机制节是否都有实现 |
| 轮次表 | 实现稿 §6.4（第二轮/第三轮单列） | 该轮列出的能力是否逐项可用 |
| 实现面矩阵 | 实现稿 §7.2（G 编号 → 文件/命令 → 场景行） | 矩阵点名的**文件与函数**是否真有实现与用例 |

**反例（真实发生）**：第二轮曾按"命令从 `WF_CAPABILITY_UNAVAILABLE` 变可跑"验收，于是漏掉 G05 点名的
`wflib/gates.py`（实例绑定时 `gate` 仍抛能力不可用）与 G04 点名的 `runs.py::load_definition`（抛桩、零调用者）。
两张表绿、契约没落实。

**Rule**：验收判据写成"**文档点名的实现面 → 有实现 + 有能区分的断言**"，不写成"命令名可跑"。

---

## 2. 机制义务逐句核（不只核主流程）

**Contract**：每条机制义务按**句子**核对，尤其这段里容易被当成"叙述"的过程义务：
- "**预览**/逐个列出"（§6.3 替换、§7.4 异常终止）
- "**授权提交**并只读确认持久化"（§5.1、§7.4）
- "**并 release**""保存交接/工作区"（§6.2 返工普通分支）
- "未持权只报告待复评"（§6.2）
- "报告四类各自 passed/failed/unknown 及未覆盖对象"（§8.5）

**Wrong**：`run terminate` 只写终态、直接 `done`，把"固定提交步骤"当成可选。
**Correct**：动作 steps 增 `persist_record`，无授权停在 `persist_pending` 并如实说明（§5.1 的终态语义）。

**Rule**：句子里的动词（预览/列出/保存/释放/提交/报告）都是义务；主流程跑通不等于义务落实。

---

## 3. 双模 repro 的契约

**Contract**：`scripts/tests/wf_runtime/full/repro/<name>.py` 必须同时过两面：

| 面 | 命令 | 含义 |
|---|---|---|
| green | `python3 repro/x.py --expect green` | 正确实现上断言成立 |
| red | `WF_REPRO_INJECT=1 python3 repro/x.py --expect red` | 注入缺陷后**目标断言**变红 |

**注入必须可达**：注入后用 `patch()` / `_harness` 改的代码必须真的在目标路径上执行。三层守卫（绑定 + 写权 + 幂等）
会让"重入/二次调用"类缺陷注入不可达——此时**改注入单层可观察事实**（如 `run_id` 取值、快照字节、记录字段），
不要伪造一个到不了的缺陷。
**反例**：三次注入落在守卫外（`dep` 自环双锁、`run create` / `run advance` 的三重守卫），red 面形同虚设。

---

## 4. 同一判定只有一处实现

**Contract**：同一判据被多个入口需要时，抽一处实现并参数化输入，调用点不各自复制：

| 判据 | 唯一实现 | 消费者 |
|---|---|---|
| 放弃一个任务 | `tasks._apply_abandon()` | `task-abandon`、`run terminate`、`task-replace` |
| 定义加载 | `runs.load_definition()` | `definition validate`、`run create` |
| 归属存疑（d 档） | `scope.cross_task_conflicts(root, task, touch_paths)` | `check`、`inspect` |
| 实例候选资格 | `cli._eligible_run_bind()` | `ready`（候选分类与阻断） |

**Wrong**：`check` 自己再算一遍 `cross_task_conflicts` → 两处判定、一次注入改不动全部（red 面失效）。
**Correct**：`touch_paths` 作为参数传入，只推导一次。

---

## 4b. 「机制之间是否接上」也是收口面（2026-11-26 六轮复核）

**事实**：`tasks.task_write_entry()` 早就正确支持「实例内任务按实例归属 + 游标核验」，但 17 个日常写入口用的是另一套 `_require_binding()`（只认 `binding.object.id == 任务 id`）。结果是 `run advance` 建出的任务**在机制上存在、在流程上不可达**（批准即 `WF_BINDING_MISMATCH`），而两边各自的用例都绿——`run-advance-creates-task` 只验了建任务与幂等，没走到批准。

**Rule（收口时逐条问）**：
1. 新增/既有机制「被谁消费」而不是「是否存在」：一个能力实现了但入口没接，等于没有；
2. 端到端断言必须**跨过机制接缝**（本例：建任务 → 批准 → 开工 → Check → 归档 → 实例记 satisfied），只验各段内部成立会把接缝缺陷留在中间；
3. 接缝两侧若要各自判同一件事（归属解析），收敛成一实现（`write_scope`/`action_holder`），并把第二个调用面改成转发，不留两套判据。

---

## 4c. `--full` 的 pyc 漂移假失败（2026-11-26 六轮复核）

**事实**：并行套件里有几条（`p5_v1`、`r90_tests`）要求「同来源重复部署 = 幂等」。若源树里已有/正在生成 `__pycache__`，`wf-dev-deploy` 的「落点内容与本发行一致」核验会看到额外文件，把幂等报成 `WF_OK`/`WF_ASSET_DECISION` 之外的 rc=1 失败。单独跑与两两组合都绿，全量并行才红。

**Rule**：跑 `--full` 前先 `find docs/workflows/wf scripts/tests \( -name "*.pyc" -o -name "__pycache__" \) -prune -exec rm -rf {} +`；或给套件层导出 `PYTHONDONTWRITEBYTECODE=1`。看到这两条失败先清 pyc 复跑，别按逻辑缺陷去改产品。

---

## 5. 新增资产 / 字段的登记链

**Contract**：新增 payload 文件或记录字段，同批完成四项：

1. `docs/workflows/wf/dev-manifest.json` 增 asset 条目（否则发行预检的清单/源码树不一致会失败）；
2. `scripts/build-wf-release.py --version 0.1.0` 重建发行树（单独一笔 `chore(wf): 重建发行树` 提交）；
3. 机制稿的字段表登记（判定字段）或"只读信息字段"登记（如 `paused_reason`/`resumed`/`closing.pending`）；
4. 写者、消费者与失败出口各写清（机制稿 §1.1 的登记纪律）。

**反例**：`wf-judging` 删除时只改源码不动 manifest → 预检失败；`handoff.wip` 在返工分支漏写 → 新会话看不到未提交改动。

---

## 5b. 步骤契约与单次验证运行（2026-11-27，十一轮收敛项）

### 1. Scope / Trigger

改动以下任一处必须遵守本节，并按 §5 完成登记链（payload 文件/记录字段 + 机制稿字段表）：

- 实例为步骤建任务的记录形态（`runs.advance` 的建任务分支 / `runs.step_contract`）；
- Check 对步骤声明的兑现核对（`check.check_step_contract` / `apply_decisions_to_actions`）；
- 单次验证运行入口（`task-check --run-verification` / `check.run_single_verification`）；
- `decisions` 的取值域或 `subject` 覆盖判定（`subject_tokens` / `subject_mentions`）。

### 2. Signatures

```
runs.step_contract(doc, step, *, run_id, run, workflow_id) -> dict
check.check_step_contract(ctx, task, plan, decisions) -> {problems, exits, action_results, human_points, applied, step}
check.apply_action_results(task, contract) -> task          # 幂等；定稿段重放
check.apply_decisions_to_actions(ctx, task, decisions) -> contract   # 门禁求值**之前**调用
check.run_single_verification(ctx, task, verification_id) -> (task, entry)
check.verification_run_commands(task) -> [command-shaped run]
decisions.subject_tokens(subject) -> [token] / decisions.subject_mentions(subject, target) -> bool
```

### 3. Contracts

任务记录（只增字段，`execution.step` 存在时才生效）：

| 字段 | 语义 | 违反时的出口 |
|---|---|---|
| `execution.step` | `{workflow_id, step_id, definition_digest, goal, acceptance}`（goal/acceptance 供 PRD 起草；带 id 的结构化 acceptance 由 `task-approve` 核镜像） | `WF_SEMANTIC_DECISION`（`step acceptance not mirrored`） |
| `execution.actions[].result` | `pending→done|waived`，由 `--decision` 的 `action_result` 域派生 | `WF_SEMANTIC_DECISION`（`pending_actions`） |
| `execution.human_points` | 步骤内人判点，须有整词覆盖其 id 的决定；**不含步骤级 `skip.decision_point`**（该判点是实例推进时消费的“做不做”控制点） | `WF_SEMANTIC_DECISION`（`missing_human_points`） |
| `execution.verifications` | 固定声明的 `stored_in.verification_id` 和 `consume_at` 必须与规划镜像一致；外部来源的定义缺省由建任务入口写实 | `WF_RECORD_INVALID`（坏契约检查定义并重建实例，镜像欠缺则修 PRD 并重批） |
| `execution.verification_runs[]` | 单次运行：`{verification_id, verification_digest, content_digest, session_key, head, invocation, cwd, exit_code, status, at, log, evidence_ref}`；`content_digest`/`session_key`/`head` 是运行时的内容、会话与**运行前** HEAD 事实 | 只回报运行事实，不判 pass；外部提交证据另核 head 祖先 |

**规划绑定**：步骤动作结果和步骤内人判答复必须带匹配当前规划的 `plan_version` 或批准对象摘要 `object_digest`。至少一项可核，非空绑定均须匹配。新决定与已落盘答复共用判据；`record_human_point_decisions` 只为通过核对的答复补齐可计算字段。

### 4. Validation & Error Matrix

| 条件 | 结果 |
|---|---|
| 动作结果为 `pending` 且 `required` | Check 阻断（`pending_actions`） |
| 决定 `choice` 不在 `action_result` 域 | 同一阻断（列 `accepted` 取值） |
| 步骤人判点无覆盖决定 | Check 阻断（`missing_human_points`） |
| 固定任务契约的验证落点或消费时点缺失、无效 | 批准草稿、批准、开工和 Check 拒绝，检查定义和任务记录后重建受影响实例 |
| 验证落点 id 不在批准 plan，或消费时点不一致 | 批准和 Check 拒绝，修正 PRD 的镜像后重新批准 |
| 单次运行：验证 id 不在批准 plan | `WF_SEMANTIC_DECISION`（列已批准 id） |
| 单次运行：`kind=manual` | `WF_SEMANTIC_DECISION`（改用 `--decision`） |
| 单次运行与 `--decision/--review-notes/--workspace-exclusion` 同给 | `WF_USAGE_INVALID`（用法登记一处） |
| 运行期间任务身份变化（暂停/挂起/重批/另一次 Check） | `WF_CHECK_STALE` |
| 步骤决定无可核规划绑定，或任一非空绑定不符 | 动作保持 pending / 人判点未答复（`pending_actions`/`missing_human_points`），该决定不落盘 |
| 可略步骤 `deferred` 且无 `skip.decision_point` 答复 | `run advance` 阻断（`WF_SEMANTIC_DECISION`，要求判点答复） |
| 判点答复取非首项且创建声明 `skipped` | `run advance` 阻断（两条人的事实冲突，不静默覆盖） |
| 步骤级判点 id 与步骤 id/动作 id 互相包含 | 定义入口拒绝（一份决定只服务一个对象） |

### 5. Good / Base / Bad

- Good：实例建任务 → `execution` 落盘；Check 时用 `--decision`（`done`）结动作、人给步骤判点结论 → pass。
- Base：普通任务（无 `execution.step`）→ 本节全部判据不生效，行为与升级前一致。
- Bad：只跑整轮 Check 求红证据（历史行为，逼 AI 为留痕改开发节奏）；或把动作结果写进自由文本而不走决定。

### 6. Tests Required（断言点）

| 断言点 | 位置 |
|---|---|
| 契约形状（step/actions 初始 pending/human_points/verifications/verification_runs） | `test_step_contract.StepContractProducerTest` |
| 三类阻断 + 动作决定回写（含 `result_decision`） | `test_step_contract.StepContractCheckTest` |
| 单次运行只记身份、不写 check、manual 拒绝、失败运行可作红证据 | `test_single_verification` |
| `canonical` 不折叠语义不同的取值；`subject` 整词覆盖 | `test_decision_canonical` |
| CLI 端到端（双模）：不写 check/history、与 `--decision` 互斥 | repro `single-verification-run` |
| 实例内任务走完契约并通过 Check | repro `instance-task-phases` |
| 旧版本本次决定、无绑定动作决定均不生效；旧版本落盘答复不复用 | `test_step_contract`（2026-12-02 六/八/九轮） |
| 步骤 skip 判点按判点 id/选项、deferred 首项/其他项、创建复用/冲突 | `test_run_advance.SkipDecisionTest` |
| 任务契约排除步骤 skip 判点 | `test_step_contract.StepContractSkipPointTest` |

### 7. Wrong vs Correct

**Wrong**：把动作结果的回写放在 Check 准备段（门禁之后）——

```python
# 门禁先按 execution.actions[].result == pending 判待办 → 本次已用决定结掉的动作仍被报待办
findings = gates.evaluate(ctx, task, "before_check")
contract = check_module.check_step_contract(ctx, task, plan, decisions)
```

**Correct**：门禁求值前先派生，准备段只做核对与回显（同一份决定派生两次，幂等）。

```python
check_mod.apply_decisions_to_actions(ctx, task, decisions)   # 先派生
findings = gates.evaluate(ctx, task, "before_check")
```

---

## 5c. 动作 `done` 与后置事实同批落盘（2026-11-30，返工中断复核）

**Contract**：`done` 表示后置已成立。状态/交接/前置必须与动作完成**同批**写进记录，不得先标 `done` 再补暂停、WIP 或释放。

**跨文件副作用**（写权释放、实例游标）放在动作之后时，入口必须能按**已落盘事实**续做：复用同一目标 id、复用未完成动作；已完成的只补副作用；重入不得新建第二个目标或重复追加 `sequence_changes`。

**同类路径一起核**：同一动作在普通任务与实例内任务两条路径共享时，两个中断窗口同一批检查（实例游标的移动放在最后）。

**反例（本轮实测）**：普通任务返工在 `_finish_task_action` 之后中断 → `suspended=true / paused=false / writer=held`，重入被"已挂起"拒；实例内分支先移游标 → T 既不能重入、复评又永远等未完成动作。

## 5d. 新增"某类路径不可作交付面"判定前，先查夹具与候选审计的耦合（2026-12-02）

**Trigger**：想在批准/开工/Check 增加一条按路径形态判定的门禁（例："框架自有资产不得写进
`touch_paths`"）。

**先做两步只读核查**：

1. `grep -rn '<路径形态>' scripts/tests` 找出把它当**测试代理**的夹具；
2. 在 `scripts/tests/wf_runtime/full/candidate-audit.json` 里查这些脚本是否登记了 `script_sha256`。

**为什么**：登记过的脚本一改字节，T0 会在"没有候选/tag"时直接红；重生成审计需要"已提交候选 + 重跑
candidate 模式"（§8 第 8 条），手改审计记录等于伪造证据。

**规则**：
- 夹具与候选审计必须**同批**改；不能只在产品侧加门禁、把夹具留红。
- 若判定的正确性依赖改这类夹具，而本轮又没有候选可用，就只落**指引**部分（把判断与后果写在使用点），
  机制化登记为下一轮候选；不要留下"批准通过、开工必拒"的两面不一致，也不要为此放宽判据。
- 反例（本轮实测）：`.wf/lib/** 不可作交付面` 的判定在 `full/r54_tests.py` 上直接红——它用
  `.wf/lib/wflib/gates.py` 代理契约面，而该脚本的字节绑定候选审计。

## 6. "有实现、无断言" = 未验证，必须登记或补断言

**Contract**：任何分支若只有实现、没有能区分的断言，收口时二选一：补断言，或写进任务的"无断言清单"并说明为什么现在补不了。

**为什么**：本任务两次因此抓到真缺陷——`_previous_task_step` 不过滤被略过的任务步骤（会报 `WF_DEPENDENCY_UNMET`）、
返工普通分支不写 `handoff.wip`。两处都是"读代码像对、跑起来才不对"。

**Tests Required（断言点）**：每条分支至少一条断言锚在**行为**上（记录字段/返回码/下游重连/写权状态），不锚排版或文案。

---

## 6b. 机制能算的绑定字段由入口填（2026-12-03）

### 1. Scope / Trigger

改动批准/归档/Check 的 draft 或正式入口，且该入口要求人/AI 提供摘要、锚点、产物摘要、路径集合等**能由明确输入稳定计算**的字段时适用。触发原因是 dogfood：`object_digest`/`artifacts`/`check_anchor` 要人/AI 手抄，抄错即整轮重来；notes 放错目录又被当成外来改动。

### 2. Signatures

- `task-approve`：`--draft --out <文件>` 在草稿里固定 `object_digest`/`artifacts`；正式入口只消费/核对，不在批准时刻现算；手写决定缺摘要/产物仍拒绝。
- `archive`：finish/commit 决定可省略 `object_digest`（该字段不被消费）；`preexisting_in_scope` 默认只作 `preexisting_suggested_entry`、不写进 `commits`；显式 `--include-preexisting` 或把建议条目加入 `commits` 才纳入。
- `task-check --review-notes-draft --out <path>`：相对路径按任务目录解析，只允许任务目录或 `.wf/.runtime/`；写文件核本会话写权；默认不覆盖已有文件，覆盖用 `--force`；不给 `--out` 仍只打印。

### 3. Contracts

- 入口在**生成骨架时**写入 computed 字段，正式入口只消费/核对；不在消费时现算（否则人看 A、批准 B）。
- 显式给值仍必须与当前对象相等；不等即拒绝，绑定不被“自动填充”削弱。
- `--out` 写的是输入骨架，不产生判定字段；骨架里的锚点/摘要来自入口，AI 只改结论。
- `preexisting_in_scope` 默认不纳入提交（只作建议）；未表态不视为同意，要接手须显式加入（`--include-preexisting` 或建议条目入 `commits`）。

### 4. Validation & Error Matrix

| 条件 | 结果 |
|---|---|
| `task-approve --draft --out` 生成摘要/产物 | 正式入口按草稿值核对并通过 |
| 手写决定缺 `object_digest` | `WF_APPROVAL_MISSING`（出口指向 `--draft --out`） |
| 手写决定缺 `artifacts` | `WF_APPROVAL_MISSING`（出口指向 `--draft --out`） |
| 显式摘要/产物与当前对象不等 | `WF_APPROVAL_MISSING` |
| `archive` 决定省略 `object_digest` | 通过（字段不被消费） |
| `--out` 指向任务目录/`.wf/.runtime/` 之外 | `WF_PATH_INVALID` |
| `--out` 目标已存在且非空、未给 `--force` | `WF_RECORD_INVALID` |
| `--out` 指向 `task.json`/PRD/三件套/`check-logs`/`authorization-*.json`/`review/**` | `WF_PATH_INVALID`（`--force` 也不放开） |
| `--out` 而本会话无写权 | 写权错误（与 `task-check` 同口径） |

### 5. Good/Base/Bad Cases

- Good：`task-approve` 决定只写 `source/at/subject/choice/reason`，摘要由入口算；`task-check --review-notes-draft --out notes.json` 直接得到含锚点的骨架。
- Base：显式给出正确摘要/产物摘要，入口照常核验。
- Bad：手抄摘要后改 PRD 再批准；把 `--out` 写成项目外路径；把 `--out` 指向 `task.json`/授权/报告；以为不写 `--include-preexisting` 就会自动纳入开工前路径。

### 6. Tests Required

- `scripts/tests/wf_runtime/test_approve_computed_fields.py`：留空通过、错摘要/错产物拒绝、权威记录/授权/报告目标拒绝。
- `scripts/tests/wf_runtime/test_archive_draft_preexisting.py`：默认只建议、`--include-preexisting` 显式纳入。

## 6c. 两段式 Check、机械修订与观察证据的复用边界（2026-12-03）

### 1. Scope / Trigger

改动 `task-check` 的两段式入口、`--normalize-equivalent`/机械修订、`--reuse` 或 AI 观察证据时适用。触发原因是 dogfood：格式修订/长测双跑/证据替换会让已完成的工作被无谓重做，或让旧结论沿用到已变证据上。

### 2. Signatures

- `task-check --prepare`：只跑批准的 argv 验证并保存 `execution.check_prepared`（anchor/content/inputs/commands）；不要求 notes；manual 项延后。
- `task-check --finalize --review-notes <文件>`：同锚点/内容复用 argv 结果；manual 项按**当前**答复重算，不复用准备时的 `not_run`。
- `task-check --reuse <文件>`：记录 `execution.reuse`（paths/digests）；`work-satisfied` 核，`content_paths` 纳入锚点。
- `task-approve --normalize-equivalent`：只接可证明规范化；`plan.version` 前进，`approved_version` 保持旧值；范围逐条相同时复用旧快照，旧 Check 锚点仍成立。
- AI 观察证据：验证/验收项声明 `observation_allowed: true`；`source=ai:observation` + `observation.paths`（digests 可省略，入口机械补）；路径进 `verification_inputs_digest`。

### 3. Contracts

- 两段式复用只覆盖锚点已声明的输入/内容；未声明 fixture/测试配置/解释器环境变化不可观测，须先声明或重新准备。
- `--prepare` 不缓存 manual 结论；`--finalize` 必须用当前答复重算。
- 机械修订保留批准身份；范围未变时旧快照/旧 Check 不失效；范围变了照常重跑。
- `task-start` 的插单/WIP 边界用**当前批准 PRD** 重提取的触碰面，不用旧快照。
- 观察证据进锚点；证据替换使旧 Check 失效。观察准入默认人签，声明后才接受 AI 观察。

### 4. Validation & Error Matrix

| 条件 | 结果 |
|---|---|
| `--finalize` 不带 `--review-notes` | 合法：notes 可选，普通/复杂任务都不阻断 |
| `--prepare` 与 `--finalize` 同用 | `WF_USAGE_INVALID` |
| 准备后锚点/内容变化 | `WF_CHECK_STALE` |
| manual 在准备时未答、定稿补答 | 定稿按当前答复重算（不再 not_run） |
| 机械修订后范围逐条相同 | 旧快照复用，旧 Check 不失效 |
| 机械修订后触碰面变化 | 新快照/新 Check；旧结论失效 |
| AI 观察未声明 `observation_allowed` | `not_run`（发布段同口径拒绝） |
| 观察路径缺失/摘要不符/越界 | `not_run` 或 `WF_CHECK_FAILED` |

### 5. Good/Base/Bad Cases

- Good：`--prepare` 跑长测 → 写 notes → `--finalize` 复用同一锚点；格式修订后 `task-start` 复用旧快照，旧 Check 仍有效。
- Base：准备后代码未变但 notes 改了，定稿只重算 manual；范围变了就重准备。
- Bad：准备时 manual 未答、定稿补答仍用缓存 not_run；格式修订后重拍快照/重跑 Check；观察证据替换后仍消费旧 Check。

### 6. Tests Required

- `scripts/tests/wf_runtime/test_check_publish.py`：prepared 判据、无 notes 准备段、`skip_manual/only_manual`。
- `scripts/tests/wf_runtime/test_ai_observation.py`：观察准入、摘要机械补、证据进锚点。
- `scripts/tests/wf_runtime/test_normalize_equivalent.py`：批准身份保留、机械重入快照复用。
- `scripts/tests/wf_runtime/test_work_reuse.py`：复用路径进内容域。
- `scripts/tests/wf_runtime/test_wip_disjoint.py`：插单边界与已批准触碰面。

### 7. Wrong vs Correct

#### Wrong

可证明的格式修订也把 `approved_version` 推到新版本、重拍 `entry_snapshot`，导致旧 Check 的
`plan_version`/`entry_snapshot_digest` 全部失配；一次 JSON 空白调整就要重跑长测。

#### Correct

`plan.version` 前进、`approved_version` 保持旧值；`normalized_plan_version` 沿等价链归一回旧批准；
触碰面逐条相同时 `_mechanical_reentry_snapshot` 复用旧快照，旧 Check 锚点仍成立；触碰面变化才重拍/重跑。
- `scripts/tests/wf_runtime/test_archive_from_draft.py`：省略 `object_digest` 的 finish 决定通过。
- `scripts/tests/wf_runtime/test_archive_draft_preexisting.py`：默认不带走、显式纳入、draft-only 守卫。
- `scripts/tests/wf_runtime/test_task_check_draft.py`：`--out` 写出含 `check_anchor` 的骨架；默认仍只打印。

### 7. Wrong vs Correct

Wrong：把机制已经算出的摘要/锚点写进 help 的“必填”，让人/AI 从错误输出里抄。

Correct：入口现算并写回；显式值只作校验；骨架能落盘就落盘（`--out`），默认只打印保留只读语义。

## 7. 并行纪律：`run_all.sh` 独占夹具

`run_all.sh` 使用 `/tmp/wf-fixtures/*` 与**测试发行副本**（默认 `~/.cache/wf-test-release/<version>`，
不重建产品树 `docs/workflows/wf-release`）。入口持全局 `flock`：第二个根运行器在写夹具前拒绝；
嵌套运行器校验祖先进程仍持有内核锁。worker 在私有 `/tmp` 持局部锁，只共享结果和只读输入。
单跑某套件用 `WF_SUITES="<name>" bash scripts/tests/wf_runtime/full/run_all.sh`
（它会自己重建夹具），不要直接 `python3 rXX_tests.py`。

两层并行是**分开**的开关，互不继承：

| 层 | 开关 | 默认 | 说明 |
|---|---|---|---|
| 单元层（suite/flow/extra 同池） | `--serial` / `WF_TOTAL_JOBS`（兼容 `WF_JOBS`） | 并行（min(8, cpu_count)） | `unshare` + bind mount；`--serial` 或 `WF_JOBS=1` 退回宿主 `/tmp` + 无 `unshare` 的串行域（确定性、排障、AC1 对拍面） |
| repro 用例层 | `WF_REPRO_JOBS` / `repro/run.sh --jobs` | run_all 为 min(8, cpu_count)，独立入口为 1 | 每用例独立 `mkdtemp`，父进程独占写 `repro-state.json`；`--jobs 4` 与 `--jobs 1` 结果逐项一致 |

**串行集合（2026-11-14 清空，任务 11-13-wf-runner-speed-quality）**：原 13 个强制串行
套件全部转入并行池——chmod 写入失败注入改由 `wfdrive.deny_writes` 三探针等价契约承担
（chmod 层 + ro bind mount 层按探针结果选择，fail-closed；空目录注入由助手哨兵统一）；
其余 11 个保守遗留项经五项审计（夹具来源/共享路径/用户状态/pty·sleep/嵌套运行器）确认
并行安全。今后确需串行的单元：`units.json` 置 `"parallel": false` 并在 `notes` 登记
具体理由（`load_units` 校验 notes 非空，防无理由串行回潮）。`--isolated-user` 特判
（cp3/r1r2）由 `units.json` 的 `isolated_user` 字段经 `PLAN_ISOLATED_UNITS` 下发为
`WF_ISOLATED_UNITS`，run_all/run_one 同一成员判定——套件特判不进 bash 分支。

**注册表与记录（2026-11-14 起）**：注册表是 `units.json`（顶层 `units`，schema 2），
四类可计划单元（suite/flow/extra/candidate）同池，每条声明 `expect`/`fixture`/`script`；
`plan.py` 是唯一计划源，输出五段记录 `name:kind:expect:fixture:script`（`PLAN_UNITS` /
`PLAN_UNITS_PARALLEL` / `PLAN_UNITS_SERIAL`）。worker 只消费记录：`kind` 到
`execution.py --kind` 的映射（suite|candidate→suite、flow|extra→flow）、`script` 来源、
夹具分派（template/install）都只在 `run_one.sh` 一处。**不要按 `<name>.py` 拼脚本**
（`f0` 的执行脚本是 `p5_f0.py`）。`--expected` 与 `execution.verdict` 的 observed 比较：
少跑/多跑用例都会让整次运行变红。

**结果锁与测试域（2026-11-15 起）**：锁序固定 fixture → 当前域结果锁 → release。结果锁是**域**锁：
生产固定 `/tmp/wf-test-results-<uid>.lock`（一个 UID 一把，prune 不回收、不建 per-run sidecar），测试域为
`<WF_TEST_SCOPE_ROOT>/locks/results-<uid>.lock`。显式 `WF_RESULTS_DIR` 的 plan 镜像只短期持锁写
plan/owner marker；普通无显式结果的 `--list/--dry-run` 零锁零写。runner 管理的写入口（results/cache/meta/
state/夹具根/pycache）必须落在 owned scope 内（`HOME` 例外：见 §12.3，SUT 语义依赖宿主 HOME），越界写前拒绝；suite 自有固定 `/tmp` scratch 不在
scope 保证里。namespace 单元覆盖 `/tmp` 前记录宿主 mount 域、覆盖后关闭继承的宿主 FD 副本并标
`WF_UNIT_DOMAIN=unit`：生产锁 helper 域不符即拒绝，不把私有 `/tmp` 同名 inode 当宿主锁；显式 scope 的
fake runner 可只在自己 scope 内建测试锁，但不能声称继承宿主锁。

**结果身份与目录认领（2026-11-18 起）**：结果目录的协议身份由
`.wf-results-owner.json`（schema 2：owner/root/lifecycle_protocol/intent/run_id）与
`run-state.json`（schema 2：run_id/root/role/state/cleanup_state/evidence_state/
retained_paths/reasons/时间戳；**无整次 status**）共同表达。`resource_lifecycle.begin-run`
在 lease 持锁时唯一一次**认领**：只接受不存在，或无主且完全为空的安全路径；已有 plan-only
（含同一命令的预览）、finished、active、残缺、旧格式或非空目录一律拒绝且保留原字节。
三个初始化 checkpoint 只在 helper 内 `os._exit(97)`，shell 原样退出、不启动 controller/不清理。
`finished+cleaned` 只是历史事实，不再是复用或删除许可；默认执行不轮转、不观察历史结果。
显式 `WF_RESULTS_DIR` 时 plan.json 仍镜像写入，但已有 plan-only/计划镜像不再被第二次认领。
直接 `plan.py --list` 不创建结果目录。
默认 dev 执行在本代结果目录构建私有测试发行；`--no-build` 才消费共享 `WF_TEST_RELEASE_CACHE`。
跨 run 模板复用由 `--template-cache` 显式申请（默认 run-owned），负开关仍禁止缓存。
`prune-results` 只报告退役候选（`PRUNE-CANDIDATES=<n> PRUNE-KEPT=<m>`）；删除只经
`inventory-results` 精确盘点 → `retire-results` 的内容授权（safe-legacy 仅空壳；
manual-retained 展示整树快照并在 TTY 确认后再核归属/活引用/快照，变化即取消整次删除）。

**解释器身份（2026-11-15 起）**：tool/SUT 身份只由 `scripts/python_runtime_identity.py` 解析：
`SHA256(UTF8(canonical_JSON))` 覆盖 normalized invocation 与 realpath(sys.executable/prefix/base_prefix)，
调用文件与 binary 另按文件字节哈希；**不 walk prefix/site-packages**。身份进 build inputs，但原始路径只在
进程内参与计算。SUT 驱动解释器的既有异解释器约束不变。

**SUT 驱动解释器契约（2026-11-14 起，不得当纯清理）**：被测 `wf.py` 的驱动解释器
默认保持**异于运行器的解释器**（`wfdrive.PYTHON` / `_harness.WF_PYTHON` 两处单点默认，
`WF_TEST_PYTHON` 可覆盖）——`wflib/session.py::l2_anchor` 跳过与自身同解释器的祖先，
统一解释器会把进程锚点推出 harness 之外（随调用方环境漂移、不可复现，自动会话入口
`WF_IDENTITY_UNRESOLVED`）；full 层没有任何断言消费真实进程锚点，所以"统一"是无断言
覆盖的 SUT 可见行为变更。工具侧（install.py/wf-dev-deploy.py 启动）用
`wfdrive.TOOL_PYTHON = sys.executable`，与 SUT 驱动面不共用默认。数据侧
`/usr/bin/python3` 断言字面量不动（白名单 + 守恒校验）。

并行/串行的等价性要**定期对拍**（改 runner 后至少一次）：跑一次 `--full --repro green` 和一次
`--full --repro green --serial`，比对两份 `RESULTS_DIR/lines`（套件名/rc/status）、`repro/*.json`
（逐用例 mode/green/red/verified）与流程行的 `rc/PASS=`。除运行期 id（task id 等）外必须逐项相等。
2026-11-13 实测：59 套件 + 85 repro + 5 流程全部相等，并行 204s / 串行 301s。

**选择器**：`WF_SUITES`（套件名）、`WF_TAGS`（tag，多值取并集）都隐含 `--subset`；两者同时给出取**交集**，
为空即报错。未知套件/tag 一律非零并列出可选值。`--changed`/`--changed-files` 只产出建议
（`units.json` 的 `modules`：精确文件键优先，其次最长目录前缀；未映射的改动单列，不猜），
必须配合 `--list`，不自动执行。

**夹具模板（run 内构建 + 跨 run 缓存，2026-11-14 起；2026-11-15 收紧身份）**：`run_all` 构建一次
`wf_fixture.sh + f1_init.py` 的产物当**只读模板**，每个单元通过 `fixture_scope.clone` 复制到独立目录。
复制不会搬走记录里的绝对路径与外部暂存目录，所以复制后必须
`template_check.py <dir> --repoint-from <源> --expect-repoint-min 1`：`.wf/bin/wf.py` 与安装记录都在、
candidate 模式下 version/ref 仍等于本次候选、记录里的旧前缀被改写成当前项目、且**至少改写 1 个文件**。
**安装记录会按安装时的绝对路径登记技能根（`installation.json` 的 `assets[].root_ref`）**，
`recovery.md` 里也有 `python3 <项目>/.wf/bin/wf.py` 的绝对路径——不迁移的后果不是报错，而是后续
uninstall/reinstall 类入口去操作**模板目录**（共享可变状态、静默串味）；改写 0 个说明记录与
`meta.root` 不一致，该单元直接失败（`TEMPLATE-REPOINT-MISMATCH`）。

跨 run 缓存载体是 `<WF_RESULTS_CACHE>/template/<key>/` + 同级 `<key>.meta.json`，唯一实现在
`full/template_cache.py`。`key = <inputs_digest12>-<slot>`：inputs 是 `sha256` 规范 JSON（登记资产、
dev-manifest、build/测试/runtime helper 字节、tool 与 SUT 路径字符串身份 + binary 字节、full 受控子树、
协议 schema，dev 另含完整 HEAD、candidate 另含 release subject）；slot 是 `py<major.minor>-<deploy>
[-<version>-<ref>]` 的 urlsafe-base64（可逆，不靠 sanitize）。纯 touch 不变、dirty 即 miss；
**dev HEAD 不可读时固定走 run-owned 模板**（不读写跨 run 槽，也不签 unknown）。
发布走有界 journal：staging → journal → 备份/安装 → repoint → 摘要/meta → 验证 → 提交；repoint 会改写
记录路径，摘要只能在它之后算。只有摘要已记录且验证通过的新代才前滚，否则按冻结旧代回滚；两代都不可
验证时 fail closed 保留现场。meta 是 schema 1，命中要 `meta.root/key/inputs_digest/实际 tree digest`
全 match 并过空态/身份校验与 `source_hygiene --strict`；缺 meta 或旧无版本 meta 只算 miss。
只迁移同槽位且 owner/root/身份完整的 legacy key（`<digest12>-<pyver>-<deploy>[-<version>-<ref>]`），
其他版本/无主目录不自动清理。同槽位单条意味着共用 cache 的 dev 双 checkout/worktree 不同 HEAD/dirty
输入、candidate 同 version/ref 异内容都会交替 miss 重建；槽数量仍随版本/deploy 增长，没有全 cache 上限。
排障用 `--no-template`（整套模板机制，含缓存）或 `--no-template-cache`（只关跨 run 缓存）。
模板缓存条目只读：任何重锚定都发生在克隆产物上。

**发行消费期与阶段（2026-11-15 起）**：run_all 的入口先经 `runner_protocol.py` 剥离并校验
`--_wf-internal <lease|controlled|execute>` frame，用户 argv 里的保留 `--_wf-*` 一律拒绝。public 只做一次
禁写 pyc 的 preflight（list/dry-run 在此结束），lease 内唯一一次 final plan 并冻结 `plan.json` 字节 + token，
controlled 持 release 独占锁（根外固定 `<root>.lock`；ensure/恢复独占、check 共享只读、竞争明确 busy 退出 75）
或跑完整 candidate validator 后写 `release-context.json`，execute 先核祖先/三把锁/两处冻结字节再执行。
`--check` 遇未完成 journal 返回 recovery-required（只读）；恢复入口是 ensure。runner 消费期保持独占到
全部 worker/repro 结束，外部 ensure/check 因此可能暂时 busy。模板/发行两 cache 共用同一 journal/恢复协议。

**pyc 策略（2026-11-14 起）**：运行器统一下发 `PYTHONPYCACHEPREFIX`（默认 `$RESULTS_DIR/pycache`，
`WF_PYCACHE` 可注入），**不再** `PYTHONDONTWRITEBYTECODE`。pyc 不落源树、不落夹具；`source_hygiene.py`
在 run 前后做 delta 对拍（新增即 `SOURCE-TREE-POLLUTED`，存量只警告 + 给清理命令），模板缓存条目用
strict 绝对判据。手工跑单元层也要带前缀（见 §8 T0）。

**运行中不要编辑 runner 文件**：`bash` 按偏移增量读取脚本，运行期间改 `run_all.sh`/`run_one.sh`/
`repro/run.sh`/`plan.py` 会让运行中的实例读到错位内容，结果不可信（2026-11-13 实测：
一次全量因此作废重跑）。要改就先停掉运行，改完按下面的顺序重验。

**验证顺序（省墙钟，别一上来就全量）**：

```bash
python3 -m unittest discover -s scripts/tests -t .            # T0  ~4s
WF_SLOW_TESTS=1 python3 -m unittest scripts.tests.wf_runtime.test_run_all_contract  # 契约 ~25s
WF_SUITES="r67_tests r70_tests" bash .../run_all.sh           # 冒烟 ~20s（r67 是唯一复制 run_all 的套件）
bash .../run_all.sh --representative --repro green            # 预收口 ~3min
bash .../run_all.sh --full --repro green                      # T2 收口，一次
```

---

## 8. 收口前的最小证据集（四层）

**只在对应层付出对应成本**：全量入口不承担“每次编辑后的快速反馈”。

| 层 | 何时 | 命令 |
|---|---|---|
| T0 快速 | 每次编辑后（<10s） | `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`（已包含 `wf_runtime`/`wf_review`，**不再重复跑子目录**；前缀保证 pyc 不落源树） |
| T1 定向 | 改动命中模块时（<2min） | `bash scripts/tests/wf_runtime/full/run_all.sh --list --changed`（看建议，不执行）<br>`WF_TAGS=review bash .../run_all.sh` 或 `WF_SUITES="r68_tests r70_tests" bash .../run_all.sh`<br>`bash .../repro/run.sh --group review --mode green --no-build` |
| T2 阶段收口 | 任务收口/合并前 | `bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green`（59 套件 + 4 流程 + r72 + green repro）+ 单元层<br>`python3 scripts/build-wf-release.py --verify --verify-token-parity`<br>`python3 scripts/validate-wf-design.py`、`python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh` |
| T3 发行 | 发行前 | `bash .../run_all.sh --full --repro both`（red 只在这一层全量）<br>`python3 scripts/build-wf-release.py --version <X.Y.Z>`<br>`python3 scripts/tests/wf_runtime/full/prepare_candidate_repo.py --tree docs/workflows/wf-release --version <X.Y.Z> --out ~/.cache/wf-candidate-repo/<X.Y.Z>`<br>`bash .../run_all.sh --representative --repro green --repro-group install --fixture-deploy candidate --release-root <候选仓库根> --release-ref refs/tags/wf-v<X.Y.Z> --release-version <X.Y.Z>`<br>+ `build-wf-release.py --verify --verify-token-parity` |

边界（Phase 1 起的硬约束）：

1. **子集是真子集**：`WF_SUITES=...` 只跑选中的套件；`r72`/`repro`/`f0`/`p5_*` 不再隐式执行。
   子集要跑 repro 必须显式 `WF_WITH_REPRO=1`（`--full`/`--representative` 不需要）。
2. **repro 默认 green**：`run_all` 的全量/代表集默认 `--repro green`；red 只在 T3 或断言变更时跑。
   独立 `repro/run.sh` 的默认仍是 `both`（兼容旧调用）。
3. **`--mode auto` 是 red 闸门**：首次运行、新用例、helper/脚本/被测 payload 目标变化 → 该用例 both；
   未变化 → green；candidate 模式遇到“需要 both”直接报错，要求先在 dev 模式跑 red。
4. **发行边界**：T1/T2 只用测试发行副本（`~/.cache/wf-test-release/<version>` + `test-release-meta.json`），
   绝不改写产品发行树；T3 用**带 tag 的候选仓库根**（`prepare_candidate_repo.py` 产物），
   candidate 夹具必须由候选 `install.py` 部署并核对 `installation.json` 的 version/ref/rules_digest。
5. **`--no-build` 必须校验新鲜度**：测试发行 meta 或 `<候选根>.meta.json` 与当前源树/树摘要不一致 →
   拒绝运行，不静默使用旧副本。
6. **candidate 只认 candidate-clean**：repro 用例须同时满足 `assertion_target=installed` 与
   `stage_role=scaffold`；其余列入 `skipped_non_candidate`，**不算通过**；套件侧 `candidate_clean=false`
   的不得用于候选证明（大量历史套件仍硬编码源码 `payload/lib`）。
7. **red 的语义**：前置失败不算 red 成功；注入后仍绿必须失败并输出目标断言。
8. **失败传播不降级**：套件退出码、夹具/`f1_init` 失败、结果行缺失/重复/畸形、子进程崩溃/超时、
   repro 前置失败、分组零匹配、汇总数字不一致——任一都让 `run_all` 非零退出。

任一失败先归因（实现缺陷 → 修实现；实现正确但事实不足 → 才回修机制稿），不改判据迁就绿灯。

---

## 9. 审查材料与交付集合（2026-11-12 第二轮 dogfood）

**Trigger**：改动 `review.context` 的材料生成、`check.object_paths`、`pending_delivery_paths`、
或 `task-approve` 帮助文本时。

**Contract**：

| 判据 | 唯一实现 | 调用点只消费 | 断言锚点（`scripts/tests/wf_runtime/`） |
|---|---|---|---|
| 本任务交付集合 | `scope.delivery_set()` | `check.object_paths`、`review.context`、`tasks.pending_delivery_paths` | `test_delivery_set.py` |
| 材料片段生成 | `review.materialize_delivery()` | `review.context` | `test_material_diff.py` |
| Check 下一跳 | `tasks.check_next_hint()` | `cmd_task_check` | `test_check_next_route.py` |
| 帮助取值域 | `decisions.DOMAINS` | `cli.COMMAND_HELP` | `test_help_domains.py` |

**反例（真实发生，dogfood F13/A#4）**：`_material_diff` 注释写着"必须含未跟踪新文件"，
实现却只跑 `git diff [HEAD] -- path`——未跟踪文件两种调用都是 0 字节，异常还被吞成
`owned=[]`，最后写成 `# 无工作树差异`。注释引用了历史反例、实现复现了历史反例。

**Wrong**：
```python
diff = _material_diff(ctx, record)
records.atomic_write(..., diff or "# 无工作树差异\n")
```

**Correct**：
```python
delivery = scope.delivery_set(ctx.root, record)          # 唯一交付集合
material = review.materialize_delivery(ctx.root, delivery["paths"])
# 未跟踪 → git diff --no-index /dev/null <path>；失败 → problems + [wf-material-missing]
```

**Rule**：
- "无差异"只能由**交付集合为空**推出；生成失败必须写进 `materials/status.json.problems`
  并在正文留 `[wf-material-missing]`，不得与"无差异"共用一句文案。
- 帮助/示例里的取值域从登记表生成，不在第二处手写（`approve-light` 残留就是这么来的）。
- 文档与实现的忽略集合冲突时，以发行清单 `gitignore_managed` 为唯一枚举，安装器缺该字段即拒绝。
- 新增断言必须做过回退注入验证：临时改回旧实现时用例变红，恢复后字节一致
  （本轮对 R1/R2/R3/R5 各做了一次，见任务 `implement.md` 的收口自检）。

---

## 10. 审查输入面、外发授权与夹具的联动（2026-11-13）

**Trigger**：改动 `review.report_input_problems` / `drop`-allowlist 脱敏 / `review-launch` 的
材料与范围校验 / `check.anchor_parts` / 验证日志落盘 / 任何"新增判定字段或决策域"时。

**Contract**：

| 判据 | 唯一实现 | 同批必须核 |
|---|---|---|
| 报告输入面（状态头/必需字段/verdict/findings；`read-scope`/轴可选） | `review.report_input_problems` | `lint`、导入、判定三处调用同一实现；`test_report_input_single_source.py` 断言同名 check 三处一致 |
| 未覆盖轴 | `review.merged_coverage` | 只作事实投影（`coverage.uncovered` / `undeclared_axes`）；不设人签缺口通道，不阻断判定；`test_review_coverage.py` |
| 外发确认范围 | `authorize.export_scope`（`scope_digest` = task + materials） | 旧确认无 `scope_digest` 一律要求补录；夹具里的 export 决定必须带 `task` + `materials` |
| 脱敏入库 | `authorize.redact`（保留白名单） | 未知字段/嵌套结构一律丢弃；`quote` 只留遮罩摘要 |
| 材料差异源 | `review.materialize_delivery(base=task.baseline_head)` | 已提交的中途改动必须出现在 `diff.patch`；基线不可达要如实报 |
| 验证日志 | `check._log_payload`（头 64 KiB + 尾 192 KiB） | 截断必须可见；记录只留 summary+digest |
| 实例定义快照 | `check.workflow_snapshot_digest` | 实例任务缺快照报 `WF_RECORD_INVALID`，不折 null |
| 验证输入内容身份 | `check.verification_inputs_digest`（必须执行的验证项的 `input_refs`：`from: project` + 实例 `from: input` 且声明为 path/artifact_ref） | 锚点键集合 +1、旧 Check 一次性失效；`secret_ref`/项目外/解不出的值不读；`test_anchor_workflow_snapshot.VerificationInputsTest` |

**夹具联动（本次实测）**：把外发确认加成"task + materials"、把报告加首行 `status=done` 之后，
`full/run_all.sh` 从 12 项失败回到 149 项全过。原因是 **12 个失败全部来自夹具没有跟上接口**，
不是实现回归。**Rule**：改输入面/外发守卫的同一批，先跑
`WF_SUITES="<受影响的套件>" bash scripts/tests/wf_runtime/full/run_all.sh` 与
`bash scripts/tests/wf_runtime/full/repro/run.sh --no-build`，再跑全量；
`run_all.sh` 只构建/校验测试发行缓存；收尾核对产品树摘要不变，不再用历史版本覆盖产品树。

**新增字段/域的登记实例（照此四件套）**：`workspace_exclusion` 决策域 →
`execution.workspace_exclusions` 字段 → 机制稿 §1.1/§1.3/§3.5 登记 + 实现稿 §2.3 域表 →
`test_workspace_exclusion.py`（含幂等与失效两负例）。

**启用前置（2026-11-24 复核）**：`enable` 与 `enable --new-session` 共用 `cli._enable_guards`（Trellis 互斥 + `check_platforms`），且**在写任何记录之前**跑——否则命令拒绝了仍留下 `activation.enabled=true`，后续命令按已启用放行。断言用 `test_enable_guards.py`（行为 + 源码顺序两段）。加新启用入口或新前置时，两处调用点与这个顺序断言同批核。

**复审补充（2026-11-13）**：改入口参数或新增判定事实时，同批核四件**自述面**，缺一件即算遗留——
`COMMAND_HELP`（`wf help` 是唯一自述来源，必填/可选必须与实现一致）、`status`/`review-status` 的事实投影
（新事实必须在状态页可见，否则 AI 拿到需人裁决档却不知道怎么走）、任务记录模板（机制稿写"初值空数组"
就必须在 `new_task_record` 里真的建这个键）、脱敏规则（中文凭据词 `口令/密码/密钥/令牌/私钥` 也属遮罩范围；
人写的 quote 只入遮罩摘要 + digest，不入原文）。

## 11. 审查判定：主会话复核与两源覆盖（2026-11-13）

> **状态（2026-12-11 复核）**：本节判定实现（`validate_main_review`/`merged_coverage`/
> `report_input_problems`/关闭证据、`review-status` 投影）仍是现行契约；归档收尾按
> §19 显式对象、§30 收口契约与设计稿 §4.4/§5.3 执行。

**Trigger**：改动 `review.decide`、`review.validate_main_review`、`review.merged_coverage`、
报告输入面、`review-context` facts 或归档收尾时。

**Contract**：

| 判据 | 唯一实现 | 同批必须核 |
|---|---|---|
| 主会话最小复核 | `review.validate_main_review` | `review-decide --main-review` 产生 verdict 时必填；协议 `wf-main-min-v1` 必填；最小字段 `task`/`round`/`main_findings`，`adopt`/`axes`/`report_review`/`finding_review` 可选；空 `adopt`/轴占位按未采信/未覆盖处理，只有 protocol 或无 verdict/main_findings 拒绝；`--main-review-draft` 只生成骨架、不写记录；`reviews.main_reviews[]` 按 `(round, file_digest)` 幂等，判定后不可替换 |
| 覆盖事实 | `review.merged_coverage` | 轴由主会话复核或采信报告的 `pass/fail` 投影为事实（`reliance=none` 不贡献、`partial` 仅列出的槽位、`primary` 全部轴）；未覆盖只作事实投影，不设缺口人签通道、不阻断判定；`review-status` 同源投影 |
| 报告边界 | `review.report_input_problems` | `read-scope`/轴可选且不作判定门禁；报告旧 `excluded-scope`/`scope-exceptions`/`material-gaps` 与 `materials` 出现即 `WF_REVIEW_INVALID` 拒绝；不要求每份报告覆盖所有轴 |
| 关闭处置 | `review.dispositions_problems` + 判定门禁 | 关闭只认 `resolved`/`invalid`，`deferred`/`rejected` 只留痕；须显式 `round`+`slot`+`finding_id`、非空 `reason` 与非空 `recheck_by`；reviewer 报告提出的 finding 不得由同一报告复核（main 可自复核）；证据前缀硬门禁已裁剪，`evidence_refs` 只作审计事实，不核 `check_id` 绑定 |
| reviewer 入口范围 | `review.context` | facts 返回 `submitted_scope`/`readable_scope`/`exclusions`；`readable_scope.business_code=["**"]`、`focus_paths` 是审查重点不是读取上限 |


**夹具联动**：`wfdrive.write_main_review` / `_review_flow.main_review` 生成夹具复核；
`r68/r69/r70/r71/r75` 的 `imported` 槽位必须与复核 `report_review` 一致，finding 必须带 `slot`
（同 id 多槽位时 `finding_refs` 也要带 `slot`）；`f1_init` 断言归档终态出口指向下一对象。

**反例（本轮修复的失败）**：`scope-exceptions` 自述越界只进 gaps、`read-scope: [".env"]` 与排除面并存仍 pass；
A 全 pass、B 全 uncovered 仍算全覆盖；
`review-decide` 缺主会话复核时直接按报告 pass；拿 finding 自身存在、验收项存在或判断记录当 blocking 关闭证据（报告是辅助输入，不是修复事实）。

**Tests Required**：
- `scripts/tests/wf_review/test_review_coverage.py`：无主会话复核 → `WF_REVIEW_INVALID`；`fail` 无 finding → `WF_REVIEW_INVALID`；`pass` 不能覆盖未关闭 blocking；关闭只认 `resolved`/`invalid`（`deferred`/`rejected` 不关闭），不按 `accepted`/证据前缀；复核判定后不可替换。
- `scripts/tests/wf_review/test_report_boundary.py`：报告旧 `excluded-scope`/`scope-exceptions`/`material-gaps` 出现即拒绝；`read-scope` 可选且不作判定校验；`review-context` 返回授权范围事实。
- `scripts/tests/wf_runtime/test_envelope_cache.py`：按 `session_id`/`issued_id` 分文件，缺标识不缓存。
- 全量：`python3 -m unittest discover -s scripts/tests`；`WF_JOBS=1 bash scripts/tests/wf_runtime/full/run_all.sh`。

**Wrong vs Correct**：
- Wrong：把五轴全 uncovered、缺 `adopt` 或空轴占位当成必须拒绝的输入门禁；或把 `accepted`/`verified` 证据前缀当成关闭条件。
- Correct：最小复核按 `protocol/task/round/main_findings`（或填 verdict 的骨架）判定；空 `adopt`/轴按未采信/未覆盖投影，未关闭 blocking 与必要验证仍按判定规则阻断；关闭只看 `resolved`/`invalid` + 显式三元组/理由/复核人。



## 12. wf 测试运行器的执行与证据契约

### 1. Scope / Trigger

修改 `scripts/tests/wf_runtime/full` 的执行、选择、夹具、计量与缓存时遵守本节。完整验证是单元层加集成层；字段变体迁移必须逐条映射旧断言，不能只比较 suite 数量。

### 2. Signatures

- `execution.run(argv, log_path, *, timeout, cwd=None, env=None, pass_fds=())`（`pass_fds` 是 controller 的显式 FD 白名单）：完整 stdout/stderr 日志、单调时间、退出原因、进程清理。
- `execution.verdict(log_path, rc, kind, expected=None)`：集中适配 suite/flow/steps/repro；任意 PASS 子串不算断言。**PASS 计数的唯一消费来源是结果 JSON 的 `assertion_result`**（run_all.sh 不在 shell 里复制行文法判定）；套件输出契约（三汇总行格式 + PASS/FAIL 行文法 + steps 终态）文档化在 execution.py 模块 docstring。
- `fixture_scope reset|clone|move|remove|claim-plan|begin-run(委托)|lease|lease-results|lease-domain|check-lease|check-results-lease|create-scope|check-scope|prune-results|inventory-results|retire-results`：临时/结果/夹具归属、锁域与存量处置（prune：**只读**候选报告 + 前缀隔离 + keep/exclude；inventory/retire：cache 浅扫或精确 results/fixture 两种互斥模式，精确模式产出整树 `entries` + `snapshot_digest`；safe-legacy 仅空目录/根身份空壳，manual-retained 同一确认与逐项删除写序）。`begin-run` 的唯一实现在 `resource_lifecycle.py`，只做认领，不清理旧代。`move` 只用于模板缓存发布/失效：要求 marker 存在且 owner 匹配，搬动后重写 marker（`remove` 仍严格比对 `root`）。
- `resource_lifecycle`：schema2 owner、run-state、receipt/unit_execution 原子写、产物登记、初始化 checkpoint、inventory 选择格式/集合摘要/TTY 确认/外部报告/逐项删除的共用写序；不杀进程、不扫全根、不实现材料事务。
- root 维护前一采样只做一次浅层 observe：直接子项 + owner/state/meta/journal（≤1 MiB、不跟链接），
  不递归树/不算摘要/不恢复；深层 inventory 另由显式命令产生。坏 journal 的 cache-key reset 必须整组
  选中同 key 材料，材料 marker/正式 meta 只能在对应树确认不存在后删除。
- `runner_cleanup.assess_execution/assess_run/finalize`：supervision→cleaned/unknown/failed 的唯一解释；cleanup 与 evidence 分开归因；只有 cleaned 才按 FIX→LEGACY_FIXTURE_ROOT→RUN_TEMPLATE→PRIVATE_RELEASE 删除，首次失败即停。root controller（`execution.runner_control`，同 C 进程）负责聚合、finalize、schema4 摘要发布与 run-state 终态；取消、终核失败或证据坏损仍走同一清理出口。`execute` shell 无成功出口。
- `results_summary.write_metrics/read_metrics/build/publish`：schema1 测量交接（绑定 run_id/root/role 与 plan/context/lines/units/repro 输入摘要），schema4 摘要原子发布并全对象读回（`status=ok|failed`，失败带 `failure_kind`）；`historical_conclusion` 是盘点侧的新版/历史读取点。gate/cleanup/成功结论只来自 controller 当前证据。
- `template_cache acquire|inventory|retire` 与 `wf_test_release --inventory/--retire`：恢复→迁移/命中→发布收拢为一个修改型入口；F1 只有材料确已删除才删 journal；测试发行 staging/backup 用独立 material-owner（schema1、owner=`wf-test-release-material`）先写后建/改名；O1 按 marker/material-owner 判归属，unproven 只可 manual-retained（TTY+集合摘要，缓存另加 `unproven-cache`）。
- `repro_select execution_context()`、`public_inputs()`（source/helpers/executor/runner 的唯一产生点）、`local_inputs(case, groups_doc)`、`red_subject(case, local, public, context)`、`input_fingerprint(case, local, public, context)`、`auto_modes(cases, groups_doc, fixture_deploy="dev")`、`validate_repro(root, bundle, evidence_root, run_id)`（gate/writer 共用的纯校验：结构 + 逐相位 receipt 终态/错代/路径/命令身份/监督清理/本地回收，返回 `phases{planned,passed,failed,unverified}`，不重算公共摘要）、`commit_state(results_dir, bundle, expected_sha, expected_size, run_id, evidence_root)`（唯一 writer，只由 root controller 在结束校验/清理/取消都有结论后调用一次；只接收 `verified` 且逐相位 passed 的用例，没有新证明就不写状态文件）、`write_bundle(path, document)`、`list_selection(...)`（纯清单，不读 release/proof/state）、`reset_scans()/scans()`（测试专用公共扫描计数）。
- `wf_test_release --ensure|--check|--lease|--verify-lease`（`--no-lock` 只供已持同一 root 租约的调用方：先用 `release_lock.verify_lease` 证真实持锁，再走 locked 实现）与 `scripts/release_lock.py`：canonical root 固定 sidecar inode、非阻塞独占/共享 flock、busy 退出 75、`/proc` 祖先/FD/flock/mount 域核验。

### 3. Contracts

`WF_COMMAND_TIMEOUT` 默认 180 秒，`WF_REPRO_TIMEOUT` 默认 120 秒，根运行器的 `WF_RUN_TIMEOUT` 默认 1800 秒。超时、中断、非零退出和断言不成立分别记原因，均不能成功。所有阶段保留日志与结果；初始化失败不继续构造半成品套件。缺 worker 结果直接失败，禁止自动串行重跑覆盖原尝试。

夹具只能是安全临时路径或专用测试缓存内目录。非空目录须有匹配其规范路径的所有权标记；符号链接、与项目/发行/结果重叠的夹具拒绝。结束清理自身夹具和模板，保留日志；不自动接管历史目录。`cp3/r1r2` 使用合成执行器确认集合和临时 HOME，不复制真人确认记录；夹具 Git 忽略测试生成的 check-logs，不依赖全局 Git 配置。

`summary`（schema 4）的 `requested_jobs/effective_jobs`、`execution_mode/fallback_reason` 分别描述请求和实际；
`run_id` 与同代 owner/state/控制记录一致，`input_evidence` 记录实际消费的输入快照；`status=ok` 同时要求
门禁、`cleanup=cleaned` 与 `evidence=complete`；
`pool_seconds`/`repro_seconds`/`startup_seconds` 是分段墙钟，`budget` 只报告（60s 目标 / 65s 硬阈值，任意机器硬失败会假红）。
`suite_ran/flow_ran` 由 `lines` × 注册表 `kind` 一次派生（`suite|candidate`→suite_ran，`flow|extra`→flow_ran），
计数不变式：`lines == suite_ran + flow_ran`、`units_total == suite_ran + flow_ran + repro_ran`、
`repro_ran == repro 执行体的 REPRO_TOTAL`（repro 用例不写 `lines`，不与行数比较）。
`template_reused` 的口径是“本次 run 内共用同一夹具源”（run 内构建或缓存条目都算），跨 run 命中看
`template_cache_hit`/`template_source`。成本账目另有 `release_build`（`built|reused|checked`，由 root
controller 准备后写进 `release-context.json`）与 `template_build_sequences`（缓存命中=0、本次发布=1、
模板机制关闭=0）；测试发行 meta（schema 2）与模板条目 meta（schema 1）各带 additive 诊断字段 `builds`。
证据字段 `candidate_commit` 只取自已核 context（dev/未核为 null，候选成功必须非空且等于 tag commit），
`repro_phase_counts` 取自同一份相位核验报告（`planned` 来自冻结 bundle）；未报告的相位不能计为通过。
契约测试的隔离边界：单 class 一个 owned scope（marker 用 `read_scope()` 验回）+ 空 pool；每 case 独立
`WF_TEST_RUN_CACHE`，每次调用独立 `results`/`fixture`/`pycache`；**HOME 不 scope 化**——SUT 的
执行器确认（`~/.wf/interpreters.json`）与 check/归档判据依赖用户级环境，实测换成 scope 内 HOME 会让
候选流程先 `WF_EXECUTOR_UNCONFIRMED`、再在补齐合成确认后 `task-check` 退化成 `WF_CHECK_STALE`
（改变被测语义）；用户 cache 只用快照断言（存在性 + inode/mtime）证明未被触碰。宿主前置条件
（执行器确认 + git 身份）写在 `full/README.md` 的「宿主前置条件」段。
每个逻辑 case 共享**同一个** 900 秒单调 deadline（`CaseWorkspace.budget`，不是每调用新建），子调用
按剩余量收紧、耗尽即失败；账目写 `<scope>/evidence/class-cost.json`。
`stages`（`public,lease,execute` 三行；发行准备与消费锁都在 root controller 内完成）与 `plan-calls`（preflight + final 两行）是每 run 证据，
只在本进程真的完成一次阶段/计划计算时追加，仅当结果目录可写才写、失败不阻断；它们与 `lines` 一样
由本代认领后的结果目录在首次写入时为空，`stages`/`plan-calls` 从本轮计数；同一目录不会再被第二次认领。`init_seconds/suite_seconds` 是**全部执行单元**累计，`total_seconds` 是墙钟。shell 阶段时间用 `/proc/uptime`（10ms 粒度），单命令与**套件耗时**用 `time.monotonic`（run_one 的套件段读 execution 结果 JSON 的 `seconds`，init 段不经 execution 保留本地计时）；不要以伪毫秒整数宣称测量精度。

repro state schema 5，每个用例的 `green` 与 `red` 相位独立且带清理确认：green 记 `execution_fingerprint`，
red 另记 `red_subject` + 产生它的 dev execution fingerprint。identity 拆两件——`red_subject` 是内容主体
（case/脚本/helper/协议/source/targets/build 输入/tool/SUT/平台/release 内容），`execution_fingerprint`
是本 case 输入 + 完整执行 context。candidate auto 只对 candidate-clean 用例要求同 subject **且**同
release 内容/version/ref/runtime 的 dev red，否则拒绝（出口是 dev 同内容 red/both）；candidate green 不续签
red。未知 targets 与旧 schema 1/2 只算 both/legacy，不推导；损坏/未知 schema 不覆盖。冻结来源只有
`inputs.json`（schema 2，原子写一次），env 只传路径；公共输入在 freeze 一次算齐并冻结，worker 只重算
case 局部输入（script/targets/case_meta）并比对 context，gate 只读结构报告不写 state、不重算公共摘要；
唯一全局 writer 是 root controller 在收尾阶段的**一次** `commit_state`；它只接收本代 receipt 终态、
监督清理与本地回收都已确认的用例，candidate 的结束校验由 controller 在写前完成（writer 不重复跑 validator）。
公共扫描次数不随 case 数增长（3 与 30 个 case 都是 source/helpers/release 各一次），旧 schema 1 bundle
明确拒绝、不做兼容层。运行前冻结、运行后与提交前重核同一 bundle 与输入。

两处 cache 的 journal 恢复共用同一状态机（判定只用 journal 冻结的摘要与归属，不比 mtime、不看当前输入
新鲜度）：① 新代可验证（已装到根或仍在 staging）→ 前滚；② 旧代仍在原位且字节等于冻结摘要 → 只清
staging/journal，**不要求 backup 存在**（这是 2026-11-15 修复的窗口：此前该窗口 fail closed）；
事务收尾额外回收 `<root>.staging-<txn>` **父目录**（`new.staging` 记的是 `staging/first`，父目录原本每次留空壳），
fail closed 路径不做这一步（现场要保留）；
③ 旧代已移走但 backup 可验证 → 按冻结 meta/owner 原文回滚；④ 首次发布（old-absent）→ 只撤销本事务的
不完整新代；⑤ 其余（两代都不可验证、journal schema/root 不符）→ fail closed、保留现场、非零。

### 4. Validation & Error Matrix

| 输入/故障 | 结果 |
|---|---|
| rc 非零却 status=ok；缺失/重复/畸形/计划外结果 | 非零，保留原始结果 |
| 字段级失败/零断言/不完整 suite 汇总 | 非零；步骤型输出需全部 WF_OK 和终态 TASK_ID |
| 用例模式/身份/阶段与计划矛盾 | repro 汇总失败，不写可信状态 |
| 测试输入运行中变化；旧 red 摘要不符 | 拒绝证据；auto 要求 both |
| 无主非空目录/符号链接/保护路径 | FIXTURE-REFUSED，哨兵字节不变 |
| 第二个根运行器重叠 | 租约拒绝，不删除对方夹具 |
| unshare 不可用 | 整次按计划回到串行，记录原因；worker 已启动后挂载失败则计失败 |
| 超时/取消/状态写入失败 | 明确非零，保存日志和原因 |

### 5. Good / Base / Bad Cases

Good：同一输入完成 both 后 auto 仅 green；目标变化后先 green 再 auto，仍要 both。
Base：无旧缓存时 both；无主旧夹具时选择新临时路径。
Bad：沿用旧 `verified_both_at` 给新摘要背书；把宿主夹具父目录挂回 worker `/tmp`；自动重跑后覆盖失败证据。

### 6. Tests Required

- `test_repro_selection`：green 不续签 red、helper 子集不刷新旁例、旧状态失效、损坏不覆盖。
- `test_execution`：非零退出和双流日志、阻塞读取/子孙进程超时、真实只读挂载与结果回传、文本适配拒绝假绿。
- `test_fixture_scope`：哨兵不变、符号链接/重叠拒绝、根运行互斥、归属后重建及结果清理。
- `test_results_gate`：矛盾 rc/status、无效时间、缺行/重行、shell 列表引用和 repro 模式一致性。
- `test_runner_hygiene`：G1 `/tmp` 导入注入零命中、G2 pyc 策略、G3 `.gitignore`、G8 假树静态引用全部归类、G9 缺根容错。
- AC18/AC19 的分层断言：资产落点与技能根/祖先都会按"项目→基址→资产"两层包含关系整批拒绝
  （`WF_ASSET_DECISION`、项目外零写入）；`test_asset_boundaries.py` 用同一参数化矩阵覆盖
  `install.py`/`uninstall.py`/`wf-dev-deploy.py`，`test_run_all_contract.py` 用真实 CLI 覆盖资产落点与
  技能根两个向量；uninstall 确认后锁内重新解析根、dev-deploy 预览/首装/追加平台/no-op 均有直接证据。
  install/uninstall 保持单文件标准库自包含，dev-deploy 只消费本地完整计划，三方同判据、发行树由构建器重建。
- 契约"无残留"类断言的实现要求：检测残留进程必须**同时**看 `/proc/<pid>/cmdline` 与 `environ`
  （unit worker 的 argv 是 `bash run_one.sh <record>`，scope 只出现在 `WF_TEST_SCOPE_ROOT` 环境里），
  并要有"只带 environ 引用的子进程也会被抓到"的自证用例，否则该断言可能恒空。
- 本任务（2026-11-15）新增/加强的断言：`test_release_lock`/`test_template_cache` 的六个恢复窗口、
  `test_test_release` 的 `--ensure --json` built→reused 与 `builds` 累计、`WF_GIT_BIN` 注入、
  `test_template_cache` 的单槽双输入交替与 `builds` 不增、`test_repro_selection` 的 3 vs 30 case 公共扫描
  计数相同 / worker 不重扫 source+helpers / schema 1 bundle 拒绝 / 公共输入篡改被 writer barrier 拒绝、
  `test_results_gate` 的 gate 零重扫、`test_fixture_scope` 的 `scope:` 域必须有活动 scope 且同域、
  `test_execution` 的 namespace state locator 清洗与真实 unshare 下的宿主锁不变、
  `test_run_all_contract` 的单 scope/每 case state/每调用目录、plan-only 零 warmup、生产快照不变、
  stage/plan 计数、成本账目、调用计数 shim、取消后可立即重取锁、SUT 级 escape、
  初始化三 checkpoint 真死亡与锁释放、controller/finalize/摘要/metrics 故障矩阵、delete-after-first 部分完成。
- 2026-11-17 生命周期/缓存收口：owner schema2 + run-state schema1、三域 receipts（managed/standalone
  hidden sibling/root）、unit_execution schema1（prep 失败也有终态）、schema1 metrics + schema3 summary（当时）、
  C→G→S→W 确定性故障点与 ready 管道、隔离 HOME/相位 TMPDIR 的清理判定、模板/测试发行
  `acquire`/checkpoint/material-owner、W1–W5/O1/F1 真实入口恢复、inventory/retire 的共同写序与
  unproven 额外确认；默认执行零 observe（维护报告只经显式 inventory）。
- 2026-11-16 补口：`prepare-results` 重置 `stages`/`plan-calls`（复用目录仍 4/2 行）、case 级共享
  `CaseBudget`（递减 + 耗尽归因）、candidate 不建 dev 发行（release CLI 0 次）、独立 repro=1、
  writer barrier 扫描=1、残留进程检测器自证、teardown 无 FD、template 两个恢复窗口、
  发布器 staging 父目录回收、AC18/AC19 的"资产落点"与"技能根符号链接"正式断言（三方入口）、
  证据相位/运行身份/摘要发布/清理与命令监督（C→G→S→W）的故障注入套件。
- 2026-11-16 证据隔离收口：`source_coverage.py --baseline-out` + `candidate-audit.json` 逐 ID 记录
  candidate 实跑（56/59 suite 通过并提升 `candidate_clean`，3 个保留 dev-only 并记录失败断言）；
  `repro_select.HELPERS`/`helper_set=core-v2` 把库来源、scope/layout、候选/上下文/摘要/主 shell helper
  纳入证明输入；`runner_cleanup.py` 聚合命令级 cleanup 并在 unknown 时保留夹具现场；
  scope 校验前禁写 pyc、`--list`/`--dry-run` 零 pycache/零结果写入。
- 本任务的边界套件：`test_python_runtime_identity`（路径身份/字节/dedup）、`test_test_release`（输入身份/树核验）、
  `test_release_lock`（ensure×ensure、ensure×check、共享 check、journal 各窗口、fail closed、lease 继承）、
  `test_template_cache`（键/命中/迁移/恢复）、`test_runner_protocol`（frame 编解码与拒绝面）、
  `test_execute_gate`（祖先/租约/token）、`test_fixture_scope` 的 scope/结果锁段。
- `test_runner_budgets`：`wf.py status`（pyc 预热）5 次中位数 < 500ms（唯一阈值；`WF_PERF_GUARD=0` 显式关闭）。
- `WF_SLOW_TESTS=1` 的运行器/模板契约；候选代表闭环；full green 并行和串行逐项对拍。
- `/proc` 会话 leader 不可见时，用 `setsid --wait /softwares/python/bin/python3 -B -m unittest discover -s scripts/tests -t .` 建立可验证会话，不改产品锚点规则。

### 7. Wrong vs Correct

Wrong：`green` 成功时刷新旧 `verified_both_at`，随后 auto 跳过新代码的 red。
Correct：只写本次成功面的输入指纹；auto 比较当前指纹和 red 证据，缺失/不符即 both。

## 13. wf 测试入口的职责边界（2026-11-18 起）

**Trigger**：改动 `scripts/tests/wf_runtime/full/` 的执行、选择、资源、证据、结论或维护入口时。

**Contract（按可观察事实验收）**：

| 边界 | 唯一判定 | 使用者必须看到 |
|---|---|---|
| 默认写范围 | `resource_lifecycle.classify_result()["claimable"]`：只有不存在或无主且完全为空的安全路径可认领 | 本次结果/夹具/私有发行/日志；历史结果、共享测试发行缓存、跨 run 模板缓存零读写 |
| 目录认领 | `begin_run`/`claim_plan` 共用同一前置判定，拒绝发生在写 owner/plan 前 | 已有 plan-only/finished/active/残缺/旧格式/非空目录保持字节与目录项不变；换新路径即可执行 |
| 历史删除授权 | 精确盘点 `tree_snapshot()` + `snapshot_digest()`；`safe-legacy` 仅空目录/根身份空壳；`manual-retained` TTY 确认整树清单 | 同名手工 `logs/`、替换 `summary.json`、任何确认外条目都不被删除；确认后内容变化取消整次删除 |
| 清理出口 | `runner_cleanup.assess_run()` + `finalize()`；证据成败与清理事实分开 | 取消、候选终核失败、相位坏损仍按本代 receipts 清理；未知现场保留并给原因/定位 |
| 候选资格 | `plan.candidate_reason()`：suite/candidate/flow/extra 同一条资格，审计/覆盖/注册表共用 | 候选计划披露被排除 ID 与原因；零匹配失败；显式请求 dev-only 单元拒绝 |
| repro 相位事实 | `repro_select.validate_repro()`：冻结 bundle 的每个预期相位都有应答 | `planned = passed + failed + unverified`；缺/坏/错代/未确认回收只影响对应相位 |
| 唯一结论 | `summary.json`（schema 4）是整次判定唯一持久结果；`run-state`（schema 2）只记生命周期/清理/证据 | 无 `GATE-OK` 即无本代正式通过；`finished+cleaned` 单独不表示通过；历史 schema 只依原意可读 |

**Rule**：改任一边界时，同批更新对应入口契约测试与本文；断言面向可观察事实（范围、退出码、
结果、保留路径、历史字节、相位计数），不锚内部调用计数。删除被替代路径（旧 prepare 清理、
默认轮转/观察、`.runner.json` 的整次结论副本、跨 run 模板缓存默认开启）及其断言，防止新旧机制并行。

**证据（本任务 A1–A7）**：`test_resource_lifecycle`/`test_fixture_scope`（认领矩阵、整树快照与
退役授权）、`test_run_all_contract`（真实入口的默认零历史写入、取消/终核/发布出口、
显式 `--template-cache` 与假树故障传播）、`test_repro_selection`（相位守恒与 writer 范围）、
`test_results_summary`（schema 4 / `failure_kind` / 历史读取）、`test_test_runner_plan` 与
`test_source_coverage`（候选资格一致与 audit/基线）。

## 14. 审查判定：采信覆盖、未关闭项与材料绑定（2026-11-20）

### 1. Scope / Trigger

改动 `review.launch` / `review.context` / `merged_coverage` / `review.decide` /
`report_input_problems` / `write_materials` 或发行版本守卫时适用。触发原因是 2026-11-20
审查链路修正：旧 Check 可发起新轮、`reliance` 只登记不消费、报告原始 blocking 直接决定
verdict、`submitted_scope` 不参与物化。

### 2. Signatures

- `merged_coverage(main_review, axis_reports)`：`main_review` 为完整主会话复核（`axes` +
  `report_review`）或 `None`（status 投影）。
- `round_open_blocking(ctx, task, round_no, extra_dispositions=())`：把本次 dispositions
  临时并入后，复用 `open_findings` 取本轮未关闭 blocking。
- `scope_binding_problems(ctx, task, launch, delivery)`：核 `submitted_scope` 的 diff 路径子集、
  需求 PRD 与当前 Check。
- `write_materials(ctx, task, round_no, anchor, materials_dir, paths=None, delivery=None)`：
  `paths` 缺省取交付集合；launch 声明缩小时传子集。
- `report_input_problems(payload, *, task=None, text=None, launch=None)`：有 launch 时核
  `read-scope` 是否命中 launch `exclusions`。
- `build-wf-release.py --version X.Y.Z`：README 目标版本必须等于 X.Y.Z；已存在
  `wf-vX.Y.Z` tag 时拒绝重建。

### 3. Contracts

- 最小复核：协议 `wf-main-min-v1` 必填；`task`/`round` 必须显式声明并匹配当前对象；最小合法输入为
  `{protocol, task, round, main_findings}`（`main_findings` 可为空），或填 `verdict` 的骨架；
  `adopt`/`axes`/`report_review`/`finding_review` 是可选富输入，空 `adopt`/轴占位按未采信/未覆盖投影。
  只有 protocol、无 verdict/main_findings、或显式 `finding_review.check` 空占位拒绝；不设五轴/全未覆盖门禁。
- verdict：本轮只由**未关闭** blocking 触发；`resolved`/`invalid` 关闭后可同轮重判，
  `deferred`/`rejected` 不关闭；已修复（内容变化）仍须新 Check + 新轮。
- 发起/取材料：`review.launch` 复用 `gates.check_validity` 并在发起时核 `submitted_scope`
  与交付集合/PRD/当前 Check 一致；`diff.paths` 必须显式给出，收窄比例记入 launch
  `scope.selected/total/narrowed` 与 `review-context` facts。`review.context` 核 launch 的
  `check_anchor`（同锚点重跑 Check 换 `check_id` 视为同内容重验、继续有效；锚点漂移才拒绝）。导入/判定同时核报告的 `check_anchor`；`check_id` 只在锚点也不同时判失效；
  重跑 Check 换 id 不自动失效（同锚点视为同内容重验）；仅锚点不同才失效。
- 材料：launch 的 `submitted_scope` 是物化输入；`diff.paths` 只能缩小，不能扩大，且不得与本轮
  `exclusions` 交叠；显式 `null`/重复路径按非法/去重处理；旧布尔 `diff` 形状直接拒绝，
  不再回退交付集合扣面、不写 `legacy_scope`。报告 `read-scope` 可选且不作判定校验，只作事实；
  `check.json` 只含 Check 公开身份/结果/锚点，不含 `internal_review`。
- 版本：README 目标版本、发行清单版本、tag 三方一致；同版 tag 已存在不得重建。
- 复核修正：判定为 `pass`/`unavailable` 后复核不可替换；判定为 `fail` 或尚未判定时允许追加
  修正复核（旧记录保留并标 `supersedes`）；主会话仍有 `fail` 轴时不得产 `pass`。

### 4. Validation & Error Matrix

| 条件 | 结果 |
|---|---|
| Check 失效/锚点漂移仍发起 | `WF_CHECK_STALE`，不写 launch |
| launch 后锚点漂移仍取材料 | `WF_CHECK_STALE`，不重写材料 |
| 只有 protocol 或无 `verdict`/`main_findings` | `WF_REVIEW_INVALID`；空 `adopt`/轴占位按未采信/未覆盖处理 |
| 主会话 `fail` 无 finding / 缺 `--main-review` | `WF_REVIEW_INVALID`，给骨架/修复/登记出口 |
| 本轮仍有未关闭 blocking | verdict `fail`，facts 带 `open_blocking` |
| 关闭处置用 `accepted`/`verified` 旧值 | 不关闭；只认 `resolved`/`invalid`，`deferred`/`rejected` 只留痕 |
| `submitted_scope.diff.paths` 超出交付集合 | `WF_REVIEW_INVALID`，不物化 |
| 报告 `read-scope` 与排除面交叠或超范围 | 可选字段，不作判定校验；不因它拒绝报告 |
| `submitted_scope.diff.paths` 命中 launch exclusions、为 `null` 或重复 | `WF_REVIEW_INVALID`（重复去重后计 selected） |
| 旧布尔 `diff` 形状 + launch exclusions | 直接 `WF_REVIEW_INVALID`；不兼容回退、不写 `legacy_scope` |
| `status.json` 的 `buckets` | 只列本轮实际物化的路径，不泄漏整份交付集合 |
| 报告 `read-scope` 是更宽 glob | 不作判定校验；只保留请求侧 read-only 事实 |
| 请求的 `exclusions` 省略/缩小必排面 | 必排面（`.env`、私钥、配置等）始终并入；请求只能追加；非数组拒绝 |
| `submitted_scope.diff`/`requirement`/`test_results` 形状非法 | `WF_REVIEW_INVALID`（旧布尔形状也不再兼容） |
| 显式空 `readable_scope` | 表示不授权额外读取；报告 `read-scope` 仅作事实、不自动放行材料外读取 |
| 报告/launch 的 `check_anchor` 与当前 Check 不同（同锚点换 `check_id` 有效） | `WF_REVIEW_INVALID` / `WF_CHECK_STALE` |
| 发起请求 `submitted_scope.diff.paths` 缺失或超出交付集合 | `WF_REVIEW_INVALID`，不写 launch |
| 富字段 `axes`/`sources` 给出时引用非法槽位/矛盾结论 | 仍按可选富输入校验；最小复核不要求提供 |
| 关闭处置缺 `round`/`slot`/`finding_id`/`reason`/`recheck_by` | `WF_REVIEW_INVALID`/未处置；不按证据前缀或 `check_id` 绑定核 |
| reviewer 报告的 finding 由同一报告 `recheck_by` 关闭 | 拒绝；主会话自己提出的 `main_findings` 可自复核 |
| `evidence_refs` 缺失/不可解析/无前缀 | 只作审计事实，不作关闭门禁；关闭按 disposition 字段与复核人判据 |
| 关闭处置引用旧 `accepted` 或依赖历史 `check_id` | 不关闭；`check_id` 仅随处置留痕，不作关闭前置 |
| 同一 finding 先空证据关闭、后补有效证据/amended | 按最新处置（含 amended），旧空记录不阻断；历史证据只回退它绑定的 Check |
| 关闭处置未显式绑定 round/slot/finding_id | 拒绝；身份按 `(round, slot, finding_id)` 三元组匹配 |
| `finding_review.check` 空占位 | 未填骨架拒绝；`finding_review` 本身是可选富输入，缺省由 `findings` 投影 |
| 旧轮 `unable`/`accepted` 处置 | 不参与当前关闭判定；只认最新 `resolved`/`invalid` |
| 非阻塞建议未写 `finding_review` | 不阻断复核成立，只作建议事实 |
| 修正复核漏写已有 `main_findings` | 入口按 id 并集补齐，并沿用其原核实状态；撤项只能走 dispositions |
| 追加新 finding 时旧项原本 `unable` | 不得因缺省规则变成 `verified`；沿用旧状态 |
| 用默认草稿重交复核（旧 finding 齐、核实省略） | 同样继承旧核实状态，不能默认成 verified |
| 增量登记时继承到 reviewer 核实条目 | 已知集合取任务全量；判成未知 finding 属缺陷 |
| `--main-review-draft` 生成占位 | 骨架带 protocol/task/round/adopt/verdict/axes/findings；按 next 填 verdict 或填实/删除可选占位，原样未填拒绝 |
| 关闭处置的 `check_id` 在历史里不存在 | 仅作审计事实，不阻断关闭；不按 Check 身份回退 |
| 修复是改 spec 规则/基线 | 证据用 `p:<交付面内路径>`，并重跑 Check |
| register-only --plan 关闭时 Check/批准失效 | `WF_CHECK_STALE`/`WF_APPROVAL_MISSING`；不能借失效 Check 旧 passed，也不能用 unavailable 规避 |
| Check 已 invalidated/stale 仍产 verdict | `WF_CHECK_STALE`；正式判定与发起共用 `check_validity` |
| 规划批准失效但 Check 锚点未变 | `WF_APPROVAL_MISSING`；不得用旧 Check 发起/判定 |
| blocking finding 缺 id | 输入不成立；不得跳过该条后 pass |
| 本次处置显式带历史 `check_id` | 入口覆盖为当前 Check；不能借历史 passed |
| 报告 `read-scope` 写绝对/项目外路径 | 可选事实；不进入判定门禁 |
| 发起后 PRD/批准或 Check 失效仍取材料 | `review-context` 在物化前复查批准与 Check（含 replan 清空 approval），直接阻断 |
| 报告轴全 uncovered、主会话最小复核通过 | 允许；未覆盖轴只作事实投影，不设覆盖门禁 |
| 主会话未采信任何报告（`adopt` 空/`none`） | 允许；报告轴不贡献覆盖，只作事实 |
| unavailable/register-only 遇到标准漂移 | 仍可登记，不要求先补标准判断；漂移只阻断正式判定 |
| 同一 agent 重跑 review-context 命中 in-progress 草稿 | 返回同一 materials/report_path 续写，不报已存在 |
| lint 遇 findings 非数组/round 非数字 | 逐项报错且不崩溃；不拖到导入才暴露 |
| 读取路径带 `./` 绕过排除/可读面比较 | 比较前归一仓库路径；等价路径同判 |
| 默认请求含必排敏感文件 | 默认 diff.paths 先扣必排面，不生成会被自己拒绝的请求 |
| 一份报告 done、一份仍写 | status 先提示已 done 的 review-import，其余继续写 |
| Check 失效后先重判 | 正式判定拒绝失效 Check；必须先重查 |
| 子目录 `pkg/.env` 命中触碰面 | 默认必排面 `**/.env` 等覆盖子目录同名敏感文件 |
| 单份报告两条 blocking 共用 id | 输入不成立；finding id 必须单份唯一 |
| finding `severity` 写成 `blockng` 等非法值 | 输入不成立；不得静默当非阻塞 |
| `rule.md#不存在的子句` | 输入不成立；spec 子句引用须精确存在（broken-reference 走人复核） |
| 草稿阶段（in-progress）lint | `ok=true` + notes 提示导入前改 done；import/decide 仍只认 done |
| 报告 `round` 非数字 | 导入先给逐项问题，不抛裸 ValueError |
| `.wf/spec/**` 归了本任务 | 属项目数据，进交付集合/材料/提交（框架自有资产只算非项目数据的 `.wf/**`） |
| gap acceptance 未绑定 task | 输入不成立；决定文件须含 task |
| 报告已写完未导入 | status 先提示 review-import，不报人数不合格 |
| 本轮 fail 且为误报 | status 提示本轮 plan+main-review 重判，不一律新开轮 |
| 机械修订只改验证项命令/cwd/required/consume_at | `WF_SEMANTIC_DECISION`；验证项定义变化回 Plan 重批 |
| 两个 in-progress 占位报告 | status 记 writing、arrived 不计、material_ready=false；不制造“已齐/仍缺”双口径 |
| `finding_review` 省略可唯一推断的 slot | 入口写回解析出的 slot，关闭证据索引不得漏核 |
| 计划声明 passed 但 Check 记录 failed/缺失 | `WF_REVIEW_INVALID`（通过状态以 Check 实际记录为准） |
| 报告未到齐但已有 main finding | `review-decide --register-only --main-review` 可先登记，不产生 verdict；最小 task/round/main_findings 由入口补 discovery；保留原 finding 可追加，丢 finding/只降 severity 拒绝 |
| 本轮已判 pass/unavailable 后用 `--register-only` 改写主会话复核 | `WF_REVIEW_INVALID`（要改结论开新一轮） |
| 先登记关闭、后核实状态变化 | 关闭只认 dispositions 的 `resolved`/`invalid`，不因 `evidence_refs` 缺失阻断 |
| 主会话自己核实的 blocking 未写 `main_findings` 却想判 fail | 无 reviewer/main finding 可指回，`WF_REVIEW_INVALID` |
| main blocking 缺 `assertion_ref` 或不属当前批准集合/引用本任务改过的规则 | `WF_REVIEW_INVALID`（与 reviewer finding 同核 K4c） |
| main finding 声明 `broken-reference` 但无人复核 | `WF_REVIEW_INVALID`（与 reviewer finding 同口径；只有所引规则确实改过才要求） |
| 修正复核把 main blocking 的 severity 降为 suggestion | 无 `resolved`/`invalid` 关闭处置即 `WF_REVIEW_INVALID`（不能只改 severity） |
| `main_findings` 未写 `finding_review` | 入口按 `verified` 记，不要求重复填写 |
| 自定义 `readable_scope.prd` 指向其他任务 | `WF_REVIEW_INVALID`（必须等于入口算出的本任务 PRD） |
| 请求 `export_decision` 与已核验授权不一致 | 请求字段出现即 `WF_REVIEW_INVALID` 拒绝；轮次记录只用已核验摘要 |
| 修正复核丢掉上一份复核的 main finding 且未关闭 | `WF_REVIEW_INVALID` |
| 已确认 blocking 与未覆盖轴同时存在 | 记录 fail；未覆盖轴只作事实投影，不要求缺口接受 |
| 材料收窄时主会话轴 `uncovered` + 报告 `primary` | 只记录 `coverage_conflicts` 事实提示，不阻断 pass/fail；覆盖充分性由 AI/人按实际材料判断 |
| 报告 read-scope 指向 `.wf/` 运行态或 `.git/` 私有配置 | 可选字段只作事实；不因 `read-scope` 拒绝报告，材料授权仍由请求侧范围决定 |
| 只读材料包 | `read-scope` 可写 `materials` 作事实；显式空 `readable_scope` 表示未补读 |
| 轴全未覆盖但已有经复核的 blocking | 允许记录 fail（最小复核不设覆盖门禁） |
| `review-decide` 的 `result.scope` | 必带 selected/unselected/total/narrowed，供只看 verdict 的调用方核对 |
| 同轮 pass 时主会话仍把轴判 `fail` | `WF_REVIEW_INVALID`，要求修正复核 |
| 重建已 tag 的版本 / README 版本不一致 | `BuildError`，不动发行树 |

### 5. Good/Base/Bad Cases

- Good：主会话提交 `{protocol, task, round, main_findings: []}`（或填 `verdict` 的骨架），报告无 blocking；decide pass。
- Base：主会话不采信任何报告（`adopt` 空/`none`）；未覆盖轴只作事实，仍可按最小复核判定。
- Bad：报告带 blocking，主会话未以 `resolved`/`invalid` 关闭；本轮仍 fail（未关闭）。
- Bad：launch 声明 `pkg/a.py`，`review-context` 却物化整个交付集合；修复后只物化声明子集。

### 6. Tests Required

- `scripts/tests/wf_review/test_review_coverage.py`：未关闭 blocking 仍 fail；缺主会话复核/主会话
  fail 无 finding 均为 `WF_REVIEW_INVALID`；关闭只认 `resolved`/`invalid`，不按 `accepted`/证据前缀。
- `scripts/tests/wf_review/test_review_minimal_contract.py`：最小字段与骨架填 `verdict` 通过；
  只有 protocol、无 verdict/main_findings、显式空 `finding_review.check` 拒绝；空 `adopt`/轴按未采信/未覆盖。
- `scripts/tests/wf_review/test_launch_mechanized.py`：launch 复用 `check_validity`，失效即
  `WF_CHECK_STALE`。
- `scripts/tests/wf_review/test_report_boundary.py`：context 漂移拒绝；缩小声明只物化子集；
  扩大声明拒绝；`read-scope` 命中 launch exclusions 拒绝。
- `scripts/tests/test_build_wf_release.py`：README 版本不一致、同版 tag 存在均拒绝。
- `scripts/tests/wf_review/`：Check id 换新后旧报告拒绝；launch 阶段拒绝越界/缺 paths/
  null/排除面交叠；关闭处置缺三元组/理由/复核人拒绝；已确认 blocking 直接 fail 不被缺口拦住；
  fail 后同轮修正复核可追加、pass 后不可替换；收窄事实在 launch/context 可见。
- `scripts/tests/wf_runtime/test_material_diff.py`：`check.json` 不含 `internal_review`；`status.json` 的 buckets
  只列物化路径。
- 约束分支：旧布尔 `diff` 直接拒绝；glob 读声明不得用字面匹配放宽；轴全未覆盖 +
  blocking 可 fail；判定 `result.scope.unselected` 可见；收窄时 `uncovered`+`primary` 只记 `coverage_conflicts` 事实提示；
  必排面不可被请求整体替换；控制面读取拒绝；只读材料包写 `materials`；主会话 `main_findings`
  可形成正式 fail，关闭走 `slot:"main"`，修正复核不得静默丢弃或只改 severity；blocking main
  finding 同核 assertion_ref；`finding_review` 可省（默认 verified）；进入复核草稿与 `f:` 判断引用。
- 回退注入：临时恢复旧实现时上述断言必须变红。

### 7. Wrong vs Correct

#### Wrong
```python
# 报告原始 blocking 即 fail，误报关闭后无法同轮重判
verdict = "fail" if report_blocking else "pass"
```
#### Correct
```python
# 只按本次 dispositions 并入后的未关闭 blocking 判
open_blocking = round_open_blocking(ctx, task, round_no, dispositions)
verdict = "fail" if open_blocking else "pass"
```

---

## 8. 断言、部署面与"人面路径"的四个复发点（2026-11-23 dogfood 五轮）

**Trigger**：为 `docs/workflows/wf/**` 或 `scripts/tests/wf_runtime/**` 增加/改动断言，
或声明某个资产"已投放/已生效"。

1. **断言必须能证明覆盖，而不只是"通过了"**。委托型命令（`_task_command` / `_runs_command`
   这类闭包）让 `inspect.getsource` 拿不到真实实现，`if not flags: continue` 会把 20 余个命令
   的检查静默跳过——红灯测试全绿而漂移照进发行。做法：给委托 handler 打
   `__wf_target__` / `__wf_target_map__`，用同一个 `command_introspection` 解析真实函数
   （含一层同模块助手与登记过的引导层来源），并**加覆盖下限**（`assertGreater(covered, 20)`），
   让"解不开"变成红而不是沉默。
   **反例**：`task-retrospect` 的帮助写 `--evidence` 可选、`--decision` 必填，handler 恰好相反；
   `task-retrospect --commit`、`task-knowledge --evidence`、`task-curate --kind/...` 是从未被读取的
   幽灵旗标——全部逃过"全绿"。

2. **断言要点出的事实，不锚某一版措辞**。同一件事的文案会被下一次重构改掉，锚措辞的断言随后
   变成"看起来在检查、其实早已失效"的存量红灯（`r89_tests` 找 argparse 的 `unrecognized`，
   而入口后来改成了自有文案 + `WF_USAGE_INVALID`）。做法：断言退出码 + 原因码 + 被点名的对象。
   **注意顺序**：改脚本字节会让 `full/candidate-audit.json` 里该单元的 `script_sha256` 失效，
   而重生成审计需要"已提交候选 + 重跑 candidate 模式"——不要手改审计记录来迁就断言。

3. **部署面 ≠ 文件字节**。资产类若把内容写进宿主的共享配置文件（历史 `host_hook` → `.codex/hooks.json`，该资产类已按 H1 彻底退役），
   自检只核文件 digest 会在"落点/命令串变了但脚本没变"时继续报绿，已升级项目带着失效条目运行。
   做法：部署面有独立条目时，自检同时核**条目存在与关键字段值**；升级路径要有同一判定
   （`plan_*` 只读判定 + `apply_*` 落地），并在**写入资产之前**把冲突整批拒掉；
   区分"我们的旧值"与"用户改过的值"只靠**登记的上一次值**，不靠猜。

4. **人面路径只用一个 token**。多根同名副本（`claudecode` 的 `.claude/skills` 与共享
   `.agents/skills`）下，`target_relative` 单独不能标识一份资产。给人看的/由人回填的路径
   （升级预览、`--keep/--restore`、导出清单、处置留痕）一律用**项目相对路径**；内部身份仍是
   `(root_ref, target)`。帮助文案与真实匹配口径必须同源，否则 AI 会照着帮助写一个永远匹配不上的值。

**回退注入**：以上四条各至少有一次"改回旧形态 ⇒ 断言变红"的记录，否则不算已收口。

5. **触及安全路径的改动，同批必须带对抗性用例**（2026-11-23 第八份复审的批次纪律）。
   脱敏/遮罩/摘要/身份这类"防御性"代码的失效方式是**静默漏一侧**，正向用例（"短值被遮住了"）
   永远会绿。dogfood 五→七轮连着出了两次同型回归：接遮罩时用"先截断后遮罩"（长值前缀被切掉、
   触发词消失，整段明文回显），修顺序时窗口半宽又把长值截尾（1100 字符值残留 579）。
   最低用例集：**超长值**（> 窗口/截断阈）、**前缀切断**（断言顺序是先遮后截）、**引号/跨行**
   （`"token": "…"`、多行日志）、**键名变体**（`access_token_value`）、**无关键词形态**
   （URL userinfo）、**成本上界**（对抗输入不得让后处理退化成平方；曾有 100KB → 43s）。
   判据不是"我加了一条断言"，而是"回退注入后这条断言必须变红"。

6. **草稿骨架必须交付"待确认的值"，来源字段不得冒充**（2026-11-25 第四轮独立复审）
   — 触发：新增/改动 `--draft` 骨架、人签面记录字段（`confirmed_source`/`human_inputs` 一类）。
   机器已算出的分级/TDD 若只在正式入口内部使用，`--draft` 只给 TODO，AI 就只能猜或读源码
   （`wf-continue` 要求"呈现复杂度与 TDD"，而草稿 facts 里没有这两项）；更贵的是记录里把
   "机器提议"写成 `inputs`——"没有人确认过"看起来像"人确认过"（§1.1 强度如实声明）。
   做法：草稿 facts 给提议与判定理由、骨架预填**可被改**的值；来源按
   `decision|inputs|proposed` 三值如实落账，"未获人确认"用 warning 让它可见。
   反例：`task-approve --draft` 只回 `pending_plan_questions`，正式批准
   `confirmed_source="inputs"`、`human_inputs={}`，而请求 inputs 里并没有该值。
   用例：草稿→正式往返一次（来源 `decision`）、省略 plan（来源 `proposed` 且有 warning）、
   请求 inputs 带值（来源 `inputs`）——三条都按记录断言，不锚源码字符串。

7. **回显要描述动作之后的状态，不是动作之前**（2026-11-25 复杂链路 dogfood）
   — 触发：入口在同一个响应里既执行写入（物化/发布/迁移）又回显该对象状态。
   `review-context` 首次物化材料后，`materials_check.state` 仍取写入前的 `unmaterialized`、
   `fixed=false`：reviewer 拿到的是"材料没物化"的错误事实，按它处置会重复物化或诊断错方向
   （实测：第二次调用才变成 `fixed`）。做法：判定用的状态先算（决定走哪个分支），
   **回显前用同一实现重算一次**；只用一个 `state` 取值函数，不另写一份"应该是什么"。
   用例：`review-identity-c6` 断言首次调用后 `materials_check.state == "fixed"`。

8. **改套件脚本前先确认候选审计能重生成**（2026-11-25 第四轮复审实测）
   — 触发：为迁移夹具而改 `scripts/tests/wf_runtime/full/**` 的套件或 repro 脚本字节。
   `full/candidate-audit.json` 的 `script_sha256` 与脚本字节绑定；改了脚本但还没有候选/tag
   可跑 candidate 模式时，T0 会直接红（`units_candidate_verified` 下降、审计行变
   `declared-candidate-unverified`），而**不得手改审计记录迁就断言**。
   做法：需要夹具跟改的入口行为变更与 tag/候选审计同批做；本轮不值得为它牵动审计时，
   用单元层覆盖判据，并把握手（`next`）写成收敛动作，别把"已知会被门禁拒"留成静默状态。
   反例：把 `task-approve` 的复杂分级改成硬拒，同时改 6 个套件的批准夹具——T0 立刻红，
   只能整体回退。

---

## 15. 按真实场景收敛分支：写不出场景就不加（2026-12-05）

**Scope / Trigger**：为 `docs/workflows/wf/**` 新增或改动处理逻辑（分支、错误码、记录字段、
命令参数、步骤类型、恢复路径），或在审查/收口中回答"这条逻辑有没有必要存在"。
本条约束**新增与保留理由**；删除/收敛仍按 charter T6.2 先问"破坏什么承诺"。
事实来源：[控制流可达性审计](../../../docs/workflows/wf/analysis/controlflow-unreachable-audit.md)
（2026-12-05 复核：37 个零消费者函数、2 处失去事实源的自检/异常转换、1 个无生产者的回执字段、2 处契约无入口；本轮已按该复核收敛，处置见审计 §9）。

**Contract**：

1. **场景四元组，缺一不加**：触发者（谁、哪个入口）、前置事实（哪些记录/状态/外部条件成立）、
   触发动作、预期出口（状态迁移/返回码/可执行下一步）。写不出就在任务记录里写"不实现"，
   不用"将来可能需要"占位（charter T5.3「将来可能需要不构成证据」）。
2. **必要控制例外**：charter T4 的失败与阻断输出、异常终态、中断恢复、检查有效性、复杂任务审查、
   知识回流是必要控制，不受本条删减。本条只约束**同一控制的变体形态**与**契约允许但流程不会走到的位置**。
3. **组合不是清单**：`status × phase × 标记 × 入口 × 结果码` 的笛卡尔积不构成实现理由。
   声称"理论上可能"时，必须给出让该位置成立的入口序列；给不出就归入"不实现"，
   或按设计稿 §4.2 的语义分叉档交人裁决。
4. **一分支一断言，产品路径要有消费者**：新分支至少一条锚在行为（记录字段/返回码/下游重连）上的断言；
   **只有测试可达、产品入口不消费**的实现按未交付处理（补接线或删除）——
   测试全绿不等于产品在用，测试可能一直在断言一份没人走的实现。
5. **收口三问**（对应本轮审计的三类事实）：
   ① 新增的函数/命令/码/字段有没有**产品侧**调用点？
   ② 分支守卫是否已被上游保证、或被合法位置表排除（`legal_positions`/`transitions`/`FROM_KINDS`）？
   ③ 同一条判据是否已有另一份实现（两份 = 其中一份在腐烂）？
   任一答案为"无/是"，必须在任务记录或提交说明里写明处置（接线、删除、或交人裁）。

**可机检点（收口时逐条跑，不靠回忆）**：

- 消费者：`grep -rn '<symbol>' docs/workflows/wf/payload scripts | grep -v '/tests/'`——
  零命中即 fail；只命中测试按第 4 条处理。委托型命令（`_task_command("cmd_...")`）要按字符串名一起搜。
- 事实源：分支读的字段/属性有没有写者？反例（本轮实测）：`scripts/wf_release_common.support_report` 读
  `handler.wf_delivery_round`，唯一写者 `cli._unavailable` 已零调用，于是"声明已交付却是桩"
  的自检分支永远不执行，而套件仍全绿。
- 双份判据：改动一处判定时 `grep` 同名语义实现，另一份要么删除、要么转发到同一函数（本文 §4）。
  反例（本轮实测）：`writer.blocking_receipts`（前缀匹配）与 `tasks._block_overlapping_maintenance`
  （`match_path` 逐路径）对同一输入可给不同结论，前者零产品调用、只有测试在跑。

**Good / Base / Bad**：

- Good：dogfood 出现"归档后重入导致写权残留"→ 补一条恢复分支 + 行为断言 + 真实入口序列。
- Base：新增错误码必须同时有产生点与消费点（`exits` 或裁决命令），码表与机制稿同批登记。
- Bad：为"多实例并发"预置 `run` 并发分支（charter B1 不做并行）；为"将来插件化"写没有调用点的
  helper（本轮 F1 的 37 个函数即此类存量，其中 32 个随 0.0.37 发行即已零消费者）；
  为"逻辑完整"把状态组合逐一实现。

**反例（不得这样用本条）**：以"实际不会遇到"为由删掉 `WF_*_UNRESOLVED` 出口、异常归档分支或
恢复路径——它们属 charter T4 必要控制；本条只允许收敛**没有生产者或没有消费者**的变体，
且删除前回答"破坏什么承诺"（T6.2）。

**判据边界**："测试未覆盖"不等于"不可达"。判"不可达"至少要给出守卫链与调用方清单
（本审计的五档口径：可达/条件可达/无出口/结构不可达/证据不足）；给不出就记"证据不足"，
不得用"没搜到"代替证明。

---

## 16. 并行会话收敛后的可执行契约（2026-12-05，`12-05-wf-parallel-write-convergence`）

> **状态（2026-12-11 复核）**：本节记录"撤除项目级单写者保护"当时的契约；下文签名块里的
> `cmd_writer`/`writer release`、`archive_unpersisted` 与 `bind` 均已不存在。现行对象选择见 §19，
> 维护面与写权现状见 §17、§30 与设计稿 §4.4/§5.3；归档可达性只认 `archive_persisted`。
> 本节保留为历史，不按其中签名调用。

**Scope / Trigger**：改动 `docs/workflows/wf/payload/lib/wflib/{cli,tasks,check,scope,writer,runs,session,identity_store}.py`
中**写权判定、会话绑定、Check 范围比较、归档收口、人签直达通道**任一处时，按本条核。
来源：本任务把"项目级单写者保护"整体撤除（写权只作诊断），并把人签高频路径单旗标化；
五轮外部审查各暴露一批"旧语义残留在新契约里"的缺陷，本文固定**新契约的边界与不变量**。

具体触发面：A 任何读/写 `.wf/writer.json` 的路径；B 任何 `bind`/`task-new`/`enable` 的会话解析
与对象接管路径；C Check 准备段与定稿段的范围比较、归档可达提交查证。

### 1. Signatures

```python
# cli.py —— 写权只作诊断：永不因他人持有/记录损坏而阻断业务写入
Context.writer() -> dict                        # 缺失/损坏/不可解析 → {}
Context.writer_record_facts() -> dict            # status ∈ {ok,missing,unreadable,legacy_handover,
                                                 #           inconsistent,maintenance,other_holder,idle}
Context.require_held() -> (record, holder_view)  # 永不抛；holder_view 恒可当 holder 用
cmd_writer(ctx, args)                            # 历史：该命令已移除（无 writer 写入权通道）

# tasks.py —— 归档收口（唯一实现；task-new/bind 的旧接线已退役）
archive_persisted(root, task, lower_override=None) -> {persisted: bool, reason?: str}
# archive_unpersisted 已于 2026-12-11 删除（§30）；要判"未收口"用 archive_persisted 取反
settlement_facts(root, task) -> {status, terminal, archived, persisted, pending_record,
                                 settled, abnormal, reason, record, commit}
# 2026-12-13 起的**四态唯一判定**（I08）：在途 / 终态已落且记录组入库 / 终态已落而记录组待提交
# / 记录不可核实。`runs.advance`、`cli.archive_pending_next`/`status`、`gates.evaluate_cli`
# （--task 与 --run）、`cli.cmd_ready` 全部读它；不要在消费者里再拼
# `terminal == "normal" and persisted`（那会把"正常归档待提交"当异常终止）。

# protocol.py —— 实例位置与下一步（唯一投影）
protocol.run_view(ctx, run) -> {id, terminal, paused, action_state, closing_mode,
                                all_steps_settled, cursor}
protocol.next_for_run(run_facts, task_facts, *, approved=None) -> str | None
# `status --run`（含 --short）与 `gate --run` 共用；`cli._run_next_text` 只是它的调用面

# check.py —— 验证输入声明的唯一解析（2026-12-13）
resolve_input_ref(ref, *, instance, run_inputs=None, input_types=None)
    -> {from, declared, local, path, problem}
# 绝对路径/.. /~/反斜杠/空值 → problem(WF_PATH_INVALID)；普通任务的 from=input/step/action
# → problem(WF_USAGE_INVALID)；secret_ref 永不读取。三个视图共用：
#   input_ref_problems(...)        批准期拒绝（task-approve 草稿与正式）
#   verification_input_paths(...)  Check 输入身份（锚点）
#   declared_input_problems(...)   执行/开工就绪（该验证不通过）

```

### 2. Contracts

**写权（触发面 A）**
- `writer.json` 的 `state`/`holder`/`generation` 是**已退役历史字段**，不参与任何判定；维护入口不读、不写、不迁移。
- 缺记录、JSON 损坏、代次不可读、他人持有：全部只出事实，**不阻断** `bind`/`task-new`/`task-start`/`task-check`。
- 唯一的写权动作是 `writer release`（**历史**：该命令已移除；现行没有写权动作，维护持有见设计稿 §4.4）。
- 记录写入的互斥由对象级锁（同一对象串行、不同对象并行）与项目级 `.wf-lock`（维护/跨对象排他、对象操作共享）保证，不由 writer 状态保证。

**会话绑定（触发面 B）**
- 解析次序（设计稿 §1.4，不得改写）：①宿主映射命中且 host 有附件 → 续用；②宿主映射命中但 host 无附件、边界上有在途会话 → `inflight_reuse`；③否则 `host_establish`；④无映射 → 锚点派生。
- 绑定是每会话的默认对象指针，不是写入许可；同一对象可被多个会话绑定，同一对象记录写由对象级锁串行化、不同对象可并行，维护/跨对象操作用 `.wf-lock` 排他。共享写入面另用协调 scope：`spec` 串行 spec 文件/结构文件与策展引用写入（`spec-update` 先持 `spec` 再锁定当前与关联任务，`task-approve`/`task-start`/`task-check`/`task-curate`/`baseline-apply` 同持 `spec`）；`deps` 串行改写既有任务 `prerequisites` 的依赖图写入（`dep`/`task-rework`/`task-replace`；`run advance` 只为新建步骤子任务初始化前置，不改写在途任务 `prerequisites`），`task-replace` 用一次扁平 `lock.acquire` 按字典序同时取得 `deps` 与源/S/固定及当前下游任务、所属 run 锁（git 提交经 `lock.outside` 释放整组锁，只写固定候选下游），并在 T 替换业务未落地期间协调 `dep` 增删、`task-rework`、`stop`/`archive`/`task-abandon`、S 推进守卫与人签撤回（`pending_operation` 固定意图在 S 发布前一次落盘，撤回按实例映射→下游→S 剥离→T 恢复 `prior_state` 顺序幂等回退）；普通 `task-new` 按请求键 `create:<key>` 串行，initialize/bootstrap 另取 `task-init`。
- 换对象直接带显式 `--task`/`--run`（**历史**：本句写的是 `bind --task`；该命令已退役，旧绑定只读）。
- 已归档但**未收口**（`settlement_facts().pending_record` 为 true）的任务由 `archive` 续做入口按 id 访问；
  没有 `bind`；`status --run`/`gate --run`/`ready` 必须报同一结论（续做记录组提交），不得引导
  `run advance` 或 `run terminate`（2026-12-13 P02）。

**Check 范围比较（触发面 C）**
- 定稿只比 `a/d/e/f` 四桶 + `external_changes` + `governance`；`b`（控制记录）与 `c`（开工前外来）不参与。
- 准备段放行的面外新路径（`unattributed_new_digests`）在定稿只按"检查期间新出现或摘要变化"判陈旧；仅"仍然存在"不判。
- `f` 桶必须参与：验证期间新增的"归属本任务但越出批准面"的改动同样要拦。

**归档收口（触发面 C）**
- `archive_persisted` 的下界来源接受 `task.archive` 与 `task.abandon` 两种动作的 `head_before`；
  提交比对用**任务自身**的 `terminal`（`normal` 或 `abnormal`），不得硬编码 `normal`。
- 归档先写终态、后做记录组提交；提交失败时记录"看起来已结束"，只有 Git 可达性查证能证明它没落库。
- 记录段首次检出的 changed/extra 写入 `record_violation`（含 `record` 与 extra 路径的父树
  `baseline`）并提交为 `wf: record violation` 事实提交；提交消息/前置 hook 拒绝时保留本地事实
  并报告 `record_violation_persisted=false` 与恢复出口，不绕过项目规则。`status`/`ready` 直接
  消费该事实，不逐个回查归档历史。历史整合（squash/merge/rebase/autosquash）或缺少持久事实的
  提交内容偏离只报 `insufficient`，不制造越权结论；当前 HEAD 主记录缺 `archive_record_task_digest`
  （覆盖除自身、`record_violation`、`revision`/`updated_at` 外的全部字段）、摘要无效或不符按
  `violation` 报告并阻止正常完成，核对独立于来源分级。已持久化违规按 `baseline` 与恢复提交判定：
  恢复之后另一任务的合法提交不复活旧违规；原提交不可达但记录仍在 HEAD 时以新增记录文件的提交
  为锚点，只有原提交被回退且记录不在 HEAD 才视为已处置；普通归档与放弃共用同一关闭逻辑：任务重入确认处置后提交
  `wf: clear record violation` 清除提交关闭事实，使正常 squash 后处置结论仍成立；清除提交
  自身出现 `changed/extra` 或索引同步失败时保留事实并按违规阻断，清除提交的违规持久化为
  `record_violation`，不报告清除成功；清除提交已落地但真实索引同步失败时，普通归档与放弃
  都按清除后的最新结算结果返回 `WF_PERSISTENCE_FAILED`/未完成，保留提交身份、受影响路径与
  恢复出口，解锁后重入修复索引；清除提交被项目规则/前置 hook 拒绝时，HEAD 仍带已处置
  `record_violation` 的记录为 `clearance_pending`，普通归档、放弃与父实例都不报告完成，
  `status`/`ready` 指出待关闭原因与原操作重入命令，修正项目提交条件后重入只关闭一次；父实例
  在子任务清除待办完成前不提交父结案记录组，避免结案快照冻结旧子记录字节。
  普通归档与放弃续做都先核固定记录组内容与主记录摘要，
  工作树被改写即 `WF_RECORD_INVALID`；接受新内容由人 `record_reconfirm` 重新确认并重绑摘要。

**开工验证（触发面 C）**
- 锁外执行的结果带 `definition_digest = plain_digest(声明项原样)`；锁内按同一取法比对，不一致即重跑。
- 不得用"重新拼装 invocation 字段"的摘要：`cwd` 归一差异会把同一条命令误判成变过。

### 3. Validation & Error Matrix

| 条件 | 期望 |
|---|---|
| `writer.json` 缺失 / JSON 损坏 | `writer()` 返回 `{}`、`facts.status ∈ {missing,unreadable}`；业务写入照常 |
| 他人持有写权 | `require_held` 返回合成 holder；不抛 `WF_WRITER_BUSY` |
| `bind` 目标在途且无 `--takeover` | `WF_OK`（绑定只是指针；旧绑定留档） |
| 归档记录已写终态但未进 Git | `task-new` → `WF_ACTION_PENDING`；`bind` 仍允许（续做入口不能消失） |
| 放弃（abnormal）已提交 | 判为已持久化；`task-new` 正常放行 |
| 检查期间出现面外新路径 | 只出事实 `unattributed_new_during_check`，不判 `WF_CHECK_STALE` |
| 检查期间新增 `f` 桶路径 | `WF_CHECK_STALE` |
| 其他任务记录变化 | 不参与比较，不判陈旧 |
| 开工验证定义已变 | 锁内重跑，不复用旧退出码 |

### 4. Good / Base / Bad Cases

- **Good**：B 会话在自己的任务里新增记录、改无关文档，A 的 Check 定稿不受影响（`b`/`c` 不参与比较），A 的交付指纹仍被严格核对。
- **Base**：A 归档后提交被 hook 拒绝；`task-new` 报 `WF_ACTION_PENDING` 并指向重入 `archive`，绑定保留。
- **Bad**：把 `writer.json` 缺失当成"没有写者所以不能写"；把 `archive_persisted` 的终态硬编码 `normal`；用"重拼 invocation"的摘要比对开工验证。

### 5. Tests Required

| 断言点 | 用例 |
|---|---|
| 损坏 writer 不阻断 | `wf_runtime/test_review_convergence_fixes.py` |
| 同对象多绑定/换指针不阻断 | `wf_runtime/test_binding_pointer.py` |
| 提交回读固定本次 SHA | `wf_runtime/test_commit_identity.py` |
| 多条 commit 条目的 seen 并集 | `wf_runtime/test_archive_draft_preexisting.py` |
| `bind` 不提前归档旧绑定 / 不因代次不可读抛错 | `wf_runtime/test_w3_session_identity.py`、`wf_runtime/test_review5_mechanisms.py` |
| 归档未收口仍可绑定、放弃后可换对象 | `wf_runtime/test_terminal_release.py`、`wf_runtime/test_review_convergence_fixes.py` |
| Check 定稿只比 `a/d/e/f` | `wf_runtime/test_scope_d_bucket.py`、`wf_runtime/test_review_convergence_fixes.py` |
| 直达通道的观察绑定 | `wf_runtime/test_direct_channels.py` |
| 验收累积 + `--finalize` 续用 | `wf_runtime/test_direct_channels.py`、`wf_runtime/test_acceptance_identity.py` |
| 开工验证定义摘要 | `wf_runtime/test_review5_mechanisms.py`、`wf_runtime/test_start_verification_action.py` |

### 6. Wrong vs Correct

#### Wrong
```python
# 只认正常归档
if committed.get("terminal") != "normal":
    continue

# 重拼摘要比对开工验证
digest = plain_digest({"argv": argv, "cwd": workdir})
```

#### Correct
```python
# 只出事实，不阻断
_record, view = ctx.require_held()      # 永不抛
facts["writer_record"] = view

# 接受任务自身的终态
expected = task.get("terminal") or "normal"
if committed.get("terminal") != expected:
    continue

# 用声明项原样取摘要（两侧同源）
digest = plain_digest(verification)
```

**判据边界**：本条不授权删减 charter T4 的必要控制（失败/阻断输出、异常终态、中断恢复、检查有效性、
复杂任务审查、知识回流）。撤除的只是"项目级单写者"这一层：单人、多会话各干各的前提下，
它保护的不是真实场景，代价却是每个入口都要为别人的诊断记录让路。

---

## 17. 会话写权退役后的可执行契约（2026-12-05，`12-05-wf-controlflow-convergence-2`）

> **状态（2026-12-11 复核）**：本节描述"会话写权刚退役"的中间态；`cmd_writer`/`writer release`、
> `bind`、`archive_unpersisted` 现均已不存在。现行只读对象与归属见 §19/§30、设计稿 §4.2/§5.3；
> 下文第 1、2、3 节的判定（`tasks.write_scope` 单一门禁、`action_holder` 动作来源访问器、侧车意图）
> 仍有效，"唯一的写权动作是 writer release"与 `bind` 相关条目按历史读取。

**Scope / Trigger**：改动 `docs/workflows/wf/payload/lib/wflib/{writer,cli,tasks,runs,session}.py`
的写权/意图载体/门禁接线，或改 `payload/bin/`、`payload/install.py`、`scripts/wf-dev-deploy.py`
的维护协调。来源：本任务把**会话**写权整体退役，并把 1.4 的半截状态收口；执行中连撞四次
"只搜了 `wflib/` 就判定零消费者"的同类错误。

### 1. 两条不同的东西，别一起删

| | 会话写权（**已退役**） | 维护互斥（**保留**） |
|---|---|---|
| 载体 | `writer.json` 的 `holder`/`generation`/`handover`/`action`/`write_mark` | `writer.json` 的 `state`/`checkpoint` |
| 谁用 | 曾是 `task-new`/`run create`/`bind`/`release` | `install.py`、`scripts/wf-dev-deploy.py`、`repair.py` |
| 判据 | 会话绑定 + 批准范围 + 记录形制 | 并发维护不能同时改同一项目 |
| 现状 | 删除；意图改走**会话侧车** | 保留 |

`writer.maintenance_acquire/bump/release` 属维护面，**不是**会话残留——删了安装/部署会当场断。

### 2. 单一门禁位置

- 实例归属/冻结的唯一门禁是 **`tasks.write_scope`**（平台可用、任务存在、实例归属、结案冻结、
  暂停冻结、终态、游标聚焦；实例标识只作事实，不再是门禁）。有正反例断言
  （`scripts/tests/wf_runtime/test_write_scope_gates.py`，逐项注入验证）。
- `tasks.action_holder` 是**纯诊断动作来源访问器**（返回 holder 视图供 action owner 记录），不做门禁。
- 门禁放在**命令入口**（`cmd_*` / `cli._review_command`），不放域函数：域函数（`review.decide`
  之类）只算判定，直接调用它的场景不该被要求完整会话事实。`task-check` 早就是这个层次。

### 3. 会话本地意图只走侧车

`session.load_pending_action / save_pending_action / clear_pending_action`（`.wf/.runtime/sessions/<key>.json`）。
共享记录不承载任何会话意图——否则必然长出"避让他人"的双路径，而双路径里总有一条漏守卫
（本任务实测：`run create` 收尾无条件覆盖他人 `action`，`task-new` 却用 `_skip_writer_write` 规避）。

### 4. 框架缺陷处置（不是独立状态）

业务任务不得改框架资产；框架把任务卡死时用 `task-pause` 保存进度，并在 judgments/任务记录
登记阻塞证据（指名框架对象 + 症状）与去向；修复发版后 `task-resume`，放弃走 `task-abandon`。
旧 `isolated` 字段不读取、不迁移、不投影，也不阻断阅读/暂停/放弃；没有独立隔离状态机。

### 5. 删"死码"前必须全域 grep（本任务连犯四次的错）

```bash
# 只看 wflib/ 会漏掉这些真实消费者：
grep -rn "<symbol>" docs/workflows/wf/payload scripts --include=*.py
```
实测漏判：`writer.maintenance_acquire`（`scripts/wf-dev-deploy.py`）、
`WF_PREVIEW_STALE`（27 处，`repair.py`）、`WF_RELEASE_CONFLICT`（13 处，安装器）。
判"零消费者"必须给出**全域** grep 结果，不能只看被改的那个包。

### 6. 删机制时同步重写它的测试契约

退役一个机制，测试里会有一片断言在描述它的旧语义（本任务：12 项 release 语义测试 +
generation 租约类 + `f1_init.py` 的 `facts.generation`）。顺序是：
**先迁代码 → 再跑全量看真实失败面 → 逐条判定"退役/改写/保留"**，不要边删边猜。
每删一个测试文件/类，在任务记录写明它断言的是哪个已退役机制。

---

## 18. 归档/实例归属的四轮收口契约（2026-12-06，`12-06-wf-fact-binding-pruning`）

**Scope / Trigger**：改 `runs.py::iter_runs/_run_id_or_binding/_resume_run_create`、
`tasks.py::_archive_draft/cmd_archive/preexisting_unchanged_paths`，或改归档草稿/重试的提交面。

### 1. 签名与返回形状

```python
# runs.py
def iter_runs(root) -> list[tuple[dict | None, str]]:
    """(record, path)；单条记录损坏返回 (None, path)，不抛全局错误。"""

def _run_creation_matches(action, definition_digest, inputs_digest) -> bool:
    """pending run.create 是否属于本次请求：定义 digest 与输入 digest 都相等。"""
```

`iter_runs()` 的调用方必须按 `for record, path in ...` 解包；`record is None` 时跳过该条，
不得把 `path` 当 record。`_task_run_id` 从 `record["id"]` 或 `path` 反推 run id。

### 2. 契约

- `run create` 判重：定义 digest + 输入 digest 都相同才算同一意图；不同定义/输入清掉旧侧车意图后新建。
- `run create` 中断：同一意图走 `_resume_run_create`，不生成新 id 撞已写快照。
- 归档 `status=archived` 且记录组未持久化：重试只提交归档记录组；**不再**提交业务路径。
- 归档草稿 finish 条目必须带 `task` 字段；`cmd_archive` 先核 `decision.task == task_id`，
  再核 subject 覆盖 task id。
- `preexisting_in_scope` 两档：
  - 内容已变（含本任务修复）→ 默认写入 `commits`；
  - 内容未变 → 只作 `preexisting_suggested_entry`，显式 `--include-preexisting`/加入 commits 才提交。
- 快照缺 `preexisting_digests` 时不能证明内容未变：不进入 `preexisting_suggested_entry`，仍按 fail-closed 归类；不把本任务修复误算预存。

### 3. 校验与错误矩阵

| 条件 | 结果 |
|---|---|
| 单条实例记录 JSON 损坏 | `iter_runs` 返回 `(None, path)`；普通任务归属反查跳过，不阻断 |
| 显式 `--task` 且记录完好、无关实例损坏 | `WF_OK`（只受当前对象影响） |
| pending `run.create` 同定义+同输入 | `_resume_run_create` 续做 |
| pending `run.create` 不同定义/输入 | 清侧车，新建实例 |
| 绑定在途实例 + 同定义/输入 | `WF_BINDING_MISMATCH`（重复创建） |
| 绑定在途实例 + 不同定义/输入 | 允许创建，指针移到新实例 |
| 归档记录重试 | 只提交记录组；业务路径不重放 |
| finish 决定 `task` 字段是别的任务 | `WF_SEMANTIC_DECISION` |
| preexisting 内容已变 | 默认进 commits；人的原改动一并提交并说明 |

### 4. Good / Base / Bad

- Good：A 的草稿传 B → `decision.task=A` 拒绝；B 自己的草稿通过。
- Base：同一任务重试归档，记录组提交成功；工作区后续改动保持未提交。
- Bad：只比 `inputs` 判重，两个不同工作流空输入被当重复；或记录重试把后续改动用旧授权提交。

### 5. 必测断言

- `test_rework_bind_scope.py`：`iter_runs` mock 使用真实 `(record, path)`；受控返工仍被拒。
- `test_archive_draft_preexisting.py`：finish 条目含 `task`；preexisting 默认/显式两档。
- `run-create-once` repro：同输入重入不建第二个实例；不同输入可建。
- `instance-task-phases` repro：已绑定实例会话可复用准备授权。
- `run-terminate`/`run-create-once`：坏实例记录不阻断普通任务。

### 6. Wrong vs Correct

#### Wrong
```python
for _rid, run in runs_mod.iter_runs(root):   # 反向解包：_rid 是 record，run 是 path
    if not isinstance(run, dict):
        continue                              # 永远跳过 → 归属漏拦
```

#### Correct
```python
for run, path in runs_mod.iter_runs(root):
    if not isinstance(run, dict):
        continue
    run_id = str(run.get("id") or os.path.basename(path)[:-5])
```

## 19. S1 显式对象契约（2026-12-07，`12-07-wf-explicit-object`）

**Trigger**：修改 wf 的对象选择、会话身份、`enable`/`bind`、默认 `--task` 或相关 skill/help。

**Contract**：

- 写命令必须显式 `--task <id>`（实例用 `--run <id>`）；`dispatch` 的 `EXPLICIT_TASK_COMMANDS` 缺 `--task` 直接 `WF_USAGE_INVALID`。`_can_default_task` 恒为 `False`，绑定不再补默认。
- `task-new` 不需要 `enable`：stateless `project` 会话；返回新 id。`status` 无 `--task` 时输出 `facts.active_tasks`，`next` 指向“带 --task / task-new”，不指向 enable。
- `Context.session()` 的顺序是 **stateless（有 --task/--run 或 task-new）→ 显式信封 → 自动身份**；显式对象优先，旧 activation 不再阻断。
- `require_activation` 对 `source=="stateless"` 返回合成 activation；旧 `enable`/信封只影响旧会话。
- `session.load_binding` 对 `task:<id>`/`run:<id>` 返回合成指针；真实绑定文件仍优先。合成指针不参与写入许可。
- `bind` 只写非权威提示；旧 `session-bindings`/attachments/anchors 只读。
- `tasks._load_or_fail` 在 `task_id` 为空时给 `WF_USAGE_INVALID`，不再落到 `WF_TARGET_COLLISION`；`stop_work` 无显式 task 且无旧 key 时同样给用法错误。
- `check_platforms` 对 `source in ("auto","stateless")` 放行；stateless 不是人批准证明。

**必测断言**：

- `scripts/tests/wf_runtime/test_explicit_object.py`：stateless key/binding、task-new project、显式 task 必填、默认不注入。
- `test_task_default.py`：绑定存在也不注入；显式 task 原样传入。
- `test_inflight_reuse_guard.py`：写命令一律显式 task；只读命令不被误拦。
- 端到端 smoke：无 enable `task-new` → WF_OK；`task-pause --task` → WF_OK；缺 `--task` → `WF_USAGE_INVALID`；`status` 列 active_tasks。

**边界**：S1b 删除身份机器时，行为契约不变；旧记录读取路径保留。S1a 期间 `run`/`definition` 仍走旧身份，不得据此宣称全部命令无 enable。

### 19.1 S1 显式对象的只读入口（2026-12-07 收口补充）

- `status --task <id>`、`gate --task|--run` 是显式对象的只读入口；无对象时 `status` 列 `active_tasks`，`gate` 报 `bound:false`，均不是错误。
- `spec --file` 是纯读取，不要求会话身份；只有存在 `--task`/会话 key 时才写读取回执。读取回执缺失不得由“无 key”伪装成“已读”。
- `bind` 的 `runtime` 侧车按 `run:<id>`/`task:<id>` 记录（stateless）；绑定刷新与首次绑定必须返回同一 `inherited_wip` 事实。

### 19.2 S1b 身份机器删除（2026-12-07）

- 唯一对象来源是命令行 `--task/--run`；`session-bindings` 只读为历史，`bind` 只写 `.wf/.runtime/last-object.json`（`authoritative:false`）。
- `enable` 是 doctor：只读 Trellis/平台事实，不写 activation/附件/路由；平台未在册不再是写前置。
- `identity_store.py`、anchors/attachments/host-map、`inflight_reuse` 写入歧义、`WF_HOST_ENVELOPE` 身份注入已删除；`.wf-lock` 的进程根三值（Probe/state_of_root）保留，仅用于锁死判定。
- 审查 claim 仍按 `(task,round,agent)` 落在材料目录，不按 session key。

## 20. S3/S4 契约（2026-12-07，`12-07-wf-reduction-contract`）

**Trigger**：修改 `task-check` 的双轴输入、`authorize` 记录形态、`identity_path` 配置键、审查报告协议，或设计稿/机制稿/实现稿的审查/对象语义。

**Contract**：

- **双轴 notes 可选（设计稿 §6.5）**：普通/复杂任务都不阻断。写了 notes 就按当前轴/依据规则校验（`pass` 需 basis；显式轴结论合法）；轻量任务可内联 `--self-review "<一句>"` 合成两轴 `pass`+basis，记 `internal_review.mode="inline"`；都不给记 `{"mode":"not_required","complexity":<分级>}`，`validate_check_result` 与 Check 结果均接受。
  `--review-notes` 与 `--self-review` 互斥；`--prepare` 两者都不消费（定稿时给）。复杂任务推荐验证先行两段式（`--prepare` 取证 → 实施者自审写 notes → `--finalize --review-notes`），单段自审先行同样合法；验证结果是证据不是自审结论，`standard`/`requirement` 结论与 `basis` 由实施者填写，机制、验证退出码与外部报告不自动填充/推导（设计稿 §6.5「实施/修正主体原则」）。
- **授权最小记录**：`authorize record` 成功后向 `task.json` 追加 `authorizations[]`；条目字段严格 `action/paths/content_digest/quote/at/by`，值取**脱敏副本**（`authorize.minimal_entry()`），不取人的原始决定。授权原件 `authorization-<action>.json` 仍是审计凭证；`authorize show` 的 facts 增 `entries`。
- **`identity_path` 已删除**：`protocol/thresholds.json`、`config.DEFAULTS`、`value_of`、`Context.identity_path` 均无该键；旧配置含它时按未知键忽略，不报错。
- **最小审查报告（当前唯一协议）**：报告首行 `<!-- wf-review-agent:v1 status=in-progress|done -->`，次行 `<!-- wf-review-report:v1 -->`，随后 JSON 块 `protocol=wf-review-min-v1`，字段至少含 `task-id`/`round`/`check-anchor`/`read-scope`/`verdict`/`findings`（`read-scope` 仓库相对、不得与本轮 launch 排除面交叠；`axes` 可选，未声明轴=未覆盖）。旧五轴骨架与 `wf-review-v1` 已退役并明确拒绝；报告里的 `excluded-scope`/`scope-exceptions`/`material-gaps`/`materials` 出现即 `WF_REVIEW_INVALID` 拒绝；报告文件名 `review-<agent>.md` 即身份，不声明份数/槽位；人数、是否换 CLI、署名与实施 CLI 相同只进 `facts.advisory`，不阻断判定。`review-import` 按当前最小协议核对结构、锚点、覆盖与 blocking，不再有 `materials.identity`/五态身份或 `--minimal`/`--full` 兼容旗标。
- **文档同步**：定义名 `显式对象选择`/`最近对象提示`/`对象定位缓存`/`对象内定位` 与索引表、机制稿二值场景映射、§0.1 输入摘要必须同批更新；`validate-wf-design.py` 全绿。

**必测断言**：

- `scripts/tests/wf_runtime/test_check_light_review.py`：light 无 notes 不阻断、内联记录、复杂仍拒、未知复杂度严格、互斥、finish 门禁口径。
- `scripts/tests/wf_review/test_authorization.py::MinimalTaskRecordEntryTest`：六字段、敏感字段不泄漏。
- `scripts/tests/wf_protocol/test_invariants.py`：阈值表/设计文档机器事实与 protocol 一致（`identity_path` 已删）。
- 文档闸门：`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh`。

**边界**：`materials_identity`/材料 manifest/五态子系统已于 2026-12-12 整体退役，锚点是唯一新鲜度门禁；`--register-only` 仍保留，只用于登记复核处置、不产生结论，不是旧报告兼容路径。`verify resolve` 仍是独立命令，未并入 replan/approve。

## 21. 对象/审查/未核实项的最终契约（2026-12-07 第二轮复核）

**Trigger**：修改 `session()` 的对象解析、`definition`/`run create`、审查报告协议、`resolutions` 或材料身份路径。

**Contract**：

- **对象解析**：对象只由显式 `--task`/`--run` 或创建入口的项目键给出；`--envelope`/stdin 只承载 `inputs`，不承载对象/身份。其余无对象命令返回 None，读命令（`status` 等）据此列活动任务而不报身份错误。`review-context` 的报告署名由 `--as`/报告文件名给出，不回退旧信封身份。
- **`definition`/`run create`**：以项目键/创建摘要运行，不需要信封/enable/绑定；不写 `.wf/session-bindings/**`，没有共享绑定提示。
- **审查协议**：当前唯一协议 = 最小报告 `wf-review-min-v1`（`task-id`/`round`/`check-anchor`/`read-scope`/`verdict`/`findings`，`axes` 可选）；旧协议 `wf-review-v1`/旧五轴报告明确拒绝，不再只读兼容。材料是纯派生数据，不声明 `materials.identity`、不登记五态身份，锚点是唯一新鲜度门禁。
- **人数与独立性**：默认不声明份数/槽位，报告文件名 `review-<agent>.md` 即身份；来几份按几份判定，单 reviewer 不阻断。人数、是否换 CLI、署名与实施 CLI 相同等全部只进 `facts.advisory`，不是完成前门禁；复杂任务仍要求实际审查 pass 或人签豁免（设计稿 §6.5）。
- **未核实项处置**：`projection.apply_resolutions(task, entries)` 是唯一实现；`verify resolve` 与 `task-replan`/`task-approve` 决定的 `resolutions[]` 共用。每条必须 `by=human:<来源>` + `quote`；`narrow` 四项缺一即拒，`failed` 项不能收窄。机械修订决定不接受 `resolutions`。
- **不得用 `if False` 禁用既有守卫**：需要按协议或对象状态区分时加显式条件，并在文档写明；禁用等于静默放宽门禁。

**必测断言**：

- `test_review_minimal.py::test_minimal_report_is_not_required_to_declare_materials`。
- `test_verify_resolve.py::ApplyResolutionsTest`（人签缺失、合法落档、failed 拒、非数组拒）。
- `test_explicit_object.py`（stateless 对象键）。
- 全量 runner 的 `definition-static-check`、`run-create-once`、`prepare-authorization`。

**边界**：`materials_identity`/材料 manifest/五态子系统已于 2026-12-12 整体退役，锚点是唯一新鲜度门禁；`--register-only` 仍保留，只用于登记复核处置、不产生结论，不是旧报告兼容路径。

## 22. 交接与状态 next（2026-12-07）

**Trigger**：修改 `status` 的 `next` 路由、`_run_next_text`、`protocol.next_for_run` 或 `protocol.run_view`。

**Contract**：

- 旧 `.wf/writer.json` 中的 `recovering` / `handover` 残留由运行时与独立 repair 忽略，不读、不写、不迁移，不进入 `status` 的 facts 或 `next`。接续按显式对象与当前记录处理，完整视图和 `--short` 口径相同。
- 实例下一步由 `protocol.next_for_run` 统一计算，`status --run` 与 `gate --run` 共用。
- 回归：`test_bootstrap_gate_and_status_next.py::RetiredHandoverTest` 核对项目总览、显式任务的完整和短视图，以及独立 repair 的预览与应用。

## 23. 维护标记与锁生命周期（S5，2026-12-07）

> 本节的旧 writer 处理、维护标记形制及活跃性探测属于历史设计。现行契约见设计稿 §4.4 与机制稿 §4.2。

**Trigger**：修改 `install.py`/`repair.py`/`uninstall.py` 的维护持有、`.wf/writer.json` 维护字段、`.wf/.runtime/maintenance.json` 或 `.wf-lock` 生命周期。

**Contract**：

- **唯一持有事实**：`.wf/.runtime/maintenance.json`，字段 `{schema_version, operation, kind, preview_digest, head_before, scope, started_at, pid, boot_id, status}`。不再写 `generation/holder/checkpoint`。
- **获取**：锁内 `maintenance_acquire()`。任何已存在的维护标记都按“上一次维护未完成”处理：同 kind 的命令重跑可显式续做（`allow_interrupted=True`），沿用原 operation；其他维护入口返回 `WF_WRITER_BUSY` + `facts.maintenance_pending=true`。不再探测 PID/boot_id；普通任务写不被全局阻断，清理走 repair 或重跑原命令。
- **释放**：先追加 `.wf/install/maintenance.jsonl` 回执，再删除标记；删除失败保留 `status=aborting` 事实。
- **旧 writer**：`state/generation/holder/checkpoint/maintenance_results` 不读、不写、不迁移；旧文件原样保留。
- **回执读取**：只读 `.wf/install/maintenance.jsonl`；旧 `maintenance_results` 不读。
- **锁生命周期**：`.wf-lock` 正常维护只创建不删除，默认卸载保留同一 inode 与 `/.wf-lock` 忽略行（`lock_removed=false`）；对象级锁文件位于 `.wf/.runtime/locks/`，是运行态派生、随 `.wf/.runtime/` 忽略，不随正常维护删除，purge 在排他维护锁内随 `.wf/` 删除；损坏项目锁按 facts 核对，不自动覆盖/删除。
- **三入口源块一致**：维护标记算法在 install/repair/uninstall 各复制一份，必须逐字一致；`test_maintenance_marker.py` 比对 `# --- 维护标记` 到 `# --- 维护标记结束 ---` 的源块。

**必测断言**：

- `test_maintenance_marker.py`：源块一致、取得/释放、活动忙、中断 pending 不清、显式续做、非法标记拒。
- `test_w3_hooks_sync.py`：首装回执读 journal（不再读 writer）。
- `test_review5_mechanisms.py`：旧 writer 存在时首装重入成功，旧文件原样保留。
- `test_release_maintenance.py`：真实入口恢复链。
- 全量 runner：`install/repair/uninstall` 相关 repro 与 85 例。

**Wrong vs Correct**：

- Wrong：PID 消失就直接删标记/当空闲。Correct：保留标记并报 `maintenance_pending`，由人续做或终止。
- Wrong：维护成功继续递增 `generation`/写 `checkpoint`。Correct：只写 journal 回执，不读不写旧字段。
- Wrong：uninstall 无条件删 `.wf-lock`。Correct：默认卸载保留同一 inode 与忽略行并报告人手清理步骤；损坏锁按 facts 核对，不自动覆盖/删除。

## 24. 创建入口身份与收工摘要（2026-12-07，`12-07-wf-controlflow-convergence`）

**Trigger**：修改 `task-new`/`run create`/`definition prepare` 的对象身份、创建步骤、绑定写入，或 `archive --draft` 的人签呈现面。

**Contract**：

- `task-new` 的请求身份 = `H("wf-task-create-v1", {kind,title,template,request_id})`；幂等扫描活动任务的 `task.creation.request_digest`，命中即返回已有任务（`facts.resumed=true`）并清掉残留 `pending_action`。`--request-id` 显式区分同标题的第二个任务；普通创建按请求键 `create:<key>` 串行，initialize/bootstrap 另取 `task-init`，不把全部普通创建串行化。
- `run create` 的意图键 = `run-create:<creation_digest>`；重复判据扫 `iter_runs` 的 `creation_decision.creation_digest`（在途 → `WF_TARGET_COLLISION`）。不再读 `project` 侧车的 `pending_action`，也不再写 `.wf/session-bindings/project.json`。
- `definition prepare` 的键 = `definition:<workflow_id>`；`_preparation_problems` 不再按 `session_key` 拒绝（人签授权、范围摘要、定义覆盖与校验通过仍是硬条件）。
- 创建步骤只剩 `create_dir`/`write_record`（`task-new`）与 `write_snapshot`/`write_run`（`run create`）；`bind` 已删除（2026-12-10），对象由显式 `--task/--run` 给出。
- 创建回显的 `facts.binding` 是合成提示（`authoritative:false`/`synthetic:true`），`facts.instance_id` 仅审计、不持久化。
- spec 读取侧车已移除（2026-12-10）：`spec --file/--files/--files-from` 只读正文，不写回执；Check 只核策展、spec 哈希与已策展元数据可解析。
- `archive --draft` 增 `facts.summary`（从同一 facts 渲染）；`wf-finish` 只原样呈现，不再手工列 15 项。
- `review-launch` 缺 `--implementation-cli` 时复用同任务上一轮值（`facts.implementation_cli_source=declared|reused`）。

**必测断言**：

- `test_controlflow_convergence.py`：`CREATION_STEPS`/`RUN_STEPS` 无 `bind`、`_new_binding` 已删、`creation` 在 `TASK_OWNED_FIELDS`、按 key 隔离的 pending 意图、无 key 不写 spec 侧车、`archive_draft_summary` 关键行、implementation_cli 复用。
- `test_review_convergence_fixes.py`：`task-new` 不再因另一个对象归档未持久化而阻断（源码契约断言改为请求身份存在）。
- `test_explicit_object.py` / `test_binding_pointer.py` / `test_run_create.py` / `test_archive_from_draft.py` 保持通过。
- 端到端：`f1_ordinary`、`p5_v1`、`r7r15_tests` 全流程 GATE-OK。

**Wrong vs Correct**：

- Wrong：`task-new`/`run create` 用固定 `project` 键读/写 `pending_action` 与绑定。Correct：按请求身份/`creation_digest` 隔离，创建后不写共享绑定。
- Wrong：`spec --file` 无 `--task` 时静默写 `None.json`，Check 读不到回执。Correct：`receipt=not_recorded` + 带 `--task` 的出口。
- Wrong：`wf-finish` 手工从 JSON 抄 15 项事实。Correct：`archive --draft` 的 `facts.summary` 原样呈现。
- Wrong：删除 `writer.maintenance_acquire` 等维护辅助（`scripts/wf-dev-deploy.py` 仍消费）。Correct：只删确认零调用、且无测试/工具消费者的函数。


## 25. 文档真相对齐与退役清退（2026-12-10，`12-10-wf-controlflow-truth-cleanup`）

**Trigger**：修改 `payload/workflows/*.md`、`skills/*/SKILL.md`、`cli.py::COMMAND_HELP/COMMAND_FLAGS`、`states.json` 的默认值/锁说明/审查口径，或退役 `bind`/activation/spec 读取侧车/debug 倍数裁定。

**Contract**：

- **构建期文档一致性**：`python3 scripts/validate-wf-docs.py` 必须绿。它核对文档命令名在 `COMMAND_HELP`/命令表内、每个 `[required]` 步骤有 `enforcement:` 行、`states.json` 不引用退役身份码、工作流/技能/协议与模板文本/帮助不把退役概念（`writer.json`、`session-bindings`、旧份数默认等）当现行行为、已知漂移（`task-abandon` 锁内提交、默认要两份、报告未到齐不得判定、spec 必须读全等）不回流；`COMMAND_HELP` 不得教 `facts.receipt`/读取留痕/`debug-ruling`/`last-object` 等退役键。投放面（workflow/skill/协议与模板文本/COMMAND_HELP）的历史墓碑叙述与退役专属标识由严格机检报错，不按行豁免“退役/不读/不再/历史”；作者侧设计稿历史否定句与 `.py` 注释可豁免，作者侧历史只留在 `docs/workflows/wf/analysis/` 与既有作者侧材料。并行/显式对象五处副本（`session-flow`、`wf-continue`、`wf-start`、`wf-finish`、`quick-reference`）另由 `_check_parallel_copies` 正向机检同一组关键断言与非 owner 指向 `wf-continue`「工作习惯」的指针（完整论述只在 `wf-continue`）。
- **`bind` 已删除**：CLI/help/流程/skill 不再有 `bind`；`status/ready` 不回显 `last_object`；投放面不写 `session-bindings` 文件名或残留不读类墓碑句，只写显式对象当前规则。`task-new`/`run create`/`definition prepare` 的创建身份不变。
- **`enable` 纯 doctor**：不写/不返回 `activation`；`_needs_activation` 与 `ACTIVATION_EXEMPT` 已删。写命令只要求显式对象。
- **spec 读取侧车已移除**：不写 `.wf/.runtime/spec-reads/`；`spec --file` 纯读；`task.spec-loaded` 只核策展命中、已策展内容与锚点一致、已策展元数据可解析。结构化规则（`check`/active `clauses`）按实质摘要比较，排版/正文标题变化不阻断；未策展的具体命中是事实，Check 按实际交付路径自动登记策展；显式 `--none` 与命中冲突仍阻断。**非法 glob 按条失效**：`spec.match` 的 `kind=path` 只进 `path_warnings`，合法路径继续参与匹配；`spec --matched` 不因路径坏条目阻断，Check 不把它当门禁。**元数据坏**才区分：`matches=true` 或已策展 → 阻断；无关 → 只进 `unparsed` warning。显式 `--none` 与后来命中冲突也阻断（不是 warning）。`WF_SPEC_INCOMPLETE` 的默认出口必须给可执行修复：修 frontmatter、`task-curate` 刷新或 Finish 人判，不再写“分批读取全文”。
- **debug 倍数/裁定已退役**：`debug_pending` 只回显 `{verification_id, failures}`；不解析 `debug-ruling`、不计算倍数/覆盖、不自动触发复盘。复盘触发只保留返工/审查 fail；调试判断归 `wf-diagnosing-bugs`。
- **机械化可用性**：PRD 机读块支持 3+ 反引号（模板用 4）；报告状态行窗口 4096；`--task` 接受精确任务目录 basename；`gate` 缺省 `before_archive`；路径规则为“任务上下文的裸文件名先草稿区、再任务目录、带目录按 cwd、`.wf/` 前缀按项目根”，`--out`、`--review-notes` 与全部走 `resolve_input_path` 的任务读入旗标同规则；实例/定义命令没有任务目录，裸文件名按 cwd。
- **保留项**：实例子系统是实际需要的能力，不是删除候选；Trellis 硬门禁当时为有意强阻断（2026-12-29 已收口为只读线索，不迁移/不清理/不阻断）；`writer.save/maintenance_acquire/release/holder_ref`、`scripts/wf_release_common.support_report/required_step_specs`、`paths.safe_write_target` 有 dev/release/测试消费者，不是死代码。

**Validation & Error Matrix**：

| 条件 | 结果 |
|---|---|
| `validate-wf-docs.py` 报旧默认/旧锁口径/退役码 | 非零退出，必须修文档或帮助 |
| 投放面再引入墓碑句（含“已退役但给出即拒”混写行）/`bind`/`last_object`/`spec-reads` | 构建期 `validate-wf-docs.py` 校验失败 |
| 五处并行副本任一处缺关键断言或 `wf-continue` 指针 | `validate-wf-docs.py` 报告文件名与缺失断言并非零退出 |
| `review-launch` 请求带旧 `reviewers`/`slots`/`implementation_clis`/`attempts`/`export_decision` | `WF_REVIEW_INVALID` 拒绝（`review.py::_load_launch_request_overrides` 的 `retired_fields`）；新轮不写 `slots` 字段，报告文件名即身份 |
| `task-check` 命中未策展 | 自动登记策展；显式 `--none` 冲突才阻断 |
| 结构化规则只改正文/标题空格 | 实质摘要不变，不阻断 |
| 结构化规则改 `check`/active `clauses` | 实质摘要变，阻断并重估 |
| spec 任意非法 glob 条目 | 按条失效，只作 `path_warnings`；合法路径仍生效 |
| 无关 spec 的 author/元数据写错 | `spec --matched` 仍返回命中规则正文，坏条目进 `facts.unparsed` |
| `debug-ruling` 决定 | 被忽略，不产生裁定/复盘触发 |

**Tests Required**：

- `scripts/tests/test_wf_docs_consistency.py`：当前文档绿；注入 `默认要两份` 即红。
- `scripts/tests/wf_runtime/test_mechanical_usability.py`：task dir alias、3/4 反引号、4096 状态行。
- `scripts/tests/wf_runtime/test_parallel_processes.py`：两个独立进程经 `.wf-lock` 写记录不丢更新。
- `scripts/tests/wf_runtime/test_spec_budget.py` / `test_spec_matched_curation.py`：未策展是事实、显式 none 冲突阻断、策展内容变化阻断、结构化规则排版不阻断、实质变化阻断、无关 spec 非法路径/元数据 `matches=false`、命中规则仍可批量读取。
- `scripts/tests/wf_runtime/test_check_publish.py`：有效规则首次命中时自动登记策展，不得因未定义 `tasks_mod` 退出 70。
- `scripts/tests/wf_runtime/test_path_resolution_20261203.py`：任务上下文裸文件名经共享 `resolve_input_path` 读任务目录，`--from-draft` 同规则。
- `scripts/tests/wf_runtime/full/units.json` 的 expect 与 `DECLARED_UNVERIFIED` 必须随删除/改写用例同批更新；候选审计冻结时登记待发行批次重跑，不伪造审计。

**Wrong vs Correct**：

- Wrong：文档宣称默认/必须两份或写 `reviewers: 2` 才可判定。Correct：不声明份数，报告文件名即身份；人数/独立性只进 advisory，来几份按几份判定。
- Wrong：把 `writer.save/maintenance_acquire` 当会话写权死代码删除。Correct：它们服务 `scripts/wf-dev-deploy.py`，保留并改注为维护面辅助。
- Wrong：未策展命中在开工/Check 阻断。Correct：开工是事实，Check 自动登记；显式 `--none` 冲突才阻断。
- Wrong：结构化规则只改标题空格就用整文件哈希阻断。Correct：按 `check`/active `clauses` 实质摘要比较。
- Wrong：另一条规则的坏 glob 让当前任务 Check 报 `WF_SPEC_INCOMPLETE`。Correct：`spec.match` 标 `matches=false`，只作 warning。
- Wrong：用单进程交替冒充并行验收。Correct：两个独立进程经 `.wf-lock` 写同一记录，断言无丢更新。

## 26. 阶段 B 清理契约（2026-12-10，`12-10-wf-phase-b-cleanup`）

**Scope / Trigger**：改 `wf-framework-design.md`/`wf-framework-mechanism.md`/`wf-framework-design.index.md` 的机制契约段、`payload/lib/wflib/{tasks,review,cli,session,check}.py` 的退役面、或 `payload/workflows`/`skills` 的默认入口文案。

**Contract**：

- **help/设计稿事实先修**：`wf help` 是旗标/字段形状权威；不得再出现已删除的自动身份模式、`bind`、`--form-tolerant`、`--single-reviewer-acceptance`、`--minimal`、`--full`（审查只有最小协议）。设计稿不得同时写“没有 bind”和“bind --task”；`status/ready` 不承诺 `last_object`。
- **退役键不静默兼容**：`debug_repeat_threshold` 已退役，配置里出现按普通未知键输出 warning、不消费；`task-check` 不读取该阈值。
- **旧策展 fail-closed**：旧记录缺 `substantive_digest` 时不得静默 `continue`；至少用整文件 digest 比较，变化即要求重新策展。
- **无消费点即删**：`wip_history` 不再只写不读；第二次 `stop` 覆盖未处置 WIP 必须在决定第一条显式 `replace_previous=true`。`save_binding`/`archive_binding` 无调用者即删；`load_binding`/`binding_owners` 保留为只读历史/合成提示。`--form-tolerant` 空操作删除；`single_reviewer_acceptance` 专用命令面删除，只保留 `facts.advisory.single_reviewer`。
- **指引结构**：`wf-start` 只保留选对象/普通任务/指针；定义与实例完整步骤只在 `instance-flow.md`。审查独立性完整论述只在设计稿 §6.5，其余位置一句判断 + 指针。
- **机制稿当前语义**：已退役的 `bind`/`acquire`/`generation`/`activation`/`debug-ruling` 旧状态机移入文末历史附录；正文只保留当前语义与只读兼容句。设计稿 §1.1 的机制契约移到 §1.6，索引/`validate-wf-design.py` 同批更新。
- **不改承诺**：不恢复会话写权/绑定/代次；不删除复杂任务审查、必要验证、人签完成门禁；`stop` 混合去向、`archive` preexisting 默认、review gap acceptance、runs 裁剪、Trellis 硬阻断（2026-12-29 已收口为只读线索）需单独人裁。

**Validation**：`validate-wf-design.py` 七项 + 覆盖率、`validate-wf-docs.py`、`validate-skills.sh`、`test_help_contract`、`test_debug_threshold_lazy`、`test_spec_matched_curation`、`test_stop_ownership`、`test_register_close`；payload 变化时跑目标 `run_all.sh` 子集与 review repro 组。发行树重建只在人发起版本 bump 时做；`build-wf-release.py --verify` 在源树先行提交时预期差异。

**Wrong vs Correct**：

- Wrong：`--form-tolerant` 帮助说“兼容保留”但实现不读。Correct：删除旗标，默认容错由 `--strict-form` 反向控制。
- Wrong：旧策展记录缺 substantive_digest 就放行。Correct：整文件 digest 变化即要求重新策展。
- Wrong：非法 `debug_repeat_threshold` 让 Check 失败。Correct：`debug_repeat.unavailable` 事实，不阻断。
- Wrong：`single_reviewer_acceptance` 只回显却继续占命令面。Correct：删专用入口，保留 advisory。
- Wrong：机制稿顶部一句“历史记录”继续保留旧状态机。Correct：旧状态机移入 §13 历史附录。

## 27. dogfood 收敛契约（2026-12-10，`12-10-wf-dogfood-convergence`）

**Scope / Trigger**：改 `payload/lib/wflib/{scope,tasks,review,gates,cli,session,judgments,check}.py` 的
判定/记录面，或改 `payload/workflows`/`skills` 的入口与默认步骤文案时按本条核。

**Contract**：

- **指引与实现相反时以实现为准**：`wf-continue`/`control-flow` 曾教「replan 后重开工会把本任务交付记成
  preexisting」，而 `task-start` 复用首次 `entry_snapshot`。修法是删错误断言，不是改实现；多副本只留
  「一句判断 + 指针」，同一具体断言只在实现行为处写一次（五处同批对齐现由 `validate-wf-docs.py` 正向关键断言机检锁定）。
- **机制算得出的绑定字段不再让 AI 转写**：TDD 红/绿引用就是 `verification_id`，`--review-notes-draft`
  按历史失败运行预填；AI 只写断言、失败原因与四性质。新增「让 AI 填机制已知事实」的字段前先答
  「为什么不能预填」。
- **声明类型在消费点收口**：`contract_changes` 接受 bool/str/list 并归一到 `list[str]`；非法类型是
  `WF_RECORD_INVALID`，不得被裸 `except Exception` 吞成「证据不可读」。
- **复盘只由返工触发**：审查轮次 fail 已由 finding/处置/重检记录，不再进 `retrospective_triggers`；
  有返工 R 的任务仍必须复盘。历史失败由 append-only `reviews.rounds[]`（每轮 verdict）承载，
  不新增 `attempts[]`/失败轮次容器（返工是独立任务 R）。
- **命令面退役要连测试与基线一起退役**：`enable` 退为 `status` 的 doctor 兼容名；请求信封的身份语义退役，
  `--envelope <file>`/stdin 只承载 `inputs`；`--envelope-last`/`--session`、信封缓存、`WF_HOST_ENVELOPE`、
  `session_identity` 声明一并删除。删 `test_envelope_cache.py`、`repro/envelope-cache-and-short.py` 时
  同步更新 `coverage-baseline.json`（组与条目）与 `test_source_coverage.py` 的计数。
- **错目录直接拒绝**：读入/写出目标落在 `.wf/tasks/` 下但不是当前 `--task` 的任务目录 → `WF_PATH_INVALID`
  （facts 带 `current_task_dir` 与出口），不要让它变成「其他任务的路径」。
- **归档提交后不整组重跑门禁**：提交前记 `(check_identity, check_anchor)`，提交后比对；未变只核
  `task.changes-persisted` + `final_gate_nonstep`，任何不等回退原 `final_gate`（fail-closed）。
- **发行树不在开发轮重建**：源树先行时 `build-wf-release.py --verify` 预期差异；版本/tag 由人 bump，
  不手改 `docs/workflows/wf-release/`。`--verify-token-parity` 仍须绿。

**Validation**：`validate-wf-design.py`（含输入摘要 4/4）、`wf_runtime` 单元层、`wf_review`、
`wf_protocol`、`validate-skills.sh`、`test_source_coverage`、`test_help_contract`、`test_task_check_draft`、
`test_complexity_conditions`、`test_task_dir_guard`；受影响 flow 套件（`cp3/r70/r71/r79`）与 review repro 组。

**Wrong vs Correct**：

- Wrong：为实现「重入不把交付洗成 preexisting」改 `task-start`。Correct：实现已正确，删错误指引。
- Wrong：把 `contract_changes: true` 的 `TypeError` 当「证据不可读」。Correct：声明类型归一，非法类型报记录错误。
- Wrong：审查 fail 后强制复盘。Correct：finding/处置/重检已是轨迹；只有返工触发复盘。
- Wrong：保留 `attempts[]` 只为「历史可重建」。Correct：`rounds[]` 已逐轮记录 verdict，attempt 概念随轮次上限一起退役。
- Wrong：删 `redaction.baseline.json`（以为是死资产）。Correct：`wf_protocol` 的不变量⑥用它守护「只增不减」。
- Wrong：删 `writer.maintenance_acquire/save/release`。Correct：`scripts/wf-dev-deploy.py` 仍消费，属维护面。

**2026-12-10 第二批（同任务剩余待办）**：

- **回执期次不存冗余哈希**：`execution.required_steps[]` 只存 `{id, rule_version, mode, occurrence, result, completed_at, checked_at, evidence_refs}`；
  期次由 `occurrence=H("wf-step-occurrence-v1", C({task_id, step_id, P}))` 唯一决定，规则类另核 `rule_version`。
  删除 `step_anchor`/`wf-step-anchor-v1` 时同批改 `r79`、回执 schema 与哈希域登记表。
- **审查不声明份数**：`review-launch` 请求出现旧 `reviewers`/`slots`/`implementation_clis`/`attempts` 即按
  `WF_REVIEW_INVALID` 拒绝（`review.py::launch`）；新轮不写 `slots` 字段，`review-context` 读本轮公共
  `round-N/request.json`，`review-import` 以报告文件名 `review-<agent>` 为身份（`slot=agent`）。
  报告来几份按几份判定。
  材料是纯派生数据、锚点是唯一新鲜度门禁；主会话复核最小形态（`adopt` + `verdict` + blocking 处置）已是当前默认，
  不再保留材料五态身份机或要求全量表单。
- **锁只写固定标记、纯 flock 互斥（E1，2026-12-21）**：不再写入或探测持锁者 pid/start；`_holder_line()`、`_proc_start()`、`stat_fields/stat_record/proc_state/proc_start` 已删除。旧 `wf-lock-v1\nholder ...` 行不视为可识别标记（`lock.py::recognizable_mark` 只认固定标记或其前缀，旧格式按 `LockUnavailable` 拒绝并保留原字节）；r75 断言持锁内容只有固定标记。
- **发行树**：版本 bump 由人发起，同批改 README 目标版本 → `build-wf-release.py --version X` → 本地 tag/推送。
  开发轮只重建不推送；`--verify` 在重建后必须字节复现。

**2026-12-10 复核修正（0.0.60 发布后）**：

- **“算出的事实”必须跟到消费面**：`_archive_draft` 返回的 `unattributed_new` 还要进 `cmd_archive --draft`
  的 `facts_payload` 白名单，否则 `archive_draft_summary` 读不到（“只算不投影”等于没算）。
  新增事实字段时同时核：渲染器读了哪个键、入口有没有投影它。
- **预填只在“本次真的会执行”的范围内选**：TDD 红候选除定义摘要外，还要过
  `_must_run_verification` 且 `consume_at == "check"`；可选未引用项/start 时点不会产生本次绿运行。
- **空集合不能回空交接**：不声明审查份数时 `paste_text` 仍要给一句可粘贴的 `/wf-review` 文本；
  任何“给调用文本”的入口在集合为空时都要有默认项。
- **保守规则只用在真正无法精确判定的地方**：`provably_disjoint` 对任一侧纯字面路径直接按
  `match_path` 判定（可证）；两侧都含通配才退回字面前缀规则。不要把“未证明相交”当成命中。

**2026-12-10 第五批复核修正（0.0.60 之后）**：

- **精确路径提交要压住 git 的 pathspec glob**：`_commit_paths` 先按“实际存在或在未提交集合”
  判定字面路径，含 `[`/`*` 的真实文件名原样提交；`git add/status/commit` 统一用 `:(literal)`
  pathspec。新增用例锁“`[id]` 文件能提交且不捎带”和“glob 授权仍展开”。
- **“本次会执行”的唯一判据是 `run_check_execute` 的**：TDD 红候选只用
  `_must_run_verification`（`consume_at` 只决定声明/就绪时点，不豁免执行）；不要把
  “check 时点”当成“Check 会跑”。
- **准备段失败要改下一步**：`prepare_next_text(commands)` 在存在非 passed 项时指向
  “先修复、重跑 --prepare 取证”，facts 列 `failed_commands`；不得引导先写必然作废的结论。

**2026-12-10 第六批**：

- **触碰面匹配与提交同一条字面规则**：`paths.match_or_exact(pattern, path)` = 字符串相等优先，
  否则 glob；用于 `scope` 归属/交付/冲突/外部提交、`tasks` 的 reuse/work-satisfied、`check`
  的外部提交触面。文件名含 `[`/`*` 时不要再让调用方自己转义。
- **准备段的 next 必须反映证据**：`prepare_next_text(commands, complexity)` 三档——
  输入缺失（`input_problems`）→ 补齐重跑；失败/未跑 → 修复重跑；全过 → 复杂写 notes、
  轻量直接定稿。判断“准备好了”不能只看退出码。
- **规划时默认值不进 Check 锚点**：`tdd_default` 只在批准时解析为 `plan.tdd`，已批准任务的
  要求固化在 plan；把它加入 `CONFIG_ANCHOR_NON_JUDGMENT`，其余键仍整份纳入。

**2026-12-10 第七批**：

- **触碰面字面规则的覆盖要全**：批准面匹配、治理声明核对、触碰面展开、交付分类、reuse/work-satisfied
  统一走 `paths.match_or_exact`；新增一个消费点时先问“它用不用 `match_path` 比触碰面”。
- **准备段 next 要合并报告**：同一批里既有输入缺失又有失败时，`blocked` 去重合并、next 同时点名；
  轻量 + TDD 必须指向 `--review-notes-draft`（红绿已预填），不能只说“直接 finalize”。

**2026-12-10 第八批**：

- **准备结果只在通过时消费**：`check_prepared` 是“自动验证已跑完”的证据；失败/待补的定稿必须保留它，
  否则逐项验收会逼人重跑长测。清理动作放在 `check.result == "pass"` 之后。
- **轻量双轴可省不等于 TDD 可省**：notes 只带 `tdd_evidence` 对轻量任务合法（缺轴按未要求，显式轴仍须合法）；
  `prepare` 的 TDD 指引用 `tdd_scope(plan)` 的 required，`tdd_applicability=docs` 不再要红绿。
- **治理包含对字面条目走匹配**：条目字符串等于实际路径时，`p ⊆ g` = `match_path(g, actual)`；
  不要拿 `subsumes` 把 `[id]` 当段模式去和 `*` 比较。

**2026-12-11 第九批**：

- **“字面条目”要隔离，不是“相等也算”**：`paths.match_repo(root, pattern, path, known)` 在条目是真实路径
  （存在或在当前候选，含删除）时只按相等匹配；否则 glob。不要把 `pattern == path or match_path` 当最终判据——
  那仍会让 `[id]` 吃掉 `i`/`d`。新增触碰面消费点时用 `match_repo`，不要退回 `match_path`。
- **轻量草稿别塞双轴 TODO**：`--review-notes-draft` 对轻量任务只给锚点与 `tdd_evidence`；
  解析侧把 `TODO`/占位轴当“未填”（仅轻量），显式非法结论仍拒。

**2026-12-11 第十批（controlflow residue r2）**：

- **声明路径只有一个字面优先判定**：`paths.match_declared(root, pattern, item, *, candidates=())`
  是唯一实现（`match_repo` 只是历史命名转发）。条目等于实际路径、或条目是真实路径/当前候选时
  只按相等匹配；否则才按 glob。所有实际路径比较改用它：`_covered_by_grants`、
  `covered_by_request`、`stop` 的覆盖、`authorize` 的 granted/确认覆盖。不要再用
  `pattern == path or match_path(pattern, path)` 作最终判据。
- **Git pathspec 一律 literal**：`paths.git_literal(path)` 返回 `:(literal)<path>`；`_commit_paths`、
  `review._path_status`、审查 `git diff <base> -- <path>`、`runs` 的记录状态核对统一使用。
  未加 literal 时，文件名里的 `[id]`/`*` 会被 git 当通配，材料与回读都会串到同形文件。
- **Check 内容域包含他人受控提交**：`check.content_paths` 追加
  `tasks.other_task_content_paths(ctx, task)`（`scope.external_changes` 的 controlled 路径），
  这些路径进内容指纹/锚点但**不进** `pending_delivery_paths`/提交面；读取失败要传播，
  不静默漏掉。`work_satisfied_fact` 的对应 facts 标 `in_check_content_domain=true`。
- **Trellis 轻量检测覆盖宿主 hook 面**：`trellis._detect_base` 增加有界扫描——已知宿主 JSON
  配置（`HOST_CONFIG_FILES`）的 hook/plugin 条目与平台 `hooks/` 下已知 hook 文件的 Trellis 引用；
  不再等 `.trellis/` 存在才深扫。历史提及/解析失败的配置只进 `clues`，不阻断。
- **启动诊断只报真实对象/记录/锁**：`STARTUP_STEPS` 为
  object/records/candidates/graph/lock/assets/workspace/instances；`records` 只核 writer schema
  与回执形状（不要求 `generation`）；`lock` 只核 `.wf-lock` 与 `.wf/.runtime/maintenance.json`；
  没有显式对象时 `object=skipped`，不报“没有持久绑定”。`status` 不再投影
  `object_owners`/`binding_history`/旧 writer state/generation。
- **项目谱系退役**：`project_id` 不再生成/校验/消费；配置里出现按普通未知键保留并输出 warning（不静默忽略）。审查暂存目录用
  `paths.project_key(root)`（根哈希），`repair --rebuild-project-id` 删除。删除前先全域 grep
  真实消费者；`writer.maintenance_*` 仍被 `scripts/wf-dev-deploy.py` 消费，不能按目录 grep 判死。
- **准备通道不再是人签/WIP 通道**：`definition prepare` 只写可选记录
  `{definition_refs, validation, progress, ended_at}`；`--end` 只写 `ended_at`，不处置工作区；
  `run create` 不再要求准备记录存在。旧记录（含 `authorization`/`retained_wip`）只读兼容、
  不迁移、不阻断。入口注册表不再接受 `--authorization/--authorization-draft/--disposition`。
- **stop 支持同批 commit+keep**：`decisions[0]` 是收工选择（`choice=commit` 时 subject 为提交子集）；
  `decisions[1:]` 的 `choice=keep` 条目是保留子集，`choice=commit` 条目仍是提交授权。两组
  不得重叠、不得遗漏 pending；`handoff.wip.paths` 只记 keep 组，提交组按实际提交事实收口。
- **changes-persisted 后置化**：从 `TASK_STEP_SPECS`/`RULE_CLASS_STEPS` 删除
  `task.changes-persisted`；`archive` 业务提交后用 `changes_persisted_fact` 做后置核验，
  未持久化映射 `WF_PERSISTENCE_FAILED`。`task-flow.md` 只保留 `task.archived` 一行。
- **复杂度与审查降级**：`prefix-unexcluded` 返回 `hint`（`plan.complexity_hints`），只有
  `witnessed`/契约变化/unknown 提 complex；`implementation_cli` 可选、只进 advisory，
  `review_binding` 核结论绑定当前 Check 且属于有效轮：等于最新已发起轮，或之后的空新轮（无记录证据）不使旧 pass 失效，新轮一旦有记录证据（imported/main_reviews/rounds/dispositions/unknown_acceptances）即不再绑定；CLI 变化不再使旧结论失效（A2，2026-12-21）。
- **拒绝项与最小报告**：`out-of-scope` 只硬核 concept/文件名/覆盖旧正文；`## 既往请求`、行格式、
  `reason` 降为 warning（`out_of_scope_warnings` 进 `spec-update` facts）。最小审查报告新增
  `read-scope`（默认 `["materials"]`）与 `excluded-scope`，必填、仓库相对、不得与排除面交叠。
- **文档闸门同批**：`validate-wf-docs.py` 新增 skill authoring 路径与 thresholds 退役 consumer
  检查；`validate-wf-design.py` 的索引消费列随定义名/落点回写（project_id 行删除、维护标记
  补 §5.4/§5.5）。改设计稿后重算机制稿 §0.1 的输入摘要。

**2026-12-11 复核补充（消费面同批）**：

- **`stop` 分组能力的消费面必须同批**：`wf help stop` 的 `inputs.decision[]` 是形状权威；
  `quick-reference`、`control-flow`、`wf-continue` 只给一句判断 + 指针，不复制整表。
  `stop --draft` 在有 pending 时同时预填 commit 授权与 keep 条目（keep 的 subject 为空，
  由人按实际保留路径填；不保留就删除），避免 AI 只看到单选形状。
- **准备记录的语义是“每个定义的最新快照”**：它只作审计/接续，不是锁、不是创建前置；
  同一定义可创建多个独立实例，并发 prepare 只覆盖审计信息，**不要为此要求复制 definition id**。
  新记录不再写 `authorization/scope_paths/retained_wip`；旧记录只读兼容。
- **退役命令不得留在错误出口**：`run create` 重复实例、归档收尾等出口只指向
  `--task/--run`/`task-new`/`run advance`，不再出现 `bind` 或“换会话绑定”。
- **准备授权退役要清到所有当前面**：设计稿的人签清单/入口路由/§4.4/§5.7/验收表、实现稿 §8.2
  与交付说明都不得再写“人批准准备范围/准备权释放”；机制稿历史节只保留只读旧记录说明。

**2026-12-11 第三批复核契约**：

- **收工分组与路径身份**：`stop` 的 commit/keep 分组之外，单独 `transfer` 必须在
  `handoff.wip.paths` 保留移交路径（与 `resolved.evidence.transferred_to` 一起供归属读取）；
  commit/reverse 组不写入 `wip.paths`。`subject` 只拒真正的通配声明：真实文件名含
  `[`/`*`/`?` 时按字面接受（存在或在未提交集合内），与归档提交同口径。
- **最小报告与完整报告共用读取面核对**：最小报告同样受 launch `exclusions` 与
  `readable_scope` 约束；实现只保留一份 helper，不复制两套判据。
- **治理面实际改动**：Plan 期宽 glob 无实际文件时只给 `prefix-unexcluded` 提示；
  Check 按实际交付路径复核，命中治理面且 plan 非 complex（`initialize/bootstrap` 与
  `.wf/` 控制/知识面除外）→ `WF_SEMANTIC_DECISION`，回 Plan 重批 complex 或由人修正治理面。
- **外部提交**：Check facts 逐条给 `commit`/`paths`/`subject`/`diff_digest`，由 AI 在
  standard/regression 轴判断影响；不再要求逐提交的人签/AI 证据文件。人签/AI 证据仍可
  留痕进 `external_checked`；归属不明、验收/契约变化或证据冲突才交人。
- **AI 观察路径**：批准规划显式声明 `observation_allowed: true` 的 manual/直接验收项，
  可用 `source=ai:observation` + `observation:{paths,digests}` 采纳可核观察；未声明仍只接受
  human，主观验收/例外放行仍由人决定。

**2026-12-11 第四批复核契约**：

- **Check 内容域覆盖所有外部来源**：`content_paths` 不只纳受控任务提交，也纳**未归属外部提交**到本任务批准触碰面的路径。它们不进交付/提交面，但首次 Check 后同路径再被外部提交修改，旧 `check_anchor` 必须失配（`WF_CHECK_STALE`）。
- **交付路径清单与内容摘要分开取**：`status.delivery.path_list` / `paths` 取实际交付集合（`object_paths`，供归档草稿的 `finish.commit_contents` 固定提交集合）；`content_digest` 仍取内容域（含谱系、步骤产物、外部提交），供人工验收绑定“人当时看到的内容”。两者不能混用。

## 28. 提交内容一致性与"退役概念"的连带面（2026-12-11，`12-11-wf-phase-b-reduction`）

**Scope / Trigger**：改归档提交路径（`tasks._commit_paths` / `cmd_archive` / `changes_persisted_fact` /
`archive --draft` 的 facts 与摘要）、处置枚举（`review.dispositions_problems` / `open_findings` /
`exits_for`）、`authorize.covers` 的覆盖判据，或从设计稿 §8.2 删除/退役一个验收场景时适用。

**Contract**：

- **`git commit -m <msg> -- <精确路径>` 提交的是工作树内容，不是暂存区快照**（临时索引语义，实测：
  `git add` 后改文件，提交带的是改后的字节）。因此"将要提交的字节"与"暂存区字节"是同名不同物：
  用 index 摘要做提交前判据会漏掉窗口内的改动。
- **内容身份必须带文件模式**：`chmod +x` 只改 git 的 100644↔100755、不改 blob；只比 blob 会让"Check 之后
  被改的权限"随提交落库（实测：Check 时 0644、提交记录 100755 仍返回 `WF_OK`）。`delivery_blob_ids` 返回
  `<mode>:<sha>`（100644/100755/120000），提交树侧用 `_tree_entries` 的 mode+blob——三处同形才能比。
- **提交内容一致性用 git 自己的内容身份，不用原始字节摘要**（`tasks.delivery_blob_ids`：
  `git hash-object` → blob 身份，与 `git add` 写入的是同一个对象，过滤器已应用）。三处同口径：
  预检**之前**取一份、`git add` **之前**再取一份比对、提交后按**提交树 blob** 兜底。逐字节比对工作树与
  blob 会被 `.gitattributes` 的 `text eol=crlf`/clean 过滤器打成假阳性（实测：正确提交被判失败、HEAD 已推进）；
  用 blob 身份则天然免疫。
- **拒绝路径不得写索引**：比对必须发生在**任何 `git add` 之前**——`git add` 之后的拒绝只能用 `git reset`
  撤销，而它把该路径的索引恢复成 HEAD，会连开发者已暂存的部分改动一起清掉（实测丢暂存：`index=v2` → `index=v1`）。
  摘要取在 `archive_precheck` 之前，是为了让"预检 → 状态快照 → 提交"整段窗口都被同一次核对覆盖。
- **索引同步失败时的 post-commit 缺口（2027-01-02）**：CAS 成功但真实索引同步失败（锁忙/窗口内被改动）时，
  待办项记 `post_commit`（commit + hooks_path），facts 报 `post_commit_pending=true`；重入修复索引后由修复流程
  补跑一次真实 `post-commit` 并清掉标记（同一提交只补一次），不重复提交、不覆盖用户独立暂存。
  **补跑前核实 hook 看得到该提交**：修复时 HEAD 已前移到别的提交（并行对象又落了提交）就不补跑——hook 在真实
  工作树/索引上运行，补跑只会让它处理错误的提交；结果在 `post_commit_hooks` 里报 `started=false`/`skipped=true`/
  `reason=head_moved` 并给人工出口，归档与结案结果把它投影成事实并在 `next` 附出口；**记录段续做**（归档/放弃的
  已归档分支）同样消费这条事实，不得静默丢掉；实例侧同样如此——`run finish`/`run terminate` 的成功回执保留
  本轮子记录恢复（`children_recovery`）及其 hook 处置，结案重入的完成判定也必须看见该对象未收口的索引待办
  （不得由 `terminal_complete_result` 直接报完成把待办绕过）。
- **父子记录同时未闭合**：`_record_group_incomplete_error` 按 `outcome["persisted"]` 写回执
  （`parent_record_persisted`），`reason` 同样不得写成 `run record committed`，`next`/`exits` 同时给父记录缺口与
  子记录续做两组动作，不得说"实例记录已入库"。
- **子记录是否闭合取提交后事实（2027-01-02 A2）**：首次 `run terminate` 与续做一样读提交后的
  `instance_settlement`（不用提交前收集的 `children` 快照）——父记录提交期间真实 `post-commit` 可以改写已归档
  子任务的记录，旧快照会把有缺口的实例报成 `WF_OK`。
- **结案提交失败回执按发布状态分档（2027-01-02 A2）**：提交器把未发布的候选号放 `candidate_commit`（`commit`
  为 null、`head_untouched=true`）；`_persist_failure` 只在提交真的落地时判 `proven_violation`，候选被拒/未发布/
  索引待恢复各自给出口，不得把候选说成"提交仍在分支上"；回执保留 `persisted=false` 与 `missing_records`。
- **提交在独立临时索引里执行，失败不动真实索引**：`git add`/`git commit` 都只写临时索引（`GIT_INDEX_FILE`），
  提交失败时直接丢弃临时索引即可，真实索引保持原样（不再需要"按提交前快照恢复索引"——那是真实索引被
  `git add` 改过时的旧做法，与现行独立索引规则冲突）。提交成功后只把「提交前无用户独立暂存、且提交窗口内
  真实索引条目未变」的本次提交路径原子同步到新 HEAD，用户独立暂存与提交窗口内新增的暂存原样保留。
- **候选提交树核验通过后真实分支才前移（2027-01-01 A1）**：`git commit` 在**临时 Git 目录**里生成候选提交
  （独立临时索引、父提交固定为 base、真实 hook 原样执行），目标分支在构造候选前固定（窗口内切分支拒绝
  发布，不把候选发到别的分支）；真实分支引用只在主进程按候选提交树核完「授权路径集合 + `mode:blob`
  内容身份」之后才以 base 为条件 CAS 前移——改动路径按候选树 vs base 树的条目差集严格核对（NUL 分隔、
  保留含空白/非 UTF-8 的原始路径、读取失败即拒绝），不依赖 `git show`/diff 配置；核验通过后**先同步真实
  索引、再执行真实 `post-commit`**（与原生 `git commit` 同口径：hook 看到的是与新 HEAD 一致的索引视图）。`pre-commit` 在提交内部改写并重新暂存文件时，核验失败即报
  `WF_PERSISTENCE_FAILED`/`WF_COMMIT_NOT_AUTHORIZED`（`changed`/`extra` + `candidate_commit`），
  **真实 HEAD 不变**（`head_untouched=true`、`head_moved=false`、`rolled_back=false`）、候选提交未被引用
  并丢弃、**工作树保留 hook 的改写、用户索引不恢复**；带改写型 pre-commit 的仓库不得产生坏提交。
  重入按固定预期内容重新核对：内容未恢复时继续拒绝，恢复原字节（或修好 hook）后同一决定可完成。
- 逐路径的**提交后**差异（工作树/索引任一面）用 `git status --porcelain` 报告（过滤器感知），不判持久化失败。
- **提交后差异只作事实**：提交已经落地时，工作树里又出现的改动（`post-commit` hook 改写、并行会话）是
  `post_commit_edits` 事实；持久化只按**实际提交路径**判（`changes_persisted_fact(..., commit_result)`），
  不得用 `uncommitted_paths` 命中即报 `WF_PERSISTENCE_FAILED`。`_archive_state` 差异只有在
  "只差交付内容摘要、且确有提交后编辑"时才走快速通道（`_content_only_delta`），其余仍回退
  `final_gate`（fail-closed）。
- **降级/改名类减法要连退出模型一起收口**：把一个门禁降为事实（本例 C3）时，`exits_for` 的同条件
  出口与 `repair_scope.conditions` 的同名条件必须同批删除或改写——只删阻断分支会留下
  "条件 false 但放行"或"给一个不再需要的人裁出口"。
- **降级"保管类"门禁要按"判定是否已完成"分档，不能整条删掉**：报告文件不可核有两种含义——被 pass 判定
  覆盖的报告丢失（保管事实）与未判定/非 pass 轮的报告丢失（说不清还有没有未关闭缺陷）。只删阻断会让后者随
  文件消失而"消失"（实测：轻量任务的未处置 blocking 在报告丢失后门禁转通过）；只留阻断会让前者与
  "判定已完成"矛盾。分档判据取**记录**：该轮 verdict 为 pass **且**该报告在判定当时的证据集合里
  （`review.covered_by_pass_decision` ← `frozen_evidence_for`），一处实现 `review.split_unverifiable`；
  `review_binding` 只核记录级身份（不再重读文件现状），文件现状统一投影成
  `evidence_unavailable`（已判定）/`unverifiable_evidence_pending`（未判定）。
- **固定职责写入必须在入口与门禁两侧同口径**：给一条通道免掉前置声明（本例 spec-update 的知识面），
  Check 的声明门禁也要认同一条豁免——只改入口会得到"能写、但 Check 报 `WF_SCOPE_UNRESOLVED`"，
  职责形同虚设（实测：基线模板把 `.wf/spec/**` 声明为治理面时必现）。豁免判据取**实际写过的路径**
  （`scope._spec_update_paths`），不是整类目录。
- **共享的框架维护文件（知识索引/清单）只能按"整文件提交"处理**：并行会话各自改不同条目时，先归档方
  会带走对方已写、未提交的条目（可能留下指向未提交规则的索引行）。这类共享文件不在触碰面里、
  `touch_overlap` 看不到，必须单独给事实（`shared_knowledge_index`）+ 一句"等对方先归档或确认对方规则
  也会提交"，不新增门禁。
- **"判定之后才导入"的报告在可读与不可读两侧必须同处置**：它从没进过任何结论，可读时其 blocking 进
  归档门禁；不可读时若按"该轮已 pass"算事实，就会形成"删掉报告即可过关"的缺口（实测）。因此它归
  未判定档：开新一轮纳入判定，或由人放行。
- **枚举改名只在一个映射实现里做**：新写 `resolved`/`invalid`/`deferred`/`rejected`，旧
  `accepted`→`resolved`、`amended`→`deferred` 只在 `review.disposition_value` 归一；帮助的取值域
  由 `review.disposition_choices()` 生成，不手抄（`test_help_domains.DispositionDomainTest`）。
- **退役概念的连带面**（删一条验收场景时）：设计稿 §8.2 行 → 机制稿 §12.2 场景映射 → 实现稿 §7.2
  矩阵行 → 机制稿 §0.1 输入摘要，四处同批；只删 §8.2 行会让 `validate-wf-design.py` 报"二值场景悬空"。
  代码注释里的退役命令（如 `writer release`）同样是"当前指引"，要改成现存的出口形态。

**同批修正的其余不变量（2027-01-01）**：
- **run 结案成功信号（A2）**：`run finish`（首次与 `persist_pending` 重入）只有 `persisted=true` 且无子记录
  缺口、无违规时才返回 `WF_OK`；`persisted=false` 按既有缺口码返回（`WF_PERSISTENCE_FAILED` /
  `WF_COMMIT_NOT_AUTHORIZED` / `WF_ACTION_INCOMPLETE` / `WF_HISTORY_UNRESOLVED`），tier/退出码非 pass/非 0，
  facts 保留 `persisted`、`missing_records`、`children` 与可执行 `next`/`exits`；不重复提交、不覆盖用户索引。
- **有效基线/配置偏离（A3）**：保护方向不变（普通任务一律阻断），出口必须可执行：误改恢复已批准字节
  （只恢复被改动的文件到 `facts.approved` 摘要对应的字节，不取索引内容）；保留修改走
  `task-new --kind bootstrap --title <标题>` → 写 PRD 把两份文件写进 `touch_paths` →
  `task-approve --task <id> --decision <文件>` → `task-start --task <id>` →
  `baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json --preview --out <草稿>` →
  人批准 → `baseline-apply --task <id> --files ... --decision <文件>`。`status --task`/`--short`/无对象
  `status`/`ready` 消费同一解析结果，`next` 指向恢复路线，不推荐必被拒的 `task-approve`/`task-check`/`task-new`。
- **next/exits 可执行（A4）**：命令型文案带 `--task <id>`/`--run <id>` 或写成步骤名，不保留缺参数的命令；
  `prepare_next_text` 接收 `task_id` 与 `manual_deferred`，人工验收项待办时指向决定草稿/决定入口（
  `--decision-draft` → `--decision ... --finalize`），不说"可直接定稿"。用
  `cli.require_explicit_task`/`cli.validate_usage` 从 next/exits 提取命令校验（`test_next_commands_executable.py`）。
- **返工暂停提示（A5）**：`task-rework` 的提示按最终 `task.paused` 事实生成（本次刚暂停 / 原本已暂停 /
  未暂停），不得把已暂停说成未暂停。
- **动作步骤唯一形状（D1）**：`action.steps` 只接受 `{"id","state"}` 对象列表（`pending`/`done`）；字符串步骤
  旧写法删除，读取侧按当前 schema 报 `WF_RECORD_INVALID`（`test_action_steps_shape.py`）。

**Validation**：`test_archive_commit_consistency.py`（提交前拒绝/候选树核验/幂等摘要）、
`test_archive_delivery_evidence.py`（逐路径归属证据）、`test_stop_explicit_object.py`（只读入口不猜对象）、
`test_repair_scope.py`（三条件 + C3 事实）、`test_dogfood_round2_mechanization.py` /
`test_dogfood_round3.py`（repo_rules 路径级覆盖、delete 内容绑定）、
`validate-wf-design.py`（§0.1 摘要 + 场景双向映射）、`validate-wf-docs.py`、`validate-skills.sh`。

**Wrong vs Correct**：

- Wrong：用 `git ls-files -s` 的 index 摘要判"将要提交的内容"。Correct：按工作树取（这才是 `git commit -- <路径>` 的输入），提交后再按提交树回算一次兜底。
- Wrong：提交后看到 `uncommitted_paths` 命中实际提交路径就报持久化失败。Correct：按实际提交路径判持久化，差异投影成 `post_commit_edits`。
- Wrong：把 C3 的阻断分支删掉就完事。Correct：同批删 `exits_for` 的 C3 出口、改 `repair_scope.conditions` 与 `wf-repair-loop` 的表。
- Wrong：只删设计稿 §8.2 的退役验收行。Correct：同批删机制稿 §12.2 的场景名映射并刷新 §0.1 输入摘要。

## 29. 真值收敛与机制退役的可执行契约（2026-12-11，`12-11-wf-controlflow-truth-convergence`）

> **状态（2026-12-12 复核）**：本节"材料身份五态"的契约已被 §31 取代——材料身份子系统整体退役
> （`materials-manifest.json`、五态、`materials_drift`、`stale_cause=materials`、报告 `materials.identity`
> 均已删除），锚点是唯一新鲜度门禁。其余条款（报告排除面来源、未覆盖轴=缺口、验证未就绪三出口、
> 验证子进程注入面、锚点配置排除、维护预览指纹、规则所有权、自含脚本 parity、系统入口转发、
> 全量 unittest 真实退出码、退役词覆盖发行面、机检自报新增覆盖）仍然有效。

**Scope / Trigger**：改审查材料身份/报告边界、验证未就绪出口、检查锚点的配置排除、维护预览确认、
准备记录/定义校验、§1.1 的规则所有权，或索引与 `validate-wf-design.py` 的机检面。

**Contract**：

- **材料是派生数据，漂移只作事实**：`materials_drift` / `materials_stale` 不再阻断 import/decide
  （锚点仍是硬门禁，报告审的内容没变）；`review-context` 在 manifest drift 时**确定性重建**并记
  `materials_rebuilt`。恢复路径不能要求人知道内部文件名（"删内容+manifest"）。
- **报告的排除面只有一个来源**：本轮排除面在 `review-launch` 记录里；报告只写 `read-scope`
  （必填、仓库相对、不得与 launch 排除面交叠）。`excluded-scope` 的自报与"覆盖四类敏感面"格式门禁已退役；
  旧报告带该字段按已退役字段出现即拒绝。lint 必须从任务记录的 launch 取排除面，否则同一份报告在 lint/导入处结论不同。
- **未覆盖轴只作事实投影**：判定 facts 用 `coverage.uncovered` / `undeclared_axes` 记录；不设人签缺口通道，
  不阻断判定；未覆盖的轴不得推出「无缺陷」。
- **验证未就绪三出口并列**：`WF_VERIFICATION_UNREADY`（开工/Check/归档）共用 `check.verification_unready_facts`，
  `exits` 与 `next` 同时列"补设施 / 回 Plan 收窄（人签）/ 暂停或异常归档"。只写"补设施"会把合法动作藏起来。
- **验证子进程只清注入面**：`check.clean_verification_env()` 只移除 `bin/wf.py` 注入的变量
  （`WF_PROJECT_ROOT`/`WF_BOOTSTRAP`/`WF_EXECUTOR_WARNING`），调用者的 `PYTHONPATH` 与项目自己的 `WF_*` 原样保留；
  开工验证与 Git hook 子进程复用同一实现（wf 入口不覆盖 `PYTHONPATH`，lib 导入由 `module_main` 的 `sys.path` 负责）。
- **检查锚点的配置排除是例外不是默认**：`CONFIG_ANCHOR_NON_JUDGMENT` 只收"只影响提示/节奏/回收观察"的键；
  `verification_timeout_seconds` 改变单条命令的通过/失败，必须参与；新增键默认参与。
- **准备记录已退役**：`definition validate` 是唯一定义校验入口（只读文件、不写记录）；`definition prepare`/`--end`
  与 `.wf/preparations/*.json` 的写入已删除。旧目录按 legacy 只读忽略（仍算项目数据，避免误报外来），不写、不迁移、不进门禁。
- **维护确认是预览指纹**：本次预览摘要前 8 位，`--preview-digest` 与终端输入二选一；两者都必须等于本次指纹
  （"所批即所应用"）。不要再写"128 位 nonce / 必须在 TTY 重跑"。
- **规则所有权按落点核查，不看章节号**：修订判据（判据句/护栏/指引就地）只在设计稿 §0.1，人签与交人判据只在 §4.6，
  机制契约（执行器/命令启动/分支边界/本地 spec）只在 §1.6；§1.1 只留运行时指引与指针。移动规则时同批改所有指针
  （含代码注释里的"设计稿 §x.y"）并回写索引的词面列与语义列。
- **只读动作不进 control 步骤**：`definition validate` 不写 action、不落记录，是只读校验而非控制步骤——流程文档不要给它
  `control.* [record]` 标题（否则读者会以为存在一个不存在的机械门禁）。退役一个写型动作时同批重判它是否仍是控制步骤。
- **自含脚本的共享块靠机检同源**：`install.py`/`bin/repair.py`/`bin/uninstall.py` 各自持有副本（发行约束，不合并），
  但 `preview_confirmation`/`maintenance_acquire`/`maintenance_release`/`recognizable_mark` 必须逐字一致，由 `build-wf-release.py --verify-token-parity` 的源文本比对拦住；`writer.*` 是开发者工具面（`scripts/wf-dev-deploy.py` 消费），
  不参与该比对，也不当死代码删。
- **系统入口要转发维护参数**：`--preview-digest` 这类新确认通道必须在系统命令的参数表/转发里同批接通
  （`docs/workflows/wf-cli/wf_cli/main.py` 的 `_parse_flags`、`commands.installer_command`/`independent_command`、
  两处 help 与测试）；只改底层脚本会让主入口 `wf upgrade/repair/uninstall` 拒绝该旗标，非交互路径等于不可用。
- **全量 unittest 用真实退出码验收**：`python -m unittest ... | tail` 的退出码是 `tail` 的，会把失败吞成 0。
  跑全量一律重定向到日志后取 `$?`（或 `set -o pipefail`），再按 `OK/FAILED` 摘要与失败列表核对；
  本次就因此漏掉 `test_w4_upgrade` 的旧文案断言与 `test_cli_exit_accuracy` 的旧子命令断言。
- **退役词检查要覆盖发行面与运行时文案**：设计/机制稿之外，`payload/protocol/*.json`、`payload/workflows/*.md`、
  `payload/skills/*/SKILL.md`、`wflib/*.py` 与安装/维护脚本里的 `definition prepare`/`预览令牌`/`终端令牌` 同样要拦
  （`validate-wf-docs.py` 的 `_check_retired_release_terms`；作者侧 `.py` 代码行按行内“退役/legacy/历史”豁免，
  投放 `.md` 与协议 JSON 不豁免）。旧机制历史与旧命令/旧确认物只留在作者侧修订记录（如 `docs/workflows/wf/analysis/revisions-mechanism.md`）与作者侧设计/机制正文。
- **机检要自报新增覆盖**：`validate-wf-design.py` 新增的退役句/所有权/索引短语检查必须出现在 OK 输出里，
  并配注入用例（触发即红、不触发即绿）。改设计稿/索引后同批刷新机制稿 §0.1 的输入摘要，不靠 `--update` 自动洗掉失败。

**Wrong vs Correct**：

- Wrong：材料 manifest 漂移就拒绝 import/decide，让人先删目录。Correct：记 `materials_drift` 事实，`review-context` 重建。
- Wrong：报告必须抄 `excluded-scope` 并覆盖敏感面。Correct：排除面来自 launch，报告只申报 `read-scope`。
- Wrong：最小复核"只填 verdict 也合法"。Correct：逐轴给结论；留空 = 未覆盖 → `WF_SEMANTIC_DECISION`。
- Wrong：`WF_VERIFICATION_UNREADY` 只给"补真实来源/设施"。Correct：三出口并列，收窄走 `task-replan` + `task-approve`。
- Wrong：验证子进程按 `WF_` 前缀整族清空（或 wf 入口把调用者 `PYTHONPATH` 改成 lib 目录）。Correct：只清注入的内部名字，`PYTHONPATH` 与项目自己的 `WF_*` 保留（唯一实现 `clean_verification_env`，开工验证与 Git hook 共用）。
- Wrong：把提示/节奏键也塞进锚点（或反过来把 timeout 排除）。Correct：按"是否改变门禁结论"划界。
- Wrong：退役 `definition prepare` 只删命令、留着 `run finish` 读准备记录。Correct：同批删读取面、记录组与 `--out` 允许面，保留 legacy 目录声明。
- Wrong：`--preview-digest` 只是多一个旗标、仍要求 TTY。Correct：旗标与终端输入二选一，二者都绑定本次指纹。
- Wrong：退役 `definition prepare` 只改机制稿/流程文档，设计稿的入口表/路由表/记录分类/交付清单仍写“记录可选准备记录”，
  `states.json` 的 next 仍让新会话跑 `definition prepare`。Correct：命令、记录、协议 next、设计稿入口面与索引行同批清，
  退役词进机检（设计稿/机制稿禁 `definition prepare`/`预览令牌`；states 的 `definition <子命令>` 必须存在）。
- Wrong：三份自含脚本各改各的维护助手。Correct：`--verify-token-parity` 同时比行为与源文本，改一处必须三处一起改。
- Wrong：用 `unittest ... | tail` 的退出码判断全量是否绿。Correct：写日志 + `$?`（或用 `pipefail`），再核对失败列表。
- Wrong：只改 `install.py`/`repair.py`/`uninstall.py` 支持 `--preview-digest`，系统级 `wf` 仍拒绝该旗标。
  Correct：参数表、命令构造、help 与测试同批接通（`wf_cli_tests` 覆盖 upgrade/uninstall/repair 的转发与"无 --apply 即拒"）。
- Wrong：只把设计/机制稿纳入退役词机检，运行时的 `exits` 与 `codes.json` 仍写旧确认物。Correct：发行面/运行时文案同网；
  用户被阻断时读到的第一句出口必须与当前确认通道一致。
- Wrong：把 `writer.maintenance_acquire` 当零消费者删掉（`scripts/wf-dev-deploy.py` 仍在用）。Correct：维护面辅助的消费者
  用 `test_maintenance_surface_consumers` 钉住；三份自含副本走 parity，不在运行时包内合并。
- Wrong：§1.1 继续定义人签清单/判据句，只加一句"见附录"。Correct：定义搬到 §0.1/§4.6，§1.1 只留动作与指针，全仓指针同批改。

## 30. 可用性收敛的可执行契约（2026-12-11，`12-11-wf-usability-convergence`）

**Scope / Trigger**：改任务 id/目录名的入口出口、审查独立性文案落点、主会话复核的默认形态，
或清理 `wflib` 里"看起来没人用"的函数。

**Contract**：

- **目录名两档出口，身份不变**：`dispatch._normalize_task_alias` 只把**精确目录 basename**
  解析成记录 id（输入归一，不写记录、不改 `task_id`）；其他形态走 `tasks.load_task` 的
  `RecordInvalid`，异常挂 `carries_id` 与 `task_dir`（只给 basename，不给绝对路径），CLI 兜底 facts 给
  `actual_id` + `task_dir` + 两条 `exits`（改用记录 id / 目录名只用于定位）。记录 id 仍可用；
  完全不存在 id 仍是 `WF_TARGET_MISSING` 且不含 `actual_id`；归档目录同样给 `actual_id`。
  回归见 `scripts/tests/wf_runtime/test_task_lookup_alias.py`。
- **审查独立性只有一个完整论述位**：设计稿 §6.5 与 `review-flow.md`「适用范围」；其他位置写
  "一句判断 + 指针"，动作句统一为"另开一个独立 reviewer 会话（同一 CLI 的新会话即可；
  换不同 agent/CLI 更好，但不是前置）"，并保留"不要为找 CLI 反复探测"。机制侧只有
  `facts.advisory`（`single_reviewer`/`implementer_overlap`/`duplicate_reporter`），人数与署名不参与判定。
- **主会话复核两层**：默认最小形态（`wf-main-min-v1`）只要求 `adopt`（`all`/`none`/槽位数组，一句话表达采信）、
  verdict、每条 blocking 的核实与证据、要主张覆盖轴的 conclusion/basis；不要求 `report_review`/`reliance`/逐 finding 全表。
  采信是 AI 的判断：不写 `adopt` = 不采信，报告轴不贡献覆盖，未声明轴走缺口通道；`report_review` 对 `adopt` 优先。
  `reliance` 三档与英文枚举只在"可选严格形态"出现，取值拼写只按 `wf help review-decide` 的 inputs。
  两条硬规则不变：blocking 关闭须有修复侧 `v:`/`p:`/`d:` 证据；报告锚点须与当前 Check 一致。
- **删死码前先做全域证据**：按 `\b名称\b` 同时 grep `docs/workflows/wf` 与 `scripts`（含 `scripts/tests`、
  authoring 工具），只删仅剩定义行的函数；`scripts/wf_release_common.support_report`、`paths.safe_write_target`、
  `scripts/wf_release_common.required_step_specs`、`review.exiting_evidence`、`writer.maintenance_acquire/release`
  被 `wf-dev-deploy.py`/`wf-release-common.py`/测试消费，不是死代码。删后重跑同一 grep 并修掉
  文档里的函数名引用（如实现稿的 `_runtime_current_task`）。
- **改设计稿/索引后同批刷新机制稿 §0.1 输入摘要**：`validate-wf-design.py` 按 sha256 比对设计稿与索引；
  新出现的跨节词面（如 §4.1 写了"调用权分层"）必须回写到该索引行的词面候选列，否则消费点缺项立即红。
- **历史契约节要有"状态"横幅**：按轮记录的 spec 节写成可执行契约后，后续退役机制会让旧签名变成
  "可调用但不存在"的指引。处理是**节首状态横幅 + 就地退役标注**（点名已移除的入口与当前替身），
  不重写历史、也不留裸签名；新节取代旧节时同批给旧节加指针（§11/§16/§17 已按此法处理）。
- **`--as` 是评审者标识，不是 CLI 名**：报告文件名 `review-<as>.md` 即证据身份，同轮同名只能一份；
  同一 CLI 的第二个独立会话用不同标识（如 `codex-b`）即可，不需要换 CLI，也不需要谎称另一个 CLI。
- **`stale_cause` 是状态输出解释**：`review-status` 槽位的 `stale_cause`（report/anchor/restored-historical/materials）
  供 AI 判断报告为何失效，属输出契约而非死写字段；改它时同步 `test_review_status` 的断言。
- **"恒空字段/死常量/未产码"按类处置**：恒空字段（`projection.attribution` 的 `unattributed_paths` 写作
  `[] if output else []`，无生产者无读者）→ 删字段，不留"看起来有事实、实际恒空"的输出；代码内死常量
  （`judgments.DECISIONS`）→ 删；已登记但当前无抛出点的原因码**不删**（码值只增不改义）——在 `codes.json`
  加 `retired` 说明并在机制稿码表行注明"当前入口不产生、按替代码处置"（先例 `WF_NOT_ENABLED`）。
  有读者的事实不在此列（`review-status` 的 `stale_cause` 见下条）；归属只认完整提交号精确相等，
  不再做短号前缀兼容读。

**Wrong vs Correct**：

- Wrong：reviewer 把目录名当 `--task` 后只看到一条 reason，自己去翻源码找 id。Correct：facts 给
  `actual_id`/`task_dir` 与可执行 exit；`wf-review` 的"任务 id"段指向该出口，不让人自行组装材料。
- Wrong：为了"按目录名拒绝"去掉精确 basename 的输入归一（上一轮刚落地，测试已钉住）。
  Correct：只对非精确形态拒绝；精确 basename 归一，`task_id` 身份与记录都不变。
- Wrong：每份 skill/流程/设计段都完整重复"换一个与实施不同的 agent/CLI"，AI 把它读成必填并去探测 CLI。
  Correct：完整论述留 §6.5 + review-flow，其余一句 + 指针，动作句写"同一 CLI 新会话即可"。
- Wrong：默认复核也要求 `reliance`/五轴全表，把可选表单当必填。Correct：默认最小三段；严格形态才 `reliance`。
- Wrong：只 grep `wflib` 包内就删函数。Correct：全仓 grep（含 `docs/workflows/wf/`、`scripts/`、`scripts/tests/` 与发行树）
  并先核对 authoring 工具消费者。
- Wrong：改完设计稿不刷机制稿 §0.1 摘要、不回写索引词面列。Correct：同批更新摘要与索引，再跑两个 validator。
- Wrong：`task-attribute` 只向当前任务追加记录，两个任务各归属同一提交。Correct：追加前跨任务（含归档）查重，
  冲突报 `WF_SEMANTIC_DECISION` + `owner_task`/`owner_dir`；归属唯一性由机制核，AI 不靠"记得先查"。
- Wrong：最小复核不写 `report_review` 就默认全采信（机制替 AI 决定采信）。Correct：采信用 `adopt` 一句话表达；
  不写 = 不采信，报告轴不贡献覆盖，`coverage.report_reliance` 逐槽位回显。
- Wrong：报告已完成后的出口写"必须换不同 CLI"。Correct：换 agent 名即可（同一 CLI 新会话），或开新一轮。

## 31. 机制减法与审查轮次语义收敛（2026-12-12，`12-12-wf-mechanism-subtraction`）

**Scope / Trigger**：删除没有消费点的机制（人工调试声明链、材料身份子系统）、修死路与反人类步骤
（`run create` 顺序、`plan-q` 连续性、`task-resume` 的 WIP 阻断、`run resume` 双决定、终态假释放）、
补 C3 出口、调整审查通过后的采纳语义，或清理"只为读旧记录而存在"的读取面（R12）。

**Contract**：

- **中断续做先于判重**：`run create` 先读创建意图；目标记录已落盘且非终态时只核后置、**不重写记录**
  （游标可能已推进）；目标已终态则清掉陈旧意图后按新创建处理。判重（`WF_TARGET_COLLISION`）只在没有可续做意图时发生。
- **终态重入不编造写权事实**：`_terminal_resume_result` 只核终态与持久化，不读 holder、不写"补释放"。
  写权记录已退役，任何"已释放"回显都必须有真实写者。
- **同一事实只留一处实现**：`debug_repeat` 只由 `check_history` + `execution.verification_runs` 计数
  （`gates.merged_failures`）；人工声明（`debug_declaration`/`counted`/`dedupe_refs`）连同其入口、字段、
  拒绝码与门禁分支一并删除。删机制时同批删它的**读点**与文档话术，旧记录字段原样保留但不读。
- **材料是纯派生数据**：没有 manifest/身份/五态；`review-context` 每次按当前 Check 重新物化（staging 原子发布保留），
  锚点是唯一新鲜度门禁；报告不再申报 `materials.identity`（旧报告带该字段明确 `WF_REVIEW_INVALID` 拒绝，不再忽略）。
- **出口与阻断必须同源**：门禁按某条件阻断时，`status --short` 的 `exits` 必须给出该条件的可执行出口
  （C3 未判定档 → `restore_bytes` + 可放行时的 `human_release`；被 pass 覆盖的保管事实不给出口）。
  分档判据只取 `review.split_unverifiable`，不在出口侧重推。
- **pass 后采纳建议不强制新轮**：`task-check --post-pass-adoption` 记录一次
  `{round, passed_check_id, check_id, finding_ids, basis, by, at}`；入口核六条（该轮已判 pass、
  `passed_check_id` 由入口取、`check_id` 是新 Check、finding 必须 suggestion、同轮只一条、该轮仍是最新已判定轮），
  `gates.review_binding` 按它继续成立。超出建议范围（blocking/自发现/扩面）仍要新 Check + 新轮；
  这是**已接受的残余风险**（没有第二次外部审查），`basis` 承担说明责任。
- **反人类步骤按"人的实际动作"收窄**：`plan-q` 编号只要求唯一（允许跳号）；保留 WIP 内容变化只作
  `wip_changed` 事实（原指纹保留），只有"路径消失且未登记删除"才阻断；`run resume` 默认连带恢复
  `run pause` 暂停的任务（判据是 `pause_reason.by=run.pause` 且指向本实例），`--keep-task-paused` 保留两步语义。
- **旧读取面按"删除或收紧"处置，不保留静默兼容**：绑定文件读取、`binding_owners`、`auto_session`/`activation`、
  `legacy_handover`/`rebound`/`legacy_isolated`、声明槽位（`slots`）、旧报告路径、正文 `reviewer-id`/`source-cli`、
  `submitted_scope.diff` 旧形状、`execution.step.verifications` 旧落点、`.wf/preparations/` 项目数据声明、
  缺 `last_round`/缺 `stored_in`/缺 `verification_digest` 的容忍——一律删除；无法删除的守卫改为
  **明确拒绝**（fail-closed），不改成静默跳过。槽位声明退役后 `slot == agent == review-<agent>.md`。
- **口径与机检同批**：设计稿 §1.1"一次批准覆盖其授权范围"、验证范围/回归广度入 AI 自决面；
  `quick-reference` 的验证段改为权衡句；`validate-wf-docs.py` 的退役词清单扩到
  `debug_declaration`/`dedupe_refs`/`materials-manifest`/`materials.identity`/`materials_identity_state`/
  `只跑自己的测试文件`；`validate-wf-design.py` 增机制词面检查（命中行含"退役/legacy/历史/已删除"豁免）。

**Wrong vs Correct**：

- Wrong：中断后重试先撞"同一创建输入已有在途实例"。Correct：先读意图；记录已落盘就只核后置并返回同一实例。
- Wrong：删了声明链却留着 `merged_failures` 的 `counted` 项和 `debug_pending` 的声明来源。Correct：读点同批删，
  只留两处既有记录；旧字段保留不读。
- Wrong：把材料 manifest 删了却仍按"身份不同"拒绝判定。Correct：材料是派生数据，锚点是唯一新鲜度门禁。
- Wrong：C3 阻断着却不给出口（或删了阻断分支导致"条件 false 但放行"）。Correct：分档判据一处，
  阻断与出口同源。
- Wrong：采纳一条建议也要开新一轮。Correct：记 adoption + 重跑 Check；范围外改动仍要新轮。
- Wrong：删兼容时把 fail-closed 守卫改成静默跳过。Correct：保留拒绝语义，只去掉"旧版本"特判与措辞。
- Wrong：改测试夹具去迎合新行为却不改套件断言（旧机制编码在 full 套件里）。Correct：套件断言与机制同批改写，
  并在提交说明里列出改写的套件。

## 32. 旧兼容层退役与审查最小面收敛（2026-12-12，`12-12-wf-legacy-retirement`）

**Scope / Trigger**：删除会话绑定/项目写权记录/`writer.json`、旧命令（`enable`/`confirm-executor`/`dep --op`）、
旧审查协议（`wf-review-v1`、声明槽位、`--full`）与直批通道（`--approve`/`--commit-delivery`/`--accept`），
或调整 R9 采纳、`assertion_ref`、用法码、知识草稿形状。

**Contract**：

- **对象只由显式参数给出**：写命令必须带 `--task`/`--run`；没有持久会话绑定、会话身份、项目写入权记录，
  `writer.json` 与 `.wf/session-bindings/**` 不读、不写、不巡检、不修复。跨会话接续由任务记录承载。
- **维护回执只有 append-only 账本**：`.wf/install/maintenance.jsonl` 是唯一事实源；运行态只有
  `.wf/.runtime/maintenance.json` 标记。派生状态 `persisted`/`applied_pending_commit`/`pending_check`
  从账本与可达提交计算；`expected` 取 `changes[].after`。持久化按**工作树表示**比较（`git cat-file --filters`，
  覆盖 `.gitattributes` 的 eol 转换），删除项按提交树中不存在核验；不再有 dispose/回写/代次。
- **旧面明确拒绝，不静默兼容**：旧命令/旧旗标/旧协议/旧知识形状（`{action,path}`）一律报用法或输入错误；
  旧报告（含 `excluded-scope`/`materials.identity`）不按旧协议读取，必须按最小协议重写。
- **R9 采纳只在 Check pass 后成立**：记录 `{round, passed_check_id, passed_anchor, check_id, anchor,
  finding_ids, basis, by, at}`；匹配要求 round + 已通过锚点 + 当前锚点 + `at` 晚于判定时间；同一轮可重记录/合并。
  失败 Check 不写、不消费；采纳不跳过报告摘要与最新轮核对。
- **审查只有最小协议**：报告 `wf-review-min-v1`（task-id/round/check-anchor/read-scope/verdict/findings，
  `axes` 可选，未声明=未覆盖）；主会话复核只接受 `wf-main-min-v1`（`adopt` + verdict + blocking 处置）。
  报告文件名 `review-<agent>.md` 即身份，不声明份数/槽位。同轮材料先落唯一版本目录，再用符号链接
  原子切换 `materials`；并发 reviewer 读稳定路径，发布失败只清本次 staging。
- **`assertion_ref` 三入口同判据**：`lint`/导入/判定共用 `report_input_problems`；blocking 必填且必须属于
  当前批准集合（验收项/触碰面/断言），不再接受任意字符串。
- **`stop` 每条决定按自身 `choice`+`subject` 解释**：`commit` 是该条 subject 的提交授权，`keep` 是保留子集，
  可任意顺序混用；`reverse`/`transfer` 是整任务去向且不与 commit/keep 混用；重叠仍拒。
- **Check 锚点覆盖"新增命中规则"**：`spec_versions` 除未提交/归属路径外也匹配批准触碰面，
  否则已提交交付文件之后新增的命中规则不会让旧 Check 失效。
- **套件与机检同批改写**：full 套件/复现脚本只改夹具与断言接口，不把旧行为留在套件里；候选审计无法在本机重跑的
  单元按 `declared-candidate-unverified` 登记，不伪造摘要。

**Wrong vs Correct**：

- Wrong：保留 `writer.json` 只为"读旧记录"。Correct：删除模块与所有读点，旧文件原样保留但不读。
- Wrong：`stop` 仍按第一条决定选模式、后续条目当授权。Correct：逐条按 choice+subject 解释。
- Wrong：采纳记录命中就 early return，跳过报告摘要/最新轮。Correct：采纳只是一个条件，继续核其余条件。
- Wrong：审查报告仍写 `excluded-scope`/槽位数组。Correct：排除面由 launch 承载，报告只写 read-scope，
  身份取文件名。

## 33. 有边界完整修正轮（2026-12-28，wf 0.0.100）

> 本节覆盖前文与以下事项冲突的旧口径；前文保留为历史记录。

- **锁**：`task-approve`/`task-start`/`task-check`/`task-curate`/`baseline-apply` 不再取全局 `spec` 锁；只有 `spec-update` 等真正写共享 spec 文件的操作保留 `spec` 锁（`baseline-apply` 用 `baseline` scope）。`run finish`/`run terminate` 不再取项目排他锁，改为按排序取得 `run:<id>` + 该 run 引用的任务锁。
- **维护标记**：存在时只阻断维护/资产替换相关写，普通任务写可继续；出口是重跑原维护命令续做或清理标记，不把 `repair` 作为唯一出口；维护期间 `.wf-lock` 排他仍阻止并发加载半旧资产。
- **Trellis**：删除 `initial_migration_gate`/`WF_FLOW_CONFLICT` 硬阻断与安装重复检测；只保留 `status` 的只读线索（存在 `.trellis/` 时投影 `present`/`artifacts`/`clues`），不迁移、不清理、不阻断、不删除用户 Trellis 数据。
- **执行器**：直接信任项目 `.wf/project-config.json` 的 `python_executable`，但必须是项目内绝对路径、可执行且 Python ≥ 3.11；未设置才回落全局/系统 Python；失效即明确报错，不静默换解释器；`project_executors` 手工信任层已删除。
- **提交**：保留精确路径提交、提交前路径/内容核对、失败可读错误与幂等重试；删除 update-ref 自动回滚、索引快照/恢复、`commit_failure` 持久化与记录身份字段；pre-commit 改写文件时报告 `changed/extra`，由人决定接受改写后内容或重新确认，不自动回滚；不覆盖用户暂存/工作树。
- **未完成操作**：归档/放弃/收工使用未完成操作标记 + 幂等重试；删除四态 landing 历史扫描与固定 `expected_ids`/`commit_contents` 身份重放；内容变化报告并重新确认；只带任务 id 可恢复未完成记录组。
- **替换/返工**：`task-replace` 只新建继任任务并写 `replaced_by`/`successor_id` 链接，不自动改图/放弃/改实例映射；旧任务由人 `task-abandon`/`archive` 收掉，需要时人工 `dep add/rm`。`task-rework` 新建 `rework_of` 子任务并可选暂停原任务，不自动改实例映射/游标或进度守卫。
- **审查/门禁**：删除五轴、逐报告 reliance、逐 finding 核实、证据前缀、自动/机器不可用豁免、accept-unknown、read-scope、轮次槽位冻结、不可核三态、TDD 红绿硬门禁、复杂度人签硬门禁、plan-q 必答阻断、双轴 notes 强制；保留报告存在、task/round/check-anchor 匹配、finding 基本字段、blocking 引用存在、verdict 一致、未关闭 blocking 阻断归档、主会话复核存在且不矛盾，以及 charter T4 要求的人签审查不可用/缺口通道；必要验证仍执行。
- **文档**：§1.1 改为三条原则；对象锁/git-index/.wf-lock 细节只在机制稿；删除 Trellis 强制迁移表述与单写者重复。`validate-wf-docs.py` / `validate-wf-design.py` / `validate-skills.sh` 同批更新。
