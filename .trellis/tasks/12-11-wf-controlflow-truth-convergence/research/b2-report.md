# B2 报告：审查最小路径（R6 / R7 / R8）

## 改了什么

| 步骤 | 文件 | 改动 |
|---|---|---|
| R6 | `review.py` | 缺口分支 facts 增 `uncovered_axes` / `covered_by` / `next`（两条出口并列）；`--main-review-draft` 的 next 与 docstring 改成"逐轴给 pass/fail + basis；留空 = 未覆盖 → `WF_SEMANTIC_DECISION` 要人签缺口"。判定门禁不放宽 |
| R7 | `review.py` | 最小/完整报告都不再要求 `excluded-scope`：删必填、删 `exclusion_gaps`/`read_scope_problems`/`SENSITIVE_SURFACES` 及调用；排除面唯一来源是本轮 launch（`read_scope_launch_problems` 保留）；旧报告带该字段仍可导入（忽略）；`lint report` 从任务记录取 launch，与导入同源 |
| R8 | `review.py`、`tasks.py` | 材料身份/漂移只作事实：导入不再因 drift 拒绝（`entry.materials.state=drift` + `drift` 明细）；`review-decide` 删 `materials_stale` blocker，drift 落 `facts.materials_drift`；`review-context` 在 drift 时**确定性重建**并记 `materials_rebuilt`；`check_next_hint` 的材料提示收敛为一行事实（混合基线仍人二选一） |
| 指引 | `review-flow.md`、`wf-review`、`wf-review-action` | 报告只自报 `read-scope`；留空轴 = 未覆盖且判定会要人签缺口；材料漂移只作事实 |

## 测试

- 新增/改写：`test_review_minimal`（R7 契约 + 旧字段容忍）、`test_report_boundary`（launch 交叠 + lint/import 同名检查）、`test_review_material_fixed`（drift 重建）、`test_decide_all_blocking`（缺口 facts + drift 事实，2 例）。
- 全量：`scripts/tests/wf_review` 483 tests OK；`scripts/tests/wf_runtime` 单元层全绿。

## 残留

- `docs/workflows/wf-framework-implementation.md:577` 仍描述旧的 `excluded-scope` 覆盖检查；该文件不在 design §1 不变量 7 的交付路径内，未改，登记为残留文档漂移。
