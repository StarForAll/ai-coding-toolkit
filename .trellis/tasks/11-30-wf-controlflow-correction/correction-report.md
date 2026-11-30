# wf 控制流修正报告（2026-11-30）

任务：`.trellis/tasks/11-30-wf-controlflow-correction`（inline 模式）。

## 1. 总览

- 修掉 **6 条**：A1 返工中断不可续做（含同实例同类路径）、A2 返工决定未核对象、A3 同批 replan 草稿被拒 + 拒绝分支崩溃、A4 manual 草稿摘要错、A5 缺双轴 notes 先跑验证、B4（指引面）wf-start 越过 user-invoked 入口。
- 驳回 **2 条**：B1（通配触碰面策展摩擦——已是 0.0.28 的显式取舍并有 `facts.deferred=wildcard` 出口）、B8（策展规则三处复制——当前已是「task-flow 完整论述 + 其余判断句/指针」）。
- 人裁 **5 条**：A3 的同批拒绝后状态语义、B2 收工部分提交、B3 初始化首次基线的第二次人签、B5 五轴复核表单、B6 轻量知识默认（B7 设计稿 §1.1 内部冲突同列人裁）。
- 观察不修 **3 条**：B4 的机制强制（bootstrap 调用事实无消费点；指引面已改）、`status` 对挂起任务的 next 由码表 `states.json` 决定（改码表属人裁）、release 失败后的 `status` 出口。
- 当前树可继续使用：T0 **2450 用例 OK**（43 skipped）；全量 runner **160 单元 fail=0 / GATE-OK**（59 套件 + 5 流程/extra + 96 repro）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25。工作树未提交。

材料缺口（如实声明）：

- 4 份 dogfood codex 会话在 `~/.codex/sessions/2026/11/08/`（16-12-24、17-00-01、17-10-22、17-16-56）逐个 `ls` 确认存在。
- `/tmp/traffic_monitor_*.md`、`/tmp/wf-find-a.md`、`/tmp/wf-find-b.md`、`~/.zcode/cli/log/zcode-2026-11-08.jsonl` 均不存在（与 `analysis/dogfood-second-audit-dispositions.md` 记录的缺口一致），未凭转述补。
- 提示词所指 `/tmp/wf-review-agent-1.md`、`/tmp/wf-review-agent-2.md` 也不存在。本报告以本机会话存档中**同轮两份独立审查的最终结论**为替代材料并明确标注：① Codex 会话 `rollout-2026-11-30T19-13-45-...jsonl` 的最终报告（记为 A 组）；② DSH 审查会话 `2bb99dae-...` 的最终报告（记为 B 组）。两者均按当前树逐条复核，不采信结论本身。

## 2. 逐条

### A1 返工写到一半即 `done`，中断后不可续做（成立，已修）

- 复核：在部署项目注入 `os._exit(99)`（`_finish_task_action` 之后），得到 `suspended=true / paused=false / action=done / writer=held / 无 handoff.wip`；重跑 `task-rework` → `WF_SEMANTIC_DECISION`；`writer release` → `WF_ACTION_INCOMPLETE`；形成死路。当前 0.0.28 未修。
- 根因：动作 `done` 先落盘，暂停/交接/释放后做；入口没有按事实识别「同一返工已开始」的续做路径。同实例分支还有同类问题：游标先移到 R，T 的动作未完成时既不能重入、复评也会永远等一个未完成动作。
- 改动（机制，`tasks.py::cmd_task_rework`）：
  - 新增 `_pending_rework()`（唯一续做锚点）与 `_rework_handover()`（T 侧暂停 + WIP 字段）。
  - 交接字段与 `suspended`/`prerequisites` 在 `_finish_task_action` 之前同批落盘；`done` 不再先于后置。
  - 入口在 R 已存在时复用同一 R（不再目标碰撞），未完成动作复用现存 action 完成，已完成后只补写权释放；`facts.resumed` 如实报告。
  - 同实例：先把 T 的挂起/前置/动作 done 落盘，最后才移动 `cursor`，消除「游标已走、动作未完成」的死结；`sequence_changes` 幂等（不重复追加）。
- 影响面与双向核对：`rework_set`/`task-reassess`/`status`/`bind R` 的语义不变；`repro/task-rework.py`、`repro/task-rework-handover.py`、`repro/instance-task-phases.py` 全绿；`wf-continue` 的「T 已暂停且写权已释放后…」仍成立。
- 验证：新增 `repro/rework-interrupt-resume.py`（green + red），两个中断点（动作 done 后、R 发布后）均续做成功：单 R、`paused`、`handoff.wip`、writer `idle`、新会话 `bind R` OK；red 注入「无续做锚点」时目标断言变红。
- 残留：`status` 对挂起任务的 next 仍由 `protocol/states.json` 给 `task-reassess`；在「释放失败」这一窄状态下会多指一步（改码表属人裁）。重跑原 `task-rework` 已是可达收敛出口。

### A2 另一个任务的返工决定也能挂起当前任务（成立，已修）

- 复核：给 `--task T` 传入 `subject="rework <另一个任务>"`、`choice=返工` 的决定，当前树返回 `WF_OK`，T `suspended/paused`、writer 释放 —— fail-open。
- 根因：只核 `choice`，未核决定对象。
- 改动（机制，`tasks.py::cmd_task_rework`）：choice 校验后加 `decisions.subject_mentions(subject, task_id)`（与批准决定同一整词实现），不通过即 `WF_SEMANTIC_DECISION` 并给 `task-rework --draft` 出口。`wf help task-rework` 的 inputs 已写「subject 含原任务 id」，实现现在与自述一致。
- 验证：`repro/task-rework-*` 与新增单测 `test_rework_reassess.ReworkDecisionBindingTest`；现场复走返回拒绝，T 状态与 writer 保持原值。
- 残留：无。

### A3 同批重批：草稿版本被拒 + 拒绝分支崩溃（部分成立，已修可修部分）

- 复核：0.0.28 已有 P4 同批 replan，但（a）`_combined_replan_invalidate` 只认「按当前 PRD 重算的版本」，草稿给的已批准 `plan_version` 被拒；（b）拒绝分支 `prd_digest(ctx.root, task)` 被同函数后文局部变量 `prd_digest` 遮蔽，退出 70、无 JSON；（c）按草稿值 + 有效批准走通。
- 根因：候选集合漏了「被替换的那份批准」；同名局部变量遮蔽模块函数。
- 改动（机制，`tasks.py`）：候选加 `normalized_plan_version(task)`；`cmd_task_approve` 的局部 `prd_digest` 改名 `prd_sha`，拒绝分支返回结构化 `WF_RECORD_INVALID`（含 `current_plan_version`/`current_prd_digest`/出口）。
- 验证：新增 `repro/combined-replan-draft.py`（green + red）；错误摘要 → `WF_RECORD_INVALID` JSON；跟随草稿 `plan_version` → `WF_OK` 且新批准落盘；red 注入旧候选集合时变红。
- 残留（人裁）：有效 replan + 无效批准时，命令返回 `WF_APPROVAL_MISSING`，但 T 已回 `plan`、旧批准已清空、`approval_history` +1。实测：
  `rc=1 WF_APPROVAL_MISSING | phase plan approval False history 1`。
  设计稿 §4.1/§4.2「同批一次签」与机制稿 §5.2「候选核验在状态写入前」对「拒绝时是否保留回 Plan」给出不同信号；本任务不选边。可选修法（待人裁）：把批准条目的摘要/产物核验前移，未通过则零写入。

### A4 人工验证草稿填全任务摘要（成立，已修）

- 复核：manual 项声明 `content_paths=["pkg/a.py"]`、交付集合另有 `pkg/b.py` 时，`--decision-draft` 给全任务摘要；Check 核分项摘要 → 首次必 `not_run`。`wf help task-check` 已明写「分项按 content_paths 取」，实现与自述相反。
- 改动（机制，`tasks.py::cmd_task_check`）：manual 项复用 `check._verification_content_digest(...)`（与直接验收分支同一实现）。
- 验证：`repro/manual-draft-digest.py`（green + red）；草稿 `content_digest == status.facts.delivery.item_content_digests["v1"]`。
- 残留：无。

### A5 缺双轴 notes 仍先跑验证（成立，已修）

- 复核：省略 `--review-notes` 时验证命令已执行、留下失败 check（计数 1），补 notes 后整轮重跑（计数 2）。
- 根因：`run_check_scope` 的「缺 notes」分支只记 `review_problem` 不拒绝，而不可读/非法分支会拒绝；同一输入面两种待遇。
- 改动（机制，`check.py::run_check_scope`）：缺失与不可读/非法同分支抛 `WF_SEMANTIC_DECISION`，附 `--review-notes-draft` 出口。
- 验证：`test_check_publish.ScopeParseTest.test_scope_rejects_absent_notes_before_execution`（旧实现上不抛即红）；现场复走计数 0，补 notes 后 1。
- 残留：无。

### B4（指引面）wf-start 越过 user-invoked 的 bootstrap 入口（部分成立，已修指引）

- 复核：`wf-bootstrap` 自述 `user-invoked: true` / `disable-model-invocation: true`，设计稿写「仍由人实际调用」；`wf-start` 却让 AI 直接 `task-new --kind bootstrap`，没有请人调用入口。机制侧无可核的「bootstrap 技能被调用」事实，本轮不新增门禁（无已观察失败证据）。
- 改动（指引，`skills/wf-start/SKILL.md`）：新项目 `initialize` 与存量接入分开；存量接入先请人调用 `/wf-bootstrap`，由它清点本地事实并引导建 `--kind bootstrap`。
- 验证：T0/`validate-skills.sh` 全绿。
- 残留：机制仍不核「bootstrap 技能确实被调用」；登记为观察，需人裁是否值得为它新增事实。

## 3. 与材料不一致处（不改的理由）

- **B1 通配触碰面导致几乎每个任务都要 `task-curate --none`**：0.0.28 已加 `curation_default`，通配段刻意不自动记 none（计划 glob 不能证明实际交付不命中；`facts.deferred=wildcard`，Check 按实际交付路径判）。这是有反例支撑的取舍，不是缺陷；不撤销。
- **B2 收工只能全提交或全保留**：设计稿 `:268` 已登记「当前机制不支持」；属产品能力取舍，需人裁，不在修正范围。
- **B3 初始化首次基线仍要第二次人签**：设计稿 `:153`/`:223` 与实现（`tasks.py` 的 `initialize/bootstrap needs an approved baseline-apply first`）冲突；两侧条款都在权威文档里，改哪侧属人裁。
- **B5 五轴复核表单化**：设计稿 `:231` 已承认并保留为「观察数据出现前」的前置；这是设计立场，不是实现违背。改判据属人裁。
- **B6 轻量知识默认把字段缺失当 no-update**：0.0.28 的 `light_knowledge_default` 是 2026-11-30 人裁 A 的落地；设计稿把它登记为例外。与同节护栏的张力属稿子层面，需人裁。
- **B7 §1.1「可逆准备」与「人签封闭清单」对 definition prepare 的信号相反**：设计文本内部张力，只报不改编稿。
- **B8 策展规则三处重复**：当前 `task-flow` 是完整论述，`wf-continue` 是判断句 + 指针，`wf-bootstrap` 是一句判断；已符合「一处论述、其余指针」，不再视为漂移。
- **A 组 §1.1「status 给出的复评入口缺少当下可满足的前置」**：机制侧已改为「重跑同一 `task-rework` 即续做」；`status` 的 next 仍由码表给出 `task-reassess`，属码表/人裁面，未改。

## 4. 新发现（材料未覆盖）

- **同实例返工的中断窗口**（已修）：游标先于 T 的动作完成移动，会让 T 既不能重入又让复评永远等未完成动作。已按「T 落盘 → 动作 done → 游标」排序，并用 `sequence_changes` 幂等收口。
- **A3 的候选集合与拒绝分支是两处独立缺陷**（已修）：只修崩溃会留下「照草稿做仍被拒」；只修候选会留下崩溃。
- **`wf-start` 绕过 user-invoked 入口**（已修指引）：见 B4。
- **`status` 挂起出口由码表决定**（观察，需人裁）：`protocol/states.json` 是码表，未改。

## 5. 未修清单（各一句）

- A3 同批拒绝后的状态语义（人裁：是否保留回 Plan）。
- B2 部分提交 + 部分保留（产品能力，人裁）。
- B3 初始化首次基线是否需要第二次人签（设计稿/机制稿冲突，人裁）。
- B5 五轴复核是否收缩为「覆盖缺口不得冒充 pass」（设计立场，人裁）。
- B6 轻量知识默认与护栏的张力（设计文本，人裁）。
- B7 §1.1 两段对 definition prepare 的信号冲突（设计文本，人裁）。
- B4 机制是否核「bootstrap 技能被调用」（无已观察失败，观察）。
- `status` 挂起 next 与 release 失败后的出口（码表，观察）。

## 6. 验证与下一步

- 验证命令：T0 `python3 -m unittest discover -s scripts/tests -t .` → 2450 OK（43 skipped）；`bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green` → 160 单元 fail=0 / GATE-OK（run_id=1796045439330-828529-2fd362c1f385）；设计闸门 100%/100%、93/93、14/14、4/4；`check-doc-refs.py` 0；`validate-skills.sh` 25。
- 新增/修改测试：`repro/rework-interrupt-resume.py`、`repro/combined-replan-draft.py`、`repro/manual-draft-digest.py`（三者均 both 通过）；`test_rework_reassess.py`、`test_check_publish.py`、`test_source_coverage.py` 计数与断言。
- 未验证：真实宿主 `/clear`/跨宿主切换、外部 reviewer、安装/升级/卸载端到端、T3 全量 red；发行树按约束未重建，`build-wf-release.py --verify` 现在会报字节不一致（预期）。
- 待你同意：提交本任务改动（只暂存本任务路径）、Trellis 归档；以及上面 5 条人裁项的方向。


---

# 第 2 轮增量（2026-11-30）

- 修：01（续做沿用登记意图的固定 R/动作 id）、06（不同决定拒绝，不混两份）、07（机械修订后草稿版本归一）、08（替换决定绑定当前任务与规划/PRD 摘要，预览与应用共用）、F1（`HUMAN_PLAN_KEYS` 登记 `contract_changes`/`review_environment`）、F4（续做锚点改为登记意图）、F6（`proc_state` 三态，读不到 /proc 不再判死）。
- 人裁：03 同批拒绝后状态语义（实测 `WF_APPROVAL_MISSING | phase plan approval False history 1`）；F2 机制稿通配例外；F1 的机制稿 §1.3 schema 行。
- 驳回：F5（范围核对 `check.py:1371` 先于 notes `:1573`；现场首报 `WF_WORKSPACE_UNRESOLVED`，非 notes 遮蔽。notes 前置是既有选择，A5 只把缺失改为拒绝）。
- 观察：F3 c 档双签噪音（未复现核心失败）。
- 验证：T0 **2456 OK**（43 skipped）；全量 **162 单元 fail=0 / GATE-OK**（run_id=1796048405096-1216214-7e8c2f6d6555）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25。新增 repro 2 个（`task-replace-binding`、`mechanical-draft-version`）并扩了 `rework-interrupt-resume`（场景 1/2/3，red 注入忽略意图）。
- 未验证：真实宿主 /clear、外部 reviewer、安装升级卸载端到端、T3 全量 red；发行树未重建。


---

# 第 3 轮增量（2026-11-30）

- 修：01/F7（续做按固定 id 重建目录、staging 残留可重入）、08（已批准任务只认批准对象，批准后编辑的 PRD 字节不再被接受）、09（实例归属按写作用域，嵌套返工不释放实例写权）、10（授权先于任何 writer 写入，保留 busy 优先出口）、11（终态已持久化、写权未释放时重跑只补释放；idle 仍按已结束拒绝）。
- 人裁：01 的未批准对象替换摘要取值；F1 机制稿 §1.3 行；F2 机制稿通配例外；03 同批拒绝后状态。
- 驳回：F5（范围核对先于 notes；首报 `WF_WORKSPACE_UNRESOLVED`）。
- 观察：F3（c 档双签噪音）。
- 本轮修正自身暴露并已收口：`definition prepare` 的 `previous` 读取被移动后遗漏（全量 runner 抓出）；终态释放续做把 idle 重入当成功（`instance-task-phases` 抓出，已改为只认 held）。
- 验证：T0 **2456 OK**（43 skipped；一次 `test_execution` 超时用例满载偶发，单跑/复跑均绿）；全量 **163 单元 fail=0 / GATE-OK**（run_id=1796050602256-1757093-6b541058cc3a，59 套件 + 5 流程/extra + 99 repro）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25；`git diff --check` 通过。
- 新增 repro：`prepare-authorization-writer`；扩展 `rework-interrupt-resume`（5 场景）、`task-replace-binding`（批准后编辑 PRD）、`task-rework`（嵌套）、`run-finish`（提交后释放前断点）。


---

# 第 4 轮增量（2026-11-30）

- 修：10 后半（`definition prepare --end` 无准备记录在碰 writer 前拒绝）、12（终态补释放复用锁内 `require_held`，过期代次拒绝）、13（`_deleted_paths` 同名覆盖收回，目录移动的旧路径删除进入提交；`archive_persisted` 要求旧路径在同一提交中消失）、14（`terminate` 复用 `_terminal_resume_result`，提交后中断重跑只补释放）。
- 观察：F8（`released` 未区分「本会话释放」与「本就 idle」，不构成错误结论）。
- 人裁：F1/F2 稿子侧、03、08 未批准对象摘要、F5。代码侧本轮无新增未闭合项。
- 验证：T0 **2457 OK**（43 skipped）；全量 **163 单元 fail=0 / GATE-OK**（run_id=1796052626828-2102429-971feff0ea7f，59 套件 + 5 流程/extra + 99 repro）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25；`git diff --check` 通过。
- 验收覆盖：`prepare-authorization-writer`（普通 prepare + `--end` 无记录）、`run-finish`（过期/当前代次）、`run-terminate`（提交后持权状态复走）、`test_authorization.MovedDirectoryCommitTest`（移动目录提交的旧路径删除）。归档中断的端到端重入未单独复演，路径面由单测 + `f1_ordinary` 全量覆盖。


---

# 人裁落定（2026-11-30，第 5 次增量）

- F1（A）：机制稿 §1.1 Decision 行与 §1.3 plan schema 补 `contract_changes`（bool）/`review_environment`（string[]）及写者、消费者、失败出口。
- F2（A）：§1.3 curation 行补「通配段不自动记 none、不阻塞（`facts.deferred=wildcard`），Check 按实际交付路径判定」。
- 03（A + 门挡）：保留回 Plan；失败 facts 增 `replan_applied`/`phase`/`approval_cleared`/`recovery`；§5.2 补出口句；失败路径断言加入 `combined-replan-draft`。落盘中另发现并修复：失效段原地改 task，`replan_combined` 用改后前像恒假（`facts.combined_replan` 一直 false）。
- 08（B）：维持未批准绑当前 PRD；help 与 §6.3 补口径；新增未批准成功/过期拒单测。
- F5（A）：§3.2 补「输入文件在③前解析、结论在④产出」；代码不动。

验证：T0 **2459 OK**；全量 **163 单元 fail=0 / GATE-OK**（run_id=1796054078812-2277060-0addc5cf3394）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25。


---

# 第 5 轮增量（2026-12-01）

- 10 续：`--end` 不再对别人的写权做判死复位——已结束走只读幂等，未结束遇他人持权报 `WF_WRITER_BUSY`；ended/active 两例单测。
- 13 续：`moved_from` 在 `shutil.move` 之前写入源记录，移动后崩溃重入仍能按意图核旧路径删除；`MoveTaskIntentTest`。
- 15：`task.replace` 续做复用既有意图的 S id/继承/决定，不建第二个继任者；不同决定结构化拒绝；`task-replace-binding` 增中断续做场景。
- 16：`_run_persist_pending` 改用 `HEAD:<snapshot>` 与实例记录同提交核对，暂存区不算持久化；`RunPersistSameCommitTest`。
- 17：`wf help task-replace` 登记必填 `touch_paths` 与 `inherited_paths` 关系；`ReplaceHelpShapeTest`。
- 验证：T0 **2464 OK**（43 skipped）；全量 **163 单元 fail=0 / GATE-OK**（run_id=1796056387133-2819749-755433b51c48，59 套件 + 5 流程/extra + 99 repro）；设计闸门 100%/100%、93/93、14/14、4/4；doc-refs 0；skills 25；`git diff --check` 通过。
