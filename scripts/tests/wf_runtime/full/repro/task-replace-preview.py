#!/usr/bin/env python3
"""替换预览：`task-replace --preview` 只读回显当前继任链接（`tasks.py::cmd_task_replace`）。

当前契约（2026-12 复核）：
1. 预览只读：回显 `facts.successor`/`facts.replaced_by`（无链接时为空），`facts.preview=true`；
2. 预览**零写入**：不建继任任务、不改 T 的记录；预览不消费决定文件（只回显现状）；
3. 正式替换后，预览回显新的 successor/replaced_by。

注入形态 = 预览漏掉当前继任链接（模拟"预览只给空壳回显"）→ 目标断言 3 变红。
"""

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-RPV"
AT = "2026-11-12T00:00:00.000000Z"

FROM = '''            facts={"task": task_id, "successor": task.get("successor_id"),
                   "replaced_by": task.get("replaced_by"),
                   "preview": True,'''
TO = '''            facts={"task": task_id, "successor": None,
                   "replaced_by": None,
                   "preview": True,'''


def _draft_digest(project, task_id):
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--draft", "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-replace --draft 失败：{(payload or {}).get('code')}")
    draft = ((payload or {}).get("facts") or {}).get("draft") or []
    digest = draft[0].get("object_digest") if draft else None
    if not digest:
        raise H.Precondition(f"task-replace --draft 未回显 object_digest：{payload}")
    return digest


def _decision(path, task_id, digest):
    json.dump([{"source": "human", "at": AT, "subject": [task_id, "替换"],
                "task": task_id, "object_digest": digest,
                "choice": "替换", "reason": "换人重做"}],
              open(path, "w"), ensure_ascii=False)
    return path


def _task_dirs(project):
    base = os.path.join(project, ".wf/tasks")
    return {name for name in os.listdir(base)
            if name != "archive" and not name.startswith(".staging-")}


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), FROM, TO)
    task_id, task_dir = F.build_task(project, root, title="被替换的任务", sid=SID)
    subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", f"wf: deliver\n\nwf-task: {task_id}"],
                   cwd=project, check=True, capture_output=True)

    record_path = os.path.join(task_dir, "task.json")
    before_record = open(record_path, "rb").read()
    before_dirs = _task_dirs(project)

    def preview():
        return H.cli(project, ["task-replace", "--task", task_id, "--preview", "--json"],
                     sid=SID, inputs={"generation": H.generation(project)})

    problems = []
    # ① 替换前：预览只读，无继任链接
    rc, payload = preview()
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or facts.get("preview") is not True:
        raise H.TargetFailure(f"预览失败：rc={rc} code={(payload or {}).get('code')}")
    if facts.get("task") != task_id:
        problems.append(f"预览未回显当前任务：{facts.get('task')}")
    if facts.get("successor") or facts.get("replaced_by"):
        problems.append(f"替换前不应有继任链接：{facts.get('successor')}/{facts.get('replaced_by')}")
    if open(record_path, "rb").read() != before_record:
        problems.append("预览改写了 T 的记录（应零写入）")
    if _task_dirs(project) != before_dirs:
        problems.append(f"预览新建了任务目录（应零写入）：{sorted(_task_dirs(project) - before_dirs)}")

    # ② 正式替换（决定绑定任务）建立继任链接
    good = _decision(os.path.join(root, "good.json"), task_id,
                     _draft_digest(project, task_id))
    rc, payload = H.cli(project, ["task-replace", "--task", task_id, "--decision", good, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.TargetFailure(f"replace 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    successor_id = ((payload or {}).get("facts") or {}).get("successor")
    if not successor_id:
        raise H.TargetFailure("未返回继任者 id")
    after_record = open(record_path, "rb").read()
    after_dirs = _task_dirs(project)

    # ③ 替换后：预览回显新的 successor/replaced_by，且仍零写入
    rc, payload = preview()
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or facts.get("preview") is not True:
        raise H.TargetFailure(f"预览失败：rc={rc} code={(payload or {}).get('code')}")
    if facts.get("successor") != successor_id:
        problems.append(f"预览未回显继任者（目标断言）：{facts.get('successor')}")
    if facts.get("replaced_by") != successor_id:
        problems.append(f"预览未回显 replaced_by（目标断言）：{facts.get('replaced_by')}")
    if open(record_path, "rb").read() != after_record:
        problems.append("预览改写了 T 的记录（应零写入）")
    if _task_dirs(project) != after_dirs:
        problems.append(f"预览新建了任务目录（应零写入）：{sorted(_task_dirs(project) - after_dirs)}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
