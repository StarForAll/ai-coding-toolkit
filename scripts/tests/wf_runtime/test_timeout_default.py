"""验证命令默认必须有上界（终审 P3-3）。

0 仍合法，但只能是显式 opt-in；发行缺省改为 1800 秒，避免一条挂起的开工验证
把项目锁一起卡死。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import config  # noqa: E402


class TimeoutDefaultTest(unittest.TestCase):
    def test_default_is_1800(self):
        self.assertEqual(config.DEFAULTS["verification_timeout_seconds"], 1800)
        self.assertEqual(config.skeleton()["verification_timeout_seconds"], 1800)

    def test_zero_is_explicit_opt_in(self):
        value, problem = config.value_of({"verification_timeout_seconds": 0}, [],
                                         "verification_timeout_seconds")
        self.assertIsNone(problem)
        self.assertEqual(value, 0)

    def test_missing_key_falls_back_to_1800(self):
        value, problem = config.value_of(None, [], "verification_timeout_seconds")
        self.assertIsNone(problem)
        self.assertEqual(value, 1800)


if __name__ == "__main__":
    unittest.main()
