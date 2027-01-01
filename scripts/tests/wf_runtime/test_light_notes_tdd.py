"""双轴自审可省，绑定有效的 TDD 证据仍要能从 notes 读。

- 只带 `tdd_evidence`、不写双轴的 notes 对所有任务合法（缺轴按“未要求”）；
- 显式给出的轴仍须合法；轴字段问题只作 `review_notes_problem` 事实，不否决必需 TDD 证据；
- `tdd_applicability=docs` 时 `tdd_scope` 的 required 为 false（文档任务不该被要红绿）。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check  # noqa: E402

DIGEST = "sha256:" + "a" * 64


class LightNotesTest(unittest.TestCase):
    def _write(self, payload):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                          encoding="utf-8")
        self.addCleanup(Path(tmp.name).unlink)
        with tmp:
            json.dump(payload, tmp)
        return tmp.name

    def _base(self):
        return {"content_digest": DIGEST, "check_anchor": DIGEST,
                "tdd_evidence": [{"red_command_ref": "v1", "green_command_ref": "v1"}]}

    def test_light_notes_with_only_tdd_evidence_are_accepted(self):
        parsed, problem = check._parse_review_notes(self._write(self._base()))
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["tdd_evidence"][0]["red_command_ref"], "v1")

    def test_light_notes_with_todo_axes_are_treated_as_missing(self):
        """按草稿原样保留 TODO 轴、只补 TDD 证据：轻量任务应接受。"""
        data = self._base()
        data["standard"] = {"conclusion": "TODO（pass|fail|undecided）",
                            "basis": "TODO（依据）"}
        data["requirement"] = {"conclusion": "TODO（pass|fail|undecided）",
                               "basis": "TODO（依据）"}
        parsed, problem = check._parse_review_notes(self._write(data))
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["tdd_evidence"][0]["green_command_ref"], "v1")

    def test_complex_notes_with_only_tdd_evidence_are_accepted(self):
        parsed, problem = check._parse_review_notes(self._write(self._base()))
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["tdd_evidence"][0]["red_command_ref"], "v1")
        self.assertNotIn("standard", parsed)
        self.assertNotIn("requirement", parsed)

    def test_docs_applicability_is_not_tdd_required(self):
        required, applicability = check.tdd_scope({"tdd": True,
                                                   "tdd_applicability": "docs"})
        self.assertFalse(required)
        self.assertEqual(applicability, "docs")

    def test_fail_and_undecided_conclusions_are_valid_input(self):
        """自审结论不阻断 Check：valid fail/undecided 由解析接受，由 Check 只按验证/验收判定。"""
        data = self._base()
        data["standard"] = {"conclusion": "undecided", "basis": "标准轴依据"}
        data["requirement"] = {"conclusion": "fail", "basis": "需求轴依据"}
        parsed, problem = check._parse_review_notes(self._write(data))
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["standard"]["conclusion"], "undecided")
        self.assertEqual(parsed["requirement"]["conclusion"], "fail")

    def test_placeholder_basis_is_rejected_but_tdd_evidence_survives(self):
        """骨架 TODO 依据不得入双轴档；绑定有效的 TDD 证据仍保留给 Check。"""
        for conclusion in ("pass", "fail", "undecided"):
            data = self._base()
            data["standard"] = {"conclusion": conclusion, "basis": "TODO（依据：规范）"}
            data["requirement"] = {"conclusion": "pass", "basis": "实际依据"}
            parsed, problem = check._parse_review_notes(self._write(data))
            self.assertIsNotNone(parsed, conclusion)
            self.assertIn("placeholder", problem["reason"], conclusion)
            self.assertEqual(parsed["mode"], "not_required")
            self.assertEqual(parsed["notes_problem"], problem)
            self.assertEqual(parsed["tdd_evidence"][0]["green_command_ref"], "v1")
            self.assertNotIn("standard", parsed)
            self.assertNotIn("requirement", parsed)

    def test_missing_axis_is_optional_but_malformed_axis_is_a_problem(self):
        data = self._base()
        data["standard"] = {"conclusion": "pass", "basis": "实际依据"}
        parsed, problem = check._parse_review_notes(self._write(data))
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["standard"]["conclusion"], "pass")

        data["standard"] = ["pass"]
        parsed, problem = check._parse_review_notes(self._write(data))
        self.assertIsNotNone(parsed)
        self.assertIn("standard axis", problem["reason"])
        self.assertEqual(parsed["tdd_evidence"][0]["red_command_ref"], "v1")
        self.assertNotIn("standard", parsed)

    def test_non_object_axis_is_reported_not_crashing(self):
        """轴值可以是任意 JSON：非对象必须变成输入问题，不能把公开入口打成 exit 70。"""
        for axis in ("standard", "requirement"):
            for bad in (["pass"], "pass", True):
                data = self._base()
                other = "requirement" if axis == "standard" else "standard"
                data[other] = {"conclusion": "pass", "basis": "b"}
                data[axis] = bad
                parsed, problem = check._parse_review_notes(self._write(data))
                self.assertIsNotNone(parsed, (axis, bad))
                self.assertIn(f"{axis} axis", problem["reason"], (axis, bad))
                self.assertIsNone(problem.get("conclusion"), (axis, bad))
                self.assertEqual(parsed["tdd_evidence"][0]["green_command_ref"], "v1")


if __name__ == "__main__":
    unittest.main()
