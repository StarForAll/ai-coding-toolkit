# 设计：r1 修正

## 边界

- 只改 `docs/workflows/wf/payload/lib/wflib/{lock,session,writer,cli,tasks,check}.py`、对应测试、机制稿 §4.2 一行、`analysis/` 台账。
- 不改码表取值、记录 schema 字段、命令参数形状。

## R1 stat 解析单一实现

- 根因：`lock.proc_state` 把 `/proc/<pid>/stat` 整行按空白切分，comm 含空格时第 22 字段错位；`session.Probe.stat_of` 从最后一个 `)` 之后切分（正确）。授予用后者、探测用前者，同一进程两次读数不同。
- 落点：`lock.py` 新增唯一解析函数（返回 comm/state/ppid/session/tty_nr/start），`proc_state` 与 `session.Probe.stat_of` 都消费它；`proc_state` 保留 gone/unknown 语义。
- 影响面：`probe_holder`（session_anchor 分支与 process 分支）、`verify_holder`、`holder_mark` 写读；均为同一事实。

## R2 人签项 id 唯一

- 根因：`plan.acceptance`（空 verification_ids）与 `plan.verifications`（manual）两个命名空间允许同 id；`_manual_command` 与 `_acceptance_results` 都按 id 整词匹配决定，一条决定同时满足两处。
- 落点：
  - `tasks.validate_plan_block` 增判据：空 verification_ids 的验收项 id 不得等于任一 manual 验证 id（argv 验证不消费决定，不在此列）。
  - `check.py` 在消费决定前用同一判据（`tasks.ambiguous_human_ids(plan)`）识别遗留计划，直接 `WF_SEMANTIC_DECISION`（facts 给冲突 id 与 `task-replan` 出口），不消费决定、不判 pass。
- 为什么不是「一条决定只消费一次」：那样第二条同名项永远拿不到可区分 subject，形成死路；歧义在计划层，应在批准期拒绝。

## R3 返工重试不复活归档 R

- 根因：重试分支 `_pending_rework` 只找未归档 R，缺失即按固定 id 重建并发布；已归档 R 不在其视野。
- 落点：`cmd_task_rework` 重试分支先 `locate_task_dirs(root, rework_id)`；若唯一命中在归档区，取该记录、跳过发布，继续补 T 的 prerequisites/suspended/handover/action done。命中活动区仍按原逻辑续做；双命中由 `task_dir` 的重复诊断报出，不静默选一个。

## R4 交接接收登记存活事实

- 根因：`writer.acquire` 把 `process_fact` 落成 `holder.session_anchor`/`holder.process`；`handover_accept` 重建 holder 时没做同一步，CLI 也没传。
- 落点：`writer.py` 抽 `_attach_probe(holder, process_fact)` 单一实现，`acquire` 与 `handover_accept` 共用；`cli._handover_accept` 传 `writer_mod.process_fact()`。
- 影响面：`probe_holder` 的 session_anchor 分支、`dead_holder_reset`、`status` 的 holder 投影。

## R5 文档同步

- 机制稿 §4.2 `recover` 行 `holder.process 判定` 改为与 §4.1 一致的执行边界锚口径（A 档，纯同步）。

## 回滚

每项独立成 commit 级改动；R1/R4 同属 writer 探测面，回滚时一起回；R2/R3 互不依赖。
