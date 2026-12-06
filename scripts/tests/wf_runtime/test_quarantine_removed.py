"""task-quarantine has no gate consumer and is removed from the active surface."""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates  # noqa: E402


class QuarantineRemovedTest(unittest.TestCase):
    def test_command_and_control_step_are_gone(self):
        self.assertNotIn("task-quarantine", cli.COMMANDS)
        self.assertNotIn("task.quarantine", gates.CONTROL_OPERATIONS)

    def test_workflow_docs_do_not_declare_it(self):
        text = (REPO / "docs" / "workflows" / "wf" / "payload" / "workflows" / "task-flow.md").read_text(encoding="utf-8")
        self.assertNotIn("control.task.quarantine", text)


if __name__ == "__main__":
    unittest.main()
