# wf phase-b：控制流减法、提交一致性与文档收敛

## Goal

按用户 Phase A 裁决执行 wf 控制流的第二阶段修正：先修真实缺陷，再做已批准的三项减法，最后收敛文档与指引。三个批次严格按 A → B → C 的优先级执行；批次 A 未通过验证前不进入批次 B。

本任务只做用户已确认的范围，不重新讨论 Phase A 中“不重开”的决定。

## Source Evidence

- 2026-12-11 阶段 A 分析（本会话）：四份 traffic_monitor 会话 `/tmp/traffic_monitor_1..4.md`、当前 `docs/workflows/wf/` 源码与协议表、`docs/workflows/wf-framework-{design,mechanism,implementation}.md`。
- 关键证据：`tasks.py:8902-9001` 的归档预检/提交/后置窗口；`review.py:963-972` 的 disposition 关闭语义；`gates.py:1161-1170` 的 C3 报告保管阻断；`authorize.py:282-309/496-533` 的 repo_rules 内容绑定；`session-flow.md:63-66` 的路径三态；`wf-continue:24` 的排除失效说明。
- 证据缺口：`/home/xzc/.zcode/cli/log/zcode-2026-11-08.jsonl` 不存在；该缺口已在 `docs/workflows/wf/analysis/dogfood-second-audit-dispositions.md:7` 登记。本任务不宣称已核对原始 review 日志。

## Confirmed Decisions (D1–D7)

| 编号 | 用户裁决 | 本任务执行方式 |
|---|---|---|
| D1 | 不重开 2026-12-07 对 `--seen-digest` 的驳回 | **保持现状**，不删除 `--seen-digest`/`--seen-plan-version`/`--seen-paths`，不在本任务改人签直连通道 |
| D2 | 不重开 2026-12-10“实例不是删除候选” | **保持现状**，不删除、不冻结实例子系统，不改 `instance-flow` 的默认路径 |
| D3 | 不重开 2026-12-10“任何 `.trellis/` 全停” | **保持现状**，不放宽 Trellis 硬阻断 |
| D4 | 返工复盘硬门禁不可移出 required | **保持 `task.retrospective-done` required**，不改触发集合与门禁 |
| D5 | C3 报告保管阻断可降为事实 | 保留报告缺失/损坏的事实投影与 `unverifiable` 状态，但不再作为归档完成条件；判定时仍要求报告可核 |
| D6 | 处置枚举改名 | 将“关闭”语义从 `accepted` 改为 `resolved`/`invalid`，旧值只读兼容；`rejected`/`deferred` 不关闭 |
| D7 | `repo_rules` 接受任务级路径授权、去掉逐次内容重签 | 保留 K6 动作门禁与提交授权合并判据；`repo_rules` 只按任务+路径覆盖，不再按内容摘要逐次失效；`delete` 的内容绑定不变 |

## Requirements

### R1 归档提交内容一致性（批次 A，P0）

- 归档业务提交前，入口必须核对“暂存区实际内容”与“预检时 Check 所验证的内容”一致；不一致时在 `git commit` 前拒绝，不产生携带未验证字节的提交。
- 归档提交成功后，只按**实际提交的 blob** 判定持久化；提交之后工作树里出现的新编辑必须作为 `post_commit_edits` 事实报告，不得误报 `WF_PERSISTENCE_FAILED`。
- 同一判定只保留一处实现：预检、`_commit_paths`、`changes_persisted_fact` 共用同一个内容摘要函数/口径，不在归档主路径另写一套。
- 失败出口：新增原因码或复用 `WF_PERSISTENCE_FAILED` 时必须在 `codes.json` 登记 tier/exit/prohibited_repairs；不得只打印新字符串。

### R2 共享文件归属（批次 A，P1）

- `archive --draft` / `wf-finish` 必须让“人签的提交路径”旁能看见逐路径归属证据：该路径是否同时属于另一在途任务的待交付集合、开工前是否已存在、当前 diff 摘要。
- `wf-finish` 的“收工前判断”增加第五项：逐路径判“我改的 / 不确定 / 别人的”；“不确定”交人，“别人的”走排除或让对方先处置。
- 机制只提供事实，不新增“单写者锁”或“同文件一律阻断”。同一文件、双方都在途且都未登记 WIP 时，仍按现有 `touch_overlap`/`shared_paths` 事实处理；不得把“路径相交”直接升级为新的全局门禁。
- 若人签提交集合包含“明确属他人且未处置”的路径，归档入口必须给出可执行出口（排除/对方处置/人裁），不能静默提交。

### R3 显式对象收口（批次 A，P1）

- `stop --draft` / `stop --preview` 不再从旧 binding 补默认对象；没有显式 `--task` 时按用法错误处理，并给 `status` 列活动任务 + 带 `--task` 重跑的出口。
- 不恢复任何会话写权、代次或绑定前置；只去掉“隐式对象”这一处旧语义。

### R4 C3 报告保管降为事实（批次 B，P1）

- `review-decide` 仍要求本轮报告可读、结构/锚点/摘要有效；不可读报告不能产生结论。
- 判定通过后，报告文件后来缺失/损坏/被改动不再阻断归档；`status`/归档预览只报 `evidence_unavailable` 事实，并保留已记录的 `report_digest` 与 verdict。
- `review-accept-unknown` 仍保留给“判定时确实无法核实”的人裁放行，不再用于“判定后文件丢失”。
- `repair_scope.conditions` 不再把 C3 作为完成条件；`unverifiable` 只作事实投影。若保留 C3 字段，必须固定为 `true` 并附 `evidence_unavailable` 说明，避免“条件 false 但归档放行”的自相矛盾。

### R5 处置枚举改名（批次 B，P1）

- 新规范值：
  - `resolved`：问题已修复/已核实并关闭（需要修复侧证据，沿用现有 `verified` 规则）。
  - `invalid`：误报/重分类，经复核关闭（不需要修复证据，但需要 `disputed` 复核与理由）。
  - `deferred`：本轮不处理，不关闭。
  - `rejected`：人/主会话驳回该处置，不关闭（保留现有语义）。
- 旧值兼容：`accepted` 读取时映射为 `resolved`；`amended` 读取时映射为 `deferred`；旧 `rejected` 保持不关闭。写入新值后不得再产生旧值（除非显式兼容读取）。
- `open_findings` 只把 `resolved`/`invalid` 计入关闭；`deferred`/`rejected` 仍进 `not_closing`。
- 更新 `review.py` 校验、`wf help review-decide`、`wf-review-action`、`wf-repair-loop`、机制稿 K10/K4b 相关段落与测试。

### R6 `repo_rules` 任务级路径授权（批次 B，P1）

- `authorize record choice=repo_rules` 仍要求人的 `quote`/`by`/`source`，仍按任务+路径集合覆盖；同一任务内再次编辑同一路径不因内容变化失效。
- `repo_rules` 不再写/核 `content_digests` 与 `content_bound_patterns`；旧记录里的这些字段只读忽略，不追溯失效。
- `delete` 仍保留内容绑定（确认时内容摘要与当前内容核对）；`export`/`expand` 语义不变。
- 已被同一份提交授权精确路径覆盖的规则文件，仍按现有 `repo_rule_paths` 合并判据不再单列。

### R7 文档与指引收敛（批次 C，P2）

- 修正 `wf-continue` 的排除失效说明：先按内容摘要判；内容未变时即使 `owner_task` 结束也保持排除；内容变化后才看归属任务是否仍覆盖。
- 设计稿 §1.1 的“检测到变化 ≠ 改变承诺”收紧为：AI 判断影响；只有改变目标/验收/授权边界或需要人承担残余风险时才在同一决定里由人确认；AI 判无影响时记录依据继续。
- 清理已退役概念在正文中的“当前语义”残留（至少：`project_id` 验收行、`~/.wf/interpreters.json`、`writer release` 的当前指引、`enable --new-session`）；历史解释移入变更记录/附录，不留在日常 skill 的主路径。
- `lint report` 在 `verdict=pass` 但存在 `axes: uncovered` 时给 warning/false-ok，明确“这份报告不能单独产生 pass”，避免 reviewer 以为 lint 绿就能判定。
- 日常命令页与维护命令页分离：quick-reference 只保留日常闭环，维护/罕见命令由 `wf help` 发现；不删除命令本身。

## Non-Goals

- 不改 `--seen-digest`/`--seen-plan-version`/`--seen-paths`（D1）。
- 不删除/冻结实例执行子系统（D2）。
- 不放宽 Trellis `.trellis/` 阻断（D3）。
- 不把返工复盘移出 required（D4）。
- 不降低复杂任务审查、必要验证、人签完成门禁、知识回流（charter T4）。
- 不新增 skill、层级、状态机、配置键、后台服务或单写者保护。
- 不改 `stop` 的多组 commit/keep 能力本身；本任务只收口 `stop --draft` 的隐式对象。
- 不 bump wf 版本、不改 README 目标版本；发版由人单独发起。
- 不重建发行树；`build-wf-release.py --verify` 只在收口时报告差异。

## Acceptance Criteria

- [ ] AC1 归档预检后、提交前修改任一交付文件，入口在 `git commit` 前拒绝；错误带路径与内容摘要，且不产生业务提交。
- [ ] AC2 归档提交成功后修改同一路径，入口报 `post_commit_edits` 事实，不报 `WF_PERSISTENCE_FAILED`；重入归档仍能正确识别已提交内容。
- [ ] AC3 归档草稿/`wf-finish` 能看到逐路径归属证据（`diff_digest`、`shared_path`、`preexisting`）；`wf-finish` 有第五项“归属”判断；没有新增单写者门禁。
- [ ] AC4 `stop --draft`/`--preview` 无 `--task` 时拒绝并给 `status`/`--task` 出口；带 `--task` 的 draft 仍可用。
- [ ] AC5 判定通过后删除/改坏报告文件，归档不再被 C3 阻断；`status`/归档预览显示 `evidence_unavailable` 事实；判定时报告不可读仍拒绝。
- [ ] AC6 `resolved`/`invalid` 关闭 finding；`deferred`/`rejected` 不关闭；旧 `accepted` 读取为 `resolved`，旧 `amended` 读取为 `deferred`；help/skill/mechanism 同步。
- [ ] AC7 `repo_rules` 授权在任务内改同一路径不再要求重签；新增路径仍需新确认；`delete` 的内容绑定仍生效；旧记录只读兼容。
- [ ] AC8 `wf-continue` 排除说明与 `scope.exclusion_states` 实际行为一致；§1.1 “检测到变化”表述不再被读成“每次变化都人签”。
- [ ] AC9 `lint report` 对 `verdict=pass` + uncovered axes 给 warning/false-ok；旧最小报告只读兼容。
- [ ] AC10 退役概念不再以“当前规则”出现在设计稿/机制稿/实现稿/skill 主路径；`validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh`、`check-doc-refs.py` 全绿。
- [ ] AC11 相关 T0 单测与定向 runner 子集通过；没有因本任务引入新的 `WF_*` 未登记码、未登记字段或未登记资产。
- [ ] AC12 批次 A 未全绿前不进入批次 B；批次 B 未全绿前不进入批次 C；每批结束在任务记录写明实际通过/失败/未运行。

## Constraints

- 改动限定在 `docs/workflows/wf/`、`docs/workflows/wf-framework-*.md`、`docs/workflows/wf/analysis/`、`scripts/validate-wf-*.py`、`scripts/check-doc-refs.py`、必要的 `scripts/tests/wf_runtime/**`、`scripts/tests/wf_review/**` 与任务记录。
- 不引入新 skill/层级/命令；所有判定收敛到既有入口与既有记录字段。
- 设计稿/机制稿修订按 `.trellis/spec/docs/wf-design-revision-gate.md`：同批更新定义、消费点、场景行、索引与机检；机制稿 §0.1 输入摘要同步。
- 新增/修改记录字段必须同批更新机制稿字段表、`dev-manifest.json`（如新增资产）、`states.json`/`codes.json`（如新增码）与测试。
- 任何“机制算得出的绑定字段”由入口预填；本任务不新增要求人转录机器值的字段。
- 提交与收尾只在用户明确同意后执行；本阶段不执行。

## Risks / Open Questions

- **D6 改名兼容**：旧 `accepted`/`amended` 记录可能存在于活动任务；方案是读取时映射、写入只写新值，不迁移历史。若你希望保留旧值同时可写，需在实现前明确。
- **C3 降级**：报告文件丢失后归档不再阻断，但“判定时报告不可读”仍拒绝；需用正反例锁住边界，避免变成“所有不可核实都放行”。
- **repo_rules 去内容绑定**：同一任务内改同一规则文件不再重签，可能让“确认后又被 AI 改回”的路径失去内容级审计；保留 `record_log` 与提交授权作为事后核对面。若你认为这不够，需在实现前改回“仅对新增路径重签”的更窄方案。
- **共享路径归属**：本任务不新增门禁，只在草稿/收工指引中给证据；如果 dogfood 仍出现“人没看 diff 就签”，下一轮再考虑把“同路径 + 他人待交付”升为需人确认的事实。
- **文档收敛**：退役概念清理容易误删仍有消费者的说明；每处删除前先全局 grep，并把历史移入 `round-history.md`/附录，不直接删除证据。
