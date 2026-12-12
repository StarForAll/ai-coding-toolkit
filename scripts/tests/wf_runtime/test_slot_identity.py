"""R12（2026-12-12）：槽位声明退役后，`slot` 就是报告身份（文件名 token）。

历史：A1 曾把「声明槽位名」与「reviewer 名」当两个身份域，并按位置把报告分配到声明槽位。
2026-12-10 起不再声明审查份数（报告文件名 `review-<agent>.md` 即身份），2026-12-12（R12）
删除声明槽位的读取——两个身份域合一：`slot == agent == 文件名 token`。

本文件只锁这条不变量：旧 launch 里的 `slots` 不再参与分配，报告按自己的身份出现；
`slot_assignment` 退化为"槽位 = 身份"，不再做位置推导或 `reviewer_cli` 绑定。
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review  # noqa: E402

DIGEST = "sha256:" + "0" * 64


class FakeCtx:
    def __init__(self, root):
        self.root = str(root)


class SlotStatusTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = FakeCtx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def _status(self, record):
        with mock.patch.object(review, "staging_root",
                               lambda _ctx, _task_id: os.path.join(self.root, "staging")):
            return review.status_of_round(self.ctx, record)

    def test_legacy_declared_slots_are_ignored(self):
        """旧 launch 仍带 `slots`：状态页只列实际到场的报告身份，不按声明槽位分配。"""
        staging = Path(self.root) / "staging" / "round-1"
        staging.mkdir(parents=True)
        (staging / "review-codex.md").write_text(
            "<!-- wf-review-agent:v1 status=done -->\n", encoding="utf-8")
        record = {"id": "t1", "reviews": {
            "launches": [{"round": 1, "slots": [{"slot": "s1"}, {"slot": "s2"}]}],
            "imported": []}}
        facts = self._status(record)
        self.assertEqual([item["slot"] for item in facts["slots"]], ["codex"])
        self.assertNotIn("missing", facts)  # R12：没有"声明了但没到"的差集

    def test_imported_entry_slot_is_used_as_recorded(self):
        rel = "review/round-1/review-pi.md"
        path = Path(self.root) / rel
        path.parent.mkdir(parents=True)
        path.write_text("正文\n", encoding="utf-8")
        record = {"id": "t1", "reviews": {
            "launches": [{"round": 1}],
            "imported": [{"round": 1, "slot": "pi", "agent": "pi",
                          "report_path": rel,
                          "report_digest": records.file_digest(path)}]}}
        facts = self._status(record)
        self.assertEqual([item["slot"] for item in facts["slots"]], ["pi"])


class SlotAssignmentTest(unittest.TestCase):
    def test_assignment_is_identity(self):
        """R12（2026-12-12）：槽位即身份；launch 里残留的 `slots` 不再影响分配。"""
        launch = {"slots": [{"slot": "s1"}, {"slot": "s2"}]}
        imported = [{"slot": "pi", "agent": "pi"}, {"slot": "zcode", "agent": "zcode"}]
        bound = review.slot_assignment(launch, imported, ["codex"])
        self.assertEqual(sorted(bound), ["codex", "pi", "zcode"])
        for slot, entry in bound.items():
            self.assertEqual(entry["agent"], slot)

    def test_declared_slot_helpers_are_removed(self):
        """R12（2026-12-12）：份数声明整条链删除——不是"恒返回空"，而是没有这些入口。"""
        for name in ("declared_slots", "missing_declared_slots", "slot_shortfall"):
            self.assertFalse(hasattr(review, name), name)


if __name__ == "__main__":
    unittest.main()
