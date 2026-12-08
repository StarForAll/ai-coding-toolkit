"""A8：`review-decide --register-only` —— 只登记复核关闭，不产生结论。

历史缺陷：写 dispositions 的唯一入口是 `review-decide`，它当时要先过人数/异种资格校验；
light 任务想关掉一个 C2 也得凑齐整轮审查。裁定（甲）：在 `review-decide` 加"只登记"通道，
关掉的只是**结论产出**，关闭本身的硬条件（结构 / 复核不得自证 / finding 必须属已导入报告）
全部照旧。2026-12-08 起独立性判断已退出判定，这条通道仍保留（它服务的"不产结论"语义没变）。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review, tasks as tasks_mod  # noqa: E402

ANCHOR = "sha256:" + "a" * 64


class Ctx:
    def __init__(self, root):
        self.root = str(root)

    def require_held(self, task=None):
        return {"id": "sess-test"}, {"id": "human:test"}

    def rule_version(self):
        return "rules-v1"


def write_report(root, round_no, slot, findings):
    relative = f"review/round-{round_no}/review-{slot}.md"
    path = Path(root) / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"protocol": "wf-review-v1", "task-id": "t1", "round": round_no,
            "review-time": "2026-11-11T00:00:00.000000Z", "review-focus": "x",
            "check-anchor": {"check_id": "c1", "check_anchor": ANCHOR},
            "read-scope": ["pkg/**"],
            "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"],
            "scope-exceptions": [], "axes": {name: "pass" for name in review.REVIEW_AXES},
            "findings": findings, "verdict": "pass"}
    path.write_text(review.REPORT_MARKER + "\n\n```json\n"
                    + json.dumps(body, ensure_ascii=False) + "\n```\n", encoding="utf-8")
    return relative, records.file_digest(path)


class RegisterCloseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = Ctx(self.root)
        self.task_dir = Path(self.root) / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        relative, digest = write_report(self.root, 1, "codex",
                                        [{"id": "f1", "severity": "blocking"}])
        records.write_json(self.task_dir / "task.json", {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
            "revision": 1, "plan": {"complexity": "light"},
            "check": {"id": "c1", "result": "pass", "anchor": {"check_anchor": ANCHOR}},
            "entry_snapshot": {"touch_paths": []},
            "reviews": {"last_round": 1,
                        "launches": [{"round": 1, "implementation_cli": "codex",
                                      "slots": [{"slot": "s1"}]}],
                        "imported": [{"round": 1, "slot": "s1", "agent": "codex",
                                      "report_path": relative, "report_digest": digest,
                                      "anchor": {"check_anchor": ANCHOR}}],
                        "dispositions": []}})

    def tearDown(self):
        self._tmp.cleanup()

    def plan(self, dispositions):
        path = Path(self.root) / "plan.json"
        path.write_text(json.dumps(dispositions, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def decide(self, plan_path, **kwargs):
        def _start(ctx, path, task, *_a, **_k):
            task = dict(task)
            task["action"] = {"id": "a1", "state": "started"}
            records.write_json(os.path.join(path, "task.json"), task)
            return task, task["action"]

        with mock.patch.object(review, "standard_drift_gate", return_value=None), \
                mock.patch("wflib.tasks._is_approved_plan", return_value=True), \
                mock.patch("wflib.gates.check_validity",
                           return_value={"valid": True, "code": None, "facts": {},
                                         "blockers": []}), \
                mock.patch.object(tasks_mod, "_start_task_action", _start), \
                mock.patch.object(tasks_mod, "_finish_task_action",
                                  lambda _ctx, _path, task, *_a, **_k: task):
            return review.decide(self.ctx, {"id": "t1"}, 1, plan_path, **kwargs)

    def task(self):
        return records.load_json(self.task_dir / "task.json")

    def test_register_only_closes_without_producing_a_verdict(self):
        result = self.decide(self.plan([
            {"finding_id": "f1", "decision": "accepted", "reason": "已修复并复核",
             "recheck_by": "human:xzc", "round": 1, "slot": "s1"}]), register_only=True)
        self.assertEqual(result["code"], "WF_OK")
        self.assertEqual(result["facts"]["closing"], 1)
        task = self.task()
        self.assertNotIn("result", task["reviews"])        # 不产生结论
        self.assertNotIn("rounds", task["reviews"])        # 不写逐轮判定
        self.assertEqual(len(task["reviews"]["dispositions"]), 1)
        facts = review.open_findings(self.ctx, task)
        self.assertEqual(facts["blocking"], [])            # 关闭生效（唯一的派生点）

    def test_register_only_skips_independence_gate(self):
        # 单 reviewer 且与实施 CLI 相同：登记通道不做独立性判断（提示只在整轮判定的 advisory 里）
        result = self.decide(self.plan([
            {"finding_id": "f1", "decision": "accepted", "reason": "已修",
             "recheck_by": "human:xzc", "round": 1, "slot": "s1"}]), register_only=True)
        self.assertEqual(result["code"], "WF_OK")

    def test_register_only_requires_a_plan(self):
        with self.assertRaises(review.ReviewError) as caught:
            review.decide(self.ctx, {"id": "t1"}, 1, register_only=True)
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("--plan", caught.exception.facts["reason"])

    def test_register_only_rejects_unavailable(self):
        with self.assertRaises(review.ReviewError) as caught:
            review.decide(self.ctx, {"id": "t1"}, 1, self.plan([]),
                          unavailable_path="u.json", register_only=True)
        self.assertIn("不可用", caught.exception.facts["reason"])

    def test_register_only_still_rejects_self_closure(self):
        with self.assertRaises(review.ReviewError) as caught:
            self.decide(self.plan([
                {"finding_id": "f1", "decision": "accepted", "reason": "自己复核",
                 "recheck_by": "codex", "round": 1, "slot": "s1"}]), register_only=True)
        self.assertIn("不得自证", caught.exception.facts["problems"][0]["reason"])


if __name__ == "__main__":
    unittest.main()


class _EchoCtx(Ctx):
    """正式判定路径还会读会话键（`validate_main_review(by=ctx.key())`）。"""

    def key(self, required=True):
        return "sess-test"


class RevokedAcceptanceEchoTest(unittest.TestCase):
    """2026-12-08：撤回后重交同一份接受签名，`review-decide` 只回显撤回态，不复活。

    独立夹具（不继承 RegisterCloseTest）：本组走正式判定路径，报告必须自洽（无 finding、pass）。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = _EchoCtx(self.root)
        self.task_dir = Path(self.root) / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        relative, digest = write_report(self.root, 1, "codex", [])
        records.write_json(self.task_dir / "task.json", {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
            "revision": 1, "plan": {"complexity": "light"},
            "check": {"id": "c1", "result": "pass", "anchor": {"check_anchor": ANCHOR}},
            "entry_snapshot": {"touch_paths": []},
            "reviews": {"last_round": 1,
                        "launches": [{"round": 1, "implementation_cli": "codex",
                                      "slots": [{"slot": "s1"}]}],
                        "imported": [{"round": 1, "slot": "s1", "agent": "codex",
                                      "report_path": relative, "report_digest": digest,
                                      "anchor": {"check_anchor": ANCHOR}}],
                        "dispositions": []}})

    def tearDown(self):
        self._tmp.cleanup()

    def _main_review(self, round_no=1):
        path = Path(self.root) / f"main-review-{int(round_no)}.json"
        axes = {axis: {"conclusion": "pass", "basis": "b", "sources": ["main"], "finding_refs": []}
                for axis in review.REVIEW_AXES}
        path.write_text(json.dumps({"task": "t1", "round": int(round_no), "axes": axes,
                                    "report_review": [{"slot": "s1", "reliance": "primary",
                                                       "notes": "n"}],
                                    "finding_review": []}, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def _acceptance_file(self):
        decision = {"by": "human:x", "at": "2026-12-08T00:00:00Z", "quote": "q",
                    "source": "user-declared", "residual_risk": "r", "round": 1, "task": "t1"}
        record, problems = review.single_reviewer_acceptance(decision, 1, "t1")
        self.assertEqual(problems, [])
        path = Path(self.root) / "single.json"
        path.write_text(json.dumps(decision, ensure_ascii=False), encoding="utf-8")
        return record, str(path)

    def _store(self, entries):
        task = self.task()
        task["reviews"]["single_reviewer_acceptances"] = entries
        records.write_json(self.task_dir / "task.json", task)

    def task(self):
        return records.load_json(self.task_dir / "task.json")

    def decide(self, round_no=1, **kwargs):
        def _start(ctx, path, task, *_a, **_k):
            task = dict(task)
            task["action"] = {"id": "a1", "state": "started"}
            records.write_json(os.path.join(path, "task.json"), task)
            return task, task["action"]

        plan = Path(self.root) / "plan.json"
        plan.write_text("[]", encoding="utf-8")
        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review, "standard_drift_gate", return_value=None), \
                mock.patch("wflib.tasks._is_approved_plan", return_value=True), \
                mock.patch("wflib.gates.check_validity",
                           return_value={"valid": True, "code": None, "facts": {},
                                         "blockers": []}), \
                mock.patch.object(tasks_mod, "_start_task_action", _start), \
                mock.patch.object(tasks_mod, "_finish_task_action",
                                  lambda _ctx, _path, task, *_a, **_k: task):
            return review.decide(self.ctx, {"id": "t1"}, round_no, str(plan),
                                 main_review_path=self._main_review(round_no), **kwargs)

    def decide_round(self, round_no):
        return self.decide(round_no=round_no)

    def test_resubmitting_revoked_signature_echoes_revoked_only(self):
        record, acceptance = self._acceptance_file()
        self._store([dict(record, revoked=True, revoked_at="2026-12-08T01:00:00Z",
                          revoked_by="human:x")])
        result = self.decide(single_reviewer_acceptance_path=acceptance)
        self.assertEqual(result["code"], "WF_OK")
        facts = ((result["facts"]["result"]) or {}).get("facts") or {}
        self.assertNotIn("single_reviewer_accepted", facts)
        revoked = facts.get("single_reviewer_acceptance_revoked") or {}
        self.assertTrue(revoked.get("revoked_at"))
        # 不重复落盘：同一签名重入只有原来那一条
        self.assertEqual(len(self.task()["reviews"]["single_reviewer_acceptances"]), 1)

    def test_new_signature_is_recorded_as_trace(self):
        _record, acceptance = self._acceptance_file()
        self._store([])
        result = self.decide(single_reviewer_acceptance_path=acceptance)
        self.assertEqual(result["code"], "WF_OK")
        facts = ((result["facts"]["result"]) or {}).get("facts") or {}
        self.assertIn("single_reviewer_accepted", facts)
        self.assertEqual(len(self.task()["reviews"]["single_reviewer_acceptances"]), 1)

    def test_retry_without_argument_keeps_the_recorded_trace(self):
        """2026-12-08 评审点 2：重试时不带接受参数，回显仍读记录，不从 facts 消失。"""
        _record, acceptance = self._acceptance_file()
        self._store([])
        first = self.decide(single_reviewer_acceptance_path=acceptance)
        self.assertEqual(first["code"], "WF_OK")
        retry = self.decide()                      # 同一份报告与复核，不再传接受参数
        self.assertEqual(retry["code"], "WF_OK")
        facts = ((retry["facts"]["result"]) or {}).get("facts") or {}
        self.assertIn("single_reviewer_accepted", facts)
        # 留痕只有一条：重试不重复落盘
        self.assertEqual(len(self.task()["reviews"]["single_reviewer_acceptances"]), 1)

    def test_older_round_cannot_rewrite_the_current_conclusion(self):
        """2026-12-08 评审点 1：第 2 轮判定后重试第 1 轮，不得把当前结论改回旧轮。

        旧轮重判会让 `reviews.result` 回到第 1 轮；实施 CLI 一变，归档门禁立刻以
        "结论产生于另一个实施 CLI"拒绝。结论只属于最新一轮，旧轮结论在 `rounds[]` 里只读。
        """
        self.assertEqual(self.decide()["code"], "WF_OK")
        relative, digest = write_report(self.root, 1, "zcode", [])
        task = self.task()
        task["reviews"]["imported"].append(
            {"round": 1, "slot": "s2", "agent": "zcode", "report_path": relative,
             "report_digest": digest, "anchor": {"check_anchor": ANCHOR}})
        # 第 2 轮：新 launch + 导入同一份 s1 报告（同一报告可在新一轮重新提交），判 pass
        task["reviews"]["imported"].append(
            {"round": 2, "slot": "s1", "agent": "codex",
             "report_path": task["reviews"]["imported"][0]["report_path"],
             "report_digest": task["reviews"]["imported"][0]["report_digest"],
             "anchor": {"check_anchor": ANCHOR}})
        task["reviews"]["launches"].append({"round": 2, "implementation_cli": "codex",
                                            "slots": [{"slot": "s1"}]})
        task["reviews"]["last_round"] = 2
        records.write_json(self.task_dir / "task.json", task)
        second = self.decide_round(2)
        self.assertEqual(second["code"], "WF_OK")
        # 回到第 1 轮重试：结论属第 1 轮，后续第 2 轮判定不能把第 1 轮的集合顶替掉
        with self.assertRaises(review.ReviewError) as caught:
            self.decide_round(1)
        self.assertEqual(caught.exception.code, "WF_REVIEW_INVALID")
        self.assertIn("结论只属于最新一轮", caught.exception.facts["reason"])
        self.assertEqual(caught.exception.facts["latest_round"], 2)
        self.assertEqual(caught.exception.facts["recorded_verdict"], "pass")
        self.assertTrue(caught.exception.facts.get("exits"))
        # 第 2 轮结论不被改写
        self.assertEqual((self.task()["reviews"]["result"] or {}).get("round"), 2)

    def test_late_report_cannot_join_a_decided_round(self):
        """2026-12-08 评审点 1：判定后补导入的报告不并入旧结论（证据集合已固定）。"""
        self.assertEqual(self.decide()["code"], "WF_OK")
        relative, digest = write_report(self.root, 1, "zcode", [])
        task = self.task()
        task["reviews"]["imported"].append(
            {"round": 1, "slot": "s2", "agent": "zcode", "report_path": relative,
             "report_digest": digest, "anchor": {"check_anchor": ANCHOR}})
        records.write_json(self.task_dir / "task.json", task)
        with self.assertRaises(review.ReviewError) as caught:
            self.decide()
        self.assertEqual(caught.exception.code, "WF_REVIEW_INVALID")
        facts = caught.exception.facts
        self.assertIn("证据集合已固定", facts["reason"])
        self.assertEqual(facts["decided"], ["s1"])
        self.assertEqual(facts["now"], ["s1", "s2"])
        self.assertTrue(facts.get("exits"))
        # 原结论保留、未被改写：结论只引用判定当时的那一份报告
        cite = self.task()["reviews"]["result"]["imported"]
        self.assertEqual([item["slot"] for item in cite], ["s1"])
