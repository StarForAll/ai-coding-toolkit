# 执行计划：wf 控制流收敛

> 前置：`prd.md`、`design.md` 已写；本文件是执行清单。`task.py start` 之后按顺序做，每批独立可回退。

## 0. 开始前

- [ ] `git status` 干净（或只含本任务预期改动）。
- [ ] 读 `.trellis/spec/docs/wf-delivery-discipline.md` §5/§17、`.trellis/spec/docs/wf-design-revision-gate.md`。
- [ ] 确认本任务不改 Out of Scope 项（K6/repo_rules/Trellis/workspace_exclusions/stop/双 reviewer/提交授权/`--quote`）。

## 1. 创建入口隔离（R1/R2）

### 1.1 `task-new`

- [ ] `tasks.py::cmd_task_new`：
  - 解析 `--request-id`；计算 `request_digest`/`key = task-create:<digest>`。
  - 幂等扫描 `iter_tasks`，命中 `task.creation.request_digest` 且未归档 → 返回已有任务（`facts.resumed=true`）。
  - 删除 `bound` 块、`_pending_create` 块、`instance_id` 目标、`rebound_*`。
  - `CREATION_STEPS = ("create_dir","write_record")`；删除 bind 分支与 `_new_binding`。
  - 任务记录写 `creation = {request_digest, request_id, at}`。
  - `facts.binding` 改为合成提示；`facts.instance_id` 保留为本次生成值。
- [ ] `tasks.py::_resume_task_create`：删除 instance/binding 校验；只核意图目标。
- [ ] `tasks.py::_finish_intent` 证据只留任务目录，不再写绑定路径。
- [ ] `COMMAND_FLAGS["task-new"]` 加 `--request-id`；`COMMAND_HELP["task-new"]` 加说明。
- [ ] 测试：`test_explicit_object`、`test_binding_pointer`、新增 `test_task_new_request_identity`（同请求重试/不同请求隔离/中断续做）。

### 1.2 `run create`

- [ ] `runs.py::create`：
  - 计算 `expected = creation_digest(creation)`；`key = run-create:<expected>`。
  - 扫描 `iter_runs` 的 `creation_decision.creation_digest` 判重（在途 → `WF_TARGET_COLLISION`；terminal → 允许）。
  - 删除 `_bound_obj` 绑定判重、`instance_id`、`binding` 目标。
  - `RUN_STEPS = ("write_snapshot","write_run")`；删除 `_run_step_done` bind 分支。
- [ ] `runs.py::_advance_run_create`：删除 binding 写入/`instance_id`；`facts.binding` 合成提示。
- [ ] `runs.py::_preparation_problems`：改签名去掉 key，删除 `session_key` 阻断；更新调用点。
- [ ] `runs.py::prepare`：`key = definition:<workflow_id>`。
- [ ] 测试：`test_ready_runs`、`test_run_create_*`、新增 `test_run_create_creation_identity`（同 digest 重试/不同 digest 隔离/中断续做）。

## 2. `spec --file` 读取留痕（R3）

- [ ] `spec.py::record_read`：`key` 为空返回 `{written:false, reason:"no task key"}`。
- [ ] `cli.py::cmd_spec`：`--file/--files/--files-from` 无 `--task` 时 `facts.receipt="not_recorded"` 并给 `next`；有 `--task` 时 `receipt="written"`。
- [ ] 测试：`test_spec_budget`/`test_spec_matched_curation` 增断言；新增 `test_spec_receipt_key`（无 task 不写 None.json）。
- [ ] 文档：设计稿 §6.2、速查、`wf-continue`、`wf-bootstrap` 的 Execute 示例带 `--task`。

## 3. 指引修正（R4/R5/R6）

- [ ] `skills/wf-start/SKILL.md:19` 拆成两类出口；同段“启用（可选）”不矛盾。
- [ ] `quick-reference.md:32` notes 句；`:27,35,45` 草稿落点。
- [ ] `wf-continue` 的“决定草稿放 `.wf/.runtime/`”与 `wf-finish` 对齐到按对象隔离。
- [ ] `tasks.py::_archive_draft` 增 `facts.summary`（从同一 facts dict 渲染）。
- [ ] `skills/wf-finish/SKILL.md` 步骤 1 重写；删除 `:49` 坏引用块。
- [ ] 测试：`test_archive_draft`/新增 `test_archive_summary`；`test_guidance_contracts`/`test_help_contract` 若锁文案则同步。
- [ ] `validate-skills.sh`、`check-doc-refs.py`。

## 4. 死代码清理（R7）

- [ ] 删除 `session.py:213-463` 裁决块与 `PATHS` 引用。
- [ ] 删除 `writer.py` 中确认零调用函数；保留 `bump/holder_ref/maintenance_acquire/release/save/initial_record`（`wf-dev-deploy.py`/测试消费）。
- [ ] 删除 `cli.ROOTS_COMMANDS`/`_needs_roots`。
- [ ] 删除 `tasks._new_binding`（若 1.1 已删）。
- [ ] 删除 `handoff` 六字段初始化；读取端保留未知字段。
- [ ] `scale.py` 删除 `record`；`judgments.py` 删除 `history_max`/`exceeds_history` 与“首个任务须确认一次”提示；保留 `changes_since`。
- [ ] `lock.holder_mark`/`cli._can_default_task` 加注释（保留）。
- [ ] 全域 grep 零调用；`python3 -m compileall`；定向测试。
- [ ] 每项在任务记录写“删除会破坏什么承诺”。

## 5. 机械化补缺（R8）

- [ ] `review-accept-unknown --draft`：生成 `acceptances[]` 骨架；`--out/--force`；`DRAFT_CONFLICTS` 与 `--file` 互斥。
- [ ] `review-launch` 未给 `--implementation-cli` 时复用上一轮；`facts.implementation_cli_source`。
- [ ] `COMMAND_FLAGS`/`COMMAND_HELP`/`COMMAND_BOOL_FLAGS` 同步。
- [ ] 测试：`test_review_accept_unknown`、`test_review_launch_reuse`。

## 6. 文档与登记同批（R10）

- [ ] 设计稿 §1.3/§4.1/§5.7/§6.2/§6.5 相关句。
- [ ] 机制稿 §5.1/§7.2/§9.1/§11.3 相关句（新增 `facts.summary`/`creation`/`--request-id`/`receipt` 字段的写者/消费者/失败出口）。
- [ ] `dev-manifest.json`：若新增 payload 文件才改；本任务预计不改文件清单。
- [ ] `wf-start`/`wf-continue`/`wf-finish`/`wf-review-action`/速查。
- [ ] `scripts/validate-wf-design.py` 全绿。

## 7. 验证命令

```bash
# 设计/文档闸门
/softwares/python/bin/python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
/softwares/python/bin/python3 scripts/check-doc-refs.py

# 定向单测（按改动）
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_explicit_object.py' -v
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_binding_pointer.py' -v
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_spec_*.py' -v
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_archive*.py' -v
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_review*.py' -v

# 编译
/softwares/python/bin/python3 -m compileall -q docs/workflows/wf/payload/lib/wflib

# 全量（时间允许时）
bash scripts/tests/wf_runtime/full/run_all.sh --full --repro both
```

## 8. 风险文件与回滚点

| 文件 | 风险 | 回滚 |
|---|---|---|
| `tasks.py`（cmd_task_new/_resume/_finish_intent） | 创建路径核心 | 恢复 `CREATION_STEPS` 与 `_new_binding`；旧 project 绑定仍在 |
| `runs.py`（create/_advance/prepare/_preparation_problems） | 实例创建/准备 | 恢复 `RUN_STEPS` 的 bind 与 binding 写入 |
| `cli.py`（cmd_spec/COMMAND_HELP） | 读取回执/帮助 | 恢复 `record_read` 的 None key 分支 |
| `tasks.py`（_archive_draft） | 收工摘要 | 删除 `facts.summary` 即可；原始 facts 不变 |
| `session.py`/`writer.py`/`scale.py` | 死代码删除 | 按 git diff 恢复；无行为变化 |

## 9. 完成前检查

- [ ] 不混入 Out of Scope 项。
- [ ] 不新增 skill/层级/状态机。
- [ ] 旧记录/旧绑定只作历史事实，不被重新解释成写许可。
- [ ] 最终 diff 复核；`git status` 只含本任务预期路径。
- [ ] 提交与收尾等用户明确同意（本任务不自行 commit）。
