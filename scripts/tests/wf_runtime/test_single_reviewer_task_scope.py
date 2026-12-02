"""P2：单 reviewer 残余风险接受的任务级持续有效（盲审 A 修，2026-11-30）。

历史：2026-11-22 三轮裁决④把接受按 (round, digest) 绑定——每轮重签。盲审指出
「接受少一个独立审查的漏检风险」不随轮变化，与 export 授权「任务+材料类持续有效」
（设计稿 §4.1"已有授权在同一范围内持续有效，不能每步重复请求"）同构。
本轮修订：同任务先前轮的人签接受在新轮判定时可直接复用（facts 标
single_reviewer_reused.from_round）；本轮新签优先；判定后不可替换的幂等语义保留。

记录层：single_reviewer_acceptance 落盘记录补 `task` 字段（digest 早已含 task，
写入侧本就该一致）；旧记录无 task 时按同任务处理（记录本身就长在该任务上）。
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
    def test_record_carries_task_for_task_scoped_reuse(self):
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


class PriorAcceptanceReuseTest(unittest.TestCase):
    """复用挑选逻辑（`reusable_single_acceptance` 是判定段与测试共用的唯一实现）。

    2026-12-01 盲审 #3：持续范围从「任务 id」收窄到「同一提交范围」——replan 扩面后
    旧接受不再自动覆盖新范围；范围无法确定时不复用（宁可重签一次）。
    """

    @staticmethod
    def _launch(round_no, paths):
        return {"round": round_no, "submitted_scope": {"diff": {"paths": paths}}}

    def _reviews(self, acceptances, launches):
        return {"single_reviewer_acceptances": acceptances, "launches": launches}

    def test_same_scope_prior_round_is_reused(self):
        reviews = self._reviews(
            [{"round": 1, "task": "t1", "attestation_digest": "sha256:a"}],
            [self._launch(1, ["a.py"]), self._launch(2, ["a.py"])])
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1])
        self.assertEqual([entry["round"] for entry in prior], [1])

    def test_expanded_scope_is_not_reused(self):
        reviews = self._reviews(
            [{"round": 1, "task": "t1", "attestation_digest": "sha256:a"}],
            [self._launch(1, ["a.py"]), self._launch(2, ["a.py", "b.py"])])
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1])
        self.assertEqual(prior, [])

    def test_unknown_scope_is_not_reused(self):
        reviews = self._reviews(
            [{"round": 1, "task": "t1", "attestation_digest": "sha256:a"}],
            [{"round": 1}, {"round": 2}])
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1])
        self.assertEqual(prior, [])

    def test_other_task_is_not_reused(self):
        reviews = self._reviews(
            [{"round": 1, "task": "t9", "attestation_digest": "sha256:b"}],
            [self._launch(1, ["a.py"]), self._launch(2, ["a.py"])])
        prior = review.reusable_single_acceptance(reviews, 2, "t1", reviews["launches"][1])
        self.assertEqual(prior, [])


if __name__ == "__main__":
    unittest.main()


class RevocationFilterTest(unittest.TestCase):
    """B3：撤回后的接受不再被复用；prior 过滤与标记不删除。"""

    def test_revoked_entry_is_excluded_from_prior(self):
        entries = [{"round": 1, "task": "t1", "attestation_digest": "sha256:a"},
                   {"round": 2, "task": "t1", "attestation_digest": "sha256:b", "revoked": True}]
        prior = [entry for entry in entries
                 if int(entry.get("round") or 0) != 3
                 and not entry.get("revoked")
                 and (not entry.get("task") or str(entry.get("task")) == "t1")]
        self.assertEqual([e["round"] for e in prior], [1])

    def test_current_round_entry_with_revoked_keeps_round_scope(self):
        # 本轮已有 revoked 条目：existing_single 仍按轮幂等比对（不误删）
        entries = [{"round": 2, "task": "t1", "attestation_digest": "sha256:b", "revoked": True}]
        current = [entry for entry in entries if int(entry.get("round") or 0) == 2]
        self.assertEqual(len(current), 1)


class ReuseRecordConsistencyTest(unittest.TestCase):
    """2026-11-30 盲审 ②-2：复用不得改写人签轮次/摘要。"""

    def _record(self):
        record, problems = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")
        self.assertEqual(problems, [])
        return record

    def test_reuse_keeps_signed_round_and_digest(self):
        signed = self._record()
        reused = review.reuse_single_acceptance(signed, 4, "t1")
        self.assertEqual(reused["round"], 1)                    # 人签轮次不写穿
        self.assertEqual(reused["attestation_digest"], signed["attestation_digest"])
        self.assertEqual(reused["reused_in_round"], 4)
        self.assertEqual(reused["task"], "t1")

    def test_reuse_record_covers_both_rounds(self):
        reused = review.reuse_single_acceptance(self._record(), 4, "t1")
        self.assertTrue(review._single_acceptance_in_round(reused, 1))
        self.assertTrue(review._single_acceptance_in_round(reused, 4))
        self.assertFalse(review._single_acceptance_in_round(reused, 2))

    def test_same_round_reuse_copy_is_not_prior_again(self):
        reused = review.reuse_single_acceptance(self._record(), 4, "t1")
        prior = [entry for entry in [reused]
                 if not review._single_acceptance_in_round(entry, 4)
                 and not entry.get("revoked")]
        self.assertEqual(prior, [])


class ReuseRevocationChainTest(unittest.TestCase):
    """撤回复用轮必须终止同一签名的全部复用（2026-11-30 盲审 1）。"""

    def _entries(self):
        signed = review.single_reviewer_acceptance(_decision(1, "t1"), 1, "t1")[0]
        copy2 = review.reuse_single_acceptance(signed, 2, "t1")
        copy3 = review.reuse_single_acceptance(signed, 3, "t1")
        other = review.single_reviewer_acceptance(_decision(5, "t1"), 5, "t1")[0]
        return [signed, copy2, copy3, other]

    def test_revoking_a_reuse_round_revokes_the_signature_and_all_copies(self):
        entries = self._entries()
        count = review.revoke_single_acceptances(entries, 3, by="human:x", at="now")
        self.assertEqual(count, 3)              # 原件 + reused_in_round 2/3
        self.assertTrue(all(entry.get("revoked") for entry in entries[:3]))
        self.assertFalse(entries[3].get("revoked"))  # 另一签名不受影响

    def test_revoked_signature_is_not_reused_in_later_round(self):
        entries = self._entries()
        review.revoke_single_acceptances(entries, 2, by="human:x", at="now")
        prior = [entry for entry in entries
                 if not review._single_acceptance_in_round(entry, 4)
                 and not entry.get("revoked")]
        # 只剩另一个签名（round 5 不在 round4 的缺省候选里，但此处只验证旧的 A 签名消失）
        self.assertTrue(all(entry.get("attestation_digest") != entries[0]["attestation_digest"]
                            for entry in prior))

    def test_revoke_unknown_round_returns_zero(self):
        self.assertEqual(review.revoke_single_acceptances(self._entries(), 9), 0)
