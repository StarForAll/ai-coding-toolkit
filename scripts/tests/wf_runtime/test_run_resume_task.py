"""R7（2026-12-12，阶段 B）：`run resume` 连带恢复它自己暂停的任务。

防的失败（阶段 A 证据）：`run pause` 会一并暂停当前任务，`run resume` 却只清实例的暂停，
于是同一次暂停要人下两个决定（`run resume` + `task-resume`）。收敛为：默认一并恢复，
判据是**暂停来源**（`pause_reason.by=run.pause` 且指向本实例）；人单独 `task-pause` 的任务
不受影响；`--keep-task-paused` 保留原两步语义。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, runs, session as session_mod  # noqa: E402

RUN_ID = "run-r7"


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RunResumeTaskTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        records.write_json(self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json", {
            "schema_version": 1, "id": RUN_ID, "workflow_id": "w",
            "cursor": {"step_id": "change", "task_id": "t1"},
            "step_results": {}, "task_map": {}, "paused": True,
            "paused_reason": {"reason": "人暂停", "at": "2026-12-12T00:00:00.000000Z"},
            "terminal": None, "revision": 1,
        })

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self, reason):
        task = {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                "paused": True, "execution": {"human_decisions": []}}
        if reason is not None:
            task["pause_reason"] = reason
        records.write_json(self.task_dir / "task.json", task)
        return task

    def _resume(self, *extra):
        writer = {"state": "held", "generation": 1,
                  "holder": {"kind": "session", "id": "s1", "generation": 1,
                             "scope": {"object": {"kind": "run", "id": RUN_ID}}}}
        ctx = SimpleNamespace(root=str(self.root), key=lambda: "s1",
                              writer=lambda: writer,
                              require_held=lambda **kw: (None, writer["holder"]))
        with mock.patch("wflib.lock.acquire", return_value=_NullLock()), \
                mock.patch.object(session_mod, "load_binding",
                                  return_value={"object": {"kind": "run", "id": RUN_ID}}), \
                mock.patch("wflib.actions.head_of", return_value=None):
            return runs.resume(ctx, cli.Args(["resume", "--run", RUN_ID, *extra]))

    def test_run_paused_task_is_resumed_with_the_run(self):
        self._task({"reason": "人暂停", "at": "2026-12-12T00:00:00.000000Z",
                    "by": "run.pause", "run": RUN_ID})
        result = self._resume()
        self.assertEqual(result["code"], "WF_OK")
        self.assertEqual(result["facts"]["task_resumed"], "t1")
        self.assertFalse(result["facts"]["current_task_paused"])
        task = records.load_json(self.task_dir / "task.json")
        self.assertFalse(task["paused"])
        self.assertEqual(task["resumed"]["by"], "run.resume")

    def test_separately_paused_task_stays_paused(self):
        self._task({"reason": "人自己暂停", "at": "2026-12-12T00:00:00.000000Z",
                    "by": "human"})
        result = self._resume()
        self.assertEqual(result["code"], "WF_OK")
        self.assertIsNone(result["facts"]["task_resumed"])
        self.assertTrue(result["facts"]["current_task_paused"])
        self.assertTrue(records.load_json(self.task_dir / "task.json")["paused"])

    def test_keep_task_paused_preserves_the_old_two_step_semantics(self):
        self._task({"reason": "人暂停", "at": "2026-12-12T00:00:00.000000Z",
                    "by": "run.pause", "run": RUN_ID})
        result = self._resume("--keep-task-paused")
        self.assertEqual(result["code"], "WF_OK")
        self.assertIsNone(result["facts"]["task_resumed"])
        self.assertTrue(records.load_json(self.task_dir / "task.json")["paused"])
        # 幂等分支同样尊重该旗标，也仍能收尾：不带旗标再跑一次会恢复任务。
        again = self._resume()
        self.assertEqual(again["facts"]["task_resumed"], "t1")


if __name__ == "__main__":
    unittest.main()
