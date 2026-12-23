"""记录资格/冻结与规则有效性的统一判据回归。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, cli, eligibility, maintenance, records, review, spec, tasks  # noqa: E402


class EligibilityTest(unittest.TestCase):
    def test_task_eligibility_states(self):
        active = {"schema_version": 2, "id": "t1", "status": "in_progress"}
        facts = eligibility.task_record(active)
        self.assertTrue(facts["readable"])
        self.assertTrue(facts["direct_write"] and facts["indirect_write"])
        self.assertTrue(facts["recommendable"])
        self.assertFalse(facts["frozen"])
        archived = {"schema_version": 2, "id": "t2", "status": "archived",
                    "terminal": "normal"}
        facts = eligibility.task_record(archived)
        self.assertFalse(facts["direct_write"] or facts["indirect_write"])
        self.assertTrue(facts["frozen"] and facts["recovery_target"])
        self.assertFalse(facts["recommendable"])
        old_schema = {"schema_version": 1, "id": "t3", "status": "in_progress"}
        facts = eligibility.task_record(old_schema)
        self.assertFalse(facts["schema_current"])
        self.assertFalse(facts["direct_write"] or facts["indirect_write"]
                         or facts["recovery_target"] or facts["recommendable"])
        unreadable = eligibility.task_record(None, readable=False)
        self.assertFalse(unreadable["readable"] or unreadable["recommendable"])

    def test_run_eligibility_states(self):
        active = {"schema_version": 2, "id": "r1", "terminal": None}
        self.assertTrue(eligibility.run_record(active)["direct_write"])
        ended = {"schema_version": 2, "id": "r2", "terminal": "normal"}
        facts = eligibility.run_record(ended)
        self.assertFalse(facts["direct_write"])
        self.assertTrue(facts["recovery_target"])
        old_run = eligibility.run_record({"schema_version": 1, "id": "r3"})
        self.assertFalse(old_run["schema_current"] or old_run["direct_write"])


class RuleStatusTest(unittest.TestCase):
    RULE = '''---
schema_version: 1
paths: ["src/a.py"]
status: "active"
verified_at: "2026-12-01"
author: "human"
counterexample: "反例"
check: "pytest -q"
---

# 规则

正文。
'''

    def _root(self):
        root = tempfile.mkdtemp(prefix="wf-rule-status-")
        rules = Path(root) / ".wf/spec/rules"
        rules.mkdir(parents=True)
        path = rules / "a.md"
        path.write_text(self.RULE, encoding="utf-8")
        return root, path

    def test_valid_rule_and_formatting_only_change(self):
        root, path = self._root()
        before = spec.rule_status(root, ".wf/spec/rules/a.md", matched=True, depends=True)
        self.assertTrue(before["exists"] and before["readable"] and before["parseable"])
        self.assertTrue(before["metadata_valid"] and before["active"])
        self.assertEqual(before["state"], "ok")
        self.assertTrue(before["usable_as_check_basis"])
        path.write_text(self.RULE.replace("# 规则", "#   规则   "), encoding="utf-8")
        after = spec.rule_status(root, ".wf/spec/rules/a.md", matched=True, depends=True)
        self.assertEqual(before["digest"], after["digest"])
        self.assertEqual(before["state"], after["state"])

    def test_metadata_corruption_changes_rule_identity(self):
        root, path = self._root()
        task = {"id": "t", "plan": {"touch_paths": ["src/a.py"]},
                "curation": [{"path": ".wf/spec/rules/a.md",
                              "substantive_digest": None, "released": None}]}
        before = check.spec_versions(type("C", (), {"root": root})(), task)
        path.write_text(self.RULE.replace('status: "active"', 'status: "broken"'), encoding="utf-8")
        status = spec.rule_status(root, ".wf/spec/rules/a.md", matched=True, depends=True)
        self.assertEqual(status["state"], "metadata_invalid")
        self.assertFalse(status["metadata_valid"])
        self.assertFalse(status["usable_as_check_basis"])
        _matched, unparsed = spec.match(root, ["src/a.py"])
        metadata_problem = [item for item in unparsed if item.get("kind") == "metadata"]
        self.assertTrue(metadata_problem and metadata_problem[0].get("matches"))
        after = check.spec_versions(type("C", (), {"root": root})(), task)
        self.assertNotEqual(before, after)
        self.assertEqual(after[0]["state"], "metadata_invalid")
        self.assertIsNone(after[0]["digest"])

    def test_missing_and_unreadable(self):
        root, path = self._root()
        path.unlink()
        status = spec.rule_status(root, ".wf/spec/rules/a.md", matched=True, depends=True)
        self.assertFalse(status["exists"])
        self.assertEqual(status["state"], "missing")


class SpecIndirectWriteTest(unittest.TestCase):
    def _task(self, directory, record):
        directory.mkdir(parents=True, exist_ok=True)
        records.write_json(directory / "task.json", record)

    def test_rename_sync_skips_archived_terminal_and_invalid_schema(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            rules = base / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "old.md").write_text("new\n", encoding="utf-8")
            active = base / ".wf/tasks/t-active"
            archived = base / ".wf/tasks/archive/2026-12/t-archived"
            legacy = base / ".wf/tasks/t-legacy"
            self._task(active, {"schema_version": 2, "id": "t-active", "status": "in_progress",
                                "curation": [{"path": ".wf/spec/rules/old.md"}]})
            self._task(archived, {"schema_version": 2, "id": "t-archived", "status": "archived",
                                  "terminal": "normal",
                                  "curation": [{"path": ".wf/spec/rules/old.md"}]})
            self._task(legacy, {"schema_version": 1, "id": "t-legacy", "status": "in_progress",
                                "curation": [{"path": ".wf/spec/rules/old.md"}]})
            change = {"operation": "rename", "old_paths": [".wf/spec/rules/old.md"],
                      "new_paths": [".wf/spec/rules/new.md"],
                      "before_digests": [records.file_digest(
                          os.path.join(root, ".wf/spec/rules/old.md"))]}
            before_images = spec.capture_before_images(root, [change])
            spec.validate_changes(root, [change], before_images=before_images)
            plan = spec.build_change_plan(root, [change], before_images)
            spec.apply_change_plan(root, [change], plan)
            active_record = json.loads((active / "task.json").read_text(encoding="utf-8"))
            self.assertEqual(active_record["curation"][0]["path"], ".wf/spec/rules/new.md")
            for unchanged in (archived, legacy):
                record = json.loads((unchanged / "task.json").read_text(encoding="utf-8"))
                self.assertEqual(record["curation"][0]["path"], ".wf/spec/rules/old.md")

    def test_release_dependencies_rejects_frozen_without_partial_write(self):
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            rules = base / ".wf/spec/rules"
            rules.mkdir(parents=True)
            (rules / "old.md").write_text("x\n", encoding="utf-8")
            active = base / ".wf/tasks/t-active"
            archived = base / ".wf/tasks/archive/2026-12/t-archived"
            legacy = base / ".wf/tasks/t-legacy"
            release = {"decision": {"source": "human:test", "choice": "解除",
                                    "reason": "合并"}}
            for directory, record in (
                (active, {"schema_version": 2, "id": "t-active", "status": "in_progress",
                          "curation": [{"path": ".wf/spec/rules/old.md", "digest": "x"}]}),
                (archived, {"schema_version": 2, "id": "t-archived", "status": "archived",
                            "terminal": "normal",
                            "curation": [{"path": ".wf/spec/rules/old.md", "digest": "x"}]}),
                (legacy, {"schema_version": 1, "id": "t-legacy", "status": "in_progress",
                          "curation": [{"path": ".wf/spec/rules/old.md", "digest": "x"}]}),
            ):
                self._task(directory, record)
            before = (active / "task.json").read_text(encoding="utf-8")
            for task_id, expected in (("t-archived", "WF_BINDING_MISMATCH"),
                                      ("t-legacy", "WF_RECORD_INVALID")):
                with self.assertRaises(spec.SpecError) as caught:
                    spec.validate_changes(root, [{
                        "operation": "delete", "old_paths": [".wf/spec/rules/old.md"],
                        "new_paths": [],
                        "before_digests": [records.file_digest(
                            os.path.join(root, ".wf/spec/rules/old.md"))],
                        "reference_dispositions": [
                            {"task_id": "t-active", "path": ".wf/spec/rules/old.md",
                             "released": release},
                            {"task_id": task_id, "path": ".wf/spec/rules/old.md",
                             "released": release}]}])
                self.assertEqual(caught.exception.code, expected)
                self.assertEqual((active / "task.json").read_text(encoding="utf-8"), before)


class MaintenanceProjectionTest(unittest.TestCase):
    def test_states_and_write_gate_share_one_projection(self):
        with tempfile.TemporaryDirectory() as root:
            cli_ctx = type("C", (), {"root": root})()
            self.assertEqual(maintenance.project(root)["state"], "normal")
            self.assertIsNone(cli._maintenance_block(cli_ctx, ["task-new"]))
            marker_path = Path(root) / ".wf/.runtime/maintenance.json"
            marker_path.parent.mkdir(parents=True)
            marker_path.write_text(json.dumps({
                "schema_version": 2, "operation": "op", "kind": "install",
            }), encoding="utf-8")
            projected = maintenance.project(root)
            self.assertEqual(projected["state"], "pending")
            self.assertTrue(projected["blocks_writes"])
            blocked = cli._maintenance_block(cli_ctx, ["task-new"])
            self.assertEqual(blocked["code"], "WF_WRITER_BUSY")
            self.assertEqual(blocked["facts"]["state"], "pending")
            self.assertIsNone(cli._maintenance_block(cli_ctx, ["status"]))
            for readonly in (["authorize", "show"], ["judgments", "show"],
                             ["definition", "validate"], ["run", "locate"],
                             ["archive", "--draft"]):
                self.assertIsNone(cli._maintenance_block(cli_ctx, readonly), readonly)
            self.assertEqual(cli._maintenance_block(
                cli_ctx, ["archive", "--decision", "decision.json"])["code"],
                "WF_WRITER_BUSY")
            marker_path.write_text(json.dumps({"operation": "op"}), encoding="utf-8")
            self.assertEqual(maintenance.project(root)["state"], "pending")
            # 旧 schema=1 的 done 标记不再兼容为 normal：按"上一次维护未完成"阻断，
            # 给重跑原命令/repair 两个出口（wf 无正式用户，不保留旧格式）。
            marker_path.write_text(json.dumps({
                "schema_version": 1, "operation": "install", "status": "done",
            }), encoding="utf-8")
            old_done = maintenance.project(root)
            self.assertEqual(old_done["state"], "pending")
            self.assertTrue(old_done["blocks_writes"])
            self.assertTrue(old_done["exits"])
            marker_path.write_text("{broken", encoding="utf-8")
            corrupt = maintenance.project(root)
            self.assertEqual(corrupt["state"], "corrupt")
            self.assertTrue(corrupt["blocks_writes"])


if __name__ == "__main__":
    unittest.main()
