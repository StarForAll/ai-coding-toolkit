"""目标项目契约路径提示：命中给 unknown 而非 false（2026-11-30 盲审 5）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import scope  # noqa: E402


class ContractHintTest(unittest.TestCase):
    def test_contract_root_prefixes_are_hints(self):
        # 2026-12-01（第十轮盲审 P1）：hint 目录条目回归**根前缀**（设计稿 §4.3 原文）——
        # api/**、db/migrations/** 只匹配根级目录；文件名形态（openapi 等）保留任意深度。
        # 2026-12-11：命中只作**提示**（hint），不再直接提出复杂——文件名不区分"改注释"与
        # "改调用方契约"，判定交 AI 看实际 diff、人在同一份批准决定里看到提示。
        for path in ("api/openapi.yaml", "db/migrations/0007.sql",
                     "src/api/openapi.yaml"):
            value, facts = scope.contract_surface_condition("/tmp", [path])
            self.assertEqual(value, "hint", (path, facts))
            self.assertEqual(facts.get("fact"), "contract-surface-hint")

    def test_root_public_is_not_hinted(self):
        # public/ 常是前端静态资源目录，不是对外契约（盲14 P2）。
        value, _facts = scope.contract_surface_condition("/tmp", ["public/logo.txt"])
        self.assertEqual(value, "false")

    def test_nested_public_is_not_hinted(self):
        value, facts = scope.contract_surface_condition("/tmp", ["src/public/handler.py"])
        self.assertEqual(value, "false", facts)

    def test_ordinary_source_is_not_hinted(self):
        value, facts = scope.contract_surface_condition("/tmp", ["src/main.py"])
        self.assertEqual(value, "false", facts)


if __name__ == "__main__":
    unittest.main()
