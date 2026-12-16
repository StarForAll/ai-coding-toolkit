import json, os, sys
sys.path.insert(0, "scripts/tests")
from wf_acceptance import harness as H, scenarios as S

def probe(deploy):
    env = H.Environment(deploy=deploy)
    # N05: committer identity verification
    p = S._bootstrap_ready_project(env, "n05")
    p.run_tool(["git", "config", "user.name", "Custom Human"])
    p.run_tool(["git", "config", "user.email", "custom@example.com"])
    run_id = S._create_instance(p)
    _task, decision, _records = S._complete_single_step_run(p, run_id)
    pre = p.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nname=$(git config user.name)\n"
                     "if [ \"${GIT_COMMITTER_NAME:-$name}\" != \"$name\" ]; then exit 1; fi\n"
                     "exit 0\n")
    os.chmod(pre, 0o755)
    try:
        r = p.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    finally:
        os.remove(pre)
    print(deploy, "N05 finish:", r.code, "persisted=", r.fact("persisted"),
          "error=", (r.fact("commit_failure") or {}).get("stderr") or (r.fact("commit_failure") or {}).get("command"))
    if r.code == "WF_OK":
        ident = p.git("log", "-1", "--format=%an/%ae/%cn/%ce").stdout.strip()
        print(deploy, "N05 identity:", ident)

    # N04: unauthorized README + commit-msg append + fast-forward-only policy
    p2 = S._bootstrap_ready_project(env, "n04")
    run2 = S._create_instance(p2)
    _task2, decision2, _records2 = S._complete_single_step_run(p2, run2)
    with open(p2.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nunrelated\n")
    base = p2.git("rev-parse", "HEAD").stdout.strip()
    pre = p2.path(".git", "hooks", "pre-commit")
    open(pre, "w").write("#!/bin/sh\nif git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then git add README.md; fi\nexit 0\n"); os.chmod(pre, 0o755)
    msg = p2.path(".git", "hooks", "commit-msg")
    open(msg, "w").write("#!/bin/sh\nprintf '\\nReviewed-by: marker\\n' >> \"$1\"\n"); os.chmod(msg, 0o755)
    ref = p2.path(".git", "hooks", "reference-transaction")
    open(ref, "w").write("#!/bin/sh\nwhile read old new ref; do\n  case \"$old\" in 0000000000000000000000000000000000000000) continue;; esac\n  case \"$new\" in 0000000000000000000000000000000000000000) continue;; esac\n  if ! git merge-base --is-ancestor \"$old\" \"$new\" 2>/dev/null; then exit 1; fi\ndone\nexit 0\n"); os.chmod(ref, 0o755)
    try:
        r2 = p2.wf("run", "finish", "--run", run2, "--decision", decision2, expect=None)
    finally:
        for h in (pre, msg, ref):
            os.remove(h)
    cf = r2.fact("commit_failure") or {}
    print(deploy, "N04 first:", r2.code, "head_moved=", cf.get("head_moved"), "rolled_back=", cf.get("rolled_back"), "extra=", cf.get("extra"))
    view = p2.wf("status", "--run", run2, expect=None)
    rf = view.facts.get("run") or {}
    print(deploy, "N04 status:", "complete=", rf.get("complete"), "evidence=", (rf.get("record_scope_evidence") or {}).get("state"))
    retry = p2.wf("run", "finish", "--run", run2, expect=None)
    print(deploy, "N04 retry:", retry.code, "persisted=", retry.fact("persisted"), "complete=", retry.fact("complete"),
          "evidence=", ((retry.facts.get("record_scope_evidence") or {}).get("state")))
    clone_dir = p2.path("..", "clone-" + deploy)
    done = p2.run_tool(["git", "clone", "-q", "file://" + p2.root, clone_dir])
    if done.returncode == 0:
        clone = H.Project(clone_dir, deploy=deploy); H._deploy(clone)
        vc = clone.wf("status", "--run", run2, expect=None)
        rfc = vc.facts.get("run") or {}
        print(deploy, "N04 clone status:", "complete=", rfc.get("complete"), "evidence=", (rfc.get("record_scope_evidence") or {}).get("state"))
        rc = clone.wf("run", "finish", "--run", run2, expect=None)
        print(deploy, "N04 clone retry:", rc.code, "persisted=", rc.fact("persisted"), "complete=", rc.fact("complete"))
    env.cleanup()

for deploy in ("wf-v0.0.81", "wf-v0.0.82"):
    probe(deploy)
