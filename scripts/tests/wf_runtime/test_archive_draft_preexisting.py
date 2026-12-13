"""archive --draft 的提交面：preexisting_in_scope 单列为独立 commit 条目（P1）。

防的失败：`preexisting_in_scope` 是 `pending` 的子集，草稿却把整个 `pending`
写进同一条 commit 条目；人按预览确认后，开工前已在的路径被一并提交。默认草稿
默认不把 preexisting 写进 commits，只作 suggested_entry；要接手须显式加入
（或 --include-preexisting）。这样“未表态”不会被当成“同意纳入”。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks as tasks_mod  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root),
                          capture_output=True, text=True, check=False)


class ArchiveDraftPreexistingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        # 开工前已在、命中触碰面的未提交路径
        (self.root / "b.txt").write_text("pre-existing work\n", encoding="utf-8")
        task_dir = self.root / ".wf" / "tasks" / "t-draft"
        task_dir.mkdir(parents=True)
        self.task = {"id": "t-draft", "title": "草稿提交面", "status": "in_progress",
                     "phase": "finish", "baseline_head": None,
                     "entry_snapshot": {"touch_paths": ["b.txt"],
                                        "preexisting_uncommitted": ["b.txt"]},
                     "plan": {"version": "v1", "complexity": "light"},
                     "execution": {"required_steps": [], "actions": [],
                                   "human_decisions": [], "debug_declarations": []}}
        (task_dir / "task.json").write_text(json.dumps(self.task), encoding="utf-8")

    def _ctx(self):
        import types

        return types.SimpleNamespace(root=str(self.root), debug_threshold=lambda: 3)

    def _commit_subjects(self, draft):
        return [entry.get("subject") for entry in draft["entries"]
                if entry.get("choice") == "commit"]

    def test_default_draft_suggests_but_does_not_include_preexisting(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft")
        self.assertEqual(draft["entries"][0]["task"], "t-draft")
        self.assertEqual(draft["preexisting_in_scope"], ["b.txt"])
        self.assertFalse(draft["preexisting_commit_entry"])
        # 本次交付没有独立路径；preexisting 默认不写进 commits，只作建议。
        self.assertEqual(self._commit_subjects(draft), [])
        self.assertEqual(draft["preexisting_suggested_entry"]["subject"], ["b.txt"])

    def test_finish_subject_is_mechanism_filled_without_todo(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft")
        finish = next(item for item in draft["entries"] if item.get("choice") == "finish")
        self.assertEqual(finish["subject"], "finish t-draft")
        self.assertNotIn("TODO", finish["subject"])

    def test_include_preexisting_appends_entry(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft", include_preexisting=True)
        self.assertTrue(draft["preexisting_commit_entry"])
        self.assertEqual(self._commit_subjects(draft), [["b.txt"]])
        self.assertIsNone(draft["preexisting_suggested_entry"])

    def test_from_draft_can_include_the_suggested_entry(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft")
        entries = [dict(item, subject=(item.get("subject") or "").replace(
            "TODO（人写：已了解结果与未核实项）", "已了解结果与未核实项：无")
            if item.get("choice") == "finish" else item.get("subject"))
            for item in draft["entries"]] + [draft["preexisting_suggested_entry"]]
        path = self.root / "draft.json"
        path.write_text(json.dumps({"facts": {"draft": entries}}), encoding="utf-8")
        from wflib import cli
        decisions = cli._decisions_from_draft(str(path), "同意归档", "t-draft",
                                              source="human:test")
        commit = [item for item in decisions if item.get("choice") == "commit"]
        self.assertEqual(len(commit), 1)
        self.assertEqual(commit[0]["subject"], ["b.txt"])

    def test_draft_projects_out_of_scope_new_paths_into_facts_and_summary(self):
        """面外新增路径必须出现在 `archive --draft` 的 facts 与 summary 里。

        2026-12-10 复核：`_archive_draft` 已算出 `unattributed_new`，但正式入口的
        `facts_payload` 是白名单、没投影它，收工摘要读不到——"工作树跑绿"仍可能被
        当成"回归测试已交付"。
        """
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_regression.py").write_text("def test_x(): pass\n",
                                                                encoding="utf-8")
        (self.root / "b.txt").write_text("pre-existing work\n", encoding="utf-8")

        class Args:
            def value(self, name):
                return "t-draft" if name == "--task" else None

            def flag(self, name):
                return name == "--draft"

        with mock.patch.object(tasks_mod, "write_scope"), \
                mock.patch.object(tasks_mod, "require_held_for", return_value=(None, {})):
            payload = tasks_mod.cmd_archive(self._ctx(), Args())
        facts = payload["facts"]
        self.assertIn("tests/test_regression.py", facts["unattributed_new"])
        summary = "\n".join(facts["summary"])
        self.assertIn("面外新增、不会随本次提交", summary)
        self.assertIn("tests/test_regression.py", summary)

    def test_draft_out_writes_entries_and_refuses_overwrite(self):
        class Args:
            def value(self, name):
                return "t-draft" if name == "--task" else (
                    "draft.json" if name == "--out" else None)

            def flag(self, name):
                return name in ("--draft",)

        with mock.patch.object(tasks_mod, "write_scope"), \
                mock.patch.object(tasks_mod, "require_held_for", return_value=(None, {})):
            payload = tasks_mod.cmd_archive(self._ctx(), Args())
        written = payload["facts"]["written"]
        self.assertTrue((self.root / written).exists())
        self.assertEqual(payload["facts"]["preexisting_suggested_entry"]["subject"], ["b.txt"])
        self.assertIn("默认**未**纳入提交", payload["next"])
        with self.assertRaises(tasks_mod.TaskError) as caught:
            with mock.patch.object(tasks_mod, "write_scope"), \
                    mock.patch.object(tasks_mod, "require_held_for", return_value=(None, {})):
                tasks_mod.cmd_archive(self._ctx(), Args())
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")  # 草稿已存在属用法问题，不是记录损坏


class SeenPathsUnionTest(unittest.TestCase):
    def test_union_of_two_commit_entries(self):
        entries = [
            {"choice": "finish", "subject": "finish t"},
            {"choice": "commit", "subject": ["a.txt"]},
            {"choice": "commit", "subject": ["b.txt", "c.txt"]},
        ]
        self.assertEqual(tasks_mod._commit_subject_union(entries),
                         {"a.txt", "b.txt", "c.txt"})

    def test_non_commit_entries_are_ignored(self):
        entries = [{"choice": "finish", "subject": ["a.txt"]}]
        self.assertEqual(tasks_mod._commit_subject_union(entries), set())


class VerificationInputCommitGapTest(unittest.TestCase):
    """草稿必须报出"本次绿读过、却不随本次提交"的验证输入（事实，不阻断）。

    防的失败：验证在共享工作树执行，未提交的输入让 Check 绿；归档只提交交付集合，
    从提交检出后相关验证失败，而人签时看不到这层差别。两条口径分别断言：
    面内未变路径可被接手（`--include-preexisting` 后缺口关闭）；面外路径接手需要扩面。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "caller.py").write_text("v1\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        # 开工前已在、未提交的验证输入
        (self.root / "parser.py").write_text("user fix\n", encoding="utf-8")
        (self.root / ".wf" / "tasks" / "t-input").mkdir(parents=True)
        self._write_task(touch=["caller.py", "parser.py"])

    def _write_task(self, touch):
        self.task = {
            "id": "t-input", "title": "验证输入缺口", "status": "in_progress",
            "phase": "finish", "baseline_head": None,
            "entry_snapshot": {"touch_paths": list(touch),
                               "preexisting_uncommitted": ["parser.py"]},
            "plan": {"version": "v1", "complexity": "light",
                     "verifications": [{"id": "v1", "required": True,
                                        "invocation": {"kind": "argv", "argv": ["true"]},
                                        "cwd": ".", "input_refs": [
                                            {"from": "project", "path": "parser.py"}]}]},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
        }
        (self.root / ".wf" / "tasks" / "t-input" / "task.json").write_text(
            json.dumps(self.task), encoding="utf-8")

    def _ctx(self):
        import types

        return types.SimpleNamespace(root=str(self.root), debug_threshold=lambda: 3)

    def test_in_surface_input_is_reported_then_takeable(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-input")
        self.assertEqual(draft["verification_inputs"]["uncommitted"], ["parser.py"])
        self.assertEqual(draft["verification_inputs"]["not_committed"], ["parser.py"])
        taken = tasks_mod._archive_draft(self._ctx(), "t-input", include_preexisting=True)
        self.assertEqual(taken["verification_inputs"]["uncommitted"], ["parser.py"])
        self.assertEqual(taken["verification_inputs"]["not_committed"], [])

    def test_out_of_surface_input_keeps_the_gap(self):
        """面外输入不在交付集合：接手要走扩面，`--include-preexisting` 关不掉缺口。"""
        self._write_task(touch=["caller.py"])
        draft = tasks_mod._archive_draft(self._ctx(), "t-input", include_preexisting=True)
        self.assertEqual(draft["verification_inputs"]["not_committed"], ["parser.py"])

    def test_draft_next_names_the_gap(self):
        class Args:
            def value(self, name):
                return "t-input" if name == "--task" else None

            def flag(self, name):
                return name in ("--draft",)

        with mock.patch.object(tasks_mod, "write_scope"), \
                mock.patch.object(tasks_mod, "require_held_for", return_value=(None, {})):
            payload = tasks_mod.cmd_archive(self._ctx(), Args())
        self.assertIn("verification_inputs.not_committed", payload["next"])
        self.assertIn("parser.py", json.dumps(payload["facts"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()


class ArchiveDraftSummaryUnattributedTest(unittest.TestCase):
    """2026-12-10：面外新增路径必须跟到人签摘要，别让"工作树跑绿"冒充"已交付"。"""

    def _summary(self, facts):
        task = {"check": {"id": "c1", "result": "pass"}, "plan": {}, "knowledge": {},
                "reviews": {}}
        return "\n".join(tasks_mod.archive_draft_summary(task, facts))

    def test_out_of_scope_new_paths_are_visible_and_not_delivered(self):
        text = self._summary({
            "draft": [{"choice": "commit", "subject": ["src/fix.py"]}],
            "unattributed_new": ["tests/test_regression.py"],
        })
        self.assertIn("面外新增、不会随本次提交: 1 条", text)
        self.assertIn("tests/test_regression.py", text)

    def test_unattributed_paths_inside_commit_keep_the_warning(self):
        text = self._summary({
            "draft": [{"choice": "commit", "subject": ["src/fix.py", "tests/test_regression.py"]}],
            "unattributed_new": ["tests/test_regression.py"],
        })
        self.assertIn("未确认属本任务的路径也在提交里", text)
        self.assertNotIn("面外新增、不会随本次提交", text)
