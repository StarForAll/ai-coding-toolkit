"""repair 的记录恢复（`project_id` 重建已随项目谱系退役而删除）。"""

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
        # 2026-12-11（R10）：非交互确认走 `--preview-digest`（与终端输入二选一）；
        # 管道 stdin 不再是确认通道，脚本化调用必须显式给指纹。
        return subprocess.run([sys.executable, str(REPAIR), "--project", str(root), *args,
                               "--nonce", "12345678", "--preview-digest", "12345678", "--apply"],
                              capture_output=True, text=True, env=env)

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

    def test_rebuild_project_id_flag_is_removed(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"))
            result = self._run(root, "--rebuild-project-id")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unrecognized arguments", result.stderr)

if __name__ == "__main__":
    unittest.main()
