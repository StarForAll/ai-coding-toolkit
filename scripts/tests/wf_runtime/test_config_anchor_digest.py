"""提醒口径配置不进检查锚点（2026-12-07）。

`debug_repeat_threshold` / `spec_verify_days` 只影响提醒与到期提示，不参与任何 Check
判定。D2（整份配置纳入锚点）保留，但这两项按其自身的"提醒口径"定位排除：修正提醒配置
不该让别的任务重跑 Check。其余键（含新增键）仍逐键参与，避免白名单漏失效。

区分力：把排除清单去掉，`test_reminder_keys_do_not_change_the_digest` 即红。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check  # noqa: E402


class ConfigAnchorDigestTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / ".wf").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, payload):
        path = self.root / ".wf" / "project-config.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    def test_reminder_keys_do_not_change_the_digest(self):
        self._write({"schema_version": 1, "debug_repeat_threshold": 3,
                     "spec_verify_days": 90, "verification_timeout_seconds": 600})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "debug_repeat_threshold": 5,
                     "spec_verify_days": 30, "verification_timeout_seconds": 600})
        self.assertEqual(check.config_anchor_digest(self.root), before)

    def test_other_keys_still_change_the_digest(self):
        self._write({"schema_version": 1, "verification_timeout_seconds": 600})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "verification_timeout_seconds": 900})
        self.assertNotEqual(check.config_anchor_digest(self.root), before)

    def test_unknown_keys_participate(self):
        """新增键默认参与锚点（黑名单而非白名单）：不以"没登记"为由静默放行。"""
        self._write({"schema_version": 1, "some_future_knob": "a"})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "some_future_knob": "b"})
        self.assertNotEqual(check.config_anchor_digest(self.root), before)

    def test_missing_file_is_none(self):
        self.assertIsNone(check.config_anchor_digest(self.root))

    def test_unparsable_config_binds_bytes(self):
        """读不出时退回字节摘要：坏配置的每次改动仍使旧 Check 失效。"""
        path = self.root / ".wf" / "project-config.json"
        path.write_text("{not json", encoding="utf-8")
        before = check.config_anchor_digest(self.root)
        self.assertIsNotNone(before)
        path.write_text("{not json ", encoding="utf-8")
        self.assertNotEqual(check.config_anchor_digest(self.root), before)


if __name__ == "__main__":
    unittest.main()