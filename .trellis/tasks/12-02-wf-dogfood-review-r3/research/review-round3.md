# 第三轮外部审查（a/b 两组）的复核与修正

基线：r3 第一、二轮修正之后的工作树（未提交）。输入：外部 agent 第 3 次分析（a 组 3 条 + b 组 3 条）。

## 1. 逐条判定

| 条目 | 判定 | 依据 / 处理 |
|---|---|---|
| a.1 `failing_runs` 缺少 reviewer 阅读指引 | **成立** | `wf-review/SKILL.md` 步骤 2 只描述 `logs[]`，新材料键没有任何一处告诉 reviewer 它是什么、能否据其判断。已补：说明它是开发期失败运行的脱敏摘要行，不是当前 Check 证据，缺失表示没有失败运行 |
| a.2 归档预检复用 `WF_DEPENDENCY_UNMET` | **成立** | 该码语义是「必要前置未正常完成」，`wf-continue` 的实例表把它路由到「先去推进前置任务」——产物缺失会被导向错误收敛。新增 `WF_OUTPUT_MISSING`（blocked），归档预检与 `run advance` 改用该码，码表与技能路由同批登记 |
| a.3 缺「提交前只读校验」复核文件 | **不采纳** | `validate_main_review` 的上下文（discovery、assertion 索引、轮次门禁、已导入报告与 open blocking）是在 `decide` 内部组装的；再开一个只读入口等于复制这套组装，形成第二实现路径，与「同一判定一处实现」冲突。b.3 的 `report_axes` 已把「读报告」交给入口，剩余成本是一次带精确 facts 的重交 |
| b.1 产物没有持久化与检查闭环 | **成立（高）** | 产物在 `.wf/workflow-runs/**`（控制记录），不进 `delivery_set`/`content_digest`/Check 锚点；`run finish` 记录组只含记录、快照与准备记录。已修：`content_paths` 并入本任务步骤的 `step_artifact`（Check 后替换即失效）；`run finish` 记录组含已存在的 `artifacts/<step-id>/` 文件，未覆盖时 `persisted=false` 并列入 `uncovered`（`run terminate` 不追加） |
| b.2 任务契约不带产物 | **成立（中）** | `step_contract` 只复制目标/验收/动作/人判点/验证。已修：`execution.step.outputs` 随契约落盘（`step_artifact` 展开为实例专属落点），并投影到 `status` 的 `task.step_outputs`；实施期指引同批说明 |
| b.3 `evidence_ref` 未核项目边界 | **成立（中，我自己上一轮引入）** | `_failing_run_summaries` 直接 `join(root, ref)` 读文件，`../`/绝对路径可读项目外一行并写进外发材料。已改为与写入侧同一判据（`paths.normalize` + `boundary_violation`），越界只留空摘要 |

## 2. 本轮改动面

**机制**

- `runs.py`：`task_step_artifact_paths()`、`_run_artifact_files()`、`_missing_record_group()`；
  `step_contract` 增 `outputs`；`run advance` 的缺失产物出口改为可执行；`run finish` 记录组含产物。
- `check.py`：`content_paths` 并入步骤产物。
- `tasks.py`：`archive_precheck` ④ 段改用 `WF_OUTPUT_MISSING`。
- `cli.py`：`_task_facts` 增 `step_outputs`。
- `review.py`：`_failing_run_summaries` 的路径边界。
- `protocol/codes.json`：新增 `WF_OUTPUT_MISSING`。

**文档**：设计稿 §5.8（产物进指纹与记录组）、机制稿（码表、Check 对象、契约 outputs、材料边界）、
`wf-review`（`failing_runs` 阅读指引）、`wf-continue`（`WF_OUTPUT_MISSING` 路由、`step_outputs` 实施指引）。

**测试**：`test_required_output_before_archive` 增产物路径、记录组完整性（记录/快照/产物、准备记录不计入）；
`test_step_contract` 增契约 outputs；`test_check_logs_materialization` 增 `evidence_ref` 越界拒绝。

## 3. 已知残余

- a.3 不采纳（见上），不在本轮新增只读判定入口。
- `test_w3_session_identity` 的既有失败仍在（基线同失败，非本轮引入）。
