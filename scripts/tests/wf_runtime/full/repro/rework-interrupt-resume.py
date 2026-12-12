#!/usr/bin/env python3
"""返工中断续做：沿用已登记意图（2026-11-30 复核 A1/01/06/F4）。

场景：
1. 动作 done 之后、收尾记录组提交之前中断；
2. R 已发布、T 尚未更新时中断；
3. 场景 2 之后换一份决定（只改 reason）重跑——必须拒绝，不混两份决定。

断言：重跑后 action.id 与 R id 均不变、只有一个 R、T paused/WIP、writer idle、
新会话可 bind R；换决定时结构化拒绝且不新建 R。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RWI"
ANCHOR_DONE = "    paused_for_handover = not same_instance"
ANCHOR_PUBLISH = ("            _publish_task_tree(ctx, directory, staging,\n"
                  "                               join(ctx.root, \".wf/templates/task\"), rework)")
ANCHOR_INTENT = ('            task, action = _start_task_action(\n'
                 '                ctx, path, task, "task.rework", holder, inputs,\n'
                 '                ["preflight_graph", "create_rework", "suspend_task", "pause_handover"])')
ANCHOR_STAGING = "    os.makedirs(staging, exist_ok=False)"


def _dump(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _reworks(project, task_id):
    out = []
    base = os.path.join(project, ".wf/tasks")
    for root, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        record = _dump(os.path.join(root, "task.json"))
        if record.get("rework_of") == task_id:
            out.append(record)
    return out


def _decision(path, task_id, reason="repro"):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human", "at": "2026-11-30T00:00:00.000000Z",
                    "subject": [task_id, "方案错"], "object_digest": "sha256:" + "a" * 64,
                    "choice": "返工", "reason": reason}], handle, ensure_ascii=False)


def scenario(label, anchor, decision_reason="repro", after=False):
    print("=== %s ===" % label)
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    task_id, task_dir = F.build_task(project, root, sid=SID)
    tasks_py = os.path.join(project, ".wf/lib/wflib/tasks.py")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        # 注入：忽略已登记意图（退回"每次重跑都新生成 R/动作"的旧行为）
        H.patch(tasks_py, "        if intent_active:\n            # 续做以",
                "        if False:\n            # 续做以")
    decision = os.path.join(root, "rework.json")
    _decision(decision, task_id, decision_reason)
    lines = anchor.split("\n")
    indent = len(lines[0]) - len(lines[0].lstrip())
    crash = " " * indent + "import os as _os; _os._exit(99)"
    inject = anchor + "\n" + crash if after else crash + "\n" + anchor
    H.patch(tasks_py, anchor, inject)
    try:
        H.cli(project, ["task-rework", "--task", task_id, "--decision", decision, "--json"],
              sid=SID, inputs={"generation": H.generation(project)})
        raise H.TargetFailure("中断注入未生效")
    except H.Precondition:
        pass
    H.patch(tasks_py, inject, anchor)
    task = _dump(os.path.join(task_dir, "task.json"))
    action_id = (task.get("action") or {}).get("id")
    rework_id = ((task.get("action") or {}).get("inputs") or {}).get("rework")
    before = [item.get("id") for item in _reworks(project, task_id)]
    return project, task_id, task_dir, decision, action_id, rework_id, before


def _assert_resume(project, task_id, task_dir, decision, action_id, rework_id, before):
    problems = []
    rc, payload = H.cli(project, ["task-rework", "--task", task_id, "--decision", decision, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        return [f"重跑未续做：{(payload or {}).get('code')} {(payload or {}).get('facts')}"]
    task = _dump(os.path.join(task_dir, "task.json"))
    if (task.get("action") or {}).get("id") != action_id:
        problems.append(f"action id 变了：{action_id} -> {(task.get('action') or {}).get('id')}")
    reworks = _reworks(project, task_id)
    if len(reworks) != 1 or reworks[0].get("id") != rework_id:
        problems.append(f"R id 不唯一/不固定：{before} -> {[item.get('id') for item in reworks]}")
    if task.get("paused") is not True:
        problems.append("T 未暂停")
    if not ((task.get("handoff") or {}).get("wip") or {}).get("paths"):
        problems.append("未保存 handoff.wip")
    writer = _dump(os.path.join(project, ".wf/writer.json"))
    if writer.get("state") not in (None, "idle"):
        problems.append(f"写权未释放：{writer.get('state')}")
    if os.path.exists(os.path.join(project, ".wf/.runtime/maintenance.json")):
        problems.append("维护标记未释放")
    if reworks:
        rc, payload = H.cli(project, ["status", "--task", reworks[0]["id"], "--json"], sid=SID + "-2")
        if rc != 0:
            problems.append(f"新会话无法定位 R：{(payload or {}).get('code')}")
    return problems


def check():
    problems = []
    # 1) 动作 done 后、释放前
    project, task_id, task_dir, decision, action_id, rework_id, before = \
        scenario("interrupt after action done", ANCHOR_DONE)
    problems += _assert_resume(project, task_id, task_dir, decision,
                               action_id, rework_id, before)
    # 2) R 已发布、T 未更新
    project, task_id, task_dir, decision, action_id, rework_id, before = \
        scenario("interrupt after publish before T update", ANCHOR_PUBLISH, after=True)
    problems += _assert_resume(project, task_id, task_dir, decision,
                               action_id, rework_id, before)
    # 1b) 意图已写、R 未发布（F7/01）
    project, task_id, task_dir, decision, action_id, rework_id, before = \
        scenario("interrupt after intent before publish", ANCHOR_INTENT, after=True)
    problems += _assert_resume(project, task_id, task_dir, decision,
                               action_id, rework_id, before)
    # 1c) staging 已建、发布未完成（01）
    project, task_id, task_dir, decision, action_id, rework_id, before = \
        scenario("interrupt after staging created", ANCHOR_STAGING, after=True)
    problems += _assert_resume(project, task_id, task_dir, decision,
                               action_id, rework_id, before)
    # 3) 同一断点后换决定 → 拒绝且不新建 R
    project, task_id, task_dir, decision, action_id, rework_id, before = \
        scenario("different decision after publish", ANCHOR_PUBLISH, after=True)
    changed = os.path.join(os.path.dirname(decision), "changed.json")
    _decision(changed, task_id, "换了个理由")
    rc, payload = H.cli(project, ["task-rework", "--task", task_id, "--decision", changed, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        problems.append(f"换决定仍续做：rc={rc} code={(payload or {}).get('code')}")
    if len(_reworks(project, task_id)) != 1:
        problems.append("换决定路径新建了第二个 R")
    task = _dump(os.path.join(task_dir, "task.json"))
    if (task.get("handoff") or {}).get("wip"):
        problems.append("换决定路径仍写了交接")
    if ((task.get("action") or {}).get("inputs") or {}).get("decision", {}).get("reason") != "repro":
        problems.append("已登记意图的决定被替换")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
