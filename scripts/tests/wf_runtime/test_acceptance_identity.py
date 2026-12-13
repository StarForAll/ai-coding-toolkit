"""人签项 id 的可表示性与唯一性（2026-12-01 r1 审查 R1-02 / r2 审查 #12、#13）。

- 直接验收（空 `verification_ids`）与 manual 验证同 id 时，一条决定会同时满足两处：
  判据只有 `tasks.ambiguous_human_ids` 一处，批准期准入拒绝、Check 对遗留计划 fail-closed。
- 解析器保持纯结构：遗留规划的 replan/门禁仍要能读旧 PRD（r2 #02）。
- 合法 JSON 里的错误字段类型走结构化拒绝，不进内部异常（r2 #12）。
- 多词 id 必须能被决定覆盖（r2 #13）：`subject_mentions` 按分隔符边界做整段匹配。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, cli, decisions, lock, records, tasks  # noqa: E402

PLAN_VERSION = "sha256:" + "a" * 64
CONTENT = "sha256:" + "b" * 64

MANUAL = {"id": "export", "invocation": {"kind": "manual", "criterion": "核对 CSV 金额"},
          "consume_at": "check"}
ARGV = {"id": "run", "invocation": {"kind": "argv", "argv": ["true"]}, "consume_at": "check"}
DIRECT = {"id": "export", "statement": "实测下载权限", "verification_ids": []}
NORMAL = {"id": "a1", "statement": "导出可用", "verification_ids": ["run"]}


def _plan(verifications, acceptance):
    return {"schema_version": 1, "touch_paths": ["src/export.py"], "version": PLAN_VERSION,
            "verifications": verifications, "acceptance": acceptance}


def _decision(subject="export"):
    return {"source": "human:reviewer", "at": "2026-12-01T00:00:00Z", "subject": subject,
            "object_digest": PLAN_VERSION, "choice": "passed", "reason": "只核对了 CSV 金额",
            "plan_version": PLAN_VERSION, "content_digest": CONTENT}


def _prd(plan):
    return ("# t\n\n<!-- wf-plan:v1 -->\n```json\n" + json.dumps(plan) + "\n```\n")


class AmbiguousPlanShapeTest(unittest.TestCase):
    def test_legacy_plan_still_parses_so_replan_and_gate_work(self):
        # r2 #02：解析器不能把新准入判据带进来，否则遗留规划的 task-replan/门禁先报模板损坏。
        block, errors = tasks.parse_plan_block(_prd(_plan([MANUAL], [DIRECT])))
        self.assertEqual(errors, [])
        self.assertEqual(block["acceptance"][0]["id"], "export")

    def test_ambiguity_is_detected(self):
        self.assertEqual(tasks.ambiguous_human_ids(_plan([MANUAL], [DIRECT])), ["export"])
        self.assertEqual(tasks.ambiguous_human_ids(_plan([ARGV], [NORMAL])), [])

    def _draft_problems(self, plan, execution=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / ".wf/tasks/t1"
            task_dir.mkdir(parents=True)
            (task_dir / "prd.md").write_text(_prd(plan), encoding="utf-8")
            record = {"id": "t1", "title": "t", "status": "not_started", "phase": "plan",
                      "plan": {}, "reviews": {}}
            if execution is not None:
                record["execution"] = execution
            (task_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")
            ctx = mock.Mock()
            ctx.root = str(root)
            ctx.inputs.return_value = {}
            args = mock.Mock()
            args.value.side_effect = lambda name: {"--task": "t1"}.get(name)
            args.flag.side_effect = lambda name: name == "--draft"
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.cmd_task_approve(ctx, args)
            self.assertEqual(caught.exception.code, "WF_TEMPLATE_INCOMPLETE")
            self._last_exception = caught.exception
            return caught.exception.facts["problems"]

    def _draft_exception(self, plan, execution=None):
        self._draft_problems(plan, execution)
        return self._last_exception

    def test_approval_draft_reports_ambiguity_before_human_answers(self):
        problems = self._draft_problems(_plan([MANUAL], [DIRECT]))
        self.assertTrue(any(item.get("ambiguous_human_ids") == ["export"] for item in problems), problems)
        # 冲突 id 由 PRD 持有：修复清单必须指向"只改 PRD、保留实例"，不能引去重做实例
        draft = self._draft_exception(_plan([MANUAL], [DIRECT]))
        repairs = draft.facts.get("repairs") or []
        entry = next(item for item in repairs if "plan.acceptance" in item["where"])
        self.assertIn("只改 PRD", entry["fix"])
        self.assertNotIn("重新 prepare", entry["fix"])

    def test_approval_draft_reports_overlapping_ids(self):
        # r3 #22：异名包含同样是一份决定覆盖两项，准入必须按同一关系拒绝。
        plan = _plan([dict(MANUAL, id="regional csv totals")], [dict(DIRECT, id="csv totals")])
        self.assertEqual(tasks.ambiguous_human_ids(plan), ["csv totals", "regional csv totals"])
        problems = self._draft_problems(plan)
        self.assertTrue(any(item.get("ambiguous_human_ids") == ["csv totals", "regional csv totals"]
                            for item in problems), problems)

    def test_non_overlapping_ids_still_pass(self):
        plan = _plan([dict(MANUAL, id="api")], [dict(DIRECT, id="api-docs")])
        self.assertEqual(tasks.ambiguous_human_ids(plan), [])

    def test_step_human_point_overlap_is_rejected_at_approval(self):
        # r4 #25 证据 B：plan 的 manual id 与步骤人判点 id 重叠时，准入必须拒绝（执行契约在批准时已在记录里）。
        plan = _plan([dict(MANUAL, id="csv review")], [dict(DIRECT, id="permission")])
        execution = {"human_points": [{"id": "review", "question": "发布？",
                                       "choices": ["passed", "failed"]}]}
        self.assertEqual(tasks.ambiguous_human_ids(plan, execution), ["csv review", "review"])
        problems = self._draft_problems(plan, execution)
        self.assertTrue(any(item.get("ambiguous_human_ids") == ["csv review", "review"]
                            for item in problems), problems)

    def test_bad_invocation_shape_is_structured_not_internal(self):
        # r2 #12：`invocation: "manual"` 是合法 JSON、错误形状；必须返回字段问题而不是 AttributeError。
        bad = _plan([{"id": "totals", "invocation": "manual", "consume_at": "check"}], [])
        errors = tasks.validate_plan_block(bad)
        self.assertTrue(any("invocation kind must be argv|manual" in item for item in errors), errors)
        self.assertEqual(tasks.ambiguous_human_ids(bad), [])

    def test_input_refs_must_be_object_references(self):
        """2026-12-13 dogfood 0.0.73：裸字符串 input_refs 会被消费者静默忽略，必须在批准时拒。"""
        bad = _plan([{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                      "input_refs": ["expenses.py"], "consume_at": "check"}], [])
        errors = tasks.validate_plan_block(bad)
        self.assertTrue(any("input_refs entries must be objects" in item for item in errors), errors)
        acc = [{"id": "a1", "statement": "ok", "verification_ids": ["v1"]}]
        good = _plan([{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                       "input_refs": [{"from": "project", "path": "expenses.py"}],
                       "consume_at": "check"}], acc)
        self.assertEqual(tasks.validate_plan_block(good), [])
        unknown = _plan([{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                          "input_refs": [{"from": "nope", "path": "x"}], "consume_at": "check"}], acc)
        self.assertTrue(any("input_refs from must be one of" in item
                            for item in tasks.validate_plan_block(unknown)))


class MultiTokenIdTest(unittest.TestCase):
    def test_subject_matches_phrase_id(self):
        self.assertTrue(decisions.subject_mentions("csv totals", "csv totals"))
        self.assertTrue(decisions.subject_mentions(["csv totals"], "csv totals"))
        self.assertTrue(decisions.subject_mentions("rework 2026-abc", "2026-abc"))

    def test_whole_word_boundary_kept(self):
        self.assertFalse(decisions.subject_mentions("api-docs", "api"))
        self.assertFalse(decisions.subject_mentions("a10", "a1"))

    def test_manual_decision_for_phrase_id_passes(self):
        verification = {"id": "csv totals", "invocation": {"kind": "manual", "criterion": "金额"},
                        "consume_at": "check"}
        plan = _plan([verification], [])
        from types import SimpleNamespace

        entry = check._manual_command(SimpleNamespace(root="/tmp"), verification,
                                      [_decision("csv totals")], "anchor",
                                      plan, PLAN_VERSION, CONTENT)
        self.assertEqual(entry["status"], "passed")


class LegacyPlanRecoveryTest(unittest.TestCase):
    """r2 #02：遗留规划要能走到 Check 守卫，再按出口回 Plan 改 id。"""

    def test_approved_legacy_plan_reaches_the_check_guard(self):
        import json
        import tempfile
        from pathlib import Path

        from wflib import fingerprint, gates

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / ".wf/tasks/T"
            task_dir.mkdir(parents=True)
            plan_block = _plan([MANUAL], [DIRECT])
            (task_dir / "prd.md").write_text(_prd(plan_block), encoding="utf-8")
            task = {"id": "T", "title": "t", "status": "in_progress", "phase": "execute",
                    "kind": "ordinary", "paused": False, "suspended": False}
            (task_dir / "task.json").write_text(json.dumps(task), encoding="utf-8")
            block, errors = tasks.parse_plan_block((task_dir / "prd.md").read_text(encoding="utf-8"))
            self.assertEqual(errors, [])
            version = tasks.compute_plan_version(root, task, block, "light", [], False)
            task["plan"] = {
                "version": version, "approved_version": version,
                "approval": {"choice": "approve"}, "complexity": "light",
                "complexity_reasons": [], "tdd": False,
                "touch_paths": block["touch_paths"],
                "acceptance_digest": fingerprint.acceptance_digest(block["acceptance"]),
                "acceptance": block["acceptance"], "verifications": block["verifications"],
            }
            ctx = SimpleNamespace(root=str(root))
            satisfied, code, facts = gates.verify_step(ctx, task, "task.plan-approved")
            self.assertTrue(satisfied, (code, facts))
            state = {"anchor": "anchor", "decisions": [_decision()], "started": "2026-12-01T00:00:00Z"}
            with self.assertRaises(check.CheckError) as caught:
                check.run_check_execute(ctx, task, state)
            self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")

    def test_replan_accepts_legacy_ambiguous_plan(self):
        # r2 #02 的首选恢复步骤：task-replan 只核当前 PRD 可解析与决定绑定，不被准入判据拦回。
        import json
        import tempfile
        from contextlib import nullcontext
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / ".wf/tasks/T"
            task_dir.mkdir(parents=True)
            plan_block = _plan([MANUAL], [DIRECT])
            (task_dir / "prd.md").write_text(_prd(plan_block), encoding="utf-8")
            task = {"id": "T", "title": "t", "status": "in_progress", "phase": "execute",
                    "kind": "ordinary",
                    "plan": {"approval": {"choice": "approve"}, "version": "v"}}
            (task_dir / "task.json").write_text(json.dumps(task), encoding="utf-8")
            ctx = SimpleNamespace(root=str(root), key=lambda: "S")
            decision = {"source": "human:reviewer", "at": "2026-12-01T00:00:00Z",
                        "subject": "replan T", "choice": "replan",
                        "object_digest": tasks.prd_digest(root, task)}
            args = cli.Args(["--task", "T", "--decision", "d.json"])
            with patch.object(cli, "_load_decision", return_value=[decision]), \
                    patch.object(lock, "acquire", lambda *a, **k: nullcontext()), \
                    patch.object(tasks, "write_scope"), \
                    patch.object(tasks, "require_held_for", return_value=({}, {})), \
                    patch.object(tasks, "task_dir", return_value=str(task_dir)), \
                    patch.object(records, "load_json", return_value=task), \
                    patch.object(tasks, "_start_task_action", lambda *a, **k: (task, {})), \
                    patch.object(tasks, "_finish_task_action", lambda *a, **k: task):
                result = tasks.cmd_task_replan(ctx, args)
            self.assertEqual(result["code"], "WF_OK")
            self.assertEqual(result["next"], "重新批准规划（task-approve）后 task-start 再入 Execute")


class LegacyPlanCheckGuardTest(unittest.TestCase):
    def test_execute_refuses_legacy_ambiguous_plan(self):
        task = {"id": "T", "plan": _plan([MANUAL], [DIRECT])}
        state = {"anchor": "anchor", "decisions": [_decision()], "started": "2026-12-01T00:00:00Z"}
        with self.assertRaises(check.CheckError) as caught:
            check.run_check_execute(None, task, state)
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(caught.exception.facts["ids"], ["export"])
        self.assertTrue(any("task-replan" in item for item in caught.exception.facts["exits"]))

    def test_acceptance_results_do_not_consume_ambiguous_decision(self):
        task = {"id": "T", "plan": _plan([MANUAL], [DIRECT])}
        result = check._acceptance_results(None, task, [], [_decision()], "anchor", CONTENT)[0]
        self.assertEqual(result["conclusion"], "pending")
        self.assertIsNone(result["decision"])
        self.assertEqual(result["ambiguous_decision"]["id"], "export")

    def test_normal_direct_acceptance_still_passes(self):
        plan = _plan([], [{"id": "export", "statement": "实测下载权限", "verification_ids": []}])
        task = {"id": "T", "plan": plan}
        result = check._acceptance_results(None, task, [], [_decision()], "anchor", CONTENT)[0]
        self.assertEqual(result["conclusion"], "passed")

    def test_one_decision_matching_two_objects_binds_neither(self):
        # r4 #25 证据 A：subject 同时提到两个互不包含的 id 时，不能给任一方作证据。
        plan = _plan([dict(MANUAL, id="regional csv totals")],
                     [dict(DIRECT, id="totals sign-off")])
        task = {"id": "T", "plan": plan}
        decision = dict(_decision("regional csv totals sign-off"))
        state = {"anchor": "anchor", "decisions": [decision], "started": "2026-12-01T00:00:00Z"}
        from unittest.mock import patch
        with patch.object(check, "_task_dir", return_value="/nonexistent/wf-r4-memory"):
            commands = check.run_check_execute(None, task, state)
        self.assertEqual(commands[0]["status"], "not_run")
        self.assertEqual(commands[0]["ambiguous_decision"]["targets"],
                         ["regional csv totals", "totals sign-off"])
        result = check._acceptance_results(None, task, commands, [decision], "anchor", CONTENT)[0]
        self.assertEqual(result["conclusion"], "pending")
        self.assertEqual(result["ambiguous_decision"]["targets"],
                         ["regional csv totals", "totals sign-off"])

    def test_split_decisions_pass(self):
        plan = _plan([dict(MANUAL, id="regional csv totals")],
                     [dict(DIRECT, id="totals sign-off")])
        task = {"id": "T", "plan": plan}
        decisions = [_decision("regional csv totals"), _decision("totals sign-off")]
        state = {"anchor": "anchor", "decisions": decisions, "started": "2026-12-01T00:00:00Z"}
        from unittest.mock import patch
        with patch.object(check, "_task_dir", return_value="/nonexistent/wf-r4-memory"):
            commands = check.run_check_execute(None, task, state)
        result = check._acceptance_results(None, task, commands, decisions, "anchor", CONTENT)[0]
        self.assertEqual(commands[0]["status"], "passed")
        self.assertEqual(result["conclusion"], "passed")


class DefinitionOverlapTest(unittest.TestCase):
    """r5 #26：定义内的动作/人判点同名必须在定义入口拦下，出口按字段归属分档。"""

    def _doc(self):
        # 与 `test_definition_template_shape.minimal_doc` 同形（内联避免测试间的导入路径依赖）。
        return {
            "format_version": 1, "workflow_id": "w", "content_version": 1,
            "purpose": "p", "applicability": "a", "inputs": {},
            "steps": [{
                "type": "task", "id": "s1", "title": "t", "task_kind": "ordinary", "goal": "g",
                "acceptance": [{"id": "a1", "statement": "x", "verification_ids": ["v1"]}],
                "verifications": [{
                    "id": "v1", "source": "current_plan", "consume_at": "check",
                    "established_by": {"kind": "current_task"},
                    "stored_in": {"kind": "task_plan", "verification_id": "v1"}}],
                "human_points": [{"id": "confirm", "question": "是否接受交付？"}],
                "actions": [{"id": "confirm", "text": "核对导出记录", "required": True,
                             "skip": None, "human_points": []}],
            }],
            "completion": ["s1"],
        }

    def test_definition_validation_rejects_overlap(self):
        from wflib import runs

        problems = runs.validate_definition(self._doc(), workflow_id="w")
        self.assertTrue(any(item.get("ids") == ["confirm"] for item in problems), problems)

    def test_definition_owned_conflict_gets_definition_exit(self):
        from wflib import runs

        doc = self._doc()
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        task = {"id": "T", "title": "demo", "execution": execution}
        plan = _plan([dict(ARGV, id="v1")], [dict(NORMAL, id="a1", verification_ids=["v1"])])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / ".wf/tasks/t1"
            task_dir.mkdir(parents=True)
            (task_dir / "prd.md").write_text(_prd(plan), encoding="utf-8")
            (task_dir / "task.json").write_text(json.dumps(dict(task, id="t1")), encoding="utf-8")
            ctx = mock.Mock()
            ctx.root = str(root)
            ctx.inputs.return_value = {}
            args = mock.Mock()
            args.value.side_effect = lambda name: {"--task": "t1"}.get(name)
            args.flag.side_effect = lambda name: name == "--draft"
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.cmd_task_approve(ctx, args)
        self.assertEqual(caught.exception.code, "WF_TEMPLATE_INCOMPLETE")
        facts = caught.exception.facts
        self.assertTrue(facts["problems"][0]["definition_owned"])
        self.assertIn("工作流定义", caught.exception.next)
        self.assertNotIn("先修 PRD", caught.exception.next)

    def test_definition_conflict_guard_names_run_terminate(self):
        from wflib import runs

        doc = self._doc()
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        task = {"id": "T", "plan": _plan([dict(ARGV, id="v1")],
                                         [dict(NORMAL, id="a1", verification_ids=["v1"])]),
                "execution": execution}
        state = {"anchor": "anchor", "decisions": [], "started": "2026-12-01T00:00:00Z"}
        with self.assertRaises(check.CheckError) as caught:
            check.run_check_execute(None, task, state)
        self.assertTrue(caught.exception.facts["pairs"][0]["definition_owned"])
        self.assertIn("run terminate", caught.exception.facts["exits"][0])


    def test_definition_acceptance_overlap_rejected(self):
        # r6 #26 证据 A：步骤直接验收 id 与动作/人判点同属一个对象集合。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["human_points"][0]["id"] = "release-ok"
        doc["steps"][0]["actions"][0]["id"] = "confirm"
        doc["steps"][0]["acceptance"] = [{"id": "confirm", "statement": "人验导出权限",
                                          "verification_ids": []}]
        problems = runs.validate_definition(doc, workflow_id="w")
        self.assertTrue(any(item.get("ids") == ["confirm"] for item in problems), problems)

    def test_landing_id_must_be_string(self):
        # r10 #34：落点 id 是 plan 侧唯一引用，数值等坏形状在定义入口拒绝。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["human_points"] = []
        doc["steps"][0]["actions"] = []
        doc["steps"][0]["verifications"][0]["stored_in"]["verification_id"] = 17
        problems = runs.validate_definition(doc, workflow_id="w")
        self.assertTrue(any(item.get("reason") == "stored_in.verification_id must be a non-empty string"
                            for item in problems), problems)
        doc["steps"][0]["verifications"][0]["stored_in"]["verification_id"] = "17"
        self.assertEqual(runs.validate_definition(doc, workflow_id="w"), [])

    def test_action_human_points_must_be_array(self):
        # r6 #28 / r7 #28：坏形状走结构化拒绝，且检查发生在第一个消费点之前。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["actions"][0]["human_points"] = 7
        problems = runs.validate_definition(doc, workflow_id="w")
        self.assertTrue(any(item.get("reason") == "human_points must be an array"
                            and item.get("location") == "steps[0].actions.human_points"
                            for item in problems), problems)

    def test_step_field_shapes_rejected_before_consumers(self):
        # r7 #28：acceptance/actions/human_points 的坏形状都要字段级拒绝，不抛 TypeError。
        from wflib import runs

        for field in ("acceptance", "actions", "human_points"):
            doc = self._doc()
            doc["steps"][0][field] = 7
            problems = runs.validate_definition(doc, workflow_id="w")
            self.assertTrue(any(item.get("location") == f"steps[0].{field}"
                                and item.get("reason") == f"{field} must be an array"
                                for item in problems), (field, problems))

    def test_normal_check_reports_definition_conflict_before_actions(self):
        # r6 #26 证据 C：正常 task-check 的首个阻断必须是冲突处置，而不是 pending action。
        from contextlib import nullcontext
        from unittest.mock import patch

        from wflib import gates, runs

        doc = self._doc()
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        plan = _plan([dict(ARGV, id="v1")], [dict(NORMAL, id="a1", verification_ids=["v1"])])
        task = {"id": "T", "kind": "ordinary", "status": "in_progress", "phase": "execute",
                "plan": plan, "execution": execution, "entry_snapshot": {"touch_paths": []}}
        ctx = SimpleNamespace(root=".", rule_version=lambda: "v", debug_threshold=lambda: 4)
        decision = dict(_decision("confirm"), choice="confirmed")
        with patch.object(tasks, "write_scope"), \
                patch.object(tasks, "require_held_for", return_value=({}, {})), \
                patch.object(lock, "acquire", lambda *a, **k: nullcontext()), \
                patch.object(tasks, "_require_task_dir", return_value="."), \
                patch.object(records, "load_json", return_value=task), \
                patch.object(cli, "_load_decision", return_value=[decision]):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.cmd_task_check(ctx, cli.Args(["--task", "T", "--decision", "d.json"]))
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertEqual(caught.exception.facts["ids"], ["confirm"])
        self.assertIn("run terminate", caught.exception.facts["exits"][0])

    def test_creation_entries_do_not_consume_invalid_definition(self):
        # r8 #28：创建草稿/正式创建在定义校验不通过时不再枚举坏定义，不得退出内部错误。
        from unittest.mock import patch

        from wflib import runs

        doc = self._doc()
        doc["steps"] = 7
        creation = {"definition_id": "w", "definition_digest": "sha256:" + "a" * 64,
                    "inputs": {}, "steps": {"s1": "applicable"}}
        ctx = SimpleNamespace(root=".", session=lambda: {"provider": "wf", "source": "auto"},
                              key=lambda: "key", platforms=lambda: [])
        with patch.object(runs, "load_definition",
                          return_value=(doc, [], "text", ".wf/user-workflows/w.md")):
            draft = runs.create(ctx, cli.Args(["--id", "w", "--creation-draft"]))
        self.assertEqual(draft["code"], "WF_OK")
        self.assertFalse(draft["facts"]["validation"]["ok"])
        self.assertTrue(any(item.get("location") == "steps"
                            for item in draft["facts"]["validation"]["problems"]))
        with patch.object(runs, "load_definition",
                          return_value=(doc, [], "text", ".wf/user-workflows/w.md")), \
                patch.object(runs, "_creation_file", return_value=creation):
            with self.assertRaises(runs.DefinitionError) as caught:
                runs.create(ctx, cli.Args(["--creation", "creation.json"]))
        self.assertEqual(caught.exception.code, "WF_DEFINITION_INVALID")
        self.assertTrue(any(item.get("location") == "steps"
                            for item in caught.exception.facts["problems"]))

    def _draft_result(self, plan, execution):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            task_dir = root / ".wf/tasks/t1"
            task_dir.mkdir(parents=True)
            (task_dir / "prd.md").write_text(_prd(plan), encoding="utf-8")
            (task_dir / "task.json").write_text(json.dumps({
                "id": "t1", "title": "t", "status": "not_started", "phase": "plan",
                "plan": {}, "reviews": {}, "execution": execution}), encoding="utf-8")
            ctx = mock.Mock()
            ctx.root = str(root)
            ctx.inputs.return_value = {}
            args = mock.Mock()
            args.value.side_effect = lambda name: {"--task": "t1"}.get(name)
            args.flag.side_effect = lambda name: name == "--draft"
            try:
                result = tasks.cmd_task_approve(ctx, args)
            except tasks.TaskError as exc:
                return "error", exc.facts
            return "ok", result

    def test_same_id_from_plan_and_definition_is_mixed(self):
        # r7 #26 证据 A：同名但一处来自 PRD、一处来自定义 → 混合归属，只改 PRD 即可。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["human_points"][0]["id"] = "release-ok"
        doc["steps"][0]["actions"] = []
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        plan = _plan([dict(ARGV, id="v1")], [dict(NORMAL, id="a1", verification_ids=["v1"])])
        plan["verifications"].append(dict(MANUAL, id="release-ok"))
        state, facts = self._draft_result(plan, execution)
        self.assertEqual(state, "error")
        problem = facts["problems"][0]
        self.assertTrue(problem["pairs"][0]["mixed"])
        self.assertFalse(problem["definition_owned"])
        self.assertIn("改 PRD 一侧", " ".join(problem["exits"]))

    def test_fixed_acceptance_conflict_is_definition_owned(self):
        # r7 #26 证据 B：定义直接验收与动作同名 → 双方都来自定义，改 PRD 会违反镜像。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["human_points"][0]["id"] = "release-ok"
        doc["steps"][0]["acceptance"] = [{"id": "delivery confirm", "statement": "人验权限",
                                          "verification_ids": []}]
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        plan = _plan([dict(ARGV, id="v1")], [dict(DIRECT, id="delivery confirm")])
        state, facts = self._draft_result(plan, execution)
        self.assertEqual(state, "error")
        problem = facts["problems"][0]
        self.assertTrue(problem["pairs"][0]["definition_owned"])
        self.assertIn("run terminate", " ".join(problem["exits"]))

    def test_mixed_ownership_allows_prd_only_fix(self):
        # r6 #26 证据 B：固定人判点 + PRD 自增 manual 的冲突是混合归属，只改 PRD 即可。
        from wflib import runs

        doc = self._doc()
        doc["steps"][0]["human_points"][0]["id"] = "release-ok"
        doc["steps"][0]["actions"] = []
        execution = runs.step_contract(doc, doc["steps"][0], run_id="r",
                                       run={"definition": {"digest": CONTENT}}, workflow_id="w")
        plan = _plan([dict(ARGV, id="v1")], [dict(NORMAL, id="a1", verification_ids=["v1"])])
        plan["verifications"].append(dict(MANUAL, id="csv release-ok"))
        state, facts = self._draft_result(plan, execution)
        self.assertEqual(state, "error")
        problem = facts["problems"][0]
        self.assertFalse(problem["definition_owned"])
        self.assertIn("改 PRD 一侧", " ".join(problem["exits"]))
        plan["verifications"][-1]["id"] = "csv-release-check"
        self.assertEqual(self._draft_result(plan, execution)[0], "ok")


class BindingMatrixTest(unittest.TestCase):
    """人签绑定判据族的系统枚举（r5-zcode #S1 建议）：对象来源 × 匹配语义 × 消费点。"""

    def test_object_set_sources(self):
        plan = _plan([dict(MANUAL, id="m1")], [dict(DIRECT, id="d1")])
        execution = {"human_points": [{"id": "h1"}],
                     "actions": [{"id": "act1", "human_points": [{"id": "h2"}]}]}
        self.assertEqual(tasks.human_object_ids(plan, execution),
                         ["act1", "d1", "h1", "h2", "m1"])

    def test_object_set_sources_include_step_acceptance(self):
        # r7-zcode §4 建议：把「id 来源清单」纳入矩阵——步骤直接验收是第六个来源。
        plan = _plan([dict(MANUAL, id="m1")],
                     [dict(DIRECT, id="d1"),
                      {"id": "sa1", "statement": "x", "verification_ids": []}])
        execution = {
            "step": {"acceptance": [{"id": "sa1", "statement": "x", "verification_ids": []}]},
            "human_points": [{"id": "h1"}],
            "actions": [{"id": "act1", "human_points": [{"id": "h2"}]}],
            "verifications": [{"id": "v1", "stored_in": {"kind": "task_plan",
                                                         "verification_id": "pv1"}}],
        }
        self.assertEqual(tasks.human_object_ids(plan, execution),
                         ["act1", "d1", "h1", "h2", "m1", "sa1"])
        self.assertEqual(tasks.definition_verification_ids(execution), ["pv1"])

    def test_binding_matrix(self):
        ids = ["api", "api-docs", "regional csv totals", "totals sign-off"]
        cases = [
            ("api", "api", True),
            ("api-docs", "api", False),
            ("regional csv totals", "regional csv totals", True),
            ("regional csv totals sign-off", "regional csv totals", False),
            (["regional csv totals"], "regional csv totals", True),
            (["regional csv totals", "totals sign-off"], "regional csv totals", False),
        ]
        for subject, target, expected in cases:
            self.assertEqual(check._decision_binds({"subject": subject}, target, ids),
                             expected, (subject, target))

    def test_step_point_consumer_requires_single_target(self):
        # 消费点：步骤人判点。plan 的 manual 与步骤点重叠时，同 subject 的决定不给任何一方作证据。
        plan = _plan([dict(MANUAL, id="csv review")], [])
        execution = {"step": {"step_id": "s1", "workflow_id": "w",
                              "definition_digest": CONTENT},
                     "human_points": [{"id": "review", "question": "发布？",
                                       "choices": ["passed"]}],
                     "actions": []}
        task = {"id": "T", "plan": plan, "execution": execution}
        decision = dict(_decision("csv review"), choice="passed")
        contract = check.check_step_contract(None, task, plan, [decision])
        kinds = [item["kind"] for item in contract["problems"]]
        self.assertIn("missing_human_points", kinds)
        point = contract["problems"][kinds.index("missing_human_points")]["points"][0]
        self.assertEqual(point["reason"], "decision matches multiple objects")


if __name__ == "__main__":
    unittest.main()
