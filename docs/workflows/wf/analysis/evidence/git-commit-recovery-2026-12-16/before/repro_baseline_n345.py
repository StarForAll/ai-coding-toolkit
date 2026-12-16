import os, sys, json, shutil, tempfile
sys.path.insert(0, "/home/xzc/projects/personal/ai-coding-toolkit/scripts/tests")
from wf_acceptance import harness as H, scenarios as S

env = H.Environment()
# N03 archive business baseline (control) / stop / abandon
def make_task(project, title, extra):
    tid, prd, decision = S._l01_task(project, title, S.CALC_OK + "\n# " + extra + "\n")
    return tid, decision

def hook_mod_calc(project, mode):
    hook = project.path(".git", "hooks", "pre-commit")
    if mode == "append":
        body = "printf '# hook appended\\n' >> src/calc.py\ngit add -- src/calc.py\n"
    else:
        body = "printf 'def add(a, b):\\n    return 999\\n' > src/calc.py\ngit add -- src/calc.py\n"
    open(hook,"w").write("#!/bin/sh\n"+body); os.chmod(hook,0o755)

for entry in ("stop", "abandon"):
    p = S._bootstrap_ready_project(env, "n03-"+entry)
    tid, decision = make_task(p, "N03 "+entry, entry)
    if entry == "stop":
        rel = f".wf/.runtime/drafts/{tid}/stop.json"
        p.wf("stop", "--task", tid, "--draft", "--out", rel)
        H_grant = [{"source":"human:tester","at":"2026-12-16T00:00:00Z","subject":["src/calc.py"],"choice":"commit","reason":"只授权 src/calc.py","object_digest":""}]
        json.dump(H_grant, open(p.path(rel),"w"), ensure_ascii=False)
        hook_mod_calc(p, "rewrite")
        base = p.git("rev-parse","HEAD").stdout.strip()
        r = p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        print("N03 stop", r.code, json.dumps(r.facts, ensure_ascii=False)[:1000])
        print("  HEAD calc:", p.git("show","HEAD:src/calc.py").stdout)
        print("  commits:", p.git("rev-list","--count",f"{base}..HEAD").stdout.strip())
        os.remove(p.path(".git","hooks","pre-commit"))
        r2 = p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        print("  retry stop", r2.code, str(r2.facts)[:400])
    else:
        rel = f".wf/.runtime/drafts/{tid}/abandon.json"
        draft = p.wf("task-abandon", "--task", tid, "--draft", "--out", rel)
        entries = json.load(open(p.path(rel)))
        entries[0]["source"]="human:tester"; entries[0]["reason"]="放弃"; entries[0]["object_digest"]=""
        entries.append({"source":"human:tester","at":"2026-12-16T00:00:00Z","subject":["src/calc.py"],"choice":"commit","reason":"只授权 src/calc.py","object_digest":""})
        json.dump(entries, open(p.path(rel),"w"), ensure_ascii=False)
        disp = f".wf/.runtime/drafts/{tid}/disposition.json"
        json.dump([{"object":"src/calc.py","action":"commit","reason":"按授权提交"}], open(p.path(disp),"w"), ensure_ascii=False)
        hook_mod_calc(p, "rewrite")
        base = p.git("rev-parse","HEAD").stdout.strip()
        r = p.wf("task-abandon", "--task", tid, "--decision", rel, "--disposition", disp, expect=None)
        print("N03 abandon", r.code, json.dumps(r.facts, ensure_ascii=False)[:1000])
        print("  HEAD calc:", p.git("show","HEAD:src/calc.py").stdout)
        print("  commits:", p.git("rev-list","--count",f"{base}..HEAD").stdout.strip())

# N04
p = S._bootstrap_ready_project(env, "n04")
run_id = S._create_instance(p)
task_id, decision, records = S._complete_single_step_run(p, run_id)
print("N04 records", records)
# unrelated README modification
with open(p.path("README.md"),"a") as f: f.write("\nunrelated readme change\n")
# pre-commit adds README, commit-msg appends paragraph, reference-transaction only fast-forward
pre = p.path(".git","hooks","pre-commit")
open(pre,"w").write("#!/bin/sh\nif git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then git add README.md; fi\nexit 0\n"); os.chmod(pre,0o755)
msg = p.path(".git","hooks","commit-msg")
open(msg,"w").write("#!/bin/sh\nprintf '\\nReviewed-by: test-marker\\n' >> \"$1\"\n"); os.chmod(msg,0o755)
ref = p.path(".git","hooks","reference-transaction")
open(ref,"w").write("#!/bin/sh\nwhile read old new ref; do\n  case \"$old\" in 0000000000000000000000000000000000000000) continue;; esac\n  case \"$new\" in 0000000000000000000000000000000000000000) continue;; esac\n  if ! git merge-base --is-ancestor \"$old\" \"$new\" 2>/dev/null; then exit 1; fi\ndone\nexit 0\n"); os.chmod(ref,0o755)
r = p.wf("run","finish","--run",run_id,"--decision",decision, expect=None)
print("N04 first", r.code, json.dumps(r.facts, ensure_ascii=False)[:1500])
print("  HEAD readme diff:", p.git("log","-1","--format=%B").stdout[:300])
for h in (pre,msg,ref): os.remove(h)
st = p.wf("status","--run",run_id, expect=None)
print("N04 status", st.code, json.dumps((st.facts.get("run") or {}), ensure_ascii=False)[:1000])
r2 = p.wf("run","finish","--run",run_id, expect=None)
print("N04 retry original", r2.code, json.dumps(r2.facts, ensure_ascii=False)[:1000])
clone_dir = p.path("..","n04-clone")
done = p.run_tool(["git","clone","-q","file://"+p.root, clone_dir])
clone = H.Project(clone_dir, deploy=env.deploy); H._deploy(clone)
stc = clone.wf("status","--run",run_id, expect=None)
print("N04 clone status", stc.code, json.dumps((stc.facts.get("run") or {}), ensure_ascii=False)[:1000])
rc = clone.wf("run","finish","--run",run_id, expect=None)
print("N04 clone retry", rc.code, json.dumps(rc.facts, ensure_ascii=False)[:1000])

# N05 committer identity hook
p5 = S._bootstrap_ready_project(env, "n05")
run5 = S._create_instance(p5)
tid5, dec5, rec5 = S._complete_single_step_run(p5, run5)
pre = p5.path(".git","hooks","pre-commit")
open(pre,"w").write("#!/bin/sh\nname=$(git config user.name)\nif [ \"${GIT_COMMITTER_NAME:-$name}\" != \"$name\" ]; then echo bad-committer >&2; exit 1; fi\nexit 0\n"); os.chmod(pre,0o755)
r5 = p5.wf("run","finish","--run",run5,"--decision",dec5, expect=None)
print("N05 first", r5.code, json.dumps(r5.facts, ensure_ascii=False)[:1000])
