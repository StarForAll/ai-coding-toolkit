"""next/exits 里的命令必须可照抄执行（A4）：对象参数齐全、旗标都合法。

判据只有两个公开守卫：`cli.require_explicit_task`（对象由命令行给出）与
`cli.validate_usage`（未知旗标/多余位置参数）。这里只做纯函数与校验调用，
不执行业务副作用。
"""

import shlex
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, protocol, review, runs, tasks  # noqa: E402

TASK_SCOPED = (set(cli.EXPLICIT_TASK_COMMANDS)
               | {"archive", "stop", "task-abandon", "review-status", "gate"})
RUN_SUBS = ("advance", "finish", "terminate", "locate", "pause", "resume")
# 业务必填旗标（`validate_usage` 只管旗标合法性，缺必填参数由处理器拒绝）：每组至少给一个。
REQUIRED_FLAGS = {
    "task-approve": ("--decision", "--from-draft", "--draft", "--normalize-equivalent"),
    "baseline-apply": ("--files",),
    "task-new": ("--title",),
}


def _commands(texts):
    """从 next/exits 文本里提取可照抄的命令串（反引号内、以已知命令开头）。"""
    found = []
    for text in texts or []:
        if not isinstance(text, str):
            continue
        for chunk in text.split("`")[1::2]:
            chunk = chunk.strip()
            if not chunk:
                continue
            if chunk.startswith("wf "):
                chunk = chunk[3:].strip()
            try:
                argv = shlex.split(chunk)
            except ValueError:
                continue
            if not argv:
                continue
            head = argv[0]
            if head in cli.COMMANDS:
                found.append(argv)
            elif head == "run" and len(argv) > 1 and argv[1] in cli.COMMAND_SUBS["run"]:
                found.append(argv)
    return found


def _assert_commands_executable(case, texts):
    for argv in _commands(texts):
        with case.subTest(command=argv):
            if argv[0] == "run":
                rest = argv[1:]
                if rest[0] in RUN_SUBS:
                    case.assertIn("--run", rest,
                                  f"run 子命令缺 --run：`{' '.join(argv)}`")
                cli.validate_usage("run", rest)
                continue
            if argv[0] in TASK_SCOPED:
                case.assertIn("--task", argv,
                              f"命令缺 --task：`{' '.join(argv)}`")
            cli.require_explicit_task(argv[0], argv)
            cli.validate_usage(argv[0], argv[1:])
            needed = REQUIRED_FLAGS.get(argv[0])
            if needed:
                case.assertTrue(any(flag in argv for flag in needed),
                                f"`{' '.join(argv)}` 缺业务必填参数（{needed} 之一）：会被处理器拒绝")


class PrepareNextTextTest(unittest.TestCase):
    def test_prepared_next_carries_task_id(self):
        text, _ = tasks.prepare_next_text(
            [{"verification_id": "v1", "status": "passed"}],
            complexity="complex", task_id="2026-" + "a" * 32)
        self.assertIn("--task 2026-" + "a" * 32, text)
        self.assertIn("--finalize", text)
        _assert_commands_executable(self, [text])

    def test_failed_and_gap_next_carry_task_id(self):
        for commands in (
                [{"verification_id": "v1", "status": "failed"}],
                [{"verification_id": "v1", "status": "passed",
                  "input_problems": [{"path": "fixtures/a.json", "reason": "missing"}]}]):
            text, _ = tasks.prepare_next_text(
                commands, complexity="light", task_id="T-1")
            self.assertIn("--task T-1", text)
            _assert_commands_executable(self, [text])

    def test_manual_deferred_never_says_directly_finalizable(self):
        text, failed = tasks.prepare_next_text(
            [{"verification_id": "v1", "status": "passed"}],
            complexity="light", task_id="T-1", manual_deferred=["v-manual"])
        self.assertEqual(failed, [])
        self.assertNotIn("可直接定稿", text)
        self.assertIn("v-manual", text)
        self.assertIn("--decision-draft", text)
        self.assertIn("--decision", text)
        self.assertIn("--finalize", text)
        self.assertIn("--task T-1", text)
        _assert_commands_executable(self, [text])

    def test_manual_with_required_tdd_lists_both_prerequisites(self):
        """人工验收与必需 TDD 证据并存时，提示必须同时列出两个前置（不能提前返回漏掉 notes）。"""
        for complexity in ("light", "complex"):
            with self.subTest(complexity=complexity):
                text, _ = tasks.prepare_next_text(
                    [{"verification_id": "v1", "status": "passed"}],
                    complexity=complexity, tdd=True, task_id="T-1",
                    manual_deferred=["v2"])
                self.assertNotIn("可直接定稿", text)
                self.assertIn("--decision-draft", text)
                self.assertIn("--review-notes-draft", text)
                self.assertIn("--finalize --decision <文件> --review-notes <文件>", text)
                self.assertIn("--task T-1", text)
                _assert_commands_executable(self, [text])

    def test_complex_task_with_required_tdd_points_to_notes_draft(self):
        """复杂任务显式要求 TDD 证据时也不能说 notes 可选。"""
        text, _ = tasks.prepare_next_text(
            [{"verification_id": "v1", "status": "passed"}],
            complexity="complex", tdd=True, task_id="T-1")
        self.assertIn("--review-notes-draft", text)
        self.assertIn("--finalize --review-notes <文件>", text)
        self.assertNotIn("notes 可选", text)
        _assert_commands_executable(self, [text])

    def test_manual_observation_allowed_mentions_ai_observation(self):
        text, failed = tasks.prepare_next_text(
            [{"verification_id": "v1", "status": "passed"}],
            complexity="light", task_id="T-1", manual_deferred=["v-obs", "v-human"],
            manual_observation_allowed=["v-obs"])
        self.assertEqual(failed, [])
        self.assertNotIn("可直接定稿", text)
        self.assertIn("observation_allowed", text)
        self.assertIn("v-obs", text)
        self.assertIn("v-human", text)
        _assert_commands_executable(self, [text])


class ReadyApprovalNextTest(unittest.TestCase):
    def test_ready_approval_entry_is_executable(self):
        """`ready` 的待批准提示必须带决定来源（裸 `task-approve --task <id>` 会被处理器拒绝）。"""
        text = cli.ready_approval_next("T-1")
        self.assertIn("task-approve --task T-1 --draft --out <草稿>", text)
        self.assertIn("task-approve --task T-1 --decision <批准文件>", text)
        self.assertIn("task-start --task T-1", text)
        _assert_commands_executable(self, [text])


class BootstrapStageNavigationTest(unittest.TestCase):
    def _state(self, **pending):
        return {
            "effective": False,
            "changed_after_approval": [".wf/baseline.md"],
            "approved_digests": {".wf/baseline.md": "sha256:a"},
            "current_digests": {".wf/baseline.md": "sha256:b"},
            "approved_files": [".wf/baseline.md", ".wf/project-config.json"],
            "pending_bootstrap": dict({"id": "T-boot", "kind": "bootstrap",
                                       "status": "in_progress", "phase": "execute",
                                       "approved": True}, **pending),
        }

    def test_paused_in_flight_bootstrap_resumes_first(self):
        """暂停/挂起的接入任务必须先回显恢复前置，不能被引向必被拒的应用流程。"""
        cases = (
            ({"paused": True}, ("task-resume --task T-boot",)),
            ({"suspended": True}, ("task-reassess --task T-boot",)),
            ({"suspended": True, "paused": True},
             ("task-reassess --task T-boot", "task-resume --task T-boot")),
        )
        for flags, expected in cases:
            with self.subTest(flags=flags):
                facts = tasks.effective_config_problem_facts(self._state(**flags), entry="status")
                texts = [facts.get("next")] + list(facts.get("exits") or [])
                joined = "\n".join(item for item in texts if isinstance(item, str))
                next_text = facts.get("next") or ""
                for command in expected:
                    self.assertIn(command, joined)
                    self.assertIn(command, next_text)
                self.assertIn("baseline-apply --task T-boot", next_text)
                # 恢复前置必须排在应用之前（照 next 顺序做不会被拒）
                positions = [next_text.index(command) for command in expected]
                positions.append(next_text.index("baseline-apply"))
                self.assertEqual(positions, sorted(positions),
                                 f"恢复前置必须排在应用之前：{next_text}")
                _assert_commands_executable(self, texts)


class ParentChildGapReceiptTest(unittest.TestCase):
    def test_reason_matches_parent_persistence(self):
        """父子同时未闭合时，机器回执不得说父记录已入库。"""
        children = [{"task": "T-1", "state": "pending",
                     "resume": {"command": "archive --task T-1"}}]
        settlement = {"pending_task_records": children, "missing": [], "unverifiable": []}
        blocked = {"missing_files": [], "content_problems": [], "uncovered": [],
                   "index_conflicts": [{"path": ".wf/workflows/run.json"}],
                   "record": "r", "commit": None, "records": [], "committed": [],
                   "missing_records": [], "persisted": False}
        error = runs._record_group_incomplete_error(
            "run-1", "terminate", blocked, children=children, settlement=settlement)
        self.assertIs(error.facts.get("parent_record_persisted"), False)
        self.assertIn("run record and child task record groups", error.facts.get("reason") or "")
        committed = dict(blocked, persisted=True, index_conflicts=[])
        error2 = runs._record_group_incomplete_error(
            "run-1", "terminate", committed, children=children, settlement=settlement)
        self.assertIs(error2.facts.get("parent_record_persisted"), True)
        self.assertEqual(error2.facts.get("reason"),
                         "run record committed but child task record groups are not")


class _CheckArgs:
    """`task-check` 的旗标/取值最小替身（只给重入命令构造器用）。"""

    def __init__(self, flags=(), values=None):
        self._flags = set(flags)
        self._values = dict(values or {})

    def flag(self, name):
        return name in self._flags

    def value(self, name):
        return self._values.get(name)


class TaskCheckRerunCommandTest(unittest.TestCase):
    def test_keeps_stage_and_required_flags(self):
        """自举出口的"重跑"必须保住用户原本的 Check 阶段（`--prepare` 不能被换成裸 Check）。"""
        cases = (
            ((), {}, "task-check --task T-1"),
            (("--prepare",), {}, "task-check --task T-1 --prepare"),
            (("--finalize",), {}, "task-check --task T-1 --finalize"),
            (("--decision-draft",), {}, "task-check --task T-1 --decision-draft"),
            (("--review-notes-draft",), {}, "task-check --task T-1 --review-notes-draft"),
            ((), {"--run-verification": "v1"}, "task-check --task T-1 --run-verification v1"),
        )
        for flags, values, expected in cases:
            with self.subTest(flags=flags, values=values):
                command = tasks._task_check_rerun_command("T-1", _CheckArgs(flags, values))
                self.assertEqual(command, expected)
                _assert_commands_executable(self, [f"`{command}`"])


class RunSettleCommitFailureReceiptTest(unittest.TestCase):
    """结案提交失败回执：候选未发布与已落地违规必须分开，并透出持久化事实。"""

    def _settle_outcome(self, failure):
        return {"commit_failure": failure,
                "commit_failures": [dict(failure, stage="closing_record")],
                "head": "head-sha", "index_state": {},
                "record": ".wf/workflow-runs/r.json", "records": [],
                "error": "TaskError: WF_PERSISTENCE_FAILED: x", "uncovered": [],
                "missing_records": ["a"], "persisted": False}

    def test_unpublished_candidate_is_not_a_landed_commit(self):
        failure = {"reason": "HEAD moved to another branch while the candidate was being built",
                   "commit": None, "candidate_commit": "cand-sha", "head_untouched": True,
                   "base": "b", "head": "b"}
        error = runs._persist_failure("run-1", "finish", self._settle_outcome(failure))
        self.assertIs(error.facts.get("proven_violation"), False)
        self.assertIsNone(error.facts.get("evidence"))
        text = " ".join([error.next or ""]
                        + [str(item) for item in (error.facts.get("exits") or [])])
        self.assertNotIn("提交仍在分支上", text)
        self.assertIn("候选提交未发布", text)
        self.assertIs(error.facts.get("persisted"), False)
        self.assertEqual(error.facts.get("missing_records"), ["a"])

    def test_landed_violation_is_still_reported_as_landed(self):
        failure = {"reason": "commit content does not match the precheck content",
                   "commit": "landed-sha", "changed": ["a.txt"], "head_untouched": False}
        error = runs._persist_failure("run-1", "finish", self._settle_outcome(failure))
        self.assertIs(error.facts.get("proven_violation"), True)
        self.assertIn("提交仍在分支上", str(error.facts.get("exit") or ""))

    def test_hook_rejection_receipt_keeps_persistence_facts(self):
        """普通 hook 拒绝（候选被拒）也要带 persisted=false 与 missing_records。"""
        failure = {"reason": "commit contains paths outside the authorized set",
                   "commit": None, "candidate_commit": "cand-sha", "extra": ["extra.txt"],
                   "head_untouched": True}
        error = runs._persist_failure("run-1", "terminate", self._settle_outcome(failure))
        self.assertIs(error.facts.get("persisted"), False)
        self.assertEqual(error.facts.get("missing_records"), ["a"])
        self.assertIs(error.facts.get("proven_violation"), False)
        self.assertIn("候选提交被拒", str(error.facts.get("exit") or ""))


class NextTextsAreExecutableTest(unittest.TestCase):
    def test_stale_check_next_carries_task_id(self):
        text = protocol.stale_check_next("T-9")
        self.assertIn("--task T-9", text)
        _assert_commands_executable(self, [text])

    def test_import_next_text_carries_task_id(self):
        task = {"id": "T-7", "reviews": {"launches": [{"round": 1}], "imported": [],
                                         "rounds": []}}
        text = review.import_next_text(task, 1)
        self.assertIn("--task T-7", text)
        _assert_commands_executable(self, [text])

    def test_review_launch_next_texts_carry_task_id(self):
        task = {"id": "T-7", "reviews": {"launches": [{"round": 1}, {"round": 2}],
                                         "imported": [], "rounds": []}}
        text = review.import_next_text(task, 1)
        self.assertIn("--task T-7", text)
        _assert_commands_executable(self, [text])

    def test_run_next_texts_carry_run_id(self):
        run_id = "run-abc"
        cases = [
            {"id": run_id, "terminal": None, "paused": False, "cursor": {}},
            {"id": run_id, "terminal": None, "paused": True, "cursor": {}},
            {"id": run_id, "terminal": None, "paused": False, "cursor": {},
             "all_steps_settled": True},
            {"id": run_id, "terminal": "normal", "paused": False, "cursor": {},
             "complete": True},
            {"id": run_id, "terminal": "normal", "paused": False, "cursor": {},
             "action_state": "persist_pending"},
            {"id": run_id, "terminal": None, "paused": False, "cursor": {},
             "closing_mode": "abnormal", "plan_path": "/tmp/plan.json",
             "plan_present": True},
            {"id": run_id, "terminal": None, "paused": False, "cursor": {},
             "closing_mode": "normal"},
        ]
        for run in cases:
            with self.subTest(run=run):
                text = protocol.next_for_run(run, {})
                self.assertIn(run_id, text or "")
                _assert_commands_executable(self, [text])

    def test_effective_config_facts_are_executable(self):
        state = {
            "effective": False,
            "changed_after_approval": [".wf/baseline.md"],
            "approved_digests": {".wf/baseline.md": "sha256:a"},
            "current_digests": {".wf/baseline.md": "sha256:b"},
            "approved_files": [".wf/baseline.md", ".wf/project-config.json"],
            "pending_bootstrap": None,
        }
        facts = tasks.effective_config_problem_facts(state, entry="status")
        texts = [facts.get("next")] + list(facts.get("exits") or [])
        joined = "\n".join(text for text in texts if isinstance(text, str))
        # 恢复路线必须可照着做完：只恢复被改文件到已批准摘要对应字节（不取索引内容）、
        # 接入任务命令带必填参数与完整步骤。
        self.assertIn(".wf/baseline.md", joined)
        self.assertIn("facts.approved", joined)
        self.assertNotIn("git checkout -- .wf/baseline.md", joined)
        self.assertIn("task-new --kind bootstrap --title <标题>", joined)
        self.assertIn("task-approve --task <id> --decision", joined)
        self.assertIn("task-start --task <id>", joined)
        self.assertIn("--files .wf/baseline.md,.wf/project-config.json --preview", joined)
        self.assertIn("--files .wf/baseline.md,.wf/project-config.json --decision", joined)
        _assert_commands_executable(self, texts)

    def test_closing_mode_mismatch_nexts_carry_run_id(self):
        error = runs._closing_mode_mismatch_error("run-1", "finish", "abnormal", "terminate")
        self.assertEqual(error.code, "WF_ACTION_INCOMPLETE")
        self.assertIs(error.facts.get("persisted"), False)
        self.assertIn("--run run-1", error.next or "")
        _assert_commands_executable(self, [error.next] + list(error.facts.get("exits") or []))

    def test_child_record_gap_error_keeps_children_and_run_arg(self):
        children = [{"task": "T-1", "state": "pending",
                     "resume": {"command": "archive --task T-1"}}]
        settlement = {"pending_task_records": children, "missing": [], "unverifiable": []}
        outcome = {"missing_files": [], "content_problems": [], "uncovered": [],
                   "index_conflicts": [], "record": "r", "commit": None,
                   "records": [], "committed": [], "missing_records": []}
        error = runs._record_group_incomplete_error(
            "run-1", "terminate", outcome, children=children, settlement=settlement)
        self.assertEqual(error.code, "WF_PERSISTENCE_FAILED")
        self.assertIs(error.facts.get("persisted"), False)
        self.assertEqual(error.facts.get("children"), children)
        self.assertIn("--run run-1", error.next or "")
        _assert_commands_executable(self, [error.next] + list(error.facts.get("exits") or []))

    def test_effective_config_with_inflight_bootstrap_continues_it(self):
        """已有在途接入任务时，漂移恢复路线必须继续它（新建会被 WF_TARGET_COLLISION 拒绝）。

        阶段感知：未批准 → 批准+开工；已批准未开工 → 只开工；已开工 → 只 baseline-apply。
        提示里不得出现该阶段会被拒的步骤。
        """
        cases = (
            ("plan", False, True, True),
            ("plan", True, False, True),
            ("execute", True, False, False),
        )
        for phase, approved, need_approve, need_start in cases:
            with self.subTest(phase=phase, approved=approved):
                state = {
                    "effective": False,
                    "changed_after_approval": [".wf/baseline.md"],
                    "approved_digests": {".wf/baseline.md": "sha256:a"},
                    "current_digests": {".wf/baseline.md": "sha256:b"},
                    "approved_files": [".wf/baseline.md", ".wf/project-config.json"],
                    "pending_bootstrap": {"id": "T-boot", "kind": "bootstrap",
                                          "status": "not_started" if phase == "plan"
                                          else "in_progress", "phase": phase,
                                          "approved": approved},
                }
                facts = tasks.effective_config_problem_facts(state, entry="status")
                texts = [facts.get("next")] + list(facts.get("exits") or [])
                joined = "\n".join(text for text in texts if isinstance(text, str))
                self.assertIn("--task T-boot", joined)
                self.assertNotIn("task-new --kind bootstrap", joined)
                self.assertIn("--files .wf/baseline.md,.wf/project-config.json --preview", joined)
                self.assertEqual(facts.get("task"), "T-boot")
                self.assertEqual("task-approve --task T-boot" in joined, need_approve, joined)
                self.assertEqual("task-start --task T-boot" in joined, need_start, joined)
                _assert_commands_executable(self, texts)

    def test_bootstrap_check_baseline_apply_exits_are_executable(self):
        """自举任务 Check 前的 baseline-apply 出口：命令带必填参数，且只列该阶段还缺的步骤。"""
        cases = (
            ({"phase": "plan"}, True, True),
            ({"phase": "plan", "plan": {"approval": {"choice": "approve"}, "approved_version": "v1"}},
             False, True),
            ({"phase": "execute"}, False, False),
        )
        for task, need_approve, need_start in cases:
            with self.subTest(task=task):
                exits, next_text = tasks._bootstrap_baseline_apply_exits("T-1", task)
                joined = "\n".join([next_text] + list(exits))
                self.assertIn("--files .wf/baseline.md,.wf/project-config.json --preview", joined)
                self.assertIn("--files .wf/baseline.md,.wf/project-config.json --decision", joined)
                self.assertEqual("task-approve --task T-1" in joined, need_approve, joined)
                self.assertEqual("task-start --task T-1" in joined, need_start, joined)
                _assert_commands_executable(self, [next_text] + list(exits))

    def test_bootstrap_check_baseline_apply_exits_resume_paused_task_first(self):
        """暂停/挂起的接入任务从 Check 入口进，也必须先回显恢复前置（与 status/ready 同一套）。"""
        cases = (
            ({"phase": "execute", "paused": True}, ("task-resume --task T-1",)),
            ({"phase": "execute", "suspended": True}, ("task-reassess --task T-1",)),
            ({"phase": "execute", "suspended": True, "paused": True},
             ("task-reassess --task T-1", "task-resume --task T-1")),
        )
        for task, expected in cases:
            with self.subTest(task=task):
                exits, next_text = tasks._bootstrap_baseline_apply_exits("T-1", task)
                joined = "\n".join([next_text] + list(exits))
                for command in expected:
                    self.assertIn(command, joined)
                    self.assertIn(command, next_text)
                positions = [next_text.index(command) for command in expected]
                positions.append(next_text.index("baseline-apply --task T-1"))
                self.assertEqual(positions, sorted(positions),
                                 f"恢复前置必须排在应用之前：{next_text}")
                _assert_commands_executable(self, [next_text] + list(exits))

    def test_bootstrap_check_baseline_apply_exits_keep_original_rerun_entry(self):
        """单项验证的出口必须回到 `--run-verification <id>`，不能换成整轮 Check。"""
        exits, next_text = tasks._bootstrap_baseline_apply_exits(
            "T-1", {"phase": "execute"}, rerun="task-check --task T-1 --run-verification v1")
        joined = "\n".join([next_text] + list(exits))
        self.assertIn("task-check --task T-1 --run-verification v1", joined)
        self.assertNotIn("`task-check --task T-1`", joined)
        _assert_commands_executable(self, [next_text] + list(exits))

    def test_parent_and_child_blocked_receipt_names_both_gaps(self):
        """父子记录同时待提交时，回执不得说父记录已入库，并同时保留两组恢复动作。"""
        children = [{"task": "T-1", "state": "pending",
                     "resume": {"command": "archive --task T-1"}}]
        settlement = {"pending_task_records": children, "missing": [], "unverifiable": []}
        outcome = {"persisted": False, "commit": None, "record": "r",
                   "missing_files": [], "content_problems": [], "uncovered": [],
                   "index_conflicts": [{"path": "r"}], "missing_records": ["r"],
                   "records": [], "committed": []}
        error = runs._record_group_incomplete_error(
            "run-1", "terminate", outcome, children=children, settlement=settlement)
        self.assertEqual(error.code, "WF_PERSISTENCE_FAILED")
        self.assertIs(error.facts.get("persisted"), False)
        self.assertIs(error.facts.get("parent_record_persisted"), False)
        self.assertIn("--run run-1", error.next or "")
        self.assertIn("archive --task T-1", error.next or "")
        self.assertNotIn("实例记录已入库", error.next or "")
        _assert_commands_executable(self, [error.next] + list(error.facts.get("exits") or []))

    def test_record_group_gap_nexts_carry_run_id(self):
        outcome = {"missing_files": ["a.md"], "content_problems": [], "uncovered": [],
                   "index_conflicts": [], "record": "r", "commit": None,
                   "records": [], "committed": [], "missing_records": ["a.md"]}
        text = runs._record_group_blocked_next("run-1", "finish", outcome)
        _assert_commands_executable(self, [text])
        error = runs._record_group_incomplete_error("run-1", "finish", outcome)
        self.assertNotEqual(error.code, "WF_OK")
        self.assertIs(error.facts.get("persisted"), False)
        _assert_commands_executable(
            self, [error.next] + list(error.facts.get("exits") or []))
        uncovered = dict(outcome, missing_files=[], missing_records=["a.md"],
                         uncovered=["a.md"])
        text = runs._record_group_blocked_next("run-1", "finish", uncovered)
        self.assertIn("--run run-1", text)
        _assert_commands_executable(self, [text])


if __name__ == "__main__":
    unittest.main()
