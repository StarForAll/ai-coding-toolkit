"""记录目录内被用户 ignore 的文件：不强制暂存，只报告（2026-11-30 盲审 F1）。

机制稿要求“已批准交付被 ignore 遮住则报告需处理，而非强制暂存”；设计稿也把
托管段之外的 .gitignore 归用户。归档记录组因此不越过 ignore，改为在草稿/结果
回显 `record_ignored` 与出口。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def _git(root, *args, check=True):
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True, check=check)


class RecordCommitIgnoredTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@t")
        _git(self.root, "config", "user.name", "t")
        _git(self.root, "commit", "-q", "--allow-empty", "-m", "init")
        self.ignore = self.root / "global-ignore"
        self.ignore.write_text("*.log\n", encoding="utf-8")
        _git(self.root, "config", "core.excludesFile", str(self.ignore))

    def tearDown(self):
        self._tmp.cleanup()

    def _record(self, name):
        base = self.root / ".wf" / "tasks" / name / "check-logs" / "run"
        base.mkdir(parents=True, exist_ok=True)
        (base / "v1.log").write_text("evidence\n", encoding="utf-8")
        (self.root / ".wf" / "tasks" / name / "task.json").write_text('{"id": "t1"}\n', encoding="utf-8")
        return f".wf/tasks/{name}"

    def test_ignored_evidence_is_not_force_committed(self):
        rel = self._record("t1")
        expected = tasks.record_group_commit_ids(self.root, rel)
        result = tasks._commit_paths(self.root, [rel], "wf: archive t1",
                                     expected_ids=expected)
        self.assertTrue(result.get("committed"))
        tracked = _git(self.root, "ls-files", rel).stdout.splitlines()
        self.assertNotIn(f"{rel}/check-logs/run/v1.log", tracked)
        self.assertIn(f"{rel}/task.json", tracked)

    def test_ignored_paths_are_reported_for_decision(self):
        rel = self._record("t2")
        ignored = tasks.ignored_record_paths(self.root, [rel])
        self.assertEqual(ignored, [f"{rel}/check-logs/run/v1.log"])

    def test_no_ignored_paths_is_empty(self):
        base = self.root / ".wf" / "tasks" / "t3"
        base.mkdir(parents=True, exist_ok=True)
        (base / "task.json").write_text("{}\n", encoding="utf-8")
        self.assertEqual(tasks.ignored_record_paths(self.root, [".wf/tasks/t3"]), [])


if __name__ == "__main__":
    unittest.main()
