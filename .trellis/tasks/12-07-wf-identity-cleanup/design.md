# 技术设计：wf 身份机器清理（S1b）

## 1. 目标形态

```
命令 + 显式 --task/--run
  -> Context.session(): stateless 对象会话（task:<id>/run:<id>/project）
  -> Context.key(): 同一对象键（只作记录归属/侧车命名）
  -> 读写：任务/实例记录 + .wf-lock
```

没有“这个聊天是谁”的中间层；对象由命令行给出，记录由对象 id 定位，并发由 `.wf-lock` 串行化。

## 2. 模块删除与保留

### 2.1 删除

- `identity_store.py`：anchors/routes、attachments、host-map 全部删除。
- `session.py` 中的 `validate_session`、`session_key`、`IdentityError`、`archive_binding`、`object_terminal_state`、`object_rotation_ready`、`check_platforms`、`binding_owners` 的判定用途。
- `cli.py` 中的 `auto_session`、`_resolution`、`inflight_reuse` 分支、`explicit_session` 的 host-map 分支、`enable` 的 activation/附件/路由写入、`status` 的 `host_mapping`/`identity_source`/`object_owners`。
- `runs.py`/`tasks.py` 中对 identity_store 的引用（仅保留旧记录读取，如需）。

### 2.2 保留

- `session.py` 只保留对象键与可丢弃侧车：`load_binding`（读旧绑定或合成对象指针）、`runtime_path`/`load_runtime`/`update_runtime`、`new_instance_id`、`pending_action`（改为任务级，见 §4）。
- `bind` 写 `.wf/.runtime/last-object`；`status` 可读它作提示，但写命令不读。
- `enable` 是 doctor：安装/Trellis/Git/平台检查，返回 `facts`；不写任何判定字段。
- `.wf-lock` 原样保留。

## 3. 命令面

| 命令 | 对象来源 | 说明 |
|---|---|---|
| 写命令（task-*、archive、stop、spec-update、review-*） | 必填 `--task`/`--run` | 缺则 `WF_USAGE_INVALID` |
| `status` | 可选 `--task` | 缺省列 `active_tasks` |
| `gate` | 可选 `--task`/`--run` | 缺省 `bound:false` |
| `spec` | 可选 `--task` | 纯读取；有任务时写读取回执 |
| `task-new` | project 键 | 返回 id，不绑定 |
| `bind` | `--task`/`--run` | 只写 last-object 提示；旧绑定只读 |
| `enable` | 无 | doctor；不写 activation |

## 4. 任务级动作身份

- `task-new` 的 pending intent 不再写 session 侧车；任务创建本身由 `.wf-lock` 保护，失败按任务目录是否已出现恢复（已有 `task.create` action 可复用）。
- `task-start`/`task-check`/`archive` 已有任务记录 action id；删除 session `pending_action` 后，重入只按任务记录恢复。
- 若某命令确实需要跨调用缓存，放 `.wf/.runtime/<task-id>/<name>.json`，不按会话命名。

## 5. 审查槽位

- claim 路径改为 `.wf/.runtime/review-claims/<task>/round-<n>/<agent>.json`；内容只含 `task/round/agent/status/path`。
- `review-context` 仍用 `--as <cli>` 或显式信封 `host_id` 得到 agent；claim 读写用 `(task,round,agent)`，与 session 无关。
- `.wf-lock` 保护 claim 的 create/update；报告完成状态写 claim，不写 session 侧车。

## 6. 兼容

- 旧 `session-bindings/*.json`、`anchors.json`、`attachments/*.json`、`host-session-map/*` 可读为 `legacy_*` 事实；不删除历史文件，不参与判定。
- 旧 `enable`/`bind` 命令仍可执行，但输出说明退役语义。
- 旧 activation/enable 记录不阻断 `--task` 写入。

## 7. 验证

- `grep` 删除面（A1）。
- 新契约单测：无 enable 全流程、两会话显式任务、旧文件只读、bind 提示、claim 三元组。
- `scripts/tests` + `run_all.sh --full` 全绿；删除的旧测试有替代断言。
