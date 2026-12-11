"""不参与判定的配置不进检查锚点（2026-12-07 / 2026-12-10）。

`debug_repeat_threshold` / `spec_verify_days`（提醒口径）与 `spec_output_codepoints`
（spec 读取/输出预算）只影响提示与一次显示多少正文，不参与任何 Check 判定。D2（整份配置
纳入锚点）保留，但这三项按其"不改变门禁结论"的定位排除：别人调大输出预算不该让本任务
重跑 Check。其余键（含新增键）仍逐键参与，避免白名单漏失效。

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

    def test_spec_budget_does_not_change_the_digest(self):
        """读取预算只影响一次显示多少正文；调大它不该让无关任务的 Check 失效。"""
        self._write({"schema_version": 1, "spec_output_codepoints": 12000})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "spec_output_codepoints": 40000})
        self.assertEqual(check.config_anchor_digest(self.root), before)

    def test_planning_default_does_not_change_the_digest(self):
        """tdd_default 只在批准时解析为 plan.tdd；已批准任务的实际要求已固化。"""
        self._write({"schema_version": 1, "tdd_default": False})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "tdd_default": True})
        self.assertEqual(check.config_anchor_digest(self.root), before)

    def test_hint_and_cadence_keys_do_not_change_the_digest(self):
        """R3（2026-12-11）：提示/巡检节奏/回收观察键只产提醒，不改变门禁结论。"""
        self._write({"schema_version": 1, "split_line_hint": 120,
                     "inspection_every_tasks": 10, "spec_reclaim_tasks": 30})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "split_line_hint": 400,
                     "inspection_every_tasks": 3, "spec_reclaim_tasks": 90})
        self.assertEqual(check.config_anchor_digest(self.root), before)

    def test_verification_timeout_still_binds_the_anchor(self):
        """它改变单条命令的通过/失败（超时即 failed），所以必须参与锚点。"""
        self._write({"schema_version": 1, "split_line_hint": 120,
                     "verification_timeout_seconds": 60})
        before = check.config_anchor_digest(self.root)
        self._write({"schema_version": 1, "split_line_hint": 120,
                     "verification_timeout_seconds": 120})
        self.assertNotEqual(check.config_anchor_digest(self.root), before)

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