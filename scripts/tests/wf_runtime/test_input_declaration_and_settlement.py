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

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check as check_mod  # noqa: E402
from wflib import protocol as protocol_mod  # noqa: E402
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
        # 实例上下文下 step/action 不是本地文件输入（由步骤契约核），不冒充锚点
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

    def test_unreadable_record_is_not_reported_as_settled(self):
        def _boom(*_args, **_kwargs):
            raise RuntimeError("git exploded")

        with mock.patch.object(tasks_mod, "archive_persisted", _boom):
            facts = tasks_mod.settlement_facts(self.root, {"id": "t1",
                                                           "status": "archived",
                                                           "terminal": "normal"})
        self.assertFalse(facts["settled"])
        self.assertTrue(facts["pending_record"])
        self.assertIn("unreadable", str(facts["reason"]))


class NextForRunTest(unittest.TestCase):
    def test_pending_record_points_at_archive_not_terminate(self):
        text = protocol_mod.next_for_run({"id": "r1", "terminal": None,
                                          "cursor_task_record_pending": True},
                                         {"status": "archived", "phase": "finish"})
        self.assertIn("archive", text)
        self.assertIn("不要用 run terminate", text)

    def test_settled_cursor_task_falls_through_to_advance(self):
        text = protocol_mod.next_for_run({"id": "r1", "terminal": None,
                                          "all_steps_settled": False},
                                         {"status": "archived", "phase": "finish"})
        self.assertIn("run advance", text)

    def test_no_run_facts_means_no_run_next(self):
        self.assertIsNone(protocol_mod.next_for_run({}, {}))


if __name__ == "__main__":
    unittest.main()
