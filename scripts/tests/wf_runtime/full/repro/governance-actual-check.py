#!/usr/bin/env python3
"""治理面实际改动：批准时只给提示，Check 看到实际交付后必须按复杂任务走审查。

obligation（设计稿 §4.3、charter T4；2026-12-11）：
- 计划里新增一个尚不存在的治理面路径，宽 glob 只给 `prefix-unexcluded` 提示，不误升 complex；
- 实施后 Check 按**实际交付路径**复核治理面：命中且 plan 不是 complex → `WF_SEMANTIC_DECISION`，
  出口是回 Plan 重批 complex 或由人修正治理面。
- initialize/bootstrap 的治理面自举豁免。

注入形态：关掉 Check 的实际治理面复核 → 轻量任务带着治理面改动通过 Check，目标断言变红。
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H

SID = "sess-GOV"
FROM = ('        if governance_actual and str((task.get("plan") or {}).get("complexity")) != "complex":\n')
TO = ('        if False and governance_actual and str((task.get("plan") or {}).get("complexity")) != "complex":\n')


def _baseline(project):
    os.makedirs(os.path.join(project, ".wf"), exist_ok=True)
    block = {"paths": ["docs/policies/**"], "reason": "治理用例",
             "decided_by": "human:test", "decided_at": "2026-12-11T00:00:00Z"}
    open(os.path.join(project, ".wf/baseline.md"), "w", encoding="utf-8").write(
        "# 基线\n\n<!-- wf-governance:v1 -->\n```json\n"
        + json.dumps(block, ensure_ascii=False) + "\n```\n")


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    _baseline(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/check.py"), FROM, TO)

    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", "治理面实际改动",
                                  "--template", os.path.join(project, ".wf/templates/task"), "--json"],
                        sid=SID)
    if rc != 0:
        raise H.Precondition(f"task-new 失败：{payload}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    block = {"schema_version": 1, "touch_paths": ["docs/policies/**"],
             "acceptance": [{"id": "a1", "statement": "新策略文件存在", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1",
                                "invocation": {"kind": "argv",
                                               "argv": [H.WF_PYTHON, "-c", "print(1)"]},
                                "cwd": ".", "input_refs": [], "required": True,
                                "consume_at": "check"}]}
    prd = f"# 治理面实际改动\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w", encoding="utf-8").write(f"# {name}\n")
    decision_path = os.path.join(root, "approve-gov.json")
    json.dump([{"source": "human:test", "at": "2026-12-11T00:00:00Z",
                "subject": f"approve {task_id}",
                "object_digest": "sha256:" + hashlib.sha256(prd.encode()).hexdigest(),
                "artifacts": H.plan_artifacts(project, f"approve {task_id}"),
                "choice": "approve", "reason": "轻量计划（治理文件尚不存在）",
                "plan": {"complexity": "light"}}],
              open(decision_path, "w", encoding="utf-8"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id,
                                  "--decision", decision_path, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-approve 失败：{payload}")
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-start 失败：{payload}")

    os.makedirs(os.path.join(project, "docs/policies"), exist_ok=True)
    open(os.path.join(project, "docs/policies/new.md"), "w", encoding="utf-8").write("# policy\n")
    notes = H.write_notes(project, os.path.join(root, "notes-gov.json"),
                          {"standard": {"conclusion": "pass", "basis": "新文件"},
                           "requirement": {"conclusion": "pass", "basis": "a1"}},
                          sid=SID, task_id=task_id)
    rc, payload = H.cli(project, ["task-check", "--task", task_id,
                                  "--review-notes", notes, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    if rc == 0 or (payload or {}).get("code") != "WF_SEMANTIC_DECISION":
        raise H.TargetFailure(f"实际治理面改动未按复杂任务阻断：rc={rc} code={(payload or {}).get('code')}")
    if not any(item.get("path") == "docs/policies/new.md"
               for item in facts.get("governance_actual") or []):
        raise H.TargetFailure(f"未点名实际治理面路径：{facts.get('governance_actual')}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
