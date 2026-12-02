# Design — wf dogfood 审查修正

## 1. 边界与原则

- 只改 `docs/workflows/wf/` 源树（payload、skills、dev-manifest 不新增资产）、对应 authoring 测试与设计/机制稿；不改目标项目数据、不改 Trellis 基底、不新增 skill/层级。
- 机制只接收两类输入：可稳定计算的客观事实，以及人/AI 已给出的语义结论（按对象、版本、来源形制、允许取值与消费点核对）。语义判断（略过条件是否成立、预览是否合格、审查质量）仍留在判据位。
- 不触碰已登记人裁边界：三 CLI 默认、单 reviewer 降级、收工 WIP 单选、逐次提交授权、K6⑤ 逐次确认。

## 2. 数据流与契约变更

### 2.1 步骤级略过（R1/R1b）

**现状**：`_applicability(creation, doc)` 把创建输入当唯一来源；`_human_answer` 按步骤 id 匹配；`SKIP_CHOICES` 是硬编码同义词表。动作级 `waived` 已按 `skip.decision_point` 的选项判定。

**目标模型**：

| 步骤类型 | 创建输入 | 首次推进 |
|---|---|---|
| required（`skip=null`） | 默认 applicable；不能声明 skipped | 执行；`skip.decision_point` 不进入任务 `human_points` |
| optional + 创建声明 `skipped` | 复用人的创建决定 | 若同批判点答复存在且非首项 → 冲突阻断；否则记 skipped（`decision_source=creation`） |
| optional + 创建声明 `applicable` | 复用人的创建决定 | 执行；不索取判点 |
| optional + 创建未声明 | `deferred` | 必须有判点答复：首项 → skipped；其他项 → 执行；无答复 → 阻断并给“回答判点”出口 |

**实现落点**：

- `runs._applicability`：未声明时 required → `applicable`，optional → `deferred`。
- `runs.creation_problems`：`steps` 改为可选对象；不再要求覆盖全部步骤；只校验已声明条目的 id/取值/必需步骤不可 skipped。`creation_digest` 仍覆盖 `steps` 实际内容（省略与空对象是不同输入，授权摘要如实绑定）。
- `runs._step_skip_point(step)`：返回 `skip.decision_point` 对应的 `human_points` 条目；步骤级判点必须在步骤自身 `human_points` 中声明（静态校验已有）。
- `runs._step_skip_decision(decisions, step, run_id, definition_digest)`：按判点 id 找绑定本实例的答复；不复用 `_human_answer` 的步骤 id 匹配。
- `runs.advance`：按上表分支；判点必须声明 ≥2 个选项，首项为“允许略过”；答复必须命中声明选项。`step_results.skipped` 增加 `decision_point` 与 `decision_source`（`creation|decision`），`decision_detail` 在有答复时保存。
- `runs.step_contract`：任务步骤的 `human_points` 排除 `skip.decision_point`（实例级控制点，已在推进时消费）；动作级 `human_points` 保持不变，由 Check 的 `waived` 逻辑处理。
- `runs._human_id_conflict_problems`：把步骤 id 加入步骤内人签对象集合，防止步骤 id 与判点 id 互相包含导致答复串用。

**兼容性**：旧实例的 `creation.steps` 已覆盖全部步骤，`_applicability` 行为不变；旧 `step_results.skipped` 缺 `decision_source` 时按 `decision` 读，不迁移。旧定义若步骤 id 与判点 id 重叠，静态校验会在下次 `definition validate`/`prepare` 拒绝；在途实例按固定快照继续，不改写。

### 2.2 人判步骤输入核验（R2）

- `runs.advance` 在 `step.type == "human"` 分支、消费答复之前调用 `_require_upstream_outputs(ctx, doc, step, step_results, run.inputs)`。
- 复用现有三事实：上游结果合法、产物声明存在、文件当前真实落盘；缺失抛 `WF_DEPENDENCY_UNMET`，facts 带 `input/step/output/reason`，出口指向先产出/恢复路径。
- 可略步骤走 skipped 分支时不调用（不消费输入）；与“可略动作的输入不是建任务前置”同口径。
- 人判步骤自身不产生文件产物，不需要额外的 output 核验。

### 2.3 Check 锚点输入身份（R3）

**新增锚点键**：`verification_inputs_digest`，值为
`H("wf-verification-inputs-v1", C({path: {digest, cause, reason}}))`。

**收集规则**（`check.verification_input_paths(ctx, task)`）：

- 遍历 `plan.verifications[].input_refs`。
- `from: project`：取 `path`；必须是项目相对安全路径，且 `records.file_digest_state` 可归因（读到/缺失/不可读都入摘要，三态原样保留）。
- `from: input`：仅当该验证属于实例任务、实例输入值为字符串、且解析后落在项目内时纳入；解析不出或类型不是 path 时跳过（不猜）。
- `secret_ref`、项目外路径、绝对路径、`..` 越界：跳过，不读取内容。
- 路径去重排序；不把目录内容递归展开；不可读按 `unreadable` 入摘要，不折 None。

**接入点**：

- `check.anchor_parts` 增加该键；`fingerprint.check_anchor` 的 keys 列表增加该键。
- `check.parts` 随 `anchor_parts` 保存，失配时可显示输入路径。
- 该键恒非 None（无输入时为空集合哈希），不进 `current_anchor` 的缺项例外清单。
- 一次性失效：升级后旧 Check 因锚点键集合变化报 `WF_CHECK_STALE`，与 `control_plane_digest` 同类；在机制稿 §3.2/§3.5 与设计稿 §4.2 登记。

**不做**：不把输入文件并入 `content_paths`（交付集合），避免污染提交面、审查材料和人工验收的 `content_paths` 语义；只作为规则输入进锚点。

### 2.4 run 决定加载契约（R4）

- `cli._load_decision` 的 `object_digest` 形态校验接受两种：`sha256:<64 hex>` 或 `run:<run-id>`（run id 用 `ID_RE` 同形字符集）。
- 其他命令仍各自比对摘要；接受形态不等于接受该命令的语义。
- `wf help run` 的 `--decision` 说明改为 `subject` 含本实例 id 或 `object_digest=run:<id>`。
- 机制稿 §7.3 已写该形态，不改语义；只修实现与帮助。

### 2.5 §1.1 与 skill 指引（R5）

- 设计稿 §1.1 默认规则段补两句（改写该段，不另起条目）：
  1. 阻断作用域：阻断只约束受影响的对象/动作；写权、身份、范围越界等全局前提不在此列。
  2. 决定消费：机制核对决定的对象、适用版本、来源形制、允许取值与是否被消费；不代替人/AI 判断内容。
- `wf-review/SKILL.md:14`：单 reviewer 接受复用条件改为“同任务、同一提交范围且同一 `plan_version`；replan（即使路径集不变）或范围变化须重签”。
- `wf-start/SKILL.md`：未绑定分支在“新项目/新普通任务/既有任务/实例”之前加一条“只启用、不建对象”的只读调查出口，并说明不取写权、不建任务、不改业务。

## 3. 测试与验证

| 修复 | 正例 | 负例（旧实现会失败） |
|---|---|---|
| R1 | 判点首项 → skipped；判点其他项 + 创建 skipped → 阻断 | 仅按步骤 id 的 `skip` 不再通过；判点其他项不静默 skipped |
| R1b | 创建省略可略步骤 → advance 要求判点；首项 skipped、其他项执行 | 省略不再报“必须逐步骤声明”；deferred 无答复阻断 |
| R2 | 上游产物存在 → human 步骤 satisfied | 删除产物 → `WF_DEPENDENCY_UNMET` 且不写 satisfied |
| R3 | 输入未变 → 旧 Check 有效 | 改交付集外 input_refs 文件 → `WF_CHECK_STALE` |
| R4 | `object_digest=run:<id>` 经 `_load_decision` 通过 | `sha256` 以外的旧形态仍拒；错误 run id 不绑定 |
| R5 | skill/§1.1 文本断言 | 旧文本不再出现 |

验证命令：

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
/softwares/python/bin/python3 scripts/validate-wf-design.py
/softwares/python/bin/python3 scripts/check-doc-refs.py
./scripts/validate-skills.sh
```

## 4. 兼容、迁移与回滚

- 旧实例/旧 Check：R3 一次性失效；R1/R1b 对已覆盖全部步骤的旧创建输入行为不变；旧 skipped 记录缺新字段按原值读。
- 旧定义：步骤 id 与判点 id 重叠的旧定义在下次静态校验被拒；在途实例按快照继续，不重写历史。
- 回滚：代码按文件回退；设计/机制稿改动与代码同批，回滚时同批回退。R3 的锚点键回退后旧 Check 重新按旧键集合判定（但升级后已重跑的 Check 仍有效，因为键集合回到旧形态）。
- 不提交、不推送；收尾等待用户明确同意。

## 5. 权衡

- R3 选择新增锚点键而不是并入 `content_paths`：避免把验证输入误当交付物、污染提交/审查/人工验收域；代价是锚点键集合 +1、旧 Check 一次性失效。
- R1b 选择“创建已表态可复用 + 省略才后移”：保留人已明确决定，避免重复索取；代价是 `creation.steps` 从必填全覆盖变为可选，需同步 help/template/测试。
- 不把步骤 skip 判点保留为任务 human point：避免同一决定在 advance 与 Check 各问一次；代价是任务契约不再显示该判点，审计靠 `step_results` 的 `decision_point/decision_source`。
