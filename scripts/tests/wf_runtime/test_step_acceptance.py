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
                                             "文字验收" ]}}
        self.assertEqual(tasks.step_acceptance_problems(execution, {"acceptance": []})[0]["id"], "a1")
        self.assertEqual(tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": ["v1"]}]}), [])
        self.assertTrue(tasks.step_acceptance_problems(
            execution, {"acceptance": [{"id": "a1", "verification_ids": []}]}))

    def test_step_verifications_must_be_mirrored(self):
        execution = {"verifications": [{"id": "v1", "consume_at": "check"}]}
        self.assertEqual(tasks.step_verification_problems(execution, {"verifications": []})[0]["id"], "v1")
        self.assertEqual(tasks.step_verification_problems(
            execution, {"verifications": [{"id": "v1", "consume_at": "check"}]}), [])
        self.assertTrue(tasks.step_verification_problems(
            execution, {"verifications": [{"id": "v1", "consume_at": "finish"}]}))

    def test_text_acceptance_stays_guidance(self):
        execution = {"step": {"acceptance": ["文字验收"]}}
        self.assertEqual(tasks.step_acceptance_problems(execution, {"acceptance": []}), [])


if __name__ == "__main__":
    unittest.main()
