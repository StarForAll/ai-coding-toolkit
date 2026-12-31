"""实例步骤的必需产物在**归档前**就能被发现（r3 后续审查 a.1）。

原缺陷：`run advance` 的同一核对发生在生产任务正常归档**之后**，此时任务已终态：
出口只剩"补产物/终止实例"，一次漏产物因此升级成流程事故。落盘是确定性事实，
归档前即可判——本用例锁住这条时点。

区分力：把 `archive_precheck` 里的 ④ 段去掉，`test_missing_output_blocks_archive` 立刻变红。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates, records, review, runs, session, tasks  # noqa: E402

RUN_ID = "run-1"
STEP_ID = "build"
TASK_ID = "task-1"


def _doc(path, required=True):
    return {"format_version": 1, "workflow_id": "probe", "content_version": 1,
            "purpose": "p", "applicability": "a", "inputs": {}, "steps": [{
        "id": STEP_ID, "type": "task", "task_kind": "ordinary", "title": "t",
        "inputs": [], "required": True, "skip": None, "human_points": [],
        "goal": "g", "acceptance": ["a"],
        "outputs": [{"id": "artifact", "kind": "delivery", "path": path,
                     "required": required}],
        "actions": [{"id": "work", "text": "do", "inputs": [], "outputs": [],
                     "required": True, "skip": None, "human_points": []}],
        "verifications": [{"id": "v1", "source": "current_plan",
                           "established_by": {"kind": "current_task"},
                           "stored_in": {"kind": "task_plan", "verification_id": "v1"},
                           "consume_at": "check"}]}],
        "completion": ["done"]}


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def rule_version(self):
        return "test-rule"


class RequiredOutputBeforeArchiveTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True,
                       capture_output=True)
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True)
        (run_dir / "definition.md").write_text("# snapshot\n", encoding="utf-8")
        self.ctx = _Ctx(self.root)

    def _write_run(self, path, required=True):
        snapshot = self.root / ".wf" / "workflow-runs" / RUN_ID / "definition.md"
        body = json.dumps(_doc(path, required), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        snapshot.write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {STEP_ID: {"task_id": TASK_ID}},
             "step_results": {}})

    def _task(self):
        return {"schema_version": 2, "id": TASK_ID, "title": "t", "run_id": RUN_ID,
                "plan": {"version": "v1", "approval": {"object_digest": "sha256:x"}},
                "execution": {"actions": [], "human_points": [], "verifications": [],
                              "verification_runs": []}}

    def test_missing_output_is_reported_for_the_task(self):
        self._write_run("area/a.txt")
        step_id, missing = runs.required_output_problems_for_task(self.ctx, self._task())
        self.assertEqual(step_id, STEP_ID)
        self.assertEqual([item["output"] for item in missing], ["artifact"])

    def test_present_output_is_not_reported(self):
        self._write_run("area/a.txt")
        (self.root / "area").mkdir()
        (self.root / "area" / "a.txt").write_text("ok\n", encoding="utf-8")
        step_id, missing = runs.required_output_problems_for_task(self.ctx, self._task())
        self.assertEqual(step_id, STEP_ID)
        self.assertEqual(missing, [])

    def test_optional_output_missing_is_not_reported(self):
        self._write_run("area/a.txt", required=False)
        _step, missing = runs.required_output_problems_for_task(self.ctx, self._task())
        self.assertEqual(missing, [])

    def test_task_without_run_has_nothing_to_check(self):
        task = self._task()
        task.pop("run_id")
        self.assertEqual(runs.required_output_problems_for_task(self.ctx, task), (None, []))

    def test_ended_run_does_not_block_archive(self):
        self._write_run("area/a.txt")
        run_path = self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json"
        run = json.loads(run_path.read_text(encoding="utf-8"))
        run["terminal"] = "normal"
        records.write_json(run_path, run)
        self.assertEqual(runs.required_output_problems_for_task(self.ctx, self._task()),
                         (None, []))


class StepArtifactBindingTest(unittest.TestCase):
    """实例产物纳入 Check 内容指纹与实例提交组（r3 后续审查 b.1）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = _Ctx(self.root)
        self.artifact = (self.root / ".wf" / "workflow-runs" / RUN_ID / "artifacts" / STEP_ID
                         / "report.md")
        self.artifact.parent.mkdir(parents=True)
        self.artifact.write_text("v1\n", encoding="utf-8")

    def test_artifact_paths_are_returned_for_the_mapped_task(self):
        # 复用 _write_run 的最小构造：definition.md 需要带 step_artifact 声明
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True, exist_ok=True)
        body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {STEP_ID: {"task_id": TASK_ID}}, "step_results": {}})
        paths = runs.task_step_artifact_paths(
            self.ctx, {"id": TASK_ID, "run_id": RUN_ID})
        self.assertEqual(paths, [f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"])

    def test_output_digest_is_recorded(self):
        """产物字节摘要随 satisfied 记录落盘，供收尾核对（a.2）。"""
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True, exist_ok=True)
        body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        outputs = runs._step_outputs(_artifact_doc(), STEP_ID, {}, root=str(self.root),
                                     run_id=RUN_ID)
        target = self.artifact
        self.assertEqual(outputs[0]["digest"], records.file_digest(target))

    def test_artifact_files_are_part_of_the_run_record_group(self):
        found = runs._run_artifact_files(self.root, RUN_ID, _artifact_doc(), {})
        self.assertEqual(found, [f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"])
        self.assertTrue(found)


def _artifact_doc():
    doc = _doc("placeholder")
    step = doc["steps"][0]
    step["outputs"] = [{"id": "report", "kind": "step_artifact", "path": "report.md",
                        "required": True}]
    return doc


class LaunchArtifactReadScopeTest(unittest.TestCase):
    """实例产物是 reviewer 的只读面（不是自动外发材料）（b.1）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = _Ctx(self.root)
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True)
        body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {STEP_ID: {"task_id": TASK_ID}}, "step_results": {}})
        artifact = run_dir / "artifacts" / STEP_ID / "report.md"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("v1\n", encoding="utf-8")

    def test_readable_scope_lists_declared_artifacts(self):
        task = {"id": TASK_ID, "run_id": RUN_ID, "title": "t",
                "entry_snapshot": {"touch_paths": []},
                "plan": {"version": "v1", "approval": {"object_digest": "sha256:x"}}}
        request = review.default_launch_request(self.ctx, task, implementation_cli=None)
        self.assertIn(f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md",
                      request["readable_scope"]["artifacts"])


class ClosingModeResumeTest(unittest.TestCase):
    """结案方式由首次结案决定：不能换一条命令按更宽松规则续做（a.1）。"""

    def setUp(self):
        self.ctx = type("C", (), {"root": "."})()

    def _run(self, mode):
        return {"id": RUN_ID, "closing": {"mode": mode},
                "action": {"id": "run.finish", "state": "persist_pending"}}

    def test_terminate_cannot_resume_a_normal_closing(self):
        lock_handle = mock.Mock()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._pending_persist(self.ctx, self._run("normal"), RUN_ID, [], "terminate",
                                  lock_handle)
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(caught.exception.facts["expected"], "finish")
        # 判定不成立就直接拒绝：不能先替调用方把项目锁放掉。
        lock_handle.release.assert_not_called()

    def test_finish_cannot_resume_an_abnormal_closing(self):
        lock_handle = mock.Mock()
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._pending_persist(self.ctx, self._run("abnormal"), RUN_ID, [], "finish",
                                  lock_handle)
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(caught.exception.facts["expected"], "terminate")
        lock_handle.release.assert_not_called()


class NoFalseDoneCommitTest(unittest.TestCase):
    """缺件时不能把 done 写进 Git（a.1）。"""

    def test_missing_artifact_blocks_before_done_write(self):
        with tempfile.TemporaryDirectory() as root:
            root_path = Path(root)
            run_dir = root_path / ".wf" / "workflow-runs" / RUN_ID
            artifact = run_dir / "artifacts" / STEP_ID / "report.md"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("v1\n", encoding="utf-8")
            body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
            text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
            (run_dir / "definition.md").write_text(text, encoding="utf-8")
            record_path = root_path / ".wf" / "workflow-runs" / f"{RUN_ID}.json"
            record_path.write_text("{}", encoding="utf-8")
            run = {"schema_version": 2, "id": RUN_ID, "terminal": "normal",
                   "action": {"id": "run.finish", "state": "persist_pending"},
                   "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                                  "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
                   "inputs": {}, "closing": {"mode": "normal"}, "step_results": {}}
            ctx = _Ctx(root_path)
            artifact_rel = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"
            base_grant = [f".wf/workflow-runs/{RUN_ID}.json",
                          f".wf/workflow-runs/{RUN_ID}/definition.md"]
            # 首次缺产物授权：早退也必须固定本次记录组（b.1）。
            runs._persist_run_records(ctx, run, RUN_ID,
                                      [{"choice": "commit", "subject": base_grant}],
                                      "finish")
            stored = records.load_json(record_path)
            self.assertIn(artifact_rel, (stored.get("closing") or {}).get("record_group") or [])
            # 产物随后丢失，补授权重入：必须停住且不写 done/不提交。
            artifact.unlink()
            with mock.patch("wflib.tasks._commit_paths") as commit_mock:
                outcome = runs._persist_run_records(
                    ctx, stored, RUN_ID,
                    [{"choice": "commit", "subject": base_grant + [artifact_rel]}],
                    "finish")
            self.assertFalse(outcome["persisted"])
            self.assertIn(artifact_rel, outcome["missing_records"])
            commit_mock.assert_not_called()
            self.assertNotEqual((records.load_json(record_path).get("action") or {}).get("state"),
                                "done")


class RunCloseCommitSerializationTest(unittest.TestCase):
    def test_same_run_commit_busy_is_reported_as_writer_busy(self):
        from wflib import lock
        ctx = type("C", (), {"root": "."})()
        with mock.patch("wflib.lock.acquire_objects",
                        side_effect=lock.LockBusy("busy", "/tmp/lock")):
            with self.assertRaises(runs.DefinitionError) as caught:
                runs._commit_run_records(ctx, {}, "run-1", [], "finish")
        self.assertEqual(caught.exception.code, "WF_WRITER_BUSY")


class RunBoundDecisionTest(unittest.TestCase):
    """人判答复必须绑定本实例（b.2 / a.2）。"""

    def test_subject_with_run_id_binds(self):
        self.assertTrue(runs._decision_bound_to_run(
            {"subject": f"{RUN_ID} 的验收", "object_digest": "sha256:x"},
            RUN_ID))

    def test_run_marker_object_digest_binds(self):
        self.assertTrue(runs._decision_bound_to_run(
            {"subject": "验收", "object_digest": f"run:{RUN_ID}"},
            RUN_ID))

    def test_definition_digest_alone_does_not_bind(self):
        digest = "sha256:" + "a" * 64
        self.assertFalse(runs._decision_bound_to_run(
            {"subject": "验收", "object_digest": digest}, RUN_ID))

    def test_previous_instance_answer_is_not_bound(self):
        self.assertFalse(runs._decision_bound_to_run(
            {"subject": "验收", "object_digest": "sha256:" + "b" * 64},
            RUN_ID))


class CommitFailureKeepsRecordGroupTest(unittest.TestCase):
    """提交失败回滚不能丢掉已固定的记录组（a.1）。"""

    def test_failed_commit_keeps_record_group(self):
        with tempfile.TemporaryDirectory() as root:
            root_path = Path(root)
            run_dir = root_path / ".wf" / "workflow-runs" / RUN_ID
            artifact = run_dir / "artifacts" / STEP_ID / "report.md"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("v1\n", encoding="utf-8")
            body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
            text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
            (run_dir / "definition.md").write_text(text, encoding="utf-8")
            record_path = root_path / ".wf" / "workflow-runs" / f"{RUN_ID}.json"
            records.write_json(record_path, {})
            run = {"schema_version": 2, "id": RUN_ID, "terminal": "normal",
                   "action": {"id": "run.finish", "state": "persist_pending"},
                   "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                                  "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
                   "inputs": {}, "closing": {"mode": "normal"}, "step_results": {}}
            ctx = _Ctx(root_path)
            artifact_rel = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"
            grant = [f".wf/workflow-runs/{RUN_ID}.json",
                     f".wf/workflow-runs/{RUN_ID}/definition.md", artifact_rel]
            with mock.patch("wflib.tasks._commit_paths", side_effect=RuntimeError("boom")):
                outcome = runs._persist_run_records(
                    ctx, run, RUN_ID, [{"choice": "commit", "subject": grant}],
                    "finish")
            self.assertFalse(outcome["persisted"])
            stored = records.load_json(record_path)
            self.assertIn(artifact_rel, (stored.get("closing") or {}).get("record_group") or [])
            self.assertNotEqual((stored.get("action") or {}).get("state"), "done")


    def test_failed_commit_rewrites_disk_done_to_persist_pending(self):
        """接管路径磁盘动作已为 done 时，提交失败必须写回 persist_pending。"""
        with tempfile.TemporaryDirectory() as root:
            root_path = Path(root)
            run_dir = root_path / ".wf" / "workflow-runs" / RUN_ID
            artifact = run_dir / "artifacts" / STEP_ID / "report.md"
            artifact.parent.mkdir(parents=True)
            artifact.write_text("v1\n", encoding="utf-8")
            body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
            text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
            (run_dir / "definition.md").write_text(text, encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=str(root_path), check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=str(root_path), check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=str(root_path), check=True)
            subprocess.run(["git", "add", "-A"], cwd=str(root_path), check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=str(root_path), check=True)
            record_path = root_path / ".wf" / "workflow-runs" / f"{RUN_ID}.json"
            run = {"schema_version": 2, "id": RUN_ID, "terminal": "normal",
                   "action": {"id": "run.finish", "state": "done"},
                   "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                                  "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
                   "inputs": {}, "closing": {"mode": "normal"}, "step_results": {}}
            records.write_json(record_path, run)
            ctx = _Ctx(root_path)
            artifact_rel = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"
            grant = [f".wf/workflow-runs/{RUN_ID}.json",
                     f".wf/workflow-runs/{RUN_ID}/definition.md", artifact_rel]
            with mock.patch("wflib.tasks._commit_paths", side_effect=RuntimeError("boom")):
                outcome = runs._persist_run_records(
                    ctx, run, RUN_ID, [{"choice": "commit", "subject": grant}],
                    "finish")
            self.assertFalse(outcome["persisted"])
            stored = records.load_json(record_path)
            self.assertEqual((stored.get("action") or {}).get("state"), "persist_pending")


class TaskWritesFrozenDuringClosingTest(unittest.TestCase):
    """结案期间任务的绑定/写权守卫也要冻结（a.2）。"""

    def _ctx(self):
        ctx = mock.MagicMock()
        ctx.root = "."
        ctx.key.return_value = "k"
        ctx.require_held.return_value = ({}, {"id": "k",
                                              "scope": {"object": {"kind": "run", "id": RUN_ID}}})
        return ctx

    def test_write_scope_refuses_during_closing(self):
        run = {"schema_version": 2, "id": RUN_ID, "closing": {"mode": "abnormal"}}
        with mock.patch.object(tasks, "load_task", return_value={"schema_version": 2, "id": TASK_ID, "run_id": RUN_ID}), \
                mock.patch.object(tasks, "_task_in_run", return_value=True), \
                mock.patch.object(runs, "load_run", return_value=run), \
                mock.patch.object(session, "object_ref",
                                  return_value={"kind": "run", "id": RUN_ID}):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.write_scope(self._ctx(), TASK_ID)
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(caught.exception.facts["resume"], "run terminate")

    def test_write_scope_refuses_during_closing(self):
        """结案冻结的门禁在 `write_scope`（2026-12-05：`action_holder` 的 run 分支已退役）。"""
        run = {"schema_version": 2, "id": RUN_ID, "closing": {"mode": "normal"}}
        binding = {"object": {"kind": "run", "id": RUN_ID}, "instance_id": "inst-1"}
        with mock.patch.object(tasks, "load_task", return_value={"schema_version": 2, "id": TASK_ID, "run_id": RUN_ID}), \
                mock.patch.object(tasks, "_task_in_run", return_value=True), \
                mock.patch.object(tasks.session_mod, "object_ref", return_value=binding), \
                mock.patch.object(runs, "load_run", return_value=run):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.write_scope(self._ctx(), TASK_ID)
        self.assertEqual(caught.exception.facts["resume"], "run finish")


class AdvanceDuringClosingTest(unittest.TestCase):
    """结案意图生效后不能再推进游标（b.1）。"""

    def test_advance_refuses_when_closing(self):
        ctx = mock.MagicMock()
        ctx.root = "."
        ctx.key.return_value = "k"
        ctx.require_held.return_value = (None, {"id": "k",
                                                "scope": {"object": {"kind": "run", "id": RUN_ID}}})
        run = {"schema_version": 2, "id": RUN_ID, "terminal": None, "paused": False,
               "closing": {"mode": "abnormal"}}
        acquire = mock.MagicMock()
        acquire.return_value.__enter__.return_value = None
        acquire.return_value.__exit__.return_value = False
        with mock.patch("wflib.lock.acquire") as acquire_mock, \
                mock.patch.object(runs, "load_run", return_value=run), \
                mock.patch("wflib.session.object_ref",
                           return_value={"kind": "run", "id": RUN_ID}):
            acquire_mock.return_value = acquire.return_value
            with self.assertRaises(runs.DefinitionError) as caught:
                runs.advance(ctx, cli.Args(["--run", RUN_ID]))
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")
        self.assertEqual(caught.exception.facts["resume"], "run terminate")


class SourceAlternativeTest(unittest.TestCase):
    """合法略过的替代文件在 Check 的来源解析里也能命中（a.3）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = _Ctx(self.root)
        (self.root / "alt.md").write_text("# alt\n", encoding="utf-8")

    def test_skipped_step_alternative_is_resolved(self):
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True)
        def step(step_id, kind, *, skip=None, points=None, outputs=()):
            return {"id": step_id, "type": "task", "task_kind": kind, "title": step_id,
                    "inputs": [], "required": False if skip else True, "skip": skip,
                    "human_points": points or [], "goal": "g", "acceptance": ["a"],
                    "outputs": list(outputs), "actions": [], "verifications": []}
        doc = {"format_version": 1, "workflow_id": "probe", "content_version": 1,
               "purpose": "p", "applicability": "a", "inputs": {},
               "steps": [
                   step(STEP_ID, "initialize",
                        skip={"condition": "c", "decision_point": "p",
                              "downstream": [{"consumer": "b", "output": "out",
                                              "mode": "replacement",
                                              "replacement": {"from": "project",
                                                              "path": "alt.md"}}]},
                        points=[{"id": "p", "question": "略过？", "choices": ["yes", "no"]}],
                        outputs=[{"id": "out", "kind": "delivery", "path": "step-a.md"}]),
                   step("b", "ordinary")],
               "completion": ["done"]}
        body = json.dumps(doc, ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {"b": {"task_id": TASK_ID}},
             "step_results": {STEP_ID: {"kind": "skipped"}}})
        path = runs.step_output_source_path(
            self.ctx, {"id": TASK_ID, "run_id": RUN_ID},
            {"kind": "step_output", "step_id": STEP_ID, "output_id": "out",
             "verification_id": "v1"})
        self.assertEqual(path, "alt.md")


class RunFinishDraftTest(unittest.TestCase):
    """`run finish --draft` 只读列出记录组（记录 + 快照 + 已落盘声明产物）（b.3）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = _Ctx(self.root)
        run_dir = self.root / ".wf" / "workflow-runs" / RUN_ID
        run_dir.mkdir(parents=True)
        body = json.dumps(_artifact_doc(), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        (run_dir / "definition.md").write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {STEP_ID: {"task_id": TASK_ID}}, "step_results": {}})
        artifact = run_dir / "artifacts" / STEP_ID / "report.md"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("v1\n", encoding="utf-8")

    def test_draft_lists_record_group_including_artifacts(self):
        payload = runs.finish(self.ctx, cli.Args(["--run", RUN_ID, "--draft"]))
        facts = payload.get("facts") or {}
        self.assertEqual(facts["run"], RUN_ID)
        self.assertIn(f".wf/workflow-runs/{RUN_ID}.json", facts["records"])
        self.assertIn(f".wf/workflow-runs/{RUN_ID}/definition.md", facts["records"])
        self.assertIn(f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md",
                      facts["records"])
        self.assertNotIn("commit_entry", facts)
        self.assertEqual(facts["decision_draft"]["choice"], "finish")


class RecordGroupCompletenessTest(unittest.TestCase):
    """正常结束的记录组 = 记录 + 快照 + 产物（准备记录已退役，不再计入）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        for rel in (f".wf/workflow-runs/{RUN_ID}.json",
                    f".wf/workflow-runs/{RUN_ID}/definition.md",
                    f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"):
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("x\n", encoding="utf-8")

    def test_uncovered_artifact_makes_the_group_incomplete(self):
        missing = runs._missing_record_group(
            self.root,
            [f".wf/workflow-runs/{RUN_ID}.json",
             f".wf/workflow-runs/{RUN_ID}/definition.md",
             f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"],
            paths=[f".wf/workflow-runs/{RUN_ID}.json",
                   f".wf/workflow-runs/{RUN_ID}/definition.md"])
        self.assertEqual(missing, [f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"])

    def test_covered_group_is_complete(self):
        artifact = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"
        missing = runs._missing_record_group(
            self.root,
            [f".wf/workflow-runs/{RUN_ID}.json",
             f".wf/workflow-runs/{RUN_ID}/definition.md", artifact],
            paths=[f".wf/workflow-runs/{RUN_ID}.json",
                   f".wf/workflow-runs/{RUN_ID}/definition.md", artifact])
        self.assertEqual(missing, [])

    def test_group_entry_missing_on_disk_is_reported(self):
        """重入时按首次固定的记录组核对：文件消失也算缺件（b.2）。"""
        artifact = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/gone.md"
        missing = runs._missing_record_group(
            self.root,
            [f".wf/workflow-runs/{RUN_ID}.json",
             f".wf/workflow-runs/{RUN_ID}/definition.md", artifact],
            paths=[f".wf/workflow-runs/{RUN_ID}.json",
                   f".wf/workflow-runs/{RUN_ID}/definition.md"])
        self.assertEqual(missing, [artifact])

    def test_preparation_record_is_not_part_of_the_required_group(self):
        missing = runs._missing_record_group(
            self.root,
            [f".wf/workflow-runs/{RUN_ID}.json",
             f".wf/workflow-runs/{RUN_ID}/definition.md"],
            paths=[f".wf/workflow-runs/{RUN_ID}.json",
                   f".wf/workflow-runs/{RUN_ID}/definition.md"])
        self.assertEqual(missing, [])


class ArchivePrecheckBlocksOnMissingOutputTest(unittest.TestCase):
    """`archive_precheck` 的 ④ 段：缺必需产物时归档被拦，且**在任务终态之前**（a.1）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True,
                       capture_output=True)
        (self.root / ".wf" / "workflow-runs" / RUN_ID).mkdir(parents=True)
        self.ctx = _Ctx(self.root)
        snapshot = self.root / ".wf" / "workflow-runs" / RUN_ID / "definition.md"
        body = json.dumps(_doc("area/a.txt"), ensure_ascii=False, indent=2)
        text = f"{runs.DEFINITION_MARKER}\n```json\n{body}\n```\n"
        snapshot.write_text(text, encoding="utf-8")
        records.write_json(
            self.root / ".wf" / "workflow-runs" / f"{RUN_ID}.json",
            {"schema_version": 2, "id": RUN_ID, "terminal": None, "inputs": {},
             "definition": {"workflow_id": "demo-flow", "digest": "sha256:" + records.sha256_hex(text.encode("utf-8")),
                            "snapshot_path": f".wf/workflow-runs/{RUN_ID}/definition.md"},
             "task_map": {STEP_ID: {"task_id": TASK_ID}}, "step_results": {}})

    def _precheck(self):
        """只测 ④ 段：把更早的门禁面 mock 成通过（它们的判据另有覆盖）。"""
        task = {"id": TASK_ID, "title": "t", "run_id": RUN_ID,
                "plan": {"version": "v1", "approval": {"object_digest": "sha256:x"}},
                "execution": {"actions": [], "human_points": [], "verifications": [],
                              "verification_runs": []}}
        with mock.patch.object(gates, "final_gate_nonstep",
                               return_value=(True, None, {})), \
                mock.patch.object(gates, "evaluate", return_value=[]), \
                mock.patch.object(tasks, "commit_grant_paths", return_value=[]), \
                mock.patch.object(tasks, "pending_delivery_paths", return_value=[]):
            return tasks.archive_precheck(self.ctx, task)

    def test_missing_output_blocks_archive_precheck(self):
        result = self._precheck()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "WF_OUTPUT_MISSING")
        self.assertEqual(result["facts"]["step"], STEP_ID)
        self.assertEqual([item["output"] for item in result["facts"]["missing"]], ["artifact"])

    def test_present_output_passes_the_step_output_stage(self):
        (self.root / "area").mkdir()
        (self.root / "area" / "a.txt").write_text("ok\n", encoding="utf-8")
        result = self._precheck()
        # 其它阶段（门禁/授权）在本夹具下可能另行阻断，但不能再报 step_outputs。
        stages = [item.get("stage") for item in result.get("blocking") or []]
        self.assertNotIn("step_outputs", stages)


if __name__ == "__main__":
    unittest.main()
