"""单次验证运行（十轮收敛项）：只跑一条、只记一次运行；失败运行可作为 TDD 红证据。"""

import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, fingerprint, records  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self):
        return "session-test"


def _verification(exit_code):
    return {"id": "v1", "invocation": {"kind": "argv",
                                       "argv": [sys.executable, "-c", f"raise SystemExit({exit_code})"]},
            "cwd": ".", "input_refs": [], "required": True, "consume_at": "check"}


class SingleRunTest(unittest.TestCase):
    def setUp(self):
        # 单次运行现在绑定完整检查锚点；裸夹具没有可分类的交付面，锚点按固定值模拟
        self._anchor_patch = patch.object(check, "current_anchor",
                                          return_value=("sha256:" + "a" * 64, {}))
        self._anchor_patch.start()
        self.addCleanup(self._anchor_patch.stop)
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-single-run-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1-task"
        self.task_dir.mkdir(parents=True)
        records.write_json(str(self.task_dir / "task.json"), {"id": "t1", "title": "t"})
        records.write_json(str(self.task_dir / "task.json"),
                           {"id": "t1", "title": "t", "status": "in_progress", "execution": {},
                            "plan": {"verifications": [_verification(0)]}})

    def test_single_run_records_identity_without_check(self):
        task = records.load_json(str(self.task_dir / "task.json"))
        task_after, entry = check.run_single_verification(_Ctx(self.root), task, "v1")
        self.assertEqual(entry["verification_id"], "v1")
        self.assertEqual(entry["status"], "passed")
        self.assertTrue(entry.get("verification_digest"))
        self.assertEqual(len(task_after["execution"]["verification_runs"]), 1)
        self.assertIsNone(task_after.get("check"), "单次运行不能产生 Check 结论")

    def test_unknown_verification_is_refused(self):
        task = records.load_json(str(self.task_dir / "task.json"))
        with self.assertRaises(check.CheckError) as caught:
            check.run_single_verification(_Ctx(self.root), task, "nope")
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_manual_verification_has_no_command(self):
        task = records.load_json(str(self.task_dir / "task.json"))
        task["plan"]["verifications"] = [{"id": "m1", "invocation": {"kind": "manual"}}]
        with self.assertRaises(check.CheckError) as caught:
            check.run_single_verification(_Ctx(self.root), task, "m1")
        self.assertIn("manual", str(caught.exception.facts))

    def test_failed_run_can_back_tdd_red(self):
        task = records.load_json(str(self.task_dir / "task.json"))
        task["plan"]["verifications"] = [_verification(1)]
        _after, red_entry = check.run_single_verification(_Ctx(self.root), task, "v1")
        self.assertEqual(red_entry["status"], "failed")
        # 绿来自本次 Check（command 形状），红来自单次运行
        plan_verification = _verification(0)
        green = {"verification_id": "v1",
                 "verification_digest": fingerprint.verification_digest(plan_verification),
                 "status": "passed", "evidence_ref": "v1", "exit_code": 0}
        evidence = {"assertion": "a", "red_reason": "r", "red_command_ref": "v1",
                    "green_command_ref": "v1", "properties": {"可红": "是", "确定性": "是", "快速": "是", "可无人执行": "是"}}
        runs = check.verification_run_commands({"execution": {"verification_runs": [red_entry]}})
        problem = check.tdd_evidence_problem([evidence], [green], runs)
        # 定义摘要不同（一个失败版本一个通过版本）→ 必须拒绝，证明"身份"真的被核
        self.assertIsNotNone(problem)
        self.assertIn("different verification definitions", problem.get("reason", ""))


if __name__ == "__main__":
    unittest.main()


class CheckAlwaysRerunsTest(unittest.TestCase):
    """Check 不复用 `--run-verification` 的旧运行（2026-12-02 二次审查 a2）。

    复用判据只覆盖内容/定义/锚点，不覆盖命令实际读取的输入；一条匹配的旧运行不能
    替当前输入作证。Check 执行段必须现场重跑，旧运行只作红证据/取证。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-no-reuse-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1-task"
        self.task_dir.mkdir(parents=True)
        records.write_json(str(self.task_dir / "task.json"), {"id": "t1", "title": "t"})

    def test_matching_run_does_not_replace_execution(self):
        verification = _verification(0)
        digest = fingerprint.verification_digest(verification)
        recorded = {"verification_id": "v1", "verification_digest": digest,
                    "content_digest": "sha256:content", "invocation": verification["invocation"],
                    "cwd": ".", "exit_code": 0, "status": "passed",
                    "started_at": "a", "ended_at": "b",
                    "evidence_ref": ".wf/tasks/t1-task/run-logs/x/v1.log"}
        task = {"id": "t1", "plan": {"verifications": [verification]},
                "execution": {"verification_runs": [recorded]}}
        state = {"anchor": "sha256:" + "a" * 64, "decisions": [],
                 "parts": {"content_digest": "sha256:content"},
                 "started": "2026-12-02T00:00:00.000000Z"}
        commands = check.run_check_execute(_Ctx(self.root), task, state)
        self.assertEqual(len(commands), 1)
        self.assertNotIn("reused_run", commands[0])
        self.assertEqual(commands[0]["status"], "passed")
        # 新日志落在本次 check-logs，而不是指向旧 run-logs
        self.assertIn("check-logs", commands[0]["evidence_ref"])


if __name__ == "__main__":
    unittest.main()
