"""R-1 / R-2 / S3 针对性回归（作者侧运行时单元测试）。

- R-1：正常归档与放弃在「终态已落盘、身份尚未绑定」窗口中断或 bind 失败后，
  公开恢复入口（不带决定文件重入）可续绑、补移动与记录组提交，且重入不重复提交。
- R-2：knowledge.updated 伴随未闭合 spec_update_pending 时不得被当作知识已处置，
  正式归档在入口与终态写入前都阻断并给可达出口，绝不把 spec pending 搁浅进已归档记录。
- S3：spec_update_pending 与 session.stop pending 同时存在时，投影/next 指向
  真正占用任务级 pending_operation 的 stop 恢复，而不是 spec-update 自指；stop
  重入失败可重入、不重复副作用，完成后 spec pending 仍可继续处置。
"""

import contextlib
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

from wflib import actions, check, gates, records, spec as spec_mod, tasks  # noqa: E402

sys.path.insert(0, str(REPO / "scripts" / "tests"))
from wf_acceptance import harness as H, scenarios as S  # noqa: E402


def git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com",
                           "-c", "user.name=tester", *args],
                          cwd=str(root), capture_output=True, text=True, check=False)


class _Args:
    def __init__(self, argv):
        self.argv = list(argv)

    def value(self, name):
        if name in self.argv:
            at = self.argv.index(name)
            return self.argv[at + 1] if at + 1 < len(self.argv) else None
        return None

    def flag(self, name):
        return name in self.argv


def _minimal_spec_pending(root):
    rule_rel = ".wf/spec/rules/calc.md"
    os.makedirs(os.path.join(root, ".wf", "spec", "rules"), exist_ok=True)
    with open(os.path.join(root, rule_rel), "w", encoding="utf-8") as handle:
        handle.write("# calc rule\n")
    plan = {"operation": "spec.update", "steps": [
        {"id": f"sync:{rule_rel}", "kind": "sync", "file": rule_rel,
         "targets": [{"path": rule_rel,
                      "before": {"path": rule_rel, "exists": True, "digest": "x"},
                      "after": {"path": rule_rel, "exists": True, "digest": "y"}}]}]}
    action = {"id": "act-spec-pending", "kind": "spec.update", "state": "applying",
              "inputs": {"task": "unused", "changes": 1, "digests": []}}
    return {"schema": 1, "operation": "spec.update", "action": action, "plan": plan}


class _ArchiveFixture(unittest.TestCase):
    TASK_ID = "t-r-recovery"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.directory = self.root / ".wf" / "tasks" / self.TASK_ID
        self.directory.mkdir(parents=True)
        (self.directory / "prd.md").write_text("# plan\n", encoding="utf-8")
        (self.directory / "notes.md").write_text("notes v1\n", encoding="utf-8")
        self.notes_bytes = (self.directory / "notes.md").read_bytes()
        self.head0 = self.head()
        records.write_json(self.directory / "task.json", {
            "schema_version": 2, "id": self.TASK_ID, "title": "recovery",
            "status": "in_progress", "phase": "finish", "baseline_head": self.head0,
            "plan": {"version": "v1", "complexity": "light", "tdd": False,
                     "touch_paths": ["a.txt"]},
            "entry_snapshot": {"touch_paths": ["a.txt"]},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
            "curation": [],
            "check": {"result": "pass", "anchor": {"check_anchor": "fixture-check"}},
        })
        (self.root / "a.txt").write_text("v2\n", encoding="utf-8")
        contents = tasks.delivery_blob_ids(self.root, ["a.txt"])
        confirmation = tasks._archive_confirmation(
            {"id": self.TASK_ID, "check": {"result": "pass",
                                         "anchor": {"check_anchor": "fixture-check"}}},
            contents)
        self.decision = self.root / "finish.json"
        self.decision.write_text(json.dumps([
            {"source": "human:test", "at": "2026-12-27T00:00:00Z",
             "subject": f"finish {self.TASK_ID}", "choice": "finish",
             "object_digest": confirmation, "reason": "ok", "task": self.TASK_ID,
             "commit_contents": contents},
        ], ensure_ascii=False), encoding="utf-8")
        self.ctx = mock.Mock(root=str(self.root))

    def head(self):
        return git(self.root, "rev-parse", "HEAD").stdout.strip()

    def commit_count(self):
        return int(git(self.root, "rev-list", "--count", "HEAD").stdout.strip())

    @contextlib.contextmanager
    def _archive_env(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(tasks, "write_scope"))
            stack.enter_context(mock.patch.object(tasks, "action_holder",
                                                 return_value=(None, {})))
            stack.enter_context(mock.patch.object(gates, "final_gate_nonstep",
                                                 return_value=(True, None, {})))
            stack.enter_context(mock.patch.object(gates, "evaluate", return_value=[]))
            stack.enter_context(mock.patch.object(check, "resolve_verifications",
                                                 return_value=[]))
            yield

    def run_archive(self, decision=True):
        argv = ["--task", self.TASK_ID]
        if decision:
            argv += ["--decision", str(self.decision)]
        with self._archive_env():
            return tasks.cmd_archive(self.ctx, _Args(argv))

    def save_record(self, **updates):
        path = self.directory / "task.json"
        record = records.load_json(path)
        record.update(updates)
        records.write_json(path, record)
        return record


class ArchiveTransactionRecoveryTest(_ArchiveFixture):
    def test_interruption_before_bind_is_publicly_recoverable_and_reentrant(self):
        with mock.patch.object(tasks, "bind_fixed_record_identity",
                               side_effect=RuntimeError("simulated crash before bind")):
            with self.assertRaises(RuntimeError):
                self.run_archive()

        mid = records.load_json(self.directory / "task.json")
        self.assertEqual(mid["status"], "archived")
        self.assertNotIn("archive_record_identity", mid)
        self.assertNotIn("pending_operation", mid)

        # 公开入口重入（无需原决定文件）完成续绑、移动与记录组提交。
        resumed = self.run_archive(decision=False)
        self.assertEqual(resumed["code"], "WF_OK", resumed)
        final = tasks.load_task(self.root, self.TASK_ID)
        self.assertTrue(tasks.settlement_facts(self.root, final)["settled"], final)
        self.assertNotIn("pending_operation", final)
        self.assertIn("archive_record_identity", final)

        # 已闭合后再重入零副作用：HEAD 不新增提交。
        settled_head = self.head()
        again = self.run_archive(decision=False)
        self.assertEqual(again["code"], "WF_OK", again)
        self.assertEqual(self.head(), settled_head)

    def test_bind_failure_then_drift_blocks_until_original_bytes_restored(self):
        with mock.patch.object(tasks, "bind_fixed_record_identity", return_value=None):
            with self.assertRaises(tasks.TaskError) as caught:
                self.run_archive()
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

        # 固定文件内容漂移时恢复入口必须 fail-closed，不提交漂移内容。
        (self.directory / "notes.md").write_text("drifted\n", encoding="utf-8")
        blocked = self.run_archive(decision=False)
        self.assertEqual(blocked["code"], "WF_RECORD_INVALID", blocked)
        self.assertNotIn(".wf/tasks/archive",
                         git(self.root, "ls-tree", "-r", "--name-only", "HEAD").stdout)

        # 恢复原字节后同一公开入口可完成归档。
        (self.directory / "notes.md").write_bytes(self.notes_bytes)
        recovered = self.run_archive(decision=False)
        self.assertEqual(recovered["code"], "WF_OK", recovered)
        final = tasks.load_task(self.root, self.TASK_ID)
        self.assertTrue(tasks.settlement_facts(self.root, final)["settled"])

    def test_abandon_interruption_before_bind_is_publicly_recoverable(self):
        # 干净业务工作树：放弃无需逐项 disposition。
        (self.root / "a.txt").write_text("v1\n", encoding="utf-8")
        self.save_record(spec_update_pending=_minimal_spec_pending(str(self.root)))
        abandon_decision = self.root / "abandon.json"
        abandon_decision.write_text(json.dumps([
            {"source": "human:test", "at": "2026-12-27T00:00:00Z",
             "subject": f"abandon {self.TASK_ID}", "choice": "放弃", "object_digest": "",
             "reason": "scope dropped", "task": self.TASK_ID},
        ], ensure_ascii=False), encoding="utf-8")
        env_patches = [
            mock.patch.object(tasks, "write_scope"),
            mock.patch.object(tasks, "action_holder", return_value=(None, {})),
        ]
        with contextlib.ExitStack() as stack:
            for p in env_patches:
                stack.enter_context(p)
            with mock.patch.object(tasks, "bind_fixed_record_identity",
                                   side_effect=RuntimeError("crash before abandon bind")):
                with self.assertRaises(RuntimeError):
                    tasks.cmd_task_abandon(
                        self.ctx, _Args(["--task", self.TASK_ID,
                                         "--decision", str(abandon_decision)]))

            mid = records.load_json(self.directory / "task.json")
            self.assertEqual(mid["status"], "archived")
            self.assertEqual(mid["terminal"], "abnormal")
            self.assertNotIn("archive_record_identity", mid)
            self.assertNotIn("spec_update_pending", mid)

            resumed = tasks.cmd_task_abandon(
                self.ctx, _Args(["--task", self.TASK_ID]))
            self.assertEqual(resumed["code"], "WF_OK", resumed)
            final = tasks.load_task(self.root, self.TASK_ID)
            self.assertTrue(tasks.settlement_facts(self.root, final)["settled"], final)
            self.assertNotIn("pending_operation", final)


class KnowledgeSpecPendingArchiveTest(_ArchiveFixture):
    def test_knowledge_updated_with_open_spec_pending_is_not_disposed_for_gate(self):
        task = {
            "id": self.TASK_ID, "curation": [],
            "knowledge": {"decision": "updated", "changes": [], "evidence": []},
            "spec_update_pending": _minimal_spec_pending(str(self.root)),
        }
        ok, code, facts = gates.verify_step(None, task, "task.knowledge-disposed")
        self.assertFalse(ok, (ok, code, facts))
        self.assertEqual(code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(facts.get("pending_spec_update", {}).get("operation"), "spec.update")
        self.assertTrue(facts.get("exits"))

    def test_archive_entry_blocks_knowledge_updated_with_spec_pending(self):
        self.save_record(
            knowledge={"decision": "updated", "changes": [], "evidence": []},
            spec_update_pending=_minimal_spec_pending(str(self.root)))
        with self.assertRaises(tasks.TaskError) as caught:
            self.run_archive()
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertTrue(caught.exception.facts.get("exits"))
        self.assertEqual(tasks.load_task(self.root, self.TASK_ID)["status"], "in_progress")

    def test_spec_pending_appearing_before_archive_lock_blocks_before_business(self):
        def inject(ctx, task_id, **kwargs):
            self.save_record(spec_update_pending=_minimal_spec_pending(str(self.root)))

        with self._archive_env():
            with mock.patch.object(tasks, "write_scope", side_effect=inject):
                with self.assertRaises(tasks.TaskError) as caught:
                    tasks.cmd_archive(self.ctx, _Args([
                        "--task", self.TASK_ID, "--decision", str(self.decision)]))
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertIn("spec-update --task", caught.exception.next)
        self.assertEqual(self.head(), self.head0)
        self.assertIsNone(tasks._pending_operation(tasks.load_task(self.root, self.TASK_ID)))


class PublicArchiveRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.environment = H.Environment(deploy="dev")
        self.addCleanup(self.environment.cleanup)
        self.project = S._bootstrap_ready_project(self.environment, "archive-recovery")

    def test_dual_pending_uses_public_spec_recovery_recheck_and_archive(self):
        p = self.project
        task_id = S._u_new_started(p, "双挂起归档", ["src/calc.py"])
        Path(p.root, "src/calc.py").write_text(S.V_CALC_A, encoding="utf-8")
        source = Path(p.root, ".wf/lib/wflib/tasks.py")
        text = source.read_text()
        # Simulate process exit after the real business commit and before writing the terminal state.
        anchor = '        archive_lock = lock.acquire(ctx.root, holder_hint="archive-record", scopes=[f"task:{task_id}"])\n        task = records.load_json'
        self.assertEqual(text.count(anchor), 1)
        source.write_text(text.replace(anchor, '        os._exit(91)\n' + anchor))
        try:
            p.wf("task-check", "--task", task_id, "--self-review", "业务通过")
            draft = f".wf/.runtime/drafts/{task_id}/finish.json"
            p.wf("archive", "--task", task_id, "--draft", "--out", draft)
            p.fill_draft(draft, "确认原业务提交")
            interrupted = p.wf("archive", "--task", task_id, "--decision", draft, expect=None)
            self.assertEqual(interrupted.returncode, 91, interrupted.text()[:800])
        finally:
            source.write_text(text)
        business_head = p.git("rev-parse", "HEAD").stdout.strip()
        record_path = Path(p.root, S._u_task_directory(p, task_id), "task.json")
        record = records.load_json(record_path)
        self.assertEqual(record["pending_operation"]["operation"], "task.archive")
        rule_rel = ".wf/spec/rules/recovery.md"
        changes = spec_mod.normalize_changes([{
            "operation": "add", "new_paths": [rule_rel],
            "content": S._spec_rule_text(["src/calc.py"], "恢复已固定的规范变更"),
        }])
        changes_path = S._write_changes(p, task_id, changes)
        images = spec_mod.capture_before_images(p.root, changes)
        plan = spec_mod.build_change_plan(p.root, changes, images, task=record,
                                          current_task_id=task_id)
        action = actions.new_action(
            "spec.update", {"kind": "session", "id": "fixture"}, record["revision"],
            {"task": task_id, "changes": len(changes), "before_images": images,
             "digests": [records.plain_digest(change) for change in changes]},
            steps=[step["id"] for step in plan["steps"]])
        tasks._set_spec_pending_operation(record, dict(action, state="applying"), plan)
        records.write_json(record_path, record)

        def recover():
            return p.wf("spec-update", "--task", task_id, "--changes", changes_path)

        blocked = p.wf("archive", "--task", task_id, expect="WF_ACTION_INCOMPLETE")
        status = p.wf("status", "--task", task_id)
        short = p.wf("status", "--task", task_id, "--short")
        gate = p.wf("gate", "--task", task_id, "--due", "before_archive",
                    expect="WF_ACTION_INCOMPLETE")
        for result in (blocked, status, short, gate):
            self.assertIn("spec-update --task " + task_id, result.next or "")
        wrong_changes = f".wf/.runtime/drafts/{task_id}/wrong-changes.json"
        S._write_json(p, wrong_changes, [dict(changes[0], content=changes[0]["content"] + "\n其他内容\n")])
        before = record_path.read_bytes()
        p.wf("spec-update", "--task", task_id, "--changes", wrong_changes,
             expect="WF_ACTION_INCOMPLETE")
        self.assertEqual(record_path.read_bytes(), before)
        self.assertFalse(Path(p.root, rule_rel).exists())
        self.assertEqual(recover().code, "WF_OK")
        fresh = records.load_json(record_path)
        self.assertEqual(fresh["phase"], "check")
        self.assertNotIn("spec_update_pending", fresh)
        self.assertNotIn("pending_operation", fresh)
        self.assertEqual(p.git("rev-parse", "HEAD").stdout.strip(), business_head)
        p.wf("archive", "--task", task_id, "--decision", draft, expect="WF_ACTION_INCOMPLETE")
        p.wf("task-check", "--task", task_id, "--self-review", "规范恢复后重查")
        p.wf("task-knowledge", "--task", task_id, "--decision", "updated")
        self.assertEqual(H.archive(p, task_id, draft_name="finish-recovered.json").fact("terminal"), "normal")
        self.assertEqual(p.git("log", "-1", "--format=%H", "--", "src/calc.py").stdout.strip(),
                         business_head)
        self.assertIn("恢复已固定的规范变更", p.git("show", f"HEAD:{rule_rel}").stdout)

    def test_run_terminate_persists_child_commit_violation_after_releasing_lock(self):
        p = self.project
        run_id = S._create_instance(p)
        p.wf("run", "advance", "--run", run_id)
        task_id = S._cursor_task_id(p, run_id)
        plan = S._terminate_plan(p, run_id, [task_id])
        readme = Path(p.root, "README.md")
        readme.write_text(readme.read_text() + "\nunauthorized hook change\n")
        ref_hook = S._r02_ref_hook(p)
        pre_hook = Path(p.root, ".git/hooks/pre-commit")
        sentinel = Path(p.root, ".git/first-record-commit")
        pre_hook.write_text(
            "#!/bin/sh\n"
            "if ! test -f .git/first-record-commit; then\n"
            "  touch .git/first-record-commit\n"
            "  git add README.md\n"
            "fi\n")
        pre_hook.chmod(0o755)
        head_before = p.git("rev-parse", "HEAD").stdout.strip()
        try:
            result = p.wf("run", "terminate", "--run", run_id, "--plan", plan,
                          expect="WF_COMMIT_NOT_AUTHORIZED")
        finally:
            pre_hook.unlink()
            Path(ref_hook).unlink()
            sentinel.unlink(missing_ok=True)
        self.assertEqual(result.fact("stage"), "abandon.record")
        self.assertTrue(result.fact("failure_fact_persisted"), result.text()[:1200])
        self.assertIsNone(result.fact("failure_record_error"))
        record_rel = S._archived_record_rel(p, task_id) + "/task.json"
        persisted = json.loads(p.git("show", f"HEAD:{record_rel}").stdout)
        self.assertIn("README.md", persisted["commit_failure"]["extra"])
        self.assertEqual(len(p.git("rev-list", f"{head_before}..HEAD").stdout.splitlines()), 2)


class _StopCtx:
    def __init__(self, root):
        self.root = str(root)

    def key(self, required=True):
        return None

    def inputs(self):
        return {}


class DualPendingRecoveryTest(unittest.TestCase):
    TASK_ID = "t-dual"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q")
        (self.root / "b.txt").write_text("v1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        (self.root / "b.txt").write_text("v2-wip\n", encoding="utf-8")

        # 真实 spec 变更计划作为局部恢复事实。
        rule_rel = ".wf/spec/rules/calc.md"
        os.makedirs(os.path.join(self.root, ".wf", "spec", "rules"), exist_ok=True)
        rule_content = (
            "---\nschema_version: 1\npaths: [\"b.txt\"]\nstatus: \"active\"\n"
            "verified_at: \"2026-12-27\"\nauthor: \"human\"\ncounterexample: \"x\"\n"
            "check: \"true\"\n---\n\n# rule v1\n")
        with open(self.root / rule_rel, "w", encoding="utf-8") as handle:
            handle.write(rule_content)
        for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
            with open(self.root / f".wf/spec/{name}", "w", encoding="utf-8") as handle:
                handle.write(f"# spec\n\n- [calc.md]({rule_rel})\n")
        change = {"operation": "update", "new_paths": [rule_rel],
                  "content": rule_content.replace("rule v1", "rule v2"),
                  "before_digests": [records.file_digest(self.root / rule_rel)]}
        self.spec_changes = self.root / "spec-changes.json"
        self.spec_changes.write_text(json.dumps([change]), encoding="utf-8")
        self.rule_rel = rule_rel

        self.task_path = self.root / ".wf" / "tasks" / self.TASK_ID / "task.json"
        self.task_path.parent.mkdir(parents=True)
        record = {
            "schema_version": 2, "id": self.TASK_ID, "title": "dual pending",
            "status": "in_progress", "phase": "execute", "paused": False, "suspended": False,
            "baseline_head": git(self.root, "rev-parse", "HEAD").stdout.strip(),
            "plan": {"version": "v1", "complexity": "light", "touch_paths": ["b.txt"],
                     "touch_paths_approved": True},
            "entry_snapshot": {"touch_paths": ["b.txt"]},
            "execution": {"required_steps": [], "actions": [],
                          "human_decisions": [], "debug_declarations": []},
            "curation": [],
        }
        records.write_json(self.task_path, record)
        self.ctx = _StopCtx(self.root)
        self.decision = [{"choice": "commit", "subject": "b.txt", "task": self.TASK_ID,
                          "source": "human:test", "at": "2026-12-27T00:00:00Z",
                          "object_digest": tasks._delivery_grant_digest(
                              "session.stop", self.TASK_ID,
                              tasks.delivery_blob_ids(self.root, ["b.txt"])),
                          "reason": "handoff commit"}]

    def _stop(self, decision=None):
        with mock.patch.object(tasks, "write_scope", return_value=("task", None)), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})):
            return tasks.stop_work(self.ctx, decision or self.decision, "commit",
                                   task_id=self.TASK_ID)

    def _make_dual_pending_with_failed_stop(self):
        # 先让 spec-update 形成真实的局部 pending（机制入口生成 action/plan/inputs）。
        task = records.load_json(self.task_path)
        changes = self._load_change_list()
        before_images = spec_mod.capture_before_images(self.root, changes)
        inputs = {"task": self.TASK_ID, "changes": 1,
                  "digests": [records.plain_digest(changes[0])],
                  "before_images": before_images}
        plan = spec_mod.build_change_plan(self.root, changes, before_images,
                                          task=task, current_task_id=self.TASK_ID)
        action = actions.new_action("spec.update", {"kind": "session", "id": "s"},
                                    int(task.get("revision", 0)), inputs, steps=["apply"])
        action["state"] = "applying"
        task["action"] = action
        tasks._set_spec_pending_operation(task, action, plan)
        records.write_json(self.task_path, task)

        # 第一次 stop 提交失败：留下 session.stop 的 pending_operation，任务未暂停。
        with mock.patch.object(tasks, "_commit_paths",
                               side_effect=tasks.TaskError(
                                   "WF_PERSISTENCE_FAILED",
                                   {"reason": "simulated hook failure",
                                    "rolled_back": True, "head_moved": False})):
            with self.assertRaises(tasks.TaskError):
                self._stop()
        dual = records.load_json(self.task_path)
        self.assertEqual(tasks._pending_operation(dual)["operation"], "session.stop")
        self.assertIsNotNone(tasks._spec_pending_operation(dual))
        self.assertFalse(dual.get("paused"))
        return dual

    def _load_change_list(self):
        return json.loads(self.spec_changes.read_text(encoding="utf-8"))

    def test_dual_pending_next_points_to_stop_and_spec_update_error_not_self_referential(self):
        self._make_dual_pending_with_failed_stop()
        task = records.load_json(self.task_path)
        proj = tasks.pending_operation_projection(str(self.root), task)
        self.assertEqual(proj.get("operation"), "session.stop", proj)
        next_text = tasks.pending_operation_next(task, proj)
        self.assertIn(f"stop --task {self.TASK_ID}", next_text)
        self.assertNotIn("spec-update --task", next_text)

        # spec-update 入口在双 pending 下拒绝时，给出的 next 必须指向 stop 而不是再跑 spec-update。
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})), \
                mock.patch.object(gates, "verify_step", return_value=(True, None, {})):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.cmd_spec_update(self.ctx, _Args([
                    "--task", self.TASK_ID, "--changes", str(self.spec_changes)]))
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertIn(f"stop --task {self.TASK_ID}", str(caught.exception.next))
        self.assertNotIn("spec-update --task", str(caught.exception.next))
        for exit_text in caught.exception.facts.get("exits") or []:
            self.assertNotIn("spec-update --task", exit_text)

    def test_stop_resume_failure_then_success_is_reentrant_and_spec_pending_still_completes(self):
        self._make_dual_pending_with_failed_stop()
        base_commits = int(git(self.root, "rev-list", "--count", "HEAD").stdout.strip())

        # 续做再次失败：不产生 WIP 提交、不清 pending、不提前置 paused。
        with mock.patch.object(tasks, "_commit_paths",
                               side_effect=tasks.TaskError(
                                   "WF_PERSISTENCE_FAILED",
                                   {"reason": "hook failed again",
                                    "rolled_back": True, "head_moved": False})):
            with self.assertRaises(tasks.TaskError):
                self._stop()
        still = records.load_json(self.task_path)
        self.assertEqual(tasks._pending_operation(still)["operation"], "session.stop")
        self.assertIsNotNone(tasks._spec_pending_operation(still))
        self.assertFalse(still.get("paused"))
        self.assertEqual(int(git(self.root, "rev-list", "--count", "HEAD").stdout.strip()),
                         base_commits)

        # 第三次 stop 成功：只提交一次 WIP，保留 spec pending。
        stopped = self._stop()
        self.assertEqual(stopped["code"], "WF_OK", stopped)
        after_stop = records.load_json(self.task_path)
        self.assertTrue(after_stop["paused"])
        self.assertIsNone(tasks._pending_operation(after_stop))
        self.assertIsNotNone(tasks._spec_pending_operation(after_stop))
        self.assertEqual(int(git(self.root, "rev-list", "--count", "HEAD").stdout.strip()),
                         base_commits + 1)
        self.assertEqual(git(self.root, "show", "HEAD:b.txt").stdout, "v2-wip\n")

        # task-resume 解除暂停后，next 应推进到剩余的 spec-update，而不是回到已完成的 stop。
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})):
            resumed = tasks.cmd_task_resume(self.ctx, _Args(["--task", self.TASK_ID]))
        self.assertIn("spec-update", resumed["next"], resumed)
        self.assertFalse(records.load_json(self.task_path).get("paused"))

        # 沿 next 的真实 spec-update 续做：完成局部计划并清除 spec_update_pending。
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "action_holder", return_value=(None, {})), \
                mock.patch.object(gates, "verify_step", return_value=(True, None, {})):
            spec_done = tasks.cmd_spec_update(self.ctx, _Args([
                "--task", self.TASK_ID, "--changes", str(self.spec_changes)]))
        self.assertEqual(spec_done["code"], "WF_OK", spec_done)
        settled = records.load_json(self.task_path)
        self.assertIsNone(tasks._spec_pending_operation(settled))
        self.assertIsNone(tasks._pending_operation(settled))


if __name__ == "__main__":
    unittest.main()
