"""plan-q 起始行的近格式：列表/编号/标题前缀应被识别（2026-11-30 盲审 4）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class PlanQFormsTest(unittest.TestCase):
    def test_list_numbered_heading_are_recognized(self):
        text = "\n".join([
            "plan-q-1：plain",
            "- plan-q-2：bullet",
            "1. plan-q-3：numbered",
            "### plan-q-4：heading",
        ])
        self.assertEqual(tasks.extract_plan_questions(text),
                         ["plan-q-1", "plan-q-2", "plan-q-3", "plan-q-4"])

    def test_blockquote_and_fence_are_excluded(self):
        text = "\n".join(["> plan-q-1：quoted", "```", "plan-q-2：fenced", "```", "plan-q-3：plain"])
        self.assertEqual(tasks.extract_plan_questions(text), ["plan-q-3"])


if __name__ == "__main__":
    unittest.main()
