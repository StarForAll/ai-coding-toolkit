"""归档快速路径必须覆盖"批准绑定的实际 PRD"（2026-12-10 复核）。

`check_identity` 与 Check 锚点都取自任务记录/交付内容指纹，PRD 本身不在交付集里。
只比这两项时，Git hook 在提交窗口改了 PRD 也会被判"未变"，快速路径跳过本应报
`WF_APPROVAL_MISSING` 的步骤面复核。本用例把前两项钉成常量，只改 PRD，断言状态仍变。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, tasks  # noqa: E402

PRD = """# t

<!-- wf-plan:v1 -->
````json
{"schema_version": 1, "touch_paths": ["src/**"],
 "acceptance": [{"id": "a1", "statement": "ok", "verification_ids": []}],
 "verifications": []}
````
"""


class ArchiveStateGuardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_dir = self.root / ".wf/tasks/t1-alpha"
        self.task_dir.mkdir(parents=True)
        (self.task_dir / "prd.md").write_text(PRD, encoding="utf-8")
        records.write_json(self.task_dir / "task.json", {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "finish",
            "plan": {"complexity": "light", "tdd": False}})
        self.task = {"id": "t1", "plan": {"complexity": "light", "tdd": False}}
        self.ctx = mock.Mock()
        self.ctx.root = str(self.root)

    def _state(self):
        # 记录侧身份与交付锚点钉成常量：只剩 PRD 能改变状态，正是要锁的场景。
        with mock.patch.object(tasks, "check_identity", return_value={"fixed": True}), \
                mock.patch.object(tasks, "current_check_anchor", return_value={"fixed": True}):
            return tasks._archive_state(self.ctx, self.task)

    def test_prd_change_changes_the_state_even_when_record_and_anchor_are_stable(self):
        before = self._state()
        (self.task_dir / "prd.md").write_text(
            PRD.replace('"statement": "ok"', '"statement": "changed"'), encoding="utf-8")
        after = self._state()
        self.assertNotEqual(before, after)
        self.assertNotEqual(before["plan_version"], after["plan_version"])
        self.assertEqual(before["identity"], after["identity"])
        self.assertEqual(before["anchor"], after["anchor"])

    def test_unchanged_prd_keeps_the_state(self):
        self.assertEqual(self._state(), self._state())


if __name__ == "__main__":
    unittest.main()
