"""批准产物集不能沿用旧分级的记录（P1：轻量升复杂后漏绑 design/implement）。

旧实现只要 `plan.artifact_names` 存在就原样返回；轻量批准过的任务 replan 成复杂后，
版本计算与后续核验仍只绑 PRD，design/implement 逃出批准面。显式给出当前分级时以分级为准。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class ArtifactNamesTest(unittest.TestCase):
    def test_explicit_complex_ignores_stale_light_record(self):
        task = {"plan": {"artifact_names": ["prd.md"]}}
        self.assertEqual(tasks.artifact_names_for(task, "complex"),
                         tasks.ALL_ARTIFACT_NAMES)

    def test_explicit_light_uses_prd_only(self):
        task = {"plan": {"artifact_names": list(tasks.ALL_ARTIFACT_NAMES)}}
        self.assertEqual(tasks.artifact_names_for(task, "light"), ("prd.md",))

    def test_approved_light_binds_only_prd(self):
        task = {"plan": {"complexity": "light", "artifact_names": list(tasks.ALL_ARTIFACT_NAMES)}}
        self.assertEqual(tasks.artifact_names_for(task), ("prd.md",))

    def test_recorded_names_cannot_reduce_complex_or_unknown_approval(self):
        for plan in ({"artifact_names": ["prd.md"]},
                     {"complexity": "complex", "artifact_names": ["prd.md"]}):
            with self.subTest(plan=plan):
                self.assertEqual(tasks.artifact_names_for({"plan": plan}), tasks.ALL_ARTIFACT_NAMES)


if __name__ == "__main__":
    unittest.main()
