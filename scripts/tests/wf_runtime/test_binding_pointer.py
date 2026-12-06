"""Binding is a per-session pointer, not a write permission."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class _Ctx:
    def __init__(self, root, key="s1"):
        self.root = str(root)
        self._key = key

    def key(self, required=True):
        return self._key


class BindingPointerTest(unittest.TestCase):
    def _task(self, root, task_id="2026-" + "a" * 32):
        directory = Path(root) / ".wf" / "tasks" / (task_id + "-demo")
        directory.mkdir(parents=True)
        (directory / "task.json").write_text(json.dumps({
            "id": task_id, "title": "demo", "status": "in_progress",
            "phase": "execute", "plan": {}, "run_id": None,
        }), encoding="utf-8")
        return task_id

    def test_ordinary_task_is_writable_without_binding(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = self._task(root)
            self.assertEqual(tasks.write_scope(_Ctx(root), task_id), ("task", None))

    def test_other_session_bindings_do_not_block(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = self._task(root)
            bindings = Path(root) / ".wf" / "session-bindings"
            bindings.mkdir(parents=True)
            for key in ("s2", "s3"):
                (bindings / f"{key}.json").write_text(json.dumps({
                    "object": {"kind": "task", "id": task_id},
                }), encoding="utf-8")
            self.assertEqual(tasks.write_scope(_Ctx(root), task_id), ("task", None))

    def test_bind_no_longer_requires_takeover_quote(self):
        self.assertEqual(cli.COMMAND_FLAGS["bind"], {"--task", "--run"})
        self.assertNotIn("--takeover", cli.COMMAND_FLAGS["bind"])
        self.assertNotIn("--quote", cli.COMMAND_FLAGS["bind"])


if __name__ == "__main__":
    unittest.main()
