"""D 清理：索引同步待办只接受当前 `path -> mode:blob` 字符串身份。

当前写入端只写字符串；旧形状（list/tuple 对）不再做兼容转换。旧待办必须明确报告
不可核并保留原待办，不能因丢掉旧身份而放宽自动同步条件。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                          check=False)


class PendingEntriesShapeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wf-pending-entries-")
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "wf-test@example.invalid")
        git(self.root, "config", "user.name", "wf-test")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "v1")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.base_blob = git(self.root, "rev-parse", f"{self.base}:a.txt").stdout.strip()
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "v2")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        # 模拟“提交已落地但真实索引仍停在提交前身份”：HEAD=v2，索引=base。
        git(self.root, "read-tree", self.base)

    def tearDown(self):
        self._tmp.cleanup()

    def _write_pending(self, entries):
        path = self.root / ".wf" / ".runtime" / "index-sync-pending.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 2, "pending": [{
            "head": self.head, "paths": ["a.txt"], "error": None,
            "at": "2026-12-31T00:00:00Z", "entries": entries}]}), encoding="utf-8")
        return path

    def test_current_string_identity_still_syncs_index(self):
        pending = self._write_pending({"a.txt": f"100644:{self.base_blob}"})
        result = tasks.repair_pending_index_sync(str(self.root))
        self.assertIsNone(result.get("error"), result)
        self.assertEqual(result.get("remaining"), [])
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v2\n")
        self.assertFalse(pending.exists(), "同步完成后待办应清空")

    def test_legacy_list_identity_is_reported_unverifiable(self):
        pending = self._write_pending({"a.txt": ["100644", self.base_blob]})
        result = tasks.repair_pending_index_sync(str(self.root))
        self.assertIn("unsupported shape", result.get("error") or "")
        self.assertEqual(result.get("remaining"), ["a.txt"])
        # 旧身份不可核：不得丢掉身份后自动把索引同步到新 HEAD。
        self.assertEqual(git(self.root, "show", ":a.txt").stdout, "v1\n")
        self.assertTrue(pending.exists())
        data = json.loads(pending.read_text(encoding="utf-8"))
        item = data["pending"][0]
        self.assertEqual(item.get("entries"), {"a.txt": ["100644", self.base_blob]})
        self.assertIn("unsupported shape", item.get("error") or "")

    def test_pending_problem_blocks_as_unverifiable_not_user_conflict(self):
        self._write_pending({"a.txt": ["100644", self.base_blob]})
        tasks.repair_pending_index_sync(str(self.root))
        problem = tasks.pending_index_sync_problem(str(self.root))
        self.assertIsNotNone(problem)
        self.assertFalse(problem.get("user_index_conflict"))
        self.assertIn("unsupported shape", problem.get("index_error") or "")


if __name__ == "__main__":
    unittest.main()
