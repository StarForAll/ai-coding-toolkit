"""安装/升级回执 pending 期间改动框架资产/环境规则的信号（2026-12-04 盲审 F3）。

回执处于 `applied_pending_commit` 时，登记路径本来就是"已装未提交"的脏文件，进 a 桶
（未结维护组）是正常的。但任务在装完后又改了同一路径时，此前没有任何信号：
`.wf/lib/**` 不进 `vendor_dirty`、`control_plane_digest` 不变（旧 Check 继续有效），
`.gitignore` 也没有单独的确认通道（K6⑤ 的 `repo_rules` 已于 2026-12-13 彻底退役）。

现在按"当前内容 vs 回执登记摘要"分流：
- 一致 → a（安装留下的待提交资产）；
- 不一致且属框架自有资产 → v（让 control_plane_digest 变化、vendor_dirty 可见）；
- 不一致且非框架资产（`.gitignore` 这类环境规则）→ d（交人处置）。
"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import scope  # noqa: E402


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


class ReceiptModifiedPathTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=False)
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
        (self.root / ".wf/lib/wflib").mkdir(parents=True)
        self.vendor_path = ".wf/lib/wflib/x.py"
        (self.root / self.vendor_path).write_text("x = 1\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("/.wf/.runtime/\n", encoding="utf-8")
        self.task = {
            "id": "t1", "phase": "execute", "baseline_head": None,
            "entry_snapshot": {"preexisting_uncommitted": [], "touch_paths": ["src/**"],
                                "plan_version": None},
            "plan": {"touch_paths": ["src/**"], "approval": {"object_digest": "sha256:x"}},
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _receipts(self, vendor_digest, rule_digest):
        return [{
            "operation": "install", "state": "applied_pending_commit",
            "facts": {"paths": [self.vendor_path, ".gitignore"],
                      "expected": {self.vendor_path: vendor_digest, ".gitignore": rule_digest}},
        }]

    def test_unmodified_receipt_paths_stay_in_maintenance_group(self):
        receipts = self._receipts(_digest(b"x = 1\n"), _digest(b"/.wf/.runtime/\n"))
        classified = scope.classify_candidates(self.root, self.task, receipts=receipts)
        self.assertIn(self.vendor_path, classified["buckets"]["a"])
        self.assertIn(".gitignore", classified["buckets"]["a"])
        self.assertNotIn(self.vendor_path, classified["buckets"]["v"])

    def test_modified_vendor_path_becomes_vendor_dirty(self):
        receipts = self._receipts("sha256:" + "0" * 64, _digest(b"/.wf/.runtime/\n"))
        classified = scope.classify_candidates(self.root, self.task, receipts=receipts)
        self.assertIn(self.vendor_path, classified["buckets"]["v"])
        self.assertNotIn(self.vendor_path, classified["buckets"]["a"])

    def test_modified_rule_file_goes_to_human(self):
        receipts = self._receipts(_digest(b"x = 1\n"), "sha256:" + "0" * 64)
        classified = scope.classify_candidates(self.root, self.task, receipts=receipts)
        self.assertIn(".gitignore", classified["buckets"]["d"])
        self.assertNotIn(".gitignore", classified["buckets"]["a"])


class RetiredRepoRulesRecordTest(unittest.TestCase):
    """退役证明：旧的 authorization-repo_rules.json 不再让 `.gitignore` 成为本任务范围。

    K6⑤ 的 repo_rules 通道已彻底退役（2026-12-13）；残留在项目里的旧记录不读、不参与归属。
    """

    def test_legacy_record_does_not_own_gitignore(self):
        import tempfile

        from wflib import records, scope

        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            subprocess.run(["git", "init", "-q"], cwd=root, check=False)
            (root / "src").mkdir()
            (root / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
            (root / ".gitignore").write_text("/.wf/.runtime/\n", encoding="utf-8")
            task_dir = root / ".wf" / "tasks" / "t1"
            task_dir.mkdir(parents=True)
            records.write_json(task_dir / "authorization-repo_rules.json", {
                "action": "repo_rules", "choice": "repo_rules", "paths": [".gitignore"],
                "quote": "旧式确认", "by": "human:old",
                "at": "2026-11-01T00:00:00Z", "source": "user-declared"})
            task = {"id": "t1", "phase": "execute", "baseline_head": None,
                    "entry_snapshot": {"preexisting_uncommitted": [], "touch_paths": ["src/**"],
                                       "plan_version": None},
                    "plan": {"touch_paths": ["src/**"], "approval": {"object_digest": "sha256:x"}}}
            classified = scope.classify_candidates(root, task, receipts=[])
            self.assertNotIn(".gitignore", classified["buckets"]["e"])
            self.assertIn(".gitignore", classified["buckets"]["c"])


if __name__ == "__main__":
    unittest.main()
