#!/usr/bin/env python3
"""同批 replan 的草稿可绑定、拒绝分支给结构化出口（2026-11-30 复核 A3）。

green：`task-approve --draft` 的 `combined_replan.plan_version` 与新批准同批提交返回 WF_OK；
       错误 replan 摘要返回 `WF_RECORD_INVALID` JSON（不再是解释器崩溃）。
red：注入"候选只认按当前 PRD 重算的版本"（旧行为）→ 跟随草稿的 plan_version 被拒。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-CRD"
OLD = "    candidates = [item for item in (normalized_plan_version(task), current_version,"
NEW = "    candidates = [item for item in (current_version,"


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    task_id, task_dir = F.build_task(project, root, sid=SID)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)
    prd_path = os.path.join(task_dir, "prd.md")
    with open(prd_path, encoding="utf-8") as handle:
        text = handle.read()
    with open(prd_path, "w", encoding="utf-8") as handle:
        handle.write(text.replace('"x"', '"x-edited"'))
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--draft", "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    combined = facts.get("combined_replan") or {}
    problems = []
    if rc != 0 or not combined.get("available"):
        problems.append(f"草稿未给出 combined_replan：{(payload or {}).get('code')} {facts}")
        raise H.TargetFailure("；".join(problems))
    entry = dict((facts.get("draft") or [{}])[0])
    entry["source"] = "human:repro"
    entry["reason"] = "改方案"
    wrong = {"source": "human:repro", "at": "2026-11-30T00:00:00.000000Z",
             "subject": f"replan {task_id}", "object_digest": "sha256:" + "0" * 64,
             "choice": "replan", "reason": "repro"}
    path = os.path.join(root, "combined.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([wrong, entry], handle, ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc == 70 or payload is None:
        problems.append("错误 replan 摘要触发解释器崩溃/无 JSON")
    elif (payload or {}).get("code") != "WF_RECORD_INVALID":
        problems.append(f"错误 replan 摘要未给 WF_RECORD_INVALID：{(payload or {}).get('code')}")
    good = dict(wrong, object_digest=combined.get("plan_version"))
    # 有效 replan + 过期的新批准：保留回 Plan（人裁 A），错误 facts 必须标注已应用的 replan
    stale = dict(entry, object_digest="sha256:" + "0" * 64)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([good, stale], handle, ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    if rc == 0 or (payload or {}).get("code") != "WF_APPROVAL_MISSING":
        problems.append(f"过期新批准未拒：rc={rc} code={(payload or {}).get('code')}")
    if facts.get("replan_applied") is not True or facts.get("phase") != "plan":
        problems.append(f"失败 facts 未标注 replan 已应用/回 Plan：{facts}")
    if not facts.get("recovery"):
        problems.append("失败 facts 未给恢复出口")
    with open(os.path.join(task_dir, "task.json"), encoding="utf-8") as handle:
        failed = json.load(handle)
    if (failed.get("plan") or {}).get("approval") is not None:
        problems.append("失败路径旧批准未清（与人裁 A 不符）")
    if failed.get("phase") != "plan":
        problems.append(f"失败路径 phase 不是 plan：{failed.get('phase')}")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([good, entry], handle, ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        problems.append(f"跟随草稿 plan_version 未通过：{(payload or {}).get('code')} "
                        f"{json.dumps((payload or {}).get('facts') or {}, ensure_ascii=False)[:200]}")
    with open(os.path.join(task_dir, "task.json"), encoding="utf-8") as handle:
        record = json.load(handle)
    if not (record.get("plan") or {}).get("approval"):
        problems.append("成功路径未落新批准")
    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
