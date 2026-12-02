#!/usr/bin/env python3
"""629.s2.c4：空批准面下 Check 的范围分类必须按空面判定。

obligation（2026-12-02 人裁后的口径）：批准面为空时，本任务名下没有任何 in-scope 路径，
未提交改动因此归 c 桶（开工前已存在 → 与当前任务无关），Check **不因它阻断**，而是把它列进
`ignored_foreign`；它不会回退 plan 把文件收进交付面。Check 是否通过由其余门禁决定，本用例
只断言分类与报告面（不再要求"外来改动"导致停下）。

本用例先把控制记录（`.wf/`）提交掉，使 c 桶只剩业务文件，再断言它被点名且不在 e 桶。
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _snapshot as S

SID = "sess-S2C"


def git(project, *args):
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True,
                          check=False).stdout.strip()


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/b.py"), "w").write("b\n")
    if os.environ.get("WF_REPRO_INJECT") == "1":
        S.inject_empty_fallback(project)
    task_id, task_dir = S.started_task(project, root, sid=SID)
    evidence = os.path.join(root, "ev-s2.json")
    json.dump({"conclusion": "调查完成", "items": [{"ref": "x", "note": "y"}]},
              open(evidence, "w", encoding="utf-8"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-retrospect", "--task", task_id,
                                  "--evidence", evidence, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-retrospect 失败：{payload}")
    S.empty_surface(task_dir)
    # Check 的所有任务都要双轴结论：不提供会在范围核对之后才被拒，看不到分类事实。
    notes = H.write_notes(project, os.path.join(root, "notes-s2.json"),
                          {"standard": {"conclusion": "pass", "basis": "空面" },
                           "requirement": {"conclusion": "pass", "basis": "a1 由 v1 覆盖"}}, sid=SID)
    rc, payload = H.cli(project, ["task-check", "--task", task_id, "--review-notes", notes, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    facts = (payload or {}).get("facts") or {}
    buckets = facts.get("buckets") or {}
    c_paths = buckets.get("c") or []
    if c_paths and "pkg/b.py" not in c_paths:
        raise H.TargetFailure(f"空面下 c 桶不含本任务文件：{c_paths} facts={facts}")
    if buckets.get("e"):
        raise H.TargetFailure(f"空面下仍出现 in-scope 路径（疑似回退 plan）：{buckets.get('e')}")
    if "pkg/b.py" not in (facts.get("ignored_foreign") or []):
        raise H.TargetFailure(f"空面下未把它报进 ignored_foreign：{facts.get('ignored_foreign')} code={(payload or {}).get('code')}")
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
