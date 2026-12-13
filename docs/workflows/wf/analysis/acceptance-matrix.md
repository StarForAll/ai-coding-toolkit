# wf 作者侧验收矩阵（冻结对象 · 可由后续会话复用）

> 本文件是**作者侧**的验收范围与停止条件登记面：把「业务不变量 → 适用对象/前置 → 触发 → 预期业务结果 →
> 预期合法出口 → 对应自动化场景 → 正例/反例 → 证据等级 → 实测结果 → 未覆盖边界」放在一处。
> 它不新增测试框架，也不向目标项目运行时新增机制：场景一律在 `scripts/tests/wf_acceptance/`
> （真实临时项目 + 部署后的 `.wf/bin/wf.py`），另加既有机制回归（`scripts/tests/`）。
>
> 维护规则：新增/改动场景时同批更新本表「对应场景」；实测列只写**实际跑过**的结果；
> 未覆盖的行必须留在 §8，不得写成「预期应该如此」。

## 1. 冻结候选身份（2026-12-13 G01–G06 / T01 轮）

| 项 | 值 |
|---|---|
| 基线 | Git HEAD `794ef7e5`（`chore(wf): release 0.0.77`）；本轮开始时工作区无未提交改动 |
| 候选形态 | **源码树 dev 部署**（`scripts/wf-dev-deploy.py` 投放 `docs/workflows/wf/payload`），未提交、未升版本 |
| 已发布发行树 | `docs/workflows/wf-release/` 仍是 **0.0.77**（未获授权升版，本轮**不改写**） |
| 本轮改动的运行时文件（sha256） | `check.py 6c5cf062…a179`、`cli.py 559bd35a…6cde`、`gates.py 0ed2b706…30bd`、`protocol.py 04c759e6…00ca`、`runs.py a32d7541…8d4b`、`tasks.py 2d89cdf1…2168`（完整值见 §7 的 `sha256sum` 命令） |
| 本轮改动的上位文档 | `wf-framework-design.md`（§4.2 人工验证输入身份、§5.9 终止子记录完成条件）；`wf-framework-mechanism.md`（§0.1 设计稿摘要、§3.5 manual 决定绑定、§5.3 持久化三态/索引恢复/父子完成条件、§6.3 替换适用性、§7.4 终止子记录） |
| 本轮改动的验收材料 | `scripts/tests/wf_acceptance/scenarios.py`（+6 场景、改写 `S17`）、`scripts/tests/wf_runtime/test_abandon_lock_window.py`、`scripts/tests/wf_runtime/test_input_declaration_and_settlement.py` |
| 本轮改动的验收记录 | `analysis/acceptance-matrix.md`（本文件）、`analysis/round-history.md`、`acceptance-fixtures.md`、`scripts/tests/wf_acceptance/README.md` |
| 改动文件总数 | **15**（6 运行时 + 2 上位文档 + 3 验收材料 + 4 验收记录） |
| 与发行树的关系 | `scripts/build-wf-release.py --verify` **按预期红**（`FAIL byte reproduction differs`，exit 1）：源码树领先 0.0.77。`--deploy release` 因此是 **0.0.77 对照组**，不是 0.0.76。 |
| 复验轮（2026-12-13，本表最终值） | 同一候选：dev 验收 **49/49**、单测 **2989**、5 项一致性校验全绿、release 对照组 `G01/G03/G04/G05/G06` 全红（exit 1）、`build-wf-release --verify` 按预期红。 |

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
| 归档记录的可达提交查证（证明已持久化 / 证明未提交 / 不可核实） | `tasks.archive_persisted`（先做 HEAD 记录匹配 + 工作树差异的直接证明，下界扫描只作补充；`verifiable=False` = 不可核实） | `settlement_facts`、`cmd_archive` 续做分支、`runs._run_persist_pending`/`finish`/`terminate`、`_commit_paths` 之后的核对 | E1：`G06`（浅克隆 + 完整历史副本）、`F05`、`M09`；E3：`ArchivePersistedTest`、`SettlementFactsTest` |
| 已归档任务的记录组续做（原操作的固定步骤） | `tasks.resume_archived_record_group`（放弃 → `_abandon_resume`；正常归档 → 记录组提交） | `cmd_archive`、`cmd_task_abandon`（经 `_abandon_resume`）、`runs._resume_child_records`（实例终止） | E1：`G01`、`G02`、`G04`、`F04`、`F05`、`M09` |
| 父实例的完成条件（含子任务记录后置） | `runs._archived_task_settlements` / `_resume_child_records` / `pending_task_records`；`protocol.run_view.pending_task_records` | `run terminate` 主路径与重入、`status --run`/`gate --run`、`ready` | E1：`G01`（失败/连续失败/存量状态/空实例/多任务/正对照）、`G02`、`G05` |
| 未完成副作用的续做放行（不是重新获得业务写入资格） | `tasks._resume_allowed` + `write_scope(resume=...)` / `bind_task_for_write(resume=...)` | `task-abandon`（`task.abandon`）、`archive`（`task.archive`）、`task-replace`（`task.replace`） | E1：`G01`、`G02`、`F04`、`F05`；E3：`test_abandon_lock_window` |
| 替换对象的适用性 | `tasks._replace_applicability`（预览与正式共用）+ `_replace_intent`（已登记意图续做） | `cmd_task_replace`（`--preview` 与正式）、`_archive_next`、`runs.advance` 出口、`protocol.next_for_run` | E1：`G02`、`G05`、`F04` |
| 提交失败后的索引恢复 | `tasks._index_entries` / `_index_snapshot` / `_restore_index`（按**实际索引条目**快照、写回/删除、回读核对） | `tasks._commit_paths`（提交失败与 `git add` 失败） | E1：`G04`（新增/已跟踪/删除/字面文件名/目录）；E3：`test_archive_commit_consistency` |
| 待提交记录组的**发现面** | `tasks.pending_record_tasks`（一个 git 事实筛候选；`state=pending|unverifiable|unreadable`） | `cli.cmd_status`（无显式对象时 `facts.pending_records`）、`cli.cmd_ready`、`cli.pending_records_next` | E1：`F05`、`G02`、`G06`；E3：`PendingRecordDiscoveryTest` |
| 实例位置投影与下一步 | `protocol.run_view` / `protocol.next_for_run` | `cli.cmd_status`（`status --run`、`_run_next_text`）、`gates.evaluate_cli`（`--run`） | E1：`M08`、`M09`、`F04`、`D01`、`G01`、`G02`、`G06`；E3：`NextForRunTest` |
| 任务级下一步 | `protocol.next_for_task` | `status`/`task-resume`/`gate`/归档收尾（既有） | E1：全部场景（每步 `next` 即下一调用） |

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

实测环境（2026-12-13，冻结候选 = 源码树 dev 部署）：

- `python3 scripts/tests/wf_acceptance/run.py` → **49/49 通过，exit 0**
- `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` → **2989 例 OK（skipped 43），exit 0**
- `--deploy release`（0.0.77 对照组）：`G01`/`G03`/`G04`/`G05`/`G06` 全部**红**（见 §6.1、§7）

| 不变量 | 真实消费点 | 触发 | 预期业务结果 | 合法出口 | 场景 | 证据等级 | 实测 |
|---|---|---|---|---|---|---|---|
| I01 明确选择的对象不被判成未选择 | `protocol.next_for_task`/`next_for_run` | `status`、`status --short`、`gate` 带显式对象 | `facts` 与对象一致，`next` 指向该对象位置入口 | 位置表入口 | C01、D01、M07 | E1 | 通过 |
| I02 同一事实下各视图结论一致 | `protocol.run_view`/`next_for_run` + `settlement_facts` | 进行中/归档待提交/不可核实/实例内任务 | 同一结论（允许粒度不同），同一对象 `next` 不互相矛盾 | 同一恢复/推进动作 | C01、M08、M09、**F04**、**G01**、**G02**、**G06** | E1 | 通过 |
| I03 入口接受的业务输入必须被实际消费 | `resolve_input_ref` 的 `problem` 分支 + `DRAFT_CONFLICTS` | `task-check`/`task-approve`/`run create` 各种输入组合 | 要么消费并保留，要么在生产阶段拒绝并给正确写法 | `WF_USAGE_INVALID`/`WF_PATH_INVALID`/`WF_RECORD_INVALID` + `exit`/`next` | M03、M03B、M04、S18、S19、**F02**、**F02B**、**F03** | E1 | 通过 |
| I04 已声明输入一致解析并进入检查有效性 | `verification_input_paths`/`verification_inputs_digest` | Check 通过后改输入；prepare 后改输入 | 旧 Check 失效、归档被拒；恢复原字节后重新成立 | `WF_CHECK_STALE`/恢复后 `archive` | M01、M02、M03B、**F01**、**F02B**、**F03**、**F03B** | E1 | 通过 |
| I05 一次性 Check 与两段式等效 | `check.cmd_task_check` 的 prepare/finalize 分支 | 一次 Check vs `--prepare`+`--finalize` | 相同业务事实下最终结论一致 | 同一收工/重检出口 | S19、A01、M04 | E1 | 通过 |
| I06 满足复用条件不重复审查 | `gates.review_binding` | 重跑 Check / 采纳后重跑 | 不要求重新 `review-launch` | `wf-finish`/`archive` | A01、M04、**M18** | E1 | 通过 |
| I07 采纳不因组合/重跑/换会话丢失 | `gates.adopted_finding_ids` + Check 采纳落盘 | 采纳 + 一次性/两段式、重跑 Check | 采纳记录落盘、C4 成立 | 收工 | A01、M04、**A01 的 M05 扩展** | E1 | 通过 |
| I08 终态/待提交/不可核实必须区分 | `settlement_facts`（三态 + `resume`） | `status`/`gate`/`ready`/`advance` | 分别表达，不合并成 terminal 布尔；续做入口按原操作类型；不可核实只给诊断入口 | 续做 `archive` / 续做 `task-abandon` / `run terminate` / `inspect` | M09、S16、S13、**F04**、**F05**、**G06** | E1 | 通过 |
| I09 中断/失败重试不丢成果、不重复提交 | `tasks._commit_paths` 精确路径幂等 + `archive_persisted` + `_restore_index` 回读 | 归档提交失败（业务段/记录段）、`git add` 失败、索引恢复 | 恰好追加记录组提交，业务提交不重复；索引回到操作前 | `WF_PERSISTENCE_FAILED` + 阶段事实 | S16、M09、M11、S09、S17、**F04**、**F05**、**G04** | E1 | 通过 |
| I10 实例推进复用子任务实际完成语义 | `runs.advance` 的 `settlement_facts` 分支 + `_archive_next(kept_run, terminal)` | 子任务已归档/Check 失效/记录待提交/异常归档 | 正常→satisfied 并推进；待提交→可恢复；异常→终止（不要求 advance） | `run advance`/`archive`/`task-check`/`run terminate` | M08、M09、S15、S20、**F04**、**G05** | E1 | 通过 |
| I11 推荐下一步存在入口且可执行 | 各入口 `next_`（`protocol.*`/`cli.*`） | 每步照 `next` 执行 | 入口可调用、产生预期推进；预览与正式同判据 | — | 全部 49 场景（每步 next 即下一调用） | E1 | 通过 |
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

## 7. 实际运行命令与真实退出码（冻结候选）

```bash
# 1) 公开入口验收（真实临时项目 + dev 部署的公开 CLI）
python3 scripts/tests/wf_acceptance/run.py
# → 合计 49 个场景：49 通过 / 0 未通过    exit=0

# 2) 对照组：0.0.77 发行树（不得重建成新版本）
python3 scripts/tests/wf_acceptance/run.py --deploy release --only G01,G03,G04,G05,G06
# → 合计 5 个场景：0 通过 / 5 未通过（exit=1）

# 3) 机制/单元回归（不要与 1) 并发——共用模板缓存根）
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 2989 tests … OK (skipped=43)      exit=0

# 4) 文档/协议/资产一致性
python3 scripts/validate-wf-docs.py            # OK: wf docs consistent with CLI/help surface   exit=0
python3 scripts/wf-protocol-docs.py --check    # OK: 43 码 / 14 配置键 / 11 条转移                exit=0
python3 scripts/validate-wf-design.py          # OK：输入摘要 4/4；三率 100%                      exit=0
python3 scripts/check-wf-analysis.py           # OK：0 问题                                      exit=0
./scripts/validate-skills.sh                   # OK: validated 25 skill(s)                        exit=0

# 5) 发行树字节复现（**按预期红**：源码领先 0.0.77，未升版本）
/softwares/python/bin/python3 scripts/build-wf-release.py --verify
# → FAIL byte reproduction differs（wf-release.json + 6 个 lib 文件）                     exit=1

# 6) 候选身份
sha256sum docs/workflows/wf/payload/lib/wflib/{check,cli,gates,protocol,runs,tasks}.py
```

## 8. 明确未覆盖 / 已声明边界（不得当作已通过）

| 项 | 现状 | 出口 |
|---|---|---|
| 记录"不可核实"的**公开构造**（记录目录缺失/损坏、历史被改写） | **E1** 只覆盖"浅克隆下界不可达但记录在 HEAD"（`G06`）；"记录既不在 HEAD、工作树也无差异"的形态只有 E3（`SettlementFactsTest`/`PendingRecordDiscoveryTest`）与只读探针 | 构造真实损坏需要改写历史/手工改内部记录（本层禁止）；由 `inspect` 诊断 + repair 面处置 |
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
**本轮（G 轮）未重新执行独立 agent dogfood**：本轮修复集中在失败/恢复路径，已用公开入口 + 独立 Git
事实逐条验证；dogfood 属下一轮候选冻结点可选项。

## 9. 后续会话如何使用本矩阵（同一候选的复验方式）

1. **先核候选身份**：`git status --short` 应只有 §1 列出的文件；`sha256sum` 的 6 个运行时摘要与 §1 一致。
   若已被提交/改动，本表结论只对 §1 的候选成立。
2. **跑验收**：`python3 scripts/tests/wf_acceptance/run.py`（49 场景，dev 部署）。**不要**与
   `unittest discover` 并发（共用模板缓存根，`test_template_cache` 会误红）。
3. **区分力复核**：`--deploy release --only G01,G03,G04,G05,G06` 必须仍红（发行树是 0.0.77）；
   若它变绿，说明验收层失效或发行树已被重建，先查 §1 的候选身份。
4. **机制回归**：`unittest discover -s scripts/tests -t scripts/tests`（2989 例）。
5. **一致性**：§7 的 4) 五条校验。
6. **发现与 §2「判据单一来源」表冲突的消费者**：先按该表收敛，不在消费者里加兼容分支。
7. **零修改结束的判据**：没有新的真实失败证据时，直接确认本表结论（见 §10），不重复修改。

## 10. 结论（本轮，冻结候选）

**A：当前既定实际开发承诺已经满足。**

- 已实际执行并通过（E1）：全部 12 条不变量、M01–M19 全部组合、F01–F05 + `F02B`、G01–G06 与
  T01 的正反例，以及 2989 例机制回归与 5 项文档/协议/资产一致性校验。
- 本轮三类责任缺口都有**修复前失败断言 + 修复后独立事实**：父操作完成条件覆盖子任务记录（G01/G02）、
  验证证据绑定声明输入（G03）、Git 后置条件按真实索引/历史事实判定（G04/G06）、已归档对象的出口
  与适用性一致（G05）。T01 判定为测试缺陷并已修正，产品授权语义未变。
- `G06` 把上一轮 §8 的"记录不可核实的公开复现"从 E3 提升到 E1（浅克隆形态）；"记录缺失/损坏"
  形态仍是 E3 + 只读探针，保留在 §8。
- 本轮**没有**已知的错误通过、错误阻断、错误完成或恢复死路：G01–G06 的复现形态在修复后均不再成立，
  且每条都有正对照证明合法开发操作不被误阻断。
- 剩余 §8 项都是**已声明边界/不在本层承诺**（记录损坏的公开构造、`secret_ref` 值通道、
  参数笛卡尔积、业务语义、生产/敏感数据、Trellis/维护写者），不是已声明开发承诺的必要组合。

## 11. 独立复验交接（2026-12-13，G01–G06 / T01 轮）

> 本节是下一个会话的**唯一交接入口**：候选身份、含未跟踪文件的改动清单、运行时与验收文件摘要、
> 部署方式、逐项复验命令/预期/自测退出码与未验证项。候选**尚未提交**；同一工作区（本仓库工作树）
> 原样保留，本会话未执行 `git commit`、`git checkout --`、`git reset --hard`、`git clean` 或 `stash`，
> 也没有删除任何候选文件。临时验收项目在系统临时根下，由 `run.py` 自清理（`--keep` 才保留），
> 不影响本仓库工作树。

### 11.1 候选身份与工作区

| 项 | 值 |
|---|---|
| Git HEAD | `794ef7e51c23c5715e7af74a9cd4c9d1bd8fea8a`（`chore(wf): release 0.0.77`） |
| 提交状态 | **未提交**：本轮 15 个文件全部是工作树改动（`git status --porcelain` 的 ` M` 行），HEAD 未移动 |
| 未跟踪文件 | **无**（`git status --porcelain` 无 `??` 行；运行时 `__pycache__` 等按仓库既有 ignore 处理，不属于候选） |
| 部署方式 | **源码树 dev 部署**：`scripts/wf-dev-deploy.py --target <临时项目> --confirm`；验收运行器默认 `--deploy dev` |
| 发行树 | `docs/workflows/wf-release/` 仍是 **0.0.77**，未改写；`build-wf-release.py --verify` 按预期红（源码领先） |
| 工作区保留 | 是：新会话直接在同一仓库工作树读取即可；不要先回退/清理工作区 |

### 11.2 改动清单（15 个文件，全部为 `M`；无未跟踪文件）

| # | 文件 | 角色 | sha256 |
|---|---|---|---|
| 1 | `docs/workflows/wf/payload/lib/wflib/check.py` | 运行时 | `6c5cf062a86670e278b7b9cdbc3311c61a730defff1792f0b6d5910f261fa179` |
| 2 | `docs/workflows/wf/payload/lib/wflib/cli.py` | 运行时 | `559bd35ab2fb7c692e383416a022fb30baaccba72465780eadbaf4995006cde7` |
| 3 | `docs/workflows/wf/payload/lib/wflib/gates.py` | 运行时 | `0ed2b70649927cec74af569b748f76c6c08d4fb1d6d1150d4ec25384855430bd` |
| 4 | `docs/workflows/wf/payload/lib/wflib/protocol.py` | 运行时 | `04c759e6bf1175c9bd653959a28c1402a54f1ce92ed958d3998bb1bdff2300ca` |
| 5 | `docs/workflows/wf/payload/lib/wflib/runs.py` | 运行时 | `a32d75415336e34edc7d184459a6a2239ba6f2d50332f445411b721f7c588d4b` |
| 6 | `docs/workflows/wf/payload/lib/wflib/tasks.py` | 运行时 | `2d89cdf1afc30f33877490adf8338772a33e207de400ce989dcf374d893f2168` |
| 7 | `scripts/tests/wf_acceptance/scenarios.py` | 验收资产（+G01–G06、改写 S17） | `9ef87ff275cbee0aad32962b72c3a35edf10d25d35929915f33033595998666a` |
| 8 | `scripts/tests/wf_runtime/test_abandon_lock_window.py` | 验收资产 | `6fc6f142023cd4b533c9a12a11820c080bea871676083bdead92eba679f8474e` |
| 9 | `scripts/tests/wf_runtime/test_input_declaration_and_settlement.py` | 验收资产 | `b5f1627e1c65fb132a4dd278046c44b9e0839070a4264d424c387c2a37bb6c55` |
| 10 | `docs/workflows/wf-framework-design.md` | 上位文档 | `d119a52253b52b62a65883182b43e83fee97a4f66c844499c3994ba2670dc1ea` |
| 11 | `docs/workflows/wf-framework-mechanism.md` | 上位文档 | `57bbd6eafbb890fcd2d78f83ec2870ee8016d389929322d5c6415282aa72e6c0` |
| 12 | `docs/workflows/wf/acceptance-fixtures.md` | 验收记录 | `4db7c053409d3ab172ade81fb7aac8cad31e2db93043e1563bb78744e02e4c3f` |
| 13 | `docs/workflows/wf/analysis/round-history.md` | 验收记录 | `72f691fe3d599a435a4cb1178a7b1cf7b693639bde90119c9e1ea71ac93c438b` |
| 14 | `scripts/tests/wf_acceptance/README.md` | 验收记录 | `09baedcc45dc4a932936bf034c98a6d36fbe96a491a889e3a55388651a012b63` |
| 15 | `docs/workflows/wf/analysis/acceptance-matrix.md`（本文件） | 验收记录 | **不写自身摘要**（写入即改变自身）；以 `git diff` 与其余 14 项摘要为准 |

复核命令：

```bash
git rev-parse HEAD
git status --porcelain=v1          # 应只有 15 个 " M" 行，无 "??"
sha256sum docs/workflows/wf/payload/lib/wflib/{check,cli,gates,protocol,runs,tasks}.py \
          scripts/tests/wf_acceptance/scenarios.py \
          scripts/tests/wf_runtime/test_abandon_lock_window.py \
          scripts/tests/wf_runtime/test_input_declaration_and_settlement.py
```

### 11.3 逐项复验：命令、预期、自测退出码

运行器：`python3 scripts/tests/wf_acceptance/run.py --only <场景>`（默认 `--deploy dev`，真实临时项目 +
部署后的公开 CLI）。以下退出码为**冻结候选上逐项单独运行**的实际值；全量运行同为 exit 0。

| 修复项 | 场景 ID / 命令 | 预期结果 | 自测退出码 | 关键独立证据 | 未验证项 |
|---|---|---|---|---|---|
| G01 父实例终止的子记录完成条件 | `run.py --only G01` | PASS（失败/连续失败/存量状态/空实例/多任务/正对照全部通过） | `0` | 父声称持久化时 `git cat-file -e HEAD:<record>/task.json`；`git diff --cached`/`git status --porcelain` 记录面为空；重入不新增 `git rev-list` 提交 | 子记录为“不可核实”的终止实例只有代码路径 + 单测（§8） |
| G02 替换切换游标后的旧记录恢复 | `run.py --only G02` | PASS | `0` | `HEAD:<旧任务记录>` 存在；`run locate` 的 `superseded_ids` 含 T；`active_tasks` 中 S 只出现一次；T 的 `task-start` 仍被拒 | 无（同族 `task-rework` 只做代码路径核查，未构造公开失败场景） |
| G03 manual 决定绑定声明输入 | `run.py --only G03` | PASS（A 复用 / B、C 拒绝 / D 无关变化 / E 新决定归档） | `0` | `stale_inputs.current_inputs` 的路径+摘要；`verification_inputs.missing`；归档后 `pending_records=[]` | `from: step/action` 的 manual 决定绑定只有同一解析函数的单测，未构造实例公开场景 |
| G04 提交失败的索引恢复 | `run.py --only G04` | PASS（新增/已跟踪/删除/字面文件名/记录目录） | `0` | 操作前后 `git diff --cached --name-only` 都只有 `other.txt`；`git status --porcelain` 的 `??`/` M`/` D` 与工作树字节 | 冲突索引条目（非 0 stage）不在本场景，按既有“git add 会先失败”的边界 |
| G05 已归档对象不被推荐替换 | `run.py --only G05` | PASS | `0` | 四视图与 `run advance` 出口不含替换；`task-replace --preview` 与正式同码；终止后 `HEAD:<run record>`/`<task record>` 存在、`pending_records=[]` | 无 |
| G06 历史不可核实与未提交区分 | `run.py --only G06` | PASS（浅克隆 + 完整历史副本） | `0` | `git rev-list --count HEAD`=1、`git cat-file -e HEAD~1` 失败、`HEAD:<record>/task.json` 成功；`archive --task` 返回 `WF_OK`/`persisted=true` | “记录缺失/损坏”形态的公开构造（§8） |
| T01 S17 保留 WIP 与明确接手 | `run.py --only S17` | PASS（keep 反例被拒 / 接手正例按完整区间核对） | `0` | `git rev-list` 完整区间逐提交 `--name-only`；`git show HEAD:<stray>` 等于暂停期间字节；`git status --porcelain -- <stray>` 为空 | 无 |
| 全量公开入口验收 | `run.py` | 49/49 通过 | `0` | 每步 `next` 即下一调用；逐项独立证据见 §6.1 | §8 已声明边界 |
| 0.0.77 对照组（区分力） | `run.py --deploy release --only G01,G03,G04,G05,G06` | 5 个场景全红 | `1` | 发行树运行时上分别复现修复前形态 | — |
| 机制/单元回归 | `unittest discover -s scripts/tests -t scripts/tests` | 2989 例 OK（skipped 43） | `0` | 含更新后的 `SettlementFactsTest`、`AbandonResumeLockWindowTest` | 需与验收串行（共用模板缓存根） |
| 文档/协议/设计/分析/资产 | §7 的 4) 五条命令 | 全部 OK | `0` | 设计稿输入摘要 4/4；分析 lint 0 问题 | 语义级一致性仍需人读 |
| 发行树字节复现 | `build-wf-release.py --verify` | 按预期红 | `1` | 源码领先 0.0.77、发行树未改写 | 版本 bump 由人发起 |

### 11.4 新会话的复验顺序（建议）

1. 按 §11.1/§11.2 核身份与摘要（尤其 `git status` 必须只有 15 个 ` M`、无 `??`）。
2. 串行跑 §11.3 的“全量公开入口验收”（不要与 `unittest` 并发）。
3. 跑 0.0.77 对照组确认区分力（应 5 红）。
4. 跑机制回归与 §7 的五条一致性校验。
5. 若没有新的真实失败证据，直接确认 §10 的 A 结论，允许零修改结束；发现新证据时按 §2 的“判据单一来源”
   追踪消费者，不在消费者里加兼容分支。

### 11.5 交接状态

**候选已交接，待独立复验。** 本会话未提交、未升版本、未发布；工作区原样保留。
