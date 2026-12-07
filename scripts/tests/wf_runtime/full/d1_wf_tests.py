#!/usr/bin/env python3
"""C 段实跑：provider=wf 的签发路径端到端（携带/恢复/丢失/复制到新会话）。"""
import json, os, subprocess, uuid
F = os.environ.get("WF_FIX", "/tmp/wf-fixtures/d1")
WF = os.path.join(F, ".wf/bin/wf.py")
import wfdrive
PYTHON = wfdrive.PYTHON
results = []


def rec(name, expected, actual, ok):
    results.append({"case": name, "expected": expected, "actual": actual, "pass": bool(ok)})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {actual}")


def run(args, inputs=None, issued=None, activation=True, instance_id=None):
    env = {"session": {"provider": "wf", "identity": {"issued_id": issued}, "instance_id": instance_id,
                       "activation": ({"enabled": True, "start_source": "human:test",
                                       "enabled_at": "2026-11-05T00:00:00.000000Z"} if activation else None)},
           "inputs": inputs or {}}
    proc = subprocess.run([PYTHON, WF] + list(args), cwd=F, input=json.dumps(env), capture_output=True, text=True)
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else None
    except ValueError:
        payload = None
    return proc.returncode, payload, proc.stdout


ISSUED = uuid.uuid4().hex
print("wf 签发 id：", ISSUED[:12] + "…")

rc, payload, _ = run(["task-new", "--kind", "ordinary", "--title", "wf 签发路径",
                      "--template", f"{F}/.wf/templates/task", "--json"], None, ISSUED)
facts = (payload or {}).get("facts", {})
task_id, gen = facts.get("task_id"), facts.get("generation")
rec("C-1 wf 签发身份首次建任务", "WF_OK", (payload or {}).get("code"), rc == 0 and bool(task_id))

rc, payload, _ = run(["status", "--task", task_id, "--json"], {"generation": gen}, ISSUED)
_text = json.dumps((payload or {}).get("facts") or {}, ensure_ascii=False)
rec("C-2 显式 --task 可读该任务", "包含 task id", task_id in _text, rc == 0 and task_id in _text)

rc, payload, _ = run(["task-start", "--task", task_id, "--json"], {"generation": gen}, ISSUED, activation=False)
rec("C-3 显式 --task 不因缺 activation 被拒", "非 WF_NOT_ENABLED", (payload or {}).get("code"),
    (payload or {}).get("code") != "WF_NOT_ENABLED")

rc, payload, _ = run(["enable", "--json"], {"generation": gen}, ISSUED)
rec("C-4 legacy enable 仍可用", "WF_OK", (payload or {}).get("code"), rc == 0)

OTHER = uuid.uuid4().hex
rc, payload, _ = run(["status", "--task", task_id, "--json"], {"generation": gen}, OTHER)
_text = json.dumps((payload or {}).get("facts") or {}, ensure_ascii=False)
rec("C-5 另一身份也能按 --task 读同一对象", "WF_OK", (payload or {}).get("code"),
    rc == 0 and task_id in _text)
rc, payload, _ = run(["task-pause", "--task", task_id, "--reason", "S1", "--json"], {"generation": gen}, OTHER)
rec("C-5b 另一身份可显式写同一对象", "WF_OK", (payload or {}).get("code"),
    (payload or {}).get("code") == "WF_OK")

rc, payload, _ = run(["status", "--task", task_id, "--json"], {"generation": gen}, None)
_text = json.dumps((payload or {}).get("facts") or {}, ensure_ascii=False)
rec("C-6 无 issued_id 仍可按 --task 读", "WF_OK", (payload or {}).get("code"),
    rc == 0 and task_id in _text)

json.dump(results, open("/tmp/d1_wf_results.json", "w"), ensure_ascii=False, indent=2)
print("saved", sum(1 for r in results if r["pass"]), "/", len(results))
