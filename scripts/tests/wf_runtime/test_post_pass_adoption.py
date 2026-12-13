"""R9（2026-12-12，阶段 B）：审查通过后采纳建议，不强制新轮。

防的失败（dogfood 第 5 轮 finding f4）：审查 pass 后采纳一条 suggestion 也要改一行，
每次修改都让锚点失效 → 必须开新一轮（8 轮审查、16 份报告）。收敛为：记录一次
`post_pass_adoption`（绑定 pass 轮、旧 Check、新 Check、被采纳 finding id），重跑 Check 后
C4 继续成立；超出建议范围（blocking / AI 自发现 / 扩面）仍要求新 Check + 新轮。

机制只核可核的部分（六条，见 `tasks.post_pass_adoption_record`）；"改动是否真的只覆盖建议"
由 `basis` 与人/Check 承担——这是已声明的残余风险。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import gates, records, tasks  # noqa: E402

ANCHOR = "sha256:" + "c" * 64
DECIDED_AT = "2026-12-12T00:00:00.000000Z"


def _report(findings):
    body = {"protocol": "wf-review-min-v1", "task-id": "t1", "round": 2,
            "check-anchor": {"check_id": "c1", "check_anchor": ANCHOR},
            "read-scope": ["materials"], "axes": {}, "findings": findings,
            "verdict": "pass"}
    return ("<!-- wf-review-agent:v1 status=done -->\n<!-- wf-review-report:v1 -->\n\n"
            "```json\n" + json.dumps(body, ensure_ascii=False) + "\n```\n")


class PostPassAdoptionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1"
        (self.task_dir / "review" / "round-2").mkdir(parents=True)
        report = self.task_dir / "review" / "round-2" / "review-pi.md"
        report.write_text(_report([
            {"id": "f2", "severity": "suggestion", "statement": "命名可更清楚",
             "evidence": "pkg/a.py:3"},
            {"id": "f4", "severity": "blocking", "statement": "缺边界用例",
             "evidence": "pkg/a.py:9", "assertion_ref": "a:1"},
        ]), encoding="utf-8")
        self.report_rel = ".wf/tasks/t1/review/round-2/review-pi.md"
        self.ctx = SimpleNamespace(root=str(self.root), session=lambda: {"provider": "wf",
                                                                        "source": "dsh"})
        self.task = {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "finish",
            "plan": {"complexity": "complex"},
            "check": {"id": "c3", "result": "pass", "anchor": {"check_anchor": ANCHOR}},
            "reviews": {
                "launches": [{"round": 1}, {"round": 2}],
                "last_round": 2,
                "imported": [{"round": 2, "slot": "s1", "agent": "pi",
                              "report_path": self.report_rel,
                              "report_digest": records.file_digest(self.root / self.report_rel),
                              "anchor": {"check_id": "c1", "check_anchor": ANCHOR}}],
                "rounds": [{"round": 2, "verdict": "pass", "check_id": "c1",
                            "anchor": {"check_id": "c1", "check_anchor": ANCHOR},
                            "slots": ["s1"], "image": {"s1": records.file_digest(
                                self.root / self.report_rel)},
                            "decided_at": DECIDED_AT}],
                "result": {"round": 2, "verdict": "pass", "check_id": "c1",
                           "anchor": {"check_id": "c1", "check_anchor": ANCHOR},
                           "decided_at": DECIDED_AT,
                           "imported": [{"slot": "s1",
                                         "report_digest": records.file_digest(
                                             self.root / self.report_rel)}]},
            },
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _record(self, payload, check=None):
        return tasks.post_pass_adoption_record(self.ctx, self.task, payload,
                                               check or {"id": "c4"})

    def test_suggestion_adoption_is_recorded_with_engine_filled_ids(self):
        entry = self._record({"round": 2, "finding_ids": ["f2"],
                              "basis": "只改了 f2 提到的命名，无其它改动",
                              "passed_check_id": "forged"})
        self.assertEqual(entry["round"], 2)
        self.assertEqual(entry["passed_check_id"], "c1")     # 入口取，不信自报
        self.assertEqual(entry["check_id"], "c4")
        self.assertEqual(entry["passed_anchor"], ANCHOR)
        self.assertEqual(entry["anchor"], None)
        self.assertEqual(entry["finding_ids"], ["f2"])
        self.assertTrue(entry["by"].startswith("ai:"))
        self.assertEqual(entry["at"], entry["at"])

    def test_round_without_anchor_is_rejected(self):
        """轮次缺 anchor 时拒绝采纳，不能写出 passed_anchor=null。"""
        self.task["reviews"]["rounds"][0].pop("anchor", None)
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f2"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_blocking_finding_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f4"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("blocking", caught.exception.facts["reason"])

    def test_unknown_finding_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f9"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")

    def test_round_without_pass_is_rejected(self):
        self.task["reviews"]["rounds"][0]["verdict"] = "fail"
        self.task["reviews"]["result"]["verdict"] = "fail"
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f2"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("pass", caught.exception.facts["reason"])

    def test_conflicting_severity_across_reports_is_rejected_without_order_dependence(self):
        second_rel = ".wf/tasks/t1/review/round-2/review-pi2.md"
        second = self.root / second_rel
        second.write_text(_report([
            {"id": "f2", "severity": "blocking", "statement": "另一份报告判 blocking",
             "evidence": "pkg/a.py:3", "assertion_ref": "a:1"},
        ]), encoding="utf-8")
        self.task["reviews"]["imported"].append({
            "round": 2, "slot": "s2", "agent": "pi2", "report_path": second_rel,
            "report_digest": records.file_digest(second),
            "anchor": {"check_id": "c1", "check_anchor": ANCHOR}})
        self.task["reviews"]["rounds"][0]["image"]["s2"] = records.file_digest(second)
        self.task["reviews"]["rounds"][0]["slots"].append("s2")
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f2"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("conflicting severities", caught.exception.facts["reason"])
        self.assertEqual({row["slot"] for row in caught.exception.facts["occurrences"]},
                         {"s1", "s2"})

    def test_second_adoption_in_the_same_round_may_be_recorded(self):
        """R5：同轮可重记录/合并；不再"每轮只一条"硬拒。"""
        self.task["reviews"]["post_pass_adoptions"] = [
            {"round": 2, "passed_check_id": "c1", "passed_anchor": ANCHOR,
             "check_id": "c4", "anchor": None,
             "finding_ids": ["f2"], "basis": "x", "at": "2026-12-12T01:00:00.000000Z"}]
        entry = self._record({"round": 2, "finding_ids": ["f2"], "basis": "y"})
        self.assertEqual(entry["finding_ids"], ["f2"])

    def test_superseded_round_is_rejected(self):
        self.task["reviews"]["rounds"].append({"round": 3, "verdict": "pass",
                                               "check_id": "c9", "decided_at": DECIDED_AT})
        with self.assertRaises(tasks.TaskError) as caught:
            self._record({"round": 2, "finding_ids": ["f2"], "basis": "x"})
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(caught.exception.facts["latest_decided_round"], 3)


class ReviewBindingAdoptionTest(unittest.TestCase):
    """门禁侧：采纳记录让 C4 继续成立；没有记录仍按"需新轮"拒绝。"""

    def _task(self, adoption=None):
        return {
            "id": "t1", "status": "in_progress", "phase": "finish",
            "plan": {"complexity": "complex"},
            "check": {"id": "c4", "result": "pass", "anchor": {"check_anchor": "NEW"}},
            "reviews": {
                "last_round": 2,
                "launches": [{"round": 2}],
                "imported": [{"round": 2, "slot": "s1", "report_digest": "sha256:" + "b" * 64}],
                "rounds": [{"round": 2, "verdict": "pass", "check_id": "c1",
                            "anchor": {"check_anchor": "OLD"},
                            "slots": ["s1"], "image": {"s1": "sha256:" + "b" * 64}}],
                "result": {"round": 2, "verdict": "pass", "check_id": "c1",
                           "anchor": {"check_anchor": "OLD"},
                           "decided_at": "2026-12-12T00:00:00.000000Z",
                           "imported": [{"slot": "s1", "report_digest": "sha256:" + "b" * 64}]},
                **({"post_pass_adoptions": [adoption]} if adoption else {}),
            },
        }

    def test_adoption_keeps_c4_binding(self):
        adoption = {"round": 2, "passed_check_id": "c1", "passed_anchor": "OLD",
                    "check_id": "c4", "anchor": "NEW",
                    "finding_ids": ["f2"], "basis": "只改了建议涉及的命名",
                    "at": "2026-12-12T01:00:00.000000Z"}
        facts = gates.review_binding(SimpleNamespace(root="."), self._task(adoption))
        self.assertTrue(facts["binding"])
        self.assertEqual(facts["facts"]["basis"], "post_pass_adoption")

    def test_without_adoption_a_new_round_is_still_required(self):
        facts = gates.review_binding(SimpleNamespace(root="."), self._task())
        self.assertFalse(facts["binding"])
        self.assertEqual(facts["blockers"], ["check_id_changed"])

    def test_adoption_recorded_before_the_decision_does_not_bind(self):
        adoption = {"round": 2, "passed_check_id": "c1", "passed_anchor": "OLD",
                    "check_id": "c4", "anchor": "NEW",
                    "finding_ids": ["f2"], "basis": "x",
                    "at": "2026-12-11T00:00:00.000000Z"}
        facts = gates.review_binding(SimpleNamespace(root="."), self._task(adoption))
        self.assertFalse(facts["binding"])


if __name__ == "__main__":
    unittest.main()
