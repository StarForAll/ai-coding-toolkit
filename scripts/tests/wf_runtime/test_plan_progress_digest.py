"""`implement.md` 的进度勾选不进入规划批准摘要（r3 后续审查 b.7）。

勾选/取消勾选是执行进度，不改变目标、验收、触碰面或执行授权；把它算进 plan_version
会让"在授权内推进"变成一次人签。正文文字仍全部参与摘要。
"""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class PlanProgressDigestTest(unittest.TestCase):
    def _digest(self, text, name="implement.md"):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / name
            path.write_text(text, encoding="utf-8")
            return tasks._plan_artifact_digest(str(path), name)

    def test_checkbox_state_does_not_change_the_digest(self):
        left = "- [ ] 实现 A\n- [x] 实现 B\n"
        right = "- [x] 实现 A\n- [ ] 实现 B\n"
        self.assertEqual(self._digest(left), self._digest(right))

    def test_plan_text_change_does_change_the_digest(self):
        self.assertNotEqual(self._digest("- [ ] 实现 A\n"), self._digest("- [ ] 实现 B\n"))

    def test_other_artifacts_keep_raw_bytes(self):
        self.assertNotEqual(self._digest("- [ ] A\n", "design.md"),
                            self._digest("- [x] A\n", "design.md"))


if __name__ == "__main__":
    unittest.main()
