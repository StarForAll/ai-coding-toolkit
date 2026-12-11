# 技术设计：wf 控制流可用性收敛（阶段 B）

## 1. 边界与不变量

### 1.1 改动面

本任务只改：

- `docs/workflows/wf-framework-design.md`（§1.1、§1.3、§4.1、§5.1/§5.4 的旧语义句）
- `docs/workflows/wf/payload/workflows/control-flow.md`（`control.task.create` 旧表述）
- `docs/workflows/wf/payload/workflows/review-flow.md`、`quick-reference.md`
- `docs/workflows/wf/skills/wf-review/SKILL.md`、`wf-review-action/SKILL.md`
- `docs/workflows/wf/payload/lib/wflib/tasks.py`（`carries_id` 出口 facts）
- `docs/workflows/wf/payload/lib/wflib/cli.py`（只改 `carries_id` 兜底 facts）
- 对应测试文件（`scripts/tests/wf_runtime/` 或 `scripts/tests/wf_review/`）

不改：

- `charter` 的任何条目；
- Trellis 强阻断实现与文案；
- 实例子系统（`runs.py`、`instance-flow.md`、定义/实例步骤契约）；
- `.wf-lock` 生命周期、`scope.py` 工作区分类算法；
- 任何原因码语义、记录 schema、输出字段集合；
- `writer`/`maintenance` 维护账本结构；
- 预览指纹交互（另案）。

### 1.2 不变量

1. `task_id` 仍是 `task.json` 的规范身份；目录名 `<id>-<slug>` 只用于定位，不写进记录、trailer、action id。
2. `--task` 仍要求显式对象；本任务不引入默认指针、绑定、会话写权。
3. 审查判定仍按“报告有效性 + blocking 关闭证据 + 当前 Check 锚点 + 主会话复核”核验；独立性仍只作 `facts.advisory`。
4. 文档重写不改变任何门禁顺序、判定条件、记录字段或命令语义。
5. 任务目录名错配的错误码仍是 `WF_RECORD_INVALID`，不新增原因码。

---

## 2. R1 文档语义对齐

### 2.1 唯一定义位与改写策略

**定义位**：设计稿 §1.3「显式对象选择（唯一定义）」已经给出当前语义：

- 写命令必须显式 `--task`/`--run`；
- 没有强制启用门；
- 没有 `bind` 命令；
- 旧 `session-bindings`/`activation` 只读为历史事实；
- 写权只作诊断。

**改写策略**：

- 不把 §1.3 的完整论述复制到 §4.1；§4.1 只保留动作句 + 指针。
- §4.1 四行改为：

| 入口 | 路由（目标形态） |
|---|---|
| start | 人显式调用 → 只读 doctor 事实 → 按显式对象/`ready` 候选选对象；不需要 enable/bind |
| continue | 核显式对象、当前任务/实例与阶段 → 读步骤正文 → 核对象、阶段与门禁 → 推进 |
| bootstrap | 人调用 → 本地清点 → 人审范围 → 建立基线与知识 → 检查产物；不要求先 enable |
| finish | 人调用 → 核最终门禁与显式对象 → 知识处置确认 → 授权提交与归档 |

- 删除“confirm enabled”“核对绑定”“会话已绑定”这类把历史提示当门禁的词。
- §1.3 `wf-spec-update` 行的“已启用会话内”改为“在显式对象内”或“已进入 wf 流程的会话内”，避免把 enable 当步骤。
- §5.1/§5.4 中“绑定只是提示”保留；删除把绑定当事实前提的残句。

### 2.2 `control-flow` 的 `control.task.create`

旧句：

> 普通任务在创建时就核自举前置……缺前置只能在创建 initialize/bootstrap 任务前拦，不能等开工——那时会话已绑定这个不可开工对象。

新句：

> 普通任务在创建时就核自举前置……缺前置只能在创建 initialize/bootstrap 任务前拦，不能等开工——那时对象已存在但不可开工，出口是另建 initialize/bootstrap 任务。

这保留原意（避免建了一个不能开工的对象），去掉“绑定”这个已退役概念。

### 2.3 §1.1 重写

目标形态（一屏内）：

1. **触发**：人显式调用 `/wf-start`；宿主支持时用 `disable-model-invocation`，不支持时以正文纪律约束；CLI 不核调用者是不是人。
2. **对象**：写命令显式 `--task`/`--run`；没有共享默认指针；多聊天各带各的 id；旧绑定只读。
3. **决定**：AI 在已批准目标与范围内自主诊断/择优/实现/补测/收敛；只有改变目标/承诺/授权边界、需要人承担残余风险、或 AI 无法消解的冲突才交人；形制类 `WF_SEMANTIC_DECISION` 先按 facts 自解。
4. **机制核什么**：状态/门禁、对象、触碰面、指纹/锚点、审批摘要、验证记录、审查有效性、K6、DAG；机制不替人判语义。
5. **不做什么**：不引入团队身份/审批组织/调度器；不设单写者保护；不把 `enable`/`bind` 当步骤；不新增层级/skill。

历史注记（`enable --new-session` 移除日期等）移到 `docs/workflows/wf/analysis/round-history.md`。

### 2.4 验证

- `validate-wf-design.py` 通过；
- `validate-wf-docs.py` 通过；
- 全文搜索应清理位置：
  - `确认已启用`
  - `核对绑定`
  - `会话已绑定`
  - `已启用（绑定不阻止）`
  在 `design`/`control-flow` 的目标段落零命中（保留 §1.3 的“旧绑定只读”等正确表述）。

---

## 3. R2 审查独立性指引收敛

### 3.1 单一完整论述

完整论述保留：

- 设计稿 §6.5「审查人数与轮次」；
- `review-flow.md`「适用范围（最低验证需求）」。

其他位置的改写规则：

- 首次出现：一句判断 + `见设计稿 §6.5 / review-flow「适用范围」`；
- 后续重复：只写“独立性只进 `facts.advisory`，不阻断判定”，不再重复“换一个不同 agent/CLI”的完整句。

### 3.2 launch 输出

`review.py` 的 launch `next_` 当前：

> 由人**另开一个与实施不同的 agent/CLI 会话**调用上述 skill 文本

改为：

> 由人另开一个独立 reviewer 会话调用上述 skill 文本；同一 CLI 的新会话即可，条件允许时换不同 agent/CLI 更好，但不是前置。

`single_reviewer` advisory 的 guidance 保持“建议换一个不同的 agent/CLI 再看一遍”，但明确“不是拒绝理由”。

### 3.3 防止 CLI 狩猎

在 `wf-review` 「输入」段或 `quick-reference` 审查行增加一句：

> 不要为找“不同 CLI”反复探测；当前环境只有一个 CLI 时，用同一 CLI 的新会话继续，独立性只作提示。

### 3.4 不改机制

- 不改变 `review-decide` 的人数判定；
- 不新增/删除 `facts.advisory` 字段；
- 不改变报告文件名身份规则。

---

## 4. R3 最小/全量复核指引分层

### 4.1 文本结构

`wf-review-action` 第 2 步拆成两个子段：

**默认最小形态（`wf-main-min-v1`）**

- 只写：`verdict`、每条 blocking 的 `check`/`basis`、你要主张覆盖的轴的 `conclusion`/`basis`/`sources`；
- 不要求 `report_review`、`reliance`、逐 finding 全表；
- 未覆盖轴留空 = 未覆盖，走缺口通道。

**可选严格形态（全量五轴 + reliance）**

- 仅在需要逐报告采信视图时使用；
- `reliance` 取值只按 `wf help review-decide` 的 inputs；
- 英文枚举是机制约束，不是默认路径要求。

### 4.2 保留的硬规则

- blocking 关闭必须有 `v:`/`p:`/`d:` 修复侧证据；
- 报告锚点必须与当前 Check 一致；
- 主会话复核必须存在；
- 覆盖缺口不得冒充 pass。

这些规则不变，机制代码不改。

### 4.3 验证

- `wf help review-decide` 的 inputs 仍是唯一形状权威；
- `wf-review-action` 默认路径不再出现 `reliance` 作为必填；
- 现有 `test_guidance_contracts` 若有锁定 old 文案，按新文案更新；不新增脆弱的 prose 断言。

---

## 5. R4 任务目录名错误的出口强化

### 5.1 现状

`load_task(root, task_id)`：

- `locate_task_dirs` 先按 `name == task_id` 或 `name.startswith(task_id + "-")` 找目录；
- 如果传入的是完整目录名 `<id>-<slug>`，`name == task_id` 成立，加载 `task.json`；
- 记录 `id` 与传入值不同，抛 `RecordInvalid` 并挂 `carries_id`；
- `cli.dispatch` 捕获后返回 `WF_RECORD_INVALID`，facts 目前只有 `actual_id` 与一条 exit。

### 5.2 改造

只改 `cli.py` 的 `carries_id` 兜底 facts：

```python
facts = {
    "reason": str(exc),
    "actual_id": carries_id,
    "task_dir": os.path.basename(path) if path else None,
    "exits": [
        f"改用记录 id {carries_id} 重试（传入的可能是目录名）",
        "目录名只用于定位；不要把它写进 --task",
    ],
}
```

实现细节：

- `load_task` 的 `RecordInvalid` 已带 `carries_id`；为拿 `task_dir`，可在异常对象上同时挂 `task_dir`（在 `load_task` 抛错前设置 `error.task_dir = os.path.basename(path)`），或在 CLI 兜底用 `task_dir` 重新定位；优先在 `load_task` 挂属性，避免二次扫描。
- 不改变错误码；不自动改写 `--task`；不改变 `task_id` 身份。
- `WF_TARGET_MISSING` 分支保持不变；如果 `--task` 完全不存在，不给 `actual_id`（避免猜测）。

### 5.3 测试

新增/扩展 `scripts/tests/wf_runtime/test_task_lookup_alias.py`（或现有 `test_explicit_object.py`）：

1. 记录 id 正常解析；
2. 精确目录名 `<id>-<slug>` 返回 `WF_RECORD_INVALID`，facts 含 `actual_id` 与 `task_dir`；
3. 用 `actual_id` 重试成功；
4. 不存在 id 返回 `WF_TARGET_MISSING`，不含 `actual_id`；
5. 归档任务目录名同样给 `actual_id`（`locate_task_dirs` 覆盖 archive）。

### 5.4 文档

`wf-review` L30-L31 保留“任务 id 是 `task.json` 的 id，不是带 slug 的目录名”，并补“入口会回显 `actual_id` 与 `task_dir`，按 exit 改用记录 id；不要自行组装材料”。

---

## 6. R5 死代码清理

### 6.1 删除清单（全仓零引用）

| 文件 | 函数 | 核对 |
|---|---|---|
| `cli.py` | `_owner_ref` | `grep -R` 仅定义 |
| `cli.py` | `_runtime_current_task` | 仅定义 |
| `cli.py` | `_inherited_wip` | 仅定义 |
| `cli.py` | `_default_task_id` | 仅定义 |
| `tasks.py` | `archive_unpersisted` | 仅定义 |

删除前再次执行：

```bash
grep -RIn --exclude-dir=__pycache__ '\b_owner_ref\b\|\b_runtime_current_task\b\|\b_inherited_wip\b\|\b_default_task_id\b\|\barchive_unpersisted\b' \
  docs/workflows/wf scripts
```

确认零命中（定义行除外）。

### 6.2 不删除清单

以下虽在 `wflib` 内看似无调用，但被 authoring 工具或测试消费，**不删**：

- `gates.support_report`（`scripts/wf-dev-deploy.py`、`cp3_tests.py`）
- `paths.safe_write_target`（`scripts/wf-dev-deploy.py`）
- `gates.required_step_specs`（`scripts/wf-release-common.py`、`test_w3_hooks_sync.py`）
- `review.exiting_evidence`（`test_repair_scope.py`）
- `writer.maintenance_acquire`/`writer.release`（`scripts/wf-dev-deploy.py`、parity tests）
- `writer.owner_ref`（`runs.py`、`tasks.py` 多处）

`projection.unattributed_paths`、`review.stale_cause`、`check.ambiguous_decision` 等事实字段本轮不动；它们是输出/审计面，删除需要单独确认外部消费者。

### 6.3 测试

- 运行 `python3 -m unittest discover -s scripts/tests -t .`（或至少 `scripts/tests/wf_runtime`）；
- 删除后跑 `python3 scripts/validate-wf-design.py` 与 `validate-wf-docs.py`；
- 若改动进入发行树，跑 `python3 scripts/build-wf-release.py --version 0.0.64 --verify`（版本以 README 目标版本为准；不主动 bump）。

---

## 7. 兼容性与回滚

### 7.1 兼容性

- 无记录 schema 变化；
- 无新原因码；
- 无新命令/字段；
- `task_id` 身份不变；
- 审查判定行为不变；
- 仅多一个 `task_dir` fact 与更明确的 exit。

### 7.2 回滚

- 文档改动按文件 `git revert` 即可；
- `tasks.py`/`cli.py` 改动是局部属性与 facts，回滚不影响记录；
- 测试文件可独立回滚；
- 不涉及数据迁移。

---

## 8. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| §1.1 重写丢失有效规则 | AI 失去判据 | 按 revision gate 逐条保留输入/写者/消费点/失败出口；跑 `validate-wf-design.py`；复审 diff |
| 独立性文案收敛后信息不足 | AI 又去找 CLI | 在 `wf-review` 保留“一位即可 / 同一 CLI 可”的明确句；launch next_ 明确“不是前置” |
| `task_dir` fact 泄露路径 | 低 | 只给目录 basename，不给绝对路径；不含敏感内容 |
| 删除函数有隐藏消费者 | 运行时 NameError | 全仓 grep + 全量单测 + authoring 工具 smoke；只删已确认零引用 |
| 文档 validator 只核词面 | 语义矛盾漏过 | 本轮以 `validate-wf-design.py` + 人工 diff 复审 + 定向措辞检查补足 |

---

## 9. 交付顺序

1. 文档 R1（§1.1/§1.3/§4.1/control-flow）
2. 文档 R2/R3（review 指引）
3. 代码 R4（`carries_id` facts + 测试）
4. 代码 R5（死代码删除 + 测试）
5. 全量验证与 diff 复审
6. 等待用户批准后再 `task.py start` / 实施

本设计不授权实施；`task.py start` 与提交均需后续明确批准。
