#!/usr/bin/env python3
"""六轮-B1（2026-12-07 人裁后重写）：报告还没导入齐时按**已有报告**判定，未到的槽位如实回显。

obligation（review-flow「适用范围」）：人数与"是否换了另一个 agent/CLI"靠人自觉——
- 声明了两个槽位、只导入一份：照常判定（pass），`facts.advisory` 列出 `slots_not_arrived`，
  不逼人签、也不拒绝；
- 判定**之后**补导入的第二份仍可入库，但不并入该轮结论（`review-decide` 以"证据集合已固定"拒绝，
  提示要纳入须开新一轮）；判定**之前**补齐则可在同一轮判；
- 人签残余风险接受仍可写、被记录与回显，但它不再是判定前置：没有它也能判。

红模：把"只按已导入报告判定"改回"报告没齐就拒绝"（注入一段 `raise`），目标断言变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-MATPEND"

# 注入点：在"按已有报告照常判定"的位置把旧的"材料未到齐就拒绝"塞回来。
FROM = '''            # 声明但未到的槽位：只来自 launch 记录（发现式导入仍按已导入报告判定）。
            missing_slots = missing_declared_slots(launch, imported)
'''
TO = '''            if True:  # 注入：报告没齐就不判（旧的"材料未到齐"口径）
                raise ReviewError("WF_REVIEW_INVALID", {"reason": "本轮声明了更多审查槽位，报告还没导入齐"})
            missing_slots = missing_declared_slots(launch, imported)
'''


def _launch_and_import(project, root, task_id, task_dir, slot_clis, sid):
    """check → launch（两个槽位）→ 只导入**第一份**报告。返回 (anchors, temp_paths, check_id)。"""
    import subprocess

    subprocess.run(["git", "add", ".wf"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "task state", "--allow-empty"],
                   cwd=project, check=True, capture_output=True)
    # 结论绑定本次交付摘要（2026-12-02 盲审 #4）
    notes = H.write_notes(project, os.path.join(root, "notes.json"), F.NOTE, sid=sid,
                         task_id=task_id)
    ack = os.path.join(root, "ack.json")
    json.dump([F.decision("external-checked", "external-checked")], open(ack, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-check", "--task", task_id, "--review-notes", notes,
                                  "--decision", ack, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-check failed: {payload}")
    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    check = record.get("check") or {}
    anchor = (check.get("anchor") or {}).get("check_anchor")
    request = {"implementation_clis": ["dsh"],
               "slots": [{"slot": f"slot-{i}", "reviewer_cli": cli} for i, cli in enumerate(slot_clis)],
               "export_decision": F.decision("export", "approve"),
               "submitted_scope": {"diff": "git diff", "requirement": ["prd"], "test_results": ["v1"]},
               "readable_scope": {"paths": ["pkg/**"]}, "exclusions": []}
    launch_path = os.path.join(root, "launch.json")
    json.dump(request, open(launch_path, "w"), ensure_ascii=False)
    auth = os.path.join(root, "export.json")
    json.dump([{"choice": "export", "task": task_id,
                "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"],
                "quote": "人同意把材料外发给审查 CLI", "by": "human:test",
                "at": "2026-11-10T00:00:00.000000Z", "source": "user-declared"}],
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
    if len(temp_paths) != len(slot_clis):
        raise H.Precondition(f"review-launch 未给出逐槽位暂存目录：{list(facts)}")
    body = {"protocol": "wf-review-v1", "task-id": task_id, "round": 1,
            "reviewer-id": "slot-0", "source-cli": slot_clis[0], "review-time": F.AT,
            "review-focus": "x",
            "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"],
            "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in F.AXES},
            "findings": [], "verdict": "pass"}
    slot_dir = temp_paths[0]
    os.makedirs(slot_dir, exist_ok=True)
    report = os.path.join(slot_dir, "report.md")
    open(report, "w", encoding="utf-8").write(
        F.REPORT.format(slot="slot-0", body=json.dumps(body, ensure_ascii=False, indent=2)))
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", "1",
                                  "--slot", "slot-0", "--report", report, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-import failed: {payload}")
    return temp_paths, slot_clis, check


def _import_second(project, task_id, temp_paths, slot_clis, check_record):
    body = {"protocol": "wf-review-v1", "task-id": task_id, "round": 1,
            "reviewer-id": "slot-1", "source-cli": slot_clis[1], "review-time": F.AT,
            "review-focus": "x",
            "check-anchor": {"check_id": check_record.get("id"),
                             "check_anchor": (check_record.get("anchor") or {}).get("check_anchor")},
            "read-scope": ["pkg/**"],
            "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in F.AXES},
            "findings": [], "verdict": "pass"}
    slot_dir = temp_paths[1]
    os.makedirs(slot_dir, exist_ok=True)
    report = os.path.join(slot_dir, "report.md")
    open(report, "w", encoding="utf-8").write(
        F.REPORT.format(slot="slot-1", body=json.dumps(body, ensure_ascii=False, indent=2)))
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", "1",
                                  "--slot", "slot-1", "--report", report, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"第二份导入失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    return payload


def _single_acceptance(root, task_id):
    path = os.path.join(root, "single-acceptance.json")
    json.dump({"by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
               "quote": "只审一遍可接受", "source": "user-declared",
               "residual_risk": "漏检风险由我承担", "round": 1, "task": task_id},
              open(path, "w"), ensure_ascii=False)
    return path


def check():
    problems = []
    # ---- 项目 1：材料未到齐 → 拒绝；补齐第二份 → 同一轮可判 ----
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/review.py"), FROM, TO)
    task_id, task_dir = F.build_task(project, root, "材料未到齐", sid=SID, complexity="complex")
    temp_paths, slot_clis, check_record = _launch_and_import(
        project, root, task_id, task_dir, ["codex", "gemini"], SID)

    review_path = os.path.join(root, "main-review.json")
    json.dump(F.main_review(task_id, ["slot-0"]), open(review_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", "1",
                                  "--main-review", review_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code = (payload or {}).get("code")
    facts = (payload or {}).get("facts") or {}
    result = facts.get("result") or {}
    advisory = [item.get("kind") for item in (result.get("facts") or {}).get("advisory") or []]
    problems = []
    if code != "WF_OK" or result.get("verdict") != "pass":
        problems.append(f"只到一份报告时未按已有报告判定：code={code} verdict={result.get('verdict')} "
                        f"facts={str(facts)[:300]}")
    if "slots_not_arrived" not in advisory:
        problems.append(f"未到的槽位没有如实回显：advisory={advisory}")
    slot_fact = next((item for item in (result.get("facts") or {}).get("advisory") or []
                      if item.get("kind") == "slots_not_arrived"), None)
    # 本夹具用显式槽位导入（slot-0/slot-1 与声明同名），差集给出具体槽位名
    if not slot_fact or slot_fact.get("missing") != ["slot-1"]:
        problems.append(f"槽位事实不完整：advisory={advisory}")
    if result.get("degraded") is not None:
        problems.append(f"仍在写人数降级标记：degraded={result.get('degraded')}")
    if problems:
        raise H.TargetFailure("；".join(problems))

    # 第二份报告**可以导入**（导入本身不因判定口径而变），但它不并入已判轮结论：
    # 导入提示必须直说"已留档、要纳入请开新一轮"，且状态页把它列为判定后的新增证据。
    late = _import_second(project, task_id, temp_paths, slot_clis, check_record)
    # 导入提示必须直说"已留档、不并入该轮结论、要纳入请开新一轮"（2026-12-08 评审点 2）。
    if "不并入该轮结论" not in str((late or {}).get("next")):
        raise H.TargetFailure(f"迟到报告的导入提示仍在指路同轮判定：{(late or {}).get('next')}")
    # 判定侧同样如实：重跑该轮会被证据集合检查拒绝，并给出"开新一轮"的出口。
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", "1",
                                  "--main-review", review_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code_after = (payload or {}).get("code")
    facts_after = (payload or {}).get("facts") or {}
    if code_after != "WF_REVIEW_INVALID" or "证据集合已固定" not in str(facts_after.get("reason")):
        raise H.TargetFailure(f"判定后补导入仍能并入该轮：code={code_after} facts={str(facts_after)[:300]}")
    if facts_after.get("now") != ["slot-0", "slot-1"] or facts_after.get("decided") != ["slot-0"]:
        raise H.TargetFailure(f"证据集合事实不对：{facts_after}")

    # ---- 项目 2：人签残余风险接受仍被记录与回显，但它不再是判定前置 ----
    root2, _lib2, _payload2 = H.stage()
    project2 = H.deploy(root2)
    H.ensure_project_config(project2)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project2, ".wf/lib/wflib/review.py"), FROM, TO)
    task2, task_dir2 = F.build_task(project2, root2, "人签留痕", sid=SID, complexity="complex")
    _launch_and_import(project2, root2, task2, task_dir2, ["codex", "gemini"], SID)
    review2 = os.path.join(root2, "main-review.json")
    json.dump(F.main_review(task2, ["slot-0"]), open(review2, "w"), ensure_ascii=False)
    acceptance = _single_acceptance(root2, task2)
    rc, payload = H.cli(project2, ["review-decide", "--task", task2, "--round", "1",
                                   "--main-review", review2,
                                   "--single-reviewer-acceptance", acceptance, "--json"],
                        sid=SID, inputs={"generation": H.generation(project2)})
    code = (payload or {}).get("code")
    facts = (payload or {}).get("facts") or {}
    result = facts.get("result") or {}
    record = json.load(open(os.path.join(task_dir2, "task.json"), encoding="utf-8"))
    accepted = (result.get("facts") or {}).get("single_reviewer_accepted")
    if code != "WF_OK" or result.get("verdict") != "pass":
        raise H.TargetFailure(f"带人签接受时判不了：code={code} facts={str(facts)[:300]}")
    if not accepted:
        raise H.TargetFailure(f"人签接受没有被回显：facts={str(result.get('facts'))[:300]}")
    if not ((record.get("reviews") or {}).get("single_reviewer_acceptances")):
        raise H.TargetFailure("人签接受没有落盘")
    return None

if __name__ == "__main__":
    sys.exit(H.main(check))