"""非法 debug_repeat_threshold 只作 warning，不阻断无关门禁。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates  # noqa: E402


class DebugThresholdLazyTest(unittest.TestCase):
    def test_invalid_value_returns_none_and_warns(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / ".wf" / "project-config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"debug_repeat_threshold": "not-a-number"}),
                              encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            self.assertIsNone(ctx.debug_threshold())
            self.assertTrue(any(item.get("reason") == "debug_repeat_threshold_invalid"
                                for item in ctx._extra_warnings))

    def test_default_threshold_still_works(self):
        self.assertEqual(gates.debug_pending({}, None)["pending"], [])


if __name__ == "__main__":
    unittest.main()
