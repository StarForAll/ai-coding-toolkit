"""`run finish` 必须承认 advance 已合法落盘的 deferred→skipped（P1-2）。

防的失败：`advance` 按 `skip.decision_point` 的首项把 deferred 步骤落盘为
`skipped`（`decision_source=decision`），`finish` 却从创建输入重算适用性，
`deferred` 不等于 `skipped`，于是把合法步骤判成 `illegal_skips`，实例只能
异常终止。创建时已表态的 `skipped` 与无有效决定的 skipped 保持原判。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs  # noqa: E402

STEP = {
    "id": "opt", "type": "task", "title": "可选", "required": False,
    "skip": {"condition": "本次不需要", "decision_point": "skip-opt",
             "downstream": []},
    "human_points": [{"id": "skip-opt", "question": "是否略过？",
                      "choices": ["skip", "execute"]}],
}


def _result(**overrides):
    # 与 advance 实际落盘同形：decision 是选项字符串，完整答复在 decision_detail。
    result = {"kind": "skipped", "decision": "skip",
              "decision_detail": {"choice": "skip", "subject": "skip-opt"},
              "decision_point": "skip-opt", "decision_source": "decision"}
    result.update(overrides)
    return result


class FinishSkipTest(unittest.TestCase):
    def test_deferred_decision_skip_is_allowed(self):
        self.assertTrue(runs._skipped_result_allowed(STEP, _result()))
        self.assertEqual(runs._allowed_result_kinds(STEP, "deferred", _result()),
                         ("skipped", "satisfied"))

    def test_creation_skip_is_allowed(self):
        result = _result(decision=None, decision_source="creation")
        self.assertTrue(runs._skipped_result_allowed(STEP, result))
        self.assertEqual(runs._allowed_result_kinds(STEP, "deferred", result),
                         ("skipped", "satisfied"))

    def test_non_first_choice_is_not_a_skip(self):
        result = _result(decision="execute",
                         decision_detail={"choice": "execute"})
        self.assertFalse(runs._skipped_result_allowed(STEP, result))
        self.assertEqual(runs._allowed_result_kinds(STEP, "deferred", result),
                         ("satisfied",))

    def test_legacy_decision_does_not_settle_deferred_step(self):
        for result in (_result(decision={"choice": "skip"}, decision_detail=None),
                       _result(decision=None)):
            with self.subTest(result=result):
                self.assertFalse(runs._skipped_result_allowed(STEP, result))
                self.assertEqual(runs._allowed_result_kinds(STEP, "deferred", result),
                                 ("satisfied",))

    def test_missing_decision_source_is_not_accepted(self):
        result = _result()
        result.pop("decision_source")
        self.assertFalse(runs._skipped_result_allowed(STEP, result))

    def test_required_step_is_not_skippable(self):
        required = dict(STEP, required=True, skip=None)
        self.assertFalse(runs._skipped_result_allowed(required, _result()))

    def test_creation_declared_skip_still_works(self):
        self.assertEqual(runs._allowed_result_kinds(STEP, "skipped", {}),
                         ("skipped", "satisfied"))


if __name__ == "__main__":
    unittest.main()
