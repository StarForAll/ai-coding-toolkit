# Design — wf phase-b：提交一致性、三项减法与文档收敛

状态：规划稿（只做技术设计，不执行实现）。基线：`1fd7b3fc chore(wf): release 0.0.62`。

## 1. 边界与不变量

1. **不重开 Phase A 的 1–3**：保留 `--seen-*` 人签直连通道、实例子系统、Trellis 任何 `.trellis/` 阻断；本设计不为它们做任何“顺手”改动。
2. **不削减 charter T4**：复杂任务审查、必要验证、人签完成门禁、异常终态、恢复、知识回流保持；本任务只把“报告文件保管”从完成条件降为事实，把“处置枚举”改成可读语义。
3. **不新增层级/状态机/单写者锁**：所有改动落在既有入口、记录字段、验证器与文档。
4. **同一判定一处实现**：归档内容摘要、C3 事实、处置关闭、repo_rules 覆盖、路径归属证据都只保留一个函数/口径，调用点转发。
5. **机制算出的字段由机制填**：新增的路径摘要/状态事实由入口预填，不要求人/AI 手抄。

## 2. 改动地图

| 面 | 文件/函数（现状） | 改动类型 |
|---|---|---|
| 归档内容一致性 | `tasks.py::_commit_paths`、`cmd_archive`、`changes_persisted_fact`、`_archive_state`、`scope.uncommitted_paths` | 新增 staged digest；提交后按 blob 判持久化；新编辑报事实 |
| 共享路径归属 | `tasks.py::archive_draft_summary`、`archive_overlap_shared`、`scope.classify_candidates`；`wf-finish`、`wf-continue` | 增加逐路径证据事实；skill 增加第五项判断；不新增门禁 |
| stop 显式对象 | `cli.py::cmd_stop`（`--draft`/`--preview` 的 binding 回退） | `--draft`/`--preview` 也要求显式 `--task` |
| C3 降为事实 | `gates.py::final_gate_nonstep`、`review.py::exiting_evidence`、`repair_scope`、`archive_draft_summary` | 移除归档阻断；保留 `unverifiable` 事实；判定时仍拒绝不可读报告 |
| 处置枚举 | `review.py::open_findings`、`validate_dispositions`、`disposition_keys`、`main_review_revision_problems`；`wf help review-decide`、`wf-review-action`、`wf-repair-loop` | 新增 `resolved`/`invalid`/`deferred`；旧值读取映射 |
| repo_rules | `authorize.py::record_authorization`、`covers`、`repo_rule_paths`；`wf help authorize`、设计稿 K6、quick-reference | `repo_rules` 去内容绑定；`delete` 保留 |
| 文档/指引 | `wf-continue`、设计稿 §1.1、`quick-reference`、`lint_report`、`round-history`/附录 | 修正排除说明；收紧“检测到变化”；退役概念清理；lint 覆盖警告；日常/维护分页 |

## 3. 详细设计

### 3.1 归档提交内容一致性（R1）

**问题**

`archive_precheck` 在业务提交前跑 `final_gate_nonstep` 并记录 `state_before = _archive_state(ctx, task)`；随后释放项目锁、`git add`、`git commit`。预检与 `git add` 之间若另一会话改了交付路径，提交会带走未验证字节。提交后 `_archive_state` 变化会回退到完整 `final_gate`，可能在业务提交已产生后报错；`dirty` 里提交后新编辑的路径又被当成“未持久化”。

**设计**

新增共享函数（放在 `tasks.py`，供 `_commit_paths`/`cmd_archive`/`changes_persisted_fact` 调用）：

```python
def staged_delivery_digest(root, paths) -> str:
    """按 index（暂存区）内容计算与 fingerprint.content_digest 同口径的摘要。

    对每条路径：
    - 取 `git ls-files -s -- <literal>` 的 mode 与 blob；
    - 删除/不存在记 missing；
    - 用 `git cat-file blob <sha>` 读字节；
    - 复用 fingerprint 的 item 形状（path/exists/type/mode/digest）。
    """
```

`_commit_paths`：

1. 完成 `git add` 后、`git commit` 前，计算 `staged_digest = staged_delivery_digest(root, staging)`。
2. 调用方 `cmd_archive` 在预检时计算 `expected_digest = delivery_content_digest(ctx, task, commit_paths)`（与 Check 的 `content_digest` 同口径，仅覆盖本次提交路径）。
3. 若 `staged_digest != expected_digest`：`git reset -- <staging>`（只撤销本次暂存，不动其他索引内容），返回/抛出 `WF_PERSISTENCE_FAILED`，facts 带 `reason: "staged content changed after precheck"`、`paths`、`expected/actual`、出口“重新 Check 或让另一会话先提交”。
4. 若一致：`git commit`；返回 `{"committed": true, "paths": ..., "head": sha, "content_digest": staged_digest}`。
5. 幂等分支 `already_clean`：若 HEAD 已包含这些路径且 index 干净，返回 `content_digest` 由 HEAD 内容计算，供重入核对。

`changes_persisted_fact` 改为：

```python
def changes_persisted_fact(ctx, task, commit_result=None):
    pending = pending_delivery_paths(ctx, task)
    if not pending: ...
    if commit_result and commit_result.get("committed"):
        committed = set(commit_result.get("paths") or [])
        missing = [p for p in pending if p not in committed]
        if missing: return False, "WF_PERSISTENCE_FAILED", {...}
        # 不再用 scope.uncommitted_paths 判“失败”；提交后的工作树差异单独报
        return True, None, {"paths": sorted(committed),
                            "post_commit_edits": post_commit_edits(ctx, committed)}
```

`post_commit_edits(root, committed_paths)`：用 `scope.working_state` 对比 `git show HEAD:<path>` 的 blob 内容；只报事实，不判失败。

**边界**

- 只对本次 `commit_paths` 计算 staged digest；不要求目录移动/记录组提交也做同一核验（记录组不承载业务验收）。
- `git reset` 只撤销本次暂存的路径；若重置失败，报 `WF_PERSISTENCE_FAILED` 并保留现场，不手工删锁。
- 若 `git add` 阶段已经因路径不存在失败，仍走现有 `WF_PERSISTENCE_FAILED`，不进入 digest 比对。

### 3.2 共享文件归属证据（R2）

**问题**

`scope.classify_candidates` 的 `e` 桶只证明“命中批准触碰面且未提交”，不证明写者；`archive_overlap_shared` 只回显 `shared_paths`，`archive_draft_summary` 只对 `unattributed_new` 警告。人签时可能看不到“这条路径也属于另一个在途任务”。

**设计**

- `archive_draft` 的 facts 增加 `delivery_evidence`：

```json
{
  "path": "src/shared.ts",
  "diff_digest": "sha256:...",
  "in_scope": true,
  "preexisting": false,
  "other_task_pending": ["2026-...-task"],
  "other_task_approved": true,
  "unattributed_new": false
}
```

- `diff_digest` 取该路径相对任务基线/HEAD 的 diff 摘要（复用 review 材料的 `diff_digest` 计算，不新增算法）。
- `other_task_pending` 复用 `archive_overlap_shared` 的 `shared_paths` 来源；只作事实，不阻断。
- `archive_draft_summary` 在“提交 N 条路径”下逐条列 `path`、`shared`、`preexisting`、`unattributed`；不展开 diff 正文，只给摘要。
- `wf-finish` 的“收工前要自己判的四件事”改为五件，增加“归属”：逐路径判“我改的/不确定/别人的”；不确定交人；别人的走排除/对方处置。`wf-continue` 的“交付面”指引保留并加一句“归档草稿的 `delivery_evidence` 是输入，不是判决”。
- 不新增归档阻断：`shared_paths` 仍只作事实；只有人签提交集合里明确属他人且未处置时，入口按现有 `workspace_exclusion`/`stop` 出口给可执行动作。

**测试**

- 两任务同路径：A 的草稿 `delivery_evidence` 列出 B 的 task id 与 `other_task_pending`；A 仍可签，但摘要可见。
- 人签排除 B 的路径后，A 的提交集合不含它；排除按摘要绑定。
- 没有 `shared_paths` 时，`delivery_evidence` 仍给 `diff_digest` 与 `preexisting`。

### 3.3 `stop --draft` 显式对象（R3）

`cli.cmd_stop` 当前在 `--draft`/`--preview` 分支用 `ctx.key()` 取 binding；改为：

- 无显式 `--task` 时，`--draft` 直接 `WF_USAGE_INVALID`，facts 带 `status` 与“带 `--task <id>` 重跑”；
- `--preview` 仍可只读，但必须显式 `--task`；不再从 binding 推断对象；
- 正式 `stop_work` 已要求 `--task`（2026-12-08 收口），保持。

### 3.4 C3 报告保管降为事实（R4）

**判定时**（不变）：

- `review-decide` 仍要求本轮报告可读、结构/锚点/摘要有效；不可读报告不能产生结论。
- `open_findings` 对不可读报告仍返回 `unavailable`；主会话不能把未知 findings 当已关闭。

**判定后**（改变）：

- `gates.final_gate_nonstep` 删除 C3 阻断分支；改为在返回 facts 中加 `evidence_unavailable`（来自 `review.exiting_evidence`）。
- `repair_scope.conditions` 删除 `C3_no_unreleased_evidence`，或固定为 `true` 并附 `evidence_unavailable` 说明；`unverifiable` 仍作为事实列出。
- `archive_draft_summary` 增加 `evidence_unavailable` 行，提醒人“判定后报告文件已不可核，verdict 仍按记录成立”。
- `review-accept-unknown` 的适用范围收窄为“判定时无法核实、需人放行”，文档写清“判定后文件丢失不走这里”。

**兼容**

- 旧任务记录里的 `review_acceptances`/`unverifiable` 只读保留；不再作为归档条件。
- `WF_REVIEW_INVALID` 的 `unverifiable_evidence` 分支删除或改为事实码；若保留码，`codes.json` 的 exit 改成“报告缺失只作事实，不阻断归档”。

### 3.5 处置枚举改名（R5）

**现状**

`validate_dispositions` 只接受 `accepted|rejected|amended`；`open_findings` 只把 `accepted` 计入 `closed`；`accepted` 同时承载“已修复”和“误报”两种语义。

**新枚举**

| 新值 | 关闭 | 语义 | 证据 |
|---|---|---|---|
| `resolved` | 是 | 问题成立且已修复/已核实 | 需要 `verified` + `v:`/`p:`/`d:` |
| `invalid` | 是 | 误报/重分类 | 需要 `disputed` + 理由；不需要修复证据 |
| `deferred` | 否 | 本轮不处理，留待后续 | 理由 |
| `rejected` | 否 | 驳回该处置，不关闭 | 理由（保留现有语义） |

**兼容映射**

- 读：`accepted` → `resolved`；`amended` → `deferred`；`rejected` 不变。
- 写：只写新值；`validate_dispositions` 同时接受旧值以读旧文件，但 `canonical` 归一后按新值处理。
- `open_findings`：`closed` 只收 `resolved`/`invalid`；`unclosed` 收 `deferred`/`rejected`；`accepted` 旧记录映射为 `resolved`。
- `main_review_revision_problems` 的 `accepted` 参数改名为 `closed`；内部按 `resolved|invalid` 计算。
- `wf help review-decide` 的取值域、`wf-review-action` 的“误报也写 accepted”改为“误报写 `invalid`”；`wf-repair-loop` 的关闭证据段落同步。
- 机制稿 K10/K4b、设计稿 §6.5 的 disposition 描述同步。

**测试**

- 新值 `resolved`/`invalid` 关闭；`deferred`/`rejected` 不关闭。
- 旧 `accepted` 读取为 `resolved`，旧 `amended` 读取为 `deferred`；旧记录重判仍成立。
- help 的枚举与 `decisions.py`/review 校验同源；`test_help_contract` 覆盖。

### 3.6 `repo_rules` 任务级路径授权（R6）

**现状**

`record_authorization` 对 `repo_rules`/`delete` 写 `content_digests` 与 `content_bound_patterns`；`covers` 对 `repo_rules`/`delete` 按内容摘要核对，同路径改动即失效。

**设计**

- `record_authorization`：`action == "repo_rules"` 时不再写 `content_digests`/`content_bound_patterns`；`delete` 保持。
- `covers`：
  - `action == "repo_rules"`：只做路径覆盖（`declared_patterns` + `match_declared`），忽略 `content_digests`；旧记录里的字段不参与。
  - `action == "delete"`：保持现有内容绑定与删除例外。
- `repo_rule_paths` 与提交授权合并判据不变：已被同一份提交授权精确路径覆盖的规则文件不单列。
- 任务内新增路径仍需新 `authorize record`（路径集合变化）；同一路径再次编辑不重签。
- 旧记录只读兼容：若旧 `repo_rules` 记录有 `content_digests`，不因内容变化失效；`record_log` 仍保留每次确认。

**测试**

- 同一任务改 `pyproject.toml` 两次：第一次 record 后第二次不再要求重签。
- 新增 `package.json` 路径：未在授权内，仍要求 `authorize record`。
- `delete` 同路径改动仍失效（内容绑定保留）。
- 旧 `repo_rules` 记录带 `content_digests`：内容变化仍按路径覆盖。

### 3.7 文档与指引收敛（R7）

- `wf-continue` 排除说明：改为“先按内容摘要判；内容未变时保持排除，即使 owner 结束；内容变化后才看 owner 是否仍覆盖”。与 `scope.exclusion_states` 的实现一致。
- 设计稿 §1.1：把“检测到变化 ≠ 改变承诺”后面的“并在同一批准/收工决定里由人确认”限定为“只有实质改变目标/验收/授权边界或需要承担残余风险时”。不删除“人确认”本身，避免与 D1 的 `--seen-*` 留痕冲突。
- 退役概念清理：先全局 `rg` 找当前语义引用；把历史解释移入 `docs/workflows/wf/analysis/round-history.md` 或设计稿附录，不在 skill 主路径保留“已退役”长段。至少清理：`project_id` 验收行（设计稿 §8.2:817）、`~/.wf/interpreters.json`（§5.3:429）、`writer release` 当前指引（check.py 注释/`wf-finish`）、`enable --new-session`（若仍被当前 skill 当出口）。
- `lint_report`：当 `verdict == "pass"` 且 `gaps` 非空时，`ok` 置 false（或 `warnings` 非空并明确“不能单独产生 pass”）；`wf-review` 的步骤 9 说明“lint 绿不等于判定绿”。
- quick-reference：拆成“日常闭环”与“维护/罕见”两页或两段；日常页只留 `task-new/approve/start/check/review-*/task-knowledge/archive/stop/task-pause`，维护命令用 `wf help` 指针。不删除命令。

## 4. 兼容与迁移

- 记录 schema：不新增顶层字段；`delivery_evidence`/`post_commit_edits`/`evidence_unavailable` 作为 facts 投影，不落任务记录为判定字段（若需要落盘，按机制稿字段表登记为只读信息字段）。
- 旧 disposition 值：读取映射，不批量迁移；新写入只写新值。
- 旧 `repo_rules` 授权：内容摘要字段只读忽略；`record_log` 保留。
- 旧 C3 放行记录：保留为历史事实；不再作为归档条件。
- 发行清单：若新增原因码/字段，`dev-manifest.json`、`codes.json`、机制稿字段表、`states.json` 同批；不重建发行树。

## 5. 回滚与风险

- 每批独立可回滚：批次 A 的 staged digest 失败时只 `git reset` 本次暂存，不触碰工作树内容；批次 B 的枚举改名保留旧值读取；C3 降级保留 `unverifiable` 事实，可随时恢复阻断。
- 最大风险是 C3 降级被误解为“所有不可核实都放行”：用 `review-decide` 的判定时拒绝 + 归档 facts 的双正反例锁住。
- 第二大风险是 `repo_rules` 去内容绑定削弱“确认后又被改”的审计：保留 `record_log`、提交授权、`repo_rule_paths` 合并判据，并在 `wf-finish` 的归属判断中看到规则文件路径。
- 文档清理误删消费者：每处删除前 `rg` 全域；历史移入 `round-history.md`，不直接删除证据。
