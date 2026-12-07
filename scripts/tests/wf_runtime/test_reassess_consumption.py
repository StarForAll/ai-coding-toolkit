"""核销"全或不动"（§25）：返工集合归档后仍有残留差异 → 不核销并报告；无残留 → 核销。

另断言复评不代恢复：其他执行候选只作事实，paused 由人经 `task-resume` 解除（设计稿 §5.6）。
区分力：删掉 `cmd_task_reassess` 的 `still_dirty` 判定（改成无条件核销），第一例即红；
把"其他候选存在就置 paused"加回来，`test_other_candidate_does_not_pause` 即红。
"""

import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402

TASK = "2026-" + "a" * 32
REWORK = "2026-" + "b" * 32
OTHER = "2026-" + "c" * 32


class ReassessConsumptionTest(unittest.TestCase):
    def _run(self, dirty, paused=False, others=None):
        root = tempfile.mkdtemp()
        (Path(root) / ".wf").mkdir(exist_ok=True)
        task = {"id": TASK, "status": "in_progress", "phase": "execute", "suspended": True,
                "paused": paused,
                "handoff": {"wip": {"paths": [{"path": "pkg/x.py", "digest": "sha256:x"}],
                                    "resolved": None}},
                "execution": {"actions": []}}
        holding = [task]

        def _start(ctx, path, t, kind, holder, inputs, steps):
            return t, {"id": "a1", "kind": kind, "state": "open"}

        def _finish(ctx, path, t, kind, holder, inputs, action, evidence_refs=None):
            return t

        args = mock.Mock()
        args.value = lambda name: {"--task": TASK}.get(name)
        ctx = mock.Mock(root=root)
        ctx.key = lambda required=True: "s-k"
        rows = [("p", item) for item in (others or [])]
        with mock.patch.object(tasks.session_mod, "load_binding",
                               return_value={"object": {"kind": "task", "id": TASK}}), \
                mock.patch.object(tasks, "bind_task_for_write", return_value=None), \
                mock.patch("wflib.lock.acquire", return_value=contextlib.nullcontext()), \
                mock.patch.object(tasks, "require_held_for", return_value=({"holder": {}}, {"holder": {}})), \
                mock.patch.object(tasks, "_require_task_dir", return_value=root), \
                mock.patch.object(tasks.records, "load_json", return_value=task), \
                mock.patch.object(tasks, "reassess_problems", return_value=[]), \
                mock.patch.object(tasks, "rework_set",
                                  return_value=[{"id": REWORK, "status": "archived"}]), \
                mock.patch.object(tasks.scope, "uncommitted_paths", return_value=list(dirty)), \
                mock.patch.object(tasks, "iter_tasks", return_value=rows), \
                mock.patch.object(tasks, "_start_task_action", side_effect=_start), \
                mock.patch.object(tasks, "_finish_task_action", side_effect=_finish):
            result = tasks.cmd_task_reassess(ctx, args)
        payload = getattr(result, "payload", None)
        if payload is None:
            payload = result if isinstance(result, dict) else {}
        facts = payload.get("facts") or {}
        return facts, task, payload.get("next") or ""

    def test_residual_dirty_keeps_registration(self):
        facts, task, _next = self._run(["pkg/x.py"])
        self.assertEqual(facts.get("unresolved_after_rework"), ["pkg/x.py"])
        self.assertIsNone(task["handoff"]["wip"]["resolved"], "残留未处置时不得核销")

    def test_clean_tree_consumes_registration(self):
        facts, task, _next = self._run([])
        self.assertEqual(facts.get("unresolved_after_rework"), [])
        self.assertEqual(task["handoff"]["wip"]["resolved"].get("choice"), "rework-completed")

    def test_other_candidate_does_not_pause(self):
        """另一个执行候选存在时复评只清挂起，不代置 paused（2026-12-04 多候选裁定）。"""
        facts, task, _next = self._run([], others=[{"id": OTHER, "status": "in_progress"}])
        self.assertTrue(facts.get("reassessed"))
        self.assertFalse(facts.get("suspended"))
        self.assertFalse(task.get("paused"), "复评不得因其他候选暂停本任务")
        self.assertNotIn("等待人恢复", _next)

    def test_still_paused_points_to_resume(self):
        """普通返工的交接暂停保留：出口是 task-resume，不是复评代恢复。"""
        facts, task, next_ = self._run([], paused=True, others=[{"id": OTHER, "status": "in_progress"}])
        self.assertTrue(facts.get("paused"))
        self.assertTrue(task.get("paused"))
        self.assertIn("task-resume", next_)


if __name__ == "__main__":
    unittest.main()
