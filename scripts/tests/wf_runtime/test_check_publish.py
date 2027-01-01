"""Check 发布与消费同条件（2026-11-28 外审 A1-3）。

区分力：
- 双轴 pass 缺 basis 在准备段即被拒（不需要先跑长验证）；
- 定稿段发布 pass 前复用 `check.validate_check_result`，不写一个 Finish 会拒的记录；
- 锁外执行期间 notes 变化 → `WF_CHECK_STALE`。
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

from wflib import check as check_mod, tasks  # noqa: E402


def _write_notes(data):
    handle, path = tempfile.mkstemp(suffix="-review-notes.json")
    os.close(handle)
    with open(path, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    return path


def _state(notes_path=None, internal_review=None, digest=None):
    return {
        "anchor": "sha256:" + "a" * 64,
        "plan": {"verifications": []},
        "decisions": [],
        "started": "2026-11-28T00:00:00.000000Z",
        "scan_before": [],
        "scope_facts": {"buckets": {key: [] for key in "abcdef"},
                        "external_changes": [], "governance": []},
        "coverage": {},
        "governance_violations": [],
        "parts": {"paths_digest": "sha256:" + "b" * 64,
                  "content_digest": "sha256:" + "c" * 64},
        "review_notes_path": notes_path,
        "internal_review": internal_review,
        "review_notes_problem": None,
        "review_notes_digest": digest,
        "exclusion_records": [],
        "step_contract": {"problems": []},
    }


class ReviewNotesTest(unittest.TestCase):
    def test_pass_without_basis_is_rejected(self):
        path = _write_notes({"check_anchor": "sha256:" + "a" * 64,
                             "content_digest": "sha256:" + "a" * 64,
                             "standard": {"conclusion": "pass"},
                             "requirement": {"conclusion": "pass"}})
        review, problem = check_mod._parse_review_notes(path)
        self.assertIsNotNone(review)
        self.assertIn("lacks basis", problem["reason"])
        self.assertEqual(review["mode"], "not_required")
        self.assertEqual(review["notes_problem"], problem)
        self.assertNotIn("standard", review)
        self.assertNotIn("requirement", review)
        os.unlink(path)

    def test_pass_with_basis_is_accepted(self):
        path = _write_notes({"check_anchor": "sha256:" + "a" * 64,
                             "content_digest": "sha256:" + "a" * 64,
                             "standard": {"conclusion": "pass", "basis": "spec 条款"},
                             "requirement": {"conclusion": "pass", "basis": "PRD"}})
        review, problem = check_mod._parse_review_notes(path)
        self.assertIsNone(problem)
        self.assertEqual(review["standard"]["basis"], "spec 条款")
        os.unlink(path)


class ExecuteModesTest(unittest.TestCase):
    """两段式准备只跑 argv；定稿再按当前答复重算 manual。"""

    def test_prepare_skips_manual_and_finalize_only_manual(self):
        import tempfile
        from types import SimpleNamespace

        root = Path(tempfile.mkdtemp())
        (root / ".wf" / "tasks" / "t1").mkdir(parents=True)
        (root / ".wf" / "tasks" / "t1" / "task.json").write_text("{}", encoding="utf-8")
        ctx = SimpleNamespace(root=str(root))
        task = {"id": "t1", "plan": {"verifications": [
            {"id": "v1", "invocation": {"kind": "manual", "criterion": "看"},
             "consume_at": "check"}]}, "execution": {}}
        state = {"anchor": "sha256:" + "a" * 64, "decisions": [],
                 "parts": {"content_digest": "sha256:" + "b" * 64},
                 "started": "2026-12-03T00:00:00.000000Z"}
        self.assertEqual(check_mod.run_check_execute(ctx, task, state, skip_manual=True), [])
        manual = check_mod.run_check_execute(ctx, task, state, only_manual=True)
        self.assertEqual([item["verification_id"] for item in manual], ["v1"])


class PreparedCheckTest(unittest.TestCase):
    """两段式 Check：同一锚点/内容才复用，任一变化都判 stale。"""

    def test_matching_prepared_is_reused(self):
        prepared = {"anchor": "A", "content_digest": "C", "commands": []}
        state = {"anchor": "A", "parts": {"content_digest": "C"}}
        self.assertTrue(tasks._prepared_check_matches(prepared, state))

    def test_changed_anchor_is_stale(self):
        prepared = {"anchor": "A", "content_digest": "C", "commands": []}
        state = {"anchor": "B", "parts": {"content_digest": "C"}}
        self.assertFalse(tasks._prepared_check_matches(prepared, state))

    def test_changed_content_is_stale(self):
        prepared = {"anchor": "A", "content_digest": "C", "commands": []}
        state = {"anchor": "A", "parts": {"content_digest": "D"}}
        self.assertFalse(tasks._prepared_check_matches(prepared, state))


class ScopeParseTest(unittest.TestCase):
    """准备段解析 notes：缺 basis 不进入锁外执行。"""

    def _scope(self, notes_path, coverage=None):
        ctx = mock.Mock(root="/tmp/x")
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": []},
                "execution": {}, "check": {}}
        with mock.patch.object(check_mod, "_receipts", return_value=[]), \
                mock.patch.object(check_mod.scope, "classify_candidates",
                                  return_value={"buckets": {key: [] for key in "abcdef"},
                                                "candidates": [], "touch_paths": []}), \
                mock.patch.object(check_mod.scope, "external_changes", return_value=({}, [])), \
                mock.patch.object(check_mod.scope, "delivery_set",
                                  return_value={"buckets": {"covered_f": [], "uncovered_f": []},
                                                "paths": []}), \
                mock.patch.object(check_mod.scope, "declaration_violations",
                                  return_value=([], {})), \
                mock.patch.object(check_mod, "_spec_coverage",
                                  return_value=coverage if coverage is not None else
                                  {"missing_curation": [], "unresolved": [],
                                   "period_problems": []}), \
                mock.patch.object(check_mod.fingerprint, "items", return_value=[]), \
                mock.patch.object(check_mod, "object_paths", return_value=[]), \
                mock.patch.object(check_mod, "current_anchor",
                                  return_value=("sha256:" + "a" * 64,
                                                {"content_digest": "sha256:" + "a" * 64,
                                                 "paths_digest": "sha256:" + "b" * 64})), \
                mock.patch.object(check_mod, "check_step_contract", return_value={"problems": []}), \
                mock.patch.object(check_mod, "resolve_verifications", return_value=[]):
            return check_mod.run_check_scope(ctx, task, [], notes_path)

    def test_period_problem_alone_does_not_block(self):
        """到期天数算不出来只作提示：没有命中规则时不应阻断无关任务。"""
        coverage = {"missing_curation": [], "unresolved": [], "period_problems": [],
                    "path_problems": [], "matched": [], "curated": [],
                    "auto_curated": [], "needs": []}
        coverage["period_problems"] = [{"path": ".wf/project-config.json",
                                        "reason": "spec_verify_days invalid"}]
        state = self._scope(None, coverage=coverage)
        self.assertTrue(state["coverage"]["period_problems"])

    def test_unreadable_rule_still_blocks(self):
        """规则元数据损坏仍阻断依赖它的工作；非法 glob 按条失效不在此列。"""
        coverage = {"missing_curation": [], "unresolved": [], "period_problems": [],
                    "path_problems": [{"path": ".wf/spec/rules/a.md", "reason": "bad"}],
                    "matched": [], "curated": [], "auto_curated": [], "needs": []}
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope(None, coverage=coverage)
        self.assertEqual(caught.exception.code, "WF_SPEC_INCOMPLETE")

    def test_explicit_none_conflict_blocks_with_curation_exit(self):
        """显式 --none 与后来命中冲突必须阻断，不能只给 warning。"""
        coverage = {"missing_curation": [".wf/spec/rules/a.md"], "unresolved": [],
                    "period_problems": [], "path_problems": [], "matched": [],
                    "curated": [], "auto_curated": [], "needs": []}
        with self.assertRaises(check_mod.CheckError) as caught:
            self._scope(None, coverage=coverage)
        self.assertEqual(caught.exception.code, "WF_SPEC_INCOMPLETE")
        self.assertIn("task-curate", " ".join(caught.exception.facts.get("exits") or []))

    def test_scope_ignores_pass_without_basis_notes_problem(self):
        path = _write_notes({"check_anchor": "sha256:" + "a" * 64,
                             "content_digest": "sha256:" + "a" * 64,
                             "standard": {"conclusion": "pass", "basis": "ok"},
                             "requirement": {"conclusion": "pass"}})
        state = self._scope(path)
        self.assertEqual(state["internal_review"].get("mode"), "not_required")
        self.assertIn("lacks basis", (state.get("review_notes_problem") or {}).get("reason", ""))
        os.unlink(path)

    def test_scope_without_notes_allows_finalize(self):
        state = self._scope(None)
        self.assertEqual(state.get("internal_review"),
                         {"mode": "not_required", "complexity": None})
        self.assertIsNone(state.get("review_notes_path"))

    def test_first_match_registers_curation_without_name_error(self):
        """有效规则首次命中时自动登记策展；不得因未定义 tasks_mod 退出 70。"""
        coverage = {"missing_curation": [], "unresolved": [], "period_problems": [],
                    "path_problems": [], "matched": [".wf/spec/rules/a.md"],
                    "curated": [], "auto_curated": [".wf/spec/rules/a.md"], "needs": []}
        record = {"path": ".wf/spec/rules/a.md", "digest": "sha256:" + "d" * 64,
                  "substantive_digest": None, "purpose": "auto", "released": None}
        with mock.patch.object(tasks, "curation_entries_for_paths", return_value=[record]):
            state = self._scope(None, coverage=coverage)
        self.assertEqual(state["scope_facts"].get("curation_auto_registered"),
                         [".wf/spec/rules/a.md"])

    def test_scope_ignores_missing_notes_file(self):
        state = self._scope("/tmp/definitely-missing-review-notes.json")
        self.assertEqual(state["internal_review"].get("mode"), "not_required")
        self.assertIn("unreadable", (state.get("review_notes_problem") or {}).get("reason", ""))

    def test_scope_absent_notes_is_not_required(self):
        state = self._scope(None)
        self.assertEqual(state["internal_review"],
                         {"mode": "not_required", "complexity": None})

    def test_scope_discards_notes_with_stale_content(self):
        """交付变化后沿用旧 notes：旧结论不得随新锚点入档（报告并丢弃）。"""
        path = _write_notes({"check_anchor": "sha256:" + "a" * 64,
                             "content_digest": "sha256:" + "d" * 64,
                             "standard": {"conclusion": "pass", "basis": "b"},
                             "requirement": {"conclusion": "pass", "basis": "b"}})
        state = self._scope(path)
        self.assertEqual(state["internal_review"]["mode"], "not_required")
        self.assertIn("delivery content",
                      (state.get("review_notes_problem") or {}).get("reason", ""))
        self.assertIsNone(state.get("review_notes_digest"))
        os.unlink(path)

    def test_scope_discards_notes_with_stale_anchor(self):
        """规划/spec/配置变化后旧锚点 notes 同样不能复用。"""
        path = _write_notes({"check_anchor": "sha256:" + "c" * 64,
                             "content_digest": "sha256:" + "a" * 64,
                             "standard": {"conclusion": "pass", "basis": "b"},
                             "requirement": {"conclusion": "pass", "basis": "b"}})
        state = self._scope(path)
        self.assertEqual(state["internal_review"]["mode"], "not_required")
        self.assertIn("check anchor",
                      (state.get("review_notes_problem") or {}).get("reason", ""))
        self.assertIsNone(state.get("review_notes_digest"))
        os.unlink(path)


class FinishValidationTest(unittest.TestCase):
    def _finish(self, task, state, validate=None, acceptance_results=None, commands=None):
        ctx = mock.Mock(root="/tmp/x")
        ctx.rule_version.return_value = "sha256:" + "d" * 64
        patches = [
            mock.patch.object(check_mod.scope, "classify_candidates",
                              return_value={"buckets": {key: [] for key in "abcdefv"},
                                            "candidates": [], "touch_paths": []}),
            mock.patch.object(check_mod.scope, "external_changes", return_value=({}, [])),
            mock.patch.object(check_mod.scope, "declaration_violations",
                              return_value=([], {})),
            mock.patch.object(check_mod, "_receipts", return_value=[]),
            mock.patch.object(check_mod.fingerprint, "items", return_value=[]),
            mock.patch.object(check_mod, "object_paths", return_value=[]),
            mock.patch.object(check_mod, "_acceptance_results",
                              return_value=acceptance_results if acceptance_results is not None else []),
        ]
        if validate is not None:
            patches.append(mock.patch.object(check_mod, "validate_check_result",
                                             return_value=validate))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return check_mod.run_check_finish(ctx, task, state, commands or [])

    def test_finish_optional_malformed_tdd_is_untrusted_fact(self):
        """未要求 TDD 时，畸形 `tdd_evidence` 只记未采信事实，不并入 Check 的 passed。"""
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"},
            "tdd_evidence": ["not-an-object"]})
        state["plan"] = {"verifications": []}
        task = {"id": "t1", "plan": {"verifications": [], "tdd": False}, "check_history": []}
        check, code, facts = self._finish(task, state, validate=[])
        self.assertIsNone(code, facts)
        self.assertEqual(check["result"], "pass")
        self.assertIsNone(check["tdd_evidence"])
        self.assertEqual(check["tdd_evidence_status"], "untrusted")
        self.assertIn("must be an object",
                      (check.get("tdd_evidence_problem") or {}).get("reason", ""))
        self.assertIn("must be an object", (facts.get("tdd") or {}).get("reason", ""))

    def test_finish_required_malformed_tdd_blocks(self):
        """批准规划明确要求 TDD 时，不可采信的证据仍阻断 Check。"""
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"},
            "tdd_evidence": ["not-an-object"]})
        state["plan"] = {"verifications": []}
        required_acceptance = [{"id": "a1", "requires_tdd_evidence": True,
                                "verification_ids": ["v1"]}]
        state["plan"] = {"verifications": [], "acceptance": required_acceptance}
        task = {"id": "t1", "plan": {"verifications": [], "tdd": True,
                                     "acceptance": required_acceptance},
                "check_history": []}
        check, code, facts = self._finish(task, state, validate=[])
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertEqual(check["result"], "fail")
        self.assertIsNone(check["tdd_evidence"])
        self.assertEqual(check["tdd_evidence_status"], "untrusted")

    def test_policy_switch_alone_does_not_block_optional_malformed(self):
        """只选择 TDD 策略（plan.tdd=true）不构成必要验收，畸形可选材料不阻断。"""
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"},
            "tdd_evidence": ["not-an-object"]})
        state["plan"] = {"verifications": [], "tdd": True}
        task = {"id": "t1", "plan": {"verifications": [], "tdd": True}, "check_history": []}
        check, code, facts = self._finish(task, state, validate=[])
        self.assertIsNone(code, facts)
        self.assertEqual(check["result"], "pass")
        self.assertEqual(check["tdd_evidence_status"], "untrusted")

    def test_required_tdd_evidence_must_cover_required_verification(self):
        """必要验收要求 v1 的 TDD 证据时，覆盖其他验证 id 的材料仍不可采信。"""
        acceptance = [{"id": "a1", "requires_tdd_evidence": True,
                       "verification_ids": ["v1"]}]
        evidence = {"assertion": "v2 红绿", "red_command_ref": "v2",
                    "red_reason": "行为缺失", "green_command_ref": "v2",
                    "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                   "可无人执行": "是"}}
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"},
            "tdd_evidence": [evidence]})
        state["plan"] = {"verifications": [], "acceptance": acceptance}
        green = {"verification_id": "v2", "verification_digest": "sha256:" + "e" * 64,
                 "status": "passed", "exit_code": 0,
                 "started_at": "2026-01-02T00:00:00Z", "ended_at": "2026-01-02T00:00:01Z"}
        red = {"verification_id": "v2", "verification_digest": "sha256:" + "e" * 64,
               "status": "failed", "exit_code": 1,
               "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": acceptance},
                "check_history": [], "execution": {"verification_runs": [red]}}
        check, code, facts = self._finish(task, state, validate=[], commands=[green])
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertIn("does not cover every acceptance",
                      (facts.get("tdd") or {}).get("reason", ""))
        self.assertEqual((facts.get("tdd") or {}).get("uncovered_acceptance_groups"),
                         [["v1"]])

    def test_required_tdd_evidence_must_cover_every_acceptance_group(self):
        """两条独立必要验收各引用不同验证：只覆盖一条被拒，两组证据齐备则通过。"""
        acceptance = [
            {"id": "a1", "requires_tdd_evidence": True, "verification_ids": ["v1"]},
            {"id": "a2", "requires_tdd_evidence": True, "verification_ids": ["v2"]}]
        evidence_v1 = {"assertion": "v1 红绿", "red_command_ref": "v1",
                       "red_reason": "行为缺失", "green_command_ref": "v1",
                       "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                      "可无人执行": "是"}}
        evidence_v2 = {"assertion": "v2 红绿", "red_command_ref": "v2",
                       "red_reason": "行为缺失", "green_command_ref": "v2",
                       "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                      "可无人执行": "是"}}
        green1 = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
                  "status": "passed", "exit_code": 0,
                  "started_at": "2026-01-02T00:00:00Z", "ended_at": "2026-01-02T00:00:01Z"}
        green2 = {"verification_id": "v2", "verification_digest": "sha256:" + "f" * 64,
                  "status": "passed", "exit_code": 0,
                  "started_at": "2026-01-02T00:00:00Z", "ended_at": "2026-01-02T00:00:01Z"}
        red1 = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
                "status": "failed", "exit_code": 1,
                "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}
        red2 = {"verification_id": "v2", "verification_digest": "sha256:" + "f" * 64,
                "status": "failed", "exit_code": 1,
                "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": acceptance},
                "check_history": [], "execution": {"verification_runs": [red1, red2]}}

        def run(entries):
            state = _state(internal_review={
                "standard": {"conclusion": "pass", "basis": "spec"},
                "requirement": {"conclusion": "pass", "basis": "prd"},
                "tdd_evidence": entries})
            state["plan"] = {"verifications": [], "acceptance": acceptance}
            return self._finish(task, state, validate=[],
                                commands=[green1, green2])

        check, code, facts = run([evidence_v1])
        self.assertEqual(code, "WF_CHECK_FAILED")
        self.assertEqual((facts.get("tdd") or {}).get("uncovered_acceptance_groups"),
                         [["v2"]])
        check, code, facts = run([evidence_v1, evidence_v2])
        self.assertIsNone(code, facts)
        self.assertEqual(check["result"], "pass")
        self.assertEqual(len(check["tdd_evidence"]), 2)

    def test_required_tdd_evidence_covers_two_acceptances_sharing_verification(self):
        """两条必要验收共享同一验证 id 时，覆盖该 id 的一份红绿证据可完整通过。"""
        acceptance = [
            {"id": "a1", "requires_tdd_evidence": True, "verification_ids": ["v1"]},
            {"id": "a2", "requires_tdd_evidence": True, "verification_ids": ["v1"]}]
        evidence = {"assertion": "v1 红绿", "red_command_ref": "v1",
                    "red_reason": "行为缺失", "green_command_ref": "v1",
                    "properties": {"可红": "是", "确定性": "是", "快速": "是",
                                   "可无人执行": "是"}}
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"},
            "tdd_evidence": [evidence]})
        state["plan"] = {"verifications": [], "acceptance": acceptance}
        green = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
                 "status": "passed", "exit_code": 0,
                 "started_at": "2026-01-02T00:00:00Z", "ended_at": "2026-01-02T00:00:01Z"}
        red = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
               "status": "failed", "exit_code": 1,
               "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": acceptance},
                "check_history": [], "execution": {"verification_runs": [red]}}
        check, code, facts = self._finish(task, state, validate=[], commands=[green])
        self.assertIsNone(code, facts)
        self.assertEqual(check["result"], "pass")

    def test_required_evidence_covered_ignores_invalid_optional_entries(self):
        """必需 v1 证据齐备时，附带无效/有效可选条目都不否决 Check。"""
        acceptance = [{"id": "a1", "requires_tdd_evidence": True,
                       "verification_ids": ["v1"]}]

        def run(evidence, include_optional_red):
            review = {"standard": {"conclusion": "pass", "basis": "spec"},
                      "requirement": {"conclusion": "pass", "basis": "prd"}}
            if evidence is not None:
                review["tdd_evidence"] = evidence
            state = _state(internal_review=review)
            state["plan"] = {"verifications": [], "acceptance": acceptance}

            def command(vid, digest, status, code, day):
                return {"verification_id": vid, "verification_digest": "sha256:" + digest * 64,
                        "status": status, "exit_code": code,
                        "started_at": f"2026-01-0{day}T00:00:00Z",
                        "ended_at": f"2026-01-0{day}T00:00:01Z"}

            reds = [command("v1", "e", "failed", 1, 1)]
            if include_optional_red:
                reds.append(command("v2", "f", "failed", 1, 1))
            greens = [command("v1", "e", "passed", 0, 2),
                      command("v2", "f", "passed", 0, 2)]
            task = {"id": "t1", "plan": {"verifications": [], "acceptance": acceptance},
                    "check_history": [], "execution": {"verification_runs": reds}}
            return self._finish(task, state, validate=[], commands=greens)

        v1 = {"assertion": "v1 红绿", "red_command_ref": "v1", "red_reason": "行为缺失",
              "green_command_ref": "v1",
              "properties": {"可红": "是", "确定性": "是", "快速": "是", "可无人执行": "是"}}
        v2 = {"assertion": "v2 红绿", "red_command_ref": "v2", "red_reason": "行为缺失",
              "green_command_ref": "v2",
              "properties": {"可红": "是", "确定性": "是", "快速": "是", "可无人执行": "是"}}

        # 省略可选证据（只交必需 v1）：Check 通过，只采信 v1。
        required_only = run([v1], False)
        self.assertIsNone(required_only[1], required_only[2])
        self.assertEqual(required_only[0]["result"], "pass")
        self.assertEqual(required_only[0]["tdd_evidence"], [v1])
        self.assertNotIn("tdd_evidence_status", required_only[0])

        # 同一交付：附带缺历史红运行的可选 v2 证据，必需 v1 已覆盖 → 仍 pass。
        invalid = run([v1, v2], False)
        self.assertIsNone(invalid[1], invalid[2])
        self.assertEqual(invalid[0]["result"], "pass")
        self.assertEqual(invalid[0]["tdd_evidence"], [v1])
        self.assertEqual(invalid[0]["tdd_evidence_status"], "partially_adopted")
        rejected = (invalid[2].get("tdd") or {}).get("rejected") or []
        self.assertEqual([item["index"] for item in rejected], [1])
        self.assertIn("red run not found", rejected[0]["problem"].get("reason", ""))

        # 附带有效可选 v2 证据：一并采信。
        valid = run([v1, v2], True)
        self.assertIsNone(valid[1], valid[2])
        self.assertEqual(valid[0]["result"], "pass")
        self.assertEqual(len(valid[0]["tdd_evidence"]), 2)
        self.assertNotIn("tdd_evidence_status", valid[0])

        # 必需 v1 缺可采信证据（只有可选 v2）：阻断并列出未覆盖组。
        missing = run([v2], True)
        self.assertEqual(missing[1], "WF_CHECK_FAILED")
        self.assertEqual((missing[2].get("tdd") or {}).get("uncovered_acceptance_groups"),
                         [["v1"]])

    def test_optional_tdd_material_does_not_change_business_result(self):
        """同一批通过证据下：省略/畸形/有效 TDD 材料得到同一业务结果（Check pass）。"""
        def run(evidence):
            review = {"standard": {"conclusion": "pass", "basis": "spec"},
                      "requirement": {"conclusion": "pass", "basis": "prd"}}
            if evidence is not None:
                review["tdd_evidence"] = evidence
            state = _state(internal_review=review)
            state["plan"] = {"verifications": []}
            green = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
                     "status": "passed", "exit_code": 0,
                     "started_at": "2026-01-02T00:00:00Z", "ended_at": "2026-01-02T00:00:01Z"}
            red = {"verification_id": "v1", "verification_digest": "sha256:" + "e" * 64,
                   "status": "failed", "exit_code": 1,
                   "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}
            task = {"id": "t1", "plan": {"verifications": [], "tdd": False},
                    "check_history": [], "execution": {"verification_runs": [red]}}
            return self._finish(task, state, validate=[], commands=[green])

        valid = {"assertion": "先红后绿", "red_command_ref": "v1", "red_reason": "行为缺失",
                 "green_command_ref": "v1",
                 "properties": {"可红": "是", "确定性": "是", "快速": "是", "可无人执行": "是"}}
        omitted = run(None)
        malformed = run(["not-an-object"])
        accepted = run([valid])
        self.assertIsNone(omitted[1], omitted[2])
        self.assertIsNone(malformed[1], malformed[2])
        self.assertIsNone(accepted[1], accepted[2])
        self.assertEqual(omitted[0]["result"], "pass")
        self.assertEqual(malformed[0]["result"], "pass")
        self.assertEqual(accepted[0]["result"], "pass")
        self.assertIsNone(omitted[0]["tdd_evidence"])
        self.assertIsNone(malformed[0]["tdd_evidence"])
        self.assertIsNotNone(accepted[0]["tdd_evidence"])

    def test_finish_allows_omitted_tdd_evidence(self):
        """省略 `tdd_evidence` 不阻断：红绿只作可选指引。"""
        state = _state(internal_review={
            "standard": {"conclusion": "pass", "basis": "spec"},
            "requirement": {"conclusion": "pass", "basis": "prd"}})
        state["plan"] = {"verifications": []}
        task = {"id": "t1", "plan": {"verifications": []}, "check_history": []}
        with mock.patch.object(check_mod, "tdd_scope", return_value=(False, "code")):
            check, code, facts = self._finish(task, state, validate=[])
        self.assertIsNone(code)
        self.assertEqual(check["result"], "pass")
        self.assertIsNone(facts.get("tdd"))

    def test_finish_does_not_gate_on_self_review_conclusion(self):
        """自审结论（pass/fail/undecided）只是记录事实：Check 通过只看验证/验收/锚点。"""
        state = _state(internal_review={
            "standard": {"conclusion": "undecided", "basis": "标准轴实际依据"},
            "requirement": {"conclusion": "fail", "basis": "需求轴实际依据"}})
        state["plan"] = {"verifications": [], "acceptance": [{"id": "a1"}]}
        task = {"id": "t1", "plan": {"verifications": [], "acceptance": [{"id": "a1"}]},
                "check_history": []}
        with mock.patch.object(check_mod, "tdd_scope", return_value=(False, "code")):
            check, code, facts = self._finish(
                task, state, acceptance_results=[{"acceptance_id": "a1", "conclusion": "passed"}])
        self.assertIsNone(code, facts)
        self.assertEqual(check["result"], "pass")
        self.assertEqual(check["internal_review"]["standard"]["conclusion"], "undecided")
        self.assertEqual(check["internal_review"]["requirement"]["conclusion"], "fail")

    def test_finish_ignores_unadopted_unreadable_notes(self):
        """路径笔误（准备段已登记不可读）不得在定稿段打断验证。"""
        problem = {"reason": "internal review notes unreadable",
                   "path": "/tmp/definitely-missing-review-notes.json"}
        state = _state(notes_path="/tmp/definitely-missing-review-notes.json",
                       internal_review={"mode": "not_required",
                                        "notes_problem": problem},
                       digest=None)
        state["review_notes_problem"] = problem
        state["plan"] = {"verifications": []}
        task = {"id": "t1", "plan": {"verifications": []}, "check_history": []}
        check, code, facts = self._finish(task, state, validate=[])
        self.assertIsNone(code, facts)
        self.assertEqual(check["internal_review"]["mode"], "not_required")
        self.assertEqual(facts["internal_review"]["reason"],
                         "internal review notes unreadable")

    def test_finish_detects_adopted_notes_changed(self):
        """被采用的 notes 在锁外执行期间被改：仍须让本次结论失效。"""
        path = _write_notes({"check_anchor": "sha256:" + "a" * 64,
                             "content_digest": "sha256:" + "a" * 64,
                             "standard": {"conclusion": "pass", "basis": "b"},
                             "requirement": {"conclusion": "pass", "basis": "b"}})
        digest = check_mod._review_notes_digest(path)
        state = _state(notes_path=path,
                       internal_review={"standard": {"conclusion": "pass", "basis": "b"},
                                        "requirement": {"conclusion": "pass", "basis": "b"}},
                       digest=digest)
        state["plan"] = {"verifications": []}
        task = {"id": "t1", "plan": {"verifications": []}, "check_history": []}
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n")
        self.addCleanup(os.unlink, path)
        with self.assertRaises(check_mod.CheckError) as caught:
            self._finish(task, state, validate=[])
        self.assertEqual(caught.exception.code, "WF_CHECK_STALE")
        self.assertIn("changed during check", caught.exception.facts["reason"])

    def test_finish_refuses_pass_that_fails_validate(self):
        review = {"standard": {"conclusion": "pass", "basis": "spec"},
                  "requirement": {"conclusion": "pass", "basis": "prd"}}
        state = _state(internal_review=review)
        task = {"id": "t1", "plan": {"verifications": []}, "check_history": []}
        ctx = mock.Mock(root="/tmp/x")
        ctx.rule_version.return_value = "sha256:" + "d" * 64
        with mock.patch.object(check_mod.scope, "classify_candidates",
                               return_value={"buckets": {key: [] for key in "abcdef"},
                                             "candidates": [], "touch_paths": []}), \
                mock.patch.object(check_mod.scope, "external_changes", return_value=({}, [])), \
                mock.patch.object(check_mod.scope, "declaration_violations",
                                  return_value=([], {})), \
                mock.patch.object(check_mod, "_receipts", return_value=[]), \
                mock.patch.object(check_mod.fingerprint, "items", return_value=[]), \
                mock.patch.object(check_mod, "object_paths", return_value=[]), \
                mock.patch.object(check_mod, "_acceptance_results", return_value=[]), \
                mock.patch.object(check_mod, "tdd_scope", return_value=(False, None)), \
                mock.patch.object(check_mod, "validate_check_result",
                                  return_value=[{"field": "internal_review.requirement"}]):
            with self.assertRaises(check_mod.CheckError) as caught:
                check_mod.run_check_finish(ctx, task, state, [])
        self.assertEqual(caught.exception.code, "WF_CHECK_FAILED")
        self.assertTrue(caught.exception.facts["problems"])


if __name__ == "__main__":
    unittest.main()
