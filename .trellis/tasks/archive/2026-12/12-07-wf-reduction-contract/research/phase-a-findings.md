# 阶段 A 证据摘录（wf 减法与契约收敛）

> 基线：源树 `docs/workflows/wf/`（0.0.46）、设计稿/机制稿/实现稿、目标项目 `~/projects/personal/traffic_monitor`（实际 0.0.7）、四份 2026-11-08 traffic_monitor 会话导出。
> 证据缺口：`/tmp/wf-find-a.md`、`/tmp/wf-find-b.md`、`~/.zcode/cli/log/zcode-2026-11-08.jsonl` 不存在；仓库台账已登记同一缺口（`docs/workflows/wf/analysis/dogfood-second-audit-dispositions.md:6-8,128-130`）。本任务不把两份 agent 报告当权威结论，只作线索。

## 1. 日志问题：已修 / 仍在

| 日志现象 | 当前状态 | 决定性证据 |
|---|---|---|
| 旧会话绑定已归档任务，`task-new` 被拒，要求另开终端（tm2/tm3） | 已修 | 设计稿 §1.3 允许任何时候 `task-new`/`bind`（`wf-framework-design.md:166`）；`wf-start/SKILL.md:27-31` 把“已终态”写成最常见换对象场景。 |
| `task-approve` 缺 generation、`approve-light` 不被接受（tm1） | 已修 | 会话写权/代次退役（设计稿 :12）；批准 choice 收敛为 `approve`（`decisions.py:25-27`）。 |
| PRD 只修 JSON 转义，批准摘要失配（tm1） | 部分仍在 | `--normalize-equivalent` 能归一 JSON 块（`tasks.py:3315-3336`），但错误出口未先提示该通道。 |
| `task-check` 缺双轴内部审查 notes（tm1） | 仍在 | `check.py:3439-3442`、`:2497-2519`。 |
| `archive` 决定缺 `object_digest`（tm1） | 已缓解 | 规定先 `archive --draft` 取草稿（`wf-finish/SKILL.md:58-61`；台账 B-F10）。 |
| `writer release` 无效（tm1） | 已修 | 会话写权退役（`wf-start/SKILL.md:51-55`）。 |
| 单 reviewer 被拒、`WF_REVIEW_INVALID / single-provider`（tm4） | 部分仍在 | 默认仍拒，需人签 `--single-reviewer-acceptance`（`review.py:5599-5641`）。 |
| 五轴写成 `"pass：说明"` 被拒；状态行/文件名导致报告无法识别（tm4） | 部分仍在 | `derive_verdict` 要求五轴精确枚举（`review.py:1008-1046`）；`wf-review/SKILL.md:34-60` 规定状态行与协议块。 |
| `scope-exceptions` 被计为未覆盖、整轮 fail（tm4） | 已修 | `review.py:4698` 明确缺口只由 `axes: uncovered` 承载。 |
| 两轮上限 + `task-rework` 未交付，任务死锁（tm4） | 已修 | 轮次不设上限（`review.py:3014-3017`）；`task-rework` 已实现（`cli.py:4129,4878-4882`）。 |
| `review-restart` 只支持失败重开（tm4） | 已消失 | 当前命令表无该命令；仅旧证据 diff 留有历史痕迹。 |
| `.unipi/`、根 `.gitignore` 被当成其他任务改动（tm4） | 已修 | 无关外来未提交默认忽略（设计稿 §4.2:275）；开工后新路径只作 `unattributed_new`。 |
| `archive` 提交清单含未生成目录（tm4） | 已修 | `--draft` 规定动作（台账 B-F10）。 |
| `wf.py --help` 失败（tm4） | 已修 | `--help`/`-h` 别名到 `help`（台账 N-1）。 |
| `enable` 需写 `.wf/`，用户禁写时只能停（tm2） | 设计上仍在 | `wf-start/SKILL.md:18,100-112`。 |

## 2. 当前仍在的问题（按阶段 A 判定）

### P1
1. **会话身份/启用/绑定机器**：`session.py` 581 行、`identity_store.py` 332 行、CLI 接线、Codex hook；`session-flow.md:37` 要求 `enable` 与后续命令同一 OS 会话；四处 skill 各留一份并行/绑定摘要。收益只是默认指针；显式 `--task` 可替代。
2. **审查协议形制过重**：设计稿 §6.5:586-596 的长段；`review.py` 6172 行；10 轮台账修 `review-status` 边缘态；tm4 的 4.5 小时/8 轮。机械核心只有三条：异种 reviewer、报告锚定当前 Check、blocking 未关闭不得 pass。
3. **规范文档漂移**：设计稿 :12 全局“退役提示”，但 §1.2:142、§5.2:383、§5.3:404、§5.4:414、§4.4:324 仍写写权/代次/writer。规范面自相矛盾，违反文档自己的维护协议（:26）。

### P2
4. **spec 读取留痕门禁**：`check.py:2173-2183`、`tasks.py:1594-1613`；机制只能证明调用了 `wf spec`，不能证明读过；换会话/压缩后不跨会话。
5. **内部双轴审查对所有任务必填**：`check.py:3439-3442`；轻量任务也要单独文件。
6. **K6 规则文件重复确认**：`repo_rules.json` 含 `.gitignore`/`pyproject.toml` 等；已批准面内仍要 `authorize record choice=repo_rules`（`tasks.py:7236-7244,7878-7886`；`wf-continue/SKILL.md:60-64`）。
7. **目录型 `input_refs` 假绿**：`check.py:180-247` 接受目录；`records.py:65-81` 对目录返回常量 `unreadable`，目录内容变化不改变锚点。
8. **草稿示例共用 `.wf/.runtime/approve.json` / `finish.json`**：`quick-reference.md:27,35`；`tasks.py:9600-9670` 默认不覆盖，`--force` 会覆盖。
9. **过时指引 `--include-preexisting`**：`wf-continue/SKILL.md:20` 说 replan 后要接手自己的交付；实现已保留首次开工快照（`tasks.py:4904-4918`）。
10. **审查报告格式门槛**：状态行 400 字符、五轴精确枚举、`read-scope`/`excluded-scope` schema；外部 CLI 容易返工。

### P3
11. 旧 `handover` 抢占 `status` 的 `next`（`cli.py:1164-1170`）。
12. `identity_path` 死键仍参与校验（`thresholds.json:11-22`、`config.py:94`）。
13. `.wf-lock` 只创建不删除 + 人工清理（`lock.py:1-10`、`uninstall.py:526`）。
14. 维护写者 state/generation/holder 协议（设计稿 §4.4:324-326；install/repair/uninstall 各自实现）。
15. 验证超时只能全局配（`thresholds.json:76-82`、`check.py:751-766`）。
16. Trellis 残留块无条件阻断（`cli.py:1806-1834`；`trellis_disabled_confirmed` 只影响 `applicable` 分支）。

## 3. 两个审查 agent 结论的复核

- Agent 1 成立/部分成立：并行身份、共享草稿路径、目录 `input_refs`、Trellis 残留、旧 handover、status 双跑、`verify resolve` 双签、`--include-preexisting` 过时；**不成立**：`task-new` 旧归档守卫是记录完整性守卫，不是旧对象泄漏；复杂度 unknown→complex 的保守默认可以保留。
- Agent 2 成立/部分成立：writer/维护协议、锁生命周期、身份机器、审查治理化、K6 仪式、spec 读取、`identity_path`、reviewer schema、facts 上下文税、文档维护税；**不成立**：`__pycache__`/`analysis/evidence/*.tar.gz` 并未入库（`git ls-files` 为 0，tar.gz 被父级 `.gitignore` 忽略）；验证超时是部分成立。
- 两份 agent 都未强调的约束：设计稿 charter T2 把“会话绑定”列为能力项，删除/替换需 T7.3 人审；charter T4 的复杂任务审查不可削减，只能做等效简化。
