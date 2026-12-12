# wf 机制减法与审查轮次语义收敛（阶段 B）

## Goal

在不削弱 charter T4 不可削减项（失败/阻断输出、异常终态、中断恢复、检查有效性、复杂任务审查、必要验证、人调完成门禁、知识回流）的前提下，把 `docs/workflows/wf/` 的机制面收敛到“有消费点”的集合，消除阶段 A 已证实的死路与反人类步骤，并把“审查通过后采纳建议”从“必然新轮”改为“可记录的一次修订”。

## Background（已核实事实）

- 首次 dogfood（4 份 Codex 会话，2026-11-08）：业务实现 14 分钟，审查 + 框架修补 4 小时 05 分；8 轮审查、16 份报告、12 次导入、11 次判定、4 次实施尝试；每次修改都使锚点失效 → 必须新轮（dsh 第 5 轮 finding f4 原话）。四会话**串行**、同一 cwd，单写者保护在真实使用中未被需要。
- 写权/代次/身份绑定/两轮上限/跨任务 WIP 阻断/单 reviewer 拒判均已退役，本次不重开。
- 当前代码复核（阶段 A）：`plan-q` 连续性（`tasks.py:857-869`、`4097`、`gates.py:665-670`）；`run create` 判重先于意图恢复（`runs.py:1443-1466`、`1527-1540`）；`task-resume` 把保留 WIP 内容变化当阻断（`tasks.py:5528-5549`）；`run resume` 只清实例暂停（docstring `runs.py:4216-4237`、实现 `runs.py:4310-4337`）；终态重入回显“写权已补释放”但无释放动作（`runs.py:3398-3434` + `tasks.py:8314-8330`）；`debug_declarations` 人工计数链只喂非阻断提醒（`tasks.py:5649-5734`、`gates.py:137-152`）；材料身份五态（`review.py:3558-3735`、`4987-5006`）在 2026-12-11 后不再阻断判定；C3 阻断在归档门禁生效但 `exits_for` 不产出对应出口（`gates.py:1149-1163` vs `review.py:5293-5294`）。
- **复核后移出范围（阶段 A 误报）**：Trellis 只读子命令并非被漏放——`cli.py:4373-4389` 的 `_declared_read_only` 已把 `definition validate`/`run locate`/`judgments show`/`authorize show` 判为只读并放行；`trellis.ALLOWED_COMMANDS` 只是命令级兜底。本次不改 Trellis 门禁。
- 用户已确认：当前没有正式使用 wf，**不存在旧协议报告**，材料身份可整删；P1-8 只补出口、不动放行语义；同意 P1-10 的审查轮次语义调整。

## Requirements

### R1 `run create` 中断可续做（死路修复）

写实例记录与清除创建意图之间中断时，重试必须按原意图续做，而不是先命中 `WF_TARGET_COLLISION`；陈旧意图在目标实例已终态后不得继续阻塞新创建。

### R2 删除终态重入的“补释放写权”假事实（墓碑清理）

实例终态重入只核终态与持久化结果，不再读取旧 holder，也不再回显“写权已补释放”。

### R3 删除 `debug_declarations` 人工计数链（无消费点）

`debug_repeat` 只由 `check_history` 与 `execution.verification_runs` 计算；不再接受决定文件里的 `debug_declaration`、不再要求 `evidence_refs`/`dedupe_refs`、不再有“同一失败事件被双扣”的拒绝码；`wf-diagnosing-bugs` 不再提 `dedupe_refs`。

### R4 删除材料身份子系统（无消费点；无旧协议报告）

材料回到纯派生数据：不再有 `materials-manifest.json`、五态身份、`--restore`、`materials_drift` 事实、`review-status` 的 `stale_cause=materials`、报告骨架的 `materials.identity`。旧报告若带该字段按忽略处理。

### R5 `plan-q` 只要求唯一，不再要求连续（反人类收窄）

删掉一个已解决的 `plan-q` 后保留 `plan-q-1`、`plan-q-3` 可以批准与过门禁；答复覆盖按编号集合判定，不因跳号失效。

### R6 `task-resume` 的保留 WIP 变化只作事实（反人类收窄）

`stop` 保留后手工改了一行内容，`task-resume` 必须能恢复并回显差异；只有“保留路径消失且未登记为删除”这类真实冲突才阻断。

### R7 `run resume` 连带恢复它自己暂停的任务（收敛两步决定）

`run pause` 暂停的当前任务，在 `run resume` 时默认一并恢复；人单独暂停的任务不受影响；`--keep-task-paused` 保留原行为。

### R8 补齐 C3 的出口（不改放行语义）

存在“未判定/非 pass 轮、报告不可核”的条目时，`status --short` 的 `exits` 必须给出 `restore_bytes` / `human_release`；`archive` 的阻断与 `wf-review-accept-unknown` 的放行语义不变。

### R9 审查通过后的建议采纳不强制新轮（P1-10）

- 报告建议（`suggestion`）的采纳与任务内非判定叙述改动：记录一次 `post-pass adoption`（绑定 pass 轮、旧 Check、新 Check、被采纳 finding id），重跑 Check 后 C4 继续成立，**不要求新轮**。
- 超出建议范围的任何内容变化（blocking 修复、AI 自发现的缺陷、扩面）：仍要求新 Check + 新轮。
- 文档明确：一个 reviewer 会话可以连续服务多轮（每轮重跑 `review-context`），人不必每轮开新会话。

### R10 口径修正（指引面）

- 设计稿 §1.1：“受控写入必须等门禁或人签”改为“一次批准覆盖其授权范围；越出范围或触及 §4.6 清单才需新的门禁/人签”；“验证范围/回归广度”写入 AI 自决面。
- `quick-reference.md`：“并行时只跑自己的测试文件”改为权衡指引（先跑受影响范围；需要全量时先确认对方改动状态或声明验证输入）。
- 五处副本（`session-flow`/`wf-continue`/`wf-start`/`wf-finish`/`quick-reference`）同批对齐。

### R11 同批登记与机检

设计稿/机制稿/索引/机检同批更新：`validate-wf-design.py` 绿（含新增退役词与索引词面回写）、`validate-wf-docs.py` 绿、`check-doc-refs.py` 零悬空、`validate-skills.sh` 通过；机制稿 §0.1 输入摘要按新设计稿刷新。

### R12 旧读取面清理（纯版本兼容）

wf 从未正式使用、不存在旧绑定/旧任务/旧报告，因此“当前代码不再产生、只为读旧记录而存在”的分支可删；其中 6 处改为**收紧**（缺字段从“接受”改为拒绝）。范围见 `design.md` §14 的 26 项，主要包括：`session-bindings` 读取与 `binding_owners`、`auto_session`/`activation`/`require_activation`、`legacy_handover`/`rebound`/`legacy_isolated`/`_can_default_task`、launch `slots` 与旧报告路径、`reviewer-id`/`source-cli`/旧 `diff` 形状、curation 缺摘要回退、`step.verifications` 旧落点、legacy `task.create` 意图、`debug-ruling` 证据、缺 `decision_source`/`stored_in` 的旧契约、`.wf/preparations/` 声明、缺轮次台账/缺 `verification_digest` 的容忍、旧解除形状。

### R13 旧命令/协议面清理（可选，风险较高）

删除 `enable` 命令、`dep --op`、`confirm-executor --scope`、`review-context --full` 五轴骨架与全量校验、`review-import --slot/--report` 旧槽位导入、处置旧值 `accepted`/`amended` 映射、`external_pending_unchecked`、`task-knowledge` 的 legacy `{action,path}` 形状。保留 `--restore`（报告摘要恢复）、`--register-only`、`--envelope`、`redact_secrets`、`assertion_ref`（最小协议可选字段）。



- [ ] R1：夹具模拟“写记录后、清意图前中断”，重试 `run create` 返回 `WF_OK` 并完成原意图；目标实例已终态后，同一创建输入可新建（不再被陈旧意图或碰撞挡住）。
- [ ] R2：终态重入的 `next_`/facts 不含“写权已补释放”，且不再读 holder 记录。
- [ ] R3：`merged_failures` 仅由两处既有记录求和；带 `debug_declaration` 的决定不再产生声明条目；`debug_repeat` 仍按阈值出现；相关旧测试改写为“只从运行记录计数”。
- [ ] R4：材料目录无 manifest；`review-import` 无 `--restore`；`review-status` 无 `materials` 类 `stale_cause`；报告骨架无 `materials.identity`；带该字段的旧报告可正常导入且不影响判定。
- [ ] R5：PRD 保留 `plan-q-1`/`plan-q-3` 可通过 `task-approve` 与 `task.approved-plan` 门禁；重复编号仍被拒。
- [ ] R6：保留 WIP 内容变化后 `task-resume` 返回 `WF_OK` 并给 `wip_changed` 事实；保留路径消失且未登记删除仍返回 `WF_WORKSPACE_UNRESOLVED`。
- [ ] R7：`run pause` → `run resume` 后当前任务 `paused=false`；单独 `task-pause` 的任务保持暂停；`--keep-task-paused` 保持原行为。
- [ ] R8：存在 undecided 不可核实证据时，`status --short` 的 `exits` 含 `restore_bytes` 与 `human_release`（当 `release_allowed` 为真）；`archive` 仍以 `WF_REVIEW_INVALID` 阻断；放行后行为不变。
- [ ] R9：pass 后采纳建议 + 记录 adoption + 重跑 Check → `archive` 的 C4 通过；未记录 adoption 的同场景仍被要求新轮；超出建议范围的改动即使记录 adoption 也被拒。
- [ ] R10：§1.1 两处措辞、`quick-reference` 验证范围行、五处副本一致；`validate-wf-docs.py` 的 known-drift 清单覆盖新退役话术。
- [ ] R11：T0/T1 全绿；`build-wf-release.py --verify --verify-token-parity`、`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh` 通过。
- [ ] R12：全新项目 T0/T2 全绿；`status` 不再出现 `legacy_handover`/`legacy_isolated`/`binding_rebound_from`/`slots_not_arrived`；第 19/20/23/24/25/26 项各有一条“旧形状被拒”的反例断言。
- [ ] R13（若采纳）：`enable`/`dep --op`/`confirm-executor --scope`/`--full`/`--slot`/`--report` 返回 `WF_USAGE_INVALID`；最小报告与 `assertion_ref` 路径不变；处置旧值被拒。

## Out of Scope（明确不做）

1. **Trellis 门禁改动**：阶段 A 的 P0-2 经复核为误报（`_declared_read_only` 已放行四个只读子命令），本次不动 `trellis.py`/`ALLOWED_COMMANDS`。
2. **实例任务的提交通道**（P2-12）：`stop` 拒实例对象与机制稿“不在 wf 内提供通道”的张力只登记，不在本任务改；需要单独人裁。
3. **保留的“兼容”面（不是旧版本兼容）**：`writer.json` 的维护回执（install/repair/uninstall 仍写、status 仍读）、已登记原因码（按 §30 只加 `retired`，不删表项）、`authorize.py` 的缺键合并（无法区分旧记录与损坏记录）、未知字段保留、`persist_pending` 恢复、锁标记复用、`--restore`（报告摘要恢复）、`--register-only`、`--envelope`、`redact_secrets`、`assertion_ref`。这些不属“旧版本兼容”，本任务不删。
4. **`control-flow.md` 合并、`task-curate` 人工面收敛、机制增殖准入规则、并行 spec 变更观察项**（P2-14/15/16）：属设计/观察面，另行裁决。
5. **P1-5 之外的暂停语义**：不新增暂停来源、不改 `stop` 的分组处置。
6. **不发布新版本**：版本号由人决定，本任务只改源码树。

## Open Questions

（无。R1–R13 的产品/范围决定已由用户确认；R13 是否纳入本任务由用户批准时决定；技术取舍见 `design.md`。）

## Technical Notes

- 版本：`docs/workflows/wf/README.md` 目标版本保持 `0.0.65`，本任务不 bump（版本由人发起）。
- 证据边界：review agent 日志 `zcode-2026-11-08.jsonl` 不存在，dogfood 事实以 4 份 Codex 会话与 `docs/workflows/wf/analysis/` 归档为据。
