"""提交内容核对：候选树核验通过后真实分支才前移；hook 改写不进 HEAD；用户暂存保留。"""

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

    def test_precommit_rewrite_never_reaches_head(self):
        """候选树核验失败：真实 HEAD 不前移，工作树保留 hook 改写，用户索引不变。"""
        root = init_repo()
        hook(root, "printf 'formatted\\n' > a.txt; git add a.txt")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        before = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertIn("a.txt", facts["changed"])
        self.assertFalse(facts["rolled_back"])
        self.assertTrue(facts["head_untouched"])
        self.assertFalse(facts["head_moved"])
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(git(root, "show", "HEAD:a.txt").stdout, "v1\n")
        self.assertEqual((root / "a.txt").read_text(encoding="utf-8"), "formatted\n")
        self.assertEqual(git(root, "show", ":a.txt").stdout, "v1\n")

    def test_extra_path_with_leading_space_is_rejected(self):
        """候选树路径严格解析：含首尾空白的合法路径不能被 strip 丢弃而逃过越权核对。"""
        root = init_repo()
        (root / " ").write_text("space-named\n", encoding="utf-8")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        hook(root, "git add -A")
        before = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertEqual(caught.exception.code, "WF_COMMIT_NOT_AUTHORIZED")
        self.assertIn(" ", caught.exception.facts["extra"])
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), before)

    def test_candidate_tree_verification_does_not_depend_on_diff_config(self):
        """路径核对用 ls-tree 原始条目，不依赖 diff 配置；git show 读不出时按不可核实处理。"""
        root = init_repo()
        (root / "extra.txt").write_text("extra\n", encoding="utf-8")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "candidate")
        sha = git(root, "rev-parse", "HEAD").stdout.strip()
        git(root, "config", "diff.orderFile", str(root / ".git" / "no-such-order-file"))
        tree = tasks._candidate_tree_entries(str(root), sha)
        self.assertIn("a.txt", tree)
        self.assertIn("extra.txt", tree)
        self.assertIsNone(tasks._git_commit_paths(str(root), sha),
                          "git show 读不出路径时返回 None（按不可核实处理），不当作空清单")

    def test_branch_switch_during_commit_is_not_published(self):
        """发布目标在构造候选前固定：窗口内切分支（即使同指向 base）拒绝发布。"""
        root = init_repo()
        git(root, "branch", "other")
        main_ref = git(root, "symbolic-ref", "HEAD").stdout.strip()
        hook(root, "git symbolic-ref HEAD refs/heads/other")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        base = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        facts = caught.exception.facts
        self.assertTrue(facts["head_untouched"])
        self.assertEqual(facts["branch"], main_ref)
        self.assertEqual(facts["current_branch"], "refs/heads/other")
        self.assertEqual(git(root, "rev-parse", main_ref).stdout.strip(), base)
        self.assertEqual(git(root, "rev-parse", "refs/heads/other").stdout.strip(), base)
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), base)

    def test_pending_post_commit_runs_once_after_index_repair(self):
        """索引同步失败跳过的真实 post-commit 在修复索引后补跑一次（同一提交不重复）。"""
        root = init_repo()
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        git(root, "add", "a.txt")
        git(root, "commit", "-qm", "landed")
        head = git(root, "rev-parse", "HEAD").stdout.strip()
        counter = root / ".git" / "post-commit-count"
        post = root / ".git" / "hooks" / "post-commit"
        post.write_text("#!/bin/sh\necho run >> \"" + str(counter) + "\"\n", encoding="utf-8")
        post.chmod(post.stat().st_mode | stat.S_IXUSR)
        index_id = tasks._index_entry(str(root), tasks._git_runner(str(root)), "a.txt")
        tasks._write_index_sync_pending(
            str(root), head, ["a.txt"], None, entries={"a.txt": index_id}, task="t1",
            post_commit={"commit": head, "hooks_path": str(root / ".git" / "hooks")})
        problem = tasks.pending_index_sync_problem(str(root), task={"id": "t1"})
        self.assertTrue(problem and problem.get("post_commit_pending"),
                        f"待办投影必须报告未执行的 post-commit：{problem}")
        repaired = tasks.repair_pending_index_sync(str(root), task="t1")
        self.assertIsNone(repaired.get("error"))
        self.assertEqual(len(repaired.get("post_commit_hooks") or []), 1)
        self.assertEqual(counter.read_text(encoding="utf-8").splitlines(), ["run"])
        self.assertIsNone(tasks.pending_index_sync_problem(str(root), task={"id": "t1"}))
        again = tasks.repair_pending_index_sync(str(root), task="t1")
        self.assertEqual(again.get("post_commit_hooks") or [], [])
        self.assertEqual(counter.read_text(encoding="utf-8").splitlines(), ["run"],
                         "同一提交的真实 post-commit 只能补跑一次")

    def test_pending_post_commit_skipped_when_head_moved(self):
        """修复时 HEAD 已前移到别的提交：不补跑（hook 看不到该提交），如实报告并给出口。"""
        root = init_repo()
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        git(root, "add", "a.txt")
        git(root, "commit", "-qm", "landed A")
        head_a = git(root, "rev-parse", "HEAD").stdout.strip()
        (root / "a.txt").write_text("v3\n", encoding="utf-8")
        git(root, "add", "a.txt")
        git(root, "commit", "-qm", "landed B")
        head_b = git(root, "rev-parse", "HEAD").stdout.strip()
        counter = root / ".git" / "post-commit-count"
        post = root / ".git" / "hooks" / "post-commit"
        post.write_text("#!/bin/sh\necho run >> \"" + str(counter) + "\"\n", encoding="utf-8")
        post.chmod(post.stat().st_mode | stat.S_IXUSR)
        index_id = tasks._index_entry(str(root), tasks._git_runner(str(root)), "a.txt")
        tasks._write_index_sync_pending(
            str(root), head_a, ["a.txt"], None, entries={"a.txt": index_id}, task="t1",
            post_commit={"commit": head_a, "hooks_path": str(root / ".git" / "hooks")})
        repaired = tasks.repair_pending_index_sync(str(root), task="t1")
        self.assertIsNone(repaired.get("error"))
        hooks = repaired.get("post_commit_hooks") or []
        self.assertEqual(len(hooks), 1, f"必须报告一条未补跑结果：{hooks}")
        self.assertIs(hooks[0].get("started"), False)
        self.assertIs(hooks[0].get("skipped"), True)
        self.assertEqual(hooks[0].get("commit"), head_a)
        self.assertEqual(hooks[0].get("head"), head_b)
        self.assertIn("未补跑", hooks[0].get("exit") or "")
        self.assertFalse(counter.exists(), "HEAD 已前移时不得补跑真实 post-commit")
        self.assertIsNone(tasks.pending_index_sync_problem(str(root), task={"id": "t1"}))

    def test_index_sync_pending_for_matches_marker_only(self):
        """按对象标记核对未收口待办：别的对象的待办不算在本对象头上。"""
        root = init_repo()
        head = git(root, "rev-parse", "HEAD").stdout.strip()
        tasks._write_index_sync_pending(str(root), head, ["a.txt"], None, task="run-1")
        self.assertTrue(tasks.index_sync_pending_for(str(root), "run-1"))
        self.assertFalse(tasks.index_sync_pending_for(str(root), "run-2"))
        self.assertFalse(tasks.index_sync_pending_for(str(root), ""))

    def test_post_commit_hook_sees_index_matching_new_head(self):
        """真实 post-commit 在索引同步之后运行：hook 看到的 `git diff --cached` 与新 HEAD 一致。"""
        root = init_repo()
        post = root / ".git" / "hooks" / "post-commit"
        post.write_text("#!/bin/sh\ngit diff --cached --name-only > \"$(git rev-parse "
                        "--git-dir)/wf-hook-staged.txt\"\n", encoding="utf-8")
        post.chmod(post.stat().st_mode | stat.S_IXUSR)
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        tasks._commit_paths(str(root), ["a.txt"], "wf: t1")
        self.assertEqual(git(root, "show", "HEAD:a.txt").stdout, "v2\n")
        staged = (root / ".git" / "wf-hook-staged.txt").read_text(encoding="utf-8")
        self.assertEqual(staged.strip(), "",
                         "post-commit 不应把刚提交的路径看成反向暂存")
        self.assertEqual(git(root, "show", ":a.txt").stdout, "v2\n",
                         "真实索引必须同步到新 HEAD")


if __name__ == "__main__":
    unittest.main()
