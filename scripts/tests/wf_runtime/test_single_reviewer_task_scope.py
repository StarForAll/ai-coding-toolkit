"""单 reviewer 残余风险接受：**留痕记录**的形态、撤回链与"不复活"（2026-12-08 重写）。

历史：2026-11-22 三轮裁决④把接受按 (round, digest) 绑定；2026-11-30 起又扩成"同任务
先前轮复用"。2026-12-08 起人数不再参与判定，接受记录退为**纯留痕**：判定不消费它，
因此跨轮复用机制（`reusable_single_acceptance` / `reuse_single_acceptance`）随之删除。

本文件现在只核三条仍然成立的契约：
1. `single_reviewer_acceptance` 是形状/对象校验的唯一实现（记录带 task，轮次/任务不符即拒）；
2. 撤回按 `attestation_digest` 把同一签名的原件与全部副本一起标记，只标记不删除；
3. 撤回后重新提交**同一份签名**不会复活该接受——`decide` 只如实回显撤回态。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


def _decision(round_no=1, task="t1"):
    return {"by": "human:x", "at": "2026-11-25T00:00:00Z",
            "quote": "人接受单 reviewer 残余风险", "source": "user-declared",
            "residual_risk": "少一个独立审查的漏检风险", "round": round_no, "task": task}


class AcceptanceRecordShapeTest(unittest.TestCase):
    def test_record_carries_task_and_round(self):
        record, problems = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")
        self.assertEqual(problems, [])
        self.assertEqual(record["task"], "t1")
        self.assertEqual(record["round"], 1)

    def test_wrong_task_decision_is_rejected(self):
        _record, problems = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t2")
        self.assertTrue(any("task does not match" in item["reason"] for item in problems))

    def test_wrong_round_decision_is_rejected(self):
        _record, problems = review.single_reviewer_acceptance(_decision(2, "t1"), 1, "t1")
        self.assertTrue(any("round does not match" in item["reason"] for item in problems))

    def test_missing_residual_risk_is_rejected(self):
        decision = _decision(1, "t1")
        decision["residual_risk"] = ""
        _record, problems = review.single_reviewer_acceptance(decision, 1, "t1")
        self.assertTrue(any("residual_risk" in item["reason"] for item in problems))


class RevocationChainTest(unittest.TestCase):
    """撤回按签名标记：同一 `attestation_digest` 的原件与历史复用副本一起 revoked。"""

    def _entries(self):
        signed = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")[0]
        # 旧版本可能留下 `reused_in_round` 副本（当前不再产生）：撤回仍须覆盖它们。
        copy2 = dict(signed, reused_in_round=2)
        copy3 = dict(signed, reused_in_round=3)
        other = review.single_reviewer_acceptance(_decision(5, "t1"), 5, "t1")[0]
        return [signed, copy2, copy3, other]

    def test_revoking_one_round_revokes_the_signature_and_all_copies(self):
        entries = self._entries()
        count = review.revoke_single_acceptances(entries, 3, by="human:x", at="now")
        self.assertEqual(count, 3)                       # 原件 + reused_in_round 2/3
        self.assertTrue(all(entry.get("revoked") for entry in entries[:3]))
        self.assertFalse(entries[3].get("revoked"))      # 另一签名不受影响
        self.assertTrue(all(entry.get("revoked_at") == "now" for entry in entries[:3]))

    def test_revoked_entries_are_still_there(self):
        entries = self._entries()
        review.revoke_single_acceptances(entries, 1, by="human:x", at="now")
        self.assertEqual(len(entries), 4)                # 只标记不删除（审计留痕）
        self.assertTrue(all(entry.get("attestation_digest") for entry in entries[:3]))

    def test_revoke_unknown_round_returns_zero(self):
        self.assertEqual(review.revoke_single_acceptances(self._entries(), 9), 0)

    def test_revoke_is_idempotent(self):
        entries = self._entries()
        self.assertEqual(review.revoke_single_acceptances(entries, 1, by="a", at="now"), 3)
        self.assertEqual(review.revoke_single_acceptances(entries, 1, by="a", at="later"), 0)


class NoRevivalTest(unittest.TestCase):
    """撤回后同一份签名重交：不复活（记录仍是 revoked，判定只回显撤回态）。"""

    @staticmethod
    def _resubmit(entries, decision, round_no):
        accept, problems = review.single_reviewer_acceptance(decision, round_no, "t1")
        assert problems == [], problems
        same = next((entry for entry in entries
                     if review._single_acceptance_in_round(entry, round_no)
                     and entry.get("attestation_digest") == accept["attestation_digest"]), None)
        return accept, same

    def test_same_signature_after_revoke_matches_the_revoked_record(self):
        entries = [review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")[0]]
        review.revoke_single_acceptances(entries, 1, by="human:x", at="now")
        accept, same = self._resubmit(entries, _decision(1, "t1"), 1)
        self.assertIsNotNone(same)                       # 命中旧记录（不会被追加成第二条）
        self.assertEqual(same["attestation_digest"], accept["attestation_digest"])
        self.assertTrue(same.get("revoked"))
        self.assertEqual(len(entries), 1)

    def test_new_round_signature_is_a_distinct_record(self):
        entries = [review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")[0]]
        review.revoke_single_acceptances(entries, 1, by="human:x", at="now")
        accept, same = self._resubmit(entries, _decision(2, "t1"), 2)
        self.assertIsNone(same)                          # 新轮是新记录（round 进摘要）
        entries.append(accept)
        self.assertEqual(len(entries), 2)
        self.assertFalse(entries[1].get("revoked"))


class StatusProjectionTest(unittest.TestCase):
    """`review-status` 的接受留痕三态：有效 / 已撤回 / 没有——撤回后不得再显示"已接受"。"""

    ANCHOR = "sha256:" + "a" * 64

    def setUp(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock

        from wflib import records

        self._json, self._os, self._mock, self._records = json, os, mock, records
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        # 一份已导入报告，让槽位与人数投影成立（单 report → reviewers 只有一个）
        relative = "review/round-1/review-codex.md"
        path = Path(self.root) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        body = {"protocol": "wf-review-v1", "task-id": "t1", "round": 1,
                "review-time": "2026-12-08T00:00:00.000000Z", "review-focus": "x",
                "check-anchor": {"check_id": "c1", "check_anchor": self.ANCHOR},
                "read-scope": ["pkg/**"],
                "excluded-scope": ["node_modules/**", ".env", "*.pem", ".codex/**", "../**", ".wf/tasks/**"],
                "axes": {name: {"conclusion": "pass", "basis": "b"} for name in review.REVIEW_AXES},
                "findings": [], "verdict": "pass"}
        path.write_text(review.REPORT_MARKER + "\n\n```json\n"
                        + json.dumps(body, ensure_ascii=False) + "\n```\n", encoding="utf-8")
        self.task = {"id": "t1", "reviews": {
            "launches": [{"round": 1, "implementation_cli": "dsh",
                          "slots": [{"slot": "codex", "reviewer_cli": "codex"}]}],
            "imported": [{"round": 1, "slot": "codex", "agent": "codex",
                          "report_path": relative,
                          "report_digest": records.file_digest(path),
                          "anchor": {"check_anchor": self.ANCHOR}}],
            "dispositions": []}}

    def tearDown(self):
        self._tmp.cleanup()

    def status(self):
        from types import SimpleNamespace

        with self._mock.patch.object(review, "_current_anchor", return_value=(self.ANCHOR, {})), \
                self._mock.patch.object(review, "staging_root",
                                        lambda _ctx, _task: self._os.path.join(self.root, "staging")):
            return review.status_of_round(SimpleNamespace(root=self.root), self.task, 1)

    def _accept(self, **extra):
        record, problems = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")
        self.assertEqual(problems, [])
        return dict(record, **extra)

    def test_no_acceptance_shows_hint_only(self):
        projection = self.status()["single_reviewer"]
        self.assertFalse(projection["accepted"])
        self.assertNotIn("revoked", projection)

    def test_active_acceptance_is_projected(self):
        self.task["reviews"]["single_reviewer_acceptances"] = [self._accept()]
        projection = self.status()["single_reviewer"]
        self.assertTrue(projection["accepted"])
        self.assertTrue(projection["attestation_digest"].startswith("sha256:"))

    def test_revoked_acceptance_shows_revoked_not_accepted(self):
        self.task["reviews"]["single_reviewer_acceptances"] = [
            self._accept(revoked=True, revoked_at="2026-12-08T00:00:00Z", revoked_by="human:x")]
        projection = self.status()["single_reviewer"]
        self.assertFalse(projection["accepted"])
        self.assertTrue(projection["revoked"])
        self.assertEqual(projection["revoked_by"], "human:x")


if __name__ == "__main__":
    unittest.main()
