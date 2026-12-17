#!/usr/bin/env python3
"""V01–V04 作者侧真实复现（部署当前候选，公开 CLI + 真实 Git hook）。

不是验收套件；只记录修复前的实际行为，供候选前后对照。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *([".."] * 7)))
sys.path.insert(0, os.path.join(REPO, "scripts", "tests"))
from wf_acceptance import harness as H  # noqa: E402
from wf_acceptance import scenarios as S  # noqa: E402


def show(label, result):
    payload = {
        "code": result.code,
        "next": result.next,
        "facts": {k: result.facts.get(k) for k in (
            "stage", "reason", "commit", "rolled_back", "head_moved", "extra",
            "changed", "commit_failures", "failure_record_error", "failure_record_failure",
            "failure_record_commit", "head", "index_state", "violation",
            "proven_violation", "archive_persisted", "terminal",
            "failure_fact_persisted", "failure_fact_boundary") if k in result.facts},
    }
    print(f"--- {label}: {json.dumps(payload, ensure_ascii=False)[:3000]}")
    return payload


def v01(env):
    print("\n===== V01 archive retry bypasses dynamic validity =====")
    project = S._bootstrap_ready_project(env, "v01")
    task_id = S._start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                  "V01 归档重试绕过动态有效性")
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho 'v01 injected business failure' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        os.remove(hook)
    show("v01 first (business failure)", first)
    S._write_input(project, S.TEST_INPUT_FAILS)
    status = project.wf("status", "--task", task_id, expect=None)
    conditions = (status.facts.get("repair_scope") or {}).get("conditions") or {}
    print("--- v01 status C1 after input change:", json.dumps(conditions, ensure_ascii=False))
    retry = project.wf("archive", "--task", task_id, "--from-draft", decision,
                       "--quote", "确认收工", "--source", "human:tester", expect=None)
    show("v01 retry after input change (same decision)", retry)
    print("--- v01 HEAD calc:", repr(project.git("show", "HEAD:src/calc.py", check_ok=False).stdout))
    print("--- v01 status after retry:", project.wf("status", "--task", task_id, expect=None).code)
    return retry.code == "WF_OK"


def v02(env):
    print("\n===== V02 unfinished operation overwritten by pause/resume =====")
    project = S._bootstrap_ready_project(env, "v02")
    task_id, _prd, _decision = S._n03_task(project, "V02 未完成操作被覆盖", "v02")
    original = open(project.path("src", "calc.py"), "rb").read()
    rel = S._r01_stop_decision(project, task_id)
    hook = S._n03_hook(project, "rewrite")
    try:
        first = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    finally:
        os.remove(hook)
    show("v02 first stop (hook rewrite)", first)
    direct = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    show("v02 direct retry (must reject)", direct)
    pause = project.wf("task-pause", "--task", task_id, "--reason", "v02", expect=None)
    show("v02 task-pause", pause)
    resume = project.wf("task-resume", "--task", task_id, expect=None)
    show("v02 task-resume", resume)
    after = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    show("v02 retry after pause/resume (same decision)", after)
    head_calc = project.git("show", "HEAD:src/calc.py", check_ok=False).stdout
    print("--- v02 HEAD calc:", repr(head_calc))
    with open(project.path("src", "calc.py"), "wb") as handle:
        handle.write(original)
    restored = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    show("v02 restore original bytes + same decision", restored)
    return after.code == "WF_OK" and "return 999" in head_calc


def v03(env):
    print("\n===== V03 human resolution after proven violation =====")
    project = S._bootstrap_ready_project(env, "v03")
    task_id, _prd, decision = S._n03_task(project, "V03 违规后人工恢复", "v03")
    authorized = open(project.path("src", "calc.py"), "rb").read()
    pre = S._n03_hook(project, "rewrite")
    ref = S._r02_ref_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        os.remove(pre)
        os.remove(ref)
    show("v03 first (violation, rollback refused)", failed)
    bad = (failed.facts.get("commit_failure") or failed.facts).get("commit") or failed.fact("commit")
    print("--- v03 bad commit:", bad)
    if bad:
        # 人先清理失败现场（保留坏提交），再合法 revert 坏提交
        clean = project.git("reset", "--hard", "HEAD", check_ok=False)
        print("--- v03 git reset --hard HEAD rc:", clean.returncode)
        revert = project.git("revert", "--no-edit", bad, check_ok=False)
        print("--- v03 git revert rc:", revert.returncode, revert.stderr.strip()[:300])
        print("--- v03 HEAD calc after revert:",
              repr(project.git("show", "HEAD:src/calc.py", check_ok=False).stdout))
        revert_only = project.wf("archive", "--task", task_id, "--from-draft", decision,
                                 "--quote", "确认收工", "--source", "human:tester", expect=None)
        show("v03 retry after revert only (content not restored)", revert_only)
        with open(project.path("src", "calc.py"), "wb") as handle:
            handle.write(authorized)
        retry = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester", expect=None)
        show("v03 retry after restoring authorized content", retry)
        view = project.wf("status", "--task", task_id, expect=None)
        show("v03 status after resolution", view)
        return revert_only.code == "WF_OK" or retry.code != "WF_OK"
    return False


def v04_task(env):
    print("\n===== V04 task failure-fact commit fails again =====")
    project = S._bootstrap_ready_project(env, "v04-task")
    task_id, _prd, decision = S._l01_task(project, "V04 task failure fact", S.CALC_OK + "\n# v04-task\n")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nunapproved v04 task record README\n")
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then\n"
                     "  if git diff --cached --name-only | grep -q 'task.json' && "
                     "git show :\"$(git diff --cached --name-only | grep task.json | head -1)\" 2>/dev/null | grep -q commit_failure; then\n"
                     "    echo 'v04 injected failure-fact commit failure' >&2; exit 1\n"
                     "  fi\n"
                     "  git add README.md\n"
                     "fi\nexit 0\n")
    os.chmod(pre, 0o755)
    ref = S._r02_ref_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        os.remove(pre)
        os.remove(ref)
    show("v04 task first + second failure", failed)
    record_rel = S._archived_record_rel(project, task_id)
    head_task = project.git("show", f"HEAD:{record_rel}/task.json", check_ok=False)
    work_task = project.path(record_rel, "task.json")
    print("--- v04 task HEAD task.json has commit_failure:",
          "commit_failure" in (head_task.stdout or ""))
    print("--- v04 task worktree task.json has commit_failure:",
          os.path.isfile(work_task) and "commit_failure" in open(work_task, encoding="utf-8").read())
    print("--- v04 task HEAD:", project.git("rev-parse", "HEAD").stdout.strip())
    print("--- v04 task index staged:", project.git("diff", "--cached", "--name-only").stdout.strip().splitlines())
    clone = S._clean_clone(project, "v04-task-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id, expect=None)
    show("v04 task clean clone status", cview)
    print("--- v04 task clone run status:", json.dumps({
        k: (cview.facts.get("task") or {}).get(k) for k in ("status", "terminal", "commit_failure", "violation")},
        ensure_ascii=False))
    return failed.code != "WF_OK"


def v04_instance(env):
    print("\n===== V04 instance failure-fact commit fails again =====")
    project = S._bootstrap_ready_project(env, "v04-instance")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nfirst closing violation\n")
    run_id = S._create_instance(project)
    _task, decision, _records = S._complete_single_step_run(project, run_id)
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then\n"
                     "  if git show :\"$(git diff --cached --name-only | grep workflow-runs | head -1)\" 2>/dev/null | grep -q commit_failure; then\n"
                     "    echo 'v04 injected instance failure-fact commit failure' >&2; exit 1\n"
                     "  fi\n"
                     "  git add README.md\n"
                     "fi\nexit 0\n")
    os.chmod(pre, 0o755)
    ref = S._r02_ref_hook(project)
    try:
        failed = project.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    finally:
        os.remove(pre)
        os.remove(ref)
    show("v04 instance first + second failure", failed)
    print("--- v04 instance HEAD:", project.git("rev-parse", "HEAD").stdout.strip())
    clone = S._clean_clone(project, "v04-instance-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--run", run_id, expect=None)
    show("v04 instance clean clone status", cview)
    run_facts = cview.facts.get("run") or {}
    print("--- v04 instance clone run facts:", json.dumps({
        k: run_facts.get(k) for k in ("complete", "record_scope_evidence", "record_pending", "violations")},
        ensure_ascii=False)[:2000])
    return failed.code != "WF_OK"


def main():
    env = H.Environment(deploy="dev", keep=False)
    results = {}
    try:
        for name, fn in (("V01", v01), ("V02", v02), ("V03", v03), ("V04-task", v04_task),
                         ("V04-instance", v04_instance)):
            try:
                results[name] = bool(fn(env))
            except Exception as exc:  # noqa: BLE001
                print(f"--- {name} ERROR: {exc}\n{traceback.format_exc()}")
                results[name] = None
    finally:
        env.cleanup()
    print("\n===== summary (True = vulnerability observed) =====")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
