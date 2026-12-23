"""共享 spec / 依赖图 / 创建入口的协调锁范围（对象级锁覆盖多对象写入）。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, lock, records, runs, tasks  # noqa: E402


class _Stop(Exception):
    pass


class CoordinatedLockTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = SimpleNamespace(root=str(self.root))

    def _task(self, kind="ordinary", title="t", **extra):
        task = tasks.new_task_record(kind, title)
        task.update(extra)
        directory = self.root / ".wf" / "tasks" / tasks.dir_name(task["id"], title)
        directory.mkdir(parents=True, exist_ok=True)
        records.write_json(directory / "task.json", task)
        return task

    def test_replace_locks_all_downstream_tasks_and_dependency_graph(self):
        source = self._task(title="source")
        downstream = self._task(title="downstream", prerequisites=[source["id"]])
        unrelated = self._task(title="unrelated")
        with tasks._task_replace_locks(self.ctx, source["id"], "task", None):
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=[f"task:{downstream['id']}"], timeout=0.15)
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["deps"], timeout=0.15)
            handle = lock.acquire(self.root, scopes=[f"task:{unrelated['id']}"], timeout=0.5)
            handle.release()

    def test_spec_update_locks_shared_spec_and_associated_tasks(self):
        current = self._task(title="current")
        associated = self._task(title="associated", curation=[{
            "path": ".wf/spec/rules/a.md", "digest": "sha256:a",
            "substantive_digest": None, "purpose": "p", "selected_at": "2026-01-01T00:00:00Z",
            "released": None}])
        unrelated = self._task(title="unrelated")
        changes = [{"operation": "rename", "old_paths": [".wf/spec/rules/a.md"],
                    "new_paths": [".wf/spec/rules/b.md"]}]
        with tasks._spec_update_locks(self.ctx, current["id"], changes):
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["spec"], timeout=0.15)
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=[f"task:{associated['id']}"], timeout=0.15)
            handle = lock.acquire(self.root, scopes=[f"task:{unrelated['id']}"], timeout=0.5)
            handle.release()

    def test_run_pause_resume_lock_run_and_current_task_only(self):
        run_dir = self.root / ".wf" / "workflow-runs"
        run_dir.mkdir(parents=True, exist_ok=True)
        records.write_json(run_dir / "run-1.json", {
            "schema_version": 2, "id": "run-1", "cursor": {"task_id": "t1"}})
        other = self._task(title="other")
        with runs._run_pause_resume_lock(self.ctx, "run-1", "run pause"):
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["run:run-1"], timeout=0.15)
            with self.assertRaises(lock.LockBusy):
                lock.acquire(self.root, scopes=["task:t1"], timeout=0.15)
            handle = lock.acquire(self.root, scopes=[f"task:{other['id']}"], timeout=0.5)
            handle.release()

    def test_run_advance_scopes_are_run_scoped_except_bootstrap_children(self):
        self.assertEqual(runs._run_advance_lock_scopes(self.ctx, "run-1"), ["run:run-1"])
        with mock.patch.object(runs, "load_run", return_value={"schema_version": 2}):
            with mock.patch.object(runs, "fixed_snapshot", return_value=(
                    {"steps": [{"type": "task", "task_kind": "ordinary"}]}, b"")):
                self.assertEqual(runs._run_advance_lock_scopes(self.ctx, "run-1"),
                                 ["run:run-1"])
            with mock.patch.object(runs, "fixed_snapshot", return_value=(
                    {"steps": [{"type": "task", "task_kind": "bootstrap"}]}, b"")):
                self.assertEqual(runs._run_advance_lock_scopes(self.ctx, "run-1"),
                                 ["run:run-1", "task-init"])

    def test_completed_terminal_result_precheck_is_read_only(self):
        with mock.patch.object(runs, "load_run", return_value={
                "schema_version": 2, "id": "run-1", "terminal": "normal"}), \
                mock.patch.object(runs, "_require_current_run_schema"), \
                mock.patch.object(runs, "instance_settlement",
                                  return_value={"complete": True}), \
                mock.patch.object(runs, "_terminal_resume_result",
                                  return_value={"code": "WF_OK"}):
            self.assertEqual(runs.terminal_complete_result(self.ctx, "run-1"),
                             {"code": "WF_OK"})

    def test_next_task_kind_read_only_for_ready_config_gate(self):
        with mock.patch.object(runs, "fixed_snapshot", return_value=(
                {"steps": [{"type": "task", "id": "s1", "task_kind": "ordinary"}]}, b"")):
            self.assertTrue(runs.next_task_requires_effective_config(
                self.ctx, {"cursor": {}, "step_results": {}, "task_map": {}}))
        with mock.patch.object(runs, "fixed_snapshot", return_value=(
                {"steps": [{"type": "task", "id": "s1", "task_kind": "bootstrap"}]}, b"")):
            self.assertFalse(runs.next_task_requires_effective_config(
                self.ctx, {"cursor": {}, "step_results": {}, "task_map": {}}))

    def test_ordinary_task_creation_uses_request_key_bootstrap_uses_init_lock(self):
        seen = []

        def fake_acquire(_root, holder_hint=None, scopes=None, **kwargs):
            seen.append(list(scopes or []))
            raise _Stop()

        for kind, title, expect_init in (
                ("ordinary", "ordinary-a", False),
                ("ordinary", "ordinary-b", False),
                ("initialize", "init-a", True),
                ("bootstrap", "boot-a", True)):
            args = cli.Args(["--kind", kind, "--title", title])
            with mock.patch.object(lock, "acquire", side_effect=fake_acquire):
                with self.assertRaises(_Stop):
                    tasks.cmd_task_new(self.ctx, args)
        ordinary = [scopes for scopes in seen if scopes and not any(
            item == "task-init" for item in scopes)]
        self.assertEqual(len(ordinary), 2)
        self.assertNotEqual(ordinary[0], ordinary[1])
        self.assertTrue(all(item[0].startswith("create:task-create:") for item in ordinary))
        init_scopes = [scopes for scopes in seen if "task-init" in scopes]
        self.assertEqual(len(init_scopes), 2)


if __name__ == "__main__":
    unittest.main()
