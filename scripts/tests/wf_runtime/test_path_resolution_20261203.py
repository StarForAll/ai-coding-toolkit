"""骨架/输入的路径解析根（2026-12-03 盲审 P1/P2）。

三处口径必须一致，否则“照速查表抄一行”就会撞错：

- `--out`：相对路径以 `.wf/` 开头的按项目根解析（项目运行态），其余按任务目录；
  否则 `.wf/.runtime/finish.json` 会落进任务目录内的嵌套目录，并随归档的**记录提交**入库。
- `--from-draft`：读入按进程 CWD；文件不存在必须报“找不到”，不能报成“内容不是列表”
  （后者会让人去改草稿内容而不是改路径）。
- `--review-notes`：统一读入规则（绝对路径或 cwd 相对，`.wf/` 前缀按项目根）；
  骨架的 `--out` 回显绝对 `facts.path`，跨目录时两端给同一个绝对路径。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class DraftOutputPathTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_id = "t-20261203-1"
        self.task_dir = self.root / ".wf/tasks" / f"{self.task_id}-alpha"
        self.task_dir.mkdir(parents=True)
        (self.task_dir / "task.json").write_text(
            json.dumps({"id": self.task_id, "title": "路径", "status": "in_progress"}),
            encoding="utf-8")
        (self.root / ".wf/.runtime").mkdir(parents=True, exist_ok=True)
        self.ctx = type("Ctx", (), {"root": str(self.root)})()

    def tearDown(self):
        self._tmp.cleanup()

    def test_dot_wf_prefix_resolves_against_project_root(self):
        """`.wf/` 前缀按项目根解析；不把 `.wf/.runtime/<name>` 别名到任务草稿区。"""
        path = tasks._draft_output_path(self.ctx, self.task_id, ".wf/.runtime/finish.json")
        self.assertEqual(Path(path), self.root / ".wf/.runtime/finish.json")
        self.assertFalse(path.startswith(str(self.task_dir) + os.sep))

    def test_plain_relative_resolves_against_drafts_dir(self):
        """框架草稿的裸文件名统一落到 `.wf/.runtime/drafts/<task-id>/`。"""
        path = tasks._draft_output_path(self.ctx, self.task_id, "notes.json")
        self.assertEqual(Path(path), self.root / ".wf/.runtime/drafts" / self.task_id / "notes.json")

    def test_absolute_path_is_kept(self):
        target = self.root / ".wf/.runtime/approve.json"
        self.assertEqual(Path(tasks._draft_output_path(self.ctx, self.task_id, str(target))), target)

    def test_dot_wf_prefix_cannot_escape_to_other_task(self):
        """`.wf/` 前缀只改解析根，不放开落点：别的任务目录仍被拒。"""
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._draft_output_path(self.ctx, self.task_id,
                                     ".wf/tasks/t-other/notes.json")
        self.assertEqual(caught.exception.code, "WF_PATH_INVALID")


class FromDraftMissingFileTest(unittest.TestCase):
    def test_missing_draft_reports_not_found(self):
        """缺失草稿报“找不到”，并给出两端路径口径（不冒充格式错误）。"""
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "nope.json")
            with self.assertRaises(cli.CliError) as caught:
                cli._decisions_from_draft(missing, "批准", "t-1", source="human:test")
            facts = caught.exception.facts
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
            self.assertIn("not found", facts["reason"])
            self.assertIn("--out", facts["hint"])


class ReviewNotesResolutionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_id = "t-20261203-2"
        self.task_dir = self.root / ".wf/tasks" / f"{self.task_id}-beta"
        self.task_dir.mkdir(parents=True)
        (self.task_dir / "task.json").write_text(
            json.dumps({"id": self.task_id, "title": "notes", "status": "in_progress"}),
            encoding="utf-8")
        self.ctx = type("Ctx", (), {"root": str(self.root)})()

    def tearDown(self):
        self._tmp.cleanup()

    def test_relative_notes_falls_back_to_cwd(self):
        """原先按项目根传相对路径的脚本不被打破（任务目录里没有时回落 CWD）。"""
        cwd = os.getcwd()
        try:
            os.chdir(self.root)
            (self.root / "notes.json").write_text("{}", encoding="utf-8")
            resolved = tasks._resolve_review_notes(self.ctx, self.task_id, "notes.json")
            self.assertEqual(Path(resolved).resolve(), (self.root / "notes.json").resolve())
        finally:
            os.chdir(cwd)

    def test_absolute_notes_unchanged(self):
        target = self.root / "elsewhere.json"
        self.assertEqual(Path(tasks._resolve_review_notes(self.ctx, self.task_id, str(target))),
                         target)


if __name__ == "__main__":
    unittest.main()


class SharedInputPathResolutionTest(unittest.TestCase):
    """共享读入解析：裸文件名只按草稿区、再 cwd；任务目录内的文件要写显式路径。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.task_id = "t-20261203-3"
        self.task_dir = self.root / ".wf/tasks" / f"{self.task_id}-gamma"
        self.task_dir.mkdir(parents=True)
        (self.task_dir / "task.json").write_text(
            json.dumps({"id": self.task_id, "title": "draft"}), encoding="utf-8")
        (self.task_dir / "approval.json").write_text("[]", encoding="utf-8")
        self._old = (cli._ACTIVE_ROOT, cli._ACTIVE_TASK_ID)
        cli._ACTIVE_ROOT = str(self.root)
        cli._ACTIVE_TASK_ID = self.task_id

    def tearDown(self):
        cli._ACTIVE_ROOT, cli._ACTIVE_TASK_ID = self._old
        self._tmp.cleanup()

    def test_bare_name_does_not_fall_back_to_task_dir(self):
        """裸文件名不回退到任务目录：任务目录内的文件必须写显式路径。"""
        resolved = cli.resolve_input_path("approval.json")
        self.assertEqual(resolved, "approval.json")
        self.assertNotEqual(Path(resolved).resolve(),
                            (self.task_dir / "approval.json").resolve())

    def test_bare_name_prefers_drafts_dir(self):
        drafts = self.root / ".wf/.runtime/drafts" / self.task_id
        drafts.mkdir(parents=True)
        (drafts / "approval.json").write_text("[]", encoding="utf-8")
        resolved = cli.resolve_input_path("approval.json")
        self.assertEqual(Path(resolved).resolve(), (drafts / "approval.json").resolve())

    def test_runtime_path_is_read_literally(self):
        runtime = self.root / ".wf/.runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / "approval.json").write_text("[]", encoding="utf-8")
        resolved = cli.resolve_input_path(".wf/.runtime/approval.json")
        self.assertEqual(Path(resolved).resolve(), (runtime / "approval.json").resolve())

    def test_missing_bare_name_falls_back_to_cwd(self):
        cwd = os.getcwd()
        try:
            os.chdir(self.root)
            (self.root / "elsewhere.json").write_text("[]", encoding="utf-8")
            resolved = cli.resolve_input_path("elsewhere.json")
            self.assertEqual(Path(resolved).resolve(), (self.root / "elsewhere.json").resolve())
        finally:
            os.chdir(cwd)

    def test_from_draft_loader_requires_explicit_task_dir_path(self):
        with self.assertRaises(cli.CliError) as caught:
            cli._load_decision("approval.json")
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertEqual(cli._load_decision(str(self.task_dir / "approval.json")), [])

    def test_quote_extraction_reads_drafts_dir_not_task_dir(self):
        (self.task_dir / "quote.json").write_text(
            json.dumps([{"reason": "task words"}]), encoding="utf-8")
        drafts = self.root / ".wf/.runtime/drafts" / self.task_id
        drafts.mkdir(parents=True)
        (drafts / "quote.json").write_text(
            json.dumps([{"reason": "draft words"}]), encoding="utf-8")
        cwd = os.getcwd()
        try:
            os.chdir(self.root)
            (self.root / "quote.json").write_text(
                json.dumps([{"reason": "cwd words"}]), encoding="utf-8")
            self.assertEqual(tasks._quote_from_draft_or_arg("quote.json", ""), "draft words")
        finally:
            os.chdir(cwd)
