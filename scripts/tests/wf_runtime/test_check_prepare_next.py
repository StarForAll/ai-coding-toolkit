"""`task-check --prepare` 的下一步：失败证据已存时，不引导先写结论。

2026-12-10 复核：准备段正确保存了 failed，但 next 仍让人写 notes 再 --finalize；
定稿复用同一批结果必然 `WF_CHECK_FAILED`，等于先写一份马上作废的结论。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class PrepareNextTextTest(unittest.TestCase):
    def test_all_passed_points_to_finalize(self):
        text, failures = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed"},
            {"verification_id": "v2", "status": "passed"}])
        self.assertEqual(failures, [])
        self.assertIn("--finalize", text)

    def test_failed_verification_points_to_fix_and_rerun(self):
        text, failures = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed"},
            {"verification_id": "v2", "status": "failed", "evidence_ref": "log"}])
        self.assertEqual([item["verification_id"] for item in failures], ["v2"])
        self.assertIn("定位修复", text)
        self.assertIn("--prepare", text)
        self.assertNotIn("写好双轴 notes", text)

    def test_input_gaps_point_to_filling_inputs(self):
        text, failed = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed",
             "input_problems": [{"path": "fixtures/a.json", "reason": "missing"}]}])
        self.assertEqual([item["verification_id"] for item in failed], ["v1"])
        self.assertIn("缺少声明的本地输入", text)
        self.assertIn("补齐输入", text)
        self.assertNotIn("写好双轴 notes", text)

    def test_gaps_and_failures_are_both_reported(self):
        text, blocked = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed",
             "input_problems": [{"path": "fixtures/a.json", "reason": "missing"}]},
            {"verification_id": "v2", "status": "failed", "exit_code": 1}])
        self.assertEqual(sorted(item["verification_id"] for item in blocked), ["v1", "v2"])
        self.assertIn("v1", text)
        self.assertIn("v2", text)

    def test_light_tdd_points_to_notes_draft(self):
        text, _failed = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed"}], complexity="light", tdd=True)
        self.assertIn("TDD", text)
        self.assertIn("--review-notes-draft", text)
        self.assertIn("--finalize", text)

    def test_light_task_needs_no_review_notes(self):
        text, failed = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed"}], complexity="light")
        self.assertEqual(failed, [])
        self.assertIn("轻量任务可直接", text)
        self.assertNotIn("写好双轴 notes", text)

    def test_complex_task_notes_are_optional(self):
        text, _failed = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "passed"}], complexity="complex")
        self.assertIn("notes 可选", text)
        self.assertIn("--finalize", text)

    def test_not_run_counts_as_failure(self):
        text, failures = tasks.prepare_next_text([
            {"verification_id": "v1", "status": "not_run"}])
        self.assertEqual(len(failures), 1)
        self.assertIn("v1", text)


if __name__ == "__main__":
    unittest.main()
