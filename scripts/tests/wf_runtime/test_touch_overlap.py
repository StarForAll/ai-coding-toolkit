"""并行写的触碰面重叠事实：扫 .wf/tasks、展开 glob、只报不拦。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class TouchOverlapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "-C", str(self.root), "init", "-q", "-b", "main"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.root), "config", "user.name", "t"], check=True)
        (self.root / "src").mkdir()
        (self.root / "src" / "auth.py").write_text("x\n", encoding="utf-8")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "init"], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def _task(self, task_id, paths):
        task = {"id": task_id, "status": "in_progress", "paused": False,
                "plan": {"touch_paths": list(paths)}}
        directory = self.root / ".wf" / "tasks" / f"{task_id}-t"
        directory.mkdir(parents=True)
        (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")
        return task

    def test_glob_and_literal_intersect(self):
        task = self._task("2026-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", ["src/**"])
        self._task("2026-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", ["src/auth.py"])
        facts = tasks._touch_overlap_facts(SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], ["src/auth.py"])
        self.assertEqual(facts["tasks"][0]["task"], "2026-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb")

    def test_disjoint_patterns_are_empty(self):
        task = self._task("2026-cccccccccccccccccccccccccccccccc", ["docs/**"])
        self._task("2026-dddddddddddddddddddddddddddddddd", ["src/**"])
        facts = tasks._touch_overlap_facts(SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], [])
        self.assertEqual(facts["tasks"], [])

    def test_paused_is_reported_and_archived_is_ignored(self):
        task = self._task("2026-eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee", ["src/**"])
        other = self._task("2026-ffffffffffffffffffffffffffffffff", ["src/auth.py"])
        other["paused"] = True
        path = self.root / ".wf" / "tasks" / f"{other['id']}-t" / "task.json"
        path.write_text(json.dumps(other), encoding="utf-8")
        facts = tasks._touch_overlap_facts(SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], ["src/auth.py"])
        self.assertTrue(facts["tasks"][0]["paused"])
        other["status"] = "archived"
        path.write_text(json.dumps(other), encoding="utf-8")
        facts = tasks._touch_overlap_facts(SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], [])

    def test_corrupt_other_task_does_not_block_overlap(self):
        task = self._task("2026-11111111111111111111111111111111", ["src/**"])
        other = self._task("2026-22222222222222222222222222222222", ["src/auth.py"])
        other["phase"] = "execute"
        other.pop("entry_snapshot", None)
        path = self.root / ".wf" / "tasks" / f"{other['id']}-t" / "task.json"
        path.write_text(json.dumps(other), encoding="utf-8")
        facts = tasks._touch_overlap_facts(SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], [])
        self.assertIn("unreadable", facts["tasks"][0])

    def test_unexpanded_other_still_reports_literal_overlap_and_unknown(self):
        task = self._task("2026-33333333333333333333333333333333", ["src/**"])
        self._task("2026-44444444444444444444444444444444", ["src/auth.py"])
        real = tasks._expand_touch_patterns

        def fake(root, patterns):
            if list(patterns) == ["src/auth.py"]:
                return None
            return real(root, patterns)

        with mock.patch.object(tasks, "_expand_touch_patterns", side_effect=fake):
            facts = tasks._touch_overlap_facts(
                SimpleNamespace(root=self.root), task["id"], task)
        self.assertEqual(facts["paths"], ["src/auth.py"])
        self.assertEqual(facts["tasks"][0]["task"], "2026-44444444444444444444444444444444")
        self.assertEqual(facts["note"], "unexpanded")
        self.assertEqual(facts["unexpanded"][0]["task"], "2026-44444444444444444444444444444444")


if __name__ == "__main__":
    unittest.main()
