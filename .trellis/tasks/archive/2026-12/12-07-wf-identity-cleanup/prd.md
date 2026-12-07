# wf 身份机器清理（S1b）

## Goal

在 S1a 的显式对象契约之上，删除 wf 的会话身份机器：不再用宿主/自动身份、anchors、attachments、host-map、session-bindings 或 `inflight_reuse` 决定对象与写入；`enable` 只作 doctor，`bind` 只写非权威提示；`.wf-lock` 仅保护记录原子写。行为契约与 S1a 相同：写命令带 `--task`/`--run`，读命令可列活动任务。

## Requirements

- **R1 删除身份解析**：`Context.session()` 只保留 stateless 对象会话与显式信封的旧身份面（`definition`/`run`/`review-context`）；删除 `auto_session`、anchors、host-map、`inflight_reuse` 解析与相关原因码分支。
- **R2 删除身份存储**：删除 `identity_store.py` 及 anchors/attachments/host-map/routes 的写入与读取；旧文件可只读为 `legacy_*` 事实，但不再参与判定。
- **R3 enable 只作 doctor**：`enable` 检查安装/Trellis/Git/平台并回显事实，不写 activation、不写附件、不阻断写命令；`--new-session` 明确退役。
- **R4 bind 只作提示**：`bind` 只写 `.wf/.runtime/last-object`（可丢弃、非权威），不再写 `session-bindings`、不再成为对象选择/写入前置；旧绑定只读为历史事实。
- **R5 任务级动作身份**：原先依赖 session 侧车的 `task-new`/`task-start` 中断意图改为任务记录 action id；重入按任务记录恢复，不按会话 key。
- **R6 审查槽位身份**：`review-context`/`review-import` 的 claim 由 `(task, round, agent)` 与 `.wf-lock` 承担；报告文件名仍承载 agent，不依赖 session key。
- **R7 测试与文档**：删除/改写身份相关测试；新增“无 enable、两会话显式任务、旧 identity 文件只读、bind 提示不阻断”的断言；skill/流程不再写身份前置。

## Acceptance Criteria

- [x] A1 `grep -R "identity_store\|host-session-map\|inflight_reuse\|attachments" payload/lib` 只剩旧记录读取说明或为空；`identity_store.py` 不存在。
- [x] A2 无 `enable`、无旧绑定：`task-new` → `task-approve --task` → `task-start --task` 全绿；两个会话各自显式任务互不串。
- [x] A3 `enable` 不写 activation/附件；`bind` 只更新 `.wf/.runtime/last-object`，不写 `session-bindings`；旧文件存在时只作 `legacy_binding` 事实。
- [x] A4 `status` 无 `--task` 列活动任务；`status --task` 显示任务事实；不再输出 `host_mapping`/`identity_source` 作为判定依据。
- [x] A5 审查 claim 按 `(task,round,agent)` 隔离：同一 agent 同轮不可重复起报告，不同 agent 可并行；换会话不改变 claim。
- [x] A6 全量 `run_all.sh --full` 与 `scripts/tests` 通过；删除的旧身份测试有对应新契约断言，不以 skip 代替。

## Out of Scope

- S2 审查最小协议（报告 schema/materials/main-review 简化）。
- S3 纪律门降级与机械洞。
- S4 规范面全量重写。
- S5 维护/锁的进一步收敛（`.wf-lock` 本阶段保持现状）。
