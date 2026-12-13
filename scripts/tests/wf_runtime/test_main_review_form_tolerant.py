"""主会话复核的形制容错：只把表单形制降为 warnings，覆盖缺口仍硬拒（P2）。

防的失败：打回多因 sources/finding_refs/report_review 的形状，而不是审查质量；
`--form-tolerant` 让这些形状问题可见但不阻断判定，覆盖缺口/未关闭 blocking 仍硬拒。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


def _payload(reliance="bad"):
    axes = {axis: {"conclusion": "uncovered", "basis": "", "sources": [],
                   "finding_refs": []} for axis in review.REVIEW_AXES}
    return {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1, "axes": axes,
            "report_review": [{"slot": "s1", "reliance": reliance, "notes": "x"}],
            "finding_review": []}


class MainReviewFormTolerantTest(unittest.TestCase):
    def _validate(self, payload, tolerant):
        return review.validate_main_review(
            payload, task_id="t1", round_no=1, imported=[{"slot": "s1"}],
            findings=[], open_blocking=[], axis_reports={}, by="k",
            form_tolerant=tolerant)

    def test_form_only_problem_becomes_warning(self):
        record, problems, semantic = self._validate(_payload(), True)
        self.assertEqual(problems, [])
        self.assertEqual(semantic, [])
        self.assertTrue(record["form_warnings"])
        self.assertIn("reliance", record["form_warnings"][0]["reason"])
        self.assertEqual(record["form_warnings"][0]["tier"], "form")

    def test_form_problem_still_blocks_without_flag(self):
        record, problems, _semantic = self._validate(_payload(), False)
        self.assertIsNone(record)
        self.assertTrue(any("reliance" in item["reason"] for item in problems))

    def test_unknown_protocol_is_rejected_even_with_full_shape(self):
        payload = _payload()
        payload["protocol"] = "wf-main-v999"
        record, problems, _semantic = self._validate(payload, True)
        self.assertIsNone(record)
        self.assertTrue(any("protocol" in item["reason"] for item in problems))

    def test_cli_default_is_tolerant_and_has_no_strict_flag(self):
        from wflib import cli

        self.assertNotIn("--strict-form", cli.COMMAND_BOOL_FLAGS["review-decide"])
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/cli.py").read_text(encoding="utf-8")
        self.assertIn("form_tolerant=True", source)

    def test_coverage_gap_still_blocks_even_when_tolerant(self):
        payload = _payload(reliance="primary")
        payload["axes"]["range"] = {"conclusion": "pass", "basis": "ok",
                                    "sources": [], "finding_refs": []}
        record, problems, _semantic = self._validate(payload, True)
        self.assertIsNone(record)
        self.assertTrue(any("requires at least one source" in item["reason"]
                            for item in problems))


if __name__ == "__main__":
    unittest.main()
