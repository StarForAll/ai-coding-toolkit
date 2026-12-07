#!/usr/bin/env python3
"""机械修订后的人工验收草稿版本（2026-11-30 复核 07）。

green：`choice=机械修订` 接链后，`task-check --decision-draft` 的 `plan_version`
       等于 `status --json` 的 `facts.task.plan_version`（等价链归一值）。
red：注入「草稿取 plan.version」→ 两者不等，目标断言变红。
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-MDV"
OLD = '        plan_version = normalized_plan_version(task_record) or plan.get("version")'
NEW = '        plan_version = plan.get("version")  # 注入：未归一'


def _dump(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _build(project, root):
    if not os.path.isfile(os.path.join(project, ".wf", "project-config.json")):
        H.ensure_project_config(project)
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", "机械修订草稿",
                                  "--template", os.path.join(project, ".wf/templates/task"), "--json"],
                        sid=SID)
    if rc != 0:
        raise H.Precondition(f"task-new failed: {payload}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    block = {"schema_version": 1, "touch_paths": ["pkg/**"],
             "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1",
                                "invocation": {"kind": "manual", "criterion": "人核对四舍五入"},
                                "content_paths": ["pkg/a.py"], "required": True,
                                "consume_at": "check"}]}
    prd = f"# 机械修订草稿\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w").write(f"# {name}\n\n内容。\n")
    path = os.path.join(root, "approve.json")
    approve = {"source": "human", "at": "2026-11-30T00:00:00.000000Z",
               "subject": f"approve {task_id}",
               "object_digest": "sha256:" + hashlib.sha256(prd.encode()).hexdigest(),
               "choice": "approve", "reason": "repro",
               "artifacts": H.plan_artifacts(project, f"approve {task_id}")}
    json.dump([approve], open(path, "w"), ensure_ascii=False)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/a.py"), "w").write("a\n")
    open(os.path.join(project, "pkg/b.py"), "w").write("b\n")
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"approve failed: {payload}")
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"start failed: {payload}")
    return task_id, task_dir


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)
    task_id, task_dir = _build(project, root)
    prd = os.path.join(task_dir, "prd.md")
    with open(prd, encoding="utf-8") as handle:
        text = handle.read()
    with open(prd, "w", encoding="utf-8") as handle:
        handle.write(text.replace("# 机械修订草稿", "# 机械修订草稿（改标题）"))
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--draft", "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    entries = ((payload or {}).get("facts") or {}).get("draft") or []
    mechanical = next((dict(item) for item in entries
                       if item.get("choice") == "机械修订"), None)
    if mechanical is None:
        raise H.TargetFailure(f"草稿未给机械修订条目：{(payload or {}).get('code')}")
    mechanical["source"] = "human:repro"
    mechanical["reason"] = "只改标题"
    path = os.path.join(root, "mechanical.json")
    json.dump([mechanical], open(path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.TargetFailure(f"机械修订失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    rc, status = H.cli(project, ["status", "--task", task_id, "--json"], sid=SID)
    normalized = (((status or {}).get("facts") or {}).get("task") or {}).get("plan_version")
    rc, draft = H.cli(project, ["task-check", "--task", task_id, "--decision-draft", "--json"], sid=SID)
    version = ((draft or {}).get("facts") or {}).get("plan_version")
    if not normalized or version != normalized:
        raise H.TargetFailure(f"草稿版本未归一：draft={version} normalized={normalized}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
