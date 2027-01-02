"""验证输入声明与终态判定的单一权威（2026-12-13 P01/P02 的机制回归）。

两个问题族：

1. **声明解析**：`check.resolve_input_ref` 是唯一实现——批准期（`input_ref_problems`）、
   Check 锚点（`verification_input_paths`）与执行就绪（`declared_input_problems`）三处
   必须给出同一语义。此前锚点用 `paths.normalize` 静默跳过绝对路径、执行期用
   `os.path.join` 真读，于是"批准并执行、却不进锚点"。
2. **终态四态**：`tasks.settlement_facts` 是唯一实现（在途/终态已落且记录组入库/
   终态已落而记录组待提交/记录不可核实）。`runs.advance` 与 `protocol.next_for_run`
   都读它。

区分力：把 `resolve_input_ref` 对绝对路径改回"静默跳过"，`InputRefResolutionTest` 即红；
把 `settlement_facts` 对 `pending_record` 的判断去掉，`SettlementFactsTest` 与
`NextForRunTest` 即红。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check as check_mod  # noqa: E402
from wflib import protocol as protocol_mod  # noqa: E402
from wflib import runs as runs_mod  # noqa: E402
from wflib import tasks as tasks_mod  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


def _task(verifications, run_id=None):
    return {"id": "t1", "run_id": run_id,
            "plan": {"version": "v1", "acceptance_digest": "sha256:" + "a" * 64,
                     "verifications": verifications},
            "entry_snapshot": {"touch_paths": []}, "curation": []}


def _verification(refs, vid="v1"):
    return {"id": vid, "invocation": {"kind": "argv", "argv": ["true"]},
            "cwd": ".", "input_refs": refs, "required": True, "consume_at": "check"}


class InputRefResolutionTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_x.py").write_text("x\n", encoding="utf-8")
        self.ctx = _Ctx(self.root)

    def test_project_relative_path_resolves_to_a_local_input(self):
        entry = check_mod.resolve_input_ref({"from": "project", "path": "tests/test_x.py"},
                                            instance=False)
        self.assertIsNone(entry["problem"])
        self.assertTrue(entry["local"])
        self.assertEqual(entry["path"], "tests/test_x.py")

    def test_absolute_path_is_a_problem_not_a_silent_skip(self):
        absolute = str(self.root / "tests" / "test_x.py")
        entry = check_mod.resolve_input_ref({"from": "project", "path": absolute},
                                            instance=False)
        self.assertIsNotNone(entry["problem"])
        self.assertEqual(entry["problem"]["code"], "WF_PATH_INVALID")
        self.assertFalse(entry["local"])
        # 生产端（批准期）与消费端（就绪核对）读到同一判据
        problems = check_mod.input_ref_problems([_verification([{"from": "project",
                                                                 "path": absolute}])],
                                                instance=False)
        self.assertEqual([item["code"] for item in problems], ["WF_PATH_INVALID"])
        task = _task([_verification([{"from": "project", "path": absolute}])])
        reported = check_mod.declared_input_problems(self.ctx, task["plan"]["verifications"][0],
                                                    task)
        self.assertTrue(any("not a project-relative path" in item["reason"]
                            for item in reported), reported)
        # 锚点只收解析成立的路径（绝对路径不是"另一份身份"，而是不成立）
        self.assertEqual(check_mod.verification_input_paths(self.ctx, task), [])

    def test_escaping_and_empty_paths_are_rejected(self):
        for raw in ("../outside.txt", "~/x", "", "  "):
            entry = check_mod.resolve_input_ref({"from": "project", "path": raw},
                                                instance=False)
            self.assertIsNotNone(entry["problem"], raw)

    def test_instance_only_sources_need_instance_context(self):
        for ref in ({"from": "input", "name": "spec_path"},
                    {"from": "step", "step": "s1", "output": "out"},
                    {"from": "action", "action": "a1", "output": "out"}):
            entry = check_mod.resolve_input_ref(ref, instance=False)
            self.assertIsNotNone(entry["problem"], ref)
            self.assertEqual(entry["problem"]["code"], "WF_USAGE_INVALID")
        # 没有实例上下文（记录/快照读不出来）时只核形状：不猜来源，也不冒充锚点。
        for ref in ({"from": "step", "step": "s1", "output": "out"},
                    {"from": "action", "action": "a1", "output": "out"}):
            entry = check_mod.resolve_input_ref(ref, instance=True)
            self.assertIsNone(entry["problem"], ref)
            self.assertFalse(entry["local"])

    def test_secret_ref_is_never_read(self):
        entry = check_mod.resolve_input_ref({"from": "secret_ref", "provider": "env",
                                             "name": "TOKEN"}, instance=False)
        self.assertIsNone(entry["problem"])
        self.assertFalse(entry["local"])
        self.assertIsNone(entry["path"])
        task = _task([_verification([{"from": "secret_ref", "provider": "env",
                                      "name": "TOKEN"}])])
        self.assertEqual(check_mod.verification_input_paths(self.ctx, task), [])

    def test_secret_value_is_not_in_the_input_digest(self):
        task = _task([_verification([{"from": "secret_ref", "provider": "env",
                                      "name": "TOKEN"}])])
        first = check_mod.verification_inputs_digest(self.ctx, task)
        with mock.patch.dict("os.environ", {"TOKEN": "different-value"}):
            second = check_mod.verification_inputs_digest(self.ctx, task)
        self.assertEqual(first, second)


def _sources(root, *, steps, step_results, actions=None, current_step="s2"):
    """构造 `resolve_input_ref` 的来源上下文（与 `_ref_source_context` 同形）。"""
    return {"ctx": _Ctx(root), "task": {"id": "t1", "run_id": "r1"},
            "run": {"id": "r1"}, "doc": {"steps": steps},
            "current_step": current_step, "step_results": step_results,
            "instance_inputs": {}, "actions": list(actions or []),
            "consumer_ids": ["v1", "v1"]}


TWO_STEPS = [{"id": "s1", "outputs": [{"id": "cases", "kind": "delivery",
                                       "path": "tests/test_x.py", "required": True}],
              "actions": [{"id": "notes",
                           "outputs": [{"id": "note", "kind": "delivery",
                                        "path": "notes/impl.md"}]}]},
             {"id": "s2", "outputs": []}]


class ArtifactSourceResolutionTest(unittest.TestCase):
    """`from: step` / `from: action` 的声明面与真实结果（2026-12-13 F01/F02 的机制回归）。

    区分力：把 `_resolve_step_ref` 换成"只返回形状"（旧行为），本类三条失败；把
    `_resolve_action_ref` 的 done 分支去掉，`test_action_output_resolves_to_a_local_input` 失败。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_x.py").write_text("x\n", encoding="utf-8")
        (self.root / "notes").mkdir()
        (self.root / "notes" / "impl.md").write_text("# 说明\n", encoding="utf-8")
        self.satisfied = {"s1": {"kind": "satisfied", "task_id": "t0",
                                 "outputs": [{"id": "cases", "kind": "delivery",
                                              "path": "tests/test_x.py", "resolved": True,
                                              "exists": True}]}}

    def test_step_output_resolves_to_a_local_input(self):
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied)
        entry = check_mod.resolve_input_ref({"from": "step", "step": "s1", "output": "cases"},
                                            instance=True, sources=sources)
        self.assertIsNone(entry["problem"], entry)
        self.assertTrue(entry["local"])
        self.assertEqual(entry["path"], "tests/test_x.py")

    def test_unknown_step_is_a_problem(self):
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied)
        entry = check_mod.resolve_input_ref({"from": "step", "step": "s0", "output": "cases"},
                                            instance=True, sources=sources)
        self.assertEqual(entry["problem"]["code"], "WF_USAGE_INVALID")
        self.assertIn("does not declare", entry["problem"]["reason"])

    def test_self_reference_and_later_step_are_problems(self):
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied)
        for step in ("s2",):
            entry = check_mod.resolve_input_ref({"from": "step", "step": step,
                                                 "output": "cases"},
                                                instance=True, sources=sources)
            self.assertEqual(entry["problem"]["code"], "WF_USAGE_INVALID")
        # 反向顺序：当前步骤是 s1 时引用 s2 的产物 → 后续步骤，不成立
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied,
                           current_step="s1")
        entry = check_mod.resolve_input_ref({"from": "step", "step": "s2", "output": "x"},
                                            instance=True, sources=sources)
        self.assertEqual(entry["problem"]["code"], "WF_USAGE_INVALID")

    def test_undeclared_output_is_a_problem(self):
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied)
        entry = check_mod.resolve_input_ref({"from": "step", "step": "s1", "output": "nope"},
                                            instance=True, sources=sources)
        self.assertEqual(entry["problem"]["code"], "WF_USAGE_INVALID")
        self.assertIn("does not declare output", entry["problem"]["reason"])

    def test_action_output_resolves_to_a_local_input(self):
        actions = [{"id": "notes", "result": "done",
                    "outputs": [{"id": "note", "kind": "delivery",
                                 "path": "notes/impl.md"}]}]
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied,
                           actions=actions, current_step="s1")
        entry = check_mod.resolve_input_ref({"from": "action", "action": "notes",
                                             "output": "note"},
                                            instance=True, sources=sources)
        self.assertIsNone(entry["problem"], entry)
        self.assertTrue(entry["local"])
        self.assertEqual(entry["path"], "notes/impl.md")

    def test_unknown_action_and_pending_result(self):
        actions = [{"id": "notes", "result": "pending",
                    "outputs": [{"id": "note", "path": "notes/impl.md"}]}]
        sources = _sources(self.root, steps=TWO_STEPS, step_results=self.satisfied,
                           actions=actions, current_step="s1")
        missing = check_mod.resolve_input_ref({"from": "action", "action": "other",
                                               "output": "note"},
                                              instance=True, sources=sources)
        self.assertEqual(missing["problem"]["code"], "WF_USAGE_INVALID")
        pending = check_mod.resolve_input_ref({"from": "action", "action": "notes",
                                               "output": "note"},
                                              instance=True, sources=sources)
        self.assertEqual(pending["problem"]["code"], "WF_DEPENDENCY_UNMET")
        # 规划期只核声明面：结果 pending 不阻断签字（结果留到消费时核）
        planning = check_mod.resolve_input_ref({"from": "action", "action": "notes",
                                                "output": "note"},
                                               instance=True, sources=sources, phase="plan")
        self.assertIsNone(planning["problem"], planning)

    def test_skipped_upstream_uses_the_declared_replacement(self):
        """上游合法略过时按 skip.downstream 的替代产物消费（不静默跳过、不硬失败）。"""
        sources = _sources(self.root, steps=TWO_STEPS,
                           step_results={"s1": {"kind": "skipped"}})
        ref = {"from": "step", "step": "s1", "output": "cases"}
        with mock.patch.object(runs_mod, "step_output_source_path",
                               lambda *args, **kwargs: "tests/test_x.py"):
            entry = check_mod.resolve_input_ref(ref, instance=True, sources=sources)
        self.assertIsNone(entry["problem"], entry)
        self.assertEqual(entry["path"], "tests/test_x.py")
        with mock.patch.object(runs_mod, "step_output_source_path",
                               lambda *args, **kwargs: None):
            blocked = check_mod.resolve_input_ref(ref, instance=True, sources=sources)
        self.assertEqual(blocked["problem"]["code"], "WF_DEPENDENCY_UNMET")
        # `unused` 是**合法**略过映射（本消费方不使用该产物）：不是缺陷、也不是本地输入
        unused_steps = [{"id": "s1", "outputs": [{"id": "cases", "kind": "delivery",
                                                 "path": "tests/test_x.py"}],
                         "skip": {"condition": "不需要", "decision_point": "p1",
                                  "downstream": [{"consumer": "v1", "output": "cases",
                                                  "mode": "unused"}]}},
                        {"id": "s2", "outputs": []}]
        unused_sources = _sources(self.root, steps=unused_steps,
                                  step_results={"s1": {"kind": "skipped"}})
        with mock.patch.object(runs_mod, "step_output_source_path",
                               lambda *args, **kwargs: None):
            unused = check_mod.resolve_input_ref(ref, instance=True, sources=unused_sources)
        self.assertIsNone(unused["problem"], unused)
        self.assertFalse(unused["local"])

    def test_artifact_ref_value_resolves_through_the_nested_reference(self):
        ref = {"from": "input", "name": "spec_path"}
        entry = check_mod.resolve_input_ref(
            ref, instance=True, run_inputs={"spec_path": {"from": "project",
                                                          "path": "tests/test_x.py"}},
            input_types={"spec_path": "artifact_ref"})
        self.assertIsNone(entry["problem"], entry)
        self.assertTrue(entry["local"])
        self.assertEqual(entry["path"], "tests/test_x.py")
        # 字符串值不再被当成路径：artifact_ref 必须是引用对象
        bad = check_mod.resolve_input_ref(
            ref, instance=True, run_inputs={"spec_path": "tests/test_x.py"},
            input_types={"spec_path": "artifact_ref"})
        self.assertEqual(bad["problem"]["code"], "WF_RECORD_INVALID")


class SettlementFactsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _settlement(self, task, persisted):
        with mock.patch.object(tasks_mod, "archive_persisted", return_value=persisted):
            return tasks_mod.settlement_facts(self.root, task)

    def test_four_states_are_distinct(self):
        active = {"id": "t1", "status": "in_progress", "phase": "execute"}
        self.assertFalse(self._settlement(active, {"persisted": True})["settled"])
        self.assertFalse(self._settlement(active, {"persisted": True})["pending_record"])

        done = {"id": "t1", "status": "archived", "terminal": "normal"}
        settled = self._settlement(done, {"persisted": True, "commit": "abc"})
        self.assertTrue(settled["settled"])
        self.assertFalse(settled["pending_record"])
        self.assertFalse(settled["abnormal"])

        pending = self._settlement(done, {"persisted": False, "reason": "no commit"})
        self.assertFalse(pending["settled"])
        self.assertTrue(pending["pending_record"])
        self.assertEqual(pending["terminal"], "normal")
        self.assertEqual(pending["reason"], "no commit")

        abnormal = self._settlement({"id": "t1", "status": "archived",
                                     "terminal": "abnormal"}, {"persisted": True})
        self.assertTrue(abnormal["abnormal"])
        self.assertTrue(abnormal["settled"])

    def test_resume_follows_the_original_operation(self):
        """待提交记录的续做入口按原操作类型（F04：只按 pending 统一给 archive 是错的）。"""
        normal = tasks_mod._settlement_resume(
            {"id": "t1", "terminal": "normal", "action": {"kind": "task.archive"}}, True)
        self.assertEqual(normal["operation"], "archive")
        self.assertIn("archive --task t1", normal["command"])
        abandoned = tasks_mod._settlement_resume(
            {"id": "t2", "terminal": "abnormal", "action": {"kind": "task.abandon"}}, True)
        self.assertEqual(abandoned["operation"], "task-abandon")
        self.assertIn("task-abandon --task t2", abandoned["command"])
        # 没有 action 记录但终态异常：仍按放弃处理（不猜 archive）
        self.assertEqual(tasks_mod._settlement_resume(
            {"id": "t3", "terminal": "abnormal"}, True)["operation"], "task-abandon")
        self.assertIsNone(tasks_mod._settlement_resume({"id": "t4"}, False))

    def test_unreadable_record_is_not_reported_as_settled_or_pending(self):
        """读不出记录 = 不可核实：不是已完成，也不等于已证明需要重新提交（G06）。

        0.0.76 把"读不出"折成 `pending_record=True`，于是浅克隆/记录损坏都会被送去
        重复归档并报 WF_PERSISTENCE_FAILED。三态必须分开：`unverifiable=True`，
        且不给 `resume`。
        """
        def _boom(*_args, **_kwargs):
            raise RuntimeError("git exploded")

        with mock.patch.object(tasks_mod, "archive_persisted", _boom):
            facts = tasks_mod.settlement_facts(self.root, {"id": "t1",
                                                           "status": "archived",
                                                           "terminal": "normal"})
        self.assertFalse(facts["settled"])
        self.assertFalse(facts["pending_record"])
        self.assertTrue(facts["unverifiable"])
        self.assertEqual(facts["state"], "unverifiable")
        self.assertIsNone(facts["resume"])
        self.assertIn("unreadable", str(facts["reason"]))


class NextForRunTest(unittest.TestCase):
    def test_abandoned_cursor_task_points_at_task_abandon(self):
        text = protocol_mod.next_for_run(
            {"id": "r1", "terminal": None, "cursor_task_record_pending": True,
             "cursor_task": {"id": "t1", "terminal": "abnormal",
                             "resume": {"operation": "task-abandon",
                                        "command": "task-abandon --task t1"}}},
            {"status": "archived", "phase": "finish"})
        self.assertIn("task-abandon --task t1", text)
        self.assertNotIn("重入 `archive", text)

    def test_pending_record_points_at_archive_not_terminate(self):
        text = protocol_mod.next_for_run({"id": "r1", "terminal": None,
                                          "cursor_task_record_pending": True},
                                         {"status": "archived", "phase": "finish"})
        self.assertIn("archive", text)
        self.assertIn("不要用 `run terminate --run r1`", text)

    def test_settled_cursor_task_falls_through_to_advance(self):
        text = protocol_mod.next_for_run({"id": "r1", "terminal": None,
                                          "all_steps_settled": False},
                                         {"status": "archived", "phase": "finish"})
        self.assertIn("run advance", text)

    def test_no_run_facts_means_no_run_next(self):
        self.assertIsNone(protocol_mod.next_for_run({}, {}))


class PendingRecordDiscoveryTest(unittest.TestCase):
    """F05 的发现面：待提交的归档记录能被列出，不可核实的记录不被伪装成可续做。

    区分力：把 `pending_record_tasks` 的 `state` 统一写成 `pending`（或对损坏记录也
    附上 `resume`），`test_unreadable_record_is_not_reported_as_resumable` 即红；把候选
    过滤里的 `status != archived` 去掉，`test_in_progress_task_is_not_a_pending_record` 即红。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.archive_dir = self.root / ".wf" / "tasks" / "archive" / "2026-12" / "t1"
        self.archive_dir.mkdir(parents=True)

    def _write_record(self, payload):
        (self.archive_dir / "task.json").write_text(payload, encoding="utf-8")

    def test_pending_archived_record_is_listed_with_its_resume_command(self):
        self._write_record(json.dumps({"schema_version": 2, "id": "t1", "status": "archived",
                                       "terminal": "normal",
                                       "action": {"kind": "task.archive"}}))
        with mock.patch.object(tasks_mod, "archive_persisted",
                               return_value={"persisted": False, "reason": "no commit"}):
            found = tasks_mod.pending_record_tasks(self.root)
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0]["state"], "pending")
        self.assertEqual(found[0]["task"], "t1")
        self.assertEqual(found[0]["resume"]["operation"], "archive")
        self.assertIn("archive --task t1", found[0]["resume"]["command"])

    def test_unreadable_record_is_not_reported_as_resumable(self):
        self._write_record("{ broken json")
        found = tasks_mod.pending_record_tasks(self.root)
        self.assertEqual([item["state"] for item in found], ["unreadable"], found)
        self.assertNotIn("resume", found[0])
        self.assertIn("invalid json", found[0]["reason"])

    def test_in_progress_task_is_not_a_pending_record(self):
        # 在途任务的记录目录本来就没提交：它不是"记录组待提交"，也不得被当成恢复对象。
        active = self.root / ".wf" / "tasks" / "t2"
        active.mkdir(parents=True)
        (active / "task.json").write_text(json.dumps({"id": "t2", "status": "in_progress"}),
                                          encoding="utf-8")
        self.archive_dir.rmdir()
        self.archive_dir.parent.rmdir()
        found = tasks_mod.pending_record_tasks(self.root)
        self.assertEqual(found, [], found)


if __name__ == "__main__":
    unittest.main()
