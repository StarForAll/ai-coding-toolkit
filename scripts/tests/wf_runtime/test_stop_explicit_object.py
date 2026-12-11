"""R3：`stop --draft` / `--preview` 不再从旧会话绑定补默认对象（2026-12-11）。

只读入口仍可只读，但不替人猜对象：没有显式 `--task` 时按用法错误处理，并给
`status` 列活动任务 + 带 `--task` 重跑的出口。旧 `session-bindings` 只作历史提示——
绑定存在也不隐式选中它指向的任务。正式 `stop_work` 的既有口径不变。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=str(root),
                          capture_output=True, text=True, check=False)


class _Args:
    def __init__(self, argv):
        self.argv = list(argv)

    def value(self, name):
        if name in self.argv:
            at = self.argv.index(name)
            return self.argv[at + 1] if at + 1 < len(self.argv) else None
        return None

    def flag(self, name):
        return name in self.argv


class _KeyCtx:
    """带旧会话 key 的上下文：`key()` 总是给一个具体 key（模拟旧 enable 会话）。"""

    def __init__(self, root):
        self.root = str(root)

    def key(self, required=True):
        return "legacy-session"

    def inputs(self):
        return {}


class StopExplicitObjectTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "a.py").write_text("v1\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        # 旧会话绑定：指向 t-bound（它**不是**这次要收工的对象）
        bindings = self.root / ".wf" / "session-bindings"
        bindings.mkdir(parents=True)
        (bindings / "legacy-session.json").write_text(json.dumps({
            "schema_version": 1, "id": "legacy-session",
            "object": {"kind": "task", "id": "t-bound"},
        }), encoding="utf-8")
        (self.root / "bound.py").write_text("v1\n", encoding="utf-8")
        self._write_task("t-bound", touch=["bound.py"])
        self._write_task("t-mine", touch=["pkg/**"])
        (self.root / "pkg" / "a.py").write_text("v2\n", encoding="utf-8")

    def _write_task(self, task_id, *, touch):
        directory = self.root / ".wf" / "tasks" / task_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "task.json").write_text(json.dumps({
            "id": task_id, "title": task_id, "status": "in_progress", "phase": "execute",
            "plan": {"version": "v1", "complexity": "light", "touch_paths": list(touch)},
            "entry_snapshot": {"touch_paths": list(touch)},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
        }), encoding="utf-8")

    def cmd(self, argv):
        return cli.cmd_stop(_KeyCtx(self.root), _Args(argv))

    def test_draft_without_task_is_a_usage_error(self):
        with self.assertRaises(cli.CliError) as caught:
            self.cmd(["--draft"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIn("stop --draft requires an explicit --task", caught.exception.facts["reason"])
        exits = caught.exception.facts["exits"]
        self.assertTrue(any("wf status" in item for item in exits))
        self.assertTrue(any("--task" in item for item in exits))

    def test_preview_without_task_is_a_usage_error(self):
        with self.assertRaises(cli.CliError) as caught:
            self.cmd(["--preview"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIn("stop --preview requires an explicit --task", caught.exception.facts["reason"])

    def test_old_binding_does_not_choose_the_object(self):
        """绑定里写着 t-bound，但草稿只能按显式 `--task` 预填（不再隐式选对象）。"""
        payload = self.cmd(["--task", "t-mine", "--draft"])
        self.assertEqual(payload["code"], "WF_OK")
        subjects = [entry.get("subject") for entry in payload["facts"]["draft"]]
        # 预填来自显式对象 t-mine；t-bound 的 own pending（bound.py 未改，因此为空）不参与
        self.assertIn(["pkg/a.py"], subjects)
        self.assertNotIn(["bound.py"], subjects)

    def test_preview_with_explicit_task_still_works(self):
        payload = self.cmd(["--task", "t-mine", "--preview"])
        self.assertEqual(payload["code"], "WF_OK")
        facts = payload["facts"]
        self.assertEqual(facts["task"]["id"], "t-mine")
        self.assertIn("pkg/a.py", facts["uncommitted"])
        self.assertEqual(facts["note"], "预览只读；本次未写入任何记录")


if __name__ == "__main__":
    unittest.main()
