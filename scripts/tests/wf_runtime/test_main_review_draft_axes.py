"""主会话复核骨架回显「每份报告实际覆盖了哪些轴」（r3 后续审查 b.3）。

覆盖并集取决于 AI 的采信选择（reliance），不是机器能代产的事实；但"这份报告在哪些轴给了
pass/fail/uncovered"是入口读报告时已经知道的事实。此前骨架不交出来，AI 必须重读报告才能
决定 `sources`。本用例锁住该投影：只回显事实，不给并集、不给采信建议。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


class MainReviewDraftReportAxesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = _Ctx(self.root)
        self.task_dir = self.root / ".wf" / "tasks" / "t-1"
        self.task_dir.mkdir(parents=True)
        records.write_json(self.task_dir / "task.json", {
            "id": "t-1",
            "reviews": {"launches": [{"round": 1}],
                        "imported": [{"round": 1, "slot": "dsh",
                                      "report_path": "review/round-1/review-dsh.md",
                                      "report_digest": "sha256:" + "a" * 64}]},
        })

    def _draft(self, axes):
        target = self.root / "draft.json"
        with mock.patch.object(review, "read_imported_report",
                               return_value=({"axes": axes}, None, None)):
            result = review.main_review_draft(
                self.ctx, {"id": "t-1"}, 1, target)
        return result, json.loads(target.read_text(encoding="utf-8"))

    def test_axis_facts_are_projected_per_slot(self):
        axes = {axis: {"conclusion": "pass", "basis": "b"} for axis in review.REVIEW_AXES}
        axes[review.REVIEW_AXES[0]] = {"conclusion": "uncovered", "basis": "b"}
        result, draft = self._draft(axes)
        projected = draft["report_axes"]["dsh"]
        self.assertEqual(projected[review.REVIEW_AXES[0]], "uncovered")
        self.assertEqual(projected[review.REVIEW_AXES[1]], "pass")
        self.assertEqual(result["report_axes"], draft["report_axes"])

    def test_draft_still_leaves_reliance_empty(self):
        """采信仍是 AI 的语义位：骨架不预填 reliance/结论。"""
        axes = {axis: {"conclusion": "pass", "basis": "b"} for axis in review.REVIEW_AXES}
        _result, draft = self._draft(axes)
        self.assertEqual(draft["report_review"][0]["reliance"], "")
        self.assertEqual({axis: value["conclusion"] for axis, value in draft["axes"].items()},
                         {axis: "" for axis in review.REVIEW_AXES})


if __name__ == "__main__":
    unittest.main()
