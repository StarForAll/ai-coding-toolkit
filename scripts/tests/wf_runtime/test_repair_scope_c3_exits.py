"""R8（2026-12-12，阶段 B）：C3 的出口与阻断同源。

防的失败（阶段 A 证据）：C3 在归档门禁生效（`gates.final_gate` 用 `review.exiting_evidence`），
但 `exits_for` 不产出对应出口——AI 读到 `status --short` 只知道"缺什么"，不知道"能做什么"。

判据分档取 `review.split_unverifiable`（唯一实现）：
- 被 pass 判定覆盖的不可核报告 = 保管事实（`evidence_unavailable`），不给出口；
- 未判定/非 pass 轮 / 判定后才导入 = `undecided`，给 `restore_bytes`，任一条可放行时再加 `human_release`。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402

DIGEST = "sha256:" + "a" * 64


class RepairScopeC3ExitsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = SimpleNamespace(root=str(self.root),
                                   rule_version=lambda: "sha256:" + "0" * 64)

    def tearDown(self):
        self._tmp.cleanup()

    def _scope(self, task):
        """只核 C3 出口映射：Check/绑定判据由各自用例覆盖，这里固定为成立。"""
        with mock.patch("wflib.gates.check_validity",
                        return_value={"valid": True, "blockers": []}), \
                mock.patch("wflib.gates.review_binding",
                           return_value={"binding": True, "blockers": []}), \
                mock.patch.object(review, "launch_facts", return_value=[]):
            return review.repair_scope(self.ctx, task)

    def _task(self, *, complexity="light", result=None, rounds=None):
        return {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "check",
            "plan": {"complexity": complexity, "acceptance": [], "verifications": []},
            "check": {"id": "c1", "result": "pass", "anchor": {"check_anchor": "A"}},
            "reviews": {
                "launches": [{"round": 1, "slots": [{"slot": "s1"}], "temp_paths": []}],
                "imported": [{"round": 1, "slot": "s1", "agent": "pi",
                              "report_path": ".wf/tasks/t1/review/round-1/review-pi.md",
                              "report_digest": DIGEST, "anchor": {"check_anchor": "A"}}],
                "rounds": rounds or [],
                "result": result,
            },
        }

    @staticmethod
    def _actions(exits):
        return [(item["condition"], item["action"], item["round"])
                for item in exits if item["condition"] == "C3"]

    def test_undecided_evidence_gives_both_exits(self):
        facts = self._scope(self._task())
        self.assertEqual(self._actions(facts["exits"]),
                         [("C3", "restore_bytes", 1), ("C3", "human_release", 1)])
        # 与归档门禁同源：这一档就是 fail-closed 的输入。
        self.assertTrue(review.exiting_evidence(self.ctx, self._task()))

    def test_release_not_allowed_gives_only_restore_bytes(self):
        task = self._task(
            complexity="complex",
            result={"round": 1, "verdict": "pass", "check_id": "c1",
                    "imported": [{"slot": "s1"}]},
            # 判定当时的证据集合里没有这份报告（判定后才导入）：不被 pass 覆盖 → 仍 fail-closed。
            rounds=[{"round": 1, "verdict": "pass", "check_id": "c1",
                     "slots": ["s1"], "image": {}}])
        facts = self._scope(task)
        self.assertEqual(self._actions(facts["exits"]), [("C3", "restore_bytes", 1)])
        self.assertEqual(facts["undecided"][0]["release_allowed"], False)

    def test_pass_covered_evidence_is_only_a_custody_fact(self):
        task = self._task(
            result={"round": 1, "verdict": "pass", "check_id": "c1",
                    "imported": [{"slot": "s1"}], "image": {"s1": DIGEST}},
            rounds=[{"round": 1, "verdict": "pass", "check_id": "c1", "slots": ["s1"],
                     "image": {"s1": DIGEST}}])
        facts = self._scope(task)
        self.assertEqual(self._actions(facts["exits"]), [])
        self.assertEqual(len(facts["evidence_unavailable"]), 1)
        self.assertEqual(facts["undecided"], [])
        self.assertEqual(review.exiting_evidence(self.ctx, task), [])


if __name__ == "__main__":
    unittest.main()
