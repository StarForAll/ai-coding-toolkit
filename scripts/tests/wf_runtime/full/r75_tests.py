#!/usr/bin/env python3
"""第三十九轮 R75：bind 实例一致性、报告重哈希、槽位完整性、巡检治理面、锁存活探测。"""
import hashlib, json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wfdrive
sys.path.insert(0, wfdrive.LIB)
from wflib import gates as wf_gates, tasks as wf_tasks, lock as wf_lock, cli as wf_cli

F = wfdrive.FIX
results = []

EXTERNAL_ACK = wfdrive.temp("wf_external_ack.json")
if not os.path.exists(EXTERNAL_ACK):
    json.dump([{"source": "human (test)", "at": "2026-11-04T00:00:00.000000Z",
                "subject": "external-changes", "object_digest": "sha256:" + "0" * 64,
                "choice": "已核对无影响", "reason": "夹具提交均为本任务改动"}],
              open(EXTERNAL_ACK, "w"), ensure_ascii=False)
AT = "2026-11-04T09:00:00.000000Z"
REPORT = ("<!-- wf-review-agent:v1 status=done -->\n"
          "<!-- wf-review-report:v1 -->\n```json\n{body}\n```\n")
AXES = ("range", "acceptance", "contract", "regression", "testability")
NOTES = wfdrive.temp("r75_notes.json")


def notes(sid="sess-A1"):
    """Check 前按当前交付摘要重写双轴结论（结论绑定本次内容，2026-12-02 盲审 #4）。"""
    return wfdrive.write_notes(
        NOTES,
        {"standard": {"conclusion": "pass", "basis": "b"},
         "requirement": {"conclusion": "pass", "basis": "b"}},
        sid=sid)


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def wf(args, inputs=None, sid="sess-A1", **kw):
    return wfdrive.run(args, inputs=inputs, sid=sid, show=False, **kw)


def dec(subject, choice, digest="sha256:" + "0" * 64):
    return {"source": "human", "at": AT, "subject": subject, "artifacts": wfdrive.plan_artifacts(subject), "object_digest": digest, "choice": choice,
            "reason": "R75"}


def gen():
    return None



def clean():
    subprocess.run(["git", "add", "-A"], cwd=F, capture_output=True)
    subprocess.run(["git", "commit", "-qm", "cap", "--allow-empty"], cwd=F, capture_output=True)


os.makedirs(os.path.join(F, "pkg"), exist_ok=True)
clean()
rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", "R75 治理",
                     "--template", f"{F}/.wf/templates/task", "--json"], None, "sess-A1")
facts = (payload or {}).get("facts", {})
task_id = facts.get("task_id")
directory = os.path.join(F, facts["directory"])
block = {"schema_version": 1, "touch_paths": ["pkg/**"],
         "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
         "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["/usr/bin/python3", "-c", "print(1)"]},
                            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]}
prd = f"# R75\n\n<!-- wf-plan:v1 -->\n```json\n{json.dumps(block, ensure_ascii=False, indent=2)}\n```\n"
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
for name in ("design.md", "implement.md"):
    open(os.path.join(directory, name), "w").write(f"# {name}\n\n内容。\n")
_approve = dec(f"approve {task_id}", "approve", "sha256:" + hashlib.sha256(prd.encode()).hexdigest())
_approve["plan"] = {"complexity": "complex"}
json.dump([_approve], open(wfdrive.temp("r75_a.json"), "w"))
wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("r75_a.json"), "--json"],
   {"complexity": "complex"}, "sess-A1")
open(os.path.join(F, "pkg/a.py"), "w").write("a\n")
wf(["task-start", "--task", task_id, "--json"], {}, "sess-A1")

# ---- 1. bind 已移除；对象由显式 --task 给出 ----

# ---- 2. 审查：槽位完整性与报告重哈希 ----
wf(["task-check", "--task", task_id, "--review-notes", notes("sess-A1"),
                    "--decision", EXTERNAL_ACK, "--json"], {}, "sess-A1")
check = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8")).get("check") or {}
anchor = (check.get("anchor") or {}).get("check_anchor")


def launch(slots):
    # K6 第 3 类：材料外发要有对应的确认入库（只在请求里写 export_decision 不够）
    _auth = wfdrive.temp("r75_export.json")
    json.dump([{"choice": "export", "task": task_id, "materials": ["diff", "requirement", "test_results"], "paths": ["pkg/**"], "quote": "人同意把材料外发给审查 CLI",
                "by": "human:test", "at": "2026-11-10T00:00:00.000000Z",
                "source": "user-declared"}],
              open(_auth, "w"), ensure_ascii=False)
    wf(["authorize", "record", "--task", task_id, "--file", _auth, "--json"],
       {}, "sess-A1")
    request = {"readable_scope": {"business_code": ["pkg/**"], "spec": [],
                                  "prd": os.path.relpath(os.path.join(directory, "prd.md"), F),
                                  "artifacts": []},
               "exclusions": []}
    path = wfdrive.temp("r75_launch.json")
    json.dump(request, open(path, "w"), ensure_ascii=False)
    return wf(["review-launch", "--task", task_id, "--launch-request", path, "--json"],
              {}, "sess-A1")


def report(staging, slot, cli_name, **over):
    body = {"protocol": "wf-review-min-v1", "task-id": task_id, "round": 1,
            "check-anchor": {"check_id": check.get("id"), "check_anchor": anchor},
            "read-scope": ["pkg/**"],
            "axes": {axis: {"conclusion": "pass", "basis": "b"} for axis in AXES},
            "findings": [], "verdict": "pass"}
    body.update(over)
    directory_slot = staging
    os.makedirs(directory_slot, exist_ok=True)
    path = os.path.join(directory_slot, f"review-{cli_name}.md")
    open(path, "w", encoding="utf-8").write(REPORT.format(body=json.dumps(body, ensure_ascii=False, indent=2)))
    return path


rc, payload, _ = launch([("slot-a", "codex"), ("slot-b", "pi"), ("slot-c", "claude")])
import glob
review_root = os.path.join(tempfile.gettempdir(), "wf-review")
staging = glob.glob(os.path.join(review_root, "*", task_id, "round-1"))[0]
for slot, cli_name in (("slot-a", "codex"), ("slot-b", "pi")):
    p = report(staging, slot, cli_name)
    wf(["review-import", "--task", task_id, "--round", "1", "--json"],
       {}, "sess-A1")
main_path = wfdrive.write_main_review(wfdrive.temp("r75_main.json"), task_id, ["codex", "pi"])
rc, payload, _ = wf(["review-decide", "--task", task_id, "--round", "1",
                     "--main-review", main_path, "--json"],
                    {}, "sess-A1")
rec("2 两份报告即可判定（不再声明份数）", "WF_OK", (payload or {}).get("code"), rc == 0)

# 直接改写已归档报告文件 → 门禁应失效
record_path = os.path.join(directory, "task.json")
record = json.load(open(record_path, encoding="utf-8"))
target = record["reviews"]["imported"][0]
print("r75 imported keys:", sorted(target))
report_path = target.get("report_path") or target.get("path")
with open(os.path.join(F, report_path), "a", encoding="utf-8") as handle:
    handle.write("\n被改写\n")
json.dump(wfdrive.envelope({}, "sess-A1"), open(wfdrive.temp("r75_env.json"), "w"), ensure_ascii=False)
ctx = wf_cli.Context(F, ["--envelope", wfdrive.temp("r75_env.json")])
ok_flag, code, facts = wf_gates.verify_step(ctx, record, "task.review-passed")
from wflib import review as _review
_decided, _undecided = _review.split_unverifiable(ctx, record)
_unverifiable = list(_decided or []) + list(_undecided or [])
rec("2c 报告被改写是保管事实，不使已判定结论失效",
    "binding 仍成立且 split_unverifiable 列出该报告",
    f"ok={ok_flag} code={code} unavailable={len(_unverifiable or [])}",
    ok_flag is True and bool(_unverifiable))

# ---- 3. 巡检消费 reclaim / inspection 键 ----
rc, payload, _ = wf(["inspect", "--json"], {}, "sess-A1")
governance = ((payload or {}).get("facts") or {}).get("governance") or {}
rec("3 巡检输出治理面", "含 archive_terminals/spec_usage/inspection",
    sorted(governance),
    {"archive_terminals", "spec_usage", "inspection"} <= set(governance))
rec("3b 消费 inspection_every_tasks", "every_tasks=10",
    (governance.get("inspection") or {}).get("every_tasks"),
    (governance.get("inspection") or {}).get("every_tasks") == 10)
rec("3c 消费 spec_reclaim_tasks", "reclaim_threshold=5",
    (governance.get("spec_usage") or {}).get("reclaim_threshold"),
    (governance.get("spec_usage") or {}).get("reclaim_threshold") == 5)

# ---- 4. 锁文件里的持锁者事实（2026-12-10：holder_mark 读口删除，测试直接读文件） ----
lock_path = os.path.join(F, ".wf-lock")
_absent = (not os.path.exists(lock_path)) or "holder " not in open(lock_path, encoding="utf-8").read()
rec("4 无持锁时没有持有者标记", "absent", _absent, _absent)
with wf_lock.acquire(F, holder_hint="R75") as handle:
    inside = open(lock_path, encoding="utf-8").read()
    handle.release()
rec("4b 持锁期间登记存活进程", "holder pid 匹配本进程",
    inside.strip(), "holder " in inside and f"pid={os.getpid()}" in inside)

json.dump(results, open(wfdrive.temp("r75_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
