# 第二轮外部审查（a/b 两组）的复核与修正

基线：r3 首轮修正之后的工作树（未提交）。审查输入：外部 agent 第 2 次分析，a 组 6 条 + b 组 4 条。

## 1. 逐条判定

| 条目 | 判定 | 依据 / 处理 |
|---|---|---|
| a.1 必需产物发现太晚 | **成立（高）** | 原 `run advance` 的核对发生在生产任务**正常归档之后**，此时任务已终态，出口只剩「补产物/终止实例」，`task-replace` 也拒已归档对象。落盘是确定性事实 → 前移到 `archive_precheck`（④ 段），缺失即 `WF_DEPENDENCY_UNMET` 阻断归档 |
| a.2 waived 绕过 skip 的人判点 | **成立（高）** | 静态校验要求 `skip.decision_point` 指向真人判点，运行时却把 waive 动作的**全部**动作级判点移除。改为：`skip.decision_point` 那一条仍需人答复，其余动作级判点才随略过移除 |
| a.3 step_artifact 可跨实例串用 | **成立（高）** | 静态校验只要求落在 `.wf/user-workflows/`，运行时按项目根解析 → 两实例同路径。改为相对 `<run>/artifacts/<step>/` 的片段，禁 `.wf/` 前缀与 project_data 目录，运行时按 `artifact_root` 展开；无 `run_id` 不退回项目根 |
| a.4 cwd 未纳入验证身份 | **成立（高）** | `verification_identity_problems` 只比 invocation；`cwd` 不同即另一条检查。加入 `declared_cwd`，批准侧与 Check 侧同批传入 |
| a.5 草稿推荐旧通过 / 旧锚点仍作证 | **成立（中）** | 草稿只按「时间+内容+定义」筛，且正式判定不比 `check_anchor`。草稿改为复用 `_matching_external_runs` 并取最新；两侧都要求运行记录锚点等于当前锚点 |
| a.6 `next` 被当成唯一行动指令 | **成立（中）** | 绑定实例时 `task_facts` 为空 → 落到 `next_by_position["session"]`（"wf enable/bind"），实际下一步是 `run advance`。新增 `_run_next_text`（实例分支优先），并在 skill 里把 `next` 定义为「位置与可用入口」而非「本回合唯一该做的事」 |
| b.1 expand 不绑内容摘要 | **不采纳，改为补设计理由** | 时序决定：`expand` 的确认在**改动之前**作出，绑定内容会让确认在正常编辑后立即失效。机制稿补「四类里只有 expand 不绑、理由是时序而非强度」，并把 skill 里"机制拦不住"改写为"这一侧由 Check/审查/提交分别核对"的收敛动作 |
| b.2 材料只含通过日志 | **采纳（部分）** | 复制失败日志正文会扩大外发文件面。改为在 `tests.json` 附 `failing_runs` 脱敏摘要行（最近 10 条 failed/not_run，含末行输出），不复制日志本体 |
| b.3 覆盖并集双跑 | **部分采纳** | 并集取决于 AI 的采信选择，机制不能代产（与 r3 结论一致）。但「每份报告实际覆盖哪些轴」是纯事实且入口已算出 → 复核骨架新增 `report_axes` 回显，AI 不必重读报告；skill 同步说明并集由入口计算 |
| b.4 审查身份纯自报 | **已知边界，不改** | 设计稿 §1.5/§6.5 已声明；机制稿已有「能机械核对的不得借人签绕过」的防护句 |

## 2. 本轮改动面

**机制**（`docs/workflows/wf/payload/lib/wflib/`）

- `runs.py`：`artifact_root()`、`_artifact_segment*()`、`_step_outputs(..., run_id)`、
  `required_output_problems_for_task()`；`_step_outputs` 的 static/required 扩展。
- `check.py`：`verification_identity_problems(..., declared_cwd)`、`_current_anchor_value()`、
  `_matching_external_runs(..., check_anchor)`、`post_commit_runs` 与之同源、
  waived 的 `skip.decision_point` 保留。
- `tasks.py`：`step_verification_problems` 传 `cwd`；`archive_precheck` 新增 ④ 段。
- `cli.py`：`_run_next_text()` + status 暴露 `facts.run`。
- `review.py`：`main_review_draft` 的 `report_axes`、`write_materials` 的 `failing_runs`。

**文档**：设计稿 §4.2/§5.7/§5.8/§6.5、机制稿（K6 登记段、§2.4、§7.1、§7.3、§9.2）、
`wf-continue`（路由首段与扩面段）、`wf-review-action`（采信与覆盖）；机制稿 §0.1 输入摘要同批刷新。

**测试**：新增 `test_required_output_before_archive.py`、`test_main_review_draft_axes.py`；
扩充 `test_step_artifacts`、`test_definition`、`test_external_ai_evidence`、`test_step_contract`、
`test_r8_fixes`、`test_states_contract`、`test_check_logs_materialization`。

## 3. 验证

见 `research/verification.md` 的「第二轮」小节。
