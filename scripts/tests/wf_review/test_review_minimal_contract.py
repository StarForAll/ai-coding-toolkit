"""裁剪后的审查协议：只核报告/锚点/基本字段/blocking/verdict/主会话复核。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


class MinimalReviewProtocolTest(unittest.TestCase):
    def test_minimal_report_without_axes_or_read_scope(self):
        payload = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": 1,
                   "check-anchor": {"check_id": "c1", "check_anchor": "sha256:" + "a" * 64},
                   "verdict": "pass", "findings": []}
        shared = review.report_input_problems(payload)
        self.assertFalse(any(shared["checks"].values()), shared["checks"])
        self.assertEqual(shared["verdict"], "pass")

    def test_read_scope_is_optional_and_not_validated(self):
        payload = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": 1,
                   "check-anchor": {"check_id": "c1", "check_anchor": "sha256:" + "a" * 64},
                   "read-scope": ["/absolute", "anything"],
                   "verdict": "pass", "findings": []}
        shared = review.report_input_problems(payload)
        self.assertFalse(any(shared["checks"].values()), shared["checks"])

    def test_blocking_finding_still_requires_assertion_ref(self):
        payload = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": 1,
                   "check-anchor": {"check_id": "c1", "check_anchor": "sha256:" + "a" * 64},
                   "verdict": "fail",
                   "findings": [{"id": "b1", "severity": "blocking",
                                 "statement": "broken", "evidence": "x"}]}
        shared = review.report_input_problems(payload)
        self.assertTrue(shared["checks"].get("finding-refs"))

    def test_main_review_minimal_fields_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.json"
            path.write_text(json.dumps({"task": "t1", "round": 1,
                                        "main_findings": []}), encoding="utf-8")
            # 直接调用校验：不再要求五轴/逐报告/逐 finding 字段
            payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1}
            from wflib import records
            record, problems, semantic = review.validate_main_review(
                payload, task_id="t1", round_no=1, imported=[],
                findings=[], open_blocking=[], axis_reports={}, by="human:test",
                discovery=True)
            self.assertEqual(problems, [])
            self.assertEqual(semantic, [])
            self.assertIsNotNone(record)
            self.assertIn("axes", record)
            self.assertIn("report_review", record)
            self.assertIn("finding_review", record)

    def test_main_review_protocol_is_required(self):
        for payload in (
            {"task": "t1", "round": 1},
            {"protocol": "wf-main-unknown", "task": "t1", "round": 1},
        ):
            record, problems, semantic = review.validate_main_review(
                payload, task_id="t1", round_no=1, imported=[],
                findings=[], open_blocking=[], axis_reports={}, by="human:test")
            self.assertIsNone(record)
            self.assertTrue(problems or semantic)

    def test_explicit_fail_without_blocking_is_rejected(self):
        payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1,
                   "verdict": "fail", "main_findings": []}
        record, problems, semantic = review.validate_main_review(
            payload, task_id="t1", round_no=1, imported=[],
            findings=[], open_blocking=[], axis_reports={}, by="human:test")
        self.assertIsNone(record)
        self.assertTrue(problems or semantic)

    def test_explicit_fail_with_blocking_is_recorded_fail(self):
        payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1, "verdict": "fail",
                   "main_findings": [{"id": "m1", "severity": "blocking",
                                      "statement": "x", "basis": "b",
                                      "assertion_ref": "t:src/x.py"}]}
        record, problems, semantic = review.validate_main_review(
            payload, task_id="t1", round_no=1, imported=[],
            findings=[], open_blocking=[], axis_reports={}, by="human:test")
        self.assertEqual((problems, semantic), ([], []))
        self.assertEqual(record["verdict"], "fail")

    def test_explicit_pass_with_open_blocking_is_rejected(self):
        payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1,
                   "verdict": "pass", "main_findings": []}
        record, problems, semantic = review.validate_main_review(
            payload, task_id="t1", round_no=1, imported=[],
            findings=[{"round": 1, "slot": "s1", "finding_id": "b1",
                       "severity": "blocking"}],
            open_blocking=[{"round": 1, "slot": "s1", "finding_id": "b1",
                            "severity": "blocking"}],
            axis_reports={}, by="human:test")
        self.assertIsNone(record)
        self.assertTrue(problems or semantic)

    def test_closure_needs_no_evidence_prefix(self):
        self.assertEqual(review.verified_closure_problems([], {}, [], 1), [])


if __name__ == "__main__":
    unittest.main()
