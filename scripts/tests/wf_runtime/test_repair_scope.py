"""⑥ 修复态（v66）的可执行复现：一条「机制」断言至少一个用例，编号对应提案 §7 矩阵。

这些用例只读事实与门禁行为：`repair_scope` / `exits_for` 是派生，`final_gate_nonstep` 是门禁，
`check_validity` / `review_binding` 是共享子判定。凡是需要"任务目录/写权/动作"的部分用
`mock` 把锚点与回执来源定住，避免把单测变成端到端夹具。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates, judgments, protocol, records, review  # noqa: E402
from wflib import tasks as tasks_mod  # noqa: E402

RULE = "wf-rules-test"
CHECK_ID = "c1"
ANCHOR = "sha256:a1"
COVERED = ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"]
SKILLS = REPO / "docs" / "workflows" / "wf" / "skills"


class Ctx:
    def __init__(self, root):
        self.root = str(root)

    def rule_version(self):
        return RULE

    def debug_threshold(self):
        return 3


def write_report(root, rel="review/round-1/review-zcode.md", findings=(), *, anchor=ANCHOR,
                 check_id=CHECK_ID, round_no=1, task_id="t1", verdict="pass", axes=None):
    normalised = []
    for item in findings:
        item = dict(item)
        if (item.get("severity") in review.BLOCKING_SEVERITIES
                and not item.get("assertion_ref")):
            item["assertion_ref"] = "a:1"
        if not item.get("evidence"):
            item["evidence"] = item.get("basis") or item.get("location") or "test evidence"
        normalised.append(item)
    payload = {"protocol": review.MINIMAL_PROTOCOL, "task-id": task_id, "round": round_no,
               "check-anchor": {"check_id": check_id, "check_anchor": anchor},
               "read-scope": ["pkg/**"],
               "axes": axes or {name: "pass" for name in review.REVIEW_AXES},
               "findings": normalised, "verdict": verdict}
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{review.REPORT_MARKER}\n\n```json\n{json.dumps(payload)}\n```\n", encoding="utf-8")
    return path


def make_task(root, *, complexity="light", check_result="pass", findings=(), dispositions=(),
              verdict="pass", cited=True, launches=None, rounds=None, acceptances=None,
              round_no=1):
    write_report(root, findings=findings, round_no=round_no)
    digest = records.file_digest(Path(root) / "review/round-1/review-zcode.md")
    reviews = {"imported": [{"round": round_no, "slot": "zcode", "agent": "zcode",
                             "report_path": "review/round-1/review-zcode.md",
                             "report_digest": digest,
                             "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}}],
               "dispositions": list(dispositions)}
    if launches is not None:
        reviews["launches"] = launches
    if rounds is not None:
        reviews["rounds"] = rounds
    if acceptances is not None:
        reviews["unknown_acceptances"] = acceptances
    if verdict:
        reviews["result"] = {"verdict": verdict, "round": round_no, "check_id": CHECK_ID,
                             "imported": ([{"slot": "zcode", "report_digest": digest}]
                                          if cited else [])}
        # R12（2026-12-12）：轮次台账是绑定判据（缺 `last_round` 按记录不可解析拒绝）。
        reviews.setdefault("last_round", round_no)
        # 当前格式每轮都固定证据集合（slot + report_digest）；旧记录缺它按不可核处理。
        reviews.setdefault("rounds", [{
            "round": round_no, "verdict": verdict, "check_id": CHECK_ID,
            "decided_at": "2026-01-01T00:00:00.000000Z",
            "slots": ["zcode"] if cited else [],
            "image": ({"zcode": digest} if cited else {}),
        }])
    return {"id": "t1", "title": "t", "plan": {"complexity": complexity},
            "check": {"id": CHECK_ID, "result": check_result,
                      "anchor": {"check_anchor": ANCHOR, "rule_version": RULE}},
            "reviews": reviews}


def anchor_patch(anchor=ANCHOR, error=None):
    value = {"error": error} if error else {"anchor": anchor, "parts": {}}
    return mock.patch.object(tasks_mod, "current_check_anchor", return_value=value)


def launch(round_no=1, cli_name="codex", slots=2, **extra):
    entry = {"round": round_no, "implementation_cli": cli_name,
             "slots": [{"slot": f"s{index + 1}"} for index in range(slots)]}
    entry.update(extra)
    return entry


class RepairScopeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = Ctx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    # 1：open_blocking 与 final_gate 的 unaddressed_blocking 逐项一致，且每条带 round
    def test_01_open_blocking_matches_gate(self):
        task = make_task(self.root, findings=[{"id": "f1", "severity": "blocking"}], verdict=None)
        scope = review.repair_scope(self.ctx, task)
        ok, code, facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_UNRESOLVED_BLOCKING")
        self.assertEqual(scope["open_blocking"], facts["unaddressed_blocking"])
        self.assertEqual({item["round"] for item in scope["open_blocking"]}, {1})

    # 2：binding 是子判定（fail + 未换代 + 摘要一致 ⇒ true）
    def test_02_binding_true_for_fail(self):
        task = make_task(self.root, verdict="fail",
                         findings=[{"id": "f1", "severity": "blocking"}])
        with anchor_patch():
            binding = gates.review_binding(self.ctx, task)
        self.assertTrue(binding["binding"], binding)
        self.assertEqual(binding["blockers"], [])

    # 3：空引用 ⇒ binding false（与门禁的独立拒绝一致）
    def test_03_binding_false_without_cited(self):
        task = make_task(self.root, cited=False)
        with anchor_patch():
            binding = gates.review_binding(self.ctx, task)
        self.assertFalse(binding["binding"])
        self.assertIn("no_cited_reports", binding["blockers"])

    # 4：check_valid 逐分支
    def test_04_check_valid_branches(self):
        cases = [
            ("rule_version", {"check": {"id": CHECK_ID, "result": "pass",
                                        "anchor": {"check_anchor": ANCHOR, "rule_version": "old"}}},
             None, "rule_version"),
            ("anchor_unavailable", {"check": {"id": CHECK_ID, "result": "pass",
                                              "anchor": {"check_anchor": ANCHOR, "rule_version": RULE}}},
             ("WF_CHECK_FAILED", {"reason": "no anchor"}), "anchor_unavailable"),
            ("invalidated", {"check": {"id": CHECK_ID, "result": "pass",
                                       "anchor": {"check_anchor": ANCHOR, "rule_version": RULE},
                                       "invalidated": {"at": "2026-11-11T00:00:00Z"}}},
             None, "invalidated"),
            ("result_not_pass", {"check": {"id": CHECK_ID, "result": "fail",
                                           "anchor": {"check_anchor": ANCHOR, "rule_version": RULE}}},
             None, "result_not_pass"),
            ("anchor_missing", {"check": {"id": CHECK_ID, "result": "pass",
                                          "anchor": {"rule_version": RULE}}},
             None, "anchor_missing"),
            ("anchor_drift", {"check": {"id": CHECK_ID, "result": "pass",
                                        "anchor": {"check_anchor": "sha256:old", "rule_version": RULE}}},
             None, "anchor_drift"),
        ]
        for name, overlay, error, blocker in cases:
            with self.subTest(name):
                task = make_task(self.root)
                task.update(overlay)
                with anchor_patch(error=error), \
                        mock.patch.object(gates, "check_result_problems", return_value=[]):
                    verdict = gates.check_validity(self.ctx, task)
                self.assertFalse(verdict["valid"])
                self.assertEqual(verdict["blockers"], [blocker])
        task = make_task(self.root)
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            self.assertTrue(gates.check_validity(self.ctx, task)["valid"])
        with anchor_patch(), mock.patch.object(gates, "check_result_problems",
                                               return_value=[{"reason": "x"}]):
            verdict = gates.check_validity(self.ctx, task)
        self.assertEqual(verdict["blockers"], ["structure_problems"])

    # 5：内容漂移 ⇒ C1 未满足且 blocker 是 anchor_drift
    def test_05_content_change_blocks_c1(self):
        task = make_task(self.root)
        with anchor_patch(anchor="sha256:changed"), \
                mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        self.assertFalse(scope["conclusion"]["check_valid"])
        self.assertIn("anchor_drift", scope["conclusion"]["check_blockers"])
        self.assertIn({"condition": "C1", "action": "rerun_check", "round": None}, scope["exits"])

    # 6：重查产生新 check ⇒ binding false 且 blocker 是 check_id_changed
    def test_06_new_check_unbinds(self):
        task = make_task(self.root)
        task["check"]["id"] = "c2"
        with anchor_patch(anchor="sha256:a2"), \
                mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        self.assertFalse(scope["conclusion"]["binding"])
        self.assertIn("check_id_changed", scope["conclusion"]["binding_blockers"])

    # 7：只有 accepted 清零；amended 不关闭且有 disposition 标注；rejected 同
    def test_07_only_resolved_and_invalid_close(self):
        """关闭只由 resolved/invalid 承担；旧取值不归一、不关闭。"""
        findings = [{"id": "f1", "severity": "blocking"}]
        for decision in ("resolved",):
            closed = make_task(self.root,
                               findings=findings,
                               dispositions=[{"round": 1, "slot": "zcode",
                                              "finding_id": "f1", "decision": decision,
                                              "reason": "已修复", "recheck_by": "pi"}])
            self.assertTrue(review.open_findings(self.ctx, closed)["blocking"], decision)
            closed["reviews"]["main_reviews"] = [{"round": 1, "finding_review": [
                {"finding_id": "f1", "slot": "zcode", "check": "verified"}]}]
            self.assertTrue(review.open_findings(self.ctx, closed)["blocking"], decision)
            closed["reviews"]["dispositions"][0]["check_id"] = CHECK_ID
            self.assertEqual(review.open_findings(self.ctx, closed)["blocking"], [], decision)
        # 误报/重分类（invalid，复核为 disputed）同样关闭
        invalid = make_task(self.root, findings=findings,
                            dispositions=[{"round": 1, "slot": "zcode",
                                           "finding_id": "f1", "decision": "invalid",
                                           "reason": "误报", "recheck_by": "pi"}])
        invalid["reviews"]["main_reviews"] = [{"round": 1, "finding_review": [
            {"finding_id": "f1", "slot": "zcode", "check": "disputed"}]}]
        self.assertEqual(review.open_findings(self.ctx, invalid)["blocking"], [])
        for decision, expected in (("deferred", "deferred"),
                                   ("rejected", "rejected"),
                                   ("accepted", None), ("amended", None)):
            task = make_task(self.root, findings=findings,
                             dispositions=[{"round": 1, "slot": "zcode",
                                            "finding_id": "f1", "decision": decision,
                                            "reason": "不关闭", "recheck_by": "pi"}])
            blocking = review.open_findings(self.ctx, task)["blocking"]
            self.assertEqual([item["finding_id"] for item in blocking], ["f1"], decision)
            if expected is not None:
                self.assertEqual(blocking[0]["disposition"], expected)

    # 8：fail + binding + 无 open blocking ⇒ C4 未满足；exits 含 relaunch_review / resume_inflight
    def test_08_fail_round_needs_pass(self):
        task = make_task(self.root, complexity="complex", verdict="fail",
                         launches=[launch(1, slots=1), launch(2, slots=2)])
        for agent in ("pi", "omega"):
            rel = f"review/round-2/review-{agent}.md"
            write_report(self.root, rel, round_no=2)
            task["reviews"]["imported"].append(
                {"round": 2, "slot": agent, "agent": agent, "report_path": rel,
                 "report_digest": records.file_digest(Path(self.root) / rel),
                 "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        actions = {(item["condition"], item["action"], item["round"]) for item in scope["exits"]}
        self.assertIn(("C4", "relaunch_review", None), actions)
        self.assertIn(("C4", "resume_inflight", 2), actions)
        self.assertNotIn(("C2", "record_disposition", None), actions)

    # 9 + 60：C3 按"**判定当时的证据集合**是否覆盖它"分两档（记录判据，不看文件现状）
    def test_09_c3_two_tiers(self):
        task = make_task(self.root, complexity="complex", verdict="pass", round_no=1)
        digest = task["reviews"]["imported"][0]["report_digest"]
        # 新式判定记录：该轮固定了证据集合（槽位 → 报告摘要）
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass", "check_id": CHECK_ID,
                                      "decided_at": "2026-11-11T00:00:00Z",
                                      "slots": ["zcode"], "image": {"zcode": digest}}]
        path = Path(self.root) / "review/round-1/review-zcode.md"
        path.unlink()
        with anchor_patch():
            # 判定当时就在证据集合里 → 文件丢失只是保管事实
            decided, undecided = review.split_unverifiable(self.ctx, task)
            self.assertEqual((len(decided), undecided), (1, []))
            self.assertEqual(review.exiting_evidence(self.ctx, task), [])
            # 判定之后才导入的报告（不在证据集合里）→ 与"它可读时进归档门禁"一致：仍按未判定处理
            write_report(self.root, "review/round-1/review-late.md", round_no=1)
            late = Path(self.root) / "review/round-1/review-late.md"
            task["reviews"]["imported"].append(
                {"round": 1, "slot": "late", "agent": "late",
                 "report_path": "review/round-1/review-late.md",
                 "report_digest": records.file_digest(late),
                 "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
            late.unlink()
            decided, undecided = review.split_unverifiable(self.ctx, task)
            self.assertEqual((len(decided), [item["slot"] for item in undecided]), (1, ["late"]))
            # 未判定轮（没有 pass 记录）→ 全部进 undecided（fail-closed）
            task["reviews"]["rounds"] = []
            task["reviews"].pop("result", None)
            decided, undecided = review.split_unverifiable(self.ctx, task)
            self.assertEqual((len(decided), len(undecided)), (0, 2))

    # 10：已判定轮的引用损坏只作事实（release_allowed 事实仍成立）；放行后离开 unverifiable
    def test_10_light_cited_damage_releasable(self):
        task = make_task(self.root, complexity="light")
        digest = task["reviews"]["imported"][0]["report_digest"]
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
            entry = scope["unverifiable"][0]
            self.assertTrue(entry["cited"])
            self.assertTrue(entry["release_allowed"])
            self.assertEqual(entry["cause"], "missing")
            # 已 pass 的轮次：进 `evidence_unavailable` 事实，不进 fail-closed 档
            self.assertEqual([item["round"] for item in scope["evidence_unavailable"]], [1])
            self.assertEqual(review.exiting_evidence(self.ctx, task), [])
            # C3 降为事实（R4）：不再产出"人裁放行"出口；不可核条目仍在 unverifiable 里，
            # 并随 status --short 的 `evidence_unavailable` 投影给人。
            self.assertNotIn("C3", {item["condition"] for item in scope["exits"]})
            self.assertNotIn("human_release", {item["action"] for item in scope["exits"]})
            task["reviews"]["unknown_acceptances"] = [
                {"batch": "b1", "round": 1, "slot": "zcode", "report_digest": digest,
                 "by": "human:x", "at": "now", "quote": "q", "source": "user-declared",
                 "waive_unknown_findings": True}]
            scope2 = review.repair_scope(self.ctx, task)
        self.assertTrue(scope2["unverifiable"][0]["released"])
        self.assertEqual(scope2["unverifiable"][0]["state"], "accepted-risk")
        self.assertEqual(review.exiting_evidence(self.ctx, task), [])

    # 11：三元组全等才匹配；撤销后恢复阻断
    def test_11_triple_match_and_revoke(self):
        task = make_task(self.root)
        digest = task["reviews"]["imported"][0]["report_digest"]
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        task["reviews"]["unknown_acceptances"] = [
            {"batch": "b1", "round": 1, "slot": "zcode", "report_digest": "sha256:other",
             "by": "human:x", "at": "now", "quote": "q", "source": "user-declared"}]
        with anchor_patch():
            self.assertFalse(review.repair_scope(self.ctx, task)["unverifiable"][0]["released"])
            task["reviews"]["unknown_acceptances"][0]["report_digest"] = digest
            self.assertTrue(review.repair_scope(self.ctx, task)["unverifiable"][0]["released"])
            task["reviews"]["unknown_acceptances"][0]["revoked"] = True
            self.assertFalse(review.repair_scope(self.ctx, task)["unverifiable"][0]["released"])

    # 12 + 27：决定文件 schema（digest 权威来源、四件套、waive 必填）
    def test_12_decision_schema(self):
        task = make_task(self.root)
        digest = task["reviews"]["imported"][0]["report_digest"]
        current = {(1, "zcode", digest): {"release_allowed": True, "cited": True}}
        good = {"round": 1, "slot": "zcode", "report_digest": digest, "quote": "q",
                "by": "human:x", "at": "2026-11-11T00:00:00Z", "source": "user-declared",
                "waive_unknown_findings": True}
        bad, accepted = review.acceptance_problems(task, {"batch": "b1", "acceptances": [good]}, current)
        self.assertEqual((bad, len(accepted)), ([], 1))
        for field in ("quote", "by", "at", "source"):
            item = dict(good)
            item[field] = ""
            bad, accepted = review.acceptance_problems(
                task, {"batch": "b1", "acceptances": [item]}, current)
            self.assertEqual(accepted, [])
        for mutate, reason in ((lambda item: item.update(report_digest="sha256:typo"), "report_digest"),
                               (lambda item: item.update(by="ai:x"), "by"),
                               (lambda item: item.pop("waive_unknown_findings"), "waive_unknown_findings")):
            item = dict(good)
            mutate(item)
            bad, accepted = review.acceptance_problems(
                task, {"batch": "b1", "acceptances": [item]}, current)
            self.assertEqual(accepted, [])
            self.assertTrue(any(problem.get("field") == reason
                                for entry in bad for problem in entry.get("problems") or []))
        # 不在当前 unverifiable 里 ⇒ 不做预放行
        bad, accepted = review.acceptance_problems(task, {"batch": "b1", "acceptances": [good]}, {})
        self.assertEqual(accepted, [])
        # complex 的引用证据不可放行（release_allowed == false）⇒ 拒绝（B2 强制，不只是展示）
        task["plan"]["complexity"] = "complex"
        bad, accepted = review.acceptance_problems(
            task, {"batch": "b1", "acceptances": [good]},
            {(1, "zcode", digest): {"release_allowed": False, "cited": True}})
        self.assertEqual(accepted, [])
        self.assertTrue(any("不可放行" in problem.get("reason", "")
                            for entry in bad for problem in entry.get("problems") or []))

    # 13：撤销后可重新批准；幂等只在「同键 ∧ 未撤销 ∧ 未消费」
    def test_13_revoke_then_reapprove(self):
        item = {"round": 1, "slot": "zcode", "report_digest": "sha256:d", "quote": "q",
                "by": "human:x", "at": "now", "source": "user-declared"}
        kept = []
        added, already = review.merge_acceptances(kept, [item], "b1", "t1")
        self.assertEqual((len(added), already), (1, []))
        added, already = review.merge_acceptances(kept, [item], "b2", "t2")
        self.assertEqual((added, len(already)), ([], 1))
        kept[0]["revoked"] = True
        added, already = review.merge_acceptances(kept, [item], "b3", "t3")
        self.assertEqual((len(added), already), (1, []))
        self.assertEqual(len(kept), 2)
        kept[1]["consumed"] = True
        self.assertEqual(review.active_acceptances({"reviews": {"unknown_acceptances": kept}}), [])

    # 14：恢复原字节 → 离开 unverifiable
    def test_14_restore_clears_unverifiable(self):
        task = make_task(self.root)
        path = Path(self.root) / "review/round-1/review-zcode.md"
        text = path.read_text(encoding="utf-8")
        path.unlink()
        with anchor_patch():
            self.assertEqual(len(review.repair_scope(self.ctx, task)["unverifiable"]), 1)
            path.write_text(text, encoding="utf-8")
            self.assertEqual(review.repair_scope(self.ctx, task)["unverifiable"], [])

    # 15 + 45：cause 三分只由 open_findings 产出，repair_scope 逐项一致
    def test_15_cause_three_way(self):
        task = make_task(self.root)
        path = Path(self.root) / "review/round-1/review-zcode.md"
        path.unlink()
        with anchor_patch():
            self.assertEqual(review.open_findings(self.ctx, task)["unavailable"][0]["cause"], "missing")
            scope = review.repair_scope(self.ctx, task)
            self.assertEqual([item["cause"] for item in scope["unverifiable"]], ["missing"])
            path.write_text("tampered", encoding="utf-8")
            self.assertEqual(review.open_findings(self.ctx, task)["unavailable"][0]["cause"], "changed")
            with mock.patch.object(records, "file_digest", side_effect=OSError("boom")):
                findings = review.open_findings(self.ctx, task)
        self.assertEqual(findings["unavailable"][0]["cause"], "unreadable")

    # 16：权限/IO 故障不崩；且 binding 只核**记录级**身份（文件现状只作事实）
    def test_16_read_failure_is_attributed(self):
        task = make_task(self.root)
        with anchor_patch(), mock.patch.object(records, "file_digest", side_effect=OSError("denied")):
            findings = review.open_findings(self.ctx, task)
            binding = gates.review_binding(self.ctx, task)
            decided, undecided = review.split_unverifiable(self.ctx, task)
        self.assertEqual(findings["unavailable"][0]["cause"], "unreadable")
        # 判定已完成（round 1 为 pass）：文件读不出是保管事实，不让结论失绑（R4）
        self.assertTrue(binding["binding"])
        self.assertEqual(binding["blockers"], [])
        self.assertEqual([item["cause"] for item in decided], ["unreadable"])
        self.assertEqual(undecided, [])

    # 17：并存无遮蔽：open_blocking 与未放行 unverifiable 同时出现
    def test_17_coexistence(self):
        task = make_task(self.root, complexity="complex")
        write_report(self.root, "review/round-1/review-pi.md",
                     findings=[{"id": "f1", "severity": "blocking"}])
        task["reviews"]["imported"].append(
            {"round": 1, "slot": "pi", "agent": "pi", "report_path": "review/round-1/review-pi.md",
             "report_digest": records.file_digest(Path(self.root) / "review/round-1/review-pi.md"),
             "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        self.assertTrue(scope["open_blocking"])
        self.assertTrue(scope["unverifiable"])
        actions = {item["action"] for item in scope["exits"]}
        self.assertIn("record_disposition", actions)
        # C3 不再是完成条件：不可核条目只作事实，不产出"找回原字节"出口。
        self.assertNotIn("restore_bytes", actions)
        self.assertTrue(scope["unverifiable"])

    # 18：light 不承担 C4（fail / unavailable / invalidated 都不产生"新审查"义务）
    def test_18_light_has_no_c4(self):
        for verdict in ("fail", "unavailable"):
            task = make_task(self.root, complexity="light", verdict=verdict)
            with anchor_patch():
                scope = review.repair_scope(self.ctx, task)
            self.assertFalse(scope["review_required"])
            self.assertFalse([item for item in scope["exits"] if item["condition"] == "C4"], verdict)

    # 19：light 的 C2 仍成立；C3 分档——"未判定轮 + 报告不可核"按 fail-closed 交回
    def test_19_light_c2_c3_apply(self):
        task = make_task(self.root, findings=[{"id": "f1", "severity": "blocking"}], verdict=None)
        ok, code, _facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertEqual((ok, code), (False, "WF_UNRESOLVED_BLOCKING"))
        task["reviews"]["dispositions"] = [{"round": 1, "slot": "zcode",
                                            "finding_id": "f1", "decision": "resolved",
                                            "reason": "ok", "recheck_by": "pi", "check_id": CHECK_ID}]
        task["reviews"]["main_reviews"] = [{"round": 1, "finding_review": [
            {"finding_id": "f1", "slot": "zcode", "check": "verified"}]}]
        with anchor_patch():
            # 正例：报告可核 + finding 已关闭 → 通过
            ok, code, _facts = gates.final_gate_nonstep(self.ctx, task)
            self.assertEqual((ok, code), (True, None))
            # 反例：同一轮还没判定、报告又不可核 → 说不清是否还有未关闭项，fail-closed
            (Path(self.root) / "review/round-1/review-zcode.md").unlink()
            ok, code, facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertEqual((ok, code), (False, "WF_REVIEW_INVALID"))
        self.assertEqual(facts["reason"], "unverifiable_evidence")
        self.assertTrue(any("human_release" in item for item in facts["exits"]),
                        "light 的可放行证据必须给 `human_release` 出口")

    # 20：不含"等待评审/待评审"类状态
    def test_20_no_waiting_state(self):
        task = make_task(self.root, complexity="complex", verdict="fail")
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        # `conditions` 是三条件（C1/C2/C4）的**唯一计算**（`review.conditions_for`）：
        # 两个 status 视图与 `exits_for` 都复用它，所以它属于事实集本身。
        self.assertEqual(set(scope), {"review_required", "rounds", "launches", "open_blocking",
                                      "unverifiable", "evidence_unavailable", "undecided",
                                      "conclusion", "conditions", "exits"})
        self.assertEqual(set(scope["conclusion"]), {
            "decided", "verdict", "round", "check_id", "binding", "binding_blockers",
            "check_valid", "check_blockers", "check_attempted", "stale_extra", "applicable"})
        self.assertFalse([key for key in scope if "status" in key or "state" in key])

    # 21：两个 status 视图共用同一个修复态投影：短视图只给四条件 + exits + 阻断，
    # 完整视图 = 同一份 + 明细（`cli._repair_scope_facts`）。详细程度不同，判据同源。
    def test_21_short_projection(self):
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1)])
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        precheck = {"ok": False, "blocking": [{"stage": "steps", "id": "task.sampled"}]}
        short = cli._repair_view(scope, precheck, ["acceptance"])
        self.assertEqual(set(short["conditions"]),
                         {"C1_check_valid", "C2_no_open_blocking", "C4_review_bound_pass"})
        self.assertIn("evidence_unavailable", short)
        self.assertEqual(short["exits"], scope["exits"])
        self.assertNotIn("launches", short)
        self.assertNotIn("conclusion", short)
        self.assertIn("launch_scope", short)
        self.assertEqual(short["blocking"], precheck["blocking"])
        self.assertEqual(short["unknown_acceptances"], ["acceptance"])   # #46：--short 也强制回显

    # 22：Check 失败阶段契约与实现一致（2026-11-28 人裁：改契约文本为实际模型）
    def test_22_check_fail_keeps_phase(self):
        states = protocol.states()
        transition = next(item for item in states.transitions if item.get("id") == "check")
        targets = [(item.get("status"), item.get("phase")) for item in transition.get("to") or []]
        self.assertEqual(targets, [("in_progress", "finish")])
        self.assertIn("不迁移阶段", transition.get("notes"))
        self.assertIn("失败不改变阶段", states.next_by_position["in_progress/check"])

    # 23：C4 未满足时 pause_for_human / abandon_task 始终出现，且 abandon 不是推荐
    def test_23_terminal_actions_always_listed(self):
        task = make_task(self.root, complexity="complex", verdict="fail")
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        actions = [item["action"] for item in scope["exits"]]
        self.assertIn("pause_for_human", actions)
        self.assertIn("abandon_task", actions)
        for item in scope["exits"]:
            self.assertEqual(set(item), {"condition", "action", "round"})

    # 25 / 47：exits 形状与单点产出
    def test_25_exits_shape_single_source(self):
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1)])
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        for item in scope["exits"]:
            self.assertEqual(set(item), {"condition", "action", "round"})
            self.assertIn(item["condition"], {"C1", "C2", "C3", "C4"})
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/review.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("def exits_for("), 1)
        self.assertNotIn('"preferred"', source)
        gates_source = (REPO / "docs/workflows/wf/payload/lib/wflib/gates.py").read_text(encoding="utf-8")
        self.assertNotIn("def exits_for", gates_source)

    # 26：无 launch 时不含 await_material/resume_inflight；槽位未到既不拦判定也不再给"等材料"出口
    def test_26_no_launch_no_resume(self):
        task = make_task(self.root, complexity="complex", verdict="fail")
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        actions = {item["action"] for item in scope["exits"]}
        self.assertFalse({"await_material", "resume_inflight"} & actions)
        task["reviews"]["launches"] = [launch(1, slots=2)]
        with anchor_patch():
            scope = review.repair_scope(self.ctx, task)
        # 只到一份报告时按已有报告判定，未到的槽位只进 advisory——
        # 因此不再产出"等材料"这一档出口；出口指向重发（判定后可补的报告要开新一轮）。
        actions = {item["action"] for item in scope["exits"]}
        self.assertNotIn("await_material", actions)
        self.assertIn("relaunch_review", actions)
        # R12（2026-12-12）：不声明份数即没有"还差几份"——`slots_not_arrived` 已退役。
        kinds = {item.get("kind"): item for item in scope["launches"][0]["advisory"]}
        self.assertNotIn("slots_not_arrived", kinds)

    # 28：共享函数二分，两通道不合并
    def test_28_channels_separate(self):
        task = make_task(self.root)
        with anchor_patch(anchor="sha256:other"):
            report_facts = review.review_report_problems(
                self.ctx, task, round_no=1, launch=launch(1),
                imported=task["reviews"]["imported"], anchor="sha256:other")
        self.assertEqual(report_facts["blockers"], ["anchor_stale"])
        # 2026-12-08：独立性（人数/同 CLI/同名）全部只作 advisory，不再有输入不成立的通道。
        advisory = review.review_independence_advisory(["codex"], {"codex"}, imported_count=2)
        self.assertEqual([item["kind"] for item in advisory],
                         ["single_reviewer", "implementer_overlap", "duplicate_reporter"])

    # 29：部分导入 + 硬失败 ⇒ blocked 含硬失败，不因材料未齐报空
    def test_29_partial_import_hard_failure(self):
        task = make_task(self.root)
        task["reviews"]["launches"] = [launch(1, slots=2)]
        with anchor_patch(anchor="sha256:other"), \
                mock.patch.object(review, "_current_anchor",
                                  return_value=("sha256:other", {})):
            facts = review.launch_facts(self.ctx, task)
        self.assertIn("anchor_stale", facts[0]["blocked"])

    # 30 + 42：发现式 2/3 可判；只到 1 位 ⇒ material_missing
    def test_30_discovered_two_of_three(self):
        task = make_task(self.root)
        digest = task["reviews"]["imported"][0]["report_digest"]
        task["reviews"]["launches"] = [launch(1, slots=3)]
        task["reviews"]["imported"].append({"round": 1, "slot": "pi", "agent": "pi",
                                            "report_path": "review/round-1/review-zcode.md",
                                            "report_digest": digest,
                                            "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        with anchor_patch():
            first = review.launch_facts(self.ctx, task)[0]
            self.assertNotIn("material_missing", first["blocked"])
            # R12（2026-12-12）：份数声明退役——没有"还差几份"这条 advisory。
            kinds = {item.get("kind"): item for item in first["advisory"]}
            self.assertNotIn("slots_not_arrived", kinds)
            task["reviews"]["imported"] = task["reviews"]["imported"][:1]
            second = review.launch_facts(self.ctx, task)[0]
            # 槽位未到不是阻断事实，而是 advisory（按已有报告照常判定）
            self.assertNotIn("material_missing", second["blocked"])
            kinds = {item.get("kind") for item in second["advisory"]}
            self.assertIn("single_reviewer", kinds)
            # R12（2026-12-12）：份数声明退役，不再有"槽位未到"这条 advisory。
            self.assertNotIn("slots_not_arrived", kinds)

    # 31：恢复后 findings 重新枚举，此前的 waive 不覆盖新 findings
    def test_31_waiver_does_not_cover_new_findings(self):
        task = make_task(self.root, findings=[{"id": "f1", "severity": "blocking"}])
        digest = task["reviews"]["imported"][0]["report_digest"]
        path = Path(self.root) / "review/round-1/review-zcode.md"
        saved = path.read_text(encoding="utf-8")
        path.unlink()
        task["reviews"]["unknown_acceptances"] = [
            {"batch": "b1", "round": 1, "slot": "zcode", "report_digest": digest,
             "by": "human:x", "at": "now", "quote": "q", "source": "user-declared"}]
        with anchor_patch():
            self.assertEqual(review.exiting_evidence(self.ctx, task), [])
            path.write_text(saved, encoding="utf-8")
            self.assertEqual(len(review.open_findings(self.ctx, task)["blocking"]), 1)
            write_report(self.root, findings=[{"id": "f1", "severity": "blocking"},
                                              {"id": "f2", "severity": "blocking"}])
            task["reviews"]["imported"][0]["report_digest"] = records.file_digest(path)
            self.assertEqual(len(review.open_findings(self.ctx, task)["blocking"]), 2)

    # 32 + 34：一次一事件：恢复即消费；再次损坏时旧放行不再生效
    def test_32_one_event_consumed(self):
        task = make_task(self.root)
        digest = task["reviews"]["imported"][0]["report_digest"]
        path = Path(self.root) / "review/round-1/review-zcode.md"
        saved = path.read_text(encoding="utf-8")
        path.unlink()
        task["reviews"]["unknown_acceptances"] = [
            {"batch": "b1", "round": 1, "slot": "zcode", "report_digest": digest,
             "by": "human:x", "at": "now", "quote": "q", "source": "user-declared"}]
        with anchor_patch():
            self.assertEqual(review.exiting_evidence(self.ctx, task), [])
            path.write_text(saved, encoding="utf-8")
            consumed = review.consume_recovered(self.ctx, task)
            self.assertEqual(len(consumed), 1)
            self.assertTrue(task["reviews"]["unknown_acceptances"][0]["consumed"])
            path.unlink()
            # 该轮已判定 pass：再次损坏只作事实（放行已 consumed），不再阻断归档
            self.assertEqual(review.exiting_evidence(self.ctx, task), [])
            scope = review.repair_scope(self.ctx, task)
            self.assertEqual(scope["unverifiable"][0]["state"], "consumed")
            self.assertEqual([item["round"] for item in scope["evidence_unavailable"]], [1])

    # 33：独立性提示与报告问题**分列**（矩阵 #28）；提示不含阻断字段
    def test_33_advisory_separate_from_report_problems(self):
        advisory = review.review_independence_advisory(["codex"], {"codex"}, imported_count=1)
        self.assertEqual([item["kind"] for item in advisory], ["single_reviewer", "implementer_overlap"])
        # 3 份同名报告只贡献 1 个身份：单审查者 + 同名（都只是提示）
        advisory = review.review_independence_advisory(["codex"], {"pi"}, imported_count=3)
        self.assertEqual([item["kind"] for item in advisory],
                         ["single_reviewer", "duplicate_reporter"])
        self.assertFalse([item for item in advisory if item.get("blockers")])

    # 35：decided 语义（无决策记录 ⇒ 未判定）
    def test_35_decided_semantics(self):
        task = make_task(self.root, complexity="complex", verdict=None)
        self.assertIsNone(review.latest_decision(task, 1))
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "fail", "check_id": CHECK_ID,
                                      "decided_at": "2026-11-11T00:00:00Z"},
                                     {"round": 1, "verdict": "pass", "check_id": CHECK_ID,
                                      "decided_at": "2026-11-11T02:00:00Z"}]
        self.assertEqual(review.latest_decision(task, 1)["verdict"], "pass")

    # 36 + 51：失效判定唯一落点是 binding 的轮次/证据校验（2026-12-11：CLI 变化不再是理由；
    # 2026-12-21 A2：空新轮不使旧 pass 失效，新轮有记录证据才拒绝）
    def test_36_invalidation_only_in_binding(self):
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/review.py").read_text(encoding="utf-8")
        self.assertNotIn('result_now["verdict"] = "invalidated"', source)
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1, "codex"), launch(2, "pi")])
        # R12（2026-12-12）：`last_round` 是唯一的最新轮判据（不再从 launches 推）。
        task["reviews"]["last_round"] = 2
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            binding = gates.review_binding(self.ctx, task)
        self.assertTrue(binding["binding"], binding)
        self.assertEqual(binding["blockers"], [])
        self.assertEqual(binding["facts"].get("basis"), "evidence_free_relaunch")
        self.assertEqual(task["reviews"]["result"]["verdict"], "pass")

    def test_36c_new_round_with_evidence_still_invalidates_old_pass(self):
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1, "codex"), launch(2, "pi")])
        task["reviews"]["last_round"] = 2
        task["reviews"]["imported"].append({
            "round": 2, "slot": "pi", "agent": "pi",
            "report_path": "review/round-2/review-pi.md",
            "report_digest": "sha256:" + "2" * 64,
            "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            binding = gates.review_binding(self.ctx, task)
        self.assertFalse(binding["binding"])
        self.assertEqual(binding["blockers"], ["stale_round"])
        self.assertEqual(binding["facts"].get("latest_evidence_rounds"), [2])
        self.assertEqual(task["reviews"]["result"]["verdict"], "pass")

    def test_36d_main_review_or_disposition_is_new_round_evidence(self):
        for key, entry in (
                ("main_reviews", {"round": 2, "verdict": "pass"}),
                ("dispositions", {"round": 2, "finding_id": "f1", "decision": "resolved"})):
            with self.subTest(key=key):
                task = make_task(self.root, complexity="complex", verdict="pass",
                                 launches=[launch(1, "codex"), launch(2, "pi")])
                task["reviews"]["last_round"] = 2
                task["reviews"].setdefault(key, []).append(entry)
                with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
                    binding = gates.review_binding(self.ctx, task)
                self.assertFalse(binding["binding"])
        self.assertEqual(binding["blockers"], ["stale_round"])
        self.assertEqual(binding["facts"].get("latest_evidence_rounds"), [2])

    def test_36d_post_pass_adoption_allows_empty_new_round(self):
        """A2 的空新轮不使旧 pass 失效，也不应阻断旧轮建议的采纳。"""
        task = make_task(
            self.root, complexity="complex", verdict="pass",
            findings=[{"id": "f1", "severity": "suggestion",
                       "statement": "建议调整命名", "evidence": "见 diff"}],
            launches=[launch(1, "codex"), launch(2, "pi")])
        task["reviews"]["last_round"] = 2
        task["reviews"]["rounds"][0]["anchor"] = {
            "check_id": CHECK_ID, "check_anchor": ANCHOR}
        result = tasks_mod.post_pass_adoption_precheck(
            self.ctx, task, {"round": 1, "finding_ids": ["f1"],
                             "basis": "只改了建议涉及的命名，无其它改动"})
        self.assertEqual(result["round"], 1)

    # 36b：实施 CLI 变化本身不再使旧结论失效
    def test_36b_cli_change_alone_does_not_invalidate(self):
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1, "codex")], round_no=1)
        task["reviews"]["last_round"] = 1
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            binding = gates.review_binding(self.ctx, task)
        self.assertTrue(binding["binding"], binding)
        self.assertEqual(binding["blockers"], [])

    # 37：D4 预检契约（不调 final_gate、evaluate 只传 rule_version、任何 missing 都阻断）
    def test_37_d4_contract(self):
        task = make_task(self.root)
        task["action"] = {"id": "a1", "state": "applying"}
        calls = {}

        def fake_nonstep(ctx, tsk, ignore_action_id=None):
            calls["ignore"] = ignore_action_id
            return True, None, {}

        def fake_evaluate(ctx, tsk, due, *, rule_version=None):
            calls["due"] = due
            calls["rule_version"] = rule_version
            return [{"id": "task.spec-loaded", "status": "completed", "code": None}]

        with mock.patch.object(gates, "final_gate_nonstep", side_effect=fake_nonstep), \
                mock.patch.object(gates, "evaluate", side_effect=fake_evaluate), \
                mock.patch.object(gates, "final_gate", side_effect=AssertionError("不得只调一次 final_gate")), \
                mock.patch.object(tasks_mod, "task_receipts", return_value=[]), \
                mock.patch("wflib.scope.classify_candidates",
                           return_value={"buckets": {"e": []}}), \
                mock.patch("wflib.scope.uncommitted_paths", return_value=[]):
            result = tasks_mod.archive_precheck(self.ctx, task)
        self.assertTrue(result["ok"], result)
        self.assertEqual(calls, {"ignore": "a1", "due": "before_archive", "rule_version": RULE})

    # 38：released 三条件（未撤销 **且** 未消费）
    def test_38_released_requires_active(self):
        task = make_task(self.root)
        digest = task["reviews"]["imported"][0]["report_digest"]
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        base = {"batch": "b", "round": 1, "slot": "zcode", "report_digest": digest,
                "by": "human:x", "at": "now", "quote": "q", "source": "user-declared"}
        with anchor_patch():
            for overlay, expected in (({}, True), ({"revoked": True}, False), ({"consumed": True}, False)):
                task["reviews"]["unknown_acceptances"] = [dict(base, **overlay)]
                self.assertEqual(
                    review.repair_scope(self.ctx, task)["unverifiable"][0]["released"], expected, overlay)

    # 39：消费写点三处（archive 预检前 / review-import / review-decide）
    def test_39_consume_write_points(self):
        review_src = (REPO / "docs/workflows/wf/payload/lib/wflib/review.py").read_text(encoding="utf-8")
        tasks_src = (REPO / "docs/workflows/wf/payload/lib/wflib/tasks.py").read_text(encoding="utf-8")
        self.assertEqual(review_src.count("        consume_recovered(ctx, task)\n"), 2)   # import + decide
        self.assertEqual(tasks_src.count("review_mod.consume_recovered(ctx, task)"), 1)   # archive 预检前
        self.assertEqual(review_src.count("def consume_recovered("), 1)

    # 40：存量回填：rounds 空时按 result 推断一条（inferred、decided_at=null）
    def test_40_legacy_result_without_rounds_is_not_inferred(self):
        task = make_task(self.root, verdict="pass")
        task["reviews"].pop("rounds", None)
        self.assertEqual(review.decision_rounds(task), [])
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass", "check_id": CHECK_ID,
                                      "decided_at": "2026-11-11T00:00:00Z"}]
        self.assertEqual(review.decision_rounds(task)[0]["round"], 1)

    # 43：inferred 属 rounds[]，不属于 launches[]
    def test_43_legacy_result_does_not_create_rounds(self):
        task = make_task(self.root, complexity="complex", verdict="pass", launches=[launch(1)])
        task["reviews"].pop("rounds", None)
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        self.assertEqual(scope["rounds"], [])
        self.assertNotIn("inferred", scope["launches"][0])

    # 44：release_allowed 随 complexity 漂移
    def test_44_release_allowed_drift(self):
        task = make_task(self.root, complexity="light")
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            self.assertTrue(review.repair_scope(self.ctx, task)["unverifiable"][0]["release_allowed"])
            task["plan"]["complexity"] = "complex"
            self.assertFalse(review.repair_scope(self.ctx, task)["unverifiable"][0]["release_allowed"])

    # 46：归档回显 + 抽样冻结集含放行记录
    def test_49_paused_action_interleaving(self):
        task = make_task(self.root, complexity="light", verdict=None)
        task["paused"] = True
        task["action"] = {"id": "a1", "state": "applying"}
        ok, code, facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertEqual((ok, code, facts), (False, "WF_ACTION_INCOMPLETE",
                                             {"action": "a1", "state": "applying"}))
        ok, code, facts = gates.final_gate_nonstep(self.ctx, task, ignore_action_id="a1")
        self.assertEqual((ok, code), (False, "WF_ACTION_INCOMPLETE"))
        self.assertEqual(facts.get("reason"), "task still paused or suspended")
        self.assertTrue(facts.get("paused"))
        self.assertTrue(facts.get("exits"))

    # 50：C3 分支位于 final_gate_nonstep 内（预检在提交前即可看到）
    def test_50_c3_two_tiers_inside_nonstep(self):
        """C3 在 nonstep 段内按"该轮是否已判定 pass"分两档（R4 + fail-closed）。"""
        # 已判定 pass：报告丢失只作事实
        decided_task = make_task(self.root, complexity="light", verdict="pass")
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            ok, code, facts = gates.final_gate_nonstep(self.ctx, decided_task)
        self.assertEqual((ok, code), (True, None))
        self.assertEqual([item["round"] for item in facts["evidence_unavailable"]], [1])
        self.assertEqual(facts["evidence_unavailable"][0]["cause"], "missing")
        # 未判定：同一份丢失证据必须阻断（否则已知缺陷会随文件消失而"消失"）
        open_task = make_task(self.root, complexity="light", verdict=None)
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            ok, code, facts = gates.final_gate_nonstep(self.ctx, open_task)
        self.assertEqual((ok, code), (False, "WF_REVIEW_INVALID"))
        self.assertEqual(facts["reason"], "unverifiable_evidence")
        self.assertEqual([item["round"] for item in facts["unverifiable"]], [1])

    # 16 的补充：摘要一致但正文结构坏了 → 归因为报告问题，status/预检不抛栈
    def test_16b_unparseable_report_is_attributed(self):
        task = make_task(self.root)
        path = Path(self.root) / "review/round-1/review-zcode.md"
        path.write_text("not a report", encoding="utf-8")
        task["reviews"]["imported"][0]["report_digest"] = records.file_digest(path)
        task["reviews"]["launches"] = [launch(1)]
        with anchor_patch(), \
                mock.patch.object(review, "_current_anchor", return_value=(ANCHOR, {})):
            facts = review.review_report_problems(
                self.ctx, task, round_no=1, launch=launch(1),
                imported=task["reviews"]["imported"], anchor=ANCHOR)
            scope = review.repair_scope(self.ctx, task)
        self.assertIn("report_invalid", facts["blockers"])
        self.assertIn("report_invalid", scope["launches"][0]["blocked"])

    # 58：launches[].blocked 只列事实 token
    def test_58_blocked_is_fact_tokens(self):
        task = make_task(self.root, complexity="complex")
        task["reviews"]["launches"] = [launch(1, slots=2)]
        with anchor_patch():
            blocked = review.launch_facts(self.ctx, task)[0]["blocked"]
        self.assertTrue(set(blocked) <= {"report_invalid", "anchor_stale"})
        self.assertFalse([token for token in blocked if ":" in token])

    # 59 + 61：C4 出口与 blocked/decided 一致；重判不设「check 换代」门槛
    def test_59_61_c4_exit_rules(self):
        task = make_task(self.root, complexity="complex", verdict="pass",
                         launches=[launch(1, "codex", slots=2), launch(2, "codex", slots=2)],
                         rounds=[{"round": 1, "verdict": "pass", "check_id": CHECK_ID,
                                  # 判定时的证据集合（判定后冻结）：只含 zcode
                                  "slots": ["zcode"],
                                  "image": {"zcode": "sha256:" + "0" * 64},
                                  "decided_at": "2026-11-11T00:00:00Z"}])
        write_report(self.root, "review/round-1/review-pi.md")
        task["reviews"]["imported"].append(
            {"round": 1, "slot": "pi", "agent": "pi", "report_path": "review/round-1/review-pi.md",
             "report_digest": records.file_digest(Path(self.root) / "review/round-1/review-pi.md"),
             "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        task["check"]["id"] = "c2"          # check 已换代（旧结论因此不绑定）
        with anchor_patch(anchor="sha256:a2"), \
                mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        actions = {(item["action"], item["round"]) for item in scope["exits"]}
        # 本夹具在**判定之后**又导入了第二份报告（evidence_drift 非空）：同轮重判必被拒，
        # 出口只剩 relaunch（2026-12-08 证据集合固定）。
        self.assertNotIn(("redecide_round", 1), actions)
        self.assertIn(("relaunch_review", None), actions)


class SkillDocTest(unittest.TestCase):
    """文档类断言（#48、#52–#57 与 #24 的提示口径）。"""

    def text(self, name):
        return (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")

    def test_48_c2_semantics(self):
        body = self.text("wf-review-action")
        # 判断语义留在 skill；处置取值拼写归 `wf help review-decide` 的 inputs（§1.1 单描述面）。
        # R5（2026-12-11）：关闭语义只由 resolved/invalid 承担，旧 accepted/amended 只作兼容读取。
        self.assertIn("只有 `resolved`（已修复/已核实）与 `invalid`（误报/重分类）会关闭", body)
        self.assertIn("不得写这两个值", body)
        self.assertIn("resolved", str(cli.COMMAND_HELP["review-decide"].get("inputs") or {}))

    def test_repair_side_questions_report_and_converges(self):
        # 2026-12-09：修复侧不照单执行——先质疑报告，再按根因收敛到关联面；
        # 不打补丁、不引入新问题、不遗留。口径完整论述在 wf-repair-loop 0 节。
        loop = self.text("wf-repair-loop")
        for needle in ("质疑，而不是执行", "修正收敛到关联面", "不打补丁", "不引入新问题", "不遗留"):
            self.assertIn(needle, loop)
        # 关闭出口按核实结论分档：verified 要自有证据，disputed 不要求修复证据。
        self.assertIn("误报/重分类用 `disputed` + 依据关闭", loop)
        # 关联面核对有停止条件；非阻塞建议按价值取舍，不逐条强制。
        self.assertIn("不要求穷举所有同类模式", loop)
        self.assertIn("未处理的会记进 `deferred_suggestions`", loop)
        action = self.text("wf-review-action")
        self.assertIn("待质疑", action)
        self.assertIn("按根因与关联面修", action)
        self.assertIn("误报/重分类走 `disputed` + 依据", action)
        # 通过后的建议取舍按价值判断；未处理项进 deferred_suggestions，不逐条补理由。
        self.assertIn("按价值判断本轮是否采纳", action)
        self.assertIn("不必逐条补理由", action)
        finish = self.text("wf-finish")
        self.assertIn("整体取舍建议", finish)

    def test_52_54_review_action_and_repair_loop(self):
        action = self.text("wf-review-action")
        # 2026-12-08：缺省轮次口径从"唯一未决轮"收口为"最新轮（必须未判定）"
        self.assertIn("最新轮", action)
        self.assertIn("已判定", action)     # 旧轮/已判定轮的下一步写在那里
        self.assertIn("误报写 `invalid`", action)
        loop = self.text("wf-repair-loop")
        for token in ("rerun_check", "record_disposition",
                      "resume_inflight", "redecide_round", "relaunch_review",
                      "pause_for_human", "abandon_task"):
            self.assertIn(token, loop)
        # C3 分档（R4/R8）：未判定档非空时给 `restore_bytes` / `human_release` 出口，
        # 被 pass 覆盖的那一档只列事实——文档必须写明这个区别。
        for token in ("restore_bytes", "human_release"):
            self.assertIn(token, loop)
        # `material_missing` 不再产出（2026-12-08 人裁）：文档不应再列一个永远不会出现的出口。
        self.assertNotIn("await_material", loop)
        self.assertIn("inferred", loop)
        self.assertIn("fail 轮重判看未关闭项", loop)
        self.assertIn("同轮重判可转 pass", loop)
        self.assertIn("你的否定只清 C2", loop)
        self.assertIn("stale_extra", loop)
        self.assertIn("不决定发起资格", loop)
        self.assertIn("核结论绑定当前 Check 且属于有效轮", loop)

    def test_d_implementation_agency_principle_and_validation_order(self):
        repo = REPO
        design = (repo / "docs" / "workflows" / "wf-framework-design.md").read_text(encoding="utf-8")
        mechanism = (repo / "docs" / "workflows" / "wf-framework-mechanism.md").read_text(
            encoding="utf-8")
        self.assertIn("实施/修正主体原则", design)
        self.assertIn("实施/修正主体原则", mechanism)
        self.assertIn("审查 agent", design)
        code_review = self.text("wf-code-review")
        self.assertIn("验证结果是证据", code_review)
        self.assertIn("--prepare", code_review)
        self.assertIn("--finalize", code_review)
        self.assertNotIn("结论必须先于正式结果固定", code_review)
        help_text = str(cli.COMMAND_HELP["task-check"].get("args") or {})
        self.assertIn("验证退出码/外部 review 报告不自动推导", help_text)

    def test_53_timing_table(self):
        action = self.text("wf-review-action")
        self.assertIn("处置时机与类型的对应", action)
        self.assertIn("误报 / 重分类", action)
        self.assertIn("已修复", action)

    def test_55_continue_finish_read_scope(self):
        for name in ("wf-continue", "wf-finish"):
            body = self.text(name)
            self.assertIn("repair_scope", body)
            self.assertIn("不要", body)
            self.assertIn("探路", body)

    def test_56_accept_unknown_skill(self):
        body = self.text("wf-review-accept-unknown")
        for needle in ("release_allowed", "降级", "未知 findings", "quote", "cause"):
            self.assertIn(needle, body)

    def test_57_stale_extra_judgement(self):
        self.assertIn("不并入旧轮结论", self.text("wf-repair-loop"))

    def test_24_c4_hint_accuracy(self):
        loop = self.text("wf-repair-loop")
        self.assertIn("正式判定会拒绝失效 Check", loop)
        self.assertIn("不存在“先重判”的合法路径", loop)


class CheckAttemptedExitTest(unittest.TestCase):
    """从未 Check 的对象不产生 rerun_check 死出口。"""

    def _facts(self, attempted):
        return {"conclusion": {"check_valid": False, "check_attempted": attempted},
                "open_blocking": [], "unverifiable": [], "review_required": False, "launches": []}

    def test_first_plan_has_no_rerun_check(self):
        self.assertEqual(review.exits_for(self._facts(False)), [])

    def test_existing_check_can_be_rerun(self):
        actions = [item["action"] for item in review.exits_for(self._facts(True))]
        self.assertIn("rerun_check", actions)


if __name__ == "__main__":
    unittest.main()


class SupersededRoundExitTest(unittest.TestCase):
    """2026-12-08 评审点：被新轮取代的未决轮不再给"继续审查"出口（判不了，只可显式留档）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.ctx = Ctx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_only_latest_undecided_round_offers_resume(self):
        task = make_task(self.root, complexity="complex", verdict="fail", round_no=2,
                         launches=[launch(1, slots=1), launch(2, slots=1)],
                         rounds=[{"round": 2, "verdict": "fail", "check_id": CHECK_ID,
                                  "slots": ["zcode"], "image": None,
                                  "decided_at": "2026-12-08T00:00:00Z"}])
        with anchor_patch(), mock.patch.object(gates, "check_result_problems", return_value=[]):
            scope = review.repair_scope(self.ctx, task)
        actions = {(item["action"], item["round"]) for item in scope["exits"]}
        self.assertNotIn(("resume_inflight", 1), actions)     # 第 1 轮已被第 2 轮取代
        self.assertIn(("relaunch_review", None), actions)


class LateReportBoundaryTest(unittest.TestCase):
    """判定之后才导入的报告：可读与否都不能改变"它有没有把缺陷带进归档门禁"。

    旧行为：可读的迟到报告里的 blocking 进 `open_findings` 阻断归档，文件被删后阻断消失——
    "删掉报告"就能让一份从未被审查的 blocking 消失。分档判据改成"是否在判定当时的证据集合里"。
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = Ctx(self.root)

    def _task(self):
        task = make_task(self.root, complexity="light", verdict="pass", round_no=1)
        digest = task["reviews"]["imported"][0]["report_digest"]
        task["reviews"]["rounds"] = [{"round": 1, "verdict": "pass", "check_id": CHECK_ID,
                                      "decided_at": "2026-11-11T00:00:00Z",
                                      "slots": ["zcode"], "image": {"zcode": digest}}]
        write_report(self.root, "review/round-1/review-late.md", round_no=1,
                     findings=[{"id": "f2", "severity": "blocking"}])
        late = Path(self.root) / "review/round-1/review-late.md"
        task["reviews"]["imported"].append(
            {"round": 1, "slot": "late", "agent": "late",
             "report_path": "review/round-1/review-late.md",
             "report_digest": records.file_digest(late),
             "anchor": {"check_id": CHECK_ID, "check_anchor": ANCHOR}})
        return task, late

    def test_readable_late_report_blocks_the_archive(self):
        task, _late = self._task()
        with anchor_patch():
            ok, code, facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertEqual((ok, code), (False, "WF_UNRESOLVED_BLOCKING"))
        self.assertEqual([item["finding_id"] for item in facts["unaddressed_blocking"]], ["f2"])

    def test_deleted_late_report_still_blocks(self):
        task, late = self._task()
        late.unlink()
        with anchor_patch():
            ok, code, facts = gates.final_gate_nonstep(self.ctx, task)
        self.assertEqual((ok, code), (False, "WF_REVIEW_INVALID"))
        self.assertEqual(facts["reason"], "unverifiable_evidence")
        self.assertEqual([item["slot"] for item in facts["unverifiable"]], ["late"])

    def test_cited_report_loss_stays_a_fact(self):
        task, late = self._task()
        late.unlink()
        (Path(self.root) / "review/round-1/review-zcode.md").unlink()
        with anchor_patch():
            decided, undecided = review.split_unverifiable(self.ctx, task)
        self.assertEqual([item["slot"] for item in decided], ["zcode"])
        self.assertEqual([item["slot"] for item in undecided], ["late"])
