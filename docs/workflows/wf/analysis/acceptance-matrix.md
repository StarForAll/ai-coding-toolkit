# wf 作者侧验收矩阵（冻结对象 · 可由后续会话复用）

> 本文件是**作者侧**的验收范围与停止条件登记面：把「业务不变量 → 适用对象/前置 → 触发 → 预期业务结果 →
> 预期合法出口 → 对应自动化场景 → 正例/反例 → 实测结果 → 未覆盖边界」放在一处。
> 它不新增测试框架，也不向目标项目运行时新增机制：场景一律在 `scripts/tests/wf_acceptance/`
> （真实临时项目 + 部署后的 `.wf/bin/wf.py`），另加既有机制回归（`scripts/tests/`）。
>
> 维护规则：新增/改动场景时同批更新本表「对应场景」，实测列只写**实际跑过**的结果；
> 未覆盖的行必须留在 §4，不得写成「预期应该如此」。

## 1. 冻结范围与停止条件

- **冻结对象**：`docs/workflows/wf/payload`（源码树）、`docs/workflows/wf-release`（0.0.74 发行树，本轮不改）、
  `scripts/tests/wf_acceptance`（验收层）。版本号不自行推进。
- **不扩大范围的条件**：只按 §2 的十二条不变量与 §3 的 P01–P04 实际缺陷处置。出现下列证据才扩展修复范围：
  实际开发阻塞、错误通过、错误拒绝、数据风险、授权风险、恢复错误、显著重复操作。
- **不纳入本轮**：P3（文案/命名/代码组织/理论极端情况）、无实际触发证据的理论问题、历史人工裁决的撤回。
- **判据单一来源**（本轮收敛结果，后续会话先核这些函数，不要在消费者里重新推导）：
  | 业务决定 | 唯一实现 | 消费者 |
  |---|---|---|
  | 验证输入声明的解析（形状/适用性/路径语义） | `check.resolve_input_ref` | 批准期 `tasks._reject_unconsumable_input_refs`（经 `check.input_ref_problems`）、Check 锚点 `check.verification_input_paths`、执行/开工就绪 `check.declared_input_problems`、单次运行 `check._run_argv` |
  | 任务终态可恢复判定（I08 四态） | `tasks.settlement_facts` | `runs.advance`、`cli.archive_pending_next`/`status`、`gates.evaluate_cli`（`--task`/`--run`）、`cli.cmd_ready` |
  | 实例位置投影与下一步 | `protocol.run_view` / `protocol.next_for_run` | `cli.cmd_status`（`status --run`、`_run_next_text`）、`gates.evaluate_cli`（`--run`） |
  | 任务级下一步 | `protocol.next_for_task` | `status`/`task-resume`/`gate`/归档收尾（既有） |

## 2. 十二条业务不变量 → 场景 → 实测

实测环境（2026-12-13）：源码树 dev 部署 `python3 scripts/tests/wf_acceptance/run.py` → **33/33 通过**；
`/softwares/python/bin/python3 -m unittest discover -s scripts/tests -t scripts/tests` → **2976 例 OK（skipped 43）**
（含本轮新增的 `test_input_declaration_and_settlement` 11 例：输入声明单一解析、终态四态、`next_for_run`）。
0.0.75 发布后在发行树上复验：`--deploy release` 同样 **33/33 通过**（`build-wf-release.py --verify` →
`OK byte reproduction (0.0.75, 72 assets)`），即同一批场景在"源码候选"与"已发布候选"上都成立。
「0.0.74 反例」列指 `--deploy release`（当时已发布的 0.0.74 发行树，**不含本轮修复**）上的同一场景结果；
0.0.75 发布后这些红项在同一批场景上全绿（见上）。

| 不变量 | 适用对象与前置 | 触发 | 预期业务结果 | 预期合法出口 | 场景 | 正例 / 反例 | 实测（源码树） | 0.0.74 反例 | 未覆盖边界 |
|---|---|---|---|---|---|---|---|---|---|
| I01 明确选择的对象不被判成未选择 | 显式 `--task` / `--run` 的对象 | `status`、`status --short`、`gate` | `facts` 与该对象一致，`next` 指向它的位置入口 | 位置表入口（`task-*`/`run *`） | C01、D01、M07 | 正：S03/S15；反：M07（实例刚创建 `next` 被覆盖成「选择对象」） | 通过 | M07 红 | 同一命令重复给出同一取值旗标（单测 `test_cli_exit_accuracy` 覆盖） |
| I02 同一事实下各视图结论一致 | 进行中/归档待提交/实例内的任务 | `status`、`status --short`、`gate --task`、`gate --run`、`ready`、`run advance` | 同一结论（允许粒度不同）；同一对象的 `next` 逐字一致 | 同一恢复/推进动作 | C01、M08、M09、S16 | 正：S16；反：M08（任务视图"检查已失效"，实例视图给位置表"收工"）、M09（`status --run` 说 advance、`advance` 说异常归档）、`gate --run` 报 `WF_APPROVAL_MISSING` | 通过 | M08/M09 红 | `inspect`/`lint` 视图与本表不变量未逐项对照 |
| I03 入口接受的业务输入必须被实际消费 | `task-check`、`task-approve`、`run create`、`authorize` 的输入 | 各种输入组合 | 要么消费并保留，要么在**生产阶段**拒绝并给正确写法；形状不成立给码与出口，不抛内部错误 | `WF_USAGE_INVALID`/`WF_PATH_INVALID`/`WF_RECORD_INVALID` + `exit`/`next` | M03、M04、M03B、S18、S19 | 正：M03 相对路径可出草稿、M03B 的 `from=input` 可批准并进入身份证；反：M03（绝对路径/无实例上下文被接受）、M04（`--prepare` 采纳被接受后丢弃）、M03B（创建文件写成数组时 exit 70 无 code/facts） | 通过 | M03/M04 红 | `task-check` 全参数笛卡尔积不做穷举（只锁「会丢输入/无意义」的组合） |
| I04 已声明输入一致解析并进入检查有效性 | 有 `input_refs` 的验证声明（普通任务与实例任务） | Check 通过后改输入；prepare 后改输入 | 旧 Check 失效、归档被拒；恢复原字节后重新成立 | `WF_CHECK_STALE`/恢复后 `archive` | M01、M02、M03B | 正：相对路径与实例 `from=input` 的失效与恢复；反：绝对路径不进锚点（M03 锁批准期） | 通过 | M01/M02 通过（相对路径本就成立） | `secret_ref` 值传递不读不记（秘密边界）；`step`/`action` 产物不是本地文件输入，实例任务由 `step_artifact` 并入 `content_digest`（机制稿 §3.2） |
| I05 一次性 Check 与两段式等效 | 复杂/普通任务 | 一次 Check vs `--prepare`+`--finalize` | 相同业务事实下最终结论一致 | 同一收工/重检出口 | S19、A01、M04 | 正：A01（一次）、M04（两段式 + 采纳）；反：M04 在两段式下丢失采纳 | 通过 | M04 红 | 两段式对 `--run-verification` 红证据的组合未单独建场景 |
| I06 满足复用条件不重复审查 | 审查 pass 且锚点未变 | 重跑 Check / 采纳后重跑 | 不要求重新 `review-launch` | `wf-finish`/`archive` | A01、M04 | 正：A01；反：M04（采纳后 C4=false 要求重开审查） | 通过 | M04 红 | 跨会话（换宿主）复用的独立场景由 S09 覆盖默认指针恢复 |
| I07 采纳不因组合/重跑/换会话丢失 | 复杂任务审查 pass | 采纳 + 一次性/两段式、重跑 Check | 采纳记录落盘、C4 成立 | 收工 | A01、M04 | 正：A01；反：M04 | 通过 | M04 红 | 同一轮多次采纳的公开场景（单测 `test_post_pass_adoption` 覆盖） |
| I08 终态/待提交/不可核实必须区分 | 归档任务 | `status`/`gate`/`ready`/`advance` | 四态分别表达，不合并成 terminal 布尔 | 续做 `archive` / `run terminate` | M09、S16、S13 | 正：S16（业务段/记录段分离）；反：M09（待提交被报异常终止） | 通过 | M09 红 | 「记录不可核实」（下界不可达）只在单测 `test_archive_persisted`/`test_history_anchor_unreachable` 覆盖 |
| I09 中断/失败重试不丢成果、不重复提交 | 归档提交失败（业务段/记录段） | 重入 `archive`/`run advance` | 恰好追加记录组提交，业务提交不重复 | `WF_PERSISTENCE_FAILED` + 阶段事实 | S16、M09、M11、S09、S17 | 正：S16 两段各 2 次提交；M11 同一任务先业务段、后记录段失败，恢复后恰好 2 次提交；M09 续做 `resumed_commit=true` | 通过 | M09 红 | 两次连续**记录段**失败的公开场景仍未单独构造（S16 覆盖两次记录段失败，M11 覆盖"业务段→记录段"顺序） |
| I10 实例推进复用子任务实际完成语义 | 实例子任务已归档或 Check 失效 | `run advance`、`status --run` | 正常归档→satisfied 并推进；待提交→可恢复；异常→终止/替换；Check 失效→先重检 | `run advance`/`archive`/`task-check`/`run terminate` | M08、M09、S15、S20 | 正：S15 全生命周期；反：M08/M09 | 通过 | M08/M09 红 | 返工序列 R 与实例交界的失败面由单测 `test_rework_*` 覆盖 |
| I11 推荐下一步存在入口且可执行 | 所有公开入口的 `next` | 每步照 `next` 执行 | 入口可调用、产生预期推进 | — | 全部场景（每步 next 即下一调用） | 正：30 场景；反：M07/M09 的旧文案指向不存在/被拒动作 | 通过 | M07/M09 红 | 只验收"照 next 能推进"，不验收文案措辞质量 |
| I12 charter T4 / 人裁 / 验证 / 审查 / 提交与外发授权 / 工作保护 | 复杂任务、提交、外发、并行 | 发起审查、归档提交、`stop`/`--keep`、并行改动 | 人裁与授权边界不被机器替代 | `WF_COMMIT_NOT_AUTHORIZED`/`WF_WIP_UNRESOLVED`/`WF_EXPORT_UNRESOLVED` 等 | S05、S18、S11、S13、S17 | 正：全部通过 | 通过 | 通过 | 生产/敏感数据边界属宿主策略，不在本层；外发材料内容质量不在本层 |

### 2.1 组合覆盖对照（objective §七 的 M01–M18）

| 组合 | 场景 | 说明 |
|---|---|---|
| M01 普通任务 × 非空验证输入 × Check 后输入变化 | `M01` | 新增：相对路径输入失效与恢复的完整闭环 |
| M02 非空输入 × prepare/finalize × 输入变化 | `M02` | 新增：定稿按当前输入重算锚点 |
| M03 非法/不适用引用 × 批准 × 实际消费 | `M03` | 新增：批准前拒绝绝对路径与无实例上下文的 `from`，并有相对路径正对照 |
| M04 复杂 × 审查 pass × 采纳 × 两段式 Check | `M04` | 新增：`--prepare` 拒收采纳、定稿一批生效 |
| M05 审查 pass × 采纳后同内容复检 × 跨会话查询 | `A01` + `S09` | 同内容复检与采纳后 `status` 由 A01 断言；"跨会话"在本框架里就是另一次独立进程调用（无会话身份），S09 覆盖默认指针恢复。未单独构造"采纳后换进程再查"的专用场景 |
| M06 blocking × 修复 × 重查 × 新轮 × 关闭归档 | `S07` | 既有 |
| M07 实例刚创建 × 无子任务 × 查询与接续 | `M07` | 新增 |
| M08 实例子任务 × Check 失效 × 状态查询 | `M08` | 新增：两视图 `next` 逐字一致 |
| M09 实例子任务 × 正常终态 × 记录提交失败 × 重试 | `M09` | 新增 |
| M10 实例子任务 × 异常终态 × 恢复出口 | `S20` | 既有（`run terminate --plan` 逐任务处置） |
| M11 普通任务 × 业务提交失败 × 记录提交失败 × 分阶段恢复 | `M11` | 新增：同一任务先业务段后记录段失败，恢复后恰好 2 次提交 |
| 实例 `from: input`（P01 的实例支路） | `M03B` | 新增：定义声明 path 输入的实例任务完整链（含创建输入形状负例） |
| M12 跨会话恢复 × 已归档但持久化未完成 | `S16` + `S09` | S16 覆盖记录段待提交的恢复；跨进程天然成立。未单独构造"换进程时正停在待提交"的专用场景 |
| M13 修改范围变化 × task-replan × 重新批准 × 再开工 × 归档 | `S10` | 既有（扩面重批闭环）；`task-replan` 的机械修订/语义变化分档由单测 `test_combined_replan`/`test_rework_reassess` 覆盖 |
| M14 单点扩面 × 无关改动 × 提交授权 | `S10` + `S11` | 既有 |
| M15 spec/基线变化 × Check 有效性 × 重新检查 | `S14` | 既有（spec 更新与 Check 留痕）；基线/配置进入锚点由单测 `test_prd_digest_single_source`/`test_config_anchor_digest` 覆盖 |
| M16 WIP × 暂停 × 内容变化 × 恢复 | `S17` | 既有 |
| M17 轻量任务 × 已有交付 × 复用 × 无关工作区改动 | `S19` + `S11` | 既有 |
| M18 复杂任务 × 审查在途 × 同内容重检 × 换会话 | `S07` + `A01` | 既有（两轮审查、同内容复用判定）；"换会话"同上 |

## 3. P01–P04 专项：复现链与反证

反证方法：把源码树的四处修复（`payload/lib/wflib/{check,tasks,cli,runs,gates,protocol}.py`）用
`git checkout -- docs/workflows/wf/payload` 暂时撤回、保留新场景跑一遍，再 `git apply` 恢复。
两次独立证据：**修复前源码树**与**已发布 0.0.74 发行树**（`--deploy release`）都按预期红。

| 问题 | 复现链（场景） | 修复前实测 | 修复后实测 | 根因与收敛点 |
|---|---|---|---|---|
| P01 验证输入被接受却未进入锚点 | M03（绝对路径 / `from=input` / `from=step` 在普通任务）→ M01/M02（相对路径的失效与恢复） | 批准草稿 `WF_OK`（接受绝对路径）；同一 PRD 换相对路径才有输入身份 | 批准期 `WF_PATH_INVALID`/`WF_USAGE_INVALID`，事实逐条给 `from`/`declared`/`fix`；相对路径仍可出草稿并闭环 | 批准/锚点/开工三处各写一份解析：锚点用 `paths.normalize` 静默跳过、执行用 `os.path.join` 真读、开工再写第三份。收敛为 `check.resolve_input_ref` 一处，生产端在批准前拒绝不可消费声明 |
| P02 实例子任务正常归档待提交被误判异常终止 | M09（实例 → 子任务四阶段 → 记录段提交失败 → 三视图 + `advance` → 恢复 → 结案） | `status --run` → 「run advance」；`gate --run` → `WF_APPROVAL_MISSING`；`advance` → 「任务已异常归档…run terminate」（同返回 `terminal=normal`） | 三视图一致指向重入 `archive` 续做；`advance` 停在 `WF_ACTION_INCOMPLETE` 并点名续做提交；补齐后 `advance` 推进、末步 `run finish` 正常结案 | `runs.advance` 用 `terminal == "normal" and persisted` 的合取判"完成"，其余一律落异常分支；`status`/`gate`/`ready` 各判一次。收敛为 `tasks.settlement_facts` 四态 + `protocol.next_for_run`（`status --run` 与 `gate --run` 共用） |
| P03 建议采纳与两段式 Check 组合时声明静默丢失 | M04（复杂任务 → 审查 pass → 采纳改测试 → `--prepare --post-pass-adoption` → 照 next `--finalize`） | 准备段 `WF_OK`（校验通过），采纳不落盘；定稿后 C4=false、要求重开审查 | 准备段 `WF_USAGE_INVALID` 并给出定稿那一批的完整写法；`--prepare` → `--finalize --review-notes --post-pass-adoption` 一次走通，C4 成立并归档 | 采纳只在定稿消费（要绑定新 Check 锚点）。在不支持的阶段明确拒绝，并在 `cli.DRAFT_CONFLICTS` 补齐 `task-check` 各只读/局部模式会丢输入的组合 |

P03 同族补充（M03B 顺带发现）：`run create --authorization-draft` 在创建文件不是对象时直接
`(creation or {}).get(...)`，抛 `AttributeError` 并以 exit 70 收场（无 code/next/facts）。修复：
形状判定前移并以 `WF_RECORD_INVALID` + 出口返回（创建输入是对象、数组是决定文件的形状）。
反证：把这段判定去掉，M03B 的负例段即因 `rc=70 / code=None` 失败（实测）。

P02 同族补充（M08）：实例子任务的 Check 失效时，任务视图给"检查已失效…不要试归档探路"，实例视图
却给位置表的"收工"文案——照它做只会被 `WF_CHECK_STALE` 拒。修复：`protocol.next_for_run` 接受
`check_valid`，`status --run` 与 `status --task` 逐字同文（`protocol.STALE_CHECK_NEXT` 唯一措辞）。
反证：只去掉这一处接线，M08 的"两视图同文"断言即红（实测差异见该场景）。
| P04 已创建实例无子任务时丢失下一步 | M07（`run create` → `status --run`/`--short` → `run advance` → 任务在途视图） | `next` = 「人显式选择对象：task-new…或 run create 开实例」 | 完整与短视图都给 `wf run advance`；advance 后给 `task-approve` | `cmd_status` 末尾 `if not task_facts:` 把「实例已选中但没有子任务」覆盖成「没有对象」；改为只在**没有任何对象**（无任务且无实例事实）时用会话级下一步 |

## 4. 明确未覆盖（不得当作已通过）

| 项 | 归属 | 出口 |
|---|---|---|
| `task-check` 全部参数组合的笛卡尔积 | 只锁「会丢输入/无意义」的组 | 需要时按 `cli.DRAFT_CONFLICTS` 与 `cmd_task_check` 的互斥段补；不建全矩阵 |
| 记录"不可核实"（git 下界不可达/归档目录缺失）的公开入口复现 | 机制回归 | 单测 `test_archive_persisted`、`test_history_anchor_unreachable`；公开层需构造历史改写，成本高于收益 |
| `secret_ref` 的宿主通道与值传递 | 宿主能力 | 机制只保存引用；值不进入 argv/日志/记录（机制稿 §7.1） |
| 实例任务 `from: step`/`action` 产物是否应进**输入**锚点 | 既有契约 | 产物已按 `step_artifact` 并入 `content_digest`（机制稿 §3.2）；本表不重复计一次 |
| 后端/前端/多仓库等业务语义正确性 | 目标项目自身验证 | wf 只保证证据与门禁口径，不判断业务实现好坏 |
| 生产/敏感数据处置、外发内容的实质检查 | 宿主策略与人工 | 机制最大到"授权覆盖每个路径/材料"为止 |
| Trellis 迁移/共存、维护写者（repair/upgrade/uninstall）、真实压缩接续 | 机制回归层 | `test_trellis_gate`、`test_repair_*`、`repro/` 与 `full/` 套件；本验收层不覆盖 |

## 5. 后续会话如何使用本矩阵

1. 只改产品实现前后各跑一次：`python3 scripts/tests/wf_acceptance/run.py`（33 场景，dev 部署）与
   `unittest discover -s scripts/tests -t scripts/tests`（2976 例，**不要与验收套件并发**——
   两边共用模板缓存根，并发会让 `test_template_cache` 误红）。
2. 「区分力」核验：对任何新增/修改的场景，先在动手前跑一遍确认它红（或确认它只是对照），修复后再跑绿。
   已发布发行树可用 `--deploy release` 复核（它落后于源码树时必须按预期红，否则是验收层失效）。
3. 发现与 §1「判据单一来源」表冲突的消费者，先按该表收敛，不在消费者里加兼容分支。
