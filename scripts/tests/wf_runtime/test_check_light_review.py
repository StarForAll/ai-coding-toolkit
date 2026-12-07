"""S3：轻量任务的双轴内部审查降为指引（设计稿 §1.3 / PRD A3）。

复杂/行为变更任务的双轴 notes 文件仍是固定步骤（等同旧契约）；light 任务可以：
- `--self-review "<一句自评>"`：结论内联，绑定本次 Check 锚点与交付摘要；
- 什么都不给：记 `internal_review.mode=not_required` 事实，不再阻断 Check。
本文件钉住两侧：light 不阻断、复杂仍拒绝，以及 Check 结构复核按同一口径接受。
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check as check_mod  # noqa: E402

ANCHOR = "sha256:" + "a" * 64
CONTENT = "sha256:" + "b" * 64


class LightReviewTest(unittest.TestCase):
    def _scope(self, complexity, notes_path=None, self_review=None, parts=None):
        ctx = mock.Mock(root="/tmp/x")
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": [],
                                     "complexity": complexity},
                "execution": {}, "check": {}}
        with mock.patch.object(check_mod, "_receipts", return_value=[]), \
                mock.patch.object(check_mod.scope, "classify_candidates",
                                  return_value={"buckets": {key: [] for key in "abcdef"},
                                                "candidates": [], "touch_paths": []}), \
                mock.patch.object(check_mod.scope, "external_changes", return_value=({}, [])), \
                mock.patch.object(check_mod.scope, "delivery_set",
                                  return_value={"buckets": {"covered_f": [], "uncovered_f": []},
                                                "paths": []}), \
                mock.patch.object(check_mod.scope, "declaration_violations",
                                  return_value=([], {})), \
                mock.patch.object(check_mod, "_spec_coverage",
                                  return_value={"missing_curation": [], "unresolved": [],
                                                "period_problems": [], "path_problems": [],
                                                "matched": [], "curated": [],
                                                "auto_curated": [], "needs": []}), \
                mock.patch.object(check_mod.fingerprint, "items", return_value=[]), \
                mock.patch.object(check_mod, "object_paths", return_value=[]), \
                mock.patch.object(check_mod, "current_anchor",
                                  return_value=(ANCHOR, parts if parts is not None
                                                else {"content_digest": CONTENT})), \
                mock.patch.object(check_mod, "check_step_contract", return_value={"problems": []}), \
                mock.patch.object(check_mod, "resolve_verifications", return_value=[]):
            return check_mod.run_check_scope(ctx, task, [], notes_path,
                                             self_review_text=self_review)

    def test_light_task_without_notes_is_not_blocked(self):
        state = self._scope("light")
        self.assertEqual(state["internal_review"],
                         {"mode": "not_required", "complexity": "light"})
        self.assertIsNone(state["review_notes_problem"])

    def test_light_task_inline_self_review_is_recorded(self):
        state = self._scope("light", self_review="  范围与验收已逐条核对  ")
        review = state["internal_review"]
        self.assertEqual(review["mode"], "inline")
        self.assertEqual(review["text"], "范围与验收已逐条核对")
        for axis in ("standard", "requirement"):
            self.assertEqual(review[axis], {"conclusion": "pass",
                                            "basis": "范围与验收已逐条核对"})
        self.assertEqual(review["check_anchor"], ANCHOR)
        self.assertEqual(review["content_digest"], CONTENT)

    def test_complex_task_still_requires_notes(self):
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope("complex")
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_complex_task_rejects_inline_self_review(self):
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope("complex", self_review="一句")
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_unknown_complexity_stays_strict(self):
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope(None)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_notes_and_inline_are_mutually_exclusive(self):
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope("light", notes_path="/tmp/notes.json", self_review="一句")
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")


class LightCheckValidationTest(unittest.TestCase):
    def _check(self, review):
        return {"result": "pass", "anchor": {"rule_version": "rv"}, "commands": [],
                "acceptance_results": [{"acceptance_id": "A1", "conclusion": "passed"}],
                "internal_review": review}

    def _task(self):
        return {"plan": {"complexity": "light", "verifications": [],
                         "acceptance": [{"id": "A1"}]}}

    def test_not_required_is_accepted_by_the_finish_gate(self):
        problems = check_mod.validate_check_result(
            self._task(), self._check({"mode": "not_required", "complexity": "light"}))
        self.assertEqual(problems, [])

    def test_missing_axes_still_rejected_when_a_review_was_claimed(self):
        problems = check_mod.validate_check_result(self._task(), self._check({"mode": "inline"}))
        self.assertTrue(any(item["field"].startswith("internal_review.") for item in problems))


if __name__ == "__main__":
    unittest.main()