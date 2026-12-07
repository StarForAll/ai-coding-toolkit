# 实施清单：wf 身份机器清理（S1b）

## 1. 代码删除

- [ ] 删除 `payload/lib/wflib/identity_store.py`。
- [ ] `session.py`：删除 `validate_session`/`session_key`/`IdentityError`/`archive_binding`/`object_terminal_state`/`object_rotation_ready`/`check_platforms`/`binding_owners` 判定；保留 `load_binding`（旧读/合成指针）、runtime 侧车、`new_instance_id`。
- [ ] `cli.py`：删除 `auto_session`/`_resolution`/`inflight_reuse`/host-map/attachments/anchors 分支；`session()` 只保留 stateless + `definition`/`run`/`review-context` 显式信封；`enable` 改 doctor；`bind` 写 `.wf/.runtime/last-object`；`status` 删 `host_mapping`/`identity_source`/`object_owners`。
- [ ] `runs.py`/`tasks.py`：移除 identity_store 引用；需要旧事实时只读投影。
- [ ] `review.py`：claim 改 `(task,round,agent)` 路径，删 session key。

## 2. 任务级动作

- [ ] `task-new`/`task-start`/`task-check`/`archive` 的 pending intent 改为任务记录 action；删除 session `pending_action` 写入（保留 runtime 读旧值仅作事实）。
- [ ] 重入恢复按任务记录 action 状态；`.wf-lock` 保护。

## 3. 测试

- [ ] 删除/改写：`test_inflight_reuse_guard.py`、`test_task_default.py` 的身份断言、`d1_wf_tests.py`、`r67_tests.py` 身份分支、`r81_tests.py` A7、`review-filename-identity` 的会话假设。
- [ ] 新增：无 enable 全流程、两会话显式任务、`enable` 零写入、`bind` last-object 提示、旧身份文件只读、claim 三元组隔离。
- [ ] 定向：相关单测 + `run_all.sh --full`。

## 4. 文档

- [ ] `wf-start`/`wf-continue`/`wf-finish` 删除身份/绑定前置；`session-flow`/`quick-reference` 同步。
- [ ] `wf-delivery-discipline` 更新 S1b 删除面与兼容读取。
- [ ] `validate-wf-design.py`/`validate-skills.sh`/`check-doc-refs.py`。

## 5. 完成判据

- A1 `grep` 删除面通过；`identity_store.py` 不存在。
- A2–A5 新断言通过；A6 全量 runner + 单测通过。
- `git diff` 只含本任务路径；未提交。

## 6. 完成记录（2026-12-07）

- 删除 `identity_store.py`、`payload/hooks/codex-session-identity.py`；`dev-manifest` 同步移除，`units.json` 的模块表移除并重映射 r51r52/r61。
- `session.py` 从 622 行缩到 211 + `.wf-lock` 根三值（`Probe/state_of_root` 保留，供锁死进程判定）；删除 anchors/candidates/validate_session/session_key 身份校验/object_rotation/object_terminal/attachments/routes。
- `cli.py`：删除 `_auto_resolve`/`_anchor_resolve`/`_inflight_session`/`auto_session`/`_enforce_roots`/host-map/attachments/`_rotate_session`/`_establish_auto_session`/`_identity_facts`/`_pin_identity`/`_renew_activation`/`identity_ambiguous`；`session()` 只保留 stateless + `definition`/`run`/`review-context` 显式信封；`enable` 改 doctor（host 固定 dsh，只读 Trellis 诊断/警告，不写 activation/附件/路由）；`bind` 只写 `.wf/.runtime/last-object.json`（`authoritative:false`），不写 session-bindings；`status` 删 host_mapping/identity_source。
- `runs.py` 删除 attachment sync 与 inflight 写入歧义；`tasks.py` 删除 attachment sync。
- 测试：删除 `test_identity_store.py`、`test_wflib_session.py`、`scripts/tests/wf_identity/`、`test_w3_session_identity.py`、`test_identity_roots_registration.py`、`test_enable_guards_source.py`、`test_identity_exit_text.py`、`test_inflight_reuse_guard.py`、`test_rework_bind_scope.py`；移除 rotation 测试类；改写 cp2/cp5_b12/p5_v1/r82/r83/r84/r90 的身份/平台期望；删除 auto-identity/host-session/identity-platform/enable-disabled 五个 repro 并从 groups/coverage 移除。
- `bind-run` 改为核 hint（结束态也返回提示，不拒绝）；旧 `run` 系列 repro 全绿。
- 验证：`run_all.sh --full` = 57 套件 + 5 流程 + 85 repro，`fail=0 bad=0`，GATE-OK；`scripts/tests` 通过（见下）；`validate-skills`/`check-doc-refs` 待跑。
- 未提交；发行树留给人工版本批次。

### 6.1 最终验证

- `grep -R "identity_store\\|host-session-map\\|inflight_reuse" payload`：0 命中；`identity_store.py` 与 Codex 身份 hook 已删除。
- `scripts/tests`：`2642 tests OK (skipped=43)`。
- `run_all.sh --full`：57 套件 + 5 流程 + 85 repro，`fail=0 bad=0`，GATE-OK。
- `validate-wf-design.py` / `validate-skills.sh` / `check-doc-refs.py` / `git diff --check` 通过。
- `build-wf-release.py --verify` 仍因 payload 变化、发行版本 0.0.46 已打 tag 而不同；按仓库规则留给人工发行批次重建。
