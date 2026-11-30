# 累计台账（跨轮唯一追踪源）

任务：`11-30-wf-controlflow-correction`。每轮开头读、结尾更新。状态：成立=已修；人裁=待决定；驳回=不修；观察=登记。

| 编号 | 来源 | 状态 | 处置 / 证据 | 验收命令 |
|---|---|---|---|---|
| A1 | 第 1 轮 A 组 #1 | 成立·已修 | 返工交接在动作 done 前同批落盘；入口按登记意图续做；同实例游标最后移动 | `repro/rework-interrupt-resume.py --expect green/red` |
| A2 | 第 1 轮 A 组 #2 | 成立·已修 | `task-rework` 核 `subject` 整词含任务 id | `test_rework_reassess.ReworkDecisionBindingTest` |
| A3 | 第 1 轮 A 组 #3 | 部分·已修+人裁 | 候选加归一批准版本；拒绝分支结构化 JSON；**拒绝后是否保留回 Plan 待人裁** | `repro/combined-replan-draft.py --expect green/red` |
| A4 | 第 1 轮 A 组 #4 | 成立·已修 | manual 草稿复用分项摘要 | `repro/manual-draft-digest.py --expect green/red` |
| A5 | 第 1 轮 A 组 #5 | 成立·已修 | 缺 notes 与不可读/非法同分支，执行前拒绝 | `test_check_publish.ScopeParseTest.test_scope_rejects_absent_notes_before_execution` |
| B1 | 第 1 轮 B 组 #1 | 驳回 | 通配不自动记 none 是 0.0.28 取舍，`facts.deferred=wildcard` 有出口 | 阅读 `tasks.curation_default` + `task-flow` |
| B2 | 第 1 轮 B 组 #2 | 人裁 | 部分提交+部分保留，设计稿 `:268` 已登记不支持 | — |
| B3 | 第 1 轮 B 组 #3 | 人裁 | 初始化二次 `baseline-apply`：设计稿/实现冲突 | — |
| B4 | 第 1 轮 B 组 #4 | 部分·已修指引 | `wf-start` 存量接入先请人调用 `/wf-bootstrap`；机制不核调用事实（观察） | `validate-skills.sh` |
| B5 | 第 1 轮 B 组 #5 | 人裁 | 五轴复核表单收缩与否 | — |
| B6 | 第 1 轮 B 组 #6 | 人裁 | 轻量知识默认与护栏张力 | — |
| B7 | 第 1 轮 B 组 #7 | 人裁 | §1.1 两段对 definition prepare 信号冲突 | — |
| B8 | 第 1 轮 B 组 #8 | 驳回 | 当前为「task-flow 完整论述 + 其余判断句/指针」 | 阅读三处文本 |
| 01 | 第 2 轮 2-2 | 成立·已修 | 续做从 `task.action` 取固定 R id/动作；第 3 轮补：意图已写/R 未发布时按固定 id 重建目录、staging 残留可重入 | `repro/rework-interrupt-resume.py`（5 场景） |
| 06 | 第 2 轮 2-2 | 成立·已修 | 续做只用登记决定；不同决定结构化拒绝，不混两份、不建第二 R | 同上（场景 3，red 注入忽略意图） |
| 07 | 第 2 轮 2-2 | 成立·已修 | 草稿 `plan_version` 取等价链归一值 | `repro/mechanical-draft-version.py --expect green/red` |
| 08 | 第 2 轮 2-2 | 成立·已修 | 替换预览与应用共用 `subject`+绑定；第 3 轮收紧：已批准任务只认批准对象，**不含**批准后编辑的 PRD 字节（未批准任务仍以 PRD 为对象，待人裁） | `repro/task-replace-binding.py --expect green/red`；`task-replace(-preview)` |
| F1 | 第 2 轮 2-1 | 成立·已修（稿+码） | 代码五键在册；人裁 A 后机制稿 §1.1 Decision 行与 §1.3 plan schema 补键/类型/写者/消费者/出口 | `HumanPlanKeysTest` + 设计闸门/doc-refs/skills |
| F2 | 第 2 轮 2-1 | 成立·已修（稿） | 人裁 A 后 §1.3 curation 行补通配例外（`facts.deferred=wildcard`） | 设计闸门/doc-refs |
| 03 | 第 1–4 轮 | 人裁 A·已落盘 | 保留回 Plan；失败 facts 增 `replan_applied/phase/approval_cleared/recovery`；机制稿 §5.2 出口句；失败路径断言 | `repro/combined-replan-draft.py`（green/red） |
| 08 | 第 2–4 轮 | 人裁 B·已落盘 | 已批准只认批准对象；未批准绑当前 PRD；help 与 §6.3 补口径；未批准成功/过期拒单测 | `task-replace-binding.py` + `ReplaceBindingTest` |
| F5 | 第 2–4 轮 | 人裁 A·已落盘 | 机制稿 §3.2 补「输入文件在③前解析、结论在④产出」；代码不动 | 设计闸门 |
| F2 | 第 2 轮 2-1 | 人裁 | 机制稿 §1.3 补通配推迟例外（改稿属人裁） | — |
| F3 | 第 2 轮 2-1 | 观察 | c 档双签噪音：未复现核心失败，维持指引句/dogfood 测量建议 | — |
| F4 | 第 2 轮 2-1 | 成立·已修 | 续做锚点改为「已登记意图」，不再按谱系存在性认领 | `repro/rework-interrupt-resume.py`（场景 3） |
| F5 | 第 2 轮 2-1 | 驳回 | 范围核对在 notes 之前（`check.py:1371` vs `:1573`）；现场首报 `WF_WORKSPACE_UNRESOLVED`，不由 notes 遮蔽。notes 前置是既有选择，A5 只把缺失改为拒绝 | `tmp/dbg-f5` 现场（scope 先于 notes） |
| F6 | 第 2 轮 2-1 | 成立·已修 | `proc_state` 三态：gone/unknown；不可判走人工 repair，不机械复位 | `test_writer_dead_reset.ProcStateTest` |
| 09 | 第 3 轮 2-2 | 成立·已修 | 实例归属改由写作用域判定（R 自身 run_id 为空不再误当普通任务）；嵌套返工游标/返回目标/写权断言 | `repro/task-rework.py`（嵌套段） |
| 10 | 第 3/4 轮 2-2 | 成立·已修 | 准备授权先于任何 writer 写入；第 4 轮补：`--end` 无准备记录在碰 writer 前拒绝（判死复位不得撤别人写权），busy 出口保持 | `repro/prepare-authorization-writer.py`（含 `--end`）`--expect green/red`；`test_preparation_lifecycle` |
| 11 | 第 3 轮 2-2 | 成立·已修 | 终态已持久化但写权仍由本会话持有时，重跑只补释放；writer idle 仍按「已结束」拒绝 | `repro/run-finish.py`（提交后断点）；`repro/instance-task-phases.py` |
| F7 | 第 3 轮 3-1 | 成立·已修 | 续做分支 R 记录缺失时按固定 id 重建目录；已存在但不可读 → 受控碰撞 | 同 01（after intent / after staging 场景） |
| 12 | 第 4 轮 2-2 | 成立·已修 | 终态补释放复用锁内 `require_held(run=...)`：过期代次 `WF_GENERATION_STALE`，writer 不变 | `repro/run-finish.py`（过期/当前代次两段） |
| 13 | 第 4 轮 2-2 | 成立·已修 | `_deleted_paths` 同名覆盖收回（目录枚举措名独立）；`archive_persisted` 要求同一提交里旧路径已消失 | `test_authorization.MovedDirectoryCommitTest`；`f1_ordinary` 全量 |
| 14 | 第 4 轮 2-2 | 成立·已修 | `run terminate` 复用 `_terminal_resume_result`（含代次核验）；提交后中断重跑只补释放 | `repro/run-terminate.py`（提交后持权状态复走） |
| F8 | 第 4 轮 3-1 | 观察 | `released` 未区分「本会话释放」与「本就 idle」；不构成错误结论，登记 | — |
| 10 续 | 第 5 轮 5-2 | 成立·已修 | `--end` 一律不复位别人的写权：已结束走只读幂等；未结束遇他人持权报 `WF_WRITER_BUSY` | `test_preparation_lifecycle`（ended/active 两例）；`prepare-authorization-writer` |
| 13 续 | 第 5 轮 5-2 | 成立·已修 | `moved_from` 在 `shutil.move` 之前写入源记录；移动后崩溃重入仍能核旧路径删除 | `test_authorization.MoveTaskIntentTest` |
| 15 | 第 5 轮 5-2 | 成立·已修 | `task.replace` 续做从既有意图取 S id/继承/决定，不建第二个继任者；不同决定拒绝 | `repro/task-replace-binding.py`（中断续做场景） |
| 16 | 第 5 轮 5-2 | 成立·已修 | `_run_persist_pending` 用 `HEAD:<snapshot>` 与实例记录同提交核对；暂存不算持久化 | `test_authorization.RunPersistSameCommitTest` |
| 17 | 第 5 轮 5-2 | 成立·已修 | `wf help task-replace` 登记必填 `touch_paths` 及其与 `inherited_paths` 的关系 | `ReplaceHelpShapeTest` |

## 整体验收（两轮累计）

- T0：`python3 -m unittest discover -s scripts/tests -t .` → **2464 OK**（43 skipped；一次 `test_execution` 超时用例在满载下偶发，单跑与复跑均绿）。
- 全量：`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green` → **163 单元 fail=0 / GATE-OK**（59 套件 + 5 流程/extra + 99 repro；run_id=1796048405096-1216214-7e8c2f6d6555）。
- 设计闸门：100%/100%、93/93、14/14、4/4；`check-doc-refs.py` 0；`validate-skills.sh` 25。
- 新增 repro：`rework-interrupt-resume`（5 场景）、`combined-replan-draft`、`manual-draft-digest`、`task-replace-binding`、`mechanical-draft-version`、`prepare-authorization-writer`（均 both 通过）；`task-rework`（嵌套）、`run-finish`（提交后断点）green。
