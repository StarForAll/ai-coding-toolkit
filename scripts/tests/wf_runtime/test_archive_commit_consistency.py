"""提交内容核对：pre-commit 改写只报告不回滚；hook 拒绝 HEAD 不前移；用户暂存保留。"""

import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def init_repo():
    root = Path(tempfile.mkdtemp(prefix="wf-commit-"))
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@t")
    git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("v1\n", encoding="utf-8")
    (root / "other.txt").write_text("other\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


def hook(root, body):
    path = root / ".git" / "hooks" / "pre-commit"
    path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class CommitConsistencyTest(unittest.TestCase):
    def test_only_authorized_paths_are_committed(self):
        root = init_repo()
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        (root / "other.txt").write_text("user edit\n", encoding="utf-8")
        result = tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertTrue(result["committed"])
        shown = git(root, "show", "--name-only", "--format=", "HEAD").stdout.splitlines()
        self.assertEqual(shown, ["a.txt"])
        self.assertEqual((root / "other.txt").read_text(encoding="utf-8"), "user edit\n")

    def test_idempotent_second_commit(self):
        root = init_repo()
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        head = git(root, "rev-parse", "HEAD").stdout.strip()
        again = tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertTrue(again.get("already_clean"))
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), head)

    def test_user_staged_same_path_is_preserved(self):
        root = init_repo()
        (root / "a.txt").write_text("staged-by-user\n", encoding="utf-8")
        git(root, "add", "a.txt")
        (root / "a.txt").write_text("worktree\n", encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertIn(caught.exception.code, ("WF_WORKSPACE_UNRESOLVED", "WF_PERSISTENCE_FAILED"))
        staged = git(root, "show", ":a.txt").stdout
        self.assertEqual(staged, "staged-by-user\n")
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "worktree\n")

    def test_hook_reject_keeps_head_and_draft(self):
        root = init_repo()
        hook(root, "exit 1")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        (root / "draft.json").write_text('{"x": 1}\n', encoding="utf-8")
        before = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual((root / "draft.json").read_text(encoding="utf-8"), '{"x": 1}\n')

    def test_hook_rewrite_then_reject_reports_worktree_change(self):
        root = init_repo()
        hook(root, "printf 'rewritten-then-reject\\n' > a.txt; exit 1")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        before = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(facts.get("worktree_changed"), ["a.txt"])
        self.assertIn("工作树已被改写", facts["exits"][0])
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "rewritten-then-reject\n")

    def test_precommit_rewrite_is_reported_without_rollback(self):
        root = init_repo()
        hook(root, "printf 'formatted\\n' > a.txt; git add a.txt")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertIn("a.txt", facts["changed"])
        self.assertFalse(facts["rolled_back"])
        self.assertTrue(facts["head_moved"])
        self.assertEqual(git(root, "show", "HEAD:a.txt").stdout, "formatted\n")
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), facts["head"])


if __name__ == "__main__":
    unittest.main()
