"""S1：显式对象（无 enable / 显式 --task）的单元契约。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, session  # noqa: E402


class ExplicitObjectTest(unittest.TestCase):
    def _root(self):
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        (root / ".wf").mkdir(parents=True, exist_ok=True)
        self.addCleanup(tmp.cleanup)
        return root

    def test_task_session_is_stateless_and_keyed_by_object(self):
        root = self._root()
        task_id = "2026-" + "a" * 32
        ctx = cli.Context(root, ["task-approve", "--task", task_id])
        ctx.command = "task-approve"
        current = ctx.session()
        self.assertEqual(current["source"], "stateless")
        self.assertEqual(ctx.key(), f"task:{task_id}")
        binding = session.load_binding(str(root), ctx.key())
        self.assertEqual(binding["object"], {"kind": "task", "id": task_id})
        self.assertTrue(binding.get("stateless"))
        self.assertIsNone(session.check_platforms([], current)[0])

    def test_task_new_uses_project_stateless_session(self):
        root = self._root()
        ctx = cli.Context(root, ["task-new", "--title", "demo"])
        ctx.command = "task-new"
        self.assertEqual(ctx.session()["source"], "stateless")
        self.assertEqual(ctx.key(), "project")

    def test_write_commands_require_explicit_task(self):
        with self.assertRaises(cli.CliError) as caught:
            cli.require_explicit_task("task-approve", ["task-approve"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        # 显式给出时放行；task-new 不在强制集合内。
        cli.require_explicit_task("task-approve", ["task-approve", "--task", "x"])
        cli.require_explicit_task("task-new", ["task-new", "--title", "x"])
        # 子命令级：authorize record 要 task；judgments show 只读不要求。
        with self.assertRaises(cli.CliError):
            cli.require_explicit_task("authorize", ["authorize", "record"])
        cli.require_explicit_task("authorize", ["authorize", "record", "--task", "x"])
        cli.require_explicit_task("judgments", ["judgments", "show"])

    def test_default_task_is_never_injected(self):
        self.assertFalse(cli._can_default_task("task-approve", ["task-approve", "--task", "x"]))
        self.assertFalse(cli._can_default_task("task-approve", ["task-approve"]))

    def test_real_binding_file_still_wins(self):
        root = self._root()
        key = "task:" + "2026-" + "b" * 32
        path = Path(root) / ".wf" / "session-bindings" / f"{key}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"object": {"kind": "task", "id": "real"}}), encoding="utf-8")
        self.assertEqual(session.load_binding(str(root), key)["object"]["id"], "real")

    def test_project_key_has_no_object(self):
        root = self._root()
        self.assertIsNone(session.load_binding(str(root), "project"))


if __name__ == "__main__":
    unittest.main()
