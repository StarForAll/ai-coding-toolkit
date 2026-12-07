# wf 维护面与锁收敛（S5）：维护标记 + 锁生命周期

## Goal

按父任务 PRD R6 单独一批，把维护写者从 `.wf/writer.json` 的 `state/generation/holder/checkpoint` 收敛为「`.wf/.runtime/maintenance.json` 维护标记 + `.wf-lock` + `.wf/install/maintenance.jsonl` 回执」，让 install/repair/uninstall 共用同一维护入口，并去掉锁文件“必须人工清理”的常驻步骤。本任务不改业务写入路径，不阻塞父任务 R1–R5。

## Background

当前维护面的事实：

- `install.py` 在锁内把 `writer.json` 置 `held`、递增 `generation`、写 `holder/checkpoint`，成功后置 `idle` 并把回执追加到 `maintenance_results`；失败走 `maintenance_abort` 写 `recovering`。
- `repair.py` 的 `dispose` 直接改 `writer.json` 的 `maintenance_results`；修复复位时把 `writer` 置 `idle` 并递增代次。
- `uninstall.py` 同样 acquire/release `writer.json`，回执写 `maintenance_results`。
- `wflib/maintenance.py` 只是 `.wf/install/maintenance.jsonl` 的追加/解析/查找；`writer.json` 仍是维护持有与代次的唯一承载。
- `.wf-lock` 固定在项目根，卸载不删除；锁异常时的出口文案仍要求“人工核实后删除该文件”。

父任务已把业务写入的写权/代次退役；维护面是最后一处仍消费 `generation/holder/checkpoint` 的路径。

## Requirements

- **R1 维护标记**：新增 `.wf/.runtime/maintenance.json`，字段固定为 `{schema_version, operation, kind, preview_digest, head_before, scope, started_at, pid, boot_id, status}`；不再写 `generation`/`preview`/`checkpoint` 到 `writer.json`。
- **R2 单一入口**：install/repair/uninstall 的 acquire/release/中断判定走同一实现（三入口各自自包含，允许复制但必须有源块一致性测试）；`writer.json` 的维护字段只读兼容。
- **R3 回执**：`.wf/install/maintenance.jsonl` 仍是提交层回执（append-only，含 operation/preview_digest/head_before/changes/at）；`maintenance.json` 只作运行态标记，不承担持久证据。
- **R4 中断与并发**：标记存在且进程已消失 ⇒ 报 `maintenance_pending` 事实，给出“按原 operation 续做 / 终止并保留现场”两个出口，不自动清理、不当空闲；第二个维护入口看到活动标记 ⇒ `WF_WRITER_BUSY`，不排队、不接管。
- **R5 锁生命周期**：`.wf-lock` 路径不变；uninstall 在确认无活动维护标记且无持锁进程后可以删除锁文件；错误文案与文档去掉“必须人工清理”的常驻步骤。锁缺失/损坏/被占用三态各有明确事实与出口。
- **R6 兼容**：旧 `writer.json`（含 `state/generation/holder/checkpoint/maintenance_results`）只读；旧记录里的未结维护组仍可预览/处置；不迁移、不改写历史。
- **R7 测试**：维护中断恢复、并发安装（第二个入口被拒）、锁三态（缺失/损坏/持有）、卸载保留 WIP、回执与标记的一致性。

## Acceptance Criteria

- [ ] **A1 标记唯一**：一次维护只有一个 `.wf/.runtime/maintenance.json`；成功后删除；失败/中断保留并可读。
- [ ] **A2 无代次**：新维护路径不再读写 `generation`/`checkpoint`；`writer.json` 的旧字段只读，不阻断。
- [ ] **A3 中断可恢复**：进程消失后重入得到 `maintenance_pending` 与 operation/preview 事实；续做只补未完成步骤，终止保留现场。
- [ ] **A4 并发拒绝**：第二个 install/repair/uninstall 在标记活动时被拒，facts 给出持有 operation 与出口。
- [ ] **A5 锁三态**：缺失=按缺锁处理；损坏=明确出口（不猜）；被占用=等待/超时事实。uninstall 可在确认无进程后删除锁，文档不再要求人工清理。
- [ ] **A6 旧记录兼容**：旧 `writer.json` 的维护组可预览/处置；旧 `recovery` 状态不被新路径改写。
- [ ] **A7 验证**：`scripts/tests` 与 `wf_runtime/full/run_all.sh --full` 通过；设计稿/机制稿/实现稿/索引同批更新，`validate-wf-design.py`、`check-doc-refs.py`、`validate-skills.sh` 通过。

## Out of Scope

- 业务写入的锁/幂等（父任务已完成）。
- 审查、任务状态、spec、对象选择。
- 发行版本号/tag/release 流程。
- 删除旧 `writer.json` 或迁移历史记录。

## Constraints and Risks

- **自包含入口**：`install.py` 在目标项目还没有 `.wf/bin/` 时运行，不能导入 wflib；三入口必须各自可用，允许复制但要有源块一致性测试（参照 `--verify-token-parity`）。
- **中断语义**：标记存在但进程已死时，不能按 PID 消失直接当空闲；必须区分“可续做”和“需人处置”。
- **锁删除**：删除 `.wf-lock` 会让旧持有者与新进程锁不同文件；只有在确认无活动维护标记且无持锁进程时才允许，且要留事实。
- **旧 writer 记录**：`maintenance_results` 仍是旧回执的读取面；新回执写 journal，读端要合并两者去重（按 operation）。
- **测试面**：install/repair/uninstall 的夹具多，先加新契约的正反例，再改旧断言。

## Open Questions

- 无阻塞项。若实现中发现“删除锁文件”无法安全判定无进程，则退化为“uninstall 只报告锁存在并给出口”，并在文档登记为显式边界。
