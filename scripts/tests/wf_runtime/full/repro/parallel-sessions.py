#!/usr/bin/env python3
"""多会话并行：两个会话各自处理不同对象，不需要写权/交接即可推进。

真实使用场景：多个 AI 会话同时在一个项目里各干不同任务。本用例按同一进程交替
驱动两个会话（A/B），各自建任务、批准、开工、暂停、恢复；目标断言是**两个对象
都能独立推进**。red 注入模拟“单写者保护”：只要存在另一个 in_progress 任务，
task-start 就拒绝——此时 B 的开工变红。
"""

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _harness as H
import _review_flow as F

A = "sess-PAR-A"
B = "sess-PAR-B"

OLD = '''    task = _load_or_fail(ctx, task_id)
    write_scope(ctx, task_id)
    # 2026-12-05 收敛：开工验证在项目锁外执行（长构建不阻塞其他会话）。'''
NEW = '''    task = _load_or_fail(ctx, task_id)
    write_scope(ctx, task_id)
    # 注入：模拟单写者保护——存在另一个 in_progress 任务就拒绝开工
    _others = [t for _p, t in iter_tasks(ctx.root)
               if t.get("status") == "in_progress" and t.get("id") != task_id]
    if _others:
        raise TaskError("WF_WRITER_BUSY", {"reason": "single-writer", "other": _others[0].get("id")})
    # 2026-12-05 收敛：开工验证在项目锁外执行（长构建不阻塞其他会话）。'''


def _build(project, root, sid, title, touch):
    """建任务 → 写 PRD → 批准 → 写业务文件 → 开工；返回 (task_id, task_dir)。"""
    rc, payload = H.cli(project, ["task-new", "--kind", "ordinary", "--title", title,
                                  "--template", os.path.join(project, ".wf/templates/task"),
                                  "--json"], sid=sid)
    if rc != 0:
        raise H.Precondition(f"{sid} task-new 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    task_id = payload["facts"]["task_id"]
    task_dir = os.path.join(project, payload["facts"]["directory"])
    block = {"schema_version": 1, "touch_paths": [touch],
             "acceptance": [{"id": "a1", "statement": "文件写入", "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1", "invocation": {"kind": "argv",
                                                           "argv": [H.WF_PYTHON, "-c", "print(1)"]},
                                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
    prd = f"# {title}\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
    open(os.path.join(task_dir, "prd.md"), "w", encoding="utf-8").write(prd)
    for name in ("design.md", "implement.md"):
        open(os.path.join(task_dir, name), "w", encoding="utf-8").write(f"# {name}\n\n内容。\n")
    path = os.path.join(root, f"approve-{sid}.json")
    approve = dict(F.decision(f"approve {task_id}", "approve",
                              "sha256:" + hashlib.sha256(prd.encode()).hexdigest()),
                   artifacts=H.plan_artifacts(project, f"approve {task_id}"))
    json.dump([approve], open(path, "w"), ensure_ascii=False)
    inputs = {"generation": H.generation(project)}
    rc, payload = H.cli(project, ["task-approve", "--task", task_id, "--decision", path, "--json"],
                        sid=sid, inputs=inputs)
    if rc != 0:
        raise H.Precondition(f"{sid} task-approve 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    target = os.path.join(project, touch)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    open(target, "w", encoding="utf-8").write(f"{sid}\n")
    rc, payload = H.cli(project, ["task-start", "--task", task_id, "--json"], sid=sid,
                        inputs={"generation": H.generation(project)})
    if rc != 0:
        raise H.Precondition(f"{sid} task-start 失败：{(payload or {}).get('code')} {(payload or {}).get('facts')}")
    return task_id, task_dir


def _bound(project, sid, task_id):
    """绑定已退役：按显式任务记录核对对象身份。"""
    import glob
    found = glob.glob(os.path.join(project, ".wf/tasks", f"{task_id}-*", "task.json"))
    if not found:
        return {}
    return {"id": json.load(open(found[0], encoding="utf-8")).get("id")}


def check():
    root, _lib, _payload = H.stage()
    project = H.deploy(root)
    H.ensure_project_config(project)
    if os.environ.get("WF_REPRO_INJECT") == "1":
        H.patch(os.path.join(project, ".wf/lib/wflib/tasks.py"), OLD, NEW)

    a_id, a_dir = _build(project, root, A, "并行 A 对象", "pkg/parallel-a.txt")
    try:
        b_id, b_dir = _build(project, root, B, "并行 B 对象", "pkg/parallel-b.txt")
    except H.Precondition as exc:
        # 注入“单写者保护”时 B 的开工会被拒——这是目标断言要抓的回归，按目标失败报。
        raise H.TargetFailure(f"第二个会话未能并行推进：{exc}")

    problems = []
    if _bound(project, A, a_id).get("id") != a_id:
        problems.append(f"A 绑定不是自己的对象：{_bound(project, A, a_id)}")
    if _bound(project, B, b_id).get("id") != b_id:
        problems.append(f"B 绑定不是自己的对象：{_bound(project, B, b_id)}")
    if a_id == b_id:
        problems.append("两个会话落到了同一个对象")

    # 两个对象都能暂停/恢复（各自动作，不需要 release/takeover/key）
    for sid, task_id in ((A, a_id), (B, b_id)):
        rc, payload = H.cli(project, ["task-pause", "--task", task_id, "--reason", "并行收尾",
                                      "--json"], sid=sid,
                            inputs={"generation": H.generation(project)})
        if rc != 0:
            problems.append(f"{sid} task-pause 失败：{(payload or {}).get('code')}")
        rc, payload = H.cli(project, ["task-resume", "--task", task_id, "--json"], sid=sid,
                            inputs={"generation": H.generation(project)})
        if rc != 0:
            problems.append(f"{sid} task-resume 失败：{(payload or {}).get('code')}")

    # 两个对象都仍在途，且都没有触发任何写权类阻断
    for task_dir, label in ((a_dir, "A"), (b_dir, "B")):
        record = json.load(open(os.path.join(task_dir, "task.json"), encoding="utf-8"))
        if record.get("status") != "in_progress" or record.get("paused"):
            problems.append(f"{label} 对象状态异常：{record.get('status')}/{record.get('paused')}")

    if problems:
        raise H.TargetFailure("；".join(problems))
    return None


if __name__ == "__main__":
    sys.exit(H.main(check))
