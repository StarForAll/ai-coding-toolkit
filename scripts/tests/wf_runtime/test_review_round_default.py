"""审查轮次缺省：**只有最新轮可以继续**（2026-12-08 收口）。

历史：2026-11-30 盲审 1-1 定"缺省取唯一未决轮"——当时怕缺省选到已判定的晚轮。
2026-12-08 起结论只属于最新轮（旧轮重判会被拒），于是"唯一未决的旧轮"恰恰是**判不了**的
那一类：缺省把它交给 reviewer 只会白做一份草稿。缺省因此改为"最新轮，且它必须未判定"；
被新轮取代的未决旧轮只可显式 `--round` 查看/导入留档。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


def _task(launches, rounds=(), result_round=None):
    reviews = {"launches": [{"round": r} for r in launches],
               "rounds": [{"round": r, "verdict": "pass"} for r in rounds]}
    if result_round is not None:
        reviews["result"] = {"round": result_round, "verdict": "pass"}
    return {"id": "t1", "reviews": reviews}


class DefaultReviewRoundTest(unittest.TestCase):
    def test_latest_undecided_round_is_chosen(self):
        task = _task([1, 2], rounds=[1], result_round=1)
        self.assertEqual(review.default_review_round(task), 2)

    def test_all_undecided_picks_latest(self):
        # 两轮都未决：只有最新轮能判，缺省不再因"多个未决轮"报错
        self.assertEqual(review.default_review_round(_task([1, 2])), 2)

    def test_superseded_undecided_round_is_not_chosen(self):
        # 第 1 轮未决、第 2 轮已判定：旧轮判不了，缺省必须拒绝而不是选 1
        task = _task([1, 2], rounds=[2], result_round=2)
        with self.assertRaises(review.ReviewError) as ctx:
            review.default_review_round(task)
        self.assertIn("no undecided review round at the latest launch",
                      ctx.exception.facts["reason"])
        self.assertEqual(ctx.exception.facts["superseded_undecided"], [1])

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


class ImportNextTextTest(unittest.TestCase):
    """导入后的下一步：旧轮只留档、已判最新轮迟到报告指向新轮（2026-12-08 评审点）。"""

    def _task(self, rounds=(), result_round=None, imported_slots=(), imported_round=1):
        reviews = {"launches": [{"round": 1}, {"round": 2}],
                   "rounds": [{"round": r, "verdict": "pass", "slots": list(slots),
                               "image": {slot: "sha256:" + "0" * 64 for slot in slots}}
                              for r, slots in rounds]}
        if result_round is not None:
            reviews["result"] = {"round": result_round, "verdict": "pass"}
        reviews["imported"] = [{"round": imported_round, "slot": slot,
                                "report_digest": "sha256:" + "0" * 64}
                               for slot in imported_slots]
        return {"id": "t1", "reviews": reviews}

    def test_superseded_round_report_is_archival_only(self):
        task = self._task(rounds=[(2, ["s1"])], result_round=2, imported_slots=["s1", "s2"])
        text = review.import_next_text(task, 1)
        self.assertIn("已被第 2 轮取代", text)
        self.assertIn("不参与判定", text)
        self.assertNotIn("review-decide", text.split("要纳入结论")[0])

    def test_late_report_on_decided_latest_round_points_to_new_round(self):
        task = self._task(rounds=[(2, ["s1"])], result_round=2,
                          imported_slots=["s1", "s2"], imported_round=2)
        text = review.import_next_text(task, 2)
        self.assertIn("证据集合已固定", text)
        self.assertIn("review-launch", text)

    def test_partial_reports_can_still_be_decided(self):
        """R12（2026-12-12）：份数声明退役——没有"声明了还没到"，下一步直接指向判定。"""
        task = self._task(rounds=[(2, ["s1"])], result_round=None, imported_slots=["s1"])
        text = review.import_next_text(task, 2)
        self.assertIn("review-decide", text)
        self.assertNotIn("还差槽位", text)
