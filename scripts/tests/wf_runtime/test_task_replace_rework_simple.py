"""简化后的 task-replace / task-rework：只建继任/返工对象并写链接。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402


class _Args:
    def __init__(self, values=None, flags=()):
        self._values = dict(values or {})
        self._flags = set(flags)

    def value(self, name):
        return self._values.get(name)

    def flag(self, name):
        return name in self._flags


def _project(task_id="2026-" + "a" * 32):
    root = tempfile.mkdtemp(prefix="wf-simple-replace-")
    task = tasks.new_task_record("initialize", "旧任务")
    task["id"] = task_id
    task["status"] = "in_progress"
    task["phase"] = "execute"
    directory = os.path.join(root, ".wf", "tasks", f"{task_id}-old")
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
        json.dump(task, handle)
    return root, task_id, directory


def _decision(root, task_id, choice, subject=None):
    path = os.path.join(root, "decision.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human:owner", "at": "2026-12-28T00:00:00.000000Z",
                    "subject": subject or f"{choice} {task_id}", "task": task_id,
                    "object_digest": "", "choice": choice, "reason": "需要"}], handle)
    return path


class SimpleReplaceReworkTest(unittest.TestCase):
    def _publish(self, _ctx, directory, _staging, _template, record):
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(record, handle)

    def test_replace_draft_flags_are_registered_as_bool_flags(self):
        self.assertIn("--draft", cli.COMMAND_BOOL_FLAGS["task-replace"])
        self.assertIn("--force", cli.COMMAND_BOOL_FLAGS["task-replace"])
        self.assertIn("--preview", cli.COMMAND_BOOL_FLAGS["task-replace"])

    def test_abandoned_successor_record_resume_uses_abandon(self):
        task = {"id": "T", "terminal": "abnormal", "successor_id": "S",
                "action": {"kind": "task.abandon"}}
        resume = tasks._settlement_resume(task, True)
        self.assertEqual(resume["operation"], "task-abandon")
        self.assertEqual(resume["command"], "task-abandon --task T")

    def test_rework_recovery_command_quotes_decision_path(self):
        task = {"id": "T", "action": {"inputs": {"decision_path": "/tmp/a b/decision.json"}}}
        command = tasks.rework_recovery_command(task)
        self.assertEqual(command, "task-rework --task T --decision '/tmp/a b/decision.json'")
        self.assertIn("'/tmp/a b/decision.json'", command)

    def test_replace_creates_successor_link_only(self):
        root, task_id, directory = _project()
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        task["prerequisites"] = ["dep-existing"]
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        ctx = type("C", (), {"root": root})()
        decision = _decision(root, task_id, "replace")
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            result = tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        successor = result["facts"]["successor"]
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertEqual(old["successor_id"], successor)
        self.assertEqual(old["replaced_by"], successor)
        self.assertEqual(old["status"], "in_progress", "旧任务不被自动放弃/归档")
        new = tasks.load_task(root, successor)
        self.assertEqual(new["replaces"], task_id)
        self.assertEqual(new["prerequisites"], [], "替换不隐式复制源任务前置")
        self.assertIsNone(new["run_id"], "不改实例映射")
        # 幂等：再次调用返回同一继任者
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            again = tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(again["facts"]["successor"], successor)

    def test_rework_creates_child_without_touching_source(self):
        root, task_id, directory = _project()
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        task["prerequisites"] = ["dep-existing"]
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        ctx = type("C", (), {"root": root})()
        decision = _decision(root, task_id, "rework")
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            result = tasks.cmd_task_rework(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        child = result["facts"]["rework"]
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertEqual(old.get("prerequisites"), ["dep-existing"])
        self.assertFalse(old.get("suspended"))
        self.assertFalse(old.get("paused"))
        self.assertFalse(result["facts"]["paused"])
        child_record = tasks.load_task(root, child)
        self.assertEqual(child_record["rework_of"], task_id)
        self.assertEqual(child_record["prerequisites"], [], "返工不隐式复制源任务前置")
        # 幂等：已有活动子任务时复用
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            again = tasks.cmd_task_rework(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(again["facts"]["rework"], child)
        self.assertTrue(again["facts"]["resumed"])

    def test_rework_pause_rejects_instance_before_creating_child(self):
        root, task_id, directory = _project()
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        task["run_id"] = "run-1"
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        ctx = type("C", (), {"root": root})()
        decision = _decision(root, task_id, "rework")
        with self.assertRaises(tasks.TaskError) as caught:
            with mock.patch.object(tasks, "_publish_task_tree", self._publish):
                tasks.cmd_task_rework(
                    ctx, _Args({"--task": task_id, "--decision": decision}, {"--pause"}))
        self.assertEqual(caught.exception.code, "WF_BINDING_MISMATCH")
        entries = os.listdir(os.path.join(root, ".wf", "tasks"))
        self.assertEqual(entries, [os.path.basename(directory)],
                         "实例返工暂停资格不成立时不得留下子任务")

    def test_rework_pause_is_opt_in(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        decision = _decision(root, task_id, "rework")
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            result = tasks.cmd_task_rework(
                ctx, _Args({"--task": task_id, "--decision": decision}, {"--pause"}))
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertTrue(old.get("paused"))
        self.assertFalse(old.get("suspended"))
        self.assertEqual(old.get("prerequisites") or [], [])
        self.assertTrue(result["facts"]["paused"])


if __name__ == "__main__":
    unittest.main()
