# r4 有限范围开发正确性与恢复性修正（2026-12-19，authoring 证据）

基线（修改前）：`HEAD=aa1851559de0b33a39bba03d57b224a395c12136`（tag `wf-v0.0.89`，工作区干净）；
`docs/workflows/wf/README.md` 目标版本 `0.0.89`；`docs/workflows/wf-release/wf-release.json` version `0.0.89`；
`dev-manifest.json` version `0.0.0-dev`。本轮未改版本、未动发行树、未提交。

## 1. 修复前复现（隔离临时项目 / 直接调用真实函数）

- **P1-1 第二次内容核对失败**：临时 Git 项目预检通过 → `git add` 后外部改写并重新暂存 → 第二次
  `_require_expected_delivery` 失败。旧输出 `WF_PERSISTENCE_FAILED`，`index_untouched=true`，
  但索引里 `a.txt` 已变成外部内容（`v3 external`），HEAD 未前移，用户无关暂存保留。
- **P1-2 旁系损坏记录**：活动任务 `t-b/task.json` 写成 `{broken` 时
  `shared_knowledge_index(ctx, "t-a", [".wf/spec/index.md"])` 直接抛
  `RecordInvalid: invalid json`；归档草稿调用链同源。
- **P1-3 开工输入身份**：`consume_at=start` 验证在锁外读旧 `fixture.txt` 并改写它，旧 `task-start`
  返回 `WF_OK`、任务进入 `execute`，旧绿结果写入开工事实。
- **P1-4 无关保留 WIP**：任务 A `stop --keep src/calc.py`，任务 B 触碰面 `docs/notes.md`；
  B 的 `status --task` 的 `startup.workspace.status=blocked`，`blocking` 列出 A 的 `src/calc.py`。

## 2. 修复后对照

- **P1-1**：第二次核对失败进入与 `git add`/`git commit` 相同的恢复协议；回执
  `index_untouched=false`、`index_restored=true`、`index_restore_detail.problems=[]`；HEAD 不变，
  只撤销仍能归本次操作所有的索引修改：以 `git add` 前的工作树身份为“本次操作写出的索引”，
  之后被外部（如用户 `git add -p`）重新暂存的同路径条目保留在索引中并列入
  `index_restore_detail.preserved` / `index_preserved_external`；工作树外部修改保留，
  用户无关暂存（`other.txt`）原样。
- **P1-2**：`shared_knowledge_index` 逐条捕获 `RecordInvalid`/`OSError`，写入
  `unreadable[{task,path,reason}]` 与 `uncertain=true`，继续计算其他可解析写者；无共享索引提交
  时返回 `{}`；旁系损坏只作事实，不单独阻断草稿/正式归档（对齐设计稿 §4.2）。草稿/摘要/
  文本/JSON 均显示 `unreadable`；提交共享结构文件时另按本次索引 diff 的新增指针核对引用规则
  文件是否随本次提交或已在 HEAD 入库（`shared_structure_missing_references`），发现真实缺项
  才以 `WF_RECORD_INVALID` 阻断。
- **P1-3**：开工结果保存 `input_refs` 解析结果、`inputs`（digest/cause/reason）与
  `inputs_digest`（与 Check `verification_inputs_digest` 同域 `wf-verification-inputs-v1`）；
  锁内重核输入身份变化返回 `WF_VERIFICATION_UNREADY`，任务保持 `plan/not_started`；输入稳定后
  重跑 `task-start` 成功。manual 仍为 `human_required`，不执行。
- **P1-4**：`startup_check` 按当前任务批准触碰面过滤（字面优先匹配走 `paths.match_repo`）：
  与当前触碰面相交的**登记**保留 WIP 仍 `blocked` 并点名路径；不相交的登记保留 WIP 与
  未登记的同伴在途交付（保持 2026-12-08 人裁）进入 `peer_wip`/`other_task_wip`、`status=ok`、
  `blocking=[]`；相交 `blocked` 的提示明确不是 `task-start` 门禁（可先做不相交工作，
  提交/Check 这些路径前处置），不再覆盖完整/短视图实际可执行的下一步；写命令实际门禁未改
  （相交时 `task-start` 仍可执行）。

### 本轮复审追加修正

- **P1-1 同路径外部暂存保护**：恢复协议新增 `expected_after` 判据，只恢复仍等于本次操作
  索引状态的条目；外部重新暂存条目保留并报告。该规则统一用于第二次内容核对失败、
  `git add` 失败、`git commit` 失败与提交树不符回退成功后的索引恢复；G07 与运行时测试
  （含三种失败出口的外部同路径暂存）同步断言保留。
- **P1-2 失败操作后无关提交不阻断新决定恢复**：archive / stop / task-abandon 的“新决定替换
  旧计划”条件不再要求整个 HEAD 未前移，只看原操作是否已产生不可逆业务副作用（及已证明提交
  偏离）；分支上的无关提交只作事实。新增验收 `R321` 覆盖三种入口：失败后无关提交 → 改内容
  并给新决定 → 恢复成功且无关提交保留。
- **P1-2 历史落地判据**：业务段是否已落地改为按计划起点之后的提交标记（`wf: complete`/
  `wf: wip`/`wf: abandon` + `wf-task: <id>`）与固定路径内容在历史提交树中核实，不再用今天
  HEAD 的内容冒充历史；优先使用稳定的 `wf-task` trailer（标题被 commit-msg hook 加工仍可识别），
  标题只作 trailer 缺失时的辅助标记；历史读不到（`head_before` 不可达等）返回 unknown 并
  以 `WF_HISTORY_UNRESOLVED` 阻断替换/续做，不把未知当作未落地。后续提交修改同一文件不会把
  已落地业务段误判为未落地。`V07` 扩展覆盖“业务已落地 → 同文件后续提交 → 只补记录段且新决定
  不能替换已落地旧计划 + commit-msg 前缀加工”。
- **P1-4 status 下一步与写入口一致**：`workspace=blocked` 只作相交冲突诊断，不再把
  “先处置 WIP”覆盖到 `status`/`status --short` 的实际下一步；G10 增加“相交时 `task-start`
  仍成功”的断言。
- **2.1 混合共享文件**：保留设计稿 §4.2 / 机制稿 §3.5 的整文件提交契约（审查 b 明确认可）；
  草稿新增 `shared_paths_detail`，逐路径列出对方待交付任务、`other_task_pending`、
  `other_task_approved`、diff 摘要、`included_in_commit` 与整文件影响说明，摘要与 `next`
  明确“本次确认会整文件带入”，由 AI/人在预览中看实际 diff 决定是否接手。
- **2.2 旁系损坏与共享 spec**：实现已向设计稿 §4.2 对齐：`unreadable` 只作事实，不再因任意
  旁系坏记录阻断正式归档；新增 `shared_structure_missing_references` 按本次共享结构文件
  相对 HEAD 的新增指针与提交内容核对真实缺项，仅在引用规则文件未随本次提交/未在 HEAD 时
  阻断。G08B 更新为“损坏记录不阻断、`unreadable` 事实保留、本任务规则随共享索引入库”，
  并新增 `SharedStructureMissingReferencesTest` 钉住真实缺项判据。
- **2.2 共享索引缺项可处置与记录段顺序**：草稿新增 `shared_missing_references`（含
  `structure`/`referenced`/`owner_task`），摘要与 `next` 列出缺失指针及处置（显式加入 commit
  条目一起提交，或让所属任务先提交/移除指针拆分索引）；正式归档允许在 commit 授权显式覆盖
  缺失规则时将其纳入本次提交；业务段已落地只剩记录段时先识别落地阶段，不再用当前工作树的
  共享索引引用阻断记录续做。新增 `R323`、`R324` 验收覆盖。
- **纯记录续做的检查顺序**：archive 在 Finish 验证就绪、当前待提交路径/授权覆盖之前先识别
  原操作与业务落地阶段；业务段已落地时跳过这些业务段检查，`changes_persisted_fact` 也按固定
  计划业务路径而不是当前待交付面核持久化。新增 `R325` 覆盖 B 在 A 原模块目录新增未提交文件
  时 A 仍只补记录。
- **共享索引扩张不得绕过 Check 内容域**：缺失规则被显式加入 commit 前必须已在当前任务
  `check.content_paths` 核验域内；否则以 `WF_CHECK_FAILED` 拒绝并给出“先扩面/纳入交付并
  重跑 task-check”或“按实际 diff 拆分共享索引”的出口。`R323` 更新为验证：只追加 commit
  条目会被拒，扩面并重跑 Check 后才能一起提交。
- **历史落地按动作标识定位并复用范围核对**：archive/stop/abandon 的提交写入当前动作
  `wf-chain-head`（`_chain_trailer` 优先当前 action），恢复用 `action_id` + `wf-task` 定位
  本次操作提交；命中后复用正常提交的固定路径内容与“提交不得含固定清单外路径”核对，不符
  返回 `violating` 并报告 `changed`/`extra`，不当作已核实业务段；新增对应运行时测试。
  历史违规若已由人合法处置（记录中同一提交的 `commit_failure` 经 `_commit_failure_resolution`
  核实为 resolved），按当前 HEAD 是否满足固定内容继续判定，不重复阻断 `V03` 的恢复路径。
- **首次归档提交后核验使用固定清单**：`changes_persisted_fact` 在 archive 始终按计划固定
  业务路径核对，不再回读当前全部待交付路径把开工前未授权接手的旧改动当漏交付；新增
  `R326` 覆盖旧改动保留工作树、首次归档成功。
- **恢复发现的异常提交进入失败事实**：`_raise_plan_landing_violation` 在无同提交
  `commit_failure` 时登记失败事实（stage/operation/expected/changed/extra），后续人工
  revert 并恢复预期内容可由既有解除判据解除，不再重复扫描同一历史提交；新增运行时测试
  覆盖登记与解除。
- **草稿共享索引指引与正式门禁一致**：草稿摘要/next 不再要求直接追加 `commit.subject`；
  明确给出“各自交付按实际 diff 拆分共享索引”与“确需合提先纳入交付范围并重跑 task-check，
  Check 覆盖后再确认提交”两条真实出口；`R323` 增加草稿指引断言。
- **stop 提交共享索引复用引用完整性核验**：stop `choice=commit` 实际提交共享结构文件时
  同样调用 `shared_structure_missing_references`，发现悬空指针以 `WF_RECORD_INVALID` 阻断并
  指出缺失文件/所属任务；不要求 stop 通过完整 Check，暂停仍走 `task-pause`。新增 `R327`。
- **stop/放弃预检先于固定计划**：首次 stop / task-abandon 在实际保存待恢复计划与固定索引
  内容之前完成只读引用核验；失败不留下待恢复计划，用户拆分共享索引后同一决定可直接重试，
  task-pause 也不会保留未执行的提交计划。`R327` 增加“失败后无 pending_operation、暂停
  回执无残留计划、拆分后重试成功”断言。
- **放弃与实例终止提交复用引用核验**：task-abandon / run terminate 共用的 `_apply_abandon`
  在实际提交业务文件前调用同一引用完整性核验；失败以 `WF_RECORD_INVALID` 指出缺失规则，
  放弃仍可选择 retain 保留现场或只提交引用完整的部分成果；放弃预览也显示
  `shared_missing_references`。新增 `R328` 覆盖阻断与保留现场路径。
- **恢复失败事实区分本地保存与 Git 入库**：恢复发现的异常提交登记 `commit_failure` 后，
  回执使用 `failure_fact_saved_locally` / `failure_fact_git_persisted` /
  `failure_fact_persistence=local_worktree_only` 明确当前只写工作树 task.json，尚未进入 Git
  历史；不再复用 `failure_fact_persisted` 的 Git 已入库语义。
- **实例终止预览与写 closing 前预检**：`run terminate --preview` 的子任务条目带
  `shared_missing_references`；正式终止在写 closing 前按实际提交授权集合（已有放弃计划则按
  固定计划路径）复用共享引用核验，失败零写入且不冻结子任务普通写入口；改为保留现场后可完成
  终止。新增 `R329` 覆盖预览、预检失败、暂停可用与 retain 后完成。
- **删除/改名导致的旧链接悬空**：`shared_structure_missing_references` 同时检查本次提交是否
  删除/改名了规则文件，而提交后的结构文件（含未随本次提交的 HEAD 版本）仍保留旧链接；
  与本次提交无关的历史悬空链接不阻断。新增 `R330` 覆盖“只提交规则删除、索引保留”的阻断
  与同步提交成功，并增加删除/索引同步/旧悬空链接运行时测试。
  P0 旧版兼容/实例系统/人工签署/强制审查与码名调整属更大范围设计决策，不在本轮有限修正范围。

## 3. r4 中先验证的项目

- **执行器失效后的控制面恢复**：临时项目 `project-config.json` 的
  `python_executable="/nonexistent/python-broken"` 时实测：
  `.wf/bin/wf.py --version`/`help` 返回 `WF_OK`；`wf.py repair`/`uninstall` 正常转交并执行
  （`repair --json` 返回预览、`uninstall --json` 返回预览）；直接 `repair.py --help` /
  `uninstall.py --help` 正常；`status` 返回 `WF_EXECUTOR_UNCONFIRMED`（配置规则本身）。
  未出现“恢复入口本身被失效执行器阻断”，**不修改执行器解析链**。
- **WF_SEMANTIC_DECISION 误用**：当前 0.0.89 对暂停/挂起/未完成动作已使用
  `WF_ACTION_INCOMPLETE`（`test_pause_suspend_route.py`、验收 `R316`）；未复现“暂停/挂起/机械可解
  状态仍返回 WF_SEMANTIC_DECISION”。其余剩余站点为真人判/冲突/升级类语义决定，未扩大改动。
  `scripts/tests/wf_review` 的 6 条旧断言仍期待 `WF_SEMANTIC_DECISION` 或缺少 gap-acceptance 的
  Check 绑定字段（产品现返回 `WF_RECORD_INVALID`/`WF_ACTION_INCOMPLETE`/`WF_USAGE_INVALID`）；
  已按当前产品契约同步修正测试（不改产品错误码）：`wf_review` 456 例 OK。

## 4. 验证

- `scripts/tests/wf_acceptance/run.py --deploy dev`：**135/135 通过**（含新增 `R321`、
  `R323`–`R330`、`G07`–`G10`；`G04` 等既有场景保持通过）。
- 验收运行器并发：`run.py --jobs`（默认 `min(4, CPU)`）用独立工作进程 + 每场景独占临时根
  并行执行；完整 135 场景 `--jobs 4` 实测 **135/135 通过，耗时 789 秒**（原串行约 40 分钟），
  报告仍按场景选择顺序汇总。
- `python3 -m unittest discover -s scripts/tests/wf_runtime -t .`：**保持宿主 HOME（不隔离
  HOME；遵循 `full/README.md` 的宿主前置契约）**、无并发测试进程时串行
  **2503 例 OK（skipped 43）**（最近一次单独全量运行；本轮新增的 3 个共享引用测试已随全量
  `scripts/tests` 3159 例通过；单独的 `wf_runtime` 全量复跑被用户取消，未重复执行）；
  `test_template_cache` 单模块 36 例 OK。
  完整套件必须串行运行：`wf_fixture.sh` 使用固定的 `/tmp/wf-test-fixtures-<uid>.lock` fixture
  lease，`fixture_scope` 还使用共享 `~/.cache/wf-test-run`（`full/README.md` 已登记并发警告）。
  并发占用时的可观察链条：另一个 harness 持有 fixture lease → `wf_fixture.sh` 输出
  `FIXTURE-REFUSED: another wf harness owns the shared fixture lease` → `template_cache._build`
  抛 `模板构建失败：bash` → publish 退出码 1（尚未到达故障注入窗口的 97 退出点）→
  `test_w1_to_w5_and_f1_real_publisher_windows` 的 97 断言失败；这是环境 lease 竞争，不是
  产品源码回归。独立审查在并发环境中还观察到 `test_o1_staging_orphan_is_owned_and_safe_legacy`
  失败，输出 `TEMPLATE-CACHE-FAILED: 模板维护忙：另一个 wf harness 持有 fixture lease`，
  以及完整 `scripts/tests` 的 `FIXTURE-REFUSED` 类失败；同一无并发环境串行复跑均通过。
  skip 计数随环境为 43/45。
- `python3 -m unittest discover -s scripts/tests -t .`：**独占 fixture lease、保持宿主 HOME
  串行 3159 例 OK（skipped 43）**（含修正后的 `wf_review` 456 例）；并发占用 fixture lease
  时出现的 `FIXTURE-REFUSED` 失败不是产品回归，已在上面记录根因。
- `scripts/build-wf-release.py --verify`：按预期 `FAIL byte reproduction differs`（源码领先 0.0.89，
  发行树未改写；差异文件为 `wf-release.json`、`check.py`、`cli.py`、`tasks.py`）。
- 全量公开验收：当前产品源码与场景文件冻结后运行 `scripts/tests/wf_acceptance/run.py
  --deploy dev` 得到最终汇总 **127/127 通过（`ACCEPT_RC=0`）**；独立审查 b 在上一候选上
  也运行得到 126/126 通过；独立审查 a 因环境中其他长期运行进程未取得最终汇总。
- 作者测试命名同步：`wf_review` 旧错误码断言修正后，测试名
  `test_missing_parts_is_a_decision_not_a_pass` / `test_anchor_error_is_a_decision`
  改为 `test_missing_parts_is_record_error_not_a_pass` /
  `test_anchor_error_is_record_error_not_a_pass`，与断言语义一致（产品代码未改）。
