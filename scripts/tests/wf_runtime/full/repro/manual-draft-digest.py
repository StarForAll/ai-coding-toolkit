#!/usr/bin/env python3
"""人工验证草稿的分项摘要（2026-11-30 复核 A4）。

场景：manual 验证声明 `content_paths=["pkg/a.py"]`，交付集合另有 `pkg/b.py`。
`task-check --decision-draft` 的 `content_digest` 必须等于 `status` 的
`delivery.item_content_digests["v1"]`，否则照草稿填的首次 Check 必 `not_run`。

red：注入"manual 项一律填全任务摘要"（旧行为）→ 两项摘要不等，目标断言变红。
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-MDG"
OLD = ("            # 声明 content_paths 时 Check 核分项摘要（与同入口的直接验收分支同一实现，\n"
       "            # 2026-11-30 复核 A4）：填全任务摘要会首次必 not_run。\n"
       "            item_digest = _check_mod._verification_content_digest(\n"
       "                ctx, task_record, item, content_digest)")
NEW = "            item_digest = content_digest  # 注入：全任务摘要"


def _build(project, root):
    if not os.path.isfile(os.path.join(project, ".wf", "project-config.json")):
        H.ensure_project_config(project)
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", "manual 草稿",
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
    prd = f"# manual 草稿\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w").write(f"# {name}\n\n内容。\n")
    path = os.path.join(root, "approve.json")
    digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
    approve = {"source": "human", "at": "2026-11-30T00:00:00.000000Z",
               "subject": f"approve {task_id}", "object_digest": digest, "choice": "approve",
               "reason": "repro", "artifacts": H.plan_artifacts(project, f"approve {task_id}")}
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
    return task_id


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)
    task_id = _build(project, root)
    rc, status = H.cli(project, ["status", "--task", task_id, "--json"], sid=SID)
    delivery = (((status or {}).get("facts") or {}).get("delivery") or {})
    item_digest = (delivery.get("item_content_digests") or {}).get("v1")
    rc, draft = H.cli(project, ["task-check", "--task", task_id, "--decision-draft", "--json"], sid=SID)
    entry = (((draft or {}).get("facts") or {}).get("draft") or [{}])[0]
    if rc != 0:
        raise H.TargetFailure(f"decision-draft 失败：{(draft or {}).get('code')}")
    if not item_digest:
        raise H.TargetFailure("status 未给出 item_content_digests[v1]")
    if entry.get("content_digest") != item_digest:
        raise H.TargetFailure(
            f"草稿摘要不是分项摘要：draft={str(entry.get('content_digest'))[:20]} "
            f"item={str(item_digest)[:20]}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
