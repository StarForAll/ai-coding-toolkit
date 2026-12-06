"""非法 debug_repeat_threshold 必须阻断依赖它的判断（不能静默放宽门禁）。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates  # noqa: E402


class DebugThresholdLazyTest(unittest.TestCase):
    def test_invalid_value_blocks_with_capability_error(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / ".wf" / "project-config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"debug_repeat_threshold": "not-a-number"}),
                              encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            with self.assertRaises(cli.CliError) as caught:
                ctx.debug_threshold()
            self.assertEqual(getattr(caught.exception, "code", None), "WF_CAPABILITY_UNAVAILABLE")
            self.assertIn("debug_repeat_threshold",
                          json.dumps(getattr(caught.exception, "facts", {}) or {},
                                     ensure_ascii=False))

    def test_default_threshold_still_works(self):
        self.assertEqual(gates.debug_pending({}, None)["pending"], [])


if __name__ == "__main__":
    unittest.main()
