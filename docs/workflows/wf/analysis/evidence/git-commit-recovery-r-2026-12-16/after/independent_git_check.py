#!/usr/bin/env python3
"""独立复验：用原始 Git 命令核对 R01/R03/R04 的完整提交区间、每笔 tree、Index、工作树与克隆。"""

import os
import sys

REPO = "/home/xzc/projects/personal/ai-coding-toolkit"
sys.path.insert(0, REPO)

from scripts.tests.wf_acceptance import harness as H, scenarios as S  # noqa: E402
from scripts.tests.wf_acceptance.harness import Environment  # noqa: E402


def git(project, *args, check=True):
    return project.git(*args, check_ok=check)


def changed(project, sha):
    out = git(project, "show", "--no-renames", "--name-only", "-z", "--format=", sha).stdout
    return sorted(item for item in out.split("\0") if item.strip())


def tree_paths(project, sha):
    return sorted(git(project, "ls-tree", "-r", "--name-only", sha).stdout.splitlines())


def interval(project, base):
    return git(project, "rev-list", "--reverse", f"{base}..HEAD").stdout.splitlines()


def check(label, condition, detail=""):
    if not condition:
        raise AssertionError(f"{label}: {detail}")
    print(f"OK  {label}")


def main():
    env = Environment(deploy="dev")
    try:
        # R01：一次拒绝重放后恢复原字节，最终完整区间恰好一笔业务提交。
        p = S._bootstrap_ready_project(env, "ind-r01")
        tid, _prd, _dec = S._n03_task(p, "ind R01", "ind-r01")
        original = open(p.path("src", "calc.py"), "rb").read()
        rel = S._r01_stop_decision(p, tid)
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        hook = S._n03_hook(p, "rewrite")
        try:
            first = p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        finally:
            os.remove(hook)
        check("R01 first rejected", first.code != "WF_OK", first.text()[:500])
        check("R01 HEAD unmoved after refusal",
              git(p, "rev-parse", "HEAD").stdout.strip() == base)
        replay = p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        check("R01 replay rejected", replay.code != "WF_OK", replay.text()[:500])
        check("R01 no commit from replay", interval(p, base) == [])
        with open(p.path("src", "calc.py"), "wb") as handle:
            handle.write(original)
        done = p.wf("stop", "--task", tid, "--decision", rel, expect="WF_OK")
        check("R01 restore succeeds", done.code == "WF_OK")
        commits = interval(p, base)
        check("R01 interval exactly one commit", len(commits) == 1, commits)
        sha = commits[0]
        check("R01 changed paths exactly src/calc.py",
              changed(p, sha) == ["src/calc.py"], changed(p, sha))
        check("R01 tree has restored bytes",
              git(p, "show", f"{sha}:src/calc.py").stdout.encode() == original)
        check("R01 index clean", git(p, "diff", "--cached", "--name-only").stdout.strip() == "")
        check("R01 worktree clean for delivered path",
              git(p, "status", "--porcelain", "--", "src/calc.py").stdout.strip() == "")
        clone = S._clean_clone(p, "ind-r01-clone")
        H._deploy(clone)
        check("R01 clone HEAD matches", git(clone, "rev-parse", "HEAD").stdout.strip() == sha)
        check("R01 clone bytes match",
              git(clone, "show", f"HEAD:src/calc.py").stdout.encode() == original)

        # R03：两笔已证明违规提交的完整区间、tree、HEAD、Index 与克隆。
        p = S._bootstrap_ready_project(env, "ind-r03")
        with open(p.path("README.md"), "a", encoding="utf-8") as handle:
            handle.write("\nindependent first violation\n")
        run_id = S._create_instance(p)
        _task, decision, _records = S._complete_single_step_run(p, run_id)
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        pre = p.path(".git", "hooks", "pre-commit")
        with open(pre, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "if git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then\n"
                         "  git add README.md\n"
                         "  if grep -q 'commit_failure' .wf/workflow-runs/*.json 2>/dev/null; then\n"
                         "    printf 'independent second\\n' > SECOND.md; git add SECOND.md\n"
                         "  fi\n"
                         "fi\nexit 0\n")
        os.chmod(pre, 0o755)
        ref = S._r02_ref_hook(p)
        try:
            failed = p.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
        finally:
            os.remove(pre)
            os.remove(ref)
        commits = interval(p, base)
        check("R03 interval exactly two commits", len(commits) == 2, commits)
        first_sha, second_sha = commits
        check("R03 first changed paths include README",
              "README.md" in changed(p, first_sha), changed(p, first_sha))
        check("R03 second changed paths include SECOND",
              "SECOND.md" in changed(p, second_sha), changed(p, second_sha))
        check("R03 actual HEAD is second commit",
              git(p, "rev-parse", "HEAD").stdout.strip() == second_sha)
        check("R03 tree readable for both commits",
              all(git(p, "cat-file", "-t", f"{sha}^{{tree}}").stdout.strip() == "tree"
                  for sha in commits))
        check("R03 tree includes both unauthorized paths",
              "README.md" in tree_paths(p, first_sha)
              and "SECOND.md" in tree_paths(p, second_sha))
        check("R03 facts report actual HEAD", failed.fact("head") == second_sha,
              (failed.fact("head"), second_sha))
        staged = sorted(git(p, "diff", "--cached", "--name-only").stdout.splitlines())
        facts_staged = sorted((failed.fact("index_state") or {}).get("staged_paths") or [])
        check("R03 Index matches facts", staged == facts_staged, (staged, facts_staged))
        retry = p.wf("run", "finish", "--run", run_id, expect=None)
        check("R03 retry adds no commit", interval(p, base) == commits)
        clone = S._clean_clone(p, "ind-r03-clone")
        H._deploy(clone)
        view = clone.wf("status", "--run", run_id)
        run_facts = view.facts.get("run") or {}
        check("R03 clone not complete", run_facts.get("complete") is False)
        check("R03 clone keeps violation",
              (run_facts.get("record_scope_evidence") or {}).get("state") == "violation")

        # R04：日志授权跨阶段恢复；完整区间恰好业务+记录两笔，每笔 tree 无额外文件。
        p = S._bootstrap_ready_project(env, "ind-r04")
        tid, _prd, decision = S._l01_task(p, "ind R04", S.CALC_OK + "\n# ind-r04\n")
        directory, latest, files = S._n01_check_log_rel(p, tid)
        log_name = files[0]
        log_rel = f"{latest}/{log_name}"
        original_log = open(p.path(log_rel), "rb").read()
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        collision = S._collision_hook(p, tid)
        try:
            p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                 "--source", "human:tester", "--include-check-logs", expect=None)
        finally:
            os.remove(collision)
        for path in S._collision_dirs(p, tid):
            os.rmdir(path)
        fail_hook = S._record_commit_hook(p)
        try:
            p.wf("archive", "--task", tid, expect=None)
            p.wf("archive", "--task", tid, expect=None)
        finally:
            os.remove(fail_hook)
        resumed = p.wf("archive", "--task", tid, expect="WF_OK")
        check("R04 resume complete",
              (resumed.facts.get("archive_persisted") or {}).get("persisted") is True)
        commits = interval(p, base)
        check("R04 interval exactly two commits", len(commits) == 2, commits)
        business, record = commits
        check("R04 business tree exactly src/calc.py",
              changed(p, business) == ["src/calc.py"], changed(p, business))
        record_rel = S._archived_record_rel(p, tid)
        archived_log = f"{record_rel}/check-logs/{os.path.basename(latest)}/{log_name}"
        record_changes = changed(p, record)
        check("R04 record tree has authorized log",
              archived_log in record_changes, record_changes)
        check("R04 record tree has no helper/extra",
              all(path.startswith(record_rel + "/") or path == record_rel
                  for path in record_changes), record_changes)
        check("R04 log bytes in tree are original",
              git(p, "show", f"{record}:{archived_log}").stdout.encode() == original_log)
        check("R04 index clean", git(p, "diff", "--cached", "--name-only").stdout.strip() == "")
        check("R04 worktree clean",
              git(p, "status", "--porcelain", "--", record_rel, "src/calc.py").stdout.strip() == "")
        clone = S._clean_clone(p, "ind-r04-clone")
        H._deploy(clone)
        check("R04 clone log bytes original",
              git(clone, "show", f"HEAD:{archived_log}").stdout.encode() == original_log)
        check("R04 clone HEAD matches",
              git(clone, "rev-parse", "HEAD").stdout.strip() == git(p, "rev-parse", "HEAD").stdout.strip())
        print("INDEPENDENT-GIT-CHECK: OK")
    finally:
        env.cleanup()


if __name__ == "__main__":
    main()
