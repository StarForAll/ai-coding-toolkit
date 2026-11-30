"""目标项目契约路径提示：命中给 unknown 而非 false（2026-11-30 盲审 5）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import scope  # noqa: E402


class ContractHintTest(unittest.TestCase):
    def test_api_db_public_are_unknown(self):
        for path in ("src/api/openapi.yaml", "db/migrations/0007.sql", "src/public/handler.py"):
            value, facts = scope.contract_surface_condition("/tmp", [path])
            self.assertEqual(value, "unknown", (path, facts))
            self.assertEqual(facts.get("fact"), "contract-surface-hint")

    def test_ordinary_source_is_not_hinted(self):
        value, facts = scope.contract_surface_condition("/tmp", ["src/main.py"])
        self.assertEqual(value, "false", facts)


if __name__ == "__main__":
    unittest.main()
