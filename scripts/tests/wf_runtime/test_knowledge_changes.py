"""知识变更条目的形状与派生（2026-11-30 盲审 5）。

task-knowledge 原先原样落库、两套 schema 不可互转只靠文字约束；现在：
- 提供 changes 时只接受当前 spec-update 形状（operation/old_paths/new_paths），
  缺 operation 或路径类型非法即拒绝；
- 未提供 changes 且任务有 spec-update 的 knowledge_activity 时，从活动事实派生。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class KnowledgeChangesShapeTest(unittest.TestCase):
    def test_old_action_path_shape_is_rejected_as_missing_operation(self):
        problems = tasks.knowledge_changes_problems(
            [{"action": "add", "path": ".wf/spec/rule.md", "reason": "x", "summary": "y"}])
        self.assertTrue(problems)
        self.assertIn("operation", problems[0]["reason"])

    def test_spec_update_shape_is_accepted(self):
        self.assertEqual(tasks.knowledge_changes_problems(
            [{"operation": "rename", "old_paths": [".wf/spec/a.md"],
              "new_paths": [".wf/spec/b.md"]}]), [])

    def test_missing_action_and_operation_is_rejected(self):
        problems = tasks.knowledge_changes_problems([{"path": ".wf/spec/a.md"}])
        self.assertTrue(problems and "operation" in problems[0]["reason"])

    def test_bad_path_array_is_rejected(self):
        problems = tasks.knowledge_changes_problems(
            [{"operation": "rename", "new_paths": [".wf/spec/b.md", 3]}])
        self.assertTrue(any("new_paths" in item["reason"] for item in problems))

    def test_non_object_is_rejected(self):
        self.assertTrue(tasks.knowledge_changes_problems(["x"]))

    def test_activity_derives_changes(self):
        task = {"knowledge_activity": [
            {"operation": "spec.update", "changes": [
                {"operation": "add", "old_paths": [], "new_paths": [".wf/spec/rule.md"]},
                {"operation": "disable", "old_paths": [".wf/spec/old.md"], "new_paths": []}]}]}
        derived = tasks.knowledge_changes_from_activity(task)
        self.assertEqual([item["operation"] for item in derived], ["add", "disable"])
        self.assertEqual(derived[0]["new_paths"], [".wf/spec/rule.md"])

    def test_no_activity_derives_empty(self):
        self.assertEqual(tasks.knowledge_changes_from_activity({}), [])


if __name__ == "__main__":
    unittest.main()


class KnowledgeGateCrossCheckTest(unittest.TestCase):
    """2026-11-30 盲审 F4：no-update 与 knowledge_activity 矛盾时门禁拒绝。"""

    def test_no_update_with_spec_update_activity_is_rejected(self):
        from wflib import gates
        task = {"id": "t1", "plan": {"version": "v"},
                "curation": [],
                "knowledge": {"decision": "no-update", "changes": [], "evidence": []},
                "knowledge_activity": [{"operation": "spec.update", "changes": [
                    {"operation": "add", "old_paths": [], "new_paths": [".wf/spec/x.md"]}]}]}
        satisfied, code, facts = gates.verify_step(None, task, "task.knowledge-disposed")
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_SEMANTIC_DECISION")
        self.assertTrue(facts.get("knowledge_activity_changes"))

    def test_no_update_without_activity_passes(self):
        from wflib import gates
        task = {"id": "t1", "plan": {"version": "v"},
                "curation": [],
                "knowledge": {"decision": "no-update", "changes": [], "evidence": []}}
        satisfied, code, _facts = gates.verify_step(None, task, "task.knowledge-disposed")
        self.assertTrue(satisfied)
        self.assertIsNone(code)
