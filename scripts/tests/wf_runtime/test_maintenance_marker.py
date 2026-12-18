"""S5：维护标记（.wf/.runtime/maintenance.json）的源块一致性与获取/中断语义。

三入口（install/repair/uninstall）都是自包含单文件，允许复制维护标记算法；
本文件钉住两件事：① 各入口实际存在的共享维护函数逐字一致；② 获取/活动/中断/释放的行为契约。
"""

import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PAYLOAD = REPO / "docs" / "workflows" / "wf" / "payload"
FILES = {
    "install": PAYLOAD / "install.py",
    "repair": PAYLOAD / "bin" / "repair.py",
    "uninstall": PAYLOAD / "bin" / "uninstall.py",
}
START = "# --- 维护标记"
END = "# --- 维护标记结束 ---"


def _block(path):
    text = path.read_text(encoding="utf-8")
    start = text.index(START)
    end = text.index(END, start)
    return text[start:end].rstrip()


def _function_block(path, name):
    text = path.read_text(encoding="utf-8")
    match = re.search(rf"^def {re.escape(name)}\b.*?(?=^[^\s]|\Z)",
                      text, re.S | re.M)
    return match.group(0).strip() if match else None


def _load(name, path):
    spec = importlib.util.spec_from_file_location(f"wf_entry_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class MarkerParityTest(unittest.TestCase):
    def test_shared_maintenance_functions_are_identical(self):
        names = ("maintenance_path", "maintenance_read", "maintenance_boot_id",
                 "maintenance_alive", "maintenance_write", "maintenance_clear",
                 "maintenance_acquire", "maintenance_release", "maintenance_abort_marker")
        for name in names:
            blocks = {entry: _function_block(path, name) for entry, path in FILES.items()}
            present = {entry: block for entry, block in blocks.items() if block}
            if len(present) < 2:
                continue
            first_entry = next(iter(present))
            for entry, block in present.items():
                self.assertEqual(block, present[first_entry],
                                 f"{entry} 的 {name} 与 {first_entry} 不一致")


class MarkerBehaviorTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-marker-")
        os.makedirs(os.path.join(self.root, ".wf"), exist_ok=True)
        self.mod = _load("install", FILES["install"])

    def _acquire(self, **kwargs):
        return self.mod.maintenance_acquire(
            self.root, kind="install", preview_digest="sha256:" + "a" * 64,
            head_before=None, scope={"maintenance": "install"}, **kwargs)

    def test_acquire_writes_marker_and_release_clears(self):
        marker, problem = self._acquire()
        self.assertIsNone(problem)
        self.assertEqual(marker["kind"], "install")
        self.assertEqual(marker["pid"], os.getpid())
        path = os.path.join(self.root, ".wf/.runtime/maintenance.json")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["operation"], marker["operation"])
        self.assertTrue(self.mod.maintenance_release(self.root, marker))
        self.assertFalse(os.path.exists(path))

    def test_live_marker_is_busy(self):
        _marker, problem = self._acquire()
        self.assertIsNone(problem)
        _second, problem = self._acquire()
        self.assertEqual(problem["code"], "WF_WRITER_BUSY")
        self.assertFalse(problem["facts"].get("maintenance_pending"))

    def test_dead_marker_is_pending_not_cleared(self):
        marker, problem = self._acquire()
        self.assertIsNone(problem)
        marker = dict(marker, pid=999999, boot_id=self.mod.maintenance_boot_id())
        self.mod.maintenance_write(self.root, marker)
        _second, problem = self._acquire()
        self.assertEqual(problem["code"], "WF_WRITER_BUSY")
        self.assertTrue(problem["facts"].get("maintenance_pending"))
        # 不自动清理：标记仍在
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".wf/.runtime/maintenance.json")))

    def test_interrupted_marker_can_be_resumed_explicitly(self):
        marker, problem = self._acquire()
        self.assertIsNone(problem)
        dead = dict(marker, pid=999999, boot_id=self.mod.maintenance_boot_id())
        self.mod.maintenance_write(self.root, dead)
        resumed, problem = self.mod.maintenance_acquire(
            self.root, kind="install", preview_digest="sha256:" + "b" * 64,
            head_before=None, scope={"maintenance": "install"},
            allow_interrupted=True)
        self.assertIsNone(problem)
        self.assertEqual(resumed["operation"], marker["operation"])
        self.assertEqual(resumed["pid"], os.getpid())
        self.assertIn("resumed_from", resumed)

    def test_invalid_marker_is_record_invalid(self):
        path = os.path.join(self.root, ".wf/.runtime/maintenance.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        _marker, problem = self._acquire()
        self.assertEqual(problem["code"], "WF_RECORD_INVALID")


if __name__ == "__main__":
    unittest.main()


class HeadTreeDeletionTest(unittest.TestCase):
    """维护回执的删除项：HEAD 树里该路径必须不存在，不能按摘要取内容。"""

    def setUp(self):
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import tasks
        self.tasks = tasks
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "gone.txt").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                        "commit", "-qm", "add"], cwd=self.root, check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_deleted_path_matches_when_absent_from_head(self):
        self.assertFalse(self.tasks._head_matches_changes(
            str(self.root), [("gone.txt", None)]))
        import subprocess
        (self.root / "gone.txt").unlink()
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                        "commit", "-qm", "delete"], cwd=self.root, check=True)
        self.assertTrue(self.tasks._head_matches_changes(
            str(self.root), [("gone.txt", None)]))


class PersistedHistoryTest(unittest.TestCase):
    """无 head_before 的回执：后续正常修改不能把已提交的维护组重新判成 pending。"""

    def test_later_edits_do_not_reopen_a_committed_receipt(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "a.txt").write_text("v1\n", encoding="utf-8")
            digest = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-hist", "head_before": None,
                       "changes": [{"path": "a.txt", "before": None, "after": digest}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "receipt"], cwd=root, check=True)
            (root / "a.txt").write_text("v2\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "later edit"], cwd=root, check=True)
            self.assertTrue(tasks.maintenance_persisted_probe(str(root))(receipt))


class EolNormalizationTest(unittest.TestCase):
    """回执记工作树摘要；Git 的 eol 转换不能让它永远 pending。"""

    def test_crlf_worktree_digest_matches_committed_receipt(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / ".gitattributes").write_text("*.txt text eol=crlf\n", encoding="utf-8")
            (root / "a.txt").write_bytes(b"v1\r\n")
            digest = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-eol", "head_before": None,
                       "changes": [{"path": "a.txt", "before": None, "after": digest}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "crlf"], cwd=root, check=True)
            self.assertTrue(tasks.maintenance_persisted_probe(str(root))(receipt))


class LfReceiptUnderCrlfAttributesTest(unittest.TestCase):
    """安装器写 LF 并记 LF 摘要；即使 .gitattributes 要求 CRLF，也要按 blob 认账。"""

    def test_lf_receipt_matches_raw_blob(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / ".gitattributes").write_text("*.txt text eol=crlf\n", encoding="utf-8")
            (root / "a.txt").write_bytes(b"v1\n")
            digest = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-lf", "head_before": None,
                       "changes": [{"path": "a.txt", "before": None, "after": digest}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "lf"], cwd=root, check=True)
            self.assertTrue(tasks.maintenance_persisted_probe(str(root))(receipt))


class LaterAttributesChangeTest(unittest.TestCase):
    """之后改 .gitattributes 不能把已提交回执重新判成待处理。"""

    def test_later_attribute_change_keeps_receipt_persisted(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / ".gitattributes").write_text("*.txt text eol=crlf\n", encoding="utf-8")
            (root / "a.txt").write_bytes(b"v1\r\n")
            digest = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-attr", "head_before": None,
                       "changes": [{"path": "a.txt", "before": None, "after": digest}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "receipt"], cwd=root, check=True)
            (root / ".gitattributes").write_text("*.txt text eol=lf\n", encoding="utf-8")
            subprocess.run(["git", "add", ".gitattributes"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "change attrs"], cwd=root, check=True)
            self.assertTrue(tasks.maintenance_persisted_probe(str(root))(receipt))


class RevertedMaintenanceTest(unittest.TestCase):
    """维护改动被反向修正后，旧回执不再阻断开工。"""

    def test_uncommitted_change_reverted_to_before_is_reverted(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "a.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "base"], cwd=root, check=True)
            before = records.file_digest(str(root / "a.txt"))
            (root / "a.txt").write_text("v2\n", encoding="utf-8")
            after = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-direct-revert", "head_before": None,
                       "changes": [{"path": "a.txt", "before": before, "after": after}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            (root / "a.txt").write_text("v1\n", encoding="utf-8")
            self.assertEqual(tasks.task_receipts(str(root))[0]["state"], "reverted")

    def test_reverted_change_derives_reverted_state(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "a.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "base"], cwd=root, check=True)
            before = records.file_digest(str(root / "a.txt"))
            (root / "a.txt").write_text("v2\n", encoding="utf-8")
            after = records.file_digest(str(root / "a.txt"))
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-revert", "head_before": None,
                       "changes": [{"path": "a.txt", "before": before, "after": after}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "apply"], cwd=root, check=True)
            (root / "a.txt").write_text("v1\n", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "revert"], cwd=root, check=True)
            state = tasks.task_receipts(str(root))[0]["state"]
            self.assertEqual(state, "reverted")


class DeletionReceiptStateTest(unittest.TestCase):
    def test_deletion_receipt_is_persisted_not_reverted(self):
        import subprocess
        sys.path.insert(0, str(PAYLOAD / "lib"))
        from wflib import fingerprint, records, tasks
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "a.txt").write_text("x\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "add"], cwd=root, check=True)
            (root / "a.txt").unlink()
            after = fingerprint.item(str(root), "a.txt")
            journal = root / ".wf/install/maintenance.jsonl"
            journal.parent.mkdir(parents=True)
            receipt = {"operation": "op-del", "head_before": None,
                       "changes": [{"path": "a.txt", "before": None, "after": after}],
                       "result": "applied_pending_commit", "disposition": None}
            journal.write_text(json.dumps(receipt) + "\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@e",
                            "commit", "-qm", "delete"], cwd=root, check=True)
            self.assertEqual(tasks.task_receipts(str(root))[0]["state"], "persisted")
