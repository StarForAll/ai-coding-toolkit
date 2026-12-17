# 控制流收敛修复（2026-12-17，基线 wf 0.0.84 / HEAD `8542b630` / 最近产品提交 `3ea2bca6`）

> 作者侧分析与证据；不进入 `payload/`、`skills/`、`dev-manifest.json` 或任何安装资产。
> 本轮不升版本、不提交、不推送、不手改 `wf-release/`。

## 1. 事实的权威来源、有效期与恢复规则

| 事实 | 权威来源 | 有效期 / 失效条件 | 写入者 | 读取者 | 恢复规则 |
|---|---|---|---|---|---|
| 人的操作决定与授权身份 | Decision 文件 / `--from-draft` 回显；`finish_decision`、`commit_grants`、`disposition` | 决定内容摘要（`decision_digest`）相同即同一操作；新决定只能在首个不可逆副作用前替代 | `archive` / `stop` / `task-abandon` / `task-replace` / `run terminate` | 计划固定、提交守卫、恢复入口 | 同一决定重放只消费首次固定内容；已落地后不得用新决定改写历史 |
| 已授权路径、固定内容与日志证据 | 操作计划 `segments.*.paths/expected_ids/files/logs`；`archive_record_files` | 首次不可逆副作用前固定；内容/Index/工作树/HEAD 任一偏离即失效 | 首次执行（`archive`/`stop`/`abandon`） | `_commit_paths`、`_verify_fixed_record_files`、`verify_record_identity`、恢复入口 | 恢复原字节后按同一计划续做；改内容需新决定且须在未落地阶段 |
| 当前 Check、审查、批准、必需产物有效性 | `gates.evaluate(before_archive)`、`archive_precheck`、`check_validity` | 每次执行尚未落地的业务副作用前重新观察；输入/PRD/规则/产物变化即失效 | `task-check`、`task-approve`、`review-decide`、实例定义 | 归档预检、`status`/`gate`/`next` | 重跑 Check / 补产物 / 恢复原依据；业务段已落地后只补记录段，不重复业务资格 |
| 业务提交真实结果 | Git HEAD 树（`mode:blob`）与 `_commit_paths` 提交树核对 | 每次查询实时读取；HEAD 内容不再满足固定身份即视为未落地 | Git | 计划阶段判定、`archive_persisted`、`settlement_facts`、状态/实例投影 | 已落地只补记录段；未落地恢复原字节重试；不合规提交按失败事实处理 |
| 记录移动及记录持久化结果 | 记录目录位置 + HEAD 中 `task.json` + `archive_record_files` 身份 | 目录移动完成与记录提交完成分别核实；身份不符/缺失/额外文件即不可核实 | `_move_task`、`_commit_paths`、`bind_fixed_record_identity` | `archive_persisted`、`settlement_facts`、`pending_record_tasks` | 待提交记录按原操作续做；不可核实只给 `inspect`，不重复提交 |
| 用户工作树与独立暂存 | Git Index / 工作树 / HEAD 三份身份 | 每次操作前读取；`index_conflicts` 发现同路径独立暂存即阻断 | 用户/宿主；工具只在失败时按快照恢复 | `_commit_paths`、`post_commit_edits`、草稿/交付证据 | 不 reset 索引、不覆盖工作树；用户处置后重入 |
| 尚未完成的业务操作 | `task.pending_operation`（动作快照 + 固定计划）；兼容旧 `task.action.commit_plan` | 跨命令/跨会话保留；成功完成或进入记录段绑定前清除；被新决定替代仅限未落地阶段 | `_set_pending_operation` / 各入口 | 各执行入口、`status`/`status --short`/`gate`/`next` | 按真实 HEAD 副作用判定阶段；业务未落地重检动态门禁，已落地只补记录段 |
| 最近一次普通命令动作 | `task.action`（最近动作）与 `task.write_mark` | 每次普通动作覆盖；不承载唯一授权计划 | 各命令 `_start_task_action`/`_finish_task_action` | 状态投影、动作审计 | 未完成业务操作不依赖它；被 pause/resume/check 覆盖不影响恢复 |
| 已证明违规与人工处置结果 | `task.commit_failure` / `closing.commit_failure`（含 `expected`、`baseline_ids`）+ 当前 HEAD/Index/工作树核实 | 首次直接证明时写入，保留历史；只有当前内容回到授权/基线且工作树/Index 一致才判已处置 | `_save_task_commit_failure`、`_persist_run_records` | `settlement_facts`、`archive_persisted`、`_record_scope_evidence`、`status`/`gate`/`run *` | 未处置：`inspect` + 人合法处置后重试；已处置：重新核实后安全推进，历史事实保留 |

## 2. 本轮结构修正

1. **操作计划独立生命周期**：新增顶层 `pending_operation`（`operation` + `action` 快照 + `plan`）。`task.action` 被 `task-pause` / `task-resume` / `task-check` 等普通动作覆盖后，未完成操作仍按原固定内容重放；成功完成后清除，进入记录段前清除。旧记录继续读 `action.commit_plan`。
2. **固定授权与动态有效性分开**：同一操作重试不再跳过 `archive_precheck`；先核固定内容身份（内容偏离报 `WF_PERSISTENCE_FAILED`），再重新观察 Check/审查/批准/必需产物/验证输入。`gate`/`status`/`next` 对失效条件给同向可执行指引。
3. **按真实副作用决定阶段**：删除新计划里的 `remaining_steps`；业务段是否落地由 HEAD 树是否满足固定 `expected_ids` 且 HEAD 已前移判定。业务段已落地时只补记录段，不重复业务提交、不因提交后编辑重跑业务资格；未落地时重新检查动态门禁。
4. **统一完成与恢复投影**：`settlement_facts`/`archive_persisted` 区分已完成、记录待落地、可恢复失败、已证明违规、来源证据不足、人工处置后已核实；`status`/`status --short`/`gate`/`archive`/`stop`/`task-abandon`/`run advance`/`run finish`/`run terminate` 与 `next` 消费同一投影。
5. **人工处置后重新核实**：`commit_failure` 保留历史事实；新增内容核实（坏提交内容不得仍在 HEAD/Index；受影响路径回到授权或基线；活动任务工作树回到授权内容；Index/工作树一致）。仅 `git revert` 而不恢复授权内容不算解决。
6. **失败事实边界**：保存失败事实的第二笔提交失败时，回执明确 `failure_fact_persisted=false` 与边界：事实只在原工作区记录，HEAD/干净克隆不可见，不得伪造已证明违规；干净克隆按来源证据不足表达。
7. **完成结论不以成功码掩盖未持久化**：首次归档在记录提交后仍按 `archive_persisted` 判定；未持久化（工作树/身份/历史未闭合）返回对应失败码与续做出口，不再固定返回 `WF_OK`。实例记录重入在失败事实已由人合法处置并核实后不再被旧的持久化失败事实阻断。
8. **指引与机制分工**：机制只负责必须机械判定的事实（固定计划、动态门禁重核、真实副作用阶段、内容核实、边界事实）；工作流文档与既有 skill 只补充“按 facts/next 读什么、如何继续”的指引，不新增层级、skill 或刚性流程限制。

## 3. 未新增/未扩大

- 未新增原因码（协议仍 43 码）；未新增审批或工作流层级；未整体重写 wf。
- 未在 `payload/` 放入验收矩阵、故障注入、测试夹具或证据；发行树未重建。
- 未自动改写历史、未自动删除已证明违规事实；未用提交消息或单次 revert 代替内容核实。

## 4. 对独立审查（0.0.84 基线）结论的核对

- **P0-01（归档重试跳过动态门禁）**：已按结构修正，并在本候选上以真实部署 + Git hook 组合场景复核（V01 输入变化、V05 必需产物缺失、V06 审批依据变化）；不是只在入口加一处判断，而是固定内容身份与动态有效性分别判定。
- **P0-02（pause/resume 覆盖未完成操作）**：已用顶层 `pending_operation` 分离“最近动作”与“未完成操作”，V02/V07 复核；普通动作不再覆盖固定授权，业务落地后只补记录段。
- **P1-01（已证明违规的人工处置闭环）**：已实现按当前 HEAD/Index/工作树内容的重新核实（不是看见 revert 就解除），V03/V09 覆盖任务与实例；历史 `commit_failure` 保留。
- **P1-02（失败事实无法持久化）**：已明确 `failure_fact_persisted=false` 与原工作区/干净克隆边界，V04 覆盖任务与实例；未增加不可靠历史猜测。
- **审查指出的首归档成功返回路径**：已修正为按 `archive_persisted` 实际结果返回成功或失败/续做出口，V08 用 post-commit 改写记录复现并验证。
- **`remaining_steps` 无消费者**：新计划不再写入，阶段由真实 HEAD 副作用判定。
- **保留边界**：独立 agent 仅凭安装用户面的最终 dogfood 仍未独立执行（当前为作者侧公开 CLI 走查）；失败事实二次提交失败时干净克隆只能表达证据不足；不为理论极端情况继续扩大运行时机制。

## 5. wf_cli_tests 夹具环境隔离（作者侧）

`scripts/tests/wf_cli_tests/test_wf_cli.py` 的 `SelfUpgradeTest` / `SelfUpgradeReportTest` 原先继承开发者环境的 `FORGEJO_TOKEN` / `WF_FORGEJO_BASE`，导致设置了 `FORGEJO_TOKEN` 时 `test_missing_asset_falls_back_to_git_tag` 误报。已用共享的环境隔离夹具显式清理这两个变量（产品逻辑未改；wf-cli 本轮零改动）。验证：`FORGEJO_TOKEN=dummy WF_FORGEJO_BASE=https://example.invalid` 下 `wf_cli_tests` 58/58，全量单测 3074 OK（skipped=43）。

## 6. 本轮独立复验补证（2026-12-17）

- 公开入口全量：100/100（`after/acceptance-full-round2.log`）
- 全量单测（含 `FORGEJO_TOKEN`/`WF_FORGEJO_BASE` 隔离环境）：3074 OK（skipped=43，`after/unittest-all-round2.log`）
- R31–R37：r31r34 10/10、r35r37 9/9；代表集 52 单元 fail=0；实例/任务 repro 12/12；instance-task-phases both 1/1
- 六项一致性检查全绿（`after/six-checks-round2.log`）
- 独立 Git 核查（原始 Git 命令，本轮脚本）：V01/V02/V03/V07/V08/V09 与 R01/R03/R04 的每笔 tree、Index、工作树、干净克隆全部通过（`after/independent-git-check-v.log`、`after/independent-git-check-r.log`）
- 完整安装目录摘要：隔离部署 84 项安装资产、90 个安装文件，逐项摘要与源文件一致，problems=0（`after/install-manifest.json`、`after/install-manifest.log`）
- 七类真实开发任务公开 CLI 走查：7/7 通过；记录总耗时、wf CLI 耗时、命令数、非 OK 调用、人工决定调用与最终 Git HEAD/status（`after/dogfood-real-dev-round2.log`）。仍非独立 agent 验收。
