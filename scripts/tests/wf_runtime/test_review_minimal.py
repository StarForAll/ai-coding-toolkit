"""S2：最小审查报告/主会话复核的协议契约。"""

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import review  # noqa: E402


class MinimalReportTest(unittest.TestCase):
    def payload(self, **overrides):
        data = {"protocol": review.MINIMAL_PROTOCOL, "task-id": "t1", "round": 1,
                "check-anchor": {"check_id": "c1", "check_anchor": "sha256:x"},
                "read-scope": ["materials"],
                "verdict": "pass", "findings": []}
        data.update(overrides)
        return data

    def test_skeleton_uses_minimal_protocol(self):
        text = review.report_skeleton("t1", 1, {"id": "c1"}, "sha256:x")
        self.assertIn(review.MINIMAL_PROTOCOL, text)
        # 2026-12-08：骨架给 axes 占位（空 = 未覆盖）；不写也不拒判，但写了才算覆盖声明。
        self.assertIn('"axes"', text)
        self.assertIn('"conclusion": ""', text)
        # 2026-12-11：最小报告骨架必须给出读取边界；排除面不再由报告自报（R7）。
        self.assertIn('"read-scope"', text)
        self.assertNotIn('"excluded-scope"', text)

    def test_minimal_requires_read_scope_but_not_excluded_scope(self):
        payload = self.payload()
        payload.pop("read-scope")
        result = review.report_input_problems(payload)
        reasons = [item["reason"] for item in review.flatten_checks(result["checks"])]
        self.assertIn("minimal report missing read-scope", reasons)
        # R7：排除面由 launch/导入记录承载，报告不再自报。
        self.assertNotIn("minimal report missing excluded-scope", reasons)
        with_exclusion = self.payload(**{"excluded-scope": ["node_modules/**"]})
        problems = review.report_input_problems(with_exclusion)["checks"]["protocol"]
        self.assertTrue(any("excluded-scope" in item["reason"] for item in problems), problems)

    def test_minimal_read_scope_must_be_repo_relative(self):
        result = review.report_input_problems(self.payload(**{"read-scope": ["/etc/passwd"]}))
        reasons = [item["reason"] for item in review.flatten_checks(result["checks"])]
        self.assertIn("report read-scope must use project-relative paths", reasons)

    def test_minimal_read_scope_must_not_intersect_launch_exclusions(self):
        launch = {"exclusions": review.mandatory_exclusions()}
        result = review.report_input_problems(
            self.payload(**{"read-scope": [".env"]}), launch=launch)
        reasons = [item["reason"] for item in review.flatten_checks(result["checks"])]
        self.assertIn("report read-scope intersects the launch exclusions", json.dumps(reasons))

    def test_minimal_read_scope_must_stay_in_launch_readable_scope(self):
        """最小报告也受 launch 可读面约束（此前只有完整协议核这一项）。"""
        launch = {"readable_scope": {"business_code": [], "spec": [], "prd": None,
                                     "artifacts": []},
                  "exclusions": review.mandatory_exclusions()}
        result = review.report_input_problems(
            self.payload(**{"read-scope": ["pkg/readme.md"]}), launch=launch)
        reasons = [item["reason"] for item in review.flatten_checks(result["checks"])]
        self.assertIn("report read-scope is outside the launch readable_scope", reasons)

    def test_valid_minimal_report_has_no_problems(self):
        result = review.report_input_problems(self.payload())
        self.assertEqual(review.flatten_checks(result["checks"]), [])
        self.assertEqual(result["verdict"], "pass")

    def test_minimal_requires_evidence_and_unique_ids(self):
        result = review.report_input_problems(self.payload(findings=[
            {"id": "f1", "severity": "blocking", "statement": "x"},
            {"id": "f1", "severity": "suggestion", "statement": "y", "evidence": "z"},
        ]))
        reasons = [item["reason"] for item in review.flatten_checks(result["checks"])]
        self.assertIn("finding requires evidence", reasons)
        self.assertIn("finding id must be unique", reasons)

    def test_retired_materials_field_is_rejected(self):
        """R4（2026-12-12）：材料身份退役——当前最小协议不接受 `materials` 字段。"""
        result = review.report_input_problems(self.payload())
        self.assertEqual(review.flatten_checks(result["checks"]), [])
        self.assertNotIn("materials", result["checks"])
        legacy = self.payload()
        legacy["materials"] = {"identity": "sha256:" + "a" * 64}
        problems = review.flatten_checks(review.report_input_problems(legacy)["checks"])
        self.assertTrue(any("materials" in item["reason"] for item in problems), problems)

    def test_minimal_axes_are_normalized_for_internal_decide(self):
        normalized = review.normalize_minimal_report(self.payload())
        self.assertEqual(set(normalized["axes"]), set(review.REVIEW_AXES))

    def test_old_protocol_report_is_not_read_as_findings(self):
        import tempfile
        from wflib import records

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "review/round-1/review-pi.md")
            path.parent.mkdir(parents=True)
            body = self.payload(protocol="wf-review-v1", findings=[
                {"id": "f1", "severity": "blocking", "statement": "x",
                 "evidence": "y", "assertion_ref": "a1"}], verdict="fail")
            path.write_text(review.REPORT_MARKER + "\n```json\n"
                            + json.dumps(body, ensure_ascii=False) + "\n```\n",
                            encoding="utf-8")
            task = {"id": "t1", "reviews": {
                "imported": [{"round": 1, "slot": "pi", "agent": "pi",
                              "report_path": "review/round-1/review-pi.md",
                              "report_digest": records.file_digest(path),
                              "anchor": {"check_anchor": "sha256:x"}}],
                "dispositions": []}}
            ctx = type("Ctx", (), {"root": tmp})()
            result = review.open_findings(ctx, task)
            self.assertEqual(result["blocking"], [])
            self.assertEqual(result["unavailable"][0]["cause"], "unreadable")
            self.assertIn("unsupported protocol", result["unavailable"][0]["reason"])


class MinimalMainReviewTest(unittest.TestCase):
    """最小主会话复核：采信（`adopt`）是主会话的语义判断，机制只执行它声明的结果。

    历史缺口：不写 `report_review` 时机制默认 `reliance=primary`，报告声明的轴全部计入覆盖，
    主会话不必表达采信也能产 pass——机制替 AI 做了"采不采信"的判断。
    现在 `adopt` 缺省 = 不采信：报告轴不贡献覆盖，未声明轴走缺口通道。
    """

    def _validate(self, **payload_overrides):
        payload = {"protocol": review.MINIMAL_MAIN, "task": "t1", "round": 1,
                   "findings": [], "verdict": "pass"}
        payload.update(payload_overrides)
        return review.validate_main_review(
            payload, task_id="t1", round_no=1,
            imported=[{"slot": "s1"}, {"slot": "s2"}], findings=[],
            open_blocking=[], axis_reports={
                slot: {axis: {"conclusion": "pass", "basis": "minimal"}
                       for axis in review.REVIEW_AXES}
                for slot in ("s1", "s2")}, by="main")

    def test_undeclared_adoption_does_not_borrow_report_coverage(self):
        record, problems, semantic = self._validate()
        self.assertEqual(problems, [])
        self.assertEqual(semantic, [])
        self.assertEqual(record["coverage"]["uncovered"], list(review.REVIEW_AXES))
        self.assertEqual(set(record["coverage"]["report_reliance"].values()), {"none"})

    def test_adopt_all_covers_report_axes(self):
        record, problems, _semantic = self._validate(adopt="all")
        self.assertEqual(problems, [])
        self.assertEqual(record["coverage"]["uncovered"], [])
        self.assertEqual(set(record["coverage"]["report_reliance"].values()), {"primary"})

    def test_adopt_subset_only_covers_listed_reports(self):
        record, problems, _semantic = self._validate(adopt=["s1"])
        self.assertEqual(problems, [])
        self.assertEqual(record["coverage"]["report_reliance"], {"s1": "primary", "s2": "none"})
        self.assertEqual(record["coverage"]["uncovered"], [])

    def test_adopt_none_is_explicit_and_equivalent_to_undeclared(self):
        record, problems, _semantic = self._validate(adopt="none")
        self.assertEqual(problems, [])
        self.assertEqual(set(record["coverage"]["report_reliance"].values()), {"none"})

    def test_adopt_unknown_slot_is_rejected(self):
        _record, problems, _semantic = self._validate(adopt=["s9"])
        self.assertTrue(any(item.get("unknown") == ["s9"] for item in problems), problems)

    def test_adopt_invalid_shape_is_rejected(self):
        _record, problems, _semantic = self._validate(adopt={"s1": "primary"})
        self.assertTrue(any("adopt must be" in item.get("reason", "") for item in problems), problems)

    def test_explicit_report_review_wins_over_adopt(self):
        record, problems, _semantic = self._validate(
            adopt="none",
            report_review=[{"slot": "s1", "reliance": "primary", "notes": "逐报告写理由"},
                           {"slot": "s2", "reliance": "none", "notes": "不采信"}])
        self.assertEqual(problems, [])
        self.assertEqual(record["coverage"]["report_reliance"], {"s1": "primary", "s2": "none"})


if __name__ == "__main__":
    unittest.main()
