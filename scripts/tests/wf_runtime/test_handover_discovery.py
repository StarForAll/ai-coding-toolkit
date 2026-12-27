"""Check、门禁和草稿共用的 TDD 适用性判据。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check  # noqa: E402


class TddScopeTest(unittest.TestCase):
    def test_single_predicate_variants(self):
        self.assertEqual(check.tdd_scope({"tdd": True}), (True, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": False}), (False, "code"))
        # 已批准规划优先于存量 check；两边冲突时按 plan（check 只作缺键回退）
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "code"},
                                         {"tdd_applicability": "docs"}), (True, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"},
                                         {"tdd_applicability": "code"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": True}, {"tdd_applicability": "investigation"}),
                         (False, "investigation"))


if __name__ == "__main__":
    unittest.main()
