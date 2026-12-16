import contextlib, json, os, subprocess, sys, tempfile, shutil
from pathlib import Path
from unittest import mock

lib = os.environ["WF_LIB"]
mode = os.environ["WF_MODE"]
sys.path.insert(0, lib)
from wflib import tasks, gates, check, records

TASK_ID = "t-p001"
PRD = """# t

<!-- wf-plan:v1 -->
````json
{"schema_version": 1, "touch_paths": ["a.txt"],
 "acceptance": [{"id": "a1", "statement": "ok", "verification_ids": []}],
 "verifications": []}
````
"""
class Args:
    def __init__(self, argv): self.argv = list(argv)
    def value(self, name):
        if name in self.argv:
            i = self.argv.index(name); return self.argv[i+1] if i+1 < len(self.argv) else None
        return None
    def flag(self, name): return name in self.argv

def git(root, *a, env=None):
    merged = dict(os.environ); merged.update(env or {})
    return subprocess.run(["git", "-c", "user.email=t@e", "-c", "user.name=t", *a], cwd=root, capture_output=True, text=True, env=merged)

def setup():
    root = tempfile.mkdtemp(prefix="wf-p001-")
    git(root, "init", "-q")
    (Path(root)/"a.txt").write_text("v1\n"); git(root, "add", "-A"); git(root, "commit", "-qm", "init")
    d = Path(root)/".wf"/"tasks"/TASK_ID; d.mkdir(parents=True)
    (d/"prd.md").write_text(PRD); (d/"notes.md").write_text("notes\n")
    records.write_json(d/"task.json", {
        "id": TASK_ID, "title": "p001", "status": "in_progress", "phase": "finish",
        "baseline_head": git(root,"rev-parse","HEAD").stdout.strip(),
        "plan": {"version": "v1", "complexity": "light", "tdd": False},
        "entry_snapshot": {"touch_paths": ["a.txt"]},
        "execution": {"required_steps": [], "actions": [], "human_decisions": [], "debug_declarations": []},
    })
    (Path(root)/"a.txt").write_text("v2\n")
    dec = Path(root)/"finish.json"
    dec.write_text(json.dumps([
        {"source":"human:t","at":"2026-12-15T00:00:00Z","subject":f"finish {TASK_ID}","choice":"finish","reason":"ok","task":TASK_ID},
        {"source":"human:t","at":"2026-12-15T00:00:00Z","subject":["a.txt"],"choice":"commit","reason":"ok"},
    ]))
    hook = Path(root)/".git"/"hooks"/"pre-commit"
    hook.write_text("#!/bin/sh\n"
                    "if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then exit 0; fi\n"
                    "dir=$(ls -d .wf/tasks/archive/*/*" + TASK_ID + "* | head -1)\n"
                    "printf '\\n<!-- hook -->\\n' >> \"$dir/prd.md\"\n"
                    "git add -A -- \"$dir\"\n")
    hook.chmod(0o755)
    return root, dec

if mode == "make-bad":
    root, dec = setup()
    ctx = mock.Mock(root=root)
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(tasks, "write_scope"))
        stack.enter_context(mock.patch.object(tasks, "require_held_for", return_value=(None, {})))
        stack.enter_context(mock.patch.object(gates, "final_gate_nonstep", return_value=(True, None, {})))
        stack.enter_context(mock.patch.object(gates, "evaluate", return_value=[]))
        stack.enter_context(mock.patch.object(check, "resolve_verifications", return_value=[]))
        try:
            payload = tasks.cmd_archive(ctx, Args(["--task", TASK_ID, "--decision", str(dec)]))
            print("baseline archive code:", payload.get("code"), "persisted:", (payload.get("facts",{}).get("archive_persisted") or {}).get("persisted"))
        except tasks.TaskError as exc:
            print("baseline archive raised:", exc.code, exc.facts.get("stage"))
    print("ROOT:", root)
    Path("/tmp/wf-l/p001-root.txt").write_text(root)
else:
    root = Path(open("/tmp/wf-l/p001-root.txt").read().strip())
    def report(label, repo):
        task = tasks.load_task(repo, TASK_ID)
        sf = tasks.settlement_facts(repo, task)
        ap = tasks.archive_persisted(repo, task)
        print(label, "settled=", sf.get("settled"), "state=", sf.get("state"),
              "verifiable=", sf.get("verifiable"), "reason=", sf.get("reason"),
              "ap.reason=", ap.get("reason"))
    report("candidate original:", root)
    clone = Path(tempfile.mkdtemp(prefix="wf-p001-clone-")) / "clone"
    git(root, "clone", "-q", f"file://{root}", str(clone))
    print("clone HEAD has bad prd:", "hook" in git(clone, "show", f"HEAD:{(git(root,'ls-tree','-r','--name-only','HEAD').stdout.splitlines()) and [p for p in git(clone,'ls-tree','-r','--name-only','HEAD').stdout.splitlines() if p.endswith('/prd.md')][0]}").stdout)
    report("candidate clean clone:", clone)
    shutil.rmtree(clone.parent, ignore_errors=True)
