#!/usr/bin/env python3
"""无关外来改动默认忽略 + 排除声明仍可被人明确要求时落盘。

obligation 一（2026-12-02 二次审查 a1/b-P1，设计稿 §4.2）：按**开工快照**分两面——
开工前已存在的外来路径默认忽略（`ignored_foreign`）；开工后才出现的面外路径不能证明无关，
Check 以 `WF_WORKSPACE_UNRESOLVED` 停下并报 `unattributed_new`，出口是扩面或排除。

obligation 二（六轮-A1，机制稿 §3.5）：人明确要求处置时，`--workspace-exclusion` 的声明是
**人给出的输入**，Check 准备段登记后，定稿段重读盘上记录时必须把它重放（否则前后分类不一致
→ 假 `WF_CHECK_STALE`，且新声明永远不落盘）。

红模：① 把 `ignored_foreign` 注入成空 → 第一段断言变红；② 去掉定稿段的重放 → 第二段变红。
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-EXCL"

IG_FROM = '''                           ignored_foreign=list(buckets["c"]),'''
IG_TO = '''                           ignored_foreign=[],  # 注入：不报告无关外来改动'''

FROM = '''        if state.get("exclusion_records"):
            scope.persist_exclusions(fresh, state["exclusion_records"])
'''
TO = '''        pass  # 注入：不重放本次 Check 登记的排除声明
'''


def _block():
    return {"schema_version": 1, "touch_paths": ["pkg/a.txt"],
            "acceptance": [{"id": "a1", "statement": "a.txt 内容为 ok", "verification_ids": ["v1"]}],
            "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": [
                "/usr/bin/python3", "-c",
                "import sys;sys.exit(0 if open('pkg/a.txt').read().strip()=='ok' else 1)"]},
                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/a.txt"), "w").write("ok\n")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/check.py"), IG_FROM, IG_TO)
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), FROM, TO)

    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", "排除声明",
                                  "--template", os.path.join(project, ".wf/templates/task"), "--json"],
                        sid=SID)
    if rc != 0:
        raise H.Precondition(f"task-new 失败：{payload}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    prd = ("# 排除声明\n\n<!-- wf-plan:v1 -->\n```json\n"
           + json.dumps(_block(), ensure_ascii=False, indent=2) + "\n```\n")
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
    decision = os.path.join(root, "approve.json")
    json.dump([dict(F.decision(f"approve {task_id}", "approve", digest),
                    artifacts=H.plan_artifacts(project, f"approve {task_id}"))],
              open(decision, "w"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", decision, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-approve 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    # 开工前就已存在的外来改动（无关，默认忽略）
    with open(os.path.join(project, "preexisting.txt"), "w", encoding="utf-8") as handle:
        handle.write("before start\n")
    # 开工前已在批准 glob 内、但归属不明的未提交路径：排除后锚点会变，草稿必须同口径（六轮 b4）
    with open(os.path.join(project, "pkg/in_scope.txt"), "w", encoding="utf-8") as handle:
        handle.write("preexisting in scope\n")
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-start 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")

    # 开工后才出现的面外文件（不能证明无关）
    with open(os.path.join(project, "foreign.txt"), "w", encoding="utf-8") as handle:
        handle.write("local tool state\n")
    declaration = os.path.join(root, "exclusion.json")
    json.dump({"choice": "排除外来改动", "paths": ["foreign.txt", "preexisting.txt", "pkg/in_scope.txt"],
               "reason": "本地工具临时数据，不属本任务", "by": "human:repro",
               "at": "2026-11-26T08:00:00Z", "quote": "保持原样", "source": "user-declared"},
              open(declaration, "w"), ensure_ascii=False)

    # 结论绑定本次交付摘要（2026-12-02 盲审 #4）
    notes = H.write_notes(project, os.path.join(root, "notes.json"),
                          {"standard": {"conclusion": "pass", "basis": "只动 pkg/a.txt"},
                           "requirement": {"conclusion": "pass", "basis": "a1 由 v1 覆盖"}}, sid=SID)
    # ② 的 notes 必须按排除后的分类取骨架（与正式 Check 同锚点）
    notes_excluded = H.write_notes(project, os.path.join(root, "notes-excluded.json"),
                                   {"standard": {"conclusion": "pass", "basis": "只动 pkg/a.txt"},
                                    "requirement": {"conclusion": "pass", "basis": "a1 由 v1 覆盖"}},
                                   sid=SID, exclusion=declaration)

    # ① 不给排除声明：开工后新出现的面外文件必须停下（不能证明无关），
    #    开工前已存在的那个只进 ignored_foreign
    rc, payload = H.cli(project, ["task-check", "--task", task_id, "--review-notes", notes, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code = (payload or {}).get("code")
    facts = (payload or {}).get("facts") or {}
    if rc == 0 or code != "WF_WORKSPACE_UNRESOLVED":
        raise H.TargetFailure(f"开工后新出现的面外文件未阻断：code={code} "
                              f"facts={json.dumps(facts, ensure_ascii=False)[:600]}")
    if "foreign.txt" not in (facts.get("unattributed_new") or []):
        raise H.TargetFailure(f"未报 unattributed_new：{facts.get('unattributed_new')}")
    if "preexisting.txt" not in (facts.get("ignored_foreign") or []):
        raise H.TargetFailure(f"开工前的外来路径未进 ignored_foreign：{facts.get('ignored_foreign')}")
    if "preexisting.txt" in (facts.get("unattributed_new") or []):
        raise H.TargetFailure(f"开工前的路径被误判成新出现：{facts.get('unattributed_new')}")

    # ② 人明确要求处置时：排除声明仍要落盘（且边界不变：只解除该项、不构成提交授权）
    rc, payload = H.cli(project, ["task-check", "--task", task_id, "--review-notes", notes_excluded,
                                  "--workspace-exclusion", declaration, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    code = (payload or {}).get("code")
    if rc != 0 or code != "WF_OK":
        raise H.TargetFailure(f"带排除声明的 Check 未通过：code={code} "
                              f"facts={json.dumps((payload or {}).get('facts') or {}, ensure_ascii=False)[:600]}")

    record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
    entries = ((record.get("execution") or {}).get("workspace_exclusions")) or []
    paths = [item.get("path") for item in entries if isinstance(item, dict)]
    if "foreign.txt" not in paths or "preexisting.txt" not in paths:
        raise H.TargetFailure(f"排除声明未落盘：workspace_exclusions={paths}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))