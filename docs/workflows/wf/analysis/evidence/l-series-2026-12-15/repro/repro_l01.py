import contextlib, json, os, subprocess, sys, tempfile, traceback
from unittest import mock
from pathlib import Path

REPO = Path("/home/xzc/projects/personal/ai-coding-toolkit")
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))
from wflib import tasks, gates, check

TASK_ID = "t-l01"
PRD = """# t

<!-- wf-plan:v1 -->
````json
{"schema_version": 1, "touch_paths": ["a.txt"],
 "acceptance": [{"id": "a1", "statement": "ok", "verification_ids": []}],
 "verifications": []}
````
"""

def git(root, *args, check=False):
    return subprocess.run(["git", "-c", "user.email=t@e", "-c", "user.name=t", *args],
                          cwd=root, capture_output=True, text=True, check=check)

class _Args:
    def __init__(self, argv): self.argv = list(argv)
    def value(self, name):
        if name in self.argv:
            i = self.argv.index(name)
            return self.argv[i+1] if i+1 < len(self.argv) else None
        return None
    def flag(self, name): return name in self.argv

def make(root):
    git(root, "init", "-q", check=True)
    (Path(root)/"a.txt").write_text("v1\n")
    git(root, "add", "-A", check=True); git(root, "commit", "-qm", "init", check=True)
    d = Path(root)/".wf"/"tasks"/TASK_ID
    d.mkdir(parents=True)
    (d/"prd.md").write_text(PRD)
    (d/"notes.md").write_text("notes v1\n")
    from wflib import records
    records.write_json(d/"task.json", {
        "id": TASK_ID, "title": "L01", "status": "in_progress", "phase": "finish",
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
    return dec

def archive(root, dec, patch=None):
    ctx = mock.Mock(root=str(root))
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(tasks, "write_scope"))
        stack.enter_context(mock.patch.object(tasks, "require_held_for", return_value=(None, {})))
        stack.enter_context(mock.patch.object(gates, "final_gate_nonstep", return_value=(True, None, {})))
        stack.enter_context(mock.patch.object(gates, "evaluate", return_value=[]))
        stack.enter_context(mock.patch.object(check, "resolve_verifications", return_value=[]))
        if patch: stack.enter_context(patch)
        return tasks.cmd_archive(ctx, _Args(["--task", TASK_ID, "--decision", str(dec)]))

def hook(root, body):
    p = Path(root)/".git"/"hooks"/"pre-commit"
    p.write_text("#!/bin/sh\nset -e\n" + body)
    p.chmod(0o755)
    return p

def show(root):
    print("--- git log --oneline:")
    print(git(root,"log","--oneline","--all","-5").stdout)
    print("--- head name-status:")
    print(git(root,"show","--no-renames","--name-status","--format=","HEAD").stdout)
    print("--- status:")
    print(git(root,"status","--porcelain").stdout)
    rec = git(root,"ls-tree","-r","--full-tree","--name-only","HEAD").stdout
    print("--- archive files in HEAD:", [l for l in rec.splitlines() if ".wf/tasks/archive/" in l])

def scenario(name, body, verify):
    root = tempfile.mkdtemp(prefix="wf-l01-")
    dec = make(root)
    hook(root, body)
    print("=====", name)
    try:
        payload = archive(root, dec)
        print("archive code:", payload.get("code"))
        print("archive facts keys:", sorted((payload.get("facts") or {}).keys()))
        print(json.dumps(payload.get("facts", {}).get("archive_persisted"), ensure_ascii=False))
    except tasks.TaskError as exc:
        print("archive raised:", exc.code, json.dumps(exc.facts, ensure_ascii=False)[:1200])
    show(root)
    try: verify(root)
    except AssertionError as exc: print("VERIFY:", exc)
    print("root:", root)

def verify_no_commit(root):
    pass

PREFIX = 'if ! git diff --cached --name-only | grep -q "^\\.wf/tasks/archive/"; then exit 0; fi\n'
scenario("modify+restage prd.md",
        PREFIX + 'f=$(ls .wf/tasks/archive/*/*/prd.md | head -1)\nsed -i "s/ok/OKHACK/" "$f"\ngit add -A -- .wf/tasks/archive\n',
        verify_no_commit)
scenario("add extra file",
        PREFIX + 'd=$(dirname $(ls .wf/tasks/archive/*/*/prd.md | head -1))\ntouch "$d/extra.md"\ngit add -A -- .wf/tasks/archive\n',
        verify_no_commit)
scenario("delete required record",
        PREFIX + 'f=$(ls .wf/tasks/archive/*/*/prd.md | head -1)\nrm "$f"\ngit add -A -- .wf/tasks/archive\n',
        verify_no_commit)
