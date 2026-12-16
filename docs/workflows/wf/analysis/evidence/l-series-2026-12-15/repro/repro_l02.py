import json, os, sys, traceback
from pathlib import Path
REPO = Path("/home/xzc/projects/personal/ai-coding-toolkit")
sys.path.insert(0, str(REPO / "scripts" / "tests"))
from wf_acceptance import harness as H, scenarios as S

env = H.Environment(deploy="dev")
try:
    project = S._bootstrap_ready_project(env, "l02")
    run_id = S._create_instance(project)
    task_id, decision, records = S._complete_single_step_run(project, run_id)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    print("finish code:", finished.code, "persisted:", finished.fact("persisted"))
    print("HEAD:", project.git("rev-parse", "HEAD").stdout.strip())
    print("records:", records)
    print("log:", project.git("log", "--oneline", "-5").stdout)

    # subsequent commits after closing
    for i in range(3):
        with open(project.path("notes.txt"), "a", encoding="utf-8") as fh:
            fh.write(f"post {i}\n")
        project.git("add", "notes.txt")
        project.git("commit", "-qm", f"post {i}")

    for depth in ("1", "2", "3"):
        clone = project.path("..", f"l02-d{depth}")
        done = project.run_tool(["git", "clone", "-q", "--depth", depth, "file://" + project.root, clone])
        print(f"clone depth={depth} rc={done.returncode} {done.stderr[:200]}")
        if done.returncode != 0:
            continue
        c = H.Project(clone, deploy="dev")
        H._deploy(c)
        print(f"  shallow={c.git('rev-parse', '--is-shallow-repository').stdout.strip()} count={c.git('rev-list','--count','HEAD').stdout.strip()}")
        print(f"  log -1 -- record: {c.git('log','-1','--format=%H','--','.wf/workflow-runs/'+run_id+'.json').stdout.strip()}")
        st = c.wf("status", "--run", run_id, expect=None)
        print("  status run code:", st.code, "complete:", (st.facts.get("run") or {}).get("complete"), "next:", st.next)
        errs = [w for w in st.warnings]
        # run finish re-entry behavior
        fin = c.wf("run", "finish", "--run", run_id, expect=None)
        print("  finish reentry code:", fin.code, "persisted:", fin.fact("persisted"), "scope_problem:", fin.fact("scope_problem"))
        print("  finish facts:", json.dumps(fin.facts, ensure_ascii=False)[:800])
        wf_state = c.wf("status", "--run", run_id, expect=None)
        print("  after reentry complete:", (wf_state.facts.get("run") or {}).get("complete"))
        dirty = c.git("status","--porcelain").stdout.strip()
        print("  clone dirty:", dirty[:400])
finally:
    print("root:", env.root)
    env.keep = True
    env.cleanup()
