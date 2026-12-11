# Design — 收敛 wf 控制流：残留清理、路径语义与审查门禁

状态：规划稿（本文件只做技术设计，不执行实现）。基线：`1c918163 chore(wf): release 0.0.61`。

## 1. 边界与不变量

1. **不新增层级**：不新增 skill、命令、状态机或独立账本；所有改动落在既有入口、既有记录字段与既有校验器。
2. **不削减 charter T4**：复杂任务审查、必要验证、人签完成门禁、异常终态、恢复、知识回流保持；本设计只删除“单写者/绑定/谱系”这层及失去消费点的形式。
3. **显式对象不变**：写命令继续要求 `--task`/`--run`；不恢复默认指针、`bind`、`enable` 写前置、writer 业务门禁。
4. **原子写不变**：`.wf-lock` 仍只保护记录读改写与维护互斥；Git 提交仍在锁外。
5. **机制只核可算事实**：路径集合、摘要、锚点、状态迁移、提交可达性由机制核；语义取舍、修法、覆盖判断仍由 AI/人给。
6. **同一判定一处实现**：新增/修正的路径判定、最新轮判定、stop 处置、准备记录校验都只保留一个函数，其他入口转发。

## 2. 改动地图

| 面 | 文件/函数（现状） | 改动类型 |
|---|---|---|
| 路径语义 | `paths.match_path`、`paths.match_repo`、`tasks._covered_by_grants`、`tasks.covered_by_request`、`tasks.stop_work` 的 `covered`、`authorize.covers`、`review._git_capture`/`materialize_delivery` | 新增共享字面优先判定；Git pathspec 统一 literal |
| Check 内容域 | `check.content_paths`、`tasks.work_satisfied_fact`、`scope.external_changes` | 把 `committed_by_other_task` 路径并入内容域 |
| Trellis | `trellis._detect_base`、`trellis.detect`、`trellis._scan_platform_root` | 轻量检测覆盖宿主 hook 配置/已知 hook 文件 |
| 启动诊断 | `tasks.startup_check`、`cli.status` 的 `object_owners`/`binding_history` | 删除 writer generation/绑定缺项；只留对象/锁/维护事实 |
| `project_id` | `config.validate`、`tasks._finalize_project_config`/baseline 生成、`review._review_dir`、`thresholds.json`、`repair.rebuild_project_id_*`、设计/机制/实现稿 | 删除谱系语义、rebuild 入口与生成；暂存目录用根哈希 |
| 定义准备 | `runs.prepare`、`runs._resolve_preparation_authorization`、`runs._end_preparation`、`definition` help/skill | 删除准备人签与 `--end` WIP 处置；保留可选记录/静态校验 |
| `stop` | `tasks.stop_work`、`tasks._subject_paths`、`handoff.wip` schema | 允许多路径组 commit+keep；旧单选只读 |
| `changes-persisted` | `tasks.changes_persisted_fact`、`tasks.archive_precheck`、`gates.verify_step`、`task-flow.md`、`required_steps` 清单 | 从 required 步骤移到 archive 后置/`task.archived` |
| 复杂度 | `scope.governance_condition`、`tasks._complexity_proposal`、`plan.complexity_hints` | `prefix-unexcluded` → hint；不参与 plan version |
| 审查 CLI | `review.launch`、`review.resolve_implementation_cli`、`gates.review_binding`、`review-flow.md`、`wf-review-action`、`wf-repair-loop` | 可选 advisory；最新轮判定 |
| 拒绝项 | `spec.out_of_scope_problems`、`spec._history_lines`、巡检重复登记 | 只核 concept/文件名/追加不覆盖；行格式 warning |
| 最小报告 | `review.report_skeleton`（minimal）、`review.report_input_problems`（minimal 分支）、`wf-review` | 加 `read-scope`/`excluded-scope` 并校验 |
| 文档/协议 | 设计稿 §1.1/§3/§4.1/§4.4/§5.2/§5.4/§5.7/§6.5、机制稿 §8/§9/§11、实现稿命令表、`states.json`、`thresholds.json`、`repair.py`、`cli.py`、`wf-start` | 重写当前语义；历史入附录；加校验 |
| 死代码 | `tasks.ensure_releasable`、`runs.advance` 侧车写字段 | 删除/收敛；保留 dev-deploy 消费的 writer 辅助 |

## 3. 详细设计

### 3.1 路径语义：唯一 `match_declared`

**问题**：`paths.match_path("a/[id]/x", "a/[id]/x")` 返回 false；`[id]` 会命中 `i`/`d`。当前 commit 已用 `:(literal)`，但授权覆盖、stop、归档后回读、审查 diff/status 仍用未加 literal 的匹配/路径参数。

**设计**：

- 在 `paths.py` 新增：

```python
def match_declared(root, pattern: str, item: str, *, candidates=()) -> bool:
    """声明路径的字面优先匹配。

    - pattern 等于 item：真；
    - pattern 是真实路径（存在，或属于 candidates）：只按字面相等；
    - 否则按现有 glob 语义 match_repo/match_path。
    """
```

  `candidates` 由调用方传入当前 pending/交付集合，避免为“尚不存在的删除路径”误判；真实路径判定沿用 `normalize` + `lexists` + 边界规则。

- 在 `paths.py` 新增 `git_literal(path) -> str`，返回 `:(literal)<path>`；所有对实际路径的 Git pathspec 统一使用：
  - `review.materialize_delivery` 的 `git diff <base> -- <path>`、`git status --porcelain -- <path>`；
  - `tasks` 的 `git status --porcelain -- <path>`（stop/reverse/archive post-check 等）；
  - `runs`/`spec` 中按实际路径查状态的调用；
  - 已有 `tasks._spec` 保留并改为调用同一函数，避免两份 `:(literal)` 拼接。

- 替换调用点：
  - `tasks._covered_by_grants`：`item == grant` / 目录前缀 / `match_declared(root, grant, item, candidates=pending)`；
  - `tasks.covered_by_request`（归档后回读）：只用 `path == item` 或 `path.startswith(item + "/")`，不再用 glob（requested 是实际提交路径，不应再展开）；
  - `tasks.stop_work` 的 `covered`：`match_declared`；
  - `authorize.covers` / `authorize` 的路径覆盖：`match_declared`；
  - `review` 的 `diff.paths` 与 `read-scope` 比较中涉及实际路径的部分：字面优先；
  - `scope` 的交付/触碰面分类继续用 `match_repo`（它已有字面优先），不改成 `match_path`。

**不变量**：`match_declared` 不改变“审批 glob 覆盖实际交付”的语义；它只阻止“真实路径被当成 glob 扩及同形文件”。`spec.paths` 仍是 glob 语法，本任务不扩展其转义能力（另记候选）。

### 3.2 Check 内容域包含 `committed_by_other_task`

**现状**：`tasks.work_satisfied_fact` 在无本任务交付时，用 `scope.external_changes(...).controlled` 返回 `{mode: committed_by_other_task, paths, commits}`，只作 facts；`check.content_paths` 不含这些路径。

**设计**：

- 在 `scope.external_changes` 的 controlled 结果上保留 `paths`（已有），并在 `check.content_paths` 增加一个 `other_task_paths` 来源：只取 controlled 提交中、且匹配本任务 `approved_touch_paths` 的路径；不取其他路径。
- `content_paths` 的顺序：`delivery_set.paths` ∪ `rework_lineage_paths` ∪ `step_artifact_paths` ∪ `reuse.paths` ∪ `other_task_paths`。
- 这些路径只进内容指纹/锚点/审查材料，不进 `pending_delivery_paths`/提交面；归档提交不会因此捎带。
- `work_satisfied_fact` 的 facts 保留 `paths/commits`，并增加 `content_paths=true` 或等价说明，供 Check 与归档预览读取同一事实。
- 失败出口：如果 controlled 路径读取失败（Git/记录不可读），`content_paths` 按现状传播 `WF_RECORD_INVALID`/`WF_SCOPE_UNRESOLVED`，不静默漏掉。

**测试**：A 提交同文件、B 以 `committed_by_other_task` 过 work-satisfied；B 的 check 记录 `content_digest` 必须包含该文件；A 之后修改该文件 → B 的旧 Check `WF_CHECK_STALE`；B 的 `pending_delivery_paths` 不含该文件。

### 3.3 Trellis 轻量检测补宿主 hook 面

**现状**：`_detect_base` 只查 `.trellis/`、指令文件托管块、copilot 块；`detect(deep=None)` 只在 base artifacts 非空或 `.trellis/` 存在时才深扫。删掉 `.trellis/` 但保留 `.claude/settings.json` + hook 时，light 报 false。

**设计**：

- `_detect_base` 增加一个**有界只读**扫描：
  - 已知宿主配置：`.claude/settings.json`、`.codex/hooks.json`、`.codex/config.toml`、`.dsh/hooks.json`、`.dsh/settings.json`、`.github/copilot/hooks.json` 等（沿用 `ROOT_FILES`/平台表），检查内容是否含 Trellis hook 引用/已知 `trellis-*` 命令；
  - 已知 hook 目录下仅检查 `HOOK_BASENAMES` 文件内容是否含 Trellis 引用（不遍历整棵平台目录，不读大文件；沿用 `_mentions_trellis_text`）。
- 轻量扫描结果以 `artifacts` 的 `kind=host-config`/`platform` 条目进入 `present`，触发业务写 `WF_FLOW_CONFLICT`；`clues` 仍只作盘点，不阻断。
- `detect(deep=True)` 保持现有全平台/宿主配置深度盘点；轻量面只是其子集，不新增持久状态。
- 错误：单个配置不可读只进 `clues`/facts，不把整仓抬成阻断；但“读到了 Trellis 引用”必须阻断。
- 测试：无 `.trellis` + `.claude/settings.json` 引用 hook → light present=true；仅历史说明/无 hook → light false；`.trellis/` 删除后 `status --deep` 仍能列出遗留。

### 3.4 启动诊断去 writer/绑定

**现状**：`startup_check` 的 `record` 要求 `generation` 整数；`binding` 对无对象报 `no persistent binding`；`status` 投影 `object_owners`/`binding_history`。

**设计**：

- `STARTUP_STEPS` 改为：`object`（显式对象/活动任务）、`records`（任务/实例记录可读性）、`candidates`、`graph`、`lock`（锁标记/维护标记）、`assets`、`workspace`、`instances`。
- `object` 步：
  - 有 `--task`/`--run`：报 `ok` 与对象 id；
  - 无对象：报 `skipped: no object selected; status lists active tasks`，不再报 `unknown`。
- `records` 步：只核记录 JSON/schema/必要字段；`writer.json` 只核 `schema_version`/`maintenance_results` 形状（沿用 `writer.require_supported`），不再要求 `generation`。
- `lock` 步：只核 `.wf-lock` 标记（若存在）与 `.wf/.runtime/maintenance.json` 状态；不再因 writer `state` 为 held/recovering 报 `marker`。
- `status` 删除 `object_owners`、`binding_history`、`binding_taken_over` 及 `facts.writer.state/generation`；保留 `writer_record`（维护回执事实）与锁/维护事实。
- `task-new` 的 `facts.binding` 改为 `facts.object`（`{kind: task, id, authoritative: false, synthetic: true}` 或直接去掉）；保留兼容字段一个发行周期可由实现决定，但不得作为判定。

**测试**：新格式 `writer.json`（无 generation）→ `status` 无 blocked；无对象 → 只列 active_tasks；有 task/run → object ok；维护标记存在 → lock 步报维护事实，不报 writer 损坏。

### 3.5 `project_id` 删除

**现状**：`review._review_dir` 用 `project_id` 作暂存目录；`config.validate` 校验 UUID4；`baseline-apply` 生成/协调；`repair --rebuild-project-id`；`thresholds.json` consumer 过期；设计稿 §3 仍写谱系。

**设计**：

- 新增 `paths.project_key(root) -> str`：`sha256(realpath(root).encode())[:16]`（或 `records.sha256_hex` 截断）；`review._review_dir` 用它替代 `project_id`；目录形状保持 `<tmp>/wf-review/<project_key>/<task-id>`。
- `config.py`：从 `DEFAULTS`/`validate`/`project_id` 校验中删除；旧配置键按未知键保留（`schema` 允许未知键），不报错。
- `tasks` 的 `project_config_project_id`/`_finalize_project_config`/`baseline-apply` 生成分支删除；`project_id` 不再写入提案骨架。
- `thresholds.json` 删除 `project_id` 键。
- `repair.py` 删除 `--rebuild-project-id` 的参数、预览/应用函数与帮助；旧记录无影响。
- 设计稿 §3、机制稿 §8.1/§5.4、实现稿相关段落：删除谱系/重建/确认匹配句；`review-flow`/`maintenance-flow` 若提及也同步。
- 兼容：旧项目配置保留 `project_id`，不消费；不要求迁移；`review` 暂存目录在升级后换 key 只影响未导入的暂存报告，已导入报告在任务目录内不受影响；升级预览应说明“旧暂存目录可能残留，按需清理”，不自动删。

**测试**：新项目配置无 `project_id`；旧配置含该键仍可运行；`review-context` 两次调用同一根得到同一 project_key；`repair --help` 无 rebuild；`thresholds` 无该键；`baseline-apply` 不再补键。

### 3.6 `definition prepare` 去人签

**现状**：`prepare` 需要 `_prepare_authorization`（`--authorization` 或已有同范围授权），`--end` 要求范围内未提交路径已提交/移走或 retain 处置；准备记录按 `definition:<id>` 维护。

**设计**：

- `prepare` 不再调用 `_prepare_authorization`；删除 `--authorization`/`--authorization-draft` 旗标与帮助/注册表条目。调用只需 `--id`，可带 `--out` 写草稿/记录骨架。
- 准备记录保留为**非门禁**：`{definition_refs, validation, progress, ended_at}`；删除 `authorization`/`scope_paths`/`wip` 字段的写入与消费（旧记录只读）。
- `--end` 只写 `ended_at` 与校验结果；不再检查工作区未提交路径，不做 retain/commit/移走处置。定义文件是否提交由人按普通 Git 决定；`run create` 继续接受工作树内容（人确认 digest）。
- `run create` 不再要求准备记录存在/未结束；它仍要求人确认确切版本/输入/适用性，并做静态校验。
- 删除 `prepare_scope_digest` 若无其他消费者；保留 `load_definition`/`validate_definition`。
- 旧准备记录（含 `authorization`/`wip`）只读，不迁移、不阻断。

**测试**：`definition prepare --id` 无授权成功；`--end` 有未提交定义成功且不写 WIP；`run create` 无准备记录成功；旧记录可读；`--authorization` 被拒绝（未知参数）或明确提示已移除。

### 3.7 `stop` 混合处置

**现状**：`stop_work` 取 `decisions[0].choice`，`paths=_subject_paths(decisions[0])`；`keep` 的 `unlisted` 要求所有 pending 被 subject 覆盖；commit/keep 不能同批。

**设计**：

- 输入形态沿用决定数组：
  - 第一条为收工选择 `choice`（`commit|keep|reverse|transfer`），但允许第二条/第三条为同批路径组：
    - `choice=commit` 条目：`subject` 为提交路径子集，后续 `commit_grant` 必须覆盖；
    - `choice=keep` 条目：`subject` 为保留路径子集，必须在本任务 e/a 桶内；
  - 也可保持现有“第一条=keep，后续 grant”形态。
- 机械校验：
  - 所有条目 subject 的并集 = 本次待处置 pending（`classified.buckets.e ∩ dirty`，加上已确认 expand）；不得遗漏；不得重叠（同一路径不能既 commit 又 keep）；
  - commit 子集必须有独立 `commit_grant` 覆盖；keep 子集必须归属本任务且落在批准触碰面内；
  - `handoff.wip` 写 `{decision: keep, paths: keep 子集, ...}`；commit 子集不写入 wip；
  - 提交仍在锁外执行；提交后回读精确路径；失败保持 `WF_PERSISTENCE_FAILED`，不写成功记录。
- 旧记录：`handoff.wip` 只有一个 decision/paths，继续按现状读；不升级 schema；`replace_previous` 守卫保留。
- 边界：`stop` 仍不接受实例内任务（用 `run pause`）；commit 组仍走现有提交授权/K6；keep 组不得含外来/无归属路径。

**测试**：3 个 pending，commit 1 + keep 2 → commit 1、wip 2、check 后续不把 keep 当已提交；重叠 → 拒；遗漏 → 拒；keep 越面 → 拒；commit 无 grant → `WF_COMMIT_NOT_AUTHORIZED`；旧单选记录可读。

### 3.8 `changes-persisted` 后置化

**现状**：`changes_persisted_fact` 在授权覆盖全部 pending 时返回 `WF_ACTION_INCOMPLETE` + `fulfilled_by=archive_commit`；`archive_precheck` 先排除该步骤；`required_steps` 清单含 `task.changes-persisted`。

**设计**：

- 从 `required_steps` 的 task 声明中删除 `task.changes-persisted`（清单、`task-flow.md`、机制稿 §11.2 映射同步）。
- 保留 `changes_persisted_fact` 作为 `archive` 动作内部的后置核验（不再作为 gate 步骤）：
  - `archive` 预检仍算 `pending_delivery_paths`/授权覆盖/未处理 WIP；
  - 业务提交后按实际提交路径回读，失败 `WF_PERSISTENCE_FAILED`；
  - 归档记录组提交后 `task.archived` 派生事实包含提交 SHA/记录路径；
  - `final_gate` 第 7 项改读 archive 结果/`task.archived` 事实，不读 required 回执。
- `archive_precheck` 删除“排除 changes-persisted”的注释/逻辑；`gate --due before_archive` 不再出现该步骤。
- 旧任务记录里的 `execution.required_steps` 中 `task.changes-persisted` 行只读兼容；新任务不再写。
- `changes_persisted_fact` 的 `fulfilled_by` 字段删除（无消费者）；若保留，只作旧记录读取。

**测试**：新任务 `required_steps` 不含该 id；有授权 pending → `archive` 提交成功并回读；无授权 → `WF_COMMIT_NOT_AUTHORIZED`；提交失败 → `WF_PERSISTENCE_FAILED`；旧记录含该回执不阻断。

### 3.9 `prefix-unexcluded` → hint

**现状**：`scope.governance_condition` 在无 witness 且不能证 disjoint 时返回 `true`（`prefix-unexcluded`）；`tasks._complexity_proposal` 把 true 当 complex。

**设计**：

- `governance_condition` 返回三档：
  - `witnessed`：true（复杂）；
  - `disjoint`：false；
  - `prefix-unexcluded` / `governance-unavailable`：`hint`（新增取值）并给 fact；
- `_complexity_proposal`：只把 `witnessed` 或条件②/③实际的契约/验收结构变化作为复杂；`prefix-unexcluded` 写入 `plan.complexity_hints`（不参与 `plan.version` 哈希）。`governance-unavailable` 仍按 `unknown` 提出复杂或要求修基线（保留保守；如果用户希望也降 hint，需另判）。
- Check 期 `governance` 声明核对不变：实际落入治理面的路径仍要求可证包含，否则 `WF_SCOPE_UNRESOLVED`。
- `plan.complexity_hints` 已存在，复用；不新增字段。
- 测试：`src/**` vs `src/api/**` 无 witness → light + hint；有实际 `src/api/x` 被触碰 → complex；Check 实际交付 `src/api/x` 未声明 → `WF_SCOPE_UNRESOLVED`。

### 3.10 `implementation_cli` 可选 + 最新轮

**现状**：`review.launch` 无 impl 报 `WF_REVIEW_INVALID`；`gates.review_binding` 比较结论轮与最新 launch 的 CLI；`wf-review-action`/`wf-repair-loop` 教“换 CLI 先 launch”。

**设计**：

- `review.launch`：`--implementation-cli` 可选；`resolve_implementation_cli` 仍可复用上一轮值；无值不报错；launch 记录 `implementation_cli: null`/`source: none`。`review_independence_advisory` 在无 impl 时跳过 overlap。
- `gates.review_binding`：
  - 删除 `implementation_cli_changed` 分支；
  - 新增 `conclusion_round == reviews.last_round`（且最新轮已判定；若最新轮未判定则没有结论，`review-passed` 不成立）；
  - 保留报告摘要三重核对/锚点核对。
- `review-decide` 已经只对最新轮产生结论；`review_binding` 的 latest 核验是防“新 launch 后拿旧 pass 归档”。
- 文档：设计稿 §6.5 删除“实施 CLI 机制用途只剩换实施者后旧结论失效”；`review-flow`/`wf-review-action`/`wf-repair-loop` §6 删除“换 CLI 要 launch/旧 pass 失效”的指引；`wf-review` 的独立性建议保留“建议不同 agent/CLI”。
- 测试：无 impl launch → WF_OK；有 impl 只进 advisory；round 1 pass 后 launch round 2 未判定 → `task.review-passed` 拒绝（理由是最新轮未判定，不是 CLI 不同）；round 2 pass → 通过；impl 名称变化不影响同内容结论。

### 3.11 `out-of-scope` 去格式执法

**现状**：`out_of_scope_problems` 强制 `## 既往请求`、`- date ｜ summary ｜ ref`、concept/reason；`update` 要求旧正文逐行不变。

**设计**：

- 保留：
  - `concept` 非空、文件名与 concept 一致；
  - `add` 目标不存在；`update` 目标存在；
  - `update` 新内容以旧内容为前缀（只增不改），否则拒绝；
  - 同一 concept 多文件由巡检报重复。
- 降为 warning/指引：
  - `## 既往请求` 段缺失；
  - 追加行不是 `- <日期> ｜ <摘要> ｜ <引用>` 形状；
  - `reason`/`reconsider_when` 只作为指引，不在入口硬拒（`concept` 仍硬性）。
- `out_of_scope_problems` 返回 `{problems, warnings}` 或保持 problems 但 `severity` 区分；`spec.apply_changes` 只把 `problems` 阻断，warnings 进 facts。
- 测试：自由文本 update 通过；concept 重复/文件名不一致/覆盖旧正文仍拒；warning 可见但不阻断。

### 3.12 最小审查报告 `read-scope`/`excluded-scope`

**现状**：minimal skeleton 只有 `task-id/round/check-anchor/axes/verdict/findings`；minimal 分支只核五字段；`wf-review` 第 2 步要求写 `read-scope`，但第 3 步的字段清单不含它。

**设计**：

- `report_skeleton(minimal=True)` 增加：
  - `read-scope: ["materials"]`；
  - `excluded-scope`: 本轮 `mandatory_exclusions` 的数组（与旧骨架同源）。
- `report_input_problems` minimal 分支：
  - 必填 `read-scope`/`excluded-scope`（数组）；
  - `read-scope` 每项仓库相对（或 `materials`）；不得与 `excluded-scope` 或本轮 `exclusions` 交叠；`excluded-scope` 必须覆盖必排敏感面（沿用旧校验的 `mandatory_exclusions` 集合）；
  - 路径归一后比较；绝对路径/`..`/项目外按输入不成立。
- `review-import`/`review-decide` 共用该函数，不另写。
- 兼容：旧最小报告缺这两个字段 → 拒绝并给“用当前 `review-context` 重新生成骨架/重写报告”的出口；已导入旧报告在任务记录中只读，不重新判定。`--restore` 的历史报告路径按记录身份，不套新字段。
- `wf-review` skill 第 3 步字段清单补这两个字段；第 2 步的指引保留。
- 测试：默认骨架含两字段；缺字段拒；`read-scope` 与 exclusions 交叠拒；`["materials"]` 通过；绝对路径拒。

### 3.13 文档/协议/机检

- **设计稿**：
  - §1.1：默认规则补 Trellis 全项目阻断、复杂审查不可用两个就地例外；“五副本例外”改为只保留并行写一句，`states.json` 不再承载；“复审义务”补机械检查落点。
  - §3：删除 `project_id` 谱系；Trellis 段保留硬阻断。
  - §4.1：删除“核对绑定”“绑定对象结束后不在本会话选另一个”；改为对象结束后直接 `task-new`/显式 `--task` 继续。
  - §4.4：删除 writer 业务门禁/绑定释放/“绑定只保存会话归属”；保留 `.wf-lock` 维护互斥。
  - §5.2：删除“绑定只保存会话归属、写权只保存所有权类事实”；改为“任务记录唯一事实源；旧绑定只读”。
  - §5.4：启动校验删除 writer/旧绑定核对；改为记录/对象/锁/维护事实。
  - §5.7：删除准备范围人签与 `--end` WIP 处置；保留创建人签。
  - §6.5：删除 `implementation_cli` 机制用途；最小报告读取边界补 `read-scope`。
- **机制稿**：
  - §8.1 删除 `project_id` 行；§8.3 删除 spec 读取侧车段；§8.2 删除 `confirm-executor`/确认记录残留（若保留命令，改为 status facts）。
  - §9.1/§9.2 删除 implementation CLI 硬门禁与 recheck_by“单 reviewer 退回人”的旧句，改为与 2026-12-08 人裁一致。
  - §11.2 删除 `task.changes-persisted` 行/`spec-loaded` P 的侧车字段；§11.3 同步。
  - §0.1 输入摘要更新；历史状态机留在 §13。
- **实现稿**：命令表删除 `bind`/`writer`/`writer-handover`/确认记录；保留历史附录；当前命令面以 `COMMAND_HELP` 为准。
- **协议表**：`thresholds.json` 删除 `project_id`；`states.json` 的 `session` next 改“优先 task-new”；`repair.py` 删除 rebuild 帮助；`cli.py` 删除 activation 陈旧注释。
- **skill**：`wf-start` 死指针修正；`wf-review-action` 最小复核措辞；`wf-repair-loop` §6；`wf-continue` 的绑定/写权残留句（若有）。
- **机检**：
  - `scripts/validate-wf-docs.py`：
    - skill 内出现 `payload/`、`docs/workflows/`、`scripts/` 的操作指针 → problem（“来源与差异”表可白名单）；
    - `thresholds.json` consumer 含 `解释器确认`/`确认记录`/`generation` → problem；
    - `states.json` 出现 `bind`/`activation`/`last-object`/`spec-reads` → problem（已有部分）。
  - `scripts/validate-wf-design.py`：已有七项/覆盖率；补“当前语义节不得出现退役命令名（历史节除外）”不做语义判断，只做显式标记扫描；若成本高，先用 `validate-wf-docs.py` 覆盖发行面，设计稿用手工回扫 + `check-doc-refs.py`。
  - 索引：按 `wf-design-revision-gate` 做词面候选/语义消费点双向回扫，更新 `wf-framework-design.index.md`。

### 3.14 死代码与侧车

- `tasks.ensure_releasable`：仅 `scripts/tests/wf_runtime/full/r35r37_tests.py` 引用；函数内错误文案仍提 writer 恢复权威。删除函数与测试调用，改用当前 `write_scope`/`task-resume` 事实断言。
- `runs.advance` 写 `binding_digest/instance_id/object/current_task/cursor` 到会话侧车：除 `pending_action`/`stop_request` 外无读取方；删除该段写入，保留 `pending_action`/`stop_request`。`session.py` 注释同步。
- `writer.maintenance_acquire/release/bump/holder_ref`：**保留**，`scripts/wf-dev-deploy.py` 消费；不要按 `wflib` 单目录 grep 判死。
- `lock.verify_holder`/`config.project_python_key`：已在此前收敛中删除；本任务只做回扫确认，不重复删。

## 4. 兼容与迁移

| 变更 | 旧数据/旧调用 | 处理 |
|---|---|---|
| `project_id` 删除 | 旧配置含键；旧 `repair --rebuild-project-id` | 键按未知保留；命令删除；不迁移；升级预览说明旧暂存目录残留 |
| `definition prepare` 去人签 | 旧准备记录含 `authorization`/`wip`；旧脚本传 `--authorization` | 旧记录只读；新调用传该旗标报 `WF_USAGE_INVALID`（明确已移除） |
| `stop` 混合 | 旧单选 `handoff.wip` | 旧记录按单 decision 读；新记录可含 keep 子集；不升 schema |
| `changes-persisted` 后置 | 旧任务 `required_steps` 含该 id | 旧回执只读；新任务不写；旧归档仍可读 |
| `implementation_cli` 可选 | 旧 launch 记录有值 | 有值继续记录/ advisory；无值不阻断；旧结论按最新轮判 |
| `prefix-unexcluded` hint | 旧 `plan.complexity_reasons` 含 true/prefix | 旧任务记录按原值读；新提议为 hint；plan version 哈希不含 hint（已如此） |
| 最小报告 `read-scope` | 旧最小报告无字段 | 新报告要求；旧已导入报告只读；在途报告需重出 |
| `out-of-scope` 格式 | 旧文件有/无 `## 既往请求` | 新校验只 warning；旧文件可读；不强制改写 |

## 5. 失败出口

- 路径判定冲突：`WF_PATH_INVALID`（非法/越界）或 `WF_SCOPE_UNRESOLVED`（语义存疑）；不静默按 glob 放行。
- Check 内容域读不到 controlled 路径：`WF_RECORD_INVALID`/`WF_SCOPE_UNRESOLVED`，不产生 pass。
- Trellis 轻量读不到宿主配置：只进 facts/clues，不阻断；读到 Trellis 引用：`WF_FLOW_CONFLICT`。
- `project_id` 缺失/旧值：不阻断（无消费者）；`repair` 不再提供 rebuild。
- `definition prepare` 旧授权记录：只读；新调用缺授权不报错；静态校验失败仍 `WF_DEFINITION_INVALID`。
- `stop` 混合：重叠/遗漏/未授权/越面按现有 `WF_WORKSPACE_UNRESOLVED`/`WF_COMMIT_NOT_AUTHORIZED`/`WF_SCOPE_UNRESOLVED`。
- `changes-persisted`：提交失败 `WF_PERSISTENCE_FAILED`；未授权 `WF_COMMIT_NOT_AUTHORIZED`；旧回执缺失不影响新任务。
- `prefix-unexcluded`：只作 hint；实际治理面未声明仍 `WF_SCOPE_UNRESOLVED`。
- `implementation_cli`：缺值不报错；最新轮未判定时 `task.review-passed` 报 `WF_REVIEW_INVALID`（reason=latest round undecided），不把 CLI 当理由。
- 最小报告：缺字段/读取面交叠按 `WF_REVIEW_INVALID`，不产生 verdict。
- `out-of-scope`：concept/文件名/覆盖旧正文仍 `WF_SEMANTIC_DECISION`/`WF_PATH_INVALID`；格式只 warning。

## 6. 测试策略

- 单元/回归：
  - 字面路径：`[id]`、`*`、`?` 文件名；授权/stop/归档回读/审查 diff/status 各一组正反例。
  - Check 内容域：`committed_by_other_task` 进入 content_digest；对方修改 → `WF_CHECK_STALE`；不进入提交面。
  - Trellis：无 `.trellis` + hook 配置 → conflict；仅历史说明 → 不阻断；deep 仍能盘点。
  - 启动：新 writer 无 generation → 无 blocked；无对象 → active_tasks；有 task/run → object ok。
  - `project_id`：新配置无键；旧键保留；review 目录稳定；repair 无 rebuild。
  - `definition prepare`：无授权成功；`--end` 有未提交成功；`run create` 无准备记录成功；旧记录可读。
  - `stop`：commit+keep 混合、重叠、遗漏、未授权、越面。
  - `changes-persisted`：required 清单、archive 后置、无授权/提交失败。
  - `prefix-unexcluded`：light+hint、witnessed complex、Check 声明拒绝。
  - `implementation_cli`：无值 launch、最新轮未判定拒绝、CLI 名称变化不影响同内容。
  - `out-of-scope`：自由文本、concept 重复、文件名不符、覆盖旧正文。
  - 最小报告：两字段必填、交叠拒绝、默认 materials、绝对路径拒绝。
- 文档闸门：`validate-wf-design.py`、`validate-wf-docs.py`、`validate-skills.sh`、`check-doc-refs.py`。
- 定向 runner：按改动模块选 `WF_SUITES`/`WF_TAGS`；最后 T2 `--full --repro green`（若时间允许）。
- 双模 repro：所有新增判定至少一条 green + 一条注入 red（按 `wf-delivery-discipline` §3）；不能注入的就用行为断言。

## 7. 发布/回滚

- 本任务不 bump wf 版本、不重建 `wf-release`、不改 README 目标版本；发版由人按 `release-wf.py` 单独发起。
- 改动按批次可回滚：路径/内容域/Review/文档分别成批；每批前后 `git diff` 可审。
- 若发现某批引入回归，回滚该批文件与测试，不回滚其他批；保持任务记录与证据。

## 8. 待用户确认的边界

1. `project_id` 旧配置键是否保留为“只读未知键”（本设计推荐），还是要求一次性删除并迁移。
2. `definition prepare` 是否保留命令壳（仅校验/记录）还是彻底删除该子命令（本设计推荐保留壳，删人签/`--end` 处置）。
3. 最小报告 `read-scope` 对在途旧报告是否一律拒绝（本设计推荐新报告必填；已导入旧报告只读）。
4. `changes-persisted` 从 required 清单删除后，`task-flow` 和机制稿的步骤序号/场景行如何重排（实现时按现有编号稳定，不重编号）。
