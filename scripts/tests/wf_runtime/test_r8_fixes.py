"""盲审 r8 的机制修复（2026-12-02）。

覆盖：定义声明的验证不能被计划改成可选、existing_project 的调用必须与项目文件一致、
skip.downstream 的细粒度 consumer（动作/验证 id）在推进时可命中、单 reviewer 残余风险
接受按 plan_version 绑定（replan 换验收后不沿用）。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, review, runs, tasks  # noqa: E402


def _verification(**overrides):
    entry = {"id": "v1", "source": "existing_project",
             "established_by": {"kind": "project"},
             "stored_in": {"kind": "project_file", "path": "docs/qa.md"},
             "consume_at": "check",
             "invocation": {"kind": "argv", "argv": ["python3", "-m", "pytest"], "cwd": "."}}
    entry.update(overrides)
    return entry


class StepVerificationMirrorTest(unittest.TestCase):
    def test_optional_plan_entry_is_rejected(self):
        execution = {"verifications": [_verification()]}
        plan = {"verifications": [{"id": "v1", "required": False, "consume_at": "check"}]}
        problems = tasks.step_verification_problems(execution, plan)
        self.assertTrue(any("cannot be optional" in item.get("reason", "") for item in problems),
                        problems)

    def test_existing_project_invocation_must_match(self):
        with tempfile.TemporaryDirectory() as root:
            spec_dir = Path(root) / "docs"
            spec_dir.mkdir()
            block = {"schema_version": 1,
                     "verifications": [{"id": "v1", "invocation": {"kind": "argv",
                                                                   "argv": ["python3", "-m", "pytest"],
                                                                   "cwd": "."},
                                        "consume_at": "check"}]}
            (spec_dir / "qa.md").write_text(
                "<!-- wf-verifications:v1 -->\n```json\n" + json.dumps(block) + "\n```\n",
                encoding="utf-8")
            execution = {"verifications": [_verification()]}
            good = {"verifications": [{"id": "v1", "consume_at": "check",
                                       "invocation": {"kind": "argv",
                                                      "argv": ["python3", "-m", "pytest"], "cwd": "."}}]}
            bad = {"verifications": [{"id": "v1", "consume_at": "check",
                                      "invocation": {"kind": "argv",
                                                     "argv": ["echo", "other"], "cwd": "."}}]}
            self.assertEqual([p for p in tasks.step_verification_problems(execution, good, root)
                              if "invocation differs" in p.get("reason", "")], [])
            problems = tasks.step_verification_problems(execution, bad, root)
            self.assertTrue(any("invocation differs" in item.get("reason", "") for item in problems),
                            problems)

    def test_existing_project_input_refs_must_match(self):
        """来源声明的 input_refs 也是检查身份：只比 argv/cwd 会漏掉 fixture 漂移。"""
        with tempfile.TemporaryDirectory() as root:
            spec_dir = Path(root) / "docs"
            spec_dir.mkdir()
            refs = [{"from": "project", "path": "fixtures/a.txt"}]
            block = {"schema_version": 1,
                     "verifications": [{"id": "v1",
                                        "invocation": {"kind": "argv",
                                                       "argv": ["python3", "-m", "pytest"],
                                                       "cwd": "."},
                                        "input_refs": refs,
                                        "consume_at": "check"}]}
            (spec_dir / "qa.md").write_text(
                "<!-- wf-verifications:v1 -->\n```json\n" + json.dumps(block) + "\n```\n",
                encoding="utf-8")
            execution = {"verifications": [_verification()]}
            good = {"verifications": [{"id": "v1", "consume_at": "check",
                                       "invocation": {"kind": "argv",
                                                      "argv": ["python3", "-m", "pytest"],
                                                      "cwd": "."},
                                       "input_refs": refs}]}
            bad = {"verifications": [{"id": "v1", "consume_at": "check",
                                      "invocation": {"kind": "argv",
                                                     "argv": ["python3", "-m", "pytest"],
                                                     "cwd": "."},
                                      "input_refs": [{"from": "project",
                                                      "path": "fixtures/b.txt"}]}]}
            self.assertEqual([p for p in tasks.step_verification_problems(execution, good, root)
                              if "input_refs differ" in p.get("reason", "")], [])
            problems = tasks.step_verification_problems(execution, bad, root)
            self.assertTrue(any("input_refs differ" in item.get("reason", "")
                                for item in problems), problems)

    def test_check_uses_same_invocation_identity(self):
        with tempfile.TemporaryDirectory() as root:
            spec_dir = Path(root) / "docs"
            spec_dir.mkdir()
            block = {"schema_version": 1,
                     "verifications": [{"id": "v1", "invocation": {"kind": "argv",
                                                                   "argv": ["python3", "-m", "pytest"],
                                                                   "cwd": "."},
                                        "consume_at": "check"}]}
            (spec_dir / "qa.md").write_text(
                "<!-- wf-verifications:v1 -->\n```json\n" + json.dumps(block) + "\n```\n",
                encoding="utf-8")
            plan = {"verifications": [{"id": "v1", "consume_at": "check",
                                       "invocation": {"kind": "argv",
                                                      "argv": ["echo", "other"], "cwd": "."}}]}
            task = {"id": "t1", "plan": plan,
                    "execution": {"step": {"step_id": "build"},
                                  "verifications": [_verification()]}}

            class _Ctx:
                pass

            ctx = _Ctx()
            ctx.root = root
            contract = check.check_step_contract(ctx, task, plan, [])
            self.assertIn("declared_verification_not_in_plan",
                          [item["kind"] for item in contract["problems"]])
            self.assertTrue(any("invocation differs" in item.get("reason", "")
                                for item in contract["problems"][0]["verifications"]))


class SkipConsumerTest(unittest.TestCase):
    def test_action_and_verification_consumer_ids_hit(self):
        doc = {"steps": [{"id": "compute",
                          "skip": {"decision_point": "p", "condition": "c",
                                   "downstream": [
                                       {"consumer": "validate-file", "mode": "unused"},
                                       {"consumer": "run-tests", "mode": "replacement",
                                        "replacement": {"from": "project", "path": "x"}}]}}]}
        source = doc["steps"][0]
        self.assertIsNotNone(runs._declared_alternative(doc, source, "validate-file"))
        self.assertIsNotNone(runs._declared_alternative(doc, source, ["compute", "validate-file"]))
        self.assertIsNone(runs._declared_alternative(doc, source, "nope"))


class AcceptancePlanVersionTest(unittest.TestCase):
    def _reviews(self, plan_version):
        decision = {"by": "human:lead", "at": "2026-12-02T00:00:00Z", "quote": "q",
                    "source": "user-declared", "residual_risk": "接受只审一轮", "round": 1,
                    "task": "t1"}
        record, problems = review.single_reviewer_acceptance(decision, 1, "t1",
                                                             plan_version=plan_version)
        self.assertFalse(problems, problems)
        return {"launches": [{"round": 1, "submitted_scope": {"diff": {"paths": ["a.py"]}}},
                             {"round": 2, "submitted_scope": {"diff": {"paths": ["a.py"]}}}],
                "single_reviewer_acceptances": [record]}

    def test_same_paths_same_plan_reuses(self):
        reviews = self._reviews("sha256:" + "a" * 64)
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1],
                                                  plan_version="sha256:" + "a" * 64)
        self.assertEqual([item["round"] for item in prior], [1])

    def test_replan_on_same_paths_requires_new_signature(self):
        reviews = self._reviews("sha256:" + "a" * 64)
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1],
                                                  plan_version="sha256:" + "b" * 64)
        self.assertEqual(prior, [])


if __name__ == "__main__":
    unittest.main()
