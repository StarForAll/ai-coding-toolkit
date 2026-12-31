"""归档持久化只认任务记录（第三轮 R14）。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..",
                                "docs", "workflows", "wf", "payload", "lib"))

from wflib import records, tasks  # noqa: E402

TASK_ID = "2026-" + "d" * 32
RECORD_REL = f".wf/tasks/archive/2026-11/{TASK_ID}-demo"


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()


class ArchivePersistedTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-archive-")
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        os.makedirs(os.path.join(self.root, RECORD_REL, "review"))
        with open(os.path.join(self.root, "README.md"), "w", encoding="utf-8") as stream:
            stream.write("# demo\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.lower = git(self.root, "rev-parse", "HEAD")
        self.task = {"schema_version": 2, "id": TASK_ID, "action": {"kind": "task.archive", "head_before": self.lower}}

    def test_other_files_in_record_dir_do_not_count(self):
        with open(os.path.join(self.root, RECORD_REL, "review/notes.md"), "w", encoding="utf-8") as stream:
            stream.write("# notes\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "notes only")
        self.assertFalse(tasks.archive_persisted(self.root, self.task)["persisted"])

    def test_record_commit_counts(self):
        record = {"schema_version": 2, "id": TASK_ID, "terminal": "normal"}
        record["archive_record_task_digest"] = tasks._task_record_canonical_digest(record)
        with open(os.path.join(self.root, RECORD_REL, "task.json"), "w", encoding="utf-8") as stream:
            json.dump(record, stream)
        tasks.bind_record_identity(self.root, os.path.join(self.root, RECORD_REL))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "record")
        self.assertTrue(tasks.archive_persisted(self.root, self.task)["persisted"])

    def test_non_normal_terminal_does_not_count(self):
        with open(os.path.join(self.root, RECORD_REL, "task.json"), "w", encoding="utf-8") as stream:
            json.dump({"schema_version": 2, "id": TASK_ID, "terminal": "abnormal"}, stream)
        tasks.bind_record_identity(self.root, os.path.join(self.root, RECORD_REL))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "record")
        self.assertFalse(tasks.archive_persisted(self.root, self.task)["persisted"])

    def test_current_record_content_drift_is_a_violation(self):
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        with open(os.path.join(self.root, "src", "calc.py"), "w", encoding="utf-8") as stream:
            stream.write("def add(a, b):\n    return a + b\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "business")
        delivery = git(self.root, "ls-tree", "HEAD", "--", "src/calc.py")
        mode, blob = delivery.split()[0], delivery.split()[2]
        record = {
            "schema_version": 2, "id": TASK_ID, "status": "archived",
            "terminal": "normal", "archived_at": "2026-12-30T00:00:00.000000Z",
            "action": {"kind": "task.archive", "state": "done"},
            "archive_record_files": {},
            "finish_decision": {"commit_contents": {"src/calc.py": f"{mode}:{blob}"}},
            "check": {"result": "pass"},
        }
        record["archive_record_task_digest"] = tasks._task_record_canonical_digest(record)

        def write_record(payload):
            target = os.path.join(self.root, RECORD_REL, "task.json")
            records.write_json(target, payload)

        write_record(record)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "wf: archive task")
        persisted = tasks.archive_persisted(self.root, record)
        self.assertTrue(persisted["persisted"])
        self.assertEqual(persisted["provenance"], "verified")

        record["check"]["result"] = "fail"
        write_record(record)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "human edits archived task record")
        drifted = tasks.archive_persisted(self.root, record)
        self.assertFalse(drifted["persisted"])
        self.assertEqual(drifted["state"], "violation")
        self.assertIn(f"{RECORD_REL}/task.json", drifted["violation"]["changed"])

    def test_digest_mismatch_without_candidate_is_a_violation(self):
        """历史整合（squash）后找不到候选记录提交，主记录改写仍必须被独立核对。"""
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        with open(os.path.join(self.root, "src", "calc.py"), "w", encoding="utf-8") as stream:
            stream.write("def add(a, b):\n    return a + b\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "business")
        delivery = git(self.root, "ls-tree", "HEAD", "--", "src/calc.py")
        mode, blob = delivery.split()[0], delivery.split()[2]
        record = {
            "schema_version": 2, "id": TASK_ID, "status": "archived",
            "terminal": "normal", "archived_at": "2026-12-30T00:00:00.000000Z",
            "action": {"kind": "task.archive", "state": "done"},
            "archive_record_files": {},
            "finish_decision": {"commit_contents": {"src/calc.py": f"{mode}:{blob}"}},
            "check": {"result": "pass"},
        }
        record["archive_record_task_digest"] = tasks._task_record_canonical_digest(record)

        def write_record(payload):
            target = os.path.join(self.root, RECORD_REL, "task.json")
            records.write_json(target, payload)

        write_record(record)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "wf: archive task")
        # squash 业务与记录提交：记录提交不再是候选，来源只能报 insufficient。
        base = git(self.root, "rev-parse", "HEAD~2")
        git(self.root, "reset", "--soft", base)
        git(self.root, "commit", "-qm", "squash archive history")
        evidence = tasks._task_record_scope_evidence(self.root, record)
        self.assertEqual(evidence["state"], "insufficient")

        record["check"]["result"] = "fail"
        write_record(record)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "tamper archived task record")
        drifted = tasks.archive_persisted(self.root, record)
        self.assertFalse(drifted["persisted"])
        self.assertEqual(drifted["state"], "violation")
        self.assertIn("record_digest", drifted["violation"])
        # 恢复原字节后重新可核对。
        git(self.root, "revert", "--no-edit", "HEAD")
        record["check"]["result"] = "pass"
        restored = tasks.archive_persisted(self.root, record)
        self.assertTrue(restored["persisted"])


if __name__ == "__main__":
    unittest.main()
