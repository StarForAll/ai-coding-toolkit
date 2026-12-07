# wf 减法与契约收敛：显式对象、审查最小协议、纪律门降级

## Goal

让 wf 的日常使用回到设计稿 §1.1 的分工：AI 在已批准目标与范围内自主推进；机制只保留“可由明确输入稳定计算、且有明确消费点”的事实与门禁。具体交付是：移除强制的会话身份/启用/绑定门，收缩审查协议到三条机械核心，把不可验证的纪律降为指引，修复会造成假绿/覆盖/误导向的机械洞，并把规范文档重写为当前语义。复杂任务审查本身、检查有效性、范围/提交/归档的机械判定不削减。

## Background

阶段 A 已用当前源码复核四份 traffic_monitor 会话、仓库 dogfood 台账与设计稿。日志中的多数硬故障（generation、两轮上限、`task-rework` 缺失、旧绑定不能换对象、`.unipi`/`.gitignore` 阻断、`--help` 失败）已在 0.0.46 修掉；仍持续的是设计取向问题。详细证据与 file:line 见 [phase-a-findings](./research/phase-a-findings.md)。

证据缺口（如实登记）：`/tmp/wf-find-a.md`、`/tmp/wf-find-b.md`、`~/.zcode/cli/log/zcode-2026-11-08.jsonl` 本机不存在；仓库台账也登记了同一缺口。因此本任务不把两份 agent 报告当权威结论，只作交叉线索。

## Requirements

- **R1 显式对象，去掉强制身份/启用门**：写命令以显式 `--task <id>` 为主路径；不再要求先 `enable` 才能工作；会话绑定最多保留为非权威、可丢弃的“最近对象”提示；“不同聊天干不同事”时不共享默认指针。保留 `.wf-lock` 仅用于记录文件原子写。
- **R2 审查最小协议**：复杂任务保留“异种 reviewer、报告锚定当前 Check、未关闭 blocking 不得 pass”三条机械核心；报告/主会话复核/材料身份/单 reviewer 接受/外发授权收敛为最小形态；复杂任务审查本身与 charter T4 的审查强度不降低。
- **R3 纪律门降级**：spec“本会话读全”从阻断改为事实/指引；内部双轴审查对轻量任务改为指引（复杂/行为变更仍要求）；已批准触碰面内的规则文件（`.gitignore`/`pyproject.toml` 等）不再要求额外的 K6 文件；`authorize` 记录收敛为任务记录中的一个最小条目。
- **R4 机械洞修复**：目录型 `input_refs` 明确拒绝并给“列文件”出口；草稿落点不再共用易撞路径；旧 `handover` 只作事实不抢占 `next`；删除 `identity_path` 死键；Trellis 残留块在人确认“仅残留”时降为 warning；可选 per-verification timeout。
- **R5 规范面重写**：设计稿/机制稿/实现稿/索引按当前语义重写，删除“全局退役提示 + 正文仍写旧机制”的双口径；同批更新 `wf help`、13 个 skill、quick-reference；不新增 skill 或层级。
- **R6 维护面/锁收敛（可后置）**：维护写者由 state/generation/holder 收敛为“维护标记 + `.wf-lock` + `maintenance.jsonl` 回执”；锁生命周期去掉“必须人工清理”的常驻步骤。该条不阻塞 R1–R5。

## Acceptance Criteria

- [ ] **A1 双会话同终端各做不同任务**：两个会话各自 `task-new`/推进不同任务，写命令带显式 `--task`；不出现串对象；不需要为新对象另开终端或 `enable`。
- [ ] **A2 新聊天接续旧任务**：`status --task <id>`/`task-resume` 可继续；旧 `session-bindings`/`activation` 只作历史读取，不影响判定；没有绑定也能完成全流程。
- [ ] **A3 轻量任务不再为纪律文件停**：Plan→Check→Finish 不因“本会话未读 spec”或“未交双轴 notes 文件”而阻断；复杂任务仍要求外部审查，行为变更仍有双轴结论。
- [ ] **A4 复杂任务一次审查可走通**：一个异种 reviewer 报告即可产生判定（两个 reviewer 仍支持）；报告只需最小头 + findings；blocking 逐条关闭；材料从同一 Check 重出不失效；单 reviewer/外发/覆盖缺口只需一次人签。
- [ ] **A5 K6 只对真正越界/不可逆动作要人签**：已批准触碰面内的规则文件不再要额外授权；越面修改、删除、外发仍有人签；`authorize` 记录只含 action/paths/content_digest/quote/at。
- [ ] **A6 机械洞有正反例**：目录 `input_refs` 被拒；两个任务草稿不互相覆盖；旧 handover 不影响 `next`；`identity_path` 删除后旧配置不报错；Trellis 残留确认后可启用；同一场景的允许/拒绝断言成对。
- [ ] **A7 文档与实现一致**：`validate-wf-design.py` 全绿且覆盖率达标；`check-doc-refs.py`、`validate-skills.sh`、`build-wf-release.py --verify` 通过；`scripts/tests` 与 `scripts/tests/wf_runtime/full/run_all.sh --full` 通过；无新增 skill/层级；规范面不再出现“退役机制仍写成当前规则”的段落。

## Out of Scope

- 删除复杂任务审查、降低审查面或取消人判（charter T4）；只允许等效替换。
- 重做用户工作流定义/实例编排（`run`/`definition`）；四份 dogfood 未使用，是否删除属 charter T2 的范围决策，另立任务。
- 发行版本号、tag、release 流程；版本只由人主动推进。
- 未获用户同意前的提交、推送、归档。
- `writer.json` 维护面简化（R6）可以在 R1–R5 之后单独做；不与日常路径改动混批。

## Constraints and Risks

- **Charter 约束**：T2 把“会话绑定”列为“单任务执行可控”的能力项；R1 是等效替换（显式 `--task` + 任务记录 + `status` 列表），但删除/替换绑定语义需要人按 T7.3 明确裁决，不能作为悄悄的实现细节。
- **T4 约束**：复杂任务审查是闭环不可削减项；R2 只收缩形制，不降低审查面/人判/失败出口。
- **兼容**：旧 `session-bindings`、`writer.json`、`activation`、`identity_path`、旧报告格式至少可读；不静默改写历史记录。删除字段前先全域 `grep`（见 `wf-delivery-discipline` §17）。
- **测试面**：`scripts/tests` 约 1900+ 用例，身份/审查相关夹具多；按子阶段逐个改契约，不一次性重写测试。
- **文档闸门**：设计稿/索引/机制稿必须同批改；改完跑 `validate-wf-design.py`，并按 `wf-design-revision-gate` 做词面/语义双列回扫。
- **不新增层级**：所有指引落在既有 skill/流程文档/help；不新建 `wf-judging` 类 skill。

## Open Questions

无阻塞项。实施按“子阶段独立可验证”推进；子阶段的拆分是实施选择，不改变上述需求与验收。任何阶段若需要改变 R1–R5 的产品语义，回到本 PRD 重新确认。
