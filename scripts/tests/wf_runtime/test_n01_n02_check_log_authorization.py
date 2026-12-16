"""N01/N02：记录组强制日志的授权固定与恢复（作者侧单元回归）。

- 合法日志只由最后一条有效 Check 的 evidence_ref + log_digest 证明，不按目录排序/扩展名/
  存在性猜测；
- 未声明辅助文件、失败后新增的排序靠后目录不会进入固定清单；
- 已固定的日志在重入时由固定映射的强制路径入库，不需要调用方记住首次参数；
- 日志被改写/缺失/少摘要时拒绝，不伪装成合法证据；
- 所有真实提交必须携带固定内容身份（`expected_ids` 不可省略）。
"""

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, tasks  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False)


class CheckLogAuthorizationTest(unittest.TestCase):
    TASK_ID = "t-n01"
    ACTIVE = f".wf/tasks/{TASK_ID}"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / ".git" / "info").mkdir(parents=True, exist_ok=True)
        (self.root / ".git" / "info" / "exclude").write_text(
            "/.wf/tasks/**/check-logs/\n", encoding="utf-8")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.log_dir = self.root / self.ACTIVE / "check-logs" / "r1"
        self.log_dir.mkdir(parents=True)
        self.log = self.log_dir / "v1.log"
        self.log.write_bytes(b"real check output\n")
        self.digest = "sha256:" + hashlib.sha256(self.log.read_bytes()).hexdigest()
        self.task = {
            "id": self.TASK_ID, "status": "in_progress", "phase": "finish",
            "check": {"id": "c1", "result": "pass", "commands": [{
                "verification_id": "v1", "status": "passed",
                "evidence_ref": f"{self.ACTIVE}/check-logs/r1/v1.log",
                "log_digest": self.digest}]},
        }

    def test_proven_logs_follow_evidence_ref_and_digest(self):
        proven, problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [f"{self.ACTIVE}/check-logs/r1/v1.log"])
        self.assertEqual(problems, [])

    def test_unreferenced_and_later_sorting_directories_are_not_legal(self):
        (self.log_dir / "notes.md").write_text("unconfirmed\n", encoding="utf-8")
        later = self.root / self.ACTIVE / "check-logs" / "zzzz"
        later.mkdir()
        (later / "notes.md").write_text("unrelated later round\n", encoding="utf-8")
        proven, problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [f"{self.ACTIVE}/check-logs/r1/v1.log"])
        self.assertEqual(problems, [])

    def test_modified_or_missing_log_is_a_problem_not_evidence(self):
        self.log.write_bytes(b"tampered\n")
        proven, problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [])
        self.assertTrue(any(item["reason"] == "check log content changed" for item in problems))
        self.log.unlink()
        proven, problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [])
        self.assertTrue(any(item["reason"] == "check log is missing" for item in problems))
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._last_check_log_paths(self.root, self.ACTIVE, self.task)
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertTrue(caught.exception.facts["index_untouched"])

    def test_missing_digest_is_not_legal(self):
        self.task["check"]["commands"][0].pop("log_digest")
        proven, problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [])
        self.assertTrue(any(item["reason"] == "check command has no log_digest"
                            for item in problems))

    def test_last_valid_pass_check_wins_over_older_history(self):
        old_log = self.root / self.ACTIVE / "check-logs" / "r0" / "old.log"
        old_log.parent.mkdir(parents=True)
        old_log.write_bytes(b"old\n")
        old_digest = "sha256:" + hashlib.sha256(old_log.read_bytes()).hexdigest()
        self.task["check_history"] = [{
            "id": "c0", "result": "pass", "commands": [{
                "evidence_ref": f"{self.ACTIVE}/check-logs/r0/old.log",
                "log_digest": old_digest}]}]
        proven, _problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [f"{self.ACTIVE}/check-logs/r1/v1.log"])
        # 最后一条是失败检查时不算"有效检查"日志
        self.task["check"]["result"] = "fail"
        proven, _problems = tasks._check_evidence_logs(self.root, self.ACTIVE, self.task)
        self.assertEqual(proven, [f"{self.ACTIVE}/check-logs/r0/old.log"])

    def test_moved_record_maps_evidence_ref_and_fixed_force_paths(self):
        archive_rel = ".wf/tasks/archive/2026-12/t-n01"
        destination = self.root / archive_rel
        records.write_json(self.root / self.ACTIVE / "task.json", self.task)
        destination.parent.mkdir(parents=True)
        os.rename(self.root / self.ACTIVE, destination)
        moved_task = dict(self.task, moved_from=self.ACTIVE)
        proven, problems = tasks._check_evidence_logs(self.root, archive_rel, moved_task)
        self.assertEqual(problems, [])
        self.assertEqual(proven, [f"{archive_rel}/check-logs/r1/v1.log"])
        identity = tasks.bind_record_identity(self.root, destination, force_paths=proven)
        self.assertTrue(identity)
        record = records.load_json(destination / "task.json")
        self.assertIn("check-logs/r1/v1.log", record["archive_record_files"])
        expected = tasks.record_group_commit_ids(self.root, archive_rel)
        force = tasks._fixed_group_force_paths(archive_rel, expected)
        self.assertIn(f"{archive_rel}/check-logs/r1/v1.log", force)
        result = tasks._commit_paths(self.root, [archive_rel], "wf: archive test",
                                     force_paths=force, expected_ids=expected)
        self.assertTrue(result["committed"])
        head = git(self.root, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()
        self.assertIn(f"{archive_rel}/check-logs/r1/v1.log", head)


class CommitRequiresExpectedIdsTest(unittest.TestCase):
    def test_commit_without_expected_ids_is_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        git(root, "init", "-q")
        (root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-qm", "init")
        (root / "a.txt").write_text("v2\n", encoding="utf-8")
        before = git(root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(root, ["a.txt"], "wf: complete t1")
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(caught.exception.facts["reason"],
                         "commit requires fixed expected content identities")
        self.assertTrue(caught.exception.facts["index_untouched"])
        self.assertEqual(git(root, "rev-parse", "HEAD").stdout.strip(), before)
        self.assertEqual(git(root, "diff", "--cached", "--name-only").stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
