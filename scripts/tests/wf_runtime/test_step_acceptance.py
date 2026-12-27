"""定义步骤 goal/acceptance 进入任务契约，并在批准时核结构化验收的镜像。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs, tasks  # noqa: E402


class StepAcceptanceTest(unittest.TestCase):
    def test_contract_carries_goal_and_acceptance(self):
        step = {"id": "s1", "type": "task", "goal": "完成 X",
                "acceptance": [{"id": "a1", "statement": "X 可核", "verification_ids": ["v1"]},
                               "文字验收（指引）"],
                "actions": [], "verifications": []}
        contract = runs.step_contract({}, step, run_id="r1",
                                      run={"definition": {"digest": "sha256:x"}},
                                      workflow_id="wf-x")
        self.assertEqual(contract["step"]["goal"], "完成 X")
        self.assertEqual(contract["step"]["acceptance"][0]["id"], "a1")

    def test_structured_acceptance_must_be_mirrored(self):
        execution = {"step": {"acceptance": [{"id": "a1", "verification_ids": ["v1"]},
                                             "文字验收"]},
                     "verifications": [{"id": "v1", "consume_at": "check",
                                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
        self.assertEqual(tasks.step_acceptance_problems(execution, {"acceptance": []})[0]["id"], "a1")
        self.assertEqual(tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": ["v1"]}]}), [])
        self.assertTrue(tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": []}]}))

    def test_step_verifications_must_be_mirrored(self):
        execution = {"verifications": [{"id": "v1", "consume_at": "check",
                                        "stored_in": {"kind": "task_plan", "verification_id": "v1"}}]}
        self.assertEqual(tasks.step_verification_problems(execution, {"verifications": []})[0]["id"], "v1")
        self.assertEqual(tasks.step_verification_problems(
            execution, {"verifications": [{"id": "v1", "consume_at": "check"}]}), [])
        self.assertTrue(tasks.step_verification_problems(
            execution, {"verifications": [{"id": "v1", "consume_at": "finish"}]}))

    def test_external_source_defaults_resolve_before_task_contract_is_consumed(self):
        for source, stored in [("existing_project", {"kind": "project_file", "path": "qa.md"}),
                               ("prior_step", {"kind": "step_output", "step_id": "upstream"})]:
            with self.subTest(source=source):
                step = {"id": "s1", "verifications": [{"id": "v1", "source": source,
                                                        "stored_in": stored, "consume_at": "finish"}]}
                execution = runs.step_contract({}, step, run_id="r1",
                                               run={"definition": {}}, workflow_id="wf-x")
                self.assertNotIn("verification_id", stored)
                self.assertEqual(execution["verifications"][0]["stored_in"].get("verification_id"), "v1")
                self.assertEqual(tasks.step_verification_problems(
                    execution, {"verifications": [{"id": "v1", "consume_at": "finish"}]}), [])

    def test_verification_mirror_uses_resolved_landing_id(self):
        # 2026-12-01 人裁：声明 id 是定义侧身份，plan 只认 stored_in 落点 id。
        execution = {"verifications": [{"id": "v1", "consume_at": "check",
                                        "stored_in": {"kind": "task_plan",
                                                      "verification_id": "pv1"}}]}
        self.assertEqual(tasks.step_verification_problems(
            execution, {"verifications": [{"id": "pv1", "consume_at": "check"}]}), [])
        missing = tasks.step_verification_problems(
            execution, {"verifications": [{"id": "v1", "consume_at": "check"}]})
        self.assertEqual(missing[0]["resolved"], "pv1")
        mismatch = tasks.step_verification_problems(
            execution, {"verifications": [{"id": "pv1", "consume_at": "finish"}]})
        self.assertEqual(mismatch[0]["resolved"], "pv1")

    def test_acceptance_references_resolve_to_landing(self):
        # 2026-12-01 人裁：验收引用定义侧声明 id，比对前解析到落点 id（r9 #31）。
        execution = {
            "step": {"acceptance": [{"id": "a1", "verification_ids": ["v1"]}]},
            "verifications": [{"id": "v1", "consume_at": "check",
                               "stored_in": {"kind": "task_plan", "verification_id": "pv1"}}],
        }
        self.assertEqual(tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": ["pv1"]}]}), [])
        missing = tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": ["v1"]}]})
        self.assertEqual(missing[0]["required"], ["pv1"])

    def test_text_acceptance_stays_guidance(self):
        execution = {"step": {"acceptance": ["文字验收"]}}
        self.assertEqual(tasks.step_acceptance_problems(execution, {"acceptance": []}), [])


if __name__ == "__main__":
    unittest.main()
