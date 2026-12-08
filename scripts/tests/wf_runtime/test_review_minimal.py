"""S2：最小审查报告/主会话复核的协议兼容。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


class MinimalReportTest(unittest.TestCase):
    def payload(self, **overrides):
        data = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": 1,
                "check-anchor": {"check_id": "c1", "check_anchor": "sha256:x"},
                "verdict": "pass", "findings": []}
        data.update(overrides)
        return data

    def test_skeleton_uses_minimal_protocol(self):
        text = review.report_skeleton("t1", 1, {"id": "c1"}, "sha256:x", minimal=True)
        self.assertIn(review.MINIMAL_PROTOCOL, text)
        # 2026-12-08：骨架给 axes 占位（空 = 未覆盖）；不写也不拒判，但写了才算覆盖声明。
        self.assertIn('"axes"', text)
        self.assertIn('"conclusion": ""', text)

    def test_valid_minimal_report_has_no_problems(self):
        result = review.report_input_problems(self.payload())
        self.assertEqual(result["checks"]["minimal"], [])
        self.assertEqual(result["verdict"], "pass")

    def test_minimal_requires_evidence_and_unique_ids(self):
        result = review.report_input_problems(self.payload(findings=[
            {"id": "f1", "severity": "blocking", "statement": "x"},
            {"id": "f1", "severity": "suggestion", "statement": "y", "evidence": "z"},
        ]))
        reasons = [item["reason"] for item in result["checks"]["minimal"]]
        self.assertIn("finding requires evidence", reasons)
        self.assertIn("finding id must be unique", reasons)

    def test_minimal_report_is_not_required_to_declare_materials(self):
        """导入端对最小报告跳过材料身份必填；身份仍由入口在导入时登记（unbound）。"""
        result = review.report_input_problems(
            self.payload(), materials_identity="sha256:" + "a" * 64,
            materials_required=True)
        self.assertEqual(result["checks"]["minimal"], [])
        self.assertNotIn("materials", result["checks"])

    def test_minimal_axes_are_normalized_for_internal_decide(self):
        normalized = review.normalize_minimal_report(self.payload())
        self.assertEqual(set(normalized["axes"]), set(review.REVIEW_AXES))


class MinimalMainReviewTest(unittest.TestCase):
    def test_minimal_main_review_is_normalized(self):
        payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1,
                   "findings": [], "verdict": "pass"}
        record, problems, semantic = review.validate_main_review(
            payload, task_id="t1", round_no=1,
            imported=[{"slot": "s1"}, {"slot": "s2"}], findings=[],
            open_blocking=[], axis_reports={
                "s1": {axis: {"conclusion": "pass", "basis": "minimal"}
                       for axis in review.REVIEW_AXES},
                "s2": {axis: {"conclusion": "pass", "basis": "minimal"}
                       for axis in review.REVIEW_AXES}}, by="main")
        self.assertEqual(problems, [])
        self.assertEqual(semantic, [])
        self.assertEqual(record["coverage"]["uncovered"], [])


if __name__ == "__main__":
    unittest.main()
