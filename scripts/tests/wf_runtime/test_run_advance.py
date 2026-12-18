"""P1-2：`run advance` 的步骤选择与人判判定（机制稿 §7.3）。

本批覆盖最小闭环的可判定部分（纯函数级）：
- 顺序：下一个待处理步骤、上一个未略过的 task 步骤（顺序前置只直接引用它，human 步骤不生成边）；
- 适用性：`creation.steps` 的声明优先，未声明按定义默认；
- 人判答复：`subject` 必须含步骤 id；可略步骤必须有决定；human 步骤的答复必须是已声明选项之一。

端到端（建任务 / task_map / 游标 / 重入）走 `repro/run-advance-creates-task.py`。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock as lock_mod, runs, session as session_mod  # noqa: E402

DOC = {
    "steps": [
        {"id": "a", "type": "task", "title": "A", "required": True},
        {"id": "gate", "type": "human", "title": "G", "question": "做不做？",
         "choices": ["do", "skip"]},
        {"id": "b", "type": "task", "title": "B", "required": True},
        {"id": "c", "type": "task", "title": "C", "required": False,
         "skip": {"condition": "不需要", "decision_point": "approve-c"}},
    ],
}


class StepOrderTest(unittest.TestCase):
    def test_next_step_from_scratch_and_from_the_middle(self):
        self.assertEqual(runs._next_step(DOC, None)["id"], "a")
        self.assertEqual(runs._next_step(DOC, "gate")["id"], "b")
        self.assertIsNone(runs._next_step(DOC, "c"))

    def test_next_step_skips_steps_that_already_have_results(self):
        """六轮复核 a.2：人判/略过步骤的结果已在 `step_results` 里，重入不得再停在同一格。"""
        results = {"gate": {"kind": "satisfied"}, "b": {"kind": "skipped"}}
        self.assertEqual(runs._next_step(DOC, "a", results)["id"], "c")
        self.assertIsNone(runs._next_step(DOC, "c", results))

    def test_previous_task_step_skips_human_steps(self):
        # human 步骤不生成任务边：b 的顺序前置仍是 a
        self.assertEqual(runs._previous_task_step(DOC, "b")["id"], "a")
        self.assertIsNone(runs._previous_task_step(DOC, "a"))

    def test_applicability_defaults_and_declarations(self):
        # 必需步骤默认 applicable；可略步骤省略即 deferred（首次推进由判点决定）。
        self.assertEqual(runs._applicability({}, DOC),
                         {"a": "applicable", "gate": "applicable",
                          "b": "applicable", "c": "deferred"})
        declared = runs._applicability({"steps": {"c": "skipped"}}, DOC)
        self.assertEqual(declared["c"], "skipped")
        declared = runs._applicability({"steps": {"c": "applicable"}}, DOC)
        self.assertEqual(declared["c"], "applicable")

    def test_step_skip_point_and_decision_use_point_id(self):
        step = {"id": "c", "required": False,
                "skip": {"condition": "不需要", "decision_point": "approve-c"},
                "human_points": [{"id": "approve-c", "question": "略过？",
                                  "choices": ["skip", "execute"]}]}
        point, decision = runs._step_skip_decision(
            [{"subject": "approve-c", "choice": "skip", "object_digest": "run:r1"}],
            step, "r1")
        self.assertEqual(point["id"], "approve-c")
        self.assertEqual(decision["choice"], "skip")
        # 按步骤 id 写的答复不再被当成判点答复。
        point, decision = runs._step_skip_decision(
            [{"subject": "c", "choice": "skip", "object_digest": "run:r1"}],
            step, "r1")
        self.assertEqual(point["id"], "approve-c")
        self.assertIsNone(decision)


class HumanAnswerTest(unittest.TestCase):
    def test_subject_must_name_the_step(self):
        self.assertIsNone(runs._human_answer([{"subject": "b", "choice": "do"}], {"id": "a"}))

    def test_subject_list_form_is_accepted(self):
        decision = {"subject": ["gate", "做不做"], "choice": "do"}
        self.assertIs(runs._human_answer([decision], {"id": "gate"}), decision)

    def test_no_decision_returns_none(self):
        self.assertIsNone(runs._human_answer([], {"id": "gate"}))

    def test_skip_point_decision_is_not_reused_as_step_answer(self):
        step = {"id": "review", "skip": {"decision_point": "skip-review"}}
        decision = {"subject": "skip-review review", "choice": "execute"}
        self.assertIsNone(runs._human_answer([decision], step, exclude_ids=["skip-review"]))


class SkipDecisionTest(unittest.TestCase):
    """R1/R1b：步骤级略过按 skip.decision_point 与声明选项判定。"""

    def _advance(self, creation, decisions):
        import contextlib
        import tempfile
        from unittest import mock
        from wflib import cli as cli_mod

        doc = {"steps": [{
            "id": "opt", "type": "task", "title": "可选", "task_kind": "ordinary",
            "inputs": [], "outputs": [], "required": False,
            "skip": {"condition": "本次不需要", "decision_point": "skip-opt", "downstream": []},
            "human_points": [{"id": "skip-opt", "question": "是否略过？",
                              "choices": ["skip", "execute"]}],
            "goal": "可选步骤", "acceptance": ["验收"],
            "actions": [], "verifications": [{"id": "v", "source": "current_plan",
                                              "established_by": {"kind": "current_task"},
                                              "stored_in": {"kind": "task_plan", "verification_id": "v"},
                                              "consume_at": "check"}]}]}
        run = {"schema_version": 2, "id": "r1", "definition": {"digest": "sha256:" + "a" * 64},
               "inputs": {}, "cursor": {"step_id": None, "task_id": None},
               "step_results": {}, "task_map": {}, "sequence_changes": [],
               "paused": False, "terminal": None, "closing": None,
               "creation_decision": creation}

        class Ctx:
            def __init__(self):
                self.root = tempfile.mkdtemp()
            def key(self):
                return "k"
            def require_held(self, **kwargs):
                return None
            def writer(self):
                return {"state": "held", "holder": {"id": "k", "scope": {"object": {"kind": "run", "id": "r1"}}}}

        class Args:
            def value(self, name):
                return "r1" if name == "--run" else ("d.json" if name == "--decision" else None)

        with mock.patch.object(lock_mod, "acquire", return_value=contextlib.nullcontext()), \
                mock.patch.object(session_mod, "object_ref", return_value={"kind": "run", "id": "r1"}), \
                mock.patch.object(runs, "load_run", return_value=run), \
                mock.patch.object(runs, "fixed_snapshot", return_value=(doc, b"")), \
                mock.patch.object(runs, "_return_from_rework", return_value=None), \
                mock.patch.object(cli_mod, "_load_decision", return_value=decisions), \
                mock.patch.object(runs.records, "write_json") as write_json:
            outcome = runs.advance(Ctx(), Args())
        return outcome, write_json

    def test_deferred_first_choice_skips(self):
        outcome, write_json = self._advance({}, [{"subject": "skip-opt", "choice": "skip", "object_digest": "run:r1"}])
        self.assertEqual(outcome["code"], "WF_OK")
        written = write_json.call_args[0][1]
        self.assertEqual(written["step_results"]["opt"]["kind"], "skipped")
        self.assertEqual(written["step_results"]["opt"]["decision_source"], "decision")

    def test_deferred_without_answer_blocks(self):
        with self.assertRaises(runs.DefinitionError) as caught:
            self._advance({}, [])
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("deferred", caught.exception.facts["reason"])

    def test_creation_skip_is_reused_without_answer(self):
        outcome, write_json = self._advance({"steps": {"opt": "skipped"}}, [])
        self.assertEqual(outcome["code"], "WF_OK")
        written = write_json.call_args[0][1]
        self.assertEqual(written["step_results"]["opt"]["decision_source"], "creation")

    def test_creation_skip_conflicts_with_execute_answer(self):
        with self.assertRaises(runs.DefinitionError) as caught:
            self._advance({"steps": {"opt": "skipped"}},
                          [{"subject": "skip-opt", "choice": "execute", "object_digest": "run:r1"}])
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("does not agree", caught.exception.facts["reason"])


class HumanStepInputTest(unittest.TestCase):
    """R2：human 步骤消费 `from: step` 输入前先核产物真实落盘。"""

    def test_missing_upstream_output_blocks_before_satisfied(self):
        import tempfile
        from pathlib import Path as _Path
        from unittest import mock

        root = tempfile.mkdtemp()
        doc = {"steps": [
            {"id": "produce", "type": "task", "title": "产出预览",
             "outputs": [{"id": "preview", "kind": "step_artifact", "path": "preview.md"}],
             "required": True, "skip": None},
            {"id": "review", "type": "human", "title": "确认预览",
             "inputs": [{"from": "step", "step": "produce", "output": "preview"}],
             "question": "预览合格？", "choices": ["yes", "no"],
             "required": True, "skip": None},
        ]}
        run = {"schema_version": 2, "id": "r1", "definition": {"digest": "sha256:" + "a" * 64},
               "inputs": {}, "cursor": {"step_id": "produce", "task_id": None},
               "step_results": {"produce": {"kind": "satisfied",
                                            "outputs": [{"id": "preview", "resolved": True,
                                                         "path": ".wf/workflow-runs/r1/artifacts/produce/preview.md"}]}},
               "task_map": {}, "sequence_changes": [], "paused": False,
               "terminal": None, "closing": None, "creation_decision": {}}

        class Ctx:
            def __init__(self):
                self.root = root
            def key(self):
                return "k"
            def require_held(self, **kwargs):
                return None
            def writer(self):
                return {"state": "held", "holder": {"id": "k", "scope": {"object": {"kind": "run", "id": "r1"}}}}

        class Args:
            def value(self, name):
                return "r1" if name == "--run" else None

        with mock.patch.object(lock_mod, "acquire", return_value=__import__("contextlib").nullcontext()), \
                mock.patch.object(session_mod, "object_ref", return_value={"kind": "run", "id": "r1"}), \
                mock.patch.object(runs, "load_run", return_value=run), \
                mock.patch.object(runs, "fixed_snapshot", return_value=(doc, b"")), \
                mock.patch.object(runs, "_return_from_rework", return_value=None), \
                mock.patch.object(runs.records, "write_json") as write_json:
            with self.assertRaises(runs.DefinitionError) as caught:
                runs.advance(Ctx(), Args())
        self.assertEqual(caught.exception.code, "WF_DEPENDENCY_UNMET")
        write_json.assert_not_called()

    def test_present_upstream_output_passes_the_same_check(self):
        import tempfile
        from pathlib import Path as _Path

        root = tempfile.mkdtemp()
        rel = ".wf/workflow-runs/r1/artifacts/produce/preview.md"
        target = _Path(root) / rel
        target.parent.mkdir(parents=True)
        target.write_text("preview", encoding="utf-8")
        doc = {"steps": [
            {"id": "produce", "type": "task", "title": "产出预览",
             "outputs": [{"id": "preview", "kind": "step_artifact", "path": "preview.md"}],
             "required": True, "skip": None},
            {"id": "review", "type": "human", "title": "确认预览",
             "inputs": [{"from": "step", "step": "produce", "output": "preview"}],
             "question": "预览合格？", "choices": ["yes", "no"],
             "required": True, "skip": None},
        ]}
        step_results = {"produce": {"kind": "satisfied",
                                    "outputs": [{"id": "preview", "resolved": True, "path": rel}]}}
        runs._require_upstream_outputs(type("C", (), {"root": root})(), doc, doc["steps"][1],
                                       step_results, {})


if __name__ == "__main__":
    unittest.main()
