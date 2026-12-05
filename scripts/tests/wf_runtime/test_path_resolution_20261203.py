"""骨架/输入的路径解析根（2026-12-03 盲审 P1/P2）。

三处口径必须一致，否则“照速查表抄一行”就会撞错：

- `--out`：相对路径以 `.wf/` 开头的按项目根解析（项目运行态），其余按任务目录；
  否则 `.wf/.runtime/finish.json` 会落进任务目录内的嵌套目录，并随归档的**记录提交**入库。
- `--from-draft`：读入按进程 CWD；文件不存在必须报“找不到”，不能报成“内容不是列表”
  （后者会让人去改草稿内容而不是改路径）。
- `--review-notes`：相对路径先按任务目录、再按 CWD——骨架是用任务目录相对的
  `--out notes.json` 写出来的，读回时按同一基准才算闭合。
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
        """`.wf/…` 是项目级根：草稿落到项目运行态，不进任务目录、不随记录提交。"""
        path = tasks._draft_output_path(self.ctx, self.task_id, ".wf/.runtime/finish.json")
        self.assertEqual(Path(path), self.root / ".wf/.runtime/finish.json")
        self.assertFalse(path.startswith(str(self.task_dir) + os.sep))

    def test_plain_relative_resolves_against_task_dir(self):
        """任务内输入（notes.json）仍按任务目录，与 `--review-notes notes.json` 同基准。"""
        path = tasks._draft_output_path(self.ctx, self.task_id, "notes.json")
        self.assertEqual(Path(path), self.task_dir / "notes.json")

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

    def test_relative_notes_found_in_task_dir(self):
        """`--review-notes notes.json` 必须按任务目录找到骨架写出的那份文件。"""
        (self.task_dir / "notes.json").write_text("{}", encoding="utf-8")
        self.assertEqual(Path(tasks._resolve_review_notes(self.ctx, self.task_id, "notes.json")),
                         self.task_dir / "notes.json")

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
