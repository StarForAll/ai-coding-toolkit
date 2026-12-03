"""目标项目契约路径提示：命中给 unknown 而非 false（2026-11-30 盲审 5）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import scope  # noqa: E402


class ContractHintTest(unittest.TestCase):
    def test_contract_root_prefixes_are_unknown(self):
        # 2026-12-01（第十轮盲审 P1）：hint 目录条目回归**根前缀**（设计稿 §4.3 :229 原文）——
        # api/**、public/**、db/migrations/** 只匹配根级目录；文件名形态（openapi 等）保留任意深度。
        # src/public/handler.py 不再命中（src/public 是前端静态资源目录，非部署 public/——
        # 第二轮 P4 误升根因）；根级 public/handler.py 仍命中。
        for path in ("api/openapi.yaml", "db/migrations/0007.sql",
                     "src/api/openapi.yaml"):
            value, facts = scope.contract_surface_condition("/tmp", [path])
            self.assertEqual(value, "unknown", (path, facts))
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
