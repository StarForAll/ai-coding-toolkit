"""actions.py — 动作意图、幂等键与重入四态（机制稿 §5.1、§5.2）。"""

from __future__ import annotations

from . import records

STATES = ("prepared", "applying", "persist_pending", "done")
STEP_STATES = ("pending", "done")


def step_shape_problem(action):
    """动作步骤的唯一形状：`{"id","state"}` 对象列表（当前 schema 判据）。

    字符串步骤是已删除的旧写法：读取侧遇到它按当前 schema 错误拒绝，不再就地转换。
    没有 `steps` 字段的动作不是"旧写法"，按空步骤集处理。
    """
    if not isinstance(action, dict) or "steps" not in action:
        return None
    steps = action.get("steps")
    if not isinstance(steps, list):
        return "action steps must be a list of {id,state} objects"
    for item in steps:
        if (not isinstance(item, dict)
                or not isinstance(item.get("id"), str) or not item["id"].strip()
                or item.get("state") not in STEP_STATES):
            return "action step must be an {id,state} object with a known state"
    return None


def record_action_problem(record):
    """记录里动作步骤的形状核验（task/run 记录读取侧共用）。

    覆盖记录自身的 `action` 与未完成操作快照 `pending_operation.action`：当前 schema 下
    步骤只接受 `{"id","state"}` 对象列表，字符串步骤旧写法按记录错误拒绝（不就地转换）。
    """
    if not isinstance(record, dict):
        return None
    problem = step_shape_problem(record.get("action"))
    if problem:
        return problem
    pending = record.get("pending_operation")
    if isinstance(pending, dict):
        problem = step_shape_problem(pending.get("action"))
        if problem:
            return problem
    return None


def normalize_inputs(inputs: dict) -> list:
    """[{name, value}]，按 name 的 UTF-8 字节序去重排序。"""
    pairs = [{"name": name, "value": value} for name, value in (inputs or {}).items()]
    return sorted(pairs, key=lambda entry: entry["name"].encode("utf-8"))


def inputs_digest(inputs: dict) -> str:
    return records.H("wf-action-inputs-v1", normalize_inputs(inputs))


def owner_ref(kind, ident, scope_ref):
    """动作 owner 的规范形状（会话/维护共用；`scope_ref` 是授权范围引用）。"""
    return {"kind": kind, "id": ident, "scope_ref": scope_ref}


def action_id(owner_ref, base_revision: int, kind: str, inputs: dict, approval_ref) -> str:
    payload = {
        "owner_ref": owner_ref,
        "base_revision": int(base_revision),
        "kind": kind,
        "normalized_inputs": normalize_inputs(inputs),
        "approval_ref": approval_ref,
    }
    return records.H("wf-action-v1", payload)


def head_of(root):
    """只读 HEAD；无 HEAD 或不可用返回 None。"""
    import subprocess

    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value or None


def new_action(
    kind: str,
    owner_ref: dict,
    base_revision: int,
    inputs: dict,
    *,
    scope=None,
    decision_refs=None,
    targets=None,
    steps=None,
    head_before=None,
    approval_ref=None,
) -> dict:
    return {
        "id": action_id(owner_ref, base_revision, kind, inputs, approval_ref),
        "kind": kind,
        "scope": scope,
        "decision_refs": list(decision_refs or []),
        "base_revision": int(base_revision),
        "head_before": head_before,
        "inputs_digest": inputs_digest(inputs),
        # 意图本体也要留：恢复时需要取值而不只是校验摘要
        "inputs": dict(inputs or {}),
        "targets": targets or [],
        # `steps` 的唯一形状：`{"id","state"}` 列表（写入流程与入口都在这一步之后按 id 标状态）。
        # 早先这里存的是步骤名字，另有多处再改写成字典——同一字段两种形状，按名比较全部失效。
        "steps": [{"id": str(step), "state": "pending"} for step in (steps or [])],
        "next_step": (str(steps[0]) if steps else None),
        "state": "prepared",
        "result": None,
    }


def current(record):
    action = record.get("action") if isinstance(record, dict) else None
    return action if isinstance(action, dict) else None


def pending(record):
    """返回未完成动作（state != done）；无则 None。"""
    action = current(record)
    if action and action.get("state") != "done":
        return action
    return None


def complete(action, summary=None):
    action = dict(action)
    problem = step_shape_problem(action)
    if problem:
        raise records.RecordInvalid(problem)
    # 收尾即"全部步骤完成"：状态与步骤不再各说一套
    action["steps"] = [dict(item, state="done") for item in action.get("steps") or []]
    action["state"] = "done"
    action["next_step"] = None
    action["result"] = {"summary": summary, "failure": None}
    return action


def fail(action, failure: str):
    action = dict(action)
    action["state"] = "applying"
    action["result"] = {"summary": None, "failure": failure}
    return action
