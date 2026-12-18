# 技术设计：wf 有边界修正一轮

## 1. 范围与批次边界

本轮只做三类目标：消除错误的产品责任（P1/P7）、合并同一事实的重复判定（P2/P4/P5/P6）、降低实际使用成本（P3/P8/P9）。不新增机制，不改 `write_scope` 的实际核验，不改变验收矩阵中 J02/J08/N03/R01/V01/V02/V07 保护的控制。

建议按四个可独立验证的批次推进：

| 批次 | 内容 | 主要文件 |
|---|---|---|
| A | P1 + P7：发行资产与作者工具边界 | `payload/bin/repair.py`、`payload/bin/uninstall.py`、`payload/install.py`、`payload/lib/wflib/gates.py`、`scripts/build-wf-release.py`、`scripts/wf_release_common.py`、`scripts/wf-dev-deploy.py`、相关测试 |
| B | P2 + P3 + P4：判定一致性与可观察性 | `payload/lib/wflib/review.py`、`tasks.py`、`spec.py`（若抽公共判定）、`repair.py`、`scope.py`、`runs.py`、相关测试 |
| C | P5 + P6：死码与退役语义收尾 | `payload/lib/wflib/runs.py`、`review.py`、`install.py`、`tasks.py`、`projection.py`、`lock.py`（只保留）、相关测试 |
| D | P8 + P9：文档与交互 | `payload/workflows/*.md`、`skills/*/SKILL.md`、`payload/bin/*.py` 的确认助手、`review.py`/`cli.py` 的帮助与 next、相关测试 |

每批完成后都更新任务记录中的验证输出与 diff 复核；不在批间提交或推送。

## 2. P1：测试专用逻辑移出目标项目安装资产

### 2.1 当前事实

- `repair.py` 与 `uninstall.py` 都定义 `PARITY_PREVIEW`、`token_parity_check(nonce=None)`、`PreviewToken.issue(..., nonce=None)`，并在 `main()` 暴露 `--nonce`、`--token-parity-check`。
- `install.py` 同样暴露 `--nonce`/`--token-parity-check`，但属于 `release_only` 发行根入口。
- `scripts/build-wf-release.py::verify_token_parity` 通过子进程调用三份脚本的测试旗标做行为 parity；`verify_shared_blocks` 再做源文本块比对。
- `docs/workflows/wf-cli/wf_cli/main.py` 已拒绝 `--nonce`，形成分层不一致。

### 2.2 设计

1. 删除三份发行脚本中的测试专用旗标、`PARITY_PREVIEW`、`token_parity_check`，并去掉 `PreviewToken.issue` 的 `nonce` 参数；`PreviewToken` 仍以预览摘要派生 8 位指纹，`confirm/invalidate/revalidate` 行为不变。
2. 作者侧一致性校验改为：
   - 源文本/共享块比对：沿用并收紧 `verify_shared_blocks`，只比较各脚本实际存在且被真实入口使用的共享块（`PreviewToken`、`preview_confirmation`、维护标记块中活动函数、`_proc_start`）。
   - 行为一致性：`scripts/build-wf-release.py` 用 `importlib` 在作者机加载三份脚本模块，构造同一份确定性预览字典，比较 `PreviewToken.issue/confirm/invalidate/revalidate` 输出与 `preview_confirmation` 的非交互路径；不再通过发行脚本的测试旗标。
   - 发行资产内部内容检查：新增作者侧检查，读取 `wf-release.json` 的资产清单与源/临时构建文件，确认 (a) 每个资产摘要与实际字节一致，(b) 发行脚本正文不含 `--nonce`、`--token-parity-check`、`PARITY_PREVIEW`、`token_parity_check` 等测试专用符号，(c) 资产路径不是唯一判据。检查失败即 `BuildError`。
3. `docs/workflows/wf/README.md` §2/§4 与 `maintenance-flow.md` 同步：`--verify-token-parity` 现在是作者侧一致性校验，不再描述固定 `--nonce` 调用。
4. 测试改造：
   - `test_preview_fingerprint.py`：保留指纹派生/失效测试；把 `--token-parity-check` 子进程测试替换为真实预览流程测试（调用 `repair.py`/`uninstall.py` 的预览入口或模块函数，检查 8 位指纹、错误指纹拒绝、正确指纹通过）；增加「发行脚本不含测试专用符号」断言。
   - `test_repair_restore.py`：不再传 `--nonce`。先跑一次预览解析 `预览指纹：([0-9a-f]{8})`，再带 `--apply --preview-digest <fp>` 重跑；增加错误指纹拒绝与预览变化后失效的断言。

### 2.3 失败出口与边界

- 作者侧一致性校验失败：`BuildError`，指出差异块/差异字段；不自动改写发行脚本。
- 发行资产内部内容检查失败：`BuildError`，列出资产路径与命中符号；不把测试旗标重新加回脚本。
- 保持 `preview_confirmation` 与 `PreviewToken` 的真实维护行为不变；`--preview-digest` 仍是非交互确认通道。

## 3. P2：规则摘要单一判定

### 3.1 当前事实

- `tasks.py::curation_entries_for_paths` 同时写 `digest`（整文件）与 `substantive_digest`（规则实质摘要）。
- 开工侧 `tasks.py` 的策展核对优先 `substantive_digest`，缺失时才回退整文件 `digest`。
- `review.py::curation_changed` 只接收 `before`（来自 `task["curation"][].digest`）并与当前规则/整文件摘要比较；`assertion_index` 取的是整文件 `digest`，没有优先 `substantive_digest`。因此仅排版变化时审查侧会误判「本任务改过」。

### 3.2 设计

在 `payload/lib/wflib/spec.py`（或现有规则摘要工具所在模块）提供唯一判定函数，例如：

```text
curation_digest_state(entry, info, file_digest)
  -> {recorded_kind: "substantive"|"file", changed: bool, ...}
```

规则：

1. 若策展条目有非空 `substantive_digest`：记录值取它，当前值取 `spec_mod.rule_digest(info["metadata"])`；相等即未变。
2. 否则：记录值取 `entry["digest"]`，当前值取整文件 `file_digest`；相等即未变。
3. 两处消费点共用该函数：
   - 开工侧 `tasks.py` 的策展核对（保留现有 reason 文案与失败出口）；
   - 审查侧 `review.py::curation_changed`/`assertion_index`（`changed` 记录同时保留记录摘要、当前摘要与当前文件摘要，供 facts 说明）。
4. 删除审查侧只读 `entry.get("digest")` 的旧路径，避免两份语义。

### 3.3 测试

新增跨阶段一致性测试：构造同一规则文件，先登记策展（写入 `digest` 与 `substantive_digest`），只改排版/空白后：
- 开工侧策展核对结论为「未变」；
- Check 侧规则覆盖/策展结论与开工一致；
- 审查侧 `assertion_index` 的 `changed` 不包含该规则，且 `curation_changed` 返回未变。
再补反例：改规则实质内容后三处均判「变」。

## 4. P3：维护预览 JSON 输出

### 4.1 复现

修复前在临时项目构造一条损坏记录与来源文件，运行：

```bash
python3 docs/workflows/wf/payload/bin/repair.py --project <tmp> --restore <rel> --from <src> --json
```

预期复现 `TypeError: Object of type function is not JSON serializable`（`__fresh__` lambda 进入 `preview`）。普通 `repair.py --project <tmp> --json` 预期在 JSON 前混入预览文本。

### 4.2 设计

1. 在 `repair.py` 增加纯函数 `_preview_facts(preview)`：返回剥离 `__` 前缀键后的可序列化副本；`_repair_token_flow` 的 `ok(...)` facts 使用该副本，`__fresh__` 只作为内部重算钩子，不进入输出。
2. JSON 模式：
   - `_repair_token_flow` 在 `json_mode=True` 时不写人类可读预览行，直接由 `ok`/`blocker` 输出单一 JSON。
   - `main()` 普通预览分支在 `args.json` 时不写 `wf 受控修复预览...` 文本行；非 JSON 模式保持现有文本。
3. 非 JSON 模式仍显示摘要、指纹、确认提示；应用路径仍重算预览并比对摘要。
4. 测试：新增/扩展 `test_repair_restore.py` 或独立测试，直接解析 `--json` stdout 为 JSON；断言记录恢复预览与普通预览均无前置文本、无 `__fresh__`、错误指纹/缺失确认返回结构化 blocker。

## 5. P4：日常范围检查只扫活动区

### 5.1 设计

- `scope.py::cross_task_conflicts` 改为调用 `tasks_mod.iter_tasks(root, include_archived=False)`；`_iter_task_records` 若仅此一处使用则同步改为活动区口径，或删除包装直接调用。
- 保留返工谱系闭包：当前任务 `rework_of` 祖先链需要时仍通过 `tasks_mod.load_task(root, ancestor)` 按需解析；归档祖先不会在首轮全量扫描中被读入。
- 确认 `iter_tasks(include_archived=False)` 只扫 `.wf/tasks/` 活动区，不解析 `.wf/tasks/archive/`；被引用归档成员的按需解析路径仍可用。
- `runs.py::_content_identity_problems`：先算 `head_id`/`worktree_id`，若 `recorded_blob` 已匹配则直接 `continue`；仅在需要整文件摘要回退时再算 `head_digest`/`current`。保持所有拒绝分支与 facts 字段不变。
- 基准：在临时项目生成活动任务与大量归档任务记录（例如 1000–5000 条），记录改动前/后调用 `cross_task_conflicts` 的 wall time；另用大文件 + blob 身份匹配记录测 `_content_identity_problems` 前后耗时。计时结果写入任务证据，不凭静态推断。

### 5.2 失败出口

- 归档记录损坏仍不影响活动区检查；被引用归档祖先无法解析时沿用现有异常/事实处理，不静默当成不存在。
- 不改变冲突判定语义：活动区中显式 `handoff.wip.paths` 与当前未提交路径相交仍报 `conflicts`。

## 6. P5：死码清理

逐符号处理（删除前再全域 grep）：

| 符号 | 处置 |
|---|---|
| `runs.py` `ROUND = 2` | 删除 |
| `runs.py::_run_id_or_binding(..., *, write=True)` | 删除 `write` 参数及调用点传参 |
| `runs.py::_decision_bound_to_run(..., definition_digest=None)` | 删除参数；同步 `_step_skip_decision` 与全部调用点 |
| `runs.py::_step_skip_decision(..., definition_digest=None)` | 删除参数及调用点 |
| `review.py::slot_assignment(launch, imported, agents=())` | 删除 `launch` 参数及调用点 |
| `review.py::evidence_identity_problem(..., file_digest, ...)` | 删除 `file_digest` 参数及调用点 |
| `review.py::report_skeleton(..., launch=None)` | 删除 `launch` 参数及调用点 |
| `review.py` `launch_preview` 的 `supplied_scope` 死赋值 | 删除 |
| `install.py::OBSERVATION_KINDS` | 删除 |
| `install.py::inside()` | 删除 |
| `lock.py::LockMismatch` | 保留（`scripts/wf-dev-deploy.py:370` 消费者） |

测试更新：`test_slot_identity.py`、`test_dogfood_round2_mechanization.py`、`test_required_output_before_archive.py`、`test_run_advance.py` 等调用点同步；不保留兼容别名，避免死参数继续扩散。

## 7. P6：旧写权语义退役收尾

### 7.1 `write_mark`

- 写者：`tasks.py::_finish_task_action` 与 `tasks.py` 归档收尾两处。
- 当前写字段：`operation`、`owner`、`generation`、`before_head`、`changed_fields`、`action_id`、`invocation`。
- 消费者：`projection.py::audit_chain` 只读 `action_id`；`tasks.py::_chain_trailer` 只读 `action_id`；测试只断言 `action_id`。
- 设计：两处写者只写 `{"action_id": action.get("id")}`；不保留无消费字段。旧记录中的额外字段不被读取，不做迁移。

### 7.2 `require_held_for` 与 `bind_task_for_write`

- `require_held_for(ctx, task_id)` 当前忽略 `task_id`，直接返回 `ctx.require_held()`。设计改为直接表达动作来源的函数，例如 `action_holder(ctx)`，返回 `ctx.require_held()`；调用点把 `holder` 的取值改为 `action_holder(ctx)[1]`，不再传任务 id。
- `bind_task_for_write` 改名（建议 `task_write_entry`），保留 `write_scope` + `action_holder` 组合与返回形状；更新决策类入口与 review 的调用点。
- 测试中大量 `mock.patch.object(tasks, "require_held_for", ...)` 同步改为新名；不保留旧别名。
- `_touch_overlap_facts`、`write_draft_checked` 等处的「写权」话术改为「动作来源/写入范围」；`write_scope` 函数名、调用与判定逻辑不变。

## 8. P7：作者侧专用函数投放

### 8.1 评估结论（拟）

- `gates.required_step_specs()` 与 `gates.support_report()` 的消费者只在作者侧工具与测试；目标项目运行时不需要它们。结论：**移出 payload 运行时**，由作者侧工具实现。
- `required_step_specs`：在 `scripts/wf_release_common.py` 实现，读取 `payload/lib/wflib/gates.py` 中的 `TASK_STEP_SPECS`/`TASK_KINDS`/`CONTROL_OPERATIONS` 常量（这些常量仍服务运行时 handler），组装声明表；删除 `gates.required_step_specs`。
- `support_report`：在作者侧（`scripts/wf_release_common.py` 或 `scripts/wf-dev-deploy.py`）实现，使用运行时 `gates.HANDLERS`/`BOOTSTRAP_ENTRIES`/`EXTERNAL_HANDLERS` 常量做声明与入口核对；删除 `gates.support_report`。
- 测试 `test_w1_upgrade_path_identity.py`、`test_w3_hooks_sync.py` 改用作者侧实现；`wf-dev-deploy.py` 调用作者侧实现。
- `repair.py` 中未使用的 `maintenance_acquire`/`maintenance_release`/`maintenance_abort_marker` 是 parity 死副本：删除；`maintenance_read`/`maintenance_write` 保留（repair 真实使用）。`build-wf-release.py::verify_shared_blocks` 与 `test_maintenance_marker.py` 改为只比较各脚本实际存在且被使用的共享块（install/uninstall 的 acquire/release/abort，repair/uninstall 的 `_proc_start`，三处 `preview_confirmation`/`PreviewToken`）。
- 设计稿登记：在机制/实现文档的资产边界与函数归属处写明「作者侧检查不进目标项目运行时」，并登记写者、消费者、失败出口与正反例；索引同批回写。

## 9. P8：文档压缩与漂移修正

- `payload/workflows/session-flow.md`：把「旧身份文件」整节压成一句历史指针（这些文件不读、不巡检、不修复、不影响判定），删除第 31/41 行重复叙述。
- `payload/workflows/quick-reference.md`：把「退役命令」压成一句历史指针，指向 `session-flow`/`wf-continue`。
- `payload/workflows/instance-flow.md`：`0.0.82` committer 令牌兼容叙述压成一句历史读取兼容说明；保留当前记录组身份/违规判定契约。
- `skills/wf-finish/SKILL.md`：`legacy_isolated` 段压成一句历史指针；修正第 55 行 `subject` TODO 描述，改为「`finish`/`commit` 条目的 `subject` 由机制预填，草稿不再留 TODO 占位；其他 TODO 仍被拒绝」。
- `check.py`：修正 3126–3129 注释，与 3144 之后「命中未策展由 Check 自动登记，只有显式 `--none` 冲突与元数据损坏阻断」的现行实现一致。

## 10. P9：交互减负

### 10.1 草稿路径统一

- 单一规则（写入与读取共用）：
  - 绝对路径：保留，仍受「任务目录或 `.wf/.runtime`」边界约束。
  - 以 `.wf/` 开头的相对路径：按项目根解析；框架草稿默认落点统一为 `.wf/.runtime/drafts/<task-id>/`。
  - 裸文件名：框架自产草稿按 `.wf/.runtime/drafts/<task-id>/<name>` 解析；读取时先查该草稿目录，再按任务目录、cwd 回退（保留旧输入的兼容读取，但不再作为新草稿推荐落点）。
  - 带目录的相对路径：按 cwd。
- 所有草稿写入回显 `facts.path` 绝对路径；文档/help/skill 改为「用 `--out` 相对路径或裸文件名，按 `facts.path` 读取」，删除「跨目录必须给绝对路径」的强制措辞。
- `_draft_output_path`、`_resolve_review_notes`、`resolve_input_path` 等共用同一路径判定，避免三套规则。
- 更新 `test_path_resolution_20261203.py` 等路径测试。

### 10.2 预览确认交互

- 保留 8 位指纹与 `--preview-digest` 非交互通道；应用路径仍在锁内重算预览并比对摘要。
- TTY 交互：预览后允许输入 `y`/`yes` 确认「当前这一版预览」，或继续输入 8 位指纹；输入其他值拒绝。`preview_confirmation` 接收当前指纹用于把 `y` 归一为指纹，三份脚本共享该助手。
- 非 TTY：必须给 `--preview-digest <8位>`，不把 `y` 当确认。
- 帮助/维护文档说明这一交互，不改变预览绑定与失效语义。
- 测试：TTY 下 `y` 通过、非 TTY 下 `y` 不通过、错误指纹拒绝、预览变化后失效。

### 10.3 复杂审查体验

- `review-context` 的 `next` 与 `wf-review` skill 改为：写报告到 `report_path`，改 `status=done`，直接 `review-import --task <id>`（自动发现，不需要 `--round`/`--report`）；`lint report` 保留为可选预检，导入端继续使用同一套校验（强度不变）。
- `review-import` 保持发现模式与现有拒绝条件；不新增宽松分支。
- `wf-review-action`/`review-flow`/`quick-reference` 同步，不改变审查面、主会话复核、人签与门禁。

## 11. 文档登记与索引

每个 P 批次在同批完成：

- 设计稿：定义/判据/消费点/失败出口/正反例（§0.1 要求）。
- 机制稿：字段、命令、状态、原因码与运行时契约（若涉及）。
- 实现稿：模块/函数归属、资产边界与测试契约。
- `docs/workflows/wf-framework-design.index.md`：正文与索引双向回写；新增/改名的符号登记词面候选与语义消费者。
- `docs/workflows/wf/analysis/acceptance-matrix.md`：涉及验收行时同批更新，并指向 `scripts/tests/wf_acceptance/scenarios.py` 对应场景。
- 运行时流程文档与 `skills/*/SKILL.md`：只写判断/事实/收敛动作，形状以 `wf help` 为准。
- `docs/workflows/wf/README.md`：只改工具/校验叙述，不改目标版本。
- `scripts/validate-wf-design.py`：若索引/覆盖检查需要扩展，同批扩展并保持自覆盖输出。

## 12. 发行树与版本

- 不修改 `docs/workflows/wf/README.md` 的「目标版本」行；不修改 `docs/workflows/wf-release/`。
- 因源树改动而 `build-wf-release.py --verify` 报源树/发行树差异时，按事实报告：这是版本冻结下的预期分叉，需人决定升版并重建发行树后才能消除；本轮不通过改发行树或改 tag 来掩盖。
- P1 的「发行资产内部内容检查」在作者侧对源树/临时构建结果执行；待下次人发起版本重建时同样适用。

## 13. 回滚与风险

- 每批只改该批文件，保留 `git diff`；不执行 `git checkout --`/`reset --hard`/`clean`/`stash` 丢弃工作。
- P1/P7 先做基线验证再动发行脚本；P2 公共判定函数先加测试再替换两处消费；P3 先复现再改；P4 先基准再改；P6 重命名前先全局 grep 并更新测试。
- 任何测试失败按六问判断；锁定实现形状或依赖测试专用接口的测试优先复核，不以删断言换绿。

## 14. D1：旧版任务/实例兼容退役（人裁 2026-12-17）

### 14.1 版本边界

- 任务与实例记录统一使用 `schema_version = 2` 作为当前唯一可读写版本；旧记录（`schema_version` 缺失或为 1）保持原字节，不迁移。
- 新增 `tasks.task_legacy_problem(task)` / `runs.run_legacy_problem(run)`：只读判定旧 schema，返回 `{legacy: true, record_schema, current_schema}`。
- `status`/`inspect` 等只读面继续读取旧记录，并在 facts 中标 `legacy: true`；不得把旧记录投影成当前可写对象。
- 写路径统一在 `tasks.write_scope` 与实例写入口拒绝旧 schema，返回 `WF_RECORD_INVALID` + `legacy: true` + 一次性导出/人工归档出口。
- 审查入口经 `write_scope` 或显式 task gate 同样拒绝旧 schema；只读的 `review-status` 可显示 legacy 事实。

### 14.2 兼容分支清理

- 删除 `tasks._task_commit_plan` 对 `task.action.commit_plan` 的 0.0.84 及更早回退。
- 删除 `tasks` 中旧记录组内容身份/旧强制日志分支（`_legacy_record_group_identity`、`_legacy_forced_check_logs`、缺少 `archive_record_files` 的兼容映射）；当前记录缺当前身份字段即 `WF_RECORD_INVALID`。
- 删除 P2 的 `substantive_digest` 缺失回退：缺该键即按旧记录拒绝/判为不可用，不再回退整文件 digest。
- 删除 `review` 中按版本标记的旧形态读取：旧 `legacy_scope`/`legacy` 材料、旧 `slots` 兼容、旧导入形态、旧 `legacy_unverifiable` 事实（保留码表 retired 说明，不保留读取分支）。
- 删除 `runs` 中 0.0.82 committer 令牌兼容与旧 `closing`/旧记录组形态读取；旧记录改为 legacy 只读/拒绝。
- 删除 `tasks`/`runs` 中其余按 0.0.79–0.0.84 标记的兼容分支；未知字段仍原样保留（不是旧形态读取，而是写回不丢字段）。
- `codes.json` 只对因删除分支而不可达的旧码补 `retired` 说明；不新增宽松码。

### 14.3 测试

- 新记录写入 `schema_version=2`；旧 schema 任务/实例写路径被拒，只读 status/inspect 标 legacy。
- P2 跨阶段测试改为只覆盖当前 schema；缺 `substantive_digest` 的策展记录按旧记录拒绝。
- 旧记录组/旧 closing/旧 review 形态测试改为断言 legacy 拒绝，不再断言兼容读取。
- 验收矩阵补 D1 行：旧记录只读、写拒绝、不迁移。

## 15. D4 B：Trellis 迁移退出日常运行时

- `trellis.py` 新增 `minimal_gate(root, command, read_only=False)`：只判断 `command` 是否需要写、`read_only` 是否放行、项目根是否存在 `.trellis/`；命中返回短 `WF_FLOW_CONFLICT`，facts 只含 `present`/`minimal` 与一次性维护出口。
- `cli.main` 改用 `minimal_gate`；完整 `trellis.gate`/`detect(deep=True)` 只在安装、升级与 `status --deep`/一次性维护使用。
- 日常写不再调用 `migration_state`、不读迁移记录、不遍历平台目录；若 `.trellis/` 已被移除但平台残留仍在，日常不阻断，由 `status --deep`/维护核对。
- 更新设计稿 §3、机制稿/实现稿、`session-flow`/`quick-reference`/相关 skill 与验收；不改变安装/升级的迁移前置。

## 16. R1 第三轮审查修正

### 16.1 纯文档规则策展摘要

- `spec.curation_digest_changed(entry, current_rule_digest)` 只比较 `substantive_digest`：
  - 键缺失 → 旧记录，判变化；
  - 键存在且值为 `None` → 当前 schema 的纯文档规则，`None == None` 判未变化；
  - 不回退整文件摘要。
- 开工/Check 的 `spec_read_state` 与审查 `assertion_index` 共用该判定；审查侧比较当前 `rule_digest`，不拿 `spec_versions` 的文件摘要回退充当实质摘要。

### 16.2 D1 闭合

- `tasks.write_scope` 同时校验任务与关联实例 schema；`verify resolve`、`authorize record`、`judgments add` 接入 `write_scope`。
- `dependency_blockers` 与 `archive_persisted` 对旧 schema/缺身份记录给失败或 legacy 事实，不把旧记录当完成证据。
- 删除旧记录组身份算法（`_record_group_identity`/`_record_identity_digest`）与旧实例责任边界推断（`_legacy_task_left_open`）；当前 schema 缺字段不按 legacy 兜底。
- `check` 的旧动作结果缺 `result_plan_version`、旧 TDD 字符串形态、短号归属匹配退出当前判定；`runs.instance_settlement` 对旧 schema 返回 legacy 只读事实。

### 16.3 Check 锁边界

- `cmd_task_check` 采用“短锁读记录 → 锁外计算/执行 → 短锁写回”：
  - 锁外：`run_check_scope`、`run_check_execute`、`current_anchor`、`run_check_finish`；
  - 锁内：任务记录重读、状态重放、任务记录身份/全量摘要核对、`check_prepared`/`check_history`/回执写入。
- `--prepare` 与 `--finalize` 使用同一读写边界；锁外期间记录变化以 `WF_CHECK_STALE` 拒绝。

### 16.4 实例创建请求身份

- `run create --request-id <id>`：请求身份 = `plain_digest({creation_digest, request_id})`；创建意图键与建成后幂等扫描按该身份。
- 裸创建只按 `creation_digest` 隔离未结案意图，不按创建输入判重：同内容再次裸创建产生独立 run_id。
- 实例记录新增 `creation_request: {request_id, request_digest}`；创建授权仍只绑定定义/输入/步骤摘要，不把请求 id 混入人签内容。

## 17. R2 第四轮审查修正

- **写入口冻结**：`tasks.write_scope` 在任务 `status=archived` 或 `terminal` 时拒绝普通写入；只有带 `resume` 的原操作恢复入口（`archive`/`task-abandon`/`task-replace`）可继续补未完成记录。`verify resolve`/`authorize record`/`judgments add` 不再追加已结束任务记录。
- **spec 依赖**：`spec._active_dependencies` 跳过所有已归档/终态任务与旧 schema 记录；历史引用仍保留，不参与当前删除/改名门禁。
- **实例结案快照**：`closing.objects` 空列表是合法“无对象”快照；当前 schema 终态缺该字段标记 `closing_objects_missing` 且不判完整，不再按旧记录推断责任。
- **运行描述与输出**：§1.1 改为“单项目、多会话、任务记录持续化”，`wf-start` 不是启用前置；`run create` 结果删除合成 `binding`，只返回实例 id 与对象。
- **未采纳**：AI 自动把未预见配套文件纳入交付（保留 `touch_paths`/`expand` 授权边界）、复杂审查双轴/五轴合并（charter T4 不可削减，留待单独裁决）。

## 18. R3 第五轮审查修正

- **触碰面相交**：字面路径无需全仓扫描；通配展开超上限时返回 `unexpanded`，但仍比较双方字面路径；旁系任务记录读取失败只列 `unreadable`，不阻断当前任务。
- **实例写旧任务**：`run pause/resume/finish/terminate/advance` 与 `record_run_keep` 在写当前任务前校验当前 schema；旧 schema 任务只读拒绝。
- **历史读取失败**：`scope.commits_since` 的 Git 失败返回 `None`，外部变更核对走 `unreachable` 事实；不再与空历史混同。
- **纯文档 spec 锚点**：`check.spec_versions` 使用 `rule_digest`（纯文档为 `None`），与 `curation_digest_changed`、审查 `assertion_index` 共用同一实质摘要口径，不再回退整文件摘要。
- **指引边界**：入口输出是工作流状态/门禁判定的唯一来源，不替代 AI 的技术方案、诊断与工具策略；`task.spec-loaded` 的正文读取是 AI 指引，机制只核策展/哈希/可解析。
- **未采纳**：观察证据默认分流、归档授权字段去重/跨次复用、临时探索与交付越界拆分、复杂审查最低成本合并、`.trellis/` 强阻断放宽。

## 19. R4 第六轮审查修正

- `_touch_overlap_facts` 对称处理展开失败：任一侧通配展开失败都保留字面相交，并把无法展开的旁系任务放入 `unexpanded`；`note=unexpanded` 表示相交未知，不再以空列表伪装成无相交。
- 旧 schema 只读 legacy 是 D1 人裁的当前边界，不因“尚未正式使用”的审查假设自动删除；删除需单独产品决定。

## 20. R5 第七轮审查修正

- `compatibility.record_versions` 不再声明旧 schema 或退役记录类型：task/run 2，installation/config/spec 1；删除 binding/preparation/writer。
- 运行时旧 schema 只读 legacy 分支保持 D1 人裁；发行元数据现在与实际可读写版本一致，不再声称支持 schema 1 的任务/实例。

## 21. R6 第八轮审查修正

- `record_versions.read` 定义为正常读写/审查/推进支持版本；legacy 只读诊断不计入。task/run 的 `read=[2]` 与 D1 的 legacy 只读展示因此不是同一语义层。
- 旧 review 字段回退审计：当前最小主会话复核使用 `finding_id or id`，`not checks` 对应当前无复核记录状态；旧五轴协议兼容已删除，未发现新的旧 task/run schema 回退。
- D1 的旧 schema 只读展示继续保留，等待单独产品裁决。
