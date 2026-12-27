"""盲审 r8 的机制修复（2026-12-02）。

覆盖：定义声明的验证不能被计划改成可选、existing_project 的调用必须与项目文件一致、
skip.downstream 的细粒度 consumer（动作/验证 id）在推进时可命中。

原「单 reviewer 接受按 plan_version 绑定」一组已随跨轮复用机制一起退役（2026-12-08：
接受记录退为纯留痕，判定不消费它；见 `test_single_reviewer_task_scope.py` 的新契约）。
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
             "stored_in": {"kind": "project_file", "path": "docs/qa.md", "verification_id": "v1"},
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


if __name__ == "__main__":
    unittest.main()
