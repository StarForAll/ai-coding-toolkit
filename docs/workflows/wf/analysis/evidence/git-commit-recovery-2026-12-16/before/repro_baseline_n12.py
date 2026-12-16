import os, sys, json, shutil, tempfile
sys.path.insert(0, "/home/xzc/projects/personal/ai-coding-toolkit/scripts/tests")
from wf_acceptance import harness as H, scenarios as S

def hook_record_add_log(project, task_id):
    hook = project.path(".git", "hooks", "pre-commit")
    body = ("if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then exit 0; fi\n"
            "dir=$(ls -d .wf/tasks/archive/*/*" + task_id + "* | head -1)\n"
            "round=$(ls -d \"$dir\"/check-logs/* | sort | tail -1)\n"
            "printf 'notes\\n' > \"$round/notes.md\"\n"
            "git add -f \"$round/notes.md\"\n")
    open(hook,"w").write("#!/bin/sh\n"+body); os.chmod(hook,0o755)

env = H.Environment()
project = S._bootstrap_ready_project(env, "n01")
task_id, prd, decision = S._l01_task(project, "N01", S.CALC_OK + "\n# n01\n")
print("task", task_id, "decision", decision)
hook_record_add_log(project, task_id)
r = project.wf("archive", "--task", task_id, "--from-draft", decision, "--quote", "确认收工", "--source", "human:tester", "--include-check-logs", expect=None)
print("N01 first", r.code, json.dumps(r.facts, ensure_ascii=False)[:1500])
os.remove(hook_record_add_log) if False else None
os.remove(project.path(".git","hooks","pre-commit"))
record = S._archived_record_rel(project, task_id)
task = json.load(open(project.path(record, "task.json")))
print("fixed keys", list((task.get("archive_record_files") or {}).keys()))
r2 = project.wf("archive", "--task", task_id, "--include-check-logs", expect=None)
print("N01 retry", r2.code, json.dumps(r2.facts, ensure_ascii=False)[:1200])
print("HEAD record files", [p for p in project.git("ls-tree","-r","--name-only","HEAD").stdout.splitlines() if "notes.md" in p or "check-logs" in p])

# N02
project2 = S._bootstrap_ready_project(env, "n02")
task_id2, prd2, decision2 = S._l01_task(project2, "N02", S.CALC_OK + "\n# n02\n")
hook = project2.path(".git","hooks","pre-commit")
open(hook,"w").write("#!/bin/sh\nif git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then echo block >&2; exit 1; fi\nexit 0\n"); os.chmod(hook,0o755)
r = project2.wf("archive", "--task", task_id2, "--from-draft", decision2, "--quote", "确认收工", "--source", "human:tester", "--include-check-logs", expect=None)
print("N02 first", r.code, json.dumps(r.facts, ensure_ascii=False)[:1200])
os.remove(hook)
print("status", project2.wf("status").code)
r2 = project2.wf("archive", "--task", task_id2, expect=None)
print("N02 retry", r2.code, json.dumps(r2.facts, ensure_ascii=False)[:1500])
