#!/usr/bin/env python3
"""替换决定的绑定核验（2026-11-30 复核 08）。

green：subject 不含任务 id 或 object_digest 不是当前规划/PRD 摘要 → 预览与应用都拒绝，
       T 未归档、未建 S；正确决定通过。
red：注入「不核 object_digest」→ 过期摘要也放行，目标断言变红。
"""

import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RPB"
OLD = '        if supplied_digest not in accepted:'
NEW = '        if False:  # 注入：不核摘要'


def _decision(path, subject, digest, touch_paths=("pkg/**",), task=True):
    entry = {"source": "human", "at": "2026-11-30T00:00:00.000000Z",
             "subject": subject, "object_digest": digest, "choice": "替换",
             "reason": "换人重做", "touch_paths": list(touch_paths)}
    if task is not None:
        entry["task"] = task if isinstance(task, str) else subject[0] if isinstance(subject, list) and subject else task
    json.dump([entry], open(path, "w"), ensure_ascii=False)


def _preview_ready(project, task_id, rel):
    """用公开预览生成完整关系/内容身份的决定草稿，再只补人填字段。"""
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--decision", rel,
                                  "--preview", "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or facts.get("preview") is not True:
        raise H.TargetFailure(f"替换预览失败：rc={rc} code={(payload or {}).get('code')}")
    draft = dict(facts.get("decision_draft") or {})
    draft["source"] = "human"
    draft["reason"] = "换人重做"
    disposition = facts.get("disposition_draft")
    if isinstance(disposition, dict):
        changes = []
        for item in disposition.get("changes") or []:
            entry = dict(item)
            entry["action"] = "commit"
            entry["reason"] = "提交已展示成果"
            changes.append(entry)
        disposition = dict(disposition, changes=changes)
        draft["disposition"] = disposition
    json.dump([draft], open(rel, "w"), ensure_ascii=False)


def _find_task(project, task_id):
    base = os.path.join(project, ".wf/tasks")
    for root, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        with open(os.path.join(root, "task.json"), encoding="utf-8") as handle:
            record = json.load(handle)
        if record.get("id") == task_id:
            return record
    return None


def _task_dirs(project):
    base = os.path.join(project, ".wf/tasks")
    out = []
    for name in os.listdir(base):
        if name.startswith(".staging-") or name == "archive":
            continue
        out.append(name)
    return out


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)
    task_id, task_dir = F.build_task(project, root, title="被替换的任务", sid=SID)
    digest = "sha256:" + hashlib.sha256(
        open(os.path.join(task_dir, "prd.md"), "rb").read()).hexdigest()
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task_id}"],
                   cwd=project, check=True, capture_output=True)
    before = set(_task_dirs(project))

    # 已批准后编辑 PRD 不重批：新 PRD 摘要不是"当前批准对象"，不得作为替换依据
    prd = os.path.join(task_dir, "prd.md")
    with open(prd, encoding="utf-8") as handle:
        text = handle.read()
    with open(prd, "w", encoding="utf-8") as handle:
        handle.write(text.replace('"x"', '"x-edited"'))
    edited_digest = "sha256:" + hashlib.sha256(
        open(prd, "rb").read()).hexdigest()

    def run(args, decision):
        return H.cli(project, args + ["--task", task_id, "--decision", decision, "--json"],
                     sid=SID, inputs={"generation": H.generation(project)})

    problems = []
    path = os.path.join(root, "wrong-subject.json")
    _decision(path, ["替换"], digest, task=None)
    rc, payload = run(["task-replace", "--preview"], path)
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"错误 subject 的预览未拒：rc={rc} code={(payload or {}).get('code')}")
    path = os.path.join(root, "edited-prd.json")
    _decision(path, [task_id, "替换"], edited_digest)
    rc, payload = run(["task-replace", "--preview"], path)
    if rc == 0:
        raise H.TargetFailure(f"编辑 PRD 后的预览未拒：{(payload or {}).get('code')}")
    if (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"编辑 PRD 后的预览拒绝码不符：{(payload or {}).get('code')}")
    rc, payload = run(["task-replace"], path)
    if rc == 0:
        raise H.TargetFailure(f"编辑 PRD 后的替换未拒：{(payload or {}).get('code')}")
    if (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"编辑 PRD 后的替换拒绝码不符：{(payload or {}).get('code')}")
    with open(prd, "w", encoding="utf-8") as handle:
        handle.write(text)
    path = os.path.join(root, "wrong-digest.json")
    _decision(path, [task_id, "替换"], "sha256:" + "0" * 64)
    rc, payload = run(["task-replace"], path)
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"错误摘要的替换未拒：rc={rc} code={(payload or {}).get('code')}")
    after = set(_task_dirs(project))
    if after != before:
        problems.append(f"拒绝路径仍写入了任务目录：{sorted(after - before)}")
    # 正确决定：预览通过，并取得完整关系/内容身份后正式执行
    good = os.path.join(root, "good.json")
    _decision(good, [task_id, "替换"], digest)
    rc, payload = run(["task-replace", "--preview"], good)
    if rc != 0 or not ((payload or {}).get("facts") or {}).get("preview"):
        problems.append(f"正确决定的预览未通过：{(payload or {}).get('code')}")
    _preview_ready(project, task_id, good)
    # 正确决定：应用通过，T 异常归档
    rc, payload = run(["task-replace"], good)
    if rc != 0:
        problems.append(f"正确决定的替换失败：{(payload or {}).get('code')}")
    else:
        record = _find_task(project, task_id)
        if record.get("terminal") != "abnormal":
            problems.append(f"T 未异常归档：{record.get('terminal')}")
    # 续做：S 发布后、重连前中断，重跑必须复用同一 S（复核 15）
    root2, _l2, _p2 = H.stage()
    project2 = H.deploy(root2)
    task2, task_dir2 = F.build_task(project2, root2, title="中断替换", sid=SID + "-2")
    digest2 = "sha256:" + hashlib.sha256(
        open(os.path.join(task_dir2, "prd.md"), "rb").read()).hexdigest()
    subprocess.run(["git", "add", "-A"], cwd=project2, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task2}"],
                   cwd=project2, check=True, capture_output=True)
    good2 = os.path.join(root2, "good2.json")
    _decision(good2, [task2, "替换"], digest2)
    _preview_ready(project2, task2, good2)
    tasks_py2 = os.path.join(project2, ".wf/lib/wflib/tasks.py")
    anchor = ("            _publish_task_tree(ctx, directory, staging,\n"
              "                               join(ctx.root, \".wf/templates/task\"), successor)")
    H.patch(tasks_py2, anchor, anchor + "\n            import os as _os; _os._exit(99)")
    try:
        H.cli(project2, ["task-replace", "--task", task2, "--decision", good2, "--json"],
              sid=SID + "-2", inputs={"generation": H.generation(project2)})
        problems.append("替换中断注入未生效")
    except H.Precondition:
        pass
    H.patch(tasks_py2, anchor + "\n            import os as _os; _os._exit(99)", anchor)
    record2 = json.load(open(os.path.join(task_dir2, "task.json"), encoding="utf-8"))
    original = ((record2.get("action") or {}).get("inputs") or {}).get("successor")
    if not original:
        problems.append("中断后 T 未保留 replace 意图")
    pending_op = record2.get("pending_operation") or {}
    po_inputs = (pending_op.get("action") or {}).get("inputs") or {}
    if (pending_op.get("operation") != "task.replace" or not po_inputs.get("relation")
            or ((pending_op.get("plan") or {}).get("segments") is None)):
        problems.append(f"S 已发布窗口的 pending_operation 未提前持久化完整固定意图：{pending_op.get('operation')}")
    rc, payload = H.cli(project2, ["task-replace", "--task", task2, "--decision", good2, "--json"],
                        sid=SID + "-2", inputs={"generation": H.generation(project2)})
    if rc != 0:
        problems.append(f"替换中断重跑失败：{(payload or {}).get('code')}")
    else:
        facts2 = (payload or {}).get("facts") or {}
        if facts2.get("successor") != original:
            problems.append(f"重跑换了继任者：{original} -> {facts2.get('successor')}")
    live = []
    base = os.path.join(project2, ".wf/tasks")
    for path, _dirs, files in os.walk(base):
        if "task.json" not in files:
            continue
        rec = json.load(open(os.path.join(path, "task.json"), encoding="utf-8"))
        if (rec.get("id") != task2 and rec.get("rework_of") is None
                and rec.get("status") != "archived"):
            live.append(rec.get("id"))
    if len(live) != 1:
        problems.append(f"活动区继任者不是 1 个：{live}")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
