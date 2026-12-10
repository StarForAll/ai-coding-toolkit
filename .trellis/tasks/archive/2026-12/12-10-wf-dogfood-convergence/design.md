# 设计：wf dogfood 收敛（真值、减法、补足、求值）

## 1. 边界与总原则

- 只改**框架自有资产**（`docs/workflows/wf/**` 与 `scripts/tests/**`、`scripts/validate-wf-design.py`），
  不改目标项目、不改 charter、不 bump 版本。
- 每条改动先答三问：**哪个受支持场景现在不成立 / 既有机制为何不能解决 / 改后哪个动作变了**。
  答不出的不做（`wf-delivery-discipline` §15）。
- 删任何符号前跑**全域** grep（`payload` + `scripts` + `wf-cli`），并按 §17.6 先迁代码、
  再跑全量看真实失败面、逐条判定"退役/改写/保留"。
- 已知**不能删**（本轮明确排除）：`writer.initial_record/bump/save/release/maintenance_acquire`
  ——`scripts/wf-dev-deploy.py:395-496` 仍在消费；`lock.holder_mark/stat_fields/stat_record/proc_state`
  ——r75/r76 与 `test_writer_dead_reset` 仍在断言锁语义。删它们属另一个批次。

## 2. 对外部审查结论的裁定（设计输入，不是权威）

| 结论 | 裁定 | 理由（证据） |
|---|---|---|
| `scope-exceptions` 使 pass 判 fail | **不采纳（已过期）** | `review.py:4931` 缺口只由 `axes: uncovered` 承载 |
| 报告摘要锁迫使开新轮 | **不采纳（已过期）** | `review.py:4610-4625` 判定前允许 revision |
| 两轮上限/attempt 死锁 | **不采纳（已过期）** | 无 `MAX_ROUNDS`；`review-restart` 等命令不存在 |
| `states.json` 登记错命令 | **不采纳（已过期）** | `states.json:255/299` 已改指 `task-rework`/`task-abandon` |
| 单写者机制应整体删除 | **部分采纳** | 会话写权已退役；残留见 R9，但维护面保留 |
| 审查 fail 必复盘 / attempts / 回执链 / 死代码 | **采纳** | 见 PRD F4/F5/F8、R5/R6/R9/R14 |
| TDD 红绿应机制推导 | **采纳** | 引用值就是 `verification_id`，机制两侧都有运行 |
| `--quote` 应删、Trellis 应降级、实例应删 | **不采纳** | 与 K6 留痕职责 / 2026-12-10 人裁冲突 |
| `enable` 造成换会话 | **采纳为减法** | 现无硬前置，但名字与独立 doctor 实现仍在误导 |
| 信封只被 review-context 消费 | **修正后采纳** | 它同时是 `inputs` 载体（`cli.py:432`），故保留输入通道、退役身份面 |

## 3. 逐项技术设计

### R1 契约声明类型归一（F1）

- **位置**：`scope.contract_surface_condition` 与 `tasks._complexity_proposal` 的调用点。
- **契约**：`declared` 接受三种形态并归一到 `list[str]`：
  - `True` → `["<PRD 机读块声明的契约变更>"]`（facts 标 `declared: true`，`source: prd-plan-block`）；
  - `list/tuple` → 原样（逐项 `str`）；
  - `str` → `[str]`；
  - 其他 → 抛 `ValueError`，由调用方转 `WF_RECORD_INVALID`（不再被 `except Exception` 吞成 unknown）。
- **失败出口**：类型非法时 `WF_RECORD_INVALID`，facts 给 `declared_type`；不再出现
  `contract-surface-unavailable: 'bool' object is not iterable`。
- **兼容**：`contract_changes: false` 仍等价"未声明"（走形状判定）。

### R2 replan/preexisting 指引（F2）

- 删 `wf-continue:20` 第二句与 `control-flow:83` 的对应断言；替换为一句判断 + 指针：
  「重入/重规划沿用首次 `entry_snapshot`，本任务已写文件不会被记成 preexisting；
  只有**开工前已存在**且内容未变的面内路径才需要 `--include-preexisting`（会一并提交原有改动）。」
- 不改实现（实现已正确）。

### R3 redaction 声明真值（F3 声明面）

- `authorize.py:10` 改为：策略声明在 `protocol/redaction.json`（方向与 keep 规则，供文档生成与
  protocol 校验），**运行期遮罩正则在 `check.py`**，两者须同批改。
- **复核修正（实施前）**：`payload/protocol/redaction.baseline.json` 不是死资产——
  `scripts/tests/wf_protocol/test_invariants.py:234` 的不变量⑥用它冻结"只增不减"。
  因此**保留文件与 dev-manifest 条目**，只修注释；删除方案撤销（避免删掉真实安全不变量）。

### R4 §1.1/§4.3 重写（F11–F14）

- **只做结构与指针，不删规则**：
  - §1.1 主动触发：把"由宿主拒绝模型直接调用"改为"宿主支持时拒绝，否则以正文约束"
    （与 §1.2:132 同口径）。
  - §1.1 判据句：追加一句"存量机制在每次实质修订时按同一判据复审；失去消费点即删，
    不以'已在清单里'保留"，并删去 §1.6:203 中与之重复的表述（改为指针）。
  - §1.1 指引就地例外：保留例外，但把"具体断言"降为"一句判断 + 指针"，
    并明确"同一断言只在实现行为处写一次"。
  - §1.1 强度行：拆成两段（强制力模型 / 自报字段），把 `review-decide` 形制细节改为指针。
  - §4.3 复杂度段：按 ①②③④ + 提示 + 分级原则 + 泄压 + 观察项拆成小节，条文逐句保留。
- **同批**：`wf-framework-design.index.md` 反查列更新；`validate-wf-design.py` 全绿。

### R5 复盘触发收窄（F4）

- `gates.retrospective_triggers` 删除 `review_fail` 两个来源（attempt.outcome、result.verdict），
  只保留 `rework`。
- `task.retrospective-done` 的 `applicable` 随之只在返工时成立；`task-flow`、`knowledge-flow`、
  设计 §4.4、§6.5 第 5 项、§8.2 场景行同批改。
- **保留**：`task-retrospect` 命令与可选复盘；`debug_repeat` 提醒不变。
- **失败出口不变**：返工未覆盖仍 `WF_SEMANTIC_DECISION`。

### R6 attempts 拍平（F5）

- `review.decide` 不再写 `attempts[]`；历史失败由既有 append-only `reviews.rounds[]`（每轮 verdict）承载，不新增失败轮次容器（`failed_rounds` 也不写——无消费点）。
- 读路径：旧记录带 `attempts` 时不再有任何消费者（R5 已移除 review_fail 触发），保留字段只作历史。
- 删除只为 attempts 存在的代码与测试断言；`review.py:5490` 的注释同步。
- **回退条件**：若发现 `attempts` 仍被 status/projection 投影消费，则保留只读投影并只停写。

### R7 enable 收敛（F6）

- 抽出 `_doctor_facts(ctx)`（Trellis 状态 + 迁移 + checklist + warnings），由 `status` 与 `enable` 共用。
- `cmd_enable` 变为：`return _doctor_facts(ctx)`；删除 `_enable_guards` 的重复实现与
  `check_platforms` 的死分支。
- 文档面：`wf-start`、`wf-continue`、`wf-finish`、`quick-reference`、`session-flow` 中
  "先跑 enable / enable 可选"的**步骤句**删除或改为"`status` 已含 doctor 事实"。
- `COMMANDS` 保留 `enable`（旧名别名），help 标"= status 的 doctor 视图（兼容名）"。

### R8 信封身份退役（F7）

- **保留**：stdin 与 `--envelope <file>` 作为唯一 `inputs` 载体（dogfood 全程使用）。
- **删除**：`--envelope-last`、`--session`、`ENVELOPE_CACHE_DIR`/`envelope_cache_*`/
  `remember_envelope`、`EXPLICIT_ENVELOPE_EXIT` 的缓存出口、`explicit_session()` 的身份回退、
  `bin/wf.py` 的 `WF_HOST_ENVELOPE` 写入、`EXPLICIT_CONTEXT_COMMANDS` 的旧身份分支。
- **契约**：`inputs()` = 读 stdin/`--envelope` 的 JSON 对象取 `inputs`；缺失即空。
  `review-context` 的署名只来自 `--as`，对象只来自 `--task`/`--run`；缺 `--task` 时
  `WF_IDENTITY_UNRESOLVED` 的出口改为"带 `--task` 重跑"。
- **兼容**：旧命令带 `--envelope-last`/`--session` → `WF_USAGE_INVALID`（未知旗标），
  facts 给"改用 stdin/`--envelope` 传 inputs"。

### R9 死代码清理（F8）

| 符号 | 处置 | 前置 |
|---|---|---|
| `session.update_runtime_if_owned`、`session.new_instance_id` | 删除（含 `tasks.py:11526` 注释改述） | 全域 grep 零命中 |
| `judgments.py:414-478` 对照段 | 删除 | 零调用 |
| `check_platforms` 的 `if code:` 分支 | 删除分支，保留 facts | 函数恒 `None` |
| `review.py` `degraded: None` | 保留（旧记录读取兼容），加注释说明 | — |
| `WF_HOST_ENVELOPE` | 随 R8 删除 | — |

### R10 TDD 红绿推导（F9）

- 在 `--review-notes-draft` 骨架里：
  - 从 `task.execution.verification_runs` + `task.check_history` 找 `status=failed` 且
    `verification_id` 在已批准 `plan.verifications` 内的最近一条，取该 id；
  - `red_command_ref` 与 `green_command_ref` 都预填该 id（引用值本来就是验证 id）；
  - 找不到时保持 TODO，并在 `next` 写明"先 `--run-verification <id>` 跑出失败再取骨架"。
- `assertion`/`red_reason`/`properties` 仍是 AI 判断，保持 TODO。
- `tdd_evidence_problem` 不改（仍 fail-closed 核红在历史、绿在本次）。

### R11 `.wf/tasks` 错目录守卫（F3 机制面）

- 在 `cli.resolve_input_path` 与 `--out` 解析处加同一守卫：
  解析后的绝对路径落在 `<root>/.wf/tasks/` 下、且不在当前 `--task` 的 `task_dir` 内 →
  `WF_PATH_INVALID`，facts 给 `path`、`current_task_dir`、`exits: ["用 --out 回显的 facts.path",
  "裸文件名按任务目录解析"]`。
- 无 `--task` 的命令（`task-new`/`definition`/`run create`）不启用该守卫。
- 文档：`session-flow` 三态规则压成"相对路径按 cwd；裸文件名按任务目录；`.wf/` 前缀按项目根；
  以 `--out` 回显的 `facts.path` 为准"，细节留一句。

### R12 指引收敛

- `wf-review-action`「pass 之后」保留完整论述；`wf-continue`「复杂任务审查」与 `review-flow`
  各留一句判断 + 指针（删重复的后果展开）。
- §1.1 默认规则补一句：项目缺环境时先说明"哪项承诺因此验不了"，其他独立工作照常推进。

### R13 归档提交后求值收敛（F10）

- 提交前记录 `identity_before = tasks.check_identity(task)` 与
  `anchor_before = current_check_anchor(ctx, task)`。
- 提交后重载记录：
  1. 若 `(check_identity, check_anchor)` 与提交前相同 → **跳过** `gates.evaluate`；
  2. 仍跑 `verify_step("task.changes-persisted")` 与 `gates.final_gate_nonstep`（评审/知识/终态）；
  3. 任一不等或上述失败 → 回退到原 `final_gate`（fail-closed）。
- 断言点：一次归档中 `evaluate` 调用计数 = 1（提交前）；内容在提交窗口被改时仍拒绝。

### R14 回执 anchor 窄化（本轮**不做**，已按预设回退条件判定）

- 删除 `gates.step_anchor`、`write_receipt` 的 `anchor` 字段、`evaluate` 的 `receipt=` 回显；
  保留 `occurrence`（幂等键）、`rule_version`、`result`。
- **R13 复核补充**：快速路径的『未变』判定必须是 `_archive_state`（记录身份 + 交付锚点 + 工作树 PRD 重算的 plan version）；只比前两项会漏掉提交窗口内被 hook 改动的 PRD。
- **R14 本轮判定**：`r79_tests` 直接断言 `step_anchor` 的规则类/内容类公式，且机制稿 §11.1 的哈希域登记表
  以 `wf-step-anchor-v1` 为一条域——删它要同批改门禁核心、测试契约与机制稿登记，收益仅是每步省一次哈希。
  按预设回退条件**本轮不做**，记入待办（属内部复杂度，不阻塞用户路径）。

## 4. 兼容与迁移

- **旧记录**：`attempts`、`receipt.anchor`、`writer.state/generation` 一律"可读、不消费"，
  不迁移、不重写（设计 §5.3 schema 演进）。
- **命令面**：`enable` 保留别名；`--envelope-last`/`--session` 变为用法错误（明确出口）。
- **发行树**：`dev-manifest.json` 变更后必须重建发行树并 `--verify`；版本号不动。

## 5. 风险与回退

| 风险 | 缓解 |
|---|---|
| R8 触面大，测试用 `--envelope` 的地方多 | 先改实现再跑全量，按失败面逐条迁移到 stdin/`--envelope`；保留 `--envelope <file>` 语义 |
| R13 跳过求值导致漏检 | 只跳过步骤面；`changes-persisted` + `nonstep` 照跑；身份/锚点不等即回退全量 |
| R5/R6 改动让旧任务丢复盘要求 | 只影响"未归档且只有 review_fail 触发"的任务；已有 `rework` 的任务不变 |
| R11 守卫误伤合法路径 | 只在 `--task` 上下文启用；`task_dir` 内一律放行；错误出口给 `--out` 回显 |
| 设计稿重写丢规则 | 只拆结构、逐句保留；`validate-wf-design` + 索引反查同批 |
