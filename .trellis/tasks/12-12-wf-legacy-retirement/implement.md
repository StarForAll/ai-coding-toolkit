# 实施计划：退役 wf 旧兼容层并修正 R9 采纳缺陷

> 本文件是执行计划，不是执行结果。用户批准本计划前不运行 `task.py start`，不修改产品文件。
> 所有批次共用同一工作树；不做破坏性 Git 操作；不提交、不推送，直到人明确同意。

## 0. 前置与基线

- [ ] 读 `.trellis/spec/docs/{index,wf-delivery-discipline,wf-design-revision-gate}.md` 与 `.trellis/spec/guides/{index,main-agent-initiative,review-phase-discipline}.md`。
- [ ] 记录基线：`git status --short`、`git diff --stat`、`validate-wf-design.py`、`validate-wf-docs.py`、T0 单元层结果。
- [ ] 记录本任务范围与延期项（PRD `Deferred / Follow-up`）；任何新增需求回到 PRD，不顺手扩面。
- [ ] 每个批次开始前把 `git diff` 存到 `tmp/wf-legacy-retirement/<batch>.patch`（gitignored），作为只回退该批的现场；不使用 `git reset --hard`/`checkout --`/`clean`。

## 批次 A：charter 与文档真值（同批，先做）

- [ ] charter `:28` 按已确认措辞改写：对象由显式 `--task`/`--run` 指定，跨会话接续由任务记录承载；不设持久会话绑定、会话身份或项目写入权记录。记录 T7.3 的缺口/影响/出口。
- [ ] 设计稿：§1.1（绑定/写权措辞）、§1.3（对象键与旧绑定）、§2.1（纳入范围）、§4.4（写入权/交接）、§5.3（运行态记录/归档分层）、§5.4（启动校验/非法组合）、§5.5（repair）、§5.6（就绪/挂起）、§8.1（交付单元）、§8.2（场景行）逐段重写为当前语义，不叠“已退役”补丁。
- [ ] 机制稿：§0.1 输入摘要（charter/design/index 的 SHA）、§1.3 删除 debug 声明链残留句、§1.4（会话/准备/writer 表）、§5.2（启动顺序③/⑧标签与 writer 项）、§5.4/§5.5、§10（运行态）、§13 删除历史章。
- [ ] 索引：重写“对象键与旧绑定”“项目写入权”“启动校验”“归档分层”等消费点与词面列；不得让旧语义继续“已核对·有消费”。
- [ ] `wf-framework-implementation.md`：按 `wf-delivery-discipline.md` §30 给历史契约节状态横幅，明确旧 writer/acquire/bind/slots 不再是当前判据；若同段仍是当前入口说明，则重写而不是留横幅。
- [ ] 机检：`validate-wf-design.py` 的 charter/定义/退役句/§1.1 所有权/索引短语检查同批更新；`validate-wf-docs.py` 的 retired terms/known-drift 同批更新。
- [ ] T7.5：charter/design 修订后交**未参与修订的会话**复审（subagent 或人另开会话）；复审声明覆盖轴与未覆盖项，结论只按已覆盖轴表述。
- [ ] 验证：`validate-wf-design.py`、`validate-wf-docs.py`、`check-doc-refs.py` 绿；机制稿 §0.1 摘要与正文一致。
- 回退点：A 批只动文档/机检，失败只反该批补丁；不进入代码批次。

## 批次 B：对象键与 session 层退役

- [ ] `session.py`：删 `session_key`、`load_binding`、`check_platforms`；保留 `runtime_path/load_runtime/update_runtime/pending_action/stop_request`，注释改为“对象键侧车”。
- [ ] `cli.py`：`Context.session()`/`key()` 收敛对象键；删除 `_stateless_session` 的 `identity/activation/instance_id`；新增/保留 `object_ref()`；删 `writer_snapshot`/`ready` 的 writer 读取；`status` 去掉 `binding.instance_id`。
- [ ] `tasks.py`：`startup_check` 第①步用 `object_ref()`；第②步改为核对象记录（无对象 skipped），不再核 writer；`_instance_startup_probe`/`bind_task_for_write` 用 `object_ref()`；`stop_work` 去掉 `load_binding`。
- [ ] `runs.py`/`gates.py`/`check.py`：所有 `load_binding` 读点改 `object_ref()`；实例归属仍由 `write_scope` 判定。
- [ ] `inspect`：删 `_binding_record_view`、`bindings_present`、`_reference_view` 的 bindings；`repair` 删 `.wf/session-bindings/` 允许面/恢复；`scope` 控制面删除该前缀；`wf_release_common.GITIGNORE_MANAGED` 删除该行。
- [ ] 测试：改 `test_binding_pointer.py` 等为对象键断言；新增“无 session-bindings 也能 stop/status/inspect/repair”回归。
- 验证：T0；`status`/`stop`/`ready`/`inspect` 的显式对象路径；实例 `write_scope` 正反例。
- 回退点：B 批只动对象解析；若实例门禁回归失败，只反 B 批，不带入 C。

## 批次 C：writer.json 退役、journal 唯一

- [ ] `maintenance.py`：保持 append-only journal；新增/复用派生函数：`receipts_from_journal(root)`、`expected_digests(entries)`；不引入第二事实源。
- [ ] `tasks.py`：`task_receipts` 只读 journal；`vendor_dirty` 的 expected 从 `changes[].after` 取；删除 `receipt_expected_digests` 的 operation 前缀匹配；`startup_check` 不再读 writer。
- [ ] `writer.py`：删 `require_supported`/`initial_record`/`maintenance_acquire`/`release`/`bump`/`receipt_state`/`receipt_expected_digests`/`DISPOSED_KINDS`；`owner_ref` 移到 `actions.py`；更新 `dev-manifest.json` 删除该资产。
- [ ] `install.py`：删 `_first_install_takeover`/`clear_legacy_writer_state`/writer 创建/预览行；维护标记 + journal；自检失败用 marker abort。
- [ ] `bin/repair.py`：删 `--dispose`、`dispose_plan/preview`、`_repair_writer`、writer 预览/ledger；保留维护标记/锁/记录修复。
- [ ] `bin/uninstall.py`：删 writer observation/block/idle 回写；维护标记 + journal。
- [ ] `scripts/wf-dev-deploy.py`：删 `wf_writer` 依赖；用 `wf_maintenance` marker + journal；自检失败不写 checkpoint。
- [ ] `cli.py`：删 `writer`/`writer_record_facts`/`require_held` 的 writer 部分；`status` 只投影 journal/维护标记。
- [ ] `scope.py`：控制面删除 `.wf/writer.json`。
- [ ] `wf-cli/main.py` 与 `wf help repair`：删 `--dispose`；README/设计稿/机制稿/维护流程同步。
- [ ] 测试：全新安装无 writer；删除 writer 后 `status` 不 blocked；journal 回执/vendor_dirty；repair 预览不再有 writer；dev-deploy 自检。
- 验证：T0 + install/uninstall/repair/dev-deploy 定向套件；`rg writer.json` 只剩历史文档/分析。
- 回退点：C 批最大；若 journal 回执/卸载回归失败，只反 C 批；A/B 保留。

## 批次 D：旧命令/旧协议/直批通道

- [ ] 删 `enable`（`cmd_enable`/help/dispatch/args/`_doctor_facts`）；`status` 保留 Trellis/平台事实；`check_platforms` 删除。
- [ ] 删 `confirm-executor`（`cli.py`/`bin/wf.py`/help/args）；更新 `full/README.md` 宿主前置条件与相关测试：`full/f1_ordinary.py`、`full/cp2_tests.py`、`full/cp5_b12.py`、`full/d1_tests.py`、`full/d1_wf_tests.py`、`full/r90_tests.py`、`full/p5_v1.py`、`full/p5_f0.py` 的 `enable` 调用改 `status`；`full/r1r2_tests.py` 的 confirm-executor 段与 `full/repro/_executor_set.py` 按“命令已删除”改写或删除；`full/README.md` 的宿主前置条件删除 confirm-executor；`test_install_python_choice.py`、`test_trellis_gate.py` 与 `test_explicit_object.py` 的 enable/confirm 文案同批改。
- [ ] 删 `dep --op`；保留 `dep add/rm`。
- [ ] 删 `review-context --full`、`review-import --slot/--report`、`wf-review-v1` 旧协议/`REPORT_FIELDS`/非 minimal skeleton；`read_report/report_input_problems` 只接受最小协议。
- [ ] 删 `LEGACY_DISPOSITION_MAP`、`external_pending_unchecked`、`legacy_unverifiable`、`implementation_clis`、launch `slots: []`、旧 diff/exclusions 形状、正文 `reviewer-id`/`source-cli`。
- [ ] 删直批：`task-approve --approve`/`--seen-digest`、`archive --commit-delivery`/`--seen-paths`、`task-check --accept`/`--seen-digest`/`--seen-plan-version`；保留 `--decision`/`--draft`/`--from-draft`/`--decision-draft`，draft 由入口填摘要/路径。
- [ ] 删 `--strict-form`；`task-knowledge --changes-draft` 改 `operation/old_paths/new_paths`，`--changes` 只接受该形状。
- [ ] 用法码：`cli.py:99/2126/3937`、`tasks.py:3137`、`runs.py:1256` 等改 `WF_USAGE_INVALID`；`WF_IDENTITY_UNRESOLVED` 删除产生点；码表保留 retired，更新过时 exit。
- [ ] 文档/技能：quick-reference/session-flow/review-flow/wf-review/wf-review-action/wf-repair-loop/wf-start/wf-finish/control-flow/task-flow/instance-flow/maintenance-flow 同步；删“写权/绑定/槽位未到/旧五轴可读/旧绑定只读”的兼容承诺。
- 验证：拒绝矩阵（旧命令/旧旗标/旧协议/legacy knowledge 全部明确拒绝）；draft 路径批准/验收/归档；T0 review/CLI 套件。
- 回退点：D 批可按命令面拆分；失败只反相关文件，不把旧分支以“临时兼容”加回。

## 批次 E：R9、assertion_ref、知识/码表

- [ ] `tasks.post_pass_adoption_record`：只在 `check.result=="pass"` 写；形状加 `passed_anchor`/`anchor`；去掉每轮一次硬拒；`by` 不再读 session provider。
- [ ] `gates._post_pass_adoption`：按 round/passed_anchor/current anchor/time 匹配；`review_binding` 不 early return，继续核报告摘要/最新轮。
- [ ] 新增/改写四条回归：采纳后新开轮、报告替换、失败 Check、同内容复检。
- [ ] `assertion_ref`：`finding-refs` 并入 `report_input_problems`；`report_skeleton` 最小尾注、`wf-review` 写 blocking 必填；lint/import/decide 同判据测试。
- [ ] `knowledge_changes_problems`/`--changes-draft` 同步；旧 `{action,path}` 明确拒绝。
- [ ] `codes.json`：保留 retired 项，更新 `WF_OK`/`WF_BINDING_MISMATCH`/`WF_WRITER_BUSY`/`WF_WORKSPACE_UNRESOLVED` 等过时文案；`states.json` next 文案如仍指旧命令则同批改。
- 验证：R9 四例、assertion_ref 三入口一致、用法码矩阵、knowledge draft 提交。
- 回退点：E 批逻辑集中，失败只反 E；不改 A–D 的删除。

## 批次 F：`stop` 语义与术语/help

- [ ] `tasks.stop_work`：每条决定按自身 `choice`+`subject` 解释；`commit`/`keep` 可任意顺序混用；`reverse`/`transfer` 不接受 keep；重叠仍拒；删“第一条 commit/后续 keep”位置规则。
- [ ] `cli.cmd_stop --draft`：预填不再依赖位置语义；`wf help stop`/`control-flow`/`wf-continue`/`wf-finish` 同步。
- [ ] `task-check` help 按模式分组（prepare/finalize、accept/decision、run-verification、adoption、reuse、exclusion、logs、self-review、notes）；不改机制。
- [ ] 术语：文档/技能/help 统一“报告标识/agent”；“候选唯一性”→“执行候选事实（多候选合法）”；删除“写权只作诊断/绑定只是提示”重复否定句（保留一句“不存在 writer/绑定”的定义）。
- 验证：stop 混合 commit/keep、reverse+keep 拒绝、重叠拒绝；`validate-wf-docs.py`/help contract。
- 回退点：F 批独立；失败只反 F。

## 批次 G：测试、校验、全量证据

- [ ] 更新受影响的 `scripts/tests/wf_runtime/**`、`full/**` 套件、`full/candidate-audit.json`（脚本摘要与覆盖）；不通过放宽断言换绿。
- [ ] T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`（重定向日志，取真实 `$?`，核对 OK/FAILED）。
- [ ] T1：`bash scripts/tests/wf_runtime/full/run_all.sh --list --changed` 看建议；`WF_TAGS=review bash .../run_all.sh`；按受影响面跑 `WF_SUITES`。
- [ ] T2：`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green`（+ 单元层）。
- [ ] `validate-wf-design.py`、`validate-wf-docs.py`、`check-doc-refs.py`、`validate-skills.sh`。
- [ ] 发行门禁：`build-wf-release.py --verify-token-parity`；`--verify` 只在人同意重建发行树/版本后作为发行门禁。未同意时记录“源树领先发行树”的预期差异，不伪造通过。
- [ ] grep 验收：R4 列出的旧符号/旗标/字段在 `payload/**`、`workflows/**`、`skills/**`、`wf-cli/**` 零命中（历史分析/归档任务除外）；`writer.json`/`session-bindings` 只在历史文档出现。
- [ ] 最终 diff 全量复核：无顺手重构、无兼容补丁、无未登记延期项；`git status` 只含本任务范围。

## 批次 H：收尾（等待人）

- [ ] 汇总：改动文件、删除项、行为变化、测试/校验结果、未覆盖项、延期项。
- [ ] `trellis-check` 自检（inline：主会话直接执行），`trellis-update-spec` 更新 `.trellis/spec/docs/wf-delivery-discipline.md` §29/§30/§31（旧报告明确拒绝、writer 辅助删除、码表 retired 口径）。
- [ ] **停止**：不 `git add`、不 commit、不 push、不 bump 版本、不重建发行树；等人明确同意提交后再执行 Phase 3.4。
- [ ] 若人要求发布：另取版本/bump/发行树重建授权，按 T3 流程执行；不与本任务提交混批。

## 验证矩阵（最低）

| 面 | 命令/断言 | 期望 |
|---|---|---|
| 单元 | T0 全量，日志 + `$?` | OK，零失败 |
| 机制定向 | R9/审查/维护/安装/stop 相关 `WF_SUITES` | 全绿 |
| 全量 | `run_all.sh --full --repro green` | 全绿；套件断言同批改写 |
| 设计/文档 | `validate-wf-design.py`、`validate-wf-docs.py`、`check-doc-refs.py`、`validate-skills.sh` | 全绿 |
| 行为 | 无 writer 安装/status/journal；R13 拒绝；R9 四例；usage 码；knowledge draft；stop 混合 | 断言通过 |
| 残留 | `rg` 旧符号/旗标/字段 | 当前产品面零命中 |

## 风险与回退

- **writer→journal 未接上**：C 批必须先加 journal 派生、再删 writer；`task_receipts`/`vendor_dirty` 有回归后才删 writer.py。
- **gitignore 托管段冲突**：不做通用迁移；发布说明写“重装或人工替换托管段”。dogfood 项目手工处理。
- **旧报告不可读**：用户已接受；发布说明写清；在途任务开新轮，不恢复旧协议。
- **full 套件历史断言**：只改断言与夹具接口，不把“旧行为”留在套件里；套件改写清单写进提交说明。
- **文档回扫遗漏**：A 批先做，G 批用 `validate-wf-docs` + `rg` 双查；索引/§0.1 摘要同批。
- **回退**：每批 `git diff` 存 `tmp/`；失败只反该批补丁，不用 `reset --hard`/`checkout --`/`clean` 丢弃任何未提交工作。

## 完成定义

- 所有 AC 通过；T0/T1/T2 与四个校验器绿；grep 验收通过；最终 diff 经人复核。
- 没有以“兼容旧版本”为理由保留的分支、降级路径或文档承诺；延期项在 PRD 明确登记。
- 未提交、未推送、未 bump 版本；提交收尾只在人明确同意后执行。
