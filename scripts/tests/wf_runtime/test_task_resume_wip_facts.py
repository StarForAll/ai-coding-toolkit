"""R6（2026-12-12，阶段 B）：`task-resume` 的保留 WIP 变化只作事实。

防的失败（阶段 A 证据）：`stop` 保留了 WIP，人手工改了一行内容后 `task-resume` 直接
`WF_WORKSPACE_UNRESOLVED`——人恢复任务就是为了接着干，"内容变了"正是常态；阻断只会逼人
先想办法把记录改回去。真实冲突只有一类：保留路径**消失**且未登记为删除。

判据：内容/类型/可执行位与记录不同 → `WF_OK` + `wip_changed` 事实（原指纹保留，不静默改写）；
路径消失且未登记删除 → 仍 `WF_WORKSPACE_UNRESOLVED`。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, fingerprint, records, tasks  # noqa: E402


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class TaskResumeWipFactsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        (self.task_dir / "prd.md").write_text("# t\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self, entries):
        return {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                "paused": True, "paused_reason": {"by": "stop"},
                "handoff": {"wip": {"paths": entries}},
                "execution": {"human_decisions": []}}

    def _resume(self, task, dirty=()):
        records.write_json(self.task_dir / "task.json", task)
        ctx = SimpleNamespace(root=str(self.root), key=lambda: "s1", writer=lambda: {})
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "require_held_for", return_value=({}, {})), \
                mock.patch("wflib.lock.acquire", return_value=_NullLock()), \
                mock.patch.object(tasks.scope, "uncommitted_paths", return_value=list(dirty)), \
                mock.patch.object(tasks, "_start_task_action",
                                  return_value=(task, {"id": "a1", "state": "applied"})), \
                mock.patch.object(tasks, "_finish_task_action",
                                  side_effect=lambda ctx, path, task_, *a, **kw: task_):
            return tasks.cmd_task_resume(ctx, cli.Args(["--task", "t1"]))

    def test_content_change_is_a_fact_not_a_blocker(self):
        target = self.root / "pkg" / "a.py"
        target.parent.mkdir(parents=True)
        target.write_text("changed\n", encoding="utf-8")
        saved = {"path": "pkg/a.py", "exists": True, "kind": "file", "executable": False,
                 "digest": "sha256:" + "0" * 64}
        result = self._resume(self._task([saved]), dirty=["pkg/a.py"])
        self.assertEqual(result["code"], "WF_OK")
        self.assertEqual([item["path"] for item in result["facts"]["wip_changed"]], ["pkg/a.py"])
        self.assertIn("按当前内容重核", result["next"])
        # 原指纹保留：恢复不改写证据，要更新记录得再走一次 `stop`。
        kept = records.load_json(self.task_dir / "task.json")
        self.assertEqual(kept["handoff"]["wip"]["paths"][0]["digest"], "sha256:" + "0" * 64)

    def test_unchanged_wip_reports_no_fact(self):
        target = self.root / "pkg" / "a.py"
        target.parent.mkdir(parents=True)
        target.write_text("same\n", encoding="utf-8")
        saved = fingerprint.item(self.root, "pkg/a.py")
        result = self._resume(self._task([saved]), dirty=["pkg/a.py"])
        self.assertEqual(result["code"], "WF_OK")
        self.assertNotIn("wip_changed", result["facts"])

    def test_vanished_path_still_blocks(self):
        saved = {"path": "pkg/gone.py", "exists": True, "kind": "file", "executable": False,
                 "digest": "sha256:" + "0" * 64}
        with self.assertRaises(tasks.TaskError) as caught:
            self._resume(self._task([saved]))
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertEqual(caught.exception.facts["paths"], ["pkg/gone.py"])

    def test_recorded_deletion_is_not_a_conflict(self):
        saved = {"path": "pkg/gone.py", "exists": False, "kind": "deleted",
                 "executable": False, "digest": None}
        result = self._resume(self._task([saved]))
        self.assertEqual(result["code"], "WF_OK")


if __name__ == "__main__":
    unittest.main()
