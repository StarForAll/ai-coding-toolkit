"""S1：写命令必须显式 `--task`，绑定不再补默认对象（2026-12-07）。

旧行为（绑定唯一任务时自动补 `--task`）已撤销：默认指针是跨聊天串对象的来源。
现在绑定只作非权威提示；缺 `--task` 即用法错误，显式值原样传入。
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

    def test_bound_task_is_not_injected(self):
        with self.assertRaises(cli.CliError) as caught:
            cli.dispatch(self.ctx, ["task-pause", "--reason", "休息"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIsNone(self.seen)

    def test_explicit_task_wins(self):
        payload = cli.dispatch(self.ctx, ["task-pause", "--task", "t-other", "--reason", "休息"])
        self.assertEqual(payload["code"], "WF_OK")
        self.assertEqual(self.seen, "t-other")

    def test_explicit_task_keeps_subcommand_position(self):
        seen = {}

        def stub(ctx, args):
            seen["positional"] = args.positional()
            seen["task"] = args.value("--task")
            return {"code": "WF_OK", "facts": {}}

        cli.COMMANDS["authorize"] = stub
        cli.dispatch(self.ctx, ["authorize", "record", "--task", "t-bound"])
        self.assertEqual(seen["positional"][0], "record")
        self.assertEqual(seen["task"], "t-bound")

    def test_no_binding_does_not_invent_task(self):
        records.write_json(self.root / ".wf" / "session-bindings" / f"{self.key}.json",
                           {"session_key": self.key, "object": {}})
        with self.assertRaises(cli.CliError) as caught:
            cli.dispatch(self.ctx, ["task-pause", "--reason", "休息"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIsNone(self.seen)


if __name__ == "__main__":
    unittest.main()
