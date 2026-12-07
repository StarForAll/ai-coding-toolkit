# S1：wf 显式对象（去掉强制身份/启用/绑定门）

## Goal

让 wf 的日常写命令以显式 `--task <id>` 为唯一对象选择；不再要求先 `enable`；旧 `enable`/`bind`/activation/session-bindings 只作兼容/提示，不参与判定。保留 `.wf-lock` 仅用于记录原子写。S1 先交付可运行的“无 enable + 显式 --task”契约（S1a），再清理身份机器（S1b）。

## Requirements

- **R1 显式对象**：写命令缺 `--task` 时不再从绑定补默认，直接 `WF_USAGE_INVALID` 并给 `status` 出口；带 `--task` 时可在没有 `enable`/binding 的会话中执行。
- **R2 task-new 无启用可用**：`task-new` 不需要 `enable`；返回新任务 id；不依赖共享默认指针。后续命令由 AI 携带 `--task`。
- **R3 enable 可选**：`enable` 保留为兼容 doctor/启用登记，但不作为任何写命令的前置；无 activation 的会话用 stateless session 继续。
- **R4 绑定/activation 只作提示/事实**：`bind` 可写非权威提示；旧 `session-bindings`/activation 只读；`inflight_reuse` 不再要求默认 `--task` 之外的写入门禁（S1a 先让显式 `--task` 路径不受它影响）。
- **R5 技能/流程/测试同步**：`wf-start`/`wf-continue`/`wf-finish`/`session-flow`/`quick-reference` 改为“显式 --task，enable 可选”；新增允许/拒绝断言；旧 `enable` 测试改为兼容测试。

## Acceptance Criteria

- [ ] A1 全新项目无 `enable`：`task-new` 成功并返回 id；随后 `task-approve --task <id>`、`task-start --task <id>` 可执行。
- [ ] A2 写命令缺 `--task`：`task-approve`/`task-start`/`task-check`/`archive` 报 `WF_USAGE_INVALID`，`exits` 指向 `status` 列活动任务；不带默认绑定的隐式对象。
- [ ] A3 同一终端两个不同任务：各自用显式 `--task`，互不串对象；`status` 不带 `--task` 能列出两个活动任务。
- [ ] A4 旧兼容：先 `enable`/`bind` 的旧流程仍可运行；旧 activation 缺失/过期不阻断带 `--task` 的写命令；旧 `session-bindings` 只读。
- [ ] A5 `bind` 只影响提示，不影响任何门禁/写入判定；`enable --new-session` 返回退役提示或兼容行为，不成为新要求。
- [ ] A6 相关测试通过；skill/流程文档不再写“必须 enable 才能工作”。

## Out of Scope

- **S1b（独立 child）**：删除 `session.py`/`identity_store.py`/anchors/attachments/host-map/`inflight_reuse` 代码与旧身份测试。S1a 先交付“显式对象 + 无 enable”的可运行契约；S1b 是清理，行为契约不变，单独验证（涉及 913 行与大量夹具，避免与契约改动混批）。
- 审查协议（S2）、spec/K6/内部审查（S3）、规范面全量重写（S4）。
- 新旧任务的 `run` 实例绑定语义；实例仍按现有方式，S1b 再统一。

## Risks

- 现有测试大量依赖 `enable`/binding；先加 stateless 允许断言，再逐条改写 `WF_NOT_ENABLED` 期望。
- `task-new` 在无 session 下需要合成 project key 写 pending intent；若两个会话并发 `task-new`，`.wf-lock` 串行化，pending intent 可能互相覆盖——S1a 先接受，S1b 改为任务级 action id。
- 旧 `enable` 仍写 attachment；不影响显式 `--task` 路径。
