"""L02/N05：结案提交来源的证据分级（2026-12-15；2026-12-16 按 N05 更新）。

反例（0.0.81）：`runs._record_scope_problem` 取"最后一次改动实例记录的提交"并直接
`git show --name-only`。浅克隆里边界提交被当成无父根，`git show` 把整棵树列成新增：
状态页据此宣称结案提交包含授权外路径、建议 `git revert`，`run finish` 重入还把已提交的
done 记录改回 persist_pending；干净克隆里的工作树因此变脏，完成结论在两次调用间摇摆。

N05 之后的来源契约：
- 新提交保留用户正常的作者/提交者身份（不再把令牌写进 committer 名字）；
- `verified`：带匹配 `wf-close-token` 的结案候选提交，父提交可达，改动全部在授权集合内；
- `violation`：已直接证明并保存在 `closing.commit_failure` 的违规（首次提交核对看到后
  随快进提交持久化），不因重新解析历史/消息追加/重开会话/干净克隆而消失；旧 0.0.82
  记录带 committer 令牌证据时仍按旧契约识别真实越权；
- `insufficient`：浅历史边界、squash/merge/rebase 整合、没有父提交，或新格式下带授权外
  路径但没有已保存失败事实（仅靠消息 token 与父子关系无法区分原始越权与合法整合）。
  证据不足不宣称越权，也不改写已完成记录。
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


def git(root, *args, env=None):
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False,
                          env=merged)


def close_message(token=TOKEN, extra_paragraph=None):
    trailer = f"\nwf-close-token: {token}" if token else ""
    message = f"wf: run finish {RUN_ID}\n\nwf-task: {RUN_ID}{trailer}"
    if extra_paragraph:
        message += "\n\n" + extra_paragraph
    return message


def run_record(head_before="", done=True, token=TOKEN, commit_failure=None):
    closing = {"mode": "normal", "record_group": GROUP,
               "commit_grants": GROUP, "objects": []}
    if token:
        closing["close_token"] = token
    if commit_failure is not None:
        closing["commit_failure"] = commit_failure
    return {
        "schema_version": 2, "id": RUN_ID, "workflow_id": "demo-flow",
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
        # 显式 committer 只能用于构造旧 0.0.82 记录夹具：环境变量优先于 -c config，
        # 因此用 env 覆盖而不是 `-c user.name=...`（GIT_COMMITTER_NAME 存在时后者无效）。
        env = {"GIT_COMMITTER_NAME": committer} if committer else None
        done = git(self.root, "commit", "-qm", message, env=env)
        assert done.returncode == 0, done.stderr
        return self.commit()

    def evidence(self, head_before, token=TOKEN, commit_failure=None):
        runner = lambda *args: git(self.root, *args)  # noqa: E731
        ctx = mock.Mock(root=str(self.root))
        run = run_record(head_before=head_before, token=token, commit_failure=commit_failure)
        return runs._record_scope_evidence(ctx, run, RUN_ID, runner)

    def cleanup(self):
        self._tmp.cleanup()


class ScopeEvidenceTest(unittest.TestCase):
    def make(self, extra=None, delete=None, token=TOKEN, legacy_committer=False,
             message=None):
        repo = _Repo()
        self.addCleanup(repo.cleanup)
        repo.write_run(head_before=repo.base, extra=extra, delete=delete, token=token)
        committer = f"wf-close {token}" if legacy_committer and token else None
        closing = repo.stage_and_commit(message or close_message(token), committer=committer)
        return repo, closing

    def test_full_history_with_only_authorized_paths_is_verified(self):
        repo, closing = self.make()
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "verified")
        self.assertEqual(evidence["commit"], closing)
        # 新提交必须保留用户正常 committer 身份（不是 wf-close 令牌）
        committer = git(repo.root, "log", "-1", "--format=%cn", closing).stdout.strip()
        self.assertNotIn("wf-close", committer)
        self.assertIsNone(runs._record_scope_problem(
            mock.Mock(root=str(repo.root)), run_record(head_before=repo.base), RUN_ID,
            lambda *args: git(repo.root, *args)))

    def test_message_with_appended_legal_paragraph_is_still_verified(self):
        """commit-msg 钩子在原消息后追加独立说明段落：token 不在最后一段也必须能识别。"""
        repo, closing = self.make(
            message=close_message(TOKEN, extra_paragraph="Reviewed-by: reviewer@example.com"))
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "verified")
        self.assertEqual(evidence["commit"], closing)

    def test_extra_path_without_persisted_failure_is_insufficient_for_new_records(self):
        """新格式没有 committer 令牌：消息 token + 额外路径无法区分原始越权与合法整合。"""
        repo, closing = self.make(extra="extra.txt")
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertEqual(evidence["commit"], closing)
        self.assertIn("extra.txt", evidence["extra"])
        self.assertNotIn("problem", evidence)
        self.assertIn("cannot be attributed", evidence["reason"])

    def test_persisted_failure_fact_keeps_violation_after_message_append(self):
        """首次失败直接证明的违规保存在记录里：消息再被追加、重新解析历史都不降级。"""
        repo, closing = self.make(
            extra="extra.txt",
            message=close_message(TOKEN, extra_paragraph="Reviewed-by: reviewer@example.com"))
        failure = {"commit": closing, "extra": ["extra.txt"], "changed": [],
                   "paths": ["extra.txt"], "kind": "scope_violation",
                   "rolled_back": False, "head_moved": True,
                   "reason": "commit contains paths outside the authorized set"}
        evidence = repo.evidence(repo.base, commit_failure=failure)
        self.assertEqual(evidence["state"], "violation")
        self.assertEqual(evidence["commit"], closing)
        self.assertEqual(evidence["extra"], ["extra.txt"])
        self.assertIn("extra.txt", evidence["problem"])
        self.assertEqual(evidence.get("evidence"), "persisted_commit_failure")

    def test_deletion_outside_the_authorization_is_a_proven_violation(self):
        repo, closing = self.make(delete="junk.txt")
        failure = {"commit": closing, "extra": ["junk.txt"], "changed": [],
                   "paths": ["junk.txt"], "kind": "scope_violation",
                   "rolled_back": False, "head_moved": True,
                   "reason": "commit contains paths outside the authorized set"}
        evidence = repo.evidence(repo.base, commit_failure=failure)
        self.assertEqual(evidence["state"], "violation")
        self.assertIn("junk.txt", evidence["extra"])

    def test_legacy_0_0_82_committer_token_is_no_longer_compatibility_evidence(self):
        """D1：0.0.82 committer 令牌兼容退役；带授权外路径只按消息 token 证据边界报不足。"""
        repo, closing = self.make(extra="extra.txt", legacy_committer=True)
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertEqual(evidence["commit"], closing)
        self.assertIn("extra.txt", evidence["extra"])

    def test_legacy_committer_token_does_not_override_message_evidence_boundary(self):
        repo, closing = self.make(
            extra="extra.txt", legacy_committer=True,
            message=close_message(TOKEN, extra_paragraph="Reviewed-by: reviewer@example.com"))
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertEqual(evidence["commit"], closing)
        self.assertIn("extra.txt", evidence["extra"])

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
            mock.Mock(root=str(clone)), run_record(head_before=repo.base), RUN_ID,
            runner)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("this checkout", evidence["reason"])
        self.assertNotIn("problem", evidence)
        self.assertIsNone(runs._record_scope_problem(
            mock.Mock(root=str(clone)), run_record(head_before=repo.base),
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
        closing = base.stage_and_commit(close_message())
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

    def test_squash_that_preserves_token_and_message_is_insufficient(self):
        """`git commit -C closing` 保留同一消息/token 且父仍是 head_before：不能误判越权。"""
        base = _Repo()
        self.addCleanup(base.cleanup)
        base.write_run(head_before=base.base)
        closing = base.stage_and_commit(close_message())
        (base.root / "after.txt").write_text("post\n", encoding="utf-8")
        base.stage_and_commit("post")
        git(base.root, "branch", "-f", "with-post", "HEAD")
        closing_parent = git(base.root, "rev-parse", closing + "^").stdout.strip()
        git(base.root, "checkout", "-q", "-B", "squash", closing_parent)
        merged = git(base.root, "merge", "--squash", "with-post")
        self.assertEqual(merged.returncode, 0, merged.stderr)
        committed = git(base.root, "commit", "-C", closing)
        self.assertEqual(committed.returncode, 0, committed.stderr)
        squashed = base.commit()
        self.assertEqual(git(base.root, "rev-parse", squashed + "^").stdout.strip(),
                         base.base)
        self.assertIn("wf-close-token:", git(base.root, "log", "-1", "--format=%B",
                                            squashed).stdout)
        evidence = base.evidence(base.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertNotIn("problem", evidence)
        self.assertEqual(evidence.get("extra"), ["after.txt"])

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
        """没有结案令牌时，Git 中可见的额外路径不构成原始提交归因。"""
        repo, closing = self.make(extra="extra.txt", token=None)
        evidence = repo.evidence(repo.base, token=None)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("extra.txt", git(repo.root, "show", "--format=", "--name-only", closing).stdout)
        self.assertNotIn("commit", evidence)
        self.assertIn("no closing provenance marker", evidence["reason"])
        self.assertNotIn("problem", evidence)

    def test_legacy_subject_and_parent_do_not_prove_clean_close(self):
        repo, _closing = self.make(token=None)
        evidence = repo.evidence(repo.base, token=None)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertNotIn("commit", evidence)

    def test_rewritten_commit_with_token_and_extra_paths_is_insufficient(self):
        """amend/rebase 保留消息 token 并混入额外路径：新格式按证据不足，不判越权。"""
        repo, closing = self.make()
        (repo.root / "extra.txt").write_text("smuggled\n", encoding="utf-8")
        git(repo.root, "add", "extra.txt")
        amended = git(repo.root, "commit", "--amend", "--no-edit")
        self.assertEqual(amended.returncode, 0, amended.stderr)
        evidence = repo.evidence(repo.base)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("extra.txt", evidence["extra"])
        self.assertNotIn("problem", evidence)
        self.assertNotEqual(evidence["commit"], closing)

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
        self.assertIsNone(settlement["record_scope_evidence"])
        report = runs.inspect_closing(mock.Mock(root=str(clone)), run, RUN_ID)
        self.assertEqual(report["record_scope_evidence"]["state"], "insufficient")
        view = protocol.run_view(mock.Mock(root=str(clone)), run)
        self.assertTrue(view["complete"])
        self.assertIsNone(view["record_scope_evidence"])
        text = protocol.next_for_run(
            {"terminal": "normal", "complete": True,
             "record_scope_evidence": {"state": "insufficient"}}, {})
        self.assertIn("无法证明结案提交的来源", text)
        self.assertIn("不要据此 revert", text)
        self.assertNotIn("`git revert`", text)


if __name__ == "__main__":
    unittest.main()
