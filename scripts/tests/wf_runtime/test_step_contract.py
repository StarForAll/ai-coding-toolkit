"""步骤契约（十轮收敛项）：定义声明 → 任务记录 → Check 消费，以及动作结果的决定回写。

区分力（2026-11-28 外审 A1-1）：
- required 且无 skip 声明的动作不得用 waived 结案；
- 步骤级/动作级人判点必须按声明选项答复；
- 验证声明的 consume_at / stored_in.verification_id 必须对齐已批准 plan；
- 固定任务契约缺失验证落点或消费时点时，批准和 Check 都拒绝。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, runs, tasks  # noqa: E402

STEP = {
    "id": "build", "type": "task", "title": "实现",
    "actions": [
        {"id": "write", "text": "写实现", "required": True, "skip": None,
         "human_points": [{"id": "approve-write", "question": "可以写吗？",
                           "choices": ["yes", "no"]}]},
        {"id": "polish", "text": "可选打磨", "required": False, "skip": None,
         "human_points": []},
    ],
    "human_points": [{"id": "confirm", "question": "接受吗？", "choices": ["yes", "no"]}],
    "verifications": [{"id": "v1", "source": "current_plan", "consume_at": "check",
                       "established_by": {"kind": "current_task"},
                       "stored_in": {"kind": "task_plan", "verification_id": "v1"}}],
}

PLAN_VERSION = "sha256:" + "b" * 64
PLAN = {"version": PLAN_VERSION, "verifications": [{"id": "v1", "consume_at": "check"}]}

DONE = [
    {"subject": "write", "choice": "done", "reason": "已实现"},
    # 人判点答复必须声明人来源（2026-12-01 盲审 #1：机制核形制，不核调用者身份）
    {"subject": "approve-write", "choice": "yes", "source": "human:reviewer"},
    {"subject": "confirm", "choice": "yes", "source": "human:reviewer"},
]
DONE = [dict(decision, plan_version=PLAN_VERSION) for decision in DONE]


class _Ctx:
    def __init__(self, root="."):
        self.root = root


def _task_with_contract():
    contract = runs.step_contract({"steps": [STEP]}, STEP, run_id="r1",
                                  run={"definition": {"digest": "sha256:" + "a" * 64}},
                                  workflow_id="wf-demo")
    return {"id": "t1", "plan": dict(PLAN), "execution": contract}


def _kinds(contract):
    return [item["kind"] for item in contract["problems"]]


class StepContractSkipPointTest(unittest.TestCase):
    def test_step_skip_point_is_not_a_task_human_point(self):
        step = {"id": "opt", "type": "task", "title": "可选", "required": False,
                "skip": {"condition": "不需要", "decision_point": "skip-opt", "downstream": []},
                "human_points": [{"id": "skip-opt", "question": "略过？",
                                  "choices": ["skip", "execute"]},
                                 {"id": "confirm", "question": "接受？",
                                  "choices": ["yes", "no"]}],
                "actions": [], "verifications": []}
        contract = runs.step_contract({"steps": [step]}, step, run_id="r1",
                                      run={"definition": {"digest": "sha256:" + "a" * 64}},
                                      workflow_id="wf-demo")
        self.assertEqual([item["id"] for item in contract["human_points"]], ["confirm"])


class StepContractProducerTest(unittest.TestCase):
    def test_contract_shape(self):
        task = _task_with_contract()
        execution = task["execution"]
        self.assertEqual(execution["step"]["workflow_id"], "wf-demo")
        self.assertEqual(execution["step"]["step_id"], "build")
        self.assertEqual([item["result"] for item in execution["actions"]], ["pending", "pending"])
        self.assertEqual(execution["human_points"][0]["id"], "confirm")
        verification = execution["verifications"][0]
        self.assertEqual(verification["id"], "v1")
        self.assertEqual(verification["consume_at"], "check")
        self.assertEqual(verification["stored_in"]["verification_id"], "v1")
        self.assertEqual(verification["established_by"]["kind"], "current_task")
        self.assertEqual(execution["verification_runs"], [])


class StepContractOutputsTest(unittest.TestCase):
    """产物契约随任务落盘：开工即见必须产出什么，step_artifact 已展开到实例落点（b.2）。"""

    def test_action_inputs_and_outputs_are_carried(self):
        step = dict(STEP)
        step["actions"] = [{"id": "draft", "text": "起草",
                            "inputs": [{"from": "input", "input": "name"}],
                            "outputs": [{"id": "draft", "kind": "file", "path": "draft.md"}]}]
        contract = runs.step_contract({"steps": [step]}, step, run_id="r1",
                                      run={"definition": {"digest": "sha256:" + "a" * 64}},
                                      workflow_id="wf-demo")
        action = contract["actions"][0]
        self.assertEqual(action["inputs"][0]["input"], "name")
        self.assertEqual(action["outputs"][0]["path"], "draft.md")

    def test_outputs_are_carried_into_the_task_contract(self):
        step = dict(STEP)
        step["outputs"] = [
            {"id": "report", "kind": "step_artifact", "path": "report.md", "required": True},
            {"id": "delivery", "kind": "delivery", "path": "area/a.txt", "required": False},
        ]
        contract = runs.step_contract({"steps": [step]}, step, run_id="r1",
                                      run={"definition": {"digest": "sha256:" + "a" * 64}},
                                      workflow_id="wf-demo")
        outputs = {item["id"]: item for item in contract["step"]["outputs"]}
        self.assertEqual(outputs["report"]["path"],
                         ".wf/workflow-runs/r1/artifacts/build/report.md")
        self.assertEqual(outputs["delivery"]["path"], "area/a.txt")
        self.assertTrue(outputs["report"]["required"])
        self.assertFalse(outputs["delivery"]["required"])


class ActionOutputScopeTest(unittest.TestCase):
    """同名动作/产物 id 在不同步骤里不能互相冒充（a.3）。"""

    def test_output_lookup_is_scoped_to_the_step(self):
        doc = {"steps": [
            {"id": "a", "actions": [{"id": "build", "outputs": [
                {"id": "out", "path": "a.txt"}]}]},
            {"id": "b", "actions": [{"id": "build", "outputs": [
                {"id": "out", "path": "b.txt"}]}]}]}
        self.assertEqual(runs._action_output_path(doc, "build", "out", step_id="b"), "b.txt")
        self.assertEqual(runs._action_output_path(doc, "build", "out", step_id="a"), "a.txt")


class ActionDependencyTest(unittest.TestCase):
    """下游动作 done 不能绕过未完成的上游动作（a.4）。"""

    def _task(self):
        task = _task_with_contract()
        task["execution"]["actions"] = [
            {"id": "draft", "required": False, "result": None, "skip": None, "human_points": []},
            {"id": "publish", "required": True, "result": "done", "skip": None,
             "human_points": [],
             "inputs": [{"from": "action", "action": "draft", "output": "draft"}]},
        ]
        return task

    def test_done_consumer_with_pending_source_blocks(self):
        task = self._task()
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        kinds = _kinds(contract)
        self.assertIn("action_dependencies", kinds)
        item = contract["problems"][[k for k in kinds].index("action_dependencies")]
        self.assertEqual(item["actions"][0]["depends_on"], "draft")
        self.assertIsNone(item["actions"][0]["depends_on_result"])

    def test_done_consumer_with_waived_source_blocks(self):
        task = self._task()
        task["execution"]["actions"][0]["result"] = "waived"
        task["execution"]["actions"][0]["skip"] = {"condition": "不需要", "decision_point": None,
                                                   "downstream": []}
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        self.assertIn("action_dependencies", _kinds(contract))

    def test_done_consumer_with_done_source_passes(self):
        task = self._task()
        task["execution"]["actions"][0]["result"] = "done"
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        self.assertNotIn("action_dependencies", _kinds(contract))


class StepContractCheckTest(unittest.TestCase):
    def _check(self, decisions, plan=None):
        task = _task_with_contract()
        bound = [{"plan_version": PLAN_VERSION, **decision} for decision in decisions]
        return task, check.check_step_contract(_Ctx(), task, plan or task["plan"], bound)

    def test_pending_required_action_blocks(self):
        task, contract = self._check([])
        self.assertIn("pending_actions", _kinds(contract))
        self.assertTrue(contract["exits"])

    def test_done_decision_clears_the_action(self):
        task, contract = self._check(DONE)
        self.assertEqual(contract["problems"], [])
        check.apply_action_results(task, contract)
        results = {item["id"]: item["result"] for item in task["execution"]["actions"]}
        self.assertEqual(results, {"write": "done", "polish": "pending"})
        self.assertEqual(task["execution"]["actions"][0]["result_decision"]["why"], "已实现")

    def test_missing_human_point_blocks(self):
        task, contract = self._check([{"subject": "write", "choice": "done"}])
        self.assertIn("missing_human_points", _kinds(contract))

    def test_recorded_human_decision_is_reused(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        task["execution"]["human_decisions"] = [
            {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "b" * 64},
            {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "b" * 64},
        ]
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"],
            [{"subject": "write", "choice": "done", "plan_version": "sha256:" + "b" * 64}])
        self.assertEqual(contract["problems"], [])

    def test_unbound_action_decision_is_ignored_when_plan_exists(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"], [{"subject": "write", "choice": "done"}])
        self.assertIn("pending_actions", _kinds(contract))

    def test_unbound_decisions_do_not_clear_or_record_answers_without_a_plan(self):
        task = _task_with_contract()
        task["plan"].pop("version")
        unbound = [{key: value for key, value in decision.items() if key != "plan_version"}
                   for decision in DONE]
        contract = check.apply_decisions_to_actions(_Ctx(), task, unbound)
        check.record_human_point_decisions(task, unbound)
        self.assertIn("pending_actions", _kinds(contract))
        self.assertIn("missing_human_points", _kinds(contract))
        self.assertFalse(contract["applied"])
        self.assertFalse(task["execution"]["human_decisions"])

    def test_digest_binding_also_has_to_match_when_supplied_with_version(self):
        task = _task_with_contract()
        digest = "sha256:" + "d" * 64
        decisions = [dict(decision, object_digest=digest) for decision in DONE]
        task["execution"]["human_decisions"] = decisions[1:]
        contract = check.check_step_contract(_Ctx(), task, task["plan"], decisions)
        self.assertIn("pending_actions", _kinds(contract))
        self.assertIn("missing_human_points", _kinds(contract))
        task["plan"]["approval"] = {"object_digest": digest}
        contract = check.check_step_contract(_Ctx(), task, task["plan"], decisions[:1])
        self.assertEqual(contract["problems"], [])
        digest_only = [{key: value for key, value in decision.items() if key != "plan_version"}
                       for decision in decisions]
        self.assertEqual(check.check_step_contract(_Ctx(), task, task["plan"], digest_only)["problems"], [])

    def test_stale_action_decision_is_ignored(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"],
            [{"subject": "write", "choice": "done", "plan_version": "sha256:" + "a" * 64}])
        self.assertIn("pending_actions", _kinds(contract))

    def test_stale_human_point_answer_is_ignored(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        contract = check.check_step_contract(_Ctx(), task, task["plan"], [
            {"subject": "write", "choice": "done"},
            {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "a" * 64},
            {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "a" * 64},
        ])
        self.assertIn("missing_human_points", _kinds(contract))

    def test_recorded_answer_for_old_plan_is_not_reused(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        task["execution"]["human_decisions"] = [
            {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "a" * 64},
            {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "a" * 64},
        ]
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"], [{"subject": "write", "choice": "done"}])
        self.assertIn("missing_human_points", _kinds(contract))

    def test_declared_verification_must_be_in_plan(self):
        task, contract = self._check(DONE, plan={"verifications": []})
        self.assertIn("declared_verification_not_in_plan", _kinds(contract))

    def test_waived_action_needs_registered_choice(self):
        task, contract = self._check([
            {"subject": "write", "choice": "maybe"},
            {"subject": "approve-write", "choice": "yes"},
            {"subject": "confirm", "choice": "yes"},
        ])
        self.assertEqual(contract["problems"][0]["actions"][0]["reason"],
                         "decision choice is not registered")

    def test_waived_required_action_without_skip_blocks(self):
        task, contract = self._check([
            {"subject": "write", "choice": "waived", "reason": "不想做"},
            {"subject": "approve-write", "choice": "yes"},
            {"subject": "confirm", "choice": "yes"},
        ])
        actions = contract["problems"][0]["actions"]
        self.assertEqual(actions[0]["reason"], "waived_requires_skip_declaration")

    def test_waived_optional_action_without_skip_blocks(self):
        task, contract = self._check(DONE + [{"subject": "polish", "choice": "waived"}])
        actions = contract["problems"][0]["actions"]
        self.assertEqual(actions[0]["reason"], "waived_requires_skip_declaration")
        self.assertNotIn("polish", [item["id"] for item in contract["applied"]])

    def test_human_point_choice_must_be_declared(self):
        task, contract = self._check([
            {"subject": "write", "choice": "done"},
            {"subject": "approve-write", "choice": "yes", "source": "human:reviewer"},
            {"subject": "confirm", "choice": "maybe", "source": "human:reviewer"},
        ])
        points = contract["problems"][0]["points"]
        self.assertIn("choice not in declared choices", [item["reason"] for item in points])

    def test_action_human_point_must_be_answered(self):
        task, contract = self._check([
            {"subject": "write", "choice": "done"},
            {"subject": "confirm", "choice": "yes"},
        ])
        points = contract["problems"][0]["points"]
        self.assertIn("approve-write", [item["id"] for item in points])
        self.assertIn("no decision", [item["reason"] for item in points])

    def test_verification_consume_at_must_match_plan(self):
        task, contract = self._check(DONE, plan={"verifications": [{"id": "v1", "consume_at": "finish"}]})
        self.assertEqual(contract["problems"][0]["kind"], "declared_verification_not_in_plan")
        self.assertIn("consume_at differs", contract["problems"][0]["verifications"][0]["reason"])

    def test_stored_in_verification_id_must_hit_plan(self):
        task = _task_with_contract()
        task["execution"]["verifications"][0]["stored_in"]["verification_id"] = "other"
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        self.assertIn("stored_in {verification_id} is not in the approved plan",
                      contract["problems"][0]["verifications"][0]["reason"])

    def test_declaration_id_may_differ_from_plan_id(self):
        task = _task_with_contract()
        task["execution"]["verifications"][0]["id"] = "local-v1"
        task["execution"]["verifications"][0]["stored_in"]["verification_id"] = "v1"
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        self.assertEqual(contract["problems"], [])
        self.assertNotIn("legacy_verifications", contract)

    def _waived_task(self):
        """可略动作：skip 声明把「本次不做」的判断交给 `polish-ok` 这个人判点。"""
        task = _task_with_contract()
        task["execution"]["actions"][1]["skip"] = {
            "condition": "本次不需要打磨", "decision_point": "polish-ok", "downstream": []}
        task["execution"]["actions"][1]["human_points"] = [
            {"id": "polish-ok", "question": "打磨确认？", "choices": ["yes", "no"]},
            {"id": "polish-note", "question": "备注？", "choices": ["yes", "no"]}]
        return task

    def test_waived_action_still_needs_its_skip_decision_point(self):
        """waived 不能替代人判点：略过的判断仍要人给出（a.2）。"""
        task = self._waived_task()
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"],
            DONE + [{"subject": "polish", "choice": "waived", "plan_version": PLAN_VERSION}])
        kinds = _kinds(contract)
        self.assertIn("missing_human_points", kinds)
        points = contract["problems"][0]["points"]
        self.assertEqual([item["id"] for item in points], ["polish-ok"])

    def test_skip_answer_that_disallows_skipping_blocks_waived(self):
        """人答 no 却记 waived：有答复不等于允许略过（b.3）。"""
        task = self._waived_task()
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"],
            DONE + [{"subject": "polish", "choice": "waived", "plan_version": PLAN_VERSION},
                    {"subject": "polish-ok", "choice": "no", "source": "human:reviewer",
                     "plan_version": PLAN_VERSION}])
        kinds = _kinds(contract)
        self.assertIn("missing_human_points", kinds)
        points = contract["problems"][0]["points"]
        self.assertEqual(points[0]["id"], "polish-ok")
        self.assertEqual(points[0]["reason"],
                         "skip decision point answer does not allow skipping")

    def test_waived_action_drops_only_its_non_skip_human_points(self):
        """人答复 skip 判点后，该动作的其他动作级判点不再要求。"""
        task = self._waived_task()
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"],
            DONE + [{"subject": "polish", "choice": "waived", "plan_version": PLAN_VERSION},
                    {"subject": "polish-ok", "choice": "yes", "source": "human:reviewer",
                     "plan_version": PLAN_VERSION}])
        self.assertEqual(contract["problems"], [])
        self.assertIn("polish-ok", contract["human_points"])
        self.assertNotIn("polish-note", contract["human_points"])

    def test_stored_action_result_from_old_plan_is_pending(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        task["execution"]["actions"][0].update({"result": "done",
                                                "result_plan_version": "sha256:" + "a" * 64})
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"], [
                {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
                {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
            ])
        actions = contract["problems"][0]["actions"]
        self.assertEqual(actions[0]["reason"], "result_plan_version_mismatch")

    def test_action_result_without_version_is_pending(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        task["execution"]["actions"][0]["result"] = "done"
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"], [
                {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
                {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
            ])
        actions = contract["problems"][0]["actions"]
        self.assertEqual(actions[0]["reason"], "result_plan_version_missing")

    def test_action_result_without_version_blocks_even_without_replan(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        task["plan"]["approval_history"] = [{"approved_version": "sha256:" + "a" * 64}]
        task["execution"]["actions"][0]["result"] = "done"
        contract = check.check_step_contract(
            _Ctx(), task, task["plan"], [
                {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
                {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
                 "plan_version": "sha256:" + "b" * 64},
            ])
        actions = contract["problems"][0]["actions"]
        self.assertEqual(actions[0]["reason"], "result_plan_version_missing")

    def test_action_result_records_current_plan_version(self):
        task = _task_with_contract()
        task["plan"]["version"] = "sha256:" + "b" * 64
        decisions = [
            {"subject": "write", "choice": "done", "plan_version": "sha256:" + "b" * 64},
            {"subject": "approve-write", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "b" * 64},
            {"subject": "confirm", "choice": "yes", "source": "human:reviewer",
             "plan_version": "sha256:" + "b" * 64},
        ]
        contract = check.check_step_contract(_Ctx(), task, task["plan"], decisions)
        self.assertEqual(contract["problems"], [])
        check.apply_action_results(task, contract)
        self.assertEqual(task["execution"]["actions"][0]["result_plan_version"],
                         "sha256:" + "b" * 64)

    def test_project_file_must_exist(self):
        task = _task_with_contract()
        task["execution"]["verifications"][0] = {
            "id": "v1", "source": "existing_project", "consume_at": "check",
            "established_by": {"kind": "project"},
            "stored_in": {"kind": "project_file", "path": "missing.md", "verification_id": "v1"}}
        contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
        self.assertIn("stored_in {kind: project_file, path} not found",
                      contract["problems"][0]["verifications"][0]["reason"])

    def test_approval_and_check_reject_incomplete_verification_declarations(self):
        for field, replacement, reason in [
            ("stored_in", None, "missing stored_in"),
            ("stored_in", {"kind": "task_plan"}, "verification_id"),
            ("stored_in", {"kind": "task_plan", "verification_id": 42}, "verification_id"),
            ("consume_at", None, "consume_at"),
        ]:
            with self.subTest(field=field, replacement=replacement):
                task = _task_with_contract()
                declaration = task["execution"]["verifications"][0]
                if replacement is None:
                    declaration.pop(field)
                else:
                    declaration[field] = replacement
                approval = tasks.step_verification_problems(task["execution"], task["plan"])
                contract = check.check_step_contract(_Ctx(), task, task["plan"], DONE)
                self.assertTrue(approval, "批准必须拒绝无效的固定验证声明")
                self.assertIn("declared_verification_not_in_plan", _kinds(contract))
                self.assertEqual(contract["problems"][0]["verifications"], approval)
                self.assertIn(reason, approval[0]["reason"])
                self.assertIn(tasks.STEP_VERIFICATION_REBUILD, contract["exits"])

    def test_plain_task_has_no_gate(self):
        contract = check.check_step_contract(_Ctx(), {"id": "t"}, {}, [])
        self.assertEqual(contract["problems"], [])


class StepAlternativeConsumptionTest(unittest.TestCase):
    """上游合法略过时，动作的 `from: step` 输入必须接受定义声明的替代（P1-3）。

    推进侧 `_require_upstream_outputs` 已接受 `unused`/`replacement`；Check 若只认
    `satisfied` + 原产物，合法流程会在 Check 卡死。两侧必须用同一解析。
    """

    def _root(self, consumer="consume"):
        import json
        import tempfile

        root = Path(tempfile.mkdtemp())
        run_dir = root / ".wf" / "workflow-runs" / "r1"
        run_dir.mkdir(parents=True)
        doc = {
            "format_version": 1, "workflow_id": "probe", "content_version": 1,
            "purpose": "p", "applicability": "a", "inputs": {},
            "steps": [
                {"id": "a", "type": "task", "task_kind": "ordinary", "title": "a",
                 "inputs": [], "required": False,
                 "skip": {"condition": "c", "decision_point": "p",
                          "downstream": [{"consumer": consumer, "output": "out",
                                          "mode": "replacement",
                                          "replacement": {"from": "project",
                                                          "path": "alt.txt"}}]},
                 "human_points": [{"id": "p", "question": "略过？",
                                   "choices": ["yes", "no"]}],
                 "outputs": [{"id": "out", "kind": "delivery", "path": "a.md"}],
                 "actions": [], "verifications": [], "goal": "g", "acceptance": ["a"]},
                {"id": "b", "type": "task", "task_kind": "ordinary", "title": "b",
                 "inputs": [], "required": True, "skip": None, "human_points": [],
                 "outputs": [], "actions": [{"id": "consume", "text": "用上游产物",
                                             "inputs": [{"from": "step", "step": "a",
                                                         "output": "out"}],
                                             "outputs": [], "required": True,
                                             "skip": None, "human_points": []}],
                 "verifications": [], "goal": "g", "acceptance": ["a"]},
            ],
            "completion": ["done"],
        }
        body = json.dumps(doc, ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        import hashlib

        digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        run = {"id": "r1", "terminal": None, "inputs": {},
               "definition": {"digest": digest,
                              "snapshot_path": ".wf/workflow-runs/r1/definition.md"},
               "task_map": {"b": {"task_id": "t1"}},
               "step_results": {"a": {"kind": "skipped", "outputs": []}}}
        (root / ".wf" / "workflow-runs" / "r1.json").write_text(
            json.dumps(run), encoding="utf-8")
        contract = runs.step_contract(doc, doc["steps"][1], run_id="r1", run=run,
                                      workflow_id="wf-demo")
        task = {"id": "t1", "run_id": "r1", "plan": {"verifications": []},
                "execution": contract}
        task["execution"]["actions"][0]["result"] = "done"
        return root, task

    def test_replacement_allows_done_consumer(self):
        root, task = self._root()
        (root / "alt.txt").write_text("substitute\n", encoding="utf-8")
        contract = check.check_step_contract(_Ctx(str(root)), task, task["plan"], [])
        self.assertNotIn("action_dependencies", _kinds(contract))

    def test_missing_replacement_still_blocks(self):
        root, task = self._root()
        contract = check.check_step_contract(_Ctx(str(root)), task, task["plan"], [])
        self.assertIn("action_dependencies", _kinds(contract))

    def test_step_consumer_declaration_also_allows(self):
        """定义按下游步骤 id 声明替代时，Check 与推进使用同一候选集。"""
        root, task = self._root(consumer="b")
        (root / "alt.txt").write_text("substitute\n", encoding="utf-8")
        contract = check.check_step_contract(_Ctx(str(root)), task, task["plan"], [])
        self.assertNotIn("action_dependencies", _kinds(contract))



if __name__ == "__main__":
    unittest.main()
