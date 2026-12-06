# Technical Design — wf 0.0.43 事实修正与单写者收敛

## 1. Boundary and principles

- **只改事实与入口，不新增层级**：不新增 skill、不新增状态、不新增原因码。删除的机制必须
  留下事实/出口。
- **绑定是默认指针，不是权限**：`--task` 显式值优先；无显式值时用本会话绑定；无绑定时由
  命令自身的 `--task` 必填校验给出口。记录锁继续保护并发写。
- **门禁只对不可逆/记录完整性/操作语义成立性**：提交、删除、外发、扩面、仓库规则、归档终态、
  Check 锚点、报告输入成立性、安装/升级三方匹配保留。
- **旧记录可读**：删除的 writer 状态机、instance 标识硬阻断、quarantine/isolate 旧字段按
  事实降级，不因缺字段崩溃。
- **设计稿修订走 revision gate**：同批更新设计稿/机制稿/实现稿/索引，最后跑
  `scripts/validate-wf-design.py`。

## 2. Commit identity

### Current

`tasks._commit_paths`:

1. `git add -A -- <staging>`
2. `git commit -m message -- <staging>`
3. `git show --name-only -z --format= HEAD`
4. return `head: scope.head(root)`

Between 2 and 3 another session may commit; `HEAD` is then the other commit.

### Design

Add a helper:

```
def _commit_sha(root, stdout):
    # parse first line "[branch abc1234] msg" or "HEAD detached at ..."
    # if no match: git rev-parse HEAD
    # then git rev-parse --verify <sha>^{commit} -> full sha
```

After `git commit` success:

- `sha = _commit_sha(root, commit.stdout)`
- `shown = git("show", "--name-only", "-z", "--format=", sha)`
- `return {"committed": True, "paths": committed, "head": sha}`

If parsing fails, fallback `git rev-parse HEAD`; to guard the fallback race, check
`git rev-list --parents -n 1 <sha>` first parent equals `before_head` captured before commit.
If not, return `WF_PERSISTENCE_FAILED` with `commit_identity_unknown` and the observed head,
instead of misattributing. This is fail-closed only when we cannot identify our commit; the
normal path uses the parsed SHA.

**Why not `git commit-tree`**: it bypasses hooks/signing; the design explicitly keeps Git
hooks/signing outside the project lock. Parsing the commit summary is stable enough for the
default `git commit` output and does not bypass hooks.

## 3. Seen-path union and direct decision binding

### 3.1 `_direct_archive`

Current loop compares each `choice=commit` entry's paths to `seen`. Change:

```
commit_entries = [item for item in entries if item.get("choice") == "commit"]
union = set().union(*[_subject_paths(item.get("subject")) for item in commit_entries])
if not seen: raise WF_COMMIT_NOT_AUTHORIZED (requires --seen-paths)
if union != seen: raise WF_COMMIT_NOT_AUTHORIZED
```

If no commit entries, `--seen-paths` is not required? The direct path always creates a commit
entry if there is pending delivery; if no delivery, `--commit-delivery` is meaningless. Keep:
if no commit entries and `--seen-paths` given, compare empty set (will fail) -> better reject
with "no delivery to commit". Use existing behavior.

### 3.2 `_direct_approve`

- `seen = args.value("--seen-digest")`; if not `seen`: raise `WF_APPROVAL_MISSING` with
  `reason="direct approval requires --seen-digest"` and `exits=["task-approve --draft --out ..."]`.
- Keep current digest equality check and draft cross-check.

### 3.3 `_direct_check_accept`

- Require `seen` (content digest) and `seen_plan` (plan version) before generating the draft.
- If either missing: `WF_SEMANTIC_DECISION` with `exits=["task-check --decision-draft --out ..."]`.
- Keep existing equality checks.

### 3.4 Help/docs

- `COMMAND_HELP` for `archive`/`task-approve`/`task-check` say direct channels require the seen
  values; examples updated.
- `quick-reference` and skills use `--draft` as the primary path; direct only with seen values.

## 4. Binding as pointer

### 4.1 `write_scope` rewrite

Current task branch:

```
binding = load_binding
if not binding: raise
object_ref = binding.object
if kind == task and id == task_id:
    _require_instance_match
    _require_single_owner
    return task, None
...
```

New:

```
binding = load_binding(ctx.root, key) or {}
task = load_task(ctx.root, task_id)
if task is None: raise WF_TARGET_MISSING
run_id = task.get("run_id")
if run_id:
    # instance sequence/state checks remain (paused/terminal/closing/cursor)
    ...
    return "run", run_id
return "task", None
```

- For a task with `run_id`, load run and apply existing run-state/cursor checks. These are
  instance order facts, not session ownership.
- For a normal task, no binding requirement.
- If `task_id` is empty (shouldn't happen due to `--task` requirements), error
  `WF_USAGE_INVALID` with `requires --task`.
- Remove `_require_single_owner` and `_require_instance_match` calls/functions.
- Keep `binding` usage for `_default_task_id` and for run cursor when no `run_id`? If task has no
  `run_id`, no run checks.

### 4.2 `task-new`

Remove:

```
if not _bound_paused:
    raise WF_BINDING_MISMATCH
```

Keep `archive_unpersisted` check (if old object is mid-archive, still block to avoid a second
object before the archive finishes). Keep `_bound_paused` computation only for `rebound_from`
and warnings? `rebound_from` uses `bound` directly; we can remove `_bound_paused` entirely.
Add `facts.rebound_from` already exists. Add a warning when old object is in flight:
`warnings=["旧对象仍在途；本会话默认指针已换到新对象，后续命令请显式 --task"]`.

### 4.3 `bind`

- Remove the `_owners` / `--takeover` block. A bind always writes the current session binding;
  if other bindings exist, leave them (both sessions can point at the same object); result
  `facts.other_owners` lists them.
- Remove `--takeover`/`--quote` from `bind` help, `COMMAND_FLAGS`, and `COMMAND_HELP`; remove
  `_require_instance_match` call at line 2279.
- `_eligible_task_bind` archived rejection stays: binding an archived task has no write value;
  the exit is `status`/new object. This is not a single-writer rule.

### 4.4 `session.py` docs

Update comment line 118: no "most recent owner"; binding is a per-session pointer; records are
serialized by `.wf-lock`.

## 5. Remove `task-quarantine`

- Delete `cmd_task_quarantine` and `quarantine_transient_paths`.
- Remove `"task-quarantine"` from `COMMANDS`, `COMMAND_HELP`, `COMMAND_FLAGS`, `gates.CONTROL_STEPS`/mapping.
- Remove `control.task.quarantine` from `task-flow.md`.
- Remove skill mentions (if any) and quick-reference.
- Update `test_help_contract` expectations if they enumerate commands; add a test that
  `task-quarantine` is rejected as unknown and that `unattributed_new` is a fact.

## 6. Archive overlap: fact only

- Remove `archive_overlap_requires_accept` and the `if ... raise WF_SEMANTIC_DECISION` block in
  `cmd_archive`.
- Keep `archive_overlap_shared` and `touch_overlap` in result facts; add `shared_paths` and
  `accepted` removed. The facts still tell the AI which paths overlap; the AI/human decides.
- Remove `--accept-overlap` from `archive` flags/help and `_direct_archive` extra args.
- Update design §4.2, mechanism §, `task-flow.md` (remove the human-confirm sentence),
  quick-reference, `wf-finish`/`wf-continue` mentions.

## 7. Writer dead code

- `writer.py`: delete `bump/acquire/release/checkpoint/maintenance_acquire/holder_ref`.
  Keep `path_of`, `initial_record` (maybe no state fields), `load`, `save`, `owner_ref`,
  `require_supported` (schema/receipts only), `receipt_expected_digests`, disposition helpers.
- `WRITER_FIELDS`: keep only fields actually read/written: `schema_version`, `id`, `revision`,
  `created_at`, `updated_at`, `write_mark`, `action`, `maintenance_results`. Remove
  `state/generation/holder/handover/checkpoint` from required shape; tolerate if present.
- `require_supported`: only reject non-dict/schema mismatch and malformed `maintenance_results`;
  do not reject unknown state/holder.
- `cli.py` status: remove writer state/holder/checkpoint projection; keep `writer_record` facts
  for receipts. `_writer_record_facts` can be simplified.
- `session.py` / `cli.py` comments referencing writer release/state: update to "maintenance
  receipts only".
- Keep `maintenance_results` + `maintenance.jsonl` as-is (not in this task).
- Tests: `test_writer_dead_reset`, `test_terminal_release`, `test_release_maintenance` may
  reference state; update to assert receipts/idempotency, not state.

## 8. Control markers

- `task-flow.md` and `session-flow.md`: replace `### control.* [required · repeatable]` with
  `### control.* [record]` or just `### control.*`. Keep the existing explanatory sentence
  "control steps do not enter gate"; remove the contradiction with "required".
- No code change.

## 9. form tier

- In `validate_main_review`, add `tier` to form-only problem dicts. The 10 form-only reasons
  currently in `_FORM_ONLY_PREFIXES` are the set; add `"tier": "form"` at those append sites.
- After collecting, default: `item.setdefault("tier", "blocking")`.
- `form_tolerant`:
  ```
  form_warnings = [p for p in problems if p.get("tier") == "form"]
  problems = [p for p in problems if p.get("tier") != "form"]
  ```
- Remove `_FORM_ONLY_PREFIXES` (or leave as a deprecated constant not used).
- Add a regression that changes one form reason text and confirms it still downgrades (tier
  survives wording); and a non-form problem remains blocking.

## 10. task-isolate evidence-only

- `cmd_task_isolate`: `--patch` optional. If provided, keep file-exists/outside-tree checks.
  If absent, set `patch=None`, facts `patch_absent=True`; decision still required.
- `task["isolated"]["patch"]` may be None; status/archive output handle None.
- Update task-flow/design §4.5 sentence: entering requires evidence + human decision; patch is
  optional (when a deviation exists).
- Do not delete the state in this task.

## 11. Docs and compatibility

### Design/mechanism/implementation

- `wf-framework-design.md`:
  - §1.3 binding: remove "in-flight object cannot rebind" / takeover quote; binding is a pointer.
  - §4.4 write ownership: binding is not a write permission; same-object writes serialized by lock.
  - §4.2 workspace: remove `--accept-overlap` gate; keep facts.
  - §1.1 human list: remove `bind --takeover` and `archive --accept-overlap`; adjust isolate
    sentence to evidence-only; remove `task-quarantine` mentions.
  - §7.1 `.wf/`/writer: writer state retired; only receipts.
  - §8.2 scenarios: update rows for binding/overlap/writer/quarantine/isolate; add reverse cases.
- `wf-framework-mechanism.md`: corresponding sections (write ownership, archive, quarantine,
  isolate, writer schema, main review tier).
- `wf-framework-implementation.md`: command/flags/records.
- `wf-framework-design.index.md`: update definitions/consumers; run validation.
- `docs/workflows/wf/payload/workflows/task-flow.md`, `session-flow.md`, `quick-reference.md`.
- `docs/workflows/wf/skills/wf-start`, `wf-continue`, `wf-finish`, `wf-review-action` as needed.
- `COMMAND_HELP`/`COMMAND_FLAGS`/`COMMAND_INPUTS` for archive/approve/check/bind/isolate/quarantine.

### Compatibility

- Old `writer.json` with state fields: load tolerant; `require_supported` ignores state.
- Old bindings with `instance_id`: ignored for write gating; still recorded.
- Old task with `isolated`: status reports; archive legacy blocks? Keep existing legacy block for
  old isolated records (safe); new entry allows no patch. This is a transition, not a half-delete.
- Old `--takeover` invocations: usage validation will reject; document the new `bind` in
  quick-reference and error exit. This is a behavior change; release notes/README 0.0.43 mention.
- `task-quarantine` invocations: unknown subcommand; document "move/delete yourself".

## 12. Validation plan

- T0: `PYTHONPYCACHEPREFIX=/tmp/wf-unit-pycache /softwares/python/bin/python3 -m unittest discover -s scripts/tests -t .`
- Targeted:
  - `test_direct_channels`, `test_archive_draft_preexisting`, `test_archive_idempotency`,
    `test_commit_authorization_gate`, `test_main_review_form_tolerant`, `test_help_contract`,
    `test_task_isolate`, `test_writer_dead_reset`, `test_release_maintenance`,
    `test_terminal_release`, `test_parallel-sessions` (or the relevant repro).
- Design gate: `python3 scripts/validate-wf-design.py`
- Docs: `python3 scripts/check-doc-refs.py`, `./scripts/validate-skills.sh`
- Release tree: `python3 scripts/build-wf-release.py --verify --verify-token-parity` (no version
  bump; if the tree is already stale, report and rebuild only after user approval? The spec says
  rebuild is a separate commit; for verification, `--verify` may fail if source changed. We can
  run `--verify` at end and report; if it fails because release tree not rebuilt, that's expected
  until release. Do not bump version without human.)
- New tests:
  - `test_commit_readback_identity.py` (two commits).
  - Extend `test_archive_draft_preexisting` for union.
  - Extend `test_direct_channels` for required seen digest.
  - New `test_binding_pointer.py` (two sessions bind same task; task-new in-progress).
  - New `test_archive_overlap_fact_only.py`.
  - Extend `test_main_review_form_tolerant` for tier.
  - New `test_quarantine_removed.py` (unknown command + unattributed_new fact).
  - Extend `test_task_isolate` for patch-absent.
  - Extend `test_writer_*` for no state.

## 13. Rollback points

- Each workstream is a separate commit-sized change (but we do not commit until user consent).
- If binding rewrite causes instance flow regressions, rollback only the `write_scope` task
  branch to the previous behavior while keeping commit/seen fixes.
- If writer removal breaks maintenance, restore `require_supported` state tolerance and keep
  dead functions removed; the state machine functions can be restored from git without data loss.
- If design checker fails due to index drift, fix index rows, not the checker thresholds.

## 14. 第二批设计

### 14.1 删除 task-isolate

- 删除 `tasks.cmd_task_isolate`、`cli` 的命令/帮助/旗标注册、`gates.CONTROL_OPERATIONS` 与
  命令映射、`task-flow` 控制步骤、`wf-continue`/`wf-finish`/quick-reference 的隔离态说明。
- `status` 不再输出 `isolation_next` 或 `facts.task.isolated` 作为门禁；旧记录字段保留为
  legacy fact（只读、不阻断）。
- `archive` 删除 “isolated 任务拒绝正常归档” 分支；旧 isolated 任务按普通任务记录处理，
  由人选择 pause/abandon/reassume。
- 框架缺陷处置改为指引：暂停任务（`task-pause`）、登记阻塞证据（`judgments`/vendor 事实）、
  回源仓库修复；不在目标项目内新增独立状态。

### 14.2 §1.1 重写

结构：

1. `AI 自决面`：默认规则、判据句、正面授权、可逆准备、三条护栏。
2. `交人判据`：只列目标/承诺/授权边界/残余风险类决定；给出可移出判据。
3. `机制契约索引`：执行器、命令启动、分支边界、固定流转、本地 spec 契约等，明确“实现核对用，
   AI 侧读 session-flow 收敛版”；不再重复论述。
4. `维护`：重写规则、定义位、复审要求；删除日期补丁，历史进 Git/任务记录。

人签清单保留：规划批准（含复杂度/TDD）、人工验收、K6、残余风险接受、返工/替换/放弃/归档、
基线/配置、WIP 去向、知识最终确认。移出：bind/takeover、归档 overlap、quarantine、isolate
（已删除/降为指引）、prepare 授权、run create 哈希逐字确认（保留输入/适用性确认）。

### 14.3 writer state 投影

- `Context.writer_record_facts()` 只返回 `{status, receipts_count}`（可含 legacy 标记），不再返回
  state/generation/holder/checkpoint。
- `cmd_status` 删除 `writer` / `writer_state` / `generation` / `holder` / `checkpoint` 事实；
  保留 `writer_record` 回执。
- `cmd_enable` 删除 writer state 投影；维护回执仍可见。
- 维护兼容函数不变；旧 writer.json 字段只读容忍。
