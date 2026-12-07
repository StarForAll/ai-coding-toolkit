"""写权诊断出口、受控换绑与 TDD 谓词的唯一实现（2026-12-05 收敛）。

交接协议（begin/accept/cancel、receiver key、recovering 两段式）已删除；这里只保留：
1. 旧 handover 记录只作历史事实，出口指向 `bind --takeover` / `repair`；
2. 对象终态/暂停/未开工时同会话可直接换对象；
3. TDD 适用性谓词在 Check/门禁/draft 三处共用 `tdd_scope`。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, session  # noqa: E402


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
