"""定义模板的最小形状必须真的能过校验（终审 P2-1/P2-2）。

缺陷形态：
1. 发行模板 `user-workflow.md` 的 step 示例缺 `type` 与验证三件套，照模板写必然
   `WF_DEFINITION_INVALID`；
2. 校验错误把扁平 `stored_in: {kind, ...}` 写成 `stored_in.task_plan.verification_id`
   这类不存在的嵌套路径，按提示改仍报同一错。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs, scope  # noqa: E402

TEMPLATE = REPO / "docs" / "workflows" / "wf" / "payload" / "templates" / "user-workflow.md"


def minimal_doc(stored_in=None):
    return {
        "format_version": 1,
        "workflow_id": "w",
        "content_version": 1,
        "purpose": "p",
        "applicability": "a",
        "inputs": {},
        "steps": [{
            "type": "task", "id": "s1", "title": "t", "task_kind": "ordinary", "goal": "g",
            "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
            "verifications": [{
                "id": "v1", "source": "current_plan", "consume_at": "check",
                "established_by": {"kind": "current_task"},
                "stored_in": stored_in or {"kind": "task_plan", "verification_id": "v1"}}],
        }],
        "completion": ["s1"],
    }


class DefinitionTemplateShapeTest(unittest.TestCase):
    def test_documented_shape_passes(self):
        self.assertEqual(runs.validate_definition(minimal_doc()), [])

    def test_template_keeps_required_keys(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn('"type":"task"', text)
        self.assertIn('"stored_in":{"kind":"task_plan"', text)
        self.assertIn('"consume_at":"check"', text)

    def test_nested_stored_in_message_names_flat_shape(self):
        problems = runs.validate_definition(
            minimal_doc({"task_plan": {"verification_id": "v1"}}))
        messages = " ".join(item.get("reason", "") for item in problems)
        self.assertNotIn("stored_in.task_plan.", messages)
        self.assertIn("stored_in {kind: task_plan", messages)


class OtherTaskControlRecordTest(unittest.TestCase):
    """其他在途任务的 `.wf/tasks/<dir>/` 是控制面，不是外来改动（终审 P2-3）。"""

    def test_sibling_task_record_is_control(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, ".wf/tasks/2026-x-task")
            path.mkdir(parents=True)
            (path / "task.json").write_text(json.dumps({"id": "2026-x"}), encoding="utf-8")
            self.assertTrue(scope._is_control_record(
                ".wf/tasks/2026-x-task/prd.md", "2026-y", root=root))

    def test_unparseable_dir_is_not_control(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root, ".wf/tasks/random")
            path.mkdir(parents=True)
            (path / "notes.txt").write_text("x", encoding="utf-8")
            self.assertFalse(scope._is_control_record(
                ".wf/tasks/random/notes.txt", "2026-y", root=root))


if __name__ == "__main__":
    unittest.main()
