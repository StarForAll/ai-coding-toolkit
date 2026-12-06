"""直接通道的最小契约：旗标已登记、缺 quote/验收 id 时给用法错误。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class DirectChannelsTest(unittest.TestCase):
    def test_flags_are_registered(self):
        self.assertIn("--approve", cli.COMMAND_FLAGS["task-approve"])
        self.assertIn("--commit-delivery", cli.COMMAND_FLAGS["archive"])
        for flag in ("--accept", "--conclusion", "--reason"):
            self.assertIn(flag, cli.COMMAND_FLAGS["task-check"])
        self.assertIn("--matched", cli.COMMAND_FLAGS["spec"])
        self.assertNotIn("--accept-overlap", cli.COMMAND_FLAGS["archive"])

    def test_approve_requires_quote(self):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._direct_approve(None, cli.Args(["--task", "t1"]))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_commit_delivery_requires_quote(self):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._direct_archive(None, cli.Args(["--task", "t1"]))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_accept_requires_conclusion(self):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._direct_check_accept(None, cli.Args(
                ["--task", "t1", "--accept", "a1", "--conclusion", "ok", "--reason", "x"]))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_approve_requires_seen_digest_before_loading_task(self):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._direct_approve(None, cli.Args(
                ["--task", "t1", "--quote", "批准"]))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")
        self.assertIn("--seen-digest", str(caught.exception.facts))

    def test_accept_requires_seen_values_before_loading_task(self):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._direct_check_accept(None, cli.Args(
                ["--task", "t1", "--accept", "a1", "--conclusion", "passed",
                 "--reason", "x"]))
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(sorted(caught.exception.facts["missing"]),
                         ["--seen-digest", "--seen-plan-version"])


if __name__ == "__main__":
    unittest.main()


class ArchiveOverlapGateTest(unittest.TestCase):
    """Overlap is a fact; it must not require a human signature at archive."""

    def _shared(self, overlap_paths, other_paths, other_pending, commit_paths):
        from types import SimpleNamespace
        from unittest import mock

        ctx = SimpleNamespace(root="/tmp/wf-overlap-test")
        overlap = {"paths": list(overlap_paths),
                   "tasks": [{"task": "B", "paths": list(other_paths)}]}
        with mock.patch.object(tasks, "_touch_overlap_facts", return_value=overlap), \
                mock.patch.object(tasks, "load_task", return_value={"id": "B"}), \
                mock.patch.object(tasks, "pending_delivery_paths", return_value=list(other_pending)):
            return tasks.archive_overlap_shared(ctx, "A", {"id": "A"}, list(commit_paths))[1]

    def test_three_way_intersection_requires_human_accept(self):
        shared = self._shared(["pkg/shared.txt"], ["pkg/shared.txt"],
                              ["pkg/shared.txt"], ["pkg/shared.txt"])
        self.assertEqual(shared, ["pkg/shared.txt"])
        self.assertFalse(hasattr(tasks, "archive_overlap_requires_accept"))

    def test_glob_only_overlap_does_not_trigger(self):
        shared = self._shared(["pkg/a.txt", "pkg/b.txt"], ["pkg/a.txt", "pkg/b.txt"],
                              ["pkg/b.txt"], ["pkg/a.txt"])
        self.assertEqual(shared, [])

    def test_other_pending_outside_overlap_does_not_trigger(self):
        shared = self._shared(["pkg/a.txt"], ["pkg/a.txt"],
                              ["pkg/other.txt"], ["pkg/a.txt"])
        self.assertEqual(shared, [])

    def test_one_sided_out_of_face_write_not_covered(self):
        shared = self._shared(["pkg/a.txt"], [], ["pkg/a.txt"], ["pkg/a.txt"])
        self.assertEqual(shared, [])
