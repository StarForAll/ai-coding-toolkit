# 设计：wf 控制流收敛

## 1. 边界与原则

- **不新增层级/skill/状态机**。所有改动落在现有入口、现有记录字段或现有 skill 正文。
- **不改 T7.3 语义**：K6 删除、`repo_rules`、Trellis 互斥、`workspace_exclusions`、`stop` 单选、双 reviewer/提交授权/`--quote` 全部不动，只在 PRD 的 Out of Scope 登记。
- **不恢复单写者**：绑定仍是提示，写权仍是诊断。本设计只删除“创建时把共享 `project` 键当作对象身份”的残留。
- **兼容旧记录**：新增字段只增不改义；旧字段读到未知值保留；旧绑定/旧侧车只作历史事实。

## 2. 创建入口的对象身份

### 2.1 `task-new`

**现状**：`ctx.key()` = `project`；`pending_action`、绑定、`pending_task_create` 都在 `.wf/.runtime/sessions/project.json` 和 `.wf/session-bindings/project.json`。

**新设计**：

1. 解析 `--kind/--title/--template/--request-id` 后计算请求身份：
   ```
   request_digest = records.H("wf-task-create-v1", {
       "kind": kind, "title": title, "template": template, "request_id": request_id
   })
   key = f"task-create:{request_digest}"
   ```
   `--request-id` 可选；不传时同一 `kind+title+template` 视为同一请求（重试幂等）；要建同标题的第二个任务，传不同 `--request-id`。
2. 幂等检查：扫描活动任务（`iter_tasks`），若存在 `task.creation.request_digest == request_digest` 且未归档，直接返回该任务（`facts.resumed=true`），不新建。
3. 原子创建：沿用 `_publish_task_tree` 的 staging → rename；任务记录写入 `creation = {request_digest, request_id, at}`。
4. 删除 `bind` 步骤：`CREATION_STEPS = ("create_dir", "write_record")`；删除 `_ensure_creation_step`/`_step_postcondition` 的 bind 分支；删除 `_new_binding`。
5. 删除 `bound` 块（archive-pending 守卫）、`_pending_create` 复用块、`instance_id` 目标、`rebound_*` 逻辑；`facts.binding` 改为合成提示（见 §2.3）。
6. `_pending_create_intent(ctx, key)` 保留，但 key 已是请求身份；同一请求中断后按原意图续做，不同请求互不可见。
7. `_resume_task_create` 删除 `carried instance_id` 校验与绑定对象校验；只核意图目标与请求身份。

**迁移**：旧 `project` 绑定/侧车不再被 `task-new` 读取；旧绑定文件保留为历史事实（`bind`/`status` 仍可读）。旧 `pending_task_create` 字段不再消费。

### 2.2 `run create`

**现状**：`ctx.key()` = `project`；`pending_action` 在 project 侧车；`RUN_STEPS` 含 `bind`；`_bound_obj` 用绑定判重。

**新设计**：

1. 解析 `creation` 后计算 `expected = creation_digest(creation)`（已有函数，覆盖 definition_id/digest/inputs/steps/expansion）。
2. `key = f"run-create:{expected}"`；`pending_action` 按该 key 落侧车；同一创建输入中断后续做，不同输入互不可见。
3. 幂等/重复检查：扫描 `iter_runs`，若存在 `run.creation_decision.creation_digest == expected` 且 `terminal is None`，报 `WF_TARGET_COLLISION`（附 run id 与“继续/收尾”出口）；若已 terminal，允许新建。
4. 删除 `RUN_STEPS` 的 `bind`；`_run_step_done` 删除 bind 分支；`_advance_run_create` 删除 binding 写入与 `instance_id`；`facts.binding` 改为合成提示。
5. `_preparation_problems` 改为按定义 id 核（见 §2.4），不再用 run-create key 比 `session_key`。

**迁移**：旧 `project` 绑定不再被 `run create` 读取；旧 run 记录的 `creation_decision` 已含 `creation_digest`，可直接参与判重。

### 2.3 合成绑定提示

`task-new`/`run create` 的 `facts.binding` 保留为：
```
{"kind": "task"|"run", "id": <id>, "authoritative": false, "synthetic": true}
```
不写文件、不写 `current_task`、不参与任何判定。`facts.instance_id` 保留为本次生成值（仅审计），不持久化。这样现有消费者/测试的字段形状不变，但不再有共享指针。

### 2.4 `definition prepare`

**现状**：`prepare` 的 `key = ctx.key()` = `project`；准备记录的 `session_key` = `project`；`_preparation_problems` 用 key 比 `session_key`，不同 key 即拒绝。

**新设计**：

1. `prepare` 的 `key = f"definition:{workflow_id}"`；准备记录按定义 id 落 `.wf/preparations/<id>.json`，`session_key` 记录该定义键（仅审计）。
2. `_preparation_problems(root, workflow_id, definition_rel, ...)` 删除 `session_key != key` 的阻断；准备记录的人签授权、范围摘要、`definition_rel` 覆盖与校验通过仍是硬条件。两个聊天准备同一份定义时，共享同一份记录，由 `.wf-lock` 串行化；这是“同一对象可被多个聊天显式处理”的一致语义。
3. `_end_preparation` 的 `mine` 仍按 writer 诊断事实计算，不作门禁。
4. 旧记录 `session_key="project"` 不再阻断；下次 `prepare` 覆盖为 `definition:<id>`。

**取舍**：删除“准备记录属于另一个会话”的拒绝，是本次唯一的语义放宽。它换掉的是一个在无会话身份下无法成立的门禁（所有 stateless 定义命令的 key 都是 project，检查本身没有区分力），保留人签授权与范围摘要。若未来恢复宿主逐聊天身份，可再把 session_key 变成真实会话键。

## 3. `spec --file` 读取留痕

- `spec.record_read(root, key, ...)`：`key` 为空时返回 `{"written": False, "reason": "no task key"}`，不写 `None.json`。
- `cmd_spec` 在 `--file/--files/--files-from` 分支：
  - 有 `--task` → 按 `task:<id>` 写回执，`facts.receipt="written"`。
  - 无 `--task` → 正常返回正文，`facts.receipt="not_recorded"`，`next` 给“带 --task 重跑”的出口。
- `--matched` 仍要求绑定任务（现状），不回退到默认指针。
- 文档：设计稿 §6.2 表格、速查“规则加载”行、`wf-continue`/`wf-bootstrap` 的 Execute 示例统一写 `spec --file <path> --task <id>`；纯阅读示例保留不带 `--task`，并注明“不计入任务读取”。

## 4. 指引修正

### 4.1 `wf-start`

把 `skills/wf-start/SKILL.md:19` 拆成两条：
- 宿主策略拒绝运行态写入 / `enable` 检查不可用 → 显式 `--task` 路径不受影响（任务记录可写时）。
- 用户明确禁写 `.wf/` 或明确要求不启用流程 → 停止 wf 推进；按设计稿 §1.1 `:35` 的三个固定出口由人选；不得声称有任务/PRD/门禁。

### 4.2 速查

- notes 句改为与 `check.py`/`wf help task-check` 一致。
- 草稿落点改为 `--out` 回显的 `facts.path`；示例用 `.wf/.runtime/drafts/<task-id>/approve.json` / `finish.json`，不再给固定共享文件名。
- 去掉“notes 仍是所有任务必填”和“只传 --accept 会被拒”的错误断言。

### 4.3 `wf-finish`

- `archive --draft` 增加 `facts.summary`：由 `_archive_draft` 已算出的 `draft/preexisting_in_scope/verification_inputs/irreversible/review_degraded/missing_gates/deferred_suggestions/spec_stale/debug_repeat` 生成人类可读行。
- `skills/wf-finish/SKILL.md` 步骤 1 重写为“运行 `archive --draft`，把 `facts.summary` 原样呈现；只在需要人判断处补一句判断”。删除 20 行清单与 `:49` 坏引用块。
- `facts.summary` 是渲染，不新增判据；原始 `facts` 保留供机器消费。

## 5. 死代码清理

| 对象 | 处置 | 删除会破坏什么承诺 |
|---|---|---|
| `session.py:213-463` 裁决块 + `PATHS` | 删除 | 无：零调用，且 `PATHS` 未定义；身份轮换已退役 |
| `writer.exists`（及其余确认零调用者） | 删除 | 无：零调用 |
| `writer.bump/holder_ref/maintenance_acquire/release/save/initial_record` | **保留** | `scripts/wf-dev-deploy.py` 仍消费维护持有/回执；删除会破坏开发态部署 |
| `cli.ROOTS_COMMANDS`/`_needs_roots` | 删除 | 无：零调用；roots 门禁已退役 |
| `tasks._new_binding` | 删除 | 无：bind 步骤移除后零调用 |
| `handoff.goal/decisions/progress/next/ruled_out/verification_refs` | 删除 | 无：全仓无读写；`wip`/`pending` 保留 |
| `scale.record` + `history_max`/`exceeds_history` | 删除 | 无：`cumulative` 无写者，提示恒 None；`changes_since` 保留 |
| `lock.holder_mark` | 保留 | 测试 r75/r76 用它探测锁；加注释“诊断辅助，不是门禁” |
| `cli._can_default_task` | 保留 | `test_explicit_object` 用它锁“不注入默认对象”；加注释“兼容断言，不是门禁” |
| `.wf/writer.json` 首装创建 | 保留 | 维护回执/首装重入仍有真实依赖；另行立项 |

`schema` 删除字段时，读取端继续保留未知字段；旧记录里的 `handoff` 六字段不会被重写或丢弃。

## 6. `review-accept-unknown --draft` 与 `implementation_cli`

- `review-accept-unknown --draft --task <id>`：
  - 读 `unverifiable_evidence(ctx, task)`，按 `(round, slot, report_digest)` 生成 `acceptances[]` 骨架；`quote/by/at/source/waive_unknown_findings` 留 TODO。
  - 加 `--out/--force` 与 `DRAFT_CONFLICTS`（与 `--file` 互斥）。
  - 正式入口校验不变；骨架只是预填。
- `review-launch`：
  - 未给 `--implementation-cli` 时，取同一任务 `reviews.launches[-1].implementation_cli`；没有则维持 `WF_REVIEW_INVALID`。
  - `facts.implementation_cli_source = "reused"|"declared"`；显式值优先。
  - 同批更新 `wf help review-launch`、设计稿 §6.5、机制稿 §9.1。

## 7. 兼容与迁移

- 旧 `.wf/session-bindings/project.json`、`.wf/.runtime/sessions/project.json`：不再被创建入口读写；`bind`/`status` 仍可读为历史提示。可在 `status` facts 里报 `legacy_project_binding` 事实，不阻断。
- 旧 `pending_task_create`/`pending_action`：不再消费；`.wf/.runtime` 是 gitignore 运行态，可丢弃。
- 旧准备记录 `session_key="project"`：不再阻断；下次 `prepare` 覆盖为 `definition:<id>`。
- 旧 run 记录：`creation_decision.creation_digest` 已存在，判重可直接用；缺失该字段的旧 run 不参与判重（按“无法证明重复”放行）。
- 旧 `handoff` 字段：读取端保留，写入端不再生成；schema 演进按“旧字段不删语义”处理。
- `archive --draft` 新增 `facts.summary`：纯新增 facts，不改决定文件形状；旧消费者忽略。

## 8. 风险与回滚

| 风险 | 缓解 |
|---|---|
| 创建幂等键把“同标题的第二个任务”误判为重复 | `--request-id` 显式区分；`facts.resumed` 可见；文档写明 |
| 删除准备记录的 session 归属检查，两个聊天同时准备同一定义 | `.wf-lock` 串行化；人签授权与范围摘要仍是硬条件；`status`/`preparation` facts 可见 owner |
| `facts.binding` 合成提示被误当成真实绑定 | 加 `authoritative:false`/`synthetic:true`；skill/文档写明 |
| 删除 `history_max` 让 `wf-finish` 的“规模”少一项 | 保留 `changes_since` 的净增删/文件数；`wf-finish` 的“规模”判断仍可做；文档同步 |
| 死代码删除破坏测试 | 逐项全域 grep；保留 `holder_mark`/`_can_default_task`；每项跑定向用例 |
| `archive --draft` 的 summary 与原始 facts 漂移 | summary 只从同一 facts dict 渲染，不另算；测试断言关键行包含原始值 |

回滚点：每批改动单独可回退；创建路径改动集中在 `tasks.py::cmd_task_new`/`_resume_task_create`、`runs.py::create`/`_advance_run_create`/`prepare`/`_preparation_problems`，回退这些函数即可恢复旧行为（旧 project 绑定文件仍在）。

## 9. 验证

- 单元/定向：
  - `test_explicit_object`（创建 key、无默认对象）
  - `test_binding_pointer`（绑定只是提示）
  - `test_task_new_*`/`test_run_create_*`（幂等、中断、不同请求隔离）
  - `test_spec_budget`/`test_spec_matched_curation`（读取回执 key）
  - `test_help_contract`（新旗标/字段）
  - `test_archive_draft`/`test_archive_summary`（新 summary）
  - `test_review_accept_unknown`/`test_review_launch_reuse`
- 端到端（双进程）：
  - A/B 同时 `task-new` 不同标题 → 各自任务；A 归档未持久化不挡 B。
  - A/B 同时 `run create` 不同 creation → 各自 run；相同 creation 重试不产生第二个。
  - `spec --file` 无 `--task` → `receipt=not_recorded`；带 `--task` → Check 识别。
- 全量闸门：`validate-wf-design.py`、`validate-skills.sh`、`check-doc-refs.py`、`scripts/tests/wf_runtime/full/run_all.sh`（按需）。
- 最终 diff 复核：不混入 Out of Scope 项；不新增 skill/层级；不改 K6/repo_rules/Trellis。
