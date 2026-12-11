# Implement — 收敛 wf 控制流：残留清理、路径语义与审查门禁

状态：规划稿（本文件只列执行顺序与验证，不执行）。基线：`1c918163 chore(wf): release 0.0.61`。

> 开始条件：用户明确说“开始执行”后，才运行 `task.py start` 并改产品文件。当前只做规划。

## 0. 执行前检查（只读）

- [ ] `git status --short` 干净；当前任务目录之外无未提交改动。
- [ ] `python3 ./.trellis/scripts/get_context.py` 确认当前任务/分支。
- [ ] 记录基线：`git rev-parse HEAD`、`python3 scripts/validate-wf-docs.py`、`python3 scripts/validate-wf-design.py`、`./scripts/validate-skills.sh` 的当前结果；若已有红，先记录“存量红”，不混入本任务。
- [ ] 确认 `scripts/wf-dev-deploy.py` 仍消费 `writer.maintenance_acquire/release/bump`（不要按 `wflib` 单目录 grep 判死）。
- [ ] 备份/记录 `docs/workflows/wf-framework-design.index.md` 的当前消费列，供回扫。

## 1. 批次 A：删除/退役（先做，不改判定语义）

### A1 `project_id` 删除

- [ ] `config.py`：删除 `project_id` 的 DEFAULTS/校验；旧键按未知字段保留。
- [ ] `tasks.py`：删除 `project_config_project_id` 生成/协调、`_finalize_project_config` 中的 `project_id` 注入；`baseline-apply` 不再补键。
- [ ] `review.py`：`_review_dir` 改用 `paths.project_key(root)`；新增该函数（根哈希）并加测试。
- [ ] `thresholds.json`：删除 `project_id` 条目。
- [ ] `repair.py`：删除 `--rebuild-project-id` 参数/预览/应用/帮助；保留其他 repair 能力。
- [ ] 文档：设计稿 §3、机制稿 §8.1/§5.4、实现稿相关段落删除谱系/重建/确认匹配；`maintenance-flow`/`review-flow` 若提及同步。
- [ ] 测试：新配置无键、旧键保留、review 目录稳定、repair help 无 rebuild、baseline 不补键、旧配置可读。

### A2 `definition prepare` 去人签

- [ ] `runs.py`：`prepare` 不再调用 `_prepare_authorization`；删除 `--authorization`/`--authorization-draft` 的读取与帮助/注册表；`--end` 只写 `ended_at`/validation，不做 WIP 处置。
- [ ] 准备记录字段：写 `definition_refs/validation/progress/ended_at`；`authorization/scope_paths/wip` 不再写；旧记录只读。
- [ ] `run create`：删除“准备记录必须存在/未结束”的前置；保留版本/输入/适用性人签与静态校验。
- [ ] 删除 `prepare_scope_digest` 等无消费者 helper（先全局 grep；测试引用同步）。
- [ ] 文档：`instance-flow`、`wf-start`、`wf-continue`、设计稿 §1.1/§5.7、机制稿 §7.2。
- [ ] 测试：无授权 prepare、`--end` 有未提交定义、无准备记录 create、旧记录只读、`--authorization` 被拒。

### A3 `implementation_cli` 可选 + 最新轮

- [ ] `review.py::launch`：删除 `if not impl: raise`；无值记录 `null`/`source=none`；`resolve_implementation_cli` 保留复用。
- [ ] `gates.review_binding`：删除 `implementation_cli_changed`；新增 `conclusion_round == reviews.last_round` 且最新轮已判定；保留报告摘要/锚点。
- [ ] `review_independence_advisory`：无 impl 时跳过 overlap，不报错。
- [ ] 文档：设计稿 §6.5、`review-flow`、`wf-review-action`、`wf-repair-loop` §6、`wf-review` 适用面。
- [ ] 测试：无 impl launch、最新轮未判定拒绝、CLI 名称变化不影响同内容、round 2 pass 后通过。

### A4 `changes-persisted` 后置化

- [ ] `required_steps` 清单/生成：删除 `task.changes-persisted` 的 task 声明。
- [ ] `task-flow.md`、机制稿 §11.2/§11.3、实现稿步骤表同步；不重编号其他步骤。
- [ ] `tasks.archive_precheck`：删除“排除 changes-persisted”的特判；其余预检保留。
- [ ] `tasks.cmd_archive`：把 `changes_persisted_fact` 作为动作内后置核验；删除 `fulfilled_by` 输出；提交失败/回读失败仍 `WF_PERSISTENCE_FAILED`。
- [ ] `gates`：`task.archived`/最终门禁第 7 项读 archive 结果，不读该 required 回执；旧回执只读兼容。
- [ ] 测试：新任务无该 required、无授权/提交失败/成功回读、旧记录含回执不阻断。

### A5 启动诊断与死代码

- [ ] `tasks.startup_check`：`STARTUP_STEPS` 改为 object/records/candidates/graph/lock/assets/workspace/instances；删 `generation` 硬要求、`binding` 缺项。
- [ ] `cli.status`：删除 `object_owners`/`binding_history`/`binding_taken_over`/`facts.writer.state/generation`；保留 `writer_record` 维护事实与锁/维护事实。
- [ ] `task-new` 的 `facts.binding` 改为 `facts.object`（或删除；保留兼容字段不得参与判定）。
- [ ] `tasks.ensure_releasable` 删除；`r35r37_tests.py` 改用 `write_scope`/`task-resume` 事实断言。
- [ ] `runs.advance` 侧车写字段：删除 `binding_digest/instance_id/object/current_task/cursor` 写入；保留 `pending_action`/`stop_request`；`session.py` 注释同步。
- [ ] 测试：新 writer 无 generation、无对象 status、有 task/run status、维护标记、ensure_releasable 删除后测试通过、侧车只写被读字段。

## 2. 批次 B：路径语义与 Check 内容域

### B1 `paths.match_declared` + `git_literal`

- [ ] `paths.py` 新增 `match_declared(root, pattern, item, *, candidates=())` 与 `git_literal(path)`；`tasks._spec` 改为调用 `git_literal`。
- [ ] `tasks._covered_by_grants`、`tasks.covered_by_request`、`tasks.stop_work::covered`、`authorize.covers` 及 authorize 路径覆盖改用 `match_declared`。
- [ ] `review.materialize_delivery` 的 `git diff`/`git status` 路径加 `git_literal`；`runs`/`spec` 中按实际路径查状态的 Git 调用同改。
- [ ] 保留 `scope` 的 `match_repo` 字面优先路径；不把 `spec.paths` 改成字面语义（另记候选）。
- [ ] 测试：`[id]`/`*`/`?` 文件名在授权、stop、归档回读、审查 diff/status 的正反例；确认 `match_path` 不再承担实际路径判定。

### B2 `committed_by_other_task` 进入内容域

- [ ] `check.content_paths` 增加 `other_task_paths`（controlled 提交中匹配本任务批准触碰面的路径）。
- [ ] `tasks.work_satisfied_fact` facts 同步说明；不把路径加入 `pending_delivery_paths`。
- [ ] `check` 的 anchor/content_digest 自动包含；审查材料若引用该路径可见。
- [ ] 测试：A 提交、B 过 work-satisfied；B 的 content_digest 含该路径；A 后改 → B `WF_CHECK_STALE`；B 不提交该路径。

### B3 Trellis 轻量检测

- [ ] `trellis._detect_base` 增加有界宿主配置/已知 hook 文件扫描；`detect(deep=None)` 不因 `.trellis` 不存在而跳过该面。
- [ ] 复用 `HOOK_BASENAMES`/`_mentions_trellis_text`/`ROOT_FILES`；不遍历整棵平台目录，不读大文件。
- [ ] `status --deep` 保持全量盘点；轻量结果进 artifacts 时业务写 `WF_FLOW_CONFLICT`。
- [ ] 测试：无 `.trellis` + hook 配置 → conflict；仅历史说明 → 不阻断；deep 可列遗留。

## 3. 批次 C：复杂度、stop、拒绝项、审查读取面

### C1 `prefix-unexcluded` → hint

- [ ] `scope.governance_condition` 返回 `hint`（或等价）并给 fact；`tasks._complexity_proposal` 只对 `witnessed`/契约变化提 complex。
- [ ] `plan.complexity_hints` 复用；不参与 `plan.version`；`complexity_proposals` facts 可见。
- [ ] Check 期治理面声明核对不变。
- [ ] 测试：宽 glob 无 witness → light+hint；实际触碰 → complex；Check 实际交付未声明 → `WF_SCOPE_UNRESOLVED`。

### C2 `stop` 混合处置

- [ ] `tasks.stop_work`：接受同一决定数组内的 commit 子集 + keep 子集；计算 `pending` 并集、重叠/遗漏检查；commit 用现有 grant；keep 写 `handoff.wip.paths`。
- [ ] `handoff.wip` 仍只存 keep 路径；旧单选记录只读；`replace_previous` 守卫保留。
- [ ] 提交仍在锁外；回读精确路径；失败 `WF_PERSISTENCE_FAILED`。
- [ ] 测试：commit 1 + keep 2、重叠、遗漏、keep 越面、commit 无 grant、旧记录。

### C3 `out-of-scope` 去格式执法

- [ ] `spec.out_of_scope_problems`：保留 concept/文件名/覆盖旧正文检查；`## 既往请求`/行格式改为 warning/facts。
- [ ] `spec.apply_changes` 只阻断 `problems`；warning 不阻断；巡检重复登记保留。
- [ ] 文档 `know`/`spec` 相关 skill 只写判断 + 指针。
- [ ] 测试：自由文本通过、concept 重复/文件名不符/覆盖旧正文拒绝、warning 可见。

### C4 最小报告 `read-scope`/`excluded-scope`

- [ ] `review.report_skeleton(minimal=True)` 加两字段（默认 `["materials"]` + 本轮必排面）。
- [ ] `report_input_problems` minimal 分支加必填/路径/交叠/必排面校验；`lint`/`import`/`decide` 共用。
- [ ] `wf-review` 步骤 3 字段清单补两字段；步骤 2 保留读取面指引。
- [ ] 兼容：旧最小报告缺字段拒绝并给重出出口；已导入旧报告只读；`--restore` 按记录身份。
- [ ] 测试：默认骨架、缺字段、交叠、绝对路径、`materials` 通过。

## 4. 批次 D：文档/协议/机检（与代码同批）

- [ ] 设计稿：§1.1 例外与五副本收敛；§3 `project_id`；§4.1/§4.4/§5.2/§5.4/§5.7/§6.5。
- [ ] 机制稿：§8.1/§8.2/§8.3、§9.1/§9.2、§11.2/§11.3、§0.1 摘要；历史入 §13。
- [ ] 实现稿：当前命令表删除 bind/writer/writer-handover/确认记录；历史附录；当前命令以 `COMMAND_HELP` 为准。
- [ ] 流程/skill：`task-flow`、`review-flow`、`instance-flow`、`session-flow`、`quick-reference`、`wf-start`、`wf-continue`、`wf-review`、`wf-review-action`、`wf-repair-loop`、`wf-bootstrap` 中相关句。
- [ ] 协议：`thresholds.json`、`states.json`、`repair.py` 帮助、`cli.py` activation 注释。
- [ ] `wf-framework-design.index.md`：按 gate 做词面/语义双向回扫，更新消费列。
- [ ] `validate-wf-docs.py`：加 skill authoring 路径检查、thresholds 退役 consumer 检查、states 退役概念检查。
- [ ] 若设计稿/机制稿有实质修订：更新机制稿 §0.1 输入摘要；`scripts/validate-wf-design.py` 全绿；`check-doc-refs.py` 0 problems。

## 5. 批次 E：回归与收口

### E1 T0（每次编辑后）
```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
```

### E2 定向
```bash
python3 scripts/validate-wf-docs.py
python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py
# 按改动模块：
WF_SUITES="<相关套件>" bash scripts/tests/wf_runtime/full/run_all.sh
bash scripts/tests/wf_runtime/repro/run.sh --group review --mode green --no-build
```

### E3 收口（时间允许）
```bash
find docs/workflows/wf scripts/tests \( -name "*.pyc" -o -name "__pycache__" \) -prune -exec rm -rf {} +
bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green
python3 scripts/build-wf-release.py --verify --verify-token-parity
```
- 发行树重建**不做**（版本由人发起）；`--verify` 若有差异，记录为“源树已改、发行树待发版”。

### E4 断言清单
- [ ] 每个删除/降级项至少一条正例 + 一条反例（或双模 repro）。
- [ ] 每个新增共享函数有直接单测；不得只靠端到端。
- [ ] 每个“只被测试引用”的函数已删或登记“为什么保留”。
- [ ] 文档闸门绿；`git diff` 只含本任务范围；无 `.pyc`/临时文件入库。

## 6. 审查与收口

- [ ] 本任务为复杂任务：`design.md`/`implement.md` 完成并经用户确认后才 `task.py start`。
- [ ] 执行完成后按 `trellis-check` 做规范/测试/跨层检查；按 `trellis-update-spec` 更新 `.trellis/spec/` 中受影响的契约（至少 `wf-delivery-discipline` 增本轮收敛条目）。
- [ ] 提交前重新跑 E1/E2；提交信息按仓库惯例；**只在用户明确同意后提交**。
- [ ] 不改 wf 版本/README 目标版本；不重建发行树；不推送。
- [ ] 若发现某项决定在实现中产生新问题，回 Plan 修改 PRD/design，不硬做。

## 7. 回滚点

| 批次 | 回滚方式 |
|---|---|
| A1 `project_id` | 恢复 config/review/repair/thresholds 与文档；旧键仍可读 |
| A2 `definition prepare` | 恢复 `prepare` 授权路径；旧准备记录仍可读 |
| A3 `implementation_cli` | 恢复 launch 硬要求与 `review_binding` CLI 分支 |
| A4 `changes-persisted` | 恢复 required 步骤与 `archive_precheck` 特判 |
| A5 启动/死代码 | 恢复 `startup_check`/`status`/`ensure_releasable`/侧车写 |
| B 路径/内容域/Trellis | 恢复 `match_declared` 调用与 Git literal；恢复 content_paths；恢复轻量检测 |
| C 复杂度/stop/拒绝项/read-scope | 恢复原 scope/stop/spec/review 校验 |
| D 文档/协议/机检 | 恢复文档/JSON/校验器；索引回扫 |
| E 测试 | 按批次回滚测试，不删除其他批次断言 |

## 8. 执行停止点

- 本文件完成后停止，等待用户明确“开始执行”。
- 执行中如遇以下情况立即停下并回报：
  - 现有测试基线有未登记的红；
  - 删除 `project_id` 发现真实消费者（除 review 暂存外的产品/工具/测试）；
  - `definition prepare` 旧记录在 `run create` 路径上仍被硬性消费；
  - `stop` 混合需要改 `handoff.wip` schema 版本（超出本设计）；
  - `changes-persisted` 删除 required 后最终门禁出现无法用 archive 后置替代的缺口；
  - `read-scope` 必填导致大量在途报告无法导入且用户不接受重出。
