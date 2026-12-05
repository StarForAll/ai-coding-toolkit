# 设计：收敛 wf 控制流不可达逻辑

## 1. 边界与原则

- 只改 `docs/workflows/wf/`（`payload/`、`protocol/`、`analysis/`）、`scripts/wf_release_common.py`、`scripts/tests/**` 中与本轮删除直接相关的断言，以及被契约变更触及的三份上位稿句子。
- 不改 `docs/workflows/wf-release/`（生成物）、`docs/workflows/wf-cli/`（系统命令包）、`dev-manifest.json` 版本与 README 目标版本。
- 删除判据只有一条：**审计已给出"无产品侧调用点 / 上游守卫已排除 / 无生产者"的事实链**。只要找不到守卫链或调用方清单，就不删（记"证据不足"）。
- 保留 charter T4 必要控制：失败与阻断出口、异常终态、中断恢复、检查有效性、复杂任务审查、知识回流。

## 2. 代码改动设计

### 2.1 孤儿函数删除的连带处理

删除函数后必须让模块回到"无未用导入、无残留引用"的状态：

| 文件 | 删除后需要的连带调整 |
|---|---|
| `assets.py` | `subprocess`、`join`（若 `branch_source_check` 是唯一使用者）不再需要；保留 `os`/`records`（`installed_asset_entries`/`compute_rules_digest` 使用） |
| `writer.py` | `new_holder_id` 是 `uuid` 唯一使用者，删除后去掉 `import uuid`；`blocking_receipts` 删除后保留 `_receipt_paths`（`receipt_expected_digests`/`task_receipts` 仍用） |
| `records.py` | `merge_unknown`/`update_record` 删除后，`atomic_write`/`load_json` 等仍被使用；`TIME_FORMAT` 仍被 `fmt_time` 使用，保留 |
| `identity_store.py` | `boundary_alive` 删除后 `session_mod` 仍在 `verify_attachment_identity` 以外的入口使用，逐个核 |
| `scope.py` | `workspace_groups` 删除后 `classify_candidates` 仍被产品调用，不动 |
| `templates.py` | **不动**（F5 待裁） |
| `cli.py` | `_binding_for` 删除后 `session_mod` 仍被其他入口使用；`_requester_touch_paths` 删除后核 `runs_mod` 导入是否仍被使用 |
| `config.py` | `load_global_config`/`project_python_key` 删除后 `records`/`os` 仍被同文件其他函数使用 |

删除按"先删被调用者、再删调用者"的顺序执行（`records.merge_unknown` 在 `update_record` 之后；`assets.local_branches` 在 `branch_source_check` 之后）。

### 2.2 能力桩与交付轮次撤回

数据流：`gates.required_step_specs()`（开发态）与 `wf_release_common.build_manifest()`（发行清单）→ `gates.support_report()` / `install.py` 自检 → 启用/投放决策。

撤回后：

- 清单 schema 去掉顶层 `delivery_round` 与 `required_steps[].delivery_round`；`required_steps` 只保留 `id/mode/due/scope/applies`（进入 `rules_digest` 的字段集合相应变短）。
- `required_step_specs()` 不再写 `delivery_round`；`support_report()` 只核"声明 ↔ 固定处理器 ↔ 命令面/引导层"对应关系。
- `install.py::runtime_support()` 导出 `{supported, handlers, commands, external_handlers}`；自检删去桩检测段。
- `cli.main()` 删除 `except assets.CapabilityUnavailable`；`assets.CapabilityUnavailable` 类删除。
- 其他 `WF_CAPABILITY_UNAVAILABLE` 产生点（`lock.LockUnavailable`、缺失必需资产、`_require_project_layout`、执行边界解析失败等）保持不变。

兼容性：已安装项目的 `release-manifest.json` 由升级时的发行树重建；本轮不重建发行树，因此下一次发行会同时改变 `rules_digest`（顶层与步骤字段变化）——这正是"版本由人发起"的边界，本轮只在审计 §9 记录该影响。

### 2.3 回执复用的删除

`gates` 内数据流：

```
receipt_state(task, step, P, rule_version)  →  (completed|reused|None, entry)
evaluate(...)                                →  findings[status ∈ missing|completed|reused|satisfied]
write_receipt(...)                           →  completed 行 / reused 行（带 skip_basis）
```

改为：

- `receipt_state` 只返回 `("completed", entry)` 或 `(None, None)`；候选筛选条件去掉 `"reused"`。
- `evaluate` 的 `elif state == "reused"` 分支删除；`completed` 分支保持不变。
- `write_receipt(task, step_id, *, mode, projection, rule_version, evidence_refs=None)` 只写 completed 行，不写 `skip_basis` 键。
- `_has_stale_rule_receipt` 只判 `completed`。

旧记录兼容：既有 `execution.required_steps` 行即使带 `skip_basis` 键也不被读取（无消费者），`result` 只可能是 `completed`（产品从未写过 `reused`，审计 F12 已核实 6 处调用均未传 `reused_from`）。因此不需要迁移脚本；本设计明确**不**为旧记录新增读取兜底。

机制稿 §11.2 / §9.3 的对应段落改写为 completed-only 语义（保留"once 重入不重复执行已满足工作、不追加第二条"的既有承诺），并在审计 §9 记录删除的是 `reused` 第二条目与 `skip_basis` 结构，不改变"重入只核后置"的行为。

### 2.4 迁移登记修正

`states.json` 只被 `protocol.States` 做结构校验（`action` 非空即可），`next_by_position`/`next_by_mark` 是 `wf status` 的 `next` 唯一来源。两条迁移的 `action` 修正不改变任何运行时判定，只让"登记的写者"与真实写者一致：

- `suspend`: `task-reassess` → `task-rework`（`tasks.py:9287` 写 `suspended=True`）。
- `archive-abnormal`: `archive` → `task-abandon`（`_apply_abandon`，被 `task-replace`、`run terminate` 复用）。

验收锚在公开入口：`task-rework` 后原任务 `suspended=true`；`task-abandon` 后 `terminal=abnormal`。

### 2.5 复评、交接、审查/TDD 分支收敛

- `cmd_task_reassess`：删除死分支与 `reassess_write_right`（唯一使用者）；保留绑定校验前置、`bind_task_for_write`、锁内 `require_held_for` 与 `reassess_problems` 的等待出口。docstring 改为"写权只作诊断；条件不齐返回 waiting"。
- `_handover_begin`：保留入口（读决定文件前）的唯一形态校验；删除后续两处重复调用与 `_problem = None` 恒假分支。修正过期注释与出口串（补回 `--allow-unverified-receiver`）。
- `verify_step`：
  - `task.review-passed`：删除 `complexity != complex` 段；`complex` 段（reviews.result、unavailable 分流、`review_binding`）不动。
  - `task.tdd-verified`：`tdd_required` 为真走红绿证据；否则返回"按已批准适用性以独立可观察验证代替红绿"的 facts（这是 `applicable()` 唯一会选入该步骤的形态）。删除 `plan.get("tdd")` 判断与最终空返回。

### 2.6 文档与审计

- 机制稿：§6.2（未持权只报告）、§9.3（第 1 项）、§10.2（清单 schema/delivery_round）、§11.2（result/reused/skip_basis/字段表/正例）、§12.1 D07。
- 实现稿：§4.2（`wf-release.json` 键表）、§6.4（③ 与未交付能力语句）、§7.1 相关行。
- 审计文档：新增 §9「本轮处置（2026-12-05 人裁）」表，逐 finding 写"处置 / 破坏的承诺 / 证据位置"；§5 待裁项保留 F5/F6/F13，F3/F8/F9/F10/F11/F12 标注已裁。
- 交付纪律 §15 的事实来源计数由 34 校正为 37（仅数字与指向，不新增规则）。

## 3. 测试策略

三层，按"能锚在行为上"取舍：

1. **单测层**：`python3 -m unittest discover -s scripts/tests -p 'test_*.py'`（分层跑：`wf_protocol`、`wf_review`、`wf_runtime`、根层）。
2. **场景套件层**：`bash scripts/tests/wf_runtime/full/run_all.sh --subset`，`WF_SUITES` 至少含 cp1、cp3、r59、r75、r76，再按 `--list --changed` 建议补受影响套件；`units.json` 的 `expect` 与实际断言数一致。
3. **机械层**：AC1/AC2/AC3 的 `rg` 零命中断言；`python3 scripts/validate-wf-design.py`；`python3 -m unittest scripts/tests/test_build_wf_release.py`（清单生成改动不破坏构建器顺序断言）。

删除测试的判断标准：断言只服务被删函数 → 删；断言锚在产品入口且同一场景仍成立 → 改用产品原语/产品入口，不保留死函数。

## 4. 兼容与风险

| 风险 | 处理 |
|---|---|
| 删除函数被动态字符串分派调用（`getattr`/`_task_command`） | 删除前对每个符号做字符串检索（含 `__wf_target__`、`wf_delivery_round` 等装饰器属性），AC1 以排除 `scripts/tests` 的检索复核 |
| 清单字段删除使 `rules_digest` 变化 | 本轮不重建发行树；下一发行由人发起，本任务在审计 §9 与提交说明写明影响 |
| 旧记录含 `skip_basis` / `reused` | 读取端本就 `.get()`，且产品从未写过 `reused`；不新增迁移或兜底分支（§15 第 1 条） |
| 测试断言数变化破坏 `units.json` | 受影响套件逐条核对 `expect`，并以实际 `rec(...)` 行数为准 |
| 文档契约改动越界 | 只改被代码变更直接触及的句子；不加新规则；设计稿/charter 不动 |
| 删除 `verify_holder` 后锁探针失去覆盖 | r75/r76 改用 `holder_mark` + `proc_state`（产品死持锁判定同一事实源） |

## 5. 回滚

- 单文件级回滚：`git checkout -- <path>`；按组（R1/R2/R3/R4/R5/R6/R7/R8/R9）分别提交可独立回滚。
- 文档回滚不影响代码行为；`states.json` 修正回滚不改变运行时判定（只回文档一致性）。
- 无迁移脚本、无数据写入、无版本/tag 操作，回滚无外部副作用。
