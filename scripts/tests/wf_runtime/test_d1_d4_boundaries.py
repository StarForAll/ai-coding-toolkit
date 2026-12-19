"""记录资格与首次接入 Trellis 迁移门禁的边界。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, eligibility, gates, spec, tasks, trellis  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def require_held(self, **kwargs):
        return {}, {"kind": "session", "id": "s", "scope": {"object": None,
                                                            "preparation": None}}

    def key(self, required=False):
        return "s"


class CurrentRecordTest(unittest.TestCase):
    def test_current_task_record_is_writable(self):
        record = tasks.new_task_record("ordinary", "current")
        self.assertEqual(record["schema_version"], 2)
        with tempfile.TemporaryDirectory() as root:
            task_id = record["id"]
            directory = Path(root) / ".wf/tasks" / f"{task_id}-current"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps(record), encoding="utf-8")
            self.assertEqual(tasks.write_scope(_Ctx(root), task_id), ("task", None))

    def test_old_schema_task_is_invalid_not_writable(self):
        with tempfile.TemporaryDirectory() as root:
            task = {"schema_version": 1, "id": "2026-" + "b" * 32, "title": "old",
                    "status": "in_progress", "phase": "execute", "plan": {},
                    "run_id": None}
            directory = Path(root) / ".wf/tasks" / f"{task['id']}-old"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")
            facts = eligibility.task_record(task)
            self.assertFalse(facts["schema_current"] or facts["direct_write"])
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.write_scope(_Ctx(root), task["id"])
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_old_schema_task_status_and_gate_report_invalid(self):
        with tempfile.TemporaryDirectory() as root:
            task = {"schema_version": 1, "id": "2026-" + "c" * 32, "title": "old",
                    "status": "in_progress", "phase": "execute", "plan": {},
                    "run_id": None}
            directory = Path(root) / ".wf/tasks" / f"{task['id']}-old"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")
            (Path(root) / ".wf/bin").mkdir(parents=True)
            (Path(root) / ".wf/bin/wf.py").write_text("# placeholder\n", encoding="utf-8")
            (Path(root) / ".wf/lib/wflib").mkdir(parents=True)
            ctx = _Ctx(root)
            ctx.key = lambda **_kwargs: "task:" + task["id"]
            with self.assertRaises(cli.CliError) as caught:
                cli.cmd_status(ctx, cli.Args(["--task", task["id"]]))
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
            with self.assertRaises(cli.CliError) as caught:
                gates.evaluate_cli(ctx, "before_archive",
                                   {"kind": "task", "id": task["id"]})
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_archived_task_write_scope_is_frozen(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = "2026-" + "c" * 32
            directory = Path(root) / ".wf/tasks" / f"{task_id}-archived"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps({
                "schema_version": 2, "id": task_id, "title": "done",
                "status": "archived", "phase": "finish", "terminal": "normal",
                "plan": {}, "run_id": None,
            }), encoding="utf-8")
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.write_scope(_Ctx(root), task_id)
            self.assertEqual(caught.exception.code, "WF_BINDING_MISMATCH")

    def test_archived_task_record_entrypoints_reject(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = "2026-" + "d" * 32
            directory = Path(root) / ".wf/tasks" / f"{task_id}-archived"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps({
                "schema_version": 2, "id": task_id, "title": "done",
                "status": "archived", "phase": "finish", "terminal": "normal",
                "plan": {}, "run_id": None,
            }), encoding="utf-8")
            cases = [
                (cli.cmd_verify, ["resolve", "--task", task_id, "--id", "a1"]),
                (cli.cmd_authorize, ["record", "--task", task_id, "--file", "auth.json"]),
                (cli.cmd_judgments, ["add", "--task", task_id, "--file", "judgment.json"]),
            ]
            for handler, argv in cases:
                with self.subTest(command=argv[0]):
                    with self.assertRaises(tasks.TaskError) as caught:
                        handler(_Ctx(root), cli.Args(argv))
                    self.assertEqual(caught.exception.code, "WF_BINDING_MISMATCH")


class InitialTrellisMigrationGateTest(unittest.TestCase):
    def test_no_trellis_allows(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(trellis.initial_migration_gate(root))

    def test_trellis_blocks_initial_onboarding_with_checklist(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".trellis"))
            result = trellis.initial_migration_gate(root)
            self.assertEqual(result["code"], "WF_FLOW_CONFLICT")
            self.assertTrue(result["facts"]["trellis"]["present"])
            self.assertTrue(result["facts"]["checklist"])

    def test_full_detection_still_sees_integration_without_trellis_dir(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".dsh"))
            (Path(root) / ".dsh" / "hooks.json").write_text(
                '{"hooks": [{"name": "trellis-sync"}]}', encoding="utf-8")
            self.assertTrue(trellis.detect(root, deep=True)["present"])

    def test_only_initial_onboarding_tasks_are_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".trellis"))
            ctx = _Ctx(root)
            ordinary = {"id": "t1", "kind": "ordinary"}
            bootstrap = {"id": "t2", "kind": "bootstrap"}
            self.assertIsNone(tasks._initial_migration_block(ctx, ordinary))
            with self.assertRaises(tasks.TaskError) as caught:
                tasks._initial_migration_block(ctx, bootstrap)
            self.assertEqual(caught.exception.code, "WF_FLOW_CONFLICT")


class SpecDependencyArchiveTest(unittest.TestCase):
    def test_abnormal_archived_task_is_not_an_active_dependency(self):
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / ".wf/tasks/archive/2026-12" / ("2026-" + "e" * 32 + "-abandoned")
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps({
                "schema_version": 2, "id": "2026-" + "e" * 32,
                "status": "archived", "terminal": "abnormal",
                "curation": [{"path": ".wf/spec/rules/old.md", "released": None}],
            }), encoding="utf-8")
            self.assertEqual(spec._active_dependencies(root, ".wf/spec/rules/old.md"), [])


if __name__ == "__main__":
    unittest.main()
