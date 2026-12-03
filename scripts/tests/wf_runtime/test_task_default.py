"""已绑定会话的 `--task` 缺省：入口按绑定对象补齐，显式值仍优先（P2）。

防的失败：会话已绑定唯一任务，每条命令仍要重复传 32 位 id；AI 在长命令里抄错或
漏传。缺省只对登记了 `--task` 的命令生效，且不改变绑定/写权核验。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records  # noqa: E402


class TaskDefaultTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.key = "k" * 16
        (self.root / ".wf" / "session-bindings").mkdir(parents=True)
        records.write_json(self.root / ".wf" / "session-bindings" / f"{self.key}.json",
                           {"session_key": self.key,
                            "object": {"kind": "task", "id": "t-bound"}})
        self.ctx = SimpleNamespace(root=str(self.root), key=lambda: self.key,
                                   require_activation=lambda: None,
                                   command=None, args=None, _envelope=None)
        self._original = cli.COMMANDS["task-pause"]
        self.seen = None

        def stub(ctx, args):
            self.seen = args.value("--task")
            return {"code": "WF_OK", "facts": {"task": self.seen}}

        cli.COMMANDS["task-pause"] = stub

        self._original_authorize = cli.COMMANDS["authorize"]

    def tearDown(self):
        cli.COMMANDS["task-pause"] = self._original
        cli.COMMANDS["authorize"] = self._original_authorize

    def test_bound_task_is_injected(self):
        payload = cli.dispatch(self.ctx, ["task-pause", "--reason", "休息"])
        self.assertEqual(payload["code"], "WF_OK")
        self.assertEqual(self.seen, "t-bound")

    def test_explicit_task_wins(self):
        cli.dispatch(self.ctx, ["task-pause", "--task", "t-other", "--reason", "休息"])
        self.assertEqual(self.seen, "t-other")

    def test_default_task_keeps_subcommand_position(self):
        seen = {}

        def stub(ctx, args):
            seen["positional"] = args.positional()
            seen["task"] = args.value("--task")
            return {"code": "WF_OK", "facts": {}}

        cli.COMMANDS["authorize"] = stub
        cli.dispatch(self.ctx, ["authorize", "record"])
        self.assertEqual(seen["positional"][0], "record")
        self.assertEqual(seen["task"], "t-bound")

    def test_no_binding_does_not_invent_task(self):
        records.write_json(self.root / ".wf" / "session-bindings" / f"{self.key}.json",
                           {"session_key": self.key, "object": {}})
        cli.dispatch(self.ctx, ["task-pause", "--reason", "休息"])
        self.assertIsNone(self.seen)


if __name__ == "__main__":
    unittest.main()
