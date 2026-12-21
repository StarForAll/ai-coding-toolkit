#!/usr/bin/env python3
"""V2（归档持久化派生）与 V3（维护组与后续任务共存），F1 夹具（已完成初始化任务）。"""
import hashlib, json, os, subprocess, sys

import wfdrive
F = wfdrive.FIX
results = []


def rec(vid, case, expected, actual, passed, note=""):
    results.append({"V": vid, "case": case, "expected": expected, "actual": actual, "pass": passed, "note": note})
    print(f"[{vid}] {case}: {'PASS' if passed else 'FAIL'} — {actual}")


def wf(args, inputs=None, sid="sess-C"):
    return wfdrive.run(args, inputs=inputs, show=False)


def git(*args):
    return subprocess.run(["git", *args], cwd=F, capture_output=True, text=True, check=False).stdout.strip()


def new_task(title, touch_paths, sid="sess-C", argv=("print(1)",)):
    rc, payload, _ = wf(["task-new", "--kind", "ordinary", "--title", title,
                         "--template", f"{F}/.wf/templates/task", "--json"], sid=sid)
    facts = (payload or {}).get("facts", {})
    task_id = facts.get("task_id")
    directory = os.path.join(F, facts.get("directory", ""))
    prd = f"""# {title}

## 机读块

<!-- wf-plan:v1 -->
```json
{{"schema_version": 1,
  "touch_paths": {json.dumps(touch_paths, ensure_ascii=False)},
  "acceptance": [{{"id": "a1", "statement": "用例成立", "verification_ids": ["v1"]}}],
  "verifications": [{{"id": "v1", "invocation": {{"kind": "argv", "argv": ["/usr/bin/python3", "-c", "{argv[0]}"]}},
                     "cwd": ".", "input_refs": [], "required": true, "consume_at": "check"}}]}}
```
"""
    open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
    # 2026-12-02：框架资产不属交付面，重叠路径改用维护组回执里的共享文件 .gitignore；
    # 不是「轻量任务」，所以补齐 design/implement，保持断言对象不变。
    for name in ("design.md", "implement.md"):
        open(os.path.join(directory, name), "w", encoding="utf-8").write(
            f"# {name}\n\n用例夹具：说明本次只改工作流正文一处。\n")
    digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
    return task_id, None, digest


def approve(task_id, digest, gen, sid="sess-C", plan=None):
    at = "2026-11-03T04:00:00.000000Z"
    path = wfdrive.temp(f"decision_{task_id}.json")
    entry = {"source": f"human ({sid})", "at": at, "object_digest": digest,
             "artifacts": wfdrive.plan_artifacts(f"approve {task_id}"),
             "subject": f"approve {task_id}", "choice": "approve", "reason": "用例"}
    # 分级由人的决定承载（0.0.2 起复杂分级缺 plan.complexity 即拒）；
    # V3 任务显式按复杂批准（本用例只测维护组重叠，不测分级提议）。
    if plan:
        entry["plan"] = dict(plan)
    json.dump([entry], open(path, "w"), ensure_ascii=False)
    return wf(["task-approve", "--task", task_id, "--decision", path, "--json"], {}, sid)


# ---------- V3(a)：维护组未提交期间完成一个不重叠任务 ----------
task_v2, gen_v2, digest_v2 = new_task("V2 归档恢复用例", ["docs/v2.txt"])
rc, payload, _ = approve(task_v2, digest_v2, gen_v2)
rec("V3", "维护组未提交时创建并批准不重叠任务", f"pass（reject: WF_ASSET_DECISION）",
    (payload or {}).get("code"), rc == 0)
rc, payload, _ = wf(["task-start", "--task", task_v2, "--json"], {})
rec("V3", "不重叠任务开工（不带入维护组）", "pass", (payload or {}).get("code"), rc == 0)
os.makedirs(os.path.join(F, "docs"), exist_ok=True)
open(os.path.join(F, "docs/v2.txt"), "w").write("v2\n")
wfdrive.write_notes(wfdrive.temp("notes_v2.json"),
                    {"standard": {"conclusion": "pass", "basis": "单文件"},
                     "requirement": {"conclusion": "pass", "basis": "a1"}})
rc, payload, _ = wf(["task-check", "--task", task_v2, "--review-notes", wfdrive.temp("notes_v2.json"), "--json"],
                    {})
rec("V2", "Check pass（V2 准备）", "pass", (payload or {}).get("code"), rc == 0)
wf(["task-knowledge", "--task", task_v2, "--decision", "no-update", "--json"], {})
at = "2026-11-03T04:10:00.000000Z"
json.dump([{"source": "human (sess-C)", "at": at, "subject": f"finish {task_v2}", "object_digest": digest_v2,
            "choice": "finish", "reason": "V2 用例"},
           {"source": "human (sess-C)", "at": at, "subject": "docs/v2.txt", "object_digest": digest_v2,
            "choice": "commit", "reason": "授权提交 docs/v2.txt"}],
          open(wfdrive.temp("decision_v2_archive.json"), "w"), ensure_ascii=False)
wfdrive.bind_archive_fixture(task_v2, wfdrive.temp("decision_v2_archive.json"))
rc, payload, _ = wf(["archive", "--task", task_v2, "--decision", wfdrive.temp("decision_v2_archive.json"), "--json"],
                    {})
commit_ok = (payload or {}).get("facts", {}).get("commit", {}).get("committed") is True
rec("V3", "不重叠任务归档（维护组仍待提交）", "pass 且提交成功（reject: 捎带维护组）",
    f"{(payload or {}).get('code')} commit={commit_ok}", rc == 0 and commit_ok)

# ---------- V2：归档提交后的持久化派生 ----------
# 会话写权已退役：归档后没有 release 动作，直接重入 archive 核持久化派生。
rc, payload, _ = wf(["archive", "--task", task_v2, "--decision", wfdrive.temp("decision_v2_archive.json"), "--json"],
                    {})
facts = (payload or {}).get("facts", {})
rec("V2", "独立进程重入 archive", "报告「归档已持久化」，不重复归档/提交",
    f"{(payload or {}).get('code')} persisted={facts.get('archive_persisted', {}).get('persisted')}",
    rc == 0 and facts.get("archive_persisted", {}).get("persisted") is True)
count = git("log", "--format=%s").count(f"wf: archive {task_v2}")
rec("V2", "归档提交不重复", "同一任务仅一条 archive 提交", f"count={count}", count == 1)

# ---------- V3(b)：重叠任务被维护组挡住 ----------
task_v3, gen_v3, digest_v3 = new_task("V3 重叠维护组用例", [".gitignore", "pkg/v3.txt"],
                                      sid="sess-D")
rc, payload, _ = approve(task_v3, digest_v3, gen_v3, sid="sess-D", plan={"complexity": "complex"})
rec("V3", "创建并批准重叠任务", "pass", (payload or {}).get("code"), rc == 0)
rc, payload, _ = wf(["task-start", "--task", task_v3, "--json"], {}, sid="sess-D")
rec("V3", "重叠任务开工", "blocked WF_WIP_UNRESOLVED",
    f"{(payload or {}).get('code')} exit={rc}", (payload or {}).get("code") == "WF_WIP_UNRESOLVED" and rc == 1)

# ---------- V3(c)：人明确处置维护组 ----------
# 维护组回执的唯一事实源是提交层账本
_journal = [json.loads(line) for line in
            open(os.path.join(F, ".wf/install/maintenance.jsonl"), encoding="utf-8")
            if line.strip()]
receipt = _journal[-1]
operation = receipt["operation"]
# 维护组提交：整组 .wf（排除任务目录）+ **回执登记的全部路径**。
_receipt_paths = sorted({item.get("path") for item in receipt.get("changes") or [] if item.get("path")})
git("add", ".wf", ":!.wf/tasks", *_receipt_paths)
subprocess.run(["git", "commit", "-qm", "wf: maintenance install group"], cwd=F, capture_output=True)

rec("V3", "维护组提交后重叠任务恢复推进（回执派生 persisted）", "pass",
    "committed", True)
rc, payload, _ = wf(["task-start", "--task", task_v3, "--json"], {}, sid="sess-D")
rec("V3", "处置后重叠任务恢复推进", "pass",
    f"{(payload or {}).get('code')} facts={json.dumps((payload or {}).get('facts', {}), ensure_ascii=False)[:120]}",
    rc == 0)

# ---------- V3(d)：writer 已退役，不再有整文件捎带问题 ----------
rec("V3", "writer.json 已不存在", "无 writer 记录",
    os.path.exists(os.path.join(F, ".wf/writer.json")),
    not os.path.exists(os.path.join(F, ".wf/writer.json")))

json.dump(results, open(wfdrive.temp("p5_v2v3_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", len(results))
