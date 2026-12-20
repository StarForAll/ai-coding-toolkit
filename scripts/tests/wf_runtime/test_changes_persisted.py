"""`changes-persisted` 已从 required 步骤移出（2026-12-11），只保留为归档提交后的后置核验。

历史缺陷：只要存在待提交路径就返回 `WF_WIP_UNRESOLVED`——即使本任务已经拿到覆盖这些
路径的提交授权。现在分三种事实：
- 有待提交路径、**没有**提交授权 → `WF_COMMIT_NOT_AUTHORIZED`（先拿授权）；
- 有授权但**没覆盖全** → `WF_WIP_UNRESOLVED`（列出未覆盖路径）；
- 有授权且**全覆盖** → `WF_ACTION_INCOMPLETE`（提交发生在 archive 内；不再有
  `fulfilled_by`/`resumable` 这层解释）。
归档提交之后仍有待交付路径时，`cmd_archive` 把它映射为 `WF_PERSISTENCE_FAILED`。
"""

import re
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks as tasks_mod  # noqa: E402


class ChangesPersistedFactTest(unittest.TestCase):
    def facts(self, pending, grants):
        task = {"id": "t1", "commit_grants": [{"subject": grant} for grant in grants]}
        with mock.patch.object(tasks_mod, "pending_delivery_paths", return_value=list(pending)):
            return tasks_mod.changes_persisted_fact(None, task)

    def test_nothing_pending_is_satisfied(self):
        satisfied, code, facts = self.facts([], [])
        self.assertTrue(satisfied)
        self.assertIsNone(code)
        self.assertEqual(facts, {"paths": []})

    def test_pending_without_grant_asks_for_authorization(self):
        satisfied, code, facts = self.facts(["pkg/a.py"], [])
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_COMMIT_NOT_AUTHORIZED")
        self.assertEqual(facts["pending_paths"], ["pkg/a.py"])

    def test_grant_that_does_not_cover_stays_unresolved(self):
        satisfied, code, facts = self.facts(["pkg/a.py", "docs/b.md"], ["pkg/**"])
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_WIP_UNRESOLVED")
        self.assertEqual(facts["uncovered_paths"], ["docs/b.md"])

    def test_full_coverage_is_committed_by_archive(self):
        satisfied, code, facts = self.facts(["pkg/a.py", "docs/b.md"],
                                            ["pkg/**", "docs/b.md"])
        self.assertFalse(satisfied)              # 提交前仍未完成……
        self.assertEqual(code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(sorted(facts["pending_paths"]), ["docs/b.md", "pkg/a.py"])
        self.assertNotIn("fulfilled_by", facts)
        self.assertNotIn("resumable", facts)

    def test_step_is_not_in_required_projection(self):
        from wflib import gates

        ids = [item[0] for item in gates.TASK_STEP_SPECS]
        self.assertNotIn("task.changes-persisted", ids)
        self.assertNotIn("task.changes-persisted", gates.RULE_CLASS_STEPS)

    def test_archive_maps_unpersisted_paths_to_failure(self):
        source = Path(tasks_mod.__file__).read_text(encoding="utf-8")
        self.assertIn('"WF_PERSISTENCE_FAILED"', source)
        # 后置核验收敛成一处实现：归档把**实际业务提交**传给同一函数（R1）。
        flat = re.sub(r"\s+", " ", source)
        self.assertIn(
            "changes_persisted_fact( ctx, task, business_commit, expected_paths=", flat)
        self.assertNotIn('gates.verify_step(\n                ctx, task, "task.changes-persisted")', source)

    def test_coverage_matching_is_shared_and_exact(self):
        self.assertEqual(tasks_mod.uncovered_commit_paths(["pkg/a.py"], ["pkg/**"]), [])
        self.assertEqual(tasks_mod.uncovered_commit_paths(["pkg/a.py"], ["pkg/a.py"]), [])
        self.assertEqual(tasks_mod.uncovered_commit_paths(["pkg/a.py"], ["other/**"]), ["pkg/a.py"])


if __name__ == "__main__":
    unittest.main()
