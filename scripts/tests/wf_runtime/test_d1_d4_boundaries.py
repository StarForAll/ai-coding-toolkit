"""D1/D4 人裁边界：旧 schema 记录只读、写拒绝；Trellis 日常只做最小冲突判断。"""

import json
import os
import sys
import tempfile
import unittest
import contextlib
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, lock as lock_mod, protocol, runs, session as session_mod, spec, tasks, trellis  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def require_held(self, **kwargs):
        return {}, {"kind": "session", "id": "s", "scope": {"object": None,
                                                            "preparation": None}}

    def key(self, required=False):
        return "s"


class LegacyTaskSchemaTest(unittest.TestCase):
    def _write_task(self, root, task_id, schema=None):
        directory = Path(root) / ".wf/tasks" / f"{task_id}-demo"
        directory.mkdir(parents=True)
        record = {"id": task_id, "title": "old", "status": "in_progress",
                  "phase": "execute", "plan": {}, "run_id": None}
        if schema is not None:
            record["schema_version"] = schema
        (directory / "task.json").write_text(json.dumps(record), encoding="utf-8")
        return record

    def test_legacy_task_write_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = "2026-" + "a" * 32
            self._write_task(root, task_id, schema=1)
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.write_scope(_Ctx(root), task_id)
            facts = caught.exception.facts
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
            self.assertTrue(facts["legacy"])
            self.assertEqual(facts["record_schema"], 1)
            self.assertEqual(facts["current_schema"], 2)

    def test_missing_schema_is_legacy(self):
        self.assertEqual(tasks.task_legacy_problem({"id": "t"})["record_schema"], None)

    def test_current_task_record_is_writable(self):
        record = tasks.new_task_record("ordinary", "current")
        self.assertEqual(record["schema_version"], 2)
        with tempfile.TemporaryDirectory() as root:
            task_id = record["id"]
            directory = Path(root) / ".wf/tasks" / f"{task_id}-current"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps(record), encoding="utf-8")
            self.assertEqual(tasks.write_scope(_Ctx(root), task_id), ("task", None))

    def test_status_task_facts_marks_legacy(self):
        with tempfile.TemporaryDirectory() as root:
            task = self._write_task(root, "2026-" + "b" * 32, schema=1)
            facts = cli._task_facts(_Ctx(root), task)
            self.assertTrue(facts["legacy"])
            self.assertEqual(facts["record_schema"], 1)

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


class LegacyRunSchemaTest(unittest.TestCase):
    def test_legacy_run_write_helper_rejects(self):
        run = {"schema_version": 1, "id": "r1"}
        self.assertTrue(runs.run_legacy_problem(run)["legacy"])
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._require_current_run(run, "r1")
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertTrue(caught.exception.facts["legacy"])

    def test_run_view_marks_legacy_without_full_settlement(self):
        run = {"schema_version": 1, "id": "r1", "terminal": None, "paused": False,
               "cursor": {"step_id": "s1", "task_id": None}}
        facts = protocol.run_view(mock.Mock(root="/tmp/nope"), run)
        self.assertTrue(facts["legacy"])
        self.assertEqual(facts["record_schema"], 1)
        self.assertFalse(facts["complete"])

    def test_advance_rejects_legacy_run_at_entry(self):
        run = {"schema_version": 1, "id": "r1"}

        class Args:
            def value(self, name):
                return "r1" if name == "--run" else None

        ctx = _Ctx(tempfile.mkdtemp())
        with mock.patch.object(lock_mod, "acquire",
                               return_value=contextlib.nullcontext()), \
                mock.patch.object(session_mod, "object_ref",
                                  return_value={"kind": "run", "id": "r1"}), \
                mock.patch.object(runs, "load_run", return_value=run):
            with self.assertRaises(runs.DefinitionError) as caught:
                runs.advance(ctx, Args())
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertTrue(caught.exception.facts["legacy"])

    def test_instance_pause_cannot_write_legacy_task(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = "2026-" + "f" * 32
            directory = Path(root) / ".wf/tasks" / f"{task_id}-old"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps({
                "schema_version": 1, "id": task_id, "title": "old",
                "status": "in_progress", "phase": "execute", "plan": {},
            }), encoding="utf-8")
            run = {"schema_version": 2, "id": "r1", "paused": True,
                   "cursor": {"task_id": task_id}}
            with self.assertRaises(runs.DefinitionError) as caught:
                runs._reassert_current_task_pause(_Ctx(root), run, "pause")
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
            self.assertTrue(caught.exception.facts["legacy"])


class MinimalTrellisGateTest(unittest.TestCase):
    def test_no_trellis_dir_allows(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertIsNone(trellis.minimal_gate(root, "task-new"))

    def test_trellis_dir_blocks_with_short_facts(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".trellis"))
            result = trellis.minimal_gate(root, "task-new")
            self.assertEqual(result["code"], "WF_FLOW_CONFLICT")
            self.assertTrue(result["facts"]["minimal"])
            self.assertTrue(result["facts"]["trellis"]["present"])

    def test_read_only_is_allowed(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".trellis"))
            self.assertIsNone(trellis.minimal_gate(root, "status", read_only=True))

    def test_full_detection_still_sees_integration_when_trellis_dir_is_absent(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".dsh"))
            (Path(root) / ".dsh" / "hooks.json").write_text(
                '{"hooks": [{"name": "trellis-sync"}]}', encoding="utf-8")
            self.assertIsNone(trellis.minimal_gate(root, "task-new"))
            self.assertTrue(trellis.detect(root, deep=True)["present"])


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
