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
    """2026-12-12：writer 退役——残留文件不影响只读面与对象身份。"""

    def test_corrupt_writer_json_is_ignored(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".wf").mkdir()
            (Path(root) / ".wf" / "writer.json").write_text("{not json", encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            marker, broken = cli.maintenance_snapshot(root)
            self.assertEqual(marker, {})
            self.assertFalse(broken)

    def test_require_held_is_a_pure_owner_view(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".wf").mkdir()
            ctx = cli.Context(Path(root), [])
            with mock.patch.object(cli.Context, "key", return_value="me"):
                _record, view = ctx.require_held()
            self.assertEqual(view, {"kind": "session", "id": "me",
                                    "scope": {"object": None, "preparation": None}})


class DirectChannelBindingTest(unittest.TestCase):
    def test_direct_channels_are_removed(self):
        for name in ("_direct_approve", "_direct_archive", "_direct_check_accept"):
            self.assertFalse(hasattr(tasks, name), name)
        for flag in ("--approve", "--seen-digest", "--seen-paths",
                     "--seen-plan-version", "--commit-delivery", "--accept"):
            self.assertNotIn(flag, {item for values in cli.COMMAND_FLAGS.values()
                                    for item in values}, flag)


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

    def test_direct_approval_channel_is_gone(self):
        source = self._source("tasks.py")
        self.assertNotIn("def _direct_approve", source)
        self.assertNotIn("--seen-digest", source)


if __name__ == "__main__":
    unittest.main()
