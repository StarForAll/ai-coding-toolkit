"""协议迁移登记与真实入口/出口一致（2026-11-28 外审 A2-6）。

区分力：`check.from` 缺 finish、`finish-invalidate.action` 只登记 baseline-apply、
finish 位置的 next 仍只写 archive —— 都会让本用例红。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, protocol  # noqa: E402


class StatesContractTest(unittest.TestCase):
    def setUp(self):
        self.states = protocol.states(REPO / "docs" / "workflows" / "wf" / "payload" / "protocol")
        self.by_id = {entry["id"]: entry for entry in self.states.transitions}

    def test_task_check_accepts_finish_phase(self):
        positions = {(item["status"], item.get("phase"))
                     for item in self.by_id["check"]["from"]}
        self.assertIn(("in_progress", "finish"), positions)

    def test_finish_invalidate_lists_both_actions(self):
        actions = self.by_id["finish-invalidate"]["action"]
        self.assertEqual(sorted(actions), ["baseline-apply", "spec-update"])

    def test_finish_next_mentions_recheck_when_c1_invalid(self):
        self.assertIn("task-check", self.states.next_by_position["in_progress/finish"])

    def test_start_fail_codes_are_reachable(self):
        # 2026-12-01（#4，机制代码审查）：start 迁移登记的 fail_codes 必须是 cmd_task_start
        # 路径上真实可 raise 的码。WF_WIP_UNRESOLVED 从不在 task-start 出现（实际是
        # WF_WORKSPACE_UNRESOLVED）——登记不可达码会误导"哪些失败可预期"的机读判断。
        fail_codes = self.by_id["start"]["fail_codes"]
        self.assertNotIn("WF_WIP_UNRESOLVED", fail_codes)
        for code in ("WF_APPROVAL_MISSING", "WF_DEPENDENCY_UNMET", "WF_VERIFICATION_UNREADY",
                     "WF_SEMANTIC_DECISION", "WF_WORKSPACE_UNRESOLVED", "WF_SCOPE_VIOLATION"):
            self.assertIn(code, fail_codes, f"task-start 实际可 raise {code}，fail_codes 应登记")


class RunNextTextTest(unittest.TestCase):
    """对象是实例时的下一步：位置事实，不是"会话未绑定"的文案（r3 后续审查 a.6）。

    事实面只有 `facts.run`（`status --run` 的投影）。此前用例构造的是已退役的
    `facts.binding`——真实 `status` 从不写该键，于是这组断言保护的是一个**没有公开
    入口**的形状（2026-12-13 案例 D：实例下一步整段不可达）。
    """

    def setUp(self):
        self.states = protocol.states(REPO / "docs" / "workflows" / "wf" / "payload" / "protocol")

    def _facts(self, *, run=None, terminal=None, with_run=True):
        facts = {"run": ({"id": "run-1", "terminal": terminal, "paused": False,
                          "cursor": {}} if run is None else run)} if with_run else {}
        return facts

    def test_bound_run_without_task_points_at_advance(self):
        text = cli._run_next_text(self._facts(), {})
        self.assertIn("run advance", text)
        self.assertNotIn("enable", text)

    def test_bound_run_with_active_task_uses_the_task_phase(self):
        task = {"status": "in_progress", "phase": "check"}
        text = cli._run_next_text(self._facts(), task)
        self.assertEqual(text, self.states.next_by_position["in_progress/check"])

    def test_ended_run_reports_read_only(self):
        # 完成事实来自 `runs.instance_settlement` 的投影（`complete`）：终态 + 自身记录组 +
        # 全部子对象记录组都闭合才是"已结束，只读回读"。
        run = {"id": "run-1", "terminal": "normal", "paused": False, "cursor": {},
               "complete": True}
        text = cli._run_next_text(self._facts(run=run), {})
        self.assertIn("run locate", text)

    def test_ended_run_with_open_child_records_is_not_read_only(self):
        # 0.0.78 的 H03：父记录已入库、子记录未闭合时不得说"已结束"。
        run = {"id": "run-1", "terminal": "abnormal", "paused": False, "cursor": {},
               "closing_mode": "abnormal", "complete": False,
               "pending_task_records": [{"task": "t1", "state": "pending",
                                         "resume": {"command": "task-abandon --task t1"}}]}
        text = cli._run_next_text(self._facts(run=run), {})
        self.assertNotIn("run locate", text)
        self.assertIn("task-abandon", text)

    def test_paused_run_points_at_resume(self):
        run = {"id": "run-1", "terminal": None, "paused": True, "cursor": {}}
        text = cli._run_next_text(self._facts(run=run), {})
        self.assertIn("run resume", text)
        self.assertNotIn("wf run advance", text)

    def test_persist_pending_points_at_finish_not_locate(self):
        run = {"id": "run-1", "terminal": "normal", "paused": False,
               "action_state": "persist_pending", "cursor": {}}
        text = cli._run_next_text(self._facts(run=run), {})
        self.assertIn("run finish", text)
        self.assertIn("--draft", text)

    def test_approved_instance_task_points_at_start(self):
        task = {"status": "not_started", "phase": "plan"}
        text = cli._run_next_text(self._facts(), task, approved=True)
        self.assertEqual(text, self.states.next_by_position["in_progress/plan"])

    def test_without_run_object_there_is_no_run_next(self):
        self.assertIsNone(cli._run_next_text(self._facts(with_run=False), {}))

    def test_handover_does_not_suppress_run_next(self):
        """handover 只进 facts；实例下一步仍按位置给（设计稿 §4.4）。"""
        text = cli._run_next_text(self._facts(), {})
        self.assertIn("run advance", text)


if __name__ == "__main__":
    unittest.main()
