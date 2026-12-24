"""`run terminate` 在途结案的并发守卫（机制稿 §4.1、§5.1、§7.4）。

历史状态：`_apply_abandon` 的两处提交在锁外执行后，`run terminate` 的锁出现窗口；
另一份 terminate 计划可以在窗口内进入并改写 `closing`/`action`。两次调用都返回 WF_OK，
实例记录写 keep、任务却已异常归档（2026-12-09 复核 P1）。

现在的形状：
- 入口先核"在途结案"：已有 `closing` 时只接受**同一份 task→处置映射**（中断续做），
  另一份计划直接 `WF_ACTION_INCOMPLETE`，零写入；
- 每次锁外提交回锁后重读实例记录，只认自己写下的 `(closing.at, action.id)`；
  被别的调用改写/接管就停下，不拿锁外旧内存写终态。

本文件钉：① 计划冲突/同计划续做的判定；② 回锁重读的三种出口；③ 接线顺序。
"""

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
RUNS_REL = "docs/workflows/wf/payload/lib/wflib/runs.py"
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs  # noqa: E402

RUN_ID = "run-terminate-guard"
TASK_A = "2026-" + "a" * 32
TASK_B = "2026-" + "b" * 32


def _entries(mapping):
    return {task_id: {"disposition": disposition} for task_id, disposition in mapping.items()}


def _run(closing=None, terminal=None, action=None):
    return {"schema_version": 1, "id": RUN_ID, "terminal": terminal,
            "action": action if action is not None else {"id": "act-1", "state": "applying"},
            "closing": closing}


class ClosingConflictTest(unittest.TestCase):
    def test_no_closing_is_not_a_conflict(self):
        self.assertIsNone(runs._closing_conflict(_run(), _entries({TASK_A: "abandon"})))

    def test_terminal_run_is_not_a_conflict(self):
        run = _run(closing={"mode": "abnormal", "at": "t1",
                            "task_dispositions": {TASK_A: "keep"}},
                   terminal="abnormal")
        self.assertIsNone(runs._closing_conflict(run, _entries({TASK_A: "abandon"})))

    def test_normal_closing_points_to_run_finish(self):
        conflict = runs._closing_conflict(
            _run(closing={"mode": "normal", "at": "t1"}), _entries({}))
        self.assertEqual(conflict.get("closing_mode"), "normal")
        self.assertIn("closed by another entry", conflict.get("reason"))

    def test_same_plan_is_accepted_for_reentry(self):
        entries = _entries({TASK_A: "abandon", TASK_B: "keep"})
        run = _run(closing={"mode": "abnormal", "at": "t1",
                            "plan": runs._terminate_plan_identity(entries)})
        self.assertIsNone(runs._closing_conflict(run, entries))

    def test_different_plan_is_rejected(self):
        recorded = _entries({TASK_A: "keep"})
        submitted = _entries({TASK_A: "abandon"})
        run = _run(closing={"mode": "abnormal", "at": "t1",
                            "plan": runs._terminate_plan_identity(recorded)})
        conflict = runs._closing_conflict(run, submitted)
        self.assertEqual(conflict.get("changed_tasks"), [TASK_A])
        self.assertIn("different plan", conflict.get("reason"))

    def test_missing_plan_identity_is_rejected_without_guessing(self):
        run = _run(closing={"mode": "abnormal", "at": "t1",
                            "task_dispositions": {TASK_A: "abandon"}})
        conflict = runs._closing_conflict(run, _entries({TASK_A: "abandon"}))
        self.assertIn("no fixed plan identity", conflict.get("reason"))
        self.assertIn("inspect", " ".join(conflict.get("exits") or []))


class ClosingPlanRebuildTest(unittest.TestCase):
    def test_plan_rebuilds_the_same_disposition_and_decision(self):
        decision = {"task": TASK_A, "choice": "放弃", "reason": "放弃任务"}
        entries = {TASK_A: {"disposition": "abandon", "reason": "终止实例",
                            "decision": decision, "wip": {"changes": []}}}
        recovered = runs._terminate_plan_from_closing(
            {"mode": "abnormal", "plan": runs._terminate_plan_identity(entries)})
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["decision_ref"], decision)
        self.assertEqual(recovered[0]["disposition"], {"changes": []})

    def test_missing_plan_is_not_guessed_from_legacy_fields(self):
        self.assertIsNone(runs._terminate_plan_from_closing(
            {"mode": "abnormal",
             "decision": [{"task": TASK_A, "choice": "放弃"}],
             "task_dispositions": {TASK_A: "abandon"}}))


class FinishClosingBlockTest(unittest.TestCase):
    """`run finish` 不得覆盖在途异常终止（同一锁窗口的对称面）。"""

    def test_no_closing_is_allowed(self):
        self.assertIsNone(runs._abnormal_closing_block(_run()))

    def test_normal_closing_is_allowed(self):
        self.assertIsNone(runs._abnormal_closing_block(
            _run(closing={"mode": "normal", "at": "t1"})))

    def test_terminal_run_is_allowed(self):
        self.assertIsNone(runs._abnormal_closing_block(
            _run(closing={"mode": "abnormal", "at": "t1"}, terminal="abnormal")))

    def test_in_flight_abnormal_closing_blocks_finish(self):
        facts = runs._abnormal_closing_block(
            _run(closing={"mode": "abnormal", "at": "t1",
                          "task_dispositions": {TASK_A: "abandon"}}))
        self.assertEqual(facts.get("closing_mode"), "abnormal")
        self.assertIn("run terminate", " ".join(facts.get("exits") or []))


class ReloadTerminateRunTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-terminate-guard-")
        os.makedirs(os.path.join(self.root, ".wf", "workflow-runs"), exist_ok=True)
        self.ctx = type("C", (), {"root": self.root})()

    def _write(self, closing_at="t1", action_id="act-1"):
        records.write_json(
            os.path.join(self.root, ".wf", "workflow-runs", f"{RUN_ID}.json"),
            {"schema_version": 1, "id": RUN_ID, "terminal": None,
             "closing": {"mode": "abnormal", "at": closing_at,
                         "task_dispositions": {TASK_A: "abandon"}},
             "action": {"id": action_id, "state": "applying"}})

    def test_unchanged_record_is_returned(self):
        self._write()
        fresh = runs._reload_terminate_run(self.ctx, RUN_ID, "t1", "act-1")
        self.assertEqual((fresh.get("closing") or {}).get("at"), "t1")

    def test_rewritten_closing_stops_before_writing_terminal(self):
        self._write(closing_at="t2")
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._reload_terminate_run(self.ctx, RUN_ID, "t1", "act-1")
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertIn("taken over", str(caught.exception.facts.get("reason")))

    def test_taken_over_action_stops_before_writing_terminal(self):
        self._write(action_id="act-2")
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._reload_terminate_run(self.ctx, RUN_ID, "t1", "act-1")
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(caught.exception.facts.get("current", {}).get("action_id"), "act-2")

    def test_missing_record_is_history_unresolved(self):
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._reload_terminate_run(self.ctx, RUN_ID, "t1", "act-1")
        self.assertEqual(caught.exception.code, "WF_HISTORY_UNRESOLVED")


class TerminateWiringTest(unittest.TestCase):
    def _terminate(self):
        tree = ast.parse((REPO / RUNS_REL).read_text(encoding="utf-8"))
        return next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "terminate")

    def _call_lines(self, function, name):
        lines = []
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if ((isinstance(func, ast.Name) and func.id == name)
                    or (isinstance(func, ast.Attribute) and func.attr == name)):
                lines.append(node.lineno)
        return lines

    def test_plan_conflict_is_checked_before_applying_tasks(self):
        function = self._terminate()
        conflicts = self._call_lines(function, "_closing_conflict")
        applies = self._call_lines(function, "_apply_abandon")
        self.assertTrue(conflicts, "terminate 必须先核在途结案")
        self.assertTrue(applies, "放弃复用 `_apply_abandon`")
        self.assertLess(min(conflicts), min(applies), "计划冲突核验必须先于任何任务应用")

    def test_run_is_reloaded_after_each_out_of_lock_commit(self):
        function = self._terminate()
        applies = self._call_lines(function, "_apply_abandon")
        reloads = self._call_lines(function, "_reload_terminate_run")
        self.assertTrue(reloads, "锁外提交回锁后必须重读实例记录")
        self.assertGreater(min(reloads), min(applies), "重读必须发生在放弃提交之后")
        # 重读必须**在逐任务循环体内**（每次回锁都核），而不是循环外只核一次
        loops = [node for node in ast.walk(function) if isinstance(node, ast.For)]
        loop = next(node for node in loops
                    if any(node.lineno <= line <= node.end_lineno for line in applies))
        self.assertTrue(any(loop.lineno <= line <= loop.end_lineno for line in reloads),
                        "重读必须位于逐任务循环体内")
        # 重读必须早于终态写；以 write_json 的调用顺序核
        writes = [node.lineno for node in ast.walk(function)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "write_json"]
        self.assertTrue(writes)
        self.assertLess(min(reloads), max(writes), "重读必须先于最后一次实例记录写")


class FinishWiringTest(unittest.TestCase):
    def test_finish_checks_abnormal_closing_before_writing(self):
        tree = ast.parse((REPO / RUNS_REL).read_text(encoding="utf-8"))
        finish = next(node for node in tree.body
                      if isinstance(node, ast.FunctionDef) and node.name == "finish")
        checks = [node.lineno for node in ast.walk(finish)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                  and node.func.id == "_abnormal_closing_block"]
        writes = [node.lineno for node in ast.walk(finish)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "write_json"]
        self.assertTrue(checks, "finish 必须核在途异常终止")
        self.assertTrue(writes)
        self.assertLess(min(checks), min(writes), "核验必须先于任何实例记录写")


if __name__ == "__main__":
    unittest.main()
