"""本轮复核修复的回归：诊断记录容错、直达通道绑定人看到的内容、
归档未收口不放行换对象、Check 准备/定稿同一摘要基线。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, tasks  # noqa: E402


class WriterRecordToleranceTest(unittest.TestCase):
    def test_corrupt_writer_json_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".wf").mkdir()
            (Path(root) / ".wf" / "writer.json").write_text("{not json", encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            self.assertEqual(ctx.writer(), {})
            self.assertEqual(ctx.writer_record_facts()["status"], "unreadable")

    def test_other_holder_is_a_fact_not_a_block(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".wf").mkdir()
            (Path(root) / ".wf" / "writer.json").write_text(
                json.dumps({"schema_version": 1, "state": "held", "generation": 2,
                            "holder": {"kind": "session", "id": "other", "generation": 2}}),
                encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            with mock.patch.object(cli.Context, "key", return_value="me"):
                _record, view = ctx.require_held()
            self.assertEqual(view.get("writer_record_status"), "other_holder")
            self.assertTrue(view.get("synthetic"))


class DirectChannelBindingTest(unittest.TestCase):
    def _task_root(self):
        root = tempfile.TemporaryDirectory()
        task_dir = Path(root.name) / ".wf" / "tasks" / "t1-t"
        task_dir.mkdir(parents=True)
        records.write_json(task_dir / "task.json", {"id": "t1", "title": "t",
                                                    "status": "not_started", "phase": "plan"})
        (task_dir / "prd.md").write_text("x", encoding="utf-8")
        self.addCleanup(root.cleanup)
        return Path(root.name)

    def test_approve_rejects_a_stale_seen_digest(self):
        root = self._task_root()
        ctx = cli.Context(root, [])
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "require_held_for", return_value=({}, {})):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks._direct_approve(ctx, cli.Args(
                    ["--task", "t1", "--approve", "--quote", "批准",
                     "--seen-digest", "sha256:" + "d" * 64]))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")

    def test_approve_and_commit_require_quote(self):
        for handler, argv in ((tasks._direct_approve, ["--task", "t1"]),
                              (tasks._direct_archive, ["--task", "t1"])):
            with self.assertRaises(tasks.TaskError) as caught:
                handler(None, cli.Args(argv))
            self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")


class ConvergenceSourceContractTest(unittest.TestCase):
    """这几条是跨文件契约，用短断言固定，不打印整份源码。"""

    def _source(self, name):
        return (REPO / "docs/workflows/wf/payload/lib/wflib" / name).read_text(encoding="utf-8")

    def test_check_prepare_and_finalize_share_the_digest_basis(self):
        source = self._source("check.py")
        self.assertIn("unattributed_new_digests", source)
        self.assertIn("known_digests.get(path)", source)

    def test_task_new_does_not_block_on_another_archive(self):
        # 2026-12-07：创建入口按请求身份隔离，不再读共享 project 绑定；
        # 另一个对象的归档未持久化不阻断新对象创建（归档自己可独立续做）。
        source = self._source("tasks.py")
        self.assertNotIn("archive is not persisted yet", source)
        self.assertIn("CREATE_SESSION_KEY", source)
        self.assertIn("task.archive", self._source("cli.py"))

    def test_direct_approve_drops_the_mechanical_entry(self):
        self.assertIn('== "机械修订"', self._source("tasks.py"))


if __name__ == "__main__":
    unittest.main()
