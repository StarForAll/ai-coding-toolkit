"""直接通道的最小契约：旗标已登记、缺 quote/验收 id 时给用法错误。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class DirectChannelsTest(unittest.TestCase):
    """2026-12-12：直批通道删除；只保留决定文件/草稿通道。"""

    def test_direct_flags_are_gone(self):
        for command, flag in (("task-approve", "--approve"),
                              ("task-approve", "--seen-digest"),
                              ("archive", "--commit-delivery"),
                              ("archive", "--seen-paths"),
                              ("task-check", "--accept"),
                              ("task-check", "--seen-plan-version")):
            self.assertNotIn(flag, cli.COMMAND_FLAGS[command], (command, flag))
        self.assertIn("--decision", cli.COMMAND_FLAGS["task-approve"])
        self.assertIn("--from-draft", cli.COMMAND_FLAGS["task-approve"])
        self.assertIn("--draft", cli.COMMAND_FLAGS["archive"])
        self.assertIn("--decision-draft", cli.COMMAND_FLAGS["task-check"])

    def test_direct_helpers_are_removed(self):
        for name in ("_direct_approve", "_direct_archive", "_direct_check_accept"):
            self.assertFalse(hasattr(tasks, name), name)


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
