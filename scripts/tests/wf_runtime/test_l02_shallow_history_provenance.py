"""L02：结案提交来源的证据分级（2026-12-15，作者侧）。

反例（0.0.81）：`runs._record_scope_problem` 取"最后一次改动实例记录的提交"并直接
`git show --name-only`。浅克隆里边界提交被当成无父根，`git show` 把整棵树列成新增：
状态页据此宣称结案提交包含授权外路径、建议 `git revert`，`run finish` 重入还把已提交的
done 记录改回 persist_pending；干净克隆里的工作树因此变脏，完成结论在两次调用间摇摆。

修复后的三层证据：
- `verified`：找到第一次把记录写成 done 的提交，父提交可达，改动全部在授权集合内；
- `violation`：同上但改动含授权外路径，且父提交正是记录的 `action.head_before`（可归因）；
- `insufficient`：父提交不可达（浅历史边界）、没有父提交、或提交不直接长在
  `head_before` 上（squash/merge/rebase 整合）。证据不足不宣称越权，也不改写已完成记录。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import protocol, runs  # noqa: E402

RUN_ID = "a" * 32
RECORD_REL = f".wf/workflow-runs/{RUN_ID}.json"
SNAPSHOT_REL = f".wf/workflow-runs/{RUN_ID}/definition.md"
SOURCE_REL = ".wf/user-workflows/demo-flow.md"
GROUP = [RECORD_REL, SNAPSHOT_REL, SOURCE_REL]
TOKEN = "wfclose-test-token"


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False)


def close_message(token=TOKEN):
    trailer = f"\nwf-close-token: {token}" if token else ""
    return f"wf: run finish {RUN_ID}\n\nwf-task: {RUN_ID}{trailer}"


def run_record(head_before="", done=True, token=TOKEN):
    closing = {"mode": "normal", "record_group": GROUP,
               "commit_grants": GROUP, "objects": []}
    if token:
        closing["close_token"] = token
    return {
        "schema_version": 1, "id": RUN_ID, "workflow_id": "demo-flow",
        "terminal": "normal", "action": {
            "id": "sha256:action", "kind": "run.finish", "state": "done" if done else "applying",
            "head_before": head_before,
        },
        "closing": closing,
    }


class _Repo:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "README.md").write_text("base\n", encoding="utf-8")
        (self.root / "junk.txt").write_text("junk\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.base = self.commit()

    def commit(self):
        return git(self.root, "rev-parse", "HEAD").stdout.strip()

    def write_run(self, head_before, done=True, extra=None, delete=None, token=TOKEN):
        record = run_record(head_before=head_before, done=done, token=token)
        for rel in GROUP:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if rel == RECORD_REL:
                path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
            else:
                path.write_text(f"content for {rel}\n", encoding="utf-8")
        if extra:
            (self.root / extra).write_text("smuggled\n", encoding="utf-8")
        if delete:
            (self.root / delete).unlink()

    def stage_and_commit(self, message, committer=None):
        git(self.root, "add", "-A")
        args = ["-c", f"user.name={committer}"] if committer else []
        done = git(self.root, *args, "commit", "-qm", message)
        assert done.returncode == 0, done.stderr
        return self.commit()

    def evidence(self, head_before, token=TOKEN):
        runner = lambda *args: git(self.root, *args)  # noqa: E731
        ctx = mock.Mock(root=str(self.root))
        run = run_record(head_before=head_before, token=token)
        return runs._record_scope_evidence(ctx, run, RUN_ID, runner)

    def cleanup(self):
        self._tmp.cleanup()


class ScopeEvidenceTest(unittest.TestCase):
    def make(self, extra=None, delete=None, token=TOKEN):
        repo = _Repo()
        self.addCleanup(repo.cleanup)
        repo.write_run(head_before=repo.base, extra=extra, delete=delete, token=token)
        committer = f"wf-close {token}" if token else None
        closing = repo.stage_and_commit(close_message(token), committer=committer)
        return repo, closing

    def test_full_history_with_only_authorized_paths_is_verified(self):
        repo, closing = self.make()
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "verified")
        self.assertEqual(evidence["commit"], closing)
        self.assertIsNone(runs._record_scope_problem(
            mock.Mock(root=str(repo.root)), run_record(head_before=repo.base), RUN_ID,
            lambda *args: git(repo.root, *args)))

    def test_extra_path_in_the_closing_commit_is_a_proven_violation(self):
        repo, closing = self.make(extra="extra.txt")
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "violation")
        self.assertEqual(evidence["commit"], closing)
        self.assertIn("extra.txt", evidence["problem"])

    def test_deletion_outside_the_authorization_is_a_proven_violation(self):
        repo, closing = self.make(delete="junk.txt")
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "violation")
        self.assertIn("junk.txt", evidence["extra"])

    def test_shallow_boundary_is_insufficient_not_a_violation(self):
        repo, _closing = self.make()
        (repo.root / "post.txt").write_text("post\n", encoding="utf-8")
        repo.stage_and_commit("post")
        clone = Path(tempfile.mkdtemp(prefix="wf-l02-shallow-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        done = git(repo.root, "clone", "-q", "--depth", "1", f"file://{repo.root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        runner = lambda *args: git(clone, *args)  # noqa: E731
        evidence = runs._record_scope_evidence(
            mock.Mock(root=str(clone)), run_record(head_before=repo.base, token=None), RUN_ID,
            runner)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("this checkout", evidence["reason"])
        self.assertNotIn("problem", evidence)
        self.assertIsNone(runs._record_scope_problem(
            mock.Mock(root=str(clone)), run_record(head_before=repo.base, token=None),
            RUN_ID, runner))

    def test_shallow_clone_that_includes_the_closing_parent_is_verified(self):
        """浅历史深度足够包含结案提交及其父提交时，仍按真实提交核对（不是一律放宽）。"""
        repo, closing = self.make()
        (repo.root / "post.txt").write_text("post\n", encoding="utf-8")
        repo.stage_and_commit("post")
        clone = Path(tempfile.mkdtemp(prefix="wf-l02-shallow-parent-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        # depth=3：post → closing → pre_close（边界），结案提交的父提交仍在检出里
        done = git(repo.root, "clone", "-q", "--depth", "3", f"file://{repo.root}", str(clone))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(git(clone, "rev-parse", "--is-shallow-repository").stdout.strip(), "true")
        runner = lambda *args: git(clone, *args)  # noqa: E731
        evidence = runs._record_scope_evidence(
            mock.Mock(root=str(clone)), run_record(head_before=repo.base), RUN_ID, runner)
        self.assertEqual(evidence["state"], "verified")
        self.assertEqual(evidence["commit"], closing)

    def test_squash_integration_is_insufficient_not_a_violation(self):
        base = _Repo()
        self.addCleanup(base.cleanup)
        # 正常结案 C（父 = base），随后两笔业务提交只改 after.txt；再从 C 的父提交建
        # 分支，把 C 与两笔跟进一起 `git merge --squash`。squash 提交的父仍是 head_before。
        base.write_run(head_before=base.base)
        closing = base.stage_and_commit(close_message(), committer=f"wf-close {TOKEN}")
        for index in range(2):
            (base.root / "after.txt").write_text(f"post {index}\n", encoding="utf-8")
            base.stage_and_commit(f"post {index}")
        git(base.root, "branch", "-f", "with-post", "HEAD")
        closing_parent = git(base.root, "rev-parse", closing + "^").stdout.strip()
        git(base.root, "checkout", "-q", "-B", "squash", closing_parent)
        merged = git(base.root, "merge", "--squash", "with-post")
        self.assertEqual(merged.returncode, 0, merged.stderr)
        squashed = base.stage_and_commit("squash feature")
        evidence = base.evidence(base.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("original closing commit is not in this checkout", evidence["reason"])
        self.assertNotIn("problem", evidence)
        # squash 提交的父仍是 head_before：仅凭父子关系不足以归因
        self.assertEqual(git(base.root, "rev-parse", squashed + "^").stdout.strip(),
                         base.base)

    def test_legacy_squash_without_token_is_insufficient(self):
        base = _Repo()
        self.addCleanup(base.cleanup)
        base.write_run(head_before=base.base, token=None)
        closing = base.stage_and_commit("wf: run finish " + RUN_ID)
        (base.root / "after.txt").write_text("post\n", encoding="utf-8")
        base.stage_and_commit("post")
        git(base.root, "branch", "-f", "with-post", "HEAD")
        closing_parent = git(base.root, "rev-parse", closing + "^").stdout.strip()
        git(base.root, "checkout", "-q", "-B", "squash", closing_parent)
        merged = git(base.root, "merge", "--squash", "with-post")
        self.assertEqual(merged.returncode, 0, merged.stderr)
        base.stage_and_commit("squash feature")
        evidence = base.evidence(base.base, token=None)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertNotIn("problem", evidence)

    def test_legacy_extra_paths_are_insufficient_not_a_violation(self):
        """旧记录没有 committer 令牌：额外路径无法归因，按证据不足而不是越权。"""
        repo, closing = self.make(extra="extra.txt", token=None)
        evidence = repo.evidence(repo.base, token=None)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("extra.txt", evidence["extra"])
        self.assertNotIn("problem", evidence)

    def test_token_message_with_rewritten_committer_is_insufficient(self):
        """autosquash/rebase 保留消息 token 但改写 committer：来源不可证明。"""
        repo, closing = self.make()
        amended = git(repo.root, "-c", "user.name=tester", "commit", "--amend", "--no-edit")
        self.assertEqual(amended.returncode, 0, amended.stderr)
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertNotIn("problem", evidence)

    def test_completion_projection_keeps_insufficient_as_content_complete(self):
        """完成投影：证据不足不否定当前内容完整性，只把来源分级列为独立事实。"""
        repo, _closing = self.make()
        (repo.root / "post.txt").write_text("post\n", encoding="utf-8")
        repo.stage_and_commit("post")
        clone = Path(tempfile.mkdtemp(prefix="wf-l02-projection-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(clone, ignore_errors=True))
        git(repo.root, "clone", "-q", "--depth", "1", f"file://{repo.root}", str(clone))
        run = run_record(head_before=repo.base)
        settlement = runs.instance_settlement(mock.Mock(root=str(clone)), run)
        self.assertTrue(settlement["complete"])
        self.assertIsNone(settlement["record_scope_problem"])
        self.assertEqual(settlement["record_scope_evidence"]["state"], "insufficient")
        view = protocol.run_view(mock.Mock(root=str(clone)), run)
        self.assertTrue(view["complete"])
        self.assertEqual(view["record_scope_evidence"]["state"], "insufficient")
        text = protocol.next_for_run(
            {"terminal": "normal", "complete": True,
             "record_scope_evidence": {"state": "insufficient"}}, {})
        self.assertIn("无法证明结案提交的来源", text)
        self.assertIn("不要据此 revert", text)
        self.assertNotIn("`git revert`", text)


if __name__ == "__main__":
    unittest.main()
