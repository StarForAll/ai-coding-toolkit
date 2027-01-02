"""动作步骤的唯一形状：`{"id","state"}` 列表（自审查：同一字段两种形状会让按名比较失效）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import actions, cli, records, runs, tasks  # noqa: E402


class ActionStepsShapeTest(unittest.TestCase):
    def _action(self):
        return actions.new_action("run.advance", {"kind": "session", "id": "s"},
                                  0, {"run": "r"}, steps=["resolve_step", "create_or_reuse_task"])

    def test_new_action_emits_id_state_pairs(self):
        action = self._action()
        self.assertEqual(action["steps"],
                         [{"id": "resolve_step", "state": "pending"},
                          {"id": "create_or_reuse_task", "state": "pending"}])
        self.assertEqual(action["next_step"], "resolve_step")

    def test_complete_marks_every_step_done(self):
        action = actions.complete(self._action(), summary="x")
        self.assertEqual([item["state"] for item in action["steps"]], ["done", "done"])
        self.assertIsNone(action["next_step"])
        self.assertEqual(action["state"], "done")

    def test_string_steps_are_rejected_on_read(self):
        """字符串步骤是已删除的旧写法：读取侧按当前 schema 拒绝，不再就地转换。"""
        action = self._action()
        action["steps"] = ["resolve_step", "create_or_reuse_task"]
        self.assertIsNotNone(actions.step_shape_problem(action))
        with self.assertRaises(records.RecordInvalid):
            actions.complete(action, summary="x")

    def test_mixed_and_malformed_steps_are_rejected(self):
        for steps in (["resolve_step", {"id": "x", "state": "pending"}],
                      [{"id": "x"}], [{"id": "", "state": "pending"}],
                      [{"id": "x", "state": "unknown"}], "resolve_step"):
            with self.subTest(steps=steps):
                self.assertIsNotNone(actions.step_shape_problem({"steps": steps}))

    def test_advance_intent_steps_rejects_string_steps(self):
        class _Ctx:
            root = str(REPO)

        action = {"id": "a", "kind": "task.create", "state": "applying",
                  "steps": ["resolve_step"]}
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._advance_intent_steps(_Ctx(), "k", action, ["resolve_step"])
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_record_read_guards_reject_string_action_steps(self):
        """task/run 记录读取守卫按当前 schema 拒绝字符串步骤（不只靠首个使用点）。"""
        bad_task = {"schema_version": tasks.TASK_SCHEMA_VERSION, "id": "t1",
                    "action": {"id": "a1", "state": "applying",
                               "steps": ["write_terminal"]}}
        bad_pending = {"schema_version": tasks.TASK_SCHEMA_VERSION, "id": "t1",
                       "action": {"id": "a1", "state": "done",
                                  "steps": [{"id": "x", "state": "done"}]},
                       "pending_operation": {
                           "operation": "task.archive",
                           "action": {"id": "a2", "steps": ["commit_business"]}}}
        for record in (bad_task, bad_pending):
            with self.subTest(record=record):
                self.assertIsNotNone(actions.record_action_problem(record))
                with self.assertRaises(tasks.TaskError) as caught:
                    tasks._require_current_task_schema(record, "t1")
                self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
                with self.assertRaises(runs.DefinitionError) as caught_r:
                    runs._require_current_task_schema(record, "t1")
                self.assertEqual(caught_r.exception.code, "WF_RECORD_INVALID")
                with self.assertRaises(cli.CliError) as caught_c:
                    cli._require_current_task_schema_read(record, "t1")
                self.assertEqual(caught_c.exception.code, "WF_RECORD_INVALID")
        bad_run = {"schema_version": runs.RUN_SCHEMA_VERSION, "id": "r1",
                   "action": {"id": "a1", "state": "applying",
                              "steps": ["write_terminal"]}}
        self.assertIsNotNone(actions.record_action_problem(bad_run))
        with self.assertRaises(runs.DefinitionError) as caught_run:
            runs._require_current_run_schema(bad_run, "r1")
        self.assertEqual(caught_run.exception.code, "WF_RECORD_INVALID")

    def test_record_read_guards_accept_current_shape(self):
        good = {"schema_version": tasks.TASK_SCHEMA_VERSION, "id": "t1",
                "action": {"id": "a1", "state": "applying",
                           "steps": [{"id": "write_terminal", "state": "pending"}]}}
        self.assertIsNone(actions.record_action_problem(good))
        tasks._require_current_task_schema(good, "t1")
        runs._require_current_task_schema(good, "t1")
        cli._require_current_task_schema_read(good, "t1")
        good_run = {"schema_version": runs.RUN_SCHEMA_VERSION, "id": "r1",
                    "action": {"id": "a1", "state": "done",
                               "steps": [{"id": "write_terminal", "state": "done"}]}}
        runs._require_current_run_schema(good_run, "r1")
        # 无 steps 字段的动作不是旧写法：按空步骤集处理
        self.assertIsNone(actions.record_action_problem(
            {"schema_version": tasks.TASK_SCHEMA_VERSION, "id": "t1",
             "action": {"id": "a1", "state": "done"}}))


if __name__ == "__main__":
    unittest.main()
