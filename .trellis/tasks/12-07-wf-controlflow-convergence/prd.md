# wf 控制流收敛：创建入口隔离、指引一致性与死机制清理

## Goal

在不削弱既有门禁承诺的前提下，修掉 wf 当前三类真实摩擦：

1. **创建入口的跨会话耦合**：`task-new` / `run create` / `definition` 共用 `project` 键，创建即绑定，导致两个聊天干不同的事时串对象、互相挡住归档或重复判重。
2. **指引与机制不一致**：`wf-start` 把“禁写 `.wf/`”和“enable 不可用”混为一谈；速查说所有任务都要 `review-notes`（轻量任务可省略）；速查把草稿固定写到 `.wf/.runtime/approve.json`/`finish.json`（并行会话会撞）；`wf-finish` 步骤 1 是手工转录清单且含坏引用块；`spec --file` 不带 `--task` 时读取留痕不落。
3. **退役死机制与墓碑**：`session.adjudicate`、`writer` 死函数、`lock.holder_mark`、`ROOTS_COMMANDS`、`_can_default_task`、`handoff` 六字段、`scale.record`/`history_max`、首装 `writer.json`、F5/F6/F13 的“有契约无出口”。

目标不是新增层级或 skill，而是让“机制算事实、AI 判影响、人管取舍”的现有骨架真正落地。

## Background / Confirmed Facts

- 四份 dogfood 会话导出（`/tmp/traffic_monitor_1..4.md`）来自 2026-11-08 旧版本；其中大量问题当前已修（`task-new` 不再返回旧任务、轮次无上限、`task-rework` 已实现、`scope-exceptions` 不再判 fail、报告最小骨架、`.unipi`/`.gitignore` 不再阻断 Check）。本任务只处理**当前源码仍成立**的问题。
- 当前源码：`docs/workflows/wf/`（0.0.47，2026-12-07）。设计稿 §4.4、`tasks.write_scope`、`tasks.require_held_for` 已明确“绑定只是指针、写权只是诊断”；单写者保护已退役，不应恢复。
- 当前创建入口仍共用 `project` 键：
  - `payload/lib/wflib/cli.py:322-338` 的 `_stateless_object` 对 `task-new`/`definition`/`run create` 返回 `("project", None)`；`cli.py:400-408` 的 `key()` 返回 `"project"`。
  - `payload/lib/wflib/session.py:128` 的侧车路径是 `.wf/.runtime/sessions/<key>.json`；`session.py:189-198` 的 `pending_action` 在同一文件。
  - `tasks.py:2444,2451,2600,2815`：`task-new` 读/写 `task.create` 意图；`_pending_create_intent` 不比对本次请求，任何未结案意图都会被续做。
  - `runs.py:1935,2017,2024`：`run create` 用同一键；不同请求时会清掉对方的 pending action。
  - `tasks.py:2465-2480`：`project` 绑定指向的旧任务归档未持久化时，另一个会话的 `task-new` 被 `WF_ACTION_PENDING` 挡住。
  - `runs.py:1990-2005`：`project` 绑定指向在途实例且定义+输入相同时，另一个会话的 `run create` 被判 duplicate。
- 当前 `task-new` 的创建步骤包含 `bind`（`CREATION_STEPS`），会写 `project` 绑定；设计稿 §1.3 说绑定只是“最近对象提示”，写命令不消费。
- 当前 `spec --file` 不带 `--task` 时 `ctx.key()` 为 `None`，`record_read` 写不进 Check 能读到的侧车；Check 按 `task:<id>` 读回执（`tasks.py:1343-1360`）。
- `wf-start/SKILL.md:19` 与设计稿 §1.1 `:35` 冲突；`quick-reference.md:32` 与 `check.py:2538-2546`/`cli.py:2662-2664` 冲突；`quick-reference.md:27,35,45` 与 `session-flow` 的路径解析冲突；`wf-finish/SKILL.md:40-57` 与 `tasks.py:8101-8200` 的 `archive --draft` facts 重复。
- 死代码/墓碑证据：
  - `session.py:213-463` 的裁决块零调用；`:401` 引用未定义 `PATHS`。
  - `writer.py:99-141` 的 `bump/holder_ref/maintenance_acquire/release/save/exists/initial_record` 零调用；`lock.py:233` 的 `holder_mark` 零调用。
  - `cli.py:387-398` 的 `ROOTS_COMMANDS`/`_needs_roots` 零调用；`cli.py:4265` 的 `_can_default_task` 零调用。
  - `scale.py:129-139` 的 `scale.record` 零调用，`judgments.py:114-125` 的 `history_max` 恒 `None`。
  - `tasks.py:229-237` 的 `handoff.goal/decisions/progress/next/ruled_out/verification_refs` 无读写。
  - `install.py:2748,2859` 首装仍创建 `.wf/writer.json` 兼容记录。
  - `analysis/controlflow-unreachable-audit.md:101-111,147,280`：F5/F6/F13 有契约无出口。
- 设计稿 §1.1 `:90` 把“删除”列为 K6 不可逆确认；`tasks.py:7283-7335` 把已跟踪文件删除也判 K6。`repo_rules.json:5` 把 `package.json`/`uv.lock`/`.gitignore` 等日常文件列入环境级规则。**这两项属 T7.3 语义变更，本任务只记录、不修改，等人在最终计划摘要中逐项裁决。**

## Requirements

### R1 创建入口不再共享 `project` 键

- `task-new` 的幂等身份改为**请求身份**（kind+title+template，或显式 `--request-id`），不再从共享 `project` 侧车读/写 `task.create` 意图。
- `run create` 的幂等身份使用现有 `creation_digest`（`runs.py:1670-1678`，覆盖 definition_id/digest/inputs/steps/expansion），不再从 `project` 侧车读/写 `run.create` 意图。
- `definition` 不再依赖 `project` 侧车；准备记录继续按 workflow id 落 `.wf/preparations/<id>.json`。
- 创建采用“staging → rename”的原子发布；中断后重试要么命中请求身份返回已有对象，要么产生一个可见的新对象，不再依赖父动作续做状态机。
- 删除 `_pending_create_intent`、`_resume_task_create`、`pending_task_create`、`CREATION_STEPS` 中的 `bind` 步骤，以及 `run create` 的 `_pending_run` 分支。
- `project` 键若仍被其他入口使用，必须只承载只读/无对象事实，不得承载创建意图或绑定。

### R2 创建不再自动绑定

- `task-new` / `run create` 只返回对象 id，不写 `.wf/session-bindings/project.json`、不写 `current_task`。
- 为兼容现有消费者，返回值保留**合成**的 `facts.binding`（`{kind, id, authoritative: false}`）与 `facts.instance_id`（本次生成、不持久化）；它们不再指向任何共享文件，也不参与判定。
- `bind --task/--run` 保留为可选提示，按对象 id 落文件；`status` 不带 `--task` 时列活动任务。
- `archive_binding` 的“同一在途对象只允许一个会话推进”注释删除或改成与 `binding_owners` 一致的表述。

### R3 `spec --file` 的读取留痕按任务归属

- `spec.record_read` 在 key 为空时返回 `{written: false, reason: "no task key"}`，不再写 `.wf/.runtime/spec-reads/None.json`。
- `spec --file/--files/--files-from` 不带 `--task` 时仍返回正文，但 `facts.receipt = "not_recorded"`，`next` 明确“要计入本任务读取，带 `--task <id>` 重跑”；不静默冒充已读。
- `spec --matched` 已有绑定任务要求保持不变。
- 设计稿 §6.2、速查、`wf-continue`、`wf-bootstrap` 的 Execute 读取示例统一带 `--task`。
- 补测试：不带 `--task` 的 `spec --file` 不写 `None.json` 且 `facts.receipt=not_recorded`；带 `--task` 的读取能被 `task-check` 的 spec 覆盖核对识别。

### R4 `wf-start` 的禁写/不可用出口拆开

- 删除 `skills/wf-start/SKILL.md:19` 的“明确禁写 `.wf/`……带显式 `--task` 继续即可”。
- 拆成两类：
  1. 宿主策略拒绝运行态写入 / `enable` 检查不可用 → 显式 `--task` 路径不受影响（前提是任务记录可写）。
  2. 用户明确禁写 `.wf/` 或明确要求不启用流程 → 停止 wf 推进；按设计稿 §1.1 `:35` 的三个固定出口（解除限制 / 换执行边界 / 本次按普通开发）由人选，并如实标注无任务/无 PRD/无门禁。
- 同批检查 `wf-start` 的“启用（可选）”段与步骤 1 不再互相矛盾。

### R5 速查与实现对齐

- `quick-reference.md:32` 的 notes 句改为：“复杂任务必须有双轴 notes；轻量任务可 `--self-review` 一句或省略；`--accept` 不替代复杂任务的 notes。”
- `quick-reference.md:27,35,45` 的草稿落点改为按对象隔离：用 `--out` 回显的 `facts.path`，示例使用 `.wf/.runtime/drafts/<task-id>/approve.json` / `finish.json` 或任务目录相对名；不再给固定共享文件名。
- `wf-continue` 的“决定草稿放 `.wf/.runtime/`”与 `wf-finish` 的草稿路径同批对齐到同一规则。
- 速查只保留“入口定位 + 顺序 + 出口”，不再复制 `wf help` 的旗标/字段形状。

### R6 `wf-finish` 用机制渲染的收工摘要

- `archive --draft` 增加 `facts.summary`（人类可读的行数组，按“结果/未核实/审查/知识/提交/风险/缺项”分组），文本模式直接打印。
- `skills/wf-finish/SKILL.md:40-57` 重写为：“运行 `archive --draft`，把 `facts.summary` 原样呈现给人；只在需要人判断的地方补一句判断（影响面/规模/缺口/未核实）。”删除 20 行手工清单与 `:49` 的坏引用块。
- `facts.summary` 的内容必须来自 `archive --draft` 已算出的同一组 facts，不新增第二套判据。

### R7 清理退役死代码与墓碑

- 删除 `session.py:213-463` 的裁决块（含 `Probe`/`l1_anchor`/`candidates`/`state_of_l1`/`state_of_root`/`other_roots`/`adjudicate`/`anchor_key` 等零调用函数）；删除 `PATHS` 引用。
- 删除 `writer.py` 中确认零调用的函数、`cli.ROOTS_COMMANDS`/`_needs_roots`、`tasks._new_binding`（`bind` 步骤移除后成为死函数）。**保留** `bump/holder_ref/maintenance_acquire/release/save`：`scripts/wf-dev-deploy.py` 仍消费，删除会破坏开发态部署。
- `lock.holder_mark` 与 `cli._can_default_task` 保留为**测试/诊断辅助**并加注释说明不是产品门禁；不删除，避免无收益地改测试契约。
- 删除 `handoff` 六个死字段（保留 `wip`/`pending`）；schema 演进按“旧字段不删语义、读到未知字段保留”处理，删除后旧记录里的字段只作未知字段保留。
- `scale` 二选一：删除 `scale.record` 与 `history_max`/“超出历史最大值”/“首个任务须确认一次”提示，只保留 `changes_since`；或把 `cumulative` 接到归档。**本任务默认选删除**（设计稿 §6.5 `:610` 已删除抽样写入入口，保留一个无写者的历史比较是误导）。
- `writer.json` 首装创建**不在本任务删除**：它仍是维护回执/首装重入的载体，测试与维护入口有真实依赖；墓碑清理另行立项。
- F5/F6/F13：本任务只登记为“待裁缺口”，不接线、不删契约。
- 每删一项，在任务记录写一句“删除会破坏什么承诺”；无承诺可破坏才删。

### R8 `review-accept-unknown` 与 `implementation_cli` 的机械化

- 增加 `review-accept-unknown --draft --task <id>`：按当前 `unverifiable` 列表预填 `batch/round/slot/report_digest`，人只填 `quote/by/at/source/waive_unknown_findings`。
- `review-launch` 未显式给 `--implementation-cli` 时，默认取同一任务最近一次 launch 的 `implementation_cli`；`facts.implementation_cli_source=reused` 可见；显式值优先。
- 同批更新 `wf help`、设计稿 §6.5、机制稿对应登记。

### R9 注释与文案去旧模型

- 删除/改写 `tasks.py:2459-2462`“绑定终身，第二对象只能由新会话选择”、`tasks.py:2486`“侧车只被本会话读写”、`cli.py:1`“核验身份/绑定/写权”、`cli.py:3922-3937`“写命令默认要求 activation”、`session.py:87-94` 的独占注释。
- 新注释必须与“绑定只是指针、写权只是诊断、显式对象”一致。

### R10 文档与登记同批

- 设计稿 §1.3/§4.1/§5.7/§6.2、机制稿 §5.1/§7.2/§11.3、`wf-start`/`wf-continue`/`wf-finish`/`wf-review-action`/速查、`dev-manifest.json`（如新增 payload 文件/字段）同批更新。
- 若新增 `facts.summary` 字段，按 `wf-delivery-discipline` §5 登记写者/消费者/失败出口。
- 不新增 skill、不新增层级、不新增独立状态机。

## Acceptance Criteria

- [ ] AC1 两个独立进程/会话分别执行 `task-new --title A` 与 `task-new --title B`，各自得到自己的任务；A 的归档未持久化不会让 B 的 `task-new` 报 `WF_ACTION_PENDING`；A 的 pending create 不会被 B 续做。
- [ ] AC2 两个独立进程/会话分别执行 `run create`（不同 definition/inputs），各自得到自己的 run；一个会话的 pending create 不会被另一个会话清掉；相同 `creation_digest` 的重试返回同一 run 或明确拒绝，不产生第二个。
- [ ] AC3 `task-new`/`run create` 成功后不写 `.wf/session-bindings/project.json`；`bind --task` 仍可写按对象 id 的提示文件。
- [ ] AC4 `spec --file <path>` 缺 `--task` 返回正文但 `facts.receipt=not_recorded`，且不写 `None.json`；`spec --file <path> --task <id>` 的读取能被 `task-check` 的 spec 覆盖核对识别。
- [ ] AC5 `wf-start` 不再指示“禁写 `.wf/` 时带 `--task` 继续”；两类出口在 skill 正文中分开。
- [ ] AC6 速查的 notes 句与 `check.py`/`wf help` 一致；速查不再出现 `.wf/.runtime/approve.json`/`finish.json` 固定共享路径。
- [ ] AC7 `archive --draft` 输出 `facts.summary`；`wf-finish` 步骤 1 只要求呈现该 summary，不再手工列 15 项；坏引用块消失。
- [ ] AC8 死代码按 R7 删除；全仓 `grep` 无零调用残留（保留项有注释）；`history_max` 不再以“恒 None”的形式出现；`writer.json` 首装创建保持不变。
- [ ] AC9 `review-accept-unknown --draft` 能预填摘要；`review-launch` 未给 `--implementation-cli` 时复用上一轮并在 facts 标来源。
- [ ] AC10 `scripts/validate-wf-design.py` 全绿；`./scripts/validate-skills.sh` 全绿；`python3 scripts/check-doc-refs.py` 无新增悬空引用；相关 `scripts/tests/wf_runtime` 定向用例通过。
- [ ] AC11 最终 diff 复核：没有把 K6/repo_rules/Trellis 的语义改动混入本任务；没有新增 skill/层级；没有把框架资产写进业务交付面。

## Out of Scope

以下属 T7.3 语义变更或高耦合项，本任务只记录、不修改，等人在最终计划摘要中逐项裁决：

- K6 删除守卫收窄（已跟踪源码文件删除是否仍要 `authorize record`）。
- `repo_rules` 清单分档（日常依赖/锁文件是否由规划批准覆盖）。
- Trellis 互斥检查是否前移到首次写入，或删除硬阻断承诺。
- `workspace_exclusions` 的 `owner_task`/`release`/`revoke` 简化。
- `stop` 单选（部分提交 + 部分保留）的 `wip` schema 扩展。
- 双 reviewer 默认、逐次提交授权、`--quote` 的存废。
- `writer.json` 首装墓碑清理、`lock.holder_mark`/`_can_default_task` 的测试辅助清理、F5/F6/F13 接线。

## Open Questions

无阻塞规划的问题。上述 T7.3 项是**待裁决**，不是规划缺口；本任务按“不动它们”执行。若人要在本任务内一并处理，需在最终计划摘要后明确追加范围。
