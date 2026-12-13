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

    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "采纳后绑定成立且下一步指向收工"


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
    return "面外改动只作事实 → 扩面确认 → 进交付并提交"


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
    with open(project.path(disposition_rel), "w", encoding="utf-8") as handle:
        json.dump([{"object": "src/calc.py", "action": "reverse",
                    "reason": "放弃本任务，改回原状"}], handle, ensure_ascii=False)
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
    """spec 更新及知识回流：规则文件变更走 spec-update，Check 消费并留痕。"""
    project = _bootstrap_ready_project(env, "p14")
    rule_rel = ".wf/spec/rules/calc.md"
    created = project.wf("task-new", "--kind", "ordinary", "--title", "补一条计算规则")
    task_id = created.fact("task_id")
    touch = [".wf/spec/rules/calc.md", ".wf/spec/index.md",
             ".wf/spec/pre-dev-checklist.md", ".wf/spec/quality-checklist.md"]
    prd_text = H.prd(
        "补一条计算规则",
        "把「`add`/`sub` 只做数值运算」写成项目规则，供后续任务加载。",
        "\n".join(f"- `{path}`" for path in touch),
        "按 `.wf/templates/spec/rule.md` 的 frontmatter 结构新增规则文件，并同步索引与两份 checklist。",
        "不改业务代码、不改基线。",
        H.plan_block(touch,
                     [{"id": "a1", "statement": "规则文件可按 frontmatter 解析且被索引",
                       "verification_ids": ["v1"]}],
                     [{"id": "v1",
                       "invocation": {"kind": "argv",
                                      "argv": ["python3", "-c",
                                               "import re,sys;t=open('.wf/spec/rules/calc.md').read();"
                                               "sys.exit(0 if 'schema_version' in t else 1)"]},
                       "cwd": ".", "input_refs": [], "required": True,
                       "consume_at": "check"}]))
    H.write_prd(project, created, prd_text)
    H.approve(project, task_id)
    project.wf("task-start", "--task", task_id)

    rule_text = """---
schema_version: 1
paths:
  - "src/calc.py"
status: active
verified_at: 2026-12-13
author: human:tester
counterexample: "把非数值传进 add 会抛 TypeError，因此规则只声明数值语义"
---

# 计算规则

`add`/`sub` 只对数值参数做运算；非数值输入按调用方错误处理。
"""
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
    H.check(os.path.isfile(project.path(rule_rel)), "spec-update 未写入规则文件")
    with open(project.path(".wf", "spec", "index.md"), "r", encoding="utf-8") as handle:
        H.check("rules/calc.md" in handle.read(), "spec-update 未同步索引")

    loaded = project.wf("spec", "--file", rule_rel, "--task", task_id)
    H.check("计算规则" in (loaded.next or "") or loaded.facts.get("content")
            or "计算规则" in (loaded.payload.get("content") or ""),
            f"`spec --file` 应能读到规则正文：{loaded.text()[:400]}")

    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "规则文件与索引已同步")
    activity = [item.get("path") for item in checked.fact("knowledge_activity") or []
                if isinstance(item, dict)]
    H.check(rule_rel in activity or checked.fact("knowledge_default") is None,
            f"spec 改动应作为知识活动留痕：activity={activity} "
            f"default={checked.fact('knowledge_default')}")
    knowledge = project.wf("task-knowledge", "--task", task_id, "--decision", "updated")
    H.check(bool(knowledge.next) or knowledge.code == "WF_OK", "知识处置入口未返回出口")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    return "spec-update → Check → 知识处置 → 归档 闭环完成"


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
    """收工处置改动（stop）与带保留 WIP 的恢复：分组提交/保留、恢复后可继续并归档。"""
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
    project.wf("stop", "--task", task_id, "--draft",
               "--out", rel, "--preview")
    path = project.path(rel)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([
            {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": ["src/calc.py"], "choice": "commit",
             "reason": "这处修复提交", "object_digest": ""},
            {"source": "human:tester", "at": "2026-12-13T00:00:00Z",
             "subject": [stray], "choice": "keep",
             "reason": "草稿留到下一轮", "object_digest": ""},
        ], handle, ensure_ascii=False)
    stopped = project.wf("stop", "--task", task_id, "--decision", rel)
    H.check("task-resume" in (stopped.next or ""),
            f"收工后的下一步应为 task-resume，实际 {stopped.next!r}")

    view = project.wf("status", "--task", task_id)
    H.check((view.facts.get("task") or {}).get("paused") is True, "收工后任务应处于暂停")
    committed = project.git("log", "-1", "--name-only", "--pretty=format:")
    H.check("src/calc.py" in committed.stdout,
            f"commit 组应已提交：{committed.stdout!r}")
    H.check(stray not in committed.stdout, f"keep 组不应被提交：{committed.stdout!r}")
    H.check(os.path.isfile(project.path(stray)), "keep 组文件必须仍在工作树")

    resumed = project.wf("task-resume", "--task", task_id)
    H.check(bool(resumed.next), "恢复后没有给出下一步")
    checked = project.wf("task-check", "--task", task_id,
                         "--self-review", "保留的草稿不属于本次交付")
    H.expect_equal(checked.position.get("phase"), "finish",
                   "带保留 WIP 的恢复后应能 Check 通过")
    archived = H.archive(project, task_id)
    H.expect_equal(archived.facts.get("terminal"), "normal", "归档终态")
    H.check(os.path.isfile(project.path(stray)), "保留的草稿在归档后仍应在工作树")
    return "stop 分组处置 → 保留 WIP 恢复 → 归档"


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
    subject = []
    for entry in draft.fact("draft") or []:
        value = entry.get("subject")
        subject.extend(value if isinstance(value, list) else [value])
    H.check("requirements.txt" in subject,
            f"规则文件应进人看到的提交集合：{subject}")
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
        if entry.get("choice") == "commit":
            entry["subject"] = ["src/calc.py"]      # 人只授权实现路径，规则文件不在其中
        for key, value in list(entry.items()):
            if isinstance(value, str) and value.startswith("TODO"):
                entry[key] = "确认收工" if key == "reason" else "human:tester"
    with open(path2, "w", encoding="utf-8") as handle:
        json.dump(entries, handle, ensure_ascii=False, indent=2)
    # 规则文件不再有单独确认（已彻底退役）：唯一判据是"提交授权必须覆盖每个路径"。
    refused = project.wf("archive", "--task", task2, "--from-draft", path2,
                         "--quote", "确认收工", "--source", "human:tester",
                         expect="WF_WIP_UNRESOLVED")
    H.check(bool(refused.payload.get("exit")),
            "把规则文件排除在提交授权外时必须被拒并给出口")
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
    return "两段式不重跑 + 复用认既有成果"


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
    H.check("__WF_REQUIRED__" not in prd_text, None) if False else None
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
    entry = dict(draft.fact("commit_entry") or {})
    H.check(entry.get("subject"), "run finish --draft 未预填 commit 条目")
    # 人只补 source/reason：条目的 subject 就是入口列出的记录组（不要自己拼路径）。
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

    paused = project.wf("run", "pause", "--run", run_id, "--reason", "先停一下")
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
                                     "choice": "放弃",
                                     "reason": "这条流程不再需要"},
                    "reason": "这条流程不再需要"}], handle, ensure_ascii=False)
    terminated = project.wf("run", "terminate", "--run", run_id, "--plan", plan_rel)
    H.expect_equal(terminated.fact("terminal"), "abnormal", "终止后的实例终态")
    H.check(terminated.fact("persisted") is False,
            "无记录组授权时应如实停在未持久化")
    H.check("run terminate" in (terminated.next or ""),
            f"记录组未提交时应点名可重入的终止入口，实际 {terminated.next!r}")

    # 记录组提交授权：路径取公开回读（`run locate` 的 definition/snapshot 与记录本身）。
    located = project.wf("run", "locate", "--run", run_id)
    record_rel = terminated.fact("record")
    snapshot_rel = ((located.fact("definition") or {}).get("snapshot_path")
                    if isinstance(located.fact("definition"), dict) else None)
    definition_rel = f".wf/user-workflows/{DEFINITION_ID}.md"
    paths = [item for item in (record_rel, snapshot_rel, definition_rel) if item]
    commit_rel = f".wf/.runtime/drafts/run/{run_id}-terminate-commit.json"
    commit_path = project.path(commit_rel)
    os.makedirs(os.path.dirname(commit_path), exist_ok=True)
    with open(commit_path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human:tester", "at": "2026-12-13T00:00:00Z",
                    "subject": paths, "choice": "commit",
                    "reason": "异常终止的记录组与定义快照一并提交",
                    "object_digest": f"run:{run_id}"}], handle, ensure_ascii=False)
    resumed = project.wf("run", "terminate", "--run", run_id, "--decision", commit_rel)
    H.check(bool(resumed.next), "补授权后没有给出下一步")
    ended = project.wf("status", "--run", run_id)
    H.expect_equal((ended.facts.get("run") or {}).get("terminal"), "abnormal", "实例终态")
    H.check("run locate" in (ended.next or ""),
            f"实例异常终止后的下一步应可执行，实际 {ended.next!r}")
    abandoned = project.wf("status", "--task", task_id)
    H.expect_equal((abandoned.facts.get("task") or {}).get("status"), "archived",
                   "被处置的任务应落终态")
    return "实例暂停/恢复/终止三条出口都可执行"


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


# --------------------------------------------------------------- 注册表


REGISTRY = [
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
]
