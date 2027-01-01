#!/usr/bin/env python3
"""返工中断续做：已发布的返工被重入复用（当前契约 `tasks.py::cmd_task_rework`）。

当前恢复/幂等路径（2026-12 复核）：
- R 已发布后中断（崩溃），重入 `task-rework` 必须找到同一份未归档返工（`_pending_rework`），
  返回 `resumed=true`、同一 R id，不建第二个；
- 重入带 `--pause` 时补做暂停（原任务 `paused=true`、`pause_reason.rework == R`），
  不带 `--pause` 时原任务保持未暂停；
- 换一份决定重入：当前入口只按"未归档返工"续做，仍复用同一 R（不比较决定内容），
  不新建第二个 R。

注入形态 = 不认已登记的返工（`existing = None`，退回"每次重跑都新建 R"）→ 目标断言变红。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RWI"
AT = "2026-11-30T00:00:00.000000Z"
ZERO_DIGEST = "sha256:" + "a" * 64

ANCHOR_PUBLISH = ("            _publish_task_tree(ctx, directory, staging,\n"
                  "                               join(ctx.root, \".wf/templates/task\"), rework)")

FROM = '        existing = _pending_rework(ctx.root, task_id)'
TO = '        existing = None  # 注入：不认已登记的返工'


def _dump(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _reworks(project, task_id):
    out = []
    base = os.path.join(project, ".wf/tasks")
    for path, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        record = _dump(os.path.join(path, "task.json"))
        if record.get("rework_of") == task_id:
            out.append(record)
    return out


def _decision(path, task_id, reason="repro"):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human", "at": AT,
                    "subject": [task_id, "方案错"], "task": task_id,
                    "object_digest": ZERO_DIGEST,
                    "choice": "返工", "reason": reason}], handle, ensure_ascii=False)
    return path


def scenario(label, pause=False, decision_reason="repro"):
    print("=== %s ===" % label)
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    task_id, task_dir = F.build_task(project, root, sid=SID)
    tasks_py = os.path.join(project, ".wf/lib/wflib/tasks.py")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(tasks_py, FROM, TO)
    decision = _decision(os.path.join(root, "rework.json"), task_id, decision_reason)
    crash = " " * 12 + "import os as _os; _os._exit(99)"
    inject = ANCHOR_PUBLISH + "\n" + crash
    H.patch(tasks_py, ANCHOR_PUBLISH, inject)
    args = ["task-rework", "--task", task_id, "--decision", decision, "--json"]
    if pause:
        args.insert(-1, "--pause")
    try:
        H.cli(project, args, sid=SID, inputs={"generation": H.generation(project)})
        raise H.TargetFailure("中断注入未生效")
    except H.Precondition:
        pass
    H.patch(tasks_py, inject, ANCHOR_PUBLISH)
    published = [item.get("id") for item in _reworks(project, task_id)]
    if len(published) != 1:
        raise H.Precondition(f"中断后应已发布 1 个返工：{published}")
    return project, task_id, task_dir, decision, published[0], pause


def _assert_resume(project, task_id, task_dir, decision, rework_id, pause):
    problems = []
    args = ["task-rework", "--task", task_id, "--decision", decision, "--json"]
    if pause:
        args.insert(-1, "--pause")
    rc, payload = H.cli(project, args, sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        return [f"重跑未续做：{(payload or {}).get('code')} {(payload or {}).get('facts')}"]
    facts = (payload or {}).get("facts") or {}
    if facts.get("resumed") is not True:
        problems.append(f"重跑未报 resumed：{facts.get('resumed')}")
    if facts.get("rework") != rework_id:
        problems.append(f"重跑换了返工 id：{rework_id} -> {facts.get('rework')}")
    reworks = _reworks(project, task_id)
    if [item.get("id") for item in reworks] != [rework_id]:
        problems.append(f"R 不唯一：{[item.get('id') for item in reworks]}")
    task = _dump(os.path.join(task_dir, "task.json"))
    if pause:
        if task.get("paused") is not True:
            problems.append("重跑 --pause 后 T 未暂停")
        if ((task.get("pause_reason") or {}).get("rework")) != rework_id:
            problems.append(f"暂停原因未登记返工 id：{task.get('pause_reason')}")
    elif task.get("paused"):
        problems.append("未带 --pause 时 T 不应被暂停")
    return problems


def check():
    problems = []
    # 1) R 已发布后中断，重入复用同一 R
    project, task_id, task_dir, decision, rework_id, pause = \
        scenario("interrupt after rework publish")
    problems += _assert_resume(project, task_id, task_dir, decision, rework_id, pause)
    # 2) R 已发布后中断，带 --pause 重入：复用同一 R 并补做暂停
    project, task_id, task_dir, decision, rework_id, pause = \
        scenario("interrupt after publish, resume with --pause", pause=True)
    problems += _assert_resume(project, task_id, task_dir, decision, rework_id, pause)
    # 3) 换一份决定重入：当前入口仍复用同一 R，不新建第二个
    project, task_id, task_dir, decision, rework_id, pause = \
        scenario("different decision after publish")
    changed = os.path.join(os.path.dirname(decision), "changed.json")
    _decision(changed, task_id, "换了个理由")
    rc, payload = H.cli(project, ["task-rework", "--task", task_id, "--decision", changed, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        problems.append(f"换决定重入失败：{(payload or {}).get('code')}")
    else:
        facts = (payload or {}).get("facts") or {}
        if facts.get("resumed") is not True or facts.get("rework") != rework_id:
            problems.append(f"换决定重入未复用同一 R：{facts.get('rework')} resumed={facts.get('resumed')}")
    if [item.get("id") for item in _reworks(project, task_id)] != [rework_id]:
        problems.append(f"换决定重入新建了第二个 R：{[item.get('id') for item in _reworks(project, task_id)]}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
