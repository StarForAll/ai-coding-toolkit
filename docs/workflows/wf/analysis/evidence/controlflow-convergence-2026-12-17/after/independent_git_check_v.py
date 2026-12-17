#!/usr/bin/env python3
"""独立 Git 核查（当前候选）：V01/V02/V03/V07/V08/V09 的每笔提交 tree、Index、工作树与干净克隆。"""

import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *([".."] * 7)))
sys.path.insert(0, REPO)
from scripts.tests.wf_acceptance import harness as H, scenarios as S  # noqa: E402
from scripts.tests.wf_acceptance.harness import Environment  # noqa: E402


def git(project, *args, check=True):
    return project.git(*args, check_ok=check)


def changed(project, sha):
    out = git(project, "show", "--no-renames", "--name-only", "-z", "--format=", sha).stdout
    return sorted(item for item in out.split("\0") if item.strip())


def interval(project, base):
    return git(project, "rev-list", "--reverse", f"{base}..HEAD").stdout.splitlines()


def check(label, condition, detail=""):
    if not condition:
        raise AssertionError(f"{label}: {detail}")
    print(f"OK  {label}")


def clean_index_worktree(project, *paths):
    check("Index clean", git(project, "diff", "--cached", "--name-only").stdout.strip() == "")
    args = ["status", "--porcelain"]
    if paths:
        args += ["--", *paths]
    check("Worktree clean", git(project, *args).stdout.strip() == "")


def clone_matches(project, name):
    clone = S._clean_clone(project, name)
    H._deploy(clone)
    check("Clone HEAD matches", git(clone, "rev-parse", "HEAD").stdout.strip()
          == git(project, "rev-parse", "HEAD").stdout.strip())
    return clone


def main():
    env = Environment(deploy="dev")
    try:
        # V01：业务失败 -> 动态失效拒绝 -> 恢复输入 -> 恰好业务/记录两次提交。
        p = S._bootstrap_ready_project(env, "ig-v01")
        tid = S._start_buggy_task(p, {"from": "project", "path": "tests/test_calc.py"},
                                  "ig V01")
        p.wf("task-check", "--task", tid, "--self-review", "ok")
        decision = S._v_finish_decision(p, tid)
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        hook = p.path(".git", "hooks", "pre-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o755)
        try:
            p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                 "--source", "human:tester", expect=None)
        finally:
            os.remove(hook)
        check("V01 first failure no commit", interval(p, base) == [])
        S._write_input(p, S.TEST_INPUT_FAILS)
        p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
             "--source", "human:tester", expect=None)
        check("V01 stale retry no commit", interval(p, base) == [])
        S._write_input(p, S.CALC_TEST)
        done = p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                    "--source", "human:tester", expect="WF_OK")
        commits = interval(p, base)
        check("V01 exactly two commits", len(commits) == 2, commits)
        business, record = commits
        check("V01 business changed only src/calc.py", changed(p, business) == ["src/calc.py"],
              changed(p, business))
        record_rel = S._archived_record_rel(p, tid)
        check("V01 record tree only record dir",
              all(path.startswith(record_rel + "/") for path in changed(p, record)),
              changed(p, record))
        check("V01 business tree bytes", git(p, "show", f"{business}:src/calc.py").stdout == S.CALC_OK)
        check("V01 persisted", (done.facts.get("archive_persisted") or {}).get("persisted") is True)
        clean_index_worktree(p, "src/calc.py", record_rel)
        clone = clone_matches(p, "ig-v01-clone")
        check("V01 clone calc bytes", git(clone, "show", "HEAD:src/calc.py").stdout == S.CALC_OK)

        # V02：stop 失败 -> pause/resume -> 原决定仍拒绝 -> 恢复原字节 -> 恰好一笔提交。
        p = S._bootstrap_ready_project(env, "ig-v02")
        tid, _prd, _dec = S._n03_task(p, "ig V02", "ig-v02")
        original = open(p.path("src", "calc.py"), "rb").read()
        rel = S._r01_stop_decision(p, tid)
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        hook = S._n03_hook(p, "rewrite")
        try:
            p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        finally:
            os.remove(hook)
        check("V02 first failure no commit", interval(p, base) == [])
        p.wf("task-pause", "--task", tid, "--reason", "ig")
        p.wf("task-resume", "--task", tid)
        p.wf("stop", "--task", tid, "--decision", rel, expect=None)
        check("V02 pause/resume retry no commit", interval(p, base) == [])
        with open(p.path("src", "calc.py"), "wb") as handle:
            handle.write(original)
        p.wf("stop", "--task", tid, "--decision", rel, expect="WF_OK")
        commits = interval(p, base)
        check("V02 exactly one commit", len(commits) == 1, commits)
        check("V02 changed only src/calc.py", changed(p, commits[0]) == ["src/calc.py"])
        check("V02 tree bytes original", git(p, "show", f"{commits[0]}:src/calc.py").stdout.encode()
              == original)
        clean_index_worktree(p, "src/calc.py")
        clone = clone_matches(p, "ig-v02-clone")
        check("V02 clone bytes original", git(clone, "show", "HEAD:src/calc.py").stdout.encode()
              == original)

        # V03：违规提交保留历史；人工恢复授权内容后继续；干净克隆不报未处置违规。
        p = S._bootstrap_ready_project(env, "ig-v03")
        tid, _prd, decision = S._n03_task(p, "ig V03", "ig-v03")
        authorized = open(p.path("src", "calc.py"), "rb").read()
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        pre = S._n03_hook(p, "rewrite")
        ref = S._r02_ref_hook(p)
        try:
            failed = p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                          "--source", "human:tester", expect=None)
        finally:
            os.remove(pre)
            os.remove(ref)
        bad = (failed.fact("commit_failure") or failed.facts).get("commit") or failed.fact("commit")
        check("V03 bad commit recorded", bool(bad), failed.text()[:500])
        p.git("reset", "--hard", "HEAD")
        p.git("revert", "--no-edit", bad)
        with open(p.path("src", "calc.py"), "wb") as handle:
            handle.write(authorized)
        p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
             "--source", "human:tester", expect="WF_OK")
        commits = interval(p, base)
        check("V03 bad commit still in history", bad in commits, commits)
        check("V03 final tree authorized", git(p, "show", "HEAD:src/calc.py").stdout.encode()
              == authorized)
        check("V03 every commit tree readable",
              all(git(p, "cat-file", "-t", f"{sha}^{{tree}}").stdout.strip() == "tree"
                  for sha in commits))
        clean_index_worktree(p, "src/calc.py")
        clone = clone_matches(p, "ig-v03-clone")
        view = clone.wf("status", "--task", tid)
        check("V03 clone not unresolved violation",
              "已证明的不合规提交" not in (view.next or ""), view.next)

        # V07：业务提交已落地、终态未写；恢复记录后恰好两次提交。
        p = S._bootstrap_ready_project(env, "ig-v07")
        tid, prd, decision = S._n03_task(p, "ig V07", "ig-v07")
        original_prd = open(p.path(prd), "rb").read()
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        hook = p.path(".git", "hooks", "post-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "if git log -1 --format=%s | grep -q '^wf: complete'; then\n"
                         f"  printf '\\n<!-- ig v07 -->\\n' >> '{prd}'\n"
                         "fi\n")
        os.chmod(hook, 0o755)
        try:
            p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                 "--source", "human:tester", expect=None)
        finally:
            os.remove(hook)
        commits = interval(p, base)
        check("V07 business landed before record", len(commits) == 1, commits)
        with open(p.path(prd), "wb") as handle:
            handle.write(original_prd)
        p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
             "--source", "human:tester", expect="WF_OK")
        commits = interval(p, base)
        check("V07 exactly two commits", len(commits) == 2, commits)
        check("V07 business tree only src/calc.py", changed(p, commits[0]) == ["src/calc.py"])
        record_rel = S._archived_record_rel(p, tid)
        check("V07 record tree only record dir",
              all(path.startswith(record_rel + "/") for path in changed(p, commits[1])))
        clean_index_worktree(p, "src/calc.py", record_rel)
        clone = clone_matches(p, "ig-v07-clone")
        check("V07 clone has record", git(clone, "cat-file", "-e",
                                          f"HEAD:{record_rel}/task.json", check=False).returncode == 0)

        # V08：记录提交后工作树被改写不报完整成功；恢复后无新提交。
        p = S._bootstrap_ready_project(env, "ig-v08")
        tid, _prd, decision = S._n03_task(p, "ig V08", "ig-v08")
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        hook = p.path(".git", "hooks", "post-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "if git log -1 --format=%s | grep -q '^wf: archive'; then\n"
                         f"  dir=$(ls -d .wf/tasks/archive/*/*{tid}* | head -1)\n"
                         "  printf '\\n<!-- ig v08 -->\\n' >> \"$dir/prd.md\"\n"
                         "fi\n")
        os.chmod(hook, 0o755)
        try:
            failed = p.wf("archive", "--task", tid, "--from-draft", decision, "--quote", "确认收工",
                          "--source", "human:tester", expect=None)
        finally:
            os.remove(hook)
        check("V08 not full success", failed.code != "WF_OK", failed.text()[:500])
        commits = interval(p, base)
        check("V08 exactly two commits landed", len(commits) == 2, commits)
        record_rel = S._archived_record_rel(p, tid)
        check("V08 record worktree dirty before restore",
              git(p, "status", "--porcelain", "--", record_rel).stdout.strip() != "")
        head_prd = git(p, "show", f"HEAD:{record_rel}/prd.md").stdout
        with open(p.path(record_rel, "prd.md"), "w", encoding="utf-8") as handle:
            handle.write(head_prd)
        resumed = p.wf("archive", "--task", tid, expect="WF_OK")
        check("V08 persisted after restore",
              (resumed.facts.get("archive_persisted") or {}).get("persisted") is True)
        check("V08 no new commit on resume", interval(p, base) == commits)
        clean_index_worktree(p, "src/calc.py", record_rel)
        clone = clone_matches(p, "ig-v08-clone")
        check("V08 clone record prd", git(clone, "show", f"HEAD:{record_rel}/prd.md").stdout
              == head_prd)

        # V09：实例结案违规 -> 人工恢复授权外路径 -> 重新核实完成；每笔提交与克隆核对。
        p = S._bootstrap_ready_project(env, "ig-v09")
        with open(p.path("README.md"), "a", encoding="utf-8") as handle:
            handle.write("\nindependent instance v09\n")
        run_id = S._create_instance(p)
        _task, decision, _records = S._complete_single_step_run(p, run_id)
        base = git(p, "rev-parse", "HEAD").stdout.strip()
        pre = p.path(".git", "hooks", "pre-commit")
        with open(pre, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "if git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then\n"
                         "  record=$(git diff --cached --name-only | grep workflow-runs | head -1)\n"
                         "  if git show :\"$record\" 2>/dev/null | grep -q commit_failure; then exit 0; fi\n"
                         "  git add README.md\n"
                         "fi\nexit 0\n")
        os.chmod(pre, 0o755)
        ref = S._r02_ref_hook(p)
        try:
            failed = p.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
        finally:
            os.remove(pre)
            os.remove(ref)
        check("V09 first failure reports violation",
              failed.fact("commit_failure") is not None, failed.text()[:500])
        bad = (failed.fact("commit_failure") or {}).get("commit")
        parent = git(p, "rev-parse", f"{bad}^").stdout.strip()
        readme = git(p, "show", f"{parent}:README.md").stdout
        with open(p.path("README.md"), "w", encoding="utf-8") as handle:
            handle.write(readme)
        p.git("add", "README.md")
        p.git("commit", "-qm", "fix: restore README after closing violation")
        before_retry = git(p, "rev-parse", "HEAD").stdout.strip()
        finished = p.wf("run", "finish", "--run", run_id, expect=None)
        check("V09 finishes after human restoration",
              finished.code == "WF_OK" and finished.fact("persisted") is True,
              finished.text()[:600])
        after_retry = interval(p, before_retry)
        for sha in after_retry:
            paths = changed(p, sha)
            check("V09 resume only updates record group",
                  all(path.startswith(".wf/workflow-runs/")
                      or path.startswith(".wf/user-workflows/") for path in paths),
                  (sha, paths))
        commits = interval(p, base)
        check("V09 every commit tree readable",
              all(git(p, "cat-file", "-t", f"{sha}^{{tree}}").stdout.strip() == "tree"
                  for sha in commits))
        check("V09 bad commit remains in history", bad in commits, commits)
        clean_index_worktree(p, "README.md", ".wf/workflow-runs")
        clone = clone_matches(p, "ig-v09-clone")
        cview = clone.wf("status", "--run", run_id)
        run_facts = cview.facts.get("run") or {}
        check("V09 clone complete", run_facts.get("complete") is True, run_facts)
        check("V09 clone no unresolved violations", not run_facts.get("violations"), run_facts)
        print("INDEPENDENT-GIT-CHECK-V: OK")
    finally:
        env.cleanup()


if __name__ == "__main__":
    main()
