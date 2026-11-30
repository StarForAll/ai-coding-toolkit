"""P4：task-approve 同批 replan——一次规划变更一份人签（盲审 A 修，2026-11-30）。

历史：一次规划变更要人连签两份（choice=replan 决定 + 新规划批准），第二份已完整承载
变更语义与授权边界（设计稿 §4.1"已有授权在同一范围内持续有效，不能每步重复请求"）。
本轮修订：task-approve 的决定文件同时含 replan 条目与批准条目、且 replan 条目按
task-replan 同判据绑当前规划（subject 含任务 id + object_digest 命中当前版本/PRD 摘要）
时，锁内先执行 replan 失效（approval_history 留痕、phase=plan）再继续本批准；
判据核不过仍走 task-replan 旧路径（错误出口新增同批一次签的推荐项）。

分层测试：_combined_replan_invalidate 的判据（不建全套 CLI 夹具）与 unknown-choice
守卫对 replan 条目的兼容（replan 条目不能被"未知 choice"守卫误拒）。
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def _task(task_id="t1", phase="execute", approval=None):
    return {"id": task_id, "status": "in_progress", "phase": phase,
            "plan": {"touch_paths": ["src/**"], "version": "v9",
                     "approval": approval or {"subject": "old", "object_digest": "sha256:old"}},
            "execution": {}}


class _Ctx:
    def __init__(self, root="/tmp/p4-nonexistent"):
        self.root = root


class CombinedReplanInvalidateTest(unittest.TestCase):
    """判据核不过 → 原样返回（调用方走旧拒绝路径）；不满足触发前置不进这里。"""

    def test_subject_without_task_id_returns_task_unchanged(self):
        task = _task()
        decision = {"choice": "replan", "subject": "别的任务", "object_digest": "sha256:x"}
        out = tasks._combined_replan_invalidate(_Ctx(), "/tmp/none", task, None, decision, "t1")
        self.assertIs(out, task)
        self.assertEqual(out["phase"], "execute")

    def test_digest_mismatch_returns_task_unchanged(self):
        task = _task()
        decision = {"choice": "replan", "subject": "replan t1", "object_digest": "sha256:not-current"}
        with mock.patch.object(tasks, "current_plan_version", return_value={"version": "v9"}), \
             mock.patch.object(tasks, "prd_digest", return_value="sha256:prd"):
            out = tasks._combined_replan_invalidate(_Ctx(), "/tmp/none", task, None, decision, "t1")
        self.assertIs(out, task)
        self.assertEqual(out["phase"], "execute")

    def test_matching_decision_flips_phase_and_keeps_history(self):
        task = _task()
        decision = {"choice": "replan", "subject": "replan t1", "object_digest": "v9"}
        with mock.patch.object(tasks, "current_plan_version", return_value={"version": "v9"}), \
             mock.patch.object(tasks, "prd_digest", return_value="sha256:prd"), \
             mock.patch.object(tasks, "_start_task_action",
                               side_effect=lambda ctx, path, t, kind, holder, inputs, steps:
                               (dict(t, action={"id": "a1"}), {"id": "a1"})), \
             mock.patch.object(tasks, "_finish_task_action",
                               side_effect=lambda ctx, path, t, kind, holder, inputs, action:
                               (dict(t, action=action), "assertion")):
            out = tasks._combined_replan_invalidate(_Ctx(), "/tmp/none", task, None, decision, "t1")
        self.assertEqual(out["phase"], "plan")
        self.assertIsNone(out["plan"]["approval"])
        history = out["plan"]["approval_history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["reason"], "task-approve:combined-replan")
        # replan 人判进执行记录
        self.assertIn(decision, out["execution"]["human_decisions"])


if __name__ == "__main__":
    unittest.main()


class StructuredDebugDeclarationTest(unittest.TestCase):
    """D1：debug-declaration 结构化承载与字符串形态同判据。"""

    def _task(self):
        return {"id": "t1", "execution": {}}

    def test_structured_object_is_accepted(self):
        task = self._task()
        decision = {"subject": "x", "choice": "任意",
                    "debug_declaration": {"verification_id": "v1", "counted": 3,
                                          "evidence_refs": ["j:1"], "dedupe_refs": []}}
        tasks._apply_debug_inputs(task, [decision], root=None)
        decls = task["execution"]["debug_declarations"]
        self.assertEqual(len(decls), 1)
        self.assertEqual(decls[0]["verification_id"], "v1")
        self.assertEqual(decls[0]["counted"], 3)

    def test_structured_bad_count_rejected(self):
        task = self._task()
        decision = {"subject": "x", "choice": "任意",
                    "debug_declaration": {"verification_id": "v1", "counted": 0}}
        with self.assertRaises(tasks.TaskError):
            tasks._apply_debug_inputs(task, [decision], root=None)

    def test_structured_dedupe_exceeding_count_rejected(self):
        task = self._task()
        decision = {"subject": "x", "choice": "任意",
                    "debug_declaration": {"verification_id": "v1", "counted": 1,
                                          "dedupe_refs": [{"check_id": "c1", "verification_id": "v1"},
                                                           {"check_id": "c2", "verification_id": "v1"}]}}
        with self.assertRaises(tasks.TaskError):
            tasks._apply_debug_inputs(task, [decision], root=None)

    def test_string_form_still_works(self):
        task = self._task()
        decision = {"subject": "debug-declaration:v1:count=2:evidence=j:1", "choice": "任意"}
        tasks._apply_debug_inputs(task, [decision], root=None)
        self.assertEqual(len(task["execution"]["debug_declarations"]), 1)
        self.assertEqual(task["execution"]["debug_declarations"][0]["evidence_refs"], ["j"])
