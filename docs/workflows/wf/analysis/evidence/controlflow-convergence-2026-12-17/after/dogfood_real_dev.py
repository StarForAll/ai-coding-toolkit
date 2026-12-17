#!/usr/bin/env python3
"""候选冻结后的隔离项目真实开发走查（公开 CLI + 业务代码；作者侧记录）。

注意：本脚本由实现者会话运行，使用验收夹具准备业务文件与人判答复，不能替代
“独立 agent 仅凭安装后的 wf 用户面”的独立 dogfood；记录真实耗时、命令数与人工确认数。
"""
from __future__ import annotations

import json
import os
import sys
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), *([".."] * 7)))
sys.path.insert(0, os.path.join(REPO, "scripts", "tests"))
from wf_acceptance import harness as H  # noqa: E402
from wf_acceptance import scenarios as S  # noqa: E402

RESULTS = []
WF_CALLS = []


def run_case(name, env, fn):
    start = time.perf_counter()
    call_start = len(WF_CALLS)
    project = None
    try:
        detail = fn(env)
        ok = True
    except Exception as exc:  # noqa: BLE001
        detail = f"{type(exc).__name__}: {exc}"
        ok = False
    elapsed = round(time.perf_counter() - start, 2)
    calls = WF_CALLS[call_start:]
    projects = getattr(env, "_projects", [])
    project = projects[-1] if projects else None
    git_state = {}
    if project is not None:
        head = project.git("rev-parse", "HEAD", check_ok=False).stdout.strip()
        status = project.git("status", "--porcelain", check_ok=False).stdout.strip().splitlines()
        log = project.git("log", "--oneline", "-6", check_ok=False).stdout.strip().splitlines()
        git_state = {"head": head, "status": status, "log": log}
    entry = {
        "case": name,
        "ok": ok,
        "seconds": elapsed,
        "wf_cli_seconds": round(sum(item["seconds"] for item in calls), 2),
        "other_seconds": round(elapsed - sum(item["seconds"] for item in calls), 2),
        "cli_calls": len(calls),
        "non_ok_calls": [{"argv": item["argv"], "code": item["code"]}
                         for item in calls if item["code"] != "WF_OK"],
        "human_decision_calls": sum(1 for item in calls
                                    if "--from-draft" in item["argv"] or "--decision" in item["argv"]),
        "manual_internal_record_edits": 0,
        "framework_source_read_by_driver": False,
        "git": git_state,
        "detail": detail,
    }
    RESULTS.append(entry)
    print(f"[{'OK' if ok else 'FAIL'}] {name}: {elapsed}s calls={len(calls)} "
          f"wf={entry['wf_cli_seconds']}s {detail}")


def _bootstrap(env, name):
    project = S._bootstrap_ready_project(env, name)
    env._projects = getattr(env, "_projects", []) + [project]
    return project


def case_light_bug(env):
    project = _bootstrap(env, "dog-light")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(S.CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, S.BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(S.CALC_OK)
    project.wf("task-check", "--task", task_id, "--self-review", "单行修复，测试全绿")
    done = H.archive(project, task_id)
    H.expect_equal(done.facts.get("terminal"), "normal", "轻量归档终态")
    return f"calls={len(project.calls)}"


def case_cross_file_feature(env):
    project = _bootstrap(env, "dog-cross")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "跨文件新增工具函数")
    task_id = created.fact("task_id")
    block = H.plan_block(
        ["src/calc.py", "src/util.py"],
        [{"id": "a1", "statement": "新增 util.double 且 calc.add 仍正确",
          "verification_ids": ["v1"]}],
        [{"id": "v1", "invocation": {"kind": "argv",
                                     "argv": ["python3", "-m", "unittest", "discover",
                                              "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        "跨文件功能", "新增 src/util.py 的 double 并复用", "- src/calc.py\n- src/util.py",
        "新增小模块并改调用。", "不改测试断言。", block))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "util.py"), "w", encoding="utf-8") as handle:
        handle.write("def double(value):\n    return value * 2\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("from src.util import double\n\n\ndef add(a, b):\n"
                     "    return double(a + b) // 2\n")
    project.wf("task-check", "--task", task_id, "--self-review", "新增模块并接入，测试全绿")
    done = H.archive(project, task_id)
    H.expect_equal(done.facts.get("terminal"), "normal", "跨文件归档终态")
    return f"calls={len(project.calls)}"


def case_complex_review(env):
    project = _bootstrap(env, "dog-complex")
    task_id, _directory = S._complex_task(project)
    H.authorize_export(project, task_id)
    H.review_round(project, task_id, findings=S.SUGGESTION)
    done = H.archive(project, task_id)
    H.expect_equal(done.facts.get("terminal"), "normal", "复杂任务归档终态")
    return f"calls={len(project.calls)}"


def case_pause_resume(env):
    project = _bootstrap(env, "dog-pause")
    task_id, _prd, decision = S._n03_task(project, "暂停恢复", "dog-pause")
    project.wf("task-pause", "--task", task_id, "--reason", "先停一下")
    project.wf("task-resume", "--task", task_id)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "暂停恢复后归档持久化")
    return f"calls={len(project.calls)}"


def case_independent_staging(env):
    project = _bootstrap(env, "dog-staging")
    task_id, _prd, decision = S._n03_task(project, "独立暂存", "dog-staging")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nuser staged change\n")
    project.git("add", "README.md")
    staged_before = project.git("diff", "--cached", "--name-only").stdout.strip()
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "独立暂存场景归档完成")
    staged_after = project.git("diff", "--cached", "--name-only").stdout.strip()
    H.expect_equal(staged_after, staged_before, "用户独立暂存必须保留")
    return f"calls={len(project.calls)}"


def case_commit_failure_recovery(env):
    project = _bootstrap(env, "dog-fail")
    task_id, _prd, decision = S._l01_task(project, "提交失败恢复", S.CALC_OK + "\n# dog-fail\n")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(failed.fact("stage"), "archive.business", "提交失败阶段")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "提交失败后恢复完成")
    return f"calls={len(project.calls)}"


def case_instance_multistep(env):
    project = _bootstrap(env, "dog-instance")
    run_id = S._create_run(project, "two-step", S.TWO_STEP_DEFINITION)
    first = S._instance_step_to_archived(
        project, run_id, "补齐测试用例", "在 tests 增加 0+0 用例",
        ["tests/test_calc.py"], [], lambda: S._write_test(project, S.TEST_WITH_ZERO))
    archived_first = H.archive(project, first, draft_name="s1-finish.json")
    H.expect_equal(archived_first.facts.get("terminal"), "normal", "s1 归档")
    project.wf("run", "advance", "--run", run_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(S.CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    second = S._instance_step_to_archived(
        project, run_id, "修复 add", "把 add 改成求和", ["src/calc.py"],
        [{"from": "step", "step": "s1", "output": "cases"}],
        lambda: S._write_calc(project, S.CALC_OK))
    archived_second = H.archive(project, second, draft_name="s2-finish.json")
    H.expect_equal(archived_second.facts.get("terminal"), "normal", "s2 归档")
    project.wf("run", "advance", "--run", run_id)
    decision, _records = S._finish_decision(project, run_id)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "实例结案持久化")
    return f"calls={len(project.calls)}"


def main():
    original_wf = H.Project.wf

    def timed_wf(project, *args, **kwargs):
        started = time.perf_counter()
        result = original_wf(project, *args, **kwargs)
        WF_CALLS.append({
            "argv": [str(item) for item in args],
            "code": getattr(result, "code", None),
            "tier": getattr(result, "tier", None),
            "seconds": round(time.perf_counter() - started, 3),
        })
        return result

    H.Project.wf = timed_wf
    env = H.Environment(deploy="dev", keep=False)
    try:
        for name, fn in (("light_bug", case_light_bug),
                         ("cross_file_feature", case_cross_file_feature),
                         ("complex_review", case_complex_review),
                         ("pause_resume", case_pause_resume),
                         ("independent_staging", case_independent_staging),
                         ("commit_failure_recovery", case_commit_failure_recovery),
                         ("instance_multistep", case_instance_multistep)):
            run_case(name, env, fn)
    finally:
        env.cleanup()
    print(json.dumps(RESULTS, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
