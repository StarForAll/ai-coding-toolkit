# wf 控制流收敛：写权降级、悬空机制清理、行为缺陷与指引对齐

## Goal

按 dogfood 实测与两轮独立审查的**可验证证据**，对 `docs/workflows/wf/` 做结构性收敛，消除
"原则已改、机制未跟"的半截状态与零消费者/零生产者的悬空机制，并把三处会误导 AI 或说假话的
行为缺陷修到行为与文案同源。目标不是再减功能，而是让**保留的每条机制都能回答 charter T6.6
的四问**，且不因删减丢失真实门禁。

## 背景与证据基线

### 版本断层（必须声明）

| 事实 | 证据 |
|---|---|
| dogfood 实测版本 | `traffic_monitor/.wf/install/installation.json`：`version=0.0.7`、`installed_at=2026-11-25` |
| dogfood 会话时间 | 2026-11-08（`~/.codex/sessions/2026/11/08/rollout-2026-11-08T16-12-24…17-16-56`，共 4 份） |
| 当前目标版本 | `docs/workflows/wf/README.md`：`0.0.39` |

dogfood 跑的是约 30 个发行版之前的构建。**每条 dogfood 指控都须先回答"在 0.0.39 里是否仍成立"**，
不得直接以 dogfood 结论驱动修改。

### 证据缺口（如实声明，不替代取证）

`/tmp/traffic_monitor_1..4.md`、`/tmp/wf-find-a.md`、`/tmp/wf-find-b.md`、
`~/.zcode/cli/log/zcode-2026-11-08.jsonl` 在本机均不存在（zcode 日志目录最早 2026-11-29）。
本任务以用户提供的一手 `.jsonl` 会话日志 + 当前源码逐点核实为主证据；
`analysis/dogfood-second-audit-dispositions.md` 已记录同一缺口，本任务延续该声明。

## Requirements

### R1 写权降级为回执容器（结构性，非逐个修补）

`writer.json` 的状态机（`state`/`holder`/`generation`/`handover`/`recovering`）保护的对象已不存在：
设计稿 §4.4 与 `.trellis/spec/docs/wf-delivery-discipline.md` §16 均已定为"写权只作诊断、不阻断任何写入"，
`Context.require_held()` 永不抛。当前处于**半截状态**：

- 公开命令面已只剩 `writer release`，但内部 `writer.acquire` 仍有 5 个调用点；
- `run create` 收尾无条件覆盖他人 `action`（`runs.py:2127-2132` 无 holder 守卫），
  而 `task-new` 用 `_skip_writer_write` + `pending_task_create` 侧车规避（`tasks.py:2446-2455`）
  —— 同类入口两套逻辑，其中一套是错的；
- `writer release` 对非持有者仍抛 `WF_WRITER_BUSY`，而其帮助自述"写权不是业务写入前置，通常不需要碰它"。

**要求**：`writer.json` 降为"维护回执容器 + status 事实投影"。会话本地意图统一走会话侧车。
**维护回执面（`receipt_state`/`receipt_expected_digests`/`receipt_paths`）必须保留**——它有真实
跨会话消费者（`tasks.py:1339`、`cli.py:959`）。

**约束（人裁，不得违反）**：`require_held_for` 的 `run` 分支承载的实例门禁（任务属该实例、
结案冻结、暂停冻结、终态、游标聚焦、实例标识匹配）**必须先迁到绑定/run 记录（`write_scope`）
并证明等价，才允许删除状态机**。否则删掉的是真门禁，不是残留。

### R2 实例/绑定门禁统一到单一位置

`write_scope`（`tasks.py:2092`）是当前唯一的实例归属与冻结门禁，被 19 个任务写入口调用；
`review` 的四个入口（`launch`/`import`/`decide`/`accept-unknown`）经 `_require_held_for_task`
→ `require_held_for` → `ctx.require_held()`（scope 为空）→ 落到不做作用域核对的回退，
**因此不核会话绑定**。在多会话各做各的对象成为常态后，这允许会话 A 对会话 B 的任务写 verdict。

**要求**：审查四入口与所有写判定字段的入口统一走 `write_scope`；`require_held_for` 要么转发到
同一判据，要么删除。

### R3 悬空机制与墓碑清理（零新增）

| 对象 | 事实 |
|---|---|
| 执行器确认记录 | 全仓**无任何写入** `~/.wf/interpreters.json` 的代码；`bin/wf.py:20` 的 `CONFIRM_REL` 零使用；`cmd_confirm_executor` 自述"不再写确认记录"；但设计稿 §1.1 仍规定六元组语义、§8.2 有两整行验收、`repair.py:491` 仍预览"受影响条数"（恒 0） |
| `sampling` | no-op 墓碑，仍登记在 `COMMANDS`/`ACTIVATION_EXEMPT`/`COMMAND_FLAGS`/`COMMAND_SUBS`（含 5 个假子命令）/`COMMAND_HELP` |
| 死码 | `WF_PREVIEW_STALE`、`WF_RELEASE_CONFLICT` 零生产者；`writer.maintenance_acquire`/`checkpoint`/`handover` 零调用 |
| 规范自相矛盾 | 设计稿 §1.1「已登记例外」仍列试点期抽样，同文件 §6.5 写"已删除" |
| 文档漂移 | `workflows/instance-flow.md:17-20` 仍指路"判死复位"，`runs.py:1461` 明说该动作已删 |

**要求**：全部按 charter T6.2「不建墓碑」移除或收口，删除范围含规范、验收表、帮助、码表、索引，
不留"读取侧兼容 + 入口仍可达"的双面。

### R4 行为缺陷修复（行为与文案同源）

| # | 缺陷 | 证据 |
|---|---|---|
| D1 | 开工验证的 manual 项不含 `definition_digest`，锁内比对恒判过期 → 整组验证在锁内重跑；锁等待上限 5 秒，一条慢命令即可让并发会话撞 `WF_WRITER_BUSY` | `tasks.py:4015-4018` 无 `definition_digest`；`tasks.py:4648` 对全部条目比对 |
| D2 | 归档预览与成功回显无条件宣称"最后一轮 Check 日志已强制入库"，但实际是否强制取决于 `--include-check-logs`，`_direct_archive` 组装的 argv 不带该 flag。更深的问题：`19f58101` 静默把人裁（2026-12-04「强制入库」）改成可选，未登记、未测试，且 docstring 仍写人裁原文 | `tasks.py:7744`、`8018` vs `7601-7637`、`7843`、`7991`；`git show 19f58101 -- .../tasks.py` 810-812/820-822；`grep -rln 'include.check.logs' scripts/tests/` = 0 |
| D3 | 审查四入口不核会话绑定（同 R2） | `review.py:2949/4250/5089/5276` |

### R5 指引与清单表述对齐（只改文本与默认值）

| # | 问题 | 证据 |
|---|---|---|
| G1 | `wf-start` 写"暂停或未开工时可直接 `task-new` 开第二个对象"，漏了**已终态**；代码已支持（`tasks.py:2364-2368` 的 `_bound_paused` 含 `archived`）。照 skill 执行的 AI 会重演 dogfood S2/S3/S4 死锁 | `skills/wf-start/SKILL.md:26` |
| G2 | 人签封闭清单中 5 条 K6 项与 §6.5「K6 不可逆确认通道」**重复定义**，违反设计稿 §0「每项判据只在一个位置定义」 | 设计稿 §1.1 清单 vs §6.5 K6 段 |
| G3 | §1.1「固定流转程序化」清单写"一律由入口脚本实现"，与紧随其后的"新增清单项仍先过判据句"张力：存量项被豁免复审 | 设计稿 §1.1 |
| G4 | 主会话复核的严格形制仍是默认；§4.3 已记录"打回多因表单自洽"的观察数据与切换条件 | 设计稿 §4.3；`--form-tolerant` 已实现 |

**人裁（G2 边界，不得扩大）**：5 条 K6 项收敛为**指针**（同批改索引与 `wf help`）；
**「工作流定义的准备范围授权」与「实例创建时对确切版本/哈希/输入值的确认」留在清单**——
"门禁承载"不构成移出标准（否则整张清单可删，因其每项都有对应门禁）。

### R6 框架缺陷隔离出口（人裁：可恢复隔离态）

dogfood S4 全程 6 小时：用户要"给通知模块加可扩展接口"，实际做的是改 wf 框架自身
（新增 `review-restart`/`review-reauthorize`/`reopen-reviewed` 三个命令）。0.0.39 已用
`paths.framework_asset_touch_errors` 禁止框架资产进入 `touch_paths`，但**没有给出任何替代出口**：
任务不能推进、不能归档、不能改框架 → 硬死锁。

**人裁口径**：
- 实现为**可恢复隔离态**（不是真终态），含**证据门控**（必须能证明阻塞源是框架而非业务）、
  **强制偏离导出**（补丁落到项目树外）、**事后人裁**（人确认后才解除或转异常归档）。
- **拒绝**"真终态免人签"版本。
- 措辞：这是**唯一能收口的解法**，不写成"唯一解法"。

## Constraints

- 遵守 charter T4 不可削减项：失败与阻断输出、异常终态、中断恢复、检查有效性、复杂任务审查、
  必要验证、人调用完成门禁、知识回流**一项不减**。R1/R3 只删"没有生产者或没有消费者"的变体。
- 遵守 charter T6.2：删除前先问"破坏什么承诺"；已被覆盖的条目合并或移除，不建墓碑。
- 遵守设计稿 §0 维护协议：每项判据只在一处定义；改动机制入口/判定字段/状态值时，
  须在本次变更登记定义、写者、消费点、失败出口，并双向回扫索引（`wf-framework-design.index.md`）。
- 遵守 charter T7.2 同批义务：设计稿条目、机制稿消费位点、§8.2 验收场景行、索引登记、
  机检覆盖必须在同一变更内成对出现。
- `scripts/validate-wf-design.py` 必须绿（七项检查 + 定义/消费命中率 ≥90%）。
- 仅用 Python 标准库；不引入第三方依赖；不改变 `.wf/bin/` 单文件自包含契约。
- 不改 `traffic_monitor` 项目（只读取证）；不改 Trellis 上游 checkout。

## Acceptance Criteria

### 结构收敛

- [ ] A1 `writer.py` 不再有 `acquire`/`release`/`checkpoint`/`maintenance_acquire`/`handover`
      状态机函数；`WRITER_STATES` 的 `held`/`recovering` 与 `generation` 代次不再参与任何判定。
- [ ] A2 `receipt_state`/`receipt_expected_digests` 及其消费者（`tasks.py:1339`、`cli.py:959`）行为不变，
      并有断言锁住维护回执仍可核对。
- [ ] A3 `run create` 收尾不再覆盖他人 `action`（有 holder 守卫或改走侧车）；`task-new` 与 `run create`
      对"他人持有"的处理是同一套逻辑，不存在两套。
- [ ] A4 `writer release` 对非持有者不再抛 `WF_WRITER_BUSY`；`WF_WRITER_BUSY` 若保留只剩锁忙语义。
- [ ] A5 `write_scope` 是实例归属/冻结的唯一门禁；`review-launch`/`review-import`/`review-decide`/
      `review-accept-unknown` 均调用它，非绑定会话对他人任务写判定被拒（有断言）。
- [ ] A6 删除 `require_held_for` 前，其 run 分支的六项门禁（实例归属、结案冻结、暂停冻结、终态、
      游标聚焦、实例标识匹配）在 `write_scope` 上有**等价断言**（正反例各一）。

### 清理

- [ ] B1 `~/.wf/interpreters.json` 的读写代码、`bin/wf.py` 的 `CONFIRM_REL`、`repair.py` 的
      confirmations 预览、设计稿 §1.1 六元组段落、§8.2 两行验收、§5.5 的"旧确认记录显式失效"
      全部移除；`cmd_confirm_executor` 保留（配置键 + 版本检查是活的）。
- [ ] B2 `sampling` 从 `COMMANDS`/`ACTIVATION_EXEMPT`/`COMMAND_FLAGS`/`COMMAND_SUBS`/`COMMAND_HELP`
      全部移除；无残留 help 项、无残留子命令注册。
- [ ] B3 `WF_PREVIEW_STALE`/`WF_RELEASE_CONFLICT` 删除或接线（二选一，写明理由）；
      `quick-reference.md` 不再引用不存在的码。
- [ ] B4 设计稿 §1.1「已登记例外」不再含试点期抽样。
- [ ] B5 `workflows/instance-flow.md` 的"判死复位"段改为与 `runs.py:1461` 一致的当前事实。

### 行为

- [ ] C1 规划同时含 `consume_at=start` 的 manual 项与 argv 项时，开工**不在锁内重跑** argv 项
      （有断言：锁内不调用 `_run_start_verifications` 的完整重跑路径）；manual 项不再恒判过期。
- [ ] C2 归档预览与成功回显如实报告"最后一轮 Check 日志是否强制入库"，与实际 `git add -f` 行为同源
      （两侧都有断言）。`_last_check_log_paths` 的 docstring 同批改为当前生效语义。
      人裁 2026-12-04「强制入库」与 `19f58101` 的可选反转，**由人裁定哪个有效**后统一（见 design.md §3.3）。
- [ ] C3 `review-decide` 由非绑定会话调用被拒（见 A5）。

### 指引

- [ ] D1 `wf-start` 第 2 步覆盖"已终态"，并指向 `facts.binding.terminal`。
- [ ] D2 人签清单中 5 条 K6 项改为指向 §6.5 K6 段；索引与 `wf help` 同批更新；
      准备范围授权与实例创建确认**仍在清单**。
- [ ] D3 §1.1 固定清单的"一律"改为"已登记面，新增须过判据句"；存量项纳入下次复审范围。
- [ ] D4 `--form-tolerant` 成为 `review-decide` 默认，保留 `--strict-form` 显式回退；
      §4.3 的观察项按新默认重述。

### 框架缺陷出口

- [ ] E1 存在受控入口：因框架缺陷无法完成的任务可进入**可恢复隔离态**，须带
      (a) 阻塞源证据（框架资产/缺陷的具体对象），(b) 偏离导出到项目树外的补丁与清单，
      (c) 人的确认决定；未满足三项不得进入。
- [ ] E2 隔离态不是终态：可从隔离态恢复原任务或转异常归档，两条路径都有人签。
- [ ] E3 隔离态**不得**宣称任务完成；status 如实报隔离原因与待处置项。
- [ ] E4 设计稿与流程文档同批登记该状态（定义、写者、消费点、失败出口），§8.2 有正反例行。

### 全局

- [ ] F1 `python3 scripts/validate-wf-design.py` 绿（含 ≥90% 命中率）。
- [ ] F2 `python3 scripts/build-wf-release.py --verify` 绿（发行树可重建、资产数一致）。
- [ ] F3 相关单元/流程测试全绿；新增断言均做过回退注入（证明断言非空跑）。
- [ ] F4 未引入新 skill、未引入新层级、未新增第三方依赖。
- [ ] F5 每个删除项在任务记录写明"删除破坏什么承诺"的回答。

## Notes

- 证据链与逐条裁定见本任务 `design.md` §1；两轮独立审查结论的采纳/驳回理由见 §2。
- 三个决策点的人裁原文见 §3，实现不得扩大其范围。
