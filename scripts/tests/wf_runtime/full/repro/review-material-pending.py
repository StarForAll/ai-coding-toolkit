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

# 注入点：在"按已有报告照常判定"的入口处把旧的"材料未到齐就拒绝"塞回来。
# 说明（2026-12-12 R12）：份数/槽位声明退役后，`missing_declared_slots` 已不在产品里，
# 旧注入点无从匹配；这里改在判定入口按"本轮已导入报告不足两份"合成旧的拒绝口径，保持红模
# 断言的对象不变（报告没到齐时仍应照常判定）。
FROM = '''            if not imported:
                raise ReviewError("WF_REVIEW_INVALID", {"reason": "no imported report for this round"})
'''
TO = '''            if not imported:
                raise ReviewError("WF_REVIEW_INVALID", {"reason": "no imported report for this round"})
            if len(imported) < 2:  # 注入：报告没齐就不判（旧的"材料未到齐"口径）
                raise ReviewError("WF_REVIEW_INVALID",
                                  {"reason": "本轮声明了更多审查槽位，报告还没导入齐"})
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
    # 请求只给当前字段（份数/槽位/export_decision 已退役），按覆盖合并到入口生成的默认请求上。
    request = {"readable_scope": {"business_code": ["pkg/**"], "spec": [],
                                  "prd": os.path.relpath(os.path.join(task_dir, "prd.md"), project),
                                  "artifacts": []},
               "exclusions": []}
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
    if not temp_paths:
        raise H.Precondition(f"review-launch 未给出暂存目录：{list(facts)}")
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": 1,
            "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in F.AXES},
            "findings": [], "verdict": "pass"}
    slot_dir = temp_paths[0]
    os.makedirs(slot_dir, exist_ok=True)
    # R12（2026-12-12）：报告文件名即身份（`review-<agent>.md`），导入按文件名发现。
    report = os.path.join(slot_dir, f"review-{slot_clis[0]}.md")
    open(report, "w", encoding="utf-8").write(
        F.REPORT.format(slot=slot_clis[0], body=json.dumps(body, ensure_ascii=False, indent=2)))
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", "1",
                                  "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-import failed: {payload}")
    return temp_paths, slot_clis, check


def _import_second(project, task_id, temp_paths, slot_clis, check_record):
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": 1,
            "check-anchor": {"check_id": check_record.get("id"),
                             "check_anchor": (check_record.get("anchor") or {}).get("check_anchor")},
            "read-scope": ["pkg/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in F.AXES},
            "findings": [], "verdict": "pass"}
    # R12（2026-12-12）：第二份报告写进同一轮目录，文件名即身份。
    slot_dir = temp_paths[0]
    os.makedirs(slot_dir, exist_ok=True)
    report = os.path.join(slot_dir, f"review-{slot_clis[1]}.md")
    open(report, "w", encoding="utf-8").write(
        F.REPORT.format(slot=slot_clis[1], body=json.dumps(body, ensure_ascii=False, indent=2)))
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", "1",
                                  "--json"],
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
    # R12（2026-12-12）：槽位即报告身份（文件名 token），不再有声明槽位。
    json.dump(F.main_review(task_id, ["codex"]), open(review_path, "w"), ensure_ascii=False)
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
    # R12（2026-12-12）：份数声明退役——没有"未到槽位"这条事实；判定按已有报告照常成立。
    if "slots_not_arrived" in advisory:
        problems.append(f"仍在报已退役的 slots_not_arrived：advisory={advisory}")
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
    # 主会话复核必须覆盖**当前已导入的全部报告**（否则会先撞复核缺项，掩盖证据集合结论）。
    review_path = os.path.join(root, "main-review-late.json")
    json.dump(F.main_review(task_id, ["codex", "gemini"]), open(review_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", "1",
                                  "--main-review", review_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code_after = (payload or {}).get("code")
    facts_after = (payload or {}).get("facts") or {}
    if code_after != "WF_REVIEW_INVALID" or "证据集合已固定" not in str(facts_after.get("reason")):
        raise H.TargetFailure(f"判定后补导入仍能并入该轮：code={code_after} facts={str(facts_after)[:300]}")
    # R12（2026-12-12）：槽位即报告身份（pi / zcode），不再有声明槽位名。
    # R12：身份 token 就是报告文件名 token（`review-gemini.md` ⇒ `gemini`），不再映射成 CLI 平台名。
    if facts_after.get("now") != ["codex", "gemini"] or facts_after.get("decided") != ["codex"]:
        raise H.TargetFailure(f"证据集合事实不对：{facts_after}")

    # ---- 项目 2：单 reviewer 只作 advisory，不再有接受记录 ----
    root2, _lib2, _payload2 = H.stage()
    project2 = H.deploy(root2)
    H.ensure_project_config(project2)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project2, ".wf/lib/wflib/review.py"), FROM, TO)
    task2, task_dir2 = F.build_task(project2, root2, "单审 advisory", sid=SID, complexity="complex")
    _launch_and_import(project2, root2, task2, task_dir2, ["codex"], SID)
    review2 = os.path.join(root2, "main-review.json")
    # R12（2026-12-12）：槽位即报告身份。
    json.dump(F.main_review(task2, ["codex"]), open(review2, "w"), ensure_ascii=False)
    rc, payload = H.cli(project2, ["review-decide", "--task", task2, "--round", "1",
                                   "--main-review", review2, "--json"],
                        sid=SID, inputs={"generation": H.generation(project2)})
    code = (payload or {}).get("code")
    facts = (payload or {}).get("facts") or {}
    result = facts.get("result") or {}
    record = json.load(open(os.path.join(task_dir2, "task.json"), encoding="utf-8"))
    advisory = (result.get("facts") or {}).get("advisory") or []
    if code != "WF_OK" or result.get("verdict") != "pass":
        raise H.TargetFailure(f"单 reviewer 判不了：code={code} facts={str(facts)[:300]}")
    if not any(item.get("kind") == "single_reviewer" for item in advisory):
        raise H.TargetFailure(f"单 reviewer 没有进 advisory：facts={str(result.get('facts'))[:300]}")
    if (record.get("reviews") or {}).get("single_reviewer_acceptances"):
        raise H.TargetFailure("单 reviewer 接受记录不应再落盘")
    return None

if __name__ == "__main__":
    sys.exit(H.main(check))
