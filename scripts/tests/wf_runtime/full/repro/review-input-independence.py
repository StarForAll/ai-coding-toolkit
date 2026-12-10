#!/usr/bin/env python3
"""审查的两条机制边界：**输入不成立不产 verdict**、**独立性只作提示**（2026-12-08 重写）。

前身 `review-count-reject` 断言"人数不合格 ⇒ 拒绝"。2026-12-08 起人数与"是否换了另一个
agent/CLI"都退出判定（只进 `facts.advisory`），那条断言的对象不存在了；同一份机制不变式
（输入不成立 ⇒ 拒绝、不写 verdict、不落 fail 历史）改用仍然成立的输入面来钉：

- **① 输入不成立**：已导入报告的字节在判定前被改写（判定侧重核摘要发现）
  ⇒ `review-decide` 返回 `WF_REVIEW_INVALID`、`result` 为空、attempts 无 fail、给出口。
- **② 独立性只作提示**：审查署名与实施 CLI 相同（同一 CLI 的独立会话也是合法审查）
  ⇒ 照常产出 pass，只在 `facts.advisory` 里标 `implementer_overlap`，`degraded` 不为
  `single-provider`（那个人数降级字段已退役）。

红模：去掉判定侧的"导入后报告被改写"重核，① 的目标断言变红。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

# 注入点选在"判定侧重核报告摘要"这一处：去掉它，被改写的报告就会被当成本轮证据，
# 判定照常产出（`result` 非空），① 的目标断言随之变红。
FROM = '''        if entry.get("report_digest") != current_digest:
'''
TO = '''        if False:  # 注入：不核"导入后报告被改写"
'''
COVERED = ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"]
CASE = "review-input-independence"
SID = "sess-REV"


def _write_report(staging, agent, body, round_no):
    # 发现式导入只扫 `wf-review/<project>/<task>/round-N/` 下的 `review-<agent>.md`。
    round_root = os.path.join(os.path.dirname(os.path.dirname(staging)), f"round-{int(round_no)}")
    os.makedirs(round_root, exist_ok=True)
    path = os.path.join(round_root, f"review-{agent}.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(F.REPORT.format(slot=agent, body=json.dumps(body, ensure_ascii=False, indent=2)))
    return path


def _launch(project, root, task_id, slot_count, implementation="dsh", sid=SID):
    """发起一轮（槽位不声明 reviewer_cli：报告署名走发现式身份）。"""
    import subprocess

    task_dir = os.path.join(project, ".wf/tasks", [n for n in os.listdir(os.path.join(project, ".wf/tasks"))
                                                   if n.startswith(task_id)][0])
    subprocess.run(["git", "add", ".wf"], cwd=project, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "task state", "--allow-empty"], cwd=project,
                   check=True, capture_output=True)
    notes = H.write_notes(project, os.path.join(root, "notes.json"), F.NOTE, sid=sid, task_id=task_id)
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
    request = {"implementation_clis": [implementation],
               "slots": [{"slot": f"slot-{i}"} for i in range(slot_count)],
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
    rc, payload = H.cli(project, ["review-launch", "--task", task_id, "--implementation-cli", implementation,
                                  "--launch-request", launch_path, "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-launch failed: {payload}")
    facts = (payload or {}).get("facts") or {}
    return task_dir, check, anchor, facts.get("temp_paths") or [], facts.get("round") or 1


def _body(task_id, check, anchor, source_cli, round_no):
    return {"protocol": "wf-review-v1", "task-id": task_id, "round": int(round_no),
            "reviewer-id": source_cli, "source-cli": source_cli, "review-time": F.AT,
            "review-focus": "x",
            "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"], "excluded-scope": COVERED,
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in F.AXES},
            "findings": [], "verdict": "pass"}


def _import_all(project, task_id, sid, round_no):
    rc, payload = H.cli(project, ["review-import", "--task", task_id, "--round", str(round_no), "--json"],
                        sid=sid, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"review-import failed：{(payload or {}).get('code')} "
                             f"{(payload or {}).get('facts')}")
    return payload


def check():
    # ---- ① 输入不成立（判定侧可观察的输入冲突）⇒ 拒绝、不产 verdict、不落 fail 历史 ----
    # 用"导入后报告字节被改写"这条**只在判定侧**可发现的输入问题：导入成功，判定重核摘要时拒绝。
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/review.py"), FROM, TO)
    task_id, task_dir = F.build_task(project, root, sid=SID)
    task_dir, check_record, anchor, temp_paths, round_no = _launch(project, root, task_id, 2)
    _write_report(temp_paths[0], "codex", _body(task_id, check_record, anchor, "codex", round_no), round_no)
    _write_report(temp_paths[1], "zcode",
                  _body(task_id, check_record, anchor, "zcode", round_no), round_no)
    _import_all(project, task_id, SID, round_no)
    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    imported = [entry for entry in (record.get("reviews") or {}).get("imported") or []
                if int(entry.get("round") or 0) == int(round_no)]
    if len(imported) != 2:
        raise H.Precondition(f"两份报告未全部导入：{imported}")
    target_report = os.path.join(project, imported[0]["report_path"])
    with open(target_report, "a", encoding="utf-8") as handle:
        handle.write("\n<!-- 判定前被改写 -->\n")
    main_path = os.path.join(root, "main-review.json")
    # 导入记录里的槽位是 launch 声明的 slot-0/slot-1（发现式身份只决定报告署名）
    json.dump(F.main_review(task_id, ["slot-0", "slot-1"]), open(main_path, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["review-decide", "--task", task_id, "--round", str(round_no),
                                  "--main-review", main_path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code = (payload or {}).get("code")
    facts = (payload or {}).get("facts") or {}
    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    problems = []
    if code != "WF_REVIEW_INVALID":
        problems.append(f"输入不成立未按 WF_REVIEW_INVALID 拒绝：code={code}")
    if (record.get("reviews") or {}).get("result") is not None:
        problems.append(f"仍写了判定：{((record.get('reviews') or {}).get('result') or {}).get('verdict')}")
    _rounds = [item.get("verdict") for item in ((record.get("reviews") or {}).get("rounds") or [])
               if isinstance(item, dict)]
    if "fail" in _rounds:
        problems.append(f"输入不成立却落了 fail 轮次历史：{_rounds}")
    if not any("changed after import" in str(item.get("reason"))
               for item in facts.get("problems") or []):
        problems.append(f"拒绝理由不是报告被改写：{facts.get('problems')}")
    if not facts.get("exits"):
        problems.append("拒绝时未给出口")
    if problems:
        raise H.TargetFailure("；".join(problems))

    # ---- ② 审查署名与实施 CLI 相同 ⇒ 照常判定，只给 advisory ----
    root2, _lib2, _payload2 = H.stage()
    project2 = H.deploy(root2)
    H.ensure_project_config(project2)
    task2, task_dir2 = F.build_task(project2, root2, "同 CLI 独立审查", sid=SID)
    task_dir2, check2, anchor2, temp2, round2 = _launch(project2, root2, task2, 2)
    _write_report(temp2[0], "dsh", _body(task2, check2, anchor2, "dsh", round2), round2)
    _write_report(temp2[1], "zcode", _body(task2, check2, anchor2, "zcode", round2), round2)
    _import_all(project2, task2, SID, round2)
    main2 = os.path.join(root2, "main-review.json")
    json.dump(F.main_review(task2, ["slot-0", "slot-1"]),
              open(main2, "w"), ensure_ascii=False)
    rc, payload = H.cli(project2, ["review-decide", "--task", task2, "--round", str(round2),
                                   "--main-review", main2, "--json"],
                        sid=SID, inputs={"generation": H.generation(project2)})
    code2 = (payload or {}).get("code")
    result2 = ((payload or {}).get("facts") or {}).get("result") or {}
    kinds = [item.get("kind") for item in (result2.get("facts") or {}).get("advisory") or []]
    if code2 != "WF_OK" or result2.get("verdict") != "pass":
        raise H.TargetFailure(f"同 CLI 的审查被拒（应只作提示）：code={code2} "
                              f"verdict={result2.get('verdict')} facts={str((payload or {}).get('facts'))[:400]}")
    if "implementer_overlap" not in kinds:
        raise H.TargetFailure(f"没有回显审查署名与实施 CLI 相同：advisory={kinds}")
    if result2.get("degraded") is not None:
        raise H.TargetFailure(f"仍写人数降级标记：degraded={result2.get('degraded')}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
