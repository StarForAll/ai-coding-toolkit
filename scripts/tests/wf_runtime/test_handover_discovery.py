"""Check、门禁和草稿共用的 TDD 适用性判据。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check  # noqa: E402


class TddScopeTest(unittest.TestCase):
    def test_single_predicate_variants(self):
        self.assertEqual(check.tdd_scope({"tdd": True}), (False, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": False}), (False, "code"))


if __name__ == "__main__":
    unittest.main()
