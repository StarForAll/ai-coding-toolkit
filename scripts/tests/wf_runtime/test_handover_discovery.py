"""Check、门禁和草稿共用的 TDD 适用性判据。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check  # noqa: E402


class TddScopeTest(unittest.TestCase):
    def test_single_predicate_variants(self):
        # 只选择 TDD 策略不构成必要验收（不再由 plan.tdd 推导硬门禁）。
        self.assertEqual(check.tdd_scope({"tdd": True}), (False, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "investigation"}),
                         (False, "investigation"))
        self.assertEqual(check.tdd_scope({"tdd": False}), (False, "code"))
        required_plan = {"tdd": True, "acceptance": [
            {"id": "a1", "requires_tdd_evidence": True, "verification_ids": ["v1"]}]}
        self.assertEqual(check.tdd_scope(required_plan), (True, "code"))
        self.assertEqual(check.tdd_required_verification_ids(required_plan), ["v1"])


if __name__ == "__main__":
    unittest.main()
