#!/usr/bin/env python3
"""第二十二轮 R59：维护回执已提交即派生 persisted。"""
import hashlib, json, os, subprocess, sys
import wfdrive
sys.path.insert(0, wfdrive.LIB)
def sync_journal(receipt):
    """把一条维护回执写进**提交层账本**（`.wf/install/maintenance.jsonl`）。

    2026-12-12：writer.json 退役，账本本身就是唯一事实源；套件模拟与真实入口同构。
    """
    from wflib import maintenance as _m
    _m.append(F, receipt)


from wflib import tasks as wf_tasks, scope as wf_scope

F = wfdrive.FIX
results = []
AT = "2026-11-04T19:00:00.000000Z"


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-D1"):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest,
            "choice": choice, "reason": "R59"}


def dfile(path, items):
    json.dump(items, open(path, "w"), ensure_ascii=False, indent=2); return path


def git(*args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=F,
                          capture_output=True, text=True).stdout.strip()


# 构造：一条 applied_pending_commit 回执 + 独立登记文件，先不提交
os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
open(os.path.join(F, "pkg/m.txt"), "w").write("m\n")
git("add", "-A"); git("commit", "-qm", "登记文件初始")
head_before = git("rev-parse", "HEAD")
open(os.path.join(F, "pkg/m.txt"), "w").write("m changed\n")
after = "sha256:" + hashlib.sha256(open(os.path.join(F, "pkg/m.txt"), "rb").read()).hexdigest()

receipt = {
    "operation": "probe-op-1", "preview_digest": "sha256:" + "1" * 64, "head_before": head_before,
    "changes": [{"path": "pkg/m.txt", "before": None, "after": after}],
    "receipt_git_state": {"head": head_before, "tracked_paths": 1},
    "result": "applied_pending_commit", "disposition": None,
}
sync_journal(receipt)

states = {item["operation"]: item["state"] for item in wf_tasks.task_receipts(F)}
rec("R59 未提交时为待提交", "applied_pending_commit", states.get("probe-op-1"),
    states.get("probe-op-1") == "applied_pending_commit")

# 提交回执与全部登记文件终态 → 读取即派生 persisted
git("add", "-A"); git("commit", "-qm", "提交回执与登记终态")
states = {item["operation"]: item["state"] for item in wf_tasks.task_receipts(F)}
rec("R59 完整提交后派生 persisted", "persisted", states.get("probe-op-1"),
    states.get("probe-op-1") == "persisted")
rec("R59 工作区干净", "", git("status", "--porcelain"), git("status", "--porcelain") == "")
journal_now = [json.loads(line) for line in
                open(os.path.join(F, ".wf/install/maintenance.jsonl"), encoding="utf-8")
                if line.strip()]
rec("R59 回执本身未被改写（journal 只追加）", "result 仍是 applied_pending_commit",
    journal_now[0].get("result"),
    journal_now[0].get("result") == "applied_pending_commit")

# 重叠任务可开工
rc, payload, out59 = wf(["task-new", "--kind", "ordinary", "--title", "R59 重叠任务",
                         "--template", f"{F}/.wf/templates/task", "--json"], None, "sess-D2")
if rc != 0:
    # 失败时把原文打出来：排查第一步永远是拿事实，不是猜（本文件曾经的教训）
    print("task-new 原文:", (out59 or "")[:600])
facts = (payload or {}).get("facts", {})
task_id = facts.get("task_id")
rec("R59 重叠任务创建", "创建成功", (task_id or "")[:12], bool(task_id))
directory = os.path.join(F, facts["directory"])
block = {"schema_version": 1, "touch_paths": ["pkg/**"],
         "acceptance": [{"id": "a1", "statement": "文件存在", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
prd = f"# R59 重叠任务\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
json.dump([dec(f"approve {task_id}", "approve", digest)], open(wfdrive.temp("r59_a.json"), "w"))
wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r59_a.json"), "--json"],
   {"complexity": "light", "downgrade": {"reason": "单文件", "evidence": "不碰治理面"}}, "sess-D2")
open(os.path.join(F, "pkg/n.txt"), "w").write("n\n")
rc, payload, _ = wf(["task-start", "--task", task_id, "--json"], {}, "sess-D2")
rec("R59 重叠任务可开工（不再 WF_WIP_UNRESOLVED）", "WF_OK", (payload or {}).get("code"), rc == 0)

json.dump(results, open(wfdrive.temp("r59_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
