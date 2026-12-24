"""R01–R04：跨阶段提交恢复（作者侧单元回归）。

覆盖公开验收之外的机制边界：
- 同一固定预期在提交失败、用户再次修改、连续失败与恢复原字节之间的判据；
- 记录组来源证据不把合法历史整合误判成越权（无直接失败事实时只作证据不足）；
- `--include-check-logs` 的固定文件/日志身份不允许按当前内容重新绑定；
- 实例第二笔失败事实提交也越权时，结构化回执必须包含两笔提交与现场。
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs, tasks  # noqa: E402


def git(root, *args):
    env = dict(os.environ)
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                "GIT_COMMITTER_EMAIL", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
        env.pop(key, None)
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False,
                          env=env)


class FixedCommitExpectationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.hook = self.root / ".git" / "hooks" / "pre-commit"

    def _set_hook(self, text):
        self.hook.write_text(text, encoding="utf-8")
        self.hook.chmod(0o755)

    def test_rewrite_rejected_then_replay_modify_repeat_restore(self):
        (self.root / "a.txt").write_text("v2-original\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self._set_hook("#!/bin/sh\n"
                       "printf 'v3-hook\\n' > a.txt\n"
                       "git add -- a.txt\n")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                expected_ids=expected)
        facts = caught.exception.facts
        self.assertTrue(facts["rolled_back"])
        self.assertFalse(facts["head_moved"])
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), base)
        self.assertEqual((self.root / "a.txt").read_text(encoding="utf-8"), "v3-hook\n")
        self.hook.unlink()
        # 仅移除 hook、保留错误内容重放：同一预期拒绝，且不动索引/HEAD
        with self.assertRaises(tasks.TaskError) as replay:
            tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                expected_ids=expected)
        self.assertEqual(replay.exception.facts["reason"],
                         "delivery content changed after precheck")
        self.assertTrue(replay.exception.facts["index_untouched"])
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), base)
        # 用户再次修改：仍是连续失败，不自动替换原预期
        (self.root / "a.txt").write_text("v4-another\n", encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as again:
            tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                expected_ids=expected)
        self.assertEqual(again.exception.facts["reason"],
                         "delivery content changed after precheck")
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), base)
        # 恢复原字节后同一预期提交成功
        (self.root / "a.txt").write_text("v2-original\n", encoding="utf-8")
        done = tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                   expected_ids=expected)
        self.assertTrue(done["committed"])
        self.assertEqual(git(self.root, "show", "HEAD:a.txt").stdout, "v2-original\n")


    def test_failed_commit_hook_keeps_expected_for_modified_content(self):
        (self.root / "a.txt").write_text("v2-original\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        self._set_hook("#!/bin/sh\nexit 1\n")
        with self.assertRaises(tasks.TaskError):
            tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                expected_ids=expected)
        self.hook.unlink()
        (self.root / "a.txt").write_text("v2-user-edit\n", encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as changed:
            tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                expected_ids=expected)
        self.assertTrue(changed.exception.facts["index_untouched"])
        (self.root / "a.txt").write_text("v2-original\n", encoding="utf-8")
        done = tasks._commit_paths(self.root, ["a.txt"], "wf: complete t1",
                                   expected_ids=expected)
        self.assertTrue(done["committed"])


class HistoricalLandingTest(unittest.TestCase):
    """业务提交已落地但后续提交改了同一文件时，仍须按历史提交核实落地事实。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()

    def test_later_same_file_commit_does_not_hide_landed_business_commit(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "wf: complete t1\n\nwf-task: t1\nwf-chain-head: act1")
        (self.root / "a.txt").write_text("v3 later\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "later same-file commit")
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertTrue(tasks._plan_segment_landed(
            self.root, plan, "business", "t1"))
        self.assertTrue(tasks._plan_irreversible_landed(self.root, plan, "t1"))
        self.assertTrue(tasks._plan_landed_since_head(
            self.root, plan, "business", "t1"))
        self.assertFalse(tasks._plan_irreversible_landed(self.root, plan, "other-task"))

    def test_replace_plan_uses_changes_segment_for_irreversible_landing(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "wf: replace t1\n\nwf-task: t1\nwf-chain-head: act1")
        plan = {
            "operation": "task.replace",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"changes": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertTrue(tasks._plan_irreversible_landed(self.root, plan, "t1"))

    def test_untagged_commit_with_same_content_is_not_proof(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "unrelated commit")
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertFalse(tasks._plan_segment_landed(
            self.root, plan, "business", "t1"))

    def test_prefixed_subject_with_task_trailer_is_recognized(self):
        """commit-msg hook 加工标题后，稳定 trailer + 固定内容仍能识别落地提交。"""
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "TICKET-1 wf: complete t1\n\nwf-task: t1\nwf-chain-head: act1")
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertTrue(tasks._plan_segment_landed(
            self.root, plan, "business", "t1"))

    def test_unreadable_history_is_unknown_not_replaceable(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": "0" * 40,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertEqual(tasks._plan_segment_landing_state(
            self.root, plan, "business", "t1"), "unknown")
        self.assertEqual(tasks._plan_irreversible_landing_state(
            self.root, plan, "t1"), "unknown")
        self.assertFalse(tasks._plan_segment_landed(
            self.root, plan, "business", "t1"))

    def test_historical_commit_with_extra_path_is_violating(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        (self.root / "extra.txt").write_text("smuggled\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "wf: complete t1\n\nwf-task: t1\nwf-chain-head: act1")
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        detail = tasks._plan_segment_landing_detail(self.root, plan, "business", "t1")
        self.assertEqual(detail["state"], "violating")
        self.assertEqual(detail["extra"], ["extra.txt"])
        self.assertFalse(tasks._plan_segment_landed(
            self.root, plan, "business", "t1"))

    def test_other_action_commit_is_not_this_operation(self):
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "wf: complete t1\n\nwf-task: t1\nwf-chain-head: other-action")
        plan = {
            "operation": "task.archive",
            "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.assertEqual(tasks._plan_segment_landing_state(
            self.root, plan, "business", "t1"), "not_landed")


class HistoricalViolationRegistrationTest(unittest.TestCase):
    """恢复发现的异常提交进入 commit_failure，人工处置后可解除，不必重写历史。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        expected = tasks.delivery_blob_ids(self.root, ["a.txt"])
        (self.root / "extra.txt").write_text("smuggled\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm",
            "wf: complete t1\n\nwf-task: t1\nwf-chain-head: act1")
        self.bad = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.plan = {
            "operation": "task.archive", "action_id": "act1",
            "head_before": self.base,
            "segments": {"business": {"paths": ["a.txt"], "expected_ids": expected}},
        }
        self.task_path = self.root / ".wf" / "tasks" / "t1"
        self.task_path.mkdir(parents=True)
        self.task = {
            "schema_version": 2, "id": "t1", "status": "in_progress",
            "phase": "finish", "revision": 0,
            "pending_operation": {
                "schema": 1, "operation": "task.archive",
                "action": {"id": "act1"}, "plan": self.plan,
            },
        }
        records.write_json(str(self.task_path / "task.json"), self.task)
        self.ctx = type("Ctx", (), {"root": str(self.root)})()

    def test_recovery_violation_is_recorded_and_resolvable(self):
        detail = tasks._plan_segment_landing_detail(
            self.root, self.plan, "business", "t1", task=self.task)
        self.assertEqual(detail["state"], "violating")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._raise_plan_landing_violation(
                self.ctx, detail, "t1", "task.archive")
        self.assertTrue(caught.exception.facts.get("failure_fact_saved_locally"))
        self.assertFalse(caught.exception.facts.get("failure_fact_git_persisted"))
        self.assertEqual(caught.exception.facts.get("failure_fact_persistence"),
                         "local_worktree_only")
        self.assertNotIn("failure_fact_persisted", caught.exception.facts)
        saved = records.load_json(str(self.task_path / "task.json"))
        self.assertEqual(saved["commit_failure"]["commit"], self.bad)
        # 人工 revert 并恢复固定内容后，同一解除判据应让历史提交不再阻断
        reverted = git(self.root, "revert", "--no-edit", self.bad)
        self.assertEqual(reverted.returncode, 0, reverted.stderr)
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        fresh = records.load_json(str(self.task_path / "task.json"))
        after = tasks._plan_segment_landing_detail(
            self.root, self.plan, "business", "t1", task=fresh)
        self.assertNotEqual(after["state"], "violating")


class TaskRecordCommitProvenanceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "README.md").write_text("base\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        self.base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.record_rel = ".wf/tasks/archive/2026-12/t1"

    def _commit_record(self, extra=False, token="tok"):
        directory = self.root / self.record_rel
        directory.mkdir(parents=True, exist_ok=True)
        task = {
            "schema_version": 2, "id": "t1", "terminal": "normal",
            "record_commit_token": token,
            "record_commit_parent": self.base,
            "record_commit_paths": [f"{self.record_rel}/task.json",
                                    f"{self.record_rel}/prd.md"],
        }
        (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")
        (directory / "prd.md").write_text("ok\n", encoding="utf-8")
        tasks.bind_record_identity(self.root, directory)
        task = json.loads((directory / "task.json").read_text(encoding="utf-8"))
        if extra:
            (self.root / "README.md").write_text("smuggled\n", encoding="utf-8")
        git(self.root, "add", "-A")
        done = git(self.root, "commit", "-qm",
                   f"wf: archive t1\n\nwf-task: t1\nwf-record-token: {token}")
        self.assertEqual(done.returncode, 0, done.stderr)
        return task

    def test_extra_path_without_saved_failure_is_insufficient_not_violation(self):
        task = self._commit_record(extra=True)
        evidence = tasks._archive_record_commit_violation(self.root, self.record_rel, task)
        self.assertIsInstance(evidence, dict)
        self.assertEqual(evidence["state"], "insufficient")
        self.assertIn("README.md", evidence["extra"])
        self.assertNotIn("problem", evidence)

    def test_extra_path_without_saved_failure_keeps_content_complete(self):
        task = self._commit_record(extra=True)
        result = tasks.archive_persisted(self.root, task)
        self.assertTrue(result["persisted"], result)
        self.assertEqual(result.get("provenance"), "insufficient")
        self.assertNotIn("violation", result)

    def test_saved_failure_keeps_violation_and_never_persisted(self):
        task = self._commit_record(extra=True)
        failure = {"commit": git(self.root, "rev-parse", "HEAD").stdout.strip(),
                   "extra": ["README.md"], "changed": [], "paths": ["README.md"],
                   "rolled_back": False, "head_moved": True,
                   "reason": "commit contains paths outside the authorized set",
                   "operation": "task.archive"}
        task["commit_failure"] = failure
        (self.root / self.record_rel / "task.json").write_text(
            json.dumps(task), encoding="utf-8")
        result = tasks.archive_persisted(self.root, task)
        self.assertFalse(result["persisted"])
        self.assertFalse(result["verifiable"])
        self.assertEqual(result["state"], "violation")
        self.assertTrue(result["violation"])
        self.assertEqual(result["extra"], ["README.md"])




class ActiveTaskFailureSettlementTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_id = "2026-" + "a" * 32
        directory = self.root / ".wf" / "tasks" / f"{self.task_id}-active"
        directory.mkdir(parents=True)
        self.task = {
            "schema_version": 2, "id": self.task_id, "status": "in_progress", "phase": "finish",
            "action": {"kind": "task.archive", "state": "applying"},
            "commit_failure": {
                "operation": "task.archive", "stage": "archive.business",
                "commit": "b" * 40, "extra": ["README.md"], "changed": [],
                "paths": ["README.md"], "rolled_back": False, "head_moved": True,
                "reason": "commit contains paths outside the authorized set",
            },
        }
        records.write_json(directory / "task.json", self.task)

    def test_active_task_with_proven_failure_is_not_in_progress(self):
        facts = tasks.settlement_facts(self.root, self.task)
        self.assertFalse(facts["settled"])
        self.assertTrue(facts["violation"])
        self.assertEqual(facts["state"], "violation")
        self.assertEqual(facts["commit_failure"]["commit"], "b" * 40)
        self.assertIn("README.md", facts["extra"])

    def test_instance_settlement_reports_active_child_violation(self):
        objects = [{"task": self.task_id, "step_id": "s1", "source": "superseded",
                    "required_normal": False, "archived": False, "snapshot": False}]
        run = {"schema_version": 2, "id": "r1", "terminal": None, "closing": {}, "action": {}}
        with mock.patch.object(runs, "_run_record_pending", return_value=(False, None)), \
                mock.patch.object(runs, "_instance_objects", return_value=objects):
            settlement = runs.instance_settlement(mock.Mock(root=str(self.root)), run)
        self.assertFalse(settlement["complete"])
        self.assertEqual(len(settlement["violations"]), 1)
        self.assertEqual(settlement["violations"][0]["state"], "violation")
        self.assertIn("README.md", settlement["violations"][0]["extra"])


class FixedCheckLogEvidenceTest(unittest.TestCase):
    TASK_ID = "t-r04"
    ACTIVE = f".wf/tasks/{TASK_ID}"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / ".git" / "info").mkdir(parents=True, exist_ok=True)
        (self.root / ".git" / "info" / "exclude").write_text(
            "/.wf/tasks/**/check-logs/\n", encoding="utf-8")
        directory = self.root / self.ACTIVE
        (directory / "check-logs" / "r1").mkdir(parents=True)
        self.log = directory / "check-logs" / "r1" / "v1.log"
        self.log.write_bytes(b"original log\n")
        (directory / "prd.md").write_text("ok\n", encoding="utf-8")
        self.digest = "sha256:" + hashlib.sha256(self.log.read_bytes()).hexdigest()
        self.task = {
            "id": self.TASK_ID, "status": "in_progress", "phase": "finish",
            "check": {"id": "c1", "result": "pass", "commands": [{
                "evidence_ref": f"{self.ACTIVE}/check-logs/r1/v1.log",
                "log_digest": self.digest}]},
        }
        records.write_json(directory / "task.json", self.task)

    def test_fixed_log_identity_is_not_rebound_to_changed_bytes(self):
        files, logs = tasks._fixed_record_files_from_plan(
            self.root, self.ACTIVE, self.task, include_check_logs=True)
        self.assertIn("check-logs/r1/v1.log", files)
        self.assertIn("check-logs/r1/v1.log", logs)
        self.log.write_bytes(b"changed after business commit\n")
        ok, facts = tasks._verify_fixed_record_files(
            self.root, self.root / self.ACTIVE, files)
        self.assertFalse(ok)
        self.assertTrue(any(item["path"] == "check-logs/r1/v1.log"
                            for item in facts["problems"]))
        (self.root / self.ACTIVE / "helper.md").write_text("extra\n", encoding="utf-8")
        ok_extra, facts_extra = tasks._verify_fixed_record_files(
            self.root, self.root / self.ACTIVE, files)
        self.assertFalse(ok_extra)
        self.assertTrue(any(item["path"] == "helper.md"
                            for item in facts_extra["problems"]))
        (self.root / self.ACTIVE / "helper.md").unlink()
        self.assertIsNone(tasks.bind_fixed_record_identity(
            self.root, self.root / self.ACTIVE, files))
        record = records.load_json(self.root / self.ACTIVE / "task.json")
        self.assertNotIn("archive_record_files", record)
        self.log.write_bytes(b"original log\n")
        self.assertTrue(tasks.bind_fixed_record_identity(
            self.root, self.root / self.ACTIVE, files))
        record = records.load_json(self.root / self.ACTIVE / "task.json")
        self.assertIn("check-logs/r1/v1.log", record["archive_record_files"])


class RunSecondFailureReportingTest(unittest.TestCase):
    def test_both_commits_head_and_index_are_reported(self):
        first = {"commit": "1" * 40, "extra": ["README.md"], "changed": [],
                 "paths": ["README.md"], "rolled_back": False, "head_moved": True,
                 "reason": "commit contains paths outside the authorized set",
                 "index_restored": False}
        second = {"commit": "2" * 40, "extra": ["SECOND.md"], "changed": [],
                  "paths": ["SECOND.md"], "rolled_back": False, "head_moved": True,
                  "reason": "commit contains paths outside the authorized set",
                  "index_restored": False}
        outcome = {
            "persisted": False, "error": "TaskError: WF_COMMIT_NOT_AUTHORIZED",
            "record": ".wf/workflow-runs/r.json", "records": [".wf/workflow-runs/r.json"],
            "uncovered": [], "commit_failure": first,
            "failure_record_failure": second,
            "commit_failures": [dict(first, stage="closing_record"),
                                dict(second, stage="failure_record")],
            "failure_record_error": "TaskError: WF_COMMIT_NOT_AUTHORIZED",
            "head": "2" * 40,
            "index_state": {"head": "2" * 40, "staged_paths": ["README.md", "SECOND.md"],
                            "status": ["MM README.md"]},
        }
        error = runs._persist_failure("r", "finish", outcome)
        facts = error.facts
        self.assertEqual(facts["failure_record_failure"]["commit"], "2" * 40)
        self.assertEqual(len(facts["commit_failures"]), 2)
        self.assertEqual(facts["head"], "2" * 40)
        self.assertEqual(facts["index_state"]["staged_paths"],
                         ["README.md", "SECOND.md"])
        text = " ".join(facts["exits"]) + " " + str(error.next)
        self.assertIn("1" * 12, text)
        self.assertIn("2" * 12, text)
        self.assertIn("Index", text)
        self.assertTrue("由人" in text or "合法处置" in text)


if __name__ == "__main__":
    unittest.main()
