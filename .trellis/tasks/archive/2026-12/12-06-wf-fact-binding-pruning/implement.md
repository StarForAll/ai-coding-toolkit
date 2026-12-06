# Implementation Plan — wf 0.0.43 事实修正与单写者收敛

> 顺序：先事实正确性，再绑定指针，再删除机制，最后文档/设计校验。每一步都可单独回退；
> 在用户明确同意提交前不执行 git commit。

## Phase 0 — Baseline and guardrails

- [ ] 0.1 记录基线：`git status --short` 必须干净；当前 HEAD `b42781c1`。
- [ ] 0.2 读相关测试：`test_direct_channels.py`、`test_archive_draft_preexisting.py`、
      `test_commit_authorization_gate.py`、`test_main_review_form_tolerant.py`、
      `test_task_isolate.py`、`test_writer_dead_reset.py`、`test_terminal_release.py`、
      `test_help_contract.py`。
- [ ] 0.3 先跑一次 T0 基线（记录失败存量，避免把存量红算成本轮）：
      `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`

## Phase 1 — Fact correctness (P0)

### 1.1 Commit identity

- [ ] 在 `tasks.py` 增加 `_commit_sha(root, stdout, before_head)`：
      - 优先解析 `git commit` 输出首行的 7–40 位十六进制；
      - 用 `git rev-parse --verify <sha>^{commit}` 取全 SHA；
      - 解析失败回退 `HEAD`，并核 first parent == `before_head`；不等则
        `WF_PERSISTENCE_FAILED(commit_identity_unknown)`。
- [ ] `_commit_paths` 在 commit 前记录 `before = scope.head(root)`；
      commit 后用 `_commit_sha`；`git show <sha>`；返回 `head=sha`。
- [ ] 新增 `scripts/tests/wf_runtime/test_commit_readback_identity.py`：
      - 两个连续 commit（模拟另一会话），断言 `_commit_paths` 的 `paths` 只含本次 staging；
      - 断言返回 `head` 是本次 commit，`git rev-parse` 可解析；
      - 反例：把回读改回 `HEAD`，测试变红（可用 monkeypatch/源码替换，按现有测试风格）。

### 1.2 seen-path union + direct decision binding

- [ ] `_direct_archive`：
      - 缺 `--seen-paths` → `WF_COMMIT_NOT_AUTHORIZED`，`exits` 指向 `archive --draft`；
      - 多个 commit 条目按并集比较；
      - 无 commit 条目时给“没有可提交交付”的明确出口。
- [ ] `_direct_approve`：缺 `--seen-digest` → `WF_APPROVAL_MISSING`，出口指向
      `task-approve --draft --out`。
- [ ] `_direct_check_accept`：缺 `--seen-digest` 或 `--seen-plan-version` →
      `WF_SEMANTIC_DECISION`，出口指向 `task-check --decision-draft --out`。
- [ ] 更新 `COMMAND_HELP` 的 `--seen-*` 文案与示例（archive/task-approve/task-check）。
- [ ] 扩展测试：
      - `test_direct_channels`：缺 seen 的三种拒绝 + 有 seen 的通过；
      - `test_archive_draft_preexisting`：两条 commit 条目并集通过、子集拒绝。

## Phase 2 — Binding pointer

### 2.1 `write_scope`

- [ ] 重写 `tasks.write_scope`：
      - 加载 task；不存在 → `WF_TARGET_MISSING`；
      - `task.run_id` 存在：加载 run，保留 paused/terminal/closing/cursor 检查；
      - 普通 task：直接返回 `("task", None)`，不读绑定、不核 owner/instance。
- [ ] 删除 `_require_single_owner` 与 `tasks._require_instance_match`（及 `cli.py` 中的调用）。
- [ ] `write_scope` 不再要求 `binding`；无 `--task` 的默认值仍由 `cli.dispatch` 的
      `_default_task_id` 注入。
- [ ] 更新 `session.py:118` 注释：绑定是指针；记录由 `.wf-lock` 串行化。

### 2.2 `task-new`

- [ ] 删除 `if not _bound_paused: raise WF_BINDING_MISMATCH`；
      保留 `archive_unpersisted` 阻断。
- [ ] 在结果 `warnings` 中：旧对象在途时提示“默认指针已换，后续显式 --task”。
- [ ] `rebound_from` 保留。

### 2.3 `bind`

- [ ] 删除 `_owners`/`--takeover`/`--quote` 阻断；`bind` 总是写本会话绑定；
      结果 `facts.other_owners` 列出其他绑定。
- [ ] 从 `COMMAND_FLAGS`/`COMMAND_HELP` 移除 `--takeover`/`--quote`；
      `valid_usage` 会拒绝旧旗标。
- [ ] 删除 `cli.py:2279` 的 `_require_instance_match` 调用。
- [ ] 更新 `quick-reference`、`wf-start`、`session-flow` 的 `bind --takeover --quote` 文案：
      直接 `bind`，旧绑定留档；同一对象多会话是事实，不是权限。

### 2.4 Tests

- [ ] 新增 `test_binding_pointer.py`：
      - 两个会话各自 `bind` 同一 task，不要求 `--takeover`；
      - 两个会话的 `task-start` 都通过绑定面（用夹具模拟两个 session key）；
      - 同会话在途对象下 `task-new` 成功，`rebound_from` 正确；
      - 记录锁仍串行化（可断言并发写不丢记录或锁超时行为不变）。
- [ ] 更新 `test_handover_discovery`/`test_identity_exit_text` 等仍在断言 takeover quote 的用例。

## Phase 3 — Remove quarantine / overlap gate / writer state

### 3.1 `task-quarantine`

- [ ] 删除 `cmd_task_quarantine`、`quarantine_transient_paths`。
- [ ] 从 `COMMANDS`/`COMMAND_HELP`/`COMMAND_FLAGS`/`gates` 控制步骤移除。
- [ ] 删除 `task-flow.md` 的 `control.task.quarantine`。
- [ ] 删除 skill/quick-reference 提及（`wf-continue` 的“工具产物反复出现”段落改为
      “自己删除/移走或保持现场”，不点名命令）。
- [ ] 新增测试：`task-quarantine` 返回 `WF_USAGE_INVALID unknown subcommand`；
      `unattributed_new` 仍是非阻断事实。

### 3.2 Archive overlap

- [ ] 删除 `archive_overlap_requires_accept` 与 `cmd_archive` 的 `if ... raise` 块。
- [ ] `archive_overlap_shared` 保留，结果 facts 仍给 `overlap`/`shared_paths`。
- [ ] 删除 `--accept-overlap`（flags/help/_direct_archive extra）。
- [ ] 更新 `task-flow.md` 归档段、设计稿 §4.2、机制稿、quick-reference、`wf-finish`。
- [ ] 新增 `test_archive_overlap_fact_only.py`：
      - 两个任务都声明 `src/**`、各改不同文件，归档不要求 `--accept-overlap`；
      - facts 仍含 `touch_overlap`/`shared_paths`。

### 3.3 Writer state

- [ ] 删除 `writer.bump/acquire/release/checkpoint/maintenance_acquire/holder_ref`。
- [ ] `WRITER_FIELDS` 只留实际读写的字段；`initial_record` 不再写 state/generation/holder。
- [ ] `require_supported` 只核 schema 与 `maintenance_results` 形状；旧 state 字段容忍。
- [ ] `cli.py` status 移除 writer state/holder/checkpoint 投影；保留 `writer_record` 回执事实。
- [ ] 更新 `session-flow`/`wf-start`/`wf-finish` 中“writer.json 只承载维护回执”的表述，
      删除“状态机”残留。
- [ ] 更新 `test_writer_dead_reset`/`test_terminal_release`/`test_release_maintenance`：
      断言回执/幂等，不再断言 state。

## Phase 4 — Control markers + form tier + isolate evidence-only

### 4.1 Control markers

- [ ] `task-flow.md`/`session-flow.md` 的 `control.*` 标题去掉 `[required · repeatable]`，
      改为 `[record · repeatable]` 或普通标题。
- [ ] 保留 `task.*` 的 `[required]`；不改 gate。
- [ ] 更新 `test_enforcement_symbols`/`test_help_contract` 如断言标题。

### 4.2 form tier

- [ ] `validate_main_review`：给 10 个 form-only 问题加 `tier="form"`；其余 `setdefault("tier","blocking")`。
- [ ] `form_tolerant` 按 `tier` 降级；删除 `_FORM_ONLY_PREFIXES`（或标记 deprecated 且不消费）。
- [ ] 更新 `test_main_review_form_tolerant`：
      - 改一条 reason 文案，仍降级；
      - 非 form 问题仍阻断；
      - `--strict-form` 仍全硬。

### 4.3 task-isolate evidence-only

- [ ] `cmd_task_isolate`: `--patch` 可选；缺省 `patch=None`、`facts.patch_absent=True`；
      有补丁仍核存在/项目树外。
- [ ] 更新 `task-flow.md` §control.task.isolate、设计稿 §4.5、`wf-continue`/`wf-finish` 文案。
- [ ] 更新 `test_task_isolate`：无补丁可进入；有项目内补丁仍拒；解除/异常归档不变。

## Phase 5 — Docs and design revision

- [ ] `docs/workflows/wf-framework-design.md`：
      - §1.3 绑定：删除“在途对象不允许改绑/接管 quote”，改为指针。
      - §4.4：绑定不是写权限；同对象写由锁串行化。
      - §4.2：删除 overlap 人签门禁；保留 touch_overlap 事实。
      - §1.1 人签清单：移除 `bind --takeover`、`archive --accept-overlap`；isolate 改
        “证据 + 人签，补丁可选”；移除 quarantine 行。
      - §7.1：writer 状态退役，只留回执。
      - §8.2：更新相关场景行（允许/拒绝 + 三档表如适用）。
- [ ] `wf-framework-mechanism.md`：对应节（写权、归档、隔离、writer schema、主复核 tier）。
- [ ] `wf-framework-implementation.md`：命令/旗标/记录字段。
- [ ] `wf-framework-design.index.md`：反查新增/删除的消费点，更新词面候选与语义消费列；
      按 revision gate 的 back-scan 枚举逐条核对。
- [ ] `README.md` 目标版本行：只有人要求才改；本轮不 bump 版本，除非人明确。
- [ ] `task-flow.md`/`session-flow.md`/`quick-reference.md`/`wf-start`/`wf-continue`/`wf-finish`/
      `wf-review-action` 同步。
- [ ] `COMMAND_HELP`/`COMMAND_FLAGS`/`COMMAND_INPUTS` 与实现一致。

## Phase 6 — Validation

- [ ] T0：`PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
- [ ] 定向：
      - `WF_SUITES="r68_tests r70_tests" bash scripts/tests/wf_runtime/full/run_all.sh`
      - `bash scripts/tests/wf_runtime/full/repro/run.sh --group review --mode green --no-build`
      - 新增/修改的测试单跑。
- [ ] 设计闸门：`python3 scripts/validate-wf-design.py`（七项 + 覆盖率 ≥90%）。
- [ ] 文档：`python3 scripts/check-doc-refs.py`、`./scripts/validate-skills.sh`。
- [ ] 发行树：`python3 scripts/build-wf-release.py --verify --verify-token-parity`
      （若因源树改动未重建而失败，如实报告，不擅自 bump 版本；重建需人同意）。
- [ ] 安全路径：`git diff --check`；检查无凭据/私密内容进入改动。
- [ ] 最终 diff 复核：逐文件确认只含本任务范围；列出未运行项与失败存量。

## Phase 7 — Finish (only after user consent)

- [ ] 7.1 汇总验证结果、未运行项、风险与回滚点。
- [ ] 7.2 更新 `.trellis/spec/docs/wf-delivery-discipline.md` 或相关 spec（若本轮产生新契约）。
- [ ] 7.3 等用户明确同意后，才执行提交（精确路径；不含未授权文件）。
- [ ] 7.4 归档任务/更新 journal（按 Trellis finish 流程）。

## Rollback points

- 1.x 失败：只回退 `_commit_paths` 改动，不影响绑定。
- 2.x 失败：只回退 `write_scope`/`bind`/`task-new` 改动，恢复 owner 判定；1.x 保留。
- 3.x 失败：quarantine/overlap/writer 三项相互独立，按项回退；不要恢复已删入口到半状态。
- 4.x 失败：control/form/isolate 独立；form tier 可回退到旧前缀匹配，但不得改变门禁结果。
- 5.x 失败：设计稿/index 回退到 HEAD；不要用降低 checker 阈值的方式通过。

## Verification record (2026-12-06)

- T0 unit suite: `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .` → exit 0.
- Full runner: `bash scripts/tests/wf_runtime/full/run_all.sh --full --repro green` → exit 0;
  152 units (57 suites, 5 flow/extra, 90 repro), fail=0, bad=0, repro_fail=0; GATE-OK.
- Design gate: `python3 scripts/validate-wf-design.py` → OK; 93/93 binary scenarios, 14/14 three-tier,
  input digests 4/4, definition/consumer hit 100%, seven checks + coverage pass.
- Docs/skills: `python3 scripts/check-doc-refs.py` → 0 problems; `./scripts/validate-skills.sh` → OK 25 skills.
- Release tree: `python3 scripts/build-wf-release.py --verify --verify-token-parity` → token parity OK,
  byte reproduction fails for changed source assets because `docs/workflows/wf-release/` is not rebuilt.
  Not rebuilt/bumped in this task; release-tree rebuild/version decision is pending user approval.
- `git diff --check` → clean. No commit executed.

## 第二批执行顺序

1. 删除 task-isolate 代码/命令/control/docs/tests；旧 isolated 记录降为 legacy fact。
2. 重写设计稿 §1.1；同步机制稿/实现稿/index；跑 design gate。
3. 移除 status/enable writer state 投影；更新 writer/status 测试。
4. 更新 spec §16/§17、quick-reference、skills。
5. T0 + 全量 runner + design/doc/skills；不提交。

## Verification record — 第二批（2026-12-06）

- T0: `unittest discover -s scripts/tests -t .` → exit 0（2703 tests 基线，移除 task-isolate 用例后）
- 全量 runner: `run_all.sh --full --repro green` → exit 0；152 units（57 suites + 5 flow + 90 repro），
  fail=0/bad=0/repro_fail=0；GATE-OK
- design gate: `validate-wf-design.py` → OK；93/93 binary、14/14 three-tier、4/4 input digests；
  §1.1 重写与索引回写后仍通过
- docs/skills: `check-doc-refs.py` → 0 problems；`validate-skills.sh` → 25 skills OK
- `git diff --check` → clean；未重建发行树、未提交

## 第三批执行

1. 删除 `_require_instance_match` 空壳；5 处测试 mock 改 `contextlib.nullcontext()`。
2. `wf-start`/`wf-continue` 补 scope-expanded 指引。
3. T0 + 全量 runner + design/doc/skills；不提交。

## Verification record — 第三批（2026-12-06）

- `_require_instance_match` no-op removed; 5 tests use `contextlib.nullcontext()`; targeted tests pass.
- `wf-start`/`wf-continue` 增加 `tests/**` 目录 glob 与 `plan.downgrade` 指引。
- T0: rc=0；全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## 第四批执行

1. 删除 `archive_precheck` 与 `cmd_archive` 的 `preexisting_in_scope` 阻断；保留事实与出口。
2. 设计稿 §4.2 改为“默认不纳入、不阻断；接手显式 include”。
3. T0 + 全量 runner + design/doc/skills；不提交。

## Verification record — 第四批（2026-12-06）

- T0: rc=0；全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## Verification record — 审查修正（2026-12-06）

- T0: rc=0；全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## Verification record — 第二次审查修正（2026-12-06）

- T0: 2695 tests，OK（skipped=43）。
- 全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## Verification record — 第三次审查修正（2026-12-06）

- T0: 2695 tests，OK（skipped=43）。
- 全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## Verification record — 第四次审查修正（2026-12-06）

- T0: 2695 tests，OK（skipped=43）。
- 全量 runner: 152 units（57 suites + 5 flow + 90 repro），fail=0，GATE-OK。
- design gate / doc refs / skill validation / `git diff --check`: 全绿。
- 未重建发行树、未提交。

## 收口检查（2026-12-06）

- `trellis-check`：按 changed files 复核；T0 / 全量 runner / design / doc refs / skills / diff check 全绿。
- `trellis-update-spec`：`.trellis/spec/docs/wf-delivery-discipline.md` 新增 §18（`iter_runs` 契约、
  run.create 定义+输入判重、归档记录重试只提交记录组、preexisting 两档提交、草稿 task 归属）；
  `.trellis/spec/docs/index.md` 已同步。
- 提交（Phase 3.4）与 `/trellis-finish-work` 尚未执行：等待用户明确同意。
