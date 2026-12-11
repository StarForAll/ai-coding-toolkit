# 收敛 wf 控制流：清除单写者/绑定/谱系残留并修正审查与路径判据

## Goal

在不新增 skill、层级或状态机的前提下，收敛 `docs/workflows/wf/` 的控制流：

- 删除已退役的单写者/绑定/`project_id` 谱系在执行面、诊断面、文档面和协议表中的残留；
- 修正会直接产生错误结论或错误阻断的路径语义、Check 内容域、Trellis 检测和启动诊断；
- 把审查、收工、定义准备、复杂度与拒绝项中“保护错对象”的限制降回 AI 指引或最小机械事实；
- 用同一批回归用例和构建期校验锁住结果，避免问题遗留。

本任务只做减法、收敛和纠错，不新增产品能力。

## Source Evidence

- 2026-12-11 阶段 A 分析：四份 traffic_monitor 会话（`/tmp/traffic_monitor_1..4.md`）、当前 `docs/workflows/wf/` 源码与协议表、`docs/workflows/wf-framework-{design,mechanism,implementation}.md`。
- 已核实的历史证据：会话 2/3/4 的单写者/绑定阻塞；会话 4 的第 5 轮 pass 后修订无出口、第 8 轮审查链；`.unipi`/`.gitignore` 工作区阻断；`task-rework` 两轮上限死锁（当前设计已删轮次上限）。
- 证据缺口：`/home/xzc/.zcode/cli/log/zcode-2026-11-08.jsonl` 不存在；reviewer 侧只依据会话 4 中嵌入的 `dsh`/`zcode` 报告与上一轮台账转述，不宣称已核对原始 review 日志。

## Confirmed Decisions (D1–D8)

以下 8 项已由用户逐项确认；本任务按此执行，不再重新讨论选项。

| 编号 | 决定 | 采用方案 |
|---|---|---|
| D1 | `project_id` | 删除“项目谱系身份”语义与 `repair --rebuild-project-id`；审查暂存目录改用项目根哈希；旧配置键按未知字段保留、不再消费 |
| D2 | `definition prepare` | 删除准备范围人签与 `--end` 的工作区处置流程；定义起草不再需要独立人签，创建实例的版本/输入/适用性确认仍是人签 |
| D3 | `stop` | 允许一次 `stop` 同时给出 commit 子集 + keep 子集；不新增状态机，只按路径记录处置 |
| D4 | `changes-persisted` | 从独立 `before_archive` required 步骤移到 `archive` 后置 / `task.archived`；保留实际提交检查强度 |
| D5 | `prefix-unexcluded` | 从自动复杂降为 `complexity_hint`；只有 `witnessed` 或实际契约/门禁变化自动复杂 |
| D6 | `implementation_cli` | 改为可选 advisory；删除首次 launch 的硬要求和“换 CLI 使旧审查失效”；`review_binding` 改核“结论属于最新已发起轮” |
| D7 | `out-of-scope` | 只保留 `concept` 唯一、文件名一致、追加不覆盖；`## 既往请求` 段与固定行格式降为指引/警告 |
| D8 | 最小审查报告 | 要求 `read-scope` / `excluded-scope`；默认 `read-scope=["materials"]`，按本轮 launch 的 exclusions 校验 |

## Required Correctness Fixes (F1–F5)

这些不是新决策，而是同一收敛批次中不修就会让 D1–D8 留下错误结论或假阻断的既有缺陷；均已在阶段 A 用源码或本机实验核实。

| 编号 | 必须修正的事实 | 证据 |
|---|---|---|
| F1 | 字面路径（如 `app/items/[id]/page.tsx`）在授权、stop、归档后回读、审查 diff/status 中仍被当 glob；`match_path` 甚至不能把字面 `[id]` 路径匹配到它自己 | 阶段 A 本机实验；`tasks.py` 的 `_covered_by_grants` / 归档后 `covered_by_request` / stop 覆盖；`review.py` 的 `git diff`/`git status` pathspec |
| F2 | `committed_by_other_task` 的路径只在 facts 中，不进入本任务 Check 内容域；对方后续改动不会使本任务旧 Check 失效 | `tasks.py::work_satisfied_fact` 只返回 `controlled_paths`；`check.py::content_paths` 不含这些路径；设计稿 §4.2 要求同路径修改使旧结果失效 |
| F3 | Trellis 日常检测在 `.trellis/` 被删、但宿主 hook 仍加载时 fail-open | `trellis.py::_detect_base` 只查 `.trellis`/托管块；`detect` 仅在轻量已有发现时才深扫；本机实验 light=false、deep=true |
| F4 | 新装项目的 `status` 把新格式 `writer.json` 报成 `writer record unreadable`，并把没有绑定报成 `no persistent binding` | `tasks.py::startup_check` 要求 `generation` 整数；`install.py` 新 writer 不含 `generation`；本机复现 |
| F5 | 文档/协议/诊断中的退役机制残留会误导下一次维护：设计稿 §4.1/§5.2/§5.4 仍写“核对绑定/不在本会话选另一个/绑定只保存会话归属”，机制稿仍写 spec 读取侧车，实现稿命令表仍列 `bind`/`writer`，`thresholds.json` 的 `project_id` consumer 与 `repair.py` 帮助仍写“解释器确认”，`wf-start` 指向 authoring 路径 | 阶段 A 逐行核对；`validate-wf-docs.py` 当前绿，说明这些漂移不在检查面 |

## Requirements

### R1 路径语义唯一

- 所有“声明路径/授权路径/实际提交路径/未提交路径”比较必须使用同一字面优先判定：条目是真实路径或当前候选路径时只匹配自身，否则按 glob。
- 所有 Git pathspec 对实际路径使用 `:(literal)`；不得用未加 literal 的 `git diff`/`git status` 路径参数处理可能含 `[`、`*`、`?` 的文件名。
- 覆盖：`authorize` 的 expand/delete/repo_rules、`stop` 的 subject 覆盖、`changes-persisted`、归档后回读、审查材料 diff/status、`work-satisfied` 的路径判定。
- 不接受“在个别入口加 `[` 特判”的补丁式修法；必须收敛到一个共享判定函数。

### R2 Check 内容域完整

- `task.work-satisfied` 的 `committed_by_other_task` 事实中，落在本任务批准触碰面内的路径必须进入本任务 Check 的内容域（内容指纹/锚点），但不进入本任务的提交面。
- 这些路径在 Check 之后被任何来源修改/删除/改名时，旧 Check 失效。
- 审查材料若依赖这些路径，必须可见。

### R3 Trellis 硬阻断不留 fail-open

- 日常业务写入口的轻量检测至少覆盖登记过的宿主 hook 配置/hook 文件中的 Trellis 引用；不得只在 `.trellis/` 存在时才深扫。
- `.trellis/` 不存在但仍在加载 Trellis 的宿主集成必须继续 `WF_FLOW_CONFLICT`。
- 不新增持久状态；用有界只读扫描或已有 `status --deep` 事实，不把“没扫到”当“没有”。

### R4 启动诊断不再制造退役假象

- `startup_check` 不再要求 `writer.json` 的 `generation`，不再把“没有持久绑定”作为启动缺项。
- `status` 不再投影 `object_owners`/`binding_history`/旧 writer state 等退役概念；只给显式对象、活动任务、锁/维护事实。
- 新装项目第一次 `status` 不得出现 writer/绑定相关的 blocked/unknown 假阻断。

### R5 `project_id` 删除

- 审查暂存目录使用稳定的项目根哈希，不再读取 `project_id`。
- 删除 `project_id` 的生成、校验、`thresholds.json` 条目、`repair --rebuild-project-id`、设计稿/机制稿/实现稿的谱系契约。
- 旧 `.wf/project-config.json` 中的 `project_id` 按未知键保留，不报错、不消费。
- 不迁移旧项目记录，不新增 schema 版本；`baseline-apply` 不再补该键。

### R6 `definition prepare` 去人签

- `definition prepare` 不再要求 `--authorization`，不再因缺准备授权阻断。
- `--end` 不再要求工作区内未提交定义路径已提交/移走，不再执行准备范围 WIP 处置；只做记录收口。
- 保留静态校验和可选准备记录（用于中断接续/审计），但准备记录不再是实例创建前置；`run create` 继续要求人确认确切版本/输入/适用性。
- 旧准备记录（含 `authorization`）只读兼容。

### R7 `stop` 混合处置

- `stop` 接受一次收工决定内的多个互不相交路径组：一组 commit（需独立提交授权），一组 keep（记录为保留 WIP）。
- `handoff.wip.paths` 只记 keep 组；commit 组按现有精确路径授权提交。
- 两组不得重叠；重叠、遗漏、未授权提交、keep 路径越出批准面/归属不明时仍按现有错误出口拒绝。
- 旧单选记录只读兼容；不新增 `wip` schema 版本。

### R8 `changes-persisted` 后置化

- 从 `required_steps` 的 `before_archive` 面移除 `task.changes-persisted`，不再用 `fulfilled_by=archive_commit` 解释“未完成但可归档”。
- 实际提交、路径覆盖、未处理 WIP、外来改动不捎带等检查保留在 `archive` 动作的后置/`task.archived` 派生事实中。
- `archive_precheck` 不再需要为该步骤做特判；最终门禁第 7 项仍能报告提交结果。

### R9 `prefix-unexcluded` 降为提示

- `governance_condition` 的 `prefix-unexcluded` 不再自动提出 complex；作为 `complexity_hint` 呈现，提示 AI 缩窄触碰面或由人在同一批准中确认复杂。
- `witnessed`（实际命中治理面）和契约/门禁/记录 schema 变化仍按复杂。
- Check 期的治理面“可证包含”声明核对保持硬门，不因降级而放宽。

### R10 `implementation_cli` 可选

- `review-launch` 不再因缺 `implementation_cli` 拒绝；该值可选记录，只进 advisory。
- 删除“结论轮 CLI 与最新 launch CLI 不同即失效”的门禁；改为核“结论属于最新已发起轮，且没有更新的未决轮”。
- 更新 `wf-review-action`、`wf-repair-loop` §6 和设计稿 §6.5，不再教“换 CLI 必须重新 launch”。

### R11 拒绝项去格式执法

- `out-of-scope` 只机械核：`concept` 非空且唯一、文件名与 concept 一致、`add` 不覆盖已有文件、`update` 只追加不重写既有正文。
- `## 既往请求` 段存在性与 `- <日期> ｜ <摘要> ｜ <引用>` 行格式降为 warning/指引，不再阻断合法自由文本。
- 保留“同一 concept 多文件报重复登记”的巡检事实。

### R12 最小审查报告读取边界

- `review-context` 的最小报告骨架加入 `read-scope`（默认 `["materials"]`）与 `excluded-scope`（默认本轮必排面）。
- `review-import`/`lint report`/`review-decide` 的最小报告校验要求这两个字段；`read-scope` 不得与 `excluded-scope` 或本轮 `exclusions` 交叠，路径必须仓库相对。
- 旧五轴报告与已导入旧报告只读兼容；新最小报告不再允许“无读取自述”。

### R13 文档与机械检查同批

- 重写设计稿 §1.1（绝对化表述就地补例外、五副本例外收敛）、§4.1/§4.4/§5.2/§5.4/§5.7/§6.5 的退役残留；机制稿 §8/§9/§11；实现稿当前命令表与历史附录；`thresholds.json`、`states.json`、`repair.py` 帮助、`cli.py` 陈旧注释。
- `wf-start` 的 `payload/workflows/instance-flow.md` 改为 `.wf/workflows/instance-flow.md`。
- `validate-wf-docs.py` 增两类检查：skill 内不得出现 `payload/`/`docs/workflows/` 等 authoring 操作指针；`thresholds.json` 的 consumer 文本不得含已退役语义（如“解释器确认”）。
- `validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh` 全绿；索引按下标回扫更新。

### R14 删除确认零消费者的残留

- `ensure_releasable` 仅测试引用且含退役 writer 语义：删除并迁移该测试断言；不得删除 `writer.maintenance_acquire/release/bump/holder_ref`——它们仍被 `scripts/wf-dev-deploy.py` 消费。
- `run.advance` 写入会话侧车的 `binding_digest/current_task/cursor` 若无读取方，删除该部分写入；保留 `pending_action`/`stop_request` 等真实消费字段。
- 不把“只被测试引用”当成产品消费点。

## Non-Goals

- 不删除/重写实例子系统（设计稿 2026-12-10 人裁保留）。
- 不改复杂任务审查的轮次上限、材料身份、导入后不可覆盖的摘要锁。
- 不放宽 Trellis 硬阻断、不恢复会话写权/绑定/代次。
- 不新增 skill、层级、状态机、配置键或后台服务。
- 不处理本轮未选的 `plan-q` 连续编号、`unverifiable` 三态、`enable`/`confirm-executor`/`--envelope` 清理；它们登记为后续候选，不在本任务改。
- 不 bump wf 版本、不改 README 目标版本；发版由人单独发起。

## Acceptance Criteria

- [ ] AC1 `match_path` 字面路径实验与新增回归用例覆盖 `[id]`/`*`/`?` 文件名：授权、stop、归档后回读、审查 diff/status 均按字面路径，不再误覆盖/误报 `WF_PERSISTENCE_FAILED`。
- [ ] AC2 `committed_by_other_task` 路径进入本任务 Check 内容域；对方后续修改该路径使旧 Check `WF_CHECK_STALE`；该路径不进入本任务提交面。
- [ ] AC3 无 `.trellis/` 但保留宿主 hook 配置/文件时，业务写命令仍 `WF_FLOW_CONFLICT`；只有历史提及/惰性残留不阻断。
- [ ] AC4 新装项目 `status` 不再出现 `writer record unreadable` / `no persistent binding`；启动 facts 只含真实对象/锁/维护事实。
- [ ] AC5 `project_id` 不再生成/消费；旧配置键被保留且不报错；`repair --rebuild-project-id` 不再可用或已删除；审查暂存目录按项目根哈希稳定。
- [ ] AC6 `definition prepare` 无 `--authorization` 可运行；`--end` 不再因未提交定义路径阻断；`run create` 仍要求人确认版本/输入/适用性。
- [ ] AC7 一次 `stop` 可 commit 子集 + keep 子集；`handoff.wip.paths` 只含 keep 组；重叠/遗漏/未授权仍拒绝。
- [ ] AC8 `required_steps` 不再含 `task.changes-persisted`；归档后置能报告实际提交与未处理 WIP，强度不降。
- [ ] AC9 仅 `prefix-unexcluded` 时复杂度提议为 light + hint；`witnessed` 仍 complex；Check 期治理面声明核对仍阻断实际越界。
- [ ] AC10 `review-launch` 无 `--implementation-cli` 可成功；结论轮不是最新发起轮时 `review_binding` 拒绝；CLI 变化不再单独使旧审查失效。
- [ ] AC11 自由文本 `out-of-scope` 拒绝项可通过；concept 重复/文件名不一致/覆盖已有内容仍拒绝。
- [ ] AC12 最小审查报告缺 `read-scope`/`excluded-scope` 被拒；读取面越界按输入不成立；默认 `["materials"]` 可过。
- [ ] AC13 设计/机制/实现/流程/skill/协议表无退役 writer/binding/activation/侧车/`project_id` 当前语义残留；`validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh` 全绿。
- [ ] AC14 `ensure_releasable` 删除且测试迁移；`writer` 维护辅助保留；侧车无读字段不再写；无新增死代码。
- [ ] AC15 相关 T0 单测与定向 runner 子集通过；`build-wf-release.py --verify` 在源树提交前按预期报告差异（不重建发行树）。

## Constraints

- 改动限定在 `docs/workflows/wf/`、`docs/workflows/wf-framework-*.md`、`scripts/validate-wf-docs.py`、必要的 `scripts/tests/wf_runtime/**` 与任务记录；不改其他模块。
- 不引入新 skill/层级/命令；所有判定收敛到既有入口与既有记录字段。
- 删除/降级前先回答“破坏什么承诺”；charter T4 的复杂审查、必要验证、人签完成门禁、知识回流不得削减。
- 任何“机制算得出的绑定字段”由入口预填，不要求 AI 手抄。
- 文档修订按 `wf-design-revision-gate`：设计稿/机制稿/索引/场景行/机检同批；机制稿 §0.1 输入摘要更新；不把历史修订叙事堆进产品规则。
- 提交与收尾只在用户明确同意后执行；本阶段不执行。

## Risks / Open Questions

- **兼容性**：删除 `project_id` 与 `definition prepare --authorization` 会影响旧项目的配置/准备记录；方案是保留旧键/旧记录只读，不迁移、不伪造。若你希望保留兼容命令面，需在实现前改回“可选兼容”。
- **`stop` 混合**：新增的是“按路径组处置”，不是新状态；但会触及 `handoff.wip` 写入口和归档/提交路径，需用“部分提交 + 部分保留”正反例锁住。
- **`changes-persisted` 后置化**：`required_steps` 是发行清单事实，改动会改变 `rules_digest`；本轮只改源码，发版由人决定。
- **最小报告 `read-scope`**：在途报告可能缺该字段；新协议要求会使其被拒。若需要兼容在途轮，需在实现前明确“旧报告只读兼容”的边界。
- **F1 字面路径**：`spec.paths` 的 glob 语法本身无法表达字面 `[` 文件名；本任务只修“声明路径/授权/提交/审查材料”的字面判定，不扩展 spec glob 语法（另记候选）。
