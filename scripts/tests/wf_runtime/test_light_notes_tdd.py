"""轻量任务的双轴可省，但 TDD 证据仍要能从 notes 读（2026-12-10）。

- 只带 `tdd_evidence`、不写双轴的 notes 对轻量任务是合法输入（缺轴按“未要求”）；
- 复杂任务仍然要求双轴结论；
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
                "tdd_evidence": {"red_command_ref": "v1", "green_command_ref": "v1"}}

    def test_light_notes_with_only_tdd_evidence_are_accepted(self):
        parsed, problem = check._parse_review_notes(self._write(self._base()), light=True)
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["tdd_evidence"]["red_command_ref"], "v1")

    def test_light_notes_with_todo_axes_are_treated_as_missing(self):
        """按草稿原样保留 TODO 轴、只补 TDD 证据：轻量任务应接受。"""
        data = self._base()
        data["standard"] = {"conclusion": "TODO（pass|fail|undecided）",
                            "basis": "TODO（依据）"}
        data["requirement"] = {"conclusion": "TODO（pass|fail|undecided）",
                               "basis": "TODO（依据）"}
        parsed, problem = check._parse_review_notes(self._write(data), light=True)
        self.assertIsNone(problem, problem)
        self.assertEqual(parsed["mode"], "not_required")
        self.assertEqual(parsed["tdd_evidence"]["green_command_ref"], "v1")

    def test_complex_notes_still_require_axes(self):
        parsed, problem = check._parse_review_notes(self._write(self._base()), light=False)
        self.assertIsNone(parsed)
        self.assertIn("standard axis", problem["reason"])

    def test_docs_applicability_is_not_tdd_required(self):
        required, applicability = check.tdd_scope({"tdd": True,
                                                   "tdd_applicability": "docs"})
        self.assertFalse(required)
        self.assertEqual(applicability, "docs")


if __name__ == "__main__":
    unittest.main()
