# 验证记录（r3）

基线：`96ea1b0a`（wf 0.0.32）。所有命令在本仓库根执行，解释器 `/softwares/python/bin/python3`。

## 1. 受影响单测（定向）

| 模块 | 结果 |
|---|---|
| `test_step_artifacts` | 11 passed（含新增 required/optional/resolved 三条） |
| `test_external_ai_evidence` | 11 passed（含「较新失败使旧通过失效」「失败后新通过被接受」） |
| `test_step_contract` | 26 passed（含 optional 无 skip 被拒、旧版本结果 pending、无 replan 的旧结果接受、replan 后阻断、结果写入 `result_plan_version`） |
| `test_r8_fixes` | 6 passed（含 Check 侧与批准侧同一 invocation 判据） |
| `test_step_acceptance` | 6 passed |
| `test_definition_closed_set` | 10 passed（含动作 `required=false` 缺 skip 被拒、动作 skip 可引用步骤级人判点） |
| `test_archive_draft_debug_projection` | 4 passed（含 `preexisting_in_scope` 与 `deferred_suggestions` 去重） |
| `test_definition` / `test_run_outputs` / `test_run_advance` / `test_run_create` / `test_creation_steps` / `test_archive_idempotency` | 全绿 |

## 2. 双模 repro

`instance-task-phases`（扩为同时验证 R1）：

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode green --only instance-task-phases
→ ok instance-task-phases [green]  REPRO_PASSED=1

... --mode red --only instance-task-phases
→ ok instance-task-phases [red]    REPRO_PASSED=1
```

green 面新增断言：任务正常归档但 `outputs[required]` 文件被删 → `run advance` 返回
`WF_DEPENDENCY_UNMET` 且 `missing[0].output == "artifact"`；补回文件后记 `satisfied`；
`run finish` 在产物再次被删时返回 `WF_SEMANTIC_DECISION` 并列出 `missing_required_outputs`。
red 面沿用既有注入（关掉实例写权分支），目标断言仍按预期变红。

注：实测环境里 `$HOME/.cache` 为只读，必须用 `WF_RESULTS_DIR` / `WF_TEST_RELEASE_CACHE`
指向可写目录；这是本机环境限制，不是本次改动引入的。

## 3. 全量单测

```
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'
→ Ran 1798 tests in 163.964s
→ FAILED (failures=1, skipped=45)
```

唯一失败：`test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`
（`import-error` 标记成功后未消失）。

**该失败与本轮改动无关**：在 `96ea1b0a` 的独立 worktree 上单独跑同一条用例，同样失败、
同样断言。本轮未修改 `payload/hooks/codex-session-identity.py`，也未修改该用例。
按「只修请求范围」原则只登记，不在本任务顺手修（`wflib.session.candidates()` 在该
合成环境下返回空 keys，hook 提前 `return 0` 因而不会删除标记；属既有缺陷）。

## 4. 设计期机检

```
/softwares/python/bin/python3 scripts/validate-wf-design.py
→ OK：设计 785 行 / charter 131 行；定义位点 51+7 个；索引表 146 行；消费点缺项 0；
  三率：定义命中 100% / 消费点命中 100% / 引用检查残差 2 行；七项检查 + 覆盖率断言通过
```

本轮同时更新了机制稿 §0.1 的两项输入摘要（design / index）与索引 133 行（写权交接的
`§1.1` 词面候选与语义消费点）。

## 5. 范围核对

- 未改 `docs/workflows/wf-release/`（发行树）、未 bump 版本、未改 `README.md` 目标版本。
- 未改 `dev-manifest.json`（无新增 payload 文件）。
- 未提交、未推送、未归档。

## 6. 未做（与本轮结论一致）

- 未新增 `review-restart` / `review-reauthorize` / `reopen-reviewed` 入口。
- 未改 `expand` 的内容摘要绑定、`stop` 单向处置、会话轮换与交接 UX、审查材料日志范围。
- `test_w3_session_identity` 的既有失败单列在此，未修。

---

# 第二轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive`（新增） | 7 passed（缺产物被归档预检拦、补回后放行、可选产物不阻断、无实例不检查、已终态不阻断） |
| `test_main_review_draft_axes`（新增） | 2 passed（`report_axes` 按槽位投影；`reliance`/各轴结论仍留空） |
| `test_step_artifacts` | 16 passed（新增实例产物根解析、跨实例不共用、遗留文件不冒充、无 run_id 不回退项目根、`{step}` 展开） |
| `test_definition` | 22 passed（新增相对片段被接受、共享位置被拒、占位符受限） |
| `test_external_ai_evidence` | 14 passed（新增旧锚点被拒、草稿与判定同源、草稿取最新通过） |
| `test_step_contract` | 27 passed（新增 waived 仍需 skip 判点、非 skip 判点随略过移除） |
| `test_r8_fixes` | 6 passed（Check 侧与批准侧同一 invocation/cwd 判据） |
| `test_check_logs_materialization` | 6 passed（新增 `failing_runs` 摘要、无失败时不出该键、失败日志正文不进材料目录） |
| `test_states_contract` | 9 passed（新增实例绑定下的 next 文案四种情形） |
| 其余受影响模块（step_acceptance / definition_closed_set / run_outputs / archive_draft_debug_projection） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'
→ Ran 1825 tests in 156.271s
→ FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`，
已在 `96ea1b0a` 的独立 worktree 上确认同样失败（既有缺陷，未修）。

## 4. 设计期机检

```
/softwares/python/bin/python3 scripts/validate-wf-design.py
→ OK：七项检查 + 覆盖率断言通过（定义命中 100% / 消费点 100% / 消费点缺项 0）
```

## 5. 外部日志缺口（本轮仍存在）

- 会话 jsonl 可读；`/tmp/traffic_monitor_*.md`、`/tmp/wf-find-a|b.md`、zcode 日志不存在。
- 第二轮审查结论按用户粘贴的文本复核，未再读原始会话（与第一轮证据同一批）。

---

# 第三轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 12 passed（新增产物路径解析、记录组完整性：记录/快照/产物、准备记录不计入） |
| `test_step_contract` | 28 passed（新增契约 `outputs` 与实例落点展开） |
| `test_check_logs_materialization` | 7 passed（新增 `evidence_ref` 越界不读、摘要留空） |
| 其余受影响模块（step_artifacts / external_ai_evidence / main_review_draft_axes / definition / states_contract 等） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
/softwares/python/bin/python3 -m unittest discover -s scripts/tests/wf_runtime -p 'test_*.py'
→ Ran 1832 tests in 162.772s
→ FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同样失败，非本轮引入）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿/索引摘要同批刷新。

## 5. 说明

- 第三轮新增码 `WF_OUTPUT_MISSING` 已登记 `protocol/codes.json`、机制稿码表、`wf-continue` 的实例路由。
- `run finish` 的记录组要求仅覆盖「记录 + 快照 + 产物」，准备记录不计入（repro 实测修正）。
- 审查材料 `failing_runs` 的 `evidence_ref` 读取加了项目边界判据；越界只留空摘要。

---

# 第四轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 14 passed（新增 `run finish --draft` 记录组、launch 可读面含声明产物） |
| `test_step_artifacts` | 18 passed（新增 prior_step 缺协议块阻断、带块放行） |
| `test_cli_exit_accuracy` | 7 passed（finish 无 preview 的出口仍指向 `run terminate --preview`，并补 draft） |
| 其余受影响模块（review5/review_input_exits/readiness/help_domains/step_contract 等） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

期间 repro 抓住 `run finish --draft` 的 `records` 变量遮蔽（非 draft 路径会 `UnboundLocalError`），已修并复跑。

## 3. 全量单测

```
Ran 1836 tests in 158.276s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

---

# 第五轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 15 passed（新增记录组文件消失、`run finish --draft` 六字段骨架） |
| `test_step_contract` | 30 passed（新增动作 inputs/outputs 随契约、skip 答复 no 阻断 waived） |
| `test_states_contract` | 12 passed（新增暂停→resume、persist_pending→finish、已批准→start） |
| `test_spec_budget` | 7 passed（新增具体路径命中不被宽 glob 推迟） |
| `test_review_input_exits` | 4 passed（新增 readable_scope/exclusions 整键替换） |
| 其余受影响模块（definition / scope / help_domains / cli_exit_accuracy） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1845 tests in 161.916s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

## 5. 说明

- `protocol/project_data.json` 新增 `.wf/workflow-runs/`、`.wf/preparations/`；设计稿 §4.2 同步登记“实例步骤产物”为固定职责授权。
- 记录组固定的三条路径（首次无授权、提交失败回退、正常重入）都保留 `closing.record_group`。

---

# 第六轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 19 passed（新增结案方式绑定、产物摘要记录、合法替代来源解析） |
| `test_step_contract` | 33 passed（新增动作依赖：pending/waived 上游 + done 下游阻断） |
| `test_spec_budget` | 7 passed（具体路径命中开工前要求策展） |
| 其余受影响模块（review5 / states / definition / scope / help_domains） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1852 tests in 163.143s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

## 5. 说明

- `closing.mode` 绑定续做命令；`closing.record_group` 固定记录组；两者都在首次结案时落盘。
- 产物摘要随 satisfied 记录；收尾比对摘要，替换后的产物不能作为最终提交。
- `review_environment` 只核声明的 reviewer CLI，不再因实施 CLI 不在名单里误报。

---

# 第七轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 20 passed（新增结案期禁止 advance、来源替代） |
| `test_step_contract` | 33 passed（skip 判点选项/动作依赖） |
| `test_spec_budget` | 8 passed（一具体命中不掩盖另一条；`--none` 不能覆盖具体命中） |
| `test_plan_progress_digest`（新增） | 3 passed（勾选不改变摘要、正文改变摘要、其他产物保持原始字节） |
| 其余受影响模块（step_artifacts / states / definition / review / help） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1857 tests in 158.244s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

## 5. 行为变化与兼容

- `--none` + 具体路径命中不再放行（原用例期望已更新）。
- `implement.md` 进度勾选不改变 `plan_version`；正文变化仍改变。
- 既有 Check 无 `step_artifact_digests` 时，推进退回当前字节摘要（旧记录兼容）。

---

# 第八轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 23 passed（新增缺件时不写 done/不提交、结案期任务写权冻结） |
| `test_step_contract` | 33 passed（动作依赖/替代） |
| `test_spec_budget` | 8 passed（具体命中必须策展/读全） |
| `test_plan_progress_digest` | 3 passed |
| 其余受影响模块（definition / step_artifacts / states / review / help） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1860 tests in 157.450s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

---

# 第九轮（外部审查 a/b 两组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 23 passed（新增“首次无授权 → 产物丢失 → 补授权重入”不写 done；人判答复按实例绑定） |
| `test_step_contract` | 33 passed |
| `test_spec_budget` | 8 passed |
| 其余受影响模块（definition / step_artifacts / states / review / help） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1860 tests in 162.468s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。

## 5. 行为变化

- `run advance --decision` 的答复必须绑定本实例（subject 含实例 id 或 object_digest=定义摘要）；旧决定文件只按步骤 id 匹配时不再被接受。
- 可略动作的输入缺失不再阻止下游任务创建。

---

# 第十轮（外部审查 a 组）验证

## 1. 定向单测

| 模块 | 结果 |
|---|---|
| `test_required_output_before_archive` | 28 passed（新增提交失败保留记录组、定义摘要不绑定实例、run:<id> 绑定） |
| `test_step_contract` | 34 passed（新增同名动作产物按步骤定位） |
| 其余受影响模块（definition / spec / states / review / help） | 全绿 |

## 2. 双模 repro

```
TMPDIR=/tmp WF_RESULTS_DIR=/tmp/wf-test-results WF_TEST_RELEASE_CACHE=/tmp/wf-test-release \
  bash scripts/tests/wf_runtime/full/repro/run.sh --mode both --only instance-task-phases
→ ok instance-task-phases [both]   REPRO_PASSED=1
```

## 3. 全量单测

```
Ran 1866 tests in 162.557s
FAILED (failures=1, skipped=45)
```

唯一失败仍是 `test_w3_session_identity.HookScriptTest.test_hook_writes_mapping_and_selfheals`（基线同失败）。

## 4. 设计期机检

`validate-wf-design.py` 七项检查 + 覆盖率断言通过；设计稿输入摘要同批刷新。
