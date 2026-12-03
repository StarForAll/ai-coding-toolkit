"""保留 WIP 的窄例外：控制记录可建；业务写入只在可证不相交时放行（P2）。

不改变单写者不变量：路径重叠、或阻断项只有 pending（路径未知）仍 fail-closed。
"""

import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from pathlib import Path  # noqa: E402

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records  # noqa: E402


class WipDisjointTest(unittest.TestCase):
    def setUp(self):
        self.ctx = SimpleNamespace(root="/tmp/wf-wip-test")

    def _blocked(self, paths=("a.py",), pending=()):
        return [{"task": "A", "paths": list(paths), "pending": list(pending)}]

    def test_control_only_allows_task_creation(self):
        with mock.patch.object(cli, "wip_blockers", return_value=self._blocked()):
            cli.assert_no_foreign_wip(self.ctx, control_only=True)

    def test_disjoint_paths_allow_business_write(self):
        with mock.patch.object(cli, "wip_blockers", return_value=self._blocked()):
            cli.assert_no_foreign_wip(self.ctx, requester_paths=["b.py"])

    def test_overlapping_paths_block(self):
        with mock.patch.object(cli, "wip_blockers", return_value=self._blocked()):
            with self.assertRaises(cli.CliError) as caught:
                cli.assert_no_foreign_wip(self.ctx, requester_paths=["a.py"])
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")

    def test_unknown_pending_blocks(self):
        with mock.patch.object(cli, "wip_blockers",
                               return_value=self._blocked(paths=(), pending=["tbd"])):
            with self.assertRaises(cli.CliError):
                cli.assert_no_foreign_wip(self.ctx, requester_paths=["b.py"])

    def test_requester_paths_reads_approved_task(self):
        root = Path(self.ctx.root)
        task_dir = root / ".wf" / "tasks" / "t1"
        task_dir.mkdir(parents=True)
        records.write_json(task_dir / "task.json", {
            "id": "t1", "phase": "plan", "entry_snapshot": None,
            "plan": {"touch_paths": ["b.py"], "approval": {"object_digest": "sha256:x"}}})
        self.assertEqual(cli._requester_touch_paths(self.ctx, {"kind": "task", "id": "t1"}),
                         ["b.py"])

    def test_requester_paths_without_approval_is_none(self):
        root = Path(self.ctx.root)
        task_dir = root / ".wf" / "tasks" / "t2"
        task_dir.mkdir(parents=True)
        records.write_json(task_dir / "task.json", {
            "id": "t2", "phase": "plan", "entry_snapshot": None,
            "plan": {"touch_paths": ["b.py"]}})
        self.assertIsNone(cli._requester_touch_paths(self.ctx, {"kind": "task", "id": "t2"}))

    def test_zero_touch_investigation_is_allowed(self):
        with mock.patch.object(cli, "wip_blockers", return_value=self._blocked()):
            cli.assert_no_foreign_wip(self.ctx, requester_paths=[])


if __name__ == "__main__":
    unittest.main()
