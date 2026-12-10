# wf 控制流真相对齐与退役清退

## Goal

在不新增层级、不新增 skill、不重新引入单写者机制的前提下，把 `docs/workflows/wf/` 的文档、帮助面与实现对齐；清退已失去消费点的机制与退役残留；保留实例子系统与 Trellis 硬门禁；新增构建期文档一致性校验，防止同类漂移再次发生。

## Background

2026-11-08 的 traffic_monitor dogfood（wf 0.1.0）暴露了绑定、代次、审查协议、返工入口等一批问题；此后 wf 已多轮修正到 0.0.57。当前仍存在四类问题：

1. 文档与实现、文档与文档之间的硬矛盾（例如 `task-abandon` 锁说明、`review-launch` 默认份数、报告未到齐能否判定、spec“必须读”与“未读不阻断”）。
2. 退役残留：`bind`、`enable` 的 activation 事实、`_needs_activation`、文档中的写权/代次墓碑。
3. 消费点已弱化的监督机制：spec 读取留痕侧车、debug 倍数/裁定、规模投影。
4. 少量反直觉入口：400 字符状态行窗口、草稿/输入双路径、task id 只认长十六进制、PRD 机读块 `chr(96)*3`。

用户已确认：
- 移除 spec 读取侧车；删除 debug 倍数/裁定；删除 `bind` 与**确认零消费**的 writer 残留。
- **实例子系统是实际需要的，不能删除**；需在文档中登记，避免下轮再被当成删除候选。
- **Trellis 硬门禁保持现状**：未迁移到 wf 前不能做其他业务，即使当前有其他工作在进行；需在文档中登记为有意强阻断。
- 同意新增构建期文档一致性校验。

## Confirmed Facts

- 当前源码提交 `fd65a598`，wf 目标版本 `0.0.57`；版本只由人推进，本任务不改版本号。
- dogfood 使用 wf 0.1.0；当时的绑定/代次/两轮上限/`task-rework` 未交付等根因多数已修复，不能当现行缺陷重报。
- `task-abandon` 的两处 git 提交实际走 `lock_mod.outside(...)`（`tasks.py:7282`、`tasks.py:7334`），而 `control-flow.md:67` 与设计稿 §1.3 仍写“锁内例外”。
- `review-launch` 实现默认 `count = 1`（`review.py:3133`），`cli.py:2928` 与 `review-flow.md:43` 仍写“默认两份/缺省 2”。
- `review-flow.md:21` 允许按已导入报告判定；设计稿 `:604` 写“报告未到齐时不得产出 verdict”；`wf-review-action/SKILL.md:30` 又写“正式判否仍要完整审查”。
- `knowledge-flow.md:8-9` 同一句内写“必须先读全/策展”与“命中但未读只作事实”；`task-flow.md:42` 与 `:37` 同样冲突。
- 设计稿 §6.5 的“最小报告协议”与当前 `review-context --minimal` 生成的 `wf-review-min-v1` 形态不一致。
- 全局 grep 表明 agent1 列出的“死代码”中多项仍有消费者：`writer.save`、`writer.maintenance_acquire`、`writer.release` 被 `scripts/wf-dev-deploy.py` 使用；`gates.support_report`、`gates.required_step_specs` 被 release/dev 工具使用；`paths.safe_write_target` 被 `scripts/wf-dev-deploy.py` 使用；`lock.holder_mark` 被 r75/r76 测试使用。**这些不得按“死代码”删除。**
- `bind` 在多个测试/repro 中被用作提示写入（r67/r75/r84/r90/p5_v1/r40r42/r43r45/r74/repro bind-run 等）；删除命令必须同批改写这些测试。
- 实例子系统 `runs.py` 约 4,955 行，四份 traffic_monitor dogfood 未使用；但用户已确认它是实际需要的能力，不在本轮删除。
- Trellis 硬门禁是设计稿 §3 的明确政策；用户已确认保持“迁移前阻断一切业务”的强语义。

## Requirements

### R1 文档真相对齐（P1）

- R1.1 统一 `task-abandon` 锁说明：业务/记录提交在锁外，Git 自己排队；撞 `index.lock` 报 `WF_PERSISTENCE_FAILED` 并幂等重入。删除 `control-flow.md` 与设计稿 §1.3 的“锁内例外”。
- R1.2 统一 `review-launch` 默认份数为 1；要两份必须在 launch-request 写 `reviewers=2`。同步 `wf help`、`review-flow`、`control-flow`、`quick-reference`。
- R1.3 统一“报告未到齐”口径：至少一份有效报告即可判定；未到的声明槽位只进 `facts.advisory`；`fail` 由已导入报告的未关闭 blocking 推导；“完整审查”指主会话复核覆盖已导入报告，不是等齐所有声明槽位。删除设计稿 §6.5 的“不得产出 verdict”。
- R1.4 统一 spec 语义：命中规则必须策展；读取是 AI 的判断指引；`unread` 只作事实；只有截断、版本不符、已策展条目元数据不可解析才阻断。重写 `knowledge-flow`、`task-flow`、`wf-continue` 的相关句。
- R1.5 重写设计稿 §6.5 的“审查文件协议（最小）”为当前 `review-context --minimal` 形态（agent 状态行 + report marker + JSON 块 `wf-review-min-v1`）；同步机制稿对应段落。
- R1.6 清理 `protocol/states.json` 中已退役的 `WF_IDENTITY_UNRESOLVED` fail_codes 引用；`codes.json` 的码值保持不变（码值语义只增不改），但文档标注退役面。`enable` 输出删除 `activation` 事实，只保留 doctor 报告。
- R1.7 整理 `wf-framework-implementation.md` 的退役表：`writer`/`writer-handover` 只出现在 legacy 说明中，不再以现在时登记为可用命令；不删除历史记录，但不得让读者误以为仍可用。
- R1.8 在设计与/或任务记录中登记：**实例子系统是实际需要的能力，不是删除候选**；保留理由与使用门槛。
- R1.9 在设计与 `session-flow`/`wf-start` 中登记：**Trellis 硬门禁是有意强阻断**，未迁移到 wf 前不得做其他业务，即使当前有其他工作；不得再把它当“过宽缺陷”提出。

### R2 退役残留清退（P1/P2）

- R2.1 删除 `bind` 命令与 `.wf/.runtime/last-object.json` 提示；`status`/`ready` 不再回显 `last_object`；删除所有 skill/流程/quick-reference 中的 bind 指引；同批改写使用 bind 的测试/repro。
- R2.2 删除 `_needs_activation` 与 `ACTIVATION_EXEMPT`；`enable` 收敛为纯 doctor，不写 activation、不返回 `activation.enabled`。
- R2.3 删除**确认零消费**的死代码：`session.update_runtime_if_owned`、`tasks.archive_unpersisted`、`lock.verify_holder`。对 `session.save_binding`、`tasks.ensure_releasable` 等“仅测试使用”的函数，先判定测试是否仍描述现行语义；是则保留为测试辅助，否则同批删除并改写测试。**不得删除** `writer.save`、`writer.maintenance_acquire`、`writer.release`、`writer.holder_ref`、`gates.support_report`、`gates.required_step_specs`、`paths.safe_write_target`、`lock.holder_mark`——它们有 dev/release/测试消费者。
- R2.4 文档中的“写权/代次已退役”重复说明收敛为一处 legacy 说明；其余删除，避免墓碑。
- R2.5 `writer.py` 的定位改为“维护面回执/维护互斥辅助”，不再描述为会话写权状态机。

### R3 弱消费机制清退（P2）

- R3.1 移除 spec 读取留痕侧车：删除 `spec.record_read` 写入、读取回执与 `spec_loaded_fact` 的“读没读”证明；保留策展清单、spec 哈希进 Check 锚点、已策展条目元数据不可解析检查。`spec --file` 只返回正文；`spec --files` 的截断仍明确提示需逐个 `--file` 读全，但不再写 `complete=false` 侧车。
- R3.2 删除 debug 倍数/裁定子系统：`merged_failures`、`debug_pending` 的倍数/ruling 解析、`debug-ruling` 决定入账、`debug_repeat_triggers` 触发集合重建。保留一个**简单诊断事实**：同一 `verification_id` 在历史 Check 中失败次数达到项目阈值时，回显 `{verification_id, failures}`；不阻断、不要求裁定。`task.retrospective-done` 的触发集合改为“返工 / 审查 fail”，调试复盘回归 `wf-diagnosing-bugs` 指引。
- R3.3 `scale` 只保留按需的“自基线累计量”事实；删除历史最大值/首次确认残留（若仍有），不设阈值，不作为独立门禁。
- R3.4 放松 `.wf/out-of-scope/` schema：首次创建只强制 `concept` + `reason`；`## 既往请求` 在 add 时可省略，update 追加时仍要求；文件名与 concept 一致、只增不改、重复登记可见保持不变。
- R3.5 `reliance` 文档改为“最小复核优先”：默认只写 verdict + 每条 blocking 的核实与证据 + 未覆盖轴；五轴 `report_review/reliance` 全量形态标为可选严格形态，不再作为默认填表。

### R4 机械化可用性修正（P2）

- R4.1 统一草稿/输入路径解析：`.wf/` 前缀按项目根；其余相对路径按 cwd；任务目录文件由入口回显绝对路径；`--out` 缺省落 `.wf/.runtime/drafts/<task-id>/`；删除 `--review-notes` 的“先任务目录再 cwd”例外（改为入口默认任务目录并回显绝对路径）。
- R4.2 审查报告状态行扫描窗口从 400 字符放宽到 4096 字符（或前 20 行）；保留“必须在报告头部”的语义。
- R4.3 PRD 机读块改用四反引号围栏；解析器接受 3 个及以上反引号并匹配同长度闭合；删除 `chr(96)*3` 模板说明；旧三反引号 PRD 仍可解析。
- R4.4 `--task`/`--run` 接受精确的任务/实例目录 basename 作为别名；只做精确匹配，不做前缀/模糊匹配；解析后回显真实 id。
- R4.5 `gate` 不带 `--due` 时缺省 `before_archive`（保留显式取值），或在错误信息中直接指向 `status --short`；二选一，选缺省。
- R4.6 `wf-review-action` 增加强制收敛句：`review-decide` 返回 fail 后同回合继续修复、重跑 Check、发新一轮；不得在“登记处置”处结束回合。

### R5 构建期文档一致性校验（P2）

- R5.1 新增只读校验脚本 `scripts/validate-wf-docs.py`（或等价 test），核对：
  - `COMMAND_HELP`/`COMMAND_FLAGS` 中的命令名与默认值，和 `quick-reference`/`session-flow`/`review-flow`/`control-flow` 的对应表述一致；
  - `review-launch` 默认 1、`task-abandon` 锁外、spec unread 事实、报告未到齐口径；
  - `states.json` 的 fail_codes 不引用退役身份码（或已标注）；
  - 流程文档中 `required` 步骤的 enforcement 路径存在。
- R5.2 该校验纳入 T0/T2 验证清单；不新增运行时机制、不新增常驻服务。
- R5.3 校验失败必须给出文件、行号、期望值与实际值；允许 `--json`。

### R6 测试与回归

- R6.1 更新 `test_help_contract.py`：`review-launch` 默认 1、`gate` 缺省、task id 别名、`bind` 已移除。
- R6.2 更新所有使用 `bind` 的测试/repro；删除或改写 `repro/bind-run.py` 及 `units.json` 登记。
- R6.3 更新 spec 读取测试：无侧车后 `spec --file` 仍返回正文；`task.spec-loaded` 只核策展/元数据/版本；截断提示仍可见。
- R6.4 更新 debug 测试：倍数/ruling 删除；简单失败计数或“无 debug 触发”行为有断言；`task.retrospective-done` 只认返工/审查 fail。
- R6.5 新增两个独立进程的并行 fixture：同时归档两个任务/写记录，验证 `.wf-lock` 与 Git `index.lock` 行为；不得用单进程交替冒充并发。
- R6.6 新增文档一致性校验的回归测试（注入一个漂移即红）。

### R7 明确不做

- 不新增层级、skill、micro-task 模式、调度器、常驻服务。
- 不重写实例子系统；只登记“实际需要”与使用门槛。
- 不改变 Trellis 硬门禁的强语义；只登记理由。
- 不删除 K6 删除/外发授权、不删除日志/记录脱敏、不删除执行器 fail-closed 纪律。
- 不把 `wf-finish` 改为 AI 可自行归档；最多允许 AI 准备草稿。
- 不改 wf 版本号；版本只由人推进。
- 不提交、不推送、不归档，直到用户明确同意。

## Acceptance Criteria

- [ ] AC1 文档漂移全部消除：`validate-wf-docs.py` 绿；`rg` 不再命中“task-abandon 锁内”“缺省 2/默认两份”“报告未到齐不得产出 verdict”“命中规则必须先读全”等旧句（legacy 说明除外）。
- [ ] AC2 `bind` 从 CLI/help/流程/skill 中消失；`status`/`ready` 不再有 `last_object`；所有使用 bind 的测试/repro 已改写或删除；T0 绿。
- [ ] AC3 `_needs_activation`/`ACTIVATION_EXEMPT` 删除；`enable` 输出无 `activation`；相关测试更新。
- [ ] AC4 spec 读取侧车移除；`spec --file` 纯读；Check 仍能阻断已策展条目元数据不可解析；spec 哈希仍进锚点；相关测试更新。
- [ ] AC5 debug 倍数/裁定/触发集合重建删除；只保留简单失败计数或完全交由 skill；`task.retrospective-done` 触发集合改为返工/审查 fail；相关测试更新。
- [ ] AC6 PRD 机读块四反引号围栏可用；`chr(96)*3` 从模板删除；旧三反引号 PRD 仍可解析。
- [ ] AC7 草稿/输入路径规则统一；`--out` 缺省落 `.wf/.runtime/drafts/<task-id>/`；跨目录测试通过。
- [ ] AC8 报告状态行 4096 字符窗口生效；一份前置标题超过 400 字符的报告可被导入。
- [ ] AC9 `--task`/`--run` 接受精确目录 basename；错误信息仍给出真实 id。
- [ ] AC10 `gate` 缺省 `before_archive`；显式 `--due` 行为不变。
- [ ] AC11 Trellis 硬门禁行为不变；设计稿/会话文档明确“有意强阻断”。
- [ ] AC12 实例子系统保留；设计稿/文档明确“实际需要，不是删除候选”。
- [ ] AC13 T0 全绿；定向 T1 覆盖 review/spec/archive/paths；`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh`、`build-wf-release.py --verify` 绿；T2 `run_all.sh --full --repro green` 绿（或如实报告未运行/存量失败）。
- [ ] AC14 未提交、未推送、未归档；等待用户对最终规划与后续提交的明确同意。

## Key Decisions

- 单写者保护不需要；`.wf-lock` 只保护记录原子写，维护标记只保护维护面。删除 `bind`/activation 残留，不新增任何会话锁。
- 实例子系统保留，登记为实际需要；本轮只限制宣传与使用门槛，不重写。
- Trellis 硬门禁保持“迁移前阻断一切业务”的强语义，登记为有意政策。
- `writer.save/maintenance_acquire/release` 等虽有 wflib 内零调用，但被 dev/release 工具消费，**不是死代码**；只删除全局 grep 确认零消费者的函数。
- spec 读取侧车移除，但保留“策展 + spec 哈希进锚点 + 元数据不可解析阻断”三项可机械核实的事实。
- debug 只保留简单失败计数或完全交由 skill；不再维护倍数/裁定状态机。
- 构建期文档一致性校验用只读脚本/测试实现，不新增运行时机制。

## Out of Scope

- 实例子系统重写/删除。
- Trellis 互斥政策变更。
- 新增 micro-task 模式、层级、skill、调度器。
- K6/脱敏/执行器 fail-closed 的删除。
- 版本号推进、发行、提交、推送、归档。

## Open Questions

无阻塞问题。以下为执行默认，若用户不再提出异议即按此实施：
- `gate` 缺省 `before_archive`。
- `scale` 保留为简单按需事实，不删除人的挑战句。
- `out-of-scope` 首次创建允许省略 `## 既往请求`，update 时仍要求。
- `reliance` 最小复核优先，全量形态保留为可选。
