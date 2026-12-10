"""2026-12-10 dogfood：读入路径落在 `.wf/tasks/<非当前任务目录>` 时给可核事实。

旧行为：`--review-notes .wf/tasks/<id>/notes.json`（少了目录 slug）被解析到项目根下，
随后被当成"其他任务的路径"拒绝——AI 会去查归属，而不是查自己写错了目录。
现在入口直接报"不在当前任务目录"并指向 `--out` 的回显路径。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402


class TaskDirGuardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name, task_id in (("t1-alpha", "t1"), ("t2-beta", "t2")):
            directory = self.root / ".wf/tasks" / name
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps(
                {"id": task_id, "status": "in_progress", "phase": "plan"}), encoding="utf-8")
        self._saved = (cli._ACTIVE_ROOT, cli._ACTIVE_TASK_ID)
        cli._ACTIVE_ROOT = str(self.root)
        cli._ACTIVE_TASK_ID = "t1"

    def tearDown(self):
        cli._ACTIVE_ROOT, cli._ACTIVE_TASK_ID = self._saved
        self._tmp.cleanup()

    def test_other_task_directory_is_rejected_with_facts(self):
        with self.assertRaises(cli.CliError) as caught:
            cli.resolve_input_path(".wf/tasks/t2-beta/notes.json")
        error = caught.exception
        self.assertEqual(error.code, "WF_PATH_INVALID")
        self.assertEqual(error.facts.get("current_task_dir"), ".wf/tasks/t1-alpha")
        self.assertTrue(error.facts.get("exits"))

    def test_current_task_directory_is_accepted(self):
        resolved = cli.resolve_input_path(".wf/tasks/t1-alpha/notes.json")
        self.assertTrue(resolved.endswith(".wf/tasks/t1-alpha/notes.json"))

    def test_absolute_path_to_other_task_directory_is_rejected(self):
        with self.assertRaises(cli.CliError):
            cli.resolve_input_path(str(self.root / ".wf/tasks/t2-beta/notes.json"))

    def test_paths_outside_tasks_tree_are_untouched(self):
        resolved = cli.resolve_input_path(str(self.root / ".wf/.runtime/drafts/t1/approve.json"))
        self.assertTrue(resolved.endswith(".wf/.runtime/drafts/t1/approve.json"))

    def test_no_active_task_skips_the_guard(self):
        cli._ACTIVE_TASK_ID = None
        resolved = cli.resolve_input_path(".wf/tasks/t2-beta/notes.json")
        self.assertTrue(resolved.endswith(".wf/tasks/t2-beta/notes.json"))


if __name__ == "__main__":
    unittest.main()
