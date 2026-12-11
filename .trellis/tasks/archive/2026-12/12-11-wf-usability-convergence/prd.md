# wf 控制流可用性收敛（阶段 B）

## Goal

在不改变 wf 核心门禁、Trellis 强阻断与实例子系统的前提下，收敛 2026-12-11 阶段 A 已确认的可用性问题：

1. 让文档与已退役的 `enable`/`bind`/会话写权语义一致，避免 AI 重新要求启用、绑定或换会话；
2. 消除 reviewer 把任务目录名当作 `task_id` 时白跑一轮的机械摩擦；
3. 收敛审查独立性提示与最小/全量复核表单，减少“找 CLI”和填表噪音；
4. 只清理经全仓核对确认无消费者的死代码，避免误删 authoring 工具和测试仍在使用的函数。

## Background

阶段 A 的结论与证据已落在 2026-12-11 会话分析中，关键事实：

- 设计稿 §1.3 已明确“没有强制启用门、没有 `bind` 命令、旧绑定只读、写命令只认显式 `--task`”；
  但设计稿 §4.1、§5.1 和 `payload/workflows/control-flow.md` 仍残留“确认已启用/核对绑定/会话已绑定”旧话术。
- reviewer 第一轮曾把目录名 `2026-...-task` 当作 `--task`，入口报 `WF_RECORD_INVALID`；reviewer 在入口失败后自行组装材料，
  写出协议外报告，连续浪费多轮。当前 `wf-review` 已用文字提醒，但机制仍只接受记录 id。
- 当前文档/代码约 29 处重复“换一个与实施不同的 agent/CLI”；dogfood 主会话曾实际执行 `command -v pi/dsh/claude/gemini/unipi`，
  被用户纠正。2026-12-08 人裁已明确一位 reviewer 即可、独立性只作 advisory。
- `wf-review-action` 已写“默认最小复核”，但同段仍详细描述全量 `report_review.reliance` 与英文枚举，AI 容易把可选表单当必填。
- 一批被外部审查称为“死代码”的函数实际被 `scripts/wf-dev-deploy.py`、`scripts/wf-release-common.py` 和测试消费；
  只有少数内部函数全仓零引用。

## Requirements

### R1 文档语义对齐（文档 only）

- R1.1 以设计稿 §1.3 为唯一定义位，重写 §4.1 的 `continue`/`finish` 行和“bootstrap 与 finish 先确认 start”段：
  不再出现“确认已启用”“核对绑定”“会话已绑定”作为前置或动作。
- R1.2 清理 `payload/workflows/control-flow.md` 的 `control.task.create` 段中“那时会话已绑定这个不可开工对象”的旧表述；
  改为“任务创建后仍是不可开工对象，出口是另建 initialize/bootstrap 任务”。
- R1.3 清理设计稿 §1.3 `wf-spec-update` 行、§5.1/§5.4 中把“已启用/绑定”当作事实或前置的残留句。
- R1.4 不改 `wf-start`/`wf-continue`/`wf-finish` 已正确的“不需要先启用”口径；只在需要处补一句指针。

### R2 审查独立性指引收敛（文档/输出文案 only）

- R2.1 完整论述只保留在设计稿 §6.5 与 `review-flow.md`「适用范围」；其他重复位置改为一句判断 + 指针。
- R2.2 `review.py` 的 launch `next_` 改为“另开一个独立 reviewer 会话；同一 CLI 的新会话即可；不同 agent/CLI 更好，但不是前置”。
- R2.3 在 `wf-review` 或 `quick-reference` 增加一句“不要为找 CLI 反复探测；没有就按同一 CLI 新会话继续”。
- R2.4 不改变“一位 reviewer 即可判定、独立性只进 `facts.advisory`”的机制。

### R3 最小/全量复核指引分层（文档 only）

- R3.1 `wf-review-action` 第 2 步拆成“默认最小形态”和“可选严格形态”两段。
- R3.2 最小形态只要求 verdict、blocking finding 的核实/证据、未覆盖轴与依据；不要求 `report_review.reliance`。
- R3.3 `reliance` 三档与英文枚举只在严格形态段落出现，并指向 `wf help review-decide` 的 inputs。
- R3.4 保留两条硬规则：blocking 关闭须有 `v:/p:/d:` 修复侧证据；报告锚点须与当前 Check 一致。

### R4 任务目录名错误的出口强化（代码 + 测试）

- R4.1 不改变 `task_id` 的规范身份，也不做自动改写；`--task <id>-<slug>` 仍按目录名/id 错配拒绝。
- R4.2 强化现有 `carries_id` 出口：`WF_RECORD_INVALID` facts 必须同时给出 `actual_id`、`task_dir` 与“改用记录 id 重试”的 exit；调用方不需读源码才能恢复。
- R4.3 回归覆盖：记录 id 仍可用；精确目录名被拒时给出 `actual_id`/`task_dir`；错误 id/不存在目录仍返回 `WF_TARGET_MISSING`；归档任务目录名同样给 `actual_id`。
- R4.4 在 `wf-review` 的“任务 id”段保留一句“目录名只用于定位记录”，并指向该结构化出口；不新增 `--task-dir` 或自动归一入口。

### R5 已确认死代码清理（代码 + 测试）

- R5.1 仅删除全仓（含 `scripts/`、`scripts/tests/`、`docs/workflows/wf/`）零引用的内部函数：
  `cli._owner_ref`、`cli._runtime_current_task`、`cli._inherited_wip`、`cli._default_task_id`、`tasks.archive_unpersisted`。
- R5.2 不删除被 authoring 工具或测试消费的 `gates.support_report`、`paths.safe_write_target`、
  `gates.required_step_specs`、`review.exiting_evidence`、`writer.maintenance_acquire`、`writer.release`。
- R5.3 不改任何输出 schema、原因码或记录字段；不删除 `projection.unattributed_paths`、`review.stale_cause` 等可能被外部消费的事实字段（另案评估）。

## Acceptance Criteria

- [ ] AC1 设计稿 §4.1、`control-flow.md` 与 §1.3 不再互相矛盾；全文搜索“确认已启用”“核对绑定”“会话已绑定”在应清理位置零命中。
- [ ] AC2 `review-flow`/`wf-review`/`quick-reference` 的独立性论述收敛为“一处完整 + 其余指针”；`review.py` launch next_ 不再要求“不同 agent/CLI”作为动作。
- [ ] AC3 `wf-review-action` 默认路径不要求 `reliance`；严格形态仍可用且指向 help。
- [ ] AC4 `--task <id>-<slug>` 被拒时 `WF_RECORD_INVALID` facts 同时含 `actual_id`、`task_dir` 与可执行 exit；记录 id 仍可用；错误 id/不存在目录仍返回 `WF_TARGET_MISSING`；归档任务同样适用。
- [ ] AC5 五个已确认零引用函数被删除，全仓 grep 无引用；相关测试通过；authoring 工具消费的函数未被删除。
- [ ] AC6 `python3 scripts/validate-wf-design.py` 通过；`python3 scripts/validate-wf-docs.py` 通过。
- [ ] AC7 相关单测与 `scripts/tests/wf_runtime` 定向回归通过；`scripts/build-wf-release.py --verify` 字节复现（若本轮改动进入发行树）。
- [ ] AC8 最终 diff 仅含本任务范围；Trellis 强阻断、实例子系统、锁生命周期、workspace 分类逻辑无改动。

## Out of Scope

- 预览指纹 TTY 交互从“抄 8 位 hex”改为 yes/no（需要单独 UX 决策，并同步 install/repair/uninstall 三份自含实现与 parity 测试）。
- `WF_ACTION_PENDING` 原因码删除或改义（原因码“只增不改义”，需人单独裁决）。
- 维护面三层账本合并、锁生命周期重写、`scope.py` 工作区排除协议重写。
- `stop` 分区自动建议、`plan-q` 编号连续性降级、`out-of-scope` schema 进一步放宽。
- Trellis 强阻断策略、实例子系统、完整复核表单删除（只做指引分层，不删除能力）。
- 任何提交、推送、归档；本任务停在规划审批前，只有用户明确批准最终规划后才 `task.py start`。

## Deferred Decisions

- 预览指纹 TTY UX（建议：TTY yes/no，非交互仍要求 digest；保留锁内重核）。留待用户单独确认。
- `WF_ACTION_PENDING` 清理（建议：标废弃或删除；需人按码表规则裁决）。
- `projection.unattributed_paths` / `review.stale_cause` 等事实字段是否有外部消费者（建议：先观察，不本轮删除）。

## Open Questions

无阻塞规划的问题。上述 deferred 项不进入本任务实现，不阻塞本任务开工。
