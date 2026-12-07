# 技术设计：wf 减法与契约收敛

## 1. 目标架构

### 1.1 对象选择：显式 `--task`，无强制身份

**现状**：`ctx.key()` 从请求信封/宿主映射/OS 锚点解析 session key；`enable` 写 activation 与附件；`session-bindings/<key>.json` 保存默认对象；`anchors.json` 路由多聊天；`inflight_reuse` 决定写命令能否省略 `--task`。

**目标**：

- 写命令（`task-approve`、`task-start`、`task-check`、`archive`、`stop`、`task-rework`、`task-replan`、`task-resume`、`task-pause`、`task-abandon`、`spec-update`、`task-knowledge`、`task-curate`、`authorize`、`judgments`、`review-*` 等）**要求显式 `--task <id>`**；没有默认指针。
- 读命令（`status`、`ready`、`inspect`、`gate`、`review-status`、`spec`）可带 `--task`；不带时列出活动任务/全局事实，不猜对象。
- `task-new` 返回新任务 id；后续命令由 AI 在对话中携带该 id。`status` 输出每个任务的 phase/status/阻塞，足够选择。
- `enable` 保留为**兼容别名/只读 doctor**：检查安装、Trellis、Git、平台；不再写 activation，不再是写前置。`bind` 保留为兼容别名，只打印/更新一个非权威“最近对象”提示，不参与任何判定；旧 `session-bindings` 只读为历史事实。
- 删除 `session.py` 的身份解析、`identity_store.py` 的 anchors/attachments/host-map、`enable --new-session`、`inflight_reuse` 写矩阵。
- `ctx.key()` 不再作为判定输入。仍需要“操作身份/幂等”的地方改为：
  - 任务级动作：使用任务记录里的 action id（已有 `_start_task_action`/`_finish_task_action`）；
  - 审查槽位：使用 `(task, round, agent)` 三元组（agent 取自报告文件名/用户声明）；
  - 临时侧车：不再有 session 侧车；需要缓存的只读事实放 `.wf/.runtime/` 下按对象命名，丢了可重建。
- `.wf-lock` 保留：只保护记录文件原子写；不再有 writer 业务状态机。

**为什么这是等效替换**：能力目标是“单对象推进 + 跨会话接续 + 并行不串对象”。显式 `--task` + 任务记录 + `status` 列表同时满足三者；丢失的只是“省略 --task”的便利，而该便利正是多聊天共享/覆盖/`inflight_reuse` 失败类的来源。

### 1.2 审查：三条机械核心 + 最小报告

**保留的机械判定**：

1. 复杂任务至少一个与实施 CLI 不同的 reviewer（两个 reviewer 仍支持；是否默认两个由既有设计/charter 决定，不在本任务降低）。
2. 报告必须携带 `task_id`、`round`、`check_id`、`check_anchor`；导入/判定时与当前 Check 核对；不一致即失效。
3. 每条 `severity=blocking` 的 finding 必须有处置：`closed`（带证据引用）、`disputed`（带理由）、`unable`（交人）；未关闭不得 pass。

**最小报告形态**：

```markdown
<!-- wf-review:v1 task=<id> round=<n> check=<check_id> anchor=<check_anchor> agent=<name> verdict=pass|fail -->
## Findings
- id: F1
  severity: blocking|suggestion
  statement: ...
  evidence: <path:line / command / reasoning>
```

正文可自由写五轴（范围/验收/契约/回归/可测性），机制不要求逐轴枚举；`findings` 用 JSON/YAML 块或上述列表均可，解析器容忍额外文本。`agent` 仍由报告文件名 `review-<agent>.md` 承载；正文可省略。

**主会话复核**：`review-decide` 接受一个简短的 `--main-review` 文件/内联文本，只需：

- 采信了哪些报告（可全采信/部分采信/不采信）；
- 每条 blocking 的处置与证据；
- 最终 verdict 与未覆盖轴（一句话）。

不再要求 `primary/partial/none`、`reliance`、覆盖并集、`coverage_conflicts`、`deferred_suggestions`、`--register-only`。

**材料**：`review-launch` 生成材料并记录 `submitted_scope`（路径集合）与当前 `check_anchor`；报告锚定该锚点。最小报告**不声明也不要求** `materials` 字段；入口在导入时登记本轮材料摘要作为完整性基线，判定核它是否变化（变了即 `materials_stale`，防材料在导入后被改）——材料从同一 Check 重出即同一内容，不会因重出失效。`round_materials_basis`/状态枚举只服务旧报告读取与诊断，不作为新报告协议。reviewer 的读取范围仍是 `readable_scope`/`exclusions` 的过程约束，但不再用严格 schema 解析；报告声明与本轮排除面矛盾时由主会话判输入不成立。

**人签收敛**：

- 外发：`review-launch --export-ok --quote <人的原话> --source human:<来源>` 一次记录；同一任务/材料类集合持续有效。
- 单 reviewer：`review-decide --single-reviewer-acceptance --quote ... --source human:...` 一次记录；与 finish 决定的残余风险接受合并；不再单独文件。
- 覆盖缺口：主会话在 `main-review` 写“未覆盖轴 + 原因”，人若接受，在 finish 决定里写一句；不再单独 `gap-acceptance` 文件。

### 1.3 纪律门 → 事实/指引

| 现状 | 目标 | 机械/指引 |
|---|---|---|
| `WF_SPEC_INCOMPLETE` 因“本会话未读全”阻断 Check | 保留 `curation_matched`、spec frontmatter 校验、spec 版本/哈希进 Check 锚点；删除“读取侧车完整性”阻断 | 命中匹配=机制；读没读=指引 |
| 所有任务必须交双轴 notes 文件 | 复杂/行为变更仍要求；轻量任务可由 `--self-review` 内联一句，或默认 not_required | 结论存在=机制；自审质量=指引 |
| 已批准面内规则文件仍要 `authorize record choice=repo_rules` | 已批准 `touch_paths` 内不再要额外授权；Check/提交记录内容摘要；越面规则文件走 `expand` | 路径面=机制；环境级确认=合并进规划/提交人签 |
| `authorize` 按动作分文件 + `record_log` + `original_digest` + 脱敏白名单 | 任务记录内 `authorizations[]`：`{action, paths, content_digest, quote, at, by}`；`export` 另记 `materials`/`scope_digest` | 记录=机制；多文件证据链=删除 |
| `verify resolve` 后再 replan/approve | `verify resolve` 条目并入同一 `task-replan`/`task-approve` 决定；一次人签 | 收窄=人判；两次签=删除 |
| `--include-preexisting` 作为 replan 后通用要求 | 只在归档预览列出 `preexisting_suggested_entry` 且人决定接手时使用 | 指引修正 |
| `status --short` + `--json` 都跑 | 先 `--short`；需要细节再 `--json` | 指引修正 |

### 1.4 机械洞

- **目录 `input_refs`**：`verification_input_paths` 只接受 `os.path.isfile` 的路径；目录/不存在/不可读在 `task-start` 即报 `WF_VERIFICATION_UNREADY` 或 `WF_PATH_INVALID`，出口“列出实际文件”。
- **草稿落点**：`_draft_output_path` 对 `.wf/.runtime/<name>.json`（没有任务子目录）自动改写为 `.wf/.runtime/<task-id>/<name>.json`；文档示例同步。
- **legacy handover**：`status` 的 `next` 不再把 `handover_next` 放在阶段表之前；只进 `facts.legacy_handover`。
- **`identity_path`**：从 `thresholds.json`、`config.py`、`DEFAULTS`、校验中删除；旧配置含该键时忽略，不报 `WF_RECORD_INVALID`。
- **Trellis**：`_enable_guards` 中 `state["blocks"]` 在 `trellis_disabled_confirmed=true` 且 `trellis_loaded=false` 时降为 warning + 事实，不再 `WF_SEMANTIC_DECISION`；真正加载了 Trellis 指令仍阻断。
- **超时**：验证项可声明 `timeout_seconds`（正整数）；缺省用项目配置；`0` 仍为显式无上界；非法值报 `WF_RECORD_INVALID`。

### 1.5 文档重写

- 设计稿：删除 :12 的全局退役提示；重写 §1.1 固定流转清单（移除“会话绑定与实例内步骤定位”）、§1.3（身份/绑定→显式对象）、§4.4（删业务写权，保留维护标记/锁）、§5.2/§5.3/§5.4（写者/启动只留当前语义）、§6.5（三条核心 + 最小报告）。
- 机制稿/实现稿：同步命令、字段、原因码、失败出口；删除 `materials_identity`、`session`/`anchors`、`authorize` 多文件协议的**当前协议**描述；保留旧记录读取与材料完整性检查的说明。
- 索引：按 `wf-design-revision-gate` 做词面候选与语义消费点双列回扫；删除条目时同步删除消费点，不保留墓碑。
- Skill/help/quick-reference：`wf-start` 去掉 enable/身份段；`wf-continue` 去掉并行/绑定矩阵与双跑；`wf-finish` 去掉 materials/deferred/authorize 文件；`wf-review`/`wf-review-action` 用最小报告模板；`wf help` 的旗标/inputs 同步。
- 不新增 skill/层级；所有判断写在既有判据位。

## 2. 数据流与记录

### 2.1 任务选择

```
AI/人: wf task-new --title ... -> facts.task.id
AI: wf task-approve --task <id> ...
AI: wf task-start --task <id> ...
...
```

没有 `activation`/`binding` 前置；`status --task <id>` 读任务记录。`status` 无 `--task` 时列活动任务（id/title/phase/status/paused/suspended/blocking）。可选 `bind --task <id>` 只写 `.wf/.runtime/last-object`（非权威，读命令可用它做提示，写命令仍要求显式 `--task`）。

### 2.2 审查

```
review-launch --task <id> --round <n> --implementation-cli <cli> --export-ok --quote ...
  -> 材料目录 + submitted_scope + check_anchor + 报告骨架
reviewer: 写 review-<agent>.md（最小头 + findings）
review-import --task <id> --round <n>
review-decide --task <id> --round <n> --main-review <file> [--single-reviewer-acceptance ...]
  -> verdict + findings 处置 + review 记录
```

`review-status` 只读当前轮/槽位/报告/判定；不再有 materials 身份状态机。

### 2.3 授权

```
task record: authorizations: [
  {action: "delete|export|expand", paths: [...], content_digest: "...", quote: "...", at: "...", by: "human:..."}
]
```

`export` 记录 `materials` 与 `scope_digest`；`repo_rules` 不再是独立 action（已批准面内随规划/提交；越面走 `expand`）。旧 `authorization-<action>.json` 读取时合并为同一数组，不再新写分文件。

## 3. 兼容与迁移

- **旧记录只读**：`session-bindings`、`activation`、`anchors.json`、`attachments`、`writer.json`、`authorization-*.json`、旧 review 报告都可读；缺失/损坏只作事实，不阻断新流程。
- **旧命令**：`enable`/`bind` 保留为兼容别名（打印 deprecation + doctor/hint），不写判定字段；`--new-session` 提示已退役。
- **旧报告**：`review-import` 兼容旧协议块（五轴/状态行），但新报告用最小头；旧报告仍按 `check_anchor` 判新鲜度。
- **旧配置**：`identity_path` 忽略；`verification_timeout_seconds` 仍生效；新增 per-verification timeout 缺省回退全局。
- **不迁移历史**：不批量改写旧 task.json/旧授权文件；读取时投影，写入时只写新形态。

## 4. 取舍与风险

- **审查质量**：最小报告可能减少 reviewer 的结构化覆盖。保留两个 reviewer 默认、主会话采信/blocking 处置、Check 锚点；把五轴作为指引而非 schema。若 dogfood 显示漏检，再补“按需轴”而不是恢复全量表。
- **对象选错**：显式 `--task` 比默认指针更安全；AI 复制错 id 的风险由“命令回显 object id/name”与 Check 的路径归属兜底。
- **并发记录**：`.wf-lock` 仍在；去掉 session 侧车后，任务级 action id 已在任务记录中，幂等重入按记录恢复。
- **测试面**：身份/审查测试需要重写；按子阶段做，先加新契约的允许/拒绝断言，再删旧断言，避免“删了测试但没新契约”。
- **文档闸门**：规范面重写必须同批索引/机制稿；`validate-wf-design.py` 是硬闸门。若某条规则暂时无法在机制稿落地，登记为显式缺口，不写“已实现”。

## 5. 回滚

- 每个子阶段独立提交候选；回滚以 `git diff` 为空为判据（见 `review-phase-discipline`），不靠测试绿。
- 文档与代码同批；若某子阶段失败，只回退该子阶段的 `payload/` + 对应 skill/doc 段落，不回退其他子阶段。
- 旧记录读取路径保留，回滚不需要数据迁移。
