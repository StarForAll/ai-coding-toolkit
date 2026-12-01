"""暂停/挂起的恢复路由（2026-12-01 r2 审查 #14，源 r1-zcode #B1）。

`task-resume` 只清 `paused`；挂起由 `task-reassess` 在返工条件满足时清。四个入口此前
合报同一条 resume 出口，挂起任务照做后仍被 Check 拦回。判据收敛为 `pause_suspend_refusal`
一处：挂起先复评，暂停再恢复。
"""

import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, lock, records, tasks  # noqa: E402


def _ctx():
    return SimpleNamespace(root=".")


def _args(**values):
    return cli.Args(["--task", "T"] + [item for pair in values.items() for item in pair])


def _call(handler, task, **values):
    with patch.object(lock, "acquire", lambda *a, **k: nullcontext()), \
            patch.object(tasks, "write_scope"), \
            patch.object(tasks, "require_held_for", return_value=({}, {})), \
            patch.object(tasks, "_require_task_dir", return_value="."), \
            patch.object(tasks, "task_dir", return_value="."), \
            patch.object(records, "load_json", return_value=task):
        return handler(_ctx(), _args(**values))


class PauseSuspendRouteTest(unittest.TestCase):
    def _task(self, paused=False, suspended=False):
        return {"id": "T", "status": "in_progress", "phase": "execute",
                "paused": paused, "suspended": suspended}

    def _refusal(self, handler, task, **values):
        with self.assertRaises(tasks.TaskError) as caught:
            _call(handler, task, **values)
        return caught.exception

    def test_check_suspended_points_to_reassess(self):
        error = self._refusal(tasks.cmd_task_check, self._task(suspended=True))
        self.assertEqual(error.code, "WF_SEMANTIC_DECISION")
        self.assertIn("task-reassess", " ".join(error.facts["exits"]))
        self.assertIn("task-reassess", error.next)

    def test_check_paused_only_points_to_resume(self):
        error = self._refusal(tasks.cmd_task_check, self._task(paused=True))
        self.assertIn("task-resume", " ".join(error.facts["exits"]))
        self.assertNotIn("task-reassess", " ".join(error.facts["exits"]))
        self.assertIn("task-resume", error.next)

    def test_check_both_lists_reassess_first(self):
        error = self._refusal(tasks.cmd_task_check, self._task(paused=True, suspended=True))
        exits = error.facts["exits"]
        self.assertIn("task-reassess", exits[0])
        self.assertIn("task-resume", exits[1])
        # r3 #23：next 必须与出口次序一致——复评保留暂停，漏掉 resume 会再撞一次暂停拒绝。
        self.assertIn("task-reassess", error.next)
        self.assertIn("task-resume", error.next)
        self.assertLess(error.next.index("task-reassess"), error.next.index("task-resume"))

    def test_run_verification_uses_same_route(self):
        error = self._refusal(tasks.cmd_task_check, self._task(suspended=True),
                              **{"--run-verification": "v1"})
        self.assertIn("task-reassess", " ".join(error.facts["exits"]))
        self.assertIn("task-reassess", error.next)

    def test_helper_is_the_single_route(self):
        facts, next_ = tasks.pause_suspend_refusal(self._task(suspended=True), "再重跑 task-check")
        self.assertEqual(facts["suspended"], True)
        self.assertEqual(facts["paused"], False)
        self.assertTrue(next_.startswith("先 task-reassess"))


if __name__ == "__main__":
    unittest.main()
