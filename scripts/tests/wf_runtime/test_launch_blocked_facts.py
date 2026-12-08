"""B3：`blocked` 是组标签，不能遮住它概括的事实行。

历史缺陷：`launch_facts` 算了 `review_report_problems` 与独立性资格函数，却只留下
`blocked` 里的 token（report_invalid / anchor_stale / material_missing /
insufficient_reviewers / implementer_overlap）。人看到 `anchor_stale` 不知道是**哪一份**
报告的锚点失效，看到 `insufficient_reviewers` 也不知道差在哪。

现在每个 launch 条目在 `blocked` 旁边并排给出 `problems`（报告/锚点问题）与
独立性提示（现为 `advisory`，2026-12-08 起不再阻断），标签与事实同屏。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import gates, records, review  # noqa: E402

SAVED = "sha256:" + "a" * 64
DRIFT = "sha256:" + "b" * 64


class FakeCtx:
    def __init__(self, root):
        self.root = str(root)

    def rule_version(self):
        return "rules-v1"


def write_report(root, slot):
    relative = f"review/round-1/review-{slot}.md"
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"protocol": "wf-review-v1", "task-id": "t1", "round": 1,
            "review-time": "2026-11-11T00:00:00.000000Z", "review-focus": "x",
            "check-anchor": {"check_id": "c1", "check_anchor": SAVED},
            "read-scope": ["pkg/**"],
            "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**",
                               ".wf/tasks/**"],
            "scope-exceptions": [], "axes": {name: "pass" for name in review.REVIEW_AXES},
            "findings": [], "verdict": "pass"}
    path.write_text(review.REPORT_MARKER + "\n\n```json\n"
                    + json.dumps(body, ensure_ascii=False) + "\n```\n", encoding="utf-8")
    return relative, records.file_digest(path)


class BlockedFactsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = FakeCtx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def task(self, agents, implementation="dsh", declared=2):
        imported = []
        for agent in agents:
            relative, digest = write_report(self.root, agent)
            imported.append({"round": 1, "slot": agent, "agent": agent,
                             "report_path": relative, "report_digest": digest,
                             "anchor": {"check_id": "c1", "check_anchor": SAVED}})
        return {"id": "t1", "reviews": {
            "launches": [{"round": 1, "implementation_cli": implementation,
                          "slots": [{"slot": f"s{i + 1}"} for i in range(declared)]}],
            "imported": imported, "dispositions": []}}

    def facts(self, task, anchor=SAVED):
        with mock.patch.object(review, "_current_anchor", return_value=(anchor, {})), \
                mock.patch.object(gates, "check_result_problems", return_value=[]):
            return review.launch_facts(self.ctx, task)[0]

    def test_anchor_stale_token_comes_with_the_facts(self):
        entry = self.facts(self.task(["pi", "zcode"]), anchor=DRIFT)
        self.assertIn("anchor_stale", entry["blocked"])
        self.assertTrue(any("anchor does not match" in item["reason"]
                            for item in entry["problems"]), entry["problems"])
        self.assertEqual({item["slot"] for item in entry["problems"]}, {"pi", "zcode"})

    def test_independence_advisory_carries_guidance(self):
        entry = self.facts(self.task(["codex"], implementation="codex", declared=1))
        # 2026-12-08：独立性全部只作提示，不进 blocked（阻断面只剩报告/锚点事实）。
        self.assertEqual(entry["blocked"], [])
        kinds = [item["kind"] for item in entry["advisory"]]
        self.assertEqual(kinds, ["single_reviewer", "implementer_overlap"])
        self.assertTrue(all(item.get("guidance") for item in entry["advisory"]))

    def test_clean_round_has_empty_fact_rows(self):
        entry = self.facts(self.task(["pi", "zcode"]))
        self.assertEqual(entry["blocked"], [])
        self.assertEqual(entry["problems"], [])
        self.assertEqual(entry["advisory"], [])


if __name__ == "__main__":
    unittest.main()


class MissingDeclaredSlotTest(unittest.TestCase):
    """2026-12-08 评审点 3：未到的槽位只来自 launch 声明（发现式导入也要能报差集）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = FakeCtx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def task(self, agents, declared=2):
        imported = []
        for agent in agents:
            relative, digest = write_report(self.root, agent)
            imported.append({"round": 1, "slot": f"s{len(imported) + 1}", "agent": agent,
                             "report_path": relative, "report_digest": digest,
                             "anchor": {"check_id": "c1", "check_anchor": SAVED}})
        return {"id": "t1", "reviews": {
            "launches": [{"round": 1, "implementation_cli": "dsh",
                          "slots": [{"slot": f"s{i + 1}"} for i in range(declared)]}],
            "imported": imported, "dispositions": []}}

    def advisory(self, task):
        with mock.patch.object(review, "_current_anchor", return_value=(SAVED, {})), \
                mock.patch.object(review, "staging_root",
                                  lambda _ctx, _task: os.path.join(self.root, "staging")):
            return review.launch_facts(self.ctx, task)[0]["advisory"]

    def test_discovered_form_reports_missing_declared_slot(self):
        kinds = {item["kind"]: item for item in self.advisory(self.task(["pi"]))}
        self.assertIn("slots_not_arrived", kinds)
        self.assertEqual(kinds["slots_not_arrived"]["missing"], ["s2"])

    def test_all_slots_arrived_has_no_slot_advisory(self):
        kinds = [item["kind"] for item in self.advisory(self.task(["pi", "zcode"]))]
        self.assertNotIn("slots_not_arrived", kinds)
