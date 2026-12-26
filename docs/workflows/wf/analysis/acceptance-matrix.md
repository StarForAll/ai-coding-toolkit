# wf 作者侧验收矩阵（冻结对象 · 可由后续会话复用）

> 本文件是**作者侧**的验收范围与停止条件登记面：把「业务不变量 → 适用对象/前置 → 触发 → 预期业务结果 →
> 预期合法出口 → 对应自动化场景 → 正例/反例 → 证据等级 → 实测结果 → 未覆盖边界」放在一处。
> 它不新增测试框架，也不向目标项目运行时新增机制：场景一律在 `scripts/tests/wf_acceptance/`
> （真实临时项目 + 部署后的 `.wf/bin/wf.py`），另加既有机制回归（`scripts/tests/`）。
>
> 维护规则：新增/改动场景时同批更新本表「对应场景」；实测列只写**实际跑过**的结果；
> 未覆盖的行必须留在 §8，不得写成「预期应该如此」。
>
> **当前候选的结论见 [`candidate-0.0.97-fix-verification.md`](candidate-0.0.97-fix-verification.md)**
> （基线 HEAD `17081667` / release 0.0.97 之上的未提交候选；§39 及以前是历史轮次，保留追溯）。
> **主仓库发行树仍是 0.0.97 基线**（`docs/workflows/wf-release/`，本轮**未改写**；候选源码树以
> 未提交改动领先该发行树，候选验证使用隔离临时发行根）。
> §1–§11 是 0.0.79 轮的历史结论，保留追溯，**不能**当作当前候选或已发布版本的验收结果；其中出现的
> 发行树描述（§1）、发版前预期失败（§7）、独立复验交接（§11）与场景/单测计数都只属于那一轮。

## 1. 冻结候选身份（2026-12-14 J01–J09 / 三条原则落地轮 · **历史，0.0.79 轮**）

| 项 | 值 |
|---|---|
| 基线 | Git HEAD `372cc063`（`chore(wf): release 0.0.79`）；开始时工作区无未提交改动 |
| 候选形态 | **源码树 dev 部署**（`scripts/wf-dev-deploy.py` 投放 `docs/workflows/wf/payload`），未提交、未升版本 |
| 已发布发行树 | `docs/workflows/wf-release/` 仍是 **0.0.79**（未获授权升版，本轮**不改写**） |
| 本轮改动的运行时文件（sha256） | `gates.py fe8d2c20…b650`、`runs.py f45d7570…91fd`、`tasks.py fa044f98…a774`、`cli.py 89d76bbd…0a3d`、`protocol.py c305e795…81f5` |
| 本轮改动的上位文档 | `wf-framework-mechanism.md`（§5.3 任务记录组内容身份、读不出的事实不折空结果；§6.1 已归档对象不被实例暂停/恢复修改；§7.4 结案责任快照、旧记录边界推断、跨会话发现含 HEAD 记录）；`payload/workflows/instance-flow.md`（terminate 记录组授权、`complete` 与任务轴待提交两个字段）、`payload/workflows/quick-reference.md`（bootstrap CLI 等价入口、terminate 授权）、`skills/wf-start/SKILL.md`（bootstrap 降级入口） |
| 本轮改动的验收材料 | `scripts/tests/wf_acceptance/scenarios.py`（+9 场景 `J01`–`J09`，sha256 `99ea5f87…47d4`）、`scripts/tests/wf_runtime/full/repro/instance-task-phases.py`（按当前契约修正）、`scripts/tests/wf_runtime/test_record_identity_and_legacy_boundary.py`（+12 例：内容身份、旧记录采用、旧边界推断、gate 读不出结算、0.0.78 替换遗留缺失、实例门禁缺失任务） |
| 本轮改动的验收记录 | `analysis/acceptance-matrix.md`（本文件）、`analysis/round-history.md`、`scripts/tests/wf_acceptance/README.md` |
| 改动文件总数 | **15**（5 运行时 + 4 上位文档 + 3 验收材料 + 3 验收记录；本文件自身不写摘要） |
| 与发行树的关系 | `scripts/build-wf-release.py --verify` **按预期红**（源码树领先 0.0.79）。`--deploy release` 因此是 **0.0.79 对照组**（J01–J09 九条全红，见 §6.3/§6.4）。 |
| 复验轮（2026-12-14，本表最终值） | 同一候选：dev 验收 **64/64**、单测 **3005**（skipped 43）、`--representative` **52 单元 fail=0 GATE-OK**、`--subset r31r34/r35r37` **GATE-OK**、repro `--group instance --group task` **12/12**、`instance-task-phases --mode both` **1/1**、六项一致性校验全绿、`build-wf-release --verify` 按预期红。 |

**证据等级**（§5 与 §6.1 逐项使用）：

| 级 | 含义 |
|---|---|
| E1 | 同一真实临时业务项目中，通过部署后的公开 CLI 实际完成**目标组合** |
| E2 | 分别验证各组成场景，但没有执行完整组合 |
| E3 | 单元测试 / mock / 内部函数验证 |
| E4 | 代码阅读、文档或设计推断 |
| E0 | 未验证 |

组合成立的条目**只有 E1 可以登记为组合通过**。

## 2. 判据单一来源（本轮收敛结果，后续会话先核这些函数，不要在消费者里重新推导）

| 业务决定 | 唯一实现 | 消费者 | 证据 |
|---|---|---|---|
| 验证输入声明的解析（形状/适用性/对象存在/顺序/产物/真实结果） | `check.resolve_input_ref`（`from: step`/`from: action` 见 `_resolve_step_ref`/`_resolve_action_ref`；`artifact_ref` 递归解析见 `from: input` 分支） | 批准期 `tasks._reject_unconsumable_input_refs`（经 `check.input_ref_problems(phase="plan")`）、Check 锚点 `check.verification_input_paths`、执行/开工就绪 `check.declared_input_problems`、单次运行 `check._run_argv` | E1：`F01`/`F02`/`F02B`/`F03`/`F03B`/`M01`/`M02`/`M03`/`M03B`/`G03`；E3：`ArtifactSourceResolutionTest` |
| **人工验证决定绑定的输入身份** | `check.verification_input_identity` / `check.verification_input_digest`（`H("wf-manual-verification-inputs-v1", {path:{digest,cause}})`） | `check._manual_command`（缺输入/身份不符 → `not_run` + `stale_inputs`/`input_problems`）、`tasks.cmd_task_check --decision-draft`（预填 `inputs_digest`） | E1：`G03`（A–E 五组）；E3：`test_input_declaration_and_settlement` 的同源解析用例 |
| 任务终态可恢复判定（三态 + 续做入口） | `tasks.settlement_facts`（`state=in_progress/settled/pending/unverifiable`；`pending_record` 只对**可证明未提交**为真；`resume` 由 `_settlement_resume` 按原操作给出） | `runs.advance`、`cli.archive_pending_next`/`status`/`ready`、`gates.evaluate_cli`（`--task`/`--run`）、`protocol.run_view`/`next_for_run`、`tasks._archive_next` | E1：`M09`、`F04`、`F05`、`G01`、`G02`、`G06`；E3：`SettlementFactsTest`、`NextForRunTest` |
| 归档记录的可达提交查证（证明已持久化 / 证明未提交 / 不可核实） | `tasks.archive_persisted`（先做 HEAD 记录匹配 + 工作树差异的直接证明，下界扫描只作补充；**目录仍在活动根 = 固定步骤 `move` 未完成 → 可证明未提交**；`verifiable=False` = 不可核实） | `settlement_facts`、`cmd_archive` 续做分支、`runs._run_persist_pending`/`finish`/`terminate`、`_commit_paths` 之后的核对 | E1：`G06`（浅克隆 + 完整历史副本）、`F05`、`M09`、`H01`（移动前中断 + 损坏记录反例）；E3：`ArchivePersistedTest`、`SettlementFactsTest` |
| 已归档任务的记录组续做（原操作的固定步骤） | `tasks.resume_archived_record_group`（放弃 → `_abandon_resume`；正常归档 → 记录组提交） | `cmd_archive`、`cmd_task_abandon`（经 `_abandon_resume`）、`runs._resume_child_records`（实例终止） | E1：`G01`、`G02`、`G04`、`F04`、`F05`、`M09` |
| **实例完整性**（终态 + 自身记录组 + 每个已归档子对象记录组） | `runs.instance_settlement`（唯一投影：`objects`/`pending`/`unverifiable`/`missing`/`in_flight`/`complete`）；`runs._run_record_pending`；`_resume_child_records`；`_settlement_resume_command` | `run finish`（首检与终态重入）、`run terminate`（主路径与重入）、`_pending_persist`、`protocol.run_view`（`complete`/`record_pending`/`pending_task_records`）、`protocol.next_for_run`、`gates.evaluate_instance_cli`、`cli.cmd_status`/`cmd_ready` | E1：`G01`、`G02`、`H02`（被替换旧任务）、`H03`（六入口一致）、`H04`（跨会话发现）、`H06`；E3：`test_run_persist_lock_window`、`test_states_contract`、`test_terminal_release` |
| **实例记录组的定义**（记录 + 快照 + 实例产物 + 用户定义源） | `runs.record_group`（草稿/首次提交/重入/完成核对共用；定义源只在**正常结束**且当前字节等于固定快照摘要时纳入；`definition_source_drifted` 只作事实） | `runs._persist_run_records`、`run finish --draft` | E1：`H05`（正常纳入 / 漂移不纳入 / 未授权不提交 / 干净克隆可校验可用）、`H02`、`H04` |
| 实例记录组的**发现面** | `runs.pending_record_runs`（一个 git 事实筛候选；在途实例不算"记录待处理"） | `cli.cmd_status`（`facts.pending_instances`）、`cli.cmd_ready`、`cli.pending_records_next` | E1：`H04`（三种未闭合情形 + 三个发现入口）、`H02`；E3：`pending_record_runs` 的不可核实分支 |
| 已归档对象的下一步（按业务关系分档） | `tasks._archive_next` / `tasks.terminal_next`（继任者 / 直接放弃 / 实例在途 / 实例已结束且记录未闭合） | `cmd_archive`、`_abandon_resume`、`_apply_abandon`、`cli.cmd_status`（完整与 `--short`）、`gates.evaluate_cli` | E1：`H06`（替换/直接放弃/返工/实例结束）、`H02`、`H01`；E3：`test_terminal_release` |
| 未完成副作用的续做放行（不是重新获得业务写入资格） | `tasks._resume_allowed` + `write_scope(resume=...)` / `task_write_entry(resume=...)` | `task-abandon`（`task.abandon`）、`archive`（`task.archive`）、`task-replace`（`task.replace`） | E1：`G01`、`G02`、`F04`、`F05`；E3：`test_abandon_lock_window` |
| 替换对象的适用性 | `tasks._replace_applicability`（预览与正式共用）+ `_replace_intent`（已登记意图续做） | `cmd_task_replace`（`--preview` 与正式）、`_archive_next`、`runs.advance` 出口、`protocol.next_for_run` | E1：`G02`、`G05`、`F04` |
| 提交失败后的索引恢复 | `tasks._index_entries` / `_index_snapshot` / `_restore_index`（按**实际索引条目**快照、写回/删除、回读核对） | `tasks._commit_paths`（提交失败与 `git add` 失败） | E1：`G04`（新增/已跟踪/删除/字面文件名/目录）；E3：`test_archive_commit_consistency` |
| 待提交记录组的**发现面** | `tasks.pending_record_tasks`（一个 git 事实筛候选；`state=pending|unverifiable|unreadable`） | `cli.cmd_status`（无显式对象时 `facts.pending_records`）、`cli.cmd_ready`、`cli.pending_records_next` | E1：`F05`、`G02`、`G06`；E3：`PendingRecordDiscoveryTest` |
| 实例位置投影与下一步 | `protocol.run_view` / `protocol.next_for_run` | `cli.cmd_status`（`status --run`、`_run_next_text`）、`gates.evaluate_cli`（`--run`） | E1：`M08`、`M09`、`F04`、`D01`、`G01`、`G02`、`G06`；E3：`NextForRunTest` |
| 任务级下一步 | `protocol.next_for_task` | `status`/`task-resume`/`gate`/归档收尾（既有） | E1：全部场景（每步 `next` 即下一调用） |
| **记录组的有效成员与内容身份**（漂移排除、`completeness`） | `runs.record_group`（`dropped`：固定后被改写的定义源不进有效组；`completeness`：正常结束=整组，异常终止=记录+快照） | `runs._persist_run_records`、`run finish --draft`、`_pending_persist` | E1：`J01`（漂移/旧决定/首次前漂移/无漂移恢复）、`J05`（保留授权不覆盖后续内容）、`J07`（缺件与缺授权分开）；E3：`RunFinishDraftTest`、`RecordGroupCompletenessTest` |
| **提交的暂存路径（已在 HEAD 满足不重暂存）** | `tasks._head_satisfied` + `_commit_paths`（满足的路径不进 `staging`/提交；`committed_now` 才是本次提交内容） | `_commit_paths` 的全部调用方（archive/abandon/run finish/terminate） | E1：`J02`（HEAD/Index/工作树三份不同、无关暂存、未跟踪源、失败分支）、`J01`（无差异定义源不进提交）；E3：`test_archive_commit_consistency` |
| **结案责任快照与缺失记录** | `runs._closing_object_snapshot`/`_instance_objects` + `instance_settlement`（`archived` 快照、`record_digest`、`left_open`、`missing`、`unverifiable`） | `run finish`/`terminate`/`advance`、`_pending_persist`、`_resume_child_records`、`protocol.run_view`、`gates.evaluate_instance_cli`、`cli.cmd_status`/`cmd_ready` | E1：`J03`（干净克隆缺失记录）、`J06`（保留任务独立接续）、`G01`/`H02`/`H03`；E3：`SettlementFactsTest`、`NextForRunTest` |
| **已归档对象的实例暂停保护** | `runs._task_closed`（`status=archived` 或 `terminal`） | `_reassert_current_task_pause`、`pause`、`_resume_current_task`、`record_run_keep` | E1：`J04`（归档后暂停/恢复/advance；活动任务与单独暂停对照） |
| **实例记录组的发现面（含 HEAD 记录）** | `runs.pending_record_runs`（未提交路径 ∪ HEAD 里的实例记录，再算完整性投影；干净的在途实例跳过） | `cli.cmd_status`（`pending_instances`）、`cli.cmd_ready`、`cli.pending_records_next` | E1：`J03`（克隆里发现缺失记录实例）、`J07`（存量半份记录）、`H04`；E3：`pending_record_runs` 不可核实分支 |
| **任务记录组的内容身份**（路径授权只覆盖被授权的那份内容） | `tasks._record_group_identity` / `bind_record_identity` / `verify_record_identity`（目录内相对路径摘要 + `task.json` 投影，排除身份/`updated_at`/`revision`；旧记录按 `plan.artifacts` 基名核后采用） | `cmd_archive`、`_apply_abandon`（提交前绑定）；`resume_archived_record_group`、`_abandon_resume`（**移动/写入之前**核对） | E1：`J08`（内容变化被拒、恢复后可续做、无变化续做）、`H01`/`F04`/`G01`/`G02`（旧记录采用后仍可续做）；E3：`RecordIdentityTest` |
| **旧实例的责任边界推断** | `runs._legacy_task_left_open`（`closing.task_dispositions` 的 `keep`；否则 `archived_at > closing.at`；时间不可解析按责任保留） | `instance_settlement`（`left_open`）、`protocol.run_view`（`closing_objects_missing`） | E1：`J09`（0.0.79 旧实例 + 保留任务独立接续）、`J06`；E3：`LegacyBoundaryTest` |
| **读不出的事实不折成空结果** | `missing`/`unverifiable` 状态；`gates.evaluate_cli` 的归档结算读取失败 → `record_unverifiable`；`ready` 的缺失游标任务 → `cursor_task_missing` | `instance_settlement`、`gates`、`cli.cmd_ready`、`status`/`next_for_run` | E1：`J03`；E3：`GateArchivedSettlementUnreadableTest`、`SettlementFactsTest` |

### 2.1 写操作的副作用与恢复责任表（§四；2026-12-13 按真实实现）

只列本轮涉及、且**会改变对象资格或产生提交**的写操作。业务完成与记录持久化分开判断；
父操作的完成条件包含它负责的子操作真实后置条件。

| 原始操作 | 调用者 → 被调用者 | 实际授权依据 | 已落盘意图 | 业务副作用 | 改变对象资格的步骤 | 持久化边界 | 中断后已完成事实 | 剩余未完成事实 | 合法恢复入口 | 独立可核对的完成条件 |
|---|---|---|---|---|---|---|---|---|---|---|
| `archive`（正常归档） | `cli.cmd_archive` → `_start_task_action` / `_commit_paths` ×2 | `finish` 决定 + `commit` 授权（逐路径） | `task.action=task.archive`（steps） | 交付提交；终态 `normal`；目录移入归档区 | 写终态/移动目录**早于**记录组提交 | 业务段（交付路径）→ 记录段（归档目录 + 旧位置删除） | 业务提交、终态、目录移动 | 记录段 | `resume_archived_record_group`（`archive --task <id>`，无需决定文件） | HEAD 的 `<record>/task.json` 的 `terminal=normal`；记录目录无未提交差异；`pending_records` 为空 |
| `task-abandon`（放弃） | `cmd_task_abandon` / `task-replace` / `run terminate` → `_apply_abandon` / `_abandon_resume` | `放弃` 决定 + 逐项 disposition（+ 可选 `commit`） | `task.action=task.abandon` | 改动去向提交；终态 `abnormal`；目录移动 | 写终态/移动目录**早于**记录组提交 | 改动去向段 → 记录段 | 去向提交、终态、移动 | 记录段 | `_abandon_resume`（`task-abandon --task <id>`，无需决定文件）；`write_scope(resume=("task.abandon",))` | HEAD 的 `<record>/task.json` 的 `terminal=abnormal`；记录目录干净 |
| `task-replace`（替换） | `cmd_task_replace` → `_apply_abandon` / `_abandon_resume` | `替换` 决定（`object_digest` 绑当前规划）+ 可选 disposition | `task.action=task.replace`（`inputs.successor` 固定 S id/继承/决定） | 建 S、登记继承、下游重连、实例 `task_map`/`cursor` → S、放弃 T | **游标指向 S 早于 T 的记录组提交** | S 发布（未提交）→ 实例记录保存（未提交）→ T 改动去向 → T 记录组 | S 已建、映射已改、T 已归档 | T 的记录组 | 原操作意图续做（同一决定）或 `task-abandon --task T`（补记录组）；`write_scope(resume=("task.replace",/"task.abandon",))` | S 只存在一次；`task_map[].superseded_ids` 含 T；T 记录在 HEAD；无重复提交 |
| `task-rework`（返工） | `cmd_task_rework` → 发布 R + 改 T/实例 | `返工` 决定 | `task.action=task.rework`（固定 R id/前置/决定） | 发布 R、T 挂起、实例 `sequence_changes` + `cursor` → R | R 发布早于 T/实例更新 | R 目录发布（未提交）→ T/实例记录 | R 已发布 | T/实例登记 | 意图续做（同一决定）；`_archived_task_rework` 只补 T 侧事实 | R 只存在一次；T `suspended`；`sequence_changes` 登记；R 归档后 `task-reassess` 清挂起 |
| `run terminate`（异常终止） | `runs.terminate` → `_apply_abandon`/`_abandon_resume` + `resume_archived_record_group` + `_commit_run_records` | `--plan` 逐任务处置决定 + 可选 `commit` 授权 | `run.action=run.terminate` + `closing.mode=abnormal` | 逐任务放弃/保留；实例终态 `abnormal`；未生成步骤 `not_executed` | 逐任务处置早于父记录组提交 | 子任务记录组（逐个）→ 父记录组 | 子任务已归档、父终态已写 | 子记录 / 父记录 | 子记录：`children[].resume.command`（原操作）；父记录：重入 `run terminate`（`_pending_persist`） | 父记录在 HEAD；**每个**已归档子任务记录在 HEAD（`children` 全部 `settled`）；`pending_records` 为空；重入不产生新提交 |
| `run finish`（正常结束） | `runs.finish` → `_commit_run_records` | `commit` 授权（逐路径） | `run.action=run.finish` + `closing.mode=normal` | 实例终态 `normal`；记录组固定 | 终态写早于记录组提交 | 记录组（记录 + 快照 + 产物 + 定义源） | 终态已写、记录组已固定 | 记录组 | 重入 `run finish`（`_pending_persist`，不需重新决定） | HEAD 记录 `action.state=done`；记录组完整；`persisted=true` |
| `stop`（收工处置） | `cli.cmd_stop` → `tasks.stop_work` | `commit`/`keep`/`reverse`/`transfer` 逐条决定 | `task.handoff.wip`（决定与路径） | 分组提交；任务暂停；保留路径留在工作树 | 暂停/去向记录与提交同批 | 提交组（锁外 git）→ 记录 | 提交组已提交 | 记录中的 WIP 去向 | 重入 `stop`（幂等）或 `task-resume` | 提交组在 HEAD；keep 路径仍在工作树；WIP 去向与决定一致 |

## 3. 十二条业务不变量 → 场景 → 证据等级

实测环境（2026-12-14，冻结候选 = 源码树 dev 部署）：

- `python3 scripts/tests/wf_acceptance/run.py` → **62/62 通过，exit 0**
- `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` → **2993 例 OK（skipped 43），exit 0**
- `--deploy release`（0.0.79 对照组）：`J01`–`J07` 全部**红**（见 §6.3、§7）

| 不变量 | 真实消费点 | 触发 | 预期业务结果 | 合法出口 | 场景 | 证据等级 | 实测 |
|---|---|---|---|---|---|---|---|
| I01 明确选择的对象不被判成未选择 | `protocol.next_for_task`/`next_for_run` | `status`、`status --short`、`gate` 带显式对象 | `facts` 与对象一致，`next` 指向该对象位置入口 | 位置表入口 | C01、D01、M07 | E1 | 通过 |
| I02 同一事实下各视图结论一致 | `protocol.run_view`/`next_for_run` + `settlement_facts` | 进行中/归档待提交/不可核实/实例内任务 | 同一结论（允许粒度不同），同一对象 `next` 不互相矛盾 | 同一恢复/推进动作 | C01、M08、M09、**F04**、**G01**、**G02**、**G06**、**J03**、**J06** | E1 | 通过 |
| I03 入口接受的业务输入必须被实际消费 | `resolve_input_ref` 的 `problem` 分支 + `DRAFT_CONFLICTS` | `task-check`/`task-approve`/`run create` 各种输入组合 | 要么消费并保留，要么在生产阶段拒绝并给正确写法 | `WF_USAGE_INVALID`/`WF_PATH_INVALID`/`WF_RECORD_INVALID` + `exit`/`next` | M03、M03B、M04、S18、S19、**F02**、**F02B**、**F03** | E1 | 通过 |
| I04 已声明输入一致解析并进入检查有效性 | `verification_input_paths`/`verification_inputs_digest` | Check 通过后改输入；prepare 后改输入 | 旧 Check 失效、归档被拒；恢复原字节后重新成立 | `WF_CHECK_STALE`/恢复后 `archive` | M01、M02、M03B、**F01**、**F02B**、**F03**、**F03B** | E1 | 通过 |
| I05 一次性 Check 与两段式等效 | `check.cmd_task_check` 的 prepare/finalize 分支 | 一次 Check vs `--prepare`+`--finalize` | 相同业务事实下最终结论一致 | 同一收工/重检出口 | S19、A01、M04 | E1 | 通过 |
| I06 满足复用条件不重复审查 | `gates.review_binding` | 重跑 Check / 采纳后重跑 | 不要求重新 `review-launch` | `wf-finish`/`archive` | A01、M04、**M18** | E1 | 通过 |
| I07 采纳不因组合/重跑/换会话丢失 | `gates.adopted_finding_ids` + Check 采纳落盘 | 采纳 + 一次性/两段式、重跑 Check | 采纳记录落盘、C4 成立 | 收工 | A01、M04、**A01 的 M05 扩展** | E1 | 通过 |
| I08 终态/待提交/不可核实必须区分 | `settlement_facts`（三态 + `resume`） | `status`/`gate`/`ready`/`advance` | 分别表达，不合并成 terminal 布尔；续做入口按原操作类型；不可核实只给诊断入口 | 续做 `archive` / 续做 `task-abandon` / `run terminate` / `inspect` | M09、S16、S13、**F04**、**F05**、**G06**、**J03**、**J06**、**J07** | E1 | 通过 |
| I09 中断/失败重试不丢成果、不重复提交 | `tasks._commit_paths` 精确路径幂等 + `archive_persisted` + `_restore_index` 回读 | 归档提交失败（业务段/记录段）、`git add` 失败、索引恢复 | 恰好追加记录组提交，业务提交不重复；索引回到操作前 | `WF_PERSISTENCE_FAILED` + 阶段事实 | S16、M09、M11、S09、S17、**F04**、**F05**、**G04**、**J02**、**J05** | E1 | 通过 |
| I10 实例推进复用子任务实际完成语义 | `runs.advance` 的 `settlement_facts` 分支 + `_archive_next(kept_run, terminal)` | 子任务已归档/Check 失效/记录待提交/异常归档 | 正常→satisfied 并推进；待提交→可恢复；异常→终止（不要求 advance） | `run advance`/`archive`/`task-check`/`run terminate` | M08、M09、S15、S20、**F04**、**G05**、**J04** | E1 | 通过 |
| I11 推荐下一步存在入口且可执行 | 各入口 `next_`（`protocol.*`/`cli.*`） | 每步照 `next` 执行 | 入口可调用、产生预期推进；预览与正式同判据 | — | 全部 62 场景（每步 next 即下一调用） | E1 | 通过 |
| I12 charter T4 / 人裁 / 验证 / 审查 / 提交与外发授权 / 工作保护 | `gates.evaluate_cli`、`scope`/`authorize`、`review_*` | 发起审查、归档提交、`stop`/`--keep`、并行改动 | 人裁与授权边界不被机器替代 | `WF_COMMIT_NOT_AUTHORIZED`/`WF_WIP_UNRESOLVED`/`WF_EXPORT_UNRESOLVED` 等 | S05、S18、S11、S13、S17、**S10 的 M14 扩展** | E1 | 通过 |

## 4. 输入引用责任表（§四.A；2026-12-13 实测口径）

| 引用 | 来源声明位 | 适用对象 | 解析来源对象 | 取真实产物 | 核适用性/顺序/就绪 | 进验证证据 | 输入变化的影响 | 合法略过/替代 | 不可核实 | 公开入口正/反例 |
|---|---|---|---|---|---|---|---|---|---|---|
| `from: project` | 验证 `input_refs` | 普通任务 + 实例任务 | `paths.normalize` | 项目相对文件 | `resolve_input_ref` | `verification_input_paths` → `verification_inputs_digest`；manual 决定另绑 `inputs_digest` | C1 失效、归档 `WF_CHECK_STALE`；manual 旧决定 `not_run` | 不适用 | 绝对路径/逃逸 → `WF_PATH_INVALID` | 正 `M01`、`G03`；反 `M03`、`G03` |
| `from: secret_ref` | 验证 `input_refs` | 普通 + 实例 | 只存引用（provider/name） | **不读取** | `resolve_input_ref` | 不进摘要（秘密边界） | 无（不冒充输入身份） | 不适用 | 缺通道由宿主报告 | 反 `M03`（普通任务用 `from=input/step/action` 被拒）；值通道属宿主能力，见 §8 |
| `from: input`（type=path） | 验证 `input_refs` | 实例任务 | `run.inputs` | 项目相对文件 | 定义声明类型 + 非空 | 同上 | 同上 | 不适用 | 名字未声明 → `WF_USAGE_INVALID`；值为空 → `WF_RECORD_INVALID` | 正 `M03B` |
| `from: input`（type=artifact_ref） | 验证 `input_refs` | 实例任务 | 值的引用对象（`project`/`step`）递归解析 | 嵌套引用解析出的真实文件 | 同一条 `resolve_input_ref`（`phase` 决定是否核动作结果） | 同上 | 同上 | 嵌套 `step` 支持替代 | 值不是引用对象 → `WF_RECORD_INVALID` | 正 `F03`（→project）、`F03B`（→step）；反 `F03`（字符串值在创建入口被拒） |
| `from: input`（type=text） | 步骤/动作 `inputs` | 实例任务 | `run.inputs` 文本值 | 无（非文件） | `runs.input_value_problems` 核形状（字符串） | 不进摘要（不是文件输入） | 无（由 AI 阅读） | 不适用 | 未声明 → `WF_USAGE_INVALID`；写成对象 → 创建入口拒绝并点名 "text input must be a string" | 正 `F03`（完整实例链上被接受、不阻断）；反 `F03`（对象形状被拒） |
| `from: step` | 步骤 `inputs` / 验证 `input_refs` | 实例任务 | 定义快照 + `run.step_results` | 前序步骤产物（`delivery` 字面路径 / `step_artifact` 实例落点） | 步骤存在、**严格早于**消费方、声明了该产物；结果 `satisfied`，或 `skipped` + 为该消费方声明的 `replacement`/`unused`（两者都放行） | `verification_inputs_digest`（验证引用时）；步骤输入另由 `_require_upstream_outputs` 在建任务时核 | C1 失效、归档被拒（与 `from: project` 同效） | `skipped` + `skip.downstream` 的 `replacement`/`unused` | 不存在/自引用/后续步骤/未声明产物 → `WF_USAGE_INVALID`；无 satisfied 结果且无已确认映射 → `WF_DEPENDENCY_UNMET` | 正 `F01`（与 `from: project` 等价对照）、`F02B`（`replacement` 与 `unused` 两条公开链）、`F03B`；`step→step_artifact` 由 `F02B` 覆盖；反 `F02`（s0 / 自引用 / 未声明产物）；机制回归 `test_skipped_upstream_uses_the_declared_replacement` |
| `from: action` | 动作 `inputs` / 验证 `input_refs` | 实例任务 | 任务契约 `execution.actions` + 定义产物声明 | 本任务前序动作产物 | 动作存在、声明了该产物；`done`（或 `waived` + 已确认替代）；规划期只核声明面 | `verification_inputs_digest`（验证引用时） | C1 失效、归档被拒 | `waived` + `skip.downstream` | 不存在/未声明产物 → `WF_USAGE_INVALID`；`pending`/无替代 → `WF_DEPENDENCY_UNMET` | 正 `F02`（动作产物被消费 + 内容变化让 C1 失效）、`F02B`（动作级 `waived` + 动作自己的 `skip.downstream.replacement`）；反 `F02`（`action: missing`）；机制回归 `test_unknown_action_and_pending_result` |

**等效性**：同一份真实文件用不同合法引用描述时，失效结果必须一致（`F01` 用 `from=step` 与
`from=project` 同一 `tests/test_calc.py` 对照；`F03` 用 `input→path` 与 `input→artifact_ref→project`
对照；`F02` 用 `from=action` 的产物文件变化对照）。不允许通过取消引用类型或要求重复声明 `project`
路径来规避。**人工决定**只绑定它**自己声明的**输入身份（`G03`）：无关输入变化不触发重复确认。

## 5. 组合覆盖对照（§五 的 M01–M19 + §四.A/§七.6 + G01–G06）

| 组合 | 场景 | 证据等级 | 本轮实测 | 说明 |
|---|---|---|---|---|
| M01 普通任务 × 非空验证输入 × Check 后输入变化 | `M01` | E1 | 通过 | 相对路径输入失效与恢复闭环 |
| M02 非空输入 × prepare/finalize × 输入变化 | `M02` | E1 | 通过 | 定稿按当前输入重算锚点 |
| M03 非法/不适用引用 × 批准 × 实际消费 | `M03` | E1 | 通过 | 绝对路径与无实例上下文 `from` 在批准前被拒 |
| M04 复杂 × 审查 pass × 采纳 × 两段式 Check | `M04` | E1 | 通过 | `--prepare` 拒收采纳、定稿一批生效 |
| M05 审查 pass × 采纳后同内容复检 × **重新发现对象后继续归档** | `A01` | E1 | 通过 | A01 采纳后 `status`（无绑定）重新发现该任务并归档；`pending_records` 为空 |
| M06 blocking × 修复 × 重查 × 新轮 × 关闭归档 | `S07` | E1 | 通过 | 既有 |
| M07 实例刚创建 × 无子任务 × 查询与接续 | `M07` | E1 | 通过 | 既有 |
| M08 实例子任务 × Check 失效 × 状态查询 | `M08` | E1 | 通过 | 两视图 `next` 同文 |
| M09 实例子任务 × 正常终态 × 记录提交失败 × 重试 | `M09` | E1 | 通过 | 三视图一致、advance 可恢复 |
| M10 实例子任务 × 异常终态 × 记录提交失败 × 恢复 × 实例按正确出口处置 | **`F04`**、**`G05`** | E1 | 通过 | 放弃 → 记录段失败 → 四视图同指 `task-abandon` → 只带任务 id 续做 → `run advance` 给终止出口（不再推荐已归档对象不接受的替换）→ `run terminate` 真实执行到完整持久化 |
| M11 普通任务 × 业务提交失败 × 记录提交失败 × 分阶段恢复 | `M11` | E1 | 通过 | 恰好两次提交 |
| M12 跨会话恢复 × 已归档但持久化未完成（**丢弃旧上下文**） | **`F05`** | E1 | 通过 | `status`/`status --short`/`ready` 均发现 `pending_records`，只带任务 id 续做 |
| M13 修改范围变化 × task-replan × 重新批准 × 再开工 × 归档 | **`M13`** | E1 | 通过 | 真跑 `task-replan --draft` → 改 PRD（新增触碰路径与 v2 验收）→ 重新批准 → 重新开工 → Check → 归档并提交新路径 |
| M14 单点扩面 × 无关改动 × 提交授权（同一工作区） | `S10` | E1 | 通过 | 同一工作区放无关未跟踪改动：扩面确认后提交交付路径，无关改动不被带上且仍在工作树 |
| M15 Check 完成后再改相关 spec/基线 × 重新检查 | `S14` | E1 | 通过 | Check 后追加规则正文 → C1=false、归档 `WF_CHECK_STALE` → 重检 → 归档 |
| M16 保留 WIP 在暂停期间实际发生内容变化 | `S17`（本轮改写） | E1 | 通过 | `stop` 的 keep 承诺按完整提交区间核对；归档草稿明确列出保留草稿；不接手被拒、明确接手后恰提交一次且 HEAD 为暂停期间真实字节 |
| M17 已有成果复用 × 无关工作区改动（同一工作区） | `S19` | E1 | 通过 | 复用 `--reuse` + 同工作区无关未跟踪改动：复用成立、无关改动不被提交且仍在 |
| M18 审查已发起未判定 × 同内容复检 × 换操作上下文继续原轮 × 归档 | **`M18`** | E1 | 通过 | launch→import→同内容 `task-check`（仍 `round=1`、无 `WF_REVIEW*` 阻断）→ 新进程只带 `--task` 判定原轮 → 归档 |
| M19 §七.6 完整多步骤业务工作流 | **`M19`** | E1 | 通过 | 同一实例两步：非空验证输入 → 上游产物 → 复杂审查 → 失败修正 → 采纳重检 → 两次安全归档 → `run finish` 结案 |
| **G01 父实例终止 × 子任务记录段失败 × 连续失败 × 恢复** | **`G01`** | E1 | 通过 | 父声称持久化时子记录必须在 HEAD；只带任务 id 续做；重入原计划后父/子同时入库、不重复提交；正对照、空实例、多任务实例 |
| **G02 替换切换游标 × 旧任务记录段失败** | **`G02`** | E1 | 通过 | 游标已指向继任者时旧任务 `pending_records` 仍可发现并续做；继任者只建立一次；旧任务不恢复业务写入 |
| **G03 manual 验证 × 声明输入 × 旧决定重放** | **`G03`** | E1 | 通过 | 输入不变可复用；变化/缺失不可重放；无关变化不误伤；新决定可完成 |
| **G04 提交失败 × 索引恢复** | **`G04`** | E1 | 通过 | 新增/已跟踪/删除/字面文件名/记录目录都回到操作前；以真实索引回读为准 |
| **G05 已归档对象 × 替换推荐** | **`G05`** | E1 | 通过 | next/预览/正式同判据；合法 `run terminate` 执行到完整持久化 |
| **G06 浅克隆 × 历史下界不可达** | **`G06`** | E1 | 通过 | 能证明已持久化时不报待提交；完整历史副本结论一致 |

### 5.1 H01–H06 组合覆盖（2026-12-14）

| 组合 | 场景 | 证据等级 | 本轮实测 | 说明 |
|---|---|---|---|---|
| H01 普通归档 × 业务已提交 × 目录移动前中断 × 续做 | `H01` | E1 | 通过 | `WF_TARGET_COLLISION` 后 `status`/`gate`/`status.pending_records` 同指 `archive`；续做先移动再提交、业务提交不重复；损坏记录反例被 `WF_RECORD_INVALID` 拒且恢复原文后可续做 |
| H02 替换 × 旧任务记录段失败 × 继任者完成 × 实例结案 | `H02` | E1 | 通过 | 旧任务不要求 normal；`persisted=true` 时旧记录必须在 HEAD；两条恢复路径（先恢复 / finish 自愈）都成立；多次替换与无故障对照 |
| H03 终止 × 子记录未闭合 × 六个入口 | `H03` | E1 | 通过 | `status --run`/`gate --run`/`ready`/`run finish`/`run terminate`/`status --task` 同结论；不改变终止方式；补齐后重入无新提交 |
| H04 终态实例记录未闭合 × 跨会话发现 | `H04` | E1 | 通过 | 未授权 / 提交失败 / 父记录提交失败三种情形都被 `status`/`status --short`/`ready` 列出并给可执行续做；在途实例与已完整持久化实例都不被误列 |
| H05 用户定义源 × 记录组 | `H05` | E1 | 通过 | 草稿与实际提交同一组；定义源入库后干净克隆可 `definition validate` 并开新实例；创建后的独立修改与未授权修改都不被静默提交 |
| H06 替换关系 × 下一步 | `H06` | E1 | 通过 | 替换后四视图 + `run advance` 不推荐终止；直接放弃才指向终止；返工中指向 R；实例结束后指向继任者/下一对象 |

### 5.2 J01–J07 组合覆盖（2026-12-14）

> 历史轮（0.0.79）。该轮的 `J02` 只构造了 `HEAD=v1 / Index=v2 / 工作树=v1`（HEAD 与工作树相同），
> 没有真正覆盖“三份内容互不相同 / HEAD 尚无该路径 / 已暂存删除”；这三条后来由 §12.3 的 `K03A`–`K03F`
> 补齐并被运行时修复（§13、§14、§15）。读本节时不要把 `J02` 的描述当作三形态的覆盖证据。

| 组合 | 场景 | 证据等级 | 本轮实测 | 说明 |
|---|---|---|---|---|
| J01 记录组失败 × 用户改定义源 × 仅凭 id 重入 | `J01` | E1 | 通过 | 漂移源排除在有效组外、旧决定不能扩大覆盖、未跟踪/已跟踪两种起点、首次结案前漂移的合法排除、无漂移恢复 |
| J02 正常结案 × 定义源 HEAD/Index/工作树三份不同 × 无关暂存 | `J02` | E1 | 通过 | 索引条目与无关暂存原样保留；提交不含无差异定义源；未跟踪源仍入库；失败分支索引不变 |
| J03 终止 × 子任务记录未入库 × 干净克隆 × 六个入口 | `J03` | E1 | 通过 | 缺失=`missing`（不是 `in_flight`）、`complete=false`、三个发现入口、`inspect` 诊断；原目录补齐后再次克隆完整；真实在途对照 |
| J04 已归档任务 × 实例暂停/恢复 × 正常 advance | `J04` | E1 | 通过 | 归档文件摘要/HEAD 不变、advance 不要求重新归档、不产生提交；活动任务与单独暂停对照 |
| J05 首次/后补/连续失败授权 × 仅凭 id 重入 | `J05` | E1 | 通过 | 后补授权在第二次失败后保留；连续失败同阶段；保留授权不覆盖失败后的内容变化 |
| J06 keep 终止 × 任务独立接续 × 记录段失败 | `J06` | E1 | 通过 | 实例 `complete` 保持 true、重入不补交；任务轴发现并续做；实例记录字节不变 |
| J07 异常终止 × 只授权实例 JSON × 补授权 × 克隆 × 存量半份记录 | `J07` | E1 | 通过 | 回执有 `facts.records`、不提交半份组、缺件/缺授权分开；补全后同批入库；升级后可发现并收口 0.0.79 存量状态 |
| J08 归档记录段失败 × 记录组内容被改 × 续做 | `J08` | E1 | 通过 | 内容身份绑定后变化被 `WF_RECORD_INVALID` 拒并给 `inspect`；恢复原字节后可续做；无变化续做正常 |
| J09 0.0.79 旧实例（无结案快照）× 保留任务独立接续 | `J09` | E1 | 通过 | 旧记录按 `task_dispositions`/`archived_at` 推断边界并标记 `closing_objects_missing`；独立接续不回写旧实例；任务轴自己续做 |

## 6. F01–F05 专项（0.0.76 轮，历史证据，结论随 0.0.77 发布继承）

> 本节记录 0.0.76 轮（HEAD `3df2aaeb`）的复现、根因与修复。0.0.77 已包含这些修复；
> 本轮在其上重新跑了同一批场景（dev 49/49、release 对照组 F 系列仍红），未改变这些结论。

| 问题 | 复现链（公开入口） | 0.0.76 实测 | 根因（业务责任缺口） | 修复（权威实现 → 消费者） | 修复后实测 | 正对照 |
|---|---|---|---|---|---|---|
| **F01** 前序步骤产物不参与旧 Check 有效性 | 两步实例：s1 `delivery cases=tests/test_calc.py` 归档 → s2 验证 `input_refs [{from:step,s1,cases}]` → Check pass → 改该测试文件 → 真实 `python3 -m unittest` exit 1 → `status --task`/`--short`/`--run`/`archive --draft`/正式 `archive` | 真实 exit=1，但 `C1_check_valid=true`、`verification_inputs` 无变化记录、`archive` 返回 `WF_OK`/`terminal=normal`；同一文件改 `from:project` 才 `C1=false`+`WF_CHECK_STALE` | `resolve_input_ref` 把 `step`/`action` 整体判为"由步骤契约核"，既不解析真实产物也不进 `verification_inputs_digest`；`task_step_artifact_paths` 只覆盖**当前步骤自身**的 `step_artifact`，不含前序 `delivery`/`step_artifact` | `check._ref_source_context` + `_resolve_step_ref`：按定义快照与 `run.step_results` 解析真实产物并登记为 `local` 输入 → `verification_input_paths`/`verification_inputs_digest`/`declared_input_problems` 同一判据 | `C1=false`、`archive` 拒 `WF_CHECK_STALE`、`status --run` 指向重检；恢复原字节后 `C1=true` 并正常归档 | `F01` 同场景 `from=project` 分支；`F03B`（`artifact_ref→step`） |
| **F02** 不存在的步骤/动作引用仍能正常归档 | 单步实例（无动作）：验证 `input_refs` 分别用 `{from:step,step:s0}`、`{from:action,action:missing}`、自引用 `{from:step,step:s1}`、未声明产物 `output:report` → approve/start/check/archive | 四种都 `task-approve`→`task-start`→`task-check`→`archive` 全绿（`terminal=normal`） | 批准期 `input_ref_problems` 只核形状与实例上下文，不核声明对象存在性/顺序/产物；消费期也没有第二道核对 | `check._resolve_step_ref`/`_resolve_action_ref`（`phase="plan"` 只核声明面）← `tasks._reject_unconsumable_input_refs` 传入 `ctx`/`task` | 批准草稿即 `WF_USAGE_INVALID`，`problems` 逐条给 `reason`/`fix`（含"现有：s1"/"本步骤没有动作"），`next` 指向修正写法 | `F02` 的 `from: action` 正对照（合法动作产物可消费、内容变化让 C1 失效）；`F01`/`F03B` 的合法 `from: step`；`F02B` 的合法略过 + `replacement`/`unused`（含动作级 `waived`） |
| **F03** `artifact_ref` 合法声明进入无法满足的循环 | 定义 `spec_path: artifact_ref` → 创建输入 `{from:project,path:tests/test_calc.py}` → validate/create/approve/start 全绿 → `task-check` | `task-check` 返回 `WF_VERIFICATION_UNREADY`，`reason="instance input spec_path is declared as a path but has no value"`（值其实是引用对象）；把创建输入改成字符串，`run create` 又拒 | `resolve_input_ref` 的 `from: input` 分支把 `path` 与 `artifact_ref` 共用"值必须是字符串"的假设；创建入口（`runs.input_value_problems`）却要求引用对象 | `resolve_input_ref` 的 `from: input` 分支按声明类型分流：`artifact_ref` 的值作为引用对象递归解析（`project`/`step`），`path` 保持字符串语义 | `task-check` `WF_OK`/`finish`；改被引用文件 → `C1=false`；恢复 → 归档 `normal`；字符串值仍在创建入口被拒（`WF_SEMANTIC_DECISION` + `problems` 点名形状） | `F03` 的 `input→path` 对照；`F03B` 的 `artifact_ref→step` |
| **F04** 异常归档记录段失败，恢复导航错误 | 实例子任务 → 批准/开工/实施/Check → 人 `task-abandon --draft` + 逐项 `retain` → 注入"只让 `.wf/tasks/archive/**` 提交失败"的 pre-commit hook → 重入 | `task-abandon` 正确报 `WF_PERSISTENCE_FAILED stage=abandon.record`，但 `status --task`/`gate --task`/`status --run`/`gate --run` 全指 `archive`（照做 → `finish decision required`）；`run advance` 报"任务已异常归档…run terminate"；恢复提交后 `task-abandon` 成功但 next 要求 `run advance`，而 advance 立刻以 `terminal=abnormal` 拒绝 | ①`archive_pending_next` 只按 `pending_record=True` 统一给 `archive`；②`_archive_next(kept_run)` 不看终态；③`runs.advance` 的"待提交"分支要求 `not abnormal`，异常+待提交掉进"已异常归档"分支；④`run_view` 只投影 `pending_record` 布尔，没有续做入口；⑤`_apply_abandon` 的 retain 只认 `path` 键，而草稿骨架给的是 `object`（照骨架填写被 `WF_WORKSPACE_UNRESOLVED` 挡住） | `tasks._settlement_resume` → `settlement_facts.resume`（原操作类型）；`cli.archive_pending_next`/`gates.evaluate_cli`/`protocol.run_view`/`next_for_run`/`runs.advance` 全部读它；`_archive_next(kept_run, terminal)`；`cmd_archive` 对 `terminal=abnormal` 明确拒绝并指回 `task-abandon`；`task-abandon`/`archive` 的续做不需要决定文件（授权在记录里）；`_apply_abandon` 的 retain 接受 `object`（并回填 `path`） | 四视图同指 `task-abandon --task <id>`；`archive` 返回 `WF_BINDING_MISMATCH` 并点名原操作；只带任务 id 重入 `task-abandon` → `WF_OK`/`abnormal`，next 指向 `run terminate`；`run advance` 停在 `WF_SEMANTIC_DECISION` 并给终止出口；`run terminate --preview` 可达且如实列出该任务已 `archived`/`abnormal` | `F04` 全程（含 retain 按草稿形状） |
| **F05** 独立任务待提交时新会话无法发现恢复对象 | 普通任务 Check pass → 注入记录段失败 → `archive` 报 `WF_PERSISTENCE_FAILED stage=archive.record`（业务提交已落地）→ 丢弃任务 id 与旧上下文，只用项目根 | `status`/`status --short`/`status --deep`/`ready` 都不列出该任务（`active_tasks=[]`，`ready` 说"没有可直接接续的对象：用 task-new 建新对象"）；只有预先知道 id 才能恢复 | 发现面只列"活动任务"（`status != archived`），待提交记录组的任务已终态因此完全不可见；`inspect` 虽在治理问题里报出归档路径，但正常接续流程不指向它 | `tasks.pending_record_tasks`（一个 `git status` 事实筛候选 + 仅对候选算 `settlement_facts`，不扫历史提交）→ `cli.cmd_status`（无显式对象时 `facts.pending_records`）、`cli.cmd_ready`、`cli.pending_records_next`；`archive --task <id>` 在已终态时不需要决定文件 | 四个入口都给出 `pending_records`（`state=pending`、`terminal=normal`、`resume.command`）并把 `next` 指向续做；只带任务 id 的 `archive` → `persisted=true`/`resumed_commit=true`；之后 `pending_records=[]` 且 next 回到"选择对象"；期间 `task-new` 不被阻断 | `F05` 全程（含"不阻断不相关新任务"与恢复后清空） |

## 6.1 G01–G06 / T01 专项：复现、根因、修复后结果（2026-12-13，基线 0.0.77）

**修复前证据**：0.0.77 源码树 dev 部署（与发行树逐字节一致），真实临时项目 + 部署后的公开 CLI，
未改内部记录。每条都记录了**触发失败的断言**，而不是只看退出码。

| 问题 | 复现链（公开入口） | 0.0.77 实测（失败断言） | 根因（业务责任缺口） | 修复（权威实现 → 消费者） | 修复后实测 | 正对照 / 独立事实 |
|---|---|---|---|---|---|---|
| **G01** 终止内部子记录失败，父实例错误完成 | 实例 → advance 生成 T → `run terminate --preview` → 放弃计划 → hook 只拦 `.wf/tasks/archive/**` → `run terminate --plan` → 连续第二次带提交授权 → 解除故障 → `status`/`ready`/`status --task`/`status --run` → `task-abandon --task T` → 重入原计划 + 提交授权 | 首次报 `stage=abandon.record`；第二次返回 `WF_OK/persisted=true`，但断言「父实例声称已完成时子任务记录必须在 HEAD」失败：T 的 `task.json`/`prd.md` 只在索引、不在 HEAD，`pending_records` 仍含 T，`task-abandon` 被 "instance is being closed" 冻结 | `run terminate` 的完成条件只看父记录组；已归档子任务被当作 `already_archived` 跳过，未核对子记录组；`write_scope` 的结案冻结没有为"补记录组"留续做入口 | `runs._archived_task_settlements`/`_resume_child_records` + `tasks.resume_archived_record_group`（父/子共用）；终态已落而子记录未闭合的存量状态在重入时只续做子记录；`protocol.run_view.pending_task_records`；`tasks._resume_allowed` + `write_scope(resume=...)` | 第二次终止若仍失败则如实 `WF_PERSISTENCE_FAILED`（`stage=terminate.child_record`）；`task-abandon` 可续做；重入原计划后父/子记录同时入库、`pending_records=[]`、再次终止不产生新提交 | 独立核对：`git cat-file -e HEAD:<record>/task.json`、`git diff --cached --name-only`、`git status --porcelain`、`git rev-list` 区间；正对照（无故障一次完成）、空实例（空计划）、多任务实例（s1 已归档 + s2 记录失败） |
| **G02** 替换切换游标后旧记录无恢复入口 | 实例任务 T 批准/开工 → `task-replace` 建立继任者 S → hook 只拦归档记录提交 → `task-replace` 失败 → `status --run` 确认游标 S → `status` 发现 T 的 `pending_records` → `task-abandon --task T` | `task-abandon --task T` 被 `WF_BINDING_MISMATCH` 拒（`instance cursor is not on this task`）；`task-replace --task T` 同样被拒；T 的归档记录不在 HEAD | `write_scope` 把"补已授权记录组"与"重新获得普通业务写入"同一处理；`task-replace` 先改游标、再完成 T 的放弃，失败后没有原操作的续做入口 | `_resume_allowed`（只放行调用方声明的原操作：`task.abandon`/`task.archive`/`task.replace`）；`settlement.resume` 按原操作；`task-replace` 的意图续做对已归档 T 只补记录组；`_replace_applicability` 预览/正式共用 | `task-abandon --task T` → `WF_OK`；T 记录进 HEAD、记录目录无未提交差异；`pending_records=[]`；继任者只建立一次、旧任务不恢复业务写入（`task-start` 仍 `WF_BINDING_MISMATCH`） | 独立核对：`git cat-file -e HEAD:<record>/task.json`、`git status --porcelain -- <record>`、`run locate` 的 `task_map[].superseded_ids`、`status` 的 `active_tasks` 计数 |
| **G03** manual 验证旧决定在输入变化后重新证明通过 | 普通任务声明 manual 验证 + `input_refs [{from:project,path:README.md}]` → `task-check --decision-draft` → 人填 passed → 首次 Check → A 输入不变 / B 改 README / C 删 README / D 改无关文件 / E 人基于新输入重给决定 | B/C 使 C1=false，但原封不动重放最初决定仍 `WF_OK`/`acceptance=passed`；C 中同时返回 `verification_inputs.missing=["README.md"]` | `resolve_verifications` 对 manual 提前 `continue`；`_manual_command` 只绑 `content_digest`（交付内容），不绑声明的本地输入；缺失输入只对 argv 项生效 | `check.verification_input_identity`/`verification_input_digest` + `_manual_command` 的 `inputs_digest` 校验与 `declared_input_problems`；`tasks.cmd_task_check --decision-draft` 预填 `inputs_digest`；失败出口点名重出骨架 | A 可复用；B/C 旧决定 `WF_CHECK_FAILED`（`stale_inputs`/`input_problems` + 重出骨架出口）；C 恢复输入后新决定可完成；D 无关变化仍通过；E 新决定通过并归档 | 独立核对：首次 Check 的 `verification_inputs_digest` 与重放时的 `stale_inputs.current_inputs`、`verification_inputs.missing`；正对照 A/D/E |
| **G04** 索引恢复错误宣称已恢复 | 归档前放无关已暂存 `other.txt`；A 新增未跟踪 `docs/notes.md` + 业务提交失败；B 业务提交成功后记录目录提交失败；C 已跟踪修改 + 删除 + 字面文件名 `docs/[notes].md` | `index_restored=true`，但 `git diff --cached --name-only` 仍列出 `docs/notes.md`（A）或归档记录文件（B/C）；`index_restore_detail.removed` 也声称已移除 | `_restore_index` 对目录路径与 `:(literal)` pathspec 调 `update-index --force-remove`，静默不匹配却以退出码 0 被当成成功；快照以请求路径为键、目录未展开；`git add -f` 在快照之前改索引；`git add` 失败不恢复 | `_index_entries`（按实际索引条目、目录展开）、`_index_snapshot`（任何索引写入之前）、`_restore_index`（`update-index --index-info` 写回/删除 + 同范围回读核对）；`git add` 失败同样恢复 | 三种场景的 `git diff --cached --name-only` 都恰好是 `["other.txt"]`；新增/字面文件名回到未跟踪、删除与已跟踪修改保留在工作树；`index_restored` 与回读一致 | 独立核对：操作前后 `git diff --cached`、`git status --porcelain`、`git cat-file -e HEAD:<path>`、工作树字节；正对照：无关已暂存文件始终保留 |
| **G05** 已归档对象被推荐/预览为替换 | 实例任务 Check pass → `task-abandon`（retain）→ `task-abandon` 成功出口 / `status --task`/`--run` / `gate --task`/`--run` / `run advance` → `task-replace --preview` → 正式 `task-replace` → `run terminate --preview` → 正式终止 | 出口/next 推荐 `task-replace`；`task-replace --preview` 返回 `WF_OK`，正式执行返回 `WF_BINDING_MISMATCH`（archived object does not accept replace） | `_archive_next` 与 `runs.advance` 出口把替换当成异常归档的恢复方式；`_replace_preview` 不跑正式入口的适用性判定 | `_archive_next`/`runs.advance`/`protocol.next_for_run` 移除替换推荐；`_replace_applicability` 预览与正式共用（已归档/挂起/暂停/无 `touch_paths`）；已登记意图的续做例外 | 四视图与 `run advance` 出口不再出现替换；`task-replace --preview` 与正式同码拒绝；`run terminate` 真实执行到实例与任务记录都持久化、`pending_records=[]` | 独立核对：`git cat-file -e HEAD:<run record>`/`<task record>`、`git status --porcelain`、`run locate` 的终态 |
| **G06** 历史不可核实被误判为明确未提交 | 普通任务正常归档（记录在 HEAD）→ `git clone --depth 1 file://…` → 按被测部署模式安装运行时 → `status --task` / `gate --task` / `archive --task` / `status`；另建完整历史副本对照 | `status`/`gate` 认为 `record_pending` 并要求 `archive`；执行 `archive` 返回 `WF_PERSISTENCE_FAILED`，再次 `status` 仍指向同一无效操作 | `archive_persisted` 只按 `action.head_before` 下界扫描；浅克隆下界不可达 → 误判"未提交"；`settlement_facts` 把"不可核实"折成 `pending_record` | `archive_persisted` 先做 HEAD 记录匹配 + 工作树差异的直接证明；`settlement_facts` 三态（`settled`/`pending`/`unverifiable`）；`pending_record_tasks` 的 `state=unverifiable` 不给 `resume`；`status`/`gate`/`ready`/`next_for_run` 只给 `inspect` 诊断 | 浅克隆里 `status`/`gate` 不要求重新归档、`archive --task` 返回 `WF_OK` 且 `persisted=true`、`pending_records=[]`；完整历史副本结论一致 | 独立核对：`git rev-list --count HEAD`=1、`git cat-file -e HEAD~1` 失败、`git cat-file -e HEAD:<record>/task.json` 成功；对照副本同一结论 |
| **T01** S17 实际提交了声称未提交的 WIP | `stop` 对 `scratch/notes.txt` 选 keep → 暂停期间改内容 → `task-resume` → Check → `archive --draft`/`--from-draft` | 原 S17 只用 `git log -1` 判断保留文件未提交，断言通过；但归档草稿的 `commit.subject` 已包含它、业务提交确实包含它、HEAD 中存在它，最后一条提交只是记录组 | **测试缺陷**（不是产品缺陷）：产品按人工授权提交（草稿就是授权范围），测试用最后一次提交推断全过程，制造假绿 | `S17` 改为分别表达 keep 与最终接手：草稿 subject 必须列出保留路径；移出提交面的反例必须 `WF_WIP_UNRESOLVED`；正例按完整提交区间核对 | 反例被拒且无新提交、草稿仍在工作树；正例恰好三次提交（stop + 业务 + 记录），保留文件恰被提交一次，`HEAD:<stray>` 等于暂停期间的真实字节，记录组不带它 | 独立核对：`git rev-list` 完整区间、每个提交的 `--name-only`、`git show HEAD:<stray>`、`git status --porcelain -- <stray>` |

## 6.2 H01–H06 专项：复现、根因、修复后结果（2026-12-14，基线 0.0.78）

**修复前证据**：`--deploy release`（0.0.78 发行树，与基线 HEAD 逐字节一致）上跑同一批新场景，
六条**全部红**，失败断言就是各自的业务缺陷：

| 场景 | 0.0.78 上的失败断言（原文摘录） |
|---|---|
| H01 | `status --task` 给「归档记录无法核实（record is not under the archive root）…不要重复 archive」 |
| H02 | `status --run` 给「…补齐后重入 `run terminate --run <id>` 核对」 |
| H03 | `facts.run.complete` 为 `None`（没有实例完整性事实），`run finish` 直接报已完成 |
| H04 | `facts.pending_instances` 为 `None`（实例记录组对发现入口不可见） |
| H05 | `run finish --draft` 的记录组只有 `[run.json, definition.md]`，缺 `.wf/user-workflows/demo-flow.md` |
| H06 | `status --run` 给「…补齐后重入 `run terminate --run <id>` 核对」 |

| 问题 | 根因（业务责任缺口） | 修复（权威实现 → 消费者） | 修复后实测 |
|---|---|---|---|
| **H01** 归档移动前中断被误判不可核实 | `archive_persisted` 把"记录目录仍在活动根"归入"记录既不在 HEAD、工作树也无差异"，于是合法中断点被报成 `WF_HISTORY_UNRESOLVED`；`cmd_archive` 对读不出的记录还给出"少给决定文件"的用法错误 | `archive_persisted` 新增可证明未提交的分支（`pending_move`）；`settlement_facts`/`_settlement_resume` 沿用原操作续做；`cmd_archive` 对损坏记录报 `WF_RECORD_INVALID` + `inspect`/`repair` 出口 | 续做先移动再提交记录组、`persisted=true`；业务提交恰一次；损坏记录被拒且不报任何持久化结论 |
| **H02** 实例完成条件漏掉被替换旧任务 | `run finish` 只枚举 `task_map`（已指向继任者），被替换的旧任务只留在 `superseded_ids`；记录组也不含子记录 | `runs.instance_settlement` 枚举"步骤任务 ∪ 被替换旧任务 ∪ 受控返工"；`run finish` 首检与 `_pending_persist` 都续做子记录并重新核对；`pending_task_records` 读同一投影 | `persisted=true` 时旧记录必在 HEAD；`finish` 可自行补齐或如实拒绝并点名 `task-abandon`；多次替换全覆盖 |
| **H03** 终态重入用父记录一条事实宣称完成 | `run finish` 的终态分支只看实例自身 JSON（`_run_persist_pending`），子记录未闭合也返回"已完成并持久化" | 终态分支先算 `instance_settlement`；未闭合时走 `_pending_persist`（按首次结案方式续做或拒绝换命令）；`_terminal_resume_result` 只在 `complete` 时给"已完成" | 六个入口同结论；终止方式不变；补齐后重入不产生新提交 |
| **H04** 终态实例记录组对发现入口不可见 | 发现面只有任务记录（`pending_record_tasks`），`.wf/workflow-runs/` 的未提交记录无人扫描 | `runs.pending_record_runs`（一个 git 事实筛候选 + `instance_settlement`）；`status`/`ready` 增 `pending_instances`；`pending_records_next` 合并两类；`closing.commit_grants` 让已授权提交的重入不需要决定文件 | 三种情形都被四个入口列出并给出可执行续做；在途与已完整实例不误列 |
| **H05** 用户定义源永远进不了记录组 | 记录组构造读 `definition.id`（记录里只有 `workflow_id`），拼出 `<run_id>.md`；且 `wanted` 组与 `required` 组不同源，定义源即使存在也不会被提交 | `runs.record_group` 唯一实现（草稿/首次提交/重入/核对同源），`definition_source_rel` 读 `workflow_id`；定义源只在**正常结束**且当前字节等于固定快照摘要时纳入，漂移只作事实 | 草稿列出定义源、实际提交同一组；克隆中可校验并开新实例；漂移与未授权修改都不被静默提交 |
| **H06** 下一步按 `terminal` 布尔推断"必须终止" | `_archive_next` 只分"实例是否在途 + 终态"，把被替换旧任务的异常归档当成"实例必须终止"；`next_for_run` 的子记录分支也固定写 `run terminate` | `_archive_next` 按关系分档（继任者 / 直接放弃 / 实例在途 / 实例已结束且记录未闭合）；`next_for_run` 的在途分支改为"续做后继续当前步骤"；`tasks.terminal_next` 接入 `status` 两个视图 | 替换后四视图与 `run advance` 不推荐终止；直接放弃才指向终止；返工/已结束各自可执行 |

**测试层处置（§五）**：`r31r34_tests` 是有效回归（0.0.78 上 R31 两断言红、修复后 10/10），不改预期；
`--representative` 在 0.0.78 上**从未产出过 repro bundle**——`repro/groups.json` 的 `identity` 组仍引用
信封身份退役时删除的 `envelope-cache-and-short`，选择阶段直接 `SELECT-ERROR`。同批去掉该悬空引用，
并把 `repro/baseline-apply-generated.py` 的 `source` 断言从"已是 `human:<来源>`"改为"必须是 `TODO human:`
占位"（与 2026-12-13 人签占位统一同契约；旧断言等于要求骨架可被照抄消费）。`instance-task-phases` 在
**未修改的 0.0.78 工作树**上同样红（`REPRO_ELIGIBLE` 不含它），属既有登记债，不随本轮修复。

## 6.3 J01–J07 专项：复现、根因、修复后结果（2026-12-14，基线 0.0.79）

**修复前证据**：`--deploy release`（0.0.79 发行树，与基线 HEAD 逐字节一致）上跑同一批新场景，
七条**全部红**，失败断言就是各自的业务缺陷：

| 场景 | 0.0.79 上的失败断言（原文摘录） |
|---|---|
| J01 | `不得把用户后续独立修改提交进历史（0.0.79 的错误提交）` |
| J02 | `用户的暂存内容必须原样保留（0.0.79 会清除）: 期望 '49d9ed30…'，实际 '6f445fda…'` |
| J03 | `必需子任务记录缺失时不得宣称完整完成（0.0.79 的 complete=true）: 期望 False，实际 True` |
| J04 | `实例暂停不得修改已归档任务记录（0.0.79 会写 paused）: 期望 '03e871b5…'，实际 'bf453876…'` |
| J05 | 第二次带完整授权后提交失败、解除故障后仅凭 id 重入：`实际 code=WF_OK … 待授权路径：<记录+快照+定义源全部>`（`closing.commit_grants` 为空） |
| J06 | `独立接续不得把已完整结束的实例改判为未完成: 期望 True，实际 False` |
| J07 | `授权不足的回执必须列出记录组（0.0.79 缺 facts.records）` |

| 问题 | 根因（业务责任缺口） | 修复（权威实现 → 消费者） | 修复后实测 |
|---|---|---|---|
| **J01** 记录组失败后定义源漂移被旧授权提交 | `record_group` 重入时按**路径**取已固定的组：`include_source=false` 只影响回显，`required` 仍含定义源路径，`_covered` 是路径级授权 → 实际提交工作树里的新字节 v2 | `record_group` 计算 `dropped`：固定后被改写的定义源从有效组排除；`_persist_run_records` 只提交有效组里的路径 | 定义源 v2 不进 HEAD、原样留在工作区；实例按排除后的组闭合；漂移前旧决定同样不能提交 v2；无漂移恢复仍把 v1 入库 |
| **J02** 正常结案清除用户原有暂存 | `_commit_paths` 对提交清单**无条件** `git add`：定义源工作树=v1、HEAD=v1、索引=v2 时，`git add` 把索引覆盖成 v1，尽管提交里没有该文件差异 | 新增 `tasks._head_satisfied`（HEAD 与工作树同字节）；`_commit_paths` 把满足的路径移出 `staging`/提交，`committed_now` 只报本次真正提交的内容 | 索引条目与无关暂存不变、HEAD 定义源仍 v1、提交不含该路径；未跟踪源与失败分支各有正对照 |
| **J03** 必需任务记录缺失被当成在途并宣称完成 | `_run_disposable_tasks` 用 `load_task(...) or {}` 把"记录不存在"折成空字典；`instance_settlement` 见 `status != archived` 即归 `in_flight`，而 `complete` 不把 in_flight 当阻断 → 干净克隆里幽灵在途、`complete=true` | 记录缺失保持 `None`；`instance_settlement` 新增 `missing` 状态（阻断完成、不给伪造续做命令）；`pending_record_runs` 同时扫描 HEAD 里的实例记录（干净克隆没有未提交差异也能发现）；`_settlement_resume_command` 对纯缺失给 `wf inspect` | 克隆里 `complete=false`、`in_flight` 不含幽灵、`cursor_task.unreadable=true`、`status`/`ready` 列出对象、`run advance`/`finish`/`terminate` 不宣称完成且给诊断；原目录 `task-abandon` 补齐后再次克隆完整 |
| **J04** 已归档任务被实例暂停/恢复重复修改 | `_reassert_current_task_pause`/`pause`/`_resume_current_task` 只判 `paused`，不判对象是否已归档 → 已入库的 `task.json` 被写脏，`advance` 因此要求重新归档，照做产生额外提交 | 新增 `runs._task_closed`（`status=archived` 或 `terminal`）：暂停/恢复/连带 keep 都跳过已归档任务；`_current_task_paused` 不再把归档对象说成暂停 | 归档文件摘要与 HEAD 不变、记录目录无差异、`advance` 正常推进且不产生提交；活动任务随实例暂停/恢复、单独暂停保持 |
| **J05** 后补授权在第二次提交失败后丢失 | 首次 finish 无授权时没写 `closing.commit_grants`；第二次带授权提交失败后回滚到**调用前的 run**（grants 仍为空），授权随内存丢失 | `_persist_run_records` 在提交之前把 `commit_grants`（旧 ∪ 新）写进 `closing`；失败回滚保留记录组与授权 | 第二次失败后仅凭 id 重入即可提交；连续两次失败停在同一阶段；保留的授权不覆盖失败后才发生的内容变化（与 J01 联合） |
| **J06** 独立接续反向影响已终止实例 | `instance_settlement` 用**当前**任务记录枚举责任对象：keep 任务后来被独立归档，就变成"未闭合子记录"，原实例 `complete` 由 true 变 false；重入 terminate 的 `_resume_child_records` 会补交它 | 结案时写 `closing.objects` 快照（对象/归档状态/记录摘要）；`instance_settlement` 只对快照里**已归档**的对象核记录组，结案时在途的对象进 `left_open`；`_resume_child_records` 用同一快照 | 实例保持完整、重入返回"已完成"且 HEAD 不变；任务轴自己发现并续做未提交记录；实例记录字节不变 |
| **J07** 异常终止的部分授权与干净克隆 | `_persist_run_records` 先写 done 再提交，缺件检查只对 finish 生效；只授权实例 JSON 时 HEAD 得到 done、快照缺失、`persisted=false`，回执又没有 `facts.records`；干净克隆没有未提交差异，发现面看不到 | 写 done **之前**核完整（缺件与未授权分开，`records`/`uncovered`/`missing_files` 都进回执）；`terminate` 回执补齐 `records`/`committed`/`missing_*`；发现面扫描 HEAD 记录；`run terminate` 的记录组在首次结案固定 | 授权不足时不提交半份组、回执列出记录组并点名未授权路径；补全后记录与快照同批入库、克隆完整；0.0.79 产生的存量半份记录在升级后可发现并收口 |

**测试层处置（§七）**：`instance-task-phases` 在 0.0.78 上只有旧 `task_gate` 预期失败，0.0.79 又新增"补交授权后未完成提交"与"action 未 done"两项。按当前契约修正（不改产品断言）：① 归档后的游标任务用 `gate --run` 的 `task_settlement` 核对任务 ID、`terminal=normal` 与真实 `persisted`（归档后不再重算归档前门禁缺口）；② 最终完整授权加入 `.wf/user-workflows/one-task.md`（记录组含用户定义源）；③ 夹具只提交定义源本身，让"只授权实例 JSON"仍是真正的授权不足反例。修正后 `--mode both` 1/1（green + 红模注入），并进入 `REPRO_ELIGIBLE`；`--group instance --group task` 由 11/12 变为 **12/12**。

## 6.4 三条原则落地轮：路径授权、缺失事实与历史责任（2026-12-14，基线 0.0.79）

**三条原则 → 实际判据 → 消费点**：

| 原则 | 实际判据 | 消费点 | 证据 |
|---|---|---|---|
| ① 原来的路径授权不能自动覆盖后来发生变化的内容 | 实例记录组：定义源漂移从有效组排除（`record_group.dropped`）、实例产物按记录摘要核（`_artifact_digest_changes`）、快照按定义摘要核；任务记录组：`archive_record_identity` 在提交前绑定，续做在**移动/写入之前**逐字节核对；旧记录用 `plan.artifacts` 基名核后采用 | `_persist_run_records`、`run finish --draft`、`resume_archived_record_group`、`_abandon_resume`、`runs._resume_child_records` | E1：`J01`、`J05`、`J08`、`H01`、`F04`、`G01`、`G02`；E3：`RecordIdentityTest` |
| ② 无法读取或缺失的必要事实不能折成无问题的空结果 | 记录缺失=`missing`、读取失败=`unverifiable`，都阻断完成并给 `inspect`；`gate` 的归档结算读不出报不可核实；`ready` 的缺失游标任务给 `cursor_task_missing`；`_run_disposable_tasks` 不再 `or {}` | `instance_settlement`、`pending_record_runs`、`gates.evaluate_cli`、`cli.cmd_ready`、`protocol.run_view`/`next_for_run` | E1：`J03`；E3：`GateArchivedSettlementUnreadableTest`、`SettlementFactsTest` |
| ③ 历史上存在关联的对象，不一定仍属于当前操作可以处理的对象 | 新记录：`closing.objects` 快照只覆盖结案时**已归档**的对象，在途对象 `left_open`；旧记录：`task_dispositions` 的 `keep` 与 `archived_at > closing.at` 推断；已归档对象不被实例暂停/恢复修改 | `instance_settlement`、`_legacy_task_left_open`、`_resume_child_records`、`pause`/`resume`/`_reassert_current_task_pause` | E1：`J04`、`J06`、`J09`；E3：`LegacyBoundaryTest` |

**修复前证据**（`--deploy release`，0.0.79）：

| 场景 | 0.0.79 上的失败断言（原文摘录） |
|---|---|
| J08 | 内容被改后 `archive --task` 仍返回 `WF_OK`、`archive_persisted.persisted=true`（路径授权自动覆盖了新内容） |
| J09 | `closing_objects_missing` 为 `None`；保留任务独立归档后原实例 `complete` 由 true 变 false，重入 `run terminate` 补交新记录 |

**修复后实测**：`J08`/`J09` 在 dev 候选上全绿；`H01`/`F04`/`G01`/`G02` 等旧记录续做路径在采用内容身份后仍全绿（旧记录按 `plan.artifacts` 核后可继续）；`r31r34_tests`/`r35r37_tests` 的"目录移回活动根再续做"用例在身份核对移到移动之前后全绿。

## 6.5 独立 dogfood 与公开面收口（2026-12-14，同一候选）

一个只许公开命令 + 部署后文档、禁止读作者仓库/`payload`/`analysis`/`scripts/tests` 的独立代理，在 dev 部署的真实临时项目上完成：bootstrap → 普通任务闭环；记录段失败 → 改 `prd.md` → 续做被拒 → 恢复原字节 → 续做成功；单步实例 → 终止保留 → 任务独立接续 → 记录段失败 → 实例仍完整、重入不补交 → 任务轴续做。三条原则均成立（`/tmp/wf-dogfood-wgz52o/report.md`）。

按"先复现、再改"处置 4 条公开面缺口（第 5 条为预期骨架，不改）：

| 观察 | 处置 | 证据 |
|---|---|---|
| `run terminate` 记录组授权的 `object_digest` 取值无文档（代理只能从 `instance-flow` 推断 `run:<id>`） | `wf help` 的 `field_notes.object_digest` 补 `run:<id>`；`instance-flow` 的 terminate 节补"`--decision` 的 commit 决定 / 空计划唯一通道 / 缺授权列出 `missing_records`/`uncovered`"；`quick-reference` 同批 | 帮助/文档校验全绿 |
| `WF_RECORD_INVALID`（内容身份变化）的 `next` 不点名 `inspect`，只有 `facts.exits` 提到 | `cmd_archive` 的 blocked 分支按 blocked facts 生成 next（含 `inspect` 时点名只读核对）；`J08` 断言收紧为 `next` 必须含 `inspect` | `J08` 通过；0.0.79 上仍红 |
| bootstrap 只有"人调用 `/wf-bootstrap`"，无宿主技能通道时没有 CLI 等价入口 | `quick-reference` 与 `wf-start` 补"等价 CLI 入口 `task-new --kind bootstrap`（仍由人发起）" | `validate-skills`/`validate-wf-docs` 全绿 |
| `status --run` 的 `run.complete=true` 与 `cursor_task_record_pending=true` 同时出现，输出未说明两者是不同轴 | `instance-flow` 明确：`complete` 是实例层完整性，`cursor_task_record_pending`/`pending_task_records` 是任务轴待提交记录；`J09` 增断言（两字段同真、next 指向任务自己的 `archive`） | `J09` 通过 |
| `run advance` 预填 PRD 的 `touch_paths=[]`/`__WF_REQUIRED__` | 预期骨架（文档已说明），不改 | — |

## 6.6 外部审查复核轮：质疑、核对与同根因收敛（2026-12-14）

输入是一份针对 **0.0.79** 的外部审查（P0-01/P0-02/P0-03、P1-01/P1-02/P1-03/P1-04）。按"先质疑、再对照当前源码与公开入口"复核：七条在 0.0.79 上均成立，在**当前候选**上已由 J01–J09 的同一判据覆盖（不是按审查条目加分支）。复核同时把同一根因在其它路径上的残留一并收口：

| 审查条目 | 当前候选的判据 | 证据 |
|---|---|---|
| P0-01 定义源漂移被旧授权提交 | `record_group.dropped` + 有效组只提交被授权且仍属本实例的内容 | `J01`（A–E 五组）；0.0.79 红 |
| P0-02 正常结案清除用户暂存 | `_head_satisfied`：已在 HEAD 满足的路径不暂存、不提交 | `J02`（HEAD/Index/WorkingTree 三份不同、无关暂存、失败分支）；0.0.79 红 |
| P0-03 克隆后缺失任务记录被判完整 | `_run_disposable_tasks` 保留 `None` → `instance_settlement` 的 `missing`（阻断完成、不进 `in_flight`）；发现面扫 HEAD | `J03`（终止变体 + 克隆）；`MissingSupersededTaskTest`（0.0.78 替换遗留形状，E3）；0.0.79 红 |
| P1-01 暂停/恢复改归档任务 | `_task_closed` 跳过已归档/终态对象 | `J04`；0.0.79 红 |
| P1-02 后补授权失败后丢失 | 提交前把旧∪新授权写入 `closing.commit_grants`，失败回滚保留 | `J05`（首次/后补/连续失败）；0.0.79 红 |
| P1-03 独立接续反向影响旧实例 | `closing.objects` 快照 + 旧记录 `task_dispositions`/`archived_at` 边界推断 | `J06`、`J09`；0.0.79 红 |
| P1-04 异常终止部分授权与发现 | 写 done 前核完整、缺件/缺授权分开、回执带 `records`、发现面扫 HEAD | `J07`；0.0.79 红 |

**同根因收敛（不是补丁）**：审查指出的"读不出被折成空结果"在完成/状态/恢复路径上还有 5 处，按同一原则改为显式缺失并给 `inspect`：`gate` 的当前步骤任务、启动探针的绑定实例/游标任务、`task-create` 意图续做（不得用空对象伪造创建成功）、替换预览的实例映射、`run advance` 的前序任务。纯投影/草稿读取保留容错（缺失等价于空事实，不产生完成/提交结论），避免把容错代码机械删光。

**矩阵 §8 修正**：外部审查证明 0.0.78 替换遗留缺失可由真实提交失败 + 正常克隆自然构造（本仓库发行树已是 0.0.79，无法用可用发行版经公开入口重放）；该形状现由 `MissingSupersededTaskTest`（E3）覆盖，同一 `missing` 分支由 `J03`（E1）覆盖，不再写成"必须手工改内部记录"。

## 7. 实际运行命令与真实退出码（冻结候选 · **历史，0.0.79 轮**）

```bash
# 1) 公开入口验收（真实临时项目 + dev 部署的公开 CLI）
python3 scripts/tests/wf_acceptance/run.py
# → 合计 64 个场景：64 通过 / 0 未通过    exit=0

# 2) 对照组：0.0.79 发行树（不得重建成新版本）
python3 scripts/tests/wf_acceptance/run.py --deploy release --only J01,J02,J03,J04,J05,J06,J07,J08,J09
# → 合计 9 个场景：0 通过 / 9 未通过（exit=1，失败断言见 §6.3/§6.4）

# 3) 机制/单元回归（不要与 1) 并发——共用模板缓存根）
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3005 tests … OK (skipped=43)      exit=0

# 4) 已确认受影响的历史回归
WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
# → 2 单元（r31r34 10/10、r35r37 9/9），ASSESS_FAIL=0，GATE-OK      exit=0

# 5) 代表性历史控制流程回归（代表套件 + f0/p5_spec + 代表 repro 组）
bash scripts/tests/wf_runtime/full/run_all.sh --representative
# → 52 单元（6 套件 + 2 流程 + 44 repro）fail=0，GATE-OK      exit=0

# 6) 实例/任务 repro 组
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
# → 12/12，fail=0，GATE-OK      exit=0

# 7) 修正过的历史 repro 区分力
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
# → 1/1（green + 红模注入），REPRO_ELIGIBLE=instance-task-phases，GATE-OK      exit=0

# 8) 文档/协议/资产一致性
python3 scripts/validate-wf-docs.py            # OK: wf docs consistent with CLI/help surface   exit=0
python3 scripts/wf-protocol-docs.py --check    # OK: 43 码 / 14 配置键 / 11 条转移                exit=0
python3 scripts/validate-wf-design.py          # OK：输入摘要 4/4；三率 100%                      exit=0
python3 scripts/check-wf-analysis.py           # OK：0 问题                                      exit=0
./scripts/validate-skills.sh                   # OK: validated 25 skill(s) + spec cross-check    exit=0
python3 scripts/check-doc-refs.py              # 0 problem(s)                                    exit=0

# 9) 发行树字节复现（**按预期红**：源码领先 0.0.79，未升版本）
/softwares/python/bin/python3 scripts/build-wf-release.py --verify
# → FAIL byte reproduction differs（runs/gates/tasks + wf-release.json）                        exit=1

# 10) 候选身份
sha256sum docs/workflows/wf/payload/lib/wflib/{gates,runs,tasks,cli,protocol}.py
```

## 8. 明确未覆盖 / 已声明边界（不得当作已通过）

| 项 | 现状 | 出口 |
|---|---|---|
| 记录"不可核实"的**公开构造**（记录目录缺失、历史被改写） | **E1** 覆盖"浅克隆下界不可达但记录在 HEAD"（`G06`）与"记录内容损坏不可读"（`H01` 反例：`WF_RECORD_INVALID` + 恢复原文后可续做）；"记录既不在 HEAD、工作树也无差异"的形态只有 E3（`SettlementFactsTest`/`PendingRecordDiscoveryTest`）与只读探针 | 构造该形态需要改写历史或手工删内部记录（本层禁止）；由 `inspect` 诊断 + repair 面处置 |
| 0.0.78 遗留的"替换后父记录已提交、旧任务记录缺失"公开构造 | 该形态由 0.0.78 发行版可自然构造（外部审查已用 0.0.78 实测）；本仓库发行树已是 0.0.79，`run finish` 会拒绝在子记录未闭合时提交父记录，因此**无法用可用发行版经公开入口重放**。证据分两层：同一 `missing` 分支由 `J03` 的终止变体（父记录已提交、子记录未入库 + 干净克隆）在 **E1** 覆盖；0.0.78 的替换记录形状由 `MissingSupersededTaskTest` 在 **E3** 构造（`task_map.superseded_ids` 点名的记录缺失 → `missing`、`complete=false`、不进 `in_flight`） | 若真实历史出现该形态：`status --run`/`status`/`ready` 按 `missing` 列出并只给 `inspect`；不得新建空对象或重执行业务补齐 |
| 旧任务记录没有 `archive_record_identity`（0.0.79 及更早） | 续做时用批准时的 `plan.artifacts` 按基名核可证明的规划产物；核过后补写身份（`adopted_legacy`）。若批准记录没有任何规划产物（极轻量任务），只能以 `task.json` 投影为基线采用——采用之前对其它文件的改动无法证明（E3：`RecordIdentityTest` 的采用/拒绝两例） | 由 `inspect` 只读核对归档目录；身份一旦采用，之后的续做按它严格核 |
| `closing_objects_missing` 的时间推断 | `closing.task_dispositions` 优先；没有条目时用 `archived_at > closing.at`。时间缺失/不可解析时**保守地按仍属责任**处理（可能报待提交/不可核实，不会误报完整） | 由 `inspect` 核对记录时间戳；新结案写 `closing.objects`，不再依赖推断 |
| `pending_record_runs` 的发现成本 | 干净的在途实例已跳过；**已终态**实例仍逐条做完整性投影（每实例约 2–3 个 git 子进程 + 每个已归档子对象一次结算）。实例很多的项目上 `status`/`ready` 有可感知开销（本轮未做大项目基准） | 后续可把 HEAD 记录与子记录改为 `git cat-file --batch` 一次读取；当前以正确性优先 |
| `load_task(...) or {}` 类折叠（审查复核轮） | 已完成/状态/恢复路径上的 5 处改为显式缺失：`gate` 的当前步骤任务、启动探针的绑定实例/游标任务、`task-create` 意图续做、替换预览的实例映射、`run advance` 的前序任务；纯投影/草稿读取保留容错（缺失等价于空事实，且不产生完成/提交结论）。E3：`GateInstanceMissingTaskTest`、`MissingSupersededTaskTest` | 缺失记录给 `WF_HISTORY_UNRESOLVED` + `inspect`；不伪造创建成功、不把缺失说成"等待任务/没有对象" |
| 用户定义源在记录组固定后被独立修改 | **行为约定**（不是缺口）：漂移源从有效组排除、保持未提交；用户要提交新字节，应在后续任务/普通 Git 中自行处置（或恢复原字节后重入结案）。`J01` 的 A–E 五种组合均为 E1 | 无额外出口；不提供"用旧授权提交新内容"的通道 |
| 实例记录组"不可核实"的公开构造 | `H04` 覆盖三种**可证明未提交**的未闭合情形；实例记录既不在 HEAD、工作树也无差异时 `pending_record_runs` 给 `state=unverifiable` 且不给 `resume`——只有 E3（代码路径）与只读探针 | 同上一行：由 `inspect`/repair 面处置 |
| 多个实例同时待提交 | `pending_record_runs` 返回列表且 `pending_records_next` 只点名第一条；公开场景只构造单个实例（`H04`） | 列表形状由单测与只读探针覆盖；多实例并发恢复未构造 |
| 定义源漂移后的后续处置 | `H05` 覆盖"不静默提交 + 如实报 `definition_source_drifted`"；人随后如何提交/丢弃该修改属普通 Git | 目标项目自行决定 |
| `secret_ref` 的宿主通道与值传递 | 机制只保存引用；值不进入 argv/日志/记录/摘要 | 宿主能力，不在本层 |
| `task-check` 全部参数组合的笛卡尔积 | 只锁「会丢输入/无意义」的组 | 按 `cli.DRAFT_CONFLICTS` 与 `cmd_task_check` 的互斥段补；不建全矩阵 |
| 后端/前端/多仓库等业务语义正确性 | wf 只保证证据与门禁口径 | 目标项目自身验证 |
| 生产/敏感数据处置、外发内容的实质检查 | 机制最大到"授权覆盖每个路径/材料"为止 | 宿主策略与人工 |
| Trellis 迁移/共存、维护写者（repair/upgrade/uninstall）、真实压缩接续 | 机制回归层 | `test_trellis_gate`、`test_repair_*`、`repro/`、`full/` |
| 终止时子任务记录组为"不可核实"的实例 | `G01` 覆盖"可证明未提交"的子记录；不可核实的子记录会阻止父实例声称 `persisted=true`（代码路径 + `settlement_facts` 单测），公开场景未构造 | 由 `inspect`/repair 面处置；不在本层伪造损坏记录 |

### 8.1 独立 agent dogfood（2026-12-13，上一轮已执行）

上一轮（F01–F05 复验轮）已执行：一个只许用公开命令 + 部署后文档、禁止读作者仓库与 `.wf/lib` 的独立 agent，
在 dev 部署的真实临时项目上走完轻量修复与复杂功能两条链，均 `terminal=normal`/`persisted=true`、
未读实现源码、未改内部记录。其四条非阻断观察（外发确认两个存放点、采纳后 launch 投影仍列旧 problems、
归档后回看 `anchor_drift`、skill 的 axes 措辞）仍登记为可读性/审计面问题，不改变门禁结论。
**本轮（H 轮）未重新执行独立 agent dogfood**：本轮修复集中在失败/恢复路径与记录组完整性，已用公开
入口 + 独立 Git 事实（完整提交区间、`ls-files`、`cat-file`、干净克隆）逐条验证；独立 agent dogfood
属下一轮候选冻结点可选项。G 轮同样未执行。

## 9. 后续会话如何使用本矩阵（同一候选的复验方式）

1. **先核候选身份**：`git status --short` 应只有 §1 列出的文件；`sha256sum` 的 6 个运行时摘要与 §1 一致。
   若已被提交/改动，本表结论只对 §1 的候选成立。
2. **跑验收**：`python3 scripts/tests/wf_acceptance/run.py`（55 场景，dev 部署）。**不要**与
   `unittest discover` 并发（共用模板缓存根，`test_template_cache` 会误红）。
3. **区分力复核**：`--deploy release --only H01,H02,H03,H04,H05,H06` 必须仍红（发行树是 0.0.78）；
   若它变绿，说明验收层失效或发行树已被重建，先查 §1 的候选身份。
4. **机制回归**：`unittest discover -s scripts/tests -t scripts/tests`（2993 例）。
5. **代表性回归**：`run_all.sh --representative`（52 单元，含 44 例 repro）。
6. **一致性**：§7 的 7) 六条校验。
6. **发现与 §2「判据单一来源」表冲突的消费者**：先按该表收敛，不在消费者里加兼容分支。
7. **零修改结束的判据**：没有新的真实失败证据时，直接确认本表结论（见 §10），不重复修改。

## 10. 结论（本轮，冻结候选）

**A：当前既定实际开发承诺已经满足（具备独立复验条件）。**

- 已实际执行并通过（E1）：全部 12 条不变量、M01–M19、F01–F05 + `F02B`、G01–G06、T01、
  **H01–H06** 的正反例，以及 2993 例机制回归、55 个公开入口场景、`--representative` 52 单元。
- 本轮六条都是"同一候选上的修复前失败断言 + 修复后独立事实"：H01（移动前中断被误判不可核实）、
  H02（完成条件漏被替换旧任务）、H03（终态重入用父记录宣称完成）、H04（实例记录组不可发现）、
  H05（定义源进不了记录组）、H06（按 terminal 布尔推断"必须终止"）。
- 共同根因收敛为四处单一实现：`tasks.archive_persisted`（合法中断点 vs 不可核实）、
  `runs.instance_settlement`（实例完整性唯一投影）、`runs.record_group`（记录组唯一来源）、
  `tasks._archive_next`/`terminal_next`（按业务关系给下一步）。读取入口与执行入口不再各自判定。
- 本轮**没有**已知的错误提交、历史记录丢失、错误完成、合法任务无法恢复或正常开发无法继续：
  H01–H06 的复现形态在修复后均不再成立，且每条都有正对照证明合法开发操作不被误阻断。
- 剩余 §8 项都是**已声明边界/不在本层承诺**（记录被抹掉的公开构造、实例记录不可核实的公开构造、
  多实例并发恢复、定义源漂移后的人工处置、`secret_ref` 值通道、参数笛卡尔积、业务语义、
  生产/敏感数据、Trellis/维护写者）。
- 本轮未提交、未升版本、未发布；发行树仍是 0.0.78，`build-wf-release.py --verify` 按预期红。
  不宣布整个 wf 已无缺陷——只报告**本候选具备独立复验条件**。

## 11. 独立复验交接（2026-12-14，H01–H06 轮 · **历史**）

> 本节是下一个会话的**唯一交接入口**：候选身份、改动清单与摘要、部署方式、逐项复验命令/预期/
> 自测退出码、未验证项。候选**尚未提交**；同一工作区（本仓库工作树）原样保留，本会话未执行
> `git commit`、`git checkout --`、`git reset --hard`、`git clean` 或 `stash`，也没有删除任何候选文件
> （一次排障用的临时 `git worktree` 已用 `git worktree remove --force` 移除，不影响本工作树）。
> 临时验收项目在系统临时根下，由 `run.py` 自清理（`--keep` 才保留）。

### 11.1 候选身份与工作区

| 项 | 值 |
|---|---|
| Git HEAD | `75592a8e0ad008f6479e614f7d2d17f1d69698e2`（`chore(wf): release 0.0.78`） |
| 提交状态 | **未提交**：本轮 17 个文件全部是工作树改动（`git status --porcelain` 的 ` M` 行），HEAD 未移动 |
| 未跟踪文件 | **无**（`git status --porcelain` 无 `??` 行） |
| 部署方式 | **源码树 dev 部署**：`scripts/wf-dev-deploy.py --target <临时项目> --confirm`；验收运行器默认 `--deploy dev` |
| 发行树 | `docs/workflows/wf-release/` 仍是 **0.0.78**，未改写；`build-wf-release.py --verify` 按预期红（源码领先） |
| 工作区保留 | 是：新会话直接在同一仓库工作树读取即可；不要先回退/清理工作区 |

### 11.2 改动清单（17 个文件，全部为 `M`；无未跟踪文件）

| # | 文件 | 角色 | sha256 |
|---|---|---|---|
| 1 | `docs/workflows/wf/payload/lib/wflib/cli.py` | 运行时 | `02a05976011b9cba21888a81eb1029b20173fd05945a3016883055101b933bf3` |
| 2 | `docs/workflows/wf/payload/lib/wflib/gates.py` | 运行时 | `18c7ca19e8ded70700e98811a9828566760f28a7ce5188afdd3736e261a3bc39` |
| 3 | `docs/workflows/wf/payload/lib/wflib/protocol.py` | 运行时 | `e8b6318c14a001842d8d21da4bc3a6de28d3ed90faf24a44ad4555dc6055c778` |
| 4 | `docs/workflows/wf/payload/lib/wflib/runs.py` | 运行时 | `49c835668cad2051b623f9219b62c9c66e2d645f8ab724ba823633a280bbd701` |
| 5 | `docs/workflows/wf/payload/lib/wflib/tasks.py` | 运行时 | `034d94f7701d3d160e538fa0c0590e89d13a20a8b135dc4ae0e1fadb5d2145eb` |
| 6 | `scripts/tests/wf_acceptance/scenarios.py` | 验收资产（+`H01`–`H06`） | `d739f03b21423f8d182d78c4ec4c2dd1b05ae1648cc03997c12b2e9d70038794` |
| 7 | `scripts/tests/wf_runtime/test_terminal_release.py` | 验收资产 | `0c76f6bea1a212ff1424081f7a1d4b3e707f7116871fd223198e45f8f6dd8a0c` |
| 8 | `scripts/tests/wf_runtime/test_states_contract.py` | 验收资产 | `fab9f7854439bda272b069973700806c8568df090bd1c4dc9522f7d124d1c289` |
| 9 | `scripts/tests/wf_runtime/test_run_create_resume.py` | 验收资产 | `d65ea8ba99e23ab3569a7ed6aded47102e0c6501b67d624a81c0830bdbf71a37` |
| 10 | `scripts/tests/wf_runtime/full/repro/baseline-apply-generated.py` | 验收资产 | `d18f4c0d66e4b8b002e86c18947fd91dbfed65f1a8eeab22982c4768395d3ceb` |
| 11 | `scripts/tests/wf_runtime/full/repro/groups.json` | 验收资产 | `bee234b3485e71d75d840ba22969c64b22e846685a6aca3a03c0aba6a53d559a` |
| 12 | `docs/workflows/wf-framework-mechanism.md` | 上位文档 | `342322ec6c14666b4af5328c5c092e7184e8f6ad46826a80d36bde6dc4d9a28e` |
| 13 | `docs/workflows/wf-framework-implementation.md` | 上位文档 | `a85deb2b19a14945856f5a46fd9c5428df56c3ec26684f0b84b852ae0f85de7a` |
| 14 | `docs/workflows/wf/analysis/round-history.md` | 验收记录 | `877a79d0d13d6e543adedacfffcbc1ed03ade57283d1d60d93b0ddba81018e6c` |
| 15 | `docs/workflows/wf/acceptance-fixtures.md` | 验收记录 | `20fc2ef542aa86ed2927fd8e6735b264f770ea8b0b00b1af9b33b0541b9efc36` |
| 16 | `scripts/tests/wf_acceptance/README.md` | 验收记录 | `c0d3dfb93a6e84e8cbc768425a6f10e3c4f1127a20a0fda3d6f4a18a6af0c689` |
| 17 | `docs/workflows/wf/analysis/acceptance-matrix.md`（本文件） | 验收记录 | **不写自身摘要**（写入即改变自身）；以 `git diff` 与其余 16 项摘要为准 |

复核命令：

```bash
git rev-parse HEAD
git status --porcelain=v1          # 应只有 17 个 " M" 行，无 "??"
sha256sum docs/workflows/wf/payload/lib/wflib/{cli,gates,protocol,runs,tasks}.py \
          scripts/tests/wf_acceptance/scenarios.py \
          scripts/tests/wf_runtime/test_terminal_release.py \
          scripts/tests/wf_runtime/test_states_contract.py \
          scripts/tests/wf_runtime/test_run_create_resume.py \
          scripts/tests/wf_runtime/full/repro/baseline-apply-generated.py \
          scripts/tests/wf_runtime/full/repro/groups.json \
          docs/workflows/wf-framework-mechanism.md \
          docs/workflows/wf-framework-implementation.md \
          docs/workflows/wf/analysis/round-history.md \
          docs/workflows/wf/acceptance-fixtures.md \
          scripts/tests/wf_acceptance/README.md
```

### 11.3 逐项复验：命令、预期、自测退出码

| 修复项 | 场景 ID / 命令 | 预期结果 | 自测退出码 | 关键独立证据 | 未验证项 |
|---|---|---|---|---|---|
| H01 移动前中断的合法续做 | `run.py --only H01` | PASS（续做/损坏反例） | `0` | 记录目录从活动根移到归档根；`git cat-file -e HEAD:<record>/task.json`；`git log --name-only` 区间内 `src/calc.py` 只出现一次；`pending_records=[]` | 记录被抹掉（不在 HEAD 也不在工作树）的公开构造（§8） |
| H02 被替换旧任务的实例完成条件 | `run.py --only H02` | PASS（恢复前/后、finish 自愈、无故障、多次替换） | `0` | `persisted=true` 时 `HEAD:<旧任务记录>` 存在；旧任务 `terminal=abnormal`；`git ls-files` 中继任者记录恰一份；干净克隆四个记录可读 | 同实例同时存在返工与替换的公开组合（返工只做 `H06` 对照） |
| H03 终止失败的六入口一致 | `run.py --only H03` | PASS | `0` | `facts.run.complete=false` 与 `pending_task_records`；`run finish` 不返回 `persisted=true`；补齐后 `HEAD` 父子记录都在、重复调用 `HEAD` 不变 | 子记录"不可核实"的终止实例（§8） |
| H04 终态实例记录组的跨会话发现 | `run.py --only H04` | PASS（未授权/提交失败/父记录失败 + 对照） | `0` | 四个发现入口的 `facts.pending_instances[].resume.command`；`HEAD:<run record>`；`git status --porcelain` 记录面为空 | 多个实例同时待提交（§8） |
| H05 定义源进记录组 | `run.py --only H05` | PASS（纳入/漂移/未授权 + 克隆可用） | `0` | `HEAD:.wf/user-workflows/demo-flow.md` 字节等于人写的内容；克隆中 `definition validate` 与 `run create` 成立；漂移时 `definition_source_drifted` 非空且源仍未提交 | 人随后如何处置漂移的源（普通 Git，§8） |
| H06 替换关系的下一步 | `run.py --only H06` | PASS（替换/直接放弃/返工/已结束） | `0` | 四视图 `next` 不含作为出口的 `run terminate`；直接放弃的 `task-abandon` 回执与 `run advance` 指终止；返工游标指 R | 无 |
| 全量公开入口验收 | `run.py` | 55/55 通过 | `0` | 每步 `next` 即下一调用；逐项证据见 §6/§6.2 | §8 已声明边界 |
| 0.0.78 对照组（区分力） | `run.py --deploy release --only H01,H02,H03,H04,H05,H06` | 6 个场景全红 | `1` | 失败断言原文见 §6.2 | — |
| 机制/单元回归 | `unittest discover -s scripts/tests -t scripts/tests` | 2993 例 OK（skipped 43） | `0` | 含新增的实例完整性/关系分档断言 | 需与验收串行（共用模板缓存根） |
| 受影响历史回归 | `WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial` | 10/10 + 9/9，GATE-OK | `0` | R31 两条断言（重入先完成移动、报告已持久化）在修复后通过 | — |
| 代表性历史回归 | `run_all.sh --representative` | 52 单元 fail=0，GATE-OK | `0` | 6 套件 + 2 流程 + 44 repro 全过；repro bundle 已产出 | 依赖 `repro/groups.json` 的组定义（本轮已去掉悬空引用） |
| 实例/任务 repro 组 | `repro/run.sh --group instance --group task --mode green` | 11/12 | `1` | 唯一失败 `instance-task-phases` 在未修改的 0.0.78 工作树同样红（既有登记债） | 该用例的期望与当前 `gate --run` 形状不一致，需单独立项 |
| 文档/协议/设计/分析/资产 | §7 的 7) 六条命令 | 全部 OK | `0` | 设计稿输入摘要 4/4；分析 lint 0；doc-refs 0 | 语义级一致性仍需人读 |
| 发行树字节复现 | `build-wf-release.py --verify` | 按预期红 | `1` | 差异恰为 5 个 lib 文件 + `wf-release.json` | 版本 bump 由人发起 |

### 11.4 新会话的复验顺序（建议）

1. 按 §11.1/§11.2 核身份与摘要（尤其 `git status` 必须只有 17 个 ` M`、无 `??`）。
2. 串行跑 §11.3 的"全量公开入口验收"（不要与 `unittest` 并发）。
3. 跑 0.0.78 对照组确认区分力（应 6 红）。
4. 跑机制回归、受影响子集与 `--representative`。
5. 若没有新的真实失败证据，直接确认 §10 的 A 结论，允许零修改结束；发现新证据时按 §2 的
   "判据单一来源"追踪消费者，不在消费者里加兼容分支。

### 11.5 交接状态

**候选已交接，待独立复验。** 本会话未提交、未升版本、未发布；工作区原样保留。

## 12. 0.0.80 冻结基线（2026-12-14，K 系列 · 作者侧独立验收）

> **本节是当前冻结对象。** §1–§11 是 0.0.79 轮的历史结论，保留用于追溯，但**不能**当作
> 0.0.80 的验收结果。本会话只改作者侧测试与验收材料：不修改 wf 产品实现、不修改目标项目
> 安装内容、不修改业务机制定义/用户操作 skills/发行树，不提交、不发布、不升版本。

### 12.1 身份与运行时来源

| 项 | 值 |
|---|---|
| 基线 HEAD | `c9b0ab74`（`chore(wf): release 0.0.80`） |
| 产品修复提交 | `cbf807e0`（`wf 完善-by-dsh`） |
| 上一版本 | 0.0.79 / `372cc063`（本地 tag `wf-v0.0.79`） |
| 当前源码候选 | `docs/workflows/wf/payload`（`--deploy dev`） |
| 当前发行树 | `docs/workflows/wf-release`，版本 0.0.80（本地 tag `wf-v0.0.80`） |
| 可用历史来源 | 本地 tag `wf-v0.0.78` / `wf-v0.0.79` / `wf-v0.0.80`；隔离 Git 副本 + 该 tag 的 `install.py` |
| 本会话改动 | `scripts/tests/wf_acceptance/harness.py`、`run.py`、`scenarios.py`、本文件、`scripts/tests/wf_acceptance/README.md`；产品/发行/机制/skills 零改动 |
| 工作区 | 开始时干净；结束时只有上述作者侧文件为未提交改动 |

**来源三分法（T01）**：`--deploy dev` = 当前源码候选；`--deploy release` = 当前发行树
（会随版本 bump 前进，**不代表历史版本**）；`--deploy wf-vX.Y.Z` = 按本地 tag 从隔离副本
安装指定历史基线。历史来源的定位与自证在 `harness.historical_source`：本地 tag 可解析、
`git clone --no-hardlinks` 的 HEAD 恰等于该 tag、发行清单 `version` 与 tag 一致、发行根带
`install.py`；任一不成立即驱动错误。副本只读已提交对象，不触碰作者仓库工作树或历史。

### 12.2 T01/T02：验收基础设施自身的修正

| 问题 | 修正 | 证据 |
|---|---|---|
| `J09` 用 `deploy=release` 生成"0.0.79 旧数据"；0.0.80 发布后它装的是新运行时，前置不再成立 | 改为 `deploy="wf-v0.0.79"`；在升级前断言 HEAD 记录确无 `closing.objects`、保留任务确仍在途 | `J09` 在 0.0.80 候选上通过；旧记录形状由 Git HEAD 字节自证 |
| `J07` 的历史分支"构造不出来就静默跳过"，跳过仍计为通过 | 改为无条件断言，并先证明 0.0.79 存量形态：实例记录在 HEAD、`action.state=done`、快照不在 HEAD、无 `closing.objects` | `J07` 通过；若 tag 缺失或形态不符，场景失败而不是跳过 |
| 索引前置只比较两个身份，且没有独立取得工作树身份 | 新增 `_content_identities`（HEAD blob / index blob / `git hash-object` 工作树）与 `_assert_prepared`（A–D 五种形态的显式关系断言） | `J02` 与 `K03*` 的准备阶段都先断言三份身份 |
| 故障注入只看回执阶段 | 故障分支同时断言 `stage=run.record`、HEAD 未移动、实例记录不在 HEAD；恢复后再断言恰好一次提交 | `K01*`/`K03*`/`K02` 的失败段 |
| 历史/故障前置没有自证 | 历史缺件场景先证明"旧记录确实缺件"（`git cat-file`/HEAD 字节）；eol 对照先证明工作树带 CRLF 且与 HEAD blob 不同 | `K02`、`K05A`、`K05C` |

### 12.3 K 场景逐项登记（产品版本与部署来源 = 0.0.80 dev 候选，另有标注者除外）

| 场景 | 原始业务预期及依据 | 前置条件实际证据 | 失败断言（0.0.80 实测） | Git 独立事实 | 正对照 |
|---|---|---|---|---|---|
| `K01A` | 必需 `step_artifact` 的内容身份进入记录组；不符合原始批准身份的产物阻止完成（机制稿 §5.3/§7.4、设计稿 §5.7） | 单步实例 + `cases.md` v1；步骤记录摘要是 v1；记录组草稿含产物；hook 使记录组提交失败；重入前把 bytes 改成 v2 | “必需产物与记录摘要不符时不得提前产生声明完成的 Git 提交”——0.0.80 在 HEAD 留下 `action.state=done`、产物不在 HEAD 的半份记录组 | HEAD 提交包含实例记录与快照、不含产物；原目录 `persisted=false`/`complete=false`，干净克隆 `complete=true` 且无 pending | 恢复 v1 后 `persisted=true`、HEAD 产物摘要 = 步骤记录摘要；重复 finish 不产生新提交；克隆与原目录同为完整。另含 0.0.79 对照：同一 A 流程不产生半份提交 |
| `K01B` | 首次无授权停留在待提交；原记录组授权只覆盖第一次固定的那份内容 | 首次 finish 无授权：`uncovered` 含产物、记录未入库；随后原记录组草稿（v1）→ 改 v2 → 交出授权 | “原授权不得覆盖已变化的必需产物”——0.0.80 仍提交 done 记录与快照（半份） | HEAD 有 done 记录、无产物；工作树 `persisted=false`，克隆 `complete=true` | 恢复 v1 + 原授权后完整收尾，HEAD 产物摘要 = 记录摘要 |
| `K01C` | 已提交但内容与步骤记录摘要不同，不能视为已满足 | 用户把 v2 独立提交进 HEAD（`git show HEAD:<artifact>` = v2），记录摘要仍为 v1 | “已提交但内容与记录摘要不同，不能视为已满足”——0.0.80 返回 `persisted=true`/`complete=true`，直接接受 v2 | `git rev-parse HEAD:<artifact>` 的字节摘要 ≠ 步骤记录摘要；原目录与克隆都 complete | 恢复 v1 + 原授权后 HEAD 产物摘要 = 记录摘要 |
| `K02` | 固定定义快照在实例生命周期内不可变；摘要不符不得用旧授权完成；定义源独立漂移只排除该源；eol 转换不得造成假阴性（机制稿 §5.3/§7.4） | 正常：快照字节 = 记录摘要；替换：提交失败后把 `definition.md` 换成另一份静态合法定义；缺失：删除快照；漂移：改定义源；eol：项目带 `*.md text eol=crlf`，克隆工作树确实 CRLF 且与 HEAD blob 不同 | “快照摘要不符时不得报告完整持久化”——0.0.80 提交替换后的快照、`persisted=true`，HEAD 快照摘要 ≠ 实例 `definition.digest` | HEAD `definition.md` 字节摘要与 HEAD 实例 JSON 的 `definition.digest` 直接比较；克隆按 HEAD blob 计算 | 正常快照入库且摘要一致；缺失快照列出 `missing_files` 且不提交；补回后可收尾；定义源漂移 `included=false` 且实例仍完整；eol 克隆与原目录完成语义一致 |
| `K03A` | 已在 HEAD 满足且提交无该文件差异时不得改变索引（J02 的边界） | HEAD=v1 / Index=v2 / WorkingTree=v1；三份身份独立取得，索引 ≠ HEAD、工作树 = HEAD | 通过（0.0.80 不暂存该路径） | 操作前后 `rev-parse :path` 相同；HEAD 源仍 v1；恰好一次记录组提交且不含该源 | 正对照本身 |
| `K03B` | 用户独立暂存不得被静默清除；混合且无法安全处理时允许明确阻断并保留现场 | HEAD=v0 / Index=v2 / WorkingTree=v1，三份内容互不相同 | “用户独立暂存内容不得被静默清除”——0.0.80 把索引覆盖成工作树 v1 | 操作后 `rev-parse :path` 从 v2 变为 v1；`git status` 从 `MM` 变干净 | 提交失败分支索引回到 v2；恢复后再次尝试仍不得清除暂存（0.0.80 在恢复段再次覆盖） |
| `K03C` | 同上（HEAD 尚无该路径） | HEAD 不存在 / Index=v2 / WorkingTree=v1 | 同上——索引被覆盖为 v1 | `git cat-file -e HEAD:path` 失败；`rev-parse :path` 前后不同 | 失败分支保留 v2；恢复段同样核对 |
| `K03D` | 不得用 `git add` 撤销用户已暂存的删除 | HEAD=v1 / Index 已暂存删除 / 工作树仍有同名 v1（未跟踪） | 同上——暂存删除被覆盖为新增 v1 | `git diff --cached --name-status` 从 `D` 变为 `A`/无差异 | 失败分支保留暂存删除；恢复段同样核对 |
| `K03E` | 没有独立修改时正常授权必须可完成 | HEAD=Index=WorkingTree=v1 | 通过 | 恰好一次记录组提交；HEAD 记录在；重复 finish 无新提交 | 正对照本身 |
| `K03F` | 另有无关已暂存文件；无关暂存保留且不被记录提交带上 | 源三份一致；`other.txt` 已暂存 | 通过 | `other.txt` 的索引条目保留、HEAD 不含它；记录提交只含记录组路径 | 正对照本身 |
| `K04` | 结案责任快照必须可移植、可独立核对；步骤/替换/保留三类对象按既有责任记录（机制稿 §5.3/§7.4） | 正常单步实例；`task-replace` 产生旧任务 + 继任者；`run terminate` keep 保留任务；三者都有已归档/在途事实 | “记录引用必须是项目相对路径”——0.0.80 的 `closing.objects[].record` 是本机绝对路径，`record_digest=null` | 读取 HEAD 实例 JSON；对每个已归档对象用 `git show HEAD:<record>` 的字节摘要独立复算 `record_digest` | 三类对象的 `archived`/`required_normal` 与责任一致；干净克隆仍可按同一快照核对；保留对象不声称记录引用/摘要 |
| `K05A` | 0.0.79 父记录已提交、快照缺失；候选必须明确诊断、不得误报完成（来源 `wf-v0.0.79`） | 0.0.79 真实 terminate（只授权实例 JSON）：HEAD 记录 done、快照不在 HEAD、无 `closing.objects` | 通过（候选 `complete=false`、发现入口列出、`run finish/terminate` 不报完整） | `git cat-file -e HEAD:<snapshot>` 失败；HEAD 记录 `action.state=done`；补全授权后快照与记录同批入库 | 补全授权后 `persisted=true` |
| `K05B` | 0.0.79 无 `closing.objects` 的保留任务：旧边界可推断；独立接续不回写旧实例（来源 `wf-v0.0.79`） | 0.0.79 真实 keep 终止：HEAD 记录无 objects、保留任务仍在途 | 通过（`closing_objects_missing=true`、`complete=true`、独立归档后实例记录字节不变） | HEAD 记录字节摘要前后相同；任务记录独立入库 | 独立接续后实例仍 complete |
| `K05C` | 0.0.80 必需产物缺失却存在 done 提交；候选不得在克隆里宣称完成，缺件不是“待授权”（来源 `wf-v0.0.80`） | 0.0.80 真实操作：记录组失败 → 改产物 v2 → 仅凭 id 重入；HEAD 记录 done、产物不在 HEAD | “缺件不是待授权，不得给空授权的续做文案”——0.0.80 回执写“待授权：无”、克隆 `complete=true` | HEAD 记录 done、`git cat-file -e HEAD:<artifact>` 失败；发现入口在克隆里为 `[]` | 原目录 `complete=false`；`run finish` 不报 `persisted=true` |
| `K05D` | 0.0.80 绝对 record / 空摘要的存量快照；不得算已核实的完成（来源 `wf-v0.0.80`） | 0.0.80 真实正常结案：`closing.objects` 含绝对 `record` 与 `null` 摘要 | “存量结案快照的引用不可移植/摘要缺失，不得宣称已核实完整完成”——0.0.80 `complete=true` | HEAD 实例 JSON 的 `record` 为绝对路径、`record_digest=null`；`_closing_refs_verifiable` 为 false | 引用可核对时允许 complete；不可核对时必须 `inspect` 诊断 |

### 12.4 0.0.80 实测缺陷（版本对照）

| # | 0.0.80 实测 | 0.0.79 对照 | 受影响场景 |
|---|---|---|---|
| 1 | 记录组提交失败后，必需 `step_artifact` 与记录摘要不符仍把 done 写进 HEAD，只把产物排除在本次提交外 | 0.0.79 在同一流程不产生半份提交（`HEAD` 记录缺失、无新提交） | `K01A`/`K01B` |
| 2 | 工作树 `persisted=false`，干净克隆 `complete=true`（半份记录组在克隆里变成"完成"） | 0.0.79 不产生该提交 | `K01A`/`K01B` |
| 3 | 用户把改后的产物独立提交进 HEAD 后，旧授权把它当作"已在 HEAD 满足"直接完成 | 未用 0.0.79 复跑 C（不据此下结论） | `K01C` |
| 4 | 固定定义快照被替换后仍提交并宣称完整；`definition.digest` 与 Git 快照不一致 | — | `K02` |
| 5 | `HEAD=v0 / Index=v2 / WorkingTree=v1`、`HEAD 不存在`、`索引已暂存删除` 三种独立暂存状态被 `git add` 覆盖 | 未用 0.0.79 复跑 B/C/D；0.0.80 的实测覆盖由独立索引条目证明 | `K03B`/`K03C`/`K03D` |
| 6 | `closing.objects[].record` 是本机绝对路径；`record_digest=null`，无法从目标记录独立核对 | — | `K04`、`K05D` |
| 7 | 缺必需产物的 done 提交在干净克隆里 `complete=true`，发现入口为空；续做文案写“待授权：无” | 0.0.79 不产生该提交 | `K05C` |

**结论边界**：第 1–7 条都是**作者侧独立复现**（真实临时项目 + 部署后的公开 CLI + 独立 Git 事实），
不是从当前实现返回字段反推。`K05A`/`K05B` 是历史恢复的正对照：0.0.80 在这两种旧形态上确实
能诊断/保持完整，说明基线不是"把所有历史场景判红"。

### 12.5 真实红绿与复现命令（本会话实测）

每条场景的重现命令都是 `run.py --only <场景名>`；来源固定为 `wf-v0.0.79`/`wf-v0.0.80`
的场景会在场景内部自行指定部署来源，不需要外层 `--deploy`。

```bash
# 全量：79 个场景，69 通过 / 10 未通过，exit=1
python3 scripts/tests/wf_acceptance/run.py

# 0.0.80 新增基线（10 红 + 8 绿）
python3 scripts/tests/wf_acceptance/run.py \
  --only J02,J07,J09,K01A,K01B,K01C,K02,K03A,K03B,K03C,K03D,K03E,K03F,K04,K05A,K05B,K05C,K05D

# 单条复现（示例）
python3 scripts/tests/wf_acceptance/run.py --only K01A      # 红：半份完成提交
python3 scripts/tests/wf_acceptance/run.py --only K02       # 红：替换快照被提交
python3 scripts/tests/wf_acceptance/run.py --only K03B      # 红：独立暂存被清除
python3 scripts/tests/wf_acceptance/run.py --only K04       # 红：绝对 record / 空摘要
python3 scripts/tests/wf_acceptance/run.py --only K05C      # 红：缺产物在克隆里 complete=true

# 历史来源自证（输出各 tag 的提交与版本）
git rev-parse refs/tags/wf-v0.0.79^{commit} refs/tags/wf-v0.0.80^{commit}
```

| 场景 | 0.0.80 状态 | 失败断言（首条） |
|---|---|---|
| `J02` | 绿 | — |
| `J07` | 绿（已改为 `wf-v0.0.79` 来源） | — |
| `J09` | 绿（已改为 `wf-v0.0.79` 来源） | — |
| `K01A` | **红** | 必需产物与记录摘要不符时不得提前产生声明完成的 Git 提交 |
| `K01B` | **红** | 同上 |
| `K01C` | **红** | 已提交但内容与记录摘要不同，不能视为已满足 |
| `K02` | **红** | 快照摘要不符时不得报告完整持久化 |
| `K03A` | 绿 | — |
| `K03B` | **红** | 用户独立暂存内容不得被静默清除 |
| `K03C` | **红** | 同上 |
| `K03D` | **红** | 同上（暂存删除被覆盖） |
| `K03E` | 绿 | — |
| `K03F` | 绿 | — |
| `K04` | **红** | 记录引用必须是项目相对路径 |
| `K05A` | 绿 | — |
| `K05B` | 绿 | — |
| `K05C` | **红** | 缺件不是待授权，不得给空授权的续做文案 |
| `K05D` | **红** | 引用不可移植/摘要缺失不得宣称已核实完成 |

### 12.6 未覆盖边界（本基线不承诺）

| 项 | 现状 | 出口 |
|---|---|---|
| 发布/版本 bump、发行树重建 | 本会话未执行 | 由人发起；`build-wf-release.py --verify` 仍按预期与源码一致（0.0.80） |
| 运行时修复 | 本会话**不实施** | 下一会话按本基线逐条修复；红转绿后需重新登记实测 |
| 多实例并发、浅克隆下界、记录被完全抹掉 | 沿用 §8 的已声明边界 | `inspect`/repair 面 |
| `secret_ref` 值通道、业务语义正确性、生产数据 | 不在本层 | 宿主/目标项目 |
| eol 转换下的**运行期**快照读取 | 只在终态实例上核对 HEAD 内容身份；没有构造"克隆后仍需读快照的在途实例" | 若后续修复在运行期读快照，应增加该组合 |
| K03 的"提交前明确阻断"分支 | 0.0.80 不会走该分支；场景接受"阻断且现场不变"或"成功且索引不变"两种安全结果 | 修复后按实际选择保留其中一种，不得同时清除索引 |

### 12.7 结论

**作者侧验收基线已冻结，等待运行时修复。**（修复轮见 §13：本节结论已被 §13 取代，
§12.1–§12.6 的 0.0.80 实测事实保持为修复前证据，不再改动。）

- 新增 15 个 K 场景，10 条在 0.0.80 上按预期红、5 条为对照/存量恢复绿；`J02`/`J07`/`J09`
  在本轮修正来源与前置后仍绿。
- 全量公开入口验收：**79 个场景，69 通过 / 10 未通过（exit=1）**；既有 64 个场景无回归。
- 本会话未修改任何产品文件、目标项目安装内容、业务机制定义、用户操作 skills 或发行树；
  未提交、未发布、未升版本。
- 下一会话的验证入口：§12.5 的命令；修复任一条后，对应场景必须由红转绿，且
  `K03A/E/F`、`K05A/B`、`J02`/`J07`/`J09` 不得转红。

## 13. 运行时修复轮（2026-12-14，同一候选 · K 系列由红转绿）

> 本节记录**运行时**对 §12 冻结基线的修复。顺序是「先跑 §12.5 的复现（10 条按预期红）、再改实现」；
> 作者侧测试（`scripts/tests/wf_acceptance/{harness,run,scenarios}.py`、`README.md`、§12）是前一会话的交付，
> 本轮**没有修改**它们的业务预期。未提交、未升版本、未发布；发行树仍是 0.0.80。
> 最终"这个候选能否实际使用"由下一独立会话判断（§13.9 只声明具备独立复验条件）。

### 13.1 候选身份（第一轮修复结束时）

> 本节与 §13.7 的摘要/数目是**第一轮修复**结束时的快照；复核轮又改了 `runs.py`/`tasks.py`
> 与一条既有单测（见 §14），最终候选摘要以 §14.1 为准。

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（`chore(wf): release 0.0.80`，**未移动**：本轮没有提交） |
| 运行时改动 | `runs.py`、`tasks.py`、`cli.py`、`protocol.py`（`gates.py` 未改） |
| 上位文档改动 | `wf-framework-mechanism.md`（§5.3、§7.4）、`payload/workflows/instance-flow.md`、`payload/workflows/quick-reference.md` |
| 作者侧改动 | 无（§12 的 5 个文件保持前一会话原样；本文件只追加本节并给 §12.7 加一行指向） |
| 部署来源 | 全部 K/J/H 场景用 `--deploy dev`（源码候选）；`K05A/B/C/D`、`K01A` 的历史分支用 `wf-v0.0.79`/`wf-v0.0.80` tag |

| 文件 | 角色 | sha256 |
|---|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | 运行时 | `50de6594b63c799d3db0014ef59aaeb11a9b7b70cc50cafe1dedc0925b21feab` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | 运行时 | `58605031fe7eb9e804c5529b34c456a75f994f174b5e82d97b50c4ca4ddf8516` |
| `docs/workflows/wf/payload/lib/wflib/cli.py` | 运行时 | `e0cb5f2d2ed24d1878c44dec72924aad65174c82560e1e5afcaaeccc130be5cd` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | 运行时 | `b48c8c5925b2b7fbd2d1402a603f8671c41408518bb8e107e3b125295bd3a531` |
| `docs/workflows/wf-framework-mechanism.md` | 上位文档 | `d32113c55caa1b33c601ffcf1d21c116a74df4504ff1622cdf725a08be7b9c20` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | 用户操作文档 | `ad0bdb3fe3833d042636bb6969933a414b568f8c725ebe2ca7c67a93ddb3f5db` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | 用户操作文档 | `8eea333c9ad706d3d88b56e1bb64bbe153d6e272d1bcc477db5337f3903779f0` |

### 13.2 修复前后的真实失败断言（同一场景、同一命令）

**修复前**：`python3 scripts/tests/wf_acceptance/run.py --only J02,J07,J09,K01A,…,K05D` →
**8 通过 / 10 未通过**（与 §12.5 逐条一致，失败断言原文见下）。**修复后**：同一命令
**18 通过 / 0 未通过**。

| 场景 | 修复前的失败断言（原文摘录） | 根因（业务责任缺口） | 修复（权威实现 → 消费者） |
|---|---|---|---|
| `K01A`/`K01B` | `必需产物与记录摘要不符时不得提前产生声明完成的 Git 提交`（随后还暴露 `干净克隆与原目录的完成语义必须一致: 期望 False，实际 None`） | `_persist_run_records` 先核 `missing_files`/`uncovered`，**之后**才算 `artifact_changes` 并把变化的产物从提交清单剔除——done 记录与快照照样进 HEAD；`_head_satisfied` 只看"HEAD == 工作树" | `_recorded_content_identities`（记录身份唯一来源）+ `_content_identity_problems`（**写 done 之前**核：HEAD blob 或工作树字节必须等于记录摘要）+ `_content_in_head`（"已满足"按内容身份）+ `_commit_paths(expected_ids=…)`（提交前后按 git 内容身份核对）；记录不在检出时 `status --run` 也给出 `complete=false` 投影（`protocol.MISSING_RUN_NEXT`） |
| `K01C` | `已提交但内容与记录摘要不同，不能视为已满足: 期望 'sha256:774e…'，实际 'sha256:e7fb…'` | 同一根因的另一面：HEAD 里已有该路径就算满足，内容不正确也放行 | 同上的内容身份判据：HEAD 摘要 ≠ 记录摘要且工作树也不是记录摘要 → 阻断（不覆盖用户已提交的内容） |
| `K02` | `快照摘要不符时不得报告完整持久化`（返回 `WF_OK` + `persisted=true`） | 固定快照只核"文件存在"，不核 `definition.digest`；快照被换成另一份静态合法定义后仍提交并宣称完成 | `_content_identity_problems` 把固定快照与用户定义源都按 `definition.digest` 核；`record_group` 不再把读不出的快照静默折成"没有声明产物"（保留 `snapshot_error` 事实） |
| `K03B`/`K03C`/`K03D` | `用户独立暂存内容不得被静默清除: 期望 '49d9…'，实际 '6f44…'`（D：`期望 None`） | 记录组提交只按"HEAD vs 工作树"决定跳过，`git add -A` 把索引覆盖成工作树内容——`HEAD=v0/Index=v2/工作树=v1`、`HEAD 不存在`、`索引已暂存删除` 三种独立暂存都被清除 | `tasks.index_conflicts`：暂存前按操作前三份身份（HEAD 条目 / 索引条目 / 工作树的 git 内容身份）判定；冲突路径**不动索引**、阻断本次提交、在 `facts.index_conflicts` 给三份身份与人的处置出口 |
| `K04` | `记录引用必须是项目相对路径（实际 '/tmp/wf-accept-…/k04-step/.wf/tasks/archive/…/task.json'）` | `_closing_object_snapshot` 直接把 `tasks.task_dir` 的本机绝对目录拼进 `closing.objects[].record`，摘要取工作树字节 | `_closing_object_snapshot` 改项目相对路径（`runs._rel`）、摘要优先取 **HEAD blob** 字节；`instance_settlement` 新增 `_closing_ref_problem`：已归档对象的引用必须相对、在 HEAD、摘要等于 HEAD 字节摘要 |
| `K05C` | `缺件不是待授权，不得给空授权的续做文案：'…记录组尚未提交（待授权：无）…'` | 完成判定只看"实例记录是 done + 快照在 HEAD"；必需产物不在 HEAD 也判完成，干净克隆里因此 `complete=true` | `_run_record_pending` 对 `closing.record_group` 的成员逐个核 **HEAD blob 摘要**（干净克隆可重证）；`_record_group_blocked_next` 把缺件/内容不符/索引冲突/未授权分开措辞，只有最后一种才是补授权 |
| `K05D` | `存量结案快照的引用不可移植/摘要缺失，不得宣称已核实完整完成` | 结案快照的引用与摘要从不参与完成判定 | `_closing_ref_problem` 让这类对象进 `unverifiable`（`complete=false`、只给 `inspect`），历史记录不追溯发明要求 |

### 13.3 记录组各阶段完整性判据（唯一来源，本轮收敛结果）

| 阶段 | 权威实现 | 判据 | 副作用边界 |
|---|---|---|---|
| 记录组定义（记录 + 固定快照 + 已落盘声明产物 + 未漂移的用户定义源） | `runs.record_group` | 首次结案把组固定进 `closing.record_group`；之后草稿/提交/重入/核对共用同一份；定义源漂移时从有效组排除（`dropped`） | 纯读；读不出的快照保留 `snapshot_error`，不缩组 |
| **内容身份** | `runs._recorded_content_identities` + `runs._content_identity_problems` + `runs._content_in_head` | 快照/定义源按 `definition.digest`、实例产物按步骤记录 `digest`；成立方式只有"HEAD 仓库内容 == 记录摘要"或"工作树字节 == 记录摘要" | **先于**写 done 与任何提交；不成立即阻断 |
| 授权覆盖 | `_persist_run_records` 的 `_covered`（路径级 + `closing.commit_grants`） | 逐路径核；重入沿用首次授权，不扩大到失败后变化的内容 | 纯读 |
| **Git Index 保护** | `tasks.index_conflicts` | 索引条目 == HEAD（无用户暂存）或 == 工作树 git 身份（暂存的就是这份）才暂存；其余是用户独立工作 → 阻断且不动索引 | 在任何 `git add` 之前 |
| 提交 | `tasks._commit_paths(expected_ids=…)` | 只提交授权覆盖、有差异、内容身份成立的精确路径；提交树必须等于提交前的 git 内容身份 | 锁外；失败按 `_restore_index` 逐路径恢复 |
| 完成（干净克隆可重证） | `runs._run_record_pending` | 动作 done + 记录/快照/固定组必需产物**在 HEAD 里就是记录摘要那一份** | 纯读（`git show`/`git cat-file`） |
| 实例完整性 | `runs.instance_settlement` | 终态 + 自身记录组 + 每个已归档子对象的记录组；结案快照里的引用必须可移植、可核对 | 纯读；`pending_task_records` 给原操作续做或 `inspect` |

### 13.4 Git 操作前后的独立证据（场景内的断言，不是实现回显）

| 事实 | 采集方式 | 场景 |
|---|---|---|
| 操作前后 HEAD 是否移动 | `git rev-parse HEAD` 前后比较（阻断时必须相同） | `K01A/B/C`、`K02`、`K03B/C/D`、`K05C/D` |
| 实例记录是否进了 HEAD | `git show HEAD:<run record>` 是否有内容（阻断时必须没有） | `K01A/B/C`、`K02`、`K03*`、`K05C` |
| 索引条目是否被清 | `git ls-files -s -- <path>` 的 `mode:blob` 前后比较；`other.txt` 的暂存条目保留 | `K03A`–`K03F` |
| 提交内容 | `git show --name-only <sha>` + `git rev-list` 区间（恰一次记录组提交，不含无差异的定义源） | `K03*`、`K01A` |
| 内容身份 | `git show HEAD:<path>` 的字节摘要与步骤记录/实例记录里的摘要直接比较 | `K01A/C`、`K02`、`K04`、`K05C/D` |
| 结案快照可移植 | 读 HEAD 实例 JSON 的 `closing.objects`：`record` 非绝对路径、`record_digest` 等于 `git show HEAD:<record>` 的字节摘要 | `K04`、`K05D` |
| 换行转换不被误判 | 克隆工作树确带 CRLF 且与 HEAD blob 不同，快照身份仍按 HEAD 内容认可 | `K02`（eol 分支） |

### 13.5 原始工作目录与干净克隆

| 场景 | 原目录结论 | 干净克隆结论 | 说明 |
|---|---|---|---|
| `K01A`/`K01B` 阻断时 | `persisted=false`、`complete=false`、无 done 提交 | `complete=false`（记录不在检出的实例投影给 `complete=false`，不是 `None`） | 修复前克隆里是 `complete=true`（半份提交被当成完成） |
| `K01A` 恢复后 | `persisted=true`、HEAD 产物摘要 == 步骤记录摘要 | `complete=true` 且克隆里含必需产物 | 重复 `run finish` 不产生新提交 |
| `K02` eol | `persisted=true` | 克隆与原目录完成语义一致；快照身份按 HEAD blob 认可 | 修复前 eol 分支未在同一判据下成立 |
| `K04` | 三类对象的 `record` 相对、摘要可复算 | 克隆里同一份快照仍可核对，`complete=true` | 修复前 `record` 是绝对路径、摘要 `null` |
| `K05C`（0.0.80 存量） | `complete=false`、发现入口列出 | `complete=false` | 修复前克隆 `complete=true`、发现入口为空 |

### 13.6 历史兼容证据（0.0.79 / 0.0.80 存量）

| 形态 | 证据 | 候选行为 |
|---|---|---|
| 0.0.79 父记录已提交、快照缺失（`K05A`） | 场景内自证：`git cat-file -e HEAD:<snapshot>` 失败、HEAD 记录 `action.state=done`、无 `closing.objects` | 不报完成、发现入口列出、补全授权后快照与记录同批入库（`persisted=true`） |
| 0.0.79 无 `closing.objects` 的保留任务（`K05B`） | 场景内自证：HEAD 记录无 `objects` | `closing_objects_missing=true`、`complete=true`；独立接续不回写旧实例 |
| 0.0.80 缺必需产物的 done 提交（`K05C`） | 场景内自证：HEAD 记录 done、产物不在 HEAD | 逐入口判未闭合；克隆 `complete=false`；续做文案不再写"待授权：无" |
| 0.0.80 绝对 `record` / 空摘要（`K05D`） | 场景内自证：快照里存在绝对引用或空摘要 | 判 `unverifiable`（`complete=false`，只给 `inspect`） |
| 0.0.78 及更早（无 `closing.record_group`） | 代码边界：`_run_record_pending` 只在首次结案固定过记录组时核内容身份；否则按"记录 + 快照在 HEAD"核对 | 不追溯发明要求；`H01`/`F04`/`G01`/`G02` 的旧记录续做路径在本轮复跑中全绿 |

### 13.7 本轮实测命令与真实退出码（同一候选）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过    exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3005 tests … OK (skipped=43)      exit=0

WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
# → r31r34 10/10、r35r37 9/9；ASSESS_FAIL=0；GATE-OK    exit=0

bash scripts/tests/wf_runtime/full/run_all.sh --representative
# → 52 单元（6 套件 + 2 流程 + 44 repro）fail=0；GATE-OK   exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
# → 12/12；GATE-OK                       exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
# → 1/1（green + 红模注入）；REPRO_ELIGIBLE=instance-task-phases；GATE-OK   exit=0

python3 scripts/validate-wf-docs.py            # OK: wf docs consistent with CLI/help surface
python3 scripts/wf-protocol-docs.py --check    # OK: 43 码 / 14 配置键 / 11 条转移
python3 scripts/validate-wf-design.py          # OK（三率 100% / 消费点缺项 0）
python3 scripts/check-wf-analysis.py           # OK：0 问题
./scripts/validate-skills.sh                   # OK: validated 25 skill(s) + spec cross-check
python3 scripts/check-doc-refs.py              # 0 problem(s)
```

`/softwares/python/bin/python3 scripts/build-wf-release.py --verify` 在**修复后按预期红（exit=1）**：源码树已领先
0.0.80 发行树，逐项差异恰为本轮 4 个运行时文件（`cli.py`/`protocol.py`/`runs.py`/`tasks.py`）+ 2 个用户操作文档
（`instance-flow.md`/`quick-reference.md`）+ 含各文件摘要的 `wf-release.json`；`docs/workflows/wf-release/` 未被改动
（`git status` 对该目录为空）。版本 bump 与发行树重建由人发起。

### 13.8 未验证边界与非阻断性问题

| 项 | 现状 | 出口 |
|---|---|---|
| 任务记录组提交路径（`archive`/`task-abandon`/`stop`）的独立暂存 | 本轮**没有**加索引冲突保护：那里仍是"`git add` 以工作树内容覆盖该路径的暂存，失败时按 `_restore_index` 恢复"。K03 只覆盖实例记录组；把同一保护扩到任务轴会扩大已稳定功能的行为面，本轮按请求边界不动 | 若后续出现真实损失，用同一 `tasks.index_conflicts` 扩到 `_commit_paths` 的调用方，并在同一批加场景 |
| 记录组里"没有记录过内容身份"的成员（例如 Check 之后才出现的可选产物） | 本轮按 fail-closed 处理：阻断正常收尾并点名该路径（`content_problems` 的 `no recorded content identity`），出口是 `inspect` 只读核对或 `run terminate` 接管 | 是否允许"无身份的额外产物随组提交"属业务裁定，未在本轮放宽 |
| 0.0.78 及更早记录的内容身份 | 只核记录 + 快照在 HEAD（没有 `closing.record_group` 可核） | 不追溯发明要求；新记录一律按固定组核 |
| 性能 | 完成投影对每个已归档对象多一次 `git show HEAD:<path>`；`_run_record_pending` 在需要核内容身份时多读一次快照并起若干 git 子进程 | 未做大项目基准；沿用 §8 的"正确性优先"取舍 |
| "记录被完全抹掉"、"多实例并发待提交"、"`secret_ref` 值通道"、"业务语义正确性" | 沿用 §8/§12.6 的已声明边界 | `inspect`/repair 面、宿主策略、目标项目自身 |
| 发布、版本 bump、发行树重建、提交 | 本轮**未执行**（未提交、未升版本、未发布） | 由人发起 |

### 13.9 结论

**候选已具备独立复验条件；最终实际可用性结论交由下一独立会话判断。**

> 复核轮（§14–§23）修复了独立复验指出的十四条阻断缺陷；本节结论以 §23 为准。

- `K01A/B/C`、`K02`、`K03B/C/D`、`K04`、`K05C/D` 十条由红转绿；`K03A/E/F`、`K05A/B`、
  `J02`/`J07`/`J09` 保持绿；全量公开入口验收 79/79。
- 共同根因收敛为四个单一实现：`runs.record_group` + `runs._content_identity_problems`（记录身份与完整性、
  **先于**写 done）、`tasks.index_conflicts`（操作前三份身份）、`tasks._commit_paths(expected_ids=…)`
  （提交前后 git 内容身份）、`runs._closing_object_snapshot` + `runs._closing_ref_problem`
  （可移植的结案责任快照）。
- 没有已知的错误提交、错误完成或用户索引丢失：本轮每条修复都有"阻断时 HEAD 未移动、索引条目不变、
  干净克隆与原目录同结论"的独立事实。
- 本节不宣布 wf 无缺陷；剩余项见 §13.8（已声明边界与本轮不动的范围）。

## 14. 复核轮：独立复验指出的两条阻断缺陷（2026-12-14，同一候选）

> 输入是独立复验会话对 §13 候选的两条判定为**阻断**的缺陷（均为真实项目 + 公开入口复现）：
> ① 普通任务归档重试会清除用户对**同一路径**的独立暂存（旧问题，0.0.80 实装即成立）；
> ② 必需产物经换行转换后，同一 HEAD 在原目录判完成、在干净克隆判未完成（候选保留了这个错误提交）。
> 本轮先按公开入口**独立复现**两条，再改实现；§13 的十条 K 修复不回退。

### 14.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；本轮未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`、`tasks.py`（`cli.py`/`protocol.py` 保持 §13 状态，`gates.py` 未改） |
| 上位/用户文档 | `wf-framework-mechanism.md`（§5.3、§7.4）、`payload/workflows/quick-reference.md` |
| 测试改动 | `scripts/tests/wf_runtime/test_archive_commit_consistency.py`（见 §14.4：一条既有断言与上位契约真实冲突，已按更强契约改写并新增一条） |
| 作者侧验收材料 | 未改（`scripts/tests/wf_acceptance/*` 与 §12 原样） |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `fc8910b03420384f0421c265f0328c6178a1fa13b0cad3cf4c425421a12635e8` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `c17b9277b85d62229e2de4b0c54e1401b1dead9cd7290d41815809c8760ea0c0` |
| `docs/workflows/wf-framework-mechanism.md` | `9b1f5bc7b1be811c125b85684dc4af7847fea051b66942e325c910ecd011bcb2` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `6aba97f8f95b32b00c731a9f4ac3b69c5037188596abf58a6a2104066128883c` |
| `scripts/tests/wf_runtime/test_archive_commit_consistency.py` | `8ed760045460e914e156ef5b2713899aa8fcf135a8f3dbade6ddb5fd4dde561a` |

### 14.2 缺陷 1：归档重试清除同路径独立暂存

**复现（公开入口，`--deploy dev`）**：轻量任务 Check 通过 → `archive --draft` → 对同一交付文件再加一行并
`git add` → 把工作树写回已检查版本（HEAD/索引/工作树三份内容不同）→ `commit-msg` hook 拒绝第一次提交 →
移除 hook 后按同一份决定重入 `archive`。

| 事实 | 修复前（§13 候选） | 修复后（本候选） |
|---|---|---|
| 第一次调用 | `WF_PERSISTENCE_FAILED stage=archive.business`，索引 `100644:748d6134…`，HEAD 未动 | `WF_WORKSPACE_UNRESOLVED`，`facts.conflicts[0]` 给 index/head/worktree 三份身份，索引 `100644:748d6134…`，HEAD 未动 |
| 重试（无 hook） | `WF_OK`；索引从 `100644:748d6134…` 变成 `100644:c7aa9fc4…`；`MM` 变干净；`git rev-list` 全部提交里都找不到 `748d6134…` | `WF_WORKSPACE_UNRESOLVED`；索引仍是 `100644:748d6134…`；`MM` 保持；没有新提交 |

**根因**：`_commit_paths` 只按"HEAD vs 工作树"决定暂存，`git add -A` 把同路径的索引换成工作树内容，索引快照
只在**失败**分支恢复——提交成功那条路径上用户的独立暂存永久消失。§13 只给实例记录组加了这道核对，
`archive`/`task-abandon`/`stop` 的业务段与记录段没有。

**修复**：`tasks.index_conflicts` 接入 `_commit_paths`（**所有**提交路径），在**任何索引写入之前**按三份身份
判定；冲突即 `WF_WORKSPACE_UNRESOLVED`（tier `needs_decision`）并给"提交它或 `git restore --staged <path>`
后重入"的出口，索引与工作树原样。实例记录组原有的 `index_conflicts` 预检保留（那条路径给出的是
`persisted=false` 回执，形状不变）。

### 14.3 缺陷 2：换行转换后同一 HEAD 的完成结论随检出不 同

**复现（公开入口）**：`.gitattributes` 写 `cases.md text`、项目 `core.autocrlf=true`；用 CRLF 字节写必需
`step_artifact` → Check → 归档 → `run advance` → 授权 `run finish`；再克隆到另一路径（默认 LF 检出）并部署
同一候选。

| 事实 | 修复前（§13 候选） | 修复后（本候选） |
|---|---|---|
| `run finish` 回执 | `persisted=true`（done 已入库） | `persisted=true`（身份是 `git_blob`，HEAD 条目与记录身份一致） |
| 步骤记录摘要 vs HEAD blob | `sha256:5a858546…`（CRLF 工作树字节）vs `sha256:3a9ed973…`（LF blob）——从不相等 | 新记录另记 `git_blob=100644:<lf-blob>`；`digest` 保留 Check 核过的工作树字节摘要（K01C 的断言仍成立） |
| 原目录 `complete` | `true`（靠"工作树字节等于记录摘要"这一条） | `true`（靠 Git 内容身份） |
| 干净克隆 `complete` | `false`，`next` 要求"补授权续做"，重入 `run finish` 仍 `persisted=false` | `true`；`next` 是只读结论；同一 HEAD 两条检出结论一致 |
| 0.0.79/0.0.80 存量记录（只有原始摘要、且被转换过） | 原目录 `complete=true`、克隆 `false`（同一缺陷的历史形态） | 原目录与克隆**都** `complete=false`；`run finish` `persisted=false`；`content_problems` 报 `recorded digest is not the Git content identity…`，出口是 `inspect` 核对后由人 `run terminate` 接管 |

**根因（三处叠加）**：
1. `_step_outputs` 记录的是工作树原始字节摘要，而提交/HEAD 里是 Git 转换后的 blob；
2. "已满足"判定含一条"工作树字节 == 记录摘要且 HEAD blob == 工作树 blob"的分支——其中"工作树字节 == 记录摘要"
   随检出变化，于是同一 HEAD 给出相反结论；
3. 已提交成员被排除在 `post_satisfied` 的核对范围外，提交树只按"工作树形态"核对过，从未与**记录身份**比较。

**修复**：
- 记录身份分两层：`digest`（Check 核过的工作树字节）+ 新落盘的 `git_blob`（同一内容的**仓库形态** `mode:blob`，
  `run advance` 推进时记录）；
- `_content_in_head` / `_content_identity_problems` 只用 **Git 内容**判定（`git_blob` → HEAD 条目；只有
  `digest` 的旧记录 → HEAD blob 字节摘要或工作树内容的**仓库形态**摘要），删掉"工作树字节单独成立"的分支；
- `_commit_paths` 的 `expected_ids` 对记录过 `git_blob` 的成员取**记录身份**（提交树必须等于它，不再只看工作树副本）；
- `finish` 的步骤面重核与 `_artifact_digest_changes` 同样按记录身份比较（CRLF 检出不再被报成"内容变了"）；
- 旧记录"摘要无法用 Git 内容表示"是**不可能完成**的记录：在写 done 之前阻断，出口单独措辞（`inspect` +
  `run terminate` 接管），不靠恢复工作树字节假装解决。

### 14.4 唯一改动过的既有测试（冲突记录，不是弱化）

`scripts/tests/wf_runtime/test_archive_commit_consistency.py::StagedDigestTest.test_failed_commit_restores_the_developers_staging`
原来断言：同路径分块暂存 + 工作树已改 → `_commit_paths` **仍会** `git add` 并提交、失败后 `facts["command"]
== "git commit"` 且 `index_restored`。它与本轮上位契约（"同路径独立暂存必须在任何索引写入之前阻断"）真实冲突：
两者不能同时成立。处理：

| 项 | 内容 |
|---|---|
| 冲突依据 | 复核缺陷 1 的公开复现证明"先 add 再失败恢复"在**成功**路径上会丢暂存；§5.3 改为所有提交路径先按三份身份拒绝 |
| 业务承诺 | **加强**：分块暂存不再有任何丢失窗口（旧断言允许的窗口被删除） |
| 新断言 | 新增 `test_same_path_staging_is_refused_before_any_index_write`（`WF_WORKSPACE_UNRESOLVED`、索引/HEAD 原样、`facts.conflicts`）；原用例改为"索引 == HEAD 时提交失败必须还原索引"（`facts.command=git commit`、`index_restored`、索引回到 HEAD 内容） |
| 证据 | 复现前后索引 blob（`748d6134…` 不变 vs 变成 `c7aa9fc4…`）；单测 3006 项全绿 |

### 14.5 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过          exit=0（15 个 K 场景全绿，H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)            exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial   # r31r34 10/10、r35r37 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative
# → 52 单元（6 套件 + 2 流程 + 44 repro）fail=0，GATE-OK
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
# → 12/12，GATE-OK
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
# → 1/1（green + 红模注入），REPRO_ELIGIBLE=instance-task-phases，GATE-OK
```

六项一致性校验与 §13.7 同（`validate-wf-docs` / `wf-protocol-docs --check` / `validate-wf-design` /
`check-wf-analysis` / `validate-skills` / `check-doc-refs` 全绿）；`build-wf-release.py --verify` 仍按预期红
（源码领先 0.0.80，差异含本轮两个运行时文件）。两条缺陷的独立复现脚本属于作者侧排障材料（临时目录，
不入库、不进安装清单、不新增运行时分支）。

### 14.6 更新后的边界（承接 §13.8）

| 项 | 现状 | 出口 |
|---|---|---|
| 同路径独立暂存（**所有**提交路径） | 提交前阻断，索引与工作树原样；不再有"先 add 再恢复"的窗口 | 提交它或 `git restore --staged <path>` 后重入；工具不 reset、不覆盖 |
| 旧记录（0.0.78/0.0.79/0.0.80）的产物身份 | 只有原始字节摘要；经换行/过滤器转换过的记录**不可能**被证明 | `inspect` 只读核对后由人 `run terminate` 接管，或按新身份重新验收后重建实例 |
| 旧记录里"工作树字节 == 记录摘要"的假阳性 | 已删除该分支：完成判定只看 Git 内容 | 同一 HEAD 在原目录/克隆/不同换行检出给出同一结论 |
| 0.0.80 存量 `closing.objects` 绝对路径 | 仍判 `unverifiable`（K05D） | `inspect` 诊断；不追溯改写历史 |
| 分组提交里"记录组之外的可选产物" | 无记录身份时 fail-closed 阻断（§13.8） | 同上 |

**结论**：两条复核缺陷在本候选上不再成立（复现结果见 §14.2/§14.3 的"修复后"列），§13 的十条 K 修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论仍交由下一独立会话判断。

### 14.7 交接状态

- 两条复核缺陷在本候选上不再成立：缺陷 1 两次调用都阻断且索引不变（`748d6134…`）；缺陷 2 的同一 HEAD 在
  原目录与 LF 克隆里结论一致（新记录两侧 `complete=true`；0.0.80 存量记录两侧 `complete=false`）。
- 复现脚本是本会话的**临时排障材料**（`/var/tmp` 下，未入库、未进安装清单、未新增运行时分支）。
  第二轮（§15）与第三轮（§16）复核又各自发现两条同类缺陷，复现建议一并固化为场景
  （`K06` 同路径暂存 × 归档记录段续做、`K07` 旧版换行记录 × 终止接管（两处检出）、
  `K08` 接管提交失败后重入不得误报、`K09` CRLF 定义源 × 记录组与克隆可用性、
  `K10` 定义源退役 × 旧实例完成与恢复入口、`K11` 退役定义源 × 必需产物恢复），
  仍由作者侧会话决定落地方式。
  建议作者侧把这两条固化为正式场景（例如 `K06` 同路径暂存 × 归档重试、`K07` 换行转换 × 克隆完成一致性），
  本会话未改 `scripts/tests/wf_acceptance/scenarios.py`——前一会话的交付保持原样。
- 未提交、未升版本、未发布；`docs/workflows/wf-release/` 未改动；HEAD 仍 `c9b0ab74`。
- 同一候选的完整复验入口仍是 §12.5 的 `run.py` 命令 + §14.5 的套件命令；若复核方要重放两条缺陷，按
  §14.2/§14.3 的步骤即可（公开入口 + 独立 Git 事实）。

## 15. 第二轮复核：记录段目录展开与旧记录接管死出口（2026-12-14，同一候选）

> 输入是独立复验会话对 §14 候选的两条**阻断**判定（均为真实项目 + 公开入口复现）：
> ① 归档**记录段**续做仍会覆盖归档目录内 `prd.md` 的独立暂存（0.0.80 已存在的旧问题）；
> ② 旧版换行记录回执建议的 `run terminate` 接管被同一入口拒绝，形成死出口。
> 本轮同样先复现、再改；§13/§14 的修复不回退。

### 15.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`、`tasks.py`、`protocol.py` |
| 上位/用户文档 | `wf-framework-mechanism.md`（§5.3、§7.4）、`payload/workflows/{instance-flow,quick-reference}.md` |
| 作者侧验收材料 | 未改（`scripts/tests/wf_acceptance/*`、§12 原样）；单测文件未改（本轮没有既有断言需要改写） |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `64c8477523031b6ff4fbff66fb63226a4e9c4c90af20d9d6e005b52504d05f38` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf-framework-mechanism.md` | `3b9bcc49205983d275d63c16d430af5007fbf3e4fe2e87bc43f7dfeebce8d042` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | `701aa006d095c08639d09d2fab21b020d51f5d0e3bea31119c5cedd709945367` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `bb7b9014ce5ba62fb4201a20be85b586a9467fba3b4db122472c6b748c6dec49` |

### 15.2 缺陷 3：归档记录段重入覆盖归档目录内 `prd.md` 的暂存

**复现**：轻量任务 Check → `archive --draft` → `pre-commit` hook 只拒绝 `.wf/tasks/archive/**` 的提交 →
首次回执 `WF_PERSISTENCE_FAILED stage=archive.record`（业务提交已落地）→ 改归档目录里的 `prd.md` 并
`git add` → 把工作树写回原字节 → 按 `status --task` 提示只带任务 ID 重入 `archive`。

| 事实 | 修复前（§14 候选） | 修复后（本候选） |
|---|---|---|
| 重入回执 | `WF_OK`（记录组已提交） | `WF_WORKSPACE_UNRESOLVED`，`facts.paths`/`facts.conflicts` 点名该 `prd.md`（`index`/`head`/`worktree` 三份身份），`index_untouched=true` |
| 索引条目 | `100644:25836ea9…` → `100644:646d9cdb…`（被工作树覆盖） | `100644:25836ea9…` 原样 |
| `git status` | `AM` → 干净 | `AM` 原样 |
| 暂存内容是否进过任何提交 | 否（`git rev-list` 全部提交都找不到） | 否（本来就没提交，且现在不动索引） |
| HEAD | 前移（记录组提交） | 未移动 |

**根因**：记录段把**归档目录**交给 `_commit_paths`，`git add -A -- <dir>` 会重写目录下每个文件的索引；
而 `index_conflicts` 用请求的**目录名**去 `_index_entries`（键是文件路径）与 HEAD 树（键是文件路径）
里查，两侧都取不到 → `索引 == HEAD` 误判成立 → 冲突漏过。

**修复**：`tasks.index_conflicts` 先把请求范围**展开成具体文件**（索引条目 ∪ HEAD 条目里落在该范围内的
文件，与 `_restore_index` 同一语义），再逐文件比较三份身份；`索引条目 == 工作树 git 身份`（含"两侧
都没有该条目"）才视为幂等，其余一律阻断。

### 15.3 缺陷 4：旧版换行记录的终止接管死出口

**复现**：`wf-v0.0.79` 真实创建并结案（必需产物 CRLF 写入、Git 存 LF）→ HEAD 记录 `normal/done`、无
`closing.objects`、步骤记录无 `git_blob` → 换装候选 → 原目录与 LF 克隆都判未完成 → 按回执执行
`inspect` 与 `run terminate`。

| 事实 | 修复前（§14 候选） | 修复后（本候选） |
|---|---|---|
| `status --run` 的 `next` | 记录组"尚未提交"，让去补授权后重入 `run finish` | 明说"成员身份无法用 Git 内容证明、补授权补不回来"，指向 `inspect` 后 `run terminate` 接管 |
| `run terminate` | `WF_ACTION_INCOMPLETE`（"这次结案由 `run finish` 发起"），HEAD 未移动 | `WF_OK persisted=true`，恰一次提交（实例记录），`closing.mode=abnormal` + `closing.takeover`，克隆 `complete=true` |
| 0.0.80 形态（额外绝对引用） | 同一拒绝 | 接管落地（HEAD 前移、记录按异常终止入库），实例按 §12.3 K05D 仍判 `unverifiable`（绝对引用不可核对），出口 `inspect`；**不**宣称完整完成 |

**根因（两处叠加）**：
1. 接管判据 `_normal_closing_incomplete` 用的是 `_artifact_digest_changes`（工作树字节），旧记录把工作树
   字节当身份时它报"未变化"→ 接管被拒；而提交判据已按 Git 内容拒绝 → 两条判据不同源，回执推荐的出口
   被同一入口挡回。
2. 即使接管成立，实例记录**在写 done 之前**被"已在 HEAD 满足"判定排除（接管改写只发生在内存里，写盘
   在判定之后），于是提交清单缺记录、提交后核对又发现它没进 HEAD → `persisted=false`。

**修复**：
- 接管判据与提交判据**同源**：新增 `_record_group_gap`（`record_group` + `_content_identity_problems`），
  `_normal_closing_incomplete` = 缺件 或 **不可能补齐**的内容身份问题；"内容被改、恢复原字节即可"仍由
  `run finish` 续做（不给终止绕过内容核对的通道）。接管只对**已固定**的记录组开放（没走到固定步骤的中断
  不能被换成异常终止）。
- 实例记录**不参与**提交前的"已在 HEAD 满足"判定：它的最终字节在写 done 之后才确定，幂等交给
  `_commit_paths` 按提交时刻的 HEAD/工作树比较。
- 读取入口与执行入口给同一条出口：`instance_settlement` 新增 `record_missing`/`record_unprovable`，
  `protocol.run_view` 投影、`next_for_run` 与 `_settlement_resume_command` 对"正常结案已不可能补齐"
  统一指向 `run terminate`（缺件/不可证明都不是补授权能解决的）。

### 15.4 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过      exit=0（15 个 K 全绿；H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)        exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial   # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative  # 52 单元（含 44 repro）fail=0，GATE-OK
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green   # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both      # 1/1
```

六项一致性校验与 §13.7 同（全绿）；`build-wf-release.py --verify` 仍按预期红（源码领先 0.0.80）。

**本轮没有改写任何既有单测断言**：`test_required_output_before_archive::ClosingModeResumeTest` 的合成夹具
（无固定记录组、无项目文件）在新判据下会被当成"缺件"而放行接管，本轮改为"接管只对**已固定**的记录组
开放"后该用例原样通过——这是判据收紧，不是改断言迁就实现。

### 15.5 更新后的边界（承接 §14.6）

| 项 | 现状 | 出口 |
|---|---|---|
| 同路径独立暂存（所有提交路径，含**目录请求下的子文件**） | 提交前按文件阻断，索引与工作树原样 | 提交它或 `git restore --staged <path>` 后重入 |
| 未固定记录组的中断 | 不开放接管（避免把"还没走到固定步骤"换成异常终止） | 重入原命令把记录组固定下来 |
| 正常记录组"不可能补齐"（缺件 / 身份无法用 Git 内容表示） | 接管可执行，按异常终止落库并写 `closing.takeover`；读取/执行入口给同一出口 | `inspect` 只读核对 → `run terminate` 接管 |
| 0.0.80 存量绝对 `closing.objects` | 接管可落地，但实例按 K05D 仍 `unverifiable`（只给 `inspect`） | 不追溯改写历史；由人按治理问题核对 |
| 旧记录（无 `git_blob`）的产物身份 | 只有原始摘要；经换行转换过的记录不可能被证明 | 同上（接管）或按新身份重新验收后重建实例 |

**结论**：两条新复核缺陷在本候选上不再成立（§15.2/§15.3 的"修复后"列）；§13/§14 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 16. 第三轮复核：接管判据与检出的耦合、失败回写留下假完成态（2026-12-14/15，同一候选）

> 输入是独立复验会话对 §15 候选的两条**阻断**判定：① 旧版换行记录在 **LF 干净克隆**里仍无法接管
> （接管判据只在 CRLF 检出成立）；② 接管提交失败后按回执重试**误报已持久化**（HEAD 未移动）。
> 本轮先按公开入口复现、再改；§13–§15 的修复不回退。

### 16.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`（本轮只改它；`tasks.py`/`protocol.py` 保持 §15 状态） |
| 上位/用户文档 | `wf-framework-mechanism.md`（§5.3、§7.4）、`payload/workflows/instance-flow.md` |
| 作者侧验收材料/单测 | 未改 |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `2411ea89ecd0b01f14305c925bef3b629fb8cfcbe5810a073b44adbab29486f0` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf-framework-mechanism.md` | `34fc0b17fa4e572c439093061d74a5d3972a25c3d460425abf24daada9e1a6cc` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | `3ae82938b2cfae3fe351cbeb4f8099d7263b4ea809111b9d5504ecd321d68501` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `bb7b9014ce5ba62fb4201a20be85b586a9467fba3b4db122472c6b748c6dec49` |

### 16.2 缺陷 5：LF 干净克隆无法接管旧版换行记录

**复现**：`wf-v0.0.79` 真实创建并结案（工作树 CRLF、Git blob LF、步骤记录只有原始字节摘要）→ 克隆到另一
绝对路径（LF 检出同一提交）→ 两处各自换装候选 → `inspect` 后 `run terminate`。

| 事实 | 修复前（§15 候选） | 修复后（本候选） |
|---|---|---|
| LF 克隆 `status --run` 的 next | 「记录组尚未提交：补授权后重入 `run finish`」（把不可证明当成授权缺口） | 「成员身份无法用 Git 内容证明、补授权补不回来」→ `inspect` → `run terminate` 接管 |
| LF 克隆 `run terminate` | `WF_ACTION_INCOMPLETE`（"这次结案由 `run finish` 发起"），HEAD 未移动 | `WF_OK persisted=true`，恰一次接管提交，HEAD 前移 |
| CRLF 原目录 `run terminate`（对照） | `WF_OK persisted=true` | `WF_OK persisted=true`（不受影响） |

**根因**：`_content_identity_problems` 只在"**工作树字节** == 记录摘要、而仓库形态不同"时才把该记录归为
"摘要不是仓库形态"（不可证明）；LF 检出里工作树字节就是仓库形态，于是被判成"内容被改"（可恢复），
`_unprovable_content_problem` 把它排除在接管条件外——判据与检出耦合。

**修复**：再加一条**与检出无关**的事实——本检出对该路径**没有独立改动**（工作树的仓库形态 == HEAD 条目）
而记录摘要仍不等于 HEAD 内容时，该摘要不可能由 Git 内容产出，同样归入"不可证明"。两条任一成立即
`record_unprovable`，接管在两个检出处都成立。

### 16.3 缺陷 6：接管提交失败后重试误报已持久化

**复现**：0.0.79 实例的 CRLF 原目录 → 换装候选 → `commit-msg` hook 拒绝第一次 `run terminate` 提交
（`WF_PERSISTENCE_FAILED stage=run.record`）→ 移除 hook → 按回执仅凭实例 ID 重试。

| 事实 | 修复前（§15 候选） | 修复后（本候选） |
|---|---|---|
| 失败后磁盘记录 | `closing.mode=abnormal` + `action.state=done`（旧动作原样留下） | `closing.mode=abnormal` + `action.state=persist_pending` |
| 重试回执 | `WF_OK persisted=true`，`status --run` 也 `complete=true` | `WF_OK persisted=true`，但**确实写入了一笔接管提交**（提交数 7→8） |
| HEAD | 未移动，仍是 `normal/done` | 前移，HEAD 记录 `abnormal/done` |
| HEAD 与工作树记录 | 不同（工作树是未提交的接管记录） | 相同 |

**根因（两处叠加）**：
1. `_persist_run_records` 的失败回滚把 `pending_run` 原样写回——接管路径的 `pending_run` 里
   `action.state` 还是 0.0.79 的 `done`，于是磁盘上留下"done + 异常结案模式"的假完成态。
2. `_run_record_pending` 只核"HEAD 里有一条 done"，不核工作树记录是否就是那条；接管改写后
   HEAD 仍是 `normal/done`、工作树是 `abnormal` 接管记录，完成判定用 HEAD 的 done 与工作树的
   mode 混着判 → 直接 `complete=true`。

**修复**：失败回滚**一律**把动作放回 `persist_pending`（`next_step=persist_record`），磁盘上不再出现
假完成态；`_run_record_pending` 增加"工作树实例记录与 HEAD 一致"这一条——有未提交改写即记录组未闭合，
重入只会补一次接管提交，命中后才报完成。

### 16.4 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0（15 个 K 全绿；H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 仍按预期红（源码领先 0.0.80）；工作区无未跟踪文件。

### 16.5 更新后的边界（承接 §15.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 旧记录（只有原始摘要）的"不可证明"判定 | 与检出无关：CRLF 检出、LF 克隆、另一台机器给同一结论 | 接管（`inspect` 后由人 `run terminate`） |
| 旧记录 + 该路径在本检出无独立改动但内容 != 记录摘要 | 归为"摘要不是仓库形态"（不可证明）→ 允许接管。**代价**：若用户曾把改后的产物**提交**进 HEAD，也无法与"记录本身不是仓库形态"区分；接管是**人显式发起**并写入 `closing.takeover` 的异常收尾，不宣称产物完整 | 人决定：`inspect` 核对后接管，或按新身份重新验收后重建实例 |
| 接管提交失败 | 动作停在 `persist_pending`，磁盘无假完成态；重入只补一次提交 | 修好 Git 问题后重入同一入口 |
| 完成判定 | 要求 HEAD 记录 `done` **且**工作树记录与 HEAD 一致；HEAD 与工作树的结案模式不再混用 | — |

**结论**：两条新复核缺陷在本候选上不再成立（§16.2/§16.3 的"修复后"列）；§13–§15 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 17. 第四轮复核：CRLF 定义源被判成漂移，结案后别的检出拿不到定义（2026-12-15，同一候选）

> 输入是独立复验会话对 §16 候选的一条**开发阻断**：`.gitattributes` 把 `.wf/user-workflows/*.md` 声明为
> `text eol=crlf`、定义源以 CRLF 写入（尚未跟踪）时，定义源被判成"已被修改"，`run finish` 草稿遗漏它、
> 结案提交缺这份定义；干净克隆里旧实例 `complete=true`，但 `definition validate`/`run create` 全部
> `WF_PATH_INVALID`，无法用该定义开下一实例。§16 的六条修复不回退。

### 17.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`（本轮只改它） |
| 上位文档 | `wf-framework-mechanism.md`（§5.3、§7.4 的定义源漂移措辞） |
| 作者侧验收材料/单测/用户文档 | 未改 |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `bd859149c8e34b85bfda273063a0b982665e8b15e848bcbc86ac0812dfbc2c2b` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf-framework-mechanism.md` | `c246ef90d5b1e6c0d5d434aed74cf85f919e38cc5f87b728dd1d13419671f839` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | `3ae82938b2cfae3fe351cbeb4f8099d7263b4ea809111b9d5504ecd321d68501` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `bb7b9014ce5ba62fb4201a20be85b586a9467fba3b4db122472c6b748c6dec49` |

### 17.2 缺陷 7：CRLF 定义源被判成漂移

**复现**（隔离项目，公开入口）：提交 `.gitattributes` = `.wf/user-workflows/*.md text eol=crlf` → 用 CRLF
字节写 `demo-flow.md`（未跟踪）→ `run create` → 步骤/归档/推进 → `run finish --draft`。

| 事实 | 修复前（§16 候选） | 修复后（本候选） |
|---|---|---|
| `run finish --draft` 的记录组 | `[run.json, definition.md]`——**缺定义源** | `[demo-flow.md, run.json, definition.md]` |
| `run finish` | `WF_OK persisted=true`（定义源被静默排除） | `WF_OK persisted=true`，且结案提交包含定义源 |
| HEAD 里的定义源 | 不存在 | `git cat-file` 摘要 = `sha256:754a2a08…` = 实例记录固定摘要 |
| 干净克隆 `definition validate` / `run create --creation-draft` | 均 `WF_PATH_INVALID` | 均 `WF_OK` |
| LF 对照（同一 `.gitattributes`，LF 写定义源） | 正常入库 | 正常入库（未受影响） |

**根因**：创建时 `_definition_text` 以**文本模式**读定义源（`\r\n` → `\n`），`definition.digest` 因此是
**规范化后**的摘要；`_definition_source_drift` 却用工作树**原始字节**算摘要。`text eol=crlf` 下同一份
未改动内容永远不相等 → 判成漂移 → `record_group` 把它排除（`dropped` 不记条目，因为记录组尚未固定），
结案草稿与提交都漏掉它。独立复核已用 `git hash-object` 证明：定义源经 Git 转换后的 blob 与快照一致。

**修复**：漂移判定改用**仓库形态摘要**（`_repo_form_digest`：`hash-object` 后的 blob 字节摘要）与快照
摘要比较，判定与检出无关；LF 项目走"原始字节相等即未漂移"的快路径，不为此起 git 子进程。真正的内容
改动仍改变仓库形态（照旧判漂移），只改换行不算改动（Git 本身也不存这种差异）。

### 17.3 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0（15 个 K 全绿；H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 仍按预期红（源码领先 0.0.80）；工作区无未跟踪文件。
§16 的两条接管修复在本轮复跑中保持成立（0.0.79 原目录与 LF 克隆各自接管成功；接管提交连续失败后
仅凭实例 ID 重入恰好一笔 `abnormal/done` 提交）。

### 17.4 更新后的边界（承接 §16.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 定义源漂移判定 | 与检出无关：比较**仓库形态**摘要；换行规则（`text eol=crlf`、`core.autocrlf`）不造成假漂移 | 真正的编辑仍判漂移并从有效组排除（`definition_source_drifted`） |
| 只改换行 | 不算漂移（Git 不存这种差异），定义源随组入库 | 无 |
| 仓库形态算不出（不在 Git 仓库里） | 退回原始字节比较，宁可报告漂移 | 由人核对 Git 状态 |

**结论**：本轮复核缺陷在本候选上不再成立（§17.2 的"修复后"列）；§13–§16 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 18. 第五轮复核：定义源退役让旧实例重新变成"待结案"，接管改写正常结案（2026-12-15，同一候选）

> 输入是独立复验会话对 §17 候选的一条**开发阻断**：实例正常结案后，用户把已退役的可复用定义删掉
> （`git rm` 提交），原目录与干净克隆里的旧实例都变回 `complete=false`、`run finish` 报
> `persisted=false`，`ready` 指向 `run terminate`；照做会把已验证的正常结案改写成 `abnormal/done`。
> 这是相对 0.0.80 的**产品回退**（0.0.80 在同一退役操作后仍读到完整正常结案）。

### 18.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`（本轮只改它） |
| 上位文档 | `wf-framework-mechanism.md`（§7.4「记录组与用户定义源」） |
| 作者侧验收材料/单测/用户文档 | 未改 |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `e37b63ce27b30fb56ffb3319bbd035330fd2b9f5a6567dbcaf72143cbbc68c1b` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf-framework-mechanism.md` | `2417c1338b7aba667921517e2f7b1ca3d096ec1ef58550e03608dcfca9b264a5` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | `3ae82938b2cfae3fe351cbeb4f8099d7263b4ea809111b9d5504ecd321d68501` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `bb7b9014ce5ba62fb4201a20be85b586a9467fba3b4db122472c6b748c6dec49` |

### 18.2 缺陷 8：定义源退役让旧实例重新变成"待结案"

**复现**（公开入口）：建实例 → 正常结案（定义源、固定快照、实例记录同一提交入库）→ 提交定义源新版 →
`git rm` 提交退役 → 在原目录与另一绝对路径的干净克隆里查询旧实例，并执行 `ready` 指向的
`run terminate`。

| 事实 | 修复前（§17 候选） | 修复后（本候选） |
|---|---|---|
| 原目录 `status --run` | `complete=false`，`next` 指向"身份无法证明 → `inspect` → `run terminate` 接管" | `complete=true`，`next` 是只读结论（`run locate`） |
| 原目录 `run finish` | `WF_OK persisted=false`，`missing_files=[.wf/user-workflows/demo-flow.md]` | `WF_OK persisted=true` |
| 干净克隆 `status --run` | `complete=false`（同一误判） | `complete=true` |
| `ready` | 「有 1 个实例的记录组未入库：先重入 `run terminate …`」 | 「没有可直接接续的对象」 |
| 执行 `run terminate` | 生成新提交，唯一改动是把记录从 `normal/done` 改成 `abnormal/done`（`closing.takeover`） | 返回已完成，**HEAD 不移动**（没有任何改写） |

**根因**：`record_group` 只在"定义源仍存在且检测到漂移"时才把它从固定组排除；文件被删后该路径仍留在
**完整性集合**里，`_run_record_pending` 于是用"当前 HEAD 没有这个路径"覆盖"结案时它已在同一提交"的
事实；同一缺口又进入 `_record_group_gap`，被当成"不可能补齐"，于是接管放行，把正常结案改写成异常终止。

**修复**：用户定义源**不进入完成判据**，也不进入"记录组不可能补齐"的判据——它随结案入库只是为了让别的
检出能继续用这份定义；实例是否完整由**实例记录 + 固定定义快照（+ 固定组里的实例产物）**证明。
提交期的完整性仍包含它（草稿、授权、提交后核对都照旧要求它入库，§17 的 CRLF 修复不回退）。

### 18.3 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0（15 个 K 全绿；H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 仍按预期红；工作区无未跟踪文件。§17 的 CRLF 定义源
修复在本轮复跑中保持成立（草稿含定义源、结案提交与其一致、克隆可 `definition validate`/`run create`）。

### 18.4 更新后的边界（承接 §17.4）

| 项 | 现状 | 出口 |
|---|---|---|
| 用户定义源与实例完成 | **不参与**完成判据，也不作为接管前提；退役/更新只影响下一次选择 | 无（正常结案保持完整） |
| 结案时定义源入库 | 提交期完整性仍要求它在记录组里（草稿/授权/提交后核对） | 未授权/缺件时照旧阻断，出口见 §15.5 |
| 固定定义快照 | 仍是完成判据的一部分（实例自有证据）；缺失/损坏仍阻断并给 `inspect` | `run terminate` 接管（§16.5）或按新身份重建 |

**结论**：本轮复核缺陷在本候选上不再成立（§18.2 的"修复后"列）；§13–§17 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 19. 第六轮复核：定义源退役后，恢复必需产物被要求补回旧定义（2026-12-15，同一候选）

> 输入是独立复验会话对 §18 候选的一条**恢复阻断**：正常结案后定义改名/退役不再让旧实例回到待结案
> （§18 已通过），但同一实例后来需要恢复必需产物时，`run finish` 仍要求补回**已退役的定义源**；
> `run terminate` 也拒绝接管，恢复因此死锁。

### 19.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`（本轮只改它） |
| 上位文档 | `wf-framework-mechanism.md`（§7.4） |
| 作者侧验收材料/单测/用户文档 | 未改 |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `c6b9a22c46552fc637c4ec2b5be0572f3f4fe6fe991e477147d8a9dbd1ba5724` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf-framework-mechanism.md` | `970b18b5d289863b5c6ca79b20eba31eb38056ebe6342e79211fe6e062ed75d8` |
| `docs/workflows/wf/payload/workflows/instance-flow.md` | `3ae82938b2cfae3fe351cbeb4f8099d7263b4ea809111b9d5504ecd321d68501` |
| `docs/workflows/wf/payload/workflows/quick-reference.md` | `bb7b9014ce5ba62fb4201a20be85b586a9467fba3b4db122472c6b748c6dec49` |

### 19.2 缺陷 9：退役定义源卡住必需产物的恢复

**复现**（公开入口）：正常结案（定义源 + 固定快照 + 必需产物同一提交入库）→ 定义改名并提交（旧路径退役）
→ 提交必需产物的删除（模拟缺件）→ 从结案提交恢复该产物的精确字节 → `run finish --draft` → 按新草稿授权
→ `run finish` → `run terminate`。

| 事实 | 修复前（§18 候选） | 修复后（本候选） |
|---|---|---|
| 草稿 `records` | `[run.json, cases.md, definition.md]`（不含已退役源，符合预期） | 同左（不变） |
| 重新授权后 `run finish` | `WF_OK persisted=false`，`missing_files=[.wf/user-workflows/single-artifact.md]` | `WF_OK persisted=true`，`missing_files=[]` |
| `dropped` 事实 | 无 | `[{path: 定义源, reason: definition source is no longer present (retired)}]` |
| 恢复提交内容 | 无提交（HEAD 未动） | 恰好 `[run.json, cases.md]`；**没有**重新引入已退役的定义源 |
| `run terminate` | `WF_ACTION_INCOMPLETE`（"这次结案由 `run finish` 发起"）→ 死锁 | 已完成，不再需要接管 |
| 干净克隆 | `complete=false` | `complete=true` |

**根因**：§18 已把定义源排除在完成与接管判据之外，但 `record_group` 只在"源仍存在且漂移"时才把它从
**固定组**排除；源被删除后该路径仍留在 `required`（提交期完整性集合）里，于是 `missing_files` 恒非空、
提交被拒；同一缺口不进 `_record_group_gap`，接管也不成立。草稿只列磁盘上存在的路径，授权范围与实际
阻断条件因此不一致。

**修复**：固定组里的定义源在**磁盘上已不存在**时，同样从有效组排除并作为 `dropped` 事实报告
（`reason=definition source is no longer present (retired)`）。提交期完整性与草稿因此同源：只要求
记录 + 固定快照 + 固定组里的实例产物；已退役的定义源不再被要求补回，也不会被恢复提交重新引入。

### 19.3 本轮实测（同一候选，修复后）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0（15 个 K 全绿；H/J 无回归）

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 仍按预期红；工作区无未跟踪文件。§18 的退役正对照
（退役后原目录/克隆仍 `complete=true`、`run finish`/`run terminate` 不新增提交）与 §17 的 CRLF 定义源
修复在本轮复跑中保持成立。

### 19.4 更新后的边界（承接 §18.4）

| 项 | 现状 | 出口 |
|---|---|---|
| 固定组里的定义源已被删除/改名 | 从有效组排除并记 `dropped`；不要求补回、不被恢复提交重新引入 | 无（恢复照常进行） |
| 固定组里的定义源仍在但内容已改 | 照 §17/§18：判漂移并排除（`definition_source_drifted`） | 恢复原字节或由人处置 |
| 提交期完整性 | 记录 + 固定定义快照 + 固定组里的实例产物；与草稿列出的路径同源 | 缺件/未授权照旧阻断（§15.5） |

**结论**：本轮复核缺陷在本候选上不再成立（§19.2 的"修复后"列）；§13–§18 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 20. 外部审查（针对 0.0.80 发行树）逐条核对 + 读取侧内容身份统一（2026-12-15，同一候选）

> 输入是一份针对 **0.0.80 发行树**的外部审查（P0-01/P0-02/P0-03/P1-01、J09/J07 来源问题、矩阵历史分层）。
> 核对方法：逐条对照**当前候选**（HEAD `c9b0ab74` + 未暂存工作区），不以报告给 0.0.80 的行号/场景数推断当前代码。
> 已由 §13–§19 修复并已由 K/H/J 场景覆盖的条目**不重复修**；只修仍在候选里成立的缺陷。

### 20.1 逐条核对表

| 审查条目 | 报告对象 | 当前候选核验 | 证据 / 处理 |
|---|---|---|---|
| **P0-01** 产物变化后仍提交残缺记录（A/B）；用户独立提交 v2 后 `finish` 直接完成（变体） | 0.0.80 | **已修**（§13.2）：`_content_identity_problems` 先于写 done；`_content_in_head` 按内容身份；`_commit_paths(expected_ids=…)`；`_run_record_pending` 核固定组 HEAD 身份 | `K01A`/`K01B`/`K01C` 绿（本轮复跑） |
| **P0-02** 固定快照被替换仍提交；`record_group` 把 `fixed_snapshot` 异常折成空 doc；`_run_record_pending` 只查快照存在；eol 克隆判据冲突 | 0.0.80 | 替换/缺件/漂移**已修**（§13，`K02`）；**eol 读取侧仍有残留** → 本轮修（§20.2） | `K02` 绿；`repro10` 前后证据见 §20.2 |
| **P0-03** 三份内容不同 / 未跟踪已暂存 / 已暂存删除被覆盖；J02 只测 HEAD==工作树 | 0.0.80 | **已修**（§13–§15）：`tasks.index_conflicts` 三份身份 + 目录展开；归档记录段同样受保护 | `K03A`–`K03F` 绿；§5.2 已加覆盖范围说明 |
| **P1-01** `closing.objects` 绝对路径 + `null` 摘要；完成判定跳过空摘要 | 0.0.80 | **已修**（§13）：项目相对路径 + HEAD 字节摘要；`_closing_ref_problem` 判 `unverifiable` | `K04`/`K05D` 绿 |
| J09 用 `deploy=release` → 0.0.80 发布后失效 | 0.0.80 验收脚本 | **已修**（§12.2）：来源固定为本地 tag `wf-v0.0.79` | `scenarios.py` 的 J09 现为 `deploy="wf-v0.0.79"`；本轮 J09 绿 |
| J07 历史分支构造失败时静默跳过 | 0.0.80 验收脚本 | **已修**（§12.2）：改为无条件断言，先自证 0.0.79 形态 | 本轮 J07 绿 |
| 矩阵 §1/§7/§11 过期交接信息、陈旧计数、J02 覆盖面被高估 | 矩阵 | **已处理**（§20.3）：历史横幅 + 顶部指针 + §5.2 说明 | 只标注，不改历史事实 |

### 20.2 本轮真缺陷：读取侧用工作树字节比较快照/定义摘要（eol 克隆结论自相矛盾）

**复现**（公开入口）：`.gitattributes *.md text eol=crlf` → 正常结案 → 克隆到另一路径（CRLF 检出）。

| 事实 | 修复前（§19 候选） | 修复后（本候选） |
|---|---|---|
| 克隆 `status --run` | `complete=true` 但 `all_steps_settled=false`（`fixed_snapshot` 用工作树字节比 `definition.digest`，CRLF 字节不同 → 判"快照不在"） | `complete=true` 且 `all_steps_settled=true` |
| 克隆 `run locate` 的 `definition_drift` | 误报漂移（`definition_drift` 用工作树字节） | `null`（两处检出同结论） |
| 在途实例 + CRLF 定义源（内容未改） | `definition_drift` 非空（误报） | `null` |
| Check 锚点的快照分量（`check.workflow_snapshot_digest`） | 随检出的换行转换而变（CRLF/LF 两个值） | 两处检出同值（验证：`anchor_identity.py`，`sha256:1fc5e48e…` 两侧一致） |

**根因**：写盘/提交/完成后核对用的是**仓库内容身份**（`definition.digest` 是规范化后的字节摘要），
而固定快照、漂移投影、创建动作后置核对与 Check 锚点直接拿**工作树原始字节**比较。同一份 HEAD
换个检出就得到相反结论（这正是 P0-02 的 eol 变体）。

**修复（不是四个补丁，是一条统一语义）**：
- 新增 `_content_identity_digest(root, relative, expected)`：工作树字节 == 期望值走快路径（LF 项目不起
  git 子进程）；否则取 `_repo_form_digest`（`hash-object` 后 blob 的字节摘要）；算不出退回原始字节。
  `_content_matches_record` 复用它。
- `fixed_snapshot`、`definition_drift`、`_run_step_done`（`write_snapshot` 后置）、`_definition_source_drift`
  统一走它；`check.workflow_snapshot_digest` 用它取锚点的快照分量。
- 语义写进机制稿 §5.3：**快照/定义内容的身份是仓库内容**，工作树字节只是它在某个检出处的表示；
  写盘、提交、重新检出与所有读取侧用同一语义，不靠"忽略差异"。

### 20.3 矩阵历史分层（应审查请求）

- 顶部说明改为：**当前候选结论以 §20 为准**；**已发布 = 0.0.80 发行树**；§1–§11 只属 0.0.79 轮。
- §1/§7/§11 标题加「历史」标注；§5.2 增说明：`J02` 只构造 `HEAD=v1 / Index=v2 / 工作树=v1`，
  三份互不相同/HEAD 不存在/已暂存删除由 §12.3 的 `K03A`–`K03F` 覆盖（已修）。
- 历史计数的准确性不改写；读者按横幅区分即可。

### 20.4 本轮实测（同一候选，修复后；串行、独占日志）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3006 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 按预期红；工作区无未跟踪文件。
（本轮曾有两次验证批次共用同一日志并并发跑过，读数自相矛盾；已终止并串行重跑，上面是串行结果。）

### 20.5 更新后的边界（承接 §19.4）

| 项 | 现状 | 出口 |
|---|---|---|
| 快照/定义内容的读取侧身份 | 与仓库内容一致（LF/CRLF 检出同结论）；`definition_drift` 不再因换行误报 | 真正的内容改动照旧判漂移/失效 |
| eol 项目旧版本算出的 Check 锚点 | 锚点快照分量改为仓库形态后与旧算法不同（一次性） | 旧 Check 判 stale → 重跑 Check 即可；LF 项目锚点不变 |
| `_repo_form_digest` 的写 | 对尚未入库的新内容会写一个松散 blob 对象（内容寻址，不改索引/工作树/引用） | 无 |
| 机制 vs AI 指引 | 本轮修的都是**机械事实**（内容身份、提交/完成判据），没有新增流程约束；阻断出口都是"事实 + 可选处置"，下一步仍由 AI/人决定 | — |

### 20.6 本轮候选摘要（覆盖 §19.1 的运行时表）

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `7622d774daaac363b8811032a37c353b18a2ce5fd55b5792102edc8d979c5bcc` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `308f156a0ab3979628018c6892637ce3b6a11e4e55bb1a06719b24ec2cfb8d11` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `5ad92cdc778e39057de843f03e5d8376370c2a17eccfd59dff2f921721d6dca1` |
| `docs/workflows/wf/payload/lib/wflib/check.py` | `b15daa38d215678ca086d93cbe2e37649b206202994b0a30a2595a8a4d67e60a` |
| `docs/workflows/wf-framework-mechanism.md` | `5c01d8b7b9ed9edce04184361c88176c6916e87eba61a41514820ab3c83b1276` |

**结论**：外部审查针对 0.0.80 指出的 P0/P1 条目在当前候选上已由 §13–§19 修复并由 K 场景覆盖；本轮
补上了它指出的 eol 读取侧残留并统一了内容身份语义。§13–§19 的修复与 H01–H06/J01–J09/R31–R37 回归保持
全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 21. 第七轮复核：pre-commit 改写内容与 done 记录一起入库 / 回执丢提交号（2026-12-15，同一候选）

> 输入：`run finish` 遇到会**重新暂存文件**的 pre-commit 格式化 hook 时，把未经 Check 核对的必需产物与
> `normal/done` 实例记录一起写进 Git，随后才返回失败（两个全新隔离项目均复现）。§13–§20 的修复不回退。

### 21.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`、`tasks.py`（`check.py`/`protocol.py` 保持 §20 状态） |
| 上位文档 | `wf-framework-mechanism.md`（§5.3） |
| 单测改动 | `scripts/tests/wf_runtime/test_archive_commit_consistency.py`（见 §21.4：一条边界用例按**更强**契约改写，新增一条 hook 改写用例） |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `c9aa0973f368606616949e0ae50816bf73c52f86ed58f2bec25b41b51ce95816` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `2173e0f94895e89b5ff32daf5ff9677c35a0d7bc587105ef97a72ae8670caba3` |
| `docs/workflows/wf/payload/lib/wflib/check.py` | `b15daa38d215678ca086d93cbe2e37649b206202994b0a30a2595a8a4d67e60a` |
| `docs/workflows/wf-framework-mechanism.md` | `85ca97afc2d535a8a042a26af4b8f44cc6de85d1e7ae81795d96299fea5b6248` |

### 21.2 缺陷 11：hook 改写的内容进了历史、done 已提交、回执丢提交号

**复现**（公开入口）：单步实例 + 必需 `step_artifact`（带行尾空白）→ Check/归档/推进 → `run finish --draft`
授权 → `pre-commit` 里 `sed -i 's/[[:blank:]]*$//' <artifact> && git add -- <artifact>` → `run finish`。

| 事实 | 修复前（§20 候选） | 修复后（本候选） |
|---|---|---|
| `run finish` 回执 | `WF_PERSISTENCE_FAILED stage=run.record`，`error=TaskError: WF_PERSISTENCE_FAILED`（提交号丢失） | 同码，但 `facts.commit_failure` 给出提交号与 `rolled_back`，`exit`/`exits` 说明"已从分支退回、HEAD 未前移" |
| HEAD | **已前移**，HEAD 记录 `normal/done`；HEAD 树产物 blob 与记录 `git_blob` 不一致 | **未前移**：那条提交已从分支退回（CAS），索引按提交前状态恢复 |
| 干净克隆 | 半份 done 提交可达，`complete` 报错/漏产物 | 没有那条提交；工作树记录退回 `persist_pending` |
| 移除 hook + 恢复原字节后重入 | 补交一次产物 | 补交一次产物（`persisted=true`），之后无新增提交 |

**根因**：`_persist_run_records` 先写 done 再提交；`_commit_paths` 的提交前核对发生在 `git add` 之前，
而 `git commit -- <路径>` 会**先跑 pre-commit**——hook 在这个窗口里改写并重新暂存文件，提交树因此
偏离预检身份；提交后的树核对只能事后发现（HEAD 已带着错误内容前移），且异常回执把底层 `TaskError`
的事实（提交号、路径）吞成一句 `TaskError: WF_PERSISTENCE_FAILED`。

**修复**（不是"再补一次核对"，而是把提交内容锁死在提交之前）：
1. **提交前门**：紧挨 `git commit` 之前再核一次**工作树**内容身份（`git commit -- <路径>` 记录的就是
   工作树内容）——预检与提交之间被改的内容因此不进历史（这段窗口此前只能事后发现）。
2. **提交后兜底 + 引用退回**：`git commit` 内部的 hook 改写无法在提交前看到；提交后按提交树的 blob
   身份核对，不一致就把分支引用 `update-ref` 退回 `before_head`（CAS：仅当 HEAD 仍是这次提交、父仍是
   提交前的 HEAD），并恢复提交前的索引。**错误内容不留在分支历史里**，工作树里 hook 的改写留给人工
   决定（要保留就重跑 Check 再归档）。
3. **回执透出底层事实**：`_persist_run_records` 保留 `TaskError.facts`（`commit`/`rolled_back`/
   `head_moved`/`paths`），`_persist_failure` 把它们与 `exit`/`exits` 一起给出，`next` 直接说清"提交号已
   退回、HEAD 未前移、恢复被核过的那份字节后重入"。

### 21.3 实测（同一候选，串行）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3007 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 按预期红；工作区无未跟踪文件。

### 21.4 单测改动（契约收紧，不是迁就实现）

| 用例 | 原契约 | 现在的契约 |
|---|---|---|
| `test_change_inside_the_add_to_commit_window_is_caught_after_commit` → 改名 `…_caught_before_commit` | 提交前核对之后被改 → 提交**已产生**，事后报 `commit content does not match the precheck content` | 同一改写现在在**提交之前**被拒（`delivery content changed after precheck`、`index_untouched`、无新提交） |
| 新增 `test_rewriting_precommit_hook_cannot_land_unverified_content` | — | hook 改写并重新暂存 → 提交被退回（`rolled_back=true`、`head_moved=false`）、HEAD 不前移、索引恢复、hook 的改写留在工作树 |

### 21.5 更新后的边界（承接 §20.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 提交前被改的内容 | 提交之前拒绝（工作树身份再核一次），无新提交 | 恢复被核过的字节后重入 |
| 提交内部 hook 改写并重新暂存 | 提交产生 → 树身份核对 → 分支引用退回 + 索引恢复；工作树保留 hook 改写 | 人决定：恢复原字节重入，或重跑 Check 接纳 hook 改写 |
| hook 拒绝提交（exit≠0） | `git commit` 失败 → 索引按提交前状态恢复（不变） | 修好后重入 |
| HEAD 在提交期间被另一会话移动 | CAS 失败：不退回别人的提交，如实报提交号与出口 | 按 `facts.commit` 核对 |
| 提交对象的可达性 | 被退回的提交只留在对象库/reflog（不可达），分支历史里没有 | 无需处理；`git gc` 自行回收 |

**结论**：本轮复核缺陷在本候选上不再成立（§21.2 的"修复后"列）；§13–§20 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 22. 第八轮复核：越权路径随结案提交入库 / 回执谎报"已退回"（2026-12-15，同一候选）

> 输入：① 批量暂存的 pre-commit hook（`git add -u`）把授权范围外的 `README.md` 连同 `normal/done`
> 实例记录写进结案提交，回执却称"HEAD 未前移"；② 分支策略拒绝回退时，回执的 `rolled_back=false` /
> `head_moved=true` 与 `next` 的"已退回"自相矛盾，且索引被恢复成相对新 HEAD 的暂存删除。§21 的单文件
> 格式化修复不回退。

### 22.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`、`tasks.py`（其余保持 §21 状态） |
| 上位文档 | `wf-framework-mechanism.md`（§5.3） |
| 单测 | 未改（§21 新增的回退用例本轮复跑通过） |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `ff43dcd37b41555cd64d9145392103b99b364ac572315c8992cdc4fd0c82b776` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `3b6342ec022824ef1eb021295b5fa86db512bfc5ec72dd92d27cacbbb7aa5687` |
| `docs/workflows/wf-framework-mechanism.md` | `966784f4293126cd823731cb1879bd3989a28df2dce72f11b6fe815bfd7c1597` |

### 22.2 缺陷 12：授权范围之外的路径随结案提交进历史

**复现**（公开入口）：单步实例 Check/归档/推进 → `README.md` 暂存一部分、再追加未暂存内容
（index `f3df9093…`、worktree `82b95e2a…`、HEAD `983e3043…` 三份不同）→ `run finish --draft` 只授权
实例记录组 → `pre-commit` 执行 `git add -u` → `run finish --decision`。

| 事实 | 修复前（§21 候选） | 修复后（本候选） |
|---|---|---|
| HEAD | **前移**，该提交同时含 `normal/done` 记录与 `README.md`（工作树整份 `82b95e2a…`，含未暂存内容） | **未前移**：提交从分支退回 |
| 回执 | `WF_PERSISTENCE_FAILED`，却称"提交已从分支退回，HEAD 未前移" | 同码，但 `rolled_back=true`/`head_moved=false` 与 HEAD 实际一致；`commit_failure.extra` 点名越权路径 |
| README 索引/工作树 | 索引 `f3df9093…`（未变）但提交里是 `82b95e2a…` | 索引 `f3df9093…`、工作树 `82b95e2a…`、`status=MM`——用户的独立暂存与未暂存改动都原样保留 |
| 重入 | 仅凭实例 ID 即 `persisted=true`（错误提交已成历史） | 移除 hook 后重入 → 恰好补交一次记录组 |

**根因**：`_commit_paths` 的提交后核对把"预期路径的 blob 不符"和"提交含授权外路径"分成两条：前者会
`update-ref` 退回，后者只抛 `WF_COMMIT_NOT_AUTHORIZED`（提交留在分支上）。`_persist_failure` 又仅凭
"底层错误带提交号"生成"已退回、HEAD 未前移"的回执。

**修复**：提交后**一次**核对两件事（授权路径的树身份 == 预检身份；树里没有授权范围之外的路径），任一
不成立走**同一条**处置：CAS 退回（`_rollback_commit`，HEAD 仍是这次提交才退回）；回执按
`rolled_back`/`head_moved` 事实生成，`extra` 路径点名在 `commit_failure` 与出口里。

### 22.3 缺陷 13：分支策略拒绝回退时回执与索引都不符事实

**复现**：同一流程 + 会追加内容并 `git add` 的格式化 hook + 只允许快进的 `reference-transaction` hook。

| 事实 | 修复前（§21 候选） | 修复后（本候选） |
|---|---|---|
| 回执 | `rolled_back=false`、`head_moved=true`，`next` 却说"已退回" | `rolled_back=false`、`head_moved=true`，`exit`/`next` 明说"分支策略拒绝了回退，提交仍在分支上，由人核对处置" |
| 索引 | 被恢复成提交前快照 → 相对新 HEAD 显示**暂存删除**，重入被这些删除挡住 | 保持提交后的样子（`MM`，索引 == 新 HEAD 的该路径）→ 重入不被挡 |
| 恢复后重入 | 需先手工取消两条暂存删除 | 恢复字节后直接重入 → 恰好一次补正提交，业务提交不重复 |

**根因**：`update-ref` 失败后仍执行 `_restore_index(index_before)`。提交留在分支上时，索引必须保持
提交后的样子，否则索引与新 HEAD 错位。

**修复**：只在**退回成功**时恢复索引；回执与出口按 `rolled_back` 分支给出不同措辞（退回成功 → 恢复
被核字节后重入；退回失败 → 由人核对 `facts.commit` 决定 `git revert`/重置，处理完再重入）。

### 22.4 实测（同一候选，串行、独占日志）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3007 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 按预期红；工作区无未跟踪文件。

### 22.5 更新后的边界（承接 §21.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 提交含授权范围外的路径（hook `git add` 别的文件） | 与内容不符同一条处置：CAS 退回 + 如实回执；用户的暂存/工作树不被改写 | 移除/修正 hook 后重入 |
| 分支策略拒绝回退 | 提交留在分支上、索引保持提交后样子；回执与出口只说事实（不谎报已退回） | 人核对 `facts.commit` 后 `git revert`/重置，处理完再重入 |
| 退回失败的提交可达性 | 由分支策略保护，不做隐式改写（不强制、不伪造回执） | 同上 |
| hook 拒绝提交 / 单文件格式化 | 仍按 §21：拒绝则失败并恢复索引；改写并重新暂存则回退 + 恢复索引 | 恢复原字节重入或重跑 Check |

**结论**：两条复核缺陷在本候选上不再成立（§22.2/§22.3 的"修复后"列）；§13–§21 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 23. 第九轮复核：重命名检测让越权删除逃过范围核对（2026-12-15，同一候选）

> 输入：`_commit_paths` 用 `git show --name-only` 枚举提交路径；`diff.renames=true` 时同 blob 的删除+新增被
> 折叠成 `R100 old -> new`，只列目标路径——越权删除（`prior-release-cases.md`）随结案提交进历史，
> `run finish` 报 `persisted=true`、干净克隆报 `complete=true`。另：分支策略拒绝回退的组合形态里，
> 越权提交留在分支上、随后读取入口仍报完成。§22 的修复不回退。

### 23.1 候选身份（本轮结束时）

| 项 | 值 |
|---|---|
| Git HEAD | `c9b0ab74`（未移动；未提交、未升版本、未发布） |
| 运行时改动 | `runs.py`、`tasks.py`、`protocol.py` |
| 上位文档 | `wf-framework-mechanism.md`（§5.3） |
| 单测/验收材料 | 未改（`test_archive_commit_consistency`/`test_required_output_before_archive` 51 项复跑通过） |

| 文件 | sha256 |
|---|---|
| `docs/workflows/wf/payload/lib/wflib/runs.py` | `faf408f834dd4b2b48e484718313378094a08968111b241b7f715a33f4c14fe9` |
| `docs/workflows/wf/payload/lib/wflib/tasks.py` | `de177433dec533b52e2b5f30790a14fd81afa1beae118ab8d0fd036a84e0c9a5` |
| `docs/workflows/wf/payload/lib/wflib/protocol.py` | `b6d401b8835766a0e158ac9fab7dee71c821ad18b7bffe25e2efdc1003bdcf15` |
| `docs/workflows/wf-framework-mechanism.md` | `bf6d747fc24c4e902339697821a654684faea1f6a3bdced0887f99951b5e765e` |

### 23.2 缺陷 14：越权删除随结案提交进历史，且报完成

**复现**（公开入口）：提交 `prior-release-cases.md` → 单步实例的必需产物 `cases.md` 与它**同字节** →
Check/归档/推进 → 删除工作树里的旧文件（保留索引条目）→ 只授权实例记录组 → `pre-commit` 执行
`git add -u`，`diff.renames=true` → `run finish --decision`。

| 事实 | 修复前（§22 候选） | 修复后（本候选） |
|---|---|---|
| `run finish` | `WF_OK persisted=true` | `WF_PERSISTENCE_FAILED`，`rolled_back=true`、`head_moved=false` |
| HEAD | 前移到含 `D prior-release-cases.md` 的提交 | 未前移（提交已退回） |
| 路径枚举 | `show --name-only` 只列 4 个新增路径（删除被 `R100` 折叠） | 范围核对用 `--no-renames`，删除路径被点名在 `commit_failure.extra` |
| 干净克隆 | `complete=true` | 旧文件未被删除；重入后恰好一次正确结案提交 |

**根因**：`git show --name-only` 在 `diff.renames=true` 时输出重命名摘要，只列目标路径；提交里的
`D old-path` 因此既不在 `committed` 里，也不进 `extra`，范围核对放行。

**修复**：枚举提交路径一律加 `--no-renames`（`show --no-renames --name-only -z`），越权删除与越权新增
走同一条处置（CAS 退回 + 如实回执）。

### 23.3 缺陷 14 的组合形态：历史被污染后仍报完成

**复现**：越权路径 + 只允许快进的 `reference-transaction` hook（回退被策略拒绝）。

| 事实 | 修复前（§22 候选） | 修复后（本候选） |
|---|---|---|
| 失败回执 | 如实报"提交仍在分支上" | 同 |
| 之后 `status --run` | `complete=true` | `complete=false`，`next` 说明"结案提交含授权外路径，历史不做隐式改写，按 `inspect` 核对后由人处置" |
| 仅凭实例 ID 重入 `run finish` | `persisted=true`（谎报完成） | `persisted=false`，出口是人工处置（`git revert`/重置）而非再提交 |
| 干净克隆 | `complete=true` | `complete=false`，同一诊断出口 |

**根因**：完成判定只看"HEAD 记录 done + 工作树记录相同 + 组内内容身份"，不看**承载该记录的提交**改了
哪些路径；分支策略拒绝回退后无法自动修复，读取入口于是把被污染的结案当成完成。

**修复**：新增 `_record_scope_problem`（读"最后一次改动实例记录的提交"，`--no-renames` 枚举，路径必须
落在 `closing.commit_grants` ∪ `closing.record_group` 之内）；`instance_settlement` 把它作为独立的
**不可核实**事实（`record_scope_problem`），`complete` 要求它为空；`run_view`/`next_for_run`/
`_settlement_resume_command`/`pending_record_runs` 给同一诊断出口（`inspect` + 人工处置）；
`_persist_run_records` 不再对它报 `persisted`。历史不做隐式改写（不自动 revert/reset）。

### 23.4 实测（同一候选，串行、独占日志）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 79 个场景：79 通过 / 0 未通过        exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3007 tests … OK (skipped=43)          exit=0

WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial  # 10/10 + 9/9，ASSESS_FAIL=0，GATE-OK
bash scripts/tests/wf_runtime/full/run_all.sh --representative            # 52 单元（含 44 repro）fail=0
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green  # 12/12
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both     # 1/1
```

六项一致性校验全绿；`build-wf-release.py --verify` 按预期红；工作区无未跟踪文件。

### 23.5 更新后的边界（承接 §22.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 提交路径枚举 | 一律禁用重命名检测；删除与新增都按真实路径核对 | 越权路径 → 退回 + 点名 |
| 分支策略拒绝回退导致历史被污染 | 实例判 `record_scope_problem`（不可核实），读取/执行入口都不报完成；不自动改写历史 | `inspect` 核对 → 人决定 `git revert`/重置后重新判断 |
| 正常结案/恢复提交 | 最后改动实例记录的提交路径 ⊆ `commit_grants` ∪ `record_group`（新验收判据） | 超集即不可核实（见上） |
| 旧记录（无 `commit_grants`/`record_group`） | 不追溯发明要求 | 无 |

**结论**：本轮复核缺陷在本候选上不再成立（§23.2/§23.3 的"修复后"列）；§13–§22 的修复与
H01–H06/J01–J09/R31–R37 回归保持全绿。候选**仍具备独立复验条件**；实际可用性结论交由下一独立会话判断。

## 24. 独立复验轮（结论 B：无新阻断缺陷，但动态验证受执行环境限制）

> 输入：独立复验会话的结论 **B**——只读核对与交接一致，**未确认新的阻断性缺陷**；但该会话的运行环境
> 拒绝创建进程（`approval required by policy`，无审批通道），因此没有实际跑公开入口验收、K01–K05、
> 机制单测、代表集、repro 与干净克隆序列；另报告 `git diff --check` 有一处文档空行。
> 本轮处理：修掉该格式问题，并在**本环境**重新完成全部动态验证（数字见 §24.3），同时给下一复核一份
> **不依赖运行 wf 的只读核验清单**（§24.2）。

### 24.1 本轮改动（只修格式，不动业务与断言）

| 项 | 内容 |
|---|---|
| `scripts/tests/wf_acceptance/README.md` | 删除文件末尾多余空行（`git diff --check` 报 `new blank line at EOF`）；内容与断言未改 |
| 复验后 | `git diff --check` **exit 0**（全工作区无空白错误） |
| 运行时 | 未改：`runs.py` `faf408f8…`、`tasks.py` `de177433…`、`protocol.py` `b6d401b8…`、`check.py` `b15daa38…`、`cli.py` `e0cb5f2d…`（与 §23.1 一致） |

**并发工作区说明**：本轮结束时 `git status` 里另有 `dsh-plugins/dsh-trellis/` 的 13 个修改（17:51–17:54
由**另一个会话**写入，与本候选无关，本次未触碰、未提交）。wf 候选仍是 §23 记录的 14 个文件。

### 24.2 只读核验清单（不运行 wf，也不需要创建被测进程）

```bash
# 1) 候选身份与范围
git rev-parse HEAD                         # c9b0ab74…（= wf-v0.0.80 tag）
git tag --points-at HEAD                   # wf-v0.0.80
git status --porcelain                     # wf 的 14 个文件（+ 外部 dsh-plugins 改动，见 §24.1）
git diff --check                           # exit 0

# 2) 运行时/交接摘要一致（对照 §23.1 与本轮 §24.1）
sha256sum docs/workflows/wf/payload/lib/wflib/{runs,tasks,protocol,check,cli}.py

# 3) 旧版来源已固定（不依赖动态 release）
grep -n 'deploy="wf-v0.0.79"' scripts/tests/wf_acceptance/scenarios.py   # J07/J09/K05*
grep -n 'deploy="wf-v0.0.80"' scripts/tests/wf_acceptance/scenarios.py   # K05C/D

# 4) 运行时没有测试专用分支/命令（测试材料不进程序）
grep -rn "wf_acceptance\|wf-v0\.0\.\|WF_TEST" docs/workflows/wf/payload/lib/ || echo "none"

# 5) 未新增原因码（协议仍是 43 码）
python3 scripts/wf-protocol-docs.py --check        # 需能起进程；预期 "43 码 / 14 配置键 / 11 条转移"
```

### 24.3 本环境重新跑完的动态验证（同一候选，串行、独占日志）

| 命令 | 实际输出 | exit |
|---|---|---|
| `python3 scripts/tests/wf_acceptance/run.py` | `合计 79 个场景：79 通过 / 0 未通过` | 0 |
| `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` | `Ran 3007 tests … OK (skipped=43)` | 0 |
| `WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial` | `r31r34 10/10`、`r35r37 9/9`、`ASSESS_FAIL=0`、GATE-OK | 0 |
| `bash scripts/tests/wf_runtime/full/run_all.sh --representative` | 52 单元（6 套件 + 2 流程 + 44 repro）fail=0、GATE-OK | 0 |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green` | `REPRO_PASSED=12/12` | 0 |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both` | `REPRO_PASSED=1/1`（`REPRO_ELIGIBLE=instance-task-phases`） | 0 |
| `python3 scripts/validate-wf-docs.py` / `wf-protocol-docs.py --check` / `validate-wf-design.py` / `check-wf-analysis.py` / `validate-skills.sh` / `check-doc-refs.py` | 六项全绿 | 0 |
| `/softwares/python/bin/python3 scripts/build-wf-release.py --verify` | 按预期红（源码领先 0.0.80 发行树） | 1 |

同一轮还复跑了 §21/§22/§23 的四条缺陷复现（单文件格式化、越权 `README.md`、策略拒绝回退、重命名漏检），
行为与对应小节"修复后"列一致。

### 24.4 边界（承接 §23.5）

| 项 | 现状 | 出口 |
|---|---|---|
| 复验方无法创建进程 | 属**执行环境**限制（approval policy），不是候选缺陷；本轮已在可执行环境跑完上表 | 复验方解除策略限制后按 §24.3 复跑；只读部分按 §24.2 核 |
| 交接中的通过结果 | 一律标注为**实施者自测**，不当作独立复验结论；下一会话须自己复跑后再定档 | 同上 |
| 工作区里的外部改动 | `dsh-plugins/dsh-trellis/` 的 13 个文件属另一会话，未触碰 | 保持原样，勿纳入本候选 |

**结论**：本轮唯一改动是文档空行（`git diff --check` 已 0）；产品代码与断言未动，§24.3 的七类验证在本环境
全部按预期通过。候选**仍具备独立复验条件**，B 的分档来自复验环境不能执行，而非产品缺陷；最终可用性结论
仍由能实际执行的新会话判断。

## 25. 复验环境受限轮：给出可只读核对的原始证据包（2026-12-15）

> 输入：复验会话确认只读核对全部通过（`git diff --check`、历史 tag 与发行清单、J07/J09/K05* 固定 tag、
> harness 对隔离克隆 HEAD/版本/`install.py` 的校验），**未发现产品缺陷**；但该环境再次拒绝创建进程，
> 没有跑公开入口验收/机制回归/干净克隆，也没有留下可检查的中间提交、`installation.json` 或运行记录 JSON。
> 本轮不改产品代码，只补一份**不依赖执行 wf 就能读到的原始证据包**。

### 25.1 本轮改动（仅作者侧证据，不动运行时/断言）

| 项 | 内容 |
|---|---|
| 新增目录 | `docs/workflows/wf/analysis/evidence/final-candidate-2026-12-15/`（authoring 侧，**不进发行清单、不投放目标项目**；未提交，属工作区新文件） |
| `verification.log` | 本环境一次串行验证的原始日志：公开入口 79 条 `[PASS]`/`[FAIL]`、六段 `EXIT:*` 行、单测 `Ran 3007 tests … OK (skipped=43)`、`--subset`、`--representative`、两条 repro |
| `sample/installation.json` | 真实 dev 部署的目标项目安装清单（`version=0.0.0-dev`；84 个资产条目，其中 30 个 `.wf/lib/wflib/` 运行时模块 = 源码树全部 30 个模块；含摘要与映射） |
| `sample/run-record.json` | 样例实例**已提交到 HEAD** 的实例记录原字节（`terminal=normal`、`action.state=done`、`closing.record_group` 四项） |
| `sample/git-log.txt` / `git-show-closing.txt` / `head-paths.txt` / `run-id.txt` | 样例项目的提交序列、结案提交 `--stat`、结案提交逐路径改动（`--no-renames`）、实例 id |
| `git-identity.txt` | 生成时 HEAD/tags/`git status`/`git diff --check`（exit 0）/运行时与验收文件 `sha256sum` |
| `MANIFEST.sha256` | 证据包自身摘要（`sha256sum -c` 通过） |
| `README.md` | 内容说明、**只读核对命令**（`grep`/`sha256sum`/`python3 -c` 读 JSON，不需要运行 wf）、重新生成命令 |

### 25.2 复验方现在可以只读核到的事实（不需要创建 wf 进程）

```bash
cd docs/workflows/wf/analysis/evidence/final-candidate-2026-12-15
sha256sum -c MANIFEST.sha256                 # 全部 OK
grep -c "\[PASS\]" verification.log          # 79
grep -c "\[FAIL\]" verification.log          # 0
grep -n "合计 79 个场景" verification.log     # 79 通过 / 0 未通过
grep -n "^EXIT:" verification.log            # acceptance/unittest/subset/representative/repro-green/repro-both 全 0
grep -n "Ran 3007 tests\|^OK (skipped=43)" verification.log
cat sample/head-paths.txt                    # 结案提交只含记录组 4 个路径
python3 -c "import json;d=json.load(open('sample/installation.json'));print(d['version'], len(d['assets']), sum(1 for a in d['assets'] if '/lib/wflib/' in a['target']))"   # 0.0.0-dev 84 30
```

### 25.3 仍然必须由**能执行**的会话独立完成的部分

| 项 | 说明 |
|---|---|
| 公开入口验收 / K01–K05 / 机制单测 / R31–R37 / repro | 本包里的日志是**实施者自测**的原始输出，不是复验方的独立运行；复验方须在能起进程的环境按 §24.3 复跑后定档 |
| 干净克隆上的独立操作序列 | 同上；样例只覆盖一条正常结案路径（记录组 4 路径、`persisted=true`） |
| 复验环境为何拒绝进程 | 属执行环境策略（`approval required by policy`），候选无法、也不应绕过；只读核对（git/grep/sha256sum/读 JSON）不受影响 |

### 25.4 结论

产品代码与验收断言本轮**未改动**；新增的只是可读的原始证据（含目标项目 `installation.json`、实例运行
记录、结案提交的逐路径改动与完整验证日志）。候选**仍具备独立复验条件**；最终可用性结论仍由能实际执行
的新会话判断。

## 26. L01–L03 定向修复轮（2026-12-15，基线 0.0.81 / HEAD `4a17ebd5` / 产品提交 `0857cdee`）

> 输入：0.0.81 最终定向修复。范围冻结在普通归档记录组完整性（L01）、浅克隆/历史整合的来源证据
> （L02）、只读操作不持久化用户草稿（L03）与 T01 夹具；不整体重写 wf、不扩大人工审批或工作流功能、
> 不升版本、不发布、不手改生成发行树。K01–K05 与九轮复核已经完成的行为保持。

### 26.1 本轮改动

| 层 | 文件 | 内容 |
|---|---|---|
| 运行时 | `payload/lib/wflib/tasks.py` | 新增 `record_group_commit_ids`（有 `archive_record_files` 时取**登记的文件清单**，没有时才枚举目录；`task.json` 单独按当前 git 身份纳入提交核对）；`bind_record_identity` 把实际固定文件集合写进 `task.json` 的 `archive_record_files`（`--include-check-logs` 的强制日志一并纳入），`archive_record_identity` 是同一映射的摘要；`_commit_paths` 在 `expected_ids` 给定时按**封闭集合**核对提交树，`extra` 不再因“在授权目录里”而放行；`_require_expected_delivery` 提交前展开目录并与固定清单比较（缺失/改写/新增都拒绝，且在任何索引写入之前）；`archive_persisted` / `_record_committed` 按 HEAD 树**逐文件精确比对**已登记的映射（缺失/新增/内容变化都判 `unverifiable`；HEAD 记录不符时优先于工作树脏状态，不再退回可续做 pending；旧格式无映射时按原始字节/HEAD 过滤形态兼容；额外忽略文件只有能被任务记录里的 `evidence_ref` + `log_digest` 自证（0.0.81 `--include-check-logs` 的真实日志）才纳入，无法自证的仍判不可核实）；正常归档、记录段续做、`task-abandon`（含替换复用的放弃路径）全部使用固定清单 |
| 运行时 | `payload/lib/wflib/runs.py` | 结案提交写入唯一 `closing.close_token` 到提交 trailer `wf-close-token`，并把同一令牌写进该提交的 committer 名字（`wf-close <token>`）；`_record_scope_evidence` 只把 trailer 与 committer 名字都匹配的提交认作原始结案提交（`rebase --autosquash` 保留消息但改写 committer → `insufficient`）；旧记录无令牌时仍要求提交标题与 `head_before`，否则 `insufficient`）；`--full-history` 枚举记录提交；squash 复制不出该 trailer，即使父提交仍是 `head_before`、混有后续业务提交，也只是 `insufficient`；`_record_scope_problem` 保留为“已证明违规”兼容入口；`instance_settlement.complete` 只在**已证明违规**时为假；`_repo_form_digest` 不再对项目对象库执行 `hash-object -w`，未入库内容只写进程私有临时对象目录并在读完后删除 |
| 运行时 | `payload/lib/wflib/protocol.py` | `run_view` 输出 `record_scope_evidence`；`next_for_run` 对 `insufficient` 明确区分“当前内容完整性成立”与“提交来源不可证明”，不再建议 revert |
| 验收材料 | `scripts/tests/wf_acceptance/scenarios.py` | 新增 `L01`（三类 pre-commit 偏离 + 干净克隆 + 恢复固定字节续做）、`L02`（完整历史 / 含结案父提交的浅克隆 `verified` / depth=1/2/3 `insufficient` / 压缩整合 / 重入不改写 done）、`L03`（六个只读入口含普通 `gate` 不写对象库）；注册表 79 → **82** |
| 机制单测 | `scripts/tests/wf_runtime/test_l01_record_group_integrity.py`、`test_l02_shallow_history_provenance.py`、`test_l03_readonly_no_object_write.py` | 新增 35 例（L01 21 / L02 10 / L03 4）；`test_delivery_set.py` 的 T01 夹具补真实可定位的 `task.json`（业务断言不变）；`test_abandon_lock_window.py` 的探针接受新关键字参数（锁窗口断言不变） |
| 上位文档/指引 | `docs/workflows/wf-framework-mechanism.md`；`payload/workflows/control-flow.md`、`payload/workflows/instance-flow.md` | 机制稿同步 L01 固定清单与读取侧身份复核、L02 来源分级、L03 只读对象库边界；AI 指引只补充任务失败/恢复与 `insufficient` 的处置说明（不新增层级或 skill，不改变门禁） |
| 证据 | `analysis/evidence/l-series-2026-12-15/` | 修复前/后复现日志、复跑脚本、候选身份与逐项验证日志（authoring 侧，不进发行资产） |

**未新增原因码**：协议仍是 43 码（`wf-protocol-docs.py --check`）。**未改上位契约**、未降低既有断言。

### 26.2 实际提交入口（`tasks._commit_paths` 的全部调用者）

| 入口 | 授权 | 内容 | 索引/可逆性 | 失败恢复 | 完成判据 |
|---|---|---|---|---|---|
| `archive` 业务段 | finish 决定的 commit 授权（`grant_paths`） | 预检后的待交付路径，提交前固定 `delivery_blob_ids` | 索引冲突先阻断；失败按快照恢复；提交树/范围不合规按 CAS 退回 | 重入 `archive`（同一决定文件，精确路径幂等） | `changes_persisted_fact` + 提交树身份 |
| `archive` 记录段（首次/续做） | 记录里的 `finish_decision`（不再向人要一次） | 归档目录的实际文件清单 + 旧路径删除（**本轮新增** `record_group_commit_ids`） | 提交前目录清单核对（缺失/改写/新增拒绝）；提交后按真实提交树核对，偏离则退回并恢复索引 | 恢复被核过字节后重入 `archive`；不重复业务提交 | `archive_persisted`（HEAD 记录 + 目录干净 + 终态匹配 + 已登记记录组身份与 HEAD 内容一致） |
| `task-abandon` 改动去向段 | 放弃决定的 commit 授权 + 逐项处置 | 预览的未提交路径（授权覆盖者） | 复用同一 `_commit_paths` 索引保护/回退 | 重入 `task-abandon`（同一决定与处置文件） | 去向落实 + 记录提交 |
| `task-abandon` 记录段 / 续做 | 记录里的放弃决定（含逐项处置） | 归档目录实际文件清单 + 旧路径删除（**本轮新增**固定身份） | 同上 | 重入 `task-abandon` 或 `archive` 的对应续做 | `_record_committed` + 记录身份 |
| `task-replace` 的放弃部分 | 替换决定（复用 `_apply_abandon`） | 同 `task-abandon` 记录段 | 同上 | 按 `abandon.record` 阶段出口续做 | 同 `task-abandon` |
| `stop` 收工提交 | stop 决定的 commit 授权 | 已批准/处置的 WIP 路径 | 同一索引保护/回退 | 重入 `stop`（同一决定） | 提交后无残留 |
| `run finish` / `run terminate` 记录组 | `closing.commit_grants`（首次或已记录） | `record_group`（记录 + 快照 + 实例产物 + 定义源），提交前固定 `expected_ids` | 索引冲突先阻断；提交树不符/越权按 CAS 退回并恢复索引 | 重入同一条结案命令（`persist_pending`） | `persisted` + 子对象记录组 + `_record_scope_evidence` |

调用者逐一核对结论：本轮只给**记录组**入口补固定身份；业务段/WIP 段沿用既有的预检身份与索引保护，
没有为 L01 新增特判。

### 26.3 判据与失败复现

| 项 | 0.0.81（基线） | 本候选 |
|---|---|---|
| L01 归档记录段被 pre-commit 改写/追加/删除；分支策略拒绝回退后在 `check-logs/` 注入文件；真实 0.0.81 `--include-check-logs` 升级 | 错误内容进入 HEAD；原目录 `persisted=false`，干净克隆 `complete=true`（含旧版排除整个 `check-logs/` 的误判） | 提交前固定文件清单或提交树核对拒绝；允许回退时 HEAD 不前移、索引恢复；分支策略保留坏提交时 `rolled_back=false/head_moved=true`，读取侧按 `archive_record_files` **逐文件精确比对** HEAD：额外注入日志、缺失/新增/内容变化均 `unverifiable`（原目录与干净克隆一致），重入 `archive` 返回 `WF_HISTORY_UNRESOLVED`；`--include-check-logs` 的合法日志写入固定映射，不因忽略规则变化误判；0.0.81 旧格式的强制日志按任务记录 `evidence_ref`+`log_digest` 自证，原目录/干净克隆都恢复 `persisted=true`，重入不产生仅加 token 的提交；无法自证的注入日志仍 `unverifiable` |
| L02 浅克隆 depth=1/2/3；合法 squash 保留同一父提交并混入后续业务提交 | `_record_scope_problem` 把边界/父提交关系当结案提交，`complete=false`、建议 `git revert`；重入把 done 改为 `persist_pending` | 新记录要求 `wf-close-token` trailer 与 committer 名字 `wf-close <token>` 同时匹配；浅克隆边界、squash/merge/rebase 整合（即使父提交仍是 `action.head_before`）均 `insufficient`——真实 `git commit --fixup` + 默认 `rebase -i --autosquash` 保留消息但改写 committer，也只会是证据不足；真实 hook 附带新增/删除仍由带令牌的原始提交识别为 `violation`，当前内容完整性照常 `complete=true`；`next` 明确“来源不可证明、不要据此 revert/重置/改写”；重入不产生写。带令牌的原始结案提交含授权外路径仍为 `violation`；旧记录无令牌且带授权外路径时按 `insufficient`（无法与 autosquash 区分） |
| L02 完整历史 | 能证明（无额外路径时） | `verified`；真实越权（结案提交直接长在 `head_before` 上且含授权外路径）仍为 `violation` |
| L02 压缩整合 | 把整合提交的整棵树当越权 | 父提交不是 `head_before` → `insufficient`，不宣称越权 |
| L03 `status`/`status --run`/`gate`/`run locate`/`finish --draft` | 对未暂存定义源执行 `hash-object -w`，草稿写进项目对象库 | 对象未入库时只写进程私有临时目录并删除；`git cat-file -e` 前后都失败、松散对象数不变；CRLF/过滤器语义与 K02 内容身份保护不变 |
| T01 夹具 | 默认环境因全局 `*.log` ignore 侥幸通过；隔离 Git 配置下误报 | 夹具建立真实可定位的 `task.json`；默认与 `GIT_CONFIG_GLOBAL=/dev/null` + `GIT_CONFIG_NOSYSTEM=1` 两种环境都通过，业务断言不变 |

### 26.4 逐项验证（同一候选，串行独占）

| 命令 | 实际输出 | exit |
|---|---|---|
| `python3 scripts/tests/wf_acceptance/run.py` | `合计 82 个场景：82 通过 / 0 未通过`（含 L01/L02/L03；K01–K05、J01–J09、G01–G06、H/F/M/S 全绿） | 0 |
| `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` | `Ran 3042 tests in 186.572s`、`OK (skipped=43)` | 0 |
| `WF_SUITES="r31r34_tests r35r37_tests" … --subset --serial` | 2 套件、`ASSESS_FAIL=0`、`GATE-OK` | 0 |
| `bash scripts/tests/wf_runtime/full/run_all.sh --representative` | 52 单元（6 套件 + 2 流程 + 44 repro）`fail=0`、`GATE-OK` | 0 |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green` | `REPRO_PASSED=12`、`GATE-OK` | 0 |
| `bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both` | `REPRO_PASSED=1`、`GATE-OK` | 0 |
| `validate-wf-docs.py` / `wf-protocol-docs.py --check` / `validate-wf-design.py` / `check-wf-analysis.py` / `validate-skills.sh` / `check-doc-refs.py` | 六项全绿（43 码 / 14 配置键 / 11 条转移） | 0 |
| T01 两种环境 | 默认 `OK`；`GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1` `OK` | 0 |
| 新增 L01–L03 单测（候选） | `21+10+4` 例全通过 | 0 |
| 新增 L01–L03 单测（基线 `4a17ebd5` worktree，35 例） | 基线全量日志见 `analysis/evidence/l-series-2026-12-15/before/`（L01/L02/L03 均失败，候选全过） | 1 |
| `/softwares/python/bin/python3 scripts/build-wf-release.py --verify` | **按预期红**：发行树仍是 0.0.81，源码领先（`protocol.py`/`runs.py`/`tasks.py`/`wf-release.json` differs） | 1 |
| `git diff --check` | exit 0 | 0 |

### 26.5 边界与未覆盖

| 项 | 现状 | 出口 |
|---|---|---|
| `post-commit` 之后的工作树改写 | 不在 L01 范围：不进提交树，仍按 `post_commit_edits` / `archive_persisted` 事实面报告 | 需要在提交后改写记录的 hook 时，由人核对工作树差异后重入 |
| 浅克隆/压缩整合/autosquash 的“提交来源” | `insufficient`：只证明当前内容完整性，不证明原始结案提交只含授权路径；`rebase --autosquash` 保留消息但改写 committer，因此不按 `violation` 归因 | 需要来源证明时在父提交可达、committer 令牌仍匹配的完整历史上核对；不得据此 revert 或改写已完成记录 |
| 旧记录兼容 | 无 `record_group`/`commit_grants` → `not_applicable`；有集合但无 `head_before` 时按既有规则；旧格式强制日志按任务记录 `evidence_ref`+`log_digest` 自证，无法自证的额外忽略文件判不可核实；旧记录带授权外路径时无法与 autosquash 区分，按 `insufficient` | 不追溯发明要求，不把兼容形态判成越权/失败；需要归因时在完整历史人工核对 |
| 单分支单提交的压缩整合/autosquash | 父提交可以仍等于 `head_before`；新记录要求 trailer + committer 令牌同时匹配，squash/autosquash 都会丢失至少一项 → `insufficient`。真正的原始结案提交（带两个令牌）含授权外路径才是 `violation` | 不按父子关系归因；多提交/浅历史同样 `insufficient` |
| 并发会话同工作树 | 仍按既有 `index_conflicts` + 快照恢复 + CAS 回退处理；提交前目录清单核对不改变工作树 | 双方提交顺序由人/会话协调；工具不 reset 索引 |

### 26.6 复验命令

```bash
# 公开入口 + 全量单测
python3 scripts/tests/wf_acceptance/run.py
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests

# L01–L03 单测与 T01 双环境
/softwares/python/bin/python3 -m unittest scripts.tests.wf_runtime.test_l01_record_group_integrity \
  scripts.tests.wf_runtime.test_l02_shallow_history_provenance \
  scripts.tests.wf_runtime.test_l03_readonly_no_object_write
GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 /softwares/python/bin/python3 -m unittest \
  scripts.tests.wf_runtime.test_delivery_set.SpecRuleFrontmatterPreviewTest.test_check_own_logs_do_not_enter_candidates

# 子集 / 代表集 / repro / 六项一致性校验
WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
bash scripts/tests/wf_runtime/full/run_all.sh --representative
bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
python3 scripts/validate-wf-docs.py
python3 scripts/wf-protocol-docs.py --check
python3 scripts/validate-wf-design.py
python3 scripts/check-wf-analysis.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py
```

**结论**：同一候选上，普通开发可完成、失败可恢复、用户工作不丢失；归档记录组不再被错误提交，合法浅历史/压缩整合不再被判成越权、不再改写已完成记录；只读查询不再持久化用户草稿；K01–K05 与 H/J/G/F/M/S 回归全绿。候选具备独立只读复验条件，最终可用性由能实际执行的新会话复跑后定档。

## 27. Git 提交完整性与恢复语义修复轮（2026-12-16，基线 0.0.82 / HEAD `cf75eec8` / 产品提交 `6e6cf8d0`）

> 输入：0.0.82 最终修复。范围冻结在 Git 提交执行链（N01–N05）与作者侧历史/身份夹具
> （T02/T03）；不整体重写工作流、不新增业务审批、不重构无关 Check/Review/规划/知识体系、
> 不升版本、不发布、不提交/推送、不改发行树。

### 27.1 改动与候选

| 层 | 文件 | 内容 |
|---|---|---|
| 运行时 | `payload/lib/wflib/tasks.py` | `_commit_paths` 强制要求固定预期内容身份（`expected_ids` 不可省略）；`stop_work` 与 `_apply_abandon` 的业务提交补固定 `delivery_blob_ids`；新增 `_check_evidence_logs` / `_last_check_log_paths` / `_fixed_group_force_paths`：合法 Check 日志只由最后一次有效 Check 的 `evidence_ref`+`log_digest` 证明，日志校验在任何终态写入/移动/业务提交之前；首次归档固定 `archive_record_files`，恢复不重新扫描/绑定，按固定映射强制暂存已授权日志，缺失/被改写拒绝；`_commit_paths` 提交树范围核对保持封闭集合与 CAS 回退 |
| 运行时 | `payload/lib/wflib/runs.py` | 移除 committer 名字令牌；`_commit_close_token` 扫描无缩进 token 行（兼容 commit-msg 追加段落）；新增 `_persisted_commit_failure` 并在 `closing.commit_failure` 持久化首次直接证明的越权/偏离，分支策略拒绝回退时尝试只改记录的快进提交；`_record_scope_evidence` 优先已保存失败事实、兼容旧 0.0.82 committer 令牌、新格式无失败事实的额外路径判 `insufficient`；`terminate`/`finish` 终态遇到已证明违规给同一诊断出口、不改写历史；`_persist_run_records` 对已保存失败事实重入零提交拒绝完成 |
| 上位/指引 | `wf-framework-design.md`、`wf-framework-mechanism.md`、`payload/workflows/control-flow.md`、`payload/workflows/instance-flow.md` | 同步统一提交身份保护、Check 日志自证与固定映射恢复、结案来源分级与持久化失败事实、用户 Git 身份保留与 0.0.82 读取兼容 |
| 验收材料 | `scripts/tests/wf_acceptance/scenarios.py`、`README.md`；新增 `N01`–`N05` | 注册表 82 → **87**：N01 被拒日志重入不进入 Git（含未声明辅助文件/排序靠后目录/日志改写缺失/默认 vs include）、N02 固定日志恢复不依赖原参数（普通+实例任务）、N03 全提交入口内容保护（archive/stop/task-abandon/run terminate 复用放弃 × 格式化/改写代码）、N04 已证明越权不因消息追加/重开/克隆降级、N05 用户自定义 Git 身份与消息附加说明 |
| 历史来源 | `scripts/tests/wf_acceptance/historical_sources.json`、`harness.py` | 不可变历史来源清单（明确提交 + Git 发行树对象 + 内容摘要）；隔离克隆、核对提交/树/摘要/版本、在副本内按登记提交准备 tag；不依赖作者 repo tag，缺来源显式失败 |
| 单测 | 新增 `test_n01_n02_check_log_authorization.py`（7 例）、`test_t02_historical_sources.py`（6 例）；更新 `test_l02_shallow_history_provenance.py`（15 例，环境身份隔离与 N05 契约）、`test_archive_commit_consistency.py`、`test_archive_idempotency.py`、`test_record_commit_ignored.py`、`test_authorization.py`（直接调用提交器补固定身份，不弱化业务断言） | 覆盖 N01/N02 日志自证/固定映射、提交器强制身份、T02 不可变来源与 tag 轮转模拟、T03 正反例与 `GIT_COMMITTER_NAME=tester` 隔离 |
| 证据 | `analysis/evidence/git-commit-recovery-2026-12-16/` | 修复前复现、修复后全量/子集/代表集/repro/文档检查/T02/T03 原始日志、跨版本 0.0.81/0.0.82 对照与 probe 脚本（authoring 侧，不进发行资产） |

**候选身份**（工作区未提交）：基线 HEAD `cf75eec8`，未升版本（README 仍 0.0.82），发行树
未重建；`tasks.py` sha256 `ab0e424a…`、`runs.py` sha256 `a9682671…`、`harness.py`
sha256 `2bc8bb12…`、`scenarios.py` sha256 `da5ae5d8…`、`historical_sources.json`
sha256 `5620ab5e…`（完整值见 `after/` 与工作区）。

### 27.2 缺陷与修复结果

| 编号 | 基线实测（0.0.82） | 本候选 |
|---|---|---|
| N01 | 记录组失败退回后重入重新扫描 check-logs/重新绑定，被拒 `notes.md` 进入历史，`persisted=true`；旧 `_last_check_log_paths` 按目录排序取全部文件 | 合法日志仅由最后有效 Check 的 `evidence_ref`+`log_digest` 证明；固定清单不重新绑定，被拒日志/未声明辅助文件/排序靠后目录不入库；日志被改/缺失拒绝且恢复原字节后可收尾；默认忽略与显式 include 分叉正确 |
| N02 | 首次 `--include-check-logs` 后失败，丢弃上下文重入报日志与预检身份不同，要求重新提供原参数 | 首次固定映射已包含合法日志；恢复从固定映射推导强制暂存集合，不需要原参数，不遗漏已确认日志也不新增文件（普通与实例任务均验证） |
| N03 | stop 返回 `WF_PERSISTENCE_FAILED`、task-abandon 返回 `WF_WORKSPACE_UNRESOLVED`，但错误内容已进入历史；stop 重入被索引冲突挡住 | 所有真实提交入口强制固定内容身份；pre-commit 改写/夹带被 CAS 退回，HEAD 不前移、索引恢复、不写完成状态；task-replace/run terminate 复用同一 `_apply_abandon` 路径同样受保护 |
| N04 | 分支策略拒绝回退后，`_commit_close_token` 只读最后段落，消息追加导致 `insufficient`；仅凭 id 重入 `WF_OK persisted=true`，干净克隆 `complete=true`，原违规提交未处置 | 首次直接证明的违规写入 `closing.commit_failure` 并随快进记录提交进入历史；原目录与干净克隆重查/重入均保持 `violation`、`persisted=false`、`complete=false`，不降级、不清除、不自动改写历史；0.0.82 旧记录兼容读取 |
| N05 | 设置 `GIT_COMMITTER_NAME=wf-close <token>`，项目校验 committer 身份时提交失败 | 保留用户真实作者/提交者身份与配置，不再用 committer 承载令牌；正常提交与 commit-msg 追加合法说明仍 `verified` 并完成；committer 令牌仅作 0.0.82 读取兼容 |
| T02 | `wf-v0.0.79` tag 缺失，J07/J09/K05A/K05B 直接 error | 不可变来源清单按提交身份+发行树摘要解析并在隔离副本准备 tag/tree；四项公开场景全通过；缺失/摘要不符/提交不在对象库显式失败，后续 tag 轮转不破坏回归 |
| T03 | `GIT_COMMITTER_NAME=tester` 下 `test_l02` 4 项失败，默认 10/10 | 夹具显式覆盖旧记录 committer 身份，正常记录不再依赖 committer；默认与 `GIT_COMMITTER_NAME=tester` 下 15/15 全通过，真实违规/浅历史/历史整合正反例保留 |

### 27.3 关键取舍与边界

- 提交后核查 + 受限 CAS 回退保留，不引入新分支管理/全局事务/额外人工审批；所有入口同等受
  固定内容身份保护，回退被拒绝时按事实报告并持久化失败事实。
- 新格式提交保留用户身份后，消息 token + 父子关系无法区分原始越权与合法 squash/autosquash：
  没有已保存失败事实时按 `insufficient` 表达证据边界，不伪造来源证明；直接证明的违规由记录
  中的 `closing.commit_failure` 持久保持。旧 0.0.82 记录仅以 committer 令牌作读取兼容证据。
- 首次失败的快进失败记录提交若本身被项目策略拒绝，失败事实仍留在原目录记录；克隆侧只能
  表达证据边界，不声称已证明违规（未伪造）。
- 既有 `K01–K05`、`H/J/G/F/M/S`、`L01–L03` 与九轮复核行为保持全绿；未新增原因码（协议仍 43 码）。

### 27.4 实际验证（同一候选，串行独占）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 87 个场景：87 通过 / 0 未通过                 exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3060 tests … OK (skipped=43)                  exit=0

WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
# → r31r34 10/10、r35r37 9/9、ASSESS_FAIL=0、GATE-OK   exit=0

bash scripts/tests/wf_runtime/full/run_all.sh --representative
# → 52 单元（6 套件 + 2 流程 + 44 repro）fail=0        exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
# → 12/12、GATE-OK                                    exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
# → 1/1、REPRO_ELIGIBLE=instance-task-phases、GATE-OK  exit=0

# 六项检查全绿：validate-wf-docs / wf-protocol-docs --check / validate-wf-design /
#               check-wf-analysis / validate-skills.sh / check-doc-refs
# test_l02 默认 15/15、GIT_COMMITTER_NAME=tester 15/15
# build-wf-release.py --verify 按预期红（源码领先未升版本）
# git diff --check exit 0
```

跨版本对照原始日志见 `analysis/evidence/git-commit-recovery-2026-12-16/after/`：
新 N01–N05 场景在 `wf-v0.0.82` 不可变部署上 0/5；0.0.81 的 N05 成功保持自定义 committer
身份而 0.0.82 失败；0.0.81 的 N04 重入 `persisted=false` 而 0.0.82 为 `persisted=true`、
干净克隆 `complete=true`（`insufficient`）。T02 历史清单四个版本均可解析出登记版本与摘要；
T03 两种环境均通过。

**结论**：候选在确认的 N01–N05 路径上满足目标与停止条件，T02 历史验收独立于 tag 轮转，
T03 身份隔离成立，既有有效回归保持成立。未新增发布/版本变更；等待独立验收。

## 28. 跨阶段提交恢复修复轮（2026-12-16，基线 0.0.83 / HEAD `b8892fd3` / 产品提交 `48bf4439`）

> 输入：0.0.83 最终修复。范围冻结在跨阶段提交恢复（R01–R04）与作者侧验收/证据；不整体
> 重写工作流、不新增业务审批、不重构无关 Check/Review/规划/知识体系、不升版本、不发布、
> 不提交/推送、不重建发行树。现有业务能力与既有有效回归保持。

### 28.1 改动与候选

| 层 | 文件 | 内容 |
|---|---|---|
| 运行时 | `payload/lib/wflib/tasks.py` | 业务操作计划（action `commit_plan`）在首次不可逆副作用前固定授权/操作身份/文件集合/预期内容/日志证据/允许删除项/剩余步骤；stop、task-abandon、task-replace 复用的放弃路径与 archive 业务/记录段重入消费同一份固定计划，不按当前内容重算；日志证据在业务提交前固定，恢复不重扫/不重新绑定；记录组身份在移动前按固定文件集合绑定；记录段失败后保存失败事实的提交同样走固定内容保护，第二笔失败如实报告且不递归；已证明失败写入任务记录并在重入/克隆/实例推进中保持 `violation`，不自动消除；活动任务的已证明失败也进入 `settlement_facts`，不被实例 `in_flight`/`left_open` 隐藏；任务记录来源区分直接失败事实、合法历史整合（`insufficient`）、可续做与已完成 |
| 运行时 | `payload/lib/wflib/runs.py` | 保存实例提交失败事实的第二笔提交失败时，结构化报告两笔提交、全部偏离路径、实际 HEAD 与 Index 状态；不递归制造第三笔补偿提交；实例下活动/已归档/结案快照内子任务的已证明违规都纳入 `violations`，`advance`/`finish`/`terminate`/状态投影不得把它重新认定为 satisfied/完成 |
| 运行时 | `payload/lib/wflib/cli.py`、`protocol.py` | 状态页与实例视图保留已证明违规/可续做/证据不足/完成的分档；违规只给 `inspect`/人合法处置后重新核实的出口，不推荐重复 archive 或当作完成 |
| 验收材料 | `scripts/tests/wf_acceptance/scenarios.py`、`README.md` | 注册表 87 → **91**：新增 R01–R04（固定内容拒绝重放/恢复/新决定；已证明越权跨重入/克隆/推进；第二笔失败事实提交；归档日志证据跨阶段恢复）；修正 N03 的 `or True` 无效断言并补齐失败后的第二次真实执行；N05 显式隔离外部 `GIT_AUTHOR_*`/`GIT_COMMITTER_*` 夹具依赖 |
| 历史来源 | `scripts/tests/wf_acceptance/historical_sources.json`、`test_t02_historical_sources.py` | 登记 `wf-v0.0.83` 的明确提交 `b8892fd3…`、发行树对象与内容摘要；作者侧隔离复验可固定 0.0.83 基线，不依赖 tag 轮转 |
| 上位/指引 | `payload/workflows/control-flow.md`、`payload/workflows/instance-flow.md` | 只补充提交失败后的恢复/违规处置指导（不新增层级或 skill）：固定计划重放不自动提交被拒内容；分支策略拒绝回退后由 `inspect`/人合法处置后重新核实；第二笔失败事实提交的两笔回执与任务违规在实例推进中的保持 |
| 单测 | 新增 `test_r01_r04_cross_stage_commit_recovery.py`（9 例） | 固定预期在失败/再次修改/连续失败/恢复原字节的判据；记录来源不误判合法历史整合；固定日志身份不按当前字节重新绑定；第二笔失败事实提交的两笔提交/HEAD/Index 回执；活动任务已证明失败进入任务/实例 settlement |
| 证据 | `analysis/evidence/git-commit-recovery-r-2026-12-16/` | 0.0.83 不可变基线修复前 R01–R04 0/4 复现、修复后全量/单测/R31–R37/代表集/repro/六项检查/独立 Git 核对日志与候选身份（authoring 侧，不进发行资产） |

**候选身份**（工作区未提交）：基线 HEAD `b8892fd3`（tag `wf-v0.0.83`），产品提交 `48bf4439`，
未升版本、发行树未重建；完整文件 sha256 见
`analysis/evidence/git-commit-recovery-r-2026-12-16/after/candidate-identity.txt`。

### 28.2 缺陷与修复结果

| 编号 | 基线实测（0.0.83） | 本候选 |
|---|---|---|
| R01 | stop / task-abandon / run terminate 内部放弃的提交被 pre-commit 改写为 `return 999` 并重新暂存；首次拒绝回退后只移除 hook、保留错误代码重放原决定，0.0.83 直接提交错误代码 | 操作计划在首次提交前固定内容身份；同决定重放只消费原预期，保留错误代码/再次修改/连续失败均拒绝，恢复原字节或取得适用的新决定后才推进；普通归档业务段对照同样成立 |
| R02 | 普通归档业务段/记录段夹带未授权 README.md 且分支策略拒绝回退；首次报告后原目录重入、干净克隆、实例 advance/finish 自动消除或重新认定成功 | 已证明违规写入任务记录（记录段失败事实提交也受保护），原目录重入/克隆/放弃/替换/实例推进均保持违规与 `complete=false`；合法历史整合只作来源证据不足，不误判越权 |
| R03 | 保存实例失败事实的第二笔提交再次越权且回退失败时，回执只保留第一笔与字符串错误，二次失败/实际 HEAD/Index 被吞 | 回执结构化列出两笔提交、所有偏离路径、实际 HEAD 与 Index；不递归制造第三笔补偿提交；给由人合法处置并重新核实的出口；重入仍列两笔且不新增提交 |
| R04 | `archive --include-check-logs` 在业务提交后、移动前冲突，连续记录失败后仅凭任务 ID 重入丢失授权日志；改日志/加辅助文件被重新绑定/纳入；业务 hook 改写日志后用新摘要绑定并宣称成功 | 日志证据与固定文件集合在业务提交前固定；冲突/连续失败后仅凭任务 ID 恢复仍包含原授权日志且不扩增；改日志/加辅助文件拒绝且不重新绑定；hook 改写日志不得重新绑定并宣称证据成立 |

### 28.3 关键取舍与边界

- 复用现有 action 与记录结构（action `commit_plan`、`archive_record_files`/`archive_record_identity`、
  `commit_failure`、`closing.commit_failure`），不引入新事务系统/新原因码；协议仍 43 码。
- 相同操作以决定内容/草稿身份区分重试；显式不同的新决定在首个不可逆副作用前可重新固定计划，
  已落地后不得用新决定改写历史。
- 已证明违规持久化后不自动消除、不自动改写历史；来源无法归因（合法 squash/autosquash）只标
  `insufficient`，不伪造直接违规；人合法处置后重新核实的出口显式给出。
- 验收矩阵、故障注入、历史来源与测试逻辑全部留在作者仓库；`payload/` 不携带测试夹具；
  发行树未重建（`build-wf-release.py --verify` 按预期红：源码领先未升版本）。

### 28.4 实际验证（同一候选，串行独占）

```bash
python3 scripts/tests/wf_acceptance/run.py
# → 合计 91 个场景：91 通过 / 0 未通过                 exit=0

/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 3069 tests … OK (skipped=43)                  exit=0

WF_SUITES="r31r34_tests r35r37_tests" bash scripts/tests/wf_runtime/full/run_all.sh --subset --serial
# → r31r34 10/10、r35r37 9/9、ASSESS_FAIL=0、GATE-OK   exit=0

bash scripts/tests/wf_runtime/full/run_all.sh --representative
# → 52 单元（6 套件 + 2 流程 + 44 repro）fail=0        exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --group instance --group task --mode green
# → 12/12、GATE-OK                                    exit=0

bash scripts/tests/wf_runtime/full/repro/run.sh --only instance-task-phases --mode both
# → 1/1、REPRO_ELIGIBLE=instance-task-phases、GATE-OK  exit=0

# 六项检查全绿：validate-wf-docs / wf-protocol-docs --check / validate-wf-design /
#               check-wf-analysis / validate-skills.sh / check-doc-refs
# R01–R04 在不可变 wf-v0.0.83 部署上 0/4（修复前复现）；dev 候选 4/4
# N03 失败后第二次真实执行、N05 外部 Git 身份环境隔离
# 独立 Git 核对：完整提交区间/每笔 tree/Index/工作树/干净克隆全部通过
# git diff --check exit 0
```

原始日志与复验脚本见 `analysis/evidence/git-commit-recovery-r-2026-12-16/`；独立复验脚本
`after/independent_git_check.py` 直接使用原始 Git 命令核对 R01/R03/R04 的提交区间、每笔 tree、
Index、工作树与干净克隆。

**结论**：候选在确认的 R01–R04 路径上满足目标与停止条件；已证明违规不被重入/克隆/推进消除，
恢复不扩大授权、不丢失既定证据、不重复业务提交；正常开发与既有有效回归保持通过。未新增
发布/版本变更；等待独立验收。

## 29. 控制流收敛修复轮（2026-12-17，基线 0.0.84 / HEAD `8542b630` / 最近产品提交 `3ea2bca6`）

> 范围：操作生命周期、动态门禁、授权持续性、真实副作用与完成判定；不整体重写、不新增审批/原因码、不升版本、不提交/推送、不手改发行树。作者侧组合验收与证据留在 `analysis/controlflow-convergence-round2.md` 与 `analysis/evidence/controlflow-convergence-2026-12-17/`。

### 29.1 修复前复现（当前 dev 候选部署，真实 Git hook）

`repro/repro_v01_v04.py` 在修复前记录：
- V01：归档业务提交失败后修改声明验证输入，同决定重试 `WF_OK` 并归档失效 Check；
- V02：stop 提交失败后 `task-pause`/`task-resume`，同决定重试提交 hook 改写的 `return 999`；
- V03：分支策略拒绝回退后仅 `git revert` 仍无法通过公开入口重新核实推进；
- V04：任务/实例失败事实二次提交失败时，回执缺少本地/克隆边界，干净克隆无法区分已证明违规与来源证据不足。

### 29.2 修复后行为

| 项 | 本候选 |
|---|---|
| 操作计划 | 顶层 `pending_operation` 持久保存动作快照与固定计划；普通动作覆盖 `task.action` 不影响未完成操作；新决定仅在未落地阶段替代；删除无消费者的 `remaining_steps` |
| 动态有效性 | 同一决定重试先核固定内容身份，再重新观察 Check/审查/批准/必需产物/验证输入；业务段已落地只补记录段，不重复业务提交 |
| 完成与投影 | `settlement_facts`/`archive_persisted` 区分完成/待记录/可恢复/已证明违规/来源不足/人工处置后已核实；`status`/`status --short`/`gate`/`archive`/`stop`/`task-abandon`/`run *` 与 `next` 同向 |
| 人工处置 | `commit_failure` 保留历史；只有当前 HEAD/Index/工作树内容核实恢复授权/基线且活动任务工作树回到授权内容才算解决；仅 revert 不算 |
| 失败事实边界 | 二次提交失败回执带 `failure_fact_persisted=false` 与本地边界；干净克隆按来源证据不足表达，不伪造违规事实 |
| 作者侧验收 | 新增 `V01`–`V09` 组合场景（注册表 91 → 100）；新增 `test_controlflow_convergence_v.py` 单测 |

### 29.3 验证结果

- 公开入口验收：`python3 scripts/tests/wf_acceptance/run.py`（全量 100 场景，见证据日志）
- 单元测试：`/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests`
- 代表集、R31–R37、实例/任务 repro、六项一致性检查：见 `analysis/evidence/controlflow-convergence-2026-12-17/after/`
- 发行树未重建（源码领先未升版本，`build-wf-release.py --verify` 按预期红）；`payload/` 不携带验收资产。


## 30. 决定/预览身份与作用域修复轮（2026-12-22，基线 0.0.93 / HEAD `798ed37c` / tag `wf-v0.0.93`）

> 输入：`/tmp/wf-review-r-093-codex.md`（A01–A06）与 `/tmp/wf-review-r-093-dsh.md`（P4–P8）作为待复核假设；
> 本轮逐项先在当前代码复现再修改。范围冻结在"决定生成 → 预览确认 → 正式执行 → Git 提交 →
> 记录持久化 → 失败恢复"的对象/路径/内容身份，以及文档/安装面一致性；不改产品规则（显式
> `--task/--run`、逐次提交授权已退役、审查独立性 advisory、无轮次上限等均保持），不升版本、
> 不发布、不手改发行树。作者侧临时发行根由 `build-wf-release.py` 构建到 `/tmp`（`--deploy release`
> 只作旧发行对照）。

### 30.1 本轮改动

| 层 | 文件 | 内容 |
|---|---|---|
| 运行时 | `payload/lib/wflib/tasks.py` | 新增预览身份能力：`preview_delivery_draft`（`{preview_digest, contents, changes}`）、`head_delivery_ids`、`resolve_declared_delivery`、`_resolve_commit_delivery`（按承诺摘要/身份给结论）（提交/已落地/变化/消失/读不到）；`task-abandon`/`task-replace`/`run terminate` 的草稿把预览内容身份带进去向；正式入口**只消费与核对**（不再用 `_mechanism_commit_grants` 按当前工作树自证）；多路径兼容授权按集合核对；`archive` 的 finish 决定新增 `commit_contents` 并在正式入口用它恢复人确认的完整提交集合；**归档草稿与正式入口都只接受 finish 条目**（`choice=commit` 条目已退役，给出即 `WF_RECORD_INVALID`），再带 `--include-preexisting` 不改变已确认集合；新决定缺 `commit_contents` 即拒，续做按固定计划，删除"按当前工作树推导提交集合"的第二套授权语义；结构化 `task` 作为唯一对象判据（无 subject 回退）；旧记录续做从记录补 `task` |
| 运行时 | `payload/lib/wflib/runs.py` | `run finish`/`run terminate` 的 `--decision` 收敛为**父记录组**通道（`_record_group_decisions`：只接受记录组 `choice=commit` 或绑定本实例的结案决定，错对象/错实例摘要/带 `task` 字段拒绝且不写 `closing.decision`）；`closing.commit_grants` 只来自父通道；`_persist_run_records` 按记录组作用域收窄授权；`run finish --draft` 增 `decision_draft`，`run terminate --preview` 给结构化 `decision_draft` 与带预览身份的 `disposition_draft` |
| 运行时 | `payload/lib/wflib/decisions.py` | `decision_binds_task(decision, task_id)`：**只认结构化 `task`**（缺/不等即不成立）；`subject` 是自由的人读线索，可引用别的对象，不参与对象判定（删除 `known_task_ids`/`mentioned_task_ids` 与 subject 回退，净删一条兼容分支与 O(n) 扫描） |
| 运行时 | `payload/lib/wflib/review.py` | 同摘要重复导入保留已有 `revisions[]`（A→B→B 与判定后重导不清空历史） |
| 运行时 | `payload/lib/wflib/cli.py` | help 与草稿/去向/记录组通道/结构化对象/`commit_contents` 口径对齐 |
| 运行时 | `payload/install.py` | 安装恢复说明改为"卸载保留同一 inode + 人工清理"（与 `uninstall.py`、设计稿 §4.4/§7.3 一致） |
| 产品文档 | `wf-framework-design.md`、`wf-framework-mechanism.md`、`payload/workflows/{quick-reference,control-flow,instance-flow,review-flow}.md`、`skills/{wf-continue,wf-finish,wf-review-action}/SKILL.md` | T1 确认身份可核对、记录组/子任务作用域分开、结构化对象、判定前后报告修订边界、机制稿 §9.1 报告 schema 与 `--as` 必填、卸载锁口径统一 |
| 验收材料 | `scripts/tests/wf_acceptance/scenarios.py` | 新增 `W01`–`W07`（注册表 159 → 166）；`U09` 帮助示例按新形状从草稿取摘要/确认集合 |
| 机制单测 | `scripts/tests/wf_review/test_report_variants.py` | 新增 A→B→B 与判定后同内容重导保留 revisions |
| 分析 | `analysis/business-operation-contracts.md`、本文件 | 不变量 11–13 与逐操作契约更新；本 §30 |

**未新增原因码/配置键/转移**（协议仍 38 码 / 13 配置键 / 11 条转移）；未改版本、未改发行树。

### 30.2 修复前复现（当前代码，真实临时项目 + `.wf/bin/wf.py`）

| 项 | 复现（修复前） | 根因 |
|---|---|---|
| A01 | 简化输入（主决定 + 逐路径去向，不附 `commit_draft`）在内容 A→B 后返回 `WF_OK` 并提交 B；完整输入返回 `WF_PREVIEW_STALE`。`task-abandon`/`run terminate`/`task-replace` 三入口一致 | 草稿去向只有路径/动作/理由，主决定摘要为空；正式入口用 `_mechanism_commit_grants` 按**执行时**工作树生成摘要再自比（T2 与 T2 自证） |
| A02 | 两个路径都确认 commit，执行前移走未跟踪新文件，返回 `WF_OK`，只提交剩余一个（干净克隆 `ModuleNotFoundError`） | 只从执行时的待处置集合出发核对"每个当前路径有去向"，看不到"确认集合里的路径消失了" |
| A03 | A 的草稿 subject 写"放弃 A，改由 B 接手"，用 `--task B` 执行返回 `WF_OK` 并归档 B，A 仍活动 | `decision_binds_task` 只判断目标 id 是否作为片段出现在文本里，subject 同时提到 A/B 时两边都成立 |
| A04 | `run finish` 接受指向另一任务的放弃决定、`object_digest=run:<另一实例>` 的 commit 条目，写入 `closing.decision` 并 `persisted=true` | 实例记录组通道把 `choice=commit` 当路径来源，未核操作类型/对象/路径/摘要 |
| A05 | 终止时额外附合法子任务 commit 条目后父实例 `persisted=false`，补齐父授权才成功 | `_terminate_decisions` 把子任务业务授权并入 `closing.commit_grants`，父记录组逐路径核对被无关路径挡住 |
| A06 | `archive --draft --include-preexisting` 后只用 finish 条目（草稿不再输出 commit 条目）、正式入口再带 `--include-preexisting` 报 `WF_PREVIEW_STALE`；错误回显只准备提交 `src/calc.py` | 主决定只有摘要，正式入口按当前工作树重新推导默认集合（未变化的开工前路径被排除） |
| A07 | A→B→B 与"判定 pass 后再导同内容"后 `revisions` 归零 | 同摘要重入不重写报告，但导入记录重建时只在"实际修订"分支复制 `revisions` |
| A08 | 机制稿 §9.1 写 `wf-review:v1`/`--as` 可选；`quick-reference:58`/`wf-continue:226` 仍要求 `commit_draft`；`install.py` 恢复说明说卸载删除 `.wf-lock`；设计稿 §4.4 仍写"uninstall 例外删除锁" | 退役/变更后的指引与实现未同批对齐 |

### 30.3 修复后行为（对应场景）

| 项 | 场景 | 断言 |
|---|---|---|
| A01 | `W01`、`U04`、`W05` | 最简与完整输入在内容变化后都 `WF_PREVIEW_STALE`（零提交/零记录改动、任务仍可继续）；重新预览 B 后可执行；未变化的 A 用原决定可执行；替换不创建继任者；终止不写 `closing` |
| A02 | `W02` | 确认集合逐路径结论：消失/内容变化/执行位变化在首个副作用前拒绝；已由合法操作落地的内容核实后跳过且不带走后续改动；确认的删除进历史；面外新增不扩大提交；干净克隆业务测试通过 |
| A03 | `W03`、`U01` | 结构化 `task` 与命令显式对象一致才执行；缺 `task` 的多对象放弃/内联决定被拒（错误出口指向预览骨架）；`subject` 引用别的对象不构成错对象；B 记录与 Git 状态不变；预览骨架可正常完成终止 |
| A04 | `W04`、`U05` | 无额外决定/合法 commit/合法结案决定都可 `persisted=true`；另一任务的放弃决定、错实例摘要、记录组外路径、带 `task` 字段的条目都被拒且不写终态、不产生提交；拒绝后合法决定仍可完成 |
| A05 | `W05` | 附合法子任务 commit 条目时父实例同样 `persisted=true`；`closing.commit_grants` 不含子任务业务路径；父通道错实例摘要被拒且零写入 |
| A06 | `W06`、`U09` | finish-only 与再带 `--include-preexisting` 都提交人确认的两条路径；默认不接手开工前改动；预览后内容变化/新增面内路径 `WF_PREVIEW_STALE` 且零提交 |
| A07 | `W07`、`test_report_variants::test_same_content_reimport_keeps_existing_revisions` | A→B 追加一条修订；A→B→B 与判定后同内容重导保留已有 revisions；判定后改内容按摘要拒绝 |
| A08 | `U09`、`W04`、`W06` | 帮助示例（含 `task`/`commit_contents`）可直接执行；机制稿 §9.1 schema 与真实骨架一致、`--as` 必填；`quick-reference`/`wf-continue`/`wf-finish`/`control-flow` 的提交身份口径一致；`install.py` 恢复说明与 `uninstall.py` 的保留锁行为一致 |

### 30.4 验证结果（实际跑过）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收 | `python3 scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过**（含 `W01`–`W11`） |
| 机制单测 | `python3 -m unittest discover -s scripts/tests/wf_runtime -t .` | 2481 tests，`OK (skipped=43)`（第九批新增实例前置、schema 证据与去向形状单测） |
| 审查单测 | `python3 -m unittest discover -s scripts/tests/wf_review -t .` | 458 tests，`OK`（新增 A→B→B 同内容重导例） |
| 命令行单测 | `python3 -m unittest discover -s scripts/tests/wf_cli_tests -t .` | 58 tests，`OK` |
| 文档/协议一致性 | `validate-wf-docs.py`、`validate-wf-design.py`、`check-wf-analysis.py`、`check-doc-refs.py`、`wf-protocol-docs.py --check` | 全绿（机制稿输入摘要按本轮改动更新基线） |
| 临时候选发行根 | `build-wf-release.py` 构建到 `/tmp` | 构建成功（0.0.93 快照）；`--verify` 按预期红（源码领先已提交发行树，未手改 `wf-release/`） |
| 安装资产边界 | `dev-manifest.json`/payload 清单 | 73 资产均在 `payload/` 与 `skills/`；不含验收矩阵、测试执行器、测试数据或 `scripts/tests` 依赖 |
| 版本/发行树 | `git status`、README 目标版本 | 版本仍 `0.0.93`；`docs/workflows/wf-release/` 无改动；未提交/未推送/未打 tag |

### 30.5 本表最终值

| 项 | 值 |
|---|---|
| 基线 | HEAD `798ed37c`（`chore(wf): release 0.0.93`），tag `wf-v0.0.93`；开始/结束工作树仅含本轮改动；版本仍 `0.0.93`；`docs/workflows/wf-release/` 未改 |
| dev 公开入口验收 | **166 场景 / 166 通过 / 0 失败**（`--deploy dev`，源码冻结后一次完整跑；`W01`–`W07` 全部通过） |
| 机制 / 审查 / 命令行单测 | 2476（skipped 43）/ 458 / 58，全部 `OK` |
| 文档与协议一致性 | `validate-wf-docs.py`、`validate-wf-design.py`、`check-wf-analysis.py`、`check-doc-refs.py`、`wf-protocol-docs.py --check` 全绿（协议 38 码 / 13 配置键 / 11 转移） |
| 干净克隆 | `W02` 在干净克隆里跑真实业务测试通过（A02 的业务后果：确认集合缩小会让新增模块缺失） |
| 夹具一致性 | `wfdrive.bind_archive_fixture` 改为按草稿预览身份 + 夹具自己的 commit 子集重算摘要并补 `task`/`commit_contents`（`test_template_cache`、`test_fixture_template`、`test_runner_budgets` 全绿） |
| 临时候选发行根 | `build-wf-release.py` 构建到 `/tmp` 成功；`--verify` 按预期红（源码领先已提交发行树，未手改发行树、未升版本） |
| 安装资产边界 | 73 项清单全部落在 `payload/` 与 `skills/`；无验收矩阵、测试执行器、测试数据或 `scripts/tests` 依赖进入 payload |

**未覆盖/边界**：`--deploy release` 只能作 0.0.93 旧发行对照（不是修改后源码的通过证据）；未在本轮升版本、未构建正式发行树；
`inspect`/维护类入口的只读路径未逐项新写场景（沿用既有 `R5*`/`L*` 覆盖）；审查修订历史只覆盖单槽位重导（多槽位并发不在本轮范围）。


### 30.6 复审后的收敛（2026-12-22 第二轮；对两份审查输入的独立判断）

> 输入：会话转交的两份复审分析（`a`：文档/并行口径/归档负担/旧格式兼容；`b`：修复状态核对/误报更正/本批新问题/真实问题排序）。
> 处理原则：只修可复现或可机械核对的缺陷；产品取舍与已登记人裁项不改；每项修正必须是净删除或口径统一，不新增第二套语义。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 多会话说明互相矛盾（a.1） | 真问题（措辞会让 AI 把"同对象并行"读成非法） | `quick-reference` 与 `session-flow` 改为"每个会话各带显式 `--task`；不同对象各带各的 id，**同一对象也可由多个会话接续处理**"；设计稿 §1.1 同步"对象不独占" |
| `subject` 提及其它任务即拒的新陷阱（b.§3.4） | 真问题（合法人话被误判为错对象） | 决定对象**只认结构化 `task`**（`decisions.decision_binds_task`）；删除 `known_task_ids`/`mentioned_task_ids`/`require_structured` 与 subject 回退——净删一条兼容分支与每次收口动作的 O(n) 全仓扫描（b.§3.3 同时消失）；`subject` 可自由引用别的对象 |
| 旧归档决定"按执行时工作树推导提交集合"（b.§3.1/§3.2 一部分） | 真问题（虽然摘要能拒绝集合不一致，但留下两套授权语义） | 新 `archive` 决定**必须携带 `commit_contents`**（草稿预填；缺失 `WF_PREVIEW_STALE` 并给重出草稿出口）；删除 fresh 路径上的 `required_at_commit` 推导分支；中断续做仍按首次固定的路径/身份（T5），不按当前工作树重推 |
| 正常收工指引被异常恢复细节淹没（a.3） | 真问题（属密度，不是规则） | `wf-finish` 把"展示草稿→人确认→`--from-draft`"收成 2 步，把内容变化/记录段已落地/未落地/Check 日志/`--include-preexisting` 移到明确标注"低频；只在 next/facts 指向时读"的「异常恢复」节；`quick-reference` 的放弃/终止行只保留"去向文件原样导出、只填 action/reason"与作用域口径 |
| 夹具依赖"旧决定退回当前待交付集合" | 测试夹具问题（会掩盖新契约） | `wfdrive.bind_archive_fixture` 改为用草稿的**预览身份**按夹具自己的 `choice=commit` 子集重算摘要并补 `task`/`commit_contents`；运行时夹具（`test_archive_commit_consistency`、`test_l01_record_group_integrity`）同批补字段 |

**复核后不改（附理由；其中两项需人裁决）**

| 项 | 判断与理由 |
|---|---|
| 旧维护标记 `schema_version=1` 按 normal 兼容（a.4） | 真实运行分支，但**设计稿 §4.4 已登记为当前行为**（"旧 schema=1 的 done 标记按 normal 兼容"）。删除属于改变已登记产品行为，**需人裁决**；本轮不改，也不新增同类分支 |
| 自举 window 的全局阻断（b.§4.1） | 与设计稿 §1.1"阻断只约束受影响对象/动作"确有张力，但 §3 的阻断范围是已登记的产品规则，收窄条件属产品变更，**需人裁决**；不在本轮冻结范围 |
| 可选 `commit_draft`/显式 commit 授权通道（a.5/b.§3.2） | 它不是旧格式残留：当前 `--draft` 仍按逐路径生成它（U04 明确断言预览提供带内容身份的 `commit_draft`），且上一轮 A01 明确要求"完整兼容输入"与最简输入获得同等保护。删掉会缩小已声明可接受的输入面，需产品裁决；本轮只保证两种输入**同等核验** |
| 多路径显式授权条目的集合核对（b.§3.2） | 同上：当前草稿只产逐路径条目，多路径条目是手写兼容输入；已按集合原子核对（不臆造单路径承诺），保留但不再扩张 |
| 旧记录续做时从记录补 `task` | 不是"旧格式兼容"而是 T5 恢复：记录本身证明该决定属于该任务；没有它，升级前在途的放弃/归档记录将无法续做。保留 |
| `quick-reference` 整体重写（a.2） | 属产品文档结构调整（"只放定位与顺序"已在该页声明）；本轮只做上面两处口径修正与三行收敛，避免把低频恢复条件写成常态步骤 |
| 验证影响面机检化（b.§4.4）、按路径级失效替代决定级作废（b.§6）、移除 40+ 命令/体量（b.§4.3/§4.5） | 均为产品机制/范围变更，非本轮可判定；本轮只记录 |

**核对更正（对审查输入的质疑）**

- 审查称旧归档决定的退化路径会"按执行时状态决定提交范围"：当前实现的摘要覆盖 `{路径: 内容身份}` 的**精确集合**，集合不同必然 `WF_PREVIEW_STALE`，不会静默改变提交范围；它的实际代价是"合法但无法表达 `--include-preexisting` 的旧决定被拒"。本轮仍删除了该路径（统一语义），但原因不是安全漏洞，而是"两套授权语义"。
- 审查称 `subject` 多任务拒绝是"新陷阱"：成立，但修复方式不是放宽 subject 判据（会重新打开 A03），而是把对象判据完全交给结构化 `task`——本轮即按此修正，并删除了误判来源。
- 审查把"锁生命周期/三态机/preexisting/pause-resume/stop 文法"归为已裁复杂度观察项：与设计稿/机制稿的登记一致，本轮不重复处理。


### 30.7 第三轮复审修正（2026-12-22；归档选路/全局路由/实例授权口径）

> 输入：会话转交的两份复审分析（a：归档回显与指引、全局 status 前置、实例两套授权、旧兼容、重出草稿；b：三处文档语义残留、changed 整批拒绝、自举阻断、旧兼容残留）。
> 判断与修正仍按"只修可复现/可机械核对的缺陷；产品取舍与人裁项不改；修正须为净删除或口径统一"。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 归档回显/速查页教人删改 `commit` 条目来选路（a.1） | **真问题**：新决定选路只由 `finish.commit_contents` 完成，`commit` 条目已不选路；回显与摘要仍按它渲染，删改会造成"已移除/已纳入"的错觉 | ① `archive --draft` 的 `next`、`preexisting_note`、shared 说明、`facts.summary` 全部改为"提交集合随预览固定；要改集合先处置归属再重新 `--draft`（同路径 `--force`）"；摘要的"提交路径"改从 `finish.commit_contents` 渲染（旧的"待签决定: N 条"改为"人签确认: finish 1 条；本次提交 N 条路径（集合随预览固定）"）。② 正式入口增加一致性判据：**显式给出 `commit` 条目时其 subject 并集必须等于确认集合**，否则 `WF_RECORD_INVALID` 并说明"条目不再选路"（此前"追加路径"会被静默忽略）。③ 删除恒空的 `commit_pending` 事实与"提交授权待签：写 choice=commit 决定"的退役文案（无消费者、误导读者）。④ `quick-reference`/`wf-finish`/`help archive` 同口径；重出草稿的出口统一补"同路径加 `--force`" |
| 全局 `status` 把别的会话的记录失败写成新对象前置（a.2） | **真问题（文案层）**：`pending_records_next` 说"补齐后再选择新对象（不要用 task-new）"，与多会话并行/独立对象冲突；机制本身允许 task-new | 文案改为"有 N 个待恢复对象（见 facts.pending_records）：**要接续它们或推进依赖它们的步骤时**先重入 `<命令>`；独立对象可直接 task-new（恢复不是新对象的前置，也不要把它们当作已持久化）"；`violation`/`unverifiable` 分支同口径。不改任何门禁 |
| `run finish` 的持久化 docstring 与 `instance-flow` 仍写"没授权停在 persist_pending"（a.3） | **真问题（契约陈述与实现冲突）**：2026-12-21 起结案主决定即授权固定记录组，`--decision` 可省；同时未说明定义源何时随正常结束入库 | `runs.finish` docstring 与 `instance-flow` 统一为单一契约：`--decision`（可选）是实例记录组通道；不给时结案动作本身授权；记录组 = 实例记录 + 定义快照 + 已落盘声明产物 + 用户定义源（**仅当字节仍等于本实例固定快照**；独立修改只作 `definition_source_drifted` 事实、不静默提交）；缺口按 `missing_files`/`content_problems`/`index_conflicts`/`uncovered` 分类续做 |
| `control-flow` 同一行新旧规则并存（b.§2.1） | **真问题** | 删除"`subject` 必须点名当前任务 id"旧句，统一为结构化 `task` 判定 |
| `business-operation-contracts` 的 task-replace 行仍写"首条 subject 绑定 T"（b.§2.2） | **真问题** | 改为"首条结构化 `task` 等于 T；`subject` 只是人读线索" |
| `finish_commit_contents` docstring 仍写"旧决定返回 None 沿用原有推导"（b.§2.3） | **真问题** | 改为"新决定必须携带该字段；None 只剩按首次固定计划续做" |

**复核后不改（附理由）**

| 项 | 理由 |
|---|---|
| 预览后任一 changed 路径仍整份拒绝（b.§4.1） | 逐路径分辨能力只用于"已由合法操作落地"的豁免；提交**未变化子集**等于在无人确认的情况下缩小确认集合，正是上一轮 A02 禁止的静默缩小。策略与授权单位（整份决定）一致，不改 |
| 维护标记 schema=1、锁 holder 行识别、abandon/replace/terminate 的显式 `commit`/`commit_draft` 通道（a.4） | 前两项是设计稿 §4.4 已登记的当前兼容行为；第三项是当前 `--draft` 仍按逐路径生成、且上一轮 A01 明确要求"完整兼容输入"与最简输入同等保护的通道。删除均属产品裁决；本轮只保证两种输入同等核验、并在预览里标注其非必需 |
| 自举窗口全局阻断（a.2/b.§4.2） | 收窄条件属产品规则变更，需人裁决；不在本轮冻结范围 |
| 速查页整体重写 / 验证影响面机检化 / 体量收敛 | 产品文档结构与机制范围变更；本轮只做上面三处口径修正与已做的收工正常/恢复分层 |

**§30.7 验证（实际跑过，源码冻结后）**：dev 验收 **166/166**；机制单测 **2477**（`OK (skipped=43)`）；审查 **458** / 命令行 **58**（均 `OK`）；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。归档选路新增的一致性判据与摘要来源由 `test_controlflow_convergence`（摘要按 `commit_contents` 渲染、`commit` 条目不再显示为将提交）与 S17/S18/R323（删改 `commit` 条目被明确拒绝、不静默提交或丢弃）锁定。


### 30.8 第四轮复审修正（2026-12-22；归档决定彻底单一形状 + 通用字段说明纠偏）

> 输入：会话转交的两份复审分析（a：通用决定字段说明与实例通道冲突、旧格式兼容仍在运行、上轮修复复核；b：第四批事实核对、`commit` 条目只剩"犯错机会"、changed 整批拒绝/自举阻断未变）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 通用决定校验的 `field_notes` 宣称 `task` 必填（a.1） | **真问题**：`task` 不是 `DECISION_FIELDS` 成员，通用提示只在缺失必填字段时出现；实例记录组通道（`run finish`/`terminate` 的 `--decision`）反而**拒绝**带 `task`，模型照通用提示补字段会把有效决定变成拒绝输入 | 从 `field_notes` **删除** `task` 条目（不宣称通用必填）；`task` 的要求只留在命令级 `inputs`/预览说明（`run finish --draft` 已有"骨架不带 task，记录组通道拒绝带 task"；`archive`/`task-abandon`/`task-replace` 的 `inputs` 明确结构化 `task`）。无行为变化 |
| 归档 `commit` 条目只剩"犯错机会"（b.§2） | **成立**：上一轮把它降级为"必须与确认集合一致才合法"后，它已不能选路/收窄/扩大，只保留"改错即拒"的失败面；草稿里出现第二条可编辑条目还会让人以为能改集合（a.1 的归档侧同源） | **净删除整条通道**：① `archive --draft` 只输出 `finish` 条目（`task`/`object_digest`/`commit_contents` 由机制预填），不再输出 `commit` 条目；② 正式入口对外部决定（`--decision`/`--from-draft`）中的 `choice=commit` 条目**一律拒绝**（`WF_RECORD_INVALID`，facts 给 `entry_paths`/`confirmed_paths` 与"重新 --draft"出口），记录续做回放内部授权不受影响；③ 删除上一轮新增的等值核对与 `_explicit_*` 状态；④ `preexisting_commit_entry` 事实改名为 `preexisting_included`（草稿已无 commit 条目，原名名不副实）；⑤ `archive_draft_summary` 直接按 `finish.commit_contents` 渲染；⑥ CLI 帮助/示例、quick-reference、wf-finish、control-flow、wf-continue、机制稿 §4.5/§4.6、设计稿 §4.1、业务契约、§30.1/§30.2 同批对齐 |

**经复核后不同意/未改（按要求单列）**

1. **维护标记 `schema_version=1` 兼容、锁文件旧 `holder pid=...` 行识别（a.2）**：这不是"注释里出现旧术语"，而是设计稿 §4.4 已登记的当前行为（"旧 schema=1 的 done 标记按 normal 兼容"；旧锁标记用于复用同一 inode，避免升级后把正常锁当未知状态阻断）。"wf 尚无正式用户"是删除的**理由**，但删除本身是产品规则变更，需明确裁决；本轮不擅改，保留并记录。
2. **abandon/replace/terminate 的显式 `commit`/`commit_draft` 通道（a.2 第三项）**：不同意"已退役兼容材料"的定性。它是**功能性身份来源**：`disposition_draft` 承载预览内容身份，显式 `commit_draft` 条目是上一轮 A01 明确要求保留的"完整兼容输入"，并与最简输入获得同等核验（U03/U04/W01 锁定）；`run finish`/`terminate` 的 `choice=commit` 是**父记录组通道**（机制稿 §7.4 的当前契约），不是逐次提交授权。移除会缩小已声明可接受的输入面并推翻已完成的验收条件，属产品裁决；本轮保持，并在预览/帮助里标注"兼容、非必需"。
3. **预览后 changed 路径整批拒绝（b.§4.1）**：不同意"机械能力已就位、策略应跟上"的推论。逐路径分辨只用于"已由合法操作落地"的豁免；提交未变化子集等于在无人重新确认时**静默缩小**确认集合，正是 A02 禁止的失败面。授权单位是整份决定，策略与之一致。
4. **自举窗口全局阻断（b.§4.2）**：同意存在张力，但收窄条件是产品规则变更（设计稿 §3 已登记阻断范围），需人裁决；本轮不动。
5. **验证影响面机检化 / 速查页整体重写 / 体量收敛**：产品机制与文档结构变更，非本轮缺陷修复范围。

**验证（实际跑过，源码冻结后）**：dev 验收 **166/166**；机制单测 **2472**（`OK (skipped=43)`，删除归档 commit 条目相关过时单测与不再被生产代码使用的并集助手单测后净减 5）；审查 458 / 命令行 58 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。归档单一形状由 S17/S18/R323/W06（外部 commit 条目被拒、facts 给两个集合、零写入）与 `test_archive_draft_preexisting`（草稿只有 finish、`commit_contents` 承载集合）锁定。


### 30.9 第五轮复审修正（2026-12-22；旧格式兼容按"wf 未正式使用"前提清退）

> 输入：会话转交的两份复审分析（a：旧格式兼容仍在跑、用户前提已足以决定删除、对 §1.1 与自举/路径级策略的复核；b：五轮收敛报告与对上一轮反驳的逐条评判）。
> 判断原则：仓库自身声明 wf 尚未正式使用（AGENTS.md / 设计稿"wf 从未正式使用"），且用户连续五轮转交的复审均要求清退未正式使用的旧格式。上一轮"已登记行为 → 需人裁"的程序理由成立，但登记本身不是保留旧格式的独立理由；本轮按"未正式使用"前提**清退实际接受旧格式的运行分支**，并同批更新设计/机制与帮助（不保留"登记了所以保留"的循环论证）。

**已清退（净删除，均非当前 schema 的有效输入）**

| 分支 | 处理 | 替代行为 |
|---|---|---|
| 维护标记 `schema_version=1` + `done/finished/completed` → normal（4 份副本） | 删除；任何已存在标记都按"上一次维护未完成"处理 | 阻断写并给"重跑原命令 / repair"两个出口（旧 done 标记不再被当成已完成） |
| 锁文件旧 `holder pid=... start=...` 行识别（4 份副本） | 删除；`recognizable_mark` 只认固定标记或其前缀；一并删除已无用的 `re` 导入 | 旧格式锁按"未知锁对象"拒绝（`LockUnavailable`，`unknown lock mark`），保留原字节交 repair |
| abandon/replace/terminate 的显式 `commit`/`commit_draft` 授权通道 | 删除：预览不再输出 `commit_draft`；正式入口只接受首条放弃/替换/决定，数组里出现后续 `commit` 条目即 `WF_RECORD_INVALID`；删除 `_normalize_abandon_grants`、多路径集合授权分支、`unconfirmed` 状态与 `delivery_grant_draft` 的非 stop 生成点 | 内容身份只由 `disposition_draft` 的 `contents`/`preview_digest` 与逐路径条目承载；缺身份仍按 `WF_COMMIT_NOT_AUTHORIZED` 拒绝并可重出草稿补齐 |
| `.wf/preparations/` 的"项目数据"表述 | 设计稿两处与 `runs.py` 模块说明改为"已退役、残留按外来路径报告" | 与 `protocol/project_data.json` 的 R12 声明一致 |

**保留（并说明理由）**

- `stop` 的 `choice=commit`：当前收工控制流程的实际提交路径组，不是旧格式；
- `run finish/terminate` 的 `choice=commit`：父实例记录组授权通道（机制稿 §7.4 当前契约），不是逐次提交授权，本轮复审 b 也已更正其分类；
- 旧任务/实例 **schema 的拒绝/只读诊断**：格式有效性检查，不是接受旧格式的兼容分支（复审 a 同此判断）；
- `_mechanism_commit_grants` 与 `commit_grant_paths`：只服务 stop/archive 记录的固定计划回放。

**复核后仍未改（产品决策）**

- 自举窗口全局阻断的收窄（§1.1 张力真实，规则变更需人裁）；
- changed 路径整批作废（同一决定只提交经确认的完整集合；局部重签是新增机制，不是当前策略缺陷——复审 b 已更正该定性）；
- 验证影响面机检化、速查页整体重写、体量收敛（建议项，非本轮缺陷）。

**验证（实际跑过，源码冻结后）**：dev 验收 **166/166**；机制单测 **2472**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。旧格式清退由 `test_lock`（旧 holder 行按未知锁拒绝且原字节不变）、`test_record_eligibility_and_rule_validity`/`test_maintenance_marker`（旧 done 标记 → pending）、以及 U01/U02/U03/U04/U07/U10/W01/W05/R5J/R328/R329/R330 等验收（只接受首条决定、内容身份由去向承载、缺身份拒绝、重出草稿补齐）锁定。


### 30.10 第六轮复审修正（2026-12-22；归档出口/摘要与父通道口径对齐）

> 输入：会话转交的两份复审分析（a：归档共享规则缺项出口仍教人用已退役的 commit 条目、父记录组通道两处口径不一致、验收仍标"完整兼容输入"；b：六轮收敛报告，确认旧格式清退完成、仅剩自举待裁决）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 归档共享规则缺项出口/摘要仍指向"把规则加入 commit 条目"（a.1） | **真问题**：归档决定只接受 finish 条目，照出口操作必被 `WF_RECORD_INVALID` 拒绝 | 全部改为"扩面并重跑 task-check 后**重新 `archive --draft`（同路径加 `--force`）**，由新 `finish.commit_contents` 覆盖该规则并请人确认"：`_archive_draft` 的 shared 说明、`archive_draft_summary`、`archive --draft` 的 `next`、`cmd_archive` 的两处出口（`WF_CHECK_FAILED`/`WF_RECORD_INVALID`）、`changes_persisted_fact` 的授权缺口出口、`verification_inputs.not_committed` 的指引；机制稿 §4.5 的 `preexisting_suggested_entry` 同口径。R323 增加断言：摘要/出口不得出现"加入 commit"，必须指向 `archive --draft`（锁定该回归） |
| 父记录组通道"兼容可选"与"授权已退役"两处口径冲突（a.2） | **真问题（定义不一致）**：`run finish/terminate` 的 `--decision` 主决定授权整个固定记录组；显式 `choice=commit` 是**可选的路径范围限制**（只提交其覆盖的记录组路径；必需路径未覆盖时停在 `persist_pending` 并列出 `uncovered`） | CLI `run --decision` 帮助、instance-flow（两处）、wf-continue、机制稿 §6.4/§7.4 统一为上述口径；不再用"兼容可选"描述当前通道。行为不变 |
| 验收仍标"完整兼容输入"（a.3） | **成立（标签残留）**：W01 的完整输入变体上一轮已删除，但场景标题/返回串仍写"完整输入等价" | W01 标题与返回串改为"决定 + 带预览内容身份的去向"；场景内已只验证当前决定形状 |
| `plan[].decision_ref` 描述仍提 `commit_draft`（b 未列，但同源残留） | **真问题（文档残留）** | 机制稿 §7.4 改为"其 `disposition` 提前向预览给出内容身份" |

**复核后不改（与前轮一致）**

- `stop` 的 `choice=commit`、`run finish/terminate` 的父记录组通道：当前功能通道，保留；
- 旧 schema 的拒绝/只读诊断：格式有效性检查，保留；
- 自举窗口收窄：唯一待用户裁决的机制项（收窄规则现成）；
- changed 路径整份作废、验证影响面机检化、速查页重写、体量：维持前轮定性。

**验证（实际跑过，源码冻结后）**：dev 验收 **166/166**；机制单测 **2472**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.11 第七轮复审修正（2026-12-22；run 范围限制保持、替换空去向、自举收窄、去旧补齐）

> 输入：会话转交的两份复审分析（a：`run finish` 重试丢失显式提交范围、干净树 `task-replace` 拒绝自己的预览草稿、仅在途 bootstrap 草稿阻断无关任务、续做仍给旧决定补 `task`；b：摩擦面与第六轮持平，仅剩自举待裁决）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| `run finish` 重试把"显式范围限制过滤后为空"当成"无限制"（a.1） | **真问题（授权放大）**：`grants` 先按当前记录组过滤，过滤为空后 `_covered` 退回全组授权；只授权定义源、定义源漂移退出记录组后重试，曾把未授权记录组全部提交 | `runs._persist_run_records` 区分"是否给过显式限制"与"过滤后的覆盖集合"：`explicit_grants` 一旦存在就保持限制，`_covered` 仅在**从未给过显式条目**时返回全组授权；`closing.commit_grants` 存**用户给出的原始范围**（不按当前组过滤），续做重试仍知道限制存在。H05 新增反例 4 锁定（只授权定义源 → 首次 uncovered；漂移后不带决定重试仍 `persisted=false` 且列出 uncovered、不提交其余记录组） |
| 干净树 `task-replace` 预览自产的空 `disposition` 被正式入口拒绝（a.2） | **真问题（草稿/消费契约不一致）**：预览给出 `contents={}` + 合法 `preview_digest`，入口把"空 contents"当"缺字段"判 `WF_RECORD_INVALID` 并要求重预览（重预览还是同一结构） | `_resolve_abandon_operation` 删除"`preview_digest` 必须配非空 contents"的前置拒绝，只核摘要与映射是否一致（空映射的摘要也合法）。新增 `W08` 场景：干净树 `--preview` 的 `decision_draft` 原样执行必须成功 |
| 仅在途 bootstrap/initialize 草稿阻断无关任务（a.3） | **真问题（§1.1 摩擦）**：活基线/配置可用时，一个尚未批准 `baseline-apply` 的自举任务记录仍触发全局阻断；设计稿 §5.7 第 5 步原本把它登记为设计行为 | 按"普通任务只按**当前**基线/配置是否可用判定"收窄：`bootstrap_prerequisite` 不再因"在途自举任务尚未覆盖 baseline-apply"或"批准记录为空"阻断；保留（a）缺配置/缺基线/治理面不可用、（b）已批准 `baseline-apply` 内容与活文件不一致、（c）同一时间只允许一个在途初始化/接入任务的限制。设计稿 §5.7 第 5 步与 control-flow 同批改写；新增 2 个单测（草稿自举不阻断、已批准内容变化仍阻断）。**这是本轮唯一的产品规则变更，按 §1.1 与复现证据判定；如需回退只需恢复该分支并还原设计稿一句** |
| 放弃/归档续做仍给缺 `task` 的旧决定补字段（a.4） | **真问题（旧格式回退残留）**：当前入口生成的决定都带结构化 `task`，补字段只服务无正式存量的旧记录 | 删除 `cmd_task_abandon` 的 `_reconstructed` 补齐与 `cmd_archive` 的 `_resume_landed_record` 补齐；当前格式续做（决定自带 `task`）不受影响 |

**复核后保留（与复审一致）**

- `stop` 的 `choice=commit`、`run finish/terminate` 的父记录组 `choice=commit`（显式范围限制）：保留，且本轮修复了限制在重试时的持久性；
- 旧 schema 的拒绝/只读诊断、changed 路径整份作废：保留（复审 a 同意）；
- 验证影响面机检化、速查页重写、体量：建议项，非缺陷。

**验证（实际跑过，源码冻结后）**：dev 验收 **167/167**；机制单测 **2474**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.12 第八轮复审修正（2026-12-22；基线生效证据、失败出口按操作、去向只认预览对象）

> 输入：会话转交的复审分析（a：首次接入未批准草稿可被普通任务使用、替换过期出口指向放弃草稿、任务级裸数组去向仍可提交；b 无新增）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 首次接入只写草稿（无批准记录）也能建普通任务（a.1） | **真问题**：上一轮把"没有 `baseline_apply` 记录"当成"已有可用基线"，而首次接入本来就是先写草稿再批准 | `bootstrap_prerequisite` 增加生效证据：必须存在覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的已批准 `baseline-apply`（活动或已归档任务里的记录都算）；仅有刚写入的草稿时阻断并指向"在接入任务里 `baseline-apply --preview` 并请人批准"。在途自举任务批准过的内容与活文件不一致时仍按 `changed` 阻断（保留）。`wf-start` 的旧规则句同批改写；新增单测（草稿阻断、归档批准记录放行） |
| `task-replace --preview` 过期后出口指向 `task-abandon --draft`（a.2） | **真问题**：`_resolve_abandon_operation` 的失败出口写死 `task-abandon`，按它重预览拿到的是另一操作的身份（`WF_RECORD_INVALID`）；`run terminate` 同源 | 新增 `_preview_command(operation, task_id, preview_command)`：放弃→`task-abandon --task <id> --draft`、替换→`task-replace --task <id> --decision <原决定文件> --preview`、终止→`run terminate --run <id> --preview`（`abandon_operation_preflight`/`_apply_abandon` 透传 `preview_command`，`runs.py` 传实例命令）；`identity_conflicts` 的 next 同样按操作生成。**不改变** `preview_digest` 的 operation 域（终止仍按 `task.abandon` 计算身份，避免破坏既有预览身份） |
| 任务级去向仍接受裸 `changes` 数组/缺 `contents`、`preview_digest`（a.3） | **真问题**：帮助写明两字段必填，但 `_normalize_abandon_disposition` 把数组包成对象、身份只靠逐条摘要，等于保留第二种外部格式 | `_normalize_abandon_disposition` 只接受预览对象：非对象（数组/字符串等）→ `WF_RECORD_INVALID` 并指向 `disposition_draft`；缺 `contents`/`preview_digest` → `WF_RECORD_INVALID`；`contents` 必须是映射（空映射合法，W08 锁定）。逐路径 `object_digest` 保留作一致性核对。U01/U02/U03/S13 等手写去向改为从预览对象派生；U03 的"授权缺口"改写为"覆盖缺口"（保留预览对象、漏掉一条去向 → `WF_WORKSPACE_UNRESOLVED`，重出草稿覆盖后成功） |

**复核后保留（与复审一致）**

- `stop` 的提交路径组、父实例记录组的显式范围限制、非当前 schema 的拒绝/只读诊断、changed 路径整份作废：保留；
- 验证影响面机检化、速查页重写、体量：建议项，非缺陷。

**验证（实际跑过，源码冻结后）**：dev 验收 **167/167**；机制单测 **2475**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.13 第九轮复审修正（2026-12-22；实例生成子任务前置、schema 证据、集合身份必核）

> 输入：会话转交的复审分析（a：实例生成任务绕过自举前置、非当前 schema 记录被当作基线生效证据、`preview_digest=null` 时退回只核逐路径摘要；b 无新增）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 实例生成子任务绕过 `task-new` 的自举前置（a.1） | **真问题**：`run advance` 直接 `new_task_record`，草稿基线仍能生成普通子任务（直到 task-start 才拦），已有在途 bootstrap 时还能生成第二个 bootstrap 子任务 | 抽出 `tasks.task_creation_prerequisite(root, kind, ignore_task_id=None)`（唯一实现）：普通步骤走 `bootstrap_prerequisite`，initialize/bootstrap 步骤走"同一时间只一个在途自举任务"；`cmd_task_new` 与 `run advance` 共用，续做用 `ignore_task_id` 不与自己冲突。`run advance` 在前置失败时不写 run.action、不生成任务。设计稿 §5.7、机制稿 §7.3 同批登记；新增 `W09`（草稿基线 → `WF_CAPABILITY_UNAVAILABLE` 且无子任务；在途 bootstrap → `WF_TARGET_COLLISION`） |
| 非当前 schema 的记录被当作基线生效证据（a.2） | **真问题**：`_baseline_approval_evidence` 只看 `baseline_apply.files`，schema_version=1 的归档记录仍让普通任务可建 | 证据扫描复用 `eligibility.task_record(record)["schema_current"]`，非当前 schema 跳过；新增单测（旧 schema 归档记录 → 仍按无批准证据阻断） |
| `preview_digest` 为 null/空时退回只核逐路径摘要（a.3） | **真问题**：归一阶段只检查键存在，集合身份只在摘要有值时核对，与"两字段必填"契约不符 | `_normalize_abandon_disposition` 要求 `preview_digest` 为非空字符串；`_resolve_abandon_operation` 对任何提供的去向**始终**核对 `preview_digest == preview_contents_digest(contents)` 与"去向路径 ⊆ 预览路径"（空 `contents` 仍合法，对应干净工作树的空映射）。新增 5 个单测（裸数组、缺字段、空/空白/null 摘要、合法空映射、合法对象） |

**复核后保留（与复审一致）**

- 已接入项目后续编辑配置不要求永久匹配历史批准摘要（R5G 通过）；
- `stop` 的提交路径组、父记录组显式范围限制、旧 schema 拒绝与只读诊断、changed 路径整份作废；
- 验证影响面机检化、速查页重写、体量：建议项。

**验证（实际跑过，源码冻结后）**：dev 验收 **168/168**；机制单测 **2481**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.14 第十轮复审修正（2026-12-22；终止重试保留父通道范围限制、实例速查行口径）

> 输入：会话转交的复审分析（a：`run terminate` 子任务提交失败后重试会扩大父记录组提交范围、`instance-flow` 速查行仍要求额外 `commit` 授权）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| `run terminate` 重试重建 `closing` 覆盖已记录的 `commit_grants`（a.1） | **真问题（授权放大）**：首次结案只授权父记录文件，子任务提交失败后同计划重试（不带 `--decision`）会用空 `extra_decisions` 重建 `closing`，`commit_grants` 变空 → `_persist_run_records` 视为无限制 → 未授权的定义快照被一并提交 | `runs.terminate` 的 ③：若 `run.closing` 已是 `mode=abnormal`（同计划续做），**保留首次固定的结案意图**（`close_token`、`commit_grants`、`record_group` 等），只把本次父通道显式追加的授权**并集**进去（`commit_grants` ∪ 新授权，`record_group_decisions` 去重追加）；`task_dispositions`/`decision` 按本次计划刷新。首次结案仍按原逻辑新建。`WF_PERSISTENCE_FAILED` 的 `steps` 缺失事实同时带出 `uncovered`/`missing_files`/`content_problems`/`index_conflicts`，如实报告范围未覆盖的路径。新增 `W10`：首次失败记录 `commit_grants=[run record]`；同计划重试 `persisted=false` 且 `uncovered` 列出定义快照、快照不进 HEAD；显式追加授权后 `persisted=true` |
| `instance-flow` 速查行要求"取得覆盖全部路径的 commit 授权"（a.2） | **真问题（指引冲突）**：与同文件 §89 的"结案主决定即授权固定记录组、`--decision` 可省"矛盾，会在正常收尾时多要一次授权 | 速查行改为：`run finish` 结案主决定即授权固定记录组（`--decision` 可省）；只有要**限制**提交范围时才用显式 `choice=commit` 条目；`persist_pending` 只在缺件/内容不符/显式范围未覆盖必需路径等真实缺口时出现，按 `facts` 分类补齐。机制稿 §7.4 同批登记"终止续做保留首次结案意图" |

**复核后保留（与复审一致）**

- 父记录组显式范围限制、`stop` 的提交路径组、旧 schema 拒绝、changed 路径整份作废；
- 验证影响面机检化、速查页重写、体量：建议项。

**验证（实际跑过，源码冻结后）**：dev 验收 **169/169**；机制单测 **2481**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.15 第十一轮复审修正（2026-12-22；终止续做带原计划、计划内多余条目统一拒绝）

> 输入：会话转交的复审分析（a：终止中断后 `status --run` 漏掉原 `--plan`、保留分支静默接受退役 `commit` 条目；b 无新增）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 终止中断后 `status --run` 只提示 `run terminate`（缺 `--plan`），照做 `WF_PATH_INVALID` 且错误出口让人重新预览（a.1） | **真问题（恢复指引不完整）**：终态前仍需原计划，终态后只补记录组提交；两种阶段状态可区分 | `runs.terminate` 的 action inputs 记录 `plan` 路径；`protocol.run_view` 投影 `plan_path`；`next_for_run` 的"正在结案"分支在 `closing_mode=abnormal` 时给出 `run terminate --run <id> --plan <原计划>`（无路径时给占位），并说明"同一计划，不需要重新预览/重新决定"。`run terminate` 缺 `--plan` 的 `WF_PATH_INVALID` 在已有在途结案时也改为指向原计划。`instance-flow` 与 `--plan` 帮助同批说明。W10 增断言：子任务记录组续做后 `status --run` 的 next 带 `--plan` 与原计划路径 |
| 保留分支静默接受退役的 `commit` 条目（a.2） | **真问题**：计划解析允许首条决定后附 `commit` 条目；放弃分支由 `_reject_extra_decisions` 拒绝，保留分支直接忽略 → `WF_OK` 掩盖指令未生效 | 计划解析在**分流前**统一拒绝任何多余条目（`only the disposition Decision is accepted; commit grant entries are retired`，给 `choices` 与去向承载说明）；保留/放弃一致。新增 `W11`：保留决定 + 旧 `commit` 条目 → `WF_RECORD_INVALID`、零写入；去掉多余条目后同一计划可完成保留 |

**复核后保留（与复审一致）**

- 父记录组 `--decision` 的范围限制、`stop` 的提交路径组仍有现行用途（本次只拒绝子任务计划内的多余条目）；
- 旧 schema 拒绝、changed 路径整份作废、验证影响面机检化/速查页重写/体量：维持前轮定性。

**验证（实际跑过，源码冻结后）**：dev 验收 **170/170**；机制单测 **2481**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。


### 30.16 第十二轮复审修正（2026-12-22；续做记住原计划文件位置、保留任务拒绝 disposition）

> 输入：会话转交的复审分析（a：终止续做命令记住 `--plan` 但没记住文件位置/未正确引用，换目录后找不到原计划；保留子任务时 `disposition` 被静默忽略）。

**已修正**

| 项 | 判断 | 修正 |
|---|---|---|
| 终止续做命令的 `--plan` 是相对路径且未引用（a.1） | **真问题（恢复指引不可执行）**：从子目录用带空格相对路径发起，换回项目根续做时路径按新 cwd 解析失败、未加引号报用法错误；实际只需记住首次读取的文件位置 | `runs.terminate` 在读取前把 `--plan` **绝对化**（`os.path.abspath`），action inputs 记录绝对路径；`next_for_run` 与缺 `--plan` 的 `WF_PATH_INVALID` 出口用 `shlex.quote` 引用该路径。`--plan` 帮助与 instance-flow 同批说明"按首次读取的绝对路径记住"。W10 改为从子目录用 `"close plan.json"` 发起、回项目根检查 `status --run` 的 next 含带引号的绝对路径，并用绝对路径续做成功 |
| 保留任务时 `disposition` 被静默忽略（a.2） | **真问题**：保留=任务脱离实例继续开发，文件去向属后续任务操作；入口返回 `WF_OK` 却未提交业务文件，掩盖"指令未生效" | 计划解析在分流前拒绝保留条目的 `disposition`（`WF_RECORD_INVALID`，出口指 `stop --task <id>` 或改为放弃；disposition 只适用于放弃）。`--plan` inputs 与 instance-flow 同批说明。W11 增加反例：保留 + 提交去向 → 拒绝、零写入；去掉 disposition 后保留计划可完成 |

**复核后保留（与复审一致）**

- 父记录组 `--decision` 的范围限制、`stop` 的提交路径组继续承担现行功能；
- 旧 schema 拒绝、changed 路径整份作废、验证影响面机检化/速查页重写/体量：维持前轮定性。

**验证（实际跑过，源码冻结后）**：dev 验收 **170/170**；机制单测 **2481**（`OK (skipped=43)`）；审查 **458** / 命令行 **58** 均 `OK`；`validate-wf-docs`/`validate-wf-design`（输入摘要 4/4）/`check-wf-analysis`/`check-doc-refs`/`wf-protocol-docs --check` 全绿；候选发行根重建并安装到独立临时项目 **85 项资产、无验收矩阵/测试执行器/测试数据/`scripts/tests` 依赖**。

### R5 后续裁决

| 人的决定 | 缺口与影响 | 保留的控制、证据与出口 |
|---|---|---|
| 撤回干净克隆必须重新证明实例完成（charter T7.3） | 历史产物在结案后独立变动，不应使日常查询要求重新结案 | 原操作仍锁定提交组和授权，失败保持待续做，提交后核实际 HEAD。历史成员和提交来源走 `inspect`；已证明的提交偏离仍交人处置。见 R5H、R5I、K01A–C、N04、L02 |
| spec 周期治理降为提示 | 到期及巡检节奏不提供新的业务验收事实，非法周期只影响相应提示 | 规则索引、策展、内容锚点、依赖保护仍参与业务流程。完整 `status` 给核实和巡检提示，需要回收或统计时由人调用 `inspect`。见 R5G、P05 |
| 退役旧实例记录接受 | 缺创建输入时恢复会补造内容，旧对象式略过答复与当前写入形态不符，缺固定组的 done 无法核实 | 当前固定意图和待提交记录仍可重入。旧形态由人按 `inspect` 核对原事实，或明确走重新创建、记录恢复、异常终止。见 `test_run_create_resume`、R5D、R5I、H04 |


### 归档确认、本机执行器与卸载锁裁决

| 决定 | 正反证据 |
|---|---|
| 归档确认绑定展示的内容 | R5A 验证两个公开入口的旧决定在新 Check 下仍被拒，拒绝保持任务记录及 Git HEAD、Index、工作树，同内容重检可复用；V01、V07、N02 核原决定的重入与日志边界 |
| 解释器由本机用户决定是否采用项目建议 | R5T 验证项目建议与本机启动路径必须匹配，含链接路径差异；已选择的解释器失效时仍明确停下。R5E 验证系统命令转交恢复参数与短指纹，独立入口保留备份，HEAD、Index 不变 |
| 默认卸载保留锁对象 | R5U 验证真实持锁期间拒绝卸载，成功后保留 inode 与忽略行。旧卸载的尾段恢复仍由 R5L 覆盖 |
| 收工和直接放弃的首次提交绑定展示内容 | R5J 通过已安装入口拒绝过期和空摘要，比较外部 Git 的 HEAD、Index、工作树及任务记录，再用新草稿提交；S17 核提交与保留混合处置，N03、R01、R321 核跨进程失败重试 |
| 损坏项目配置可诊断及受控恢复 | R5K 核语法、类型、编码和重复键错误经 status、inspect、ready 可见，依赖配置的创建和 Check 关闭门禁，暂停仍可用。来源变化拒绝旧确认，系统入口转交同一预览并备份原文，外部 Git 确认 HEAD 与 Index 不变 |

### 旧兼容复核

| 读取点 | 当前写入、消费与处置 | 证据 |
|---|---|---|
| 实例结案来源 | 正常和异常结案写令牌，`inspect` 用它核原始提交来源。缺令牌时报告来源证据不足；已记录的提交违规仍闭锁，当前固定计划续做仍由原路径负责。 | R5I、L02、N04 和结案来源单测 |
| 批准产物列表 | 当前批准记录有分级。各读取者按分级重算产物集合，记录中的名单不再决定批准范围。名单仍供作者侧 R62 验收回读。 | `test_artifact_names`、S03、S05 |
| 策展和审查的历史形状 | 缺规则实质摘要要求重策展；显式空摘要是当前纯文档规则的合法值。审查材料缺 `diff.paths` 拒绝。逐轮视图直接报告导入数量、判定与阻断；固定轮次证据和主会话复核继续参与门禁。 | `test_spec_matched_curation`、`test_report_boundary`、R5R |
| 未绑定 Check 的关闭记录 | 当前判定与只登记入口以当次 Check 身份写关闭处置。经复核核实的旧处置缺此绑定时，保留 blocking，不从历史上查找同名验证的绿结果。通过当前 Check 重新登记即可完成，已绑定历史关闭继续按原 Check 核对。 | S07 使用已安装入口生成有效关闭，再用独立 repair 构造缺绑定记录。status、gate 与 review-decide 一致阻断，重交有效证据后归档。 |
| Git 仓库形态摘要 | 当前定义源、快照和部分产物核对仍消费仓库形态摘要；推进写入 Git blob 身份取决于该身份能否读取。保留读取和恢复逻辑。 | K02、K04、L03 |
| 退役原因码 | 1B 裁决将五个无码值生产者的退役项移出运行期协议，原含义保存在作者侧，码值不得复用。 | 设计稿 §8.2、`test_commit_authorization_gate`、发行安装边界核对 |
| 审查表单收敛 | 2A 允许最小复核只填实际核实的轴，缺口出口给可直接保存的确认草稿。同一回显去掉重复覆盖事实，现行人签字段及门禁保持。 | R6A 验证只填一轴、采信报告、未填确认拒绝、错锚拒绝、正确确认后归档。 |

## 31. 有效配置快照与放弃残留修复轮（2026-12-22/23，基线 0.0.94 / HEAD `01aa53e0` / tag `wf-v0.0.94`）

**范围**：修复普通任务使用未批准 `.wf/project-config.json`、已批准基线/配置未核对当前摘要、`task-approve`/`task-start`/Check/gate/实例生成子任务未共用有效配置判定，以及 `tasks._apply_abandon()` leftover 分支 NameError；补齐真实临时项目回归测试；同步必要文档。不升版本、不修改 `docs/workflows/wf-release/`、不提交/推送、不新建 Trellis 任务。

### 31.1 根因与唯一解析器

- 根因：`_resolve_tdd()` 直接读取活 `.wf/project-config.json`；`_baseline_approval_evidence()` 只核 `baseline_apply.files` 不核 `digests`；`bootstrap_prerequisite()` 对没有 `baseline_apply` 的在途 bootstrap 直接跳过且不检查活文件是否被改动；`task-approve` 未核有效配置快照（也未调用自举前置）；`check.verification_timeout` 等配置读取直接取活文件；`_apply_abandon()` leftover 分支引用未定义 `to_commit`。
- 唯一解析器：`tasks.effective_baseline_config()`（`tasks.py`）扫描活动与归档的当前 schema 任务记录，取最近一条覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的已批准 `baseline_apply`，比较其 `digests` 与当前两文件摘要；返回 `effective`、`effective_source`、`approved_files`、`approved_digests`、`current_digests`、`changed_after_approval`、`pending_bootstrap`。`effective_config_problem_facts()` 统一阻断 facts 与出口（`baseline-apply` 或恢复原字节）。
- 消费者：`bootstrap_prerequisite`/`task_creation_prerequisite`（`task-new`、`run advance`、`task-rework`/`task-replace` 创建普通任务）、`task-approve`（含 `_resolve_tdd` 与草稿/正式/机械修订入口）、`task-start`、`check.current_anchor`、`check.verification_timeout`、`gates.evaluate_cli` 的普通任务判定（含 `gate --run` 的当前普通任务）。initialize/bootstrap 自身可读写活文件，但其 Check/Finish 仍需覆盖两文件的 `baseline-apply`。
- 提示与内容身份：Check `config_digest` 仍对当前活文件求内容身份；`complexity_hints`、`spec_verify_days`、`spec_output_codepoints`、`inspection_every_tasks`、`spec_reclaim_tasks` 保留活配置读取并标注为提示/输出预算，不参与门禁或任务默认值。
- `_apply_abandon()` leftover 分支的 `granted` 改为实际授权路径集合 `fixed_changes`，不再引用未定义 `to_commit`。

### 31.2 修复前/后复现

- 修复前（`/tmp/repro_wf_effective_config.py`，输出 `/tmp/wf-repro-before.txt`）：首次 bootstrap 批准 `tdd_default=true`；第二个 bootstrap `task-start` 后直接把 `.wf/project-config.json` 改成 `false`、不执行 `baseline-apply`；普通 `task-new` 返回 `WF_OK`，`task-approve` 返回 `tdd=false`/`tdd_source=project-default`，`task-start` 返回 `WF_OK`——证明未批准配置影响了普通任务。
- 修复后（`/tmp/repro_wf_effective_config_rule.py`，输出 `/tmp/wf-repro-after.txt`）：同一路径下 `task-new` 返回 `WF_CAPABILITY_UNAVAILABLE`，`changed_after_approval=[".wf/project-config.json"]`，出口指向 `baseline-apply` 或恢复原字节；恢复旧字节后普通任务创建/批准返回 `WF_OK` 且 `tdd=true`；对新配置执行 `baseline-apply` 并获批准后普通任务使用 `tdd=false`。`REPRO_RULE_PASS`。

### 31.3 测试覆盖

新增 `scripts/tests/wf_runtime/test_effective_baseline_config.py`（13 例，全部在真实临时 Git 项目 + 部署后的 `.wf/bin/wf.py` 上运行；J 为全部用例的夹具属性）覆盖：A 未批准 bootstrap 改配置或单独改 baseline 阻断 `task-new`；B 在途 bootstrap 未改活文件时普通任务可用；C 新 `baseline-apply` 批准后新配置生效；D 恢复旧字节后旧批准恢复；E 创建后批准前配置变化时 `task-approve`（正式与草稿）阻断；F `task-start` 复核；G `run advance` 生成普通子任务及 `gate --run` 使用同一判定；I baseline-apply 失败及 bootstrap 被放弃后草稿不生效、恢复旧字节可回退；K `_apply_abandon` leftover 分支结构化返回 `WF_WORKSPACE_UNRESOLVED`；L payload 无测试/验收资产；并覆盖 `task-rework`/`task-replace` 创建普通任务前的同一有效配置判定。H 的 dev/release 部署对照见 §31.4 验收结果。另更新 `R5G` 场景：提示类配置变更先经 bootstrap 任务 `baseline-apply` 批准后才创建普通任务，并断言未批准的提示配置仍先被阻断；原“规则到期/巡检只提示、不阻断归档”的断言保留。

### 31.4 验证结果（实际跑过，源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 公开入口验收（release 旧版对照） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy release --jobs 4` | **169/170**：仅 `R5G` 按预期失败（0.0.94 旧代码未阻断未批准的配置变更），不计为产品失败 |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2494 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **458 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 文档校验 | `validate-wf-docs.py` / `validate-wf-design.py` / `check-wf-analysis.py` / `check-doc-refs.py` / `wf-protocol-docs.py --check` | 全绿（设计输入摘要 4/4） |
| 技能校验 | `./scripts/validate-skills.sh` | OK（25 skills） |
| 发行 token parity | `python3 scripts/build-wf-release.py --verify-token-parity` | OK（token parity） |
| 发行树字节核对 | `python3 scripts/build-wf-release.py --verify` | 按预期红：源码领先未改写的 0.0.94 发行树（清单 + 5 个运行时文件 + 3 个文档资产共 9 处差异），未手改发行树 |

### 31.5 禁止项与边界

- 初始 HEAD `01aa53e0`、版本 `0.0.94`、初始工作区干净；结束时未提交、未推送、未升版本、未修改 `docs/workflows/wf-release/`、未新建 Trellis 任务。
- payload 清单与目录检查（`test_payload_has_no_test_assets` + `dev-manifest.json`）无 `scripts/tests`、验收矩阵或测试执行器资产。
- `.trellis/spec` 漂移已同步：`.trellis/spec/docs/wf-delivery-discipline.md:26` 的旧口径（“在途 initialize/bootstrap 阻断其他任务”）已按 2026-12-22 设计稿/当前实现修正为“并行自举单任务前置 + 普通任务按有效配置快照判定；活文件未变时旧批准继续有效，偏离批准摘要时阻断”。
- 追加审查意见处置：确认并修正机制稿消费者列表、`task-rework`/`task-replace` 回归断言与守卫注释；提示键仍属整份配置批准快照（已在机制稿澄清）、在途任务按活文件偏离阻断（与 2026-12-22 规则一致）、同文件并行/锁范围/复杂审查/`observation_allowed`/旧兼容等属于现有产品规则或人裁项，本轮未擅自变更，保留待裁。
- 追加审查意见（delete 授权/实例定义校验）：按 2026-12-13 Q1 保留 `authorize record choice=delete` 的审计留痕能力，但同步设计稿、机制稿、CLI help 与草稿理由，明确其当前无运行期门禁消费；`definition validate` 维持“文件存在即可继续、`run advance` 按有效配置快照阻断”的既有 W09/设计口径，并在 instance-flow 明确该行为；同文件并行/锁/复杂审查/观察授权/旧兼容等仍为产品规则或人裁项，未改。

## 32. 旧兼容清除与对象级锁（a.4/a.7，2026-12-23，基线 0.0.94 / HEAD `01aa53e0` / tag `wf-v0.0.94`）

**范围**：按追加审查意见 a.7 清除运行时旧兼容逻辑，按 a.4 将普通对象记录锁收敛为对象级保护并保留维护互斥；同步设计稿、机制稿、实现方案、流程/skill 文档、spec 与作者侧测试/验收场景。不升版本、不修改 `docs/workflows/wf-release/`、不提交/推送、不新建 Trellis 任务。

### 32.1 旧兼容清除（a.7）

| 项 | 判断 | 修正 |
|---|---|---|
| 配置旧键特判（`LEGACY_IGNORED_KEYS`：`project_id`/`debug_repeat_threshold`） | 真兼容读取：静默忽略而不输出未知键诊断，且 `check.CONFIG_ANCHOR_NON_JUDGMENT` 为退役 `debug_repeat_threshold` 保留免进锚点豁免 | 删除 `LEGACY_IGNORED_KEYS` 与 `debug_repeat_threshold` 的非判定键豁免；两键按普通未知键输出 warning、不消费并参与配置锚点（配置未知键仍不阻断其他键）。测试改为断言 warning 与锚点变化；设计稿/机制稿/实现方案/流程文案同步 |
| Review 旧处置形状（只写 `finding_id`、无 `round`/`slot`） | 真兼容读取：`disposition_keys` 对裸 id 做唯一命中回退/多候选歧义；`dispositions_problems` 对缺 `finding_id` 直接跳过 | 处置必须显式 `{round, slot, finding_id}`；缺任一身份字段不关闭并按结构问题拒绝（写侧）；`broken_reference_problems` 同一精确口径，不再按裸 id 豁免；旧历史条目在只读投影中不再参与关闭、也不列入多候选歧义。相关单测/验收夹具同步 |
| Review `legacy` 范围字段 | 真兼容事实：`review_scope_facts` 输出 `legacy` 并读取旧 `scope.legacy` | 删除 `legacy` 事实与旧字段读取；保留当前 `scope_recompute_failed` 缺口报告。设计/机制/实现及测试同步 |
| Review 发起请求退役字段（`reviewers`/`slots`/`implementation_clis`/`attempts`）与 launch `slots: []` | 真兼容接受：旧请求字段被静默忽略，旧空 `slots` 字段继续写入 | `review-launch --launch-request` 出现上述退役字段即 `WF_REVIEW_INVALID` 拒绝；launch 记录不再写 `slots`；CLI help、机制稿与测试同步（当前仅保留按报告文件名识别审查者身份） |
| 短 Git 提交号前缀兼容 | 真兼容读取：`projection._adjudicated` 与 `tasks._commit_identity_matches` 把短号按唯一前缀匹配 | 归属与外部提交证据只认完整提交号精确相等，短号不构成身份；删除前缀回退及 `known` 扫描参数。测试更新为断言短号不命中 |
| 实例产物旧 `digest` 回退 | 真兼容读取：`step_artifact` 缺 `git_blob` 时按 `digest`/仓库形态摘要回退核对 | `step_artifact` 必须登记 `digest` 与 `git_blob`；缺 `git_blob` 按记录不完整/不可证明处理（`_content_identity_problems`、`_content_in_head`、`_artifact_digest_changes`、结案记录组核对同口径），不按 digest 回退；定义快照/用户定义源仍按 `definition.digest` 的仓库内容身份核对。新增 `test_step_artifact_requires_git_blob.py` |
| `run finish` 兼容 `commit_entry` | 真兼容输出：`--draft` 同时给 `commit_entry`（逐路径 `choice=commit` 条目）与 `decision_draft` | 删除 `commit_entry` 输出与相关下一出口文案；`--draft` 只给 `decision_draft`（结案主决定），`choice=commit` 保留为显式可选的范围限制条目（非草稿输出）。CLI help/机制稿/测试/V04 同步；H05 的部分授权/显式范围反例改用显式 commit 决定，旧发行对照的测试辅助保留其旧草稿形状回退 |
| 旧文档/测试兼容陈述 | 设计稿/机制稿/实现方案/流程/skill/spec 仍描述旧键忽略、旧字段接受、旧 digest 回退、`commit_entry` 或短号前缀 | 同批更新为当前行为；`step.verifications` 旧落点说明改为不读取；设计稿索引及其输入摘要、机制稿 §0.1 摘要同步 |

### 32.2 对象级锁与维护互斥（a.4）

- **锁分层**：`lock.acquire` 新增 `scopes` 参数。项目级 `.wf-lock` 保留固定标记/只创建不删除语义；维护与跨对象生命周期入口取**排他** `.wf-lock`，普通对象写命令持共享 `.wf-lock` 并按字典序取得对象级锁。不同对象可在同一项目并行，同一对象串行，维护/全局操作等待并阻断对象操作。对象锁文件位于运行态 `.wf/.runtime/locks/<sha256(scope)[:32]>.lock`（随 `.wf/.runtime/` gitignore；只创建不随正常维护删除，purge 在排他维护锁内随 `.wf/` 删除）；打开使用 `O_NOFOLLOW`、核普通文件/根内目录，空/前缀项目锁在排他持有下修复后再降为共享。
- **调用点收敛**：任务级命令（approve/start/replan/pause/resume/curate/check/knowledge/retrospect/abandon/archive/baseline-apply/spec-update/reassess/draft/stop、单验证等）取 `task:<id>`；`task-attribute` 取 `task:<id>` 与 `attribution`；`dep` 取两端的 `task:<id>`；`task-replace`/`task-rework` 取 `task:<id>` 与所属 `run:<id>`；`review-launch/import/accept-unknown/decide` 与 `verify resolve`/`authorize record`/`judgments add` 取 `task:<id>`；`task-new` 取 `task-create`（保留自举单任务/幂等扫描的跨创建串行，不占项目排他锁）；`run create` 取 `run-create:<key>`。`run advance`/`run finish`/`run terminate` 等跨对象/全局生命周期入口继续使用项目排他锁，确保与对象操作互斥。
- **锁外提交**：`lock.outside` 与 `LockHandle.adopt` 保持原句柄语义，按原 scope 集合释放并回锁；记录提交后由调用方重读对象/revision 校验后继续。`lock.py` 的对象锁与维护锁行为由 `test_lock.py` 新增 5 例（不同 scope 并行、同 scope 串行、项目排他阻断对象、对象持锁阻断排他、`outside` 回锁同 scope）覆盖；现有 abandon/check/run-persist 锁窗口测试和 170 场景公开验收继续覆盖锁外提交与回锁。
- **保留边界**：`run advance`/`run finish`/`run terminate` 仍按多对象生命周期使用项目排他锁；这是跨对象协调，不是普通任务间排队。对象锁不改变 `.wf-lock` 的安装/保留/repair 语义与现有卸载兼容边界。

### 32.3 验证结果（实际跑过，源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2500 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | 459 tests，OK |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | 58 tests，OK |
| 设计校验单测 | `python3 -B -m unittest scripts.tests.test_validate_wf_design` | 26 tests，OK |
| 文档校验 | `validate-wf-docs.py` / `validate-wf-design.py` / `check-wf-analysis.py` / `check-doc-refs.py` / `wf-protocol-docs.py --check` | 全绿（设计输入摘要 4/4；引用 571、二值 112/112、三档 13/13；索引消费点缺项 0） |
| 技能校验 | `./scripts/validate-skills.sh` | OK（25 skills） |
| 发行 token parity | `python3 scripts/build-wf-release.py --verify-token-parity` | OK（token parity） |
| 发行树字节核对 | `python3 scripts/build-wf-release.py --verify` | 按预期红：源码领先未改写的 0.0.94 发行树 |

### 32.4 禁止项与边界

- 初始 HEAD `01aa53e0`、版本 `0.0.94`、当前工作区已有的上一轮未提交改动全部保留；本轮未提交、未推送、未升版本、未修改 `docs/workflows/wf-release/`、未新建 Trellis 任务。
- 运行期变更限定在 `docs/workflows/wf/payload/`；作者侧测试与必要文档同批同步；未改动发行树资产。
- 设计稿输入摘要已按最终 `wf-framework-design.md`/`wf-framework-design.index.md` 字节更新；`validate-wf-design.py` 显示输入摘要 4/4。

## 33. 审查复核后的并发覆盖修正与残留旧兼容清理（2026-12-23，基线同上）

**范围**：针对复核指出的对象级锁多对象写入覆盖缺口与残留旧兼容分支做二次收敛；不新增产品规则、不升版本、不改发行树。

### 33.1 对象级锁覆盖补齐

- **普通任务创建不再全局串行**：`task-new` 的普通任务按 `create:<请求键>` 取锁；只有 initialize/bootstrap 额外取 `task-init`，保证自举单任务前置，同时让不同普通任务的创建可以并行。`run create` 仍按 `run-create:<key>` 取锁。
- **共享 spec 面**：`spec` 协调 scope 串行所有 spec 文件/结构文件及策展引用写入（`spec-update`、`task-approve`、`task-start`、`task-check`、`task-curate`、`baseline-apply`）。`spec-update` 先持 `spec`，再扫描并锁定当前任务与本次会被间接改写的全部任务（pending 计划步骤、rename 的策展引用任务、delete/disable 的 `reference_dispositions`），最后才规划/应用；共享结构文件的并发更新由 `spec` 串行，跨任务记录不再被无锁写回覆盖。
- **依赖图面**：`deps` 协调 scope 串行依赖图写入（`dep`、`task-rework`、`task-replace`）。`task-replace` 先持 `deps` 固定下游集合，再按排序锁定源任务、所属 run 与当前全部下游任务，消除下游 `prerequisites` 被并发覆盖的缺口。
- **顺序约束**：协调 scope（`spec`/`deps`）始终先于 task/run 对象锁获取；动态发现的对象锁在协调锁内按排序获取，与所有既有 `lock.acquire(scopes=sorted(...))` 的单层排序保持一致，避免死锁。锁外提交的 `outside()` 仍按传入句柄的原 scope 集合回锁。
- 新增 `scripts/tests/wf_runtime/test_coordinated_object_locks.py`（3 例）：验证 replace 持有源/run/全部下游任务锁与 `deps`、spec-update 持有 `spec` 与关联任务且不阻塞无关任务、普通创建按请求键分锁而自举创建带 `task-init`。

### 33.2 旧兼容继续清除

- 删除 review 结果中恒 `None` 的旧 `degraded` 字段及旧 `review_degraded` 展示分支。
- 删除 review 材料发布时把普通目录迁移为 `.legacy-*` 的旧布局兼容；已有非受管目录路径改为 `WF_PATH_INVALID` 明确拒绝，不静默迁移。
- 删除 `scope._spec_update_paths` 对缺 `written_paths` 活动的 `changes` 反推回退；缺该字段不认领变更路径或共享结构文件。
- 删除 `preexisting_unchanged_paths` 对缺 `preexisting_digests` 旧快照的“按未变”回退；没有摘要不能证明未变，不再生成 `preexisting_suggested_entry`。
- 删除安装清单 `judgment` 缺键按 `kind` 推断的旧回退；清单资产必须显式声明布尔 `judgment`（运行时 `assets.py` 与独立 `install.py` 同步）。
- 删除 `.wf/.runtime/<name>` 草稿读写别名；`.wf/` 前缀一律按项目根解析，裸文件名草稿仍落 `.wf/.runtime/drafts/<task-id>/`。
- **保留的 fail-closed 边界（非兼容接受）**：缺当前 schema 必填字段（如 Check 锚点 `parts`、`run`/`task` 非当前 schema）、缺 `git_blob` 的 `step_artifact`、未知字段原样保留、旧记录在 inspect/repair 的不可用诊断。这些路径拒绝或只读报告，不把旧形状当作当前有效输入，也不创建旧格式投影。

### 33.3 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2503 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25 个；协议 38 码/13 配置键/11 转移） |
| 发行 token parity | `python3 scripts/build-wf-release.py --verify-token-parity` | OK |

## 34. 复核收尾：锁口径、输入载体与错误/文档一致性（2026-12-23，基线同上）

**范围**：处理复核指出的文档口径漂移与低风险残留，不改产品规则、不改版本与发行树。

- **锁口径校准**：设计稿 §1.1/§1.4 与机制稿 §4.1 明确区分三类保护——对象级锁保护单对象记录读改写；`spec`/`deps` 等协调 scope 保护共享文件、依赖图和多记录事务；项目级 `.wf-lock` 的排他锁用于维护资产替换及跨对象/全局生命周期操作（`run advance`/`pause`/`resume`/`finish`/`terminate` 会读写 run、当前/全部任务记录、游标与记录组，保持多记录事实的一致视图）。这修正了“对象锁只保护单对象记录”的过窄表述，也为项目级排他范围给出具体保护对象。
- **输入载体与退役入口**：实现方案 §2.2 改为当前语义——`--envelope`/stdin 只承载结构化 `inputs`（不承载身份、授权、对象选择，不缓存状态）；`enable`、`bind` 已删除；`.wf/.runtime/last-object`、`last-envelope.json`、`.wf/session-bindings/` 不是当前状态，不读不写不修复。
- **结构化错误**：`assets.py` 的清单资产结构错误（缺布尔 `judgment`、资产条目非对象）改为 `AssetError`，不再抛裸 `ValueError`。
- **维护标记说明**：四份维护入口同步说明：不保留旧格式兼容的原因是已存在标记无法区分“维护已完成/未完成”，可能导致资产与记录版本不一致；“重跑原维护命令”或“repair 预览、确认后备份清理”是明确恢复出口。
- **清理残留**：删除 `cli.py` 中过时的 `isolated` legacy 输出注释；删除 `check.py` 中无调用者的 `redact_secrets = redact_text` 旧名别名。
- **`task-init` 保留理由**：initialize/bootstrap 同一时间只允许一个在途自举任务，是既有产品规则（防止两份自举共同改写基线与配置），不是对象锁推导出的新限制；`task-init` 只是在该规则下保证创建检查的原子性。普通任务创建仍按请求键 `create:<key>` 独立串行，不受 `task-init` 阻塞。
- **residual**：继续保留非兼容的 fail-closed 校验（当前 schema 必填字段缺失、旧 schema 拒绝、缺 `git_blob` 的 `step_artifact`、未知字段原样保留），不把它们当作旧格式接受路径。

### 34.1 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2503 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | 460 tests，OK |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | 58 tests，OK |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4） |
| 发行 token parity | `python3 scripts/build-wf-release.py --verify-token-parity` | OK |

## 35. 复核第三轮：配置生效、卸载恢复与实例锁范围（2026-12-23，基线同上）

**范围**：修复两个已复现的日常路径问题，并收敛已证实的锁/复杂度摩擦；不改版本、不改发行树、不提交。

### 35.1 有效配置：首次完整批准 + 后续单文件批准

- `tasks.effective_baseline_config()` 改为两阶段：
  - 首次接入必须存在一条同时覆盖 `.wf/baseline.md` 与 `.wf/project-config.json` 的已批准 `baseline_apply`，保留初始两份文件的完整核验；
  - 之后每个文件取最近一次覆盖它的批准记录，分别与当前活文件摘要比较；单文件 `baseline-apply`（例如只改 `inspection_every_tasks`）可以生效，不再要求重新签另一份未变文件。
- 返回事实增加 `effective_source.sources` 与 `full_approval_source`，便于说明每个文件分别来自哪次批准；错误 facts 仍报告 `approved_files`/`approved_digests`/`changed_after_approval`。initialize/bootstrap 的 Check/Finish 同样改为“本任务有已批准 baseline-apply 且整体有效配置成立”，不再强制单任务同时覆盖两份文件。
- 新增 `test_single_file_config_approval_after_full_bootstrap_activates`；验收场景 R5S 的配置更新改为只提交 `.wf/project-config.json`，走日常单文件路径。
- 提示键（如 `inspection_every_tasks`）仍在有效配置摘要内，修改后仍需 `baseline-apply` 批准当前内容；本轮不改变该既有产品规则，只修复“批准后仍不生效”的实现缺陷。

### 35.2 卸载中断后的 repair

- 删除 `repair.py` 的 `_check_uninstall()` 旧保护：它源自旧版卸载会删除锁路径的实现，当前锁 inode 稳定保留；只要当前 `.wf-lock` 可取得排他 flock，repair 预览/应用即可处理已中断的卸载标记。
- 新增 `test_interrupted_uninstall_marker_can_be_repaired`：构造卸载中断标记与正常锁，确认预览指纹应用成功、标记清理、锁 inode 保留且原文备份。
- 维护入口说明同步为“已存在标记无法区分完成/未完成，按版本混杂风险阻断；重跑原维护命令或 repair 预览确认后清理”，不再以“wf 无正式用户”解释。

### 35.3 实例锁与复杂度路径提示

- `run pause`/`run resume` 从项目排他锁收窄为 `run:<id>` + 当前 cursor 任务 `task:<id>`（按排序取锁；cursor 变化时重试，极端连续变化退回项目排他兜底）。新增测试验证无关任务可并行、当前任务与 run 被互斥。
- `run advance`/`run finish`/`run terminate` 仍保留项目排他锁：它们读写 run、当前/全部任务记录、游标和记录组，属于多对象生命周期操作；文档明确其保护对象，不再只写“全局互斥”。
- `scope.acceptance_surface_condition()` 对触碰 `.wf/baseline.md`/`.wf/project-config.json` 只返回 `acceptance-surface` 提示，不再因路径命中直接提出复杂；实际验收/验证变化仍按既有提示与人确认处理。新增单测。
- `run finish/terminate` 的显式 `choice=commit` 父记录组范围限制保留：它仍是当前受支持的显式范围检查（用于报告 `uncovered`），不是静默旧格式兼容；若后续产品决定取消该通道，应同批重写 H05 等部分授权场景，不在本轮擅自删除。

### 35.4 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2507 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25；协议 38 码/13 配置键/11 转移；token parity OK） |

## 36. 复核第四轮：逐文件批准时点、配置预检与维护只读（2026-12-23，基线同上）

**范围**：修复交错批准、配置批准前未校验、repair 后缺后续出口、维护期误挡只读子命令；不改产品版本与发行树。

### 36.1 逐文件批准时点与配置校验

- `baseline_apply` 新写入逐文件 `approved_at`（以及 `last.approved_at`）；`effective_baseline_config()` 按该文件实际批准时点排序，不再用累计记录的本次操作 `at` 覆盖更早的旧文件摘要。缺逐文件时点只允许用 `last.files` + 该记录 `at` 识别单次操作；不能证明时点的累计旧文件不再冒充最新。首次完整批准仍要求同一记录覆盖两份文件且两文件均有批准时点。
- `baseline-apply` 预览/生成提案与正式应用共用 `_baseline_apply_content_problems()`：`config.validate_config_data()` 校验 `.wf/project-config.json` 结构/类型（warning 保留诊断，非法字段/结构在批准前逐项拒绝），并继续校验 spec 规则 frontmatter。
- 新增测试：
  - A 批 config → B 批新 config → A 只批 baseline，B 的新配置仍是有效最新；
  - 非法 `tdd_default` 在 `baseline-apply --preview` 即返回 `WF_RECORD_INVALID`，不再等普通任务才报。
- 同步设计稿 §3/§4.4 与机制稿 §8.1 的生效与预检口径。

### 36.2 repair 后恢复入口与维护期只读

- `repair --unset-python-executable` 的成功回执明确后续：配置摘要已变化，先用 bootstrap/已有任务执行 `baseline-apply --files .wf/project-config.json --preview` 并人批当前内容，再重试原命令；不会让用户只看到“重试原命令”再撞有效配置阻断。
- 维护标记存在时，`_maintenance_block()` 改用入口声明的只读子命令/只读分支判定（`authorize show`、`judgments show`、`definition validate`、`run locate`、`--draft`/`--preview` 等）放行；真正写入口仍 `WF_WRITER_BUSY`。新增断言覆盖只读与 `archive --decision` 写分支。
- 对应单测：`test_effective_baseline_config`、`test_repair_restore`、`test_record_eligibility_and_rule_validity`；完整 runtime 与 dev 验收重跑见下表。

### 36.3 保留判断

- `run advance/finish/terminate` 仍用项目排他锁：它们读写 run、当前/全部任务记录、游标与记录组，属于多对象生命周期事务；`run pause/resume` 已在上轮收窄为 run + 当前任务。
- 提示类键仍在有效配置摘要内，修改后仍需 `baseline-apply` 批准当前内容（既有设计/R5S 规则），本轮只修“单文件批准不生效/交错时旧摘要被复活”。
- `run finish/terminate` 的显式父记录组 `choice=commit` 范围限制仍保留为当前显式校验通道；是否收敛为单一结案入口属于产品简化决策，需要同步改 H05/W10 等场景，不在本轮擅删。

### 36.4 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2510 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25；协议 38 码/13 配置键/11 转移；token parity OK） |

## 37. 复核第五轮：修复后恢复链路、治理预检与公开暂停入口（2026-12-23，基线同上）

**范围**：修复已复现的三处入口/校验问题，并删除 `approved_at` 的残留旧形状回退；不改版本与发行树。

### 37.1 repair 后真正可执行的恢复链路

- `approved_at` 以当前逐文件时点为权威；仅对已发布当前 schema、在该字段引入前写入的记录，允许从 `last.files + at` 恢复**本次操作**可证明的批准时点（更早累计文件不伪造时点；写回时同样只恢复这些可证明项）。原因是 R319（0.0.87 项目升级后任务接续）依赖升级前的 baseline_apply 记录，若完全拒绝缺 `approved_at` 的已发布记录会让升级后的正常任务被有效配置前置阻断；窄恢复既保升级接续，也不复活交错批准中的旧摘要。
- repair 成功回执明确顺序：先由人提交本次 repair 的 `.wf/project-config.json` 与 `.wf/install/maintenance.jsonl` 回执（repair 不代提交；未提交时触碰该路径的开工会被待提交维护组阻断），再用 bootstrap 任务或已有任务执行 `baseline-apply --files .wf/project-config.json --preview` 并人批当前内容，之后重试原命令。
- 新增端到端回归：先批准并归档含 `python_executable` 的配置 → repair 移除该键 → 按回执提交配置与维护回执 → 建 bootstrap 任务、批准配置 → 新普通任务可创建并批准，证明恢复链路不是只检查提示文字。

### 37.2 基线治理块预检

- `scope.parse_governance_text()` 抽出文本解析；`baseline-apply` 预览与正式应用统一校验 `.wf/baseline.md` 的 `wf-governance:v1` 块（缺失、无效 JSON、非法/空 paths 条目在批准前返回 `WF_RECORD_INVALID`），与开工/创建前置共用同一解析器。
- 新增测试：破坏 baseline 治理块 JSON 后，`baseline-apply --preview` 即拒绝，不再等普通任务创建才报。

### 37.3 `run pause --decision` 公开入口接通

- `COMMAND_SUB_FLAGS["run"]["pause"]` 增加 `--decision`，使帮助已公布、处理器已实现的人签 `choice=keep`（把当前任务批准触碰面内 WIP 记入 `handoff.wip`）能从公开 CLI 到达；不删除该场景。
- 新增参数注册测试，并把验收 S20 的实例暂停改为带公开 `--decision` 的 keep 决定，走真实 CLI 验证。
- 同步 `instance-flow.md` 的 pause 说明。

### 37.4 保留判断

- 提示类配置键仍需经 `baseline-apply` 批准当前配置内容；本轮未改变这条既有设计/R5S 规则，只修复生效、交错、预检与恢复链路。
- `run advance/finish/terminate` 保持项目排他锁：`advance` 会同时生成子任务并改写 run/游标/映射，`finish/terminate` 读写多任务记录组；在未验证完整多对象锁覆盖前不贸然收窄，`run pause/resume` 已收窄为 run + 当前任务。
- 父记录组显式 `choice=commit` 范围限制仍保留为当前受支持的可选校验通道；收敛为单一结案入口属产品简化，需同批改 H05/W10 等场景。
- 升级前 `baseline_apply` 缺 `approved_at` 的窄恢复是已发布版本的升级承接，不是旧 schema 兼容；旧 schema 仍拒绝。

### 37.5 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2513 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25；协议 38 码/13 配置键/11 转移；token parity OK） |

## 38. 复核第六轮：草稿取值、暂停保留、补批收尾与锁范围（2026-12-23，基线同上）

**范围**：修复草稿展示值与正式批准分叉、暂停保留对象/清单失真、补批 Check 收尾摩擦；删去已发布旧形状的 `approved_at` 兼容并按当前要求调整 R319；收窄常规 `run advance` 锁；同步就绪视图有效配置判据。不改版本与发行树。

### 38.1 草稿 TDD 取值绑定

- `task-approve --draft` 的 approve 条目 `plan` 现在写入 `{complexity, tdd}`（TDD 不可解析或配置坏值时仍不预填）；`task-approve --from-draft` 原样沿用人看到的 TDD 值，项目默认之后再变不会把同一草稿批准成另一取值。来源按决定记录，手写决定未写 `plan.tdd` 时仍按项目/发行缺省并保留原提示。
- 新增回归：A 生成 TDD=false 草稿，B 批准 config TDD=true，A 原样提交草稿后任务仍 TDD=false。
- 同步机制稿 §2.3 与设计稿 §4.3 的草稿/来源口径，更新测试断言。

### 38.2 `run pause --decision` 对象绑定与保留清单

- `run pause --decision` 写入前校验 `_decision_bound_to_run`（subject 含本实例 id 或 `object_digest=run:<id>`）；指向其他实例/未绑定的 keep 决定以 `WF_RECORD_INVALID` 拒绝。
- `record_run_keep` 不再因已有 `handoff.wip` 一律早退：本次有实际范围内未提交路径时按本次实际清单刷新记录（包含新增路径），回执 `facts.wip` 返回结果；本次无新 WIP 时保留已有记录不覆盖成空。对象绑定与两次暂停清单在 S20 用真实未提交 `src/calc.py` + `tests/test_extra.py` 公开 CLI 验证。
- 同步设计稿 §4.4 与机制稿 handoff 表。

### 38.3 补批任务 Check 收尾与就绪一致

- `work_satisfied_fact` 对 initialize/bootstrap 任务识别 `baseline_apply` 当前批准结果：当记录中所有文件当前摘要都等于已批准摘要时返回 `mode=baseline-apply`，Check 仍逐条核验收/验证；repair 后补批任务无需伪造 reuse 文件即可 `task-check` 并归档（验证在恢复专项用例中跑通）。repair 回执同步说明补批任务可直接 `task-check`。
- `ready` 对普通任务复用 `effective_baseline_config()`：配置不生效时列入 `WF_CAPABILITY_UNAVAILABLE` 与 gate/start 一致，不再把会被拒绝的任务推荐为 `ready`；新增单测。
- 设计稿 repair 契约与锁说明同步。

### 38.4 旧形状回退删除与 R319 调整

- 按本轮要求删除 effective 读取与 baseline_apply 写回中用 `last.files + at` 补 `approved_at` 的回退（此前 §37 的窄回退作废）：当前消费者只认逐文件 `approved_at`，缺该字段的旧版本记录不再作为有效配置批准证据。
- R319 更新为：0.0.87 项目升级后旧批准先被有效配置前置拒绝（给出 baseline-apply），用当前版本 bootstrap 任务补批基线/配置后可重新 Check、正常归档；不再要求旧形状永久续用。
- `run advance` 锁收窄为 `run:<id>`，定义含 initialize/bootstrap 子任务时再取 `task-init`；新增锁范围单测。`run finish`/`run terminate` 仍项目排他以保多任务记录组一致视图；`run pause/resume` 已收窄。

### 38.5 保留判断

- 提示类配置键仍须经 `baseline-apply` 批准当前完整配置快照；本轮修复了 `ready` 与 gate/start 的口径一致，没有取消既有设计和 R5S 的整文件快照规则（该变更需要单独产品裁决并同步验收）。
- `run finish`/`run terminate` 的多任务记录组仍取项目排他锁；父记录组显式 `choice=commit` 仍保留为受支持的可选范围校验通道。
- `task-init`、required 步骤、复杂任务审查等产品规则未改。

### 38.6 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2516 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25；协议 38 码/13 配置键/11 转移；token parity OK） |

## 39. 复核第七轮：对象绑定、就绪指引、提示配置与完成态确认（2026-12-23，基线同上）

**范围**：修复 baseline-apply 批准对象错配、pause 决定字段矛盾、ready 推荐失败命令、提示键草稿阻断与终止重入争用项目锁；旧批准兼容已按 §38 去掉，不再保留。不改版本与发行树。

### 39.1 baseline-apply 批准绑定当前任务

- `--preview --out` 草稿预填的结构化 `task` 现在随 `--decision` 完整保留到 proposal approval；正式应用同时以 `decisions.decision_binds_task(approval, --task)` 核对对象与提案摘要，错任务批准返回 `WF_RECORD_INVALID` 且零写入。
- 新增回归：A 的 baseline 草稿用于 B 的 `--task`，被拒绝并回显 decision_task；不再把配置批准落到错误任务。
- 同步设计稿/机制稿 baseline-apply 批准引用口径。

### 39.2 `run pause --decision` 显式对象冲突

- `_decision_bound_to_run` 改为：`object_digest` 以 `run:` 开头时以该显式对象为准；指向另一实例即拒绝，不能被 subject 同时提到当前实例覆盖；无 `run:` 摘要时才按 subject 绑定。
- S20 增加“subject 当前、object_digest 另一实例”冲突决定，公开 CLI 返回 `WF_RECORD_INVALID`；保持既有对象绑定与 WIP 清单刷新验证。

### 39.3 ready 只给可执行事实与命令

- ready 对每个任务复用 `tasks.dependency_blockers()`，上游未正常归档/未持久化时列出 `WF_DEPENDENCY_UNMET`。
- ready 的实例候选复用 `runs.next_task_requires_effective_config()`：无当前任务、下一未完成任务为普通任务且有效配置不成立时列 `WF_CAPABILITY_UNAVAILABLE`；不再推荐会被 `run advance` 拒绝的新普通实例。
- `suggested_approval` 只在唯一阻断为 `WF_APPROVAL_MISSING` 时给出 `task-approve`；其余被阻断任务/实例的 next 改为列出已知 blockers 并指向只读 `status` 核事实，不再导向会失败的 `task-approve`/`task-start`。
- 新增单测：依赖阻断项、普通任务配置未生效时 next 不含 task-approve/task-start、实例下一普通步骤判定与 bootstrap 步骤豁免。

### 39.4 提示类配置草稿不再阻断无关普通任务

- `config.PROMPT_ONLY_KEYS` 统一列出仅提示/节奏/输出预算键（`spec_verify_days`、`spec_output_codepoints`、hints、`inspection_every_tasks`、`spec_reclaim_tasks`）；`baseline_apply` 记录保存 `config_guard_digest`，`effective_baseline_config` 在当前配置仅这些键漂移且 guard 摘要不变时仍判有效，并保留 `changed_after_approval` 与 `config_prompt_only` 事实。
- `tdd_default` 与未知/其余配置键仍按完整批准快照约束；`check.CONFIG_ANCHOR_NON_JUDGMENT` 由 `config.PROMPT_ONLY_KEYS + tdd_default` 统一派生。
- 新增单测与 R5S 验收：只改 `inspection_every_tasks` 不阻断独立普通任务创建；非法提示键仍逐项 warning；原有 baseline-apply 审批通道保留。
- 同步设计稿 §3/§4.3 与机制稿 §8.1 的提示键生效口径。

### 39.5 已完成实例的只读确认不再取项目排他锁

- `runs.terminal_complete_result()` 在 `run finish`/`run terminate` 取排他锁之前只读判断“终态 + 自身与子记录组完整”；已完整入库的实例重入直接返回完成结果，不再与无关对象争用项目锁；未闭合/需续做才进入原排他写路径。
- 新增只读预检单测；设计稿锁说明同步。

### 39.6 保留判断

- `run finish/terminate` 真正续做/写记录组仍取项目排他锁；`run advance`（上一轮已收窄）与 `run pause/resume` 的对象锁范围保持不变。
- 父记录组显式 `choice=commit` 仍是受支持的可选范围校验通道；`task-init`、required 步骤和复杂任务审查未改。

### 39.7 验证结果（最终源码冻结后）

| 检查 | 命令 | 结果 |
|---|---|---|
| 机制单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_runtime -t .` | **2521 tests，OK (skipped=43)** |
| 审查单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_review -t .` | **460 tests，OK** |
| 命令行单测 | `/softwares/python/bin/python3 -B -m unittest discover -s scripts/tests/wf_cli_tests -t .` | **58 tests，OK** |
| 公开入口验收（dev，最终） | `python3 -B scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **170/170 通过** |
| 文档/技能/协议校验 | 与前节相同 | 全绿（设计输入摘要 4/4；技能 25；协议 38 码/13 配置键/11 转移；token parity OK） |
