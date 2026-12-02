"""实例「保留改动并释放写权」出口（2026-12-01 盲审 #3）。

设计稿 §4.4 允许同对象 WIP 例外、§5.4 要求实例暂停时记录具体当前任务/步骤后释放；
实现此前 `stop` 拒绝实例、`writer release` 又因未登记 WIP 阻断——没有正常出口。
覆盖：`run pause --decision keep` 记录的 handoff.wip 只收批准触碰面内路径；
`_ensure_run_releasable` 对已登记 WIP 放行、对未登记归属路径仍阻断。
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, fingerprint, runs, scope, tasks  # noqa: E402


class _Ctx:
    def __init__(self, root="/tmp/keep-fixture"):
        self.root = root


DECISION = {"source": "human:lead", "at": "2026-12-01T00:00:00Z",
            "subject": "保留当前任务 WIP", "object_digest": "sha256:" + "a" * 64,
            "choice": "keep", "reason": "人离场，保留进度"}


class RecordKeepTest(unittest.TestCase):
    def test_in_scope_dirty_paths_are_recorded(self):
        run = {"id": "R1", "cursor": {"task_id": "T1", "step_id": "s2"}}
        task = {"id": "T1", "plan": {"touch_paths": ["src/**"]}, "handoff": {}}
        saved = {}

        def _save(ctx, directory, record):
            saved["task"] = record

        with (patch.object(tasks, "task_dir", return_value="/tmp/keep-fixture/.wf/tasks/T1"),
              patch.object(tasks, "load_task", return_value=task),
              patch.object(tasks, "save_task", side_effect=_save),
              patch.object(tasks, "task_receipts", return_value=[]),
              patch.object(tasks, "approved_touch_paths", return_value=["src/**"]),
              patch.object(scope, "classify_candidates",
                           return_value={"buckets": {"e": ["src/a.py", "other/b.py"],
                                                     "a": []}}),
              patch.object(scope, "uncommitted_paths",
                           return_value=["src/a.py", "other/b.py"]),
              patch.object(fingerprint, "item",
                           return_value={"path": "src/a.py", "exists": True,
                                         "kind": "file", "digest": "sha256:" + "b" * 64})):
            runs.record_run_keep(_Ctx(), run, "T1", DECISION)

        wip = saved["task"]["handoff"]["wip"]
        self.assertEqual([item["path"] for item in wip["paths"]], ["src/a.py"])
        self.assertIsNone(wip["resolved"])
        self.assertEqual(wip["object"], {"kind": "run", "id": "R1"})
        self.assertEqual(wip["step_id"], "s2")

    def test_existing_wip_is_not_overwritten(self):
        run = {"id": "R1", "cursor": {"task_id": "T1"}}
        task = {"id": "T1", "handoff": {"wip": {"paths": ["x"]}}}
        with (patch.object(tasks, "task_dir", return_value="/tmp/keep-fixture/.wf/tasks/T1"),
              patch.object(tasks, "load_task", return_value=task)):
            result = runs.record_run_keep(_Ctx(), run, "T1", DECISION)
        self.assertEqual(result["handoff"]["wip"], {"paths": ["x"]})


class RunReleaseExceptionTest(unittest.TestCase):
    def _ctx(self):
        return _Ctx()

    def _run(self):
        return {"id": "R1", "paused": True, "terminal": None,
                "cursor": {"task_id": "T1"}}

    def test_registered_wip_allows_release(self):
        task = {"id": "T1", "handoff": {"wip": {"paths": [{"path": "src/a.py"}]}}}
        with (patch.object(runs, "load_run", return_value=self._run()),
              patch.object(runs, "_run_persist_pending", return_value=False),
              patch.object(tasks, "load_task", return_value=task),
              patch.object(tasks, "wip_paths", return_value=["src/a.py"]),
              patch.object(tasks, "task_receipts", return_value=[]),
              patch.object(scope, "classify_candidates",
                           return_value={"buckets": {"e": ["src/a.py"], "a": []}}),
              patch.object(scope, "uncommitted_paths", return_value=["src/a.py"])):
            cli._ensure_run_releasable(self._ctx(), "R1")  # 不抛异常即放行

    def test_unregistered_owned_path_still_blocks(self):
        task = {"id": "T1", "handoff": {"wip": {"paths": []}}}
        with (patch.object(runs, "load_run", return_value=self._run()),
              patch.object(runs, "_run_persist_pending", return_value=False),
              patch.object(tasks, "load_task", return_value=task),
              patch.object(tasks, "wip_paths", return_value=[]),
              patch.object(tasks, "task_receipts", return_value=[]),
              patch.object(scope, "classify_candidates",
                           return_value={"buckets": {"e": ["src/a.py"], "a": []}}),
              patch.object(scope, "uncommitted_paths", return_value=["src/a.py"])):
            with self.assertRaises(cli.CliError) as caught:
                cli._ensure_run_releasable(self._ctx(), "R1")
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")


if __name__ == "__main__":
    unittest.main()
