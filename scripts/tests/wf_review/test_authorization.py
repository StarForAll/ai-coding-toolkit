
"""P4/K6：不可逆动作的确认与脱敏入库。

防的失败（dogfood F1/F2 与 v42 §2）：授权被当成"模型转录的 human:chat"塞进自由文本；
外发内容与删除清单的原文直接进了 commit。仓库级规则文件（原 K6 第 5 类）的确认已彻底
退役（2026-12-13 人裁）：`repo_rules` 不再是 authorize 动作，规则文件随提交授权覆盖即可。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import authorize  # noqa: E402


class RedactionTest(unittest.TestCase):
    DECISION = {"choice": "commit", "paths": ["src/a.py"], "content": "外发全文：客户数据",
                "items": [{"path": "x", "detail": "删除明细"}], "quote": "人已确认", "human": "xzc"}

    def test_runtime_only_fields_are_dropped(self):
        kept, _digest = authorize.redact(self.DECISION)
        self.assertNotIn("content", kept)
        self.assertNotIn("items", kept)
        self.assertEqual(kept["paths"], ["src/a.py"])
        self.assertEqual(kept["quote"], "人已确认")

    def test_kept_copy_carries_original_digest_and_redaction_record(self):
        kept, digest = authorize.redact(self.DECISION)
        self.assertEqual(kept["original_digest"], digest)
        self.assertEqual(kept["redaction"]["source"], "protocol/redaction.json")
        self.assertIn("content", kept["redaction"]["dropped_keys"])

    def test_digest_is_recomputable_from_the_original(self):
        _kept, digest = authorize.redact(self.DECISION)
        _again, second = authorize.redact(dict(self.DECISION))
        self.assertEqual(digest, second)


class AuthorizationFileTest(unittest.TestCase):
    def test_authorization_lands_in_task_dir_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            task_dir = Path(tmp) / ".wf/tasks/2026-x"
            task_dir.mkdir(parents=True)
            runtime = Path(tmp) / ".wf/.runtime/decisions"
            info = authorize.record_authorization(task_dir, "expand",
                                                  {"choice": "expand", "content": "秘密全文",
                                                   "paths": ["src/a.py"]},
                                                  raw_copy_dir=runtime)
            committed = Path(info["path"]).read_text(encoding="utf-8")
            self.assertIn("src/a.py", committed)
            self.assertNotIn("秘密全文", committed)
            raw = (runtime / "authorization-expand.raw.json").read_text(encoding="utf-8")
            self.assertIn("秘密全文", raw)          # 敏感原文只在 runtime
            self.assertIsNotNone(authorize.require(task_dir, "expand"))
            self.assertIsNone(authorize.require(task_dir, "delete"))

    def test_unknown_action_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                authorize.record_authorization(tmp, "随便", {})


class MinimalTaskRecordEntryTest(unittest.TestCase):
    """S3/PRD R3：任务记录里的授权只留六个字段，值取脱敏副本。"""

    def test_entry_has_only_the_designed_fields(self):
        stored = {"action": "delete", "paths": ["build/old.py"], "quote": "人已确认",
                  "at": "2026-12-07T00:00:00.000000Z", "by": "human:test",
                  "content": "客户数据全文", "items": [{"detail": "删除明细"}]}
        entry = authorize.minimal_entry("delete", stored, "sha256:" + "a" * 64)
        self.assertEqual(sorted(entry), ["action", "at", "by", "content_digest", "paths", "quote"])
        self.assertEqual(entry["paths"], ["build/old.py"])
        self.assertEqual(entry["content_digest"], "sha256:" + "a" * 64)
        self.assertNotIn("客户数据全文", json.dumps(entry, ensure_ascii=False))
        self.assertNotIn("删除明细", json.dumps(entry, ensure_ascii=False))

    def test_unknown_action_is_refused(self):
        with self.assertRaises(ValueError):
            authorize.minimal_entry("随便", {}, "sha256:" + "a" * 64)


if __name__ == "__main__":
    unittest.main()


class CoverageTest(unittest.TestCase):
    """K6 第 2/4 类：确认必须覆盖具体路径（glob 允许），没确认就整批未覆盖。"""

    def test_no_authorization_means_nothing_covered(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            covered, uncovered = authorize.covers(tmp, "expand", ["src/x.py"], root=tmp)
        self.assertFalse(covered)
        self.assertEqual(uncovered, ["src/x.py"])

    def test_glob_authorization_covers_the_path(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("src/x.py", "src/deep/y.py"):
                path = Path(tmp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("x\n", encoding="utf-8")
            authorize.record_authorization(tmp, "expand",
                                           {"choice": "expand", "paths": ["src/**"], "quote": "人确认扩面"})
            covered, uncovered = authorize.covers(tmp, "expand", ["src/x.py", "src/deep/y.py"], root=tmp)
        self.assertTrue(covered)
        self.assertEqual(uncovered, [])

    def test_partial_coverage_reports_the_rest(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "docs").mkdir()
            Path(tmp, "docs/old.md").write_text("old\n", encoding="utf-8")
            authorize.record_authorization(tmp, "delete",
                                           {"choice": "delete", "paths": ["docs/old.md"], "quote": "人确认删除"},
                                           root=tmp)
            covered, uncovered = authorize.covers(tmp, "delete", ["docs/old.md", "docs/other.md"], root=tmp)
        self.assertFalse(covered)
        self.assertEqual(uncovered, ["docs/other.md"])

    def test_authorization_for_another_action_does_not_count(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            authorize.record_authorization(tmp, "delete", {"choice": "delete", "paths": ["src/**"]},
                                           root=tmp)
            covered, uncovered = authorize.covers(tmp, "expand", ["src/x.py"], root=tmp)
        self.assertFalse(covered)


class ArchiveContractTest(unittest.TestCase):
    def test_archive_reports_three_stages_and_guards(self):
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/tasks.py").read_text(encoding="utf-8")
        self.assertIn('"stage": "business"', source)
        self.assertIn('"stage": "record"', source)
        self.assertIn('"stage": "runtime"', source)
        self.assertIn("vendor_paths", source)          # K5 守卫
        # K6 第 5 类已彻底退役（2026-12-13 人裁）：归档守卫只核提交授权覆盖；
        # 未覆盖路径由 WF_WIP_UNRESOLVED 拦。
        self.assertIn("uncovered_commit_paths", source)
        self.assertNotIn('"WF_REPO_RULES_NOT_AUTHORIZED"', source)


class MovedDirectoryCommitTest(unittest.TestCase):
    """目录移动的提交必须同时把旧路径删除纳入暂存（2026-11-30 复核 13）。

    同名函数覆盖会让 moved_from 的删除枚举按"字符"处理，旧文件留在 HEAD，
    干净检出出现两份同 id 记录。
    """

    def test_moved_from_stages_old_deletions(self):
        import os
        import subprocess

        from wflib import tasks

        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=tmp, check=True)
            info_dir = Path(tmp) / ".git" / "info"
            info_dir.mkdir(parents=True, exist_ok=True)
            (info_dir / "exclude").write_text("/.wf-lock\n/.wf/\n", encoding="utf-8")
            old = Path(tmp) / "old"
            old.mkdir()
            (old / "a.md").write_text("a\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=tmp, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp, check=True)
            new = Path(tmp) / "new"
            os.rename(old, new)
            expected = tasks.delivery_blob_ids(tmp, ["new/a.md"])
            result = tasks._commit_paths(tmp, ["new/a.md"], "wf: move", moved_from="old",
                                         expected_ids=expected)
            self.assertTrue(result.get("committed"), result)
            tree = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD"],
                                  cwd=tmp, capture_output=True, text=True, check=True).stdout
            self.assertEqual([line for line in tree.splitlines() if line], ["new/a.md"])
            dirty = subprocess.run(["git", "status", "--porcelain"], cwd=tmp,
                                   capture_output=True, text=True, check=True).stdout
            self.assertEqual(dirty.strip(), "")


class MoveTaskIntentTest(unittest.TestCase):
    """目录移动的来源必须先落进源记录（复核 13）：move 后崩溃也能重入核删除。"""

    def test_source_record_has_moved_from_before_move(self):
        import shutil

        from wflib import tasks

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, ".wf", "tasks", "T-x")
            src.mkdir(parents=True)
            (src / "task.json").write_text(json.dumps({"id": "T", "revision": 0}), encoding="utf-8")
            dst = Path(tmp, ".wf", "tasks", "archive", "2026-12", "T-x")

            real_move = shutil.move

            def move_then_crash(source, destination):
                real_move(source, destination)
                raise RuntimeError("crash after move")

            with mock.patch.object(tasks.shutil, "move", side_effect=move_then_crash):
                with self.assertRaises(RuntimeError):
                    tasks._move_task(str(tmp), str(src), str(dst), {"id": "T", "revision": 0})
            moved = json.loads((dst / "task.json").read_text(encoding="utf-8"))
            self.assertEqual(moved.get("moved_from"), ".wf/tasks/T-x")


class RunPersistSameCommitTest(unittest.TestCase):
    """实例记录与快照必须在同一 HEAD 提交里（复核 16）：暂存区有不算持久化。"""

    def test_staged_snapshot_is_not_persisted(self):
        import json
        import subprocess

        from wflib import runs

        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
            subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=tmp, check=True)
            run_rel = ".wf/workflow-runs/r.json"
            snap_rel = ".wf/workflow-runs/r/definition.md"
            Path(tmp, ".wf", "workflow-runs", "r").mkdir(parents=True)
            Path(tmp, run_rel).write_text(json.dumps({"action": {"state": "done"}}), encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=tmp, check=True)
            subprocess.run(["git", "commit", "-qm", "run"], cwd=tmp, check=True)
            Path(tmp, snap_rel).write_text("# d2\n", encoding="utf-8")
            subprocess.run(["git", "add", snap_rel], cwd=tmp, check=True)

            class _Ctx:
                root = tmp

            run = {"action": {"state": "done"},
                   "definition": {"snapshot_path": snap_rel}}
            self.assertTrue(runs._run_record_pending(_Ctx(), run, "r")[0])
            subprocess.run(["git", "commit", "-qm", "snap"], cwd=tmp, check=True)
            self.assertFalse(runs._run_record_pending(_Ctx(), run, "r")[0])


class EntryPointContractTest(unittest.TestCase):
    """确认必须有人执行入口，否则守卫会因为"永远没有确认文件"而一律阻断。"""

    def test_authorize_command_exists(self):
        from wflib import cli

        self.assertIn("authorize", cli.COMMANDS)
        self.assertIn("authorize", cli.COMMAND_HELP)
        help_entry = cli.COMMAND_HELP["authorize"]
        self.assertIn("record", help_entry["purpose"])

    def test_authorize_records_all_actions_from_one_file(self):
        """一条命令能落多类确认（人的一次决定覆盖多类动作），且每类单独成文件。

        `commit` 类已删除（提交授权唯一通道是 finish 决定的 commit_grants）；`repo_rules`
        已彻底退役（2026-12-13）。此处按真实三类断言。
        """
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for action in ("delete", "export", "expand"):
                decision = {"choice": action, "paths": ["src/x.py"], "quote": "人确认"}
                if action == "export":
                    # 外发确认必须绑定"本次范围"：任务 + 材料类集合
                    decision.update({"task": "t1",
                                     "materials": ["diff", "requirement", "test_results"]})
                info = authorize.record_authorization(tmp, action, decision, root=tmp)
                self.assertTrue(Path(info["path"]).is_file())
                self.assertIsNotNone(authorize.require(tmp, action))
            self.assertEqual(sorted(authorize.ACTIONS),
                             ["delete", "expand", "export"])

    def test_retired_choices_are_rejected(self):
        """`commit` 与 `repo_rules` 都不再是 authorize 动作类——record 直接拒绝，
        CLI 的 draft/show 也只按 ACTIONS 白名单产出。"""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for action in ("commit", "repo_rules"):
                with self.assertRaises(ValueError):
                    authorize.record_authorization(tmp, action,
                                                   {"choice": action, "paths": ["src/**"]})
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/authorize.py").read_text(encoding="utf-8")
        self.assertNotIn('"commit": "提交 / 推送"', source)
        self.assertNotIn('"repo_rules"', source)
        self.assertIn("commit_grants", source)   # 唯一通道句在模块 docstring 声明

    def test_export_guard_is_wired_into_launch(self):
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/review.py").read_text(encoding="utf-8")
        self.assertIn('"export"', source)
        self.assertIn("export_scope_problems", source)
        self.assertIn("missing_action", source)
