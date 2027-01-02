#!/usr/bin/env python3
"""wf_acceptance.scenarios — 真实项目场景（只用公开 CLI，不碰内部记录）。

每个场景都是一条**完整操作链**：从真实入口到终态，并在每一步核对框架推荐的下一步
在当前事实下确实可执行（下一步就是下一个被调用的入口）。场景不共享项目、不跳过步骤。

场景清单与 objective §四 的编号对应（`S<n>`）。未实现的场景在 `REGISTRY` 里不出现，
由 `run.py --list` 如实报告缺口，而不是用近似步骤冒充。
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time

from . import harness as H

# --------------------------------------------------------------- 共用材料


GOVERNANCE = """
<!-- 治理面 = 改动后需要人重新确认风险的那组路径。 -->

<!-- wf-governance:v1 -->
````json
{
  "paths": [],
  "reason": "首版接入不额外收紧治理面",
  "decided_by": "human:tester",
  "decided_at": "2026-12-13T00:00:00Z"
}
````
"""

BASELINE = """# 项目基线

> 本文件是 wf 项目的活基线：范围、不做项、验收口径、架构、外部依赖与风险、治理面、本地验证命令。

## 目标与范围

小型 Python 计算库 `src/calc.py`（`add(a, b)`）；测试在 `tests/`。

## 明确不做

不引入第三方运行依赖；不改 CI；不重构目录。

## 验收口径

改动由 `tests/` 下的用例覆盖，本机 `python3 -m unittest discover -s tests -t .` 通过。

## 技术架构

仅标准库；`src/` 源码，`tests/` 为 `unittest` 用例。

## 外部依赖与风险/回退

无第三方依赖；回退方式为 git 恢复到上一提交。

## 本地验证命令

    python3 -m unittest discover -s tests -t .
"""

BASELINE_FILES = [
    ".wf/baseline.md",
    ".wf/project-config.json",
    ".wf/spec/index.md",
    ".wf/spec/pre-dev-checklist.md",
    ".wf/spec/quality-checklist.md",
]

CALC_BUGGY = "def add(a, b):\n    return a - b\n"
CALC_OK = "def add(a, b):\n    return a + b\n"
CALC_TEST = (
    "import unittest\n\n"
    "from src.calc import add\n\n\n"
    "class AddTest(unittest.TestCase):\n"
    "    def test_positive(self):\n"
    "        self.assertEqual(add(1, 2), 3)\n\n"
    "    def test_negative(self):\n"
    "        self.assertEqual(add(-1, -2), -3)\n\n\n"
    'if __name__ == "__main__":\n'
    "    unittest.main()\n"
)


def _bootstrap_files():
    return {
        "README.md": "# demo project\n",
        "src/calc.py": CALC_OK,
        "tests/__init__.py": "",
        "tests/test_calc.py": CALC_TEST,
    }


def _template(project, name):
    with open(project.path(".wf", "templates", name), "r", encoding="utf-8") as handle:
        return handle.read()


def _materialize_bootstrap(project):
    """把基线/配置/spec 骨架写进工作树（agent 的实施工作，不是内部记录）。"""
    os.makedirs(project.path(".wf", "spec"), exist_ok=True)
    with open(project.path(".wf", "baseline.md"), "w", encoding="utf-8") as handle:
        handle.write(BASELINE + GOVERNANCE)
    with open(project.path(".wf", "project-config.json"), "w", encoding="utf-8") as handle:
        handle.write(_template(project, "project-config.skeleton.json"))
    for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
        with open(project.path(".wf", "spec", name), "w", encoding="utf-8") as handle:
            handle.write(_template(project, os.path.join("spec", name)))


BOOTSTRAP_BLOCK = H.plan_block(
    BASELINE_FILES,
    [{"id": "a1", "statement": "基线、项目配置与 spec 骨架均已生成且可被解析",
      "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-c",
                              "import json; json.load(open('.wf/project-config.json'))"]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

BOOTSTRAP_PRD = H.prd(
    "初始化项目基线",
    "为新项目建立 wf 活基线、项目配置与 spec 骨架，使后续普通任务具备开工前置。",
    "\n".join(f"- `{path}`" for path in BASELINE_FILES),
    "按发行模板成组生成；治理面 paths 保持空数组并把原因记入块内。",
    "不改业务代码、不改 README、不引入依赖、不配置 python_executable。",
    BOOTSTRAP_BLOCK,
)


def _assert_next_mentions(result, token, label):
    H.check(token in (result.next or ""),
            f"{label}：下一步没指向 `{token}`，实际 next={result.next!r}")


def _run_bootstrap_chain(project, kind, prd_text):
    """initialize/bootstrap 的共同闭环：new → approve → start → baseline → check → archive。"""
    created = project.wf("task-new", "--kind", kind, "--title", "建立项目基线")
    task_id = created.fact("task_id")
    H.check(task_id, "task-new 未回显 facts.task_id")
    _assert_next_mentions(created, "task-approve", "task-new")

    H.write_prd(project, created, prd_text)
    approved = H.approve(project, task_id)
    _assert_next_mentions(approved, "task-start", "task-approve")
    started = project.wf("task-start", "--task", task_id)
    H.expect_equal(started.position.get("phase"), "execute", "task-start 后的 phase")

    _materialize_bootstrap(project)
    applied = H.baseline_apply(project, task_id, BASELINE_FILES)
    # 两个分支（有旧 Check / 首次实施）都必须点名可执行入口，不接受「重新 Check」这类别名。
    H.check("task-check" in (applied.next or ""),
            f"baseline-apply 之后未指向可执行的重检入口，实际 next={applied.next!r}")

    # `gate` 是可选的时点核对：缺口为空时它的下一步也必须是**入口名**（不能是"继续当前步骤"）。
    gate = project.wf("gate", "--due", "before_check", "--task", task_id)
    H.check("task-check" in (gate.next or ""),
            f"gate 缺口为空时的下一步应指向 task-check，实际 {gate.next!r}")

    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "骨架按模板生成并解析通过")
    H.expect_equal(checked.position.get("phase"), "finish", "task-check pass 后的 phase")
    H.expect_equal(checked.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "验收结论")

    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    H.check(archived.facts.get("archive_persisted", {}).get("persisted") is True,
            "归档记录未证明已持久化")
    _assert_next_mentions(archived, "task-new", "归档")

    after = project.wf("status")
    H.expect_equal(after.fact("active_tasks"), [], "归档后活动任务列表")
    return task_id


# --------------------------------------------------------------- 场景 1


def s01_new_project_init(env):
    """新项目初始化：空仓库 → initialize 任务闭环。"""
    project = H.create_project(env.root, "p1", files={"README.md": "# demo project\n"},
                               deploy=env.deploy)
    prd_text = BOOTSTRAP_PRD.replace("初始化项目基线", "初始化项目基线")
    _run_bootstrap_chain(project, "initialize", prd_text)
    log = project.git("log", "--oneline")
    H.check(len(log.stdout.strip().splitlines()) >= 3,
            "初始化闭环应产生业务提交与归档提交")
    return "initialize 闭环完成"


# --------------------------------------------------------------- 场景 2


def s02_existing_project_adoption(env):
    """存量项目接入：已有代码/测试 → bootstrap 任务闭环。"""
    files = _bootstrap_files()
    project = H.create_project(env.root, "p2", files=files, deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap",
                         BOOTSTRAP_PRD.replace("为新项目建立", "为存量项目建立"))
    with open(project.path(".wf", "spec", "index.md"), "r", encoding="utf-8") as handle:
        H.check("spec 索引" in handle.read(), "spec 骨架未落盘")
    return "bootstrap 闭环完成"


# --------------------------------------------------------------- 场景 3

BUGFIX_BLOCK = H.plan_block(
    ["src/calc.py"],
    [{"id": "a1", "statement": "add 返回两数之和且既有测试通过",
      "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

BUGFIX_PRD = H.prd(
    "修复 add 返回减法结果",
    "`src/calc.py` 的 `add` 当前实现为 `a - b`，导致 `tests/test_calc.py` 失败；改为正确求和。",
    "- `src/calc.py`",
    "把 `return a - b` 改为 `return a + b`，不改签名与调用方。",
    "不新增函数、不改测试断言、不改 README。",
    BUGFIX_BLOCK,
)


def _bootstrap_ready_project(env, name):
    """先完成一次 bootstrap，得到一个具备开工前置的真实项目。"""
    project = H.create_project(env.root, name, files=_bootstrap_files(), deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap", BOOTSTRAP_PRD)
    return project


def s03_light_bugfix(env):
    """轻量 Bug 修复：单行修复的完整闭环（方案规划 → 实施 → Check → 归档）。"""
    project = _bootstrap_ready_project(env, "p3")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")

    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add 返回减法结果")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    approved = H.approve(project, task_id, quote="批准修复方案")
    H.expect_equal(approved.fact("complexity"), "light", "轻量分级")
    _assert_next_mentions(approved, "task-start", "task-approve")
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "单行修正，测试全绿")
    H.expect_equal(checked.fact("acceptance_results")[0].get("conclusion"), "passed",
                   "验收结论")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "轻量 Bug 修复闭环完成"


# --------------------------------------------------------------- 场景 C（复现）


def _repair_fields(next_text):
    """`next` 文案里引用的 `repair_scope.<字段>` 名（文案与实际输出必须自洽）。"""
    fields = []
    token = "repair_scope."
    rest = next_text or ""
    while token in rest:
        head, _, tail = rest.partition(token)
        name = ""
        for char in tail:
            if char.isalnum() or char == "_":
                name += char
            else:
                break
        if name:
            fields.append(name)
        rest = tail[len(name):]
    return fields


def _view_conditions(view):
    """把一个 status 视图的修复态条件归一成可比较的形状。"""
    scope = view.get("repair_scope") or {}
    if isinstance(scope.get("conditions"), dict):
        conditions = scope["conditions"]
        return {"check_valid": conditions.get("C1_check_valid"),
                "no_open_blocking": conditions.get("C2_no_open_blocking"),
                "review_bound": conditions.get("C4_review_bound_pass")}
    conclusion = scope.get("conclusion") or {}
    return {"check_valid": conclusion.get("check_valid"),
            "no_open_blocking": not scope.get("open_blocking"),
            "review_bound": bool(conclusion.get("binding"))}


def c01_status_views_agree(env):
    """案例 C：`status` 与 `status --short` 对同一任务事实给一致结论与可执行下一步。

    复现路径：Check pass 后修改交付文件 → 旧 Check 失效（C1 false），处在 finish 阶段。
    期望：两个视图都能表达 C1 失效，且 next 指向 `task-check` 重检（不是归档）；
    next 文案引用的 `repair_scope.<字段>` 在该视图里真实存在。
    """
    project = _bootstrap_ready_project(env, "pC")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行再失效")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b  # 修复\n")
    project.wf("task-check", "--task", task_id, "--self-review", "绿")

    # Check 之后交付内容再变 → C1 失效
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n")

    full = project.wf("status", "--task", task_id)
    short = project.wf("status", "--task", task_id, "--short")
    full_facts, short_facts = full.facts, short.facts

    H.check("repair_scope" in full_facts, "完整视图缺 repair_scope")
    H.check("repair_scope" in short_facts, "短视图缺 repair_scope")

    full_conditions = _view_conditions(full_facts)
    short_conditions = _view_conditions(short_facts)
    H.expect_equal(full_conditions["check_valid"], short_conditions["check_valid"],
                   "两视图的 C1（Check 是否仍有效）")
    H.expect_equal(full_conditions["check_valid"], False,
                   "交付内容变化后旧 Check 应失效")

    for label, view, next_text in (("完整视图", full_facts, full.next),
                                   ("短视图", short_facts, short.next)):
        scope = view.get("repair_scope") or {}
        for name in _repair_fields(next_text):
            H.check(name in scope,
                    f"{label}的 next 引用了不存在的 repair_scope.{name}（实际键："
                    f"{sorted(scope)}）")

    # 同一任务事实必须给同一个业务结论：详细程度可以不同，下一步不能不同。
    H.expect_equal(full.next, short.next, "两视图的下一步")
    H.check("task-check" in (full.next or ""),
            f"C1 失效时应指向 task-check 重检，实际 next={full.next!r}")
    return "两视图 C1 一致、字段齐全、下一步同文"


FEATURE_BLOCK = H.plan_block(
    ["src/calc.py", "tests/test_calc.py"],
    [{"id": "a1", "statement": "新增 `mul` 与 `div` 且行为正确",
      "verification_ids": ["v1", "v2"]},
     {"id": "a2", "statement": "既有 `add` 行为不变", "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
     {"id": "v2",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-c",
                              "from src.calc import mul, div; "
                              "assert mul(3, 4) == 12 and div(8, 2) == 4"]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

FEATURE_PRD = H.prd(
    "新增 mul/div",
    "在 `src/calc.py` 增加 `mul` 与 `div`，并补测试，保持 `add` 不变。",
    "- `src/calc.py`\n- `tests/test_calc.py`",
    "新增两个纯函数；`div` 对 0 抛 `ZeroDivisionError`（与 Python 原生一致）。",
    "不改基线、不改 README、不引入依赖。",
    FEATURE_BLOCK,
)

TEST_WITH_FEATURE = CALC_TEST.replace(
    "if __name__ == \"__main__\":",
    "class MulDivTest(unittest.TestCase):\n"
    "    def test_mul(self):\n"
    "        from src.calc import mul\n"
    "        self.assertEqual(mul(3, 4), 12)\n\n"
    "    def test_div_by_zero(self):\n"
    "        from src.calc import div\n"
    "        with self.assertRaises(ZeroDivisionError):\n"
    "            div(1, 0)\n\n\n"
    'if __name__ == "__main__":')

CALC_WITH_FEATURE = (
    "def add(a, b):\n    return a + b\n\n\n"
    "def mul(a, b):\n    return a * b\n\n\n"
    "def div(a, b):\n    return a / b\n"
)


def s04_ordinary_feature(env):
    """普通功能开发：多文件、多验证项、验收项共用验证。"""
    project = _bootstrap_ready_project(env, "p4")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "新增 mul/div")
    task_id = created.fact("task_id")
    H.write_prd(project, created, FEATURE_PRD)
    approved = H.approve(project, task_id, quote="批准新增两个纯函数")
    H.expect_equal(sorted(approved.fact("verifications") or []), ["v1", "v2"],
                   "批准登记的验证项")
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_FEATURE)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_FEATURE)
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "两个纯函数 + 用例，双验证全绿")
    results = {item.get("acceptance_id"): item.get("conclusion")
               for item in checked.fact("acceptance_results") or []}
    H.expect_equal(results, {"a1": "passed", "a2": "passed"}, "验收结论")
    H.expect_equal(sorted(item.get("verification_id") for item in checked.fact("commands") or []),
                   ["v1", "v2"], "实际执行的验证项")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "多文件多验证闭环完成"


def s12_parallel_independent_tasks(env):
    """多会话并行独立任务：对方在途改动不阻断我，也不被我提交。"""
    project = _bootstrap_ready_project(env, "p12")

    first = project.wf("task-new", "--kind", "ordinary", "--title", "改 add 的返回")
    task_a = first.fact("task_id")
    H.write_prd(project, first, BUGFIX_PRD)
    H.approve(project, task_a)
    project.wf("task-start", "--task", task_a)

    second = project.wf("task-new", "--kind", "ordinary", "--title", "补一条用例")
    task_b = second.fact("task_id")
    H.write_prd(project, second, H.prd(
        "补一条用例",
        "给 `add` 补零值用例。",
        "- `tests/test_calc.py`",
        "在既有测试类里加一条。",
        "不改业务代码。",
        H.plan_block(["tests/test_calc.py"],
                     [{"id": "a1", "statement": "零值用例存在且通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_b)
    project.wf("task-start", "--task", task_b)

    # 两个会话各自在自己那面写，互相都未提交。
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_ADD_EXTRA)

    both = project.wf("status")
    active = sorted(item.get("id") for item in both.fact("active_tasks") or [])
    H.check(active == sorted([task_a, task_b]), f"两个在途对象都应可见：{active}")

    checked_a = project.wf("task-check", "--task", task_a,
                           "--self-review", "只改 add 的注释")
    H.expect_equal(checked_a.position.get("phase"), "finish",
                   "对方在途改动不应阻断我的 Check")
    archived_a = H.archive(project, task_a)
    committed_a = ((archived_a.facts.get("commit") or {}).get("business_commit") or {})         .get("paths") or []
    H.check("tests/test_calc.py" not in committed_a,
            f"我的归档不应提交对方的交付面：{committed_a}")

    checked_b = project.wf("task-check", "--task", task_b,
                           "--self-review", "补零值用例")
    H.expect_equal(checked_b.position.get("phase"), "finish", "第二个任务仍可推进")
    archived_b = H.archive(project, task_b)
    committed_b = ((archived_b.facts.get("commit") or {}).get("business_commit") or {})         .get("paths") or []
    H.check("tests/test_calc.py" in committed_b, f"第二个任务应提交自己的路径：{committed_b}")
    final = project.wf("status")
    H.expect_equal(final.fact("active_tasks"), [], "两个任务都已归档")
    return "并行任务互不阻断、各自提交自己的交付面"


# --------------------------------------------------------------- 失败、外来改动、续做

WRONG_FIX = "def add(a, b):\n    return a + b + 1\n"
# 与初始提交内容**不同**的合法交付（只加一行注释）：用于"任务确实改了面内文件"的场景。
CALC_TOUCHED = "def add(a, b):\n    return a + b  # 求和\n"
# 面外改动必须是**仍然通过**的改动，否则测不到范围门禁（只会先撞验收失败）。
TEST_ADD_EXTRA = CALC_TEST.replace(
    "    def test_negative(self):\n        self.assertEqual(add(-1, -2), -3)",
    "    def test_negative(self):\n        self.assertEqual(add(-1, -2), -3)\n\n"
    "    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)")


def s06_check_failure_then_fix(env):
    """Check 失败后修复：失败必须被如实判红，修复后的下一步必须可执行。"""
    project = _bootstrap_ready_project(env, "p6")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")

    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add 的返回值")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(WRONG_FIX)
    failed = project.wf("task-check", "--task", task_id,
                        "--self-review", "先按猜的改一版", expect="WF_CHECK_FAILED")
    H.expect_equal(failed.tier, "blocked", "Check 失败的档位")
    H.check(any(item.get("status") == "failed"
                for item in failed.fact("failed_commands") or []),
            "失败事实里没有失败命令")
    H.expect_equal(failed.position.get("phase"), "execute", "失败不迁移阶段")
    # 失败档位按机制只用 `exit` 承载出口（`next` 是 pass 面的位置提示）：
    # 断言的是"出口指向修复后重跑"，不是"next 字段存在"。
    H.check("重跑" in (failed.payload.get("exit") or ""),
            f"失败后的出口应指向修复后重跑，实际 exit={failed.payload.get('exit')!r}")

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    passed = project.wf("task-check", "--task", task_id,
                        "--self-review", "改为真求和，测试全绿")
    H.expect_equal(passed.position.get("phase"), "finish", "修复后 Check 的 phase")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "失败→修复→归档 闭环完成"


def s11_unrelated_uncommitted_change(env):
    """无关未提交改动：不阻断本任务，也不被本任务误提交。"""
    project = _bootstrap_ready_project(env, "p11")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    stray = "scratch/notes.txt"
    os.makedirs(project.path("scratch"), exist_ok=True)
    with open(project.path(stray), "w", encoding="utf-8") as handle:
        handle.write("别人的草稿，不属于本任务\n")

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "单行修正，测试全绿")
    strayed = [item if isinstance(item, str) else item.get("path")
               for item in checked.fact("unattributed_new") or []]
    H.check(stray in strayed,
            f"面外未提交路径应作为事实报出，实际 unattributed_new={checked.fact('unattributed_new')}")

    draft = project.wf("archive", "--task", task_id, "--draft",
                       "--out", f".wf/.runtime/drafts/{task_id}/preview.json")
    subjects = []
    for entry in draft.fact("draft") or []:
        subject = entry.get("subject")
        subjects.extend(subject if isinstance(subject, list) else [subject])
    H.check(stray not in subjects,
            f"归档草稿把面外改动列进了提交授权：{subjects}")

    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    H.check(os.path.isfile(project.path(stray)), "面外文件在归档后不应被删除")
    tracked = project.git("ls-files", "--error-unmatch", stray, check_ok=False)
    H.check(tracked.returncode != 0, "面外文件不应被本任务提交")
    return "面外改动只作事实、未入提交"


def s09_cross_session_resume(env):
    """中断及跨会话恢复：不靠绑定，只靠 `status` 找对象并接着做。"""
    project = _bootstrap_ready_project(env, "p9")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    # 这里有意识地"什么都不做"就结束：模拟会话中断、下一个会话接手。

    listing = project.wf("status")
    active = [item.get("id") for item in listing.fact("active_tasks") or []]
    H.check(task_id in active, f"新会话的 status 没列出在途对象：{active}")
    H.check("task-new" in (listing.next or "") and "--task" in (listing.next or ""),
            f"没有对象时的下一步不可执行（须点名新建/显式指向入口）：{listing.next!r}")

    resumed = project.wf("status", "--task", task_id)
    H.expect_equal((resumed.facts.get("task") or {}).get("status"), "in_progress",
                   "恢复视图的对象状态")
    H.check("task-check" in (resumed.next or ""),
            f"恢复后的下一步应为 task-check，实际 {resumed.next!r}")
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "单行修正，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "恢复后 Check 的 phase")
    return "跨会话按 status 恢复并推进"


# --------------------------------------------------------------- 复杂任务与审查

COMPLEX_BLOCK = H.plan_block(
    ["src/calc.py", "tests/test_calc.py"],
    [{"id": "a1", "statement": "sub 返回两数之差且测试通过",
      "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

COMPLEX_PRD = H.prd(
    "增加 sub 函数",
    "在 `src/calc.py` 增加 `sub(a, b)` 并补测试，形成可复用的减法入口。",
    "- `src/calc.py`\n- `tests/test_calc.py`",
    "新增纯函数 `sub`，并在测试文件补一个用例类；不改 `add` 的行为。",
    "不改 README、不改基线、不引入依赖。",
    COMPLEX_BLOCK,
)

DESIGN = """# 设计：增加 sub 函数

## 结构

`src/calc.py` 新增模块级函数 `sub(a, b) -> number`；`tests/test_calc.py` 新增 `SubTest`。

## 接口

`sub(a, b) -> number` 返回 `a - b`；无副作用、不抛异常。

## 数据与状态

纯函数，无状态。

## 边界与错误

整数/浮点按 Python 原生减法；不做类型校验（与 `add` 一致）。

## 备选方案

新建 `tests/test_sub.py`：多一个测试文件收益不明显，未采用。
"""

IMPLEMENT = """# 执行计划：增加 sub 函数

## 顺序步骤

- [ ] 在 `src/calc.py` 增加 `sub`
- [ ] 在 `tests/test_calc.py` 增加 `SubTest`
- [ ] 运行 `python3 -m unittest discover -s tests -t .`

## 验证命令

    python3 -m unittest discover -s tests -t .
"""

CALC_WITH_SUB = ("def add(a, b):\n    return a + b\n\n\n"
                 "def sub(a, b):\n    return a - b\n")

TEST_WITH_SUB = (
    "import unittest\n\n"
    "from src.calc import add, sub\n\n\n"
    "class AddTest(unittest.TestCase):\n"
    "    def test_positive(self):\n"
    "        self.assertEqual(add(1, 2), 3)\n\n\n"
    "class SubTest(unittest.TestCase):\n"
    "    def test_positive(self):\n"
    "        self.assertEqual(sub(3, 2), 1)\n\n\n"
    'if __name__ == "__main__":\n'
    "    unittest.main()\n"
)

TEST_WITH_SUB_NEGATIVE = TEST_WITH_SUB.replace(
    "        self.assertEqual(sub(3, 2), 1)",
    "        self.assertEqual(sub(3, 2), 1)\n\n"
    "    def test_negative(self):\n"
    "        self.assertEqual(sub(-1, -2), 1)")


def _complex_task(project, title="增加 sub 函数"):
    """复杂任务到 Check pass：Plan（complex）→ 实施 → 双轴 notes → Check。"""
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    directory = H.task_dir(project, created)
    H.write_prd(project, created, COMPLEX_PRD)
    for name, text in (("design.md", DESIGN), ("implement.md", IMPLEMENT)):
        with open(project.path(directory, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    approved = H.approve(project, task_id, quote="批准复杂分级与设计",
                         extra_args=("--complexity", "complex"))
    H.expect_equal(approved.fact("complexity"), "complex", "复杂分级")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_SUB)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_SUB)
    notes = H.review_notes(project, task_id, "新增纯函数，无对外契约变化",
                           "验收 a1 由 v1 全绿覆盖")
    checked = project.wf("task-check", "--task", task_id, "--review-notes", notes)
    H.expect_equal(checked.position.get("phase"), "finish", "Check pass 后的 phase")
    return task_id, directory


SUGGESTION = [{"id": "f1", "severity": "suggestion",
               "statement": "`sub` 缺少负数用例，建议补一条",
               "evidence": "tests/test_calc.py 只有正数用例"}]


def s05_complex_feature_and_review(env):
    """复杂功能开发及审查：Plan(complex) → Check → 审查轮 → pass → 归档。"""
    project = _bootstrap_ready_project(env, "p5")
    task_id, _directory = _complex_task(project)
    H.authorize_export(project, task_id)
    decided = H.review_round(project, task_id, findings=SUGGESTION)
    H.check("wf-finish" in (decided.next or "") and "archive" in (decided.next or ""),
            f"审查 pass 之后应指向收工（skill 与等价命令都要点名），实际 next={decided.next!r}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    # 归档把任务目录整体移到 archive/：记录里仍是归档前路径，status 不能因此报"证据丢失"
    # （2026-12-13 冷启动实测：报告文件随归档移动后被报成 cause=missing）。
    after = project.wf("status", "--task", task_id)
    scope_after = after.facts.get("repair_scope") or {}
    H.expect_equal(scope_after.get("evidence_unavailable"), [],
                   "归档后不应把已随目录移动的报告报成证据丢失")
    H.check((scope_after.get("conclusion") or {}).get("binding") is True,
            "归档对象仍应保留判定绑定事实")
    H.expect_equal([item.get("blocked") for item in (scope_after.get("launches") or [])], [[]],
                   "归档后本轮报告不应被报成无效/锚点失效")
    return "复杂任务审查闭环完成"


def a01_post_pass_adoption(env):
    """案例 A：合法 post-pass-adoption 之后的下一步必须指向收工，不是再发起审查。

    同时锁两件事：`gates.review_binding` 能看见采纳（判定时刻取自轮次台账），
    以及 `task-check` 的 next 直接消费该判据，不在前面自加一条锚点判据。
    """
    project = _bootstrap_ready_project(env, "pA")
    task_id, _directory = _complex_task(project, title="增加 sub 函数并采纳建议")
    H.authorize_export(project, task_id)
    H.review_round(project, task_id, findings=SUGGESTION)

    bound = project.wf("status", "--task", task_id)
    H.check((bound.facts.get("repair_scope", {}).get("conclusion") or {}).get("binding")
            is True, "审查 pass 之后应绑定当前 Check")

    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_SUB_NEGATIVE)
    notes = H.review_notes(project, task_id, "采纳建议只补测试用例，未改契约",
                           "a1 仍由 v1 全绿覆盖", name="notes-adopt.json")
    rel = f".wf/.runtime/drafts/{task_id}/adopt.json"
    with open(project.path(rel), "w", encoding="utf-8") as handle:
        json.dump({"round": 1, "finding_ids": ["f1"],
                   "basis": "按建议补 sub 的负数用例，重跑 Check 全绿"}, handle,
                  ensure_ascii=False)
    checked = project.wf("task-check", "--task", task_id, "--review-notes", notes,
                         "--post-pass-adoption", rel)
    H.check(checked.fact("post_pass_adoption_skipped") is None,
            f"采纳被跳过：{checked.fact('post_pass_adoption_skipped')!r}")
    H.check("wf-finish" in (checked.next or ""),
            f"采纳后 Check 应直接指向收工，实际 next={checked.next!r}")
    H.expect_equal((checked.fact("post_pass_adoption") or {}).get("finding_ids"), ["f1"],
                   "采纳记录应在 Check 回显里可见")

    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    H.check((scope.get("conclusion") or {}).get("binding") is True,
            "采纳后审查结论仍应绑定当前 Check")
    H.check("wf-finish" in (status.next or ""),
            f"采纳后应可直接收工，实际 next={status.next!r}")

    # 采纳的建议已经处置：归档草稿不能再把它们列为"主会话未核实的非阻塞建议"。
    draft = project.wf("archive", "--task", task_id, "--draft", "--out",
                       f".wf/.runtime/drafts/{task_id}/adopt-finish.json")
    H.expect_equal(draft.fact("deferred_suggestions"), [],
                   "采纳后归档草稿不应再列未核实建议")

    # M05：采纳后同内容复检完成，**丢弃会话上下文**（不带 --task）重新发现对象再归档。
    discovered = project.wf("status")
    ids = [item.get("id") for item in discovered.facts.get("active_tasks") or []]
    H.check(task_id in ids,
            f"采纳后复检完成的任务应能被无绑定 status 重新发现：{ids}")
    H.expect_equal(discovered.facts.get("pending_records"), [],
                   "已完成的审查/采纳不应产生待提交记录")
    archived = H.archive(project, task_id if task_id in ids else ids[0])
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "采纳后绑定成立、下一步指向收工，并可无绑定重新发现对象后归档"


def b01_late_unreadable_report(env):
    """案例 B：pass 之后才导入、且不可读的报告只能算**未处置**一档，不能同时算已覆盖。"""
    project = _bootstrap_ready_project(env, "pB")
    task_id, directory = _complex_task(project, title="增加 sub 函数并留一份迟到报告")
    H.authorize_export(project, task_id)

    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    _, report_a = H.review_context(project, task_id, agent="reviewer-a",
                                   round_no=round_no)
    H.write_review_report(report_a, task_id, round_no)
    _, report_b = H.review_context(project, task_id, agent="reviewer-b",
                                   round_no=round_no)
    H.write_review_report(report_b, task_id, round_no)
    project.wf("review-import", "--task", task_id, "--round", str(round_no),
               "--as", "reviewer-a")

    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["adopt"] = ["reviewer-a"]
    data["verdict"] = "pass"
    for key in list(data.get("axes") or {}):
        data["axes"][key] = {"conclusion": "pass", "basis": "主会话按材料复核",
                             "sources": ["main", "reviewer-a"]}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review", rel)

    # 判定之后才导入第二份报告，然后让它不可读（迟到 + 不可核）
    project.wf("review-import", "--task", task_id, "--round", str(round_no),
               "--as", "reviewer-b")
    # 导入把报告原子发布到任务目录（`review-flow` 的"发布"步）；"不可核"就是那份发布件
    # 不在了——暂存目录只是来料，删它不代表证据丢失。
    published = project.path(directory, "review", f"round-{round_no}",
                             "review-reviewer-b.md")
    os.remove(published)

    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    undecided = scope.get("undecided") or []
    unavailable = scope.get("evidence_unavailable") or []
    H.check(any(item.get("slot") == "reviewer-b" for item in undecided),
            f"迟到且不可读的报告应进 undecided，实际 undecided={undecided}；"
            f"unverifiable={scope.get('unverifiable')}")
    H.check(not any(item.get("slot") == "reviewer-b" for item in unavailable),
            "同一份报告不能既算已判定覆盖（evidence_unavailable）又算未处置（undecided）："
            f"实际 evidence_unavailable={unavailable}")
    return "迟到报告只进未处置一档"


def s10_scope_expansion_and_reauth(env):
    """执行期间扩大范围并重新批准：面外改动不被静默交付，扩面确认后才进交付与提交。

    产品口径（quick-reference「实施」行）：单点扩面走 `authorize record` 的 `choice=expand`，
    批量扩面/改验收口径才回 Plan。未确认的面外改动**不能证明归属**，只作事实（外来桶），
    既不静默进交付、也不会被本次提交带上——这正是要用同一份内容前后对比锁住的语义。
    """
    project = _bootstrap_ready_project(env, "p10")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改 add 并补用例")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    # 计划里没有 `tests/**`：这一笔是执行期想扩大到的面。
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_ADD_EXTRA)

    # M14：同一工作区里还有**与本任务无关**的未提交改动（面外、未跟踪）。
    stray = "scratch/other-session.txt"
    os.makedirs(project.path("scratch"), exist_ok=True)
    with open(project.path(stray), "w", encoding="utf-8") as handle:
        handle.write("另一个会话的草稿，不属于本任务\n")

    first = project.wf("task-check", "--task", task_id,
                       "--self-review", "顺手补了用例")
    delivered = list(first.fact("object_paths") or [])
    H.check("tests/test_calc.py" not in delivered,
            f"未确认的面外改动不应进交付面，实际 object_paths={delivered}")
    surfaced = [item if isinstance(item, str) else item.get("path")
                for item in first.fact("unattributed_new") or []]
    H.check("tests/test_calc.py" in surfaced,
            f"未确认的面外改动必须作为事实可见，实际 unattributed_new={surfaced}")

    rel = f".wf/.runtime/drafts/{task_id}/expand.json"
    path = project.path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"choice": "expand", "task": task_id,
                    "paths": ["tests/test_calc.py"],
                    "quote": "同意这次顺带改测试用例",
                    "by": "human:tester", "at": "2026-12-13T00:00:00Z",
                    "source": "user-declared",
                    "reason": "修复需要补一个用例覆盖"}], handle, ensure_ascii=False)
    project.wf("authorize", "record", "--task", task_id, "--file", rel)

    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "单点扩面确认后重查")
    H.expect_equal(checked.position.get("phase"), "finish", "扩面确认后的 phase")
    delivered2 = list(checked.fact("object_paths") or [])
    H.check("tests/test_calc.py" in delivered2,
            f"扩面确认后该路径应进交付面，实际 object_paths={delivered2}")

    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    committed = ((archived.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check("tests/test_calc.py" in committed,
            f"扩面确认的路径应随交付提交，实际 {committed}")
    H.check("src/calc.py" in committed, f"主交付应随交付提交，实际 {committed}")
    # M14：无关改动既不被提交，也不阻断本次归档
    H.check(stray not in committed, f"无关未提交改动不得被本次提交带上：{committed}")
    H.check(os.path.isfile(project.path(stray)),
            "无关未提交改动必须仍留在工作树（不得被清理/提交）")
    return "面外改动只作事实 → 扩面确认 → 进交付并提交；同工作区的无关改动不被带上"


# --------------------------------------------------------------- 审查不通过与再审查

CALC_SUB_ORDER_BUG = (
    "def add(a, b):\n    return a + b\n\n\n"
    "def sub(a, b):\n    # 只对整数按 a-b，其它按 b-a（缺陷：浮点/字符串参数会反向）\n"
    "    return a - b if isinstance(a, int) and isinstance(b, int) else b - a\n"
)

CALC_SUB_FIXED = (
    "def add(a, b):\n    return a + b\n\n\n"
    "def sub(a, b):\n    return a - b\n"
)

TEST_SUB_FLOAT = TEST_WITH_SUB.replace(
    "        self.assertEqual(sub(3, 2), 1)",
    "        self.assertEqual(sub(3, 2), 1)\n\n"
    "    def test_float(self):\n"
    "        self.assertAlmostEqual(sub(0.5, 0.25), 0.25)")

BLOCKING = [{"id": "b1", "severity": "blocking",
             "statement": "`sub` 对非整数入参返回 b-a（反向差值），验收 a1 不成立",
             "evidence": "src/calc.py 的 isinstance 分支；tests 只覆盖整数入参",
             "assertion_ref": "a1"}]


def _main_review_file(project, task_id, round_no, verdict, adopt="all",
                      finding_reviews=None, axes=True):
    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["adopt"] = adopt
    data["verdict"] = verdict
    if axes:
        for key in list(data.get("axes") or {}):
            data["axes"][key] = {"conclusion": "pass", "basis": "主会话按材料与仓库复核",
                                 "sources": ["main", "reviewer-a"]}
    if finding_reviews:
        data["finding_review"] = list(finding_reviews)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return rel


def s07_blocking_fix_and_rereview(env):
    """blocking 修复和重新审查：fail → 修 → 重查 → 新一轮 → 带证据关闭 → pass。"""
    project = _bootstrap_ready_project(env, "p7")
    task_id, _directory = _complex_task(project, title="增加 sub 函数（含缺陷）")
    H.authorize_export(project, task_id)

    # 实施里留一个 Check 抓不到的缺陷（验收只覆盖整数），由审查提出 blocking。
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_SUB_ORDER_BUG)
    notes = H.review_notes(project, task_id, "新增纯函数，无对外契约变化",
                           "验收 a1 由 v1 全绿覆盖", name="notes-bug.json")
    project.wf("task-check", "--task", task_id, "--review-notes", notes)

    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    _, report_a = H.review_context(project, task_id, agent="reviewer-a",
                                   round_no=round_no)
    H.write_review_report(report_a, task_id, round_no, verdict="fail",
                          findings=BLOCKING)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    main_rel = _main_review_file(
        project, task_id, round_no, "fail",
        finding_reviews=[{"finding_id": "b1", "slot": "reviewer-a",
                          "check": "verified",
                          "basis": "本地复现：sub(0.5, 0.25) 返回 -0.25"}])
    decided = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                         "--main-review", main_rel, expect="WF_REVIEW_FAILED",
                         allow=("WF_REVIEW_FAILED", "needs_decision", "blocked"))
    H.check("task-check" in (decided.next or "") and "review-launch" in (decided.next or ""),
            f"fail 之后的下一步应点名「重检→新一轮」两个入口，实际 {decided.next!r}")

    status = project.wf("status", "--task", task_id)
    blocking = (status.facts.get("repair_scope") or {}).get("open_blocking") or []
    H.check(any(item.get("finding_id") == "b1" for item in blocking),
            f"fail 之后 open_blocking 应含 b1，实际 {blocking}")

    # 修复：改成统一 a-b，并补浮点用例；再跑 Check（旧 Check 与旧锚点一律失效）
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_SUB_FIXED)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_SUB_FLOAT)
    notes2 = H.review_notes(project, task_id, "修正 sub 的实现并补浮点用例",
                            "a1 现在由整数与浮点两类用例共同覆盖", name="notes-fix.json")
    rechecked = project.wf("task-check", "--task", task_id, "--review-notes", notes2)
    H.expect_equal(rechecked.position.get("phase"), "finish", "重查后的 phase")

    # 新一轮（内容已变，旧报告锚点失配）
    launch2 = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round2 = launch2.fact("round")
    H.check(int(round2) > int(round_no), "新一轮的轮次应递增")
    _, report_a2 = H.review_context(project, task_id, agent="reviewer-a",
                                    round_no=round2)
    H.write_review_report(report_a2, task_id, round2, verdict="pass")
    project.wf("review-import", "--task", task_id, "--round", str(round2))

    plan_rel = f".wf/.runtime/drafts/{task_id}/plan-{round2}.json"
    with open(project.path(plan_rel), "w", encoding="utf-8") as handle:
        json.dump([{"finding_id": "b1", "round": int(round_no), "slot": "reviewer-a",
                    "decision": "resolved",
                    "reason": "已改为统一 a-b 并补浮点用例，v1 在本次 Check 通过",
                    "evidence_refs": ["v:v1"], "recheck_by": "main"}],
                  handle, ensure_ascii=False)
    # 核实状态记在**提出该 finding 的那一轮**（round 1 的复核已给 verified）；
    # 新一轮的复核不能再引用旧轮 finding（known 集只含本轮报告与 main_findings）。
    main_rel2 = _main_review_file(project, task_id, round2, "pass")
    project.wf("review-decide", "--task", task_id, "--round", str(round2),
               "--register-only", "--plan", plan_rel)
    bound = project.wf("status", "--task", task_id)
    H.expect_equal((bound.fact("repair_scope") or {}).get("open_blocking"), [],
                   "已绑定 Check 的登记可关闭旧轮 finding")
    passed = project.wf("review-decide", "--task", task_id, "--round", str(round2),
                        "--main-review", main_rel2, "--plan", plan_rel)
    H.check("wf-finish" in (passed.next or ""),
            f"关闭 blocking 后应可收工，实际 {passed.next!r}")

    final = project.wf("status", "--task", task_id)
    scope = final.facts.get("repair_scope") or {}
    H.expect_equal(scope.get("open_blocking"), [], "关闭后的 open_blocking")
    H.check((scope.get("conclusion") or {}).get("binding") is True,
            "新一轮 pass 应绑定当前 Check")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "fail→修复→新一轮→关闭→归档 闭环完成"


def s13_pause_resume_abandon(env):
    """暂停、恢复与放弃：暂停不丢工作、恢复入口可执行、放弃要逐项去向与停止决定。"""
    project = _bootstrap_ready_project(env, "p13")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)

    paused = project.wf("task-pause", "--task", task_id, "--reason", "今天先停")
    H.check("task-resume" in (paused.next or ""),
            f"暂停后的下一步应为 task-resume，实际 {paused.next!r}")
    view = project.wf("status", "--task", task_id)
    H.check((view.facts.get("task") or {}).get("paused") is True, "暂停标记不可见")
    H.check("task-resume" in (view.next or ""),
            f"暂停在途的 status 下一步应为 resume，实际 {view.next!r}")

    resumed = project.wf("task-resume", "--task", task_id)
    H.check("task-check" in (resumed.next or ""),
            f"恢复后的下一步应为 task-check，实际 {resumed.next!r}")
    H.check(os.path.isfile(project.path("src", "calc.py")), "暂停/恢复不应丢工作树")

    # 再暂停一次后放弃：逐项去向 + 停止决定
    project.wf("task-pause", "--task", task_id, "--reason", "决定不做这件事了")
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", f".wf/.runtime/drafts/{task_id}/abandon.json")
    decision_rel = draft.fact("written") or f".wf/.runtime/drafts/{task_id}/abandon.json"
    disposition_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    disposition = dict(draft.fact("disposition_draft") or {})
    disposition["changes"] = [
        dict(item, action="reverse", reason="放弃本任务，改回原状")
        for item in disposition.get("changes") or []]
    with open(project.path(disposition_rel), "w", encoding="utf-8") as handle:
        json.dump(disposition, handle, ensure_ascii=False)
    # `reverse` 是"已实际改回原状"：先真的处置工作树，再重入放弃（处置是事实，不是声明）。
    project.git("checkout", "--", "src/calc.py")
    status = project.wf("status", "--task", task_id)
    plan_version = (status.facts.get("task") or {}).get("plan_version")
    path = project.fill_draft(decision_rel, "放弃这个任务", reason="不再需要这处改动")
    with open(path, "r", encoding="utf-8") as handle:
        entries = json.load(handle)
    for entry in entries:
        if not entry.get("object_digest"):
            entry["object_digest"] = plan_version
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    abandoned = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                           "--disposition", disposition_rel)
    H.expect_equal(abandoned.facts.get("terminal"), "abnormal", "放弃的终态")
    H.check("task-new" in (abandoned.next or ""),
            f"放弃后的下一步应可执行，实际 {abandoned.next!r}")
    final = project.wf("status")
    H.expect_equal(final.fact("active_tasks"), [], "放弃后活动任务列表")
    return "暂停/恢复/放弃 各自出口可执行"


def s14_spec_update_and_knowledge(env):
    """spec 更新及知识回流：规则可解析 → 第二个普通任务匹配/策展/消费 → 有效性变化影响 Check 与归档。"""
    project = _bootstrap_ready_project(env, "p14")
    rule_rel = ".wf/spec/rules/calc.md"
    rule_text = """---
schema_version: 1
paths: ["src/calc.py"]
status: "active"
verified_at: "2026-12-13"
author: "human"
counterexample: "把非数值传进 add 会抛 TypeError，因此规则只声明数值语义"
check: "python3 -m unittest discover -s tests -t ."
---

# 计算规则

`add`/`sub` 只对数值参数做运算；非数值输入按调用方错误处理。
"""
    parse_rule = (
        "import json\n"
        "lines = open('.wf/spec/rules/calc.md', encoding='utf-8').read().splitlines()\n"
        "assert lines[0].strip() == '---'\n"
        "end = lines.index('---', 1)\n"
        "meta = {}\n"
        "for line in lines[1:end]:\n"
        "    if not line.strip():\n"
        "        continue\n"
        "    key, raw = line.split(':', 1)\n"
        "    meta[key.strip()] = json.loads(raw)\n"
        "assert meta.get('schema_version') == 1\n"
        "assert meta.get('status') == 'active'\n"
        "assert meta.get('author') == 'human'\n"
        "assert meta.get('paths') == ['src/calc.py']\n"
        "assert meta.get('check')\n"
    )

    created = project.wf("task-new", "--kind", "ordinary", "--title", "补一条计算规则")
    task_id = created.fact("task_id")
    touch = [rule_rel, ".wf/spec/index.md",
             ".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"]
    prd_text = H.prd(
        "补一条计算规则",
        "把「`add`/`sub` 只做数值运算」写成项目规则，供后续任务匹配并加载。",
        "\n".join(f"- `{path}`" for path in touch),
        "按 `.wf/templates/spec/rule.md` 的受限 frontmatter 协议新增规则文件，并同步索引与两份 checklist。",
        "不改业务代码、不改基线。",
        H.plan_block(
            touch,
            [{"id": "a1", "statement": "规则文件可由受限 frontmatter 协议解析且元数据合法",
              "verification_ids": ["v1"]}],
            [{"id": "v1",
              "invocation": {"kind": "argv", "argv": ["python3", "-c", parse_rule]},
              "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}]))
    H.write_prd(project, created, prd_text)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    changes_rel = f".wf/.runtime/drafts/{task_id}/spec-changes.json"
    draft = project.wf("spec-update", "--task", task_id, "--changes-draft",
                       "--out", changes_rel)
    changes_path = project.path(draft.fact("written") or changes_rel)
    with open(changes_path, "r", encoding="utf-8") as handle:
        changes = json.load(handle)
    entries = changes if isinstance(changes, list) else [changes]
    for entry in entries:
        entry["operation"] = "add"
        entry["new_paths"] = [rule_rel]
        entry["old_paths"] = []
        entry["content"] = rule_text
    with open(changes_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)

    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "规则文件按受限协议写入，元数据校验通过")
    H.expect_equal(checked.fact("acceptance_results")[0].get("conclusion"), "passed",
                   "知识任务验收结论")
    project.wf("task-knowledge", "--task", task_id, "--decision", "updated")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "知识任务归档终态")

    # 第二个普通任务：规则命中 src/calc.py，必须被匹配、策展并被 Check 消费。
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    second = project.wf("task-new", "--kind", "ordinary", "--title", "按计算规则修复 add")
    task2 = second.fact("task_id")
    H.write_prd(project, second, BUGFIX_PRD)
    H.approve(project, task2, quote="批准按规则修复")
    started = project.wf("task-start", "--task", task2)
    H.check(rule_rel in (started.fact("curation_matched") or []),
            f"命中规则必须由机制登记为策展：curation_matched={started.fact('curation_matched')}")
    matched = project.wf("spec", "--matched", "--task", task2)
    matched_files = matched.fact("files") or []
    rule_file = next((item for item in matched_files if item.get("path") == rule_rel), None)
    H.check(rule_file is not None and "计算规则" in (rule_file.get("content") or ""),
            f"`spec --matched` 必须返回命中规则正文：{matched.text()[:500]}")
    view = project.wf("status", "--task", task2)
    rules = ((view.facts.get("task") or {}).get("rules") or [])
    rule_fact = next((item for item in rules if item.get("path") == rule_rel), None)
    H.check(rule_fact is not None and rule_fact.get("state") == "ok"
            and rule_fact.get("applicable") is True
            and bool(rule_fact.get("digest"))
            and rule_fact.get("current_task_depends") is True,
            f"任务规则有效性投影应显示命中/已策展/可作 Check 依据：{rule_fact}")

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    checked2 = project.wf("task-check", "--task", task2,
                          "--self-review", "按规则修复 add，测试全绿")
    H.expect_equal(checked2.fact("acceptance_results")[0].get("conclusion"), "passed",
                   "业务验收结论")
    H.check(_conditions(project, task2).get("C1_check_valid") is True,
            "Check 通过后 C1 应为 true")

    # 仅标题/排版变化不改变规则实质摘要与有效性：旧 Check 不应失效（不是整文件哈希）。
    with open(project.path(rule_rel), "w", encoding="utf-8") as handle:
        handle.write(rule_text.replace("# 计算规则", "#   计算规则   "))
    H.check(_conditions(project, task2).get("C1_check_valid") is True,
            "规则仅标题/排版变化不得误判旧 Check 失效")

    # 规则元数据损坏：旧 Check 必须失效，归档必须被拒。
    with open(project.path(rule_rel), "w", encoding="utf-8") as handle:
        handle.write(rule_text.replace('status: "active"', 'status: "not-a-status"'))
    H.check(_conditions(project, task2).get("C1_check_valid") is False,
            "规则元数据损坏后旧 Check 必须失效")
    refused = _archive_attempt(project, task2, name="stale-rule-probe.json")
    H.check(refused.code in ("WF_SPEC_INCOMPLETE", "WF_CHECK_STALE"),
            f"规则元数据损坏后用旧 Check 归档必须被拒，实际 {refused.code}")

    # 恢复为合法规则并改变实质 check：旧 Check 仍应失效，重检后归档成功。
    updated_rule = rule_text.replace(
        'check: "python3 -m unittest discover -s tests -t ."',
        'check: "python3 -m unittest discover -s tests -t . -v"')
    with open(project.path(rule_rel), "w", encoding="utf-8") as handle:
        handle.write(updated_rule)
    H.check(_conditions(project, task2).get("C1_check_valid") is False,
            "规则实质摘要变化后旧 Check 必须失效")
    project.wf("task-curate", "--task", task2, "--spec", rule_rel,
               "--purpose", "规则更新后重新策展")
    refused2 = _archive_attempt(project, task2, name="stale-rule-v2.json")
    H.check(refused2.code == "WF_CHECK_STALE",
            f"规则实质摘要变化后用旧 Check 归档必须被拒，实际 {refused2.code}")
    rechecked = project.wf("task-check", "--task", task2,
                           "--self-review", "规则有效性恢复并变化后重检")
    H.expect_equal(rechecked.position.get("phase"), "finish", "重检后的 phase")
    H.check(_conditions(project, task2).get("C1_check_valid") is True,
            "重检通过后 C1 应为 true")
    archived2 = H.archive(project, task2, draft_name="task2-finish.json")
    H.expect_equal(archived2.facts.get("terminal"), "normal", "业务任务归档终态")
    with open(project.path("src", "calc.py"), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), CALC_OK, "业务修复结果")
    return "规则可解析 → 第二任务匹配/策展/消费 → 有效性变化影响 Check 与归档"


S16_SECOND_BLOCK = H.plan_block(
    ["src/calc.py"],
    [{"id": "a1", "statement": "noop 已追加且既有测试通过",
      "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)


def s16_archive_commit_failure_retry(env):
    """归档提交失败及安全重试：失败要如实落档、停在可续做状态，修好后重入不重复提交。"""
    project = _bootstrap_ready_project(env, "p16")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")

    directory = created.fact("directory")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")

    hook = project.path(".git", "hooks", "pre-commit")
    # 只让**记录段**提交失败：业务提交照常落地，记录组停在 persist_pending
    # （这是"归档提交失败"里更难、也更容易出重复提交的那一半）。
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then\n"
                     "  echo 'injected record-commit failure' >&2\n"
                     "  exit 1\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()

    failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                        "--quote", "确认收工", "--source", "human:tester",
                        expect="WF_PERSISTENCE_FAILED", allow=("WF_PERSISTENCE_FAILED",))
    H.check(bool(failed.payload.get("exit")), "提交失败必须给出口")
    # 失败面必须能直接驱动恢复：阶段/已落地提交/具体重入入口（2026-12-13 dogfood beta 实测
    # 此前只有通用 exit 文案与空 facts，恢复指令只在 `status --task` 里）。
    H.expect_equal(failed.fact("stage"), "archive.record", "记录段失败的阶段事实")
    H.check((failed.fact("committed") or {}).get("head"),
            f"记录段失败应回显已落地的业务提交：{json.dumps(failed.fact('committed'), ensure_ascii=False)[:300]}")
    record_exits = failed.fact("exits") or []
    H.check(any("status --task" in (item or "") and "archive" in (item or "")
                for item in record_exits),
            f"记录段失败的出口应点名 status 核对与 archive 续做，实际 {record_exits}")
    # 目录可能已移动（归档终态先落），关键是**对象仍可经公开入口找到并可续做**。
    reachable = project.wf("status", "--task", task_id)
    H.check((reachable.facts.get("task") or {}).get("status") == "archived",
            f"记录段失败后对象仍应可查（终态已落）："
            f"{json.dumps(reachable.facts.get('task'), ensure_ascii=False)[:300]}")

    mid = project.wf("status", "--task", task_id)
    H.check("archive" in (mid.next or ""),
            f"停在待提交态时下一步应点名归档入口续做，实际 {mid.next!r}")

    # 续做分支（对象已归档、只补记录组）再失败一次：同样要有阶段事实，而不是退回通用出口。
    still_failing = project.wf("archive", "--task", task_id, "--from-draft", decision,
                               "--quote", "确认收工", "--source", "human:tester",
                               expect="WF_PERSISTENCE_FAILED")
    H.expect_equal(still_failing.fact("stage"), "archive.record", "续做失败仍报记录段")
    H.check((still_failing.fact("committed") or {}).get("skipped"),
            f"续做失败应回显本轮没有业务提交：{still_failing.fact('committed')!r}")

    os.remove(hook)
    retried = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(retried.facts.get("terminal"), "normal", "重试后的终态")
    persisted2 = retried.facts.get("archive_persisted") or {}
    H.check(persisted2.get("persisted") is True, "重试后记录未证明已持久化")
    H.check(persisted2.get("resumed_commit") is True,
            f"记录段失败后的重试应走续做提交：{json.dumps(persisted2, ensure_ascii=False)}")
    log = project.git("log", "--oneline", f"{head_before}..HEAD").stdout.strip().splitlines()
    H.check(len(log) == 2, f"重试不应产生重复提交（期望业务+记录各一次）：{log}")

    # 另一半：**业务段**提交失败（终态未写）同样要有阶段事实与可执行重入出口；
    # 修好后重入只产生业务+记录各一次提交，不重复。
    second = project.wf("task-new", "--kind", "ordinary", "--title", "补一个无副作用函数")
    task2 = second.fact("task_id")
    H.write_prd(project, second, H.prd(
        "补一个无副作用函数",
        "在 `src/calc.py` 补一个返回 None 的 `noop()`，不改既有行为。",
        "- `src/calc.py`",
        "只追加函数定义；既有测试保持全绿。",
        "不改测试、不改 README、不改基线。",
        S16_SECOND_BLOCK))
    H.approve(project, task2)
    project.wf("task-start", "--task", task2)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED + "\n\ndef noop():\n    return None\n")
    project.wf("task-check", "--task", task2, "--self-review", "追加一个空函数，测试全绿")
    rel2 = f".wf/.runtime/drafts/{task2}/finish.json"
    draft2 = project.wf("archive", "--task", task2, "--draft", "--out", rel2)
    decision2 = project.fill_draft(draft2.fact("written") or rel2, "确认收工")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho 'injected business-commit failure' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    failed_business = project.wf("archive", "--task", task2, "--from-draft", decision2,
                                 "--quote", "确认收工", "--source", "human:tester",
                                 expect="WF_PERSISTENCE_FAILED")
    H.expect_equal(failed_business.fact("stage"), "archive.business",
                   "业务段失败的阶段事实")
    business_exits = failed_business.fact("exits") or []
    H.check(any("archive" in (item or "") and "幂等" in (item or "")
                for item in business_exits),
            f"业务段失败的出口应点名重入 archive（幂等），实际 {business_exits}")
    os.remove(hook)
    retried_business = project.wf("archive", "--task", task2, "--from-draft", decision2,
                                  "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(retried_business.facts.get("terminal"), "normal", "业务段重试后的终态")
    log2 = project.git("log", "--oneline", f"{head_before}..HEAD").stdout.strip().splitlines()
    H.check(len(log2) == 2,
            f"业务段失败后重试不应产生重复提交（期望业务+记录各一次）：{log2}")
    return "提交失败可续做、重试不重复提交（业务段与记录段）"


def s17_stop_with_wip_then_resume(env):
    """收工处置改动（stop）与保留 WIP：keep 的承诺按**完整提交区间**核对（T01）。

    原场景只用 `git log -1` 判断保留文件"未被提交"——归档有业务提交与记录组提交，
    业务提交实际包含该文件，最后一条只是记录组，于是断言假绿。这里把两次人工意图分开表达：
    stop 时 keep（本次不提交），归档草稿时**明确接手**（提交）；另用一份把该路径移出提交面的
    草稿做反例，证明未授权时产品不会静默把它带进提交。
    """
    project = _bootstrap_ready_project(env, "p17")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改 add 并把草稿留着")
    task_id = created.fact("task_id")
    stray = "scratch/notes.txt"
    # 保留 WIP 只适用于**批准触碰面内**的路径（STOP-P1）：草稿路径也要在计划里。
    prd_text = H.prd(
        "改 add 并把草稿留着",
        "修正 `add` 的返回值，并把过程草稿留在工作树里等下一轮。",
        f"- `src/calc.py`\n- `{stray}`",
        "只改一行实现；草稿文件只新增内容，不提交。",
        "不改测试、不改基线。",
        H.plan_block(["src/calc.py", stray],
                     [{"id": "a1", "statement": "add 返回两数之和且既有测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}]))
    H.write_prd(project, created, prd_text)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    os.makedirs(project.path("scratch"), exist_ok=True)
    with open(project.path(stray), "w", encoding="utf-8") as handle:
        handle.write("留给下一轮的草稿\n")

    preview = project.wf("stop", "--task", task_id, "--preview")
    pending = set(preview.fact("uncommitted") or [])
    H.check({"src/calc.py", stray} <= pending,
            f"stop 预览应列出全部待处置路径，实际 {pending}")

    rel = f".wf/.runtime/drafts/{task_id}/stop.json"
    draft = project.wf("stop", "--task", task_id, "--draft",
                       "--out", rel, "--preview")
    path = project.path(rel)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([
            *_signed_delivery_entries(draft, ["src/calc.py"], "这处修复提交"),
            {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": [stray], "choice": "keep",
             "reason": "草稿留到下一轮，本次不提交", "object_digest": ""},
        ], handle, ensure_ascii=False)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    stopped = project.wf("stop", "--task", task_id, "--decision", rel)
    H.check("task-resume" in (stopped.next or ""),
            f"收工后的下一步应为 task-resume，实际 {stopped.next!r}")

    view = project.wf("status", "--task", task_id)
    H.check((view.facts.get("task") or {}).get("paused") is True, "收工后任务应处于暂停")
    # keep 的真实承诺：stop 的提交区间只含交付路径，草稿仍在工作树且未入库。
    stop_commits = _commits_since(project, base)
    H.check(len(stop_commits) == 1, f"stop 应恰好产生一次提交：{stop_commits}")
    H.check("src/calc.py" in stop_commits[0]["paths"],
            f"commit 组应已提交：{stop_commits[0]['paths']}")
    H.check(stray not in stop_commits[0]["paths"],
            f"keep 组不得随 stop 提交：{stop_commits[0]['paths']}")
    H.check(_porcelain(project, stray) == ["?? scratch/notes.txt"],
            f"keep 组必须仍在工作树且未跟踪：{_porcelain(project, stray)}")

    # M16：暂停期间被保留的 WIP **内容实际变化**（人继续在草稿上工作）。
    with open(project.path(stray), "w", encoding="utf-8") as handle:
        handle.write("留给下一轮的草稿（暂停期间又补了一段）\n")

    resumed = project.wf("task-resume", "--task", task_id)
    H.check(bool(resumed.next), "恢复后没有给出下一步")
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "保留的草稿不属于本次交付")
    H.expect_equal(checked.position.get("phase"), "finish",
                   "带保留 WIP 的恢复后应能 Check 通过")

    # 归档草稿必须如实列出待交付路径（含草稿），人的最终决定就在这份清单上。
    draft_rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", draft_rel)
    entries = draft.fact("draft") or []
    H.check([entry.get("choice") for entry in entries] == ["finish"],
            f"归档草稿只输出 finish 条目（提交集合在 commit_contents）：{entries}")
    finish_entry = entries[0]
    confirmed = finish_entry.get("commit_contents") or {}
    # src/calc.py 已由 stop 的 commit 组提交；归档前真正待交付的是保留草稿。
    H.check(sorted(confirmed) == [stray],
            f"归档草稿必须如实列出待交付路径（含保留草稿）：{sorted(confirmed)}")

    # 反例：人想通过加一条 commit 条目把保留草稿移出/改小集合 → 条目已退役，必须明确拒绝。
    before = project.git("rev-parse", "HEAD").stdout.strip()
    kept_entries = json.loads(json.dumps(entries))
    kept_entries.append({"source": "human:tester", "at": "2026-12-22T00:00:00Z",
                         "subject": [], "object_digest": "", "choice": "commit",
                         "reason": "试图把保留草稿移出提交面"})
    for entry in kept_entries:
        if isinstance(entry, dict) and isinstance(entry.get("reason"), str) \
                and entry["reason"].startswith("TODO"):
            entry["reason"] = "草稿不随本次归档提交"
        if isinstance(entry, dict) and isinstance(entry.get("source"), str) \
                and entry["source"].startswith("TODO"):
            entry["source"] = "human:tester"
    kept_rel = f".wf/.runtime/drafts/{task_id}/finish-keep.json"
    _write_json(project, kept_rel, kept_entries)
    refused = project.wf("archive", "--task", task_id, "--from-draft", kept_rel,
                         "--quote", "保留草稿不提交", "--source", "human:tester",
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(refused.code, "WF_RECORD_INVALID",
                   "commit 条目已退役：不能改集合，也不能绕过确认集合的固定语义")
    H.check(stray in json.dumps(refused.facts, ensure_ascii=False),
            f"拒绝事实必须点名该路径：{json.dumps(refused.facts, ensure_ascii=False)[:600]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before,
                   "被拒绝的归档不得产生提交")
    H.check(_porcelain(project, stray) == ["?? scratch/notes.txt"],
            "被拒绝后草稿必须仍在工作树且未跟踪")

    # 正例：人明确接手保留草稿（reason 写明），归档成功；核对完整提交区间。
    accepted_entries = json.loads(json.dumps(entries))
    for entry in accepted_entries:
        if isinstance(entry, dict) and isinstance(entry.get("reason"), str) \
                and entry["reason"].startswith("TODO"):
            entry["reason"] = ("明确接手：保留草稿（含暂停期间补充的内容）随本次交付一并提交"
                               if entry.get("choice") == "commit" else "确认收工")
        if isinstance(entry, dict) and isinstance(entry.get("source"), str) \
                and entry["source"].startswith("TODO"):
            entry["source"] = "human:tester"
    accepted_rel = f".wf/.runtime/drafts/{task_id}/finish-accepted.json"
    _write_json(project, accepted_rel, accepted_entries)
    archived = project.wf("archive", "--task", task_id, "--from-draft", accepted_rel,
                          "--quote", "明确接手保留草稿，一并提交", "--source", "human:tester")
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    H.check((archived.facts.get("archive_persisted") or {}).get("persisted") is True,
            "归档记录必须持久化")

    commits = _commits_since(project, base)
    H.check(len(commits) == 3,
            f"完整区间应恰好是 stop + 归档业务 + 归档记录三次提交：{commits}")
    business = commits[-2]
    records = commits[-1]
    H.check(business["paths"] == [stray],
            f"明确接手后归档业务提交应恰好包含保留草稿：{business['paths']}")
    H.check(all(path.startswith(".wf/tasks/archive/") for path in records["paths"]),
            f"最后一条提交只能是归档记录组：{records['paths']}")
    H.check(stray not in records["paths"], "保留草稿不得混进记录组提交")
    H.check(len([item for item in commits if stray in item["paths"]]) == 1,
            f"保留草稿在整个区间内只能被提交一次：{commits}")
    H.check(_head_text(project, stray) == "留给下一轮的草稿（暂停期间又补了一段）\n",
            "HEAD 里的保留草稿必须是暂停期间变化后的真实内容")
    H.check(_porcelain(project, stray) == [], "明确接手后工作树不应再有该文件差异")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "归档完成后不应有 pending_records")
    return "stop 的 keep 承诺按完整提交区间核对；不接手被拒、明确接手后按真实内容提交"


def s18_rule_file_delivery_consistency(env):
    """规则文件（K6⑤）在草稿与执行面必须同口径：一份提交授权覆盖它就不再多要一次确认。"""
    project = H.create_project(env.root, "p18", files={
        **_bootstrap_files(),
        "requirements.txt": "# 运行依赖（当前仅标准库）\n",
    }, deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap", BOOTSTRAP_PRD)

    created = project.wf("task-new", "--kind", "ordinary", "--title", "收紧依赖说明并改 add")
    task_id = created.fact("task_id")
    touch = ["requirements.txt", "src/calc.py"]
    prd_text = H.prd(
        "收紧依赖说明并改 add",
        "把 `requirements.txt` 的说明写清楚，并修正 `add` 的返回值。",
        "\n".join(f"- `{path}`" for path in touch),
        "只改注释说明与一行实现。",
        "不新增依赖、不改测试。",
        H.plan_block(touch,
                     [{"id": "a1", "statement": "依赖说明与 add 行为都正确",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}]))
    H.write_prd(project, created, prd_text)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    with open(project.path("requirements.txt"), "w", encoding="utf-8") as handle:
        handle.write("# 运行依赖：无（仅标准库）\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "注释与单行实现都改好")

    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    irreversible = draft.fact("irreversible") or {}
    finish_draft = next(entry for entry in draft.fact("draft") or []
                        if entry.get("choice") == "finish")
    confirmed = finish_draft.get("commit_contents") or {}
    H.check("requirements.txt" in confirmed,
            f"规则文件应进人看到的确认集合：{sorted(confirmed)}")
    # 2026-12-13 人裁 Q1：K6⑤/② 的"第二份确认"已退役（码表 retire-mark）。草稿里
    # 不能再出现"缺确认"这类承诺——它不会被任何入口消费；摘要同理。
    H.check("missing_authorizations" not in irreversible,
            f"草稿不应再承诺 K6 第二份确认：{irreversible}")
    H.check("repo_rule_files" not in irreversible,
            f"已退役的规则文件投影不应再出现在草稿 facts：{irreversible}")
    H.check("K6 缺确认" not in (draft.fact("summary") or ""),
            "归档摘要不应再出现「K6 缺确认」")
    # 2026-12-13 人裁：`repo_rules` 确认已彻底退役——草稿只剩 delete/export/expand 三类。
    authorize_draft = project.wf("authorize", "record", "--task", task_id, "--draft")
    auth_choices = sorted(entry.get("choice") for entry in authorize_draft.fact("draft") or [])
    H.expect_equal(auth_choices, ["delete", "expand", "export"], "authorize 草稿的动作类型")
    # 已退役动作被拒时必须是"用法"码并指向真实取值域，而不是路径类通用出口。
    retired_rel = f".wf/.runtime/drafts/{task_id}/repo-rules-attempt.json"
    with open(project.path(retired_rel), "w", encoding="utf-8") as handle:
        json.dump({"choice": "repo_rules", "paths": [".gitignore"], "quote": "旧动作",
                   "by": "human:tester", "at": "2026-12-13T00:00:00Z",
                   "source": "user-declared"}, handle, ensure_ascii=False)
    retired = project.wf("authorize", "record", "--task", task_id, "--file", retired_rel,
                         expect="WF_USAGE_INVALID")
    H.expect_equal(retired.fact("known"), ["delete", "expand", "export"], "退役动作后的合法集合")
    H.check(any("repo_rules" in (item or "") for item in (retired.fact("exits") or [])),
            f"未知动作的出口应说明 repo_rules 已退役：{retired.fact('exits')}")

    archived = project.wf("archive", "--task", task_id, "--from-draft",
                          project.fill_draft(draft.fact("written") or rel, "确认收工"),
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    committed = ((archived.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check("requirements.txt" in committed, f"规则文件应随交付提交：{committed}")

    # 负例（区分力）：同一交付，把规则文件排除在提交授权之外时必须被拒——
    # 否则上面那条"草稿不报缺确认"就只是惰性通过。
    created2 = project.wf("task-new", "--kind", "ordinary", "--title", "只改 add 不动依赖说明")
    task2 = created2.fact("task_id")
    H.write_prd(project, created2, H.prd(
        "只改 add 不动依赖说明",
        "只修正 `add` 的注释。",
        "- `src/calc.py`\n- `requirements.txt`",
        "只加注释。",
        "不改依赖说明的内容。",
        H.plan_block(["src/calc.py", "requirements.txt"],
                     [{"id": "a1", "statement": "既有测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task2)
    project.wf("task-start", "--task", task2)
    with open(project.path("requirements.txt"), "w", encoding="utf-8") as handle:
        handle.write("# 运行依赖：无（仅标准库），Python>=3.11\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b  # 求和（注释）\n")
    project.wf("task-check", "--task", task2, "--self-review", "只加了注释")

    rel2 = f".wf/.runtime/drafts/{task2}/finish.json"
    draft2 = project.wf("archive", "--task", task2, "--draft", "--out", rel2)
    path2 = project.path(draft2.fact("written") or rel2)
    with open(path2, "r", encoding="utf-8") as handle:
        entries = json.load(handle)
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认收工" if key == "reason" else "human:tester"
    confirmed = (entries[0].get("commit_contents") or {})
    H.check("requirements.txt" in confirmed,
            f"归档确认集合必须包含本次交付的规则文件：{sorted(confirmed)}")
    # 人想通过停用权威集合、改加一条 commit 条目把规则文件排除 → 条目已退役，明确拒绝。
    # 规则文件和实现路径仍都在确认集合里，拒绝不得静默缩小它。
    entries.append({"source": "human:tester", "at": "2026-12-22T00:00:00Z",
                    "subject": ["src/calc.py"], "object_digest": "",
                    "choice": "commit", "reason": "只提交实现，排除规则文件"})
    with open(path2, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    refused = project.wf("archive", "--task", task2, "--from-draft", path2,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    facts_text = json.dumps(refused.facts, ensure_ascii=False)
    H.check(bool(refused.payload.get("exit")) and "requirements.txt" in facts_text,
            f"commit 条目不能把规则文件排除出确认集合：拒绝事实必须点名它：{facts_text[:600]}")
    return "规则文件与提交授权同口径（正例通过、负例被拒）"


def s19_two_phase_check_and_reuse(env):
    """两段式 Check 与已有成果复用：`--prepare` 存证、`--finalize` 不重跑验证；`--reuse` 认既有成果。"""
    project = _bootstrap_ready_project(env, "p19")

    created = project.wf("task-new", "--kind", "ordinary", "--title", "改 add 注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)

    # 负例：没 --prepare 直接 --finalize 必须被退回（否则"两段式"只是说法）。
    notes = H.review_notes(project, task_id, "只加一行注释", "既有测试全绿")
    direct = project.wf("task-check", "--task", task_id, "--finalize",
                        "--review-notes", notes, expect="WF_ACTION_INCOMPLETE",
                        allow=("WF_ACTION_INCOMPLETE", "WF_CHECK_STALE"))
    H.check(bool(direct.payload.get("exit")), "缺 --prepare 的 --finalize 必须给出口")

    prepared = project.wf("task-check", "--task", task_id, "--prepare")
    prepared_evidence = [(item.get("verification_id"), item.get("evidence_ref"))
                         for item in prepared.fact("commands") or []]
    H.check(prepared_evidence, f"--prepare 未记录验证运行：{prepared.text()[:400]}")
    H.expect_equal(prepared.position.get("phase"), "execute", "--prepare 不迁移阶段")

    notes = H.review_notes(project, task_id, "只加一行注释", "既有测试全绿",
                           name="notes-two-phase.json")
    finalized = project.wf("task-check", "--task", task_id, "--finalize",
                           "--review-notes", notes)
    H.expect_equal(finalized.position.get("phase"), "finish", "--finalize 后的 phase")
    # 复用判据是**同一份运行证据**（同一 check-logs 目录），不是"时间戳看起来像"：
    # 定稿若真的重跑，会写出新的日志目录并换掉 evidence_ref。
    finalized_evidence = [(item.get("verification_id"), item.get("evidence_ref"))
                          for item in finalized.fact("commands") or []]
    H.expect_equal(finalized_evidence, prepared_evidence,
                   "同一锚点定稿必须复用准备段的运行证据（不重跑验证）")
    H.archive(project, task_id)

    # 复用：成果在任务开工前就已存在（未提交），用 --reuse 声明复用而不是重做。
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b  # 预置成果\n")
    created2 = project.wf("task-new", "--kind", "ordinary", "--title", "认领既有注释改动")
    task2 = created2.fact("task_id")
    H.write_prd(project, created2, BUGFIX_PRD)
    H.approve(project, task2)
    project.wf("task-start", "--task", task2)
    # M17：复用既有成果的同时，工作区里还有无关改动（面外、未跟踪）。
    stray = "scratch/unrelated.txt"
    os.makedirs(project.path("scratch"), exist_ok=True)
    with open(project.path(stray), "w", encoding="utf-8") as handle:
        handle.write("与本任务无关的草稿\n")
    reuse_rel = f".wf/.runtime/drafts/{task2}/reuse.json"
    reuse_path = project.path(reuse_rel)
    os.makedirs(os.path.dirname(reuse_path), exist_ok=True)
    with open(reuse_path, "w", encoding="utf-8") as handle:
        json.dump({"paths": ["src/calc.py"],
                   "reason": "这处注释改动在开工前就已存在，按复用登记",
                   "by": "human:tester"}, handle, ensure_ascii=False)
    checked = project.wf("task-check", "--task", task2, "--reuse", reuse_rel,
                         "--self-review", "复用既有成果")
    H.expect_equal(checked.position.get("phase"), "finish", "复用后 Check 的 phase")
    H.check((checked.fact("internal_review") or {}).get("mode") in (None, "self"),
            "复用声明的自评仍按轻量处理")
    archived = H.archive(project, task2)
    H.expect_equal(archived.facts.get("terminal"), "normal", "复用任务的归档终态")
    committed = ((archived.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check(stray not in committed, f"无关改动不得随复用任务提交：{committed}")
    H.check(os.path.isfile(project.path(stray)), "无关改动必须仍留在工作树")
    return "两段式不重跑 + 复用认既有成果（同工作区的无关改动不被带上）"


# --------------------------------------------------------------- 实例（用户定义工作流）

DEFINITION_ID = "demo-flow"

DEFINITION = """# 用户工作流定义：演示

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "demo-flow",
  "content_version": 1,
  "purpose": "演示一条最小顺序工作流：一个普通任务步骤",
  "applicability": "仅用于验收演示",
  "inputs": {},
  "steps": [
    {
      "type": "task",
      "id": "s1",
      "title": "给 calc 补一行说明注释",
      "task_kind": "ordinary",
      "goal": "在 src/calc.py 顶部补一行说明注释，不改行为",
      "acceptance": [
        {"id": "a1", "statement": "注释已添加且既有测试通过", "verification_ids": ["v1"]}
      ],
      "verifications": [
        {"id": "v1", "source": "current_plan", "consume_at": "check",
         "established_by": {"kind": "current_task"},
         "stored_in": {"kind": "task_plan", "verification_id": "v1"}}
      ]
    }
  ],
  "completion": ["s1 完成并归档"]
}
```
"""


def d01_status_run_entry(env):
    """案例 D：实例的公开查询入口与下一步必须真实可达（`status --run`）。"""
    project = _bootstrap_ready_project(env, "pD")
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION)
    project.wf("definition", "validate", "--id", DEFINITION_ID)

    creation_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", DEFINITION_ID,
                         "--out", creation_rel)
    creation_path = created.fact("written") or creation_rel
    H.check(os.path.isfile(project.path(creation_path) if not os.path.isabs(creation_path)
                           else creation_path), "创建输入骨架未落盘")

    auth_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-authorization.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_path,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    for entry in entries:
        if isinstance(entry.get("source"), str) and entry["source"].startswith("TODO"):
            entry["source"] = "human:tester"
        if isinstance(entry.get("reason"), str) and entry["reason"].startswith("TODO"):
            entry["reason"] = "确认这组版本与输入"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)

    created_run = project.wf("run", "create", "--creation", creation_path,
                             "--authorization", auth_rel)
    run_id = created_run.fact("run_id") or (created_run.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{created_run.text()[:800]}")

    status = project.wf("status", "--run", run_id)
    H.check("run" in status.facts, f"`status --run` 未回显实例事实：{sorted(status.facts)}")
    H.expect_equal(status.facts["run"].get("id"), run_id, "status --run 的对象")

    advanced = project.wf("run", "advance", "--run", run_id)
    H.check(bool(advanced.next), "实例推进后没有给出下一步")

    # 游标已指向刚生成的任务（plan/not_started）：实例视角的下一步必须是该任务的阶段入口，
    # 而不是"会话未选择对象"或实例通用文案。
    after = project.wf("status", "--run", run_id)
    H.check("task-approve" in (after.next or ""),
            f"实例视角的下一步应为游标任务的阶段入口（task-approve），实际 {after.next!r}")
    H.expect_equal(after.position.get("task_id"),
                   after.facts["run"]["cursor"]["task_id"],
                   "实例视图的位置未指向游标任务")
    return "status --run 可达且下一步可执行"


def _create_instance(project, name="demo-flow"):
    """定义校验 → 创建输入骨架 → 创建授权骨架 → `run create`（S15/S20 共用）。"""
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION)
    project.wf("definition", "validate", "--id", DEFINITION_ID)

    creation_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", DEFINITION_ID,
                         "--out", creation_rel)
    creation_path = created.fact("written") or creation_rel
    auth_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-authorization.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_path,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    run_created = project.wf("run", "create", "--creation", creation_path,
                             "--authorization", auth_rel)
    run_id = run_created.fact("run_id") or (run_created.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{run_created.text()[:600]}")
    return run_id


def s15_instance_full_lifecycle(env):
    """用户定义工作流实例：从定义到 `run finish` 的完整生命周期。"""
    project = _bootstrap_ready_project(env, "p15")
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION)
    project.wf("definition", "validate", "--id", DEFINITION_ID)

    creation_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", DEFINITION_ID,
                         "--out", creation_rel)
    creation_path = created.fact("written") or creation_rel
    auth_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-authorization.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_path,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    for entry in entries:
        if isinstance(entry.get("source"), str) and entry["source"].startswith("TODO"):
            entry["source"] = "human:tester"
        if isinstance(entry.get("reason"), str) and entry["reason"].startswith("TODO"):
            entry["reason"] = "确认这组版本与输入"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    run_created = project.wf("run", "create", "--creation", creation_path,
                             "--authorization", auth_rel)
    run_id = run_created.fact("run_id") or (run_created.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{run_created.text()[:600]}")

    advanced = project.wf("run", "advance", "--run", run_id)
    H.check(bool(advanced.next), "实例推进后没有给出下一步")
    run_view = project.wf("status", "--run", run_id)
    task_id = (run_view.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, f"实例游标没有指向生成的任务：{json.dumps(run_view.facts.get('run'), ensure_ascii=False)}")
    H.check("task-approve" in (run_view.next or ""),
            f"实例任务未批准时应指向 task-approve，实际 {run_view.next!r}")

    # 实例生成的任务：PRD 机读块由机制预填，正文按 PRD 补全后走同一条任务链。
    task_view = project.wf("status", "--task", task_id)
    directory = (task_view.facts.get("task") or {}).get("directory")
    H.check(directory, "任务视图缺 directory")
    created_task = project.wf("status", "--task", task_id)
    prd_path = project.path(directory, "prd.md")
    with open(prd_path, "r", encoding="utf-8") as handle:
        prd_text = handle.read()
    filled = H.prd(
        "给 calc 补一行说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        "- `src/calc.py`",
        "只加注释，函数体不变。",
        "不改测试、不改基线。",
        H.plan_block(["src/calc.py"],
                     [{"id": "a1", "statement": "注释已添加且既有测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}]))
    with open(prd_path, "w", encoding="utf-8") as handle:
        handle.write(filled)
    # 机制预填的真实形状：可推导的结构化 acceptance 已写进机读块，不可推导的
    # `invocation.argv` 留占位由 AI 补（此前这里是一条 `if False else None` 的死断言，
    # 既不可能失败也不保护任何承诺——2026-12-13 按"测试无效"类修正）。
    H.check("__WF_REQUIRED__" in prd_text,
            "步骤任务的 PRD 机读块应保留不可推导字段的占位（invocation.argv）")
    H.check('"a1"' in prd_text,
            "步骤任务的结构化 acceptance 应已预填进机读块")
    approved = H.approve(project, task_id, quote="批准这一步的规划")
    H.check("task-start" in (approved.next or ""),
            f"实例任务批准后应指向 task-start，实际 {approved.next!r}")
    project.wf("task-start", "--task", task_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "只加注释，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "实例任务的 Check")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "实例任务归档")

    after = project.wf("status", "--run", run_id)
    H.check("run advance" in (after.next or ""),
            f"步骤任务归档后实例的下一步应为 run advance，实际 {after.next!r}")

    satisfied = project.wf("run", "advance", "--run", run_id)
    H.check(bool(satisfied.next), "步骤满足后没有给出下一步")
    closing = project.wf("status", "--run", run_id)
    H.check("run finish" in (closing.next or ""),
            f"末步完成后应指向 run finish，实际 {closing.next!r}；"
            f"advance={json.dumps(satisfied.facts, ensure_ascii=False)[:800]}；"
            f"run={json.dumps(closing.facts.get('run'), ensure_ascii=False)[:400]}")

    draft = project.wf("run", "finish", "--run", run_id, "--draft")
    records = list(draft.fact("records") or [])
    H.check(records, "run finish --draft 未列出记录组")
    entry = dict(draft.fact("decision_draft") or {})
    H.check(entry.get("object_digest"), "run finish --draft 未预填结案主决定")
    # 人只补 source/reason：结案主决定绑定本实例并授权固定记录组。
    entry["source"] = "human:tester"
    entry["reason"] = "记录组与定义快照一并提交"
    decision_rel = f".wf/.runtime/drafts/run/{run_id}-finish.json"
    decision_path = project.path(decision_rel)
    os.makedirs(os.path.dirname(decision_path), exist_ok=True)
    with open(decision_path, "w", encoding="utf-8") as handle:
        json.dump([entry], handle, ensure_ascii=False)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision_rel)
    H.check(bool(finished.next), "实例结束后没有给出下一步")
    ended = project.wf("status", "--run", run_id)
    H.expect_equal((ended.facts.get("run") or {}).get("terminal"), "normal", "实例终态")
    H.check("run locate" in (ended.next or ""),
            f"实例终态后应指向只读回读，实际 {ended.next!r}")
    return "实例全生命周期闭环完成"


def s20_instance_pause_resume_terminate(env):
    """实例的暂停 / 恢复 / 异常终止：三条只读-写入口都要给可执行出口，且任务轴一致。"""
    project = _bootstrap_ready_project(env, "p20")
    run_id = _create_instance(project)
    advanced = project.wf("run", "advance", "--run", run_id)
    H.check(bool(advanced.next), "实例推进后没有给出下一步")
    task_id = (project.wf("status", "--run", run_id).facts.get("run") or {})         .get("cursor", {}).get("task_id")
    H.check(task_id, "游标没有指向生成的任务")

    pause_decision = f".wf/.runtime/drafts/run/{run_id}-pause-keep.json"
    pause_path = project.path(pause_decision)
    os.makedirs(os.path.dirname(pause_path), exist_ok=True)
    with open(pause_path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human:tester", "at": "2026-12-23T00:00:00Z",
                    "subject": f"暂停并保留 {run_id} 当前任务进度",
                    "object_digest": f"run:{run_id}", "choice": "keep",
                    "reason": "人离场，保留当前任务进度"}],
                  handle, ensure_ascii=False)
    paused = project.wf("run", "pause", "--run", run_id, "--reason", "先停一下",
                        "--decision", pause_decision)
    H.check("run resume" in (paused.next or ""),
            f"实例暂停后的下一步应为 run resume，实际 {paused.next!r}")
    H.expect_equal(paused.fact("paused_task"), task_id, "暂停时一并冻结的当前任务")
    task_view = project.wf("status", "--task", task_id)
    H.check((task_view.facts.get("task") or {}).get("paused") is True,
            "实例暂停必须让当前任务也暂停（否则任务轴可绕过实例暂停）")
    run_view = project.wf("status", "--run", run_id)
    H.check("run resume" in (run_view.next or ""),
            f"实例暂停在 status --run 的下一步应为 run resume，实际 {run_view.next!r}")

    resumed = project.wf("run", "resume", "--run", run_id)
    H.check("run advance" in (resumed.next or ""),
            f"实例恢复后的下一步应指向推进，实际 {resumed.next!r}")
    task_view = project.wf("status", "--task", task_id)
    H.check((task_view.facts.get("task") or {}).get("paused") is not True,
            "实例恢复应一并解除本次暂停的当前任务")

    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    H.expect_equal(preview.fact("mode"), "abnormal", "终止预览的模式")
    listed = [item.get("task_id") for item in preview.fact("tasks") or []
              if isinstance(item, dict)]
    H.check(task_id in listed, f"终止预览应列出在途任务：{listed}")

    plan_rel = f".wf/.runtime/drafts/run/{run_id}-terminate.json"
    plan_path = project.path(plan_rel)
    os.makedirs(os.path.dirname(plan_path), exist_ok=True)
    # `--plan` 是**数组**：每个已生成任务一条，`decision_ref` 里面是**内联 Decision**
    # （choice 只能是「放弃/abandon」或「保留/keep」），人的去向理由写在该决定里。
    with open(plan_path, "w", encoding="utf-8") as handle:
        json.dump([{"object": task_id,
                    "decision_ref": {"source": "human:tester",
                                     "at": "2026-12-13T00:00:00Z",
                                     "subject": f"放弃 {task_id}",
                                     "task": task_id,
                                     "object_digest": "",
                                     "choice": "放弃",
                                     "reason": "这条流程不再需要"},
                    "reason": "这条流程不再需要"}], handle, ensure_ascii=False)
    terminated = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel)
    H.expect_equal(terminated.fact("terminal"), "abnormal", "终止后的实例终态")
    H.check(terminated.fact("persisted") is True,
            "逐次提交授权已退役：终止主决定即授权固定记录组并持久化")
    H.check(bool(terminated.next), "终止结束后没有给出下一步")
    ended = project.wf("status", "--run", run_id)
    H.expect_equal((ended.facts.get("run") or {}).get("terminal"), "abnormal", "实例终态")
    H.check("run locate" in (ended.next or ""),
            f"实例异常终止后的下一步应可执行，实际 {ended.next!r}")
    abandoned = project.wf("status", "--task", task_id)
    H.expect_equal((abandoned.facts.get("task") or {}).get("status"), "archived",
                   "被处置的任务应落终态")

    # 真实未提交 WIP：对象绑定、首次记录与再次暂停的清单更新。
    keep_project = _bootstrap_ready_project(env, "p20-keep")
    keep_run = _create_instance(keep_project)
    keep_project.wf("run", "advance", "--run", keep_run)
    keep_task = ((keep_project.wf("status", "--run", keep_run).facts.get("run") or {})
                 .get("cursor", {}).get("task_id"))
    _instance_task_prd(keep_project, keep_task, "保留实例改动", "在 src/calc.py 补注释",
                       touch_paths=("src/**", "tests/**"))
    H.approve(keep_project, keep_task, draft_name="approve-keep.json")
    keep_project.wf("task-start", "--task", keep_task)
    with open(keep_project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# instance WIP keeps this change\n")

    def _keep_decision(name, subject_run, digest_run=None):
        rel = f".wf/.runtime/drafts/run/{keep_run}-{name}.json"
        path = keep_project.path(rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump([{"source": "human:tester", "at": "2026-12-23T00:00:00Z",
                        "subject": f"保留 {subject_run} 的当前任务进度",
                        "object_digest": f"run:{digest_run or subject_run}", "choice": "keep",
                        "reason": "人离场，保留当前进度"}], handle, ensure_ascii=False)
        return rel

    mismatched = keep_project.wf(
        "run", "pause", "--run", keep_run, "--reason", "对象不符",
        "--decision", _keep_decision("keep-bad", "another-run"),
        expect="WF_RECORD_INVALID")
    H.check("bound" in json.dumps(mismatched.facts, ensure_ascii=False)
            or "decision" in (mismatched.next or ""),
            f"指向另一实例的 keep 决定必须拒绝：{mismatched.facts}")
    conflicting = keep_project.wf(
        "run", "pause", "--run", keep_run, "--reason", "对象字段冲突",
        "--decision", _keep_decision("keep-conflict", keep_run, digest_run="another-run"),
        expect="WF_RECORD_INVALID")
    H.check("object_digest" in json.dumps(conflicting.facts, ensure_ascii=False)
            or "bound" in (conflicting.next or ""),
            f"显式 object_digest 指向另一实例时不能被 subject 覆盖：{conflicting.facts}")
    first_pause = keep_project.wf(
        "run", "pause", "--run", keep_run, "--reason", "保留进度",
        "--decision", _keep_decision("keep-first", keep_run))
    first_wip = [item.get("path") if isinstance(item, dict) else str(item)
                 for item in ((first_pause.facts.get("wip") or {}).get("paths") or [])]
    H.check("src/calc.py" in first_wip, f"首次暂停应记录范围内 WIP：{first_wip}")
    keep_project.wf("run", "resume", "--run", keep_run)
    with open(keep_project.path("tests", "test_extra.py"), "w", encoding="utf-8") as handle:
        handle.write("def test_extra():\n    assert True\n")
    second_pause = keep_project.wf(
        "run", "pause", "--run", keep_run, "--reason", "再次保留",
        "--decision", _keep_decision("keep-second", keep_run))
    second_wip = [item.get("path") if isinstance(item, dict) else str(item)
                  for item in ((second_pause.facts.get("wip") or {}).get("paths") or [])]
    H.check("src/calc.py" in second_wip and "tests/test_extra.py" in second_wip,
            f"再次暂停的清单必须包含本次实际路径：{second_wip}")
    return "实例暂停/恢复/终止三条出口都可执行；保留 WIP 对象绑定与再次暂停清单更新"


# --------------------------------------------------------------- 直接验收项与 AI 观察证据

DIRECT_BLOCK = H.plan_block(
    ["src/calc.py"],
    [{"id": "a1", "statement": "add 的正负用例在 v1 下全绿",
      "verification_ids": ["v1"]},
     {"id": "a2", "statement": "实现里没有第二套算术（金额/加减只走同一入口）",
      "verification_ids": [], "observation_allowed": True}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)

DIRECT_PRD = H.prd(
    "直接验收项与 AI 观察证据",
    "在已有 add 项目上走一条含**直接验收项**的普通任务：批准要给出预警，Check 要能提交"
    "AI 观察证据（`ai:observation` + observation.paths），不需要人再复看。",
    "- `src/calc.py`",
    "只改 `src/calc.py` 的实现说明与测试可用性；不改契约。",
    "不改 README、不改基线、不引入依赖。",
    DIRECT_BLOCK,
)


def s21_direct_acceptance_observation(env):
    """直接验收项：批准不崩且有预警；Check 可提交 AI 观察证据并走到收工。

    回归来源：2026-12-13 冻结候选冷启动实测——含直接验收项（`verification_ids: []`）的
    PRD 在 `task-approve` 写库**之后**抛 `'str' object has no attribute 'get'`（exit 70，
    无 code/next/facts），调用方只能靠 `status` 反推成败、重试还会重复写批准动作。
    """
    project = _bootstrap_ready_project(env, "p21")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "直接验收项与 AI 观察证据")
    task_id = created.fact("task_id")
    H.write_prd(project, created, DIRECT_PRD)

    approved = H.approve(project, task_id, quote="批准这条含直接验收项的规划")
    H.check(approved.code == "WF_OK", f"批准未成功返回：{approved.code}")
    H.check(any("a2" in str(item) for item in approved.warnings),
            f"批准 facts 应预警直接验收项 a2，实际 warnings={approved.warnings!r}")
    H.check("task-start" in (approved.next or ""),
            f"批准后的下一步应为 task-start，实际 {approved.next!r}")

    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# 只有一种加法入口\n")
    decision = H.observation_decision(project, task_id, ["src/calc.py"])
    checked = project.wf("task-check", "--task", task_id, "--decision", decision,
                         "--self-review", "单文件实现说明，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "直接验收项 Check 后的 phase")
    _direct = [item for item in (checked.fact("acceptance_results") or [])
               if item.get("acceptance_id") == "a2"]
    H.expect_equal([item.get("conclusion") for item in _direct], ["passed"],
                   "直接验收项 a2 的结论")

    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "直接验收项批准有预警、AI 观察证据可过 Check 并归档"


# --------------------------------------------------------------- 组合场景（M 系列）

# 与 `CALC_TEST` 只差一条断言：让实际测试**明确失败**，用来证明"已声明的验证输入"
# 真的进入了 Check 的输入身份（改它就是改证据，不是改无关文件）。
TEST_INPUT_FAILS = CALC_TEST.replace(
    "        self.assertEqual(add(1, 2), 3)",
    "        self.assertEqual(add(1, 2), 4)")


def _declared_input_task(project, ref, title):
    """普通任务：触碰 `src/calc.py`，把 `tests/test_calc.py` 声明为 v1 的必要输入。"""
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "add 返回两数之和且既有测试通过",
          "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover",
                                  "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [ref], "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        title,
        "`src/calc.py` 的 `add` 当前为 `a - b`；改为求和。既有测试是这次判断的证据来源。",
        "- `src/calc.py`",
        "只改 `add` 的一行；`tests/test_calc.py` 作为验证输入被读取，不改写它。",
        "不改测试断言、不改 README、不改基线。",
        block))
    return created, task_id


def _start_buggy_task(project, ref, title):
    """建任务 → 人批准 → 开工 → 写正确实现（返回 task_id）。"""
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    _created, task_id = _declared_input_task(project, ref, title)
    approved = H.approve(project, task_id, quote="批准修复方案与验证输入")
    H.check("task-start" in (approved.next or ""),
            f"批准后应指向 task-start，实际 {approved.next!r}")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    return task_id


def _write_input(project, text):
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(text)


def s22_record_segment_reconfirm(env):
    """S22：业务段已落地、记录段提交失败且记录内容变化时，可重新确认记录组。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "s22-record-reconfirm")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "记录段重新确认")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then exit 1; fi\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_PERSISTENCE_FAILED")
    finally:
        os.remove(hook)
    H.expect_equal(failed.fact("stage"), "archive.record", "S22：失败在记录段")
    business_head = (failed.fact("committed") or {}).get("head")
    H.check(business_head, "S22：业务提交已落地")
    task_view = project.wf("status", "--task", task_id).fact("task") or {}
    prd_path = Path(project.path(task_view["directory"], "prd.md"))
    prd_path.write_text(prd_path.read_text(encoding="utf-8") + "\n<!-- record change -->\n",
                        encoding="utf-8")
    record_draft = project.wf(
        "archive", "--task", task_id, "--draft",
        "--out", f".wf/.runtime/drafts/{task_id}/record-reconfirm.json")
    draft_path = Path(record_draft.fact("written"))
    # 持有该任务对象锁时，重确认必须在锁内发生：拒绝且 task.json 字节不变。
    task_path = Path(project.path(task_view["directory"], "task.json"))
    before_lock = task_path.read_bytes()
    lib = Path(H.REPO, "docs", "workflows", "wf", "payload", "lib")
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(lib)!r})\n"
        "from wflib import lock\n"
        f"h = lock.acquire({project.root!r}, holder_hint='s22-test', scopes=['task:{task_id}'])\n"
        "print('LOCKED', flush=True)\n"
        "sys.stdin.readline()\n"
        "h.release()\n"
    )
    holder = subprocess.Popen([H.SUT_PYTHON, "-c", code],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
    try:
        locked_line = holder.stdout.readline().strip()
        H.expect_equal(locked_line, "LOCKED", "S22：测试持锁进程未就绪")
        project.wf("archive", "--task", task_id, "--from-draft", str(draft_path),
                   "--quote", "确认按当前记录文件提交", "--source", "human:tester",
                   expect="WF_WRITER_BUSY")
    finally:
        if holder.poll() is None:
            holder.stdin.write("\n")
            holder.stdin.flush()
            holder.wait(timeout=30)
    H.expect_equal(task_path.read_bytes(), before_lock,
                   "S22：任务锁拒绝时不得改写 task.json")
    # 预览后再次变化：旧记录确认必须拒绝且零提交
    prd_path.write_text(prd_path.read_text(encoding="utf-8") + "\n<!-- later change -->\n",
                        encoding="utf-8")
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    stale = project.wf("archive", "--task", task_id, "--from-draft",
                       str(draft_path), "--quote", "确认按当前记录文件提交",
                       "--source", "human:tester", expect="WF_PREVIEW_STALE")
    H.check("draft" in (stale.next or ""), "S22：内容再变时指向重新出记录草稿")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "S22：拒绝时不得提交")
    # 恢复预览时的记录字节后，同一确认可续做
    prd_path.write_text(prd_path.read_text(encoding="utf-8").replace(
        "\n<!-- later change -->\n", ""), encoding="utf-8")
    done = project.wf("archive", "--task", task_id, "--from-draft",
                      str(draft_path), "--quote", "确认按当前记录文件提交",
                      "--source", "human:tester")
    H.expect_equal(done.code, "WF_OK", "S22：重新确认后完成记录提交")
    H.expect_equal((done.fact("archive_persisted") or {}).get("persisted"), True,
                   "S22：记录组必须真实入库")
    H.expect_equal(len(project.git("rev-list", f"{business_head}..HEAD").stdout.splitlines()), 1,
                   "S22：只新增记录提交，不重复业务提交")
    return "S22：记录段内容变化可重新出草稿确认并只补记录提交"


def m01_declared_input_change_invalidates_check(env):
    """M01：普通任务 × 非空验证输入（项目相对路径）× Check 后输入变化。

    正例：输入内容变了 → 旧 Check 失效、归档被拒；把输入恢复原字节 → 旧 Check 重新成立、
    归档成功。反例（缺陷形态）：输入变化后 C1 仍为 true、归档照常成功。
    """
    project = _bootstrap_ready_project(env, "m01")
    task_id = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                "修复 add 并把测试文件声明为输入")

    checked = project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "Check pass 后的 phase")

    _write_input(project, TEST_INPUT_FAILS)
    view = project.wf("status", "--task", task_id)
    conditions = (view.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(conditions.get("C1_check_valid") is False,
            "声明的验证输入内容变化后，旧 Check 必须失效；"
            f"实际 conditions={json.dumps(conditions, ensure_ascii=False)}")

    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    refused = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect=("WF_CHECK_STALE", "WF_WIP_UNRESOLVED"))
    H.check(refused.code in ("WF_CHECK_STALE", "WF_WIP_UNRESOLVED"),
            f"输入变化后不得用旧 Check 归档，实际 {refused.code}")
    H.check(bool(refused.payload.get("exit")),
            "归档被拒时必须给可执行出口")

    _write_input(project, CALC_TEST)
    restored = project.wf("status", "--task", task_id)
    restored_conditions = (restored.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(restored_conditions.get("C1_check_valid") is True,
            "把声明输入恢复成被核过的字节后，旧 Check 应重新成立；"
            f"实际 conditions={json.dumps(restored_conditions, ensure_ascii=False)}")
    archived = H.archive(project, task_id, draft_name="finish2.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "恢复输入后的归档终态")
    return "声明输入变化使旧 Check 失效、恢复后归档成功"


def m02_two_phase_input_change(env):
    """M02：非空验证输入 × prepare/finalize × 准备后输入变化。

    两段式的第二段必须按**当前**输入重算锚点：准备后输入变了，定稿不能沿用旧证据。
    """
    project = _bootstrap_ready_project(env, "m02")
    task_id = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                "两段式 Check 与声明的测试输入")

    prepared = project.wf("task-check", "--task", task_id, "--prepare")
    H.check(prepared.fact("prepared") is True, "准备段未回显 prepared")
    H.check((prepared.fact("inputs_digest") or "").startswith("sha256:"),
            f"准备段未回显输入身份：{prepared.fact('inputs_digest')!r}")

    _write_input(project, TEST_INPUT_FAILS)
    stale = project.wf("task-check", "--task", task_id, "--finalize", "--self-review",
                       "准备后只补了说明", expect="WF_CHECK_STALE",
                       allow=("WF_CHECK_STALE",))
    H.check("--prepare" in (stale.next or ""),
            f"输入变化后的定稿应指回 --prepare，实际 {stale.next!r}")

    _write_input(project, CALC_TEST)
    project.wf("task-check", "--task", task_id, "--prepare")
    done = project.wf("task-check", "--task", task_id, "--finalize", "--self-review",
                      "输入恢复后重跑准备并定稿")
    H.expect_equal(done.position.get("phase"), "finish", "定稿后的 phase")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "两段式归档终态")
    return "准备后输入变化被定稿拒绝，重做准备后正常归档"


def m03_inapplicable_input_refs_are_rejected(env):
    """M03：非法/不适用的 input_refs × 批准 × 不进入消费。

    反例（缺陷形态）：绝对路径被批准并执行，却不在输入身份里；普通任务写 `from=input/step`
    也被接受，而机制永远读不到它。修复后这些在**批准前**就被拒，并给正确写法。
    """
    project = _bootstrap_ready_project(env, "m03")

    # ① 指向项目内同一文件的**绝对路径**：不得被当成合法声明。
    _created, task_id = _declared_input_task(
        project, {"from": "project", "path": project.path("tests", "test_calc.py")},
        "绝对路径输入")
    rejected = project.wf("task-approve", "--task", task_id, "--draft",
                          "--out", f".wf/.runtime/drafts/{task_id}/approve.json",
                          expect="WF_PATH_INVALID")
    problems = json.dumps(rejected.facts, ensure_ascii=False)
    H.check("problems" in rejected.facts and "project-relative" in problems,
            f"拒绝必须说明路径语义，实际 facts={problems[:600]}")
    H.check(any("相对路径" in str(item) or "project-relative" in str(item) or "tests/" in str(item)
                for item in (rejected.facts.get("exits") or [])),
            f"拒绝必须给正确写法，实际 exits={rejected.facts.get('exits')!r}")

    # ②③ 普通任务没有实例上下文：`from=input` 与 `from=step` 都不适用。
    for kind, ref in (("实例输入", {"from": "input", "name": "spec_path"}),
                      ("步骤产物", {"from": "step", "step": "s1", "output": "artifact"})):
        _c, tid = _declared_input_task(project, ref, f"普通任务引用{kind}")
        bad = project.wf("task-approve", "--task", tid, "--draft",
                         "--out", f".wf/.runtime/drafts/{tid}/approve.json",
                         expect="WF_USAGE_INVALID")
        text = json.dumps(bad.facts, ensure_ascii=False)
        H.check("instance" in text,
                f"{kind}引用必须说明需要实例上下文，实际 facts={text[:600]}")
        H.check(bool(bad.next), f"{kind}引用被拒时必须给出口")

    # 正对照：同一份 PRD 换成项目相对路径即可生成草稿（不是"一律拒绝"）。
    _c, good_id = _declared_input_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                      "相对路径输入")
    draft = project.wf("task-approve", "--task", good_id, "--draft",
                       "--out", f".wf/.runtime/drafts/{good_id}/approve.json")
    H.check(bool(draft.fact("written") or draft.fact("draft")),
            "合法相对路径应能生成批准草稿")
    return "绝对路径与无实例上下文的引用在批准前被拒并有正对照"


def _complex_adoption_setup(project, name):
    """复杂任务 → Check pass → 审查 pass（含一条 suggestion）。返回 (task_id, round)。"""
    task_id, _directory = _complex_task(project, title=name)
    H.authorize_export(project, task_id)
    decided = H.review_round(project, task_id, findings=SUGGESTION)
    H.expect_equal(decided.code, "WF_OK", "审查判定")
    # 轮次号取自只读查询（不猜、不从返回形状反推）。
    status = project.wf("review-status", "--task", task_id)
    round_no = status.fact("round")
    H.check(isinstance(round_no, int) and round_no >= 1,
            f"review-status 未回显轮次：{round_no!r}")
    return task_id, round_no


def m04_adoption_with_two_phase_check(env):
    """M04：复杂任务 × 审查通过 × 合法建议采纳 × 两段式 Check。

    反例（缺陷形态）：`--prepare --post-pass-adoption` 被接受并校验，定稿后采纳记录不存在，
    C4=false 又要求重开审查。修复后准备段明确拒绝并指到定稿，合法路径一次走通。
    """
    project = _bootstrap_ready_project(env, "m04")
    task_id, round_no = _complex_adoption_setup(project, "增加 sub 函数并采纳建议（两段式）")
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_SUB_NEGATIVE)
    adoption_rel = f".wf/.runtime/drafts/{task_id}/adopt.json"
    with open(project.path(adoption_rel), "w", encoding="utf-8") as handle:
        json.dump({"round": round_no, "finding_ids": ["f1"],
                   "basis": "按建议补 sub 的负数用例，未改其它内容"}, handle,
                  ensure_ascii=False)

    rejected = project.wf("task-check", "--task", task_id, "--prepare",
                          "--post-pass-adoption", adoption_rel,
                          expect="WF_USAGE_INVALID")
    H.check("--finalize" in (rejected.next or ""),
            f"准备段拒收采纳后应指到定稿，实际 next={rejected.next!r}")
    H.check(any("--finalize" in str(item) and "--post-pass-adoption" in str(item)
                for item in (rejected.facts.get("exits") or [])),
            f"拒绝必须给出定稿那一批的完整写法，实际 exits={rejected.facts.get('exits')!r}")

    project.wf("task-check", "--task", task_id, "--prepare")
    notes = H.review_notes(project, task_id, "采纳只补测试用例，未改契约",
                           "a1 仍由 v1 全绿覆盖", name="notes-two-phase.json")
    done = project.wf("task-check", "--task", task_id, "--finalize",
                      "--review-notes", notes, "--post-pass-adoption", adoption_rel)
    H.check(done.fact("post_pass_adoption_skipped") is None,
            f"采纳被跳过：{done.fact('post_pass_adoption_skipped')!r}")
    H.expect_equal((done.fact("post_pass_adoption") or {}).get("finding_ids"), ["f1"],
                   "采纳记录")
    # 采纳生效的动作面是"可以收工"：next 必须点名 wf-finish（等价命令 `archive`）。
    # 修复前这里给的是"结论与当前 Check 不绑定、重新发起审查"，不含收工入口。
    H.check("wf-finish" in (done.next or "") or "archive" in (done.next or ""),
            f"采纳后应直接指向收工，实际 next={done.next!r}")
    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    H.check((scope.get("conclusion") or {}).get("binding") is True,
            "采纳后审查结论仍应绑定当前 Check")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "两段式采纳后的归档终态")
    return "准备段拒收采纳、定稿一批生效，C4 成立并归档"


def m07_instance_just_created_status(env):
    """M07：实例刚创建 × 没有子任务 × 状态查询与接续。

    反例（缺陷形态）：`status --run`/`--short` 的 next 被"没有任务事实"覆盖成
    "选择对象/另开实例"，而 `run create` 的真实下一步就是 `run advance`。
    """
    project = _bootstrap_ready_project(env, "m07")
    run_id = _create_instance(project)

    for args in (("status", "--run", run_id), ("status", "--run", run_id, "--short")):
        view = project.wf(*args)
        H.check(bool(view.facts.get("run")),
                f"`status --run` 必须回显实例事实：{sorted(view.facts)}")
        H.check("run advance" in (view.next or ""),
                f"实例刚创建（游标无任务）时下一步应为 run advance，实际 {view.next!r}")

    advanced = project.wf("run", "advance", "--run", run_id)
    after = project.wf("status", "--run", run_id)
    task_id = (after.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, f"advance 后游标应指向新任务：{json.dumps(after.facts.get('run'), ensure_ascii=False)[:500]}")
    H.check("task-approve" in (after.next or ""),
            f"任务在途时实例下一步应为该任务的阶段入口，实际 {after.next!r}")
    short = project.wf("status", "--run", run_id, "--short")
    H.check("task-approve" in (short.next or ""),
            f"实例 --short 的下一步同样应指向 task-approve，实际 {short.next!r}")
    H.check((short.facts.get("task") or {}).get("id") == task_id,
            f"实例 --short 必须回显游标任务：{json.dumps(short.facts.get('task'), ensure_ascii=False)[:400]}")
    return "实例刚创建即可查询并接续（完整/短视图一致）"


def _instance_task_to_archived(project, run_id):
    """实例步骤任务走到 Check pass（返回 task_id）；归档由调用方执行。"""
    project.wf("run", "advance", "--run", run_id)
    view = project.wf("status", "--run", run_id)
    task_id = (view.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, "实例推进后游标未指向任务")
    directory = (project.wf("status", "--task", task_id).facts.get("task") or {}).get("directory")
    H.check(directory, "实例任务视图缺 directory")
    filled = H.prd(
        "给 calc 补一行说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        "- `src/calc.py`",
        "只加注释，函数体不变。",
        "不改测试、不改基线。",
        H.plan_block(["src/calc.py"],
                     [{"id": "a1", "statement": "注释已添加且既有测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}]))
    with open(project.path(directory, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(filled)
    approved = H.approve(project, task_id, quote="批准这一步的规划")
    H.check("task-start" in (approved.next or ""),
            f"实例任务批准后应指向 task-start，实际 {approved.next!r}")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id, "--self-review", "只加注释，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "实例任务 Check 后的 phase")
    return task_id


def m09_instance_task_record_pending(env):
    """M09：实例子任务 × 正常终态 × 记录组提交失败 × 恢复。

    反例（缺陷形态）：任务 `terminal=normal`、记录段待提交时，`run advance` 报"任务已异常
    归档"并建议 `run terminate`（同一个返回里 terminal 却是 normal），`status --run` 还指向
    advance。修复后三处视图一致指向"重入 archive 续做"，恢复后实例继续推进并结案。
    """
    project = _bootstrap_ready_project(env, "m09")
    run_id = _create_instance(project)
    task_id = _instance_task_to_archived(project, run_id)

    hook = _record_commit_hook(project)
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                        "--quote", "确认收工", "--source", "human:tester",
                        expect="WF_PERSISTENCE_FAILED",
                        allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(failed.fact("stage"), "archive.record", "记录段失败的阶段事实")
    # 连续第二次失败（提交条件仍未恢复）：仍停在同一可续做态，本轮没有业务提交。
    second = project.wf("archive", "--task", task_id, "--from-draft", decision,
                        "--quote", "确认收工", "--source", "human:tester",
                        expect="WF_PERSISTENCE_FAILED",
                        allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(second.fact("stage"), "archive.record", "第二次连续失败的阶段事实")
    H.check((second.fact("committed") or {}).get("skipped"),
            f"续做失败应回显本轮没有业务提交：{second.fact('committed')!r}")

    # 三处只读视图必须给出同一结论：终态已落、记录组待提交、下一步是续做归档。
    task_view = project.wf("status", "--task", task_id)
    H.expect_equal((task_view.facts.get("task") or {}).get("terminal"), "normal",
                   "任务终态")
    H.check("archive" in (task_view.next or ""),
            f"status --task 应指向续做归档，实际 {task_view.next!r}")
    run_view = project.wf("status", "--run", run_id)
    H.check("archive" in (run_view.next or "") and "run advance" not in (run_view.next or ""),
            f"status --run 应指向续做归档而不是 run advance，实际 {run_view.next!r}")
    H.check((run_view.facts.get("run") or {}).get("cursor_task_record_pending") is True,
            "实例视图必须把游标任务的记录组待提交作为事实给出："
            f"{json.dumps(run_view.facts.get('run'), ensure_ascii=False)[:500]}")
    run_short = project.wf("status", "--run", run_id, "--short")
    H.check("archive" in (run_short.next or ""),
            f"status --run --short 应指向续做归档，实际 {run_short.next!r}")
    gate_task = project.wf("gate", "--due", "before_archive", "--task", task_id)
    H.check("archive" in (gate_task.next or ""),
            f"gate --task 在记录组待提交时应指向归档，实际 {gate_task.next!r}")
    gate_run = project.wf("gate", "--due", "before_archive", "--run", run_id)
    # 归档后的游标任务不再按"到点"重算门禁：修复前这里报 WF_APPROVAL_MISSING
    # （归档后计划版本不再等于批准版本是正常事实），下一步也不是续做归档。
    H.expect_equal(gate_run.code, "WF_OK", "记录组待提交时 gate --run 的结论")
    H.check("archive" in (gate_run.next or ""),
            f"gate --run 应指向续做归档，实际 {gate_run.next!r}")
    H.check("异常终止" not in (gate_run.next or ""),
            f"记录组待提交不等于异常终止，gate --run 不应引导 terminate：{gate_run.next!r}")
    ready = project.wf("ready")
    candidates = {item.get("id"): item for item in (ready.fact("run_candidates") or [])}
    if run_id in candidates:
        H.check("record_pending" in (candidates[run_id].get("blockers") or []),
                f"ready 不应把该实例报成可直接接续：{candidates[run_id]!r}")

    advance = project.wf("run", "advance", "--run", run_id,
                         expect=("WF_ACTION_INCOMPLETE", "WF_PERSISTENCE_FAILED"))
    H.check(advance.code in ("WF_ACTION_INCOMPLETE", "WF_PERSISTENCE_FAILED"),
            f"记录组待提交时 advance 必须停在可恢复出口，实际 {advance.code}")
    H.check("archive" in (advance.next or ""),
            f"advance 的下一步应指回 archive 续做，实际 {advance.next!r}")
    H.check("异常归档" not in (advance.next or ""),
            f"正常终态待提交不得被报成异常归档：{advance.next!r}")
    H.check(all(not str(item).startswith("run terminate")
                for item in (advance.facts.get("exits") or [])),
            f"可恢复状态不得引导异常终止：{advance.facts.get('exits')!r}")
    H.check(any(str(item).startswith("重入 `archive") or "重入 `archive" in str(item)
                for item in (advance.facts.get("exits") or [])),
            f"可恢复状态必须点名续做归档：{advance.facts.get('exits')!r}")

    os.remove(hook)
    retried = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(retried.facts.get("terminal"), "normal", "续做后的终态")
    H.check((retried.facts.get("archive_persisted") or {}).get("persisted") is True,
            "续做后记录组必须入库")
    H.check((retried.facts.get("archive_persisted") or {}).get("resumed_commit") is True,
            "续做应走记录组补提交（不重复业务提交）")

    satisfied = project.wf("run", "advance", "--run", run_id)
    H.check(bool(satisfied.next), "记录组补齐后 advance 未给出下一步")
    closing = project.wf("status", "--run", run_id)
    H.check("run finish" in (closing.next or ""),
            f"末步记录完成后应指向 run finish，实际 {closing.next!r}")
    finish_draft = project.wf("run", "finish", "--run", run_id, "--draft")
    H.check(list(finish_draft.fact("records") or []), "run finish --draft 未列出记录组")
    entry = dict(finish_draft.fact("decision_draft") or {})
    H.check(entry.get("object_digest"), "run finish --draft 未预填结案主决定")
    entry["source"] = "human:tester"
    entry["reason"] = "记录组与定义快照一并提交"
    finish_rel = f".wf/.runtime/drafts/run/{run_id}-finish.json"
    finish_path = project.path(finish_rel)
    os.makedirs(os.path.dirname(finish_path), exist_ok=True)
    with open(finish_path, "w", encoding="utf-8") as handle:
        json.dump([entry], handle, ensure_ascii=False)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", finish_rel)
    ended = project.wf("status", "--run", run_id)
    H.expect_equal((ended.facts.get("run") or {}).get("terminal"), "normal",
                   "实例结案终态")
    H.check("run locate" in (ended.next or ""),
            f"实例终态后应指向只读回读，实际 {ended.next!r}")
    return "记录组待提交时三视图一致、advance 可恢复、补齐后正常结案"


def m08_instance_task_check_stale(env):
    """M08：实例子任务 × Check 失效 × 状态查询。

    交付内容在 Check 之后变化：任务视图与实例视图必须都指向重跑 `task-check`，
    不能一个说"重检"、另一个照位置表说"归档"（照着后者做只会被 `WF_CHECK_STALE` 拒）。
    """
    project = _bootstrap_ready_project(env, "m08")
    run_id = _create_instance(project)
    task_id = _instance_task_to_archived(project, run_id)

    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED + "\n# Check 之后又改了一行\n")

    task_view = project.wf("status", "--task", task_id)
    task_conditions = (task_view.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(task_conditions.get("C1_check_valid") is False,
            "交付内容变化后任务视图必须报 Check 失效；"
            f"实际 {json.dumps(task_conditions, ensure_ascii=False)}")
    H.check("task-check" in (task_view.next or ""),
            f"任务视图应指向重跑 task-check，实际 {task_view.next!r}")

    run_view = project.wf("status", "--run", run_id)
    run_conditions = (run_view.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(run_conditions.get("C1_check_valid") is False,
            "实例视图必须把游标任务的 Check 失效作为事实给出："
            f"{json.dumps(run_view.facts.get('repair_scope'), ensure_ascii=False)[:400]}")
    # 两个视图对**同一对象**的下一步必须同文：位置表的 finish 文案会把人送去试归档，
    # 而 C1=false 时那一步只会被 WF_CHECK_STALE 拒（I02/I11）。
    H.expect_equal(run_view.next, task_view.next, "失效 Check 下任务视图与实例视图的下一步")
    run_short = project.wf("status", "--run", run_id, "--short")
    H.expect_equal(run_short.next, task_view.next, "实例短视图与任务视图的下一步")

    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    refused = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_CHECK_STALE", allow=("WF_CHECK_STALE",))
    H.check(bool(refused.payload.get("exit")), "Check 失效时归档拒绝必须给出口")

    fixed = project.wf("task-check", "--task", task_id, "--self-review",
                       "在最新内容上重检，测试全绿")
    H.expect_equal(fixed.position.get("phase"), "finish", "重检后的 phase")
    task_after = project.wf("status", "--task", task_id)
    run_after = project.wf("status", "--run", run_id)
    H.expect_equal(run_after.next, task_after.next, "重检后两视图的下一步")
    H.check((run_after.next or "").startswith("收工："),
            f"重检成立后应回到位置表的收工文案（不是'检查已失效'），实际 {run_after.next!r}")
    satisfied = project.wf("run", "advance", "--run", run_id)
    H.check(bool(satisfied.next), "重检通过后实例推进未给下一步")
    return "实例子任务的 Check 失效在两个视图中一致，重检后实例继续"


def m11_staged_commit_failures(env):
    """M11：普通任务 × 业务提交失败 × 记录提交失败 × 分阶段恢复。

    同一任务上依次经历两段失败（先业务、后记录），恢复后恰好两次提交（业务 + 记录），
    业务提交不重复；每段的阶段事实与重入出口都要能直接驱动恢复。
    """
    project = _bootstrap_ready_project(env, "m11")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "分阶段提交失败与恢复")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# R325 change\n")
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")

    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    hook = project.path(".git", "hooks", "pre-commit")
    head_before = project.git("rev-parse", "HEAD").stdout.strip()

    # ① 业务段失败：任何提交都拒。
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho 'injected business failure' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                       "--quote", "确认收工", "--source", "human:tester",
                       expect="WF_PERSISTENCE_FAILED",
                       allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(first.fact("stage"), "archive.business", "第一段失败的阶段")
    H.check(any("archive" in str(item) for item in (first.facts.get("exits") or [])),
            f"业务段失败必须点名重入 archive：{first.facts.get('exits')!r}")

    # ② 业务段成功、记录段失败：只拦记录目录。
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then\n"
                     "  echo 'injected record failure' >&2\n"
                     "  exit 1\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    second = project.wf("archive", "--task", task_id, "--from-draft", decision,
                        "--quote", "确认收工", "--source", "human:tester",
                        expect="WF_PERSISTENCE_FAILED",
                        allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(second.fact("stage"), "archive.record", "第二段失败的阶段")
    H.check((second.fact("committed") or {}).get("head"),
            f"记录段失败应回显已落地的业务提交：{second.fact('committed')!r}")
    pending = project.wf("status", "--task", task_id)
    H.check("archive" in (pending.next or ""),
            f"记录段待提交时下一步应为续做归档，实际 {pending.next!r}")

    # ③ 恢复：续做记录组提交。
    os.remove(hook)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(done.facts.get("terminal"), "normal", "恢复后的终态")
    persisted = done.facts.get("archive_persisted") or {}
    H.check(persisted.get("persisted") is True, "恢复后记录组必须入库")
    H.check(persisted.get("resumed_commit") is True, "恢复应走记录组补提交")
    log = project.git("log", "--oneline", f"{head_before}..HEAD").stdout.strip().splitlines()
    H.check(len(log) == 2,
            f"两段失败后恢复恰好两次提交（业务 + 记录），实际 {len(log)}：{log}")
    return "业务段与记录段先后失败后仍只产生两次提交并正常归档"


INPUT_DEFINITION = """# 带输入的用户工作流：实例输入解析

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "input-flow",
  "content_version": 1,
  "purpose": "验证实例 from: input 的解析与输入身份",
  "applicability": "仅用于验收",
  "inputs": {"spec_path": {"type": "path", "required": true, "description": "规格文件（项目相对路径）"}},
  "steps": [
    {"type": "task", "id": "s1", "title": "给 calc 补一行说明注释", "task_kind": "ordinary",
     "goal": "在 src/calc.py 顶部补一行说明注释，不改行为",
     "acceptance": [{"id": "a1", "statement": "注释已添加且既有测试通过", "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```"""


def _instance_input_run(project):
    """定义声明 path 输入 → 创建（填 inputs）→ advance，返回 (run_id, task_id, directory)。"""
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", "input-flow.md"), "w",
              encoding="utf-8") as handle:
        handle.write(INPUT_DEFINITION)
    project.wf("definition", "validate", "--id", "input-flow")
    creation_rel = ".wf/.runtime/drafts/run/input-flow-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", "input-flow",
                         "--out", creation_rel)
    creation_path = project.path(created.fact("written") or creation_rel)
    with open(creation_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    H.check(isinstance(data, dict), "创建骨架必须是一个对象（不是决定文件那样的数组）")
    inputs = data.get("inputs")
    H.check(isinstance(inputs, dict) and "spec_path" in inputs,
            f"创建骨架应列出定义的输入：{json.dumps(data, ensure_ascii=False)[:400]}")
    for key in list(inputs):
        if isinstance(inputs[key], str) and inputs[key].startswith("TODO"):
            inputs[key] = "spec.md"
    with open(creation_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    auth_rel = ".wf/.runtime/drafts/run/input-flow-authorization.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_rel,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        auth = json.load(handle)
    auth_entries = auth if isinstance(auth, list) else [auth]
    for entry in auth_entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(auth_entries, handle, ensure_ascii=False, indent=2)
    run_created = project.wf("run", "create", "--creation", creation_rel,
                             "--authorization", auth_rel)
    run_id = run_created.fact("run_id") or (run_created.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{run_created.text()[:600]}")
    project.wf("run", "advance", "--run", run_id)
    view = project.wf("status", "--run", run_id)
    task_id = (view.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, "实例推进后游标未指向任务")
    directory = (project.wf("status", "--task", task_id).facts.get("task") or {}).get("directory")
    H.check(directory, "实例任务视图缺 directory")
    return run_id, task_id, directory


def m03b_instance_input_ref(env):
    """M03B：实例任务 × `from: input`（定义声明 path）× 批准 × Check 输入身份。

    普通任务用 `from=input` 被拒（M03），实例任务里它是**成立**的：定义声明的 path 输入
    被解析成项目相对路径、进入 Check 的输入身份；改它即让旧 Check 失效。这条链此前只有
    单测覆盖，公开入口没有证据（P01 的"实例任务"支路）。
    """
    project = _bootstrap_ready_project(env, "m03b")
    # 负例：创建输入写成**数组**（决定文件的形状）时必须给码与出口，不是内部错误。
    os.makedirs(project.path(".wf", ".runtime", "drafts", "run"), exist_ok=True)
    bad_rel = ".wf/.runtime/drafts/run/bad-creation.json"
    with open(project.path(bad_rel), "w", encoding="utf-8") as handle:
        json.dump([{"definition_id": "input-flow"}], handle, ensure_ascii=False)
    rejected = project.wf("run", "create", "--authorization-draft", "--creation", bad_rel,
                          "--out", ".wf/.runtime/drafts/run/bad-auth.json",
                          expect="WF_RECORD_INVALID")
    H.check(bool(rejected.payload.get("exit")),
            "创建输入形状不成立时必须给可执行出口（不能是无 code 的内部错误）")

    with open(project.path("spec.md"), "w", encoding="utf-8") as handle:
        handle.write("# 规格\n\n注释只加在文件顶部。\n")
    project.git("add", "spec.md")
    project.git("commit", "-qm", "docs: 补规格文件")
    run_id, task_id, directory = _instance_input_run(project)

    block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "注释已添加且既有测试通过", "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [{"from": "input", "name": "spec_path"}],
          "required": True, "consume_at": "check"}])
    with open(project.path(directory, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(H.prd(
            "给 calc 补一行说明注释",
            "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
            "- `src/calc.py`",
            "只加注释；`spec.md` 作为实例输入被验证读取。",
            "不改测试、不改基线。",
            block))
    draft = project.wf("task-approve", "--task", task_id, "--draft",
                       "--out", f".wf/.runtime/drafts/{task_id}/approve-check.json")
    H.check(bool(draft.fact("written")), "实例任务的 from=input 声明应能生成批准草稿")
    approved = H.approve(project, task_id, quote="批准这一步的规划与实例输入")
    H.check("task-start" in (approved.next or ""),
            f"实例任务批准后应指向 task-start，实际 {approved.next!r}")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id, "--self-review", "只加注释，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "实例任务 Check 后的 phase")

    with open(project.path("spec.md"), "w", encoding="utf-8") as handle:
        handle.write("# 规格\n\n注释只加在文件顶部（本轮口径变化）。\n")
    stale = project.wf("status", "--task", task_id)
    conditions = (stale.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(conditions.get("C1_check_valid") is False,
            "实例输入内容变化后旧 Check 必须失效；"
            f"实际 {json.dumps(conditions, ensure_ascii=False)}")
    with open(project.path("spec.md"), "w", encoding="utf-8") as handle:
        handle.write("# 规格\n\n注释只加在文件顶部。\n")
    restored = project.wf("status", "--task", task_id)
    restored_conditions = (restored.facts.get("repair_scope") or {}).get("conditions") or {}
    H.check(restored_conditions.get("C1_check_valid") is True,
            "恢复实例输入原字节后旧 Check 应重新成立；"
            f"实际 {json.dumps(restored_conditions, ensure_ascii=False)}")
    return "实例任务的 from=input 进入检查身份，输入变化使旧 Check 失效"


# --------------------------------------------------- 2026-12-13 F01–F05 回归


TEST_WITH_ZERO = CALC_TEST.replace(
    "    def test_negative(self):\n        self.assertEqual(add(-1, -2), -3)",
    "    def test_negative(self):\n        self.assertEqual(add(-1, -2), -3)\n\n"
    "    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)")

# 让真实测试失败：文件仍在、可读、语法正确，只有断言不成立。
TEST_ZERO_FAILS = TEST_WITH_ZERO.replace(
    "    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)",
    "    def test_zero(self):\n        self.assertEqual(add(0, 0), 1)")

TWO_STEP_DEFINITION = """# 两步工作流：先补测试，再按测试修实现

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "two-step",
  "content_version": 1,
  "purpose": "先补测试用例，再由下一步按该测试文件验证实现",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "补齐测试用例", "task_kind": "ordinary",
     "goal": "在 tests/test_calc.py 增加一条 0+0 用例",
     "outputs": [{"id": "cases", "kind": "delivery", "path": "tests/test_calc.py",
                  "description": "补齐后的测试文件", "required": true}],
     "acceptance": [{"id": "a1", "statement": "用例补齐且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]},
    {"type": "task", "id": "s2", "title": "修复 add", "task_kind": "ordinary",
     "goal": "把 add 改成求和，按 s1 的测试文件验证",
     "inputs": [{"from": "step", "step": "s1", "output": "cases"}],
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "add 返回两数之和且测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1、s2 均完成并归档"]
}
```
"""

ARTIFACT_DEFINITION = """# artifact_ref 输入

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "artifact-flow",
  "content_version": 1,
  "purpose": "验证 artifact_ref 输入的解析与输入身份",
  "applicability": "仅用于验收",
  "inputs": {"spec_path": {"type": "artifact_ref", "required": true,
                            "description": "规格文件的引用"},
              "request": {"type": "text", "required": false,
                           "description": "人的补充要求（文本，不是文件）"}},
  "steps": [
    {"type": "task", "id": "s1", "title": "给 calc 补注释", "task_kind": "ordinary",
     "goal": "在 src/calc.py 顶部补一行注释",
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "注释已添加且测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```
"""

PATH_INPUT_DEFINITION = ARTIFACT_DEFINITION.replace(
    '"type": "artifact_ref"', '"type": "path"').replace("artifact-flow", "path-flow")

ARTIFACT_STEP_DEFINITION = """# artifact_ref 指向前序步骤产物

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "artifact-step-flow",
  "content_version": 1,
  "purpose": "验证 artifact_ref → step 的解析",
  "applicability": "仅用于验收",
  "inputs": {"cases_ref": {"type": "artifact_ref", "required": true,
                            "description": "前序步骤产出的测试文件引用"}},
  "steps": [
    {"type": "task", "id": "s1", "title": "补齐测试用例", "task_kind": "ordinary",
     "goal": "在 tests/test_calc.py 增加一条 0+0 用例",
     "outputs": [{"id": "cases", "kind": "delivery", "path": "tests/test_calc.py",
                  "description": "补齐后的测试文件", "required": true}],
     "acceptance": [{"id": "a1", "statement": "用例补齐且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]},
    {"type": "task", "id": "s2", "title": "修复 add", "task_kind": "ordinary",
     "goal": "把 add 改成求和，按实例输入引用的测试文件验证",
     "inputs": [{"from": "input", "name": "cases_ref"}],
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "add 返回两数之和且测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1、s2 均完成并归档"]
}
```
"""

ACTION_DEFINITION = """# 动作产物作为验证输入

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "action-flow",
  "content_version": 1,
  "purpose": "验证 from: action 的产物作为验证输入",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "写实现说明并补注释", "task_kind": "ordinary",
     "goal": "把实现说明写进 notes/impl.md，并在 src/calc.py 顶部补一行注释",
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "说明文件已落地且既有测试通过",
                     "verification_ids": ["v1"]}],
     "actions": [{"id": "notes", "text": "把实现说明写进 notes/impl.md",
                  "inputs": [], "required": true, "skip": null, "human_points": [],
                  "outputs": [{"id": "note", "kind": "delivery", "path": "notes/impl.md",
                               "description": "实现说明", "required": true}]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```
"""


def _skippable_definition(workflow_id, downstream):
    """可略步骤 s1 + 消费方 s2 的定义（F02B 用；`downstream` 决定替代或不使用）。"""
    payload = {
        "format_version": 1,
        "workflow_id": workflow_id,
        "content_version": 1,
        "purpose": "s1 可略；略过时 s2 按 skip.downstream 的声明消费",
        "applicability": "仅用于验收",
        "inputs": {},
        "steps": [
            {"type": "task", "id": "s1", "title": "补齐测试用例", "task_kind": "ordinary",
             "required": False,
             "skip": {"condition": "本次改动不需要补用例", "decision_point": "p1",
                      "downstream": [dict(downstream, consumer="s2", output="cases")]},
             "human_points": [{"id": "p1", "question": "本次是否需要补用例？",
                               "choices": ["skip", "do"]}],
             "goal": "在 tests/test_calc.py 增加一条 0+0 用例",
             "outputs": [{"id": "cases", "kind": "delivery", "path": "tests/test_calc.py",
                          "description": "补齐后的测试文件", "required": True}],
             "acceptance": [{"id": "a1", "statement": "用例补齐且既有测试全绿",
                             "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                                "established_by": {"kind": "current_task"},
                                "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]},
            {"type": "task", "id": "s2", "title": "修复 add", "task_kind": "ordinary",
             "goal": "把 add 改成求和，按 s1 的测试文件（或声明的替代）验证",
             "inputs": [{"from": "step", "step": "s1", "output": "cases"}],
             "outputs": [],
             "acceptance": [{"id": "a1", "statement": "add 返回两数之和且测试全绿",
                             "verification_ids": ["v1"]}],
             "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                                "established_by": {"kind": "current_task"},
                                "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]},
        ],
        "completion": ["s1（或略过）、s2 完成并归档"],
    }
    return ("# 可略步骤与替代来源\n\n<!-- wf-definition:v1 -->\n```json\n"
            + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```\n")


def _create_run(project, workflow_id, definition_text, inputs=None):
    """定义校验 → 创建骨架（填 inputs）→ 创建授权 → `run create`，返回 run_id。"""
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{workflow_id}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(definition_text)
    project.wf("definition", "validate", "--id", workflow_id)
    creation_rel = f".wf/.runtime/drafts/run/{workflow_id}-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", workflow_id,
                         "--out", creation_rel)
    creation_path = project.path(created.fact("written") or creation_rel)
    with open(creation_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    H.check(isinstance(data, dict), "创建骨架必须是一个对象（不是决定文件那样的数组）")
    for key, value in (inputs or {}).items():
        H.check(key in (data.get("inputs") or {}),
                f"创建骨架应列出定义的输入 {key}：{json.dumps(data, ensure_ascii=False)[:400]}")
        data["inputs"][key] = value
    with open(creation_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    auth_rel = f".wf/.runtime/drafts/run/{workflow_id}-auth.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_rel,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        auth = json.load(handle)
    entries = auth if isinstance(auth, list) else [auth]
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    created_run = project.wf("run", "create", "--creation", creation_rel,
                             "--authorization", auth_rel)
    run_id = created_run.fact("run_id") or (created_run.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{created_run.text()[:600]}")
    return run_id


def _advance_to_task(project, run_id):
    """推进到当前步骤的任务，返回 (task_id, directory)。"""
    project.wf("run", "advance", "--run", run_id)
    view = project.wf("status", "--run", run_id)
    task_id = (view.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, "实例推进后游标未指向任务")
    directory = (project.wf("status", "--task", task_id).facts.get("task") or {}).get("directory")
    H.check(directory, "实例任务视图缺 directory")
    return task_id, directory


def _step_prd(project, directory, title, goal, touch_paths, refs, extra_verifications=()):
    verifications = [{"id": "v1",
                      "invocation": {"kind": "argv",
                                     "argv": ["python3", "-m", "unittest", "discover",
                                              "-s", "tests", "-t", "."]},
                      "cwd": ".", "input_refs": list(refs), "required": True,
                      "consume_at": "check"}]
    verifications.extend(extra_verifications)
    block = H.plan_block(
        list(touch_paths),
        [{"id": "a1", "statement": "既有测试全绿且本步目标达成",
          "verification_ids": [item["id"] for item in verifications]}],
        verifications)
    with open(project.path(directory, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(H.prd(title, goal, "\n".join(f"- `{path}`" for path in touch_paths),
                           "按本步目标做最小改动。", "不改基线、不改 README。", block))


def _approve_start_check_archive(project, task_id, implement, review="按本步目标实施"):
    """批准 → 开工 → 实施 → Check（返回 checked）→ 归档。"""
    H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
    project.wf("task-start", "--task", task_id)
    implement()
    checked = project.wf("task-check", "--task", task_id, "--self-review", review)
    return checked


def _conditions(project, task_id):
    view = project.wf("status", "--task", task_id)
    return ((view.facts.get("repair_scope") or {}).get("conditions") or {})


def _retain_disposition(draft, reason="保留现状由人接手"):
    """把放弃草稿回显的逐项处置骨架填成 retain（保留预览内容身份）。"""
    payload = draft.facts.get("disposition_draft")
    H.check(isinstance(payload, dict) and "contents" in payload,
            f"放弃草稿应回显带预览身份的去向对象：{payload!r}")
    result = dict(payload)
    result["changes"] = [dict(item, action="retain", reason=reason)
                         for item in payload.get("changes") or []]
    return result


def _instance_step_to_archived(project, run_id, title, goal, touch_paths, refs,
                               implement, extra_verifications=()):
    """实例推进到任务 → 写 PRD → 批准 → 开工 → 实施 → Check，返回 task_id。"""
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, title, goal, touch_paths, refs, extra_verifications)
    checked = _approve_start_check_archive(project, task_id, implement)
    H.expect_equal(checked.position.get("phase"), "finish", f"{title} 的 Check phase")
    return task_id


def f01_upstream_step_input_identity(env):
    """F01：前序步骤产物（`from: step` → delivery）必须进入检查身份。

    0.0.76：真实测试 exit=1，但 C1=true、`verification_inputs` 无变化记录、正式归档
    WF_OK/normal——同一个文件改用 `from: project` 才会失效。本场景同时跑两种合法引用，
    要求**同一份真实文件的失效结果一致**（等价性），并保留正对照（恢复原字节后归档成功）。
    """
    outcomes = {}
    for label, use_step in (("step", True), ("project", False)):
        project = _bootstrap_ready_project(env, f"f01-{label}")
        if use_step:
            run_id = _create_run(project, "two-step", TWO_STEP_DEFINITION)
            first = _instance_step_to_archived(
                project, run_id, "补齐测试用例", "在 tests 增加 0+0 用例",
                ["tests/test_calc.py"], [],
                lambda: _write_test(project, TEST_WITH_ZERO))
            archived_first = H.archive(project, first, draft_name="s1-finish.json")
            H.expect_equal(archived_first.facts.get("terminal"), "normal", "s1 归档终态")
            # 引入待修缺陷（下一步的工作）
            with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
                handle.write(CALC_BUGGY)
            project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
            task_id = _instance_step_to_archived(
                project, run_id, "修复 add", "把 add 改成求和", ["src/calc.py"],
                [{"from": "step", "step": "s1", "output": "cases"}],
                lambda: _write_calc(project, CALC_OK))
        else:
            task_id = _start_declared_input_task(
                project, {"from": "project", "path": "tests/test_calc.py"},
                "普通任务声明同一份测试文件")
        checked_test_bytes = TEST_WITH_ZERO if use_step else CALC_TEST
        H.check(_conditions(project, task_id).get("C1_check_valid") is True,
                f"[{label}] Check 通过后 C1 应为 true")
        _write_test(project, TEST_ZERO_FAILS)
        import subprocess
        done = subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                              cwd=project.root, capture_output=True, text=True)
        H.check(done.returncode != 0,
                f"[{label}] 上游文件改动后真实测试必须失败，实际 exit={done.returncode}")
        c1 = _conditions(project, task_id).get("C1_check_valid")
        refused = _archive_attempt(project, task_id, name=f"probe-{label}.json")
        outcomes[label] = (c1, refused.code)
        H.check(c1 is False,
                f"[{label}] 上游测试文件内容变化后旧 Check 必须失效（0.0.76 的 F01）")
        H.check(refused.code == "WF_CHECK_STALE",
                f"[{label}] 输入变化后归档必须被拒（WF_CHECK_STALE），实际 {refused.code}")
        _write_test(project, checked_test_bytes)
        H.check(_conditions(project, task_id).get("C1_check_valid") is True,
                f"[{label}] 恢复被核过的字节后旧 Check 应重新成立")
        archived = H.archive(project, task_id, draft_name=f"finish-{label}.json")
        H.expect_equal(archived.facts.get("terminal"), "normal",
                       f"[{label}] 恢复输入后的归档终态")
    H.expect_equal(outcomes["step"], outcomes["project"],
                   "from=step 与 from=project 指向同一文件时的失效结果")
    return "前序步骤产物进入输入身份：C1 失效/归档拒绝/恢复后归档，且与 from=project 等效"


def _write_test(project, text):
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(text)


def _write_calc(project, text):
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(text)


def _start_declared_input_task(project, ref, title):
    """普通任务：修 `src/calc.py`，把 `tests/test_calc.py` 声明为 v1 的必要输入。"""
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "add 返回两数之和且既有测试通过",
          "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [ref], "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        title, "`src/calc.py` 的 `add` 当前为 `a - b`；改为求和。",
        "- `src/calc.py`", "只改 `add` 的一行；测试文件作为验证输入被读取，不改写它。",
        "不改测试断言、不改 README、不改基线。", block))
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    _write_calc(project, CALC_OK)
    checked = project.wf("task-check", "--task", task_id, "--self-review", "单行修正")
    H.expect_equal(checked.position.get("phase"), "finish", "普通任务 Check 的 phase")
    return task_id


def f02_unresolvable_source_refs_rejected(env):
    """F02：不存在的步骤/动作、自引用、未声明的产物必须在签字前被拒。

    0.0.76：`{"from":"step","step":"s0"}` 与 `{"from":"action","action":"missing"}` 都能
    批准、开工、Check 通过并正常归档。修复后它们在**批准草稿**就被拒并给正确写法；
    同时保留正对照（合法的 `from: action` 产物可消费、且内容变化让旧 Check 失效）。
    """
    project = _bootstrap_ready_project(env, "f02")
    negatives = [
        ("不存在的步骤", [{"from": "step", "step": "s0", "output": "report"}], "step"),
        ("不存在的动作", [{"from": "action", "action": "missing", "output": "report"}], "action"),
        ("自引用", [{"from": "step", "step": "s1", "output": "report"}], "self"),
    ]
    for label, refs, token in negatives:
        case_project = _bootstrap_ready_project(env, f"f02-{token}")
        run_id = _create_run(case_project, "one-step", ONE_STEP_DEFINITION)
        task_id, directory = _advance_to_task(case_project, run_id)
        _step_prd(case_project, directory, "修复 add", "把 add 改成求和", ["src/calc.py"], refs)
        draft = case_project.wf("task-approve", "--task", task_id, "--draft",
                                "--out", f".wf/.runtime/drafts/{task_id}/probe.json",
                                expect="WF_USAGE_INVALID")
        text = json.dumps(draft.facts, ensure_ascii=False)
        H.check("problems" in draft.facts, f"{label}：拒绝必须给出 problems，实际 {text[:500]}")
        H.check(bool(draft.next), f"{label}：拒绝必须给出口")
        H.check(any(token in str(item).lower() or "严格早于" in str(item)
                    for item in (draft.facts.get("exits") or []))
                or token in text,
                f"{label}：出口要说明该引用为什么不成立，实际 exits={draft.facts.get('exits')!r}")

    # 未声明的产物：s2 引用 s1 声明的产物 id 之外的 id
    run_id = _create_run(project, "two-step", TWO_STEP_DEFINITION)
    first = _instance_step_to_archived(
        project, run_id, "补齐测试用例", "在 tests 增加 0+0 用例",
        ["tests/test_calc.py"], [], lambda: _write_test(project, TEST_WITH_ZERO))
    H.archive(project, first, draft_name="s1-finish.json")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "修复 add", "把 add 改成求和", ["src/calc.py"],
              [{"from": "step", "step": "s1", "output": "report"}])
    undeclared = project.wf("task-approve", "--task", task_id, "--draft",
                            "--out", f".wf/.runtime/drafts/{task_id}/probe2.json",
                            expect="WF_USAGE_INVALID")
    H.check("does not declare output" in json.dumps(undeclared.facts, ensure_ascii=False),
            f"未声明产物必须被拒：{undeclared.text()[:500]}")

    # 正对照：合法的 from: action 产物可消费，且该文件变化让旧 Check 失效
    positive = _bootstrap_ready_project(env, "f02-positive")
    run_id = _create_run(positive, "action-flow", ACTION_DEFINITION)
    task_id, directory = _advance_to_task(positive, run_id)
    _step_prd(positive, directory, "写实现说明", "写 notes/impl.md 并补注释",
              ["src/calc.py", "notes/impl.md"],
              [{"from": "action", "action": "notes", "output": "note"}],
              extra_verifications=[{"id": "v2",
                                    "invocation": {"kind": "argv",
                                                   "argv": ["python3", "-c",
                                                            "import sys;"
                                                            "sys.exit(0 if open('notes/impl.md')"
                                                            ".read().strip() else 1)"]},
                                    "cwd": ".", "input_refs": [], "required": True,
                                    "consume_at": "check"}])
    H.approve(positive, task_id, draft_name="approve.json")
    positive.wf("task-start", "--task", task_id)
    os.makedirs(positive.path("notes"), exist_ok=True)
    with open(positive.path("notes", "impl.md"), "w", encoding="utf-8") as handle:
        handle.write("# 实现说明\n\nadd 返回两数之和。\n")
    _write_calc(positive, CALC_TOUCHED)
    plan_version = (positive.wf("status", "--task", task_id).facts.get("task") or {}).get(
        "plan_version")
    decision_rel = f".wf/.runtime/drafts/{task_id}/action-done.json"
    decision_path = positive.path(decision_rel)
    os.makedirs(os.path.dirname(decision_path), exist_ok=True)
    with open(decision_path, "w", encoding="utf-8") as handle:
        json.dump([{"subject": "notes", "choice": "done", "source": "ai:main",
                    "at": "2026-12-13T00:00:00Z", "object_digest": "",
                    "plan_version": plan_version,
                    "reason": "说明文件已写入 notes/impl.md"}], handle, ensure_ascii=False)
    checked = positive.wf("task-check", "--task", task_id, "--decision", decision_rel,
                          "--self-review", "说明与注释都已落地")
    H.expect_equal(checked.position.get("phase"), "finish", "from=action 正对照的 Check phase")
    with open(positive.path("notes", "impl.md"), "w", encoding="utf-8") as handle:
        handle.write("# 实现说明\n\n（内容被替换）\n")
    H.check(_conditions(positive, task_id).get("C1_check_valid") is False,
            "动作产物内容变化后旧 Check 必须失效（from=action 与 from=project 同效）")
    with open(positive.path("notes", "impl.md"), "w", encoding="utf-8") as handle:
        handle.write("# 实现说明\n\nadd 返回两数之和。\n")
    H.check(_conditions(positive, task_id).get("C1_check_valid") is True,
            "恢复动作产物原字节后旧 Check 应重新成立")
    archived = H.archive(positive, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "from=action 正对照的归档终态")
    return "非法 step/action 引用在批准前被拒；合法 from=action 可消费并进入输入身份"


def _skip_step(project, run_id):
    """让可略步骤 s1 按人判答复记 skipped（公开入口：判点 → advance --decision）。"""
    deferred = project.wf("run", "advance", "--run", run_id,
                          expect="WF_SEMANTIC_DECISION")
    H.expect_equal(deferred.fact("decision_point"), "p1", "可略步骤的判点 id")
    H.check(bool(deferred.next), "deferred 必须给出可执行出口")
    rel = f".wf/.runtime/drafts/run/{run_id}-skip.json"
    path = project.path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"subject": f"{run_id} p1", "choice": "skip",
                    "source": "human:tester", "reason": "本次不改测试",
                    "at": "2026-12-13T00:00:00Z", "object_digest": f"run:{run_id}"}],
                  handle, ensure_ascii=False)
    skipped = project.wf("run", "advance", "--run", run_id, "--decision", rel)
    H.expect_equal(skipped.fact("skipped"), True, "s1 应记为 skipped")


def f02b_skipped_upstream_replacement(env):
    """F02B：合法略过与实例产物来源（`step_artifact`）的输入身份。

    F02 修复只把**不成立**的步骤/动作引用拒掉了；合法略过的分支（步骤级 `replacement`/
    `unused`、动作级 `waived` + 替代）与前序 `step_artifact` 产物此前只有 mock 级证据（E3）。
    这里用公开入口走完整链：判点答复 → 记 skipped → 下游批准/开工/Check → 来源变化让旧
    Check 失效 → 恢复后归档；`unused` 分支不要求任何替代文件（本消费方声明不使用该产物）。
    """
    # ---- 分支一：replacement（替代来源是项目里的真实文件）----
    project = _bootstrap_ready_project(env, "f02b-replacement")
    with open(project.path("tests", "fallback_cases.py"), "w", encoding="utf-8") as handle:
        handle.write("# 替代用例文件\n")
    project.git("add", "-A")
    project.git("commit", "-qm", "add fallback cases")
    definition = _skippable_definition(
        "skip-replacement",
        {"mode": "replacement", "replacement": {"from": "project",
                                                "path": "tests/fallback_cases.py"}})
    run_id = _create_run(project, "skip-replacement", definition)
    _skip_step(project, run_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "修复 add", "把 add 改成求和", ["src/calc.py"],
              [{"from": "step", "step": "s1", "output": "cases"}])
    checked = _approve_start_check_archive(project, task_id,
                                           lambda: _write_calc(project, CALC_OK))
    H.expect_equal(checked.position.get("phase"), "finish", "replacement 分支的 Check phase")
    H.check(_conditions(project, task_id).get("C1_check_valid") is True,
            "合法替代来源应在 Check 后成立")
    with open(project.path("tests", "fallback_cases.py"), "w", encoding="utf-8") as handle:
        handle.write("# 替代用例文件（内容被替换）\n")
    H.check(_conditions(project, task_id).get("C1_check_valid") is False,
            "替代来源内容变化后旧 Check 必须失效")
    refused = _archive_attempt(project, task_id, name="probe.json")
    H.check(refused.code == "WF_CHECK_STALE",
            f"替代来源变化后归档必须被拒，实际 {refused.code}")
    with open(project.path("tests", "fallback_cases.py"), "w", encoding="utf-8") as handle:
        handle.write("# 替代用例文件\n")
    H.check(_conditions(project, task_id).get("C1_check_valid") is True,
            "恢复替代来源原字节后旧 Check 应重新成立")
    archived = H.archive(project, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "replacement 分支的归档终态")

    # ---- 分支二：unused（本消费方声明不使用该产物）----
    unused = _bootstrap_ready_project(env, "f02b-unused")
    unused_definition = _skippable_definition("skip-unused", {"mode": "unused"})
    run_id = _create_run(unused, "skip-unused", unused_definition)
    _skip_step(unused, run_id)
    with open(unused.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    unused.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    task_id, directory = _advance_to_task(unused, run_id)
    _step_prd(unused, directory, "修复 add", "把 add 改成求和", ["src/calc.py"],
              [{"from": "step", "step": "s1", "output": "cases"}])
    checked = _approve_start_check_archive(unused, task_id,
                                           lambda: _write_calc(unused, CALC_OK))
    H.expect_equal(checked.position.get("phase"), "finish", "unused 分支的 Check phase")
    H.check(_conditions(unused, task_id).get("C1_check_valid") is True,
            "unused 是合法略过映射：不要求替代文件，也不阻断 Check")
    archived = H.archive(unused, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "unused 分支的归档终态")

    # ---- 分支三：动作级 waived + 替代（动作自己的 skip.downstream）----
    action_case = _bootstrap_ready_project(env, "f02b-action")
    os.makedirs(action_case.path("notes"), exist_ok=True)
    with open(action_case.path("notes", "fallback.md"), "w", encoding="utf-8") as handle:
        handle.write("# 替代说明\n")
    action_case.git("add", "-A")
    action_case.git("commit", "-qm", "add fallback note")
    with open(action_case.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    action_case.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    action_definition = """# 动作可略 + 动作级替代

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "action-waived",
  "content_version": 1,
  "purpose": "动作可略；略过时验证按动作级替代来源消费",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "写说明并修 add", "task_kind": "ordinary",
     "goal": "把 add 改成求和；说明文件按动作判点决定",
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "add 返回两数之和且说明来源成立",
                     "verification_ids": ["v1"]}],
     "actions": [{"id": "notes", "text": "写实现说明", "inputs": [], "required": false,
                  "skip": {"condition": "本次不需要单独说明文件", "decision_point": "p2",
                           "downstream": [{"consumer": "v1", "output": "note",
                                           "mode": "replacement",
                                           "replacement": {"from": "project",
                                                           "path": "notes/fallback.md"}}]},
                  "human_points": [{"id": "p2", "question": "是否需要单独说明文件？",
                                    "choices": ["waive", "write"]}],
                  "outputs": [{"id": "note", "kind": "delivery", "path": "notes/impl.md",
                               "required": true}]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```
"""
    run_id = _create_run(action_case, "action-waived", action_definition)
    task_id, directory = _advance_to_task(action_case, run_id)
    _step_prd(action_case, directory, "写说明并修 add", "把 add 改成求和", ["src/calc.py"],
              [{"from": "action", "action": "notes", "output": "note"}])
    H.approve(action_case, task_id, draft_name="approve.json")
    action_case.wf("task-start", "--task", task_id)
    _write_calc(action_case, CALC_OK)
    plan_version = (action_case.wf("status", "--task", task_id).facts.get("task") or {}).get(
        "plan_version")
    decision_rel = f".wf/.runtime/drafts/{task_id}/waive.json"
    decision_path = action_case.path(decision_rel)
    os.makedirs(os.path.dirname(decision_path), exist_ok=True)
    with open(decision_path, "w", encoding="utf-8") as handle:
        json.dump([{"subject": "p2", "choice": "waive", "source": "human:tester",
                    "at": "2026-12-13T00:00:00Z", "object_digest": "",
                    "plan_version": plan_version, "reason": "本次不单独写说明"},
                   {"subject": "notes", "choice": "waived", "source": "human:tester",
                    "at": "2026-12-13T00:00:00Z", "object_digest": "",
                    "plan_version": plan_version, "reason": "按动作判点略过该动作"}],
                  handle, ensure_ascii=False)
    checked = action_case.wf("task-check", "--task", task_id, "--decision", decision_rel,
                             "--self-review", "动作按判点略过，替代说明已存在")
    H.expect_equal(checked.position.get("phase"), "finish", "动作级 waived 的 Check phase")
    H.check(_conditions(action_case, task_id).get("C1_check_valid") is True,
            "动作级 waived + 替代来源应在 Check 后成立")
    with open(action_case.path("notes", "fallback.md"), "w", encoding="utf-8") as handle:
        handle.write("# 替代说明（内容被替换）\n")
    H.check(_conditions(action_case, task_id).get("C1_check_valid") is False,
            "动作级替代来源变化后旧 Check 必须失效")
    with open(action_case.path("notes", "fallback.md"), "w", encoding="utf-8") as handle:
        handle.write("# 替代说明\n")
    archived = H.archive(action_case, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "动作级 waived 的归档终态")

    # ---- 分支四：前序步骤 step_artifact 产物（不是 delivery 字面路径）----
    artifact_case = _bootstrap_ready_project(env, "f02b-step-artifact")
    artifact_definition = """# 两步工作流：前序步骤的 step_artifact 产物

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "artifact-out-step",
  "content_version": 1,
  "purpose": "s1 产出实例内 step_artifact，s2 按它验证",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "写用例说明", "task_kind": "ordinary",
     "goal": "在实例产物区写 cases.md，并补齐 0+0 用例",
     "outputs": [{"id": "cases", "kind": "step_artifact", "path": "cases.md",
                  "description": "实例内的用例说明", "required": true}],
     "acceptance": [{"id": "a1", "statement": "说明已落盘且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]},
    {"type": "task", "id": "s2", "title": "修复 add", "task_kind": "ordinary",
     "goal": "把 add 改成求和，按 s1 的实例产物验证",
     "inputs": [{"from": "step", "step": "s1", "output": "cases"}],
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "add 返回两数之和且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1、s2 均完成并归档"]
}
```
"""
    run_id = _create_run(artifact_case, "artifact-out-step", artifact_definition)
    artifact_rel = f".wf/workflow-runs/{run_id}/artifacts/s1/cases.md"

    def _write_artifact():
        _write_test(artifact_case, TEST_WITH_ZERO)
        target = artifact_case.path(artifact_rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("# 用例说明\n")

    first = _instance_step_to_archived(artifact_case, run_id, "写用例说明", "写 cases.md",
                                       ["tests/test_calc.py"], [], _write_artifact)
    H.archive(artifact_case, first, draft_name="s1-finish.json")
    with open(artifact_case.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    artifact_case.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    task_id = _instance_step_to_archived(
        artifact_case, run_id, "修复 add", "把 add 改成求和", ["src/calc.py"],
        [{"from": "step", "step": "s1", "output": "cases"}],
        lambda: _write_calc(artifact_case, CALC_OK))
    H.check(_conditions(artifact_case, task_id).get("C1_check_valid") is True,
            "前序 step_artifact 产物应在 Check 后成立")
    with open(artifact_case.path(artifact_rel), "w", encoding="utf-8") as handle:
        handle.write("# 用例说明（内容被替换）\n")
    H.check(_conditions(artifact_case, task_id).get("C1_check_valid") is False,
            "前序 step_artifact 产物变化后旧 Check 必须失效")
    refused = _archive_attempt(artifact_case, task_id, name="probe.json")
    H.check(refused.code == "WF_CHECK_STALE",
            f"前序 step_artifact 产物变化后归档必须被拒，实际 {refused.code}")
    with open(artifact_case.path(artifact_rel), "w", encoding="utf-8") as handle:
        handle.write("# 用例说明\n")
    archived = H.archive(artifact_case, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "step_artifact 分支的归档终态")
    return ("合法略过与实例产物：replacement/unused/动作级 waived 均不被误阻断；"
            "前序 step_artifact 产物进入输入身份并可失效/恢复")



ONE_STEP_DEFINITION = """# 单步工作流（无动作）

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "one-step",
  "content_version": 1,
  "purpose": "只有一个任务步骤、没有动作",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "修复 add", "task_kind": "ordinary",
     "goal": "把 add 改成求和",
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "add 返回两数之和且测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```
"""


def f03_artifact_ref_input_resolution(env):
    """F03：`artifact_ref` 输入按其真实引用结构解析（不是字符串路径）。

    0.0.76：definition validate / run create / approve / start 全部通过，`task-check` 却报
    WF_VERIFICATION_UNREADY（"declared as a path but has no value"，值其实是引用对象）；
    把创建输入改成字符串，run create 又拒绝。本场景锁住：合法 artifact_ref 能完成实际验证、
    进入输入身份，并与 `type=path` 指向同一文件时给出同一失效结果；字符串值被创建入口拒绝。
    """
    project = _bootstrap_ready_project(env, "f03")
    # 负例：artifact_ref 的创建输入写成字符串（形状不成立）必须在创建链上被拒
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", "artifact-flow.md"), "w",
              encoding="utf-8") as handle:
        handle.write(ARTIFACT_DEFINITION)
    project.wf("definition", "validate", "--id", "artifact-flow")
    bad_rel = ".wf/.runtime/drafts/run/bad-artifact.json"
    skeleton = project.wf("run", "create", "--creation-draft", "--id", "artifact-flow",
                          "--out", bad_rel)
    bad_path = project.path(skeleton.fact("written") or bad_rel)
    with open(bad_path, "r", encoding="utf-8") as handle:
        bad_creation = json.load(handle)
    bad_creation["inputs"]["spec_path"] = "tests/test_calc.py"
    with open(bad_path, "w", encoding="utf-8") as handle:
        json.dump(bad_creation, handle, ensure_ascii=False, indent=2)
    bad_auth_rel = ".wf/.runtime/drafts/run/bad-artifact-auth.json"
    auth_draft = project.wf("run", "create", "--authorization-draft",
                            "--creation", bad_rel, "--out", bad_auth_rel, expect=None)
    rejected = None
    if auth_draft.code not in ("WF_RECORD_INVALID", "WF_USAGE_INVALID"):
        auth_path = project.path(bad_auth_rel)
        with open(auth_path, "r", encoding="utf-8") as handle:
            auth_entries = json.load(handle)
        entries = auth_entries if isinstance(auth_entries, list) else [auth_entries]
        for entry in entries:
            for key, value in list(entry.items()):
                if isinstance(value, str) and value.startswith("TODO"):
                    entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
        with open(auth_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        rejected = project.wf("run", "create", "--creation", bad_rel,
                              "--authorization", bad_auth_rel, expect=None)
    else:
        rejected = auth_draft
    # 形状不成立的拒绝点是创建入口（`WF_SEMANTIC_DECISION`：人签过的创建输入不再成立，
    # 需要人重新确认；`problems` 直接点名该写什么）。要锁的是"被拒 + 说清怎么写"，
    # 不是某个码值的字面。
    H.check(rejected.code in ("WF_RECORD_INVALID", "WF_USAGE_INVALID", "WF_SEMANTIC_DECISION"),
            f"artifact_ref 写成字符串必须被拒，实际 {rejected.code}")
    H.check("artifact_ref" in json.dumps(rejected.facts, ensure_ascii=False),
            f"拒绝必须点名 artifact_ref 的形状：{rejected.text()[:500]}")
    H.check(bool(rejected.payload.get("exit")), "形状不成立时必须给可执行出口")

    # 负例：`text` 输入写成对象（形状不成立）同样在创建链上被拒。
    text_rel = ".wf/.runtime/drafts/run/bad-text.json"
    text_skeleton = project.wf("run", "create", "--creation-draft", "--id", "artifact-flow",
                               "--out", text_rel, "--force")
    text_path = project.path(text_skeleton.fact("written") or text_rel)
    with open(text_path, "r", encoding="utf-8") as handle:
        text_creation = json.load(handle)
    text_creation["inputs"] = {"spec_path": {"from": "project",
                                             "path": "tests/test_calc.py"},
                               "request": {"not": "a string"}}
    with open(text_path, "w", encoding="utf-8") as handle:
        json.dump(text_creation, handle, ensure_ascii=False, indent=2)
    text_auth_rel = ".wf/.runtime/drafts/run/bad-text-auth.json"
    text_auth = project.wf("run", "create", "--authorization-draft", "--creation", text_rel,
                           "--out", text_auth_rel, expect=None)
    text_rejected = text_auth
    if text_auth.code not in ("WF_RECORD_INVALID", "WF_USAGE_INVALID", "WF_SEMANTIC_DECISION"):
        auth_path = project.path(text_auth_rel)
        with open(auth_path, "r", encoding="utf-8") as handle:
            auth_entries = json.load(handle)
        entries = auth_entries if isinstance(auth_entries, list) else [auth_entries]
        for entry in entries:
            for key, value in list(entry.items()):
                if isinstance(value, str) and value.startswith("TODO"):
                    entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
        with open(auth_path, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
        text_rejected = project.wf("run", "create", "--creation", text_rel,
                                   "--authorization", text_auth_rel, expect=None)
    H.check("text input must be a string" in json.dumps(text_rejected.facts,
                                                        ensure_ascii=False),
            f"text 输入写成对象必须被拒并点名形状：{text_rejected.text()[:500]}")

    run_id = _create_run(project, "artifact-flow", ARTIFACT_DEFINITION,
                         inputs={"spec_path": {"from": "project",
                                               "path": "tests/test_calc.py"},
                                 "request": "注释补在文件顶部即可"})
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "给 calc 补注释", "在 src/calc.py 顶部补一行注释",
              ["src/calc.py"], [{"from": "input", "name": "spec_path"}])
    checked = _approve_start_check_archive(project, task_id,
                                           lambda: _write_calc(project, CALC_TOUCHED))
    H.expect_equal(checked.position.get("phase"), "finish", "artifact_ref 实例的 Check phase")
    _write_test(project, TEST_ZERO_FAILS)
    H.check(_conditions(project, task_id).get("C1_check_valid") is False,
            "artifact_ref → project 指向的文件变化后旧 Check 必须失效")
    _write_test(project, CALC_TEST)
    H.check(_conditions(project, task_id).get("C1_check_valid") is True,
            "恢复原字节后旧 Check 应重新成立")
    archived = H.archive(project, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "artifact_ref 实例归档终态")
    # `text` 输入在本链上被接受、不阻断（它不是本地文件，按设计不进
    # `verification_inputs_digest`）；形状不成立时由创建入口拒绝（见下方负例）。

    # 等价性：同一个文件用 type=path 描述，失效结果必须一致
    path_project = _bootstrap_ready_project(env, "f03-path")
    run_id = _create_run(path_project, "path-flow", PATH_INPUT_DEFINITION,
                         inputs={"spec_path": "tests/test_calc.py"})
    task_id, directory = _advance_to_task(path_project, run_id)
    _step_prd(path_project, directory, "给 calc 补注释", "在 src/calc.py 顶部补一行注释",
              ["src/calc.py"], [{"from": "input", "name": "spec_path"}])
    _approve_start_check_archive(path_project, task_id,
                                 lambda: _write_calc(path_project, CALC_TOUCHED))
    _write_test(path_project, TEST_ZERO_FAILS)
    H.check(_conditions(path_project, task_id).get("C1_check_valid") is False,
            "input → path 指向同一文件时同样必须让旧 Check 失效")
    _write_test(path_project, CALC_TEST)
    H.check(_conditions(path_project, task_id).get("C1_check_valid") is True,
            "input → path 恢复原字节后旧 Check 应重新成立")
    return "artifact_ref → project 可解析并进入输入身份；字符串值被拒；与 input → path 等效"


def f03b_artifact_ref_to_step(env):
    """F03B：`artifact_ref` 指向**前序步骤产物**（input → artifact_ref → step）。"""
    project = _bootstrap_ready_project(env, "f03b")
    run_id = _create_run(project, "artifact-step-flow", ARTIFACT_STEP_DEFINITION,
                         inputs={"cases_ref": {"from": "step", "step": "s1",
                                               "output": "cases"}})
    first = _instance_step_to_archived(
        project, run_id, "补齐测试用例", "在 tests 增加 0+0 用例",
        ["tests/test_calc.py"], [], lambda: _write_test(project, TEST_WITH_ZERO))
    H.archive(project, first, draft_name="s1-finish.json")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现（待修复）")
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "修复 add", "把 add 改成求和", ["src/calc.py"],
              [{"from": "input", "name": "cases_ref"}])
    checked = _approve_start_check_archive(project, task_id,
                                           lambda: _write_calc(project, CALC_OK))
    H.expect_equal(checked.position.get("phase"), "finish", "artifact_ref → step 的 Check phase")
    _write_test(project, TEST_ZERO_FAILS)
    H.check(_conditions(project, task_id).get("C1_check_valid") is False,
            "artifact_ref → step 解析到的文件变化后旧 Check 必须失效")
    _write_test(project, TEST_WITH_ZERO)
    H.check(_conditions(project, task_id).get("C1_check_valid") is True,
            "恢复原字节后旧 Check 应重新成立")
    archived = H.archive(project, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "artifact_ref → step 的归档终态")
    return "artifact_ref → step 可解析并进入输入身份，失效/恢复语义一致"


def _record_commit_hook(project):
    """只让**记录段**提交失败：业务提交照常落地（S16/M09 同法）。"""
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/'; then\n"
                     "  echo 'injected record-commit failure' >&2\n"
                     "  exit 1\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook


def f04_abandon_record_failure_recovery(env):
    """F04：异常归档（放弃）记录段提交失败后的恢复导航必须指向**原操作**。

    0.0.76：`task-abandon` 正确返回 `WF_PERSISTENCE_FAILED stage=abandon.record`，但
    `status`/`gate`/`ready`（任务与实例两轴）一律指向 `archive`，照做得到
    "finish decision required"；补齐提交后 `task-abandon` 成功，next 又要求 `run advance`
    记 satisfied，而 `advance` 立刻以 terminal=abnormal 拒绝。本场景锁住：两轴四视图同指
    `task-abandon`、`archive` 明确拒绝并给原操作出口、续做不需要重新决定、实例按终止/替换处置。
    """
    project = _bootstrap_ready_project(env, "f04")
    run_id = _create_instance(project)
    task_id = _instance_task_to_archived(project, run_id)

    rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft", "--out", rel)
    project.fill_draft(draft.fact("written") or rel, "放弃这一步", reason="改由别的方案做")
    # 逐项处置按 `--draft` 回显的骨架原样填写（`object` + `action=retain`）：
    # 0.0.76 的 retain 只认 `path` 键，照骨架写会被 WF_WORKSPACE_UNRESOLVED 挡住。
    disposition = _retain_disposition(draft)
    disposition_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disposition_rel, disposition)

    hook = _record_commit_hook(project)
    failed = project.wf("task-abandon", "--task", task_id, "--decision",
                        project.path(rel), "--disposition", disposition_rel,
                        expect="WF_PERSISTENCE_FAILED",
                        allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(failed.fact("stage"), "abandon.record", "异常归档记录段的阶段事实")

    views = {
        "status --task": project.wf("status", "--task", task_id),
        "status --task --short": project.wf("status", "--task", task_id, "--short"),
        "gate --task": project.wf("gate", "--due", "before_archive", "--task", task_id),
        "status --run": project.wf("status", "--run", run_id),
        "gate --run": project.wf("gate", "--due", "before_archive", "--run", run_id),
    }
    for label, view in views.items():
        H.check("task-abandon" in (view.next or ""),
                f"{label} 必须指向原操作 task-abandon 续做，实际 {view.next!r}")
        H.check("重入 `archive" not in (view.next or ""),
                f"{label} 不得把放弃的记录组送去 archive 续做：{view.next!r}")
    advance = project.wf("run", "advance", "--run", run_id,
                         expect=("WF_ACTION_INCOMPLETE", "WF_PERSISTENCE_FAILED"))
    H.check("task-abandon" in (advance.next or ""),
            f"记录组未入库时 advance 必须指回原操作，实际 {advance.next!r}")
    H.check("记录组未入库" in (advance.next or ""),
            f"advance 必须把'记录组未入库'作为可恢复事实给出：{advance.next!r}")
    H.check("run terminate" not in (advance.next or ""),
            f"记录组未入库时不得直接引导终止实例：{advance.next!r}")

    # 按视图指向的 archive 走：必须明确拒绝并给出原操作出口（不是 "finish decision required"）
    refused = project.wf("archive", "--task", task_id, expect="WF_BINDING_MISMATCH",
                         allow=("WF_BINDING_MISMATCH",))
    H.check("task-abandon" in json.dumps(refused.facts, ensure_ascii=False),
            f"archive 拒绝放弃的记录组时必须点名 task-abandon：{refused.text()[:500]}")

    os.remove(hook)
    # 新会话形态：只给任务 id，不带原决定文件（授权与逐项处置已在记录里）
    resumed = project.wf("task-abandon", "--task", task_id)
    H.expect_equal(resumed.facts.get("terminal"), "abnormal", "续做后的终态")
    H.check("记 satisfied 并推进" not in (resumed.next or ""),
            f"放弃后不得要求 run advance 记 satisfied（该步骤不会再满足）：{resumed.next!r}")
    H.check("run terminate" in (resumed.next or ""),
            f"放弃后应指向实例处置 run terminate：{resumed.next!r}")
    # 设计稿 §5.6、机制稿 §6.3：task-replace 的对象必须是**未归档**任务。放弃已把对象
    # 异常归档，因此它不是合法恢复方式（0.0.77 复现的 G05：next/预览推荐、正式执行被拒）。
    H.check("task-replace" not in (resumed.next or ""),
            f"已归档对象不得被推荐为 task-replace：{resumed.next!r}")

    after = project.wf("run", "advance", "--run", run_id,
                       expect=("WF_SEMANTIC_DECISION", "WF_ACTION_INCOMPLETE"))
    exits = json.dumps(after.facts.get("exits") or [], ensure_ascii=False)
    H.check("run terminate" in exits,
            f"实例必须给出终止出口，实际 {exits[:400]}")
    H.check("task-replace" not in exits,
            f"已归档对象不接受替换，出口不得推荐它：{exits[:400]}")

    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    H.expect_equal(preview.fact("mode"), "abnormal", "终止预览的模式")
    listed = {item.get("task_id"): item for item in preview.fact("tasks") or []
              if isinstance(item, dict)}
    H.check(task_id in listed, "终止预览应列出该实例的任务（人要看全貌）")
    H.expect_equal(listed[task_id].get("status"), "archived",
                   "终止预览必须如实给出该任务已终态")
    H.expect_equal(listed[task_id].get("terminal"), "abnormal", "终止预览里的任务终态")
    return "放弃记录段失败：两轴视图同指 task-abandon，archive 明确拒绝，续做后按实例终止处置"


def f05_pending_record_discovery(env):
    """F05：待提交（记录组未入库）的任务必须能被正常公开恢复路径发现。

    0.0.76：`status`/`status --short`/`status --deep`/`ready` 都不列出该任务，还提示
    "可以建新任务"；只有预先知道任务 id 才能恢复。本场景丢弃任务 id 与旧会话上下文，
    只凭项目根走公开发现入口，取得恢复对象并用**只带任务 id**的入口补齐记录组。
    """
    project = _bootstrap_ready_project(env, "f05")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    _write_calc(project, CALC_OK)
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")

    hook = _record_commit_hook(project)
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                        "--quote", "确认收工", "--source", "human:tester",
                        expect="WF_PERSISTENCE_FAILED", allow=("WF_PERSISTENCE_FAILED",))
    H.expect_equal(failed.fact("stage"), "archive.record", "记录段失败的阶段事实")
    H.check((failed.fact("committed") or {}).get("committed") is True,
            "业务提交应已落地（记录段才是失败段）")

    # ---- 丢弃任务 id 与旧上下文：只用项目根 + 公开发现入口 ----
    discovered = None
    for label, argv in (("status", ("status",)),
                        ("status --short", ("status", "--short")),
                        ("ready", ("ready",))):
        view = project.wf(*argv)
        text = json.dumps(view.facts, ensure_ascii=False)
        H.check(task_id in text,
                f"{label} 必须能发现待提交的记录组（0.0.76 的 F05）：{text[:600]}")
        records = view.facts.get("pending_records") or []
        H.check(records, f"{label} 必须给出 pending_records 事实")
        entry = records[0]
        H.check(entry.get("state") == "pending",
                f"{label} 的记录组状态应为 pending：{entry}")
        H.check((entry.get("resume") or {}).get("command"),
                f"{label} 必须给出可执行的续做命令：{entry}")
        H.check("archive" in (view.next or ""),
                f"{label} 的下一步必须指向续做归档，实际 {view.next!r}")
        discovered = entry
    H.check(discovered.get("terminal") == "normal", "待提交任务的终态事实")

    # 不因发现其他待恢复对象而阻断不相关的新任务
    fresh = project.wf("task-new", "--kind", "ordinary", "--title", "另一个不相关的任务")
    H.check(bool(fresh.fact("task_id")), "发现待恢复对象不应阻断新任务创建")

    os.remove(hook)
    # 新会话只拿到任务 id：不带原决定文件也要能续做记录组提交
    resumed = project.wf("archive", "--task", discovered["task"])
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "续做后记录组必须入库")
    H.check((resumed.facts.get("archive_persisted") or {}).get("resumed_commit") is True,
            "续做应走记录组补提交（不重复业务提交）")
    settled = project.wf("status")
    H.expect_equal(settled.facts.get("pending_records"), [],
                   "记录组入库后不应再被报成待提交")
    H.check("task-new" in (settled.next or "") or "选择对象" in (settled.next or ""),
            f"恢复完成后下一步回到正常选择对象，实际 {settled.next!r}")
    return "待提交任务可从 status/--short/ready 发现并用只带任务 id 的入口续做"


def m13_task_replan_flow(env):
    """M13：真正执行 `task-replan` → 改 PRD → 重新批准 → 重新开工 → 归档。"""
    project = _bootstrap_ready_project(env, "m13")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "calc: 引入错误实现")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    _write_calc(project, CALC_OK)
    first = project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")
    H.expect_equal(first.position.get("phase"), "finish", "首次 Check 后的 phase")

    # 实质规划变化：人的决定 → 回 Plan
    rel = f".wf/.runtime/drafts/{task_id}/replan.json"
    draft = project.wf("task-replan", "--task", task_id, "--draft", "--out", rel)
    project.fill_draft(draft.fact("written") or rel, "验收口径要覆盖浮点",
                       reason="需要把浮点行为纳入验收")
    replanned = project.wf("task-replan", "--task", task_id, "--decision", project.path(rel))
    H.expect_equal(replanned.position.get("phase"), "plan", "replan 后应回到 Plan")
    view = project.wf("status", "--task", task_id)
    H.expect_equal((view.facts.get("task") or {}).get("phase"), "plan",
                   "replan 之后任务应回到 Plan 阶段")
    H.check("task-approve" in (view.next or ""),
            f"replan 之后必须重新批准，实际 next={view.next!r}")
    # 旧 Check 在锚点意义上仍指向同一内容，但 plan 阶段不能拿它归档：归档要求 finish。
    blocked = project.wf("archive", "--task", task_id, expect=None)
    H.check(blocked.code != "WF_OK",
            f"replan 之后不得直接归档，实际 {blocked.code}")

    # 改 PRD：新增触碰路径与验收/验证
    new_block = H.plan_block(
        ["src/calc.py", "tests/test_calc.py"],
        [{"id": "a1", "statement": "add 返回两数之和且既有测试通过",
          "verification_ids": ["v1"]},
         {"id": "a2", "statement": "浮点入参同样按 a+b 计算",
          "verification_ids": ["v2"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
         {"id": "v2",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-c",
                                  "from src.calc import add; assert add(0.5, 0.25) == 0.75"]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        "修复 add 并覆盖浮点",
        "`add` 改为求和，并把浮点行为纳入验收。",
        "- `src/calc.py`\n- `tests/test_calc.py`",
        "改一行实现，补一条浮点用例。",
        "不改基线、不改 README。", new_block))
    reapproved = H.approve(project, task_id, draft_name="approve-2.json",
                           quote="批准扩大后的规划")
    H.check("task-start" in (reapproved.next or ""),
            f"重新批准后应指向重新开工，实际 {reapproved.next!r}")
    project.wf("task-start", "--task", task_id)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_ZERO)
    checked = project.wf("task-check", "--task", task_id, "--self-review",
                         "实现与浮点验收都已覆盖")
    H.expect_equal(checked.position.get("phase"), "finish", "重新开工后 Check 的 phase")
    delivered = list(checked.fact("object_paths") or [])
    H.check("tests/test_calc.py" in delivered,
            f"扩大后的触碰面应进入交付集合，实际 {delivered}")
    archived = H.archive(project, task_id, draft_name="finish-2.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "重新批准后的归档终态")
    committed = ((archived.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check("tests/test_calc.py" in committed,
            f"扩大后的路径应随交付提交，实际 {committed}")
    return "task-replan → 改 PRD → 重新批准 → 重新开工 → Check → 归档"


def m18_review_in_flight_recheck(env):
    """M18：审查已发起未判定时同内容复检，换操作上下文后继续原轮并归档。"""
    project = _bootstrap_ready_project(env, "m18")
    task_id, _directory = _complex_task(project, title="增加 sub 函数（审查在途）")
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    _, report_path = H.review_context(project, task_id, agent="reviewer-a",
                                      round_no=round_no)
    H.write_review_report(report_path, task_id, round_no, verdict="pass",
                          findings=SUGGESTION)
    project.wf("lint", "report", "--file", report_path, "--task", task_id)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))

    # 同内容复检：内容没变，不得要求新开一轮审查
    notes = H.review_notes(project, task_id, "同一内容复检", "a1 仍由 v1 全绿覆盖",
                           name="notes-recheck.json")
    rechecked = project.wf("task-check", "--task", task_id, "--review-notes", notes)
    H.expect_equal(rechecked.position.get("phase"), "finish", "同内容复检后的 phase")
    view = project.wf("status", "--task", task_id)
    scope = view.facts.get("repair_scope") or {}
    H.check(not any(str(item).startswith("WF_REVIEW") for item in (scope.get("blocking") or [])),
            f"同内容复检不应把在途审查报成失效：{scope.get('blocking')!r}")
    launches = scope.get("launches") or []
    H.check(launches and launches[-1].get("round") == int(round_no),
            f"同内容复检后应继续原轮（round={round_no}）：{launches}")

    # 换操作上下文：另一次进程 + 只带 --task（无会话绑定）继续原轮
    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    path = project.path(rel)
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["adopt"] = "all"
    data["verdict"] = "pass"
    for key in list(data.get("axes") or {}):
        data["axes"][key] = {"conclusion": "pass", "basis": "按材料与仓库复核",
                             "sources": ["main", "reviewer-a"]}
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    decided = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                         "--main-review", rel)
    H.check("wf-finish" in (decided.next or ""),
            f"原轮判定后应可收工，实际 {decided.next!r}")
    # A2（2026-12-21）：通过后再发起空新轮（尚未导入报告/主会话复核/判定）不使旧 pass 失效
    empty_launch = project.wf("review-launch", "--task", task_id,
                              "--implementation-cli", "dsh")
    H.check(int(empty_launch.fact("round") or 0) > int(round_no),
            f"空新轮应递增轮次：{empty_launch.fact('round')}")
    after_empty = project.wf("status", "--task", task_id)
    conclusion = ((after_empty.facts.get("repair_scope") or {}).get("conclusion") or {})
    H.check(conclusion.get("binding") is True,
            f"空新轮不应使旧 pass 失去绑定：{conclusion}")
    archived = H.archive(project, task_id, draft_name="finish.json")
    H.expect_equal(archived.facts.get("terminal"), "normal", "审查在途 + 复检后的归档终态")
    return "审查在途 → 同内容复检继续原轮 → 换上下文判定 → 空新轮不改旧 pass 绑定 → 归档"


# ------------------------------------------------- 完整多步骤业务工作流（§七.6）

TEST_WITH_SUB_ZERO = TEST_WITH_SUB.replace(
    "    def test_positive(self):\n        self.assertEqual(add(1, 2), 3)",
    "    def test_positive(self):\n        self.assertEqual(add(1, 2), 3)\n\n"
    "    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)")

TEST_WITH_SUB_ZERO_NEGATIVE = TEST_WITH_SUB_ZERO.replace(
    "        self.assertEqual(sub(3, 2), 1)",
    "        self.assertEqual(sub(3, 2), 1)\n\n"
    "    def test_negative(self):\n        self.assertEqual(sub(-1, -2), 1)")

# 第一次实施故意让上游用例失败（sub 写成求和），用来产生真实的 Check 失败。
# 注意：与修正版**长度不同**——同秒内写入同长度的同名文件会让 Python 认为 .pyc 仍有效
# （mtime 秒级 + size），于是验证读到旧字节；这是 Python 的行为，不是 wf 的判定。
CALC_SUB_WRONG = ("def add(a, b):\n    return a + b\n\n\n"
                  "def sub(a, b):\n    # 先按求和写错\n    return a + b\n")

SPEC_READ_ARGV = ["python3", "-c",
                  "import sys;sys.exit(0 if open('.wf/spec/index.md').read().strip() else 1)"]

M19_DEFINITION = """# 两步业务工作流：先补用例，再实现 sub 并接受审查

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "m19-flow",
  "content_version": 1,
  "purpose": "先补 add 的用例，再实现 sub 并按上游测试文件验收",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "补齐 add 用例", "task_kind": "ordinary",
     "goal": "在 tests/test_calc.py 增加 0+0 用例，并按 spec 索引核验",
     "outputs": [{"id": "cases", "kind": "delivery", "path": "tests/test_calc.py",
                  "description": "补齐后的测试文件", "required": true}],
     "acceptance": [{"id": "a1", "statement": "用例补齐、既有测试全绿且 spec 索引可读",
                     "verification_ids": ["v1", "v2"]}],
     "verifications": [
       {"id": "v1", "source": "current_plan", "consume_at": "check",
        "established_by": {"kind": "current_task"},
        "stored_in": {"kind": "task_plan", "verification_id": "v1"}},
       {"id": "v2", "source": "current_plan", "consume_at": "check",
        "established_by": {"kind": "current_task"},
        "stored_in": {"kind": "task_plan", "verification_id": "v2"}}]},
    {"type": "task", "id": "s2", "title": "实现 sub", "task_kind": "ordinary",
     "goal": "实现 sub 并让上游测试文件全绿",
     "inputs": [{"from": "step", "step": "s1", "output": "cases"}],
     "outputs": [],
     "acceptance": [{"id": "a1", "statement": "sub 返回差值且上游用例全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1、s2 均完成并归档，实例正常结束"]
}
```
"""


def m19_full_multi_step_workflow(env):
    """§七.6：一条完整的多步骤业务工作流。

    同一实例里同时具备：非空验证输入（s1 的 v2 读 `.wf/spec/index.md`）、真实上游产物
    （s2 的 `from: step` → s1 的 `delivery cases`）、复杂审查（s2 走 complex + 双轴 notes +
    外审轮）、验证失败修正（s2 第一次实施让上游用例失败 → Check 红 → 修 → 绿）、建议采纳
    （外审 suggestion → `--post-pass-adoption` 改测试并重检）、安全归档（两次归档 + 实例
    `run finish` 记录组提交）。
    """
    project = _bootstrap_ready_project(env, "m19")
    run_id = _create_run(project, "m19-flow", M19_DEFINITION)

    # ---- s1：补齐用例（含非空验证输入）----
    task1, directory1 = _advance_to_task(project, run_id)
    _step_prd(project, directory1, "补齐 add 用例",
              "在 tests 增加 0+0 用例，并按 spec 索引核验规则可读",
              ["tests/test_calc.py"], [],
              extra_verifications=[{"id": "v2",
                                    "invocation": {"kind": "argv", "argv": SPEC_READ_ARGV},
                                    "cwd": ".", "required": True, "consume_at": "check",
                                    "input_refs": [{"from": "project",
                                                    "path": ".wf/spec/index.md"}]}])
    checked1 = _approve_start_check_archive(project, task1,
                                            lambda: _write_test(project, TEST_WITH_ZERO))
    H.expect_equal(checked1.position.get("phase"), "finish", "s1 的 Check phase")
    archived1 = H.archive(project, task1, draft_name="s1-finish.json")
    H.expect_equal(archived1.facts.get("terminal"), "normal", "s1 归档终态")

    # ---- s2：复杂任务，输入引用 s1 的产物 ----
    task2, directory2 = _advance_to_task(project, run_id)
    _step_prd(project, directory2, "实现 sub",
              "实现 sub 并让上游测试文件全绿（本次按复杂任务走审查）",
              ["src/calc.py", "tests/test_calc.py"],
              [{"from": "step", "step": "s1", "output": "cases"}])
    # 复杂分级要求任务目录里有完整的 design.md / implement.md（产物先于草稿）
    for name, text in (("design.md", DESIGN), ("implement.md", IMPLEMENT)):
        with open(project.path(directory2, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    approved2 = H.approve(project, task2, draft_name="s2-approve.json",
                          quote="批准复杂分级与实施计划",
                          extra_args=("--complexity", "complex"))
    H.expect_equal(approved2.fact("complexity"), "complex", "s2 的复杂分级")
    project.wf("task-start", "--task", task2)

    # 第一次实施：用例已补，但 sub 写成求和 → 上游用例失败（真实红证据）
    _write_calc(project, CALC_SUB_WRONG)
    _write_test(project, TEST_WITH_SUB_ZERO)
    notes_fail = H.review_notes(project, task2, "先按猜的写一版", "v1 还没绿",
                                name="notes-fail.json")
    failed = project.wf("task-check", "--task", task2, "--review-notes", notes_fail,
                        expect="WF_CHECK_FAILED")
    H.expect_equal(failed.tier, "blocked", "Check 失败的档位")
    H.check(any(item.get("status") == "failed" for item in failed.fact("failed_commands") or []),
            "失败事实里没有失败命令")

    # 修正 → 绿
    _write_calc(project, CALC_WITH_SUB)
    notes_ok = H.review_notes(project, task2, "sub 用统一 a-b 实现，未改对外契约",
                              "a1 由 v1 在上游用例上全绿覆盖", name="notes-ok.json")
    passed = project.wf("task-check", "--task", task2, "--review-notes", notes_ok)
    H.expect_equal(passed.position.get("phase"), "finish", "修正后的 Check phase")

    # 复杂审查：外审 pass + 一条 suggestion
    H.authorize_export(project, task2)
    H.review_round(project, task2, findings=SUGGESTION)

    # 采纳建议：补 sub 的负数用例并重检（同一轮可多次采纳）
    _write_test(project, TEST_WITH_SUB_ZERO_NEGATIVE)
    notes_adopt = H.review_notes(project, task2, "采纳建议只补用例，未改契约",
                                 "a1 仍由 v1 覆盖", name="notes-adopt.json")
    adopt_rel = f".wf/.runtime/drafts/{task2}/adopt.json"
    with open(project.path(adopt_rel), "w", encoding="utf-8") as handle:
        json.dump({"round": 1, "finding_ids": ["f1"],
                   "basis": "按建议补 sub 的负数用例，重跑 Check 全绿"}, handle,
                  ensure_ascii=False)
    adopted = project.wf("task-check", "--task", task2, "--review-notes", notes_adopt,
                         "--post-pass-adoption", adopt_rel)
    H.check(adopted.fact("post_pass_adoption_skipped") is None,
            f"采纳被跳过：{adopted.fact('post_pass_adoption_skipped')!r}")
    H.expect_equal((adopted.fact("post_pass_adoption") or {}).get("finding_ids"), ["f1"],
                   "采纳记录应在 Check 回显里可见")
    H.check("wf-finish" in (adopted.next or ""),
            f"采纳后应指向收工，实际 {adopted.next!r}")

    # 安全归档：业务段 + 记录段都落地
    archived2 = H.archive(project, task2, draft_name="s2-finish.json")
    H.expect_equal(archived2.facts.get("terminal"), "normal", "s2 归档终态")
    H.check((archived2.facts.get("archive_persisted") or {}).get("persisted") is True,
            "s2 的记录组必须入库")
    committed = ((archived2.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check("src/calc.py" in committed and "tests/test_calc.py" in committed,
            f"两次归档应提交各自的交付路径，实际 {committed}")

    # 实例收尾：末步结案 → run finish（记录组提交）
    project.wf("run", "advance", "--run", run_id)
    closing = project.wf("status", "--run", run_id)
    H.check("run finish" in (closing.next or ""),
            f"末步结案后应指向 run finish，实际 {closing.next!r}")
    finish_draft = project.wf("run", "finish", "--run", run_id, "--draft")
    entry = dict(finish_draft.fact("decision_draft") or {})
    H.check(entry.get("object_digest"), "run finish --draft 未预填结案主决定")
    entry["source"] = "human:tester"
    entry["reason"] = "记录组与定义快照一并提交"
    finish_rel = f".wf/.runtime/drafts/run/{run_id}-finish.json"
    finish_path = project.path(finish_rel)
    os.makedirs(os.path.dirname(finish_path), exist_ok=True)
    with open(finish_path, "w", encoding="utf-8") as handle:
        json.dump([entry], handle, ensure_ascii=False)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", finish_rel)
    H.check(bool(finished.next), "run finish 没有给出下一步")
    ended = project.wf("status", "--run", run_id)
    H.expect_equal((ended.facts.get("run") or {}).get("terminal"), "normal", "实例结案终态")
    return ("多步骤实例：非空输入 + 上游产物 + 复杂审查 + 失败修正 + 采纳 + 安全归档 + 正常结案")


# --------------------------------------------------- 2026-12-13 G01–G06 / T01
#
# 这一批的共同纪律：框架回显（WF_OK / persisted / terminal / C1 / next 里的命令名）
# **不能单独**作为验收依据。每个场景在同一操作之后独立核对 Git HEAD、完整提交区间、
# 索引条目与工作树字节；恢复动作一律真实执行到终态。


def _git_lines(project, *args):
    done = project.git(*args)
    return [line for line in (done.stdout or "").splitlines() if line.strip()]


def _head_text(project, rel):
    done = project.git("show", f"HEAD:{rel}", check_ok=False)
    return done.stdout if done.returncode == 0 else None


def _porcelain(project, *paths):
    args = ["status", "--porcelain"]
    if paths:
        args += ["--", *paths]
    return _git_lines(project, *args)


def _record_porcelain(project):
    """记录面（任务记录 + 实例记录）的未提交差异。

    不含宿主部署的运行时文件，也不含定义源：异常终止按机制只闭合实例记录组
    （定义源是用户持久资产，随正常结束的记录组提交；终止不声称完整）。
    """
    return _porcelain(project, ".wf/tasks", ".wf/workflow-runs")


def _commits_since(project, base):
    """完整提交区间：每个提交的 sha、subject 与真实改动路径。"""
    out = []
    for sha in _git_lines(project, "rev-list", "--reverse", f"{base}..HEAD"):
        out.append({
            "sha": sha,
            "subject": project.git("show", "-s", "--format=%s", sha).stdout.strip(),
            "paths": _git_lines(project, "show", "--name-only", "--pretty=format:", sha),
        })
    return out


def _archived_record_rel(project, task_id):
    view = project.wf("status", "--task", task_id)
    directory = (view.facts.get("task") or {}).get("directory")
    H.check(directory, f"任务 {task_id} 的公开视图缺 directory")
    return directory


def _read_json(project, rel):
    with open(project.path(rel), "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(project, rel, payload):
    path = project.path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    return rel


def _manual_decision(project, task_id, choice="passed",
                     reason="对照 README.md 核对当前实现说明一致",
                     name="manual-decision.json"):
    """`task-check --decision-draft` 取骨架，人只填 choice/source/reason。

    摘要（content_digest / inputs_digest / plan_version / object_digest）一律来自入口回显。
    """
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    project.wf("task-check", "--task", task_id, "--decision-draft", "--out", rel, "--force")
    data = _read_json(project, rel)
    entries = data if isinstance(data, list) else [data]
    H.check(entries, "task-check --decision-draft 没有给出条目")
    for entry in entries:
        H.check(isinstance(entry, dict), f"决定骨架条目不是对象：{entry!r}")
        entry["choice"] = choice
        entry["source"] = "human:tester"
        entry["reason"] = reason
    return _write_json(project, rel, entries)


def _terminate_plan(project, run_id, task_ids, choice="放弃", name="terminate.json"):
    rel = f".wf/.runtime/drafts/run/{run_id}-{name}"
    plan = [{"object": task_id,
             "decision_ref": {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
                              "subject": f"{choice} {task_id}", "task": task_id, "choice": choice,
                              "object_digest": "",
                              "reason": "终止该实例并放弃这一步"},
             "reason": "终止该实例并放弃这一步"} for task_id in task_ids]
    return _write_json(project, rel, plan)


def _run_commit_decision(project, run_id, reason, name="terminate-commit.json"):
    records = project.wf("run", "finish", "--run", run_id, "--draft").fact("records") or []
    H.check(records, "run finish --draft 未列出实例记录组")
    rel = f".wf/.runtime/drafts/run/{run_id}-{name}"
    return _write_json(project, rel, [{
        "source": "human:tester", "at": "2026-12-13T00:00:00Z",
        "subject": list(records), "choice": "commit", "reason": reason,
        "object_digest": f"run:{run_id}"}])


TERMINATE_TWO_STEP_DEFINITION = """# 两步顺序工作流

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "terminate-two-step",
  "content_version": 1,
  "purpose": "两个普通任务步骤，用于终止/中断组合验收",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {
      "type": "task", "id": "s1", "title": "第一步：补说明注释", "task_kind": "ordinary",
      "goal": "在 src/calc.py 顶部补一行说明注释，不改行为",
      "acceptance": [{"id": "a1", "statement": "注释已添加且既有测试通过", "verification_ids": ["v1"]}],
      "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                         "established_by": {"kind": "current_task"},
                         "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]
    },
    {
      "type": "task", "id": "s2", "title": "第二步：再补一行说明", "task_kind": "ordinary",
      "goal": "在 src/calc.py 再补一行说明注释，不改行为",
      "acceptance": [{"id": "a1", "statement": "第二行注释已添加且既有测试通过", "verification_ids": ["v1"]}],
      "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                         "established_by": {"kind": "current_task"},
                         "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]
    }
  ],
  "completion": ["s1、s2 完成并归档"]
}
```
"""


def _create_two_step_run(project):
    return _create_run(project, "terminate-two-step", TERMINATE_TWO_STEP_DEFINITION)


def _cursor_task_id(project, run_id):
    view = project.wf("status", "--run", run_id)
    task_id = (view.facts.get("run") or {}).get("cursor", {}).get("task_id")
    H.check(task_id, "实例游标没有指向任务")
    return task_id


def _instance_task_prd(project, task_id, title, goal, touch_paths=("src/calc.py",)):
    view = project.wf("status", "--task", task_id)
    directory = (view.facts.get("task") or {}).get("directory")
    H.check(directory, "任务视图缺 directory")
    _step_prd(project, directory, title, goal, list(touch_paths), [])
    return directory


def _approve_start_check(project, task_id, title, implement):
    H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
    project.wf("task-start", "--task", task_id)
    implement()
    checked = project.wf("task-check", "--task", task_id, "--self-review", "按本步目标实施")
    H.expect_equal(checked.position.get("phase"), "finish", f"{title} 的 Check phase")
    return checked


def _archive_decision(project, task_id, quote="确认收工"):
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    return project.fill_draft(draft.fact("written") or rel, quote)


def g01_terminate_child_record_failure(env):
    """G01：run terminate 内部放弃子任务失败后，父实例不得声称完成。

    0.0.77：首次 terminate 在 `abandon.record` 失败；重新 terminate 并授权后返回
    `WF_OK/persisted=true`，但 T 的 task.json/prd.md 仍只在索引里、不在 HEAD，
    `status.pending_records` 仍包含 T，task-abandon 被 "instance is being closed" 冻结。
    本场景要求：父操作完成条件包含子任务记录的真实后置条件；记录不可核实时不猜完成；
    连续两次失败后仍有合法恢复路径；0.0.77 产生的"终态已落、子记录未闭合"存量状态可收口。
    """
    project = _bootstrap_ready_project(env, "g01")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item.get("task_id") for item in preview.fact("tasks") or []
              if isinstance(item, dict)]
    H.check(task_id in listed, f"终止预览应列出在途任务：{listed}")

    plan_rel = _terminate_plan(project, run_id, [task_id])
    commit_rel = _run_commit_decision(project, run_id, "终止记录组与定义快照一并提交")
    hook = _record_commit_hook(project)
    try:
        first = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
        H.expect_equal(first.fact("stage"), "abandon.record", "子任务放弃记录段的阶段事实")
        record_rel = _archived_record_rel(project, task_id)
        H.check(_head_text(project, f"{record_rel}/task.json") is None,
                "记录段失败时子任务记录不应已在 HEAD")
        # 连续第二次：提交条件仍未恢复。父实例可以落终态，但**只要它声称持久化，
        # 子任务记录就必须真实在 HEAD**；否则就是"父完成、子未闭合"的错误完成。
        second = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                            "--decision", commit_rel, expect=None)
        if second.code == "WF_OK":
            H.expect_equal(second.fact("persisted"), True,
                           "第二次 terminate 若返回成功，persisted 必须为 true")
            H.check(_head_text(project, f"{record_rel}/task.json") is not None,
                    "父实例声称已完成时子任务记录必须在 HEAD（0.0.77 的错误完成）")
        else:
            H.check(second.code == "WF_PERSISTENCE_FAILED",
                    f"连续失败只能停在持久化失败：{second.code} {second.text()[:600]}")
            H.check(second.fact("stage") in ("abandon.record", "terminate.child_record"),
                    f"连续失败应如实停在子记录段：{second.text()[:600]}")
            H.check(_head_text(project, f"{record_rel}/task.json") is None,
                    "连续失败后子任务记录仍不应在 HEAD")
    finally:
        os.remove(hook)

    # 公开发现入口必须能发现未闭合的记录组，并给出可执行的原操作续做入口。
    task_view = project.wf("status", "--task", task_id)
    H.check("task-abandon" in (task_view.next or ""),
            f"status --task 应指向原操作 task-abandon，实际 {task_view.next!r}")
    run_view = project.wf("status", "--run", run_id)
    H.check("task-abandon" in (run_view.next or ""),
            f"status --run 应指向原操作 task-abandon，实际 {run_view.next!r}")
    ready = project.wf("ready")
    H.check(task_id in json.dumps(ready.facts, ensure_ascii=False),
            f"ready 必须能发现未闭合的记录组：{json.dumps(ready.facts, ensure_ascii=False)[:800]}")

    # 真实执行框架推荐的恢复动作（只带任务 id，不带原决定文件）
    resumed = project.wf("task-abandon", "--task", task_id)
    H.expect_equal(resumed.facts.get("terminal"), "abnormal", "续做后的任务终态")
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "续做后子任务记录必须进入 HEAD")
    H.check(_porcelain(project, record_rel) == [],
            f"续做后子任务记录目录不应再有未提交差异：{_porcelain(project, record_rel)}")

    # 按既有原计划重新进入 terminate：父实例记录组入库，完成条件覆盖子记录。
    terminated = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                            "--decision", commit_rel)
    H.expect_equal(terminated.fact("terminal"), "abnormal", "实例终态")
    H.expect_equal(terminated.fact("persisted"), True,
                   "父操作 persisted 必须包含子任务记录的真实后置条件")
    run_record = f".wf/workflow-runs/{run_id}.json"
    H.check(_head_text(project, run_record) is not None, "实例记录必须进入 HEAD")
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "任务记录必须仍在 HEAD")
    H.check(_record_porcelain(project) == [],
            f"实例与任务记录闭合后记录面应干净：{_record_porcelain(project)}")
    settled = project.wf("status")
    H.expect_equal(settled.facts.get("pending_records"), [], "不应再有 pending_records")

    # 再次 terminate：已完成，不重复提交。
    before = project.git("rev-parse", "HEAD").stdout.strip()
    again = project.wf("run", "terminate", "--run", run_id)
    H.expect_equal(again.code, "WF_OK", "已完成的终止重入")
    H.check("已完成" in (again.next or ""),
            f"已完成的终止重入应明确说明已完成，实际 {again.next!r}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before,
                   "重入不得产生新提交")

    # 正对照：无故障终止一次完成，子记录与父记录同时入库。
    control = _bootstrap_ready_project(env, "g01-control")
    control_run = _create_instance(control)
    control.wf("run", "advance", "--run", control_run)
    control_task = _cursor_task_id(control, control_run)
    control_plan = _terminate_plan(control, control_run, [control_task], name="control.json")
    control_commit = _run_commit_decision(control, control_run, "终止记录组",
                                          name="control-commit.json")
    control_done = control.wf("run", "terminate", "--run", control_run,
                              "--plan", control_plan, "--decision", control_commit)
    H.expect_equal(control_done.fact("persisted"), True, "无故障终止应一次持久化")
    control_record = _archived_record_rel(control, control_task)
    H.check(_head_text(control, f"{control_record}/task.json") is not None,
            "无故障终止后子任务记录必须在 HEAD")
    H.expect_equal(control.wf("status").facts.get("pending_records"), [],
                   "无故障终止后不应有 pending_records")

    # 空实例（一步未展开）：合法计划是空数组，终止同样必须真实持久化。
    empty = _bootstrap_ready_project(env, "g01-empty")
    empty_run = _create_instance(empty)
    empty_plan = _terminate_plan(empty, empty_run, [], name="empty.json")
    empty_commit = _run_commit_decision(empty, empty_run, "空实例终止记录组",
                                        name="empty-commit.json")
    empty_done = empty.wf("run", "terminate", "--run", empty_run,
                          "--plan", empty_plan, "--decision", empty_commit)
    H.expect_equal(empty_done.fact("terminal"), "abnormal", "空实例终止终态")
    H.expect_equal(empty_done.fact("persisted"), True, "空实例终止必须持久化")
    H.check(_head_text(empty, f".wf/workflow-runs/{empty_run}.json") is not None,
            "空实例记录必须在 HEAD")

    # 多任务实例中途失败：已正常归档的 s1 不被重复处置，s2 的记录段失败后可恢复。
    multi = _bootstrap_ready_project(env, "g01-multi")
    multi_run = _create_two_step_run(multi)
    first_task = _advance_to_task(multi, multi_run)[0]
    _instance_task_prd(multi, first_task, "第一步：补说明注释",
                       "在 `src/calc.py` 顶部补一行说明注释，不改行为。")
    _approve_start_check(multi, first_task, "第一步",
                         lambda: open(multi.path("src", "calc.py"), "w",
                                      encoding="utf-8").write(CALC_TOUCHED))
    first_archived = H.archive(multi, first_task)
    H.expect_equal(first_archived.facts.get("terminal"), "normal", "第一步归档")
    multi.wf("run", "advance", "--run", multi_run)
    second_task = _cursor_task_id(multi, multi_run)
    H.check(second_task != first_task, "第二步应生成新的任务")
    multi_plan = _terminate_plan(multi, multi_run, [first_task, second_task],
                                 name="multi.json")
    multi_commit = _run_commit_decision(multi, multi_run, "多任务终止记录组",
                                        name="multi-commit.json")
    hook = _record_commit_hook(multi)
    try:
        multi_failed = multi.wf("run", "terminate", "--run", multi_run,
                                "--plan", multi_plan, "--decision", multi_commit,
                                expect="WF_PERSISTENCE_FAILED",
                                allow=("WF_PERSISTENCE_FAILED",))
        H.check(multi_failed.fact("stage") in ("abandon.record", "terminate.child_record"),
                f"多任务失败应停在子记录段：{multi_failed.text()[:600]}")
    finally:
        os.remove(hook)
    second_record = _archived_record_rel(multi, second_task)
    H.check(_head_text(multi, f"{second_record}/task.json") is None,
            "多任务失败后 s2 记录不应已在 HEAD")
    multi_done = multi.wf("run", "terminate", "--run", multi_run,
                          "--plan", multi_plan, "--decision", multi_commit)
    H.expect_equal(multi_done.fact("persisted"), True, "多任务终止恢复后必须持久化")
    H.check(_head_text(multi, f"{second_record}/task.json") is not None,
            "恢复后 s2 记录必须在 HEAD")
    H.check(_record_porcelain(multi) == [],
            f"多任务恢复后记录面应干净：{_record_porcelain(multi)}")
    H.expect_equal(multi.wf("status").facts.get("pending_records"), [],
                   "多任务恢复后不应有 pending_records")
    return "父实例完成条件覆盖子任务记录；连续失败后可恢复；空实例与多任务终止真实闭合"



def g03_manual_decision_input_binding(env):
    """G03：manual 验证的决定必须绑定它声明的输入；输入变化后旧决定不能重新证明通过。

    0.0.77：README.md 变化/删除后旧 Check 失效（C1=false），但原封不动重放最初的人工决定
    仍能 WF_OK/acceptance=passed，C 中甚至同时给出 verification_inputs.missing=["README.md"]。
    """
    block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "实现说明与 README 一致", "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "manual", "criterion": "对照 README.md 核对当前实现说明"},
          "cwd": ".", "input_refs": [{"from": "project", "path": "README.md"}],
          "required": True, "consume_at": "check"}])
    prd_text = H.prd("实现说明与 README 一致",
                     "修正 `src/calc.py` 的求和实现，并让 README 的实现说明与之一致。",
                     "- `src/calc.py`",
                     "只改一行实现；README 是人工核对的输入，不随本次交付提交。",
                     "不改测试、不改基线。", block)

    def _start_case(name):
        project = _bootstrap_ready_project(env, name)
        created = project.wf("task-new", "--kind", "ordinary", "--title", "实现说明与 README 一致")
        task_id = created.fact("task_id")
        H.write_prd(project, created, prd_text)
        H.approve(project, task_id)
        project.wf("task-start", "--task", task_id)
        with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
            handle.write(CALC_TOUCHED)
        decision_rel = _manual_decision(project, task_id)
        first = project.wf("task-check", "--task", task_id, "--decision", decision_rel,
                           "--self-review", "对照 README 核对实现说明")
        H.expect_equal(first.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                       "passed", "首次人工验收结论")
        return project, task_id, decision_rel

    def _replay(project, task_id, decision_rel, expect):
        return project.wf("task-check", "--task", task_id, "--decision", decision_rel,
                          "--self-review", "对照 README 核对实现说明",
                          expect=expect, allow=(expect,))

    def _assert_failed(failed, label):
        H.expect_equal(failed.code, "WF_CHECK_FAILED", f"{label}：旧决定必须不能重新证明通过")
        commands = failed.fact("failed_commands") or []
        H.check(any(item.get("stale_inputs") or item.get("input_problems")
                    for item in commands),
                f"{label}：失败事实必须点名输入身份/可用性问题：{commands}")
        exits = json.dumps(failed.facts, ensure_ascii=False)
        has_fix = any(problem.get("fix")
                      for item in commands
                      for problem in (item.get("input_problems") or [])
                      if isinstance(problem, dict))
        H.check("decision-draft" in exits or has_fix,
                f"{label}：必须给重出决定骨架或恢复输入的出口：{exits[:800]}")

    # A：输入完全不变 → 合法复用
    project, task_id, decision_rel = _start_case("g03-a")
    same = _replay(project, task_id, decision_rel, "WF_OK")
    H.expect_equal(same.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "输入不变时旧决定可合法复用")

    # B：只改 README 实质内容 → 旧决定失效；新决定可完成
    project, task_id, decision_rel = _start_case("g03-b")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# demo project\n\nadd(a, b) 返回两数之积。\n")
    stale = project.wf("status", "--task", task_id)
    H.check(((stale.facts.get("repair_scope") or {}).get("conditions") or {})
            .get("C1_check_valid") is False,
            "README 变化后旧 Check 必须失效")
    _assert_failed(_replay(project, task_id, decision_rel, "WF_CHECK_FAILED"), "B")
    fresh = _manual_decision(project, task_id, name="manual-new.json")
    passed = project.wf("task-check", "--task", task_id, "--decision", fresh,
                        "--self-review", "按新 README 复核实现说明")
    H.expect_equal(passed.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "基于新输入的人工新决定应能通过")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "新决定后的归档")

    # C：删除必要输入 → 旧决定与新决定都不能证明通过；恢复输入后可完成
    project, task_id, decision_rel = _start_case("g03-c")
    os.remove(project.path("README.md"))
    failed = _replay(project, task_id, decision_rel, "WF_CHECK_FAILED")
    _assert_failed(failed, "C")
    H.check(any("README.md" in json.dumps(item, ensure_ascii=False)
                for item in (failed.fact("failed_commands") or [])),
            f"C：必须点名缺失的声明输入：{failed.fact('failed_commands')}")
    H.check("README.md" in json.dumps(failed.facts.get("verification_inputs") or {},
                                      ensure_ascii=False),
            "C：verification_inputs.missing 必须包含 README.md")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# demo project\n\nadd(a, b) 返回两数之和。\n")
    restored = _manual_decision(project, task_id, name="manual-restored.json")
    passed = project.wf("task-check", "--task", task_id, "--decision", restored,
                        "--self-review", "输入恢复后复核实现说明")
    H.expect_equal(passed.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "输入恢复后新决定应能通过")

    # D：无关文件变化 → 不要求所有人工验证重复确认
    project, task_id, decision_rel = _start_case("g03-d")
    os.makedirs(project.path("docs"), exist_ok=True)
    with open(project.path("docs", "unrelated.md"), "w", encoding="utf-8") as handle:
        handle.write("# 无关文档\n")
    project.git("add", "docs/unrelated.md")
    project.git("commit", "-qm", "docs: 无关文档")
    with open(project.path("docs", "unrelated.md"), "w", encoding="utf-8") as handle:
        handle.write("# 无关文档（又改了一版）\n")
    same = _replay(project, task_id, decision_rel, "WF_OK")
    H.expect_equal(same.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "无关文件变化不得让该人工验证重复确认")

    # E：人基于新输入重新给出决定 → 正常完成
    project, task_id, decision_rel = _start_case("g03-e")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# demo project\n\nadd(a, b) 返回两数之和（含负数）。\n")
    fresh = _manual_decision(project, task_id, name="manual-e.json",
                            reason="按更新后的 README 复核：说明与实现一致")
    passed = project.wf("task-check", "--task", task_id, "--decision", fresh,
                        "--self-review", "按更新后的 README 复核")
    H.expect_equal(passed.facts.get("acceptance_results", [{}])[0].get("conclusion"),
                   "passed", "基于新输入的新决定应能通过")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "E 的归档终态")
    H.check((archived.facts.get("archive_persisted") or {}).get("persisted") is True,
            "E 的归档记录必须持久化")
    return "manual 决定绑定声明输入：不变可复用、变化/缺失不可重放、无关变化不误伤、新决定可完成"


def _staged_other(project):
    with open(project.path("other.txt"), "w", encoding="utf-8") as handle:
        handle.write("unrelated staged work\n")
    project.git("add", "other.txt")


def _archive_with_decision(project, task_id, expect, name="finish.json"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    return project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester",
                      expect=expect, allow=(expect,))


def g05_archived_task_not_replace_candidate(env):
    """G05：已异常归档的任务不得被 next/预览推荐为 task-replace。

    设计稿 §5.6、机制稿 §6.3：task-replace 的对象必须是未归档任务。0.0.77 的
    `task-abandon` 出口、`status --run`/`gate --run` 与 `run advance` 都推荐 task-replace，
    而 `task-replace --preview` 返回 WF_OK、正式执行却报 WF_BINDING_MISMATCH。
    """
    project = _bootstrap_ready_project(env, "g05")
    run_id = _create_instance(project)
    task_id = _instance_task_to_archived(project, run_id)
    rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft", "--out", rel)
    project.fill_draft(draft.fact("written") or rel, "放弃这一步", reason="改由别的方案做")
    disposition = _retain_disposition(draft)
    disposition_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disposition_rel, disposition)
    abandoned = project.wf("task-abandon", "--task", task_id,
                           "--decision", project.path(rel),
                           "--disposition", disposition_rel)
    H.expect_equal(abandoned.facts.get("terminal"), "abnormal", "放弃后的终态")
    H.check("task-replace" not in (abandoned.next or ""),
            f"已归档对象不能把 task-replace 当恢复方式：{abandoned.next!r}")

    approved_digest = _read_json(
        project, f".wf/.runtime/drafts/{task_id}/approve.json")[0].get("object_digest")
    H.check(approved_digest, "批准草稿未回显 object_digest")
    replace_rel = f".wf/.runtime/drafts/{task_id}/replace.json"
    _write_json(project, replace_rel, [{
        "source": "human:tester", "at": "2026-12-13T00:00:00Z",
        "subject": f"替换 {task_id}", "task": task_id, "choice": "replace",
        "object_digest": approved_digest,
        "touch_paths": ["src/calc.py"],
        "reason": "人以为可以替换已归档任务"}])
    preview = project.wf("task-replace", "--task", task_id,
                         "--decision", replace_rel, "--preview",
                         expect="WF_BINDING_MISMATCH", allow=("WF_BINDING_MISMATCH",))
    H.expect_equal(preview.code, "WF_BINDING_MISMATCH",
                   "预览必须与正式执行共用适用性判定（已归档对象不接受替换）")

    for label, argv in (("status --task", ("status", "--task", task_id)),
                        ("status --run", ("status", "--run", run_id)),
                        ("gate --run", ("gate", "--due", "before_archive", "--run", run_id)),
                        ("gate --task", ("gate", "--due", "before_archive", "--task", task_id))):
        view = project.wf(*argv)
        H.check("task-replace" not in (view.next or ""),
                f"{label} 不得把 task-replace 推荐为合法恢复方式：{view.next!r}")
    advance = project.wf("run", "advance", "--run", run_id,
                         expect=("WF_SEMANTIC_DECISION", "WF_ACTION_INCOMPLETE"),
                         allow=("WF_SEMANTIC_DECISION", "WF_ACTION_INCOMPLETE"))
    exits = json.dumps(advance.facts.get("exits") or [], ensure_ascii=False)
    H.check("task-replace" not in exits,
            f"run advance 的出口不得推荐已归档对象不接受的 task-replace：{exits}")
    H.check("run terminate" in exits,
            f"run advance 必须保留真实的 run terminate 出口：{exits}")

    # 合法的 run terminate 必须真实执行到实例与关联任务均完整持久化
    plan_rel = _terminate_plan(project, run_id, [task_id], name="g05-terminate.json")
    commit_rel = _run_commit_decision(project, run_id, "终止记录组", name="g05-commit.json")
    terminated = project.wf("run", "terminate", "--run", run_id,
                            "--plan", plan_rel, "--decision", commit_rel)
    H.expect_equal(terminated.fact("terminal"), "abnormal", "实例终态")
    H.expect_equal(terminated.fact("persisted"), True, "终止必须真实持久化")
    record_rel = _archived_record_rel(project, task_id)
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "任务记录必须在 HEAD")
    H.check(_head_text(project, f".wf/workflow-runs/{run_id}.json") is not None,
            "实例记录必须在 HEAD")
    H.check(_record_porcelain(project) == [],
            f"终止完成后记录面应干净：{_record_porcelain(project)}")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "终止完成后不应有 pending_records")
    return "已归档对象不再被推荐/预览为 task-replace；run terminate 真实执行到完整持久化"


def g06_shallow_history_not_false_pending(env):
    """G06：历史不可核实不得被误判成"明确未提交、需要重新归档"。

    0.0.77：浅克隆里任务记录已在 HEAD，但 `action.head_before` 下界不可达 → status/gate
    认为 record_pending 并指向 archive；执行 archive 返回 WF_PERSISTENCE_FAILED，
    再次 status 仍指向同一无效操作。机制稿 §5.3/§5.4：能证明已持久化 / 能证明未提交 /
    不可核实必须分开表达。
    """
    project = _bootstrap_ready_project(env, "g06")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改一行注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正")
    archived = H.archive(project, task_id)
    H.check((archived.facts.get("archive_persisted") or {}).get("persisted") is True,
            "源项目归档记录必须已持久化")

    clone = project.path("..", "g06-clone")
    done = project.run_tool(["git", "clone", "--depth", "1", "file://" + project.root, clone])
    H.check(done.returncode == 0, f"浅克隆失败：{done.stderr}")
    # 克隆里的运行时必须与被测部署模式一致：否则对照组会拿源码树跑浅克隆，
    # 把"发行树是否仍有该缺陷"测成假绿。
    shallow = H.Project(clone, deploy=env.deploy)
    H._deploy(shallow)
    H.expect_equal(shallow.git("rev-list", "--count", "HEAD").stdout.strip(), "1",
                   "浅克隆必须只有一条历史")
    H.check(shallow.git("cat-file", "-e", "HEAD~1", check_ok=False).returncode != 0,
            "浅克隆里下界提交必须不可达")
    H.check(_head_text(shallow, f"{_archived_record_rel(shallow, task_id)}/task.json") is not None,
            "浅克隆 HEAD 必须含任务记录")

    view = shallow.wf("status", "--task", task_id)
    H.check("archive" not in (view.next or ""),
            f"记录已在 HEAD 时不得要求重新归档：{view.next!r}")
    gate = shallow.wf("gate", "--due", "before_archive", "--task", task_id)
    H.check("记录组尚未入库" not in (gate.next or ""),
            f"记录已在 HEAD 时 gate 不得报待提交：{gate.next!r}")
    resumed = shallow.wf("archive", "--task", task_id)
    H.expect_equal(resumed.code, "WF_OK", "记录已在 HEAD 时 archive 不得报持久化失败")
    H.check((resumed.facts.get("archive_persisted") or {}).get("persisted") is True,
            "浅克隆里也必须能证明记录已持久化")
    H.expect_equal(shallow.wf("status").facts.get("pending_records"), [],
                   "浅克隆不应把已入库记录报成待提交")

    # 对照：完整历史的副本结论一致（不得因浅克隆而改变语义）
    full = project.path("..", "g06-full")
    done = project.run_tool(["git", "clone", "file://" + project.root, full])
    H.check(done.returncode == 0, f"完整克隆失败：{done.stderr}")
    complete = H.Project(full, deploy=env.deploy)
    H._deploy(complete)
    full_view = complete.wf("status", "--task", task_id)
    H.check("archive" not in (full_view.next or ""),
            f"完整历史副本同样不得要求重新归档：{full_view.next!r}")
    return "浅克隆中已入库记录被证明为已持久化，不再误报待提交"


# ------------------------------------------- H 系列：实际开发可用性结构性复现


def _collision_hook(project, task_id):
    """业务提交之后、目录移动之前制造目标目录冲突（模拟"归档移动前中断"）。

    `archive` 的固定步骤是 preflight → commit_business → 写终态 → move：`post-commit`
    正好落在"业务已入库、目录尚未移动、记录尚未提交"的窗口里。
    """
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     f"dir=$(ls -d .wf/tasks/*{task_id}* 2>/dev/null | head -1)\n"
                     "if [ -n \"$dir\" ]; then\n"
                     "  mkdir -p \".wf/tasks/archive/$(date -u +%Y-%m)/$(basename \"$dir\")\"\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _collision_dirs(project, task_id):
    base = project.path(".wf", "tasks", "archive")
    found = []
    if not os.path.isdir(base):
        return found
    for month in sorted(os.listdir(base)):
        month_dir = os.path.join(base, month)
        if not os.path.isdir(month_dir):
            continue
        for name in sorted(os.listdir(month_dir)):
            if task_id in name:
                found.append(os.path.join(month_dir, name))
    return found


def _archive_draft_decision(project, task_id, quote="确认收工", name="finish.json"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    return project.fill_draft(draft.fact("written") or rel, quote)


def h01_archive_premove_interruption(env):
    """H01：普通任务归档在"业务已提交、目录未移动"处中断后必须能续做。

    0.0.78：`archive` 因目标目录冲突停在 move 之前（业务提交已落地、终态已写、记录仍在
    活动根），重入 `status`/`gate`/`archive --task` 一律报 `WF_HISTORY_UNRESOLVED`，
    记录永远补不进去。机制稿 §5.3：合法原始归档动作的中断要能补完剩余目录移动与记录提交。
    """
    project = _bootstrap_ready_project(env, "h01")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "补一行说明注释")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "只加注释，测试全绿")
    decision = _archive_draft_decision(project, task_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()

    hook = _collision_hook(project, task_id)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester",
                           expect="WF_TARGET_COLLISION",
                           allow=("WF_TARGET_COLLISION",))
        H.expect_equal(first.code, "WF_TARGET_COLLISION", "移动前中断的原因码")
    finally:
        os.remove(hook)
    # 现场核对：业务提交已落地，记录仍在活动根（目录未移动），记录未入库。
    business = [item for item in _commits_since(project, base)
                if "src/calc.py" in item["paths"]]
    H.expect_equal(len(business), 1, "中断前业务提交应恰好一次")
    active_dir = _archived_record_rel(project, task_id)
    H.check(not active_dir.startswith(".wf/tasks/archive/"),
            f"移动前中断时记录应仍在活动根，实际 {active_dir}")
    H.check(_head_text(project, f"{active_dir}/task.json") is None,
            "移动前中断时记录不应已在 HEAD")

    # 解除故障：移除冲突目录（业务提交不重复、不重放）。
    for path in _collision_dirs(project, task_id):
        os.rmdir(path)

    # 三个公开只读入口必须给出**同一个可执行**恢复动作（不是 WF_HISTORY_UNRESOLVED）。
    status = project.wf("status", "--task", task_id)
    H.check("archive" in (status.next or "") and "无法核实" not in (status.next or ""),
            f"status --task 应给出归档续做出口（不是不可核实），实际 {status.next!r}")
    gate = project.wf("gate", "--due", "after_archive", "--task", task_id)
    H.check("archive" in (gate.next or "") and "无法核实" not in (gate.next or ""),
            f"gate 应给出归档续做出口（不是不可核实），实际 {gate.next!r}")
    discovered = project.wf("status")
    entry = next((item for item in (discovered.facts.get("pending_records") or [])
                  if item.get("task") == task_id), None)
    H.check(entry, f"status 必须发现该未闭合记录：{discovered.facts.get('pending_records')}")
    H.expect_equal(entry.get("state"), "pending", "移动前中断的记录状态")
    H.check("archive" in ((entry.get("resume") or {}).get("command") or ""),
            f"续做入口必须是 archive：{entry}")

    resumed = project.wf("archive", "--task", task_id)
    H.expect_equal(resumed.code, "WF_OK", "归档续做")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "续做后必须报告已持久化")
    record_rel = _archived_record_rel(project, task_id)
    H.check(record_rel.startswith(".wf/tasks/archive/"),
            f"续做必须先完成目录移动，实际 {record_rel}")
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "续做后记录必须进入 HEAD")
    H.check(_porcelain(project, record_rel) == [],
            f"续做后记录目录不应再有未提交差异：{_porcelain(project, record_rel)}")

    # 业务提交不得重复：完整提交区间里交付路径只出现一次。
    after = _commits_since(project, base)
    touched = [item for item in after if "src/calc.py" in item["paths"]]
    H.expect_equal(len(touched), 1, "续做不得重复业务提交")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "续做后不应再有 pending_records")

    # 反例：真正不可核实/损坏的对象不得被当作合法恢复（记录读不出来时不给 resume）。
    broken = _bootstrap_ready_project(env, "h01-broken")
    broken_created = broken.wf("task-new", "--kind", "ordinary", "--title", "损坏的记录")
    broken_id = broken_created.fact("task_id")
    H.write_prd(broken, broken_created, BUGFIX_PRD)
    H.approve(broken, broken_id)
    broken.wf("task-start", "--task", broken_id)
    with open(broken.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    broken.wf("task-check", "--task", broken_id, "--self-review", "只加注释")
    broken_decision = _archive_draft_decision(broken, broken_id, name="broken.json")
    hook = _collision_hook(broken, broken_id)
    try:
        broken.wf("archive", "--task", broken_id, "--from-draft", broken_decision,
                  "--quote", "确认收工", "--source", "human:tester",
                  expect="WF_TARGET_COLLISION", allow=("WF_TARGET_COLLISION",))
    finally:
        os.remove(hook)
    for path in _collision_dirs(broken, broken_id):
        os.rmdir(path)
    broken_dir = _archived_record_rel(broken, broken_id)
    original = open(broken.path(broken_dir, "task.json"), "r", encoding="utf-8").read()
    with open(broken.path(broken_dir, "task.json"), "w", encoding="utf-8") as handle:
        handle.write("{ this is not json\n")
    unreadable = broken.wf("status")
    entry = next((item for item in (unreadable.facts.get("pending_records") or [])
                  if item.get("task") == broken_id), None)
    H.check(entry is None or entry.get("state") != "pending",
            f"读不出的记录不得被报成可续做：{entry}")
    H.check(not (entry or {}).get("resume"),
            f"读不出的记录不得给出续做命令：{entry}")
    refused = broken.wf("archive", "--task", broken_id, expect="WF_RECORD_INVALID",
                        allow=("WF_RECORD_INVALID",))
    H.expect_equal(refused.code, "WF_RECORD_INVALID", "损坏记录不得被当作可续做对象")
    H.check("persisted" not in json.dumps(refused.facts, ensure_ascii=False),
            "损坏记录不得报告任何持久化结论")
    # 恢复原文后同一条公开入口可正常续做（损坏不改变合法恢复资格）。
    with open(broken.path(broken_dir, "task.json"), "w", encoding="utf-8") as handle:
        handle.write(original)
    fixed = broken.wf("archive", "--task", broken_id)
    H.expect_equal((fixed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "原文恢复后必须能续做")
    return "移动前中断可续做（移动 + 记录提交），业务提交不重复；损坏记录仍被拒绝"



def _replace_decision(project, task_id, name="replace.json", touch_paths=("src/calc.py",)):
    """替换决定：摘要取 `task-replace --draft` 回显的 `object_digest`（不自己算）。"""
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("task-replace", "--task", task_id, "--draft", "--out", rel)
    entries = draft.fact("draft") or []
    digest = entries[0].get("object_digest") if entries else None
    H.check(digest, f"task-replace --draft 未回显 object_digest：{draft.text()[:400]}")
    return _write_json(project, rel, [{
        "source": "human:tester", "at": "2026-12-13T00:00:00Z",
        "subject": f"替换 {task_id}", "task": task_id, "choice": "replace",
        "object_digest": digest, "touch_paths": list(touch_paths),
        "reason": "原方案不可行，改由继任任务承接"}])


def _finish_decision(project, run_id, reason="实例记录组与定义源一并提交",
                     name="finish.json"):
    """`run finish --draft` → 人只补 source/reason 的结案主决定。"""
    draft = project.wf("run", "finish", "--run", run_id, "--draft")
    records = list(draft.fact("records") or [])
    H.check(records, "run finish --draft 未列出记录组")
    # 当前版本只输出 decision_draft；对旧发行版本的对照场景回退其旧草稿条目。
    entry = dict(draft.fact("decision_draft") or draft.fact("commit_entry") or {})
    H.check(entry.get("object_digest"), "run finish --draft 未预填结案主决定")
    entry["source"] = "human:tester"
    entry["reason"] = reason
    rel = f".wf/.runtime/drafts/run/{run_id}-{name}"
    return _write_json(project, rel, [entry]), records


def _run_finish_commit_decision(run_id, records, **overrides):
    """显式 `choice=commit` 记录组范围限制条目（不再由 draft 预填）。"""
    entry = {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": list(records), "object_digest": f"run:{run_id}",
             "choice": "commit", "reason": "记录组一并提交"}
    entry.update(overrides)
    return entry


def _instance_task_flow(project, task_id, title, goal, write=None):
    """实例内任务：写 PRD → 批准 → 开工 → 实施 → Check → 归档。"""
    _instance_task_prd(project, task_id, title, goal)
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    if write:
        write()
    project.wf("task-check", "--task", task_id, "--self-review", "只加注释，测试全绿")
    return H.archive(project, task_id, draft_name="finish.json")


def _clean_clone(project, name):
    target = project.path("..", name)
    done = project.run_tool(["git", "clone", "-q", "file://" + project.root, target])
    H.check(done.returncode == 0, f"干净克隆失败：{done.stderr}")
    return H.Project(target, deploy=project.deploy)


def _clone_text(clone, rel):
    done = clone.git("show", f"HEAD:{rel}", check_ok=False)
    return done.stdout if done.returncode == 0 else None


def h03_terminate_failure_cross_entry(env):
    """H03：实例异常终止失败后，各入口对"是否完整完成"必须给出同一结论。

    0.0.78：父记录已入库、子记录仍在索引里时，`run finish` 走终态重入直接返回
    WF_OK"已完成并持久化"。任一入口都不得在必需子记录缺失时宣称完整完成，也不得
    改变原先的业务终止方式。
    """
    project = _bootstrap_ready_project(env, "h03")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    plan_rel = _terminate_plan(project, run_id, [task_id])
    commit_rel = _run_commit_decision(project, run_id, "终止记录组与定义快照一并提交")

    hook = _record_commit_hook(project)
    try:
        first = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
        H.expect_equal(first.fact("stage"), "abandon.record", "子任务放弃记录段的阶段事实")
        # 第二次带父实例提交授权：父记录入库、子记录仍未入库。
        second = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                            "--decision", commit_rel, expect=None)
        H.check(second.code != "WF_OK" or second.fact("persisted") is not True,
                f"子记录未闭合时不得报成功：{second.code} {second.text()[:600]}")
        H.check(second.code in ("WF_PERSISTENCE_FAILED", "WF_ACTION_INCOMPLETE"),
                f"应停在可恢复的持久化失败：{second.code}")
    finally:
        pass
    run_record = f".wf/workflow-runs/{run_id}.json"
    task_record = f"{_archived_record_rel(project, task_id)}/task.json"
    H.check(_head_text(project, run_record) is not None, "父实例记录应已进入 HEAD")
    H.check(_head_text(project, task_record) is None, "子任务记录不应已在 HEAD")

    # 六个入口对同一事实的一致结论。
    run_view = project.wf("status", "--run", run_id)
    facts_run = run_view.facts.get("run") or {}
    H.expect_equal(facts_run.get("terminal"), "abnormal", "实例终态")
    H.expect_equal(facts_run.get("closing_mode"), "abnormal", "结案方式不得被改变")
    H.expect_equal(facts_run.get("complete"), False, "实例不得被报成完整持久化")
    H.check(facts_run.get("pending_task_records"),
            f"实例视图必须列出未闭合的子记录：{facts_run}")
    H.check("task-abandon" in (run_view.next or ""),
            f"status --run 应指向原操作续做，实际 {run_view.next!r}")

    gate = project.wf("gate", "--due", "before_archive", "--run", run_id)
    H.check("task-abandon" in (gate.next or ""),
            f"gate --run 应指向原操作续做，实际 {gate.next!r}")

    ready = project.wf("ready")
    H.check(task_id in json.dumps(ready.facts, ensure_ascii=False),
            f"ready 必须能发现未闭合的记录组：{json.dumps(ready.facts, ensure_ascii=False)[:800]}")

    finish = project.wf("run", "finish", "--run", run_id, expect=None)
    H.check(finish.code != "WF_OK" or finish.fact("persisted") is not True,
            f"run finish 不得宣称完整完成：{finish.code} {finish.text()[:600]}")
    H.check("run terminate" in json.dumps(finish.facts, ensure_ascii=False)
            + (finish.next or ""),
            f"run finish 应把恢复方向指向原结案命令：{finish.text()[:800]}")

    # 故障仍在时重复终止：只能停在可恢复的持久化失败，不得宣称完成。
    again = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                       "--decision", commit_rel, expect="WF_PERSISTENCE_FAILED",
                       allow=("WF_PERSISTENCE_FAILED",))
    H.check(again.fact("stage") in ("abandon.record", "run.child_record", "terminate.child_record"),
            f"重复终止应如实停在子记录段：{again.text()[:600]}")
    H.check(_head_text(project, task_record) is None, "故障仍在时子记录不应进入 HEAD")

    task_view = project.wf("status", "--task", task_id)
    H.check("task-abandon" in (task_view.next or ""),
            f"status --task 应指向原操作续做，实际 {task_view.next!r}")

    # 故障解除后按公开恢复入口补到父子记录全部入库。
    os.remove(hook)
    resumed = project.wf("task-abandon", "--task", task_id)
    H.expect_equal(resumed.facts.get("terminal"), "abnormal", "子任务续做终态")
    H.check(_head_text(project, task_record) is not None, "续做后子记录必须进入 HEAD")
    settled = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                         "--decision", commit_rel)
    H.expect_equal(settled.fact("persisted"), True, "补齐子记录后实例必须完整持久化")
    H.expect_equal(settled.fact("terminal"), "abnormal", "终止方式不得改变")
    H.check(_record_porcelain(project) == [],
            f"父子记录闭合后记录面应干净：{_record_porcelain(project)}")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "不应再有 pending_records")
    H.expect_equal(project.wf("status").facts.get("pending_instances"), [],
                   "不应再有 pending_instances")
    done_view = project.wf("status", "--run", run_id)
    H.expect_equal((done_view.facts.get("run") or {}).get("complete"), True,
                   "补齐后实例必须被报成完整持久化")

    # 重复调用无副作用。
    before = project.git("rev-parse", "HEAD").stdout.strip()
    repeated = project.wf("run", "terminate", "--run", run_id)
    H.expect_equal(repeated.code, "WF_OK", "已完成的终止重入")
    H.check("已完成" in (repeated.next or ""),
            f"已完成的重入应明确说明，实际 {repeated.next!r}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before,
                   "重入不得产生新提交")
    finish_repeat = project.wf("run", "finish", "--run", run_id, expect=None)
    H.check(finish_repeat.code == "WF_OK",
            f"已完整持久化后 run finish 只读回读应成功：{finish_repeat.code}")
    H.check(finish_repeat.fact("persisted") is True,
            "已完整持久化的实例对只读回读应报 persisted=true")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before,
                   "只读回读不得产生新提交")
    return "终止失败后六个入口结论一致；不改变终止方式；补齐后重入无副作用"


def _instance_commit_hook(project):
    """只让**实例记录段**提交失败：任务记录与业务提交照常落地。"""
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then\n"
                     "  echo 'injected instance-record-commit failure' >&2\n"
                     "  exit 1\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _pending_instance(project, run_id, view="status"):
    """公开发现入口里的实例待提交记录项（没有则 None）。"""
    if view == "ready":
        result = project.wf("ready")
    else:
        result = project.wf(*([view] if view == "status" else [view]))
    entries = result.facts.get("pending_instances") or []
    return next((item for item in entries if item.get("run") == run_id), None)


def _assert_discoverable(project, run_id, operation, label):
    """三个发现入口都必须给出对象身份与可执行续做动作。"""
    for view in ("status", "status --short", "ready"):
        args = view.split()
        result = project.wf(*args)
        entries = result.facts.get("pending_instances") or []
        entry = next((item for item in entries if item.get("run") == run_id), None)
        H.check(entry, f"{label}：{view} 必须发现未闭合的实例记录："
                       f"{json.dumps(result.facts, ensure_ascii=False)[:800]}")
        H.expect_equal(entry.get("state"), "pending", f"{label}：{view} 的记录状态")
        command = (entry.get("resume") or {}).get("command") or ""
        H.check(operation in command,
                f"{label}：{view} 的续做入口必须是 {operation}：{entry}")
        H.check("WF_BINDING_MISMATCH" not in (result.next or ""),
                f"{label}：{view} 不得把待补交记录报成绑定不符")
    ready = project.wf("ready")
    H.check(operation in (ready.next or ""),
            f"{label}：ready 的下一步必须点名续做入口，实际 {ready.next!r}")


def h04_terminal_instance_discovery(env):
    """H04：终态实例的记录组未闭合时，新会话必须能发现并恢复。

    0.0.78：`run finish` 未获提交授权、提交失败或 `run terminate` 父记录提交失败后，
    实例记录仍是未提交状态，而 `status`/`status --short`/`status --deep`/`ready`
    只列活动任务——新会话看不到对象，也无法知道该补什么。
    """
    # 对照：真正完整持久化的实例不进入待提交清单。
    done_project = _bootstrap_ready_project(env, "h04-done")
    done_run = _create_instance(done_project)
    done_project.wf("run", "advance", "--run", done_run)
    done_task = _cursor_task_id(done_project, done_run)
    _instance_task_flow(
        done_project, done_task, "第一步：补说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        write=lambda: open(done_project.path("src", "calc.py"), "w",
                           encoding="utf-8").write(CALC_TOUCHED))
    done_project.wf("run", "advance", "--run", done_run)
    done_decision, _ = _finish_decision(done_project, done_run, name="done.json")
    done_finish = done_project.wf("run", "finish", "--run", done_run,
                                  "--decision", done_decision)
    H.expect_equal(done_finish.fact("persisted"), True, "对照实例必须完整持久化")
    H.expect_equal(done_project.wf("status").facts.get("pending_instances"), [],
                   "完整持久化后不得再列待提交实例")
    H.expect_equal(done_project.wf("ready").facts.get("pending_instances"), [],
                   "完整持久化后 ready 不得再列待提交实例")

    # 情形 1：`run finish` 未给提交授权。
    no_auth = _bootstrap_ready_project(env, "h04-noauth")
    run_id = _create_instance(no_auth)
    no_auth.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(no_auth, run_id)
    # 业务在途：对象可见，但不是"待补交记录"。
    in_flight = no_auth.wf("status")
    H.check(any(item.get("id") == task_id for item in (in_flight.facts.get("active_tasks") or [])),
            f"在途任务应出现在活动任务里：{in_flight.facts.get('active_tasks')}")
    H.expect_equal(in_flight.facts.get("pending_instances"), [],
                   "业务在途不等于记录待提交")
    _instance_task_flow(
        no_auth, task_id, "第一步：补说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        write=lambda: open(no_auth.path("src", "calc.py"), "w",
                           encoding="utf-8").write(CALC_TOUCHED))
    no_auth.wf("run", "advance", "--run", run_id)
    unauth = no_auth.wf("run", "finish", "--run", run_id)
    H.expect_equal(unauth.fact("persisted"), True,
                   "逐次提交授权已退役：结案主决定授权固定记录组并持久化")
    H.check(_head_text(no_auth, f".wf/workflow-runs/{run_id}.json") is not None,
            "无独立提交授权时实例记录也应进入 HEAD")
    H.expect_equal(no_auth.wf("status").facts.get("pending_instances"), [],
                   "完整持久化后不得列待提交实例")

    # 情形 2：`run finish` 的 Git 提交失败。
    broken = _bootstrap_ready_project(env, "h04-commitfail")
    broken_run = _create_instance(broken)
    broken.wf("run", "advance", "--run", broken_run)
    broken_task = _cursor_task_id(broken, broken_run)
    _instance_task_flow(
        broken, broken_task, "第一步：补说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        write=lambda: open(broken.path("src", "calc.py"), "w",
                           encoding="utf-8").write(CALC_TOUCHED))
    broken.wf("run", "advance", "--run", broken_run)
    broken_decision, _ = _finish_decision(broken, broken_run, name="broken.json")
    hook = _instance_commit_hook(broken)
    try:
        failed = broken.wf("run", "finish", "--run", broken_run,
                           "--decision", broken_decision, expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
        H.expect_equal(failed.fact("stage"), "run.record", "实例记录段失败的阶段事实")
    finally:
        os.remove(hook)
    _assert_discoverable(broken, broken_run, "run finish", "情形2（提交失败）")
    recovered = broken.wf("run", "finish", "--run", broken_run)
    H.expect_equal(recovered.fact("persisted"), True,
                   "已授权但提交失败的实例必须能只凭记录里的授权续做")
    H.check(_head_text(broken, f".wf/workflow-runs/{broken_run}.json") is not None,
            "续做后实例记录必须进入 HEAD")
    H.check(_record_porcelain(broken) == [],
            f"续做后记录面应干净：{_record_porcelain(broken)}")

    # 情形 3：`run terminate` 的父实例记录提交失败。
    term = _bootstrap_ready_project(env, "h04-terminate")
    term_run = _create_instance(term)
    term.wf("run", "advance", "--run", term_run)
    term_task = _cursor_task_id(term, term_run)
    term_plan = _terminate_plan(term, term_run, [term_task])
    term_commit = _run_commit_decision(term, term_run, "终止记录组")
    hook = _instance_commit_hook(term)
    try:
        term_failed = term.wf("run", "terminate", "--run", term_run, "--plan", term_plan,
                              "--decision", term_commit, expect="WF_PERSISTENCE_FAILED",
                              allow=("WF_PERSISTENCE_FAILED",))
        H.check(term_failed.fact("stage") in ("run.record", "terminate.child_record",
                                              "run.child_record"),
                f"终止失败应停在记录段：{term_failed.text()[:600]}")
    finally:
        os.remove(hook)
    term_record = f"{_archived_record_rel(term, term_task)}/task.json"
    H.check(_head_text(term, term_record) is not None, "子任务记录应已入库")
    H.check(_head_text(term, f".wf/workflow-runs/{term_run}.json") is None,
            "父实例记录不应已在 HEAD")
    _assert_discoverable(term, term_run, "run terminate", "情形3（终止父记录失败）")
    term_done = term.wf("run", "terminate", "--run", term_run)
    H.expect_equal(term_done.fact("persisted"), True, "终止记录组必须能续做完成")
    H.expect_equal(term_done.fact("terminal"), "abnormal", "终止方式不得改变")
    H.check(_head_text(term, f".wf/workflow-runs/{term_run}.json") is not None,
            "续做后父实例记录必须进入 HEAD")
    H.check(_record_porcelain(term) == [],
            f"续做后记录面应干净：{_record_porcelain(term)}")
    H.expect_equal(term.wf("status").facts.get("pending_instances"), [],
                   "续做后不得再列待提交实例")
    return "三种未闭合情形都能被四个发现入口列出，并给出可执行的续做入口"


def _create_instance_only(project, workflow_id="demo-flow"):
    """定义已存在时的实例创建（校验 → 创建骨架 → 创建授权骨架 → `run create`）。"""
    project.wf("definition", "validate", "--id", workflow_id)
    creation_rel = f".wf/.runtime/drafts/run/{workflow_id}-creation.json"
    created = project.wf("run", "create", "--creation-draft", "--id", workflow_id,
                         "--out", creation_rel)
    creation_path = created.fact("written") or creation_rel
    auth_rel = f".wf/.runtime/drafts/run/{workflow_id}-authorization.json"
    project.wf("run", "create", "--authorization-draft", "--creation", creation_path,
               "--out", auth_rel)
    auth_path = project.path(auth_rel)
    with open(auth_path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    entries = data if isinstance(data, list) else [data]
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认这组版本与输入" if key == "reason" else "human:tester"
    with open(auth_path, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    run_created = project.wf("run", "create", "--creation", creation_path,
                             "--authorization", auth_rel)
    run_id = run_created.fact("run_id") or (run_created.fact("run") or {}).get("id")
    H.check(run_id, f"run create 未回显实例 id：{run_created.text()[:600]}")
    return run_id


def _complete_single_step_run(project, run_id, name="finish.json"):
    """单步实例：推进 → 写 PRD → 批准/开工/实施/Check/归档 → 推进。"""
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_flow(
        project, task_id, "第一步：补说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        write=lambda: open(project.path("src", "calc.py"), "w",
                           encoding="utf-8").write(CALC_TOUCHED))
    project.wf("run", "advance", "--run", run_id)
    decision, records = _finish_decision(project, run_id, name=name)
    return task_id, decision, records


def h05_definition_source_persistence(env):
    """H05：用户定义源必须随实例记录组入库，且不静默提交创建后的独立修改。

    0.0.78：`run finish` 报 `persisted=true`，但 `.wf/user-workflows/<id>.md` 仍是未跟踪
    文件——记录组构造读的是 `definition.id`（记录里只有 `workflow_id`）。
    """
    project = _bootstrap_ready_project(env, "h05")
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    source_rel = f".wf/user-workflows/{DEFINITION_ID}.md"
    with open(project.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    run_id = _create_instance_only(project)
    task_id, decision, records = _complete_single_step_run(project, run_id)

    # 草稿必须列出定义源（人据此授权），实际提交组必须与它同一份。
    H.check(source_rel in records,
            f"run finish --draft 的记录组必须包含用户定义源：{records}")
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "实例必须完整持久化")
    H.check(_head_text(project, source_rel) is not None,
            "定义源必须随记录组进入 HEAD")
    H.expect_equal(_head_text(project, source_rel), DEFINITION,
                   "提交的定义源字节必须与人写的一致")
    H.check(_record_porcelain(project) == [],
            f"记录面应干净：{_record_porcelain(project)}")
    H.check(_porcelain(project, source_rel) == [],
            f"定义源不应再有未提交差异：{_porcelain(project, source_rel)}")
    # 实例仍使用**固定的快照**：快照与创建时的摘要一致，且不随源文件变化。
    snapshot_rel = f".wf/workflow-runs/{run_id}/definition.md"
    H.expect_equal(_head_text(project, snapshot_rel), DEFINITION,
                   "实例快照必须保持创建时的固定字节")

    # 干净克隆：定义可读取、可校验、可用于新实例。
    clone = _clean_clone(project, "h05-clone")
    H.check(_clone_text(clone, source_rel) is not None, "干净克隆缺定义源")
    H._deploy(clone)
    validated = clone.wf("definition", "validate", "--id", DEFINITION_ID)
    H.expect_equal(validated.code, "WF_OK", "克隆中的定义必须能通过校验")
    clone_run = _create_instance_only(clone, DEFINITION_ID)
    clone_advance = clone.wf("run", "advance", "--run", clone_run)
    H.check(bool(clone_advance.next), "克隆中的定义必须能开新实例并推进")

    # 反例 1：实例创建后对定义源的独立修改不得被静默纳入提交。
    drift = _bootstrap_ready_project(env, "h05-drift")
    os.makedirs(drift.path(".wf", "user-workflows"), exist_ok=True)
    with open(drift.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    drift_run = _create_instance_only(drift)
    edited = DEFINITION.replace('"content_version": 1', '"content_version": 2')
    H.check(edited != DEFINITION, "反例准备：定义源必须真的被改过")
    with open(drift.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(edited)
    drift_task, drift_decision, drift_records = _complete_single_step_run(drift, drift_run,
                                                                         name="drift.json")
    H.check(source_rel not in drift_records,
            f"已漂移的定义源不得进入记录组：{drift_records}")
    drift_done = drift.wf("run", "finish", "--run", drift_run, "--decision", drift_decision)
    H.check(drift_done.fact("definition_source_drifted"),
            f"必须如实报告定义源已漂移：{drift_done.text()[:800]}")
    H.check(_head_text(drift, source_rel) is None,
            "创建后的定义源修改不得被静默提交")
    H.expect_equal(_head_text(drift, f".wf/workflow-runs/{drift_run}/definition.md"),
                   DEFINITION, "实例快照仍是创建时那一版")
    H.check(_porcelain(drift, source_rel),
            "人的定义源修改必须原样留在工作区（未提交）")

    # 反例 2：授权只覆盖实例记录（不覆盖定义源）时不得报完整持久化，也不得自动提交。
    partial = _bootstrap_ready_project(env, "h05-partial")
    os.makedirs(partial.path(".wf", "user-workflows"), exist_ok=True)
    with open(partial.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    partial_run = _create_instance_only(partial)
    partial_task, partial_decision, partial_records = _complete_single_step_run(
        partial, partial_run, name="partial.json")
    H.check(source_rel in partial_records, "准备：记录组应包含定义源")
    entry = _run_finish_commit_decision(
        partial_run, partial_records, reason="只授权实例记录",
        subject=[item for item in partial_records if item != source_rel])
    _write_json(partial, partial_decision, [entry])
    partial_first = partial.wf("run", "finish", "--run", partial_run,
                               "--decision", partial_decision, expect=None)
    H.check(partial_first.code != "WF_OK" or partial_first.fact("persisted") is not True,
            f"授权未覆盖定义源时不得报完整持久化：{partial_first.code} "
            f"{partial_first.text()[:600]}")
    H.check(_head_text(partial, source_rel) is None,
            "未被授权的定义源不得自动提交")
    # 重新给出覆盖完整记录组的显式授权后正常结束。
    full_entry = _run_finish_commit_decision(partial_run, partial_records,
                                             reason="覆盖完整记录组")
    full_decision = _write_json(partial, f".wf/.runtime/drafts/run/{partial_run}-full.json",
                                [full_entry])
    partial_done = partial.wf("run", "finish", "--run", partial_run,
                              "--decision", full_decision)
    H.expect_equal(partial_done.fact("persisted"), True, "补全授权后必须完整持久化")
    H.check(_head_text(partial, source_rel) is not None, "补全授权后定义源必须入库")

    # 反例 4（2026-12-22 复核）：显式范围限制只授权定义源；该路径漂移退出记录组后重试，
    # 不得把"过滤后为空"解释成"没有限制"而把其余未授权路径一并提交。
    restrict = _bootstrap_ready_project(env, "h05-restrict")
    os.makedirs(restrict.path(".wf", "user-workflows"), exist_ok=True)
    with open(restrict.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    restrict_run = _create_instance_only(restrict)
    _restrict_task, restrict_decision, restrict_records = _complete_single_step_run(
        restrict, restrict_run, name="restrict.json")
    H.check(source_rel in restrict_records, "准备：记录组应包含定义源")
    entry = _run_finish_commit_decision(
        restrict_run, restrict_records, reason="只授权定义源",
        subject=[source_rel], object_digest=f"run:{restrict_run}")
    _write_json(restrict, restrict_decision, [entry])
    first = restrict.wf("run", "finish", "--run", restrict_run,
                        "--decision", restrict_decision, expect=None)
    H.check(first.fact("persisted") is not True,
            f"只授权定义源时不得报完整持久化：{first.code} {first.text()[:600]}")
    H.check(source_rel not in (first.fact("uncovered") or [])
            and first.fact("uncovered"),
            f"未授权路径必须列为 uncovered：{first.text()[:600]}")
    H.check(_head_text(restrict, source_rel) is None, "未授权的定义源不得被提交")
    with open(restrict.path(source_rel), "w", encoding="utf-8") as handle:
        handle.write(edited)
    # 同一实例不带新决定重试（记录里的显式范围仍生效）：不得把过滤后为空当成全组授权。
    second = restrict.wf("run", "finish", "--run", restrict_run, expect=None)
    H.check(second.fact("persisted") is not True,
            f"显式范围限制不得因授权路径退出记录组而放宽：{second.code} {second.text()[:800]}")
    H.check(second.fact("uncovered"),
            f"重试仍必须列出未授权路径：{second.text()[:800]}")
    H.check(_head_text(restrict, source_rel) is None, "漂移后的定义源不得被提交")
    H.check(_head_text(restrict, f".wf/workflow-runs/{restrict_run}/definition.md") is None,
            "显式限制下其余记录组路径也不得被提交")
    return "定义源随记录组入库、可校验可用；漂移、未授权与显式范围限制后的重试都不被静默提交"


def _sha256_file(path):
    import hashlib
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _source_rel(workflow_id=DEFINITION_ID):
    return f".wf/user-workflows/{workflow_id}.md"


def _write_source(project, text, workflow_id=DEFINITION_ID):
    target = project.path(_source_rel(workflow_id))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)


def _run_record_rel(run_id):
    return f".wf/workflow-runs/{run_id}.json"


def _run_record_hook(project):
    """只让**实例记录组**提交失败（业务与任务记录照常落地）。"""
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/'; then\n"
                     "  echo 'injected run-record failure' >&2\n"
                     "  exit 1\n"
                     "fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _index_entry(project, rel):
    done = project.git("rev-parse", f":{rel}", check_ok=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _head_blob(project, rel):
    done = project.git("rev-parse", f"HEAD:{rel}", check_ok=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _worktree_blob(project, rel):
    """工作树字节的 Git 对象身份（`git hash-object`，与 blob id 同口径）。"""
    done = project.git("hash-object", "--", rel, check_ok=False)
    return done.stdout.strip() if done.returncode == 0 else None


def _content_identities(project, rel):
    """HEAD / Index / WorkingTree 三份独立内容身份（blob id）；任一份不存在为 None。"""
    return {"head": _head_blob(project, rel),
            "index": _index_entry(project, rel),
            "worktree": _worktree_blob(project, rel)}


def _assert_prepared(project, rel, expected_state, label):
    """断言准备出来的索引状态**确实**是预期形态，并返回三份内容身份。

    支持的状态（K03 的 A–D；T02 要求"独立取得三份身份"）：
    - `head_index_worktree`：HEAD=v1 / Index=v2 / WorkingTree=v1；
    - `three_distinct`：HEAD=v0 / Index=v2 / WorkingTree=v1，三份互不相同；
    - `untracked_head`：HEAD 不存在 / Index=v2 / WorkingTree=v1；
    - `staged_delete`：HEAD=v1 / Index 删除 / WorkTree 仍有同名 v1（未跟踪）。
    值本身（v0/v1/v2 的 blob id）由调用方先写入并取回，这里只核两两关系。
    """
    ids = _content_identities(project, rel)
    head, index, worktree = ids["head"], ids["index"], ids["worktree"]
    H.check(worktree is not None, f"{label}：工作树文件必须存在（实际 {ids}）")
    if expected_state == "head_index_worktree":
        H.check(head is not None, f"{label}：HEAD 必须存在（实际 {ids}）")
        H.check(index is not None, f"{label}：索引必须存在（实际 {ids}）")
        H.expect_equal(worktree, head, f"{label}：工作树必须回到 HEAD 的内容")
        H.check(index != head, f"{label}：索引内容必须与 HEAD 不同（实际 {ids}）")
    elif expected_state == "three_distinct":
        H.check(head is not None and index is not None,
                f"{label}：HEAD 与索引都必须存在（实际 {ids}）")
        H.check(len({head, index, worktree}) == 3,
                f"{label}：HEAD/Index/WorkingTree 三份内容必须互不相同（实际 {ids}）")
    elif expected_state == "untracked_head":
        H.check(head is None, f"{label}：HEAD 必须不存在该路径（实际 {ids}）")
        H.check(index is not None, f"{label}：索引必须存在暂存内容（实际 {ids}）")
        H.check(index != worktree,
                f"{label}：暂存内容必须与工作树不同（实际 {ids}）")
    elif expected_state == "staged_delete":
        H.check(head is not None, f"{label}：HEAD 必须存在该路径（实际 {ids}）")
        H.check(index is None, f"{label}：索引必须已暂存删除（实际 {ids}）")
        H.expect_equal(worktree, head,
                       f"{label}：工作树的同名文件必须是 HEAD 的原字节")
    elif expected_state == "clean":
        H.check(head is not None, f"{label}：HEAD 必须存在该路径（实际 {ids}）")
        H.expect_equal(index, head, f"{label}：索引必须与 HEAD 一致")
        H.expect_equal(worktree, head, f"{label}：工作树必须与 HEAD 一致")
    else:
        raise RuntimeError(f"未知的索引准备状态：{expected_state}")
    return ids


def _edit_definition(text):
    edited = text.replace('"content_version": 1', '"content_version": 2')
    H.check(edited != text, "准备：定义源必须真的被改过")
    return edited


def _run_finish_failed(project, run_id, decision=None):
    """首次/重入 finish 的提交失败（hook 由调用方安装/移除）。"""
    args = ["run", "finish", "--run", run_id]
    if decision:
        args += ["--decision", decision]
    return project.wf(*args, expect="WF_PERSISTENCE_FAILED",
                      allow=("WF_PERSISTENCE_FAILED",))


def j01_drifted_definition_after_failed_finish(env):
    """J01：记录组提交失败后用户改了定义源，重入不得静默提交新内容。

    0.0.79：首次 finish 在 `run.record` 失败后，记录组已固定（含定义源路径）；用户把
    `content_version` 改成 2，仅凭实例 id 重入时 `definition_source.included=false`、
    `definition_source_drifted` 非空，但实际 Git 提交却包含 v2，工作区修改消失。
    本场景锁住：原始授权不得扩大覆盖后续内容；提交路径/回显/最终 Git 内容一致；
    合法恢复可执行（漂移源排除在本次提交外，原字节或新授权都不能被静默代签）。
    """
    source_rel = _source_rel()
    edited = _edit_definition(DEFINITION)

    # A. 定义源首次未跟踪 + 首次授权 + 提交失败 + 漂移 + 仅凭 id 重入。
    project = _bootstrap_ready_project(env, "j01-untracked")
    _write_source(project, DEFINITION)
    run_id = _create_instance_only(project)
    _task, decision, records = _complete_single_step_run(project, run_id)
    H.check(source_rel in records, f"记录组应包含定义源：{records}")
    hook = _run_record_hook(project)
    try:
        first = _run_finish_failed(project, run_id, decision)
        H.expect_equal(first.fact("stage"), "run.record", "记录组提交失败的阶段事实")
    finally:
        os.remove(hook)
    H.check(_head_text(project, _run_record_rel(run_id)) is None,
            "记录组提交失败时实例记录不应已在 HEAD")
    H.check(_head_text(project, source_rel) is None,
            "记录组提交失败时定义源不应已在 HEAD")
    _write_source(project, edited)
    # 丢弃原调用上下文：只带实例 id 重入（不重新交决定文件）。
    resumed = project.wf("run", "finish", "--run", run_id, expect=None)
    H.check(_head_text(project, source_rel) != edited,
            "不得把用户后续独立修改提交进历史（0.0.79 的错误提交）")
    with open(project.path(source_rel), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), edited, "用户修改必须原样留在工作区")
    if resumed.code == "WF_OK":
        H.expect_equal(resumed.fact("persisted"), True, "合法重入应闭合记录组")
        H.expect_equal((resumed.fact("definition_source") or {}).get("included"), False,
                       "漂移的定义源不得进入本次提交")
        H.check(resumed.fact("definition_source_drifted"),
                "必须如实报告定义源已漂移")
        view = project.wf("status", "--run", run_id)
        H.expect_equal((view.facts.get("run") or {}).get("complete"), True,
                       "实例完整性必须成立")
        H.expect_equal(_record_porcelain(project), [],
                       "记录面应在合法完成后干净")
    else:
        H.check("run finish" in (resumed.next or ""),
                f"拒绝时必须给可执行的重入入口：{resumed.next!r}")
        H.check(_head_text(project, _run_record_rel(run_id)) is None,
                "拒绝时不得提交半份记录组")

    # B. 定义源已跟踪（HEAD=v1）+ 同样的漂移 + 仅凭 id 重入。
    tracked = _bootstrap_ready_project(env, "j01-tracked")
    _write_source(tracked, DEFINITION)
    tracked.git("add", source_rel)
    tracked.git("commit", "-qm", "user workflow definition v1")
    tracked_run = _create_instance_only(tracked)
    _task, tracked_decision, _records = _complete_single_step_run(tracked, tracked_run)
    hook = _run_record_hook(tracked)
    try:
        _run_finish_failed(tracked, tracked_run, tracked_decision)
    finally:
        os.remove(hook)
    _write_source(tracked, edited)
    tracked_resumed = tracked.wf("run", "finish", "--run", tracked_run, expect=None)
    H.expect_equal(_head_text(tracked, source_rel), DEFINITION,
                   "HEAD 的定义源必须保持 v1（不得提交 v2）")
    with open(tracked.path(source_rel), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), edited, "用户修改必须原样留在工作区")
    H.check(any(line.endswith(source_rel) for line in _porcelain(tracked, source_rel)),
            "定义源的未提交修改必须仍在工作树/索引事实里")
    H.expect_equal(tracked_resumed.fact("persisted"), True,
                   "排除漂移源后记录组仍应闭合")

    # C. 无独立提交授权时结案主决定即授权固定记录组；完成后对定义源的独立修改不随旧决定提交。
    late = _bootstrap_ready_project(env, "j01-late")
    _write_source(late, DEFINITION)
    late_run = _create_instance_only(late)
    _task, late_decision, _records = _complete_single_step_run(late, late_run)
    first_no_auth = late.wf("run", "finish", "--run", late_run)
    H.expect_equal(first_no_auth.fact("persisted"), True,
                   "结案主决定即授权固定记录组并持久化")
    H.check(_head_text(late, _run_record_rel(late_run)) is not None,
            "结案后实例记录必须提交")
    H.expect_equal(_head_text(late, source_rel), DEFINITION,
                   "首次结案提交记录时的定义源字节")
    _write_source(late, edited)
    late_again = late.wf("run", "finish", "--run", late_run,
                         "--decision", late_decision, expect=None)
    H.check(_head_text(late, source_rel) != edited,
            "漂移前的旧决定不得扩大覆盖后续内容")
    with open(late.path(source_rel), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), edited, "用户修改必须原样留在工作区")
    H.check(late_again.code == "WF_OK" or "run finish" in (late_again.next or ""),
            "已完成结案重入应给持久化事实或可执行出口")

    # D. 正对照：不发生任何漂移的合法恢复（首次授权 + 失败 + 仅凭 id 重入）。
    control = _bootstrap_ready_project(env, "j01-control")
    _write_source(control, DEFINITION)
    control_run = _create_instance_only(control)
    _task, control_decision, _records = _complete_single_step_run(control, control_run)
    hook = _run_record_hook(control)
    try:
        _run_finish_failed(control, control_run, control_decision)
    finally:
        os.remove(hook)
    control_done = control.wf("run", "finish", "--run", control_run)
    H.expect_equal(control_done.fact("persisted"), True, "无漂移的合法恢复必须完成")
    H.expect_equal(_head_text(control, source_rel), DEFINITION,
                   "无漂移时定义源应随记录组入库")
    H.expect_equal(_record_porcelain(control), [], "无漂移恢复后记录面应干净")

    # E. 正对照：首次结案前已经漂移的合法排除（草稿就不列、提交也不带）。
    early = _bootstrap_ready_project(env, "j01-early")
    _write_source(early, DEFINITION)
    early_run = _create_instance_only(early)
    _write_source(early, edited)
    _task, early_decision, early_records = _complete_single_step_run(
        early, early_run, name="early.json")
    H.check(source_rel not in early_records,
            f"已漂移的定义源不得进入记录组草稿：{early_records}")
    early_done = early.wf("run", "finish", "--run", early_run,
                          "--decision", early_decision)
    H.expect_equal(early_done.fact("persisted"), True, "排除漂移源后仍应完整持久化")
    H.check(_head_text(early, source_rel) is None,
            "首次结案前已漂移的定义源不得被提交")
    with open(early.path(source_rel), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), edited, "用户修改必须原样留在工作区")
    return "漂移后的定义源不被旧授权提交；合法恢复可执行；未漂移路径正常入库"


def j02_staged_definition_survives_finish(env):
    """J02：正常结案不得清除用户原有的暂存内容（尤其提交里没有该文件差异时）。

    0.0.79：定义源 HEAD=v1、索引=v2（用户独立暂存）、工作树=v1；结案记录组包含定义源，
    `_commit_paths` 无条件 `git add` 把索引覆盖成工作树内容，用户的 v2 暂存被清掉，
    即使最终提交根本没有定义文件差异。本场景按**真实索引条目与工作树字节**核对。
    """
    source_rel = _source_rel()
    edited = _edit_definition(DEFINITION)
    project = _bootstrap_ready_project(env, "j02")
    _write_source(project, DEFINITION)
    project.git("add", source_rel)
    project.git("commit", "-qm", "user workflow definition v1")
    run_id = _create_instance_only(project)
    _task, decision, _records = _complete_single_step_run(project, run_id)

    # 用户独立暂存 v2，再把工作树改回 v1：HEAD=v1 / Index=v2 / WorkingTree=v1。
    _write_source(project, edited)
    project.git("add", source_rel)
    staged_source = _index_entry(project, source_rel)
    H.check(staged_source, "准备：定义源必须已暂存")
    H.check(staged_source != _head_blob(project, source_rel),
            "准备：暂存内容必须与 HEAD 不同")
    _write_source(project, DEFINITION)
    prepared = _assert_prepared(project, source_rel, "head_index_worktree",
                                "J02 准备（HEAD/Index/WorkingTree 三份独立身份）")
    H.expect_equal(_head_text(project, source_rel), DEFINITION, "准备：HEAD 为 v1")
    H.check(prepared["index"] != prepared["worktree"],
            "准备：索引（v2）必须与工作树（v1）不同")
    with open(project.path("other.txt"), "w", encoding="utf-8") as handle:
        handle.write("无关的暂存修改\n")
    project.git("add", "other.txt")
    staged_other = _index_entry(project, "other.txt")
    before_status = _porcelain(project)
    H.check(any(line.startswith("MM") and line.endswith(source_rel) for line in before_status),
            f"准备：定义源应同时有索引与工作树差异：{before_status}")
    before_head = project.git("rev-parse", "HEAD").stdout.strip()

    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "实例必须正常结案")
    H.expect_equal(_index_entry(project, source_rel), staged_source,
                   "用户的暂存内容必须原样保留（0.0.79 会清除）")
    H.expect_equal(_index_entry(project, "other.txt"), staged_other,
                   "无关的暂存内容必须原样保留")
    H.expect_equal(_head_text(project, source_rel), DEFINITION,
                   "最终提交不得包含定义文件差异")
    after_status = _porcelain(project)
    H.check(any(line.startswith("MM") and line.endswith(source_rel) for line in after_status),
            f"定义源的索引/工作树差异必须仍在：{after_status}")
    H.check(any(line.endswith("other.txt") for line in after_status),
            f"无关暂存必须仍在：{after_status}")
    commits = _commits_since(project, before_head)
    H.check(all(source_rel not in item["paths"] for item in commits),
            f"记录组提交不得包含无差异的定义源：{commits}")

    # 正对照 1：未跟踪定义源真正需要纳入提交时仍必须入库。
    untracked = _bootstrap_ready_project(env, "j02-untracked")
    _write_source(untracked, DEFINITION)
    untracked_run = _create_instance_only(untracked)
    _task, untracked_decision, _records = _complete_single_step_run(untracked, untracked_run)
    untracked_done = untracked.wf("run", "finish", "--run", untracked_run,
                                  "--decision", untracked_decision)
    H.expect_equal(untracked_done.fact("persisted"), True, "未跟踪源应随记录组入库")
    H.expect_equal(_head_text(untracked, source_rel), DEFINITION,
                   "未跟踪的定义源必须真正提交")

    # 正对照 2：提交失败分支同样不得改动用户暂存。
    failing = _bootstrap_ready_project(env, "j02-failure")
    _write_source(failing, DEFINITION)
    failing.git("add", source_rel)
    failing.git("commit", "-qm", "user workflow definition v1")
    failing_run = _create_instance_only(failing)
    _task, failing_decision, _records = _complete_single_step_run(failing, failing_run)
    _write_source(failing, edited)
    failing.git("add", source_rel)
    failing_staged = _index_entry(failing, source_rel)
    _write_source(failing, DEFINITION)
    failing_head = failing.git("rev-parse", "HEAD").stdout.strip()
    hook = _run_record_hook(failing)
    try:
        _run_finish_failed(failing, failing_run, failing_decision)
    finally:
        os.remove(hook)
    H.expect_equal(_index_entry(failing, source_rel), failing_staged,
                   "提交失败后索引必须回到操作前")
    H.expect_equal(failing.git("rev-parse", "HEAD").stdout.strip(), failing_head,
                   "提交失败不得产生新提交")
    H.expect_equal(_head_text(failing, source_rel), DEFINITION,
                   "提交失败不得改动定义源历史")
    return "正常结案与失败分支都保留用户原有索引；无差异记录不被重新暂存"


def j03_missing_task_records_in_clone(env):
    """J03：必需任务记录缺失时不得宣称完整完成（原工作目录与干净克隆一致）。

    0.0.79：连续阻止实例终止过程中的子任务归档记录提交后，父实例记录已入库、子任务记录
    只在原工作树；干净克隆里子任务记录完全不存在，却被 `load_task(...) or {}` 当成
    "在途"，`complete=true`、`in_flight_tasks` 含幽灵任务、多个入口返回 persisted=true。
    """
    project = _bootstrap_ready_project(env, "j03")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    plan = _terminate_plan(project, run_id, [task_id])
    commit = _run_commit_decision(project, run_id, "终止记录组")
    hook = _record_commit_hook(project)
    try:
        first = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
        H.expect_equal(first.fact("stage"), "abandon.record", "首次终止的阶段事实")
        second = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                            "--decision", commit, expect=None)
        H.check(second.code == "WF_PERSISTENCE_FAILED",
                f"子记录未闭合时不得报成功：{second.code} {second.text()[:600]}")
        H.expect_equal(second.fact("stage"), "terminate.child_record",
                       "第二次终止的阶段事实")
    finally:
        os.remove(hook)
    run_record = _run_record_rel(run_id)
    H.check(_head_text(project, run_record) is not None,
            "准备：父实例记录应已入库")
    record_rel = _archived_record_rel(project, task_id)
    H.check(_head_text(project, f"{record_rel}/task.json") is None,
            "准备：子任务记录应仍未入库")

    clone = _clean_clone(project, "j03-clone")
    H._deploy(clone)
    H.check(_clone_text(clone, f"{record_rel}/task.json") is None,
            "准备：克隆里不应有未提交的子任务记录")
    view = clone.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    H.expect_equal(run_facts.get("complete"), False,
                   "必需子任务记录缺失时不得宣称完整完成（0.0.79 的 complete=true）")
    H.check(task_id not in (run_facts.get("in_flight_tasks") or []),
            f"缺失记录不得算作在途任务：{run_facts.get('in_flight_tasks')}")
    H.check((run_facts.get("cursor_task") or {}).get("unreadable") is True,
            f"游标任务记录缺失必须如实标记不可读：{run_facts.get('cursor_task')}")
    missing = [item for item in (run_facts.get("pending_task_records") or [])
               if isinstance(item, dict) and item.get("task") == task_id]
    H.check(missing, f"缺失的必需对象必须列入待闭合清单：{run_facts.get('pending_task_records')}")
    H.expect_equal(missing[0].get("state"), "missing", "缺失对象的真实状态")
    H.check(not (missing[0].get("resume") or {}).get("command"),
            f"缺失记录不得给出伪造的续做命令：{missing[0]}")

    discovered = clone.wf("status")
    H.check(run_id in json.dumps(discovered.facts.get("pending_instances") or [],
                                 ensure_ascii=False),
            f"status 必须发现未闭合的实例记录：{discovered.facts.get('pending_instances')}")
    ready = clone.wf("ready")
    H.check(run_id in json.dumps(ready.facts, ensure_ascii=False),
            f"ready 必须发现未闭合的实例记录：{json.dumps(ready.facts, ensure_ascii=False)[:800]}")

    for label, result in (
            ("run advance", clone.wf("run", "advance", "--run", run_id, expect=None)),
            ("run finish", clone.wf("run", "finish", "--run", run_id, expect=None)),
            ("run terminate", clone.wf("run", "terminate", "--run", run_id, expect=None))):
        H.check(result.code != "WF_OK" or result.fact("persisted") is not True,
                f"{label} 不得在记录缺失时宣称完整完成：{result.text()[:600]}")
        H.check("已完成" not in (result.next or ""),
                f"{label} 不得把缺失记录说成已完成：{result.next!r}")
        text = json.dumps(result.facts, ensure_ascii=False) + (result.next or "")
        if label == "run finish":
            # 结案方式由首次结案固定：finish 对异常终止只能拒绝并指回 terminate。
            H.check("run terminate" in text or "inspect" in text,
                    f"{label} 必须指回原结案命令或诊断出口：{result.text()[:600]}")
        else:
            H.check("inspect" in text,
                    f"{label} 必须给出可诊断的出口：{result.text()[:600]}")

    # 原工作目录：合法恢复按原操作补齐子记录，父实例随后真实闭合。
    resumed = project.wf("task-abandon", "--task", task_id)
    H.expect_equal(resumed.facts.get("terminal"), "abnormal", "子任务续做终态")
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "续做后子任务记录必须进入 HEAD")
    terminated = project.wf("run", "terminate", "--run", run_id,
                            "--plan", plan, "--decision", commit)
    H.expect_equal(terminated.fact("persisted"), True, "补齐后父实例必须完整持久化")
    H.expect_equal(_record_porcelain(project), [], "补齐后记录面应干净")

    # 恢复完成后再次克隆：记录齐全、实例完整。
    clone2 = _clean_clone(project, "j03-clone2")
    H._deploy(clone2)
    view2 = clone2.wf("status", "--run", run_id)
    H.expect_equal((view2.facts.get("run") or {}).get("complete"), True,
                   "记录齐全后克隆中的实例应完整")
    H.expect_equal(clone2.wf("status").facts.get("pending_instances"), [],
                   "记录齐全后不应再有 pending_instances")

    # 正对照：确实在途的任务不算缺失，也不阻断实例在途事实。
    live = _bootstrap_ready_project(env, "j03-live")
    live_run = _create_instance(live)
    live.wf("run", "advance", "--run", live_run)
    live_task = _cursor_task_id(live, live_run)
    live_view = live.wf("status", "--run", live_run)
    live_facts = live_view.facts.get("run") or {}
    H.check(live_task in (live_facts.get("in_flight_tasks") or []),
            f"真实在途任务必须如实列入：{live_facts.get('in_flight_tasks')}")
    H.expect_equal(live_facts.get("complete"), False, "在途实例不得宣称完成")
    return "缺失记录不冒充在途/完成；克隆与原目录同结论；原操作可补齐并再次克隆验证"


def j04_archived_task_not_modified_by_run_pause(env):
    """J04：实例暂停/恢复不得修改已经入库的归档任务。

    0.0.79：任务 Check 通过并归档、尚未 `run advance` 时执行 `run pause`，会再次写
    `task.json` 的 `paused`；`run resume` 再写一次；随后 `advance` 因记录变脏要求重新
    archive，照做会产生两笔额外的同任务归档提交。本场景按归档文件摘要与 HEAD 核对。
    """
    project = _bootstrap_ready_project(env, "j04")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    archived = _instance_task_flow(
        project, task_id, "第一步：补说明注释",
        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
        write=lambda: open(project.path("src", "calc.py"), "w",
                           encoding="utf-8").write(CALC_TOUCHED))
    H.expect_equal(archived.facts.get("terminal"), "normal", "任务归档终态")
    record_rel = _archived_record_rel(project, task_id)
    task_file = project.path(record_rel, "task.json")
    before_digest = _sha256_file(task_file)
    before_head = project.git("rev-parse", "HEAD").stdout.strip()
    before_status = _porcelain(project, record_rel)
    H.expect_equal(before_status, [], "准备：归档记录应干净")

    paused = project.wf("run", "pause", "--run", run_id, "--reason", "等外部确认")
    H.check("run resume" in (paused.next or ""),
            f"实例暂停后的下一步应为 run resume：{paused.next!r}")
    H.expect_equal(_sha256_file(task_file), before_digest,
                   "实例暂停不得修改已归档任务记录（0.0.79 会写 paused）")
    H.expect_equal(_porcelain(project, record_rel), [],
                   "实例暂停不得让归档记录变脏")

    for args in (("status",), ("status", "--run", run_id)):
        view = project.wf(*args)
        H.check("archive" not in (view.next or "") or "task-abandon" in (view.next or ""),
                f"暂停期间不得要求重新归档：{view.next!r}")

    resumed = project.wf("run", "resume", "--run", run_id)
    H.expect_equal(_sha256_file(task_file), before_digest,
                   "实例恢复不得再次修改已归档任务记录")
    H.expect_equal(_porcelain(project, record_rel), [],
                   "实例恢复不得让归档记录变脏")
    H.expect_equal(resumed.fact("current_task_paused"), False,
                   "已归档任务不处于暂停态")

    advanced = project.wf("run", "advance", "--run", run_id)
    H.expect_equal(_sha256_file(task_file), before_digest,
                   "归档后正常推进不得修改任务记录")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before_head,
                   "暂停/恢复/推进不得产生提交")
    H.check("archive" not in (advanced.next or ""),
            f"归档后正常 advance 不得要求重新归档：{advanced.next!r}")
    view = project.wf("status", "--run", run_id)
    H.check("archive" not in (view.next or ""),
            f"归档后实例下一步不得要求重新归档：{view.next!r}")

    # 正对照 1：活动任务仍随实例暂停/恢复（既有约定不变）。
    active = _bootstrap_ready_project(env, "j04-active")
    active_run = _create_instance(active)
    active.wf("run", "advance", "--run", active_run)
    active_task = _cursor_task_id(active, active_run)
    active.wf("run", "pause", "--run", active_run, "--reason", "等外部确认")
    active_view = active.wf("status", "--task", active_task)
    H.check((active_view.facts.get("task") or {}).get("paused") is True,
            "实例暂停必须一并暂停活动任务")
    active.wf("run", "resume", "--run", active_run)
    active_view = active.wf("status", "--task", active_task)
    H.check((active_view.facts.get("task") or {}).get("paused") is False,
            "实例恢复必须一并恢复由它暂停的活动任务")

    # 正对照 2：单独暂停的任务保持用户原始暂停意图。
    solo = _bootstrap_ready_project(env, "j04-solo")
    solo_run = _create_instance(solo)
    solo.wf("run", "advance", "--run", solo_run)
    solo_task = _cursor_task_id(solo, solo_run)
    solo.wf("task-pause", "--task", solo_task, "--reason", "人单独暂停")
    solo.wf("run", "pause", "--run", solo_run, "--reason", "等外部确认")
    solo.wf("run", "resume", "--run", solo_run)
    solo_view = solo.wf("status", "--task", solo_task)
    H.check((solo_view.facts.get("task") or {}).get("paused") is True,
            "单独暂停的任务不得被 run resume 解除")
    return "归档任务不被实例暂停/恢复修改；活动任务与单独暂停的语义保持"


def j05_grants_survive_second_failure(env):
    """J05：后补授权在提交失败后必须保留（首次授权、后补授权、连续失败统一处理）。

    0.0.79 对照 B：首次无授权 → 第二次带完整授权 → 第二次 Git 提交失败 → 解除故障后
    仅凭 id 重入，`closing.commit_grants=[]`，已获得的授权丢失，记录组永远停在待授权。
    """
    # A. 首次授权 + 失败 + 修复 + 仅凭 id 重入。
    a = _bootstrap_ready_project(env, "j05-a")
    run_a = _create_instance(a)
    _task, decision_a, _records = _complete_single_step_run(a, run_a)
    hook = _run_record_hook(a)
    try:
        _run_finish_failed(a, run_a, decision_a)
    finally:
        os.remove(hook)
    done_a = a.wf("run", "finish", "--run", run_a)
    H.expect_equal(done_a.fact("persisted"), True, "首次授权后的恢复不得再要授权")
    H.check(_head_text(a, _run_record_rel(run_a)) is not None,
            "恢复后实例记录必须在 HEAD")

    # B. 无独立 commit 授权 → 结案主决定直接授权固定记录组并持久化。
    b = _bootstrap_ready_project(env, "j05-b")
    run_b = _create_instance(b)
    _task, decision_b, _records = _complete_single_step_run(b, run_b)
    first_b = b.wf("run", "finish", "--run", run_b)
    H.expect_equal(first_b.fact("persisted"), True,
                   "结案主决定即授权固定记录组并持久化")
    H.check(_head_text(b, _run_record_rel(run_b)) is not None,
            "实例记录必须进入 HEAD")
    H.expect_equal(_record_porcelain(b), [], "记录面应干净")

    # C. 提交失败后的重入仍保护内容身份：失败后才发生的定义源修改不得被旧决定提交。
    c = _bootstrap_ready_project(env, "j05-c")
    source_rel = _source_rel()
    _write_source(c, DEFINITION)
    run_c = _create_instance_only(c)
    _task, decision_c, _records = _complete_single_step_run(c, run_c)
    hook = _run_record_hook(c)
    try:
        _run_finish_failed(c, run_c, decision_c)
    finally:
        os.remove(hook)
    edited = _edit_definition(DEFINITION)
    _write_source(c, edited)
    done_c = c.wf("run", "finish", "--run", run_c)
    H.check(_head_text(c, source_rel) != edited,
            "保留的历史授权不得提交失败之后才发生的内容变化")
    H.expect_equal(done_c.fact("persisted"), True, "排除漂移源后记录组仍应闭合")
    with open(c.path(source_rel), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), edited, "用户修改必须原样留在工作区")
    return "首次/后补/连续失败的授权统一保留；保留的授权不覆盖后续内容变化"


def j06_independent_continuation_keeps_instance_closed(env):
    """J06：终止后独立接续的任务不得反向影响已完整结束的实例。

    0.0.79：实例对任务 T 选择 keep 并完整结束；随后独立 `task-resume T` → 实施 →
    `task-check` → `archive`（记录段失败）后，原实例 `complete` 由 true 变 false，
    重入原 `run terminate` 会补交 T 的新归档记录。历史引用不等于当前责任。
    """
    project = _bootstrap_ready_project(env, "j06")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_prd(project, task_id, "第一步：补说明注释",
                       "在 `src/calc.py` 顶部补一行说明注释，不改行为。")
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    plan = _terminate_plan(project, run_id, [task_id], choice="保留", name="keep.json")
    commit = _run_commit_decision(project, run_id, "保留任务后的终止记录组")
    terminated = project.wf("run", "terminate", "--run", run_id,
                            "--plan", plan, "--decision", commit)
    H.expect_equal(terminated.fact("persisted"), True, "保留任务的实例应完整结束")
    run_record = _run_record_rel(run_id)
    instance_head = _head_blob(project, run_record)
    H.check(instance_head, "实例记录必须已入库")
    H.expect_equal((project.wf("status", "--run", run_id).facts.get("run") or {}).get("complete"),
                   True, "准备：实例应完整")

    # 独立接续：任务轴自己的业务，不属于首次终止操作。
    resumed = project.wf("task-resume", "--task", task_id)
    H.check(bool(resumed.next), "独立接续应给出下一步")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "只加注释，测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "独立接续的 Check phase")
    rel = f".wf/.runtime/drafts/{task_id}/finish-independent.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    hook = _record_commit_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",))
        H.check(failed.fact("stage") in ("archive.record", "abandon.record"),
                f"独立归档应停在记录段：{failed.text()[:600]}")
    finally:
        os.remove(hook)

    # 原实例的完整性不受独立业务影响。
    view = project.wf("status", "--run", run_id)
    H.expect_equal((view.facts.get("run") or {}).get("complete"), True,
                   "独立接续不得把已完整结束的实例改判为未完成")
    H.expect_equal(_head_blob(project, run_record), instance_head,
                   "独立接续不得改写已入库的实例记录")
    before_head = project.git("rev-parse", "HEAD").stdout.strip()
    again = project.wf("run", "terminate", "--run", run_id, expect=None)
    H.expect_equal(again.code, "WF_OK", "已结束实例的重入应返回只读结论")
    H.check("已完成" in (again.next or ""),
            f"已结束实例应明确说明已完成：{again.next!r}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before_head,
                   "重入原终止入口不得补交独立接续产生的记录")

    # 任务轴自己发现并续做未提交记录。
    discovered = project.wf("status")
    entry = next((item for item in (discovered.facts.get("pending_records") or [])
                  if item.get("task") == task_id), None)
    H.check(entry, f"任务轴必须发现独立归档的待提交记录：{discovered.facts.get('pending_records')}")
    H.check("archive" in ((entry.get("resume") or {}).get("command") or ""),
            f"续做入口应是任务自己的 archive：{entry}")
    fixed = project.wf("archive", "--task", task_id)
    H.expect_equal(fixed.code, "WF_OK", "独立任务记录必须可续做")
    H.check((fixed.fact("archive_persisted") or {}).get("persisted") is True,
            f"续做后任务记录必须真实入库：{fixed.text()[:600]}")
    H.check(_record_porcelain(project) == [],
            f"独立任务记录续做后记录面应干净：{_record_porcelain(project)}")
    H.expect_equal(_head_blob(project, run_record), instance_head,
                   "任务轴续做不得改写实例记录")
    H.expect_equal((project.wf("status", "--run", run_id).facts.get("run") or {}).get("complete"),
                   True, "任务轴续做后实例仍应完整")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "任务轴续做后不应再有 pending_records")
    return "保留任务的独立接续不回写旧实例；实例历史引用与当前责任分离"


def j07_abnormal_terminate_partial_authorization(env):
    """J07：异常终止的授权不足、部分提交、重入与干净克隆必须同一口径。

    0.0.79：只授权实例 JSON、不授权定义快照时，HEAD 里实例 `action.state=done`、
    快照不存在、`persisted=false`，next 要求按 `facts.records` 补授权，而回执没有
    `facts.records`；干净克隆后发现入口看不到该实例，显式 `status --run` 又说未持久化。
    """
    project = _bootstrap_ready_project(env, "j07")
    run_id = _create_instance(project)
    run_record = _run_record_rel(run_id)
    snapshot = f".wf/workflow-runs/{run_id}/definition.md"
    plan = _terminate_plan(project, run_id, [], name="empty.json")
    partial = _write_json(project, f".wf/.runtime/drafts/run/{run_id}-partial.json", [{
        "source": "human:tester", "at": "2026-12-14T00:00:00Z",
        "subject": [run_record], "choice": "commit",
        "reason": "只授权实例记录本身", "object_digest": f"run:{run_id}"}])
    first = project.wf("run", "terminate", "--run", run_id,
                       "--plan", plan, "--decision", partial, expect=None)
    records = list(first.fact("records") or [])
    H.check(records, f"授权不足的回执必须列出记录组（0.0.79 缺 facts.records）："
                     f"{first.text()[:800]}")
    H.check(snapshot in records, f"记录组必须包含定义快照：{records}")
    H.check(not _head_blob(project, run_record)
            or _head_text(project, snapshot) is not None,
            "不得提交声称 done 却不含定义快照的半份记录组")
    H.check(first.code != "WF_OK" or first.fact("persisted") is not True,
            f"授权不足时不得报完整持久化：{first.text()[:600]}")
    uncovered = json.dumps(first.facts, ensure_ascii=False)
    H.check(snapshot in uncovered, f"必须点名未被授权的路径：{uncovered[:800]}")
    H.check("run terminate" in (first.next or ""),
            f"必须给可执行的重入入口：{first.next!r}")

    # 补全授权后重入：记录与快照同一提交入库。
    full = _write_json(project, f".wf/.runtime/drafts/run/{run_id}-full.json", [{
        "source": "human:tester", "at": "2026-12-14T00:00:00Z",
        "subject": [run_record, snapshot], "choice": "commit",
        "reason": "授权完整记录组", "object_digest": f"run:{run_id}"}])
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                      "--decision", full)
    H.expect_equal(done.fact("persisted"), True, "补全授权后必须完整持久化")
    H.check(_head_blob(project, run_record), "实例记录必须入库")
    H.check(_head_text(project, snapshot) is not None, "定义快照必须入库")
    H.expect_equal(_record_porcelain(project), [], "记录面应干净")

    clone = _clean_clone(project, "j07-clone")
    H._deploy(clone)
    view = clone.wf("status", "--run", run_id)
    H.expect_equal((view.facts.get("run") or {}).get("complete"), True,
                   "干净克隆中的实例应完整")
    H.expect_equal(clone.wf("status").facts.get("pending_instances"), [],
                   "完整实例不应被列为待提交")

    return "异常终止的授权不足/部分提交/重入/克隆发现同口径"


def j08_record_content_identity(env):
    """J08：记录组提交失败后内容被改，旧路径授权不得自动覆盖新内容。

    原则：路径级授权只覆盖被授权的那份内容。归档/放弃在记录组提交之前把内容身份写进
    `task.json`；续做前逐字节核对，不一致即拒绝并给 `inspect` 出口；恢复原字节后可续做。
    """
    project = _bootstrap_ready_project(env, "j08")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修正 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "只改一行")
    decision = _archive_decision(project, task_id)
    hook = _record_commit_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",))
        H.expect_equal(failed.fact("stage"), "archive.record", "记录段失败的阶段事实")
    finally:
        os.remove(hook)
    record_rel = _archived_record_rel(project, task_id)
    H.check(_head_text(project, f"{record_rel}/task.json") is None,
            "准备：记录组应仍未入库")
    prd_path = project.path(record_rel, "prd.md")
    with open(prd_path, "r", encoding="utf-8") as handle:
        original = handle.read()
    with open(prd_path, "w", encoding="utf-8") as handle:
        handle.write(original + "\n## 失败之后追加\n\n这段内容没有经过原归档授权。\n")
    before_head = project.git("rev-parse", "HEAD").stdout.strip()

    resumed = project.wf("archive", "--task", task_id, expect=None)
    H.check(resumed.code != "WF_OK"
            or (resumed.fact("archive_persisted") or {}).get("persisted") is not True,
            f"记录组内容变化后不得用原授权续做：{resumed.text()[:800]}")
    H.check("inspect" in (resumed.next or ""),
            f"拒绝时的下一步必须点名 inspect（不只是 facts.exits）：{resumed.next!r}")
    H.check("inspect" in json.dumps(resumed.facts, ensure_ascii=False),
            f"拒绝时必须给可诊断的出口：{resumed.text()[:800]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before_head,
                   "拒绝时不得产生提交")
    H.check(_head_text(project, f"{record_rel}/task.json") is None,
            "拒绝时不得提交记录组")

    with open(prd_path, "w", encoding="utf-8") as handle:
        handle.write(original)
    fixed = project.wf("archive", "--task", task_id)
    H.expect_equal(fixed.code, "WF_OK", "恢复原字节后应可续做")
    H.check((fixed.fact("archive_persisted") or {}).get("persisted") is True,
            f"恢复原字节后记录组必须真实入库：{fixed.text()[:800]}")
    H.check(_head_text(project, f"{record_rel}/task.json") is not None,
            "续做后记录组必须进入 HEAD")
    H.expect_equal(_record_porcelain(project), [], "续做后记录面应干净")

    # 正对照：没有内容变化时，失败后只凭任务 id 即可续做。
    control = _bootstrap_ready_project(env, "j08-control")
    control_created = control.wf("task-new", "--kind", "ordinary", "--title", "修正 add")
    control_task = control_created.fact("task_id")
    H.write_prd(control, control_created, BUGFIX_PRD)
    H.approve(control, control_task)
    control.wf("task-start", "--task", control_task)
    with open(control.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    control.wf("task-check", "--task", control_task, "--self-review", "只改一行")
    control_decision = _archive_decision(control, control_task)
    hook = _record_commit_hook(control)
    try:
        control.wf("archive", "--task", control_task, "--from-draft", control_decision,
                   "--quote", "确认收工", "--source", "human:tester",
                   expect="WF_PERSISTENCE_FAILED",
                   allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    control_done = control.wf("archive", "--task", control_task)
    H.expect_equal(control_done.code, "WF_OK", "无内容变化的续做必须成功")
    H.check((control_done.fact("archive_persisted") or {}).get("persisted") is True,
            "无内容变化的续做必须真实入库")
    return "记录组内容身份绑定生效：变化被拒、恢复后可续做；无变化续做正常"


# =============================================================== 2026-12-14 K 系列
#
# 作者侧独立验收基线（wf 0.0.80）。构造一律走真实隔离项目 + 部署后的公开 CLI；
# 故障注入只改 Git 侧（hook / 既有文件字节），不改 task.json / run.json 推进状态。
# 每个场景都先断言前置（T02），再断言业务承诺；产品回显一律用 Git 独立事实复核。

SINGLE_ARTIFACT_DEFINITION = """# 单步工作流：必需实例产物

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "single-artifact",
  "content_version": 1,
  "purpose": "验证必需 step_artifact 的内容身份",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "写用例说明", "task_kind": "ordinary",
     "goal": "在实例产物区写 cases.md，并给 calc 补一行注释",
     "outputs": [{"id": "cases", "kind": "step_artifact", "path": "cases.md",
                  "description": "用例说明", "required": true}],
     "acceptance": [{"id": "a1", "statement": "说明已落盘且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```
"""


def _artifact_rel(run_id, step_id="s1"):
    return f".wf/workflow-runs/{run_id}/artifacts/{step_id}/cases.md"


def _write_cases(project, run_id, text):
    rel = _artifact_rel(run_id)
    target = project.path(rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)
    return rel


def _step_artifact_digest(project, run_id, step_id="s1", output="cases"):
    """步骤记录里该实例产物的落点与摘要（只读核对，不用于推进状态）。"""
    run = _read_json(project, _run_record_rel(run_id))
    result = (run.get("step_results") or {}).get(step_id) or {}
    for item in result.get("outputs") or []:
        if isinstance(item, dict) and item.get("id") == output \
                and item.get("kind") == "step_artifact":
            return item.get("path"), item.get("digest")
    H.fail(f"步骤 {step_id} 的记录没有声明产物 {output}：{json.dumps(result, ensure_ascii=False)[:800]}")


def _create_artifact_run(env, name):
    """单步实例：产物 cases.md（v1）→ Check/归档/推进，返回 (project, run_id, task_id)。"""
    project = _bootstrap_ready_project(env, name)
    run_id = _create_run(project, "single-artifact", SINGLE_ARTIFACT_DEFINITION)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_prd(project, task_id, "写用例说明",
                       "在实例产物区写 cases.md，并给 calc 补一行注释。")
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    _write_cases(project, run_id, "# 用例说明 v1\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = project.wf("task-check", "--task", task_id, "--self-review",
                         "实例产物已落盘，既有测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "产物步骤的 Check phase")
    H.archive(project, task_id, draft_name="finish.json")
    project.wf("run", "advance", "--run", run_id)

    # 前置：步骤记录确实记下了 v1 的摘要，且该产物还不在 HEAD（0.0.80 的真实形态）。
    path, digest = _step_artifact_digest(project, run_id)
    H.expect_equal(path, _artifact_rel(run_id), "步骤记录的产物落点")
    H.expect_equal(digest, "sha256:" + _sha256_file(project.path(path)),
                   "步骤记录的产物摘要必须对应 v1 字节")
    H.check(_head_text(project, path) is None,
            "准备：实例产物在 run finish 之前不应已在 HEAD")
    return project, run_id, task_id


def _artifact_record_digest(project, run_id, step_id="s1", output="cases"):
    return _step_artifact_digest(project, run_id, step_id, output)[1]


def _head_bytes(project, rel):
    """HEAD 里该路径的原始字节（不经文本模式，换行转换不影响身份）。"""
    done = subprocess.run(["git", "-c", "core.quotePath=false", "show", f"HEAD:{rel}"],
                          cwd=project.root, capture_output=True)
    return done.stdout if done.returncode == 0 else None


def _head_artifact_digest(project, run_id):
    payload = _head_bytes(project, _artifact_rel(run_id))
    if payload is None:
        return None
    return "sha256:" + _sha256_file_bytes(payload)


def _sha256_file_bytes(payload):
    import hashlib
    return hashlib.sha256(payload).hexdigest()


def _assert_no_false_completion(project, run_id, label):
    """实例记录不得以 done 提交，且任何入口都不得声称完整完成（唯一判据）。"""
    record_rel = _run_record_rel(run_id)
    H.check(_head_blob(project, record_rel) is None,
            f"{label}：必需产物与记录摘要不符时不得提前产生声明完成的 Git 提交")
    view = project.wf("status", "--run", run_id, expect=None)
    run_facts = view.facts.get("run") or {}
    H.check(run_facts.get("complete") is not True,
            f"{label}：完成语义不得成立（complete={run_facts.get('complete')}）")
    H.check("已完成" not in (view.next or ""),
            f"{label}：不得把未闭合的实例说成已完成：{view.next!r}")


def _assert_resumed_complete(project, run_id, label):
    record_rel = _run_record_rel(run_id)
    head = _head_text(project, record_rel)
    H.check(head is not None, f"{label}：恢复原字节后实例记录必须入库")
    run = json.loads(head)
    H.expect_equal((run.get("action") or {}).get("state"), "done",
                   f"{label}：HEAD 实例动作状态")
    return run


def k01a_required_artifact_changed_after_failed_finish(env):
    """K01-A：记录组提交失败后必需产物被改，仅凭实例 id 重入。

    0.0.80：`run finish` 把 done 写进 HEAD 时只排除"摘要已变"的产物（不进本次提交），
    却仍提交实例记录与快照 → HEAD 出现声称完成、缺必需产物的半份记录组；工作树回
    persisted=false，干净克隆却 complete=true/persisted=true。原字节恢复后可正常收尾。
    """
    # 0.0.79 对照：同一 A 场景不会产生半份完成提交（该版本在记录组提交失败后重入
    # 不会写 done 进 HEAD）。这是版本差异证据，不随当前候选改变。
    old = _env_at(env, "wf-v0.0.79")
    old_project, old_run, _old_task = _create_artifact_run(old, "k01a-v079")
    old_decision, _old_records = _finish_decision(old_project, old_run)
    old_hook = _run_record_hook(old_project)
    try:
        old_first = _run_finish_failed(old_project, old_run, old_decision)
        H.expect_equal(old_first.fact("stage"), "run.record",
                       "0.0.79 对照：故障必须停在记录组提交段")
    finally:
        os.remove(old_hook)
    _write_cases(old_project, old_run, "# 用例说明 v2\n")
    old_head = old_project.git("rev-parse", "HEAD").stdout.strip()
    old_resumed = old_project.wf("run", "finish", "--run", old_run, expect=None)
    H.check(_head_blob(old_project, _run_record_rel(old_run)) is None,
            "0.0.79 对照：产物变化后重入不得产生半份完成提交")
    H.check(old_resumed.fact("persisted") is not True,
            "0.0.79 对照：不得宣称完整持久化")
    H.expect_equal(old_project.git("rev-parse", "HEAD").stdout.strip(), old_head,
                   "0.0.79 对照：不得产生新提交")

    project, run_id, _task = _create_artifact_run(env, "k01a")
    artifact_rel = _artifact_rel(run_id)
    decision, records = _finish_decision(project, run_id)
    H.check(artifact_rel in records, f"记录组必须包含必需实例产物：{records}")
    hook = _run_record_hook(project)
    try:
        failed = _run_finish_failed(project, run_id, decision)
        H.expect_equal(failed.fact("stage"), "run.record",
                       "注入故障必须真的停在记录组提交段")
        H.check(_head_text(project, _run_record_rel(run_id)) is None,
                "故障后实例记录不应已在 HEAD")
    finally:
        os.remove(hook)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()

    _write_cases(project, run_id, "# 用例说明 v2\n")
    resumed = project.wf("run", "finish", "--run", run_id, expect=None)
    H.check(resumed.fact("persisted") is not True,
            f"产物与已固定摘要不符时不得报告完整持久化：{resumed.text()[:600]}")
    _assert_no_false_completion(project, run_id, "K01-A 重入")
    view = project.wf("status", "--run", run_id)
    H.check((view.facts.get("run") or {}).get("complete") is not True,
            "原目录的完成语义不得成立")

    clone = _clean_clone(project, "k01a-clone")
    H._deploy(clone)
    clone_view = clone.wf("status", "--run", run_id, expect=None)
    H.expect_equal((clone_view.facts.get("run") or {}).get("complete"),
                   (view.facts.get("run") or {}).get("complete"),
                   "干净克隆与原目录的完成语义必须一致")
    H.check(_clone_text(clone, artifact_rel) is None,
            "干净克隆里不应出现未提交的实例产物")

    # 恢复原字节：同一实例只凭 id 重入必须正常收尾，且重复执行不产生新提交。
    _write_cases(project, run_id, "# 用例说明 v1\n")
    done = project.wf("run", "finish", "--run", run_id, expect=None)
    H.expect_equal(done.fact("persisted"), True,
                   "恢复原字节后必须正常收尾（0.0.80 的半份提交不得固化）")
    _assert_resumed_complete(project, run_id, "K01-A 恢复")
    H.expect_equal(_head_artifact_digest(project, run_id),
                   _artifact_record_digest(project, run_id),
                   "入库的产物字节必须等于步骤记录的摘要")
    settled_head = project.git("rev-parse", "HEAD").stdout.strip()
    again = project.wf("run", "finish", "--run", run_id, expect=None)
    H.expect_equal(again.fact("persisted"), True, "已收尾实例的重入应返回只读结论")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), settled_head,
                   "重复执行不得产生额外提交")
    clone2 = _clean_clone(project, "k01a-clone2")
    H._deploy(clone2)
    H.expect_equal((clone2.wf("status", "--run", run_id).facts.get("run") or {}).get("complete"),
                   True, "收尾后干净克隆必须完整")
    H.check(_clone_text(clone2, artifact_rel) is not None,
            "收尾后干净克隆必须包含必需实例产物")

    return ("摘要不符的必需产物阻止完成且不产生半份提交；恢复原字节后可收尾；"
            "重复执行无新提交；克隆与原目录同结论；0.0.79 对照无半份提交")


def k01b_required_artifact_changed_before_authorization(env):
    """K01-B：记录组提交失败后改必需产物，再用提交前生成的决定重入。

    逐次提交授权已退役，结案主决定即授权固定记录组；内容身份仍逐路径核对：
    0.0.80 会把已变化的必需产物排除在提交外，形成"声称完成但缺必需产物"的历史。
    """
    project, run_id, _task = _create_artifact_run(env, "k01b")
    artifact_rel = _artifact_rel(run_id)
    hook = _run_record_hook(project)
    try:
        first = _run_finish_failed(project, run_id)
    finally:
        os.remove(hook)
    H.check(_head_text(project, _run_record_rel(run_id)) is None,
            "提交失败时不得提交实例记录")
    decision, records = _finish_decision(project, run_id, name="late.json")
    H.check(artifact_rel in records, f"原记录组必须包含必需产物：{records}")

    _write_cases(project, run_id, "# 用例说明 v2\n")
    resumed = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                         expect=None)
    H.check(resumed.fact("persisted") is not True,
            f"原授权不得覆盖已变化的必需产物：{resumed.text()[:600]}")
    _assert_no_false_completion(project, run_id, "K01-B 原授权重入")

    clone = _clean_clone(project, "k01b-clone")
    H._deploy(clone)
    view = project.wf("status", "--run", run_id)
    clone_view = clone.wf("status", "--run", run_id, expect=None)
    H.expect_equal((clone_view.facts.get("run") or {}).get("complete"),
                   (view.facts.get("run") or {}).get("complete"),
                   "干净克隆与原目录的完成语义必须一致")

    _write_cases(project, run_id, "# 用例说明 v1\n")
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                      expect=None)
    H.expect_equal(done.fact("persisted"), True, "恢复原字节后必须正常收尾")
    H.expect_equal(_head_artifact_digest(project, run_id),
                   _artifact_record_digest(project, run_id),
                   "入库的产物字节必须等于步骤记录的摘要")
    return "原记录组授权不覆盖后来变化的必需产物；恢复原字节后可正常收尾"


def k01c_required_artifact_committed_by_user(env):
    """K01-C：提交失败后待提交期间，用户把改后的产物独立提交进 HEAD，再用旧决定重入。

    0.0.80：产物摘要在 HEAD 里是 v2（与步骤记录 v1 不同），却被 `_head_satisfied`
    当成"已在 HEAD 满足"直接放行 → persisted=true/complete=true。已提交但内容不正确
    不能视为已满足。
    """
    project, run_id, _task = _create_artifact_run(env, "k01c")
    artifact_rel = _artifact_rel(run_id)
    hook = _run_record_hook(project)
    try:
        _run_finish_failed(project, run_id)
    finally:
        os.remove(hook)
    decision, _records = _finish_decision(project, run_id, name="late.json")

    _write_cases(project, run_id, "# 用例说明 v2\n")
    project.git("add", "--force", artifact_rel)
    project.git("commit", "-qm", "user commits cases v2")
    H.expect_equal(_head_text(project, artifact_rel), "# 用例说明 v2\n",
                   "准备：用户独立提交的产物必须是 v2")
    recorded = _artifact_record_digest(project, run_id)
    H.check(_head_artifact_digest(project, run_id) != recorded,
            "准备：HEAD 里的产物摘要必须与步骤记录的摘要不同")

    resumed = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                         expect=None)
    if resumed.fact("persisted") is True or (
            (project.wf("status", "--run", run_id).facts.get("run") or {}).get("complete")
            is True):
        H.expect_equal(_head_artifact_digest(project, run_id), recorded,
                       "已提交但内容与记录摘要不同，不能视为已满足")
    _assert_no_false_completion(project, run_id, "K01-C 已提交的错误内容")

    # 恢复原字节：必须能把与记录摘要一致的那一版提交进 HEAD 并正常收尾。
    _write_cases(project, run_id, "# 用例说明 v1\n")
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                      expect=None)
    H.expect_equal(done.fact("persisted"), True, "恢复原字节后必须正常收尾")
    H.expect_equal(_head_artifact_digest(project, run_id), recorded,
                   "HEAD 里最终必须是步骤记录的那一版产物")
    return "与记录摘要不符的已提交产物不得视为已满足；恢复原字节后可收尾"


ALTERNATE_DEFINITION = DEFINITION.replace(
    '"content_version": 1', '"content_version": 2').replace(
    "演示一条最小顺序工作流：一个普通任务步骤",
    "另一份静态合法定义：一个普通任务步骤")


def _create_snapshot_run(env, name, eol=False):
    """单步实例（无实例产物）：先提交定义源，返回 (project, run_id, snapshot_rel, digest)。"""
    project = _bootstrap_ready_project(env, name)
    source_rel = _source_rel()
    _write_source(project, DEFINITION)
    project.git("add", source_rel)
    project.git("commit", "-qm", "user workflow definition v1")
    if eol:
        with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
            handle.write("*.md text eol=crlf\n")
        project.git("add", ".gitattributes")
        project.git("commit", "-qm", "text conversion: *.md eol=crlf")
    run_id = _create_instance_only(project)
    task_id, decision, records = _complete_single_step_run(project, run_id)
    snapshot_rel = f".wf/workflow-runs/{run_id}/definition.md"
    H.check(snapshot_rel in records,
            f"记录组必须包含固定的定义快照：{records}")
    run = _read_json(project, _run_record_rel(run_id))
    digest = (run.get("definition") or {}).get("digest")
    H.check(digest, "实例记录必须固定定义快照摘要")
    H.expect_equal(digest, "sha256:" + _sha256_file(project.path(snapshot_rel)),
                   "准备：快照字节必须等于记录摘要")
    return project, run_id, snapshot_rel, digest, decision


def _assert_snapshot_identity(project, run_id, snapshot_rel, label):
    """实例 JSON 的 definition.digest 必须等于 Git 快照（HEAD 优先）的字节摘要。"""
    run_head = _head_bytes(project, _run_record_rel(run_id))
    H.check(run_head is not None, f"{label}：实例记录必须已在 HEAD")
    recorded = (json.loads(run_head).get("definition") or {}).get("digest")
    H.check(recorded, f"{label}：HEAD 实例记录必须固定快照摘要")
    snapshot = _head_bytes(project, snapshot_rel)
    H.check(snapshot is not None, f"{label}：定义快照必须已在 HEAD")
    H.expect_equal("sha256:" + _sha256_file_bytes(snapshot), recorded,
                   f"{label}：HEAD 里定义快照的字节必须等于实例记录的摘要")


def _assert_snapshot_not_falsely_complete(project, run_id, snapshot_rel, expected_digest, label):
    """摘要不符时：不得提交替换后的快照，也不得声称实例完整完成。"""
    head_run = _head_bytes(project, _run_record_rel(run_id))
    if head_run is not None:
        run = json.loads(head_run)
        snapshot = _head_bytes(project, snapshot_rel)
        current = "sha256:" + _sha256_file_bytes(snapshot) if snapshot is not None else None
        if current != expected_digest:
            H.fail(f"{label}：摘要不符时不得宣称实例正常完整完成"
                   f"（HEAD 快照摘要 {current} != 记录 {expected_digest}，"
                   f"action={((run.get('action') or {}).get('state'))}）")
    view = project.wf("status", "--run", run_id, expect=None)
    run_facts = view.facts.get("run") or {}
    H.check(run_facts.get("complete") is not True,
            f"{label}：快照摘要不符时完成语义不得成立（complete={run_facts.get('complete')}）")
    H.check("已完成" not in (view.next or ""),
            f"{label}：不得把快照损坏的实例说成已完成：{view.next!r}")


def k02_fixed_snapshot_content_identity(env):
    """K02：固定定义快照的内容身份（正常 / 缺失 / 被替换 / 定义源独立漂移 / eol 转换）。

    0.0.80：记录组提交失败后把 `definition.md` 换成另一份静态合法定义，仅凭实例 id 重入
    会提交新快照并宣称完成；实例 JSON 的 `definition.digest` 与 Git 快照不一致。
    定义源的正常独立漂移必须与固定快照损坏分开处理（前者排除、后者阻断）。
    """
    # 1) 正常快照：入库且摘要一致。
    normal, normal_run, normal_snap, normal_digest, normal_dec = _create_snapshot_run(env, "k02-normal")
    finished = normal.wf("run", "finish", "--run", normal_run, "--decision", normal_dec)
    H.expect_equal(finished.fact("persisted"), True, "正常快照必须完整收尾")
    _assert_snapshot_identity(normal, normal_run, normal_snap, "K02 正常快照")
    H.expect_equal((normal.wf("status", "--run", normal_run).facts.get("run") or {}).get("complete"),
                   True, "正常快照的实例必须完整")

    # 2) 被替换的快照：记录组提交失败后换成另一份静态合法定义，只凭 id 重入。
    replaced, replaced_run, replaced_snap, replaced_digest, replaced_dec = \
        _create_snapshot_run(env, "k02-replaced")
    hook = _run_record_hook(replaced)
    try:
        failed = _run_finish_failed(replaced, replaced_run, replaced_dec)
        H.expect_equal(failed.fact("stage"), "run.record",
                       "注入故障必须真的停在记录组提交段")
    finally:
        os.remove(hook)
    with open(replaced.path(replaced_snap), "r", encoding="utf-8") as handle:
        H.expect_equal(handle.read(), DEFINITION, "准备：工作树里的快照仍是原始 v1")
    with open(replaced.path(replaced_snap), "w", encoding="utf-8") as handle:
        handle.write(ALTERNATE_DEFINITION)
    H.check(ALTERNATE_DEFINITION != DEFINITION, "准备：替换后的快照必须是另一份静态合法定义")
    resumed = replaced.wf("run", "finish", "--run", replaced_run, expect=None)
    H.check(resumed.fact("persisted") is not True,
            f"快照摘要不符时不得报告完整持久化：{resumed.text()[:600]}")
    _assert_snapshot_not_falsely_complete(replaced, replaced_run, replaced_snap,
                                          replaced_digest, "K02 被替换快照")
    # 恢复原快照后可继续。
    with open(replaced.path(replaced_snap), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    done = replaced.wf("run", "finish", "--run", replaced_run, expect=None)
    H.expect_equal(done.fact("persisted"), True, "恢复原快照后必须正常收尾")
    _assert_snapshot_identity(replaced, replaced_run, replaced_snap, "K02 恢复后的快照")

    # 3) 缺失的快照：缺件必须阻断完成并如实列出，不得提交半份记录组。
    missing, missing_run, missing_snap, missing_digest, missing_dec = \
        _create_snapshot_run(env, "k02-missing")
    hook = _run_record_hook(missing)
    try:
        _run_finish_failed(missing, missing_run, missing_dec)
    finally:
        os.remove(hook)
    os.remove(missing.path(missing_snap))
    gone = missing.wf("run", "finish", "--run", missing_run, expect=None)
    H.check(gone.fact("persisted") is not True, "快照缺失时不得报告完整持久化")
    H.check(missing_snap in (gone.fact("missing_files") or []),
            f"缺件回执必须点名定义快照：{gone.fact('missing_files')}")
    H.check(_head_blob(missing, _run_record_rel(missing_run)) is None,
            "快照缺失时不得提交实例记录")
    H.check((missing.wf("status", "--run", missing_run).facts.get("run") or {}).get("complete")
            is not True, "快照缺失时完成语义不得成立")
    with open(missing.path(missing_snap), "w", encoding="utf-8") as handle:
        handle.write(DEFINITION)
    healed = missing.wf("run", "finish", "--run", missing_run, expect=None)
    H.expect_equal(healed.fact("persisted"), True, "补回原快照后必须正常收尾")
    _assert_snapshot_identity(missing, missing_run, missing_snap, "K02 补回的快照")

    # 4) 定义源的正常独立漂移：排除在本次记录组外，但实例仍可正常收尾。
    drift, drift_run, drift_snap, drift_digest, drift_dec = \
        _create_snapshot_run(env, "k02-drift")
    hook = _run_record_hook(drift)
    try:
        _run_finish_failed(drift, drift_run, drift_dec)
    finally:
        os.remove(hook)
    edited = _edit_definition(DEFINITION)
    _write_source(drift, edited)
    drifted = drift.wf("run", "finish", "--run", drift_run, expect=None)
    H.expect_equal(drifted.fact("persisted"), True,
                   "定义源漂移只排除该源，不阻断实例收尾（与快照损坏不同）")
    H.check(drifted.fact("definition_source_drifted"),
            "必须如实报告定义源已独立漂移")
    H.expect_equal((drifted.fact("definition_source") or {}).get("included"), False,
                   "漂移的定义源不得进入本次提交")
    H.check(_head_text(drift, _source_rel()) != edited,
            "漂移的定义源不得被旧授权提交")
    _assert_snapshot_identity(drift, drift_run, drift_snap, "K02 漂移后的固定快照")

    # 5) 工作树内容转换对照（*.md text eol=crlf）：干净克隆按 Git 内容身份识别快照，
    #    不得把换行转换当成"无法认可快照"，也不得与"完整完成"同时成立。
    eol, eol_run, eol_snap, eol_digest, eol_dec = _create_snapshot_run(env, "k02-eol", eol=True)
    eol_done = eol.wf("run", "finish", "--run", eol_run, "--decision", eol_dec)
    H.expect_equal(eol_done.fact("persisted"), True, "eol 项目的正常收尾")
    clone = _clean_clone(eol, "k02-eol-clone")
    H._deploy(clone)
    clone_worktree = open(clone.path(eol_snap), "rb").read()
    clone_head = _head_bytes(clone, eol_snap)
    H.check(b"\r\n" in clone_worktree,
            "准备：eol=crlf 的克隆工作树必须真的带 CRLF（内容转换生效）")
    H.check(clone_worktree != clone_head,
            "准备：克隆工作树字节与 HEAD blob 必须不同")
    H.expect_equal("sha256:" + _sha256_file_bytes(clone_head), eol_digest,
                   "克隆里的快照身份必须按 Git 内容（HEAD）认可")
    original_complete = (eol.wf("status", "--run", eol_run).facts.get("run") or {}).get("complete")
    clone_complete = (clone.wf("status", "--run", eol_run).facts.get("run") or {}).get("complete")
    H.expect_equal(clone_complete, original_complete,
                   "eol 克隆与原目录的完成语义必须一致")
    H.check(not (clone_complete is True
                 and "sha256:" + _sha256_file_bytes(clone_head) != eol_digest),
            "不得同时出现无法认可快照却宣称实例正常完整完成")
    return ("正常/缺失/被替换的快照与定义源漂移分别处置；eol 克隆按 Git 内容身份认可快照")


PREVIOUS_DEFINITION = DEFINITION.replace(
    "演示一条最小顺序工作流：一个普通任务步骤",
    "上一版定义（v0）：一个普通任务步骤")


def _prepare_index_case(env, name, case):
    """K03 的六种索引形态（定义源路径）：HEAD / Index / WorkingTree 三份独立身份。"""
    project = _bootstrap_ready_project(env, name)
    rel = _source_rel()
    _write_source(project, DEFINITION)
    if case in ("A", "D", "E", "F"):
        project.git("add", rel)
        project.git("commit", "-qm", "user workflow definition v1")
    run_id = _create_instance_only(project)
    _task, decision, records = _complete_single_step_run(project, run_id)
    H.check(rel in records, f"K03-{case}：记录组必须包含定义源：{records}")
    edited = _edit_definition(DEFINITION)

    if case == "A":
        # HEAD=v1 / Index=v2 / WorkingTree=v1（用户独立暂存后把工作树改回原字节）。
        _write_source(project, edited)
        project.git("add", rel)
        _write_source(project, DEFINITION)
        expected = "head_index_worktree"
    elif case == "B":
        # HEAD=v0 / Index=v2 / WorkingTree=v1，三份内容确实不同。
        _write_source(project, PREVIOUS_DEFINITION)
        project.git("add", rel)
        project.git("commit", "-qm", "user workflow definition v0")
        _write_source(project, edited)
        project.git("add", rel)
        _write_source(project, DEFINITION)
        expected = "three_distinct"
    elif case == "C":
        # HEAD 不存在 / Index=v2 / WorkingTree=v1。
        _write_source(project, edited)
        project.git("add", rel)
        _write_source(project, DEFINITION)
        expected = "untracked_head"
    elif case == "D":
        # HEAD=v1 / Index 已暂存删除 / WorkingTree 仍有同名 v1（同一记录路径）。
        project.git("rm", "--cached", "-q", rel)
        expected = "staged_delete"
    elif case == "E":
        expected = "clean"
    elif case == "F":
        expected = "clean"
        with open(project.path("other.txt"), "w", encoding="utf-8") as handle:
            handle.write("无关的暂存修改\n")
        project.git("add", "other.txt")
        H.check(_index_entry(project, "other.txt"), "K03-F：无关文件必须已暂存")
    else:
        raise RuntimeError(f"未知 K03 形态：{case}")
    ids = _assert_prepared(project, rel, expected, f"K03-{case} 准备")
    return project, run_id, decision, rel, ids


def _assert_index_kept(project, rel, ids, label):
    H.expect_equal(_index_entry(project, rel), ids["index"],
                   f"{label}：用户独立暂存内容不得被静默清除")


def _k03_outcome(project, run_id, rel, ids, result, label, head_before, must_complete):
    _assert_index_kept(project, rel, ids, label)
    persisted = result.fact("persisted")
    head_run = _head_blob(project, _run_record_rel(run_id))
    if persisted is True:
        H.check(head_run is not None, f"{label}：报 persisted=true 时实例记录必须在 HEAD")
        H.expect_equal(result.fact("missing_records") or [], [],
                       f"{label}：完整持久化不得留有缺件")
        H.expect_equal(_head_text(project, rel), DEFINITION,
                       f"{label}：提交后的定义源必须是工作树那一版")
        commits = _commits_since(project, head_before)
        H.expect_equal(len(commits), 1, f"{label}：恰好产生一次记录组提交")
        H.check(any(_run_record_rel(run_id) in item["paths"] for item in commits),
                f"{label}：这次提交必须包含实例记录：{commits}")
    else:
        H.check(head_run is None,
                f"{label}：不得留下声明完成却未完整持久化的半份提交")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                       f"{label}：阻断时不得产生任何提交")
        H.check(bool(result.code and result.code.startswith("WF_")),
                f"{label}：阻断必须给出明确业务码：{result.code}")
        H.check(result.code != "WF_OK",
                f"{label}：persisted=false 不得返回 WF_OK：{result.text()[:600]}")
        H.check(result.tier != "pass",
                f"{label}：persisted=false 不得是 pass 档：tier={result.tier}")
        H.check(result.returncode != 0,
                f"{label}：persisted=false 的退出码必须非 0：rc={result.returncode}")
        H.expect_equal(result.fact("persisted"), False,
                       f"{label}：失败回执必须保留 persisted=false")
        H.check(bool(result.next),
                f"{label}：阻断必须给出可执行的下一步：{result.next!r}")
    if must_complete:
        H.expect_equal(persisted, True,
                       f"{label}：没有独立修改/已在 HEAD 满足时必须可完成")


def _k03_attempt(env, name, case, fault, must_complete):
    project, run_id, decision, rel, ids = _prepare_index_case(env, name, case)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    if fault:
        hook = _run_record_hook(project)
        try:
            failed = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                                expect=None)
        finally:
            os.remove(hook)
        if failed.code == "WF_PERSISTENCE_FAILED" and failed.fact("stage") == "run.record":
            H.expect_equal(failed.fact("stage"), "run.record",
                           f"K03-{case}：注入故障必须真的停在记录组提交段")
            H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                           "提交失败不得产生新提交")
            H.check(_head_blob(project, _run_record_rel(run_id)) is None,
                    "提交失败时实例记录不应已在 HEAD")
            H.expect_equal(failed.fact("persisted"), False,
                           f"K03-{case}：提交失败回执必须保留 persisted=false")
            _missing_now = failed.fact("missing_records")
            H.check(isinstance(_missing_now, list),
                    f"K03-{case}：提交失败回执必须给出 missing_records：{failed.facts}")
            H.check(_run_record_rel(run_id) in (_missing_now or []),
                    f"K03-{case}：未入库的实例记录必须出现在 missing_records：{_missing_now}")
            H.check(failed.fact("proven_violation") is not True,
                    f"K03-{case}：hook 拒绝候选不得报成已落地违规：{failed.facts}")
            _assert_index_kept(project, rel, ids, f"K03-{case} 提交失败后")
        else:
            # 独立暂存与业务授权混合时允许**在提交之前**明确阻断：这样故障永远不会
            # 发生（没有可恢复的提交段），但必须先证明现场没被改动。
            H.check(failed.code and failed.code.startswith("WF_"),
                    f"K03-{case}：未发生提交时必须是明确的业务阻断：{failed.code}")
            H.check(failed.code != "WF_OK" and failed.tier != "pass"
                    and failed.returncode != 0,
                    f"K03-{case}：提交前阻断也不得报 WF_OK/pass/退出码 0："
                    f"code={failed.code} tier={failed.tier} rc={failed.returncode}")
            H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                           "阻断时不得产生提交")
            H.check(_head_blob(project, _run_record_rel(run_id)) is None,
                    "阻断时不得留下实例记录")
            _assert_index_kept(project, rel, ids, f"K03-{case} 提交前阻断")
        result = project.wf("run", "finish", "--run", run_id, expect=None)
        label = f"K03-{case} 失败后恢复"
    else:
        result = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                            expect=None)
        label = f"K03-{case} 首次正常提交"
    _k03_outcome(project, run_id, rel, ids, result, label, head_before, must_complete)

    if result.fact("persisted") is True:
        settled = project.git("rev-parse", "HEAD").stdout.strip()
        again = project.wf("run", "finish", "--run", run_id, expect=None)
        H.check(again.fact("persisted") is True, f"{label}：已收尾实例的重入应为只读结论")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), settled,
                       f"{label}：重复执行不得产生额外提交")
        H.expect_equal(_head_text(project, rel), DEFINITION,
                       f"{label}：重复执行不得改写定义源")
    if case == "F":
        H.check(_index_entry(project, "other.txt"),
                f"{label}：无关暂存文件必须保留在索引")
        H.check(_head_blob(project, "other.txt") is None,
                f"{label}：无关暂存文件不得被本次记录提交带上")


def _k03_both(env, name, case, must_complete):
    _k03_attempt(env, f"{name}-normal", case, fault=False, must_complete=must_complete)
    _k03_attempt(env, f"{name}-retry", case, fault=True, must_complete=must_complete)
    return f"K03-{case}：首次正常提交、提交失败、失败后恢复都按真实索引条目核对"


def k03a_head_index_worktree(env):
    """K03-A：HEAD=v1 / Index=v2 / WorkingTree=v1（已在 HEAD 满足，不得改索引）。"""
    return _k03_both(env, "k03a", "A", must_complete=True)


def k03b_three_distinct(env):
    """K03-B：HEAD=v0 / Index=v2 / WorkingTree=v1，三份内容确实不同。"""
    return _k03_both(env, "k03b", "B", must_complete=False)


def k03c_untracked_head(env):
    """K03-C：HEAD 不存在 / Index=v2 / WorkingTree=v1。"""
    return _k03_both(env, "k03c", "C", must_complete=False)


def k03d_staged_delete(env):
    """K03-D：HEAD=v1 / Index 已暂存删除 / WorkingTree 仍有同名 v1 未跟踪文件。"""
    return _k03_both(env, "k03d", "D", must_complete=False)


def k03e_clean(env):
    """K03-E：没有独立暂存，正常提交必须可完成。"""
    return _k03_both(env, "k03e", "E", must_complete=True)


def k03f_unrelated_staged(env):
    """K03-F：另有无关已暂存文件；正常提交可完成且不得带上它。"""
    return _k03_both(env, "k03f", "F", must_complete=True)


def _assert_closing_object(project, run_id, task_id, archived, label, required_normal=None):
    """结案快照的单个对象必须可移植、可独立核对（唯一判据）。"""
    run_head = _head_text(project, _run_record_rel(run_id))
    H.check(run_head is not None, f"{label}：实例记录必须已在 HEAD")
    run = json.loads(run_head)
    objects = (run.get("closing") or {}).get("objects")
    H.check(isinstance(objects, list) and objects,
            f"{label}：结案责任快照不得为空：{run.get('closing')}")
    entry = next((item for item in objects
                  if isinstance(item, dict) and item.get("task") == task_id), None)
    H.check(entry, f"{label}：结案快照必须点名任务 {task_id}：{objects}")
    H.expect_equal(entry.get("archived"), archived, f"{label}：对象归档状态")
    if required_normal is not None:
        H.expect_equal(entry.get("required_normal"), required_normal,
                       f"{label}：对象是否必须正常完成")
    if archived:
        rel = entry.get("record")
        H.check(isinstance(rel, str) and rel,
                f"{label}：已归档对象的记录引用必须存在：{entry}")
        H.check(not os.path.isabs(rel),
                f"{label}：记录引用必须是项目相对路径（实际 {rel!r}）")
        H.check(not rel.startswith(".."),
                f"{label}：记录引用不得逃出项目根（实际 {rel!r}）")
        payload = _head_bytes(project, rel)
        H.check(payload is not None,
                f"{label}：引用的记录必须真实存在于 Git HEAD：{rel}")
        digest = entry.get("record_digest")
        H.check(isinstance(digest, str) and digest.startswith("sha256:"),
                f"{label}：记录摘要必须非空（实际 {digest!r}）")
        H.expect_equal(digest, "sha256:" + _sha256_file_bytes(payload),
                       f"{label}：记录摘要必须能从目标记录独立计算验证")
    else:
        H.check(not entry.get("record"),
                f"{label}：结案时在途的对象不得声称记录引用：{entry}")
        H.check(not entry.get("record_digest"),
                f"{label}：结案时在途的对象不得声称记录摘要：{entry}")
    return entry


def k04_closing_responsibility_snapshot(env):
    """K04：结案责任快照的实际内容（相对路径 / 可独立核对的摘要 / 三类对象）。

    0.0.80：`closing.objects[].record` 是本机绝对路径、`record_digest` 为 null；
    干净克隆后无法按快照核对子记录。
    """
    # 1) 普通步骤任务：正常归档后结案。
    project = _bootstrap_ready_project(env, "k04-step")
    _write_source(project, DEFINITION)
    run_id = _create_instance_only(project)
    task_id, decision, _records = _complete_single_step_run(project, run_id)
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(done.fact("persisted"), True, "K04：普通步骤任务实例必须完整收尾")
    step_entry = _assert_closing_object(project, run_id, task_id, archived=True,
                                        label="K04 普通步骤任务", required_normal=True)

    # 干净克隆：同一份快照必须仍可独立核对。
    clone = _clean_clone(project, "k04-clone")
    H._deploy(clone)
    _assert_closing_object(clone, run_id, task_id, archived=True,
                           label="K04 干净克隆", required_normal=True)
    H.expect_equal((clone.wf("status", "--run", run_id).facts.get("run") or {}).get("complete"),
                   True, "K04：实例在克隆中仍应完整")

    # 3) 结案时被保留（keep）的任务：不属当前责任，但必须如实记录为在途。
    kept = _bootstrap_ready_project(env, "k04-kept")
    _write_source(kept, DEFINITION)
    kept_run = _create_instance_only(kept)
    kept.wf("run", "advance", "--run", kept_run)
    kept_task = _cursor_task_id(kept, kept_run)
    _instance_task_prd(kept, kept_task, "第一步：补说明注释",
                       "在 `src/calc.py` 顶部补一行说明注释，不改行为。")
    H.approve(kept, kept_task, draft_name="approve.json")
    kept.wf("task-start", "--task", kept_task)
    plan = _terminate_plan(kept, kept_run, [kept_task], choice="保留", name="keep.json")
    commit = _run_commit_decision(kept, kept_run, "保留任务后的终止记录组")
    terminated = kept.wf("run", "terminate", "--run", kept_run,
                         "--plan", plan, "--decision", commit)
    H.expect_equal(terminated.fact("persisted"), True, "K04：保留任务的实例必须完整结束")
    _assert_closing_object(kept, kept_run, kept_task, archived=False,
                           label="K04 保留任务")
    H.expect_equal((kept.wf("status", "--run", kept_run).facts.get("run") or {}).get("complete"),
                   True, "K04：结案时在途的保留任务不阻断实例完整")
    return "结案责任快照：相对记录路径、可独立验证的摘要、步骤/替换/保留三类对象"


def _env_at(env, deploy):
    """同一个临时根、指定运行时来源的环境视图（不负责清理）。"""
    return H.Environment(root=env.root, deploy=deploy)


def _closing_refs_verifiable(project, run_id):
    """HEAD 实例里每个已归档对象的结案引用是否可移植且摘要可独立核对。"""
    run_head = _head_text(project, _run_record_rel(run_id))
    H.check(run_head is not None, "实例记录必须已在 HEAD")
    objects = (json.loads(run_head).get("closing") or {}).get("objects") or []
    if not isinstance(objects, list):
        return False
    for entry in objects:
        if not isinstance(entry, dict) or not entry.get("archived"):
            continue
        rel = entry.get("record")
        digest = entry.get("record_digest")
        if not isinstance(rel, str) or not rel or os.path.isabs(rel):
            return False
        payload = _head_bytes(project, rel)
        if payload is None:
            return False
        if not isinstance(digest, str) or digest != "sha256:" + _sha256_file_bytes(payload):
            return False
    return True


def _l01_task(project, title, content, *, include_logs=False):
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    prd_path = H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(content)
    checked = project.wf("task-check", "--task", task_id, "--self-review", "单行修正")
    H.expect_equal(checked.position.get("phase"), "finish", f"{title}：Check 后进入 finish")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    flags = ("--include-check-logs",) if include_logs else ()
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel, *flags)
    return task_id, prd_path, project.fill_draft(draft.fact("written") or rel, "确认收工")


def _l02_commit_probe(project, marker):
    with open(project.path("notes.txt"), "a", encoding="utf-8") as handle:
        handle.write(marker + "\n")
    project.git("add", "notes.txt")
    project.git("commit", "-qm", marker)


def _inspect_run_closing(project, run_id):
    report = project.wf("inspect")
    return (report.fact("run_closings") or {}).get(run_id) or {}


def l02_shallow_history_provenance(env):
    """L02：浅历史/合并整合不得把边界提交误判成越权，也不得改写 done 记录。

    0.0.81 的 `_record_scope_problem` 在浅克隆里把边界提交当原始结案提交，
    `git show` 列出整棵树 → 宣称越权并建议 revert，重入还把已提交的 done 改成
    persist_pending。修复后：当前内容完整性照常成立；来源分级为 insufficient；
    真实越权（可归因到 head_before 的直接子提交）仍被检测。
    """
    project = _bootstrap_ready_project(env, "l02")
    run_id = _create_instance(project)
    task_id, decision, _records = _complete_single_step_run(project, run_id)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "L02 准备：实例必须完整收尾")
    record_rel = _run_record_rel(run_id)
    full = project.wf("status", "--run", run_id)
    full_evidence = _inspect_run_closing(project, run_id).get("record_scope_evidence") or {}
    H.expect_equal(full_evidence.get("state"), "verified",
                   f"完整历史里来源必须可证明：{full_evidence}")
    for index in range(3):
        _l02_commit_probe(project, f"post {index}")
    closing = project.git("log", "-1", "--format=%H", "--", record_rel).stdout.strip()
    H.check("wf-close-token:" in project.git("log", "-1", "--format=%B",
                                             closing).stdout,
            "L02 准备：结案提交必须带 wf-close-token trailer")
    H.check((json.loads(_head_text(project, record_rel)).get("closing") or {})
            .get("close_token"),
            "L02 准备：实例记录必须登记 closing.close_token")
    post_count = int(project.git("rev-list", "--count", f"{closing}..HEAD").stdout.strip() or "0")

    # 浅历史深度足够包含结案提交及其父提交：来源仍可证明（不能把所有浅克隆一律放宽）
    verified_depth = str(post_count + 2)
    clone = project.path("..", f"l02-depth-{verified_depth}")
    done = project.run_tool(["git", "clone", "-q", "--depth", verified_depth,
                             "file://" + project.root, clone])
    H.check(done.returncode == 0, f"L02 浅克隆 depth={verified_depth} 失败：{done.stderr}")
    verified_clone = H.Project(clone, deploy=env.deploy)
    H._deploy(verified_clone)
    view = verified_clone.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    H.expect_equal(run_facts.get("complete"), True,
                   f"L02 depth={verified_depth}：含结案父提交的浅克隆完成必须成立")
    evidence = _inspect_run_closing(verified_clone, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "verified",
                   f"L02 depth={verified_depth}：含结案父提交的浅历史仍可证明来源：{evidence}")

    for depth in ("1", "2", "3"):
        clone = project.path("..", f"l02-depth-{depth}")
        done = project.run_tool(["git", "clone", "-q", "--depth", depth,
                                 "file://" + project.root, clone])
        H.check(done.returncode == 0, f"L02 浅克隆 depth={depth} 失败：{done.stderr}")
        shallow = H.Project(clone, deploy=env.deploy)
        H._deploy(shallow)
        view = shallow.wf("status", "--run", run_id)
        run_facts = view.facts.get("run") or {}
        H.expect_equal(run_facts.get("complete"), True,
                       f"L02 depth={depth}：当前内容完整时完成必须成立")
        evidence = _inspect_run_closing(shallow, run_id).get("record_scope_evidence") or {}
        H.expect_equal(evidence.get("state"), "insufficient",
                       f"L02 depth={depth}：浅历史边界只能是证据不足：{evidence}")
        H.check("git revert" not in (view.next or ""),
                f"L02 depth={depth}：证据不足不得建议 revert：{view.next!r}")
        reentry = shallow.wf("run", "finish", "--run", run_id)
        H.expect_equal(reentry.fact("persisted"), True,
                       f"L02 depth={depth}：重入必须仍然完整")
        H.expect_equal(
            shallow.git("status", "--porcelain", "--", record_rel).stdout.strip(), "",
            f"L02 depth={depth}：重入不得修改已提交的 done 记录")

    # 合法 squash：从结案父提交建分支，把结案提交与后续业务提交一起压缩成一个新提交。
    # squash 提交的父仍是 action.head_before；只靠父子关系会把它误判成结案越权。
    squashed_dir = project.path("..", "l02-squash")
    done = project.run_tool(["git", "clone", "-q", "file://" + project.root, squashed_dir])
    H.check(done.returncode == 0, f"L02 压缩整合克隆失败：{done.stderr}")
    squashed = H.Project(squashed_dir, deploy=env.deploy)
    main_branch = squashed.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    closing_parent = project.git("rev-parse", closing + "^").stdout.strip()
    squashed.git("checkout", "-q", "-B", "squash", closing_parent)
    merged = squashed.git("merge", "--squash", main_branch)
    H.check(merged.returncode == 0, f"L02 压缩整合失败：{merged.stderr}")
    # 模拟 rebase --autosquash：新提交保留原结案提交的消息/trailer，但 committer 被改写
    squashed.git("commit", "-C", closing)
    H.check("wf-close-token:" in squashed.git("log", "-1", "--format=%B",
                                              "HEAD").stdout,
            "L02 autosquash：squash 提交必须保留原结案消息/trailer")
    H.expect_equal(squashed.git("rev-parse", "HEAD^").stdout.strip(), closing_parent,
                   "L02 压缩整合：squash 提交必须保留同一个父提交（head_before）")
    H._deploy(squashed)
    view = squashed.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    H.expect_equal(run_facts.get("complete"), True, "L02 压缩整合：内容完整，完成必须成立")
    evidence = _inspect_run_closing(squashed, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "insufficient",
                   f"L02 压缩整合：来源不可归因时只能是证据不足：{evidence}")
    H.check("git revert" not in (view.next or ""),
            f"L02 压缩整合：不得建议 revert：{view.next!r}")
    reentry = squashed.wf("run", "finish", "--run", run_id)
    H.expect_equal(reentry.fact("persisted"), True,
                   "L02 压缩整合：重入必须仍按内容完整性返回完成")
    H.expect_equal(squashed.git("status", "--porcelain", "--", record_rel).stdout.strip(), "",
                   "L02 压缩整合：重入不得改写已提交的 done 记录")

    # 真实默认 autosquash：`git commit --fixup <结案提交>` + `rebase -i --autosquash`。
    # 新结案提交保留原消息/trailer，但 committer 被 rebase 改写；不能把后续业务改动
    # 误判成结案越权，也不能在重入时把 done 改回 persist_pending。
    auto_dir = project.path("..", "l02-autosquash")
    done = project.run_tool(["git", "clone", "-q", "file://" + project.root, auto_dir])
    H.check(done.returncode == 0, f"L02 autosquash 克隆失败：{done.stderr}")
    auto = H.Project(auto_dir, deploy=env.deploy)
    with open(auto.path("after.txt"), "w", encoding="utf-8") as handle:
        handle.write("autosquash business change\n")
    auto.git("add", "after.txt")
    fixup = auto.git("commit", "--fixup", closing)
    H.check(fixup.returncode == 0, f"L02 autosquash fixup 失败：{fixup.stderr}")
    rebased = auto.run_tool(
        ["git", "-c", "sequence.editor=true", "rebase", "-i", "--autosquash",
         closing_parent],
        env={"GIT_SEQUENCE_EDITOR": "true", "GIT_EDITOR": "true"})
    H.check(rebased.returncode == 0,
            f"L02 autosquash rebase 失败：{rebased.stderr[-800:]}")
    rewritten = auto.git("rev-list", "--reverse", "HEAD", "--", record_rel
                         ).stdout.strip().splitlines()[0]
    H.check("wf-close-token:" in auto.git("log", "-1", "--format=%B",
                                          rewritten).stdout,
            "L02 autosquash：重写后的结案提交必须保留原消息/trailer")
    H.check("wf-close " not in auto.git("log", "-1", "--format=%cn",
                                       rewritten).stdout,
            "L02 autosquash：rebase 必须改写 committer（来源标记因此失效）")
    H.expect_equal(auto.git("rev-parse", rewritten + "^").stdout.strip(), closing_parent,
                   "L02 autosquash：重写后的结案提交仍可保留同一父提交")
    H._deploy(auto)
    view = auto.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    H.expect_equal(run_facts.get("complete"), True,
                   "L02 autosquash：内容完整时完成必须成立")
    evidence = _inspect_run_closing(auto, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "insufficient",
                   f"L02 autosquash：整合历史只能是证据不足：{evidence}")
    H.check("git revert" not in (view.next or ""),
            f"L02 autosquash：不得建议 revert：{view.next!r}")
    reentry = auto.wf("run", "finish", "--run", run_id)
    H.expect_equal(reentry.fact("persisted"), True,
                   "L02 autosquash：重入必须仍按内容完整性返回完成")
    H.expect_equal(auto.git("status", "--porcelain", "--", record_rel).stdout.strip(), "",
                   "L02 autosquash：重入不得改写已提交的 done 记录")
    return "浅历史 1/2/3 与压缩整合都按内容完整性判定完成，来源分级为证据不足"


def _loose_object_count(project):
    count = 0
    base = project.path(".git", "objects")
    for current, _dirs, files in os.walk(base):
        count += len(files)
    return count


def l03_readonly_does_not_persist_drafts(env):
    """L03：只读查询不得把用户未暂存的定义源草稿写进项目 Git 对象库。

    0.0.81 的 `runs._repo_form_digest` 用 `git hash-object -w` 读仓库形态字节：
    `status` / `status --run` / `gate` / `run locate` / `finish --draft` 任意一次
    都会让 `git cat-file -e <blob>` 从失败变成成功。修复后对象只写进进程私有临时目录，
    读完即删；CRLF/过滤器语义不变。
    """
    project = _bootstrap_ready_project(env, "l03")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("*.md text eol=crlf\n")
    project.git("add", ".gitattributes")
    project.git("commit", "-qm", "attributes")
    run_id = _create_instance(project)
    _task, decision, _records = _complete_single_step_run(project, run_id)
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "L03 准备：实例必须完整收尾")
    source = ".wf/user-workflows/demo-flow.md"
    draft = "# demo\r\n\r\nuser draft after closing\r\n"
    with open(project.path(source), "wb") as handle:
        handle.write(draft.encode("utf-8"))
    blob = project.run_tool(["git", "hash-object", f"--path={source}", "--", source]) \
        .stdout.strip()
    H.check(blob, "L03 夹具：必须能算出草稿的 git 对象 id")
    H.check(project.git("cat-file", "-e", blob, check_ok=False).returncode != 0,
            "L03 夹具前提：草稿对象必须还不在项目对象库")
    before = _loose_object_count(project)
    for argv in (("status",),
                 ("status", "--run", run_id),
                 ("gate",),
                 ("gate", "--run", run_id),
                 ("run", "locate", "--run", run_id),
                 ("run", "finish", "--run", run_id, "--draft")):
        project.wf(*argv)
    H.check(project.git("cat-file", "-e", blob, check_ok=False).returncode != 0,
            "L03：只读查询把用户草稿写进了项目 Git 对象库")
    H.expect_equal(_loose_object_count(project), before,
                   "L03：只读查询不得改变项目松散对象数量")
    H.check(project.git("status", "--porcelain", "--", source).stdout.strip(),
            "L03：用户草稿必须仍在工作树（查询不得清理或提交它）")
    return "status/status --run/gate/run locate/finish --draft 均未持久化用户草稿"



# --------------------------------------------------- 2026-12-16 N01–N05（Git 提交完整性与恢复语义）

def _n01_fixed_files(project, record_rel):
    task = _read_json(project, f"{record_rel}/task.json")
    fixed = task.get("archive_record_files")
    H.check(isinstance(fixed, dict) and fixed, f"N01：记录缺少固定文件映射：{task.get('archive_record_files')!r}")
    return task, fixed


def _n01_check_log_rel(project, task_id):
    """从公开视图的任务目录定位真实 Check 日志（通过公开 CLI + 工作树文件）。"""
    view = project.wf("status", "--task", task_id)
    directory = (view.facts.get("task") or {}).get("directory")
    H.check(directory, f"N01：任务视图缺 directory：{view.text()[:600]}")
    base = project.path(directory, "check-logs")
    H.check(os.path.isdir(base), f"N01：夹具缺少 Check 日志目录：{base}")
    rounds = sorted(name for name in os.listdir(base)
                    if os.path.isdir(os.path.join(base, name)))
    H.check(rounds, "N01：夹具缺少 Check 日志轮次目录")
    latest = os.path.join(directory, "check-logs", rounds[-1])
    files = sorted(name for name in os.listdir(project.path(latest))
                   if os.path.isfile(project.path(latest, name)))
    H.check(files, f"N01：夹具缺少真实 Check 日志：{latest}")
    return directory, latest, files


def n02_fixed_forced_logs_survive_resume_without_context(env):
    """N02：首次明确 `--include-check-logs` 固定的合法日志，失败后仅凭任务 id 恢复仍有效。"""
    project = _bootstrap_ready_project(env, "n02")
    task_id, _prd, decision = _l01_task(project, "N02 固定日志恢复", CALC_OK + "\n# n02\n", include_logs=True)
    directory, latest_rel, files = _n01_check_log_rel(project, task_id)
    log_name = files[0]
    log_rel = f"{latest_rel}/{log_name}"
    original_bytes = open(project.path(log_rel), "rb").read()
    # hook 只阻止记录段提交（不产生坏提交）
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then echo 'block record commit' >&2; exit 1; fi\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            "--include-check-logs", expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(failed.fact("stage"), "archive.record", "N02：故障必须在记录段")
    record_rel = _archived_record_rel(project, task_id)
    _task, fixed = _n01_fixed_files(project, record_rel)
    log_key = next((key for key in fixed if key.endswith("/" + log_name)), None)
    H.check(log_key, f"N02：首次绑定的固定映射必须含合法日志：{sorted(fixed)}")
    # 丢弃调用方原上下文：先 status，再只带任务 id 重入 archive（不再给 --include-check-logs）
    status = project.wf("status")
    H.expect_equal(status.code, "WF_OK", "N02：status")
    resumed = project.wf("archive", "--task", task_id, expect="WF_OK")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "N02：恢复不需要调用方记住未落盘的额外参数")
    head_paths = _git_lines(project, "ls-tree", "-r", "--name-only", "HEAD")
    H.check(f"{record_rel}/{log_key}" in head_paths,
            f"N02：已经确认的合法日志不得遗漏：{head_paths}")
    H.expect_equal(_head_text(project, f"{record_rel}/{log_key}"),
                   original_bytes.decode("utf-8"),
                   "N02：恢复提交的日志字节必须仍是原授权时的那一份")
    H.check(not any(path.endswith("notes.md") for path in head_paths),
            "N02：恢复不得增加新文件")
    _task2, fixed_after = _n01_fixed_files(project, record_rel)
    H.check(set(fixed_after) == set(fixed), "N02：恢复不得改变原固定日志集合")

    # 实例任务归档（同一记录段提交/固定日志机制）
    inst = _bootstrap_ready_project(env, "n02-instance")
    run_id = _create_instance(inst)
    inst.wf("run", "advance", "--run", run_id)
    inst_task = _cursor_task_id(inst, run_id)
    _instance_task_prd(inst, inst_task, "第一步：补说明注释",
                       "在 `src/calc.py` 顶部补一行说明注释，不改行为。")
    H.approve(inst, inst_task, draft_name="approve.json")
    inst.wf("task-start", "--task", inst_task)
    with open(inst.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    checked = inst.wf("task-check", "--task", inst_task, "--self-review", "只加注释")
    H.expect_equal(checked.position.get("phase"), "finish", "N02 实例任务：Check 后进入 finish")
    inst_draft_rel = f".wf/.runtime/drafts/{inst_task}/finish.json"
    draft = inst.wf("archive", "--task", inst_task, "--draft", "--out", inst_draft_rel,
                    "--include-check-logs")
    inst_decision = inst.fill_draft(draft.fact("written") or inst_draft_rel, "确认收工")
    inst_dir, inst_latest, inst_files = _n01_check_log_rel(inst, inst_task)
    inst_log_name = inst_files[0]
    inst_log_suffix = os.path.relpath(f"{inst_latest}/{inst_log_name}", inst_dir)
    inst_log_bytes = open(inst.path(inst_dir, inst_log_suffix), "rb").read()
    hook = inst.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then exit 1; fi\nexit 0\n")
    os.chmod(hook, 0o755)
    try:
        inst_failed = inst.wf("archive", "--task", inst_task, "--from-draft", inst_decision,
                              "--quote", "确认收工", "--source", "human:tester",
                              "--include-check-logs", expect="WF_PERSISTENCE_FAILED",
                              allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(inst_failed.fact("stage"), "archive.record",
                   "N02 实例任务：故障必须在记录段")
    inst_record = _archived_record_rel(inst, inst_task)
    inst_task_rec, inst_fixed = _n01_fixed_files(inst, inst_record)
    inst_log_key = next((key for key in inst_fixed
                         if key.endswith("/" + inst_log_name)), None)
    H.check(inst_log_key, f"N02 实例任务：固定映射必须含合法日志：{sorted(inst_fixed)}")
    inst.wf("status")
    inst_resumed = inst.wf("archive", "--task", inst_task, expect="WF_OK")
    H.expect_equal((inst_resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "N02 实例任务：仅凭任务 id 恢复必须完整")
    inst_head = _git_lines(inst, "ls-tree", "-r", "--name-only", "HEAD")
    H.check(f"{inst_record}/{inst_log_key}" in inst_head,
            f"N02 实例任务：合法日志不得遗漏：{inst_head}")
    H.expect_equal(_head_text(inst, f"{inst_record}/{inst_log_key}"),
                   inst_log_bytes.decode("utf-8"),
                   "N02 实例任务：恢复日志字节必须是原授权版本")
    return ("N02：首次显式强制的合法日志集合在仅凭 id 的恢复中保持有效，不遗漏也不扩增"
            "（普通任务与实例任务两路径）")


def _n03_task(project, title, tag):
    task_id, prd, decision = _l01_task(project, title, CALC_OK + f"\n# {tag}\n")
    return task_id, prd, decision


def n05_commit_identity_preserved_and_committer_contract(env):
    """N05：不再用 Git committer 身份承载工作流令牌；支持用户自定义身份与消息附加说明。"""
    # 外部 GIT_AUTHOR_*/GIT_COMMITTER_* 会覆盖项目 Git 配置；本场景只验证项目配置身份，
    # 夹具显式隔离这些环境变量，避免测试依赖宿主的身份环境。
    _git_env_keys = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                     "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE")
    _saved_env = {key: os.environ.pop(key) for key in _git_env_keys if key in os.environ}
    try:
        project = _bootstrap_ready_project(env, "n05")
        project.run_tool(["git", "config", "user.name", "Custom Human"])
        project.run_tool(["git", "config", "user.email", "custom@example.com"])
        return _n05_body(env, project)
    finally:
        for key, value in _saved_env.items():
            os.environ[key] = value


def _n05_body(env, project):
    run_id = _create_instance(project)
    _task_id, decision, _records = _complete_single_step_run(project, run_id)
    # 项目校验 committer 必须是用户配置身份（一旦 wf 覆盖 GIT_COMMITTER_NAME 就拒绝）
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "name=$(git config user.name); email=$(git config user.email)\n"
                     "if [ \"${GIT_COMMITTER_NAME:-$name}\" != \"$name\" ]; then"
                     " echo bad-committer-name >&2; exit 1; fi\n"
                     "if [ \"${GIT_COMMITTER_EMAIL:-$email}\" != \"$email\" ]; then"
                     " echo bad-committer-email >&2; exit 1; fi\n"
                     "exit 0\n")
    os.chmod(pre, 0o755)
    msg = project.path(".git", "hooks", "commit-msg")
    with open(msg, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '\\nReviewed-by: legal note\\n' >> \"$1\"\n")
    os.chmod(msg, 0o755)
    try:
        finished = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                              expect="WF_OK")
    finally:
        os.remove(pre)
        os.remove(msg)
    H.expect_equal(finished.fact("persisted"), True,
                   "N05：正常提交 + 消息附加合法说明必须成功且持久化")
    closing = project.git("log", "-1", "--format=%H").stdout.strip()
    identity = project.git("log", "-1", "--format=%an%n%ae%n%cn%n%ce", closing).stdout.splitlines()
    H.expect_equal(identity[:2], ["Custom Human", "custom@example.com"],
                   "N05：作者身份必须是用户真实配置")
    H.expect_equal(identity[2:4], ["Custom Human", "custom@example.com"],
                   "N05：提交者身份必须是用户真实配置")
    message = project.git("log", "-1", "--format=%B", closing).stdout
    H.check("wf-close-token:" in message, "N05：结案提交消息保留工作流 token trailer")
    H.check("Reviewed-by: legal note" in message, "N05：合法追加说明段落必须保留")
    config_name = project.run_tool(["git", "config", "user.name"]).stdout.strip()
    config_email = project.run_tool(["git", "config", "user.email"]).stdout.strip()
    H.expect_equal((config_name, config_email), ("Custom Human", "custom@example.com"),
                   "N05：不得修改用户 Git 配置")
    view = project.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    H.expect_equal(run_facts.get("complete"), True, "N05：实例应完整完成")
    evidence = _inspect_run_closing(project, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "verified",
                   f"N05：正常提交（含追加说明）来源应可核实：{evidence}")
    return "N05：保留用户自定义 author/committer 身份，消息附加说明仍可核实并完整完成"



# --------------------------------------------------- 2026-12-16 R01–R04（跨阶段提交恢复）

def _r02_ref_hook(project):
    hook = project.path(".git", "hooks", "reference-transaction")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "while read old new ref; do\n"
                     "  case \"$old\" in 0000000000000000000000000000000000000000) continue;; esac\n"
                     "  case \"$new\" in 0000000000000000000000000000000000000000) continue;; esac\n"
                     "  if ! git merge-base --is-ancestor \"$old\" \"$new\" 2>/dev/null; then exit 1; fi\n"
                     "done\nexit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _disposition_from_draft(draft, actions, default=("retain", "保留现场")):
    """把预览的 `disposition_draft` 原样转成正式去向：只按 `actions` 填 action/reason。

    提交内容身份由去向里的 `contents`/`preview_digest`/逐条 `object_digest` 承载；
    commit 授权条目已退役，不再另附。`actions`: {path: (action, reason)}。
    """
    disp = json.loads(json.dumps(draft.fact("disposition_draft") or {}))
    H.check(disp.get("contents"),
            f"草稿必须提供带内容身份的去向骨架：{draft.facts}")
    for item in disp.get("changes") or []:
        path = item.get("object") or item.get("path")
        action, reason = actions.get(path, default)
        item["action"] = action
        item["reason"] = reason
    return disp


def _signed_delivery_entries(draft, paths, reason="只提交所列交付路径"):
    candidates = draft.fact("commit_draft")
    if candidates is None:
        candidates = draft.fact("draft")
    entries = {item["subject"][0]: item for item in candidates
               if item.get("choice") == "commit" and len(item["subject"]) == 1}
    H.check(set(paths) <= entries.keys(), f"草稿须列出待提交路径 {paths!r}；实际 {list(entries)}")
    return [dict(entries[path], source="human:tester", reason=reason) for path in paths]


def _r01_stop_decision(project, task_id, name="r01-stop.json"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    _write_json(project, rel, _signed_delivery_entries(
        project.wf("stop", "--task", task_id, "--draft"), ["src/calc.py"]))
    return rel


def _r01_abandon_files(project, task_id):
    rel = f".wf/.runtime/drafts/{task_id}/r01-abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft", "--out", rel)
    entries = _read_json(project, rel)
    entries[0]["source"] = "human:tester"
    entries[0]["reason"] = "放弃本任务"
    entries[0]["object_digest"] = ""
    _write_json(project, rel, entries)
    disposition = f".wf/.runtime/drafts/{task_id}/r01-disposition.json"
    _write_json(project, disposition,
                _disposition_from_draft(draft, {"src/calc.py": ("commit", "按授权提交")}))
    return rel, disposition


def r04_fixed_check_log_evidence_survives_archive_recovery(env):
    """R04：归档 --include-check-logs 的授权日志/固定文件集合跨阶段恢复不丢失、不扩增。"""
    summaries = []
    # 1) 业务提交后目录移动前冲突 + 连续记录提交失败 + 仅凭任务 ID 重入
    project = _bootstrap_ready_project(env, "r04-recover")
    task_id, _prd, decision = _l01_task(project, "R04 recover",
                                        CALC_OK + "\n# r04-recover\n", include_logs=True)
    directory, latest_rel, files = _n01_check_log_rel(project, task_id)
    log_name = files[0]
    log_rel = f"{latest_rel}/{log_name}"
    original = open(project.path(log_rel), "rb").read()
    base = project.git("rev-parse", "HEAD").stdout.strip()
    collision = _collision_hook(project, task_id)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester",
                           "--include-check-logs", expect="WF_TARGET_COLLISION",
                           allow=("WF_TARGET_COLLISION",))
    finally:
        os.remove(collision)
    for path in _collision_dirs(project, task_id):
        os.rmdir(path)
    record_fail = _record_commit_hook(project)
    try:
        second = project.wf("archive", "--task", task_id,
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",))
        third = project.wf("archive", "--task", task_id,
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(record_fail)
    H.expect_equal(second.fact("stage"), "archive.record", "R04：第一次记录提交失败阶段")
    H.expect_equal(third.fact("stage"), "archive.record", "R04：第二次记录提交失败阶段")
    resumed = project.wf("archive", "--task", task_id, expect="WF_OK")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R04：仅凭任务 ID 重入必须完成记录组提交")
    record_rel = _archived_record_rel(project, task_id)
    head_paths = _git_lines(project, "ls-tree", "-r", "--name-only", "HEAD")
    archived_log = f"{record_rel}/check-logs/{os.path.basename(latest_rel)}/{log_name}"
    H.check(archived_log in head_paths, f"R04：原授权日志不得遗漏：{head_paths}")
    H.expect_equal(_head_text(project, archived_log), original.decode("utf-8"),
                   "R04：入库日志必须保持原字节")
    fixed = _read_json(project, f"{record_rel}/task.json").get("archive_record_files") or {}
    H.check(any(key.endswith("/" + log_name) for key in fixed),
            f"R04：固定映射必须保留授权日志：{sorted(fixed)}")
    H.expect_equal(len(_git_lines(project, "rev-list", "--reverse", f"{base}..HEAD")), 2,
                   "R04：业务提交与记录提交各一次，失败尝试不产生提交")
    summaries.append("recover")

    # 2) 失败后改变授权日志：不得遗漏/重新绑定新摘要
    project = _bootstrap_ready_project(env, "r04-changed")
    task_id, _prd, decision = _l01_task(project, "R04 changed",
                                        CALC_OK + "\n# r04-changed\n", include_logs=True)
    directory, latest_rel, files = _n01_check_log_rel(project, task_id)
    log_name = files[0]
    log_rel = f"{latest_rel}/{log_name}"
    original = open(project.path(log_rel), "rb").read()
    collision = _collision_hook(project, task_id)
    try:
        project.wf("archive", "--task", task_id, "--from-draft", decision,
                   "--quote", "确认收工", "--source", "human:tester",
                   "--include-check-logs", expect="WF_TARGET_COLLISION",
                   allow=("WF_TARGET_COLLISION",))
    finally:
        os.remove(collision)
    for path in _collision_dirs(project, task_id):
        os.rmdir(path)
    record_fail = _record_commit_hook(project)
    try:
        project.wf("archive", "--task", task_id, expect="WF_PERSISTENCE_FAILED",
                   allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(record_fail)
    record_rel = _archived_record_rel(project, task_id)
    archived_log = f"{record_rel}/check-logs/{os.path.basename(latest_rel)}/{log_name}"
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    with open(project.path(archived_log), "ab") as handle:
        handle.write(b"tampered after failure\n")
    rejected = project.wf("archive", "--task", task_id, expect=None)
    H.check(rejected.code != "WF_OK", "R04 changed：改变授权日志后重入必须拒绝")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "R04 changed：拒绝不得产生提交")
    fixed_before = _read_json(project, f"{record_rel}/task.json").get(
        "archive_record_files") or {}
    H.check(any(key.endswith("/" + log_name) for key in fixed_before),
            "R04 changed：固定映射不得丢失原授权日志")
    with open(project.path(archived_log), "wb") as handle:
        handle.write(original)
    fixed_done = project.wf("archive", "--task", task_id, expect="WF_OK")
    H.expect_equal((fixed_done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R04 changed：恢复原日志字节后可续做")
    H.expect_equal(_head_text(project, archived_log), original.decode("utf-8"),
                   "R04 changed：入库日志必须是原字节")
    summaries.append("changed-log")

    # 3) 失败后加入辅助文件：不得自动纳入
    project = _bootstrap_ready_project(env, "r04-helper")
    task_id, _prd, decision = _l01_task(project, "R04 helper",
                                        CALC_OK + "\n# r04-helper\n", include_logs=True)
    directory, latest_rel, files = _n01_check_log_rel(project, task_id)
    log_name = files[0]
    collision = _collision_hook(project, task_id)
    try:
        project.wf("archive", "--task", task_id, "--from-draft", decision,
                   "--quote", "确认收工", "--source", "human:tester",
                   "--include-check-logs", expect="WF_TARGET_COLLISION",
                   allow=("WF_TARGET_COLLISION",))
    finally:
        os.remove(collision)
    for path in _collision_dirs(project, task_id):
        os.rmdir(path)
    record_fail = _record_commit_hook(project)
    try:
        project.wf("archive", "--task", task_id, expect="WF_PERSISTENCE_FAILED",
                   allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(record_fail)
    record_rel = _archived_record_rel(project, task_id)
    helper = f"{record_rel}/check-logs/{os.path.basename(latest_rel)}/helper.md"
    os.makedirs(os.path.dirname(project.path(helper)), exist_ok=True)
    with open(project.path(helper), "w", encoding="utf-8") as handle:
        handle.write("extra helper must not be included\n")
    resumed = project.wf("archive", "--task", task_id, expect="WF_OK")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R04 helper：忽略规则下的辅助文件不阻断且不入库")
    head_paths = _git_lines(project, "ls-tree", "-r", "--name-only", "HEAD")
    H.check(f"{record_rel}/check-logs/{os.path.basename(latest_rel)}/{log_name}" in head_paths,
            "R04 helper：授权日志不得遗漏")
    H.check(not any(path.endswith("/helper.md") for path in head_paths),
            "R04 helper：额外文件不得自动纳入")
    summaries.append("helper")

    # 4) 业务提交 hook 改写日志：不得用新摘要重新绑定
    project = _bootstrap_ready_project(env, "r04-hooklog")
    task_id, _prd, decision = _l01_task(project, "R04 hooklog",
                                        CALC_OK + "\n# r04-hooklog\n", include_logs=True)
    directory, latest_rel, files = _n01_check_log_rel(project, task_id)
    log_name = files[0]
    log_rel = f"{latest_rel}/{log_name}"
    original = open(project.path(log_rel), "rb").read()
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^src/calc.py$'; then\n"
                     f"  printf 'hooked new log\\n' > '{log_rel}'\n"
                     "fi\nexit 0\n")
    os.chmod(pre, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            "--include-check-logs", expect=None)
    finally:
        os.remove(pre)
    H.check(failed.code != "WF_OK",
            f"R04 hooklog：hook 改写日志后不得宣称归档成功：{failed.text()[:800]}")
    view = project.wf("status", "--task", task_id)
    task_view = view.facts.get("task") or {}
    H.check(task_view.get("status") != "archived",
            "R04 hooklog：不得把任务写成归档完成")
    task_dir = task_view.get("directory")
    saved = _read_json(project, f"{task_dir}/task.json")
    H.check(not saved.get("archive_record_files"),
            f"R04 hooklog：不得用新摘要重新绑定固定文件：{saved.get('archive_record_files')}")
    # 恢复原日志字节后同一决定可续做，入库仍是原字节
    with open(project.path(log_rel), "wb") as handle:
        handle.write(original)
    restored = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester",
                          "--include-check-logs", expect="WF_OK")
    H.expect_equal((restored.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R04 hooklog：恢复原日志后可完成")
    record_rel = _archived_record_rel(project, task_id)
    archived_log = f"{record_rel}/check-logs/{os.path.basename(latest_rel)}/{log_name}"
    H.expect_equal(_head_text(project, archived_log), original.decode("utf-8"),
                   "R04 hooklog：入库日志必须是原授权字节")
    summaries.append("hook-log")
    return "R04：" + "、".join(summaries) + " 的日志证据与固定文件集合跨阶段保持"


# --------------------------------------------------------------- 注册表



# --------------------------------------------------- 2026-12-17 控制流收敛组合验收

def _v_finish_decision(project, task_id, name="finish.json"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    return project.fill_draft(draft.fact("written") or rel, "确认收工")


def v01_archive_retry_keeps_dynamic_validity(env):
    """V01：归档业务段失败后，同决定重试仍须重新核实动态门禁。"""
    project = _bootstrap_ready_project(env, "v01")
    task_id = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                "V01 归档重试动态有效性")
    project.wf("task-check", "--task", task_id, "--self-review", "单行修正，测试全绿")
    decision = _v_finish_decision(project, task_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho 'v01 injected business failure' >&2\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester",
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(first.fact("stage"), "archive.business", "V01：首次失败阶段")
    _write_input(project, TEST_INPUT_FAILS)
    H.expect_equal(_conditions(project, task_id).get("C1_check_valid"), False,
                   "V01：声明输入变化后旧 Check 失效")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id, expect=None)
    H.check(gate.code == "WF_CHECK_STALE", f"V01：gate 必须报告 Check 失效：{gate.text()[:600]}")
    short = project.wf("status", "--task", task_id, "--short")
    H.check("task-check" in (short.next or ""),
            f"V01：状态短视图下一步必须指向重检：{short.next!r}")
    retry = project.wf("archive", "--task", task_id, "--from-draft", decision,
                       "--quote", "确认收工", "--source", "human:tester",
                       expect="WF_CHECK_STALE", allow=("WF_CHECK_STALE",))
    H.expect_equal(retry.code, "WF_CHECK_STALE", "V01：同决定重试必须被动态门禁拒绝")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "V01：拒绝不得产生业务提交")
    _write_input(project, CALC_TEST)
    restored = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((restored.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "V01：恢复输入后必须能完成归档")
    H.expect_equal(len(_git_lines(project, "rev-list", "--reverse", f"{base}..HEAD")), 2,
                   "V01：恢复后恰好业务与记录两次提交")
    return "V01：业务段失败后的同决定重试仍核实动态有效性，恢复后完成"


def v05_required_output_missing_between_retries(env):
    """V05：实例必需产物在两次调用之间缺失时，同决定重试不得提交业务段。"""
    definition = """# 单步实例：必需产物

<!-- wf-definition:v1 -->
```json
{
  "format_version": 1,
  "workflow_id": "v-output-flow",
  "content_version": 1,
  "purpose": "验证必需产物在重试之间缺失",
  "applicability": "仅用于验收",
  "inputs": {},
  "steps": [
    {"type": "task", "id": "s1", "title": "写实现说明", "task_kind": "ordinary",
     "goal": "补实现说明并修改 calc",
     "outputs": [{"id": "note", "kind": "delivery", "path": "notes/impl.md",
                  "description": "实现说明", "required": true}],
     "acceptance": [{"id": "a1", "statement": "说明已写且既有测试全绿",
                     "verification_ids": ["v1"]}],
     "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                        "established_by": {"kind": "current_task"},
                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
  ],
  "completion": ["s1 完成并归档"]
}
```"""
    project = _bootstrap_ready_project(env, "v05")
    run_id = _create_run(project, "v-output-flow", definition)
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "写实现说明", "补 notes/impl.md 并改 calc",
              ["src/calc.py", "notes/impl.md"], [])
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    os.makedirs(project.path("notes"), exist_ok=True)
    with open(project.path("notes", "impl.md"), "w", encoding="utf-8") as handle:
        handle.write("# 实现说明\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "说明与注释已完成")
    decision = _v_finish_decision(project, task_id, "finish.json")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester",
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(first.fact("stage"), "archive.business", "V05：首次失败阶段")
    os.remove(project.path("notes", "impl.md"))
    missing = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_OUTPUT_MISSING", allow=("WF_OUTPUT_MISSING",))
    H.expect_equal(missing.code, "WF_OUTPUT_MISSING", "V05：必需产物缺失必须拒绝业务提交")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "V05：拒绝不得产生业务提交")
    with open(project.path("notes", "impl.md"), "w", encoding="utf-8") as handle:
        handle.write("# 实现说明\n")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "V05：恢复必需产物后必须完成")
    return "V05：两次调用之间缺失的必需产物在业务提交前拒绝，恢复后完成"


def v06_approval_basis_change_rejected_on_retry(env):
    """V06：业务段失败后审批依据变化，同决定重试必须重新核实。"""
    project = _bootstrap_ready_project(env, "v06")
    task_id, _prd, decision = _n03_task(project, "V06 审批依据变化", "v06")
    prd = open(project.path(_prd), "rb").read()
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester",
                           expect="WF_PERSISTENCE_FAILED",
                           allow=("WF_PERSISTENCE_FAILED",))
    finally:
        os.remove(hook)
    H.expect_equal(first.fact("stage"), "archive.business", "V06：首次失败阶段")
    with open(project.path(_prd), "a", encoding="utf-8") as handle:
        handle.write("\n<!-- v06 approval basis changed -->\n")
    refused = project.wf("archive", "--task", task_id, "--from-draft", decision,
                         "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.check(refused.code in ("WF_APPROVAL_MISSING", "WF_CHECK_STALE"),
            f"V06：审批依据变化后必须拒绝旧决定：{refused.text()[:800]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "V06：拒绝不得产生业务提交")
    with open(project.path(_prd), "wb") as handle:
        handle.write(prd)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "V06：恢复审批依据后必须完成")
    return "V06：业务段失败后审批依据变化被同决定重试重新核实，恢复后完成"




def v07_business_landed_only_record_remains(env):
    """V07：业务段已真实落地、终态未写时，重试只补记录段且不重复业务提交。"""
    project = _bootstrap_ready_project(env, "v07")
    task_id, prd, decision = _n03_task(project, "V07 业务已落地", "v07")
    original = open(project.path(prd), "rb").read()
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q 'wf: complete'; then\n"
                     f"  printf '\\n<!-- v07 post-commit record mutation -->\\n' >> '{prd}'\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    msg_hook = project.path(".git", "hooks", "commit-msg")
    with open(msg_hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if head -n 1 \"$1\" | grep -q '^wf: complete'; then\n"
                     "  { printf 'TICKET-1 '; cat \"$1\"; } > \"$1.tmp\"\n"
                     "  mv \"$1.tmp\" \"$1\"\n"
                     "fi\n")
    os.chmod(msg_hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_RECORD_INVALID",
                            allow=("WF_RECORD_INVALID", "WF_PREVIEW_STALE"))
    finally:
        os.remove(hook)
        os.remove(msg_hook)
    H.check(failed.code in ("WF_RECORD_INVALID", "WF_PREVIEW_STALE"),
            f"V07：业务落地后停在记录段：{failed.code}")
    H.check("record" in (failed.fact("stage") or "") or "stage" in json.dumps(failed.facts, ensure_ascii=False),
            "V07：失败必须指出记录段")
    head_after_business = project.git("rev-parse", "HEAD").stdout.strip()
    H.check(head_after_business != base, "V07：业务提交已真实落地")
    short = project.wf("status", "--task", task_id, "--short")
    H.check("archive" in (short.next or ""),
            f"V07：状态下一步必须指向 archive 续做记录段：{short.next!r}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id, expect=None)
    H.check("archive" in (gate.next or ""),
            f"V07：gate 必须与业务落地事实一致：{gate.next!r}")
    # 业务提交已落地后，另一提交继续修改同一文件：历史落地事实不得被当前 HEAD 内容覆盖。
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# v07 later unrelated edit\n")
    project.git("add", "src/calc.py")
    project.git("commit", "-qm", "v07 later same-file commit")
    new_rel = f".wf/.runtime/drafts/{task_id}/v07-new-decision.json"
    new_entries = _read_json(project, decision)
    new_entries[0]["reason"] = "V07 不同新决定不得替换已落地业务段"
    _write_json(project, new_rel, new_entries)
    head_before_reject = project.git("rev-parse", "HEAD").stdout.strip()
    rejected = project.wf("archive", "--task", task_id, "--from-draft", new_rel,
                          "--quote", "确认收工", "--source", "human:tester",
                          expect="WF_PREVIEW_STALE",
                          allow=("WF_RECORD_INVALID", "WF_PREVIEW_STALE"))
    H.check(rejected.code in ("WF_RECORD_INVALID", "WF_PREVIEW_STALE"),
            "V07：已落地旧计划不得被新决定替换")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before_reject,
                   "V07：被拒的新决定不得改动 HEAD")
    with open(project.path(prd), "wb") as handle:
        handle.write(original)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "V07：恢复记录内容后完成")
    H.expect_equal(len(_git_lines(project, "rev-list", "--reverse", f"{base}..HEAD")), 3,
                   "V07：业务提交不重复，恢复后恰好业务、同文件后续提交与记录三次提交")
    subjects = _git_lines(project, "log", "--format=%s", f"{base}..HEAD")
    H.expect_equal(sum(1 for item in subjects if f"wf: complete {task_id}" in item), 1,
                   "V07：业务提交恰好一次")
    H.check("# v07 later unrelated edit" in project.git("show", "HEAD:src/calc.py").stdout,
            "V07：业务提交后的同文件无关修改保持")
    return "V07：业务段已落地时只补记录段，不重复业务提交（后续同文件提交不误判未落地）"




def v08_archive_record_post_commit_edit_not_success(env):
    """V08：记录组提交成功但工作树随后被改写时，不得返回完整成功。"""
    project = _bootstrap_ready_project(env, "v08")
    task_id, _prd, decision = _n03_task(project, "V08 记录提交后改写", "v08")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q '^wf: archive'; then\n"
                     f"  dir=$(ls -d .wf/tasks/archive/*/*{task_id}* | head -1)\n"
                     "  printf '\\n<!-- v08 post-commit record edit -->\\n' >> \"$dir/prd.md\"\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED", "WF_HISTORY_UNRESOLVED"))
    finally:
        os.remove(hook)
    H.check(failed.code in ("WF_PERSISTENCE_FAILED", "WF_HISTORY_UNRESOLVED"),
            f"V08：记录提交后改写不得报告完整成功：{failed.text()[:800]}")
    H.expect_equal((failed.fact("archive_persisted") or {}).get("persisted"), False,
                   "V08：回执必须如实报告未持久化")
    H.check("archive" in (failed.next or "") or "status" in (failed.next or ""),
            f"V08：失败回执必须给可执行续做出口：{failed.next!r}")
    record_rel = _archived_record_rel(project, task_id)
    head_prd = project.git("show", f"HEAD:{record_rel}/prd.md").stdout
    with open(project.path(record_rel, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(head_prd)
    resumed = project.wf("archive", "--task", task_id)
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "V08：恢复固定记录内容后重入必须完成")
    H.expect_equal(len(_git_lines(project, "rev-list", "--reverse", f"{base}..HEAD")), 2,
                   "V08：恢复不重复业务/记录提交")
    return "V08：记录提交后的工作树改写不报完整成功，恢复固定内容后完成"


def _spec_rule_text(paths, body, status="active"):
    path_json = json.dumps(paths, ensure_ascii=False)
    return (f'---\nschema_version: 1\npaths: {path_json}\nstatus: "{status}"\n'
            'verified_at: "2026-12-13"\nauthor: "human"\ncounterexample: "x"\n'
            'check: "true"\n---\n\n# rule\n' + body + "\n")


def _seed_spec_rule(project, relative, paths, body, index=False):
    os.makedirs(os.path.dirname(project.path(relative)), exist_ok=True)
    with open(project.path(relative), "w", encoding="utf-8") as handle:
        handle.write(_spec_rule_text(paths, body))
    if index:
        for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
            target = project.path(".wf/spec", name)
            with open(target, "r", encoding="utf-8") as handle:
                text = handle.read()
            line = f"- [x]({relative})\n"
            if "## spec 指针" in text:
                text = text.replace("## spec 指针\n", "## spec 指针\n\n" + line, 1)
            else:
                text = text.rstrip("\n") + "\n\n" + line
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(text)
    project.git("add", "-A")
    project.git("commit", "-qm", f"seed {relative}")


def _new_spec_task(project, title, touch):
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    H.write_prd(project, created, H.prd(
        title, "规范变更", "\n".join(f"- `{item}`" for item in touch),
        "按当前规范与起草依据成组修改", "不改业务代码",
        H.plan_block(touch,
                     [{"id": "a1", "statement": "规范变更完成",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-c", "print(1)"]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    return task_id


def _write_changes(project, task_id, changes):
    relative = f".wf/.runtime/drafts/{task_id}/spec-changes.json"
    target = project.path(relative)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(changes, handle, ensure_ascii=False, indent=2)
    return relative


def p01_spec_update_draft_basis(env):
    """P0-01：双任务编辑同一规则时，旧起草依据不得覆盖先写者。"""
    project = _bootstrap_ready_project(env, "p01")
    rule_rel = ".wf/spec/rules/calc.md"
    _seed_spec_rule(project, rule_rel, ["src/calc.py"], "V1")
    task_a = _new_spec_task(project, "A 更新 calc", [rule_rel])
    task_b = _new_spec_task(project, "B 更新 calc", [rule_rel])
    old_digest = project.wf("spec", "--file", rule_rel).fact("digest")
    changes_a = _write_changes(project, task_a, [{
        "operation": "update", "old_paths": [], "new_paths": [rule_rel],
        "content": _spec_rule_text(["src/calc.py"], "A-basis"),
        "before_digests": [old_digest]}])
    changes_b = _write_changes(project, task_b, [{
        "operation": "update", "old_paths": [], "new_paths": [rule_rel],
        "content": _spec_rule_text(["src/calc.py"], "B-basis"),
        "before_digests": [old_digest]}])
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    with open(project.path(rule_rel), "r", encoding="utf-8") as handle:
        H.check("B-basis" in handle.read(), "P0-01：先执行者 B 的内容应已写入")
    failed = project.wf("spec-update", "--task", task_a, "--changes", changes_a,
                        expect="WF_RECORD_INVALID")
    H.check("draft basis mismatch" in json.dumps(failed.facts, ensure_ascii=False),
            f"P0-01：旧起草依据应被拒绝：{failed.facts}")
    with open(project.path(rule_rel), "r", encoding="utf-8") as handle:
        text = handle.read()
    H.check("B-basis" in text and "A-basis" not in text,
            "P0-01：拒绝后必须保留先写者 B 的内容")
    missing = project.wf("spec-update", "--task", task_a, "--changes",
                         _write_changes(project, task_a, [{
                             "operation": "update", "new_paths": [rule_rel],
                             "content": _spec_rule_text(["src/calc.py"], "A-missing")}]),
                         expect="WF_RECORD_INVALID")
    H.check("draft basis is required" in json.dumps(missing.facts, ensure_ascii=False),
            "P0-01：缺少起草依据也应拒绝")
    # 另一个无关规则可按正确依据正常更新。
    other_rel = ".wf/spec/rules/other.md"
    _seed_spec_rule(project, other_rel, ["src/other.py"], "OTHER-V1")
    other_digest = project.wf("spec", "--file", other_rel).fact("digest")
    project.wf("spec-update", "--task", task_a, "--changes", _write_changes(
        project, task_a, [{"operation": "update", "new_paths": [other_rel],
                           "content": _spec_rule_text(["src/other.py"], "OTHER-V2"),
                           "before_digests": [other_digest]}]))
    # 显式给出当前正确依据（基于 B 的内容合并）时正常成功。
    current_digest = project.wf("spec", "--file", rule_rel).fact("digest")
    project.wf("spec-update", "--task", task_a, "--changes", _write_changes(
        project, task_a, [{"operation": "update", "new_paths": [rule_rel],
                           "content": _spec_rule_text(["src/calc.py"], "B-plus-A"),
                           "before_digests": [current_digest]}]))
    with open(project.path(rule_rel), "r", encoding="utf-8") as handle:
        H.check("B-plus-A" in handle.read(), "P0-01：正确当前依据的重新起草应可应用")
    return "P0-01：旧依据拒绝且保留先写内容，正确依据可推进"


def p02_spec_update_partial_recovery(env):
    """P0-02：索引同步部分失败后的恢复责任与跨入口一致阻断。"""
    project = _bootstrap_ready_project(env, "p02")
    rule_rel = ".wf/spec/rules/calc.md"
    _seed_spec_rule(project, rule_rel, ["src/calc.py"], "V1", index=True)
    task_id = _new_spec_task(project, "停用 calc 规则", [rule_rel])
    before = project.wf("spec", "--file", rule_rel).fact("digest")
    changes_rel = _write_changes(project, task_id, [{
        "operation": "disable", "old_paths": [rule_rel], "new_paths": [],
        "before_digests": [before], "reference_dispositions": []}])
    index_path = project.path(".wf/spec/index.md")
    with open(index_path, "r", encoding="utf-8") as handle:
        original_index = handle.read()
    # 首次：结构错误在首个业务写入前被识别，规则必须保持 active、无半份副作用。
    with open(index_path, "w", encoding="utf-8") as handle:
        handle.write(original_index + "\n```\nunclosed\n")
    bad = project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                     expect="WF_RECORD_INVALID")
    H.check("unclosed code fence" in json.dumps(bad.facts, ensure_ascii=False),
            "P0-02：索引坏围栏应在写入前拒绝")
    with open(project.path(rule_rel), "r", encoding="utf-8") as handle:
        H.check('status: "active"' in handle.read(),
                "P0-02：预检失败不得先改规则正文")
    with open(index_path, "w", encoding="utf-8") as handle:
        handle.write(original_index)
    os.chmod(project.path(".wf/spec"), 0o555)
    try:
        failed = project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                            expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec"), 0o755)
    H.check("sync:" in json.dumps(failed.facts, ensure_ascii=False),
            "P0-02：应停在同步步骤并保留未完成计划")
    with open(project.path(rule_rel), "r", encoding="utf-8") as handle:
        H.check('status: "disabled"' in handle.read(),
                "P0-02：失败前已完成的业务步骤应真实保留")
    full = project.wf("status", "--task", task_id)
    delivery_paths = (full.facts.get("delivery") or {}).get("path_list") or []
    H.check(rule_rel in delivery_paths,
            f"P0-02：未完成规范操作的目标不得被 scope 误判为外来内容：{delivery_paths}")
    short = project.wf("status", "--short", "--task", task_id)
    H.check("规范更新尚未完成" not in (short.next or ""),
            f"P0-02：局部规范失败不得变成任务级未完成状态：{short.next}")
    H.check(not ((full.facts.get("task") or {}).get("pending_operation")),
            "P0-02：spec-update 不应占用任务级 pending_operation")
    stop_draft = project.wf("stop", "--task", task_id, "--draft", "--out",
                            f".wf/.runtime/drafts/{task_id}/stop.json")
    H.check(not (stop_draft.facts.get("pending_operation") or {}).get("operation") == "spec.update"
            and "规范更新尚未完成" not in (stop_draft.next or ""),
            f"P0-02：stop 草稿不应把局部规范失败当任务级阻断：{stop_draft.next}")
    check_unblocked = project.wf("task-check", "--task", task_id, "--self-review", "x",
                                 expect=None)
    H.check("unfinished spec.update" not in json.dumps(check_unblocked.facts, ensure_ascii=False)
            and "规范更新尚未完成" not in (check_unblocked.next or ""),
            f"P0-02：未完成规范更新不得阻断 task-check：{check_unblocked.code}")
    stop_decision_rel = f".wf/.runtime/drafts/{task_id}/stop-decision.json"
    os.makedirs(os.path.dirname(project.path(stop_decision_rel)), exist_ok=True)
    with open(project.path(stop_decision_rel), "w", encoding="utf-8") as handle:
        json.dump([{"source": "human:tester", "at": "2026-12-18T00:00:00Z",
                    "subject": [], "object_digest": "", "choice": "keep",
                    "reason": "确认未完成操作不被普通停止覆盖"}], handle,
                  ensure_ascii=False, indent=2)
    stop_result = project.wf("stop", "--task", task_id, "--decision", stop_decision_rel,
                             expect=None)
    H.check("unfinished spec.update" not in json.dumps(stop_result.facts, ensure_ascii=False)
            and "规范更新尚未完成" not in (stop_result.next or ""),
            f"P0-02：未完成规范更新不得阻断 stop：{stop_result.code}")
    paused = project.wf("task-pause", "--task", task_id, "--reason", "check")
    H.check("规范更新尚未完成" not in (paused.next or ""),
            f"P0-02：暂停不应被局部规范失败劫持：{paused.next}")
    paused_short = project.wf("status", "--short", "--task", task_id)
    H.check("规范更新尚未完成" not in (paused_short.next or ""),
            f"P0-02：暂停后的短视图不应被局部规范失败劫持：{paused_short.next}")
    resumed = project.wf("task-resume", "--task", task_id)
    H.check("规范更新尚未完成" not in (resumed.next or ""),
            f"P0-02：恢复不应被局部规范失败劫持：{resumed.next}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id,
                      expect=None)
    H.check("unfinished spec.update" not in json.dumps(gate.facts, ensure_ascii=False)
            and "规范更新尚未完成" not in (gate.next or ""),
            f"P0-02：未完成规范更新不得阻断 gate：{gate.code}")
    archive_draft = project.wf("archive", "--task", task_id, "--draft", "--out",
                               f".wf/.runtime/drafts/{task_id}/finish-precheck.json",
                               expect=None)
    H.check("unfinished spec.update" not in json.dumps(archive_draft.facts, ensure_ascii=False)
            and "规范更新尚未完成" not in (archive_draft.next or ""),
            f"P0-02：未完成规范更新不得阻断 archive 预览：{archive_draft.code}")
    H.check((archive_draft.facts.get("pending_spec_update") or {}).get("operation") == "spec.update"
            and "spec-update" in (archive_draft.next or ""),
            f"P0-02：归档预览必须显示局部规范恢复计划并要求处置：{archive_draft.next}")
    project.wf("archive", "--task", task_id, "--decision",
               archive_draft.fact("written") or f".wf/.runtime/drafts/{task_id}/finish-precheck.json",
               "--quote", "确认收工", "--source", "human:tester",
               expect="WF_ACTION_INCOMPLETE")
    # 修复外部原因后同一变更重入：已完成步骤按预期后像跳过，只补同步。
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    for rel in (".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                ".wf/spec/quality-checklist.md"):
        with open(project.path(rel), "r", encoding="utf-8") as handle:
            H.check(rule_rel not in handle.read(), f"P0-02：{rel} 应已移除规则引用")
    project.wf("task-check", "--task", task_id, "--self-review", "x")
    # finish 期再次部分失败：局部规范失败不阻断任务，旧 Check 失效仍按正常 Check 路径收敛。
    after_check_digest = project.wf("spec", "--file", rule_rel).fact("digest")
    finish_changes = _write_changes(project, task_id, [{
        "operation": "update", "new_paths": [rule_rel],
        "content": _spec_rule_text(["src/calc.py"], "V2-after-check"),
        "before_digests": [after_check_digest]}])
    os.chmod(project.path(".wf/spec"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", finish_changes,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec"), 0o755)
    finish_short = project.wf("status", "--short", "--task", task_id)
    H.expect_equal(((finish_short.facts.get("repair_scope") or {}).get("conditions") or {}).get(
        "C1_check_valid"), False, "P0-02：finish 期待续做时旧 Check 应失效")
    H.check("task-check" in (finish_short.next or "")
            and "规范更新尚未完成" not in (finish_short.next or ""),
            f"P0-02：finish 期短视图应正常收敛到重检，而不是任务级规范锁：{finish_short.next}")
    project.wf("spec-update", "--task", task_id, "--changes", finish_changes)
    project.wf("task-check", "--task", task_id, "--self-review", "x")
    no_update = project.wf("task-knowledge", "--task", task_id, "--decision",
                           "no-update", expect=None)
    H.check(no_update.code != "WF_OK",
            "P0-02：已有实际知识变更时不得登记 no-update")
    project.wf("task-knowledge", "--task", task_id, "--decision", "updated")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "P0-02 最终归档终态")
    H.expect_equal((archived.facts.get("archive_persisted") or {}).get("persisted"),
                   True, "P0-02 归档记录持久化")
    dirty = [line for line in project.git("status", "--porcelain").stdout.splitlines()
             if line.strip()]
    H.check(not dirty, f"P0-02：完成后工作区与记录应一致且无遗留：{dirty}")
    return "P0-02：局部规范失败可续做但不阻断任务生命周期，最终归档干净"


def p03_maintenance_short_view(env):
    """P0-3：维护标记只作提示并阻断维护写；普通任务可继续。"""
    project = _bootstrap_ready_project(env, "p03")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "维护态查看")
    task_id = created.fact("task_id")
    marker = project.path(".wf/.runtime/maintenance.json")
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    cases = {
        "pending": json.dumps({"schema_version": 2, "operation": "upgrade",
                               "kind": "upgrade"}),
        "corrupt": "{broken",
    }
    try:
        for label, payload in cases.items():
            with open(marker, "w", encoding="utf-8") as handle:
                handle.write(payload)
            views = [
                project.wf("status", "--task", task_id),
                project.wf("status", "--short", "--task", task_id),
                project.wf("ready"),
                project.wf("gate", "--due", "before_archive", "--task", task_id,
                           expect=None),
            ]
            for view in views:
                maintenance = (view.facts or {}).get("maintenance") or {}
                H.check(maintenance.get("state") == label
                        and maintenance.get("blocks_maintenance") is True
                        and maintenance.get("blocks_writes") is False,
                        f"P0-3 {label}：只读视图未给维护事实：{maintenance}")
                H.check(bool(maintenance.get("exits")),
                        f"P0-3 {label}：维护事实必须给出口：{maintenance}")
            # 普通任务写不被残留标记全局阻断。
            paused = project.wf("task-pause", "--task", task_id, "--reason", "x")
            H.expect_equal(paused.code, "WF_OK", "P0-3：普通任务写可继续")
            project.wf("task-resume", "--task", task_id)
            H.check(os.path.exists(marker), "P0-3：普通任务写不清除维护标记")
        # 有指纹的显式恢复替代原先的人工移走。预览、拒绝和保留原字节均受检验。
        from pathlib import Path

        for payload in (b"{broken", b'{"operation":"upgrade","status":"unexpected"}',
                        b'{"operation":"upgrade","status":"running","pid":99999999}'):
            Path(marker).write_bytes(payload)
            repair = project.wf("repair", expect="WF_OK")
            preview = repair.fact("preview")
            H.check("备份原文" in preview["intended_after"], "修复预览未说明原文备份")
            H.expect_equal(Path(marker).read_bytes(), payload, "预览保持维护原文")
            project.wf("repair", "--apply", "--preview-digest", "invalid",
                       expect="WF_PREVIEW_STALE")
            H.expect_equal(Path(marker).read_bytes(), payload, "拒绝时保持维护原文")
            applied = project.wf("repair", "--apply", "--preview-digest",
                                 repair.fact("preview_fingerprint"), expect="WF_OK")
            backup = Path(applied.fact("backup"))
            H.expect_equal(backup.read_bytes(), payload, "应用后的维护原文备份")
            H.check((backup.parent / "preview.json").is_file(), "缺预览回执")
            H.check(not os.path.exists(marker), "确认后应隔离标记")
            H.expect_equal(project.wf("status").fact("maintenance")["state"], "normal",
                           "隔离后项目状态")
    finally:
        if os.path.exists(marker):
            os.remove(marker)
    return "P0-3：维护状态在短视图/完整视图/ready/gate 可见；普通任务可继续；repair 可清理"


def p05_check_validity_corrupt_rule(env):
    """P1-03：Check 之后新增损坏命中规则时 C1 不得仍为 true。"""
    project = _bootstrap_ready_project(env, "p05")
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "bug")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修 add")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    project.wf("task-check", "--task", task_id, "--self-review", "ok")
    unrelated = ".wf/spec/rules/unrelated-bad.md"
    os.makedirs(project.path(".wf/spec/rules"), exist_ok=True)
    with open(project.path(unrelated), "w", encoding="utf-8") as handle:
        handle.write('---\nschema_version: 1\npaths: ["src/other.py"]\n'
                     'broken\n---\n\n# bad\n')
    status_ok = project.wf("status", "--task", task_id)
    H.expect_equal(((status_ok.facts.get("repair_scope") or {}).get("conditions") or {}).get(
        "C1_check_valid"), True, "P1-03 无关坏规则不阻断 C1")
    matching = ".wf/spec/rules/matching-bad.md"
    with open(project.path(matching), "w", encoding="utf-8") as handle:
        handle.write('---\nschema_version: 1\npaths: ["src/calc.py"]\n'
                     'broken\n---\n\n# bad\n')
    matched = project.wf("spec", "--matched", "--task", task_id,
                         expect="WF_SPEC_INCOMPLETE")
    H.check("matching-bad.md" in json.dumps(matched.facts, ensure_ascii=False),
            "P1-03：spec --matched 应点名损坏且命中的规则")
    short = project.wf("status", "--short", "--task", task_id)
    c1 = ((short.facts.get("repair_scope") or {}).get("conditions") or {}).get(
        "C1_check_valid")
    H.expect_equal(c1, False, "P1-03 新增损坏命中规则后 C1")
    H.check("task-check" in (short.next or ""), "P1-03：状态应指向重检/修复")
    project.wf("gate", "--due", "before_archive", "--task", task_id,
               expect="WF_SPEC_INCOMPLETE")
    return "P1-03：C1 与 gate 均阻断损坏命中规则，无关坏规则不误伤"


def p06_reference_disposition_scope(env):
    """P1-04：disable/delete disposition 不能解除无关规则的依赖。"""
    project = _bootstrap_ready_project(env, "p06")
    x_rel = ".wf/spec/rules/x.md"
    y_rel = ".wf/spec/rules/y.md"
    _seed_spec_rule(project, x_rel, ["src/calc.py"], "X", index=True)
    _seed_spec_rule(project, y_rel, ["src/other.py"], "Y", index=True)
    task_a = _new_spec_task(project, "A 用 X", ["src/calc.py"])
    task_b = _new_spec_task(project, "B 停用 Y", ["src/calc.py"])
    y_digest = project.wf("spec", "--file", y_rel).fact("digest")
    changes = _write_changes(project, task_b, [{
        "operation": "disable", "old_paths": [y_rel], "new_paths": [],
        "before_digests": [y_digest],
        "reference_dispositions": [{
            "task_id": task_a, "path": x_rel,
            "released": {"decision": {
                "source": "human:tester", "at": "2026-12-18T00:00:00Z",
                "subject": x_rel, "choice": "release", "reason": "unrelated"}}}]}])
    rejected = project.wf("spec-update", "--task", task_b, "--changes", changes,
                          expect="WF_RECORD_INVALID")
    H.check(y_rel in (rejected.facts.get("allowed_paths") or []),
            f"P1-04：应回显当前允许路径集合：{rejected.facts}")
    with open(project.path(y_rel), "r", encoding="utf-8") as handle:
        H.check('status: "active"' in handle.read(), "P1-04：无关 disposition 不得停用 Y")
    x_digest = project.wf("spec", "--file", x_rel).fact("digest")
    blocked = project.wf("spec-update", "--task", task_b, "--changes", _write_changes(
        project, task_b, [{"operation": "disable", "old_paths": [x_rel],
                           "new_paths": [], "before_digests": [x_digest]}]),
        expect="WF_SEMANTIC_DECISION")
    dependents = [item.get("task") for item in blocked.facts.get("dependents") or []]
    H.check(task_a in dependents, "P1-04：A 对 X 的依赖必须仍保持未解除")
    return "P1-04：无关 disposition 被拒且未解除其他任务依赖"


def p07_spec_partial_failure_operation_matrix(env):
    """P0-02：add/update/rename/delete/disable 在同步失败后都保留可续做现场。"""
    for operation in ("add", "update", "rename", "delete", "disable"):
        project = _bootstrap_ready_project(env, f"p07{operation}")
        old_rel = f".wf/spec/rules/{operation}-old.md"
        new_rel = f".wf/spec/rules/{operation}-new.md"
        _seed_spec_rule(project, old_rel, ["src/calc.py"], "V1", index=True)
        if operation == "update":
            # update 本身不改路径：让清单缺一条旧指针，确保确有后置同步步骤可被外部失败打断。
            for checklist in (".wf/spec/pre-dev-checklist.md",
                              ".wf/spec/quality-checklist.md"):
                with open(project.path(checklist), "r", encoding="utf-8") as handle:
                    text = handle.read()
                with open(project.path(checklist), "w", encoding="utf-8") as handle:
                    handle.write(text.replace(f"- [x]({old_rel})\n", ""))
            project.git("add", "-A")
            project.git("commit", "-qm", "update checklist drift")
        task_id = _new_spec_task(project, f"{operation} 规范操作", [old_rel])
        before = project.wf("spec", "--file", old_rel).fact("digest")
        content = _spec_rule_text(["src/calc.py"], f"V2-{operation}")
        if operation == "add":
            change = {"operation": "add", "new_paths": [new_rel], "content": content}
        elif operation == "update":
            change = {"operation": "update", "new_paths": [old_rel], "content": content,
                      "before_digests": [before]}
        elif operation == "rename":
            change = {"operation": "rename", "old_paths": [old_rel],
                      "new_paths": [new_rel], "before_digests": [before]}
        else:
            change = {"operation": operation, "old_paths": [old_rel], "new_paths": [],
                      "before_digests": [before], "reference_dispositions": []}
        changes_rel = _write_changes(project, task_id, [change])
        os.chmod(project.path(".wf/spec"), 0o555)
        try:
            project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                       expect="WF_PERSISTENCE_FAILED")
        finally:
            os.chmod(project.path(".wf/spec"), 0o755)
        # 部分落地必须是真实业务步骤，而不是先在索引/清单里落动作记录。
        if operation in ("add",):
            H.check(os.path.exists(project.path(new_rel)), "P0-02 matrix：add 正文已写入")
        elif operation == "update":
            with open(project.path(old_rel), "r", encoding="utf-8") as handle:
                H.check(f"V2-{operation}" in handle.read(), "P0-02 matrix：update 正文已更新")
        elif operation == "rename":
            H.check(os.path.exists(project.path(new_rel))
                    and not os.path.exists(project.path(old_rel)),
                    "P0-02 matrix：rename 已移动")
        elif operation == "delete":
            H.check(not os.path.exists(project.path(old_rel)), "P0-02 matrix：delete 已删除")
        else:
            with open(project.path(old_rel), "r", encoding="utf-8") as handle:
                H.check('status: "disabled"' in handle.read(),
                        "P0-02 matrix：disable 已停用")
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
        index_text = project.path(".wf/spec/index.md")
        with open(index_text, "r", encoding="utf-8") as handle:
            index_after = handle.read()
        for checklist in (".wf/spec/pre-dev-checklist.md",
                          ".wf/spec/quality-checklist.md"):
            with open(project.path(checklist), "r", encoding="utf-8") as handle:
                text = handle.read()
            if operation in ("add", "update"):
                target = new_rel if operation == "add" else old_rel
                H.check(target in text, f"P0-02 matrix：{operation} checklist 同步")
            elif operation == "rename":
                H.check(new_rel in text and old_rel not in text,
                        "P0-02 matrix：rename checklist 同步")
            else:
                H.check(old_rel not in text,
                        f"P0-02 matrix：{operation} checklist 移除引用")
        if operation in ("add", "update"):
            target = new_rel if operation == "add" else old_rel
            H.check(target in index_after, f"P0-02 matrix：{operation} 索引同步")
        elif operation == "rename":
            H.check(new_rel in index_after and old_rel not in index_after,
                    "P0-02 matrix：rename 索引同步")
        else:
            H.check(old_rel not in index_after,
                    f"P0-02 matrix：{operation} 索引移除引用")
    return "P0-02：五类规范操作部分失败后均保留现场并可用同一变更续做"


def p08_review_unavailable_human_waiver(env):
    """复杂审查不可用：无豁免仍阻断；人签豁免绑定 Check 后可正常收工。"""
    project = _bootstrap_ready_project(env, "p08")
    task_id, _directory = _complex_task(project, title="审查不可用的人签豁免")
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id,
                        "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    decl_rel = f".wf/.runtime/drafts/{task_id}/unavailable.json"
    _write_json(project, decl_rel, {
        "reason": "reviewer CLI 不可用",
        "evidence": {"attempts": [{"cli": "dsh", "result": "start failed"}]}})
    unavailable = project.wf(
        "review-decide", "--task", task_id, "--round", str(round_no),
        "--unavailable", decl_rel, expect="WF_REVIEW_UNAVAILABLE")
    H.check(unavailable.code == "WF_REVIEW_UNAVAILABLE",
            "P0-审查豁免：无豁免时必须保留 WF_REVIEW_UNAVAILABLE")
    bad_rel = f".wf/.runtime/drafts/{task_id}/waiver-ai.json"
    draft_rel = f".wf/.runtime/drafts/{task_id}/waiver-draft.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--waiver-draft", draft_rel)
    with open(project.path(draft_rel), "r", encoding="utf-8") as handle:
        draft = json.load(handle)
    H.check(bool(draft.get("check_id")) and bool(draft.get("check_anchor"))
            and draft.get("round") == round_no and draft.get("task") == task_id,
            f"审查豁免骨架必须预填任务/轮次/Check 身份：{draft}")
    ai_draft = dict(draft, by="ai:executor", at="2026-12-18T00:00:00Z",
                    quote="机器自行豁免")
    _write_json(project, bad_rel, ai_draft)
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl_rel, "--waiver", bad_rel,
               expect="WF_SEMANTIC_DECISION")
    waiver_rel = f".wf/.runtime/drafts/{task_id}/waiver-human.json"
    _write_json(project, waiver_rel, dict(
        draft, by="human:tester", at="2026-12-18T00:00:00Z",
        quote="reviewer 不可用，我明确豁免本轮审查", source="user-declared"))
    waived = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                        "--unavailable", decl_rel, "--waiver", waiver_rel)
    H.expect_equal(waived.code, "WF_OK", "P0-审查豁免：人签豁免后允许继续")
    status = project.wf("status", "--task", task_id)
    conclusion = ((status.facts.get("repair_scope") or {}).get("conclusion") or {})
    H.check(conclusion.get("waived") is True
            and ((status.facts.get("repair_scope") or {}).get("conditions") or {}).get(
                "C4_review_bound_pass") is True,
            f"P0-审查豁免：状态必须显示已豁免且 C4 满足：{conclusion}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "P0-审查豁免：可正常归档")
    return "P0-审查豁免：不可用保持硬门槛，只有人签豁免可继续且绑定当前 Check"


# --------------------------------------------------------------- R3xx 真实业务组合


def _waiver_file(project, task_id, round_no, name, quote, *, by="human:tester"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--waiver-draft", rel, "--force")
    with open(project.path(rel), "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data.update({"by": by, "at": "2026-12-19T00:00:00Z", "quote": quote,
                 "source": "user-declared"})
    with open(project.path(rel), "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    return rel, data


def _unavailable_decl(project, task_id, name="unavailable.json"):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    _write_json(project, rel, {
        "reason": "reviewer CLI 不可用",
        "evidence": {"attempts": [{"cli": "dsh", "result": "start failed"}]}})
    return rel


def _waiver_setup(project, task_id, title):
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    decl = _unavailable_decl(project, task_id)
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl, expect="WF_REVIEW_UNAVAILABLE")
    return round_no, decl


def _archive_attempt(project, task_id, *, name="attempt.json", expect=None):
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel, expect=None)
    H.expect_equal(draft.code, "WF_OK", "归档草稿")
    path = project.fill_draft(draft.fact("written") or rel, "确认收工", reason="按草稿处置")
    return project.wf("archive", "--task", task_id, "--from-draft", path,
                      "--quote", "确认收工", "--source", "human:tester", expect=expect)


def _spec_failure_state(project, task_id, paths, changes_rel, *, fail_dir=None):
    for path in paths:
        os.makedirs(os.path.dirname(project.path(path)), exist_ok=True)
    os.makedirs(project.path(fail_dir), exist_ok=True)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    os.chmod(project.path(fail_dir), 0o555)
    try:
        failed = project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                            expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(fail_dir), 0o755)
    return failed, head_before


def _tracked_clean(project):
    return (project.git("status", "--porcelain", "--untracked-files=no").stdout.strip() == "")


def r301_waiver_first_use(env):
    """R301：人签豁免首次使用合法完成，verdict 保持 unavailable。"""
    project = _bootstrap_ready_project(env, "r301")
    task_id, _ = _complex_task(project, title="R301 豁免首次使用")
    round_no, decl = _waiver_setup(project, task_id, "R301")
    waiver, data = _waiver_file(project, task_id, round_no, "waiver.json",
                                "reviewer 不可用，我明确豁免本轮审查")
    result = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                        "--unavailable", decl, "--waiver", waiver)
    concluded = result.fact("result") or {}
    H.expect_equal(concluded.get("verdict"), "unavailable", "R301 verdict 保持 unavailable")
    H.expect_equal((concluded.get("waiver") or {}).get("check_id"), data.get("check_id"),
                   "豁免绑定当前 Check")
    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    H.check((scope.get("conclusion") or {}).get("verdict") == "unavailable"
            and (scope.get("conclusion") or {}).get("waived") is True
            and (scope.get("conditions") or {}).get("C4_review_bound_pass") is True,
            f"R301 状态应显示已豁免且 C4 满足：{scope.get('conclusion')}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "R301 正常归档")
    H.check(_tracked_clean(project), "R301 完成后已跟踪工作区与记录一致")
    H.check("def sub" in project.git("show", "HEAD:src/calc.py").stdout,
            "R301 归档提交包含实现的业务内容")
    return "R301：人签豁免首次使用可完成且 verdict 仍为 unavailable"


def r302_waiver_same_object_idempotent(env):
    """R302：原豁免对应相同对象的重复执行按幂等处理。"""
    project = _bootstrap_ready_project(env, "r302")
    task_id, _ = _complex_task(project, title="R302 原对象幂等")
    round_no, decl = _waiver_setup(project, task_id, "R302")
    waiver, _data = _waiver_file(project, task_id, round_no, "waiver.json",
                                 "reviewer 不可用，明确豁免本轮")
    first = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                       "--unavailable", decl, "--waiver", waiver)
    with open(project.path(waiver), "rb") as handle:
        waiver_bytes = handle.read()
    retry = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                       "--unavailable", decl, "--waiver", waiver)
    H.expect_equal(retry.code, "WF_OK", "R302 同对象原决定重试应 WF_OK")
    with open(project.path(waiver), "rb") as handle:
        H.expect_equal(handle.read(), waiver_bytes, "R302 原豁免文件字节保持不变")
    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    H.check((scope.get("conditions") or {}).get("C4_review_bound_pass") is True,
            f"R302 重复执行后豁免仍绑定当前 Check：{scope}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "R302 归档")
    return "R302：同对象原豁免幂等重试保持可用与原始字节"


def r303_old_waiver_invalid_after_recheck(env):
    """R303：修改代码并重新 Check 后旧豁免失效，直接归档被拒。"""
    project = _bootstrap_ready_project(env, "r303")
    task_id, _ = _complex_task(project, title="R303 旧豁免失效")
    round_no, decl = _waiver_setup(project, task_id, "R303")
    waiver, old_data = _waiver_file(project, task_id, round_no, "waiver.json",
                                    "reviewer 不可用，豁免原对象")
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl, "--waiver", waiver)
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_SUB + "\n# R303 changed\n")
    notes = H.review_notes(project, task_id, "R303 后续修改", "a1 由 v1 覆盖",
                           name="notes-r303.json")
    checked = project.wf("task-check", "--task", task_id, "--review-notes", notes)
    new_check = checked.fact("check")
    H.check(new_check and new_check != old_data.get("check_id"),
            f"R303 重检应产生新 Check：{new_check} vs {old_data.get('check_id')}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id,
                      expect="WF_REVIEW_UNAVAILABLE")
    H.expect_equal(gate.code, "WF_REVIEW_UNAVAILABLE", "R303 gate 拒绝旧豁免")
    denied = _archive_attempt(project, task_id, name="r303-attempt.json",
                              expect="WF_REVIEW_UNAVAILABLE")
    H.expect_equal(denied.code, "WF_REVIEW_UNAVAILABLE", "R303 归档拒绝旧豁免")
    status = project.wf("status", "--task", task_id)
    H.check((status.facts.get("repair_scope") or {}).get("conditions", {}).get(
        "C4_review_bound_pass") is False, "R303 C4 不应沿用旧豁免")
    return "R303：代码变化并重检后旧豁免失效，归档被拒"


def r304_resubmit_old_waiver_rejected(env):
    """R304：对新 Check 重交字节未变的旧豁免文件被拒，且不归档。"""
    project = _bootstrap_ready_project(env, "r304")
    task_id, _ = _complex_task(project, title="R304 重交旧豁免")
    round_no, decl = _waiver_setup(project, task_id, "R304")
    waiver, old_data = _waiver_file(project, task_id, round_no, "waiver.json",
                                    "reviewer 不可用，豁免旧 Check")
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl, "--waiver", waiver)
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_SUB + "\n# R304 changed\n")
    notes = H.review_notes(project, task_id, "R304 修改", "a1 由 v1 覆盖",
                           name="notes-r304.json")
    project.wf("task-check", "--task", task_id, "--review-notes", notes)
    head = project.git("rev-parse", "HEAD").stdout.strip()
    replay = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                        "--unavailable", decl, "--waiver", waiver, expect=None)
    H.check(replay.code != "WF_OK" and replay.code == "WF_REVIEW_INVALID",
            f"R304 重交旧豁免必须被拒：{replay.code}")
    problems = replay.fact("problems") or []
    H.check(any(item.get("check_binding") for item in problems),
            f"R304 应指出 Check 身份绑定失配：{problems}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id,
                      expect="WF_REVIEW_UNAVAILABLE")
    H.expect_equal(gate.code, "WF_REVIEW_UNAVAILABLE", "R304 gate 拒绝")
    denied = _archive_attempt(project, task_id, name="r304-attempt.json",
                              expect="WF_REVIEW_UNAVAILABLE")
    H.expect_equal(denied.code, "WF_REVIEW_UNAVAILABLE", "R304 真实归档被拒")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R304 拒绝后不得产生提交")
    H.check("# R304 changed" in open(project.path("src/calc.py"), encoding="utf-8").read(),
            "R304 保留修改后的代码")
    return "R304：字节未变的旧豁免不能用于新 Check，归档被拒"


def r305_new_object_new_waiver(env):
    """R305：新 Check 获得新的明确豁免后可正常推进并归档。"""
    project = _bootstrap_ready_project(env, "r305")
    task_id, _ = _complex_task(project, title="R305 新对象新豁免")
    round_no, decl = _waiver_setup(project, task_id, "R305")
    old_waiver, old_data = _waiver_file(project, task_id, round_no, "waiver-old.json",
                                        "reviewer 不可用，豁免旧 Check")
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl, "--waiver", old_waiver)
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_SUB + "\n# R305 changed\n")
    notes = H.review_notes(project, task_id, "R305 修改", "a1 由 v1 覆盖",
                           name="notes-r305.json")
    project.wf("task-check", "--task", task_id, "--review-notes", notes)
    new_waiver, new_data = _waiver_file(project, task_id, round_no, "waiver-new.json",
                                        "确认新 Check 的豁免")
    H.check(new_data.get("check_id") and new_data.get("check_id") != old_data.get("check_id"),
            "R305 新骨架应绑定新的 Check 身份")
    accepted = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                          "--unavailable", decl, "--waiver", new_waiver)
    H.expect_equal(accepted.fact("result", {}).get("verdict"), "unavailable",
                   "R305 新豁免仍保留 unavailable")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "R305 正常归档")
    H.check("# R305 changed" in project.git("show", "HEAD:src/calc.py").stdout,
            "R305 归档提交包含新代码")
    return "R305：新 Check 获得新豁免后正常归档"


def r306_waiver_does_not_drop_blocking(env):
    """R306：豁免与未关闭 blocking 同时存在时不得错误完成。"""
    project = _bootstrap_ready_project(env, "r306")
    task_id, _ = _complex_task(project, title="R306 豁免与 blocking")
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    _, report_path = H.review_context(project, task_id, agent="reviewer-a",
                                      round_no=round_no)
    H.write_review_report(report_path, task_id, round_no, verdict="fail",
                          findings=BLOCKING)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    decl = _unavailable_decl(project, task_id)
    waiver, _data = _waiver_file(project, task_id, round_no, "waiver.json",
                                 "reviewer 不可用，豁免本轮")
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--unavailable", decl, "--waiver", waiver)
    status = project.wf("status", "--task", task_id)
    scope = status.facts.get("repair_scope") or {}
    H.check(any(item.get("finding_id") == "b1" for item in scope.get("open_blocking") or []),
            f"R306 豁免后未关闭 blocking 仍应可见：{scope.get('open_blocking')}")
    H.check((scope.get("conditions") or {}).get("C2_no_open_blocking") is False,
            f"R306 C2 不得因豁免变成成立：{scope.get('conditions')}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id, expect=None)
    blockers = gate.fact("archive_blockers") or []
    H.check(any(item.get("code") == "WF_UNRESOLVED_BLOCKING" for item in blockers),
            f"R306 gate 应明示归档前 blocking 阻断：{gate.facts}")
    H.check("wf-finish" not in (gate.next or "") and "可收工" not in (gate.next or ""),
            f"R306 gate 不得建议直接收工：{gate.next}")
    draft = project.wf("archive", "--task", task_id, "--draft", "--out",
                       f".wf/.runtime/drafts/{task_id}/r306-draft.json")
    missing = draft.fact("missing_gates") or []
    H.check(any(item.get("code") == "WF_UNRESOLVED_BLOCKING" for item in missing),
            f"R306 归档预览必须列出未关闭 blocking 的阻断：{missing}")
    H.check("缺项" in (draft.next or ""),
            f"R306 归档预览不得宣称可直接正常完成：{draft.next}")
    denied = _archive_attempt(project, task_id, name="r306-attempt.json",
                              expect="WF_UNRESOLVED_BLOCKING")
    H.expect_equal(denied.code, "WF_UNRESOLVED_BLOCKING", "R306 归档拒绝未关闭 blocking")
    return "R306：豁免不放行未关闭 blocking，归档被拒且指引准确"


def r307_batch_three_adds_recover(env):
    """R307：三条规则同批新增，第三条失败；原请求重试后全部完成。"""
    project = _bootstrap_ready_project(env, "r307")
    paths = [".wf/spec/rules/a.md", ".wf/spec/rules/b.md", ".wf/spec/rules/extra/c.md"]
    task_id = _new_spec_task(project, "R307 批量三条新增", paths)
    changes = [{"operation": "add", "new_paths": [path],
                "content": _spec_rule_text(["src/calc.py"], f"R307-BODY-{idx}")}
               for idx, path in enumerate(paths)]
    changes_rel = _write_changes(project, task_id, changes)
    os.makedirs(project.path(".wf/spec/rules/extra"), exist_ok=True)
    head = project.git("rev-parse", "HEAD").stdout.strip()
    os.chmod(project.path(".wf/spec/rules/extra"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec/rules/extra"), 0o755)
    H.check(os.path.exists(project.path(paths[0]))
            and os.path.exists(project.path(paths[1]))
            and not os.path.exists(project.path(paths[2])),
            "R307 首次失败应保留前两项并缺第三项")
    retried = project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    H.check(all(os.path.exists(project.path(path)) for path in paths),
            "R307 原请求重试后三条规则都应存在")
    index = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    for rel in paths:
        H.check(f"]({rel})" in index, f"R307 索引缺少 {rel}")
        for checklist in (".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"):
            text = open(project.path(checklist), encoding="utf-8").read()
            H.check(f"]({rel})" in text, f"R307 {checklist} 缺少 {rel}")
    H.check("R307-BODY-2" in open(project.path(paths[2]), encoding="utf-8").read(),
            "R307 第三项正文应为计划内容")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R307 恢复不应自行提交")
    return "R307：同批三条新增在第三项失败后可由原请求完整恢复"


def r308_single_change_two_targets_recover(env):
    """R308：单个变更包含两个目标，第二项失败后保留第一项并恢复第二项。"""
    project = _bootstrap_ready_project(env, "r308")
    first, second = ".wf/spec/rules/a.md", ".wf/spec/rules/extra/c.md"
    task_id = _new_spec_task(project, "R308 单变更双目标", [first, second])
    changes = [{"operation": "add", "new_paths": [first, second],
                "content": _spec_rule_text(["src/calc.py"], "R308-BODY")}]
    changes_rel = _write_changes(project, task_id, changes)
    os.makedirs(project.path(".wf/spec/rules/extra"), exist_ok=True)
    head = project.git("rev-parse", "HEAD").stdout.strip()
    os.chmod(project.path(".wf/spec/rules/extra"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec/rules/extra"), 0o755)
    H.check(os.path.exists(project.path(first)) and not os.path.exists(project.path(second)),
            "R308 首次失败应只写入第一个目标")
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    H.check(os.path.exists(project.path(first)) and os.path.exists(project.path(second)),
            "R308 重试后两个目标都应写入")
    index = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    H.check(f"]({first})" in index and f"]({second})" in index,
            f"R308 索引应包含两个目标：{index[:400]}")
    for checklist in (".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"):
        text = open(project.path(checklist), encoding="utf-8").read()
        H.check(f"]({first})" in text and f"]({second})" in text,
                f"R308 {checklist} 应包含两个目标")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R308 恢复不应自行提交")
    return "R308：单变更双目标部分成功后逐目标跳过/补齐"


def r309_multi_changes_same_index(env):
    """R309：多个变更连续操作同一索引，部分完成后原请求恢复。"""
    project = _bootstrap_ready_project(env, "r309")
    rule_rel = ".wf/spec/rules/r.md"
    _seed_spec_rule(project, rule_rel, ["src/calc.py"], "R309-V1", index=True)
    new_a, new_b = ".wf/spec/rules/a.md", ".wf/spec/rules/sub/b.md"
    task_id = _new_spec_task(project, "R309 多变更同索引", [rule_rel, new_a, new_b])
    before = project.wf("spec", "--file", rule_rel).fact("digest")
    changes = [
        {"operation": "add", "new_paths": [new_a],
         "content": _spec_rule_text(["src/calc.py"], "R309-A")},
        {"operation": "add", "new_paths": [new_b],
         "content": _spec_rule_text(["src/calc.py"], "R309-B")},
        {"operation": "update", "new_paths": [rule_rel],
         "content": _spec_rule_text(["src/calc.py"], "R309-R2"),
         "before_digests": [before]},
    ]
    changes_rel = _write_changes(project, task_id, changes)
    os.makedirs(project.path(".wf/spec/rules/sub"), exist_ok=True)
    head = project.git("rev-parse", "HEAD").stdout.strip()
    os.chmod(project.path(".wf/spec/rules/sub"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec/rules/sub"), 0o755)
    H.check(os.path.exists(project.path(new_a)) and not os.path.exists(project.path(new_b)),
            "R309 首次失败应只完成第一项")
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    H.check(all(os.path.exists(project.path(rel)) for rel in (new_a, new_b, rule_rel)),
            "R309 重试后全部目标存在")
    H.check("R309-R2" in open(project.path(rule_rel), encoding="utf-8").read(),
            "R309 更新的正文应生效")
    index = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    for rel in (new_a, new_b, rule_rel):
        H.check(f"]({rel})" in index, f"R309 索引缺少 {rel}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R309 恢复不应自行提交")
    return "R309：多个变更连续操作同一索引可识别合法进度并恢复"


def r310_other_task_updates_shared_index(env):
    """R310：恢复期间另一任务更新共享索引，保留双方内容并合法恢复。"""
    project = _bootstrap_ready_project(env, "r310")
    prior_rel = ".wf/spec/rules/a-prior.md"
    a_rel = ".wf/spec/rules/a.md"
    b_rel = ".wf/spec/rules/b.md"
    _seed_spec_rule(project, prior_rel, ["src/calc.py"], "R310-PRIOR-1", index=True)
    shared_paths = (".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                    ".wf/spec/quality-checklist.md")
    before_shared = {rel: open(project.path(rel), "rb").read() for rel in shared_paths}
    task_a = _new_spec_task(project, "R310 任务 A", [prior_rel, a_rel])
    task_b = _new_spec_task(project, "R310 任务 B", [b_rel])
    prior_digest = project.wf("spec", "--file", prior_rel).fact("digest")
    ch_a_prior = _write_changes(project, task_a, [{
        "operation": "update", "new_paths": [prior_rel],
        "before_digests": [prior_digest],
        "content": _spec_rule_text(["src/calc.py"], "R310-PRIOR-2")}])
    project.wf("spec-update", "--task", task_a, "--changes", ch_a_prior)
    H.check(all(open(project.path(rel), "rb").read() == before_shared[rel]
                for rel in shared_paths),
            "R310 A 仅更新已登记规则正文时不应改写三个共享结构文件")
    ch_a = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [a_rel],
        "content": _spec_rule_text(["src/calc.py"], "R310-A")}])
    ch_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [b_rel],
        "content": _spec_rule_text(["src/calc.py"], "R310-B")}])
    os.makedirs(project.path(".wf/spec/rules"), exist_ok=True)
    os.chmod(project.path(".wf/spec"), 0o555)
    try:
        project.wf("spec-update", "--task", task_a, "--changes", ch_a,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec"), 0o755)
    H.check(os.path.exists(project.path(a_rel)), "R310 A 的规则正文已写入")
    H.check(all(open(project.path(rel), "rb").read() == before_shared[rel]
                for rel in shared_paths),
            "R310 A 失败后三个共享结构文件仍未被改写")
    project.wf("spec-update", "--task", task_b, "--changes", ch_b)
    index_b = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    H.check(f"]({b_rel})" in index_b and f"]({a_rel})" not in index_b,
            "R310 B 独立完成索引同步，只含 B 的条目")
    # A 的交付归属只包含自己实际写入的路径，不把他任务刚写的共享结构文件算成自己的。
    status_a = project.wf("status", "--task", task_a)
    delivery = (status_a.facts.get("delivery") or {}).get("path_list") or []
    H.check(a_rel in delivery, f"R310 A 的交付应包含已写入的 {a_rel}：{delivery}")
    H.check(prior_rel in delivery,
            f"R310 A 的交付应包含自己更新过的 {prior_rel}：{delivery}")
    for shared in (".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                   ".wf/spec/quality-checklist.md"):
        H.check(shared not in delivery,
                f"R310 A 的交付不得把其他任务写入的 {shared} 归给自己：{delivery}")
    draft_a = project.wf("archive", "--task", task_a, "--draft")
    finish_a = next(entry for entry in draft_a.fact("draft") or []
                    if entry.get("choice") == "finish")
    commit_subjects = sorted(finish_a.get("commit_contents") or {})
    H.check(prior_rel in commit_subjects and a_rel in commit_subjects,
            f"R310 归档确认集合应包含 A 实际写过的路径：{commit_subjects}")
    for shared in shared_paths:
        H.check(shared not in commit_subjects,
                f"R310 归档确认集合不得把其他任务写入的 {shared} 列入 A 的提交：{commit_subjects}")
    project.wf("spec-update", "--task", task_a, "--changes", ch_a)
    index = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    H.check(f"]({a_rel})" in index and f"]({b_rel})" in index,
            "R310 恢复合并后索引同时保留 A 与 B 的条目")
    H.check("R310-PRIOR-2" in open(project.path(prior_rel), encoding="utf-8").read(),
            "R310 A 先前更新的规则正文保持生效")
    for checklist in (".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"):
        text = open(project.path(checklist), encoding="utf-8").read()
        H.check(f"]({a_rel})" in text and f"]({b_rel})" in text,
                f"R310 {checklist} 应保留 A 与 B 两项")
    H.check("R310-B" in open(project.path(b_rel), encoding="utf-8").read(),
            "R310 B 的规则正文保持不变")
    return "R310：其他任务更新共享索引后，原任务受控合并恢复且不丢双方内容"


def r311_unknown_content_not_overwritten(env):
    """R311：恢复时目标出现未知内容，保留现场并拒绝覆盖。"""
    project = _bootstrap_ready_project(env, "r311")
    rel = ".wf/spec/rules/a.md"
    task_id = _new_spec_task(project, "R311 未知内容", [rel])
    changes_rel = _write_changes(project, task_id, [{
        "operation": "add", "new_paths": [rel],
        "content": _spec_rule_text(["src/calc.py"], "R311-EXPECTED")}])
    os.makedirs(project.path(".wf/spec/rules"), exist_ok=True)
    os.chmod(project.path(".wf/spec"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec"), 0o755)
    with open(project.path(rel), "w", encoding="utf-8") as handle:
        handle.write("unknown by someone else\n")
    replay = project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                        expect="WF_SEMANTIC_DECISION")
    H.expect_equal(replay.code, "WF_SEMANTIC_DECISION", "R311 未知内容必须拒绝")
    H.expect_equal(open(project.path(rel), encoding="utf-8").read(),
                   "unknown by someone else\n", "R311 未知内容保留现场")
    index = open(project.path(".wf/spec/index.md"), encoding="utf-8").read()
    H.check(f"]({rel})" not in index, "R311 不得把未知内容同步进索引")
    return "R311：未知内容保留现场，旧计划拒绝覆盖"


def r312_no_update_during_pending(env):
    """R312：未完成规范操作后显式 no-update 被拒，恢复后才可正确处置。"""
    project = _bootstrap_ready_project(env, "r312")
    rel = ".wf/spec/rules/a.md"
    task_id = _new_spec_task(project, "R312 no-update", [rel])
    changes_rel = _write_changes(project, task_id, [{
        "operation": "add", "new_paths": [rel],
        "content": _spec_rule_text(["src/calc.py"], "R312-BODY")}])
    os.makedirs(project.path(".wf/spec/rules"), exist_ok=True)
    os.chmod(project.path(".wf/spec"), 0o555)
    try:
        project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                   expect="WF_PERSISTENCE_FAILED")
    finally:
        os.chmod(project.path(".wf/spec"), 0o755)
    checked = project.wf("task-check", "--task", task_id, "--self-review", "独立验证")
    H.check("spec-update" in (checked.next or "") and "wf-finish" not in (checked.next or ""),
            f"R312 未完成规范时 Check 不得建议收工：{checked.next}")
    status = project.wf("status", "--task", task_id)
    knowledge = (status.facts.get("task") or {}).get("knowledge")
    H.check(not (isinstance(knowledge, dict) and knowledge.get("decision") == "no-update"),
            f"R312 自动 no-update 不得在未完成规范操作时登记：{knowledge}")
    rejected = project.wf("task-knowledge", "--task", task_id, "--decision", "no-update",
                          expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(rejected.code, "WF_ACTION_INCOMPLETE", "R312 显式 no-update 应被拒")
    H.check(rejected.fact("pending_spec_update") is not None,
            f"R312 拒绝应指出未完成规范计划：{rejected.facts}")
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    contradiction = project.wf("task-knowledge", "--task", task_id, "--decision", "no-update",
                              expect="WF_RECORD_INVALID")
    H.expect_equal(contradiction.code, "WF_RECORD_INVALID",
                   "R312 已发生规范变化后 no-update 仍应被拒")
    updated = project.wf("task-knowledge", "--task", task_id, "--decision", "updated")
    H.expect_equal(updated.code, "WF_OK", "R312 恢复后可登记 updated")
    return "R312：未完成与已变更规范都不接受错误 no-update 声明"


def r313_pending_allows_check_pause_resume(env):
    """R313：未完成规范操作后 Check、暂停、恢复可用，原责任不丢失且不误报可收工。"""
    project = _bootstrap_ready_project(env, "r313")
    rel = ".wf/spec/rules/a.md"
    task_id = _new_spec_task(project, "R313 生命周期", [rel])
    changes_rel = _write_changes(project, task_id, [{
        "operation": "add", "new_paths": [rel],
        "content": _spec_rule_text(["src/calc.py"], "R313-BODY")}])
    _, head = _spec_failure_state(project, task_id, [rel], changes_rel,
                                  fail_dir=".wf/spec")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "独立检查")
    H.check("spec-update" in (checked.next or "") and "wf-finish" not in (checked.next or ""),
            f"R313 Check 后下一步应保留规范恢复责任：{checked.next}")
    paused = project.wf("task-pause", "--task", task_id, "--reason", "人工暂停检查")
    H.check("task-resume" in (paused.next or ""), f"R313 暂停出口应可恢复：{paused.next}")
    resumed = project.wf("task-resume", "--task", task_id)
    H.check("spec-update" in (resumed.next or ""),
            f"R313 恢复后应指回原规范恢复入口：{resumed.next}")
    status = project.wf("status", "--task", task_id)
    H.check((status.facts.get("task") or {}).get("pending_spec_update") is not None,
            "R313 暂停/恢复不得丢失规范局部恢复计划")
    short = project.wf("status", "--task", task_id, "--short")
    H.check("spec-update" in (short.next or "") and "wf-finish" not in (short.next or ""),
            f"R313 短视图不得建议收工：{short.next}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id,
                      expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(gate.code, "WF_ACTION_INCOMPLETE", "R313 gate 不误报可完成")
    denied = _archive_attempt(project, task_id, name="r313-attempt.json",
                              expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(denied.code, "WF_ACTION_INCOMPLETE", "R313 正式归档被拦截")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R313 期间不得产生提交")
    return "R313：未完成规范期间独立 Check/暂停/恢复可用，责任保留且不误报完成"


def r314_archive_draft_pending_not_complete(env):
    """R314：归档前仍有局部恢复计划时，各视图不误报正式可完成。"""
    project = _bootstrap_ready_project(env, "r314")
    rel = ".wf/spec/rules/a.md"
    task_id = _new_spec_task(project, "R314 归档预览", [rel])
    changes_rel = _write_changes(project, task_id, [{
        "operation": "add", "new_paths": [rel],
        "content": _spec_rule_text(["src/calc.py"], "R314-BODY")}])
    _, head = _spec_failure_state(project, task_id, [rel], changes_rel,
                                  fail_dir=".wf/spec")
    project.wf("task-check", "--task", task_id, "--self-review", "独立检查")
    draft = project.wf("archive", "--task", task_id, "--draft", "--out",
                       f".wf/.runtime/drafts/{task_id}/r314-draft.json")
    H.check(draft.fact("pending_spec_update") is not None,
            f"R314 归档预览必须显示局部恢复计划：{draft.facts}")
    H.check("spec-update" in (draft.next or ""),
            f"R314 归档预览下一步必须指向恢复：{draft.next}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id,
                      expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(gate.code, "WF_ACTION_INCOMPLETE", "R314 gate 不误报可完成")
    ready = project.wf("ready")
    entry = next((item for item in (ready.facts.get("tasks") or [])
                  if item.get("id") == task_id), {})
    H.check(entry.get("ready") is False and "WF_ACTION_INCOMPLETE" in (entry.get("blockers") or []),
            f"R314 ready 不得把该任务报成可直接接续：{entry}")
    denied = _archive_attempt(project, task_id, name="r314-attempt.json",
                              expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(denied.code, "WF_ACTION_INCOMPLETE", "R314 正式归档拦截")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head,
                   "R314 不得提交")
    return "R314：归档前局部恢复计划在 status/gate/ready/archive 预览一致可见"


def r315_human_disposition_then_archive(env):
    """R315：人工处置未知内容后，原变更恢复并正常归档且任务与 Git 一致。"""
    project = _bootstrap_ready_project(env, "r315")
    rel = ".wf/spec/rules/a.md"
    task_id = _new_spec_task(project, "R315 人工处置归档", [rel])
    content = _spec_rule_text(["src/calc.py"], "R315-BODY")
    changes_rel = _write_changes(project, task_id, [{
        "operation": "add", "new_paths": [rel], "content": content}])
    _spec_failure_state(project, task_id, [rel], changes_rel, fail_dir=".wf/spec")
    with open(project.path(rel), "w", encoding="utf-8") as handle:
        handle.write("unknown content to dispose\n")
    rejected = project.wf("spec-update", "--task", task_id, "--changes", changes_rel,
                          expect="WF_SEMANTIC_DECISION")
    H.expect_equal(rejected.code, "WF_SEMANTIC_DECISION", "R315 未处置前被拒")
    # 人工处置：确认保留本任务目标内容，按计划恢复（把未知占位去掉）。
    os.remove(project.path(rel))
    project.wf("spec-update", "--task", task_id, "--changes", changes_rel)
    H.check("R315-BODY" in open(project.path(rel), encoding="utf-8").read(),
            "R315 人工处置后目标恢复为计划内容")
    project.wf("task-check", "--task", task_id, "--self-review", "独立检查通过")
    project.wf("task-knowledge", "--task", task_id, "--decision", "updated")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "R315 正常归档")
    H.check("R315-BODY" in project.git("show", "HEAD:" + rel).stdout,
            "R315 HEAD 包含恢复后的规范文件")
    H.check(".wf/spec/rules/a.md" in project.git("show", "HEAD:.wf/spec/index.md").stdout,
            "R315 HEAD 索引包含该规则")
    H.check(_tracked_clean(project), "R315 归档后已跟踪工作树与记录一致")
    H.check("R315-BODY" not in project.git("diff", "HEAD", "--",
                                           ".wf/spec/rules/a.md").stdout,
            "R315 工作树规范文件无未提交差异")
    return "R315：人工处置完成后原变更恢复、正常归档且 Git 结果一致"


def r316_paused_task_check_classification(env):
    """R316：暂停任务误操作 Check 使用动作未完成分类，不伪造新的人裁需要。"""
    project = _bootstrap_ready_project(env, "r316")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "R316 暂停分类")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    project.wf("task-pause", "--task", task_id, "--reason", "人主动暂停")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "x",
                         expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(checked.code, "WF_ACTION_INCOMPLETE", "R316 暂停 Check 分类")
    H.check(checked.code != "WF_SEMANTIC_DECISION", "R316 不得报为需要新的人裁决定")
    H.check("task-resume" in (checked.next or ""),
            f"R316 出口应指向 task-resume：{checked.next}")
    verify = project.wf("task-check", "--task", task_id, "--run-verification", "v1",
                        expect="WF_ACTION_INCOMPLETE")
    H.expect_equal(verify.code, "WF_ACTION_INCOMPLETE", "R316 暂停单项验证分类")
    resumed = project.wf("task-resume", "--task", task_id)
    H.check("task-check" in (resumed.next or ""),
            f"R316 恢复后应回到 Check：{resumed.next}")
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b  # R316\n")
    done = project.wf("task-check", "--task", task_id, "--self-review", "恢复后检查")
    H.check(done.code == "WF_OK", "R316 恢复后 Check 正常完成")
    return "R316：暂停任务操作 Check 使用可执行的动作未完成分类"


def r317_unknown_config_key_warning(env):
    """R317：未知配置键拼写错误给出可见警告、建议与实际生效默认值。"""
    project = _bootstrap_ready_project(env, "r317")
    cfg_rel = ".wf/project-config.json"
    cfg_path = project.path(cfg_rel)
    data = json.load(open(cfg_path, encoding="utf-8"))
    data.pop("verification_timeout_seconds", None)
    data["verification_timout_seconds"] = 0
    with open(cfg_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
    raw_before = open(cfg_path, "rb").read()
    status = project.wf("status")
    warnings = status.warnings
    matched = [item for item in warnings
               if isinstance(item, dict) and item.get("key") == "verification_timout_seconds"]
    H.check(matched, f"R317 status 应给出未知键警告：{warnings}")
    warning = matched[0]
    H.expect_equal(warning.get("suggestion"), "verification_timeout_seconds",
                   "R317 拼写建议")
    H.expect_equal(warning.get("effective_default"), 1800, "R317 实际生效默认值")
    H.check("verification_timeout_seconds" in (warning.get("message") or "")
            and "1800" in (warning.get("message") or ""),
            f"R317 警告文案应展示生效键与默认值：{warning}")
    inspect_view = project.wf("inspect")
    H.check(any(isinstance(item, dict) and item.get("area") == "project_config"
                and item.get("key") == "verification_timout_seconds"
                for item in inspect_view.warnings),
            f"R317 inspect 也应显示未知键警告：{inspect_view.warnings}")
    H.expect_equal(open(cfg_path, "rb").read(), raw_before,
                   "R317 不自动修改用户配置")
    # 已知字段非法值维持既有局部阻断：spec 输出预算为 0 时 spec 读取被拒。
    data2 = json.load(open(cfg_path, encoding="utf-8"))
    data2["spec_output_codepoints"] = 0
    with open(cfg_path, "w", encoding="utf-8") as handle:
        json.dump(data2, handle, ensure_ascii=False, indent=2)
    blocked = project.wf("spec", "--file", ".wf/spec/index.md", expect="WF_RECORD_INVALID")
    H.expect_equal(blocked.code, "WF_RECORD_INVALID", "R317 已知键非法保持局部阻断")
    return "R317：未知配置键可见警告与拼写建议，保留用户配置且已知非法值仍阻断"


def _concurrency_task(project, title, path):
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    block = H.plan_block(
        [path],
        [{"id": "a1", "statement": "独立验证命令正常完成", "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-c", "import time; time.sleep(2.5)"]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        title, "独立任务并行", f"- `{path}`", "修改独立文件并验证",
        "不改其他任务文件", block))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path(path), "a", encoding="utf-8") as handle:
        handle.write(f"# {title}\n")
    return task_id


def r318_independent_tasks_parallel(env):
    """R318：两个独立任务正常并行，不产生不必要等待。"""
    files = dict(_bootstrap_files())
    files["a.txt"] = "a0\n"
    files["b.txt"] = "b0\n"
    project = H.create_project(env.root, "r318", files=files, deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap", BOOTSTRAP_PRD)
    task_a = _concurrency_task(project, "R318 任务 A", "a.txt")
    task_b = _concurrency_task(project, "R318 任务 B", "b.txt")
    outcome = {}

    def run_a():
        started = time.monotonic()
        try:
            outcome["result"] = project.wf("task-check", "--task", task_a,
                                           "--self-review", "独立检查")
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = exc
        outcome["elapsed"] = time.monotonic() - started

    worker = threading.Thread(target=run_a)
    worker.start()
    time.sleep(0.5)
    pause_started = time.monotonic()
    paused = project.wf("task-pause", "--task", task_b, "--reason", "并行暂停")
    pause_elapsed = time.monotonic() - pause_started
    worker.join(timeout=60)
    H.check(not worker.is_alive(), "R318 任务 A 应正常结束")
    H.check("error" not in outcome, f"R318 任务 A 出错：{outcome.get('error')}")
    H.expect_equal(outcome.get("result").code, "WF_OK", "R318 A Check 成功")
    H.check(outcome.get("elapsed", 0) >= 2.0,
            f"R318 A 的验证应真实执行：{outcome.get('elapsed')}")
    H.expect_equal(paused.code, "WF_OK", "R318 B 暂停成功")
    H.check(pause_elapsed < 1.5,
            f"R318 B 暂停不应等待 A 的验证完成：{pause_elapsed:.2f}s")
    status_b = project.wf("status", "--task", task_b)
    H.check((status_b.facts.get("task") or {}).get("paused") is True,
            "R318 B 暂停标记应成立")
    return f"R318：独立任务并行，B 暂停耗时 {pause_elapsed:.2f}s 未等待 A 验证"


def r319_upgrade_from_087_continues(env):
    """R319：0.0.87 当前 schema 项目升级到候选后任务正常接续。"""
    sub_root = os.path.join(env.root, "r319")
    legacy = H.Environment(root=sub_root, deploy="wf-v0.0.87")
    try:
        project = _bootstrap_ready_project(legacy, "r319")
        with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
            handle.write(CALC_BUGGY)
        project.git("commit", "-qam", "introduce bug under 0.0.87")
        created = project.wf("task-new", "--kind", "ordinary", "--title", "升级接续")
        task_id = created.fact("task_id")
        H.write_prd(project, created, BUGFIX_PRD)
        H.approve(project, task_id, quote="批准修复方案")
        project.wf("task-start", "--task", task_id)
        with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
            handle.write(CALC_OK)
        project.wf("task-check", "--task", task_id, "--self-review", "0.87 下检查通过")
        H.upgrade_project(project, "dev")
        status = project.wf("status", "--task", task_id)
        H.check((status.facts.get("task") or {}).get("phase") == "finish",
                f"R319 升级后任务应停留在可接续的 finish：{status.facts.get('task')}")
        H.check("baseline-apply" in (status.next or ""),
                f"R319 升级后旧批准不生效：next 应指向可执行的重新批准路线：{status.next}")
        rechecked = project.wf("task-check", "--task", task_id,
                               "--self-review", "升级后重新检查通过",
                               expect="WF_CAPABILITY_UNAVAILABLE")
        H.check("baseline-apply" in (rechecked.next or rechecked.facts.get("next") or ""),
                f"旧形状批准记录不得被运行时兼容；升级后应要求补批：{rechecked.facts}")
        created = project.wf("task-new", "--kind", "bootstrap", "--title", "升级后补批基线")
        boot_id = created.fact("task_id")
        H.write_prd(project, created, BOOTSTRAP_PRD)
        H.approve(project, boot_id)
        project.wf("task-start", "--task", boot_id)
        H.baseline_apply(project, boot_id, BASELINE_FILES)
        project.wf("task-check", "--task", boot_id, "--self-review", "升级后补批配置")
        H.archive(project, boot_id)
        rechecked = project.wf("task-check", "--task", task_id,
                               "--self-review", "升级后重新检查通过")
        H.expect_equal(rechecked.code, "WF_OK", "R319 补批后重检成功")
        archived = H.archive(project, task_id)
        H.expect_equal(archived.facts.get("terminal"), "normal", "R319 升级后正常归档")
        H.check("return a + b" in project.git("show", "HEAD:src/calc.py").stdout,
                "R319 升级后归档提交包含修复结果")
        H.check(_tracked_clean(project), "R319 升级接续完成后已跟踪工作区干净")
    finally:
        legacy.cleanup()
    return "R319：0.0.87 项目升级后旧批准不兼容，补批基线后任务继续检查并正常归档"


def r320_cross_file_dev_and_user_staging(env):
    """R320：跨文件真实开发并保留用户独立暂存的其他工作。"""
    project = _bootstrap_ready_project(env, "r320")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# user staged readme\n")
    project.git("add", "README.md")
    block = H.plan_block(
        ["src/calc.py", "src/ops.py"],
        [{"id": "a1", "statement": "add 与依赖 src/ops.py 的 mul 均返回正确结果",
          "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-c",
                                  "from src.calc import add, mul; "
                                  "assert add(1, 2) == 3; assert mul(2, 3) == 6"]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    prd = H.prd(
        "跨文件实现加法与乘法",
        "在 `src/ops.py` 实现乘法，并在 `src/calc.py` 导入后提供 `mul`，同一验收覆盖两个相互依赖的文件。",
        "- `src/calc.py`\n- `src/ops.py`",
        "实现 `src/ops.py` 的 `multiply`，在 `src/calc.py` 导入并封装为 `mul`；保留 `add` 求和。",
        "不改测试、README，不新增依赖。",
        block)
    created = project.wf("task-new", "--kind", "ordinary", "--title", "R320 真实开发")
    task_id = created.fact("task_id")
    H.write_prd(project, created, prd)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "ops.py"), "w", encoding="utf-8") as handle:
        handle.write("def multiply(a, b):\n    return a * b\n\n# R320 helper change\n")
    with open(project.path("src/calc.py"), "w", encoding="utf-8") as handle:
        handle.write("from src.ops import multiply\n\n"
                     "def add(a, b):\n    return a + b\n\n"
                     "def mul(a, b):\n    return multiply(a, b)\n\n"
                     "# R320 real change\n")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "原有测试通过")
    H.expect_equal(checked.code, "WF_OK", "R320 Check 通过")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "R320 归档正常")
    head_calc = project.git("show", "HEAD:src/calc.py").stdout
    head_ops = project.git("show", "HEAD:src/ops.py").stdout
    H.check("R320 real change" in head_calc and "from src.ops import multiply" in head_calc,
            "R320 跨文件业务修改进入提交：src/calc.py 依赖 src/ops.py")
    H.check("R320 helper change" in head_ops,
            "R320 同一任务修改的第二个业务文件进入提交")
    H.check(project.git("show", "HEAD:README.md").stdout == "# demo project\n",
            "R320 用户暂存的 README 不得被提交")
    staged = project.git("diff", "--cached", "--name-only").stdout.splitlines()
    H.check("README.md" in staged, f"R320 用户暂存必须保留：{staged}")
    H.check("# user staged readme" in project.git("show", ":README.md").stdout,
            "R320 暂存区 README 内容保持用户版本")
    H.check(open(project.path("README.md"), encoding="utf-8").read() == "# user staged readme\n",
            "R320 工作树 README 内容未被破坏")
    unstaged = project.git("diff", "--name-only").stdout.splitlines()
    H.check(not unstaged, f"R320 除用户暂存外不应有未暂存差异：{unstaged}")
    staged_all = project.git("diff", "--cached", "--name-only").stdout.splitlines()
    H.check(staged_all == ["README.md"],
            f"R320 暂存区应只保留用户独立暂存的 README：{staged_all}")
    return "R320：跨文件开发正常交付，用户独立暂存的文件与内容保持不变"


def r323_two_independent_rule_updates_resolve_shared_index(env):
    """R323：两任务各自新增规则时，共享索引缺项在预览可见，并可显式授权一起提交。"""
    project = _bootstrap_ready_project(env, "r323")
    rel_a = ".wf/spec/rules/r323-a.md"
    rel_b = ".wf/spec/rules/r323-b.md"
    task_a = _new_spec_task(project, "R323 A 规则", [rel_a])
    task_b = _new_spec_task(project, "R323 B 规则", [rel_b])
    changes_a = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [rel_a],
        "content": _spec_rule_text(["src/calc.py"], "R323-A")}])
    changes_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [rel_b],
        "content": _spec_rule_text(["src/calc.py"], "R323-B")}])
    project.wf("spec-update", "--task", task_a, "--changes", changes_a)
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    project.wf("task-check", "--task", task_a, "--self-review", "A 规范变更完成")
    project.wf("task-knowledge", "--task", task_a, "--decision", "updated")
    rel = f".wf/.runtime/drafts/{task_a}/finish.json"
    draft = project.wf("archive", "--task", task_a, "--draft", "--out", rel)
    missing = draft.fact("shared_missing_references") or []
    H.check(any(item.get("referenced") == rel_b for item in missing),
            f"R323：草稿必须列出缺失的对方规则指针：{missing}")
    H.check(any(item.get("owner_task") == task_b for item in missing),
            f"R323：缺失规则应点名所属任务：{missing}")
    summary = "\n".join(draft.facts.get("summary") or [])
    H.check(rel_b in summary and "缺失" in summary,
            f"R323：摘要必须列出缺失规则与处置：{summary[:800]}")
    H.check("task-check" in summary and ("拆分" in summary or "移除" in summary),
            f"R323：草稿必须给出先纳入核验与拆分索引两条真实出口：{summary[:800]}")
    H.check("加入 commit" not in summary and "archive --draft" in summary,
            f"R323：草稿不得再指向已退役的 commit 条目；必须指向重新出草稿：{summary[:800]}")
    # 默认草稿直接归档：缺失规则未进入 A 的实际核验范围，不能靠追加 commit 绕过 Check
    filled = project.fill_draft(rel, "确认收工")
    blocked = project.wf("archive", "--task", task_a, "--from-draft", filled,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_CHECK_FAILED", allow=("WF_CHECK_FAILED",))
    H.expect_equal(blocked.code, "WF_CHECK_FAILED", "R323：默认草稿缺项按 Check 范围阻断")
    H.check(any(item.get("referenced") == rel_b
                for item in blocked.fact("missing_shared_references") or []),
            f"R323：阻断事实必须列出缺失规则：{blocked.facts}")
    exits = json.dumps(blocked.facts.get("exits") or [], ensure_ascii=False)
    H.check("task-check" in exits and ("拆分" in exits or "移除" in exits)
            and "加入 commit" not in exits and "archive --draft" in exits,
            f"R323：出口必须给出先纳入核验/拆分索引两种处置，并指向重新出草稿（不是 commit 条目）：{exits}")
    # 只把 B 路径追加到 commit 条目、不扩面/不重跑 Check：仍必须拒绝
    rel2 = f".wf/.runtime/drafts/{task_a}/finish-shared.json"
    draft2 = project.wf("archive", "--task", task_a, "--draft", "--out", rel2, "--force")
    entries = _read_json(project, rel2)
    H.check([item.get("choice") for item in entries] == ["finish"],
            f"R323：归档草稿只含 finish 条目：{entries}")
    # 人想靠"再加一条 commit 条目"把 B 塞进本次提交 → 条目已退役，明确拒绝。
    entries.append({"source": "human:tester", "at": "2026-12-22T00:00:00Z",
                    "subject": [rel_b], "object_digest": "", "choice": "commit",
                    "reason": "试图追加 B 规则"})
    _write_json(project, rel2, entries)
    filled2 = project.fill_draft(rel2, "确认一起提交缺失规则")
    still_blocked = project.wf("archive", "--task", task_a, "--from-draft", filled2,
                               "--quote", "确认一起提交缺失规则", "--source", "human:tester",
                               expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(still_blocked.code, "WF_RECORD_INVALID",
                   "R323：追加 commit 条目不能改变确认集合，也不能绕过缺失规则未进入 Check 范围")
    # 先让 B 规则进入 A 的批准触碰面并重跑 Check，再显式一起提交
    expand_rel = f".wf/.runtime/drafts/{task_a}/r323-expand.json"
    _write_json(project, expand_rel, [{
        "choice": "expand", "task": task_a, "paths": [rel_b],
        "quote": "同意把 B 规则纳入本任务交付", "by": "human:tester",
        "at": "2026-12-13T00:00:00Z", "source": "user-declared",
        "reason": "共享索引需要两条规则一起入库",
    }])
    project.wf("authorize", "record", "--task", task_a, "--file", expand_rel)
    checked = project.wf("task-check", "--task", task_a, "--self-review", "扩面后重查，覆盖 B 规则")
    H.check(rel_b in (checked.fact("object_paths") or []),
            f"R323：扩面后 Check 内容域必须覆盖 B 规则：{checked.fact('object_paths')}")
    rel3 = f".wf/.runtime/drafts/{task_a}/finish-shared-checked.json"
    project.wf("archive", "--task", task_a, "--draft", "--out", rel3, "--force")
    entries = _read_json(project, rel3)
    H.check(rel_b in (entries[0].get("commit_contents") or {}),
            f"R323：扩面并重查后，B 规则必须进入确认集合：{entries}")
    filled3 = project.fill_draft(rel3, "确认一起提交缺失规则")
    archived = project.wf("archive", "--task", task_a, "--from-draft", filled3,
                          "--quote", "确认一起提交缺失规则", "--source", "human:tester")
    H.expect_equal(archived.facts.get("terminal"), "normal", "R323：Check 覆盖后一起提交成功")
    H.check(_head_text(project, rel_a) is not None and _head_text(project, rel_b) is not None,
            "R323：两条规则都进入提交")
    index_text = project.git("show", "HEAD:.wf/spec/index.md").stdout
    H.check(rel_a in index_text and rel_b in index_text,
            "R323：共享索引引用两条规则且都已入库")
    return "R323：共享索引缺项在草稿可见并给处置，显式授权一起提交后归档成功"


def g08_corrupt_peer_task_record_isolation(env):
    """G08：旁系损坏任务记录隔离；当前任务不提交/提交共享索引两类回归。"""
    # A：当前任务不提交共享知识索引 → 旁系损坏不阻断草稿与正式归档
    project = _bootstrap_ready_project(env, "g08a")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "改文档")
    task_id = created.fact("task_id")
    H.write_prd(project, created, H.prd(
        "改文档", "新增 `docs/notes.md`。", "- `docs/notes.md`",
        "只新增文档。", "不改代码。",
        H.plan_block(["docs/notes.md"],
                     [{"id": "a1", "statement": "说明文档存在",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    os.makedirs(project.path("docs"), exist_ok=True)
    with open(project.path("docs", "notes.md"), "w", encoding="utf-8") as handle:
        handle.write("# 说明\n")
    project.wf("task-check", "--task", task_id, "--self-review", "只新增文档")
    peer = project.wf("task-new", "--kind", "ordinary", "--title", "旁系任务")
    peer_dir = peer.fact("directory")
    peer_record = project.path(peer_dir, "task.json")
    with open(peer_record, "w", encoding="utf-8") as handle:
        handle.write("{broken")
    draft = project.wf("archive", "--task", task_id, "--draft")
    H.expect_equal(draft.code, "WF_OK", "G08A：不提交共享索引时草稿不被旁系损坏阻断")
    H.check(not (draft.fact("shared_knowledge_index") or {}).get("unreadable"),
            f"G08A：无共享索引提交不应读旁系记录：{draft.fact('shared_knowledge_index')}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "G08A：正式归档成功")
    H.check(archived.facts.get("archive_persisted", {}).get("persisted") is True,
            "G08A：归档记录已持久化")
    H.expect_equal(open(peer_record, encoding="utf-8").read(), "{broken",
                   "G08A：旁系损坏记录保持原样")

    # B：当前任务提交共享知识索引 → 草稿仍可生成并带待判事实；正式归档阻断
    project = _bootstrap_ready_project(env, "g08b")
    rel = ".wf/spec/rules/g08.md"
    task_a = _new_spec_task(project, "G08 A 规范", [rel])
    changes = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [rel],
        "content": _spec_rule_text(["src/calc.py"], "G08-A")}])
    project.wf("spec-update", "--task", task_a, "--changes", changes)
    project.wf("task-check", "--task", task_a, "--self-review", "规范变更完成")
    project.wf("task-knowledge", "--task", task_a, "--decision", "updated")
    peer = project.wf("task-new", "--kind", "ordinary", "--title", "G08 旁系任务")
    peer_dir = peer.fact("directory")
    peer_record = project.path(peer_dir, "task.json")
    with open(peer_record, "w", encoding="utf-8") as handle:
        handle.write("{broken")
    draft = project.wf("archive", "--task", task_a, "--draft")
    H.expect_equal(draft.code, "WF_OK", "G08B：提交共享索引时草稿仍可生成")
    shared = draft.fact("shared_knowledge_index") or {}
    H.check(bool(shared.get("unreadable")), f"G08B：必须给出 unreadable 事实：{shared}")
    H.check(shared.get("uncertain") is True, "G08B：无法判断相关性时必须保留待判事实")
    H.check(".wf/spec/index.md" in (shared.get("paths") or []),
            f"G08B：共享索引路径应被点名：{shared}")
    summary = "\n".join(draft.facts.get("summary") or [])
    H.check("无法解析" in summary, f"G08B：摘要必须显示旁系损坏事实：{summary[:500]}")
    text_done = project.run_tool([H.SUT_PYTHON, project.wf_path(), "archive",
                                  "--task", task_a, "--draft"])
    H.check(text_done.returncode == 0 and "WF_OK" in (text_done.stdout or ""),
            f"G08B：文本模式草稿也应成功：{text_done.stdout[:400]} {text_done.stderr[:200]}")
    H.check("无法解析" in (text_done.stdout or "")
            and "unreadable" in (text_done.stdout or ""),
            f"G08B：文本输出必须与 --json 一致显示旁系损坏事实：{text_done.stdout[:600]}")
    # 旁系损坏只作 unreadable 事实，不阻断当前任务（设计稿 §4.2）；真实缺项才阻断。
    archived = H.archive(project, task_a)
    H.expect_equal(archived.facts.get("terminal"), "normal", "G08B：旁系损坏不阻断正式归档")
    H.check(archived.facts.get("archive_persisted", {}).get("persisted") is True,
            "G08B：归档记录已持久化")
    final_shared = archived.facts.get("shared_knowledge_index") or {}
    H.check(bool(final_shared.get("unreadable")),
            f"G08B：正式归档事实仍保留 unreadable：{final_shared}")
    H.expect_equal(open(peer_record, encoding="utf-8").read(), "{broken",
                   "G08B：旁系损坏记录保持原样")
    H.check(_head_text(project, ".wf/spec/rules/g08.md") is not None,
            "G08B：本任务规则文件随共享索引一起入库")
    return "G08：旁系损坏只作 unreadable 事实不阻断；共享索引按实际引用缺项校验"


def r324_landed_business_record_retry_ignores_new_shared_refs(env):
    """R324：业务已落地只剩记录段时，B 后来新增规则不应阻断 A 的记录续做。"""
    project = _bootstrap_ready_project(env, "r324")
    rel_a = ".wf/spec/rules/r324-a.md"
    rel_b = ".wf/spec/rules/r324-b.md"
    task_a = _new_spec_task(project, "R324 A 规则", [rel_a])
    changes_a = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [rel_a],
        "content": _spec_rule_text(["src/calc.py"], "R324-A")}])
    project.wf("spec-update", "--task", task_a, "--changes", changes_a)
    project.wf("task-check", "--task", task_a, "--self-review", "A 规范完成")
    project.wf("task-knowledge", "--task", task_a, "--decision", "updated")
    rel = f".wf/.runtime/drafts/{task_a}/finish.json"
    draft = project.wf("archive", "--task", task_a, "--draft", "--out", rel)
    decision = project.fill_draft(rel, "确认收工")
    task_fact = project.wf("status", "--task", task_a).fact("task") or {}
    prd_rel = f"{task_fact['directory']}/prd.md"
    original = open(project.path(prd_rel), "rb").read()
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q '^wf: complete'; then\n"
                     f"  printf '\\n<!-- r324 record mutation -->\\n' >> '{prd_rel}'\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_a, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    finally:
        os.remove(hook)
    H.expect_equal(failed.fact("stage"), "archive.record", "R324：业务落地后停在记录段")
    with open(project.path(prd_rel), "wb") as handle:
        handle.write(original)
    # B 在 A 只剩记录段时新增自己的规则（未提交），共享索引工作树出现 B 指针
    task_b = _new_spec_task(project, "R324 B 规则", [rel_b])
    changes_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [rel_b],
        "content": _spec_rule_text(["src/calc.py"], "R324-B")}])
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    H.check(_head_text(project, rel_b) is None, "R324：B 规则尚未入库")
    done = project.wf("archive", "--task", task_a, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R324：A 只补记录段成功")
    H.expect_equal(done.facts.get("terminal"), "normal", "R324：A 正常归档")
    H.check(_head_text(project, rel_b) is None, "R324：A 的记录续做不得带走 B 的规则")
    H.check(os.path.exists(project.path(rel_b)), "R324：B 的规则仍在工作树")
    return "R324：业务已落地只剩记录段时，不因后续新增共享索引引用阻断续做"


def r325_record_only_retry_ignores_new_pending_paths(env):
    """R325：业务已落地只剩记录段时，B 在 A 模块目录新增文件不阻断 A 补记录。"""
    project = _bootstrap_ready_project(env, "r325")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "R325 模块目录任务")
    task_id = created.fact("task_id")
    H.write_prd(project, created, H.prd(
        "R325 模块目录任务", "改 `src/calc.py`。", "- `src/**`", "改实现。", "不改测试。",
        H.plan_block(["src/calc.py", "src/**"],
                     [{"id": "a1", "statement": "模块测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# R325 change\n")
    project.wf("task-check", "--task", task_id, "--self-review", "模块目录改动完成")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(rel, "确认收工")
    task_fact = project.wf("status", "--task", task_id).fact("task") or {}
    prd_rel = f"{task_fact['directory']}/prd.md"
    original = open(project.path(prd_rel), "rb").read()
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q 'wf: complete'; then\n"
                     f"  printf '\\n<!-- r325 record mutation -->\\n' >> '{prd_rel}'\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    finally:
        os.remove(hook)
    H.expect_equal(failed.fact("stage"), "archive.record", "R325：业务落地后停在记录段")
    with open(project.path(prd_rel), "wb") as handle:
        handle.write(original)
    # B 在 A 原批准模块目录里新增未提交文件：记录续做不应把它当成 A 的新待交付面
    with open(project.path("src", "b_new.py"), "w", encoding="utf-8") as handle:
        handle.write("# R325 B new file\n")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R325：A 只补记录段成功")
    H.expect_equal(done.facts.get("terminal"), "normal", "R325：A 正常归档")
    H.check(_head_text(project, "src/b_new.py") is None, "R325：记录续做不得带走 B 的新文件")
    H.check(os.path.exists(project.path("src", "b_new.py")), "R325：B 的新文件仍在工作树")
    return "R325：业务已落地只剩记录段时，不受当前待交付面新增文件与验证就绪检查阻断"


def r326_first_archive_excludes_preexisting_unchanged_path(env):
    """R326：首次归档提交后核验按固定提交清单，不把未授权接手的旧改动当漏交付。"""
    project = _bootstrap_ready_project(env, "r326")
    with open(project.path("src", "config.py"), "w", encoding="utf-8") as handle:
        handle.write("BASE = 1\n")
    project.git("add", "src/config.py")
    project.git("commit", "-qm", "add config")
    with open(project.path("src", "config.py"), "w", encoding="utf-8") as handle:
        handle.write("BASE = 1\nUSER_OLD_CHANGE = 1\n")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "R326 旧改动排除")
    task_id = created.fact("task_id")
    H.write_prd(project, created, H.prd(
        "R326 旧改动排除", "改 `src/calc.py`。", "- `src/calc.py`, `src/**`", "改实现。", "不改测试。",
        H.plan_block(["src/calc.py", "src/**"],
                     [{"id": "a1", "statement": "测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# R326 task change\n")
    project.wf("task-check", "--task", task_id, "--self-review", "只改 calc，旧 config 未接手")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    preexisting = draft.fact("preexisting_in_scope") or []
    H.check("src/config.py" in preexisting,
            f"R326：开工前旧改动应作 preexisting 事实：{preexisting}")
    decision = project.fill_draft(rel, "确认收工")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(done.facts.get("terminal"), "normal", "R326：首次归档成功")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R326：首次提交后核验不得把旧改动判为漏交付")
    committed = ((done.facts.get("commit") or {}).get("business_commit") or {}).get("paths") or []
    H.check("src/calc.py" in committed and "src/config.py" not in committed,
            f"R326：业务提交只含本任务路径：{committed}")
    H.check(_head_text(project, "src/config.py") == "BASE = 1\n",
            "R326：用户旧改动不得进入提交")
    H.check(open(project.path("src", "config.py"), encoding="utf-8").read()
            == "BASE = 1\nUSER_OLD_CHANGE = 1\n",
            "R326：用户旧改动保留在工作树")
    return "R326：首次归档按固定提交清单核验，旧改动保留且不报漏交付"


def r327_stop_commit_checks_shared_structure_refs(env):
    """R327：stop 提交共享 spec 索引时同样核引用完整性，不能留下悬空指针。"""
    project = _bootstrap_ready_project(env, "r327")
    rel_a = ".wf/spec/rules/r327-a.md"
    rel_b = ".wf/spec/rules/r327-b.md"
    task_a = _new_spec_task(project, "R327 A 规则", [rel_a])
    task_b = _new_spec_task(project, "R327 B 规则", [rel_b])
    changes_a = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [rel_a],
        "content": _spec_rule_text(["src/calc.py"], "R327-A")}])
    changes_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [rel_b],
        "content": _spec_rule_text(["src/calc.py"], "R327-B")}])
    project.wf("spec-update", "--task", task_a, "--changes", changes_a)
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    rel = f".wf/.runtime/drafts/{task_a}/r327-stop.json"
    _write_json(project, rel, [{
        "source": "human:tester", "at": "2026-12-13T00:00:00Z",
        "subject": [rel_a, ".wf/spec/index.md",
                    ".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"],
        "choice": "commit", "reason": "只提交 A 的规范变更", "object_digest": ""}])
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    blocked = project.wf("stop", "--task", task_a, "--decision", rel,
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(blocked.code, "WF_RECORD_INVALID", "R327：悬空索引引用阻断 stop 提交")
    missing = blocked.fact("missing_shared_references") or []
    H.check(any(item.get("referenced") == rel_b for item in missing),
            f"R327：必须指出缺失的对方规则：{missing}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "R327：阻断的 stop 不得提交")
    H.check(_head_text(project, rel_b) is None, "R327：B 规则未入库")
    view = project.wf("status", "--task", task_a)
    H.check(not (view.fact("task") or {}).get("pending_operation"),
            "R327：首次 stop 在引用检查失败前不得留下待恢复计划")
    paused = project.wf("task-pause", "--task", task_a, "--reason", "先暂停不提交")
    H.expect_equal(paused.code, "WF_OK", "R327：暂停仍可直接走 task-pause")
    paused_view = project.wf("status", "--task", task_a)
    H.check(not (paused_view.fact("task") or {}).get("pending_operation"),
            "R327：暂停回执不得保留未执行的 stop 恢复计划")
    project.wf("task-resume", "--task", task_a)
    # 拆分共享索引后展示新的内容并重新授权。
    for shared in (".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                   ".wf/spec/quality-checklist.md"):
        lines = open(project.path(shared), encoding="utf-8").read().splitlines()
        kept = [line for line in lines if rel_b not in line]
        with open(project.path(shared), "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept) + "\n")
    _write_json(project, rel, _signed_delivery_entries(
        project.wf("stop", "--task", task_a, "--draft"),
        [rel_a, ".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"]))
    done = project.wf("stop", "--task", task_a, "--decision", rel)
    H.expect_equal(done.code, "WF_OK", "R327：拆分共享索引后新决定可提交")
    H.check(_head_text(project, rel_a) is not None, "R327：A 规则已入库")
    H.check(_head_text(project, rel_b) is None, "R327：B 规则仍未入库")
    index_text = project.git("show", "HEAD:.wf/spec/index.md").stdout
    H.check(rel_a in index_text and rel_b not in index_text,
            "R327：提交后的共享索引不含悬空的 B 指针")
    return "R327：stop 提交共享索引复用引用完整性核验，首次失败不留计划，拆分后可重试"


def r328_abandon_commit_checks_shared_structure_refs(env):
    """R328：放弃时提交共享 spec 索引同样不能留下悬空引用，可改为保留现场。"""
    project = _bootstrap_ready_project(env, "r328")
    rel_a = ".wf/spec/rules/r328-a.md"
    rel_b = ".wf/spec/rules/r328-b.md"
    task_a = _new_spec_task(project, "R328 A 规则", [rel_a])
    task_b = _new_spec_task(project, "R328 B 规则", [rel_b])
    changes_a = _write_changes(project, task_a, [{
        "operation": "add", "new_paths": [rel_a],
        "content": _spec_rule_text(["src/calc.py"], "R328-A")}])
    changes_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [rel_b],
        "content": _spec_rule_text(["src/calc.py"], "R328-B")}])
    project.wf("spec-update", "--task", task_a, "--changes", changes_a)
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    shared = [".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
              ".wf/spec/quality-checklist.md"]
    decision_rel = f".wf/.runtime/drafts/{task_a}/r328-decision.json"
    disposition_rel = f".wf/.runtime/drafts/{task_a}/r328-disposition.json"
    _write_json(project, decision_rel, [
        {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
         "subject": f"放弃 {task_a}", "task": task_a, "object_digest": "", "choice": "放弃",
         "reason": "取消任务"}])
    _write_json(project, disposition_rel, _disposition_from_draft(
        project.wf("task-abandon", "--task", task_a, "--draft"),
        {path: ("commit", "提交已授权成果") for path in [rel_a] + shared}))
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    blocked = project.wf("task-abandon", "--task", task_a,
                         "--decision", decision_rel,
                         "--disposition", disposition_rel,
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(blocked.code, "WF_RECORD_INVALID", "R328：悬空索引引用阻断放弃提交")
    H.check(any(item.get("referenced") == rel_b
                for item in blocked.fact("missing_shared_references") or []),
            f"R328：必须指出缺失的对方规则：{blocked.facts}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "R328：阻断的放弃不得提交")
    H.check(not ((project.wf("status", "--task", task_a).fact("task") or {})
                 .get("pending_operation")),
            "R328：首次放弃在引用检查失败前不得留下待恢复计划")
    # 保留共享索引现场，只提交引用完整的 A 规则
    decision2 = f".wf/.runtime/drafts/{task_a}/r328-decision-retain.json"
    disposition2 = f".wf/.runtime/drafts/{task_a}/r328-disposition-retain.json"
    _write_json(project, decision2, [
        {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
         "subject": f"放弃 {task_a}", "task": task_a, "object_digest": "", "choice": "放弃",
         "reason": "取消任务"}])
    _write_json(project, disposition2, _disposition_from_draft(
        project.wf("task-abandon", "--task", task_a, "--draft"),
        {rel_a: ("commit", "提交 A 规则")}))
    done = project.wf("task-abandon", "--task", task_a,
                      "--decision", decision2, "--disposition", disposition2)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "R328：保留现场后放弃完成")
    H.check(_head_text(project, rel_a) is not None, "R328：A 规则已入库")
    H.check(_head_text(project, rel_b) is None, "R328：B 规则未入库")
    H.check(os.path.exists(project.path(".wf/spec/index.md")),
            "R328：共享索引现场仍保留在工作树")
    return "R328：放弃提交共享索引复用引用核验，失败不留计划，可改为保留现场"


def r329_run_terminate_preflight_shared_refs(env):
    """R329：实例终止预览展示子任务共享索引缺项，写 closing 前复用子任务提交预检。"""
    project = _bootstrap_ready_project(env, "r329")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    child = _cursor_task_id(project, run_id)
    _instance_task_prd(project, child, "第一步：补说明注释",
                       "在 `src/calc.py` 顶部补一行说明注释，不改行为。")
    H.approve(project, child, draft_name="approve.json")
    project.wf("task-start", "--task", child)
    rel_a = ".wf/spec/rules/r329-a.md"
    rel_b = ".wf/spec/rules/r329-b.md"
    changes_a = _write_changes(project, child, [{
        "operation": "add", "new_paths": [rel_a],
        "content": _spec_rule_text(["src/calc.py"], "R329-A")}])
    project.wf("spec-update", "--task", child, "--changes", changes_a)
    task_b = _new_spec_task(project, "R329 B 规则", [rel_b])
    changes_b = _write_changes(project, task_b, [{
        "operation": "add", "new_paths": [rel_b],
        "content": _spec_rule_text(["src/calc.py"], "R329-B")}])
    project.wf("spec-update", "--task", task_b, "--changes", changes_b)
    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item for item in preview.fact("tasks") or []
              if isinstance(item, dict) and item.get("task_id") == child]
    H.check(listed, f"R329：预览必须列出子任务：{preview.fact('tasks')}")
    H.check(any(item.get("referenced") == rel_b
                for item in listed[0].get("shared_missing_references") or []),
            f"R329：预览必须展示子任务共享索引缺项：{listed[0]}")
    shared = [".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
              ".wf/spec/quality-checklist.md"]
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-r329-plan.json"
    _write_json(project, plan_rel, [{
        "object": child,
        "decision_ref": [
            {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": f"放弃 {child}", "task": child, "object_digest": "", "choice": "放弃",
             "reason": "终止实例"},
        ],
        "disposition": _v_child_disposition(
            listed[0], {path: "commit" for path in [rel_a] + shared}),
        "reason": "终止实例并提交子任务规范成果",
    }])
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    blocked = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(blocked.code, "WF_RECORD_INVALID",
                   "R329：子任务提交预检必须在写 closing 前失败")
    H.check(any(item.get("referenced") == rel_b
                for item in blocked.fact("missing_shared_references") or []),
            f"R329：阻断事实必须列出缺失规则：{blocked.facts}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "R329：预检失败不得提交")
    run_view = project.wf("status", "--run", run_id)
    H.check(not (run_view.fact("run") or {}).get("closing"),
            "R329：预检失败不得写 closing")
    paused = project.wf("task-pause", "--task", child, "--reason", "预检失败后仍可正常暂停")
    H.expect_equal(paused.code, "WF_OK", "R329：子任务普通写入口不得被冻结")
    # 改为只提交引用完整的 A 规则，共享索引 retain；终止应完成
    plan2 = f".wf/.runtime/drafts/run/{run_id}-r329-plan-retain.json"
    _write_json(project, plan2, [{
        "object": child,
        "decision_ref": [
            {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": f"放弃 {child}", "task": child, "object_digest": "", "choice": "放弃",
             "reason": "终止实例"},
        ],
        "disposition": _v_child_disposition(
            listed[0], {rel_a: "commit", **{path: "retain" for path in shared}}),
        "reason": "终止实例，共享索引保留现场",
    }])
    commit_rel = _run_commit_decision(project, run_id, "终止记录组一并提交")
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan2,
                      "--decision", commit_rel)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "R329：保留现场后实例终止完成")
    H.check(_head_text(project, rel_a) is not None, "R329：A 规则已入库")
    H.check(_head_text(project, rel_b) is None, "R329：B 规则未入库")
    return "R329：终止预览展示缺项，写 closing 前预检失败，保留现场可完成终止"


def r330_deleted_rule_partial_commit_keeps_index_dangling_check(env):
    """R330：只提交规则删除、保留索引改动时，不能把旧索引链接留成悬空引用。"""
    project = _bootstrap_ready_project(env, "r330")
    rel = ".wf/spec/rules/r330-old.md"
    _seed_spec_rule(project, rel, ["src/calc.py"], "R330-OLD", index=True)
    task_id = _new_spec_task(project, "R330 删除规则", [rel])
    before = project.wf("spec", "--file", rel).fact("digest")
    changes = _write_changes(project, task_id, [{
        "operation": "delete", "old_paths": [rel], "new_paths": [],
        "before_digests": [before], "reference_dispositions": []}])
    project.wf("spec-update", "--task", task_id, "--changes", changes)
    shared = [".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
              ".wf/spec/quality-checklist.md"]
    decision = f".wf/.runtime/drafts/{task_id}/r330-decision.json"
    disposition = f".wf/.runtime/drafts/{task_id}/r330-disposition.json"
    _write_json(project, decision, [
        {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
         "subject": f"放弃 {task_id}", "task": task_id, "object_digest": "", "choice": "放弃",
         "reason": "放弃任务并保留现场"}])
    _write_json(project, disposition, _disposition_from_draft(
        project.wf("task-abandon", "--task", task_id, "--draft"),
        {rel: ("commit", "只提交规则删除")}))
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    blocked = project.wf("task-abandon", "--task", task_id,
                         "--decision", decision, "--disposition", disposition,
                         expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.expect_equal(blocked.code, "WF_RECORD_INVALID",
                   "R330：只提交删除会让 HEAD 索引留下悬空链接")
    missing = blocked.fact("missing_shared_references") or []
    H.check(any(item.get("referenced") == rel and "deleted" in item.get("reason", "")
                for item in missing),
            f"R330：必须指出被删除规则导致的旧链接悬空：{missing}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "R330：阻断时不得提交")
    H.check(not ((project.wf("status", "--task", task_id).fact("task") or {})
                 .get("pending_operation")),
            "R330：首次放弃预检失败不得留下待恢复计划")
    # 把共享索引/清单与删除一起提交后，链接同步移除，提交成功
    decision2 = f".wf/.runtime/drafts/{task_id}/r330-decision-sync.json"
    disposition2 = f".wf/.runtime/drafts/{task_id}/r330-disposition-sync.json"
    _write_json(project, decision2, [
        {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
         "subject": f"放弃 {task_id}", "task": task_id, "object_digest": "", "choice": "放弃",
         "reason": "放弃任务并提交同步后的规范删除"}])
    _write_json(project, disposition2, _disposition_from_draft(
        project.wf("task-abandon", "--task", task_id, "--draft"),
        {path: ("commit", "规则删除与索引同步一起提交") for path in [rel] + shared}))
    done = project.wf("task-abandon", "--task", task_id,
                      "--decision", decision2, "--disposition", disposition2)
    H.expect_equal(done.facts.get("terminal"), "abnormal",
                   "R330：删除与索引同步一起提交成功")
    H.check(_head_text(project, rel) is None, "R330：规则文件已从 HEAD 删除")
    index_text = project.git("show", "HEAD:.wf/spec/index.md").stdout
    H.check(rel not in index_text, "R330：提交后的索引不再引用已删除规则")
    return "R330：规则删除的局部提交会检查旧链接悬空，索引同步后提交成功"


def g09_start_verification_input_identity(env):
    """G09：开工验证在锁外运行期间输入变化，不得沿用旧绿结果推进。"""
    project = _bootstrap_ready_project(env, "g09")
    with open(project.path("fixture.txt"), "w", encoding="utf-8") as handle:
        handle.write("old\n")
    project.git("add", "fixture.txt")
    project.git("commit", "-qm", "add fixture")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "开工验证输入身份")
    task_id = created.fact("task_id")
    argv = [
        "python3", "-c",
        "from pathlib import Path; p=Path('fixture.txt'); t=p.read_text(); "
        "assert t in ('old\\n','new\\n'); p.write_text('new\\n') if t=='old\\n' else None",
    ]
    H.write_prd(project, created, H.prd(
        "开工验证输入身份", "验证读取 fixture.txt 并可能改写它。", "- `src/calc.py`",
        "只改实现。", "不改测试。",
        H.plan_block(["src/calc.py"],
                     [{"id": "a1", "statement": "既有测试通过",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv", "argv": argv},
                       "cwd": ".", "input_refs": [{"from": "project", "path": "fixture.txt"}],
                       "required": True, "consume_at": "start"}])))
    H.approve(project, task_id)
    first = project.wf("task-start", "--task", task_id,
                       expect="WF_VERIFICATION_UNREADY")
    H.expect_equal(first.code, "WF_VERIFICATION_UNREADY", "G09：输入变化必须拒绝旧绿结果")
    H.expect_equal(open(project.path("fixture.txt"), encoding="utf-8").read(), "new\n",
                   "G09：验证期间的输入变化真实发生")
    view = project.wf("status", "--task", task_id)
    task_fact = view.fact("task") or {}
    H.expect_equal(task_fact.get("phase"), "plan", "G09：失败后任务仍在 Plan")
    H.expect_equal(task_fact.get("status"), "not_started", "G09：任务未被推进到开工")
    second = project.wf("task-start", "--task", task_id)
    H.expect_equal(second.code, "WF_OK", "G09：输入稳定后重跑成功")
    started = (second.facts.get("start_verifications") or [])[0]
    H.check(started.get("inputs_digest"), f"G09：开工事实应保存输入身份：{started}")
    H.check(any(item.get("path") == "fixture.txt"
                for item in started.get("input_refs") or []),
            f"G09：开工事实应保存 input_refs 解析结果：{started}")
    H.expect_equal(second.position.get("phase"), "execute", "G09：重跑后进入 Execute")
    return "G09：开工验证输入变化拒绝旧绿，任务不推进；输入稳定后重跑成功"


def g10_unrelated_retained_wip_diagnostic(env):
    """G10：无关任务的保留 WIP 不再被写成 workspace=blocked；相交时仍阻断。"""
    project = _bootstrap_ready_project(env, "g10")
    created_a = project.wf("task-new", "--kind", "ordinary", "--title", "任务 A 后端")
    task_a = created_a.fact("task_id")
    H.write_prd(project, created_a, H.prd(
        "任务 A 后端", "改 `src/calc.py`。", "- `src/calc.py`", "改实现。", "不改测试。",
        H.plan_block(["src/calc.py"],
                     [{"id": "a1", "statement": "add 正确",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_a)
    project.wf("task-start", "--task", task_a)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    stop_rel = f".wf/.runtime/drafts/{task_a}/stop.json"
    project.wf("stop", "--task", task_a, "--draft", "--out", stop_rel, "--preview")
    _write_json(project, stop_rel, [{
        "source": "human:tester", "at": "2026-12-13T00:00:00Z",
        "subject": ["src/calc.py"], "choice": "keep",
        "reason": "保留后端改动等下一轮", "object_digest": ""}])
    project.wf("stop", "--task", task_a, "--decision", stop_rel)
    created_b = project.wf("task-new", "--kind", "ordinary", "--title", "任务 B 文档")
    task_b = created_b.fact("task_id")
    H.write_prd(project, created_b, H.prd(
        "任务 B 文档", "新增 `docs/notes.md`。", "- `docs/notes.md`", "写文档。", "不改代码。",
        H.plan_block(["docs/notes.md"],
                     [{"id": "a1", "statement": "文档存在",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_b)
    full = project.wf("status", "--task", task_b)
    short = project.wf("status", "--task", task_b, "--short")
    for label, view in (("完整视图", full), ("短视图", short)):
        workspace = next((item for item in view.facts.get("startup") or []
                          if item.get("step") == "workspace"), {})
        H.expect_equal(workspace.get("status"), "ok",
                       f"G10：{label}无关保留 WIP 不得报 workspace=blocked")
        H.expect_equal(workspace.get("blocking"), [],
                       f"G10：{label} blocking 不得列出无关路径")
        peer_paths = [path for item in workspace.get("peer_wip") or []
                      for path in item.get("paths") or []]
        H.check("src/calc.py" in peer_paths,
                f"G10：{label}应把无关保留 WIP 记为 peer_wip：{workspace}")
    H.check("task-start" in (full.next or ""), f"G10：下一步应可执行：{full.next!r}")
    H.expect_equal(full.next, short.next, "G10：完整/短视图下一步一致")
    project.wf("task-start", "--task", task_b)
    # 未登记的同伴在途交付：即使与当前触碰面相交，也保持 2026-12-08 人裁（只作 peer_wip）
    created_u = project.wf("task-new", "--kind", "ordinary", "--title", "任务 U 在途")
    task_u = created_u.fact("task_id")
    H.write_prd(project, created_u, H.prd(
        "任务 U 在途", "新增 `src/other.py`。", "- `src/other.py`", "写实现。", "不改测试。",
        H.plan_block(["src/other.py"],
                     [{"id": "a1", "statement": "文件存在",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_u)
    project.wf("task-start", "--task", task_u)
    with open(project.path("src", "other.py"), "w", encoding="utf-8") as handle:
        handle.write("VALUE = 1\n")
    created_v = project.wf("task-new", "--kind", "ordinary", "--title", "任务 V 同文件")
    task_v = created_v.fact("task_id")
    H.write_prd(project, created_v, H.prd(
        "任务 V 同文件", "也改 `src/other.py`。", "- `src/other.py`", "写实现。", "不改测试。",
        H.plan_block(["src/other.py"],
                     [{"id": "a1", "statement": "文件存在",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_v)
    full_v = project.wf("status", "--task", task_v)
    short_v = project.wf("status", "--task", task_v, "--short")
    for label, view in (("完整视图", full_v), ("短视图", short_v)):
        workspace = next((item for item in view.facts.get("startup") or []
                          if item.get("step") == "workspace"), {})
        H.expect_equal(workspace.get("status"), "ok",
                       f"G10：{label}未登记同伴相交交付不得报 workspace=blocked")
        H.expect_equal(workspace.get("blocking"), [],
                       f"G10：{label}未登记同伴交付不得进入 blocking")
        peer_paths = [path for item in workspace.get("peer_wip") or []
                      for path in item.get("paths") or []]
        H.check("src/other.py" in peer_paths,
                f"G10：{label}未登记同伴交付应记为 peer_wip：{workspace}")
    created_c = project.wf("task-new", "--kind", "ordinary", "--title", "任务 C 同文件")
    task_c = created_c.fact("task_id")
    H.write_prd(project, created_c, H.prd(
        "任务 C 同文件", "也改 `src/calc.py`。", "- `src/calc.py`", "改实现。", "不改测试。",
        H.plan_block(["src/calc.py"],
                     [{"id": "a1", "statement": "add 正确",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-m", "unittest", "discover",
                                               "-s", "tests", "-t", "."]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}])))
    H.approve(project, task_c)
    full_c = project.wf("status", "--task", task_c)
    short_c = project.wf("status", "--task", task_c, "--short")
    for label, view in (("完整视图", full_c), ("短视图", short_c)):
        workspace = next((item for item in view.facts.get("startup") or []
                          if item.get("step") == "workspace"), {})
        H.expect_equal(workspace.get("status"), "blocked",
                       f"G10：{label}相交保留 WIP 仍须 blocked")
        paths = [path for item in workspace.get("blocking") or []
                 for path in item.get("paths") or []]
        H.check("src/calc.py" in paths,
                f"G10：{label} blocking 必须点名相交路径：{workspace}")
        H.check("提交/Check" in (workspace.get("next") or ""),
                f"G10：{label}提示应指向提交/Check 处置而不是阻断开工：{workspace}")
    H.check(full_c.next == short_c.next, "G10：相交时完整/短视图下一步一致")
    H.check("task-start" in (full_c.next or ""),
            f"G10：相交保留 WIP 不应覆盖实际可执行的开工下一步：{full_c.next!r}")
    started_c = project.wf("task-start", "--task", task_c)
    H.expect_equal(started_c.code, "WF_OK", "G10：相交保留 WIP 不阻断实际开工门禁")
    return "G10：无关保留 WIP 记 peer_wip 不阻断；相交保留 WIP 仍明确 blocked"


def r5_executor_recovery(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-executor")
    config = Path(project.path(".wf/project-config.json"))
    data = json.loads(config.read_bytes())
    executable = Path(project.path("stopped-python"))
    executable.touch()
    data["python_executable"] = str(executable)
    config.write_text(json.dumps(data), encoding="utf-8")
    before = config.read_bytes()
    project.git("add", ".wf/project-config.json")
    project.git("commit", "-qm", "fixture: unavailable project executor")
    index_before = project.git("ls-files", "--stage").stdout
    head_before = project.git("rev-parse", "HEAD").stdout
    for cmd in ("status", "ready", "gate", "task-new"):
        result = project.wf(cmd, expect="WF_EXECUTOR_UNCONFIRMED")
        H.check("python_executable" in (result.next or ""), cmd)
    project.wf("help")
    project.wf("version")
    preview = project.wf("repair", "--unset-python-executable", expect="WF_OK")
    H.expect_equal(config.read_bytes(), before, "预览无写入")
    project.wf("repair", "--unset-python-executable", "--apply",
               "--preview-digest", "invalid", expect="WF_PREVIEW_STALE")
    applied = project.wf("repair", "--unset-python-executable", "--apply",
                         "--preview-digest", preview.fact("preview_fingerprint"),
                         expect="WF_OK")
    H.expect_equal(Path(applied.fact("backup")).read_bytes(), before, "配置原文备份")
    del data["python_executable"]
    H.expect_equal(json.loads(config.read_bytes()), data, "保留其余配置")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout, head_before, "修复不创建提交")
    H.expect_equal(project.git("ls-files", "--stage").stdout, index_before, "修复不改索引")
    project.wf("status")
    project.wf("task-new", "--kind", "ordinary", "--title", "恢复后创建任务")
    return "项目执行器失效时明确报错；repair 可选移除项目键后恢复，HEAD 与索引原样"


def r5_lock_recovery(env):
    import fcntl
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-lock")
    lock = Path(project.path(".wf-lock"))
    mark = b"wf-lock-v1\n"
    unknown = mark + b"\xffunknown lock\x00"
    for incomplete in (b"", b"wf-lock"):
        lock.write_bytes(incomplete)
        inode = lock.stat().st_ino
        project.wf("task-new", "--kind", "ordinary", "--title", "恢复空锁")
        H.expect_equal(lock.read_bytes(), mark, "恢复固定标记")
        H.expect_equal(lock.stat().st_ino, inode, "恢复保持 inode")
    lock.write_bytes(unknown)
    inode = lock.stat().st_ino
    for cmd in ("status", "ready", "gate"):
        _assert_next_mentions(project.wf(cmd, expect=None), "repair", cmd)
    denied = project.wf("task-new", "--kind", "ordinary", "--title", "锁仍未知",
                        expect="WF_CAPABILITY_UNAVAILABLE")
    _assert_next_mentions(denied, "repair", "未知锁")
    preview = project.wf("repair", expect="WF_OK")
    fingerprint = preview.fact("preview_fingerprint")
    with lock.open("r+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        busy = project.wf("repair", expect="WF_OK")
        H.expect_equal(busy.fact("lock_busy"), True, "预览报告实际持锁")
        project.wf("repair", "--apply", "--preview-digest", fingerprint, expect="WF_WRITER_BUSY")
        H.expect_equal(lock.read_bytes(), unknown, "持锁期间原文保持")
    lock.write_bytes(unknown + b"changed")
    project.wf("repair", "--apply", "--preview-digest", fingerprint, expect="WF_PREVIEW_STALE")
    preview = project.wf("repair", expect="WF_OK")
    repaired = project.wf("repair", "--apply", "--preview-digest",
                          preview.fact("preview_fingerprint"), expect="WF_OK")
    H.expect_equal(Path(repaired.fact("backup")).read_bytes(), unknown + b"changed", "未知锁原文备份")
    H.expect_equal(lock.stat().st_ino, inode, "未知锁修复保持 inode")
    project.wf("task-new", "--kind", "ordinary", "--title", "修复后继续创建任务")
    marker = Path(project.path(".wf/.runtime/maintenance.json"))
    marker.parent.mkdir(exist_ok=True)
    # 卸载中断留下维护标记（旧实现还会移除锁路径）；当前版本 repair 应在真实锁
    # 可取得后允许清理标记并恢复锁对象，不再以旧卸载尾段为由永久拒绝。
    marker.write_text(json.dumps({"schema_version": 2, "kind": "uninstall"}),
                      encoding="utf-8")
    lock.unlink()
    preview = project.wf("repair", expect="WF_OK")
    repaired = project.wf("repair", "--apply", "--preview-digest",
                          preview.fact("preview_fingerprint"), expect="WF_OK")
    H.check(Path(repaired.fact("backup")).exists(), "卸载中断标记原文须备份")
    H.check(not marker.exists(), "repair 应清理已中断的卸载标记")
    H.check(lock.exists() and lock.read_bytes() == mark, "repair 应恢复锁对象标记")
    return "实际持锁拒绝修复；卸载中断标记可在锁内预览确认后清理并恢复锁"


def r5_snapshot_requires_content_identity(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-snapshot")
    stray = "outside.txt"
    Path(project.path(stray)).write_text("开工前的文件\n", encoding="utf-8")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "校验开工摘要")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    relative = f"{H.task_dir(project, created)}/task.json"
    # 用 Git 捕获公开入口写出的记录，通过独立 repair 导入缺字段的旧形态。
    project.git("add", "--", relative)
    record = json.loads(project.git("show", f":{relative}").stdout)
    H.check(record["entry_snapshot"]["preexisting_digests"].get(stray),
            "当前开工记录应含面外文件摘要")
    record["entry_snapshot"].pop("preexisting_digests")
    source = project.path(".wf/.runtime/r5-snapshot.json")
    Path(source).write_text(json.dumps(record), encoding="utf-8")
    base = ("repair", "--restore", relative, "--from", source)
    preview = project.wf(*base, expect="WF_OK")
    project.wf(*base, "--apply", "--preview-digest", preview.fact("preview_fingerprint"),
               expect="WF_OK")
    Path(project.path(stray)).write_text("开工后内容变化\n", encoding="utf-8")
    Path(project.path("src/calc.py")).write_text(CALC_TOUCHED, encoding="utf-8")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "本次只交付 calc")
    H.check(stray in (checked.fact("unattributed_new") or []), "缺摘要的面外文件不能视为已证未变")
    H.check(project.git("ls-files", "--", stray).stdout == "", "面外文件不得进索引")
    return "旧开工快照按实质未核实报告，面外路径不进索引"


def r5_run_scope_without_recorded_grants(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-run-scope")
    _write_source(project, DEFINITION)
    run_id = _create_instance_only(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_flow(project, task_id, "第一步：补说明注释",
                        "在 `src/calc.py` 顶部补一行说明注释，不改行为。",
                        write=lambda: Path(project.path("src/calc.py")).write_text(
                            CALC_TOUCHED, encoding="utf-8"))
    project.wf("run", "advance", "--run", run_id)
    decision, _ = _finish_decision(project, run_id, name="r5-finish.json")
    project.wf("run", "finish", "--run", run_id, "--decision", decision)
    relative = f".wf/workflow-runs/{run_id}.json"
    record = json.loads(project.git("show", f"HEAD:{relative}").stdout)
    source = project.path(".wf/.runtime/r5-run.json")
    base = ("repair", "--restore", relative, "--from", source)

    def recover_fixture():
        Path(source).write_text(json.dumps(record), encoding="utf-8")
        preview = project.wf(*base, expect="WF_OK")
        project.wf(*base, "--apply", "--preview-digest", preview.fact("preview_fingerprint"),
                   expect="WF_OK")
        project.git("add", "--", relative)

    H.check(record["closing"].pop("close_token"), "当前结案写出令牌")
    recover_fixture()
    project.git("commit", "-qm", f"wf: run finish {run_id}\n\nwf-task: {run_id}")
    evidence = _inspect_run_closing(project, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "insufficient", "无结案令牌时不按标题推定来源")
    H.check("commit" not in evidence, "来源不明时不归因给猜测的提交")
    H.expect_equal(project.wf("status", "--run", run_id).fact("run")["complete"], True,
                   "来源诊断不改变已入库的本地结案")

    H.check(record["closing"].pop("record_group"), "结案记录须有固定记录组")
    record["closing"].pop("commit_grants")
    recover_fixture()
    project.git("commit", "-qm", "fixture: legacy closing scope")
    status = project.wf("status", "--run", run_id)
    evidence = _inspect_run_closing(project, run_id).get("record_scope_evidence") or {}
    H.expect_equal(evidence.get("state"), "insufficient", "缺结案范围的来源证据")
    H.expect_equal(status.fact("run")["complete"], False, "缺固定清单的终态不可核实")
    _assert_next_mentions(status, "inspect", "status")
    gate = project.wf("gate", "--run", run_id, expect=None)
    H.expect_equal(gate.fact("persisted"), False, "gate 与状态一致")
    _assert_next_mentions(gate, "inspect", "gate")
    before = [project.git(*args).stdout for args in (
        ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain"))]
    for operation in ("finish", "terminate"):
        result = project.wf("run", operation, "--run", run_id, expect="WF_HISTORY_UNRESOLVED")
        H.expect_equal(result.fact("persisted"), False, f"{operation} 不完成旧记录")
        _assert_next_mentions(result, "inspect", operation)
    after = [project.git(*args).stdout for args in (
        ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain"))]
    H.expect_equal(after, before, "拒绝期间保持 Git HEAD、Index 和工作树")
    return "缺固定组的旧终态只读诊断，结案入口不重建组、不提交"


def r5_inspect_historical_run_group(env):
    project, run_id, _task = _create_artifact_run(env, "r5-historical")
    decision, _ = _finish_decision(project, run_id, name="r5-historical.json")
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "原工作区提交回读通过")
    relative = _artifact_rel(run_id)
    _write_cases(project, run_id, "# 完成后由人另行修改的产物\n")
    project.git("add", "--", relative)
    project.git("commit", "-qm", "fixture: independent edit after closing")
    clone = _clean_clone(project, "r5-historical-clone")
    H._deploy(clone)
    head = clone.git("rev-parse", "HEAD").stdout
    index = clone.git("ls-files", "--stage").stdout
    snapshot = clone.git("status", "--porcelain").stdout

    status = clone.wf("status", "--run", run_id)
    H.expect_equal(status.fact("run")["complete"], True, "按本检出已有终态和记录入库事实报告")
    H.expect_equal(status.fact("run")["record_scope_evidence"], None, "日常状态无需溯源")
    report = _inspect_run_closing(clone, run_id)
    H.check(relative in report["record_content_mismatches"], "inspect 必须列出历史内容偏差")
    H.expect_equal(clone.wf("gate", "--run", run_id).fact("persisted"), True, "gate 同状态投影")
    H.expect_equal(clone.wf("run", "finish", "--run", run_id).fact("persisted"), True,
                   "已结案实例只读重入")
    H.expect_equal(clone.git("rev-parse", "HEAD").stdout, head, "诊断与重入不改 HEAD")
    H.expect_equal(clone.git("ls-files", "--stage").stdout, index, "诊断与重入不改索引")
    H.expect_equal(clone.git("status", "--porcelain").stdout, snapshot, "诊断与重入不写工作树")
    return "当前检出报告已结案，历史产物差异只读 inspect 可见"


def r5_spec_advisory(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-spec-advisory")

    def approve_config(title):
        """把当前工作树的配置纳入一次已批准 baseline-apply（有效配置快照）。"""
        created = project.wf("task-new", "--kind", "bootstrap", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, BOOTSTRAP_PRD)
        H.approve(project, task_id, quote="批准配置更新")
        project.wf("task-start", "--task", task_id)
        H.baseline_apply(project, task_id,
                         [".wf/project-config.json"],
                         quote="批准更新后的项目配置")
        project.wf("task-check", "--task", task_id,
                   "--self-review", "配置按已审提案更新")
        archived = H.archive(project, task_id)
        H.expect_equal(archived.facts.get("terminal"), "normal", "配置更新任务归档")

    relative = ".wf/spec/rules/observe-age.md"
    _seed_spec_rule(project, relative, ["src/calc.py"], "保留算术接口", index=True)
    rule = Path(project.path(relative))
    rule.write_text(rule.read_text(encoding="utf-8").replace("2026-12-13", "2000-01-01"),
                    encoding="utf-8")
    config = Path(project.path(".wf/project-config.json"))
    values = json.loads(config.read_bytes())
    values["inspection_every_tasks"] = 1
    config.write_text(json.dumps(values), encoding="utf-8")
    project.git("add", "--", relative, ".wf/spec/index.md", ".wf/spec/pre-dev-checklist.md",
                ".wf/spec/quality-checklist.md")
    project.git("commit", "-qm", "fixture: expired rule and inspection cadence")
    approve_config("批准巡检节奏配置")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "应用现有规则")
    task = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task)
    project.wf("task-start", "--task", task)
    Path(project.path("src/calc.py")).write_text(CALC_TOUCHED, encoding="utf-8")
    project.wf("task-check", "--task", task, "--self-review", "依据现有算术规则检查")
    status = project.wf("status", "--task", task)
    hints = status.fact("spec_verification") or {}
    H.check(any(row.get("path") == relative and row.get("reason") == "expired"
                for row in hints.get("needs") or []), "完整状态须报告到期")
    project.wf("gate", "--task", task, "--due", "before_archive")
    archived = H.archive(project, task)
    H.expect_equal(archived.fact("archive_persisted")["persisted"], True, "到期不阻断归档")
    H.check("inspection_hint" not in archived.facts, "归档不执行巡检")
    H.expect_equal(project.wf("status").fact("inspection_hint")["due"], True, "项目总览提示巡检")
    H.check("reclaim_candidates" in project.wf("inspect").fact("governance")["spec_usage"],
            "回收候选由只读巡检报告")
    values.update(spec_verify_days=0, spec_reclaim_tasks=0, inspection_every_tasks=0)
    config.write_text(json.dumps(values), encoding="utf-8")
    invalid = project.wf("status")
    H.expect_equal(invalid.fact("inspection_hint")["due"], None, "非法周期只影响提示")
    H.check({item.get("key") for item in invalid.warnings}
            >= {"spec_verify_days", "spec_reclaim_tasks", "inspection_every_tasks"},
            "错误配置须逐项提示")
    allowed = project.wf("task-new", "--kind", "ordinary", "--title", "未批准提示配置不阻断任务")
    H.check(allowed.fact("task_id"), f"提示类配置草稿不应阻断普通任务创建：{allowed.facts}")
    approve_config("批准提示配置更新")
    project.wf("task-new", "--kind", "ordinary", "--title", "提示配置批准后仍可创建任务")
    return "规则到期可见，归档直接完成，项目总览提醒后按需巡检（提示配置草稿不阻断任务）"


def r5_legacy_skip_record(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "r5-legacy-skip")
    definition = _skippable_definition("legacy-skip", {"mode": "unused"})
    run_id = _create_run(project, "legacy-skip", definition)
    _skip_step(project, run_id)
    task, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "修复 add", "补一行说明", ["src/calc.py"],
              [{"from": "step", "step": "s1", "output": "cases"}])
    _approve_start_check_archive(project, task, lambda: _write_calc(project, CALC_TOUCHED))
    H.archive(project, task)
    project.wf("run", "advance", "--run", run_id)
    relative = _run_record_rel(run_id)
    project.git("add", "--", relative)
    original = project.git("show", f":{relative}").stdout
    project.git("commit", "-qm", "fixture: preserve current skip record", "--", relative)
    record = json.loads(original)
    skipped = record["step_results"]["s1"]
    H.expect_equal(skipped["decision"], "skip", "当前推进记录字符串选项")
    skipped["decision"] = skipped.pop("decision_detail")
    source = Path(project.path(".wf/.runtime/legacy-skip.json"))
    base = ("repair", "--restore", relative, "--from", str(source))

    def restore(text):
        source.write_text(text, encoding="utf-8")
        preview = project.wf(*base, expect="WF_OK")
        project.wf(*base, "--apply", "--preview-digest", preview.fact("preview_fingerprint"),
                   expect="WF_OK")

    restore(json.dumps(record))
    head = project.git("rev-parse", "HEAD").stdout
    refused = project.wf("run", "finish", "--run", run_id, expect="WF_ACTION_INCOMPLETE")
    H.check(any(row.get("step") == "s1" for row in refused.fact("illegal_skips") or []),
            "缺当前形状的旧决定必须列为非法略过")
    _assert_next_mentions(refused, "repair", "旧略过决定")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout, head, "拒绝不产生提交")
    restore(original)
    decision, _ = _finish_decision(project, run_id, name="r5-skip-finish.json")
    finished = project.wf("run", "finish", "--run", run_id, "--decision", decision)
    H.expect_equal(finished.fact("persisted"), True, "恢复当前形状后可正常完成")
    return "旧 dict 决定被拒，当前字符串决定完成同一实例"


def archive_binds_shown_content(env):
    from pathlib import Path

    for flag in ("--from-draft", "--decision"):
        project = _bootstrap_ready_project(env, "content-" + flag[2:])
        task = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                 "验证同一归档决定")
        project.wf("task-check", "--task", task, "--self-review", "初始内容")
        original = _v_finish_decision(project, task)
        quote = ("--quote", "确认收工", "--source", "human:tester") if flag == "--from-draft" else ()
        args = ("archive", "--task", task, flag, original, *quote)
        path = Path(project.path("src/calc.py"))
        path.write_text(path.read_text(encoding="utf-8") + "\n# changed after preview\n",
                        encoding="utf-8")
        project.wf("task-check", "--task", task, "--self-review", "变化后新检查")
        snapshot = [project.git(*args).stdout for args in (
            ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain"))]
        task_record = next(Path(project.root).glob(f".wf/tasks/*{task}*/task.json"))
        before_record = task_record.read_bytes()
        stale = project.wf(*args, expect="WF_PREVIEW_STALE")
        _assert_next_mentions(stale, "--draft", flag)
        _assert_next_mentions(stale, f"archive --task {task}", flag)
        H.expect_equal(task_record.read_bytes(), before_record, "拒绝时不启动归档动作")
        H.expect_equal([project.git(*args).stdout for args in (
            ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain"))],
            snapshot, "拒绝保持外部 Git 事实")
        current = _v_finish_decision(project, task, name="fresh.json")
        project.wf("task-check", "--task", task, "--self-review", "同内容重检")
        archived = project.wf("archive", "--task", task, flag, current, *quote)
        H.expect_equal(archived.fact("archive_persisted")["persisted"], True, "同内容决定保持有效")
    return "两个入口均拒绝旧内容，接受同内容重检"


def local_executor_trust(env):
    import re
    from pathlib import Path

    p = _bootstrap_ready_project(env, "local-executor")
    config = Path(p.path(".wf/project-config.json"))
    values = json.loads(config.read_bytes())
    python = os.path.realpath(H.SUT_PYTHON)
    alternate = Path(p.path(".venv", "bin", "python"))
    alternate.parent.mkdir(parents=True, exist_ok=True)
    pyvenv = Path(p.path(".venv", "pyvenv.cfg"))
    pyvenv.write_text("", encoding="utf-8")
    alternate.symlink_to(python)
    values["python_executable"] = str(alternate)
    config.write_text(json.dumps(values), encoding="utf-8")
    # 空 pyvenv.cfg 不是标准 venv，不能借例外逃出项目。
    p.wf("status", expect="WF_PATH_INVALID")
    home = os.path.dirname(python)
    basename = os.path.basename(python)
    match = re.match(r"^python(\d+)\.(\d+)", basename)
    version = f"{match.group(1)}.{match.group(2)}.0" if match else "3.11.0"
    pyvenv.write_text(f"home = {home}\nversion = {version}\n"
                      "include-system-site-packages = false\n", encoding="utf-8")
    Path(p.path(".venv", "bin", "activate")).write_text("# venv activate\n", encoding="utf-8")
    # 普通目录伪造一个不完整的 pyvenv.cfg，也不能借 venv 例外执行项目外解释器。
    plain = Path(p.path("plain-directory", "bin", "python"))
    plain.parent.mkdir(parents=True, exist_ok=True)
    Path(p.path("plain-directory", "pyvenv.cfg")).write_text(
        f"home = {home}\nversion = {version}\n"
        "include-system-site-packages = false\n", encoding="utf-8")
    plain.symlink_to(python)
    values["python_executable"] = str(plain)
    config.write_text(json.dumps(values), encoding="utf-8")
    p.wf("status", expect="WF_PATH_INVALID")
    # 项目内标准 venv 链接直接采用，不需要编辑 ~/.wf/config.json。
    values["python_executable"] = str(alternate)
    config.write_text(json.dumps(values), encoding="utf-8")
    p.wf("status")
    # 项目内一般符号链接指向项目外：不是 venv 链接，拒绝。
    local_link = Path(p.path("local-python"))
    local_link.symlink_to(python)
    values["python_executable"] = str(local_link)
    config.write_text(json.dumps(values), encoding="utf-8")
    p.wf("status", expect="WF_PATH_INVALID")
    local_link.unlink()
    # 直接给出的项目外路径被拒，不静默回退。
    values["python_executable"] = python
    config.write_text(json.dumps(values), encoding="utf-8")
    outside = p.wf("status", expect="WF_PATH_INVALID")
    H.check("escapes project root" in json.dumps(outside.facts, ensure_ascii=False),
            "项目外路径必须被拒")
    # 失效的项目路径明确报错，不静默换解释器。
    alternate.unlink()
    values["python_executable"] = str(alternate)
    config.write_text(json.dumps(values), encoding="utf-8")
    blocked = p.wf("status", expect="WF_EXECUTOR_UNCONFIRMED")
    H.check("python_executable" in (blocked.next or ""), "失效项目键给出修复出口")
    return "venv 链接例外、项目外路径/一般外链拒绝；失效明确报错不静默回退"


def stop_and_abandon_bind_shown_content(env):
    from pathlib import Path

    for operation in ("stop", "task-abandon"):
        project = _bootstrap_ready_project(env, f"content-{operation}")
        task = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                                 "授权所展示的提交")
        rel = "src/calc.py"
        decision = f".wf/.runtime/drafts/{task}/delivery.json"
        disposition = f".wf/.runtime/drafts/{task}/disposition.json"
        args = [operation, "--task", task, "--decision", decision]
        if operation == "task-abandon":
            args += ["--disposition", disposition]

        def signed():
            preview = project.wf(operation, "--task", task, "--draft")
            H.check(rel in preview.fact("commit_contents"), "预览展示提交对象的 Git 内容身份")
            if operation == "stop":
                return _signed_delivery_entries(preview, [rel]), None
            abandon = dict(preview.fact("draft")[0], source="human:tester",
                           reason="放弃并提交成果")
            return [abandon], _v_disposition(preview)

        def git_snapshot():
            return tuple(project.git(*flags).stdout for flags in (
                ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("diff", "--binary")))

        shown, shown_disp = signed()
        if shown_disp is not None:
            _write_json(project, disposition, shown_disp)
        path = Path(project.path(rel))
        path.write_bytes(path.read_bytes() + b"\n# changed after the draft\n")
        base = git_snapshot()
        task_record = next(Path(project.root).glob(f".wf/tasks/*{task}*/task.json"))
        before_record = task_record.read_bytes()
        variants = [shown]
        if operation == "stop":
            # stop 的显式条目自带摘要：空摘要/照抄旧摘要都必须拒绝。
            variants.append([*shown[:-1], dict(shown[-1], object_digest="")])
        for entries in variants:
            _write_json(project, decision, entries)
            stale = project.wf(*args, expect="WF_PREVIEW_STALE")
            _assert_next_mentions(stale, "--draft", operation)
            H.expect_equal(task_record.read_bytes(), before_record, "旧决定未启动提交计划")
            H.expect_equal(git_snapshot(), base, "旧决定未改变 HEAD、索引、工作树")
        current, current_disp = signed()
        _write_json(project, decision, current)
        if current_disp is not None:
            _write_json(project, disposition, current_disp)
        project.wf(*args, expect="WF_OK")
        H.check("changed after the draft" in project.git("show", f"HEAD:{rel}").stdout,
                "新决定只提交当前显示的内容")
        H.expect_equal(project.git("diff", "--cached", "--name-only").stdout, "", "未留下暂存项")
    return "stop 和 task-abandon 都拒绝过期或空摘要，接受重新展示的内容"


def damaged_project_config_recovery(env):
    from pathlib import Path

    project = _bootstrap_ready_project(env, "damaged-project-config")
    task = _start_buggy_task(project, {"from": "project", "path": "tests/test_calc.py"},
                             "验证配置损坏时的命令边界")
    # 损坏配置前先备一个已批准但未开工的任务：损坏后 task-start 也须被配置判定阻断。
    _pending_created, pending_task = _declared_input_task(
        project, {"from": "project", "path": "tests/test_calc.py"},
        "损坏配置前已批准但未开工")
    H.approve(project, pending_task, quote="批准未开工任务方案")
    config_path = ".wf/project-config.json"
    config = Path(project.path(config_path))
    original = config.read_bytes()
    source = Path(project.path(".wf/.runtime/verified-config.json"))
    source.write_bytes(original)
    damaged = (b'{"schema_version":1,', b'null', b'\xff',
               b'{"schema_version":1,"schema_version":1}')
    restore = ("repair", "--restore", config_path, "--from", str(source))

    def _assert_restore_exit(result, label):
        facts = result.facts or {}
        diagnostic = facts.get("project_config") or {}
        texts = [result.next or "", diagnostic.get("recovery") or ""]
        texts.extend(item for item in (facts.get("exits") or []) if isinstance(item, str))
        joined = "\n".join(texts)
        H.check("repair --restore .wf/project-config.json" in joined,
                f"{label}：出口应指向 repair --restore .wf/project-config.json，"
                f"实际 code={result.code} next={result.next!r} "
                f"recovery={diagnostic.get('recovery')!r} exits={facts.get('exits')!r}")

    for content in damaged:
        config.write_bytes(content)
        # 坏配置下只读视图与不依赖配置的动作仍可达：引导层不把它当执行器失效。
        for flags in (("status",), ("status", "--task", task, "--short"), ("inspect",)):
            view = project.wf(*flags, expect="WF_OK")
            _assert_restore_exit(view, " ".join(flags))
        ready = project.wf("ready", expect="WF_OK")
        _assert_restore_exit(ready, "ready")
        ready_tasks = {item.get("id"): item for item in (ready.facts.get("tasks") or [])
                       if isinstance(item, dict)}
        H.check("WF_CAPABILITY_UNAVAILABLE" in (ready_tasks.get(task) or {}).get("blockers", []),
                f"ready 应显示配置不可用阻断：{ready_tasks.get(task)!r}")
        # 依赖配置的动作继续阻断，出口指向修复配置（不是旧的 WF_EXECUTOR_UNCONFIRMED）。
        created = project.wf("task-new", "--title", "不能以损坏配置创建", expect=None)
        H.check(created.code != "WF_OK", "损坏配置下 task-new 必须被阻断")
        _assert_restore_exit(created, "task-new")
        gate = project.wf("gate", "--task", task, "--due", "before_check", expect=None)
        H.check(gate.code != "WF_OK", "损坏配置下 gate 必须被阻断")
        _assert_restore_exit(gate, "gate")
        checked = project.wf("task-check", "--task", task, "--self-review", "配置损坏前置",
                             expect=None)
        H.check(checked.code != "WF_OK", "损坏配置下 task-check 必须被阻断")
        _assert_restore_exit(checked, "task-check")
        started = project.wf("task-start", "--task", pending_task, expect=None)
        H.check(started.code != "WF_OK", "损坏配置下 task-start 必须被阻断")
        _assert_restore_exit(started, "task-start")
    project.wf("task-pause", "--task", task, "--reason", "暂停不消费项目配置",
               expect="WF_OK")
    source.write_bytes(damaged[-1])
    project.wf(*restore, expect="WF_RECORD_INVALID")
    source.write_bytes(original)
    snapshot = tuple(project.git(*flags).stdout for flags in (
        ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain")))
    preview = project.wf(*restore, expect="WF_OK")
    H.expect_equal(config.read_bytes(), damaged[-1], "只读预览保留原文")
    project.wf(*restore, "--apply", expect="WF_PREVIEW_STALE")
    source.write_bytes(original + b"\n")
    project.wf(*restore, "--apply", "--preview-digest", preview.fact("preview_fingerprint"),
               expect="WF_PREVIEW_STALE")
    source.write_bytes(original)
    H.expect_equal(tuple(project.git(*flags).stdout for flags in (
        ("rev-parse", "HEAD"), ("ls-files", "--stage"), ("status", "--porcelain"))),
        snapshot, "被拒绝的修复不改 Git 状态")
    applied = project.wf(*restore, "--apply", "--preview-digest",
                         preview.fact("preview_fingerprint"), expect="WF_OK")
    backup = Path(applied.fact("backup"))
    H.expect_equal(backup.read_bytes(), damaged[-1], "损坏配置原文逐字节备份")
    H.expect_equal(config.read_bytes(), original, "恢复经人核实的配置")
    H.expect_equal(tuple(project.git(*flags).stdout for flags in (
        ("rev-parse", "HEAD"), ("ls-files", "--stage"))), snapshot[:2], "恢复不创建提交、不修改暂存")
    project.wf("status")
    project.wf("task-new", "--title", "配置恢复后可创建")
    return "损坏配置下只读视图/暂停可达、依赖配置的动作阻断；独立 repair 可预览恢复并保留原文"


def uninstall_keeps_lock(env):
    from pathlib import Path
    import fcntl

    p = _bootstrap_ready_project(env, "uninstall-lock")
    path = Path(p.path(".wf-lock"))
    inode = path.stat().st_ino
    preview = p.wf("uninstall", expect="WF_OK")
    digest = preview.fact("preview_fingerprint")
    with path.open("r+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        p.wf("uninstall", "--apply", "--preview-digest", digest, expect="WF_WRITER_BUSY")
        H.expect_equal(path.stat().st_ino, inode, "持锁时不替换")
    applied = p.wf("uninstall", "--apply", "--preview-digest", digest, expect="WF_OK")
    H.expect_equal(applied.fact("lock_retained"), True, "回执报告保留")
    H.expect_equal(path.stat().st_ino, inode, "卸载始终保留同一 inode")
    H.check("/.wf-lock" in Path(p.path(".gitignore")).read_text(encoding="utf-8").splitlines(),
            "忽略行保留")
    return "卸载尊重持锁者并保留锁 inode"



# --------------------------------------------------- 2026-12-21 业务操作契约统一（F01–F09）

def _u_git_state(project, paths=("src/calc.py",)):
    return {
        "head": project.git("rev-parse", "HEAD").stdout.strip(),
        "stage": project.git("ls-files", "--stage").stdout,
        "diff": project.git("diff", "--binary").stdout,
        "cached": project.git("diff", "--cached", "--binary").stdout,
        "status": project.git("status", "--porcelain").stdout,
        "files": {path: (open(project.path(path), "rb").read()
                         if os.path.exists(project.path(path)) else None)
                  for path in paths},
    }


def _u_new_started(project, title, touch_paths, input_refs=()):
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    block = H.plan_block(
        list(touch_paths),
        [{"id": "a1", "statement": "目标达成且既有测试通过",
          "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover",
                                  "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": list(input_refs),
          "required": True, "consume_at": "check"}])
    H.write_prd(project, created, H.prd(
        title, "按任务目标修改并保持既有测试通过",
        "\n".join(f"- `{path}`" for path in touch_paths),
        "做最小改动，不改变接口契约。", "不改基线、不改 README。", block))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    return task_id


def _u_task_directory(project, task_id):
    view = project.wf("status", "--task", task_id)
    directory = (view.facts.get("task") or {}).get("directory")
    H.check(directory, f"任务视图缺 directory：{view.text()[:400]}")
    return directory


def _u_record_bytes(project, task_id):
    directory = _u_task_directory(project, task_id)
    with open(project.path(directory, "task.json"), "rb") as handle:
        return handle.read()


def _u_abandon_decision(project, task_id, commit_paths=(), name="abandon.json",
                        reason="放弃并处置", retain_paths=()):
    """放弃决定 + 带预览内容身份的去向文件（commit 授权条目已退役）。

    返回 `(decision_rel, draft_facts, entries, disposition_rel)`；`commit_paths` 里的
    路径按 commit 处置，`retain_paths` 保留现场，其余按 retain。要换去向就重新出草稿。
    """
    rel = f".wf/.runtime/drafts/{task_id}/{name}"
    draft = project.wf("task-abandon", "--task", task_id, "--draft", "--out", rel,
                       "--force")
    entries = _read_json(project, rel)
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "human:tester" if key == "source" else reason
        entry.setdefault("source", "human:tester")
        entry.setdefault("reason", reason)
    _write_json(project, rel, entries)
    actions = {path: ("commit", "提交该路径") for path in commit_paths}
    actions.update({path: ("retain", "保留现场") for path in retain_paths})
    disp = json.loads(json.dumps(draft.fact("disposition_draft") or {}))
    if disp.get("contents"):
        for item in disp.get("changes") or []:
            path = item.get("object") or item.get("path")
            action, why = actions.get(path, ("retain", "保留现场"))
            item["action"] = action
            item["reason"] = why
        disp_rel = f".wf/.runtime/drafts/{task_id}/{name}.disp.json"
        _write_json(project, disp_rel, disp)
    else:
        disp_rel = None
    return rel, draft, entries, disp_rel


def _u_finish_digest(project, decision_path):
    entries = _read_json(project, decision_path)
    return next(entry.get("object_digest") for entry in entries
                if entry.get("choice") == "finish")


def u01_abandon_decision_object_binding(env):
    """F01：任务 A 的放弃决定不能终止任务 B；拒绝后零业务变化且 A/B 可继续。"""
    for label, with_wip in (("clean", False), ("wip", True)):
        project = _bootstrap_ready_project(env, f"u01-{label}")
        a = _u_new_started(project, f"U01 A {label}", ["src/calc.py"])
        b = _u_new_started(project, f"U01 B {label}", ["src/calc.py"])
        if with_wip:
            with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
                handle.write(f"\n# u01 B wip {label}\n")
        rel_a, _draft, _entries, _disp_a = _u_abandon_decision(project, a, name="a-abandon.json")
        args = ["task-abandon", "--task", b, "--decision", rel_a]
        if with_wip:
            disp = f".wf/.runtime/drafts/{b}/disposition.json"
            _write_json(project, disp, _disposition_from_draft(
                project.wf("task-abandon", "--task", b, "--draft"),
                {"src/calc.py": ("retain", "保留 B 现场")}))
            args += ["--disposition", disp]
        before = _u_git_state(project, ["src/calc.py"])
        record_before = _u_record_bytes(project, b)
        rejected = project.wf(*args, expect="WF_RECORD_INVALID")
        H.check("does not belong" in json.dumps(rejected.facts, ensure_ascii=False)
                or "当前任务" in (rejected.next or ""),
                f"U01 {label}：错误对象决定必须明确拒绝：{rejected.text()[:600]}")
        H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                       f"U01 {label}：拒绝不得改变 HEAD/Index/工作树")
        H.expect_equal(_u_record_bytes(project, b), record_before,
                       f"U01 {label}：拒绝不得改写任务 B 记录")
        view_b = project.wf("status", "--task", b)
        view_a = project.wf("status", "--task", a)
        H.expect_equal((view_b.facts.get("task") or {}).get("status"), "in_progress",
                       f"U01 {label}：B 必须仍可继续")
        H.expect_equal((view_a.facts.get("task") or {}).get("status"), "in_progress",
                       f"U01 {label}：A 必须仍可继续")
        H.check(not (view_b.facts.get("task") or {}).get("pending_operation"),
                f"U01 {label}：拒绝不得留下待恢复计划")
        paused = project.wf("task-pause", "--task", a, "--reason", "U01 仍可暂停")
        resumed = project.wf("task-resume", "--task", a)
        H.expect_equal(paused.code, "WF_OK", f"U01 {label}：A 暂停入口仍可用")
        H.expect_equal(resumed.code, "WF_OK", f"U01 {label}：A 恢复入口仍可用")
        rel_b, _draft_b, _entries_b, _disp_b = _u_abandon_decision(project, b, name="b-abandon.json")
        args_b = ["task-abandon", "--task", b, "--decision", rel_b]
        if with_wip:
            args_b += ["--disposition", _disp_b]
        done = project.wf(*args_b)
        H.expect_equal(done.facts.get("terminal"), "abnormal",
                       f"U01 {label}：B 用自有决定可正常放弃")
        if with_wip:
            H.check("# u01 B wip" in open(project.path("src", "calc.py"),
                                          encoding="utf-8").read(),
                    f"U01 {label}：保留的 WIP 不得丢失")
    return "F01：错对象决定零变化被拒，A/B 均可继续并按各自决定处理"


def u02_abandon_disposition_consistency(env):
    """F02：逐路径去向唯一且与提交授权一致；冲突/重复/缺失去向零提交。"""
    # 1) 同一路径既 commit 又 retain（含不同路径写法）→ 拒绝且零副作用
    project = _bootstrap_ready_project(env, "u02-conflict")
    task_id = _u_new_started(project, "U02 冲突", ["src/calc.py"])
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# u02 conflict wip\n")
    rel, draft, entries, disp0 = _u_abandon_decision(project, task_id, [],
                                                     name="conflict.json")
    # 同一实际路径同时给 commit 与 retain（不同写法）→ 去向重复/冲突，拒绝且零副作用
    disp = f".wf/.runtime/drafts/{task_id}/conflict-disp.json"
    conflict = _read_json(project, disp0)
    conflict["changes"] = [
        {"object": "src/calc.py", "action": "commit", "reason": "提交",
         "object_digest": (conflict["changes"][0].get("object_digest")
                           if conflict["changes"] else None)},
        {"object": "./src/calc.py", "action": "retain", "reason": "保留现场"}]
    _write_json(project, disp, conflict)
    before = _u_git_state(project, ["src/calc.py"])
    record_before = _u_record_bytes(project, task_id)
    rejected = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                          "--disposition", disp, expect="WF_RECORD_INVALID")
    H.check("duplicate" in json.dumps(rejected.facts, ensure_ascii=False)
            or "conflict" in json.dumps(rejected.facts, ensure_ascii=False),
            f"U02：同一实际路径的提交与保留冲突必须说明原因：{rejected.text()[:600]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                   "U02：冲突拒绝不得改变 Git 状态")
    H.expect_equal(_u_record_bytes(project, task_id), record_before,
                   "U02：冲突拒绝不得改写任务记录")
    # 不同路径表示形式的同一实际路径：disposition 重复
    disp_dup = f".wf/.runtime/drafts/{task_id}/dup-disp.json"
    dup_payload = _read_json(project, disp0)
    dup_payload["changes"] = [
        {"object": "src/calc.py", "action": "retain", "reason": "保留"},
        {"object": "./src/calc.py", "action": "retain", "reason": "又一条保留"}]
    _write_json(project, disp_dup, dup_payload)
    dup = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                     "--disposition", disp_dup, expect="WF_RECORD_INVALID")
    H.check("duplicate" in json.dumps(dup.facts, ensure_ascii=False),
            f"U02：不同写法的同一实际路径必须判重：{dup.text()[:600]}")
    # 缺失 action
    disp_no_action = f".wf/.runtime/drafts/{task_id}/no-action.json"
    no_action = _read_json(project, disp0)
    no_action["changes"] = [{"object": "src/calc.py", "reason": "去向未写"}]
    _write_json(project, disp_no_action, no_action)
    missing_action = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                                "--disposition", disp_no_action,
                                expect="WF_RECORD_INVALID")
    H.check("action" in json.dumps(missing_action.facts, ensure_ascii=False),
            f"U02：缺少 action 必须被拒：{missing_action.text()[:600]}")
    # 缺失去向（无 disposition → 预览；部分覆盖 → 未覆盖）
    preview = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                         expect="WF_SEMANTIC_DECISION")
    H.check("src/calc.py" in ((preview.facts.get("preview") or {}).get("uncommitted") or []),
            f"U02：缺 disposition 必须回预览待处置路径：{preview.text()[:600]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                   "U02：缺失去向拒绝不得改变 Git 状态")

    # 2) 部分路径 commit、其余 retain 合法；用户独立暂存/未跟踪内容保持
    project2 = _bootstrap_ready_project(env, "u02-partial")
    task2 = _u_new_started(project2, "U02 部分提交保留",
                           ["src/calc.py", "src/extra.py"])
    with open(project2.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# u02 partial calc\n")
    with open(project2.path("src", "extra.py"), "w", encoding="utf-8") as handle:
        handle.write("# u02 retained extra\n")
    with open(project2.path("user-staged.txt"), "w", encoding="utf-8") as handle:
        handle.write("staged by user\n")
    with open(project2.path("user-untracked.txt"), "w", encoding="utf-8") as handle:
        handle.write("untracked by user\n")
    project2.git("add", "user-staged.txt")
    staged_before = project2.git("ls-files", "--stage", "--", "user-staged.txt").stdout
    rel2, _draft2, _entries2, disp2 = _u_abandon_decision(
        project2, task2, ["src/calc.py"], name="partial.json",
        retain_paths=["src/extra.py"])
    done = project2.wf("task-abandon", "--task", task2, "--decision", rel2,
                       "--disposition", disp2)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "U02：部分提交保留完成")
    H.check("# u02 partial calc" in project2.git("show", "HEAD:src/calc.py").stdout,
            "U02：授权路径必须进入 HEAD")
    H.check(project2.git("cat-file", "-e", "HEAD:src/extra.py",
                         check_ok=False).returncode != 0,
            "U02：retain 路径不得被提交")
    H.check("# u02 retained extra" in open(project2.path("src", "extra.py"),
                                           encoding="utf-8").read(),
            "U02：retain 路径必须保留在工作树")
    H.expect_equal(project2.git("ls-files", "--stage", "--", "user-staged.txt").stdout,
                   staged_before, "U02：用户独立暂存不得被破坏")
    H.check(os.path.exists(project2.path("user-untracked.txt")),
            "U02：用户未跟踪文件不得被删除")
    record_rel = _archived_record_rel(project2, task2)
    archived = _read_json(project2, f"{record_rel}/task.json")
    H.check("src/extra.py" in ((archived.get("disposition") or {}).get("retained") or []),
            f"U02：保留记录必须如实写入：{archived.get('disposition')}")
    # 缺少覆盖：只给出部分去向 → 未覆盖路径拒绝，且零提交
    project3 = _bootstrap_ready_project(env, "u02-uncovered")
    task3 = _u_new_started(project3, "U02 未覆盖", ["src/calc.py", "src/extra.py"])
    with open(project3.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# u02 uncovered calc\n")
    with open(project3.path("src", "extra.py"), "w", encoding="utf-8") as handle:
        handle.write("# u02 uncovered extra\n")
    rel3, _d3, _e3, disp3 = _u_abandon_decision(project3, task3, ["src/calc.py"],
                                                 name="u3.json")
    # 只保留一条去向：故意漏掉 extra 的覆盖（未覆盖路径应被点名）
    disp3_data = _read_json(project3, disp3)
    disp3_data["changes"] = [item for item in disp3_data.get("changes") or []
                             if (item.get("object") or item.get("path")) == "src/calc.py"]
    _write_json(project3, disp3, disp3_data)
    before3 = _u_git_state(project3, ["src/calc.py", "src/extra.py"])
    uncovered = project3.wf("task-abandon", "--task", task3, "--decision", rel3,
                            "--disposition", disp3, expect="WF_WORKSPACE_UNRESOLVED")
    H.check("src/extra.py" in (uncovered.facts.get("uncovered") or []),
            f"U02：未覆盖路径必须点名：{uncovered.text()[:600]}")
    H.expect_equal(_u_git_state(project3, ["src/calc.py", "src/extra.py"]), before3,
                   "U02：覆盖不足拒绝不得改变 Git 状态")
    return "F02：冲突/重复/缺失/不同写法均拒绝且零副作用；部分 commit+retain 合法且保留用户现场"


def u03_abandon_authorization_preflight(env):
    """F03：两文件都去向 commit 但授权只覆盖一个 → 首次零提交，补授权后完整提交可克隆验证。"""
    project = _bootstrap_ready_project(env, "u03")
    block = H.plan_block(
        ["src/calc.py", "src/ops.py"],
        [{"id": "a1", "statement": "calc 引用 ops 且既有测试通过",
          "verification_ids": ["v1"]}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover",
                                  "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    created = project.wf("task-new", "--kind", "ordinary", "--title", "U03 跨文件拆分")
    task_id = created.fact("task_id")
    H.write_prd(project, created, H.prd(
        "U03 跨文件拆分", "拆分 calc 到 ops 并保持测试通过",
        "- `src/calc.py`\n- `src/ops.py`", "calc 从 ops 导入 add", "不改测试", block))
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "ops.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("from .ops import add\n")
    checked = project.wf("task-check", "--task", task_id, "--self-review",
                         "跨文件重构后测试全绿")
    H.expect_equal(checked.position.get("phase"), "finish", "U03：Check 应到 finish")
    rel, draft, entries, disp = _u_abandon_decision(project, task_id,
                                                    ["src/calc.py", "src/ops.py"],
                                                    name="missing-grant.json")
    # 故意漏掉 ops 的去向（保留预览对象本身）：ops 成为未覆盖路径 → 首个提交前拒绝
    partial = _read_json(project, disp)
    partial["changes"] = [item for item in partial.get("changes") or []
                          if (item.get("object") or item.get("path")) == "src/calc.py"]
    _write_json(project, disp, partial)
    before = _u_git_state(project, ["src/calc.py", "src/ops.py"])
    record_before = _u_record_bytes(project, task_id)
    first = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                       "--disposition", disp, expect="WF_WORKSPACE_UNRESOLVED")
    H.check("src/ops.py" in (first.facts.get("uncovered") or []),
            f"U03：必须点名未覆盖的路径：{first.text()[:600]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py", "src/ops.py"]), before,
                   "U03：覆盖缺口拒绝不得产生任何提交或工作树变化")
    H.expect_equal(_u_record_bytes(project, task_id), record_before,
                   "U03：覆盖缺口拒绝不得改写任务记录")
    H.check(project.git("cat-file", "-e", "HEAD:src/ops.py",
                        check_ok=False).returncode != 0,
            "U03：首次拒绝不得提交任何业务文件")
    # 重新预览（两个路径都进确认集合），用覆盖两者的新去向
    _rel2, _draft2, _entries2, disp2 = _u_abandon_decision(
        project, task_id, ["src/calc.py", "src/ops.py"], name="redraft-for-grant.json")
    done = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                      "--disposition", disp2)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "U03：补齐授权后完整放弃")
    committed = done.facts.get("commit") or {}
    H.check("src/calc.py" in (committed.get("committed_now") or [])
            and "src/ops.py" in (committed.get("committed_now") or []),
            f"U03：必须完整提交两个文件：{committed}")
    H.check("from .ops import add" in project.git("show", "HEAD:src/calc.py").stdout,
            "U03：HEAD 中 calc 已引用 ops")
    H.check("def add(a, b):" in project.git("show", "HEAD:src/ops.py").stdout,
            "U03：HEAD 中包含 ops")
    clone = _clean_clone(project, "u03-clone")
    tested = subprocess.run(["/usr/bin/python3", "-m", "unittest", "discover",
                             "-s", "tests", "-t", "."],
                            cwd=clone.root, capture_output=True, text=True)
    H.check(tested.returncode == 0,
            f"U03：干净克隆业务测试必须通过：{(tested.stdout + tested.stderr)[-500:]}")
    subjects = _git_lines(project, "log", "--format=%s")
    H.expect_equal(sum(1 for item in subjects if item.startswith("wf: abandon ")), 2,
                   "U03：整个任务只应有一次业务提交与一次记录提交（不含先前任务）")
    return "F03：授权缺口在首个提交前拒绝且零写入；补授权后一次完整提交并经干净克隆验证"


def u04_abandon_content_binding_consistency(env):
    """F04：直接 task-abandon 与实例 run terminate 都拒绝授权后变化的内容。"""
    # 1) 直接入口
    project = _bootstrap_ready_project(env, "u04-direct")
    task_id = _start_buggy_task(
        project, {"from": "project", "path": "tests/test_calc.py"}, "U04 直接内容绑定")
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U04 content A\n")
    rel, _draft, _entries, disp = _u_abandon_decision(project, task_id,
                                                      ["src/calc.py"],
                                                      name="u04-abandon.json")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n# U04 content B changed after A\n")
    before = _u_git_state(project, ["src/calc.py"])
    record_before = _u_record_bytes(project, task_id)
    direct = project.wf("task-abandon", "--task", task_id, "--decision", rel,
                        "--disposition", disp, expect="WF_PREVIEW_STALE")
    H.check("content" in json.dumps(direct.facts, ensure_ascii=False),
            f"U04 直接：必须报告内容身份不匹配：{direct.text()[:500]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                   "U04 直接：过期内容拒绝不得改变 Git 状态")
    H.expect_equal(_u_record_bytes(project, task_id), record_before,
                   "U04 直接：过期内容拒绝不得改写任务记录")
    H.check("content B" not in project.git("show", "HEAD:src/calc.py").stdout,
            "U04 直接：变化后的内容不得进入历史")

    # 2) 实例入口（等价计划，预览必须能取得合法内容确认材料）
    project2 = _bootstrap_ready_project(env, "u04-terminate")
    run_id = _create_instance(project2)
    task2, directory2 = _advance_to_task(project2, run_id)
    _step_prd(project2, directory2, "U04 终止内容绑定", "补注释并修改 calc",
              ["src/calc.py"], [{"from": "project", "path": "tests/test_calc.py"}])
    H.approve(project2, task2, draft_name="approve.json")
    project2.wf("task-start", "--task", task2)
    with open(project2.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U04 instance content A\n")
    preview = project2.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item for item in preview.fact("tasks") or []
              if isinstance(item, dict) and item.get("task_id") == task2]
    H.check(listed, f"U04 实例：预览必须列出子任务：{preview.facts}")
    H.check("src/calc.py" in (listed[0].get("commit_contents") or {}),
            f"U04 实例：预览必须提供 commit_contents：{listed[0]}")
    H.check(isinstance(listed[0].get("disposition_draft"), dict)
            and (listed[0]["disposition_draft"].get("contents")),
            f"U04 实例：预览必须提供带内容身份的去向骨架：{listed[0]}")
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-u04-plan.json"
    _write_json(project2, plan_rel, [{
        "object": task2,
        "decision_ref": [
            {"source": "human:tester", "at": "2026-12-21T00:00:00Z",
             "subject": f"放弃 {task2}", "task": task2, "object_digest": "", "choice": "放弃",
             "reason": "终止实例并放弃该任务"}],
        "disposition": _v_child_disposition(
            listed[0], {"src/calc.py": "commit"}),
        "reason": "终止实例并提交子任务改动",
    }])
    with open(project2.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n# U04 instance B after A\n")
    before2 = _u_git_state(project2, ["src/calc.py"])
    run_record_before = open(project2.path(".wf", "workflow-runs",
                                           f"{run_id}.json"), "rb").read()
    record_before2 = _u_record_bytes(project2, task2)
    stale = project2.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                        expect="WF_PREVIEW_STALE")
    H.check("content" in json.dumps(stale.facts, ensure_ascii=False),
            f"U04 实例：必须报告内容身份不匹配：{stale.text()[:500]}")
    H.expect_equal(_u_git_state(project2, ["src/calc.py"]), before2,
                   "U04 实例：过期内容拒绝不得改变 Git 状态")
    H.expect_equal(open(project2.path(".wf", "workflow-runs", f"{run_id}.json"),
                        "rb").read(), run_record_before,
                   "U04 实例：预检失败不得写 closing")
    H.expect_equal(_u_record_bytes(project2, task2), record_before2,
                   "U04 实例：预检失败不得改写子任务记录")
    H.check("instance B" not in project2.git("show", "HEAD:src/calc.py").stdout,
            "U04 实例：变化后的内容不得进入历史")
    paused = project2.wf("task-pause", "--task", task2, "--reason", "预检失败后未冻结")
    H.expect_equal(paused.code, "WF_OK", "U04 实例：预检失败不得冻结可推进的子任务")
    return "F04：直接与实例入口都按内容身份拒绝过期授权，预览提供合法提交材料且预检先于 closing"


def u05_inline_decision_contract(env):
    """F05：run terminate 内联决定与独立决定同一人签契约；不完整决定零写入。"""
    project = _bootstrap_ready_project(env, "u05")
    run_id = _create_instance(project)
    task_id, _directory = _advance_to_task(project, run_id)
    # 另一个已存在任务：`subject` 引用它是**正常人话**（对象只由结构化 `task` 判定）。
    other_task = _u_new_started(project, "U05 参考任务", ["src/calc.py"])
    run_rel = f".wf/workflow-runs/{run_id}.json"
    full = {"source": "human:tester", "at": "2026-12-21T00:00:00Z",
            "subject": f"放弃 {task_id}（参考 {other_task} 的结论）",
            "task": task_id, "object_digest": "", "choice": "放弃",
            "reason": "终止示例实例"}
    variants = {
        "choice_only": {"choice": "放弃"},
        "keep_choice_only": {"choice": "保留"},
        "missing_task": {key: value for key, value in full.items() if key != "task"},
        "missing_digest": {key: value for key, value in full.items()
                           if key != "object_digest"},
        "wrong_task": dict(full, task=other_task),
        "todo_reason": dict(full, reason="TODO（人填写）"),
    }
    for label, decision in variants.items():
        plan = f".wf/.runtime/drafts/run/{run_id}-u05-{label}.json"
        _write_json(project, plan, [{"object": task_id, "decision_ref": decision,
                                     "reason": "终止示例实例"}])
        before_run = open(project.path(run_rel), "rb").read()
        before_task = _u_record_bytes(project, task_id)
        before_git = _u_git_state(project, ["src/calc.py"])
        rejected = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                              expect="WF_RECORD_INVALID")
        H.check(rejected.facts.get("problems"),
                f"U05 {label}：必须按人签契约拒绝并给 problems：{rejected.text()[:500]}")
        H.expect_equal(open(project.path(run_rel), "rb").read(), before_run,
                       f"U05 {label}：拒绝不得写 closing/终态")
        H.expect_equal(_u_record_bytes(project, task_id), before_task,
                       f"U05 {label}：拒绝不得改写子任务记录")
        H.expect_equal(_u_git_state(project, ["src/calc.py"]), before_git,
                       f"U05 {label}：拒绝不得产生业务提交")
    # 完整内联决定可正常终止（同一实例在多次拒绝后仍可用）
    plan_ok = f".wf/.runtime/drafts/run/{run_id}-u05-valid.json"
    _write_json(project, plan_ok, [{"object": task_id, "decision_ref": full,
                                    "reason": "终止示例实例"}])
    commit_rel = _run_commit_decision(project, run_id, "终止记录组一并提交")
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan_ok,
                      "--decision", commit_rel)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "U05：完整决定可终止")
    view = project.wf("status", "--task", task_id)
    H.expect_equal((view.facts.get("task") or {}).get("terminal"), "abnormal",
                   "U05：完整决定后子任务终态")
    record = _read_json(project, f"{_archived_record_rel(project, task_id)}/task.json")
    H.expect_equal((record.get("disposition") or {}).get("decision"), full,
                   "U05：记录保留完整内联决定字段")
    return ("F05：不完整/缺结构化 task/指向别的任务/非人签/TODO 的内联决定全部拒绝且零写入；"
            "subject 引用别的任务不构成错对象，完整决定可正常终止")


def u06_old_decision_after_recheck(env):
    """F06：业务失败后输入变化重检，旧决定不得借失败历史完成归档；新决定可完成。"""
    project = _bootstrap_ready_project(env, "u06")
    task_id = _start_buggy_task(
        project, {"from": "project", "path": "tests/test_calc.py"}, "U06 旧决定失效")
    project.wf("task-check", "--task", task_id, "--self-review", "初检通过")
    rel_a = f".wf/.runtime/drafts/{task_id}/finishA.json"
    draft_a = project.wf("archive", "--task", task_id, "--draft", "--out", rel_a)
    dec_a = project.fill_draft(draft_a.fact("written") or rel_a, "确认收工")
    digest_a = _u_finish_digest(project, dec_a)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", dec_a,
                           "--quote", "确认收工", "--source", "human:tester",
                           expect="WF_PERSISTENCE_FAILED")
    finally:
        os.remove(hook)
    H.expect_equal(first.fact("stage"), "archive.business", "U06：首次失败在业务段")
    with open(project.path("tests", "test_calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U06 declared input change\n")
    project.git("add", "tests/test_calc.py")
    project.git("commit", "-qm", "U06 change declared input")
    project.wf("task-check", "--task", task_id, "--self-review", "输入变化后重检通过")
    rel_b = f".wf/.runtime/drafts/{task_id}/finishB.json"
    draft_b = project.wf("archive", "--task", task_id, "--draft", "--out", rel_b)
    dec_b = project.fill_draft(draft_b.fact("written") or rel_b, "确认收工")
    digest_b = _u_finish_digest(project, dec_b)
    H.check(digest_a != digest_b, "U06：输入变化后新旧 Check 确认摘要必须不同")
    head_before_old = project.git("rev-parse", "HEAD").stdout.strip()
    stale = project.wf("archive", "--task", task_id, "--from-draft", dec_a,
                       "--quote", "确认收工", "--source", "human:tester",
                       expect="WF_PREVIEW_STALE")
    H.check("Check" in json.dumps(stale.facts, ensure_ascii=False)
            or "content" in json.dumps(stale.facts, ensure_ascii=False),
            f"U06：旧决定必须按当前 Check/内容拒绝：{stale.text()[:500]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before_old,
                   "U06：旧决定拒绝不得产生业务/记录提交")
    done = project.wf("archive", "--task", task_id, "--from-draft", dec_b,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(done.facts.get("terminal"), "normal", "U06：新决定完成归档")
    record_rel = _archived_record_rel(project, task_id)
    record = _read_json(project, f"{record_rel}/task.json")
    H.expect_equal((record.get("finish_decision") or {}).get("object_digest"), digest_b,
                   "U06：持久化记录必须保存新决定的确认摘要")
    return "F06：失败后重检的新 Check 拒绝旧决定零提交，新决定完成并保存新摘要"


def u07_landed_business_record_recovery(env):
    """F07：业务已落地只剩记录时，next 可直接执行且不依赖丢失的临时草稿；未落地时说明材料。"""
    project = _bootstrap_ready_project(env, "u07-landed")
    task_id = _start_buggy_task(
        project, {"from": "project", "path": "tests/test_calc.py"}, "U07 已落地恢复")
    project.wf("task-check", "--task", task_id, "--self-review", "检查通过")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    dec = project.fill_draft(draft.fact("written") or rel, "确认收工")
    directory = (project.wf("status", "--task", task_id).facts.get("task") or {}).get("directory")
    prd_path = project.path(directory, "prd.md")
    original_prd = open(prd_path, "rb").read()
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q 'wf: complete'; then\n"
                     f"  printf '\\n<!-- U07 post-commit mutation -->\\n' >> '{prd_path}'\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    msg_hook = project.path(".git", "hooks", "commit-msg")
    with open(msg_hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if head -n 1 \"$1\" | grep -q '^wf: complete'; then\n"
                     "  { printf 'TICKET-1 '; cat \"$1\"; } > \"$1.tmp\"; mv \"$1.tmp\" \"$1\"\n"
                     "fi\n")
    os.chmod(msg_hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", dec,
                            "--quote", "确认收工", "--source", "human:tester",
                            expect="WF_RECORD_INVALID")
    finally:
        os.remove(hook)
        os.remove(msg_hook)
    H.expect_equal(failed.fact("stage"), "archive.record", "U07：失败必须停在记录段")
    with open(prd_path, "wb") as handle:
        handle.write(original_prd)
    os.remove(project.path(dec))
    head_business = project.git("rev-parse", "HEAD").stdout.strip()
    shorth = project.wf("status", "--task", task_id, "--short")
    full = project.wf("status", "--task", task_id)
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id)
    ready = project.wf("ready")
    expected_cmd = f"archive --task {task_id}"
    for label, result in (("status --short", shorth), ("status", full), ("gate", gate)):
        H.check(expected_cmd in (result.next or ""),
                f"U07 {label}：下一步必须给出可执行的 {expected_cmd}：{result.next!r}")
    H.check(f"status --task {task_id}" in (ready.next or "")
            or expected_cmd in (ready.next or ""),
            f"U07 ready：下一步必须可执行并指向该在途对象：{ready.next!r}")
    resumed = project.wf("archive", "--task", task_id)
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "U07：仅凭任务 id 重入必须完成记录组")
    H.check(project.git("rev-parse", "HEAD").stdout.strip() != head_business,
            "U07：记录组提交应产生新提交")
    subjects = _git_lines(project, "log", "--format=%s")
    H.expect_equal(sum(1 for item in subjects if f"wf: complete {task_id}" in item), 1,
                   "U07：业务提交不得重复")
    H.expect_equal(project.git("status", "--porcelain", "--", "src/calc.py").stdout.strip(),
                   "", "U07：业务内容保持已提交状态")

    # 业务未落地时 next 必须说明所需材料，且裸任务 id 不能恢复
    project2 = _bootstrap_ready_project(env, "u07-unlanded")
    task2 = _start_buggy_task(
        project2, {"from": "project", "path": "tests/test_calc.py"}, "U07 未落地需要材料")
    project2.wf("task-check", "--task", task2, "--self-review", "检查通过")
    rel2 = f".wf/.runtime/drafts/{task2}/finish.json"
    draft2 = project2.wf("archive", "--task", task2, "--draft", "--out", rel2)
    dec2 = project2.fill_draft(draft2.fact("written") or rel2, "确认收工")
    hook2 = project2.path(".git", "hooks", "pre-commit")
    with open(hook2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook2, 0o755)
    try:
        failed2 = project2.wf("archive", "--task", task2, "--from-draft", dec2,
                              "--quote", "确认收工", "--source", "human:tester",
                              expect="WF_PERSISTENCE_FAILED")
    finally:
        os.remove(hook2)
    H.expect_equal(failed2.fact("stage"), "archive.business", "U07 未落地：失败在业务段")
    short2 = project2.wf("status", "--task", task2, "--short")
    H.check(f"archive --task {task2}" in (short2.next or "")
            and ("--decision" in (short2.next or "") or "--from-draft" in (short2.next or "")),
            f"U07 未落地：next 必须说明所需决定/草稿材料：{short2.next!r}")
    head_unlanded = project2.git("rev-parse", "HEAD").stdout.strip()
    bare = project2.wf("archive", "--task", task2, expect="WF_USAGE_INVALID")
    H.check(bare.fact("required_materials"),
            f"U07 未落地：裸任务 id 恢复必须说明所需材料：{bare.text()[:600]}")
    H.expect_equal(project2.git("rev-parse", "HEAD").stdout.strip(), head_unlanded,
                   "U07 未落地：拒绝不得改动 HEAD")
    resumed2 = project2.wf("archive", "--task", task2, "--from-draft", dec2,
                           "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal((resumed2.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "U07 未落地：按 next 材料重入可完成")

    # task-abandon 改动段失败后同样能从持久化事实按 next 仅凭任务 id 续做
    project3 = _bootstrap_ready_project(env, "u07-abandon")
    task3 = _u_new_started(project3, "U07 放弃恢复", ["src/calc.py"])
    with open(project3.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U07 abandon recovery\n")
    rel3, _draft3, _entries3, disp3 = _u_abandon_decision(
        project3, task3, ["src/calc.py"], name="abandon.json")
    hook3 = project3.path(".git", "hooks", "pre-commit")
    with open(hook3, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nexit 1\n")
    os.chmod(hook3, 0o755)
    try:
        failed3 = project3.wf("task-abandon", "--task", task3, "--decision", rel3,
                              "--disposition", disp3,
                              expect="WF_PERSISTENCE_FAILED")
    finally:
        os.remove(hook3)
    H.expect_equal(failed3.fact("stage"), "abandon.changes",
                   "U07 放弃恢复：失败必须停在改动段")
    short3 = project3.wf("status", "--task", task3, "--short")
    H.check(f"task-abandon --task {task3}" in (short3.next or ""),
            f"U07 放弃恢复：next 必须给出可执行的续做入口：{short3.next!r}")
    done3 = project3.wf("task-abandon", "--task", task3)
    H.expect_equal(done3.facts.get("terminal"), "abnormal",
                   "U07 放弃恢复：仅凭任务 id 从持久化事实完成")
    H.check("# U07 abandon recovery" in project3.git("show", "HEAD:src/calc.py").stdout,
            "U07 放弃恢复：业务提交落地且内容正确")
    H.expect_equal(project3.git("status", "--porcelain", "--", "src/calc.py").stdout.strip(),
                   "", "U07 放弃恢复：工作树无残留差异")
    return "F07：已落地业务仅凭任务 id 可恢复且不重复提交；未落地明确所需材料并可执行"


def u08_check_log_ignore_recovery(env):
    """F08：B-log-1 起 check-logs 默认由托管忽略段排除；显式忽略环境行为一致，
    同内容重检可沿用原决定，不默默扩大固定集合。"""
    summaries = []
    for env_name, ignore_logs in (("default", False), ("ignored", True)):
        for variant in ("same", "changed"):
            project = _bootstrap_ready_project(env, f"u08-{env_name}-{variant}")
            if ignore_logs:
                with open(project.path(".git", "info", "exclude"), "a",
                          encoding="utf-8") as handle:
                    handle.write("/.wf/tasks/**/check-logs/\n")
            task_id = _start_buggy_task(
                project, {"from": "project", "path": "tests/test_calc.py"},
                f"U08 {env_name} {variant}")
            check1 = project.wf("task-check", "--task", task_id, "--self-review", "初检")
            log1 = (check1.fact("commands") or [{}])[0].get("evidence_ref")
            H.check(log1, "U08：初检必须产生日志引用")
            ignored = project.git("check-ignore", "-q", log1, check_ok=False).returncode == 0
            H.expect_equal(ignored, True,
                           f"U08 {env_name}：check-logs 必须默认被托管忽略段排除")
            rel_a = f".wf/.runtime/drafts/{task_id}/finishA.json"
            draft_a = project.wf("archive", "--task", task_id, "--draft", "--out", rel_a)
            dec_a = project.fill_draft(draft_a.fact("written") or rel_a, "确认收工")
            digest_a = _u_finish_digest(project, dec_a)
            hook = project.path(".git", "hooks", "pre-commit")
            with open(hook, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\nexit 1\n")
            os.chmod(hook, 0o755)
            try:
                first = project.wf("archive", "--task", task_id, "--from-draft", dec_a,
                                   "--quote", "确认收工", "--source", "human:tester",
                                   expect="WF_PERSISTENCE_FAILED")
            finally:
                os.remove(hook)
            H.expect_equal(first.fact("stage"), "archive.business",
                           f"U08 {env_name} {variant}：首次失败在业务段")
            first_record = _read_json(project, f"{_u_task_directory(project, task_id)}/task.json")
            old_fixed = dict((((first_record.get("pending_operation") or {}).get("plan") or {})
                              .get("segments") or {}).get("record", {}).get("files") or {})
            if variant == "changed":
                with open(project.path("tests", "test_calc.py"), "a",
                          encoding="utf-8") as handle:
                    handle.write("\n# U08 declared input changed\n")
                project.git("add", "tests/test_calc.py")
                project.git("commit", "-qm", "U08 change input")
            check2 = project.wf("task-check", "--task", task_id, "--self-review", "重检")
            log2 = (check2.fact("commands") or [{}])[0].get("evidence_ref")
            suffix1 = log1.split("/check-logs/", 1)[1]
            suffix2 = log2.split("/check-logs/", 1)[1]
            rel_b = f".wf/.runtime/drafts/{task_id}/finishB.json"
            draft_b = project.wf("archive", "--task", task_id, "--draft", "--out", rel_b)
            dec_b = project.fill_draft(draft_b.fact("written") or rel_b, "确认收工")
            digest_b = _u_finish_digest(project, dec_b)
            if variant == "same":
                H.expect_equal(digest_a, digest_b,
                               f"U08 {env_name} same：同内容重检确认摘要应相同")
            else:
                H.check(digest_a != digest_b,
                        f"U08 {env_name} changed：输入变化后确认摘要必须不同")
            head_before = project.git("rev-parse", "HEAD").stdout.strip()
            old = project.wf("archive", "--task", task_id, "--from-draft", dec_a,
                             "--quote", "确认收工", "--source", "human:tester",
                             expect=None)
            if variant == "changed":
                H.expect_equal(old.code, "WF_PREVIEW_STALE",
                               f"U08 {env_name} changed：旧决定必须过期")
                H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                               f"U08 {env_name} changed：旧决定拒绝不得提交")
                final = project.wf("archive", "--task", task_id, "--from-draft", dec_b,
                                   "--quote", "确认收工", "--source", "human:tester")
                result = final
            else:
                H.expect_equal(old.code, "WF_OK",
                               f"U08 {env_name} same：同内容重检可沿用原决定")
                result = old
            H.expect_equal((result.facts.get("archive_persisted") or {}).get("persisted"),
                           True, f"U08 {env_name} {variant}：恢复后必须持久化")
            record_rel = _archived_record_rel(project, task_id)
            record = _read_json(project, f"{record_rel}/task.json")
            fixed = record.get("archive_record_files") or {}
            head_paths = _git_lines(project, "ls-tree", "-r", "--name-only", "HEAD")
            H.check(not any("check-logs/" in key for key in old_fixed),
                    f"U08 {env_name} {variant}：旧计划固定集合不得包含忽略日志：{sorted(old_fixed)}")
            H.check(not any("check-logs/" in key for key in fixed),
                    f"U08 {env_name} {variant}：固定映射不得包含忽略日志：{fixed}")
            H.check(not any(f"{record_rel}/check-logs/" in path for path in head_paths),
                    f"U08 {env_name} {variant}：HEAD 不得包含忽略日志")
            summaries.append(f"{env_name}/{variant}/{result.code}")
    return "F08：" + "、".join(summaries)


def u09_help_and_docs_consistency(env):
    """F09：帮助/草稿/文档与真实入口一致；帮助示例可执行；摘要不被写成可省略。"""
    project = _bootstrap_ready_project(env, "u09")
    help_archive = project.wf("help", "archive")
    help_text = json.dumps(help_archive.facts, ensure_ascii=False)
    H.check("不被消费" not in help_text and "object_digest 可省略" not in help_text,
            f"U09：archive 帮助不得声称 object_digest 可省略/不消费：{help_text[:800]}")
    inputs_text = json.dumps(help_archive.fact("inputs") or {}, ensure_ascii=False)
    H.check("draft" in inputs_text or "预填" in inputs_text,
            f"U09：archive inputs 必须说明摘要来自草稿：{inputs_text}")
    example = help_archive.fact("example_file") or []
    finish_examples = [item for item in example if isinstance(item, dict)
                       and item.get("choice") == "finish"]
    H.check(finish_examples and finish_examples[0].get("object_digest"),
            f"U09：archive 帮助示例的 finish 摘要不得为空/缺省：{example}")
    H.check("draft" in str(finish_examples[0].get("object_digest")),
            f"U09：帮助示例应指向草稿预填摘要：{finish_examples[0]}")
    help_abandon = project.wf("help", "task-abandon")
    abandon_inputs = json.dumps(help_abandon.fact("inputs") or {}, ensure_ascii=False)
    H.check("必填" in abandon_inputs and "commit|reverse|transfer|retain" in abandon_inputs,
            f"U09：task-abandon 帮助必须说明 disposition 去向必填：{abandon_inputs[:500]}")
    help_run = project.wf("help", "run")
    run_text = json.dumps(help_run.facts, ensure_ascii=False)
    H.check("disposition_draft" in run_text and "source`/`quote` 可选" in run_text,
            f"U09：run 帮助必须说明内联决定契约与预览材料：{run_text[:800]}")

    # archive 帮助示例形状 → 真实入口可执行（替换真实对象与草稿摘要）
    task_id = _start_buggy_task(
        project, {"from": "project", "path": "tests/test_calc.py"}, "U09 帮助示例可执行")
    project.wf("task-check", "--task", task_id, "--self-review", "检查通过")
    draft_rel = f".wf/.runtime/drafts/{task_id}/u09-draft.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", draft_rel)
    draft_entries = _read_json(project, draft.fact("written") or draft_rel)
    draft_finish = next(entry for entry in draft_entries
                        if entry.get("choice") == "finish")
    finish_digest = draft_finish.get("object_digest")
    finish_contents = draft_finish.get("commit_contents")
    help_decision = []
    for item in example:
        if not isinstance(item, dict):
            continue
        entry = dict(item)
        if entry.get("choice") == "finish":
            # 帮助示例只给形状：对象 id、摘要与确认集合一律取入口草稿的预填值。
            entry["subject"] = f"finish {task_id} 已了解结果与未核实项"
            entry["task"] = task_id
            entry["object_digest"] = finish_digest
            entry["commit_contents"] = finish_contents
        help_decision.append(entry)
    help_rel = f".wf/.runtime/drafts/{task_id}/u09-help-archive.json"
    _write_json(project, help_rel, help_decision)
    archived = project.wf("archive", "--task", task_id, "--decision", help_rel)
    H.expect_equal(archived.facts.get("terminal"), "normal",
                   "U09：按帮助示例形状生成的决定必须能通过正式入口")

    # object_digest 省略/置空/保留三种形态的真实入口对照
    project2 = _bootstrap_ready_project(env, "u09-digest")
    task2 = _start_buggy_task(
        project2, {"from": "project", "path": "tests/test_calc.py"}, "U09 摘要形态")
    project2.wf("task-check", "--task", task2, "--self-review", "检查通过")
    rel2 = f".wf/.runtime/drafts/{task2}/finish.json"
    draft2 = project2.wf("archive", "--task", task2, "--draft", "--out", rel2)
    dec2 = project2.fill_draft(draft2.fact("written") or rel2, "确认收工")
    entries2 = _read_json(project2, dec2)
    finish2 = next(entry for entry in entries2 if entry.get("choice") == "finish")
    kept_digest = finish2.get("object_digest")
    finish2.pop("object_digest", None)
    _write_json(project2, dec2, entries2)
    omitted = project2.wf("archive", "--task", task2, "--decision", dec2,
                          expect="WF_RECORD_INVALID")
    H.check("object_digest" in (omitted.facts.get("missing") or []),
            f"U09：省略 finish.object_digest 必须按缺字段拒绝：{omitted.text()[:500]}")
    finish2["object_digest"] = ""
    _write_json(project2, dec2, entries2)
    empty = project2.wf("archive", "--task", task2, "--decision", dec2,
                        expect="WF_PREVIEW_STALE")
    H.check("Check" in json.dumps(empty.facts, ensure_ascii=False)
            or "content" in json.dumps(empty.facts, ensure_ascii=False),
            f"U09：空摘要必须按当前 Check/内容不符拒绝：{empty.text()[:500]}")
    finish2["object_digest"] = kept_digest
    _write_json(project2, dec2, entries2)
    kept = project2.wf("archive", "--task", task2, "--decision", dec2)
    H.expect_equal(kept.facts.get("terminal"), "normal", "U09：保留草稿摘要可正常归档")

    # stop 帮助示例形状 → 真实 stop 入口可执行
    project3 = _bootstrap_ready_project(env, "u09-stop")
    task3 = _u_new_started(project3, "U09 stop 示例",
                           ["src/calc.py", "tests/test_calc.py"])
    with open(project3.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U09 stop commit\n")
    with open(project3.path("tests", "test_calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# U09 stop keep\n")
    stop_draft = project3.wf("stop", "--task", task3, "--draft")
    calc_grant = _signed_delivery_entries(stop_draft, ["src/calc.py"])[0]
    help_stop = project3.wf("help", "stop")
    stop_example = help_stop.fact("example_file") or []
    stop_example[0]["subject"] = ["src/calc.py"]
    stop_example[0]["object_digest"] = calc_grant["object_digest"]
    stop_example[1]["subject"] = ["tests/test_calc.py"]
    stop_example[1]["object_digest"] = ""
    stop_rel = f".wf/.runtime/drafts/{task3}/u09-stop-help.json"
    _write_json(project3, stop_rel, stop_example)
    stopped = project3.wf("stop", "--task", task3, "--decision", stop_rel)
    H.check(stopped.fact("commit"), "U09：stop 帮助示例形状必须可执行提交")
    H.check("# U09 stop commit" in project3.git("show", "HEAD:src/calc.py").stdout,
            "U09：stop 帮助示例授权路径进入 HEAD")
    H.check("# U09 stop keep" in open(project3.path("tests", "test_calc.py"),
                                       encoding="utf-8").read(),
            "U09：keep 路径保留工作树")

    # 安装后的文档/skill 与实际执行一致（不含旧的省略/无消费表述）
    quick = open(project.path(".wf", "workflows", "quick-reference.md"),
                 encoding="utf-8").read()
    control = open(project.path(".wf", "workflows", "control-flow.md"),
                   encoding="utf-8").read()
    for name, text in (("quick-reference", quick), ("control-flow", control)):
        H.check("不被消费" not in text and "object_digest 可省略" not in text,
                f"U09：安装后的 {name} 仍保留摘要可省略/不消费表述")
    H.check("预填" in quick and "记录组" in control and "不重复业务提交" in control,
            "U09：安装后的流程文档必须说明摘要预填与记录组提交")
    skill_finish = open(project.path(".agents", "skills", "wf-finish", "SKILL.md"),
                        encoding="utf-8").read()
    skill_continue = open(project.path(".agents", "skills", "wf-continue", "SKILL.md"),
                          encoding="utf-8").read()
    H.check("不需要原临时草稿" in skill_finish,
            "U09：wf-finish 必须说明业务已落地时不依赖临时草稿")
    H.check("结构化 `task` 绑定对象" in skill_continue
            and "缺该字段即拒绝" in skill_continue,
            "U09：wf-continue 必须说明放弃决定以结构化 task 绑定对象（缺字段即拒绝）")
    return "F09：帮助/示例/流程文档/skill 与实际执行一致，示例可执行且摘要语义准确"



def _v_decision_file(project, rel, reason="接受该决定"):
    """填决定骨架里人该写的语义字段（TODO → 明确答复）；摘要/结构化对象保持入口预填。"""
    entries = _read_json(project, rel)
    for entry in entries:
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "human:tester" if key == "source" else reason
        entry.setdefault("source", "human:tester")
        entry.setdefault("reason", reason)
    _write_json(project, rel, entries)
    return entries


def _v_disposition(draft, actions=None):
    """以草稿回显的 disposition_draft 为底：只改 action/reason，保留预览内容身份。"""
    payload = draft.fact("disposition_draft")
    if not isinstance(payload, dict):
        H.fail(f"disposition_draft 必须是带预览身份的骨架：{payload!r}")
    payload = dict(payload)
    changes = []
    for item in payload.get("changes") or []:
        copy = dict(item)
        copy["action"] = (actions or {}).get(copy.get("object"), "commit")
        copy["reason"] = "提交已展示成果"
        changes.append(copy)
    payload["changes"] = changes
    return payload


def _v_child_disposition(listed, actions=None):
    """实例预览里某个子任务的去向骨架：只填 action/reason，保留预览内容身份。"""
    payload = (listed or {}).get("disposition_draft")
    if not isinstance(payload, dict):
        H.fail(f"子任务去向骨架必须是带预览身份的对象：{payload!r}")
    payload = dict(payload)
    changes = []
    for item in payload.get("changes") or []:
        copy = dict(item)
        copy["action"] = (actions or {}).get(copy.get("object"), "commit")
        copy["reason"] = "提交子任务改动"
        changes.append(copy)
    payload["changes"] = changes
    return payload


V_CALC_A = "def add(a, b):\n    return a + b\n# preview content A\n"
V_CALC_B = "def add(a, b):\n    return a + b\n# preview content B changed\n"


def w02_confirmed_commit_set_is_complete(env):
    """A02：确认集合 vs 当前可执行集合——消失/变化/新增都要有明确结论，不得静默缩小。"""
    # 1) 两个文件都在 disposition 里明确 commit；执行前移走未跟踪的新文件 → 拒绝，零提交。
    project = _bootstrap_ready_project(env, "v02-missing")
    task_id = _u_new_started(project, "V02 消失", ["src/calc.py", "src/ops.py"])
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write("from .ops import add\n")
    with open(project.path("src", "ops.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n")
    decision_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", decision_rel, "--force")
    _v_decision_file(project, decision_rel)
    disp_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disp_rel, _v_disposition(draft))
    os.remove(project.path("src", "ops.py"))
    before = _u_git_state(project, ["src/calc.py", "src/ops.py"])
    record_before = _u_record_bytes(project, task_id)
    rejected = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                          "--disposition", disp_rel, expect="WF_PREVIEW_STALE")
    facts = json.dumps(rejected.facts, ensure_ascii=False)
    H.check("src/ops.py" in facts, f"V02：消失的确认路径必须点名：{facts[:600]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py", "src/ops.py"]), before,
                   "V02：拒绝不得改变 Git 状态")
    H.expect_equal(_u_record_bytes(project, task_id), record_before,
                   "V02：拒绝不得改写任务记录")
    # 恢复缺失文件后用同一决定重入：确认集合完整可执行。
    with open(project.path("src", "ops.py"), "w", encoding="utf-8") as handle:
        handle.write("def add(a, b):\n    return a + b\n")
    done = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                      "--disposition", disp_rel)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "V02：确认集合完整时可执行")
    committed = _git_lines(project, "show", "--name-only", "--pretty=format:", "HEAD~1")
    H.check("src/calc.py" in committed and "src/ops.py" in committed,
            f"W02：两个确认路径都必须进入业务提交：{committed}")
    # 干净克隆跑真实业务测试：确认集合缩小会让新增模块缺失（A02 的实际业务后果）。
    clone = _clean_clone(project, "w02-clone")
    ran = clone.run_tool(["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."])
    H.check(ran.returncode == 0,
            f"W02：干净克隆必须能跑通已提交的确认集合：rc={ran.returncode} "
            f"{(ran.stdout or '')[-800:]}{(ran.stderr or '')[-800:]}")

    # 2) 已跟踪文件明确删除：预览身份为 null，执行后删除进历史。
    project = _bootstrap_ready_project(env, "v02-delete")
    with open(project.path("src", "legacy.py"), "w", encoding="utf-8") as handle:
        handle.write("LEGACY = 1\n")
    project.git("add", "src/legacy.py")
    project.git("commit", "-qm", "add legacy module")
    task_id = _u_new_started(project, "V02 删除", ["src/legacy.py"])
    project.git("rm", "-q", "src/legacy.py")
    decision_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", decision_rel, "--force")
    H.check("src/legacy.py" in (draft.fact("commit_contents") or {}),
            f"V02：删除路径必须出现在预览集合：{draft.facts.get('commit_contents')}")
    _v_decision_file(project, decision_rel)
    disp_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disp_rel, _v_disposition(draft))
    deleted = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                         "--disposition", disp_rel)
    H.expect_equal(deleted.facts.get("terminal"), "abnormal", "V02：确认删除可执行")
    H.check(project.git("cat-file", "-e", "HEAD:src/legacy.py",
                        check_ok=False).returncode != 0,
            "V02：确认的删除必须进入历史")

    # 3) 执行位变化：模式是内容身份的一部分。
    project = _bootstrap_ready_project(env, "v02-mode")
    task_id = _u_new_started(project, "V02 执行位", ["src/calc.py"])
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(V_CALC_A)
    decision_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", decision_rel, "--force")
    _v_decision_file(project, decision_rel)
    disp_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disp_rel, _v_disposition(draft))
    os.chmod(project.path("src", "calc.py"), 0o755)
    before = _u_git_state(project, ["src/calc.py"])
    mode = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                      "--disposition", disp_rel, expect="WF_PREVIEW_STALE")
    H.check("content" in json.dumps(mode.facts, ensure_ascii=False),
            f"V02：执行位变化必须按内容身份拒绝：{mode.text()[:500]}")
    H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                   "V02：执行位变化的拒绝不得改变 Git 状态")

    # 4) 确认的路径已被另一个合法操作提交：核实后不重复提交、不带走后来多出的改动。
    project = _bootstrap_ready_project(env, "v02-landed")
    task_id = _u_new_started(project, "V02 已落地", ["src/calc.py"])
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(V_CALC_A)
    decision_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", decision_rel, "--force")
    _v_decision_file(project, decision_rel)
    disp_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disp_rel, _v_disposition(draft))
    project.git("add", "src/calc.py")
    project.git("commit", "-qm", "external: land the previewed content")
    landed_head = project.git("rev-parse", "HEAD").stdout.strip()
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("# later unconfirmed edit\n")
    resumed = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                         "--disposition", disp_rel)
    H.expect_equal(resumed.facts.get("terminal"), "abnormal",
                   "V02：已落地的确认内容可核实后继续")
    history = project.git("show", "HEAD:src/calc.py").stdout
    H.check("later unconfirmed edit" not in history,
            "V02：已落地路径上后来多出的改动不得被旧决定带走")
    H.check(project.git("rev-parse", "HEAD").stdout.strip() != landed_head,
            "V02：记录组仍必须入库")
    H.check("later unconfirmed edit" in open(project.path("src", "calc.py"),
                                             encoding="utf-8").read(),
            "V02：未确认的新改动保留在工作树")

    # 5) 确认后新增面外文件：不进入提交、也不阻断；面内新增则要求重新确认。
    project = _bootstrap_ready_project(env, "v02-new")
    task_id = _u_new_started(project, "V02 新增", ["src/calc.py"])
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(V_CALC_A)
    decision_rel = f".wf/.runtime/drafts/{task_id}/abandon.json"
    draft = project.wf("task-abandon", "--task", task_id, "--draft",
                       "--out", decision_rel, "--force")
    _v_decision_file(project, decision_rel)
    disp_rel = f".wf/.runtime/drafts/{task_id}/disposition.json"
    _write_json(project, disp_rel, _v_disposition(draft))
    with open(project.path("notes.out.txt"), "w", encoding="utf-8") as handle:
        handle.write("out of scope new file\n")
    done = project.wf("task-abandon", "--task", task_id, "--decision", decision_rel,
                      "--disposition", disp_rel)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "V02：面外新增不阻断确认集合")
    H.check(project.git("cat-file", "-e", "HEAD:notes.out.txt",
                        check_ok=False).returncode != 0,
            "V02：面外新增不得被顺带提交")
    return ("A02：确认提交集合逐路径给出结论；消失/内容变化/执行位变化在首个副作用前拒绝，"
            "已由合法操作落地的内容核实后跳过且不带走新改动，面外新增不扩大提交")


def _v_fill_skeleton_disposition(decision, actions=None):
    """把决定骨架里的 disposition（对象或 changes 列表）填成明确去向。"""
    payload = (decision or {}).get("disposition")
    if isinstance(payload, dict):
        changes = payload.get("changes") or []
        for item in changes:
            item["action"] = (actions or {}).get(item.get("object"), "commit")
            item["reason"] = "提交已展示成果"
        payload["changes"] = changes
        decision["disposition"] = payload
    elif isinstance(payload, list):
        for item in payload:
            item["action"] = (actions or {}).get(item.get("object"), "commit")
            item["reason"] = "提交已展示成果"
    return decision


def w03_decision_object_is_structured(env):
    """A03：决定以结构化 `task` 绑定对象；subject 里的多个任务 id 不再作为唯一判据。"""
    project = _bootstrap_ready_project(env, "v03-abandon")
    a = _u_new_started(project, "V03 A", ["src/calc.py"])
    b = _u_new_started(project, "V03 B", ["src/calc.py"])
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# v03 wip\n")
    decision_rel = f".wf/.runtime/drafts/{a}/abandon.json"
    project.wf("task-abandon", "--task", a, "--draft", "--out", decision_rel, "--force")
    entries = _read_json(project, decision_rel)
    H.check(entries and entries[0].get("task") == a,
            f"V03：放弃草稿必须预填结构化 task：{entries}")
    for entry in entries:
        entry["source"] = "human:tester"
        entry["reason"] = "已有更合适的实现方案，改由 B 接手"
        entry["subject"] = f"放弃 {a}，改由 {b} 接手"
    _write_json(project, decision_rel, entries)
    disp_rel = f".wf/.runtime/drafts/{b}/disposition.json"
    _write_json(project, disp_rel, _disposition_from_draft(
        project.wf("task-abandon", "--task", b, "--draft"),
        {"src/calc.py": ("retain", "保留 B 现场")}))
    record_b_before = _u_record_bytes(project, b)
    before = _u_git_state(project, ["src/calc.py"])
    rejected = project.wf("task-abandon", "--task", b, "--decision", decision_rel,
                          "--disposition", disp_rel, expect="WF_RECORD_INVALID")
    facts = json.dumps(rejected.facts, ensure_ascii=False)
    H.check(a in facts,
            f"W03：拒绝必须点名当前任务：{facts[:600]}")
    H.check("task" in facts,
            f"W03：拒绝必须说明缺结构化 task：{facts[:600]}")
    H.expect_equal(_u_record_bytes(project, b), record_b_before,
                   "V03：错对象决定不得改写 B 的记录")
    H.expect_equal(_u_git_state(project, ["src/calc.py"]), before,
                   "V03：错对象决定不得产生业务提交")
    H.expect_equal((project.wf("status", "--task", b).facts.get("task") or {}).get("status"),
                   "in_progress", "V03：B 必须仍可继续")
    H.expect_equal((project.wf("status", "--task", a).facts.get("task") or {}).get("status"),
                   "in_progress", "V03：A 必须仍可继续")

    # 实例终止的内联决定：计划条目 object 是结构化对象，但 subject 点名多个任务时仍拒绝。
    project = _bootstrap_ready_project(env, "v03-inline")
    run_id = _create_instance(project)
    other_task = _u_new_started(project, "V03 另一个任务", ["src/calc.py"])
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "V03 内联", "补一行注释", ["src/calc.py"], [])
    H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# v03 inline wip\n")
    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item for item in preview.fact("tasks") or []
              if isinstance(item, dict) and item.get("task_id") == task_id]
    H.check(listed, f"V03：终止预览必须列出子任务：{preview.facts}")
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-v03-plan.json"
    _write_json(project, plan_rel, [{
        "object": task_id,
        "decision_ref": [{"source": "human:tester", "at": "2026-12-21T00:00:00Z",
                          "subject": f"放弃 {task_id}，改由 {other_task} 接手",
                          "object_digest": "", "choice": "放弃",
                          "reason": "终止并放弃"}],
        "disposition": _v_child_disposition(listed[0]),
        "reason": "终止实例"}])
    run_rel = f".wf/workflow-runs/{run_id}.json"
    run_before = open(project.path(run_rel), "rb").read()
    ambiguous = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                           expect="WF_RECORD_INVALID")
    H.check(ambiguous.facts.get("problems"),
            f"V03：多对象 subject 必须拒绝并给 problems：{ambiguous.text()[:600]}")
    H.expect_equal(open(project.path(run_rel), "rb").read(), run_before,
                   "V03：拒绝不得写 closing/终态")
    # 用预览给的结构化骨架可正常终止。
    ok_plan = f".wf/.runtime/drafts/run/{run_id}-v03-ok.json"
    skeleton = dict(listed[0].get("decision_draft") or {})
    H.check(skeleton.get("task") == task_id,
            f"V03：预览必须给结构化内联决定骨架：{list(listed[0])}")
    skeleton["source"] = "human:tester"
    skeleton["reason"] = "放弃这一步并终止实例"
    _write_json(project, ok_plan, [{"object": task_id, "decision_ref": [skeleton],
                                   "disposition": _v_child_disposition(listed[0]),
                                   "reason": "终止实例"}])
    done = project.wf("run", "terminate", "--run", run_id, "--plan", ok_plan)
    H.expect_equal(done.facts.get("terminal"), "abnormal", "V03：结构化决定可终止")
    return ("A03：结构化 task 是操作对象判据；多对象自然语言被拒且零写入，"
            "预览骨架可正常完成放弃/终止")


def w04_run_finish_decision_scope(env):
    """A04：run finish 只接受能对本次结案解释清楚的显式决定。"""
    def ready(name):
        project = _bootstrap_ready_project(env, name)
        run_id = _create_instance(project)
        task_id, directory = _advance_to_task(project, run_id)
        _step_prd(project, directory, f"{name} 步骤", "补一行注释", ["src/calc.py"], [])
        H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
        project.wf("task-start", "--task", task_id)
        with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
            handle.write(f"\n# {name} instance\n")
        project.wf("task-check", "--task", task_id, "--self-review", "自审通过")
        H.archive(project, task_id)
        project.wf("run", "advance", "--run", run_id)
        return project, run_id, task_id

    # 不给额外决定：合法简化路径。
    project, run_id, _task = ready("v04-none")
    plain = project.wf("run", "finish", "--run", run_id)
    H.expect_equal(plain.fact("persisted"), True, "V04：无额外决定也能完成持久化")

    # 显式 commit 记录组范围限制条目：合法（不再由 draft 预填）。
    project, run_id, _task = ready("v04-commit")
    records = list(project.wf("run", "finish", "--run", run_id, "--draft").fact("records"))
    entry = _run_finish_commit_decision(run_id, records)
    rel = f".wf/.runtime/drafts/run/{run_id}-commit.json"
    _write_json(project, rel, [entry])
    committed = project.wf("run", "finish", "--run", run_id, "--decision", rel)
    H.expect_equal(committed.fact("persisted"), True, "V04：合法记录组提交可完成")

    # 结案主决定：合法。
    project, run_id, _task = ready("v04-main")
    main = dict(project.wf("run", "finish", "--run", run_id, "--draft").fact("decision_draft"))
    main["source"] = "human:tester"
    main["reason"] = "结束本实例"
    rel = f".wf/.runtime/drafts/run/{run_id}-main.json"
    _write_json(project, rel, [main])
    ended = project.wf("run", "finish", "--run", run_id, "--decision", rel)
    H.expect_equal(ended.fact("persisted"), True, "V04：合法结案主决定可完成")

    # 错对象/错操作：另一个任务的放弃决定。
    project, run_id, task_id = ready("v04-wrong")
    other = _u_new_started(project, "V04 另一个任务", ["src/calc.py"])
    other_rel = f".wf/.runtime/drafts/{other}/abandon.json"
    other_draft = project.wf("task-abandon", "--task", other, "--draft",
                             "--out", other_rel, "--force")
    _v_decision_file(project, other_rel, "放弃另一个任务")
    _write_json(project, f".wf/.runtime/drafts/{other}/disp.json",
                _v_disposition(other_draft))
    rejections = [
        ("other-task-abandon", "other-abandon",
         _read_json(project, other_rel),
         ("WF_RECORD_INVALID",)),
    ]
    for label, name, payload, expected in rejections:
        rel = f".wf/.runtime/drafts/run/{run_id}-{name}.json"
        _write_json(project, rel, payload)
        run_before = open(project.path(".wf/workflow-runs", f"{run_id}.json"),
                          "rb").read()
        head_before = project.git("rev-parse", "HEAD").stdout.strip()
        rejected = project.wf("run", "finish", "--run", run_id, "--decision", rel,
                              expect=expected)
        H.check(rejected.facts.get("problems") or rejected.facts.get("reason"),
                f"V04 {label}：拒绝必须解释原因：{rejected.text()[:600]}")
        H.expect_equal(open(project.path(".wf/workflow-runs", f"{run_id}.json"),
                            "rb").read(), run_before,
                       f"V04 {label}：拒绝不得写终态/结案")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                       f"V04 {label}：拒绝不得产生提交")
        H.check(not (project.wf("status", "--run", run_id)
                     .facts.get("run") or {}).get("terminal"),
                f"V04 {label}：拒绝后实例不得结束")
    # 正确路径但摘要指向另一个实例。
    draft = project.wf("run", "finish", "--run", run_id, "--draft")
    records = list(draft.fact("records") or [])
    entry = _run_finish_commit_decision(run_id, records, reason="记录组",
                                        object_digest="run:not-this-run")
    rel = f".wf/.runtime/drafts/run/{run_id}-wrong-digest.json"
    _write_json(project, rel, [entry])
    wrong_digest = project.wf("run", "finish", "--run", run_id, "--decision", rel,
                              expect="WF_RECORD_INVALID")
    H.check("not-this-run" in json.dumps(wrong_digest.facts, ensure_ascii=False),
            f"V04：错误实例摘要必须点名：{wrong_digest.text()[:600]}")
    # 记录组之外的路径（任务业务文件）：不是父记录组授权面。
    entry = _run_finish_commit_decision(run_id, records, reason="业务文件",
                                        subject=["src/calc.py"], object_digest="")
    rel = f".wf/.runtime/drafts/run/{run_id}-outside.json"
    _write_json(project, rel, [entry])
    project.wf("run", "finish", "--run", run_id, "--decision", rel,
               expect="WF_RECORD_INVALID")
    # 带 task 字段：任务决定不是实例结案决定。
    entry = _run_finish_commit_decision(run_id, records, reason="错通道", task=task_id)
    rel = f".wf/.runtime/drafts/run/{run_id}-task.json"
    _write_json(project, rel, [entry])
    project.wf("run", "finish", "--run", run_id, "--decision", rel,
               expect="WF_RECORD_INVALID")
    # 合法决定仍可完成（拒绝不冻结对象）。
    good_rel = f".wf/.runtime/drafts/run/{run_id}-good.json"
    good = _run_finish_commit_decision(run_id, records, reason="记录组")
    _write_json(project, good_rel, [good])
    recovered = project.wf("run", "finish", "--run", run_id, "--decision", good_rel)
    H.expect_equal(recovered.fact("persisted"), True, "V04：拒绝后合法决定仍可完成")
    return ("A04：run finish 的显式决定逐项核操作/对象/路径/摘要；错对象、错实例摘要、"
            "记录组外路径与错通道都被拒且零写入，简化与完整合法路径都保持可用")


def w05_terminate_scope_split(env):
    """A05：父实例记录组与子任务业务文件的作用域分开；子任务确认不改变父完成条件。"""
    def in_flight(name):
        project = _bootstrap_ready_project(env, name)
        run_id = _create_instance(project)
        task_id, directory = _advance_to_task(project, run_id)
        _step_prd(project, directory, f"{name} 步骤", "补一行注释", ["src/calc.py"], [])
        H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
        project.wf("task-start", "--task", task_id)
        with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
            handle.write(f"\n# {name} wip\n")
        preview = project.wf("run", "terminate", "--run", run_id, "--preview")
        listed = [item for item in preview.fact("tasks") or []
                  if isinstance(item, dict) and item.get("task_id") == task_id]
        H.check(listed, f"V05 {name}：预览必须列出子任务：{preview.facts}")
        return project, run_id, task_id, listed[0]

    # 先验反例：最简输入（决定 + 逐路径去向，无额外授权条目）同样绑定预览内容。
    project, run_id, task_id, listed = in_flight("v05-stale")
    skeleton = dict(listed.get("decision_draft") or {})
    skeleton.update({"source": "human:tester", "reason": "终止并放弃这一步"})
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-v05-stale.json"
    _write_json(project, plan_rel, [{
        "object": task_id, "decision_ref": [skeleton],
        "disposition": _v_child_disposition(listed), "reason": "终止实例"}])
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# v05 changed after preview\n")
    run_rel = f".wf/workflow-runs/{run_id}.json"
    run_before = open(project.path(run_rel), "rb").read()
    task_before = _u_record_bytes(project, task_id)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    stale = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                       expect="WF_PREVIEW_STALE")
    H.check("content" in json.dumps(stale.facts, ensure_ascii=False),
            f"W05：预览后内容变化必须按内容身份拒绝：{stale.text()[:700]}")
    H.expect_equal(open(project.path(run_rel), "rb").read(), run_before,
                   "W05：内容变化拒绝不得写 closing/终态")
    H.expect_equal(_u_record_bytes(project, task_id), task_before,
                   "W05：内容变化拒绝不得改写子任务记录")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "W05：内容变化拒绝不得产生业务提交")
    # 重新预览后同一实例仍可终止（拒绝不冻结对象）。
    fresh = project.wf("run", "terminate", "--run", run_id, "--preview")
    fresh_listed = [item for item in fresh.fact("tasks") or []
                    if isinstance(item, dict) and item.get("task_id") == task_id]
    fresh_skeleton = dict(fresh_listed[0].get("decision_draft") or {})
    fresh_skeleton.update({"source": "human:tester", "reason": "重新预览后终止"})
    fresh_plan = f".wf/.runtime/drafts/run/{run_id}-v05-fresh.json"
    _write_json(project, fresh_plan, [{
        "object": task_id, "decision_ref": [fresh_skeleton],
        "disposition": _v_child_disposition(fresh_listed[0]), "reason": "终止实例"}])
    recovered = project.wf("run", "terminate", "--run", run_id, "--plan", fresh_plan)
    H.expect_equal(recovered.fact("terminal"), "abnormal", "W05：重新预览后可终止")
    H.expect_equal(recovered.fact("persisted"), True, "W05：重新预览后父记录组入库")

    # 单一输入形状：子任务业务文件的内容身份在去向骨架里（commit 授权条目已退役）。
    for label in ("single",):
        project, run_id, task_id, listed = in_flight(f"v05-{label}")
        skeleton = dict(listed.get("decision_draft") or {})
        skeleton.update({"source": "human:tester", "reason": "终止并放弃这一步"})
        decisions = [skeleton]
        plan_rel = f".wf/.runtime/drafts/run/{run_id}-v05.json"
        _write_json(project, plan_rel, [{
            "object": task_id, "decision_ref": decisions,
            "disposition": _v_child_disposition(listed),
            "reason": "终止实例并提交子任务改动"}])
        done = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel)
        H.check(done.fact("persisted") is True,
                f"V05 {label}：父实例记录组必须入库（persisted=true），实际 {done.text()[:800]}")
        record = _read_json(project, f".wf/workflow-runs/{run_id}.json")
        grants = (record.get("closing") or {}).get("commit_grants") or []
        H.check("src/calc.py" not in grants,
                f"V05 {label}：子任务业务文件不得进入父记录组授权：{grants}")
        H.check("src/calc.py wip" not in project.git("show", "HEAD:src/calc.py").stdout or
                f"{label} wip" in project.git("show", "HEAD:src/calc.py").stdout,
                f"V05 {label}：子任务提交按自身去向的内容身份落地")
    # 父通道给另一个实例的摘要：拒绝且零写入。
    project, run_id, task_id, listed = in_flight("v05-wrong-parent")
    run_rel = f".wf/workflow-runs/{run_id}.json"
    run_before = open(project.path(run_rel), "rb").read()
    decision_rel = f".wf/.runtime/drafts/run/{run_id}-parent.json"
    _write_json(project, decision_rel, [{
        "source": "human:tester", "at": "2026-12-21T00:00:00Z",
        "subject": [f".wf/workflow-runs/{run_id}.json"], "choice": "commit",
        "object_digest": "run:another-instance", "reason": "记录组"}])
    skeleton = dict(listed.get("decision_draft") or {})
    skeleton.update({"source": "human:tester", "reason": "终止"})
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-v05-plan.json"
    _write_json(project, plan_rel, [{
        "object": task_id, "decision_ref": [skeleton],
        "disposition": _v_child_disposition(listed), "reason": "终止实例"}])
    rejected = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                          "--decision", decision_rel, expect="WF_RECORD_INVALID")
    H.check("another-instance" in json.dumps(rejected.facts, ensure_ascii=False),
            f"V05：错误实例摘要必须点名：{rejected.text()[:700]}")
    H.expect_equal(open(project.path(run_rel), "rb").read(), run_before,
                   "V05：父通道错摘要不得写 closing/终态")
    return ("A05：子任务业务授权留在子任务作用域；父实例记录组随结案决定授权并正常入库，"
            "错实例摘要的父通道决定被拒且零写入")


def w06_archive_confirmed_set(env):
    """A06：archive 的 finish 决定能恢复人确认的完整提交集合（含 --include-preexisting）。"""
    def ready(name, preexisting=True):
        project = _bootstrap_ready_project(env, name)
        if preexisting:
            with open(project.path("src", "config.py"), "w", encoding="utf-8") as handle:
                handle.write("# user preexisting change\n")
        task_id = _u_new_started(project, name, ["src/calc.py", "src/config.py"])
        with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
            handle.write(f"\n# {name} task change\n")
        project.wf("task-check", "--task", task_id, "--self-review", "自审通过")
        return project, task_id

    def finish_only(project, task_id):
        rel = f".wf/.runtime/drafts/{task_id}/finish.json"
        draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel,
                           "--force", "--include-preexisting")
        entries = _read_json(project, rel)
        finish = [item for item in entries if item.get("choice") == "finish"]
        H.check(finish and isinstance(finish[0].get("commit_contents"), dict),
                f"V06：finish 决定必须带人确认的提交集合：{finish}")
        for item in finish:
            for key, value in list(item.items()):
                if isinstance(value, str) and value.startswith("TODO"):
                    item[key] = "human:tester" if key == "source" else "确认收工"
        rel_only = f".wf/.runtime/drafts/{task_id}/finish-only.json"
        _write_json(project, rel_only, finish)
        return rel_only, finish[0]

    # 1) 只给 finish 决定（省略兼容的 commit 条目）：完整集合仍可恢复。
    project, task_id = ready("v06-finish-only")
    rel_only, _finish = finish_only(project, task_id)
    done = project.wf("archive", "--task", task_id, "--from-draft", rel_only,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(done.facts.get("terminal"), "normal", "V06：finish-only 可正常归档")
    history = project.git("show", "--name-only", "--pretty=format:", "HEAD~1").stdout
    H.check("src/calc.py" in history and "src/config.py" in history,
            f"V06：人确认的两条路径都必须进入业务提交：{history}")

    # 1b) `commit` 条目不选路：把人以为"追加即纳入"的路径写进条目 → 必须明确拒绝，
    #     不能静默忽略（回显/摘要也不再按条目渲染提交集合）。
    project, task_id = ready("v06-extra-entry")
    rel = f".wf/.runtime/drafts/{task_id}/finish-default.json"
    project.wf("archive", "--task", task_id, "--draft", "--out", rel, "--force")
    entries = _read_json(project, rel)
    finish = [item for item in entries if item.get("choice") == "finish"]
    for item in finish:
        for key, value in list(item.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                item[key] = "human:tester" if key == "source" else "确认收工"
    finish.append({"source": "human:tester", "at": "2026-12-22T00:00:00Z",
                   "subject": ["src/config.py"], "object_digest": "", "choice": "commit",
                   "reason": "以为把开工前改动加入条目就会一起提交"})
    rel_extra = f".wf/.runtime/drafts/{task_id}/finish-extra.json"
    _write_json(project, rel_extra, finish)
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    rejected = project.wf("archive", "--task", task_id, "--from-draft", rel_extra,
                          "--quote", "确认收工", "--source", "human:tester",
                          expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.check("entry_paths" in rejected.facts and "confirmed_paths" in rejected.facts,
            f"W06：追加 commit 条目必须说明它不选路并给两个集合：{rejected.text()[:600]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "W06：条目不一致的拒绝不得产生提交")
    H.expect_equal((project.wf("status", "--task", task_id).facts.get("task") or {}).get("status"),
                   "in_progress", "W06：拒绝后任务仍可继续")
    # 正例：同一项目用草稿自身的确认集合（条目被移除）仍可完整归档——"删掉条目"不改变集合。
    project.wf("archive", "--task", task_id, "--draft", "--out", rel, "--force",
               "--include-preexisting")
    entries = _read_json(project, rel)
    only_finish = [item for item in entries if item.get("choice") == "finish"]
    for item in only_finish:
        for key, value in list(item.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                item[key] = "human:tester" if key == "source" else "确认收工"
    rel_ok = f".wf/.runtime/drafts/{task_id}/finish-ok.json"
    _write_json(project, rel_ok, only_finish)
    recovered = project.wf("archive", "--task", task_id, "--from-draft", rel_ok,
                           "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(recovered.facts.get("terminal"), "normal", "W06：移除条目不改变确认集合")

    # 2) 正式入口重复给 --include-preexisting：不改变确认集合。
    project, task_id = ready("v06-flag")
    rel_only, _finish = finish_only(project, task_id)
    flagged = project.wf("archive", "--task", task_id, "--from-draft", rel_only,
                         "--quote", "确认收工", "--source", "human:tester",
                         "--include-preexisting")
    H.expect_equal(flagged.facts.get("terminal"), "normal",
                   "V06：显式 --include-preexisting 不破坏已确认集合")

    # 3) 默认（不接手）：只提交本任务改动，开工前改动保持原样。
    project, task_id = ready("v06-default")
    rel = f".wf/.runtime/drafts/{task_id}/finish-default.json"
    project.wf("archive", "--task", task_id, "--draft", "--out", rel, "--force")
    decision = project.fill_draft(rel, "确认收工")
    default_done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                              "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(default_done.facts.get("terminal"), "normal", "V06：默认归档完成")
    default_history = project.git("show", "--name-only", "--pretty=format:", "HEAD~1").stdout
    H.check("src/config.py" not in default_history,
            "V06：默认不接手开工前已有改动")
    H.check("user preexisting change" in open(project.path("src", "config.py"),
                                              encoding="utf-8").read(),
            "V06：未接手的开工前改动保持原样")

    # 4) 预览后内容变化：拒绝且零提交。
    project, task_id = ready("v06-stale")
    rel_only, _finish = finish_only(project, task_id)
    with open(project.path("src", "config.py"), "a", encoding="utf-8") as handle:
        handle.write("# changed after preview\n")
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    stale = project.wf("archive", "--task", task_id, "--from-draft", rel_only,
                       "--quote", "确认收工", "--source", "human:tester",
                       expect="WF_PREVIEW_STALE")
    H.check("content" in json.dumps(stale.facts, ensure_ascii=False),
            f"V06：预览后内容变化必须按内容身份拒绝：{stale.text()[:600]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "V06：内容变化拒绝不得产生提交")
    H.expect_equal((project.wf("status", "--task", task_id).facts.get("task") or {}).get("status"),
                   "in_progress", "V06：拒绝后任务仍可继续")

    # 5) 预览后出现新的面内交付路径：需要重新确认，不能被静默排除。
    project, task_id = ready("v06-new")
    rel_only, _finish = finish_only(project, task_id)
    with open(project.path("src", "config.py"), "a", encoding="utf-8") as handle:
        handle.write("# in-scope new delivery change\n")
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    changed = project.wf("archive", "--task", task_id, "--from-draft", rel_only,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_PREVIEW_STALE")
    H.check("config.py" in json.dumps(changed.facts, ensure_ascii=False),
            f"V06：预览后变化的交付路径必须点名：{changed.text()[:600]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "V06：未确认变化不得产生提交")
    return ("A06：finish 决定携带人确认的完整提交集合；省略可选 commit 条目与显式 "
            "--include-preexisting 都能恢复该集合，默认不扩大，预览后变化/新增按要求重新确认")


def w11_terminate_rejects_extra_plan_entries(env):
    """终止计划只接受一条放弃/保留决定：多余 commit 条目在分流前统一拒绝（2026-12-22）。"""
    project = _bootstrap_ready_project(env, "w11")
    run_id = _create_instance(project)
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "W11 保留", "补一行注释", ["src/calc.py"], [])
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# w11 wip\n")
    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item for item in preview.fact("tasks") or []
              if isinstance(item, dict) and item.get("task_id") == task_id]
    H.check(listed, f"W11：预览必须列出子任务：{preview.facts}")
    keep = {"source": "human:tester", "at": "2026-12-22T00:00:00Z",
            "subject": f"保留 {task_id}", "task": task_id, "object_digest": "",
            "choice": "保留", "reason": "保留任务稍后继续"}
    # 保留任务不接受文件去向：明确拒绝并指出 stop/归档入口，不静默忽略
    bad_plan = f".wf/.runtime/drafts/run/{run_id}-w11-bad.json"
    _write_json(project, bad_plan, [{
        "object": task_id, "decision_ref": [keep],
        "disposition": _v_child_disposition(listed[0], {"src/calc.py": "commit"}),
        "reason": "保留并提交改动"}])
    run_rel = f".wf/workflow-runs/{run_id}.json"
    before_bad = open(project.path(run_rel), "rb").read()
    task_before_bad = _u_record_bytes(project, task_id)
    bad = project.wf("run", "terminate", "--run", run_id, "--plan", bad_plan,
                     expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.check("disposition" in json.dumps(bad.facts, ensure_ascii=False)
            and "stop" in json.dumps(bad.facts, ensure_ascii=False),
            f"W11：保留任务的 disposition 必须被拒绝并指出可用入口：{bad.text()[:600]}")
    H.expect_equal(open(project.path(run_rel), "rb").read(), before_bad,
                   "W11：保留 disposition 拒绝不得写 closing")
    H.expect_equal(_u_record_bytes(project, task_id), task_before_bad,
                   "W11：保留 disposition 拒绝不得改写任务")
    extra = {"source": "human:tester", "at": "2026-12-22T00:00:00Z",
             "subject": [f".wf/workflow-runs/{run_id}.json"], "choice": "commit",
             "object_digest": f"run:{run_id}", "reason": "旧的提交条目"}
    plan_rel = f".wf/.runtime/drafts/run/{run_id}-w11-plan.json"
    _write_json(project, plan_rel, [{"object": task_id,
                                     "decision_ref": [keep, extra],
                                     "reason": "终止实例"}])
    run_rel = f".wf/workflow-runs/{run_id}.json"
    before = open(project.path(run_rel), "rb").read()
    task_before = _u_record_bytes(project, task_id)
    rejected = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel,
                          expect="WF_RECORD_INVALID", allow=("WF_RECORD_INVALID",))
    H.check("commit" in json.dumps(rejected.facts, ensure_ascii=False),
            f"W11：多余 commit 条目必须明确拒绝：{rejected.text()[:600]}")
    H.expect_equal(open(project.path(run_rel), "rb").read(), before,
                   "W11：拒绝不得写 closing")
    H.expect_equal(_u_record_bytes(project, task_id), task_before,
                   "W11：拒绝不得改写任务")
    _write_json(project, plan_rel, [{"object": task_id,
                                     "decision_ref": [keep],
                                     "reason": "终止实例"}])
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel)
    H.expect_equal(done.fact("terminal"), "abnormal", "W11：去掉多余条目后保留计划可执行")
    closing = _read_json(project, run_rel).get("closing") or {}
    H.expect_equal((closing.get("task_dispositions") or {}).get(task_id), "keep",
                   "W11：保留决定必须按计划落地")
    return "W11：终止计划的保留/放弃分支都只接受一条决定，多余 commit 条目统一拒绝"


def w10_terminate_retry_keeps_parent_range(env):
    """run terminate 子任务提交失败后重试：已记录的父通道范围限制不得丢失（2026-12-22）。

    只授权父记录文件时，子任务提交失败后的重试仍只能提交该文件；定义快照必须继续报
    uncovered，直到显式追加授权。
    """
    project = _bootstrap_ready_project(env, "w10")
    run_id = _create_instance(project)
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "W10 终止重试", "修改 calc 并保持测试通过", ["src/calc.py"], [])
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# w10 wip\n")
    preview = project.wf("run", "terminate", "--run", run_id, "--preview")
    listed = [item for item in preview.fact("tasks") or []
              if isinstance(item, dict) and item.get("task_id") == task_id]
    H.check(listed, f"W10：预览必须列出子任务：{preview.facts}")
    os.makedirs(project.path("notes"), exist_ok=True)
    plan_rel = "notes/close plan.json"
    plan_abs = project.path(plan_rel)
    _write_json(project, plan_rel, [{
        "object": task_id,
        "decision_ref": [{"source": "human:tester", "at": "2026-12-22T00:00:00Z",
                          "subject": f"放弃 {task_id}", "task": task_id,
                          "object_digest": "", "choice": "放弃",
                          "reason": "终止并放弃该步骤"}],
        "disposition": _v_child_disposition(listed[0], {"src/calc.py": "commit"}),
        "reason": "终止实例"}])
    run_record = f".wf/workflow-runs/{run_id}.json"
    snapshot = f".wf/workflow-runs/{run_id}/definition.md"
    parent_rel = f".wf/.runtime/drafts/run/{run_id}-w10-parent.json"
    _write_json(project, parent_rel, [{
        "source": "human:tester", "at": "2026-12-22T00:00:00Z",
        "subject": [run_record], "choice": "commit", "object_digest": f"run:{run_id}",
        "reason": "只授权父记录文件"}])
    hook = _record_commit_hook(project)
    try:
        # 从子目录用带空格的相对路径发起终止（复现换目录续做）
        failed = project.wf("run", "terminate", "--run", run_id,
                            "--plan", "close plan.json",
                            "--decision", parent_rel,
                            expect="WF_PERSISTENCE_FAILED",
                            allow=("WF_PERSISTENCE_FAILED",),
                            cwd=project.path("notes"))
    finally:
        os.remove(hook)
    H.expect_equal(failed.code, "WF_PERSISTENCE_FAILED", "W10：子任务记录提交失败必须如实返回")
    run_doc = _read_json(project, run_record)
    H.check(not run_doc.get("terminal"), "W10：首次失败不得写终态")
    H.check((run_doc.get("closing") or {}).get("commit_grants") == [run_record],
            f"W10：首次结案必须记录父通道范围限制：{run_doc.get('closing')}")
    # 先按 next 续做子任务记录组（不带决定），再看父实例终态前的续做指引
    resumed = project.wf("task-abandon", "--task", task_id)
    H.check(resumed.code == "WF_OK",
            f"W10：子任务记录组续做必须成功：{resumed.text()[:500]}")
    view = project.wf("status", "--run", run_id)
    H.check("--plan" in (view.next or "") and shlex.quote(plan_abs) in (view.next or ""),
            f"W10：终态前的续做指引必须带原计划的绝对路径并正确引用：{view.next!r}")
    retry = project.wf("run", "terminate", "--run", run_id, "--plan", plan_abs,
                       expect=None)
    H.check(retry.code != "WF_OK" and retry.fact("persisted") is not True,
            f"W10：重试必须保留原范围，不得报完整持久化：{retry.text()[:800]}")
    H.check(snapshot in (retry.fact("uncovered") or []),
            f"W10：重试必须列出未授权的定义快照：{retry.text()[:800]}")
    H.check(_head_text(project, snapshot) is None,
            "W10：范围未覆盖时未授权的定义快照不得进 HEAD")
    parent_full = f".wf/.runtime/drafts/run/{run_id}-w10-parent-full.json"
    _write_json(project, parent_full, [{
        "source": "human:tester", "at": "2026-12-22T00:00:00Z",
        "subject": [run_record, snapshot], "choice": "commit",
        "object_digest": f"run:{run_id}", "reason": "追加授权定义快照"}])
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan_abs,
                      "--decision", parent_full)
    H.expect_equal(done.fact("persisted"), True, "W10：显式追加范围后必须完整持久化")
    H.check(_head_text(project, snapshot) is not None, "W10：追加授权后定义快照入库")
    return "W10：终止重试保留已记录的父通道范围限制；显式追加授权才扩大范围"


def w09_instance_task_generation_uses_creation_gate(env):
    """实例生成子任务复用 `task-new` 的自举前置（2026-12-22 复核）。

    草稿基线（无批准记录）时定义校验可继续，但 `run advance` 不得生成普通子任务；
    已有在途 bootstrap 时实例不得再生成第二个 bootstrap 子任务。
    """
    def task_dirs(project):
        base = project.path(".wf", "tasks")
        return sorted(os.listdir(base)) if os.path.isdir(base) else []

    draft = H.create_project(env.root, "w09-draft", files=_bootstrap_files(), deploy=env.deploy)
    _materialize_bootstrap(draft)
    os.makedirs(draft.path(".wf", "user-workflows"), exist_ok=True)
    with open(draft.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION)
    validated = draft.wf("definition", "validate", "--id", DEFINITION_ID)
    H.expect_equal(validated.code, "WF_OK", "W09：草稿基线下定义校验仍可继续")
    run_id = _create_instance_only(draft)
    before = task_dirs(draft)
    blocked = draft.wf("run", "advance", "--run", run_id,
                       expect="WF_CAPABILITY_UNAVAILABLE",
                       allow=("WF_CAPABILITY_UNAVAILABLE",))
    H.check("baseline" in json.dumps(blocked.facts, ensure_ascii=False),
            f"W09：必须说明基线尚未生效：{blocked.text()[:600]}")
    H.expect_equal(task_dirs(draft), before, "W09：前置不满足时不得生成子任务")

    project = _bootstrap_ready_project(env, "w09-inflight")
    created = project.wf("task-new", "--kind", "bootstrap", "--title", "接入中的自举任务")
    H.check(created.fact("task_id"), f"W09：首个在途自举任务应可创建：{created.text()[:400]}")
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION.replace('"task_kind": "ordinary"', '"task_kind": "bootstrap"'))
    run_id2 = _create_instance_only(project)
    blocked2 = project.wf("run", "advance", "--run", run_id2,
                          expect="WF_TARGET_COLLISION",
                          allow=("WF_TARGET_COLLISION",))
    H.check(blocked2.fact("tasks"),
            f"W09：必须指出在途自举任务：{blocked2.text()[:600]}")
    return "W09：实例生成子任务复用创建前置（草稿基线阻断、在途自举不并行）"



def w07_review_revision_history(env):
    """A07：同内容重复导入保留 revisions；判定前修订追加，判定后变化仍拒绝。"""
    project = _bootstrap_ready_project(env, "v07")
    task_id, _directory = _complex_task(project)
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = launch.fact("round")
    _, report = H.review_context(project, task_id, round_no=round_no)
    H.write_review_report(report, task_id, round_no)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))

    def revisions():
        status = project.wf("status", "--task", task_id)
        directory = (status.facts.get("task") or {}).get("directory")
        record = _read_json(project, f"{directory}/task.json")
        imported = (record.get("reviews") or {}).get("imported") or []
        entry = next(item for item in imported
                     if int(item.get("round") or 0) == int(round_no))
        return list(entry.get("revisions") or [])

    H.expect_equal(revisions(), [], "W07：首次导入没有修订历史")
    H.write_review_report(report, task_id, round_no,
                          axes={axis: {"conclusion": "pass", "basis": "判定前修订",
                                      "sources": ["materials"]}
                                for axis in ("range", "acceptance", "contract",
                                             "regression", "testability")})
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    first = revisions()
    H.expect_equal(len(first), 1, f"W07：判定前修订应追加一条历史：{first}")
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    H.expect_equal(revisions(), first, "W07：同内容重复导入必须保留已有 revisions")
    # 判定 pass（同一轮，不另开新轮）后再导入同内容：历史仍保留。
    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    data = _read_json(project, rel)
    data["adopt"] = "all"
    data["verdict"] = "pass"
    for key in list(data.get("axes") or {}):
        data["axes"][key] = {"conclusion": "pass", "basis": "主会话按材料复核",
                             "sources": ["main", "reviewer-a"]}
    _write_json(project, rel, data)
    decided = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                         "--main-review", rel)
    H.expect_equal(decided.fact("result")["verdict"], "pass", "W07：判定通过")
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    H.expect_equal(revisions(), first, "W07：判定后同内容重复导入保留 revisions")
    # 判定后改写内容仍拒绝（保持协议合法，只改内容）。
    H.write_review_report(report, task_id, round_no,
                          axes={axis: {"conclusion": "pass", "basis": "判定后改写",
                                      "sources": ["materials"]}
                                for axis in ("range", "acceptance", "contract",
                                             "regression", "testability")})
    rejected = project.wf("review-import", "--task", task_id, "--round", str(round_no),
                          expect="WF_REVIEW_INVALID")
    H.check(all(key in rejected.facts for key in ("recorded", "incoming")),
            f"W07：判定后变化必须按报告摘要拒绝：{rejected.text()[:600]}")
    return "A07：同内容重复导入保留 revisions；判定前修订追加历史，判定后变化仍被拒绝"



# --------------------------------------------------- 0.0.101 限定范围修复（提交违规事实）

README_TASK_BLOCK = H.plan_block(
    ["README.md"],
    [{"id": "a1", "statement": "README 说明已更新", "verification_ids": ["v1"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv", "argv": ["python3", "-c", "print('ok')"]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
)


def _readme_task(project, title):
    created = project.wf("task-new", "--kind", "ordinary", "--title", title)
    task_id = created.fact("task_id")
    H.check(task_id, f"README 任务创建失败：{created.text()[:600]}")
    prd = H.prd(title, "更新 README 说明", "- `README.md`", "追加一行说明",
                "不改业务代码", README_TASK_BLOCK)
    H.write_prd(project, created, prd)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    return task_id


def _git_add_u_hook(project, path_filter=None):
    hook = project.path(".git", "hooks", "pre-commit")
    guard = ""
    if path_filter:
        guard = (f"if ! git diff --cached --name-only | grep -q '{path_filter}';"
                 " then exit 0; fi\n")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n" + guard + "git add -u\nexit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _remove_hook(project, path=None):
    target = path or project.path(".git", "hooks", "pre-commit")
    if os.path.exists(target):
        os.remove(target)


def _head_paths(project, sha="HEAD"):
    return _git_lines(project, "show", "--name-only", "--format=", sha)


def _commits_with_subject(project, base, prefix):
    found = []
    for sha in _git_lines(project, "rev-list", "--reverse", f"{base}..HEAD"):
        subject = project.git("show", "-s", "--format=%s", sha).stdout.strip()
        if subject.startswith(prefix):
            found.append(sha)
    return found


def _assert_violation_status(project, label, task_id=None, run_id=None):
    if run_id:
        view = project.wf("status", "--run", run_id)
        run_facts = view.facts.get("run") or {}
        evidence = run_facts.get("record_scope_evidence") or {}
        H.check(evidence.get("state") == "violation" or run_facts.get("violations"),
                f"{label}：实例状态必须保留违规事实：{view.text()[:1200]}")
        H.check(any(token in (view.next or "")
                    for token in ("越权", "改写", "不合规", "处置", "inspect")),
                f"{label}：实例 next 必须给可执行处置出口：{view.next!r}")
        return view
    view = project.wf("status", "--task", task_id)
    task_facts = view.facts.get("task") or {}
    H.check(task_facts.get("commit_violation"),
            f"{label}：任务状态必须保留违规事实：{view.text()[:1200]}")
    H.check(any(token in (view.next or "")
                for token in ("越权", "改写", "不合规", "处置", "inspect")),
            f"{label}：任务 next 必须给可执行处置出口：{view.next!r}")
    return view


def _assert_reentry_refused(result, label):
    facts = result.facts or {}
    nested_persisted = (facts.get("archive_persisted") or {}).get("persisted")
    H.check(result.code != "WF_OK"
            and facts.get("persisted") is not True
            and nested_persisted is not True,
            f"{label}：重入不得报告正常完成：{result.text()[:800]}")


def _assert_clone_archive_refused(project, name, task_id, label):
    clone = _clean_clone(project, name)
    H._deploy(clone)
    view = clone.wf("status", "--task", task_id)
    task_facts = view.facts.get("task") or {}
    H.check(task_facts.get("commit_violation"),
            f"{label}：干净克隆必须保留违规事实：{view.text()[:1200]}")
    H.check(any(token in (view.next or "")
                for token in ("越权", "改写", "不合规", "处置", "inspect")),
            f"{label}：干净克隆 next 必须给处置出口：{view.next!r}")
    reentry = clone.wf("archive", "--task", task_id, expect=None)
    _assert_reentry_refused(reentry, f"{label}：干净克隆")
    return clone


def _assert_clone_run_refused(project, name, run_id, label):
    clone = _clean_clone(project, name)
    H._deploy(clone)
    view = clone.wf("status", "--run", run_id)
    run_facts = view.facts.get("run") or {}
    evidence = run_facts.get("record_scope_evidence") or {}
    H.check(evidence.get("state") == "violation" or run_facts.get("violations"),
            f"{label}：干净克隆必须保留实例违规事实：{view.text()[:1200]}")
    H.check(any(token in (view.next or "")
                for token in ("越权", "改写", "不合规", "处置", "inspect")),
            f"{label}：干净克隆实例 next 必须给处置出口：{view.next!r}")
    reentry = clone.wf("run", "finish", "--run", run_id, expect=None)
    _assert_reentry_refused(reentry, f"{label}：干净克隆 run finish")
    return clone



def n03_stop_and_abandon_commit_scope(env):
    """N03：stop 与 task-abandon 的业务提交夹带未授权路径时在候选树核验被拒（HEAD 不前移）；
    恢复原字节后同一决定可完成，带夹带型 pre-commit 的仓库不得产生坏提交。"""
    summaries = []
    # stop：业务提交夹带 README
    project = _bootstrap_ready_project(env, "n03-stop")
    task_id, _prd, _decision = _n03_task(project, "N03 stop", "n03-stop")
    _readme_task(project, "N03 stop B")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nN03 stop README\n")
    rel = _r01_stop_decision(project, task_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project)
    try:
        failed = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
        # 同一个带夹带型 hook 的仓库里再次尝试：仍然不得产生坏提交
        again = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    finally:
        _remove_hook(project, hook)
    for label, result in (("首次", failed), ("重试", again)):
        H.check(result.code in ("WF_COMMIT_NOT_AUTHORIZED", "WF_PERSISTENCE_FAILED"),
                f"N03 stop {label}：必须报告越权：{result.text()[:800]}")
        H.check("README.md" in (result.fact("extra") or []),
                f"N03 stop {label}：必须点名 README.md：{result.fact('extra')}")
        H.check(result.fact("rolled_back") is False and result.fact("head_untouched") is True,
                f"N03 stop {label}：不得自动回滚且真实 HEAD 未前移：{result.facts}")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                       f"N03 stop {label}：候选被拒时真实 HEAD 不得前移")
    H.check("README.md" not in _head_paths(project),
            f"N03 stop：未授权的 README 不得进入 HEAD：{_head_paths(project)}")
    H.check("M README.md" in project.git("status", "--porcelain", "--", "README.md").stdout,
            "N03 stop：工作树必须保留 hook 的改写")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("stop", "--task", task_id, "--decision", rel, expect=None)
    H.expect_equal(done.code, "WF_OK", f"N03 stop：恢复原字节后同一决定应可完成：{done.text()[:800]}")
    H.expect_equal(_head_paths(project), ["src/calc.py"], "N03 stop：最终业务提交只含授权路径")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: wip {task_id}")), 1,
                   "N03 stop：恢复后恰好一次业务提交")
    summaries.append("stop")

    # task-abandon：改动提交夹带 README
    project2 = _bootstrap_ready_project(env, "n03-abandon")
    task_id2, _prd2, _decision2 = _n03_task(project2, "N03 abandon", "n03-abandon")
    _readme_task(project2, "N03 abandon B")
    with open(project2.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nN03 abandon README\n")
    dec_rel, disp_rel = _r01_abandon_files(project2, task_id2)
    base2 = project2.git("rev-parse", "HEAD").stdout.strip()
    readme_head2 = project2.git("show", "HEAD:README.md").stdout
    hook2 = _git_add_u_hook(project2)
    try:
        failed2 = project2.wf("task-abandon", "--task", task_id2, "--decision", dec_rel,
                              "--disposition", disp_rel, expect=None)
    finally:
        _remove_hook(project2, hook2)
    H.check(failed2.code in ("WF_COMMIT_NOT_AUTHORIZED", "WF_PERSISTENCE_FAILED"),
            f"N03 abandon：必须报告越权：{failed2.text()[:800]}")
    H.check("README.md" in (failed2.fact("extra") or []),
            f"N03 abandon：必须点名 README.md：{failed2.fact('extra')}")
    H.expect_equal(project2.git("rev-parse", "HEAD").stdout.strip(), base2,
                   "N03 abandon：候选被拒时真实 HEAD 不得前移")
    H.check("README.md" not in _head_paths(project2),
            "N03 abandon：未授权的 README 不得进入 HEAD")
    with open(project2.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head2)
    done2 = project2.wf("task-abandon", "--task", task_id2, "--decision", dec_rel,
                        "--disposition", disp_rel, expect=None)
    H.expect_equal(done2.code, "WF_OK", f"N03 abandon：恢复原字节后应可完成：{done2.text()[:800]}")
    H.check("README.md" not in _head_paths(project2),
            "N03 abandon：最终记录提交不得包含未授权 README.md")
    H.expect_equal(len(_commits_with_subject(project2, base2, f"wf: abandon {task_id2}")), 2,
                   "N03 abandon：恢复后应恰好改动段与记录段各一次提交")
    summaries.append("abandon")
    return "N03：" + "、".join(summaries) + " 的越权候选被拒且真实 HEAD 不前移，恢复原字节后同一决定完成"



def n04_run_finish_commit_scope(env):
    """N04：run finish 结案提交夹带未授权路径时在候选树核验被拒（HEAD 不前移）；
    恢复原字节后同一决定可完成，结案提交只含授权记录组。"""
    project = _bootstrap_ready_project(env, "n04")
    run_id = _create_instance(project)
    task_id, decision, _records = _complete_single_step_run(project, run_id)
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nN04 run finish README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/workflow-runs/")
    try:
        failed = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                            expect=None)
        again = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                           expect=None)
    finally:
        _remove_hook(project, hook)
    for label, result in (("首次", failed), ("重试", again)):
        H.check(result.code in ("WF_COMMIT_NOT_AUTHORIZED", "WF_PERSISTENCE_FAILED"),
                f"N04 {label}：必须报告越权：{result.text()[:1000]}")
        failure = result.fact("commit_failure") or {}
        H.check(failure.get("head_untouched") is True and failure.get("head_moved") is False,
                f"N04 {label}：核验失败时真实 HEAD 不得前移：{failure}")
        H.check("README.md" in (failure.get("extra") or []),
                f"N04 {label}：必须点名 README.md：{failure}")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                       f"N04 {label}：候选被拒时不得产生新提交")
    H.check("README.md" not in _head_paths(project),
            "N04：未授权的 README 不得进入 HEAD")
    H.check("M README.md" in project.git("status", "--porcelain", "--", "README.md").stdout,
            "N04：工作树必须保留 hook 的改写")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    H.expect_equal(done.code, "WF_OK", f"N04：恢复原字节后应可完成：{done.text()[:800]}")
    H.expect_equal(done.fact("persisted"), True, "N04：恢复后必须完整持久化")
    H.check("README.md" not in _head_paths(project),
            "N04：最终结案提交不得包含未授权 README.md")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: run finish {run_id}")), 1,
                   "N04：恢复后不得重复结案提交")
    return "N04：run finish 越权候选被拒且 HEAD 不前移，恢复原字节后同一决定完成且不重复提交"


def r01_archive_changed_content_accept_or_restore(env):
    """R01：候选提交树与授权/预检不一致时真实 HEAD 不前移；接受改写需重检，恢复原字节后同一决定可完成。"""
    summaries = []
    # 接受改写内容：新 Check + 新草稿绑定当前内容，不重复业务提交
    project = _bootstrap_ready_project(env, "r01-accept")
    task_id, _prd, decision = _l01_task(project, "R01 accept changed",
                                        CALC_OK + "\n# r01-accept\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    head_before_blob = project.git("show", "HEAD:src/calc.py").stdout
    index_before = _git_lines(project, "ls-files", "-s", "--", "src/calc.py")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '# formatted\\n' >> src/calc.py\n"
                     "git add -- src/calc.py\nexit 0\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_PERSISTENCE_FAILED",
            f"R01：改写内容必须报告持久化失败：{failed.text()[:800]}")
    H.check("src/calc.py" in (failed.fact("changed") or []),
            f"R01：必须点名被改写的 src/calc.py：{failed.fact('changed')}")
    H.check(failed.fact("head_untouched") is True and failed.fact("head_moved") is False
            and failed.fact("rolled_back") is False,
            f"R01：核验失败时真实 HEAD 不得前移：{failed.facts}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "R01：真实 HEAD 必须仍停在候选提交的父提交")
    H.expect_equal(project.git("show", "HEAD:src/calc.py").stdout, head_before_blob,
                   "R01：人未确认的 hook 改写不得进入 HEAD")
    H.check("# formatted" in open(project.path("src", "calc.py"), encoding="utf-8").read(),
            "R01：工作树必须保留 hook 的改写")
    H.expect_equal(_git_lines(project, "ls-files", "-s", "--", "src/calc.py"), index_before,
                   "R01：用户索引不得被改写")
    view = project.wf("status", "--task", task_id)
    H.check("task-check" in (view.next or ""),
            f"R01：内容变化使旧 Check 失效，next 应指向重检：{view.next!r}")
    reentry = project.wf("archive", "--task", task_id, expect=None)
    _assert_reentry_refused(reentry, "R01")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "接受格式化内容")
    H.expect_equal(checked.position.get("phase"), "finish", "R01：重检后进入 finish")
    draft_rel = f".wf/.runtime/drafts/{task_id}/r01-finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", draft_rel)
    decision2 = project.fill_draft(draft.fact("written") or draft_rel, "确认新内容")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision2,
                      "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done.code, "WF_OK", f"R01：接受新内容后应可完成：{done.text()[:800]}")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R01：接受新内容后必须持久化")
    H.check("# formatted" in project.git("show", "HEAD:src/calc.py").stdout,
            "R01：最终 HEAD 必须是被接受的新内容")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: complete {task_id}")), 1,
                   "R01：接受改写内容不得重复业务提交")
    summaries.append("accept-changed")

    # 恢复原字节：HEAD 未前移，没有坏提交要回退；同一决定直接可完成
    project2 = _bootstrap_ready_project(env, "r01-restore")
    task_id2, _prd2, decision2 = _l01_task(project2, "R01 restore changed",
                                           CALC_OK + "\n# r01-restore\n")
    original = open(project2.path("src", "calc.py"), "rb").read()
    hook2 = project2.path(".git", "hooks", "pre-commit")
    with open(hook2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '# formatted\\n' >> src/calc.py\n"
                     "git add -- src/calc.py\nexit 0\n")
    os.chmod(hook2, 0o755)
    try:
        failed2 = project2.wf("archive", "--task", task_id2, "--from-draft", decision2,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project2, hook2)
    H.check(failed2.code == "WF_PERSISTENCE_FAILED", "R01 restore：首次必须拒绝改写内容")
    H.check(failed2.fact("head_untouched") is True,
            f"R01 restore：真实 HEAD 必须未前移：{failed2.facts}")
    with open(project2.path("src", "calc.py"), "wb") as handle:
        handle.write(original)
    done2 = project2.wf("archive", "--task", task_id2, "--from-draft", decision2,
                        "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done2.code, "WF_OK", f"R01 restore：恢复原字节后应可完成：{done2.text()[:800]}")
    H.expect_equal(project2.git("show", "HEAD:src/calc.py").stdout,
                   original.decode("utf-8"), "R01 restore：最终提交必须是原授权内容")
    summaries.append("restore")

    # extra 被拒后恢复原字节即可完成；后续独立修改同路径不使旧违规复活
    project3 = _bootstrap_ready_project(env, "r01-extra-recover")
    task_id3, _prd3, decision3 = _l01_task(project3, "R01 extra recover",
                                           CALC_OK + "\n# r01-extra-recover\n")
    _readme_task(project3, "R01 extra B")
    with open(project3.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nR01 extra README\n")
    head3 = project3.git("rev-parse", "HEAD").stdout.strip()
    hook3 = _git_add_u_hook(project3)
    try:
        failed3 = project3.wf("archive", "--task", task_id3, "--from-draft", decision3,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project3, hook3)
    H.check(failed3.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"R01 extra recover：首次必须报越权：{failed3.text()[:800]}")
    H.check("README.md" in (failed3.fact("extra") or []),
            f"R01 extra recover：必须点名夹带的 README.md：{failed3.fact('extra')}")
    H.expect_equal(project3.git("rev-parse", "HEAD").stdout.strip(), head3,
                   "R01 extra recover：核验失败时真实 HEAD 不得前移")
    with open(project3.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(project3.git("show", "HEAD:README.md").stdout)
    done3 = project3.wf("archive", "--task", task_id3, "--from-draft", decision3,
                        "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done3.code, "WF_OK", f"R01 extra recover：恢复后归档应完成：{done3.text()[:800]}")
    with open(project3.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nR01 later independent README\n")
    project3.git("add", "--", "README.md")
    project3.git("commit", "-qm", "independent README edit after archive")
    view3 = project3.wf("status", "--task", task_id3)
    task_facts3 = view3.facts.get("task") or {}
    H.check(not (isinstance(task_facts3, dict) and task_facts3.get("commit_violation")),
            f"R01 extra recover：后续独立修改不得复活已处置违规：{view3.text()[:800]}")
    again3 = project3.wf("archive", "--task", task_id3, expect=None)
    H.expect_equal(again3.code, "WF_OK", f"R01 extra recover：完成重入仍应幂等：{again3.text()[:800]}")
    summaries.append("extra-restore-no-resurrect")
    return "R01：" + "、".join(summaries) + " 均不重复业务提交"



def r02_archive_extra_accept_by_human_attribution(env):
    """R02：归档夹带未授权路径时在候选树核验被拒（HEAD 不前移、无坏提交可归属）；
    恢复原字节后同一决定可完成，动作身份/索引/幂等一致。"""
    project = _bootstrap_ready_project(env, "r02-extra")
    task_id, _prd, decision = _l01_task(project, "R02 archive extra",
                                        CALC_OK + "\n# r02-extra\n")
    _readme_task(project, "R02 archive extra B")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nR02 README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    index_before = _git_lines(project, "ls-files", "-s", "--", "README.md")
    hook = _git_add_u_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
        still = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"R02：首次必须报告越权：{failed.text()[:800]}")
    H.check("README.md" in (failed.fact("extra") or []),
            f"R02：必须点名 README.md：{failed.fact('extra')}")
    H.check(failed.fact("head_untouched") is True and failed.fact("head_moved") is False,
            f"R02：核验失败时真实 HEAD 不得前移：{failed.facts}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "R02：候选被拒时真实 HEAD 不得前移")
    H.check("README.md" not in _head_paths(project),
            "R02：未授权路径不得进入 HEAD（没有坏提交可归属）")
    H.check("M README.md" in project.git("status", "--porcelain", "--", "README.md").stdout,
            "R02：工作树必须保留 hook 的改写")
    H.expect_equal(_git_lines(project, "ls-files", "-s", "--", "README.md"), index_before,
                   "R02：用户索引不得被改写")
    # 同一个带夹带型 hook 的仓库再试一次：仍不得产生坏提交
    H.check(still.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"R02：带 hook 重试必须仍按越权拒绝：{still.text()[:800]}")
    H.check(still.fact("head_untouched") is True,
            f"R02：重试被拒时真实 HEAD 不得前移：{still.facts}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "R02：重试被拒时真实 HEAD 不得前移")
    # 干净克隆：候选与记录都未入库，克隆里没有该任务记录，不得声称完成
    clone = _clean_clone(project, "r02-extra-clone")
    H._deploy(clone)
    clone_status = clone.wf("status", "--task", task_id, expect=None)
    H.check(clone_status.code != "WF_OK",
            f"R02：克隆不得声称该任务可完成：{clone_status.text()[:800]}")
    # 恢复 README 原字节 + 同一决定 → 完成且不重复业务提交
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done.code, "WF_OK", f"R02：恢复原字节后应可完成：{done.text()[:800]}")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R02：恢复后必须持久化")
    record_rel = _archived_record_rel(project, task_id)
    saved = _read_json(project, f"{record_rel}/task.json")
    H.expect_equal((saved.get("action") or {}).get("kind"), "task.archive",
                   "R02：最终 action.kind 必须是外层 task.archive")
    H.expect_equal((saved.get("action") or {}).get("state"), "done",
                   "R02：最终 action.state 必须 done")
    H.check("R02 README" not in project.git("show", "HEAD:README.md").stdout,
            "R02：未被授权的额外路径内容不得进入历史")
    H.expect_equal(project.git("diff", "--", "README.md").stdout, "",
                   "R02：完成后 README 索引与工作树应与 HEAD 一致")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: complete {task_id}")), 1,
                   "R02：恢复后不得重复业务提交")
    again = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(again.code, "WF_OK", f"R02：完成后重入应幂等：{again.text()[:800]}")
    H.expect_equal((again.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R02：完成后重入必须 persisted=true")
    done_clone = _clean_clone(project, "r02-done-clone")
    H._deploy(done_clone)
    done_clone_again = done_clone.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done_clone_again.code, "WF_OK",
                   f"R02：完成后的干净克隆重入应幂等：{done_clone_again.text()[:800]}")
    H.expect_equal((done_clone_again.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "R02：完成后的干净克隆重入 persisted=true")
    return "R02：越权候选被拒且没有坏提交可归属，恢复原字节后同一决定完成，动作身份/索引/幂等一致"



def l01_archive_record_commit_scope(env):
    """L01：归档记录段提交夹带额外路径/改写固定内容时在候选树核验被拒（HEAD 不前移）；
    恢复固定记录内容后同一入口续做记录组，不重复业务提交。"""
    summaries = []
    # 记录段夹带 README
    project = _bootstrap_ready_project(env, "l01-extra")
    task_id, _prd, decision = _l01_task(project, "L01 record extra",
                                        CALC_OK + "\n# l01-extra\n")
    _readme_task(project, "L01 record extra B")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nL01 record README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"L01 extra：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("stage") == "archive.record",
            f"L01 extra：故障必须在记录段：{failed.fact('stage')}")
    H.check("README.md" in (failed.fact("extra") or []),
            f"L01 extra：必须点名 README.md：{failed.fact('extra')}")
    H.check(failed.fact("head_untouched") is True,
            f"L01 extra：核验失败时真实 HEAD 不得前移：{failed.facts}")
    record_rel = _archived_record_rel(project, task_id)
    H.check(f"{record_rel}/task.json" not in _head_paths(project),
            "L01 extra：被拒的记录组不得进入 HEAD")
    H.check("README.md" not in _head_paths(project),
            "L01 extra：未授权 README 不得进入 HEAD")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"L01 extra：恢复后应可完成：{done.text()[:800]}")
    H.check("README.md" not in _head_paths(project),
            "L01 extra：最终记录提交不得包含未授权 README.md")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: complete {task_id}")), 1,
                   "L01 extra：恢复后不得重复业务提交")
    summaries.append("extra")

    # 记录段改写固定 prd.md
    project2 = _bootstrap_ready_project(env, "l01-changed")
    task_id2, _prd2, decision2 = _l01_task(project2, "L01 record changed",
                                           CALC_OK + "\n# l01-changed\n")
    active_rel2 = (project2.wf("status", "--task", task_id2).facts.get("task") or {}).get("directory")
    original_prd = open(project2.path(active_rel2, "prd.md"), "rb").read()
    base2 = project2.git("rev-parse", "HEAD").stdout.strip()
    hook2 = project2.path(".git", "hooks", "pre-commit")
    with open(hook2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if ! git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then exit 0; fi\n"
                     "dir=$(ls -d .wf/tasks/archive/*/*" + task_id2 + "* | head -1)\n"
                     "printf '\\n<!-- hook rewrite -->\\n' >> \"$dir/prd.md\"\n"
                     "git add -A -- \"$dir\"\nexit 0\n")
    os.chmod(hook2, 0o755)
    try:
        failed2 = project2.wf("archive", "--task", task_id2, "--from-draft", decision2,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project2, hook2)
    H.check(failed2.code == "WF_PERSISTENCE_FAILED",
            f"L01 changed：首次必须报告改写：{failed2.text()[:800]}")
    H.check(failed2.fact("stage") == "archive.record",
            f"L01 changed：故障必须在记录段：{failed2.fact('stage')}")
    H.check(any(str(item).endswith("/prd.md") for item in failed2.fact("changed") or []),
            f"L01 changed：必须点名 prd.md：{failed2.fact('changed')}")
    H.check(failed2.fact("head_untouched") is True,
            f"L01 changed：核验失败时真实 HEAD 不得前移：{failed2.facts}")
    record_rel2 = _archived_record_rel(project2, task_id2)
    H.check(f"{record_rel2}/prd.md" not in _head_paths(project2),
            "L01 changed：被改写的记录组不得进入 HEAD")
    # 改写后的工作树不能被重新绑定成新身份：重入按固定内容摘要拒绝
    blocked = project2.wf("archive", "--task", task_id2, expect=None)
    H.check(blocked.code == "WF_RECORD_INVALID",
            f"L01 changed：不得用改写后的工作树内容重新绑定：{blocked.text()[:800]}")
    with open(project2.path(record_rel2, "prd.md"), "wb") as handle:
        handle.write(original_prd)
    done2 = project2.wf("archive", "--task", task_id2, expect=None)
    H.expect_equal(done2.code, "WF_OK", f"L01 changed：恢复原字节后应可完成：{done2.text()[:800]}")
    H.expect_equal(project2.git("show", f"HEAD:{record_rel2}/prd.md").stdout,
                   original_prd.decode("utf-8"), "L01 changed：最终记录必须是固定原字节")
    H.expect_equal(len(_commits_with_subject(project2, base2, f"wf: complete {task_id2}")), 1,
                   "L01 changed：恢复后不得重复业务提交")
    summaries.append("changed")
    return "L01：" + "、".join(summaries) + " 的记录段候选被拒且 HEAD 不前移，恢复固定内容后续做收口"



def x01_run_terminate_commit_scope(env):
    """X01：run terminate 结案提交夹带未授权路径时在候选树核验被拒（HEAD 不前移）；
    恢复原字节后同一计划可完成且不重复结案提交。"""
    project = _bootstrap_ready_project(env, "x01")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_prd(project, task_id, "X01 step", "补注释")
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    plan = _terminate_plan(project, run_id, [task_id])
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nX01 terminate README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/workflow-runs/")
    try:
        failed = project.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code in ("WF_COMMIT_NOT_AUTHORIZED", "WF_PERSISTENCE_FAILED"),
            f"X01：首次必须报告越权：{failed.text()[:1000]}")
    failure = failed.fact("commit_failure") or {}
    H.check("README.md" in (failure.get("extra") or []),
            f"X01：必须点名 README.md：{failure}")
    H.check(failure.get("head_untouched") is True and failure.get("head_moved") is False,
            f"X01：核验失败时真实 HEAD 不得前移：{failure}")
    H.expect_equal(_commits_with_subject(project, base, f"wf: run terminate {run_id}"), [],
                   "X01：候选被拒时不得产生结案提交")
    H.check("README.md" not in _head_paths(project),
            "X01：未授权 README 不得进入 HEAD")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
    H.expect_equal(done.code, "WF_OK", f"X01：恢复后应可完成：{done.text()[:800]}")
    H.expect_equal(done.fact("persisted"), True, "X01：恢复后必须完整持久化")
    H.check("README.md" not in _head_paths(project),
            "X01：最终结案提交不得包含未授权 README.md")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: run terminate {run_id}")), 1,
                   "X01：恢复后不得重复结案提交")
    return "X01：run terminate 越权候选被拒且 HEAD 不前移，恢复原字节后同一计划完成"



def x02_abandon_record_commit_scope(env):
    """X02：task-abandon 记录段提交夹带未授权路径时在候选树核验被拒（HEAD 不前移）；
    恢复原字节后同一决定可完成，改动段与记录段各一次提交。"""
    project = _bootstrap_ready_project(env, "x02")
    task_id, _prd, _decision = _n03_task(project, "X02 abandon record", "x02")
    _readme_task(project, "X02 abandon record B")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nX02 abandon README\n")
    dec_rel, disp_rel = _r01_abandon_files(project, task_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("task-abandon", "--task", task_id, "--decision", dec_rel,
                            "--disposition", disp_rel, expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"X02：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("stage") == "abandon.record",
            f"X02：故障必须在记录段：{failed.fact('stage')}")
    H.check("README.md" in (failed.fact("extra") or []),
            f"X02：必须点名 README.md：{failed.fact('extra')}")
    H.check(failed.fact("head_untouched") is True,
            f"X02：核验失败时真实 HEAD 不得前移：{failed.facts}")
    H.check("README.md" not in _head_paths(project),
            "X02：未授权 README 不得进入 HEAD")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("task-abandon", "--task", task_id, "--decision", dec_rel,
                      "--disposition", disp_rel, expect=None)
    H.expect_equal(done.code, "WF_OK", f"X02：恢复后应可完成：{done.text()[:800]}")
    H.check("README.md" not in _head_paths(project),
            "X02：最终记录提交不得包含未授权 README.md")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: abandon {task_id}")), 2,
                   "X02：恢复后应恰好改动段与记录段各一次提交")
    H.expect_equal(project.wf("status", "--task", task_id).fact("task").get("terminal"),
                   "abnormal", "X02：终态必须保持异常归档")
    return "X02：task-abandon 记录段越权候选被拒且 HEAD 不前移，恢复原字节后完成"


def _archive_record_rewrite_hook(project):
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "f=$(git diff --cached --name-only | grep '^\\.wf/tasks/archive/.*/task.json$' | head -1)\n"
                     "[ -n \"$f\" ] || exit 0\n"
                     "printf '\\n' >> \"$f\"\n"
                     "git add -- \"$f\"\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook



def x03_task_record_identity_and_message(env):
    """X03：记录段 task.json 被改写/夹带路径时在候选树核验被拒（HEAD 不前移）；
    格式层换行可规范重写，语义改写按固定摘要拒绝，恢复原字节后可收口；提交标题被加工不改变内容身份。"""
    summaries = []
    # 1) archive / task-abandon 的 task.json 被 pre-commit 追加换行（JSON 仍可解析）
    for kind in ("archive", "abandon"):
        project = _bootstrap_ready_project(env, f"x03-{kind}")
        task_id, _prd, decision = _l01_task(project, f"X03 {kind} task.json",
                                            CALC_OK + f"\n# {kind}-json\n")
        if kind == "abandon":
            dec_rel, disp_rel = _r01_abandon_files(project, task_id)
            args = ("task-abandon", "--task", task_id, "--decision", dec_rel,
                    "--disposition", disp_rel)
            resume_args = args
        else:
            args = ("archive", "--task", task_id, "--from-draft", decision,
                    "--quote", "确认收工", "--source", "human:tester")
            resume_args = ("archive", "--task", task_id)
        base = project.git("rev-parse", "HEAD").stdout.strip()
        hook = _archive_record_rewrite_hook(project)
        try:
            failed = project.wf(*args, expect=None)
        finally:
            _remove_hook(project, hook)
        H.check(failed.code == "WF_PERSISTENCE_FAILED",
                f"X03 {kind}：task.json 改写首次必须失败：{failed.text()[:800]}")
        H.check(any(str(item).endswith("/task.json") for item in failed.fact("changed") or []),
                f"X03 {kind}：首次必须点名 task.json：{failed.fact('changed')}")
        H.check(failed.fact("head_untouched") is True,
                f"X03 {kind}：候选被拒时真实 HEAD 不得前移：{failed.facts}")
        record_rel = _archived_record_rel(project, task_id)
        H.check(f"{record_rel}/task.json" not in _head_paths(project),
                f"X03 {kind}：被改写的记录不得进入 HEAD")
        # 格式层尾部换行由入口规范重写：去掉 hook 后同一入口可续做
        done = project.wf(*resume_args, expect=None)
        H.expect_equal(done.code, "WF_OK", f"X03 {kind}：去 hook 后应可完成：{done.text()[:800]}")
        after = project.wf("status", "--task", task_id)
        H.check(not ((after.facts.get("task") or {}).get("commit_violation")),
                f"X03 {kind}：完成后不得残留违规：{after.text()[:800]}")
        summaries.append(kind)

    # 2) 记录段 task.json 被语义改写：按固定摘要拒绝，恢复原字节后才可收口
    project2 = _bootstrap_ready_project(env, "x03-semantic")
    task_id2, _prd2, decision2 = _l01_task(project2, "X03 semantic rewrite",
                                           CALC_OK + "\n# x03-semantic\n")
    base2 = project2.git("rev-parse", "HEAD").stdout.strip()
    hook2 = _archive_semantic_rewrite_hook(project2)
    try:
        failed2 = project2.wf("archive", "--task", task_id2, "--from-draft", decision2,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project2, hook2)
    H.check(failed2.code == "WF_PERSISTENCE_FAILED",
            f"X03 semantic：首次必须报告改写：{failed2.text()[:800]}")
    H.check(failed2.fact("head_untouched") is True,
            f"X03 semantic：候选被拒时真实 HEAD 不得前移：{failed2.facts}")
    record_rel2 = _archived_record_rel(project2, task_id2)
    H.check(f"{record_rel2}/task.json" not in _head_paths(project2),
            "X03 semantic：被改写的记录不得进入 HEAD")
    blocked = project2.wf("archive", "--task", task_id2, expect=None)
    H.check(blocked.code == "WF_RECORD_INVALID",
            f"X03 semantic：不得用改写后的工作树内容重新绑定：{blocked.text()[:800]}")
    # 恢复被 hook 改写的字段（check.result）后，固定内容摘要重新成立
    record_path2 = project2.path(record_rel2, "task.json")
    with open(record_path2, encoding="utf-8") as handle:
        data2 = json.load(handle)
    H.check((data2.get("check") or {}).get("result") != "pass",
            "X03 semantic：夹具必须让 hook 真的改写了记录内容")
    data2["check"]["result"] = "pass"
    with open(record_path2, "w", encoding="utf-8") as handle:
        json.dump(data2, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    done2 = project2.wf("archive", "--task", task_id2, expect=None)
    H.expect_equal(done2.code, "WF_OK", f"X03 semantic：恢复原字节后应可完成：{done2.text()[:800]}")
    final2 = _read_json(project2, f"{record_rel2}/task.json")
    H.expect_equal((final2.get("check") or {}).get("result"), "pass",
                   "X03 semantic：最终记录必须是被批准的原内容")
    summaries.append("semantic")

    # 3) 提交标题被 commit-msg 加前缀不改变内容身份；夹带路径仍被拒
    project3 = _bootstrap_ready_project(env, "x03-msg")
    task_id3, _prd3, decision3 = _l01_task(project3, "X03 task msg",
                                           CALC_OK + "\n# x03-msg\n")
    _readme_task(project3, "X03 msg B")
    with open(project3.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nX03 msg README\n")
    readme_head = project3.git("show", "HEAD:README.md").stdout
    pre = project3.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then git add -u; fi\nexit 0\n")
    os.chmod(pre, 0o755)
    msg_hook = project3.path(".git", "hooks", "commit-msg")
    with open(msg_hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nsed -i '1s/^/[ticket] /' \"$1\"\nexit 0\n")
    os.chmod(msg_hook, 0o755)
    try:
        failed3 = project3.wf("archive", "--task", task_id3, "--from-draft", decision3,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project3, pre)
    H.check(failed3.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"X03 msg：夹带路径仍必须报越权：{failed3.text()[:800]}")
    H.check(failed3.fact("head_untouched") is True,
            f"X03 msg：候选被拒时真实 HEAD 不得前移：{failed3.facts}")
    with open(project3.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done3 = project3.wf("archive", "--task", task_id3, expect=None)
    H.expect_equal(done3.code, "WF_OK", f"X03 msg：恢复后应可完成：{done3.text()[:800]}")
    subject = project3.git("log", "-1", "--format=%s").stdout.strip()
    H.check(subject.startswith("[ticket] "),
            f"X03 msg：commit-msg 前缀加工必须照常生效：{subject!r}")
    summaries.append("msg-prefix")
    return "X03：" + "、".join(summaries) + " 的记录段候选被拒且 HEAD 不前移，恢复后收口"


def _archive_semantic_rewrite_hook(project):
    script = project.path(".git", "rewrite_task.py")
    with open(script, "w", encoding="utf-8") as handle:
        handle.write("import json,sys\n"
                     "p=sys.argv[1]\n"
                     "d=json.load(open(p))\n"
                     "d['check']['result']='HOOK_CHANGED_RESULT'\n"
                     "open(p,'w').write(json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\\n')\n")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "f=$(git diff --cached --name-only | grep '^\\.wf/tasks/archive/.*/task.json$' | head -1)\n"
                     "[ -n \"$f\" ] || exit 0\n"
                     "/usr/bin/python3 .git/rewrite_task.py \"$f\"\n"
                     "git add -- \"$f\"\nexit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _run_json_token_hook(project, run_id):
    script = project.path(".git", "rewrite_run.py")
    with open(script, "w", encoding="utf-8") as handle:
        handle.write("import json,sys\n"
                     "p=sys.argv[1]\n"
                     "d=json.load(open(p))\n"
                     "d.get('closing',{}).pop('close_token',None)\n"
                     "open(p,'w').write(json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\\n')\n")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "f=$(git diff --cached --name-only | grep '^\\.wf/workflow-runs/' | head -1)\n"
                     "[ -n \"$f\" ] || exit 0\n"
                     "/usr/bin/python3 .git/rewrite_run.py \"$f\"\n"
                     "git add -- \"$f\"\nexit 0\n")
    os.chmod(hook, 0o755)
    return hook


def _run_json_rewrite_hook(project, run_id):
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if ! git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/';"
                     " then exit 0; fi\n"
                     f"printf '\\n' >> .wf/workflow-runs/{run_id}.json\n"
                     f"git add -- .wf/workflow-runs/{run_id}.json\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    return hook



def x04_run_record_identity_and_message(env):
    """X04：实例记录被改写/close-token 消息行被删/夹带路径时在候选树核验被拒（HEAD 不前移）；
    恢复后可完成且不重复结案提交。"""
    summaries = []
    # 1) run finish 主记录被追加换行
    project = _bootstrap_ready_project(env, "x04-run-json")
    run_id = _create_instance(project)
    _task_id, decision, _records = _complete_single_step_run(project, run_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    hook = _run_json_rewrite_hook(project, run_id)
    try:
        failed = project.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_PERSISTENCE_FAILED",
            f"X04 run-json：首次必须失败：{failed.text()[:800]}")
    failure = failed.fact("commit_failure") or {}
    H.check(failure.get("head_untouched") is True,
            f"X04 run-json：候选被拒时真实 HEAD 不得前移：{failure}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                   "X04 run-json：被改写的实例记录不得进入 HEAD")
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    H.expect_equal(done.code, "WF_OK", f"X04 run-json：去 hook 后应可完成：{done.text()[:800]}")
    H.expect_equal(done.fact("persisted"), True, "X04 run-json：恢复后 persisted=true")
    summaries.append("run-json")

    # 2) run finish commit-msg 删除 wf-close-token 行 + pre-commit 夹带 README
    project2 = _bootstrap_ready_project(env, "x04-run-msg")
    run_id2 = _create_instance(project2)
    _task2, decision2, _records2 = _complete_single_step_run(project2, run_id2)
    with open(project2.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nX04 run-msg README\n")
    base2 = project2.git("rev-parse", "HEAD").stdout.strip()
    readme_head2 = project2.git("show", "HEAD:README.md").stdout
    pre2 = project2.path(".git", "hooks", "pre-commit")
    with open(pre2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if ! git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/';"
                     " then exit 0; fi\n"
                     "git add -u\nexit 0\n")
    os.chmod(pre2, 0o755)
    msg2 = project2.path(".git", "hooks", "commit-msg")
    with open(msg2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nsed -i '/wf-close-token/d' \"$1\"\nexit 0\n")
    os.chmod(msg2, 0o755)
    try:
        failed2 = project2.wf("run", "finish", "--run", run_id2, "--decision", decision2, expect=None)
    finally:
        _remove_hook(project2, pre2)
        _remove_hook(project2, msg2)
    H.check(failed2.code in ("WF_COMMIT_NOT_AUTHORIZED", "WF_PERSISTENCE_FAILED"),
            f"X04 run-msg：夹带路径必须报越权：{failed2.text()[:800]}")
    H.check("README.md" in ((failed2.fact("commit_failure") or {}).get("extra") or []),
            f"X04 run-msg：必须点名夹带的 README.md：{failed2.facts}")
    failure2 = failed2.fact("commit_failure") or {}
    H.check(failure2.get("head_untouched") is True,
            f"X04 run-msg：候选被拒时真实 HEAD 不得前移：{failure2}")
    H.expect_equal(project2.git("rev-parse", "HEAD").stdout.strip(), base2,
                   "X04 run-msg：被拒的结案提交不得进入 HEAD")
    with open(project2.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head2)
    done2 = project2.wf("run", "finish", "--run", run_id2, "--decision", decision2, expect=None)
    H.expect_equal(done2.code, "WF_OK", f"X04 run-msg：恢复后应可完成：{done2.text()[:800]}")
    H.expect_equal(done2.fact("persisted"), True, "X04 run-msg：恢复后 persisted=true")
    summaries.append("run-msg")

    # 3) run terminate 主记录被改写（close_token 被删）
    project3 = _bootstrap_ready_project(env, "x04-term-json")
    run_id3 = _create_instance(project3)
    project3.wf("run", "advance", "--run", run_id3)
    child3 = _cursor_task_id(project3, run_id3)
    _instance_task_prd(project3, child3, "X04 step", "补注释")
    H.approve(project3, child3, draft_name="approve.json")
    project3.wf("task-start", "--task", child3)
    plan3 = _terminate_plan(project3, run_id3, [child3])
    base3 = project3.git("rev-parse", "HEAD").stdout.strip()
    hook3 = _run_json_token_hook(project3, run_id3)
    try:
        failed3 = project3.wf("run", "terminate", "--run", run_id3, "--plan", plan3, expect=None)
    finally:
        _remove_hook(project3, hook3)
    H.check(failed3.code == "WF_PERSISTENCE_FAILED",
            f"X04 term-json：首次必须失败：{failed3.text()[:800]}")
    failure3 = failed3.fact("commit_failure") or {}
    H.check(failure3.get("head_untouched") is True,
            f"X04 term-json：候选被拒时真实 HEAD 不得前移：{failure3}")
    H.expect_equal(_commits_with_subject(project3, base3, f"wf: run terminate {run_id3}"), [],
                   "X04 term-json：被改写的实例记录不得进入 HEAD")
    done3 = project3.wf("run", "terminate", "--run", run_id3, "--plan", plan3, expect=None)
    H.expect_equal(done3.code, "WF_OK", f"X04 term-json：去 hook 后应可完成：{done3.text()[:800]}")
    H.expect_equal(done3.fact("persisted"), True, "X04 term-json：恢复后 persisted=true")
    summaries.append("term-json")
    return "X04：" + "、".join(summaries) + " 的实例记录候选被拒且 HEAD 不前移，恢复后收口"


def x05_archive_fixed_member_missing(env):
    """X05：归档固定成员在后续提交中丢失/改写时，不得继续报告完整持久化。"""
    project = _bootstrap_ready_project(env, "x05")
    task_id, _prd, decision = _l01_task(project, "X05 fixed member",
                                        CALC_OK + "\n# x05\n")
    archived = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "X05：正常归档前置必须成功")
    record_rel = _archived_record_rel(project, task_id)
    project.git("rm", "-q", "--", f"{record_rel}/prd.md")
    project.git("commit", "-qm", "external removal of fixed prd")
    view = project.wf("status", "--task", task_id)
    H.check("inspect" in (view.next or "") or "无法核实" in (view.next or ""),
            f"X05：固定成员缺失后 status next 必须指向核实出口：{view.next!r}")
    gate = project.wf("gate", "--due", "before_archive", "--task", task_id, expect=None)
    H.check("inspect" in (gate.next or "") or "无法核实" in (gate.next or ""),
            f"X05：gate 不得报普通已归档完成：{gate.text()[:800]}")
    reentry = project.wf("archive", "--task", task_id, expect=None)
    _assert_reentry_refused(reentry, "X05 原目录")
    H.expect_equal((reentry.facts.get("archive_persisted") or {}).get("persisted"), None,
                   "X05：重入不得带 persisted=true")
    clone = _clean_clone(project, "x05-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id)
    H.check("inspect" in (cview.next or "") or "无法核实" in (cview.next or ""),
            f"X05：干净克隆 status 必须保留不可核实结论：{cview.next!r}")
    _assert_reentry_refused(clone.wf("archive", "--task", task_id, expect=None), "X05 克隆重入")
    return "X05：归档固定成员缺失后原目录与干净克隆均报不可核实并拒绝正常完成"


def x06_minimal_main_review_contract(env):
    """X06：最小复核 protocol 必填、skill 原样 JSON 与骨架按 next 填写都能判定。"""
    project = _bootstrap_ready_project(env, "x06")
    task_id, _ = _complex_task(project, title="最小复核契约")
    H.authorize_export(project, task_id)
    launch = project.wf("review-launch", "--task", task_id, "--implementation-cli", "dsh")
    round_no = int(launch.fact("round"))
    _, report = H.review_context(project, task_id, round_no=round_no)
    H.write_review_report(report, task_id, round_no, verdict="pass", findings=[])
    project.wf("review-import", "--task", task_id, "--round", str(round_no))

    base_rel = f".wf/.runtime/drafts/{task_id}/x06-review.json"
    # 1) 只有 protocol：明确拒绝且不产生 verdict
    _write_json(project, base_rel, {"protocol": "wf-main-min-v1"})
    only_protocol = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                               "--main-review", base_rel, expect="WF_REVIEW_INVALID")
    H.check(only_protocol.code == "WF_REVIEW_INVALID", "X06：只有 protocol 必须拒绝")

    # 2) 未填写的骨架原样提交：拒绝；next 必须说明 verdict/adopt 的填写口径
    draft_rel = f".wf/.runtime/drafts/{task_id}/x06-draft.json"
    draft = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                       "--main-review-draft", draft_rel, "--force")
    H.check("adopt" in (draft.next or "") and "verdict" in (draft.next or ""),
            f"X06：骨架 next 必须说明 verdict/adopt 填写口径：{draft.next!r}")
    unfilled = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                          "--main-review", draft_rel, expect="WF_REVIEW_INVALID")
    H.check(unfilled.code == "WF_REVIEW_INVALID", "X06：未填写骨架必须拒绝")

    # 3) 缺 protocol（即使其它字段齐全）：拒绝
    _write_json(project, base_rel, {"task": task_id, "round": round_no, "main_findings": []})
    no_proto = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                          "--main-review", base_rel, expect="WF_REVIEW_INVALID")
    H.check(no_proto.code == "WF_REVIEW_INVALID", "X06：缺 protocol 必须拒绝")

    # 4) 骨架只填 verdict（adopt/axes 空占位按未采信/未覆盖）：按 next 可直接通过
    data = _read_json(project, draft_rel)
    data["verdict"] = "pass"
    _write_json(project, draft_rel, data)
    passed = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                        "--main-review", draft_rel, expect="WF_OK")
    H.expect_equal((passed.fact("result") or {}).get("verdict"), "pass",
                   "X06：骨架只填 verdict 必须判 pass")

    # 5) 原样提取技能 JSON 示例（替换任务 id/round）即可提交判定
    project2 = _bootstrap_ready_project(env, "x06-skill")
    task2, _ = _complex_task(project2, title="技能最小复核示例")
    H.authorize_export(project2, task2)
    launch2 = project2.wf("review-launch", "--task", task2, "--implementation-cli", "dsh")
    round2 = int(launch2.fact("round"))
    _, report2 = H.review_context(project2, task2, round_no=round2)
    H.write_review_report(report2, task2, round2, verdict="pass", findings=[])
    project2.wf("review-import", "--task", task2, "--round", str(round2))
    with open(os.path.join(H.REPO, "docs", "workflows", "wf", "skills",
                           "wf-review-action", "SKILL.md"), "r", encoding="utf-8") as handle:
        skill = handle.read()
    import re as _re
    match = _re.search(r"```json\s*\n(.*?)\n\s*```", skill, _re.S)
    H.check(match is not None, "X06：wf-review-action 技能缺少 JSON 示例块")
    body = match.group(1).replace("<任务 id>", task2)
    example = json.loads(body)
    example["round"] = round2
    example_rel = f".wf/.runtime/drafts/{task2}/x06-skill-example.json"
    _write_json(project2, example_rel, example)
    skill_passed = project2.wf("review-decide", "--task", task2, "--round", str(round2),
                               "--main-review", example_rel, expect="WF_OK")
    H.expect_equal((skill_passed.fact("result") or {}).get("verdict"), "pass",
                   "X06：技能原样示例必须可直接判定")
    return "X06：protocol/task/round/main_findings、骨架填写与技能原样示例契约一致"


def x07_concurrent_staging_during_hook(env):
    """X07：hook 执行期间用户/IDE 新增独立暂存，提交后不得被索引同步覆盖。"""
    project = _bootstrap_ready_project(env, "x07")
    task_id, _prd, decision = _l01_task(project, "X07 concurrent stage",
                                        CALC_OK + "\n# x07\n")
    readme = project.path("README.md")
    with open(readme, "w", encoding="utf-8") as handle:
        handle.write("another draft, not staged\n")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git add -u\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do test -f .git/resume && exit 0; sleep .1; done\n"
                     "exit 1\n")
    os.chmod(hook, 0o755)
    outcome = {}

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while (time.time() < deadline and worker.is_alive()
           and not os.path.exists(project.path(".git/hook-start"))):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git/hook-start")),
            "X07：pre-commit 未进入等待窗口（无法验证并发暂存）")
    with open(readme, "w", encoding="utf-8") as handle:
        handle.write("my staged version\n")
    project.git("add", "README.md")
    with open(readme, "w", encoding="utf-8") as handle:
        handle.write("my staged version\nplus unstaged\n")
    H.expect_equal(project.git("show", ":README.md").stdout.strip(), "my staged version",
                   "X07：hook 期间真实索引应为用户暂存版本")
    with open(project.path(".git", "resume"), "w", encoding="utf-8") as handle:
        handle.write("go\n")
    worker.join(timeout=40)
    _remove_hook(project, hook)
    H.check(not worker.is_alive(), "X07：archive 未在超时内结束")
    result = outcome.get("result")
    H.check(result is not None and result.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"X07：hook 夹带路径必须报告越权：{result.text()[:800] if result else 'no result'}")
    H.expect_equal(project.git("show", ":README.md").stdout.strip(), "my staged version",
                   "X07：提交后真实索引必须保留提交窗口内新增的用户暂存")
    with open(readme, "r", encoding="utf-8") as handle:
        H.check("plus unstaged" in handle.read(),
                "X07：工作树未暂存内容不得被丢弃")
    return "X07：hook 期间新增的用户独立暂存不被框架索引同步覆盖"


def x08_archive_lock_busy_no_write(env):
    """X08：任务对象锁被占用时 archive 返回忙且任务记录零写入；解锁后按原决定完成。"""
    project = _bootstrap_ready_project(env, "x08")
    task_id, _prd, decision = _l01_task(project, "X08 lock order", CALC_OK + "\n# x08\n")
    view = project.wf("status", "--task", task_id)
    record_path = project.path(view.fact("task")["directory"], "task.json")
    with open(record_path, "rb") as handle:
        before = handle.read()
    import fcntl
    import hashlib
    key = hashlib.sha256(("task:" + task_id).encode()).hexdigest()[:32]
    lock_path = project.path(".wf/.runtime/locks", key + ".lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "a+b") as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        try:
            busy = project.wf("archive", "--task", task_id, "--from-draft", decision,
                              "--quote", "确认收工", "--source", "human:tester", expect=None)
        finally:
            fcntl.flock(lock_file, fcntl.LOCK_UN)
    H.expect_equal(busy.code, "WF_WRITER_BUSY",
                   f"X08：任务锁被占用必须报忙：{busy.text()[:800]}")
    with open(record_path, "rb") as handle:
        after = handle.read()
    H.expect_equal(after, before, "X08：锁忙拒绝不得改写任务记录/revision")
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done.code, "WF_OK", f"X08：锁释放后应可完成：{done.text()[:800]}")
    return "X08：archive 在取得任务锁后才清理/写入记录，锁忙时零写入"


def x09_stop_abandon_accept_formatting(env):
    """X09：stop/task-abandon 业务提交被格式化改写后，按原操作重新确认当前内容可收口。"""
    project = _bootstrap_ready_project(env, "x09-stop")
    task_id, _prd, _decision = _l01_task(project, "X09 stop format", CALC_OK + "\n# x09s\n")
    stop_decision = _r01_stop_decision(project, task_id)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '# formatted\\n' >> src/calc.py\n"
                     "git add -- src/calc.py\nexit 0\n")
    os.chmod(hook, 0o755)
    try:
        failed = project.wf("stop", "--task", task_id, "--decision", stop_decision, expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_PERSISTENCE_FAILED"
            and "src/calc.py" in (failed.fact("changed") or []),
            f"X09 stop：首次必须报告内容改写：{failed.text()[:800]}")
    project.wf("task-check", "--task", task_id, "--self-review", "确认格式化后的文件")
    redraft = project.wf("stop", "--task", task_id, "--draft")
    entries = _signed_delivery_entries(redraft, ["src/calc.py"], "接受格式化后的内容")
    decision_rel = f".wf/.runtime/drafts/{task_id}/x09-stop-new.json"
    _write_json(project, decision_rel, entries)
    done = project.wf("stop", "--task", task_id, "--decision", decision_rel)
    H.expect_equal(done.code, "WF_OK", f"X09 stop：新决定应可收口：{done.text()[:800]}")
    H.expect_equal(project.wf("status", "--task", task_id).fact("task").get("paused"), True,
                   "X09 stop：收口后任务应暂停")

    project2 = _bootstrap_ready_project(env, "x09-abandon")
    task2, _prd2, _decision2 = _l01_task(project2, "X09 abandon format",
                                          CALC_OK + "\n# x09a\n")
    dec2, disp2 = _r01_abandon_files(project2, task2)
    hook2 = project2.path(".git", "hooks", "pre-commit")
    with open(hook2, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '# formatted\\n' >> src/calc.py\n"
                     "git add -- src/calc.py\nexit 0\n")
    os.chmod(hook2, 0o755)
    try:
        failed2 = project2.wf("task-abandon", "--task", task2, "--decision", dec2,
                              "--disposition", disp2, expect=None)
    finally:
        _remove_hook(project2, hook2)
    H.check(failed2.code == "WF_PERSISTENCE_FAILED"
            and "src/calc.py" in (failed2.fact("changed") or []),
            f"X09 abandon：首次必须报告内容改写：{failed2.text()[:800]}")
    project2.wf("task-check", "--task", task2, "--self-review", "确认格式化后的文件")
    new_decision = f".wf/.runtime/drafts/{task2}/x09-abandon-new.json"
    draft2 = project2.wf("task-abandon", "--task", task2, "--draft", "--out", new_decision)
    project2.fill_draft(new_decision, "接受格式化后的内容")
    disposition = draft2.fact("disposition_draft") or {}
    for item in disposition.get("changes") or []:
        item.update(action="commit", reason="接受钩子格式化后的字节")
    new_disp = f".wf/.runtime/drafts/{task2}/x09-abandon-disp.json"
    _write_json(project2, new_disp, disposition)
    done2 = project2.wf("task-abandon", "--task", task2, "--decision", new_decision,
                        "--disposition", new_disp)
    H.expect_equal(done2.code, "WF_OK", f"X09 abandon：新确认应可收口：{done2.text()[:800]}")
    H.expect_equal(project2.wf("status", "--task", task2).fact("task").get("terminal"),
                   "abnormal", "X09 abandon：终态必须保持异常归档")
    return "X09：stop/task-abandon 改写后可按当前内容重新确认并保持原操作意图"


def x10_concurrent_index_lock_recovery(env):
    """X10：hook 窗口真实 index.lock 导致提交后同步失败时，重入能只修复框架记录路径。"""
    project = _bootstrap_ready_project(env, "x10")
    project.git("add", "-A")
    project.git("commit", "-qm", "Record installed framework assets")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("staging.txt filter=wf-review-wait\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Before\n")
    project.git("add", "--", ".gitattributes", "staging.txt")
    project.git("commit", "-qm", "Set up independent staging path")
    task_id, _prd, decision = _l01_task(project, "X10 concurrent index lock",
                                        CALC_OK + "\n# x10\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Independently staged content\n")
    filter_script = project.path(".git", "slow-filter")
    with open(filter_script, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "touch .git/filter-entered\n"
                     "for i in $(seq 1 300); do\n"
                     "  if test -f .git/filter-release; then exec cat; fi\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(filter_script, 0o755)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do\n"
                     "  test -f .git/filter-entered && exit 0\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(hook, 0o755)
    outcome = {}

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git", "hook-start")),
            "X10：业务 hook 未进入等待窗口")
    staging = subprocess.Popen(
        ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
         "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
        cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(300):
            if os.path.exists(project.path(".git", "filter-entered")):
                break
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "index.lock")),
                "X10：并行 git add 必须真实持有 index.lock")
        worker.join(timeout=30)
        H.check(not worker.is_alive(), "X10：archive 不得无限等待索引锁")
        first = outcome.get("result")
        H.check(first is not None and first.code == "WF_PERSISTENCE_FAILED",
                f"X10：首次必须结构化报告索引同步失败：{first.text()[:800] if first else 'no result'}")
        H.check(first.fact("commit") and first.fact("index_error") is not None,
                f"X10：失败事实必须给出已落地提交与索引错误：{first.facts}")
    finally:
        with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
            handle.write("release\n")
        try:
            staging.communicate(timeout=20)
        finally:
            _remove_hook(project, hook)
    H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                   "Independently staged content",
                   "X10：用户独立暂存内容必须保留")
    retry = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(retry.code, "WF_OK",
                   f"X10：索引锁释放后重入必须只修复框架记录路径：{retry.text()[:800]}")
    H.expect_equal((retry.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "X10：重入后归档必须持久化")
    H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                   "Independently staged content",
                   "X10：重入修复不得覆盖用户独立暂存")
    H.check("提交已落地" in (first.next or "") and "索引" in (first.next or ""),
            f"X10：首次失败 next 必须说明提交已落地且索引忙：{first.next!r}")
    H.expect_equal(project.git("status", "--porcelain", "--", "src/calc.py").stdout.strip(),
                   "",
                   "X10：重入后业务文件 HEAD/index/worktree 必须一致，不得留下反向暂存")
    H.expect_equal(project.git("diff", "--cached", "--", "src/calc.py").stdout.strip(), "",
                   "X10：重入后不得留下撤掉刚提交内容的暂存差异")
    H.expect_equal(project.git("show", ":src/calc.py").stdout,
                   project.git("show", "HEAD:src/calc.py").stdout,
                   "X10：重入后索引业务文件必须等于新 HEAD")
    return "X10：并发索引锁失败后重入可只修复框架记录路径并保留用户暂存"



def x11_combined_violation_and_index_lock(env):
    """X11：hook 夹带未授权路径与真实 index.lock 同时存在时，越权在候选树核验即被拒：
    HEAD 不前移、索引同步待办不会产生、用户独立暂存保持原样。"""
    project = _bootstrap_ready_project(env, "x11")
    project.git("add", "-A")
    project.git("commit", "-qm", "Record installed framework assets")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("staging.txt filter=wf-review-wait\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Before\n")
    project.git("add", "--", ".gitattributes", "staging.txt")
    project.git("commit", "-qm", "Set up independent staging path")
    _readme_task(project, "X11 peer README")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nX11 peer edit\n")
    task_id, _prd, decision = _l01_task(project, "X11 combined", CALC_OK + "\n# x11\n")
    readme_head = project.git("show", "HEAD:README.md").stdout
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Independently staged content\n")
    filter_script = project.path(".git", "slow-filter")
    with open(filter_script, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "touch .git/filter-entered\n"
                     "for i in $(seq 1 300); do\n"
                     "  if test -f .git/filter-release; then exec cat; fi\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(filter_script, 0o755)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                     "git add -u -- README.md\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do\n"
                     "  test -f .git/filter-entered && exit 0\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(hook, 0o755)
    outcome = {}
    base = project.git("rev-parse", "HEAD").stdout.strip()

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git", "hook-start")),
            "X11：业务 hook 未进入等待窗口")
    staging = subprocess.Popen(
        ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
         "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
        cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(300):
            if os.path.exists(project.path(".git", "filter-entered")):
                break
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "index.lock")),
                "X11：并行 git add 必须真实持有 index.lock")
        worker.join(timeout=30)
        H.check(not worker.is_alive(), "X11：archive 不得无限等待索引锁")
        first = outcome.get("result")
        H.check(first is not None and first.code == "WF_COMMIT_NOT_AUTHORIZED",
                f"X11：首次必须报告越权：{first.text()[:800] if first else 'no result'}")
        H.check("README.md" in (first.fact("extra") or []),
                f"X11：首次必须点名 README.md：{first.facts}")
        H.check(first.fact("head_untouched") is True,
                f"X11：候选被拒时真实 HEAD 不得前移：{first.facts}")
        H.check(first.fact("index_error") is None and not first.fact("index_sync_pending"),
                f"X11：越权在核验段就被拒，不应走到索引同步：{first.facts}")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), base,
                       "X11：候选被拒时不得产生新提交")
    finally:
        with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
            handle.write("release\n")
        try:
            staging.communicate(timeout=20)
        finally:
            _remove_hook(project, hook)
    H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                   "Independently staged content",
                   "X11：用户独立暂存内容必须保留")
    H.check("README.md" not in _head_paths(project),
            "X11：未授权 README 不得进入 HEAD")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, "--from-draft", decision,
                      "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.expect_equal(done.code, "WF_OK", f"X11：恢复原字节后应可完成：{done.text()[:800]}")
    H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                   "Independently staged content",
                   "X11：完成后用户独立暂存仍必须保留")
    H.check("README.md" not in _head_paths(project),
            "X11：最终提交不得包含未授权 README.md")
    return "X11：越权在候选树核验即被拒且不产生索引同步待办，用户独立暂存全程保留"


def x12_run_closing_index_lock_recovery(env):
    """X12：实例结案提交落地但真实索引同步失败时，重入只修复索引且不重复结案提交。"""
    summaries = []
    for op in ("finish", "terminate"):
        project = _bootstrap_ready_project(env, f"x12-{op}")
        project.git("add", "-A")
        project.git("commit", "-qm", "Record installed framework assets")
        with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
            handle.write("staging.txt filter=wf-review-wait\n")
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Before\n")
        project.git("add", "--", ".gitattributes", "staging.txt")
        project.git("commit", "-qm", "Set up independent staging path")
        run_id = _create_instance(project)
        if op == "finish":
            _task, decision, _records = _complete_single_step_run(project, run_id)
            options = ("--decision", decision)
        else:
            project.wf("run", "advance", "--run", run_id)
            task_id = _cursor_task_id(project, run_id)
            _instance_task_prd(project, task_id, "X12 terminate observation", "补注释")
            H.approve(project, task_id)
            project.wf("task-start", "--task", task_id)
            options = ("--plan", _terminate_plan(project, run_id, [task_id]))
        record = f".wf/workflow-runs/{run_id}.json"
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Independently staged content\n")
        filter_script = project.path(".git", "slow-filter")
        with open(filter_script, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "touch .git/filter-entered\n"
                         "for i in $(seq 1 300); do\n"
                         "  if test -f .git/filter-release; then exec cat; fi\n"
                         "  sleep 0.1\n"
                         "done\nexit 1\n")
        os.chmod(filter_script, 0o755)
        hook = project.path(".git", "hooks", "pre-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/' || exit 0\n"
                         "touch .git/hook-start\n"
                         "for i in $(seq 1 300); do\n"
                         "  test -f .git/filter-entered && exit 0\n"
                         "  sleep 0.1\n"
                         "done\nexit 1\n")
        os.chmod(hook, 0o755)
        outcome = {}

        def run_closing():
            outcome["result"] = project.wf("run", op, "--run", run_id, *options, expect=None)

        worker = threading.Thread(target=run_closing)
        worker.start()
        deadline = time.time() + 20
        while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "hook-start")),
                f"X12 {op}：结案 hook 未进入等待窗口")
        staging = subprocess.Popen(
            ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
             "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
            cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(300):
                if os.path.exists(project.path(".git", "filter-entered")):
                    break
                time.sleep(0.05)
            H.check(os.path.exists(project.path(".git", "index.lock")),
                    f"X12 {op}：并行 git add 必须真实持有 index.lock")
            worker.join(timeout=30)
            H.check(not worker.is_alive(), f"X12 {op}：run {op} 不得无限等待索引锁")
            first = outcome.get("result")
            H.check(first is not None and first.code == "WF_PERSISTENCE_FAILED",
                    f"X12 {op}：首次必须报告索引同步失败：{first.text()[:800] if first else 'no result'}")
            H.check((first.fact("commit_failure") or {}).get("index_error") is not None,
                    f"X12 {op}：失败事实必须保留索引错误：{first.facts}")
        finally:
            with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
                handle.write("release\n")
            try:
                staging.communicate(timeout=20)
            finally:
                _remove_hook(project, hook)
        H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                       "Independently staged content",
                       f"X12 {op}：用户独立暂存必须保留")
        head_before = project.git("rev-parse", "HEAD").stdout.strip()
        retry = project.wf("run", op, "--run", run_id, expect=None)
        H.check(retry.code == "WF_OK" and retry.fact("persisted") is True,
                f"X12 {op}：裸重入必须修复索引并报告已持久化：{retry.text()[:800]}")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                       f"X12 {op}：重入不得产生重复结案提交")
        explicit = project.wf("run", op, "--run", run_id, *options, expect=None)
        H.check(explicit.code == "WF_OK" and explicit.fact("persisted") is True,
                f"X12 {op}：带原决定/计划重入必须保持已持久化：{explicit.text()[:800]}")
        H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                       f"X12 {op}：显式重入不得产生重复结案提交")
        H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                       "Independently staged content",
                       f"X12 {op}：重入修复不得覆盖用户独立暂存")
        H.expect_equal(project.git("status", "--porcelain", "--", record, "staging.txt").stdout.strip(),
                       "M  staging.txt",
                       f"X12 {op}：重入后实例记录索引必须与 HEAD 一致")
        H.expect_equal(len(_commits_with_subject(project, head_before, f"wf: run {op} {run_id}")), 0,
                       f"X12 {op}：修复后不得新增结案提交")
        summaries.append(op)
    return "X12：" + "、".join(summaries) + " 的结案索引同步失败可在重入后修复且不重复提交"


def x13_pending_index_unrelated_task_commit(env):
    """X13：任务 A 的索引待办不阻断只交付 README.md 的任务 B。"""
    project = _bootstrap_ready_project(env, "x13")
    project.git("add", "-A")
    project.git("commit", "-qm", "Record installed framework assets")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("staging.txt filter=wf-review-wait\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Before\n")
    project.git("add", "--", ".gitattributes", "staging.txt")
    project.git("commit", "-qm", "Set up independent staging path")
    peer = _readme_task(project, "X13 independent README delivery")
    task_id, _prd, decision = _l01_task(project, "X13 pending task", CALC_OK + "\n# x13\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Independently staged content\n")
    filter_script = project.path(".git", "slow-filter")
    with open(filter_script, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "touch .git/filter-entered\n"
                     "for i in $(seq 1 300); do\n"
                     "  if test -f .git/filter-release; then exec cat; fi\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(filter_script, 0o755)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do\n"
                     "  test -f .git/filter-entered && exit 0\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(hook, 0o755)
    outcome = {}

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git", "hook-start")),
            "X13：任务 A 的 hook 未进入等待窗口")
    staging = subprocess.Popen(
        ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
         "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
        cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(300):
            if os.path.exists(project.path(".git", "filter-entered")):
                break
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "index.lock")),
                "X13：并行 git add 必须真实持有 index.lock")
        worker.join(timeout=30)
        H.check(not worker.is_alive(), "X13：任务 A 不得无限等待索引锁")
        first = outcome.get("result")
        H.check(first is not None and first.code == "WF_PERSISTENCE_FAILED",
                f"X13：任务 A 首次必须报告索引同步失败：{first.text()[:800] if first else 'no result'}")
    finally:
        with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
            handle.write("release\n")
        try:
            staging.communicate(timeout=20)
        finally:
            _remove_hook(project, hook)
    from pathlib import Path
    committed = Path(project.path("src", "calc.py")).read_text(encoding="utf-8")
    Path(project.path("src", "calc.py")).write_text(
        committed + "\n# separate staged edit\n", encoding="utf-8")
    project.git("add", "--", "src/calc.py")
    Path(project.path("src", "calc.py")).write_text(
        committed + "\n# separate staged edit\n# unstaged note\n", encoding="utf-8")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nIndependent README delivery\n")
    project.wf("task-check", "--task", peer, "--self-review", "复核 README 内容")
    before_head = project.git("rev-parse", "HEAD").stdout.strip()
    draft = f".wf/.runtime/drafts/{peer}/own-finish.json"
    project.wf("archive", "--task", peer, "--draft", "--out", draft)
    other = project.wf("archive", "--task", peer, "--from-draft", draft,
                       "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.check(other.code == "WF_OK" and (other.facts.get("archive_persisted") or {}).get("persisted"),
            f"X13：无交集的任务 B 必须能归档：{other.text()[:800]}")
    changed = project.git("diff", "--name-only", f"{before_head}..HEAD").stdout.splitlines()
    H.check("src/calc.py" not in changed,
            f"X13：任务 B 的提交不得触碰任务 A 的待办路径：{changed}")
    H.check("README.md" in changed,
            f"X13：任务 B 的提交必须交付自己的 README：{changed}")
    index_text = project.git("show", ":src/calc.py").stdout
    H.check("# separate staged edit" in index_text and "# unstaged note" not in index_text,
            "X13：任务 A 路径上的用户独立暂存必须原样保留")
    marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
    pending = marker.get("pending") if isinstance(marker, dict) else None
    H.check(any(isinstance(item, dict)
                and item.get("task") == task_id
                and "src/calc.py" in (item.get("paths") or [])
                for item in (pending or [])),
            f"X13：任务 A 的索引待办必须保留：{marker}")
    return "X13：任务 A 的索引待办保留且不阻断无交集的任务 B 归档"


def x14_two_pending_index_sync_failures(env):
    """X14：同一把真实索引锁下两个任务先后同步失败，重入各自修复且不互相覆盖。"""
    project = _bootstrap_ready_project(env, "x14")
    project.git("add", "-A")
    project.git("commit", "-qm", "Record installed framework assets")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("staging.txt filter=wf-review-wait\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Before\n")
    project.git("add", "--", ".gitattributes", "staging.txt")
    project.git("commit", "-qm", "Set up independent staging path")
    peer = _readme_task(project, "X14 independent README delivery")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nIndependent README delivery\n")
    project.wf("task-check", "--task", peer, "--self-review", "复核 README 内容")
    peer_draft = f".wf/.runtime/drafts/{peer}/own-finish.json"
    project.wf("archive", "--task", peer, "--draft", "--out", peer_draft)
    task_id, _prd, decision = _l01_task(project, "X14 pending task", CALC_OK + "\n# x14\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Independently staged content\n")
    filter_script = project.path(".git", "slow-filter")
    with open(filter_script, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "touch .git/filter-entered\n"
                     "for i in $(seq 1 300); do\n"
                     "  if test -f .git/filter-release; then exec cat; fi\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(filter_script, 0o755)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do\n"
                     "  test -f .git/filter-entered && exit 0\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(hook, 0o755)
    # 真实 post-commit：记录它**实际观察到**的提交与索引（HEAD 与 `:src/calc.py`）。
    # 索引同步失败时该提交的 hook 不得提前跑；修复时 HEAD 已前移（别的提交落地）则不得补跑。
    post_runs = project.path(".git", "post-commit-runs")
    post_commit = project.path(".git", "hooks", "post-commit")
    with open(post_commit, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '%s %s\\n' \"$(git rev-parse HEAD)\" "
                     "\"$(git rev-parse :src/calc.py)\" >> \"" + post_runs + "\"\n")
    os.chmod(post_commit, 0o755)
    commits_before = int(project.git("rev-list", "--count", "HEAD").stdout.strip())
    outcome = {}

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git", "hook-start")),
            "X14：任务 A 的 hook 未进入等待窗口")
    staging = subprocess.Popen(
        ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
         "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
        cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(300):
            if os.path.exists(project.path(".git", "filter-entered")):
                break
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "index.lock")),
                "X14：并行 git add 必须真实持有 index.lock")
        worker.join(timeout=30)
        H.check(not worker.is_alive(), "X14：任务 A 不得无限等待索引锁")
        first_a = outcome.get("result")
        H.check(first_a is not None and first_a.code == "WF_PERSISTENCE_FAILED",
                f"X14：任务 A 首次必须报告索引同步失败：{first_a.text()[:800] if first_a else 'no result'}")
        first_b = project.wf("archive", "--task", peer, "--from-draft", peer_draft,
                             "--quote", "确认收工", "--source", "human:tester", expect=None)
        H.check(first_b.code == "WF_PERSISTENCE_FAILED",
                f"X14：任务 B 在同一把锁下也必须报告索引同步失败：{first_b.text()[:800]}")
        marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
        pending = marker.get("pending") if isinstance(marker, dict) else None
        H.check(isinstance(pending, list) and len(pending) >= 2,
                f"X14：两个任务各自的同步待办必须同时保留：{marker}")
        H.check(all(isinstance(item.get("post_commit"), dict)
                    for item in pending if isinstance(item, dict)
                    and item.get("task") in (task_id, peer)),
                f"X14：同步失败的待办必须记下尚未执行的真实 post-commit：{marker}")
        H.check(not os.path.exists(post_runs),
                "X14：索引未同步前不得提前执行该提交的真实 post-commit")
        H.check(first_a.fact("post_commit_pending") is True
                and first_b.fact("post_commit_pending") is True,
                f"X14：失败回执必须说明 post-commit 尚未执行：{first_a.facts}")
        H.check("post-commit 尚未执行" in " ".join(
            str(item) for item in (first_a.fact("exits") or [])),
            f"X14：失败出口必须交代 post-commit 状态：{first_a.facts}")
        by_task = {item.get("task"): item for item in pending if isinstance(item, dict)}
        a_head = (by_task.get(task_id) or {}).get("head")
        b_head = (by_task.get(peer) or {}).get("head")
        H.check(bool(a_head) and bool(b_head)
                and (by_task[task_id].get("post_commit") or {}).get("commit") == a_head
                and (by_task[peer].get("post_commit") or {}).get("commit") == b_head,
                f"X14：待办记下的 post-commit 必须绑定该提交本身：{marker}")
        H.expect_equal(int(project.git("rev-list", "--count", "HEAD").stdout.strip())
                       - commits_before, 2,
                       "X14：两个任务的记录提交都已落地（只是索引未同步）")
    finally:
        with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
            handle.write("release\n")
        try:
            staging.communicate(timeout=20)
        finally:
            _remove_hook(project, hook)
    def _observed_runs():
        """hook 实际观察到的 `(HEAD, 索引里的 src/calc.py blob)` 列表。"""
        if not os.path.exists(post_runs):
            return []
        out = []
        for line in open(post_runs, encoding="utf-8").read().splitlines():
            head, _, blob = line.partition(" ")
            out.append((head.strip(), blob.strip()))
        return out

    def _skipped_hooks(result):
        return [item for item in (result.facts.get("post_commit_hooks") or [])
                if isinstance(item, dict) and item.get("skipped")]

    retry_a = project.wf("archive", "--task", task_id, expect=None)
    H.check(retry_a.code == "WF_OK" and (retry_a.facts.get("archive_persisted") or {}).get("persisted"),
            f"X14：任务 A 重入必须修复并持久化：{retry_a.text()[:800]}")
    a_skipped = _skipped_hooks(retry_a)
    H.check(any(item.get("commit") == a_head and item.get("head") == b_head
                for item in a_skipped),
            f"X14：任务 A 的 post-commit 不得在 HEAD 已是 B 时补跑，必须如实报告未补跑：{a_skipped}")
    H.check("未补跑" in (retry_a.next or ""),
            f"X14：未补跑的 hook 必须在 next 里给出处置出口：{retry_a.next!r}")
    H.check(all(head not in (a_head, b_head) for head, _blob in _observed_runs()),
            f"X14：hook 不得在 HEAD 是 A 或 B 时运行（那会让它处理错误的提交）：{_observed_runs()}")
    retry_b = project.wf("archive", "--task", peer, expect=None)
    H.check(retry_b.code == "WF_OK" and (retry_b.facts.get("archive_persisted") or {}).get("persisted"),
            f"X14：任务 B 重入必须修复并持久化：{retry_b.text()[:800]}")
    b_skipped = _skipped_hooks(retry_b)
    H.check(any(item.get("commit") == b_head and item.get("head") != b_head
                for item in b_skipped),
            f"X14：任务 B 的 post-commit 同样只能在 HEAD 就是该提交时补跑：{b_skipped}")
    if os.path.exists(project.path(".wf/.runtime/index-sync-pending.json")):
        H.check(not any(isinstance(item.get("post_commit"), dict)
                        for item in ((_read_json(project, ".wf/.runtime/index-sync-pending.json") or {})
                                     .get("pending") or [])
                        if isinstance(item, dict)),
                "X14：补跑后待办里不得残留 post_commit 标记")
    # 实际执行过的 hook 必须看到"它所属的提交"及其索引：记录里的 HEAD 就是该提交，
    # 且它读到的 `:src/calc.py` 等于该提交树里的同名 blob（不是别的提交的内容）。
    runs = _observed_runs()
    created = int(project.git("rev-list", "--count", "HEAD").stdout.strip()) - commits_before
    H.expect_equal(len(runs), created - 2,
                   f"X14：两笔被推迟的 hook 因 HEAD 前移未补跑，其余提交各执行一次：{runs}")
    H.expect_equal(len({head for head, _blob in runs}), len(runs),
                   f"X14：同一提交的真实 post-commit 不得重复执行：{runs}")
    for head, blob in runs:
        H.expect_equal(project.git("rev-parse", f"{head}:src/calc.py").stdout.strip(), blob,
                       f"X14：hook 看到的索引必须等于它所属提交的树（HEAD={head}）")
    H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                   "Independently staged content",
                   "X14：用户独立暂存必须保留")
    H.expect_equal(project.git("status", "--porcelain", "--",
                               "src/calc.py", "README.md", "staging.txt").stdout.strip(),
                   "M  staging.txt",
                   "X14：两个业务文件的 HEAD/index/worktree 都必须一致，不得留下反向暂存")
    H.expect_equal(project.git("diff", "--cached", "--", "src/calc.py").stdout.strip(), "",
                   "X14：任务 A 的业务文件不得留下撤掉刚提交内容的暂存差异")
    H.expect_equal(project.git("show", ":src/calc.py").stdout,
                   project.git("show", "HEAD:src/calc.py").stdout,
                   "X14：任务 A 的业务索引必须等于 HEAD")
    H.check(not os.path.exists(project.path(".wf/.runtime/index-sync-pending.json")),
            "X14：两个待办都修复后运行态待办文件必须清空")
    return "X14：同一索引锁下两个任务的同步失败待办都保留并可在重入后分别修复"


def x15_run_recovery_parallel_task_pending(env):
    """X15：实例续做与普通任务归档并行时，共享待办更新不得互相覆盖。"""
    summaries = []
    for op in ("finish", "terminate"):
        project = _bootstrap_ready_project(env, f"x15-{op}")
        project.git("add", "-A")
        project.git("commit", "-qm", "Record installed framework assets")
        with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
            handle.write("staging.txt filter=wf-review-wait\n"
                         ".wf/workflow-runs/*.json filter=wf-recovery-wait\n")
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Before\n")
        project.git("add", "--", ".gitattributes", "staging.txt")
        project.git("commit", "-qm", "Set up independent staging path")
        run_id = _create_instance(project)
        if op == "finish":
            _task, decision, _records = _complete_single_step_run(project, run_id)
            options = ("--decision", decision)
        else:
            project.wf("run", "advance", "--run", run_id)
            task_id = _cursor_task_id(project, run_id)
            _instance_task_prd(project, task_id, "X15 terminate observation", "补注释")
            H.approve(project, task_id)
            project.wf("task-start", "--task", task_id)
            options = ("--plan", _terminate_plan(project, run_id, [task_id]))
        peer = _readme_task(project, "X15 independent README delivery")
        with open(project.path("README.md"), "a", encoding="utf-8") as handle:
            handle.write("\nIndependent README delivery\n")
        project.wf("task-check", "--task", peer, "--self-review", "复核 README 内容")
        peer_draft = f".wf/.runtime/drafts/{peer}/own-finish.json"
        project.wf("archive", "--task", peer, "--draft", "--out", peer_draft)
        record = f".wf/workflow-runs/{run_id}.json"
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Independently staged content\n")
        filter_script = project.path(".git", "slow-filter")
        with open(filter_script, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "touch .git/filter-entered\n"
                         "for i in $(seq 1 300); do\n"
                         "  if test -f .git/filter-release; then exec cat; fi\n"
                         "  sleep 0.1\n"
                         "done\nexit 1\n")
        os.chmod(filter_script, 0o755)
        hook = project.path(".git", "hooks", "pre-commit")
        with open(hook, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/' || exit 0\n"
                         "touch .git/hook-start\n"
                         "for i in $(seq 1 300); do\n"
                         "  test -f .git/filter-entered && exit 0\n"
                         "  sleep 0.1\n"
                         "done\nexit 1\n")
        os.chmod(hook, 0o755)
        outcome = {}

        def run_closing():
            outcome["result"] = project.wf("run", op, "--run", run_id, *options, expect=None)

        worker = threading.Thread(target=run_closing)
        worker.start()
        deadline = time.time() + 20
        while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "hook-start")),
                f"X15 {op}：结案 hook 未进入等待窗口")
        staging = subprocess.Popen(
            ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
             "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
            cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(300):
                if os.path.exists(project.path(".git", "filter-entered")):
                    break
                time.sleep(0.05)
            H.check(os.path.exists(project.path(".git", "index.lock")),
                    f"X15 {op}：并行 git add 必须真实持有 index.lock")
            worker.join(timeout=30)
            H.check(not worker.is_alive(), f"X15 {op}：首次结案不得无限等待索引锁")
            first = outcome.get("result")
            H.check(first is not None and first.code == "WF_PERSISTENCE_FAILED",
                    f"X15 {op}：首次必须报告索引同步失败：{first.text()[:800] if first else 'no result'}")
        finally:
            with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
                handle.write("release\n")
            try:
                staging.communicate(timeout=20)
            finally:
                _remove_hook(project, hook)
        marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
        pending = marker.get("pending") if isinstance(marker, dict) else []
        H.check(any(isinstance(item, dict) and item.get("task") == run_id
                    for item in pending),
                f"X15 {op}：首次失败后实例待办必须存在：{marker}")
        recovery_filter = project.path(".git", "recovery-filter")
        with open(recovery_filter, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "ps -o args= -p \"$PPID\" > .git/recovery-entered\n"
                         "for i in $(seq 1 400); do\n"
                         "  if test -f .git/recovery-release; then exec cat; fi\n"
                         "  sleep 0.1\n"
                         "done\nexit 1\n")
        os.chmod(recovery_filter, 0o755)
        recovered = {}

        def recover_run():
            recovered["result"] = project.run_tool(
                [H.SUT_PYTHON, project.path(".wf", "bin", "wf.py"),
                 "run", op, "--run", run_id, "--json"],
                env={"GIT_CONFIG_COUNT": "2",
                     "GIT_CONFIG_KEY_0": "filter.wf-recovery-wait.clean",
                     "GIT_CONFIG_VALUE_0": ".git/recovery-filter",
                     "GIT_CONFIG_KEY_1": "filter.wf-recovery-wait.required",
                     "GIT_CONFIG_VALUE_1": "true"})

        worker = threading.Thread(target=recover_run)
        worker.start()
        for _ in range(300):
            if os.path.exists(project.path(".git", "recovery-entered")):
                break
            time.sleep(0.05)
        try:
            H.check(os.path.exists(project.path(".git", "recovery-entered")),
                    f"X15 {op}：实例续做未进入 clean filter 等待窗口")
            for name in ("filter-entered", "filter-release"):
                try:
                    os.remove(project.path(".git", name))
                except OSError:
                    pass
            with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
                handle.write("Second independent staged content\n")
            staging2 = subprocess.Popen(
                ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
                 "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
                cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for _ in range(300):
                    if os.path.exists(project.path(".git", "filter-entered")):
                        break
                    time.sleep(0.05)
                H.check(os.path.exists(project.path(".git", "index.lock")),
                        f"X15 {op}：任务 B 提交时必须真实持有 index.lock")
                failed_b = project.wf(
                    "archive", "--task", peer, "--from-draft", peer_draft,
                    "--quote", "确认收工", "--source", "human:tester", expect=None)
                H.check(failed_b.code == "WF_PERSISTENCE_FAILED",
                        f"X15 {op}：任务 B 必须报告索引同步失败：{failed_b.text()[:800]}")
                marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
                pending = marker.get("pending") if isinstance(marker, dict) else []
                H.check(any(isinstance(item, dict) and item.get("task") == run_id
                            for item in pending)
                        and any(isinstance(item, dict) and item.get("task") == peer
                                for item in pending),
                        f"X15 {op}：实例与任务两项待办必须同时存在：{marker}")
            finally:
                with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
                    handle.write("release\n")
                staging2.communicate(timeout=20)
        finally:
            with open(project.path(".git", "recovery-release"), "w", encoding="utf-8") as handle:
                handle.write("release\n")
            worker.join(timeout=40)
        H.check(not worker.is_alive(), f"X15 {op}：实例续做未在超时内结束")
        payload = json.loads(recovered["result"].stdout)
        H.check(payload.get("code") == "WF_OK" and (payload.get("facts") or {}).get("persisted") is True,
                f"X15 {op}：实例续做必须成功持久化：{recovered['result'].stdout[:800]}")
        marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
        pending = marker.get("pending") if isinstance(marker, dict) else []
        H.check(any(isinstance(item, dict) and item.get("task") == peer for item in pending),
                f"X15 {op}：实例续做后任务 B 的待办必须保留：{marker}")
        retry_b = project.wf("archive", "--task", peer, expect=None)
        H.check(retry_b.code == "WF_OK"
                and (retry_b.facts.get("archive_persisted") or {}).get("persisted"),
                f"X15 {op}：任务 B 重入必须修复并持久化：{retry_b.text()[:800]}")
        H.expect_equal(project.git("status", "--porcelain", "--",
                                   "README.md", "staging.txt", record).stdout.strip(),
                       "M  staging.txt",
                       f"X15 {op}：最终不得留下任务 B 或实例记录的反向暂存")
        H.expect_equal(project.git("diff", "--cached", "--", "README.md").stdout.strip(), "",
                       f"X15 {op}：任务 B 的业务文件不得留下撤掉刚提交内容的暂存差异")
        H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                       "Second independent staged content",
                       f"X15 {op}：用户独立暂存必须保留")
        summaries.append(op)
    return "X15：" + "、".join(summaries) + " 的实例续做与任务归档并行时共享待办不互相覆盖"


def x16_index_compare_write_race(env):
    """X16：首次归档与失败续做的真实索引同步都不得覆盖并发写入的用户暂存。"""
    summaries = []
    for mode in ("first", "recovery"):
        project = _bootstrap_ready_project(env, f"x16-{mode}")
        project.git("add", "-A")
        project.git("commit", "-qm", "Record installed framework assets")
        with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
            handle.write("staging.txt filter=wf-review-wait\n")
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Before\n")
        project.git("add", "--", ".gitattributes", "staging.txt")
        project.git("commit", "-qm", "Set up independent staging path")
        task_id, _prd, decision = _l01_task(project, f"X16 {mode}", CALC_OK + "\n# x16\n")
        with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
            handle.write("Independently staged content\n")
        if mode == "first":
            project.git("add", "--", "staging.txt")
        else:
            filter_script = project.path(".git", "slow-filter")
            with open(filter_script, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n"
                             "touch .git/filter-entered\n"
                             "for i in $(seq 1 300); do\n"
                             "  if test -f .git/filter-release; then exec cat; fi\n"
                             "  sleep 0.1\n"
                             "done\nexit 1\n")
            os.chmod(filter_script, 0o755)
            hook = project.path(".git", "hooks", "pre-commit")
            with open(hook, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n"
                             "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                             "touch .git/hook-start\n"
                             "for i in $(seq 1 300); do\n"
                             "  test -f .git/filter-entered && exit 0\n"
                             "  sleep 0.1\n"
                             "done\nexit 1\n")
            os.chmod(hook, 0o755)
            first = {}

            def run_first():
                first["result"] = project.wf(
                    "archive", "--task", task_id, "--from-draft", decision,
                    "--quote", "确认收工", "--source", "human:tester", expect=None)

            worker = threading.Thread(target=run_first)
            worker.start()
            deadline = time.time() + 20
            while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
                time.sleep(0.05)
            H.check(os.path.exists(project.path(".git", "hook-start")),
                    "X16 recovery：初始归档 hook 未进入等待窗口")
            staging = subprocess.Popen(
                ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
                 "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
                cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for _ in range(300):
                    if os.path.exists(project.path(".git", "filter-entered")):
                        break
                    time.sleep(0.05)
                H.check(os.path.exists(project.path(".git", "index.lock")),
                        "X16 recovery：初始归档必须真实遇到 index.lock")
                worker.join(timeout=30)
                H.check(not worker.is_alive(), "X16 recovery：初始归档不得无限等待索引锁")
                initial = first.get("result")
                H.check(initial is not None and initial.code == "WF_PERSISTENCE_FAILED",
                        f"X16 recovery：初始归档必须报告索引同步失败：{initial.text()[:800] if initial else 'no result'}")
            finally:
                with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
                    handle.write("release\n")
                try:
                    staging.communicate(timeout=20)
                finally:
                    _remove_hook(project, hook)
        shim_dir = project.path(".git", "review-tools")
        os.makedirs(shim_dir, exist_ok=True)
        shim = os.path.join(shim_dir, "git")
        with open(shim, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n"
                         "case \"$*\" in\n"
                         "  *\"reset -q HEAD --\"*\"src/calc.py\"*)\n"
                         "    touch .git/recovery-reset-ready\n"
                         "    for i in $(seq 1 300); do\n"
                         "      test -f .git/recovery-reset-release && exec /usr/bin/git \"$@\"\n"
                         "      sleep 0.1\n"
                         "    done\n"
                         "    exit 1\n"
                         "    ;;\n"
                         "esac\n"
                         "exec /usr/bin/git \"$@\"\n")
        os.chmod(shim, 0o755)
        outcome = {}
        if mode == "first":
            def run_archive():
                outcome["result"] = project.run_tool(
                    [H.SUT_PYTHON, project.path(".wf", "bin", "wf.py"),
                     "archive", "--task", task_id, "--from-draft", decision,
                     "--quote", "确认收工", "--source", "human:tester", "--json"],
                    env={"PATH": shim_dir + os.pathsep + os.environ["PATH"]})
        else:
            def run_archive():
                outcome["result"] = project.run_tool(
                    [H.SUT_PYTHON, project.path(".wf", "bin", "wf.py"),
                     "archive", "--task", task_id, "--json"],
                    env={"PATH": shim_dir + os.pathsep + os.environ["PATH"]})
        worker = threading.Thread(target=run_archive)
        worker.start()
        for _ in range(300):
            if os.path.exists(project.path(".git", "recovery-reset-ready")):
                break
            time.sleep(0.05)
        try:
            from pathlib import Path
            H.check(os.path.exists(project.path(".git", "recovery-reset-ready")),
                    f"X16 {mode}：同步未到达真实索引 reset 窗口")
            H.check(not os.path.exists(project.path(".git", "index.lock")),
                    f"X16 {mode}：比较窗口内不应持真实 index.lock")
            calc = Path(project.path("src", "calc.py"))
            calc.write_text(calc.read_text(encoding="utf-8") + "\n# new user staged edit\n",
                            encoding="utf-8")
            project.git("add", "--", "src/calc.py")
            staged_blob = project.git("rev-parse", ":src/calc.py").stdout.strip()
            calc.write_text(calc.read_text(encoding="utf-8") + "# later unstaged edit\n",
                            encoding="utf-8")
        finally:
            with open(project.path(".git", "recovery-reset-release"), "w", encoding="utf-8") as handle:
                handle.write("release\n")
            worker.join(timeout=40)
        H.check(not worker.is_alive(), f"X16 {mode}：归档/续做未在超时内结束")
        payload = json.loads(outcome["result"].stdout)
        H.check(payload.get("code") == "WF_PERSISTENCE_FAILED",
                f"X16 {mode}：索引条目已变化时必须保留现场并报告待处置：{outcome['result'].stdout[:800]}")
        H.expect_equal(project.git("rev-parse", ":src/calc.py").stdout.strip(), staged_blob,
                       f"X16 {mode}：用户暂存 blob 必须原样保留")
        index_text = project.git("show", ":src/calc.py").stdout
        H.check("# new user staged edit" in index_text and "# later unstaged edit" not in index_text,
                f"X16 {mode}：索引必须保留用户暂存内容且不吞未暂存编辑：{index_text}")
        with open(project.path("src", "calc.py"), "r", encoding="utf-8") as handle:
            worktree = handle.read()
        H.check("# new user staged edit" in worktree and "# later unstaged edit" in worktree,
                f"X16 {mode}：工作树未暂存字节必须保留：{worktree}")
        H.expect_equal(project.git("show", ":staging.txt").stdout.strip(),
                       "Independently staged content",
                       f"X16 {mode}：无关文件的独立暂存必须保留")
        if mode == "recovery":
            facts = payload.get("facts") or {}
            H.check(facts.get("user_index_conflict") is True,
                    f"X16 {mode}：冲突回执必须标记用户独立暂存：{facts}")
            exits = " ".join(str(item) for item in (payload.get("facts") or {}).get("exits") or [])
            H.check("不要对这些路径执行 `git reset -q HEAD" in exits,
                    f"X16 {mode}：冲突回执必须明确不要对用户暂存路径执行 reset：{exits}")
            H.check("git restore --staged" in exits,
                    f"X16 {mode}：冲突回执必须给出保留暂存的处置出口：{exits}")
            business_head = project.git("rev-parse", "HEAD").stdout.strip()
            H.check(project.git("merge-base", "--is-ancestor", business_head, "HEAD",
                                check_ok=False).returncode == 0,
                    f"X16 {mode}：业务提交必须已落地")
            project.git("commit", "-qm", "User follow-up from staged edit")
            followup = project.git("rev-parse", "HEAD").stdout.strip()
            H.check(project.git("merge-base", "--is-ancestor", business_head, followup,
                                check_ok=False).returncode == 0,
                    f"X16 {mode}：后续提交后原业务提交必须仍可达")
            status = project.wf("status", "--task", task_id)
            H.check(("业务段已提交" in (status.next or "")
                     or "记录待落地" in (status.next or "")
                     or "归档记录组尚未入库" in (status.next or "")),
                    f"X16 {mode}：后续提交不得要求重做业务段：{status.next!r}")
            bare = project.wf("archive", "--task", task_id, expect=None)
            H.check(bare.code == "WF_OK"
                    and (bare.facts.get("archive_persisted") or {}).get("persisted"),
                    f"X16 {mode}：新会话只带任务 ID 必须能只补记录组：{bare.text()[:800]}")
            final_head = project.git("rev-parse", "HEAD").stdout.strip()
            H.check(final_head != followup,
                    f"X16 {mode}：必须补交记录组")
            added = project.git("show", "--name-only", "--format=", final_head).stdout.splitlines()
            H.check(added and all(path.startswith(".wf/tasks/") for path in added),
                    f"X16 {mode}：新增提交只能包含记录组：{added}")
            H.expect_equal(len(_commits_with_subject(project, business_head,
                                                     f"wf: complete {task_id}")), 0,
                           f"X16 {mode}：恢复后不得重复业务提交")
            clone = _clean_clone(project, f"x16-{mode}-clone")
            H._deploy(clone)
            clone_view = clone.wf("status", "--task", task_id)
            H.check(clone_view.code == "WF_OK",
                    f"X16 {mode}：干净克隆必须确认完成：{clone_view.text()[:800]}")
        summaries.append(mode)
    return "X16：" + "、".join(summaries) + " 的真实索引同步竞争均保留用户暂存并可在用户提交后只补记录组"


def x17_rolled_back_business_commit_not_complete(env):
    """X17：原业务提交被人工回退后，status/gate/archive 必须一致阻止正常完成。"""
    project = _bootstrap_ready_project(env, "x17")
    project.git("add", "-A")
    project.git("commit", "-qm", "Record installed framework assets")
    with open(project.path(".gitattributes"), "w", encoding="utf-8") as handle:
        handle.write("staging.txt filter=wf-review-wait\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Before\n")
    project.git("add", "--", ".gitattributes", "staging.txt")
    project.git("commit", "-qm", "Set up independent staging path")
    task_id, _prd, decision = _l01_task(project, "X17 rollback", CALC_OK + "\n# x17\n")
    with open(project.path("staging.txt"), "w", encoding="utf-8") as handle:
        handle.write("Independently staged content\n")
    filter_script = project.path(".git", "slow-filter")
    with open(filter_script, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "touch .git/filter-entered\n"
                     "for i in $(seq 1 300); do\n"
                     "  if test -f .git/filter-release; then exec cat; fi\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(filter_script, 0o755)
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -qx 'src/calc.py' || exit 0\n"
                     "touch .git/hook-start\n"
                     "for i in $(seq 1 300); do\n"
                     "  test -f .git/filter-entered && exit 0\n"
                     "  sleep 0.1\n"
                     "done\nexit 1\n")
    os.chmod(hook, 0o755)
    outcome = {}

    def run_archive():
        outcome["result"] = project.wf(
            "archive", "--task", task_id, "--from-draft", decision,
            "--quote", "确认收工", "--source", "human:tester", expect=None)

    worker = threading.Thread(target=run_archive)
    worker.start()
    deadline = time.time() + 20
    while time.time() < deadline and not os.path.exists(project.path(".git", "hook-start")):
        time.sleep(0.05)
    H.check(os.path.exists(project.path(".git", "hook-start")),
            "X17：业务 hook 未进入等待窗口")
    staging = subprocess.Popen(
        ["git", "-c", "filter.wf-review-wait.clean=.git/slow-filter",
         "-c", "filter.wf-review-wait.required=true", "add", "--", "staging.txt"],
        cwd=project.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for _ in range(300):
            if os.path.exists(project.path(".git", "filter-entered")):
                break
            time.sleep(0.05)
        H.check(os.path.exists(project.path(".git", "index.lock")),
                "X17：并行 git add 必须真实持有 index.lock")
        worker.join(timeout=30)
        H.check(not worker.is_alive(), "X17：首次归档不得无限等待索引锁")
        first = outcome.get("result")
        H.check(first is not None and first.code == "WF_PERSISTENCE_FAILED",
                f"X17：首次必须报告索引同步失败：{first.text()[:800] if first else 'no result'}")
    finally:
        with open(project.path(".git", "filter-release"), "w", encoding="utf-8") as handle:
            handle.write("release\n")
        try:
            staging.communicate(timeout=20)
        finally:
            _remove_hook(project, hook)
    business_head = project.git("rev-parse", "HEAD").stdout.strip()
    project.git("reset", "--mixed", "HEAD^")
    new_head = project.git("rev-parse", "HEAD").stdout.strip()
    H.check(project.git("merge-base", "--is-ancestor", business_head, new_head,
                        check_ok=False).returncode != 0,
            "X17：夹具必须已让原业务提交不可达")
    status = project.wf("status", "--task", task_id)
    H.check("业务段已提交" not in (status.next or ""),
            f"X17：回退后 status 不得再声称业务段已提交：{status.next!r}")
    gate = project.wf("gate", "--task", task_id, "--due", "before_archive", expect=None)
    H.check("业务段已提交" not in (gate.next or ""),
            f"X17：回退后 gate 不得再声称业务段已提交：{gate.next!r}")
    head_before = project.git("rev-parse", "HEAD").stdout.strip()
    reentry = project.wf("archive", "--task", task_id, expect=None)
    H.check(reentry.code != "WF_OK" and (reentry.facts.get("archive_persisted") or {}).get("persisted") is not True,
            f"X17：原提交不可达时不得正常归档：{reentry.text()[:800]}")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), head_before,
                   "X17：拒绝正常完成时不得新增归档记录提交")
    H.check("归档记录组尚未入库" not in (reentry.next or "")
            and "业务段已提交" not in (reentry.next or ""),
            f"X17：拒绝时必须给人工核对出口而非只补记录组：{reentry.next!r}")
    return "X17：原业务提交被回退后 status/gate/archive 一致阻止正常完成且不新增归档记录"


def x18_crash_before_plan_commit_write(env):
    """X18：业务提交后进程退出，同路径后续提交不抹掉已落地事实；回退时一致阻断。"""
    summaries = []
    for mode in ("reachable", "unreachable"):
        project = _bootstrap_ready_project(env, f"x18-{mode}")
        project.git("add", "-A")
        project.git("commit", "-qm", "Record installed framework assets")
        task_id, _prd, decision = _l01_task(project, f"X18 {mode}", CALC_OK + "\n# x18\n")
        post = project.path(".git", "hooks", "post-commit")
        with open(post, "w", encoding="utf-8") as handle:
            # A1 之后真实 post-commit 由 wf 主进程直接拉起（PPID 即 wf 进程）；
            # 旧布局下 PPID 是 git commit、再上一级才是 wf。两种布局都杀掉 wf 进程。
            handle.write("#!/bin/sh\n"
                         "case \"$(git log -1 --format=%s)\" in\n"
                         "  \"wf: complete \"*)\n"
                         "    git rev-parse HEAD > .git/business-commit\n"
                         "    kill_target=$PPID\n"
                         "    case \"$(ps -o comm= -p \"$kill_target\" | tr -d ' ')\" in\n"
                         "      *python*) ;;\n"
                         "      *) kill_target=$(ps -o ppid= -p \"$kill_target\" | tr -d ' ') ;;\n"
                         "    esac\n"
                         "    kill -KILL \"$kill_target\"\n"
                         "    ;;\n"
                         "esac\n"
                         "exit 0\n")
        os.chmod(post, 0o755)
        try:
            project.wf("archive", "--task", task_id, "--from-draft", decision,
                       "--quote", "确认收工", "--source", "human:tester", expect=None)
        finally:
            _remove_hook(project, post)
        from pathlib import Path
        business_head = Path(project.path(".git", "business-commit")).read_text(
            encoding="utf-8").strip()
        H.check(business_head and project.git("merge-base", "--is-ancestor",
                                              business_head, "HEAD",
                                              check_ok=False).returncode == 0,
                f"X18 {mode}：业务提交必须已进入 HEAD")
        if mode == "reachable":
            with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
                handle.write("\n# independent same-path follow-up\n")
            project.git("add", "src/calc.py")
            project.git("commit", "-qm", "independent same-path follow-up")
            status = project.wf("status", "--task", task_id)
            H.check("业务段已提交" in (status.next or ""),
                    f"X18 reachable：崩溃后同路径后续提交不得抹掉已落地事实：{status.next!r}")
            retry = project.wf("archive", "--task", task_id, expect=None)
            H.check(retry.code == "WF_OK"
                    and (retry.facts.get("archive_persisted") or {}).get("persisted"),
                    f"X18 reachable：新会话只带任务 ID 必须只补记录组：{retry.text()[:800]}")
            commits = _git_lines(project, "rev-list", "--reverse", f"{business_head}..HEAD")
            record_commits = [sha for sha in commits
                              if project.git("show", "-s", "--format=%s", sha).stdout.strip()
                              .startswith(f"wf: archive {task_id}")]
            H.check(len(record_commits) == 1,
                    f"X18 reachable：必须且只能补一笔记录组提交：{commits}")
            added = project.git("show", "--name-only", "--format=",
                                record_commits[0]).stdout.splitlines()
            H.check(added and all(path.startswith(".wf/tasks/") for path in added),
                    f"X18 reachable：新增提交只能包含记录组：{added}")
            H.expect_equal(len(_commits_with_subject(project, business_head,
                                                     f"wf: complete {task_id}")), 0,
                           "X18 reachable：不得重复业务提交")
            clone = _clean_clone(project, "x18-reachable-clone")
            H._deploy(clone)
            H.check(clone.wf("status", "--task", task_id).code == "WF_OK",
                    "X18 reachable：干净克隆必须确认完成")
        else:
            project.git("reset", "--mixed", "HEAD^")
            new_head = project.git("rev-parse", "HEAD").stdout.strip()
            H.check(project.git("merge-base", "--is-ancestor", business_head, new_head,
                                check_ok=False).returncode != 0,
                    "X18 unreachable：原业务提交必须已不可达")
            status = project.wf("status", "--task", task_id)
            gate = project.wf("gate", "--task", task_id, "--due", "before_archive",
                              expect=None)
            H.check("业务段已提交" not in (status.next or ""),
                    f"X18 unreachable：status 不得声称业务段已提交：{status.next!r}")
            H.check("业务段已提交" not in (gate.next or ""),
                    f"X18 unreachable：gate 不得声称业务段已提交：{gate.next!r}")
            reentry = project.wf("archive", "--task", task_id, expect=None)
            H.check(reentry.code != "WF_OK"
                    and (reentry.facts.get("archive_persisted") or {}).get("persisted") is not True,
                    f"X18 unreachable：不得正常归档：{reentry.text()[:800]}")
            H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), new_head,
                           "X18 unreachable：拒绝时不得新增归档记录提交")
        summaries.append(mode)
    return "X18：" + "、".join(summaries) + " 的进程中断恢复判据与回退阻断一致"


# --------------------------------------------------- 0.0.102 收敛修正（A1/A2/C1）

def y01_task_archive_squash_provenance(env):
    """Y01：普通任务归档后的正常 squash/普通合并不被误判越权；来源边界可见。"""
    project = _bootstrap_ready_project(env, "y01")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_BUGGY)
    project.git("commit", "-qam", "introduce bug")
    project.git("checkout", "-q", "-b", "feature")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "修复 add 返回减法结果")
    task1 = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task1)
    project.wf("task-start", "--task", task1)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK)
    project.wf("task-check", "--task", task1, "--self-review", "单行修正，测试全绿")
    archived = H.archive(project, task1)
    H.expect_equal(archived.facts.get("terminal"), "normal", "Y01：首次归档终态")
    branches = project.git("branch", "--format=%(refname:short)").stdout.split()
    base_branch = [item for item in branches if item != "feature"][0]
    project.git("checkout", "-q", base_branch)
    merged = project.git("merge", "--squash", "feature")
    H.check(merged.returncode == 0, f"Y01：squash 合并失败：{merged.stderr}")
    project.git("commit", "-qm", "squash merge feature")

    view = project.wf("status", "--task", task1)
    task_facts = view.facts.get("task") or {}
    H.check(not task_facts.get("commit_violation"),
            f"Y01：squash 后不得误判越权：{view.text()[:1200]}")
    H.expect_equal(task_facts.get("record_provenance"), "insufficient",
                   "Y01：历史整合后记录来源应报证据不足")
    H.check("越权" not in (view.next or "") and "记录来源证据不足" in (view.next or ""),
            f"Y01：squash 后 next 只报来源边界：{view.next!r}")
    H.expect_equal(project.wf("status", "--short").facts.get("pending_records"), [],
                   "Y01：squash 后 status --short pending_records")
    H.expect_equal(project.wf("ready").facts.get("pending_records"), [],
                   "Y01：squash 后 ready pending_records")
    resumed = project.wf("archive", "--task", task1)
    H.expect_equal(resumed.code, "WF_OK", "Y01：squash 后 archive 重入")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "Y01：squash 后 archive_persisted")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("provenance"),
                   "insufficient", "Y01：squash 后来源证据不足事实")
    inspect = project.wf("inspect")
    provenance = (inspect.facts.get("task_record_provenance") or {}).get(task1) or {}
    H.expect_equal(provenance.get("state"), "insufficient", "Y01：inspect 报来源边界")

    # 普通非 squash 合并：记录提交仍可达，来源应为 verified。
    project.git("checkout", "-q", "-b", "feature2")
    created2 = project.wf("task-new", "--kind", "ordinary",
                          "--title", "修复 add 返回减法结果（普通合并）")
    task2 = created2.fact("task_id")
    H.write_prd(project, created2, BUGFIX_PRD)
    H.approve(project, task2)
    project.wf("task-start", "--task", task2)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task2, "--self-review", "加注释，测试全绿")
    H.archive(project, task2)
    project.git("checkout", "-q", base_branch)
    merge2 = project.git("merge", "--no-ff", "feature2", "-m", "merge feature2")
    H.check(merge2.returncode == 0, f"Y01：普通合并失败：{merge2.stderr}")
    view2 = project.wf("status", "--task", task2)
    facts2 = view2.facts.get("task") or {}
    H.check(not facts2.get("commit_violation"),
            f"Y01：普通合并后不得误判越权：{view2.text()[:1200]}")
    H.expect_equal(facts2.get("record_provenance"), "verified",
                   "Y01：普通合并记录来源应 verified")
    H.expect_equal(project.wf("archive", "--task", task2).code, "WF_OK",
                   "Y01：普通合并后 archive 重入")

    # 用户独立暂存与工作树内容保护：日常查询与已归档重入不得改动现场。
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nuser staged change\n")
    project.git("add", "README.md")
    with open(project.path("wip.txt"), "w", encoding="utf-8") as handle:
        handle.write("user wip\n")
    before = (project.git("rev-parse", "HEAD").stdout,
              project.git("ls-files", "--stage").stdout,
              project.git("status", "--porcelain").stdout)
    for args in (("status", "--task", task1), ("status", "--short"), ("ready",),
                 ("archive", "--task", task1)):
        project.wf(*args)
    after = (project.git("rev-parse", "HEAD").stdout,
             project.git("ls-files", "--stage").stdout,
             project.git("status", "--porcelain").stdout)
    H.expect_equal(after, before, "Y01：日常查询/重入不得改变用户暂存与工作树")
    H.check(os.path.isfile(project.path("wip.txt")), "Y01：用户未跟踪文件必须保留")

    # 干净克隆同判据。
    clone = _clean_clone(project, "y01-clone")
    H._deploy(clone)
    clone_view = clone.wf("status", "--task", task1)
    clone_facts = clone_view.facts.get("task") or {}
    H.check(not clone_facts.get("commit_violation"),
            f"Y01：克隆中 squash 不得误判越权：{clone_view.text()[:1200]}")
    H.expect_equal(clone_facts.get("record_provenance"), "insufficient",
                   "Y01：克隆中来源证据不足")
    H.expect_equal(clone.wf("archive", "--task", task1).code, "WF_OK",
                   "Y01：克隆 archive 重入")
    return "Y01：squash/普通合并按来源分级，不误判越权且保留用户暂存与工作树"


def _y02_narrowed_review_setup(project, title):
    task_id, _directory = _complex_task(project, title=title)
    H.authorize_export(project, task_id)
    request_rel = f".wf/.runtime/drafts/{task_id}/launch-request.json"
    _write_json(project, request_rel, {"submitted_scope": {"diff": {"paths": ["src/calc.py"]}}})
    launch = project.wf("review-launch", "--task", task_id,
                        "--implementation-cli", "dsh", "--launch-request", request_rel)
    H.expect_equal((launch.fact("scope") or {}).get("narrowed"), True,
                   f"{title}：材料应收窄")
    round_no = int(launch.fact("round"))
    _, report = H.review_context(project, task_id, agent="reviewer-a", round_no=round_no)
    axes = {axis: {"conclusion": ("pass" if axis == "range" else "uncovered"),
                   "basis": ("材料与 PRD 对照通过" if axis == "range" else ""),
                   "sources": (["materials"] if axis == "range" else [])}
            for axis in ("range", "acceptance", "contract", "regression", "testability")}
    H.write_review_report(report, task_id, round_no, verdict="pass", axes=axes)
    project.wf("lint", "report", "--file", report, "--task", task_id)
    project.wf("review-import", "--task", task_id, "--round", str(round_no))
    return task_id, round_no


def y02_narrowed_review_main_adopt_all(env):
    """Y02：收窄材料 + range pass + 主会话 adopt=all 的最小复核可通过；blocking 仍阻断。"""
    project = _bootstrap_ready_project(env, "y02")
    task_id, round_no = _y02_narrowed_review_setup(project, "收窄材料主会话 adopt=all")
    rel = f".wf/.runtime/drafts/{task_id}/main-review-{round_no}.json"
    project.wf("review-decide", "--task", task_id, "--round", str(round_no),
               "--main-review-draft", rel, "--force")
    data = _read_json(project, rel)
    data["adopt"] = "all"
    data["verdict"] = "pass"
    _write_json(project, rel, data)
    decided = project.wf("review-decide", "--task", task_id, "--round", str(round_no),
                         "--main-review", rel)
    H.expect_equal((decided.fact("result") or {}).get("verdict"), "pass",
                   "Y02：主会话 adopt=all 最小复核应通过")
    result_facts = ((decided.fact("result") or {}).get("facts") or {})
    conflicts = result_facts.get("coverage_conflicts") or []
    H.check(any(item.get("axis") == "range" for item in conflicts),
            f"Y02：覆盖冲突只作事实提示：{conflicts}")
    coverage = result_facts.get("coverage") or {}
    H.check("range" in (coverage.get("covered") or []),
            f"Y02：采信报告后 range 轴应被覆盖：{coverage}")
    H.expect_equal(coverage.get("report_reliance"), {"reviewer-a": "primary"},
                   "Y02：report_reliance 事实")
    H.archive(project, task_id)

    # 最小复核（不写 adopt/axes）仍可通过并归档。
    project2 = _bootstrap_ready_project(env, "y02-min")
    task2, round2 = _y02_narrowed_review_setup(project2, "收窄材料最小复核")
    minimal_rel = f".wf/.runtime/drafts/{task2}/main-review-min.json"
    _write_json(project2, minimal_rel, {"protocol": "wf-main-min-v1", "task": task2,
                                        "round": round2, "main_findings": []})
    decided2 = project2.wf("review-decide", "--task", task2, "--round", str(round2),
                           "--main-review", minimal_rel)
    H.expect_equal((decided2.fact("result") or {}).get("verdict"), "pass",
                   "Y02：最小复核仍应通过")
    H.archive(project2, task2)

    # 缺报告仍拒绝；未关闭 blocking 仍阻断 pass。
    project3 = _bootstrap_ready_project(env, "y02-blocking")
    task3, _ = _complex_task(project3, title="收窄材料 blocking 仍阻断")
    H.authorize_export(project3, task3)
    launch3 = project3.wf("review-launch", "--task", task3, "--implementation-cli", "dsh")
    round3 = int(launch3.fact("round"))
    missing_rel = f".wf/.runtime/drafts/{task3}/main-review-missing.json"
    _write_json(project3, missing_rel, {"protocol": "wf-main-min-v1", "task": task3,
                                        "round": round3, "main_findings": [],
                                        "verdict": "pass"})
    missing = project3.wf("review-decide", "--task", task3, "--round", str(round3),
                          "--main-review", missing_rel, expect="WF_REVIEW_INVALID")
    H.check("no imported report" in json.dumps(missing.facts, ensure_ascii=False),
            f"Y02：缺报告必须拒绝：{missing.text()[:600]}")
    _, report3 = H.review_context(project3, task3, agent="reviewer-a", round_no=round3)
    H.write_review_report(report3, task3, round3, verdict="fail", findings=BLOCKING)
    project3.wf("review-import", "--task", task3, "--round", str(round3))
    blocking_rel = f".wf/.runtime/drafts/{task3}/main-review-blocking.json"
    project3.wf("review-decide", "--task", task3, "--round", str(round3),
                "--main-review-draft", blocking_rel, "--force")
    data3 = _read_json(project3, blocking_rel)
    data3["adopt"] = "all"
    data3["verdict"] = "pass"
    _write_json(project3, blocking_rel, data3)
    blocked = project3.wf("review-decide", "--task", task3, "--round", str(round3),
                          "--main-review", blocking_rel, expect="WF_REVIEW_INVALID")
    H.check("open blocking" in json.dumps(blocked.facts, ensure_ascii=False),
            f"Y02：未关闭 blocking 必须阻断 pass：{blocked.text()[:800]}")
    return "Y02：收窄材料 + adopt=all 复核通过，最小复核仍可用，缺报告与 blocking 仍阻断"


def y03_archive_count_daily_git_calls(env):
    """Y03：归档数量增长不使 status/status --short/ready 逐个回查历史；持久化违规仍可发现。"""
    import shutil

    project = _bootstrap_ready_project(env, "y03")
    bindir = os.path.join(env.root, "y03-git-bin")
    os.makedirs(bindir, exist_ok=True)
    logfile = os.path.join(env.root, "y03-git-calls.log")
    real_git = shutil.which("git")
    wrapper = os.path.join(bindir, "git")
    with open(wrapper, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$GIT_CALL_LOG\"\n"
                     "exec " + shlex.quote(real_git) + " \"$@\"\n")
    os.chmod(wrapper, 0o755)
    call_env = {"PATH": bindir + os.pathsep + os.environ.get("PATH", ""),
                "GIT_CALL_LOG": logfile}

    def count(command):
        open(logfile, "w", encoding="utf-8").close()
        done = project.run_tool([H.SUT_PYTHON, project.wf_path(), *command, "--json"],
                                env=call_env)
        H.check(done.returncode == 0, f"Y03：命令失败 {command}：{done.stderr[:400]}")
        payload = H._parse_payload(done.stdout)
        H.expect_equal(payload.get("code"), "WF_OK", f"Y03：{command} 返回码")
        with open(logfile, "r", encoding="utf-8") as handle:
            return len([line for line in handle.read().splitlines() if line.strip()])

    measurements = {}
    archived = 0
    for target in (1, 4, 7):
        while archived < target:
            title = f"README update {archived}"
            task_id = _readme_task(project, title)
            with open(project.path("README.md"), "a", encoding="utf-8") as handle:
                handle.write(f"\n{title}\n")
            project.wf("task-check", "--task", task_id, "--self-review", "README 更新")
            H.archive(project, task_id)
            archived += 1
        for command in (("ready",), ("status", "--short"), ("status",)):
            measurements.setdefault(command, []).append(count(command))
    for command, values in measurements.items():
        H.check(len(set(values)) == 1,
                f"Y03：归档数增长不应改变 {' '.join(command)} 的 Git 调用数：{values}")
    H.check(measurements[("ready",)][0] <= 10,
            f"Y03：日常 ready 不应回扫历史：{measurements[('ready',)]}")

    # 候选被拒的未完成操作事实仍可被显式对象查询发现（日常入口不逐条回扫历史）
    task_id = _readme_task(project, "Y03 rejected candidate")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY03 delivery\n")
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# Y03 extra\n")
    project.wf("task-check", "--task", task_id, "--self-review", "README 更新")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    path = project.fill_draft(draft.fact("written") or rel, "确认收工")
    hook = _git_add_u_hook(project)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", path,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y03：业务提交夹带越权必须报告：{failed.text()[:800]}")
    status_task = project.wf("status", "--task", task_id)
    pending = (status_task.facts.get("task") or {}).get("pending_operation") or {}
    H.check(pending.get("operation") == "task.archive"
            and pending.get("landing_state") == "not_landed",
            f"Y03：显式对象查询必须保留未完成操作事实：{status_task.text()[:800]}")
    H.check(bool(status_task.next),
            f"Y03：被拒后必须给可执行下一步：{status_task.next!r}")
    # 历史里的已落地违规（主记录被改写）仍被显式对象查询发现
    from pathlib import Path

    record_path = next(Path(project.root).glob(".wf/tasks/archive/*/*/task.json"))
    archived_task = json.loads(record_path.read_text(encoding="utf-8"))["id"]
    data = json.loads(record_path.read_text(encoding="utf-8"))
    data["check"]["result"] = "fail"
    record_path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                           encoding="utf-8")
    record_rel = os.path.relpath(record_path, project.root).replace(os.sep, "/")
    project.git("add", "--", record_rel)
    project.git("commit", "-qm", "tamper archived record")
    tampered = project.wf("status", "--task", archived_task)
    H.check((tampered.facts.get("task") or {}).get("commit_violation"),
            f"Y03：显式对象查询必须发现历史里的已落地违规：{tampered.text()[:800]}")
    return "Y03：归档数增长时日常入口 Git 调用不增长；未完成操作与历史违规仍可发现"


def y04_autosquash_provenance_boundary(env):
    """Y04：合法 autosquash 重写记录提交只报来源证据不足，不制造越权结论。"""
    project = _bootstrap_ready_project(env, "y04")
    task_id, _prd, decision = _l01_task(project, "Y04 autosquash",
                                        CALC_OK + "\n# y04\n")
    archived = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "Y04：首次归档")
    record_sha = project.git("log", "--format=%H", "--grep",
                             f"wf: archive {task_id}", "-1").stdout.strip()
    H.check(record_sha, "Y04：找不到记录提交")
    parent = project.git("rev-parse", record_sha + "^").stdout.strip()
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY04 fixup\n")
    project.git("add", "README.md")
    project.git("commit", "--fixup", record_sha, "-qm", f"fixup! wf: archive {task_id}")
    rebased = subprocess.run(
        ["git", "rebase", "-i", "--autosquash", parent], cwd=project.root,
        capture_output=True, text=True, env=dict(os.environ, GIT_SEQUENCE_EDITOR="true"))
    H.check(rebased.returncode == 0, f"Y04：autosquash 失败：{rebased.stderr[-500:]}")
    new_record = project.git("log", "--format=%H", "--grep",
                             f"wf: archive {task_id}", "-1").stdout.strip()
    H.check(new_record and new_record != record_sha, "Y04：记录提交必须已被重写")
    H.check(project.git("merge-base", "--is-ancestor", record_sha, "HEAD",
                        check_ok=False).returncode != 0,
            "Y04：夹具必须让原始记录提交不可达")

    view = project.wf("status", "--task", task_id)
    facts = view.facts.get("task") or {}
    H.check(not facts.get("commit_violation"),
            f"Y04：autosquash 不得误判越权：{view.text()[:1200]}")
    H.expect_equal(facts.get("record_provenance"), "insufficient",
                   "Y04：autosquash 后来源证据不足")
    H.check("记录来源证据不足" in (view.next or ""),
            f"Y04：autosquash 后 next 必须报来源边界：{view.next!r}")
    H.expect_equal(project.wf("status", "--short").facts.get("pending_records"), [],
                   "Y04：autosquash 后 pending_records")
    H.expect_equal(project.wf("ready").facts.get("pending_records"), [],
                   "Y04：autosquash 后 ready pending_records")
    resumed = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(resumed.code, "WF_OK", "Y04：autosquash 后 archive 重入")
    H.expect_equal((resumed.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "Y04：autosquash 后 archive_persisted")
    inspect = project.wf("inspect")
    provenance = (inspect.facts.get("task_record_provenance") or {}).get(task_id) or {}
    H.expect_equal(provenance.get("state"), "insufficient",
                   "Y04：inspect 报来源边界")

    clone = _clean_clone(project, "y04-clone")
    H._deploy(clone)
    clone_view = clone.wf("status", "--task", task_id)
    clone_facts = clone_view.facts.get("task") or {}
    H.check(not clone_facts.get("commit_violation"),
            f"Y04：克隆中 autosquash 不得误判越权：{clone_view.text()[:1200]}")
    H.expect_equal(clone_facts.get("record_provenance"), "insufficient",
                   "Y04：克隆中来源证据不足")
    H.expect_equal(clone.wf("archive", "--task", task_id).code, "WF_OK",
                   "Y04：克隆 archive 重入")
    return "Y04：autosquash 重写记录提交按 insufficient 报告，不误判越权"



def y05_record_violation_durable(env):
    """Y05：记录段候选被拒后不产生坏提交/违规事实；未入库的记录组跨入口可发现，恢复后可收口。"""
    project = _bootstrap_ready_project(env, "y05")
    task_id, _prd, decision = _l01_task(project, "Y05 record rejection",
                                        CALC_OK + "\n# y05\n")
    _readme_task(project, "Y05 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY05 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then git add -u; fi\nexit 0\n")
    os.chmod(pre, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, pre)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y05：首次必须报告越权：{failed.text()[:800]}")
    H.check("README.md" in (failed.fact("extra") or []),
            f"Y05：必须点名 README.md：{failed.fact('extra')}")
    H.check(failed.fact("head_untouched") is True,
            f"Y05：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    H.check(_commits_with_subject(project, base, "wf: record violation") == [],
            "Y05：不得产生 wf: record violation 事实提交")
    record_rel = _archived_record_rel(project, task_id)
    H.check(f"{record_rel}/task.json" not in _head_paths(project),
            "Y05：被拒的记录组不得进入 HEAD")
    # 未闭合的记录组必须能被日常入口发现（可恢复态，不是已完成）
    for command in (("status",), ("status", "--short"), ("ready",)):
        result = project.wf(*command)
        entries = result.facts.get("pending_records") or []
        H.check(any(item.get("task") == task_id for item in entries if isinstance(item, dict)),
                f"Y05：{command} 必须发现未入库的记录组：{result.facts.get('pending_records')}")
    view = project.wf("status", "--task", task_id)
    H.check(not ((view.facts.get("task") or {}).get("commit_violation")),
            f"Y05：没有坏提交就不应有违规事实：{view.text()[:1000]}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y05：恢复后应可完成：{done.text()[:800]}")
    H.check(not ((project.wf("status", "--task", task_id).facts.get("task") or {})
                 .get("commit_violation")), "Y05：完成后不得残留违规")
    H.expect_equal(project.wf("status").facts.get("pending_records"), [],
                   "Y05：完成后不得残留 pending_records")
    return "Y05：记录段候选被拒且无坏提交/事实提交，未闭合记录组可发现，恢复后收口"



def y06_record_violation_fact_hook_rejected(env):
    """Y06：项目提交消息规则拒绝“违规事实提交”时不会绕过（当前流程不产生该提交），
    记录段候选被拒后可恢复收口，克隆不得伪造未入库事实。"""
    project = _bootstrap_ready_project(env, "y06")
    task_id, _prd, decision = _l01_task(project, "Y06 fact rejected",
                                        CALC_OK + "\n# y06\n")
    _readme_task(project, "Y06 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY06 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    pre = project.path(".git", "hooks", "pre-commit")
    with open(pre, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/';"
                     " then git add -u; fi\nexit 0\n")
    os.chmod(pre, 0o755)
    msg = project.path(".git", "hooks", "commit-msg")
    with open(msg, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\ngrep -q '^wf: record violation' \"$1\" && exit 1\nexit 0\n")
    os.chmod(msg, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, pre)
        _remove_hook(project, msg)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y06：首次必须报告越权：{failed.text()[:800]}")
    H.check(_commits_with_subject(project, base, "wf: record violation") == [],
            "Y06：不得产生绕过项目规则的 wf: record violation 事实提交")
    record_rel = _archived_record_rel(project, task_id)
    H.check("record_violation" not in (_head_text(project, f"{record_rel}/task.json") or ""),
            "Y06：被拒绝的事实提交不得进入 HEAD")
    # 干净克隆：记录组与事实都未入库，克隆不得伪造违规或声称完成
    clone = _clean_clone(project, "y06-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id, expect=None)
    H.check(cview.code != "WF_OK",
            f"Y06：克隆不得声称未入库的记录可完成：{cview.text()[:1000]}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y06：恢复后应可完成：{done.text()[:800]}")
    H.check("README.md" not in _head_paths(project),
            "Y06：最终记录提交不得包含未授权 README.md")
    return "Y06：不绕过项目提交规则、不产生事实提交，记录段候选被拒后可恢复收口"



def y07_record_violation_survives_history_rewrite(env):
    """Y07：记录段候选被拒后由人把归档记录与未授权路径一起提交（历史整合）：
    历史守卫仍按越权阻断，恢复基线后可收口。"""
    project = _bootstrap_ready_project(env, "y07")
    task_id, _prd, decision = _l01_task(project, "Y07 history rewrite",
                                        CALC_OK + "\n# y07\n")
    _readme_task(project, "Y07 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY07 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y07：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("head_untouched") is True,
            f"Y07：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    record_rel = _archived_record_rel(project, task_id)
    H.check(f"{record_rel}/task.json" not in _head_paths(project),
            "Y07：被拒的记录组不得进入 HEAD")
    # 人手工把未入库的归档记录与未授权 README 一起提交（外部历史整合）
    project.git("add", "--", record_rel, "README.md")
    project.git("commit", "-qm", "human commits archive record with extra path")
    H.check("README.md" in _head_paths(project), "Y07：夹具必须让额外路径进入历史")
    # 没有已持久化违规事实时，历史差异只报来源证据不足（不制造越权结论、不宣称已核实）
    view = project.wf("status", "--task", task_id)
    task_facts = view.facts.get("task") or {}
    H.check(not task_facts.get("commit_violation"),
            f"Y07：没有持久化事实时不得制造越权结论：{view.text()[:1000]}")
    H.expect_equal(task_facts.get("record_provenance"), "insufficient",
                   f"Y07：历史差异必须如实报告来源证据不足：{view.text()[:1000]}")
    # 历史整合（squash）后仍只报来源不足，不把原 SHA 不可达当成已核实
    project.git("reset", "--soft", base)
    project.git("commit", "-qm", "squash archive history")
    clone = _clean_clone(project, "y07-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id)
    ctask = cview.facts.get("task") or {}
    H.check(not ctask.get("commit_violation"),
            f"Y07：克隆不得制造越权结论：{cview.text()[:1000]}")
    H.expect_equal(ctask.get("record_provenance"), "insufficient",
                   f"Y07：克隆必须同样报告来源证据不足：{cview.text()[:1000]}")
    clone_done = clone.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(clone_done.code, "WF_OK",
                   f"Y07：克隆按记录提交内容报告证据边界后可收口：{clone_done.text()[:800]}")
    H.expect_equal((clone_done.facts.get("archive_persisted") or {}).get("provenance"),
                   "insufficient", "Y07：克隆 archive 必须报告证据边界")
    return "Y07：历史里的记录提交差异只报来源证据不足（不制造越权），跨整合保持同一结论"


def y08_squash_main_record_tamper_blocked(env):
    """Y08：历史整合后主记录被改写仍按固定内容摘要拒绝完成。"""
    project = _bootstrap_ready_project(env, "y08")
    task_id, _prd, decision = _l01_task(project, "Y08 squash tamper",
                                        CALC_OK + "\n# y08\n")
    archived = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "Y08：首次归档")
    base = project.git("rev-parse", "HEAD~2").stdout.strip()
    project.git("reset", "--soft", base)
    project.git("commit", "-qm", "squash archive history")
    record_rel = _archived_record_rel(project, task_id) + "/task.json"
    path = project.path(record_rel)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data["check"]["result"] = "fail"
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    project.git("add", record_rel)
    project.git("commit", "-qm", "tamper archived record check result")
    view = project.wf("status", "--task", task_id)
    H.check((view.facts.get("task") or {}).get("commit_violation"),
            f"Y08：主记录改写必须被独立核对发现：{view.text()[:1000]}")
    blocked = project.wf("archive", "--task", task_id, expect=None)
    _assert_reentry_refused(blocked, "Y08")
    clone = _clean_clone(project, "y08-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id)
    H.check((cview.facts.get("task") or {}).get("commit_violation"),
            f"Y08：克隆必须同样发现主记录改写：{cview.text()[:1000]}")
    H.check(clone.wf("archive", "--task", task_id, expect=None).code != "WF_OK",
            "Y08：克隆重入不得报告完成")
    project.git("revert", "--no-edit", "HEAD")
    restored = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(restored.code, "WF_OK", f"Y08：恢复原字节后应可收口：{restored.text()[:800]}")
    final_record = json.loads(project.git("show", f"HEAD:{record_rel}").stdout)
    H.expect_equal((final_record.get("check") or {}).get("result"), "pass",
                   "Y08：最终 HEAD 的 Check 内容必须是原值")
    return "Y08：squash 后主记录改写仍按固定摘要阻断，恢复原字节后收口"



def y09_disposed_record_violation_survives_squash(env):
    """Y09：记录段候选被拒后完成归档并 squash 历史：不产生虚假违规，记录仍可收口。"""
    project = _bootstrap_ready_project(env, "y09")
    task_id, _prd, decision = _l01_task(project, "Y09 record squash",
                                        CALC_OK + "\n# y09\n")
    _readme_task(project, "Y09 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY09 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y09：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("head_untouched") is True,
            f"Y09：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y09：恢复后应可完成：{done.text()[:800]}")
    record_rel = _archived_record_rel(project, task_id)
    H.check("record_violation" not in (_head_text(project, f"{record_rel}/task.json") or ""),
            "Y09：完成后的 HEAD 记录不得保留 record_violation")
    # 历史整合（squash）：不得因此复活任何违规事实
    project.git("reset", "--soft", base)
    project.git("commit", "-qm", "squash archive history")
    view = project.wf("status", "--task", task_id)
    H.check(not ((view.facts.get("task") or {}).get("commit_violation")),
            f"Y09：squash 后不得复活违规：{view.text()[:800]}")
    again = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(again.code, "WF_OK", f"Y09：squash 后重入应只读收口：{again.text()[:800]}")
    return "Y09：记录段候选被拒后完成归档，squash 历史不复活违规"


def y10_archived_record_missing_digest_blocked(env):
    """Y10：已入 HEAD 的归档主记录缺内容摘要时不得判已持久化。"""
    project = _bootstrap_ready_project(env, "y10")
    task_id, _prd, decision = _l01_task(project, "Y10 missing digest",
                                        CALC_OK + "\n# y10\n")
    archived = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "Y10：首次归档")
    base = project.git("rev-parse", "HEAD~2").stdout.strip()
    project.git("reset", "--soft", base)
    project.git("commit", "-qm", "squash archive history")
    record_rel = _archived_record_rel(project, task_id) + "/task.json"
    path = project.path(record_rel)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data.pop("archive_record_task_digest", None)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    project.git("add", record_rel)
    project.git("commit", "-qm", "omit archived record content digest")
    view = project.wf("status", "--task", task_id)
    H.check((view.facts.get("task") or {}).get("commit_violation"),
            f"Y10：缺失内容摘要必须被显式查询发现：{view.text()[:1000]}")
    blocked = project.wf("archive", "--task", task_id, expect=None)
    _assert_reentry_refused(blocked, "Y10")
    clone = _clean_clone(project, "y10-clone")
    H._deploy(clone)
    cview = clone.wf("status", "--task", task_id)
    H.check((cview.facts.get("task") or {}).get("commit_violation"),
            f"Y10：克隆必须同样发现缺失摘要：{cview.text()[:1000]}")
    H.check(clone.wf("archive", "--task", task_id, expect=None).code != "WF_OK",
            "Y10：克隆重入不得报告完成")
    project.git("revert", "--no-edit", "HEAD")
    restored = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(restored.code, "WF_OK",
                   f"Y10：恢复内容摘要后应可收口：{restored.text()[:800]}")
    return "Y10：归档主记录缺内容摘要时显式查询与克隆均阻断，恢复后可收口"



def y11_abandon_disposed_violation_survives_squash(env):
    """Y11：放弃记录段候选被拒后完成并 squash 历史：不复活违规，异常终态保持。"""
    project = _bootstrap_ready_project(env, "y11")
    task_id, _prd, _decision = _n03_task(project, "Y11 abandon squash", "y11")
    _readme_task(project, "Y11 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY11 extra README\n")
    dec_rel, disp_rel = _r01_abandon_files(project, task_id)
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("task-abandon", "--task", task_id, "--decision", dec_rel,
                            "--disposition", disp_rel, expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y11：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("head_untouched") is True,
            f"Y11：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    restored = project.wf("task-abandon", "--task", task_id, "--decision", dec_rel,
                          "--disposition", disp_rel, expect=None)
    H.expect_equal(restored.code, "WF_OK", f"Y11：恢复后应可完成：{restored.text()[:800]}")
    H.expect_equal(project.wf("status", "--task", task_id).fact("task").get("terminal"),
                   "abnormal", "Y11：终态必须保持异常归档")
    project.git("reset", "--soft", base)
    project.git("commit", "-qm", "squash abandon history")
    view = project.wf("status", "--task", task_id)
    H.check(not ((view.facts.get("task") or {}).get("commit_violation")),
            f"Y11：squash 后不得复活违规：{view.text()[:800]}")
    return "Y11：放弃记录段候选被拒后完成，squash 历史不复活违规"



def y12_clearance_commit_extra_is_not_success(env):
    """Y12：记录段候选夹带路径时不得报告成功（也不产生事实提交）；恢复后可收口。"""
    project = _bootstrap_ready_project(env, "y12")
    task_id, _prd, decision = _l01_task(project, "Y12 record extra",
                                        CALC_OK + "\n# y12\n")
    _readme_task(project, "Y12 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY12 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y12：必须报告越权而不是成功：{failed.text()[:800]}")
    H.check(_commits_with_subject(project, base, "wf: record violation") == [],
            "Y12：不得产生事实提交")
    H.check(failed.fact("head_untouched") is True,
            f"Y12：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    record_rel = _archived_record_rel(project, task_id)
    H.check(f"{record_rel}/task.json" not in _head_paths(project),
            "Y12：被拒的记录组不得进入 HEAD")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y12：恢复后应可完成：{done.text()[:800]}")
    H.check("record_violation" not in (_head_text(project, f"{record_rel}/task.json") or ""),
            "Y12：恢复后不得残留 record_violation")
    return "Y12：记录段候选夹带路径被拒且不产生事实提交，恢复后收口"



def y13_clearance_index_sync_pending(env):
    """Y13：记录段候选被拒后重入只补记录组：不重复业务提交，用户独立暂存保持原样。"""
    project = _bootstrap_ready_project(env, "y13")
    task_id, _prd, decision = _l01_task(project, "Y13 record resume",
                                        CALC_OK + "\n# y13\n")
    _readme_task(project, "Y13 peer")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY13 extra README\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    readme_head = project.git("show", "HEAD:README.md").stdout
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y13：首次必须报告越权：{failed.text()[:800]}")
    H.check(failed.fact("head_untouched") is True,
            f"Y13：候选被拒时真实 HEAD 不得前移：{failed.facts}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    # 用户另有独立暂存：记录组续做不得覆盖它
    with open(project.path("other.txt"), "w", encoding="utf-8") as handle:
        handle.write("user staged content\n")
    project.git("add", "--", "other.txt")
    staged_before = project.git("show", ":other.txt").stdout
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y13：恢复后应可完成：{done.text()[:800]}")
    H.expect_equal(project.git("show", ":other.txt").stdout, staged_before,
                   "Y13：用户独立暂存必须原样保留")
    H.check("other.txt" not in _head_paths(project),
            "Y13：用户暂存路径不得被记录组提交带上")
    H.expect_equal(len(_commits_with_subject(project, base, f"wf: complete {task_id}")), 1,
                   "Y13：重入只补记录组，不重复业务提交")
    return "Y13：记录段候选被拒后重入只补记录组，用户独立暂存与业务提交边界不变"



def y14_clearance_commit_rejected_not_complete(env):
    """Y14：项目提交消息规则拒绝记录提交时不绕过（HEAD 不前移），修正规则后重入收口。"""
    project = _bootstrap_ready_project(env, "y14")
    task_id, _prd, decision = _l01_task(project, "Y14 record msg rejected",
                                        CALC_OK + "\n# y14\n")
    base = project.git("rev-parse", "HEAD").stdout.strip()
    msg = project.path(".git", "hooks", "commit-msg")
    with open(msg, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\ngrep -q '^wf: archive' \"$1\" && exit 1\nexit 0\n")
    os.chmod(msg, 0o755)
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, msg)
    H.check(failed.code == "WF_PERSISTENCE_FAILED",
            f"Y14：记录提交被项目规则拒绝时必须失败：{failed.text()[:800]}")
    H.check(failed.fact("head_untouched") is True,
            f"Y14：提交被拒时真实 HEAD 不得前移：{failed.facts}")
    record_rel = _archived_record_rel(project, task_id)
    H.check(f"{record_rel}/task.json" not in _head_paths(project),
            "Y14：不得绕过项目规则写入记录")
    done = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y14：修正规则后应可完成：{done.text()[:800]}")
    H.expect_equal((done.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "Y14：修正规则后必须持久化")
    return "Y14：项目提交消息规则拒绝记录提交时不绕过，修正规则后重入收口"



def y15_parent_waits_child_clearance(env):
    """Y15：子任务记录组被拒后父实例不得宣称完整（run advance 不记 satisfied）；
    补齐子记录后可推进并 run finish 收口。"""
    project = _bootstrap_ready_project(env, "y15")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_prd(project, task_id, "Y15 step", "补注释")
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_TOUCHED)
    project.wf("task-check", "--task", task_id, "--self-review", "实例步骤检查")
    draft_rel = f".wf/.runtime/drafts/{task_id}/y15-finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", draft_rel)
    decision_child = project.fill_draft(draft.fact("written") or draft_rel, "确认收工")
    readme_head = project.git("show", "HEAD:README.md").stdout
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nY15 extra README\n")
    hook = _git_add_u_hook(project, r"^\.wf/tasks/archive/")
    try:
        failed = project.wf("archive", "--task", task_id, "--from-draft", decision_child,
                            "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
    H.check(failed.code == "WF_COMMIT_NOT_AUTHORIZED",
            f"Y15：子任务记录段候选必须被拒：{failed.text()[:800]}")
    # 子记录未入库：实例推进不得把该步骤记成 satisfied，也不得宣称完整
    advance = project.wf("run", "advance", "--run", run_id, expect=None)
    H.check(advance.code != "WF_OK",
            f"Y15：子任务记录未入库时 run advance 不得推进：{advance.text()[:800]}")
    H.check("archive --task" in (advance.next or ""),
            f"Y15：必须指向子任务记录续做入口：{advance.next!r}")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write(readme_head)
    restored = project.wf("archive", "--task", task_id, expect=None)
    H.expect_equal(restored.code, "WF_OK", f"Y15：补齐子任务记录组应可完成：{restored.text()[:800]}")
    advanced = project.wf("run", "advance", "--run", run_id)
    H.expect_equal(advanced.code, "WF_OK", f"Y15：补齐后 run advance 应可推进：{advanced.text()[:800]}")
    decision, _records = _finish_decision(project, run_id, name="y15-finish.json")
    done = project.wf("run", "finish", "--run", run_id, "--decision", decision, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Y15：子记录补齐后 run finish 应可收口：{done.text()[:800]}")
    H.expect_equal(done.fact("persisted"), True, "Y15：收口后必须完整持久化")
    return "Y15：子任务记录组被拒时父实例不推进/不宣称完整，补齐后 run finish 收口"


def a4_internal_review_visibility(env):
    """A4：已采信的双轴自审结论（含 fail/undecided）在交接可见面如实展示。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "a4-review-visibility")
    task_id = _readme_task(project, "A4 自审结论可见性")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nA4 delivery line\n")

    def notes_file(name, standard, requirement):
        rel = f".wf/.runtime/drafts/{task_id}/{name}.json"
        project.wf("task-check", "--task", task_id, "--review-notes-draft", "--out", rel)
        path = Path(project.path(rel))
        data = json.loads(path.read_text(encoding="utf-8"))
        data["standard"] = standard
        data["requirement"] = requirement
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return rel

    def status_review(flags):
        view = project.wf("status", "--task", task_id, *flags)
        task_view = view.fact("task") or {}
        return task_view.get("internal_review") or {}

    def ready_review():
        ready = project.wf("ready")
        entry = next((item for item in (ready.fact("tasks") or [])
                      if isinstance(item, dict) and item.get("id") == task_id), {})
        return entry.get("internal_review") or {}

    # 1) 有效 requirement.fail notes：Check 按当前规则仍通过，但交接可见面必须展示失败事实。
    fail_notes = notes_file(
        "fail",
        {"conclusion": "pass", "basis": "规范条款逐条核对通过"},
        {"conclusion": "fail", "basis": "README 缺少兼容性说明"})
    checked = project.wf("task-check", "--task", task_id, "--review-notes", fail_notes)
    H.check(checked.fact("check"), "Check 已产生")
    H.expect_equal(checked.fact("review_notes_problem"), None, "有效 notes 不得报输入问题")
    reviewed = checked.fact("internal_review") or {}
    H.expect_equal((reviewed.get("requirement") or {}).get("conclusion"), "fail",
                   "task-check 成功 facts 展示 requirement.fail")
    H.check("兼容性说明" in ((reviewed.get("requirement") or {}).get("basis") or ""),
            "task-check 成功 facts 展示需求轴 basis")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "自审 fail 不改变 Check 通过判据")
    H.expect_equal((status_review(()).get("requirement") or {}).get("conclusion"), "fail",
                   "status 完整视图展示已采信 requirement.fail")
    H.expect_equal((status_review(("--short",)).get("requirement") or {}).get("conclusion"),
                   "fail", "status --short 展示已采信 requirement.fail")
    H.expect_equal((ready_review().get("requirement") or {}).get("conclusion"), "fail",
                   "ready 任务视图展示已采信 requirement.fail")
    gate = project.wf("gate", "--task", task_id, "--due", "before_archive")
    H.expect_equal((gate.fact("internal_review") or {}).get("requirement", {})
                   .get("conclusion"), "fail", "gate 任务视图展示已采信 requirement.fail")
    draft = project.wf("archive", "--task", task_id, "--draft")
    summary = "\n".join(draft.fact("summary") or [])
    H.check("requirement=fail" in summary and "README 缺少兼容性说明" in summary,
            f"archive --draft 摘要必须展示 requirement.fail 与 basis：{summary[:800]}")

    # 1b) Check 后改交付但尚未重检：旧自审结论不得继续作为当前事实投影。
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nA4 stale projection line\n")
    short_after = project.wf("status", "--task", task_id, "--short").fact("task") or {}
    H.check(short_after.get("check_result") == "pass"
            and short_after.get("check") != "usable",
            f"Check 后改交付应显示锚点漂移：{short_after}")
    H.expect_equal(short_after.get("internal_review"), None,
                   "Check 后改交付、未重检时 status --short 不投影旧自审")
    H.expect_equal(status_review(()).get("requirement"), None,
                   "Check 后改交付、未重检时 status 不投影旧自审")
    H.expect_equal(ready_review().get("requirement"), None,
                   "Check 后改交付、未重检时 ready 不投影旧自审")
    stale_gate = project.wf("gate", "--task", task_id, "--due", "before_archive", expect=None)
    H.expect_equal(stale_gate.fact("internal_review"), None,
                   "Check 后改交付、未重检时 gate 不投影旧自审")
    stale_draft = project.wf("archive", "--task", task_id, "--draft")
    stale_summary = "\n".join(stale_draft.fact("summary") or [])
    H.check("自审结论" not in stale_summary and "requirement=fail" not in stale_summary,
            f"Check 后改交付、未重检时收工摘要不投影旧自审：{stale_summary[:800]}")

    # 2) 修复需求并重检：新 pass 的 notes 取代旧失败事实。
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("兼容性说明：仅追加文档行，不影响调用方。\n")
    pass_notes = notes_file(
        "pass",
        {"conclusion": "pass", "basis": "规范条款逐条核对通过"},
        {"conclusion": "pass", "basis": "README 已补兼容性说明"})
    rechecked = project.wf("task-check", "--task", task_id, "--review-notes", pass_notes)
    H.expect_equal((rechecked.fact("internal_review") or {}).get("requirement", {})
                   .get("conclusion"), "pass", "新 pass notes 展示 pass")
    H.expect_equal((status_review(()).get("requirement") or {}).get("conclusion"), "pass",
                   "新会话 status 不再显示旧失败")
    H.expect_equal((ready_review().get("requirement") or {}).get("conclusion"), "pass",
                   "ready 不再显示旧失败")
    new_draft = project.wf("archive", "--task", task_id, "--draft")
    new_summary = "\n".join(new_draft.fact("summary") or [])
    H.check("requirement=fail" not in new_summary
            and "README 缺少兼容性说明" not in new_summary,
            f"新 pass 摘要不得残留旧失败：{new_summary[:800]}")

    # 3) 有效 undecided 结论仍展示为事实，但 Check 仍通过。
    undecided_notes = notes_file(
        "undecided",
        {"conclusion": "undecided", "basis": "规范边界仍需确认"},
        {"conclusion": "pass", "basis": "README 已补兼容性说明"})
    undecided = project.wf("task-check", "--task", task_id, "--review-notes", undecided_notes)
    H.expect_equal((undecided.fact("internal_review") or {}).get("standard", {})
                   .get("conclusion"), "undecided", "有效 undecided 作为事实展示")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "undecided 不改变 Check 通过判据")

    # 4) 过期 notes（绑定旧交付）与畸形 notes 不得冒充有效结论。
    stale = project.wf("task-check", "--task", task_id, "--review-notes", fail_notes)
    H.expect_equal(stale.fact("internal_review"), None, "过期 notes 不冒充有效结论")
    H.check((stale.fact("review_notes_problem") or {}).get("reason"),
            "过期 notes 仍作为 review_notes_problem 输入问题")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "过期 notes 不阻断 Check")
    malformed = notes_file(
        "malformed",
        {"conclusion": "pass", "basis": "TODO（依据）"},
        {"conclusion": "pass", "basis": "README 已补兼容性说明"})
    bad = project.wf("task-check", "--task", task_id, "--review-notes", malformed)
    H.expect_equal(bad.fact("internal_review"), None, "畸形 notes 不冒充有效结论")
    H.check("placeholder" in json.dumps(bad.fact("review_notes_problem") or {},
                                        ensure_ascii=False),
            "畸形 notes 作为 review_notes_problem 输入问题")
    return "A4：已采信自审 fail/undecided 在 Check facts/status/ready/收工摘要可见；无效/过期 notes 不冒充有效结论"


def a3_optional_tdd_evidence(env):
    """A3：只选 TDD 策略不构成必要验收；验收项显式要求时缺失/畸形仍阻断。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "a3-optional-tdd")
    verification = {
        "id": "v1",
        "invocation": {"kind": "argv",
                       "argv": ["python3", "-c",
                                "import pathlib,sys; "
                                "sys.exit(0 if 'READY' in "
                                "pathlib.Path('README.md').read_text(encoding='utf-8') else 1)"]},
        "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}
    verification2 = {
        "id": "v2",
        "invocation": {"kind": "argv",
                       "argv": ["python3", "-c",
                                "import pathlib,sys; "
                                "sys.exit(0 if 'READY2' in "
                                "pathlib.Path('README.md').read_text(encoding='utf-8') else 1)"]},
        "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}
    verification3 = {
        "id": "v3",
        "invocation": {"kind": "argv", "argv": ["python3", "-c", "print('ok')"]},
        "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}

    def plan_block(mode):
        a1 = {"id": "a1", "statement": "README 含 READY 标记",
              "verification_ids": ["v1"]}
        acceptance = [a1]
        verifications = [verification]
        if mode == "shared":
            a1["requires_tdd_evidence"] = True
            acceptance.append({"id": "a2", "statement": "同一 READY 行为也需必要证据",
                               "verification_ids": ["v1"],
                               "requires_tdd_evidence": True})
        elif mode == "disjoint":
            a1["requires_tdd_evidence"] = True
            acceptance.append({"id": "a2", "statement": "第二条独立验收",
                               "verification_ids": ["v2"],
                               "requires_tdd_evidence": True})
            verifications.append(verification2)
        elif mode == "required_with_optionals":
            # 只有 a1 显式要求红绿；v2/v3 是无 TDD 要求的业务验证。
            a1["requires_tdd_evidence"] = True
            acceptance.append({"id": "a2", "statement": "无 TDD 要求的第二项验收",
                               "verification_ids": ["v2"]})
            acceptance.append({"id": "a3", "statement": "无 TDD 要求的第三项验收",
                               "verification_ids": ["v3"]})
            verifications.extend([verification2, verification3])
        return H.plan_block(["README.md"], acceptance, verifications)

    def create_task(title, tdd=False, mode="none"):
        created = project.wf("task-new", "--kind", "ordinary", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, H.prd(
            title, "README 增加 READY 标记。", "- `README.md`", "追加一行标记。",
            "不改业务代码。", plan_block(mode)))
        rel = f".wf/.runtime/drafts/{task_id}/approve.json"
        draft = project.wf("task-approve", "--task", task_id, "--draft", "--out", rel)
        path = project.fill_draft(draft.fact("written") or rel, "批准方案")
        if tdd:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data = [data]
            data[0].setdefault("plan", {})["tdd"] = True
            Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        approved = project.wf("task-approve", "--task", task_id, "--from-draft", path,
                              "--quote", "批准方案", "--source", "human:tester")
        H.check("task-start" in (approved.next or ""), f"批准后应指向 task-start：{approved.next}")
        project.wf("task-start", "--task", task_id)
        return task_id

    def write_notes(task_id, name, tdd_evidence=None, drop_tdd=False):
        rel = f".wf/.runtime/drafts/{task_id}/{name}.json"
        project.wf("task-check", "--task", task_id, "--review-notes-draft", "--out", rel)
        path = Path(project.path(rel))
        data = json.loads(path.read_text(encoding="utf-8"))
        data["standard"] = {"conclusion": "pass", "basis": "规范核对通过"}
        data["requirement"] = {"conclusion": "pass", "basis": "验收项已满足"}
        if drop_tdd:
            data.pop("tdd_evidence", None)
        elif tdd_evidence is not None:
            data["tdd_evidence"] = tdd_evidence
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return rel

    def task_check_record(task_id):
        view = project.wf("status", "--task", task_id)
        directory = (view.fact("task") or {}).get("directory")
        return json.loads(Path(project.path(directory, "task.json")).read_text(encoding="utf-8"))

    valid_evidence = {"assertion": "README 无 READY 时验证失败",
                      "red_command_ref": "v1", "red_reason": "行为缺失导致断言失败",
                      "green_command_ref": "v1",
                      "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                     "可无人执行": "是"}}
    valid_evidence_v2 = {"assertion": "README 无 READY2 时验证失败",
                         "red_command_ref": "v2", "red_reason": "行为缺失导致断言失败",
                         "green_command_ref": "v2",
                         "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                        "可无人执行": "是"}}

    # 1) 只选择 TDD 策略（plan.tdd=true）不是必要验收：三态材料同一业务结果。
    task_id = create_task("A3 只选 TDD 策略", tdd=True)
    red = project.wf("task-check", "--task", task_id, "--run-verification", "v1")
    H.expect_equal((red.fact("run") or {}).get("status"), "failed", "先制造红运行")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nREADY\n")
    omitted = project.wf("task-check", "--task", task_id, "--review-notes",
                         write_notes(task_id, "omitted", drop_tdd=True))
    H.expect_equal(omitted.fact("tdd"), None, "省略 TDD 证据无问题")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass", "省略时业务 Check 通过")
    malformed = project.wf("task-check", "--task", task_id, "--review-notes",
                           write_notes(task_id, "malformed", tdd_evidence=["not-an-object"]))
    H.check((malformed.fact("tdd") or {}).get("reason"),
            "畸形可选 TDD 材料只记未采信事实")
    H.expect_equal(malformed.fact("tdd_evidence_status"), "untrusted", "记录未采信状态")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass", "畸形时业务 Check 仍通过")
    accepted = project.wf("task-check", "--task", task_id, "--review-notes",
                          write_notes(task_id, "valid", tdd_evidence=[valid_evidence]))
    H.expect_equal(accepted.fact("tdd"), None, "有效可选 TDD 材料无问题")
    H.expect_equal(project.wf("status", "--task", task_id, "--short")
                   .fact("task").get("check_result"), "pass", "有效时业务 Check 通过")
    H.check((task_check_record(task_id).get("check") or {}).get("tdd_evidence"),
            "有效证据写入 check.tdd_evidence")

    # 2) 两条验收项显式 requires_tdd_evidence（共享 v1）：逐项覆盖才通过；plan.tdd 关闭时
    #    归档门禁也必须包含 task.tdd-verified 步骤。
    required_id = create_task("A3 明确必要验收", tdd=False, mode="shared")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# README\n\n没有标记\n")
    red2 = project.wf("task-check", "--task", required_id, "--run-verification", "v1")
    H.expect_equal((red2.fact("run") or {}).get("status"), "failed", "要求 TDD 的红运行")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nREADY\n")
    missing = project.wf("task-check", "--task", required_id, "--review-notes",
                         write_notes(required_id, "missing", drop_tdd=True),
                         expect="WF_CHECK_FAILED")
    H.check((missing.fact("tdd") or {}).get("reason"), "要求 TDD 时缺失证据阻断")
    bad = project.wf("task-check", "--task", required_id, "--review-notes",
                     write_notes(required_id, "bad", tdd_evidence=["not-an-object"]),
                     expect="WF_CHECK_FAILED")
    H.expect_equal(bad.fact("tdd_evidence_status"), "untrusted", "要求 TDD 时畸形记未采信")
    good = project.wf("task-check", "--task", required_id, "--review-notes",
                      write_notes(required_id, "good", tdd_evidence=[valid_evidence]))
    H.expect_equal(project.wf("status", "--task", required_id, "--short")
                   .fact("task").get("check_result"), "pass", "要求 TDD 时有效证据通过")
    required_check = (task_check_record(required_id).get("check") or {})
    H.expect_equal({item.get("acceptance_id"): item.get("conclusion")
                    for item in required_check.get("acceptance_results") or []},
                   {"a1": "passed", "a2": "passed"},
                   "两条必要验收由同一 v1 证据完整覆盖")
    gate = project.wf("gate", "--task", required_id, "--due", "before_archive")
    H.check(any(item.get("id") == "task.tdd-verified"
                for item in (gate.fact("steps") or []) if isinstance(item, dict)),
            "验收项要求 TDD 证据时归档门禁必须包含 task.tdd-verified（不依赖 plan.tdd）")

    # 3) 两条独立验收各引用不同验证：只提供其中一条的红绿证据不得替另一条背书。
    disjoint_id = create_task("A3 两条独立验收", tdd=False, mode="disjoint")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# README\n\n没有标记\n")
    red3 = project.wf("task-check", "--task", disjoint_id, "--run-verification", "v1")
    H.expect_equal((red3.fact("run") or {}).get("status"), "failed", "独立验收的红运行")
    red4 = project.wf("task-check", "--task", disjoint_id, "--run-verification", "v2")
    H.expect_equal((red4.fact("run") or {}).get("status"), "failed", "第二条独立验收的红运行")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nREADY\nREADY2\n")
    partial = project.wf("task-check", "--task", disjoint_id, "--review-notes",
                         write_notes(disjoint_id, "partial", tdd_evidence=[valid_evidence]),
                         expect="WF_CHECK_FAILED")
    H.check("does not cover every acceptance" in ((partial.fact("tdd") or {}).get("reason") or ""),
            f"只覆盖一条必要验收必须阻断：{partial.fact('tdd')}")
    H.expect_equal((partial.fact("tdd") or {}).get("uncovered_acceptance_groups"),
                   [["v2"]], "逐项核对未覆盖的验收验证 id")
    complete = project.wf(
        "task-check", "--task", disjoint_id, "--review-notes",
        write_notes(disjoint_id, "complete",
                    tdd_evidence=[valid_evidence, valid_evidence_v2]))
    complete_check = (task_check_record(disjoint_id).get("check") or {})
    H.expect_equal(len(complete_check.get("tdd_evidence") or []), 2,
                   "两条独立验收可提交两组红绿证据")
    H.expect_equal({item.get("acceptance_id"): item.get("conclusion")
                    for item in complete_check.get("acceptance_results") or []},
                   {"a1": "passed", "a2": "passed"},
                   "两组证据覆盖两条独立验收")
    disjoint_gate = project.wf("gate", "--task", disjoint_id, "--due", "before_archive")
    H.check(any(item.get("id") == "task.tdd-verified"
                for item in (disjoint_gate.fact("steps") or []) if isinstance(item, dict)),
            "两条独立验收的归档门禁包含 task.tdd-verified")
    rel = f".wf/.runtime/drafts/{disjoint_id}/finish.json"
    draft = project.wf("archive", "--task", disjoint_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    archived = project.wf("archive", "--task", disjoint_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "两组红绿证据齐备后归档必须通过")
    H.expect_equal((archived.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "两组红绿证据齐备后归档必须持久化")

    # 4) 必需验收只要求 v1：v1 证据齐备时，省略/附带无效可选/附带有效可选材料都
    #    不影响 Check、gate 与归档；v1 缺可采信证据仍阻断。
    mixed_id = create_task("A3 必需与可选材料", tdd=False, mode="required_with_optionals")
    with open(project.path("README.md"), "w", encoding="utf-8") as handle:
        handle.write("# README\n\n没有标记\n")
    red5 = project.wf("task-check", "--task", mixed_id, "--run-verification", "v1")
    H.expect_equal((red5.fact("run") or {}).get("status"), "failed",
                   "混合场景 v1 红运行")
    red6 = project.wf("task-check", "--task", mixed_id, "--run-verification", "v2")
    H.expect_equal((red6.fact("run") or {}).get("status"), "failed",
                   "混合场景 v2 红运行（v3 不跑红）")
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\nREADY\nREADY2\nMIXED\n")
    only_optional = project.wf(
        "task-check", "--task", mixed_id, "--review-notes",
        write_notes(mixed_id, "only-optional", tdd_evidence=[valid_evidence_v2]),
        expect="WF_CHECK_FAILED")
    H.check("does not cover every acceptance"
            in ((only_optional.fact("tdd") or {}).get("reason") or ""),
            "必需验收 v1 缺可采信证据仍阻断")
    H.expect_equal((only_optional.fact("tdd") or {}).get("uncovered_acceptance_groups"),
                   [["v1"]], "阻断时列出未覆盖的必需验收组")

    incomplete_v3 = {"assertion": "v3 未跑过红运行",
                     "red_command_ref": "v3", "red_reason": "行为缺失",
                     "green_command_ref": "v3",
                     "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                    "可无人执行": "是"}}
    required_only = project.wf(
        "task-check", "--task", mixed_id, "--review-notes",
        write_notes(mixed_id, "required-only", tdd_evidence=[valid_evidence]))
    H.expect_equal(project.wf("status", "--task", mixed_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "只交必需 v1 证据时 Check 通过")
    H.expect_equal(required_only.fact("tdd"), None, "省略可选材料无 TDD 问题")

    with_invalid_optional = project.wf(
        "task-check", "--task", mixed_id, "--review-notes",
        write_notes(mixed_id, "invalid-optional",
                    tdd_evidence=[valid_evidence, incomplete_v3]))
    H.expect_equal(project.wf("status", "--task", mixed_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "必需 v1 齐备时附带无效可选证据不否决 Check")
    mixed_problem = with_invalid_optional.fact("tdd") or {}
    H.expect_equal(mixed_problem.get("adopted_count"), 1,
                   "混合输入只采信有效条数")
    H.expect_equal([item.get("index") for item in mixed_problem.get("rejected") or []],
                   [1], "未采信可选条目记 rejected 索引")
    mixed_check = (task_check_record(mixed_id).get("check") or {})
    H.expect_equal(mixed_check.get("tdd_evidence"), [valid_evidence],
                   "check.tdd_evidence 只含已采信条目")
    H.expect_equal(mixed_check.get("tdd_evidence_status"), "partially_adopted",
                   "混合输入记录部分采信状态")
    mixed_gate = project.wf("gate", "--task", mixed_id, "--due", "before_archive")
    mixed_step = next((item for item in (mixed_gate.fact("steps") or [])
                       if isinstance(item, dict) and item.get("id") == "task.tdd-verified"),
                      None)
    H.check(mixed_step and mixed_step.get("status") == "satisfied",
            f"必需验收已覆盖时归档门禁不受可选无效条目影响：{mixed_step}")
    H.check(((mixed_step.get("facts") or {}).get("tdd_evidence_problem") or {}).get("rejected"),
            "门禁 facts 保留未采信可选条目")

    with_valid_optional = project.wf(
        "task-check", "--task", mixed_id, "--review-notes",
        write_notes(mixed_id, "valid-optional",
                    tdd_evidence=[valid_evidence, valid_evidence_v2]))
    H.expect_equal(project.wf("status", "--task", mixed_id, "--short")
                   .fact("task").get("check_result"), "pass",
                   "必需 v1 齐备时附带有效可选证据 Check 通过")
    valid_check = (task_check_record(mixed_id).get("check") or {})
    H.expect_equal(len(valid_check.get("tdd_evidence") or []), 2,
                   "附带有效可选证据一并采信入 check.tdd_evidence")
    H.expect_equal(with_valid_optional.fact("tdd"), None, "有效可选证据无 TDD 问题")
    mixed_rel = f".wf/.runtime/drafts/{mixed_id}/finish.json"
    mixed_draft = project.wf("archive", "--task", mixed_id, "--draft", "--out", mixed_rel)
    mixed_decision = project.fill_draft(mixed_draft.fact("written") or mixed_rel, "确认收工")
    mixed_archived = project.wf(
        "archive", "--task", mixed_id, "--from-draft", mixed_decision,
        "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(mixed_archived.code, "WF_OK",
                   "必需证据齐备且附带有效可选证据时归档通过")
    H.expect_equal((mixed_archived.facts.get("archive_persisted") or {}).get("persisted"), True,
                   "混合场景归档持久化")
    return ("A3：只选策略不阻断；必要验收逐项核覆盖，独立证据齐备后 Check/gate/归档通过；"
            "必需齐备时附带无效/有效可选材料不否决")


def a3_complex_review_optional(env):
    """A3/A4：复杂任务的双轴自审可选，不得丢弃绑定有效的必需 TDD 证据。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "a3-complex-review-optional")
    block = H.plan_block(
        ["src/calc.py", "tests/test_calc.py"],
        [{"id": "a1", "statement": "sub 返回两数之差且测试通过",
          "verification_ids": ["v1"], "requires_tdd_evidence": True}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover",
                                  "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    created = project.wf("task-new", "--kind", "ordinary", "--title", "A3 复杂任务可选自审")
    task_id = created.fact("task_id")
    directory = H.task_dir(project, created)
    H.write_prd(project, created, H.prd(
        "A3 复杂任务可选自审", "在 src/calc.py 增加 sub 并补测试。",
        "- `src/calc.py`\n- `tests/test_calc.py`", "新增纯函数 sub，并补测试用例。",
        "不改 README、不改基线、不引入依赖。", block))
    for name, text in (("design.md", DESIGN), ("implement.md", IMPLEMENT)):
        with open(project.path(directory, name), "w", encoding="utf-8") as handle:
            handle.write(text)
    approved = H.approve(project, task_id, quote="批准复杂分级与设计",
                         extra_args=("--complexity", "complex"))
    H.expect_equal(approved.fact("complexity"), "complex", "复杂任务分级")
    project.wf("task-start", "--task", task_id)
    with open(project.path("tests", "test_calc.py"), "w", encoding="utf-8") as handle:
        handle.write(TEST_WITH_SUB)
    red = project.wf("task-check", "--task", task_id, "--run-verification", "v1")
    H.expect_equal((red.fact("run") or {}).get("status"), "failed", "复杂任务红运行")
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_WITH_SUB)

    valid_evidence = {"assertion": "sub 未实现时 unittest 失败",
                      "red_command_ref": "v1", "red_reason": "行为缺失导致验证失败",
                      "green_command_ref": "v1",
                      "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                     "可无人执行": "是"}}

    def write_notes(name, *, standard="omit", requirement="omit", tdd="omit",
                    wrong_anchor=False):
        rel = f".wf/.runtime/drafts/{task_id}/{name}.json"
        project.wf("task-check", "--task", task_id, "--review-notes-draft",
                   "--out", rel, "--force")
        path = Path(project.path(rel))
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ("standard", "requirement", "tdd_evidence"):
            data.pop(key, None)
        if standard == "valid":
            data["standard"] = {"conclusion": "pass", "basis": "规范条款核对通过"}
        elif standard == "invalid":
            data["standard"] = {"conclusion": "pass", "basis": "TODO（依据）"}
        if requirement == "valid":
            data["requirement"] = {"conclusion": "pass", "basis": "验收 a1 已满足"}
        if tdd == "valid":
            data["tdd_evidence"] = [valid_evidence]
        if wrong_anchor:
            data["check_anchor"] = "sha256:" + "0" * 64
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return rel

    def check_record():
        view = project.wf("status", "--task", task_id)
        target = (view.fact("task") or {}).get("directory")
        return json.loads(Path(project.path(target, "task.json")).read_text(encoding="utf-8"))

    missing = project.wf(
        "task-check", "--task", task_id, "--review-notes",
        write_notes("missing.json", standard="valid", requirement="valid"),
        expect="WF_CHECK_FAILED")
    H.expect_equal(missing.fact("tdd_evidence_status"), "required_missing",
                   "复杂任务缺少必需 TDD 证据仍阻断")
    anchor_mismatch = project.wf(
        "task-check", "--task", task_id, "--review-notes",
        write_notes("bad-anchor.json", standard="valid", requirement="valid",
                    tdd="valid", wrong_anchor=True),
        expect="WF_CHECK_FAILED")
    mismatch_problem = (anchor_mismatch.fact("review_notes_problem")
                        or anchor_mismatch.fact("internal_review") or {})
    H.check("check anchor" in (mismatch_problem.get("reason") or ""),
            f"共同锚点失配时 notes（含 TDD 证据）不采用：{anchor_mismatch.facts}")
    H.expect_equal(anchor_mismatch.fact("tdd_evidence_status"), "required_missing",
                   "共同锚点失配后必需 TDD 证据仍缺失并阻断")

    omitted = project.wf("task-check", "--task", task_id, "--review-notes",
                         write_notes("omit-axes.json", tdd="valid"))
    H.expect_equal(omitted.position.get("phase"), "finish",
                   "复杂任务省略双轴但 TDD 证据有效时 Check 通过")
    H.expect_equal(omitted.fact("review_notes_problem"), None,
                   "省略双轴不产生 review_notes_problem")
    H.expect_equal(omitted.fact("internal_review"), None,
                   "省略双轴不补造自审结论")
    omitted_check = check_record().get("check") or {}
    H.expect_equal((omitted_check.get("internal_review") or {}).get("mode"),
                   "not_required", "省略双轴记录 not_required")
    H.expect_equal(len(omitted_check.get("tdd_evidence") or []), 1,
                   "省略双轴时必需 TDD 证据仍写入 Check")

    valid = project.wf(
        "task-check", "--task", task_id, "--review-notes",
        write_notes("valid-axes.json", standard="valid", requirement="valid",
                    tdd="valid"))
    H.expect_equal(valid.position.get("phase"), "finish",
                   "复杂任务填写有效双轴且 TDD 证据有效时 Check 通过")
    H.expect_equal((valid.fact("internal_review") or {}).get("requirement", {})
                   .get("conclusion"), "pass", "有效双轴结论仍作为事实展示")
    H.expect_equal(len((check_record().get("check") or {}).get("tdd_evidence") or []), 1,
                   "填写有效双轴时 TDD 证据一并保留")

    bad_axis = project.wf(
        "task-check", "--task", task_id, "--review-notes",
        write_notes("bad-axis.json", standard="invalid", requirement="valid",
                    tdd="valid"))
    H.expect_equal(bad_axis.position.get("phase"), "finish",
                   "轴字段有问题但 TDD 证据有效时 Check 不阻断")
    H.check("placeholder"
            in json.dumps(bad_axis.fact("review_notes_problem") or {},
                          ensure_ascii=False),
            f"轴字段问题仍作 review_notes_problem 事实：{bad_axis.facts}")
    H.expect_equal(bad_axis.fact("internal_review"), None,
                   "有问题的双轴不冒充已采信结论")
    bad_check = check_record().get("check") or {}
    H.expect_equal((bad_check.get("internal_review") or {}).get("mode"),
                   "not_required", "轴问题记录 not_required")
    H.expect_equal(len(bad_check.get("tdd_evidence") or []), 1,
                   "轴字段问题不丢弃绑定有效的 TDD 证据")

    gate = project.wf("gate", "--task", task_id, "--due", "before_archive", expect=None)
    gate_steps = gate.fact("all") or gate.fact("steps") or []
    review_step = next((item for item in gate_steps
                        if isinstance(item, dict) and item.get("id") == "task.review-passed"),
                       None)
    H.check(review_step and review_step.get("status") == "missing",
            f"复杂任务外部审查要求仍保留：{review_step}")
    return "A3/A4：复杂任务双轴可选，省略/有效/轴问题均保留必需 TDD 证据；缺证据或锚点失配阻断，外部审查仍要求"


def a1_commit_context(env):
    """A1：提交保留真实符号分支、相对 include 签名配置与签名失败阻断语义。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "a1-commit-context")
    project.git("checkout", "-q", "-b", "feature-a1")
    marker = Path(project.path(".git", "hook-branch"))
    hook_body = (
        "#!/bin/sh\n"
        "branch=$(git symbolic-ref --short HEAD 2>/dev/null) || exit 1\n"
        "[ \"$branch\" = 'feature-a1' ] || exit 1\n"
        f"printf '%s\\n' \"$branch\" >> '{marker}'\n")
    for name in ("pre-commit", "commit-msg"):
        hook = Path(project.path(".git", "hooks", name))
        hook.write_text(hook_body, encoding="utf-8")
        os.chmod(hook, 0o755)
    task_id, _prd, decision = _l01_task(project, "A1 分支感知提交",
                                        CALC_OK + "\n# a1r-branch\n")
    archived = project.wf("archive", "--task", task_id, "--from-draft", decision,
                          "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(archived.code, "WF_OK", "分支感知 hook 下归档应成功")
    hook_branches = marker.read_text(encoding="utf-8").splitlines()
    H.check(len(hook_branches) >= 2 and set(hook_branches) == {"feature-a1"},
            f"pre-commit/commit-msg 必须看到真实符号分支：{hook_branches}")

    gpg = Path(project.path(".git", "fake-gpg"))
    signing = Path(project.path(".git", "signing.inc"))
    gitdir = os.path.realpath(project.path(".git"))
    with open(project.path(".git", "config"), "a", encoding="utf-8") as handle:
        handle.write(f'[includeIf "gitdir:{gitdir}"]\n\tpath = signing.inc\n')

    def configure_signing(exit_code):
        if exit_code:
            gpg.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        else:
            gpg.write_text(
                "#!/bin/sh\n"
                "cat >/dev/null\n"
                "cat <<'SIG'\n"
                "-----BEGIN PGP SIGNATURE-----\n"
                "\n"
                "ZmFrZS1zaWduYXR1cmU=\n"
                "-----END PGP SIGNATURE-----\n"
                "SIG\n"
                "printf '[GNUPG:] SIG_CREATED D 1 1 00 0 0 0\\n' >&2\n"
                "exit 0\n", encoding="utf-8")
        os.chmod(gpg, 0o755)
        signing.write_text(
            "[commit]\n\tgpgSign\n"
            f"[gpg]\n\tprogram = {gpg}\n"
            "[user]\n\tsigningKey = test-key\n", encoding="utf-8")

    configure_signing(1)
    task2, _prd2, decision2 = _l01_task(project, "A1 签名失败",
                                        CALC_OK + "\n# a1r-sign\n")
    before = project.git("rev-parse", "HEAD").stdout.strip()
    failed = project.wf("archive", "--task", task2, "--from-draft", decision2,
                        "--quote", "确认收工", "--source", "human:tester", expect=None)
    H.check(failed.code != "WF_OK", "签名失败时归档不得报告成功")
    H.expect_equal(project.git("rev-parse", "HEAD").stdout.strip(), before,
                   "签名失败时真实 HEAD 不前移")
    configure_signing(0)
    done = project.wf("archive", "--task", task2, "--from-draft", decision2,
                      "--quote", "确认收工", "--source", "human:tester")
    H.expect_equal(done.code, "WF_OK", "签名成功时归档应完成")
    record_commit = project.git("cat-file", "commit", "HEAD").stdout
    business_commit = project.git("cat-file", "commit", "HEAD^").stdout
    H.check("gpgsig" in record_commit and "ZmFrZS1zaWduYXR1cmU=" in record_commit,
            "签名成功时记录段实际提交必须带 gpgsig")
    H.check("gpgsig" in business_commit and "ZmFrZS1zaWduYXR1cmU=" in business_commit,
            "签名成功时业务段实际提交必须带 gpgsig")

    # GIT_CONFIG_GLOBAL 指定的本机配置也要按真实仓库上下文解析 includeIf。
    env_project = _bootstrap_ready_project(env, "a1-commit-env-global")
    env_gpg = Path(env_project.path(".git", "fake-gpg"))
    env_gpg.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    os.chmod(env_gpg, 0o755)
    env_signing = Path(env_project.path(".git", "signing.inc"))
    env_signing.write_text(
        "[commit]\n\tgpgSign = true\n"
        f"[gpg]\n\tprogram = {env_gpg}\n"
        "[user]\n\tsigningKey = test-key\n", encoding="utf-8")
    env_gitdir = os.path.realpath(env_project.path(".git"))
    custom_global = Path(env_project.path(".git", "custom-global.cfg"))
    custom_global.write_text(
        f'[includeIf "gitdir:{env_gitdir}"]\n\tpath = {env_signing}\n', encoding="utf-8")
    task3, _prd3, decision3 = _l01_task(env_project, "A1 环境选定全局配置",
                                        CALC_OK + "\n# a1r-env-global\n")
    before3 = env_project.git("rev-parse", "HEAD").stdout.strip()
    failed3 = env_project.wf(
        "archive", "--task", task3, "--from-draft", decision3,
        "--quote", "确认收工", "--source", "human:tester", expect=None,
        env={"GIT_CONFIG_GLOBAL": str(custom_global)})
    H.check(failed3.code != "WF_OK", "GIT_CONFIG_GLOBAL 指定配置下签名失败不得报告成功")
    H.expect_equal(env_project.git("rev-parse", "HEAD").stdout.strip(), before3,
                   "GIT_CONFIG_GLOBAL 指定配置下签名失败时真实 HEAD 不前移")

    # 项目 hook 必须看到调用方选定的 Git 配置（与原生 git commit 同口径）。
    hook_project = _bootstrap_ready_project(env, "a1-hook-env")
    hook_project.git("config", "--unset", "user.email")
    hook_project.git("config", "--unset", "user.name")
    hook_global = Path(hook_project.path(".git", "hook-global.cfg"))
    hook_global.write_text(
        "[user]\n"
        "\temail = hook@example.invalid\n"
        "\tname = Hook Env\n"
        "[wf]\n"
        "\tpolicy = from-global\n", encoding="utf-8")
    hook = Path(hook_project.path(".git", "hooks", "pre-commit"))
    hook.write_text(
        "#!/bin/sh\n"
        "email=$(git config --get user.email) || { echo missing-git-email >&2; exit 1; }\n"
        "policy=$(git config --get wf.policy) || { echo missing-git-policy >&2; exit 1; }\n"
        "[ \"$email\" = hook@example.invalid ] || { echo wrong-git-email >&2; exit 1; }\n"
        "[ \"$policy\" = from-global ] || { echo wrong-git-policy >&2; exit 1; }\n",
        encoding="utf-8")
    os.chmod(hook, 0o755)
    hook_env = {"GIT_CONFIG_GLOBAL": str(hook_global)}

    # 原生 Git 对照：同一配置与 hook 下普通提交成功，提交身份来自指定全局配置。
    with open(hook_project.path("native.txt"), "w", encoding="utf-8") as handle:
        handle.write("native hook env\n")
    hook_project.git("add", "--", "native.txt")
    native = hook_project.run_tool(
        ["git", "commit", "-qm", "native hook env", "--", "native.txt"], env=hook_env)
    H.expect_equal(native.returncode, 0, f"原生 git commit 在 hook 配置检查下应成功：{native.stderr}")
    H.expect_equal(hook_project.git("log", "-1", "--format=%ae").stdout.strip(),
                   "hook@example.invalid", "原生提交身份来自调用方选定的全局配置")

    task4, _prd4, decision4 = _l01_task(hook_project, "A1 hook 配置继承",
                                        CALC_OK + "\n# a1r-hook-env\n")
    with open(hook_project.path("user-staged.txt"), "w", encoding="utf-8") as handle:
        handle.write("user staged during hook\n")
    hook_project.git("add", "--", "user-staged.txt")
    before4 = hook_project.git("rev-parse", "HEAD").stdout.strip()
    archived4 = hook_project.wf(
        "archive", "--task", task4, "--from-draft", decision4,
        "--quote", "确认收工", "--source", "human:tester", expect=None, env=hook_env)
    H.expect_equal(archived4.code, "WF_OK",
                   f"hook 可见调用方配置时归档应成功：{archived4.facts}")
    H.check(hook_project.git("rev-parse", "HEAD").stdout.strip() != before4,
            "归档成功时真实 HEAD 前移")
    H.expect_equal(hook_project.git("log", "-2", "--format=%ae").stdout.splitlines(),
                   ["hook@example.invalid", "hook@example.invalid"],
                   "归档的业务段与记录段提交身份都与原生 Git 一致")
    H.expect_equal(hook_project.git("reflog", "-2", "--format=%gn").stdout.splitlines(),
                   ["Hook Env", "Hook Env"],
                   "真实引用 CAS 更新沿用调用方配置身份")
    H.expect_equal(hook_project.git("diff", "--cached", "--name-only").stdout.splitlines(),
                   ["user-staged.txt"], "归档提交不吞掉用户独立暂存")
    H.expect_equal(hook_project.git("show", ":user-staged.txt").stdout,
                   "user staged during hook\n", "用户暂存内容保持原样")
    return ("A1：保留真实分支/条件 include/无值布尔/环境全局配置与 hook 配置上下文；"
            "签名失败阻断、成功带签名")


def a4_run_gate_review(env):
    """A4：`gate --run --due before_archive` 的当前任务视图复用同一自审投影。"""
    from pathlib import Path

    project = _bootstrap_ready_project(env, "a4-run-gate")
    run_id = _create_run(project, "one-step", ONE_STEP_DEFINITION)
    task_id, directory = _advance_to_task(project, run_id)
    _step_prd(project, directory, "修复 add", "把 add 改成求和", ["src/calc.py"], [])
    H.approve(project, task_id, draft_name=f"approve-{task_id}.json")
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# a4 run gate\n")
    rel = f".wf/.runtime/drafts/{task_id}/fail.json"
    project.wf("task-check", "--task", task_id, "--review-notes-draft", "--out", rel)
    path = Path(project.path(rel))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["standard"] = {"conclusion": "pass", "basis": "规范核对通过"}
    data["requirement"] = {"conclusion": "fail", "basis": "实例步骤需求未满足"}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    checked = project.wf("task-check", "--task", task_id, "--review-notes", rel)
    H.expect_equal((checked.fact("internal_review") or {}).get("requirement", {})
                   .get("conclusion"), "fail", "实例任务 Check facts 展示 fail")
    gate = project.wf("gate", "--run", run_id, "--due", "before_archive", expect=None)
    H.expect_equal(((gate.fact("task_gate") or {}).get("internal_review") or {})
                   .get("requirement", {}).get("conclusion"), "fail",
                   "gate --run 的 task_gate 展示当前任务自审 fail")
    H.expect_equal((gate.fact("internal_review") or {}).get("requirement", {})
                   .get("conclusion"), "fail", "gate --run 顶层复用同一自审投影")
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("\n# stale review line\n")
    stale = project.wf("gate", "--run", run_id, "--due", "before_archive", expect=None)
    H.expect_equal(stale.fact("internal_review"), None,
                   "锚点漂移时 gate --run 顶层不投影旧自审")
    H.expect_equal((stale.fact("task_gate") or {}).get("internal_review"), None,
                   "锚点漂移时 gate --run task_gate 不投影旧自审")
    return "A4：gate --run 当前任务视图复用自审投影，锚点漂移同步隐藏"


def _next_command(result, label):
    """从回显 next 的 `...` 中取出下一步命令：验收按 next 导航，不硬编码内部入口。"""
    text = result.next or ""
    for segment in text.split("`"):
        if segment.strip().startswith("run create "):
            return shlex.split(segment.strip())
    H.fail(f"{label}：next 里没有可执行的 `run create ...` 命令，实际 next={text!r}")


def _materialize_next(tokens, replacements, label):
    out = []
    for token in tokens:
        token = replacements.get(token, token)
        if "<" in token and ">" in token:
            H.fail(f"{label}：next 仍有未填占位符 {token!r}：{tokens!r}")
        out.append(token)
    return out


def z01_verification_env_pythonpath(env):
    """Z01（A1）：调用者 PYTHONPATH 经 task-start/task-check 与 Python Git hook 原样保留。"""
    files = {
        "README.md": "# demo project\n",
        "src/calc.py": "def add(a, b):\n    return a + b\n",
        "tests/__init__.py": "",
        "tests/test_calc.py": (
            "import unittest\n\n"
            "from calc import add\n\n\n"
            "class AddTest(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(add(1, 2), 3)\n"
        ),
    }
    project = H.create_project(env.root, "z01", files=files, deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap", BOOTSTRAP_PRD)
    env_py = {"PYTHONPATH": "src"}
    import_probe = [sys.executable, "-c", "from calc import add; assert add(1, 2) == 3"]
    unittest_argv = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."]
    for argv in (import_probe, unittest_argv):
        direct = project.run_tool(argv, env=env_py)
        H.check(direct.returncode == 0,
                f"终端直接运行在 PYTHONPATH=src 下应成功：{argv!r} -> {direct.stderr[-300:]}")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "验证 PYTHONPATH 继承")
    task_id = created.fact("task_id")
    block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "calc 可导入且测试通过",
          "verification_ids": ["v-start", "v-check"]}],
        [
            {"id": "v-start", "invocation": {"kind": "argv", "argv": import_probe},
             "cwd": ".", "input_refs": [], "required": True, "consume_at": "start"},
            {"id": "v-check", "invocation": {"kind": "argv", "argv": unittest_argv},
             "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
        ],
    )
    prd = H.prd("验证 PYTHONPATH 继承", "wf 的验证子进程必须继承调用者 PYTHONPATH=src。",
                "- `src/calc.py`", "仅追加注释，不改行为。", "不改测试与基线。", block)
    H.write_prd(project, created, prd)
    H.approve(project, task_id, quote="批准验证方案")
    started = project.wf("task-start", "--task", task_id, env=env_py)
    H.expect_equal(started.code, "WF_OK", "task-start 在 PYTHONPATH=src 下的 code")
    with open(project.path("src", "calc.py"), "a", encoding="utf-8") as handle:
        handle.write("# z01：PYTHONPATH 继承\n")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "测试通过",
                         env=env_py)
    H.expect_equal(checked.position.get("phase"), "finish", "task-check 后的 phase")
    H.expect_equal((checked.fact("acceptance_results") or [{}])[0].get("conclusion"),
                   "passed", "验收结论")
    hook = project.path(".git", "hooks", "pre-commit")
    marker = project.path(".git", "wf-z01-hook-pythonpath.txt")
    os.makedirs(os.path.dirname(hook), exist_ok=True)
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write(
            f"#!{sys.executable}\n"
            "import os\n"
            "from calc import add\n"
            "assert add(1, 2) == 3\n"
            f"with open({marker!r}, 'w', encoding='utf-8') as stream:\n"
            "    stream.write(os.environ.get('PYTHONPATH', ''))\n"
        )
    os.chmod(hook, 0o755)
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel, env=env_py)
    path = project.fill_draft(draft.fact("written") or rel, "确认收工")
    archived = project.wf("archive", "--task", task_id, "--from-draft", path,
                          "--quote", "确认收工", "--source", "human:tester", env=env_py)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    H.check(os.path.isfile(marker), "Python Git hook 未执行（没有留下标记）")
    with open(marker, "r", encoding="utf-8") as handle:
        seen = handle.read()
    H.expect_equal(seen, "src", "Git hook 继承到的 PYTHONPATH")
    return "PYTHONPATH 经 task-start/task-check 与 Python Git hook 原样保留"


def z02_creation_draft_next_navigation(env):
    """Z02（A2）：从 creation-draft 开始，按回显 next 经 authorization-draft 正式创建。

    项目目录与草稿文件名都带空格：回显 next 里的路径必须可被 shell 解析为单个参数。
    """
    project = H.create_project(env.root, "z02 spaced", files=_bootstrap_files(),
                               deploy=env.deploy)
    _run_bootstrap_chain(project, "bootstrap", BOOTSTRAP_PRD)
    os.makedirs(project.path(".wf", "user-workflows"), exist_ok=True)
    with open(project.path(".wf", "user-workflows", f"{DEFINITION_ID}.md"), "w",
              encoding="utf-8") as handle:
        handle.write(DEFINITION)
    validated = project.wf("definition", "validate", "--id", DEFINITION_ID)
    H.check("--creation-draft" in (validated.next or ""),
            f"definition validate 的下一步应指向 --creation-draft，实际 {validated.next!r}")
    creation_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-creation draft.json"
    created = project.wf("run", "create", "--creation-draft", "--id", DEFINITION_ID,
                         "--out", creation_rel)
    creation_path = created.fact("written") or creation_rel
    H.check(os.path.isfile(project.path(creation_path) if not os.path.isabs(creation_path)
                           else creation_path), "创建输入骨架未落盘")
    creation_next = _next_command(created, "creation-draft")
    H.check("--authorization-draft" in creation_next,
            f"creation-draft 的 next 应指向 --authorization-draft，实际 {creation_next!r}")
    auth_rel = f".wf/.runtime/drafts/run/{DEFINITION_ID}-authorization draft.json"
    creation_next = _materialize_next(creation_next, {"<授权文件>": auth_rel},
                                      "creation-draft")
    auth_draft = project.wf(*creation_next)
    auth_written = auth_draft.fact("written")
    H.check(auth_written, f"authorization-draft 未回显 written：{auth_draft.text()[:500]}")
    project.fill_draft(auth_written, "确认按这组版本、输入与适用性创建实例")
    auth_next = _next_command(auth_draft, "authorization-draft")
    H.check("--authorization" in auth_next,
            f"authorization-draft 的 next 应带 --authorization，实际 {auth_next!r}")
    auth_next = _materialize_next(auth_next, {"<授权文件>": auth_written},
                                  "authorization-draft")
    created_run = project.wf(*auth_next)
    run_id = created_run.fact("run_id") or (created_run.fact("run") or {}).get("id")
    H.check(run_id, f"按回显 next 正式创建未回显实例 id：{created_run.text()[:600]}")
    return "creation-draft → authorization-draft → run create 按回显 next 走通"


# --------------------------------------------------- 2027-01-01 A3/A4/A5 有限修正


def w01_effective_config_drift_navigation(env):
    """A3：基线/配置偏离批准摘要时普通任务全停，status/ready 指向可执行恢复路线。"""
    project = _bootstrap_ready_project(env, "w01")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "漂移前建的任务")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# w01 delivered\n")

    # 批准之后直接改基线：普通任务被拒，且出口/导航必须可执行
    baseline_path = project.path(".wf", "baseline.md")
    with open(baseline_path, "a", encoding="utf-8") as handle:
        handle.write("\n<!-- drift: 未批准修改 -->\n")
    blocked = project.wf("task-check", "--task", task_id, expect=None)
    H.expect_equal(blocked.code, "WF_CAPABILITY_UNAVAILABLE",
                   f"W01：基线漂移后普通任务 Check 必须被拒：{blocked.text()[:600]}")
    H.check(".wf/baseline.md" in (blocked.fact("changed_after_approval") or []),
            f"W01：阻断事实必须点名被改动的基线：{blocked.facts}")
    exits = " ".join(str(item) for item in (blocked.fact("exits") or []))
    for label, text in (("出口", exits), ("next", blocked.next or "")):
        H.check(".wf/baseline.md" in text and "facts.approved" in text,
                f"W01 {label}：恢复路线必须点名被改文件与已批准摘要：{text}")
        H.check("git checkout -- .wf/baseline.md" not in text,
                f"W01 {label}：恢复路线不得建议取索引内容的 git checkout --：{text}")
        H.check("task-new --kind bootstrap --title <标题>" in text,
                f"W01 {label}：接入任务命令必须带必填 --title：{text}")
        H.check("task-approve --task <id> --decision" in text,
                f"W01 {label}：必须给出批准步骤（带对象与决定文件）：{text}")
        H.check("task-start --task <id>" in text,
                f"W01 {label}：必须给出开工步骤（带对象）：{text}")
        H.check("--files .wf/baseline.md,.wf/project-config.json --preview" in text,
                f"W01 {label}：baseline-apply 必须给出 --files 与 --preview：{text}")
        H.check("--files .wf/baseline.md,.wf/project-config.json --decision" in text,
                f"W01 {label}：baseline-apply 正式应用必须给出 --files 与 --decision：{text}")

    for label, args in (("status --task", ("status", "--task", task_id)),
                        ("status --short", ("status", "--task", task_id, "--short")),
                        ("status（无对象）", ("status",)),
                        ("ready", ("ready",))):
        view = project.wf(*args)
        H.check(bool(view.facts.get("effective_config")),
                f"W01 {label}：必须投影 effective_config 事实：{view.text()[:800]}")
        text = view.next or ""
        H.check(".wf/baseline.md" in text and "facts.approved" in text,
                f"W01 {label}：next 必须点名被改文件与已批准摘要：{text!r}")
        H.check("task-new --kind bootstrap --title <标题>" in text,
                f"W01 {label}：next 必须给出带 --title 的接入任务命令：{text!r}")
        H.check("baseline-apply --task <id> --files .wf/baseline.md,.wf/project-config.json "
                "--preview" in text,
                f"W01 {label}：next 必须给出可照抄的 baseline-apply 预览命令：{text!r}")
        H.check("task-check" not in text,
                f"W01 {label}：不得推荐会被拒的 task-check：{text!r}")

    # 新普通任务在漂移期间同样被拒（不推荐必被拒的 task-new）
    new_ordinary = project.wf("task-new", "--kind", "ordinary", "--title", "漂移期新任务",
                              expect=None)
    H.expect_equal(new_ordinary.code, "WF_CAPABILITY_UNAVAILABLE",
                   f"W01：漂移期间普通任务创建必须被拒：{new_ordinary.text()[:600]}")

    # 路线 1：误改 → 只把被改文件恢复为已批准字节（用户把漂移暂存也不受影响：不取索引内容）
    project.git("add", "--", ".wf/baseline.md")
    H.check(bool(_index_entry(project, ".wf/baseline.md")),
            "W01：夹具必须让索引里有漂移后的暂存（索引≠已批准字节）")
    with open(baseline_path, "w", encoding="utf-8") as handle:
        handle.write(project.git("show", "HEAD:.wf/baseline.md").stdout)
    project.git("reset", "-q", "HEAD", "--", ".wf/baseline.md")
    view_after = project.wf("status", "--task", task_id)
    H.check(not view_after.facts.get("effective_config"),
            f"W01：恢复原字节后不得再报 effective_config 问题：{view_after.text()[:600]}")
    H.check("git checkout --" not in (view_after.next or ""),
            f"W01：恢复后 next 不得仍是恢复路线：{view_after.next!r}")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "基线恢复后重检")
    H.expect_equal(checked.code, "WF_OK", f"W01：恢复原字节后普通任务 Check 应可执行：{checked.text()[:600]}")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.code, "WF_OK", f"W01：恢复后归档应可完成：{archived.text()[:600]}")

    # 路线 2：保留修改 → bootstrap 任务重新批准后普通任务恢复
    with open(baseline_path, "a", encoding="utf-8") as handle:
        handle.write("\n<!-- drift-2: 需要保留的修改 -->\n")
    created2 = project.wf("task-new", "--kind", "ordinary", "--title", "漂移期普通任务",
                          expect=None)
    H.expect_equal(created2.code, "WF_CAPABILITY_UNAVAILABLE",
                   "W01：保留修改时普通任务仍被拒")
    recovery = project.wf("task-new", "--kind", "bootstrap", "--title", "重新批准基线")
    bootstrap_id = recovery.fact("task_id")
    H.check(bootstrap_id, f"W01：漂移期间必须能建 bootstrap 任务：{recovery.text()[:600]}")
    # 在途接入任务还在 Plan 且未批准：继续它，且必须先批准规划再开工
    plan_view = project.wf("status", "--task", task_id)
    plan_text = plan_view.next or ""
    H.check(f"--task {bootstrap_id}" in plan_text
            and "task-new --kind bootstrap" not in plan_text,
            f"W01：接入任务未批准时 next 必须继续它而不是新建：{plan_text!r}")
    H.check(f"task-approve --task {bootstrap_id}" in plan_text
            and f"task-start --task {bootstrap_id}" in plan_text,
            f"W01：接入任务未批准时 next 必须先批准规划再开工：{plan_text!r}")
    H.write_prd(project, recovery, BOOTSTRAP_PRD)
    H.approve(project, bootstrap_id, quote="批准重新接入基线")
    # 已批准、尚未开工：只差开工，不得再让 AI 去批准一次（会被拒）
    approved_view = project.wf("status", "--task", task_id)
    approved_text = approved_view.next or ""
    H.check(f"--task {bootstrap_id}" in approved_text
            and f"task-approve --task {bootstrap_id}" not in approved_text,
            f"W01：接入任务已批准未开工时 next 不得再要求批准：{approved_text!r}")
    H.check(f"task-start --task {bootstrap_id}" in approved_text,
            f"W01：接入任务已批准未开工时 next 必须给出开工命令：{approved_text!r}")
    project.wf("task-start", "--task", bootstrap_id)
    # 在途接入任务开工后再次偏离：导航必须继续它（新建会被 WF_TARGET_COLLISION 拒绝）
    with open(baseline_path, "a", encoding="utf-8") as handle:
        handle.write("\n<!-- drift-3: 接入任务开工后再改 -->\n")
    for label, args in (("status --task", ("status", "--task", task_id)),
                        ("ready", ("ready",))):
        view = project.wf(*args)
        text = view.next or ""
        H.check(f"--task {bootstrap_id}" in text,
                f"W01 {label}：已有在途接入任务时 next 必须带它的 id：{text!r}")
        H.check("task-new --kind bootstrap" not in text,
                f"W01 {label}：已有在途接入任务时不得再引导新建：{text!r}")
        H.check(f"task-approve --task {bootstrap_id}" not in text
                and f"task-start --task {bootstrap_id}" not in text,
                f"W01 {label}：接入任务已开工时 next 不得再列必被拒的批准/开工步骤：{text!r}")
        H.check("baseline-apply --task " + bootstrap_id in text,
                f"W01 {label}：next 必须给出继续该任务的 baseline-apply 命令：{text!r}")
    applied = H.baseline_apply(project, bootstrap_id, BASELINE_FILES)
    H.check("task-check" in (applied.next or ""),
            f"W01：bootstrap baseline-apply 后 next 应指向重检：{applied.next!r}")
    project.wf("task-check", "--task", bootstrap_id,
               "--self-review", "重新批准基线内容")
    H.archive(project, bootstrap_id)
    ordinary_again = project.wf("task-new", "--kind", "ordinary", "--title", "重新批准后的普通任务")
    ordinary_id = ordinary_again.fact("task_id")
    H.check(ordinary_id, f"W01：重新批准后普通任务应可创建：{ordinary_again.text()[:600]}")
    view_final = project.wf("status", "--task", ordinary_id)
    H.check(not view_final.facts.get("effective_config"),
            f"W01：重新批准后普通任务不再报有效配置问题：{view_final.text()[:600]}")
    return "W01：基线漂移时普通任务被拒、status/ready 指向可执行恢复路线，恢复原字节与重新批准两条路都可达"


MANUAL_PR_BLOCK = H.plan_block(
    ["src/calc.py"],
    [{"id": "a1", "statement": "实现与人工核对说明一致", "verification_ids": ["v1", "v2"]}],
    [{"id": "v1",
      "invocation": {"kind": "argv",
                     "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
     {"id": "v2",
      "invocation": {"kind": "manual", "criterion": "人对照 README 核对实现说明"},
      "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
     {"id": "v3",
      "invocation": {"kind": "manual", "criterion": "可选补充：人核对注释风格（未被引用、非必需）"},
      "cwd": ".", "input_refs": [], "required": False, "consume_at": "check"},
     {"id": "v4",
      "invocation": {"kind": "manual", "criterion": "可由 AI 给可核观察证据的验收项"},
      "cwd": ".", "input_refs": [], "required": True, "observation_allowed": True,
      "consume_at": "check"}],
)

MANUAL_PRD = H.prd(
    "带人工验收项的修复",
    "修复 `src/calc.py` 的求和实现；人工验收项由人确认。",
    "- `src/calc.py`",
    "只改一行实现；人工验收项在 Check 时由人给出答复。",
    "不改测试断言、不改 README。",
    MANUAL_PR_BLOCK,
)


def w02_manual_prepare_next(env):
    """A4：人工验收项待办时 prepare 的 next 指向人工验收决定入口，不说"可直接定稿"。"""
    project = _bootstrap_ready_project(env, "w02")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "人工验收项待办")
    task_id = created.fact("task_id")
    H.write_prd(project, created, MANUAL_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# w02 manual\n")
    prepared = project.wf("task-check", "--task", task_id, "--prepare")
    next_text = prepared.next or ""
    H.check("可直接定稿" not in next_text,
            f"W02：人工验收项待办时不得说可直接定稿：{next_text!r}")
    H.check(f"--task {task_id}" in next_text,
            f"W02：next 必须带 --task <id>：{next_text!r}")
    H.check("--decision-draft" in next_text and "--finalize" in next_text,
            f"W02：next 必须指向人工验收决定草稿与定稿入口：{next_text!r}")
    H.check("v2" in next_text, f"W02：next 必须点名待办的人工验收项：{next_text!r}")
    H.check("v4" in next_text, f"W02：next 必须点名待办的人工验收项 v4：{next_text!r}")
    H.check("observation_allowed" in next_text,
            f"W02：声明 observation_allowed 的项必须说明可给可核观察证据：{next_text!r}")
    H.check("v3" not in next_text,
            f"W02：可选且未被引用的 manual 项不是待办：{next_text!r}")
    H.expect_equal(prepared.fact("manual_deferred"), ["v2", "v4"],
                   f"W02：manual_deferred 必须与定稿判据一致（不含可选未引用项）：{prepared.facts}")
    H.expect_equal(prepared.fact("manual_observation_allowed"), ["v4"],
                   f"W02：manual_observation_allowed 必须列出可观察项：{prepared.facts}")
    # 照抄 next 的 --decision-draft 入口确实可执行
    draft_rel = f".wf/.runtime/drafts/{task_id}/decision.json"
    draft = project.wf("task-check", "--task", task_id, "--decision-draft", "--out", draft_rel)
    H.check(bool(draft.fact("written") or draft.fact("path")),
            f"W02：人工验收决定草稿必须可生成：{draft.text()[:600]}")

    # 人工验收与必需 TDD 证据并存：prepare 的 next 必须同时列出两个定稿前置，
    # 最终命令带齐 `--decision` 与 `--review-notes`（漏任一个都会被定稿判据阻断）。
    mixed_block = H.plan_block(
        ["src/calc.py"],
        [{"id": "a1", "statement": "实现与人工核对说明一致，并有红绿证据",
          "verification_ids": ["v1", "v2"], "requires_tdd_evidence": True}],
        [{"id": "v1",
          "invocation": {"kind": "argv",
                         "argv": ["python3", "-m", "unittest", "discover", "-s", "tests", "-t", "."]},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"},
         {"id": "v2",
          "invocation": {"kind": "manual", "criterion": "人对照 README 核对实现说明"},
          "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}])
    mixed_created = project.wf("task-new", "--kind", "ordinary", "--title", "人工验收与必需 TDD 证据并存")
    mixed_id = mixed_created.fact("task_id")
    H.write_prd(project, mixed_created, H.prd(
        "人工验收与必需 TDD 证据并存",
        "修复 `src/calc.py` 的求和实现；人工验收项由人确认，并要求红绿证据。",
        "- `src/calc.py`",
        "只改一行实现；人工验收项由人给出答复，红绿证据覆盖 v1。",
        "不改测试断言、不改 README。",
        mixed_block))
    H.approve(project, mixed_id)
    project.wf("task-start", "--task", mixed_id)
    mixed_prepared = project.wf("task-check", "--task", mixed_id, "--prepare")
    mixed_text = mixed_prepared.next or ""
    H.check("可直接定稿" not in mixed_text,
            f"W02 人工+TDD：不得说可直接定稿：{mixed_text!r}")
    H.check("--decision-draft" in mixed_text and "--review-notes-draft" in mixed_text,
            f"W02 人工+TDD：next 必须同时列出决定草稿与 notes 草稿入口：{mixed_text!r}")
    H.check(f"--task {mixed_id}" in mixed_text,
            f"W02 人工+TDD：next 必须带 --task <id>：{mixed_text!r}")
    H.check("--finalize --decision <文件> --review-notes <文件>" in mixed_text,
            f"W02 人工+TDD：定稿命令必须带齐决定与 notes 两个输入：{mixed_text!r}")
    H.expect_equal(mixed_prepared.fact("manual_deferred"), ["v2"],
                   f"W02 人工+TDD：待办人工项必须按定稿判据列出：{mixed_prepared.facts}")
    return ("W02：人工验收项待办时 next 指向决定草稿/决定入口，不误导为可直接定稿；"
            "与必需 TDD 证据并存时同时列出两个前置")


def q05_terminate_uses_post_commit_child_facts(env):
    """A2：首次 terminate 必须用提交后的子记录事实判完成。

    终止在提交父记录前收集 `children`；父记录提交期间真实 post-commit hook 可以改写
    已归档子任务的记录（V08 同类）。提交前快照说"子记录已闭合"，提交后其实出现缺口——
    拿旧快照判完成就会把有缺口的实例报成 WF_OK。
    """
    project = _bootstrap_ready_project(env, "q05")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    plan = _terminate_plan(project, run_id, [task_id])
    commit = _run_commit_decision(project, run_id, "终止记录组")
    hook = project.path(".git", "hooks", "post-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "if git log -1 --format=%s | grep -q '^wf: run terminate'; then\n"
                     f"  dir=$(ls -d .wf/tasks/archive/*/*{task_id}* | head -1)\n"
                     "  printf '\\n<!-- q05 post-commit child record edit -->\\n' >> \"$dir/prd.md\"\n"
                     "fi\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                           "--decision", commit, expect=None)
    finally:
        os.remove(hook)
    H.expect_equal(first.code, "WF_PERSISTENCE_FAILED",
                   f"Q05：父记录提交后子记录出现缺口时不得报 WF_OK：{first.text()[:800]}")
    H.expect_equal(first.fact("persisted"), False, "Q05：必须如实报告未完整持久化")
    H.expect_equal(first.fact("stage"), "terminate.child_record", "Q05：阶段事实")
    children = first.fact("children") or []
    H.check(any(isinstance(item, dict) and item.get("task") == task_id for item in children),
            f"Q05：回执必须点出提交后仍未闭合的子记录：{children}")
    H.check(f"--run {run_id}" in (first.next or ""),
            f"Q05：回执必须带对象参数：{first.next!r}")
    H.check(first.fact("parent_record_persisted") is True,
            f"Q05：父记录确实已入库，回执必须如实区分：{first.facts}")
    # 恢复被改写的子记录内容后重入：父记录已入库、子记录补齐，才可报完成。
    record_rel = _archived_record_rel(project, task_id)
    head_prd = project.git("show", f"HEAD:{record_rel}/prd.md").stdout
    with open(project.path(record_rel, "prd.md"), "w", encoding="utf-8") as handle:
        handle.write(head_prd)
    resumed = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                         "--decision", commit)
    H.expect_equal(resumed.fact("persisted"), True, "Q05：补齐子记录后重入必须完成")
    return "Q05：首次 terminate 按提交后的子记录事实判完成，提交后出现的子记录缺口不报成功"


def q06_record_resume_keeps_hook_disposition(env):
    """A1：归档**记录段**续做必须带上未补跑 post-commit 的处置事实。

    业务提交照常落地，记录提交也落地，但真实索引被别的 Git 操作占用（同步失败）；
    随后别的提交把 HEAD 前移：记录段续做只修索引、不补跑该 hook（它看到的不会是那个
    提交），回执必须如实报告并给人工出口。
    """
    project = _bootstrap_ready_project(env, "q06")
    created = project.wf("task-new", "--kind", "ordinary", "--title", "Q06 记录段续做")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BUGFIX_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    with open(project.path("src", "calc.py"), "w", encoding="utf-8") as handle:
        handle.write(CALC_OK + "\n# q06 delivered\n")
    checked = project.wf("task-check", "--task", task_id, "--self-review", "单行修正")
    H.expect_equal(checked.position.get("phase"), "finish", "Q06：Check 后进入 finish")
    rel = f".wf/.runtime/drafts/{task_id}/finish.json"
    draft = project.wf("archive", "--task", task_id, "--draft", "--out", rel)
    decision = project.fill_draft(draft.fact("written") or rel, "确认收工")
    # 真实 post-commit：记录它实际观察到的 HEAD。
    post_runs = project.path(".git", "post-commit-runs")
    post_commit = project.path(".git", "hooks", "post-commit")
    with open(post_commit, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho \"$(git rev-parse HEAD)\" >> \"" + post_runs + "\"\n")
    os.chmod(post_commit, 0o755)
    # 记录段提交前让别的 Git 操作占住真实索引：提交本身（临时索引 + CAS）照样落地，
    # 真实索引同步失败——待办必须记下该记录提交的真实 post-commit。
    index_lock = project.path(".git", "index.lock")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/' || exit 0\n"
                     f"printf 'held by another git process\\n' > \"{index_lock}\"\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("archive", "--task", task_id, "--from-draft", decision,
                           "--quote", "确认收工", "--source", "human:tester", expect=None)
    finally:
        _remove_hook(project, hook)
        if os.path.exists(index_lock):
            os.remove(index_lock)
    H.check(first.code != "WF_OK",
            f"Q06：真实索引同步失败不得报成功：{first.text()[:800]}")
    marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
    pending = marker.get("pending") if isinstance(marker, dict) else None
    item = next((entry for entry in (pending or [])
                 if isinstance(entry, dict) and entry.get("task") == task_id), None)
    H.check(item, f"Q06：记录段必须留下索引同步待办：{marker}")
    record_commit = item.get("head")
    H.check((item.get("post_commit") or {}).get("commit") == record_commit,
            f"Q06：待办必须记下该记录提交的 post-commit：{item}")
    observed = (open(post_runs, encoding="utf-8").read().splitlines()
                if os.path.exists(post_runs) else [])
    H.check(record_commit not in observed,
            f"Q06：准备：记录提交的 hook 不应已执行：{observed}")
    # 别的提交把 HEAD 前移（并行对象/用户自己的提交）。
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\n<!-- q06 unrelated commit -->\n")
    project.git("add", "--", "README.md")
    project.git("commit", "-qm", "q06 unrelated commit")
    later_head = project.git("rev-parse", "HEAD").stdout.strip()
    H.check(later_head != record_commit, "Q06：准备：HEAD 必须已前移到别的提交")
    # 记录段续做：只修索引、不补跑（HEAD 已不是该提交），回执必须带上这条事实与出口。
    resumed = project.wf("archive", "--task", task_id, expect=None)
    H.check(resumed.code == "WF_OK",
            f"Q06：记录段续做应修复索引并完成：{resumed.text()[:800]}")
    hooks = [entry for entry in (resumed.facts.get("post_commit_hooks") or [])
             if isinstance(entry, dict)]
    H.check(any(entry.get("skipped") is True and entry.get("commit") == record_commit
                for entry in hooks),
            f"Q06：记录段续做回执必须带未补跑 post-commit 的事实：{hooks}")
    H.check("未补跑" in (resumed.next or ""),
            f"Q06：记录段续做回执必须在 next 里给出人工出口：{resumed.next!r}")
    observed_after = (open(post_runs, encoding="utf-8").read().splitlines()
                      if os.path.exists(post_runs) else [])
    H.check(record_commit not in observed_after,
            f"Q06：HEAD 已前移时不得补跑该记录提交的 hook：{observed_after}")
    H.check(not os.path.exists(project.path(".wf/.runtime/index-sync-pending.json")),
            "Q06：记录段续做后索引待办必须清空")
    return "Q06：记录段续做只修索引、不补跑已过期的 post-commit，并在回执与 next 里如实交代"


def q07_paused_bootstrap_direct_check_resume_first(env):
    """A3/A4：暂停中的接入任务直接从 Check 入口进，必须与 status/ready 共用恢复前置。

    接入任务开工后暂停、尚未首次 `baseline-apply`：两个 Check 入口先命中基线前置，出口
    必须带 `task-resume --task <id>`（暂停是人的决定、框架不自动解除）且排在应用之前；
    单项验证的出口还必须回到 `--run-verification <id>`，不能把用户换成整轮 Check。
    """
    project = H.create_project(env.root, "q07", files=_bootstrap_files(), deploy=env.deploy)
    created = project.wf("task-new", "--kind", "bootstrap", "--title", "建立项目基线")
    task_id = created.fact("task_id")
    H.write_prd(project, created, BOOTSTRAP_PRD)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)
    project.wf("task-pause", "--task", task_id, "--reason", "跨会话暂停接入")
    full = project.wf("task-check", "--task", task_id, expect="WF_ACTION_INCOMPLETE",
                      allow=("WF_ACTION_INCOMPLETE",))
    full_text = "\n".join([full.next or ""] + [str(item) for item in (full.fact("exits") or [])])
    H.check(f"task-resume --task {task_id}" in full_text,
            f"Q07 整轮 Check：暂停中的接入任务必须先给恢复前置：{full_text}")
    H.check(f"baseline-apply --task {task_id} --files" in full_text,
            f"Q07 整轮 Check：基线应用命令必须带 --files：{full_text}")
    H.check(full_text.index(f"task-resume --task {task_id}")
            < full_text.index(f"baseline-apply --task {task_id}"),
            f"Q07 整轮 Check：恢复前置必须排在应用之前：{full_text}")
    prepared_first = project.wf("task-check", "--task", task_id, "--prepare",
                                expect="WF_ACTION_INCOMPLETE",
                                allow=("WF_ACTION_INCOMPLETE",))
    prep_text = "\n".join([prepared_first.next or ""]
                           + [str(item) for item in (prepared_first.fact("exits") or [])])
    H.check(f"task-check --task {task_id} --prepare" in prep_text,
            f"Q07 准备段：出口必须保留 `--prepare`（不能变成裸 Check 越过准备段）：{prep_text}")
    H.check(f"`task-check --task {task_id}`" not in prep_text,
            f"Q07 准备段：不得把 --prepare 换成无阶段参数的整轮 Check：{prep_text}")
    H.check(f"task-resume --task {task_id}" in prep_text,
            f"Q07 准备段：同样必须先给恢复前置：{prep_text}")
    single = project.wf("task-check", "--task", task_id, "--run-verification", "v1",
                        expect="WF_ACTION_INCOMPLETE", allow=("WF_ACTION_INCOMPLETE",))
    single_text = "\n".join([single.next or ""]
                             + [str(item) for item in (single.fact("exits") or [])])
    H.check(f"task-resume --task {task_id}" in single_text,
            f"Q07 单项验证：同样必须先给恢复前置：{single_text}")
    H.check(f"task-check --task {task_id} --run-verification v1" in single_text,
            f"Q07 单项验证：出口必须回到用户原本的 --run-verification 入口：{single_text}")
    H.check(f"`task-check --task {task_id}`" not in single_text,
            f"Q07 单项验证：不得把单项验证换成整轮 Check：{single_text}")
    # 恢复后按原入口继续：基线批准后单项验证真的能跑。
    project.wf("task-resume", "--task", task_id)
    _materialize_bootstrap(project)
    H.baseline_apply(project, task_id, BASELINE_FILES)
    ran = project.wf("task-check", "--task", task_id, "--run-verification", "v1")
    H.check(bool(ran.fact("run") or ran.fact("verification_id") or ran.code == "WF_OK"),
            f"Q07：基线生效后单项验证应可执行：{ran.text()[:600]}")
    return "Q07：暂停接入任务从直接 Check 入口进也先回显恢复前置，单项验证回到原入口"


def q08_run_reentry_does_not_bypass_index_hook_pending(env):
    """A1：结案重入不得绕过仍存在的索引/hook 待办。

    结案提交已落地、真实索引同步失败（该提交的真实 post-commit 尚未执行）；用户自行把
    记录路径暂存成与 HEAD 一致后再重入结案：完成判定必须看见待办，走原续做路径修索引并
    交代 hook，不能直接回 WF_OK 把待办留在那里。
    """
    project = _bootstrap_ready_project(env, "q08")
    run_id = _create_instance(project)
    _task_id, decision, _records = _complete_single_step_run(project, run_id)
    post_runs = project.path(".git", "post-commit-runs")
    post_commit = project.path(".git", "hooks", "post-commit")
    with open(post_commit, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho \"$(git rev-parse HEAD)\" >> \"" + post_runs + "\"\n")
    os.chmod(post_commit, 0o755)
    index_lock = project.path(".git", "index.lock")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -q '^\\.wf/workflow-runs/' || exit 0\n"
                     f"printf 'held by another git process\\n' > \"{index_lock}\"\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("run", "finish", "--run", run_id, "--decision", decision,
                           expect=None)
    finally:
        _remove_hook(project, hook)
        if os.path.exists(index_lock):
            os.remove(index_lock)
    H.check(first.code != "WF_OK",
            f"Q08：真实索引同步失败不得报成功：{first.text()[:800]}")
    marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
    pending = [item for item in (marker.get("pending") or [])
               if isinstance(item, dict) and item.get("task") == run_id]
    H.check(pending, f"Q08：实例必须留下索引同步待办：{marker}")
    closing_commit = pending[0].get("head")
    H.check((pending[0].get("post_commit") or {}).get("commit") == closing_commit,
            f"Q08：待办必须记下该结案提交的 post-commit：{pending[0]}")
    observed = (open(post_runs, encoding="utf-8").read().splitlines()
                if os.path.exists(post_runs) else [])
    H.check(closing_commit not in observed,
            f"Q08：准备：该结案提交的真实 post-commit 不应已执行：{observed}")
    # 用户自行把记录路径暂存成与 HEAD 一致（待办仍在），再重入结案。
    record_paths = [str(item) for item in (pending[0].get("paths") or []) if str(item)]
    H.check(record_paths, f"Q08：待办必须列出未同步的记录路径：{pending[0]}")
    project.git("add", "-A", "--", *record_paths)
    H.check(not _porcelain(project, *record_paths),
            f"Q08：准备：记录路径的暂存必须已与 HEAD 一致：{_porcelain(project, *record_paths)}")
    resumed = project.wf("run", "finish", "--run", run_id, expect=None)
    H.check(resumed.code == "WF_OK",
            f"Q08：重入必须修复待办并收口：{resumed.text()[:800]}")
    H.check(not os.path.exists(project.path(".wf/.runtime/index-sync-pending.json")),
            "Q08：重入必须把待办真正修掉（不得绕过完成判定）")
    observed_after = (open(post_runs, encoding="utf-8").read().splitlines()
                      if os.path.exists(post_runs) else [])
    H.check(closing_commit in observed_after,
            f"Q08：该结案提交的真实 post-commit 必须被执行：{observed_after}")
    return "Q08：结案重入看见索引/hook 待办并走原续做路径收口，不直接报完成"


def q09_terminate_keeps_child_hook_disposition(env):
    """A1：首次 terminate 必须保留本轮子记录恢复里的 hook 处置。

    子任务放弃记录提交已落地、真实索引同步失败（hook 未执行），另一提交把 HEAD 前移；
    随后终止父实例：子记录续做只修索引、不补跑该 hook，回执必须把这条处置留在
    `post_commit_hooks`/`children_recovery` 与 `next` 里——不能因为"子记录随后已闭合"
    就从回执消失。
    """
    project = _bootstrap_ready_project(env, "q09")
    run_id = _create_instance(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    plan = _terminate_plan(project, run_id, [task_id])
    commit = _run_commit_decision(project, run_id, "终止记录组")
    post_runs = project.path(".git", "post-commit-runs")
    post_commit = project.path(".git", "hooks", "post-commit")
    with open(post_commit, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\necho \"$(git rev-parse HEAD)\" >> \"" + post_runs + "\"\n")
    os.chmod(post_commit, 0o755)
    index_lock = project.path(".git", "index.lock")
    hook = project.path(".git", "hooks", "pre-commit")
    with open(hook, "w", encoding="utf-8") as handle:
        handle.write("#!/bin/sh\n"
                     "git diff --cached --name-only | grep -q '^\\.wf/tasks/archive/' || exit 0\n"
                     f"printf 'held by another git process\\n' > \"{index_lock}\"\n"
                     "exit 0\n")
    os.chmod(hook, 0o755)
    try:
        first = project.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
    finally:
        _remove_hook(project, hook)
        if os.path.exists(index_lock):
            os.remove(index_lock)
    H.check(first.code != "WF_OK",
            f"Q09：子记录索引同步失败时首次终止不得报成功：{first.text()[:800]}")
    marker = _read_json(project, ".wf/.runtime/index-sync-pending.json")
    pending = [item for item in (marker.get("pending") or [])
               if isinstance(item, dict) and item.get("task") == task_id]
    H.check(pending, f"Q09：子任务的记录提交必须留下索引同步待办：{marker}")
    child_commit = pending[0].get("head")
    H.check((pending[0].get("post_commit") or {}).get("commit") == child_commit,
            f"Q09：待办必须记下该子记录提交的 post-commit：{pending[0]}")
    observed = (open(post_runs, encoding="utf-8").read().splitlines()
                if os.path.exists(post_runs) else [])
    H.check(child_commit not in observed,
            f"Q09：准备：子记录提交的 hook 不应已执行：{observed}")
    # 另一提交把 HEAD 前移。
    with open(project.path("README.md"), "a", encoding="utf-8") as handle:
        handle.write("\n<!-- q09 unrelated commit -->\n")
    project.git("add", "--", "README.md")
    project.git("commit", "-qm", "q09 unrelated commit")
    H.check(project.git("rev-parse", "HEAD").stdout.strip() != child_commit,
            "Q09：准备：HEAD 必须已前移到别的提交")
    second = project.wf("run", "terminate", "--run", run_id, "--plan", plan,
                        "--decision", commit, expect=None)
    H.check(second.code == "WF_OK",
            f"Q09：子记录补齐后终止应完成：{second.text()[:800]}")
    hooks = [entry for entry in (second.facts.get("post_commit_hooks") or [])
             if isinstance(entry, dict)]
    H.check(any(entry.get("skipped") is True and entry.get("commit") == child_commit
                for entry in hooks),
            f"Q09：终止回执必须保留子记录恢复里未补跑的 hook：{hooks}")
    H.check("未补跑" in (second.next or ""),
            f"Q09：终止回执的 next 必须给出人工出口：{second.next!r}")
    H.check(second.facts.get("children_recovery"),
            f"Q09：终止回执必须保留本轮实际执行的子记录恢复：{second.facts.get('children_recovery')}")
    observed_after = (open(post_runs, encoding="utf-8").read().splitlines()
                      if os.path.exists(post_runs) else [])
    H.check(child_commit not in observed_after,
            f"Q09：HEAD 已前移时不得补跑该子记录提交的 hook：{observed_after}")
    return "Q09：首次 terminate 在子记录恢复里跳过的 hook 处置随回执与 next 一起保留"


def w03_rework_pause_next_matches_facts(env):
    """A5：task-rework 的暂停提示必须与最终 facts.paused 一致（四种路径）。"""
    project = _bootstrap_ready_project(env, "w03")

    def _task(title):
        created = project.wf("task-new", "--kind", "ordinary", "--title", title)
        task_id = created.fact("task_id")
        H.write_prd(project, created, BUGFIX_PRD)
        H.approve(project, task_id)
        project.wf("task-start", "--task", task_id)
        return task_id

    def _rework_decision(task_id, name):
        rel = f".wf/.runtime/drafts/{task_id}/{name}.json"
        draft = project.wf("task-rework", "--task", task_id, "--draft", "--out", rel,
                           "--pause")
        return project.fill_draft(draft.fact("written") or rel, "返工")

    # 1) 首次带 --pause
    task_id = _task("首次暂停返工")
    decision = _rework_decision(task_id, "first")
    first = project.wf("task-rework", "--task", task_id, "--decision", decision, "--pause")
    H.check(first.fact("paused") is True, f"W03 首次：facts.paused 必须为 true：{first.facts}")
    H.check("已按 --pause 暂停" in (first.next or ""),
            f"W03 首次：提示应说明本次已暂停：{first.next!r}")
    # 2) 重复带 --pause：复用原返工任务，提示不得说未暂停
    again = project.wf("task-rework", "--task", task_id, "--decision", decision, "--pause")
    H.check(again.fact("paused") is True, f"W03 重复：facts.paused 必须为 true：{again.facts}")
    H.check(again.fact("resumed") is True, f"W03 重复：应复用原返工任务：{again.facts}")
    H.check("未暂停" not in (again.next or ""),
            f"W03 重复：已暂停不得说成未暂停：{again.next!r}")
    H.check("已暂停" in (again.next or ""),
            f"W03 重复：提示必须说明原任务已暂停：{again.next!r}")

    # 3) 原任务已经暂停（不带 --pause 的重入）
    task_id2 = _task("原任务已暂停")
    project.wf("task-pause", "--task", task_id2, "--reason", "人先暂停")
    decision2 = _rework_decision(task_id2, "paused")
    paused = project.wf("task-rework", "--task", task_id2, "--decision", decision2)
    H.check(paused.fact("paused") is True, f"W03 已暂停：facts.paused 必须为 true：{paused.facts}")
    H.check("未暂停" not in (paused.next or ""),
            f"W03 已暂停：不得把已暂停说成未暂停：{paused.next!r}")
    H.check("已暂停" in (paused.next or ""),
            f"W03 已暂停：提示必须说明原任务已暂停：{paused.next!r}")

    # 4) 不带 --pause 的正常路径：未暂停
    task_id3 = _task("正常返工不暂停")
    decision3 = _rework_decision(task_id3, "normal")
    normal = project.wf("task-rework", "--task", task_id3, "--decision", decision3)
    H.check(normal.fact("paused") is False, f"W03 正常：facts.paused 必须为 false：{normal.facts}")
    H.check("未暂停" in (normal.next or ""),
            f"W03 正常：提示应说明原任务未暂停：{normal.next!r}")
    return "W03：task-rework 四种暂停路径的提示都与 facts.paused 一致"


def q04_run_terminate_parent_record_gap(env):
    """A2/A4：首次 run terminate 的父记录组被阻断时不得报 WF_OK；误用 finish 的续做出口带对象参数。"""
    project = _bootstrap_ready_project(env, "q04")
    _write_source(project, DEFINITION)
    run_id = _create_instance_only(project)
    project.wf("run", "advance", "--run", run_id)
    task_id = _cursor_task_id(project, run_id)
    _instance_task_prd(project, task_id, "Q04 step", "补注释")
    H.approve(project, task_id, draft_name="approve.json")
    project.wf("task-start", "--task", task_id)
    plan = _terminate_plan(project, run_id, [task_id])
    # 定义快照三份身份不同（HEAD 无 / Index=v2 / WorkingTree=v1）：父记录组在提交前被阻断
    snapshot_rel = f".wf/workflow-runs/{run_id}/definition.md"
    snapshot_path = project.path(snapshot_rel)
    original_snapshot = open(snapshot_path, "rb").read()
    with open(snapshot_path, "w", encoding="utf-8") as handle:
        handle.write(original_snapshot.decode("utf-8") + "\n<!-- index-only -->\n")
    project.git("add", "--", snapshot_rel)
    with open(snapshot_path, "wb") as handle:
        handle.write(original_snapshot)
    failed = project.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
    H.check(failed.code != "WF_OK",
            f"Q04：父记录组阻断时 terminate 不得报 WF_OK：{failed.text()[:800]}")
    H.check(failed.tier != "pass" and failed.returncode != 0,
            f"Q04：失败回执不得是 pass 档/退出码 0：tier={failed.tier} rc={failed.returncode}")
    H.expect_equal(failed.fact("persisted"), False,
                   f"Q04：失败回执必须保留 persisted=false：{failed.facts}")
    conflicts = [item.get("path") for item in (failed.fact("index_conflicts") or [])
                 if isinstance(item, dict)]
    H.check(snapshot_rel in conflicts,
            f"Q04：必须报告记录组索引冲突：{failed.facts.get('index_conflicts')}")
    H.check("--run " + run_id in (failed.next or ""),
            f"Q04：续做出口必须带对象参数：{failed.next!r}")
    # 误用 run finish 续做异常终止中的实例：出口必须是可照抄的 run terminate --run <id>
    wrong = project.wf("run", "finish", "--run", run_id, expect=None)
    H.expect_equal(wrong.code, "WF_ACTION_INCOMPLETE",
                   f"Q04：终止中的实例误用 finish 必须拒绝：{wrong.text()[:800]}")
    H.check(f"run terminate --run {run_id}" in (wrong.next or ""),
            f"Q04：续做出口必须带对象参数：{wrong.next!r}")
    # 清理用户独立暂存后重入同一终止计划 → 完成且持久化
    project.git("reset", "-q", "HEAD", "--", snapshot_rel)
    done = project.wf("run", "terminate", "--run", run_id, "--plan", plan, expect=None)
    H.expect_equal(done.code, "WF_OK", f"Q04：清理暂存冲突后应可完成：{done.text()[:800]}")
    H.expect_equal(done.fact("persisted"), True, "Q04：完成后必须完整持久化")
    return "Q04：首次 terminate 父记录组阻断不报成功，续做出口带对象参数，清理冲突后完成"


REGISTRY = [
    H.Scenario("R5A", "R5：归档决定绑定已展示内容", archive_binds_shown_content),
    H.Scenario("R5J", "R5：收工和放弃的提交授权绑定内容", stop_and_abandon_bind_shown_content),
    H.Scenario("R5K", "R5：损坏项目配置的诊断与受控恢复", damaged_project_config_recovery),
    H.Scenario("R5T", "R5：项目解释器服从本机信任", local_executor_trust),
    H.Scenario("R5U", "R5：卸载保留原锁 inode", uninstall_keeps_lock),
    H.Scenario("R5D", "R5：旧形态略过决定不得结案", r5_legacy_skip_record),
    H.Scenario("R5G", "R5：规则周期和巡检只提示", r5_spec_advisory),
    H.Scenario("R5H", "R5：历史结案内容核验只在 inspect 展示",
               r5_inspect_historical_run_group),
    H.Scenario("R5I", "R5：未登记范围的结案提交来源证据不足",
               r5_run_scope_without_recorded_grants),
    H.Scenario("R5S", "R5：旧开工快照缺摘要时报告变化", r5_snapshot_requires_content_identity),
    H.Scenario("R5E", "R5：执行器失效可预览修复", r5_executor_recovery),
    H.Scenario("R5L", "R5：空锁重建及未知锁受控恢复", r5_lock_recovery),
    H.Scenario("S01", "新项目初始化", s01_new_project_init),
    H.Scenario("S02", "存量项目接入", s02_existing_project_adoption),
    H.Scenario("S03", "轻量 Bug 修复", s03_light_bugfix),
    H.Scenario("S04", "普通功能开发", s04_ordinary_feature),
    H.Scenario("S05", "复杂功能开发及审查", s05_complex_feature_and_review),
    H.Scenario("S06", "Check 失败后修复", s06_check_failure_then_fix),
    H.Scenario("S07", "blocking 修复和重新审查", s07_blocking_fix_and_rereview),
    H.Scenario("S09", "中断及跨会话恢复", s09_cross_session_resume),
    H.Scenario("S10", "执行期间扩大范围并重新批准", s10_scope_expansion_and_reauth),
    H.Scenario("S11", "无关未提交改动", s11_unrelated_uncommitted_change),
    H.Scenario("S12", "多会话并行独立任务", s12_parallel_independent_tasks),
    H.Scenario("S13", "暂停、放弃与恢复", s13_pause_resume_abandon),
    H.Scenario("S14", "spec 更新及知识回流", s14_spec_update_and_knowledge),
    H.Scenario("S16", "归档提交失败及安全重试", s16_archive_commit_failure_retry),
    H.Scenario("A01", "案例A：采纳后下一步指向收工", a01_post_pass_adoption),
    H.Scenario("B01", "案例B：迟到不可读报告只算未处置", b01_late_unreadable_report),
    H.Scenario("C01", "案例C：status 完整视图与 --short 一致", c01_status_views_agree),
    H.Scenario("D01", "案例D：status --run 可达", d01_status_run_entry),
    H.Scenario("S17", "收工处置改动与保留 WIP 恢复", s17_stop_with_wip_then_resume),
    H.Scenario("S18", "规则文件与提交授权同口径", s18_rule_file_delivery_consistency),
    H.Scenario("S19", "两段式 Check 与成果复用", s19_two_phase_check_and_reuse),
    H.Scenario("S20", "实例暂停/恢复/异常终止", s20_instance_pause_resume_terminate),
    H.Scenario("S15", "用户定义工作流实例", s15_instance_full_lifecycle),
    H.Scenario("S21", "直接验收项与 AI 观察证据", s21_direct_acceptance_observation),
    H.Scenario("S22", "记录段失败后内容变化可重新确认", s22_record_segment_reconfirm),
    H.Scenario("M01", "组合：声明输入变化使旧 Check 失效", m01_declared_input_change_invalidates_check),
    H.Scenario("M02", "组合：两段式 Check 与输入变化", m02_two_phase_input_change),
    H.Scenario("M03", "组合：非法/不适用输入引用在批准前被拒", m03_inapplicable_input_refs_are_rejected),
    H.Scenario("M04", "组合：采纳 × 两段式 Check", m04_adoption_with_two_phase_check),
    H.Scenario("M07", "组合：实例刚创建的状态查询与接续", m07_instance_just_created_status),
    H.Scenario("M09", "组合：实例子任务记录组待提交", m09_instance_task_record_pending),
    H.Scenario("M08", "组合：实例子任务 Check 失效的状态查询", m08_instance_task_check_stale),
    H.Scenario("M11", "组合：业务段/记录段先后失败的分阶段恢复", m11_staged_commit_failures),
    H.Scenario("M03B", "组合：实例 from=input 的解析与输入身份", m03b_instance_input_ref),
    H.Scenario("F01", "F01：前序步骤产物进入检查身份（与 from=project 等效）",
               f01_upstream_step_input_identity),
    H.Scenario("F02", "F02：不可解析的步骤/动作引用在批准前被拒",
               f02_unresolvable_source_refs_rejected),
    H.Scenario("F02B", "F02B：合法略过与实例产物来源（step_artifact）的输入身份",
               f02b_skipped_upstream_replacement),
    H.Scenario("F03", "F03：artifact_ref 输入按其引用结构解析",
               f03_artifact_ref_input_resolution),
    H.Scenario("F03B", "F03B：artifact_ref → step 的解析与输入身份",
               f03b_artifact_ref_to_step),
    H.Scenario("F04", "F04：放弃记录段失败后的恢复导航与实例处置",
               f04_abandon_record_failure_recovery),
    H.Scenario("F05", "F05：待提交记录组的公开发现与恢复",
               f05_pending_record_discovery),
    H.Scenario("M13", "组合：task-replan → 改 PRD → 重新批准 → 重新开工 → 归档",
               m13_task_replan_flow),
    H.Scenario("M18", "组合：审查在途 × 同内容复检 × 继续原轮 × 归档",
               m18_review_in_flight_recheck),
    H.Scenario("M19", "§七.6 完整多步骤业务工作流（输入/上游产物/审查/失败修正/采纳/归档）",
               m19_full_multi_step_workflow),
    H.Scenario("G01", "G01：run terminate 内部子任务记录失败后的父/子完成条件",
               g01_terminate_child_record_failure),
    H.Scenario("G03", "G03：manual 验证决定必须绑定声明输入",
               g03_manual_decision_input_binding),
    H.Scenario("G05", "G05：已归档任务不被推荐/预览为 task-replace",
               g05_archived_task_not_replace_candidate),
    H.Scenario("G06", "G06：历史不可核实与明确未提交必须区分",
               g06_shallow_history_not_false_pending),
    H.Scenario("H01", "H01：归档移动前中断后的合法续做",
               h01_archive_premove_interruption),
    H.Scenario("H03", "H03：异常终止失败后跨入口的一致完成结论",
               h03_terminate_failure_cross_entry),
    H.Scenario("H04", "H04：终态实例记录未闭合的跨会话发现",
               h04_terminal_instance_discovery),
    H.Scenario("H05", "H05：用户定义源的记录组持久化",
               h05_definition_source_persistence),
    H.Scenario("J02", "J02：正常结案不得清除用户原有暂存内容",
               j02_staged_definition_survives_finish),
    H.Scenario("J03", "J03：必需任务记录缺失时不得宣称完整完成",
               j03_missing_task_records_in_clone),
    H.Scenario("J04", "J04：归档任务不被实例暂停/恢复修改",
               j04_archived_task_not_modified_by_run_pause),
    H.Scenario("J05", "J05：后补授权在提交失败后保留",
               j05_grants_survive_second_failure),
    H.Scenario("J06", "J06：独立接续不反向影响已终止实例",
               j06_independent_continuation_keeps_instance_closed),
    H.Scenario("J07", "J07：异常终止的部分授权、部分提交与克隆发现",
               j07_abnormal_terminate_partial_authorization),
    H.Scenario("J08", "J08：记录组内容变化后旧授权不得续做",
               j08_record_content_identity),
    H.Scenario("K01A", "K01A：产物变化后仅凭 id 重入不得残缺结案",
               k01a_required_artifact_changed_after_failed_finish),
    H.Scenario("K01B", "K01B：原记录组授权不覆盖后来变化的必需产物",
               k01b_required_artifact_changed_before_authorization),
    H.Scenario("K01C", "K01C：已提交但内容不正确的必需产物不算已满足",
               k01c_required_artifact_committed_by_user),
    H.Scenario("K02", "K02：固定定义快照的内容身份（正常/缺失/替换/漂移/eol）",
               k02_fixed_snapshot_content_identity),
    H.Scenario("K03A", "K03A：HEAD/Index/工作树：已在 HEAD 满足且索引不同",
               k03a_head_index_worktree),
    H.Scenario("K03B", "K03B：HEAD/Index/工作树三份内容不同",
               k03b_three_distinct),
    H.Scenario("K03C", "K03C：HEAD 不存在、索引与工作树不同",
               k03c_untracked_head),
    H.Scenario("K03D", "K03D：索引已暂存删除、工作树仍有同名文件",
               k03d_staged_delete),
    H.Scenario("K03E", "K03E：没有独立暂存的正常提交",
               k03e_clean),
    H.Scenario("K03F", "K03F：另有无关已暂存文件的正常提交",
               k03f_unrelated_staged),
    H.Scenario("K04", "K04：结案责任快照的实际内容与可移植性",
               k04_closing_responsibility_snapshot),
    H.Scenario("L02", "L02：浅历史/压缩整合的来源证据分级与 done 不可改写",
               l02_shallow_history_provenance),
    H.Scenario("L03", "L03：只读查询不得持久化用户草稿",
               l03_readonly_does_not_persist_drafts),
    H.Scenario("N02", "N02：首次强制的固定日志恢复不依赖原参数",
               n02_fixed_forced_logs_survive_resume_without_context),
    H.Scenario("N05", "N05：保留真实 Git 身份与消息附加说明的来源读取",
               n05_commit_identity_preserved_and_committer_contract),
    H.Scenario("R04", "R04：归档日志证据跨阶段恢复不丢失不扩增",
               r04_fixed_check_log_evidence_survives_archive_recovery),
    H.Scenario("V01", "V01：归档重试仍核实动态有效性",
               v01_archive_retry_keeps_dynamic_validity),
    H.Scenario("V05", "V05：实例必需产物在重试之间缺失",
               v05_required_output_missing_between_retries),
    H.Scenario("V06", "V06：审批依据变化后同决定重试被拒",
               v06_approval_basis_change_rejected_on_retry),
    H.Scenario("V07", "V07：业务段已落地只补记录段",
               v07_business_landed_only_record_remains),
    H.Scenario("V08", "V08：记录提交后的工作树改写不报完整成功",
               v08_archive_record_post_commit_edit_not_success),
    H.Scenario("P01", "P01：双任务规范更新的起草依据与静默覆盖保护",
               p01_spec_update_draft_basis),
    H.Scenario("P02", "P02：局部规范失败可续做且不阻断任务生命周期",
               p02_spec_update_partial_recovery),
    H.Scenario("P03", "P03：维护状态短视图/完整视图/ready/gate 一致",
               p03_maintenance_short_view),
    H.Scenario("P05", "P05：Check 有效性与损坏命中规则一致",
               p05_check_validity_corrupt_rule),
    H.Scenario("P06", "P06：引用处置范围仅限当前变更规则",
               p06_reference_disposition_scope),
    H.Scenario("P07", "P07：五类规范操作部分失败后的续做矩阵",
               p07_spec_partial_failure_operation_matrix),
    H.Scenario("P08", "复杂审查不可用：人签豁免绑定 Check 后可收工",
               p08_review_unavailable_human_waiver),
    H.Scenario("R301", "R301：人签豁免首次使用合法完成且 verdict 保持 unavailable",
               r301_waiver_first_use),
    H.Scenario("R302", "R302：同对象原豁免幂等重试保持可用",
               r302_waiver_same_object_idempotent),
    H.Scenario("R303", "R303：代码变化重检后旧豁免失效，归档被拒",
               r303_old_waiver_invalid_after_recheck),
    H.Scenario("R304", "R304：对新 Check 重交旧豁免文件被拒",
               r304_resubmit_old_waiver_rejected),
    H.Scenario("R305", "R305：新 Check 获得新豁免后正常归档",
               r305_new_object_new_waiver),
    H.Scenario("R306", "R306：豁免不放行未关闭 blocking",
               r306_waiver_does_not_drop_blocking),
    H.Scenario("R307", "R307：同批三条新增第三项失败后原请求恢复",
               r307_batch_three_adds_recover),
    H.Scenario("R308", "R308：单变更双目标失败后逐目标恢复",
               r308_single_change_two_targets_recover),
    H.Scenario("R309", "R309：多个变更连续操作同一索引可恢复",
               r309_multi_changes_same_index),
    H.Scenario("R310", "R310：其他任务更新共享索引后受控合并恢复",
               r310_other_task_updates_shared_index),
    H.Scenario("R311", "R311：恢复时未知内容保留现场并拒绝覆盖",
               r311_unknown_content_not_overwritten),
    H.Scenario("R312", "R312：未完成/已变更规范拒绝错误 no-update",
               r312_no_update_during_pending),
    H.Scenario("R313", "R313：未完成规范时 Check/暂停/恢复可用且责任不丢失",
               r313_pending_allows_check_pause_resume),
    H.Scenario("R314", "R314：归档前仍有局部恢复计划不误报可完成",
               r314_archive_draft_pending_not_complete),
    H.Scenario("R315", "R315：人工处置后正常归档且任务与 Git 一致",
               r315_human_disposition_then_archive),
    H.Scenario("R316", "R316：暂停任务操作 Check 正确分类",
               r316_paused_task_check_classification),
    H.Scenario("R317", "R317：未知配置键拼写错误可见警告与生效默认值",
               r317_unknown_config_key_warning),
    H.Scenario("R318", "R318：两个独立任务正常并行不产生不必要等待",
               r318_independent_tasks_parallel),
    H.Scenario("R319", "R319：0.0.87 项目升级后任务正常接续",
               r319_upgrade_from_087_continues),
    H.Scenario("R320", "R320：跨文件开发与用户独立暂存均保持",
               r320_cross_file_dev_and_user_staging),
    H.Scenario("R323", "R323：两独立规则更新共享索引缺项可见且可显式一起提交",
               r323_two_independent_rule_updates_resolve_shared_index),
    H.Scenario("R324", "R324：业务已落地只剩记录段时不受后续共享索引引用影响",
               r324_landed_business_record_retry_ignores_new_shared_refs),
    H.Scenario("R325", "R325：业务已落地只剩记录段时不受新增待交付路径阻断",
               r325_record_only_retry_ignores_new_pending_paths),
    H.Scenario("R326", "R326：首次归档提交后核验不把未接手的旧改动当漏交付",
               r326_first_archive_excludes_preexisting_unchanged_path),
    H.Scenario("R327", "R327：stop 提交共享索引时检查悬空 spec 引用",
               r327_stop_commit_checks_shared_structure_refs),
    H.Scenario("R328", "R328：放弃提交共享索引时检查悬空 spec 引用",
               r328_abandon_commit_checks_shared_structure_refs),
    H.Scenario("R329", "R329：实例终止预览与写 closing 前复用子任务共享引用预检",
               r329_run_terminate_preflight_shared_refs),
    H.Scenario("R330", "R330：规则删除只提交部分文件时检查旧索引链接悬空",
               r330_deleted_rule_partial_commit_keeps_index_dangling_check),
    H.Scenario("G08", "G08：旁系损坏任务记录隔离（共享索引两类）",
               g08_corrupt_peer_task_record_isolation),
    H.Scenario("G09", "G09：开工验证输入内容身份（锁外变化拒绝旧绿）",
               g09_start_verification_input_identity),
    H.Scenario("G10", "G10：无关保留 WIP 的诊断语义与相交阻断",
               g10_unrelated_retained_wip_diagnostic),
    H.Scenario("U01", "U01：放弃决定绑定当前任务对象（F01）",
               u01_abandon_decision_object_binding),
    H.Scenario("U02", "U02：放弃逐路径去向与 authorization 一致（F02）",
               u02_abandon_disposition_consistency),
    H.Scenario("U03", "U03：放弃授权缺口在首个提交前拒绝并可补齐（F03）",
               u03_abandon_authorization_preflight),
    H.Scenario("U04", "U04：直接放弃与实例终止内容绑定一致（F04）",
               u04_abandon_content_binding_consistency),
    H.Scenario("U05", "U05：实例终止内联决定遵守同一人签契约（F05）",
               u05_inline_decision_contract),
    H.Scenario("U06", "U06：失败后重检使旧归档决定失效（F06）",
               u06_old_decision_after_recheck),
    H.Scenario("U07", "U07：已落地业务从持久化事实恢复且不需草稿（F07）",
               u07_landed_business_record_recovery),
    H.Scenario("U08", "U08：Check 日志忽略环境与恢复固定集合（F08）",
               u08_check_log_ignore_recovery),
    H.Scenario("U09", "U09：帮助/文档/示例与执行入口一致（F09）",
               u09_help_and_docs_consistency),
    H.Scenario("W02", "W02：确认提交集合逐路径结论（消失/变化/已落地/新增）",
               w02_confirmed_commit_set_is_complete),
    H.Scenario("W03", "W03：决定以结构化对象绑定（多对象自然语言被拒）",
               w03_decision_object_is_structured),
    H.Scenario("W04", "W04：run finish 只接受能解释本次结案的决定",
               w04_run_finish_decision_scope),
    H.Scenario("W05", "W05：父实例记录组与子任务业务授权作用域分开",
               w05_terminate_scope_split),
    H.Scenario("W06", "W06：archive 恢复人确认的完整提交集合",
               w06_archive_confirmed_set),
    H.Scenario("W07", "W07：审查报告修订历史幂等保留",
               w07_review_revision_history),
    H.Scenario("W09", "W09：实例生成子任务复用 task-new 的自举前置",
               w09_instance_task_generation_uses_creation_gate),
    H.Scenario("W10", "W10：run terminate 重试保留父通道范围限制",
               w10_terminate_retry_keeps_parent_range),
    H.Scenario("W11", "W11：终止计划只接受一条处置决定（多余 commit 条目拒绝）",
               w11_terminate_rejects_extra_plan_entries),
    H.Scenario("N03", "N03：stop/task-abandon 越权候选被拒且 HEAD 不前移，恢复原字节后同一决定完成",
               n03_stop_and_abandon_commit_scope),
    H.Scenario("N04", "N04：run finish 越权候选被拒且 HEAD 不前移，恢复原字节后完成",
               n04_run_finish_commit_scope),
    H.Scenario("R01", "R01：归档内容被改写后重入被拒，接受新内容需重检与新草稿",
               r01_archive_changed_content_accept_or_restore),
    H.Scenario("R02", "R02：归档夹带未授权路径在候选树核验被拒，恢复原字节后完成",
               r02_archive_extra_accept_by_human_attribution),
    H.Scenario("L01", "L01：归档记录段候选被拒且 HEAD 不前移，恢复固定内容后续做收口",
               l01_archive_record_commit_scope),
    H.Scenario("X01", "X01：run terminate 越权候选被拒且 HEAD 不前移，恢复后同一计划完成",
               x01_run_terminate_commit_scope),
    H.Scenario("X02", "X02：task-abandon 记录段候选被拒且 HEAD 不前移，恢复后完成",
               x02_abandon_record_commit_scope),
    H.Scenario("J01", "J01：记录组提交失败后定义源漂移不被旧授权提交",
               j01_drifted_definition_after_failed_finish),
    H.Scenario("X03", "X03：记录段 task.json 改写/夹带在候选树核验被拒，恢复后收口",
               x03_task_record_identity_and_message),
    H.Scenario("X04", "X04：实例记录改写/夹带在候选树核验被拒，恢复后收口",
               x04_run_record_identity_and_message),
    H.Scenario("X05", "X05：归档固定成员缺失后报不可核实并拒绝完成",
               x05_archive_fixed_member_missing),
    H.Scenario("X06", "X06：最小复核协议字段与空输入契约一致",
               x06_minimal_main_review_contract),
    H.Scenario("X07", "X07：hook 期间新增的用户独立暂存不被覆盖",
               x07_concurrent_staging_during_hook),
    H.Scenario("X08", "X08：archive 锁忙时任务记录零写入",
               x08_archive_lock_busy_no_write),
    H.Scenario("X09", "X09：stop/abandon 改写后按原操作重新确认收口",
               x09_stop_abandon_accept_formatting),
    H.Scenario("X10", "X10：并发 index.lock 失败后只修复框架记录路径",
               x10_concurrent_index_lock_recovery),
    H.Scenario("X11", "X11：越权与索引锁同时存在时在核验段被拒，不产生索引待办且用户暂存保留",
               x11_combined_violation_and_index_lock),
    H.Scenario("X12", "X12：实例结案索引同步失败后重入修复且不重复提交",
               x12_run_closing_index_lock_recovery),
    H.Scenario("X13", "X13：任务 A 的索引待办不阻断无交集的任务 B",
               x13_pending_index_unrelated_task_commit),
    H.Scenario("X14", "X14：同一索引锁下两个任务的同步待办都保留并分别修复",
               x14_two_pending_index_sync_failures),
    H.Scenario("X15", "X15：实例续做与任务归档并行时共享待办不互相覆盖",
               x15_run_recovery_parallel_task_pending),
    H.Scenario("X16", "X16：首次归档与失败续做不覆盖并发写入的用户暂存",
               x16_index_compare_write_race),
    H.Scenario("X17", "X17：原业务提交被回退后不得正常归档",
               x17_rolled_back_business_commit_not_complete),
    H.Scenario("X18", "X18：业务提交后进程中断仍能恢复落地事实",
               x18_crash_before_plan_commit_write),
    H.Scenario("Y01", "Y01：普通任务归档后 squash/普通合并按来源分级且不误判越权",
               y01_task_archive_squash_provenance),
    H.Scenario("Y02", "Y02：收窄材料 + adopt=all 最小复核可通过，blocking 仍阻断",
               y02_narrowed_review_main_adopt_all),
    H.Scenario("Y03", "Y03：归档数增长不使日常入口回查历史，持久化违规仍可发现",
               y03_archive_count_daily_git_calls),
    H.Scenario("Y04", "Y04：autosquash 重写记录提交只报来源证据不足，不误判越权",
               y04_autosquash_provenance_boundary),
    H.Scenario("Y05", "Y05：记录段候选被拒无坏提交/事实提交，未闭合记录组可发现，恢复后收口",
               y05_record_violation_durable),
    H.Scenario("Y06", "Y06：不绕过项目提交规则、不产生事实提交，记录段候选被拒后可恢复",
               y06_record_violation_fact_hook_rejected),
    H.Scenario("Y07", "Y07：历史里的记录提交差异只报来源证据不足，跨整合保持同一结论",
               y07_record_violation_survives_history_rewrite),
    H.Scenario("Y08", "Y08：历史整合后主记录改写仍按固定摘要阻断",
               y08_squash_main_record_tamper_blocked),
    H.Scenario("Y09", "Y09：记录段候选被拒后完成归档，squash 历史不复活违规",
               y09_disposed_record_violation_survives_squash),
    H.Scenario("Y10", "Y10：归档主记录缺内容摘要时不得判已持久化",
               y10_archived_record_missing_digest_blocked),
    H.Scenario("Y11", "Y11：放弃记录段候选被拒后完成，squash 历史不复活违规",
               y11_abandon_disposed_violation_survives_squash),
    H.Scenario("Y12", "Y12：记录段候选夹带路径被拒且不产生事实提交，恢复后收口",
               y12_clearance_commit_extra_is_not_success),
    H.Scenario("Y13", "Y13：记录段候选被拒后重入只补记录组，用户独立暂存与业务提交边界不变",
               y13_clearance_index_sync_pending),
    H.Scenario("Y14", "Y14：项目提交消息规则拒绝记录提交时不绕过，修正规则后重入收口",
               y14_clearance_commit_rejected_not_complete),
    H.Scenario("Y15", "Y15：子任务记录组被拒时父实例不推进/不宣称完整，补齐后 run finish 收口",
               y15_parent_waits_child_clearance),
    H.Scenario("A4R", "A4：已采信自审结论在交接可见面展示，无效 notes 不冒充有效结论",
               a4_internal_review_visibility),
    H.Scenario("A3R", "A3：只选策略不阻断；必要验收逐项覆盖，独立证据齐备通过",
               a3_optional_tdd_evidence),
    H.Scenario("A3C", "A3：复杂任务省略自审仍读必需 TDD 证据，外部审查仍要求",
               a3_complex_review_optional),
    H.Scenario("A1R", "A1：保留真实分支/条件 include/无值布尔/环境全局配置与 hook 配置；签名失败阻断、成功带签名",
               a1_commit_context),
    H.Scenario("A4G", "A4：gate --run 当前任务视图复用自审投影，锚点漂移隐藏",
               a4_run_gate_review),
    H.Scenario("Z01", "A1：调用者 PYTHONPATH 经验证与 Git hook 原样保留",
               z01_verification_env_pythonpath),
    H.Scenario("Z02", "A2：创建草稿按回显 next 经授权草稿正式创建",
               z02_creation_draft_next_navigation),
    H.Scenario("Q01", "A3：基线/配置漂移时普通任务被拒，status/ready 指向可执行恢复路线",
               w01_effective_config_drift_navigation),
    H.Scenario("Q02", "A4：人工验收项待办时 prepare next 指向决定入口，不说可直接定稿",
               w02_manual_prepare_next),
    H.Scenario("Q03", "A5：task-rework 暂停提示与 facts.paused 一致（四种路径）",
               w03_rework_pause_next_matches_facts),
    H.Scenario("Q04", "A2/A4：首次 terminate 父记录组阻断不报成功，续做出口带对象参数",
               q04_run_terminate_parent_record_gap),
    H.Scenario("Q05", "A2：首次 terminate 按提交后的子记录事实判完成",
               q05_terminate_uses_post_commit_child_facts),
    H.Scenario("Q06", "A1：归档记录段续做保留未补跑 post-commit 的处置事实",
               q06_record_resume_keeps_hook_disposition),
    H.Scenario("Q07", "A3/A4：暂停接入任务的直接 Check 入口先回显恢复前置",
               q07_paused_bootstrap_direct_check_resume_first),
    H.Scenario("Q08", "A1：结案重入不绕过仍存在的索引/hook 待办",
               q08_run_reentry_does_not_bypass_index_hook_pending),
    H.Scenario("Q09", "A1：首次 terminate 保留子记录恢复里的 hook 处置",
               q09_terminate_keeps_child_hook_disposition),
]
