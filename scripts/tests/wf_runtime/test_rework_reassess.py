"""P1-5/6：返工与挂起复评的判定（机制稿 §6.2）。

本文件核**可机械判定**的部分：
- 返工集合 = 所有 `rework_of=T` 的活动与归档记录；
- 复评四条条件的逐条事实（挂起 / 集合非空 / 集合无未归档成员 / 前置满足 / 无未完成动作）；
- 条件不满足是**正常等待**（返回 waiting），不是失败，也不造原因码。

端到端（建 R、T 挂起与前置、同实例 sequence_changes 与 cursor）走
`repro/task-rework.py`。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks as tasks_mod  # noqa: E402

PARENT = "2026-" + "a" * 32
REWORK = "2026-" + "b" * 32


def _root(records):
    root = tempfile.mkdtemp(prefix="wf-rework-")
    for record in records:
        directory = os.path.join(root, ".wf", "tasks", record["id"])
        if record.get("status") == "archived":
            directory = os.path.join(root, ".wf", "tasks", "archive", "2026-11", record["id"])
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False)
    return root


def _task(task_id, **extra):
    record = {"schema_version": 1, "id": task_id, "status": "in_progress", "phase": "execute",
              "prerequisites": [], "rework_of": None, "action": None}
    record.update(extra)
    return record


class ReworkSetTest(unittest.TestCase):
    def test_set_collects_active_and_archived_members(self):
        root = _root([_task(PARENT, suspended=True),
                      _task(REWORK, rework_of=PARENT),
                      _task("2026-" + "c" * 32, rework_of=PARENT, status="archived",
                            terminal="normal")])
        members = tasks_mod.rework_set(root, PARENT)
        self.assertEqual(sorted(item["id"] for item in members),
                         [REWORK, "2026-" + "c" * 32])

    def test_conditions_report_each_fact(self):
        root = _root([_task(PARENT, suspended=True), _task(REWORK, rework_of=PARENT)])
        conditions = {item["condition"]: item["ok"]
                      for item in tasks_mod.reassess_problems(root, _task(PARENT, suspended=True))}
        self.assertTrue(conditions["task_suspended"])
        self.assertTrue(conditions["rework_set_non_empty"])
        self.assertFalse(conditions["rework_set_all_archived"], "返工还没归档就不能清挂起")
        self.assertTrue(conditions["prerequisites_satisfied"])

    def test_empty_set_keeps_task_suspended(self):
        root = _root([_task(PARENT, suspended=True)])
        conditions = {item["condition"]: item["ok"]
                      for item in tasks_mod.reassess_problems(root, _task(PARENT, suspended=True))}
        self.assertFalse(conditions["rework_set_non_empty"])

    def test_unmet_prerequisite_blocks_reassessment(self):
        blocker = "2026-" + "d" * 32
        root = _root([_task(PARENT, suspended=True, prerequisites=[blocker]),
                      _task(REWORK, rework_of=PARENT, status="archived", terminal="normal"),
                      _task(blocker, status="in_progress", terminal=None)])
        conditions = {item["condition"]: item["ok"]
                      for item in tasks_mod.reassess_problems(
                          root, _task(PARENT, suspended=True, prerequisites=[blocker]))}
        self.assertFalse(conditions["prerequisites_satisfied"])

    def test_pending_action_blocks_reassessment(self):
        root = _root([_task(PARENT, suspended=True),
                      _task(REWORK, rework_of=PARENT, status="archived", terminal="normal")])
        pending = {"kind": "task.check", "state": "applying"}
        conditions = {item["condition"]: item["ok"]
                      for item in tasks_mod.reassess_problems(
                          root, _task(PARENT, suspended=True, action=pending))}
        self.assertFalse(conditions["no_pending_action"])


if __name__ == "__main__":
    unittest.main()



class ReassessWriteRightTest(unittest.TestCase):
    """复评的写权事实：未持权只报告待复评，不阻断（机制稿 §6.2）。

    分支判定抽成 `reassess_write_right()`，因此这里核**判定本身**——
    "别人持权 / 空闲 / 本会话持权"三种事实各自得到什么结论。
    """

    class _Ctx:
        def __init__(self, record, key="mine"):
            self._record = record
            self._key = key

        def writer(self):
            return self._record

        def key(self, **_kwargs):
            return self._key

    def test_held_by_other_reports_not_mine(self):
        mine, facts = tasks_mod.reassess_write_right(
            self._Ctx({"state": "held", "holder": {"id": "other"}}))
        self.assertFalse(mine)
        self.assertEqual(facts["writer_holder"], "other")

    def test_idle_reports_not_mine(self):
        mine, facts = tasks_mod.reassess_write_right(self._Ctx({"state": "idle", "holder": None}))
        self.assertFalse(mine)
        self.assertEqual(facts["writer_state"], "idle")

    def test_held_by_me_reports_mine(self):
        mine, _facts = tasks_mod.reassess_write_right(
            self._Ctx({"state": "held", "holder": {"id": "mine"}}))
        self.assertTrue(mine)


class PendingReworkTest(unittest.TestCase):
    """续做锚点只认未归档的 rework_of=T（2026-11-30 复核 A1）。"""

    def test_active_member_is_returned(self):
        root = _root([_task(PARENT), _task(REWORK, rework_of=PARENT)])
        self.assertEqual(tasks_mod._pending_rework(root, PARENT)["id"], REWORK)

    def test_archived_member_is_ignored(self):
        root = _root([_task(PARENT),
                      _task(REWORK, rework_of=PARENT, status="archived", terminal="normal")])
        self.assertIsNone(tasks_mod._pending_rework(root, PARENT))


class _Args:
    def __init__(self, flags=(), values=None):
        self._flags = set(flags)
        self._values = dict(values or {})

    def flag(self, name):
        return name in self._flags

    def value(self, name):
        return self._values.get(name)


class ReworkDecisionBindingTest(unittest.TestCase):
    """返工决定必须指向被返工的任务（2026-11-30 复核 A2）。"""

    def test_foreign_subject_is_refused_before_binding(self):
        tmp = tempfile.mkdtemp(prefix="wf-rework-decision-")
        path = os.path.join(tmp, "decision.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump([{"source": "human", "at": "2026-11-30T00:00:00.000000Z",
                        "subject": "rework 2026-" + "f" * 32,
                        "object_digest": "sha256:" + "a" * 64,
                        "choice": "返工", "reason": "别的任务"}], handle, ensure_ascii=False)
        args = _Args(values={"--task": "2026-" + "a" * 32, "--decision": path})
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod.cmd_task_rework(object(), args)
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("subject", caught.exception.facts["reason"])


if __name__ == "__main__":
    unittest.main()
