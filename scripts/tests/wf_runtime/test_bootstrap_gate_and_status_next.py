"""开工前置与状态页下一步的一致性。

缺陷形态：
1. 新项目可建普通任务并走完批准，直到 `task-start` 才被"缺基线/配置"拦下；此时会话
   已绑定不可开工对象，"先建 initialize 任务"的出口在本会话不可执行；
2. 批准后 `status` 仍按位置表报 `task-approve`，把 AI 送进必然被拒的重复批准；
3. 接收方在 recovering 读 `status --short` 时看不到 `handover_for_me`，next 被位置表
   指到 `bind`——与 `wf-start` 的接收四步相反。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, cli, gates, protocol, runs, tasks  # noqa: E402

BASELINE = ("# 项目基线\n\n<!-- wf-governance:v1 -->\n```json\n"
            '{"paths": [], "reason": "无治理面", "decided_by": "human:test",'
            ' "decided_at": "2026-01-01T00:00:00Z"}\n```\n')


class BootstrapPrerequisiteTest(unittest.TestCase):
    def test_missing_config_reported(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            problem = tasks.bootstrap_prerequisite(root)
        self.assertIsNotNone(problem)
        self.assertEqual(problem["missing"], ".wf/project-config.json")
        self.assertTrue(any("initialize" in item for item in problem["exits"]))

    def test_missing_baseline_reported(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            problem = tasks.bootstrap_prerequisite(root)
        self.assertIsNotNone(problem)
        self.assertEqual(problem["missing"], ".wf/baseline.md")

    def test_ready_project_without_governance_is_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write("# 无治理块\n")
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("governance", problem["reason"])

    def test_ready_project_passes(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self.assertIsNone(tasks.bootstrap_prerequisite(root))


class GitReadinessTest(unittest.TestCase):
    """无 Git / 无 HEAD 的开工出口必须可执行（2026-11-29 冷启动实测）。"""

    def _git(self, root, *args):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)

    def test_missing_repository_names_init_and_first_commit(self):
        with tempfile.TemporaryDirectory() as root:
            problem = tasks.git_readiness_problem(root)
        self.assertIsNotNone(problem)
        self.assertEqual(problem["missing"], "git repository")
        text = "；".join(problem["exits"])
        self.assertIn("git init", text)
        self.assertIn("首个 HEAD", text)
        self.assertIn("不要自行设置身份", text)

    def test_no_head_names_the_skeleton_commit(self):
        with tempfile.TemporaryDirectory() as root:
            self._git(root, "init", "-q")
            problem = tasks.git_readiness_problem(root)
        self.assertIsNotNone(problem)
        self.assertEqual(problem["missing"], "git HEAD")
        text = "；".join(problem["exits"])
        self.assertIn(".wf/", text)
        self.assertIn(".gitignore", text)
        self.assertIn("首个 HEAD", text)

    def test_ready_repository_passes(self):
        with tempfile.TemporaryDirectory() as root:
            self._git(root, "init", "-q")
            self._git(root, "config", "user.email", "t@example.com")
            self._git(root, "config", "user.name", "t")
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self._git(root, "add", ".wf/baseline.md")
            self._git(root, "commit", "-qm", "skeleton")
            self.assertIsNone(tasks.git_readiness_problem(root))


class MissingProjectInputTest(unittest.TestCase):
    """基线/配置缺失是初始化事实，不得折成"批准缺失"再让人重批。"""

    def _call(self, root, parts):
        with mock.patch.object(check, "anchor_parts", return_value=parts):
            with self.assertRaises(check.CheckError) as caught:
                check.current_anchor(SimpleNamespace(root=root), {})
        return caught.exception

    def test_missing_config_is_a_setup_fact(self):
        with tempfile.TemporaryDirectory() as root:
            error = self._call(root, {"baseline_digest": "sha256:x", "config_digest": None})
        self.assertEqual(error.code, "WF_CAPABILITY_UNAVAILABLE")
        self.assertIn(".wf/project-config.json", error.facts["missing"])
        self.assertTrue(any("baseline-apply" in item for item in error.facts["exits"]))

    def test_missing_baseline_is_the_same_class(self):
        with tempfile.TemporaryDirectory() as root:
            error = self._call(root, {"baseline_digest": None, "config_digest": "sha256:x"})
        self.assertEqual(error.code, "WF_CAPABILITY_UNAVAILABLE")
        self.assertIn(".wf/baseline.md", error.facts["missing"])

    def test_present_file_keeps_approval_class(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            error = self._call(root, {"baseline_digest": "sha256:x", "config_digest": None})
        self.assertEqual(error.code, "WF_APPROVAL_MISSING")
        self.assertEqual(error.facts["missing_anchor_inputs"], ["config_digest"])


class ArchiveDisplayStateTest(unittest.TestCase):
    """归档成功且持久化后，状态页不再显示 persist_pending。"""

    def _position(self, persisted):
        task = {"status": "archived", "action": {"kind": "task.archive", "state": "persist_pending"}}
        with mock.patch.object(tasks, "archive_persisted", return_value={"persisted": persisted}):
            return cli._archive_display_position(SimpleNamespace(root="/nonexistent"), task,
                                                 {"action_state": "persist_pending"})

    def test_persisted_archive_displays_done(self):
        self.assertEqual(self._position(True)["action_state"], "done")

    def test_unpersisted_archive_keeps_pending(self):
        self.assertEqual(self._position(False)["action_state"], "persist_pending")


class InstanceStartupProbeTest(unittest.TestCase):
    """实例启动探针不得用裸 task id 拼路径，也不得把终态保留绑定报成问题。"""

    def _project(self, root, *, terminal=None, cursor_task="t-1", task_dir="t-1-task"):
        os.makedirs(os.path.join(root, ".wf", "session-bindings"), exist_ok=True)
        os.makedirs(os.path.join(root, ".wf", "workflow-runs"), exist_ok=True)
        os.makedirs(os.path.join(root, ".wf", "tasks", task_dir), exist_ok=True)
        with open(os.path.join(root, ".wf", "session-bindings", "k.json"), "w", encoding="utf-8") as handle:
            json.dump({"object": {"kind": "run", "id": "run-1"}, "instance_id": "i"}, handle)
        with open(os.path.join(root, ".wf", "workflow-runs", "run-1.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "run-1", "terminal": terminal,
                       "definition": {"digest": "sha256:x"},
                       "cursor": {"task_id": cursor_task}}, handle)
        with open(os.path.join(root, ".wf", "tasks", task_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "t-1", "status": "in_progress"}, handle)
        return SimpleNamespace(root=root, key=lambda required=True: "k")

    def test_inflight_cursor_task_is_found_by_slug(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = self._project(root)
            result = tasks._instance_startup_probe(ctx)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["detail"]["cursor_task"], "t-1")

    def test_terminal_binding_is_history_not_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = self._project(root, terminal="normal")
            result = tasks._instance_startup_probe(ctx)
        self.assertEqual(result["status"], "ok", result)
        self.assertIn("history", result["detail"]["terminal_note"])

    def test_missing_cursor_task_is_reported(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = self._project(root, cursor_task="t-404")
            result = tasks._instance_startup_probe(ctx)
        self.assertEqual(result["status"], "blocked", result)
        self.assertIn("cursor task record missing", result["problems"])


class CommitGrantParsingTest(unittest.TestCase):
    """实例结束与任务归档共用同一 subject 路径口径（多路径一条决定）。"""

    def test_instance_grant_splits_string_subject(self):
        self.assertEqual(runs._grant_paths("a.txt, b.txt\nc.txt d.txt"),
                         ["a.txt", "b.txt", "c.txt", "d.txt"])

    def test_task_and_instance_share_the_splitter(self):
        self.assertEqual(tasks.subject_paths(["a", "b"]), ["a", "b"])
        self.assertEqual(tasks.subject_paths("a;b"), ["a", "b"])


class KnowledgeGateTest(unittest.TestCase):
    """缺知识处置是 AI 可执行的记录动作，不是人裁语义。"""

    def test_missing_knowledge_points_to_task_knowledge(self):
        ctx = SimpleNamespace(root="/nonexistent")
        satisfied, code, facts = gates.verify_step(ctx, {"knowledge": None}, "task.knowledge-disposed")
        self.assertFalse(satisfied)
        self.assertEqual(code, "WF_ACTION_INCOMPLETE")
        text = "；".join(facts["exits"])
        self.assertIn("task-knowledge", text)
        self.assertIn("--no-update", text)


class ArchivedShortStatusTest(unittest.TestCase):
    """归档后 `status --short` 不得把框架自己的目录移动报成批准失效。"""

    def test_archived_task_skips_archive_precheck(self):
        task = {"phase": "finish", "status": "archived"}
        with mock.patch.object(tasks, "archive_precheck",
                               side_effect=AssertionError("归档任务不应再跑 before_archive 预检")):
            self.assertEqual(cli._short_status_precheck(None, task, tasks), {"blocking": []})

    def test_active_finish_task_still_runs_precheck(self):
        task = {"phase": "finish", "status": "in_progress"}
        with mock.patch.object(tasks, "archive_precheck", return_value={"blocking": ["x"]}) as precheck:
            self.assertEqual(cli._short_status_precheck(None, task, tasks), {"blocking": ["x"]})
        precheck.assert_called_once()


class StatusNextTest(unittest.TestCase):
    def setUp(self):
        self.states = protocol.states()

    def test_unapproved_plan_points_to_approve(self):
        for status in ("not_started", "in_progress"):
            text = self.states.next_for(status, "plan", approved=False)
            self.assertIn("task-approve", text)

    def test_approved_plan_points_to_start(self):
        for status in ("not_started", "in_progress"):
            text = self.states.next_for(status, "plan", approved=True)
            self.assertIn("task-start", text)

    def test_default_keeps_position_table(self):
        for status in self.states.status_enum:
            for phase in self.states.phase_enum:
                expected = self.states.next_by_position.get(f"{status}/{phase}")
                if expected is None:
                    continue
                self.assertEqual(self.states.next_for(status, phase), expected)

    def test_paused_wins_over_approval(self):
        text = self.states.next_for("not_started", "plan", paused=True, approved=True)
        self.assertIn("task-resume", text)


class FinishStaleCheckTest(unittest.TestCase):
    def test_finish_with_invalid_check_points_to_check(self):
        task = {"phase": "finish", "status": "in_progress"}
        scope = {"conditions": {"C1_check_valid": False}}
        self.assertIn("task-check", cli.finish_check_stale_next(task, scope))
        self.assertNotIn("archive", cli.finish_check_stale_next(task, scope))

    def test_valid_check_keeps_position_next(self):
        task = {"phase": "finish", "status": "in_progress"}
        scope = {"conditions": {"C1_check_valid": True}}
        self.assertIsNone(cli.finish_check_stale_next(task, scope))

    def test_paused_wins(self):
        task = {"phase": "finish", "status": "in_progress", "paused": True}
        scope = {"conditions": {"C1_check_valid": False}}
        self.assertIsNone(cli.finish_check_stale_next(task, scope))

    def test_archived_never_asks_to_recheck(self):
        task = {"phase": "finish", "status": "archived"}
        scope = {"conditions": {"C1_check_valid": False}}
        self.assertIsNone(cli.finish_check_stale_next(task, scope))


class HandoverNextTextTest(unittest.TestCase):
    def _record(self, receiver="receiver-key"):
        return {
            "state": "recovering",
            "holder": None,
            "checkpoint": None,
            "handover": {
                "from": "initiator-key",
                "receiver_session_key": receiver,
                "object_or_preparation": {"kind": "task", "id": "t-1"},
                "invalidated_generation": 3,
            },
        }

    def test_receiver_gets_legacy_takeover(self):
        handover, for_me, text = cli.handover_next_text(self._record(), "receiver-key")
        self.assertFalse(for_me)
        # 旧交接只作历史事实：接收方直接带 `--task` 继续（绑定不改变任何判定）。
        self.assertIn("--task <id>", text)
        self.assertNotIn("writer-handover", text)
        self.assertIn("from", handover)

    def test_all_roles_get_legacy_text(self):
        for key in ("initiator-key", "receiver-key", "someone-else"):
            _, for_me, text = cli.handover_next_text(self._record(), key)
            self.assertFalse(for_me)
            self.assertIn("--task <id>", text)

    def test_non_recovering_has_no_next(self):
        _, for_me, text = cli.handover_next_text({"state": "held", "holder": {}}, "k")
        self.assertFalse(for_me)
        self.assertIsNone(text)

class HandoverDoesNotHijackNextTest(unittest.TestCase):
    """设计稿 §4.4：handover 只进 facts，不抢 next（2026-12-07 复核）。"""

    def test_handover_hint_is_a_fact_not_next(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
        record = {"state": "recovering", "holder": None, "checkpoint": None,
                  "handover": {"from": "initiator-key",
                               "receiver_session_key": "receiver-key",
                               "object_or_preparation": {"kind": "task", "id": "t-1"},
                               "invalidated_generation": 3}}
        ctx = cli.Context(root, ["status"])
        ctx.command = "status"
        args = cli.Args(["status"])
        with mock.patch.object(cli, "_check_layout", return_value=None), \
             mock.patch.object(ctx, "writer", return_value=record), \
             mock.patch.object(ctx, "key", return_value="receiver-key"), \
             mock.patch.object(ctx, "session", return_value=None), \
             mock.patch.object(tasks, "startup_check", return_value={}), \
             mock.patch.object(protocol, "states") as states:
            states.return_value.next_for.return_value = "按位置表的下一步"
            result = cli.cmd_status(ctx, args)
        self.assertEqual(result["next"], "按位置表的下一步")
        self.assertIn("legacy_handover_hint", result["facts"])
        self.assertNotIn("bind --task", result["next"])

    def _status_with_trellis(self, short):
        root = tempfile.mkdtemp()
        research = os.path.join(root, ".trellis", "tasks", "research")
        os.makedirs(research)
        with open(os.path.join(research, "note.md"), "w", encoding="utf-8") as handle:
            handle.write("# note\n")
        os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
        ctx = cli.Context(root, ["status"])
        ctx.command = "status"
        args = cli.Args(["status", "--short"] if short else ["status"])
        with mock.patch.object(cli, "_check_layout", return_value=None), \
             mock.patch.object(ctx, "writer", return_value={"state": "idle"}), \
             mock.patch.object(ctx, "key", return_value="receiver-key"), \
             mock.patch.object(ctx, "session", return_value=None), \
             mock.patch.object(tasks, "startup_check", return_value={}), \
             mock.patch.object(protocol, "states") as states:
            states.return_value.next_for.return_value = "按位置表的下一步"
            return cli.cmd_status(ctx, args)

    def test_short_status_omits_absorption_facts_while_trellis_present(self):
        result = self._status_with_trellis(short=True)
        self.assertNotIn("absorption", result["facts"])
        self.assertIn("checklist", result["facts"]["trellis"])

    def test_full_status_includes_absorption_facts_while_trellis_present(self):
        result = self._status_with_trellis(short=False)
        self.assertEqual(result["facts"]["absorption"]["research"]["files"], 1)
        self.assertIn(".trellis/tasks/research/note.md",
                      result["facts"]["absorption"]["research"]["sample"])


if __name__ == "__main__":
    unittest.main()
