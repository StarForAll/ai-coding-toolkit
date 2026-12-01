# wf 控制流框架修正（r1）

## 目标

修掉 r1 审查报告与上一份审查（报告文件缺失，结论从会话痕迹恢复）指出的核心缺陷，并补上本轮走查发现的同类问题；每条缺陷在正确的层修复、带可区分断言，台账落本目录 `ledger.md`。整批能否停由人决定，本轮只宣布本台账是否闭合。

## 背景与材料

- 判据：`docs/workflows/wf-framework-mechanism.md`、设计稿、宪章；实现事实以当前源码树为准。
- 材料缺口：`/tmp/wf-review-r1-*.md` 两份报告文件在本机均不存在（/tmp 为一次性目录）。r1 报告结论从 `~/.codex/sessions/2026/12/01/rollout-2026-12-01T17-52-34-*.jsonl` 恢复（R1-01/02/03）；更早一份报告（handover 存活事实缺口）从 `rollout-2026-12-01T11-26-42-*.jsonl` 恢复。两条通道都只拿到结论与复现线索，完整报告正文（未覆盖面、§1.1 逐条表）不可得，按缺口处理。
- 基线：`run_all.sh --full` 通过（59 套件 / 5 流程 / 99 repro，fail=0、GATE-OK，run `1796121026044-8-0964866eea07`）。
- 现场走查：在 `tmp/wf-r1-probe`（dev 部署）走通 enable → initialize → baseline-apply → Check → archive → ordinary 任务 → 实例 create/advance/task/archive/finish；未发现新的 blocking，只登记两条体验/边界观察。

## 需求

- **R1（blocking，R1-01）** 活着的写权持有者被误判为 PID 已复用：`/proc/<pid>/stat` 的两处解析不一致（comm 含空格时整行切分错位），授予与探测读到不同字段；修复后活边界探测为 alive，取权不写复位回执。
- **R2（blocking，R1-02）** 一份人工决定同时通过同名的手工验证项与直接验收项：计划允许验收 id 与 manual 验证 id 相同，决定按 id 整词匹配两处；修复后该形状在批准期被拒，历史遗留计划在 Check 期 fail-closed 并给回 Plan 出口。
- **R3（blocking，R1-03）** 返工重试把已归档的 R 重建为同 id 活动任务：重试分支只认"未归档 R"，缺失时按固定 id 重新发布，造成同 id 双记录、`task_dir` 报重复、复评卡死；修复后重试识别已归档 R、只补完 T 侧事实、不重建。
- **R4（blocking，上一份审查）** `writer-handover accept` 不保存接收方存活事实：接收后 holder 无 `session_anchor`/`process`，接收方崩溃只能人工 repair；修复后接收与 acquire 共用同一登记点，判活/判死链路一致。
- **R5（A 档同步）** 机制稿 §4.2 `recover` 行仍写 `holder.process 判定`，与 §4.1 已改的执行边界锚口径不一致；同批同步。

## 验收标准

- R1：进程名含空格时 `lock.proc_state` 与 `session.Probe.stat_of` 对同一 pid 给出相同 start；活会话锚探测 alive；真退出/PID 复用/不可判三态不变。
- R2：`validate_plan_block` 拒绝「空 verification_ids 的验收 id == manual 验证 id」；`_acceptance_results` 对遗留冲突计划不消费决定、给 `task-replan` 出口；原有 manual/直接验收通过路径不变。
- R3：重试后无同 id 双记录（`task_dir` 不抛重复），T 的 prerequisites/action 补完，归档 R 原样保留。
- R4：`handover_accept(process_fact=...)` 后 holder 含 `session_anchor`；探测 alive；接收方消失后可 `dead_holder_reset`；CLI 接收路径传真实存活事实。
- R5：`validate-wf-design.py`、`check-doc-refs.py`、`wf-protocol-docs.py --check` 通过。
- 全量：改动触及 `wflib` 公共函数与机制稿，收口跑 `run_all.sh --full`。

## 不做项

- 不 bump 版本、不重建发行树、不打 tag、不改 `.trellis/` 运行态。
- 不 commit / 不 push / 不归档（等人同意）。
- 审查的体验类 suggestion（`wf-start` 交接四步转抄、`wf-start` 上下文偏大）不改，登记观察。

## 待决问题

无阻塞项。R2 的「计划期拒绝同名 id」按 D 档实现修正处理（契约要求人签项可按 id 唯一识别，计划不应允许两处同名），如审查方认为属契约变更，另行提出。
