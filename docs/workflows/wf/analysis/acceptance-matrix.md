# wf 作者侧验收矩阵（冻结对象 · 可由后续会话复用）

> 本文件是**作者侧**的验收范围与停止条件登记面：把「业务不变量 → 适用对象/前置 → 触发 → 预期业务结果 →
> 预期合法出口 → 对应自动化场景 → 正例/反例 → 证据等级 → 实测结果 → 未覆盖边界」放在一处。
> 它不新增测试框架，也不向目标项目运行时新增机制：场景一律在 `scripts/tests/wf_acceptance/`
> （真实临时项目 + 部署后的 `.wf/bin/wf.py`），另加既有机制回归（`scripts/tests/`）。
>
> 维护规则：新增/改动场景时同批更新本表「对应场景」；实测列只写**实际跑过**的结果；
> 未覆盖的行必须留在 §8，不得写成「预期应该如此」。

## 1. 冻结候选身份（2026-12-13 F01–F05 轮）

| 项 | 值 |
|---|---|
| Git HEAD | `3df2aaeb`（`chore(wf): release 0.0.76`） |
| 候选形态 | **源码树 dev 部署**（`scripts/wf-dev-deploy.py` 投放 `docs/workflows/wf/payload`），未提交、未升版本 |
| 已发布发行树 | `docs/workflows/wf-release/` 仍是 **0.0.76**（未获授权升版，本轮**不改写**） |
| 本轮改动的运行时文件（sha256） | `check.py ba1bb245…3c7f`、`cli.py cc846355…471c`、`gates.py c3c095bc…2333`、`protocol.py 078d7f85…279b`、`runs.py eba36f74…0c9f`、`tasks.py e5790dc9…2b86`（完整值见 §7 的 `sha256sum` 命令） |
| 本轮改动的上位文档 | `wf-framework-design.md`（内容指纹口径一行）、`wf-framework-mechanism.md`（检查锚点段 + §0.1 设计稿基线摘要） |
| 本轮改动的验收材料 | `scripts/tests/wf_acceptance/scenarios.py`（+10 场景、扩展 5 个，含 `F02B`）、`scripts/tests/wf_runtime/test_input_declaration_and_settlement.py`（+13 例，含 `PendingRecordDiscoveryTest`） |
| 本轮改动的验收记录 | `analysis/acceptance-matrix.md`（本文件）、`analysis/round-history.md`（本轮条目）、`acceptance-fixtures.md`（§3.1 场景表）、`scripts/tests/wf_acceptance/README.md`（场景表） |
| 改动文件总数 | **14**（6 运行时 + 2 上位文档 + 2 验收材料 + 4 验收记录）；`git status --short` 应与之逐项一致 |
| 与发行树的关系 | `scripts/build-wf-release.py --verify` 现在**按预期红**（`FAIL byte reproduction differs`，exit 1）：源码树领先 0.0.76。这是"未升版本"的必然结果，不是缺陷；`--deploy release` 因此等于"0.0.76 对照组"。 |
| 复验轮（2026-12-13，本表最终值） | 同一候选由新会话独立复验：dev 验收 **43/43**、单测 **2989**、5 项一致性校验全绿、release 对照组 **F01/F02/F02B/F03/F03B/F04/F05 全红**。本轮只补验收证据（`F02B` + 3 条机制单测），**运行期 6 个文件的 sha256 与上表一致、未再改动**。独立 agent dogfood 已执行（见 §8），未发现错误通过、错误阻断或恢复死路。 |

**证据等级**（§5 的 M 表与 §6 的 F 表逐项使用）：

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
| 验证输入声明的解析（形状/适用性/对象存在/顺序/产物/真实结果） | `check.resolve_input_ref`（`from: step`/`from: action` 见 `_resolve_step_ref`/`_resolve_action_ref`；`artifact_ref` 递归解析见 `from: input` 分支） | 批准期 `tasks._reject_unconsumable_input_refs`（经 `check.input_ref_problems(phase="plan")`）、Check 锚点 `check.verification_input_paths`、执行/开工就绪 `check.declared_input_problems`、单次运行 `check._run_argv` | E1：`F01`/`F02`/`F02B`/`F03`/`F03B`/`M01`/`M02`/`M03`/`M03B`；E3：`ArtifactSourceResolutionTest` |
| 任务终态可恢复判定（I08 四态 + 续做入口） | `tasks.settlement_facts`（含 `resume`，由 `_settlement_resume` 按原操作类型给出） | `runs.advance`、`cli.archive_pending_next`/`status`、`gates.evaluate_cli`（`--task`/`--run`）、`protocol.run_view`/`next_for_run`、`cli.cmd_ready` | E1：`M09`、`F04`、`F05`；E3：`SettlementFactsTest`、`NextForRunTest` |
| 待提交记录组的**发现面** | `tasks.pending_record_tasks`（只按一个 git 事实筛候选：`.wf/tasks/` 下仍有未提交路径的**已终态**任务目录） | `cli.cmd_status`（无显式对象时 `facts.pending_records`）、`cli.cmd_ready`、`cli.pending_records_next`（唯一措辞） | E1：`F05`；E3：`PendingRecordDiscoveryTest`（pending / unreadable / 在途不误报） |
| 实例位置投影与下一步 | `protocol.run_view` / `protocol.next_for_run` | `cli.cmd_status`（`status --run`、`_run_next_text`）、`gates.evaluate_cli`（`--run`） | E1：`M08`、`M09`、`F04`、`D01`；E3：`NextForRunTest` |
| 任务级下一步 | `protocol.next_for_task` | `status`/`task-resume`/`gate`/归档收尾（既有） | E1：全部场景（每步 `next` 即下一调用） |

## 3. 十二条业务不变量 → 场景 → 证据等级

实测环境（2026-12-13，冻结候选 = 源码树 dev 部署）：

- `python3 scripts/tests/wf_acceptance/run.py` → **43/43 通过，exit 0**
- `/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` → **2989 例 OK（skipped 43），exit 0**
- `--deploy release`（0.0.76 对照组）：`F01`/`F02`/`F02B`/`F03`/`F03B`/`F04`/`F05` 全部**红**（见 §6），`M13`/`M18` 绿（它们是覆盖缺口场景，不是缺陷复现）

| 不变量 | 真实消费点 | 触发 | 预期业务结果 | 合法出口 | 场景 | 证据等级 | 实测 |
|---|---|---|---|---|---|---|---|
| I01 明确选择的对象不被判成未选择 | `protocol.next_for_task`/`next_for_run` | `status`、`status --short`、`gate` 带显式对象 | `facts` 与对象一致，`next` 指向该对象位置入口 | 位置表入口 | C01、D01、M07 | E1 | 通过 |
| I02 同一事实下各视图结论一致 | `protocol.run_view`/`next_for_run` + `settlement_facts` | 进行中/归档待提交/实例内任务 | 同一结论（允许粒度不同），同一对象 `next` 不互相矛盾 | 同一恢复/推进动作 | C01、M08、M09、**F04** | E1 | 通过 |
| I03 入口接受的业务输入必须被实际消费 | `resolve_input_ref` 的 `problem` 分支 + `DRAFT_CONFLICTS` | `task-check`/`task-approve`/`run create` 各种输入组合 | 要么消费并保留，要么在生产阶段拒绝并给正确写法 | `WF_USAGE_INVALID`/`WF_PATH_INVALID`/`WF_RECORD_INVALID` + `exit`/`next` | M03、M03B、M04、S18、S19、**F02**、**F02B**、**F03** | E1 | 通过 |
| I04 已声明输入一致解析并进入检查有效性 | `verification_input_paths`/`verification_inputs_digest` | Check 通过后改输入；prepare 后改输入 | 旧 Check 失效、归档被拒；恢复原字节后重新成立 | `WF_CHECK_STALE`/恢复后 `archive` | M01、M02、M03B、**F01**、**F02B**、**F03**、**F03B** | E1 | 通过 |
| I05 一次性 Check 与两段式等效 | `check.cmd_task_check` 的 prepare/finalize 分支 | 一次 Check vs `--prepare`+`--finalize` | 相同业务事实下最终结论一致 | 同一收工/重检出口 | S19、A01、M04 | E1 | 通过 |
| I06 满足复用条件不重复审查 | `gates.review_binding` | 重跑 Check / 采纳后重跑 | 不要求重新 `review-launch` | `wf-finish`/`archive` | A01、M04、**M18** | E1 | 通过 |
| I07 采纳不因组合/重跑/换会话丢失 | `gates.adopted_finding_ids` + Check 采纳落盘 | 采纳 + 一次性/两段式、重跑 Check | 采纳记录落盘、C4 成立 | 收工 | A01、M04、**A01 的 M05 扩展** | E1 | 通过 |
| I08 终态/待提交/不可核实必须区分 | `settlement_facts`（四态 + `resume`） | `status`/`gate`/`ready`/`advance` | 分别表达，不合并成 terminal 布尔；续做入口按原操作类型 | 续做 `archive` / 续做 `task-abandon` / `run terminate` | M09、S16、S13、**F04**、**F05** | E1 | 通过 |
| I09 中断/失败重试不丢成果、不重复提交 | `tasks._commit_paths` 精确路径幂等 + `archive_persisted` 下界 | 归档提交失败（业务段/记录段） | 恰好追加记录组提交，业务提交不重复 | `WF_PERSISTENCE_FAILED` + 阶段事实 | S16、M09、M11、S09、S17、**F04**、**F05** | E1 | 通过 |
| I10 实例推进复用子任务实际完成语义 | `runs.advance` 的 `settlement_facts` 分支 + `_archive_next(kept_run, terminal)` | 子任务已归档/Check 失效/记录待提交/异常归档 | 正常→satisfied 并推进；待提交→可恢复；异常→终止/替换（不要求 advance） | `run advance`/`archive`/`task-check`/`run terminate` | M08、M09、S15、S20、**F04** | E1 | 通过 |
| I11 推荐下一步存在入口且可执行 | 各入口 `next_`（`protocol.*`/`cli.*`） | 每步照 `next` 执行 | 入口可调用、产生预期推进 | — | 全部 43 场景（每步 next 即下一调用） | E1 | 通过 |
| I12 charter T4 / 人裁 / 验证 / 审查 / 提交与外发授权 / 工作保护 | `gates.evaluate_cli`、`scope`/`authorize`、`review_*` | 发起审查、归档提交、`stop`/`--keep`、并行改动 | 人裁与授权边界不被机器替代 | `WF_COMMIT_NOT_AUTHORIZED`/`WF_WIP_UNRESOLVED`/`WF_EXPORT_UNRESOLVED` 等 | S05、S18、S11、S13、S17、**S10 的 M14 扩展** | E1 | 通过 |

## 4. 输入引用责任表（§四.A；2026-12-13 实测口径）

| 引用 | 来源声明位 | 适用对象 | 解析来源对象 | 取真实产物 | 核适用性/顺序/就绪 | 进验证证据 | 输入变化的影响 | 合法略过/替代 | 不可核实 | 公开入口正/反例 |
|---|---|---|---|---|---|---|---|---|---|---|
| `from: project` | 验证 `input_refs` | 普通任务 + 实例任务 | `paths.normalize` | 项目相对文件 | `resolve_input_ref` | `verification_input_paths` → `verification_inputs_digest` | C1 失效、归档 `WF_CHECK_STALE` | 不适用 | 绝对路径/逃逸 → `WF_PATH_INVALID` | 正 `M01`；反 `M03` |
| `from: secret_ref` | 验证 `input_refs` | 普通 + 实例 | 只存引用（provider/name） | **不读取** | `resolve_input_ref` | 不进摘要（秘密边界） | 无（不冒充输入身份） | 不适用 | 缺通道由宿主报告 | 反 `M03`（普通任务用 `from=input/step/action` 被拒）；值通道属宿主能力，见 §8 |
| `from: input`（type=path） | 验证 `input_refs` | 实例任务 | `run.inputs` | 项目相对文件 | 定义声明类型 + 非空 | 同上 | 同上 | 不适用 | 名字未声明 → `WF_USAGE_INVALID`；值为空 → `WF_RECORD_INVALID` | 正 `M03B` |
| `from: input`（type=artifact_ref） | 验证 `input_refs` | 实例任务 | 值的引用对象（`project`/`step`）递归解析 | 嵌套引用解析出的真实文件 | 同一条 `resolve_input_ref`（`phase` 决定是否核动作结果） | 同上 | 同上 | 嵌套 `step` 支持替代 | 值不是引用对象 → `WF_RECORD_INVALID` | 正 `F03`（→project）、`F03B`（→step）；反 `F03`（字符串值在创建入口被拒） |
| `from: input`（type=text） | 步骤/动作 `inputs` | 实例任务 | `run.inputs` 文本值 | 无（非文件） | `runs.input_value_problems` 核形状（字符串） | 不进摘要（不是文件输入） | 无（由 AI 阅读） | 不适用 | 未声明 → `WF_USAGE_INVALID`；写成对象 → 创建入口拒绝并点名 "text input must be a string" | 正 `F03`（完整实例链上被接受、不阻断）；反 `F03`（对象形状被拒） |
| `from: step` | 步骤 `inputs` / 验证 `input_refs` | 实例任务 | 定义快照 + `run.step_results` | 前序步骤产物（`delivery` 字面路径 / `step_artifact` 实例落点） | 步骤存在、**严格早于**消费方、声明了该产物；结果 `satisfied`，或 `skipped` + 为该消费方声明的 `replacement`/`unused`（两者都放行） | `verification_inputs_digest`（验证引用时）；步骤输入另由 `_require_upstream_outputs` 在建任务时核 | C1 失效、归档被拒（与 `from: project` 同效） | `skipped` + `skip.downstream` 的 `replacement`/`unused` | 不存在/自引用/后续步骤/未声明产物 → `WF_USAGE_INVALID`；无 satisfied 结果且无已确认映射 → `WF_DEPENDENCY_UNMET` | 正 `F01`（与 `from: project` 等价对照）、`F02B`（`replacement` 与 `unused` 两条公开链）、`F03B`；`step→step_artifact` 由 `F02B` 覆盖；反 `F02`（s0 / 自引用 / 未声明产物）；机制回归 `test_skipped_upstream_uses_the_declared_replacement` |
| `from: action` | 动作 `inputs` / 验证 `input_refs` | 实例任务 | 任务契约 `execution.actions` + 定义产物声明 | 本任务前序动作产物 | 动作存在、声明了该产物；`done`（或 `waived` + 已确认替代）；规划期只核声明面 | `verification_inputs_digest`（验证引用时） | C1 失效、归档被拒 | `waived` + `skip.downstream` | 不存在/未声明产物 → `WF_USAGE_INVALID`；`pending`/无替代 → `WF_DEPENDENCY_UNMET` | 正 `F02`（动作产物被消费 + 内容变化让 C1 失效）、`F02B`（动作级 `waived` + 动作自己的 `skip.downstream.replacement`）；反 `F02`（`action: missing`）；机制回归 `test_unknown_action_and_pending_result` |

**等效性**：同一份真实文件用不同合法引用描述时，失效结果必须一致（`F01` 用 `from=step` 与
`from=project` 同一 `tests/test_calc.py` 对照；`F03` 用 `input→path` 与 `input→artifact_ref→project`
对照；`F02` 用 `from=action` 的产物文件变化对照）。不允许通过取消引用类型或要求重复声明 `project`
路径来规避。

## 5. 组合覆盖对照（§五 的 M01–M18 + §四.A/§七.6 两条）

| 组合 | 场景 | 证据等级 | 本轮实测 | 说明 |
|---|---|---|---|---|
| M01 普通任务 × 非空验证输入 × Check 后输入变化 | `M01` | E1 | 通过 | 相对路径输入失效与恢复闭环 |
| M02 非空输入 × prepare/finalize × 输入变化 | `M02` | E1 | 通过 | 定稿按当前输入重算锚点 |
| M03 非法/不适用引用 × 批准 × 实际消费 | `M03` | E1 | 通过 | 绝对路径与无实例上下文 `from` 在批准前被拒 |
| M04 复杂 × 审查 pass × 采纳 × 两段式 Check | `M04` | E1 | 通过 | `--prepare` 拒收采纳、定稿一批生效 |
| M05 审查 pass × 采纳后同内容复检 × **重新发现对象后继续归档** | `A01`（本轮扩展） | **E1** | 通过 | A01 采纳后 `status`（无绑定）重新发现该任务并归档；`pending_records` 为空 |
| M06 blocking × 修复 × 重查 × 新轮 × 关闭归档 | `S07` | E1 | 通过 | 既有 |
| M07 实例刚创建 × 无子任务 × 查询与接续 | `M07` | E1 | 通过 | 既有 |
| M08 实例子任务 × Check 失效 × 状态查询 | `M08` | E1 | 通过 | 两视图 `next` 同文 |
| M09 实例子任务 × 正常终态 × 记录提交失败 × 重试 | `M09` | E1 | 通过 | 三视图一致、advance 可恢复 |
| M10 实例子任务 × 异常终态 × 记录提交失败 × 恢复 × 实例按正确出口处置 | **`F04`** | **E1** | 通过 | 放弃 → 记录段失败 → 两轴四视图同指 `task-abandon` → 只带任务 id 续做 → `run advance` 给终止/替换、`run terminate --preview` 可达 |
| M11 普通任务 × 业务提交失败 × 记录提交失败 × 分阶段恢复 | `M11` | E1 | 通过 | 恰好两次提交 |
| M12 跨会话恢复 × 已归档但持久化未完成（**丢弃旧上下文**） | **`F05`** | **E1** | 通过 | `status`/`--short`/`--deep`/`ready` 均发现 `pending_records`，只带任务 id 续做 |
| M13 修改范围变化 × task-replan × 重新批准 × 再开工 × 归档 | **`M13`** | **E1** | 通过 | 真跑 `task-replan --draft` → 改 PRD（新增触碰路径与 v2 验收）→ 重新批准 → 重新开工 → Check → 归档并提交新路径 |
| M14 单点扩面 × 无关改动 × 提交授权（同一工作区） | `S10`（本轮扩展） | **E1** | 通过 | 同一工作区放无关未跟踪改动：扩面确认后提交交付路径，无关改动不被带上且仍在工作树 |
| M15 Check 完成后再改相关 spec/基线 × 重新检查 | `S14`（本轮扩展） | **E1** | 通过 | Check 后追加规则正文 → C1=false、归档 `WF_CHECK_STALE` → 重检 → 归档 |
| M16 保留 WIP 在暂停期间实际发生内容变化 | `S17`（本轮扩展） | **E1** | 通过 | 暂停期间改写保留草稿 → 恢复 → Check → 归档；新内容原样保留且未被提交 |
| M17 已有成果复用 × 无关工作区改动（同一工作区） | `S19`（本轮扩展） | **E1** | 通过 | 复用 `--reuse` + 同工作区无关未跟踪改动：复用成立、无关改动不被提交且仍在 |
| M18 审查已发起未判定 × 同内容复检 × 换操作上下文继续原轮 × 归档 | **`M18`** | **E1** | 通过 | launch→import→同内容 `task-check`（仍 `round=1`、无 `WF_REVIEW*` 阻断）→ 新进程只带 `--task` 判定原轮 → 归档 |
| **§四.A 合法略过 + 替代来源 + 实例产物**（步骤级/动作级/`step_artifact`） | **`F02B`** | **E1** | 通过 | 判点答复记 `skipped` 后：`replacement` 进入输入身份（改它旧 Check 失效、归档被拒、恢复后归档）；`unused` 不要求替代文件、不阻断 Check；动作级 `waived` + 动作自己的替代、前序 `step_artifact` 产物同样进入输入身份 |
| **§七.6 完整多步骤业务工作流**（非空输入 + 真实上游产物 + 复杂审查 + 验证失败修正 + 建议采纳 + 安全归档 + 实例结案） | **`M19`** | **E1** | 通过 | 同一实例两步：s1 补用例（v2 读 `.wf/spec/index.md` 的非空输入）→ 归档；s2 复杂任务（`--complexity complex` + design/implement）以 `from: step` 消费 s1 产物 → 首次实施让上游用例失败（`WF_CHECK_FAILED`）→ 修 → 绿 → 外审 pass + suggestion → `--post-pass-adoption` 补负数用例并重检 → 归档 → `run advance` → `run finish` 正常结案 |

## 6. F01–F05 专项：复现、根因、修复后结果

**修复前证据**（两处独立，都是真实临时业务项目 + 部署后的公开 CLI，未改内部记录）：
① 0.0.76 源码树 dev 部署（本轮修改前的实测输出，见下方各行「0.0.76 实测」）；
② 已发布 0.0.76 发行树 `--deploy release`：`F01`/`F02`/`F03`/`F03B`/`F04`/`F05` 全部
`[FAIL]`（exit 1），与①结论一致。

| 问题 | 复现链（公开入口） | 0.0.76 实测 | 根因（业务责任缺口） | 修复（权威实现 → 消费者） | 修复后实测 | 正对照 |
|---|---|---|---|---|---|---|
| **F01** 前序步骤产物不参与旧 Check 有效性 | 两步实例：s1 `delivery cases=tests/test_calc.py` 归档 → s2 验证 `input_refs [{from:step,s1,cases}]` → Check pass → 改该测试文件 → 真实 `python3 -m unittest` exit 1 → `status --task`/`--short`/`--run`/`archive --draft`/正式 `archive` | 真实 exit=1，但 `C1_check_valid=true`、`verification_inputs` 无变化记录、`archive` 返回 `WF_OK`/`terminal=normal`；同一文件改 `from:project` 才 `C1=false`+`WF_CHECK_STALE` | `resolve_input_ref` 把 `step`/`action` 整体判为"由步骤契约核"，既不解析真实产物也不进 `verification_inputs_digest`；`task_step_artifact_paths` 只覆盖**当前步骤自身**的 `step_artifact`，不含前序 `delivery`/`step_artifact` | `check._ref_source_context` + `_resolve_step_ref`：按定义快照与 `run.step_results` 解析真实产物并登记为 `local` 输入 → `verification_input_paths`/`verification_inputs_digest`/`declared_input_problems` 同一判据 | `C1=false`、`archive` 拒 `WF_CHECK_STALE`、`status --run` 指向重检；恢复原字节后 `C1=true` 并正常归档 | `F01` 同场景 `from=project` 分支；`F03B`（`artifact_ref→step`） |
| **F02** 不存在的步骤/动作引用仍能正常归档 | 单步实例（无动作）：验证 `input_refs` 分别用 `{from:step,step:s0}`、`{from:action,action:missing}`、自引用 `{from:step,step:s1}`、未声明产物 `output:report` → approve/start/check/archive | 四种都 `task-approve`→`task-start`→`task-check`→`archive` 全绿（`terminal=normal`） | 批准期 `input_ref_problems` 只核形状与实例上下文，不核声明对象存在性/顺序/产物；消费期也没有第二道核对 | `check._resolve_step_ref`/`_resolve_action_ref`（`phase="plan"` 只核声明面）← `tasks._reject_unconsumable_input_refs` 传入 `ctx`/`task` | 批准草稿即 `WF_USAGE_INVALID`，`problems` 逐条给 `reason`/`fix`（含"现有：s1"/"本步骤没有动作"），`next` 指向修正写法 | `F02` 的 `from: action` 正对照（合法动作产物可消费、内容变化让 C1 失效）；`F01`/`F03B` 的合法 `from: step`；`F02B` 的合法略过 + `replacement`/`unused`（含动作级 `waived`） |
| **F03** `artifact_ref` 合法声明进入无法满足的循环 | 定义 `spec_path: artifact_ref` → 创建输入 `{from:project,path:tests/test_calc.py}` → validate/create/approve/start 全绿 → `task-check` | `task-check` 返回 `WF_VERIFICATION_UNREADY`，`reason="instance input spec_path is declared as a path but has no value"`（值其实是引用对象）；把创建输入改成字符串，`run create` 又拒 | `resolve_input_ref` 的 `from: input` 分支把 `path` 与 `artifact_ref` 共用"值必须是字符串"的假设；创建入口（`runs.input_value_problems`）却要求引用对象 | `resolve_input_ref` 的 `from: input` 分支按声明类型分流：`artifact_ref` 的值作为引用对象递归解析（`project`/`step`），`path` 保持字符串语义 | `task-check` `WF_OK`/`finish`；改被引用文件 → `C1=false`；恢复 → 归档 `normal`；字符串值仍在创建入口被拒（`WF_SEMANTIC_DECISION` + `problems` 点名形状） | `F03` 的 `input→path` 对照；`F03B` 的 `artifact_ref→step` |
| **F04** 异常归档记录段失败，恢复导航错误 | 实例子任务 → 批准/开工/实施/Check → 人 `task-abandon --draft` + 逐项 `retain` → 注入"只让 `.wf/tasks/archive/**` 提交失败"的 pre-commit hook → 重入 | `task-abandon` 正确报 `WF_PERSISTENCE_FAILED stage=abandon.record`，但 `status --task`/`gate --task`/`status --run`/`gate --run` 全指 `archive`（照做 → `finish decision required`）；`run advance` 报"任务已异常归档…run terminate"；恢复提交后 `task-abandon` 成功但 next 要求 `run advance`，而 advance 立刻以 `terminal=abnormal` 拒绝 | ①`archive_pending_next` 只按 `pending_record=True` 统一给 `archive`；②`_archive_next(kept_run)` 不看终态；③`runs.advance` 的"待提交"分支要求 `not abnormal`，异常+待提交掉进"已异常归档"分支；④`run_view` 只投影 `pending_record` 布尔，没有续做入口；⑤`_apply_abandon` 的 retain 只认 `path` 键，而草稿骨架给的是 `object`（照骨架填写被 `WF_WORKSPACE_UNRESOLVED` 挡住） | `tasks._settlement_resume` → `settlement_facts.resume`（原操作类型）；`cli.archive_pending_next`/`gates.evaluate_cli`/`protocol.run_view`/`next_for_run`/`runs.advance` 全部读它；`_archive_next(kept_run, terminal)`；`cmd_archive` 对 `terminal=abnormal` 明确拒绝并指回 `task-abandon`；`task-abandon`/`archive` 的续做不需要决定文件（授权在记录里）；`_apply_abandon` 的 retain 接受 `object`（并回填 `path`） | 四视图同指 `task-abandon --task <id>`；`archive` 返回 `WF_BINDING_MISMATCH` 并点名原操作；只带任务 id 重入 `task-abandon` → `WF_OK`/`abnormal`，next 指向 `run terminate`/`task-replace`；`run advance` 停在 `WF_SEMANTIC_DECISION` 并给终止/替换出口；`run terminate --preview` 可达且如实列出该任务已 `archived`/`abnormal` | `F04` 全程（含 retain 按草稿形状） |
| **F05** 独立任务待提交时新会话无法发现恢复对象 | 普通任务 Check pass → 注入记录段失败 → `archive` 报 `WF_PERSISTENCE_FAILED stage=archive.record`（业务提交已落地）→ 丢弃任务 id 与旧上下文，只用项目根 | `status`/`status --short`/`status --deep`/`ready` 都不列出该任务（`active_tasks=[]`，`ready` 说"没有可直接接续的对象：用 task-new 建新对象"）；只有预先知道 id 才能恢复 | 发现面只列"活动任务"（`status != archived`），待提交记录组的任务已终态因此完全不可见；`inspect` 虽在治理问题里报出归档路径，但正常接续流程不指向它 | `tasks.pending_record_tasks`（一个 `git status` 事实筛候选 + 仅对候选算 `settlement_facts`，不扫历史提交）→ `cli.cmd_status`（无显式对象时 `facts.pending_records`）、`cli.cmd_ready`、`cli.pending_records_next`；`archive --task <id>` 在已终态时不需要决定文件 | 四个入口都给出 `pending_records`（`state=pending`、`terminal=normal`、`resume.command`）并把 `next` 指向续做；只带任务 id 的 `archive` → `persisted=true`/`resumed_commit=true`；之后 `pending_records=[]` 且 next 回到"选择对象"；期间 `task-new` 不被阻断 | `F05` 全程（含"不阻断不相关新任务"与恢复后清空） |

## 7. 实际运行命令与真实退出码（冻结候选）

```bash
# 1) 公开入口验收（真实临时项目 + dev 部署的公开 CLI）
python3 scripts/tests/wf_acceptance/run.py
# → 合计 43 个场景：43 通过 / 0 未通过    exit=0

# 2) 对照组：0.0.76 发行树（不得重建成新版本）
python3 scripts/tests/wf_acceptance/run.py --deploy release --only F01   # exit=1（[FAIL]）
#   F02 / F02B / F03 / F03B / F04 / F05 同法，均 exit=1（[FAIL]）

# 3) 机制/单元回归（不要与 1) 并发——共用模板缓存根）
/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests
# → Ran 2989 tests … OK (skipped=43)      exit=0

# 4) 文档/协议/资产一致性
python3 scripts/validate-wf-docs.py            # OK: wf docs consistent with CLI/help surface   exit=0
python3 scripts/wf-protocol-docs.py --check    # OK: 43 码 / 14 配置键 / 11 条转移                exit=0
python3 scripts/validate-wf-design.py          # OK：输入摘要 4/4；三率 100%                      exit=0
python3 scripts/check-wf-analysis.py           # OK：0 问题                                      exit=0
./scripts/validate-skills.sh                   # OK: validated 25 skill(s)                        exit=0

# 5) 发行树字节复现（**按预期红**：源码领先 0.0.76，未升版本）
/softwares/python/bin/python3 scripts/build-wf-release.py --verify
# → FAIL byte reproduction differs（wf-release.json + 6 个 lib 文件）                     exit=1

# 6) 候选身份
sha256sum docs/workflows/wf/payload/lib/wflib/{check,cli,gates,protocol,runs,tasks}.py
```

## 8. 明确未覆盖 / 已声明边界（不得当作已通过）

| 项 | 现状 | 出口 |
|---|---|---|
| 记录"不可核实"（git 下界不可达/归档目录缺失）的公开入口复现 | **E3**：`test_archive_persisted`；归档区记录损坏的公开入口由 `PendingRecordDiscoveryTest` 锁住（坏 JSON → `state=unreadable`、不给 `resume`），另用只读探针在真实临时项目确认 `status` 的 `next` 指向 `inspect` | 公开层构造"git 下界不可达"需改写历史，成本高于收益 |
| `secret_ref` 的宿主通道与值传递 | 机制只保存引用；值不进入 argv/日志/记录/摘要 | 宿主能力，不在本层 |
| `task-check` 全部参数组合的笛卡尔积 | 只锁「会丢输入/无意义」的组 | 按 `cli.DRAFT_CONFLICTS` 与 `cmd_task_check` 的互斥段补；不建全矩阵 |
| 后端/前端/多仓库等业务语义正确性 | wf 只保证证据与门禁口径 | 目标项目自身验证 |
| 生产/敏感数据处置、外发内容的实质检查 | 机制最大到"授权覆盖每个路径/材料"为止 | 宿主策略与人工 |
| Trellis 迁移/共存、维护写者（repair/upgrade/uninstall）、真实压缩接续 | 机制回归层 | `test_trellis_gate`、`test_repair_*`、`repro/`、`full/` |

### 8.1 独立 agent dogfood（2026-12-13，已执行）

一个只许用公开命令 + 部署后文档、禁止读作者仓库与 `.wf/lib` 的独立 agent，在 dev 部署的真实临时项目
（bootstrap 已完成、`add` 被改成减法）上走完两条链：轻量修复（`task-new`→批准→开工→修→Check→归档）
与复杂功能（`design.md`/`implement.md` + `--complexity complex` + 外发确认 + 一轮外审 pass + suggestion
+ `--post-pass-adoption` 重检 + 归档）。两条都 `terminal=normal`、`persisted=true`，业务测试 6 例全绿，
全程未读实现源码、未手工改内部记录；命令层约 22 次调用全部 `WF_OK`，没有错误阻断或恢复死路。

其报告按"先复现再改"处置，**四条非阻断观察**登记（本轮不改，均不构成错误通过/阻断/恢复死路）：

| 观察 | 事实 | 影响 |
|---|---|---|
| O1 外发确认有两个存放点 | `review-launch --export-ok --quote --source` 的记录在 launch 记录里；`authorize show` 只列 `authorize record` 的条目 | 人按 `quick-reference` 去 `authorize show` 核对"谁批了外发"会查不到；launch 记录本身是授权事实，门禁未因此错误放行/阻断（本次 dogfood 一轮审查正常判定） |
| O2 采纳后 `repair_scope.launches[].problems` 仍列 `anchor_stale`/`report_invalid` | `conclusion`/`conditions.C4` 已正确（binding=true），`deferred_suggestions=[]`；launch 投影是历史事实 | 只读原始 facts 的人可能以为要开新轮；按 `next` 走是对的（A01/M19 已锁） |
| O3 已归档任务回看 `status --task` 可能给 `check_valid=false/anchor_drift` | 归档后其他任务改了同一文件；`blocking=[]`、`next` 说对象已终态 | 字段名易被读成"当时没通过"；不影响归档结论 |
| O4 `wf-review` skill 对 axes 的措辞与骨架字段不同 | skill 说填 `pass`/`fail`+`basis`，骨架是 `{conclusion,basis,sources}`；skill 已声明骨架为权威 | 照 skill 字面写会 lint 失败；照骨架写全绿（dogfood 未受影响） |

## 9. 后续会话如何使用本矩阵（同一候选的复验方式）

1. **先核候选身份**：`git status --short` 应只有 §1 列出的 **14** 个文件（6 运行时 + 2 上位文档 +
   2 验收材料 + 4 验收记录）；`sha256sum` 的 6 个运行时摘要与 §1 一致。
   若已被提交/改动，本表结论只对 §1 的候选成立。
2. **跑验收**：`python3 scripts/tests/wf_acceptance/run.py`（43 场景，dev 部署）。**不要**与
   `unittest discover` 并发（共用模板缓存根，`test_template_cache` 会误红）。
3. **区分力复核**：`--deploy release --only F0x` 必须仍红（发行树是 0.0.76）；若它变绿，说明
   验收层失效或发行树已被重建，先查 §1 的候选身份。
4. **机制回归**：`unittest discover -s scripts/tests -t scripts/tests`（2989 例）。
5. **一致性**：§7 的 4) 五条校验。
6. **发现与 §2「判据单一来源」表冲突的消费者**：先按该表收敛，不在消费者里加兼容分支。
7. **零修改结束的判据**：没有新的真实失败证据时，直接确认本表结论（见 §10），不重复修改。

## 10. 结论（本轮，冻结候选）

**A：既有实际开发承诺已经满足。**

- 已实际执行并通过（E1）：全部 12 条不变量、M01–M18 全部 18 个组合、F01–F05 + `F02B` 的正反例
  （含等价性/差异性成对对照），以及 2989 例机制回归与 5 项文档/协议/资产一致性校验。
- objective §七.6 的"一条完整多步骤业务工作流"由 `M19` 覆盖（同一实例内同时具备非空验证输入、
  真实上游产物、复杂审查、验证失败修正、建议采纳、安全归档与正常结案）；§七.7 的"真实中断 +
  丢失旧操作上下文 + 提交失败 + 恢复"由 `F05` 覆盖。
- objective §七.9 的独立 agent dogfood 已在当前候选上执行（§8.1）：两条真实业务链全部归档、
  无错误阻断/恢复死路、未读实现源码。
- 输入引用责任表（§4）的合法引用都有实际证据：`project`/`input→path`/`input→artifact_ref→
  project|step`/`step→delivery`/`action→output`（含动作级 `waived` + 替代）/`text` 有公开入口
  正反例（E1）；`step→step_artifact` 由 `F02B` 覆盖（改它 C1=false、归档 `WF_CHECK_STALE`、
  恢复后 normal）；`secret_ref` 只保存引用、不读值（宿主通道属 §8 边界）。
  同一份真实文件用不同合法引用描述时失效结果一致（`F01` 的 `step`↔`project`、`F03` 的
  `path`↔`artifact_ref`）。
- 本轮**没有**已知的错误通过、错误阻断或恢复死路：F01–F05 的复现形态在修复后均不再成立，
  且每条都有正对照证明合法开发操作不被误阻断；`F02B` 证明合法略过 + 替代/不使用不会被误阻断。
- §8 剩余项都是**已声明边界/不在本层承诺**（记录不可核实的公开复现、`secret_ref` 值通道、
  参数笛卡尔积、业务语义、生产/敏感数据、Trellis/维护写者），不是已声明开发承诺的必要组合；
  §8.1 的四条观察是非阻断的可读性/审计面问题，不改变任何门禁结论。
