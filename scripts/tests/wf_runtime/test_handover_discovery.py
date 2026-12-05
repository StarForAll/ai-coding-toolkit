"""写权诊断出口、受控换绑与 TDD 谓词的唯一实现（2026-12-05 收敛）。

交接协议（begin/accept/cancel、receiver key、recovering 两段式）已删除；这里只保留：
1. 旧 handover 记录只作历史事实，出口指向 `bind --takeover` / `repair`；
2. 对象终态/暂停/未开工时同会话可直接换对象；
3. TDD 适用性谓词在 Check/门禁/draft 三处共用 `tdd_scope`。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, session  # noqa: E402


class RotationReadyTest(unittest.TestCase):
    """受控换绑：暂停/未开工/终态对象可直接换；在途对象仍要求先暂停。"""

    def _root(self, task):
        import json
        import os
        import tempfile
        root = tempfile.mkdtemp(prefix="wf-rotate-")
        directory = os.path.join(root, ".wf", "tasks", f"{task['id']}-task")
        os.makedirs(directory)
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        return root

    def test_not_started_task_can_be_left_for_later_bind(self):
        root = self._root({"id": "t-1", "status": "not_started", "paused": False})
        binding = {"object": {"kind": "task", "id": "t-1"}}
        self.assertTrue(session.object_rotation_ready(root, binding))

    def test_paused_in_progress_task_allows_rotation(self):
        root = self._root({"id": "t-1", "status": "in_progress", "paused": True})
        binding = {"object": {"kind": "task", "id": "t-1"}}
        self.assertTrue(session.object_rotation_ready(root, binding))

    def test_terminal_task_allows_rotation(self):
        root = self._root({"id": "t-1", "status": "archived", "paused": False})
        binding = {"object": {"kind": "task", "id": "t-1"}}
        self.assertTrue(session.object_rotation_ready(root, binding))

    def test_in_flight_unpaused_task_still_blocks(self):
        root = self._root({"id": "t-1", "status": "in_progress", "paused": False})
        binding = {"object": {"kind": "task", "id": "t-1"}}
        self.assertFalse(session.object_rotation_ready(root, binding))


class TddScopeTest(unittest.TestCase):
    def test_single_predicate_variants(self):
        self.assertEqual(check.tdd_scope({"tdd": True}), (True, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": False}), (False, "code"))
        # 已批准规划优先于存量 check；两边冲突时按 plan（check 只作缺键回退）
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "code"},
                                         {"tdd_applicability": "docs"}), (True, "code"))
        self.assertEqual(check.tdd_scope({"tdd": True, "tdd_applicability": "docs"},
                                         {"tdd_applicability": "code"}), (False, "docs"))
        self.assertEqual(check.tdd_scope({"tdd": True}, {"tdd_applicability": "investigation"}),
                         (False, "investigation"))


if __name__ == "__main__":
    unittest.main()
