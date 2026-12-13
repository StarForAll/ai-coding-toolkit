"""P1-3（2026-11-24）：pass 判定的任务级校验——全部轮次已知 blocking 须已关闭。

防的失败（dogfood 八轮审查 + 独立审查 N6）：
- decide 只拦**本轮** open blocking，旧轮 fail 报告的未处置项被 pass 覆盖，
  归档门禁再拦收工——"判定可 pass、finish 被拦"的打架让 AI 在提示间空转；
- 本次 --plan 一并给出的处置应计入（同一次判定闭合，不要求二次提交）。
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, review, tasks as tasks_mod  # noqa: E402

ANCHOR = "sha256:" + "c" * 64
MARKER = review.REPORT_MARKER
COVERED = ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"]
PASS_AXES = {name: "pass" for name in review.REVIEW_AXES}
FAIL_AXES = dict(PASS_AXES, scope="fail")


class Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self):
        return "sess-test"

    def rule_version(self):
        return "test-rule"

    def require_held(self, task=None):
        return {"id": "sess-test"}, {"id": "human:test"}


def report_text(round_no, agent, axes, findings=(), materials_identity=None):
    body = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": round_no,
            "check-anchor": {"check_id": f"c{round_no}", "check_anchor": ANCHOR},
            "read-scope": ["pkg/**"],
            "axes": dict(axes), "findings": list(findings),
            "verdict": "fail" if findings else "pass"}
    body["findings"] = [dict(item, **{"assertion_ref": item.get("assertion_ref") or "a:1",
                                     "evidence": item.get("evidence") or item.get("basis") or item.get("location") or "test evidence"})
                         if isinstance(item, dict) and item.get("severity") in review.BLOCKING_SEVERITIES
                         else item for item in (body.get("findings") or [])]
    if materials_identity:
        body["materials"] = {"identity": materials_identity}
    return ("<!-- wf-review-agent:v1 status=done -->\n" + MARKER
            + "\n\n```json\n" + json.dumps(body, ensure_ascii=False) + "\n```\n")


class DecideAllBlockingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = Ctx(self.root)
        self.task_dir = self.root / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        self.setUp_materials_clean()

    def tearDown(self):
        self._tmp.cleanup()

    def _materials_dir(self):
        return Path(review.round_dir(self.ctx, "t1", 2)) / "materials"

    def setUp_materials_clean(self):
        """staging 是全局 `/tmp/wf-review/<project>/t1`：不清就跑，前一条测试留下的
        被改材料会被当成"已物化"，单跑绿、连跑红。"""
        shutil.rmtree(self._materials_dir(), ignore_errors=True)

    def _stage(self):
        """第 1 轮 fail（blocking f1 未处置）→ 第 2 轮 pass。真实两轮记录形状。"""
        imported = []
        # 第 1 轮：s1 报 blocking f1。
        rel1 = ".wf/tasks/t1/review/round-1/review-pi.md"
        path1 = self.root / rel1
        path1.parent.mkdir(parents=True, exist_ok=True)
        path1.write_text(report_text(
            1, "pi", FAIL_AXES,
            [{"id": "f1", "severity": "blocking", "statement": "验收缺口",
              "assertion_ref": "a:1"}]), encoding="utf-8")
        imported.append({"round": 1, "slot": "s1", "agent": "pi", "report_path": rel1,
                         "report_digest": records.file_digest(path1),
                         "anchor": {"check_anchor": ANCHOR}})
        # 第 2 轮：两份 pass 报告。
        for slot, agent in (("s1", "pi"), ("s2", "zcode")):
            rel = f".wf/tasks/t1/review/round-2/review-{agent}.md"
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(report_text(2, agent, PASS_AXES), encoding="utf-8")
            imported.append({"round": 2, "slot": slot, "agent": agent, "report_path": rel,
                             "report_digest": records.file_digest(path),
                             "anchor": {"check_anchor": ANCHOR}})
        records.write_json(self.task_dir / "task.json", {
            "id": "t1", "title": "t", "status": "in_progress", "phase": "check", "revision": 1,
            "check": {"id": "c2", "result": "pass",
                      "anchor": {"check_anchor": ANCHOR, "parts": {}},
                      "commands": [{"verification_id": "v1", "status": "passed"}]},
            "entry_snapshot": {"touch_paths": []},
            "plan": {"complexity": "complex", "acceptance": [{"id": "a:1"}],
                     "verifications": [{"id": "v1"}]},
            "reviews": {
                "launches": [{"round": 1, "implementation_cli": "dsh",
                              "slots": [{"slot": "s1"}, {"slot": "s2"}], "temp_paths": []},
                             {"round": 2, "implementation_cli": "dsh",
                              "slots": [{"slot": "s1"}, {"slot": "s2"}], "temp_paths": []}],
                "rounds": [{"round": 1, "verdict": "fail",
                            "check_id": "c1", "decided_at": "2026-11-24T00:00:00.000000Z"}],
                "imported": imported,
                "main_reviews": [
                    {"round": 1, "file_digest": "sha256:" + "1" * 64,
                     "axes": {axis: {"conclusion": ("fail" if axis == "scope" else "pass"),
                                     "basis": "旧轮复核", "sources": ["s1"], "finding_refs":
                                     (["f1"] if axis == "scope" else [])}
                              for axis in review.REVIEW_AXES},
                     "main_findings": [],
                     "report_review": [{"slot": "s1", "reliance": "primary", "notes": "x"}],
                     "finding_review": [{"finding_id": "f1", "slot": "s1", "check": "verified",
                                         "basis": "本地核实成立"}]},
                ],
            }})

    def _main_review_round2(self):
        payload = {
            "protocol": review.MINIMAL_MAIN,
            "task": "t1", "round": 2,
            "axes": {axis: {"conclusion": "pass", "basis": "本轮复核依据",
                            "sources": ["main"], "finding_refs": []}
                     for axis in review.REVIEW_AXES},
            "report_review": [{"slot": "s1", "reliance": "primary", "notes": "x"},
                              {"slot": "s2", "reliance": "primary", "notes": "x"}],
            "finding_review": [],
        }
        path = self.root / "main-review.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def _main_review_uncovered(self):
        """主会话与报告都不覆盖任何轴：缺口须点名轴名、覆盖来源与两条出口（R6）。"""
        payload = {
            "protocol": review.MINIMAL_MAIN,
            "task": "t1", "round": 2,
            "axes": {axis: {"conclusion": "uncovered", "basis": "本轮未覆盖",
                            "sources": [], "finding_refs": []}
                     for axis in review.REVIEW_AXES},
            "report_review": [{"slot": "s1", "reliance": "none", "notes": "不采信"},
                              {"slot": "s2", "reliance": "none", "notes": "不采信"}],
            "finding_review": [],
        }
        path = self.root / "main-review-uncovered.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def _plan_file(self, plan):
        path = self.root / "plan.json"
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def _decide(self, plan=None, main_review=None):
        def _start(_ctx, path, task, *_a, **_kw):
            task = dict(task)
            task["action"] = {"id": "a1", "state": "started"}
            records.write_json(os.path.join(path, "task.json"), task)
            return task, task["action"]

        def _finish(_ctx, path, task, *_a, **_kw):
            records.write_json(os.path.join(path, "task.json"), task)
            return task

        with mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(review, "standard_drift_gate", return_value=[]), \
                mock.patch.object(tasks_mod, "_start_task_action", _start), \
                mock.patch.object(tasks_mod, "_finish_task_action", _finish), \
                mock.patch("wflib.gates.check_validity",
                           return_value={"valid": True, "code": None, "facts": {},
                                         "blockers": []}), \
                mock.patch("wflib.tasks._is_approved_plan", return_value=True):
            return review.decide(self.ctx, {"id": "t1"}, 2, plan_path=plan,
                                 main_review_path=main_review or self._main_review_round2())

    def test_pass_is_rejected_while_an_earlier_blocking_stays_open(self):
        self._stage()
        with self.assertRaises(review.ReviewError) as caught:
            self._decide()
        self.assertEqual(caught.exception.code, "WF_REVIEW_INVALID")
        open_items = caught.exception.facts["open_blocking"]
        self.assertEqual([(item["round"], item["finding_id"]) for item in open_items],
                         [(1, "f1")])
        # 判定未落地：result 不写 pass。
        task = records.load_json(self.task_dir / "task.json")
        self.assertNotEqual((task.get("reviews") or {}).get("result", {}).get("verdict"), "pass")

    def _stage_materials(self, tamper=False):
        """物化第 2 轮材料（纯派生数据：没有 manifest/身份）；tamper 时改动物化后的字节。"""
        materials = self._materials_dir()
        shutil.rmtree(materials, ignore_errors=True)
        materials.mkdir(parents=True, exist_ok=True)
        (materials / "diff.patch").write_text("original\n", encoding="utf-8")
        (materials / "check.json").write_text("{}\n", encoding="utf-8")
        (materials / "prd.md").write_text("# prd\n", encoding="utf-8")
        (materials / "status.json").write_text("{}\n", encoding="utf-8")
        (materials / "tests.json").write_text("{}\n", encoding="utf-8")
        if tamper:
            (materials / "diff.patch").write_text("tampered\n", encoding="utf-8")
        return materials

    def test_uncovered_axes_name_the_gap_and_two_exits(self):
        """R6：缺口 exit 必须点名未覆盖轴、覆盖来源与两条处置路径（补轴 / 人签接受）。"""
        self._stage()
        plan = {"finding_id": "f1", "decision": "resolved", "round": 1, "slot": "s1",
                "recheck_by": "zcode", "at": "2026-11-24T00:00:00.000000Z",
                "evidence_refs": ["v:v1"], "reason": "已修复"}
        with self.assertRaises(review.ReviewError) as caught:
            self._decide(plan=self._plan_file([plan]),
                         main_review=self._main_review_uncovered())
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        facts = caught.exception.facts
        self.assertEqual(sorted(facts["uncovered_axes"]), sorted(review.REVIEW_AXES))
        self.assertEqual(facts["covered_by"], {})
        self.assertIn("两条出口", facts["next"])
        self.assertTrue(any("gap-acceptance" in item for item in facts["exits"]))

    def test_materials_rewritten_after_import_do_not_affect_the_verdict(self):
        """R4（2026-12-12）：材料是纯派生数据——重出/被改都不影响判定。

        锚点是唯一新鲜度门禁（被审内容没变）；材料副本不是证据，也不再进结果。
        """
        self._stage()
        self._stage_materials(tamper=True)
        plan = {"finding_id": "f1", "decision": "resolved", "round": 1, "slot": "s1",
                "recheck_by": "zcode", "at": "2026-11-24T00:00:00.000000Z",
                "evidence_refs": ["v:v1"], "reason": "已修复"}
        result = self._decide(plan=self._plan_file([plan]))
        self.assertEqual(result["facts"]["result"]["verdict"], "pass")
        self.assertNotIn("materials", result["facts"]["result"])
        self.assertNotIn("materials_drift", json.dumps(result["facts"]))
        self.assertNotIn("materials_state", json.dumps(result["facts"]))

    def test_report_carrying_a_legacy_identity_is_still_imported(self):
        """旧报告带 `materials.identity`：仍可导入、内容忽略（不因该字段拒）。"""
        self._stage()
        rel = ".wf/tasks/t1/review/round-2/review-pi.md"
        path = self.root / rel
        path.write_text(report_text(2, "pi", PASS_AXES,
                                    materials_identity="sha256:" + "d" * 64),
                        encoding="utf-8")
        task = records.load_json(self.task_dir / "task.json")
        for entry in task["reviews"]["imported"]:
            if int(entry.get("round") or 0) == 2 and entry.get("agent") == "pi":
                entry["report_digest"] = records.file_digest(path)
        records.write_json(self.task_dir / "task.json", task)
        plan = {"finding_id": "f1", "decision": "resolved", "round": 1, "slot": "s1",
                "recheck_by": "zcode", "at": "2026-11-24T00:00:00.000000Z",
                "evidence_refs": ["v:v1"], "reason": "已修复"}
        result = self._decide(plan=self._plan_file([plan]))
        self.assertEqual(result["facts"]["result"]["verdict"], "pass")

    def test_plan_closing_the_earlier_blocking_allows_pass(self):
        """本次 --plan 一并给出旧轮处置（accepted+verified 证据、非提出者复核）→ 可 pass。"""
        self._stage()
        self._stage_materials()
        plan = [{"finding_id": "f1", "decision": "resolved", "round": 1, "slot": "s1",
                 "recheck_by": "zcode", "at": "2026-11-24T00:00:00.000000Z",
                 "evidence_refs": ["v:v1"], "reason": "修复已在本轮交付并通过验证"}]
        result = self._decide(plan=self._plan_file(plan))
        self.assertEqual(result["code"], "WF_OK")
        self.assertEqual(result["facts"]["result"].get("verdict"), "pass")
        self.assertNotIn("materials", result["facts"]["result"])


if __name__ == "__main__":
    unittest.main()
