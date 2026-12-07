# 技术设计：S1 显式对象（S1a stateless 兼容层）

## 1. 核心思路

不改写 913 行身份机器，而是增加一个**stateless 对象身份**：当请求带显式 `--task`/`--run` 时，session key 直接由对象 id 派生；当 `task-new` 没有对象时，用 `project` 键。这样：

- 不依赖 `enable`/attachment/anchors/host-map；
- 不依赖 binding 文件：`load_binding` 对 `task:<id>`/`run:<id>` 返回由 key 派生的合成绑定；
- 现有 `load_binding`/`binding` 检查不需要逐个改；
- 旧 `enable`/`bind` 仍可运行，但不再是前置。

S1b 再把旧身份代码删除；S1a 先交付可运行契约。

## 2. 身份派生

```python
# Context
def _stateless_object(self):
    task = self.args.value("--task")
    if task:
        return "task", task
    run = self.args.value("--run")
    if run:
        return "run", run
    if getattr(self, "command", "") in ("task-new",):
        return "project", None
    return None, None

def _stateless_session(self):
    kind, ident = self._stateless_object()
    if kind is None:
        return None
    raw = f"wf-stateless-v1:{kind}:{ident or ''}"
    issued = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return {"provider": "wf", "identity": {"issued_id": issued},
            "activation": {"enabled": True, "start_source": "stateless",
                           "enabled_at": ...},
            "source": "stateless",
            "stateless": {"kind": kind, "id": ident}}
```

`session()` 在 `auto_session()` 返回 None 后使用 `_stateless_session()`；`required=False` 时返回 None。`require_activation()` 对 `source=="stateless"` 直接返回其 activation。

`_can_default_task()` 改为始终 `False`：写命令必须显式 `--task`；`_default_task_id` 不再被 dispatch 使用。`status` 等只读命令仍可无 `--task`，列出活动任务。

## 3. 绑定合成

`session_mod.load_binding(root, key)`：

- 先读文件；存在则原样返回（旧绑定/显式 bind 仍可读）。
- 文件不存在且 key 形如 `task:<id>` → 返回 `{id: key, object:{kind:"task", id}, instance_id:"stateless", identity:{...}, schema_version:1}`。
- `run:<id>` 同理。
- `project` 返回 `None`（task-new 用 writer 的 action，不需要对象绑定）。

`save_binding` 仍写文件；`bind` 对 `task:<id>` 会写一份真实提示文件，但不参与写入判定。`binding_owners` 等不需要改：显式 `--task` 路径不依赖 owner。

## 4. 命令影响

| 命令 | 影响 |
|---|---|
| `task-new` | 无 `--task`，stateless `project` session；现有 `cmd_task_new` 仍写 project binding；返回新 id。 |
| `task-approve`/`task-start`/`task-check`/`archive`/`stop`/`task-rework`/`task-replan`/`task-resume`/`task-pause`/`task-abandon`/`task-knowledge`/`task-curate`/`authorize`/`judgments` | 带 `--task` 时 stateless `task:<id>`；binding 合成；现有检查自然通过。缺 `--task` 时 `_can_default_task` 不再补，命令按用法报错。 |
| `task-reassess` | 带 `--task`；合成 binding 通过原“先核绑定”段。 |
| `bind` | `--task` 时写提示文件；不再影响默认。 |
| `status`/`ready`/`inspect`/`gate`/`review-status` | 无 `--task` 时只读列活动任务；有 `--task` 时 stateless 读该任务。 |
| `review-context`/`review-import`/`review-decide` | S1a 仍建议 reviewer 会话 `enable` 以获得独立 key；S2 改为 `(task, round, agent)`。显式 `--task` 路径可运行，但同任务多 reviewer 的 claim 可能共享 key，作为 S1a 已知限制登记。 |
| `run` 族 | `--run` 时合成 run binding；`run` 内部按现有逻辑。 |

## 5. 兼容

- 旧 `enable` 仍写 attachment/activation；有 activation 时 `session()` 走旧路径，行为不变。
- 旧 `bind` 仍写文件；`_can_default_task` 关闭后它只作提示。
- 旧 `activation_stale`/`inflight_reuse` 不影响显式 `--task` 路径；只影响不带 `--task` 的写命令（现在会直接报用法）。
- 旧 `session-bindings` 读取不变；`status` 仍可显示 binding history。
- 不迁移/删除旧记录。

## 6. 风险与回滚

- **风险**：`project` 键的 `task-new` pending intent 在两会话并发时可能互相覆盖；`.wf-lock` 串行化，S1b 改为任务级 action id。
- **风险**：review claim 共享 key；S1a 登记为已知限制，S2 修。
- **风险**：测试大量依赖 `enable` 的 `WF_NOT_ENABLED`；先加 stateless 允许测试，再改旧期望。
- **回滚**：只改 `cli.py`、`session.py`、skills/流程；`git diff` 为空即回滚完成；不触碰数据。

## 7. 验收映射

- A1/A2/A3/A4/A5 由 `scripts/tests/wf_runtime/test_explicit_object.py`（新增）与现有 CLI 测试覆盖。
- A6 由 `validate-skills.sh`/`check-doc-refs.py` + 全量测试覆盖。
