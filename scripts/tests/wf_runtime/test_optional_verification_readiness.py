"""可选项的验证就绪判据（2026-11-30 盲审 ②-1）。

`required:false` 且未被验收项引用的补充验证既不必执行，也不得让 Check 在
verification.resolve 阶段因“程序暂不可用”阻断；required（缺省 True）或被验收项
引用的验证仍必须就绪。三处（就绪/执行/结果复核）共用同一判据。
"""

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, tasks  # noqa: E402

MISSING = "wf-optional-verification-missing-binary-for-test"


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


def _verification(vid, required=None):
    item = {"id": vid, "consume_at": "check",
            "invocation": {"kind": "argv", "argv": [MISSING]}}
    if required is not None:
        item["required"] = required
    return item


def _plan(verifications, referenced=()):
    return {"verifications": verifications,
            "acceptance": [{"id": "a1", "verification_ids": list(referenced)}]}


class OptionalVerificationReadinessTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ctx = _Ctx(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _unready(self, plan):
        return [item["verification_id"]
                for item in check.resolve_verifications(self.ctx, {"plan": plan}, "check")]

    def test_optional_unreferenced_is_not_blocking(self):
        plan = _plan([_verification("opt", False), _verification("must", True)], ["must"])
        self.assertEqual(self._unready(plan), ["must"])

    def test_optional_referenced_by_acceptance_is_checked(self):
        plan = _plan([_verification("opt", False)], ["opt"])
        self.assertEqual(self._unready(plan), ["opt"])

    def test_missing_required_defaults_to_true(self):
        plan = _plan([_verification("implicit")])
        self.assertEqual(self._unready(plan), ["implicit"])

    def test_consume_at_other_point_not_checked_here(self):
        item = _verification("plan-time", True)
        item["consume_at"] = "plan"
        self.assertEqual(self._unready(_plan([item])), [])


class VerificationUnreadyExitsTest(unittest.TestCase):
    """`WF_VERIFICATION_UNREADY` 的三条出口并列（2026-12-11，R11）。

    只写"补设施"时，"这条验收前提本身该收窄"的任务没有合法动作：收窄出口是回 Plan
    重新批准（人签），不是改已批准的计划正文。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ctx = _Ctx(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_shared_facts_name_three_parallel_exits(self):
        facts = check.verification_unready_facts({"unresolved": [{"verification_id": "v"}]})
        self.assertEqual(len(facts["exits"]), 3)
        self.assertEqual(facts["next"], "；".join(facts["exits"]))
        self.assertTrue(any("人签" in item and "task-replan" in item for item in facts["exits"]))
        self.assertTrue(any("异常归档" in item for item in facts["exits"]))
        self.assertEqual(facts["unresolved"], [{"verification_id": "v"}])

    def test_start_producer_uses_the_shared_exits(self):
        item = _verification("missing", True)
        item["consume_at"] = "start"
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._run_start_verifications(self.ctx, {"plan": _plan([item])})
        self.assertEqual(caught.exception.code, "WF_VERIFICATION_UNREADY")
        self.assertEqual(len(caught.exception.facts.get("exits") or []), 3)

    def test_check_and_archive_producers_share_the_helper(self):
        """三处产生点共用一份出口文案（源码契约：Check 1 处、开工 + 归档各 1 处）。"""
        payload = REPO / "docs" / "workflows" / "wf" / "payload" / "lib" / "wflib"
        check_source = (payload / "check.py").read_text(encoding="utf-8")
        tasks_source = (payload / "tasks.py").read_text(encoding="utf-8")
        # check.py：def + 1 个产生点；tasks.py：开工 + 归档各 1 个产生点。
        self.assertEqual(check_source.count("verification_unready_facts("), 2)
        self.assertEqual(tasks_source.count("verification_unready_facts("), 2)


if __name__ == "__main__":
    unittest.main()