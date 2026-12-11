# Implement — wf phase-b：提交一致性、三项减法与文档收敛

状态：规划稿（本文件只列执行顺序与验证，不执行）。基线：`1fd7b3fc chore(wf): release 0.0.62`。

> **开始条件**：用户明确批准本 planning summary 并说“开始执行”后，才运行
> `python3 ./.trellis/scripts/task.py start .trellis/tasks/12-11-wf-phase-b-reduction --allow-empty-context`
> 并改产品文件。当前只做规划，停在执行前。

## 0. 执行前检查（只读）

- [ ] `git status --short` 干净；当前任务目录之外无未提交改动。
- [ ] `python3 ./.trellis/scripts/get_context.py` 确认当前任务/分支。
- [ ] 记录基线：`git rev-parse HEAD`、`python3 scripts/validate-wf-docs.py`、`python3 scripts/validate-wf-design.py`、`./scripts/validate-skills.sh`、`python3 scripts/check-doc-refs.py`；若已有红，先记录“存量红”，不混入本任务。
- [ ] 全局 grep 退役概念当前引用：`project_id`、`interpreters.json`、`writer release`、`enable --new-session`、`WF_NOT_ENABLED`、`WF_IDENTITY_UNRESOLVED`；记录命中位置，供批次 C 清理。
- [ ] 确认 `--seen-*`、实例、Trellis、返工复盘不在本任务改动面；若发现实现必须触碰它们，停下回报，不自行扩大范围。

## 1. 批次 A（P0，先做）：归档提交一致性 + 共享路径归属 + stop 显式对象

> 批次 A 全绿前不进入批次 B。

### A1 归档 staged digest 与提交后事实

- [ ] `tasks.py` 新增 `staged_delivery_digest(root, paths)`：按 index（`git ls-files -s` + `git cat-file blob`）计算与 `fingerprint.content_digest` 同口径的摘要；删除/不存在记 missing。
- [ ] `_commit_paths` 在 `git add` 后、`git commit` 前计算 staged digest；返回 `content_digest`；`already_clean` 分支从 HEAD 内容计算。
- [ ] `cmd_archive` 预检时计算 `expected_digest`（只覆盖本次 `commit_paths`），与 `_commit_paths` 的 staged digest 比对；不一致时 `git reset -- <staging>` 并报 `WF_PERSISTENCE_FAILED`，facts 带 `expected/actual/paths` 与“重新 Check/让另一会话先提交”出口。
- [ ] `changes_persisted_fact(ctx, task, commit_result=None)`：有 `commit_result` 时按实际提交 paths 判持久化；新增 `post_commit_edits(root, committed_paths)` 事实，不再用 `scope.uncommitted_paths` 把提交后新编辑判失败。
- [ ] `archive` 主路径调用 `changes_persisted_fact(..., business_commit)`；重入/幂等分支保持可核。
- [ ] `archive_draft_summary`/`facts` 带 `post_commit_edits` 与 `staged_digest`（只在有提交结果时）；不新增未登记原因码；若新增码，同批 `codes.json`。
- [ ] 测试（新增/改写）：
  - 预检后修改交付文件 → 提交前拒绝，HEAD 不变；
  - 提交成功后修改同路径 → `post_commit_edits` 事实，不报 `WF_PERSISTENCE_FAILED`；
  - 已提交/幂等重入 → 不重复提交、不误报；
  - 删除/改名路径仍按现有 `git_literal` 处理。

### A2 共享路径归属证据

- [ ] `archive_draft` facts 增加 `delivery_evidence[]`：`path`、`diff_digest`、`preexisting`、`other_task_pending`、`other_task_approved`、`unattributed_new`；复用 `archive_overlap_shared` 与 review 的 diff 摘要计算，不新增算法。
- [ ] `archive_draft_summary` 在“提交 N 条路径”下逐条列 `shared/preexisting/unattributed`；不展开 diff 正文。
- [ ] `wf-finish` 的“收工前要自己判的四件事”改为五件，增加“归属”；`wf-continue` 的“交付面”加一句“`delivery_evidence` 是输入，不是判决”。
- [ ] 不新增归档阻断/单写者门禁；`shared_paths` 仍只作事实。
- [ ] 测试：两任务同路径时草稿列出对方 task id；排除后提交集合不含该路径；无 shared 时仍给 diff/preexisting。

### A3 `stop --draft`/`--preview` 显式对象

- [ ] `cli.cmd_stop` 的 `--draft`/`--preview` 分支不再用 `ctx.key()` 取 binding；无 `--task` 时 `WF_USAGE_INVALID`，facts 带 `status` 与带 `--task` 重跑出口。
- [ ] 带 `--task` 的 draft/preview 仍可用；正式 `stop_work` 不变。
- [ ] 测试：无 `--task` draft 拒绝；带 `--task` draft 预填正确；旧 binding 存在也不隐式选对象。

### A4 批次 A 验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
python3 scripts/validate-wf-docs.py
python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py
```

- [ ] 定向 runner 子集（归档/stop/check 相关）通过；记录实际命令与结果。
- [ ] 批次 A 未全绿：不进入批次 B；在任务记录写阻塞点。

## 2. 批次 B（P1）：C3 降为事实 + 处置枚举改名 + repo_rules 任务级授权

> 批次 B 全绿前不进入批次 C。

### B1 C3 报告保管降为事实

- [ ] `gates.final_gate_nonstep` 删除 C3 阻断分支；改为 facts `evidence_unavailable`（来自 `review.exiting_evidence`）。
- [ ] `repair_scope.conditions` 删除 `C3_no_unreleased_evidence` 或固定 true 并附 `evidence_unavailable`；`unverifiable` 仍作事实。
- [ ] `archive_draft_summary` 增加 `evidence_unavailable` 行；`wf-finish` 的未核实项段落说明“判定后报告文件丢失只作事实”。
- [ ] `wf-review-accept-unknown` 适用范围收窄为“判定时无法核实”；文档写清判定后丢失不走这里。
- [ ] 判定时报告不可读仍拒绝：`review-decide` 的 `material_state`/`report_input_problems` 不变。
- [ ] 测试：判定通过后删/改报告 → 归档不阻断、facts 有 `evidence_unavailable`；判定时删报告 → `WF_REVIEW_INVALID`；旧 C3 放行记录只读。

### B2 处置枚举改名

- [ ] `review.py` 新枚举：`resolved`（关闭，需修复证据）、`invalid`（关闭，误报/重分类）、`deferred`（不关闭）、`rejected`（不关闭）；旧 `accepted`→`resolved`、`amended`→`deferred`。
- [ ] `validate_dispositions`/`disposition_keys`/`open_findings`/`main_review_revision_problems` 按新值；`closed` 只收 `resolved|invalid`，`unclosed` 收 `deferred|rejected`。
- [ ] `wf help review-decide`、`wf-review-action`、`wf-repair-loop`、机制稿 K10/K4b、设计稿 §6.5 同步；旧值只在兼容读取处出现。
- [ ] 测试：新值关闭/不关闭；旧 `accepted`/`amended` 读取映射；help 枚举与校验同源；旧记录重判成立。

### B3 `repo_rules` 任务级路径授权

- [ ] `authorize.record_authorization`：`repo_rules` 不写 `content_digests`/`content_bound_patterns`；`delete` 保持。
- [ ] `authorize.covers`：`repo_rules` 只做路径覆盖（`declared_patterns` + `match_declared`），忽略旧内容摘要；`delete` 保持内容绑定。
- [ ] `repo_rule_paths` 与提交授权合并判据不变；任务内新增路径仍需新 record。
- [ ] `wf help authorize`、设计稿 K6、quick-reference、`wf-continue` 的规则文件段同步。
- [ ] 测试：同任务同路径二次编辑不重签；新增路径仍要确认；`delete` 内容变化仍失效；旧记录只读。

### B4 批次 B 验证

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
python3 scripts/validate-wf-docs.py
python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py
```

- [ ] 定向 review/authorize/gates 子集通过；记录实际结果。
- [ ] 批次 B 未全绿：不进入批次 C。

## 3. 批次 C（P2）：文档与指引收敛

### C1 排除失效说明与 §1.1 收紧

- [ ] `wf-continue:24` 改为“先按内容摘要判；内容未变时保持排除，即使 owner 结束；内容变化后才看 owner 是否仍覆盖”。
- [ ] 设计稿 §1.1 的“检测到变化”限定为“只有实质改变目标/验收/授权边界或需要承担残余风险时人确认；AI 判无影响时记录依据继续”。
- [ ] 不删除 `--seen-*` 留痕（D1）；不把 §1.1 改成与现有直连通道冲突的绝对句。

### C2 退役概念清理

- [ ] 设计稿 §8.2 的 `project_id` 验收行删除或改为“已退役，无当前验收面”；§5.3 的 `~/.wf/interpreters.json` 句删除/改历史附录。
- [ ] `wf-finish`/`check.py` 注释/`wf-continue` 中的 `writer release` 当前指引删除；历史解释移入 `round-history.md` 或附录。
- [ ] `enable --new-session` 若仍作为当前出口，改为 `status`/显式 `--task` 的当前出口；若只是历史说明，移入附录。
- [ ] 每处删除前 `rg` 全域；不删除仍被代码消费的字段/函数。

### C3 `lint report` 覆盖警告 + 日常/维护分页

- [ ] `lint_report` 在 `verdict == "pass"` 且 `gaps` 非空时 `ok=false`（或 warnings 非空并明确“不能单独产生 pass”）；`wf-review` 步骤 9 同步。
- [ ] `quick-reference` 拆“日常闭环”与“维护/罕见”：日常只留 `task-new/approve/start/check/review-*/task-knowledge/archive/stop/task-pause`；维护命令给 `wf help` 指针；不删除命令。
- [ ] 测试：lint 对空 axes + pass 报 warning/false-ok；带覆盖的 pass 仍 ok；quick-reference 链接可达。

### C4 批次 C 验证与收口

```bash
PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .
python3 scripts/validate-wf-docs.py
python3 scripts/validate-wf-design.py
./scripts/validate-skills.sh
python3 scripts/check-doc-refs.py
```

- [ ] `wf-framework-design.index.md` 按 gate 做词面/语义双向回扫；机制稿 §0.1 输入摘要更新（若实质修订）。
- [ ] `build-wf-release.py --verify` 只报告差异，不重建发行树；不 bump 版本。
- [ ] 任务记录写三批实际结果（通过/失败/未运行）、基线、命令与已知缺口。
- [ ] 提交与收尾等用户明确同意后再执行。

## 4. 风险与回滚点

| 批次 | 回滚点 | 风险 |
|---|---|---|
| A1 | `_commit_paths` 的 staged digest 检查可独立移除；`git reset` 只撤本次暂存 | 摘要口径与 Check 不一致会误拒；用同一 `fingerprint` 实现与正反例锁住 |
| A2 | `delivery_evidence` 只是 facts；删除不影响判定 | 人可能仍不看摘要；先观察，不升级门禁 |
| A3 | 恢复 binding 回退即可回滚 | 旧会话可能依赖隐式 draft；出口给 `--task` |
| B1 | 恢复 C3 阻断分支即可 | 误把“判定时不可读”也放行；用判定时测试锁住 |
| B2 | 旧值读取映射保留；可恢复旧枚举 | 旧记录重判语义变化；用 legacy fixture 锁住 |
| B3 | 恢复 `content_digests` 写入/核对即可 | 同路径二次编辑失去内容级审计；保留 record_log/提交授权 |
| C | 文档改动可逐文件回滚 | 误删仍有消费者的说明；删除前全局 grep，历史入附录 |

## 5. 执行顺序与停止点

1. 用户批准 planning summary 并明确“开始执行”。
2. 运行 `task.py start ... --allow-empty-context`。
3. 批次 A → 验证 → 批次 B → 验证 → 批次 C → 验证。
4. 任一批次失败：停在该批次，记录阻塞点；不跳批、不顺手改 D1–D4 范围。
5. 全部通过后：`trellis-check`、`trellis-update-spec`（如需要）、提交前向用户确认；不自行提交/归档。
