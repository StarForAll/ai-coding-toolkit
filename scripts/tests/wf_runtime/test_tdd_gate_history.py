"""TDD 门禁必须消费 `--run-verification` 记录的红运行。

Check 定稿段把 `execution.verification_runs` 并入历史红证据；归档门禁
`task.tdd-verified` 若只读 `check_history`，正常 TDD 路径会"Check pass 但归档被拒"，
形成稳定复现的死循环。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, fingerprint, gates  # noqa: E402


class TddGateHistoryTest(unittest.TestCase):
    def _task(self):
        verification = {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                        "cwd": ".", "required": True, "consume_at": "check"}
        digest = fingerprint.verification_digest(verification)
        red = {"verification_id": "v1", "verification_digest": digest, "status": "failed",
               "evidence_ref": "run-1", "exit_code": 1}
        green = {"verification_id": "v1", "verification_digest": digest, "status": "passed",
                 "evidence_ref": "check-log", "exit_code": 0}
        return {
            "id": "t-1",
            "plan": {"tdd": True, "tdd_applicability": "code",
                     "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                                     "verification_ids": ["v1"]}],
                     "verifications": [verification]},
            "check": {"commands": [green], "check_history": [],
                      "tdd_evidence": [{"assertion": "先红后绿",
                                        "red_command_ref": "v1", "green_command_ref": "v1",
                                        "red_reason": "行为缺失",
                                        "properties": {"可红": "是", "快速": "是",
                                                       "确定性": "是", "可无人执行": "是"}}]},
            "execution": {"verification_runs": [red]},
        }

    def test_run_verification_counts_as_red_history(self):
        satisfied, code, facts = gates.verify_step(None, self._task(), "task.tdd-verified")
        self.assertTrue(satisfied, (code, facts))

    def test_placeholder_properties_rejected(self):
        evidence = dict(self._task()["check"]["tdd_evidence"][0])
        evidence["properties"] = {"可红": "TODO（先红）", "确定性": "是",
                                  "快速": "是", "可无人执行": "是"}
        problem = check.tdd_evidence_problem([evidence], [], [])
        self.assertIsNotNone(problem)
        self.assertIn("placeholder", problem.get("reason", ""))

    def test_omitted_evidence_is_optional(self):
        """验收项未要求 TDD 证据时：完全不提供 `tdd_evidence` 归档门禁不阻断。"""
        task = self._task()
        task["plan"]["acceptance"] = []
        task["check"].pop("tdd_evidence")
        task["execution"] = {}
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertTrue(satisfied)
        self.assertIsNone(code)
        self.assertIn("未要求 TDD", facts.get("note"))

    def test_required_tdd_without_evidence_is_blocked(self):
        """批准规划明确要求 TDD（开启且 code）时，缺失证据仍阻断归档。"""
        task = self._task()
        task["check"].pop("tdd_evidence")
        task["execution"] = {}
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertIn("tdd_evidence", facts.get("reason"))

    def test_required_covered_ignores_invalid_optional_entry(self):
        """必需 v1 已覆盖时，附带缺红历史的可选 v2 条目只记事实、不阻断归档。"""
        task = self._task()
        v2 = {"id": "v2", "invocation": {"kind": "argv", "argv": ["true"]},
              "cwd": ".", "required": False, "consume_at": "check"}
        task["plan"]["verifications"].append(v2)
        digest2 = fingerprint.verification_digest(v2)
        task["check"]["commands"].append(
            {"verification_id": "v2", "verification_digest": digest2,
             "status": "passed", "exit_code": 0})
        optional = {"assertion": "v2 缺红运行", "red_command_ref": "v2",
                    "green_command_ref": "v2", "red_reason": "行为缺失",
                    "properties": {"可红": "是", "快速": "是",
                                   "确定性": "是", "可无人执行": "是"}}
        task["check"]["tdd_evidence"].append(optional)
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertTrue(satisfied, (code, facts))
        self.assertIsNone(code)
        problem = facts.get("tdd_evidence_problem") or {}
        self.assertEqual([item["index"] for item in problem.get("rejected") or []], [1])
        self.assertIn("附带", facts.get("note", ""))

    def test_required_missing_blocks_even_with_valid_optional_entry(self):
        """必需 v1 缺可采信证据时，即使附带有效可选 v2 证据也阻断归档。"""
        task = self._task()
        v2 = {"id": "v2", "invocation": {"kind": "argv", "argv": ["true"]},
              "cwd": ".", "required": False, "consume_at": "check"}
        task["plan"]["verifications"].append(v2)
        digest2 = fingerprint.verification_digest(v2)
        task["execution"]["verification_runs"].append(
            {"verification_id": "v2", "verification_digest": digest2,
             "status": "failed", "exit_code": 1})
        task["check"]["commands"].append(
            {"verification_id": "v2", "verification_digest": digest2,
             "status": "passed", "exit_code": 0})
        task["check"]["tdd_evidence"] = [{
            "assertion": "v2 红绿", "red_command_ref": "v2", "green_command_ref": "v2",
            "red_reason": "行为缺失",
            "properties": {"可红": "是", "快速": "是", "确定性": "是",
                           "可无人执行": "是"}}]
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertEqual(facts.get("uncovered_acceptance_groups"), [["v1"]])

    def test_optional_malformed_evidence_is_a_fact_not_a_block(self):
        """未要求 TDD 时，写了但不可采信的 tdd_evidence 只记未采信事实，不阻断归档。"""
        task = self._task()
        task["plan"]["acceptance"] = []
        task["check"]["tdd_evidence"] = ["not-an-object"]
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertTrue(satisfied)
        self.assertIsNone(code)
        self.assertTrue(facts.get("tdd_evidence_problem"))
        self.assertIn("未采信", facts.get("note"))

    def test_policy_switch_alone_does_not_block_optional_malformed(self):
        """只选择 TDD 策略（plan.tdd=true）不构成必要验收，畸形可选材料不阻断。"""
        task = self._task()
        task["plan"]["acceptance"] = []
        task["check"]["tdd_evidence"] = ["not-an-object"]
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertTrue(satisfied)
        self.assertIsNone(code)
        self.assertTrue(facts.get("tdd_evidence_problem"))

    def test_provided_evidence_without_red_history_is_blocked(self):
        """提供了证据就核形状：红引用在历史里找不到时不得当成有效红绿。"""
        task = self._task()
        task["execution"] = {}
        satisfied, code, facts = gates.verify_step(None, task, "task.tdd-verified")
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertTrue(facts.get("reason"))


if __name__ == "__main__":
    unittest.main()
