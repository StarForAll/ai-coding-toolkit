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

    def test_include_preexisting_appends_entry(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft", include_preexisting=True)
        self.assertTrue(draft["preexisting_commit_entry"])
        self.assertEqual(self._commit_subjects(draft), [["b.txt"]])
        self.assertIsNone(draft["preexisting_suggested_entry"])

    def test_from_draft_can_include_the_suggested_entry(self):
        draft = tasks_mod._archive_draft(self._ctx(), "t-draft")
        entries = list(draft["entries"]) + [draft["preexisting_suggested_entry"]]
        path = self.root / "draft.json"
        path.write_text(json.dumps({"facts": {"draft": entries}}), encoding="utf-8")
        from wflib import cli
        decisions = cli._decisions_from_draft(str(path), "同意归档", "t-draft",
                                              source="human:test")
        commit = [item for item in decisions if item.get("choice") == "commit"]
        self.assertEqual(len(commit), 1)
        self.assertEqual(commit[0]["subject"], ["b.txt"])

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


if __name__ == "__main__":
    unittest.main()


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
