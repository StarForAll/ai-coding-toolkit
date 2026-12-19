"""人判决定绑定与缺口接受对象身份的机制回归。"""

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


class DecisionObjectBindingTest(unittest.TestCase):
    def _gap(self, **extra):
        payload = {"by": "human:tester", "at": "2026-12-19T00:00:00Z",
                   "quote": "接受缺口", "source": "user-declared", "round": 1,
                   "task": "t1", "check_id": "c1", "check_anchor": "a1",
                   "axes": ["testability"]}
        payload.update(extra)
        return payload

    def test_gap_acceptance_bound_to_check_identity(self):
        record, problems = review.gap_acceptance(
            self._gap(), ["testability"], 1, "t1", check_id="c1", check_anchor="a1")
        self.assertEqual(problems, [])
        self.assertEqual(record["check_id"], "c1")
        self.assertEqual(record["check_anchor"], "a1")

    def test_old_gap_file_without_check_identity_rejected(self):
        old = self._gap()
        old.pop("check_id")
        old.pop("check_anchor")
        record, problems = review.gap_acceptance(
            old, ["testability"], 1, "t1", check_id="c1", check_anchor="a1")
        self.assertIsNone(record)
        self.assertTrue(any(item.get("check_binding") for item in problems))

    def test_gap_acceptance_cannot_rebind_to_new_check(self):
        record, problems = review.gap_acceptance(
            self._gap(), ["testability"], 1, "t1", check_id="c2", check_anchor="a2")
        self.assertIsNone(record)
        self.assertTrue(any(item.get("check_binding") for item in problems))

    def _waiver(self, **extra):
        payload = {"by": "human:tester", "at": "2026-12-19T00:00:00Z",
                   "quote": "豁免不可用审查", "source": "user-declared", "round": 1,
                   "task": "t1", "check_id": "c1", "check_anchor": "a1"}
        payload.update(extra)
        return payload

    def test_waiver_bound_to_check_identity_and_rejects_rebind(self):
        record, problems = review.unavailable_waiver(
            self._waiver(), 1, "t1", check_id="c1", check_anchor="a1")
        self.assertEqual(problems, [])
        self.assertEqual(record["check_id"], "c1")
        self.assertEqual(record["check_anchor"], "a1")
        record2, problems2 = review.unavailable_waiver(
            self._waiver(), 1, "t1", check_id="c2", check_anchor="a2")
        self.assertIsNone(record2)
        self.assertTrue(any(item.get("reason") ==
                            "unavailable waiver check_id does not match the current Check"
                            for item in problems2))
        self.assertTrue(any(item.get("reason") ==
                            "unavailable waiver check_anchor does not match the current Check"
                            for item in problems2))

    def test_waiver_draft_placeholders_rejected(self):
        draft = self._waiver(by="TODO human:<来源>", quote="TODO（人的原话）")
        record, problems = review.unavailable_waiver(
            draft, 1, "t1", check_id="c1", check_anchor="a1")
        self.assertIsNone(record)
        self.assertTrue(any("placeholder" in item.get("reason", "") for item in problems))


if __name__ == "__main__":
    unittest.main()
