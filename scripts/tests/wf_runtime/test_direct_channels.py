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
        self.assertIn("--bootstrap-exception", cli.COMMAND_FLAGS["task-new"])
        self.assertIn("--matched", cli.COMMAND_FLAGS["spec"])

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


if __name__ == "__main__":
    unittest.main()
