"""A4：已采信 internal_review 的可见性判据（只展示事实，不改变通过判据）。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, tasks  # noqa: E402

ANCHOR = "sha256:" + "a" * 64
CONTENT = "sha256:" + "b" * 64


def _check(review):
    return {"id": "c-1", "anchor": {"check_anchor": ANCHOR}, "content_digest": CONTENT,
            "internal_review": review}


class AdoptedReviewVisibilityTest(unittest.TestCase):
    def test_adopted_fail_and_undecided_are_visible_with_attention(self):
        adopted = check.adopted_internal_review(_check({
            "standard": {"conclusion": "undecided", "basis": "标准轴待确认"},
            "requirement": {"conclusion": "fail", "basis": "需求未满足"},
            "check_anchor": ANCHOR, "content_digest": CONTENT}))
        self.assertEqual(adopted["standard"]["conclusion"], "undecided")
        self.assertEqual(adopted["requirement"]["conclusion"], "fail")
        self.assertEqual(adopted["requirement"]["basis"], "需求未满足")
        self.assertEqual(set(adopted["attention"]),
                         {"standard.undecided", "requirement.fail"})

    def test_current_anchor_required_hides_stale_projection(self):
        review = {
            "standard": {"conclusion": "pass", "basis": "标准轴"},
            "requirement": {"conclusion": "fail", "basis": "需求未满足"},
            "check_anchor": ANCHOR, "content_digest": CONTENT}
        self.assertIsNotNone(check.adopted_internal_review(
            _check(review), current_anchor=ANCHOR, require_current=True))
        self.assertIsNone(check.adopted_internal_review(
            _check(review), current_anchor="sha256:" + "f" * 64, require_current=True))
        self.assertIsNone(check.adopted_internal_review(
            _check(review), current_anchor=None, require_current=True))

    def test_unadopted_or_mismatched_review_is_not_shown_as_valid(self):
        problem = {"reason": "internal review notes unreadable"}
        self.assertIsNone(check.adopted_internal_review(_check({
            "mode": "not_required", "notes_problem": problem})))
        self.assertIsNone(check.adopted_internal_review(_check({
            "standard": {"conclusion": "fail", "basis": "b"},
            "requirement": {"conclusion": "fail", "basis": "b"},
            "check_anchor": "sha256:" + "c" * 64, "content_digest": CONTENT})))
        self.assertIsNone(check.adopted_internal_review(_check({
            "standard": {"conclusion": "fail", "basis": "b"},
            "requirement": {"conclusion": "fail", "basis": "b"},
            "check_anchor": ANCHOR, "content_digest": "sha256:" + "d" * 64})))
        self.assertIsNone(check.adopted_internal_review(_check({
            "standard": {"conclusion": "pass", "basis": "TODO（依据）"},
            "requirement": {"conclusion": "fail", "basis": "b"},
            "check_anchor": ANCHOR, "content_digest": CONTENT})))

    def test_light_missing_axes_do_not_create_fake_undecided(self):
        handle, path = tempfile.mkstemp(suffix="-notes.json")
        os.close(handle)
        self.addCleanup(os.unlink, path)
        with open(path, "w", encoding="utf-8") as stream:
            json.dump({"check_anchor": ANCHOR, "content_digest": CONTENT,
                       "tdd_evidence": [{"red_command_ref": "v1",
                                          "green_command_ref": "v1"}]}, stream)
        parsed, problem = check._parse_review_notes(path)
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed.get("mode"), "not_required")
        self.assertNotIn("standard", parsed)
        self.assertNotIn("requirement", parsed)
        self.assertIsNone(check.adopted_internal_review(_check(parsed)))

    def test_archive_summary_renders_adopted_review_only(self):
        task = {"check": {
            "id": "c-1", "result": "pass", "anchor": {"check_anchor": ANCHOR},
            "content_digest": CONTENT,
            "internal_review": {
                "standard": {"conclusion": "pass", "basis": "规范核对通过"},
                "requirement": {"conclusion": "fail", "basis": "需求未满足"},
                "check_anchor": ANCHOR, "content_digest": CONTENT}},
            "plan": {}}
        lines = tasks.archive_draft_summary(task, {})
        joined = "\n".join(lines)
        self.assertIn("requirement=fail", joined)
        self.assertIn("需求未满足", joined)
        self.assertIn("需关注", joined)
        task["check"]["internal_review"] = {
            "mode": "not_required",
            "notes_problem": {"reason": "review notes do not bind the current delivery content"}}
        lines = tasks.archive_draft_summary(task, {})
        self.assertNotIn("自审结论", "\n".join(lines))
        lines = tasks.archive_draft_summary(task, {}, adopted_review=None)
        self.assertNotIn("自审结论", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
