"""task-check --review-notes-draft：双轴审查结论的只读骨架入口。

dogfood 痛点：复杂任务的 task-check 要求 AI 手写
`{standard: {conclusion, basis}, requirement: {conclusion, basis}}`，
字段形状靠报错试错。本用例锁住：骨架只打印不落盘、给出真实任务目录路径、
TODO 不会被当成合法 conclusion。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from unittest import mock  # noqa: E402

from wflib import check, cli, fingerprint, tasks  # noqa: E402

_ANCHOR = ("sha256:" + "a" * 64, {})


class ReviewNotesDraftTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        task_dir = self.root / ".wf/tasks/t-20261123-1-alpha"
        task_dir.mkdir(parents=True)
        (task_dir / "task.json").write_text(json.dumps(
            {"id": "t-20261123-1", "title": "草稿测试", "status": "in_progress",
             "phase": "Check"}), encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _write_plan(self, plan):
        task_dir = self.root / ".wf/tasks/t-20261123-1-alpha"
        record = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
        record["plan"] = plan
        (task_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")

    def test_light_draft_omits_axes_but_keeps_tdd(self):
        """轻量任务双轴可省：骨架不应塞 TODO 轴，只保留锚点与 TDD 证据。"""
        self._write_plan({
            "tdd": True, "complexity": "light",
            "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                            "verification_ids": ["v1"]}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        draft = payload["facts"]["draft"]
        self.assertNotIn("standard", draft)
        self.assertNotIn("requirement", draft)
        self.assertTrue(draft.get("tdd_evidence"))

    def test_draft_includes_tdd_evidence_when_acceptance_requires(self):
        """验收项显式要求 TDD 证据时，骨架必须列出 Check 真正读取的 `tdd_evidence`。

        2026-11-28 独立复审 F1.1/F3.4：字段只存在于消费方（`_parse_review_notes`），
        help inputs 与骨架都没有它 —— "按骨架填"永远过不了 Check。
        """
        self._write_plan({
            "tdd": True,
            "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                            "verification_ids": ["v1"]}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        draft = payload["facts"]["draft"]
        self.assertTrue(payload["facts"]["tdd_required"])
        evidence_list = draft.get("tdd_evidence") or []
        self.assertIsInstance(evidence_list, list)
        evidence = evidence_list[0]
        # 形状由机制常量派生：骨架与消费方不再各写一份字面清单
        self.assertEqual(set(evidence), set(check.TDD_EVIDENCE_FIELDS))
        self.assertIn("tdd_evidence", payload["next"])
        self.assertIn("阻断", payload["next"])
        self.assertEqual(payload["facts"]["tdd_required_verification_ids"], ["v1"])

    def test_policy_switch_alone_does_not_require_tdd_evidence(self):
        """只选择 TDD 策略（plan.tdd=true）不构成必要验收，骨架不强制该块。"""
        self._write_plan({"tdd": True})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        self.assertFalse(payload["facts"]["tdd_required"])
        self.assertNotIn("tdd_evidence", payload["facts"]["draft"])

    def test_draft_creates_entry_per_independent_acceptance_group(self):
        """两条独立必要验收引用不同验证时，骨架给出覆盖两组的 tdd_evidence 数组。"""
        self._write_plan({
            "tdd": False,
            "acceptance": [
                {"id": "a1", "requires_tdd_evidence": True, "verification_ids": ["v1"]},
                {"id": "a2", "requires_tdd_evidence": True, "verification_ids": ["v2"]}],
            "verifications": [
                {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                 "consume_at": "check", "required": True},
                {"id": "v2", "invocation": {"kind": "argv", "argv": ["true"]},
                 "consume_at": "check", "required": True}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        entries = payload["facts"]["draft"]["tdd_evidence"]
        self.assertEqual(len(entries), 2)
        self.assertEqual(payload["facts"]["tdd_skeleton_verification_ids"], ["v1", "v2"])

    def test_draft_omits_tdd_evidence_for_docs_applicability(self):
        self._write_plan({"tdd": True, "tdd_applicability": "docs"})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        self.assertFalse(payload["facts"]["tdd_required"])
        self.assertNotIn("tdd_evidence", payload["facts"]["draft"])

    def test_draft_prefills_red_green_refs_from_history(self):
        """2026-12-10：红/绿引用的取值就是验证 id，机制两侧都有运行——骨架直接预填。

        AI 只写断言、失败原因与四性质；手填一个机制已知的字段是"把可推导事实
        转嫁给 AI"，也正是 dogfood 里反复猜字段的来源。
        """
        verification = {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                        "consume_at": "check", "required": True}
        self._write_plan({"tdd": True, "verifications": [verification],
                          "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                                          "verification_ids": ["v1"]}]})
        task_dir = self.root / ".wf/tasks/t-20261123-1-alpha"
        record = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
        record["check_history"] = [{"id": "c-old", "commands": [
            {"verification_id": "v1", "status": "failed", "exit_code": 1,
             "verification_digest": fingerprint.verification_digest(verification),
             "at": "2026-12-10T00:00:00Z"}]}]
        (task_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        evidence = payload["facts"]["draft"]["tdd_evidence"][0]
        self.assertEqual(evidence["red_command_ref"], "v1")
        self.assertEqual(evidence["green_command_ref"], "v1")
        self.assertIn("预填", payload["next"])

    def test_draft_skips_failed_runs_from_an_old_definition(self):
        """重规划保留 id、换了命令：旧定义下的失败运行不能作为红候选。

        正式 Check 按 `verification_digest` 核"红绿同一定义"；骨架若预填旧定义的 id，
        AI 填完仍会被拒——等于白跑一轮。这里锁住候选筛选与正式核验同口径。
        """
        old_verification = {"id": "v2", "invocation": {"kind": "argv", "argv": ["false"]},
                            "consume_at": "check", "required": True}
        new_verification = {"id": "v2", "invocation": {"kind": "argv", "argv": ["true"]},
                            "consume_at": "check", "required": True}
        self._write_plan({"tdd": True, "verifications": [new_verification],
                          "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                                          "verification_ids": ["v2"]}]})
        task_dir = self.root / ".wf/tasks/t-20261123-1-alpha"
        record = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
        record["check_history"] = [{"id": "c-old", "commands": [
            {"verification_id": "v2", "status": "failed", "exit_code": 1,
             "verification_digest": fingerprint.verification_digest(old_verification),
             "at": "2026-12-10T00:00:00Z"}]}]
        (task_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        evidence = payload["facts"]["draft"]["tdd_evidence"][0]
        self.assertTrue(str(evidence["red_command_ref"]).startswith("TODO"))
        self.assertIn("--run-verification", payload["next"])

    def test_draft_only_picks_verifications_check_will_actually_run(self):
        """与 `run_check_execute` 同判据：可选未引用项跳过；必需项不论 consume_at 都会执行。

        预填不会执行的项会让 AI 照骨架填完、定稿时报"找不到绿运行"
        （2026-12-10 复核：诊断项比回归项更新，骨架选了诊断项；而 start 时点的必需项
        在 Check 里仍会重跑并产生本次绿运行，不该被漏掉）。
        """
        v1 = {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
              "consume_at": "check", "required": True}
        v2 = {"id": "v2", "invocation": {"kind": "argv", "argv": ["false"]},
              "consume_at": "check", "required": False}
        v3 = {"id": "v3", "invocation": {"kind": "argv", "argv": ["true"]},
              "consume_at": "start", "required": True}
        self._write_plan({"tdd": True, "verifications": [v1, v2, v3],
                          "acceptance": [{"id": "a1", "statement": "x",
                                          "verification_ids": ["v1", "v3"],
                                          "requires_tdd_evidence": True}]})
        task_dir = self.root / ".wf/tasks/t-20261123-1-alpha"
        record = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
        record["check_history"] = [{"id": "c-old", "commands": [
            {"verification_id": "v1", "status": "failed", "exit_code": 1,
             "verification_digest": fingerprint.verification_digest(v1),
             "at": "2026-12-10T00:00:00Z"},
            {"verification_id": "v2", "status": "failed", "exit_code": 1,
             "verification_digest": fingerprint.verification_digest(v2),
             "at": "2026-12-10T01:00:00Z"},
            {"verification_id": "v3", "status": "failed", "exit_code": 1,
             "verification_digest": fingerprint.verification_digest(v3),
             "at": "2026-12-10T02:00:00Z"}]}]
        (task_dir / "task.json").write_text(json.dumps(record), encoding="utf-8")
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        evidence = payload["facts"]["draft"]["tdd_evidence"][0]
        # v2 可选且未被验收引用 → 跳过；v3 是 start 时点的**必需**项，Check 仍会执行 →
        # 它是最新的有效候选（不是 v1）。
        self.assertEqual(evidence["red_command_ref"], "v3")
        self.assertEqual(evidence["green_command_ref"], "v3")

    def test_draft_without_history_keeps_todo_and_names_the_exit(self):
        self._write_plan({"tdd": True,
                          "verifications": [{"id": "v1", "invocation": {"kind": "argv",
                                                                        "argv": ["true"]},
                                             "consume_at": "check", "required": True}],
                          "acceptance": [{"id": "a1", "requires_tdd_evidence": True,
                                          "verification_ids": ["v1"]}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, cli.Args(
                ["--task", "t-20261123-1", "--review-notes-draft"]))
        evidence = payload["facts"]["draft"]["tdd_evidence"][0]
        self.assertTrue(str(evidence["red_command_ref"]).startswith("TODO"))
        self.assertIn("--run-verification", payload["next"])

    def test_draft_prints_path_and_skeleton_without_writing(self):
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--review-notes-draft"])
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR):
            payload = tasks.cmd_task_check(ctx, args)
        facts = payload["facts"]
        self.assertEqual(facts["draft"]["standard"]["conclusion"], "TODO（pass|fail|undecided）")
        self.assertEqual(facts["draft"]["requirement"]["conclusion"], "TODO（pass|fail|undecided）")
        self.assertIn(".wf/tasks/t-20261123-1-alpha", facts["path"])
        self.assertTrue(facts["path"].endswith("review-notes.json"))
        self.assertFalse(os.path.exists(facts["path"]))          # 只打印，不落盘
        self.assertIn("--review-notes-draft", payload["next"])

    def test_draft_out_writes_skeleton_to_task_dir(self):
        """--out 让机制算出的锚点直接落盘，不再要求 AI 抄进任务目录。"""
        self._write_plan({})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--review-notes-draft",
                         "--out", "notes.json"])
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR), \
                mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})):
            payload = tasks.cmd_task_check(ctx, args)
        written = payload["facts"]["written"]
        self.assertTrue(written.endswith("notes.json"))
        path = self.root / written
        self.assertTrue(path.exists())
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn("check_anchor", data)
        self.assertEqual(payload["facts"]["path"], written)

    def test_decision_draft_out_writes_entries(self):
        self._write_plan({"approved_version": "sha256:" + "a" * 64,
                          "approval": {"choice": "approve"},
                          "verifications": [
            {"id": "v1", "invocation": {"kind": "manual", "criterion": "看"},
             "consume_at": "check"}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--decision-draft",
                         "--out", "decision.json"])
        with mock.patch.object(check, "current_anchor", return_value=_ANCHOR), \
                mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})):
            payload = tasks.cmd_task_check(ctx, args)
        written = payload["facts"]["written"]
        self.assertTrue((self.root / written).exists())
        data = json.loads((self.root / written).read_text(encoding="utf-8"))
        self.assertEqual(data[0]["subject"], "v1")

    def test_decision_draft_requires_approved_version(self):
        self._write_plan({"verifications": [
            {"id": "v1", "invocation": {"kind": "manual", "criterion": "看"},
             "consume_at": "check"}]})
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--decision-draft"])
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_check(ctx, args)
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")

    def test_draft_requires_existing_task(self):
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "missing", "--review-notes-draft"])
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_task_check(ctx, args)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_task_knowledge_changes_draft(self):
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--changes-draft"])
        payload = tasks.cmd_task_knowledge(ctx, args)
        self.assertIn("TODO", payload["facts"]["draft"][0]["operation"])
        self.assertTrue(payload["facts"]["path"].endswith("knowledge-changes.json"))
        self.assertFalse(os.path.exists(payload["facts"]["path"]))

    def test_spec_update_changes_draft(self):
        ctx = type("Ctx", (), {"root": str(self.root)})()
        args = cli.Args(["--task", "t-20261123-1", "--changes-draft"])
        payload = tasks.cmd_spec_update(ctx, args)
        self.assertIn("TODO", payload["facts"]["draft"][0]["operation"])
        self.assertTrue(payload["facts"]["path"].endswith("spec-changes.json"))
        self.assertFalse(os.path.exists(payload["facts"]["path"]))


if __name__ == "__main__":
    unittest.main()
