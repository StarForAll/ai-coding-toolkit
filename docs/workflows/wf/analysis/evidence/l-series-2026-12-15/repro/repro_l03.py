import json, os, sys
from pathlib import Path
REPO = Path("/home/xzc/projects/personal/ai-coding-toolkit")
sys.path.insert(0, str(REPO / "scripts" / "tests"))
from wf_acceptance import harness as H, scenarios as S

env = H.Environment(deploy="dev")
try:
    project = S._bootstrap_ready_project(env, "l03")
    run_id = S._create_instance(project)
    task_id, decision, records = S._complete_single_step_run(project, run_id)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    print("finish persisted:", finished.fact("persisted"))
    src = project.path(".wf", "user-workflows", "demo-flow.md")
    text = open(src, encoding="utf-8").read()
    open(src, "w", encoding="utf-8").write(text + "\n<!-- user draft after close -->\n")
    # 预先算 blob id（不落对象）
    out = project.run_tool(["git", "hash-object", "--path=.wf/user-workflows/demo-flow.md",
                            "--", ".wf/user-workflows/demo-flow.md"])
    blob = out.stdout.strip()
    print("draft blob:", blob)
    def exists():
        r = project.run_tool(["git", "cat-file", "-e", blob])
        return r.returncode == 0
    print("object exists before:", exists())
    objects_dir = project.path(".git", "objects")
    def loose_count():
        n = 0
        for base, _d, files in os.walk(objects_dir):
            n += len(files)
        return n
    print("loose before:", loose_count())
    cmds = [
        ["status"],
        ["status", "--run", run_id],
        ["gate", "--run", run_id],
        ["run", "locate", "--run", run_id],
        ["run", "finish", "--run", run_id, "--draft"],
    ]
    for argv in cmds:
        res = project.wf(*argv, expect=None)
        print(argv, "->", res.code, "tier", res.tier)
    print("object exists after:", exists())
    print("loose after:", loose_count())
    print("status porcelain:", project.git("status", "--porcelain").stdout)
finally:
    print("root:", env.root)
    env.keep = True
    env.cleanup()
