# 执行计划：wf 机制减法与审查轮次语义收敛

> 前置：`prd.md`（R1–R11）与 `design.md`（技术契约）。本文件只排顺序、验证与回退点。
> 纪律：`.trellis/spec/docs/wf-delivery-discipline.md` §8（四层证据）、§15（场景四元组）、§30（删码前全域 grep）。

## 0. 开工前检查（`task.py start` 之前）

- [ ] 读 `docs/workflows/wf/README.md` 确认目标版本仍为 `0.0.65`，本任务不 bump。
- [ ] 复核阶段 A 的 P0-2 误报结论：`cli.py:4373-4389` 的 `READ_ONLY_SUBCOMMANDS` 已含四个只读子命令；本任务不改 `trellis.py`。
- [ ] 建立删除面清单（写入任务目录 `grep-inventory.md`）：
  - `grep -rn "debug_declaration\|dedupe_refs" docs/workflows/wf scripts --include=*.py --include=*.md`
  - `grep -rn "materials_identity\|materials-manifest\|materials\.identity\|materials_drift\|legacy_adopted\|--restore" docs/workflows/wf scripts --include=*.py --include=*.md`
  - 每条给出“产品消费者 / 仅测试 / 文档”三档归类，按 §30 决定删/留。
- [ ] 记录 T0 基线：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` 退出码与 `OK/FAILED` 摘要（写入任务目录 `baseline-t0.txt`）。

## 1. 批 1：死路与假事实（R1、R2）

- [ ] `runs.py::create` 按 `design.md` §2 重排顺序；新增“目标记录已存在且非终态 → 只核后置、不重写”的分支。
- [ ] `runs.py::_resume_terminal_release` 去掉 holder 读取与 `_write_release_fact()` 调用，改文案。
- [ ] 测试：
  - `scripts/tests/wf_runtime/test_run_create_resume.py`（新增）：模拟“写记录后清意图前中断”→ 重试 `WF_OK`；终态后同输入可新建；意图输入不匹配仍 `WF_RECORD_INVALID`。
  - 现有 `run create` 相关测试（`test_run_create*`、`runs` 套件）改写断言。
  - 终态重入断言：`next_` 不含“写权已补释放”。
- [ ] 验证：T0 + `WF_SUITES="runs_tests" bash scripts/tests/wf_runtime/full/run_all.sh`（按实际套件名调整）。
- [ ] 回退点：仅 `runs.py` 与本批测试；回退前把 `git diff` 存到任务目录。

## 2. 批 2：删除无消费点机制（R3、R4）

### 2a `debug_declarations`（R3）

- [ ] 按 `design.md` §4 删除声明解析、字段写入、`merged_failures` 的声明项、`debug_pending` 的声明来源。
- [ ] 全域 grep 复核：删除后同一 grep 必须只剩文档历史/豁免行。
- [ ] 测试改写：`test_debug_declaration_idempotent.py`（删除或改为“只从运行记录计数”）、`test_debug_threshold_lazy.py`、`test_archive_draft_debug_projection.py`、`test_archive_commit_consistency.py` 中引用声明的断言。
- [ ] 文档：`wf-diagnosing-bugs`、机制稿 §1.3/§8.1/§11.2、`task-flow` 的 `debug_repeat` 文案。
- [ ] 验证：T0 + `WF_SUITES="r65_tests r85_tests r86_tests" bash scripts/tests/wf_runtime/full/run_all.sh`（按实际引用调整）。

### 2b 材料身份（R4）

- [ ] 按 `design.md` §5 删除身份函数/参数/字段/状态/`--restore`/`stale_cause=materials`/drift facts。
- [ ] `write_materials` 保留四类材料文件与 staging 发布，不写 manifest。
- [ ] 测试改写：`test_decide_all_blocking.py`（drift 两例改为“材料重出后判定不受影响”）、`test_review_material_fixed.py`、`test_review_status_next.py`、`test_review_minimal.py`、`test_check_next_route.py`、`test_cli_exit_accuracy.py`、repro `review-identity-c6.py`/`review-filename-identity.py`（按实际语义调整或删除）。
- [ ] 文档：`review-flow`、`wf-review` 第 6 步、`wf-review-action`、`wf-finish`、设计稿 §6.5、机制稿 §9.1/§9.2、`validate-wf-docs.py` known-drift。
- [ ] 验证：T0 + `WF_TAGS=review bash scripts/tests/wf_runtime/full/run_all.sh` + `bash scripts/tests/wf_runtime/full/repro/run.sh --group review --mode green --no-build`。
- [ ] 回退点：`review.py`、`tasks.py`、`gates.py` 与本批测试/文档；回退前存 `git diff`。

## 3. 批 3：反人类收窄（R5、R6、R7）

- [ ] R5：`tasks.py::question_errors` 只查重复；`gates.py` 文案；`wf-grilling`；设计稿 §8.2 示例。
- [ ] R6：`tasks.py` 的 `changed` 改 facts；保留 `vanished`；设计稿 §4.4 一句；`wf-continue`/`wf-start` 恢复句。
- [ ] R7：`runs.py::resume` 连带恢复 + `--keep-task-paused`；`cli.py` 旗标表；`instance-flow`/`wf-continue`/设计稿 §4.4。
- [ ] 测试：
  - `test_plan_questions_gap.py`（新增）：跳号通过、重复拒绝。
  - `test_task_resume_wip_facts.py`（新增）：内容变化 `WF_OK` + `wip_changed`；消失仍阻断。
  - `test_run_resume_task.py`（新增）：连带恢复、单独暂停不受影响、`--keep-task-paused`。
- [ ] 验证：T0 + 相关套件（`WF_SUITES` 按引用）。
- [ ] 回退点：`tasks.py`/`runs.py`/`cli.py`/`gates.py` 与本批测试/文档。

## 4. 批 4：审查（R8、R9）

### 4a C3 出口（R8）

- [ ] `review.py::exits_for` 增 C3 两条；`repair_scope` 组装处传入 `split_unverifiable` 的 `undecided`（与 `final_gate` 同源）。
- [ ] 测试：`test_repair_scope_c3_exits.py`（新增）：undecided 非空 → exits 含 `restore_bytes`/`human_release`；`release_allowed=false` 时只给 `restore_bytes`；`final_gate` 行为不变。
- [ ] 文档：`wf-repair-loop` §3、`wf-review-accept-unknown` 的出口句、`quick-reference` 的“未完成收工”行。

### 4b pass 后采纳（R9）

- [ ] `task-check` 增 `--post-pass-adoption <file>`（`cli.py` 旗标表 + `COMMAND_FLAGS` + help inputs）。
- [ ] 校验按 `design.md` §10.2 六条；写 `reviews.post_pass_adoptions[]`。
- [ ] `gates.review_binding` 增 adoption 分支（同锚点分支之后）。
- [ ] `review-status` 增 `post_pass_adoptions` facts。
- [ ] 测试：
  - `test_post_pass_adoption.py`（新增）：正例（pass→采纳建议→新 Check→C4 通过）、反例（blocking 拒绝、第二次拒绝、非最新轮拒绝、未记录仍要求新轮、超范围改动由 `basis`/文档约束）。
  - `test_review_binding.py`/`test_decide_all_blocking.py` 增绑定断言。
- [ ] 文档：设计稿 §6.5 新段 + §8.2 场景行；`wf-review-action`「pass 之后」重写；`review-flow`；`wf-review`/`wf-continue`/`wf-finish` 的“一个 reviewer 会话服务多轮”一句。
- [ ] 验证：T0 + `WF_TAGS=review` + 定向 repro。
- [ ] 回退点：`review.py`/`gates.py`/`tasks.py`/`cli.py` 与本批测试/文档；adoption 是新增字段，回退即恢复“需新轮”。

## 5. 批 5：口径与机检（R10、R11）

- [ ] §1.1 两处措辞；`quick-reference` 验证段；五处副本同批（`session-flow`/`wf-continue`/`wf-start`/`wf-finish`/`quick-reference`）。
- [ ] `validate-wf-docs.py` known-drift 增新退役话术（含“只跑自己的测试文件”绝对化表述）。
- [ ] `validate-wf-design.py`：退役词/所有权/索引词面回写；机制稿 §0.1 输入摘要刷新。
- [ ] 设计稿 §8.2 增/改场景行（R1/R4/R5/R6/R7/R8/R9 各一条正反例）。
- [ ] 验证：`python3 scripts/validate-wf-design.py`、`python3 scripts/validate-wf-docs.py`、`python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh`。

## 6. 批 6：R12 旧读取面清理

- [ ] 按 `design.md` §14 的 26 项逐项处置；先建清单（`grep-inventory.md` 增“旧读取面”表），每项标删除/收紧。
- [ ] 收紧项（19/20/23/24/25/26）各写一条“旧形状被拒”的反例测试；删除项各写一条“facts 不再出现该键/该分支不可达”的断言。
- [ ] `session.py`：保留 `task:`/`run:` 合成指针；删绑定文件读取与 `binding_owners`；同步 `tasks.py:4927` 的 `owners` 调用。
- [ ] `cli.py`：删 `auto_session`/`activation`/`require_activation`/`legacy_handover`/`rebound`/`legacy_isolated`/`_can_default_task`；同步 `status` facts 断言。
- [ ] `review.py`：删 `slots` 读点、旧报告路径、`reviewer-id`/`source-cli`、`legacy_scope`；`slots_not_arrived` 从 advisory 消失。
- [ ] `tasks.py`/`runs.py`/`gates.py`/`check.py`/`spec.py`/`scope.py`/`protocol/project_data.json`/`bin/repair.py`：按表处置。
- [ ] 验证：T0；`WF_TAGS=review`；`test_explicit_object.py`/`test_review_status*`/`test_check_next_route.py` 等受影响断言改写。
- [ ] 回退点：本批路径组；回退前存 `diff-batch6.patch`。

## 7. 批 7：R13 旧命令/协议面清理（可选）

- [ ] 按 `design.md` §15 的 8 项处置；`enable` 删除后同步 5 处文档兼容名与 `wf-start`/`quick-reference` 文案。
- [ ] `review-context --full` 删除后，`report_skeleton` 只保留最小骨架；`assertion_ref` 作为最小协议可选字段保留，`wf-review-action` 的 `t:` 指引不变。
- [ ] `--slot`/`--report` 删除后，导入只按文件名扫描；`--as` 仍是唯一身份参数。
- [ ] 处置旧值 `accepted`/`amended` 删除映射后，旧处置文件按未登记拒绝；`wf-review-action` 的旧值说明同步。
- [ ] 验证：T0；`wf help` 自检（`validate-wf-docs.py` 的 `_check_commands`）；`test_cli_exit_accuracy.py` 的旧子命令断言改写。
- [ ] 回退点：本批路径组；可整批推迟，不影响 R12。

## 8. 收口（Phase 2.2 + 3.3）

- [ ] T2：`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green`（重定向日志后取 `$?`，按 §29 不用管道退出码）+ T0。
- [ ] `python3 scripts/build-wf-release.py --verify --verify-token-parity`。
- [ ] 四个校验器（design/docs/doc-refs/skills）全绿。
- [ ] `trellis-check` 全量复核；`trellis-update-spec` 在 `.trellis/spec/docs/wf-delivery-discipline.md` 增 §31 并给 §29 加状态横幅。
- [ ] 提交与归档：**等用户明确同意后**再执行（Phase 3.4）。

## 9. 风险文件与回退

| 文件 | 风险 | 回退 |
|---|---|---|
| `payload/lib/wflib/review.py`（6445 行） | 身份删除与 C4 绑定交叉 | 按批 2b/4 的 diff 分组回退 |
| `payload/lib/wflib/tasks.py`（12313 行） | 声明链删除可能牵动 Check 入参 | 先 grep 全域，再删；回退批 2a/3/4 |
| `payload/lib/wflib/gates.py` | `review_binding`/`merged_failures` | 单文件回退 |
| `payload/lib/wflib/runs.py` | create 顺序与 resume | 单文件回退 |
| 设计稿/机制稿/索引 | 机检联动 | 同批回退并重跑 `validate-wf-design.py` |
| 测试 | 断言与实现同改 | 与实现同批回退 |

回退纪律：每批开始前 `git diff > .trellis/tasks/12-12-wf-mechanism-subtraction/diff-<batch>.patch`；回退只针对本批路径组，不用 `git checkout -- .`。

## 10. 开工前最后确认（等用户）

- [ ] 用户确认本计划（`prd.md`/`design.md`/`implement.md`）后，才执行 `task.py start`。
- [ ] 确认 R9 的“残余风险”表述可接受（采纳建议的改动没有第二次外部审查）。
- [ ] 确认不在本任务处理 Out of Scope 的 6 项。
