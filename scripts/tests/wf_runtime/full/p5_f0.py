#!/usr/bin/env python3
"""F0（全新项目：无 Git/无基线）：自举 + Git 就绪。夹具由 install.py 从发行树安装。"""
import hashlib, json, os, subprocess, sys

import wfdrive
F = wfdrive.FIX
SID = "sess-F"
results = []


def rec(case, expected, actual, passed, note=""):
    results.append({"case": case, "expected": expected, "actual": actual, "pass": passed, "note": note})
    print(f"[F0] {case}: {'PASS' if passed else 'FAIL'} — {actual}")


def wf(args, inputs=None):
    return wfdrive.run(args, inputs=inputs, show=False)


rc, payload, _ = wf(["status", "--json"])
rec("安装后启用（无 Git/无基线）", "pass", (payload or {}).get("code"), rc == 0)

rc, payload, _ = wf(["task-new", "--kind", "initialize", "--title", "初始化项目基线",
                     "--template", f"{F}/.wf/templates/task", "--json"])
facts = (payload or {}).get("facts", {})
task_id = facts.get("task_id")
if not task_id:
    print("task-new failed", payload); raise SystemExit(1)
directory = os.path.join(F, facts.get("directory", ""))
record_path = os.path.join(directory, "task.json")
try:
    task_record = json.load(open(record_path, encoding="utf-8"))
except (OSError, ValueError):
    task_record = {}
rec("无 Git 时仍可创建规划", "pass（任务记录落盘且 id 一致）",
    f"rc={rc} id={task_record.get('id')}",
    rc == 0 and bool(task_id) and task_record.get("id") == task_id)

prd = '''# 初始化项目基线

## 机读块

<!-- wf-plan:v1 -->
```json
{"schema_version": 1,
 "touch_paths": [".wf/baseline.md", ".wf/project-config.json", ".wf/spec/index.md",
                 ".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"],
 "acceptance": [{"id": "a1", "statement": "骨架文件生成且可解析", "verification_ids": ["v1"]}],
 "verifications": [{"id": "v1", "invocation": {"kind": "argv",
   "argv": ["/usr/bin/python3", "-c", "import json,os; json.load(open('.wf/project-config.json')); os.stat('.wf/baseline.md'); print('ok')"]},
   "cwd": ".", "input_refs": [], "required": true, "consume_at": "check"}]}
```
'''
open(os.path.join(directory, "prd.md"), "w", encoding="utf-8").write(prd)
digest = "sha256:" + hashlib.sha256(prd.encode()).hexdigest()
at = "2026-11-03T07:00:00.000000Z"
json.dump([{"source": "human (sess-F)", "at": at, "subject": f"approve {task_id}",
            "object_digest": digest,
            "artifacts": wfdrive.plan_artifacts(f"approve {task_id}"),
            "choice": "approve", "reason": "F0 自举"}],
          open(wfdrive.temp("f0_approve.json"), "w"), ensure_ascii=False)
inputs = {"complexity": "light",
          "downgrade": {"reason": "初始化任务只生成骨架，项目无既有治理面与外部契约",
                        "evidence": "全新项目；治理面块随本任务首次生成且 paths 为空"}}
rc, payload, _ = wf(["task-approve", "--task", task_id, "--decision", wfdrive.temp("f0_approve.json"), "--json"], inputs)
rec("批准初始化规划", "pass", (payload or {}).get("code"), rc == 0)

rc, payload, _ = wf(["task-start", "--task", task_id, "--json"], inputs)
rec("无 HEAD 时开工", "blocked WF_CAPABILITY_UNAVAILABLE",
    f"{(payload or {}).get('code')} exit={rc}",
    (payload or {}).get("code") == "WF_CAPABILITY_UNAVAILABLE" and rc == 1)

# 人授权建立 Git 就绪：只暂存骨架并产生首个 HEAD
subprocess.run(["git", "init", "-q"], cwd=F, check=False)
subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=F, check=False)
subprocess.run(["git", "config", "user.name", "tester"], cwd=F, check=False)
subprocess.run(["git", "add", ".wf", ".gitignore"], cwd=F, check=False)
subprocess.run(["git", "commit", "-qm", "wf: initial skeleton"], cwd=F, check=False)
# 断言必须核退出码与可解析的提交对象：空仓里 rev-parse HEAD 会打印 "HEAD" 并以 128 退出，
# 只看 stdout 非空会把「没有提交」误判为通过（2026-11-05 第三轮复审 N7）。
probe = subprocess.run(["git", "rev-parse", "HEAD"], cwd=F, capture_output=True, text=True)
verify = subprocess.run(["git", "rev-parse", "--verify", "HEAD^{commit}"], cwd=F,
                        capture_output=True, text=True)
head = probe.stdout.strip() if probe.returncode == 0 else ""
# core.quotepath=false：中文任务目录否则会被 git 加引号，前缀判断失真
_tree = subprocess.run(["git", "-c", "core.quotepath=false", "ls-tree", "-r", "--name-only", "HEAD"],
                       cwd=F, capture_output=True, text=True)
_tree_paths = [line for line in (_tree.stdout or "").splitlines() if line.strip()]
rec("人授权建立首个 HEAD", "rev-parse 退出 0、HEAD^{commit} 可解析、提交树只含骨架",
    f"rc={probe.returncode} verify={verify.returncode} head={head[:8]} "
    f"skeleton_only={all(p.startswith(('.wf/', '.gitignore')) for p in _tree_paths)}",
    probe.returncode == 0 and verify.returncode == 0 and bool(head)
    and _tree.returncode == 0
    and all(path.startswith((".wf/", ".gitignore")) for path in _tree_paths))

rc, payload, _ = wf(["task-start", "--task", task_id, "--json"], inputs)
rec("Git 就绪后开工", "pass", (payload or {}).get("code"), rc == 0)

skeleton = json.load(open(f"{F}/.wf/templates/project-config.skeleton.json"))
skeleton["project_id"] = os.urandom(16).hex()
baseline = open(f"{F}/.wf/templates/baseline.md", encoding="utf-8").read()
for key, value in (("scope", "全新示例项目"), ("non-goals", "不引入依赖"), ("acceptance", "骨架可解析"),
                   ("architecture", "单包"), ("risks", "无"), ("verification-commands", "/usr/bin/python3 -c \"print(1)\""),
                   ('"__WF_REQUIRED__"', '"本项目暂无特别约束路径"'),
                   ('"__WF_REQUIRED__"', '"dsh session F"'),
                   ('"__WF_REQUIRED__"', '"2026-11-03"')):
    baseline = baseline.replace("{{WF_REQUIRED:%s}}" % key if not key.startswith('"') else key, value, 1)
# spec 骨架是 index + 两份 checklist 三件套：索引模板链接 pre-dev-checklist.md /
# quality-checklist.md，缺任一份都会被共享结构校验判成悬空引用（archive WF_CHECK_FAILED）。
proposal = {"files": [
    {"path": ".wf/project-config.json", "content": json.dumps(skeleton, indent=2, ensure_ascii=False) + "\n", "before": None},
    {"path": ".wf/baseline.md", "content": baseline, "before": None},
    {"path": ".wf/spec/index.md", "content": open(f"{F}/.wf/templates/spec/index.md", encoding="utf-8").read(), "before": None},
    {"path": ".wf/spec/pre-dev-checklist.md", "content": open(f"{F}/.wf/templates/spec/pre-dev-checklist.md", encoding="utf-8").read(), "before": None},
    {"path": ".wf/spec/quality-checklist.md", "content": open(f"{F}/.wf/templates/spec/quality-checklist.md", encoding="utf-8").read(), "before": None},
]}
sys.path.insert(0, wfdrive.LIB)
from wflib import records as _wf_records

# 当前契约（decisions.decision_binds_task）：批准决定只认结构化 `task` 字段绑定对象，
# subject 只是人读线索；缺 task 的 approval 会被 baseline-apply 以 WF_RECORD_INVALID 拒绝。
proposal["approval"] = {"source": "human terminal", "at": "2026-11-07T00:00:00.000000Z",
                        "task": task_id,
                        "subject": "F0 baseline proposal", "choice": "approve",
                        "object_digest": _wf_records.plain_digest({"files": proposal["files"]}),
                        "reason": "F0 初始化基线"}
json.dump(proposal, open(wfdrive.temp("f0_proposal.json"), "w"), ensure_ascii=False, indent=2)
rc, payload, _ = wf(["baseline-apply", "--task", task_id, "--proposal", wfdrive.temp("f0_proposal.json"), "--json"], inputs)
rec("初始化落盘骨架", "pass", (payload or {}).get("code"), rc == 0)

wfdrive.write_notes(wfdrive.temp("f0_notes.json"),
                    {"standard": {"conclusion": "pass", "basis": "骨架文件核对"},
                     "requirement": {"conclusion": "pass", "basis": "a1 由 v1 覆盖"}})
rc, payload, _ = wf(["task-check", "--task", task_id, "--review-notes", wfdrive.temp("f0_notes.json"), "--json"], inputs)
rec("Check pass", "pass", (payload or {}).get("code"), rc == 0)
wf(["task-knowledge", "--task", task_id, "--decision", "no-update", "--json"], inputs)
json.dump([{"source": "human (sess-F)", "at": at, "subject": f"finish {task_id}", "object_digest": digest,
            "choice": "finish", "reason": "F0 初始化"},
           {"source": "human (sess-F)", "at": at,
            "subject": ".wf/project-config.json,.wf/baseline.md,.wf/spec/index.md,"
                       ".wf/spec/pre-dev-checklist.md,.wf/spec/quality-checklist.md",
            "object_digest": digest, "choice": "commit", "reason": "授权提交初始化产物"}],
          open(wfdrive.temp("f0_archive.json"), "w"), ensure_ascii=False)
wfdrive.bind_archive_fixture(task_id, wfdrive.temp("f0_archive.json"))
rc, payload, _ = wf(["archive", "--task", task_id, "--decision", wfdrive.temp("f0_archive.json"), "--json"], inputs)
rec("归档", "pass", (payload or {}).get("code"), rc == 0)
json.dump(results, open(wfdrive.temp("p5_f0_results.json"), "w"), ensure_ascii=False, indent=2)
print("saved", len(results))
