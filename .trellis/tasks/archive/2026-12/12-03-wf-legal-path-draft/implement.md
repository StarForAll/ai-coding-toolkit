# 实施计划：合法路径分叉修复与 computed 字段回落

## 0. 启动与边界

- 任务：`.trellis/tasks/12-03-wf-legal-path-draft/`
- 实施模式：inline（主会话直接实现与检查；不派发 implement/check 子代理）。
- 不提交、不推送、不改版本号、不重建发行树；收尾提交等人工确认。
- 每个代码改动先写/补断言，再改实现；改完跑 T0，定向套件通过后再进入下一段。

## 1. 测试先行（红）

1.1 `scripts/tests/wf_runtime/test_archive_draft_preexisting.py`（新）
- 构造 `test_archive_draft_debug_projection.py` 同型夹具：`b.txt` 开工前已存在且命中触碰面。
- 断言默认 `_archive_draft(...)["entries"]` 的 commit 条目 `subject` 不含 `b.txt`；`facts.preexisting_in_scope == ["b.txt"]`。
- 断言 `cmd_archive --draft --include-preexisting` 的 commit 条目含 `b.txt`。
- 断言 `--from-draft` 转录默认草稿时不把 `b.txt` 并入。

1.2 `scripts/tests/wf_runtime/test_run_finish_skip.py`（新）
- 纯函数断言 `_skipped_result_allowed`：creation skip → True；decision + 判点首项 → True；decision + 非首项 → False；无 decision_source → False；必需步骤 → False。
- 若可行，补一个 `finish` 级断言：deferred→skip 的 run 在收尾 `allowed_kinds` 路径不报 `illegal_skips`（可用 `_allowed_result_kinds` 直接断言，避免复制 finish 的锁/写权前置）。

1.3 `scripts/tests/wf_runtime/test_step_contract.py`（扩展）
- 在 `ActionDependencyTest` 增加 `from: step` 场景：上游步骤 skipped，动作输入声明 `from: step`，步骤 `skip.downstream` 声明 `unused`/`replacement`；替代文件真实存在时 `check_step_contract` 不报 `action_dependencies`；替代缺失时报。
- 需要 mock `runs.load_run`/`runs.fixed_snapshot` 或构造真实 run 记录；优先用真实临时 run 记录，避免 mock 掩盖路径。

1.4 `scripts/tests/wf_runtime/test_approve_computed_fields.py`（新）
- `task-approve` 决定 `object_digest=""`、无 `artifacts` → 通过，记录里的摘要等于当前 PRD/产物。
- 显式错误 `object_digest` → `WF_APPROVAL_MISSING`。
- 显式错误 `artifacts` → `WF_APPROVAL_MISSING`。
- `--draft` 仍预填（回归）。

1.5 `scripts/tests/wf_runtime/test_archive_from_draft.py`（扩展）
- finish/commit 条目省略 `object_digest` 时 `_load_decision(fields=...)` 可通过；`cmd_archive` 不再因缺字段拒绝。

先跑这些用例确认红（或至少确认新断言在旧实现上失败），再改实现。

## 2. 实现顺序

2.1 `tasks.py::_archive_draft` / `cmd_archive`
- 默认 commit 排除 `preexisting_in_scope`。
- 新增 `--include-preexisting` 到 `archive` 的 flags/help/COMMAND_FLAGS。
- 预览文案改为“默认不带走；要纳入用 --include-preexisting 或手写 commit 条目”。
- 同步机制稿 §9.4 与设计稿 §4.2 的措辞。

2.2 `runs.py`
- 新增 `_skipped_result_allowed` 与 `_allowed_result_kinds`。
- `finish` 的 `declared_skipped` 使用它；`advance` 不动。

2.3 `check.py`
- `from: step` 分支在 `skipped` 时复用 `runs._declared_alternative` / `_replacement_path`。
- 失败 facts 带 `replacement`/`detail`。

2.4 `tasks.py::cmd_task_approve`
- `object_digest` 空 → 用 `prd_sha` 并写回；非空不等仍拒。
- `artifacts` 缺失/空 → 按复杂度选产物集现算并写回；非空漂移仍拒。
- help 文案改为“可留空，入口按当前 PRD/产物计算；--draft 预填”。

2.5 `tasks.py::cmd_archive`
- 决定加载用 `fields=("source","at","subject","choice","reason")`。
- help `field_notes` 改为 archive/stop 可省略 `object_digest`。

2.6 指引
- `quick-reference.md`：规划行补 `--draft → --from-draft`；检查行补 `--review-notes-draft` 与任务目录约束；收工行补 `archive --draft → --from-draft`；补 `task-knowledge`/`task-retrospect`/`spec` 入口。
- `wf-continue/SKILL.md:18`：`status` → `status --short`。
- `wf-review/SKILL.md`：补任务 id ≠ 目录名；轮次未 launch 就停止回报、不自行组装材料。

2.7 §1.1 / 机制稿
- 按 design §6 的六处改；同批更新 `wf-framework-design.index.md` 的消费位（如 checker 报缺）。
- 跑 `python3 scripts/validate-wf-design.py`，按报告修到绿。

## 3. 验证

- T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
- 定向：
  - `python3 -m unittest scripts.tests.wf_runtime.test_archive_draft_preexisting scripts.tests.wf_runtime.test_run_finish_skip scripts.tests.wf_runtime.test_step_contract scripts.tests.wf_runtime.test_approve_computed_fields scripts.tests.wf_runtime.test_archive_from_draft`
  - `WF_SUITES="r31_tests r68_tests r70_tests" bash scripts/tests/wf_runtime/full/run_all.sh`（按实际套件名调整；先 `--list --changed`）
  - 相关 repro：`bash scripts/tests/wf_runtime/full/repro/run.sh --no-build`（如适用）
- 设计检查：`python3 scripts/validate-wf-design.py`
- 文档检查：`python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh`
- 收尾复核：`git diff` 逐文件核对；`git status` 确认无无关改动；不提交。

## 4. 回滚点

- 2.1 / 2.2 / 2.3 / 2.4 / 2.5 各自独立；任一测试红先回退该段，不连带其他段。
- 2.6/2.7 是文档；若 checker 不绿，先修索引/消费位，不删规则迁就。
- 不在本任务内做 PRD Non-Goals 的任何改动。

## 5. 交付边界

- 完成后报告：改了哪些文件、测试结果、未做的候选、剩余风险。
- 等人工确认后才执行 `git add`/`commit`/`finish-work`。

## 6. 执行记录（2026-12-03）

已完成：

- P1-1：`_archive_draft` 默认 commit 排除 `preexisting_in_scope`；`archive --include-preexisting` 显式纳入；预览文案与机制稿 §9.4/设计稿 §4.2 同步；新用例 `test_archive_draft_preexisting.py`（4 条）。
- P1-2：新增 `runs._skipped_result_allowed` / `_allowed_result_kinds`，`run finish` 接受 deferred→skipped；按 advance 实际落盘形态（`decision` 字符串 + `decision_detail` 字典）读取；新用例 `test_run_finish_skip.py`（7 条）。
- P1-3：`check_step_contract` 的 `from: step` 复用 `_declared_alternative`/`_replacement_path`，consumer 候选同时含动作 id 与下游步骤 id；`test_step_contract.py` 新增替代/缺失/步骤声明三例。
- computed 字段：`task-approve --draft --out` 在草稿里固定 `object_digest`/`artifacts`，正式入口只消费/核对；手写缺摘要/产物仍拒；`archive` 决定可省略 `object_digest`；`task-check --review-notes-draft --out` / `--decision-draft --out` 直接写骨架；`--out` 只允许任务目录或 `.wf/.runtime/`，默认不覆盖（`--force` 覆盖）；新用例 `test_approve_computed_fields.py`（6 条）、`test_archive_from_draft.py` +1、`test_task_check_draft.py` +2、`test_archive_draft_preexisting.py`（3 条）。
- 轻量升复杂：`artifact_names_for` 在显式分级时不再沿用旧 `artifact_names`，避免漏绑 design/implement；新用例 `test_artifact_names.py`（3 条）。
- 验证来源身份：`verification_identity_problems` 增加 `input_refs` 比对；`test_r8_fixes.py` +1。
- 指引：quick-reference 补规划/检查/知识复盘/归档草稿步骤；`wf-continue`/`wf-finish`/`wf-repair-loop` 的 `status --short`；`wf-review` 补任务 id 与未 launch 的停止指引。
- §1.1：收紧两问缺一、全局前提、语义决定三处；补“机制算出的绑定字段由机制填”“骨架可直接消费”“可证明的规范化等价”；§8.2 增“归档提交面”与固定流转程序化的正反例；机制稿 §9.4 与 §12.2 同步。
- 验证：T0 全量（`unittest discover -s scripts/tests -t .`）通过；定向用例通过；`validate-wf-design.py` 绿（94/94 二值、14/14 三档、摘要 4/4）；`validate-skills.sh` 与 `check-doc-refs.py` 通过。
- 规范沉淀：`.trellis/spec/docs/wf-delivery-discipline.md` 新增 §6b（机制能算的绑定字段由入口填；draft 可落盘；验收矩阵与断言点）。

未做（按 PRD Non-Goals 留给后续任务）：

- `--task` 缺省、`plan-q` 紧凑作答、`review_environment` 批准期投影、两段式 Check、写权前置窄例外、`work-satisfied` 复用、AI 观察证据、机械修订自动等价类、review 主会话表单收缩。
- 其余决定骨架的 `--out`（`stop`/`authorize record`/`judgments add`/`task-knowledge`/`spec-update`/`review-decide` 的部分 draft）：本轮只覆盖批准/归档/Check 主链；design §1.1 已限定“未提供落盘的入口必须在 help 标明，且只允许按回显抄结构、不得要求手算摘要/锚点”。
- 未提交；等待人工确认后执行收尾提交。

## 7. 第二轮审查后的修正（2026-12-03）

- run finish skip：按 advance 实际落盘 `decision=<字符串>` + `decision_detail=<字典>` 读取；测试改为生产形态。
- Check 替代：consumer 候选同时含动作 id 与下游步骤 id；补步骤声明用例。
- approve 摘要/产物：恢复“draft 时固定、正式入口只消费”的绑定；手写缺摘要/产物仍拒；`--draft --out` 落盘。
- `--out` 安全：只允许任务目录或 `.wf/.runtime/`；默认不覆盖，`--force` 才覆盖；决定类 draft（approve/replan/rework/archive/check decision）同批支持。
- archive preexisting：单列为独立 commit 条目；默认草稿可直接消费，删除条目即不纳入（须处置路径）；移除 `--include-preexisting`。
- artifact_names：显式分级时不再沿用旧记录，修复轻量升复杂漏绑 design/implement。
- verification identity：补 `input_refs` 比对，来源声明漂移不再沿用旧 Check。
- 指引：wf-continue 的 draft 示例改为 `--out`；f1_ordinary 的 sampling 注释改为非门禁。
- 验证：T0 全量通过；定向 152+ 条通过；设计机检绿；skills/docrefs 绿。

## 8. 全部剩余项（2026-12-03 第二轮）

- `--task` 缺省：`dispatch` 在已绑定会话按绑定对象（任务/实例游标任务）补齐；显式值优先；help 统一改为“已绑定会话可省略”。新用例 `test_task_default.py`。
- plan-q 批量作答：`task-approve --plan-answers` 接受 map/array，入口展开为决定条目；未知编号拒绝。新用例 `test_plan_answers.py`。
- 可证明规范化等价：`task-approve --normalize-equivalent` 处理行尾/PRD 机读块 JSON 空白与键序/implement 进度勾选；语义变化仍拒绝。新用例 `test_normalize_equivalent.py`。
- 已有成果复用：`task-check --reuse` 记录路径/摘要，`work-satisfied` 核；越界/缺失/摘要变化拒绝。新用例 `test_work_reuse.py`。
- AI 观察证据：manual/直接验收接受 `source=ai:observation` + `observation.paths/digests`（项目内、存在、摘要匹配）；主观验收仍只接受人。新用例 `test_ai_observation.py`。
- 两段式 Check：`--prepare` 跑批准验证并保存 `execution.check_prepared`；`--finalize` 同锚点/内容复用，变化即 `WF_CHECK_STALE`。新用例 `test_check_publish.py` 的 prepared 判据与无 notes 准备段。
- 保留 WIP 窄例外：`task-new`/`task-approve` 控制记录可先建；`task-start` 以批准触碰面与保留 WIP 可证不相交为业务写入前置；重叠/未知仍 fail-closed。新用例 `test_wip_disjoint.py`。
- 主会话复核形制容错：`review-decide --form-tolerant` 只降 sources/finding_refs/report_review 形状、reliance/notes、缺报告评估；覆盖缺口/未关闭 blocking/结构缺失仍硬拒。新用例 `test_main_review_form_tolerant.py`。
- 其余决定骨架 `--out`：`stop`/`authorize record`/`judgments add`/`task-knowledge`/`spec-update`/`review-decide --plan-draft`/`--single-reviewer-acceptance-draft` 统一走 `write_draft_checked`（写权 + 安全落点 + 默认不覆盖）。
- 验证：T0 全量通过；定向 100+ 条通过；设计机检绿；skills/docrefs 绿。仍未提交，等待人工确认收尾。
- 收尾复核：`--normalize-equivalent` 同时更新 `plan.version` 与 `approved_version`（否则 `task-start` 会拿旧版本拒绝）；两段式复用判据抽成 `_prepared_check_matches` 并加 stale 用例；最终 T0 全量通过。

## 9. 第二轮审查修正（2026-12-03）

- **指引面同步**：`task-flow` 的 `task.plan-approved`/`task.work-satisfied`/`task.check-passed`、`quick-reference` 的规划/检查/收工行、`wf-continue` 的 Check/Finish/证据纪律、`wf-finish` 的 preexisting 行，全部补上 `--prepare/--finalize`、`--reuse`、`--normalize-equivalent`、`--plan-answers`、`--include-preexisting`，并写明决定草稿放 `.wf/.runtime/`、notes 放任务目录。
- **两段式不再缓存 manual not_run**：`run_check_execute` 增加 `skip_manual/only_manual`；`--prepare` 只跑 argv，`--finalize` 用当前答复重算 manual；复用只覆盖锚点已声明输入/内容（未声明 fixture/环境边界写进 help/设计稿）。
- **AI 观察人签闭环**：验证/验收项需显式 `observation_allowed: true`；执行段 `_manual_command` 与发布段 `validate_check_result` 同口径；未声明仍只接受 human。
- **草稿落点保护**：`_draft_output_path` 拒绝 `task.json`/`prd.md`/`design.md`/`implement.md`/`check-logs`；`--force` 只放开草稿目标；用例覆盖。
- **`--task` 缺省注入位置**：从子命令前改为追加末尾，保持 `authorize record` 等子命令/启用判据不变；用例覆盖。
- **plan-q 绑定**：answers 文件必须带 `prd_digest`（与当前 PRD 不符拒绝），空 choice 拒绝；用例覆盖。
- **复用纳入锚点**：`check.content_paths` 收 `execution.reuse.paths`，复用文件在 Check 后变化会使旧结论失效；用例覆盖。
- **保留 WIP 插单打通既有任务**：`bind`/`writer acquire` 也按已批准触碰面与保留 WIP 可证不相交放行；未批准/重叠/未知仍阻断；用例覆盖。
- **归档草稿默认不纳入 preexisting**：只作 `preexisting_suggested_entry`；`--include-preexisting` 或把建议条目加入 commits 才纳入；用例覆盖。
- 验证：定向 48 条通过；T0 全量通过；设计机检/skills/docrefs/quickref 通过。

## 10. 第三轮审查修正（2026-12-03）

- **测试漂移**：`test_acceptance_identity`/`test_review5_mechanisms` 的 `_manual_command` 调用补 `ctx` 首参；4 个 error 消失，T0 全绿。
- **task-start 用新批准范围判 WIP**：先按当前批准 PRD 重提取触碰面，再调 `assert_no_foreign_wip`，最后写快照；回 Plan 后旧快照范围不再参与插单判断。机械修订且触碰面逐条相同时，`_mechanical_reentry_snapshot` 复用旧快照。
- **机械修订保留旧 Check**：`--normalize-equivalent` 只改 `plan.version`，`approved_version` 保持旧值；`normalized_plan_version` 沿等价链归一回旧批准；范围未变时旧快照/旧 Check 锚点仍成立（不因格式修订重跑 Check）。人工机械修订路径本来就是 approved 旧值，行为对齐。
- **两段式输入身份**：锚点含 `verification_inputs_digest`；`--prepare` facts/记录显式回显 `inputs_digest`；未声明 fixture/解释器环境仍是边界（help/设计稿写明）。
- **观察证据进锚点**：`execution.observation_paths` 在算锚点前落盘，并进 `verification_inputs_digest`；证据文件替换会使旧 Check 失效。`observation.digests` 可省略，入口按 paths 机械补。
- **草稿覆盖保护扩展**：`authorization-*.json` 与 `review/**`（已导入报告）也拒绝 `--out --force`；用例覆盖。
- **归档草稿可见性**：`preexisting_suggested_entry`/`preexisting_note` 进 facts；`next_` 改为“默认未纳入，要接手显式加”，不再声称已单列 commit 条目。
- **观察准入指引**：`wf-continue` 增 Plan 时就判断 `observation_allowed`；digests 由入口机械补。
- 验证：定向 179 条通过；T0 全量通过；设计机检/skills/docrefs/quickref 通过。
