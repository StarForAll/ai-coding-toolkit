# wf 控制流真相对齐与退役清退 — 技术设计

## 1. 架构与边界

### 1.1 两层事实源

| 层 | 事实源 | 本任务处理方式 |
|---|---|---|
| 运行期行为 | `payload/lib/wflib/*.py`、`payload/bin/*.py`、`payload/install.py` | 只改与本次清退直接相关的入口；不重构主干状态机 |
| 帮助面 | `cli.py::COMMAND_HELP` / `COMMAND_FLAGS` / `COMMAND_DISPATCH` | 作为命令形状的唯一权威；文档漂移以它为准 |
| 产品文档 | `payload/workflows/*.md`、`skills/*/SKILL.md` | 按帮助面与实现对齐；删除重复口径 |
| 设计/机制稿 | `docs/workflows/wf-framework-design.md`、`wf-framework-mechanism.md` | 只改与本次语义直接相关的段落；同批更新索引/消费点（若涉及） |
| 发行树 | `docs/workflows/wf-release/` | 本任务不重建；由发行流程统一处理 |

### 1.2 不新增层级

本任务不新增 skill、运行时服务、调度器、micro-task 模式或新的项目级写权。所有修正落在既有入口/文档/测试中。构建期校验是只读脚本/测试，不是运行时机制。

### 1.3 目标文件

**产品文档**
- `payload/workflows/{session-flow,task-flow,control-flow,review-flow,knowledge-flow,quick-reference,instance-flow,maintenance-flow}.md`
- `payload/workflows/*.md` 中与 bind/写权/代次/默认份数/报告到齐/spec 读取相关的句子
- `skills/wf-{start,continue,finish,review,review-action,review-accept-unknown,repair-loop,diagnosing-bugs,spec-update,tdd,bootstrap,grilling,code-review}/SKILL.md`
- `payload/protocol/{states.json,codes.json,thresholds.json,redaction.json}`（只改与退役/阈值/文档一致性相关的键）

**实现**
- `payload/lib/wflib/cli.py`：命令注册、`COMMAND_HELP`、`COMMAND_FLAGS`、`cmd_bind`、`cmd_gate`、`cmd_enable`、`cmd_spec`、`cmd_status`/`cmd_ready`、`dispatch`、`_needs_activation`
- `payload/lib/wflib/tasks.py`：`cmd_task_approve`/`cmd_task_check`/`cmd_archive` 相关 helper、`archive_unpersisted`、`ensure_releasable`、`cmd_task_retrospect` 触发集合
- `payload/lib/wflib/check.py`：`run_check_*` 的 spec/debug 消费、状态行读取、锚点
- `payload/lib/wflib/review.py`：默认份数、报告状态读取、判定口径、reliance 归一
- `payload/lib/wflib/session.py`：legacy binding 读取、`update_runtime_if_owned`、`save_binding` 判定
- `payload/lib/wflib/gates.py`：`debug_pending`/`merged_failures`/`debug_repeat_triggers`/`required_step_specs`（只动 debug 部分；`required_step_specs` 保留）
- `payload/lib/wflib/scale.py`：按需事实；不删除
- `payload/lib/wflib/lock.py`：`verify_holder`（删除）
- `payload/lib/wflib/writer.py`：保留维护函数；只改注释/定位
- `payload/lib/wflib/spec.py`：`record_read`/回执写入（删除）
- `payload/lib/wflib/paths.py`：路径解析统一相关 helper（不改 `safe_write_target`）

**测试/校验**
- `scripts/tests/test_help_contract.py`
- `scripts/tests/wf_runtime/test_binding_pointer.py`、`test_spec_reads.py`、`test_debug_*`、`test_controlflow_convergence.py`、`test_archive_draft_preexisting.py` 等
- `scripts/tests/wf_runtime/full/{r67,r74,r75,r84,r90,p5_v1,r40r42,r43r45}_tests.py`、`repro/bind-run.py`、`units.json`
- 新增 `scripts/validate-wf-docs.py`、`scripts/tests/test_wf_docs_consistency.py`、并行进程 fixture

## 2. 关键设计

### 2.1 文档真相对齐

**原则**：`wf help` / `COMMAND_HELP` 是命令形状与默认值的唯一权威；流程文档不再复述默认值，只写判断与指针。

- `task-abandon`：`control-flow.md` 与设计稿 §1.3 改为“业务/记录提交在锁外；Git `index.lock` 冲突按 `WF_PERSISTENCE_FAILED` 幂等重入”。这与 `tasks.py` 的 `lock_mod.outside` 一致。
- `review-launch`：帮助/流程统一“默认 1 份；要两份写 `reviewers=2`”。`review-flow` 删除“缺省 2”。
- 报告到齐：以 `review-flow` 当前实现为准，设计稿 §6.5 改为“已导入报告即可判定；未到槽位只作 advisory”；`wf-review-action` 的“正式判否仍要完整审查”改为“按已导入报告判定；未到槽位不阻断”。
- spec 读取：`knowledge-flow`/`task-flow` 改为“命中规则必须策展；读取是 AI 指引；`unread` 是事实；只有截断/版本不符/已策展元数据不可解析阻断”。删除“必须先读全”的绝对句。
- 设计 §6.5 最小协议：改为当前 `review-context --minimal` 形态，并注明旧协议只读兼容。
- `states.json`：从 `pause`/`resume` 的 `fail_codes` 删除 `WF_IDENTITY_UNRESOLVED`（若运行时仍可能返回，保留但标注 legacy；默认删除引用）。`codes.json` 码值不改，只在说明里标退役面。
- `enable`：删除 `activation` 字段与 `start_source=doctor`；只保留 `doctor`/`trellis`/`platforms` facts 与 next。
- 设计/`session-flow`/`wf-start`：新增“Trellis 硬门禁是有意强阻断”一句；“实例子系统是实际需要”一句。

### 2.2 `bind` 删除

删除面：
- `cli.py::cmd_bind`、`COMMAND_HELP["bind"]`、`COMMAND_FLAGS["bind"]`、`COMMANDS["bind"]`、`dispatch` 分支
- `status`/`ready` 的 `last_object` 事实与 `last_object_hint()` 读取
- `session`/`writer` 中只为 bind 服务的提示写入（若有）
- 文档/skill/quick-reference 中所有 bind 指引
- 测试/repro 中所有 `bind` 调用

测试改写策略：
- 需要“最近对象”的测试：若只是验证提示，删除该步骤；若需要 hint 值，直接写 `.wf/.runtime/last-object.json`（只读事实）或改为 `task-new` 后显式传 `--task`。
- `repro/bind-run.py`：删除该 repro，并从 `units.json` 移除登记；若其中还覆盖 `run` 显式对象，迁到现有 `p5_v1`/`r7r15` 用例。
- `r84` 的“bind 不再写 session-bindings”断言：改为“CLI 无 bind 命令”或删除。

风险：bind 被大量测试用作 setup。必须按 `wf-delivery-discipline §17.6` 的顺序：先删代码 → 跑全量看真实失败面 → 逐条判定“退役/改写/保留”，不边删边猜。

### 2.3 `enable`/activation 清退

- 删除 `cli.py::_needs_activation` 与 `ACTIVATION_EXEMPT`；`dispatch` 不再调用。
- `cmd_enable` 删除 `activation` 构造与 `enabled` 事实；保留 doctor 检查、Trellis 迁移 facts、platforms。
- `status`/`ready` 不再读 `activation`；旧 `activation` 字段只作 legacy 读取（若有）。
- 文档：`session-flow`/`wf-start` 删除“enable 只读报告 activation”的旧句，改为“enable 仅 doctor”。

### 2.4 spec 读取侧车移除

**保留**：
- 策展清单（`task.curation`）与 `task-curate`。
- `spec --matched` 的命中计算与 `unparsed` 回显。
- Check 锚点中的 spec 哈希/版本；已策展条目元数据不可解析时 `WF_SPEC_INCOMPLETE`。
- `spec --files` 的截断提示（超出预算时只给索引/短提醒，并提示逐个 `--file` 读全）。

**删除**：
- `spec.record_read` 的侧车写入与对象键归属。
- `spec_loaded_fact` 对“读取记录/complete=false/版本不符”的证明逻辑。
- `task.spec-loaded` 的 `required` 语义中的“已读证明”；保留“策展 + 可读性 + 版本核对”。
- `.wf/.runtime/spec-reads/` 的读取/清理代码（如有）。

**新语义**：
- `spec --file` 只返回正文；不带 `--task` 也照常返回，不写回执。
- `spec --files` 返回正文/截断提示；截断时 `facts.truncated` 列出条目并给“逐个 --file 读全”的 next。
- `task.spec-loaded` 在 start/Check 仍核：命中规则是否已策展、已策展文件是否可解析、当前 spec 哈希是否与锚点一致。
- `unread` 事实保留（如果实现能从策展清单与当前会话的 `spec` 调用历史派生）；若无法稳定派生，删除该事实，避免“假证明”。推荐删除 `unread`，只保留 `curation` 与 `unparsed`。

**兼容**：旧任务的 `task.curation` 记录不变；旧 `spec-reads` 侧车文件成为可丢弃运行态，读取端忽略，不迁移、不阻断。

### 2.5 debug 倍数/裁定删除

**删除**：
- `gates.merged_failures`、`gates.debug_pending` 的倍数/ruling 解析、`gates.parse_debug_ruling`、`gates.debug_repeat_triggers`、`gates.debug_pending_tolerant`。
- `tasks.cmd_task_retrospect` 对 `debug-ruling-` 决定的消费。
- `task-flow` 的 `debug-ruling`/倍数说明；`thresholds.json` 的 debug 阈值键（若只服务该机制）。
- 相关测试/r35r37/r72 等对 debug 倍数的断言。

**保留**：
- `wf-diagnosing-bugs` skill 的“建反馈、最小化、假设、回归”指引。
- 一个简单事实（推荐）：`check_history` 中同一 `verification_id` 的失败次数 >= 项目阈值时，`task-check` facts 回显 `debug_repeat: {verification_id, failures}`；不阻断、不要求裁定、不进入归档门禁。如果实现成本高于收益，直接删除 `debug_repeat` 事实，完全交给 skill；二选一在实现时按测试成本决定，优先“简单事实”。

**触发集合**：
- `task.retrospective-done` 的触发只保留 `review_fail` / `rework`（返工）两类；调试复盘不再自动触发。
- 设计稿 §4.4 的“复盘”段同步：删“debug-ruling 使其成为必需”，保留“AI 判断是否同一问题，必要时 task-retrospect”。

### 2.6 机械化可用性

**路径解析**：
- 新增/统一 helper：`resolve_input_path` / `resolve_out_path` 只做两件事：
  - `.wf/` 前缀 → 项目根；
  - 其他相对路径 → cwd。
- `--out` 缺省：`.wf/.runtime/drafts/<task-id>/<command>.json`；入口回显绝对路径。
- `--review-notes`：入口默认任务目录并回显绝对路径；不再有“先任务目录再 cwd”的隐式例外。
- 兼容：现有以任务目录相对路径传 `--out` 的文档/测试需要改为 `.wf/` 或绝对路径；同批更新。

**状态行窗口**：
- `STATUS_HEAD_CHARS = 4096`；或 `read_agent_status` 读前 4096 字符。保留“状态行必须在报告头部”的语义。
- 测试：一份前置标题超过 400 字符的报告可导入；`status=in-progress` 仍按草稿处理。

**PRD 围栏**：
- `parse_plan_block` 改为匹配 `(`{3,})` 开头、同长度闭合；`PLAN_MARKER` 不变。
- 模板改用 4 个反引号；删除 `chr(96)*3` 说明。
- 兼容：3 反引号旧 PRD 仍解析；4 反引号内部可含三反引号。

**task id 别名**：
- `load_task`/`load_run` 在 id 查找失败时，尝试精确目录 basename；命中则返回记录并在 facts/next 回显“传入的是目录名，已解析为 id”。
- 不做前缀/模糊匹配；路径穿越/非项目内路径仍拒绝。

**gate 缺省**：
- `cmd_gate` 的 `--due` 缺省 `before_archive`；显式值不变；`GATE_DUE_VALUES` 仍校验。
- 帮助/quick-reference 更新。

**review-action 收敛句**：
- 在 skill 顶部与末尾加“fail 后同回合继续修复，不得在登记处置处结束”。
- 步骤 7：fix → rerun check → relaunch；只有 pass 或人裁才停。

### 2.7 构建期文档一致性校验

新增 `scripts/validate-wf-docs.py`：

- 读取 `payload/lib/wflib/cli.py` 的 `COMMAND_HELP`/`COMMAND_FLAGS`（通过 import 或 AST 解析；优先 import 以避免复制）。
- 核对：
  1. `review-launch` 帮助/流程默认 1；文档出现“默认两份/缺省 2”即失败。
  2. `task-abandon` 文档不得出现“提交在项目锁内”。
  3. spec 文档不得出现“命中规则必须先读全”且未标“指引/事实”的绝对句。
  4. 报告到齐文档不得出现“未到齐不得产出 verdict”。
  5. `states.json` 的 fail_codes 不引用 `WF_IDENTITY_UNRESOLVED`（除非行内标 legacy）。
  6. 每个流程文档的 `[required]` 步骤必须有 `enforcement:` 行；enforcement 路径能在 payload 中找到。
- 输出 `{ok, problems:[{file,line,expected,actual,reason}]}`；`--json`。
- 以 unittest 包装（`scripts/tests/test_wf_docs_consistency.py`）纳入 T0。
- 不在运行时调用；不新增依赖。

### 2.8 `out-of-scope` schema 放松

- `spec.py::apply_changes` 的 out-of-scope add 分支：只强制 `concept`/`reason`；`## 既往请求` 可省略。
- update 分支：仍要求追加行形状与只增不改；同 concept 多文件仍报重复。
- 文档 `wf-spec-update` 更新：首次创建最小两字段；既往请求段在重提时追加。
- 测试更新。

### 2.9 `scale` / `reliance`

- `scale.py` 保留；删除任何“历史最大值/首次任务须确认”的文案（若还有）；`judgments show`/finish 的 `[规模]` 行保留为按需事实。
- `wf-review-action` 文档改为“最小复核优先”：默认只写 verdict + blocking 核实 + 未覆盖轴；五轴/reliance 全量形态标为可选。代码不改（`validate_main_review` 已支持 minimal）。

## 3. 兼容性与迁移

- **旧任务记录**：`task.curation`/`check_history`/`reviews` 字段不删；读取端忽略已删除的 `spec-reads` 侧车与 debug `rulings`。
- **旧 PRD**：3 反引号机读块继续解析。
- **旧审查报告**：旧协议（状态行+五轴+材料身份）继续只读兼容；最小协议优先。
- **旧 `bind`/`session-bindings`**：旧文件只读为历史事实；不再写新提示。删除 `bind` 命令后，旧文件仍可被 `status` 忽略。
- **旧 `activation`**：只读兼容；`enable` 不再写/返回。
- **旧 `debug-ruling` 决定**：不再消费；保留在任务记录中，不迁移、不阻断。
- **版本**：不改 `README` 目标版本、不重建发行树；由人决定发版。

## 4. 取舍

- **保留 writer 维护函数**：`writer.save/maintenance_acquire/release` 被 `scripts/wf-dev-deploy.py` 消费；删除会破坏 dev/release 工具。它们不再属于会话写权，只属维护面。
- **保留 Trellis 硬门禁**：用户明确要求“迁移前阻断一切业务”；不因“当前有其他工作”放宽。
- **保留实例子系统**：用户明确实际需要；本轮只登记与限制宣传，不重写。
- **保留 `scale`**：它是人的挑战句辅助，不是硬门禁；删除收益低。
- **保留 K6/脱敏/executor**：安全与可复现性底线。
- **删除 spec 侧车与 debug 倍数**：它们的消费点已弱化；继续维护会让 AI 误以为存在硬证明。

## 5. 风险与回滚

| 风险 | 缓解 | 回滚 |
|---|---|---|
| 删除 `bind` 破坏大量测试 | 按 §17.6 顺序，先删后跑全量，逐条改写 | 恢复 `cmd_bind` 注册与测试；文档保留“已删除”说明 |
| spec 侧车移除削弱读取门禁 | 保留策展 + spec 哈希 + 元数据不可解析；加回归测试 | 恢复 `spec.record_read` 与 `task.spec-loaded` 读取证明 |
| debug 移除影响复盘触发 | 触发集合改为返工/审查 fail；`wf-diagnosing-bugs` 保留 | 恢复简单失败计数或整段 |
| 路径解析统一破坏旧脚本 | 保留 `.wf/` 前缀规则；更新所有文档/测试；`--out` 缺省落 drafts | 恢复旧双规则（不推荐） |
| 4 反引号围栏破坏旧解析 | 解析器接受 3+；旧 PRD 兼容测试 | 恢复 3 反引号专用解析 |
| 文档一致性校验误报 | 只校验已登记事实；允许 legacy 行内标注 | 从 T0 移除或降级为 WARN |

## 6. 交付顺序

1. 文档真相对齐（不碰行为）→ 跑文档校验。
2. 删除 `bind`/activation/死代码 → 跑 T0，按失败面改写测试。
3. 移除 spec 侧车 → 跑 spec/check 定向测试。
4. 删除 debug 倍数/裁定 → 跑 debug/retrospect 定向测试。
5. 机械化可用性（路径/窗口/围栏/id 别名/gate 默认）→ 跑定向测试。
6. `out-of-scope`/`reliance`/`scale` 文档与测试。
7. 新增文档一致性校验与并行进程 fixture。
8. T0/T1/T2 收口；更新 spec；提交（仅在用户同意后）。
