#!/usr/bin/env python3
"""开工期分类器：面内未提交改动属本任务，面外无关改动默认忽略并报告。

obligation（2026-12-02 人裁）：`task-start` 按批准触碰面分桶——面内未提交改动是 e（本任务
自己的活）；面外未归属改动是 c，但**不再阻断**，只作为 `ignored_foreign` 事实报告，不进交付。

注入形态：把开工结果的 `ignored_foreign` 注入成空 → "报告无关外来改动"的断言变红。
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

SID = "sess-S4"
BLOCK = {"schema_version": 1, "touch_paths": ["pkg/**"],
         "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1",
                            "invocation": {"kind": "argv", "argv": [H.WF_PYTHON, "-c", "print(1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}


def approved_not_started(project, root):
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", "s1 分类器",
                                  "--template", os.path.join(project, ".wf/templates/task"),
                                  "--json"], sid=SID)
    if rc != 0:
        raise H.Precondition(f"task-new 失败：{payload}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    prd = f"# s1 分类器\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(BLOCK, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w", encoding="utf-8").write(f"# {name}\n")
    path = os.path.join(root, "approve-c4.json")
    json.dump([dict(F.decision(f"approve {task_id}", "approve",
                          "sha256:" + hashlib.sha256(prd.encode()).hexdigest()), artifacts=H.plan_artifacts(project, f"approve {task_id}"))],
              open(path, "w", encoding="utf-8"), ensure_ascii=False)
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=SID, inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"task-approve 失败：{payload}")
    return task_id


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    os.makedirs(os.path.join(project, "pkg"), exist_ok=True)
    open(os.path.join(project, "pkg/b.py"), "w").write("b\n")     # 批准面内
    open(os.path.join(project, "notes.txt"), "w").write("n\n")    # 批准面外
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"),
                '            ignored_foreign = [path for path in classified["buckets"]["c"]\n'
                '                               if path not in unattributed_new]',
                '            ignored_foreign = []  # 注入：不报告无关外来改动')
    task_id = approved_not_started(project, root)
    problems = []

    # ① 面外未归属改动存在 → 开工照常成立，只把它作为 ignored_foreign 报告
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"], sid=SID,
                        inputs={"generation": H.generation(project)})
    H.require_business_code(payload, rc)
    facts = (payload or {}).get("facts") or {}
    if rc != 0 or (payload or {}).get("code") != "WF_OK":
        problems.append(f"面外无关改动仍阻断开工：{(payload or {}).get('code')} "
                        f"{json.dumps(facts, ensure_ascii=False)[:400]}")
    elif facts.get("ignored_foreign") != ["notes.txt"]:
        problems.append(f"ignored_foreign 不是 ['notes.txt']：{facts.get('ignored_foreign')}")

    # ② 面内未提交改动仍按本任务开工（不因"忽略无关路径"放松面内识别）
    if rc == 0 and not any(item == "pkg/**" for item in
                           ((facts.get("entry_snapshot") or {}).get("touch_paths") or [])):
        problems.append(f"批准触碰面未进开工快照：{(facts.get('entry_snapshot') or {}).get('touch_paths')}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
