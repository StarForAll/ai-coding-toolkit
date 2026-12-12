"""R5（2026-12-12，阶段 B）：`plan-q` 编号只要求唯一，不再要求连续。

防的失败（阶段 A 证据）：删掉一个**已解决**的 `plan-q` 后，PRD 里剩下 `plan-q-1`/`plan-q-3`，
`task-approve` 与 `task.plan-approved` 门禁就报"编号必须从 1 连续"——那是编号排版问题，
不是语义问题，人被迫重排整份 PRD。

答复覆盖本来就按**编号集合**判定（`unanswered_plan_questions`），跳号不会漏答；重复编号
仍是确定性阻断（同一编号两条答复无法区分）。
"""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import gates, tasks  # noqa: E402


def _task_dir(root, task_id="t1"):
    directory = Path(root) / ".wf" / "tasks" / task_id
    directory.mkdir(parents=True, exist_ok=True)
    # 任务目录按记录 id 定位：没有 task.json 时 `task_dir` 找不到它。
    (directory / "task.json").write_text('{"id": "%s", "title": "t"}' % task_id, encoding="utf-8")
    return directory


def _answer(number, task_id="t1"):
    return {"source": "human:test", "at": "2026-12-12T00:00:00.000000Z",
            "subject": f"{task_id} plan-q-{number} 答复", "choice": "按推荐",
            "reason": "同意推荐项"}


class PlanQuestionGapTest(unittest.TestCase):
    def test_gap_numbering_is_accepted(self):
        self.assertEqual(tasks.question_errors(["plan-q-1", "plan-q-3"]), [])

    def test_duplicate_numbering_is_still_rejected(self):
        problems = tasks.question_errors(["plan-q-1", "plan-q-1"])
        self.assertTrue(problems)
        self.assertIn("duplicate", problems[0])

    def test_answers_cover_the_remaining_ids_only(self):
        with tempfile.TemporaryDirectory() as root:
            directory = _task_dir(root)
            (directory / "prd.md").write_text(
                "# t\n\nplan-q-1：要不要 A？\n\nplan-q-3：要不要 B？\n", encoding="utf-8")
            task = {"id": "t1", "execution": {"human_decisions": [_answer(1), _answer(3)]}}
            self.assertEqual(tasks.unanswered_plan_questions(root, task), [])
            task["execution"]["human_decisions"] = [_answer(1)]
            self.assertEqual(tasks.unanswered_plan_questions(root, task), ["plan-q-3"])

    def test_gate_exit_says_unique_only(self):
        """门禁出口文案必须与判据一致：唯一即可、允许跳号。"""
        source = Path(gates.__file__).read_text(encoding="utf-8")
        self.assertIn("编号唯一即可，允许跳号", source)
        self.assertNotIn("从 1 连续", source)


if __name__ == "__main__":
    unittest.main()
