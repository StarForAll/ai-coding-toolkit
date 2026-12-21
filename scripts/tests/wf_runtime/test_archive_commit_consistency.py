"""R1：归档提交内容一致性与提交后事实（2026-12-11）。

四条判据，全部落在既有入口上（不新增原因码）：
- 预检之后有人改了交付文件 → `_commit_paths` 在**任何 `git add` 之前**按工作树重算同一份
  摘要并比对，不一致就拒绝提交（HEAD 不变、不产生业务提交），**索引原样保留**——用户已暂存
  的部分改动不会被这次拒绝清掉（`git reset` 会把它恢复到 HEAD，实测会丢暂存）；
- 提交成功之后同一路径又出现的差异只作 `post_commit_edits` 事实（用 git 自己的
  `status --porcelain`，因此 `.gitattributes` 的换行/clean 过滤不会造成假阳性），不再被
  `uncommitted_paths` 误判成 `WF_PERSISTENCE_FAILED`；
- 持久化只按**实际提交的路径**判定：仍待交付却不在这次提交里的路径才是失败；
- 声明边界：`git commit` 与最后一次读取之间仍有极小窗口，窗口内的并发改写由提交后的
  状态比对报出来（`WF_CHECK_STALE`），不在提交前伪造"已拦住"。
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import scope, tasks as tasks_mod  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=str(root),
                          capture_output=True, text=True, check=False)


class _RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "tests@example.com")
        git(self.root, "config", "user.name", "tests")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        (self.root / "b.txt").write_text("keep\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")

    def head(self):
        return git(self.root, "rev-parse", "HEAD").stdout.strip()

    def commits(self):
        return int(git(self.root, "rev-list", "--count", "HEAD").stdout.strip())


class StagedDigestTest(_RepoCase):
    def test_content_identity_is_stable_for_the_same_worktree_content(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        first = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        self.assertTrue(str(first["a.txt"]).startswith("100644:"))
        self.assertEqual(tasks_mod.delivery_blob_ids(self.root, ["a.txt"]), first)
        result = tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                         expected_ids=first)
        self.assertTrue(result["committed"])
        self.assertEqual(tasks_mod.post_commit_edits(self.root, ["a.txt"],
                                                     commit=result["head"]), [])

    def test_changed_content_between_precheck_and_stage_is_refused(self):
        """AC1：预检后、提交前改交付文件 → `git commit` 之前拒绝，HEAD 不变。"""
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        # 预检之后、暂存之前另一会话改了同一路径
        (self.root / "a.txt").write_text("v3 from another session\n", encoding="utf-8")
        before = self.head()
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                    expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["reason"], "delivery content changed after precheck")
        self.assertEqual(facts["paths"], ["a.txt"])
        self.assertNotEqual(facts["expected"]["a.txt"], facts["actual"]["a.txt"])
        self.assertTrue(facts["index_untouched"])
        self.assertEqual(self.head(), before)          # 没有产生业务提交
        self.assertEqual(self.commits(), 1)
        # 工作树内容仍在（未提交），留给调用方核对/重新 Check
        self.assertIn("a.txt", scope.uncommitted_paths(self.root))

    def test_refusal_keeps_the_developers_existing_staging(self):
        """拒绝不得清掉用户已暂存的内容（旧实现 `git reset` 会把它恢复到 HEAD，实测丢暂存）。"""
        (self.root / "a.txt").write_text("v2-staged\n", encoding="utf-8")
        git(self.root, "add", "a.txt")                 # 开发者先暂存了一部分改动
        (self.root / "a.txt").write_text("v3-other-session\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        (self.root / "a.txt").write_text("v4-after-precheck\n", encoding="utf-8")
        with self.assertRaises(tasks_mod.TaskError):
            tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                    expected_ids=expected)
        staged = git(self.root, "show", ":a.txt").stdout
        self.assertEqual(staged, "v2-staged\n")        # 暂存区原样保留
        self.assertEqual(self.commits(), 1)

    def test_same_path_staging_is_refused_before_any_index_write(self):
        """b2（2026-12-14 复核缺陷 1）：同路径独立暂存时**提交前**阻断，索引不被覆盖。

        旧实现在这里 `git add` 把索引换成整份工作树内容，只在提交失败时按快照恢复——
        提交成功那条路径上开发者的分块暂存就永久消失（真实归档重试复现）。现在这条输入
        在任何索引写入之前就被拒绝：`WF_WORKSPACE_UNRESOLVED` + `facts.conflicts`，
        索引与 HEAD 原样，出口是"提交它或 `git restore --staged` 后重入"。
        """
        (self.root / "a.txt").write_text("v2-partial\n", encoding="utf-8")
        git(self.root, "add", "a.txt")                 # 开发者只暂存了一部分
        (self.root / "a.txt").write_text("v3-full\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        before = self.head()
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                    expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertEqual(facts["paths"], ["a.txt"])
        self.assertTrue(facts["index_untouched"])
        self.assertEqual(facts["conflicts"][0]["path"], "a.txt")
        self.assertTrue(facts["conflicts"][0]["index"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v2-partial\n")
        self.assertEqual(self.head(), before)          # 没有产生任何提交
        self.assertEqual(self.commits(), 1)

    def test_failed_commit_restores_the_developers_staging(self):
        """b2：`git commit` 失败（hook/签名）时索引按提交前状态恢复，不把整份内容留在暂存区。

        没有同路径独立暂存（索引 == HEAD）时才走提交：`git add` 会把索引写成整份工作树
        内容，提交失败必须还原，否则工作区凭空多出开发者没暂存过的 staged 变更。
        """
        (self.root / "a.txt").write_text("v3-full\n", encoding="utf-8")
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                    expected_ids=expected)
        self.assertEqual(caught.exception.facts["command"], "git commit")
        self.assertTrue(caught.exception.facts["index_restored"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v1\n")
        self.assertEqual(self.commits(), 1)             # HEAD 未推进

    def test_permission_change_is_part_of_the_identity(self):
        """b1：`chmod +x` 只改 mode、不换 blob——模式必须一起进身份，否则未验证的权限会随提交落库。"""
        script = self.root / "s.sh"
        script.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "script")
        expected = tasks_mod.delivery_blob_ids(self.root, ["s.sh"])
        self.assertTrue(str(expected["s.sh"]).startswith("100644:"), expected)
        script.chmod(0o755)                                  # Check 之后被改权限
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._commit_paths(self.root, ["s.sh"], "wf: complete t1",
                                    expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(facts["reason"], "delivery content changed after precheck")
        self.assertTrue(facts["actual"]["s.sh"].startswith("100755:"))
        self.assertEqual(self.commits(), 2)                  # 拒绝发生在提交之前

    def test_crlf_normalisation_is_not_a_content_mismatch(self):
        """`.gitattributes` 的 `text eol=crlf` 会让 blob 与工作树字节不同，不能因此报失败。"""
        (self.root / ".gitattributes").write_text("*.txt text eol=crlf\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "attributes")
        (self.root / "a.txt").write_bytes(b"line1\r\nline3\r\n")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        result = tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                         expected_ids=expected)
        self.assertTrue(result["committed"])
        self.assertEqual(tasks_mod.post_commit_edits(self.root, ["a.txt"],
                                                     commit=result["head"]), [])

    def test_unchanged_content_commits(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        result = tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                         expected_ids=expected)
        self.assertTrue(result["committed"])
        self.assertEqual(result["paths"], ["a.txt"])
        # 刚提交完、没有新编辑：git 状态干净 → 事实为空
        self.assertEqual(tasks_mod.post_commit_edits(self.root, ["a.txt"],
                                                     commit=result["head"]), [])

    def test_deleted_path_keeps_the_existing_literal_handling(self):
        (self.root / "a.txt").unlink()
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        result = tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                         expected_ids=expected)
        self.assertTrue(result["committed"])
        self.assertEqual(result["paths"], ["a.txt"])
        self.assertEqual(git(self.root, "cat-file", "-e", "HEAD:a.txt").returncode != 0, True)


class PostCommitEditsTest(_RepoCase):
    def _commit(self, name="a.txt", text="v2\n"):
        (self.root / name).write_text(text, encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, [name])
        return tasks_mod._commit_paths(self.root, [name], "wf: complete t1",
                                       expected_ids=expected)

    def test_post_commit_edit_is_a_fact_not_a_persistence_failure(self):
        """AC2：提交成功后修改同一路径 → 事实，不报 WF_PERSISTENCE_FAILED。"""
        result = self._commit()
        (self.root / "a.txt").write_text("v3 after commit\n", encoding="utf-8")
        ctx = mock.Mock(root=str(self.root))
        with mock.patch.object(tasks_mod, "pending_delivery_paths", return_value=["a.txt"]):
            ok, code, facts = tasks_mod.changes_persisted_fact(ctx, {"id": "t1"}, result)
        self.assertTrue(ok)
        self.assertIsNone(code)
        self.assertEqual(facts["paths"], ["a.txt"])
        self.assertEqual([item["path"] for item in facts["post_commit_edits"]], ["a.txt"])
        edit = facts["post_commit_edits"][0]
        self.assertEqual(edit["status"], " M a.txt")    # git 的状态行原样留给人看
        self.assertEqual(edit["commit"], result["head"])

    def test_pending_path_outside_the_commit_is_a_real_failure(self):
        result = self._commit()
        # 预检之后才出现的待交付路径：没进这次提交 → 持久化失败（不是"提交后编辑"）
        (self.root / "b.txt").write_text("late delivery\n", encoding="utf-8")
        ctx = mock.Mock(root=str(self.root))
        with mock.patch.object(tasks_mod, "pending_delivery_paths",
                               return_value=["a.txt", "b.txt"]):
            ok, code, facts = tasks_mod.changes_persisted_fact(ctx, {"id": "t1"}, result)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["pending_paths"], ["b.txt"])

    def test_legacy_call_without_commit_result_keeps_the_old_verdict(self):
        ctx = mock.Mock(root=str(self.root))
        with mock.patch.object(tasks_mod, "pending_delivery_paths", return_value=["a.txt"]):
            ok, code, _facts = tasks_mod.changes_persisted_fact(ctx, {"id": "t1"})
        self.assertFalse(ok)
        self.assertEqual(code, "WF_COMMIT_NOT_AUTHORIZED")


class ContentOnlyDeltaTest(unittest.TestCase):
    """提交窗口前后状态差的分类：只有内容摘要变才算"提交后编辑可解释"。"""

    def _state(self, content="c1", identity=None, plan="v1", paths="p1"):
        return {"identity": identity or {"id": "ck1"},
                "anchor": {"anchor": "sha256:anchor",
                           "parts": {"content_digest": content, "paths_digest": paths,
                                     "plan_version": plan}},
                "plan_version": plan}

    def test_content_only_change_is_recognised(self):
        self.assertTrue(tasks_mod._content_only_delta(self._state("c1"), self._state("c2")))

    def test_identical_states_are_not_a_delta(self):
        self.assertFalse(tasks_mod._content_only_delta(self._state("c1"), self._state("c1")))

    def test_record_identity_change_falls_back_to_full_gate(self):
        self.assertFalse(tasks_mod._content_only_delta(
            self._state("c1"), self._state("c2", identity={"id": "ck2"})))

    def test_plan_change_falls_back_to_full_gate(self):
        self.assertFalse(tasks_mod._content_only_delta(
            self._state("c1"), self._state("c2", plan="v2")))

    def test_anchor_error_falls_back_to_full_gate(self):
        broken = self._state("c2")
        broken["anchor"] = {"error": ("WF_CHECK_STALE", {})}
        self.assertFalse(tasks_mod._content_only_delta(self._state("c1"), broken))


if __name__ == "__main__":
    unittest.main()


PRD = """# t

<!-- wf-plan:v1 -->
````json
{"schema_version": 1, "touch_paths": ["a.txt"],
 "acceptance": [{"id": "a1", "statement": "ok", "verification_ids": []}],
 "verifications": []}
````
"""


class _Args:
    def __init__(self, argv):
        self.argv = list(argv)

    def value(self, name):
        if name in self.argv:
            at = self.argv.index(name)
            return self.argv[at + 1] if at + 1 < len(self.argv) else None
        return None

    def flag(self, name):
        return name in self.argv


class ArchiveWindowTest(_RepoCase):
    """AC1/AC2 的入口级断言：预检窗口里的改动被拒、提交后的编辑只作事实。"""

    def setUp(self):
        super().setUp()
        self.task_id = "t-window"
        directory = self.root / ".wf" / "tasks" / self.task_id
        directory.mkdir(parents=True)
        (directory / "prd.md").write_text(PRD, encoding="utf-8")
        self.baseline = self.head()
        records = __import__("wflib.records", fromlist=["x"])
        records.write_json(directory / "task.json", {
            "id": self.task_id, "title": "窗口", "status": "in_progress", "phase": "finish",
            "baseline_head": self.baseline,
            "plan": {"version": "v1", "complexity": "light", "tdd": False},
            "entry_snapshot": {"touch_paths": ["a.txt"]},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
            "check": {"result": "pass", "anchor": {"check_anchor": "fixture-check"}},
        })
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        confirmation = tasks_mod._archive_confirmation(
            {"id": self.task_id, "check": {"result": "pass", "anchor": {"check_anchor": "fixture-check"}}},
            tasks_mod.delivery_blob_ids(self.root, ["a.txt"]))
        self.decision = self.root / "finish.json"
        self.decision.write_text(__import__("json").dumps([
            {"source": "human:test", "at": "2026-12-11T00:00:00Z",
             "subject": f"finish {self.task_id}", "choice": "finish", "object_digest": confirmation,
             "reason": "结果已核对", "task": self.task_id},
            {"source": "human:test", "at": "2026-12-11T00:00:00Z",
             "subject": ["a.txt"], "choice": "commit", "reason": "同意提交",
             "object_digest": ""},
        ], ensure_ascii=False), encoding="utf-8")

    def archive(self, extra_patches=()):
        import contextlib
        from wflib import gates as gates_mod

        ctx = mock.Mock(root=str(self.root))
        stack = contextlib.ExitStack()
        with stack:
            stack.enter_context(mock.patch.object(tasks_mod, "write_scope"))
            stack.enter_context(mock.patch.object(tasks_mod, "action_holder",
                                                 return_value=(None, {})))
            stack.enter_context(mock.patch.object(gates_mod, "final_gate_nonstep",
                                                 return_value=(True, None, {})))
            stack.enter_context(mock.patch.object(gates_mod, "evaluate", return_value=[]))
            check_mod = __import__("wflib.check", fromlist=["x"])
            stack.enter_context(mock.patch.object(check_mod, "resolve_verifications",
                                                  return_value=[]))
            for patch in extra_patches:
                stack.enter_context(patch)
            return tasks_mod.cmd_archive(ctx, _Args(["--task", self.task_id,
                                                     "--decision", str(self.decision)]))

    def test_change_between_precheck_and_commit_is_refused(self):
        """AC1：预检后、提交前改交付文件 → `git commit` 前拒绝，HEAD 不变、无业务提交。"""
        real = tasks_mod.delivery_blob_ids
        state = {}

        def digest_then_mutate(root, paths, **kwargs):
            # 预检算完"将要提交的字节"之后再有人改同一路径——这正是要拦的窗口。
            out = real(root, paths)
            if not state.get("mutated"):
                state["mutated"] = True
                state["head"] = self.head()
                (self.root / "a.txt").write_text("v3 from another session\n", encoding="utf-8")
            return out

        with self.assertRaises(tasks_mod.TaskError) as caught:
            self.archive([mock.patch.object(tasks_mod, "delivery_blob_ids",
                                            side_effect=digest_then_mutate)])
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(facts["reason"], "delivery content changed after precheck")
        self.assertEqual(facts["paths"], ["a.txt"])
        self.assertNotEqual(facts["expected"]["a.txt"], facts["actual"]["a.txt"])
        self.assertEqual(self.head(), state["head"])       # 业务提交没有产生
        self.assertEqual(self.commits(), 1)

    def test_change_after_precheck_is_refused_before_commit(self):
        """b1：预检返回（状态快照之前）后再改交付文件，仍在 `git commit` 之前拒绝。"""
        real = tasks_mod.archive_precheck
        state = {}

        def precheck_then_mutate(ctx, task):
            out = real(ctx, task)
            state["head"] = self.head()
            (self.root / "a.txt").write_text("v9 after precheck\n", encoding="utf-8")
            return out

        with self.assertRaises(tasks_mod.TaskError) as caught:
            self.archive([mock.patch.object(tasks_mod, "archive_precheck",
                                            side_effect=precheck_then_mutate)])
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(caught.exception.facts["reason"],
                         "delivery content changed after precheck")
        self.assertEqual(self.head(), state["head"])
        self.assertEqual(self.commits(), 1)

    def test_change_inside_the_add_to_commit_window_is_caught_before_commit(self):
        """提交前核对与 `git commit` 之间被人改写 → 仍在**提交之前**拒绝（2026-12-15 收紧）。

        此前这一档只能提交后按树核对发现（HEAD 已带着未核对内容前移）。现在 `_commit_paths`
        在 `git commit` 紧前面再核一次工作树的内容身份——`git commit -- <路径>` 记录的正是
        工作树内容——所以这段窗口里的改写也被挡在提交之前（没有新提交）。

        第二次核对发生在 `git add` 之后：索引已经被本次操作写过，失败时按操作前快照恢复，
        回执不能再声称 `index_untouched=True`。
        """
        real = tasks_mod._require_expected_delivery
        state = {"head": self.head(), "before": self.commits()}

        def check_then_mutate(root, staging, expected):
            real(root, staging, expected)
            (self.root / "a.txt").write_text("v10 inside window\n", encoding="utf-8")

        with self.assertRaises(tasks_mod.TaskError) as caught:
            self.archive([mock.patch.object(tasks_mod, "_require_expected_delivery",
                                            side_effect=check_then_mutate)])
        facts = caught.exception.facts
        self.assertEqual(facts["reason"], "delivery content changed after precheck")
        self.assertFalse(facts["index_untouched"])
        self.assertTrue(facts["index_restored"])
        self.assertEqual(facts["index_restore_detail"]["problems"], [])
        self.assertEqual(self.commits(), state["before"])       # 没有产生提交
        self.assertEqual(self.head(), state["head"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v1\n")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"),
                         "v10 inside window\n")

    def test_second_content_check_after_restage_preserves_external_index(self):
        """预检通过 → git add → 外部进程改写并重新暂存 → 第二次核对失败后保留外部暂存。"""
        (self.root / "other.txt").write_text("user-staged\n", encoding="utf-8")
        git(self.root, "add", "other.txt")             # 用户独立暂存必须保留
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        real = tasks_mod._require_expected_delivery
        state = {"calls": 0, "head": self.head()}

        def check_then_restage(root, staging, wanted):
            state["calls"] += 1
            if state["calls"] == 2:
                (self.root / "a.txt").write_text("v3 external\n", encoding="utf-8")
                git(self.root, "add", "--", "a.txt")
            return real(root, staging, wanted)

        with mock.patch.object(tasks_mod, "_require_expected_delivery",
                               side_effect=check_then_restage):
            with self.assertRaises(tasks_mod.TaskError) as caught:
                tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                        expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(state["calls"], 2)
        self.assertEqual(self.head(), state["head"])   # HEAD 未前移
        self.assertFalse(facts["index_untouched"])
        self.assertTrue(facts["index_restored"])
        self.assertEqual(facts["index_restore_detail"]["problems"], [])
        preserved = [item["path"] for item in facts["index_restore_detail"].get("preserved") or []]
        self.assertEqual(preserved, ["a.txt"])
        self.assertEqual(facts.get("index_preserved_external"),
                         facts["index_restore_detail"]["preserved"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v3 external\n")
        self.assertEqual(git(self.root, "show", ":other.txt").stdout, "user-staged\n")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"),
                         "v3 external\n")              # 工作树外部修改保留
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only").stdout.split(),
                         ["a.txt", "other.txt"])

    def test_commit_failure_preserves_external_same_path_index(self):
        """提交失败时同样只撤销本次操作的索引改动，外部重新暂存保留并报告。"""
        (self.root / "other.txt").write_text("user-staged\n", encoding="utf-8")
        git(self.root, "add", "other.txt")
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        head_before = self.head()
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
        real_run = tasks_mod.subprocess.run
        state = {"done": False}

        def external_stage_before_commit(cmd, *args, **kwargs):
            if (not state["done"] and isinstance(cmd, list) and "commit" in cmd
                    and "-m" in cmd):
                state["done"] = True
                (self.root / "a.txt").write_text("v3 external staged\n", encoding="utf-8")
                real_run(["git", "add", "--", "a.txt"], cwd=str(self.root),
                         capture_output=True, text=True, check=False)
            return real_run(cmd, *args, **kwargs)

        try:
            with mock.patch.object(tasks_mod.subprocess, "run",
                                   side_effect=external_stage_before_commit):
                with self.assertRaises(tasks_mod.TaskError) as caught:
                    tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                            expected_ids=expected)
        finally:
            hook.unlink()
        facts = caught.exception.facts
        self.assertEqual(facts["command"], "git commit")
        self.assertEqual(self.head(), head_before)
        self.assertTrue(facts["index_restored"])
        preserved = [item["path"] for item in facts["index_restore_detail"].get("preserved") or []]
        self.assertEqual(preserved, ["a.txt"])
        self.assertEqual(facts.get("index_preserved_external"),
                         facts["index_restore_detail"]["preserved"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v3 external staged\n")
        self.assertEqual(git(self.root, "show", ":other.txt").stdout, "user-staged\n")
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"),
                         "v3 external staged\n")

    def test_add_failure_preserves_external_same_path_index(self):
        """git add 失败时同样只撤销本次操作仍拥有的索引改动。"""
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        head_before = self.head()
        real_run = tasks_mod.subprocess.run
        state = {"done": False}

        def external_stage_during_failed_add(cmd, *args, **kwargs):
            if (not state["done"] and isinstance(cmd, list) and "add" in cmd
                    and "-A" in cmd and any("a.txt" in str(item) for item in cmd)):
                state["done"] = True
                (self.root / "a.txt").write_text("v3 external staged\n", encoding="utf-8")
                real_run(["git", "add", "--", "a.txt"], cwd=str(self.root),
                         capture_output=True, text=True, check=False)
                return tasks_mod.subprocess.CompletedProcess(cmd, 1, "", "injected add failure")
            return real_run(cmd, *args, **kwargs)

        with mock.patch.object(tasks_mod.subprocess, "run",
                               side_effect=external_stage_during_failed_add):
            with self.assertRaises(tasks_mod.TaskError) as caught:
                tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                        expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(facts["command"], "git add")
        self.assertEqual(self.head(), head_before)
        self.assertTrue(facts["index_restored"])
        preserved = [item["path"] for item in facts["index_restore_detail"].get("preserved") or []]
        self.assertEqual(preserved, ["a.txt"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v3 external staged\n")

    def test_rollback_preserves_external_same_path_index(self):
        """提交树核对失败回退后，hook 重新暂存的同路径内容保留并报告。"""
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        head_before = self.head()
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\n"
                        "printf 'v3 hook staged\\n' > a.txt\n"
                        "git add -- a.txt\n"
                        "exit 0\n", encoding="utf-8")
        hook.chmod(0o755)
        real_run = tasks_mod.subprocess.run
        state = {"done": False}

        def external_stage_before_rollback(cmd, *args, **kwargs):
            if (not state["done"] and isinstance(cmd, list) and "update-ref" in cmd):
                state["done"] = True
                (self.root / "a.txt").write_text("v4 external staged\n", encoding="utf-8")
                real_run(["git", "add", "--", "a.txt"], cwd=str(self.root),
                         capture_output=True, text=True, check=False)
            return real_run(cmd, *args, **kwargs)

        try:
            with mock.patch.object(tasks_mod.subprocess, "run",
                                   side_effect=external_stage_before_rollback):
                with self.assertRaises(tasks_mod.TaskError) as caught:
                    tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                            expected_ids=expected)
        finally:
            hook.unlink()
        facts = caught.exception.facts
        self.assertTrue(facts["rolled_back"])
        self.assertEqual(self.head(), head_before)
        self.assertTrue(facts["index_restored"])
        preserved = [item["path"] for item in facts["index_restore_detail"].get("preserved") or []]
        self.assertEqual(preserved, ["a.txt"])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v4 external staged\n")

    def test_rewriting_precommit_hook_cannot_land_unverified_content(self):
        """pre-commit 改写并重新暂存文件时，那条提交不得留在分支上（2026-12-15 复核缺陷 11）。

        `git commit` 内部的 hook 无法在提交前拦住；提交后按提交树的 blob 身份核对一旦发现
        与预检身份不符，就把这条引用退回 before_head（CAS），并恢复提交前的索引——HEAD 不前移、
        记录不会被当成 done、工作树里 hook 的改写留给人工决定。
        """
        hook = self.root / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\n"
                        "sed -i 's/[[:blank:]]*$//' a.txt\n"
                        "git add -- a.txt\n"
                        "exit 0\n", encoding="utf-8")
        hook.chmod(0o755)
        (self.root / "a.txt").write_text("v2 with trailing spaces   \n", encoding="utf-8")
        before = self.head()
        expected = tasks_mod.delivery_blob_ids(self.root, ["a.txt"])
        with self.assertRaises(tasks_mod.TaskError) as caught:
            tasks_mod._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                    expected_ids=expected)
        facts = caught.exception.facts
        self.assertEqual(facts["reason"], "commit content does not match the precheck content")
        self.assertTrue(facts.get("commit"))
        self.assertTrue(facts.get("rolled_back"))
        self.assertFalse(facts["head_moved"])
        self.assertEqual(self.head(), before)                  # 分支引用退回提交之前
        self.assertEqual(self.commits(), 1)
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v1\n")   # 索引已恢复
        # hook 的改写留在工作树（供人决定保留或撤回），没有被提交
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"),
                         "v2 with trailing spaces\n")

    def test_edit_after_commit_is_reported_as_a_fact(self):
        """AC2：提交成功后修改同一路径 → `post_commit_edits` 事实，不报 WF_PERSISTENCE_FAILED。"""
        real = tasks_mod._commit_paths

        def commit_then_edit(root, paths, message, **kwargs):
            out = real(root, paths, message, **kwargs)
            if str(message).startswith("wf: complete"):
                (self.root / "a.txt").write_text("v4 edited after commit\n", encoding="utf-8")
            return out

        payload = self.archive([mock.patch.object(tasks_mod, "_commit_paths",
                                                  side_effect=commit_then_edit)])
        self.assertEqual(payload["code"], "WF_OK")
        edits = payload["facts"]["post_commit_edits"]
        self.assertEqual([item["path"] for item in edits], ["a.txt"])
        self.assertEqual(edits[0]["status"], " M a.txt")
        # 工作树里的新编辑留在原处，归档记录已持久化
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"),
                         "v4 edited after commit\n")
        self.assertTrue(payload["facts"]["archive_persisted"]["persisted"])


class CommitStageFailureTest(unittest.TestCase):
    """分段提交失败的事实面：哪一段、已落地什么、从哪里续做（唯一实现）。

    2026-12-13 dogfood beta 实测：`_commit_paths` 抛出后，归档命令只有码表通用
    `exit` 与空 facts，恢复指令只在另一条 `status --task` 里。这里锁住两件事：
    原始 git 提交失败要补阶段与重入出口；内容类失败保留它自己的出口（不叠加
    "拿同一份已变内容重试"）。
    """

    def test_raw_commit_failure_gets_stage_and_retry(self):
        exc = tasks_mod.TaskError("WF_PERSISTENCE_FAILED",
                                  {"command": "git commit", "stderr": "hook rejected"})
        wrapped = tasks_mod._commit_stage_failure(
            exc, stage="archive.record", task_id="t1",
            committed={"head": "abc"}, retry="重入 `archive --task t1` 续做记录组提交")
        self.assertEqual(wrapped.facts["stage"], "archive.record")
        self.assertEqual(wrapped.facts["task"], "t1")
        self.assertEqual(wrapped.facts["committed"], {"head": "abc"})
        self.assertIn("重入 `archive --task t1` 续做记录组提交", wrapped.facts["exits"])
        self.assertIsNone(wrapped.next)

    def test_content_change_keeps_its_own_exit_only(self):
        exc = tasks_mod.TaskError("WF_PERSISTENCE_FAILED", {
            "reason": "delivery content changed after precheck",
            "exits": ["重跑 Check 后再归档"]})
        wrapped = tasks_mod._commit_stage_failure(
            exc, stage="archive.business", task_id="t1",
            retry="重入 `archive --task t1`")
        self.assertEqual(wrapped.facts["stage"], "archive.business")
        self.assertEqual(wrapped.facts["exits"], ["重跑 Check 后再归档"])
