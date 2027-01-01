"""CLI 级 review 流程的公共步骤（review-decide 相关 repro 共用）。"""
import json
import os
import subprocess

import _harness as H

NOTE = {"standard": {"conclusion": "pass", "basis": "b"},
        "requirement": {"conclusion": "pass", "basis": "b"}}
AXES = ("range", "acceptance", "contract", "regression", "testability")
AT = "2026-11-05T00:00:00.000000Z"
REPORT = """<!-- wf-review-agent:v1 status=done -->
<!-- wf-review-report:v1 -->
```json
{body}
```
"""


def decision(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "object_digest": digest,
            "choice": choice, "reason": "repro"}


def build_task(project, root, title="repro 任务", sid="sess-R", complexity=None):
    """建任务 → 写 PRD 计划块 → 批准 → 开工。返回 (task_id, task_dir)。"""
    if not os.path.isfile(os.path.join(project, ".wf", "project-config.json")):
        H.ensure_project_config(project)
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", title,
                                  "--template", os.path.join(project, ".wf/templates/task"),
                                  "--json"], sid=sid)
    if rc != 0:
        raise H.Precondition(f"task-new failed: {payload}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    block = {"schema_version": 1, "touch_paths": ["pkg/**"],
             "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1",
                                "invocation": {"kind": "argv", "argv": [H.WF_PYTHON, "-c", "print(1)"]},
                                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
    import hashlib

    prd = f"# {title}\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w").write(f"# {name}\n\n内容。\n")
    path = os.path.join(root, "approve.json")
    approve = dict(decision(f"approve {task_id}", "approve",
                            "sha256:" + hashlib.sha256(prd.encode()).hexdigest()),
                   artifacts=H.plan_artifacts(project, f"approve {task_id}"))
    if complexity:
        # 分级必须写在批准决定的 plan 里（decision.plan.complexity），否则归档门禁会拒绝
        approve["plan"] = {"complexity": complexity}
    json.dump([approve], open(path, "w"), ensure_ascii=False)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/a.py"), "w").write("a\n")
    inputs = {"generation": H.generation(project)}
    if complexity:
        inputs["complexity"] = complexity
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=sid, inputs=inputs)
    if rc != 0:
        raise H.Precondition(f"task-approve failed: {payload}")
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-start failed: {payload}")
    return task_id, task_dir


def main_review(task_id, slots, findings=(), axes=None, round_no=1):
    """主会话最小复核：采信全部报告、五轴 pass。"""
    axes = axes or {axis: "pass" for axis in AXES}
    findings = [dict(item, slot=slot) for slot in slots for item in findings]
    blocking = any(str(item.get("severity") or "").lower()
                   in ("blocker", "blocking", "critical", "high")
                   for item in findings)
    return {"protocol": "wf-main-min-v1", "task": task_id, "round": round_no,
            "adopt": list(slots) if slots else "all",
            "axes": {axis: {"conclusion": axes.get(axis, "pass"), "basis": "b",
                            "sources": ["main"], "finding_refs": []} for axis in AXES},
            "findings": list(findings), "verdict": "fail" if blocking else "pass"}


def run_review(project, root, task_id, task_dir, slot_clis, sid="sess-R", axes=None,
               findings=(), main_axes=None, round_no=1, launch_only=False):
    findings = [dict(item, evidence=item.get("evidence") or "pkg/a.py:1",
                     slot=item.get("slot") or slot_clis[0])
                for item in findings]
    """check → launch → import 两份报告 → 主会话复核 → decide。返回 (decide_rc, 载荷, 记录)。

    `round_no` 让同一任务在修复后发起下一轮（轮次不设上限）；`launch_only=True` 只做
    check + launch（供"轮次上限"类断言使用），不写报告也不判定。
    """
    axes = axes or {axis: {"conclusion": "pass", "basis": "b"} for axis in AXES}
    # 任务记录/绑定/写权属于本次任务的既有改动，先提交，Check 才不会把它们当冲突候选
    # 只提交治理面：业务文件 pkg/a.py 保持未提交，属本任务自己的改动（e 桶）
    subprocess.run(["git", "add", ".wf"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "task state", "--allow-empty"],
                   cwd=project, check=True, capture_output=True)
    # 结论绑定本次交付摘要（2026-12-02 盲审 #4）：每次 Check 前按当前内容重写
    notes = H.write_notes(project, os.path.join(root, "notes.json"), NOTE, sid=sid,
                         task_id=task_id)
    ack = os.path.join(root, "ack.json")
    json.dump([decision("external-checked", "external-checked")], open(ack, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-check", "--task", task_id, "--review-notes", notes,
                                  "--decision", ack, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-check failed: {payload}")
    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    check = record.get("check") or {}
    anchor = (check.get("anchor") or {}).get("check_anchor")
    # R12（2026-12-12）：不再声明审查份数/槽位——报告文件名即身份。
    request = {"readable_scope": {"business_code": ["pkg/**"], "spec": [],
                                  "prd": os.path.relpath(os.path.join(task_dir, "prd.md"), project),
                                  "artifacts": []},
               "exclusions": []}
    launch_path = os.path.join(root, "launch.json")
    json.dump(request, open(launch_path, "w"), ensure_ascii=False)
    # K6 第 3 类：材料外发必须有对应确认入库（请求里的 export_decision 只是声明）
    auth = os.path.join(root, "export.json")
    json.dump([{"choice": "export", "task": task_id, "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"], "quote": "人同意把材料外发给审查 CLI",
                "by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
                "source": "user-declared"}],
              open(auth, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["authorize", "record", "--task", task_id, "--file", auth, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"authorize record(export) failed: {payload}")
    rc, payload = H.cli(project, ["review-launch", "--task", task_id,
                                  "--launch-request", launch_path, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-launch failed: {payload}")
    facts = (payload or {}).get("facts") or {}
    temp_paths = facts.get("temp_paths") or []
    if not temp_paths:
        raise H.Precondition(f"review-launch 未给出暂存目录：{list(facts)}")
    if launch_only:
        record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
        return 0, payload, record
    for cli_name in slot_clis:
        body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": round_no,
                "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
                "read-scope": ["pkg/**"],
                "axes": axes, "findings": list(findings),
                # 报告自述 verdict 必须与 findings 一致：带 blocking 却写 pass 属输入矛盾
                "verdict": ("fail" if any(str(item.get("severity")) == "blocking"
                                           for item in findings) else "pass")}
        # 报告写到本轮暂存目录，文件名 `review-<agent>.md` 就是身份（R12）。
        staging = temp_paths[0]
        os.makedirs(staging, exist_ok=True)
        report = os.path.join(staging, f"review-{cli_name}.md")
        open(report, "w", encoding="utf-8").write(REPORT.format(slot=cli_name,
                                                                body=json.dumps(body, ensure_ascii=False, indent=2)))
    # 一次性按文件名发现导入本轮全部报告（不再逐槽位 `--report`）。
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", str(round_no),
                                  "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-import failed: {payload}")
    review_path = os.path.join(root, "main-review.json")
    json.dump(main_review(task_id, list(slot_clis),
                          findings=findings, axes=main_axes, round_no=round_no),
              open(review_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", str(round_no),
                                  "--main-review", review_path, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    return rc, payload, record
