# wf dogfood 审查修正：控制流、锚点与 §1.1

## Goal

依据 traffic_monitor dogfood 与两份当前源码审查报告，修复 wf 控制流的真实缺陷，并把「机制能稳定计算」的环节收回机制；语义判断仍留在 AI/人的判据位。同步校准设计稿 §1.1 与相关 skill 的指引，使 AI 在授权内保持最大自主性，而不是被补丁式规则层层限制。

## Background / Confirmed Facts

本轮输入：四份 traffic_monitor dogfood 会话（`/home/xzc/.codex/sessions/2026/11/08/` 下 16:12、17:00、17:10、17:16 四份 jsonl）、两份外部审查报告（a/b，正文已随用户消息给出）。`/tmp/wf-find-a.md`、`/tmp/wf-find-b.md`、`/tmp/traffic_monitor_*.md` 与 `~/.zcode/cli/log/zcode-2026-11-08.jsonl` 在本机不存在，属证据缺口；本轮以可读的原始 jsonl + 当前源码 + 仓库记录为准，不把缺失文件的内容当作已核实事实。

经当前源码逐条核对，以下为**成立**的控制流/一致性问题：

1. **步骤级略过没有消费 `skip.decision_point`**（`runs.py:2964-3005`）。`_human_answer` 按步骤 id 匹配；定义要求略过由 `skip.decision_point` 指向的人判点决定。按判点作答会被拒，按步骤 id 写一条 `skip` 则可通过，即使同批决定明确回答“必须执行”。动作级 `waived` 已按判点选项校验（`check.py:2460-2535`），步骤级与动作级口径分叉。
2. **人判步骤可在其引用产物缺失时完成**（`runs.py:3007-3025`）。`_require_upstream_outputs` 只在建任务分支调用（`runs.py:3046` 附近），human 步骤先返回 satisfied，不核 `from: step` 的输入产物是否真实存在。文件是否齐备是机械事实，预览是否合格才是人的判断。
3. **Check 锚点未覆盖验证声明的本地输入内容**（`check.py:173-257`、`check.py:84-120`、`gates.py:621`）。`assertions_digest` 只记录 `input_refs` 的声明形状，不记录 `from: project` 输入文件的当前字节；交付集外的 fixture 改变后 `check_anchor`/`content_digest` 不变，归档仍可消费旧 Check。
4. **`object_digest=run:<id>` 的答复形态被公开加载器拒绝**（`cli.py:3272-3278` vs `runs.py:2744-2755`、机制稿 §7.3）。`_decision_bound_to_run` 明确接受该形态，`_load_decision` 只接受 `sha256:` 或空值，实际命令收不到机制稿承诺的答复。
5. **`wf-review` 对单 reviewer 接受的复用条件写漏 `plan_version`**（`wf-review/SKILL.md:14`）。实现 `review.reusable_single_acceptance` 要求同任务、同提交范围且同 `plan_version`；skill 只写“同任务且提交范围未变”，replan 后旧接受会被误读为可复用。
6. **`wf-start` 未在选择对象之前显式给出“只启用/只读调查”出口**（`wf-start/SKILL.md:24-32`）。设计允许未绑定会话停在只启用或只读；skill 的正常分支直接引导建任务/接入/实例，只读调查容易被推向建任务。
7. **设计稿 §1.1 的两处指引需要校准**：①阻断的作用域没有成句——阻断应约束受影响的对象/动作，未受影响的已授权工作仍可继续（写权/身份/范围越界这类全局前提除外）；②“机制核决定”应写明核对象、适用版本、来源形制、允许取值与“决定是否被真正消费”，而不是只核字段齐全。现有 §1.1 的默认规则、判据句、两条护栏总体准确，问题在边界句缺失与一处 skill 文本漂移，不是原则方向错误。

以下为**需人裁的设计取舍**，本轮不默认改动：

- 可略步骤的适用性是否从“创建时逐步骤表态”后移到“首次消费时由 `skip.decision_point` 决定”（创建时已表态且事实未变的决定可复用）。后移能消除“信息不足时被迫提前定案”，但会改 §5.7/§5.8 的创建输入契约。
- 发行保留只留最新 3 个 tag/release，而旧项目缺本地 `repair.py`/`uninstall.py` 时要从对应版本重取；版本被清理后恢复出口不可达。属发行运维边界，需单独立项或明确降级承诺。
- 外发确认不区分本地 headless reviewer 与云端 reviewer 的去向；当前 `export_scope` 只绑 task + 材料类集合。
- 复杂任务默认 1 实施 + 2 异种审查 CLI；单 reviewer + 人签残余风险接受已是显式降级路径，不因环境不足自动降级。
- 收工 WIP 单选、逐次提交授权、K6⑤ 仓库规则逐次确认，均为已登记人裁边界，本轮不改。

## §1.1 准确性判断（本轮结论）

- **准确的部分**：默认规则（授权内自主推进、人签封闭清单兜底）、判据句的两问（资格→后置条件）、两条护栏（可计算≠同一结论；指引写到收敛动作）、指引就地不成层、正面授权与负向禁令的分工，均与当前实现和 13 个 skill 的调用权登记一致。§1.1 的问题不是方向错误，而是两处边界句缺失和一处 skill 文本漂移。
- **需要修准的部分**：①阻断作用域没有成句——阻断应只约束受影响的对象/动作，未受影响的已授权工作可继续（写权/身份/范围越界等全局前提除外）；②“机制核决定”应写明核对象、适用版本、来源形制、允许取值与是否被真正消费；③`wf-review` 把单 reviewer 接受写成“同提交范围即可复用”，实现要求同任务、同提交范围且同 `plan_version`。
- **保留的张力（不改）**：主会话五轴复核的结构前置、复杂任务三 CLI 默认、收工 WIP 单选、逐次提交授权、K6⑤ 逐次确认，均是已登记人裁边界；其中五轴表单已登记 dogfood 观察项，等数据再收缩，不在本轮凭报告改。
- **结论**：§1.1 的 AI 指导要点整体准确；本轮修正的是边界句、消费语义与一处 skill 漂移，不是推翻原则。

## Requirements

### R1 步骤级略过与动作级共用同一判点语义

- `run advance` 处理可略步骤时，按 `skip.decision_point` 找到该步骤声明的人判点，而不是按步骤 id 找通用答复。
- 答复必须绑定本实例；判点必须声明 `choices`（≥2）；首项为“允许略过”。答复取首项才记 `skipped`，取其他项时不得静默记 skipped。
- 创建输入声明 `skipped` 但同批判点答复为“必须执行”时，两条事实冲突，阻断并给出口；不得让任一侧静默覆盖另一侧。
- 保留必需步骤不可略过的既有判据；步骤级与动作级使用同一套“判点 + 选项”规则。

### R1b 可略步骤的适用性后移到首次消费

- 创建输入 `steps` 只承载**人已明确表态**的步骤：必需步骤默认适用（可省略声明），可略步骤可声明 `applicable` 或 `skipped`，也可省略。
- 省略的可略步骤在实例记录中为 `deferred`；`run advance` 首次到达该步骤时，要求 `skip.decision_point` 的人判答复：首项记 `skipped`，其他选项按“执行”推进。
- 创建时已声明 `applicable`/`skipped` 且事实未变的决定直接复用，不重复索取；声明 `skipped` 但同批判点答复为“执行”时按 R1 阻断。
- 被执行的可略步骤，其 `skip.decision_point` 不再作为任务级 `human_points` 重复索取——该判点是实例级“做不做”的控制决定，已在推进时消费；步骤内其他 `human_points` 仍按任务契约核对。
- 必需步骤始终由机制锁定为适用，创建输入不能把它声明成 `skipped`。

### R2 人判步骤先核引用产物

- human 步骤在消费答复、写 satisfied 之前，按 `_require_upstream_outputs` 的同一实现核对 `from: step` 输入：上游结果合法、产物声明存在、文件当前真实落盘。
- 产物缺失返回 `WF_DEPENDENCY_UNMET`（或既有依赖码），给出“先产出/恢复该路径”的出口；不得先记录 satisfied 再让下游发现缺件。
- 可略步骤被略过时不消费输入，不因输入缺失阻断；这与现有“可略动作的输入不是建任务前置”同口径。

### R3 Check 锚点覆盖验证声明的本地输入内容

- 在检查锚点中增加验证输入的内容身份：收集 `plan.verifications[].input_refs` 中可安全读取的本地 `from: project` 路径（以及实例 `from: input` 且解析为项目内路径的值），按现有内容指纹口径记录 `{path, digest, cause, reason}`。
- 该身份进入 `check_anchor`（新增锚点键），使 fixture/输入文件在 Check 后变化时旧 pass 失效；`check.parts` 同步保存，失配时可归因。
- 不把 secret_ref、项目外路径、不可读内容当输入内容；不可读/缺失按既有三态归因，不静默折 None。
- 这是锚点键集合的一次性扩展：升级后旧 Check 需重跑（与 `control_plane_digest` 同类），在机制稿与设计稿登记。

### R4 统一 run 决定的答复契约

- `_load_decision` 接受 `object_digest=run:<run-id>`（run 作用域的决定形态），与 `_decision_bound_to_run` 和机制稿 §7.3 一致；其他命令仍按各自语义拒绝不匹配的摘要。
- `wf help run` 的 `--decision` 说明改为 `subject` 含本实例 id 或 `object_digest=run:<id>`，不再写“当前定义摘要”。
- 回归测试必须穿过公开入口的加载器，而不是只测 `_decision_bound_to_run` 纯函数。

### R5 校准 §1.1 与 skill 指引

- 设计稿 §1.1 的默认规则补一句阻断作用域：阻断只约束受影响的对象/动作；写权、身份、范围越界等全局前提不在此列。
- §1.1 的强度/决定消费表述补一句：机制核对决定的对象、适用版本、来源形制、允许取值与是否被消费；不代替人/AI 判断内容。
- `wf-review` 单 reviewer 接受复用条件补 `plan_version`，与 `repro`/`review.py` 同口径。
- `wf-start` 在未绑定分支显式给出“只启用、不建对象/只读调查”出口，放在选择任务之前。
- 不新增 skill、不新增指引层；判断仍写在消费它的步骤。

### R6 验证与交付

- 每个修复至少一条正例与一条负例；负例必须能证明旧实现会失败（回退注入或等价断言）。
- 设计稿/机制稿/索引/help/skill 同批同步；运行 `validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh` 与 T0。
- 不修改已登记的人裁边界；不提交、不推送、不归档，直到用户明确同意收尾。

## Acceptance Criteria

- [x] 按 `skip.decision_point` 作答首选项可略过；按步骤 id 作答不再被当作略过；判点答“必须执行”时创建输入 `skipped` 被阻断。
- [x] 创建输入省略可略步骤时不报“必须逐步骤声明”；首次推进要求判点答复，首项略过、其他项执行；已声明的 `applicable`/`skipped` 不重复索取。
- [x] human 步骤引用上游产物缺失时 `run advance` 阻断且不写 satisfied；产物恢复后可推进。
- [x] 交付集外 `input_refs` 项目文件变化后，旧 Check 在归档/`check_validity` 处报 `WF_CHECK_STALE`；未变化时旧 Check 仍有效。
- [x] `object_digest=run:<id>` 的决定文件能通过公开入口加载并绑定本实例；`wf help run` 与机制稿 §7.3 同口径。
- [x] `wf-review` 的复用条件含 `plan_version`；`wf-start` 有只读调查出口；§1.1 两处边界句落盘。
- [x] T0 全绿；设计闸门、doc-refs、skills 校验通过；改动文件与验收映射在 `implement.md` 中逐项登记。
- [x] 未提交任何改动；收尾动作等待用户明确同意。

## Out of Scope

- 不改变复杂任务三 CLI 默认、单 reviewer 降级路径、收工 WIP 单选、逐次提交授权、K6⑤ 仓库规则确认等已登记人裁边界。
- 不改变 `validate_main_review` 的结构前置（设计稿已登记 dogfood 观察项，等数据再收缩）。
- 不新增 MCP/外部服务依赖；不改目标项目数据。
- 不处理发行清理/旧版本恢复的运维策略，除非用户在范围问题中明确纳入。

## Open Questions

- 无阻塞问题。范围已由用户确认：可略步骤的适用性本轮后移到首次消费时由判点决定（见 R1b）。
