"""repair 的记录恢复（`project_id` 重建已随项目谱系退役而删除）。"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
REPAIR = REPO / "docs" / "workflows" / "wf" / "payload" / "bin" / "repair.py"


class RepairRestoreTest(unittest.TestCase):
    def _run_raw(self, root, *args, home=None):
        env = dict(os.environ)
        if home:
            env["HOME"] = home
        return subprocess.run([sys.executable, str(REPAIR), "--project", str(root), *args],
                              capture_output=True, text=True, env=env)

    def _preview_fingerprint(self, root, *args, home=None):
        result = self._run_raw(root, *args, home=home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        match = re.search(r"^预览指纹：([0-9a-f]{8})$", result.stdout, re.M)
        self.assertIsNotNone(match, result.stdout)
        return match.group(1)

    def _apply(self, root, *args, home=None):
        fingerprint = self._preview_fingerprint(root, *args, home=home)
        return self._run_raw(root, *args, "--apply", "--preview-digest", fingerprint, home=home)

    def test_restore_record_replaces_and_backs_up(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as src_dir:
            os.makedirs(os.path.join(root, ".wf", "tasks", "t1-task"))
            target = os.path.join(root, ".wf", "tasks", "t1-task", "task.json")
            Path(target).write_text("{ broken", encoding="utf-8")
            source = Path(src_dir) / "task.json"
            source.write_text(json.dumps({"id": "t1", "status": "in_progress"}), encoding="utf-8")
            result = self._apply(root, "--restore", ".wf/tasks/t1-task/task.json", "--from", str(source))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(Path(target).read_text(encoding="utf-8"))["id"], "t1")
            backups = list(Path(root, ".wf/.runtime/repair-backups").rglob("task.json"))
            self.assertTrue(backups, "原记录必须备份")

    def test_restore_wrong_fingerprint_is_rejected(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as src_dir:
            os.makedirs(os.path.join(root, ".wf", "tasks", "t1-task"))
            target = os.path.join(root, ".wf", "tasks", "t1-task", "task.json")
            Path(target).write_text("{ broken", encoding="utf-8")
            source = Path(src_dir) / "task.json"
            source.write_text(json.dumps({"id": "t1", "status": "in_progress"}), encoding="utf-8")
            fingerprint = self._preview_fingerprint(
                root, "--restore", ".wf/tasks/t1-task/task.json", "--from", str(source))
            wrong = "00000000" if fingerprint != "00000000" else "ffffffff"
            result = self._run_raw(
                root, "--restore", ".wf/tasks/t1-task/task.json", "--from", str(source),
                "--apply", "--preview-digest", wrong)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(Path(target).read_text(encoding="utf-8"), "{ broken")

    def test_restore_preview_json_is_a_single_serializable_object(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as src_dir:
            os.makedirs(os.path.join(root, ".wf", "tasks", "t1-task"))
            target = os.path.join(root, ".wf", "tasks", "t1-task", "task.json")
            Path(target).write_text("{ broken", encoding="utf-8")
            source = Path(src_dir) / "task.json"
            source.write_text(json.dumps({"id": "t1", "status": "in_progress"}), encoding="utf-8")
            result = self._run_raw(
                root, "--restore", ".wf/tasks/t1-task/task.json", "--from", str(source), "--json")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["facts"]["preview"]["path"], ".wf/tasks/t1-task/task.json")
            self.assertNotIn("__fresh__", result.stdout)

    def test_plain_preview_json_is_a_single_serializable_object(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"))
            result = self._run_raw(root, "--json")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["ok"])
            self.assertIn("preview", payload["facts"])

    def test_interrupted_uninstall_marker_can_be_repaired(self):
        with tempfile.TemporaryDirectory() as root:
            runtime = Path(root, ".wf", ".runtime")
            runtime.mkdir(parents=True)
            (Path(root) / ".wf-lock").write_text("wf-lock-v1\n", encoding="utf-8")
            marker = runtime / "maintenance.json"
            marker.write_text(json.dumps({
                "schema_version": 2, "operation": "uninstall-op",
                "kind": "uninstall", "status": "pending",
                "started_at": "2026-12-23T00:00:00Z",
            }), encoding="utf-8")
            result = self._apply(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(marker.exists(), "repair 应能清理已中断的卸载标记")
            self.assertTrue((Path(root) / ".wf-lock").exists(), "repair 保留锁 inode")
            self.assertTrue(list(Path(root, ".wf/.runtime/repair-backups").rglob("maintenance.json")))

    def test_unset_python_next_names_baseline_apply(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            config = Path(root, ".wf", "project-config.json")
            config.write_text(json.dumps({
                "schema_version": 1, "python_executable": "/nonexistent/python",
            }), encoding="utf-8")
            result = self._apply(root, "--unset-python-executable")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("提交", result.stdout)
            self.assertIn("baseline-apply", result.stdout)
            self.assertIn(".wf/project-config.json", result.stdout)
            self.assertNotIn("python_executable",
                             json.loads(config.read_text(encoding="utf-8")))

    def test_rebuild_project_id_flag_is_removed(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"))
            result = self._run_raw(root, "--rebuild-project-id")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("unrecognized arguments", result.stderr)

if __name__ == "__main__":
    unittest.main()
