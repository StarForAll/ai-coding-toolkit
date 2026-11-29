"""repair 的记录恢复与 project_id 重建（2026-11-29 人裁 A）。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
REPAIR = REPO / "docs" / "workflows" / "wf" / "payload" / "bin" / "repair.py"


class RepairRestoreTest(unittest.TestCase):
    def _run(self, root, *args, home=None):
        env = dict(os.environ)
        if home:
            env["HOME"] = home
        return subprocess.run([sys.executable, str(REPAIR), "--project", str(root), *args,
                               "--nonce", "12345678", "--apply"],
                              input="12345678\n", capture_output=True, text=True, env=env)

    def test_restore_record_replaces_and_backs_up(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as src_dir:
            os.makedirs(os.path.join(root, ".wf", "tasks", "t1-task"))
            target = os.path.join(root, ".wf", "tasks", "t1-task", "task.json")
            Path(target).write_text("{ broken", encoding="utf-8")
            source = Path(src_dir) / "task.json"
            source.write_text(json.dumps({"id": "t1", "status": "in_progress"}), encoding="utf-8")
            result = self._run(root, "--restore", ".wf/tasks/t1-task/task.json", "--from", str(source))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(Path(target).read_text(encoding="utf-8"))["id"], "t1")
            backups = list(Path(root, ".wf/.runtime/repair-backups").rglob("task.json"))
            self.assertTrue(backups, "原记录必须备份")

    def test_rebuild_project_id_purges_old_confirmations(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(root, ".wf", "templates"))
            Path(root, ".wf", "templates", "project-config.skeleton.json").write_text(
                '{"schema_version": 1}\n', encoding="utf-8")
            Path(root, ".wf", "project-config.json").write_text(
                json.dumps({"schema_version": 1, "project_id": "old", "tdd_default": True}), encoding="utf-8")
            os.makedirs(os.path.join(home, ".wf"))
            Path(home, ".wf", "interpreters.json").write_text(json.dumps({"interpreters": [
                {"project_id": "old", "key": "python_executable"},
                {"project_id": "other", "key": "x"}]}), encoding="utf-8")
            result = self._run(root, "--rebuild-project-id", home=home)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            config = json.loads(Path(root, ".wf", "project-config.json").read_text(encoding="utf-8"))
            self.assertNotEqual(config["project_id"], "old")
            self.assertTrue(config["tdd_default"])
            records = json.loads(Path(home, ".wf", "interpreters.json").read_text(encoding="utf-8"))
            self.assertEqual([item["key"] for item in records["interpreters"]], ["x"])


if __name__ == "__main__":
    unittest.main()
