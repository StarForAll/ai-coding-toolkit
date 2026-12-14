# wf 作者侧验收矩阵（冻结对象 · 可由后续会话复用）

> 本文件是**作者侧**的验收范围与停止条件登记面：把「业务不变量 → 适用对象/前置 → 触发 → 预期业务结果 →
> 预期合法出口 → 对应自动化场景 → 正例/反例 → 证据等级 → 实测结果 → 未覆盖边界」放在一处。
> 它不新增测试框架，也不向目标项目运行时新增机制：场景一律在 `scripts/tests/wf_acceptance/`
> （真实临时项目 + 部署后的 `.wf/bin/wf.py`），另加既有机制回归（`scripts/tests/`）。
>
> 维护规则：新增/改动场景时同批更新本表「对应场景」；实测列只写**实际跑过**的结果；
> 未覆盖的行必须留在 §8，不得写成「预期应该如此」。

## 1. 冻结候选身份（2026-12-14 J01–J09 / 三条原则落地轮）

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
| 实例记录组的**发现面** | `runs.pending_record_runs`（一个 git 事实筛候选；在途实例不算"记录待处理"） | `cli.cmd_status`（`facts.pending_instances`）、`cli.cmd_ready`、`cli.pending_records_next` | E1：`H04`（三种未闭合情形 + 四个发现入口）、`H02`；E3：`pending_record_runs` 的不可核实分支 |
| 已归档对象的下一步（按业务关系分档） | `tasks._archive_next` / `tasks.terminal_next`（继任者 / 直接放弃 / 实例在途 / 实例已结束且记录未闭合） | `cmd_archive`、`_abandon_resume`、`_apply_abandon`、`cli.cmd_status`（完整与 `--short`）、`gates.evaluate_cli` | E1：`H06`（替换/直接放弃/返工/实例结束）、`H02`、`H01`；E3：`test_terminal_release` |
| 未完成副作用的续做放行（不是重新获得业务写入资格） | `tasks._resume_allowed` + `write_scope(resume=...)` / `bind_task_for_write(resume=...)` | `task-abandon`（`task.abandon`）、`archive`（`task.archive`）、`task-replace`（`task.replace`） | E1：`G01`、`G02`、`F04`、`F05`；E3：`test_abandon_lock_window` |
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
| M12 跨会话恢复 × 已归档但持久化未完成（**丢弃旧上下文**） | **`F05`** | E1 | 通过 | `status`/`--short`/`--deep`/`ready` 均发现 `pending_records`，只带任务 id 续做 |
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
| H04 终态实例记录未闭合 × 跨会话发现 | `H04` | E1 | 通过 | 未授权 / 提交失败 / 父记录提交失败三种情形都被 `status`/`--short`/`--deep`/`ready` 列出并给可执行续做；在途实例与已完整持久化实例都不被误列 |
| H05 用户定义源 × 记录组 | `H05` | E1 | 通过 | 草稿与实际提交同一组；定义源入库后干净克隆可 `definition validate` 并开新实例；创建后的独立修改与未授权修改都不被静默提交 |
| H06 替换关系 × 下一步 | `H06` | E1 | 通过 | 替换后四视图 + `run advance` 不推荐终止；直接放弃才指向终止；返工中指向 R；实例结束后指向继任者/下一对象 |

### 5.2 J01–J07 组合覆盖（2026-12-14）

| 组合 | 场景 | 证据等级 | 本轮实测 | 说明 |
|---|---|---|---|---|
| J01 记录组失败 × 用户改定义源 × 仅凭 id 重入 | `J01` | E1 | 通过 | 漂移源排除在有效组外、旧决定不能扩大覆盖、未跟踪/已跟踪两种起点、首次结案前漂移的合法排除、无漂移恢复 |
| J02 正常结案 × 定义源 HEAD/Index/工作树三份不同 × 无关暂存 | `J02` | E1 | 通过 | 索引条目与无关暂存原样保留；提交不含无差异定义源；未跟踪源仍入库；失败分支索引不变 |
| J03 终止 × 子任务记录未入库 × 干净克隆 × 六个入口 | `J03` | E1 | 通过 | 缺失=`missing`（不是 `in_flight`）、`complete=false`、四个发现入口、`inspect` 诊断；原目录补齐后再次克隆完整；真实在途对照 |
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

## 7. 实际运行命令与真实退出码（冻结候选）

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

## 11. 独立复验交接（2026-12-14，H01–H06 轮）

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
