"""创建输入只承载已表态的步骤适用性（机制稿 §7.2/§7.3）。

必需步骤默认适用；可略步骤可声明 `applicable`/`skipped`，也可省略（`deferred`），
由首次推进时的 `skip.decision_point` 决定。省略不等于“推断适用”，也不要求人提前定案。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs  # noqa: E402

# `two` 是可略步骤（required=false + skip 声明）——只有这种步骤能被创建输入标成 skipped；
# 必需步骤（skip=null）被声明 skipped 属越权，另有用例（六轮审查 b-1）。
DOC = {"inputs": {}, "steps": [
    {"id": "one", "type": "human"},
    {"id": "two", "type": "task", "required": False,
     "skip": {"condition": "本次无该步", "decision_point": "one",
              "downstream": {"consumes": False}}},
]}


def _creation(steps):
    return {"definition_id": "demo", "definition_digest": "sha256:" + "a" * 64,
            "inputs": {}, "steps": steps}


class CreationStepsTest(unittest.TestCase):
    def test_full_declaration_passes(self):
        problems = runs.creation_problems(_creation({"one": "applicable", "two": "skipped"}), DOC)
        self.assertEqual(problems, [])

    def test_omitted_optional_step_is_deferred(self):
        # 可略步骤可以省略：省略不是“推断适用”，而是 deferred，由首次推进的判点决定。
        problems = runs.creation_problems(_creation({"one": "applicable"}), DOC)
        self.assertEqual(problems, [])
        self.assertEqual(runs._applicability({"steps": {"one": "applicable"}}, DOC)["two"],
                         "deferred")

    def test_omitted_required_step_defaults_applicable(self):
        doc = {"inputs": {}, "steps": [{"id": "must", "type": "task", "required": True,
                                        "skip": None}]}
        problems = runs.creation_problems(_creation({}), doc)
        self.assertEqual(problems, [])
        self.assertEqual(runs._applicability({"steps": {}}, doc)["must"], "applicable")

    def test_empty_steps_is_allowed(self):
        problems = runs.creation_problems(_creation({}), DOC)
        self.assertEqual(problems, [])

    def test_required_step_cannot_be_declared_skipped(self):
        doc = {"inputs": {}, "steps": [{"id": "must", "type": "task", "required": True,
                                        "skip": None}]}
        problems = runs.creation_problems(_creation({"must": "skipped"}), doc)
        self.assertTrue(any("required step cannot be declared skipped" in item["reason"]
                            for item in problems), problems)

    def test_undeclared_and_bad_value_still_rejected(self):
        problems = runs.creation_problems(_creation({"one": "applicable", "two": "maybe", "x": "applicable"}), DOC)
        reasons = " ".join(item["reason"] for item in problems)
        self.assertIn("undeclared step", reasons)
        self.assertIn("value must be one of", reasons)


if __name__ == "__main__":
    unittest.main()
