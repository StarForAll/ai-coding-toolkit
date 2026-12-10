# 设计：wf 后续候选——debug-ruling 历史 schema 清理

## 0. 本次范围

本设计只覆盖 PRD 的 **R2（debug-ruling 历史 schema 清理）**。R1 的五项人裁与 R3 的版本 bump/发行树重建不在本批实施：

- R1 每项都需要明确的人裁结论（PRD A1），未获结论不实施；本批不替人做选择。
- R3.1 明确“由人发起版本 bump”，本批不 bump 版本、不重建发行树、不推送。

R2 与 R1/R3 无实现依赖，可独立成批；完成后任务仍保持 `in_progress`，等待 R1 人裁与 R3 授权。

## 1. 边界与契约

### 1.1 目标状态

机制稿正文只保留当前实现真实存在的重复调试语义：

- `execution.debug_declarations` 的失败计数声明（`verification_id`、`counted`、`evidence_refs`、`dedupe_refs`）。
- `debug_repeat` 诊断提醒事实（`{verification_id, failures}`，阈值可降级为 `unavailable`）。
- 计数来源为三源合并：`check_history` 中该 verification_id 的 failed 最终结果、`execution.verification_runs` 中 failed 运行、`execution.debug_declarations` 的 `counted`，再减去 `dedupe_refs` 条目数。

正文不再把 `debug-ruling` 当当前机制：

- 不产生裁定、倍数或“复盘 required”。
- `debug_repeat` 只作诊断提醒，不进入 `task.retrospective-done` 的触发集合。
- `task.retrospective-done` 的触发集合只由 `rework_of` 反向集合与 `reviews` 历史 `result=fail` 重建。
- `debug-ruling` 的旧 schema、覆盖语义、倍数口径、`facts.debug_ruled_different` 投影、严格阈值校验与保留前缀，统一收进机制稿 §13「历史机制（已退役，不适用）」的新小节。

### 1.2 兼容读取

旧任务记录里的 `execution.human_decisions` 可能仍有 `debug-ruling-*` 条目。当前实现：

- `gates.debug_repeat_triggers()` 返回空集合；
- `tasks._apply_debug_inputs()` 不产生裁定，也不消费这些条目；
- `tasks.retrospective_evidence_problems()` 仍会只读核对这些旧条目的 `evidence_refs` 是否仍存在（唯一兼容读取）；
- `cli.py` 的帮助明示 `debug-ruling` 已退役，`task-check --decision` 不再接受该用法。

本批保留上述只读兼容路径，不删除 `retrospective_evidence_problems` 的旧条目核对：删除它会让既有任务在复盘门禁上少一项证据核对，属于判定面变化，需另立人裁；本批只在 §13.2 登记该读取，并在正文用一句“旧记录只读”指向它。

### 1.3 相邻过期引用

除机制稿正文外，下列位置仍把 `debug-ruling` 的裁定/倍数当当前机制，按同一事实同步：

| 位置 | 处理 |
|---|---|
| 机制稿 §0.1 两行契约登记 | 去掉“不含 debug-ruling 裁定条目”和“裁定转正”表述，改为诊断提醒 + 退役指针 |
| 机制稿 §3.5 check_history 段 | “双源合并”改为“三源合并”，并写明只服务诊断提醒 |
| 机制稿 §7.1 局部 id 字符集 | 保留前缀只留 `plan-q-`（代码 `RESERVED_HUMAN_POINT_PREFIXES` 已只含它） |
| 机制稿 §8.1 `debug_repeat_threshold` | 只描述诊断提醒与降级事实，删除严格倍数校验/裁定留痕 |
| 机制稿 §11.2 `task.retrospective-done` 两行 | 触发集合只留 rework/review_fail；删除裁定/倍数/转正/兜底裁定段 |
| 机制稿 §12.2 两行、§12.4 第 5 项 | 改为计数/诊断口径，不再写倍数与裁定 |
| `payload/protocol/thresholds.json` 的 consumer | 删除“裁定倍数校验仍严格拒绝” |
| `payload/lib/wflib/gates.py` 注释 | “双源合并、倍数与裁定”改为“计数合并、阈值” |
| `payload/lib/wflib/tasks.py` 旧读取处的注释/文档串 | 标明“旧记录只读兼容”，不改变行为 |
| `skills/wf-repair-loop/SKILL.md` 的归档门禁清单 | 删除“debug 未裁”（已无该门禁） |
| `wf-framework-implementation.md` 的输入通道表 | “声明与裁定”改为“声明（失败计数）”，落点只留 `execution.debug_declarations` |

`wf-framework-implementation.md` 顶部的退役提示与其余历史叙述保留；本批不改历史记录。

### 1.4 不做的事

- 不改 `debug_declarations` 的字段形状、写入入口或校验行为。
- 不改 `debug_pending`/`debug_pending_tolerant` 的计算与降级行为。
- 不改 `task.retrospective-done` 对 rework/review_fail 的判定。
- 不删除旧记录读取路径，不批量迁移历史任务记录。
- 不 bump wf 版本，不重建 `docs/workflows/wf-release/`。

## 2. 数据流

```text
check_history[].result=fail + commands[].status=failed
execution.verification_runs[].status=failed
execution.debug_declarations[].counted - dedupe_refs.length
        └── gates.merged_failures(task, verification_id)
                └── gates.debug_pending / debug_pending_tolerant
                        └── Check facts.debug_repeat / archive --draft facts.debug_repeat
                                └── 诊断提醒（不阻断、不触发复盘、不产生裁定）
```

复盘触发：

```text
rework_of 反向集合 + reviews 历史 result=fail
        └── gates.retrospective_triggers()
                └── task.retrospective-done 的 applies/P
```

旧 `debug-ruling-*` 条目：

```text
execution.human_decisions（旧记录）
        └── tasks.retrospective_evidence_problems() 只读核对 evidence_refs
                └── 复盘门禁的 unverifiable_debug_evidence 事实（不产生触发）
```

## 3. 取舍

| 取舍 | 选择 | 理由 |
|---|---|---|
| 旧 schema 删除还是移入 §13 | 移入 §13.2 | 旧任务记录仍可能存在；保留可读的历史解释，同时正文只讲当前语义 |
| 旧证据核对保留还是删除 | 保留，标为只读兼容 | 删除会改变复盘门禁的证据面，属判定变化；本批只做文档同步 |
| “双源”还是“三源” | 三源 | 实现自 2026-12-02 起已把 `verification_runs` 计入；文档滞后 |
| 是否加机械断言 | 加一条文档回归断言 | 防止正文再次出现“未标退役的 debug-ruling”，与 R2.2 的可验证性对齐 |
| 是否改设计稿/索引 | 不改 | 设计稿只出现 `debug_repeat_threshold` 的锚点例外，语义仍成立；索引无 debug 行 |

## 4. 回退

纯文档/注释/协议说明改动，按文件组回退即可；不触碰运行期记录格式，无数据迁移回退点。若文档断言引入误报，删除该断言并保留正文修正。
