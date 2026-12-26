# wf 0.0.97 替换控制修复候选验证记录

> 作者侧验证记录，不进入 `payload/`、`skills/`、发行清单或目标项目安装内容。
> 本文件记录 2026-12-25 在基线 `17081667`（release 0.0.97）之上的未提交候选改动与实测结果。

## 1. 候选身份

| 项 | 值 |
|---|---|
| 基线 HEAD | `170816672fdffd89bca15f8fab5be2a59f38f5b5`（`chore(wf): release 0.0.97`） |
| 候选形态 | 工作区未提交改动；未改版本号、未提交、未推送、未改写主仓库发行树 |
| 隔离发行根 | 由当前工作树在临时 Git 副本中用 `scripts/build-wf-release.py --version 0.0.97` 构建 |
| 隔离发行根 commit / tag | `77f897933b0f0b6955337733cebef4cdc5ce4a98` / `wf-v0.0.97` |
| `wf-release.json` sha256 | `0068f545f6c123ede6164d5ddc32718ac7dff06b67ad753b35870d6fdcabcf91` |
| 主仓库 `docs/workflows/wf-release/` | **未修改**；仍是基线发行树，不作为本候选通过依据 |

## 2. 有意改变的规则

1. **关系预览身份成为正式替换的必需输入**：首次正式替换必须带 `successor_id`、`expected_downstream`、`expected_prerequisites`、`relation_digest`；缺字段、换继任者、换关系快照或预览后下游/前置漂移一律 `WF_PREVIEW_STALE` 零写入并指向重新预览。
2. **决定与操作身份绑定**：同一任务的重入新决定必须绑定当前未落地操作的 `operation_id`、固定继任者与关系快照，内容身份按 disposition 预览身份核对；两份不同预览不能交叉使用。撤回决定必须绑定当前操作的 `successor_id` 与 `operation_id`，旧轮次撤回不能撤回新一轮。
3. **升级生命周期**：升级前置按**目标发行能力**决定，不再只看已安装版本。目标 manifest 声明 `features.legacy_replace_takeover` 时，0.0.96 及更早版本生成、缺少固定 `relation`/完整 `prior_state`/`plan.segments` 的在途替换（含已产生 S/继承关系的孤儿、action-only、旧暂停覆盖形状）允许安装，由新运行时按 `successor_id` 或唯一 S 继承来源合成稳定 `operation_id` 的孤儿意图接管（`legacy_takeover` 预览决定，保留原始 `pending_operation`/`task.action`，不猜历史授权、不伪造前态）；接管前 S 的批准/开工/Check/归档被来源替换守卫冻结。未声明该能力的目标仍按旧版本在途替换阻止升级，并给旧版完成/保留现场边界；旧版不能安全撤回的说明已同步到帮助和报告。未产生任何 S、关系或业务副作用的 action-only 中断，在 `task-pause` 覆盖 action 后与普通暂停不可区分，安装器放行且不产生孤儿。
4. **记录段/结清阶段决定身份**：业务已落地待补记录或已完全结清时，显式决定必须与固定 `decisions` 的 `plain_digest` 一致；另一操作的 A 决定不得触发 B 的记录组提交或结清回执，拒绝 `WF_PREVIEW_STALE` 零写入，裸重入仍可续做。
5. **冻结固定下游不再区分前像/target**：未落地替换期间，`task-abandon`/`run terminate`/`archive`/`task-replace` 冻结固定下游都会收走撤回前像，统一在写入前拒绝；只有替换完成或撤回后才可处置，`run terminate keep` 不归档不受限。固定前置同样不得被异常归档或替换。
6. **既有返工续做与替换谱系**：已有 `task.rework` 意图但 R 未发布时，若其任务成为另一替换的固定下游，恢复返工先等该替换完成/撤回；R 只在完成后继承 S、撤回后继承 T。R 已发布后再被替换时，原返工意图沿唯一替换链**逐跳核对替换是否已落地**后迁移到有效继任者（不再生成第二个 R）；任一中间跳未落地时指向实际阻塞的那一跳，完成/撤回两支分别迁移或恢复，不提前写入 T→U。普通 `task-pause`/`task-resume` 保留 `task.rework` 意图，不覆盖 action；`_start_task_action` 共享写入口对未完成返工意图（含 `task-check`、`dep add/rm`、`stop` 等所有可改写 action 的入口）在写入前拒绝，保留原决定与固定 R；`stop` 对未完成返工子任务同样拒绝；固定意图已丢失但存在活动 R 时冻结 `inspect`，不创建第二个 R。来源任务存在未完成返工子任务时，`task-replace`/`archive`/`task-abandon` 提前拒绝；`run terminate` 对正常登记且计划完整的返工集合允许全保留/全放弃；父保留+子放弃允许并保留父挂起，需显式 `dep rm`/`task-reassess`/`task-resume`；父放弃+子保留、缺子任务处置或半写入返工零写拒绝；R 在来源尚未登记返工边/挂起前不能开工/Check/归档；实例映射未落盘时 R 推进、终止预览/计划、`status`、`inspect` 和归档草稿统一指向原返工决定补齐映射；`status`/阻断回执给可执行的原返工决定入口。返工首次与恢复共用当前图环校验，反向边造成环时零写入拒绝并给 `dep rm` 修边出口，修边后原决定可恢复。
7. **退出可执行性**：业务内容/PRD 漂移时 `status` 与裸重入拒绝均指向不带旧决定的 `task-replace --task <T> --preview`，旧摘要拒绝指向 `--refresh-object-digest`；撤回拒绝的 `next` 改为可执行的 `status --task <T>`；`task-check`/`archive --draft`/`task-abandon --draft`/实例终止与正式入口共用未落地替换阻断，草稿仍可只读查看但 `next` 按漂移状态指向 `task-replace --task <T> --preview` 或可执行的裸续做。
8. **完整显式决定输入**：业务未落地、记录待补、已结清三阶段都先校验完整输入数组，只接受一条主决定；追加 `commit`/其他条目、文件缺失或损坏一律拒绝零写入，裸重入仍可续做。
9. **旧版 S 已发布但 T 指针未落盘窗口**：安装器按 S 的继承来源识别；目标发行未声明接管能力时阻止升级，声明 `features.legacy_replace_takeover` 时允许实际安装并由运行时接管（不再依赖手工复制 `.wf/lib`）。候选运行时从唯一 S 继承来源合成稳定 `operation_id` 的孤儿意图，`status`/接管预览/S 推进守卫共用该意图，S 在接管前不得批准/开工/Check/归档。一个 S 被多个活动源任务共同引用时，按 `successor → active source_tasks` 反向索引统一冻结所有形状：纯继承、已有固定计划、仅 `successor_id`、混合来源的预览/正式接管/裸续做/撤回/放弃/归档及 S 推进都返回 `inspect` 且零写入；`status` 对歧义同时关闭 `cancel_available`/`cancel_draft`；一个源任务有多个 S 时也统一按歧义冻结，不把无法合成唯一意图当作普通无意图任务。孤儿守卫的 `next` 指向可执行的 `status --task <T>` 或 `inspect`，旧计划无论是否保存旧决定都按当前可消费性给 `status`/接管预览，不再给必然失败的裸 `task-replace`。
10. **旧意图实际关系与固定前置正常归档**：legacy 关系缺失时占用判定同时认 `D→T` 与 `D→S`，`dep rm` 不能删掉接管依赖的已重连边；固定前置正常 `archive` 保持原边、允许与替换并行，只有异常归档或替换固定前置才阻断。
11. **查询/预览资格一致**：业务已提交但终态未写时 `cancel_available=false` 且不输出 `cancel_draft`，替换预览也拒绝生成新草稿；被另一未落地替换占用的固定下游/前置/继任者，预览即拒绝并给阻塞命令，不再先给可执行草稿再在正式入口拒绝。

## 3. 验证命令与结果

| 检查 | 命令 | 结果 |
|---|---|---|
| 文档/CLI 一致性 | `python3 scripts/validate-wf-docs.py` | `OK: wf docs consistent with CLI/help surface` |
| 文档引用 | `python3 scripts/check-doc-refs.py` | `0 problem(s)` |
| 分析文档 lint | `python3 scripts/check-wf-analysis.py` | `OK：0 问题` |
| Skills 结构 | `./scripts/validate-skills.sh` | `OK: validated 25 skill(s) + spec cross-check passed` |
| 候选字节复现 | 隔离副本 `scripts/build-wf-release.py --verify --version 0.0.97` | `OK byte reproduction (0.0.97, 73 assets)` |
| 维护 token parity | 无 tag 的隔离副本 `scripts/build-wf-release.py --verify-token-parity --version 0.0.97` | `OK token parity` + 共享块一致 |
| 发行身份 | `scripts/verify-wf-release.py --version 0.0.97 --ref refs/tags/wf-v0.0.97 --repo <隔离副本> --json` | 8/8 检查 `ok: true` |
| 公开入口验收（dev） | `python3 scripts/tests/wf_acceptance/run.py --deploy dev --jobs 4` | **174/174 通过** |
| 公开入口验收（候选 release） | `WF_ACCEPTANCE_RELEASE_ROOT=<隔离发行根> python3 scripts/tests/wf_acceptance/run.py --deploy release --jobs 4` | **174/174 通过** |
| 上一轮 0.0.95/0.0.96 独立复现 | 独立临时 replay 脚本已清理；等价场景长期保存在 `scripts/tests/wf_runtime/test_task_replace_recovery.py`（replay96 组、`test_r95_*` 组） | 最终候选 **37/37 通过**；不再依赖已清理的 `/tmp` 脚本 |
| 新身份/组合回归（dev） | `test_task_replace_identity`（dev） | **52/52 全部执行通过** |
| 新身份/组合回归（候选 release） | `test_task_replace_identity`（release） | **52/52 全部执行通过** |
| 既有替换恢复回归（dev） | `test_task_replace_recovery`（dev） | **37/37 通过** |
| 既有替换恢复回归（候选 release） | `test_task_replace_recovery`（release） | **37/37 通过** |
| 相关机制测试批次 | dep/rework/upgrade/abandon/stop/边界等 90 + 174 项（dev） | 全部通过（1 项既有 candidate audit skip） |
| 旧版孤儿实际升级 | 真实 0.0.96 现场（S 已发布、T 指针未落盘）→ 临时 0.0.98 与候选 0.0.97 实际安装器预览/应用 | 均 `WF_OK`；安装后 `status`/接管预览/正式接管/`task-start S` 实际完成 |
| 替换 full repro | `run.sh --mode both --only task-replace`（dev） | `task-replace`、`task-replace-preview`、`task-replace-binding` 均 green，red 注入恢复并命中业务断言（3/3） |
| 独立复核正例 | 上一轮审计脚本 `audit.py competing cancel relation unapproved`、`combinations.py reverse_interrupted rework_retry` | 全部 PASS；`pending_wrong`/`settled_wrong`/`cancel-target`/`real-action-only-published` 按修复后契约拒绝（脚本原断言 bug 行为故退出非 0） |
| 本轮审查探针回归 | `test_pending_record_rejects_extra_decision_entries`、`test_settled_rejects_extra_missing_and_corrupt_decisions`、`test_real_096_published_before_successor_pointer_takeover`、`test_normal_archive_fixed_prerequisite_allowed`、`test_landed_business_disables_cancel_draft_and_preview`、`test_reverse_interrupted_blocks_second_replace_and_preserves_cancel`、`test_status_and_draft_exits_share_replace_blockers` | 全部通过；覆盖追加/缺失/损坏决定、S 已发布但 T 指针未落盘、旧版已重连 `D→S`、固定前置正常归档、已落地撤回资格、外部冻结预览、漂移 `next` |
| 真实业务任务（候选 release 安装） | 临时项目：help → `task-new` → PRD/批准/开工 → 修改 `src/calc.py` → 独立暂存 `README.md` → Check → 归档 → 干净克隆核对 HEAD → 克隆部署运行时后新建并开工后续任务 | 通过（`MANUAL_BUSINESS_OK`）；提交内容正确、无关暂存保留、后续任务可开工 |

## 4. 六项反例与新契约对应

| 原反例 | 新契约验证 |
|---|---|
| 两份合法预览交叉使用 | `test_competing_previews_reject_cross_use`、`test_competing_reverse_order_and_same_successor_different_content`：换继任者/换内容/反向顺序均零副作用拒绝，原合法操作可完成 |
| 撤回决定跨轮复用 | `test_cancel_binds_current_operation_and_successor`：旧式/旧轮次撤回零副作用拒绝，绑定当前操作与继任者可撤回；状态与预览给出 `cancel_draft` |
| 省略关系字段绕过预览 | `test_relation_preview_fields_and_snapshot_required`：四个关系字段逐一缺失/关系快照漂移均 `WF_PREVIEW_STALE` 零写入，重新预览后可完成 |
| 两个替换交叉复活旧前置 | `test_cross_task_replace_serialized_no_obsolete_prereq`、`test_cross_task_reverse_order_p_then_t`：A 中断后 B 提前拒绝；A 完成再 B、B 完成再 A 两种顺序最终都只保留有效前置；Q 完成后 S 可开工 |
| 未批准预览草稿不可消费 | `test_unapproved_preview_round_trip_and_prd_change_invalidates`：预览直接给出当前 PRD 摘要，草稿可正式执行；PRD 变化后旧草稿失效并要求重新预览 |
| 旧版在途替换升级与接管 | `test_upgrade_capable_target_allows_legacy_pending_plan`、`test_real_096_published_before_successor_pointer_takeover`、`test_legacy_action_only_takeover`、`test_real_096_pause_covered_action_only_upgrade_and_takeover`、`test_legacy_takeover_after_upgrade`、`test_legacy_landed_takeover_returns_inspect_not_crash`、`test_installer_upgrade_prerequisite_version_gate`：无接管能力目标仍阻止；声明 `features.legacy_replace_takeover` 的候选/更高目标走真实安装器升级并完成 `status`/接管预览/正式接管/`task-start S`；旧版 S 已发布但 T 指针未落盘的孤儿现场不再手工复制运行时 |

组合验证另含：实例内替换与游标/映射、继任者后续 Check/归档、用户独立暂存保留、记录段失败后原操作续做（既有恢复套件）、替换后旧任务记录补交、固定下游返工阻断、固定下游前像/target 态放弃阻断（完成后才允许）、固定前置正常归档允许且 T 续做/撤回保留 P、`run terminate keep` 固定前置允许、固定前置异常归档阻断、下游 `dep` 公开路径守卫、同一操作不同内容的决定交叉、记录段/结清阶段 A/B 决定交叉拒绝、完整决定数组追加/缺失/损坏拒绝、只换 `operation_id` 零写入拒绝、既有返工续做在替换未落地时阻断且完成后/撤回后依赖一致、R 已发布/R 被替换/R 已归档三种顺序下原返工决定续做且 R 继任者可完成、R 替换未落地时返工续做阻断并在完成/撤回两支分别迁移到 R 继任者或恢复 R、返工续做反向边成环零写入拒绝且修边后原决定恢复、多个活动源任务共同引用同一 S 时纯继承/固定计划/仅指针/混合形状的来源接管、裸续做、撤回、放弃、归档与 S 推进均 `inspect` 零写入且 status 关闭撤回资格、一源多 S 歧义冻结、返工多跳中间未落地时完成/撤回两支恢复、暂停/恢复与 stop 拒绝时保留返工意图、固定意图丢失时不建第二个 R、未完成返工子任务冻结来源替换/正式归档/正式放弃与 R 推进、run terminate 正常返工父子全保留/全放弃、父保留+子放弃的显式后续恢复、父放弃+子保留/缺处置/半写入零写拒绝、已归档项 keep 后置一致、已产生副作用的 action-only/真实 0.0.96 pause 覆盖状态接管（未产生副作用者放行且不产生孤儿）、真实 0.0.96 S 已发布但 T 指针未落盘窗口的安装器阻断与候选运行时接管、legacy 已重连 `D→S` 占用、业务已落地未归档时 cancel_available/cancel_draft 关闭、外部冻结预览拒绝、legacy 关系缺失 + 死前置 status 不循环、legacy run 映射占用/缺失 run 记录降级、legacy S 专属固定前置放弃阻断、Check/归档/放弃草稿与正式入口同阻断。

## 5. 测试区分度（隔离副本故障注入）

以下注入均在临时副本进行，主仓库未改动；移除守卫后目标测试均变红：

| 移除/破坏的守卫 | 目标测试 | 结果 |
|---|---|---|
| `_replace_decision_relation_problems` 直接返回空 | `test_relation_preview_fields_and_snapshot_required` | FAIL（缺字段被放行 `WF_OK`） |
| `_replace_cancel_binding_problems` 直接返回空 | `test_cancel_binds_current_operation_and_successor` | FAIL（旧式撤回被接受 `WF_OK`） |
| `_relation_write_conflict` 直接返回 `None` | `test_downstream_edge_guard_public_paths` | FAIL（`dep rm` 删除固定下游边被放行）；同注入下 `test_cross_task_replace_serialized_no_obsolete_prereq` 仍 OK，因为冻结判定先拦住了第二个替换，故报告改用能唯一检出目标守卫的测试 |
| `_pending_replace_problems` 直接返回空 | `test_installer_upgrade_prerequisite_version_gate` | FAIL（无接管能力目标的不可消费升级未被阻止） |
| `_replace_decision_operation_problems` 直接返回空 | `test_operation_id_isolation_rejects_wrong_operation` | FAIL（只换 `operation_id` 被接受并提交） |
| `task-replace-binding.py` 的旧摘要注入 | `run.sh --mode both --only task-replace` | 修复前 red 注入 `pattern not found`；修复后 `task-replace-binding` red 命中业务断言 |
| landed 接管升级路径 | `test_legacy_landed_takeover_returns_inspect_not_crash` | 走真实 0.0.96→候选目标升级，不再按发行树摘要 skip |

## 6. 未覆盖边界与限制

- **已升级现场的撤回**：`legacy_takeover` 只支持按当前可观察关系向前完成；旧 0.0.96 记录没有可证明的 `prior_state`，接管后撤回入口明确拒绝并指向继续完成，不伪造前态。旧版本本身不能安全撤回旧在途替换：有计划/动作的现场应先在旧版本完成；无法完成的按安装器回执保留现场，由新版本按 `legacy_takeover` 接管。
- **已落地/不可核实业务提交**：旧版在途替换若业务提交已落地、未知或违规，接管不覆盖该提交，只给 `inspect`/人工处置边界。
- **0.0.96 及更早版本升级**：目标发行未声明 `features.legacy_replace_takeover` 时，安装器阻止已产生 S/继承关系或仍保留可消费计划/动作的在途替换升级；声明该能力的新发行允许安装，由运行时接管。未产生任何 S、关系或业务副作用的 action-only 中断在 pause 覆盖后与普通暂停不可区分，安装器放行且不产生孤儿；不声称所有 action-only 都被阻止。正式同版 0.0.97 仍拒绝覆盖发行身份。
- **历史版本范围**：本轮未重跑独立临时 replay 脚本（已清理）；等价场景长期保存在恢复套件（replay96 组、`test_r95_*` 组）并通过 37/37。0.0.96→当前候选的代表性升级已覆盖；未逐版重放全部历史版本，也未从远端安装 wheel 或覆盖所有宿主自然语言操作。因本任务不改版本号，未做同版 0.0.97→0.0.97 的真实升级。
- **固定前置的归档记录组**：`dependency_blockers` 在 S 开工时仍核 `archive_persisted`；替换的死前置判据只把异常归档/缺失/冻结下游视为不可消费，正常归档但记录组尚未落盘的前置仍可能让 S 在开工时等待其记录闭合。这是现有依赖门禁的保留边界，不在本轮改写。
- **legacy run 占用读取容错**：`_legacy_run_claim` 是只读守卫，读不出 run 记录时按“无占用”返回；新增 `test_legacy_run_claim_missing_run_record_degrades_without_crash` 与 `test_legacy_run_mapping_claim_blocks_advance_and_takeover` 覆盖该降级与 legacy 映射占用。
- **已归档 action-only 旧意图**：安装器只阻止非归档且已产生 S/继承关系或仍保留可消费 action 的 action-only 在途替换；未产生任何 S、关系或业务副作用的 action-only 中断放行且不产生孤儿；已归档但记录组待提交的 action-only 记录由运行时 `_abandon_resume` 处理，不在接管/升级阻止范围内。
- **S 已发布但 T 指针未落盘的旧版窗口**：已由安装器按 S 继承来源阻断、候选运行时从唯一继承来源合成孤儿意图接管并冻结 S；一个 S 被多个活动源任务共同引用时已按反向索引冻结并给 `inspect`，不建立自动接管。
- **既有返工续做**：R 未发布前、R 已发布、R 被替换、R 继任者已归档、多跳中间未落地、暂停/恢复保留意图、来源任务替换/归档/放弃/R 推进冻结等代表性顺序已覆盖。多个 R、实例内返工与终止的全部排列仍未穷举，保留为边界。
- **存量 0.0.97 投放**：同版发行身份不可覆盖。已升级的正式 0.0.97 现场需要由包含本修复的新发行版本执行升级，才能把候选运行时落到现场再走接管；本候选未修改版本号，不能声称已有同版公开投放入口。旧 0.0.97 的 `status`/`task-replace` 循环仍存在于未投放现场，这是本轮明确的人工边界。
- **主仓库发行树**：按任务边界未修改 `docs/workflows/wf-release/`、未改版本号；本候选通过证据绑定隔离临时发行根，不继承主仓库旧发行树的通过结论。
- **replay97 的旧断言**：`replay97.py` 的 cancel/upgrade_busy 案例按新契约读作“拒绝 + 可执行出口/旧版本先处置”，不再以旧脚本的 `INVESTIGATE` 或“升级放行”作为通过标准；适配场景已迁入 `test_task_replace_identity`。
- **历史重放材料**：独立 `/tmp` replay95/replay96 脚本已清理，未逐字重跑；其等价业务场景已长期迁入 `test_task_replace_recovery.py`（replay96 组、`test_r95_*` 组），最终候选 37/37 通过。当前报告不再把旧临时脚本结果当最终候选证据。
