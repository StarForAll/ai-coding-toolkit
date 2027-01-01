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


def _decision(root, task_id, choice, subject=None, digest=""):
    path = os.path.join(root, "decision.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"source": "human:owner", "at": "2026-12-28T00:00:00.000000Z",
                    "subject": subject or f"{choice} {task_id}", "task": task_id,
                    "object_digest": digest, "choice": choice, "reason": "需要"}], handle)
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

    def test_replace_reuses_orphan_successor_when_link_write_was_interrupted(self):
        """发布继任者后、写回 T 链接前中断：重入复用已发布者，不建第二个。"""
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        orphan = tasks.new_task_record("ordinary", "孤儿继任者")
        orphan["replaces"] = task_id
        orphan_dir = os.path.join(root, ".wf", "tasks", f"{orphan['id']}-orphan")
        os.makedirs(orphan_dir, exist_ok=True)
        with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(orphan, handle)
        decision = _decision(root, task_id, "replace")

        def _no_publish(*_args, **_kwargs):
            raise AssertionError("不应为已发布继任者再建第二个")

        with mock.patch.object(tasks, "_publish_task_tree", _no_publish):
            result = tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(result["facts"]["successor"], orphan["id"])
        self.assertTrue(result["facts"]["resumed"])
        self.assertTrue(result["facts"]["recovered_successor"])
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertEqual(old["successor_id"], orphan["id"])
        self.assertEqual(old["replaced_by"], orphan["id"])
        successors = [record for _path, record in tasks.iter_tasks(root)
                      if record.get("replaces") == task_id]
        self.assertEqual([item["id"] for item in successors], [orphan["id"]])

    def test_replace_rejects_old_schema_orphan_successor(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        orphan = tasks.new_task_record("ordinary", "旧 schema 继任者")
        orphan["schema_version"] = 1
        orphan["replaces"] = task_id
        orphan_dir = os.path.join(root, ".wf", "tasks", f"{orphan['id']}-orphan")
        os.makedirs(orphan_dir, exist_ok=True)
        with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(orphan, handle)
        before_dirs = sorted(os.listdir(os.path.join(root, ".wf", "tasks")))
        decision = _decision(root, task_id, "replace")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertIsNone(old.get("successor_id"))
        self.assertEqual(sorted(os.listdir(os.path.join(root, ".wf", "tasks"))), before_dirs)

    def test_replace_rejects_multiple_orphan_successors(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        for index in (1, 2):
            orphan = tasks.new_task_record("ordinary", f"重复继任者 {index}")
            orphan["replaces"] = task_id
            orphan_dir = os.path.join(root, ".wf", "tasks", f"{orphan['id']}-orphan")
            os.makedirs(orphan_dir, exist_ok=True)
            with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
                json.dump(orphan, handle)
        before_dirs = sorted(os.listdir(os.path.join(root, ".wf", "tasks")))
        decision = _decision(root, task_id, "replace")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertEqual(len(caught.exception.facts.get("candidates") or []), 2)
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertIsNone(old.get("successor_id"))
        self.assertEqual(sorted(os.listdir(os.path.join(root, ".wf", "tasks"))), before_dirs)

    def test_replace_rejects_linked_old_schema_successor(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        orphan = tasks.new_task_record("ordinary", "旧 schema 已链接继任者")
        orphan["schema_version"] = 1
        orphan["replaces"] = task_id
        orphan_dir = os.path.join(root, ".wf", "tasks", f"{orphan['id']}-orphan")
        os.makedirs(orphan_dir, exist_ok=True)
        with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(orphan, handle)
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        task["successor_id"] = orphan["id"]
        task["replaced_by"] = orphan["id"]
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        decision = _decision(root, task_id, "replace")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("schema", caught.exception.facts.get("reason", ""))

    def test_replace_rejects_orphan_successor_with_mismatched_directory(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        orphan = tasks.new_task_record("ordinary", "目录错配继任者")
        orphan["replaces"] = task_id
        orphan_dir = os.path.join(root, ".wf", "tasks", "not-matching-dir")
        os.makedirs(orphan_dir, exist_ok=True)
        with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(orphan, handle)
        before_dirs = sorted(os.listdir(os.path.join(root, ".wf", "tasks")))
        decision = _decision(root, task_id, "replace")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("directory", caught.exception.facts.get("reason", ""))
        old = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        self.assertIsNone(old.get("successor_id"))
        self.assertEqual(sorted(os.listdir(os.path.join(root, ".wf", "tasks"))), before_dirs)

    def test_replace_rejects_linked_successor_with_wrong_backlink(self):
        root, task_id, directory = _project()
        ctx = type("C", (), {"root": root})()
        orphan = tasks.new_task_record("ordinary", "反向链接错配继任者")
        orphan["replaces"] = "2026-" + "f" * 32
        orphan_dir = os.path.join(root, ".wf", "tasks", f"{orphan['id']}-orphan")
        os.makedirs(orphan_dir, exist_ok=True)
        with open(os.path.join(orphan_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(orphan, handle)
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        task["successor_id"] = orphan["id"]
        task["replaced_by"] = orphan["id"]
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        decision = _decision(root, task_id, "replace")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": decision}))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("point back", caught.exception.facts.get("reason", ""))

    def test_replace_decision_requires_current_object_digest(self):
        root, task_id, directory = _project()
        with open(os.path.join(directory, "prd.md"), "w", encoding="utf-8") as handle:
            handle.write("# 任务\n\n内容。\n")
        ctx = type("C", (), {"root": root})()
        task = json.load(open(os.path.join(directory, "task.json"), encoding="utf-8"))
        expected = tasks._replace_object_digest(ctx, task)
        self.assertTrue(expected)
        wrong = _decision(root, task_id, "replace", digest="sha256:" + "f" * 64)
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": wrong}))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")
        good = _decision(root, task_id, "replace", digest=expected)
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            result = tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": good}))
        self.assertTrue(result["facts"]["successor"])

    def test_replace_decision_for_approved_task_rejects_prd_drift(self):
        root = tempfile.mkdtemp(prefix="wf-simple-replace-approved-")
        task = tasks.new_task_record("initialize", "已批准任务")
        task_id = task["id"]
        task["status"] = "in_progress"
        task["phase"] = "execute"
        directory = os.path.join(root, ".wf", "tasks", f"{task_id}-approved")
        os.makedirs(directory, exist_ok=True)
        block = {
            "schema_version": 1, "touch_paths": ["pkg/**"],
            "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
            "verifications": [{
                "id": "v1",
                "invocation": {"kind": "argv", "argv": ["python3", "-c", "print(1)"]},
                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
        }
        prd = ("# 已批准任务\n\n<!-- wf-plan:v1 -->\n```json\n"
               + json.dumps(block, ensure_ascii=False) + "\n```\n")
        prd_path = os.path.join(directory, "prd.md")
        with open(prd_path, "w", encoding="utf-8") as handle:
            handle.write(prd)
        task["plan"].update({"complexity": "light", "touch_paths": ["pkg/**"]})
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        current = tasks.current_plan_version(root, task)
        version = current.get("version") if isinstance(current, dict) else None
        self.assertTrue(version)
        task["plan"].update({
            "version": version,
            "approved_version": version,
            "approval": {"choice": "approve", "source": "human:owner",
                         "at": "2026-12-28T00:00:00.000000Z"},
        })
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        ctx = type("C", (), {"root": root})()
        self.assertTrue(tasks._is_approved_plan(task, root))
        old_digest = tasks._replace_object_digest(ctx, task)
        self.assertEqual(old_digest, version)
        with open(prd_path, "a", encoding="utf-8") as handle:
            handle.write("\n# 已漂移\n")
        new_digest = tasks._replace_object_digest(ctx, task)
        self.assertNotEqual(new_digest, old_digest)

        before_record = open(os.path.join(directory, "task.json"), "rb").read()
        before_dirs = sorted(os.listdir(os.path.join(root, ".wf", "tasks")))
        old = _decision(root, task_id, "replace", digest=old_digest)
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_replace(ctx, _Args({"--task": task_id, "--decision": old}))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")
        self.assertEqual(open(os.path.join(directory, "task.json"), "rb").read(),
                         before_record)
        self.assertEqual(sorted(os.listdir(os.path.join(root, ".wf", "tasks"))), before_dirs)

        good = _decision(root, task_id, "replace", digest=new_digest)
        with mock.patch.object(tasks, "_publish_task_tree", self._publish):
            result = tasks.cmd_task_replace(
                ctx, _Args({"--task": task_id, "--decision": good}))
        self.assertTrue(result["facts"]["successor"])

    def test_replace_object_digest_follows_mechanical_equivalence(self):
        root = tempfile.mkdtemp(prefix="wf-simple-replace-equivalence-")
        task = tasks.new_task_record("initialize", "机械修订任务")
        task_id = task["id"]
        task["status"] = "in_progress"
        task["phase"] = "execute"
        directory = os.path.join(root, ".wf", "tasks", f"{task_id}-equivalence")
        os.makedirs(directory, exist_ok=True)
        block = {
            "schema_version": 1, "touch_paths": ["pkg/**"],
            "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
            "verifications": [{
                "id": "v1",
                "invocation": {"kind": "argv", "argv": ["python3", "-c", "print(1)"]},
                "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}],
        }
        prd_path = os.path.join(directory, "prd.md")
        with open(prd_path, "w", encoding="utf-8") as handle:
            handle.write("# 机械修订任务\n\n<!-- wf-plan:v1 -->\n```json\n"
                         + json.dumps(block, ensure_ascii=False) + "\n```\n")
        task["plan"].update({"complexity": "light", "touch_paths": ["pkg/**"]})
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        approved = tasks.current_plan_version(root, task)["version"]
        task["plan"].update({
            "version": approved, "approved_version": approved,
            "approval": {"choice": "approve", "source": "human:owner",
                         "at": "2026-12-28T00:00:00.000000Z"},
        })
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        with open(prd_path, "a", encoding="utf-8") as handle:
            handle.write("\n# 规范化等价变化\n")
        revised = tasks.current_plan_version(root, task)["version"]
        self.assertNotEqual(revised, approved)
        task["plan"]["version"] = revised
        task["plan"]["equivalences"] = [{
            "old_version": approved, "new_version": revised,
            "decision": {"choice": tasks.MECHANICAL_REVISION},
        }]
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            json.dump(task, handle)
        ctx = type("C", (), {"root": root})()
        self.assertTrue(tasks._is_approved_plan(task, root))
        self.assertEqual(tasks._replace_object_digest(ctx, task), approved)

    def test_replace_and_rework_reject_text_only_task_binding(self):
        for command in ("replace", "rework"):
            with self.subTest(command=command):
                root, task_id, directory = _project()
                ctx = type("C", (), {"root": root})()
                decision = _decision(root, task_id, command, subject=[task_id, command])
                data = json.load(open(decision, encoding="utf-8"))
                data[0]["task"] = "2026-" + "f" * 32
                with open(decision, "w", encoding="utf-8") as handle:
                    json.dump(data, handle)
                before = sorted(os.listdir(os.path.join(root, ".wf", "tasks")))
                with self.assertRaises(tasks.TaskError) as caught:
                    if command == "replace":
                        tasks.cmd_task_replace(
                            ctx, _Args({"--task": task_id, "--decision": decision}))
                    else:
                        tasks.cmd_task_rework(
                            ctx, _Args({"--task": task_id, "--decision": decision}))
                self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
                old = json.load(open(os.path.join(directory, "task.json"),
                                     encoding="utf-8"))
                self.assertIsNone(old.get("successor_id"))
                self.assertEqual(sorted(os.listdir(os.path.join(root, ".wf", "tasks"))),
                                 before)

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
