"""开工前置与状态页下一步的一致性。

缺陷形态：
1. 新项目可建普通任务并走完批准，直到 `task-start` 才被"缺基线/配置"拦下；此时会话
   已绑定不可开工对象，"先建 initialize 任务"的出口在本会话不可执行；
2. 批准后 `status` 仍按位置表报 `task-approve`，把 AI 送进必然被拒的重复批准；
3. 已退役的会话交接记录被状态页或独立 repair 当成现行记录。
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
            self._write_approved_task(root, "t-boot", digests=self._digests(root))
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("governance", problem["reason"])

    def _write_bootstrap_task(self, root, *, baseline_apply=None):
        directory = os.path.join(root, ".wf", "tasks", "t-boot")
        os.makedirs(directory, exist_ok=True)
        record = {"schema_version": 2, "id": "t-boot", "title": "接入", "kind": "bootstrap",
                  "status": "in_progress", "phase": "plan"}
        if baseline_apply is not None:
            record["baseline_apply"] = baseline_apply
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(record))

    def test_inflight_bootstrap_draft_does_not_block_ordinary_tasks(self):
        """2026-12-22 收窄：已有生效基线/配置时，仅在途自举任务（未批准 baseline-apply）
        不阻断普通任务创建；同一时间只允许一项自举工作的限制不受影响。"""
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self._write_approved_task(root, "t-old", digests=self._digests(root),
                                      archived=True)
            self._write_bootstrap_task(root)
            self.assertIsNone(tasks.bootstrap_prerequisite(root))

    def test_draft_baseline_without_approval_blocks(self):
        """2026-12-22：首次接入只写了草稿（没有 baseline-apply 批准）时，普通任务仍阻断。"""
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self._write_bootstrap_task(root)
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("baseline", problem["reason"])
            self.assertTrue(any("baseline-apply" in item for item in problem["exits"]))

    def test_non_current_schema_record_is_not_evidence(self):
        """非当前 schema 的记录不能作为基线生效证据（它本身会被 status/gate 判无效）。"""
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            directory = os.path.join(root, ".wf", "tasks", "archive", "2026-01", "t-old")
            os.makedirs(directory, exist_ok=True)
            record = {"schema_version": 1, "id": "t-old", "title": "接入", "kind": "bootstrap",
                      "status": "archived", "terminal": "normal",
                      "baseline_apply": {"files": [".wf/baseline.md", ".wf/project-config.json"],
                                         "digests": {}}}
            with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
                handle.write(json.dumps(record))
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("no human-approved baseline-apply", problem["reason"])

    def test_changed_approved_baseline_still_blocks(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self._write_bootstrap_task(root, baseline_apply={
                "at": "2026-12-23T00:00:00Z",
                "files": [".wf/baseline.md", ".wf/project-config.json"],
                "digests": {".wf/baseline.md": "sha256:" + "0" * 64,
                            ".wf/project-config.json": "sha256:" + "0" * 64},
                "approved_at": {".wf/baseline.md": "2026-12-23T00:00:00Z",
                                ".wf/project-config.json": "2026-12-23T00:00:00Z"},
                "last": {
                    "proposal_digest": "sha256:" + "0" * 64,
                    "files": [".wf/baseline.md", ".wf/project-config.json"],
                    "digests": {".wf/baseline.md": "sha256:" + "0" * 64,
                                ".wf/project-config.json": "sha256:" + "0" * 64},
                    "approved_at": {".wf/baseline.md": "2026-12-23T00:00:00Z",
                                    ".wf/project-config.json": "2026-12-23T00:00:00Z"}},
                "full_approval": {
                    "proposal_digest": "sha256:" + "0" * 64,
                    "files": [".wf/baseline.md", ".wf/project-config.json"],
                    "digests": {".wf/baseline.md": "sha256:" + "0" * 64,
                                ".wf/project-config.json": "sha256:" + "0" * 64},
                    "approved_at": {".wf/baseline.md": "2026-12-23T00:00:00Z",
                                    ".wf/project-config.json": "2026-12-23T00:00:00Z"}}})
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("changed", problem["reason"])

    def test_separate_single_file_approvals_are_not_a_full_approval(self):
        """首次完整批准必须由同一份提案同时覆盖两文件，分开签只累计后续更新。"""
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            digests = self._digests(root)
            for task_id, path in (("t-base", ".wf/baseline.md"),
                                  ("t-config", ".wf/project-config.json")):
                directory = os.path.join(root, ".wf", "tasks", task_id)
                os.makedirs(directory, exist_ok=True)
                approved_at = {path: "2026-12-23T00:00:00Z"}
                record = {
                    "schema_version": 2, "id": task_id, "title": "接入",
                    "kind": "bootstrap", "status": "archived", "terminal": "normal",
                    "phase": "finish",
                    "baseline_apply": {
                        "at": "2026-12-23T00:00:00Z",
                        "files": [path],
                        "digests": {path: digests[path]},
                        "approved_at": approved_at,
                        "last": {
                            "proposal_digest": "sha256:" + "0" * 64,
                            "files": [path],
                            "digests": {path: digests[path]},
                            "approved_at": approved_at,
                        },
                    },
                }
                with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
                    handle.write(json.dumps(record))
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIn("have no human-approved baseline-apply covering both files",
                          problem["reason"])

    def test_legacy_last_only_record_is_not_current_full_approval(self):
        """旧形状（只有 last、缺 full_approval）不再被接受：需重新完整批准。"""
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            digests = self._digests(root)
            approved_at = {".wf/baseline.md": "2026-12-23T00:00:00Z",
                           ".wf/project-config.json": "2026-12-23T00:00:00Z"}
            self._write_bootstrap_task(root, baseline_apply={
                "at": "2026-12-23T00:00:00Z",
                "files": [".wf/baseline.md", ".wf/project-config.json"],
                "digests": digests, "approved_at": approved_at,
                "last": {"proposal_digest": "sha256:" + "0" * 64,
                         "files": [".wf/baseline.md", ".wf/project-config.json"],
                         "digests": digests, "approved_at": approved_at}})
            problem = tasks.bootstrap_prerequisite(root)
            self.assertIsNotNone(problem)
            self.assertIsNone(problem.get("full_approval_source"))
            self.assertIn("baseline-apply", problem["reason"])

    def _write_approved_task(self, root, task_id, *, kind="bootstrap", digests=None,
                             archived=False):
        if archived:
            directory = os.path.join(root, ".wf", "tasks", "archive", "2026-01", task_id)
        else:
            directory = os.path.join(root, ".wf", "tasks", task_id)
        os.makedirs(directory, exist_ok=True)
        record = {"schema_version": 2, "id": task_id, "title": "接入", "kind": kind,
                  "status": "in_progress", "phase": "plan"}
        if digests is not None:
            approved_at = {
                ".wf/baseline.md": "2026-12-23T00:00:00Z",
                ".wf/project-config.json": "2026-12-23T00:00:00Z",
            }
            record["baseline_apply"] = {
                "at": "2026-12-23T00:00:00Z",
                "files": [".wf/baseline.md", ".wf/project-config.json"],
                "digests": digests, "approved_at": approved_at,
                "last": {
                    "proposal_digest": "sha256:" + "0" * 64,
                    "files": [".wf/baseline.md", ".wf/project-config.json"],
                    "digests": digests, "approved_at": approved_at},
                "full_approval": {
                    "proposal_digest": "sha256:" + "0" * 64,
                    "files": [".wf/baseline.md", ".wf/project-config.json"],
                    "digests": digests, "approved_at": approved_at}}
        with open(os.path.join(directory, "task.json"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(record))

    def _digests(self, root):
        from wflib import fingerprint
        return {path: (fingerprint.item(root, path) or {}).get("digest")
                for path in (".wf/baseline.md", ".wf/project-config.json")}

    def test_ready_project_passes(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            with open(os.path.join(root, ".wf", "project-config.json"), "w", encoding="utf-8") as handle:
                handle.write('{"schema_version": 1}\n')
            with open(os.path.join(root, ".wf", "baseline.md"), "w", encoding="utf-8") as handle:
                handle.write(BASELINE)
            self.assertIsNotNone(tasks.bootstrap_prerequisite(root),
                                 "只有文件、没有已批准 baseline-apply 的草稿基线不可用")
            self._write_approved_task(root, "t-boot", digests=self._digests(root))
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
        os.makedirs(os.path.join(root, ".wf", "workflow-runs"), exist_ok=True)
        os.makedirs(os.path.join(root, ".wf", "tasks", task_dir), exist_ok=True)
        with open(os.path.join(root, ".wf", "workflow-runs", "run-1.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "run-1", "terminal": terminal,
                       "definition": {"digest": "sha256:x"},
                       "cursor": {"task_id": cursor_task}}, handle)
        with open(os.path.join(root, ".wf", "tasks", task_dir, "task.json"), "w", encoding="utf-8") as handle:
            json.dump({"id": "t-1", "status": "in_progress"}, handle)
        # R12（2026-12-12）：绑定文件不再读取——实例对象由显式对象键 `run:<id>` 合成。
        return SimpleNamespace(root=root, key=lambda required=True: "run:run-1")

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
            self.assertEqual(cli._status_precheck(None, task, tasks), {"blocking": []})

    def test_active_finish_task_still_runs_precheck(self):
        task = {"phase": "finish", "status": "in_progress"}
        with mock.patch.object(tasks, "archive_precheck", return_value={"blocking": ["x"]}) as precheck:
            self.assertEqual(cli._status_precheck(None, task, tasks), {"blocking": ["x"]})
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


class RetiredHandoverTest(unittest.TestCase):
    def test_status_and_repair_ignore_legacy_writer(self):
        repair = REPO / "docs/workflows/wf/payload/bin/repair.py"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / ".wf/lib/wflib").mkdir(parents=True)
            (root / ".wf/bin").mkdir()
            (root / ".wf/bin/wf.py").touch()

            task_id = "2026-" + "a" * 32
            task = root / ".wf/tasks" / task_id / "task.json"
            task.parent.mkdir(parents=True)
            task.write_text(json.dumps({"schema_version": 2, "id": task_id, "kind": "ordinary",
                                       "status": "not_started", "phase": "plan"}), encoding="utf-8")

            def status(flags):
                ctx = cli.Context(root, flags)
                ctx.command = "status"
                ctx.manifest = lambda: {}
                ctx.rule_version = lambda: "test-rule"
                return cli.cmd_status(ctx, ctx.args)

            forms = [[], ["--short"], ["--task", task_id], ["--task", task_id, "--short"]]
            expected = [status(flags) for flags in forms]
            self.assertTrue(all(result["code"] == "WF_OK" for result in expected), expected)
            # 普通任务在基线/配置未生效时被拦：next 指向可执行的恢复路线，不把该普通任务导向
            # 会拒绝的 task-approve/task-check（恢复路线里给接入任务的批准步骤保留）。
            self.assertIn("baseline-apply", expected[-1]["next"])
            self.assertNotIn(f"task-approve --task {task_id}", expected[-1]["next"])
            self.assertNotIn(f"task-check --task {task_id}", expected[-1]["next"])
            writer = root / ".wf/writer.json"
            original = b'{"state":"recovering","handover":{"receiver_session_key":"old-receiver"}}\n'
            writer.write_bytes(original)
            self.assertEqual([status(flags) for flags in forms], expected)

            command = [sys.executable, "-B", str(repair), "--project", str(root), "--json"]
            preview = subprocess.run(command, capture_output=True, text=True, timeout=15)
            self.assertEqual(preview.returncode, 0, preview.stdout + preview.stderr)
            facts = json.loads(preview.stdout)["facts"]
            self.assertEqual(facts["preview"]["selected_paths"], [])
            self.assertEqual(writer.read_bytes(), original)
            applied = subprocess.run(command + ["--apply", "--preview-digest", facts["preview_fingerprint"]],
                                     capture_output=True, text=True, timeout=15)
            self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
            self.assertEqual(json.loads(applied.stdout)["code"], "WF_OK")
            self.assertEqual(writer.read_bytes(), original)
