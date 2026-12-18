"""V 系列控制流收敛：持久操作计划、阶段判定与人工处置后重新核实（作者侧单测）。"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
import sys
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def git(root, *args):
    env = dict(os.environ)
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                "GIT_COMMITTER_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
        env.pop(key, None)
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False,
                          env=env)


class PendingOperationTest(unittest.TestCase):
    def test_pending_plan_survives_ordinary_action_overwrite(self):
        plan = {"schema": 1, "operation": "session.stop", "segments": {
            "commit": {"paths": ["a.txt"], "expected_ids": {"a.txt": "100644:abc"}}},
            "remaining_steps": ["commit", "record_wip", "pause"]}
        action = {"id": "a1", "kind": "session.stop", "state": "applying"}
        task = {"id": "t1", "action": action}
        tasks._set_pending_operation(task, "session.stop", action, plan)
        # 普通动作覆盖 task.action，不应丢失未完成操作计划
        task["action"] = {"id": "a2", "kind": "task.transition", "state": "done"}
        self.assertTrue(tasks._pending_operation_matches(task, "session.stop"))
        self.assertFalse(tasks._pending_operation_matches(task, "task.archive"))
        stored = tasks._task_commit_plan(task)
        self.assertEqual(stored["operation"], "session.stop")
        self.assertNotIn("remaining_steps", stored)
        self.assertEqual(tasks._pending_operation_action(task, "session.stop")["id"], "a1")

    def test_legacy_action_commit_plan_is_no_longer_read(self):
        task = {"id": "t1", "action": {
            "id": "a1", "kind": "task.archive",
            "commit_plan": {"schema": 1, "operation": "task.archive",
                            "segments": {"business": {"expected_ids": {}}}}}}
        self.assertIsNone(tasks._task_commit_plan(task))
        self.assertFalse(tasks._pending_operation_matches(task, "task.archive"))


class FailureResolutionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("base\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        (self.root / "a.txt").write_text("authorized\n", encoding="utf-8")
        self.expected = tasks.delivery_blob_ids(self.root, ["a.txt"])["a.txt"]
        (self.root / "a.txt").write_text("bad\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "bad")
        self.bad = git(self.root, "rev-parse", "HEAD").stdout.strip()

    def _failure(self):
        return {"commit": self.bad, "changed": ["a.txt"], "extra": [],
                "paths": ["a.txt"], "rolled_back": False,
                "expected": {"a.txt": self.expected},
                "baseline_ids": tasks._commit_failure_baseline_ids(
                    self.root, self.bad, ["a.txt"])}

    def test_revert_only_is_not_resolved_for_active_task(self):
        git(self.root, "revert", "--no-edit", self.bad)
        task = {"id": "t1", "status": "in_progress", "commit_failure": self._failure()}
        state = tasks.task_commit_failure_state(self.root, task)
        self.assertEqual(state["state"], "unresolved")

    def test_restoring_authorized_content_resolves_active_task(self):
        git(self.root, "revert", "--no-edit", self.bad)
        (self.root / "a.txt").write_text("authorized\n", encoding="utf-8")
        task = {"id": "t1", "status": "in_progress", "commit_failure": self._failure()}
        state = tasks.task_commit_failure_state(self.root, task)
        self.assertEqual(state["state"], "resolved")
        self.assertIsNone(tasks._task_has_proven_commit_failure(task, root=self.root))
        # 历史失败事实本身不删除
        self.assertEqual(task["commit_failure"]["commit"], self.bad)

    def test_archived_task_requires_consistent_restored_content(self):
        git(self.root, "revert", "--no-edit", self.bad)
        task = {"id": "t1", "status": "archived", "commit_failure": self._failure()}
        state = tasks.task_commit_failure_state(self.root, task)
        self.assertEqual(state["state"], "resolved")
        (self.root / "a.txt").write_text("another bad\n", encoding="utf-8")
        state = tasks.task_commit_failure_state(self.root, task)
        self.assertEqual(state["state"], "unresolved")


if __name__ == "__main__":
    unittest.main()
