"""记录组内容身份与旧实例责任边界（2026-12-14 J08/J09 的机制回归）。

覆盖两条原则：

1. **路径级授权不覆盖之后变化的内容**：归档/放弃在记录组提交之前把内容身份固定进
   `task.json`；续做前逐字节核对。旧记录没有身份字段时用批准时的规划产物摘要核可证明
   的部分，核过后补写身份（`adopted_legacy`）。
2. **历史关联对象不等于当前责任**：旧实例记录没有 `closing.objects` 快照时，用
   `closing.task_dispositions`（keep）与 `archived_at > closing.at` 推断边界；无法解析
   时间时保守地按"仍属责任"处理。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records  # noqa: E402
from wflib import runs  # noqa: E402
from wflib import tasks  # noqa: E402


def _write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RecordIdentityTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_id = "2026-12-14T00-00-00-abcdef"
        self.record_rel = f".wf/tasks/archive/2026-12/{self.task_id}"
        self.directory = self.root / self.record_rel
        _write(self.directory / "task.json",
               json.dumps({"id": self.task_id, "status": "archived",
                           "terminal": "normal", "archived_at": "2026-12-14T00:00:00Z"},
                          ensure_ascii=False, indent=2))
        _write(self.directory / "prd.md", "# 规划\n")

    def test_bound_identity_is_stable_and_detects_content_change(self):
        identity = tasks.bind_record_identity(self.root, self.directory)
        self.assertTrue(identity)
        task = records.load_json(self.directory / "task.json")
        ok, facts = tasks.verify_record_identity(self.root, task, self.directory)
        self.assertTrue(ok, facts)
        self.assertEqual(facts.get("identity"), "verified")

        _write(self.directory / "prd.md", "# 规划（失败之后被改过）\n")
        ok, facts = tasks.verify_record_identity(self.root, task, self.directory)
        self.assertFalse(ok)
        self.assertIn("changed after the archive attempt", facts["reason"])
        self.assertTrue(facts.get("exits"))

    def test_identity_is_location_independent(self):
        identity = tasks.bind_record_identity(self.root, self.directory)
        self.assertTrue(identity)
        # 目录从活动根移到归档根不改变身份（文件键取目录内相对路径）。
        active = self.root / ".wf/tasks" / self.task_id
        active.parent.mkdir(parents=True, exist_ok=True)
        import shutil

        shutil.move(str(self.directory), str(active))
        task = records.load_json(active / "task.json")
        ok, facts = tasks.verify_record_identity(self.root, task, active)
        self.assertTrue(ok, facts)

    def test_legacy_record_is_adopted_after_artifact_check(self):
        # 旧记录：没有身份字段，但批准时的规划产物摘要仍与当前一致。
        task = records.load_json(self.directory / "task.json")
        task["plan"] = {"artifact_names": ["prd.md"],
                        "artifacts": tasks.artifact_digests(
                            self.root, task, ["prd.md"])}
        records.write_json(self.directory / "task.json", task)
        ok, facts = tasks.verify_record_identity(self.root, task, self.directory)
        self.assertTrue(ok, facts)
        self.assertEqual(facts.get("identity"), "adopted_legacy")
        self.assertTrue(records.load_json(self.directory / "task.json")
                        .get("archive_record_identity"))

    def test_legacy_record_with_changed_artifact_is_refused(self):
        task = records.load_json(self.directory / "task.json")
        task["plan"] = {"artifact_names": ["prd.md"],
                        "artifacts": tasks.artifact_digests(
                            self.root, task, ["prd.md"])}
        records.write_json(self.directory / "task.json", task)
        _write(self.directory / "prd.md", "# 规划（与批准时不同）\n")
        ok, facts = tasks.verify_record_identity(self.root, task, self.directory)
        self.assertFalse(ok)
        self.assertIn("changed since approval", facts["reason"])


class LegacyBoundaryTest(unittest.TestCase):
    def _run(self, dispositions=None, closing_at="2026-12-14T00:00:00.000000Z",
             terminal="abnormal"):
        return {"id": "run-1", "terminal": terminal,
                "closing": {"mode": "normal" if terminal == "normal" else "abnormal",
                            "at": closing_at,
                            "task_dispositions": dispositions or {}}}

    def test_keep_disposition_is_left_open(self):
        run = self._run({"T": "keep"})
        record = {"id": "T", "status": "archived", "archived_at": "2026-12-14T01:00:00Z"}
        self.assertTrue(runs._legacy_task_left_open(run, {"task": "T"}, record))

    def test_abandon_disposition_remains_an_obligation(self):
        run = self._run({"T": "abandon"})
        record = {"id": "T", "status": "archived", "archived_at": "2026-12-14T01:00:00Z"}
        self.assertFalse(runs._legacy_task_left_open(run, {"task": "T"}, record))

    def test_archived_after_closing_is_left_open(self):
        run = self._run({}, closing_at="2026-12-14T00:00:00.000000Z")
        record = {"id": "T", "status": "archived", "archived_at": "2026-12-14T01:00:00Z"}
        self.assertTrue(runs._legacy_task_left_open(run, {"task": "T"}, record))

    def test_archived_before_closing_remains_an_obligation(self):
        run = self._run({}, closing_at="2026-12-14T02:00:00.000000Z")
        record = {"id": "T", "status": "archived", "archived_at": "2026-12-14T01:00:00Z"}
        self.assertFalse(runs._legacy_task_left_open(run, {"task": "T"}, record))

    def test_unparsable_time_is_conservative(self):
        run = self._run({}, closing_at="not-a-time")
        record = {"id": "T", "status": "archived", "archived_at": "also-not-a-time"}
        self.assertFalse(runs._legacy_task_left_open(run, {"task": "T"}, record))


class MissingSupersededTaskTest(unittest.TestCase):
    """0.0.78 遗留的"父记录已提交、被替换旧任务记录缺失"在克隆里不得判完整。

    审查场景：旧任务记录提交失败 → 继任者正常完成 → 父实例宣称持久化 → 干净克隆。
    这里直接构造该记录形状（E3）：`task_map.superseded_ids` 点名的任务没有记录时，
    必须是 `missing`（阻断完成），不得折成 `in_flight`（0.0.79 的错误链）。
    """

    def setUp(self):
        import subprocess

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.run_id = "run-legacy"
        self.successor = "2026-12-14T00-00-00-successor"
        self.old = "2026-12-14T00-00-00-oldtask"
        snapshot_rel = f".wf/workflow-runs/{self.run_id}/definition.md"
        run = {"id": self.run_id, "terminal": "normal",
               "definition": {"snapshot_path": snapshot_rel},
               "action": {"id": "act-run", "kind": "run.finish", "state": "done"},
               "closing": {"mode": "normal", "at": "2026-12-14T00:00:00.000000Z"},
               "task_map": {"s1": {"task_id": self.successor,
                                   "superseded_ids": [self.old]}},
               "step_results": {"s1": {"kind": "satisfied"}}}
        records.write_json(self.root / ".wf/workflow-runs" / f"{self.run_id}.json", run)
        _write(self.root / snapshot_rel, "# definition\n")
        successor = {"id": self.successor, "status": "archived", "terminal": "normal",
                     "archived_at": "2026-12-14T00:00:00Z",
                     "action": {"id": "act-s", "kind": "task.archive", "state": "done"}}
        records.write_json(self.root / ".wf/tasks/archive/2026-12"
                           / self.successor / "task.json", successor)
        for argv in (["git", "init", "-q"],
                     ["git", "config", "user.email", "t@example.com"],
                     ["git", "config", "user.name", "t"],
                     ["git", "add", "-A"],
                     ["git", "commit", "-qm", "legacy"]):
            subprocess.run(argv, cwd=str(self.root), check=True, capture_output=True)

    def test_missing_superseded_task_blocks_complete(self):
        from wflib import runs

        class _Ctx:
            root = self.root

            def key(self, required=True):
                return f"run:{self.run_id}"

        run = records.load_json(self.root / ".wf/workflow-runs" / f"{self.run_id}.json")
        settlement = runs.instance_settlement(_Ctx(), run)
        self.assertFalse(settlement["complete"], settlement)
        missing = [item["task"] for item in settlement["missing"]]
        self.assertIn(self.old, missing)
        self.assertNotIn(self.old, [item["task"] for item in settlement["in_flight"]])
        pending = [item["task"] for item in settlement["pending_task_records"]]
        self.assertIn(self.old, pending)


class GateInstanceMissingTaskTest(unittest.TestCase):
    """实例门禁：当前步骤映射的任务记录缺失时，不得说成"等待任务完成"。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.run_id = "run-gate-missing"
        doc = {"format_version": 1, "workflow_id": "probe", "content_version": 1,
               "purpose": "p", "applicability": "a", "inputs": {},
               "steps": [{"id": "s1", "type": "task", "task_kind": "ordinary",
                          "title": "t", "inputs": [], "required": True, "skip": None,
                          "human_points": [], "goal": "g", "acceptance": ["a"],
                          "outputs": [], "actions": [], "verifications": []}],
               "completion": ["done"]}
        text = ("<!-- wf-definition:v1 -->\n```json\n"
                + json.dumps(doc, ensure_ascii=False) + "\n```\n")
        snapshot_rel = f".wf/workflow-runs/{self.run_id}/definition.md"
        _write(self.root / snapshot_rel, text)
        records.write_json(self.root / ".wf/workflow-runs" / f"{self.run_id}.json",
                           {"id": self.run_id, "terminal": None,
                            "definition": {"snapshot_path": snapshot_rel},
                            "cursor": {"step_id": "s1"},
                            "task_map": {"s1": {"task_id": "missing-task"}},
                            "step_results": {}})

    def test_missing_current_task_is_history_unresolved(self):
        from wflib import gates

        class _Ctx:
            root = self.root

        run = records.load_json(self.root / ".wf/workflow-runs" / f"{self.run_id}.json")
        payload = gates.evaluate_instance(_Ctx(), run)
        codes = [item.get("code") for item in payload["blocking"]]
        self.assertIn("WF_HISTORY_UNRESOLVED", codes, payload)
        self.assertNotIn("等待任务完成（advance 只认正常归档+持久化）",
                         [item.get("reason") for item in payload["blocking"]])


class GateArchivedSettlementUnreadableTest(unittest.TestCase):
    """归档任务的结算读取失败不得被折成"任务已归档、无问题"。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_id = "2026-12-14T00-00-00-gatefail"
        record = {"id": self.task_id, "status": "archived", "terminal": "normal",
                  "phase": "finish", "archived_at": "2026-12-14T00:00:00Z",
                  "action": {"kind": "task.archive", "state": "done",
                             "id": "act-1", "head_before": None}}
        records.write_json(self.root / ".wf/tasks/archive/2026-12"
                           / self.task_id / "task.json", record)

    def test_unreadable_settlement_is_reported_as_unverifiable(self):
        from unittest import mock

        from wflib import gates

        class _Ctx:
            root = self.root

            def key(self, required=True):
                return f"task:{self.task_id}"

        ctx = _Ctx()
        ctx.task_id = self.task_id
        with mock.patch.object(tasks, "settlement_facts",
                               side_effect=RuntimeError("boom")):
            payload = gates.evaluate_cli(ctx, "before_archive",
                                         {"kind": "task", "id": self.task_id})
        facts = payload.get("facts") or {}
        self.assertTrue(facts.get("record_unverifiable"), payload)
        self.assertIn("inspect", payload.get("next") or "")
        self.assertNotIn("直接 `task-new`", payload.get("next") or "")


if __name__ == "__main__":
    unittest.main()
