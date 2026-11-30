"""审查轮次缺省：取唯一未决轮，而非最大已发起轮（2026-11-30 盲审 1-1）。

旧实现先拒绝“多未决轮”，随后取 max(launches)：较早轮未决、较晚轮已判定时，
缺省会选到已判定的晚轮。缺省必须取 undecided_rounds 的唯一项；已判定轮的补复核
/登记须显式 --round。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


def _task(launches, rounds=(), result_round=None):
    reviews = {"launches": [{"round": r} for r in launches],
               "rounds": [{"round": r} for r in rounds]}
    if result_round is not None:
        reviews["result"] = {"round": result_round}
    return {"id": "t1", "reviews": reviews}


class DefaultReviewRoundTest(unittest.TestCase):
    def test_unique_undecided_is_chosen_not_latest_launch(self):
        # 第 1 轮未决、第 2 轮已判定 → 缺省必须选 1
        task = _task([1, 2], rounds=[2], result_round=2)
        self.assertEqual(review.default_review_round(task), 1)

    def test_unique_undecided_after_earlier_round_decided(self):
        task = _task([1, 2], rounds=[1], result_round=1)
        self.assertEqual(review.default_review_round(task), 2)

    def test_multiple_undecided_is_rejected(self):
        task = _task([1, 2])
        with self.assertRaises(review.ReviewError) as ctx:
            review.default_review_round(task)
        self.assertIn("multiple undecided", ctx.exception.facts["reason"])

    def test_no_undecided_is_rejected(self):
        task = _task([1], rounds=[1], result_round=1)
        with self.assertRaises(review.ReviewError) as ctx:
            review.default_review_round(task)
        self.assertIn("no undecided", ctx.exception.facts["reason"])

    def test_no_launch_is_rejected(self):
        with self.assertRaises(review.ReviewError):
            review.default_review_round({"id": "t1", "reviews": {}})


if __name__ == "__main__":
    unittest.main()
