# wf 按 dogfood 证据收敛：真值对齐、减法与机制补足

## Goal

把 wf 框架从"机制越积越多、指引与实现开始互相矛盾"收敛回"机制算事实、AI 判语义、人签承诺"：

- 修掉会产生**错误动作或错误事实**的机制缺陷；
- 删掉**失去消费点**的机制与步骤（减法），让人和 AI 都少走一步；
- 把机制**已经知道的事实**从 AI 手里收回来（补足），不再要求 AI 转写可推导字段。

依据是 traffic_monitor 四份 dogfood 会话（`/tmp/traffic_monitor_1..4.md`）与当前源码复核，
不以两份外部审查报告的结论为准（其中约一半已过期，见 `design.md` 的裁定表）。

## Background（已核实的当前事实）

### 会产生错误动作/错误事实的缺陷

- **F1 `contract_changes` 类型不匹配**：PRD 机读块写 `contract_changes: true` 时，
  `tasks.py:2935-2941` 把布尔值传入 `scope.contract_surface_condition`，后者在
  `scope.py:309` 执行 `list(declared)` 抛 `TypeError`，被 `tasks.py:2945-2947` 的
  `except Exception` 吞成 `unknown`，facts 写成 `contract-surface-unavailable: 'bool' object is not iterable`。
  已本地复现。结果侥幸仍是 complex（unknown 也提复杂），但理由错误，且该 `except` 会掩盖后续真实异常。
- **F2 replan 后的 `--include-preexisting` 指引与实现相反**：`wf-continue:20` 与
  `control-flow:83` 教 AI「replan 后重开工会把本会话刚写的交付记成 preexisting，用
  `archive --draft --include-preexisting` 接手」；实现 `tasks.py:5000-5050` 明确复用首次
  `entry_snapshot`（"避免把本任务已写修复洗成 preexisting"）。照指引做会把开工前已存在、
  内容未变的面内路径一并写进 `commits`（`tasks.py:8008`），扩大提交面。
- **F3 `.wf/tasks/<非当前任务目录>` 被静默当成"其他任务路径"**：dogfood 会话 1 把
  `review-notes.json` 写进 `.wf/tasks/<id>/`（少 `-wf-spec` slug），入口按
  `session-flow:60-64` 的三态解析把它读成别的任务路径并拒绝，错误信息指向错误原因。

### 失去消费点、可以减掉的机制

- **F4 审查失败即强制复盘**：`gates.py:269-278` 把 `review_fail` 列为触发，
  `task.retrospective-done` 变 required；finding、disposition、修复提交与新 Check 已完整记录同一事实，
  复盘不改变任何下游动作（dogfood 归档前被要求补写两次失败审查的复盘）。
- **F5 `attempts[]` 恒单元素**：`review.py:3167-3174` 懒创建一次后无任何代码追加第二个 attempt
  （dogfood 现场的 `review-restart`/`review-reauthorize`/`reopen-reviewed` 已不在 `COMMANDS`）。
- **F6 `enable` 只剩重复 doctor**：`cli.py:1268-1300` 的 `cmd_enable` 只做
  `trellis.status_facts` + 恒 `None` 的 `check_platforms` + warnings；`status` 已给
  `facts.trellis.checklist`（`cli.py:976`）。dogfood 会话 2/3/4 的"必须先 enable"误解由这个名字产生。
- **F7 信封身份旗标**：`GLOBAL_FLAGS` 在全部命令注册 `--envelope`/`--envelope-last`/`--session`
  （`cli.py:3976`），缓存目录 `.wf/.runtime/envelopes`（`cli.py:149`），`bin/wf.py:419-422` 写
  `WF_HOST_ENVELOPE` 但全库无读者。设计说信封只在 review-context 兼容署名路径使用
  （`session-flow:3`），实现里它同时是通用 `inputs` 载体——两套语义混在一个旗标面。
- **F8 已验证死代码**：`session.update_runtime_if_owned`/`new_instance_id`（`session.py:114/134`）零调用；
  `judgments.py:414-478` 判断质量对照段全库零调用；`check_platforms` 恒 `None` 导致
  `cli.py:1251`、`tasks.py:2337/2558`、`runs.py:1934` 的 `if code:` 全为死分支。

### 机制已知道答案、却仍要 AI 转写的字段

- **F9 TDD 红绿引用**：`check.py::tdd_evidence_problem` 的 `red_command_ref`/`green_command_ref`
  实际就是 `verification_id`；机制同时持有历史失败运行（`execution.verification_runs`）与本次通过运行，
  可精确推导，却要求 AI 手填。

### 重复求值

- **F10 归档重复求值**：草稿路径 `tasks.py:8417`、`archive_precheck`（`tasks.py:2184-2196`）、
  提交后 `tasks.py:8755` 各跑一次 `before_archive` 全量求值；`evaluate` 对每个步骤调 `verify_step`
  （含文件哈希、spec 匹配、报告重核）。

### §1.1 表述问题

- **F11 主动触发把宿主拦截写成通则**：§1.1:35 称"人调用入口在宿主侧声明 `disable-model-invocation`、
  由宿主拒绝模型直接调用"；Codex/DSH 没有该拦截，dogfood 里模型自己 `cat .agents/skills/wf-start/SKILL.md`
  就能读。§1.2:132 已承认"不识别时以正文约束"，§1.1 应与之一致。
- **F12 判据句缺"存量复审"执行句**：§1.1:53-60 的资格/后置条件正确，但没有规则要求每次修订重跑；
  §1.6:203 的"不是终身豁免"只约束固定流转清单。
- **F13 指引就地例外已漂移**：§1.1:72-75 的"五处同批对齐"例外，在 `wf-continue:20` 与
  `control-flow:83` 两处**同错**，证明多副本自觉对齐不可靠。
- **F14 原则表过密**：§1.1:38 的"强度如实声明"单行 800+ 字，把 `review-decide` 判定形制塞进原则表；
  §4.3:313 单段 1500+ 字、内嵌 6 个人裁日期。违反 §0 自身"实质修订须重写为当前生效语义"。

## Requirements

### G1 真值对齐

- **R1** 修复 F1：`contract_surface_condition` 接受 `bool`/`list`/`str` 声明并给如实 facts；
  该路径不得再用裸 `except Exception` 把类型错误伪装成"证据不可读"。
- **R2** 修复 F2：删除 `wf-continue` 与 `control-flow` 中与实现相反的 replan/preexisting 断言，
  改为"重入沿用首次快照；只有开工前已存在的面内路径才需要 `--include-preexisting`"。
- **R3** 修复 F3 的声明面：`authorize.py:10` 的"口径唯一来自 redaction.json"改为与实现一致
  （策略/keep 规则在 `redaction.json`，运行期遮罩正则在 `check.py`，`redaction.baseline.json`
  由 `scripts/tests/wf_protocol` 的不变量⑥守护"只增不减"——复核后确认它是**真实消费者**，不删除）。
- **R4** 修复 F11–F14：重写 §1.1 相关段落与 §4.3 复杂度段为当前生效语义；同步
  `wf-framework-design.index.md` 与 `scripts/validate-wf-design.py` 全绿。

### G2 减法

- **R5** 修复 F4：`task.retrospective-done` 只由 `rework` 触发；`review_fail` 降为 Check/归档 facts
  的提示，由 AI 判断是否值得复盘。同批改设计 §4.4、`task-flow`、§8.2 场景行。
- **R6** 修复 F5：删除 `attempts[]`；历史失败由既有 append-only `reviews.rounds[]`（每轮 verdict）
  承载，**不新增**"失败轮次"容器（无消费点的字段不写）。旧记录只读兼容。
- **R7** 修复 F6：删除独立 doctor 实现与 AI 面 `enable` 步骤；`enable` 保留为 `status` 的一行别名
  （输出与 `status` 同源），文档不再把"启用"写成步骤。
- **R8** 修复 F7：退役 `--envelope-last`/`--session`、信封缓存、`remember_envelope`、
  `WF_HOST_ENVELOPE` 与身份回退；保留 stdin / `--envelope <file>` 作为**唯一 inputs 载体**并写进 help。
- **R9** 修复 F8：删除已验证零消费者的死代码与死分支（保留维护面 `writer.*`——`scripts/wf-dev-deploy.py`
  仍在消费，见 design 的排除项）。

### G3 机制补足

- **R10** 修复 F9：`task-check` 的准备/草稿阶段按 `verification_id` 推导红绿引用并预填；
  AI 只写 `assertion`/`red_reason`/`properties`。
- **R11** 修复 F3 的机制面：写入/读入目标落在 `.wf/tasks/` 下且不是当前任务目录时，入口直接
  `WF_PATH_INVALID` 并给 `--out` 回显路径；`session-flow` 的三态规则收敛为一句 + 指针。
- **R12** 指引收敛：审查 pass 后采纳建议的后果只在 `wf-review-action` 写一次；§1.1 默认规则补
  "缺环境时先说明哪项承诺验不了，其他独立工作照常推进"。

### G4 求值收敛

- **R13** 修复 F10：归档提交后不再跑整组 `evaluate`；提交前记录 `_archive_state`
  （`check_identity` + `check_anchor` + **工作树 PRD 重算的 plan version**），提交后比对，
  相同才跳过，不同则 fail-closed 跑原门禁（PRD 在提交窗口被 hook 改动也必须使快速路径失效）。
- **R14** 回执链窄化：删除 `step_anchor` 哈希与 findings 里的 `anchor` 回显（无门禁消费），
  保留 `occurrence`/`rule_version`/`result`；若实测会破坏 `once` 重入语义则回退并记录原因。
  **本轮不做**：`r79_tests` 与机制稿哈希域登记依赖该公式，按预设回退条件记为待办。

### G5 复核补充（第三轮外部审查采纳项）

- **R16** `spec_output_codepoints` 只影响一次显示多少正文、不参与任何 Check 判定：
  与两项提醒键一起排除出检查锚点（否则别人调大预算会让本任务旧 Check 失效）；
  `knowledge-flow` 不再把"预算截断"写成门禁失败，改为"入口提示按需补读"。
- **R17** 归档草稿必须让**面外新增路径**跟到人签：`unattributed_new` 进草稿 facts，
  摘要分别呈现"在提交里（未确认归属）"与"不会随本次提交（若是本任务产物先扩面）"，
  避免把"工作树跑绿"当成"回归测试已交付"。
- **R18** TDD 红候选按**当前验证定义摘要**筛选（缺摘要或旧定义不选），与正式
  `tdd_evidence_problem` 同口径；哪条失败复现了目标行为仍由 AI 判断。

### 交付面

- **R15** 同批更新：设计稿、机制稿、实现稿、`payload/workflows/*.md`、13 个 skill、
  `payload/lib/wflib/*`、`scripts/tests/wf_runtime` 与 `wf_review`/`wf_protocol` 测试、`dev-manifest.json`
  （如资产变化）、发行树（版本号由人决定，本轮不 bump）。

## Acceptance Criteria

- [ ] **AC1** 用 PRD 机读块 `contract_changes: true` 走 `task-approve --draft`，`complexity_proposal`
      的契约条件 facts 为 `declared`（不再是 `contract-surface-unavailable`），且分级仍为 complex。
- [ ] **AC2** 在已开工任务上 replan 后重开工，`facts` 不把本任务已写路径列为 `preexisting_in_scope`；
      `wf-continue`/`control-flow` 中不再出现"重开工会记成 preexisting"的断言。
- [ ] **AC3** `--review-notes .wf/tasks/<非当前任务目录>/x.json` 被入口以 `WF_PATH_INVALID` 拒绝，
      出口给 `--out` 回显路径；正确任务目录的同一文件正常接受。
- [ ] **AC4** 存在 `review_fail` 历史但无返工的任务，`task.retrospective-done` 不再是 required；
      存在返工 R 的任务仍要求复盘覆盖。正反例各一条测试。
- [ ] **AC5** 新任务 `reviews` 不再产生 `attempts[]`；旧记录带 `attempts` 仍可读、可判定，
      历史失败事实仍能重建（`retrospective_triggers` 只认返工）。
- [ ] **AC6** `wf enable` 与 `wf status` 的 Trellis/doctor 事实同源；文档与 skill 中不再有
      "先 enable"步骤；`COMMANDS` 中 `enable` 指向与 `status` 相同的实现。
- [ ] **AC7** `--envelope-last`/`--session` 不再被接受（`WF_USAGE_INVALID`）；`--envelope <file>`
      与 stdin 仍能传 `inputs`；`.wf/.runtime/envelopes/` 不再产生；`WF_HOST_ENVELOPE` 不再写入。
- [ ] **AC8** 删除的符号全库零引用（`grep -rn` 覆盖 `docs/workflows/wf/payload`、`scripts`、
      `docs/workflows/wf-cli`），且 `scripts/wf-dev-deploy.py` 仍能导入 `wflib.writer` 并完成部署预览。
- [ ] **AC9** 开启 TDD 的任务在 `task-check` 准备阶段得到预填的 red/green 引用；历史失败运行缺失时
      仍 fail-closed 并给"先跑红"的出口。
- [ ] **AC10** 归档命令在一次执行中对 `before_archive` 的步骤面只做一次权威求值（可用计数/日志断言），
      提交后内容变化仍以 `WF_CHECK_STALE`/`WF_PERSISTENCE_FAILED` 拒绝。
- [ ] **AC11** `python3 scripts/validate-wf-design.py` 全绿（含覆盖率 ≥90%），
      `docs/workflows/wf-framework-design.index.md` 反查列同批更新。
- [ ] **AC12** 全量 `scripts/tests/wf_runtime` + `wf_review` + `wf_protocol` 通过；
      `python3 scripts/build-wf-release.py --verify-token-parity` 通过；`./scripts/validate-skills.sh` 通过；
      `python3 scripts/check-doc-refs.py`（如存在）为 0。**发行树本轮不重建**（`--version` 与 tag 由人 bump；
      bump 前 `build-wf-release.py --verify` 预期失败，登记为待发行项，不手改 `docs/workflows/wf-release/`）。

## Out of Scope

- Trellis 硬阻断的强度（2026-12-10 人裁）、实例子系统的去留（2026-12-10 人裁）。
- `workspace_exclusions` 的结构重构、审查槽位份数声明、`--quote`/`--seen-digest` 的取舍（Phase A 已判为观察项）。
- `writer.*` 维护面与 `lock` 存活探测族（`scripts/wf-dev-deploy.py` 与 r75/r76 测试仍在消费）。
- 版本号 bump、tag、推送、提交（提交需另行同意）。
- 两份外部审查报告中已过期或与现行人裁冲突的条目。

## Open Questions

（无。Phase A 已澄清；剩余为实现选择，属 AI 自决面。）
